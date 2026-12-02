"""Active formulations from the owner-provided KiT export."""

from __future__ import annotations

import re
import json
import os
from pathlib import Path

SOURCE = Path(os.environ.get("RECIPE_SOURCE", "active_recipes_source.xls"))


def normalize(value: str) -> str:
    value = value.casefold().replace("ё", "е")
    value = re.sub(r"\bновая\b", "", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def ingredient_key(name: str) -> str | None:
    value = normalize(name)
    if "кофе" in value:
        return "coffee"
    if "молоко" in value:
        return "milk-new"
    if "сливки" in value:
        return "cream-saturato"
    if "какао" in value:
        return "cocoa"
    if "банан" in value or "клубник" in value:
        return "raf-banana"
    if "вишн" in value or "миндал" in value:
        return "raf-cherry"
    if "малин" in value:
        return "raf-raspberry"
    if "карамел" in value:
        return "raf-caramel"
    if "инжир" in value:
        return "raf-fig"
    if "абрикос" in value:
        return "raf-apricot"
    if "стакан" in value:
        return "cups"
    if "крышк" in value:
        return "lids"
    return None


def load_active(path: Path = SOURCE) -> dict[str, dict]:
    from read_recipe_export import read_rows
    active: dict[str, dict] = {}
    for row_number, row in enumerate(read_rows(path), 1):
        name = row[0] if row else ""
        if "новая" not in name.casefold():
            continue
        key = normalize(name)
        ingredients: dict[str, float] = {}
        raw = row[3] if len(row) > 3 else ""
        for line in raw.splitlines():
            parts = line.split(";")
            if len(parts) < 3:
                continue
            ingredient = ingredient_key(parts[-2])
            if ingredient:
                ingredients[ingredient] = ingredients.get(ingredient, 0) + float(parts[-1].replace(",", "."))
        # Two copies of the NK raspberry formulation exist; prefer the complete one.
        if key not in active or len(ingredients) > len(active[key]["ingredients"]):
            active[key] = {"name": name.strip(), "row": row_number, "ingredients": ingredients}
    return active


ALIASES = {
    "двойной эспрессо 120 мл": "двойной эспрессо",
    "бананово-клубничный коктейль 250 мл": "б-клубничный кок 250 мл",
    "бананово-клубничный коктейль 350 мл": "б-клубничный кок 350 мл",
    "банановый клубничный коктейль": "банан-клуб коктейль",
    "раф банан-клубника": "раф банан-клубника",
    "раф вишня-миндаль 350 мл": "раф вишня",
    "вишневый коктейль": "вишня коктейль",
    "карамельный раф": "раф карамель",
    "раф бананово-клубничный": "раф банан-клубника",
    "раф малиновый пломбир": "раф малина",
    "раф вишня-миндаль": "раф вишня",
    "коктейль бананово-клубничный": "банан-клуб коктейль",
    "вишнево-миндальный коктейль": "вишня коктейль",
    "вишневый коктейль": "вишня коктейль",
    "флэт ваит": "флэт уайт",
}


def match(name: str, active: dict[str, dict]) -> dict | None:
    key = normalize(name)
    key = re.sub(r"^нк\s+", "", key)
    if key == "коктейль молочная карамель":
        base = active.get("вишня коктейль")
        if not base:
            return None
        ingredients = dict(base["ingredients"])
        ingredients["raf-caramel"] = ingredients.pop("raf-cherry")
        return {"name": "Коктейль молочная карамель — оценка по рецепту «Вишня коктейль новая»", "ingredients": ingredients, "estimated": True}
    return active.get(key) or active.get(ALIASES.get(key, ""))


if __name__ == "__main__":
    output = Path(__file__).with_name("active_recipes.json")
    recipes = load_active()
    output.write_text(json.dumps(recipes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"active recipes: {len(recipes)} -> {output}")
