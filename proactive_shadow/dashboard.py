"""Read-only JSON summary of the local would-send journal."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from kit_partner_alerts.monitor import MOSCOW

from .monitor import DB_PATH, ISSUE_LABELS, connect
from .partners import PARTNERS
from .delivery import prepare_schema


def build_pilot_view(path: Path = DB_PATH, now: datetime | None = None) -> dict:
    now = now or datetime.now(MOSCOW)
    window_start = (now - timedelta(hours=24)).isoformat()
    with closing(connect(path)) as db:
        prepare_schema(db)
        control = db.execute("SELECT enabled,activated_at FROM delivery_control WHERE id=1").fetchone()
        delivery_rows = db.execute("""SELECT partner_key,issue,status,COUNT(*) AS count
            FROM delivery_log WHERE processed_at >= ?
            GROUP BY partner_key,issue,status""", (window_start,)).fetchall()
        latest = db.execute("SELECT * FROM polls ORDER BY id DESC LIMIT 1").fetchone()
        machines = db.execute("SELECT partner_key,status,issues_json FROM machines").fetchall()
        alerts = db.execute("""SELECT id,recorded_at,partner_key,machine_id,issue,channel
            FROM would_alerts ORDER BY id DESC LIMIT 200""").fetchall()
        daily = db.execute("""SELECT partner_key,issue,COUNT(*) AS count FROM would_alerts
            WHERE recorded_at >= ? GROUP BY partner_key,issue""", (window_start,)).fetchall()
        all_counts = db.execute("""SELECT partner_key,COUNT(*) AS count FROM would_alerts
            GROUP BY partner_key""").fetchall()
    machine_stats: dict[str, Counter] = defaultdict(Counter)
    current_issues: dict[str, Counter] = defaultdict(Counter)
    for machine in machines:
        slug = machine["partner_key"]
        machine_stats[slug][machine["status"]] += 1
        for issue in json.loads(machine["issues_json"]):
            current_issues[slug][issue] += 1
    daily_stats: dict[str, Counter] = defaultdict(Counter)
    for row in daily:
        daily_stats[row["partner_key"]][row["issue"]] = row["count"]
    totals = {row["partner_key"]: row["count"] for row in all_counts}
    delivery_stats: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for row in delivery_rows:
        delivery_stats[row["partner_key"]][row["status"]][row["issue"]] = row["count"]
    partners = []
    for partner in PARTNERS:
        stats = machine_stats[partner.slug]
        partners.append({
            "slug": partner.slug, "name": partner.name, "company_ids": partner.company_ids,
            "channel": partner.channel, "machines": sum(stats.values()),
            "attention": stats["attention"], "unknown": stats["unknown"],
            "current_issues": dict(current_issues[partner.slug]),
            "would_alerts_24h": sum(daily_stats[partner.slug].values()),
            "by_issue_24h": dict(daily_stats[partner.slug]),
            "would_alerts_all": totals.get(partner.slug, 0),
            "sent_24h": sum(delivery_stats[partner.slug]["sent"].values()),
            "sent_by_issue_24h": dict(delivery_stats[partner.slug]["sent"]),
            "delivery_blocked_24h": sum(delivery_stats[partner.slug]["blocked"].values()),
            "delivery_deferred_24h": sum(delivery_stats[partner.slug]["deferred"].values()),
            "delivery_unknown_24h": sum(delivery_stats[partner.slug]["unknown"].values()),
        })
    return {
        "mode": "live" if control["enabled"] else "observation_only",
        "partner_delivery_enabled": bool(control["enabled"]),
        "activated_at": control["activated_at"],
        "generated_at": now.isoformat(), "latest_poll": dict(latest) if latest else None,
        "issues": ISSUE_LABELS, "partners": partners,
        "totals": {
            "partners": len(partners), "machines": sum(p["machines"] for p in partners),
            "attention": sum(p["attention"] for p in partners),
            "unknown": sum(p["unknown"] for p in partners),
            "would_alerts_24h": sum(p["would_alerts_24h"] for p in partners),
            "would_alerts_all": sum(p["would_alerts_all"] for p in partners),
            "sent_24h": sum(p["sent_24h"] for p in partners),
            "delivery_blocked_24h": sum(p["delivery_blocked_24h"] for p in partners),
            "delivery_deferred_24h": sum(p["delivery_deferred_24h"] for p in partners),
            "delivery_unknown_24h": sum(p["delivery_unknown_24h"] for p in partners),
        },
        "recent_alerts": [dict(row) for row in alerts],
    }
