import hashlib

import json

import math

import os

from pathlib import Path

import subprocess

import traceback

from fractions import Fraction

SPEC = json.loads(Path(os.environ["CASE_SPEC"]).read_bytes())

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

ASSERTIONS = 0

def eq(actual, expected):
    global ASSERTIONS
    ASSERTIONS += 1
    assert actual == expected, (actual, expected)

def near(actual, expected, tolerance=1e-10):
    global ASSERTIONS
    ASSERTIONS += 1
    assert math.isclose(actual, expected, rel_tol=tolerance, abs_tol=tolerance), (actual, expected)

def check(name, fn):
    before = ASSERTIONS
    try:
        fn()
        RESULTS.append({"id": SPEC["checker"] + "-" + name, "passed": True, "assertions": ASSERTIONS - before})
    except Exception:
        RESULTS.append({"id": SPEC["checker"] + "-" + name, "passed": False,
                        "assertions": ASSERTIONS - before, "error": traceback.format_exc()[-5500:]})

def command(argv, stdin=None, timeout=30):
    proc = subprocess.run(argv, cwd=WORK, input=stdin, capture_output=True, timeout=timeout)
    OBSERVATIONS.append({"argv": argv, "cwd": str(WORK), "exit_code": proc.returncode,
                         "stdout": proc.stdout.decode("utf-8", "replace"),
                         "stderr": proc.stderr.decode("utf-8", "replace"),
                         "stdout_sha256": hashlib.sha256(proc.stdout).hexdigest(),
                         "stderr_sha256": hashlib.sha256(proc.stderr).hexdigest()})
    return proc

def cli(*args, stdin=None):
    return command(["python" if SPEC["main"].endswith(".py") else "node", SPEC["main"], *map(str, args)], stdin)

def success(proc):
    eq(proc.returncode, 0)
    eq(proc.stderr, b"")
    return proc.stdout.decode()

def error(proc, code, message=None, exact=None, one_line=True):
    eq(proc.returncode, code)
    eq(proc.stdout, b"")
    text = proc.stderr.decode()
    assert text and "Traceback" not in text, text
    if one_line:
        eq(len(text.splitlines()), 1)
    if message:
        assert message in text, text
    if exact:
        eq(text, exact + "\n")

def file(name, text):
    path = WORK / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode() if isinstance(text, str) else text)
    return name

def battery():
    def run(rows, header="cycle,capacity_mah", prefix=""):
        file("readings.csv", prefix + header + "\n" + "\n".join(",".join(map(str, r)) for r in rows) + "\n")
        text = success(cli("readings.csv"))
        return json.loads(text)

    def fields():
        got = run([(0, 1000), (100, 900.126)])
        eq(set(got), {"baseline_cycle", "initial_capacity_mah", "latest_cycle", "final_capacity_mah",
                      "capacity_retention_pct", "average_fade_pct_per_100_cycles", "estimated_cycle_at_80_pct", "status"})
        eq(got["final_capacity_mah"], 900.13)
        eq(got["capacity_retention_pct"], 90.01)
        for key in ["initial_capacity_mah", "final_capacity_mah", "capacity_retention_pct",
                    "average_fade_pct_per_100_cycles", "estimated_cycle_at_80_pct"]:
            near(got[key] * 100, round(got[key] * 100), 1e-8)
        swapped = run([(1000, 0, "ignored"), (900.126, 100, "unused")], "capacity_mah,cycle,extra")
        eq(swapped, got)
    check("cli-fields-and-rounding", fields)

    def fit():
        rows = [(0, 1000), (20, 960), (100, 900), (140, 850)]
        got = run(list(reversed(rows)))
        n = len(rows)
        slope = Fraction(n * sum(x*y for x, y in rows) - sum(x for x, y in rows)*sum(y for x, y in rows),
                         n * sum(x*x for x, y in rows) - sum(x for x, y in rows)**2)
        intercept = Fraction(sum(y for x, y in rows), n) - slope * Fraction(sum(x for x, y in rows), n)
        eq(got["baseline_cycle"], 0)
        eq(got["latest_cycle"], 140)
        eq(got["average_fade_pct_per_100_cycles"], round(float(-slope * 10), 2))
        eq(got["estimated_cycle_at_80_pct"], round(float((800 - intercept) / slope), 2))
        assert got["estimated_cycle_at_80_pct"] != round(float(-200 / slope), 2)
        OBSERVATIONS.append({"independent_rational_fit": {"slope": str(slope), "intercept": str(intercept), "actual": got}})
    check("all-measurement-fit-and-forecast", fit)

    def boundaries():
        for final, status in [(800, "replace_soon"), (800.01, "monitor"), (900, "monitor"), (900.01, "healthy")]:
            eq(run([(0, 1000), (100, final)])["status"], status)
        for rows in [[(42, 1000)], [(0, 1000), (1, 1005), (2, 1010)], [(0, 1000), (100, 1000)]]:
            got = run(rows)
            eq(got["average_fade_pct_per_100_cycles"], 0.0)
            eq(got["estimated_cycle_at_80_pct"], None)
        eq(run([(10, 1000), (110, 700)])["estimated_cycle_at_80_pct"], 76.67)
    check("status-boundaries-single-and-rising", boundaries)

    def invalid():
        for value in ["-1", "1.5", "x", "nan", "inf", ""]:
            file("bad.csv", "cycle,capacity_mah\n" + value + ",1000\n")
            p = cli("bad.csv")
            error(p, 2, "cycle must be a non-negative integer")
            assert p.stderr.startswith(b"error: line 2:")
        for value in ["", "0", "-1", "nan", "inf", "x"]:
            file("bad.csv", "cycle,capacity_mah\n0," + value + "\n")
            p = cli("bad.csv")
            error(p, 2, "capacity_mah must be a positive finite number")
            assert p.stderr.startswith(b"error: line 2:")
        file("bad.csv", "cycle,capacity_mah\n2,1000\n2,900\n")
        error(cli("bad.csv"), 2, "duplicate cycle 2")
        error(cli("missing.csv"), 2, "error:")
    check("line-specific-validation", invalid)

    def empty_malformed():
        eq(run([(0, 1000), (10, 900)], prefix="\n\n  \n")["latest_cycle"], 10)
        for content, msg in [("", "missing CSV header"), ("cycle,capacity_mah\n", "no data rows"),
                             ("cycle,capacity_mah\n0,\"1000\n", "error:")]:
            file("bad.csv", content)
            error(cli("bad.csv"), 2, msg)
    check("blank-header-and-malformed-csv", empty_malformed)

