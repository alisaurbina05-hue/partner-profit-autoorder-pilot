"""Build the ingredient view for the same KiT company as the profit calculator."""
from __future__ import annotations

import collections
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILOT = ROOT / "business" / "reports" / "ingredient_pilot_2026_12_01"
MOSCOW = timezone(timedelta(hours=3))
_lock = threading.Lock()
_cached_at = 0.0
_cached_data: dict | None = None
_cached_key: tuple | None = None


def _extract(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("Sales", "VendingMachines", "Data", "Items"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def _atomic_json(path: Path, payload: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def get_dashboard(kit_loader, company_id: int, company_name: str, *, now: datetime | None = None,
                  cache_dir: Path | None = None) -> dict:
    global _cached_at, _cached_data, _cached_key
    now = now or datetime.now(MOSCOW)
    cache_dir = cache_dir or Path(__file__).resolve().parent
    snapshot_path = cache_dir / f"ingredient_snapshot_{company_id}.json"
    ledger_path = cache_dir / f"ingredient_ledger_{company_id}.json"
    with _lock:
        cache_key = (company_id, str(cache_dir.resolve()))
        if _cached_data and _cached_key == cache_key and time.monotonic() - _cached_at < 300:
            return _cached_data
        try:
            if str(PILOT) not in sys.path:
                sys.path.insert(0, str(PILOT))
            from build_data import build
            from sales_ledger import merge_sales

            kit = kit_loader()
            client = kit.KiTClient(kit.load_access_data(), timeout=120)
            machines = [row for row in _extract(client.request("GetVendingMachines"))
                        if str(row.get("CompanyId")) == str(company_id)]
            if not machines:
                raise RuntimeError("KiT не вернул автоматы партнёра")
            machine_ids = {str(row["VendingMachineId"]) for row in machines}
            start = now - timedelta(days=14)
            rows = []
            point = start
            while point < now:
                end = min(point + timedelta(days=6, hours=23, minutes=59, seconds=59), now)
                fields = {"Filter": {"UpDate": point.strftime("%d.%m.%Y %H:%M:%S"),
                                     "ToDate": end.strftime("%d.%m.%Y %H:%M:%S"),
                                     "CompanyId": company_id}}
                rows.extend(_extract(client.request("GetSales", fields)))
                point = end + timedelta(seconds=1)
            unique_rows = {}
            for row in rows:
                machine_id = str(row.get("VendingMachine") or row.get("VendingMachineId") or "")
                sale_id = row.get("ExternalId")
                if machine_id in machine_ids and sale_id:
                    unique_rows[(machine_id, str(sale_id))] = row
            rows = list(unique_rows.values())
            if not rows and snapshot_path.exists():
                raise RuntimeError("KiT вернул пустой набор продаж; сохранён предыдущий срез")
            counts = collections.Counter()
            products = collections.defaultdict(collections.Counter)
            for row in rows:
                machine_id = str(row.get("VendingMachine") or row.get("VendingMachineId") or "")
                if machine_id not in machine_ids or float(row.get("Sum") or 0) <= 0:
                    continue
                counts[machine_id] += 1
                products[machine_id][str(row.get("GoodsName") or "Без названия")] += 1
            fresh = {"as_of": now.isoformat(), "window_from": start.isoformat(), "window_days": 14,
                     "sales": {machine_id: {"count": counts[machine_id], "products": dict(products[machine_id])}
                               for machine_id in machine_ids}}
            previous = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else None
            recipes = json.loads((PILOT / "active_recipes.json").read_text(encoding="utf-8"))
            ledger = merge_sales(previous, rows, machine_ids, recipes, fresh["as_of"], fresh["window_from"])
            dashboard = build(fresh_override=fresh, registry_override={"machines": machines},
                              ledger_override=ledger, company_id=company_id, company_name=company_name)
            _atomic_json(ledger_path, ledger)
            _atomic_json(snapshot_path, dashboard)
            _cached_data, _cached_at, _cached_key = dashboard, time.monotonic(), cache_key
            return dashboard
        except Exception:
            if snapshot_path.exists():
                dashboard = json.loads(snapshot_path.read_text(encoding="utf-8"))
                dashboard["refresh_error"] = "KiT временно недоступен; показан последний сохранённый срез"
                _cached_data, _cached_at, _cached_key = dashboard, time.monotonic(), cache_key
                return dashboard
            raise
