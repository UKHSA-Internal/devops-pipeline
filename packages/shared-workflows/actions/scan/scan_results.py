#!/usr/bin/env python3
"""Record the result of the Snyk Code scan.

The scan action runs `snyk code test`, which writes a SARIF file and exits with a documented
code. This script turns the exit code and the SARIF file into the scan result: findings counted
by severity, a job summary and the step outputs the run record is built from.

Snyk Code reports `error` for High, `warning` for Medium and `note` for Low. It has no Critical.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

NAME = "code"
TOOL = "snyk-code"
MODES = ("advisory", "blocking")
SEVERITY_BY_LEVEL = {"error": "high", "warning": "medium", "note": "low"}
MISSING_TOKEN_MESSAGE = (
    "Snyk Code did not run: SNYK_TOKEN is not available to this workflow. Add "
    "`secrets: inherit` to the caller job, and check that the SNYK_TOKEN organisation secret "
    "is shared with this repository (and is also a Dependabot secret, for Dependabot pull "
    "requests). Pull requests from forks never receive secrets. The code scan will be "
    "required in the next major version."
)


class SarifError(Exception):
    """The SARIF file is missing or is not a usable Snyk Code result."""


def count_findings(sarif_file: Path) -> dict:
    """Return the number of results at each severity.

    A result with no level counts as Medium, because SARIF defines the default level as warning.
    A level that has no severity (such as `none`) is not counted.
    """
    try:
        document = json.loads(sarif_file.read_text(encoding="utf-8"))
    except OSError as error:
        raise SarifError(f"Cannot read the SARIF file {sarif_file}: {error}") from error
    except ValueError as error:
        raise SarifError(f"The SARIF file {sarif_file} is not valid JSON: {error}") from error
    runs = document.get("runs") if isinstance(document, dict) else None
    if not isinstance(runs, list):
        raise SarifError(f"The SARIF file {sarif_file} has no 'runs' list")
    counts = {"high": 0, "medium": 0, "low": 0}
    for run in runs:
        results = run.get("results", []) if isinstance(run, dict) else None
        if not isinstance(results, list):
            raise SarifError(f"The SARIF file {sarif_file} has a run without a 'results' list")
        for result in results:
            if not isinstance(result, dict):
                raise SarifError(f"The SARIF file {sarif_file} has a result that is not an object")
            severity = SEVERITY_BY_LEVEL.get(result.get("level", "warning"))
            if severity:
                counts[severity] += 1
    return counts


def exit_code_outcome(exit_code: int, mode: str) -> tuple:
    """Return (result, reads the SARIF file, would block, message) for a `snyk code test` exit code."""
    if exit_code == 0:
        return "PASSED", True, False, None
    if exit_code == 1:
        # With no severity threshold, any finding is what blocking mode would fail on. This
        # changes when thresholds are introduced (ADR 0009).
        if mode == "blocking":
            return "FAILED", True, True, "Snyk Code found issues, and blocking mode fails on them."
        return "PASSED", True, True, "Snyk Code found issues. Advisory mode records them and does not fail."
    if exit_code == 2:
        return "FAILED", False, False, "Snyk failed to run (exit code 2), so the scan did not happen."
    if exit_code == 3:
        return "SKIPPED", False, False, "Snyk Code found no supported projects to scan (exit code 3)."
    return "FAILED", False, False, f"Snyk exited with the unexpected code {exit_code}, so the scan did not happen."


def build_result(exit_code: int, mode: str, tool_version: str, sarif_file: Path) -> tuple:
    """Return (the scan result entry for the run record, a message to report, or None)."""
    result, reads_sarif, would_block, message = exit_code_outcome(exit_code, mode)
    counts = {"high": None, "medium": None, "low": None}
    if reads_sarif:
        try:
            counts = count_findings(sarif_file)
        except SarifError as error:
            result, would_block, message = "FAILED", False, str(error)
    entry = {
        "name": NAME,
        "tool": TOOL,
        "tool_version": tool_version or None,
        "mode": mode,
        "result": result,
        **counts,
        "would_block": would_block,
    }
    return entry, message


def missing_token_result(mode: str) -> tuple:
    """Return (the scan result entry, a message) for a run with no SNYK_TOKEN.

    The scan is skipped, never failed, in every mode, so that a release within a major version
    works for callers that have changed nothing. Exit code 2 and other failures are unaffected.
    """
    entry = {
        "name": NAME,
        "tool": TOOL,
        "tool_version": None,
        "mode": mode,
        "result": "SKIPPED",
        "high": None,
        "medium": None,
        "low": None,
        "would_block": False,
    }
    return entry, MISSING_TOKEN_MESSAGE


def summary_text(entry: dict, message: str | None) -> str:
    def cell(value) -> str:
        return "-" if value is None else str(value)

    text = f"## Scan ({entry['name']})\n\n"
    tool = " ".join(part for part in (entry["tool"], entry["tool_version"]) if part)
    text += f"**{entry['result']}** · {tool} · {entry['mode']} mode\n\n"
    text += "| High | Medium | Low |\n| --- | --- | --- |\n"
    text += f"| {cell(entry['high'])} | {cell(entry['medium'])} | {cell(entry['low'])} |\n\n"
    if message:
        text += f"{message}\n\n"
    return text


def annotation(entry: dict, message: str | None) -> str:
    if not message:
        return ""
    command = {"FAILED": "error", "SKIPPED": "notice"}.get(entry["result"], "warning")
    if message == MISSING_TOKEN_MESSAGE:
        command = "warning"
    return f"::{command} title=Scan::{message}"


def write_outputs(path: Path, entry: dict) -> None:
    def text(value) -> str:
        if value is None:
            return ""
        return str(value).lower() if isinstance(value, bool) else str(value)

    outputs = {
        "result": entry["result"],
        "high": text(entry["high"]),
        "medium": text(entry["medium"]),
        "low": text(entry["low"]),
        "would_block": text(entry["would_block"]),
        "scan_results": json.dumps([entry]),
    }
    with path.open("a", encoding="utf-8") as output:
        for key, value in outputs.items():
            output.write(f"{key}={value}\n")


def main() -> int:
    mode = os.environ["MODE"]
    if mode not in MODES:
        print(f"::error title=Scan::Unknown scan mode {mode!r}. Use one of: {', '.join(MODES)}.")
        return 1
    if os.environ.get("TOKEN_PRESENT") == "false":
        entry, message = missing_token_result(mode)
    else:
        try:
            exit_code = int(os.environ["SNYK_EXIT_CODE"])
        except ValueError:
            print("::error title=Scan::Snyk's exit code was not recorded, so the scan did not happen.")
            return 1
        entry, message = build_result(
            exit_code, mode, os.environ.get("TOOL_VERSION", ""), Path(os.environ["SARIF_FILE"])
        )
    write_outputs(Path(os.environ["GITHUB_OUTPUT"]), entry)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(summary_text(entry, message))
    print(f"[STEP: SCAN] {entry['name']}: {entry['result']}")
    if message:
        print(annotation(entry, message))
    return 1 if entry["result"] == "FAILED" else 0


if __name__ == "__main__":
    sys.exit(main())
