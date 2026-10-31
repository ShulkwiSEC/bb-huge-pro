(() => {
  const page = document.querySelector('.findings-page');
  if (!page) return;
  const boxes = () => [...page.querySelectorAll('.row-checkbox')];
  function updateSelection() {
    const rows = boxes();
    const selected = rows.filter(box => box.checked);
    rows.forEach(box => box.closest('tr').classList.toggle('is-selected', box.checked));
    const selectAll = document.getElementById('select-all');
    if (selectAll) {
      selectAll.checked = rows.length > 0 && selected.length === rows.length;
      selectAll.indeterminate = selected.length > 0 && selected.length < rows.length;
    }
    const toolbar = document.getElementById('finding-bulk-toolbar');
    if (toolbar) {
      toolbar.hidden = selected.length === 0;
      document.getElementById('finding-selection-count').textContent = selected.length;
      document.getElementById('finding-selection-label').textContent = selected.length === 1 ? 'finding selected' : 'findings selected';
      if (!selected.length && toolbar.contains(document.activeElement)) {
        const destination = selectAll || document.querySelector('.finding-results-heading');
        if (destination) { destination.setAttribute('tabindex', '-1'); destination.focus({preventScroll:true}); }
      }
      if (!selected.length) toolbar.querySelectorAll('details').forEach(detail => { detail.open = false; });
    }
  }
  function updateFilters() {
    const form = document.getElementById('filter-form');
    const params = new URL(location.href).searchParams;
    const currentView = params.get('view') || 'all';
    page.querySelectorAll('[data-finding-view]').forEach(link => {
      const current = link.dataset.findingView === currentView;
      link.classList.toggle('is-current', current);
      if (current) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    page.querySelectorAll('[data-filter-group]').forEach(detail => {
      const names = detail.dataset.filterGroup === 'more' ? ['severity','status','program_id','agent','field','platform','decision','stale'] : [detail.dataset.filterGroup];
      detail.querySelector('.filter-indicator').hidden = !names.some(name => form.elements.namedItem(name)?.value);
    });
  }
  page.addEventListener('change', event => {
    if (event.target.id === 'select-all') boxes().forEach(box => { box.checked = event.target.checked; });
    if (event.target.matches('.row-checkbox, #select-all')) updateSelection();
    if (event.target.closest('#filter-form')) {
      const detail = event.target.closest('details');
      if (detail) {
        const restoreFocus = detail.contains(document.activeElement);
        detail.open = false;
        if (restoreFocus) detail.querySelector('summary').focus({preventScroll:true});
      }
      updateFilters();
    }
  });
  page.addEventListener('input', event => {
    if (event.target.closest('#filter-form')) updateFilters();
  });
  page.addEventListener('click', event => {
    if (event.target.closest('[data-clear-selection]')) {
      boxes().forEach(box => { box.checked = false; });
      updateSelection();
      document.getElementById('select-all')?.focus();
    }
    if (event.target.closest('[data-export-selected]')) {
      const selected = boxes().filter(box => box.checked);
      if (!selected.length) return;
      const url = new URL(location.href);
      url.searchParams.set('export', 'csv');
      url.searchParams.delete('finding_ids');
      selected.forEach(box => url.searchParams.append('finding_ids', box.value));
      const link = document.createElement('a');
      link.href = url.href;
      link.download = 'selected-findings.csv';
      document.body.append(link);
      link.click();
      link.remove();
    }
  });
  // Confirm destructive writes before the shared delegated submit handler sees them.
  page.addEventListener('submit', event => {
    if (event.target.id !== 'bulk-form') return;
    const count = boxes().filter(box => box.checked).length;
    if (!count) {
      event.preventDefault();
      window.BBUI?.notify('Select at least one finding first.', 'error');
      return;
    }
    if (event.submitter?.value === 'delete' && !window.confirm(`Delete ${count} selected finding${count === 1 ? '' : 's'}? This cannot be undone.`)) event.preventDefault();
  });
  page.addEventListener('reset', event => {
    if (event.target.id === 'bulk-form') setTimeout(updateSelection, 0);
  });
  document.addEventListener('click', event => {
    page.querySelectorAll('.filter-popover[open]').forEach(detail => {
      if (!detail.contains(event.target)) detail.open = false;
    });
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const open = [...page.querySelectorAll('.filter-popover[open]')];
    const current = open.find(detail => detail.contains(document.activeElement));
    open.forEach(detail => { detail.open = false; });
    current?.querySelector('summary').focus();
  });
  document.addEventListener('bb:updated', event => {
    if (event.detail.root.id === 'findings-results') updateSelection();
  });
  document.addEventListener('bb:filtered', updateFilters);
  window.addEventListener('popstate', updateFilters);
  updateSelection();
  updateFilters();
})();
