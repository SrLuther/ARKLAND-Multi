const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../static/structure-limits-ui.js'), 'utf8');
const functions = source.slice(source.indexOf('  function structureTeleportCommand('), source.indexOf('  async function loadStructures('));
function fixture(reply) {
  const copied = [], messages = [];
  const context = vm.createContext({Date, Number, encodeURIComponent,
    state: {server: {server_id: '05', label: 'Mapa 05', teleport_available: true}, structures: [{structure_id: '106145572', position: {x: 1, y: 2, z: 3}}]},
    api: async () => reply, navigator: {clipboard: {writeText: async text => copied.push(text)}},
    feedback: (id, text) => messages.push(text)});
  vm.runInContext(functions, context);
  return {context, copied, messages};
}
test('never copies raw structure origin, copies only fresh verified response', async () => {
  const {context, copied} = fixture({verified: true, checked_at_unix: Date.now()/1000, position: {x: 201, y: 202, z: 303}});
  await vm.runInContext('copyStructureTeleport({dataset: {slTeleport: "0"}})', context);
  assert.deepEqual(copied, ['cheat SetPlayerPos 201.000 202.000 303.000']);
  assert.equal(vm.runInContext('structureTeleportCommand(state.structures[0])', context), '');
});
test('failed and stale checks never offer a command or fall back to raw origin', async () => {
  for (const reply of [{verified: false, error: 'Sem piso'}, {verified: true, checked_at_unix: Date.now()/1000-11, position: {x: 201,y: 202,z: 303}}]) {
    const {context, copied, messages} = fixture(reply);
    await vm.runInContext('copyStructureTeleport({dataset: {slTeleport: "0"}})', context);
    assert.equal(copied.length, 0);
    assert.ok(messages.some(text => /inválida|expirou/.test(text)));
  }
});
test('changing selected map during query discards the reply', async () => {
  const {context, copied} = fixture({verified: true, checked_at_unix: Date.now()/1000, position: {x: 201,y: 202,z: 303}});
  vm.runInContext('api = async () => {state.server.server_id="03"; return {verified:true, checked_at_unix:Date.now()/1000, position:{x:201,y:202,z:303}};}', context);
  await vm.runInContext('copyStructureTeleport({dataset: {slTeleport: "0"}})', context);
  assert.equal(copied.length, 0);
});
