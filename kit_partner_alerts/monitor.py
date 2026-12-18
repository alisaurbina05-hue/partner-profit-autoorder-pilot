"""Read-only KiT polling and guarded Carrot Quest notifications for company 384502."""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from carrotquest_mcp.reply_gateway import ReplyGateway
from kit_connectivity_monitor.monitor import (
    extract_list, load_kit, parse_kit_datetime, request_with_retry,
)


MOSCOW = timezone(timedelta(hours=3), name="Europe/Moscow")
COMPANY_ID = 384502
USER_ID = "1906499699548882103"
CONVERSATION_ID = "2346254289661330892"
PARTNER_NAME = "Управленческая франшиза (Игорь)"
CHANNEL_NAME = "TAW - отдел сопровождения"
PING_THRESHOLD_SECONDS = 600
KNOWLEDGE_BASE_URL = "https://gdecoffee.carrotquest.help/article/14940"
PAYMENT_KNOWLEDGE_BASE_URL = "https://gdecoffee.carrotquest.help/article/14942"


def state_path() -> Path:
    appdata = os.environ.get("LOCALAPPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Local"
    return base / "CodexBusinessIntegrations" / "KiTIgorAlerts" / "state.json"


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "initialized": False, "machines": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or value.get("version") != 1
            or not isinstance(value.get("machines"), dict)):
        raise ValueError("Unsupported monitor state; do not send until reviewed")
    return value


def save_state(path: Path, value: dict[str, Any]) -> None:
    previous = None
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = None
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    events = history_events(previous, value, datetime.now(MOSCOW))
    if events:
        try:
            with path.with_name("events.jsonl").open("a", encoding="utf-8") as stream:
                for event in events:
                    stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            # The journal must not interrupt a partner notification or state save.
            logging.warning("Proactive event journal could not be updated")


def history_events(previous: object, current: dict[str, Any], at: datetime) -> list[dict[str, Any]]:
    """Record observed transitions without inventing a start for baselined issues."""
    if not isinstance(previous, dict) or previous.get("initialized") is not True:
        return []
    old_machines = previous.get("machines")
    new_machines = current.get("machines")
    if not isinstance(old_machines, dict) or not isinstance(new_machines, dict):
        return []
    issue_fields = (
        ("offline", "offline", "phase"),
        ("confirmed_offline", "confirmed_offline", "confirmed_phase"),
        ("power", "power_off", "power_phase"),
        ("payment", "payment_fault", "payment_phase"),
        ("bus", "bus_fault", "bus_phase"),
    )
    events: list[dict[str, Any]] = []
    for machine_id, new in new_machines.items():
        old = old_machines.get(machine_id)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        try:
            numeric_id = int(machine_id)
        except (TypeError, ValueError):
            continue
        for issue, active_key, phase_key in issue_fields:
            was_active = old.get(active_key) is True
            is_active = new.get(active_key) is True
            action = None
            if not was_active and is_active:
                action = "detected"
            elif was_active and not is_active:
                action = "resolved"
            elif is_active and old.get(phase_key) != "sent" and new.get(phase_key) == "sent":
                action = "sent"
            if action:
                events.append({"recorded_at": at.isoformat(), "machine_id": numeric_id,
                               "issue": issue, "action": action})
    return events


def fetch_company_snapshot() -> tuple[dict[int, dict], dict[int, dict]]:
    kit = load_kit()
    client = kit.KiTClient(kit.load_access_data(), timeout=90)
    machines_raw = extract_list(request_with_retry(client, "GetVendingMachines"),
                                ("VendingMachines", "Data", "Result"))
    states_raw = extract_list(request_with_retry(client, "GetVMStates"),
                              ("VMStates", "Data", "Result"))
    machines = {row["VendingMachineId"]: row for row in machines_raw
                if row.get("CompanyId") == COMPANY_ID
                and isinstance(row.get("VendingMachineId"), int)}
    states = {row["VendingMachineId"]: row for row in states_raw
              if row.get("CompanyId") == COMPANY_ID
              and row.get("VendingMachineId") in machines}
    if not machines:
        raise RuntimeError("KiT returned no machines for the Igor company; no state changed")
    return machines, states


def offline_alert(machine: dict, last_ping: datetime, now: datetime) -> str:
    machine_id = machine["VendingMachineId"]
    name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
    age_minutes = int((now - last_ping).total_seconds() // 60)
    return (
        "⚠️ Аппарат не принимает оплаты\n\n"
        f"Аппарат № {machine_id} «{name}» не на связи более 10 минут.\n"
        f"Последний отклик: {last_ping:%d.%m.%Y %H:%M} (прошло {age_minutes} мин.).\n\n"
        "Проверьте, включены ли аппарат и контроллер, есть ли питание на точке. "
        "Если питание есть — проверьте баланс SIM-карты и качество связи; "
        "при необходимости смените оператора.\n\n"
        "Для SIM нужен тариф не «для умных устройств», работа в 2G, "
        "скорость в 2G от 128 кб/с без ограничения максимума и от 100 МБ трафика в месяц.\n"
        "Если используете мульти-СИМ «Интеллектуальные платформы», "
        "для работы при ограничениях мобильного интернета укажите APN iplat.\n"
        "Инструкция по APN: https://disk.360.yandex.ru/i/sihen4NbfQlSGg\n"
        "Мультисетевая SIM: https://m2m-drive.ru/KIT/\n"
        f"Статья базы знаний: {KNOWLEDGE_BASE_URL}\n\n"
        "Напишите, пожалуйста, что удалось проверить."
    )


def power_alert(machine: dict) -> str:
    machine_id = machine["VendingMachineId"]
    name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
    return (
        f"⚠️ Питание отключено на аппарате № {machine_id} «{name}».\n\n"
        "KiT показывает отсутствие питания. Проверьте электричество на точке, "
        "подключение аппарата и выключатели. Если автомат защиты срабатывает "
        "повторно, повреждён кабель или есть запах гари — не включайте "
        "оборудование повторно, вызовите ответственного за электрику.\n\n"
        "Напишите, пожалуйста, что удалось проверить."
    )


def confirmed_offline_alert(machine: dict, last_ping: datetime) -> str:
    machine_id = machine["VendingMachineId"]
    name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
    return (
        f"🔴 KiT подтвердил отсутствие связи: аппарат № {machine_id} «{name}».\n\n"
        f"Последний отклик: {last_ping:%d.%m.%Y %H:%M}. "
        "Аппарат не принимает безналичную оплату и не получает удалённые команды. "
        "Пожалуйста, выезжайте на точку: проверьте питание аппарата и контроллера, "
        "SIM-карту, связь оператора и качество сигнала.\n\n"
        f"Инструкция: {KNOWLEDGE_BASE_URL}\n"
        "Напишите, пожалуйста, что обнаружили на точке."
    )


def payment_alert(machine: dict) -> str:
    machine_id = machine["VendingMachineId"]
    name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
    return (
        f"⚠️ KiT сообщает о неисправности платёжных систем на аппарате № {machine_id} «{name}».\n\n"
        "Проверьте питание аппарата и платёжного терминала, не включён ли режим "
        "бесплатных продаж, а также настройки оплаты. Причина по одному статусу неизвестна; "
        "не меняйте незнакомые настройки наугад. Если проблема остаётся, пришлите "
        "фото экрана и текущих настроек — поможем разобраться.\n\n"
        f"Инструкция: {PAYMENT_KNOWLEDGE_BASE_URL}"
    )


def bus_alert(machine: dict) -> str:
    machine_id = machine["VendingMachineId"]
    name = str(machine.get("VendingMachineName") or f"Автомат {machine_id}").strip()
    return (
        f"⚠️ KiT сообщает: нет обмена по шине на аппарате № {machine_id} «{name}».\n\n"
        "Проверьте связь между терминалом/контроллером и автоматом. Возможные причины: "
        "повреждённый или неправильно подключённый кабель, настройки обмена либо "
        "режим бесплатных продаж. Проверять разъёмы и кабель следует только при "
        "отключённом питании; не переподключайте их под напряжением. Если ошибка "
        "остаётся, пришлите фото подключений и экрана аппарата."
    )


def process_snapshot(
    machines: dict[int, dict], states: dict[int, dict], now: datetime,
    current: dict[str, Any], send: Callable[[str], str], save: Callable[[dict[str, Any]], None],
    *, dry_run: bool = False,
) -> dict[str, int]:
    """Advance each observed machine only. Missing state rows never clear an incident.

    A pending marker is saved before an external POST, so an uncertain outcome
    cannot generate an automatic duplicate at the next poll.
    """
    known = current["machines"]
    initialized = current.get("initialized") is True
    result = {"machines": len(machines), "states": len(states), "offline": 0,
              "confirmed_offline": 0, "power_off": 0, "payment_fault": 0,
              "bus_fault": 0, "sent": 0,
              "baselined": 0, "pending": 0}
    for machine_id, machine in machines.items():
        row = states.get(machine_id)
        if row is None:
            continue
        ping = parse_kit_datetime(row.get("DateTime"))
        if ping is None or ping > now + timedelta(minutes=2):
            continue
        key = str(machine_id)
        previous = known.get(key)
        age = (now - ping).total_seconds()
        offline = age > PING_THRESHOLD_SECONDS
        # Correlated with the named KiT red status on several owner-checked
        # machines. Require BOTH this exact code and >1h without a ping.
        calculated = {code.strip() for code in str(row.get("CalculatedStatuses") or "").split(",")}
        reported = {code.strip() for code in str(row.get("Statuses") or "").split(",")}
        codes = calculated | reported
        confirmed_offline = age > 3600 and "1" in calculated
        # Power=2 is explicitly "no power" in the official KiT API.
        # An old cached observation is not evidence of a *new* power outage.
        power_off = row.get("Power") == 2 and age <= 1800
        # Do not treat cached errors from a disconnected machine as new faults.
        fresh_statuses = age <= PING_THRESHOLD_SECONDS
        payment_fault = fresh_statuses and "2" in codes
        bus_fault = fresh_statuses and "29" in codes
        if offline:
            result["offline"] += 1
        if confirmed_offline:
            result["confirmed_offline"] += 1
        if power_off:
            result["power_off"] += 1
        if payment_fault:
            result["payment_fault"] += 1
        if bus_fault:
            result["bus_fault"] += 1
        if dry_run:
            continue
        if not initialized or previous is None:
            known[key] = {"offline": offline, "phase": "baselined" if offline else "none",
                          "confirmed_offline": confirmed_offline,
                          "confirmed_phase": "baselined" if confirmed_offline else "none",
                          "power_off": power_off,
                          "power_phase": "baselined" if power_off else "none",
                          "payment_fault": payment_fault,
                          "payment_phase": "baselined" if payment_fault else "none",
                          "bus_fault": bus_fault,
                          "bus_phase": "baselined" if bus_fault else "none",
                          "last_ping": ping.isoformat()}
            result["baselined"] += (int(offline) + int(confirmed_offline) + int(power_off)
                                    + int(payment_fault) + int(bus_fault))
            continue
        # Upgrade state written by the first pilot version without turning an
        # already-known outage into a new confirmed alert.
        if "confirmed_offline" not in previous:
            previous.update({"confirmed_offline": confirmed_offline,
                             "confirmed_phase": "baselined" if confirmed_offline else "none"})
            save(current)
        was_offline = previous.get("offline") is True
        if not offline:
            previous.update({"offline": False, "phase": "none", "last_ping": ping.isoformat(),
                             "confirmed_offline": False, "confirmed_phase": "none"})
        elif not was_offline:
            previous.update({"offline": True, "phase": "pending", "last_ping": ping.isoformat(),
                             "pending_at": now.isoformat()})
            save(current)
            try:
                reply_id = send(offline_alert(machine, ping, now))
            except Exception:
                result["pending"] += 1
                raise
            previous.update({"phase": "sent", "reply_id": reply_id})
            save(current)
            result["sent"] += 1
        if confirmed_offline and previous.get("confirmed_offline") is not True:
            previous.update({"confirmed_offline": True, "confirmed_phase": "pending",
                             "confirmed_pending_at": now.isoformat()})
            save(current)
            try:
                reply_id = send(confirmed_offline_alert(machine, ping))
            except Exception:
                result["pending"] += 1
                raise
            previous.update({"confirmed_phase": "sent", "confirmed_reply_id": reply_id})
            save(current)
            result["sent"] += 1
        was_power_off = previous.get("power_off") is True
        if not power_off and age <= 1800:
            previous.update({"power_off": False, "power_phase": "none"})
        elif power_off and not was_power_off:
            previous.update({"power_off": True, "power_phase": "pending",
                             "power_pending_at": now.isoformat()})
            save(current)
            try:
                reply_id = send(power_alert(machine))
            except Exception:
                result["pending"] += 1
                raise
            previous.update({"power_phase": "sent", "power_reply_id": reply_id})
            save(current)
            result["sent"] += 1
        if fresh_statuses:
            for key, active, alert in (
                ("payment_fault", payment_fault, payment_alert),
                ("bus_fault", bus_fault, bus_alert),
            ):
                phase = "payment_phase" if key == "payment_fault" else "bus_phase"
                if not active:
                    previous.update({key: False, phase: "none"})
                elif previous.get(key) is not True:
                    previous.update({key: True, phase: "pending",
                                     f"{key}_pending_at": now.isoformat()})
                    save(current)
                    try:
                        reply_id = send(alert(machine))
                    except Exception:
                        result["pending"] += 1
                        raise
                    previous.update({phase: "sent", f"{key}_reply_id": reply_id})
                    save(current)
                    result["sent"] += 1
    if not dry_run:
        current["initialized"] = True
        current["checked_at"] = now.isoformat()
        save(current)
    return result


def run(*, dry_run: bool = False) -> dict[str, int]:
    machines, states = fetch_company_snapshot()
    current = load_state(state_path())
    gateway = None

    def send(body: str) -> str:
        nonlocal gateway
        if gateway is None:
            gateway = ReplyGateway()
        return gateway.send_reply(USER_ID, CONVERSATION_ID, PARTNER_NAME, CHANNEL_NAME, body)

    return process_snapshot(machines, states, datetime.now(MOSCOW), current, send,
                            lambda value: save_state(state_path(), value), dry_run=dry_run)


def main() -> None:
    parser = argparse.ArgumentParser(description="KiT → Carrot Quest: пилот компании Игоря")
    parser.add_argument("--dry-run", action="store_true", help="Read only; do not change state or send")
    args = parser.parse_args()
    print(json.dumps(run(dry_run=args.dry_run), ensure_ascii=False))


if __name__ == "__main__":
    main()
