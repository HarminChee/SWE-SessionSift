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

def pretty_json(result):
    text = good(result)
    value = json.loads(text)
    assert text.endswith("\n")
    lines = text.strip().splitlines()
    assert len(lines) > 1 and any(line[:1].isspace() for line in lines[1:])
    return value

class TestExercise:
    MESSAGES = {
        "light": "This set is light; add a little load if it feels easy.",
        "moderate": "This set is in a moderate range; focus on controlled form.",
        "heavy": "This set is heavy; prioritize control and recovery."}

    def test_boundaries_volume_keys_and_order(self):
        data = {"exercise": " Squat ", "bodyWeightKg": 80, "unused": 1, "sets": [
            {"reps": 2, "weightKg": w, "extra": "ignored"} for w in [0, 39.99, 40, 80, 80.01]]}
        value = pretty_json(cli("exercise-feedback.js", json_file(data)))
        assert all(name in value for name in ["exercise", "bodyWeightKg", "totalVolumeKg", "sets", "overallFeedback"])
        assert value["bodyWeightKg"] == data["bodyWeightKg"]
        assert value["exercise"] == "Squat" and value["totalVolumeKg"] == 480
        assert [r["intensity"] for r in value["sets"]] == ["light", "light", "moderate", "moderate", "heavy"]
        for index, row in enumerate(value["sets"], 1):
            assert all(name in row for name in ["setNumber", "reps", "weightKg", "intensity", "message"])
            assert row["reps"] == data["sets"][index - 1]["reps"]
            assert row["weightKg"] == data["sets"][index - 1]["weightKg"]
            assert row["setNumber"] == index and row["message"] == self.MESSAGES[row["intensity"]]

    def test_overall_messages_and_rounding(self):
        for weights, expected in [
            ([0, 1], "Light session - try a little more load when you are ready."),
            ([40, 1], "Balanced session - keep building consistency."),
            ([81, 1], "Great effort - prioritize controlled form and recovery.")]:
            data = {"exercise": "E", "bodyWeightKg": 80, "sets": [{"reps": 1, "weightKg": w} for w in weights]}
            assert pretty_json(cli("exercise-feedback.js", json_file(data)))["overallFeedback"] == expected
        data = {"exercise": "E", "bodyWeightKg": 80, "sets": [{"reps": 3, "weightKg": 1.234}]}
        assert pretty_json(cli("exercise-feedback.js", json_file(data)))["totalVolumeKg"] == 3.7

    def test_field_ranges_and_exact_wording(self):
        base = {"exercise": "E", "bodyWeightKg": 80, "sets": [{"reps": 2, "weightKg": 1}]}
        for value in ["", " ", None, 3, "x" * 81]:
            assert "exercise must be a non-empty string" in bad(cli("exercise-feedback.js", json_file({**base, "exercise": value})), prefix="Error:")
        for value in [0, -1, 301, None, True, "80"]:
            assert "bodyWeightKg must be a number greater than 0 and at most 300" in bad(cli("exercise-feedback.js", json_file({**base, "bodyWeightKg": value})), prefix="Error:")
        for value in [[], None, base["sets"] * 21]:
            assert "sets must contain between 1 and 20 entries" in bad(cli("exercise-feedback.js", json_file({**base, "sets": value})), prefix="Error:")
        for value in [0, -1, 101, 0.5, True, "2"]:
            assert "sets[0].reps must be an integer from 1 to 100" in bad(cli("exercise-feedback.js", json_file({**base, "sets": [{"reps": value, "weightKg": 1}]})), prefix="Error:")
        for value in [-1, 1001, None, True, "2"]:
            assert "sets[0].weightKg must be a number from 0 to 1000" in bad(cli("exercise-feedback.js", json_file({**base, "sets": [{"reps": 2, "weightKg": value}]})), prefix="Error:")
        good(cli("exercise-feedback.js", json_file({"exercise": "x" * 80, "bodyWeightKg": 300, "sets": [{"reps": 100, "weightKg": 1000}] * 20})))

    def test_argument_file_json_errors(self):
        for args in [[], ["one", "two"]]:
            bad(cli("exercise-feedback.js", *args), prefix="Error: usage:")
        for name in ["missing.json", "missing\nfile.json"]:
            bad(cli("exercise-feedback.js", name), prefix="Error: cannot read input file:")
        text_file("broken.json", "{")
        bad(cli("exercise-feedback.js", "broken.json"), prefix="Error: invalid JSON:")

