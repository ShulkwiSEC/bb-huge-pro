// Client-side search / filter / sort for settings lists (ported from oh-my-ctf).
document.querySelectorAll('[data-inv]').forEach((bar) => {
  const list = document.getElementById(bar.dataset.inv);
  if (!list) return;
  const search = bar.querySelector('[data-inv-search]');
  const filters = [...bar.querySelectorAll('[data-inv-filter]')];
  const sorter = bar.querySelector('[data-inv-sort]');
  const counter = bar.querySelector('[data-inv-count]');
  const items = [...list.children].filter((el) => el.dataset.search !== undefined);
  const refresh = () => {
    const q = (search?.value || '').trim().toLowerCase();
    let shown = 0;
    items.forEach((el) => {
      el.hidden = !((!q || el.dataset.search.toLowerCase().includes(q)) &&
        filters.every((f) => !f.value || el.dataset[f.dataset.invFilter] === f.value));
      if (!el.hidden) shown++;
    });
    if (sorter?.value) {
      items.sort((a, b) => (a.dataset[sorter.value] || '').localeCompare(b.dataset[sorter.value] || ''));
      items.forEach((el) => list.appendChild(el));
    }
    if (counter) counter.textContent = `${shown} / ${items.length}`;
  };
  bar.addEventListener('input', refresh);
  bar.addEventListener('change', refresh);
  refresh();
});
