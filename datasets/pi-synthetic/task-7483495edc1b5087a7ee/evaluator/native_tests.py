import copy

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

def json_file(value, name="fixture.json"):
    return text_file(name, json.dumps(value, ensure_ascii=False))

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

class TestContacts:
    def test_grouping_order_and_shape(self):
        data = {"travelers": [
            {"id": "z", "name": "beta", "destination": " Tokyo ", "contacts": []},
            {"id": "b", "name": "ALPHA", "destination": "tokyo", "contacts": []},
            {"id": "a", "name": "alpha", "destination": "TOKYO", "contacts": []},
            {"id": "n", "name": "Café", "destination": " Berlin ", "contacts": []}]}
        result = good(cli("emergency-contacts.js", json_file(data)))
        expected = {"destinations": [
            {"destination": "Berlin", "travelers": [{"id": "n", "name": "Café", "contacts": []}]},
            {"destination": "Tokyo", "travelers": [
                {"id": "a", "name": "alpha", "contacts": []},
                {"id": "b", "name": "ALPHA", "contacts": []},
                {"id": "z", "name": "beta", "contacts": []}]}]}
        assert result == json.dumps(expected, ensure_ascii=False, separators=(",", ":")) + "\n"

    def test_phone_cleanup_priority_dedup(self):
        contacts = [
            {"name": "early", "relationship": "friend", "phone": "+1 (202) 555-0101"},
            {"name": "Kept", "relationship": " PARTNER ", "phone": "1.202.555.0101"},
            {"name": "later", "relationship": "partner", "phone": "+12025550101"},
            {"name": "Z", "relationship": "parent", "phone": "1234567"},
            {"name": "a", "relationship": "parent", "phone": "+1234568"},
            {"name": "s", "relationship": "sibling", "phone": "1234569"},
            {"name": "f", "relationship": "friend", "phone": "1234570"},
            {"name": "o", "relationship": "other", "phone": "1234571"}]
        data = {"travelers": [{"id": "x", "name": "X", "destination": "D", "contacts": contacts}]}
        result = json.loads(good(cli("emergency-contacts.js", json_file(data))))
        actual = result["destinations"][0]["travelers"][0]["contacts"]
        assert [x["name"] for x in actual] == ["Kept", "a", "Z", "s", "f", "o"]
        assert actual[0] == {"name": "Kept", "relationship": "partner", "phone": "12025550101"}

    def test_phone_boundaries_and_exact_error(self):
        base = {"id": "x", "name": "X", "destination": "D", "contacts": [{"name": "A", "relationship": "friend", "phone": "1234567"}]}
        for phone in ["+123456789012345", "1234567"]:
            data = copy.deepcopy(base)
            data["contacts"][0]["phone"] = phone
            good(cli("emergency-contacts.js", json_file({"travelers": [data]})))
        for phone in ["123", "1234567890123456", "++1234567", "12+34567", "abcdefg"]:
            data = copy.deepcopy(base)
            data["contacts"].append({"name": "B", "relationship": "parent", "phone": phone})
            error = bad(cli("emergency-contacts.js", json_file({"travelers": [data]})), 1)
            assert error == "Error: travelers[0].contacts[1].phone: expected 7 to 15 digits with an optional leading +\n"

    def test_structural_validation(self):
        invalid = [None, [], {}, {"travelers": None}, {"travelers": [None]}]
        base = {"id": "x", "name": "X", "destination": "D", "contacts": []}
        for field in ["id", "name", "destination"]:
            for value in [" ", None, 3]:
                invalid.append({"travelers": [{**base, field: value}]})
        invalid += [{"travelers": [{**base, "contacts": None}]},
                    {"travelers": [{**base, "contacts": [{"name": "N", "relationship": "boss", "phone": "1234567"}]}]}]
        for data in invalid:
            bad(cli("emergency-contacts.js", json_file(data)), 1, "Error:")

    def test_empty_and_io_protocol(self):
        assert good(cli("emergency-contacts.js", json_file({"travelers": []}))) == '{"destinations":[]}\n'
        for args in [[], ["a", "b"], ["--help"]]:
            assert bad(cli("emergency-contacts.js", *args), 1) == "Error: usage: node emergency-contacts.js <input.json>\n"
        text_file("broken.json", "{")
        bad(cli("emergency-contacts.js", "broken.json"), 1, "Error: invalid JSON:")
        bad(cli("emergency-contacts.js", "missing.json"), 1, "Error:")

