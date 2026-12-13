"""Run the requested Node CLI and parse its actual SVG with the standard XML parser."""

import base64
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


EVALUATOR = Path("/evaluator")
ENTRY = Path("/submission/strike-map.js")
SPEC = json.loads((EVALUATOR / "check-spec.json").read_bytes())
NAMESPACE = "http://www.w3.org/2000/svg"
USAGE = "Usage: node strike-map.js input.json output.svg"
observed = {}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def raw_record(raw):
    record = {"bytes": len(raw), "sha256": sha(raw), "base64": base64.b64encode(raw).decode()}
    try:
        record["text"] = raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    return record


def invoke(row, state="absent"):
    key = row["id"] + "-" + state
    if key in observed:
        return observed[key]
    directory = Path(key)
    directory.mkdir()
    directory = directory.resolve()
    input_path = directory / "input.json"
    output_path = directory / "output.svg"
    if row["input_kind"] == "directory":
        input_path.mkdir()
    elif row["input_kind"] == "file":
        raw = (EVALUATOR / row["fixture"]).read_bytes()
        expect(sha(raw) == row["fixture_sha256"], "A frozen input fixture changed")
        expect(len(raw) == row["fixture_bytes"], "A frozen input fixture size changed")
        input_path.write_bytes(raw)
    else:
        expect(row["input_kind"] == "missing", "Unsupported input fixture kind")
    original = b"\x00existing output must remain unchanged\r\n\xff"
    before = None
    if state == "existing":
        output_path.write_bytes(original)
        info = output_path.stat()
        before = {"content": raw_record(original), "mtime_ns": info.st_mtime_ns, "inode": info.st_ino}
    arguments = [str(input_path) if arg == "{input}" else str(output_path) if arg == "{output}" else arg
                 for arg in row["argv"]]
    argv = [
        "node", "--no-warnings", "--experimental-permission",
        "--allow-fs-read=/submission", "--allow-fs-read=" + str(directory),
        "--allow-fs-write=" + str(directory), str(ENTRY), *arguments,
    ]
    environment = {**os.environ, "HOME": str(directory), "TMPDIR": str(directory),
                   "TEMP": str(directory), "TMP": str(directory), "NODE_OPTIONS": ""}
    timed_out = False
    try:
        process = subprocess.run(argv, cwd=directory, env=environment, capture_output=True, timeout=10)
        code, stdout, stderr = process.returncode, process.stdout, process.stderr
    except subprocess.TimeoutExpired as error:
        timed_out = True
        code, stdout, stderr = None, error.stdout or b"", error.stderr or b""
    after = None
    if output_path.is_file():
        info = output_path.stat()
        expect(info.st_size <= 1024 * 1024, "The SVG exceeded the bounded capture size")
        after = {"content": raw_record(output_path.read_bytes()), "mtime_ns": info.st_mtime_ns,
                 "inode": info.st_ino}
    result = {
        "case": row["id"], "output_state": state, "argv": argv, "cwd": str(directory),
        "exit_code": code, "timed_out": timed_out, "stdout": raw_record(stdout),
        "stderr": raw_record(stderr), "before": before, "after": after,
        "output_exists": output_path.exists(),
    }
    observed[key] = result
    return result


def successful(row):
    result = invoke(row)
    expect(not result["timed_out"] and result["exit_code"] == 0, "The valid CLI invocation did not succeed")
    expect(result["after"] is not None, "The requested SVG output file was not created")
    raw = base64.b64decode(result["after"]["content"]["base64"])
    root = ET.fromstring(raw)
    expect(root.tag == "{" + NAMESPACE + "}svg", "The root must be a namespaced SVG")
    source = json.loads((EVALUATOR / row["fixture"]).read_bytes())
    return result, root, source["strikes"]


def numeric(value):
    return Fraction(Decimal(str(value)))


def rounded(value):
    quotient, remainder = divmod(value.numerator * 100, value.denominator)
    cents = quotient + (1 if remainder * 2 >= value.denominator else 0)
    return Fraction(cents, 100)


def hundredths(value, target):
    expect(isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+\.[0-9]{2}", value) is not None,
           "Geometry and opacity require exactly two decimal digits")
    expect(Fraction(Decimal(value)) == rounded(target), "Incorrect mathematical half-up result")


def paint(value):
    expect(isinstance(value, str), "The required fill color is absent")
    value = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))
    match = re.fullmatch(r"rgb\(\s*([0-9]+)\s*,\s*([0-9]+)\s*,\s*([0-9]+)\s*\)", value, re.I)
    if match:
        return tuple(int(part) for part in match.groups())
    raise AssertionError("The required solid color could not be established")


def property_value(element, name, parents, inherited=False):
    current = element
    while current is not None:
        declarations = {}
        for part in current.attrib.get("style", "").split(";"):
            if ":" in part:
                key, value = part.split(":", 1)
                declarations[key.strip().lower()] = value.strip()
        if name in declarations:
            return declarations[name]
        if name in current.attrib:
            return current.attrib[name]
        if not inherited:
            return None
        current = parents.get(current)
    return None


def circle_geometry(root, strikes):
    circles = list(root.iter("{" + NAMESPACE + "}circle"))
    expect(len(circles) == len(strikes), "One and only one circle is required per strike")
    parents = {child: parent for parent in root.iter() for child in parent}
    for circle, strike in zip(circles, strikes, strict=True):
        intensity = numeric(strike.get("intensity", 30))
        wanted = {
            "cx": (numeric(strike["longitude"]) + 180) / 360 * 1000,
            "cy": (90 - numeric(strike["latitude"])) / 180 * 600,
            "r": 4 + intensity / 20,
            "opacity": Fraction(35, 100) + intensity / 200,
        }
        for name, target in wanted.items():
            hundredths(property_value(circle, name, parents), target)
        expected_color = (77, 166, 255) if intensity < 25 else (242, 208, 36) if intensity < 50 else (255, 87, 51)
        expect(paint(property_value(circle, "fill", parents, inherited=True)) == expected_color,
               "Incorrect source-specified color threshold or color")


def text_of(element):
    return "".join(element.itertext())


def dimensions(value, wanted):
    expect(isinstance(value, str), "The root dimensions are missing")
    match = re.fullmatch(r"([+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))(?:px)?", value.strip())
    expect(match is not None and Decimal(match[1]) == wanted, "The SVG must be 1000 by 600")


def structure(root, strikes):
    expect(all(isinstance(node.tag, str) and node.tag.startswith("{" + NAMESPACE + "}")
               for node in root.iter()), "Every SVG element must use the SVG namespace")
    dimensions(root.get("width"), 1000)
    dimensions(root.get("height"), 600)
    titles = root.findall("{" + NAMESPACE + "}title")
    descriptions = root.findall("{" + NAMESPACE + "}desc")
    expect(len(titles) == 1 and text_of(titles[0]) == "Lightning strike map", "The exact accessible title is missing")
    expect(len(descriptions) == 1 and text_of(descriptions[0]) == f"Strike count: {len(strikes)}",
           "The exact count description is missing or has extra text")
    all_circles = list(root.iter("{" + NAMESPACE + "}circle"))
    direct = root.findall("{" + NAMESPACE + "}circle")
    expect(len(direct) == len(all_circles) == len(strikes), "Strike circles must be direct root children")
    for index, (circle, strike) in enumerate(zip(direct, strikes, strict=True)):
        position = circle.get("data-index")
        expect(isinstance(position, str) and re.fullmatch(r"[+]?[0-9]+", position) is not None
               and int(position) == index, "data-index must preserve the zero-based input position")
        actual = circle.get("data-intensity")
        expect(isinstance(actual, str) and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?", actual) is not None,
               "data-intensity needs an ordinary unpadded decimal string, not scientific or two-decimal formatting")
        expect(numeric(actual) == numeric(strike.get("intensity", 30)), "The used intensity metadata changed")
    parents = {child: parent for parent in root.iter() for child in parent}
    marked = [node for node in root.iter() if "data-legend-color" in node.attrib]
    expect(Counter(node.get("data-legend-color") for node in marked) == Counter(("low", "medium", "high")),
           "The legend needs exactly the three named color boxes")
    colors = {"low": (77, 166, 255), "medium": (242, 208, 36), "high": (255, 87, 51)}
    for box in marked:
        expect(box.tag == "{" + NAMESPACE + "}rect", "Each legend color box must be a rectangle")
        expect(paint(property_value(box, "fill", parents, inherited=True)) == colors[box.get("data-legend-color")],
               "A legend box has the wrong fill")
    labels = [text_of(node) for node in root.iter("{" + NAMESPACE + "}text")]
    for label in ("Low", "Medium", "High"):
        expect(labels.count(label) == 1, "Each exact legend label must occur once")


def preserves(result):
    if result["output_state"] == "absent":
        expect(not result["output_exists"], "A rejected input created an output file")
    else:
        expect(result["after"] == result["before"], "A rejected input touched or replaced the existing output")


def failure(row):
    results = []
    for state in ("existing", "absent"):
        result = invoke(row, state)
        expect(not result["timed_out"] and result["exit_code"] not in (0, None),
               "Invalid input must be rejected with a nonzero exit")
        streams = [base64.b64decode(result[key]["base64"]).decode("utf-8") for key in ("stdout", "stderr")]
        diagnostic = [stream for stream in streams if stream]
        expect(diagnostic and all(stream.startswith("Error:") for stream in diagnostic),
               "Input-error diagnostics must begin with Error:")
        preserves(result)
        results.append(result)
    return results


def bad_usage(row):
    result = invoke(row)
    expect(not result["timed_out"] and result["exit_code"] == 1, "Bad arguments must exit with code one")
    stdout = base64.b64decode(result["stdout"]["base64"]).decode("utf-8")
    stderr = base64.b64decode(result["stderr"]["base64"]).decode("utf-8")
    streams = [stream for stream in (stdout, stderr) if stream]
    expect(len(streams) == 1 and streams[0] in (USAGE, USAGE + "\n", USAGE + "\r\n"),
           "Bad arguments must emit only the exact single usage line")
    preserves(result)
    return result


def main():
    if os.getuid() != 65534 or sys.version.split()[0] != SPEC["python_version"]:
        raise RuntimeError("The frozen non-root Python runtime is unavailable")
    version = subprocess.run(["node", "--version"], capture_output=True, check=True)
    expect(version.stdout.decode().strip() == SPEC["node_version"], "The frozen Node runtime changed")
    ids = [row["id"] for row in SPEC["cases"]]
    expect(len(ids) == len(set(ids)), "Duplicate fixture identity")
    expect(all(row["checks"] and set(row["checks"]) <= set(SPEC["check_ids"]) for row in SPEC["cases"]),
           "A fixture has an invalid check association")
    os.chdir("/dev/shm")
    Path("strike-svg-work").mkdir()
    os.chdir("strike-svg-work")
    checks = []
    for identity in SPEC["check_ids"]:
        rows = [row for row in SPEC["cases"] if identity in row["checks"]]
        expect(bool(rows), "A declared check has no native cases")
        evidence = []
        current = None
        try:
            expect(ENTRY.is_file(), "The requested strike-map.js entry point is absent")
            for row in rows:
                current = row
                if row["expected"] == "error":
                    evidence.extend(failure(row))
                elif row["expected"] == "usage":
                    evidence.append(bad_usage(row))
                else:
                    result, root, strikes = successful(row)
                    if identity in ("strike-projection-radius-opacity-colors", "strike-half-up-and-two-decimal-output"):
                        circle_geometry(root, strikes)
                    elif identity == "strike-accessibility-namespace-direct-circles":
                        structure(root, strikes)
                        circle_geometry(root, strikes)
                    elif identity == "strike-empty-input":
                        expect(strikes == [], "The empty-state fixture is not empty")
                        structure(root, strikes)
                        labels = [text_of(node) for node in root.iter("{" + NAMESPACE + "}text")]
                        expect("No strike data" in labels, "The required empty-state text is missing")
                    else:
                        raise AssertionError("Unknown successful check")
                    evidence.append(result)
            checks.append({"id": identity, "passed": True,
                           "reason": json.dumps({"actual_cases": evidence, "parser": "stdlib xml.etree.ElementTree",
                                                 "rounding_oracle": "decimal Fraction, integer half-up"})})
        except (AssertionError, ValueError, ET.ParseError, KeyError, TypeError) as error:
            failed = [value for key, value in observed.items() if current and key.startswith(current["id"] + "-")]
            checks.append({"id": identity, "passed": False,
                           "reason": json.dumps({"case": current["id"] if current else None,
                                                 "error": str(error), "completed_cases": evidence,
                                                 "failed_observations": failed})})
    print(json.dumps({"schema": "sessionsift.native-checks/v1", "checks": checks}))
    return 0 if all(row["passed"] for row in checks) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print("Native evaluator infrastructure failure: " + str(error), file=sys.stderr)
        raise SystemExit(2)
