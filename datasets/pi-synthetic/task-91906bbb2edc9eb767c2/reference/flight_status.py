#!/usr/bin/env python3
"""Notify about flights that are delayed or cancelled.

Usage:
    python flight_status.py INPUT.json [--delay-threshold MINUTES]

Input must be a JSON list of flight objects.  Each entry must be an object
with:

    "flight"        a nonempty string
    "status"        "on time", "delayed" or "cancelled"
                    (capitalization and surrounding spaces are ignored)
    "delay_minutes" required only when status is "delayed"; a nonnegative
                    whole number

Example input:

    [
      {"flight": "AA100", "status": "on time"},
      {"flight": "BA117", "status": "delayed", "delay_minutes": 45},
      {"flight": "UA22", "status": "cancelled"}
    ]

Flights whose status is "on time" are left out.  A delayed flight is included
only when its delay meets or exceeds --delay-threshold (default 30).  A
cancelled flight is always included.

Output is a JSON array of alert objects on stdout, each with exactly the
keys "flight", "status" and "alert", sorted by flight ID:

    [
      {
        "flight": "BA117",
        "status": "delayed",
        "alert": "Delayed by 45 minutes"
      }
    ]

A list in which nothing needs reporting prints exactly:

    []

Validation is strict and all-or-nothing: if any entry is invalid, nothing is
written to stdout, a single short "error: ..." line goes to stderr, and the
program exits 2.  No traceback is ever printed.

Module API:

    load_flights(path)                     -> list of normalized flights
    make_alerts(flights, delay_threshold=30) -> list of alert objects
    main(argv=None)                        -> process exit status

Exit status: 0 on success, 2 if the input cannot be read or is not a valid
JSON list of valid entries, or 2 for usage errors.
"""

import argparse
import json
import sys

DEFAULT_DELAY_THRESHOLD = 30

STATUS_ON_TIME = "on time"
STATUS_DELAYED = "delayed"
STATUS_CANCELLED = "cancelled"

# Lowercased, stripped forms of the accepted status values.
VALID_STATUSES = (STATUS_ON_TIME, STATUS_DELAYED, STATUS_CANCELLED)

EXIT_ERROR = 2


class MalformedJSON(ValueError):
    """Raised for input that is not valid strict JSON."""


def fail(message):
    """Report `message` as a single stderr line and exit with the error status."""
    print("error: %s" % " ".join(str(message).split()), file=sys.stderr)
    raise SystemExit(EXIT_ERROR)


def reject_constant(name):
    """Refuse the non-standard JSON literals NaN, Infinity and -Infinity."""
    raise MalformedJSON("%s is not a valid JSON value" % name)


def normalize_status(value):
    """Return the canonical status for `value`, or None if it is invalid."""
    if not isinstance(value, str):
        return None
    status = value.strip().lower()
    return status if status in VALID_STATUSES else None


def normalize_delay(value):
    """Return the delay in whole minutes, or None if it is invalid.

    Only nonnegative whole numbers are accepted.  Booleans, floats (even
    integral ones such as 45.0), numeric strings and negatives are rejected.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def normalize_flight(entry, position):
    """Return the normalized flight for `entry`, or raise ValueError.

    Normalization trims the flight ID, lowercases the status, and keeps
    "delay_minutes" only when the entry already had it.  `position` is the
    1-based entry number, used for the error message.
    """
    where = "entry #%d" % position

    if not isinstance(entry, dict):
        raise ValueError("%s: not a JSON object" % where)

    raw_flight = entry.get("flight")
    if not isinstance(raw_flight, str) or not raw_flight.strip():
        raise ValueError("%s: 'flight' must be a nonempty string" % where)
    flight = raw_flight.strip()

    raw_status = entry.get("status")
    status = normalize_status(raw_status)
    if status is None:
        raise ValueError("flight %s (%s): 'status' must be one of %s, got %r"
                         % (flight, where, ", ".join(VALID_STATUSES), raw_status))

    flight_data = {"flight": flight, "status": status}

    if status == STATUS_DELAYED:
        raw_delay = entry.get("delay_minutes")
        delay = normalize_delay(raw_delay)
        if delay is None:
            raise ValueError("flight %s (%s): 'delay_minutes' must be a "
                             "nonnegative whole number, got %r"
                             % (flight, where, raw_delay))
        flight_data["delay_minutes"] = delay
    elif "delay_minutes" in entry:
        # Not required for this status, but kept when it was supplied.
        flight_data["delay_minutes"] = entry["delay_minutes"]

    return flight_data


def load_flights(path):
    """Read and validate the flights in `path`, returning normalized flights.

    The flight ID is trimmed and the status lowercased.  "delay_minutes" is
    kept when the entry already had it and is never added when it was
    missing.

    Raises OSError if the file cannot be read, and ValueError if it is not a
    valid JSON list of valid flights.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle, parse_constant=reject_constant)
    except UnicodeDecodeError:
        raise ValueError("%s is not valid UTF-8 text" % path) from None
    except ValueError as exc:
        # Covers MalformedJSON and json.JSONDecodeError.
        detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
        raise ValueError("%s is not valid JSON: %s" % (path, detail)) from None
    except RecursionError:
        raise ValueError("%s is nested too deeply to parse" % path) from None

    if not isinstance(data, list):
        raise ValueError("%s must contain a JSON list of flights" % path)
    return [normalize_flight(entry, position)
            for position, entry in enumerate(data, start=1)]


def make_alerts(flights, delay_threshold=DEFAULT_DELAY_THRESHOLD):
    """Return the alert objects for `flights`, sorted by flight ID.

    `flights` may be raw or already normalized, as returned by
    load_flights.  On-time flights are left out, a delayed flight is included
    only when its delay meets or exceeds `delay_threshold`, and a cancelled
    flight is always included.

    Raises ValueError if `delay_threshold` is not a nonnegative whole number
    (booleans are rejected), or if any flight is invalid.
    """
    if (isinstance(delay_threshold, bool)
            or not isinstance(delay_threshold, int)
            or delay_threshold < 0):
        raise ValueError("delay_threshold must be a nonnegative whole number, "
                         "got %r" % (delay_threshold,))

    alerts = []
    for position, entry in enumerate(flights, start=1):
        flight = normalize_flight(entry, position)
        status = flight["status"]

        if status == STATUS_ON_TIME:
            continue
        if status == STATUS_DELAYED:
            delay = flight["delay_minutes"]
            if delay < delay_threshold:
                continue
            alert = "Delayed by %d minutes" % delay
        else:  # cancelled
            alert = "Cancelled"

        alerts.append({"flight": flight["flight"], "status": status,
                       "alert": alert})

    alerts.sort(key=lambda item: item["flight"])
    return alerts


def main(argv=None):
    """Run the command line interface and return the process exit status."""
    parser = argparse.ArgumentParser(
        description="Report flights that are delayed or cancelled.",
    )
    parser.add_argument("input", metavar="INPUT.json", help="JSON file of flights")
    parser.add_argument(
        "--delay-threshold",
        type=int,
        default=DEFAULT_DELAY_THRESHOLD,
        metavar="MINUTES",
        help="report flights delayed at least MINUTES (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    try:
        flights = load_flights(args.input)
        alerts = make_alerts(flights, args.delay_threshold)
    except OSError as exc:
        fail("cannot read %s: %s" % (args.input, exc.strerror or exc))
    except ValueError as exc:
        fail(exc)

    print(json.dumps(alerts, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
