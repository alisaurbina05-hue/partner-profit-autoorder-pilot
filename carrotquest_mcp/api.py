from __future__ import annotations

import json
import math
import re
from io import BytesIO
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

import requests


ORIGIN = "https://api.carrotquest.io"
MAX_BYTES = 4_000_000


class CarrotQuestError(RuntimeError):
    pass


def _direct_verified_opener(request: Request, timeout: int) -> BytesIO:
    """Use verified TLS without the system proxy, which stalls for this API."""
    with requests.Session() as session:
        session.trust_env = False
        try:
            with session.request(
                request.get_method(), request.full_url,
                headers=dict(request.header_items()), timeout=timeout,
                allow_redirects=False, stream=True,
            ) as response:
                if response.status_code != 200:
                    raise HTTPError(request.full_url, response.status_code, "API error", {}, None)
                body = bytearray()
                for chunk in response.iter_content(chunk_size=65536):
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise CarrotQuestError("Ответ Carrot quest слишком большой")
                return BytesIO(body)
        except requests.RequestException:
            raise CarrotQuestError("Нет соединения с Carrot quest") from None


def _positive_id(value: object, label: str) -> str:
    if isinstance(value, bool) or not re.fullmatch(r"[1-9][0-9]{0,18}", str(value)):
        raise ValueError(f"{label}: требуется положительный числовой ID")
    return str(value)


def _bounded_number(value: object, label: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError(f"{label}: требуется целое число от {low} до {high}")
    result = int(str(value))
    if not low <= result <= high:
        raise ValueError(f"{label}: требуется целое число от {low} до {high}")
    return result


def _cursor(value: object, size: int) -> str:
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise ValueError("Некорректный курсор пагинации")
    if size == 1:
        items: list[float | int] = [int(_positive_id(value[0], "position"))]
    else:
        timestamp, item_id = value
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0:
            raise ValueError("Некорректный курсор пагинации")
        items = [timestamp, int(_positive_id(item_id, "position"))]
    return json.dumps(items, separators=(",", ":"))


class CarrotQuestClient:
    def __init__(self, access: str, opener=None):
        access = access.strip()
        if not access or any(character.isspace() for character in access):
            raise ValueError("Некорректные данные доступа")
        self._access = access
        self._opener = opener or _direct_verified_opener

    def _get(self, path: str, params: dict[str, object] | None = None) -> dict:
        query = urlencode(params or {})
        url = ORIGIN + path + ("?" + query if query else "")
        request = Request(
            url,
            headers={
                "Authorization": "Bearer " + self._access,
                "Accept": "application/json",
                "User-Agent": "TakeWake-Integration/1.0",
            },
            method="GET",
        )
        try:
            with self._opener(request, timeout=20) as response:
                body = response.read(MAX_BYTES + 1)
        except HTTPError as exc:
            raise CarrotQuestError(f"Carrot quest вернул HTTP {exc.code}") from None
        except (URLError, OSError, HTTPException):
            raise CarrotQuestError("Нет соединения с Carrot quest") from None
        if len(body) > MAX_BYTES:
            raise CarrotQuestError("Ответ Carrot quest слишком большой")
        try:
            result = json.loads(body)
        except (ValueError, UnicodeError):
            raise CarrotQuestError("Carrot quest вернул некорректный ответ") from None
        if not isinstance(result, dict) or not isinstance(result.get("meta"), dict):
            raise CarrotQuestError("Неожиданный формат ответа Carrot quest")
        status = result["meta"].get("status")
        if status not in (None, 200):
            raise CarrotQuestError(f"Carrot quest вернул статус {status}")
        return result

    def check(self) -> bool:
        self.list_users(limit=1)
        return True

    def list_channels(self) -> dict:
        return self._get("/apps/$self_app/channels")

    def list_users(self, limit: object = 20, offset: object = 0) -> dict:
        count = _bounded_number(limit, "limit", 1, 50)
        start = _bounded_number(offset, "offset", 0, 9999)
        if start + count > 10000:
            raise ValueError("offset + limit не может превышать 10000")
        return self._get("/apps/$self_app/users", {"limit": count, "offset": start})

    def get_user(self, user_id: object) -> dict:
        return self._get("/users/" + _positive_id(user_id, "user_id"))

    def list_user_conversations(self, user_id: object, limit: object = 50, position: object = None,
                                recipient_type: str = "web") -> dict:
        target = _positive_id(user_id, "user_id")
        count = _bounded_number(limit, "limit", 1, 50)
        if recipient_type not in ("web", "sdk"):
            raise ValueError("recipient_type: expected web or sdk")
        params: dict[str, object] = {"paginate_count": count, "include_channel": "true",
                                     "with_user_replies_only": "false", "recipient_type": recipient_type}
        if position is not None:
            params["paginate_position"] = _cursor(position, 2)
        return self._get("/users/" + target + "/conversations", params)

    def list_conversations(self, limit: object = 20, closed: object = None, channel: object = None, position: object = None, include_all: bool = False) -> dict:
        count = _bounded_number(limit, "limit", 1, 50)
        params: dict[str, object] = {"paginate_count": count}
        if closed is not None:
            if not isinstance(closed, bool):
                raise ValueError("closed: требуется true или false")
            params["closed"] = "true" if closed else "false"
        if channel is not None:
            params["channel"] = _positive_id(channel, "channel")
        if not isinstance(include_all, bool):
            raise ValueError("include_all: требуется true или false")
        if include_all:
            params["include_no_tags"] = "true"
            params["include_not_assigned"] = "true"
        if position is not None:
            params["paginate_position"] = _cursor(position, 2)
        return self._get("/apps/$self_app/conversations", params)

    def get_conversation(self, conversation_id: object) -> dict:
        return self._get("/conversations/" + _positive_id(conversation_id, "conversation_id"))

    def get_parts(self, conversation_id: object, limit: object = 30, position: object = None, include_details: bool = False) -> dict:
        target = _positive_id(conversation_id, "conversation_id")
        count = _bounded_number(limit, "limit", 1, 50)
        params: dict[str, object] = {"paginate_count": count}
        if not isinstance(include_details, bool):
            raise ValueError("include_details: expected bool")
        if include_details:
            for field in ("attachments", "channel", "assignee", "tag", "inbound_email", "read", "first"):
                params["include_" + field] = "true"
        if position is not None:
            params["paginate_position"] = _cursor(position, 1)
        return self._get("/conversations/" + target + "/parts", params)
