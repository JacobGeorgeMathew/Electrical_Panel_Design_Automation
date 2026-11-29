import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {test, expect, openHarness, readDocument, pickComponent} from './fixtures';
import type {Artifact} from '../src/types/api';

test('assembly tree shares PDM selection with real WebGL picking, SVG and React Flow', async ({page, projectId}) => {
  await openHarness(page,projectId);
  const before = await readDocument(page);
  const part = before.snapshots.pdm!.components[0];
  await page.getByRole('button',{name:'Assembly tree',exact:true}).click();
  const node = page.getByRole('button',{name:`Select assembly ${part.id}`,exact:true});
  await node.click();
  await expect(node).toHaveAttribute('aria-pressed','true');
  await expect(page.getByRole('status',{name:'Harness selection'})).toHaveText(part.cem_component_id);
  await expect(page.getByLabel('Position X in millimeters')).toHaveValue(String(part.position.x));
  await page.getByRole('button',{name:'layout2d',exact:true}).click();
  await expect(page.getByLabel('X mm',{exact:true})).toHaveValue(String(part.position.x));
  await expect(page.getByRole('button',{name:`Move ${part.cem_component_id}`,exact:true}).locator('rect')).toHaveAttribute('stroke','#60A5FA');
  await page.getByRole('button',{name:'schematic',exact:true}).click();
  await expect(page.locator('.react-flow__node.selected')).toHaveCount(1);
  await page.getByRole('button',{name:'threeD',exact:true}).click();
  // Actual raycasting selects the same normalized object and updates the tree.
  await pickComponent(page,part.cem_component_id);
  await expect(node).toHaveAttribute('aria-pressed','true');
  expect(await readDocument(page)).toEqual(before);
});

test('frozen historical drawings download managed verified bytes with revision and scope', async ({page, request}) => {
  const seeded = await request.post('/__e2e__/artifact-projects');
  expect(seeded.ok()).toBeTruthy();
  const {projectId, first, second} = await seeded.json();
  await openHarness(page,projectId);
  await page.getByRole('button',{name:'documentation',exact:true}).click();
  await expect(page.getByLabel('Output revision')).toHaveValue(second);
  await expect(page.getByRole('button',{name:'Download DRAWING_SET · PDF',exact:true})).toBeEnabled();
  await page.getByLabel('Output revision').selectOption(first);
  await expect(page.getByRole('button',{name:'Download DRAWING_SET · PDF',exact:true})).toBeEnabled();
  await expect(page.getByRole('button',{name:'Request saved revision · GLB preview',exact:true})).toBeDisabled();
  await expect(page.getByRole('button',{name:'Import STEP unavailable',exact:true})).toBeDisabled();
  const panel = page.getByRole('region',{name:'CAD jobs and documentation'});
  await expect(panel).toContainText('Wire and cut lengths are provisional');
  await expect(panel).toContainText('not manufacturing detail');
  const all:Artifact[] = await (await request.get(`/api/projects/${projectId}/artifacts`)).json();
  const pdf = all.find(a => a.project_revision_id === first && a.type === 'DRAWING_SET')!;
  expect(pdf.status).toBe('READY');
  const managed = page.waitForRequest(r => new URL(r.url()).pathname === pdf.url);
  const downloading = page.waitForEvent('download');
  await page.getByRole('button',{name:'Download DRAWING_SET · PDF',exact:true}).click();
  expect((await managed).method()).toBe('GET');
  const download = await downloading;
  expect(download.suggestedFilename()).toBe(`panel-r1-${first}-DRAWING_SET.pdf`);
  const bytes = await readFile((await download.path())!);
  expect(bytes.length).toBe(pdf.byte_size);
  expect(createHash('sha256').update(bytes).digest('hex')).toBe(pdf.sha256);
  const listing = panel.locator('li').filter({has:page.getByRole('button',{name:'Download DRAWING_SET · PDF',exact:true})});
  await expect(listing).toContainText(first);
  await expect(listing).toContainText(pdf.sha256!);
  // Historical exports do not advance the published head or rewrite artifacts.
  const project = await (await request.get(`/api/projects/${projectId}`)).json();
  expect(project.current_revision_id).toBe(second);
  expect(await (await request.get(`/api/projects/${projectId}/artifacts`)).json()).toEqual(all);
});
