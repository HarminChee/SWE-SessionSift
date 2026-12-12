'use strict';

/**
 * workload-digest.js
 *
 * Summarises a day of task records for daily reporting.
 *
 * Usage:
 *   const { buildDigest, formatDigest } = require('./workload-digest.js');
 *   console.log(formatDigest(buildDigest(tasks, '2026-09-28')));
 *
 * tasks: array of { name: string, project: string, minutes: number, done: boolean }
 * date:  'YYYY-MM-DD'
 *
 * Validation is strict and total. A task record must be a non-null, non-array
 * object whose four declared fields each have the declared type; anything else
 * throws a TypeError addressed as `tasks[i]`. Bad dates - including impossible
 * calendar dates such as 2025-02-29 or 2026-13-45 - throw a TypeError
 * prefixed `date `. Nothing is coerced and no field is optional. Fields beyond
 * the four required ones are ignored, not rejected.
 *
 * Returns { date, totalMinutes, completedMinutes, completionRate,
 *           projects, longestTask }
 *   projects     [{ name, totalMinutes, completedMinutes, completionRate }]
 *                grouped by trimmed project name, sorted alphabetically
 *   longestTask  { name, project, minutes } for the longest single task,
 *                or null when there are no tasks; ties go to the earliest
 *                matching task in the input array
 *
 * All time is in minutes. All rates are time-weighted percentages
 * (completed time / total time) rounded to one decimal.
 */

const DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

/** The four fields a task record must carry. Others are ignored. */
const TASK_FIELDS = ['name', 'project', 'minutes', 'done'];

/** Human-readable rendering of a value for error messages. */
function describe(value) {
  if (value === undefined) return 'undefined';
  if (value === null) return 'null';
  if (typeof value === 'number') {
    if (Number.isNaN(value)) return 'NaN';
    if (value === Infinity) return 'Infinity';
    if (value === -Infinity) return '-Infinity';
    return String(value);
  }
  if (typeof value === 'string') return JSON.stringify(value);
  if (Array.isArray(value)) return 'an array';
  if (typeof value === 'bigint') return `${value}n`;
  if (typeof value === 'symbol') return value.toString();
  if (typeof value === 'function') return 'a function';
  if (typeof value === 'object') return 'an object';
  return String(value);
}

/** Round to one decimal place, guarding against float noise like 33.333333. */
function round1(value) {
  return Math.round(value * 10) / 10;
}

/** Percentage of `part` of `whole`, rounded to 1dp. Zero total -> 0. */
function rate(part, whole) {
  return whole > 0 ? round1((part / whole) * 100) : 0;
}

function percent(value) {
  return `${(Number(value) || 0).toFixed(1)}%`;
}

/**
 * Validate and normalise one task. Trims name/project; throws TypeError on any
 * shape or field violation. `done` is a required boolean - no defaults, no
 * coercion.
 *
 * Error messages are addressed as `tasks[i].<field>` so callers can map a
 * failure straight back to the offending record.
 */
function normalizeTask(raw, index) {
  const where = `tasks[${index}]`;

  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new TypeError(`${where} must be an object, received ${describe(raw)}`);
  }

  for (const key of TASK_FIELDS) {
    if (raw[key] === undefined) {
      throw new TypeError(`${where} is missing a required field: ${key}`);
    }
  }

  if (typeof raw.name !== 'string') {
    throw new TypeError(`${where}.name must be a string, received ${describe(raw.name)}`);
  }
  const name = raw.name.trim();
  if (name === '') {
    throw new TypeError(`${where}.name must not be blank`);
  }

  if (typeof raw.project !== 'string') {
    throw new TypeError(`${where}.project must be a string, received ${describe(raw.project)}`);
  }
  const project = raw.project.trim();
  if (project === '') {
    throw new TypeError(`${where}.project must not be blank`);
  }

  if (typeof raw.minutes !== 'number' || !Number.isFinite(raw.minutes) || raw.minutes < 0) {
    throw new TypeError(
      `${where}.minutes must be a non-negative finite number, received ${describe(raw.minutes)}`,
    );
  }

  if (typeof raw.done !== 'boolean') {
    throw new TypeError(`${where}.done must be a boolean, received ${describe(raw.done)}`);
  }

  return { name, project, minutes: raw.minutes, done: raw.done };
}

/**
 * Validate a 'YYYY-MM-DD' date string, including real calendar rules: month
 * 1-12, day within that month, and leap years. Returns true when valid.
 */
function isValidDateString(value) {
  if (typeof value !== 'string') return false;
  const match = DATE_PATTERN.exec(value);
  if (!match) return false;

  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12) return false;

  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const lastDay = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
  return day >= 1 && day <= lastDay;
}

/**
 * Build the digest for one day.
 *
 * @param {Array<{name: string, project: string, minutes: number, done: boolean}>} tasks
 * @param {string} date 'YYYY-MM-DD'
 */
function buildDigest(tasks, date) {
  if (!isValidDateString(date)) {
    throw new TypeError(`date must be a real 'YYYY-MM-DD' calendar date, received ${describe(date)}`);
  }
  if (!Array.isArray(tasks)) {
    throw new TypeError('tasks must be an array');
  }

  const normalized = tasks.map(normalizeTask);

  const totalMinutes = normalized.reduce((sum, task) => sum + task.minutes, 0);
  const completedMinutes = normalized.reduce(
    (sum, task) => (task.done ? sum + task.minutes : sum),
    0,
  );

  // Group by trimmed project name, matched exactly (case-sensitive).
  const byProject = new Map();
  for (const task of normalized) {
    if (!byProject.has(task.project)) {
      byProject.set(task.project, { name: task.project, totalMinutes: 0, completedMinutes: 0 });
    }
    const bucket = byProject.get(task.project);
    bucket.totalMinutes += task.minutes;
    if (task.done) bucket.completedMinutes += task.minutes;
  }

  const projects = [...byProject.values()]
    .map((project) => ({
      name: project.name,
      totalMinutes: project.totalMinutes,
      completedMinutes: project.completedMinutes,
      completionRate: rate(project.completedMinutes, project.totalMinutes),
    }))
    .sort((a, b) => a.name.localeCompare(b.name));

  // Longest single task; strict '>' keeps the earliest task on a tie.
  let longestTask = null;
  for (const task of normalized) {
    if (longestTask === null || task.minutes > longestTask.minutes) {
      longestTask = { name: task.name, project: task.project, minutes: task.minutes };
    }
  }

  return {
    date,
    totalMinutes,
    completedMinutes,
    completionRate: rate(completedMinutes, totalMinutes),
    projects,
    longestTask,
  };
}

/**
 * Render a digest from buildDigest() as plain text.
 *
 * Lines are joined with '\n' and there is no trailing newline:
 *
 *   Workload digest: 2025-07-04
 *   Total: 4 minutes; completed: 1 (25.0%)
 *   Projects:
 *   - Alpha: 3 minutes; completed: 1 (33.3%)
 *   - Beta: 1 minutes; completed: 0 (0.0%)
 *   Longest task: Pending Alpha [Alpha] (2 minutes)
 *
 * With no tasks, the two list lines are replaced by lower-case '(none)'.
 */
function formatDigest(digest) {
  if (!digest || typeof digest !== 'object' || !Array.isArray(digest.projects)) {
    throw new TypeError('formatDigest expects a digest returned by buildDigest()');
  }

  const lines = [];

  lines.push(`Workload digest: ${digest.date}`);
  lines.push(
    `Total: ${digest.totalMinutes} minutes; completed: ${digest.completedMinutes} ` +
      `(${percent(digest.completionRate)})`,
  );
  lines.push('Projects:');

  if (digest.projects.length === 0) {
    lines.push('(none)');
  } else {
    for (const project of digest.projects) {
      lines.push(
        `- ${project.name}: ${project.totalMinutes} minutes; completed: ${project.completedMinutes} ` +
          `(${percent(project.completionRate)})`,
      );
    }
  }

  lines.push(
    digest.longestTask
      ? `Longest task: ${digest.longestTask.name} [${digest.longestTask.project}] ` +
          `(${digest.longestTask.minutes} minutes)`
      : 'Longest task: (none)',
  );

  return lines.join('\n');
}

module.exports = { buildDigest, formatDigest };
