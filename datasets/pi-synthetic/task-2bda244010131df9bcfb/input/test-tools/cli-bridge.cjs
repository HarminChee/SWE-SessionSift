"use strict";

// Public test transport: synchronous CLI calls are executed by the isolated supervisor.
const fs = require("node:fs");
const childProcess = require("node:child_process");
const {syncBuiltinESMExports} = require("node:module");
let sequence = 0;
let pending = "";
const pause = new Int32Array(new SharedArrayBuffer(4));

function exchange(request) {
  const id = ++sequence;
  fs.writeSync(3, JSON.stringify({id, ...request}) + "\n");
  while (!pending.includes("\n")) {
    const buffer = Buffer.alloc(65536);
    try {
      const count = fs.readSync(3, buffer, 0, buffer.length, null);
      if (!count) throw new Error("The isolated test supervisor closed its transport");
      pending += buffer.toString("utf8", 0, count);
    } catch (error) {
      if (!["EAGAIN", "EWOULDBLOCK"].includes(error.code)) throw error;
      Atomics.wait(pause, 0, 0, 5);
    }
  }
  const split = pending.indexOf("\n");
  const response = JSON.parse(pending.slice(0, split));
  pending = pending.slice(split + 1);
  if (response.id !== id) throw new Error("Test transport response identity mismatch");
  if (response.protocol_error) throw new Error(response.protocol_error);
  return response;
}

childProcess.spawnSync = function spawnSync(file, args, options = {}) {
  if (!Array.isArray(args)) {
    options = args || {};
    args = [];
  }
  const response = exchange({
    file, args,
    options: {
      cwd: options.cwd === undefined ? process.cwd() : String(options.cwd),
      timeout: options.timeout, encoding: options.encoding, shell: options.shell,
      input_supplied: options.input !== undefined,
    },
  });
  const decode = text => options.encoding && options.encoding !== "buffer" ?
    Buffer.from(text, "base64").toString(options.encoding) : Buffer.from(text, "base64");
  const stdout = decode(response.stdout_base64);
  const stderr = decode(response.stderr_base64);
  const result = {
    pid: response.pid, status: response.status, signal: response.signal,
    stdout, stderr, output: [null, stdout, stderr],
  };
  if (response.error) result.error = Object.assign(new Error(response.error.message), response.error);
  return result;
};

childProcess.execFileSync = function execFileSync(file, args, options = {}) {
  if (!Array.isArray(args)) {
    options = args || {};
    args = [];
  }
  const result = childProcess.spawnSync(file, args, options);
  if (result.error) throw result.error;
  if (result.status !== 0 || result.signal) {
    throw Object.assign(new Error("The requested CLI failed"), result);
  }
  return result.stdout;
};

syncBuiltinESMExports();
