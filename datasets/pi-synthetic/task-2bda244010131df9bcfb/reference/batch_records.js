"use strict";

const fs = require("node:fs");

function object(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function nonempty(value, field) {
  if (typeof value !== "string" || value.trim().length === 0) {
    throw new Error(field + " must be a non-empty string");
  }
}

function integer(value, field) {
  if (!Number.isInteger(value) || value < 0) {
    throw new Error(field + " must be a non-negative integer");
  }
}

function summarize(input) {
  if (!object(input)) throw new Error("input must be an object");
  nonempty(input.recipe, "recipe");
  integer(input.expected_jars, "expected_jars");
  if (!Array.isArray(input.batches)) throw new Error("batches must be an array");
  const batches = input.batches.map((batch, index) => {
    if (!object(batch)) throw new Error("each batch must be an object");
    nonempty(batch.date, "date");
    integer(batch.jars, "jars");
    integer(batch.sealed_jars, "sealed_jars");
    if (batch.sealed_jars > batch.jars) throw new Error("sealed_jars must not exceed jars");
    if (typeof batch.temperature_f !== "number" || !Number.isFinite(batch.temperature_f)) {
      throw new Error("temperature_f must be a finite number");
    }
    const status = batch.jars === 0 ? "empty" :
      batch.sealed_jars === batch.jars && batch.temperature_f >= 212 ? "complete" : "needs_attention";
    return {...batch, batch_number: index + 1, status};
  });
  const total_jars = batches.reduce((total, batch) => total + batch.jars, 0);
  const total_sealed_jars = batches.reduce((total, batch) => total + batch.sealed_jars, 0);
  return {
    recipe: input.recipe,
    expected_jars: input.expected_jars,
    batch_count: batches.length,
    total_jars,
    total_sealed_jars,
    unsealed_jars: total_jars - total_sealed_jars,
    shortfall_jars: Math.max(0, input.expected_jars - total_jars),
    batches,
  };
}

const args = process.argv.slice(2);
const output = args.length >= 2 ? args[1] : null;
try {
  if (args.length !== 2) throw new Error("Usage: node batch_records.js INPUT.json OUTPUT.json");
  const result = summarize(JSON.parse(fs.readFileSync(args[0], "utf8")));
  fs.writeFileSync(output, JSON.stringify(result, null, 2) + "\n", "utf8");
} catch (error) {
  if (output !== null) {
    try {
      fs.unlinkSync(output);
    } catch (cleanup) {
      if (cleanup.code !== "ENOENT") error.message += "; output cleanup: " + cleanup.message;
    }
  }
  process.stderr.write("Error: " + error.message + "\n");
  process.exitCode = 1;
}
