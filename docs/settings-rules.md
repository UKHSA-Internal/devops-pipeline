# Settings rules

This page is generated from `packages/settings-checker/rules.py`. Do not edit it
by hand. After changing a rule, regenerate it with:

```bash
python3 packages/settings-checker/generate_rule_reference.py
```

| ID | Rule | Severity | Why |
| --- | --- | --- | --- |
| CHK-01 | `version` is present and a string. | Warning | The version tells the checker which fields the file may use. |
| CHK-02 | `service.name`, `owner_team` and `language` are present. | Warning | Reports and run records need to say which service and team a run belongs to. |
| CHK-03 | Each environment has `name`, `category`, `account_id`, `role_name` and `region`, and `category` is valid. Names must be unique and contain only letters, numbers, `.`, `_` and `-`. `account_id` must be a 12-digit string, not all zeros. | Error | Deployments target environments by these fields, and names are used in GitHub environment names. |
| CHK-04 | Every category (Development, Pre-production, Production) has at least one environment. | Error | Every release passes through all three categories, so each needs somewhere to deploy. |
| CHK-05 | `governance.approvers` is a non-empty list that includes `service.owner_team` (ignoring case). | Error | A production release needs approvers, and the owning team must always be one of them. |
| CHK-06 | `governance.retention_days` is an integer greater than zero. | Warning | Retention sets how long run records are kept, and zero or a non-number has no meaning. |
| CHK-07 | `verification.health_endpoint`, if set, is a URL path starting with `/`; `verification.timeout_seconds`, if set, is an integer greater than zero. Both are optional; when missing, the defaults apply. | Error | Verify calls this path with this timeout, so a malformed value would make every check fail. |
| CHK-08 | Each custom check has a non-empty `name` and `command`, and an explicit boolean `allow_failure`. | Error | Whether a failing check blocks a release must be stated, not assumed. |
| CHK-09 | `deploy.production.approval_mode` is `all-approvers`, `single-approver` or `unattended`. | Error | The production approval gate follows this mode, so an unknown value cannot be enforced. |
| CHK-10 | When `approval_mode` is `unattended`, `exception_id` is non-empty. | Error | Skipping human approval is allowed only under an approved Architecture Exception. |
| CHK-11 | `service.test_command`, when set, is a non-empty, single-line string. | Error | The Test stage runs the command as one line, so an empty or multi-line value cannot run as intended. |
| CHK-12 | `verification.db_check_required` is an explicit boolean. | Warning | Whether a database check is needed should be a clear decision, not a default. |
| CHK-13 | No value anywhere in the settings file contains template placeholder text (`replace-with-` or `TODO`, matched case-insensitively). | Warning | Placeholder text means the template was copied but not filled in. |
| CHK-14 | `version` is not newer than this pipeline release supports (see Settings file versions in the consumer guide), and no field from a newer version than the file's `version` is used. Versions are compared as numbers by part, so 1.10 is newer than 1.9. Applies to every settings file; CHK-01 still only warns when `version` isn't text. | Error | A file written for a newer pipeline would otherwise be checked and run with rules that cannot apply to it. |
| CHK-15 | Exactly one of `service.test` and `service.test_command` is set. | Error | Two ways to test would leave it unclear which one the Test stage runs. |
| CHK-16 | When `service.test` is set: 1 to 15 `suites`; each suite `name` is 1 to 32 lowercase letters, digits and hyphens, and unique; `final.name` has the same format and differs from every suite name. | Error | Suite names become job and artifact names, so they must be valid, unique and bounded. |
| CHK-17 | When `service.test` is set: `setup` (if set), every suite `command` and `final.command` are single, non-empty lines. | Error | Each command runs as one line, so an empty or multi-line value cannot run as intended. |
| CHK-18 | When `service.test` is set: `collect` holds relative paths inside the repository, with no `..`. | Error | Collected files must come from the checked-out repository, never from elsewhere on the runner. |
| CHK-19 | `build.platform`, if set, is `linux/amd64` or `linux/arm64`. Both `build` and `build.platform` are optional (settings file version 1.2); the default is `linux/amd64`. | Error | Build runs on a native runner for each supported platform, so any other value has nowhere to run. |

## Severity

Errors stop the run at Check. Warnings are reported and never block. With
`--strict`, which the pre-gate and local runs use, warnings fail the run too.
