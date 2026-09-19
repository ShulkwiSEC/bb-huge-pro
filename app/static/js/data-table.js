(() => {
  const PAGE_SIZE = 20;
  const isNum = v => /^-?\d+(\.\d+)?$/.test(v);

  document.querySelectorAll('[data-table]').forEach(wrapper => {
    const table = wrapper.querySelector('table');
    const tbody = table.tBodies[0];
    const rows = [...tbody.rows];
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

    rows.forEach(row => {
      row.dataset.tableSearch = [...row.cells].map(cell => cell.textContent.trim().toLowerCase()).join(' ');
    });

    function render() {
      const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const filtered = rows.filter(row => terms.every(term => row.dataset.tableSearch.includes(term)));
      if (sortCol >= 0) {
        filtered.sort((a, b) => {
          const av = a.cells[sortCol].textContent.trim();
          const bv = b.cells[sortCol].textContent.trim();
          const cmp = isNum(av) && isNum(bv) ? parseFloat(av) - parseFloat(bv) : av.localeCompare(bv);
          return cmp * sortDir;
        });
      }
      const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
      page = Math.min(page, totalPages - 1);
      const start = page * PAGE_SIZE;
      const visiblePage = filtered.slice(start, start + PAGE_SIZE);
      const visible = new Set(visiblePage);
      rows.forEach(row => { row.hidden = !visible.has(row); });
      visiblePage.forEach(row => tbody.appendChild(row));
      count.textContent = `${filtered.length} of ${rows.length}`;
      pager.hidden = totalPages <= 1;
      pageinfo.textContent = `${page + 1} / ${totalPages}`;
      prev.disabled = page === 0;
      next.disabled = page >= totalPages - 1;
    }

    search.addEventListener('input', () => { page = 0; render(); });
    prev.addEventListener('click', () => { page--; render(); });
    next.addEventListener('click', () => { page++; render(); });
    ths.forEach((th, i) => {
      const activate = () => {
        sortDir = sortCol === i ? -sortDir : 1;
        sortCol = i;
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

    render();
  });
})();
