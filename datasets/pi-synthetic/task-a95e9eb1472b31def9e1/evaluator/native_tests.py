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

def error(proc, code, message=None, exact=None, one_line=False):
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

def hazel():
    m = module("hazel_dormancy")
    text = "date,species,status,count,unused\n 2024-02-29 , Hazel , AcTiVe , 2 ,z\n2024-03-01,Hazel,dormant,3,x\n2024-01-01,hazel,unknown,0,y\n,,,,\n"
    expected = [{"date": "2024-02-29", "species": "Hazel", "status": "active", "count": 2},
                {"date": "2024-03-01", "species": "Hazel", "status": "dormant", "count": 3},
                {"date": "2024-01-01", "species": "hazel", "status": "unknown", "count": 0}]
    file("good.csv", text)
    summary = {"by_species": {"Hazel": 5, "hazel": 0}, "by_status": {"active": 2, "dormant": 3, "unknown": 0}, "total": 5}
    bad = [("date,species,count\n2024-01-01,hazel,1\n", "missing required column"),
           ("date,species,status,count\n2024-02-30,hazel,active,1\n", None),
           ("date,species,status,count\n2024-01-01, ,active,1\n", None),
           ("date,species,status,count\n2024-01-01,hazel,sideways,1\n", None)]
    bad += [("date,species,status,count\n2024-01-01,hazel,active," + n + "\n", None)
            for n in ["-1", "1.5", "1e2", "+2", "1_000", "１２"]]

    def cleaned():
        got = m.load_logs("good.csv")
        eq(got, expected)
        assert all(type(r["count"]) is int and len(r) == 4 for r in got)
        OBSERVATIONS.append({"api": "load_logs", "actual": got})
    check("load-and-clean", cleaned)

    def summary_empty():
        eq(m.summarize_logs(expected), summary)
        eq(list(m.summarize_logs(expected)["by_status"]), ["active", "dormant", "unknown"])
        eq(m.summarize_logs([]), {"by_species": {}, "by_status": {"active": 0, "dormant": 0, "unknown": 0}, "total": 0})
        file("empty.csv", "date,species,status,count\n,,,,\n\n")
        eq(m.load_logs("empty.csv"), [])
    check("summary-and-empty", summary_empty)

    def bad_api():
        for i, (content, message) in enumerate(bad):
            name = file(f"bad{i}.csv", content)
            raises(lambda: m.load_logs(name), message=message, exact_type=True)
    check("invalid-api-values", bad_api)

    def cli_good_bad():
        text = success(cli("good.csv"))
        assert text.endswith("\n"), "JSON output must end with a newline"
        def ordered_object(pairs):
            keys = [key for key, value in pairs]
            eq(keys, sorted(keys))
            eq(len(keys), len(set(keys)))
            return dict(pairs)
        eq(json.loads(text, object_pairs_hook=ordered_object), summary)
        eq(json.loads(success(cli("empty.csv")))["total"], 0)
        for i, (content, message) in enumerate(bad):
            file(f"bad{i}.csv", content)
            p = cli(f"bad{i}.csv")
            error(p, 2, message or "error:")
            assert p.stderr.startswith(b"error:")
        error(cli("missing.csv"), 2, "error:")
    check("cli-success-and-data-errors", cli_good_bad)

    def malformed():
        file("broken.csv", 'date,species,status,count\n2024-01-01,hazel,active,"2\n')
        error(cli("broken.csv"), 2, "error:")
        file("invalid-utf8.csv", b"date,species,status,count\n\xff")
        error(cli("invalid-utf8.csv"), 2, "error:")
    check("malformed-csv-and-utf8", malformed)
    check("cli-usage", lambda: [error(cli(*args), 2, "usage:") for args in [(), ("good.csv", "extra")]])

