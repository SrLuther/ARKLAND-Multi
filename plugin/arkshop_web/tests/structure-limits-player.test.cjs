const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(require('node:path').join(__dirname, '../static/index.html'), 'utf8');
const start = html.indexOf('async function loadStructureLimits(force) {');
const source = html.slice(start, html.indexOf('\nfunction formatFarmInterval', start));

test('player view labels native observations, tribe scope and unavailable history honestly', async () => {
  const host = {}, events = {};
  const context = vm.createContext({document: {getElementById: id => id.endsWith('-events') ? events : host},
    _auth: {authenticated: true}, API: '', escHtml: s => String(s).replaceAll('<', '&lt;'), fmtDate: String,
    fetch: async () => ({ok: true, json: async () => ({ok: true, integration: 'native_observation',
      license: null, history_available: false, maps: [{map_id: '04', map_name: 'Omega', scope: 'tribe',
        inventory_state: 'observed', global_used: 20, global_primary: 2500, global_remaining_primary: 2480,
        extra_percentage: 25, lpe: 625, global_max: 3125, note: 'Conferência integral pendente.',
        specific: [{blueprint: '/game/box.box', name: '<Especial>', used: 20, leg: 15, lee: 15, remaining_primary: 0}]}]})})});
  vm.runInContext(source, context);
  await vm.runInContext('loadStructureLimits(true)', context);
  assert.match(host.innerHTML, /Contagem observada/);
  assert.match(host.innerHTML, /Estruturas compartilhadas da sua tribo/);
  assert.match(host.innerHTML, /&lt;Especial>/);
  assert.match(host.innerHTML, /LEE 15/);
  assert.match(events.innerHTML, /histórico de movimentações ainda não está integrado/);
  assert.doesNotMatch(host.innerHTML, /Inventário validado<\/span>/);
});
