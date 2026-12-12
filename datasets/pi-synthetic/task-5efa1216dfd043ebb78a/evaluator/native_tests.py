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

def good(result):
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert result.stderr == b""
    return result.stdout.decode("utf-8")

def node_check(name, code):
    path = text_file("native-check-" + name + ".cjs",
                     "'use strict';\nconst assert = require('node:assert/strict');\n" + code)
    good(command(["node", path]))

class TestPolicy:
    def test_scoped_api_trimming_status_and_idempotence(self):
        node_check("policy-scopes", r"""
const m = require('./policy-acknowledgment-tracker');
assert.equal(typeof m.PolicyAcknowledgmentTracker,'function');
let calls=0;
const t=new m.PolicyAcknowledgmentTracker({now:()=>{calls++;return new Date('2026-01-01T00:00:00Z')}});
assert.deepEqual(t.status(' p ',' u '),{policyId:'p',userId:'u',acknowledged:false,acknowledgedAt:null});
const first=t.acknowledge(' p ',' u ',{source:'first'});
assert.deepEqual(first,{policyId:'p',userId:'u',acknowledgedAt:'2026-01-01T00:00:00.000Z',metadata:{source:'first'}});
assert.deepEqual(t.acknowledge('p','u',{source:'later'}),first);assert.equal(calls,1);
assert.deepEqual(t.status('p','u'),{policyId:'p',userId:'u',acknowledged:true,acknowledgedAt:first.acknowledgedAt});
assert.equal(t.status('p','other').acknowledged,false);
t.acknowledge('p','other');
t.forget(' p ',' u ');assert.equal(t.status('p','u').acknowledged,false);t.forget('p','u');
assert.equal(t.status('p','other').acknowledged,true);assert.deepEqual(t.acknowledgements('u'),[]);
assert.equal(t.acknowledgements('other').length,1);
t.acknowledge('keep','other');t.forget('p','other');
assert.equal(t.status('keep','other').acknowledged,true);
assert.equal(t.status('p','other').acknowledged,false);
""")

    def test_shallow_plain_metadata_and_return_isolation(self):
        node_check("policy-metadata", r"""
const {PolicyAcknowledgmentTracker:T}=require('./policy-acknowledgment-tracker');
const t=new T({now:()=>new Date(0)}), nested={n:1}, metadata={a:1,nested};
const result=t.acknowledge('p','u',metadata);
metadata.a=2; result.metadata.a=3; nested.n=9;
assert.equal(t.acknowledgements('u')[0].metadata.a,1);
assert.equal(t.acknowledgements('u')[0].metadata.nested,nested);
assert.equal(t.acknowledgements('u')[0].metadata.nested.n,9);
for(const value of [null,[],1,'x',new Date(),Object.create({x:1})])
 assert.throws(()=>t.acknowledge('new','u',value),TypeError);
assert.deepEqual(t.acknowledge('default','u').metadata,{});
""")

    def test_fresh_process_bad_clock_stores_nothing(self):
        node_check("policy-clock", r"""
const modulePath=require.resolve('./policy-acknowledgment-tracker');
const {PolicyAcknowledgmentTracker:T}=require(modulePath);
assert.equal(T,require('./policy-acknowledgment-tracker').PolicyAcknowledgmentTracker);
for(const value of ['not a date',new Date(NaN),1,null]){
 const t=new T({now:()=>value});
 assert.throws(()=>t.acknowledge('p','u'),TypeError);
 assert.deepEqual(t.acknowledgements('u'),[]);
 assert.equal(t.status('p','u').acknowledged,false);
 assert.deepEqual(t.outstanding('u',['p']),['p']);
}
let n=0;const t=new T({now:()=>{n++;if(n>1)throw Error('must not read twice');return new Date(0)}});
t.acknowledge('p','u');t.acknowledge('p','u');assert.equal(n,1);
""")

    def test_ids_outstanding_required_array_and_first_occurrence(self):
        node_check("policy-invalid", r"""
const {PolicyAcknowledgmentTracker:T}=require('./policy-acknowledgment-tracker');
const t=new T({now:()=>new Date(0)});t.acknowledge('B','u');
assert.deepEqual(t.outstanding(' u ',[' A ','B','A','C',' B ','C']),['A','C']);
assert.deepEqual(t.outstanding('other',['B']),['B']);
for(const ids of [undefined,null,'A',{}]) assert.throws(()=>t.outstanding('u',ids),TypeError);
for(const id of ['', ' ', null, 1, false]){
 for(const run of [()=>t.acknowledge(id,'u'),()=>t.acknowledge('p',id),()=>t.status(id,'u'),
 ()=>t.status('p',id),()=>t.outstanding(id,[]),()=>t.outstanding('u',[id]),()=>t.acknowledgements(id),
 ()=>t.forget(id,'u'),()=>t.forget('p',id)]) assert.throws(run,TypeError);
}
""")

