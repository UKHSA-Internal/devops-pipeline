# 8. AWS deployment standard

* **Status:** Proposed
* **Date:** 2026-12-16

## Context
The standard pipeline checks, tests, scans and builds a service, but its Deploy
and Verify steps are placeholders. To propose a standard for deployments, we
reviewed how three UKHSA platforms deploy to AWS today, from their application
and infrastructure repositories: Data Dashboard, HPUB and Pre-Entry (PETS).

| | Data Dashboard | HPUB | PETS | Addressed by |
|---|---|---|---|---|
| Compute | ECS; Lambda for ingestion | ECS; Lambda for event processing | Lambda, API Gateway, S3 and CloudFront | One deployer per target |
| Who releases | A separate infrastructure repository | Its application repositories | Each application repository | Principle: releases and infrastructure are separate |
| Built once for every environment | Yes | Yes | No, built per environment | Obligation 1 |
| Deployed artifact identified by its content | No, the most recent image is deployed | Partly: digest or commit tag, and tags can be overwritten | No, a fixed package is overwritten | Obligation 1 |
| Promotion order and Production approval | Production first, with no approval step | Order enforced only when retagging; approval not visible in code | Manual per environment; approval not visible in code | Obligation 2 |
| Infrastructure code manages the deployed version | Yes | Yes, through an SSM parameter | No, code is deployed outside Terraform | Principle: releases and infrastructure are separate |
| Verification and restore | Not confirmed | Stability wait, health check and ECS circuit breaker | None | Obligation 4 |

Between them, the platforms use three deployment primitives: an image
deployed to ECS, code deployed to Lambda, and static assets synced to S3.
Around those primitives they differ in almost everything, and the controls
the Pipeline Standard requires (Production approval, a known deployed
artifact, verification and evidence) depend on each team's workflow rather
than being guaranteed. A standard therefore needs to fix the controls, not
the compute platform or how a team organises its infrastructure code.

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
- The team that owns a service owns its infrastructure code. This ADR does not
  decide where that code lives; it only requires what follows.
- Terraform (or equivalent) owns the infrastructure and an initial placeholder
  image. It ignores changes to the deployed image, which only the pipeline
  sets.
- Images are pushed to one central ECR registry in a shared tools account,
  tagged with their commit, with immutable tags and pull access for each
  environment account. Only the pipeline pushes, through an OIDC role bound to
  `main` of the calling repositories. Images are not copied between accounts.
- Where images are published was an open question in the low-level design;
  this answers it. The run record is the record of promotion; marking a
  promotion on the image in the registry is a later decision.
- Images are built for the platform the service declares in its settings,
  `linux/amd64` or `linux/arm64` (ADR 0010, Arm image builds).
- Configuration that differs between environments is supplied by each
  environment at runtime, not built into the image, so the same image can be
  deployed everywhere.

### Adopting the standard
- **New services** have no existing deployment, so they skip the stages below:
  their infrastructure code creates the services with a placeholder image, and
  the pipeline deploys from the first release.
- **CI-only transition.** A service with an existing deployment first uses the
  pipeline for CI only. This is required if that deployment builds its own
  image, so the image is built once:
  1. The service's settings have no `deploy.components`, so the pipeline
     checks, tests, scans and builds, pushes the image tagged with its commit,
     records its digest in the run record and stops.
  2. The service's own workflow, triggered by a push to `main`, waits for the
     pipeline's image for that commit to appear in the registry, reads its
     digest and starts the existing deployment.
  3. The existing deployment deploys that digest, not the most recent image.

  This handover depends only on the image, not on the pipeline run finishing,
  so it keeps working during parallel running, when the run goes on to deploy
  the parallel services and waits for Production approval. The handover and
  its credentials belong to the service; the pipeline never calls another
  repository.
- **Parallel running.** The pipeline deploys to a parallel set of services in
  each environment, created by the service's infrastructure code. They take no
  public traffic and run with migrations and background work switched off, so
  only the existing deployment changes data or processes work. The existing
  deployment keeps deploying the live services through the handover, so both
  run the same image.
- **Switch-over** is per service, when its team agrees: point the settings at
  the live services, make the infrastructure code ignore their image, remove
  the parallel services, and turn off the existing deployment and the handover.

Until switch-over, releases to the live services have none of the standard's
approval, verification or evidence, so each adoption needs an owner and an
agreed end date.

### Exceptions
Exceptions use an approved Architecture Exception. An exception may relax how
an artifact is built or promoted (obligations 1 and 2), for example a service
that must build per environment, but never identity, verification or evidence
(obligations 3 to 5), because those are the controls the standard exists to
guarantee.

## Later decisions
Each needs its own ADR, including its verification: `lambda`, `static-site`
and `custom` deployers; `depends_on` between components; deploy hooks; a route
for deploying feature branches; non-image artifacts; marking promotions on the
image in the registry; and a standard infrastructure baseline for deploy
targets, building on the shared Terraform modules and reusable workflows teams
already use.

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
- Build must push images tagged with their commit and record their digest.
- The low-level design needs the in-environment restore and digest check.
- Services that build per environment must move configuration to runtime or
  hold an exception.
- A restore does not undo migrations, so migrations must stay backwards
  compatible.
- Parallel running adds cost while both run, and services need a way to start
  without migrations or background work.
- Until a service switches over, its live releases are not covered by the
  standard's approval, verification or evidence, so each adoption needs an
  owner and an end date.
- Teams cannot deploy branches other than `main` through the pipeline until a
  later decision provides a route.

## Adoption
Data Dashboard is the pilot, followed by HPUB, then the remaining ECS services.
Services on other compute adopt once the deployer they need has its own ADR.

Each service with an existing deployment moves through the stages in
"Adopting the standard": a CI-only transition where needed, then parallel
running, then switch-over.

### Data Dashboard
**Today.** Its back-end image runs as six ECS services. A separate
infrastructure repository deploys it: it copies the most recent image into each
environment account and deploys Production first, without an approval step.
Containers run database migrations every time they start.

**1. CI-only transition (time-boxed).** Required, because its existing
deployment uses an image Data Dashboard builds itself.
- The pipeline builds the back-end image and pushes it to the central
  registry.
- Today its build workflow, triggered by a push to `main`, builds and pushes
  the image, then sends a `repository_dispatch` event to the infrastructure
  repository. It stops building and pushing; instead it waits for the
  pipeline's image for that commit, reads its digest and sends it in the same
  event. The pipeline takes no part in this.
- The infrastructure repository deploys that digest instead of the most recent
  image.
- Live releases are otherwise unchanged, including Production first without
  approval, until switch-over.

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
- The infrastructure repository keeps deploying the live services through the
  handover, so the live and parallel services run the same image.

**3. Switch-over (when the team agrees).**
- The settings point at the live services, Terraform ignores their image, and
  the parallel services are removed.
- The infrastructure repository stops deploying the back end, and the
  handover is removed. Images are no longer copied between accounts.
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
Closest to the contract: it builds each image once, configures it at runtime,
and deploys it with OIDC, a stability wait and a health check. To adopt:
- Terraform must stop managing the deployed image, which it currently reads
  from an SSM parameter, or a scheduled apply could revert a release.
- Images must be immutable and promoted by digest rather than by retagging.
- Its health endpoint must report the deployed commit.
- Its back-end containers set up scheduled jobs at start, so parallel services
  need a switch for background work.
- It builds from `develop` as well as `main`, so deploying only from `main`
  needs agreeing.
- Its event-processing Lambdas stay as they are until a Lambda deployer exists.

### PETS
Furthest from the contract, and it does not use ECS. To adopt:
- It needs runtime configuration, or a time-boxed exception, instead of
  building per environment.
- Its deployments also update API Gateway and load reference data, which need
  a deployer or deploy hooks.
- It deploys from