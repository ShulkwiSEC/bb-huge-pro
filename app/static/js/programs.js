(() => {
  const root = document.getElementById('programs-list');
  if (!root) return;
  const rows = [...root.querySelectorAll('.program-row')];
  const search = document.getElementById('prog-search');
  const platform = document.getElementById('prog-platform');
  const sort = document.getElementById('prog-sort');
  const buttons = [...document.querySelectorAll('[data-filter]')];
  const heatRank = {needs: 0, progress: 1, idle: 2, paused: 3};
  let filter = 'all';
  function applyFilters() {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    let visible = 0;
    rows.forEach(row => {
      const d = row.dataset;
      row.hidden = !((filter === 'all' || d.heat === filter) && (platform.value === 'all' || d.platform === platform.value) && terms.every(term => d.search.includes(term)));
      if (!row.hidden) visible++;
    });
    const compare = {
      priority: (a, b) => heatRank[a.dataset.heat] - heatRank[b.dataset.heat] || Number(a.dataset.activity) - Number(b.dataset.activity),
      recent: (a, b) => Number(a.dataset.activity) - Number(b.dataset.activity),
      name: (a, b) => a.dataset.name.localeCompare(b.dataset.name),
      signals: (a, b) => Number(b.dataset.signals) - Number(a.dataset.signals),
      findings: (a, b) => Number(b.dataset.findings) - Number(a.dataset.findings)
    }[sort.value];
    rows.sort(compare).forEach(row => root.appendChild(row));
    document.getElementById('no-results').hidden = visible !== 0;
    document.getElementById('programs-count').textContent = `${visible} of ${rows.length} programs`;
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filter === filter)));
  }
  document.getElementById('programs-controls').addEventListener('submit', event => event.preventDefault());
  search.addEventListener('input', applyFilters);
  platform.addEventListener('change', applyFilters);
  sort.addEventListener('change', applyFilters);
  buttons.forEach(button => button.addEventListener('click', () => { filter = button.dataset.filter; applyFilters(); }));
  document.getElementById('programs-reset').addEventListener('click', () => {
    search.value = ''; platform.value = 'all'; sort.value = 'priority'; filter = 'all';
    applyFilters(); search.focus();
  });
  document.addEventListener('keydown', event => {
    if (event.key !== '/' || /^(INPUT|SELECT|TEXTAREA)$/.test(event.target.tagName)) return;
    event.preventDefault(); search.focus();
  });
  applyFilters();
})();
