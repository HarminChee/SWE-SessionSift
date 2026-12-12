import csv

import hashlib

import json

import os

from pathlib import Path

import subprocess

import traceback

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

def check(name, fn):
    try:
        fn()
        RESULTS.append({"id": name, "passed": True})
    except Exception:
        RESULTS.append({"id": name, "passed": False, "error": traceback.format_exc()[-6000:]})

def equal(actual, expected):
    assert actual == expected, (actual, expected)

def command(args):
    proc = subprocess.run(args, cwd=WORK, capture_output=True, timeout=15)
    OBSERVATIONS.append({
        "argv": args, "cwd": str(WORK), "exit_code": proc.returncode,
        "stdout": proc.stdout.decode(), "stderr": proc.stderr.decode(),
        "stdout_sha256": hashlib.sha256(proc.stdout).hexdigest(),
        "stderr_sha256": hashlib.sha256(proc.stderr).hexdigest(),
    })
    return proc

def success(proc):
    equal(proc.returncode, 0)
    return proc.stdout.decode()

def csv_file(name, columns, rows):
    with open(name, "w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)

def habitat():
    header = ["id", "name", "habitat", "observed_on", "count", "notes"]
    rows = [["A2", "Bo", "River", "2024-01-03", "1", ""],
            ["A1", " Ana ", "Marsh", "2024-01-01", "5", ""],
            ["A1", "Ana", "River", "2024-02-29", "2", ""],
            ["A2", "Bo", "River", "2024-01-04", "1", ""]]

    def invoke(data=rows, extra=()):
        csv_file("survey.csv", header, data)
        result = command(["python", "habitat_tracker.py", "survey.csv", *extra])
        success(result)
        equal(result.stderr, b"")
        return json.loads(result.stdout), result

    def aggregation():
        report, _ = invoke()
        equal(set(report), {"total_alligators", "total_observations", "by_alligator", "by_habitat"})
        equal(report["total_alligators"], 2)
        equal(report["total_observations"], 9)
        for animal in report["by_alligator"]:
            equal(set(animal), {"id", "name", "observation_count", "habitats", "last_seen"})
        for group in report["by_habitat"]:
            equal(set(group), {"habitat", "alligator_ids", "observation_count"})
    check("habitat-aggregation-exact-schema-unique-total", aggregation)

    def sums():
        report, _ = invoke()
        equal([row["observation_count"] for row in report["by_alligator"]], [7, 2])
        equal([row["observation_count"] for row in report["by_habitat"]], [5, 4])
        equal(sum(row["observation_count"] for row in report["by_alligator"]), report["total_observations"])
        equal(sum(row["observation_count"] for row in report["by_habitat"]), report["total_observations"])
    check("habitat-count-sums-across-animal-and-habitat", sums)

    def sorted_report():
        report, _ = invoke()
        equal(report["by_alligator"], [
            {"id": "A1", "name": "Ana", "observation_count": 7, "habitats": ["Marsh", "River"], "last_seen": "2024-02-29"},
            {"id": "A2", "name": "Bo", "observation_count": 2, "habitats": ["River"], "last_seen": "2024-01-04"}])
        equal(report["by_habitat"], [{"habitat": "Marsh", "alligator_ids": ["A1"], "observation_count": 5},
                                    {"habitat": "River", "alligator_ids": ["A1", "A2"], "observation_count": 4}])
        reverse, _ = invoke(list(reversed(rows)))
        equal(reverse, report)
    check("habitat-unique-sorted-latest-date-and-names", sorted_report)

    def bad_text(text, args=None):
        Path("bad-survey.csv").write_text(text)
        result = command(["python", "habitat_tracker.py", *(args or ["bad-survey.csv"])])
        equal(result.returncode, 2)
        equal(result.stdout, b"")
        assert result.stderr and b"Traceback" not in result.stderr
        return result

    def lengths():
        report, _ = invoke()
        equal(report["total_alligators"], 2)
        bad_text("id,name,habitat,observed_on,count,notes\nA1,Ana,Marsh,2024-01-01,1\n")
        bad_text("id,name,habitat,observed_on,count\nA1,Ana,Marsh,2024-01-01,1,extra\n")
        csv_file("survey.csv", header, [["A1", "Ana", "Marsh", "2024-01-01", "1", ""]])
        success(command(["python", "habitat_tracker.py", "survey.csv"]))
    check("habitat-valid-extras-and-strict-row-length", lengths)

    def error_suite():
        base = "id,name,habitat,observed_on,count\n"
        for date in ("2023-02-29", "2024-01-01T10:00:00", "01/02/2024", "2024-1-01", "2024-13-01"):
            bad_text(base + "A1,Ana,Marsh," + date + ",1\n")
        for count in ("0", "-1", "1.5", "true", ""):
            bad_text(base + "A1,Ana,Marsh,2024-01-01," + count + "\n")
        for text in ("", base, "id,name,habitat,observed_on\nA1,Ana,Marsh,2024-01-01\n",
                     base + 'A1,"Ana,Marsh,2024-01-01,1\n',
                     base + 'A1,A"na,Marsh,2024-01-01,1\n',
                     base + 'A1,"Ana"junk,Marsh,2024-01-01,1\n'):
            bad_text(text)
    check("habitat-invalid-dates-counts-headers-quoting", error_suite)

    def conflicting():
        result = bad_text("id,name,habitat,observed_on,count\nA1,Ana,Marsh,2024-01-01,1\nA1,Other,Marsh,2024-01-02,1\n")
        assert b"A1" in result.stderr
        report, _ = invoke([["A1", "", "Marsh", "2024-01-01", "1", ""],
                            ["A1", "Ana", "Marsh", "2024-01-02", "1", ""]])
        equal(report["by_alligator"][0]["name"], "Ana")
    check("habitat-conflicting-names-error-identifies-id", conflicting)

    def cli_format():
        report, pretty = invoke()
        text = pretty.stdout.decode()
        assert text.endswith("\n")
        lines = text.strip().splitlines()
        assert len(lines) > 1 and any(line[:1].isspace() for line in lines[1:])
        compact_report, compact = invoke(extra=["--compact"])
        equal(compact_report, report)
        assert compact.stdout.endswith(b"\n")
        equal(len(compact.stdout.decode().splitlines()), 1)
        for args in ([], ["--compact"], ["missing.csv"], ["survey.csv", "--bad"]):
            result = command(["python", "habitat_tracker.py", *args])
            equal(result.returncode, 2)
            equal(result.stdout, b"")
            assert result.stderr and b"Traceback" not in result.stderr
    check("habitat-pretty-compact-literal-cli-errors", cli_format)

