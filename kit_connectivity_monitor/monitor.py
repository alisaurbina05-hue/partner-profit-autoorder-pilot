from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from weekly_top10.delivery import TelegramDelivery

from .config import COMPANY_ID, OFFLINE_AFTER_MINUTES, RECIPIENT_USERNAME


ROOT = Path(__file__).resolve().parents[1]
MOSCOW = timezone(timedelta(hours=3), name="Europe/Moscow")


@dataclass(frozen=True)
class OfflineMachine:
    machine_id: int
    name: str
    address: str
    last_response: datetime
    minutes_offline: int


def state_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "CodexBusinessIntegrations" / "KiTConnectivityMonitor" / "state.json"


def load_kit() -> Any:
    path = ROOT / "integrations" / "kit-vending" / "kit_vending.py"
    directory = str(path.parent)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    spec = importlib.util.spec_from_file_location("connectivity_kit_adapter", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Не удалось загрузить KiT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def extract_list(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    for value in payload.values():
        rows = extract_list(value, keys)
        if rows:
            return rows
    return []


def request_with_retry(client: Any, endpoint: str) -> Any:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            return client.request(endpoint)
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(attempt * 2)
    raise RuntimeError(f"KiT не ответил на {endpoint}: {type(last_error).__name__}")


def parse_kit_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip(), "%d.%m.%Y %H:%M:%S").replace(tzinfo=MOSCOW)
    except ValueError:
        return None


def find_offline_machines(
    machines: list[dict[str, Any]],
    states: list[dict[str, Any]],
    now: datetime,
    threshold_minutes: int = OFFLINE_AFTER_MINUTES,
) -> list[OfflineMachine]:
    metadata = {
        row["VendingMachineId"]: row
        for row in machines
        if row.get("CompanyId") == COMPANY_ID and isinstance(row.get("VendingMachineId"), int)
    }
    result = []
    for row in states:
        machine_id = row.get("VendingMachineId")
        if machine_id not in metadata or row.get("CompanyId") != COMPANY_ID:
            continue
        last_response = parse_kit_datetime(row.get("DateTime"))
        if last_response is None:
            continue
        age_seconds = max(0, int((now.astimezone(MOSCOW) - last_response).total_seconds()))
        if age_seconds <= threshold_minutes * 60:
            continue
        machine = metadata[machine_id]
        result.append(
            OfflineMachine(
                machine_id=machine_id,
                name=str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip(),
                address=str(machine.get("Address") or "Адрес не указан").strip(),
                last_response=last_response,
                minutes_offline=age_seconds // 60,
            )
        )
    return sorted(result, key=lambda item: (-item.minutes_offline, item.machine_id))


def load_monitor_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"alerted": {}}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"alerted": {}}
    return value if isinstance(value, dict) else {"alerted": {}}


def save_monitor_state(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def alert_text(item: OfflineMachine) -> str:
    return (
        "⚠️ Аппарат не принимает оплаты\n\n"
        f"Торговый автомат: {item.machine_id} — {item.name}\n"
        f"Адрес: {item.address}\n"
        f"Последний отклик: {item.last_response:%d.%m.%Y %H:%M:%S}\n"
        f"Нет связи: {item.minutes_offline} мин. (более {OFFLINE_AFTER_MINUTES} минут)"
    )


def run(*, dry_run: bool = False, now: datetime | None = None) -> dict[str, int]:
    if not dry_run:
        raise RuntimeError("Partner delivery is paused for the observation pilot")
    current_time = now or datetime.now(MOSCOW)
    kit = load_kit()
    client = kit.KiTClient(kit.load_access_data(), opener=urllib.request.urlopen, timeout=120.0)
    machines = extract_list(
        request_with_retry(client, "GetVendingMachines"), ("VendingMachines", "Data", "Result")
    )
    states = extract_list(
        request_with_retry(client, "GetVMStates"), ("VMStates", "Data", "Result")
    )
    offline = find_offline_machines(machines, states, current_time)
    if dry_run:
        return {
            "company_machines": sum(1 for row in machines if row.get("CompanyId") == COMPANY_ID),
            "offline": len(offline),
            "sent": 0,
        }

    path = state_path()
    stored = load_monitor_state(path)
    alerted = dict(stored.get("alerted") or {})
    current_offline_ids = {str(item.machine_id) for item in offline}
    alerted = {key: value for key, value in alerted.items() if key in current_offline_ids}
    delivery = TelegramDelivery(ROOT)
    sent = 0
    for item in offline:
        key = str(item.machine_id)
        ping_key = item.last_response.isoformat()
        if alerted.get(key) == ping_key:
            continue
        delivery.send_outage_text(RECIPIENT_USERNAME, alert_text(item))
        alerted[key] = ping_key
        sent += 1
    save_monitor_state(path, {"alerted": alerted, "checked_at": current_time.isoformat()})
    return {
        "company_machines": sum(1 for row in machines if row.get("CompanyId") == COMPANY_ID),
        "offline": len(offline),
        "sent": sent,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Мониторинг связи автоматов KiT Алексея")
    parser.add_argument("--dry-run", action="store_true", help="Проверить без отправки сообщений")
    args = parser.parse_args()
    result = run(dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
