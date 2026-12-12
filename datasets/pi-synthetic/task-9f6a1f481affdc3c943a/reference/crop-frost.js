"use strict";

function validDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  if (month < 1 || month > 12 || day < 1) return false;
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const maximum = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
  return day <= maximum;
}

function dense(array) {
  for (let index = 0; index < array.length; index += 1) {
    if (!Object.hasOwn(array, index)) throw new TypeError("Missing array entry");
  }
}

function frostWarnings(forecast, crops, options = {}) {
  if (!Array.isArray(forecast) || !Array.isArray(crops)) {
    throw new TypeError("forecast and crops must be arrays");
  }
  if (forecast.length === 0 || crops.length === 0) return [];
  dense(forecast);
  dense(crops);
  if (options === null || typeof options !== "object" || Array.isArray(options)) {
    throw new TypeError("options must be an object");
  }
  const marginC = options.marginC === undefined ? 0 : options.marginC;
  if (typeof marginC !== "number" || !Number.isFinite(marginC) || marginC < 0) {
    throw new TypeError("marginC must be a nonnegative number");
  }
  for (const crop of crops) {
    if (
      crop === null || typeof crop !== "object" || Array.isArray(crop)
      || typeof crop.name !== "string" || crop.name.length === 0
      || typeof crop.frostThresholdC !== "number" || !Number.isFinite(crop.frostThresholdC)
    ) {
      throw new TypeError("Invalid crop information");
    }
  }
  for (const day of forecast) {
    if (
      day === null || typeof day !== "object" || Array.isArray(day)
      || !validDate(day.date) || typeof day.lowC !== "number" || !Number.isFinite(day.lowC)
    ) {
      throw new TypeError("Invalid forecast information or date");
    }
  }
  const warnings = [];
  for (const {date, lowC} of forecast) {
    for (const {name, frostThresholdC} of crops) {
      if (lowC <= frostThresholdC + marginC) {
        const severity = lowC <= 0 ? "hard-frost" : "frost";
        warnings.push({crop: name, date, lowC, thresholdC: frostThresholdC, severity});
      }
    }
  }
  return warnings;
}

module.exports = {frostWarnings};
