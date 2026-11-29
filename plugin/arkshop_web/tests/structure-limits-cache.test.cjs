const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../static/service-worker.js'), 'utf8');

test('limits form never uses stale service worker or HTTP cache', async () => {
  const handlers = {}, calls = [];
  const fresh = {body: 'current editable LEE form'};
  const ctx = vm.createContext({URL, self: {location: {origin: 'https://arkland.com.br'}, addEventListener: (name, fn) => {handlers[name] = fn;}},
    fetch: async (request, options) => {calls.push({request, options}); return fresh;},
    caches: {open: () => {throw new Error('stale cache must not be read');}}});
  vm.runInContext(source, ctx);
  for (const route of ['/structure-limits-ui.js?v=old', '/structure-limits.css?v=old', '/static/structure-limits-ui.js', '/static/structure-limits.css']) {
    let response;
    handlers.fetch({request: {method: 'GET', url: 'https://arkland.com.br'+route}, respondWith: value => {response = value;}});
    assert.equal(await response, fresh);
    assert.equal(calls.at(-1).options.cache, 'no-store');
  }
  assert.equal(calls.length, 4);
});
