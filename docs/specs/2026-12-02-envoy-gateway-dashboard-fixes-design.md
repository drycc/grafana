# Envoy Gateway Dashboard Fixes

## Intent

Fix the review findings in the Envoy Gateway data-plane dashboard so namespace selection applies consistently, byte rates are displayed with useful units, and future dashboard regressions are caught by automated tests.

## Goals

- Apply the existing multi-value `app` variable as `namespace=~"$app"` to every data query in `drycc_gateway.json`.
- Preserve the `namespace` dimension in downstream latency histogram aggregation and legends.
- Display the four byte-throughput panels with Grafana's `Bps` unit.
- Add standard-library Python regression tests that parse the real dashboard JSON and fail when queries lose namespace scoping.
- Run the regression tests from `make test` alongside the existing style checks.

## Non-goals

- Do not redesign the upstream dashboard or add control-plane panels.
- Do not restore removed Istio-specific panels.
- Do not change the dashboard UID, variable name `app`, datasource UID, or existing URL compatibility.
- Do not add a Prometheus/Grafana service dependency to the unit tests.

## Constraints

- Keep changes minimal and consistent with the existing JSON dashboard and Makefile.
- Tests must use the real dashboard files and only Python's standard library.
- Existing Python style checks must remain part of the default test target.

## Approaches

1. **Targeted query fixes plus regression tests (selected):** Patch only the incorrect selectors, aggregations, legends, and units. This directly addresses the observed bugs without changing the dashboard's overall design.
2. **Replace the dashboard with a newly generated upstream version:** Rejected because upstream contains the same unscoped queries and a wholesale replacement would create unnecessary compatibility risk.
3. **Remove the namespace variable:** Rejected because namespace filtering is useful and most panels already support it.

The user approved the review recommendations by requesting that the fixes be started.

## Design

For each currently unscoped metric selector, add `namespace=~"$app"`; use `sum by (namespace)` for aggregate traffic/response panels where per-namespace results are useful. Change downstream latency aggregation to retain both `le` and `namespace`, and update its legends to show the namespace and percentile. Set the four byte-rate panels to `Bps`.

Add `tests/test_dashboards.py` using `unittest`. One test will reject data queries without the namespace selector; another will require downstream latency queries to preserve the namespace dimension. Wire these tests into a `test-dashboards` Makefile target and make `test` depend on it.
