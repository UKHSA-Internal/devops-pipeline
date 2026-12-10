# 8. AWS deployment standard

* **Status:** Proposed
* **Date:** 2026-12-09

## Context
Deploy is a placeholder. It touches no infrastructure, and the run record lists
it under `simulated_stages`.

Meanwhile three UKHSA applications (HPUB, Pre-Entry/PETS and Data Dashboard)
each deploy to AWS with their own workflows. They differ in repo layout and
tooling, but use the same three primitives:

- an image pushed to ECR, then an ECS service update (HPUB backend and
  frontend, Data Dashboard front end and API);
- a zip uploaded to S3, then `lambda update-function-code` (HPUB APS, PETS,
  PETS public API, Data Dashboard ingestion as an image);
- static assets synced to S3 (PETS UI, DICOM viewer).

All use GitHub OIDC with a per-environment role. They diverge on the points
that matter for a standard:

- **Artifact flow.** HPUB promotes one image digest between environments. Data
  Dashboard copies the "most recent tag" between accounts. PETS and the public
  API rebuild or repackage per environment, injecting configuration at build or
  zip time.
- **Where deploy logic lives.** HPUB and PETS deploy from the application repo.
  Data Dashboard deploys from a separate infra repo, triggered by
  `repository_dispatch`, which runs Terraform and then restarts services.
  HPUB's frontend calls the backend repo's workflows.
- **Verification.** Each app has its own ad hoc check, such as `sleep` then
  `curl`, Virtuoso tests or a cross-repo smoke test.
- **Terraform boundary.** HPUB ignores changes to the image reference in
  Terraform. Data Dashboard forces a new deployment from scripts. PETS reads
  the Lambda code from an S3 key that both Terraform and CI touch.

The standard must not depend on the compute platform or on how a team arranges
its infrastructure repositories. The Data Dashboard lead has confirmed that team
is not tied to its infra repo and can adopt a standard.

## Decision
The pipeline owns the Deploy stage as a contract that any service satisfies.
ECS, Lambda and static-site mechanics are implementations of that contract.

### Five obligations
1. **Immutable, addressable artifact.** Build emits one artifact per commit with
   a content-derived identity (image digest, or a zip or bundle checksum) and
   records it in the run record. Deploy consumes that identity and never
   rebuilds.
2. **Ordered promotion.** An artifact reaches a tier only after it has been
   deployed to the previous one. Promotion is recorded as a tag or metadata on
   the artifact and in the run record.
3. **Scoped, keyless identity.** The pipeline assumes one role per service per
   environment through GitHub OIDC. Trust is bound to the repository and the
   GitHub Environment. No long-lived credentials.
4. **Verified outcome.** Every deployment ends in a health verification. A
   failed verification is recorded as a failure and triggers the target's
   rollback.
5. **Evidence.** Every deployment writes a record to the run record: artifact
   identity, environment, account, actor, time, verification result and any
   rollback.

Anything beyond these five is a service choice, not part of the standard.

### Orchestrator and deployer
- The **orchestrator** is standard and owned by the pipeline. For each
  component and environment it resolves the artifact, applies the promotion
  gate, assumes the role, runs `pre_deploy` hooks, calls the deployer, runs
  Verify, runs `post_deploy` hooks and writes the record.
- A **deployer** is a composite action with a fixed input and output schema and
  two verbs, `deploy` and `rollback`. Its inputs are the artifact identity, the
  environment and the target configuration. Its outputs are the result and a
  reference to the previous state.
- The pipeline ships first-party deployers for `ecs`, `lambda` and
  `static-site`. A service with another platform (Glue, Step Functions, EC2)
  sets `target.type: custom` and supplies its own deployer. It still gets
  promotion, identity, verification and evidence.

### Settings
A new optional `service.deploy.components` list, registered under a new
settings file version, describes what is deployed:

```yaml
service:
  deploy:
    components:
      - name: back-end
        artifact: image            # image | zip | bundle
        depends_on: []             # optional; deploy and verify these first
        target:
          type: ecs                # ecs | lambda | static-site | custom
          cluster: "uhd-{env}-ecs"
          service: "uhd-{env}-back-end"
```

- Only `target` is platform-specific. The rest of the file reads the same for
  every target.
- `{env}` is replaced with the environment name, so workflows hold no
  hand-built resource names.
- Check validates the per-type `target` fields, so a missing field fails Check
  and not Deploy.
- Environment names stay free-form within the existing three categories
  (Development, Pre-production, Production).
- The existing `verification` and `deploy.production` settings keep their
  meaning. Hooks and notification settings are specified in the standard's
  reference.

### The Terraform boundary
- Terraform owns the cluster, service, function, bucket, roles and networking,
  and the initial placeholder artifact reference.
- Terraform must not manage the deployed artifact reference: the ECS
  task-definition image, the Lambda code or image URI, or static bucket
  contents. It uses `ignore_changes` or an equivalent.
- The pipeline owns only that reference. It addresses resources by the names in
  the settings file, which are the interface to the infrastructure code.
- An infrastructure repository, where one exists, is never in the application
  release path. Terraform stays on the existing shared plan and apply workflow.

### Artifacts and registry
- Container images use a central registry in a tools account, immutable tags
  and cross-account pull access for each environment account. The per-account
  copy of "the latest image" is not part of the standard.
- Images follow ADR 0010 for platform.
- Runtime configuration is not baked into an artifact. It comes from the
  service's task definition, function environment or parameter store, managed
  by Terraform.

### Exceptions
Exceptions use the existing `exception_id` mechanism with an owner and an
expiry. An exception cannot weaken obligations 3 to 5.

## Alternatives considered
- **Adopt one existing app's workflow (HPUB's) as the standard.** It is closest
  to the contract, but ties the standard to ECS and to HPUB's naming.
- **Only first-party adapters, no `custom` type.** Simpler to govern, but any
  other platform would fall outside the standard.
- **Keep an infra repo in the deploy path (Data Dashboard's model).** It couples
  every application release to a Terraform run and to a second repository.
- **Make Terraform manage the artifact reference.** Every release becomes an
  infrastructure change, and rollback becomes a plan and apply.

## Consequences
- Services describe what they deploy in one settings file, and most per-service
  deploy workflows go away.
- Services that rebuild or repackage per environment (PETS, the PETS public
  API, the DICOM viewer) must move configuration to runtime, or hold a
  time-boxed exception.
- Data Dashboard leaves the infra repo's release path. Its Terraform needs
  `ignore_changes` on the ECS image and Lambda image, a bootstrap image, and
  cross-account pull from the central registry. Front end and API then deploy
  independently, so compatibility between them needs `depends_on` or backwards
  compatible APIs.
- Image rollback does not undo database migrations. Migrations must stay
  backwards compatible and run as a `pre_deploy` hook.
- Teams lose the habit of deploying any git ref to any environment. A
  sanctioned route for feature branches in Development is needed.
- Build must support more than one artifact per repository (for example the
  Data Dashboard API and its ingestion image).
- The settings rules, consumer guide, roadmap, low-level design and run record
  need updating. Deploy remains simulated until the first deployer lands.

## Open questions
Each must be resolved before this ADR is accepted.
1. Central registry with cross-account pull, or a registry per account?
2. Are `custom` deployers allowed from the first release?
3. Is `depends_on` between components in version one, or do we require
   backwards compatibility instead?
4. For PETS: runtime configuration, or a time-boxed per-environment build
   exception?
5. What is the sanctioned route for deploying feature branches to Development?
6. HPUB: is the deploy single-account or two-account, and does its SSM image
   pointer stay as an audit record?
7. Data Dashboard: are `dpd` and `perf` pipeline-managed environments?

## Adoption order
1. Data Dashboard API back end in dev.
2. HPUB backend.
3. Data Dashboard front end, then its ingestion Lambda.
4. HPUB frontend, then HPUB APS.
5. PETS public API, then the DICOM viewer.
6. PETS app and QA app.
