import hashlib

import json

import os

from pathlib import Path

import subprocess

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

def breadcrumbs():
    def run(value):
        jf("route.json", value)
        return cli("route.json")

    def shape():
        rows = [{"from": "A", "to": "B", "distanceKm": 1.25}, {"from": "B", "to": "C", "distanceKm": 2.5}]
        expected = {"totalKm": 3.75, "breadcrumbs": [{"from": "A", "to": "B", "legKm": 1.25, "cumulativeKm": 1.25},
                                                     {"from": "B", "to": "C", "legKm": 2.5, "cumulativeKm": 3.75}]}
        eq(success(run(rows)), json.dumps(expected, indent=2) + "\n")
        eq(json.loads(success(run([]))), {"totalKm": 0, "breadcrumbs": []})
    check("cli-shape-order-and-empty", shape)

    def rounding():
        rows = [{"from": "A", "to": "B", "distanceKm": 1.005}, {"from": "B", "to": "C", "distanceKm": 2.005},
                {"from": "C", "to": "D", "distanceKm": 0}]
        got = json.loads(success(run(rows)))
        eq(got["totalKm"], 3.01)
        eq([r["legKm"] for r in got["breadcrumbs"]], [1.01, 2.01, 0])
        eq([r["cumulativeKm"] for r in got["breadcrumbs"]], [1.01, 3.01, 3.01])
        for value, expected in [(1.1549999999999998, 1.15), (.005, .01), (.004999, 0), (1e21, 1e21)]:
            eq(json.loads(success(run([{"from": "A", "to": "B", "distanceKm": value}])))["totalKm"], expected)
    check("half-up-and-unrounded-cumulative", rounding)

    def schemas():
        for value in [None, 1, "x", []]:
            error(run([value]), 1, exact="Error: legs[0] must be an object")
        for key in ["from", "to"]:
            for value in ["", " ", None, 2]:
                row = {"from": "A", "to": "B", "distanceKm": 1, key: value}
                error(run([row]), 1, exact="Error: legs[0] must contain non-empty string from and to fields")
        for value in [-1, "1", True, None, float("inf")]:
            if value == float("inf"):
                file("route.json", '[{"from":"A","to":"B","distanceKm":1e400}]')
                p = cli("route.json")
            else:
                p = run([{"from": "A", "to": "B", "distanceKm": value}])
            error(p, 1, exact="Error: legs[0].distanceKm must be a non-negative finite number")
    check("exact-schema-errors", schemas)

    def continuity():
        error(run([{"from": "A", "to": "B", "distanceKm": 1}, {"from": "C", "to": "D", "distanceKm": 2}]), 1,
              exact="Error: legs[1].from must equal the previous leg's to")
        error(run([{"from": "A", "to": "B", "distanceKm": 1e308}, {"from": "B", "to": "C", "distanceKm": 1e308}]), 1,
              exact="Error: cumulative distance is not finite")
    check("continuity-and-overflow", continuity)

    def files():
        for args in [(), ("route.json", "second.json")]:
            error(cli(*args), 1, exact="Usage: node breadcrumbs.js <route.json>")
        error(cli("missing.json"), 1, exact="Error: could not read route file")
        file("broken.json", "{")
        error(cli("broken.json"), 1, exact="Error: route must be valid JSON")
        error(run({}), 1, exact="Error: route must be a JSON array")
    check("exact-usage-and-file-errors", files)

