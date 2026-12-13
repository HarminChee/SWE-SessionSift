"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, "check-spec.json"), "utf8"));
if (process.platform !== "linux" || process.getuid() !== 65534 || process.version !== spec.node_version) {
  console.error("The bound non-root Node runtime is unavailable.");
  process.exit(2);
}

const entry = "/submission/wristband-assign.js";
const present = fs.statSync(entry, {throwIfNoEntry: false})?.isFile();
const identifiers = spec.cases.map(row => row.id);
if (new Set(identifiers).size !== identifiers.length ||
    new Set(spec.check_ids).size !== spec.check_ids.length ||
    spec.cases.some(row => !row.checks.length || row.checks.some(id => !spec.check_ids.includes(id))) ||
    spec.check_ids.some(id => !spec.cases.some(row => row.checks.includes(id)))) {
  console.error("The complete native check plan is invalid.");
  process.exit(2);
}

const observed = new Map();
function invoke(row) {
  if (observed.has(row.id)) return observed.get(row.id);
  const filename = path.join(__dirname, "fixtures", row.file);
  const argv = row.argv.map(value => value === "{input}" ? filename : value);
  const child = spawnSync(process.execPath, [
    "--no-warnings", "--experimental-permission",
    "--allow-fs-read=/submission", "--allow-fs-read=" + filename,
    entry, ...argv,
  ], {
    cwd: "/submission", encoding: "utf8", timeout: 10000, maxBuffer: 1024 * 1024,
    env: {...process.env, HOME: "/submission", TMPDIR: "/submission", NODE_OPTIONS: ""},
  });
  if (child.error && !["ETIMEDOUT", "ENOBUFS"].includes(child.error.code)) {
    console.error(JSON.stringify({case: row.id, infrastructure_error: String(child.error)}));
    process.exit(2);
  }
  const result = {
    exit: child.status, signal: child.signal, error: child.error?.code ?? null,
    stdout: child.stdout ?? "", stderr: child.stderr ?? "",
  };
  observed.set(row.id, result);
  return result;
}

function plainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function assertSuccess(row, result) {
  assert.equal(result.error, null, "The CLI did not complete within its bounded invocation");
  assert.equal(result.signal, null);
  assert.equal(result.exit, 0, "Valid input must succeed");
  assert.equal(result.stderr, "", "Successful stderr must be empty");
  const output = JSON.parse(result.stdout);
  assert(plainObject(output), "Output must be one JSON object");
  assert.deepEqual(Object.keys(output).sort(), ["assignments"]);
  assert(Array.isArray(output.assignments));
  const input = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", row.file), "utf8"));
  const expected = input.attendees.map((person, position) => ({
    name: person.name.trim(), ticketType: person.ticketType, position,
  }));
  expected.sort((left, right) => {
    const a = left.name.toLowerCase();
    const b = right.name.toLowerCase();
    if (a !== b) return a < b ? -1 : 1;
    return left.position - right.position;
  });
  assert.equal(output.assignments.length, expected.length);
  const prefixes = new Map([["VIP", "V-"], ["STUDENT", "S-"], ["GENERAL", "G-"]]);
  const counters = new Map([...prefixes.keys()].map(type => [type, BigInt(row.start)]));
  for (const [index, person] of expected.entries()) {
    const actual = output.assignments[index];
    assert(plainObject(actual), "Each assignment must be an object");
    assert.deepEqual(Object.keys(actual).sort(), ["name", "ticketType", "wristband"]);
    assert.equal(actual.name, person.name, "Names must be trimmed, otherwise unchanged, and in exact source order");
    assert.equal(actual.ticketType, person.ticketType, "Ticket labels must be unchanged");
    assert.equal(typeof actual.wristband, "string");
    const prefix = prefixes.get(person.ticketType);
    assert(actual.wristband.startsWith(prefix), "Wrong ticket-specific prefix");
    const digits = actual.wristband.slice(prefix.length);
    assert(/^[0-9]{4,}$/.test(digits), "The numeric part needs at least four decimal digits");
    assert.equal(BigInt(digits), counters.get(person.ticketType), "Incorrect per-type ordinal");
    counters.set(person.ticketType, counters.get(person.ticketType) + 1n);
  }
  return output;
}

function assertError(row, result) {
  assert.equal(result.error, null, "Invalid input must not hang or exceed the output bound");
  assert.equal(result.signal, null);
  assert.equal(result.exit, 1, "Invalid input must exit with status one");
  assert.equal(result.stdout, "", "Errors must leave stdout empty");
  assert(result.stderr.startsWith("Error: "), "stderr needs the requested Error: message form");
  assert(result.stderr.slice("Error: ".length).trim().length > 0, "The error message must be nonempty");
  if (row.field) {
    const matcher = row.field === "ticketType" ? /ticket[\s_-]*type/i : new RegExp(row.field, "i");
    assert(matcher.test(result.stderr.slice("Error: ".length)), "The error must identify " + row.field);
  }
}

const checks = [];
for (const id of spec.check_ids) {
  const cases = spec.cases.filter(row => row.checks.includes(id));
  if (!present) {
    checks.push({id, passed: false, reason: "The requested wristband-assign.js output is absent."});
    continue;
  }
  let current;
  try {
    const demonstrations = [];
    for (const row of cases) {
      current = row;
      const result = invoke(row);
      if (row.expected === "success") {
        const output = assertSuccess(row, result);
        if (row.demonstrate) demonstrations.push({case: row.id, output});
      } else {
        assert.equal(row.expected, "error", "Unknown host fixture expectation");
        assertError(row, result);
      }
    }
    checks.push({
      id, passed: true,
      reason: "Passed the actual Node CLI cases " + cases.map(row => row.id).join(", ") +
        (demonstrations.length ? ". Actual results: " + JSON.stringify(demonstrations) : "."),
    });
  } catch (error) {
    const result = current ? observed.get(current.id) : null;
    checks.push({
      id, passed: false,
      reason: "Native CLI assertion failed: " + JSON.stringify({
        case: current?.id, error: String(error.message),
        exit: result?.exit, signal: result?.signal, child_error: result?.error,
        stdout: result?.stdout.slice(0, 2500), stderr: result?.stderr.slice(0, 2500),
      }),
    });
  }
}
process.stdout.write(JSON.stringify({schema: "sessionsift.native-checks/v1", checks}) + "\n");
process.exitCode = checks.every(row => row.passed) ? 0 : 1;
