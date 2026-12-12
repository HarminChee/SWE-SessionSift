import hashlib

import json

import os

from pathlib import Path

import subprocess

import traceback

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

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

def versions(*tools):
    for name in tools:
        output = good(run([name, "--version"]))
        assert output.strip()
        OBSERVATIONS.append({"named_cli": name, "version": output.strip(), "actual_native_invocation": True})
        if name == "python":
            assert output.startswith("Python 3.12.")
        if name == "pytest":
            assert "9.1.1" in output

def clock():
    prefix = """const m=require('./world-clock');
const assertOrder=(value, expected)=>{
  assert.equal(typeof value, "number");
  if (expected===0) assert.ok(value===0);
  else assert.equal(Math.sign(value), expected);
};
const requiredFormat=(instant, zone)=>{
  const value=m.formatInZone(instant, zone);
  assert.ok(value!==null && typeof value==="object" && !Array.isArray(value));
  return {local:value.local, zone:value.zone, offset:value.offset};
};
"""

    check("exact-exports-and-silent-require", lambda: (
        versions("node"), eq(node(prefix + "assert.deepEqual(Reflect.ownKeys(m).sort(),['compareInstants','compareLocalClocks','differenceInSeconds','formatInZone']);"), "")))
    check("instant-and-fraction-order", lambda: node(prefix + """
assertOrder(m.compareInstants('2025-01-01T00:00:00Z','2025-01-01T01:00:00+01:00'),0);
assertOrder(m.compareInstants('2025-01-01T00:00:00.1Z','2025-01-01T00:00:00.100Z'),0);
assert.equal(m.differenceInSeconds('2025-01-01T00:00:01.001Z','2025-01-01T00:00:00.000Z'),1.001);
assert.equal(m.differenceInSeconds('2025-01-01T00:00:00Z','2025-01-01T00:00:02.03Z'),-2.03);
assertOrder(m.compareInstants('2024-02-29T23:59:59.999Z','2024-03-01T00:00:00Z'),-1);
assertOrder(m.compareInstants('2025-01-01T00:00:00.12-01:30','2025-01-01T01:30:00.120Z'),0);
"""))
    check("iana-formats-dst", lambda: node(prefix + """
assert.deepEqual(requiredFormat('2025-01-01T00:00:00Z','America/New_York'),
 {local:'2024-12-31T19:00:00',zone:'America/New_York',offset:'-05:00'});
assert.deepEqual(requiredFormat('2025-07-01T12:00:00.123Z','America/New_York'),
 {local:'2025-07-01T08:00:00',zone:'America/New_York',offset:'-04:00'});
assert.deepEqual(requiredFormat('2025-01-01T00:00:00Z','Asia/Kolkata'),
 {local:'2025-01-01T05:30:00',zone:'Asia/Kolkata',offset:'+05:30'});
"""))
    check("local-vs-instant", lambda: node(prefix + """
assertOrder(m.compareInstants('2025-01-01T04:00:00Z','2024-12-31T23:30:00Z'),1);
assertOrder(m.compareLocalClocks('2025-01-01T04:00:00Z','America/New_York','2024-12-31T23:30:00Z','UTC'),-1);
assertOrder(m.compareLocalClocks('2025-11-02T05:30:00Z','America/New_York','2025-11-02T06:30:00Z','America/New_York'),0);
assertOrder(m.compareLocalClocks('2025-01-01T00:00:00.123Z','UTC','2025-01-01T00:00:00.122Z','UTC'),1);
"""))
    check("timestamp-validation-all-functions", lambda: node(prefix + """
const valid='2025-01-01T00:00:00Z';
for (const bad of [null,4,'','2025-02-29T00:00:00Z','2025-01-01t00:00:00Z','2025-01-01T00:00:00z',
 '2025-01-01T00:00:00','2025-01-01T24:00:00Z','2025-01-01T00:00:00.1234Z',
 '999999-01-01T00:00:00Z','2025-01-01T00:00:00+25:00',' '+valid,valid+' ']) {
 for (const fn of [()=>m.compareInstants(bad,valid),()=>m.compareInstants(valid,bad),
 ()=>m.differenceInSeconds(bad,valid),()=>m.differenceInSeconds(valid,bad),
 ()=>m.formatInZone(bad,'UTC'),()=>m.compareLocalClocks(bad,'UTC',valid,'UTC'),
 ()=>m.compareLocalClocks(valid,'UTC',bad,'UTC')]) assert.throws(fn,TypeError);
}
"""))
    check("timezone-errors-and-negative-zero", lambda: node(prefix + """
const valid='2025-01-01T00:00:00Z';
for (const zone of ['Not/A_Real_Zone',' America/New_York ','',null]) {
 assert.throws(()=>m.formatInZone(valid,zone),RangeError);
 assert.throws(()=>m.compareLocalClocks(valid,zone,valid,'UTC'),RangeError);
 assert.throws(()=>m.compareLocalClocks(valid,'UTC',valid,zone),RangeError);
}
assert.equal(Object.is(m.differenceInSeconds(valid,valid),-0),false);
"""))

