"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
const entry = path.resolve("batch_records.js");
const directory = path.resolve("submitted-test-work");
fs.mkdirSync(directory, {recursive: true});
let sequence = 0;
const staleStates = [false, true];

function invoke(value, stale, raw = false) {
  const stem = path.join(directory, String(++sequence));
  const input = stem + "-input.json";
  const output = stem + "-output.json";
  fs.writeFileSync(input, raw ? value : JSON.stringify(value));
  if (stale) fs.writeFileSync(output, "stale bytes to remove on failure\n");
  const result = spawnSync(process.execPath, [entry, input, output], {
    encoding: "utf8", timeout: 10000,
  });
  assert.equal(result.error, undefined);
  assert.equal(result.signal, null);
  return {result, output};
}

function valid(value) {
  const {result, output} = invoke(value, true);
  assert.equal(result.status, 0);
  assert.equal(result.stderr, "");
  const text = fs.readFileSync(output, "utf8");
  assert(text.endsWith("\n"));
  const parsed = JSON.parse(text);
  assert(text.split("\n").some(line => /^  "[^"]+":/.test(line)));
  return parsed;
}

function invalid(value, raw = false) {
  for (const stale of staleStates) {
    const {result, output} = invoke(value, stale, raw);
    assert.notEqual(result.status, 0);
    assert(/^Error:\s*\S/m.test(result.stderr + "\n" + result.stdout));
    assert.equal(fs.existsSync(output), false);
  }
}

const row = {date: "arbitrary nonempty date", jars: 4, sealed_jars: 3, temperature_f: 212};
const input = {recipe: "  Synthetic record recipe  ", expected_jars: 20, batches: [row]};
try {
  const rows = [
    row,
    {...row, jars: 0, sealed_jars: 0, temperature_f: -10},
    {...row, jars: 2, sealed_jars: 2, notes: {a: [null, false, 7]}},
    {...row, jars: 2, sealed_jars: 2, temperature_f: 211.999,
      custom: ["retained"], batch_number: 99, status: "old"},
  ];
  const summary = valid({...input, expected_jars: 6, batches: rows, ignored: "top-level extra"});
  assert.deepEqual(Object.keys(summary).sort(), [
    "recipe", "expected_jars", "batch_count", "total_jars", "total_sealed_jars",
    "unsealed_jars", "shortfall_jars", "batches",
  ].sort());
  assert.equal(summary.recipe, input.recipe);
  assert.deepEqual([summary.batch_count, summary.total_jars, summary.total_sealed_jars,
    summary.unsealed_jars, summary.shortfall_jars], [4, 8, 7, 1, 0]);
  assert.deepEqual(summary.batches, rows.map((batch, index) => ({
    ...batch, batch_number: index + 1,
    status: ["needs_attention", "empty", "complete", "needs_attention"][index],
  })));
  assert.deepEqual(valid({...input, batches: []}), {
    recipe: input.recipe, expected_jars: 20, batch_count: 0, total_jars: 0,
    total_sealed_jars: 0, unsealed_jars: 0, shortfall_jars: 20, batches: [],
  });
  for (const notes of [null, false, 0, "", ["n"], {nested: {value: true}}]) {
    assert.deepEqual(valid({...input, batches: [{...row, notes}]}).batches[0].notes, notes);
  }
  const bad = [null, [], {...input, recipe: " \t\n"}, {...input, expected_jars: 1.5},
    {...input, expected_jars: -1}, {...input, batches: {}}];
  for (const [field, values] of Object.entries({
    date: [" \t", null, false], jars: [-1, 1.5, "2", true, null],
    sealed_jars: [-1, 0.5, "2", false, null, 5],
    temperature_f: [null, "212", true],
  })) {
    for (const value of values) bad.push({...input, batches: [{...row, [field]: value}]});
  }
  const alias = {...row, sealed: 3};
  delete alias.sealed_jars;
  bad.push({...input, batches: [alias]});
  for (const value of bad) invalid(value);
  invalid("{", true);
  invalid(JSON.stringify(input).replace('"temperature_f":212', '"temperature_f":1e309'), true);
  const integerSpellings = '{"recipe":"synthetic","expected_jars":2.0,"batches":[' +
    '{"date":"x","jars":2.0,"sealed_jars":2.0,"temperature_f":212}]}';
  const {result, output} = invoke(integerSpellings, false, true);
  assert.equal(result.status, 0);
  assert.equal(result.stderr, "");
  assert.equal(JSON.parse(fs.readFileSync(output, "utf8")).batches[0].status, "complete");
} finally {
  fs.rmSync(directory, {recursive: true, force: true});
}
