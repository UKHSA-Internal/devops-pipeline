import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ACTIONS, REPO_ROOT, load_script

SCRIPT_PATH = ACTIONS / "scan" / "scan_results.py"
SCAN = load_script(SCRIPT_PATH, "scan_results")


def sarif(*levels):
    return json.dumps({"runs": [{"results": [{"level": level} for level in levels]}]})


class CountFindingsTests(unittest.TestCase):
    def count(self, content=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snyk-code.sarif"
            if content is not None:
                path.write_text(content, encoding="utf-8")
            return SCAN.count_findings(path)

    def test_no_results(self):
        self.assertEqual(self.count(sarif()), {"high": 0, "medium": 0, "low": 0})

    def test_mixed_levels(self):
        self.assertEqual(
            self.count(sarif("error", "error", "warning", "note", "note", "note")),
            {"high": 2, "medium": 1, "low": 3},
        )

    def test_a_missing_file_is_an_error(self):
        with self.assertRaises(SCAN.SarifError):
            self.count()

    def test_malformed_files_are_errors(self):
        for content in ("{not json", "[]", json.dumps({"runs": "x"}), json.dumps({"runs": [{"results": 1}]})):
            with self.subTest(content=content), self.assertRaises(SCAN.SarifError):
                self.count(content)


class ExitCodeTests(unittest.TestCase):
    def test_outcomes(self):
        cases = {
            (0, "advisory"): ("PASSED", False),
            (0, "blocking"): ("PASSED", False),
            (1, "advisory"): ("PASSED", True),
            (1, "blocking"): ("FAILED", True),
            (2, "advisory"): ("FAILED", False),
            (3, "advisory"): ("SKIPPED", False),
            (3, "blocking"): ("SKIPPED", False),
            (7, "advisory"): ("FAILED", False),
        }
        for (code, mode), (result, would_block) in cases.items():
            with self.subTest(code=code, mode=mode):
                outcome = SCAN.exit_code_outcome(code, mode)
                self.assertEqual((outcome[0], outcome[2]), (result, would_block))

    def test_only_codes_zero_and_one_read_the_sarif_file(self):
        self.assertEqual([SCAN.exit_code_outcome(code, "advisory")[1] for code in (0, 1, 2, 3, 9)], [True, True, False, False, False])


class RunScriptTests(unittest.TestCase):
    def run_script(self, exit_code, sarif_content=None, mode="advisory"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sarif_file = root / "snyk-code.sarif"
            if sarif_content is not None:
                sarif_file.write_text(sarif_content, encoding="utf-8")
            outputs, summary = root / "output", root / "summary.md"
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_PATH)],
                env={
                    **os.environ,
                    "MODE": mode,
                    "SNYK_EXIT_CODE": str(exit_code),
                    "TOOL_VERSION": "1.1299.0",
                    "SARIF_FILE": str(sarif_file),
                    "GITHUB_OUTPUT": str(outputs),
                    "GITHUB_STEP_SUMMARY": str(summary),
                },
                capture_output=True,
                text=True,
            )
            lines = outputs.read_text(encoding="utf-8").splitlines() if outputs.exists() else []
            return completed, dict(line.split("=", 1) for line in lines), summary.read_text(encoding="utf-8") if summary.exists() else ""

    def test_issues_found_in_advisory_mode_pass_and_are_recorded(self):
        completed, outputs, summary = self.run_script(1, sarif("error", "note"))

        self.assertEqual(completed.returncode, 0)
        self.assertEqual((outputs["high"], outputs["medium"], outputs["low"]), ("1", "0", "1"))
        self.assertEqual((outputs["result"], outputs["would_block"]), ("PASSED", "true"))
        entry = json.loads(outputs["scan_results"])[0]
        self.assertEqual(
            entry,
            {
                "name": "code", "tool": "snyk-code", "tool_version": "1.1299.0", "mode": "advisory",
                "result": "PASSED", "high": 1, "medium": 0, "low": 1, "would_block": True,
            },
        )
        self.assertIn("| 1 | 0 | 1 |", summary)
        self.assertIn("[STEP: SCAN] code: PASSED", completed.stdout)

    def test_issues_found_in_blocking_mode_fail(self):
        completed, outputs, _ = self.run_script(1, sarif("warning"), mode="blocking")

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(outputs["result"], "FAILED")

    def test_a_scan_that_did_not_run_fails_with_no_counts(self):
        completed, outputs, _ = self.run_script(2)

        self.assertEqual(completed.returncode, 1)
        self.assertEqual((outputs["result"], outputs["high"]), ("FAILED", ""))
        self.assertIsNone(json.loads(outputs["scan_results"])[0]["high"])

    def test_no_supported_projects_is_skipped_without_a_sarif_file(self):
        completed, outputs, _ = self.run_script(3)

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(outputs["result"], "SKIPPED")
        self.assertIn("::notice", completed.stdout)

    def test_a_missing_or_malformed_sarif_file_fails_after_exit_code_zero_or_one(self):
        for exit_code, content in ((0, None), (1, None), (0, "{not json")):
            with self.subTest(exit_code=exit_code, content=content):
                completed, outputs, _ = self.run_script(exit_code, content)
                self.assertEqual(completed.returncode, 1)
                self.assertEqual((outputs["result"], outputs["would_block"]), ("FAILED", "false"))

    def test_an_unknown_mode_fails(self):
        completed, outputs, _ = self.run_script(0, sarif(), mode="strict")

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(outputs, {})


class SecretHandlingTests(unittest.TestCase):
    def test_snyk_token_is_referenced_only_in_the_scan_job(self):
        text = (REPO_ROOT / ".github" / "workflows" / "standard-pipeline.yml").read_text(encoding="utf-8")
        jobs = yaml.safe_load(text)["jobs"]

        for name, job in jobs.items():
            with self.subTest(job=name):
                self.assertEqual("SNYK_TOKEN" in yaml.safe_dump(job), name == "scan-code")
        self.assertEqual(text.count("secrets.SNYK_TOKEN"), 1)
        self.assertEqual(list(yaml.safe_load(text)[True]["workflow_call"]["secrets"]), ["SNYK_TOKEN"])


if __name__ == "__main__":
    unittest.main()
