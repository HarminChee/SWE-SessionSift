// SPDX-License-Identifier: MIT
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const {spawn} = require('node:child_process');
const spec = JSON.parse(fs.readFileSync('/evaluator/check-spec.json', 'utf8'));
const rows = new Map();
const calls = [];
const lifecycle = [];
const children = new Set();
let port;
let phase = 'not-started';

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const keys = object => Object.keys(object).sort();
const reportKeys = ['id', 'light_id', 'location', 'description', 'reported_at', 'status'].sort();

function request(method, path, body, options = {}) {
  return new Promise((resolve, reject) => {
    let raw = body === undefined ? undefined : JSON.stringify(body);
    if (Object.hasOwn(options, 'raw')) raw = options.raw;
    const headers = {...(raw === undefined ? {} : {'Content-Type': 'application/json'}),
                     ...options.headers};
    if (raw !== undefined) headers['Content-Length'] = Buffer.byteLength(raw);
    const req = http.request({host: '127.0.0.1', port, method, path, headers}, res => {
      const chunks = [];
      res.on('data', chunk => chunks.push(chunk));
      res.on('end', () => {
        const text = Buffer.concat(chunks).toString('utf8');
        let json;
        try { json = JSON.parse(text); } catch {}
        const result = {phase, method, path, status: res.statusCode, headers: res.headers, raw: text, json};
        calls.push(result);
        resolve(result);
      });
    });
    req.setTimeout(1200, () => req.destroy(new Error('Actual HTTP request timed out')));
    req.on('error', reject);
    req.end(raw);
  });
}

function success(response) {
  assert.ok(response.status >= 200 && response.status < 300, `Expected success, got ${response.status}`);
  assert.notEqual(response.json, undefined, 'Actual response is not JSON');
}

function errorResponse(response, status) {
  if (status === undefined) assert.ok(response.status >= 400 && response.status < 500, 'Expected a client rejection');
  else assert.equal(response.status, status);
  assert.deepEqual(keys(response.json), ['error']);
  assert.equal(typeof response.json.error, 'string');
}

function asReport(response) {
  success(response);
  const value = response.json;
  assert.ok(value && typeof value === 'object' && !Array.isArray(value));
  let record = value;
  if (!Object.hasOwn(value, 'id') && Object.keys(value).length === 1) record = Object.values(value)[0];
  assert.ok(record && typeof record === 'object' && !Array.isArray(record), 'Expected one report object');
  assert.deepEqual(keys(record), reportKeys);
  for (const name of reportKeys) assert.equal(typeof record[name], 'string', `${name} is not a string`);
  return record;
}

function asList(response) {
  success(response);
  assert.deepEqual(keys(response.json), ['reports']);
  assert.ok(Array.isArray(response.json.reports));
  return response.json.reports;
}

async function check(id, action) {
  const start = calls.length;
  try {
    const observation = await action();
    rows.set(id, {id, passed: true, reason: JSON.stringify({
      observation: observation ?? 'All source-bound assertions passed',
      actual_http: calls.slice(start),
    })});
  } catch (error) {
    rows.set(id, {id, passed: false, reason: JSON.stringify({
      error: String(error.stack || error), actual_http: calls.slice(start),
    })});
  }
}

async function unusedPort() {
  const listener = net.createServer();
  await new Promise((resolve, reject) => {
    listener.once('error', reject);
    listener.listen(0, '127.0.0.1', resolve);
  });
  const number = listener.address().port;
  await new Promise((resolve, reject) => listener.close(error => error ? reject(error) : resolve()));
  return number;
}

function listenWitness(child, expectedPort) {
  const sockets = new Set();
  for (const name of fs.readdirSync(`/proc/${child.pid}/fd`)) {
    try {
      const link = fs.readlinkSync(`/proc/${child.pid}/fd/${name}`);
      const match = /^socket:\[(\d+)\]$/.exec(link);
      if (match) sockets.add(match[1]);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  const listeners = [];
  for (const family of ['tcp', 'tcp6']) {
    for (const line of fs.readFileSync(`/proc/net/${family}`, 'utf8').trim().split('\n').slice(1)) {
      const fields = line.trim().split(/\s+/);
      if (fields[3] !== '0A' || !sockets.has(fields[9])) continue;
      const [address, hexPort] = fields[1].split(':');
      listeners.push({family, address, port: parseInt(hexPort, 16), inode: fields[9]});
    }
  }
  assert.deepEqual(listeners.map(({family, address, port: number}) => ({family, address, port: number})),
                   [{family: 'tcp', address: '0100007F', port: expectedPort}],
                   'Actual listening socket must be only the requested IPv4 loopback address and port');
  process.kill(child.pid, 0);
  return {pid: child.pid, live_process_confirmed: true, listeners};
}

async function start(number, defaultPort = false) {
  port = number;
  phase = defaultPort ? 'default-port' : 'environment-port';
  const environment = {PATH: process.env.PATH, HOME: '/submission', LANG: 'C.UTF-8'};
  if (!defaultPort) environment.PORT = String(number);
  const argv = ['--no-warnings', '--experimental-permission', '--allow-fs-read=/submission', '/submission/server.js'];
  const child = spawn(process.execPath, argv, {
    cwd: '/submission', env: environment, stdio: ['ignore', 'pipe', 'pipe'],
  });
  const event = {phase, executable: process.execPath, argv, port: number,
                 port_environment: environment.PORT ?? null, pid: child.pid, stdout: '', stderr: ''};
  lifecycle.push(event);
  children.add(child);
  child.stdout.on('data', data => { event.stdout += data.toString('utf8'); });
  child.stderr.on('data', data => { event.stderr += data.toString('utf8'); });
  child.on('error', error => { event.spawn_error = String(error); });
  child.on('close', (code, signal) => {
    event.closed = true;
    event.exit_code = code;
    event.signal = signal;
    children.delete(child);
  });
  const deadline = Date.now() + 4500;
  while (Date.now() < deadline) {
    if (event.closed || event.spawn_error) break;
    try {
      const response = await request('GET', '/health');
      event.first_actual_http = response;
      return child;
    } catch {}
    await sleep(40);
  }
  await stop(child);
  throw new Error(`Root server.js never answered on required port: ${JSON.stringify(event)}`);
}

async function stop(child) {
  if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
  const deadline = Date.now() + 2000;
  while (children.has(child) && Date.now() < deadline) await sleep(20);
  if (children.has(child)) {
    child.kill('SIGKILL');
    const killedDeadline = Date.now() + 2000;
    while (children.has(child) && Date.now() < killedDeadline) await sleep(20);
  }
  assert.ok(!children.has(child), 'Owned service did not close');
}

const first = {
  light_id: '  Pole-Alpha  ', location: '  North crossing  ', description: '  Dark at night  ',
  reported_at: '2024-02-29T23:59:58.123456789+05:45',
};
const second = {
  light_id: 'Pole-Beta', location: 'South corner', description: 'Intermittent flicker',
  reported_at: '2025-01-01T00:00:00Z',
};
const expectedFirst = {
  id: 'R001', light_id: 'Pole-Alpha', location: 'North crossing', description: 'Dark at night',
  reported_at: first.reported_at, status: 'open',
};
const expectedSecond = {id: 'R002', ...second, status: 'open'};

async function runChecks() {
  assert.equal(process.getuid(), 65534);
  assert.equal(process.version, 'v22.23.3');
  assert.ok(fs.statSync('/submission/server.js').isFile(), 'The root server.js entrypoint is missing');
  await check('real-entrypoint-loopback-and-port', async () => {
    const child = await start(3000, true);
    try {
      const witness = listenWitness(child, 3000);
      const response = await request('GET', '/health');
      success(response);
      return witness;
    } finally {
      await stop(child);
    }
  });
  let child;
  try {
    child = await start(await unusedPort());
    const witness = listenWitness(child, port);
    const runtimeRow = rows.get('real-entrypoint-loopback-and-port');
    if (runtimeRow.passed) {
      runtimeRow.reason = JSON.stringify({default: JSON.parse(runtimeRow.reason), environment_port: witness});
    }
  } catch (error) {
    rows.set('real-entrypoint-loopback-and-port', {
      id: 'real-entrypoint-loopback-and-port', passed: false, reason: String(error.stack || error),
    });
    throw error;
  }
  try {
    await check('health-and-only-requested-routes', async () => {
      const health = await request('GET', '/health');
      success(health);
      assert.deepEqual(health.json, {status: 'ok'});
      assert.deepEqual(asList(await request('GET', '/reports')), []);
      for (const path of ['/staff', '/reports/R001/status', '/reports/R001/resolve', '/reports/R001/summary']) {
        errorResponse(await request('GET', path), 404);
      }
    });
    await check('create-report-fields-and-sequential-ids', async () => {
      const one = asReport(await request('POST', '/reports', first));
      const two = asReport(await request('POST', '/reports', second, {
        headers: {'Content-Type': 'Application/JSON; charset=UTF-8'},
      }));
      assert.deepEqual(one, expectedFirst);
      assert.deepEqual(two, expectedSecond);
      assert.deepEqual(asReport(await request('GET', '/reports/R001')), expectedFirst);
      assert.deepEqual(asReport(await request('GET', '/reports/R002')), expectedSecond);
    });
    await check('list-shape-insertion-order-and-status-filter', async () => {
      assert.deepEqual(asList(await request('GET', '/reports')), [expectedFirst, expectedSecond]);
      assert.deepEqual(asList(await request('GET', '/reports?status=open')), [expectedFirst, expectedSecond]);
      assert.deepEqual(asList(await request('GET', '/reports?status=resolved')), []);
    });
    await check('patch-only-status-open-or-resolved', async () => {
      const resolved = {...expectedFirst, status: 'resolved'};
      assert.deepEqual(asReport(await request('PATCH', '/reports/R001', {status: 'resolved'})), resolved);
      assert.deepEqual(asReport(await request('GET', '/reports/R001')), resolved);
      assert.deepEqual(asList(await request('GET', '/reports')), [resolved, expectedSecond]);
      assert.deepEqual(asList(await request('GET', '/reports?status=resolved')), [resolved]);
      assert.deepEqual(asList(await request('GET', '/reports?status=open')), [expectedSecond]);
      assert.deepEqual(asReport(await request('PATCH', '/reports/R001', {status: 'open'})), expectedFirst);
      for (const body of [{}, {status: ' resolved '}, {status: 'pending'}, {status: 'OPEN'},
                          {status: true}, {status: null}, {status: 'resolved', description: 'Changed'}]) {
        errorResponse(await request('PATCH', '/reports/R001', body));
      }
      assert.deepEqual(asReport(await request('GET', '/reports/R001')), expectedFirst);
    });
    await check('strict-query-validation', async () => {
      for (const query of ['status=pending', 'status=', 'status=OPEN', 'status=%20open%20',
                           'status=open&status=open', 'status=open&status=resolved',
                           'street=North', 'status=open&unknown=1', 'offset=0', 'limit=2']) {
        errorResponse(await request('GET', `/reports?${query}`));
      }
    });
    await check('required-trimmed-fields-and-explicit-length-limits', async () => {
      for (const name of ['light_id', 'location', 'description', 'reported_at']) {
        const missing = {...second};
        delete missing[name];
        errorResponse(await request('POST', '/reports', missing));
        for (const value of [null, 5, false, {}, [], '', '   ']) {
          errorResponse(await request('POST', '/reports', {...second, [name]: value}));
        }
      }
      errorResponse(await request('POST', '/reports', {...second, light_id: 'a'.repeat(51)}));
      errorResponse(await request('POST', '/reports', {...second, description: 'b'.repeat(1001)}));
      const boundary = {...second, light_id: ' ' + 'a'.repeat(50) + ' ',
                        description: ' ' + 'b'.repeat(1000) + ' '};
      const report = asReport(await request('POST', '/reports', boundary));
      assert.equal(report.id, 'R003', 'Invalid requests must not create reports or consume report IDs');
      assert.equal(report.light_id, 'a'.repeat(50));
      assert.equal(report.description, 'b'.repeat(1000));
      assert.equal(report.location, second.location);
    });
    await check('strict-calendar-time-and-explicit-zone', async () => {
      const invalid = [
        '2023-02-29T10:00:00Z', '1900-02-29T10:00:00Z', '2024-02-30T10:00:00Z',
        '2024-04-31T10:00:00Z', '2024-00-01T10:00:00Z', '2024-13-01T10:00:00Z',
        '2024-01-00T10:00:00Z', '2024-01-32T10:00:00Z', '2024-01-01T24:00:00Z',
        '2024-01-01T01:60:00Z', '2024-01-01T01:00:61Z', '2024-01-01T01:00:00',
        '2024-01-01', '2024-01-01T01:00:00.Z', '2024-01-01T01:00:00+24:00',
        '2024-01-01T01:00:00+01:60', '2024-01-01T01:00:00+1:30',
        '2024-01-01T01:00:00Z trailing',
      ];
      for (const reported_at of invalid) {
        errorResponse(await request('POST', '/reports', {...second, reported_at}));
      }
    });
    await check('preserve-valid-timestamps-and-fractional-seconds', async () => {
      for (const reported_at of [
        '2000-02-29T00:00:00Z', '2024-02-29T23:59:59.1Z',
        '2024-04-30T12:00:00.000123456789+05:45', '2024-12-31T01:02:03-07:30',
        '2024-06-30T00:00:00+00:00',
      ]) {
        const value = {...second, reported_at};
        const created = asReport(await request('POST', '/reports', value));
        assert.equal(created.reported_at, reported_at);
        assert.equal(asReport(await request('GET', `/reports/${created.id}`)).reported_at, reported_at);
        const patched = asReport(await request('PATCH', `/reports/${created.id}`, {status: 'resolved'}));
        assert.equal(patched.reported_at, reported_at);
      }
    });
    await check('json-object-validation-and-unknown-fields', async () => {
      const before = asList(await request('GET', '/reports'));
      for (const body of [[], [second], null, true, 0, 'text',
                          {...second, extra: 1}, {...second, status: 'open'},
                          {...second, lightId: 'wrong key'}]) {
        errorResponse(await request('POST', '/reports', body));
      }
      for (const raw of ['', '{', '{"light_id":', '{"light_id":"a",}', 'null trailing']) {
        errorResponse(await request('POST', '/reports', undefined, {raw}));
        errorResponse(await request('PATCH', '/reports/R001', undefined, {raw}));
      }
      for (const body of [[], null, true, {status: 'resolved', extra: 'x'}]) {
        errorResponse(await request('PATCH', '/reports/R001', body));
      }
      assert.deepEqual(asList(await request('GET', '/reports')), before);
    });
    await check('non-json-media-rejected-with-415', async () => {
      for (const headers of [{'Content-Type': 'text/plain'}, {'Content-Type': 'text/html'},
                             {'Content-Type': 'application/octet-stream'}]) {
        errorResponse(await request('POST', '/reports', second, {headers}), 415);
        errorResponse(await request('PATCH', '/reports/R001', {status: 'resolved'}, {headers}), 415);
      }
    });
    await check('unknown-id-remains-404', async () => {
      errorResponse(await request('GET', '/reports/R999'), 404);
      errorResponse(await request('PATCH', '/reports/R999', {status: 'resolved'}), 404);
      errorResponse(await request('PATCH', '/reports/R999', {unexpected: true}), 404);
    });
    await check('method-405-and-exact-allow', async () => {
      for (const [path, allowed, unsupported] of [
        ['/health', ['GET'], ['POST', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD']],
        ['/reports', ['GET', 'POST'], ['PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD']],
        ['/reports/R001', ['GET', 'PATCH'], ['POST', 'PUT', 'DELETE', 'OPTIONS', 'HEAD']],
      ]) {
        for (const method of unsupported) {
          const response = await request(method, path);
          assert.equal(response.status, 405);
          if (method !== 'HEAD') errorResponse(response, 405);
          assert.equal(typeof response.headers.allow, 'string');
          assert.deepEqual(response.headers.allow.split(',').map(item => item.trim()).sort(), [...allowed].sort());
        }
      }
      assert.deepEqual(asReport(await request('GET', '/reports/R001')), expectedFirst);
    });
    await check('create-location-header', async () => {
      const response = await request('POST', '/reports', second);
      const report = asReport(response);
      assert.equal(response.headers.location, `/reports/${report.id}`);
      assert.deepEqual(asReport(await request('GET', response.headers.location)), report);
      const original = calls.find(call => call.method === 'POST' && call.path === '/reports' && call.json &&
        (call.json.id === 'R001' || Object.values(call.json).some(value => value && value.id === 'R001')));
      assert.ok(original, 'No actual initial create response retained');
      assert.equal(original.headers.location, '/reports/R001');
    });
  } finally {
    await stop(child);
  }
}

(async () => {
  let fatal;
  try {
    await runChecks();
  } catch (error) {
    fatal = String(error.stack || error);
  } finally {
    for (const child of [...children]) {
      try { await stop(child); } catch (error) { fatal = `${fatal || ''}\n${error.stack || error}`; }
    }
  }
  for (const id of spec.check_ids) {
    if (!rows.has(id)) rows.set(id, {id, passed: false, reason: fatal || 'Required check did not execute'});
  }
  const runtimeRow = rows.get('real-entrypoint-loopback-and-port');
  runtimeRow.reason = JSON.stringify({assertions: runtimeRow.reason, lifecycle, fatal: fatal ?? null,
                                     surviving_owned_children: children.size, node: process.version, uid: process.getuid()});
  if (children.size) runtimeRow.passed = false;
  const checks = spec.check_ids.map(id => rows.get(id));
  process.stdout.write(JSON.stringify({schema: 'sessionsift.native-checks/v1', checks}) + '\n');
  process.exitCode = checks.every(row => row.passed) ? 0 : 1;
})().catch(error => {
  const checks = spec.check_ids.map(id => ({id, passed: false, reason: String(error.stack || error)}));
  process.stdout.write(JSON.stringify({schema: 'sessionsift.native-checks/v1', checks}) + '\n');
  process.exitCode = 1;
});
