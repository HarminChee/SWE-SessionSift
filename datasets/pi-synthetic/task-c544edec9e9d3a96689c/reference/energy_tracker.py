"""Aggregate interval kWh readings with exact decimal arithmetic."""

import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import io
from pathlib import Path
import re
import sys

FIELDS = ["date", "daily_kwh", "daily_cost", "cumulative_kwh"]


def number(value, field):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{field} must be a decimal value") from None
    if not result.is_finite() or result < 0:
        raise ValueError(f"{field} must be finite and nonnegative")
    return result


def summarize_csv(input_path, rate="0.30"):
    price = number(rate, "rate")
    records = []
    with open(input_path, encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not {"date", "usage_kwh"} <= set(reader.fieldnames):
            raise ValueError("headers must include date and usage_kwh exactly")
        for row in reader:
            values = [part for value in row.values() for part in (value if isinstance(value, list) else [value])]
            if all(value is None or not value.strip() for value in values):
                continue
            index = reader.line_num
            day = row.get("date")
            try:
                if not isinstance(day, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) is None:
                    raise ValueError("date must use YYYY-MM-DD without surrounding spaces")
                date.fromisoformat(day)
                usage = number(row.get("usage_kwh"), "usage_kwh")
            except ValueError as exc:
                raise ValueError(f"row {index}: {exc}") from None
            records.append((day, usage))
    numbers = [price, *(usage for _, usage in records)]
    precision = max(64, 2 * max(len(n.as_tuple().digits) + abs(n.as_tuple().exponent) for n in numbers) + len(str(len(records))) + 16)
    with localcontext() as context:
        context.prec = precision
        by_day = {}
        for day, usage in records:
            by_day[day] = by_day.get(day, Decimal(0)) + usage
        cumulative = Decimal(0)
        result = []
        for day in sorted(by_day):
            usage = by_day[day]
            cumulative += usage
            values = [usage, usage * price, cumulative]
            formatted = [format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f") for value in values]
            result.append(dict(zip(FIELDS, [day, *formatted])))
        return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("--rate", default="0.30")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        rows = summarize_csv(args.input, args.rate)
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        data = stream.getvalue()
        if args.output:
            Path(args.output).write_bytes(data.encode("utf-8"))
        else:
            sys.stdout.write(data)
    except (OSError, UnicodeError, ValueError, InvalidOperation, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
