"""River gauge readings from CSV text: summarise each station, find what is rising.

The CSV header must be exactly these three names, in any order::

    station_id,water_level_m,recorded_at

Names are matched exactly: no aliases, no case or spacing variants, and no
extra columns.  Every data row must supply all three values.

Example::

    import river_monitor

    text = (
        "station_id,water_level_m,recorded_at\\n"
        "Birch,1.2,2024-05-01T06:00:00Z\\n"
        "Birch,1.6,2024-05-01T12:00:00Z\\n"
    )
    readings = river_monitor.parse_readings(text)
    print(river_monitor.format_summary(river_monitor.summarize_readings(readings)))
    print(river_monitor.find_rising_stations(readings))  # {'Birch': 0.4}

Only the standard library is used, and nothing here touches the command line.

Note: timestamps keep their timezone.  A value carrying an offset (including
``Z``) is stored as that offset-aware datetime rather than being shifted to
UTC, and a value with no offset at all is rejected, so two stations reporting
the same instant in different zones stay comparable and no timestamp is
quietly assumed to be UTC.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from math import isfinite
from statistics import fmean

__all__ = [
    "StationReading",
    "parse_readings",
    "summarize_readings",
    "find_rising_stations",
    "format_summary",
]

# Float noise: a change smaller than this counts as "level".
_EPSILON = 1e-9

# Decimal places used when rendering a value in the text summary.
_PLACES = 3

_REQUIRED_HEADERS = ("station_id", "water_level_m", "recorded_at")
_HEADER_TEXT = ", ".join(_REQUIRED_HEADERS)


@dataclass(frozen=True)
class StationReading:
    """One gauge reading: a water level for a station at a moment.

    Frozen, so a reading is a fixed record.  The three fields are also
    themselves immutable (``str``, ``float``, ``datetime``), so once you have
    a reading nothing about it can change.
    """

    station_id: str
    water_level_m: float
    recorded_at: datetime


def parse_readings(csv_text):
    """Turn CSV text into a list of :class:`StationReading`, in file order.

    Blank lines are skipped but still count towards the row number in the
    message; a row that is missing a field, or has a level or timestamp that
    cannot be read, raises ``ValueError`` naming the row, e.g.
    ``CSV row 4: 'x' is not a number``.

    Every data row must give all three values: a missing or blank one is
    reported, as is a row with values to spare.  Levels must be finite, so
    ``inf`` and ``nan`` are rejected.
    """
    if not csv_text.strip():
        return []

    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        return []

    _check_header(reader.fieldnames)
    physical = csv_text.splitlines()  # to recognise a physically blank line
    readings = []
    for row in reader:
        # line_num is the physical line, so blank rows still count
        index = reader.line_num - 1
        physical_line = physical[index] if 0 <= index < len(physical) else ""
        if not physical_line.strip():
            continue  # a blank line carries no values at all
        where = f"CSV row {reader.line_num}"
        spare = row.get(None)  # values past the three header columns
        if spare:
            raise ValueError(
                f"{where}: has {len(spare)} more value(s) than the"
                f" {_HEADER_TEXT} columns"
            )
        station_id = _text(row, "station_id", where)
        level = _parse_level(_text(row, "water_level_m", where), where)
        when = _parse_time(_text(row, "recorded_at", where), where)
        readings.append(StationReading(station_id=station_id, water_level_m=level, recorded_at=when))
    return readings


def _time_key(value):
    return value.astimezone(timezone.utc) if value.utcoffset() is not None else value


def _grouped(readings):
    """Group readings by station id, each group in time order.

    Ties on ``recorded_at`` are broken by input position, so within a group the
    last reading is the latest in time and, among readings sharing that time,
    the one that came later in the input.
    """
    groups = {}
    for index, reading in enumerate(readings):
        groups.setdefault(reading.station_id, []).append((index, reading))
    return {
        station_id: [reading for _, reading in sorted(entries, key=lambda pair: (_time_key(pair[1].recorded_at), pair[0]))]
        for station_id, entries in groups.items()
    }


def summarize_readings(readings):
    """Summarise an iterable of :class:`StationReading`, keyed by station id.

    Returns ``{station_id: {"count", "minimum_m", "maximum_m", "average_m",
    "latest_m"}}`` and nothing else.  ``count`` is the number of readings for
    that station.  ``latest_m`` comes from the reading with the greatest
    ``recorded_at``; if two readings share that timestamp, the one appearing
    later in ``readings`` wins.  Stations are keyed in first-appearance order.

    The four ``*_m`` values are rounded to :data:`_PLACES` decimals (3) here,
    so callers get tidy numbers rather than a float like ``1.0782``.
    """
    summaries = {}
    for station_id, group in _grouped(readings).items():
        values = [r.water_level_m for r in group]
        summaries[station_id] = {
            "count": len(group),
            "minimum_m": round(min(values), _PLACES),
            "maximum_m": round(max(values), _PLACES),
            "average_m": round(fmean(values), _PLACES),
            "latest_m": round(group[-1].water_level_m, _PLACES),
        }
    return summaries


def find_rising_stations(readings, threshold_m=0.1):
    """Return ``{station_id: rise_m}`` for stations up by at least ``threshold_m``.

    The rise for a station is its latest reading minus its earliest, taken in
    time order, so intermediate dips do not matter.  Keys are sorted
    alphabetically.

    A rise exactly equal to ``threshold_m`` counts as rising.  The comparison
    uses the real rise, before any rounding; only the returned value is
    rounded to :data:`_PLACES` decimals.  A station with a single reading has a
    rise of ``0.0``, so it is left out under the default threshold but appears
    at ``threshold_m=0``.

    A bad ``threshold_m`` — text, ``None``, negative, ``inf``, ``-inf`` or
    ``nan`` — raises ``ValueError``.  ``0.0`` is fine.

    ``readings`` may be any iterable of :class:`StationReading`; ties on
    ``recorded_at`` are broken by input position, as in
    :func:`summarize_readings`.
    """
    threshold = Decimal(str(_check_threshold(threshold_m)))
    rises = {}
    for station_id, group in _grouped(readings).items():
        rise = Decimal(str(group[-1].water_level_m)) - Decimal(str(group[0].water_level_m))
        if rise >= threshold:
            rises[station_id] = float(round(rise, _PLACES))
    return {station_id: rises[station_id] for station_id in sorted(rises)}


def format_summary(summary):
    """Render the dict from :func:`summarize_readings` as one line per station.

    Each line reads ``Station: count=N, minimum_m=X, maximum_m=X,
    average_m=X, latest_m=X``, stations in alphabetical order, every line
    ending in a newline.  An empty summary gives an empty string.

    Rounding to three decimals happens earlier, in
    :func:`summarize_readings`; this only drops redundant trailing zeros while
    keeping at least one digit after the point.

    Passing raw readings or CSV text here is a mistake and raises
    ``TypeError``; run them through :func:`parse_readings` and
    :func:`summarize_readings` first.
    """
    if isinstance(summary, str) or not isinstance(summary, Mapping):
        raise TypeError(
            "format_summary() takes the dict from summarize_readings(),"
            " not CSV text or readings"
        )
    if not summary:
        return ""

    lines = []
    for station_id in sorted(summary, key=str):
        stats = summary[station_id]
        lines.append(
            f"{station_id}:"
            f" count={stats['count']},"
            f" minimum_m={_metres(stats['minimum_m'])},"
            f" maximum_m={_metres(stats['maximum_m'])},"
            f" average_m={_metres(stats['average_m'])},"
            f" latest_m={_metres(stats['latest_m'])}"
        )
    return "".join(line + "\n" for line in lines)


# --- internals ---------------------------------------------------------------


def _check_header(fieldnames):
    """Require exactly the three known names, in any order.

    Strict on purpose: a file that has drifted from the agreed schema is
    reported rather than half-read, so unknown names, missing columns and
    repeats are all errors.
    """
    names = list(fieldnames)
    repeats = sorted({name for name in names if names.count(name) > 1})
    if repeats:
        raise ValueError(
            f"CSV header repeats {', '.join(repeats)};"
            f" expected exactly {_HEADER_TEXT}"
        )
    missing = [name for name in _REQUIRED_HEADERS if name not in names]
    unexpected = [name for name in names if name not in _REQUIRED_HEADERS]
    if missing or unexpected:
        problems = []
        if missing:
            problems.append(f"missing {', '.join(missing)}")
        if unexpected:
            problems.append(f"unexpected {', '.join(unexpected)}")
        raise ValueError(
            f"CSV header must be exactly {_HEADER_TEXT} in any order"
            f" ({'; '.join(problems)}); found: {', '.join(names)}"
        )


def _text(row, key, where):
    cell = (row.get(key) or "").strip()
    if not cell:
        raise ValueError(f"{where}: empty or missing {key!r}")
    return cell


def _parse_level(raw, where):
    try:
        level = float(raw)
    except ValueError:
        raise ValueError(f"{where}: {raw!r} is not a number") from None
    if not isfinite(level):
        raise ValueError(f"{where}: {raw!r} is not a finite number")
    return level


def _parse_time(raw, where):
    """Parse a timestamp that must carry a timezone.

    ``Z`` and numeric offsets such as ``+02:00`` are accepted and kept as
    given, so a reading still says which clock it was taken on.  A timestamp
    with no timezone is rejected rather than assumed to be UTC.
    """
    text = raw.strip().replace("/", "-")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    moment = None
    if "T" in text or " " in text:
        # ISO datetime; ``fromisoformat`` handles "+02:00" and "+0200"
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            pass
    else:
        # Date only, as in "2024-05-01+02:00".  fromisoformat is not used here:
        # it reads "2024-05-01+00:00" as a naive midnight, not as an offset.
        for fmt in ("%Y-%m-%d%z", "%Y-%m-%d"):  # second is naive, caught below
            try:
                moment = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if moment is None:
        for fmt in ("%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M%z", "%d-%m-%Y %H:%M%z",
                    "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M%z"):
            try:
                moment = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if moment is None:
        raise ValueError(f"{where}: {raw!r} is not a timestamp I understand")
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError(f"{where}: {raw!r} has no timezone (add one, e.g. Z or +00:00)")
    return moment


def _check_threshold(value):
    """Validate ``threshold_m``, raising ``ValueError`` for anything unusable.

    Rejected: text (even numeric-looking text such as ``"0.1"``, so a stray
    CSV field is not silently coerced), ``None``, negatives, and the
    non-finite floats ``inf``, ``-inf`` and ``nan``.
    """
    if isinstance(value, (str, bytes, bytearray)):
        raise ValueError(f"threshold_m must be a number, not {value!r}")
    try:
        threshold = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"threshold_m must be a number, not {value!r}") from None
    if not isfinite(threshold):
        raise ValueError(f"threshold_m must be finite, not {value!r}")
    if threshold < 0:
        raise ValueError(f"threshold_m must not be negative (got {threshold})")
    return threshold


def _metres(value, places=_PLACES):
    """Format a metre value: rounded, no stretched zeros, one decimal minimum.

    ``2.0`` -> ``2.0``, ``1.5`` -> ``1.5``, ``1.425`` -> ``1.425``,
    ``1.4249...`` -> ``1.425``, ``-0.0001`` -> ``0.0``.
    """
    rounded = round(float(value), places)
    if rounded == 0:  # collapse a negative zero to plain 0.0
        rounded = 0.0
    text = f"{rounded:.{places}f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return text
