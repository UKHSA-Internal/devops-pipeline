import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ACTIONS, REPO_ROOT, load_script

SCRIPT_PATH = ACTIONS / "scan-secrets" / "scan_secrets.py"
SECRETS = load_script(SCRIPT_PATH, "scan_secrets")

BASE = "a" * 40
HEAD = "b" * 40
BEFORE = "c" * 40
SHA = "d" * 40
SECRET_VALUE = "AKIAIOSFODNN7EXAMPLE-secret"
MATCHED_TEXT = "token = 'matched-text-value'"


def finding(index=1, file="src/app.py"):
    return {
        "RuleID": "generic-api-key",
        "File": file,
        "StartLine": index,
        "Commit": f"{index:040x}",
        "Secret": SECRET_VALUE,
        "Match": MATCHED_TEXT,
        "Author": "Someone",
        "Email": "someone@example.com",
    }


class SelectLogOptsTests(unittest.TestCase):
    def test_pull_request_scans_base_to_head(self):
        self.assertEqual(SECRETS.select_log_opts("pull_request", SHA, BASE, HEAD, ""), f"{BASE}..{HEAD}")

    def test_push_scans_before_to_the_pushed_commit(self):
        self.assertEqual(SECRETS.select_log_opts("push", SHA, push_before=BEFORE), f"{BEFORE}..{SHA}")

    def test_push_with_zero_or_missing_before_scans_the_pushed_commit(self):
        for before in ("0" * 40, ""):
            with self.subTest(before=before):
                self.assertEqual(SECRETS.select_log_opts("push", SHA, push_before=before), f"-1 {SHA}")

    def test_dispatch_scans_the_current_commit(self):
        self.assertEqual(SECRETS.select_log_opts("workflow_dispatch", SHA), f"-1 {SHA}")

    def test_an_invalid_range_fails(self):
        for args in (
            ("pull_request", SHA, "", HEAD, ""),
            ("pull_request", SHA, "main; rm -rf /", HEAD, ""),
            ("push", SHA, "", "", "not-a-sha"),
            ("workflow_dispatch", "", "", "", ""),
        ):
            with self.subTest(args=args), self.assertRaises(SECRETS.ScanError):
                SECRETS.select_log_opts(*args)


class BuildResultTests(unittest.TestCase):
    def build(self, exit_code, content=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gitleaks.json"
            if content is not None:
                path.write_text(content, encoding="utf-8")
            return SECRETS.build_result(exit_code, "8.30.1", path)

    def test_exit_code_0_with_an_empty_report_passes(self):
        entry, findings, _ = self.build(0, "[]")

        self.assertEqual(entry["result"], "PASSED")
        self.assertEqual((entry["high"], entry["medium"], entry["low"], entry["would_block"]), (0, 0, 0, False))
        self.assertEqual(findings, [])

    def test_exit_code_1_counts_every_finding_as_high_and_fails(self):
        entry, findings, message = self.build(1, json.dumps([finding(1), finding(2), finding(3)]))

        self.assertEqual(entry["result"], "FAILED")
        self.assertEqual((entry["high"], entry["medium"], entry["low"], entry["would_block"]), (3, 0, 0, True))
        self.assertEqual(len(findings), 3)
        self.assertIn("Rotate", message)

    def test_entry_fields(self):
        entry, _, _ = self.build(0, "[]")

        self.assertEqual(
            entry,
            {
                "name": "secrets", "tool": "gitleaks", "tool_version": "8.30.1", "mode": "blocking",
                "result": "PASSED", "high": 0, "medium": 0, "low": 0, "would_block": False,
            },
        )

    def test_other_exit_codes_fail_without_counts(self):
        for code in (2, 125, 126, 127, -1):
            with self.subTest(code=code):
                entry, _, message = self.build(code, "[]")
                self.assertEqual(entry["result"], "FAILED")
                self.assertIsNone(entry["high"])
                self.assertIn("failed to run", message)

    def test_exit_code_that_never_arrived_fails(self):
        entry, _, _ = self.build(None, "[]")

        self.assertEqual(entry["result"], "FAILED")
        self.assertIsNone(entry["high"])

    def test_missing_or_malformed_report_fails_after_exit_0_or_1(self):
        for code in (0, 1):
            for content in (None, "not json", "{}", '["text"]'):
                with self.subTest(code=code, content=content):
                    entry, _, message = self.build(code, content)
                    self.assertEqual(entry["result"], "FAILED")
                    self.assertIsNone(entry["high"])
                    self.assertTrue(message)

    def test_exit_code_1_with_no_findings_fails(self):
        entry, _, _ = self.build(1, "[]")

        self.assertEqual(entry["result"], "FAILED")
        self.assertFalse(entry["would_block"])


class SummaryTests(unittest.TestCase):
    def summary(self, count):
        entry = {
            "name": "secrets", "tool": "gitleaks", "tool_version": "8.30.1", "mode": "blocking",
            "result": "FAILED", "high": count, "medium": 0, "low": 0, "would_block": True,
        }
        findings = [
            (item["File"], item["StartLine"], item["Commit"], item["RuleID"])
            for item in (finding(index) for index in range(1, count + 1))
        ]
        return SECRETS.summary_text(entry, findings, "message")

    def test_summary_never_contains_the_secret_or_matched_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gitleaks.json"
            path.write_text(json.dumps([finding()]), encoding="utf-8")
            entry, findings, message = SECRETS.build_result(1, "8.30.1", path)

        text = SECRETS.summary_text(entry, findings, message)

        self.assertNotIn(SECRET_VALUE, text)
        self.assertNotIn(MATCHED_TEXT, text)
        self.assertNotIn("someone@example.com", text)
        self.assertIn("src/app.py", text)
        self.assertIn("generic-api-key", text)

    def test_summary_lists_at_most_20_findings(self):
        text = self.summary(25)

        self.assertEqual(text.count("generic-api-key"), 20)
        self.assertIn("and 5 more", text)
        self.assertNotIn("more", self.summary(20))

    def test_unsafe_characters_in_paths_cannot_break_the_table(self):
        self.assertEqual(SECRETS.plain("a|b`c\nd"), "a b c d")


class ActionTests(unittest.TestCase):
    action = yaml.safe_load((ACTIONS / "scan-secrets" / "action.yml").read_text(encoding="utf-8"))

    def run_blocks(self):
        return [step["run"] for step in self.action["runs"]["steps"] if "run" in step]

    def test_gitleaks_command_always_redacts(self):
        commands = [block for block in self.run_blocks() if "docker run" in block]

        self.assertEqual(len(commands), 1)
        self.assertIn("--redact", commands[0])

    def test_image_is_pinned_by_digest_and_runs_as_the_runner_user(self):
        text = (ACTIONS / "scan-secrets" / "action.yml").read_text(encoding="utf-8")

        self.assertRegex(text, r"ghcr\.io/gitleaks/gitleaks@sha256:[0-9a-f]{64}")
        self.assertIn('--user "$(id -u):$(id -g)"', text)
        self.assertNotIn("set -x", text)
        self.assertNotIn("uses: gitleaks/", text)


class ScanJobTests(unittest.TestCase):
    jobs = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "standard-pipeline.yml").read_text(encoding="utf-8"))["jobs"]
    CONDITION = "${{ !cancelled() && needs.test.result == 'success' }}"

    def test_tool_jobs_run_in_parallel_after_test(self):
        for name, title, action in (
            ("scan-secrets", "Scan (secrets)", "scan-secrets"),
            ("scan-code", "Scan (code)", "scan"),
        ):
            with self.subTest(job=name):
                job = self.jobs[name]
                self.assertEqual(job["name"], title)
                self.assertEqual(job["needs"], "test")
                self.assertEqual(job["if"], self.CONDITION)
                self.assertEqual(job["permissions"], {"contents": "read"})
                self.assertEqual(job["steps"][-1]["uses"], f"./packages/shared-workflows/actions/{action}")

    def test_only_the_secrets_job_fetches_full_history(self):
        self.assertEqual(self.jobs["scan-secrets"]["steps"][0]["with"]["fetch-depth"], 0)
        self.assertNotIn("with", self.jobs["scan-code"]["steps"][0])

    def test_tool_jobs_expose_their_results(self):
        self.assertEqual(
            self.jobs["scan-secrets"]["outputs"], {"secrets_results": "${{ steps.secrets.outputs.scan_results }}"}
        )
        self.assertEqual(self.jobs["scan-code"]["outputs"], {"code_results": "${{ steps.scan.outputs.scan_results }}"})

    def test_scan_summary_job_keeps_the_check_name_and_runs_after_tool_failures(self):
        job = self.jobs["scan"]

        self.assertEqual(job["name"], "Scan")
        self.assertEqual(job["needs"], ["test", "scan-secrets", "scan-code"])
        self.assertEqual(job["if"], self.CONDITION)
        self.assertEqual(job["permissions"], {})
        self.assertNotIn("outputs", job)
        self.assertTrue(all("uses" not in step for step in job["steps"]))
        self.assertEqual(self.jobs["build"]["needs"], ["check", "scan"])

    def test_report_receives_both_results_separately(self):
        job = self.jobs["publish-report"]
        inputs = next(step["with"] for step in job["steps"] if "secrets_results" in step.get("with", {}))

        self.assertLessEqual({"scan", "scan-secrets", "scan-code"}, set(job["needs"]))
        self.assertEqual(inputs["scan_result"], "${{ needs.scan.result }}")
        self.assertEqual(inputs["secrets_results"], "${{ needs.scan-secrets.outputs.secrets_results }}")
        self.assertEqual(inputs["code_results"], "${{ needs.scan-code.outputs.code_results }}")


if __name__ == "__main__":
    unittest.main()
