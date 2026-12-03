import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ACTIONS, REPO_ROOT

JOBS = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "standard-pipeline.yml").read_text(encoding="utf-8"))["jobs"]
ACTION_TEXT = (ACTIONS / "build-app" / "action.yml").read_text(encoding="utf-8")
ACTION = yaml.safe_load(ACTION_TEXT)


class BuildPlatformTests(unittest.TestCase):
    def test_build_job_takes_its_runner_and_platform_from_check(self):
        job = JOBS["build"]
        step = next(step for step in job["steps"] if step.get("id") == "build")

        self.assertEqual(job["runs-on"], "${{ needs.check.outputs.build_runner }}")
        self.assertEqual(step["with"]["platform"], "${{ needs.check.outputs.build_platform }}")
        self.assertEqual(job["permissions"], {"contents": "read"})

    def test_only_the_build_job_uses_the_check_runner_output(self):
        for name, job in JOBS.items():
            with self.subTest(job=name):
                self.assertEqual("build_runner" in yaml.safe_dump(job.get("runs-on")), name == "build")

    def test_every_other_job_runs_on_x86(self):
        for name, job in JOBS.items():
            if name != "build":
                with self.subTest(job=name):
                    self.assertEqual(job["runs-on"], "ubuntu-latest")

    def test_check_publishes_the_build_settings(self):
        outputs = JOBS["check"]["outputs"]

        self.assertEqual(outputs["build_platform"], "${{ steps.deployments.outputs.build_platform }}")
        self.assertEqual(outputs["build_runner"], "${{ steps.deployments.outputs.build_runner }}")

    def test_publish_report_receives_the_platform(self):
        step = next(step for step in JOBS["publish-report"]["steps"] if "build_platform" in step.get("with", {}))

        self.assertEqual(step["with"]["build_platform"], "${{ needs.check.outputs.build_platform }}")


class BuildActionTests(unittest.TestCase):
    def test_platform_defaults_to_amd64(self):
        self.assertEqual(ACTION["inputs"]["platform"]["default"], "linux/amd64")

    def test_docker_build_always_passes_the_platform(self):
        runs = [step["run"] for step in ACTION["runs"]["steps"] if "run" in step]
        builds = [line for run in runs for line in run.splitlines() if "docker build" in line]

        self.assertEqual(len(builds), 1)
        self.assertIn('--platform "$PLATFORM"', builds[0])

    def test_platform_is_recorded_in_the_manifest_and_outputs(self):
        self.assertIn('"platform": sys.argv[7]', ACTION_TEXT)
        self.assertEqual(ACTION["outputs"]["platform"]["value"], "${{ steps.build.outputs.platform }}")


if __name__ == "__main__":
    unittest.main()
