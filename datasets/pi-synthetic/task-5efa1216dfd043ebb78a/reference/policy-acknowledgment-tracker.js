'use strict';

/**
 * policy-acknowledgment-tracker.js
 *
 * In-memory tracker of which policies each user has acknowledged.
 * No CLI, no external dependencies, plain CommonJS.
 *
 *   const { PolicyAcknowledgmentTracker } = require('./policy-acknowledgment-tracker');
 *   const tracker = new PolicyAcknowledgmentTracker();
 *   tracker.acknowledge(' p-1 ', ' u-1 ', { version: 3 });
 *   tracker.status('p-1', 'u-1');
 *   // { policyId: 'p-1', userId: 'u-1', acknowledged: true,
 *   //   acknowledgedAt: '2023-11-14T22:13:20.000Z' }
 *   tracker.status('p-1', 'u-2').acknowledged;      // false
 *   tracker.outstanding('u-1', ['p-1', 'p-2']);    // ['p-2']
 *   tracker.acknowledgements('u-1');               // [{ policyId, userId, acknowledgedAt, metadata }]
 *
 * Every operation is scoped to a userId; one user acknowledging a policy does
 * not acknowledge it for anyone else.
 *
 * Behaviour contract:
 *  - Records are keyed by (userId, policyId). Both ids are trimmed; a non-string
 *    or blank (empty/whitespace-only) id throws TypeError.
 *  - `status` returns an object, never a bare string:
 *      { policyId, userId, acknowledged: boolean, acknowledgedAt: string | null }
 *    `acknowledgedAt` is null exactly when `acknowledged` is false.
 *  - `acknowledge()` is fully idempotent. The FIRST call fixes acknowledgedAt and
 *    metadata; later calls return that original record untouched — same
 *    timestamp, same metadata, even if new metadata is supplied. The clock is
 *    consulted only on the first acknowledgment.
 *  - `now` must return a Date (an invalid Date is a TypeError too). This makes
 *    tests deterministic: new PolicyAcknowledgmentTracker({ now: () => new Date(0) }).
 *    The clock is read and validated on the first acknowledgment of a given
 *    (user, policy) pair only, and always before any state is stored, so a bad
 *    clock raises TypeError without leaving a partial record behind.
 *  - `metadata` must be a true plain object (prototype is Object.prototype or
 *    null). Arrays, null, Dates, functions and class instances throw TypeError.
 *    It is copied shallowly on the way in and on the way out.
 *  - `outstanding(userId, policyIds)` filters the list you give it, since the
 *    tracker knows no policy catalogue. `policyIds` is required and must be an
 *    array. Returns unacknowledged ids in first-occurrence order with duplicates
 *    dropped; ids are trimmed before the comparison.
 *  - `acknowledgements(userId)` returns copies, oldest acknowledgment first.
 *  - `forget(policyId, userId)` removes only that one (user, policy) pair; the
 *    same policy stays acknowledged for every other user, as do the user's other
 *    policies. True if the pair existed.
 *  - State is in memory only and is lost on process exit.
 */

/** Convenience constants; `status()` itself returns an object, not a string. */
const STATUS = Object.freeze({
  ACKNOWLEDGED: 'acknowledged',
  OUTSTANDING: 'outstanding',
});

/** Trim an id, rejecting non-strings and blanks. */
function normalizeId(value, label) {
  if (typeof value !== 'string') {
    throw new TypeError(`${label} must be a string`);
  }
  const trimmed = value.trim();
  if (trimmed === '') {
    throw new TypeError(`${label} must not be blank`);
  }
  return trimmed;
}

/** Validate a true plain object and return a shallow copy of it. */
function copyMetadata(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError('metadata must be a plain object');
  }
  const proto = Object.getPrototypeOf(value);
  if (proto !== null && proto !== Object.prototype) {
    throw new TypeError('metadata must be a plain object');
  }
  return { ...value };
}

class PolicyAcknowledgmentTracker {
  /**
   * @param {object} [options]
   * @param {() => Date} [options.now] Clock returning a Date; default Date => new Date().
   */
  constructor(options = {}) {
    const { now } = options;
    if (now !== undefined && typeof now !== 'function') {
      throw new TypeError('options.now must be a function returning a Date');
    }
    /** @type {Map<string, Map<string, {acknowledgedAtMs: number, metadata: object}>>} */
    this._byUser = new Map();
    this._now = now || (() => new Date());
  }

  /**
   * Record an acknowledgment of a policy by a user. Idempotent.
   * @param {string} policyId
   * @param {string} userId
   * @param {object} [metadata] plain object, copied shallowly
   * @returns {{policyId: string, userId: string, acknowledgedAt: string, metadata: object}}
   */
  acknowledge(policyId, userId, metadata = {}) {
    const policy = normalizeId(policyId, 'policyId');
    const user = normalizeId(userId, 'userId');
    const stored = copyMetadata(metadata);

    const records = this._records(user);
    const existing = records.get(policy);
    if (existing) {
      // Fully idempotent: first timestamp and first metadata are preserved and
      // the clock is not read.
      return this._view(policy, user, existing);
    }

    // Validate the clock BEFORE touching any internal state, so a bad clock
    // cannot leave a half-created user record behind.
    const acknowledgedAtMs = this._timestamp();

    this._userRecords(user).set(policy, { acknowledgedAtMs, metadata: stored });
    return this._view(policy, user, { acknowledgedAtMs, metadata: stored });
  }

  /**
   * @param {string} policyId
   * @param {string} userId
   * @returns {{policyId: string, userId: string, acknowledged: boolean, acknowledgedAt: string|null}}
   */
  status(policyId, userId) {
    const policy = normalizeId(policyId, 'policyId');
    const user = normalizeId(userId, 'userId');
    const record = this._records(user).get(policy);
    return {
      policyId: policy,
      userId: user,
      acknowledged: Boolean(record),
      acknowledgedAt: record ? new Date(record.acknowledgedAtMs).toISOString() : null,
    };
  }

  /**
   * Which of the given policies this user has NOT acknowledged.
   * @param {string} userId
   * @param {string[]} policyIds required; a non-array (including no argument) is a TypeError
   * @returns {string[]} unacknowledged ids in first-occurrence order, duplicates dropped
   */
  outstanding(userId, policyIds) {
    const user = normalizeId(userId, 'userId');
    if (!Array.isArray(policyIds)) {
      throw new TypeError('policyIds must be an array of policy ids');
    }
    const records = this._records(user);
    const seen = new Set();
    const result = [];
    for (const policyId of policyIds) {
      const policy = normalizeId(policyId, 'policyId');
      if (seen.has(policy)) continue; // keep first occurrence only
      seen.add(policy);
      if (!records.has(policy)) result.push(policy);
    }
    return result;
  }

  /**
   * All of this user's acknowledgments, oldest first.
   * @param {string} userId
   * @returns {Array<{policyId: string, userId: string, acknowledgedAt: string, metadata: object}>}
   */
  acknowledgements(userId) {
    const user = normalizeId(userId, 'userId');
    return [...this._records(user).entries()]
      .sort((a, b) => a[1].acknowledgedAtMs - b[1].acknowledgedAtMs)
      .map(([policy, record]) => this._view(policy, user, record));
  }

  /**
   * Drop one user's acknowledgment of a policy.
   * @param {string} policyId
   * @param {string} userId
   * @returns {boolean}
   */
  forget(policyId, userId) {
    const policy = normalizeId(policyId, 'policyId');
    const user = normalizeId(userId, 'userId');
    const records = this._records(user);
    const removed = records.delete(policy);
    if (removed && records.size === 0) this._byUser.delete(user);
    return removed;
  }

  /**
   * Number of acknowledgments. With a userId: that user's count; without: total pairs.
   * @param {string} [userId]
   */
  size(userId) {
    if (userId === undefined) {
      let total = 0;
      for (const records of this._byUser.values()) total += records.size;
      return total;
    }
    return this._records(normalizeId(userId, 'userId')).size;
  }

  /** Discard all state. */
  clear() {
    this._byUser.clear();
  }

  /** Read the clock; it must yield a valid Date. */
  _timestamp() {
    const value = this._now();
    if (!(value instanceof Date)) {
      throw new TypeError('now() must return a Date');
    }
    const ms = value.getTime();
    if (!Number.isFinite(ms)) {
      throw new TypeError('now() must return a valid Date');
    }
    return ms;
  }

  _records(userId) {
    return this._byUser.get(userId) || new Map();
  }

  /** Lookup that creates and stores the user's map on first write. */
  _userRecords(userId) {
    let records = this._byUser.get(userId);
    if (!records) {
      records = new Map();
      this._byUser.set(userId, records);
    }
    return records;
  }

  _view(policyId, userId, record) {
    return {
      policyId,
      userId,
      acknowledgedAt: new Date(record.acknowledgedAtMs).toISOString(),
      metadata: { ...record.metadata },
    };
  }
}

PolicyAcknowledgmentTracker.STATUS = STATUS;

module.exports = { PolicyAcknowledgmentTracker };
