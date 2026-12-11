import {test, expect, readDocument} from './fixtures';

test('Requirements generates and opens the first working panel design', async ({page, request}) => {
  test.setTimeout(120_000);
  const name = 'First panel design';
  await page.goto('/');
  const dashboard = page.getByRole('form', {name: 'Create project'});
  await dashboard.getByLabel('Project name').fill(name);
  const creation = page.waitForResponse(r => r.url().endsWith('/api/projects') && r.request().method() === 'POST');
  await dashboard.getByRole('button', {name: 'Create project', exact: true}).click();
  const created = await creation;
  expect(created.status()).toBe(201);
  const {id: projectId} = await created.json();
  const documentPath = `/api/v1/projects/${projectId}/document`;
  const requirements = page.getByRole('tabpanel', {name: 'Requirements'});
  const generate = requirements.getByRole('button', {name: 'Generate panel design', exact: true});
  await expect(page.getByRole('toolbar', {name: 'Design tools'})
    .getByRole('button', {name: 'Generate panel design', exact: true})).toBeEnabled();
  await generate.click();

  const apply = page.getByRole('button', {name: 'Apply recompute proposal', exact: true});
  await expect(apply).toBeEnabled({timeout: 90_000});
  await expect(apply).toBeInViewport();
  expect((await (await request.get(documentPath)).json()).snapshots.pdm).toBeNull();
  expect((await request.get(`${documentPath}/assembly-preview?pdm_sha256=${'0'.repeat(64)}`)).status()).toBe(404);
  await page.getByText('Review recompute effects', {exact: true}).click();
  await apply.click();
  const assembly = page.getByRole('tabpanel', {name: '3D Assembly'});
  await expect(assembly.locator('canvas')).toBeVisible();
  await expect(assembly.getByRole('button', {name: 'Hide cabinet body', exact: true})).toBeEnabled();
  await expect(assembly.getByRole('button', {name: 'Close door', exact: true})).toBeEnabled();
  const saved = await (await request.get(documentPath)).json();
  expect(saved.snapshots.pdm.components.length).toBeGreaterThan(0);
  const stale = await request.get(`${documentPath}/assembly-preview?pdm_sha256=${'0'.repeat(64)}`);
  expect(stale.status()).toBe(409);
  expect(await stale.json()).toMatchObject({error: {code: 'ASSEMBLY_PREVIEW_STALE'}});
  expect(await (await request.get(documentPath)).json()).toEqual(saved);
  expect(await (await request.get(`/api/projects/${projectId}/revisions`)).json()).toEqual([]);
});

test('recompute acknowledges asynchronously, resumes after reload and requires explicit review/apply', async ({page, request}) => {
  test.setTimeout(120_000);
  const created = await request.post('/api/projects', {data: {name: 'Async recompute browser', requirements: {num_feeders: 5}}});
  expect(created.status()).toBe(201);
  const {id: projectId} = await created.json();
  await page.goto(`/e2e/harness.html?project=${projectId}`);
  await page.getByRole('tab', {name: 'Activity & errors', exact: true}).click();
  const before = await readDocument(page);
  const ack = page.waitForResponse(r => r.url().endsWith('/design/recompute/jobs') && r.request().method() === 'POST');
  await page.getByRole('button', {name: 'Recompute saved document', exact: true}).click();
  const acknowledged = await ack;
  expect(acknowledged.status()).toBe(202);
  const queued = await acknowledged.json();
  expect(queued.state).toBe('QUEUED');
  expect(await readDocument(page)).toEqual(before);
  await page.reload();
  await page.getByRole('tab', {name: 'Activity & errors', exact: true}).click();
  await expect.poll(() => page.evaluate(() => window.panelE2E.state().job?.id)).toBe(queued.id);
  await expect(page.getByRole('button', {name: 'Apply recompute proposal', exact: true})).toBeEnabled({timeout: 90_000});
  expect((await readDocument(page)).document.document_sequence).toBe(before.document.document_sequence);
  expect(await (await request.get(`/api/projects/${projectId}/revisions`)).json()).toEqual([]);
  await page.getByText('Review recompute effects', {exact: true}).click();
  await expect(page.getByText('Stage execution records', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Apply recompute proposal', exact: true}).click();
  await expect.poll(async () => (await readDocument(page)).document.document_sequence).toBe(before.document.document_sequence + 1);
  const saved = await readDocument(page);
  expect(saved.document.dirty_stages).toEqual([]);
  expect(saved.snapshots.pdm).not.toBeNull();
  await expect(page.getByRole('region', {name: '3D panel canvas'}).locator('canvas')).toBeVisible();
  const position = (id: string) => page.evaluate(id => window.panelE2E.assemblyPartPosition(id), id);
  for (const id of ['CABINET-LEFT', 'DOOR-SHEET', 'DOOR-HANDLE-GRIP', 'GLAND-PLATE', 'CAD-BACKPLATE']) {
    await expect.poll(() => position(id)).not.toBeNull();
  }
  const openHandle = await position('DOOR-HANDLE-GRIP');
  await page.getByRole('button', {name: 'Close door', exact: true}).click();
  await expect.poll(async () => {
    const closedHandle = await position('DOOR-HANDLE-GRIP');
    return closedHandle !== null && closedHandle.some((coordinate, index) => coordinate !== openHandle![index]);
  }).toBe(true);
  await page.getByRole('button', {name: 'Hide cabinet body', exact: true}).click();
  await expect.poll(() => position('CABINET-LEFT')).toBeNull();
  expect(await position('CAD-BACKPLATE')).not.toBeNull();
  await page.getByRole('button', {name: 'Show cabinet body', exact: true}).click();
  await expect.poll(() => position('CABINET-LEFT')).not.toBeNull();
  expect(await readDocument(page)).toEqual(saved);
  expect(await (await request.get(`/api/projects/${projectId}/revisions`)).json()).toEqual([]);
  const part = saved.snapshots.pdm!.components.filter(c => c.rail_id)
    .reduce((right, c) => c.position.x + c.width > right.position.x + right.width ? c : right);
  await page.getByRole('button', {name: 'layout2d', exact: true}).click();
  await page.getByRole('button', {name: `Move ${part.cem_component_id}`, exact: true}).click();
  // A new job from this saved base may finish while physical edits continue.
  await page.getByRole('button', {name: 'Recompute saved document', exact: true}).click();
  await expect(page.getByRole('button', {name: 'Apply recompute proposal', exact: true})).toBeEnabled({timeout: 90_000});
  // Keep the 1 mm physical move exact; the default 5 mm display grid would
  // otherwise snap this input back to the accepted position.
  await page.getByLabel('Inspector snap', {exact: true}).uncheck();
  await page.getByLabel('Inspector x', {exact: true}).fill(String(part.position.x + 1));
  await page.getByLabel('Inspector x', {exact: true}).press('Enter');
  await expect.poll(async () => (await readDocument(page)).document.document_sequence).toBe(saved.document.document_sequence + 1);
  const newer = await readDocument(page);
  await page.getByRole('button', {name: 'Apply recompute proposal', exact: true}).click();
  await expect(page.getByRole('alert').filter({hasText: 'Recompute base changed'})).toBeVisible();
  expect(await readDocument(page)).toEqual(newer);
});

test('durable cancellation and retry are visible in the workspace', async ({page, request}) => {
  test.setTimeout(120_000);
  const created = await request.post('/api/projects', {data: {name: 'Cancel recompute browser', requirements: {num_feeders: 5}}});
  const {id: projectId} = await created.json();
  await page.goto(`/e2e/harness.html?project=${projectId}`);
  await page.getByRole('tab', {name: 'Activity & errors', exact: true}).click();
  const before = await readDocument(page);
  await page.getByRole('button', {name: 'Recompute saved document', exact: true}).click();
  await page.getByRole('button', {name: 'Cancel job', exact: true}).click();
  await expect(page.getByText('Job cancelled. The working document is unchanged.', {exact: true})).toBeVisible();
  const cancelled = await page.evaluate(() => window.panelE2E.state().job!);
  expect(cancelled.state).toBe('CANCELLED');
  await page.reload();
  await page.getByRole('tab', {name: 'Activity & errors', exact: true}).click();
  await expect(page.getByText('Job cancelled. The working document is unchanged.', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Retry recompute from saved base', exact: true}).click();
  await expect.poll(() => page.evaluate(() => window.panelE2E.state().job?.id)).not.toBe(cancelled.id);
  await expect(page.getByRole('button', {name: 'Apply recompute proposal', exact: true})).toBeEnabled({timeout: 90_000});
  expect(await readDocument(page)).toEqual(before);
});
