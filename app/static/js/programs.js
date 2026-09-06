(() => {
  const grid = document.getElementById('programs-grid');
  if (!grid) return;
  const cards = [...grid.querySelectorAll('.program-card')];
  const search = document.getElementById('prog-search');
  const platform = document.getElementById('prog-platform');
  const sort = document.getElementById('prog-sort');
  const buttons = [...document.querySelectorAll('[data-filter]')];
  let filter = 'all';
  function applyFilters() {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    let visible = 0;
    cards.forEach(card => {
      const d = card.dataset;
      const matchesStatus = filter === 'all' || (filter === 'active' && d.active === 'true') ||
        (filter === 'inactive' && d.active === 'false') || (filter === 'ready' && d.active === 'true' && Number(d.confirmed) > 0);
      card.hidden = !(matchesStatus && (platform.value === 'all' || d.platform === platform.value) && terms.every(term => d.search.includes(term)));
      if (!card.hidden) visible++;
    });
    const numericKey = {findings: 'findings', critical: 'critical', rewarded: 'rewarded', confirmed: 'confirmed', newest: 'created', oldest: 'created'}[sort.value];
    [...cards].sort((a, b) => {
      if (sort.value === 'name') return a.dataset.name.localeCompare(b.dataset.name);
      if (numericKey) return (sort.value === 'oldest' ? 1 : -1) * (Number(a.dataset[numericKey]) - Number(b.dataset[numericKey])) || Number(a.dataset.order) - Number(b.dataset.order);
      return Number(a.dataset.order) - Number(b.dataset.order);
    }).forEach(card => grid.appendChild(card));
    document.getElementById('no-results').hidden = visible !== 0;
    document.getElementById('programs-count').textContent = `${visible} of ${cards.length} programs`;
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filter === filter)));
  }
  document.getElementById('programs-controls').addEventListener('submit', event => event.preventDefault());
  search.addEventListener('input', applyFilters);
  platform.addEventListener('change', applyFilters);
  sort.addEventListener('change', applyFilters);
  buttons.forEach(button => button.addEventListener('click', () => { filter = button.dataset.filter; applyFilters(); }));
  document.getElementById('programs-reset').addEventListener('click', () => {
    search.value = ''; platform.value = 'all'; sort.value = 'default'; filter = 'all';
    applyFilters(); search.focus();
  });
  applyFilters();
})();
