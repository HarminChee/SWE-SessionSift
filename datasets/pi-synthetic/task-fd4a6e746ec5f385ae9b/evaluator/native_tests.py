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

class TestWorkload:
    def test_public_api_shape_weighted_rates_and_exact_text(self):
        node_check("workload-main", r"""
const m = require('./workload-digest.js');
assert.deepEqual(Reflect.ownKeys(m).sort(), ['buildDigest','formatDigest']);
const tasks = [{name:' Done ',project:' Alpha ',minutes:1,done:true,extra:3},
               {name:'Pending Alpha',project:'Alpha',minutes:2,done:false},
               {name:'Beta task',project:'Beta',minutes:1,done:false}];
const original = JSON.stringify(tasks);
const d = m.buildDigest(tasks, '2025-07-04');
assert.deepEqual(d,{date:'2025-07-04',totalMinutes:4,completedMinutes:1,completionRate:25,
 projects:[{name:'Alpha',totalMinutes:3,completedMinutes:1,completionRate:33.3},
           {name:'Beta',totalMinutes:1,completedMinutes:0,completionRate:0}],
 longestTask:{name:'Pending Alpha',project:'Alpha',minutes:2}});
assert.equal(m.formatDigest(d), 'Workload digest: 2025-07-04\nTotal: 4 minutes; completed: 1 (25.0%)\nProjects:\n- Alpha: 3 minutes; completed: 1 (33.3%)\n- Beta: 1 minutes; completed: 0 (0.0%)\nLongest task: Pending Alpha [Alpha] (2 minutes)');

""")

    def test_empty_zero_time_ties_and_trimmed_exact_groups(self):
        node_check("workload-boundaries", r"""
const {buildDigest,formatDigest} = require('./workload-digest.js');
assert.equal(formatDigest(buildDigest([], '2025-07-04')), 'Workload digest: 2025-07-04\nTotal: 0 minutes; completed: 0 (0.0%)\nProjects:\n(none)\nLongest task: (none)');
const d = buildDigest([{name:'first',project:' A ',minutes:0,done:true},{name:'second',project:'a',minutes:0,done:false}], '2024-02-29');
assert.equal(d.projects.length, 2); assert.equal(d.completionRate,0);
assert.equal(d.longestTask.name,'first');
const e=buildDigest([{name:'first',project:'B',minutes:3,done:false},{name:'second',project:'A',minutes:3,done:true}], '2024-02-29');
assert.equal(e.longestTask.name,'first'); assert.deepEqual(e.projects.map(x=>x.name),['A','B']);
assert.equal(e.completionRate,50);
""")

    def test_all_record_errors_through_require(self):
        node_check("workload-invalid", r"""
const {buildDigest} = require('./workload-digest.js');
const base={name:'N',project:'P',minutes:1,done:true};
for (const tasks of [null,{},'x',1]) assert.throws(()=>buildDigest(tasks,'2025-01-01'),e=>e instanceof TypeError && e.message==='tasks must be an array');
const invalid=[null,[],1,'x',{},new Date()];
for(const [field,values] of Object.entries({name:[' ',null,1],project:[' ',null,1],minutes:[-1,NaN,Infinity,-Infinity,'1',true],done:[0,'true',null,undefined]}))
 for(const value of values) invalid.push({...base,[field]:value});
for(const record of invalid) assert.throws(()=>buildDigest([record],'2025-01-01'),e=>e instanceof TypeError&&e.message.includes('tasks[0]'));
assert.equal(buildDigest([{...base,additional:'allowed'}],'2025-01-01').totalMinutes,1);
""")

    def test_real_calendar_dates_and_date_error_prefix(self):
        node_check("workload-dates", r"""
const {buildDigest} = require('./workload-digest.js');
for (const date of ['2026-13-45','2025-02-29','1900-02-29','2025-00-01','2025-01-00','2025-04-31','25-01-01',null,1])
 assert.throws(()=>buildDigest([],date),e=>e instanceof TypeError&&e.message.startsWith('date '));
for(const date of ['2024-02-29','2000-02-29','0096-02-29']) assert.equal(buildDigest([],date).date,date);
""")

