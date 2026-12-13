"use strict";

const fs = require("node:fs");
const PREFIXES = {VIP: "V-", STUDENT: "S-", GENERAL: "G-"};

function parseArguments(args) {
  if (args.length !== 1 && args.length !== 3) {
    throw new Error("Expected INPUT.json followed optionally by --start N");
  }
  if (!args[0] || args[0].startsWith("-")) {
    throw new Error("Expected an input filename before any option");
  }
  let start = 1n;
  if (args.length === 3) {
    if (args[1] !== "--start" || !/^[0-9]+$/.test(args[2])) {
      throw new Error("Use --start followed by decimal digits after the input filename");
    }
    start = BigInt(args[2]);
    if (start > BigInt(Number.MAX_SAFE_INTEGER)) {
      throw new Error("start must be a non-negative safe integer");
    }
  }
  return {input: args[0], start};
}

function assign(document, start) {
  const attendees = document !== null && typeof document === "object" && !Array.isArray(document)
    ? document.attendees : undefined;
  if (!Array.isArray(attendees)) {
    throw new Error("attendees must be an array in a JSON object");
  }
  const names = new Set();
  const people = attendees.map((attendee, index) => {
    if (attendee === null || typeof attendee !== "object" || Array.isArray(attendee)) {
      throw new Error("attendee must be an object");
    }
    if (typeof attendee.name !== "string") {
      throw new Error("name must be a string");
    }
    const name = attendee.name.trim();
    const ticketType = attendee.ticketType;
    if (typeof ticketType !== "string" || !Object.hasOwn(PREFIXES, ticketType)) {
      throw new Error("ticketType must be VIP, STUDENT, or GENERAL");
    }
    const duplicateKey = name;
    if (names.has(duplicateKey)) {
      throw new Error("duplicate trimmed name");
    }
    names.add(duplicateKey);
    return {name, ticketType, index, key: name.toLowerCase()};
  });
  people.sort((left, right) =>
    left.key < right.key ? -1 : left.key > right.key ? 1 : left.index - right.index);
  const next = {VIP: start, STUDENT: start, GENERAL: start};
  const assignments = people.map(({name, ticketType}) => {
    const number = next[ticketType]++;
    const wristband = PREFIXES[ticketType] + String(number).padStart(4, "0");
    return {name, ticketType, wristband};
  });
  return {assignments};
}

try {
  const options = parseArguments(process.argv.slice(2));
  const document = JSON.parse(fs.readFileSync(options.input, "utf8"));
  const output = assign(document, options.start);
  process.stdout.write(JSON.stringify(output) + "\n");
} catch (error) {
  process.stderr.write("Error: " + error.message + "\n");
  process.exitCode = 1;
}
