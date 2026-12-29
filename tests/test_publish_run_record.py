import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ACTIONS, REPO_ROOT, load_script

SCRIPT_PATH = ACTIONS / "publish-run-report" / "publish_run_record.py"
ACTION_PATH = ACTIONS / "publish-run-report" / "action.yml"
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "standard-pipeline.yml"
publisher = load_script(SCRIPT_PATH, "publish_run_record")

INPUTS = ("run_records_bucket", "run_records_region", "run_records_role_arn")


def environment(**overrides):
    values = {
        "ACT": "",
        "REF": "refs/heads/main",
        "REPOSITORY": "UKHSA-Internal/payments-api",
        "RUN_ID": "4812093765",
        "RUN_ATTEMPT": "2",
        "RUN_RECORDS_BUCKET": "bucket",
        "RUN_RECORDS_REGION": "eu-west-2",
        "RUN_RECORDS_ROLE_ARN": "role",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.example",
    }
    values.update(overrides)
    return values


def run_script(**overrides):
    """Run the script as a step does and return the exit code, step output and summary."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        env = {
            **{key: value for key, value in os.environ.items() if key != "ACT"},
            **environment(**overrides),
            "GITHUB_OUTPUT": str(root / "output"),
            "GITHUB_STEP_SUMMARY": str(root / "summary"),
        }
        result = subprocess.run([sys.executable, str(SCRIPT_PATH)], env=env, capture_output=True, text=True)
        output = dict(
            line.split("=", 1) for line in (root / "output").read_text(encoding="utf-8").splitlines()
        )
        summary = (root / "summary").read_text(encoding="utf-8") if (root / "summary").exists() else ""
        return result, output, summary


class DecideTests(unittest.TestCase):
    def test_publishes_under_the_key_for_the_run(self):
        self.assertEqual(
            publisher.decide(environment()),
            ("run-records/UKHSA-Internal/payments-api/4812093765-2.json", ""),
        )

    def test_each_skip_reason(self):
        cases = {
            "act": (environment(ACT="true"), "act"),
            "not main": (environment(REF="refs/heads/feature/x"), "not refs/heads/main"),
            "no bucket": (environment(RUN_RECORDS_BUCKET=""), "not configured"),
            "no region": (environment(RUN_RECORDS_REGION=""), "not configured"),
            "no role": (environment(RUN_RECORDS_ROLE_ARN=""), "not configured"),
            "no id token": (environment(ACTIONS_ID_TOKEN_REQUEST_URL=""), "id-token: write"),
        }
        for name, (env, expected) in cases.items():
            with self.subTest(name):
                key, reason = publisher.decide(env)
                self.assertEqual(key, "")
                self.assertIn(expected, reason)

    def test_skip_reasons_are_checked_in_order(self):
        everything_wrong = environment(
            ACT="true", REF="refs/heads/x", RUN_RECORDS_BUCKET="", ACTIONS_ID_TOKEN_REQUEST_URL=""
        )
        self.assertIn("act", publisher.decide(everything_wrong)[1])
        del_act = {**everything_wrong, "ACT": ""}
        self.assertIn("not refs/heads/main", publisher.decide(del_act)[1])
        main_ref = {**del_act, "REF": "refs/heads/main"}
        self.assertIn("not configured", publisher.decide(main_ref)[1])
        configured = {**main_ref, "RUN_RECORDS_BUCKET": "bucket"}
        self.assertIn("id-token: write", publisher.decide(configured)[1])


class ScriptTests(unittest.TestCase):
    def test_publish_writes_outputs_and_no_summary(self):
        result, output, summary = run_script()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(output["publish"], "true")
        self.assertEqual(output["key"], "run-records/UKHSA-Internal/payments-api/4812093765-2.json")
        self.assertEqual(output["reason"], "")
        self.assertEqual(summary, "")
        self.assertNotIn("::warning", result.stdout)

    def test_skip_writes_outputs_and_one_summary_line(self):
        result, output, summary = run_script(RUN_RECORDS_BUCKET="")
        self.assertEqual(result.returncode, 0)
        self.assertEqual((output["publish"], output["key"]), ("false", ""))
        self.assertIn("not configured", output["reason"])
        self.assertEqual(len(summary.splitlines()), 1)
        self.assertNotIn("::warning", result.stdout)

    def test_only_a_missing_id_token_warns(self):
        for name, overrides in {
            "act": {"ACT": "true"},
            "not main": {"REF": "refs/heads/x"},
            "not configured": {"RUN_RECORDS_REGION": ""},
        }.items():
            with self.subTest(name):
                self.assertNotIn("::warning", run_script(**overrides)[0].stdout)
        result, output, _ = run_script(ACTIONS_ID_TOKEN_REQUEST_URL="")
        self.assertIn("::warning", result.stdout)
        self.assertEqual(output["publish"], "false")

    def test_never_exits_non_zero(self):
        for name, overrides in {
            "no run id": {"RUN_ID": None},
            "no repository": {"REPOSITORY": None},
        }.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                env = {key: value for key, value in os.environ.items() if key != "ACT"}
                env.update({k: v for k, v in environment().items() if k not in overrides})
                env["GITHUB_OUTPUT"] = str(Path(directory) / "output")
                result = subprocess.run([sys.executable, str(SCRIPT_PATH)], env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0)
                self.assertIn("publish=false", (Path(directory) / "output").read_text(encoding="utf-8"))

    def test_never_exits_non_zero_when_the_output_cannot_be_written(self):
        env = {**os.environ, **environment(), "GITHUB_OUTPUT": "/nonexistent-directory/output"}
        env.pop("ACT", None)
        result = subprocess.run([sys.executable, str(SCRIPT_PATH)], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)


class WiringTests(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
        self.job = self.workflow["jobs"]["publish-report"]

    def test_publish_report_has_no_permissions_block(self):
        self.assertNotIn("permissions", self.job)

    def test_publish_report_passes_the_three_inputs_to_the_action(self):
        step = next(s for s in self.job["steps"] if s.get("uses", "").endswith("actions/publish-run-report"))
        for name in INPUTS:
            with self.subTest(name):
                self.assertEqual(step["with"][name], "${{ env.%s }}" % name.upper())
                self.assertIn(name.upper(), self.workflow["env"])

    def test_action_declares_the_inputs_as_optional_and_empty(self):
        inputs = yaml.safe_load(ACTION_PATH.read_text(encoding="utf-8"))["inputs"]
        for name in INPUTS:
            with self.subTest(name):
                self.assertFalse(inputs[name]["required"])
                self.assertEqual(inputs[name]["default"], "")

    def test_publishing_steps_never_fail_the_job(self):
        steps = yaml.safe_load(ACTION_PATH.read_text(encoding="utf-8"))["runs"]["steps"]
        names = {"decide", "aws", "upload"}
        ids = {step.get("id") for step in steps}
        self.assertTrue(names <= ids)
        publishing = steps[next(i for i, s in enumerate(steps) if s.get("name") == "Upload Run Report") + 1 :]
        self.assertEqual(len(publishing), 4)
        for step in publishing:
            with self.subTest(step["name"]):
                self.assertTrue(step["continue-on-error"])
        upload = next(step for step in steps if step.get("id") == "upload")
        self.assertIn("steps.aws.outcome == 'success'", upload["if"])
        self.assertIn("upload_run_record.py", upload["run"])


if __name__ == "__main__":
    unittest.main()
