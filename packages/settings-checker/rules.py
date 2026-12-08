"""Rules for .github/pipeline-settings.yml, grouped by settings section.

Each rule is a function. Its decorator gives the rule ID and severity; the
messages it reports say what is wrong with a field. To add or change a rule,
edit it here, then update its cases in tests/test_settings_checker.py and the
rules table in README.md.
"""

import re
from typing import Callable, NamedTuple

ERROR = "Error"
WARNING = "Warning"

CATEGORIES = ("Development", "Pre-production", "Production")
APPROVAL_MODES = ("all-approvers", "single-approver", "unattended")
BUILD_PLATFORMS = ("linux/amd64", "linux/arm64")
ENVIRONMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
URL_PATH = re.compile(r"/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*")
ACCOUNT_ID = re.compile(r"[0-9]{12}")
PLACEHOLDER = re.compile(r"replace-with-|todo", re.IGNORECASE)
SETTINGS_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
SUITE_NAME = re.compile(r"[a-z0-9-]{1,32}")
MAX_SUITES = 15

# Settings file version -> the field paths it introduced. "[]" stands for every
# entry of a list. A new field goes under a new version, never an existing one;
# tests/test_settings_checker.py fails if a field the rules read is missing.
SETTINGS_VERSIONS = {
    "1.0": (
        "version",
        "service",
        "service.name",
        "service.owner_team",
        "service.language",
        "service.test_command",
        "environments",
        "environments[].name",
        "environments[].category",
        "environments[].account_id",
        "environments[].role_name",
        "environments[].region",
        "governance",
        "governance.approvers",
        "governance.retention_days",
        "verification",
        "verification.health_endpoint",
        "verification.timeout_seconds",
        "verification.db_check_required",
        "verification.custom_checks",
        "verification.custom_checks[].name",
        "verification.custom_checks[].command",
        "verification.custom_checks[].timeout_seconds",
        "verification.custom_checks[].allow_failure",
        "deploy",
        "deploy.production",
        "deploy.production.approval_mode",
        "deploy.production.exception_id",
    ),
    "1.1": (
        "service.test",
        "service.test.setup",
        "service.test.suites",
        "service.test.suites[].name",
        "service.test.suites[].command",
        "service.test.collect",
        "service.test.final",
        "service.test.final.name",
        "service.test.final.command",
    ),
    "1.2": (
        "build",
        "build.platform",
    ),
}


def parse_version(text: str) -> tuple:
    return tuple(int(part) for part in text.split("."))


def is_newer(version: tuple, than: tuple) -> bool:
    """Compare versions as numbers by part, treating missing parts as zero."""
    width = max(len(version), len(than))
    pad = lambda numbers: numbers + (0,) * (width - len(numbers))
    return pad(version) > pad(than)


LATEST_SETTINGS_VERSION = max(SETTINGS_VERSIONS, key=parse_version)
SUPPORTED_SETTINGS_VERSION = parse_version(LATEST_SETTINGS_VERSION)
FIELD_VERSIONS = {field: version for version, fields in SETTINGS_VERSIONS.items() for field in fields}


class Rule(NamedTuple):
    id: str
    severity: str
    summary: str
    why: str
    check: Callable


RULES = []


def rule(rule_id: str, severity: str, summary: str, why: str):
    def register(check):
        RULES.append(Rule(rule_id, severity, summary, why, check))
        return check

    return register


def is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_single_line(value) -> bool:
    return is_text(value) and "\n" not in value and "\r" not in value


def is_whole_number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_positive(value) -> bool:
    return is_whole_number(value) and value > 0


def is_boolean(value) -> bool:
    return isinstance(value, bool)


def is_valid_account_id(value) -> bool:
    return is_text(value) and ACCOUNT_ID.fullmatch(value) is not None and value != "0" * 12


def is_approver_list(value) -> bool:
    return isinstance(value, list) and bool(value) and all(is_text(item) for item in value)


def is_relative_path(value) -> bool:
    """A non-empty path that stays inside the repository: not absolute and with no ".." part."""
    return (
        is_single_line(value)
        and not value.startswith(("/", "\\", "~"))
        and re.match(r"[A-Za-z]:", value) is None
        and ".." not in re.split(r"[/\\]", value)
    )


def one_of(options):
    return lambda value: isinstance(value, str) and value in options


def matches(pattern):
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def _key(field: str) -> str:
    return field.rsplit(".", 1)[-1]


def _walk_strings(value, field: str, seen=None):
    """Yield (field, value) for every string leaf reachable from value.

    Tracks container ids on the current path (not globally) so a cyclic YAML
    alias cannot recurse forever, while a value legitimately shared by more
    than one non-cyclic alias is still visited at each of its locations.
    """
    if seen is None:
        seen = set()
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        container_id = id(value)
        if container_id in seen:
            return
        seen = seen | {container_id}
        for key, item in value.items():
            yield from _walk_strings(item, f"{field}.{key}" if field else str(key), seen)
    elif isinstance(value, list):
        container_id = id(value)
        if container_id in seen:
            return
        seen = seen | {container_id}
        for index, item in enumerate(value):
            yield from _walk_strings(item, f"{field}[{index}]", seen)


class Report:
    """Collects the problems that one rule finds."""

    def __init__(self, rule: Rule):
        self.rule = rule
        self.problems = []

    def problem(self, field: str, message: str) -> None:
        self.problems.append(
            {"field": field, "severity": self.rule.severity, "message": message, "rule": self.rule.id}
        )

    def value(self, parent: dict, field: str, valid, message: str, required: bool = True) -> None:
        """Report field if it is missing (when required) or not valid."""
        key = _key(field)
        if key not in parent:
            if required:
                self.problem(field, "is required")
        elif not valid(parent[key]):
            self.problem(field, message)

    def section(self, parent: dict, field: str, required: bool = True):
        """Return the mapping at field, or None after reporting why it can't be used."""
        key = _key(field)
        if key not in parent:
            if required:
                self.problem(field, "is required")
            return None
        if not isinstance(parent[key], dict):
            self.problem(field, "must be a mapping")
            return None
        return parent[key]

    def entries(self, parent: dict, field: str, required: bool = True) -> list:
        """Return (field, mapping) for each entry of the list at field, reporting entries that aren't mappings."""
        key = _key(field)
        if key not in parent:
            if required:
                self.problem(field, "is required")
            return []
        if not isinstance(parent[key], list):
            self.problem(field, "must be a list")
            return []
        found = []
        for index, entry in enumerate(parent[key]):
            entry_field = f"{field}[{index}]"
            if isinstance(entry, dict):
                found.append((entry_field, entry))
            else:
                self.problem(entry_field, "must be a mapping")
        return found


def check(settings: dict) -> list:
    """Return every problem the rules find, in rule order.

    When several rules report the same problem, such as a missing section that
    each of them needs, it is reported once: with the highest severity and the
    rule IDs listed together, for example "CHK-02, CHK-11".
    """
    problems = {}
    for each in RULES:
        report = Report(each)
        each.check(settings, report)
        for problem in report.problems:
            key = (problem["field"], problem["message"])
            if key not in problems:
                problems[key] = problem
                continue
            existing = problems[key]
            existing["rule"] = ", ".join(sorted({*existing["rule"].split(", "), problem["rule"]}))
            if problem["severity"] == ERROR:
                existing["severity"] = ERROR
    return list(problems.values())


# version


@rule(
    "CHK-01",
    WARNING,
    summary="`version` is present and a string.",
    why="The version tells the checker which fields the file may use.",
)
def version(settings, report):
    report.value(settings, "version", lambda value: isinstance(value, str), 'must be text in quotes, for example "1.0"')


@rule(
    "CHK-14",
    ERROR,
    summary=(
        "`version` is not newer than this pipeline release supports (see Settings file versions in the consumer guide), "
        "and no field from a newer version than the file's `version` is used. Versions are compared as numbers by part, "
        "so 1.10 is newer than 1.9. Applies to every settings file; CHK-01 still only warns when `version` isn't text."
    ),
    why="A file written for a newer pipeline would otherwise be checked and run with rules that cannot apply to it.",
)
def supported_version(settings, report):
    value = settings.get("version")
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return  # Reported by CHK-01.
    text = str(value).strip()
    if SETTINGS_VERSION.fullmatch(text) is None:
        return  # Reported by CHK-01 only when it is not text.
    parts = parse_version(text)
    if is_newer(parts, SUPPORTED_SETTINGS_VERSION):
        report.problem("version", f"{text} is newer than this pipeline supports (up to {LATEST_SETTINGS_VERSION})")
    for field, introduced in _fields_newer_than(settings, parts):
        report.problem(field, f"needs settings file version {introduced} or later")


def _fields_newer_than(value, version: tuple, path: str = "", field: str = "", seen=None):
    """Yield (field, version) for each registered field introduced after version.

    Fields inside a reported field are not reported again. Like _walk_strings,
    it tracks containers on the current path so a cyclic YAML alias cannot
    recurse forever.
    """
    if seen is None:
        seen = set()
    if isinstance(value, dict):
        if id(value) in seen:
            return
        seen = seen | {id(value)}
        for key, item in value.items():
            key_path = f"{path}.{key}" if path else str(key)
            key_field = f"{field}.{key}" if field else str(key)
            introduced = FIELD_VERSIONS.get(key_path)
            if introduced is not None and is_newer(parse_version(introduced), version):
                yield key_field, introduced
            else:
                yield from _fields_newer_than(item, version, key_path, key_field, seen)
    elif isinstance(value, list):
        if id(value) in seen:
            return
        seen = seen | {id(value)}
        for index, item in enumerate(value):
            yield from _fields_newer_than(item, version, f"{path}[]", f"{field}[{index}]", seen)


# service


@rule(
    "CHK-02",
    WARNING,
    summary="`service.name`, `owner_team` and `language` are present.",
    why="Reports and run records need to say which service and team a run belongs to.",
)
def service_details(settings, report):
    service = report.section(settings, "service")
    if service is not None:
        for key in ("name", "owner_team", "language"):
            report.value(service, f"service.{key}", is_text, "must not be empty")


@rule(
    "CHK-11",
    ERROR,
    summary="`service.test_command`, when set, is a non-empty, single-line string.",
    why="The Test stage runs the command as one line, so an empty or multi-line value cannot run as intended.",
)
def test_command(settings, report):
    service = report.section(settings, "service")
    if service is not None:
        # CHK-15 reports when neither test_command nor test is set.
        report.value(
            service, "service.test_command", is_single_line, "must be a single line, not empty", required=False
        )


@rule(
    "CHK-15",
    ERROR,
    summary="Exactly one of `service.test` and `service.test_command` is set.",
    why="Two ways to test would leave it unclear which one the Test stage runs.",
)
def one_way_to_test(settings, report):
    service = settings.get("service")
    if not isinstance(service, dict):
        return  # Reported by CHK-02 and CHK-11.
    has_test, has_test_command = "test" in service, "test_command" in service
    if has_test and has_test_command:
        report.problem("service", "set only one of test and test_command, not both")
    elif not has_test and not has_test_command:
        report.problem("service", "set one of test and test_command")


def _test_block(settings):
    """Return the service.test mapping, or None when it is absent or not a mapping."""
    service = settings.get("service")
    test = service.get("test") if isinstance(service, dict) else None
    return test if isinstance(test, dict) else None


def _suite_names(test) -> set:
    suites = test.get("suites")
    entries = suites if isinstance(suites, list) else []
    return {entry["name"] for entry in entries if isinstance(entry, dict) and isinstance(entry.get("name"), str)}


NAME_MESSAGE = "must be 1 to 32 lowercase letters, digits and hyphens"


@rule(
    "CHK-16",
    ERROR,
    summary=(
        "When `service.test` is set: 1 to 15 `suites`; each suite `name` is 1 to 32 lowercase letters, digits and hyphens, "
        "and unique; `final.name` has the same format and differs from every suite name."
    ),
    why="Suite names become job and artifact names, so they must be valid, unique and bounded.",
)
def test_suites(settings, report):
    service = settings.get("service")
    if not isinstance(service, dict) or "test" not in service:
        return
    test = report.section(service, "service.test")
    if test is None:
        return
    suites = report.entries(test, "service.test.suites")
    if isinstance(test.get("suites"), list) and not 1 <= len(test["suites"]) <= MAX_SUITES:
        report.problem("service.test.suites", f"must have 1 to {MAX_SUITES} suites")
    names = set()
    for field, suite in suites:
        report.value(suite, f"{field}.name", matches(SUITE_NAME), NAME_MESSAGE)
        name = suite.get("name")
        if isinstance(name, str) and SUITE_NAME.fullmatch(name):
            if name in names:
                report.problem(f"{field}.name", f"'{name}' is used by more than one suite")
            names.add(name)
    final = report.section(test, "service.test.final", required=False)
    if final is not None:
        report.value(final, "service.test.final.name", matches(SUITE_NAME), NAME_MESSAGE)
        name = final.get("name")
        if isinstance(name, str) and name in names:
            report.problem("service.test.final.name", "must differ from every suite name")


@rule(
    "CHK-17",
    ERROR,
    summary=(
        "When `service.test` is set: `setup` (if set), every suite `command` and `final.command` are single, "
        "non-empty lines."
    ),
    why="Each command runs as one line, so an empty or multi-line value cannot run as intended.",
)
def test_commands(settings, report):
    test = _test_block(settings)
    if test is None:
        return  # Reported by CHK-16.
    message = "must be a single line, not empty"
    report.value(test, "service.test.setup", is_single_line, message, required=False)
    suites = test.get("suites")
    for index, suite in enumerate(suites if isinstance(suites, list) else []):
        if isinstance(suite, dict):  # Other entries are reported by CHK-16.
            report.value(suite, f"service.test.suites[{index}].command", is_single_line, message)
    final = test.get("final")
    if isinstance(final, dict):
        report.value(final, "service.test.final.command", is_single_line, message)


def _path_list(report, parent, field, valid, message, required):
    """Report field if it is not a list of valid items; a required list must also be non-empty."""
    report.value(
        parent,
        field,
        lambda value: isinstance(value, list) and (not required or bool(value)) and all(valid(item) for item in value),
        message,
        required=required,
    )


@rule(
    "CHK-18",
    ERROR,
    summary="When `service.test` is set: `collect` holds relative paths inside the repository, with no `..`.",
    why="Collected files must come from the checked-out repository, never from elsewhere on the runner.",
)
def test_paths(settings, report):
    test = _test_block(settings)
    if test is None:
        return  # Reported by CHK-16.
    paths_message = "must be a list of relative paths inside the repository, without '..'"
    _path_list(report, test, "service.test.collect", is_relative_path, paths_message, required=False)


# build


@rule(
    "CHK-19",
    ERROR,
    summary=(
        "`build.platform`, if set, is `linux/amd64` or `linux/arm64`. Both `build` and `build.platform` are optional "
        "(settings file version 1.2); the default is `linux/amd64`."
    ),
    why="Build runs on a native runner for each supported platform, so any other value has nowhere to run.",
)
def build_platform(settings, report):
    build = report.section(settings, "build", required=False)
    if build is not None:
        report.value(
            build,
            "build.platform",
            one_of(BUILD_PLATFORMS),
            "must be one of " + ", ".join(BUILD_PLATFORMS),
            required=False,
        )


# environments


@rule(
    "CHK-03",
    ERROR,
    summary=(
        "Each environment has `name`, `category`, `account_id`, `role_name` and `region`, and `category` is valid. "
        "Names must be unique and contain only letters, numbers, `.`, `_` and `-`. "
        "`account_id` must be a 12-digit string, not all zeros."
    ),
    why="Deployments target environments by these fields, and names are used in GitHub environment names.",
)
def environment_fields(settings, report):
    names = set()
    for field, environment in report.entries(settings, "environments"):
        report.value(
            environment,
            f"{field}.name",
            matches(ENVIRONMENT_NAME),
            "must start with a letter or number and use only letters, numbers, '.', '_' and '-'",
        )
        report.value(environment, f"{field}.category", one_of(CATEGORIES), "must be one of " + ", ".join(CATEGORIES))
        report.value(
            environment,
            f"{field}.account_id",
            is_valid_account_id,
            "must be a 12-digit string, for example \"123456789012\", and not all zeros",
        )
        for key in ("role_name", "region"):
            report.value(environment, f"{field}.{key}", is_text, "must not be empty")

        name = environment.get("name")
        if isinstance(name, str) and name:
            if name in names:
                report.problem(f"{field}.name", f"'{name}' is used by more than one environment")
            names.add(name)


@rule(
    "CHK-04",
    ERROR,
    summary="Every category (Development, Pre-production, Production) has at least one environment.",
    why="Every release passes through all three categories, so each needs somewhere to deploy.",
)
def every_category_mapped(settings, report):
    environments = settings.get("environments")
    entries = environments if isinstance(environments, list) else []
    mapped = {entry.get("category") for entry in entries if isinstance(entry, dict)}
    for category in CATEGORIES:
        if category not in mapped:
            report.problem("environments", f"no environment is in the {category} category")


# governance


# The owner team stands in for the platform approver configuration until that exists.
@rule(
    "CHK-05",
    ERROR,
    summary="`governance.approvers` is a non-empty list that includes `service.owner_team` (ignoring case).",
    why="A production release needs approvers, and the owning team must always be one of them.",
)
def approvers(settings, report):
    governance = report.section(settings, "governance")
    if governance is not None:
        report.value(
            governance, "governance.approvers", is_approver_list, "must be a list of at least one approver group"
        )
        approver_list = governance.get("approvers")
        service = settings.get("service")
        owner_team = service.get("owner_team") if isinstance(service, dict) else None
        # A missing or blank owner_team is CHK-02's to report.
        if is_approver_list(approver_list) and is_text(owner_team):
            if owner_team.strip().casefold() not in {item.strip().casefold() for item in approver_list}:
                report.problem("governance.approvers", f"must include service.owner_team ('{owner_team}')")


@rule(
    "CHK-06",
    WARNING,
    summary="`governance.retention_days` is an integer greater than zero.",
    why="Retention sets how long run records are kept, and zero or a non-number has no meaning.",
)
def retention_days(settings, report):
    governance = report.section(settings, "governance")
    if governance is not None:
        report.value(
            governance, "governance.retention_days", is_positive, "must be a whole number greater than zero"
        )


# verification


# Both fields are optional; when missing, the defaults apply.
@rule(
    "CHK-07",
    ERROR,
    summary=(
        "`verification.health_endpoint`, if set, is a URL path starting with `/`; `verification.timeout_seconds`, "
        "if set, is an integer greater than zero. Both are optional; when missing, the defaults apply."
    ),
    why="Verify calls this path with this timeout, so a malformed value would make every check fail.",
)
def health_check(settings, report):
    verification = report.section(settings, "verification", required=False)
    if verification is None:
        return
    report.value(
        verification,
        "verification.health_endpoint",
        matches(URL_PATH),
        "must be a URL path starting with '/'",
        required=False,
    )
    report.value(
        verification,
        "verification.timeout_seconds",
        is_positive,
        "must be a whole number greater than zero",
        required=False,
    )


@rule(
    "CHK-12",
    WARNING,
    summary="`verification.db_check_required` is an explicit boolean.",
    why="Whether a database check is needed should be a clear decision, not a default.",
)
def db_check_required(settings, report):
    verification = report.section(settings, "verification")
    if verification is not None:
        report.value(verification, "verification.db_check_required", is_boolean, "must be true or false")


@rule(
    "CHK-08",
    ERROR,
    summary="Each custom check has a non-empty `name` and `command`, and an explicit boolean `allow_failure`.",
    why="Whether a failing check blocks a release must be stated, not assumed.",
)
def custom_checks(settings, report):
    verification = settings.get("verification")
    if not isinstance(verification, dict):
        return  # Reported by CHK-07.
    for field, custom_check in report.entries(verification, "verification.custom_checks", required=False):
        for key in ("name", "command"):
            report.value(custom_check, f"{field}.{key}", is_text, "must not be empty")
        report.value(custom_check, f"{field}.timeout_seconds", is_whole_number, "must be a whole number", required=False)
        report.value(custom_check, f"{field}.allow_failure", is_boolean, "must be true or false")


# deploy


@rule(
    "CHK-09",
    ERROR,
    summary="`deploy.production.approval_mode` is `all-approvers`, `single-approver` or `unattended`.",
    why="The production approval gate follows this mode, so an unknown value cannot be enforced.",
)
def approval_mode(settings, report):
    deploy = report.section(settings, "deploy")
    production = report.section(deploy, "deploy.production") if deploy is not None else None
    if production is not None:
        report.value(
            production,
            "deploy.production.approval_mode",
            one_of(APPROVAL_MODES),
            "must be one of " + ", ".join(APPROVAL_MODES),
        )


@rule(
    "CHK-10",
    ERROR,
    summary="When `approval_mode` is `unattended`, `exception_id` is non-empty.",
    why="Skipping human approval is allowed only under an approved Architecture Exception.",
)
def unattended_exception(settings, report):
    deploy = settings.get("deploy")
    production = deploy.get("production") if isinstance(deploy, dict) else None
    if (
        isinstance(production, dict)
        and production.get("approval_mode") == "unattended"
        and not is_text(production.get("exception_id"))
    ):
        report.problem("deploy.production.exception_id", "is required when approval_mode is unattended")


# whole file


@rule(
    "CHK-13",
    WARNING,
    summary=(
        "No value anywhere in the settings file contains template placeholder text "
        "(`replace-with-` or `TODO`, matched case-insensitively)."
    ),
    why="Placeholder text means the template was copied but not filled in.",
)
def no_placeholder_text(settings, report):
    for field, value in _walk_strings(settings, ""):
        if PLACEHOLDER.search(value):
            report.problem(field, "contains template placeholder text")
