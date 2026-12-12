#!/usr/bin/env python3
"""Render a camping gear checklist as Markdown.

Usage:
    python checklist.py INPUT.json

Reads a camping gear checklist from a JSON file and prints a Markdown
report grouping the gear by category, with packed items checked off.

Exit codes:
    0 - checklist rendered
    2 - usage error or invalid input data
"""

import json
import sys

ARG_ERROR = "Error: expected exactly one JSON input file."

DEFAULT_CATEGORY = "Other"
DEFAULT_QUANTITY = 1
DEFAULT_PACKED = False


class ChecklistError(ValueError):
    """Raised when the input data is not a valid checklist."""


def _require_mapping(value, label):
    if not isinstance(value, dict):
        raise ChecklistError(f"{label} must be an object")
    return value


def _nonempty_str(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ChecklistError(f"{label} must be a non-empty string")
    return value.strip()


def _positive_int(value, label):
    # bool is a subclass of int; reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ChecklistError(f"{label} must be a positive integer")
    return value


def _load_item(raw, index):
    item = _require_mapping(raw, f"item {index}")
    name = _nonempty_str(item.get("name"), f"item {index} name")

    category = _nonempty_str(item.get("category", DEFAULT_CATEGORY), f"item {index} category")

    quantity = _positive_int(item.get("quantity", DEFAULT_QUANTITY), f"item {index} quantity")

    packed = item.get("packed", DEFAULT_PACKED)
    if not isinstance(packed, bool):
        raise ChecklistError(f"item {index} packed must be a boolean")

    return {
        "name": name,
        "category": category,
        "quantity": quantity,
        "packed": packed,
    }


def _validate(data):
    data = _require_mapping(data, "checklist")

    trip_name = _nonempty_str(data.get("trip_name"), "trip_name")
    nights = _positive_int(data.get("nights"), "nights")

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ChecklistError("items must be a non-empty list")

    items = [_load_item(raw, i) for i, raw in enumerate(raw_items)]

    return {"trip_name": trip_name, "nights": nights, "items": items}


def load_checklist(path):
    """Load and validate a checklist from the JSON file at *path*.

    Raises ChecklistError (or OSError) on failure.
    """
    with open(path, "r", encoding="utf-8") as handle:
        try:
            data = json.load(handle)
        except ValueError as exc:
            raise ChecklistError(f"invalid JSON: {exc}") from exc
    return _validate(data)


def _group_by_category(items):
    """Return new groups of copied item records, sorted for display.

    Categories and the items inside them are sorted case-insensitively;
    the original spelling of every value is preserved. The caller's
    list and records are never mutated or reordered.
    """
    groups = []
    index = {}
    for item in items:
        key = item["category"]
        if key not in index:
            index[key] = {"category": key, "items": []}
            groups.append(index[key])
        index[key]["items"].append(dict(item))

    groups = sorted(groups, key=lambda g: g["category"].casefold())
    for group in groups:
        group["items"] = sorted(group["items"], key=lambda i: i["name"].casefold())
    return groups


def render_markdown(checklist):
    """Return the Markdown report for a validated *checklist*."""
    trip_name = checklist["trip_name"]
    nights = checklist["nights"]
    items = checklist["items"]
    packed_count = sum(1 for item in items if item["packed"])

    lines = [
        f"# {trip_name}",
        "",
        f"- Nights: {nights}",
        f"- Packed: {packed_count}/{len(items)} items",
        "",
    ]

    for group in _group_by_category(items):
        lines.append(f"## {group['category']}")
        for item in group["items"]:
            mark = "x" if item["packed"] else " "
            lines.append(f"- [{mark}] {item['name']} ({item['quantity']})")
        lines.append("")

    return "\n".join(lines).rstrip("\n") + "\n"


def _write_stdout(text):
    """Write *text* to stdout as UTF-8, whatever the locale says."""
    data = text.encode("utf-8")
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:  # e.g. a StringIO in tests
        sys.stdout.write(text)
        sys.stdout.flush()
        return
    stream.write(data)
    stream.flush()


def main(argv=None):
    """Entry point; returns the process exit code."""
    if argv is None:
        argv = sys.argv[1:]

    if len(argv) != 1:
        print(ARG_ERROR, file=sys.stderr)
        return 2

    try:
        checklist = load_checklist(argv[0])
    except (ChecklistError, UnicodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: cannot read input file: {exc}", file=sys.stderr)
        return 2

    _write_stdout(render_markdown(checklist))
    return 0


if __name__ == "__main__":
    sys.exit(main())
