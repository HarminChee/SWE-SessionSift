'use strict';
const fs = require('node:fs');
const statuses = ['fail', 'attention', 'pass'];
const labels = ['Failed checks', 'Needs attention', 'Passed checks'];

function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  return year > 0 && date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}
function assembleInspectionReport(inputObject) {
  if (!inputObject || typeof inputObject !== 'object' || Array.isArray(inputObject) ||
      typeof inputObject.property !== 'string' || inputObject.property.length === 0)
    throw new TypeError('property must be a non-empty string');
  if (!Array.isArray(inputObject.inspections)) throw new TypeError('inspections must be an array');
  const retained = new Map();
  for (const value of inputObject.inspections) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new TypeError('inspection must be an object');
    if (typeof value.id !== 'string') throw new TypeError('id must be a string');
    if (typeof value.area !== 'string') throw new TypeError('area must be a string');
    if (!validDate(value.inspectedAt)) throw new TypeError('inspectedAt must be a real YYYY-MM-DD date');
    if (!statuses.includes(value.status)) throw new TypeError('status must be pass, attention, or fail');
    const row = {id: value.id, area: value.area, inspectedAt: value.inspectedAt, status: value.status};
    if (Object.hasOwn(value, 'findings')) {
      if (!Array.isArray(value.findings) || !value.findings.every(item => typeof item === 'string'))
        throw new TypeError('findings must be an array of strings');
      row.findings = [...value.findings];
    }
    if (!retained.has(row.area) || retained.get(row.area).inspectedAt <= row.inspectedAt)
      retained.set(row.area, row);
  }
  const rows = [...retained.values()];
  const summary = {total: rows.length, pass: 0, attention: 0, fail: 0, findings: 0};
  for (const row of rows) {
    summary[row.status] += 1;
    summary.findings += (row.findings || []).length;
  }
  const sections = statuses.map((status, index) => ({
    status, label: labels[index], inspections: rows.filter(row => row.status === status).sort((a, b) =>
      a.inspectedAt === b.inspectedAt ? (a.area < b.area ? -1 : a.area > b.area ? 1 : 0) :
        a.inspectedAt > b.inspectedAt ? -1 : 1),
  }));
  return {property: inputObject.property, summary, sections};
}
if (require.main === module) {
  try {
    const args = process.argv.slice(2);
    if (args.length !== 2) throw new Error('Usage: node report.js <input.json> <output.json>');
    const report = assembleInspectionReport(JSON.parse(fs.readFileSync(args[0], 'utf8')));
    fs.writeFileSync(args[1], JSON.stringify(report, null, 2) + '\n', 'utf8');
  } catch (error) {
    process.stderr.write(`Error: ${String(error.message).replace(/[\r\n]+/g, ' ')}\n`);
    process.exitCode = 1;
  }
}
module.exports = {assembleInspectionReport};
