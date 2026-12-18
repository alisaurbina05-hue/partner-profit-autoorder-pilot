"""Loopback-only dashboard backed by live KiT data and local monitor state."""

from __future__ import annotations

import argparse
import json
import threading
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from proactive_shadow.dashboard import build_pilot_view
from kit_connectivity_monitor.monitor import parse_kit_datetime
from kit_partner_alerts.monitor import (
    COMPANY_ID, MOSCOW, fetch_company_snapshot, load_state, state_path,
)

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
COMPANY = "Управляющая франшиза"
CONNECTED_PARTNERS = ({"id": COMPANY_ID, "name": COMPANY, "source": "KiT",
                       "monitoring_enabled": True, "access": "local_viewer"},)
CACHE_SECONDS = 300
ERROR_RETRY_SECONDS = 60
HISTORY_ISSUES = {"offline", "confirmed_offline", "power", "payment", "bus"}
HISTORY_ACTIONS = {"detected", "sent", "resolved"}


def _codes(value: object) -> set[str]:
    return {part.strip() for part in str(value or "").split(",") if part.strip()}


def _notification(machine_state: dict, issues: list[str]) -> str:
    if not issues:
        return "—"
    phases = [machine_state.get(key) for code, key in (
        ("offline", "phase"),
        ("confirmed_offline", "confirmed_phase"),
        ("power", "power_phase"),
        ("payment", "payment_phase"),
        ("bus", "bus_phase"),
    ) if code in issues]
    if "pending" in phases:
        return "Требует проверки"
    if phases and all(phase == "sent" for phase in phases):
        return "Отправлено"
    if "sent" in phases:
        return "Часть уведомлений отправлена"
    return "Монитор ещё не обработал"


def _issue_started(machine_state: dict, issues: list[str]) -> str | None:
    """Use only an actual pending marker; baselined incidents have no known start."""
    markers = {
        "offline": "pending_at", "confirmed_offline": "confirmed_pending_at",
        "power": "power_pending_at", "payment": "payment_fault_pending_at",
        "bus": "bus_fault_pending_at",
    }
    dates = []
    for issue in issues:
        value = machine_state.get(markers[issue])
        if isinstance(value, str):
            try:
                dates.append(datetime.fromisoformat(value).astimezone(MOSCOW))
            except ValueError:
                pass
    return min(dates).isoformat() if dates else None


def _machine_row(machine_id: int, name: str, status: str, issues: list[str],
                 ping: datetime | None, age_seconds: float | None,
                 machine_state: dict, unknown_reason: str | None) -> dict:
    notification = _notification(machine_state, issues)
    return {
        "id": machine_id, "name": name, "status": status, "issues": issues,
        "last_ping": ping.astimezone(MOSCOW).isoformat() if ping else None,
        "minutes_since_ping": int(age_seconds // 60) if age_seconds is not None else None,
        "notification": notification,
        "needs_check": bool(issues) and notification != "Отправлено",
        "issue_started_at": _issue_started(machine_state, issues),
        "unknown_reason": unknown_reason,
    }


def build_overview(
    machines: dict[int, dict], states: dict[int, dict], monitor: dict,
    now: datetime,
) -> dict:
    known = monitor.get("machines", {})
    rows = []
    for machine_id, machine in sorted(machines.items()):
        state = states.get(machine_id)
        ping = parse_kit_datetime(state.get("DateTime")) if state else None
        valid_ping = ping is not None and ping <= now + timedelta(minutes=2)
        age_seconds = max(0, (now - ping).total_seconds()) if valid_ping else None
        issues: list[str] = []
        if valid_ping and state:
            calculated = _codes(state.get("CalculatedStatuses"))
            codes = calculated | _codes(state.get("Statuses"))
            if age_seconds > 600:
                issues.append("offline")
            if age_seconds > 3600 and "1" in calculated:
                issues.append("confirmed_offline")
            if age_seconds <= 1800 and state.get("Power") == 2:
                issues.append("power")
            if age_seconds <= 600 and "2" in codes:
                issues.append("payment")
            if age_seconds <= 600 and "29" in codes:
                issues.append("bus")

        if not valid_ping:
            status = "unknown"
            unknown_reason = ("KiT не вернул состояние" if state is None
                              else "KiT не указал корректное время отклика")
        elif issues:
            status = "attention"
            unknown_reason = None
        else:
            status = "online"
            unknown_reason = None
        rows.append(_machine_row(
            machine_id, str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip(),
            status, issues, ping if valid_ping else None, age_seconds,
            known.get(str(machine_id), {}), unknown_reason,
        ))

    counts = {
        "total": len(rows),
        "online": sum(row["status"] == "online" for row in rows),
        "attention": sum(row["status"] == "attention" for row in rows),
        "unknown": sum(row["status"] == "unknown" for row in rows),
        "offline": sum("offline" in row["issues"] for row in rows),
        "states": len(states),
        "missing_state": sum(row["unknown_reason"] == "KiT не вернул состояние" for row in rows),
        "invalid_ping": sum(row["unknown_reason"] == "KiT не указал корректное время отклика" for row in rows),
    }
    order = {"attention": 0, "online": 1, "unknown": 2}
    rows.sort(key=lambda row: (order[row["status"]], row["name"].casefold()))
    return {
        "company": {"id": COMPANY_ID, "name": COMPANY, "connected": True},
        "partners": list(CONNECTED_PARTNERS),
        "source": "kit",
        "updated_at": now.isoformat(),
        "monitor_checked_at": monitor.get("checked_at"),
        "counts": counts,
        "machines": rows,
    }


def build_monitor_fallback(monitor: dict) -> dict | None:
    checked_text = monitor.get("checked_at")
    known = monitor.get("machines", {})
    if not checked_text or not isinstance(known, dict) or not known:
        return None
    try:
        checked_at = datetime.fromisoformat(checked_text).astimezone(MOSCOW)
    except (TypeError, ValueError):
        return None
    rows = []
    for key, machine_state in known.items():
        try:
            machine_id = int(key)
            ping = datetime.fromisoformat(machine_state["last_ping"]).astimezone(MOSCOW)
        except (TypeError, ValueError, KeyError):
            continue
        issues = [code for code, flag in (
            ("offline", "offline"),
            ("confirmed_offline", "confirmed_offline"),
            ("power", "power_off"),
            ("payment", "payment_fault"),
            ("bus", "bus_fault"),
        ) if machine_state.get(flag) is True]
        rows.append(_machine_row(
            machine_id, f"Автомат № {machine_id}",
            "attention" if issues else "online", issues, ping,
            max(0, (checked_at - ping).total_seconds()), machine_state, None,
        ))
    if not rows:
        return None
    rows.sort(key=lambda row: (row["status"] != "attention", row["id"]))
    return {
        "company": {"id": COMPANY_ID, "name": COMPANY, "connected": True},
        "partners": list(CONNECTED_PARTNERS),
        "source": "monitor",
        "updated_at": checked_at.isoformat(),
        "monitor_checked_at": checked_at.isoformat(),
        "coverage_note": "Локальный монитор хранит только аппараты с полученным состоянием; полный состав компании недоступен без KiT.",
        "counts": {
            "total": len(rows),
            "online": sum(row["status"] == "online" for row in rows),
            "attention": sum(row["status"] == "attention" for row in rows),
            "unknown": 0,
            "offline": sum("offline" in row["issues"] for row in rows),
            "states": len(rows),
            "missing_state": 0,
            "invalid_ping": 0,
        },
        "machines": rows,
    }


class SnapshotCache:
    def __init__(self, fetch=fetch_company_snapshot, read_state=None, now=None):
        self.fetch = fetch
        self.read_state = read_state or (lambda: load_state(state_path()))
        self.now = now or (lambda: datetime.now(MOSCOW))
        self.lock = threading.Lock()
        self.value: dict | None = None
        self.at: datetime | None = None
        self.error_at: datetime | None = None
        self.error: str | None = None
        self.fallback: dict | None = None

    def get(self, *, force: bool = False) -> tuple[dict, int]:
        with self.lock:
            now = self.now()
            if (not force and self.value and self.at
                    and (now - self.at).total_seconds() < CACHE_SECONDS):
                return self.value, 200
            if (not force and self.error_at and self.error
                    and (now - self.error_at).total_seconds() < ERROR_RETRY_SECONDS):
                return {"error": self.error, "last_success": self.fallback}, 503
            try:
                machines, states = self.fetch()
                value = build_overview(machines, states, self.read_state(), now)
            except Exception:
                # Never expose exception text: adapters may include request details.
                self.error = "Не удалось получить данные KiT. Повторите обновление."
                self.error_at = now
                fallback = self.value
                if fallback is None:
                    try:
                        fallback = build_monitor_fallback(self.read_state())
                    except Exception:
                        fallback = None
                self.fallback = fallback
                return {"error": self.error, "last_success": fallback}, 503
            self.value = value
            self.at = now
            self.error = None
            self.error_at = None
            self.fallback = None
            return value, 200


def read_history(path: Path, limit: int = 500) -> list[dict]:
    """Read only recorded monitor transitions; never infer past episodes."""
    if not path.exists():
        return []
    events: deque[dict] = deque(maxlen=limit)
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if (not isinstance(event, dict)
                    or type(event.get("machine_id")) is not int
                    or event.get("issue") not in HISTORY_ISSUES
                    or event.get("action") not in HISTORY_ACTIONS
                    or not isinstance(event.get("recorded_at"), str)):
                continue
            events.append({key: event[key] for key in
                           ("recorded_at", "machine_id", "issue", "action")})
    return list(reversed(events))


def build_incidents(events: list[dict]) -> list[dict]:
    """Join recorded transitions only; never infer a missing detection or resolution."""
    active: dict[tuple[int, str], dict] = {}
    incidents: list[dict] = []
    for event in reversed(events):
        key = (event["machine_id"], event["issue"])
        action = event["action"]
        incident = active.get(key)
        if action == "detected":
            incident = {"machine_id": key[0], "issue": key[1],
                        "started_at": event["recorded_at"], "notified_at": None,
                        "resolved_at": None, "first_recorded_at": event["recorded_at"]}
            incidents.append(incident)
            active[key] = incident
        elif action == "sent":
            if incident is None:
                incident = {"machine_id": key[0], "issue": key[1],
                            "started_at": None, "notified_at": None,
                            "resolved_at": None, "first_recorded_at": event["recorded_at"]}
                incidents.append(incident)
                active[key] = incident
            if incident["notified_at"] is None:
                incident["notified_at"] = event["recorded_at"]
        elif action == "resolved":
            if incident is None:
                incident = {"machine_id": key[0], "issue": key[1],
                            "started_at": None, "notified_at": None,
                            "resolved_at": None, "first_recorded_at": event["recorded_at"]}
                incidents.append(incident)
            incident["resolved_at"] = event["recorded_at"]
            active.pop(key, None)
    return list(reversed(incidents))


def make_handler(cache: SnapshotCache):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            host = self.headers.get("Host", "").split(":", 1)[0].lower()
            if host not in {"127.0.0.1", "localhost"}:
                self.send_error(400, "Invalid host")
                return
            target = urlparse(self.path)
            if target.path == "/api/overview":
                value, status = cache.get(force=target.query == "refresh=1")
                body = json.dumps(value, ensure_ascii=False).encode("utf-8")
                kind = "application/json; charset=utf-8"
            elif target.path == "/api/history":
                try:
                    events = read_history(state_path().with_name("events.jsonl"), limit=10000)
                    value = {"events": events, "incidents": build_incidents(events),
                             "limit": 10000}
                    status = 200
                except OSError:
                    value = {"error": "Не удалось прочитать локальный журнал событий."}
                    status = 503
                body = json.dumps(value, ensure_ascii=False).encode("utf-8")
                kind = "application/json; charset=utf-8"
            elif target.path == "/api/pilot":
                value = build_pilot_view()
                body = json.dumps(value, ensure_ascii=False).encode("utf-8")
                status = 200
                kind = "application/json; charset=utf-8"
            else:
                filename = {
                    "/": "index.html", "/index.html": "index.html",
                    "/app.js": "app.js", "/styles.css": "styles.css", "/extra.css": "extra.css",
                    "/pilot.html": "pilot.html", "/pilot.js": "pilot.js", "/pilot.css": "pilot.css",
                }.get(target.path)
                if not filename:
                    self.send_error(404)
                    return
                body = (STATIC / filename).read_bytes()
                status = 200
                kind = {"index.html": "text/html", "pilot.html": "text/html",
                        "app.js": "text/javascript", "pilot.js": "text/javascript",
                        "styles.css": "text/css", "extra.css": "text/css",
                        "pilot.css": "text/css"}[filename] + "; charset=utf-8"
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Local proactive monitoring dashboard")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(SnapshotCache()))
    print(f"http://127.0.0.1:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
