(() => {
  'use strict';
  const root = document.getElementById('gr-settings');
  if (!root) return;
  const U = JSON.parse(root.dataset.urls);
  const CSRF = root.dataset.csrf;
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];
  function h(tag, attrs = {}, ...children) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === 'class') el.className = value;
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
      else if (value !== false && value != null) el.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) if (child != null) el.append(child.nodeType ? child : document.createTextNode(child));
    return el;
  }
  async function post(url, json) {
    const response = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: JSON.stringify(json) });
    return response.json().catch(() => ({ ok: false, error: `Request failed (${response.status})` }));
  }

  // ── providers: test a saved connection, refresh and pick models ──────────────────────────────────
  const list = $('#gr-model-list');
  function drawModels(models) {
    if (!list) return;
    list.replaceChildren(...models.map(m => h('button', { type: 'button', role: 'option', 'data-model': m }, m)));
    list.hidden = $('#gr-model-filter').hidden = !models.length;
    $('#gr-model-filter').placeholder = `Search ${models.length} models`;
    const hint = $('#gr-model-hint'); if (hint) hint.hidden = models.length > 0;
    $('#gr-models').replaceChildren(...models.map(m => h('option', { value: m })));
  }
  $$('[data-test]').forEach(button => button.addEventListener('click', async () => {
    const provider = button.dataset.test;
    const out = $(`[data-result="${provider}"]`) || $('.gr-test-result');
    button.disabled = true;
    if (out) { out.dataset.ok = ''; out.textContent = 'Testing…'; }
    const r = await post(U.test, { provider });
    button.disabled = false;
    if (out) {
      out.dataset.ok = r.ok ? 1 : 0;
      out.textContent = r.ok ? `Connected in ${r.ms} ms · ${r.models.length} models` : r.error || 'Connection failed';
    }
    if (r.ok && provider === $('#gr-models-form [name=model_provider]')?.value) drawModels(r.models);
  }));
  let lastField = $('[data-target=model]');
  $$('[data-target]').forEach(input => input.addEventListener('focus', () => { lastField = input; }));
  if (list) {
    list.addEventListener('click', e => {
      const model = e.target.closest('[data-model]')?.dataset.model;
      if (!model || !lastField) return;
      lastField.value = model;
      $$('[data-model]', list).forEach(b => b.setAttribute('aria-selected', b.dataset.model === model));
    });
    $('#gr-model-filter').addEventListener('input', e => {
      const q = e.target.value.toLowerCase();
      $$('[data-model]', list).forEach(b => { b.hidden = !b.dataset.model.toLowerCase().includes(q); });
    });
  }

  // ── ontology: visual editor over the same JSON the server validates ──────────────────────────────
  const json = $('#gr-onto-json');
  if (json) {
    let onto;
    try { onto = JSON.parse(json.value || '{}'); } catch (error) { onto = {}; }
    onto.entities = onto.entities || [];
    onto.relationships = onto.relationships || [];
    onto.relationship_patterns = onto.relationship_patterns || {};
    const patterns = () => Object.entries(onto.relationship_patterns).flatMap(([rel, pairs]) => pairs.map(([a, b]) => ({ rel, a, b })));
    function sync() {
      const clean = {};
      if (onto.entities.length) clean.entities = onto.entities;
      if (onto.relationships.length) clean.relationships = onto.relationships;
      if (Object.keys(onto.relationship_patterns).length) clean.relationship_patterns = onto.relationship_patterns;
      json.value = JSON.stringify(clean, null, 2);
    }
    const select = (options, value, onchange, label) => {
      const el = h('select', { class: 'gr-input', 'aria-label': label }, options.map(o => h('option', { value: o, selected: o === value }, o)));
      el.addEventListener('change', () => onchange(el.value));
      return el;
    };
    function renderChips(key, box) {
      box.replaceChildren(...onto[key].map(name => h('span', {}, name,
        h('button', { type: 'button', 'aria-label': `Remove ${name}`, onclick: () => {
          onto[key] = onto[key].filter(n => n !== name);
          if (key === 'relationships') delete onto.relationship_patterns[name];
          if (key === 'entities') for (const rel of Object.keys(onto.relationship_patterns)) {
            onto.relationship_patterns[rel] = onto.relationship_patterns[rel].filter(([a, b]) => a !== name && b !== name);
            if (!onto.relationship_patterns[rel].length) delete onto.relationship_patterns[rel];
          }
          render();
        } }, '×'))));
      if (!onto[key].length) box.append(h('span', { class: 'gr-muted', style: 'border:0;background:none' }, 'Any type allowed'));
    }
    function renderPatterns() {
      const box = $('#gr-onto-patterns');
      const rows = patterns();
      box.replaceChildren(...rows.map((p, i) => h('div', { class: 'gr-pattern' },
        select(onto.relationships, p.rel, v => update(i, { rel: v }), 'Relationship'),
        select(onto.entities, p.a, v => update(i, { a: v }), 'From type'),
        select(onto.entities, p.b, v => update(i, { b: v }), 'To type'),
        h('button', { class: 'btn sm', type: 'button', 'aria-label': 'Remove pattern', onclick: () => { rows.splice(i, 1); store(rows); render(); } }, '×'))));
      if (!rows.length) box.append(h('p', { class: 'gr-muted' }, 'No patterns: any relationship can connect any entity types.'));
    }
    function store(rows) {
      onto.relationship_patterns = {};
      rows.forEach(({ rel, a, b }) => { (onto.relationship_patterns[rel] = onto.relationship_patterns[rel] || []).push([a, b]); });
    }
    function update(i, change) { const rows = patterns(); Object.assign(rows[i], change); store(rows); sync(); }
    function render() { renderChips('entities', $('#gr-onto-entities')); renderChips('relationships', $('#gr-onto-relationships')); renderPatterns(); sync(); }
    function add(key, input) {
      const value = input.value.trim();
      if (value && value.length <= 80 && !onto[key].includes(value)) onto[key].push(value);
      input.value = ''; render();
    }
    $$('[data-add]').forEach(button => button.addEventListener('click', () => add(button.dataset.add, $(button.dataset.add === 'entities' ? '#gr-onto-entity-in' : '#gr-onto-rel-in'))));
    [['#gr-onto-entity-in', 'entities'], ['#gr-onto-rel-in', 'relationships']].forEach(([sel, key]) => $(sel).addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); add(key, e.target); }
    }));
    $('#gr-onto-pattern-add').addEventListener('click', () => {
      if (!onto.relationships.length || !onto.entities.length) return $('#gr-onto-patterns').prepend(h('p', { class: 'gr-muted' }, 'Add at least one entity type and one relationship type first.'));
      const rows = patterns(); rows.push({ rel: onto.relationships[0], a: onto.entities[0], b: onto.entities[0] }); store(rows); render();
    });
    $('#gr-onto-suggest').addEventListener('click', async e => {
      e.target.disabled = true;
      try {
        const data = await (await fetch(U.graph, { credentials: 'same-origin' })).json();
        data.nodes.forEach(n => { if (!onto.entities.includes(n.type)) onto.entities.push(n.type); });
        data.edges.forEach(x => { if (x.type && !onto.relationships.includes(x.type)) onto.relationships.push(x.type); });
        render();
      } catch (error) { /* leave the ontology unchanged */ }
      e.target.disabled = false;
    });
    json.addEventListener('change', () => {  // advanced edits flow back into the visual editor
      try { const next = JSON.parse(json.value || '{}'); onto = { entities: [], relationships: [], relationship_patterns: {}, ...next }; render(); } catch (error) { /* server validates */ }
    });
    render();
  }

  // ── enrichment: program context preview ──────────────────────────────────────────────────────────
  const program = $('#gr-ctx-program');
  if (program) program.addEventListener('change', async () => {
    const out = $('#gr-ctx-out');
    if (!program.value) return out.replaceChildren();
    out.replaceChildren(h('p', { class: 'gr-muted' }, 'Loading…'));
    const url = root.dataset.context.replace('/0.json', `/${program.value}.json`);
    let data;
    try { data = await (await fetch(url, { credentials: 'same-origin' })).json(); } catch (error) { return out.replaceChildren(h('p', { class: 'gr-muted' }, 'Could not load context.')); }
    out.replaceChildren(...(data.links.length ? [h('table', { class: 'gr-table' },
      h('thead', {}, h('tr', {}, ['Program entity', 'Shared concept', 'Relationship', 'Documents'].map(t => h('th', {}, t)))),
      h('tbody', {}, data.links.map(l => h('tr', {},
        h('td', {}, l.program_entity.label, h('div', { class: 'gr-muted' }, `${l.program_entity.kind} · ${l.program_entity.assertion}`)),
        h('td', {}, l.knowledge.label, h('div', { class: 'gr-muted' }, l.knowledge.concept)),
        h('td', {}, h('span', { class: 'gr-chip' }, `${l.link.relation} · ${l.link.assertion}`), h('div', { class: 'gr-muted' }, `${l.link.review} · ${l.link.basis}`)),
        h('td', {}, `${l.knowledge.document_count} `, l.knowledge.documents.slice(0, 3).map(d => h('div', { class: 'gr-muted' }, d.path)))))))]
      : [h('p', { class: 'gr-empty' }, 'No approved shared concept matches this program\'s technologies, CWEs or parameter names yet.')]));
  });
})();
