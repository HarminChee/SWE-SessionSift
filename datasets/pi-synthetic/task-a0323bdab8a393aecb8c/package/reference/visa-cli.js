"use strict";

const fs = require("node:fs");
const path = require("node:path");

const help = `Visa requirement lookup CLI
node visa-cli.js lookup --origin IND --destination DEU --passport ordinary --purpose tourism [--format json|text]
node visa-cli.js list --origin IND [--format json|text]
node visa-cli.js --help

Bundled rows are synthetic software fixtures, not current visa policy or travel/legal advice.
Consult official sources before making travel decisions.`;
const selectors = ["origin", "destination", "passport", "purpose"];
const normalize = (value, upper = false) => upper ? value.trim().toUpperCase() : value.trim().toLowerCase();

function readTable() {
  const text = new TextDecoder("utf-8", {fatal: true}).decode(fs.readFileSync(path.join(__dirname, "data", "requirements.json")));
  const rows = JSON.parse(text);
  if (!Array.isArray(rows) || rows.length === 0) throw new Error("Invalid bundled table: expected a nonempty array");
  for (const row of rows) {
    if (row === null || typeof row !== "object" || Array.isArray(row)) throw new Error("Invalid bundled rule");
    for (const key of selectors) {
      if (typeof row[key] !== "string" || row[key].trim() === "") throw new Error("Invalid bundled " + key);
    }
    if (typeof row.visaRequired !== "boolean") throw new Error("Invalid bundled visaRequired");
    if (!(row.stayLimitDays === null || Number.isInteger(row.stayLimitDays) && row.stayLimitDays >= 0)) {
      throw new Error("Invalid bundled stayLimitDays");
    }
    if (typeof row.summary !== "string" || row.summary.trim() === "") throw new Error("Invalid bundled summary");
  }
  return rows.map(row => ({
    origin: normalize(row.origin, true),
    destination: normalize(row.destination, true),
    passport: normalize(row.passport),
    purpose: normalize(row.purpose),
    visaRequired: row.visaRequired,
    stayLimitDays: row.stayLimitDays,
    summary: row.summary.trim(),
  }));
}

function parse(args) {
  const command = args[0];
  if (command !== "lookup" && command !== "list") throw new Error("Invalid or missing command");
  const allowed = command === "lookup" ? [...selectors, "format"] : ["origin", "format"];
  const options = {};
  for (let index = 1; index < args.length; index += 2) {
    const option = args[index];
    const key = option.startsWith("--") ? option.slice(2) : "";
    if (!allowed.includes(key)) throw new Error("Unknown option " + option);
    if (Object.hasOwn(options, key)) throw new Error("Duplicate option --" + key);
    const value = args[index + 1];
    if (value === undefined || value.startsWith("--")) throw new Error("Missing " + key);
    options[key] = normalize(value, key === "origin" || key === "destination");
    if (options[key] === "") throw new Error("Invalid " + key);
  }
  for (const key of command === "lookup" ? selectors : ["origin"]) {
    if (!Object.hasOwn(options, key)) throw new Error("Missing " + key);
  }
  for (const key of ["origin", "destination"]) {
    if (Object.hasOwn(options, key) && !/^[A-Z]{3}$/.test(options[key])) throw new Error("Invalid " + key);
  }
  if (!Object.hasOwn(options, "format")) options.format = "json";
  if (!["json", "text"].includes(options.format)) throw new Error("Invalid format");
  return {command, options};
}

function lookup(rows, options) {
  const found = rows.find(row => selectors.every(key => row[key] === options[key]));
  return found || {
    origin: options.origin, destination: options.destination,
    passport: options.passport, purpose: options.purpose,
    visaRequired: null, stayLimitDays: null,
    summary: "No bundled rule matches this trip; check an official source before traveling.",
  };
}

function main(args) {
  try {
    if (args.length === 1 && args[0] === "--help") {
      process.stdout.write(help + "\n");
      return 0;
    }
    const {command, options} = parse(args);
    const rows = readTable();
    const passports = new Set(["ordinary", "diplomatic", "official", "service", ...rows.map(row => row.passport)]);
    if (command === "lookup" && !passports.has(options.passport)) throw new Error("Invalid passport");
    let value;
    let output;
    if (command === "list") {
      const destinations = [...new Set(rows.filter(row => row.origin === options.origin).map(row => row.destination))].sort();
      value = {origin: options.origin, destinations};
      output = destinations.join(", ");
    } else {
      value = lookup(rows, options);
      output = `${value.origin} to ${value.destination} | passport=${value.passport} | purpose=${value.purpose} | visaRequired=${value.visaRequired} | stayLimitDays=${value.stayLimitDays}\n${value.summary}`;
    }
    process.stdout.write((options.format === "json" ? JSON.stringify(value) : output) + "\n");
    return 0;
  } catch (error) {
    process.stderr.write("Error: " + error.message + "\n");
    return 2;
  }
}

if (require.main === module) process.exitCode = main(process.argv.slice(2));
