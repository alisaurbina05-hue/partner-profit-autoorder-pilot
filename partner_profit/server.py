"""Local partner profit prototype. Start: python partner_profit/server.py."""
from __future__ import annotations

import argparse
import calendar
import importlib.util
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ingredient_bridge import PILOT, get_dashboard

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COMPANY_ID = 387794
PARTNER_NAME = "Алексей Недоварков"
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()
_kit_lock = threading.Lock()


def money(value):
    try:
        amount = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ValueError("Введите число") from None
    if not amount.is_finite() or amount < 0 or amount > 100_000_000:
        raise ValueError("Сумма должна быть от 0 до 100 000 000")
    return round(float(amount), 2)


def db_path():
    configured = os.environ.get("PARTNER_PROFIT_DATA_DIR")
    if configured:
        return Path(configured) / "profit.sqlite3"
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "TakeWake" / "PartnerProfit" / "profit.sqlite3"
    return HERE / "profit.sqlite3"


def snapshot_dir():
    configured = os.environ.get("PARTNER_PROFIT_DATA_DIR")
    return Path(configured) if configured else HERE


def allowed_origin(value: str, port: int) -> bool:
    origin = urlparse(value)
    if origin.scheme not in ("http", "https") or not origin.hostname:
        return False
    if origin.hostname in ("127.0.0.1", "localhost") and origin.port == port:
        return True
    configured = os.environ.get("PARTNER_PROFIT_PUBLIC_ORIGIN", "").rstrip("/")
    return bool(configured and value.rstrip("/") == configured)


def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=15000")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS rent(machine_id INTEGER PRIMARY KEY, amount REAL NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS recurring(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, amount REAL NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS expense(id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT NOT NULL, machine_id INTEGER, title TEXT NOT NULL, amount REAL NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ingredient(key TEXT PRIMARY KEY, label TEXT NOT NULL, unit TEXT NOT NULL, quantity REAL NOT NULL, price REAL NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS product_cost(name TEXT PRIMARY KEY, cost REAL NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL);
    """)
    if not db.execute("SELECT 1 FROM ingredient LIMIT 1").fetchone():
        legacy = json.loads((HERE / "legacy_recipes.json").read_text(encoding="utf-8"))
        now = datetime.now().isoformat(timespec="seconds")
        db.executemany(
            "INSERT INTO ingredient VALUES (?,?,?,?,?,?,?)",
            [(key, item["label"], item["unit"], item["stock"], item["price"], "Старый прототип, 2025; проверить", now)
             for key, item in legacy["ingredients"].items()],
        )
    db.commit()
    return db


def load_kit_module():
    path = ROOT / "integrations" / "kit-vending" / "kit_vending.py"
    spec = importlib.util.spec_from_file_location("partner_profit_kit", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def extract_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return next((value for value in data.values() if isinstance(value, list)), [])
    return []


def fetch_kit(month: str, force: bool = False):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(month)
        if hit and not force and now - hit[0] < 300:
            return hit[1]
    year, number = map(int, month.split("-"))
    start = datetime(year, number, 1)
    end = datetime(year, number, calendar.monthrange(year, number)[1], 23, 59, 59)
    end = min(end, datetime.now())
    if end < start:
        return {"machines": [], "sales": [], "as_of": datetime.now().isoformat(timespec="seconds")}
    with _kit_lock:
        with _cache_lock:
            hit = _cache.get(month)
            if hit and not force and time.time() - hit[0] < 300:
                return hit[1]
        module = load_kit_module()
        client = module.KiTClient(module.load_access_data(), timeout=120)
        machines = [row for row in extract_list(client.request("GetVendingMachines"))
                    if row.get("CompanyId") == COMPANY_ID]
        sales = []
        point = start
        while point <= end:
            chunk_end = min(point + timedelta(days=6, hours=23, minutes=59, seconds=59), end)
            fields = {"Filter": {"UpDate": point.strftime("%d.%m.%Y %H:%M:%S"),
                                 "ToDate": chunk_end.strftime("%d.%m.%Y %H:%M:%S"),
                                 "CompanyId": COMPANY_ID}}
            sales.extend(row for row in extract_list(client.request("GetSales", fields))
                         if row.get("Company") == COMPANY_ID)
            point = chunk_end + timedelta(seconds=1)
        result = {"machines": machines, "sales": sales,
                  "as_of": datetime.now().isoformat(timespec="seconds")}
        with _cache_lock:
            _cache[month] = (time.time(), result)
        return result


def recipe_cost(name, ingredients, recipes):
    recipe = recipes.get(name)
    if recipe is None:
        return None
    total = 0.0
    for key, dose in recipe:
        item = ingredients.get(key)
        if not item or not item["quantity"]:
            return None
        total += dose * item["price"] / item["quantity"]
    return round(total, 2)


def overview(db, month, kit):
    recipes = json.loads((HERE / "legacy_recipes.json").read_text(encoding="utf-8"))["recipes"]
    ingredients = {row["key"]: dict(row) for row in db.execute("SELECT * FROM ingredient")}
    overrides = {row["name"]: dict(row) for row in db.execute("SELECT * FROM product_cost")}
    rent = {row["machine_id"]: row["amount"] for row in db.execute("SELECT * FROM rent")}
    recurring = [dict(row) for row in db.execute("SELECT * FROM recurring ORDER BY id")]
    expenses = [dict(row) for row in db.execute("SELECT * FROM expense WHERE month=? ORDER BY id", (month,))]
    settings = {row["key"]: row["value"] for row in db.execute("SELECT * FROM settings")}
    royalty = float(settings.get("royalty_percent", "0"))
    machine_map = {}
    for row in kit["machines"]:
        mid = row.get("VendingMachineId")
        if not isinstance(mid, int):
            continue
        machine_map[mid] = {"id": mid, "name": row.get("VendingMachineName") or f"Автомат {mid}",
                            "address": row.get("Address") or "", "revenue": 0.0, "sales": 0,
                            "cogs": 0.0, "unknown_cogs": 0, "rent": rent.get(mid), "expenses": 0.0}
    product_map = defaultdict(lambda: {"sales": 0, "revenue": 0.0, "cogs": 0.0})
    unassigned = {"revenue": 0.0, "sales": 0}
    total_revenue = 0.0
    total_cogs = 0.0
    unknown_sales = 0
    legacy_sales = 0
    for row in kit["sales"]:
        amount = float(row.get("Sum") or 0)
        if amount <= 0:
            continue
        mid = row.get("VendingMachine")
        name = str(row.get("GoodsName") or "Без названия").strip()
        price_info = overrides.get(name)
        cost = price_info["cost"] if price_info else recipe_cost(name, ingredients, recipes)
        source = "вручную" if price_info else ("старый прототип" if cost is not None else "нет себестоимости")
        item = product_map[name]
        item["sales"] += 1
        item["revenue"] += amount
        item["source"] = source
        item["unit_cost"] = cost
        total_revenue += amount
        if cost is None:
            unknown_sales += 1
        else:
            item["cogs"] += cost
            total_cogs += cost
            if not price_info:
                legacy_sales += 1
        if mid in machine_map:
            machine_map[mid]["revenue"] += amount
            machine_map[mid]["sales"] += 1
            if cost is None:
                machine_map[mid]["unknown_cogs"] += 1
            else:
                machine_map[mid]["cogs"] += cost
        else:
            unassigned["revenue"] += amount
            unassigned["sales"] += 1
    for expense in expenses:
        if expense["machine_id"] in machine_map:
            machine_map[expense["machine_id"]]["expenses"] += expense["amount"]
    fixed = sum(item["amount"] for item in recurring)
    variable = sum(item["amount"] for item in expenses)
    rent_total = sum(amount for mid, amount in rent.items() if mid in machine_map)
    royalty_total = round(total_revenue * royalty / 100, 2)
    missing_rent = sum(machine["rent"] is None for machine in machine_map.values())
    complete = bool(product_map) and not unknown_sales and not legacy_sales and not missing_rent and not unassigned["sales"]
    estimated_profit = round(total_revenue - total_cogs - rent_total - fixed - variable - royalty_total, 2)
    for machine in machine_map.values():
        machine["estimated_profit"] = round(machine["revenue"] - machine["cogs"]
            - (machine["rent"] or 0) - machine["expenses"]
            - machine["revenue"] * royalty / 100, 2)
        for key in ("revenue", "cogs"):
            machine[key] = round(machine[key], 2)
    products = [{"name": name, **{key: round(value, 2) if key in ("revenue", "cogs") else value
                                   for key, value in item.items()}}
                for name, item in product_map.items()]
    products.sort(key=lambda item: -item["revenue"])
    return {"month": month, "partner": PARTNER_NAME, "company_id": COMPANY_ID, "as_of": kit["as_of"],
            "revenue": round(total_revenue, 2), "sales": sum(item["sales"] for item in product_map.values()),
            "cogs_known": round(total_cogs, 2), "rent": round(rent_total, 2), "fixed": round(fixed, 2),
            "variable": round(variable, 2), "royalty": royalty_total, "royalty_percent": royalty,
            "estimated_profit": estimated_profit, "complete": complete,
            "unknown_cogs_sales": unknown_sales, "legacy_cost_sales": legacy_sales,
            "missing_rent_machines": missing_rent, "unassigned": unassigned,
            "machines": sorted(machine_map.values(), key=lambda item: -item["revenue"]),
            "products": products, "ingredients": list(ingredients.values()),
            "recurring": recurring, "expenses": expenses, "overrides": list(overrides.values())}


def required_title(value):
    title = str(value or "").strip()
    if not title or len(title) > 120:
        raise ValueError("Укажите название до 120 символов")
    return title


def change(db, path, data):
    now = datetime.now().isoformat(timespec="seconds")
    if path == "/api/rent":
        mid = int(data["machine_id"])
        value = money(data["amount"])
        db.execute("INSERT INTO rent VALUES (?,?,?) ON CONFLICT(machine_id) DO UPDATE SET amount=excluded.amount,updated_at=excluded.updated_at", (mid, value, now))
    elif path == "/api/royalty":
        value = money(data["percent"])
        if value > 100:
            raise ValueError("Роялти не может превышать 100%")
        db.execute("INSERT INTO settings VALUES ('royalty_percent',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(value),))
    elif path == "/api/recurring":
        title, value = required_title(data.get("title")), money(data["amount"])
        if data.get("id"):
            db.execute("UPDATE recurring SET title=?,amount=?,updated_at=? WHERE id=?", (title, value, now, int(data["id"])))
        else:
            db.execute("INSERT INTO recurring(title,amount,updated_at) VALUES (?,?,?)", (title, value, now))
    elif path == "/api/expense":
        month = str(data.get("month", ""))
        if not MONTH_RE.fullmatch(month):
            raise ValueError("Неверный месяц")
        title, value = required_title(data.get("title")), money(data["amount"])
        mid = int(data["machine_id"]) if data.get("machine_id") else None
        if data.get("id"):
            db.execute("UPDATE expense SET month=?,machine_id=?,title=?,amount=?,updated_at=? WHERE id=?", (month, mid, title, value, now, int(data["id"])))
        else:
            db.execute("INSERT INTO expense(month,machine_id,title,amount,updated_at) VALUES (?,?,?,?,?)", (month, mid, title, value, now))
    elif path == "/api/ingredient":
        label = str(data.get("label", ""))
        quantity, price = money(data["quantity"]), money(data["price"])
        if quantity <= 0:
            raise ValueError("Количество в упаковке должно быть больше 0")
        source = str(data.get("source") or "Вручную").strip()[:250]
        cur = db.execute("UPDATE ingredient SET quantity=?,price=?,source=?,updated_at=? WHERE label=?", (quantity, price, source, now, label))
        if not cur.rowcount:
            raise ValueError("Ингредиент не найден")
    elif path == "/api/product-cost":
        name = required_title(data.get("name"))
        value = money(data["cost"])
        source = str(data.get("source") or "Вручную").strip()[:250]
        db.execute("INSERT INTO product_cost VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET cost=excluded.cost,source=excluded.source,updated_at=excluded.updated_at", (name, value, source, now))
    elif path == "/api/delete":
        table = {"recurring": "recurring", "expense": "expense", "product-cost": "product_cost"}.get(data.get("type"))
        if not table:
            raise ValueError("Неверный тип записи")
        column = "name" if table == "product_cost" else "id"
        value = str(data.get("name")) if table == "product_cost" else int(data["id"])
        db.execute(f"DELETE FROM {table} WHERE {column}=?", (value,))
    else:
        raise ValueError("Неизвестная операция")
    db.commit()


class App(BaseHTTPRequestHandler):
    db_file = db_path()

    def log_message(self, format, *args):
        print("[partner-profit]", format % args, flush=True)

    def send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        ingredient_assets = {
            "styles.css": "text/css", "order_flow.css": "text/css", "inventory_view.css": "text/css",
            "order_edit.css": "text/css", "snack_view.css": "text/css",
            "order_model.js": "text/javascript", "app.js": "text/javascript",
            "order_edit.js": "text/javascript", "order_ui.js": "text/javascript",
            "inventory_view.js": "text/javascript", "snack_view.js": "text/javascript",
        }
        if parsed.path in ("/ingredients/", "/ingredients/index.html"):
            try:
                get_dashboard(load_kit_module, COMPANY_ID, PARTNER_NAME, cache_dir=snapshot_dir())
            except Exception as exc:
                body = ("<!doctype html><meta charset='utf-8'><title>Ингредиенты</title>"
                        "<div style='font:18px Arial;padding:40px'>Не удалось загрузить продажи KiT для автозаказа "
                        f"({type(exc).__name__}). Попробуйте обновить раздел позже.</div>").encode("utf-8")
            else:
                html = (PILOT / "index.html").read_text(encoding="utf-8")
                html = html.replace("пилот управляющей франшизы", "партнёрский пилот")
                html = html.replace("Управляющая франшиза <span>KiT · 384502</span>",
                                    f"{PARTNER_NAME} <span>KiT · {COMPANY_ID}</span>")
                body = html.encode("utf-8")
            return self.send_asset(body, "text/html")
        if parsed.path == "/ingredients/data.js":
            try:
                dashboard = get_dashboard(load_kit_module, COMPANY_ID, PARTNER_NAME, cache_dir=snapshot_dir())
            except Exception:
                return self.send(503, {"error": "Данные KiT для автозаказа недоступны"})
            body = ("window.PILOT_DATA = " + json.dumps(dashboard, ensure_ascii=False) + ";\n").encode("utf-8")
            return self.send_asset(body, "text/javascript")
        if parsed.path.startswith("/ingredients/"):
            filename = parsed.path.removeprefix("/ingredients/")
            if filename in ingredient_assets:
                return self.send_asset((PILOT / filename).read_bytes(), ingredient_assets[filename])
            return self.send(404, {"error": "Не найдено"})
        assets = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                  "/style.css": ("style.css", "text/css"), "/app.js": ("app.js", "text/javascript")}
        if parsed.path in assets:
            filename, mime = assets[parsed.path]
            body = (HERE / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/overview":
            month = parse_qs(parsed.query).get("month", [datetime.now().strftime("%Y-%m")])[0]
            if not MONTH_RE.fullmatch(month):
                return self.send(400, {"error": "Неверный месяц"})
            try:
                with connect(self.db_file) as db:
                    saved = overview(db, month, {"machines": [], "sales": [], "as_of": None})
                try:
                    force = parse_qs(parsed.query).get("fresh", ["0"])[0] == "1"
                    kit = fetch_kit(month, force=force)
                except Exception as exc:
                    saved["kit_error"] = f"KiT недоступен: {type(exc).__name__}. Проверьте локальный доступ и обновите страницу."
                    return self.send(200, saved)
                with connect(self.db_file) as db:
                    result = overview(db, month, kit)
                return self.send(200, result)
            except Exception as exc:
                return self.send(500, {"error": f"Ошибка расчёта: {type(exc).__name__}"})
        self.send(404, {"error": "Не найдено"})

    def send_asset(self, body: bytes, mime: str):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get("Origin"):
            if not allowed_origin(self.headers["Origin"], self.server.server_port):
                return self.send(403, {"error": "Недопустимый источник запроса"})
        if self.headers.get_content_type() != "application/json":
            return self.send(415, {"error": "Ожидается JSON"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 100_000:
                return self.send(413, {"error": "Слишком большой запрос"})
            data = json.loads(self.rfile.read(length))
            with connect(self.db_file) as db:
                change(db, urlparse(self.path).path, data)
            self.send(200, {"ok": True})
        except (ValueError, KeyError, TypeError) as exc:
            self.send(400, {"error": str(exc)})
        except Exception as exc:
            self.send(500, {"error": f"Ошибка сохранения: {type(exc).__name__}"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path, default=db_path())
    args = parser.parse_args()
    App.db_file = args.db
    with connect(args.db):
        pass
    server = ThreadingHTTPServer(("127.0.0.1", args.port), App)
    print(f"Партнёрская прибыль: http://127.0.0.1:{args.port} (БД: {args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
