"""Poll KiT and record alerts that would have been sent, without delivery."""
from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from kit_connectivity_monitor.monitor import extract_list, load_kit, parse_kit_datetime, request_with_retry
from kit_partner_alerts.monitor import (
    MOSCOW, bus_alert, confirmed_offline_alert, offline_alert, payment_alert, power_alert,
)
from .partners import BY_COMPANY, PARTNERS

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "proactive_dashboard" / "data" / "shadow_pilot.sqlite3"
ISSUES = ("offline", "confirmed_offline", "power", "payment", "bus")
ISSUE_LABELS = {
    "offline": "Нет связи более 10 минут",
    "confirmed_offline": "Подтверждённое отсутствие связи",
    "power": "Отключено питание",
    "payment": "Ошибка оплаты",
    "bus": "Нет обмена по шине",
}


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS machines (
            machine_id INTEGER PRIMARY KEY,
            partner_key TEXT NOT NULL,
            company_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            last_ping TEXT,
            status TEXT NOT NULL,
            issues_json TEXT NOT NULL,
            checked_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS issue_state (
            machine_id INTEGER NOT NULL,
            issue TEXT NOT NULL,
            active INTEGER NOT NULL,
            PRIMARY KEY(machine_id, issue)
        );
        CREATE TABLE IF NOT EXISTS would_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recorded_at TEXT NOT NULL,
            partner_key TEXT NOT NULL,
            company_id INTEGER NOT NULL,
            machine_id INTEGER NOT NULL,
            issue TEXT NOT NULL,
            channel TEXT NOT NULL,
            message_text TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_alerts_window ON would_alerts(recorded_at, partner_key);
        CREATE TABLE IF NOT EXISTS polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checked_at TEXT NOT NULL,
            machines INTEGER NOT NULL,
            states INTEGER NOT NULL,
            new_alerts INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS daily_reports (
            report_date TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            message_id INTEGER,
            completed_at TEXT
        );
    """)
    return db


def evaluate(state: dict[str, Any] | None, now: datetime) -> tuple[datetime | None, dict[str, bool | None]]:
    ping = parse_kit_datetime(state.get("DateTime")) if state else None
    if ping is None or ping > now + timedelta(minutes=2):
        return None, dict.fromkeys(ISSUES)
    age = max(0, (now - ping).total_seconds())
    calculated = {part.strip() for part in str(state.get("CalculatedStatuses") or "").split(",")}
    codes = calculated | {part.strip() for part in str(state.get("Statuses") or "").split(",")}
    return ping, {
        "offline": age > 600,
        "confirmed_offline": age > 3600 and "1" in calculated,
        "power": state.get("Power") == 2 if age <= 1800 else None,
        "payment": "2" in codes if age <= 600 else None,
        "bus": "29" in codes if age <= 600 else None,
    }


def message_for(issue: str, machine: dict[str, Any], ping: datetime, now: datetime) -> str:
    return {
        "offline": lambda: offline_alert(machine, ping, now),
        "confirmed_offline": lambda: confirmed_offline_alert(machine, ping),
        "power": lambda: power_alert(machine),
        "payment": lambda: payment_alert(machine),
        "bus": lambda: bus_alert(machine),
    }[issue]()


def apply_snapshot(
    db: sqlite3.Connection, machines: list[dict[str, Any]], states: list[dict[str, Any]],
    now: datetime,
) -> dict[str, int]:
    """Atomically record state transitions and proposed alerts."""
    selected = {row["VendingMachineId"]: row for row in machines
                if row.get("CompanyId") in BY_COMPANY
                and type(row.get("VendingMachineId")) is int}
    state_map = {row["VendingMachineId"]: row for row in states
                 if row.get("VendingMachineId") in selected
                 and row.get("CompanyId") == selected[row["VendingMachineId"]].get("CompanyId")}
    if not selected:
        raise RuntimeError("KiT returned no pilot machines; existing state left intact")
    inserted = 0
    with db:
        for machine_id, machine in selected.items():
            partner = BY_COMPANY[machine["CompanyId"]]
            ping, flags = evaluate(state_map.get(machine_id), now)
            active = [issue for issue, value in flags.items() if value is True]
            status = "unknown" if ping is None else "attention" if active else "online"
            machine_name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
            db.execute("""INSERT INTO machines(machine_id,partner_key,company_id,name,address,last_ping,status,issues_json,checked_at)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(machine_id) DO UPDATE SET
                partner_key=excluded.partner_key,company_id=excluded.company_id,
                name=excluded.name,address=excluded.address,last_ping=excluded.last_ping,
                status=excluded.status,issues_json=excluded.issues_json,checked_at=excluded.checked_at""",
                (machine_id, partner.slug, machine["CompanyId"], machine_name,
                 str(machine.get("Address") or "").strip(), ping.isoformat() if ping else None,
                 status, json.dumps(active, ensure_ascii=False), now.isoformat()))
            for issue, value in flags.items():
                if value is None:
                    continue
                old = db.execute("SELECT active FROM issue_state WHERE machine_id=? AND issue=?",
                                 (machine_id, issue)).fetchone()
                if old is None:
                    db.execute("INSERT INTO issue_state VALUES(?,?,?)", (machine_id, issue, int(value)))
                    continue
                if bool(old["active"]) == value:
                    continue
                db.execute("UPDATE issue_state SET active=? WHERE machine_id=? AND issue=?",
                           (int(value), machine_id, issue))
                if value:
                    assert ping is not None
                    db.execute("""INSERT INTO would_alerts
                        (recorded_at,partner_key,company_id,machine_id,issue,channel,message_text)
                        VALUES(?,?,?,?,?,?,?)""",
                        (now.isoformat(), partner.slug, machine["CompanyId"], machine_id,
                         issue, partner.channel, message_for(issue, machine, ping, now)))
                    inserted += 1
        db.execute("INSERT INTO polls(checked_at,machines,states,new_alerts) VALUES(?,?,?,?)",
                   (now.isoformat(), len(selected), len(state_map), inserted))
    return {"partners": len(PARTNERS), "machines": len(selected),
            "states": len(state_map), "would_alerts": inserted}


def fetch_snapshot() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    kit = load_kit()
    client = kit.KiTClient(kit.load_access_data(), timeout=90)
    machines = extract_list(request_with_retry(client, "GetVendingMachines"),
                            ("VendingMachines", "Data", "Result"))
    states = extract_list(request_with_retry(client, "GetVMStates"),
                          ("VMStates", "Data", "Result"))
    return machines, states


def run(path: Path = DB_PATH) -> dict[str, int]:
    machines, states = fetch_snapshot()
    with closing(connect(path)) as db:
        result = apply_snapshot(db, machines, states, datetime.now(MOSCOW))
    # Dispatch runs only after the KiT snapshot is committed. Its own control
    # flag defaults to off and activation skips the entire shadow backlog.
    from .delivery import run as deliver_new
    deliveries = deliver_new(path)
    result["delivered"] = sum(item["status"] == "sent" for item in deliveries)
    result["delivery_issues"] = sum(item["status"] in ("blocked", "unknown") for item in deliveries)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="KiT pilot: record would-send alerts only")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    print(json.dumps(run(args.db), ensure_ascii=False))


if __name__ == "__main__":
    main()
