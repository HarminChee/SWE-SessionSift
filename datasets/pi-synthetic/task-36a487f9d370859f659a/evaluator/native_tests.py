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

class TestCopyright:
    def test_exact_unicode_notice_order_and_file_output(self):
        source = {"title": "Café 水", "author": "Zoë", "year": 2026,
                  "contributors": [{"name": "甲", "role": "Editor"}, {"name": "Ö", "role": "Design"}]}
        path = json_file(source)
        expected = "Copyright © 2026 Zoë. All rights reserved.\nTitle: Café 水\nContributors:\n- 甲 — Editor\n- Ö — Design\n"
        assert good(cli("copyright.py", path)) == expected
        assert good(cli("copyright.py", path, "--output", "notice.txt")) == ""
        assert (WORK / "notice.txt").read_bytes() == expected.encode()

    def test_year_boundaries_and_empty_contributors(self):
        for year in [1, 9999, 2024.0]:
            value = {"title": "T", "author": "A", "year": year, "contributors": []}
            assert good(cli("copyright.py", json_file(value))) == f"Copyright © {int(year)} A. All rights reserved.\nTitle: T\n"
        for year in [0, 10000, -1, True, 2.5, "2024", None]:
            bad(cli("copyright.py", json_file({"title": "T", "author": "A", "year": year})), 2)

    def test_field_and_contributor_validation(self):
        base = {"title": "T", "author": "A", "year": 2026}
        invalid = [None, [], {}, {"title": "T"}, {**base, "contributors": None},
                   {**base, "contributors": [None]}, {**base, "contributors": [{"name": "N"}]}]
        for field in ["title", "author"]:
            for value in ["", " ", None, 2, False]:
                invalid.append({**base, field: value})
        for field in ["name", "role"]:
            for value in ["", None, 2]:
                invalid.append({**base, "contributors": [{**{"name": "N", "role": "R"}, field: value}]})
        for value in invalid:
            bad(cli("copyright.py", json_file(value)), 2)

    def test_every_text_field_rejects_cr_lf(self):
        for char in ["\r", "\n"]:
            for field in ["title", "author", "name", "role"]:
                value = {"title": "T", "author": "A", "year": 2026,
                         "contributors": [{"name": "N", "role": "R"}]}
                target = value if field in ["title", "author"] else value["contributors"][0]
                target[field] += char + "injected"
                bad(cli("copyright.py", json_file(value)), 2)

    def test_read_write_and_argument_errors(self):
        (WORK / "bad-utf8.json").write_bytes(b"\xff")
        for path in ["absent.json", "bad-utf8.json", text_file("malformed.json", "{")]:
            bad(cli("copyright.py", path), 2)
        bad(cli("copyright.py"), 2)
        path = json_file({"title": "T", "author": "A", "year": 2026})
        bad(cli("copyright.py", path, "--output", "missing-parent/notice.txt"), 2)

