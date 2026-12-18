"""Read-only Carrot Quest audit of candidate pilot recipients.

Local archive names provide candidates; live conversations determine whether a
Telegram destination is currently open. No messages are sent or saved.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from carrotquest_mcp.reply_gateway import ReplyGateway, ReplyError
from .partners import PARTNERS
from .recipient_routes import ROUTES, resolve_partner


ROOT = Path(__file__).resolve().parents[1]
SUPPORT = "TAW - отдел сопровождения"
MAX_CHOICES = {
    "olkhovskaya": "Ольховская Евгения Александровна",
    "tsarkova": "Царькова Диана Владимировна",
}


def candidates() -> dict[str, list[dict]]:
    rows = [json.loads(path.read_text(encoding="utf-8"))
            for path in (ROOT / "carrotquest_history" / "people").glob("*.json")]
    result = {}
    for partner in PARTNERS:
        if partner.slug == "naumenko":
            continue
        if partner.slug == "pryamoy_reys":
            hits = [row for row in rows if "прямой рейс" in (row.get("name") or "").casefold()]
        else:
            _, surname, given, *_ = partner.name.split()
            prefix = f"{surname} {given}".casefold()
            hits = [row for row in rows if (row.get("name") or "").casefold().startswith(prefix)]
        result[partner.slug] = [row for row in hits if any(
            conv["channel_name"] == SUPPORT for conv in row["conversations"])]
    return result


def audit() -> list[dict]:
    gateway = ReplyGateway()
    rows = []
    for slug, profiles in candidates().items():
        profile_rows = []
        for profile in profiles:
            try:
                conversations = gateway.list_user_conversations(profile["user_id"])
            except ReplyError as exc:
                profile_rows.append({"name": profile["name"], "user_id": profile["user_id"],
                                     "error": str(exc)})
                continue
            support = [conv for conv in conversations
                       if conv["channel_name"] == SUPPORT and conv["channel_type"] == "telegram"]
            profile_rows.append({
                "name": profile["name"], "user_id": profile["user_id"],
                "support": [{"id": conv["id"], "closed": conv["closed"],
                             "last_update": datetime.fromtimestamp(conv["last_update"], timezone.utc).isoformat()
                             if isinstance(conv["last_update"], (int, float)) else None}
                            for conv in support],
            })
        rows.append({"partner": slug, "profiles": profile_rows})
    return rows


def inspect_open_dialogues(only: set[str] | None = None,
                           include_closed: bool = False) -> list[dict]:
    """Return compact evidence about support dialogs, without message bodies."""
    gateway = ReplyGateway()
    rows = []
    for slug, profiles in candidates().items():
        if only is not None and slug not in only:
            continue
        for profile in profiles:
            try:
                conversations = gateway.list_user_conversations(profile["user_id"])
            except ReplyError as exc:
                rows.append({"partner": slug, "name": profile["name"], "error": str(exc)})
                continue
            for conversation in conversations:
                if (conversation["channel_name"] != SUPPORT
                        or conversation["channel_type"] != "telegram"
                        or (not include_closed and conversation["closed"] is not False)):
                    continue
                try:
                    item = gateway._request("GET", f"/conversations/{conversation['id']}",
                                            params={"id_as_string": "true"}).get("data") or {}
                except ReplyError as exc:
                    rows.append({"partner": slug, "name": profile["name"],
                                 "conversation_id": conversation["id"], "error": str(exc)})
                    continue
                user = item.get("user") or {}
                props = user.get("props") or {}
                rows.append({
                    "partner": slug,
                    "name": props.get("$name"),
                    "user_id": str(user.get("id")),
                    "conversation_id": str(item.get("id")),
                    "closed": item.get("closed"),
                    "last_user_reply": datetime.fromtimestamp(item["last_user_reply_time"], timezone.utc).isoformat()
                    if isinstance(item.get("last_user_reply_time"), (int, float)) else None,
                    "telegram_subscription_count": len(props.get("$telegram_subscriptions") or []),
                    "tags": item.get("tags") or [],
                })
    return rows


def inspect_max_choices() -> list[dict]:
    """Check the owner-selected MAX cards, including their open conversation."""
    gateway = ReplyGateway()
    rows = [json.loads(path.read_text(encoding="utf-8"))
            for path in (ROOT / "carrotquest_history" / "people").glob("*.json")]
    result = []
    for slug, name in MAX_CHOICES.items():
        profiles = [row for row in rows if row.get("name") == name
                    and any(conv["channel_name"] == "MAX" for conv in row["conversations"])]
        for profile in profiles:
            conversations = gateway.list_user_conversations(profile["user_id"])
            result.append({"partner": slug, "name": name, "user_id": profile["user_id"],
                           "max": [conv for conv in conversations
                                   if conv["channel_name"] == "MAX"
                                   and conv["channel_type"] == "max"]})
        if not profiles:
            result.append({"partner": slug, "name": name, "max": []})
    return result


def verify_selected_routes() -> list[dict]:
    """Revalidate every selected destination with no outbound messages."""
    gateway = ReplyGateway()
    results = []
    for partner in PARTNERS:
        try:
            route = resolve_partner(gateway, partner.slug)
            results.append({"partner": partner.slug, "status": "verified",
                            "channel": route.channel_type})
        except ReplyError as exc:
            results.append({"partner": partner.slug, "status": "unavailable",
                            "channel": ROUTES[partner.slug].channel_type,
                            "reason": str(exc)})
    return results


if __name__ == "__main__":
    import sys
    detail = next((arg for arg in sys.argv[1:] if arg.startswith("--detail")), None)
    only = set(detail.split("=", 1)[1].split(",")) if detail and "=" in detail else None
    result = verify_selected_routes() if "--routes" in sys.argv else (
        inspect_max_choices() if "--max" in sys.argv else (
        inspect_open_dialogues(only, "--closed" in sys.argv) if detail else audit())
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
