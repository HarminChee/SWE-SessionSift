'use strict';
const fs = require('node:fs');

function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  return year > 0 && date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}
function text(value, field) {
  if (typeof value !== 'string' || !value.trim()) throw new TypeError(`${field} must contain text`);
}
function rain(value, field) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 100)
    throw new TypeError(`${field} must be a finite number from 0 to 100`);
}
function bestForecast(destination, forecasts, maxRainChance = 100) {
  text(destination, 'destination');
  rain(maxRainChance, 'maxRainChance');
  if (!Array.isArray(forecasts)) throw new TypeError('forecasts must be an array');
  for (const forecast of forecasts) {
    if (!forecast || typeof forecast !== 'object' || Array.isArray(forecast)) throw new TypeError('forecast must be an object');
    text(forecast.destination, 'destination');
    if (!validDate(forecast.date)) throw new TypeError('date must be a real YYYY-MM-DD date');
    if (typeof forecast.highC !== 'number' || !Number.isFinite(forecast.highC)) throw new TypeError('highC must be finite');
    rain(forecast.rainChance, 'rainChance');
  }
  const key = destination.trim().toLowerCase();
  const matching = forecasts.filter(row => row.destination.trim().toLowerCase() === key && row.rainChance <= maxRainChance);
  if (!matching.length) throw new Error('No matching forecast');
  return matching.reduce((best, row) => row.highC > best.highC ? row : best);
}
function main(args) {
  if (args.length < 2 || args.length > 3 || (args.length === 3 && !/^--max-rain=.+$/.test(args[2])))
    throw new Error('Usage: node weather.js <forecast.json> <destination> [--max-rain=<0-100>]');
  if (args.length === 3 && args[2].slice('--max-rain='.length).trim() === '')
    throw new Error('maxRainChance must be a number');
  const limit = args.length === 3 ? Number(args[2].slice('--max-rain='.length)) : 100;
  const result = bestForecast(args[1], JSON.parse(fs.readFileSync(args[0], 'utf8')), limit);
  process.stdout.write(`${result.destination}: ${result.date}, high ${result.highC}°C, rain ${result.rainChance}%\n`);
}
if (require.main === module) {
  try { main(process.argv.slice(2)); }
  catch (error) { process.stderr.write(`Error: ${String(error.message).replace(/[\r\n]+/g, ' ')}\n`); process.exitCode = 1; }
}
module.exports = {bestForecast};
