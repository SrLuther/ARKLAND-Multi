const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../static/structure-limits-ui.js'), 'utf8');
const functions = source.slice(source.indexOf('  function readSpecificRow('), source.indexOf('  async function savePolicy('));
function row(extra = '') {
  const fields = {'data-sl-name': {value: 'AutoCrafter'}, 'data-sl-blueprint': {value: '/Game/Mods/Auto.Auto'},
    'data-sl-leg': {value: '5'}, 'data-sl-lee': {value: extra}, 'data-sl-lee-hint': {textContent: ''}};
  return {fields, querySelector: key => fields[key.slice(1, -1)]};
}
function context(rows) {
  const elements = {'sl-global': {value: '1000'}, 'sl-percent': {value: '25'}, 'sl-lpe-preview': {}, 'sl-max-preview': {}};
  const ctx = vm.createContext({$: id => elements[id], document: {querySelectorAll: () => rows}, number: String});
  vm.runInContext(functions, ctx);
  return {ctx, elements};
}
test('blank stays automatic; custom and zero survive saving and percentage changes', () => {
  const automatic = row(), custom = row('5'), zero = row('0');
  const {ctx, elements} = context([automatic, custom, zero]);
  assert.equal(Object.hasOwn(ctx.readSpecificRow(automatic), 'LEE'), false);
  assert.equal(ctx.readSpecificRow(custom).LEE, 5);
  assert.equal(ctx.readSpecificRow(zero).LEE, 0);
  ctx.updateExtras();
  assert.match(automatic.fields['data-sl-lee-hint'].textContent, /Automático: 2.*total com licença: 7/);
  assert.match(custom.fields['data-sl-lee-hint'].textContent, /Personalizado: 5.*total com licença: 10/);
  assert.match(zero.fields['data-sl-lee-hint'].textContent, /Personalizado: 0.*total com licença: 5/);
  elements['sl-percent'].value = '100';
  ctx.updateExtras();
  assert.match(automatic.fields['data-sl-lee-hint'].textContent, /Automático: 5/);
  assert.equal(custom.fields['data-sl-lee'].value, '5');
  assert.equal(zero.fields['data-sl-lee'].value, '0');
  assert.equal(elements['sl-lpe-preview'].textContent, '1000');
});
test('invalid manual extras cannot be saved', () => {
  for (const value of ['-1', '1.5', 'Infinity', '1000000001']) {
    const current = row(value), {ctx} = context([current]);
    assert.throws(() => ctx.readSpecificRow(current), /LEE/);
  }
});
