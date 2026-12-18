from __future__ import annotations

import unittest
import json
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from proactive_dashboard.server import MOSCOW, SnapshotCache, build_incidents, build_monitor_fallback, build_overview, read_history


class OverviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 10, 23, 14, 0, tzinfo=MOSCOW)
        self.machines = {
            number: {"VendingMachineId": number, "VendingMachineName": f"Точка {number}"}
            for number in (1, 2, 3, 4)
        }

    def ping(self, minutes_ago: int) -> str:
        return (self.now - timedelta(minutes=minutes_ago)).strftime("%d.%m.%Y %H:%M:%S")

    def test_missing_state_is_unknown_and_stale_codes_do_not_create_new_faults(self) -> None:
        states = {
            1: {"DateTime": self.ping(2)},
            2: {"DateTime": self.ping(75), "CalculatedStatuses": "1,2", "Power": 2},
            4: {"DateTime": self.ping(1), "Statuses": "2,29"},
        }
        monitor = {"machines": {"2": {"phase": "sent", "confirmed_phase": "sent"}}}
        result = build_overview(self.machines, states, monitor, self.now)
        by_id = {row["id"]: row for row in result["machines"]}
        self.assertEqual(result["counts"], {
            "total": 4, "online": 1, "attention": 2, "unknown": 1,
            "offline": 1, "states": 3, "missing_state": 1, "invalid_ping": 0,
        })
        self.assertEqual(by_id[2]["issues"], ["offline", "confirmed_offline"])
        self.assertEqual(by_id[2]["notification"], "Отправлено")
        self.assertEqual(by_id[3]["status"], "unknown")
        self.assertEqual(by_id[3]["unknown_reason"], "KiT не вернул состояние")
        self.assertEqual(by_id[4]["issues"], ["payment", "bus"])
        self.assertEqual([row["status"] for row in result["machines"]],
                         ["attention", "attention", "online", "unknown"])
        self.assertEqual(len(result["partners"]), 1)
        self.assertEqual(result["counts"]["total"] - result["counts"]["states"], 1)
        self.assertFalse(by_id[2]["needs_check"])
        self.assertTrue(by_id[4]["needs_check"])

    def test_cache_does_not_present_old_snapshot_as_current_after_error(self) -> None:
        calls = 0

        def fetch():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("private adapter details")
            return self.machines, {1: {"DateTime": self.ping(1)}}

        cache = SnapshotCache(fetch=fetch, read_state=lambda: {"machines": {}}, now=lambda: self.now)
        current, status = cache.get()
        self.assertEqual(status, 200)
        old, status = cache.get(force=True)
        self.assertEqual(status, 503)
        self.assertEqual(old["last_success"], current)
        self.assertNotIn("private adapter details", old["error"])

    def test_monitor_fallback_is_labeled_and_uses_recorded_status(self) -> None:
        monitor = {
            "checked_at": self.now.isoformat(),
            "machines": {"9": {
                "last_ping": (self.now - timedelta(minutes=45)).isoformat(),
                "offline": True, "phase": "sent",
            }},
        }
        result = build_monitor_fallback(monitor)
        self.assertEqual(result["source"], "monitor")
        self.assertEqual(result["counts"]["offline"], 1)
        self.assertEqual(result["machines"][0]["notification"], "Отправлено")

    def test_cached_fetch_error_keeps_monitor_fallback(self) -> None:
        monitor = {"checked_at": self.now.isoformat(), "machines": {"9": {
            "last_ping": (self.now - timedelta(minutes=15)).isoformat(),
            "offline": True, "phase": "sent",
        }}}
        def unavailable():
            raise RuntimeError("KiT unavailable")

        cache = SnapshotCache(fetch=unavailable, read_state=lambda: monitor,
                              now=lambda: self.now)
        first, status = cache.get()
        self.assertEqual(status, 503)
        second, status = cache.get()
        self.assertEqual(status, 503)
        self.assertEqual(first["last_success"], second["last_success"])
        self.assertEqual(second["last_success"]["source"], "monitor")

    def test_history_reads_only_recorded_valid_events_newest_first(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "events.jsonl"
            self.assertEqual(read_history(path), [])
            rows = [
                {"recorded_at": self.now.isoformat(), "machine_id": 9,
                 "issue": "offline", "action": "detected"},
                {"recorded_at": self.now.isoformat(), "machine_id": 9,
                 "issue": "offline", "action": "sent"},
            ]
            path.write_text("\n".join([json.dumps(rows[0]), "not json",
                                       json.dumps({"machine_id": 9, "issue": "unknown"}),
                                       json.dumps(rows[1])]), encoding="utf-8")
            self.assertEqual([event["action"] for event in read_history(path)],
                             ["sent", "detected"])
            self.assertEqual(read_history(path, limit=1), [rows[1]])

    def test_history_groups_incident_without_inventing_missing_start(self) -> None:
        later = (self.now + timedelta(minutes=15)).isoformat()
        events = [
            {"recorded_at": later, "machine_id": 9, "issue": "offline", "action": "resolved"},
            {"recorded_at": self.now.isoformat(), "machine_id": 9,
             "issue": "offline", "action": "sent"},
        ]
        incident = build_incidents(events)[0]
        self.assertIsNone(incident["started_at"])
        self.assertEqual(incident["notified_at"], self.now.isoformat())
        self.assertEqual(incident["resolved_at"], later)

        detected = {"recorded_at": (self.now - timedelta(minutes=5)).isoformat(),
                    "machine_id": 9, "issue": "offline", "action": "detected"}
        incident = build_incidents(events + [detected])[0]
        self.assertEqual(incident["started_at"], detected["recorded_at"])

    def test_issue_start_uses_recorded_pending_marker_only(self) -> None:
        monitor = {"machines": {"2": {"phase": "sent", "offline": True,
                                    "pending_at": (self.now - timedelta(minutes=90)).isoformat()}}}
        result = build_overview({2: self.machines[2]},
                                {2: {"DateTime": self.ping(75)}}, monitor, self.now)
        self.assertEqual(result["machines"][0]["issue_started_at"],
                         monitor["machines"]["2"]["pending_at"])

    def test_mixed_notification_phases_still_require_check(self) -> None:
        monitor = {"machines": {"2": {"phase": "sent", "confirmed_phase": "baselined"}}}
        result = build_overview({2: self.machines[2]},
                                {2: {"DateTime": self.ping(75), "CalculatedStatuses": "1"}},
                                monitor, self.now)
        machine = result["machines"][0]
        self.assertEqual(machine["notification"], "Часть уведомлений отправлена")
        self.assertTrue(machine["needs_check"])

    def test_invalid_ping_is_distinct_from_missing_state(self) -> None:
        result = build_overview({1: self.machines[1], 2: self.machines[2]},
                                {1: {"DateTime": "invalid"}}, {"machines": {}}, self.now)
        self.assertEqual(result["counts"]["unknown"], 2)
        self.assertEqual(result["counts"]["missing_state"], 1)
        self.assertEqual(result["counts"]["invalid_ping"], 1)


if __name__ == "__main__":
    unittest.main()
