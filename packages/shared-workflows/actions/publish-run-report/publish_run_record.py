#!/usr/bin/env python3
"""Decide whether the run record is published to S3, and under which key.

The script writes `publish`, `key` and `reason` to the step output and, for a skip, one line to
the job summary. Publishing is best effort: the script never exits non-zero, so it cannot
fail the job.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

MAIN_REF = "refs/heads/main"
NOT_CONFIGURED = "not configured (bucket, region or role ARN is empty)"
NO_ID_TOKEN = "the caller does not grant 'id-token: write'"


def decide(environment: dict[str, str]) -> tuple[str, str]:
    """Return (key, "") to publish, or ("", reason) to skip. The checks run in this order."""
    if environment.get("ACT") == "true":
        return "", "running under act"
    if environment.get("REF", "") != MAIN_REF:
        return "", f"the ref is not {MAIN_REF}"
    if not all(environment.get(name, "") for name in ("RUN_RECORDS_BUCKET", "RUN_RECORDS_REGION", "RUN_RECORDS_ROLE_ARN")):
        return "", NOT_CONFIGURED
    if not environment.get("ACTIONS_ID_TOKEN_REQUEST_URL", ""):
        return "", NO_ID_TOKEN
    return object_key(environment["REPOSITORY"], environment["RUN_ID"], environment["RUN_ATTEMPT"]), ""


def object_key(repository: str, run_id: str, run_attempt: str) -> str:
    return f"run-records/{repository}/{run_id}-{run_attempt}.json"


def write_output(path: str, key: str, reason: str) -> None:
    with Path(path).open("a", encoding="utf-8") as output:
        output.write(f"publish={'true' if key else 'false'}\nkey={key}\nreason={reason}\n")


def main() -> int:
    key, reason = "", ""
    try:
        key, reason = decide(dict(os.environ))
    except Exception as error:  # noqa: BLE001 - publishing must never fail the job
        reason = "the publish decision failed (" + " ".join(str(error).split()) + ")"
    print(f"[STEP: PUBLISH] {'publish ' + key if key else 'skip: ' + reason}")

    try:
        if os.environ.get("GITHUB_OUTPUT"):
            write_output(os.environ["GITHUB_OUTPUT"], key, reason)
        if not key and os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                summary.write(f"Run record not published to S3: {reason}.\n")
        if reason == NO_ID_TOKEN:
            print(
                f"::warning title=Run record::Not published to S3: {reason}. "
                "Add 'id-token: write' to the caller workflow."
            )
    except Exception as error:  # noqa: BLE001
        print(f"Could not write the step output ({error})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
