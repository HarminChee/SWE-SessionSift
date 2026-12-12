import datetime as dt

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

def text_file(name, text):
    path = WORK / name
    path.write_text(text, encoding="utf-8")
    return name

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

class TestPlanner:
    def test_order_fields_status(self):
        text_file("work.csv", "title,due_date,class,notes\nZebra,2026-03-03,alpha,Café\nAardvark,2026-03-03,beta,\nalpha,2026-03-03,Alpha,\nLater,2026-03-04,math,\nOld,2026-03-01,history,\n")
        result = pretty_json(cli("planner.py", "work.csv", "--today", "2026-03-03"))
        assert [r["title"] for r in result] == ["Old", "alpha", "Zebra", "Aardvark", "Later"]
        assert [r["status"] for r in result] == ["overdue", "due_today", "due_today", "due_today", "upcoming"]
        assert [r["days_until_due"] for r in result] == [-2, 0, 0, 0, 1]
        assert result[2]["notes"] == "Café"
        assert all(list(r) == ["title", "due_date", "class", "notes", "status", "days_until_due"] for r in result)

    def test_blank_rows_numbered(self):
        for tail in ["\n", "Work,2026-03-03, \n", ",2026-03-03,Math\n", "Work,,Math\n"]:
            text_file("bad.csv", "title,due_date,class\n" + tail)
            error = bad(cli("planner.py", "bad.csv"), 2)
            assert "row 2" in error and "must not be blank" in error

    def test_dates_and_headers(self):
        text_file("bad.csv", "title,due_date,class\nWork,2025-02-30,Math\n")
        error = bad(cli("planner.py", "bad.csv"), 2)
        assert "invalid due_date" in error and "2025-02-30" in error
        text_file("bad.csv", "title,due_date\nWork,2025-02-02\n")
        assert "missing required CSV column(s): class" in bad(cli("planner.py", "bad.csv"), 2)
        for today in ["2025-02-30", "20250303", "no"]:
            error = bad(cli("planner.py", "bad.csv", "--today", today), 2, "argument --today:")
            assert "YYYY-MM-DD" in error

    def test_local_date_empty_and_optional_notes(self):
        before = dt.date.today()
        text_file("today.csv", "title,due_date,class\nCafé," + before.isoformat() + ",Art\n")
        result = pretty_json(cli("planner.py", "today.csv"))
        after = dt.date.today()
        assert result[0]["days_until_due"] in {(before - before).days, (before - after).days}
        assert result[0]["notes"] == "" and result[0]["title"] == "Café"
        text_file("empty.csv", "title,due_date,class\n")
        assert good(cli("planner.py", "empty.csv")) == "[]\n"

    def test_csv_quotes_and_io(self):
        text_file("quoted.csv", 'title,due_date,class,notes\r\n"Essay, A",2024-02-29,"Writing","line1\nline2"\r\n')
        value = pretty_json(cli("planner.py", "quoted.csv", "--today", "2024-03-01"))
        assert value[0]["title"] == "Essay, A" and value[0]["notes"] == "line1\nline2"
        (WORK / "nonutf.csv").write_bytes(b"\xff")
        for name in ["missing.csv", "nonutf.csv"]:
            bad(cli("planner.py", name), 2)
        bad(cli("planner.py"), 2, one_line=False)

