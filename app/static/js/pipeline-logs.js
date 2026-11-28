/* Logs tab behaviour. Everything is delegated from `document`, and every card's view state lives in the Map `S`
 * (keyed by job id), because live-fragments.js patches #tab-logs from the server every few seconds and wipes any attribute,
 * class, input value or <pre> text the user changed. `bb:updated` re-applies the Map; the raw <pre> is rebuilt from it. */
(() => {
  if (window.__bbLogs) return;
  window.__bbLogs = true;

  const MAX_LINES = 5000;      // per card, oldest dropped
  const FOLLOW_MS = 2000;
  const TAIL = 131072;         // first load = the last TAIL bytes; Download has the whole file
  const S = new Map();         // job id -> {view, source, sources, lines, carry, offset, size, q, follow, info, loaded, loading, scroll, wasLive}
  const F = {q: '', status: ''};
  let quiet = false;           // true while re-applying after a patch: ignore the scroll events it causes

  const root = () => document.getElementById('tab-logs');
  const cards = () => [...document.querySelectorAll('#tab-logs .log-card')];
  const st = card => {
    const id = card.dataset.jobId;
    if (!S.has(id)) S.set(id, {view: 'activity', source: '', sources: [], lines: [], carry: '', offset: null, size: 0, q: '', follow: true, info: '', loaded: false, loading: false, scroll: 0, wasLive: false});
    return S.get(id);
  };
  const live = card => card.dataset.live === '1';
  const shown = card => card.open && card.offsetParent !== null && !document.hidden;

  // ---- raw line rendering ----------------------------------------------------------------------------------------
  function classify(line) {
    if (/^====/.test(line)) return 'ln-hdr';
    const exit = /^---- exit=(-?\d+)/.exec(line);
    if (exit) return exit[1] === '0' && !/reason=(?!ok|exit)\w+/.test(line) ? 'ln-ok' : 'ln-err';
    if (/^---- spawn failed|\b(error|fatal|panic|traceback|exception|segfault)\b/i.test(line) || /\bexit(?:ed)?[ =:]+(?:code[ =:]*)?[1-9]\d*\b/i.test(line)) return 'ln-err';
    if (/\bwarn(?:ing)?\b|^err\|/i.test(line) || /\b(timeout|killed|retry)\b/i.test(line)) return 'ln-warn';
    return '';
  }

  function lineNode(text, q) {
    const el = document.createElement('span');
    el.className = ('ln ' + classify(text)).trim();
    const at = q ? text.toLowerCase().indexOf(q) : -1;
    if (at < 0) { el.textContent = text || ' '; return el; }
    el.append(text.slice(0, at));
    const mark = document.createElement('mark');
    mark.textContent = text.slice(at, at + q.length);
    el.append(mark, text.slice(at + q.length));
    return el;
  }

  const pre = card => card.querySelector('[data-log-raw]');
  const match = (text, q) => !q || text.toLowerCase().includes(q);

  function renderAll(card) {
    const s = st(card), p = pre(card);
    if (!p) return;
    const q = s.q.trim().toLowerCase(), frag = document.createDocumentFragment();
    let n = 0;
    for (const line of s.lines) if (match(line, q)) { frag.append(lineNode(line, q)); n++; }
    if (!n) {
      const empty = document.createElement('span');
      empty.className = 'ln';
      empty.dataset.empty = '1';
      empty.textContent = s.loading ? 'Loading...' : s.loaded ? (q ? 'No line matches the search.' : 'This log is empty.') : '';
      frag.append(empty);
    }
    p.replaceChildren(frag);
    p.scrollTop = s.follow ? p.scrollHeight : s.scroll;
    info(card, n);
  }

  function appendLines(card, lines) {
    const s = st(card), p = pre(card), q = s.q.trim().toLowerCase();
    if (!p) return;
    if (p.firstElementChild?.dataset.empty) p.replaceChildren();
    for (const line of lines) if (match(line, q)) p.append(lineNode(line, q));
    while (p.childElementCount > MAX_LINES) p.firstElementChild.remove();
    if (s.follow) p.scrollTop = p.scrollHeight;
    info(card);
  }

  function info(card, shownCount) {
    const s = st(card), el = card.querySelector('[data-log-info]');
    if (!el) return;
    const count = shownCount ?? pre(card)?.childElementCount ?? 0;
    const bytes = s.size > 1048576 ? (s.size / 1048576).toFixed(1) + ' MB' : s.size > 1024 ? Math.round(s.size / 1024) + ' KB' : s.size + ' B';
    el.textContent = s.info || (s.loaded ? `${count}${s.q ? ' matching' : ''} lines · ${bytes}${live(card) && s.follow ? ' · following' : ''}` : '');
  }

  // ---- fetching --------------------------------------------------------------------------------------------------
  function setSources(card, s, names) {
    if (!Array.isArray(names) || !names.length) return;
    s.sources = names;
    const select = card.querySelector('[data-log-source]');
    if (!select) return;
    const label = n => n === 'run' ? 'run.log (all transitions)' : n === 'job' ? 'worker job log' : `${n}.log (commands, argv, exit codes)`;
    select.replaceChildren(...names.map(n => Object.assign(document.createElement('option'), {value: n, textContent: label(n), selected: n === s.source})));
  }

  async function load(card, follow) {
    const s = st(card);
    if (s.loading) return;
    s.loading = true;
    s.source = s.source || card.dataset.defaultSource || 'run';
    const url = new URL(card.dataset.logUrl, location.href);
    url.searchParams.set('source', s.source);
    url.searchParams.set('limit', TAIL);
    if (follow && s.offset !== null) url.searchParams.set('offset', s.offset);
    if (!follow) renderAll(card);
    try {
      const res = await fetch(url, {headers: {'Accept': 'application/json'}, cache: 'no-store'});
      if (!res.ok) throw new Error(res.status === 401 ? 'Session expired. Sign in again.' : `HTTP ${res.status}`);
      const d = await res.json();
      if (s.source !== (d.source || s.source) && d.source) s.source = d.source;
      setSources(card, s, d.sources);
      s.info = '';
      s.loaded = true;
      if (!d.exists) {
        s.lines = []; s.carry = ''; s.offset = null; s.size = 0;
        s.info = 'No log file for this source yet.';
        return;
      }
      const rotated = follow && s.offset !== null && d.size < s.offset;
      const reset = !follow || rotated;
      let text = d.chunk || '';
      if (reset) {
        s.lines = []; s.carry = '';
        if (d.size > TAIL && !follow) {   // the tail started mid-file: drop the cut first line and say so
          text = text.slice(text.indexOf('\n') + 1);
          s.lines.push('... earlier output not shown. Download for the whole file.');
        }
      }
      s.offset = d.next_offset;
      s.size = d.size;
      text = s.carry + text;
      const complete = live(card) ? text.slice(0, text.lastIndexOf('\n') + 1) : text;   // a half-written last line waits for the next poll
      s.carry = text.slice(complete.length);
      const lines = complete ? complete.replace(/\n$/, '').split('\n') : [];
      s.lines.push(...lines);
      if (s.lines.length > MAX_LINES) s.lines.splice(0, s.lines.length - MAX_LINES);
      if (reset) renderAll(card); else if (lines.length) appendLines(card, lines); else info(card);
    } catch (error) {
      s.info = 'Could not read the log: ' + error.message;
      info(card);
    } finally {
      s.loading = false;
    }
  }

  // ---- applying stored state after the server patched the fragment ----------------------------------------------
  const fmt = sec => {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), x = sec % 60;
    return h ? `${h}h ${m}m` : m ? `${m}m ${x}s` : `${x}s`;
  };
  function durations(scope) {
    scope.querySelectorAll('[data-log-dur]').forEach(el => {
      const start = Date.parse(el.dataset.start && !/[zZ]|[+-]\d\d:?\d\d$/.test(el.dataset.start) ? el.dataset.start + 'Z' : el.dataset.start);
      if (isNaN(start)) { el.textContent = '-'; return; }
      const end = el.dataset.end ? Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(el.dataset.end) ? el.dataset.end : el.dataset.end + 'Z') : Date.now();
      el.textContent = fmt((end - start) / 1000);
    });
  }

  function filterCards() {
    const q = F.q.trim().toLowerCase();
    const groups = {active: ['running', 'queued', 'pending'], paused: ['paused', 'waiting_input', 'waiting_rate_limit', 'blocked_scope', 'blocked_drift'], failed: ['failed', 'killed', 'completed_with_errors']};
    cards().forEach(card => {
      const text = `${card.dataset.target} ${card.dataset.runId} ${card.dataset.status} ${card.querySelector('.log-chain')?.textContent || ''}`.toLowerCase();
      const ok = (!q || text.includes(q)) && (!F.status || (groups[F.status] || [F.status]).includes(card.dataset.status));
      card.style.display = ok ? '' : 'none';
    });
    document.querySelectorAll('#tab-logs [data-log-status]').forEach(b => b.classList.toggle('active-filter', b.dataset.logStatus === F.status));
    const input = document.getElementById('log-search-input');
    if (input && input !== document.activeElement) input.value = F.q;
  }

  function showView(card) {
    const s = st(card);
    card.querySelectorAll('[data-log-panel]').forEach(p => { p.hidden = p.dataset.logPanel !== s.view; });
    card.querySelectorAll('[data-log-view]').forEach(b => {
      const on = b.dataset.logView === s.view;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }

  function applyCard(card) {
    const s = st(card);
    showView(card);
    const find = card.querySelector('[data-log-find]');
    if (find && find !== document.activeElement) find.value = s.q;
    const follow = card.querySelector('[data-log-follow]');
    if (follow) follow.checked = s.follow;
    if (s.sources.length) setSources(card, s, s.sources);
    else if (card.querySelector('[data-log-source]')) card.querySelector('[data-log-source]').value = s.source || card.dataset.defaultSource;
    if (s.loaded || s.loading) renderAll(card);
    if (s.wasLive && !live(card) && s.loaded) load(card, true);   // the run just finished: fetch the tail end once more
    s.wasLive = live(card);
  }

  function applyAll() {
    quiet = true;
    cards().forEach(applyCard);
    filterCards();
    durations(root() || document);
    requestAnimationFrame(() => requestAnimationFrame(() => { quiet = false; }));
  }

  // ---- events ----------------------------------------------------------------------------------------------------
  document.addEventListener('bb:updated', event => {
    const r = event.detail?.root, tab = root();
    if (tab && (!r || r === tab || r.contains(tab))) applyAll();
  });

  document.addEventListener('click', event => {
    const t = event.target.closest('[data-log-view], [data-log-status], [data-log-reload], [data-log-copy], [data-log-download], [data-open-run]');
    if (!t) return;
    const card = t.closest('.log-card');
    if (t.matches('[data-open-run]')) {
      event.preventDefault();
      window.showMainTab?.('logs', document.getElementById('logs-tab-btn'));
      const target = cards().find(c => c.dataset.runId === t.dataset.openRun);
      if (target) { target.open = true; target.scrollIntoView({block: 'start', behavior: 'smooth'}); }
      else window.BBUI?.notify('That run is older than the 50 most recent runs shown here.', 'info');
      return;
    }
    if (t.matches('[data-log-status]')) { F.status = t.dataset.logStatus; filterCards(); return; }
    if (!card) return;
    const s = st(card);
    if (t.matches('[data-log-view]')) {
      s.view = t.dataset.logView;
      showView(card);
      if (s.view === 'raw' && !s.loaded) load(card, false);
    } else if (t.matches('[data-log-reload]')) {
      s.offset = null; s.follow = true; s.loaded = false;
      load(card, false);
    } else if (t.matches('[data-log-copy]')) {
      const q = s.q.trim().toLowerCase();
      copy(t, s.view === 'raw' ? s.lines.filter(l => match(l, q)).join('\n') : (card.querySelector(`[data-log-panel="${s.view}"]`)?.innerText || '').trim());
    } else if (t.matches('[data-log-download]')) {
      const url = new URL(card.dataset.downloadUrl, location.href);
      url.searchParams.set('source', s.source || card.dataset.defaultSource);
      t.href = url.href;
    }
  });

  document.addEventListener('input', event => {
    const t = event.target;
    if (t.matches('[data-log-filter]')) { F.q = t.value; filterCards(); }
    else if (t.matches('[data-log-find]')) {
      const card = t.closest('.log-card'), s = st(card);
      s.q = t.value;
      renderAll(card);
    }
  });

  document.addEventListener('change', event => {
    const t = event.target, card = t.closest?.('.log-card');
    if (!card) return;
    const s = st(card);
    if (t.matches('[data-log-source]')) {
      s.source = t.value; s.offset = null; s.loaded = false; s.lines = []; s.carry = '';
      load(card, false);
    } else if (t.matches('[data-log-follow]')) {
      s.follow = t.checked;
      if (s.follow) { const p = pre(card); if (p) p.scrollTop = p.scrollHeight; }
    }
  });

  // scroll does not bubble: capture it. Scrolling up pauses following, scrolling back to the bottom resumes it.
  document.addEventListener('scroll', event => {
    const p = event.target;
    if (quiet || !(p instanceof Element) || !p.matches('[data-log-raw]')) return;
    const card = p.closest('.log-card');
    if (!card) return;
    const s = st(card);
    s.scroll = p.scrollTop;
    const bottom = p.scrollHeight - p.scrollTop - p.clientHeight < 24;
    if (bottom !== s.follow) {
      s.follow = bottom;
      const box = card.querySelector('[data-log-follow]');
      if (box) box.checked = bottom;
      info(card);
    }
  }, true);

  function copy(button, text) {
    const done = () => { const o = button.textContent; button.textContent = 'Copied'; setTimeout(() => { button.textContent = o; }, 1500); };
    (navigator.clipboard?.writeText(text) || Promise.reject()).then(done, () => {
      const area = Object.assign(document.createElement('textarea'), {value: text});
      document.body.append(area); area.select();
      try { document.execCommand('copy'); done(); } catch (_) { /* clipboard blocked */ }
      area.remove();
    });
  }

  // Live follow: only open cards of active runs on the Raw view, in a visible tab, until the user scrolls up.
  setInterval(() => {
    if (document.hidden || !root()) return;
    cards().forEach(card => {
      const s = st(card);
      if (live(card) && shown(card)) {
        durations(card);
        if (s.view === 'raw' && s.follow && s.loaded) load(card, true);
      }
    });
  }, FOLLOW_MS);

  const init = () => { if (root()) applyAll(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
