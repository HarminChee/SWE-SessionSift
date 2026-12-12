"use strict";
const fs = require("node:fs");
const crypto = require("node:crypto");
const {spawnSync} = require("node:child_process");
const assert = require("node:assert/strict");
const hash = data => crypto.createHash("sha256").update(data).digest("hex");
let ordinal = 0;
const trace = row => fs.appendFileSync(".execution-trace.jsonl", JSON.stringify(row) + "\n");
function fixture(value, suffix = ".json") {
  const name = "fixture-" + (++ordinal) + suffix;
  fs.writeFileSync(name, typeof value === "string" || Buffer.isBuffer(value) ? value : JSON.stringify(value));
  return name;
}
function run(args) {
  const r = spawnSync(process.execPath, args, {encoding: "utf8", timeout: 5000});
  if (r.error) throw r.error;
  trace({argv: ["node", ...args], cwd: process.cwd(), exit_code: r.status,
    stdout: r.stdout, stderr: r.stderr, stdout_sha256: hash(r.stdout), stderr_sha256: hash(r.stderr)});
  return r;
}
function capture(name) {
  const data = fs.readFileSync(name);
  trace({artifact: name, bytes: data.length, sha256: hash(data), content: data.toString("utf8")});
  return data.toString("utf8");
}
function clean(r) {assert.equal(r.status, 0, r.stderr); assert.equal(r.stderr, ""); return r;}
function fail(r, code) {assert.equal(r.stdout, ""); if (code !== undefined) assert.equal(r.status, code); else assert.notEqual(r.status, 0); return r;}
module.exports = {fs, assert, fixture, run, capture, clean, fail};
