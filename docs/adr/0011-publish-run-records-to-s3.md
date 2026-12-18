# 11. Publish run records to S3

* **Status:** Proposed
* **Date:** 2026-12-15

## Context
Every standard pipeline run writes a run record: a JSON file of what ran, with
what result, where it deployed and who approved it. Today it exists only as a
GitHub Actions artifact on the run. Artifacts expire, cannot be queried across
repositories, and are not visible outside GitHub.

Run records have potential uses beyond the life of a single run, for example:

- **Estate view:** a summary of every application's runs, with routes into
  each application's own monitoring and its pipeline runs.
- **Release context:** showing releases, failed verifications and restores
  alongside an application's health information.
- **Delivery metrics:** trends such as deployment frequency and change failure
  rate, by application and environment.
- **Audit:** durable evidence of what was released, where and with whose
  approval, for as long as governance requires.

An observability capability is being developed separately. How these uses are
met is for the teams that build them; this ADR covers only what the pipeline
provides.

## Decision
The pipeline publishes every run record to S3. S3 is the single integration
point: the pipeline writes files and does not call any consumer directly.

- **Where:** one bucket in the shared tools account (ADR 0008), owned by the
  Platform Team. Read access is granted to consumers by the bucket owner.
- **Layout:** one object per run, keyed by repository, date and run ID, so
  consumers can find records by service and time without reading every one.
- **Identity:** the pipeline assumes a write-only role through GitHub OIDC. The
  role's trust is limited to the standard pipeline workflow
  (`job_workflow_ref`), so only runs of the standard pipeline can write. The
  role cannot read, overwrite or delete.
- **Immutability:** a published record is never changed. A re-run publishes a
  new record under its own run attempt.
- **Contract:** the run record gains a `schema_version` field. Changes within a
  schema version are additive; removing or changing the meaning of a field is a
  new schema version.
- **What is published:** runs on `main` and pull requests from branches in the
  same repository. Pull requests from forks receive no OIDC token and are not
  published.
- **Failure:** a failed upload is a warning, not a failure. It never blocks a
  release, and the GitHub artifact is still attached to the run.
- **Retention:** an S3 lifecycle rule applies the run record retention period
  (open decision OD-5 in the low-level design).
- **No caller change:** callers already grant `id-token: write`, so publishing
  needs no change to any service's workflow or settings.

## Alternatives considered
- **Push run data directly to a monitoring or observability tool.** Couples
  every run to that tool being reachable, needs a credential for it in the
  pipeline, and serves one consumer only.
- **Leave records as GitHub artifacts for consumers to fetch.** Each consumer
  would need GitHub API access to every repository, and records still expire.
- **A database or event bus.** More capability than the known uses need, and a
  service for the Platform Team to run.

## Consequences
- Run records become durable evidence outside GitHub, available to whichever
  consumers are agreed.
- The run record schema becomes a published contract. Schema changes need the
  same care as settings changes, and consumers must be told of a new version.
- Records include approvers' GitHub usernames, which are personal data. Data
  protection must agree retention and who can read the bucket before access is
  granted beyond the Platform Team.
- A new OIDC role and bucket must exist in the tools account before release.
- Consumers own how records are read and presented. Consistent service and
  environment names across the pipeline and consuming tools will make records
  easier to join up.
- Release and deployment uses become meaningful only once Deploy is real
  (ADR 0008). Build, test and scan data is useful from the start.