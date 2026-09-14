(() => {
  const root = document.getElementById('programs-groups');
  if (!root) return;
  const groups = [...root.querySelectorAll('.program-group')];
  const rows = [...root.querySelectorAll('.program-row')];
  const search = document.getElementById('prog-search');
  const platform = document.getElementById('prog-platform');
  const sort = document.getElementById('prog-sort');
  const buttons = [...document.querySelectorAll('[data-filter]')];
  const numericKey = {activity: 'activity', signals: 'signals', findings: 'findings', confirmed: 'confirmed', newest: 'created', oldest: 'created'};
  let filter = 'all';
  function applyFilters() {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    const key = numericKey[sort.value];
    let visible = 0;
    rows.forEach(row => {
      const d = row.dataset;
      row.hidden = !((filter === 'all' || d.heat === filter) && (platform.value === 'all' || d.platform === platform.value) && terms.every(term => d.search.includes(term)));
      if (!row.hidden) visible++;
    });
    groups.forEach(group => {
      const list = group.querySelector('.programs-list');
      const members = [...list.children];
      members.sort((a, b) => key
        ? (sort.value === 'oldest' ? 1 : -1) * (Number(a.dataset[key]) - Number(b.dataset[key])) || Number(a.dataset.order) - Number(b.dataset.order)
        : Number(a.dataset.order) - Number(b.dataset.order)).forEach(row => list.appendChild(row));
      const shown = members.filter(row => !row.hidden).length;
      group.hidden = shown === 0;
      group.querySelector('.group-title span').textContent = shown;
    });
    document.getElementById('no-results').hidden = visible !== 0;
    document.getElementById('programs-count').textContent = `${visible} of ${rows.length} programs`;
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filter === filter)));
  }
  root.addEventListener('click', event => {
    const toggle = event.target.closest('.pr-toggle');
    if (!toggle) return;
    const open = toggle.getAttribute('aria-expanded') !== 'true';
    toggle.setAttribute('aria-expanded', String(open));
    document.getElementById(toggle.getAttribute('aria-controls')).hidden = !open;
  });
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
