from __future__ import annotations

import getpass
import sys

from .access import save_access
from .api import CarrotQuestClient, CarrotQuestError


def configure(value: str) -> None:
    client = CarrotQuestClient(value)
    try:
        client.list_users(limit=1)
    except CarrotQuestError as exc:
        raise CarrotQuestError(f"Проверка лидов: {exc}") from None
    try:
        client.list_conversations(limit=1)
    except CarrotQuestError as exc:
        raise CarrotQuestError(f"Проверка диалогов: {exc}") from None
    save_access(value)


def console_setup() -> int:
    print("Настройка Carrot quest. Ввод не отображается на экране.")
    value = getpass.getpass("Код доступа Web API из Carrot quest: ")
    try:
        configure(value)
    except (ValueError, CarrotQuestError) as exc:
        print(f"Подключение не сохранено: {exc}")
        return 1
    print("Доступ проверен и сохранён локально. Клиентские данные не выводились.")
    return 0


if __name__ == "__main__":
    sys.exit(console_setup())
