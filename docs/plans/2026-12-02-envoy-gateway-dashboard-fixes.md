# Envoy Gateway Dashboard Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every Envoy Gateway dashboard query honor namespace selection, display byte rates correctly, and prevent these regressions with automated tests.

**Architecture:** Keep the existing dashboard structure and patch only query selectors, aggregations, legends, and units. Add standard-library `unittest` coverage that parses the real JSON files, then invoke it from the existing Makefile test target.

**Tech Stack:** Grafana dashboard JSON, PromQL, Python 3 standard library, GNU Make.

**Spec:** `docs/specs/2026-12-02-envoy-gateway-dashboard-fixes-design.md`

## Global Constraints

- Preserve dashboard UID `bb2f5242-9429-4f60-b520-20b7c70a0a9a`, variable name `app`, and datasource UID `prometheus_on_drycc`.
- Use `namespace=~"$app"` so multi-selection and All continue to work.
- Tests must use real dashboard JSON and only Python's standard library.
- Do not add live Prometheus/Grafana dependencies or restore Istio panels.

## Review Focus

- Multiple namespaces selected together: every data query must retain the regex namespace selector; covered by Task 1's scope test.
- All namespaces selected: queries must keep using `$app`, whose existing `allValue` is `.*`; covered by Task 1's scope test.
- Downstream latency across namespaces: `le` and `namespace` must both survive aggregation; covered by Task 1's histogram test.
- Malformed dashboard JSON: test discovery must parse every dashboard file and report the path; covered by Task 2's JSON test.
- Existing Python checks: `make test` must continue to run `test-style`; covered by Task 2's final full test run.

---

### Task 1: Namespace-correct Gateway Queries

**Files:**
- Create: `tests/test_dashboards.py`
- Modify: `rootfs/usr/share/grafana/oauth2/dashboards/drycc_gateway.json`

**Interfaces:**
- Consumes: Existing dashboard `templating.list` variable named `app` and panel `targets[].expr` strings.
- Produces: `DashboardTests.test_gateway_queries_honor_namespace_selection` and `DashboardTests.test_downstream_latency_preserves_namespace`; all gateway data queries consume `$app` consistently.

- [ ] **Step 1: Write failing tests**

Create `tests/test_dashboards.py` with a `DashboardTests(unittest.TestCase)` class that loads `rootfs/usr/share/grafana/oauth2/dashboards/drycc_gateway.json` relative to the repository root. Add:
- `test_gateway_queries_honor_namespace_selection`: iterate every non-row panel's non-empty `targets[].expr`; assert each contains `namespace=~"$app"`, reporting panel title and refId on failure.
- `test_downstream_latency_preserves_namespace`: find the panel titled `Downstream Latency`; assert all three expressions retain both `le` and `namespace` in the `sum by (...)` aggregation.

- [ ] **Step 2: Run tests to verify RED**

Run: `python3 -m unittest tests.test_dashboards -v`
Expected: FAIL; the scope test identifies the nine unscoped queries and the histogram test identifies the missing `namespace` aggregation dimension.

- [ ] **Step 3: Apply minimal dashboard fixes**

In `drycc_gateway.json`:
- Add `namespace=~"$app"` to the selectors for Live servers, Downstream RPS, all three Downstream Latency queries, and all four Upstream response-class queries.
- Change downstream histogram aggregation to `sum by (le, namespace)` and legends to `{{namespace}} P90`, `{{namespace}} P50`, and `{{namespace}} P99`.
- Add `sum by (namespace)` to the Downstream RPS and four response-class panels, and update their legends to `{{namespace}}`.
- Leave all unrelated panels and dashboard metadata unchanged.

- [ ] **Step 4: Run tests to verify GREEN**

Run: `python3 -m unittest tests.test_dashboards -v`
Expected: PASS, 2 tests.

- [ ] **Step 5: Commit Task 1**

```bash
git add docs/specs/2026-12-02-envoy-gateway-dashboard-fixes-design.md docs/plans/2026-12-02-envoy-gateway-dashboard-fixes.md tests/test_dashboards.py rootfs/usr/share/grafana/oauth2/dashboards/drycc_gateway.json
git commit -m "fix(grafana): scope gateway queries by namespace"
```

### Task 2: Byte Units and CI Regression Coverage

**Files:**
- Modify: `rootfs/usr/share/grafana/oauth2/dashboards/drycc_gateway.json`
- Modify: `tests/test_dashboards.py`
- Modify: `Makefile`

**Interfaces:**
- Consumes: `DashboardTests` and the real dashboard directory from Task 1.
- Produces: `test_dashboard_json_files_are_valid`; Make targets `test-dashboards` and `test`, where `test` runs both dashboard and style checks.

- [ ] **Step 1: Write a failing byte-unit test**

Add `test_byte_rate_panels_use_bytes_per_second`: assert the four panels titled TCP Downstream Bytes Rx/second, TCP Downstream Bytes Tx/Second, Upstream Bytes Rx/Second, and Upstream Bytes Tx/Second have `fieldConfig.defaults.unit == "Bps"`.

- [ ] **Step 2: Run tests to verify RED**

Run: `python3 -m unittest tests.test_dashboards -v`
Expected: FAIL only because the four byte-rate units are unset; the two Task 1 tests remain green.

- [ ] **Step 3: Set byte units**

Set `fieldConfig.defaults.unit` to `Bps` on exactly those four panels.

- [ ] **Step 4: Add dashboard JSON validation**

Add `test_dashboard_json_files_are_valid`, which iterates `rootfs/usr/share/grafana/oauth2/dashboards/*.json` and calls `json.load` for each, using `subTest(path=...)` so any malformed file is identified. This pins the existing valid-JSON contract without adding external dependencies.

- [ ] **Step 5: Wire tests into Make**

Add `test-dashboards`, running `${TEST_ENV_PREFIX} python3 -m unittest discover -s tests -p 'test_*.py' -v`. Change `test` to depend on `test-dashboards test-style`, and add `test-dashboards` to `.PHONY`.

- [ ] **Step 6: Run focused and complete verification**

Run: `python3 -m unittest discover -s tests -p 'test_*.py' -v`
Expected: PASS, 4 tests.

Run: `make test-dashboards TEST_ENV_PREFIX=`
Expected: PASS using the host Python.

Run: `make test`
Expected: dashboard tests and existing style tests pass. If container infrastructure is unavailable, record the exact infrastructure failure and run the equivalent host style command only if its dependencies are already installed; do not install dependencies or claim the container target passed.

Also run `git diff --check` and parse all dashboard JSON with the test suite.

- [ ] **Step 7: Commit Task 2**

```bash
git add Makefile tests/test_dashboards.py rootfs/usr/share/grafana/oauth2/dashboards/drycc_gateway.json
git commit -m "test(grafana): validate gateway dashboard configuration"
```
