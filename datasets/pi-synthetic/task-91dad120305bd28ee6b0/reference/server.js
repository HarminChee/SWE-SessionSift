'use strict';

const http = require('http');

const HOST = '127.0.0.1';
const PORT = Number.parseInt(process.env.PORT, 10) || 3000;

const MAX_BODY_BYTES = 65536;
const DEFAULT_LIMIT = 3;
const MIN_LIMIT = 1;
const MAX_LIMIT = 5;
const STRATEGIES = ['balanced', 'safe', 'upside'];
const DEFAULT_STRATEGY = 'balanced';

const CONTENT_TYPE = 'application/json; charset=utf-8';

const PLAYERS = [
  { id: 1, name: 'Ava Brooks', position: 'QB', team: 'BRS', fantasyPoints: 88, consistency: 4, age: 26, drafted: false },
  { id: 2, name: 'Marco Ruiz', position: 'WR', team: 'RVR', fantasyPoints: 84, consistency: 3, age: 24, drafted: false },
  { id: 3, name: 'Jalen Reed', position: 'RB', team: 'JDS', fantasyPoints: 81, consistency: 5, age: 27, drafted: false },
  { id: 4, name: 'Theo Grant', position: 'WR', team: 'TGB', fantasyPoints: 78, consistency: 5, age: 29, drafted: false },
  { id: 5, name: 'Eli Stone', position: 'QB', team: 'EST', fantasyPoints: 80, consistency: 5, age: 22, drafted: false },
  { id: 6, name: 'Noah Kim', position: 'WR', team: 'NKM', fantasyPoints: 77, consistency: 2, age: 30, drafted: false },
  { id: 7, name: 'Luca Hayes', position: 'RB', team: 'LHY', fantasyPoints: 79, consistency: 3, age: 21, drafted: false },
  { id: 8, name: 'Zane Cole', position: 'TE', team: 'ZCT', fantasyPoints: 68, consistency: 4, age: 25, drafted: true },
];

const healthPayload = () => ({ status: 'ok' });

const sendJson = (res, statusCode, payload, extraHeaders = {}) => {
  const body = Buffer.from(JSON.stringify(payload), 'utf8');
  res.writeHead(statusCode, {
    'content-type': CONTENT_TYPE,
    'content-length': body.length,
    ...extraHeaders,
  });
  res.end(body);
};

const sendError = (res, statusCode, code, message, extraHeaders = {}) =>
  sendJson(res, statusCode, { error: { code, message } }, extraHeaders);

const notFound = (res) => sendError(res, 404, 'route_not_found', 'No route matches the requested method and path.');

const scoreFor = (strategy, player) => {
  switch (strategy) {
    case 'safe':
      return player.fantasyPoints + 2 * player.consistency;
    case 'upside':
      return player.fantasyPoints + Math.max(0, 25 - player.age);
    case 'balanced':
    default:
      return player.fantasyPoints;
  }
};

const invalidRequest = (res, message) => sendError(res, 400, 'invalid_request', message);

const handleRecommendations = async (req, res) => {
  const chunks = [];
  let size = 0;
  let tooLarge = false;
  let aborted = false;

  await new Promise((resolve) => {
    req.on('data', (chunk) => {
      if (tooLarge || aborted) return;
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        tooLarge = true;
        chunks.length = 0;
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', resolve);
    req.on('error', () => {
      aborted = true;
      resolve();
    });
    req.on('aborted', () => {
      aborted = true;
      resolve();
    });
  });

  if (aborted) return;

  if (tooLarge) {
    return sendError(
      res,
      413,
      'payload_too_large',
      `Request body exceeds the maximum allowed size of ${MAX_BODY_BYTES} bytes.`,
      { connection: 'close' }
    );
  }

  const raw = Buffer.concat(chunks).toString('utf8');

  let body;
  try {
    body = JSON.parse(raw);
  } catch {
    return sendError(res, 400, 'invalid_json', 'Request body is not valid JSON.');
  }

  if (body === null || typeof body !== 'object' || Array.isArray(body)) {
    return invalidRequest(res, 'Request body must be a JSON object.');
  }

  if (!Object.prototype.hasOwnProperty.call(body, 'availableIds') || !Array.isArray(body.availableIds)) {
    return invalidRequest(res, '"availableIds" is required and must be an array of integers.');
  }

  if (!body.availableIds.every((id) => Number.isInteger(id))) {
    return invalidRequest(res, '"availableIds" must contain only integers.');
  }

  const strategy = body.strategy === undefined ? DEFAULT_STRATEGY : body.strategy;
  if (typeof strategy !== 'string' || !STRATEGIES.includes(strategy)) {
    return invalidRequest(res, `"strategy" must be one of: ${STRATEGIES.join(', ')}.`);
  }

  const limit = body.limit === undefined ? DEFAULT_LIMIT : body.limit;
  if (!Number.isInteger(limit) || limit < MIN_LIMIT || limit > MAX_LIMIT) {
    return invalidRequest(res, `"limit" must be an integer from ${MIN_LIMIT} through ${MAX_LIMIT} inclusive.`);
  }

  const requested = new Set(body.availableIds);
  const eligible = PLAYERS.filter((player) => requested.has(player.id) && !player.drafted);

  const ranked = eligible
    .map((player) => ({ player, score: scoreFor(strategy, player) }))
    .sort((a, b) => b.score - a.score || a.player.id - b.player.id)
    .slice(0, limit)
    .map(({ player, score }) => ({
      id: player.id,
      name: player.name,
      position: player.position,
      team: player.team,
      fantasyPoints: player.fantasyPoints,
      score,
    }));

  return sendJson(res, 200, {
    strategy,
    recommendations: ranked,
    count: ranked.length,
  });
};

const server = http.createServer((req, res) => {
  let pathname;
  try {
    pathname = new URL(req.url, `http://${HOST}:${PORT}`).pathname;
  } catch {
    return notFound(res);
  }

  if (pathname === '/health' && req.method === 'GET') {
    return sendJson(res, 200, healthPayload());
  }

  if (pathname === '/api/players' && req.method === 'GET') {
    return sendJson(res, 200, { players: PLAYERS, count: PLAYERS.length });
  }

  if (pathname === '/api/recommendations' && req.method === 'POST') {
    return handleRecommendations(req, res);
  }

  return notFound(res);
});

server.listen(PORT, HOST, () => {
  console.log(`listening on http://${HOST}:${PORT}`);
});
