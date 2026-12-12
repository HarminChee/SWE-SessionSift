"use strict";
function checkSpeed(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) throw new TypeError("input must be an object");
  const {speedKph, regularLimitKph, schoolZoneLimitKph, schoolDay, zoneActive, toleranceKph = 0} = input;
  for (const [name, value] of Object.entries({speedKph, regularLimitKph, schoolZoneLimitKph, toleranceKph})) {
    if (typeof value !== "number") throw new TypeError(name + " must be a number");
    if (!Number.isFinite(value) || value < 0 || (name.endsWith("LimitKph") && value === 0)) throw new RangeError(name + " out of range");
  }
  if (typeof schoolDay !== "boolean" || typeof zoneActive !== "boolean") throw new TypeError("schoolDay and zoneActive must be booleans");
  const effectiveLimitKph = schoolDay && zoneActive ? schoolZoneLimitKph : regularLimitKph;
  const speeding = speedKph > effectiveLimitKph + toleranceKph;
  const overByKph = Math.max(0, speedKph - effectiveLimitKph);
  return {speedKph, effectiveLimitKph, speeding, overByKph, status: speeding ? "speeding" : "within-limit"};
}
function formatSpeedCheck(result) {
  return result.speeding ?
    `${result.speedKph} km/h is over the ${result.effectiveLimitKph} km/h limit by ${result.overByKph} km/h.` :
    `${result.speedKph} km/h is within the ${result.effectiveLimitKph} km/h limit.`;
}
module.exports = {checkSpeed, formatSpeedCheck};
