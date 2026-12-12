#!/usr/bin/env python3
"""Homework planner.

Usage:
    python planner.py INPUT.csv [--today YYYY-MM-DD]

Reads a UTF-8 CSV file with the headers ``title``, ``due_date`` and ``class``
and an optional ``notes`` column, and prints a JSON list of the assignments,
sorted by due date, each labelled ``overdue``, ``due_today`` or ``upcoming``
relative to *today*.

Every input problem is reported on stderr as a single short line and exits with
status 2. Nothing is ever written to stdout in that case.
"""

import argparse
import csv
import json
import re
import sys
from datetime import date

REQUIRED_HEADERS = ("title", "due_date", "class")
OPTIONAL_HEADERS = ("notes",)

STATUS_OVERDUE = "overdue"
STATUS_DUE_TODAY = "due_today"
STATUS_UPCOMING = "upcoming"

EXIT_OK = 0
EXIT_BAD_INPUT = 2

# Strict YYYY-MM-DD; date.fromisoformat alone also accepts forms like 20250304.
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


class PlannerError(Exception):
    """A problem with the command line or the input file.

    ``line`` is the exact text written to stderr. It defaults to the usual
    ``error: ...`` form, but some errors phrase themselves differently.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line if line is not None else f"error: {message}"


def parse_args(argv=None):
    # argparse reports its own errors on stderr and exits with status 2, which
    # already matches the exit code we use for bad input.
    parser = argparse.ArgumentParser(
        prog="planner.py",
        description="Sort homework assignments by due date and flag their status.",
    )
    parser.add_argument(
        "input",
        metavar="INPUT.csv",
        help="path to the UTF-8 CSV file to read",
    )
    parser.add_argument(
        "--today",
        metavar="YYYY-MM-DD",
        default=None,
        help="treat this date as today (default: your computer's local date)",
    )
    return parser.parse_args(argv)


def parse_date(value, label):
    """Parse a strict YYYY-MM-DD date, or raise a PlannerError naming ``label``."""
    if not DATE_RE.match(value):
        raise PlannerError(f"{label} {value!r} is not in YYYY-MM-DD format")
    try:
        return date.fromisoformat(value)
    except ValueError:
        # Well-formed but impossible, e.g. 2025-02-30.
        raise PlannerError(f"{label} {value!r} is not a real calendar date") from None


def resolve_today(raw):
    """Return the reference date, defaulting to the computer's local date."""
    if raw is None:
        return date.today()
    if not DATE_RE.match(raw):
        raise PlannerError(
            f"must be a date in YYYY-MM-DD format, got {raw!r}",
            line=f"argument --today: must be a date in YYYY-MM-DD format, got {raw!r}",
        )
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise PlannerError(
            f"invalid date {raw!r}",
            line=(
                f"argument --today: invalid date {raw!r}, "
                f"must be a real date in YYYY-MM-DD format"
            ),
        ) from None


def read_assignments(path):
    """Read and validate the CSV file, returning a list of item dicts."""
    try:
        handle = open(path, newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise PlannerError(f"cannot read {path}: {exc.strerror or exc}") from None

    try:
        # utf-8-sig also tolerates a byte-order mark, which spreadsheet apps
        # often add and which would otherwise corrupt the first header name.
        text = handle.read()
    except UnicodeDecodeError as exc:
        raise PlannerError(
            f"{path} is not valid UTF-8: {exc.reason} at byte {exc.start}"
        ) from None
    finally:
        handle.close()

    try:
        # csv.reader (not DictReader) is used deliberately: DictReader
        # silently skips blank lines, and we want a blank row to be
        # reported as an error instead.
        rows = csv.reader(text.splitlines(keepends=True))
        try:
            header = next(rows)
        except StopIteration:
            raise PlannerError(
                f"{path} is empty; expected a header row with "
                f"{', '.join(REQUIRED_HEADERS)}"
            ) from None

        # Trim whitespace so " title, due_date ,class" still works, but only
        # touch the header names, not the caller's data.
        header = [name.strip() for name in header]
        missing = [name for name in REQUIRED_HEADERS if name not in header]
        if missing:
            raise PlannerError(
                f"missing required CSV column(s): {', '.join(missing)}; "
                f"found: {', '.join(header)}"
            )
        index = {name: header.index(name) for name in REQUIRED_HEADERS}
        notes_index = header.index("notes") if "notes" in header else None

        items = []
        # rows.line_num is the physical line just read, so the record that
        # follows starts at previous_line + 1. The header is row 1.
        previous_line = rows.line_num
        for record in rows:
            row_number = previous_line + 1
            previous_line = rows.line_num
            items.append(
                build_item(record, index, notes_index, row_number, path, len(header))
            )
    except csv.Error as exc:
        raise PlannerError(f"{path} is not valid CSV: {exc}") from None
    return items


def build_item(record, index, notes_index, row_number, path, column_count):
    """Turn one CSV record into a validated item dict."""
    where = f"{path} row {row_number}"

    if len(record) > column_count:
        raise PlannerError(f"{where}: has {len(record)} values but {column_count} columns")

    # A short row means the trailing columns were left off entirely. That is
    # fine for optional columns (so "Lab,2026-03-01,Math" and
    # "Lab,2026-03-01,Math," both give notes = ""), but not for required ones.
    # A completely blank line is reported by csv.reader as [], which is the
    # all-columns-missing case and is rejected below.
    blanks = [name for name in REQUIRED_HEADERS if index[name] >= len(record)]
    if blanks:
        raise PlannerError(f"{where}: {', '.join(blanks)} must not be blank")
    if not record:
        raise PlannerError(f"{where}: {', '.join(REQUIRED_HEADERS)} must not be blank")

    row = {name: record[index[name]] for name in REQUIRED_HEADERS}
    if notes_index is not None and notes_index < len(record):
        row["notes"] = record[notes_index].strip()

    title = field(row, "title", row_number, path)
    klass = field(row, "class", row_number, path)
    raw_due = field(row, "due_date", row_number, path)

    try:
        due = parse_date(raw_due, f"{where}: invalid due_date")
    except PlannerError as exc:
        raise PlannerError(str(exc)) from None

    # Casefold is stronger than lower() and is what "without regard to case"
    # really means: 'Straße' and 'STRASSE' compare as equal.
    return {
        "title": title,
        "due_date": due,
        "class": klass,
        "notes": row.get("notes", ""),
        "_class_key": klass.casefold(),
        "_title_key": title.casefold(),
    }


def field(row, name, row_number, path):
    """Return a cleaned, non-blank field value."""
    value = (row.get(name) or "").strip()
    if not value:
        raise PlannerError(f"{path} row {row_number}: {name} must not be blank")
    return value


def sort_key(item):
    """Order by due date, then class name (ignoring case), then title.

    The class comparison deliberately comes first, so items sharing a due date
    are grouped by class rather than by title.
    """
    return (item["due_date"], item["_class_key"], item["_title_key"])


def classify(due, today):
    if due < today:
        return STATUS_OVERDUE
    if due == today:
        return STATUS_DUE_TODAY
    return STATUS_UPCOMING


def main(argv=None):
    args = parse_args(argv)

    # Read and validate everything *before* writing anything to stdout, so a
    # bad file can never produce partial JSON output.
    try:
        today = resolve_today(args.today)
        items = read_assignments(args.input)
    except PlannerError as exc:
        print(exc.line, file=sys.stderr)
        return EXIT_BAD_INPUT

    items.sort(key=sort_key)

    results = [
        {
            "title": item["title"],
            "due_date": item["due_date"].isoformat(),
            "class": item["class"],
            "notes": item["notes"],
            "status": classify(item["due_date"], today),
            "days_until_due": (item["due_date"] - today).days,
        }
        for item in items
    ]
    # dicts preserve insertion order, so the six keys appear as intended.
    json.dump(results, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
