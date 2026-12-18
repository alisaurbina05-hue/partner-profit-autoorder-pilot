from __future__ import annotations

import importlib.util
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "CodexBusinessAutomations" / "CarrotQuest"
CONNECTION_FILE = STATE_DIR / "connection.bin"


def _dpapi():
    source = ROOT / "telegram-codex" / "secure_store.py"
    spec = importlib.util.spec_from_file_location("carrotquest_dpapi", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("Не найден локальный модуль Windows DPAPI")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save_access(value: str) -> None:
    value = value.strip()
    if not value or any(character.isspace() for character in value):
        raise ValueError("Введите строку доступа без пробелов")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = CONNECTION_FILE.with_suffix(".tmp")
    temporary.write_bytes(_dpapi().protect_text(value))
    os.replace(temporary, CONNECTION_FILE)


def load_access() -> str:
    if not CONNECTION_FILE.is_file():
        raise RuntimeError("Доступ Carrot quest не настроен. Запустите локальную настройку.")
    return _dpapi().unprotect_text(CONNECTION_FILE.read_bytes())

