(() => {
  const requests = new Map();
  const etags = new Map();
  const renderedKeys = new Map();
  const timers = new Map();
  const submitting = new WeakSet();
  const edits = new WeakMap();
  const key = node => node.nodeType === 1 ? (node.id || node.dataset.liveKey ||
    (node.tagName === 'FORM' && node.hasAttribute('action') ? `form:${node.getAttribute('action')}:${node.querySelector('input[name=tag], input[name=answer]')?.getAttribute('value') || ''}` : null)) : null;

  // Keep matching DOM nodes: focused controls, open details, listeners and local drafts survive.
  function patchNode(current, incoming) {
    if (current.nodeType !== incoming.nodeType || current.nodeName !== incoming.nodeName) {
      current.replaceWith(incoming.cloneNode(true));
      return;
    }
    if (current.nodeType !== 1) {
      if (current.nodeValue !== incoming.nodeValue) current.nodeValue = incoming.nodeValue;
      return;
    }
    const control = /^(INPUT|TEXTAREA|SELECT)$/.test(current.tagName);
    const dirty = control && (current === document.activeElement || current.closest('form')?.dataset.bbDirty === 'true');
    const value = control ? current.value : null;
    const checked = current.checked;
    const open = current.open;
    const tab = current.matches('.tab-panel, [role="tabpanel"]');
    const active = current.classList.contains('active');
    const isActive = current.classList.contains('is-active');
    const hidden = current.hidden;
    const scrollTop = current.scrollTop, scrollLeft = current.scrollLeft;
    for (const attr of [...current.attributes]) {
      if (attr.name === 'data-bb-dirty' || attr.name === 'aria-busy') continue;
      if (!incoming.hasAttribute(attr.name)) current.removeAttribute(attr.name);
    }
    for (const attr of [...incoming.attributes]) {
      if (current.getAttribute(attr.name) !== attr.value) current.setAttribute(attr.name, attr.value);
    }
    const children = [...current.childNodes];
    const keyed = new Map(children.filter(node => key(node)).map(node => [key(node), node]));
    const used = new Set();
    let cursor = current.firstChild;
    for (const child of [...incoming.childNodes]) {
      const childKey = key(child);
      let existing = childKey ? keyed.get(childKey) : children.find(node => !used.has(node) && !key(node) && node.nodeType === child.nodeType && node.nodeName === child.nodeName);
      if (existing) {
        used.add(existing);
        if (existing !== cursor) current.insertBefore(existing, cursor);
        patchNode(existing, child);
        cursor = existing.nextSibling;
      } else {
        const inserted = child.cloneNode(true);
        current.insertBefore(inserted, cursor);
      }
    }
    children.forEach(child => { if (!used.has(child) && child.parentNode === current) child.remove(); });
    if (current.tagName === 'DETAILS') current.open = open;
    if (tab) {
      current.classList.toggle('active', active);
      current.classList.toggle('is-active', isActive);
      current.hidden = hidden;
    }
    if (control && dirty) current.value = value;
    else if (current.tagName === 'SELECT') current.value = incoming.value;
    if (current.tagName === 'INPUT' && /^(checkbox|radio)$/.test(current.type)) current.checked = checked;
    current.scrollTop = scrollTop;
    current.scrollLeft = scrollLeft;
  }

  function notify(message, category = 'info') {
    const status = document.getElementById('fragment-status');
    if (status) status.textContent = message;
    const container = document.getElementById('toast-container');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast ${['success', 'error'].includes(category) ? category : 'info'}`;
    toast.textContent = message;
    container.append(toast);
    setTimeout(() => toast.remove(), 5000);
  }

  function update(target, html) {
    const template = document.createElement('template');
    template.innerHTML = html;
    template.content.querySelectorAll('script').forEach(script => script.remove());
    const incoming = template.content.querySelector(`#${CSS.escape(target.id)}`);
    if (!incoming) throw new Error('The refreshed section was missing. Try again.');
    const focused = target.contains(document.activeElement) ? document.activeElement : null;
    const scrollX = window.scrollX, scrollY = window.scrollY;
    patchNode(target, incoming);
    if (focused && !focused.isConnected) {
      target.setAttribute('tabindex', '-1');
      target.focus({preventScroll: true});
    }
    window.scrollTo(scrollX, scrollY);
    document.dispatchEvent(new CustomEvent('bb:updated', {detail: {root: target}}));
    startPolling();
  }

  async function refresh(url, fragment, targetId) {
    const target = document.getElementById(targetId);
    if (!target) return null;
    requests.get(targetId)?.abort();
    const controller = new AbortController();
    requests.set(targetId, controller);
    const timeout = setTimeout(() => controller.abort(), 15000);
    const cacheKey = `${fragment}:${url}`;
    const headers = {'Accept': 'application/json', 'X-BB-Fragment': fragment};
    if (renderedKeys.get(targetId) === cacheKey && etags.has(cacheKey)) headers['If-None-Match'] = etags.get(cacheKey);
    target.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(url, {headers, signal: controller.signal, cache: 'no-store'});
      if (response.status === 304) return false;
      if (response.status === 401) throw new Error('Your session expired. Sign in to continue.');
      if (!response.ok) throw new Error(`Unable to refresh (${response.status}). Try again.`);
      const payload = await response.json();
      if (controller.signal.aborted) return null;
      update(target, payload.html);
      renderedKeys.set(targetId, cacheKey);
      const etag = response.headers.get('ETag');
      if (etag) etags.set(cacheKey, etag);
      // Keep the small cache bounded while operators try many filter combinations.
      if (etags.size > 100) etags.delete(etags.keys().next().value);
      Object.entries(payload.counts || {}).forEach(([id, count]) => {
        const element = document.getElementById(id);
        if (element) element.textContent = count;
      });
      if (payload.pending_inbox !== undefined) document.querySelectorAll('[data-bb-inbox-count]').forEach(element => {
        element.textContent = payload.pending_inbox;
        const signal = element.closest('.inbox-signal');
        if (signal) { signal.setAttribute('aria-label', `${payload.pending_inbox} messages awaiting action`); signal.querySelector('small').textContent = payload.pending_inbox === 1 ? 'request awaiting you' : 'requests awaiting you'; }
        if (element.hasAttribute('data-bb-hide-zero')) element.hidden = payload.pending_inbox === 0;
      });
      return true;
    } catch (error) {
      if (error.name === 'AbortError' && requests.get(targetId) !== controller) return null;
      throw error;
    } finally {
      clearTimeout(timeout);
      if (requests.get(targetId) === controller) {
        requests.delete(targetId);
        target.removeAttribute('aria-busy');
      }
    }
  }

  const visible = root => {
    if (root.hidden) return false;
    if (!root.hasAttribute('data-bb-visible')) return true;
    const panel = root.closest('.tab-panel, [role="tabpanel"]');
    if (panel && (panel.hidden || (panel.matches('.tab-panel') && !panel.classList.contains('active')))) return false;
    return !root.querySelector('.tab-panel') || !!root.querySelector('.tab-panel.active');
  };

  function startPolling() {
    document.querySelectorAll('[data-bb-poll][data-bb-fragment]').forEach(root => {
      if (timers.has(root)) return;
      const state = {timer: null, failures: 0};
      timers.set(root, state);
      const poll = async () => {
        if (!root.isConnected) { timers.delete(root); return; }
        if (!document.hidden && visible(root) && !requests.has(root.id)) {
          try {
            await refresh(window.location.href, root.dataset.bbFragment, root.id);
            state.failures = 0;
          } catch (error) {
            state.failures++;
            if (state.failures === 1) notify(error.message, 'error');
          }
        }
        state.timer = setTimeout(poll, Math.min(60000, Number(root.dataset.bbPoll) * 2 ** Math.min(state.failures, 3)));
      };
      state.poll = poll;
      state.timer = setTimeout(poll, Number(root.dataset.bbPoll));
    });
    for (const [root, state] of timers) if (!root.isConnected) {
      clearTimeout(state.timer);
      timers.delete(root);
    }
  }

  function markDirty(event) {
    const form = event.target.closest('form');
    if (form) {
      form.dataset.bbDirty = 'true';
      edits.set(form, (edits.get(form) || 0) + 1);
    }
  }
  document.addEventListener('input', markDirty);
  document.addEventListener('change', event => {
    markDirty(event);
    if (event.target.matches('[data-bb-auto-submit]')) event.target.form.requestSubmit();
  });

  function updateExports(url) {
    document.querySelectorAll('[data-bb-export]').forEach(link => {
      const destination = new URL(url, window.location.href);
      destination.searchParams.set('export', link.dataset.bbExport);
      link.href = destination.href;
    });
  }

  function setFilters(form, url) {
    const params = new URL(url, window.location.href).searchParams;
    [...form.elements].forEach(control => {
      if (!control.name) return;
      const fallback = control.name === 'sort' ? 'newest' : form.dataset.bbFilter === 'inbox' && control.name === 'status' ? 'pending' : '';
      control.value = params.has(control.name) ? params.get(control.name) : fallback;
    });
  }

  document.addEventListener('submit', async event => {
    const form = event.target;
    const fragment = form.dataset.bbAction || form.dataset.bbFilter;
    if (!fragment || event.defaultPrevented) return;
    event.preventDefault();
    if (submitting.has(form)) return;
    const targetId = form.dataset.bbTarget;
    const data = new FormData(form, event.submitter);
    const action = (event.submitter?.hasAttribute('formaction') ? event.submitter.formAction : null) || form.getAttribute('action') || window.location.href;
    if (form.dataset.bbFilter) {
      const url = new URL(action, window.location.href);
      url.search = new URLSearchParams(data).toString();
      try {
        const result = await refresh(url.href, fragment, targetId);
        if (result === null) return;
        history.pushState(null, '', url.pathname + url.search + window.location.hash);
        updateExports(url.href);
        document.dispatchEvent(new CustomEvent('bb:filtered'));
      } catch (error) { notify(error.message, 'error'); }
      return;
    }
    submitting.add(form);
    const version = edits.get(form) || 0;
    const buttons = [...form.querySelectorAll('button[type="submit"], input[type="submit"]')];
    const disabled = buttons.map(button => button.disabled);
    buttons.forEach(button => { button.disabled = true; });
    let saved = false;
    let buttonsRestored = false;
    try {
      const response = await fetch(action, {method: 'POST', body: data,
        signal: AbortSignal.timeout(15000),
        headers: {'Accept': 'application/json', 'X-BB-Action': '1'}});
      if (response.status === 401) throw new Error('Your session expired. Sign in to continue.');
      if (!response.ok) throw new Error(`Unable to save (${response.status}). Try again.`);
      const payload = await response.json();
      const failed = (payload.messages || []).some(([category]) => ['error', 'warning'].includes(category));
      saved = !failed;
      (payload.messages || []).forEach(([category, message]) => notify(message, category));
      if (saved && (edits.get(form) || 0) === version) {
        form.reset();
        delete form.dataset.bbDirty;
      }
      if (saved && form.dataset.bbClose) document.getElementById(form.dataset.bbClose).style.display = 'none';
      buttons.forEach((button, i) => { if (button.isConnected) button.disabled = disabled[i]; });
      buttonsRestored = true;
      // Stay on the same page and retain its filters, hash and scroll position.
      await refresh(window.location.href, fragment, targetId);
    } catch (error) {
      const message = ['TimeoutError', 'AbortError'].includes(error.name) ? 'The save timed out. Check the refreshed section before trying again; the request may have completed.' : error.message;
      notify(saved ? `Saved, but the section could not refresh. ${message}` : message, 'error');
    } finally {
      if (!buttonsRestored) buttons.forEach((button, i) => { if (button.isConnected) button.disabled = disabled[i]; });
      submitting.delete(form);
    }
  });

  document.addEventListener('click', async event => {
    const link = event.target.closest('[data-bb-filter-link]');
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const form = document.querySelector(`[data-bb-filter="${link.dataset.bbFilterLink}"]`);
    try {
      const result = await refresh(link.href, link.dataset.bbFilterLink, link.dataset.bbTarget);
      if (result === null) return;
      if (form) setFilters(form, link.href);
      history.pushState(null, '', link.href);
      updateExports(link.href);
      document.dispatchEvent(new CustomEvent('bb:filtered'));
    } catch (error) { notify(error.message, 'error'); }
  });
  window.addEventListener('popstate', () => document.querySelectorAll('[data-bb-filter]').forEach(form => {
    setFilters(form, window.location.href);
    updateExports(window.location.href);
    refresh(window.location.href, form.dataset.bbFilter, form.dataset.bbTarget).catch(error => notify(error.message, 'error'));
  }));
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) for (const [root, state] of timers) if (visible(root) && !requests.has(root.id)) {
      clearTimeout(state.timer);
      state.poll();
    }
  });
  window.BBUI = {refresh, notify};
  startPolling();
})();
