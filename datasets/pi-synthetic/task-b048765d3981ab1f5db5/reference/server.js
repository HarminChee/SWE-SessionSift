// SPDX-License-Identifier: MIT
'use strict';

const http = require('node:http');
const HOST = '127.0.0.1';
const DEFAULT_PORT = 3000;
const CREATE_STATUS = 201;
const VALIDATION_STATUS = 400;
const CREATE_FIELDS = ['light_id', 'location', 'description', 'reported_at'];
const statuses = ['open', 'resolved'];
const reports = new Map();
let nextId = 1;

class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function invalid(message) {
  throw new RequestError(VALIDATION_STATUS, message);
}

function reply(res, status, body) {
  res.writeHead(status, {'Content-Type': 'application/json; charset=utf-8'});
  res.end(JSON.stringify(body));
}

function reportBody(report) {
  return report;
}

function fields(body, allowed, required) {
  if (body === null || typeof body !== 'object' || Array.isArray(body)) {
    invalid('A JSON object is required');
  }
  if (Object.keys(body).some(name => !allowed.includes(name))) invalid('Unknown field');
  if (required.some(name => !Object.hasOwn(body, name))) invalid('Missing field');
}

function cleanString(value, name, limit = Infinity) {
  if (typeof value !== 'string') invalid(`${name} must be a string`);
  const cleaned = value.trim();
  if (cleaned.length === 0 || [...cleaned].length > limit) invalid(`Invalid ${name}`);
  return cleaned;
}

function strictTimestamp(value) {
  if (typeof value !== 'string') return false;
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(?:Z|([+-])(\d{2}):(\d{2}))$/.exec(value);
  if (!match) return false;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (month < 1 || month > 12 || day < 1 || day > days[month - 1]) return false;
  if (hour > 23 || minute > 59 || second > 59) return false;
  if (match[8] && (Number(match[9]) > 23 || Number(match[10]) > 59)) return false;
  return true;
}

async function jsonBody(req) {
  const media = (req.headers['content-type'] || '').split(';', 1)[0].trim().toLowerCase();
  if (media !== 'application/json') throw new RequestError(415, 'Use application/json');
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const raw = Buffer.concat(chunks).toString('utf8');
  try {
    return JSON.parse(raw);
  } catch {
    invalid('Malformed JSON');
  }
}

function method(req, res, allowed) {
  if (!allowed.includes(req.method)) {
    res.setHeader('Allow', allowed.join(', '));
    throw new RequestError(405, 'Method not allowed');
  }
}

function selectedStatus(searchParams) {
  if ([...searchParams.keys()].some(name => name !== 'status')) invalid('Unknown query parameter');
  const values = searchParams.getAll('status');
  if (values.length > 1) invalid('Repeated status');
  if (values.length && !statuses.includes(values[0])) invalid('Invalid status');
  return values[0];
}

async function route(req, res) {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (url.pathname === '/health') {
    method(req, res, ['GET']);
    return reply(res, 200, {status: 'ok'});
  }
  if (url.pathname === '/reports') {
    method(req, res, ['GET', 'POST']);
    if (req.method === 'GET') {
      const status = selectedStatus(url.searchParams);
      const matches = [...reports.values()].filter(report => status === undefined || report.status === status);
      return reply(res, 200, {reports: matches});
    }
    const body = await jsonBody(req);
    fields(body, CREATE_FIELDS, CREATE_FIELDS);
    const light_id = cleanString(body.light_id, 'light_id', 50);
    const location = cleanString(body.location, 'location');
    const description = cleanString(body.description, 'description', 1000);
    if (!strictTimestamp(body.reported_at)) invalid('Invalid reported_at');
    const report = {
      id: `R${String(nextId++).padStart(3, '0')}`,
      light_id, location, description, reported_at: body.reported_at, status: 'open',
    };
    reports.set(report.id, report);
    res.setHeader('Location', `/reports/${report.id}`);
    return reply(res, CREATE_STATUS, reportBody(report));
  }
  const detail = /^\/reports\/([^/]+)$/.exec(url.pathname);
  if (detail) {
    const report = reports.get(detail[1]);
    if (!report) throw new RequestError(404, 'Report not found');
    method(req, res, ['GET', 'PATCH']);
    if (req.method === 'PATCH') {
      const body = await jsonBody(req);
      fields(body, ['status'], ['status']);
      const status = body.status;
      if (!statuses.includes(status)) invalid('Invalid status');
      report.status = status;
    }
    return reply(res, 200, reportBody(report));
  }
  throw new RequestError(404, 'Not found');
}

const server = http.createServer((req, res) => {
  route(req, res).catch(error => {
    reply(res, error instanceof RequestError ? error.status : 500, {
      error: error instanceof RequestError ? error.message : 'Internal error',
    });
  });
});

server.listen(Number(process.env.PORT ?? DEFAULT_PORT), HOST);
