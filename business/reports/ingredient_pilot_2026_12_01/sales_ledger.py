"""Append-only, deduplicated KiT sales used for actual stock consumption."""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime, timezone, timedelta

from recipe_data import match

MOSCOW = timezone(timedelta(hours=3))
DISPOSABLES = ("cups", "lids", "stirrers", "straws")


def merge_sales(previous: dict | None, rows: list[dict], machine_ids: set[str], recipes: dict,
                as_of: str, window_from: str, monthly_norms: dict | None = None) -> dict:
    monthly_norms = monthly_norms or {"syrup": 3, "sugar": 5000}
    old = previous or {}
    events = {event["id"]: event for event in old.get("events", [])}
    recognized = Counter()
    for row in rows:
        machine_id = str(row.get("VendingMachine") or row.get("VendingMachineId") or "")
        if machine_id in machine_ids and float(row.get("Sum") or 0) > 0 and match(str(row.get("GoodsName") or ""), recipes):
            recognized[machine_id] += 1
    for row in rows:
        machine_id = str(row.get("VendingMachine") or row.get("VendingMachineId") or "")
        if machine_id not in machine_ids or float(row.get("Sum") or 0) <= 0:
            continue
        external_id = row.get("ExternalId")
        date_text = row.get("DateTime")
        if not external_id or not date_text:
            raise ValueError("KiT sale has no stable ID or timestamp")
        event_id = hashlib.sha256(f"{machine_id}:{external_id}".encode("utf-8")).hexdigest()
        if event_id in events:
            continue
        at = datetime.strptime(str(date_text), "%d.%m.%Y %H:%M:%S").replace(tzinfo=MOSCOW).isoformat()
        recipe = match(str(row.get("GoodsName") or ""), recipes)
        ingredients = dict(recipe["ingredients"]) if recipe else {}
        if recipe:
            for disposable in DISPOSABLES:
                ingredients.setdefault(disposable, 1)
            # Owner-provided monthly norms have no KiT recipe; allocate them per actual drink.
            for ingredient, monthly_amount in monthly_norms.items():
                ingredients[ingredient] = monthly_amount * 14 / (30 * max(1, recognized[machine_id]))
        events[event_id] = {"id": event_id, "machine_id": machine_id, "at": at,
                            "ingredients": ingredients, "matched": bool(recipe)}
    return {"as_of": as_of, "history_from": old.get("history_from") or window_from,
            "history_gap": bool(old.get("history_gap") or (old.get("as_of") and old["as_of"] < window_from)),
            "events": sorted(events.values(), key=lambda event: (event["at"], event["id"]))}
