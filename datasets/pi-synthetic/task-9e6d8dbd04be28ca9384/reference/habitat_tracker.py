#!/usr/bin/env python3
"""Summarize synthetic or user-supplied alligator survey records."""
import csv
import datetime
import io
import json
from pathlib import Path
import re
import sys

REQUIRED = {"id", "name", "habitat", "observed_on", "count"}


class InputError(Exception):
    pass


def validate_quotes(text):
    state = "start"
    for character in text:
        if state == "quoted":
            if character == '"':
                state = "after"
        elif state == "after":
            if character == '"':
                state = "quoted"
            elif character in ",\r\n":
                state = "start"
            else:
                raise InputError("bad CSV quoting after a closing quote")
        elif character == '"':
            if state != "start":
                raise InputError("bad CSV quoting inside an unquoted field")
            state = "quoted"
        elif character in ",\r\n":
            state = "start"
        else:
            state = "plain"
    if state == "quoted":
        raise InputError("unterminated CSV quoted field")


def summarize(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise InputError(f"cannot read survey: {error}") from None
    validate_quotes(text)
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as error:
        raise InputError(f"bad CSV quoting: {error}") from None
    if not rows:
        raise InputError("survey is empty")
    header = [name.strip() for name in rows[0]]
    if len(header) != len(set(header)):
        raise InputError("duplicate CSV headers")
    if not REQUIRED.issubset(header):
        raise InputError("missing required CSV headers: " + ", ".join(sorted(REQUIRED - set(header))))
    if len(rows) == 1:
        raise InputError("survey has no observations")
    animals, habitats = {}, {}
    total = 0
    for number, values in enumerate(rows[1:], 2):
        if len(values) != len(header):
            raise InputError(f"row {number} has {len(values)} fields; header has {len(header)}")
        row = dict(zip(header, values))
        identity, name, habitat = row["id"].strip(), row["name"].strip(), row["habitat"].strip()
        if not identity or not habitat:
            raise InputError(f"row {number}: id and habitat must not be empty")
        date = row["observed_on"]
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date):
            raise InputError(f"row {number}: observed_on must be YYYY-MM-DD")
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            raise InputError(f"row {number}: invalid observed_on date") from None
        count_text = row["count"].strip()
        if not re.fullmatch(r"[0-9]+", count_text) or int(count_text) <= 0:
            raise InputError(f"row {number}: count must be a positive integer")
        count = int(count_text)
        animal = animals.setdefault(identity, {"id": identity, "name": "", "observation_count": 0,
                                              "habitats": set(), "last_seen": date})
        if name and animal["name"] and name != animal["name"]:
            raise InputError(f"conflicting non-empty names for id {identity}")
        if name:
            animal["name"] = name
        animal["observation_count"] += count
        animal["habitats"].add(habitat)
        animal["last_seen"] = max(animal["last_seen"], date)
        group = habitats.setdefault(habitat, {"habitat": habitat, "alligator_ids": set(), "observation_count": 0})
        group["alligator_ids"].add(identity)
        group["observation_count"] += count
        total += count
    for animal in animals.values():
        animal["habitats"] = sorted(animal["habitats"])
    for group in habitats.values():
        group["alligator_ids"] = sorted(group["alligator_ids"])
    return {
        "total_alligators": len(animals),
        "total_observations": total,
        "by_alligator": [animals[key] for key in sorted(animals)],
        "by_habitat": [habitats[key] for key in sorted(habitats)],
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    compact = len(args) == 2 and args[1] == "--compact"
    if len(args) != (2 if compact else 1) or args[0].startswith("--"):
        raise InputError("usage: python habitat_tracker.py INPUT_CSV [--compact]")
    report = summarize(args[0])
    options = {"ensure_ascii": False}
    if compact:
        options["separators"] = (",", ":")
    else:
        options["indent"] = 2
    print(json.dumps(report, **options))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (InputError, OSError, UnicodeError, ValueError) as error:
        print("error: " + str(error).replace("\n", " ").replace("\r", " "), file=sys.stderr)
        raise SystemExit(2)
