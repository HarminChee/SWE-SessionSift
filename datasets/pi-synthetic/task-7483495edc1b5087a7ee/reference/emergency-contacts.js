#!/usr/bin/env node
'use strict';

/**
 * emergency-contacts.js
 *
 * Usage: node emergency-contacts.js <input.json>
 *
 * Reads a JSON file of travelers and writes a compact JSON document
 * (single line, terminated by a newline) grouping travelers by destination.
 *
 * Expected input (one JSON object):
 *
 *   {
 *     "travelers": [
 *       {
 *         "id": "TRV-001",
 *         "name": "Example Traveler",
 *         "destination": "Tokyo Office",
 *         "contacts": [
 *           { "name": "Example Contact", "relationship": "partner", "phone": "+1 202 555 0101" }
 *         ]
 *       }
 *     ]
 *   }
 *
 * Traveler requirements: non-empty text `id`, `name`, `destination`,
 * and a `contacts` array. Contact requirements: non-empty text `name`,
 * `relationship`, `phone`, where `relationship` is one of
 * partner, parent, sibling, friend, other (matched case-insensitively).
 *
 * Phone numbers: spaces, parentheses, periods and hyphens are removed and
 * the text is trimmed. What remains must be 7 to 15 digits, optionally
 * preceded by a single leading plus sign.
 *
 * Output shape:
 *   {"destinations":[{"destination":"...","travelers":[{"id":"...","name":"...",
 *    "contacts":[{"name":"...","relationship":"...","phone":"..."}]}]}]}
 *
 * Errors go to stderr as `Error: <path or usage>: <detail>`, stdout stays
 * empty, and the exit status is 1. Success writes the document plus a
 * newline to stdout, nothing to stderr, and exits 0.
 */

const fs = require('fs');

const USAGE = 'Error: usage: node emergency-contacts.js <input.json>';

const RELATIONSHIPS = ['partner', 'parent', 'sibling', 'friend', 'other'];

/** A failure to report as a single `Error: <path or usage>: <detail>` line. */
class ReportableError extends Error {
  constructor(line) {
    super(line);
    this.line = line;
  }
}

// ---------------------------------------------------------------- validation

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

const describe = (value) => {
  if (value === undefined) return 'nothing';
  if (value === null) return 'null';
  if (Array.isArray(value)) return 'an array';
  if (typeof value === 'object') return 'an object';
  if (typeof value === 'string') return JSON.stringify(value);
  return String(value);
};

const fail = (path, detail) => {
  throw new ReportableError(`Error: ${path}: ${detail}`);
};

/** Required field: must be a string with something other than whitespace. */
const text = (value, at, field) => {
  if (typeof value !== 'string' || value.trim() === '') {
    fail(`${at}.${field}`, `expected non-empty text, got ${describe(value)}`);
  }
  return value.trim();
};

/**
 * Required phone number: strip spaces, parentheses, periods and hyphens,
 * then trim. The remainder must be 7-15 digits with at most one leading '+'.
 */
const phone = (value, at) => {
  if (typeof value !== 'string' || value.trim() === '') {
    fail(`${at}.phone`, `expected non-empty text, got ${describe(value)}`);
  }

  const digits = value.replace(/[ ().-]/g, '').trim();

  if (!/^\+?\d{7,15}$/.test(digits)) {
    fail(`${at}.phone`, 'expected 7 to 15 digits with an optional leading +');
  }

  return digits;
};

const parseContact = (raw, at) => {
  if (!isObject(raw)) {
    fail(at, `expected an object, got ${describe(raw)}`);
  }

  const relationship = text(raw.relationship, at, 'relationship').toLowerCase();
  if (!RELATIONSHIPS.includes(relationship)) {
    fail(`${at}.relationship`, `expected one of ${RELATIONSHIPS.join(', ')}, got ${describe(raw.relationship)}`);
  }

  return {
    name: text(raw.name, at, 'name'),
    relationship,
    phone: phone(raw.phone, at),
  };
};

const parseTraveler = (raw, at) => {
  if (!isObject(raw)) {
    fail(at, `expected an object, got ${describe(raw)}`);
  }

  const id = text(raw.id, at, 'id');
  const name = text(raw.name, at, 'name');
  const destination = text(raw.destination, at, 'destination');

  if (!Array.isArray(raw.contacts)) {
    fail(`${at}.contacts`, `expected an array, got ${describe(raw.contacts)}`);
  }

  return {
    id,
    name,
    destination,
    contacts: raw.contacts.map((contact, i) => parseContact(contact, `${at}.contacts[${i}]`)),
  };
};

const parse = (data) => {
  if (!isObject(data)) {
    fail('input', `expected a JSON object, got ${describe(data)}`);
  }
  if (!Array.isArray(data.travelers)) {
    fail('input.travelers', `expected an array, got ${describe(data.travelers)}`);
  }
  return data.travelers.map((traveler, i) => parseTraveler(traveler, `travelers[${i}]`));
};

// ------------------------------------------------------------------- output

/** Case-insensitive name comparison. */
const byName = (a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' });

const byNameThenId = (a, b) => byName(a.name, b.name) || a.id.localeCompare(b.id);

const byRelationshipThenNameThenPhone = (a, b) => {
  const rank = RELATIONSHIPS.indexOf(a.relationship) - RELATIONSHIPS.indexOf(b.relationship);
  if (rank !== 0) return rank;
  return byName(a.name, b.name) || byName(a.phone, b.phone);
};

/**
 * Within one traveler, a repeated phone number counts as the same contact: a
 * leading '+' is not significant. The entry with the earliest relationship in
 * RELATIONSHIPS wins; on equal priority the first one encountered is kept.
 */
const dedupeContacts = (contacts) => {
  const best = new Map(); // phone without '+' -> { rank, contact }

  for (const contact of contacts) {
    const key = contact.phone.replace(/^\+/, '');
    const rank = RELATIONSHIPS.indexOf(contact.relationship);
    const current = best.get(key);
    if (!current || rank < current.rank) best.set(key, { rank, contact });
  }

  return [...best.values()].map((entry) => entry.contact);
};

/** Group travelers by destination into the required output document. */
const build = (travelers) => {
  // Destinations that differ only in case are one group, labelled with the
  // first trimmed spelling encountered.
  const groups = new Map();
  for (const traveler of travelers) {
    const key = traveler.destination.toLowerCase();
    if (!groups.has(key)) groups.set(key, { destination: traveler.destination, travelers: [] });
    groups.get(key).travelers.push(traveler);
  }

  return {
    destinations: [...groups.values()]
      .sort((a, b) => byName(a.destination, b.destination))
      .map((group) => ({
        destination: group.destination,
        travelers: [...group.travelers].sort(byNameThenId).map((traveler) => ({
          id: traveler.id,
          name: traveler.name,
          contacts: dedupeContacts(traveler.contacts)
            .sort(byRelationshipThenNameThenPhone)
            .map((contact) => ({
              name: contact.name,
              relationship: contact.relationship,
              phone: contact.phone,
            })),
        })),
      })),
  };
};

// ---------------------------------------------------------------------- main

const main = (argv) => {
  if (argv.length !== 1) {
    process.stderr.write(USAGE + '\n');
    return 1;
  }

  const file = argv[0];

  if (file === '-h' || file === '--help') {
    // Usage text belongs to the error contract: stderr, exit 1.
    process.stderr.write(USAGE + '\n');
    return 1;
  }

  let raw;
  try {
    raw = fs.readFileSync(file, 'utf8');
  } catch (err) {
    process.stderr.write(`Error: ${file}: cannot read file: ${err.message}\n`);
    return 1;
  }

  let data;
  try {
    data = JSON.parse(raw);
  } catch (err) {
    process.stderr.write(`Error: invalid JSON: ${err.message}\n`);
    return 1;
  }

  let document;
  try {
    document = JSON.stringify(build(parse(data)));
  } catch (err) {
    if (err instanceof ReportableError) {
      process.stderr.write(err.line + '\n');
      return 1;
    }
    throw err;
  }

  process.stdout.write(document + '\n');
  return 0;
};

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}
