"""One-time local KiT setup on the Windows server; access data stays outside this project."""
from __future__ import annotations

from getpass import getpass

from server import load_kit_module


def main() -> None:
    kit = load_kit_module()
    company_id = int(input("KiT API CompanyId: ").strip())
    user_login = input("KiT API user login: ").strip()
    access_phrase = getpass("KiT API access phrase: ")
    value = kit.AccessData(company_id, user_login, access_phrase)
    value.validate()
    destination = kit.save_access_data(value)
    print(f"Доступ сохранён локально с защитой Windows DPAPI: {destination.parent}")
    print("Проверьте подключение: python integrations/kit-vending/kit_vending.py check")


if __name__ == "__main__":
    main()
