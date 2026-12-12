'use strict';

function instant(value) {
  const match = typeof value === 'string' &&
    /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
  if (!match) throw new TypeError('Invalid timestamp');
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(hour, minute, second, Number((match[7] || '').padEnd(3, '0')));
  if (year < 1 || month < 1 || month > 12 || day < 1 || hour > 23 || minute > 59 || second > 59 ||
      date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day)
    throw new TypeError('Invalid timestamp');
  const offset = match[8];
  if (offset === 'Z') return date.getTime();
  const hours = Number(offset.slice(1, 3)), minutes = Number(offset.slice(4, 6));
  if (hours > 23 || minutes > 59) throw new TypeError('Invalid timestamp offset');
  return date.getTime() - (offset[0] === '+' ? 1 : -1) * (hours * 60 + minutes) * 60000;
}

function zoned(milliseconds, timeZone) {
  if (typeof timeZone !== 'string' || !timeZone || timeZone.trim() !== timeZone)
    throw new RangeError('Invalid IANA time zone');
  let formatter;
  try {
    formatter = new Intl.DateTimeFormat('en-CA', {
      timeZone, calendar: 'iso8601', numberingSystem: 'latn', year: 'numeric',
      month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
      second: '2-digit', hourCycle: 'h23',
    });
  } catch {
    throw new RangeError('Invalid IANA time zone');
  }
  const fields = Object.fromEntries(formatter.formatToParts(new Date(milliseconds))
    .filter(part => part.type !== 'literal').map(part => [part.type, part.value]));
  const local = `${fields.year.padStart(4, '0')}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}:${fields.second}`;
  const wall = new Date(0);
  wall.setUTCFullYear(Number(fields.year), Number(fields.month) - 1, Number(fields.day));
  wall.setUTCHours(Number(fields.hour), Number(fields.minute), Number(fields.second), 0);
  const offsetMinutes = Math.round((wall.getTime() - Math.floor(milliseconds / 1000) * 1000) / 60000);
  const absolute = Math.abs(offsetMinutes);
  const offset = `${offsetMinutes < 0 ? '-' : '+'}${String(Math.floor(absolute / 60)).padStart(2, '0')}:${String(absolute % 60).padStart(2, '0')}`;
  return {local, zone: timeZone, offset, wall: wall.getTime() + ((milliseconds % 1000) + 1000) % 1000};
}

function order(first, second) {
  return first === second ? 0 : first < second ? -1 : 1;
}
function compareInstants(first, second) {
  return order(instant(first), instant(second));
}
function formatInZone(value, timeZone) {
  const {local, zone, offset} = zoned(instant(value), timeZone);
  return {local, zone, offset};
}
function compareLocalClocks(first, firstZone, second, secondZone) {
  return order(zoned(instant(first), firstZone).wall, zoned(instant(second), secondZone).wall);
}
function differenceInSeconds(first, second) {
  const result = (instant(first) - instant(second)) / 1000;
  return result === 0 ? 0 : result;
}
module.exports = {compareInstants, formatInZone, compareLocalClocks, differenceInSeconds};
