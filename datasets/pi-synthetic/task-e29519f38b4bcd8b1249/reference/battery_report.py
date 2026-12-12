#!/usr/bin/env python3
"""Summarize battery cycle measurements from a CSV file.

Usage:
    python battery_report.py readings.csv

The CSV must contain the columns ``cycle`` and ``capacity_mah`` (in any order);
any other columns are ignored.

On success, exactly one JSON object is written to stdout with the fields
``baseline_cycle``, ``initial_capacity_mah``, ``latest_cycle``,
``final_capacity_mah``, ``capacity_retention_pct``,
``average_fade_pct_per_100_cycles``, ``estimated_cycle_at_80_pct`` and
``status``.

Input problems write ``error: ...`` to stderr, leave stdout empty, and exit 2.

Reported capacities and percentages are rounded to at most two decimal places.

Per-measurement rules: a cycle must be a non-negative integer and a capacity
must be a positive finite number; a cycle may not repeat. Violations report the
offending line, a file with headers but no measurements is ``no data rows``.

Status from final retention, using inclusive thresholds: ``replace_soon`` at or
below 80%, ``monitor`` above 80% up to 90%, ``healthy`` above 90%.

Fade and the 80% forecast both come from a least-squares line fitted through all
measurements (cycle as x, capacity as y). Fade is the negative of that line's
change per 100 cycles as a percentage of baseline capacity, floored at 0.0.
"""

import argparse
import csv
import json
import math
import sys

REQUIRED_COLUMNS = ("cycle", "capacity_mah")

# Inclusive status thresholds on final capacity retention.
REPLACE_SOON_RETENTION = 80.0
MONITOR_RETENTION = 90.0
END_OF_LIFE_RETENTION = 80.0  # capacity at which the pack is deemed worn out

# Reported values are rounded to at most this many decimal places.
DECIMALS = 2

# Exact wording required in per-measurement errors.
CYCLE_ERROR = "cycle must be a non-negative integer"
CAPACITY_ERROR = "capacity_mah must be a positive finite number"


def round_value(value):
    """Round to at most DECIMALS decimal places; None passes through."""
    return None if value is None else round(value, DECIMALS)


class InputError(Exception):
    """A problem with the input file.

    Reported to stderr as ``error: ...`` with exit code 2, leaving stdout empty.
    """


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Report baseline, latest and predicted end-of-life "
        "battery capacity from a CSV of cycle measurements.",
    )
    parser.add_argument("csv_path", help="CSV file with cycle and capacity_mah columns")
    return parser.parse_args(argv)


def _cell_text(value):
    """Return a raw CSV cell as a stripped string, tolerating overflow lists."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):  # row longer than the header
        return " ".join(_cell_text(item) for item in value)
    return str(value).strip()


def parse_cycle(raw, line_number):
    """Return raw as a cycle number, or raise a line-specific InputError."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise InputError(
            "line {}: {} (got {!r})".format(line_number, CYCLE_ERROR, raw)
        ) from exc
    if not math.isfinite(value) or value < 0 or not value.is_integer():
        raise InputError("line {}: {} (got {!r})".format(line_number, CYCLE_ERROR, raw))
    return value


def parse_capacity(raw, line_number):
    """Return raw as a capacity, or raise a line-specific InputError."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise InputError(
            "line {}: {} (got {!r})".format(line_number, CAPACITY_ERROR, raw)
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise InputError(
            "line {}: {} (got {!r})".format(line_number, CAPACITY_ERROR, raw)
        )
    return value


def _remaining_lines(handle, first_line):
    """Yield first_line, then the rest of the handle's lines, lazily.

    Using readline() throughout (rather than iteration) keeps this safe to call
    after the header scan, and avoiding seek() means non-seekable inputs such as
    a FIFO or /dev/stdin work too.
    """
    yield first_line
    while True:
        line = handle.readline()
        if not line:
            return
        yield line


def read_measurements(path):
    """Return (cycle, capacity_mah) pairs sorted by cycle.

    Blank lines before the header are skipped. Every measurement is validated: a
    blank cycle or capacity, a non-numeric or non-finite value, a negative cycle,
    a non-positive capacity, or a repeated cycle is an error naming the offending
    line. Lines that are blank in every column are treated as formatting artifacts
    and skipped. Malformed input yields an InputError rather than a traceback.
    """
    try:
        handle = open(path, newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}") from exc

    with handle:
        # A blank first line would otherwise be read as the header, so note where
        # the first nonblank line starts and read the body from there. The file is
        # streamed rather than loaded, so long logs stay cheap on memory.
        header_line = 1
        first_line = None
        try:
            # Skip leading blank lines so a stray blank first line is not read
            # as the header. The file is streamed, never fully loaded, so long
            # logs stay cheap on memory.
            while True:
                line = handle.readline()
                if not line:
                    raise InputError("missing CSV header")
                if line.strip():
                    first_line = line
                    break
                header_line += 1

            # csv.line_num counts the lines the reader has consumed, so error
            # messages stay on real input lines despite blanks and quoted fields.
            reader = csv.DictReader(_remaining_lines(handle, first_line), strict=True)
            if reader.fieldnames is None:
                raise InputError("missing CSV header")

            # Normalize header names so "Cycle" or " cycle " still match.
            columns = {
                (name or "").strip().lower(): name for name in reader.fieldnames
            }
            missing = [c for c in REQUIRED_COLUMNS if c not in columns]
            if missing:
                raise InputError(
                    "{} is missing required column(s): {}".format(
                        path, ", ".join(missing)
                    )
                )

            cycle_col = columns["cycle"]
            capacity_col = columns["capacity_mah"]

            measurements = []
            seen_cycles = set()
            for row in reader:
                line_number = header_line + reader.line_num - 1
                # A line that is empty in every column is a blank/formatting
                # line, not a measurement. A missing trailing field reads as
                # None, and a row with more fields than the header puts a list
                # under the None key, so coerce every value to a stripped string.
                present = [text for text in map(_cell_text, row.values()) if text]
                if not any(present):
                    continue

                cycle = parse_cycle((row.get(cycle_col) or "").strip(), line_number)
                capacity = parse_capacity(
                    (row.get(capacity_col) or "").strip(), line_number
                )
                if cycle in seen_cycles:
                    raise InputError(
                        "line {}: duplicate cycle {:g}".format(line_number, cycle)
                    )
                seen_cycles.add(cycle)
                measurements.append((cycle, capacity))
        except (csv.Error, UnicodeDecodeError) as exc:
            raise InputError(f"malformed CSV in {path}: {exc}") from exc

    if not measurements:
        raise InputError(f"no data rows in {path}")

    measurements.sort(key=lambda pair: pair[0])
    return measurements


def fit_line(measurements):
    """Least-squares fit of capacity (y) against cycle (x), using every point.

    Returns ``(slope, intercept)``. The slope is 0.0 when it is undeterminable,
    which happens with a single measurement or when all cycles are identical.
    """
    if len(measurements) < 2:
        return 0.0, measurements[0][1] if measurements else 0.0

    count = len(measurements)
    mean_x = sum(cycle for cycle, _ in measurements) / count
    mean_y = sum(capacity for _, capacity in measurements) / count
    sxx = sum((cycle - mean_x) ** 2 for cycle, _ in measurements)
    if sxx == 0:
        return 0.0, mean_y
    sxy = sum(
        (cycle - mean_x) * (capacity - mean_y) for cycle, capacity in measurements
    )
    slope = sxy / sxx
    return slope, mean_y - slope * mean_x


def average_fade(baseline_capacity, slope):
    """Fade per 100 cycles as a percent of baseline capacity.

    The opposite of how much the fitted line changes per 100 cycles. A line that
    rises or stays level has no fade, so the result is never negative.
    """
    if baseline_capacity <= 0 or slope >= 0:
        return 0.0
    return -slope * 100.0 / baseline_capacity * 100.0


def project_end_of_life(measurements, baseline_capacity, slope, intercept):
    """Cycle at which the fitted line reaches 80% of baseline capacity.

    Returns None with a single measurement (no line to fit) or when the line
    rises or stays level, since it would then never reach 80%.
    """
    if len(measurements) < 2 or baseline_capacity <= 0 or slope >= 0:
        return None
    target = baseline_capacity * END_OF_LIFE_RETENTION / 100.0
    return (target - intercept) / slope


def summarize(measurements):
    baseline_cycle, baseline_capacity = measurements[0]
    latest_cycle, latest_capacity = measurements[-1]

    retention = (
        100.0 * latest_capacity / baseline_capacity if baseline_capacity > 0 else None
    )

    # Fit one line through every measurement and derive fade and forecast from it.
    slope, intercept = fit_line(measurements)
    fade_per_100_cycles = average_fade(baseline_capacity, slope)

    cycle_at_80 = project_end_of_life(
        measurements, baseline_capacity, slope, intercept
    )

    if retention is None or retention <= REPLACE_SOON_RETENTION:
        status = "replace_soon"
    elif retention <= MONITOR_RETENTION:
        status = "monitor"
    else:
        status = "healthy"

    return {
        "baseline_cycle": baseline_cycle,
        "initial_capacity_mah": round_value(baseline_capacity),
        "latest_cycle": latest_cycle,
        "final_capacity_mah": round_value(latest_capacity),
        "capacity_retention_pct": round_value(retention),
        "average_fade_pct_per_100_cycles": round_value(fade_per_100_cycles),
        "estimated_cycle_at_80_pct": round_value(cycle_at_80),
        "status": status,
    }


def main(argv=None):
    args = parse_args(argv)
    try:
        measurements = read_measurements(args.csv_path)
    except InputError as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 2
    print(json.dumps(summarize(measurements)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # pragma: no cover - e.g. piping into `head`
        sys.exit(0)
