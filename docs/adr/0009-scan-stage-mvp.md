# 9. Scan stage minimum viable product

* **Status:** Proposed
* **Date:** 2026-11-30

## Context
The Scan stage is a placeholder, so the pipeline enforces no scanning.
data-dashboard-api scans through its own test suites (Gitleaks, pysentry-rs,
Bandit), which a team can remove.

The engineering standards name the tools to use but not what should block a
build. This ADR sets out our proposal, and Cyber has been informed.

## Decision
Scan runs two pipeline-owned scans:

| Scan | Tool | Mode |
|---|---|---|
| Secrets in the changed lines | Gitleaks | Blocking |
| Code security | Snyk Code | Advisory |

- Secrets block because they need no severity judgement.
- Code findings are recorded in the run record, by severity, but do not block
  until thresholds are set.
- A scan that fails to run fails the stage; it never counts as a pass
  (except a missing SNYK_TOKEN before the next major version; see below).
- `SNYK_TOKEN` is a GitHub organisation secret owned by Platform. Callers add
  `secrets: inherit`; consumers hold no secrets themselves.
- Until the next major version, a missing `SNYK_TOKEN` skips the code scan
  with a warning and records SKIPPED; from the next major version it fails the
  stage.
- SonarQube, Dependabot and CodeQL stay outside the pipeline.

## Later stages
1. **Thresholds:** make code findings blocking at a severity we propose and
   share with Cyber.
2. **Waivers:** an exceptions route for blocking findings.
3. **Dependency scanning:** Snyk Open Source, using the same token.
4. **Image and infrastructure scans:** after the ADR 0008 deployment work.

## Alternatives considered
- **Organisation secret with `secrets: inherit` (chosen):** one token owned by
  Platform, and one line per caller. The pipeline receives all the caller's
  secrets, not only `SNYK_TOKEN`.
- **Explicit token from each caller:** the pipeline sees only `SNYK_TOKEN`, but
  every consumer must wire it up correctly. A fallback if `secrets: inherit`
  proves too broad.
- **Token from AWS using OIDC:** no GitHub secrets at all, but needs a tooling
  account from the ADR 0008 work. The preferred long-term route.
- **A token per team:** every team creates and rotates its own, and Platform
  cannot guarantee the scan runs.
- **Block code findings from day one:** no agreed threshold or waiver route.

## Consequences
- A release within a major version must work for callers that have changed
  nothing, so the token check cannot fail the stage in v1.
- Every service gets enforced secret scanning and visible code findings.
- The pipeline does not scan dependencies until stage 3; Dependabot alerts
  remain the control.
- `secrets: inherit` gives the pipeline all the caller's secrets; it must only
  use `SNYK_TOKEN`.
- Snyk Code uploads source code to Snyk for analysis. Cyber is informed of
  this, and of which Snyk region UKHSA uses.
- Dependabot pull requests need `SNYK_TOKEN` as a Dependabot secret too.
- Snyk Code has no Critical severity, so thresholds must use High, Medium and
  Low.
- data-dashboard-api's own scan suites can be removed once Scan covers them.
