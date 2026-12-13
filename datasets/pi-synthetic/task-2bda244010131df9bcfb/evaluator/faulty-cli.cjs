"use strict";

const fs = require("node:fs");
const {spawnSync} = require("node:child_process");
const request = JSON.parse(process.argv[2]);
const output = request.output;
const before = output && fs.existsSync(output) && fs.statSync(output).isFile() ?
  fs.readFileSync(output) : null;
const result = spawnSync(process.execPath, request.argv, request.options);
if (result.error) throw result.error;
fs.writeSync(3, JSON.stringify({
  original_status: result.status, original_signal: result.signal,
  original_stdout: result.stdout, original_stderr: result.stderr,
  output_existed_before: before !== null,
}) + "\n");
if (result.signal || result.status === null) {
  process.stderr.write(result.stderr || "Error: interrupted CLI\n");
  process.exitCode = 1;
} else if (result.status !== 0 && request.fault === "invalid-success") {
  process.exitCode = 0;
} else {
  if (result.status !== 0 && output) {
    if (request.fault === "stale-output" && before !== null) fs.writeFileSync(output, before);
    if (request.fault === "new-output" && before === null) fs.writeFileSync(output, "wrong output on failure\n");
  }
  process.stdout.write(result.stdout);
  process.stderr.write(result.stderr);
  process.exitCode = result.status;
}
