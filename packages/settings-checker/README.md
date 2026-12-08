# Settings Checker

Checks a repository's `.github/pipeline-settings.yml` and reports whether it is
ready to onboard to the shared pipeline. Point it at a repository on your
machine to see what needs fixing before onboarding. The Check stage of the
standard pipeline runs the same tool on every pipeline run.

- `rules.py` holds every rule, grouped by settings section. Each rule has an
  ID, a severity (Error or Warning) and plain messages.
- `checker.py` reads the settings file, applies the rules, sets the exit code
  and writes the report.

## Usage

```bash
pip install -r packages/settings-checker/requirements.txt
python3 packages/settings-checker/checker.py [REPOSITORY] [--settings FILE] [--strict | --report-only] [--format text|json|markdown]
```

- `REPOSITORY` is the repository folder to check. It defaults to the current
  folder, and the checker reads `REPOSITORY/.github/pipeline-settings.yml`.
- `--settings FILE` checks that file instead.

For example:

```bash
python3 packages/settings-checker/checker.py ../my-service
python3 packages/settings-checker/checker.py --settings tests/fixtures/settings/warnings-only.yml --strict
```

### Modes

| Mode | Used by | Exits 1 when |
| --- | --- | --- |
| Default | Every pipeline run | Any error |
| `--strict` | Pre-gate and local runs | Any error or warning |
| `--report-only` | Readiness reports | Never; reports everything |

A settings file that is missing, is a folder, cannot be read or parsed, or is
not a YAML mapping is reported as an error. It fails in the default and `--strict` modes.

### Output

`--format` chooses the output. `text` (the default) is for people:

```text
Settings file: .github/pipeline-settings.yml
Not ready: 1 error, 1 warning

✗ service.test_command – must be a single line, not empty (CHK-11)
! governance.retention_days – must be a whole number greater than zero (CHK-06)
```

`✗` marks an error and `!` a warning. When several rules report the same
problem, such as a missing `service` or `governance` section, it is shown once,
with the highest severity of those rules and their IDs together, for example
`✗ service – is required (CHK-02, CHK-11)`. The settings are **Ready** when there are
no errors; warnings don't stop onboarding.

`markdown` writes the same report as a table; the Check stage adds it to the
job summary. `json` is for scripts:

```json
{
  "settings_file": ".github/pipeline-settings.yml",
  "ready": false,
  "exit_code": 1,
  "summary": { "errors": 1, "warnings": 0 },
  "problems": [
    {
      "field": "service.test_command",
      "severity": "Error",
      "message": "must be a single line, not empty",
      "rule": "CHK-11"
    }
  ]
}
```

A problem with the file itself has the file path as its `field`, and `rule` is
`null`. A problem reported by several rules has their IDs in one `rule` string,
for example `"CHK-02, CHK-11"`.

## Settings contract

See the [tested example](../../docs/examples/pipeline-settings.yml) for a
complete, valid settings file with every field commented: whether it's
required or optional, its default, and the rule ID that checks it.

## Rules

The [settings rules](../../docs/settings-rules.md) page lists every rule with
its ID, severity and reason. It is generated from `rules.py`.

The owner team stands in for the platform approver configuration (CHK-05) until
that configuration exists; the checker does not yet verify that each approver
group exists there.

## Changing a rule

1. Edit the rule in `rules.py`, or add a new function with an `@rule` ID,
   severity, `summary` and `why`.
2. Add failing and passing cases for it in `tests/test_settings_checker.py`.
3. Regenerate the rules page and commit it:
   `python3 packages/settings-checker/generate_rule_reference.py`. A test fails
   when `docs/settings-rules.md` is out of date.
4. For a new error rule, add a fixture in `tests/fixtures/settings/errors/`,
   named after the problem, and add its expected rule ID to
   `EXPECTED_FIXTURE_RULES` in the test.

## Fixtures and tests

`tests/fixtures/settings/` holds:

- `compliant.yml`: no errors or warnings;
- `warnings-only.yml`: warnings only;
- `unparseable.yml`: invalid YAML;
- `errors/`: one file per error rule, named after its problem (for example
  `missing-test-command.yml`). A unit test checks that each one reports only
  its expected rule.

The pre-gate runs the unit tests, and runs the checker against each fixture
to check its exit code. The unit tests also run `checker.py` as a script,
including on a terminal that can't show `✗`. There, the checker falls back to
`x` and `-`. To run them:

```bash
python3 -m unittest discover -s tests
```

Two `act` targets run the whole pipeline against settings problems:
`make test-pipeline-settings-errors` (an error fails Check) and
`make test-pipeline-settings-warnings` (warnings don't stop the run; uses
`tests/fixtures/warnings-only-service/`).
