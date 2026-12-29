# Using the shared pipeline

This guide is for service teams adopting the pipeline. For the settings
contract, rules and checker options, see the
[settings rules](settings-rules.md) and the
[settings checker reference](../packages/settings-checker/README.md).

The standard itself, the decision records and the architecture sit in
Confluence. This guide is how a team meets the standard; Confluence is what
the standard requires. Where the two disagree, Confluence is the source.

## Prerequisites

The platform repository's Actions access must be set to organisation level
(Settings, Actions, General, Access). GitHub can then fetch the release's
pinned composite actions for consumers without a separate checkout token.

Use the floating major tag (`@v1`) for automatic updates, or an exact version
tag (for example `@v1.0.0`) for a fixed release. `@v0` stays on the last 0.x
release and no longer receives updates; callers on `@v0` should move to `@v1`.

## Add a caller

Create `.github/workflows/pipeline.yml` in the service repository. See the
[tested example caller](examples/caller-workflow.yml) for a complete file,
including the `contents: read` and `id-token: write` permissions Deploy needs
for OIDC and the optional `settings_path` input.

The [app-template caller](../packages/app-template/.github/workflows/pipeline.yml)
uses the same `uses:` reference. The workflow reference must be literal.

### Required: `secrets: inherit` (pipeline release 1.5.0)

Every caller must add `secrets: inherit` to the job that calls the pipeline.
This is a required change for existing callers: without it the Scan step
fails, and so does the run.

Why: the Scan step runs Snyk Code, which needs `SNYK_TOKEN`. Platform owns
that token as a GitHub organisation secret ([ADR 0009](adr/0009-scan-stage-mvp.md)),
so a service holds no secret of its own and passes nothing explicitly.

What the pipeline does with it: `secrets: inherit` hands the pipeline all of
the caller's secrets, but the pipeline uses only `SNYK_TOKEN`, in the Scan
step only. No other step reads it, and the pipeline does not print or store
it.

## Scan

The Scan step runs two scans, a secrets scan and a code scan. Each adds an
entry to the run record's `scan_results`, secrets first.

The step shows as "Scan (secrets)" and "Scan (code)", which run in parallel,
with "Scan" as the overall result. Branch protection should require "Scan".

### Secrets scan (blocking)

Gitleaks looks for secrets in the changed lines. It blocks: any finding fails
the step, because a leaked secret needs no severity judgement. Every finding
counts as `high`. It scans:

- pull requests: the commits from the base to the head of the pull request;
- pushes: the commits the push adds. A new branch scans only the pushed commit;
- anything else (such as a manual run): only the current commit.

Gitleaks runs with its default rules and redacts every secret. The job summary
shows only the file, line, commit and rule ID of each finding (the first 20,
then a count of the rest), never the secret. The report is neither uploaded nor
printed. A scan that cannot run, or whose report cannot be read, fails the
step.

False positive: add a `gitleaks:allow` comment on the line, list the finding's
fingerprint in `.gitleaksignore`, or configure rules in `.gitleaks.toml`.
Gitleaks reads all three from the repository by default. Review them like any
code; we recommend CODEOWNERS for `.gitleaks.toml` and `.gitleaksignore`.

A real leak must be **rotated**. Removing the commit does not make the secret
safe, because it has already been exposed.

### Code scan (advisory)

The code scan runs Snyk Code over the repository's source. It runs in
advisory mode: the run record's `scan_results` lists the findings by severity
(`high`, `medium`, `low`; Snyk Code has no Critical), and findings never stop
a run. A scan that cannot run fails the step; it is never counted as a pass.
`would_block` shows whether blocking mode would have failed the run. The
Scan step is skipped under `act`. Dependabot pull requests get the token
through the Dependabot organisation secret; pull requests from forks get no
secrets, so Scan fails there.

## Configure the service

Start with the [app-template settings](../packages/app-template/.github/pipeline-settings.yml)
at `.github/pipeline-settings.yml`. Replace placeholder service information,
accounts, roles and approvers with the service's values. Provide at least one
environment in each of Development, Pre-production and Production.

The Check step flags unreplaced placeholders and malformed account IDs, so
copying the template without editing it does not pass unnoticed: each
`account_id` must be the service's real 12-digit account ID, not all zeros
(CHK-03), and no field may still contain `replace-with-` or `TODO` text
(CHK-13, a warning).

`service.test_command` must be a non-empty, single-line command. The template's
`python3 -m unittest discover -s tests -v` runs a placeholder test: replace the
placeholder with the service's real tests. The
[sample app](../sample-app/README.md) shows a working example.

### Settings file versions

The `version` field at the top of your settings file says which settings it
uses. It's separate from the pipeline release you call (for example `@v1` or
`v1.3.0`).

| `version` | Adds | Needs pipeline release | ADR |
| --- | --- | --- | --- |
| `"1.0"` | The original settings | Any v1 | — |
| `"1.1"` | `service.test`: named suites, setup, collect, final | The release that adds structured tests | [0007](adr/0007-structured-test-settings.md) |
| `"1.2"` | `build.platform`: the image platform, `linux/amd64` (default) or `linux/arm64` | The release that adds `build.platform` | [0010](adr/0010-arm64-build-platform.md) |

Use the lowest version that covers the settings you use. A version newer than
the pipeline release supports fails Check (CHK-14).

Using a field from a newer version than your `version` fails Check (CHK-14).

### Build platform (settings file version 1.2)

`build.platform` sets the platform of the container image the Build step
produces: `linux/amd64` (the default) or `linux/arm64`. Any other value fails
Check (CHK-19).

```yaml
version: "1.2"
build:
  platform: linux/arm64
```

Build runs on a native arm64 runner (`ubuntu-24.04-arm`) for `linux/arm64`.
Deploy and Verify still run on x86 runners, and nothing yet proves an arm64
image runs at deploy time. The run record's top-level `build.platform` shows the
platform built, or `null` when Build did not run (for example on pull requests).
Pull requests never build, so an arm64 build is first exercised on `main`.
The Dockerfile's base images must support `linux/arm64`, or an arm64 build
fails.
`ubuntu-24.04-arm` runners must be enabled for the repository. If they aren't,
the Build job waits in the queue instead of failing.

### Structured tests (settings file version 1.1)

For more than one command, use a `service.test` block instead of
`test_command` (set exactly one of them). `test_command` stays valid: it is
shorthand for one suite named `test`, with no setup or final step.
The [sample app](../sample-app/README.md) runs `unit` and `integration` suites
this way.

```yaml
version: "1.1"

service:
  test:
    setup: "python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    suites:
      - name: unit
        command: ".venv/bin/python -m pytest tests/unit --junitxml=test-results/unit.xml"
      - name: api
        command: ".venv/bin/python -m pytest tests/api --junitxml=test-results/api.xml"
    collect: [".coverage.*"]
    final:
      name: coverage
      command: ".venv/bin/python -m coverage combine && .venv/bin/python -m coverage report"
```

- **Suites** (1 to 15) always run in parallel, each as its own "Test (name)"
  job. To run commands in order, chain them in one suite. More than 10 suites
  needs pipeline release `v1.4.0` or later; earlier releases reject them at
  Check (CHK-16). This needs no new settings file version.
- **Setup.** `setup` runs at the start of each suite job and of the final
  step. `collect` paths are relative to the service directory and can't
  contain `..`.
- **Collect and final.** Each suite uploads the `collect` files. `final` is a
  command that runs once every suite has passed, with all the collected files
  downloaded into the service directory. Use it to combine coverage, merge
  reports or apply a quality gate, without running the tests again. The
  pipeline treats it like a suite and never by its name.
- **Reports.** Each suite and the final step is timed by the pipeline. Its job
  summary has one line with the result, duration, runtime, counts and coverage
  when known. See [Test reports](#test-reports).
- **One result.** The Test step passes only if every suite and the final step
  pass. The run record's `steps.test` keeps that meaning, and `test_suites`
  lists each suite and the final step with its tests, failures, errors,
  duration and coverage. A step that never ran is `SKIPPED`.

#### Test reports

Two optional files in `test-results/` give a step more detail. Both are
conventions, not settings, and work the same for any suite or the final step:

- **JUnit XML**, `test-results/*.xml`. The job summary and the run record get
  the tests, failures, errors and duration (JUnit's duration wins over the
  pipeline's timing), and the job summary lists up to 10 failed tests with the
  first line of each message, and how many more there are. With pytest:
  `pytest --junitxml=test-results/<suite>.xml`
- **Cobertura XML**, `test-results/coverage.xml`. The root `line-rate` becomes
  the step's `coverage_percent` (one decimal place) in the run record and
  "Coverage: NN.N%" in the job summary. An unreadable file gives a warning and
  no percentage, never a failure. With coverage.py:
  `coverage xml -o test-results/coverage.xml`

Only files a step writes while it runs are read for that step, so the final
step's own files are reported, not the ones it downloaded from the suites. With
neither file, the step shows its result and its duration.

Every command is a single line. The checker rules are CHK-14 to CHK-18 in the
[settings rules](settings-rules.md). See the
[tested example](examples/pipeline-settings.yml) and the
[decision record](adr/0007-structured-test-settings.md).

### Test runtime

The Test step sets up a language runtime before running `test_command` (or each suite, and the setup), based
on `service.language`. The runner has no particular version pre-installed, so
the service must declare the version it needs:

| `service.language` | Version file in the service directory | Runtime |
| --- | --- | --- |
| `python` | `.python-version` | `actions/setup-python` |
| `node` | `.nvmrc`, or `.node-version` | `actions/setup-node` |

`python` and `node` are the only accepted values. Matching ignores case and
surrounding whitespace. If the language is `python` or `node` and its version
file is missing, the Test step fails and names the file to add. Any other
value, or no value at all, sets up no runtime: the Test step logs a warning
and runs `test_command` on the runner as it is, so the command must rely only
on what the runner already provides.

The workflow uses `.github/pipeline-settings.yml` by default. For a service in a
subdirectory, set the reusable workflow's `settings_path` input to its settings
file. If no input or root settings file is present, the workflow accepts exactly
one `*/.github/pipeline-settings.yml` file. The test command runs from the
service directory.

Check settings locally before onboarding:

```bash
pip install -r packages/settings-checker/requirements.txt
python3 packages/settings-checker/checker.py ../my-service
```

Run these commands from a checkout of this platform repository. The checker
reports errors and warnings; its default mode fails on errors. Use `--strict`
to fail on warnings too. See the [checker reference](../packages/settings-checker/README.md)
for the complete contract and options.

## What the pipeline does

The Check step validates settings, then the pipeline sets up the service's
language runtime and runs the configured tests (`test_command`, or the suites
of a `test` block) and the Scan step, which scans for secrets (blocking) and runs Snyk Code
in advisory mode (see [Scan](#scan)).
Pushes additionally build, deploy and verify the service; pull requests stop
after Scan, so they never build an image or deploy. It records a run report
and passes the full-commit-SHA image tag to each deployment. Deployments
within each category run one at a time in settings order. Pushes deploy to
Development; Pre-production and Production run only on pushes to `main`.

<!-- TODO: Pull requests may deploy to an ephemeral environment in future. -->

## Production approval

After Pre-production, the pipeline stops and waits for people to approve
before it deploys to Production. The Production deploy runs only after every
approval succeeds. A rejected, cancelled or failed approval never lets it run.
Pull requests never reach this point: only a push to `main` does.

To set it up: choose a mode, set it in your settings, create the GitHub
environments, grant `actions: read` in the caller, then work through the
[checklist](#checklist-before-the-first-merge-to-main). Run record fields and
error messages are in the [reference](#production-approval-reference) at the end.

### Choose a mode

Set `deploy.production.approval_mode`. The Settings Check tool requires the
field (CHK-09). The default mode is `all-approvers`.

| Mode | Use it when | Approval gates |
| --- | --- | --- |
| `all-approvers` (default) | Every approver group must sign off. | One per group, run in parallel. |
| `single-approver` | One sign-off from any of the groups is enough. | One, shared by all groups. |
| `unattended` | Production must deploy with no human pause. | None. |

`unattended` needs `deploy.production.exception_id` (CHK-10). Get an approved
Architecture Exception first and use its ID. The Settings Check tool only
checks that the field is not blank. It does not check that the exception was
approved. The pipeline records the ID in the run record.

### Settings

`governance.approvers` lists the approver groups. It must be a non-empty list
and must include `service.owner_team` (CHK-05). Names are compared ignoring
case. The owner team stands in for the platform approver configuration until
that exists.

Group names become part of a GitHub environment name. Use only letters,
digits, `.`, `_` and `-`, starting with a letter or digit, at most 235
characters. A name that is listed twice, ignoring case, fails Check.

```yaml
service:
  owner_team: "platform-leads"
governance:
  approvers: ["platform-leads", "security-leads"]
deploy:
  production:
    approval_mode: "all-approvers"   # or "single-approver" or "unattended"
    # exception_id: "EXC-0001"       # unattended only: your approved Architecture Exception ID
```

Only `approval_mode` and `exception_id` change between modes.
`service.owner_team` and `governance.approvers` must pass CHK-05 in every mode.

### Create the GitHub environments

Do this in the service repository before the first run on `main`. You need
`admin` access to the repository.

Required reviewers work on a public repository, or on a private or internal
repository on GitHub Team or Enterprise. See GitHub's
[environments documentation](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

1. Work out the environment names:

   | Mode | Environments to create |
   | --- | --- |
   | `all-approvers` | One per group in `governance.approvers`: `production-approval-<group>`. For `platform-leads`, that is `production-approval-platform-leads`. |
   | `single-approver` | One: `production-approval`. |
   | `unattended` | None. |

   Names are not case sensitive.
2. In the repository, go to **Settings**, then **Environments**, then
   **New environment**. Enter the name.
3. Select **Required reviewers**. Add the GitHub team for the group as the
   required reviewer. For `single-approver`, add the GitHub team for each group
   that may approve. GitHub allows up to 6 people or teams per environment. A
   team counts as one. Only one of the reviewers needs to approve.
4. Select **Prevent self-review**, then **Save protection rules**.
5. Repeat for each environment.

Prevent self-review must be on. The person who triggered the run cannot
approve it. On `main` that is the person who pushed or merged. So each
reviewer team needs at least two people, or nobody can approve that person's
change.

Administrators can bypass an environment's protection rules unless you turn
that off. The guard only warns about this. It does not fail the run. To close
the gap, clear **Allow administrators to bypass configured protection rules**
on each approval environment.

The guard checks, for each environment it expects:

- the environment exists;
- it has at least one required reviewer;
- a required-reviewers rule has Prevent self-review on;
- administrators cannot bypass it (a warning only).

The guard does not check who the reviewers are, whether they are teams, or
whether a team matches its group.

### Grant permissions in the caller workflow

The caller workflow must grant `actions: read`, as the
[example caller](examples/caller-workflow.yml) does. It also needs
`contents: read` and `id-token: write`. Keep `actions: read` in every mode.
Under `unattended` nothing reads the API, but the example grants it so a
change of mode needs no workflow change.

- The approval guard uses `actions: read` to read the environment settings. It
  fails the run before Production without it.
- The report job uses it to read the approval history. Without it the run
  record is still written, but it has `approvals_unavailable: true` and no
  approver details.

### What happens in a run

1. The pipeline runs Check, Test, Scan, Build, Development and
   Pre-production on its own.
2. The approval guard runs. If an environment is missing or unprotected, the
   run fails here, before Production.
3. The run shows "Waiting" with one gate per environment. Under `all-approvers`
   the gates wait in parallel. Under `unattended` there is no pause.
4. A reviewer opens the run and uses **Review deployments**. Only the people
   or teams set as required reviewers on that environment can approve. Anyone
   else cannot. The person who triggered the run cannot approve it.
5. Under `all-approvers`, each group approves its own environment, and one
   reviewer per group is enough. Production runs when all groups have
   approved.
6. Each approval writes a `[STEP: APPROVAL]` line to the log naming its group.

Time limit:

- An approval given more than 24 hours after the gate opened is refused. The
  leg fails with "Approval expired", and Production does not run. To try
  again, start a new run (a push to `main`), or use "Re-run all jobs".
  "Re-run failed jobs" reuses the original gate time and expires again.
- The run is not cancelled automatically. A run nobody acts on stays waiting,
  up to GitHub's own limit. Cancel stale runs yourself.
- A newer run of the same service replaces an older run still waiting at the
  same gate. "Same service" means the same repository and the same
  `settings_path`. A run for a different settings file in the same repository
  is not replaced.

If a reviewer rejects, the other waiting gates are cancelled and Production
does not run.

### Checklist before the first merge to `main`

- [ ] `governance.approvers` lists the groups and includes `service.owner_team`.
- [ ] `deploy.production.approval_mode` is set. For `unattended`, an approved
      exception ID is in `deploy.production.exception_id`.
- [ ] The approval environments exist, named as in the table above.
- [ ] Each has the group's GitHub team as a required reviewer.
- [ ] Prevent self-review is on, and each team has at least two people.
- [ ] The caller workflow grants `actions: read`, `contents: read` and
      `id-token: write`.
- [ ] The repository is public, or private or internal on GitHub Team or
      Enterprise, so required reviewers work.
- [ ] The people who can approve know that stale waiting runs need cancelling.

## Production approval reference

### What the run record shows

The top-level `schema_version` (currently `1`) is the first key. It identifies
the layout of the record, so anything that reads published records can tell
which layout it has. Adding fields to a layout keeps its number.

The top-level `build.platform` records the image platform built, or `null` when
Build did not run.

The `governance` block of
[run-record.json](examples/run-record.json) records the approval.
`approvers` has one entry per decision: `environment`, `groups`, `approver`,
`decision` and `timestamp`. `decision` is `approved`, `rejected` or `expired`.

| Case | `approval_mode` | `exception_id` | `approvers` |
| --- | --- | --- | --- |
| All groups approved | `all-approvers` | `null` | One `approved` entry per group. |
| One approval gate approved | `single-approver` | `null` | One `approved` entry. |
| No pause | `unattended` | The exception ID | Empty list. |
| Approval history could not be read | The mode | As above | `null`, with `approvals_unavailable: true`. |

How the timestamp is set: an approved or expired entry uses the time the
approval leg started, which is after the approval. A rejected entry uses the
time the leg ended.

When approval stops Production:

- `steps.deploy` is `FAILED`.
- The Production entries in `environments` are `SKIPPED`, with a
  `skipped_reason`.
- A rejected approval gives `approval rejected by <user> (<environment>)`.
- An expired approval gives `approval expired (<environment>)`. An entry is
  `expired` only when the leg started more than 24 hours after the gate
  opened.
- A failed guard gives `approval guard failed`, with no approver entries.
- An approved leg that failed for any other reason stays `approved`. The
  reason is `approval job failure` or `approval job cancelled`. The record
  does not guess why.

`simulated_stages` lists stages that are placeholders. See the
[README](../README.md#simulated-stages). `scan_results` has one entry per scan, secrets first
(`name`, `tool`, `tool_version`, `mode`, `result`, `high`, `medium`, `low`,
`would_block`); it is empty when the Scan step did not produce a result.

After a re-run, the record shows the approvals the GitHub API returns, which
may include approvals from earlier attempts of the same run.

#### Publishing to S3

Besides the workflow artifact, a run on `main` also publishes the record to S3
once the platform has a bucket configured. You change nothing in your caller.
The pipeline never overwrites a published record, and a failure to publish
never fails the run: the job summary says whether the record was published,
skipped or failed.

Publishing needs `id-token: write` in the caller workflow (the app-template
caller already has it). Without it, publishing is skipped and the run shows a
warning: add the permission to your caller.

### Troubleshooting

The text in angle brackets varies.

| Message | Where | Fix |
| --- | --- | --- |
| `governance.approvers must list at least one approver group` | Check | Add at least one group to `governance.approvers`. |
| `approver group '<name>' cannot be used in a GitHub environment name (letters, digits, '.', '_' and '-'; at most 235 characters)` | Check | Rename the group. |
| `approver group '<name>' is listed more than once (names are case-insensitive)` | Check | Remove the duplicate. |
| `governance.approvers – must be a list of at least one approver group (CHK-05)` | Settings Check tool | Make it a non-empty list of text values. |
| `governance.approvers – must include service.owner_team ('<team>') (CHK-05)` | Settings Check tool | Add the owner team to `governance.approvers`. |
| `deploy.production.approval_mode – is required (CHK-09)` | Settings Check tool | Set `deploy.production.approval_mode`. |
| `deploy.production.approval_mode – must be one of all-approvers, single-approver, unattended (CHK-09)` | Settings Check tool | Use one of the three modes. |
| `deploy.production.exception_id – is required when approval_mode is unattended (CHK-10)` | Settings Check tool | Add the approved exception ID. |
| `Cannot verify the approval environments: the token cannot read the repository's environment settings (HTTP <code>). Grant 'actions: read' to the caller workflow, and create each approval environment in the repository settings with required reviewers (and 'Prevent self-review' enabled).` | Approval guard | Add `actions: read` to the caller's `permissions`, and check that the environments exist. |
| `Cannot verify the approval environments: could not read environment settings after 3 attempts (<reason>)` | Approval guard | Re-run the run. If it keeps failing, check GitHub status. |
| `environment '<name>' does not exist. Create it with required reviewers.` | Approval guard | Create the environment with that name. |
| `environment '<name>' has no required reviewers.` | Approval guard | Add the group's GitHub team as a required reviewer. |
| `environment '<name>' does not prevent self-review. Enable 'Prevent self-review'.` | Approval guard | Select Prevent self-review on the environment. |
| `environment '<name>' lets administrators bypass its protection rules.` | Approval guard (warning) | Optional. Clear the administrator bypass option on the environment. |
| `<environment> was approved more than 24 hours after the gate opened (<time>). Start a new run, or use 'Re-run all jobs'. 'Re-run failed jobs' reuses the original gate time and expires again.` (title "Approval expired") | Approval check | Start a new run, or use "Re-run all jobs". Do not use "Re-run failed jobs". |
| `Invalid gate open time '<value>'; failing closed.` | Approval check | Start a new run. If it repeats, report it to the platform team. |
| `Approval details are unavailable (<reason>). Grant 'actions: read' to the caller workflow.` | Report (warning) | Add `actions: read` to the caller. The run record shows `approvals_unavailable: true` until you do. |
| `Gitleaks found N potential secrets in the changed lines. Rotate any real secret...` | Scan | Open the job summary for the file, line, commit and rule of each finding. Rotate any real secret: removing the commit does not make it safe. For a false positive, use `gitleaks:allow`, `.gitleaksignore` or `.gitleaks.toml` (see [Scan](#scan)). |
| `SNYK_TOKEN is empty, so Scan cannot run. Add "secrets: inherit" to the caller workflow.` | Scan | Add `secrets: inherit` to the caller job that calls the pipeline. Pull requests from forks never receive secrets, so Scan fails on them. Dependabot pull requests need the token as a Dependabot organisation secret. |
| Build stays queued with `build.platform: linux/arm64` | Build | The `ubuntu-24.04-arm` runner isn't enabled for the repository, so the job waits for a runner. Cancel the run and ask Platform to enable arm runners for the repository. |

For local development and limitations of the sample pipeline, see
[local development](local-development.md).
