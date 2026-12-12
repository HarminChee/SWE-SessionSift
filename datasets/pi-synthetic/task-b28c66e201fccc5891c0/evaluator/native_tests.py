import hashlib

import json

import os

from pathlib import Path

import subprocess

import time

WORK = Path(os.environ["CASE_WORK"])

OBSERVATIONS = WORK / "observations.jsonl"

def observe(row):
    row["test"] = os.environ.get("PYTEST_CURRENT_TEST", "")
    with OBSERVATIONS.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")

def command(argv, timeout=10):
    before = time.monotonic()
    result = subprocess.run(argv, cwd=WORK, capture_output=True, timeout=timeout)
    observe({"argv": argv, "exit_code": result.returncode, "elapsed_seconds": time.monotonic() - before,
             "stdout": result.stdout.decode("utf-8", errors="replace"),
             "stderr": result.stderr.decode("utf-8", errors="replace"),
             "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
             "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
    return result

def cli(main, *args):
    return command(["python" if main.endswith(".py") else "node", main, *map(str, args)])

def good(result):
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert result.stderr == b""
    return result.stdout.decode("utf-8")

def bad(result, code=None, prefix=None, one_line=True):
    assert result.returncode != 0
    if code is not None:
        assert result.returncode == code
    assert result.stdout == b""
    text = result.stderr.decode("utf-8")
    assert text and "Traceback" not in text and "\n    at " not in text
    if prefix is not None:
        assert text.startswith(prefix), text
    if one_line:
        assert len(text.splitlines()) == 1, text
    return text

def pretty_json(result):
    text = good(result)
    value = json.loads(text)
    assert text == json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    return value

class TestBedding:
    BASE = ["--width-cm", "100", "--length-cm", "200", "--thickness-cm", "20"]
    USAGE = "Usage: node bedding-calculator.js --width-cm <number> --length-cm <number> --thickness-cm <number> [--ease-percent <number>] [--output json|text]\n"

    def test_formula_text_and_json(self):
        assert good(cli("bedding-calculator.js", *self.BASE)) == "Fitted sheet: 150 x 250 cm\nFlat sheet: 110 x 210 cm\n"
        value = pretty_json(cli("bedding-calculator.js", *self.BASE, "--output", "json"))
        assert value == {"fittedSheet": {"widthCm": 150, "lengthCm": 250}, "flatSheet": {"widthCm": 110, "lengthCm": 210}}
        assert list(value) == ["fittedSheet", "flatSheet"]
        assert all(list(v) == ["widthCm", "lengthCm"] for v in value.values())
        for ease in [0, 100, 2.5]:
            value = json.loads(good(cli("bedding-calculator.js", *self.BASE, "--ease-percent", ease, "--output", "json")))
            assert value["fittedSheet"]["widthCm"] == 140 + 2 * ease
            assert value["flatSheet"]["lengthCm"] == 200 + 2 * ease

    def test_hundredth_rounding(self):
        args = ["--width-cm", "1.005", "--length-cm", "2.345", "--thickness-cm", "1", "--ease-percent", "0", "--output", "json"]
        value = pretty_json(cli("bedding-calculator.js", *args))
        assert value == {"fittedSheet": {"widthCm": 3.01, "lengthCm": 4.35}, "flatSheet": {"widthCm": 1.01, "lengthCm": 2.35}}

    def test_help_and_repeated_options(self):
        assert good(cli("bedding-calculator.js", "--help")) == self.USAGE
        for args in [["--help", "extra"], ["-h"], [*self.BASE, "extra"]]:
            bad(cli("bedding-calculator.js", *args), 2, "Error:")
        for flag, value in [("--width-cm", "1"), ("--length-cm", "1"), ("--thickness-cm", "1")]:
            bad(cli("bedding-calculator.js", *self.BASE, flag, value), 2, "Error:")
        for flag, value in [("--ease-percent", "5"), ("--output", "json")]:
            bad(cli("bedding-calculator.js", *self.BASE, flag, value, flag, value), 2, "Error:")

    def test_numeric_validation_and_required_arguments(self):
        for key in ["--width-cm", "--length-cm", "--thickness-cm"]:
            for raw in ["0", "-1", "NaN", "Infinity", "0x10", "x"]:
                args = self.BASE.copy()
                args[args.index(key) + 1] = raw
                bad(cli("bedding-calculator.js", *args), 2, "Error:")
        for ease in ["-1", "101", "NaN", "Infinity"]:
            bad(cli("bedding-calculator.js", *self.BASE, "--ease-percent", ease), 2, "Error:")
        for args in [[], self.BASE[:-2], [*self.BASE, "--output", "yaml"], [*self.BASE, "--unknown", "1"]]:
            bad(cli("bedding-calculator.js", *args), 2, "Error:")

