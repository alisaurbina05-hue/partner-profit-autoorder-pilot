"""Build a small, auditable sales snapshot from the archived KiT export."""

from __future__ import annotations

import collections
import json
from datetime import datetime
from pathlib import Path

from recipe_data import match
from machine_types import is_snack

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
SOURCE = ROOT / "business/reports/yandex_drinks_2026_11_02/kit_sales_2026_10_26_2026_11_01.json"
CATALOG = ROOT / "business/reports/partner_placements_2026/kit_catalog.json"


def build(*, fresh_override: dict | None = None, registry_override: dict | None = None,
          ledger_override: dict | None = None, company_id: int = 384502,
          company_name: str = "Управляющая франшиза") -> dict:
    active_recipes = json.loads((HERE / "active_recipes.json").read_text(encoding="utf-8"))
    sales = json.loads(SOURCE.read_text(encoding="utf-8")) if fresh_override is None and company_id == 384502 else {"days": {}}
    local_registry = HERE / "machine_registry.json"
    registry = registry_override or json.loads((local_registry if local_registry.exists() else CATALOG).read_text(encoding="utf-8"))
    fresh_path = HERE / "fresh_sales.json"
    fresh = fresh_override or (json.loads(fresh_path.read_text(encoding="utf-8")) if fresh_path.exists() else None)
    ledger_path = HERE / "sales_ledger.json"
    ledger = ledger_override if ledger_override is not None else (json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {})
    all_machines = {
        str(m["VendingMachineId"]): m
        for m in registry["machines"]
        if str(m.get("CompanyId")) == str(company_id)
    }
    snack_rows = []
    machines = {}
    for machine_id, machine in all_machines.items():
        machine_sales = (fresh or {}).get("sales", {}).get(machine_id, {})
        products = machine_sales.get("products", {})
        if is_snack(machine, products):
            snack_rows.append({
                "id": machine_id,
                "name": str(machine.get("VendingMachineName") or f"ТА №{machine.get('AutomatNumber') or machine_id}").strip(),
                "number": machine.get("AutomatNumber") or "—",
                "sales_count": int(machine_sales.get("count", 0)),
                "products": products,
            })
        else:
            machines[machine_id] = machine
    snack_rows.sort(key=lambda row: (-row["sales_count"], row["id"]))
    counts = collections.Counter()
    if company_id == 384502:
        for day in sales["days"].values():
            for row in day:
                machine_id, _product_name, _price, count = row
                if str(machine_id) in machines:
                    counts[str(machine_id)] += int(count)
    rows = []
    known_total = 0
    estimated_total = 0
    all_total = 0
    for machine_id, machine in machines.items():
        ingredient_counts = collections.Counter()
        known = 0
        estimated = 0
        products = (fresh or {}).get("sales", {}).get(machine_id, {}).get("products", {})
        for name, count in products.items():
            recipe = match(name, active_recipes)
            if not recipe:
                continue
            known += count
            if recipe.get("estimated"):
                estimated += count
            ingredients = dict(recipe["ingredients"])
            # The export lists ingredients, but ordinary recipes omit disposables.
            for disposable in ("cups", "lids", "stirrers", "straws"):
                ingredients.setdefault(disposable, 1)
            for ingredient, grams in ingredients.items():
                ingredient_counts[ingredient] += grams * count
        sale_count = (fresh or {}).get("sales", {}).get(machine_id, {}).get("count", counts[machine_id])
        if sale_count <= 0:
            continue
        known_total += known
        estimated_total += estimated
        all_total += sale_count
        rows.append({
            "id": machine_id,
            "name": str(machine.get("VendingMachineName") or f"ТА №{machine.get('AutomatNumber') or machine_id}").strip(),
            "number": machine.get("AutomatNumber") or "—",
            "sales_count": sale_count,
            "known_count": known,
            "estimated_count": estimated,
            "ingredient_counts": dict(ingredient_counts),
            "matrix_id": machine.get("GoodsMatrix"),
        })
    rows.sort(key=lambda row: (-row["sales_count"], row["id"]))
    return {
        "company": company_name,
        "company_id": company_id,
        "sales_window": ("14 дней по " + datetime.fromisoformat(fresh["as_of"]).strftime("%d.%m.%Y")) if fresh else "26 октября — 1 ноября 2026",
        "sales_from": fresh.get("window_from") if fresh else None,
        "sales_to": fresh.get("as_of") if fresh else None,
        "sales_days": 14 if fresh else 7,
        "source": "Детальные продажи KiT; только рецептуры с «новая» в названии",
        "recipe_status": f"{len(active_recipes)} действующие рецептуры из присланного справочника",
        "stock_status": "Стартовый остаток принят равным нулю по условию пилота",
        "known_sales": known_total,
        "estimated_sales": estimated_total,
        "all_sales": all_total,
        "eligible_machines": len(machines),
        "hidden_zero_sales": len(machines) - len(rows),
        "refresh_interval_hours": 24,
        "machines": rows,
        "sales_events": [event for event in ledger.get("events", []) if event["machine_id"] in machines],
        "sales_history_from": ledger.get("history_from"),
        "sales_history_gap": ledger.get("history_gap", False),
        "snack_machines": snack_rows,
        "snack_sales": sum(row["sales_count"] for row in snack_rows),
        "catalog": json.loads((HERE / "catalog.json").read_text(encoding="utf-8")) if (HERE / "catalog.json").exists() else [],
    }


if __name__ == "__main__":
    data = build()
    (HERE / "data.js").write_text("window.PILOT_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(json.dumps({"machines": len(data["machines"]), "sales": data["all_sales"], "recognized": data["known_sales"], "catalog": len(data["catalog"])}, ensure_ascii=True))
