import hashlib

import importlib.util

import json

import os

from pathlib import Path

import subprocess

import sys

import traceback

SPEC = json.loads(Path(os.environ["CASE_SPEC"]).read_bytes())

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

ASSERTIONS = 0

def eq(actual, expected):
    global ASSERTIONS
    ASSERTIONS += 1
    assert actual == expected, (actual, expected)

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

def jf(name, value):
    return file(name, json.dumps(value, ensure_ascii=False))

def module(name):
    spec = importlib.util.spec_from_file_location(name, WORK / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result

def raises(fn, kind=ValueError, message=None, exact_type=False):
    global ASSERTIONS
    ASSERTIONS += 1
    try:
        fn()
    except kind as exc:
        if exact_type:
            eq(type(exc), kind)
        if message:
            assert message in str(exc), str(exc)
        return
    raise AssertionError("required exception was not raised")

def flight():
    m = module("flight_status")
    rows = [{"flight": " Z2 ", "status": " CANCELLED "}, {"flight": " B2 ", "status": "Delayed", "delay_minutes": 30},
            {"flight": "A1", "status": "delayed", "delay_minutes": 29}, {"flight": "O1", "status": "On Time"},
            {"flight": " C3 ", "status": "cancelled", "delay_minutes": "kept-as-given"}]
    expected = [{"flight": "B2", "status": "delayed", "alert": "Delayed by 30 minutes"},
                {"flight": "C3", "status": "cancelled", "alert": "Cancelled"},
                {"flight": "Z2", "status": "cancelled", "alert": "Cancelled"}]
    jf("flights.json", rows)

    def normalized():
        got = m.load_flights("flights.json")
        eq(got[0], {"flight": "Z2", "status": "cancelled"})
        eq(got[1], {"flight": "B2", "status": "delayed", "delay_minutes": 30})
        eq(got[-1], {"flight": "C3", "status": "cancelled", "delay_minutes": "kept-as-given"})
        eq(len(got), len(rows))
    check("api-normalization-and-optional-delay", normalized)

    def alerts():
        eq(m.make_alerts(rows), expected)
        eq([r["flight"] for r in m.make_alerts(rows, 29)], ["A1", "B2", "C3", "Z2"])
        eq([r["flight"] for r in m.make_alerts(rows, 31)], ["C3", "Z2"])
        eq(m.make_alerts([{"flight": "F", "status": "delayed", "delay_minutes": 0}], 0),
           [{"flight": "F", "status": "delayed", "alert": "Delayed by 0 minutes"}])
    check("alerts-sorting-and-thresholds", alerts)
    bad = [None, {}, {"flight": "", "status": "on time"}, {"flight": "  ", "status": "delayed", "delay_minutes": 1},
           {"flight": "F"}, {"flight": "F", "status": "boarding"}, {"flight": "F", "status": "delayed"}]
    bad += [{"flight": "F", "status": "delayed", "delay_minutes": value} for value in [-1, 1.5, True, False, "30", None]]

    def api_invalid():
        for value in [-1, .5, True, False, "30", None]:
            raises(lambda: m.make_alerts(rows, value))
        for row in bad:
            raises(lambda: m.make_alerts([rows[0], row]))
    check("invalid-api-values", api_invalid)

    def formatted():
        eq(success(cli("flights.json")), json.dumps(expected, indent=2) + "\n")
        jf("empty.json", [])
        eq(success(cli("empty.json")), "[]\n")
        eq([r["flight"] for r in json.loads(success(cli("flights.json", "--delay-threshold", 31)))], ["C3", "Z2"])
    check("cli-pretty-and-empty", formatted)

    def invalid_cli():
        for row in bad:
            jf("bad.json", [rows[0], row])
            error(cli("bad.json"), 2, "error:")
        for text in ["{", "{}", "null", "NaN"]:
            file("bad.json", text)
            error(cli("bad.json"), 2, "error:")
        error(cli("missing.json"), 2, "error:")
        error(cli("flights.json", "--delay-threshold", -1), 2, "error:")
    check("cli-validation-and-errors", invalid_cli)

