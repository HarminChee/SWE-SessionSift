#!/usr/bin/env node
'use strict';

const USAGE =
  'Usage: node bedding-calculator.js --width-cm <number> --length-cm <number> ' +
  '--thickness-cm <number> [--ease-percent <number>] [--output json|text]';

const OPTIONS = ['--width-cm', '--length-cm', '--thickness-cm', '--ease-percent', '--output'];

// Collapse any whitespace/control characters so an error is always exactly one line.
function oneLine(message) {
  return String(message).replace(/\s+/g, ' ').trim();
}

function fail(message) {
  process.stderr.write(`Error: ${oneLine(message)}\n`);
  process.exit(2);
}

// Plain decimal notation only: no hex, no exponents, no Infinity/NaN.
const DECIMAL_PATTERN = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/;

function parseDecimal(raw) {
  if (!DECIMAL_PATTERN.test(raw)) {
    return null;
  }
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

function parseArgs(argv) {
  const values = Object.create(null);
  const seen = new Set();

  // --help is honored only as the sole argument. "-h" is not a recognized alias
  // and is handled below as an unknown option.
  if (argv.includes('--help')) {
    if (argv.length !== 1) {
      fail('option "--help" must be used on its own, with no other arguments');
    }
    process.stdout.write(`${USAGE}\n`);
    process.exit(0);
  }

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];

    if (!OPTIONS.includes(arg)) {
      if (arg.startsWith('-')) {
        fail(`unknown option "${arg}"`);
      }
      fail(`unexpected argument "${arg}"; positional arguments are not accepted`);
    }

    if (seen.has(arg)) {
      fail(`option "${arg}" may only be given once`);
    }
    seen.add(arg);

    const value = argv[i + 1];
    if (value === undefined || value.startsWith('--')) {
      fail(`option "${arg}" requires a value`);
    }
    values[arg] = value;
    i++;
  }

  return values;
}

function requireMeasurement(options, name) {
  const raw = options[name];
  if (raw === undefined) {
    fail(`missing required option "${name}"`);
  }
  const value = parseDecimal(raw);
  if (value === null) {
    fail(`option "${name}" must be a finite decimal number (received "${raw}")`);
  }
  if (value <= 0) {
    fail(`option "${name}" must be greater than 0 (received "${raw}")`);
  }
  return value;
}

// Despite the option name, this value is used directly as the extra
// fabric allowance in centimeters per side, and must be 0 through 100.
function requireEase(options) {
  const raw = options['--ease-percent'];
  if (raw === undefined) {
    return 5;
  }
  const value = parseDecimal(raw);
  if (value === null) {
    fail(`option "--ease-percent" must be a finite decimal number (received "${raw}")`);
  }
  if (value < 0 || value > 100) {
    fail(`option "--ease-percent" must be between 0 and 100 (received "${raw}")`);
  }
  return value;
}

function main() {
  const options = parseArgs(process.argv.slice(2));

  const widthCm = requireMeasurement(options, '--width-cm');
  const lengthCm = requireMeasurement(options, '--length-cm');
  const thicknessCm = requireMeasurement(options, '--thickness-cm');

  const easeCm = requireEase(options);

  const output = options['--output'] === undefined ? 'text' : options['--output'];
  if (output !== 'json' && output !== 'text') {
    fail('option "--output" must be either "json" or "text"');
  }

  // Fitted sheet: allowance on both sides, plus thickness on both sides.
  const fittedSheet = {
    widthCm: round(widthCm + 2 * (thicknessCm + easeCm)),
    lengthCm: round(lengthCm + 2 * (thicknessCm + easeCm)),
  };

  // Flat sheet: allowance on both sides, without the thickness.
  const flatSheet = {
    widthCm: round(widthCm + 2 * easeCm),
    lengthCm: round(lengthCm + 2 * easeCm),
  };

  if (output === 'json') {
    // Key order follows insertion order: fittedSheet, flatSheet, then widthCm/lengthCm.
    process.stdout.write(`${JSON.stringify({ fittedSheet, flatSheet }, null, 2)}\n`);
    return;
  }

  process.stdout.write(
    `Fitted sheet: ${fittedSheet.widthCm} x ${fittedSheet.lengthCm} cm\n` +
      `Flat sheet: ${flatSheet.widthCm} x ${flatSheet.lengthCm} cm\n`
  );
}

// Round to the nearest hundredth; trailing zeroes are dropped when the number
// is rendered (e.g. 210 rather than 210.00).
function round(value) {
  if (!Number.isFinite(value)) throw new Error('calculated dimensions must be finite');
  const [coefficient, exponent = '0'] = String(value).split('e');
  const shifted = Number(`${coefficient}e${Number(exponent) + 2}`);
  if (!Number.isFinite(shifted)) return value;
  return Number(`${Math.round(shifted)}e-2`);
}

try {
  main();
} catch (error) {
  // Never surface a stack trace; report a single-line error and exit 2.
  const detail = error && error.message ? error.message : String(error);
  process.stderr.write(`Error: ${oneLine(detail)}\n`);
  process.exit(2);
}
