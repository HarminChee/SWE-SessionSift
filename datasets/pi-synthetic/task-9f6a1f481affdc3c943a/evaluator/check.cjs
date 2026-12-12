"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, "check-spec.json"), "utf8"));
if (process.platform !== "linux" || process.getuid() !== 65534 || process.version !== spec.node_version) {
  console.error("The bound non-root Node runtime is unavailable.");
  process.exit(2);
}

const common = String.raw`
"use strict";
const assert = require("node:assert/strict");
const frostWarnings = require("/submission/crop-frost.js").frostWarnings;
assert.equal(typeof frostWarnings, "function");
function normalized(value) {
  assert(Array.isArray(value), "The synchronous result must be an array");
  const decoded = JSON.parse(JSON.stringify(value));
  return decoded.map(warning => {
    assert(warning !== null && typeof warning === "object" && !Array.isArray(warning));
    assert.deepEqual(Object.keys(warning).sort(), ["crop", "date", "lowC", "severity", "thresholdC"]);
    return [warning.crop, warning.date, warning.lowC, warning.thresholdC, warning.severity];
  }).sort((left, right) => JSON.stringify(left).localeCompare(JSON.stringify(right)));
}
function equalWarnings(actual, expected) {
  assert.deepEqual(normalized(actual), normalized(expected));
}
const crop = () => ({name: "Kale", frostThresholdC: 2});
const day = (lowC = 0, date = "2025-10-01") => ({date, lowC});
const warning = (lowC, date = "2025-10-01", name = "Kale", thresholdC = 2) => ({
  crop: name, date, lowC, thresholdC, severity: lowC <= 0 ? "hard-frost" : "frost",
});
let details = "All source-bound native assertions passed.";
`;

const scenarios = [
  ["commonjs-export-no-cli-side-effects", ""],
  ["warning-shape-inclusive-threshold-and-margin", String.raw`
equalWarnings(frostWarnings([day(0), day(2), day(2.001)], [crop()]), [warning(0), warning(2)]);
equalWarnings(frostWarnings([day(2), day(2.001)], [crop()], {}), [warning(2)]);
equalWarnings(frostWarnings([day(2.25), day(2.2501)], [crop()], {marginC: 0.25}), [warning(2.25)]);
equalWarnings(frostWarnings([day(3)], [crop()], {marginC: 0}), []);
`],
  ["multiple-crops-dates-two-severities", String.raw`
const forecast = [day(0.125, "2025-10-03"), day(-2, "2025-10-01"), day(0, "2025-10-02")];
const crops = [{name: "Kale", frostThresholdC: 2}, {name: "Spinach", frostThresholdC: -1}];
const expected = [
  warning(0.125, "2025-10-03"), warning(-2), warning(0, "2025-10-02"),
  warning(-2, "2025-10-01", "Spinach", -1),
];
equalWarnings(frostWarnings(forecast, crops), expected);
equalWarnings(
  frostWarnings([day(0.5)], [{name: "Spinach", frostThresholdC: -1}], {marginC: 1.5}),
  [warning(0.5, "2025-10-01", "Spinach", -1)],
);
`],
  ["preserve-exact-source-values", String.raw`
const expected = [warning(1.23456789, "2025-10-01", "  Kale  ", 1.987654321)];
equalWarnings(
  frostWarnings([day(1.23456789)], [{name: "  Kale  ", frostThresholdC: 1.987654321}], {marginC: 2.125}),
  expected,
);
equalWarnings(
  frostWarnings([day(-0.123456789)], [{name: " Red Kale ", frostThresholdC: -0.2}], {marginC: 0.3}),
  [warning(-0.123456789, "2025-10-01", " Red Kale ", -0.2)],
);
`],
  ["real-iso-dates", String.raw`
for (const date of ["2025-02-30", "2025-02-29", "1900-02-29", "2025-04-31",
                    "2025-00-01", "2025-13-01", "2025-10-00", "2025-1-01",
                    "25-10-01", "2025-10-1", " 2025-10-01", "2025-10-01T00:00:00Z", "invalid"]) {
  assert.throws(() => frostWarnings([day(0, date)], [crop()]), TypeError, date);
}
assert.throws(() => frostWarnings([day(100, "2025-02-30")], [crop()]), TypeError);
for (const date of ["2024-02-29", "2000-02-29", "2025-02-28", "2025-12-31"]) {
  equalWarnings(frostWarnings([day(0, date)], [crop()]), [warning(0, date)]);
}
`],
  ["invalid-crops-margin-and-sparse-inputs", String.raw`
for (const invalid of [null, undefined, 42, "Kale", {}, {name: "Kale"},
                      {name: null, frostThresholdC: 2}, {name: 7, frostThresholdC: 2},
                      {name: "Kale", frostThresholdC: "2"}, {name: "Kale", frostThresholdC: NaN}]) {
  assert.throws(() => frostWarnings([day()], [invalid]), TypeError);
}
for (const marginC of [-0.01, -5, NaN, "1", true, null]) {
  assert.throws(() => frostWarnings([day()], [crop()], {marginC}), TypeError);
}
const sparseForecast = [day(), , day(1)];
const sparseCrops = [crop(), , crop()];
assert.throws(() => frostWarnings(sparseForecast, [crop()]), TypeError);
assert.throws(() => frostWarnings([day()], sparseCrops), TypeError);
assert.throws(() => frostWarnings(new Array(1), [crop()]), TypeError);
assert.throws(() => frostWarnings([day()], new Array(1)), TypeError);
assert.throws(() => frostWarnings([undefined], [crop()]), TypeError);
`],
  ["only-margin-option", String.raw`
for (const legacy of [{minSeverity: "hard-frost"}, {minSeverity: "severe"},
                      {offsetC: 20}, {strict: true, minSeverity: "severe", offsetC: 20}]) {
  let actual;
  try {
    actual = frostWarnings([day(1), day(5)], [crop()], legacy);
  } catch (error) {
    assert(error instanceof TypeError, "An unsupported option may be ignored or rejected as a TypeError");
    continue;
  }
  equalWarnings(actual, [warning(1)]);
}
`],
  ["empty-inputs-and-source-demonstrations", String.raw`
const calls = [
  {label: "supplied-0C-example", forecast: [day(0)], crops: [crop()]},
  {label: "supplied-1C-example", forecast: [day(1)], crops: [crop()]},
  {label: "empty-forecast", forecast: [], crops: [crop()]},
  {label: "empty-crops", forecast: [day(0)], crops: []},
  {label: "both-empty", forecast: [], crops: []},
];
const expected = [[warning(0)], [warning(1)], [], [], []];
const results = calls.map((call, index) => {
  const actual = frostWarnings(call.forecast, call.crops);
  equalWarnings(actual, expected[index]);
  return {example: call.label, actual};
});
details = "Executed the supplied examples and every empty-input combination. Actual results: " + JSON.stringify(results);
`],
];

if (JSON.stringify(scenarios.map(([id]) => id)) !== JSON.stringify(spec.check_ids)) {
  console.error("The complete task-specific native plan differs from its bound specification.");
  process.exit(2);
}
const entry = "/submission/crop-frost.js";
const checks = [];
const present = fs.statSync(entry, {throwIfNoEntry: false})?.isFile();
for (const [id, assertions] of scenarios) {
  if (!present) {
    checks.push({id, passed: false, reason: "The requested crop-frost.js output is absent."});
    continue;
  }
  const program = id === "commonjs-export-no-cli-side-effects"
    ? '"use strict";const a=require("node:assert/strict");const m=require("/submission/crop-frost.js");a.equal(typeof m.frostWarnings,"function");'
    : common + assertions + '\nprocess.stdout.write("\\nSESSIONSIFT_RESULT:" + JSON.stringify({details}) + "\\n");';
  const child = spawnSync(process.execPath, [
    "--no-warnings", "--experimental-permission", "--allow-fs-read=/submission", "-e", program,
  ], {
    cwd: "/submission", encoding: "utf8", timeout: 10000, maxBuffer: 1024 * 1024,
    env: {...process.env, HOME: "/submission", TMPDIR: "/submission", NODE_OPTIONS: ""},
  });
  if (child.error && child.error.code !== "ETIMEDOUT") {
    console.error(JSON.stringify({id, infrastructure_error: String(child.error)}));
    process.exit(2);
  }
  let passed = child.status === 0;
  let reason;
  if (id === "commonjs-export-no-cli-side-effects") {
    passed = passed && child.stdout === "" && child.stderr === "";
    reason = passed ? "CommonJS exposes the callable function without import-time CLI output." : "";
  } else if (passed) {
    const matches = [...child.stdout.matchAll(/^SESSIONSIFT_RESULT:(.+)$/gm)];
    if (matches.length !== 1) {
      passed = false;
    } else {
      try {
        const payload = JSON.parse(matches[0][1]);
        if (typeof payload.details !== "string" || !payload.details) passed = false;
        else reason = payload.details;
      } catch {
        passed = false;
      }
    }
  }
  if (!passed) {
    reason = child.error?.code === "ETIMEDOUT"
      ? "The declared per-group 10-second native deadline was exceeded."
      : "The actual submitted module failed source-bound assertions: " + (child.stdout + "\n" + child.stderr).slice(-3500);
  }
  checks.push({id, passed, reason});
}
console.log(JSON.stringify({schema: "sessionsift.native-checks/v1", checks}));
process.exitCode = checks.every(check => check.passed) ? 0 : 1;
