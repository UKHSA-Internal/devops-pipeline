#!/usr/bin/env python3
"""Select the commits to scan for secrets and record the Gitleaks result.

`scan_secrets.py range` picks the commits in the change from the trigger and writes them to
the step output as Gitleaks' `--log-opts`. With no argument, the script turns Gitleaks' exit
code and its JSON report into the scan result: findings counted, a job summary and the step
outputs the run record is built from.

Gitleaks runs with `--redact`, so the report holds no secret. Even so, the summary reads only
the file, line, commit and rule ID of each finding, never the `Secret` or `Match` fields.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

NAME = "secrets"
TOOL = "gitleaks"
MODE = "blocking"
MAX_LISTED_FINDINGS = 20
ZERO_SHA = re.compile(r"0+")
SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")


class ScanError(Exception):
    """The scan cannot run, or its report is not usable."""


def checked_sha(value: str, what: str) -> str:
    if not SHA.fullmatch(value or ""):
        raise ScanError(f"The {what} is not a full commit SHA, so the commits to scan cannot be selected.")
    return value


def select_log_opts(
    event_name: str, commit_sha: str, pull_request_base: str = "", pull_request_head: str = "", push_before: str = ""
) -> str:
    """Return the `git log` options that select the commits in the change.

    A pull request scans its own commits and a push scans the commits it adds. Anything else,
    and a push that has no usable `before` (a new branch), scans only the current commit.
    """
    if event_name == "pull_request":
        base = checked_sha(pull_request_base, "pull request base")
        head = checked_sha(pull_request_head, "pull request head")
        return f"{base}..{head}"
    if event_name == "push" and push_before and not ZERO_SHA.fullmatch(push_before):
        before = checked_sha(push_before, "push 'before' commit")
        return f"{before}..{checked_sha(commit_sha, 'pushed commit')}"
    return f"-1 {checked_sha(commit_sha, 'current commit')}"


def read_findings(report_file: Path) -> list:
    """Return (file, line, commit, rule ID) for each finding in the report.

    Only those four fields are read. The report's secret and matched text are never touched.
    """
    try:
        report = json.loads(report_file.read_text(encoding="utf-8"))
    except OSError as error:
        raise ScanError(f"Cannot read the Gitleaks report {report_file}: {error}") from error
    except ValueError as error:
        raise ScanError(f"The Gitleaks report {report_file} is not valid JSON.") from error
    if not isinstance(report, list) or not all(isinstance(finding, dict) for finding in report):
        raise ScanError(f"The Gitleaks report {report_file} is not a list of findings.")
    return [
        (finding.get("File"), finding.get("StartLine"), finding.get("Commit"), finding.get("RuleID"))
        for finding in report
    ]


def exit_code_outcome(exit_code: int | None) -> tuple:
    """Return (result, reads the report, message) for a Gitleaks exit code; None means it never ran."""
    if exit_code == 0:
        return "PASSED", True, None
    if exit_code == 1:
        return "FAILED", True, None
    if exit_code is None:
        return "FAILED", False, "Gitleaks did not run, so the scan did not happen."
    return "FAILED", False, f"Gitleaks failed to run (exit code {exit_code}), so the scan did not happen."


def build_result(exit_code: int | None, tool_version: str, report_file: Path) -> tuple:
    """Return (the scan result entry for the run record, the findings, a message or None)."""
    result, reads_report, message = exit_code_outcome(exit_code)
    findings = []
    high = None
    if reads_report:
        try:
            findings = read_findings(report_file)
        except ScanError as error:
            result, message = "FAILED", str(error)
        else:
            high = len(findings)
            if exit_code == 1 and not findings:
                result, message = "FAILED", "Gitleaks reported leaks but its report lists none."
            elif findings:
                message = (
                    f"Gitleaks found {high} potential secret{'s' if high != 1 else ''} in the changed lines. "
                    "Rotate any real secret: removing the commit does not make it safe."
                )
    entry = {
        "name": NAME,
        "tool": TOOL,
        "tool_version": tool_version or None,
        "mode": MODE,
        "result": result,
        "high": high,
        "medium": None if high is None else 0,
        "low": None if high is None else 0,
        "would_block": bool(findings),
    }
    return entry, findings, message


def plain(value) -> str:
    """Make a report value safe for a Markdown table cell."""
    text = "-" if value is None or value == "" else str(value)
    return "".join(" " if character in "\r\n|`" else character for character in text)[:200]


def summary_text(entry: dict, findings: list, message: str | None) -> str:
    text = f"## Scan ({entry['name']})\n\n"
    tool = " ".join(part for part in (entry["tool"], entry["tool_version"]) if part)
    text += f"**{entry['result']}** · {tool} · {entry['mode']} mode\n\n"
    text += f"Findings: {'-' if entry['high'] is None else entry['high']}\n\n"
    if message:
        text += f"{message}\n\n"
    if findings:
        text += "| File | Line | Commit | Rule |\n| --- | --- | --- | --- |\n"
        for file, line, commit, rule in findings[:MAX_LISTED_FINDINGS]:
            text += f"| `{plain(file)}` | {plain(line)} | `{plain(commit)[:12]}` | `{plain(rule)}` |\n"
        if len(findings) > MAX_LISTED_FINDINGS:
            text += f"\nand {len(findings) - MAX_LISTED_FINDINGS} more\n"
        text += "\n"
    return text


def annotation(entry: dict, message: str | None) -> str:
    return f"::error title=Scan::{message}" if message and entry["result"] == "FAILED" else ""


def write_outputs(path: Path, entry: dict) -> None:
    def text(value) -> str:
        if value is None:
            return ""
        return str(value).lower() if isinstance(value, bool) else str(value)

    outputs = {
        "result": entry["result"],
        "high": text(entry["high"]),
        "would_block": text(entry["would_block"]),
        "scan_results": json.dumps([entry]),
    }
    with path.open("a", encoding="utf-8") as output:
        for key, value in outputs.items():
            output.write(f"{key}={value}\n")


def select_range() -> int:
    try:
        log_opts = select_log_opts(
            os.environ["EVENT_NAME"],
            os.environ["COMMIT_SHA"],
            os.environ.get("PULL_REQUEST_BASE", ""),
            os.environ.get("PULL_REQUEST_HEAD", ""),
            os.environ.get("PUSH_BEFORE", ""),
        )
    except ScanError as error:
        print(f"::error title=Scan::{error}")
        return 1
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(f"log_opts={log_opts}\n")
    print(f"Scanning the commits selected by: {log_opts}")
    return 0


def record_result() -> int:
    text = os.environ.get("GITLEAKS_EXIT_CODE", "")
    try:
        exit_code = int(text) if text else None
    except ValueError:
        exit_code = -1
    entry, findings, message = build_result(
        exit_code, os.environ.get("TOOL_VERSION", ""), Path(os.environ["REPORT_FILE"])
    )
    write_outputs(Path(os.environ["GITHUB_OUTPUT"]), entry)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(summary_text(entry, findings, message))
    print(f"[STEP: SCAN] {entry['name']}: {entry['result']}")
    if message:
        print(annotation(entry, message))
    return 1 if entry["result"] == "FAILED" else 0


def main() -> int:
    if sys.argv[1:] == ["range"]:
        return select_range()
    return record_result()


if __name__ == "__main__":
    sys.exit(main())
