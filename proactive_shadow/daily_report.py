"""Send the owner one daily 19:00 Moscow summary; never contact partners."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, time, timedelta
from pathlib import Path

from kit_partner_alerts.monitor import MOSCOW
from weekly_top10.delivery import TelegramDelivery

from .monitor import DB_PATH, ISSUE_LABELS, connect
from .partners import PARTNERS
from .delivery import prepare_schema


def report_window(now: datetime) -> tuple[datetime, datetime]:
    local = now.astimezone(MOSCOW)
    end = datetime.combine(local.date(), time(19, 0), tzinfo=MOSCOW)
    if local < end:
        raise ValueError("The daily report is due at or after 19:00 Moscow time")
    return end - timedelta(days=1), end


def build_report(path: Path = DB_PATH, now: datetime | None = None) -> tuple[str, str]:
    start, end = report_window(now or datetime.now(MOSCOW))
    with closing(connect(path)) as db:
        prepare_schema(db)
        enabled = bool(db.execute("SELECT enabled FROM delivery_control WHERE id=1").fetchone()[0])
        delivered = db.execute("""SELECT status,COUNT(*) AS count FROM delivery_log
            WHERE processed_at >= ? AND processed_at < ? GROUP BY status""",
            (start.isoformat(), end.isoformat())).fetchall()
        rows = db.execute("""SELECT partner_key,issue,COUNT(*) AS count FROM would_alerts
            WHERE recorded_at >= ? AND recorded_at < ? GROUP BY partner_key,issue""",
            (start.isoformat(), end.isoformat())).fetchall()
        polls = db.execute("""SELECT COUNT(*) AS count,MAX(checked_at) AS latest
            FROM polls WHERE checked_at >= ? AND checked_at < ?""",
            (start.isoformat(), end.isoformat())).fetchone()
        first_poll = db.execute("SELECT MIN(checked_at) AS first FROM polls").fetchone()["first"]
    by_partner: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        by_partner[row["partner_key"]][row["issue"]] = row["count"]
    total = sum(sum(items.values()) for items in by_partner.values())
    delivery_counts = {row["status"]: row["count"] for row in delivered}
    lines = [
        f"Проактивная помощь · {'отправка включена' if enabled else 'тест без отправки партнёрам'} · {end:%d.%m.%Y}",
        f"Окно: {start:%d.%m %H:%M} — {end:%d.%m %H:%M} МСК",
        f"Предполагаемых уведомлений: {total}",
        f"Успешных проверок KiT: {polls['count']}; последняя: "
        + (datetime.fromisoformat(polls["latest"]).strftime("%d.%m %H:%M") + " МСК"
           if polls["latest"] else "нет"),
        "",
    ]
    if enabled:
        lines.insert(2, "Фактически отправлено партнёрам: " + str(delivery_counts.get("sent", 0))
                     + "; отложено: " + str(delivery_counts.get("deferred", 0))
                     + "; заблокировано: " + str(delivery_counts.get("blocked", 0))
                     + "; результат отправки неизвестен: " + str(delivery_counts.get("unknown", 0)))
    if first_poll and first_poll > start.isoformat():
        lines.append("Наблюдение началось "
                     + datetime.fromisoformat(first_poll).strftime("%d.%m %H:%M")
                     + " МСК; более ранних данных нет.")
        lines.append("")
    if not polls["count"]:
        lines.append("Внимание: за период нет проверок KiT; нули ниже не означают отсутствие проблем.")
        lines.append("")
    for partner in PARTNERS:
        counts = by_partner[partner.slug]
        details = ", ".join(f"{ISSUE_LABELS[issue]}: {count}" for issue, count in counts.items())
        lines.append(f"{partner.name} — {sum(counts.values())}" + (f" ({details})" if details else ""))
    report = "\n".join(lines)
    if len(report) > 4000:
        raise ValueError("Daily report is too long for one Telegram message")
    return end.date().isoformat(), report


def send_report(path: Path = DB_PATH, now: datetime | None = None) -> dict:
    report_date, body = build_report(path, now)
    with closing(connect(path)) as db:
        existing = db.execute("SELECT status,message_id FROM daily_reports WHERE report_date=?",
                              (report_date,)).fetchone()
        if existing:
            if existing["status"] == "sent":
                return {"status": "already_sent", "message_id": existing["message_id"]}
            raise RuntimeError("Daily report delivery uncertain; inspect owner chat before retrying")
        with db:
            db.execute("INSERT INTO daily_reports(report_date,status,started_at) VALUES(?,?,?)",
                       (report_date, "sending", datetime.now(MOSCOW).isoformat()))
        delivery = TelegramDelivery(Path(__file__).resolve().parents[1])
        owner = delivery.owner_chat_id
        response = delivery._api.call("sendMessage", {
            "chat_id": owner, "text": body, "disable_web_page_preview": True,
        })
        message_id = response.get("message_id")
        if not isinstance(message_id, int) or response.get("chat", {}).get("id") != owner:
            raise RuntimeError("Unexpected Telegram response; inspect owner chat before retrying")
        with db:
            db.execute("""UPDATE daily_reports SET status='sent',message_id=?,completed_at=?
                WHERE report_date=?""", (message_id, datetime.now(MOSCOW).isoformat(), report_date))
        return {"status": "sent", "message_id": message_id}


def main() -> None:
    parser = argparse.ArgumentParser(description="19:00 owner-only pilot summary")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    if args.preview:
        output = build_report(args.db)[1]
    else:
        output = json.dumps(send_report(args.db), ensure_ascii=False)
    if sys.stdout is not None:
        print(output)


if __name__ == "__main__":
    main()
