"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, "check-spec.json"), "utf8"));
const fields = ["origin", "destination", "passport", "purpose", "visaRequired", "stayLimitDays", "summary"];
const selectors = fields.slice(0, 4);
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const upper = value => value.trim().toUpperCase();
const lower = value => value.trim().toLowerCase();
if (process.platform !== "linux" || process.getuid() !== 65534 || process.version !== spec.node_version) {
  console.error("The bound non-root Node runtime is unavailable.");
  process.exit(2);
}
assert.equal(new Set(spec.check_ids).size, spec.check_ids.length);
assert.equal(new Set(spec.cases.map(row => row.id)).size, spec.cases.length);
assert(spec.cases.every(row => row.checks.length && row.checks.every(id => spec.check_ids.includes(id))));

function readTree(root, prefix = "") {
  const result = new Map();
  for (const item of fs.readdirSync(path.join(root, prefix), {withFileTypes: true})) {
    const relative = path.join(prefix, item.name);
    assert(!item.isSymbolicLink(), "Submission links are not supported");
    if (item.isDirectory()) {
      if (item.name === "node_modules") continue;
      for (const [name, raw] of readTree(root, relative)) result.set(name, raw);
    } else {
      assert(item.isFile(), "Submission entries must be ordinary files");
      result.set(relative, fs.readFileSync(path.join(root, relative)));
    }
  }
  return result;
}

function normalizedTable(raw) {
  const rows = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(raw));
  assert(Array.isArray(rows) && rows.length > 0, "The requested UTF-8 JSON table must be a nonempty array");
  return rows.map(row => {
    assert(object(row), "Every row must be an object");
    for (const key of selectors) assert(typeof row[key] === "string" && row[key].trim(), "Missing or invalid " + key);
    assert.equal(typeof row.visaRequired, "boolean", "A table visaRequired value must be true or false");
    assert(row.stayLimitDays === null || Number.isInteger(row.stayLimitDays) && row.stayLimitDays >= 0,
      "A table stayLimitDays value must be null or a whole number");
    assert(typeof row.summary === "string" && row.summary.trim(), "The summary must not be blank");
    return {
      origin: upper(row.origin), destination: upper(row.destination), passport: lower(row.passport),
      purpose: lower(row.purpose), visaRequired: row.visaRequired, stayLimitDays: row.stayLimitDays,
      summary: row.summary.trim(),
    };
  });
}

const originals = readTree("/submission");
const entryPresent = originals.has("visa-cli.js");
const tableName = path.join("data", "requirements.json");
const tableRaw = originals.get(tableName);
let originalTable = null;
let originalTableFailure = null;
try {
  assert(tableRaw !== undefined, "The requested data/requirements.json output is absent");
  originalTable = normalizedTable(tableRaw);
} catch (error) {
  originalTableFailure = error;
}

process.chdir("/dev/shm");
fs.mkdirSync("visa-cli-work");
process.chdir("visa-cli-work");
const work = process.cwd();
const subjects = new Map();
function subject(scenario) {
  if (subjects.has(scenario)) return subjects.get(scenario);
  assert(Object.hasOwn(spec.scenarios, scenario), "Unknown host scenario");
  const configuration = spec.scenarios[scenario];
  const relativeRoot = path.join("subjects", scenario);
  fs.mkdirSync(relativeRoot, {recursive: true});
  for (const [name, raw] of originals) {
    if (configuration.kind !== "original" && name === tableName) continue;
    const destination = path.join(relativeRoot, name);
    fs.mkdirSync(path.dirname(destination), {recursive: true});
    fs.writeFileSync(destination, raw);
  }
  if (configuration.kind !== "original") {
    const destination = path.join(relativeRoot, tableName);
    fs.mkdirSync(path.dirname(destination), {recursive: true});
    if (configuration.kind === "file") {
      fs.writeFileSync(destination, fs.readFileSync(path.join(__dirname, "fixtures", configuration.file)));
    } else if (configuration.kind === "directory") {
      fs.mkdirSync(destination);
    } else {
      assert.equal(configuration.kind, "missing");
    }
  }
  const result = path.join(work, relativeRoot);
  subjects.set(scenario, result);
  return result;
}

const tableCache = new Map();
function tableFor(scenario) {
  if (tableCache.has(scenario)) return tableCache.get(scenario);
  const config = spec.scenarios[scenario];
  if (config.kind === "original") {
    if (originalTableFailure) throw originalTableFailure;
    return originalTable;
  }
  assert.equal(config.kind, "file");
  const rows = normalizedTable(fs.readFileSync(path.join(__dirname, "fixtures", config.file)));
  tableCache.set(scenario, rows);
  return rows;
}

const cases = [...spec.cases];
if (originalTable) {
  const selected = [];
  const seen = new Set();
  for (const row of originalTable) {
    const key = JSON.stringify(selectors.map(name => row[name]));
    if (!seen.has(key) && selected.length < spec.original_lookup_sample_limit) {
      selected.push(row);
      seen.add(key);
    }
  }
  for (const [index, row] of selected.entries()) {
    for (const format of ["json", "text"]) {
      const args = ["lookup", ...selectors.flatMap(key => ["--" + key, row[key]])];
      if (format === "text") args.push("--format", "text");
      cases.push({
        id: "submitted-table-row-" + index + "-" + format,
        scenario: "original", kind: "lookup", argv: args, selectors: row, format,
        checks: [
          "visa-four-key-match", format === "json" ? "visa-default-json" : "visa-lookup-text",
          "visa-success-streams", "visa-dependency-free",
        ],
      });
    }
  }
}

const observed = new Map();
function invoke(row) {
  if (observed.has(row.id)) return observed.get(row.id);
  const root = subject(row.scenario);
  const child = spawnSync(process.execPath, [
    "--no-warnings", "--experimental-permission", "--allow-fs-read=" + root,
    path.join(root, "visa-cli.js"), ...row.argv,
  ], {
    cwd: root, encoding: "utf8", timeout: 10000, maxBuffer: 1024 * 1024,
    env: {...process.env, PATH: "", NODE_PATH: "", NODE_OPTIONS: "", HOME: root, TMPDIR: root},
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

function expectedLookup(row) {
  const query = row.selectors;
  const matching = tableFor(row.scenario).filter(rule => selectors.every(key => rule[key] === query[key]));
  return matching.length ? matching : [{
    origin: query.origin, destination: query.destination, passport: query.passport, purpose: query.purpose,
    visaRequired: null, stayLimitDays: null, summary: spec.no_match_summary,
  }];
}

function lookupLine(value) {
  return `${value.origin} to ${value.destination} | passport=${value.passport} | purpose=${value.purpose} | visaRequired=${value.visaRequired} | stayLimitDays=${value.stayLimitDays}`;
}

function assertSuccess(row, result) {
  assert.equal(result.error, null, "The invocation must complete within its own bound");
  assert.equal(result.signal, null);
  assert.equal(result.exit, 0, "A valid command must succeed");
  assert.equal(result.stderr, "", "Successful stderr must be empty");
  assert(result.stdout.endsWith("\n"), "Every successful command must end its output with a newline");
  const body = result.stdout.replace(/\r\n/g, "\n").slice(0, -1);
  if (row.kind === "help") {
    for (const text of spec.help_fragments) assert(result.stdout.includes(text), "Help is missing the sourced text: " + text);
  } else if (row.kind === "lookup") {
    const expected = expectedLookup(row);
    if (row.format === "json") {
      const actual = JSON.parse(result.stdout);
      assert(object(actual), "A lookup must return one JSON object");
      assert(fields.every(key => Object.hasOwn(actual, key)), "A lookup field is absent");
      assert(expected.some(value => fields.every(key => {
        try { assert.deepEqual(actual[key], value[key]); return true; } catch { return false; }
      })), "Lookup fields must match the actual four-key table row, or the sourced no-match object");
    } else {
      assert(expected.some(value => body === lookupLine(value) + "\n" + value.summary),
        "Lookup text must preserve the requested details line and complete summary line");
    }
  } else {
    assert.equal(row.kind, "list");
    const destinations = [...new Set(tableFor(row.scenario).filter(rule => rule.origin === row.origin).map(rule => rule.destination))].sort();
    if (row.format === "json") {
      const actual = JSON.parse(result.stdout);
      assert(object(actual));
      assert.equal(actual.origin, row.origin);
      assert.deepEqual(actual.destinations, destinations, "Destination output must be sorted, unique and origin-specific");
    } else {
      assert(!body.includes("\n"), "List text must be one comma-separated line");
      const actual = body === "" ? [] : body.split(",").map(value => value.trim());
      assert.deepEqual(actual, destinations);
      if (row.exact_india_text) assert.equal(body, "DEU, GBR, JPN, USA");
    }
  }
}

function assertFailure(row, result) {
  assert.equal(result.error, null, "An invalid input must not hang or exceed the output bound");
  assert.equal(result.signal, null);
  if (row.exit === null) assert(Number.isInteger(result.exit) && result.exit !== 0, "A broken table must fail");
  else assert.equal(result.exit, row.exit, "The sourced usage-error status is two");
  assert.equal(result.stdout, "", "Errors must not print to stdout");
  assert(result.stderr.startsWith("Error:"), "Every error must start with Error:");
  assert(result.stderr.slice("Error:".length).trim(), "Errors must contain an explanation");
  for (const text of row.fragments ?? []) assert(result.stderr.includes(text), "Error must identify " + text);
}

function checkSourceTable(id) {
  if (id === "visa-required-artifacts-and-table") {
    assert(entryPresent, "The requested visa-cli.js output is absent");
    if (originalTableFailure) throw originalTableFailure;
  }
  if (id === "visa-sourced-germany-fixture" || id === "visa-sourced-usa-fixture") {
    if (originalTableFailure) throw originalTableFailure;
    const required = spec.source_rows[id];
    const matching = originalTable.filter(row => selectors.every(key => row[key] === required[key]));
    assert(matching.length, "The exact source-requested synthetic trip row must be present");
    for (const row of matching) {
      for (const key of fields) assert.deepEqual(row[key], required[key], "Only source-specified demonstration values are fixed");
    }
  }
  if (id === "visa-sourced-india-destinations") {
    if (originalTableFailure) throw originalTableFailure;
    assert.deepEqual([...new Set(originalTable.filter(row => row.origin === "IND").map(row => row.destination))].sort(),
      ["DEU", "GBR", "JPN", "USA"], "The simulated source user explicitly limited India to four destinations");
  }
}

const checks = [];
for (const id of spec.check_ids) {
  let current;
  try {
    assert(entryPresent, "The requested visa-cli.js output is absent");
    checkSourceTable(id);
    const selected = cases.filter(row => row.checks.includes(id));
    assert(selected.length || id === "visa-required-artifacts-and-table", "A native check has no execution cases");
    for (const row of selected) {
      current = row;
      const result = invoke(row);
      if (row.kind === "error") assertFailure(row, result);
      else assertSuccess(row, result);
    }
    checks.push({
      id, passed: true,
      reason: "Source-bound synthetic software check; not visa-law validation. Passed native cases: " +
        selected.map(row => row.id).join(", ") + ".",
    });
  } catch (error) {
    const result = current ? observed.get(current.id) : null;
    checks.push({
      id, passed: false, reason: "Native assertion failed: " + JSON.stringify({
        case: current?.id, assertion: String(error.message), exit: result?.exit,
        signal: result?.signal, child_error: result?.error,
        stdout: result?.stdout.slice(0, 2400), stderr: result?.stderr.slice(0, 2400),
      }),
    });
  }
}
process.stdout.write(JSON.stringify({schema: "sessionsift.native-checks/v1", checks}) + "\n");
process.exitCode = checks.every(row => row.passed) ? 0 : 1;
