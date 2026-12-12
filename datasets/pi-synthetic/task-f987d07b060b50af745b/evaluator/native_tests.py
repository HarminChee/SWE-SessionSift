import contextlib

import datetime as dt

import importlib.util

import itertools

import os

from pathlib import Path

import sys

import unittest

WORK = Path(os.environ["CASE_WORK"])

UTC = dt.timezone.utc

def module(name):
    key = "tested_" + name
    spec = importlib.util.spec_from_file_location(key, WORK / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    sys.modules[key] = value
    spec.loader.exec_module(value)
    return value

class TestRiver:
    def test_real_timestamp_order_across_same_zone_fold(self):
        from zoneinfo import ZoneInfo
        m = module("river_monitor")
        zone = ZoneInfo("America/New_York")
        earlier = dt.datetime(2026, 11, 1, 1, 45, tzinfo=zone, fold=0)
        later = dt.datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1)
        assert earlier.astimezone(UTC) < later.astimezone(UTC)
        rows = [m.StationReading("Fold", 2, earlier), m.StationReading("Fold", 4, later)]
        assert m.summarize_readings(iter(rows))["Fold"]["latest_m"] == 4
        assert m.find_rising_stations(iter(rows)) == {"Fold": 2.0}

    def test_frozen_fields_and_csv_timezone_preservation(self):
        m = module("river_monitor")
        instant = dt.datetime(2026, 1, 1, tzinfo=UTC)
        reading = m.StationReading("Birch", 2.5, instant)
        expected = ("Birch", 2.5, instant)
        assert (reading.station_id, reading.water_level_m, reading.recorded_at) == expected
        for name, changed in [("station_id", "Other"), ("water_level_m", 3), ("recorded_at", instant + dt.timedelta(days=1))]:
            with contextlib.suppress(AttributeError, TypeError):
                setattr(reading, name, changed)
            assert (reading.station_id, reading.water_level_m, reading.recorded_at) == expected
        rows = m.parse_readings("recorded_at,station_id,water_level_m\n2026-01-01T01:00:00+01:00,A,2.5\n2026-01-01T00:00:00Z,B,1\n")
        assert rows[0].recorded_at.utcoffset() == dt.timedelta(hours=1)
        assert rows[0].recorded_at == rows[1].recorded_at
        assert [r.station_id for r in rows] == ["A", "B"]

    def test_summary_iterables_actual_latest_tie_and_rounding(self):
        m = module("river_monitor")
        a = dt.datetime(2026, 1, 1, tzinfo=UTC)
        rows = [m.StationReading("Willow", 1.0782, a), m.StationReading("Alder", 3, a + dt.timedelta(hours=1)),
                m.StationReading("Alder", 1, a), m.StationReading("Alder", 2, a + dt.timedelta(hours=1))]
        summary = m.summarize_readings(iter(rows))
        assert summary["Willow"] == {"count": 1, "minimum_m": 1.078, "maximum_m": 1.078, "average_m": 1.078, "latest_m": 1.078}
        assert summary["Alder"] == {"count": 3, "minimum_m": 1, "maximum_m": 3, "average_m": 2, "latest_m": 2}
        assert m.summarize_readings(iter([])) == {}

    def test_exact_format_sort_decimal_and_final_newlines(self):
        m = module("river_monitor")
        stats = {"count": 2, "minimum_m": 1.0, "maximum_m": 3.0, "average_m": 2.0, "latest_m": 3.0}
        value = m.format_summary({"Z": {**stats, "minimum_m": 1.5}, "Alder": stats})
        assert value == "Alder: count=2, minimum_m=1.0, maximum_m=3.0, average_m=2.0, latest_m=3.0\nZ: count=2, minimum_m=1.5, maximum_m=3.0, average_m=2.0, latest_m=3.0\n"
        assert m.format_summary({}) == ""

    def test_rise_threshold_inclusive_unrounded_and_sorted(self):
        m = module("river_monitor")
        a = dt.datetime(2026, 1, 1, tzinfo=UTC)
        rows = []
        for name, first, last in [("Z", 1.1, 1.2), ("A", 0, 0.12349), ("Below", 0, 0.0999999995)]:
            rows.extend([m.StationReading(name, last, a + dt.timedelta(hours=1)), m.StationReading(name, first, a)])
        rows.append(m.StationReading("Single", 5, a))
        assert m.find_rising_stations(iter(rows)) == {"A": 0.123, "Z": 0.1}
        assert list(m.find_rising_stations(rows)) == ["A", "Z"]
        assert m.find_rising_stations([rows[-1]], 0) == {"Single": 0.0}
        for value in [-0.01, float("inf"), -float("inf"), float("nan"), "0.1", None]:
            with unittest.TestCase().assertRaises(ValueError):
                m.find_rising_stations(rows, value)

    def test_strict_headers_missing_values_and_physical_row_errors(self):
        m = module("river_monitor")
        required = ["station_id", "water_level_m", "recorded_at"]
        values = dict(zip(required, ["A", "1", "2026-01-01T00:00:00Z"]))
        for order in itertools.permutations(required):
            assert len(m.parse_readings(",".join(order) + "\n" + ",".join(values[k] for k in order))) == 1
        for header in ["station_id,water_level_m", "station_id,water_level_m,recorded_at,extra",
                       "station_id,water_level_m,water_level_m", "Station_id,water_level_m,recorded_at"]:
            with unittest.TestCase().assertRaises(ValueError):
                m.parse_readings(header + "\nA,1,2026-01-01T00:00:00Z")
        for row in ["A,1", "A,,2026-01-01T00:00:00Z", "A,inf,2026-01-01T00:00:00Z",
                    "A,nan,2026-01-01T00:00:00Z", "A,1,2026-01-01T00:00:00",
                    "A,1,", ",1,2026-01-01T00:00:00Z"]:
            with unittest.TestCase().assertRaisesRegex(ValueError, "CSV row 2"):
                m.parse_readings(",".join(required) + "\n" + row)
            with unittest.TestCase().assertRaisesRegex(ValueError, "CSV row 3"):
                m.parse_readings(",".join(required) + "\n\n" + row)

