"""Guarded delivery of new pilot events through verified Carrot Quest dialogs.

Activation is explicit and starts after the current shadow-journal head. A
claimed alert is never retried automatically after an uncertain POST result.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from carrotquest_mcp.reply_gateway import DeliveryUnknownError, ReplyError, ReplyGateway
from kit_partner_alerts.monitor import MOSCOW

from .monitor import DB_PATH, connect
from .partners import BY_COMPANY
from .recipient_routes import resolve_partner


MAX_PER_PARTNER_DAY = 3
REPEAT_COOLDOWN = timedelta(hours=24)


def prepare_schema(db: sqlite3.Connection) -> None:
    with db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS delivery_control (
                id INTEGER PRIMARY KEY CHECK(id=1),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                cursor INTEGER NOT NULL,
                activated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS delivery_log (
                alert_id INTEGER PRIMARY KEY,
                partner_key TEXT NOT NULL,
                machine_id INTEGER NOT NULL,
                issue TEXT NOT NULL,
                status TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                processed_at TEXT NOT NULL,
                channel TEXT,
                message_id TEXT,
                reason TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_delivery_partner_day
                ON delivery_log(partner_key, processed_at, status);
            CREATE INDEX IF NOT EXISTS idx_delivery_machine_issue
                ON delivery_log(machine_id, issue, processed_at, status);
        """)
        db.execute("""INSERT OR IGNORE INTO delivery_control(id,enabled,cursor)
            VALUES(1,0,0)""")


def activate(path: Path = DB_PATH, now: datetime | None = None) -> int:
    """Enable future events only; historic shadow alerts are never delivered."""
    with closing(connect(path)) as db:
        prepare_schema(db)
        head = db.execute("SELECT COALESCE(MAX(id),0) FROM would_alerts").fetchone()[0]
        with db:
            db.execute("""UPDATE delivery_control SET enabled=1,cursor=?,activated_at=?
                WHERE id=1 AND enabled=0""", (head, (now or datetime.now(MOSCOW)).isoformat()))
        return int(db.execute("SELECT cursor FROM delivery_control WHERE id=1").fetchone()[0])


def deactivate(path: Path = DB_PATH) -> None:
    with closing(connect(path)) as db:
        prepare_schema(db)
        with db:
            db.execute("UPDATE delivery_control SET enabled=0 WHERE id=1")


def _family(issue: str) -> tuple[str, ...]:
    return ("offline", "confirmed_offline") if issue in ("offline", "confirmed_offline") else (issue,)


def _reason(db: sqlite3.Connection, alert: sqlite3.Row, now: datetime) -> str | None:
    machine = db.execute("SELECT company_id,issues_json,checked_at FROM machines WHERE machine_id=?",
                         (alert["machine_id"],)).fetchone()
    if (machine is None or machine["company_id"] != alert["company_id"]
            or BY_COMPANY.get(alert["company_id"], None) is None
            or BY_COMPANY[alert["company_id"]].slug != alert["partner_key"]):
        return "machine_owner_changed"
    if alert["issue"] not in json.loads(machine["issues_json"]):
        return "issue_resolved"
    if now - datetime.fromisoformat(machine["checked_at"]) > timedelta(minutes=20):
        return "snapshot_stale"
    if now - datetime.fromisoformat(alert["recorded_at"]) > timedelta(minutes=20):
        return "alert_stale"
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    used = db.execute("""SELECT COUNT(*) FROM delivery_log WHERE partner_key=?
        AND processed_at>=? AND status IN ('pending','sent','unknown')""",
        (alert["partner_key"], start_of_day.isoformat())).fetchone()[0]
    if used >= MAX_PER_PARTNER_DAY:
        return "partner_daily_limit"
    family = _family(alert["issue"])
    placeholders = ",".join("?" for _ in family)
    recent = db.execute(f"""SELECT 1 FROM delivery_log WHERE machine_id=?
        AND issue IN ({placeholders}) AND processed_at>=?
        AND status IN ('pending','sent','unknown') LIMIT 1""",
        (alert["machine_id"], *family, (now - REPEAT_COOLDOWN).isoformat())).fetchone()
    return "machine_issue_cooldown" if recent else None


def process_one(db: sqlite3.Connection, gateway: ReplyGateway, now: datetime) -> dict | None:
    """Consume one new alert, claim before POST, and never retry an unknown result."""
    prepare_schema(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        control = db.execute("SELECT enabled,cursor,activated_at FROM delivery_control WHERE id=1").fetchone()
        if control["enabled"] != 1:
            db.rollback()
            return None
        alert = db.execute("""SELECT a.* FROM would_alerts a
            JOIN delivery_log d ON d.alert_id=a.id WHERE d.status='deferred'
            ORDER BY a.id LIMIT 1""").fetchone()
        deferred = alert is not None
        if alert is None:
            alert = db.execute("SELECT * FROM would_alerts WHERE id>? ORDER BY id LIMIT 1",
                               (control["cursor"],)).fetchone()
        if alert is None:
            db.rollback()
            return None
        reason = "historical_event" if alert["recorded_at"] <= control["activated_at"] else _reason(db, alert, now)
        status = "skipped" if reason else "pending"
        if deferred:
            db.execute("""UPDATE delivery_log SET status=?,processed_at=?,reason=?
                WHERE alert_id=?""", (status, now.isoformat(), reason, alert["id"]))
        else:
            db.execute("UPDATE delivery_control SET cursor=? WHERE id=1", (alert["id"],))
            db.execute("""INSERT INTO delivery_log(alert_id,partner_key,machine_id,issue,status,
                recorded_at,processed_at,reason) VALUES(?,?,?,?,?,?,?,?)""",
                (alert["id"], alert["partner_key"], alert["machine_id"], alert["issue"],
                 status, alert["recorded_at"], now.isoformat(), reason))
        db.commit()
    except Exception:
        db.rollback()
        raise
    if reason:
        return {"alert_id": alert["id"], "status": status, "reason": reason}
    try:
        route = resolve_partner(gateway, alert["partner_key"])
    except (ReplyError, ValueError, KeyError) as exc:
        permanent = isinstance(exc, (ValueError, KeyError)) or str(exc).startswith((
            "Expected one open selected conversation", "Recipient, open conversation, or channel did not match"))
        failed_status = "blocked" if permanent else "deferred"
        with db:
            db.execute("UPDATE delivery_log SET status=?,reason=? WHERE alert_id=?",
                       (failed_status, str(exc)[:200], alert["id"]))
        return {"alert_id": alert["id"], "status": failed_status, "reason": "route_unavailable"}
    try:
        message_id = gateway.send_reply(route.user_id, route.conversation_id, route.name,
                                        route.channel_name, alert["message_text"],
                                        expected_channel_type=route.channel_type)
    except (DeliveryUnknownError, ReplyError, ValueError) as exc:
        with db:
            db.execute("UPDATE delivery_log SET status='unknown',reason=?,channel=? WHERE alert_id=?",
                       (str(exc)[:200], route.channel_type, alert["id"]))
        return {"alert_id": alert["id"], "status": "unknown"}
    with db:
        db.execute("""UPDATE delivery_log SET status='sent',channel=?,message_id=?
            WHERE alert_id=?""", (route.channel_type, message_id, alert["id"]))
    return {"alert_id": alert["id"], "status": "sent", "message_id": message_id}


def run(path: Path = DB_PATH, now: datetime | None = None, *, limit: int = 50) -> list[dict]:
    if not 1 <= limit <= 50:
        raise ValueError("limit must be 1–50")
    results = []
    with closing(connect(path)) as db:
        prepare_schema(db)
        if not db.execute("SELECT enabled FROM delivery_control WHERE id=1").fetchone()[0]:
            return results
        gateway = ReplyGateway()
        for _ in range(limit):
            item = process_one(db, gateway, now or datetime.now(MOSCOW))
            if item is None:
                break
            results.append(item)
            if item["status"] == "deferred":
                break
    return results
