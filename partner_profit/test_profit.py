import tempfile
import unittest
from pathlib import Path

from server import allowed_origin, change, connect, overview


class ProfitTest(unittest.TestCase):
    def test_public_origin_is_exact(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"PARTNER_PROFIT_PUBLIC_ORIGIN": "https://partner.example"}):
            self.assertTrue(allowed_origin("https://partner.example", 8765))
            self.assertFalse(allowed_origin("https://partner.example.evil", 8765))
            self.assertFalse(allowed_origin("http://partner.example", 8765))
            self.assertTrue(allowed_origin("http://127.0.0.1:8765", 8765))

    def test_monthly_profit_and_saved_prices(self):
        with tempfile.TemporaryDirectory() as folder:
            db = connect(Path(folder) / "profit.sqlite3")
            try:
                change(db, "/api/rent", {"machine_id": 1, "amount": 1000})
                change(db, "/api/recurring", {"title": "Связь", "amount": 200})
                change(db, "/api/expense", {"month": "2026-11", "machine_id": 1,
                                            "title": "Ремонт", "amount": 300})
                change(db, "/api/royalty", {"percent": 10})
                change(db, "/api/product-cost", {"name": "Тестовый кофе", "cost": 25})
                kit = {"machines": [{"VendingMachineId": 1, "VendingMachineName": "А"}],
                       "sales": [{"VendingMachine": 1, "GoodsName": "Тестовый кофе", "Sum": 100},
                                 {"VendingMachine": 1, "GoodsName": "Тестовый кофе", "Sum": 100}],
                       "as_of": "2026-11-02T12:00:00"}
                result = overview(db, "2026-11", kit)
                self.assertEqual(result["revenue"], 200)
                self.assertEqual(result["cogs_known"], 50)
                self.assertEqual(result["estimated_profit"], -1370)
                self.assertTrue(result["complete"])

                label = db.execute("SELECT label FROM ingredient LIMIT 1").fetchone()[0]
                change(db, "/api/ingredient", {"label": label, "quantity": 1000,
                                                "price": 1500, "source": "Вручную"})
                self.assertEqual(db.execute("SELECT price FROM ingredient WHERE label=?",
                                            (label,)).fetchone()[0], 1500)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
