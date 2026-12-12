import hashlib

import json

import os

from pathlib import Path

import subprocess

import traceback

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

COUNTER = 0

def eq(actual, expected):
    assert actual == expected, (actual, expected)

def check(name, fn):
    try:
        fn()
        RESULTS.append({"id": name, "passed": True})
    except Exception:
        RESULTS.append({"id": name, "passed": False, "error": traceback.format_exc()[-6000:]})

def run(argv, timeout=12):
    result = subprocess.run(argv, capture_output=True, cwd=WORK, timeout=timeout)
    OBSERVATIONS.append({"argv": argv, "cwd": str(WORK), "exit_code": result.returncode,
                         "stdout": result.stdout.decode(), "stderr": result.stderr.decode(),
                         "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
                         "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
    return result

def good(result):
    eq(result.returncode, 0)
    eq(result.stderr, b"")
    return result.stdout.decode()

def node(code):
    return good(run(["node", "-e", "const assert=require('node:assert/strict');\n" + code]))

def fixture(data, suffix=".json"):
    global COUNTER
    COUNTER += 1
    path = WORK / f"fixture-{COUNTER}{suffix}"
    if not isinstance(data, bytes):
        data = json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(data)
    return path.name

def versions(*tools):
    for name in tools:
        output = good(run([name, "--version"]))
        assert output.strip()
        OBSERVATIONS.append({"named_cli": name, "version": output.strip(), "actual_native_invocation": True})
        if name == "python":
            assert output.startswith("Python 3.12.")
        if name == "pytest":
            assert "9.1.1" in output

def report():
    rows = [
        {"id": "old", "area": "Roof", "inspectedAt": "2025-01-01", "status": "fail", "findings": ["old"]},
        {"id": "new", "area": "Roof", "inspectedAt": "2025-02-01", "status": "pass", "findings": ["done"]},
        {"id": "first", "area": "Kitchen", "inspectedAt": "2025-01-09", "status": "attention", "findings": ["a", "b"]},
        {"id": "hall", "area": "Hall", "inspectedAt": "2025-02-02", "status": "fail", "findings": ["bad"]},
        {"id": "last", "area": "Kitchen", "inspectedAt": "2025-01-09", "status": "fail", "findings": ["late"]},
    ]
    data = {"property": "  House ", "inspections": rows}
    prefix = "const {assembleInspectionReport:f}=require('./report'); const input=" + json.dumps(data) + ";\n"
    check("exact-export-silent-import", lambda: (
        versions("node"), eq(node("assert.equal(typeof require('./report').assembleInspectionReport,'function');"), "")))
    check("exact-sections-summary", lambda: node(prefix + """
const r=f(input);assert.deepEqual(Object.keys(r).sort(),['property','sections','summary']);
assert.equal(r.property,'  House ');
assert.deepEqual(r.summary,{total:3,pass:1,attention:0,fail:2,findings:3});
assert.deepEqual(r.sections.map(x=>[x.status,x.label]),[['fail','Failed checks'],['attention','Needs attention'],['pass','Passed checks']]);
for(const s of r.sections)assert.deepEqual(Object.keys(s).sort(),['inspections','label','status']);
"""))
    check("dedup-latest-tie-sort", lambda: node(prefix + """
const before=JSON.stringify(input);const r=f(input);
assert.deepEqual(r.sections[0].inspections.map(x=>x.id),['hall','last']);
assert.deepEqual(r.sections[2].inspections.map(x=>x.id),['new']);

const t=f({property:'P',inspections:[
 {id:'a',area:'Z',inspectedAt:'2025-01-01',status:'fail'},
 {id:'z',area:'A',inspectedAt:'2025-01-01',status:'fail'}]});
assert.deepEqual(t.sections[0].inspections.map(x=>x.area),['A','Z']);
"""))
    check("preserve-empty-untrimmed-values", lambda: node(prefix + """
const r=f({property:' ',inspections:[{id:'',area:'',inspectedAt:'2024-02-29',status:'pass',findings:['','  ']}]});
assert.equal(r.property,' ');assert.deepEqual(r.sections[2].inspections[0],
 {id:'',area:'',inspectedAt:'2024-02-29',status:'pass',findings:['','  ']});
assert.deepEqual(f({property:'X',inspections:[]}).summary,{total:0,pass:0,attention:0,fail:0,findings:0});
"""))

    def invalid():
        node(prefix + """
for(const [change,pattern] of [[{inspectedAt:'2025-02-29'},/inspectedAt must be/],
 [{inspectedAt:' 2025-01-01'},/inspectedAt must be/],[{status:'PASS'},/status must be/],
 [{findings:null},/findings must be/],[{findings:[1]},/findings must be/]]) {
 assert.throws(()=>f({property:'P',inspections:[{...input.inspections[0],...change}]}),pattern);
}
assert.throws(()=>f({property:'',inspections:[]}),/property must be/);
assert.throws(()=>f({property:'P',inspections:{}}),/inspections must be an array/);
""")
        for value in (b"{", {}, {"property": "", "inspections": []}, {"property": "P", "inspections": {}}):
            output = WORK / f"must-not-exist-{COUNTER}.json"
            result = run(["node", "report.js", fixture(value), str(output)])
            eq(result.returncode, 1)
            eq(result.stdout, b"")
            assert b"Error:" in result.stderr and not output.exists()
        result = run(["node", "report.js"])
        eq((result.returncode, result.stdout, result.stderr),
           (1, b"", b"Error: Usage: node report.js <input.json> <output.json>\n"))
        output = WORK / "exact-output-location.data"
        eq(good(run(["node", "report.js", fixture(data), str(output)])), "")
        raw = output.read_bytes()
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n") and b'\n  "property"' in raw
        eq(json.loads(raw)["summary"], {"total": 3, "pass": 1, "attention": 0, "fail": 2, "findings": 3})
    check("invalid-schema-and-atomic-cli", invalid)

