import json
import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARDS_DIR = REPO_ROOT / "rootfs/usr/share/grafana/oauth2/dashboards"
GATEWAY_DASHBOARD = DASHBOARDS_DIR / "drycc_gateway.json"


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with GATEWAY_DASHBOARD.open(encoding="utf-8") as dashboard_file:
            cls.gateway = json.load(dashboard_file)

    def gateway_queries(self):
        for panel in self.gateway["panels"]:
            if panel["type"] == "row":
                continue
            for target in panel.get("targets", []):
                if target.get("expr"):
                    yield panel, target

    def test_gateway_queries_honor_namespace_selection(self):
        metric_pattern = re.compile(r"\b(envoy_[a-zA-Z0-9_:]+)(\{[^}]*\})?")
        label_list_pattern = re.compile(r"\b(?:by|without)\s*\([^)]*\)")

        for panel, target in self.gateway_queries():
            with self.subTest(panel=panel["title"], ref_id=target["refId"]):
                expression = label_list_pattern.sub("", target["expr"])
                metrics = list(metric_pattern.finditer(expression))
                self.assertTrue(metrics, "query must reference at least one Envoy metric")

                for metric in metrics:
                    with self.subTest(metric=metric.group(1)):
                        self.assertIn(
                            'namespace=~"$app"',
                            metric.group(2) or "",
                            "every metric selector must honor the selected namespace(s)",
                        )

    def test_downstream_latency_preserves_namespace(self):
        panel = next(
            panel
            for panel in self.gateway["panels"]
            if panel["title"] == "Downstream Latency"
        )
        targets = [target for target in panel["targets"] if target.get("expr")]
        self.assertEqual(3, len(targets))

        for target in targets:
            with self.subTest(ref_id=target["refId"]):
                aggregation = re.search(r"sum\s+by\s*\(([^)]*)\)", target["expr"])
                self.assertIsNotNone(aggregation, "latency query must aggregate with sum by")
                labels = {
                    label.strip()
                    for label in aggregation.group(1).split(",")
                    if label.strip()
                }
                self.assertEqual({"le", "namespace"}, labels)

    def test_dashboard_json_files_are_valid(self):
        paths = sorted(DASHBOARDS_DIR.glob("*.json"))
        self.assertTrue(paths, "no dashboard JSON files found")

        for path in paths:
            with self.subTest(path=path.name):
                with path.open(encoding="utf-8") as dashboard_file:
                    json.load(dashboard_file)

    def test_byte_rate_panels_use_bytes_per_second(self):
        expected_titles = {
            "TCP Downstream Bytes Rx/second",
            "TCP Downstream Bytes Tx/Second",
            "Upstream Bytes Rx/Second",
            "Upstream Bytes Tx/Second",
        }
        panels = [
            panel
            for panel in self.gateway["panels"]
            if panel["title"] in expected_titles
        ]
        self.assertEqual(expected_titles, {panel["title"] for panel in panels})

        for panel in panels:
            with self.subTest(panel=panel["title"]):
                self.assertEqual("Bps", panel["fieldConfig"]["defaults"].get("unit"))


if __name__ == "__main__":
    unittest.main()
