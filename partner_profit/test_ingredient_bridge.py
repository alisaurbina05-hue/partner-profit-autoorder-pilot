import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import ingredient_bridge


class IngredientBridgeTest(unittest.TestCase):
    def test_partner_scope_and_cached_snapshot(self):
        calls = []

        class FakeClient:
            def __init__(self, _access, timeout=120):
                pass

            def request(self, method, _fields=None):
                calls.append(method)
                if method == "GetVendingMachines":
                    return {"VendingMachines": [
                        {"VendingMachineId": 101, "CompanyId": 387794,
                         "VendingMachineName": "Партнёрский ТА", "AutomatNumber": "42"},
                        {"VendingMachineId": 202, "CompanyId": 384502,
                         "VendingMachineName": "Чужой ТА", "AutomatNumber": "43"},
                    ]}
                return {"Sales": [
                    {"VendingMachine": 101, "Sum": 100, "GoodsName": "Американо 250 мл",
                     "ExternalId": "sale-1", "DateTime": "02.12.2026 10:00:00"},
                    {"VendingMachine": 202, "Sum": 100, "GoodsName": "Американо 250 мл",
                     "ExternalId": "sale-2", "DateTime": "02.12.2026 10:00:00"},
                ]}

        module = SimpleNamespace(KiTClient=FakeClient, load_access_data=lambda: object())
        ingredient_bridge._cached_data = None
        with tempfile.TemporaryDirectory() as folder:
            dashboard = ingredient_bridge.get_dashboard(lambda: module, 387794, "Алексей Недоварков",
                now=datetime(2026, 12, 2, 12, tzinfo=timezone.utc), cache_dir=Path(folder))
            self.assertEqual(dashboard["company_id"], 387794)
            self.assertEqual([machine["id"] for machine in dashboard["machines"]], ["101"])
            self.assertEqual(dashboard["all_sales"], 1)  # two queried windows return the same fake sale
            self.assertEqual(len(dashboard["sales_events"]), 1)
            self.assertTrue((Path(folder) / "ingredient_snapshot_387794.json").exists())
            self.assertIn("GetSales", calls)
            other = ingredient_bridge.get_dashboard(lambda: module, 384502, "Другая компания",
                now=datetime(2026, 12, 2, 12, tzinfo=timezone.utc), cache_dir=Path(folder))
            self.assertEqual(other["company_id"], 384502)
            self.assertEqual([machine["id"] for machine in other["machines"]], ["202"])


if __name__ == "__main__":
    unittest.main()
