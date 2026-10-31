(() => {
  const page = document.querySelector('.finding-page');
  if (!page) return;

  function renderMarkdown(root = document) {
  if (window.marked && window.DOMPurify) {
    marked.setOptions({ breaks: true, gfm: true });
    root.querySelectorAll('[data-markdown]:not([data-markdown-rendered])').forEach((element) => {
      element.innerHTML = DOMPurify.sanitize(marked.parse(element.textContent));
      element.dataset.markdownRendered = "true";
    });
    if (window.hljs) document.querySelectorAll('[data-markdown] pre code').forEach((code) => hljs.highlightElement(code));
  }

  }
  renderMarkdown();
  document.addEventListener('bb:updated', event => renderMarkdown(event.detail.root));

  const tabs = [...document.querySelectorAll('[role="tab"]')];
  const activateTab = (tab, updateHash = true) => {
    tabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle('is-active', active);
      item.setAttribute('aria-selected', active);
      item.tabIndex = active ? 0 : -1;
      const panel = document.getElementById(item.getAttribute('aria-controls'));
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });
    if (updateHash) history.replaceState(null, '', `#${tab.dataset.tab}`);
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activateTab(tab));
    tab.addEventListener('keydown', (event) => {
      let next = index;
      if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
      else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
      else if (event.key === 'Home') next = 0;
      else if (event.key === 'End') next = tabs.length - 1;
      else return;
      event.preventDefault();
      activateTab(tabs[next]);
      tabs[next].focus();
    });
  });
  const requestedTab = tabs.find((tab) => `#${tab.dataset.tab}` === window.location.hash);
  if (requestedTab) activateTab(requestedTab, false);

  const copy = async (text, button) => {
    if (!text) return;
    const original = button.textContent;
    try {
      await navigator.clipboard.writeText(text);
      button.classList.add('is-copied');
      button.textContent = '✓ Copied';
      setTimeout(() => { button.classList.remove('is-copied'); button.textContent = original; }, 1600);
    } catch (_) {
      window.alert('Clipboard access was blocked by the browser.');
    }
  };
  document.querySelectorAll('[data-copy-target]').forEach((button) => button.addEventListener('click', () => {
    copy(document.getElementById(button.dataset.copyTarget)?.value || '', button);
  }));
  document.querySelector('[data-copy-all]')?.addEventListener('click', (event) => {
    const text = ['raw-description', 'raw-poc'].map((id) => document.getElementById(id)?.value || '').filter(Boolean).join('\n\n---\n\n');
    copy(text, event.currentTarget);
  });

  document.querySelector('[data-copy-md]')?.addEventListener('click', async (event) => {
    const button = event.currentTarget;
    try {
      const response = await fetch(button.dataset.copyMd);
      if (!response.ok) throw new Error();
      copy(await response.text(), button);
    } catch (_) {
      window.alert('Could not load the Markdown report.');
    }
  });

  const modal = document.getElementById('share-modal');
  const formBody = document.getElementById('share-form-body');
  const result = document.getElementById('share-result');
  const generateButton = document.getElementById('confirm-share-btn');
  let returnFocus;
  const closeModal = () => { modal.hidden = true; document.body.style.overflow = ''; returnFocus?.focus(); };
  const openModal = (trigger) => {
    returnFocus = trigger;
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
    formBody.hidden = false;
    result.hidden = true;
    document.getElementById('share-passphrase').value = '';
    document.getElementById('share-expiration').value = '1week';
    document.getElementById('share-burn-after-reading').checked = false;
    generateButton.disabled = false;
    generateButton.textContent = 'Generate link';
    document.getElementById('share-passphrase').focus();
  };
  document.querySelector('[data-open-share]')?.addEventListener('click', (event) => openModal(event.currentTarget));
  document.querySelectorAll('[data-close-share]').forEach((button) => button.addEventListener('click', closeModal));
  modal.addEventListener('click', (event) => { if (event.target === modal) closeModal(); });
  modal.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const focusable = [...modal.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled])')].filter((element) => !element.closest('[hidden]'));
    const first = focusable[0];
    const last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && !modal.hidden) closeModal(); });

  generateButton.addEventListener('click', async () => {
    generateButton.disabled = true;
    generateButton.textContent = 'Generating…';
    const data = new FormData();
    data.append('passphrase', document.getElementById('share-passphrase').value);
    data.append('expiration', document.getElementById('share-expiration').value);
    data.append('burn_after_reading', document.getElementById('share-burn-after-reading').checked ? 'true' : 'false');
    try {
      const response = await fetch(page.dataset.shareUrl, { method: 'POST', body: data });
      const payload = await response.json();
      if (!response.ok || !payload.success) throw new Error(payload.error || 'Unable to create share link');
      formBody.hidden = true;
      result.hidden = false;
      document.getElementById('share-link-url').value = payload.url;
      const reminder = document.getElementById('share-passphrase-reminder');
      reminder.hidden = !payload.passphrase;
      document.getElementById('share-passphrase-value').textContent = payload.passphrase || '';
    } catch (error) {
      window.alert(error.message);
      generateButton.disabled = false;
      generateButton.textContent = 'Generate link';
    }
  });
  document.getElementById('copy-share-link').addEventListener('click', (event) => copy(document.getElementById('share-link-url').value, event.currentTarget));
})();

// Action menu: close after choosing an item or tapping elsewhere.
document.addEventListener('click', (event) => {
  document.querySelectorAll('.action-menu[open]').forEach((menu) => {
    if (!menu.contains(event.target) || event.target.closest('.action-menu__panel a, .action-menu__panel button')) menu.open = false;
  });
});
