#!/usr/bin/env node
'use strict';

// Reads a route JSON file and prints a summary as pretty-printed JSON.
//
// Usage: node breadcrumbs.js <route.json>
//
// Output shape (property order is fixed):
// {
//   "totalKm": 10.45,
//   "breadcrumbs": [
//     { "from": "...", "to": "...", "legKm": 1.4, "cumulativeKm": 1.4 }
//   ]
// }
//
// stdout: the JSON summary, and nothing else.
// stderr: a single-line message, and nothing else.

const fs = require('fs');

// Incorrect command use, reported as the usage line.
const USAGE = 'Usage: node breadcrumbs.js <route.json>';

// Invalid input, reported as these exact one-line messages.
const ERR_READ = 'Error: could not read route file';
const ERR_JSON = 'Error: route must be valid JSON';
const ERR_ARRAY = 'Error: route must be a JSON array';
const ERR_CUMULATIVE = 'Error: cumulative distance is not finite';

// Incorrect command use is distinguished from invalid input, since the two
// report different messages.
class UsageError extends Error {}
class InputError extends Error {}

// Exactly one file argument is required. Zero, two, or more is incorrect use,
// as is a single blank argument, which names no file at all.
function parseArgs(argv) {
  if (argv.length !== 1) {
    throw new UsageError();
  }
  const file = argv[0];
  if (file.trim() === '') {
    throw new UsageError();
  }
  return file;
}

// A missing file, a directory, or any other read failure is a read error.
function readRouteFile(file) {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch {
    throw new InputError(ERR_READ);
  }
}

function parseRoute(raw) {
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    throw new InputError(ERR_JSON);
  }
  return data;
}

function readRoute(file) {
  const data = parseRoute(readRouteFile(file));
  if (!Array.isArray(data)) {
    throw new InputError(ERR_ARRAY);
  }
  return data;
}

// Each leg needs a `from`, a `to`, and a non-negative finite `distanceKm`, and
// it must continue where the previous leg stopped. Messages are indexed
// zero-based as `legs[i]`.
function validateLeg(leg, index, previousTo) {
  const at = `legs[${index}]`;

  if (leg === null || typeof leg !== 'object' || Array.isArray(leg)) {
    throw new InputError(`Error: ${at} must be an object`);
  }
  for (const key of ['from', 'to']) {
    if (typeof leg[key] !== 'string' || leg[key].trim() === '') {
      throw new InputError(`Error: ${at} must contain non-empty string from and to fields`);
    }
  }
  const { distanceKm } = leg;
  if (typeof distanceKm !== 'number' || !Number.isFinite(distanceKm) || distanceKm < 0) {
    throw new InputError(`Error: ${at}.distanceKm must be a non-negative finite number`);
  }
  if (index > 0 && leg.from !== previousTo) {
    throw new InputError(`Error: ${at}.from must equal the previous leg's to`);
  }
}

// Round to at most two decimals, with exact halfway values rounded up.
//
// Plain `Math.round(value * 100) / 100` is wrong at halfway points, because
// the multiplication happens in binary floating point: 1.005 * 100 is
// 100.49999999999999, so a true halfway value rounds down to 1.00.
//
// Instead, the digits are read from the shortest decimal string that converts
// back to this exact double, which is the value the number actually
// represents, and the round-up decision is made on that digit string. An
// epsilon nudge is deliberately not used: it also pushes up values that are
// genuinely below halfway, such as 1.1549999999999998, which must round down
// to 1.15.
function roundKm(value) {
  if (!Number.isFinite(value)) {
    return value;
  }
  // At or above this magnitude a double holds no hundredths, so rounding to
  // two decimals is a no-op. Returning the value untouched also avoids the
  // final division by 100, which cannot stay exact out here and would corrupt
  // the value, e.g. 1e21 / 100 comes back as 999999999999999900000.
  if (Math.abs(value) >= 1e15) {
    return value;
  }

  // toString gives the shortest round-trip form, e.g. "1.005", "1.5", "1e+21".
  const [, sign, intPart, fracPart = '', expPart = '0'] =
    /^(-?)(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/.exec(value.toString());

  const digits = intPart + fracPart;
  // Index within `digits` where the decimal point sits.
  const pointPos = intPart.length + Number(expPart);
  // Digits up to this index are retained; the digit at it decides half-up.
  const firstDropped = pointPos + 2;

  let hundredths = 0;
  if (firstDropped > 0) {
    hundredths = Number(digits.slice(0, firstDropped).padEnd(firstDropped, '0'));
    if (firstDropped < digits.length && Number(digits.charAt(firstDropped)) >= 5) {
      hundredths += 1;
    }
  }

  const rounded = hundredths / 100;
  // Avoid returning -0, which JSON serializes as 0 anyway.
  return sign === '-' && rounded !== 0 ? -rounded : rounded;
}

function buildSummary(legs) {
  const breadcrumbs = [];
  // The total is the sum of the original distanceKm values. Rounding is applied
  // only when a value is emitted, so cumulative values are never built up from
  // already-rounded numbers.
  let total = 0;

  for (const [index, leg] of legs.entries()) {
    // Validate before reading any field, so a non-object leg reports itself
    // rather than crashing on a property access.
    const previousTo = index > 0 ? legs[index - 1].to : undefined;
    validateLeg(leg, index, previousTo);

    total += leg.distanceKm;
    // A non-finite total would serialize as `null` in the JSON output.
    if (!Number.isFinite(total)) {
      throw new InputError(ERR_CUMULATIVE);
    }

    breadcrumbs.push({
      from: leg.from,
      to: leg.to,
      legKm: roundKm(leg.distanceKm),
      cumulativeKm: roundKm(total),
    });
  }

  return {
    totalKm: roundKm(total),
    breadcrumbs,
  };
}

function main() {
  let file;
  try {
    file = parseArgs(process.argv.slice(2));
  } catch (err) {
    if (err instanceof UsageError) {
      process.stderr.write(`${USAGE}\n`);
      process.exit(1);
    }
    throw err;
  }

  let legs;
  try {
    legs = readRoute(file);
  } catch (err) {
    if (err instanceof InputError) {
      process.stderr.write(`${err.message}\n`);
      process.exit(1);
    }
    throw err;
  }

  let summary;
  try {
    summary = buildSummary(legs);
  } catch (err) {
    if (err instanceof InputError) {
      process.stderr.write(`${err.message}\n`);
      process.exit(1);
    }
    throw err;
  }

  // JSON.stringify keeps insertion order, which fixes the property order.
  const json = JSON.stringify(summary, null, 2);
  process.stdout.write(`${json}\n`);
}

main();
