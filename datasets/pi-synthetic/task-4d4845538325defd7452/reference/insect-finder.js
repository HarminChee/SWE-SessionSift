#!/usr/bin/env node
'use strict';

/**
 * insect-finder.js — read insect sightings from a CSV and list the big ones.
 *
 * Usage:
 *   node insect-finder.js <input.csv|-> [--min-mm NUMBER] [--format json|text]
 *
 *   <input.csv|->   Path to a CSV file, or "-" to read from standard input.
 *   --min-mm        Cutoff in millimetres (default 10). Only sightings at or
 *                   above this size are reported.
 *   --format        "json" (default) or "text".
 *   --help          Show this help.
 *
 * Examples:
 *   node insect-finder.js sightings.csv
 *   node insect-finder.js sightings.csv --min-mm 25
 *   node insect-finder.js sightings.csv --format text
 *   cat sightings.csv | node insect-finder.js - --min-mm 40
 *
 * JSON output (the default) has exactly these top-level keys:
 *   threshold_mm    the cutoff, as a number
 *   matches         [{ id, name, length_mm }], largest first
 *   excluded_count  records read from the input that fell below the cutoff
 *
 * CSV expectations:
 *   - Comma-separated only. Semicolons, tabs and pipes are read as ordinary
 *     text, not as separators.
 *   - The header must contain exactly id, name and length_mm, once each,
 *     in any order.
 *   - Quoted fields, embedded commas/newlines, doubled quotes, CRLF and a
 *     UTF-8 BOM are handled.
 *   - Every data row is validated; ids must be unique, names non-blank, and
 *     length_mm a non-negative decimal number (scientific notation allowed,
 *     no "mm"/"cm" suffix). Any problem is a fatal error, never a skip.
 *
 * Errors (unreadable or empty input, and bad command lines) print a single
 * "Error: ..." line to stderr and exit 1. No usage text, no stack traces.
 *
 * Exit codes:
 *   0  finished (even if nothing matched the cutoff)
 *   1  bad input or bad arguments
 */

const fsp = require('node:fs/promises');

const DEFAULT_MIN_MM = 10;
const DEFAULT_FORMAT = 'json';
const ALLOWED_FORMATS = ['text', 'json'];

const USAGE = `Usage: node insect-finder.js <input.csv|-> [--min-mm NUMBER] [--format json|text]

Find insects whose body length is at least a threshold (default: ${DEFAULT_MIN_MM} mm).`;

/* ------------------------------------------------------------------ *
 * Command line
 * ------------------------------------------------------------------ */

function parseArgs(argv) {
  const opts = { file: null, minMm: DEFAULT_MIN_MM, format: DEFAULT_FORMAT };
  if (argv.length === 1 && argv[0] === '--help') return { help: true };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];

    if (arg === '--help') {
      throw new UsageError('--help must be standalone');
    }

    // Positional argument: the input file, or "-" for stdin. A bare "-" is the
    // stdin marker, not an option; "--" ends option parsing.
    if (arg === '-' || !arg.startsWith('-')) {
      if (opts.file !== null) {
        throw new UsageError(`unexpected extra input: ${arg}`);
      }
      opts.file = arg;
      continue;
    }

    // Long/short option, either "--name value" or "--name=value".
    let name = arg;
    let value = null;
    const eq = arg.indexOf('=');
    if (arg.startsWith('--') && eq !== -1) {
      name = arg.slice(0, eq);
      value = arg.slice(eq + 1);
    }

    const needsValue = (n) => {
      if (value !== null) {
        if (value.trim() === '') throw new UsageError(`${n} requires a value`);
        return value;
      }
      const next = argv[i + 1];
      // A bare "-" is the stdin marker and a number like "-5" is a value, so
      // only genuinely non-numeric option-looking tokens count as missing.
      const looksLikeOption =
        next !== undefined &&
        next !== '-' &&
        next.startsWith('-') &&
        !/^-(?:\d|\.\d|Infinity|NaN)/.test(next);
      if (next === undefined || looksLikeOption) throw new UsageError(`${n} requires a value`);
      i += 1;
      return next;
    };

    switch (name) {
      case '--min-mm': {
        const raw = needsValue(name);
        const parsed = Number(raw.trim());
        // 0 is valid; negatives, non-numeric and non-finite values are not.
        if (!LENGTH_PATTERN.test(raw.trim()) || !Number.isFinite(parsed) || parsed < 0) {
          throw new UsageError(`Invalid --min-mm value: ${JSON.stringify(raw.trim())}`);
        }
        opts.minMm = parsed;
        break;
      }
      case '--format': {
        const raw = needsValue(name);
        if (!ALLOWED_FORMATS.includes(raw)) {
          throw new UsageError(`Unsupported format: ${JSON.stringify(raw)}`);
        }
        opts.format = raw;
        break;
      }
      default:
        throw new UsageError(`Unknown option: ${arg}`);
    }
  }

  if (opts.file === null) {
    throw new UsageError('Missing input CSV path');
  }
  return opts;
}

class UsageError extends Error {}
class InputError extends Error {}

/* ------------------------------------------------------------------ *
 * Reading input
 * ------------------------------------------------------------------ */

async function readStdin() {
  return new Promise((resolve, reject) => {
    const chunks = [];
    process.stdin.on('data', (chunk) => chunks.push(chunk));
    process.stdin.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    process.stdin.on('error', reject);
  });
}

async function readInput(file) {
  if (file === '-') {
    if (process.stdin.isTTY) {
      throw new Error('no input: stdin is a terminal. Pipe a CSV in, or pass a file path.');
    }
    return readStdin();
  }
  return fsp.readFile(file, 'utf8');
}

/* ------------------------------------------------------------------ *
 * CSV parsing
 * ------------------------------------------------------------------ */

/* The only separator we accept. Quoted commas are handled by parseCsv. */
const DELIMITER = ',';

/* The three headings a valid CSV must have, once each, in any order. */
const REQUIRED_HEADERS = ['id', 'name', 'length_mm'];

function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;
  let closedQuote = false;
  let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; // skip UTF-8 BOM

  while (i < text.length) {
    const ch = text[i];

    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i += 2;
          continue;
        }
        inQuotes = false;
        closedQuote = true;
        i += 1;
        continue;
      }
      field += ch;
      i += 1;
      continue;
    }

    if (closedQuote && ![DELIMITER, '\r', '\n'].includes(ch)) {
      throw new InputError('invalid CSV: text after closing quote');
    }
    if (ch === '"' && field === '' && !closedQuote) {
      field = '';
      inQuotes = true;
      i += 1;
      continue;
    }
    if (ch === DELIMITER) {
      row.push(field);
      field = '';
      closedQuote = false;
      i += 1;
      continue;
    }
    if (ch === '\r') {
      i += 1;
      continue;
    }
    if (ch === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
      closedQuote = false;
      i += 1;
      continue;
    }
    if (ch === '"') throw new InputError('invalid CSV: quote in unquoted field');
    field += ch;
    i += 1;
  }

  if (inQuotes) throw new InputError('invalid CSV: unterminated quoted field');
  if (field !== '' || row.length > 0) {
    row.push(field);
    rows.push(row);
  }

  // Drop trailing blank lines.
  return rows.filter((r) => !(r.length === 1 && r[0].trim() === ''));
}

/* The header must be exactly id, name and length_mm, once each, in any
 * order. Surrounding whitespace and letter case are ignored; the set of
 * headings is not. */
function readHeader(row) {
  const cells = row;
  const counts = new Map();
  for (const cell of cells) counts.set(cell, (counts.get(cell) ?? 0) + 1);

  const isValid =
    cells.length === REQUIRED_HEADERS.length &&
    REQUIRED_HEADERS.every((heading) => counts.get(heading) === 1);

  if (!isValid) {
    const found = cells.length === 0 ? 'none' : cells.map((c) => `"${c}"`).join(', ');
    throw new InputError(
      `invalid CSV header: expected exactly id, name, and length_mm (found: ${found})`
    );
  }

  return {
    idIndex: cells.indexOf('id'),
    nameIndex: cells.indexOf('name'),
    lengthIndex: cells.indexOf('length_mm'),
  };
}

/* A length must be a plain non-negative decimal number, optionally in
 * scientific notation. Unit suffixes ("10mm", "5cm") are rejected rather
 * than interpreted. Anything non-finite (1e999, Infinity, NaN) is rejected.
 * Returns null for every unusable value. */
const LENGTH_PATTERN = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

function parseLengthMm(raw) {
  if (raw === undefined || raw === null) return null;
  const cleaned = String(raw).trim();
  if (!LENGTH_PATTERN.test(cleaned)) return null;
  const value = Number(cleaned);
  if (!Number.isFinite(value) || value < 0) return null;
  return value;
}

/* Turn raw rows into records. Every data row is checked, and the first
 * problem we find is fatal: bad rows are never quietly skipped. */
function buildRecords(rows) {
  if (rows.length === 0) return { records: [] };

  const { idIndex, nameIndex, lengthIndex } = readHeader(rows[0]);
  const dataRows = rows.slice(1);
  const problems = [];
  const records = [];
  const firstSeenById = new Map(); // id -> line where it first appeared

  dataRows.forEach((row, idx) => {
    const line = idx + 2; // row 1 is the header

    if (row.length !== REQUIRED_HEADERS.length) {
      problems.push(
        `line ${line}: expected ${REQUIRED_HEADERS.length} values (id, name, length_mm), got ${row.length}`
      );
      return;
    }

    const id = (row[idIndex] ?? '').trim();
    const name = (row[nameIndex] ?? '').trim();
    const rawLength = (row[lengthIndex] ?? '').trim();

    if (id === '') {
      problems.push(`line ${line}: ID must not be blank`);
    } else if (firstSeenById.has(id)) {
      problems.push(
        `line ${line}: Duplicate ID "${id}" (first seen on line ${firstSeenById.get(id)})`
      );
    } else {
      firstSeenById.set(id, line);
    }

    if (name === '') problems.push(`line ${line}: name must not be blank`);

    const lengthMm = parseLengthMm(rawLength);
    if (lengthMm === null) {
      problems.push(
        rawLength === ''
          ? `line ${line}: Invalid length_mm: value must not be blank`
          : `line ${line}: Invalid length_mm: expected a non-negative number, got "${rawLength}"`
      );
      return;
    }

    records.push({ id, name, length_mm: lengthMm, line });
  });

  if (problems.length > 0) {
    const shown = problems.slice(0, 5);
    const extra = problems.length - shown.length;
    throw new InputError(
      `invalid CSV: ${shown.join('; ')}${extra > 0 ? `; and ${extra} more problem${extra === 1 ? '' : 's'}` : ''}`
    );
  }

  return { records };
}

/* ------------------------------------------------------------------ *
 * Selecting + sorting
 * ------------------------------------------------------------------ */

function selectBig(records, minMm) {
  return records
    .filter((record) => record.length_mm >= minMm)
    .sort((a, b) => {
      if (b.length_mm !== a.length_mm) return b.length_mm - a.length_mm; // largest first
      if (a.id !== b.id) return a.id < b.id ? -1 : 1;                     // then ID A -> Z
      return a.line - b.line;
    });
}

/* ------------------------------------------------------------------ *
 * Output
 * ------------------------------------------------------------------ */

const formatNumber = (n) => String(n);

/* The text format is a fixed set of lines: no padding, no extra columns. */
function renderText(matches, excludedCount, minMm) {
  const lines = [];
  lines.push(`Threshold: ${formatNumber(minMm)} mm`);
  lines.push(`Found: ${matches.length}`);
  lines.push('ID | Name | Length (mm)');
  for (const record of matches) {
    lines.push(`${record.id} | ${record.name} | ${formatNumber(record.length_mm)}`);
  }
  lines.push(`Excluded: ${excludedCount}`);
  return lines.join('\n');
}

function renderJson(matches, excludedCount, minMm) {
  return JSON.stringify(
    {
      threshold_mm: minMm,
      matches: matches.map((record) => ({
        id: record.id,
        name: record.name,
        length_mm: record.length_mm,
      })),
      excluded_count: excludedCount,
    },
    null,
    2
  );
}

/* ------------------------------------------------------------------ *
 * Main
 * ------------------------------------------------------------------ */

async function main(argv) {
  let opts;
  try {
    opts = parseArgs(argv);
  } catch (error) {
    if (error instanceof UsageError) {
      process.stderr.write(`Error: ${error.message}\n`);
      return 1;
    }
    throw error;
  }

  if (opts.help) {
    process.stdout.write(`${USAGE}\n`);
    return 0;
  }

  let text;
  try {
    text = await readInput(opts.file);
  } catch (error) {
    process.stderr.write(
      `Error: could not read ${opts.file === '-' ? 'stdin' : opts.file}: ${error.message}\n`
    );
    return 1;
  }

  if (text.trim() === '') {
    process.stderr.write(`Error: no data in ${opts.file === '-' ? 'stdin' : opts.file}\n`);
    return 1;
  }

  let rows;
  let records;
  try {
    rows = parseCsv(text);
    ({ records } = buildRecords(rows));
  } catch (error) {
    if (error instanceof InputError) {
      process.stderr.write(`Error: ${error.message}\n`);
      return 1;
    }
    throw error;
  }
  const matches = selectBig(records, opts.minMm);

  const output =
    opts.format === 'json'
      ? renderJson(matches, records.length - matches.length, opts.minMm)
      : renderText(matches, records.length - matches.length, opts.minMm);

  process.stdout.write(`${output}\n`);
  return 0;
}

if (require.main === module) {
  main(process.argv.slice(2))
    .then((code) => {
      process.exitCode = code;
    })
    .catch((error) => {
      const message = error && error.message ? error.message : String(error);
      process.stderr.write(`Error: ${message}\n`);
      process.exitCode = 1;
    });
}

module.exports = { parseCsv, buildRecords, selectBig, readHeader };
