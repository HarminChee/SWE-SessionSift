"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { spawnSync } = require("node:child_process");

if (process.version !== "v22.23.3" || process.platform !== "linux"
    || process.arch !== "x64" || process.getuid() !== 65534) {
  console.error("The declared isolated Node runtime was not supplied.");
  process.exit(2);
}

const results = [];
function check(id, callback) {
  try {
    callback();
    results.push({ id, passed: true, reason: "All declared behavioral assertions passed." });
  } catch (error) {
    results.push({ id, passed: false, reason: String(error.message || error).slice(0, 2000) });
  }
}

function invoke(body, value = {}) {
  const script = `
    "use strict";
    const Module = require("node:module");
    const path = require("node:path");
    const builtins = new Set(Module.builtinModules.map(name => name.replace(/^node:/, "")));
    const original = Module._load;
    Module._load = function(name, parent, isMain) {
      if (!builtins.has(name.replace(/^node:/, ""))) {
        const resolved = Module._resolveFilename(name, parent, isMain);
        if (!resolved.startsWith("/submission/") || resolved.includes("/node_modules/")) {
          throw new Error("External package dependency is not allowed");
        }
      }
      return original.apply(this, arguments);
    };
    const value = JSON.parse(Buffer.from(process.argv[1], "base64").toString("utf8"));
    if (value.fixedMathRandom) Math.random = () => 0.5;
    const library = require("/submission/text-encryption.js");
    (async () => { ${body} })().then(
      result => process.stdout.write(JSON.stringify(result))
    ).catch(error => {
      console.error(String(error.stack || error));
      process.exitCode = 1;
    });
  `;
  const response = spawnSync(
    process.execPath,
    ["-e", script, Buffer.from(JSON.stringify(value)).toString("base64")],
    { cwd: "/submission", encoding: "utf8", timeout: 8000, maxBuffer: 1024 * 1024 }
  );
  assert.ifError(response.error);
  assert.equal(response.status, 0, response.stderr || "Library invocation failed");
  assert.equal(response.stderr, "", "The library wrote unexpected stderr");
  return JSON.parse(response.stdout);
}

check("commonjs-library-exports", () => {
  const actual = invoke(`
    return {
      functions: Object.fromEntries(Object.getOwnPropertyNames(library).sort().map(key => [key, typeof library[key]])),
      symbolExports: Object.getOwnPropertySymbols(library).length,
    };
  `);
  assert.deepEqual(actual, {
    functions: { decryptText: "function", encryptText: "function", generateKey: "function" },
    symbolExports: 0,
  });
});

check("fresh-random-buffer-keys", () => {
  const actual = invoke(`
    const keys = [];
    for (let index = 0; index < 24; index++) keys.push(await library.generateKey());
    const descriptions = keys.map(key => ({
      buffer: Buffer.isBuffer(key), bytes: key.length, hex: Buffer.from(key).toString("hex"),
    }));
    const distinctObjects = new Set(keys).size;
    const second = Buffer.from(keys[1]);
    keys[0].fill(0);
    return { descriptions, distinctObjects, independent: Buffer.from(keys[1]).equals(second) };
  `, { fixedMathRandom: true });
  assert.equal(actual.distinctObjects, 24);
  assert.equal(actual.independent, true);
  assert.equal(new Set(actual.descriptions.map(key => key.hex)).size, 24);
  for (const key of actual.descriptions) {
    assert.equal(key.buffer, true);
    assert.equal(key.bytes, 32);
    assert.match(key.hex, /^[0-9a-f]{64}$/);
  }
});

check("aes-gcm-payload-and-roundtrip", () => {
  const key = crypto.randomBytes(32);
  for (const plaintext of ["", "hello", "Caf\u00e9 \u6771\u4eac \ud83c\udf0d\n\0", "long-".repeat(400)]) {
    const payload = invoke(
      "return library.encryptText(value.text, Buffer.from(value.key, 'hex'));",
      { text: plaintext, key: key.toString("hex") }
    );
    assert.equal(typeof payload, "string");
    const parts = payload.split(".");
    assert.equal(parts.length, 4);
    assert.equal(parts[0], "v1");
    const decoded = parts.slice(1).map(part => {
      assert.match(part, /^[A-Za-z0-9_-]*$/);
      const bytes = Buffer.from(part, "base64url");
      assert.equal(bytes.toString("base64url"), part);
      return bytes;
    });
    const [iv, tag, ciphertext] = decoded;
    assert(iv.length > 0 && tag.length > 0);
    const decipher = crypto.createDecipheriv("aes-256-gcm", key, iv, { authTagLength: tag.length });
    decipher.setAuthTag(tag);
    assert.equal(Buffer.concat([decipher.update(ciphertext), decipher.final()]).toString("utf8"), plaintext);
    assert.equal(invoke(
      "return library.decryptText(value.payload, Buffer.from(value.key, 'hex'));",
      { payload, key: key.toString("hex") }
    ), plaintext);
  }
});

check("native-interoperability-and-authentication", () => {
  const key = crypto.randomBytes(32);
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, iv);
  const ciphertext = Buffer.concat([cipher.update("independent native vector", "utf8"), cipher.final()]);
  const parts = ["v1", iv.toString("base64url"), cipher.getAuthTag().toString("base64url"), ciphertext.toString("base64url")];
  const payload = parts.join(".");
  assert.equal(invoke(
    "return library.decryptText(value.payload, Buffer.from(value.key, 'hex'));",
    { payload, key: key.toString("hex") }
  ), "independent native vector");
  const rejected = `
    try {
      const result = await library.decryptText(value.payload, Buffer.from(value.key, "hex"));
      return result === null || result === undefined;
    } catch (_) {
      return true;
    }
  `;
  const wrongKey = Buffer.from(key);
  wrongKey[0] ^= 1;
  assert.equal(invoke(rejected, { payload, key: wrongKey.toString("hex") }), true);
  for (const index of [1, 2, 3]) {
    const changed = [...parts];
    const bytes = Buffer.from(changed[index], "base64url");
    bytes[0] ^= 1;
    changed[index] = bytes.toString("base64url");
    assert.equal(invoke(rejected, { payload: changed.join("."), key: key.toString("hex") }), true);
  }
});

check("fresh-nonces-without-external-packages", () => {
  const payloads = invoke(`
    const key = await library.generateKey();
    const values = [];
    for (let index = 0; index < 12; index++) values.push(await library.encryptText("same plaintext", key));
    return values;
  `);
  assert.equal(new Set(payloads).size, 12);
  assert.equal(new Set(payloads.map(payload => payload.split(".")[1])).size, 12);
});

console.log(JSON.stringify({ schema: "sessionsift.native-checks/v1", checks: results }));
process.exitCode = results.every(row => row.passed) ? 0 : 1;
