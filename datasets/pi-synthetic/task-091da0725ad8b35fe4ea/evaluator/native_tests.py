import hashlib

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

def node(code):
    return good(run(["node", "-e", "const assert=require('node:assert/strict');\n" + code]))

def fixture(data, suffix=".json"):
    global COUNTER
    COUNTER += 1
    path = WORK / f"fixture-{COUNTER}{suffix}"
    if not isinstance(data, bytes):
        data = json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(data)
    return path.name

def versions(*tools):
    for name in tools:
        output = good(run([name, "--version"]))
        assert output.strip()
        OBSERVATIONS.append({"named_cli": name, "version": output.strip(), "actual_native_invocation": True})
        if name == "python":
            assert output.startswith("Python 3.12.")
        if name == "pytest":
            assert "9.1.1" in output

def weather():
    rows = [{"destination": "  LISBON ", "date": "2025-02-01", "highC": 21, "rainChance": 10, "note": "unchanged"},
            {"destination": "Lisbon", "date": "2025-02-02", "highC": 31, "rainChance": 80},
            {"destination": "Porto", "date": "2025-02-03", "highC": 40, "rainChance": 0}]
    prefix = "const m=require('./weather'); const rows=" + json.dumps(rows) + "; const expectedRows=structuredClone(rows);\n"
    check("required-cli-and-silent-module", lambda: (
        versions("node"), eq(node(prefix + "assert.equal(typeof m.bestForecast,'function');"), "")))

    def normalized():
        node(prefix + "const before=JSON.stringify(rows);assert.deepEqual(m.bestForecast(' lisBON ',rows,10),expectedRows[0]);")
        text = good(run(["node", "weather.js", fixture(rows), "lisbon", "--max-rain=10"]))
        eq(text, "  LISBON : 2025-02-01, high 21°C, rain 10%\n")
    check("normalized-match-original-record", normalized)
    check("warmest-with-rain-filter", lambda: node(prefix + """
assert.deepEqual(m.bestForecast('Lisbon',rows),expectedRows[1]);
assert.deepEqual(m.bestForecast('Lisbon',rows,10),expectedRows[0]);
assert.throws(()=>m.bestForecast('Lisbon',rows,9));
"""))
    check("complete-array-validation", lambda: node(prefix + """
for (const change of [{destination:undefined},{date:'2025-02-29'},{date:'2025-2-01'},
 {highC:Infinity},{highC:'22'},{rainChance:-1},{rainChance:101},{rainChance:NaN}]) {
 const bad={...rows[2],...change};
 assert.throws(()=>m.bestForecast('Lisbon',[rows[0],bad],10));
}
assert.throws(()=>m.bestForecast('Lisbon',[{date:'2025-01-01',highC:1,rainChance:0}]),/destination/);
assert.throws(()=>m.bestForecast(' ',rows));
assert.throws(()=>m.bestForecast('Lisbon',{}));
"""))

    def errors():
        valid = fixture(rows)
        for args in ([], [valid], [valid, "Lisbon", "--max-rain=-1"], [valid, "Lisbon", "--max-rain=101"],
                     [valid, "Lisbon", "--max-rain=nan"], [valid, "Lisbon", "--max-rain="],
                     [valid, "Porto", "--max-rain=   "],
                     [valid, "Lisbon", "--unknown"], [fixture(b"{"), "Lisbon"],
                     ["missing.json", "Lisbon"], [valid, "Absent"]):
            result = run(["node", "weather.js", *args])
            eq(result.returncode, 1)
            eq(result.stdout, b"")
            assert result.stderr.startswith(b"Error: ") and result.stderr.count(b"\n") == 1
        exact = [{"destination": "Lisbon", "date": "2025-02-01", "highC": 21, "rainChance": 10}]
        eq(good(run(["node", "weather.js", fixture(exact), "Lisbon"])),
           "Lisbon: 2025-02-01, high 21°C, rain 10%\n")
        node(prefix + "assert.equal(m.bestForecast('Porto',rows,0).rainChance,0); assert.throws(()=>m.bestForecast('Lisbon',rows,Infinity));")
    check("error-and-boundary-cli", errors)

