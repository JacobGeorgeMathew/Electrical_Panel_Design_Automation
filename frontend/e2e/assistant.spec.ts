import type {Page} from '@playwright/test';
import type {AssistantProposalApplied, AssistantProposalReview} from '../src/types/assistant';
import {test, expect, openHarness, readDocument, moveRequest} from './fixtures';

const documentPath = (projectId: string) => `/api/v1/projects/${projectId}/document`;
const reviewPath = (projectId: string, proposalId: string) => `/api/v1/projects/${projectId}/assistant/proposals/${proposalId}`;
const consoleFor = (page: Page) => page.getByRole('tabpanel', {name: 'Assistant console'});

async function preview(page: Page, text: string) {
  const console = consoleFor(page);
  await console.getByRole('textbox', {name: 'Requirement text'}).fill(text);
  const responding = page.waitForResponse(response => response.url().endsWith('/requirements/preview'));
  await console.getByRole('button', {name: 'Preview requirement'}).click();
  const response = await responding;
  expect(response.status()).toBe(200);
  return response.json();
}

test('assistant questions, retained preview and rejection leave the draft and history untouched', async ({page, projectId}) => {
  await openHarness(page, projectId);
  const before = await readDocument(page);
  const path = documentPath(projectId);
  const originalHistory = await (await page.request.get(`${path}/operations/history`)).json();
  await page.getByRole('tab', {name: 'Assistant', exact: true}).click();
  const console = consoleFor(page);
  await console.getByText('Capabilities and data use', {exact: true}).click();
  await expect(console.getByText(/PanelFlow’s local backend/)).toBeVisible();
  await expect(console.getByText(/The audit record keeps the proposed value/)).toBeVisible();
  await expect(console.getByRole('button', {name: 'Apply proposal'})).toHaveCount(0);

  expect(await preview(page, 'Supply voltage is 400.')).toMatchObject({reason: 'ambiguous_unit'});
  await expect(console.getByRole('region', {name: 'Requirement question'})).toContainText('Expected unit V');
  const review: AssistantProposalReview = await preview(page, 'Supply voltage is 400 V.');
  const id = review.record.proposal.proposal_id;
  const change = console.getByRole('row', {name: /Requirement value/});
  await expect(change.getByRole('cell').first()).toHaveText(`${before.snapshots.requirements.items[0].value} V`);
  await expect(change.getByRole('cell').last()).toHaveText('400 V');
  await expect(console.getByRole('region', {name: 'Cited explanation'})).toContainText('Submitted requirement text');
  await expect(console.getByRole('region', {name: 'Validation consequences'})).toContainText('Requirement rules · UNRESOLVED');
  expect(await (await page.request.get(path)).json()).toEqual(before);
  expect(await readDocument(page)).toEqual(before);

  await page.getByRole('tab', {name: 'Engineering information'}).click();
  await page.getByRole('tab', {name: 'Assistant', exact: true}).click();
  await expect(console.getByRole('article', {name: 'Proposal review'})).toContainText(id);
  await console.getByRole('button', {name: 'Open retained proposal'}).click();
  await expect(console.getByRole('button', {name: 'Reject proposal'})).toBeEnabled();
  expect(await readDocument(page)).toEqual(before);
  await console.getByRole('button', {name: 'Reject proposal'}).click();
  await expect(console.getByText('Proposal rejected.', {exact: true})).toBeVisible();
  expect(await (await page.request.get(reviewPath(projectId, id))).json()).toMatchObject({decision: {status: 'REJECTED'}});
  expect(await (await page.request.get(path)).json()).toEqual(before);
  expect(await readDocument(page)).toEqual(before);
  expect(await (await page.request.get(`${path}/operations/history`)).json()).toEqual(originalHistory);
});

test('explicit Apply retries a lost reply with the same key and commits one operation', async ({page, projectId}) => {
  await openHarness(page, projectId);
  const before = await readDocument(page);
  await page.getByRole('tab', {name: 'Assistant', exact: true}).click();
  const review: AssistantProposalReview = await preview(page, 'Supply voltage is 400 V.');
  const url = reviewPath(projectId, review.record.proposal.proposal_id);
  const path = documentPath(projectId);
  const sent: {key: string | undefined; body: unknown}[] = [];
  let firstReply: AssistantProposalApplied | undefined;
  await page.route(`**${url}/apply`, async route => {
    sent.push({key: route.request().headers()['idempotency-key'], body: route.request().postDataJSON()});
    const response = await route.fetch();
    if (sent.length === 1) {
      firstReply = await response.json();
      await route.abort('failed');
    } else await route.fulfill({response});
  });
  const console = consoleFor(page);
  expect(await (await page.request.get(path)).json()).toEqual(before);
  await console.getByRole('button', {name: 'Apply proposal', exact: true}).click();
  await expect(console.getByRole('alert')).toContainText('Apply could not be confirmed');
  expect(await readDocument(page)).toEqual(before);
  const durable = await (await page.request.get(path)).json();
  expect(durable.document.document_sequence).toBe(before.document.document_sequence + 1);
  expect(durable.document.lock_version).toBe(before.document.lock_version + 1);

  await console.getByRole('button', {name: 'Retry Apply'}).click();
  await expect(console.getByText('Applied to the working draft.', {exact: true})).toBeVisible();
  await expect(console.getByRole('button', {name: 'Retry Apply'})).toHaveCount(0);
  expect(sent).toHaveLength(2);
  expect(sent[0]).toEqual({key: expect.any(String), body: {review_sha256: review.review_sha256}});
  expect(sent[1]).toEqual(sent[0]);
  expect(firstReply?.approval.operation_ids).toEqual([review.record.proposal.batch.operations[0].operation_id]);
  expect(await readDocument(page)).toEqual(durable);
  expect(durable.snapshots.requirements.items[0]).toMatchObject({value: 400, source: 'AI_PROPOSAL', state: 'PROPOSED'});
  const history = await (await page.request.get(`${path}/operations/history`)).json();
  expect(history.undo_batch_ids).toEqual([firstReply?.receipt.batch_id]);
  expect(await (await page.request.get(path)).json()).toEqual(durable);
});

test('a peer edit produces a stale Apply conflict and reopened review remains read-only', async ({page, projectId, request}) => {
  await openHarness(page, projectId);
  const before = await readDocument(page);
  await page.getByRole('tab', {name: 'Assistant', exact: true}).click();
  const review: AssistantProposalReview = await preview(page, 'Supply voltage is 400 V.');
  const path = documentPath(projectId);
  const manual = await request.post(`${path}/operations/commit`, {
    data: moveRequest(before), headers: {'Idempotency-Key': 'peer-move'},
  });
  expect(manual.status()).toBe(200);
  const winner = (await manual.json()).result;
  const console = consoleFor(page);
  const conflict = page.waitForResponse(response => response.url().endsWith('/apply'));
  await console.getByRole('button', {name: 'Apply proposal', exact: true}).click();
  expect((await conflict).status()).toBe(409);
  await expect(console.getByRole('alert')).toContainText('Proposal base changed');
  await expect(console.getByRole('button', {name: 'Apply proposal', exact: true})).toBeDisabled();
  expect(await readDocument(page)).toEqual(before);
  expect(await (await page.request.get(path)).json()).toEqual(winner);

  await openHarness(page, projectId);
  await page.getByRole('tab', {name: 'Assistant', exact: true}).click();
  await console.getByRole('textbox', {name: 'Retained proposal ID'}).fill(review.record.proposal.proposal_id);
  await console.getByRole('button', {name: 'Open retained proposal'}).click();
  await expect(console.getByText(/The working document has changed/)).toBeVisible();
  await expect(console.getByRole('button', {name: 'Apply proposal', exact: true})).toBeDisabled();
  expect(await readDocument(page)).toEqual(winner);
});
