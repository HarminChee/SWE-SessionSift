"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const {spawn, spawnSync} = require("node:child_process");
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, "check-spec.json"), "utf8"));
const hash = data => crypto.createHash("sha256").update(data).digest("hex");
const plain = value => value !== null && typeof value === "object" && !Array.isArray(value);
if (process.platform !== "linux" || process.getuid() !== 65534 || process.version !== spec.node_version) {
  throw new Error("The exact non-root native runtime is unavailable");
}
assert.equal(new Set(spec.check_ids).size, spec.check_ids.length);
assert.equal(new Set(spec.cases.map(row => row.id)).size, spec.cases.length);
assert(spec.cases.every(row => row.checks.length && row.checks.every(id => spec.check_ids.includes(id))));

function readTree(root, prefix = "") {
  const files = new Map();
  for (const entry of fs.readdirSync(path.join(root, prefix), {withFileTypes: true})) {
    const relative = path.join(prefix, entry.name);
    assert(!entry.isSymbolicLink(), "Linked submitted files are not supported");
    if (entry.isDirectory()) {
      for (const [name, raw] of readTree(root, relative)) files.set(name, raw);
    } else {
      assert(entry.isFile(), "Submission entries must be ordinary files");
      files.set(relative, fs.readFileSync(path.join(root, relative)));
    }
  }
  return files;
}

const originals = readTree("/submission");
process.chdir("/dev/shm");
const work = path.resolve("batch-records-work");
fs.mkdirSync("batch-records-work");
const subject = path.join(work, "subject");
function materialize(target, files) {
  fs.mkdirSync(target, {recursive: true});
  for (const [name, raw] of files) {
    const destination = path.join(target, name);
    fs.mkdirSync(path.dirname(destination), {recursive: true});
    fs.writeFileSync(destination, raw);
  }
}
materialize(subject, originals);
const entry = path.join(subject, "batch_records.js");
const present = originals.has("batch_records.js");

function expected(input) {
  assert(plain(input), "input object");
  for (const [field, value] of [["recipe", input.recipe]]) {
    assert(typeof value === "string" && value.trim(), field);
  }
  assert(Number.isInteger(input.expected_jars) && input.expected_jars >= 0, "expected_jars");
  assert(Array.isArray(input.batches), "batches");
  let jars = 0;
  let sealed = 0;
  const batches = [];
  for (const batch of input.batches) {
    assert(plain(batch), "batch object");
    assert(typeof batch.date === "string" && batch.date.trim(), "date");
    for (const field of ["jars", "sealed_jars"]) {
      assert(Number.isInteger(batch[field]) && batch[field] >= 0, field);
    }
    assert(batch.sealed_jars <= batch.jars, "sealed count");
    assert(typeof batch.temperature_f === "number" && Number.isFinite(batch.temperature_f), "temperature_f");
    jars += batch.jars;
    sealed += batch.sealed_jars;
    let status = "needs_attention";
    if (batch.jars === 0) status = "empty";
    else if (batch.sealed_jars === batch.jars && batch.temperature_f >= 212) status = "complete";
    batches.push({...batch, batch_number: batches.length + 1, status});
  }
  return JSON.parse(JSON.stringify({
    recipe: input.recipe, expected_jars: input.expected_jars, batch_count: batches.length,
    total_jars: jars, total_sealed_jars: sealed, unsealed_jars: jars - sealed,
    shortfall_jars: Math.max(0, input.expected_jars - jars), batches,
  }));
}

function classify(input, args) {
  if (args.length !== 2) return "wrong-path-count";
  let value;
  try {
    value = JSON.parse(fs.readFileSync(input, "utf8"));
  } catch (error) {
    return error instanceof SyntaxError ? "malformed-json" : "input-io";
  }
  try {
    expected(value);
    return "valid";
  } catch {
    return "invalid-value";
  }
}

function indentation(text) {
  assert(text.endsWith("\n"), "A final newline is required");
  const lines = text.split(/\r?\n/).filter(line => line.trim());
  assert(lines.length > 1, "Readable two-space-indented JSON is required");
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (const line of lines) {
    const leading = line.match(/^[ \t]*/)[0];
    const body = line.slice(leading.length);
    const closes = (body.match(/^[}\]]+/) || [""])[0].length;
    assert.equal(leading, " ".repeat(Math.max(0, depth - closes) * 2), "Two-space indentation by nesting depth");
    for (const character of body) {
      if (inString) {
        if (escaped) escaped = false;
        else if (character === "\\") escaped = true;
        else if (character === '"') inString = false;
      } else if (character === '"') inString = true;
      else if (character === "{" || character === "[") depth += 1;
      else if (character === "}" || character === "]") depth -= 1;
    }
  }
  assert.equal(depth, 0);
}

function invoke(args, allowed, timeout = 10000, fault = null) {
  const argv = [
    "--no-warnings", "--experimental-permission",
    "--allow-fs-read=" + subject, "--allow-fs-read=" + allowed,
    "--allow-fs-write=" + allowed, entry, ...args,
  ];
  const options = {
    cwd: subject, encoding: "utf8", timeout: Math.min(timeout || 10000, 10000),
    maxBuffer: 1024 * 1024,
    env: {...process.env, HOME: subject, TMPDIR: allowed, NODE_OPTIONS: "", NODE_PATH: ""},
  };
  let result;
  let mutationWitness = null;
  if (fault) {
    const request = {argv, options, output: args.length >= 2 ? args[1] : null, fault};
    result = spawnSync(process.execPath, [path.join(__dirname, "faulty-cli.cjs"), JSON.stringify(request)], {
      ...options, timeout: 15000, stdio: ["ignore", "pipe", "pipe", "pipe"],
    });
    if (result.output?.[3]) mutationWitness = JSON.parse(result.output[3]);
  } else {
    result = spawnSync(process.execPath, argv, options);
  }
  return {
    status: result.status, signal: result.signal, pid: result.pid,
    error: result.error ? {code: result.error.code, message: result.error.message} : null,
    stdout: result.stdout || "", stderr: result.stderr || "",
    actual_argv: ["node", ...(fault ? ["/evaluator/faulty-cli.cjs", "<bound native fault request>"] : argv)],
    original_cli_argv: ["node", ...argv], mutation_witness: mutationWitness,
  };
}

const observations = new Map();
function observe(row) {
  if (observations.has(row.id)) return observations.get(row.id);
  const directory = path.join(work, "cases", row.id);
  fs.mkdirSync(directory, {recursive: true});
  const input = path.join(directory, row.input_name || "input.json");
  const output = path.join(directory, row.output_missing_parent ? "absent-parent/output.json" : row.output_name || "output.json");
  if (row.input_kind === "directory") fs.mkdirSync(input);
  else if (row.input_kind !== "missing") fs.copyFileSync(path.join(__dirname, "fixtures", row.file), input);
  if (row.stale) fs.writeFileSync(output, "preexisting output bytes\n");
  const args = row.argv.map(value => value === "{input}" ? input : value === "{output}" ? output : value);
  const classification = classify(input, args);
  if (row.expected === "success") assert.equal(classification, "valid", "The positive fixture itself must be valid");
  if (row.expected === "error" && !row.output_missing_parent) assert.notEqual(classification, "valid", "The negative fixture itself must be invalid");
  const result = invoke(args, directory);
  const outputExists = fs.existsSync(output);
  const outputText = outputExists && fs.statSync(output).isFile() ? fs.readFileSync(output, "utf8") : null;
  const observation = {
    case: row.id, expected: row.expected, input_classification: classification,
    input_sha256: row.file ? hash(fs.readFileSync(path.join(__dirname, "fixtures", row.file))) : null,
    output_existed_before: row.stale, output_exists_after: outputExists,
    output_text: outputText, output_sha256: outputText === null ? null : hash(outputText),
    output_path_supplied: row.argv.includes("{output}"), ...result,
  };
  observations.set(row.id, observation);
  return observation;
}

function checkCase(row, result) {
  assert.equal(result.error, null, "The actual CLI must terminate within the per-invocation bound");
  assert.equal(result.signal, null);
  if (row.expected === "success") {
    assert.equal(result.status, 0, "Valid data must exit successfully");
    assert.equal(result.stderr, "", "Success must have no stderr");
    assert(result.output_exists_after && result.output_text !== null, "The output JSON file is required");
    const input = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", row.file), "utf8"));
    assert.deepEqual(JSON.parse(result.output_text), expected(input), "Exact fields, preserved values, arithmetic and status");
    indentation(result.output_text);
  } else {
    assert(Number.isInteger(result.status) && result.status !== 0, "Invalid input must fail");
    assert(/(?:^|\r?\n)Error:\s*\S/.test(result.stderr + "\n" + result.stdout), "An Error: message is required");
    assert.equal(result.output_exists_after, false, "No output file may remain after failure");
  }
}

function scoped(target, root) {
  const absolute = path.resolve(target);
  assert(absolute === root || absolute.startsWith(root + path.sep), "Test paths must stay in the owned test workspace");
  let current = absolute;
  while (current !== root) {
    const stat = fs.lstatSync(current, {throwIfNoEntry: false});
    assert(!stat?.isSymbolicLink(), "Linked test paths are not supported");
    current = path.dirname(current);
  }
  return absolute;
}

function testCommand() {
  assert(originals.has("submission-tests.json"), "Declare the actual delivered tests in submission-tests.json");
  const manifest = JSON.parse(originals.get("submission-tests.json"));
  assert(plain(manifest) && Object.keys(manifest).length === 1 && Array.isArray(manifest.command));
  const command = manifest.command;
  assert(command[0] === "node" && command.length >= 2, "Declare a shell-free Node test command");
  const permittedFlags = new Set(["--test", "--test-reporter=tap", "--no-warnings"]);
  const files = [];
  for (const arg of command.slice(1)) {
    assert(typeof arg === "string" && arg && !arg.includes("\0"));
    if (permittedFlags.has(arg)) continue;
    assert(!arg.startsWith("-") && !path.isAbsolute(arg) && !arg.split(/[\\/]/).includes(".."));
    assert(originals.has(arg) && arg !== "batch_records.js", "A real submitted test artifact is required");
    files.push(arg);
  }
  assert(files.length > 0, "Tests cannot be an inline PASS command");
  assert(command.includes("--test") || files.length === 1, "Ordinary Node commands declare one entry; --test can declare multiple test modules");
  return {command, files};
}

async function runTests(declaration, mode) {
  const directory = path.join(work, "submitted-tests", mode);
  materialize(directory, originals);
  const bridge = path.join(directory, ".public-cli-bridge.cjs");
  fs.copyFileSync(path.join(__dirname, "cli-bridge.cjs"), bridge);
  let args = declaration.command.slice(1);
  if (args.includes("--test")) {
    const loader = path.join(directory, ".public-test-loader.cjs");
    fs.copyFileSync(path.join(__dirname, "test-loader.cjs"), loader);
    args = [loader, ...declaration.files];
  }
  const argv = [
    "--no-warnings", "--experimental-permission",
    "--allow-fs-read=" + directory, "--allow-fs-write=" + directory,
    "--require", bridge, ...args,
  ];
  const trace = [];
  const failures = [];
  const child = spawn(process.execPath, argv, {
    cwd: directory, stdio: ["ignore", "pipe", "pipe", "pipe"],
    env: {...process.env, HOME: directory, TMPDIR: directory, NODE_OPTIONS: "", NODE_PATH: ""},
  });
  let stdout = "";
  let stderr = "";
  let pending = "";
  let timedOut = false;
  const timer = setTimeout(() => {timedOut = true; child.kill("SIGKILL");}, 90000);
  child.stdout.on("data", data => {stdout += data.toString(); if (stdout.length > 1048576) child.kill("SIGKILL");});
  child.stderr.on("data", data => {stderr += data.toString(); if (stderr.length > 1048576) child.kill("SIGKILL");});
  child.stdio[3].on("data", data => {
    pending += data.toString();
    while (pending.includes("\n")) {
      const split = pending.indexOf("\n");
      const text = pending.slice(0, split);
      pending = pending.slice(split + 1);
      let request;
      try {
        assert(trace.length < 512, "The bounded test transport supports at most 512 native invocations");
        request = JSON.parse(text);
        assert(request.file === "node" || request.file === process.execPath, "Only the declared Node CLI is forwarded");
        assert(Array.isArray(request.args) && request.args.every(value => typeof value === "string"));
        assert(!request.options.shell && !request.options.input_supplied, "Use direct file-based CLI invocations, not a shell or stdin");
        const cwd = scoped(request.options.cwd, directory);
        assert.equal(path.resolve(cwd, request.args[0]), path.join(directory, "batch_records.js"),
          "Tests must execute the submitted batch_records.js CLI, not another helper");
        const args = request.args.slice(1).map((value, index) =>
          index < 2 ? scoped(path.resolve(cwd, value), directory) : value);
        const input = args.length ? args[0] : path.join(directory, "missing-input");
        const output = args.length >= 2 ? args[1] : null;
        const outputExisted = output !== null && fs.existsSync(output);
        const classification = classify(input, args);
        const inputBytes = args.length && fs.existsSync(input) && fs.statSync(input).isFile() ?
          fs.readFileSync(input) : null;
        const result = invoke(args, directory, request.options.timeout, mode === "baseline" ? null : mode);
        const outputExists = output !== null && fs.existsSync(output);
        const outputBytes = outputExists && fs.statSync(output).isFile() ? fs.readFileSync(output) : null;
        trace.push({
          invocation: trace.length + 1, requested_argv: ["node", "batch_records.js", ...args.slice(0).map(value =>
            value.startsWith(directory) ? path.relative(directory, value) : value)],
          classification, output_existed_before: outputExisted, output_exists_after: outputExists,
          input_base64: inputBytes?.toString("base64") ?? null, input_sha256: inputBytes ? hash(inputBytes) : null,
          output_base64: outputBytes?.toString("base64") ?? null, output_sha256: outputBytes ? hash(outputBytes) : null,
          ...result,
        });
        child.stdio[3].write(JSON.stringify({
          id: request.id, status: result.status, signal: result.signal, pid: result.pid, error: result.error,
          stdout_base64: Buffer.from(result.stdout).toString("base64"),
          stderr_base64: Buffer.from(result.stderr).toString("base64"),
        }) + "\n");
      } catch (error) {
        failures.push(String(error.message));
        child.stdio[3].write(JSON.stringify({id: request?.id, protocol_error: String(error.message)}) + "\n");
      }
    }
  });
  const completion = await new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("close", (status, signal) => resolve({status, signal}));
  });
  clearTimeout(timer);
  return {
    mode, ...completion, timed_out: timedOut, stdout, stderr, protocol_failures: failures,
    command: declaration.command, actual_test_argv: ["node", ...argv],
    test_artifacts: declaration.files.map(name => ({
      path: name, bytes: originals.get(name).length, sha256: hash(originals.get(name)),
    })), observations: trace,
  };
}

async function main() {
  const checks = [];
  for (const id of spec.check_ids.filter(id => id !== "batches-delivered-tests")) {
    const rows = spec.cases.filter(row => row.checks.includes(id));
    assert(rows.length > 0);
    const errors = [];
    const evidence = [];
    if (!present) {
      checks.push({id, passed: false, reason: "The requested batch_records.js is absent."});
      continue;
    }
    for (const row of rows) {
      const result = observe(row);
      evidence.push(result);
      try {checkCase(row, result);} catch (error) {errors.push({case: row.id, assertion: error.message});}
    }
    checks.push({id, passed: errors.length === 0, reason: JSON.stringify({
      protocol: "Actual native CLI observations; independent source assertions; property order and unspecified error stream/code are not fixed.",
      errors, observations: evidence,
    })});
  }
  const testRuns = [];
  try {
    assert(present, "The required product entrypoint is absent");
    const declaration = testCommand();
    for (const mode of ["baseline", "invalid-success", "stale-output", "new-output"]) {
      const result = await runTests(declaration, mode);
      testRuns.push(result);
      assert.equal(result.timed_out, false, "Delivered tests must complete");
      assert.equal(result.signal, null, "A signal is not a test assertion");
      assert.deepEqual(result.protocol_failures, [], "Unsupported or out-of-bound test transport");
      if (mode === "baseline") {
        assert.equal(result.status, 0, "The actual delivered suite must pass on its submitted implementation");
        const invalid = result.observations.filter(row => ["invalid-value", "malformed-json"].includes(row.classification));
        assert(invalid.some(row => row.output_existed_before), "Exercise malformed data with an existing output");
        assert(invalid.some(row => !row.output_existed_before), "Exercise malformed data with an absent output");
      } else {
        assert(Number.isInteger(result.status) && result.status !== 0, "A vacuous suite accepted the native " + mode + " fault");
        assert(result.observations.some(row => row.mutation_witness?.original_status !== 0 &&
          row.mutation_witness?.original_status !== undefined), "The native fault must actually be reached");
      }
    }
    checks.push({id: "batches-delivered-tests", passed: true,
      reason: JSON.stringify({test_artifacts_are_submitted_not_hidden_evaluator: true,
        test_count_filename_and_framework_not_source_requirements: true,
        prospective_transport: "Declared shell-free Node tests with standard synchronous child_process CLI calls, executed by the permission-limited bridge.",
        actual_test_runs: testRuns})});
  } catch (error) {
    checks.push({id: "batches-delivered-tests", passed: false,
      reason: JSON.stringify({assertion: error.message, actual_test_runs: testRuns})});
  }
  process.stdout.write(JSON.stringify({schema: "sessionsift.native-checks/v1", checks}) + "\n");
  process.exitCode = checks.every(row => row.passed) ? 0 : 1;
}

main().catch(error => {
  process.stderr.write(String(error.stack || error) + "\n");
  process.exitCode = 2;
});
