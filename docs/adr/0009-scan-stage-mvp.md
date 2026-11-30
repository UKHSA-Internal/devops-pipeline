# 9. Scan stage minimum viable product

* **Status:** Proposed
* **Date:** 2026-11-30

## Context
The Scan stage is a placeholder. It runs no tools, so a service adopting the
pipeline gets no enforced scanning.

The engineering standards require scans for code quality, dependency
vulnerabilities, dependency updates, secrets, infrastructure and container
images. They name SonarQube, Snyk, Dependabot, detect-secrets, TFLint, Checkov,
Infracost and ECR scanning, with CodeQL as a SHOULD. Several of these are not on
the Technology Radar. The standards do not say what severity blocks a build,
how to handle a finding with no fix, or whether an exception can waive a scan.
Cyber has been asked to confirm tools and thresholds.

The first consuming service, data-dashboard-api, already scans, but as its own
test suites: Gitleaks, pysentry-rs and Bandit. It runs SonarCloud and
Dependabot outside CI.

A team can remove its own suites, so these scans are optional. Scanning is only
enforced if the pipeline owns it.

The pipeline passes no consumer secrets and uses no GitHub App, so any tool that
needs a token or licence cannot run yet.

## Decision
The Scan stage runs two pipeline-owned scans. Neither needs consumer secrets or
settings changes, so no settings file version change is needed.

| Scan | Tool | Mode |
|---|---|---|
| Secrets in the changed lines | Gitleaks CLI | Blocking |
| New vulnerable dependencies | GitHub dependency review | Advisory |

- **Secrets** block because a committed secret needs no severity judgement.
- **Dependencies** are advisory until Cyber agrees a threshold. Findings are
  recorded, not enforced, so teams are not blocked on rules nobody has agreed.
- Dependency review runs on pull requests only. It covers what a change adds,
  not what is already on `main`; Dependabot alerts cover existing
  vulnerabilities.
- The run record holds each scan's tool and version, its findings by severity,
  and whether the result would have blocked. This is the evidence for setting
  thresholds.
- Each tool sits behind its own action, so replacing Gitleaks with detect-secrets,
  or dependency review with another tool, does not change the stage.

SonarQube, Dependabot and CodeQL stay outside the pipeline. They already run
through GitHub, and the standards do not require them in CI.

## Later stages
Each stage needs its own decision record or an amendment to this one.

| Stage | Change | Depends on |
|---|---|---|
| 2. Thresholds | Dependency review blocks at the agreed severity, with a rule for findings that have no fix | Cyber's position on thresholds |
| 3. Waivers | Exceptions with an owner, reason and expiry, recorded in the run record. Needs a new settings file version. | Cyber agreeing a waiver route |
| 4. Full vulnerability scanning | Scan all dependencies on every run (Snyk if approved); optionally gate on the SonarQube quality gate | Radar approval and a model for tokens or licences |
| 5. Image and infrastructure | ECR scanning before deploy; TFLint, Checkov and Infracost in infrastructure repositories | ADR 0008 deployment proof of concept |

## Alternatives considered
- **Wait for Cyber before building anything.** Rejected: secrets scanning
  needs no threshold, and advisory findings give Cyber evidence to set one.
- **Snyk for dependencies now.** Rejected for now: it needs a token and a
  licence, and is not on the Radar.
- **detect-secrets for secrets.** Not chosen as the default: it needs a baseline
  file in every repository, and data-dashboard-api already uses Gitleaks.
  It can replace Gitleaks if Cyber requires it.
- **OSV-Scanner for dependencies.** Scans all dependencies on any trigger, but is
  not on the Radar. Dependency review is part of the approved Dependabot
  ecosystem.
- **Block on dependency findings from day one.** Rejected: no agreed threshold,
  and no waiver route if a fix is unavailable.

## Consequences
- Every service gets enforced secret scanning, whatever its own suites do.
- New vulnerable dependencies are visible in the run record but do not stop a
  release until stage 2.
- Existing vulnerabilities are not caught by the pipeline; Dependabot alerts
  remain the control for those.
- Private repositories need GitHub Advanced Security (Code Security) for
  dependency review.
- If Cyber approves tools other than those the standards name, the standards
  need updating, or services are compliant with the pipeline but not on paper.
- data-dashboard-api's own secret and dependency suites duplicate Scan. They
  can be removed once Scan covers the same ground.
- Advisory findings need a triage owner, or they accumulate unread.