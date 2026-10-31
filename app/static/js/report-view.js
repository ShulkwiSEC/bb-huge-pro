// Reader enhancements for rendered reports (.writeup-content): contents column with scroll-spy,
// reading progress, code copy/wrap controls and image zoom. Headings stay as written ("1. Summary").
(() => {
  const root = document.querySelector('.writeup-content');
  if (!root || root.dataset.enhanced) return;
  root.dataset.enhanced = '1';

  const heads = [...root.querySelectorAll('h1[id], h2[id], h3[id]')];
  const words = (root.textContent.match(/\S+/g) || []).length;
  const aside = root.closest('.report-reader')?.querySelector('.report-toc');
  const bar = document.createElement('div');
  bar.className = 'reading-progress';
  bar.innerHTML = '<span></span>';
  document.body.append(bar);
  let percent = null;

  if (aside && heads.length > 2) {
    const box = document.createElement('details');
    box.open = matchMedia('(min-width: 1100px)').matches;
    box.innerHTML = `<summary><b>Contents</b><span>${heads.length} sections · ${Math.max(1, Math.ceil(words / 220))} min · <i class="report-percent">0%</i></span></summary><nav></nav>`;
    const nav = box.querySelector('nav');
    percent = box.querySelector('.report-percent');
    heads.forEach((h) => {
      const a = document.createElement('a');
      a.href = `#${h.id}`;
      a.textContent = h.textContent.trim();
      a.className = `toc-${h.tagName.toLowerCase()}`;
      nav.append(a);
    });
    aside.append(box);
    aside.hidden = false;
    nav.addEventListener('click', (e) => {
      const a = e.target.closest('a');
      if (!a) return;
      e.preventDefault();
      document.getElementById(a.hash.slice(1))?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  const links = aside ? [...aside.querySelectorAll('nav a')] : [];
  const update = () => {
    const rect = root.getBoundingClientRect();
    const pct = Math.min(100, Math.max(0, (-rect.top / Math.max(1, rect.height - innerHeight)) * 100));
    bar.firstChild.style.width = `${pct}%`;
    bar.hidden = rect.bottom < 0 || rect.top > innerHeight;
    if (percent) percent.textContent = `${Math.round(pct)}%`;
    let active = '';
    heads.forEach((h) => { if (h.getBoundingClientRect().top <= 120) active = h.id; });
    links.forEach((a) => a.classList.toggle('active', a.hash === `#${active}`));
  };
  addEventListener('scroll', update, { passive: true });
  addEventListener('resize', update);
  update();

  // Code blocks: language label + Wrap/Copy. Long one-line payloads wrap by default on phones.
  const narrow = matchMedia('(max-width: 700px)').matches;
  root.querySelectorAll('.highlight').forEach((block) => {
    const pre = block.querySelector('pre');
    if (!pre) return;
    let label = block.querySelector('.filename');
    if (!label) { label = document.createElement('span'); label.className = 'filename'; label.textContent = 'Code'; block.prepend(label); }
    const tools = document.createElement('span');
    tools.className = 'code-tools';
    const wrap = document.createElement('button');
    wrap.type = 'button'; wrap.textContent = 'Wrap'; wrap.setAttribute('aria-pressed', String(narrow));
    wrap.addEventListener('click', () => {
      const on = wrap.getAttribute('aria-pressed') !== 'true';
      wrap.setAttribute('aria-pressed', String(on));
      block.classList.toggle('is-wrapped', on);
    });
    const copy = document.createElement('button');
    copy.type = 'button'; copy.textContent = 'Copy';
    copy.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(pre.textContent.replace(/\n$/, '')); copy.textContent = 'Copied'; }
      catch (_) { copy.textContent = 'Blocked'; }
      setTimeout(() => { copy.textContent = 'Copy'; }, 1400);
    });
    tools.append(wrap, copy);
    label.append(tools);
    block.classList.toggle('is-wrapped', narrow);
  });

  // Evidence images: click to enlarge in a native dialog.
  const dialog = document.createElement('dialog');
  dialog.className = 'report-lightbox';
  dialog.innerHTML = '<img alt=""><button type="button" aria-label="Close image">×</button>';
  dialog.addEventListener('click', () => dialog.close());
  document.body.append(dialog);
  root.querySelectorAll('img').forEach((img) => {
    img.loading = 'lazy';
    img.tabIndex = 0;
    img.title = img.alt ? `${img.alt} — click to enlarge` : 'Click to enlarge';
    const open = () => { dialog.querySelector('img').src = img.src; dialog.querySelector('img').alt = img.alt; dialog.showModal(); };
    img.addEventListener('click', open);
    img.addEventListener('keydown', (e) => { if (e.key === 'Enter') open(); });
  });
})();
