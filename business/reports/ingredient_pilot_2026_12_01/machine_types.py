"""Classify KiT machines without discarding their sales."""

import re


SIDE_PRODUCT = re.compile(r"(?<!\w)(?:левая|правая)(?!\w)", re.IGNORECASE)


def is_snack(machine: dict, products: dict | None = None) -> bool:
    name = str(machine.get("VendingMachineName") or "")
    return "снек" in name.casefold() or bool(SIDE_PRODUCT.search(name)) or any(SIDE_PRODUCT.search(str(product)) for product in (products or {}))
