#!/usr/bin/env python3
"""Upload the run record to S3 and report how publishing went.

`upload_run_record.py upload` writes the record with `aws s3api put-object --if-none-match '*'`,
so an existing object is never overwritten. On failure it writes `error` to the step output and
exits non-zero, which the calling step (continue-on-error) turns into a step outcome.

`upload_run_record.py summary` writes one line to the job summary: published, or failed at the
decision, the sign-in or the upload. A skip is already in the summary from publish_run_record.py,
so this writes nothing for it. The summary never exits non-zero.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def put_object_command(bucket: str, key: str, body: str) -> list[str]:
    return ["aws", "s3api", "put-object", "--bucket", bucket, "--key", key, "--body", body, "--if-none-match", "*"]


def upload(bucket: str, key: str, body: str, run=subprocess.run) -> str:
    """Return an empty string when the record was written, or a one-line error."""
    try:
        result = run(put_object_command(bucket, key, body), capture_output=True, text=True)
    except OSError as error:
        return " ".join(str(error).split())
    if result.returncode == 0:
        return ""
    return " ".join((result.stderr or "").split()) or f"aws exited with status {result.returncode}"


def summary_line(environment: dict[str, str]) -> str:
    """Return the summary line for the outcome, or an empty string for a skip."""
    decide = environment.get("DECIDE_OUTCOME", "")
    if decide != "success":
        return f"Run record publishing failed: the publish decision step ended with '{decide}'."
    if environment.get("PUBLISH") != "true":
        return ""
    aws = environment.get("AWS_OUTCOME", "")
    if aws != "success":
        return f"Run record publishing failed: could not sign in to AWS (step outcome '{aws}')."
    outcome = environment.get("UPLOAD_OUTCOME", "")
    if outcome != "success":
        error = environment.get("UPLOAD_ERROR", "")
        detail = f", error: {error}" if error else ""
        return f"Run record publishing failed: could not upload to S3 (step outcome '{outcome}'{detail})."
    return f"Run record published to S3: {environment.get('KEY', '')}."


def run_upload() -> int:
    error = upload(os.environ["BUCKET"], os.environ["KEY"], os.environ.get("RECORD_PATH", "run-record.json"))
    if not error:
        print(f"[STEP: PUBLISH] uploaded {os.environ['KEY']}")
        return 0
    print(f"[STEP: PUBLISH] upload failed: {error}")
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            output.write(f"error={error}\n")
    return 1


def run_summary() -> int:
    try:
        line = summary_line(dict(os.environ))
        if line and os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                summary.write(line + "\n")
    except Exception as error:  # noqa: BLE001 - publishing must never fail the job
        print(f"Could not write the publishing summary ({error})", file=sys.stderr)
    return 0


def main() -> int:
    if sys.argv[1:] == ["upload"]:
        return run_upload()
    if sys.argv[1:] == ["summary"]:
        return run_summary()
    print("usage: upload_run_record.py upload|summary", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
