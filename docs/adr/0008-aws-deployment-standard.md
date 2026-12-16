# 8. AWS deployment standard

* **Status:** Proposed
* **Date:** 2026-12-16

## Context
The standard pipeline checks, tests, scans and builds a service, but its Deploy
and Verify stages are placeholders. Each team still deploys to AWS in its own
way, so the controls the Pipeline Standard requires (approval before
Production, verified releases and evidence of what was deployed) depend on each
team's workflow rather than being guaranteed.

A review of three UKHSA applications' deployment workflows (HPUB,
Pre-Entry/PETS and Data Dashboard) found they share three primitives: an image
pushed to a registry and an ECS service updated to use it; code or an image
deployed to Lambda; and static assets synced to S3. They differ in how
artifacts move between environments, how configuration is injected, which
repository performs the release, and how a release is checked. A standard
therefore needs to fix the controls, not the compute platform or how a team
organises its infrastructure code.

## Decision
The pipeline deploys and verifies every release, as a contract that any AWS
service can satisfy. Version 1 is that contract and a first-party deployer for
ECS.

### Principles
- **Build once, deploy that.** The artifact a run builds is the artifact it
  deploys to every environment.
- **Releases and infrastructure are separate.** The pipeline that builds a
  release deploys it. Infrastructure code manages the infrastructure and does
  not take part in a release.
- **Controls live in the pipeline.** Promotion, approval, verification and
  evidence apply to every service without extra work.

### Five obligations
1. **Immutable artifact.** Build produces one artifact per commit, identified by
   its content (in version 1, the image digest). Deploy never rebuilds.
2. **Ordered promotion.** An artifact reaches an environment only after the
   previous one, and Production only after the existing approval gate
   (ADR 0006). Promotion is recorded in the run record.
3. **Keyless identity.** The pipeline assumes one role per service per
   environment through GitHub OIDC, plus the registry push role (see
   "Infrastructure and the registry"). Trust is bound to the repository and
   GitHub Environment.
4. **Verified outcome.** Every deployment is verified. A failure stops
   promotion, the deployer restores the previous artifact in that environment
   only, and both are recorded. Recovery to a known-good release is a new run
   through normal promotion and approval.
5. **Evidence.** Every deployment records the artifact, environment, account,
   actor, time, verification result and any restore.

### Orchestrator and deployer
- The **orchestrator**, owned by the pipeline, runs each component through
  each environment: promotion gate, role, deployer, verification, record.
- A **deployer** is a composite action with two verbs, `deploy` and `restore`.
  It takes the artifact, environment and target, and returns its result and
  the previous state. "Restore" is used because the
  [low-level design](https://ukhsa.atlassian.net/wiki/spaces/DP/pages/712605698/Low+Level+Design+LLD)
  reserves "rollback" for redeploying a verified artifact as a new run.
- **ECS verification:** every listed service runs the deployed image digest,
  and the service's health endpoint reports the deployed commit, as the
  low-level design's health contract requires. `restore` sets each service
  back to its previous task definition; if the restore also fails, the run
  records both and stops.
- The low-level design's deployment controls still apply: a build that is no
  longer the latest on `main` is not deployed, and one environment deploys at a
  time. Its checksum check on the built image becomes the digest check, since a
  registry image is identified by its digest.

### Settings
A new optional top-level `deploy.components` list, in settings file version
1.3, with new Check rules for `target`:

```yaml
deploy:
  components:
    - name: api
      artifact: image            # version 1: image only
      target:
        type: ecs                # version 1: ecs only
        cluster: "myapp-{env}-cluster"
        services:                # every service that runs this image
          - "myapp-{env}-api"
          - "myapp-{env}-worker"
```

- `{env}` is replaced with the environment name.
- All services listed for a component move to the same digest together.
- Components deploy one at a time, in list order; a failure stops later ones.
- Version 1 deploys only from `main`, and has no deploy hooks. Services run
  their own database migrations, idempotent and backwards compatible.

### Infrastructure and the registry
- Terraform (or equivalent) owns the infrastructure and an initial placeholder
  image. It ignores changes to the deployed image, which only the pipeline
  sets.
- Images are pushed to one central ECR registry in a shared tools account, with
  immutable tags and pull access for each environment account. Only the
  pipeline pushes, through an OIDC role bound to `main` of the calling
  repositories. Images are not copied between accounts.
- This decides the registry part of open decision OD-18 (image publishing) in
  the low-level design; how promotion is marked against an image is settled
  when OD-18 is closed.
- Images follow ADR 0010 for platform. Runtime configuration comes from the
  environment, not the image.

### Adopting the standard
- A service adopts the standard **in parallel** with its existing deployment.
  The pipeline deploys to a parallel set of services in each environment, which
  take no public traffic and run with migrations and background work switched
  off, so only the existing deployment changes data or processes work. The
  existing deployment keeps the live services unchanged.
- **Switch-over** is per service, when its team agrees: point the settings at
  the live services, make the infrastructure code ignore their image, and turn
  the existing deployment off.
- **CI-only transition:** before switch-over, a service may use the pipeline
  for CI only and keep its existing deployment. That deployment then deploys
  the image the pipeline built, by digest, triggered by the service's own
  workflow and never by the pipeline. Those releases have none of the
  standard's approval, verification or evidence, so the transition needs an
  agreed end date.

### Scope of version 1
- **In scope:** the obligations, the `ecs` deployer, image push and digest,
  `deploy.components`, parallel running and deployment evidence.
- **Done when:** a pilot service is deployed and verified by the pipeline, in
  parallel, through Development, Pre-production and Production with Production
  approval; its existing deployment is unaffected; and existing consumers run
  unchanged.

### Exceptions
Exceptions use an approved Architecture Exception. An exception may relax how
an artifact is built or promoted (obligations 1 and 2), for example a service
that must build per environment, but never identity, verification or evidence
(obligations 3 to 5), because those are the controls the standard exists to
guarantee.

## Later decisions
Each needs its own ADR, including its verification: `lambda`, `static-site`
and `custom` deployers; `depends_on` between components; deploy hooks; a route
for deploying feature branches; and non-image artifacts.

## Alternatives considered
- **Adopt one team's existing workflow as the standard.** Quicker to start, but
  ties the standard to one platform and one team's naming and conventions.
- **Deploy releases from an infrastructure repository.** Couples every release
  to a second repository and an infrastructure run, and puts the release
  outside the pipeline's controls.
- **Let infrastructure code manage the deployed image.** Every release becomes
  an infrastructure change, and recovery becomes a plan and apply.
- **Switch services over without a parallel run.** Faster, but a pipeline
  defect would break live environments with no fallback.

## Consequences
- Services describe what they deploy in one settings file, and per-service
  deploy workflows go away.
- Build must push images and record their digest.
- The low-level design needs the in-environment restore and digest check.
- Services that build per environment must move configuration to runtime or
  hold an exception.
- A restore does not undo migrations, so migrations must stay backwards
  compatible.
- Parallel running adds cost while both run, and services need a way to start
  without migrations or background work.
- In version 1, only `main` is deployed; deploying other branches to an
  environment needs a later decision.

## Adoption
Data Dashboard is the pilot, followed by HPUB, then the remaining ECS services.
Later deployers follow their own ADRs.

What adoption means for each, from the review:

- **Data Dashboard.** Its back-end image runs as six ECS services, deployed
  today by a separate infrastructure repository that copies the most recent
  image into each account and deploys Production first without an approval
  step. Adopting means:
  - Production moves to last, behind approval;
  - its containers, which run migrations at every start, need switches for
    migrations and background work before parallel services run;
  - environment accounts need pull access to the central registry, which it
    already publishes to;
  - the infrastructure repository continues to deploy its ingestion Lambda and
    front end until those are covered.
  Agree which of its environments become pipeline-managed: its automatic path
  covers `dev`, `dpd`, staging and Production, and others deploy from their own
  branches.
- **HPUB** (as reported by the team) already promotes one image digest and
  ignores image changes in Terraform, so it is closest to the contract.
  Confirm whether it deploys single- or two-account, and whether its SSM image
  pointer stays as an audit record.
- **PETS** (as reported by the team) builds per environment, so it needs
  runtime configuration or a time-boxed exception, and a Lambda deployer.
- **All pilots:** confirm that deploying only from `main` fits how they test in
  Development.
