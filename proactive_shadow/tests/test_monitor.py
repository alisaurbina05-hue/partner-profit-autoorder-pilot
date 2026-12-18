from __future__ import annotations

import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from proactive_shadow.daily_report import build_report, send_report
from proactive_shadow.dashboard import build_pilot_view
from proactive_shadow.monitor import MOSCOW, apply_snapshot, connect, evaluate


class ShadowMonitorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "pilot.sqlite3"
        self.now = datetime(2026, 11, 9, 18, 0, tzinfo=MOSCOW)
        self.machine = {"VendingMachineId": 1001, "CompanyId": 387794,
                        "VendingMachineName": "Точка 1001", "Address": "Москва"}

    def state(self, minutes_ago: int, *, status: str = "") -> dict:
        return {"VendingMachineId": 1001, "CompanyId": 387794,
                "DateTime": (self.now - timedelta(minutes=minutes_ago)).strftime("%d.%m.%Y %H:%M:%S"),
                "Statuses": status}

    def poll(self, state: dict | None, at: datetime | None = None) -> dict:
        with closing(connect(self.path)) as db:
            return apply_snapshot(db, [self.machine], [state] if state else [], at or self.now)

    def test_first_observation_is_baseline_and_new_episode_once(self) -> None:
        self.assertEqual(self.poll(self.state(15))["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(15))["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(1))["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(15))["would_alerts"], 1)
        self.assertEqual(self.poll(self.state(15))["would_alerts"], 0)
        view = build_pilot_view(self.path, self.now)
        alexey = next(partner for partner in view["partners"] if partner["slug"] == "nedovarkov")
        self.assertEqual(view["totals"]["partners"], 25)
        naumenko = next(partner for partner in view["partners"] if partner["slug"] == "naumenko")
        self.assertEqual(naumenko["channel"], "Carrot Quest / МАХ")
        novoselova = next(partner for partner in view["partners"] if partner["slug"] == "novoselova")
        self.assertEqual(novoselova["channel"], "Carrot Quest / МАХ")
        tyulmenkov = next(partner for partner in view["partners"] if partner["slug"] == "tyulmenkov")
        self.assertEqual(tyulmenkov["company_ids"], (390462, 397403))
        self.assertEqual(alexey["would_alerts_24h"], 1)
        self.assertEqual(alexey["by_issue_24h"], {"offline": 1})
        self.assertEqual(view["recent_alerts"][0]["channel"], "Telegram")

    def test_missing_or_stale_state_does_not_clear_payment_fault(self) -> None:
        self.poll(self.state(1, status="2"))
        self.assertEqual(self.poll(None)["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(40, status="2"))["would_alerts"], 1)  # offline starts
        self.assertEqual(self.poll(self.state(1, status="2"))["would_alerts"], 0)  # payment remains active
        self.assertEqual(self.poll(self.state(1))["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(1, status="2"))["would_alerts"], 1)

    def test_no_state_never_invents_alert_and_report_counts_events(self) -> None:
        self.poll(None)
        self.assertEqual(self.poll(self.state(1))["would_alerts"], 0)
        self.assertEqual(self.poll(self.state(1, status="29"))["would_alerts"], 1)
        report_date, body = build_report(self.path, self.now.replace(hour=19))
        self.assertEqual(report_date, "2026-11-09")
        self.assertIn("Предполагаемых уведомлений: 1", body)
        self.assertIn("Нет обмена по шине: 1", body)
        self.assertIn("ИП Науменко Дмитрий Олегович — 0", body)

    def test_future_timestamp_does_not_create_issue(self) -> None:
        state = self.state(1)
        state["DateTime"] = (self.now + timedelta(minutes=3)).strftime("%d.%m.%Y %H:%M:%S")
        ping, flags = evaluate(state, self.now)
        self.assertIsNone(ping)
        self.assertTrue(all(value is None for value in flags.values()))

    def test_daily_report_targets_owner_only_and_is_not_duplicated(self) -> None:
        self.poll(self.state(1))
        calls = []

        class FakeApi:
            def call(self, method, payload):
                calls.append((method, payload))
                return {"message_id": 42, "chat": {"id": 123}}

        class FakeDelivery:
            owner_chat_id = 123
            _api = FakeApi()

            def __init__(self, root):
                pass

        with patch("proactive_shadow.daily_report.TelegramDelivery", FakeDelivery):
            self.assertEqual(send_report(self.path, self.now.replace(hour=19))["status"], "sent")
            self.assertEqual(send_report(self.path, self.now.replace(hour=19))["status"], "already_sent")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "sendMessage")
        self.assertEqual(calls[0][1]["chat_id"], 123)


if __name__ == "__main__":
    unittest.main()
