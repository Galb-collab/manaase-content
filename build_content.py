#!/usr/bin/env python3
"""Turns the Google Sheet into app-content.json for the Manaase app.

Reads the "מתכונים" and "פעילויות" tabs (published as CSV) from the
RECIPES_CSV_URL and ACTIVITIES_CSV_URL environment variables, validates every
row against the app's models (Models.swift) and writes app-content.json in the
format ContentFeed.swift decodes. Standard library only.

Rows that fail validation are skipped with a warning. If the result is empty
or shrank to less than half of the previous file, nothing is written and the
script exits with an error, so the app keeps the last good content.
"""

import csv
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

OUTPUT = Path("app-content.json")
FORMAT_VERSION = 1
ISRAEL = ZoneInfo("Asia/Jerusalem")

# --- Allowed values, copied from Models.swift -------------------------------

DIFFICULTIES = {"קל", "בינוני"}
MEAL_TYPES = {"ארוחות מבושלות", "בלי בישול", "מתוקים"}
# Only the bundled categories; דיגיטף and the attractions tab come from live feeds.
ACTIVITY_CATEGORIES = {"מה עושים ביחד", "רגע של שקט", "בחוץ בקטנה"}
AGE_RANGES = ["עד גיל 3", "3-6", "6-10", "11+"]
TIP_KINDS = {"science", "winning"}
# enum Ingredient case names (the pantry keys).
INGREDIENTS = set("""
oats rice pasta couscous bulgur buckwheat wholeflour quinoa lentils orangelentils
chickpeas whitebeans redbeans corn peas tuna tahini peanutbutter nuts chia
tomatopaste olives bread pita tortilla egg milk soymilk yogurt cottage whitecheese
cheese feta mozzarella tofu chicken turkey beef fish salmon banana apple grapes
melon berries avocado tomato cucumber pepper carrot broccoli cauliflower cabbage
kohlrabi lettuce spinach zucchini eggplant sweetpotato potato greenbeans edamame
""".split())

RECIPE_KEYS = [
    "active", "name", "summary", "emoji", "mealType", "minutes", "difficulty",
    "servings", "isExpress", "isGlutenFree", "isAllergenFree", "isLowCarb",
    "pantryKeys", "ingredients", "steps", "serveWith", "boost", "safety", "note",
    "tip", "tipKind",
]
ACTIVITY_KEYS = [
    "active", "name", "summary", "emoji", "category", "minutes", "ageRanges",
    "steps", "note", "safety", "links",
]
# Columns that may be left out of the sheet entirely (treated as empty).
OPTIONAL_COLUMNS = {
    "serveWith", "boost", "safety", "note", "tip", "tipKind", "pantryKeys",
    "isExpress", "isGlutenFree", "isAllergenFree", "isLowCarb", "links",
}


class RowError(Exception):
    """A row that can't be published; the message says why."""


def warn(message):
    # "::warning::" shows up as an annotation on the GitHub Actions run page.
    print(f"::warning::{message}", flush=True)


def fail(message):
    print(f"::error::{message}", flush=True)
    sys.exit(1)


# --- Reading the sheet -------------------------------------------------------

def download_csv(env_name):
    url = os.environ.get(env_name, "").strip()
    if not url:
        fail(f"{env_name} is not set")
    request = urllib.request.Request(url, headers={"User-Agent": "manaase-content-builder"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode("utf-8-sig")
    except Exception as error:  # noqa: BLE001 - any download problem is fatal here
        fail(f"Could not download {env_name}: {error}")
    return list(csv.reader(io.StringIO(text)))


def column_map(header, keys, tab):
    """Maps each English key to its column index, using the "(key)" in the header."""
    columns = {}
    for index, title in enumerate(header):
        match = re.search(r"\(\s*([A-Za-z]+)\s*\)\s*$", title.strip())
        if match and match.group(1) in keys:
            columns[match.group(1)] = index
    missing = [key for key in keys if key not in columns and key not in OPTIONAL_COLUMNS]
    if missing:
        fail(f"{tab}: missing columns {', '.join(missing)} (header must end with e.g. \"(name)\")")
    return columns


def rows_as_dicts(rows, keys, tab):
    """Yields (sheet row number, {key: cell text}) for every data row."""
    if not rows:
        fail(f"{tab}: the sheet is empty")
    columns = column_map(rows[0], keys, tab)
    for number, row in enumerate(rows[1:], start=2):
        cells = {}
        for key in keys:
            index = columns.get(key)
            value = row[index] if index is not None and index < len(row) else ""
            cells[key] = value.replace("\r\n", "\n").strip()
        yield number, cells


# --- Cell parsing ------------------------------------------------------------

def required(cells, key):
    value = cells[key]
    if not value:
        raise RowError(f"{key} is empty")
    return value


def optional(cells, key):
    return cells[key] or None


def boolean(cells, key):
    value = cells[key].upper()
    if value in ("", "FALSE"):
        return False
    if value == "TRUE":
        return True
    raise RowError(f"{key} must be TRUE or FALSE, got \"{cells[key]}\"")


def whole_number(cells, key):
    value = required(cells, key)
    if not re.fullmatch(r"\d+", value):
        raise RowError(f"{key} must be a whole number, got \"{value}\"")
    return int(value)


def one_of(cells, key, allowed):
    value = required(cells, key)
    if value not in allowed:
        raise RowError(f"{key} \"{value}\" is not one of: {', '.join(sorted(allowed))}")
    return value


def item_list(cells, key, allow_empty=False):
    """One item per line, or items separated by " | "."""
    items = []
    for line in cells[key].split("\n"):
        items.extend(part.strip() for part in line.split(" | "))
    items = [item for item in items if item]
    if not items and not allow_empty:
        raise RowError(f"{key} is empty")
    return items


def comma_list(cells, key, allowed, allow_empty=False):
    items = []
    for part in cells[key].split(","):
        part = part.strip()
        if not part:
            continue
        if part not in allowed:
            raise RowError(f"{key}: unknown value \"{part}\"")
        if part not in items:
            items.append(part)
    if not items and not allow_empty:
        raise RowError(f"{key} is empty")
    return items


def links(cells, key):
    """One link per line as "label | url"."""
    result = []
    for line in cells[key].split("\n"):
        line = line.strip()
        if not line:
            continue
        if "|" not in line:
            raise RowError(f"{key}: \"{line}\" should be \"label | url\"")
        label, url = (part.strip() for part in line.rsplit("|", 1))
        if not label:
            raise RowError(f"{key}: missing label in \"{line}\"")
        if not url.startswith("https://") or re.search(r"\s", url):
            raise RowError(f"{key}: url must start with https:// (\"{url}\")")
        result.append({"label": label, "url": url})
    return result


# --- Rows -> app objects (keys = Swift property names) ----------------------

def recipe(cells):
    tip_kind = cells["tipKind"].lower() or None
    if tip_kind is not None and tip_kind not in TIP_KINDS:
        raise RowError(f"tipKind must be science, winning or empty, got \"{cells['tipKind']}\"")
    return {
        "name": required(cells, "name"),
        "summary": required(cells, "summary"),
        "minutes": whole_number(cells, "minutes"),
        "difficulty": one_of(cells, "difficulty", DIFFICULTIES),
        "emoji": required(cells, "emoji"),
        "isExpress": boolean(cells, "isExpress"),
        "servings": required(cells, "servings"),
        "mealType": one_of(cells, "mealType", MEAL_TYPES),
        "isGlutenFree": boolean(cells, "isGlutenFree"),
        "isAllergenFree": boolean(cells, "isAllergenFree"),
        "isLowCarb": boolean(cells, "isLowCarb"),
        "pantryKeys": comma_list(cells, "pantryKeys", INGREDIENTS, allow_empty=True),
        "ingredients": item_list(cells, "ingredients"),
        "steps": item_list(cells, "steps"),
        "serveWith": optional(cells, "serveWith"),
        "boost": optional(cells, "boost"),
        "safety": optional(cells, "safety"),
        "note": optional(cells, "note"),
        "tip": optional(cells, "tip"),
        "tipKind": tip_kind,
    }


def activity(cells):
    return {
        "name": required(cells, "name"),
        "summary": required(cells, "summary"),
        "minutes": whole_number(cells, "minutes"),
        "category": one_of(cells, "category", ACTIVITY_CATEGORIES),
        "ageRanges": comma_list(cells, "ageRanges", AGE_RANGES),
        "emoji": required(cells, "emoji"),
        "steps": item_list(cells, "steps"),
        "note": optional(cells, "note"),
        "safety": optional(cells, "safety"),
        "links": links(cells, "links"),
    }


def build(env_name, keys, make, tab):
    results = []
    for number, cells in rows_as_dicts(download_csv(env_name), keys, tab):
        # Empty and inactive rows are skipped on purpose, without a warning.
        if not cells["name"] or cells["active"].upper() != "TRUE":
            continue
        try:
            results.append(make(cells))
        except RowError as error:
            warn(f"{tab} row {number} (\"{cells['name']}\") skipped: {error}")
    return results


# --- Main --------------------------------------------------------------------

def load_previous():
    try:
        return json.loads(OUTPUT.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        warn(f"Could not read the previous {OUTPUT}: {error}")
        return None


def main():
    recipes = build("RECIPES_CSV_URL", RECIPE_KEYS, recipe, "מתכונים")
    activities = build("ACTIVITIES_CSV_URL", ACTIVITY_KEYS, activity, "פעילויות")
    print(f"{len(recipes)} recipes, {len(activities)} activities")

    if not recipes or not activities:
        fail("No recipes or no activities - keeping the previous app-content.json")

    previous = load_previous()
    if previous:
        for label, new, old in (("recipes", recipes, previous.get("recipes", [])),
                                ("activities", activities, previous.get("activities", []))):
            if len(new) < len(old) / 2:
                fail(f"Only {len(new)} {label} (was {len(old)}) - keeping the previous app-content.json")

    # Keep the old timestamp when nothing changed, so the file (and the repo) stays the same.
    unchanged = (previous and previous.get("formatVersion") == FORMAT_VERSION
                 and previous.get("recipes") == recipes and previous.get("activities") == activities)
    updated_at = previous["updatedAt"] if unchanged and previous.get("updatedAt") else \
        datetime.now(ISRAEL).isoformat(timespec="seconds")

    payload = {
        "formatVersion": FORMAT_VERSION,
        "updatedAt": updated_at,
        "recipes": recipes,
        "activities": activities,
    }
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(OUTPUT)
    print(f"Wrote {OUTPUT}" + (" (no changes)" if unchanged else ""))


if __name__ == "__main__":
    main()
