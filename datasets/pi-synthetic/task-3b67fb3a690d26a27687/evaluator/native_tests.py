import base64

import copy

import hashlib

import importlib.util

import json

import os

from pathlib import Path

import subprocess

import sys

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

def json_file(value, name="fixture.json"):
    return text_file(name, json.dumps(value, ensure_ascii=False))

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

def module(name):
    key = "tested_" + name
    spec = importlib.util.spec_from_file_location(key, WORK / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    sys.modules[key] = value
    spec.loader.exec_module(value)
    return value

class TestChecklist:
    def test_exact_markdown_defaults_and_record_count(self):
        data = {"trip_name": " Café 水 ", "nights": 2, "items": [
            {"name": " zed ", "category": " food ", "quantity": 5, "packed": True},
            {"name": " Apples ", "category": " food "}, {"name": " Tent "}]}
        expected = "# Café 水\n\n- Nights: 2\n- Packed: 1/3 items\n\n## food\n- [ ] Apples (1)\n- [x] zed (5)\n\n## Other\n- [ ] Tent (1)\n"
        assert good(cli("checklist.py", json_file(data))) == expected

    def test_public_api_normalizes_without_sorting_or_mutation(self):
        m = module("checklist")
        data = {"trip_name": " Trip ", "nights": 1, "items": [
            {"name": " Zebra ", "category": " B "}, {"name": " alpha ", "category": " A "}]}
        path = WORK / json_file(data)
        normalized = m.load_checklist(path)
        assert normalized == {"trip_name": "Trip", "nights": 1, "items": [
            {"name": "Zebra", "category": "B", "quantity": 1, "packed": False},
            {"name": "alpha", "category": "A", "quantity": 1, "packed": False}]}
        before = copy.deepcopy(normalized)
        rendered = m.render_markdown(normalized)
        assert normalized == before and rendered.index("## A") < rendered.index("## B")
        assert m.main([]) == 2

    def test_invalid_shapes_fields_and_explicit_nulls(self):
        base = {"trip_name": "T", "nights": 1, "items": [{"name": "N"}]}
        invalid = [[], None, {}, {**base, "items": []}, {**base, "items": [None]}]
        for field, values in {"trip_name": [" ", None, 1], "nights": [0, -1, True, 1.5, None]}.items():
            invalid.extend({**base, field: value} for value in values)
        for field, values in {"name": [None, "", 1], "category": [None, "", " "],
                              "quantity": [None, 0, True, 1.5], "packed": [None, 0, "false"]}.items():
            invalid.extend({**base, "items": [{"name": "N", field: value}]} for value in values)
        for value in invalid:
            bad(cli("checklist.py", json_file(value)), 2)

    def test_exact_arg_message_and_read_errors(self):
        for args in [[], ["a", "b"]]:
            result = cli("checklist.py", *args)
            bad(result, 2)
            assert result.stderr == b"Error: expected exactly one JSON input file.\n"
        (WORK / "bad-utf8.json").write_bytes(b"\xff")
        for path in ["absent.json", "bad-utf8.json", text_file("bad.json", "{")]:
            bad(cli("checklist.py", path), 2)

