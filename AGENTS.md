# Drycc Grafana — Agent Instructions

> Component of the Drycc Workflow platform. `../workflow/AGENTS.md` defines
> the platform-wide rules — Language, commit format, design and test
> discipline, the Controller API contract, CI-injected build variables
> (DEV_REGISTRY/CODENAME), and the integration architecture — and they
> apply in full here. This file adds only the rules specific to this
> repository; update it in the same commit that changes them.

## Project

Grafana is a graphing application for time series data. This repository
packages a Grafana installation for Kubernetes; it is agnostic to Workflow
and can be installed standalone with the monitoring suite.

## Build and Test

- `make build` / `make push` — build and push the container image
  (`rootfs/` is the build context).
- `make test` — `test-dashboards` (Python unittest in python-dev) plus
  `test-style` (flake8 on `rootfs/usr/share/grafana/oauth2`).
