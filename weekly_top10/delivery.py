from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from .config import TARGET_CHAT_ID, TARGET_THREAD_ID


def _load_bridge(project_root: Path):
    root = project_root / "telegram-codex"
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    path = root / "bridge.py"
    spec = importlib.util.spec_from_file_location("weekly_top10_telegram_bridge", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Не удалось загрузить Telegram-мост")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TelegramDelivery:
    def __init__(self, project_root: Path):
        bridge = _load_bridge(project_root)
        self._bridge = bridge
        state_dir = bridge.default_state_dir()
        self._state = bridge.StateStore(state_dir)
        self._api = bridge.TelegramAPI(bridge.read_access_data(state_dir))

    @property
    def owner_chat_id(self) -> int:
        value = self._state.load().get("authorized_chat_id")
        if not isinstance(value, int):
            raise RuntimeError("В Telegram-мосте не настроен личный чат владельца")
        return value

    def send_preview(self, image: Path, caption: str, period_key: str) -> dict[str, Any]:
        keyboard = json.dumps(
            {
                "inline_keyboard": [
                    [
                        {"text": "✅ Опубликовать", "callback_data": f"weekly_top10_publish:{period_key}"},
                        {"text": "⛔ Не публиковать", "callback_data": f"weekly_top10_reject:{period_key}"},
                    ]
                ]
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        self._api.send_text(
            self.owner_chat_id,
            "🔎 Предпросмотр еженедельного рейтинга. В общий чат он ещё не опубликован.",
        )
        return self._api.call_with_file(
            "sendPhoto",
            {
                "chat_id": self.owner_chat_id,
                "caption": caption,
                "parse_mode": "HTML",
                "reply_markup": keyboard,
            },
            "photo",
            image,
            timeout=60,
        )

    def publish(self, image: Path, caption: str) -> dict[str, Any]:
        return self._api.call_with_file(
            "sendPhoto",
            {
                "chat_id": TARGET_CHAT_ID,
                "message_thread_id": TARGET_THREAD_ID,
                "caption": caption,
                "parse_mode": "HTML",
            },
            "photo",
            image,
            timeout=60,
        )

    def notify_owner(self, text: str) -> None:
        self._api.send_text(self.owner_chat_id, text)

    def recipient_chat_id(self, username: str) -> int:
        recipients = self._state.load().get("report_recipients") or {}
        recipient = recipients.get(username.casefold()) or {}
        value = recipient.get("chat_id")
        if not isinstance(value, int):
            raise RuntimeError(
                f"Получатель @{username} ещё не зарегистрирован: попросите его снова отправить /start боту"
            )
        return value

    def send_recipient_text(self, username: str, text: str) -> dict[str, Any]:
        return self._api.call(
            "sendMessage",
            {
                "chat_id": self.recipient_chat_id(username),
                "text": text,
                "disable_web_page_preview": True,
            },
        )

    def outage_recipient_chat_id(self, username: str) -> int:
        recipients = self._state.load().get("outage_recipients") or {}
        recipient = recipients.get(username.casefold()) or {}
        value = recipient.get("chat_id")
        if not isinstance(value, int):
            raise RuntimeError(
                f"Получатель @{username} ещё не зарегистрирован: попросите его отправить /start боту"
            )
        return value

    def send_outage_text(self, username: str, text: str) -> dict[str, Any]:
        return self._api.call(
            "sendMessage",
            {
                "chat_id": self.outage_recipient_chat_id(username),
                "text": text,
                "disable_web_page_preview": True,
            },
        )

    def answer_callback(self, callback_id: str, text: str) -> None:
        self._api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})
