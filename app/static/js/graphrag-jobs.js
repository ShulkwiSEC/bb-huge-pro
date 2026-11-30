(() => {
  // Live progress for background extraction jobs; polls only while one is active.
  const box = document.getElementById('gr-jobs');
  if (!box) return;
  const render = jobs => {
    box.replaceChildren(...jobs.slice(0, 8).map(job => {
      const row = document.createElement('div');
      const bar = job.total ? ` ${job.done}/${job.total}` : '';
      row.textContent = `Job ${job.id} · source ${job.source_id} · ${job.state}${bar}${job.message && job.state === 'failed' ? ' — ' + job.message : ''}`;
      return row;
    }));
  };
  const poll = async () => {
    try {
      const { jobs } = await (await fetch(box.dataset.url, { credentials: 'same-origin' })).json();
      render(jobs);
      if (jobs.some(job => job.state === 'queued' || job.state === 'running')) setTimeout(poll, 2000);
    } catch (error) { /* offline: next page load retries */ }
  };
  poll();
})();
