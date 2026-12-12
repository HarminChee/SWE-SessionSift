import hashlib

import importlib.util

import json

import os

from pathlib import Path

import subprocess

import time

import unittest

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

def module(name):
    spec = importlib.util.spec_from_file_location("tested_" + name, WORK / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

class TestScopes:
    def test_github_mapping_and_unknowns(self):
        text = "public_repo repo user:email read:org gist unknown"
        expected = ["repository:read", "repository:read-write", "email:read", "organization:read", "gist:read-write", "unknown"]
        assert module("scope_mapper").map_scopes(text) == expected
        text_file("scopes.txt", text)
        assert json.loads(good(cli("scope_mapper.py", "scopes.txt"))) == expected

    def test_google_mapping(self):
        text = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/userinfo.email openid custom"
        expected = ["drive:read", "drive:read-write", "email:read", "identity:read", "custom"]
        assert module("scope_mapper").map_scopes(text, "google") == expected
        text_file("scopes.txt", text)
        assert json.loads(good(cli("scope_mapper.py", "--provider", "google", "scopes.txt"))) == expected

    def test_result_dedup_order(self):
        text = "repo\tunknown\nrepo repository:read-write unknown user:email email:read public_repo"
        expected = ["repository:read-write", "unknown", "email:read", "repository:read"]
        assert module("scope_mapper").map_scopes(text) == expected
        text_file("scopes.txt", text)
        assert json.loads(good(cli("scope_mapper.py", "scopes.txt"))) == expected

    def test_empty_unicode_and_errors(self):
        for content in ["", " \t\n"]:
            text_file("scopes.txt", content)
            assert good(cli("scope_mapper.py", "scopes.txt")) == "[]\n"
            assert module("scope_mapper").map_scopes(content) == []
        with unittest.TestCase().assertRaises(ValueError) as error:
            module("scope_mapper").map_scopes("repo", provider="gitlab")
        assert str(error.exception) == "unsupported provider: gitlab"
        assert "gitlab" in bad(cli("scope_mapper.py", "--provider", "gitlab", "scopes.txt"), 2)
        bad(cli("scope_mapper.py", "missing.txt"), 2)
        (WORK / "nonutf.txt").write_bytes(b"\xff")
        bad(cli("scope_mapper.py", "nonutf.txt"), 2)
        text_file("scopes.txt", "特別 特別")
        assert json.loads(good(cli("scope_mapper.py", "scopes.txt"))) == ["特別"]

