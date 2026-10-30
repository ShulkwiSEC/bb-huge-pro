async (page) => {
  // Run only against tests/ui_fragment_fixture.py, after logging in with "fixture".
  const base = page.url().match(/^https?:\/\/[^/]+/)[0];
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(base)) throw new Error('Use the disposable loopback fixture.');
  const assert = (value, message) => { if (!value) throw new Error(message); };
  const token = String(Date.now());
  const marker = async () => page.evaluate(() => {
    window.__fragmentDocument = 'same';
    window.__fragmentSidebar = document.querySelector('aside');
  });
  const preserved = async () => assert(await page.evaluate(() =>
    window.__fragmentDocument === 'same' && window.__fragmentSidebar === document.querySelector('aside')),
    'The browser document or sidebar was replaced.');
  const createMessage = async subject => {
    const response = await page.request.post(`${base}/api/v1/inbox`, {
      headers: {'X-Dev-Key': 'fixture'},
      data: {subject, message: subject, agent: 'opencode'}
    });
    assert(response.ok(), 'Could not create the fixture message.');
    return (await response.json()).id;
  };
  const first = await createMessage(`Reply ${token}`);
  const second = await createMessage(`Draft ${token}`);
  await page.goto(`${base}/inbox`);
  await marker();
  const row = id => page.locator(`[data-live-key="inbox-${id}"]`);
  await row(first).evaluate(el => { el.open = true; });
  await row(second).evaluate(el => { el.open = true; });
  await row(second).getByRole('textbox', {name: 'Operator reply'}).fill('Preserve another reply');
  await row(first).getByRole('textbox', {name: 'Operator reply'}).fill(`Answered ${token}`);
  await row(first).getByRole('button', {name: 'Send reply'}).click();
  await row(first).waitFor({state: 'detached'});
  assert(await row(second).getByRole('textbox', {name: 'Operator reply'}).inputValue() === 'Preserve another reply', 'Another reply draft was lost.');
  await preserved();
  await page.getByRole('combobox', {name: 'Status', exact: true}).selectOption('answered');
  await page.getByRole('button', {name: 'Apply filters'}).click();
  await page.getByText(`Answered ${token}`, {exact: true}).waitFor();
  await preserved();

  await page.goto(`${base}/findings`);
  await marker();
  for (const [severity, count] of [['critical', '0'], ['high', '1'], ['critical', '0']]) {
    await page.locator('[data-filter-group=severity] summary').click();
    await page.locator('#filter-form select[name=severity]').selectOption(severity);
    await page.waitForFunction(expected => document.getElementById('finding-list-count').textContent === expected, count);
  }
  assert((await page.locator('[data-bb-export]').getAttribute('href')).includes('severity=critical'), 'CSV link filters are stale.');
  await preserved();

  await page.goto(`${base}/findings/1`);
  await marker();
  await page.getByRole('tab', {name: /^Notes/}).click();
  await page.getByRole('textbox', {name: 'Observation', exact: true}).fill('Keep note draft');
  await page.getByRole('textbox', {name: '+ add tag', exact: true}).fill(`tag-${token}`);
  await page.getByRole('textbox', {name: '+ add tag', exact: true}).press('Enter');
  await page.locator('.tag-chip').filter({hasText: `tag-${token}`}).waitFor();
  assert(await page.getByRole('textbox', {name: 'Observation', exact: true}).inputValue() === 'Keep note draft', 'Header refresh lost note draft.');
  await page.getByRole('button', {name: 'Add note', exact: true}).click();
  await page.locator('.note-entry').getByText('Keep note draft', {exact: true}).first().waitFor();
  await page.getByRole('textbox', {name: 'Observation', exact: true}).fill('Next note draft');
  await page.evaluate(() => BBUI.refresh(location.href, 'finding-notes', 'tab-notes'));
  assert(await page.getByRole('textbox', {name: 'Observation', exact: true}).inputValue() === 'Next note draft', 'Polling lost note draft.');
  await preserved();

  await page.goto(`${base}/programs/1`);
  await marker();
  await page.getByRole('button', {name: /^Observations/}).click();
  await page.locator('#tab-observations input[name=title]').fill(`Observation ${token}`);
  await page.locator('#tab-observations').getByRole('button', {name: 'Add Observation', exact: true}).click();
  await page.locator('.obs-card').getByText(`Observation ${token}`, {exact: true}).waitFor();
  await page.locator('#tab-observations textarea').fill('Next observation draft');
  await page.evaluate(() => BBUI.refresh(location.href, 'program-observations', 'tab-observations'));
  assert(await page.locator('#tab-observations textarea').inputValue() === 'Next observation draft', 'Polling lost observation draft.');
  assert(await page.locator('#tab-observations').evaluate(el => el.classList.contains('active')), 'Active tab was lost.');
  await preserved();
  await page.goto(`${base}/programs`);
  await marker();
  await page.locator('#prog-search').fill('No matching program');
  await page.locator('#no-results').waitFor({state: 'visible'});
  await page.evaluate(() => BBUI.refresh(location.href, 'programs-list', 'programs-page'));
  assert(await page.locator('#prog-search').inputValue() === 'No matching program', 'Program filter was lost.');
  await page.locator('#prog-search').fill('Fixture');
  await page.locator('.program-row').waitFor({state: 'visible'});
  await preserved();
  return {programFilters: 'pass', inbox: 'pass', findingFilters: 'pass', findingActionsAndDrafts: 'pass', programActionsAndDrafts: 'pass'};
}
