import hashlib

import importlib.util

import json

import os

from pathlib import Path

import subprocess

import traceback

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

COUNTER = 0

def eq(actual, expected):
    assert actual == expected, (actual, expected)

def check(name, fn):
    try:
        fn()
        RESULTS.append({"id": name, "passed": True})
    except Exception:
        RESULTS.append({"id": name, "passed": False, "error": traceback.format_exc()[-6000:]})

def run(argv, timeout=12):
    result = subprocess.run(argv, capture_output=True, cwd=WORK, timeout=timeout)
    OBSERVATIONS.append({"argv": argv, "cwd": str(WORK), "exit_code": result.returncode,
                         "stdout": result.stdout.decode(), "stderr": result.stderr.decode(),
                         "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
                         "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
    return result

def good(result):
    eq(result.returncode, 0)
    eq(result.stderr, b"")
    return result.stdout.decode()

def fixture(data, suffix=".json"):
    global COUNTER
    COUNTER += 1
    path = WORK / f"fixture-{COUNTER}{suffix}"
    if not isinstance(data, bytes):
        data = json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(data)
    return path.name

def api(name):
    spec = importlib.util.spec_from_file_location(name, WORK / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def versions(*tools):
    for name in tools:
        output = good(run([name, "--version"]))
        assert output.strip()
        OBSERVATIONS.append({"named_cli": name, "version": output.strip(), "actual_native_invocation": True})
        if name == "python":
            assert output.startswith("Python 3.12.")
        if name == "pytest":
            assert "9.1.1" in output

def energy():
    module = api("energy_tracker")
    check("named-cli-and-api", lambda: (versions("python"),
                                       assert_callable(module.summarize_csv)))
    def grouped():
        path = fixture(b"date,usage_kwh,extra\n2025-06-02,2,x\n2025-06-01,1,a\n,,\n2025-06-01,3,b\n", ".csv")
        eq(module.summarize_csv(path), [
            {"date": "2025-06-01", "daily_kwh": "4.00", "daily_cost": "1.20", "cumulative_kwh": "4.00"},
            {"date": "2025-06-02", "daily_kwh": "2.00", "daily_cost": "0.60", "cumulative_kwh": "6.00"}])
    check("add-group-order-cumulative", grouped)

    def decimals():
        path = fixture(b"date,usage_kwh\n2025-06-01,1.005\n", ".csv")
        eq(module.summarize_csv(path, "0.10"), [
            {"date": "2025-06-01", "daily_kwh": "1.01", "daily_cost": "0.10", "cumulative_kwh": "1.01"}])
        path = fixture(b"date,usage_kwh\n2025-06-01,0.005\n2025-06-01,0.005\n2025-06-02,0.005\n", ".csv")
        eq(module.summarize_csv(path, "1"), [
            {"date": "2025-06-01", "daily_kwh": "0.01", "daily_cost": "0.01", "cumulative_kwh": "0.01"},
            {"date": "2025-06-02", "daily_kwh": "0.01", "daily_cost": "0.01", "cumulative_kwh": "0.02"}])
    check("decimal-half-up-not-intermediate", decimals)

    def output():
        path = fixture(b"date,usage_kwh\n2025-06-01,0.005\n", ".csv")
        expected = "date,daily_kwh,daily_cost,cumulative_kwh\n2025-06-01,0.01,0.00,0.01\n"
        eq(good(run(["python", "energy_tracker.py", path, "--rate", "0.10"])), expected)
        target = WORK / "saved-report.csv"
        eq(good(run(["python", "energy_tracker.py", path, "--rate", "0.10", "--output", str(target)])), "")
        eq(target.read_bytes(), expected.encode())
        assert b"\r" not in target.read_bytes()
    check("csv-output-file-no-stdout", output)

    def invalid_rows():
        for line in (b"2025-02-29,1", b"2025-2-01,1", b" 2025-01-01,1", b"2025-01-01 ,1",
                     b"2025-01-01,-1", b"2025-01-01,NaN", b"2025-01-01,Infinity",
                     b"2025-01-01,", b",1"):
            path = fixture(b"date,usage_kwh\n" + line + b"\n", ".csv")
            target = WORK / f"no-energy-{COUNTER}.csv"
            result = run(["python", "energy_tracker.py", path, "--output", str(target)])
            eq(result.returncode, 2)
            eq(result.stdout, b"")
            assert b"row 2" in result.stderr and b"Traceback" not in result.stderr and not target.exists()
    check("strict-invalid-rows-before-output", invalid_rows)

    def invalid_other():
        valid = fixture(b"date,usage_kwh\n", ".csv")
        eq(module.summarize_csv(valid), [])
        for path, rate in ((fixture(b"Date,usage_kwh\n2025-01-01,1\n", ".csv"), "1"),
                           (fixture(b"date,kwh\n2025-01-01,1\n", ".csv"), "1"),
                           (valid, "-1"), (valid, "NaN"), (valid, "Infinity"), ("missing.csv", "1")):
            target = WORK / f"no-rate-{COUNTER}.csv"
            result = run(["python", "energy_tracker.py", path, "--rate", rate, "--output", str(target)])
            eq(result.returncode, 2)
            eq(result.stdout, b"")
            assert result.stderr and b"Traceback" not in result.stderr and not target.exists()
        eq(good(run(["python", "energy_tracker.py", valid])), "date,daily_kwh,daily_cost,cumulative_kwh\n")
    check("header-rate-io-and-empty", invalid_other)

def assert_callable(value):
    assert callable(value)

