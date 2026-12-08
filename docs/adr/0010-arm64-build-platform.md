# 10. arm64 build platform

* **Status:** Proposed
* **Date:** 2026-12-03

## Context
Build produces only `linux/amd64` images, on `ubuntu-latest`. Services that run
on arm64 (for example on Graviton) can't get a matching image from the pipeline.

## Decision
- A new optional settings field, `build.platform`, is registered under settings
  file version 1.2. Allowed values are `linux/amd64` (the default) and
  `linux/arm64`. It sits at the top level, with the future `build.*`, `registry`
  and `deploy` settings.
- New rule CHK-19 (Error): `build.platform` must be `linux/amd64` or
  `linux/arm64`.
- For `linux/arm64`, Build runs on the native runner `ubuntu-24.04-arm` and
  builds with `docker build --platform`. We chose a native runner over QEMU
  emulation for speed and reliability.
- Images are single-platform. There are no multi-architecture manifests.
- Check, Test, Scan, Deploy and Verify stay on x86 runners.
- The run record gains a top-level `build.platform`, `null` when Build did not
  run.
- Existing settings files keep passing, so this is not a breaking change.
- The release smoke test uses version 1.2 with `linux/arm64`, because Build
  doesn't run on pull requests and the arm runner would otherwise go untested
  until a service's first push to `main`. The sample app's own settings stay on
  the default.

## Alternatives considered
- **QEMU emulation on x86 runners:** slower, and prone to emulation faults.
- **Multi-architecture images:** deferred until a service needs both.
- **Nesting the field under `service`:** build settings are not service identity.

## Consequences
- Services can ship arm64 images by setting one field.
- Nothing yet proves an arm64 image runs at deploy time, because Deploy and
  Verify run on x86 and Deploy isn't implemented.
- `ubuntu-24.04-arm` runners must be enabled for the organisation. If they
  aren't, a Build job that targets `linux/arm64` waits in the queue instead of
  failing. Arm runner minutes also depend on the organisation's plan.
- The low-level design needs updating for the Build stage, the settings rules
  and the run record.
