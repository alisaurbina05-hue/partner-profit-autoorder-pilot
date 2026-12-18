from __future__ import annotations

import json
import sys
import urllib.request

from kit_vending import KiTClient, load_access_data


MACHINE_ID = 1012610


def find_records(value):
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                yield item
        return
    if isinstance(value, dict):
        yield value
        for nested in value.values():
            yield from find_records(nested)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    client = KiTClient(load_access_data(), opener=urllib.request.urlopen, timeout=120.0)
    payload = client.request("GetVMStates")
    matches = []
    for row in find_records(payload):
        identifiers = (
            row.get("VendingMachineId"),
            row.get("VMId"),
            row.get("Id"),
            row.get("id"),
        )
        if MACHINE_ID in identifiers:
            matches.append(row)
    print(json.dumps(matches, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
