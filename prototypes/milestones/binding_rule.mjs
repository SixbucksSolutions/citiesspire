// Independent implementation of the public detour contract; no engine imports.
import { readFileSync } from 'node:fs';

const uuid = (version) => new RegExp(`^[0-9a-f]{8}-[0-9a-f]{4}-${version}[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`);
const fail = () => { throw new Error('invalid request'); };
const fields = (value, names) => {
  const expected = names.split(' ');
  if (!value || typeof value !== 'object' || Array.isArray(value)
      || Object.keys(value).length !== expected.length
      || !Object.keys(value).every((key) => expected.includes(key))) fail();
};
const integer = (value, minimum = 0) => {
  if (!Number.isInteger(value) || value < minimum || value > 2147483647) fail();
};
const id = (value, kind, version) => {
  if (typeof value !== 'string' || !value.startsWith(kind + '_')
      || !uuid(version).test(value.slice(kind.length + 1))) fail();
};
const reason = (value) => {
  if (typeof value !== 'string' || !/^[\x20-\x7e]{1,160}$/.test(value) || !value.trim()) fail();
};
const route = (value) => { if (!['surface', 'freeway'].includes(value)) fail(); };

// Scan before JSON.parse so repeated keys cannot disappear during parsing.
function parseStrict(text) {
  let position = 0;
  const whitespace = () => { while (/[\x20\t\r\n]/.test(text[position] ?? '\0')) position++; };
  const string = () => {
    const start = position++;
    while (position < text.length) {
      const c = text[position++];
      if (c === '\\') position++;
      else if (c === '"') return JSON.parse(text.slice(start, position));
    }
    fail();
  };
  function value(depth = 0) {
    if (depth > 20) fail();
    whitespace();
    const c = text[position];
    if (c === '{' || c === '[') {
      const object = c === '{';
      const end = object ? '}' : ']';
      const keys = new Set();
      position++;
      whitespace();
      if (text[position] === end) { position++; return; }
      while (true) {
        whitespace();
        if (object) {
          if (text[position] !== '"') fail();
          const key = string();
          if (keys.has(key)) fail();
          keys.add(key);
          whitespace();
          if (text[position++] !== ':') fail();
        }
        value(depth + 1);
        whitespace();
        const separator = text[position++];
        if (separator === end) return;
        if (separator !== ',') fail();
      }
    } else if (c === '"') string();
    else {
      const match = /^(?:true|false|null|-?(?:0|[1-9][0-9]*))/.exec(text.slice(position));
      if (!match) fail();
      position += match[0].length;
    }
  }
  value();
  whitespace();
  if (position !== text.length) fail();
  return JSON.parse(text);
}

function respond(request) {
  fields(request, 'schema run batch operation model items');
  if (request.schema !== 'citiesspire.detour.v2') fail();
  id(request.run, 'run', 7);
  integer(request.batch, 1);
  const observing = request.operation === 'observe';
  if (observing ? request.model !== 'observer.v1'
    : request.operation !== 'decide' || !['stock.v1', 'limit0.v1'].includes(request.model)) fail();
  if (!Array.isArray(request.items) || request.items.length > 4096) fail();
  const ids = new Set();
  const items = request.items.map((item) => {
    fields(item, observing ? 'id event' : 'id observation');
    id(item.id, 'decision', 4);
    if (ids.has(item.id)) fail();
    ids.add(item.id);
    if (observing) {
      const event = item.event;
      fields(event, 'vehicle_id tick route reason');
      id(event.vehicle_id, 'vehicle', 4);
      integer(event.tick, 1);
      route(event.route);
      reason(event.reason);
      return { id: item.id, seen: event.route };
    }
    const o = item.observation;
    fields(o, 'vehicle_id slot tick report_tick known_blocked surface_count freeway_count city_feed');
    id(o.vehicle_id, 'vehicle', 4);
    integer(o.slot);
    integer(o.tick, 1);
    if (o.report_tick !== null) integer(o.report_tick);
    if (typeof o.known_blocked !== 'boolean' || o.city_feed !== null) fail();
    integer(o.surface_count);
    integer(o.freeway_count);
    let decision;
    if (request.model === 'stock.v1') {
      decision = o.known_blocked && o.report_tick !== null && o.report_tick < o.tick
        ? { route: 'surface', reason: 'timely blockage report' }
        : { route: 'freeway', reason: 'no timely blockage report' };
    } else if (!o.known_blocked) {
      decision = { route: 'freeway', reason: 'No blockage reported before the fork' };
    } else {
      decision = o.surface_count > 0
        ? { route: 'freeway', reason: `Surface count ${o.surface_count} exceeds limit 0` }
        : { route: 'surface', reason: 'Surface count 0 within limit 0' };
    }
    return { id: item.id, ...decision };
  });
  return { ...request, items: items.reverse() };
}

try {
  const bytes = readFileSync(0);
  if (bytes.length > 4194304) fail();
  const input = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  process.stdout.write(JSON.stringify(respond(parseStrict(input))) + '\n');
} catch {
  process.stderr.write('invalid request\n');
  process.exitCode = 1;
}
