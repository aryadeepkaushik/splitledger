import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db
import app as app_mod


class SplitLedgerV3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        db.DB_PATH = self.tmp.name
        db.init_db()
        app_mod.app.config["TESTING"] = True
        app_mod.app.config["WTF_CSRF_ENABLED"] = False
        self.client = app_mod.app.test_client()

    def tearDown(self):
        if os.path.exists(self.tmp.name):
            os.remove(self.tmp.name)

    def test_adjustment_split(self):
        splits, err = app_mod.compute_splits(100000, "adjustment", [{"user_id": 1, "value": 100}, {"user_id": 2, "value": -100}])
        self.assertIsNone(err)
        self.assertEqual([s[1] for s in splits], [60000, 40000])

    def test_itemized_split_with_tax(self):
        items = [{"name": "Pizza", "amount": 500, "assigned_user_ids": [1, 2]}, {"name": "Coke", "amount": 100, "assigned_user_ids": [2]}]
        splits, err = app_mod.compute_splits(66000, "itemized", [], items=items)
        self.assertIsNone(err)
        self.assertEqual(sum(s[1] for s in splits), 66000)

    def test_overall_balances_and_group_modes(self):
        ov = self.client.get("/api/overview/balances?user_id=1").get_json()
        self.assertIn("net_paise", ov)
        g_simp = self.client.get("/api/groups/1").get_json()
        self.assertEqual(sum(b["net_paise"] for b in g_simp["member_balances"]), 0)


if __name__ == "__main__":
    unittest.main()
