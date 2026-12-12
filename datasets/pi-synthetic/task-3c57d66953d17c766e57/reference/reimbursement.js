'use strict';

/**
 * Reimbursement assessment.
 *
 * Library only: no CLI, no side effects on require.
 *
 *   const { assessReimbursement } = require('./reimbursement.js');
 *
 *   assessReimbursement(request, policy) -> {
 *     employeeId,          // trimmed
 *     purpose,             // trimmed
 *     amountCents,
 *     currency,            // trimmed and upper-cased
 *     receiptProvided,     // normalised to a real boolean
 *     status: 'approved' | 'partial' | 'denied',
 *     approvedAmountCents: number,
 *     reasons: string[]
 *   }
 *
 * The result carries exactly those eight fields. Neither `request` nor `policy`
 * is ever modified; the cleaned values appear only in the returned object.
 *
 * ---------------------------------------------------------------------------
 * Validation: throw, do not deny
 * ---------------------------------------------------------------------------
 * A malformed argument is a programming error, not a claim outcome, so it
 * throws a `TypeError` whose `code` is `INVALID_REQUEST` rather than returning
 * a denial. Eligibility problems (an unsupported currency, a missing receipt,
 * an over-limit amount) are still reported as ordinary denials and partials.
 *
 * Required and checked:
 *   request, policy   non-null objects, and not arrays
 *   employeeId        string, non-empty after trimming
 *   purpose           string, non-empty after trimming
 *   amountCents       positive safe integer
 *   currency          exactly three ASCII letters after trimming
 *   maxAmountCents    positive safe integer
 *   receiptRequiredFromCents
 *                     safe integer, not negative. The cutoff is inclusive: a
 *                     claim needs a receipt once amountCents >=
 *                     receiptRequiredFromCents. A cutoff of 0 is a real cutoff,
 *                     so every positive claim needs a receipt.
 *   allowedCurrencies array of currency codes. Every entry must be a valid
 *                     three-letter code: one bad entry rejects the whole
 *                     policy, and an empty array is an error.
 *
 * Optional:
 *   receiptProvided   if present, a real boolean. Presence means the property
 *                     exists on the request, so an explicit
 *                     `receiptProvided: undefined` is a supplied value that is
 *                     not a boolean and is an error. Only a request without the
 *                     property at all defaults to false.
 *
 * ---------------------------------------------------------------------------
 * Assessment
 * ---------------------------------------------------------------------------
 * All three policy checks are evaluated on every call; none short-circuits.
 * Each applicable reason is collected, always in this fixed order:
 *
 *   1. UNSUPPORTED_CURRENCY  currency is not in policy.allowedCurrencies
 *   2. RECEIPT_REQUIRED     amountCents >= receiptRequiredFromCents, with no
 *                           receipt. The comparison is inclusive, so a cutoff
 *                           of 0 applies to every claim (amounts are positive).
 *   3. AMOUNT_EXCEEDS_LIMIT amountCents > maxAmountCents
 *
 * Status is then decided from the reasons collected, most severe first:
 *
 *   UNSUPPORTED_CURRENCY or RECEIPT_REQUIRED -> denied,  0 paid
 *   AMOUNT_EXCEEDS_LIMIT alone               -> partial,  policy.maxAmountCents
 *   no reasons                               -> approved, the full amountCents
 *
 * Consequences of this ordering, deliberately:
 *   - Denial outranks partial, so a claim both over the limit and missing a
 *     receipt is denied at 0 while still reporting every reason that applied.
 *   - `reasons` is a complete list, not a diagnosis of the outcome. A denial
 *     can carry AMOUNT_EXCEEDS_LIMIT; a partial carries it alone.
 *   - The receipt threshold only gates approval; it never reduces a payment. A
 *     claim that arrives with a receipt is paid in full no matter how far above
 *     the threshold it is, and is never given RECEIPT_REQUIRED.
 *   - A claim over the limit is paid exactly the policy max, not the request
 *     amount and not the receipt threshold.
 *   - A claim exactly at maxAmountCents is within the limit and is not flagged;
 *     the limit comparison is strict.
 *   - A claim exactly at a positive threshold does require a receipt; the
 *     threshold comparison is inclusive. A cutoff of 0 is treated the same way,
 *     so every positive claim requires a receipt, and only a zero-amount claim
 *     would fall below it. In practice the two are indistinguishable because
 *     a zero amount is rejected by validation.
 *   - Reasons are never duplicated, and an approval carries an empty array.
 */

const STATUS = {
  APPROVED: 'approved',
  PARTIAL: 'partial',
  DENIED: 'denied',
};

const REASON = {
  UNSUPPORTED_CURRENCY: 'UNSUPPORTED_CURRENCY',
  RECEIPT_REQUIRED: 'RECEIPT_REQUIRED',
  AMOUNT_EXCEEDS_LIMIT: 'AMOUNT_EXCEEDS_LIMIT',
};

const INVALID_REQUEST = 'INVALID_REQUEST';

/**
 * Reasons that deny on their own, in the order they are collected. The status
 * is derived from the collected list so the two can never disagree.
 */
const DENIAL_REASONS = [REASON.UNSUPPORTED_CURRENCY, REASON.RECEIPT_REQUIRED];

/** Exactly three ASCII letters, i.e. ISO 4217-shaped, no digits or symbols. */
const CURRENCY_PATTERN = /^[A-Za-z]{3}$/;

function fail(message) {
  const error = new TypeError(message);
  error.code = INVALID_REQUEST;
  return error;
}

/** A real object: not null, not an array, not a primitive. */
function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function requiredString(value, label) {
  if (typeof value !== 'string') {
    throw fail(`${label} must be a string`);
  }
  const trimmed = value.trim();
  if (trimmed === '') {
    throw fail(`${label} must not be empty`);
  }
  return trimmed;
}

/** A positive integer number of cents. */
function positiveCents(value, label) {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value <= 0) {
    throw fail(`${label} must be a positive safe integer number of cents`);
  }
  return value;
}

/** An integer number of cents that may be 0 but never negative. */
function nonNegativeCents(value, label) {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) {
    throw fail(`${label} must be a safe integer number of cents that is not negative`);
  }
  return value;
}

/** Trims, checks the three-letter shape, and upper-cases. */
function currencyCode(value, label) {
  const text = requiredString(value, label);
  if (!CURRENCY_PATTERN.test(text)) {
    throw fail(`${label} must be exactly three ASCII letters`);
  }
  return text.toUpperCase();
}

function assessReimbursement(request, policy) {
  if (!isObject(request)) {
    throw fail('request must be an object');
  }
  if (!isObject(policy)) {
    throw fail('policy must be an object');
  }

  // --- Clean and validate -------------------------------------------------
  const employeeId = requiredString(request.employeeId, 'request.employeeId');
  const purpose = requiredString(request.purpose, 'request.purpose');
  const currency = currencyCode(request.currency, 'request.currency');
  const amountCents = positiveCents(request.amountCents, 'request.amountCents');

  // Presence, not value: `receiptProvided: undefined` was supplied and is not
  // a boolean, so it is an error. Only a missing property defaults to false.
  let receiptProvided = false;
  if (Object.prototype.hasOwnProperty.call(request, 'receiptProvided')) {
    if (typeof request.receiptProvided !== 'boolean') {
      throw fail('request.receiptProvided must be a boolean when supplied');
    }
    receiptProvided = request.receiptProvided;
  }

  const maxAmountCents = positiveCents(policy.maxAmountCents, 'policy.maxAmountCents');
  const receiptRequiredFromCents = nonNegativeCents(
    policy.receiptRequiredFromCents,
    'policy.receiptRequiredFromCents'
  );

  if (!Array.isArray(policy.allowedCurrencies)) {
    throw fail('policy.allowedCurrencies must be an array');
  }
  // Every entry must be a valid code; one bad entry rejects the whole policy.
  const allowedCurrencies = new Set();
  policy.allowedCurrencies.forEach((entry, index) => {
    if (typeof entry !== 'string') {
      throw fail(`policy.allowedCurrencies[${index}] must be a three-letter currency code`);
    }
    const trimmed = entry.trim();
    if (!CURRENCY_PATTERN.test(trimmed)) {
      throw fail(
        `policy.allowedCurrencies[${index}] must be exactly three ASCII letters`
      );
    }
    allowedCurrencies.add(trimmed.toUpperCase());
  });
  if (allowedCurrencies.size === 0) {
    throw fail('policy.allowedCurrencies must contain at least one currency code');
  }

  // --- Collect every applicable reason, in the documented order -------------
  const reasons = [];

  if (!allowedCurrencies.has(currency)) {
    reasons.push(REASON.UNSUPPORTED_CURRENCY);
  }

  // The cutoff is inclusive and 0 is a real cutoff, so with a positive
  // amountCents the receipt requirement always applies at a cutoff of 0.
  if (amountCents >= receiptRequiredFromCents && !receiptProvided) {
    reasons.push(REASON.RECEIPT_REQUIRED);
  }

  if (amountCents > maxAmountCents) {
    reasons.push(REASON.AMOUNT_EXCEEDS_LIMIT);
  }

  // --- Decide status from the collected reasons -----------------------------
  if (reasons.some((reason) => DENIAL_REASONS.includes(reason))) {
    return build(employeeId, purpose, amountCents, currency, receiptProvided, STATUS.DENIED, 0, reasons);
  }
  if (reasons.includes(REASON.AMOUNT_EXCEEDS_LIMIT)) {
    return build(employeeId, purpose, amountCents, currency, receiptProvided, STATUS.PARTIAL, maxAmountCents, reasons);
  }
  return build(employeeId, purpose, amountCents, currency, receiptProvided, STATUS.APPROVED, amountCents, reasons);
}

function build(employeeId, purpose, amountCents, currency, receiptProvided, status, approvedAmountCents, reasons) {
  return {
    employeeId,
    purpose,
    amountCents,
    currency,
    receiptProvided,
    status,
    approvedAmountCents,
    reasons,
  };
}

module.exports = {
  assessReimbursement,
  STATUS,
  REASON,
  INVALID_REQUEST,
};
