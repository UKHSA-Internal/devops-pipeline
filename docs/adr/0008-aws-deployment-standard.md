# 8. AWS deployment standard

* **Status:** Proposed
* **Date:** 2026-12-17

## Context
The standard pipeline checks, tests, scans and builds a service, but its Deploy
and Verify steps are placeholders, so each team deploys to AWS in its own way.
This ADR proposes one standard for deployments, based on a review of the
application and infrastructure repositories of the three platforms agreed to
onboard with the pipeline: Data Dashboard, HPUB and Pre-Entry (PETS). Other
UKHSA services are likely to deploy in other ways; the standard is meant to
cover them too, but they were not part of this review.

| | Data Dashboard | HPUB | PETS |
|---|---|---|---|
| Compute | ECS; Lambda for ingestion | ECS; Lambda for event processing | Lambda, API Gateway, S3 and CloudFront |
| Who releases | A separate infrastructure repository | Its application repositories | Each application repository |
| Built once for every environment | Yes | Yes | No, built per environment |
| Deployed artifact identified by its content | No, the most recent image is deployed | Partly: digest or commit tag, and tags can be overwritten | No, a fixed package is overwritten |
| Promotion order and Production approval | Production first, with no approval step | Order enforced only when retagging; approval not visible in code | Manual per environment; approval not visible in code |
| Infrastructure code manages the deployed version | Yes | Yes, through an SSM parameter | No, code is deployed outside Terraform |
| Verification and restore | Not confirmed | Stability wait, health check and ECS circuit breaker | None found |

None of the three guarantees all the controls the Pipeline Standard requires:
Production approval, a known deployed artifact, verification and evidence. The
standard therefore fixes those controls, not the compute platform or how teams
write their infrastructure code.

## Decision
The pipeline deploys and verifies every release to AWS. This ADR defines the
contract every deployment meets, a first deployer for ECS, and how services
adopt it. Anything else needs its own ADR (see "Later decisions").

### Principles
1. **Build once, deploy that.** The image a run builds is the image it deploys
   to every environment.
2. **Releases and infrastructure are separate.** The pipeline releases.
   Infrastructure code manages infrastructure and takes no part in a release.
3. **Controls live in the pipeline,** so every service gets them without extra
   work.

### Obligations
1. **Immutable artifact.** One artifact per commit, identified by its content
   (for an image, its digest). Deploy never rebuilds.
2. **Ordered promotion.** An artifact reaches each environment only after the
   previous one, and Production only after the approval gate in ADR 0006.
3. **Keyless identity.** The pipeline assumes one role per service per
   environment through GitHub OIDC, trusted only for the service's repository
   and GitHub Environment.
4. **Verified outcome.** Every deployment is verified. On failure, promotion
   stops and the previous artifact is restored in that environment. Recovery
   to a known-good release is a new run through normal promotion and approval.
5. **Evidence.** The run record holds the artifact, environment, account,
   actor, time, verification result and any restore for every deployment. Run
   records are kept long term by publishing them, under a separate ADR.

### How it works
- An **orchestrator** in the pipeline takes each component through each
  environment in turn: promotion gate, role, deployer, verification, record.
- A **deployer** is a composite action for one target type, with two verbs:
  `deploy` and `restore`. "Restore" is used because the
  [low-level design](https://ukhsa.atlassian.net/wiki/spaces/DP/pages/712605698/Low+Level+Design+LLD)
  uses "rollback" for redeploying a verified artifact as a new run.
- The **ECS deployer** moves each listed service to a new task definition with
  the image digest. It verifies that every service runs that digest and that
  the health endpoint reports the deployed commit, as the low-level design's
  health contract requires. `restore` returns each service to its previous
  task definition; if that also fails, the run records both and stops.
- The low-level design's deployment controls still apply: a build that is no
  longer the latest on `main` is not deployed, and one environment deploys at
  a time. Its checksum check becomes the digest check.

### Settings
Settings file version 1.3 adds an optional `deploy.components` list, with new
Check rules:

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
- A component's services move to the same digest together. Components deploy
  one at a time, in list order, and a failure stops the rest.
- Deployments run only from `main`.
- Services run their own database migrations, which must be idempotent and
  backwards compatible.

### Infrastructure and the registry
Each team owns its service's infrastructure code, in whatever repository and
tool it chooses. In each environment, that code must provide:
- the services listed in the settings, created with a placeholder image and
  ignoring changes to the deployed image;
- the deploy role (obligation 3), allowed only to update those services;
- pull access to the central registry;
- configuration that differs between environments, supplied at runtime rather
  than built into the image;
- while adopting, the parallel services described below.

Images are pushed to one central ECR registry in a shared tools account,
tagged with their commit, with immutable tags. Only the pipeline pushes,
through an OIDC role bound to `main` of the calling repositories, and images
are not copied between accounts. Images are built for the platform each
service declares (ADR 0010, Arm image builds). This answers the low-level
design's open question on where images are published. The registry's owner is
to be agreed.

Images are kept by count, not age: a lifecycle rule keeps a fixed number of
the most recent images per repository, set by the registry owner, so the
image running in Production and the one before it are never removed. ECR
cannot see which image is running, so keeping images by promotion instead
waits for the later decision on marking promotion in the registry.

### Adopting the standard
### Adopting the standard
A new service has no existing deployment, so the pipeline deploys it from its
first release. A service with an existing deployment adopts in three stages:

1. **CI-only transition.** The settings have no `deploy.components`, so the
   pipeline builds, pushes the image and stops. On a push to `main`, the
   service's own workflow waits for the pipeline's image for that commit,
   reads its digest and hands it to the existing deployment, which deploys
   that digest. The service owns this handover and its credentials; the
   pipeline never calls another repository.
2. **Parallel running.** The pipeline deploys to a parallel set of the services
   in every environment. They take no public traffic and run with migrations
   and background work switched off. The existing deployment keeps deploying
   the live services through the handover, so both run the same image. The
   handover does not wait for the pipeline run, so a failure or approval wait
   on the parallel side does not hold up live releases.
3. **Switch-over,** when the team agrees. The settings point at the live
   services, the infrastructure code ignores their image, and the parallel
   services, the handover and the existing deployment are removed.

Until switch-over, live releases have none of the standard's controls, so each
adoption needs an owner and an end date.

### Exceptions
An approved Architecture Exception may relax obligations 1 and 2 (how an
artifact is built or promoted), for example for a service that must build per
environment. Obligations 3 to 5 cannot be relaxed: they are the controls the
standard exists to guarantee.

## Later decisions
Each needs its own ADR: `lambda`, `static-site` and `custom` deployers;
dependencies between components; deploy hooks; deploying branches other than
`main`; non-image artifacts; marking promotion on images in the registry; and a
standard infrastructure baseline, building on the shared Terraform modules and
reusable workflows that HPUB and PETS already use.

## Alternatives considered
- **Adopt one team's existing workflow.** None of the three meets all the
  controls, and it would tie the standard to one platform and one team's
  conventions.
- **Deploy releases from an infrastructure repository**, as Data Dashboard
  does. Every release depends on a second repository and an infrastructure
  run, outside the pipeline's controls. Allowed only as the CI-only transition.
- **Have the pipeline trigger each service's existing deployment.** The
  pipeline would need credentials for other repositories and knowledge of each
  mechanism, and the controls still would not apply.
- **Let infrastructure code manage the deployed image**, as Data Dashboard and
  HPUB do. Every release becomes an infrastructure change, and an apply can
  revert a release.
- **Switch over without parallel running.** A pipeline defect would break live
  environments with no fallback.

## Consequences
- Build must push images tagged with their commit and record their digest.
- The low-level design needs the in-environment restore and the digest check.
- Services that build per environment must move configuration to runtime or
  hold an exception.
- A restore does not undo migrations, so migrations must stay backwards
  compatible.
- Parallel running adds cost, and services need a way to start without
  migrations or background work.
- Branches other than `main` cannot be deployed through the pipeline until a
  later decision.

## Adoption
Data Dashboard is the pilot, then HPUB, then the remaining ECS services.
Services on other compute wait for their deployer.

### Data Dashboard
Today, a separate infrastructure repository deploys its back-end image, which
runs as six ECS services. Triggered by a `repository_dispatch` event from the
application repository, it copies the most recent image into each environment
account and deploys Production first, with no approval step. Its containers
run database migrations at every start.
- **CI-only transition:** its build workflow stops building and pushing, and
  sends the pipeline's digest in the existing `repository_dispatch` event. The
  infrastructure repository deploys that digest instead of the most recent
  image. Production still deploys first, without approval, until switch-over.
- **Parallel running:** the infrastructure repository creates a parallel set of
  the six services. The containers need switches to start without migrations
  or background work, and environment accounts need pull access to the central
  registry.
- **Switch-over:** the infrastructure repository stops deploying the back end
  and copying images. Production then deploys last, behind approval.
- **Not covered:** the front end, also on ECS, follows once onboarded. The
  ingestion Lambda stays with the infrastructure repository until a Lambda
  deployer exists. Only the automatic path (`dev`, `dpd`, staging and
  Production) moves; environments deployed from their own branches are
  unchanged unless the team agrees otherwise.

### HPUB
Closest to the contract: it builds each image once and deploys it with OIDC, a
stability wait and a health check. To adopt:
- Terraform reads the deployed image from an SSM parameter that the deploy
  workflows overwrite. It must stop managing the image, or an apply could
  revert a release.
- Images must be immutable and promoted by digest, not by retagging.
- The health endpoint must report the deployed commit; today it reports only a
  status.
- It builds from `develop` as well as `main`.
- Its event-processing Lambdas stay as they are until a Lambda deployer exists.

### PETS
Furthest from the contract, and it does not use ECS. It builds per
environment, overwrites a fixed package on each deployment, and also updates
API Gateway and loads reference data when it deploys. It needs runtime
configuration or an exception, and cannot adopt until the Lambda and
static-site deployers exist.

### To confirm with the teams
- Data Dashboard and HPUB: that deploying only from `main` fits how they test.
- Data Dashboard: how a deployment is verified and restored today.
- HPUB: whether Production needs approval in its GitHub Environment settings;
  whether each environment has its own AWS account; how migrations run in
  Production; and whether the scheduled jobs its back-end containers set up at
  start actually run.