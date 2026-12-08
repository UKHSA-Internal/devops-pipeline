import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
CHECKER_DIRECTORY = REPOSITORY_ROOT / "packages" / "settings-checker"
sys.path.insert(0, str(CHECKER_DIRECTORY))

import checker as CHECKER  # noqa: E402
import rules as RULES  # noqa: E402

FIXTURES = REPOSITORY_ROOT / "tests" / "fixtures" / "settings"
COMPATIBILITY_FIXTURES = FIXTURES / "compatibility"
EXAMPLE_SETTINGS = REPOSITORY_ROOT / "docs" / "examples" / "pipeline-settings.yml"
ERROR_FIXTURES = FIXTURES / "errors"

# Error fixture -> the only rule it may report.
EXPECTED_FIXTURE_RULES = {
    "all-zero-account-id.yml": "CHK-03",
    "custom-check-missing-allow-failure.yml": "CHK-08",
    "health-endpoint-without-leading-slash.yml": "CHK-07",
    "environment-missing-role-name.yml": "CHK-03",
    "missing-test-command.yml": "CHK-11",
    "newer-settings-version.yml": "CHK-14",
    "final-name-is-a-list.yml": "CHK-16",
    "no-approvers.yml": "CHK-05",
    "no-production-environment.yml": "CHK-04",
    "unattended-without-exception-id.yml": "CHK-10",
    "unsupported-approval-mode.yml": "CHK-09",
    "unsupported-build-platform.yml": "CHK-19",
    "zero-timeout-seconds.yml": "CHK-07",
}


def environment(name, category):
    return {
        "name": name,
        "category": category,
        "account_id": "123456789012",
        "role_name": "pipeline-role",
        "region": "eu-west-2",
    }


COMPLIANT = {
    "version": "1.0",
    "service": {
        "name": "sample-app",
        "owner_team": "platform-leads",
        "language": "python",
        "test_command": "python3 -m unittest discover",
    },
    "environments": [
        environment("dev-env-1", "Development"),
        environment("preprod-env-1", "Pre-production"),
        environment("prod", "Production"),
    ],
    "governance": {"retention_days": 30, "approvers": ["platform-leads"]},
    "verification": {
        "health_endpoint": "/health",
        "timeout_seconds": 60,
        "db_check_required": False,
        "custom_checks": [{"name": "smoke", "command": "true", "timeout_seconds": 30, "allow_failure": False}],
    },
    "deploy": {"production": {"approval_mode": "all-approvers"}},
}


def settings(change):
    """Return a copy of the compliant settings with change(settings) applied."""
    values = copy.deepcopy(COMPLIANT)
    change(values)
    return values


def rules(values):
    return {rule for item in RULES.check(values) for rule in item["rule"].split(", ")}


def set_path(path, value):
    def change(values):
        *parents, last = path
        target = values
        for part in parents:
            target = target[part]
        target[last] = value

    return change


def delete_path(path):
    def change(values):
        *parents, last = path
        target = values
        for part in parents:
            target = target[part]
        del target[last]

    return change


STRUCTURED_TEST = {
    "setup": "python3 -m venv .venv",
    "suites": [
        {"name": "unit", "command": "python3 -m unittest discover -s tests/unit"},
        {"name": "integration", "command": "python3 -m unittest discover -s tests/integration"},
    ],
    "collect": [".coverage.*"],
    "final": {"name": "coverage", "command": "python3 -m coverage combine"},
}


def structured(*changes):
    """Use settings file version 1.1 and replace test_command with the full test block, then apply each change."""

    def change(values):
        values["version"] = "1.1"
        del values["service"]["test_command"]
        values["service"]["test"] = copy.deepcopy(STRUCTURED_TEST)
        for each in changes:
            each(values)

    return change


def test_block(key, value):
    return structured(set_path(["service", "test", key], value))


def build_platform(value):
    """Use settings file version 1.2 with the given build.platform."""
    return lambda v: (v.update(version="1.2"), v.update(build={"platform": value}))


def suites(count):
    return test_block("suites", [{"name": f"suite-{number}", "command": "true"} for number in range(count)])


# rule -> (label -> change). Every change must violate that rule and no other.
FAILING_CASES = {
    "CHK-01": {
        "missing version": delete_path(["version"]),
        "numeric version": set_path(["version"], 1.0),
    },
    "CHK-02": {
        "missing name": delete_path(["service", "name"]),
        "blank owner_team": set_path(["service", "owner_team"], "  "),
        "missing language": delete_path(["service", "language"]),
    },
    "CHK-03": {
        "environment not a mapping": lambda v: v["environments"].append("dev"),
        "missing role_name": delete_path(["environments", 0, "role_name"]),
        "blank region": set_path(["environments", 0, "region"], ""),
        "unknown category": lambda v: v["environments"].append(environment("staging", "Staging")),
        "short category name": lambda v: v["environments"].append(environment("dev-2", "Dev")),
        "unsafe name": set_path(["environments", 0, "name"], "../dev"),
        "duplicate name": lambda v: v["environments"].append(environment("prod", "Production")),
        "missing name": delete_path(["environments", 0, "name"]),
        "numeric name": set_path(["environments", 0, "name"], 1),
        "missing category": lambda v: v["environments"].append(
            {key: value for key, value in environment("dev-2", "Development").items() if key != "category"}
        ),
        "missing account_id": delete_path(["environments", 0, "account_id"]),
        "blank account_id": set_path(["environments", 0, "account_id"], " "),
        "boolean account_id": set_path(["environments", 0, "account_id"], True),
        "unquoted account_id": set_path(["environments", 0, "account_id"], 123456789012),
        "all-zero account_id": set_path(["environments", 0, "account_id"], "000000000000"),
        "short account_id": set_path(["environments", 0, "account_id"], "12345"),
        "non-ASCII digit account_id": set_path(["environments", 0, "account_id"], "１２３４５６７８９０１２"),
    },
    "CHK-04": {
        "no Production": lambda v: v["environments"].pop(),
        "no environments": set_path(["environments"], []),
    },
    "CHK-05": {
        "missing governance.approvers": delete_path(["governance", "approvers"]),
        "empty approvers": set_path(["governance", "approvers"], []),
        "approvers not a list": set_path(["governance", "approvers"], "platform-leads"),
        "blank approver": set_path(["governance", "approvers"], [""]),
        "owner_team not in approvers": set_path(["governance", "approvers"], ["security-leads"]),
    },
    "CHK-06": {
        "missing retention_days": delete_path(["governance", "retention_days"]),
        "zero retention_days": set_path(["governance", "retention_days"], 0),
        "text retention_days": set_path(["governance", "retention_days"], "30"),
        "boolean retention_days": set_path(["governance", "retention_days"], True),
    },
    "CHK-07": {
        "relative health_endpoint": set_path(["verification", "health_endpoint"], "health"),
        "health_endpoint with space": set_path(["verification", "health_endpoint"], "/he alth"),
        "numeric health_endpoint": set_path(["verification", "health_endpoint"], 8080),
        "zero timeout_seconds": set_path(["verification", "timeout_seconds"], 0),
        "negative timeout_seconds": set_path(["verification", "timeout_seconds"], -5),
        "text timeout_seconds": set_path(["verification", "timeout_seconds"], "60"),
        "decimal timeout_seconds": set_path(["verification", "timeout_seconds"], 1.5),
        "boolean timeout_seconds": set_path(["verification", "timeout_seconds"], True),
    },
    "CHK-08": {
        "custom_checks not a list": set_path(["verification", "custom_checks"], "smoke"),
        "blank name": set_path(["verification", "custom_checks", 0, "name"], ""),
        "missing command": delete_path(["verification", "custom_checks", 0, "command"]),
        "missing allow_failure": delete_path(["verification", "custom_checks", 0, "allow_failure"]),
        "text allow_failure": set_path(["verification", "custom_checks", 0, "allow_failure"], "no"),
        "text timeout_seconds": set_path(["verification", "custom_checks", 0, "timeout_seconds"], "30"),
        "custom check not a mapping": set_path(["verification", "custom_checks"], ["smoke"]),
        "blank command": set_path(["verification", "custom_checks", 0, "command"], ""),
    },
    "CHK-09": {
        "missing deploy": delete_path(["deploy"]),
        "missing production": set_path(["deploy"], {}),
        "missing approval_mode": set_path(["deploy", "production"], {}),
        "old standard value": set_path(["deploy", "production", "approval_mode"], "standard"),
        "old fast-track value": set_path(["deploy", "production", "approval_mode"], "fast-track"),
        "deploy not a mapping": set_path(["deploy"], "production"),
        "production not a mapping": set_path(["deploy", "production"], "all-approvers"),
    },
    "CHK-10": {
        "unattended without exception_id": set_path(["deploy", "production"], {"approval_mode": "unattended"}),
        "unattended with blank exception_id": set_path(
            ["deploy", "production"], {"approval_mode": "unattended", "exception_id": " "}
        ),
    },
    "CHK-12": {
        "missing db_check_required": delete_path(["verification", "db_check_required"]),
        "text db_check_required": set_path(["verification", "db_check_required"], "false"),
        "missing verification": delete_path(["verification"]),
    },
    "CHK-11": {
        "blank test_command": set_path(["service", "test_command"], "  "),
        "multiline test_command": set_path(["service", "test_command"], "a\nb"),
        "numeric test_command": set_path(["service", "test_command"], 1),
        "empty test_command": set_path(["service", "test_command"], None),
    },
    "CHK-14": {
        "newer minor version": set_path(["version"], "1.3"),
        "newer major version": set_path(["version"], "2.0"),
        "compared as numbers, not text": set_path(["version"], "1.10"),
        "three part version": set_path(["version"], "1.2.1"),
        "test block in a 1.0 file": structured(set_path(["version"], "1.0")),
        "build block in a 1.1 file": lambda v: v.update(version="1.1", build={"platform": "linux/arm64"}),
    },
    "CHK-15": {
        "neither test nor test_command": delete_path(["service", "test_command"]),
        "both test and test_command": lambda v: (
            v.update(version="1.1"),
            v["service"].update(test=copy.deepcopy(STRUCTURED_TEST)),
        ),
    },
    "CHK-16": {
        "test not a mapping": structured(set_path(["service", "test"], "unit")),
        "missing suites": structured(delete_path(["service", "test", "suites"])),
        "suites not a list": test_block("suites", "unit"),
        "no suites": test_block("suites", []),
        "sixteen suites": suites(16),
        "suite not a mapping": test_block("suites", ["unit"]),
        "missing suite name": structured(delete_path(["service", "test", "suites", 0, "name"])),
        "uppercase suite name": structured(set_path(["service", "test", "suites", 0, "name"], "Unit")),
        "underscore suite name": structured(set_path(["service", "test", "suites", 0, "name"], "unit_tests")),
        "suite name over 32 characters": structured(set_path(["service", "test", "suites", 0, "name"], "a" * 33)),
        "duplicate suite names": structured(set_path(["service", "test", "suites", 1, "name"], "unit")),
        "bad final name": structured(set_path(["service", "test", "final", "name"], "Coverage Report")),
        "missing final name": structured(delete_path(["service", "test", "final", "name"])),
        "final name matches a suite": structured(set_path(["service", "test", "final", "name"], "unit")),
        "final not a mapping": test_block("final", "coverage"),
        "final name is a list": structured(set_path(["service", "test", "final", "name"], ["coverage"])),
    },
    "CHK-17": {
        "multiline setup": test_block("setup", "make deps\nmake more"),
        "blank setup": test_block("setup", " "),
        "numeric setup": test_block("setup", 1),
        "missing suite command": structured(delete_path(["service", "test", "suites", 0, "command"])),
        "blank suite command": structured(set_path(["service", "test", "suites", 0, "command"], "")),
        "multiline suite command": structured(set_path(["service", "test", "suites", 1, "command"], "a\nb")),
        "missing final command": structured(delete_path(["service", "test", "final", "command"])),
        "multiline final command": structured(set_path(["service", "test", "final", "command"], "a\r\nb")),
    },
    "CHK-18": {
        "absolute collect path": test_block("collect", ["/tmp/.coverage"]),
        "parent collect path": test_block("collect", ["../.coverage"]),
        "collect not a list": test_block("collect", ".coverage.*"),
    },
    "CHK-19": {
        "unsupported platform": build_platform("linux/arm32"),
        "short platform name": build_platform("arm64"),
        "numeric platform": build_platform(64),
        "empty platform": build_platform(None),
        "build not a mapping": lambda v: v.update(version="1.2", build="linux/arm64"),
    },
    "CHK-13": {
        "replace-with placeholder": set_path(["service", "name"], "replace-with-service-name"),
        "TODO placeholder": lambda v: (
            set_path(["service", "owner_team"], "TODO-owner-team")(v),
            set_path(["governance", "approvers"], ["TODO-owner-team"])(v),
        ),
        "mixed case placeholder": set_path(["environments", 0, "role_name"], "Replace-With-Dev-Role"),
        "placeholder in a nested list": lambda v: (
            set_path(["service", "owner_team"], "TODO-approver-group")(v),
            set_path(["governance", "approvers"], ["TODO-approver-group"])(v),
        ),
    },
}

PASSING_CASES = {
    "CHK-01": {"string version": set_path(["version"], "1")},
    "CHK-02": {"other language": set_path(["service", "language"], "java")},
    "CHK-03": {
        "several deployments per category": lambda v: v["environments"].append(environment("dev-2", "Development")),
    },
    "CHK-04": {"categories in any order": lambda v: v["environments"].reverse()},
    "CHK-05": {
        "several approvers": set_path(["governance", "approvers"], ["security", "platform-leads"]),
        "owner_team differing only in case": set_path(["governance", "approvers"], ["Platform-LEADS"]),
    },
    "CHK-06": {"one day": set_path(["governance", "retention_days"], 1)},
    "CHK-07": {
        "nested health_endpoint": set_path(["verification", "health_endpoint"], "/api/v1/health"),
        "defaults omitted": lambda v: [v["verification"].pop(key) for key in ("health_endpoint", "timeout_seconds")],
        "one second timeout": set_path(["verification", "timeout_seconds"], 1),
    },
    "CHK-08": {
        "custom_checks omitted": delete_path(["verification", "custom_checks"]),
        "timeout omitted": delete_path(["verification", "custom_checks", 0, "timeout_seconds"]),
        "allow_failure true": set_path(["verification", "custom_checks", 0, "allow_failure"], True),
    },
    "CHK-09": {
        "single-approver": set_path(["deploy", "production", "approval_mode"], "single-approver"),
        "unattended": set_path(["deploy", "production"], {"approval_mode": "unattended", "exception_id": "EXC-1"}),
    },
    "CHK-10": {
        "exception_id not needed": set_path(["deploy", "production"], {"approval_mode": "all-approvers"}),
    },
    "CHK-14": {
        "current version": set_path(["version"], "1.1"),
        "older version": set_path(["version"], "1.0"),
        "same version with trailing zero": set_path(["version"], "1.1.0"),
        "older patch version": set_path(["version"], "1.0.9"),
        "test block in a 1.1 file": structured(),
    },
    "CHK-15": {"only test": structured()},
    "CHK-16": {
        "fifteen suites": suites(15),
        "one suite": suites(1),
        "no final step": structured(delete_path(["service", "test", "final"])),
        "name with digits and hyphens": structured(set_path(["service", "test", "suites", 0, "name"], "unit-2")),
        "name of 32 characters": structured(set_path(["service", "test", "suites", 0, "name"], "a" * 32)),
    },
    "CHK-17": {
        "setup omitted": structured(delete_path(["service", "test", "setup"])),
        "command with arguments": structured(
            set_path(["service", "test", "suites", 0, "command"], "pytest -m 'not slow' tests/")
        ),
    },
    "CHK-18": {
        "collect omitted": structured(delete_path(["service", "test", "collect"])),
        "empty collect": test_block("collect", []),
        "nested relative paths": structured(set_path(["service", "test", "collect"], ["build/out", "./reports"])),
        "dots inside a name": structured(set_path(["service", "test", "collect"], ["reports/a..b.xml"])),
    },
    "CHK-19": {
        "no build block": set_path(["version"], "1.2"),
        "empty build block": lambda v: v.update(version="1.2", build={}),
        "amd64": build_platform("linux/amd64"),
        "arm64": build_platform("linux/arm64"),
    },
    "CHK-11": {"command with arguments": set_path(["service", "test_command"], "make test ARGS='-v'")},
    "CHK-12": {"db check required": set_path(["verification", "db_check_required"], True)},
    "CHK-13": {
        "ordinary realistic values": set_path(["environments", 0, "role_name"], "pipeline-automation-role"),
    },
}


def run_cli(*args):
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
        status = CHECKER.main(list(args))
    return status, stdout.getvalue()


def run_json(*args):
    status, output = run_cli(*args, "--format", "json")
    return status, json.loads(output)


def rule_ids():
    return {rule.id for rule in RULES.RULES}


class RuleTests(unittest.TestCase):
    def test_rule_ids_are_unique_and_complete(self):
        ids = [rule.id for rule in RULES.RULES]
        self.assertEqual(sorted(ids), [f"CHK-{number:02d}" for number in range(1, 20)])

    def test_severities_match_contract(self):
        errors = {"CHK-03", "CHK-04", "CHK-05", "CHK-07", "CHK-08", "CHK-09", "CHK-10", "CHK-11"}
        errors |= {"CHK-14", "CHK-15", "CHK-16", "CHK-17", "CHK-18", "CHK-19"}
        for rule in RULES.RULES:
            with self.subTest(rule.id):
                self.assertEqual(rule.severity, RULES.ERROR if rule.id in errors else RULES.WARNING)

    def test_compliant_settings_have_no_problems(self):
        self.assertEqual(RULES.check(copy.deepcopy(COMPLIANT)), [])

    def test_failing_cases_report_only_their_rule(self):
        for rule, cases in FAILING_CASES.items():
            for label, change in cases.items():
                with self.subTest(rule=rule, case=label):
                    self.assertEqual(rules(settings(change)), {rule})

    def test_passing_cases_have_no_problems(self):
        for rule, cases in PASSING_CASES.items():
            for label, change in cases.items():
                with self.subTest(rule=rule, case=label):
                    self.assertEqual(rules(settings(change)), set())

    def test_every_rule_has_passing_and_failing_cases(self):
        self.assertEqual(set(FAILING_CASES), rule_ids())
        self.assertEqual(set(PASSING_CASES), rule_ids())

    def test_missing_or_malformed_section_is_reported_once_for_all_its_rules(self):
        # The section's Error rule makes the single problem an Error.
        cases = [
            (delete_path(["service"]), "service", "is required", "CHK-02, CHK-11"),
            (set_path(["service"], "sample-app"), "service", "must be a mapping", "CHK-02, CHK-11"),
            (delete_path(["governance"]), "governance", "is required", "CHK-05, CHK-06"),
            (set_path(["governance"], []), "governance", "must be a mapping", "CHK-05, CHK-06"),
            (set_path(["verification"], "none"), "verification", "must be a mapping", "CHK-07, CHK-12"),
        ]
        for change, field, message, rule in cases:
            with self.subTest(field=field, message=message):
                self.assertEqual(
                    RULES.check(settings(change)),
                    [{"field": field, "severity": "Error", "message": message, "rule": rule}],
                )

    def test_merged_problem_stays_a_warning_when_every_rule_is_a_warning(self):
        def needs_service(values, report):
            report.section(values, "service")

        rules_before = list(RULES.RULES)
        RULES.RULES[:] = [rule for rule in rules_before if rule.id == "CHK-02"]
        RULES.rule("CHK-99", RULES.WARNING, "A test rule.", "A test reason.")(needs_service)
        try:
            problems = RULES.check(settings(delete_path(["service"])))
        finally:
            RULES.RULES[:] = rules_before

        self.assertEqual(
            problems, [{"field": "service", "severity": "Warning", "message": "is required", "rule": "CHK-02, CHK-99"}]
        )

    def test_missing_verification_is_only_a_warning(self):
        # health_endpoint and timeout_seconds are optional, so only db_check_required needs the section.
        self.assertEqual(
            RULES.check(settings(delete_path(["verification"]))),
            [{"field": "verification", "severity": "Warning", "message": "is required", "rule": "CHK-12"}],
        )

    def test_missing_or_malformed_environments_report_fields_and_categories(self):
        for change in (delete_path(["environments"]), set_path(["environments"], "dev")):
            with self.subTest(change=change):
                self.assertEqual(rules(settings(change)), {"CHK-03", "CHK-04"})

    def test_problem_reports_field_severity_message_and_rule(self):
        problems = RULES.check(settings(delete_path(["environments", 1, "role_name"])))

        self.assertEqual(
            problems,
            [
                {
                    "field": "environments[1].role_name",
                    "severity": "Error",
                    "message": "is required",
                    "rule": "CHK-03",
                }
            ],
        )


    def test_missing_owner_team_is_reported_only_by_chk_02(self):
        problems = RULES.check(settings(delete_path(["service", "owner_team"])))

        self.assertEqual({problem["rule"] for problem in problems}, {"CHK-02"})

    def test_owner_team_message_names_both_values(self):
        problems = RULES.check(settings(set_path(["governance", "approvers"], ["security-leads"])))

        self.assertEqual(
            problems,
            [
                {
                    "field": "governance.approvers",
                    "severity": "Error",
                    "message": "must include service.owner_team ('platform-leads')",
                    "rule": "CHK-05",
                }
            ],
        )

    def test_messages_say_what_is_wrong(self):
        cases = [
            (delete_path(["service", "test_command"]), "service", "set one of test and test_command"),
            (set_path(["service", "test_command"], "a\nb"), "service.test_command", "must be a single line, not empty"),
            (set_path(["deploy"], "x"), "deploy", "must be a mapping"),
            (set_path(["verification", "custom_checks"], "smoke"), "verification.custom_checks", "must be a list"),
            (
                set_path(["verification", "custom_checks"], ["smoke"]),
                "verification.custom_checks[0]",
                "must be a mapping",
            ),
            (
                lambda v: v["environments"].append(environment("prod", "Production")),
                "environments[3].name",
                "'prod' is used by more than one environment",
            ),
            (lambda v: v["environments"].pop(), "environments", "no environment is in the Production category"),
            (
                set_path(["deploy", "production"], {"approval_mode": "unattended"}),
                "deploy.production.exception_id",
                "is required when approval_mode is unattended",
            ),
            (set_path(["version"], 1.0), "version", 'must be text in quotes, for example "1.0"'),
            (
                set_path(["verification", "health_endpoint"], "health"),
                "verification.health_endpoint",
                "must be a URL path starting with '/'",
            ),
            (
                set_path(["verification", "timeout_seconds"], 0),
                "verification.timeout_seconds",
                "must be a whole number greater than zero",
            ),
            (set_path(["verification", "db_check_required"], "no"), "verification.db_check_required", "must be true or false"),
        ]
        for change, field, message in cases:
            with self.subTest(field=field, message=message):
                self.assertEqual(
                    [(item["field"], item["message"]) for item in RULES.check(settings(change))], [(field, message)]
                )


class ReadTracker(dict):
    """A settings mapping that records the field path of every key the rules read."""

    def __init__(self, value, path, reads):
        super().__init__({key: track(item, self._join(path, key), reads) for key, item in value.items()})
        self._path, self._reads = path, reads

    @staticmethod
    def _join(path, key):
        return f"{path}.{key}" if path else str(key)

    def _read(self, key):
        self._reads.add(self._join(self._path, key))

    def __getitem__(self, key):
        self._read(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self._read(key)
        return super().get(key, default)

    def __contains__(self, key):
        self._read(key)
        return super().__contains__(key)


def track(value, path, reads):
    if isinstance(value, dict):
        return ReadTracker(value, path, reads)
    if isinstance(value, list):
        return [track(item, f"{path}[]", reads) for item in value]
    return value


def settings_examples():
    """Every settings variant the tests and the repository hold, so each rule branch is exercised."""
    examples = [copy.deepcopy(COMPLIANT)]
    for cases in (FAILING_CASES, PASSING_CASES):
        examples += [settings(change) for each in cases.values() for change in each.values()]
    for path in sorted(REPOSITORY_ROOT.glob("**/*.yml")):
        if ".git" in path.parts:
            continue
        try:
            values = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if isinstance(values, dict) and "version" in values and "service" in values:
            examples.append(values)
    return examples


class SettingsVersionTests(unittest.TestCase):
    def test_every_field_the_rules_read_is_in_a_settings_file_version(self):
        reads = set()
        for values in settings_examples():
            RULES.check(track(values, "", reads))

        self.assertIn("service.test.final.command", reads)  # The tracker sees nested reads.
        missing = sorted(reads - set(RULES.FIELD_VERSIONS))
        self.assertEqual(
            missing,
            [],
            "The rules read fields that no settings file version lists. Add them to "
            "SETTINGS_VERSIONS in rules.py under a new version, not an existing one.",
        )

    def test_supported_version_is_the_highest_registered_version(self):
        versions = [RULES.parse_version(version) for version in RULES.SETTINGS_VERSIONS]

        self.assertEqual(RULES.SUPPORTED_SETTINGS_VERSION, max(versions))
        self.assertEqual(RULES.parse_version(RULES.LATEST_SETTINGS_VERSION), RULES.SUPPORTED_SETTINGS_VERSION)

    def test_example_settings_use_the_supported_version(self):
        example = yaml.safe_load(EXAMPLE_SETTINGS.read_text(encoding="utf-8"))

        self.assertEqual(RULES.parse_version(example["version"]), RULES.SUPPORTED_SETTINGS_VERSION)

    def test_field_from_a_newer_version_is_reported_once_at_its_top(self):
        problems = RULES.check(settings(structured(set_path(["version"], "1.0"))))

        self.assertEqual(
            problems,
            [
                {
                    "field": "service.test",
                    "severity": "Error",
                    "message": "needs settings file version 1.1 or later",
                    "rule": "CHK-14",
                }
            ],
        )

    def test_numeric_version_is_compared_like_text(self):
        problems = RULES.check(settings(structured(set_path(["version"], 1.0))))

        self.assertIn(
            {
                "field": "service.test",
                "severity": "Error",
                "message": "needs settings file version 1.1 or later",
                "rule": "CHK-14",
            },
            problems,
        )

    def test_missing_version_is_left_to_chk_01(self):
        self.assertEqual(rules(settings(structured(delete_path(["version"])))), {"CHK-01"})


class CompatibilityTests(unittest.TestCase):
    """Settings files written for each settings file version keep passing. These fixtures are never edited."""

    def test_every_compatibility_file_passes_in_strict_mode(self):
        files = sorted(COMPATIBILITY_FIXTURES.glob("*/*.yml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path=str(path.relative_to(COMPATIBILITY_FIXTURES))):
                status, output = run_cli("--settings", str(path), "--strict")
                self.assertEqual(status, 0, output)

    def test_each_file_uses_its_folder_version(self):
        for path in sorted(COMPATIBILITY_FIXTURES.glob("*/*.yml")):
            with self.subTest(path=str(path.relative_to(COMPATIBILITY_FIXTURES))):
                values = yaml.safe_load(path.read_text(encoding="utf-8"))
                self.assertEqual(values["version"], path.parent.name)

    def test_every_settings_file_version_has_a_folder(self):
        folders = {path.name for path in COMPATIBILITY_FIXTURES.iterdir() if path.is_dir()}

        self.assertEqual(folders, set(RULES.SETTINGS_VERSIONS))


class PlaceholderWalkTests(unittest.TestCase):
    """CHK-13 walks the whole settings tree, so it must tolerate unusual YAML shapes."""

    def test_non_string_root_key_is_stringified(self):
        found = list(RULES._walk_strings({1: "replace-with-value", "ok": "fine"}, ""))
        self.assertIn(("1", "replace-with-value"), found)

    def test_non_string_key_in_full_settings_does_not_crash_check(self):
        values = settings(lambda v: None)
        values[2] = "replace-with-extra-field"
        problems = RULES.check(values)
        chk13_fields = {item["field"] for item in problems if item["rule"] == "CHK-13"}
        self.assertIn("2", chk13_fields)

    def test_recursive_alias_does_not_recurse_forever(self):
        cyclic = {"name": "replace-with-service"}
        cyclic["self"] = cyclic
        # Must terminate instead of recursing until RecursionError.
        found = list(RULES._walk_strings(cyclic, "metadata"))
        self.assertEqual(found, [("metadata.name", "replace-with-service")])

    def test_recursive_alias_in_full_settings_does_not_crash_check(self):
        values = settings(lambda v: None)
        values["governance"]["self_reference"] = values["governance"]
        # Must not raise RecursionError; the rest of the settings tree is
        # still walked for genuine placeholders.
        problems = RULES.check(values)
        self.assertEqual({item["rule"] for item in problems}, set())

    def test_shared_non_cyclic_alias_is_still_visited_at_each_location(self):
        shared = {"note": "replace-with-shared"}
        tree = {"one": shared, "two": shared}
        found = list(RULES._walk_strings(tree, ""))
        self.assertEqual(
            sorted(found),
            [("one.note", "replace-with-shared"), ("two.note", "replace-with-shared")],
        )


class ExitCodeTests(unittest.TestCase):
    WARNING = [{"severity": "Warning"}]
    ERROR = [{"severity": "Error"}, {"severity": "Warning"}]

    def test_exit_codes(self):
        # problems, strict, report_only, expected
        cases = [
            ([], False, False, 0),
            ([], True, False, 0),
            (self.WARNING, False, False, 0),
            (self.WARNING, True, False, 1),
            (self.ERROR, False, False, 1),
            (self.ERROR, True, False, 1),
            (self.ERROR, False, True, 0),
        ]
        for problems, strict, report_only, expected in cases:
            with self.subTest(severities=[item["severity"] for item in problems], strict=strict, report_only=report_only):
                self.assertEqual(CHECKER.exit_code(problems, strict, report_only), expected)


class CliTests(unittest.TestCase):
    MODES = ((), ("--strict",), ("--report-only",))

    def expected_exit(self, fixture, mode):
        if "--report-only" in mode or fixture.name in ("compliant.yml", "structured-test.yml"):
            return 0
        if fixture.name == "warnings-only.yml":
            return 1 if "--strict" in mode else 0
        return 1

    def test_fixtures_are_the_expected_set(self):
        self.assertEqual(
            {path.name for path in FIXTURES.glob("*.yml")}, {"compliant.yml", "structured-test.yml", "warnings-only.yml", "unparseable.yml"}
        )
        self.assertEqual({path.name for path in ERROR_FIXTURES.glob("*.yml")}, set(EXPECTED_FIXTURE_RULES))

    def test_every_fixture_in_every_mode(self):
        for fixture in sorted([*FIXTURES.glob("*.yml"), *ERROR_FIXTURES.glob("*.yml")]):
            for mode in self.MODES:
                with self.subTest(fixture=fixture.name, mode=" ".join(mode) or "default"):
                    status, report = run_json("--settings", str(fixture), *mode)
                    self.assertEqual(status, self.expected_exit(fixture, mode))
                    self.assertEqual(report["exit_code"], status)

    def test_error_fixtures_report_only_their_rule(self):
        for fixture in sorted(ERROR_FIXTURES.glob("*.yml")):
            with self.subTest(fixture.name):
                _, report = run_json("--settings", str(fixture), "--report-only")
                expected = EXPECTED_FIXTURE_RULES[fixture.name]
                self.assertEqual({item["rule"] for item in report["problems"]}, {expected})
                self.assertEqual({item["severity"] for item in report["problems"]}, {"Error"})
                self.assertFalse(report["ready"])

    def test_warnings_only_fixture_is_ready_with_warnings(self):
        _, report = run_json("--settings", str(FIXTURES / "warnings-only.yml"))

        self.assertTrue(report["ready"])
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertGreater(report["summary"]["warnings"], 0)

    def test_warnings_only_service_has_the_same_warnings(self):
        _, fixture = run_json("--settings", str(FIXTURES / "warnings-only.yml"))
        status, service = run_json(str(REPOSITORY_ROOT / "tests" / "fixtures" / "warnings-only-service"))

        self.assertEqual(status, 0)
        self.assertEqual(service["problems"], fixture["problems"])

    def test_unusable_files_are_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory) / "empty.yml"
            empty.write_text("", encoding="utf-8")
            not_mapping = Path(directory) / "list.yml"
            not_mapping.write_text("- version\n", encoding="utf-8")
            unparseable = FIXTURES / "unparseable.yml"
            for path in (empty, not_mapping, unparseable, Path(directory) / "missing.yml"):
                for mode in self.MODES:
                    with self.subTest(file=path.name, mode=" ".join(mode) or "default"):
                        status, report = run_json("--settings", str(path), *mode)
                        self.assertEqual(status, 0 if "--report-only" in mode else 1)
                        self.assertFalse(report["ready"])
                        self.assertEqual(
                            [(item["field"], item["severity"], item["rule"]) for item in report["problems"]],
                            [(str(path), "Error", None)],
                        )

    def test_unreadable_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "latin1.yml"
            path.write_bytes(b'version: "\xff"\n')
            status, report = run_json("--settings", str(path))

        self.assertEqual(status, 1)
        self.assertTrue(report["problems"][0]["message"].startswith("cannot be read:"))

    def test_folder_given_as_settings_file_is_an_error(self):
        status, report = run_json("--settings", str(REPOSITORY_ROOT / "sample-app"))

        self.assertEqual(status, 1)
        self.assertEqual(report["problems"][0]["message"], "is a folder, not a settings file")

    def test_errors_are_listed_before_warnings(self):
        values = settings(lambda v: (v.update(version=1.0), v["service"].pop("test_command")))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.yml"
            path.write_text(json.dumps(values), encoding="utf-8")
            _, report = run_json("--settings", str(path))

        self.assertEqual([item["severity"] for item in report["problems"]], ["Error", "Warning"])

    def test_repository_path_finds_the_settings_file(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            status, report = run_json(str(repository))
            self.assertEqual(status, 1)
            self.assertEqual(report["problems"][0]["message"], "file not found")

            (repository / ".github").mkdir()
            shutil.copy(FIXTURES / "compliant.yml", repository / ".github" / "pipeline-settings.yml")
            status, report = run_json(str(repository), "--strict")
            self.assertEqual(status, 0)
            self.assertEqual(report["settings_file"], str(repository / ".github" / "pipeline-settings.yml"))

    def test_settings_option_overrides_repository_path(self):
        fixture = ERROR_FIXTURES / "missing-test-command.yml"
        status, report = run_json(str(REPOSITORY_ROOT / "sample-app"), "--settings", str(fixture))

        self.assertEqual((status, report["settings_file"]), (1, str(fixture)))

    def test_text_output_leads_with_field_and_message(self):
        status, output = run_cli("--settings", str(ERROR_FIXTURES / "missing-test-command.yml"))

        self.assertEqual(status, 1)
        self.assertIn("Not ready: 1 error", output)
        self.assertIn("✗ service.test_command – must be a single line, not empty (CHK-11)", output)

    def test_text_output_lists_merged_rule_ids_together(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.yml"
            path.write_text(json.dumps(settings(delete_path(["service"]))), encoding="utf-8")
            status, output = run_cli("--settings", str(path))

        self.assertEqual(status, 1)
        self.assertIn("Not ready: 1 error", output)
        self.assertEqual(output.count("service – "), 1)
        self.assertIn("✗ service – is required (CHK-02, CHK-11)", output)

    def test_markdown_output_has_a_problem_table(self):
        _, output = run_cli("--settings", str(ERROR_FIXTURES / "missing-test-command.yml"), "--format", "markdown")

        self.assertIn("**Not ready: 1 error**", output)
        self.assertIn(f"Accepts settings file versions up to {RULES.LATEST_SETTINGS_VERSION}", output)
        self.assertIn("| ✗ Error | `service.test_command` | must be a single line, not empty | CHK-11 |", output)

    def test_markdown_escapes_table_characters(self):
        report = CHECKER.create_report(
            Path("settings|file.yml"),
            [{"field": "a|b", "severity": "Error", "message": "uses `|`", "rule": "CHK-03"}],
            1,
        )
        output = CHECKER.as_markdown(report)

        self.assertIn("`settings\\|file.yml`", output)
        self.assertIn("| ✗ Error | `a\\|b` | uses '\\|' | CHK-03 |", output)

    def test_output_falls_back_to_plain_symbols(self):
        text = "✗ service.test_command – must be a single line, not empty (CHK-11)"

        self.assertEqual(CHECKER.printable(text, "utf-8"), text)
        self.assertEqual(
            CHECKER.printable(text, "cp1252"), "x service.test_command - must be a single line, not empty (CHK-11)"
        )
        self.assertEqual(CHECKER.printable("environment 'café'", "ascii"), "environment 'caf?'")

    def test_strict_and_report_only_cannot_be_combined(self):
        with self.assertRaises(SystemExit):
            run_cli("--strict", "--report-only")

    def test_shipped_settings_pass_strict(self):
        for repository in (
            REPOSITORY_ROOT / "sample-app",
            REPOSITORY_ROOT / "tests" / "fixtures" / "failing-test",
        ):
            with self.subTest(str(repository.relative_to(REPOSITORY_ROOT))):
                status, report = run_json(str(repository), "--strict")
                self.assertEqual((status, report["problems"]), (0, []))

    def test_app_template_reports_expected_placeholder_problems(self):
        # The template keeps its placeholder account IDs and replace-with-/TODO
        # text on purpose, so it must fail CHK-03 for every account_id and
        # CHK-13 for every placeholder field, and nothing else.
        repository = REPOSITORY_ROOT / "packages" / "app-template"
        status, report = run_json(str(repository), "--strict")
        self.assertEqual(status, 1)
        self.assertFalse(report["ready"])
        self.assertEqual(
            {(item["field"], item["rule"]) for item in report["problems"]},
            {
                ("environments[0].account_id", "CHK-03"),
                ("environments[1].account_id", "CHK-03"),
                ("environments[2].account_id", "CHK-03"),
                ("service.name", "CHK-13"),
                ("service.owner_team", "CHK-13"),
                ("environments[0].role_name", "CHK-13"),
                ("environments[1].role_name", "CHK-13"),
                ("environments[2].role_name", "CHK-13"),
                ("governance.approvers[0]", "CHK-13"),
            },
        )
        self.assertEqual({item["severity"] for item in report["problems"]}, {"Error", "Warning"})



class ScriptTests(unittest.TestCase):
    """Run checker.py as a script, the way users and the Check action do."""

    def run_script(self, *args, encoding="utf-8"):
        return subprocess.run(
            [sys.executable, str(CHECKER_DIRECTORY / "checker.py"), *args],
            capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": encoding},
            cwd=REPOSITORY_ROOT,
        )

    def test_script_reports_a_ready_repository(self):
        result = self.run_script("sample-app", "--strict")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"Ready: no problems", result.stdout)

    def test_script_fails_on_errors(self):
        result = self.run_script("--settings", "tests/fixtures/settings/errors/missing-test-command.yml")

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("✗ service.test_command – must be a single line, not empty (CHK-11)", result.stdout.decode())

    def test_script_works_on_a_terminal_without_unicode(self):
        for encoding in ("cp1252", "ascii"):
            with self.subTest(encoding):
                result = self.run_script(
                    "--settings", "tests/fixtures/settings/errors/missing-test-command.yml", encoding=encoding
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stderr, b"")
                self.assertIn(b"x service.test_command - must be a single line, not empty (CHK-11)", result.stdout)


if __name__ == "__main__":
    unittest.main()
