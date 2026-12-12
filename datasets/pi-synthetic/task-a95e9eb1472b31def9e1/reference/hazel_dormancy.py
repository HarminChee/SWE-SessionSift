#!/usr/bin/env python3
"""Read hazel dormancy logs and summarize seed counts by species and status.

CSV format (UTF-8), header row required:

    date,species,status,count
    2024-02-14,Corylus avellana,dormant,120
    2024-02-14,Corylus avellana,active,17
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date as _date

FIELDS = ("date", "species", "status", "count")

# The only statuses a log may use, in summary order. All three always show up.
STATUSES = ("active", "dormant", "unknown")

# Plain whole numbers only: no decimals, exponents, underscores, or other digits.
_COUNT_RE = re.compile(r"[0-9]+")

# Dates must be written as YYYY-MM-DD.
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class LogError(ValueError):
    """Raised when the log file itself is missing, malformed, or unreadable.

    Subclasses ValueError so callers can catch one type for every failure
    coming out of load_logs().
    """


def _clean_text(value, field, line):
    """Strip surrounding whitespace from a cell, treating blanks as errors."""
    if value is None:
        raise ValueError(f"line {line}: missing {field!r} value")
    text = value.strip()
    if not text:
        raise ValueError(f"line {line}: empty {field!r} value")
    return text


def _clean_count(value, line):
    """Turn a count cell into a whole number of zero or more, rejecting anything else."""
    if value is None:
        raise ValueError(f"line {line}: missing 'count' value")
    text = value.strip()
    if not _COUNT_RE.fullmatch(text):
        raise ValueError(f"line {line}: count {text!r} is not a whole number")
    return int(text)


def _clean_date(value, line):
    """Check that a cell is a real calendar date written as YYYY-MM-DD."""
    text = _clean_text(value, "date", line)
    if not _DATE_RE.fullmatch(text):
        raise ValueError(f"line {line}: date {text!r} is not in YYYY-MM-DD format")
    try:
        _date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"line {line}: date {text!r} is not a real date") from None
    return text


def _clean_status(value, line):
    """Trim and lowercase a status, then require it to be one of STATUSES."""
    text = _clean_text(value, "status", line).lower()
    if text not in STATUSES:
        raise ValueError(
            f"line {line}: status {text!r} is not one of: " + ", ".join(STATUSES)
        )
    return text


def load_logs(path):
    """Load dormancy log rows from the UTF-8 CSV file at *path*.

    Returns a list of dicts, each with exactly the keys
    ``date``, ``species``, ``status`` and ``count``. Text is stripped,
    status is lowercased, and count is an int.

    Raises ValueError if the data is bad or a column is missing, or LogError
    (a ValueError subclass) if the file cannot be read.
    """
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            if reader.fieldnames is None:
                raise LogError("file is empty: expected a header row")

            header = [name.strip().lower() for name in reader.fieldnames]
            missing = [name for name in FIELDS if name not in header]
            if missing:
                raise ValueError(
                    "missing required column: " + ", ".join(missing)
                )
            reader.fieldnames = header

            records = []
            for row in reader:
                # Columns beyond the four we need are ignored; blank rows are skipped.
                if all(
                    value is None or all(not str(cell).strip() for cell in (value if isinstance(value, list) else [value])) for value in row.values()
                ):
                    continue
                records.append(
                    {
                        "date": _clean_date(row.get("date"), reader.line_num),
                        "species": _clean_text(
                            row.get("species"), "species", reader.line_num
                        ),
                        "status": _clean_status(row.get("status"), reader.line_num),
                        "count": _clean_count(row.get("count"), reader.line_num),
                    }
                )
    except (LogError, ValueError):
        raise
    except OSError as exc:
        raise LogError(f"cannot read {path}: {exc.strerror or exc}") from None
    except UnicodeDecodeError:
        raise LogError(f"{path} is not valid UTF-8 text") from None
    except csv.Error as exc:
        raise LogError(f"malformed CSV in {path}: {exc}") from None

    return records


def summarize_logs(records):
    """Add up counts by species and by status.

    Returns a dict with three keys in sorted order: ``by_species`` (counts
    per species), ``by_status`` (counts per status, including all of STATUSES
    even when a status never appears) and ``total`` (all counts added
    together).
    """
    total = 0
    by_species = {}
    by_status = {status: 0 for status in STATUSES}

    for record in records:
        species = record["species"]
        status = record["status"]
        count = record["count"]
        total += count
        by_species[species] = by_species.get(species, 0) + count
        by_status[status] = by_status.get(status, 0) + count

    return {
        "by_species": {species: by_species[species] for species in sorted(by_species)},
        "by_status": {status: by_status[status] for status in STATUSES},
        "total": total,
    }


def main(argv=None):
    """Entry point: print the summary as JSON, or fail with exit code 2."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: hazel_dormancy.py <log.csv>", file=sys.stderr)
        return 2
    try:
        records = load_logs(argv[0])
        summary = summarize_logs(records)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # no traceback for anything unexpected
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
