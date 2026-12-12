import base64

import hashlib

import json

import os

from pathlib import Path

import subprocess

WORK = Path(os.environ["CASE_WORK"])

def observe(row):
    row["test"] = os.environ.get("PYTEST_CURRENT_TEST", "")
    with (WORK / "observations.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")

def command(argv, input_bytes=None, timeout=30, env=None):
    result = subprocess.run(argv, cwd=WORK, input=input_bytes, capture_output=True,
                            timeout=timeout, env=env)
    observe({"argv": argv, "exit_code": result.returncode,
             "stdin_b64": None if input_bytes is None else base64.b64encode(input_bytes).decode(),
             "stdout": result.stdout.decode("utf-8", errors="replace"),
             "stderr": result.stderr.decode("utf-8", errors="replace"),
             "stdout_b64": base64.b64encode(result.stdout).decode(),
             "stderr_b64": base64.b64encode(result.stderr).decode(),
             "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
             "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
    return result

def text_file(name, value):
    (WORK / name).write_text(value, encoding="utf-8")
    return name

def cli(main, *args, input_bytes=None):
    return command(["python" if main.endswith(".py") else "node", main, *map(str, args)],
                   input_bytes=input_bytes)

def good(result):
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert result.stderr == b""
    return result.stdout.decode("utf-8")

def bad(result, code, includes=None):
    assert result.returncode == code
    assert result.stdout == b""
    value = result.stderr.decode("utf-8")
    assert value.startswith("Error:") and value.endswith("\n")
    assert "Traceback" not in value and "\n    at " not in value
    if includes:
        assert includes in value, value
    return value

def pretty_json(result):
    text = good(result)
    value = json.loads(text)
    assert text == json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    return value

class TestInsect:
    def test_csv_quotes_reordered_headers_and_stdin(self):
        data = 'length_mm,name,id\r\n12,"Bee, ""large""",2\r\n20,Moth,A\r\n12,Ant,1\r\n2,Tiny,X\r\n'
        path = text_file("insects.csv", data)
        expected = {"threshold_mm": 10, "matches": [
            {"id": "A", "name": "Moth", "length_mm": 20},
            {"id": "1", "name": "Ant", "length_mm": 12},
            {"id": "2", "name": 'Bee, "large"', "length_mm": 12}], "excluded_count": 1}
        assert pretty_json(cli("insect-finder.js", path)) == expected
        assert pretty_json(cli("insect-finder.js", "-", input_bytes=data.encode())) == expected
        assert pretty_json(cli("insect-finder.js", path, "--min-mm", "100")) == {"threshold_mm": 100, "matches": [], "excluded_count": 4}

    def test_text_output_exact_cutoff_and_fraction(self):
        path = text_file("insects.csv", "id,name,length_mm\nB,Bee,12\nA,Ant,12\nC,Moth,12.3456\nD,Small,1\n")
        assert good(cli("insect-finder.js", path, "--min-mm", "12.0", "--format", "text")) == (
            "Threshold: 12 mm\nFound: 3\nID | Name | Length (mm)\nC | Moth | 12.3456\nA | Ant | 12\nB | Bee | 12\nExcluded: 1\n")
        assert len(pretty_json(cli("insect-finder.js", path, "--min-mm", "0"))["matches"]) == 4

    def test_exact_help_and_argument_failures(self):
        assert good(cli("insect-finder.js", "--help")) == (
            "Usage: node insect-finder.js <input.csv|-> [--min-mm NUMBER] [--format json|text]\n\n"
            "Find insects whose body length is at least a threshold (default: 10 mm).\n")
        cases = [([], "Missing input CSV path"), (["--unknown"], "Unknown option"),
                 (["-h"], "Unknown option"), (["-m", "1"], "Unknown option"),
                 (["-f", "json"], "Unknown option"), (["--min-mm"], "--min-mm requires a value"),
                 (["--min-mm", "--format", "json"], "--min-mm requires a value"),
                 (["x", "--format", "xml"], "Unsupported format")]
        for args, message in cases:
            bad(cli("insect-finder.js", *args), 1, message)
        bad(cli("insect-finder.js", "x", "--help"), 1)
        for value in ["-1", "nan", "Infinity", "-Infinity", "1e999", "abc", ""]:
            bad(cli("insect-finder.js", "x", "--min-mm", value), 1, "Invalid --min-mm value")

    def test_strict_csv_headers_and_malformed_quotes(self):
        for header in ["id,name", "id,name,length_mm,extra", "id,id,length_mm",
                       "ID,name,length_mm", " id,name,length_mm", "id;name;length_mm"]:
            bad(cli("insect-finder.js", text_file("invalid.csv", header + "\nA,Ant,12\n")), 1,
                "exactly id, name, and length_mm")
        for row in ['A,"unfinished,12', 'A,"closed"junk,12', 'A,ba"re,12', "A,Ant"]:
            bad(cli("insect-finder.js", text_file("invalid.csv", "id,name,length_mm\n" + row)), 1)

    def test_each_record_validated_duplicates_and_decimal_lengths(self):
        cases = [(" ,Ant,12", "ID must not be blank"), ("A, ,12", "name must not be blank"),
                 ("A,Ant,12\nA,Bee,11", "Duplicate ID"), (",,", "ID must not be blank")]
        for row, message in cases:
            bad(cli("insect-finder.js", text_file("invalid.csv", "id,name,length_mm\n" + row)), 1, message)
        for length in ["-1", "NaN", "Infinity", "-Infinity", "1e999", "12mm", "1cm", "0x12", ""]:
            bad(cli("insect-finder.js", text_file("invalid.csv", "id,name,length_mm\nOK,Valid,15\nA,Ant," + length)), 1,
                "Invalid length_mm")
        value = pretty_json(cli("insect-finder.js", text_file("valid.csv", "id,name,length_mm\n\nA,Ant,1.2e1\n")))
        assert value["matches"][0]["length_mm"] == 12

