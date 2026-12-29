import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ACTIONS, load_script

SCRIPT_PATH = ACTIONS / "publish-run-report" / "upload_run_record.py"
uploader = load_script(SCRIPT_PATH, "upload_run_record")

PUBLISHED = {
    "DECIDE_OUTCOME": "success",
    "PUBLISH": "true",
    "KEY": "run-records/o/r/1-1.json",
    "AWS_OUTCOME": "success",
    "UPLOAD_OUTCOME": "success",
}


class UploadTests(unittest.TestCase):
    def test_put_object_refuses_to_overwrite(self):
        command = uploader.put_object_command("bucket", "key.json", "run-record.json")
        self.assertEqual(command[-2:], ["--if-none-match", "*"])
        self.assertEqual(command[:3], ["aws", "s3api", "put-object"])
        self.assertIn("bucket", command)
        self.assertIn("key.json", command)

    def test_success_returns_no_error(self):
        calls = []

        def run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stderr="")

        self.assertEqual(uploader.upload("bucket", "key", "body", run=run), "")
        self.assertEqual(len(calls), 1)

    def test_failure_returns_the_error_on_one_line(self):
        def run(command, **kwargs):
            return SimpleNamespace(returncode=254, stderr="PreconditionFailed:\nobject exists\n")

        self.assertEqual(uploader.upload("b", "k", "p", run=run), "PreconditionFailed: object exists")

    def test_failure_without_stderr_names_the_exit_status(self):
        def run(command, **kwargs):
            return SimpleNamespace(returncode=1, stderr="")

        self.assertEqual(uploader.upload("b", "k", "p", run=run), "aws exited with status 1")

    def test_missing_aws_is_an_error_not_an_exception(self):
        def run(command, **kwargs):
            raise FileNotFoundError("aws not found")

        self.assertIn("aws not found", uploader.upload("b", "k", "p", run=run))


class SummaryLineTests(unittest.TestCase):
    def test_published(self):
        self.assertEqual(uploader.summary_line(PUBLISHED), "Run record published to S3: run-records/o/r/1-1.json.")

    def test_skip_writes_nothing(self):
        self.assertEqual(uploader.summary_line({**PUBLISHED, "PUBLISH": "false"}), "")

    def test_sign_in_and_upload_failures_are_told_apart(self):
        sign_in = uploader.summary_line({**PUBLISHED, "AWS_OUTCOME": "failure", "UPLOAD_OUTCOME": "skipped"})
        upload = uploader.summary_line({**PUBLISHED, "UPLOAD_OUTCOME": "failure", "UPLOAD_ERROR": "denied"})
        self.assertIn("sign in to AWS", sign_in)
        self.assertIn("'failure'", sign_in)
        self.assertIn("upload to S3", upload)
        self.assertIn("error: denied", upload)

    def test_decision_failure(self):
        line = uploader.summary_line({"DECIDE_OUTCOME": "failure"})
        self.assertIn("decision step", line)


class CommandLineTests(unittest.TestCase):
    def run_script(self, argument, aws_exit=None, **env):
        """Run the script with a fake `aws` first on PATH; aws_exit None means no aws at all."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            if aws_exit is not None:
                fake = bin_dir / "aws"
                fake.write_text(
                    f'#!/bin/sh\necho "$@" > "{root}/args"\necho "AccessDenied" >&2\nexit {aws_exit}\n',
                    encoding="utf-8",
                )
                fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            environment = {
                "PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin",
                "GITHUB_OUTPUT": str(root / "output"),
                "GITHUB_STEP_SUMMARY": str(root / "summary"),
                **env,
            }
            result = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), argument], env=environment, capture_output=True, text=True
            )
            read = lambda name: (root / name).read_text(encoding="utf-8") if (root / name).exists() else ""
            return result, read("args"), read("output"), read("summary")

    def test_upload_calls_aws_with_the_bucket_key_and_no_overwrite(self):
        result, args, output, _ = self.run_script("upload", aws_exit=0, BUCKET="b", KEY="k.json")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--bucket b --key k.json", args)
        self.assertIn("--if-none-match *", args)
        self.assertEqual(output, "")

    def test_upload_failure_exits_non_zero_and_records_the_error(self):
        result, _, output, _ = self.run_script("upload", aws_exit=254, BUCKET="b", KEY="k.json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output, "error=AccessDenied\n")

    def test_upload_without_aws_installed_fails_cleanly(self):
        result, _, output, _ = self.run_script("upload", BUCKET="b", KEY="k.json")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(output.startswith("error="))

    def test_summary_writes_one_line_and_exits_zero(self):
        result, _, _, summary = self.run_script("summary", **PUBLISHED)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(summary, "Run record published to S3: run-records/o/r/1-1.json.\n")

    def test_summary_exits_zero_when_the_summary_file_cannot_be_written(self):
        result, *_ = self.run_script("summary", GITHUB_STEP_SUMMARY="/nonexistent-directory/summary", **PUBLISHED)
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
