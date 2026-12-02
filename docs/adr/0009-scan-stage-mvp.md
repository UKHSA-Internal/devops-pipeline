# 9. Scan stage minimum viable product

* **Status:** Proposed
* **Date:** 2026-11-30

## Context
The Scan stage is a placeholder, so the pipeline enforces no scanning.
data-dashboard-api scans through its own test suites (Gitleaks, pysentry-rs,
Bandit), which a team can remove.

The engineering standards name the tools to use but not what should block a
build. Cyber has been asked to confirm tools and thresholds.

## Decision
Scan runs two pipeline-owned scans:

| Scan | Tool | Mode |
|---|---|---|
| Secrets in the changed lines | Gitleaks | Blocking |
| Code security | Snyk Code | Advisory |

- Secrets block because they need no severity judgement.
- Code findings are recorded in the run record, by severity, but do not block
  until thresholds are agreed.
- A scan that fails to run fails the stage; it never counts as a pass.
- `SNYK_TOKEN` is a GitHub organisation secret owned by Platform. Callers add
  `secrets: inherit`; consumers hold no secrets themselves.
- SonarQube, Dependabot and CodeQL stay outside the pipeline.

## Later stages
1. **Thresholds:** make code findings blocking at a severity agreed with Cyber.
2. **Waivers:** an exceptions route for blocking findings.
3. **Dependency scanning:** Snyk Open Source, using the same token.
4. **Image and infrastructure scans:** after the ADR 0008 deployment work.

## Alternatives considered
- **Pass the token explicitly from each caller:** tighter, but every consumer
  has to wire it up.
- **Fetch the token from AWS using OIDC:** no GitHub secrets, but depends on
  ADR 0008.
- **Block everything from day one:** no agreed thresholds or waiver route.

## Consequences
- Every service gets enforced secret scanning and visible code findings.
- The pipeline does not scan dependencies until stage 3; Dependabot alerts
  remain the control.
- `secrets: inherit` gives the pipeline all the caller's secrets; it must only
  use `SNYK_TOKEN`.
- Snyk Code uploads source code to Snyk; Cyber must confirm this is acceptable.
- Dependabot pull requests need `SNYK_TOKEN` as a Dependabot secret too.
- Snyk Code has no Critical severity, so thresholds must use High, Medium and
  Low.
- data-dashboard-api's own scan suites can be removed once Scan covers them.