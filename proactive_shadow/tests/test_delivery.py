from __future__ import annotations

import json
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from carrotquest_mcp.reply_gateway import DeliveryUnknownError, ReplyError, ReplyTarget
from proactive_shadow.delivery import activate, process_one
from proactive_shadow.monitor import MOSCOW, connect


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "pilot.sqlite3"
        self.now = datetime(2026, 11, 13, 12, 0, tzinfo=MOSCOW)
        self.gateway = type("FakeGateway", (), {"send_reply": lambda *args, **kwargs: "789"})()
        self.target = ReplyTarget("123", "456", "Exact Name", "TAW", "telegram")

    def add_alert(self, db, at, issue="payment", active=True):
        db.execute("""INSERT OR REPLACE INTO machines
            (machine_id,partner_key,company_id,name,address,status,issues_json,checked_at)
            VALUES(1001,'nedovarkov',387794,'Machine','Address','attention',?,?)""",
            (json.dumps([issue] if active else []), at.isoformat()))
        db.execute("""INSERT INTO would_alerts
            (recorded_at,partner_key,company_id,machine_id,issue,channel,message_text)
            VALUES(?,'nedovarkov',387794,1001,?,'Telegram','Test alert')""",
            (at.isoformat(), issue))
        db.commit()

    def test_activation_skips_backlog_and_sends_once(self):
        with closing(connect(self.path)) as db:
            self.add_alert(db, self.now - timedelta(minutes=1))
        self.assertEqual(activate(self.path, self.now), 1)
        with closing(connect(self.path)) as db:
            self.add_alert(db, self.now + timedelta(minutes=1))
            with patch("proactive_shadow.delivery.resolve_partner", return_value=self.target), \
                 patch.object(self.gateway, "send_reply", create=True, return_value="789") as send:
                result = process_one(db, self.gateway, self.now + timedelta(minutes=2))
                self.assertEqual(result["status"], "sent")
                self.assertIsNone(process_one(db, self.gateway, self.now + timedelta(minutes=2)))
                send.assert_called_once()

    def test_unknown_send_is_not_retried(self):
        activate(self.path, self.now)
        with closing(connect(self.path)) as db:
            self.add_alert(db, self.now + timedelta(minutes=1))
            with patch("proactive_shadow.delivery.resolve_partner", return_value=self.target), \
                 patch.object(self.gateway, "send_reply", create=True,
                              side_effect=DeliveryUnknownError("uncertain")) as send:
                self.assertEqual(process_one(db, self.gateway, self.now + timedelta(minutes=2))["status"], "unknown")
                self.assertIsNone(process_one(db, self.gateway, self.now + timedelta(minutes=2)))
                send.assert_called_once()

    def test_resolved_issue_is_skipped(self):
        activate(self.path, self.now)
        with closing(connect(self.path)) as db:
            self.add_alert(db, self.now + timedelta(minutes=1), active=False)
            with patch("proactive_shadow.delivery.resolve_partner") as resolve:
                result = process_one(db, self.gateway, self.now + timedelta(minutes=2))
                self.assertEqual(result["reason"], "issue_resolved")
                resolve.assert_not_called()

    def test_read_outage_is_deferred_then_delivered_once(self):
        activate(self.path, self.now)
        with closing(connect(self.path)) as db:
            self.add_alert(db, self.now + timedelta(minutes=1))
            with patch("proactive_shadow.delivery.resolve_partner",
                       side_effect=ReplyError("Carrot Quest API is unreachable")):
                self.assertEqual(process_one(db, self.gateway, self.now + timedelta(minutes=2))["status"], "deferred")
            with patch("proactive_shadow.delivery.resolve_partner", return_value=self.target), \
                 patch.object(self.gateway, "send_reply", return_value="789") as send:
                self.assertEqual(process_one(db, self.gateway, self.now + timedelta(minutes=3))["status"], "sent")
                self.assertIsNone(process_one(db, self.gateway, self.now + timedelta(minutes=3)))
                send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
