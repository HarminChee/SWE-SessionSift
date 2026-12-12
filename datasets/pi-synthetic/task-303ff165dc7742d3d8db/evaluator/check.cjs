"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
const EVALUATOR = "/evaluator";
const WORK = "/tmp/task-workspace";
const spec = JSON.parse(fs.readFileSync(path.join(EVALUATOR, "check-spec.json"), "utf8"));
if (process.getuid() !== 65534 || process.platform !== "linux" || process.version !== spec.node_version) {
  console.error("The declared isolated Node runtime is unavailable.");
  process.exit(2);
}
if (!Array.isArray(spec.check_ids) || !spec.check_ids.length || new Set(spec.check_ids).size !== spec.check_ids.length) {
  console.error("The declared check plan is invalid.");
  process.exit(2);
}
fs.mkdirSync(WORK);
fs.cpSync("/submission", WORK, {recursive: true});
const missing = spec.required_outputs.filter(name => !fs.statSync(path.join(WORK, name), {throwIfNoEntry: false})?.isFile());
let checks;
if (missing.length) {
  checks = spec.check_ids.map(id => ({id, passed: false, reason: "Required requested output is absent: " + missing.join(", ")}));
} else {
  const result = spawnSync(process.execPath, [
    "--test", "--test-reporter=tap", path.join(EVALUATOR, "test_acceptance.cjs"),
  ], {
    cwd: WORK, encoding: "utf8", timeout: 100000, maxBuffer: 2 * 1024 * 1024,
    env: {...process.env, CASE_WORK: WORK, HOME: WORK},
  });
  if (result.error) {
    console.error(String(result.error.stack || result.error));
    process.exit(2);
  }
  const observed = [...result.stdout.matchAll(/^(not ok|ok) \d+ - (.+)$/gm)]
    .map(match => ({id: match[2], passed: match[1] === "ok"}));
  const identities = observed.map(row => row.id);
  const complete = identities.length === spec.check_ids.length
    && new Set(identities).size === identities.length
    && identities.every((id, index) => id === spec.check_ids[index]);
  if (!complete) {
    if (result.status !== 1) {
      console.error(JSON.stringify({error: "The complete declared native plan did not execute.", exit_code: result.status, stdout: result.stdout, stderr: result.stderr}));
      process.exit(2);
    }
    checks = spec.check_ids.map(id => ({
      id, passed: false,
      reason: "Native test loading or execution failed before the complete plan: " + (result.stdout + "\n" + result.stderr).slice(-3500),
    }));
  } else {
    const passed = observed.every(row => row.passed);
    if (result.status !== (passed ? 0 : 1)) {
      console.error("Native exit status disagrees with its complete substantive results.");
      process.exit(2);
    }
    checks = observed.map(row => ({
      id: row.id, passed: row.passed,
      reason: row.passed ? "All native assertions passed." : (result.stdout + "\n" + result.stderr).slice(-3500),
    }));
  }
}
console.log(JSON.stringify({schema: "sessionsift.native-checks/v1", checks}));
process.exitCode = checks.every(row => row.passed) ? 0 : 1;
