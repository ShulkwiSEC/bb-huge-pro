(() => {
  'use strict';
  const app = document.getElementById('gr-app');
  if (!app) return;
  const U = JSON.parse(app.dataset.urls);
  const CSRF = app.dataset.csrf;
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const params = new URLSearchParams(location.search);

  // Elements are built with textContent only, so source content can never inject markup.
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

  async function api(url, { json, body, method } = {}) {
    const response = await fetch(url, {
      method: method || (json || body ? 'POST' : 'GET'), credentials: 'same-origin',
      headers: { 'X-CSRF-Token': CSRF, ...(json ? { 'Content-Type': 'application/json' } : {}) },
      body: json ? JSON.stringify(json) : body,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }

  // ── tabs ─────────────────────────────────────────────────────────────────────────────────────────
  $$('[role=tablist]').forEach(list => {
    const tabs = $$('[role=tab]', list);
    const select = tab => tabs.forEach(t => {
      const on = t === tab;
      t.setAttribute('aria-selected', on);
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute('aria-controls')).hidden = !on;
    });
    tabs.forEach((tab, i) => {
      tab.addEventListener('click', () => select(tab));
      tab.addEventListener('keydown', e => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1 }[e.key];
        if (next != null) { const t = tabs[(next + tabs.length) % tabs.length]; t.focus(); select(t); e.preventDefault(); }
      });
    });
  });

  // ── ingestion ────────────────────────────────────────────────────────────────────────────────────
  const results = $('#gr-results');
  const queue = () => $('#gr-auto').checked;
  function showResults(rows) {
    results.replaceChildren(...rows.map(r => h('li', { 'data-ok': r.ok ? 1 : 0 },
      h('span', {}, r.name),
      h('span', { class: 'gr-muted' }, !r.ok ? r.error : !r.created ? 'Already added' : r.job ? `Added · ${r.kind} · generating` : `Added · ${r.kind}`))));
  }
  async function send(task, label) {
    results.replaceChildren(h('li', {}, h('span', {}, label), h('span', { class: 'gr-muted' }, 'Working…')));
    try { showResults((await task()).results); }
    catch (error) { showResults([{ name: label, ok: false, error: error.message }]); }
    await Promise.all([pollJobs(), refreshSources(true)]);
    loadGraph();
  }
  const drop = $('#gr-drop');
  const upload = files => {
    const form = new FormData();
    [...files].slice(0, 25).forEach(file => form.append('files', file, file.name));
    form.append('queue', queue() ? '1' : '0');
    send(() => api(U.upload, { body: form }), `${Math.min(files.length, 25)} file(s)`);
  };
  ['dragenter', 'dragover'].forEach(name => drop.addEventListener(name, e => { e.preventDefault(); drop.dataset.over = 1; }));
  ['dragleave', 'drop'].forEach(name => drop.addEventListener(name, e => { e.preventDefault(); delete drop.dataset.over; }));
  drop.addEventListener('drop', e => e.dataTransfer.files.length && upload(e.dataTransfer.files));
  drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#gr-files').click(); } });
  $('#gr-files').addEventListener('change', e => { if (e.target.files.length) upload(e.target.files); e.target.value = ''; });
  $('#gr-paste-add').addEventListener('click', () => {
    const content = $('#gr-paste-body').value;
    if (!content.trim()) return showResults([{ name: 'Pasted text', ok: false, error: 'Paste some content first.' }]);
    send(() => api(U.connect, { json: { type: 'text', name: $('#gr-paste-name').value, content, queue: queue() } }), 'Pasted text')
      .then(() => { $('#gr-paste-body').value = ''; });
  });
  $('#gr-url-add').addEventListener('click', () => {
    const url = $('#gr-url').value.trim();
    if (url) send(() => api(U.connect, { json: { type: 'url', url, queue: queue() } }), url);
  });
  let notes = null;
  async function loadNotes() {
    if (notes) return;
    try { notes = (await api(U.notes)).files; } catch (error) { notes = []; }
    drawNotes();
  }
  function drawNotes() {
    const filter = $('#gr-notes-filter').value.toLowerCase();
    const list = $('#gr-notes-list');
    const keep = new Set($$('input:checked', list).map(i => i.value));
    const shown = notes.filter(n => n.toLowerCase().includes(filter)).slice(0, 200);
    list.replaceChildren(...(shown.length ? shown.map(n => h('label', {}, h('input', { type: 'checkbox', value: n, checked: keep.has(n) }), n))
      : [h('p', { class: 'gr-muted', style: 'padding:8px' }, 'No matching notes.')]));
  }
  $('#t-notes').addEventListener('click', loadNotes);
  $('#gr-notes-filter').addEventListener('input', () => notes && drawNotes());
  $('#gr-notes-add').addEventListener('click', () => {
    const paths = $$('#gr-notes-list input:checked').map(i => i.value);
    if (paths.length) send(() => api(U.connect, { json: { type: 'workspace', paths, queue: queue() } }), `${paths.length} note(s)`);
  });

  // ── source table, selection and bulk actions ─────────────────────────────────────────────────────
  const table = $('#gr-table');
  const bulk = $('#gr-bulk');
  const picks = () => $$('.gr-pick', table || document).filter(c => c.checked).map(c => Number(c.value));
  function selectionChanged(reload = true) {
    const ids = picks();
    $$('tr[data-id]', table || document).forEach(r => r.classList.toggle('gr-selected', ids.includes(Number(r.dataset.id)) || r.dataset.id === app.dataset.selected));
    bulk.hidden = !ids.length;
    $('#gr-bulk-n').textContent = `${ids.length} selected`;
    $('#gr-selcount').textContent = ids.length ? `${ids.length} checked` : '';
    $('#gr-bulk-delete').textContent = 'Delete';
    if (reload && $("#gr-scope").value === "selected") loadGraph();
  }
  if (table) {
    table.addEventListener('change', e => {
      if (e.target.id === 'gr-all') $$('.gr-pick', table).forEach(c => { c.checked = e.target.checked; });
      selectionChanged();
    });
  }
  let armed = null;
  $$('[data-bulk]').forEach(button => button.addEventListener('click', async () => {
    const action = button.dataset.bulk;
    const ids = picks();
    if (action === 'delete' && armed !== button) {
      armed = button; button.textContent = `Confirm delete ${ids.length}`;
      setTimeout(() => { if (armed === button) { armed = null; button.textContent = 'Delete'; } }, 4000);
      return;
    }
    armed = null;
    button.disabled = true;
    try {
      const r = await api(U.bulk, { json: { action, ids } });
      showResults([{ name: `${action} · ${r.done.length} done`, ok: true, created: true, kind: r.skipped.length ? `${r.skipped.length} skipped (wrong state)` : 'ok' }]);
    } catch (error) { showResults([{ name: action, ok: false, error: error.message }]); }
    button.disabled = false;
    await Promise.all([pollJobs(), refreshSources(true)]);
    if (action === 'delete') location.reload(); else loadGraph();
  }));
  $('#gr-bulk-graph').addEventListener('click', () => { $('#gr-scope').value = 'selected'; loadGraph(); });

  const STATES = { new: 'New', review: 'Needs review', approved: 'Approved', rejected: 'Rejected' };
  function rowEl(s) {
    return h('tr', { 'data-id': s.id },
      h('td', {}, h('input', { type: 'checkbox', class: 'gr-pick', value: s.id, 'aria-label': `Select ${s.name}` })),
      h('td', { class: 'gr-name', title: s.name }, h('a', { href: `${U.builder}?source=${s.id}` }, s.name)),
      h('td', {}, s.kind.toUpperCase(), s.origin !== 'portal' ? h('div', { class: 'gr-muted' }, s.origin) : null),
      h('td', { 'data-cell': 'state' }), h('td', { 'data-cell': 'graph', class: 'gr-muted' }));
  }
  function patchRow(row, s) {
    const state = $('[data-cell=state]', row);
    const active = s.job && ['queued', 'running'].includes(s.job.state);
    const pct = s.job && s.job.total ? Math.round(s.job.done * 100 / s.job.total) : 5;
    state.replaceChildren(h('span', { class: 'gr-chip', 'data-state': s.state }, STATES[s.state] || s.state),
      active ? h('div', { class: 'gr-bar' }, h('i', { style: `width:${pct}%` })) : null);
    $('[data-cell=graph]', row).textContent = s.nodes ? `${s.nodes} / ${s.edges}` : '–';
  }
  async function refreshSources(addNew) {
    if (!table) return;
    const query = new URLSearchParams({ limit: 50 });
    if (params.get('source_search')) query.set('search', params.get('source_search'));
    if (params.get('source_status')) query.set('status', params.get('source_status'));
    if (params.get('before')) query.set('before', params.get('before'));
    if (params.get('collection')) query.set('collection', params.get('collection'));
    let data;
    try { data = await api(`${U.sources}?${query}`); } catch (error) { return; }
    const body = $('tbody', table);
    for (const s of data.sources) {
      let row = $(`tr[data-id="${s.id}"]`, body);
      if (!row && addNew && !params.get('before')) { row = rowEl(s); body.prepend(row); }
      if (row) patchRow(row, s);
    }
    const present = new Set(data.sources.map(s => String(s.id)));
    // Under a status filter, a row whose state just changed no longer belongs in the view.
    if (params.get('source_status') && !params.get('before')) {
      $$('tr[data-id]', body).filter(row => !present.has(row.dataset.id)).forEach(row => row.replaceWith());
    }
    $$('tr[data-id]', body).forEach(row => { if (row.dataset.id === app.dataset.selected) row.classList.add('gr-selected'); });
    selectionChanged(false);
  }

  // ── jobs ─────────────────────────────────────────────────────────────────────────────────────────
  let timer = null, wasActive = false;
  async function jobAction(job, action) {
    try { await api(`${U.jobBase}${job.id}/${action}`, { method: 'POST', json: {} }); } catch (error) { showResults([{ name: `Job ${job.id}`, ok: false, error: error.message }]); }
    pollJobs();
  }
  function renderJobs(jobs) {
    const box = $('#gr-jobs');
    box.replaceChildren(...(jobs.length ? jobs.map(job => {
      const active = ['queued', 'running'].includes(job.state);
      const pct = job.state === 'done' ? 100 : job.total ? Math.round(job.done * 100 / job.total) : active ? 5 : 0;
      return h('div', { class: 'gr-job', 'data-job': job.id },
        h('div', { class: 'gr-job-head' },
          h('a', { class: 'gr-job-name', href: `${U.builder}?source=${job.source_id}` }, job.source || `Source ${job.source_id}`),
          h('span', { class: 'gr-chip', 'data-state': job.state }, job.state)),
        active || job.state === 'done' ? h('div', { class: 'gr-bar' }, h('i', { style: `width:${pct}%` })) : null,
        h('div', { class: 'gr-job-msg' }, job.total && active ? `Passage ${Math.min(job.done + 1, job.total)} of ${job.total}` : job.message || ''),
        h('div', { class: 'gr-actions' },
          active ? h('button', { class: 'btn sm', type: 'button', onclick: () => jobAction(job, 'cancel') }, 'Cancel') : null,
          ['failed', 'cancelled'].includes(job.state) ? h('button', { class: 'btn sm', type: 'button', onclick: () => jobAction(job, 'retry') }, 'Retry') : null));
    }) : [h('p', { class: 'gr-muted' }, 'No jobs yet.')]));
  }
  async function pollJobs() {
    clearTimeout(timer);
    let jobs = [];
    try { jobs = (await api(U.jobs)).jobs; } catch (error) { return; }
    renderJobs(jobs);
    const active = jobs.filter(j => ['queued', 'running'].includes(j.state)).length;
    $('#gr-running').textContent = active;
    $('#gr-jobs-count').textContent = active;
    if (wasActive && !active) { await refreshSources(true); loadGraph(); }
    wasActive = active > 0;
    if (active) { await refreshSources(false); timer = setTimeout(pollJobs, 2000); }
  }

  // ── graph explorer ───────────────────────────────────────────────────────────────────────────────
  const canvas = $('#gr-canvas');
  const ctx = canvas.getContext('2d');
  const inspector = $('#gr-inspector');
  const PALETTE = ['#8b7efa', '#42c6a5', '#e3a957', '#6fa8f8', '#e184a9', '#7bd36e', '#e86f5b', '#5cc2d6'];
  let G = { nodes: [], edges: [], byId: new Map() };
  let view = { x: 0, y: 0, k: 1 };
  let hidden = new Set(), hover = null, chosen = null, alpha = 0, frame = 0, dragNode = null, panning = null, size = { w: 1, h: 1 };
  const typeColor = new Map();

  function resize() {
    const box = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    size = { w: box.width, h: box.height };
    canvas.width = Math.max(1, box.width * ratio);
    canvas.height = Math.max(1, box.height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    draw();
  }
  new ResizeObserver(resize).observe(canvas);

  function empty(message) {
    const el = $('#gr-canvas-empty');
    el.hidden = !message;
    el.textContent = message || '';
  }
  async function loadGraph() {
    const scope = $('#gr-scope').value;
    const ids = scope === 'selected' ? picks() : scope === 'source' ? [Number(app.dataset.selected)] : [];
    if (scope === 'selected' && !ids.length) { setGraph({ nodes: [], edges: [] }); return empty('Check one or more sources to explore them.'); }
    let data;
    const q = ids.length ? `?ids=${ids.join(',')}` : scope === 'skills' ? '?collection=skills' : '';
    try { data = await api(`${U.graph}${q}`); }
    catch (error) { setGraph({ nodes: [], edges: [] }); return empty(error.message); }
    setGraph(data);
    $('#gr-graph-count').textContent = `${data.nodes.length} entities · ${data.edges.length} relationships${data.truncated ? ' (truncated)' : ''}`;
    empty(data.nodes.length ? '' : scope === 'approved' ? 'No approved graphs yet. Approve a source to see it here.' : 'This selection has no generated graph yet.');
  }
  function setGraph(data) {
    const old = new Map(G.nodes.map(n => [n.id, n]));
    G = { nodes: data.nodes.map((n, i) => {
      const prev = old.get(n.id);
      const angle = i * 2.399, radius = 20 * Math.sqrt(i + 1);
      return { ...n, x: prev ? prev.x : Math.cos(angle) * radius, y: prev ? prev.y : Math.sin(angle) * radius, vx: 0, vy: 0, deg: 0 };
    }), edges: [] };
    G.byId = new Map(G.nodes.map(n => [n.id, n]));
    G.edges = data.edges.map(e => ({ ...e, a: G.byId.get(e.source), b: G.byId.get(e.target) })).filter(e => e.a && e.b);
    G.edges.forEach(e => { e.a.deg++; e.b.deg++; });
    G.nodes.forEach(n => { if (!typeColor.has(n.type)) typeColor.set(n.type, PALETTE[typeColor.size % PALETTE.length]); });
    chosen = null; hover = null; inspector.hidden = true;
    $('#gr-entity-names').replaceChildren(...G.nodes.slice(0, 500).map(n => h('option', { value: n.label })));
    drawLegend();
    alpha = 1; fit(true); tick();
  }
  function drawLegend() {
    const counts = new Map();
    G.nodes.forEach(n => counts.set(n.type, (counts.get(n.type) || 0) + 1));
    $('#gr-legend').replaceChildren(...[...counts].map(([type, n]) => h('button', {
      type: 'button', 'aria-pressed': !hidden.has(type), onclick: e => {
        hidden.has(type) ? hidden.delete(type) : hidden.add(type);
        e.currentTarget.setAttribute('aria-pressed', !hidden.has(type)); draw();
      } }, h('i', { style: `background:${typeColor.get(type)}` }), `${type} · ${n}`)));
  }
  function step() {
    const nodes = G.nodes;
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 > 90000) continue;
        if (d2 < 1) { dx = Math.random() - .5; dy = Math.random() - .5; d2 = 1; }
        const f = 2200 * alpha / d2, d = Math.sqrt(d2);
        a.vx += dx / d * f; a.vy += dy / d * f; b.vx -= dx / d * f; b.vy -= dy / d * f;
      }
    }
    for (const e of G.edges) {
      const dx = e.b.x - e.a.x, dy = e.b.y - e.a.y, d = Math.hypot(dx, dy) || 1;
      const f = (d - 70) * .02 * alpha;
      e.a.vx += dx / d * f; e.a.vy += dy / d * f; e.b.vx -= dx / d * f; e.b.vy -= dy / d * f;
    }
    for (const n of nodes) {
      n.vx -= n.x * .004 * alpha; n.vy -= n.y * .004 * alpha;
      if (n !== dragNode) { n.x += n.vx; n.y += n.vy; }
      n.vx *= .6; n.vy *= .6;
    }
    alpha *= .985;
  }
  function tick() {
    cancelAnimationFrame(frame);
    if (alpha < .01 || document.hidden) return draw();
    step(); draw();
    frame = requestAnimationFrame(tick);
  }
  const radius = n => 5 + Math.min(10, Math.sqrt(n.deg) * 2.2);
  const toScreen = n => [n.x * view.k + view.x, n.y * view.k + view.y];
  function draw() {
    const css = getComputedStyle(canvas);
    const text = css.getPropertyValue('--text').trim() || '#ddd', muted = css.getPropertyValue('--muted').trim() || '#888';
    const accent = css.getPropertyValue('--accent').trim() || '#8b7efa';
    ctx.clearRect(0, 0, size.w, size.h);
    const near = new Set();
    const focus = hover || chosen;
    if (focus) { near.add(focus.id); G.edges.forEach(e => { if (e.a === focus) near.add(e.b.id); if (e.b === focus) near.add(e.a.id); }); }
    ctx.lineWidth = 1;
    for (const e of G.edges) {
      if (hidden.has(e.a.type) || hidden.has(e.b.type)) continue;
      const [x1, y1] = toScreen(e.a), [x2, y2] = toScreen(e.b);
      const lit = focus && (e.a === focus || e.b === focus);
      ctx.globalAlpha = focus ? (lit ? 1 : .12) : .55;
      ctx.strokeStyle = lit ? accent : muted;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      const angle = Math.atan2(y2 - y1, x2 - x1), r = radius(e.b) * Math.min(1.4, view.k) + 2;
      const tx = x2 - Math.cos(angle) * r, ty = y2 - Math.sin(angle) * r;
      ctx.beginPath(); ctx.moveTo(tx, ty);
      ctx.lineTo(tx - 7 * Math.cos(angle - .45), ty - 7 * Math.sin(angle - .45));
      ctx.lineTo(tx - 7 * Math.cos(angle + .45), ty - 7 * Math.sin(angle + .45)); ctx.closePath();
      ctx.fillStyle = ctx.strokeStyle; ctx.fill();
      if ((lit || view.k > 1.4) && e.type) {
        ctx.globalAlpha = lit ? 1 : .8; ctx.fillStyle = muted; ctx.font = '10px sans-serif'; ctx.textAlign = 'center';
        ctx.fillText(e.type, (x1 + x2) / 2, (y1 + y2) / 2 - 3);
      }
    }
    for (const n of G.nodes) {
      if (hidden.has(n.type)) continue;
      const [x, y] = toScreen(n), r = radius(n) * Math.min(1.5, Math.max(.7, view.k));
      ctx.globalAlpha = focus && !near.has(n.id) ? .18 : 1;
      ctx.fillStyle = typeColor.get(n.type) || accent;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
      if (n === chosen) { ctx.strokeStyle = text; ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = 1; }
      if (view.k > .7 || n.deg > 2 || n === focus || near.has(n.id)) {
        ctx.fillStyle = text; ctx.font = '11px sans-serif'; ctx.textAlign = 'center';
        ctx.fillText(n.label.length > 26 ? `${n.label.slice(0, 25)}…` : n.label, x, y + r + 12);
      }
    }
    ctx.globalAlpha = 1;
  }
  function fit(snap) {
    const nodes = G.nodes.filter(n => !hidden.has(n.type));
    if (!nodes.length) { view = { x: size.w / 2, y: size.h / 2, k: 1 }; return draw(); }
    // While the layout is still settling, aim for the final spread rather than the seed positions.
    const spread = snap ? Math.max(60, 26 * Math.sqrt(nodes.length)) : 0;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    nodes.forEach(n => { x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x); y1 = Math.max(y1, n.y); });
    const w = Math.max(x1 - x0, spread * 2, 80), hgt = Math.max(y1 - y0, spread * 2, 80);
    const k = Math.min(1.6, .85 * Math.min(size.w / w, size.h / hgt));
    view = { k, x: size.w / 2 - (x0 + x1) / 2 * k, y: size.h / 2 - (y0 + y1) / 2 * k };
    draw();
  }
  const pointer = e => { const box = canvas.getBoundingClientRect(); return [e.clientX - box.left, e.clientY - box.top]; };
  const pick = (px, py) => {
    for (let i = G.nodes.length - 1; i >= 0; i--) {
      const n = G.nodes[i];
      if (hidden.has(n.type)) continue;
      const [x, y] = toScreen(n);
      if (Math.hypot(px - x, py - y) <= radius(n) * Math.min(1.5, Math.max(.7, view.k)) + 3) return n;
    }
    return null;
  };
  let moved = false;
  canvas.addEventListener('pointerdown', e => {
    const [px, py] = pointer(e), n = pick(px, py);
    moved = false; canvas.setPointerCapture(e.pointerId);
    if (n) { dragNode = n; } else { panning = { px, py, x: view.x, y: view.y }; canvas.classList.add('dragging'); }
  });
  canvas.addEventListener('pointermove', e => {
    const [px, py] = pointer(e);
    if (dragNode) {
      moved = true; dragNode.x = (px - view.x) / view.k; dragNode.y = (py - view.y) / view.k; alpha = Math.max(alpha, .3); tick();
    } else if (panning) {
      moved = true; view.x = panning.x + px - panning.px; view.y = panning.y + py - panning.py; draw();
    } else {
      const n = pick(px, py);
      if (n !== hover) { hover = n; canvas.style.cursor = n ? 'pointer' : ''; draw(); }
    }
  });
  canvas.addEventListener('pointerup', () => {
    if (dragNode && !moved) choose(dragNode);
    else if (!dragNode && !moved) choose(null);
    dragNode = null; panning = null; canvas.classList.remove('dragging');
  });
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    const [px, py] = pointer(e), k = Math.min(4, Math.max(.2, view.k * (e.deltaY < 0 ? 1.12 : .89)));
    view.x = px - (px - view.x) * k / view.k; view.y = py - (py - view.y) * k / view.k; view.k = k; draw();
  }, { passive: false });
  $('#gr-fit').addEventListener('click', () => fit(false));

  function choose(node) {
    chosen = node;
    if (!node) { inspector.hidden = true; return draw(); }
    const out = G.edges.filter(e => e.a === node), inn = G.edges.filter(e => e.b === node);
    const link = (n) => h('a', { href: '#', onclick: ev => { ev.preventDefault(); choose(n); } }, n.label);
    inspector.replaceChildren(
      h('button', { class: 'btn sm', type: 'button', style: 'float:right', 'aria-label': 'Close inspector', onclick: () => choose(null) }, '×'),
      h('h4', {}, node.label), h('span', { class: 'gr-chip' }, node.type),
      node.excerpt ? h('blockquote', {}, node.excerpt) : null,
      h('p', { class: 'gr-muted' }, 'Sources: ', node.sources.map((id, i) => [i ? ', ' : '', h('a', { href: `${U.builder}?source=${id}` }, `#${id}`)])),
      out.length ? h('div', {}, h('b', {}, 'Outgoing'), h('ul', {}, out.slice(0, 25).map(e => h('li', {}, `${e.type} → `, link(e.b))))) : null,
      inn.length ? h('div', {}, h('b', {}, 'Incoming'), h('ul', {}, inn.slice(0, 25).map(e => h('li', {}, link(e.a), ` → ${e.type}`)))) : null);
    inspector.hidden = false;
    draw();
  }
  $('#gr-find').addEventListener('change', e => {
    const q = e.target.value.trim().toLowerCase();
    const match = q && (G.nodes.find(n => n.label.toLowerCase() === q) || G.nodes.find(n => n.label.toLowerCase().includes(q)));
    if (!match) return;
    view.x = size.w / 2 - match.x * view.k; view.y = size.h / 2 - match.y * view.k;
    choose(match);
  });
  $('#gr-scope').addEventListener('change', loadGraph);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { tick(); pollJobs(); } });

  // ── chat ─────────────────────────────────────────────────────────────────────────────────────────
  const form = $('#gr-chat-form');
  form.addEventListener('submit', async e => {
    if (!e.submitter || e.submitter.value !== 'chat') return;
    e.preventDefault();
    const question = $('#gr-question').value.trim();
    if (!question) return;
    const scope = $('#gr-chat-scope').value;
    const ids = scope === 'selected' ? picks() : [];
    const box = $('#gr-response');
    if (scope === 'selected' && !ids.length) return box.append(h('p', { class: 'gr-muted' }, 'Check sources in the table first, or search all approved sources.'));
    const pending = h('article', { class: 'gr-turn' }, h('h4', {}, question), h('p', { class: 'gr-answer gr-muted' }, 'Searching approved evidence…'));
    $('#gr-chat-empty')?.remove();
    box.append(pending); box.scrollTop = box.scrollHeight;
    e.submitter.disabled = true;
    try {
      const r = await api(U.chat, { json: { question, ids, previous: !!$('#gr-prev')?.checked } });
      pending.replaceChildren(h('h4', {}, r.question), h('p', { class: 'gr-answer' }, r.answer),
        r.evidence.length ? h('ol', {}, r.evidence.map(hit => h('li', {}, h('a', { href: hit.url }, hit.name), ' ',
          h('small', {}, `${hit.document_id || `gr-${hit.source_id}`} · revision ${hit.revision}`),
          h('div', {}, hit.fact)))) : null);
      $('#gr-question').value = '';
    } catch (error) { pending.replaceChildren(h('h4', {}, question), h('p', { class: 'gr-answer' }, error.message)); }
    e.submitter.disabled = false; box.scrollTop = box.scrollHeight;
  });

  // ── start ────────────────────────────────────────────────────────────────────────────────────────
  if (app.dataset.selected) $('#gr-scope').value = 'source'; else $('#gr-scope').value = 'approved';
  selectionChanged();
  resize();
  loadGraph();
  pollJobs();
})();
