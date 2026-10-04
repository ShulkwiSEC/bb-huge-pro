// Deterministic DOM fixture: filtering must preserve rows and avoid reordering on every keystroke.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
function control(value = '') {
  return {value, textContent: '', hidden: false, dataset: {}, handlers: {},
    addEventListener(type, fn) { this.handlers[type] = fn; },
    setAttribute() {}, removeAttribute() {}, focus() {},
    classList: {add() {}, remove() {}}};
}
function runtime(document) {
  let frames = [];
  return {document, requestAnimationFrame(fn) { frames.push(fn); return frames.length; },
    flush() { const pending = frames; frames = []; pending.forEach(fn => fn()); }};
}
{
  let appends = 0;
  const search = control();
  const platform = control('all');
  const sort = control('priority');
  const grid = {appendChild() { appends++; }};
  const count = control();
  const section = {hidden: false, querySelector(sel) { return sel === '.programs-list' ? grid : count; }};
  const rows = ['alpha', 'beta'].map(name => ({hidden: false, dataset: {name, search: name, platform: 'private', heat: 'idle', activity: '1', signals: '0', findings: '0'}, closest() { return section; }}));
  const root = {querySelectorAll(sel) { return sel === '.programs-platform' ? [section] : rows; }};
  const ids = {'programs-sections': root, 'prog-search': search, 'prog-platform': platform,
    'prog-sort': sort, 'programs-controls': control(), 'programs-reset': control(),
    'no-results': control(), 'programs-count': control()};
  const ctx = runtime({getElementById(id) { return ids[id]; }, querySelectorAll() { return []; }, addEventListener() {}});
  vm.runInNewContext(fs.readFileSync('app/static/js/programs.js', 'utf8'), ctx);
  const initial = appends;
  search.value = 'a'; search.handlers.input();
  search.value = 'alpha'; search.handlers.input();
  ctx.flush();
  assert.equal(rows[0].hidden, false); assert.equal(rows[1].hidden, true);
  assert.equal(ids['programs-count'].textContent, '1 of 2 programs');
  assert.equal(appends, initial, 'search should not reparent every program row');
}
{
  let appends = 0;
  const rows = ['alpha', 'beta'].map(text => ({hidden: false, dataset: {}, cells: [{textContent: text}]}));
  const tbody = {rows, appendChild() { appends++; }};
  const search = control(); const count = control();
  const elements = {'table': {tBodies: [tbody], tHead: {rows: [{cells: [control()]}]}},
    '.data-table-search': search, '.data-table-count': count, '.data-table-pager': control(),
    '.data-table-prev': control(), '.data-table-next': control(), '.data-table-pageinfo': control()};
  const wrapper = {querySelector(sel) { return elements[sel]; }};
  const ctx = runtime({querySelectorAll() { return [wrapper]; }});
  vm.runInNewContext(fs.readFileSync('app/static/js/data-table.js', 'utf8'), ctx);
  const initial = appends;
  search.value = 'a'; search.handlers.input();
  search.value = 'alpha'; search.handlers.input();
  ctx.flush();
  assert.equal(rows[0].hidden, false); assert.equal(rows[1].hidden, true);
  assert.equal(count.textContent, '1 of 2');
  assert.equal(appends, initial, 'search should not reparent table rows');
}
console.log('Frontend filtering checks passed');
