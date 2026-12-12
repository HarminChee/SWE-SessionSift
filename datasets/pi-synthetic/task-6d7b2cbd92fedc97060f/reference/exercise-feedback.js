#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');

const EXERCISE_MAX_LENGTH = 80;
const BODY_WEIGHT_MAX = 300;
const SETS_MIN = 1;
const SETS_MAX = 20;
const REPS_MIN = 1;
const REPS_MAX = 100;
const WEIGHT_MIN = 0;
const WEIGHT_MAX = 1000;

const SET_MESSAGES = {
  light: 'This set is light; add a little load if it feels easy.',
  moderate: 'This set is in a moderate range; focus on controlled form.',
  heavy: 'This set is heavy; prioritize control and recovery.',
};

const OVERALL_MESSAGES = {
  allLight: 'Light session - try a little more load when you are ready.',
  anyHeavy: 'Great effort - prioritize controlled form and recovery.',
  balanced: 'Balanced session - keep building consistency.',
};

function fail(message) {
  process.stderr.write(`Error: ${oneLine(message)}\n`);
  process.exit(1);
}

function oneLine(text) {
  return String(text).replace(/[\r\n\u2028\u2029]+/g, ' ').trim();
}

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isFiniteNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

// weight < bodyWeight / 2                     -> light
// bodyWeight / 2 <= weight <= bodyWeight      -> moderate
// weight > bodyWeight                         -> heavy
function classify(weightKg, bodyWeightKg) {
  if (weightKg < bodyWeightKg / 2) return 'light';
  if (weightKg <= bodyWeightKg) return 'moderate';
  return 'heavy';
}

function validate(input) {
  if (!isPlainObject(input)) {
    return 'expected a JSON object at the top level';
  }

  if (typeof input.exercise !== 'string' || input.exercise.trim() === '') {
    return 'exercise must be a non-empty string';
  }
  if (input.exercise.trim().length > EXERCISE_MAX_LENGTH) {
    return `exercise must be a non-empty string of at most ${EXERCISE_MAX_LENGTH} characters`;
  }

  if (!isFiniteNumber(input.bodyWeightKg) || input.bodyWeightKg <= 0) {
    return `bodyWeightKg must be a number greater than 0 and at most ${BODY_WEIGHT_MAX}`;
  }
  if (input.bodyWeightKg > BODY_WEIGHT_MAX) {
    return `bodyWeightKg must be a number greater than 0 and at most ${BODY_WEIGHT_MAX}`;
  }

  if (!Array.isArray(input.sets) || input.sets.length < SETS_MIN || input.sets.length > SETS_MAX) {
    return `sets must contain between ${SETS_MIN} and ${SETS_MAX} entries`;
  }

  for (let i = 0; i < input.sets.length; i += 1) {
    const set = input.sets[i];
    if (!isPlainObject(set)) {
      return `sets[${i}] must be an object`;
    }
    if (!Number.isInteger(set.reps) || set.reps < REPS_MIN || set.reps > REPS_MAX) {
      return `sets[${i}].reps must be an integer from ${REPS_MIN} to ${REPS_MAX}`;
    }
    if (!isFiniteNumber(set.weightKg) || set.weightKg < WEIGHT_MIN || set.weightKg > WEIGHT_MAX) {
      return `sets[${i}].weightKg must be a number from ${WEIGHT_MIN} to ${WEIGHT_MAX}`;
    }
  }

  return null;
}

function buildOverallFeedback(intensities) {
  const hasHeavy = intensities.includes('heavy');
  const allLight = intensities.every((value) => value === 'light');

  if (allLight) return OVERALL_MESSAGES.allLight;
  if (hasHeavy) return OVERALL_MESSAGES.anyHeavy;
  return OVERALL_MESSAGES.balanced;
}

function buildOutput(input) {
  const bodyWeightKg = input.bodyWeightKg;
  let rawVolume = 0;

  const sets = input.sets.map((set, index) => {
    const intensity = classify(set.weightKg, bodyWeightKg);
    rawVolume += set.reps * set.weightKg;
    return {
      setNumber: index + 1,
      reps: set.reps,
      weightKg: set.weightKg,
      intensity,
      message: SET_MESSAGES[intensity],
    };
  });

  return {
    exercise: input.exercise.trim(),
    bodyWeightKg,
    totalVolumeKg: Math.round(rawVolume * 100) / 100,
    sets,
    overallFeedback: buildOverallFeedback(sets.map((set) => set.intensity)),
  };
}

function main(argv) {
  if (argv.length !== 1) {
    fail(
      `usage: node exercise-feedback.js INPUT.json (expected exactly one input file path, got ${argv.length})`
    );
  }

  const filePath = argv[0];
  let raw;
  try {
    raw = fs.readFileSync(path.resolve(filePath), 'utf8');
  } catch (err) {
    const reason = err.code === 'ENOENT' ? 'no such file' : oneLine(err.message);
    return fail(`cannot read input file: ${filePath}: ${reason}`);
  }

  let input;
  try {
    input = JSON.parse(raw);
  } catch (err) {
    return fail(`invalid JSON: ${filePath}: ${oneLine(err.message)}`);
  }

  const problem = validate(input);
  if (problem) {
    return fail(`invalid input: ${filePath}: ${problem}`);
  }

  process.stdout.write(`${JSON.stringify(buildOutput(input), null, 2)}\n`);
}

main(process.argv.slice(2));
