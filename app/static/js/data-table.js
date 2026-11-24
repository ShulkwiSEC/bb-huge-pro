(() => {
  const PAGE_SIZE = 20;
  const isNum = v => /^-?\d+(\.\d+)?$/.test(v);

  const initialized = new WeakMap();
  function initializeTables() {
  document.querySelectorAll('[data-table]').forEach(wrapper => {
    if (initialized.has(wrapper)) { initialized.get(wrapper)(); return; }
    const table = wrapper.querySelector('table');
    const tbody = table.tBodies[0];
    let rows = [...tbody.rows];
    const ths = [...table.tHead.rows[0].cells];
    const search = wrapper.querySelector('.data-table-search');
    const count = wrapper.querySelector('.data-table-count');
    const pager = wrapper.querySelector('.data-table-pager');
    const prev = wrapper.querySelector('.data-table-prev');
    const next = wrapper.querySelector('.data-table-next');
    const pageinfo = wrapper.querySelector('.data-table-pageinfo');
    let sortCol = -1;
    let sortDir = 1;
    let page = 0;
    let orderChanged = false;
    let framePending = false;
    const values = new WeakMap();

    function cacheValues() {
    rows.forEach(row => {
      const cells = [...row.cells].map(cell => cell.textContent.trim());
      // a cell may carry data-sort-value (e.g. severity rank) so it sorts by meaning, not alphabetically
      values.set(row, [...row.cells].map((cell, i) => cell.dataset.sortValue ?? cells[i]));
      row.dataset.tableSearch = cells.join(' ').toLowerCase();
    });

    }
    cacheValues();

    function render() {
      const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
      if (orderChanged) {
        rows.sort((a, b) => {
          const av = values.get(a)[sortCol];
          const bv = values.get(b)[sortCol];
          return (isNum(av) && isNum(bv) ? Number(av) - Number(bv) : av.localeCompare(bv)) * sortDir;
        });
        rows.forEach(row => tbody.appendChild(row));
        orderChanged = false;
      }
      const filtered = rows.filter(row => terms.every(term => row.dataset.tableSearch.includes(term)));
      const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
      page = Math.min(page, totalPages - 1);
      const start = page * PAGE_SIZE;
      const visiblePage = filtered.slice(start, start + PAGE_SIZE);
      const visible = new Set(visiblePage);
      rows.forEach(row => { row.hidden = !visible.has(row); });
      count.textContent = `${filtered.length} of ${rows.length}`;
      pager.hidden = totalPages <= 1;
      pageinfo.textContent = `${page + 1} / ${totalPages}`;
      prev.disabled = page === 0;
      next.disabled = page >= totalPages - 1;
    }

    search.addEventListener('input', () => {
      page = 0;
      if (framePending) return;
      framePending = true;
      requestAnimationFrame(() => { framePending = false; render(); });
    });
    prev.addEventListener('click', () => { page--; render(); });
    next.addEventListener('click', () => { page++; render(); });
    ths.forEach((th, i) => {
      const activate = () => {
        sortDir = sortCol === i ? -sortDir : 1;
        sortCol = i;
        orderChanged = true;
        ths.forEach(other => { other.classList.remove('sort-asc', 'sort-desc'); other.removeAttribute('aria-sort'); });
        th.classList.add(sortDir === 1 ? 'sort-asc' : 'sort-desc');
        th.setAttribute('aria-sort', sortDir === 1 ? 'ascending' : 'descending');
        page = 0;
        render();
      };
      th.addEventListener('click', activate);
      th.addEventListener('keydown', event => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        activate();
      });
    });

    initialized.set(wrapper, () => {
      rows = [...tbody.rows];
      cacheValues();
      if (sortCol >= 0) orderChanged = true;
      render();
    });
    render();
  });
  }
  initializeTables();
  document.addEventListener?.('bb:updated', initializeTables);
})();
