"""Configure the owner-only Telegram report without putting access data in Git."""

from __future__ import annotations

import getpass
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root / "telegram-codex"))
    from secure_store import default_state_dir, write_access_data
    from bridge import StateStore

    value = getpass.getpass("Telegram bot access (hidden): ").strip()
    chat_id = int(input("Owner private chat ID: ").strip())
    if not value or chat_id <= 0:
        raise ValueError("Bot access and a positive private chat ID are required")
    state_dir = default_state_dir()
    write_access_data(state_dir, value)
    StateStore(state_dir).update(authorized_chat_id=chat_id)
    print("Owner report access saved locally with Windows DPAPI")


if __name__ == "__main__":
    main()
