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

def command(argv, timeout=230):
    before = time.monotonic()
    result = subprocess.run(argv, cwd=WORK, capture_output=True, timeout=timeout)
    observe({"argv": argv, "exit_code": result.returncode, "elapsed_seconds": time.monotonic() - before,
             "stdout": result.stdout.decode("utf-8", errors="replace"),
             "stderr": result.stderr.decode("utf-8", errors="replace"),
             "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
             "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
    return result

def cli(main, *args):
    return command(["python" if main.endswith(".py") else "node", main, *map(str, args)])

def good(result):
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert result.stderr == b""
    return result.stdout.decode("utf-8")

class TestReimbursement:
    BASE = """const assert=require('node:assert/strict');
const {assessReimbursement}=require('./reimbursement.js');
const vm=require('node:vm');
const f=(...args)=>vm.runInNewContext('__fn(...__args)',
  {__fn:assessReimbursement,__args:args},{timeout:10000});
const r={employeeId:' E1 ',purpose:' Train ',amountCents:100,currency:' usd '};
const p={maxAmountCents:1000,receiptRequiredFromCents:500,allowedCurrencies:[' USD ','eur']};
"""

    def run_js(self, code):
        good(command(["node", "-e", self.BASE + code]))

    def test_outcomes_reasons_order(self):
        self.run_js("""
assert.deepEqual(f(r,p),{employeeId:'E1',purpose:'Train',amountCents:100,currency:'USD',receiptProvided:false,status:'approved',approvedAmountCents:100,reasons:[]});
let x=f({...r,amountCents:1500,currency:'jpy'},p);
assert.equal(x.status,'denied'); assert.equal(x.approvedAmountCents,0);
assert.deepEqual(x.reasons,['UNSUPPORTED_CURRENCY','RECEIPT_REQUIRED','AMOUNT_EXCEEDS_LIMIT']);
x=f({...r,amountCents:1500,receiptProvided:true},p);
assert.equal(x.status,'partial');assert.equal(x.approvedAmountCents,1000);assert.deepEqual(x.reasons,['AMOUNT_EXCEEDS_LIMIT']);
x=f({...r,amountCents:1000,receiptProvided:true},p);assert.equal(x.status,'approved');assert.deepEqual(x.reasons,[]);
""")

    def test_receipt_cutoff_and_presence(self):
        self.run_js("""
assert.equal(f({...r,amountCents:499},p).status,'approved');
assert.equal(f({...r,amountCents:500},p).status,'denied');
assert.deepEqual(f({...r,amountCents:500,receiptProvided:true},p).reasons,[]);
assert.equal(f(r,{...p,receiptRequiredFromCents:0}).status,'denied');
assert.throws(()=>f({...r,receiptProvided:undefined},p),e=>e instanceof TypeError&&e.code==='INVALID_REQUEST');
assert.equal(f(r,p).receiptProvided,false);
""")

    def test_invalid_requests(self):
        self.run_js("""
for(const x of [null,[],1,'x',{}, {...r,employeeId:' '},{...r,purpose:false},
 {...r,currency:'EURO'},{...r,currency:'éur'},{...r,currency:'12A'},
 ...[0,-1,1.1,true,'100',NaN,Infinity,Number.MAX_SAFE_INTEGER+1].map(amountCents=>({...r,amountCents})),
 ...[0,1,null,'yes'].map(receiptProvided=>({...r,receiptProvided}))])
 assert.throws(()=>f(x,p),e=>e instanceof TypeError&&e.code==='INVALID_REQUEST');
""")

    def test_invalid_policies(self):
        self.run_js("""
for(const x of [null,[],1,{}, ...[0,-1,1.1,true,Infinity,Number.MAX_SAFE_INTEGER+1].map(maxAmountCents=>({...p,maxAmountCents})),
 ...[-1,0.5,true,Infinity,Number.MAX_SAFE_INTEGER+1].map(receiptRequiredFromCents=>({...p,receiptRequiredFromCents})),
 ...[[],null,'USD',['USD','bad!'],['USD',1],['USD',' ']].map(allowedCurrencies=>({...p,allowedCurrencies}))])
 assert.throws(()=>f(r,x),e=>e instanceof TypeError&&e.code==='INVALID_REQUEST');
""")

    def test_immutable_quiet_and_exit(self):
        self.run_js("""
const before=JSON.stringify([r,p]);Object.freeze(r);Object.freeze(p.allowedCurrencies);Object.freeze(p);
f(r,p);
assert.equal(JSON.stringify([r,p]),before);
assert.deepEqual(Reflect.ownKeys(f(r,p)).sort(),['employeeId','purpose','amountCents','currency','receiptProvided','status','approvedAmountCents','reasons'].sort());
""")
        assert good(command(["node", "-e", "require('./reimbursement.js')"])) == ""
        assert good(cli("reimbursement.js")) == ""

