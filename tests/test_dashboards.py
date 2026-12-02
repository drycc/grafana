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
        for panel, target in self.gateway_queries():
            with self.subTest(panel=panel["title"], ref_id=target["refId"]):
                self.assertIn(
                    'namespace=~"$app"',
                    target["expr"],
                    "query must honor the selected namespace(s)",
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


if __name__ == "__main__":
    unittest.main()
