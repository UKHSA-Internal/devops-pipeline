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
service can satisfy. This ADR defines that contract, a deployer for ECS, and
how services adopt it. Anything beyond that is out of scope and needs its own
ADR (see "Later decisions").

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
   its content (for an image, its digest). Deploy never rebuilds.
2. **Ordered promotion.** An artifact reaches an environment only after the
   previous one, and Production only after the existing approval gate
   (ADR 0006, production approval gate). Promotion is recorded in the run
   record.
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
      artifact: image            # the only artifact type for now
      target:
        type: ecs                # the only target type for now
        cluster: "myapp-{env}-cluster"
        services:                # every service that runs this image
          - "myapp-{env}-api"
          - "myapp-{env}-worker"
```

- `{env}` is replaced with the environment name.
- All services listed for a component move to the same digest together.
- Components deploy one at a time, in list order; a failure stops later ones.
- Deployments run only from `main`, and there are no deploy hooks; both are
  listed under "Later decisions". Services run their own database migrations,
  idempotent and backwards compatible.

### Infrastructure and the registry
- Terraform (or equivalent) owns the infrastructure and an initial placeholder
  image. It ignores changes to the deployed image, which only the pipeline
  sets.
- Images are pushed to one central ECR registry in a shared tools account, with
  immutable tags and pull access for each environment account. Only the
  pipeline pushes, through an OIDC role bound to `main` of the calling
  repositories. Images are not copied between accounts.
- Where images are published was an open question in the low-level design;
  this answers it. The run record is the record of promotion; marking a
  promotion on the image in the registry is a later decision.
- Images are built for the platform the service declares in its settings,
  `linux/amd64` or `linux/arm64` (ADR 0010, Arm image builds).
- Configuration that differs between environments is supplied by each
  environment at runtime, not built into the image, so the same image can be
  deployed everywhere.

### Adopting the standard
- A service adopts the standard **in parallel** with its existing deployment.
  The pipeline deploys to a parallel set of services in each environment, which
  take no public traffic and run with migrations and background work switched
  off, so only the existing deployment changes data or processes work. The
  existing deployment keeps the live services unchanged.
- **Switch-over** is per service, when its team agrees: point the settings at
  the live services, make the infrastructure code ignore their image, and turn
  the existing deployment off.
- **CI-only transition:** before parallel running, a service may use the
  pipeline for CI only and keep its existing deployment:
  1. The service's settings have no `deploy.components`, so the pipeline
     checks, tests, scans and builds, pushes the image, records its digest in
     the run record and stops.
  2. The service's own workflow, triggered by `workflow_run` when a pipeline
     run on `main` succeeds, reads the digest from the run record and starts
     its existing deployment.
  3. The existing deployment deploys that digest, not the most recent image.

  The handover and its credentials belong to the service; the pipeline never
  calls another repository. Releases deployed this way have none of the
  standard's approval, verification or evidence, so the transition needs an
  agreed end date, after which the service moves to parallel running and
  switch-over.

### Exceptions
Exceptions use an approved Architecture Exception. An exception may relax how
an artifact is built or promoted (obligations 1 and 2), for example a service
that must build per environment, but never identity, verification or evidence
(obligations 3 to 5), because those are the controls the standard exists to
guarantee.

## Later decisions
Each needs its own ADR, including its verification: `lambda`, `static-site`
and `custom` deployers; `depends_on` between components; deploy hooks; a route
for deploying feature branches; non-image artifacts; and marking promotions on
the image in the registry.

## Alternatives considered
- **Adopt one team's existing workflow as the standard.** Quicker to start, but
  ties the standard to one platform and one team's naming and conventions.
- **Deploy releases from an infrastructure repository.** Couples every release
  to a second repository and an infrastructure run, and puts the release
  outside the pipeline's controls. Rejected as the standard; allowed only as a
  time-boxed CI-only transition.
- **Have the pipeline hand over to a service's existing deployment.** Keeps
  each team's deployment, but the pipeline would need credentials for other
  repositories and knowledge of every team's mechanism, and the standard's
  controls would still not apply to the release.
- **Let infrastructure code manage the deployed image.** Every release becomes
  an infrastructure change, and recovery becomes a plan and apply.
- **Switch services over without a parallel run.** Faster, but a pipeline
  defect would break live environments with no fallback.

## Consequences
- At switch-over, a service describes what it deploys in one settings file and
  its own deploy workflow goes away.
- Build must push images and record their digest.
- The low-level design needs the in-environment restore and digest check.
- Services that build per environment must move configuration to runtime or
  hold an exception.
- A restore does not undo migrations, so migrations must stay backwards
  compatible.
- Parallel running adds cost while both run, and services need a way to start
  without migrations or background work.
- During a CI-only transition, releases are not covered by the standard's
  approval, verification or evidence, so each transition needs an owner and
  an end date.
- Teams cannot deploy branches other than `main` through the pipeline until a
  later decision provides a route.

## Adoption
Data Dashboard is the pilot, followed by HPUB, then the remaining ECS services.
Services on other compute adopt once the deployer they need has its own ADR.

Each service moves through the stages in "Adopting the standard": an optional
CI-only transition, then parallel running, then switch-over.

### Data Dashboard
**Today.** Its back-end image runs as six ECS services. A separate
infrastructure repository deploys it: it copies the most recent image into each
environment account and deploys Production first, without an approval step.
Containers run database migrations every time they start.

**1. CI-only transition (optional, time-boxed).**
- The pipeline builds the back-end image, pushes it to the central registry and
  records its digest. Data Dashboard's own build and push are removed, so the
  image is built once.
- Today its build workflow sends a `repository_dispatch` event to the
  infrastructure repository. That is replaced by a workflow in Data
  Dashboard's repository, triggered by `workflow_run` when a pipeline run on
  `main` succeeds, which reads the digest from the run record and sends it in
  the `repository_dispatch` event. The pipeline takes no part in this.
- The infrastructure repository deploys that digest instead of the most recent
  image.
- Live releases are otherwise unchanged, including Production first without
  approval. That is why this stage needs an end date.

**2. Parallel running.**
- The infrastructure repository creates a parallel set of the six services in
  each environment, which take no public traffic and whose image Terraform
  ignores.
- The containers need switches to start without migrations or background work,
  so only the live services change data.
- Environment accounts need pull access to the central registry.
- The settings list the parallel services under `deploy.components`, and the
  pipeline deploys them through every environment, with Production last and
  behind approval.
- The infrastructure repository keeps deploying the live services as before.

**3. Switch-over (when the team agrees).**
- The settings point at the live services, Terraform ignores their image, and
  the parallel services are removed.
- The infrastructure repository stops deploying the back end. Images are no
  longer copied between accounts.
- From then on, Production deploys last and behind approval.

**Not changed by this ADR.**
- The front end, also on ECS, follows the same stages once onboarded to the
  pipeline.
- The ingestion Lambda stays with the infrastructure repository until a Lambda
  deployer exists.
- Only `main` is deployed, so its automatic path (`dev`, `dpd`, staging and
  Production) moves to the pipeline. Environments deployed from their own
  branches stay as they are, unless the team agrees otherwise.

### HPUB
As reported by the team, it already promotes one image digest and its
Terraform ignores image changes, so it is closest to the contract and may go
straight to parallel running. To confirm: whether it deploys to one account or
two, and whether its SSM image pointer stays as an audit record.

### PETS
As reported by the team, it builds per environment and deploys to Lambda and
S3. It cannot adopt until it moves configuration to runtime (or holds a
time-boxed exception), and the Lambda and static-site deployers exist.

### To confirm with Data Dashboard and HPUB
That deploying only from `main` fits how they test in Development.