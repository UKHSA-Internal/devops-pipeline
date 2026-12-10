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

Observed in each team's workflows, December 2026:

- All three use GitHub OIDC with a per-environment role.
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

The Lambda and static-site cases are why the contract must not depend on the
compute platform or on how a team arranges its infrastructure repositories. The
Data Dashboard team has said it can adopt the standard.

## Decision
- **No infrastructure repository is in the release path.** An application
  release is built, promoted and deployed from the application repository by
  the pipeline. Terraform stays on the existing shared plan and apply workflow.
- The pipeline owns the Deploy stage as a contract that any service satisfies.
  Version 1 of the standard is the contract plus a first-party `ecs` deployer.
  Other platforms are listed under "Later decisions".

### Five obligations
1. **Immutable, addressable artifact.** Build emits one artifact per commit with
   a content-derived identity (in version 1, the image digest) and records it
   in the run record. Deploy consumes that identity and never rebuilds.
2. **Ordered promotion.** An artifact reaches a tier only after it has been
   deployed to the previous one. Promotion is recorded in the run record.
3. **Scoped, keyless identity.** The pipeline assumes one role per service per
   environment through GitHub OIDC, plus the registry push role (see Artifacts
   and registry). Trust is bound to the repository and the
   GitHub Environment. No long-lived credentials.
4. **Verified outcome.** Every deployment ends in a health verification.
   - A failed verification fails the deployment and stops promotion.
   - The deployer restores the previous artifact reference in the same
     environment only. The run records the failure and the restore.
   - Recovery to a known-good release is a new run that redeploys a previously
     verified artifact through normal promotion and Production approval.
5. **Evidence.** Every deployment writes a record to the run record: artifact
   identity, environment, account, actor, time, verification result and any
   restore.

Anything beyond these five is a service choice, not part of the standard.

### Verification for ECS
Verification checks two things. The deployer confirms the running task
definition uses the deployed image digest: the right artifact is running. The
baseline health check confirms the service reports the deployed Git commit: the
right code is serving.

`restore` sets the ECS service back to the task definition ARN that was live
before the deployment, which the deployer returns as its previous-state output.
A restore is verified like any deployment. If the restore fails verification,
the run records both failures and stops: there is no second restore.

Each later deployer's ADR must define its own verification.

### Orchestrator and deployer
- The **orchestrator** is standard and owned by the pipeline. For each
  component and environment it resolves the artifact, applies the promotion
  gate, assumes the role, calls the deployer, runs Verify and writes the
  record.
- A **deployer** is a composite action with a fixed input and output schema and
  two verbs, `deploy` and `restore`. Its inputs are the artifact identity, the
  environment and the target configuration. Its outputs are the result and a
  reference to the previous state.
- The verb is `restore`, not `rollback`, because the
  [low-level design](https://ukhsa.atlassian.net/wiki/spaces/DP/pages/712605698/Low+Level+Design+LLD) reserves "rollback" for redeploying a previously verified artifact as a new run.
- Version 1 ships one first-party deployer, `ecs`.

### Settings
A new optional top-level `deploy.components` list describes what is deployed.
It sits alongside the existing top-level `deploy.production` and `build`. It is
registered under settings file version 1.3:

```yaml
deploy:
  components:
    - name: back-end
      artifact: image            # version 1 accepts image only
      target:
        type: ecs                # version 1 accepts ecs only
        cluster: "uhd-{env}-ecs"
        service: "uhd-{env}-back-end"
```

- Only `target` is platform-specific. The rest of the file reads the same for
  every target.
- `{env}` is replaced with the environment name, so workflows hold no
  hand-built resource names.
- New CHK rules validate the `target` fields, so a missing field fails Check
  and not Deploy.
- Environment names stay free-form within the existing three categories
  (Development, Pre-production, Production).
- The existing `verification` and `deploy.production` settings keep their
  meaning.
- In version 1, components deploy one at a time in list order, each verified
  before the next starts. A failure stops later components. Ordering beyond list
  order (`depends_on`) is a later decision.

### Existing controls
The staleness gate, checksum gate and per-environment deploy concurrency
specified in sections 3.2 and 3.3 of the low-level design apply to this Deploy
stage. Deploy is still simulated, so these gates are designed but not yet
built.

### Hooks and branches
- Version 1 has no `pre_deploy` or `post_deploy` hooks. Migrations remain the
  service's responsibility.
- Version 1 deploys only from `main`.
- Services with database migrations run them themselves, before serving
  traffic: idempotent and backwards compatible, either at application start-up
  or as a one-off task the service owns. The pipeline does not run migrations
  in version 1.

### The Terraform boundary
- Terraform owns the cluster, service, roles and networking, and the initial
  placeholder artifact reference.
- Terraform must not manage the deployed artifact reference, which for ECS is
  the task-definition image. It uses `ignore_changes` or an equivalent.
- The pipeline owns only that reference. It addresses resources by the names in
  the settings file, which are the interface to the infrastructure code.
- Terraform stays on the existing shared plan and apply workflow, outside the
  application release path.

### Artifacts and registry
The standard requires immutable tags, a content-derived identity (the digest),
read access from every environment account, and pushes only by the pipeline.

Images are pushed to one central ECR registry in a shared tools account, with
immutable tags and pull access granted to each environment account. Only the
pipeline pushes, through a dedicated push role in the tools account assumed via
GitHub OIDC and bound to the `main` branch of each calling service repository.
The image itself is
never copied. This decides the registry part of open decision OD-18 (image
publishing); how promotion is marked against the image is settled when OD-18 is
closed in the low-level design.

Images follow ADR 0010 for platform.
Runtime configuration is not baked into an artifact. It comes from the
service's task definition, function environment or parameter store, managed
by Terraform.

### Exceptions
Exceptions to this standard use an approved Architecture Exception.
`exception_id` exists today only for unattended Production approval (CHK-10),
with no owner or expiry. Owner and expiry fields would need a new settings
version and rule. An exception cannot weaken obligations 3 to 5.

## Later decisions
Each needs its own ADR, which must also define its verification.
- `lambda` deployer.
- `static-site` deployer.
- `custom` deployer, for platforms such as Glue, Step Functions and EC2.
- `depends_on` between components.
- `pre_deploy` and `post_deploy` hooks, including where they run and with what
  identity. A GitHub-hosted runner usually cannot reach a private database, so
  migrations may need to run inside the service's network, for example as a
  one-off ECS task.
- A sanctioned route for deploying feature branches to Development.
- Artifacts other than `image` (zip and bundle).

## Alternatives considered
- **Adopt one existing app's workflow (HPUB's) as the standard.** It is closest
  to the contract, but ties the standard to ECS and to HPUB's naming.
- **Only first-party adapters, no `custom` type.** Simpler to govern, but any
  other platform would fall outside the standard. Deferred to its own ADR.
- **Keep an infra repo in the deploy path (Data Dashboard's model).** It couples
  every application release to a Terraform run and to a second repository.
- **Make Terraform manage the artifact reference.** Every release becomes an
  infrastructure change, and recovery becomes a plan and apply.

## Consequences
- Services describe what they deploy in one settings file, and most per-service
  ECS deploy workflows go away.
- Build must push the image to the registry and record its digest. It does not
  do this today.
- The low-level design's rollback section needs to describe the in-environment
  restore.
- Services that rebuild or repackage per environment must move configuration to
  runtime, or hold an approved Architecture Exception.
- Data Dashboard leaves the infra repo's release path. Its Terraform needs
  `ignore_changes` on the ECS image, a bootstrap image and registry access.
- A restore does not undo database migrations. Migrations must stay backwards
  compatible.
- Teams lose the habit of deploying any git ref to any environment. Version 1
  deploys only from `main`, and a Development route for feature branches needs a
  later ADR.
- The settings rules, consumer guide, roadmap, low-level design and run record
  need updating. Deploy remains simulated until the `ecs` deployer lands.

## Adoption order
1. HPUB backend in Development. It is closest to the contract: it promotes one
   digest, deploys from the application repo and already ignores image changes
   in Terraform.
2. Data Dashboard API, the first migration away from an infra repository. It
   needs Terraform `ignore_changes`, a bootstrap image and registry access done
   before its deployer work starts.
3. Remaining ECS services.

Later deployers follow their own ADRs.

## Adoption notes
These are not questions for the standard.
- **HPUB:** is the deploy single-account or two-account, and does its SSM image
  pointer stay as an audit record?
- **Data Dashboard:** are `dpd` and `perf` pipeline-managed environments?
- **PETS:** runtime configuration, or a time-boxed per-environment build
  exception?
- **Main-only:** before adoption, confirm with HPUB and Data Dashboard that
  deploying only from `main` fits how they test in Development.
