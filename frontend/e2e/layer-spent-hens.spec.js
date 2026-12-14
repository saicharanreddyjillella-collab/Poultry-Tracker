// Spent hens and flock close-out (L14): sell a flock's birds to a trader, close it once no birds are
// left, read its report, reopen it. Numbers come from the seed: Batch-B has 500 birds, no entries.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field, api } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

let batchB;
const tile = (page, label) => page.locator('.stat-card', { hasText: label });

async function sellForm(page) {
  await page.getByRole('button', { name: 'Sell spent hens' }).click();
  const form = page.getByRole('form', { name: 'Sell spent hens' });
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  return form;
}

test('a manager sells spent hens by the kg and cannot close the flock', async ({ page }) => {
  const flocks = (await api(page.request, 'admin', 'GET', '/layer/flocks/?status=ACTIVE')).body;
  batchB = flocks.find(f => f.name === 'Batch-B').id;

  await loginAs(page, 'meena', `/layer/flocks/${batchB}`);
  const form = await sellForm(page);
  await field(form, 'Birds *').fill('200');
  await field(form, 'Weight (kg) *').fill('400');
  await field(form, 'Rate (₹ per kg) *').fill('90');
  await expect(form.getByLabel('Amount')).toContainText('₹36,000');
  await form.getByRole('button', { name: 'Save sale' }).click();

  await expect(page.getByRole('status')).toContainText(/Sold 200 spent hens — SRL\/\d\d-\d\d\/\d{4}/);
  await expect(tile(page, 'Live birds')).toContainText('300');
  await expect(page.getByRole('button', { name: 'Close flock' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Reopen flock' })).toHaveCount(0);

  await page.goto('/layer/transactions');
  await page.getByRole('button', { name: 'Bird sales' }).click();
  const row = page.locator('tbody tr').first();
  await expect(row).toContainText('Egg Trader');
  await expect(row).toContainText('Batch-B');
  await expect(row).toContainText('₹36,000');
  await expect(row.getByRole('link', { name: /SRL/ })).toBeVisible();
});

test('the owner closes the flock only after the last birds are sold', async ({ page }) => {
  await loginAs(page, 'admin', `/layer/flocks/${batchB}`);
  await expect(page.getByRole('button', { name: 'Close flock' })).toBeDisabled();
  await expect(page.getByText('300 birds still in the flock — sell or record them first')).toBeVisible();

  const form = await sellForm(page);
  await field(form, 'Birds *').fill('300');
  await field(form, 'Sold by').selectOption('PER_BIRD');
  await field(form, 'Rate (₹ per bird) *').fill('110');
  await expect(form.getByLabel('Amount')).toContainText('₹33,000');
  await form.getByRole('button', { name: 'Save sale' }).click();
  await expect(page.getByRole('status')).toContainText(/Sold 300 spent hens/);
  await expect(tile(page, 'Live birds')).toContainText('0');
  await expect(page.getByText('birds still in the flock')).toHaveCount(0);

  await expect(page.getByRole('button', { name: 'Close flock' })).toBeEnabled();
  await page.getByRole('button', { name: 'Close flock' }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Close flock' }).click();
  await expect(page.getByRole('status')).toContainText('closed');
  await expect(page.locator('.farm-meta').first()).toContainText('closed');
  await expect(page.getByRole('button', { name: 'Sell spent hens' })).toHaveCount(0);

  const report = page.getByRole('region', { name: 'Flock report' });
  await expect(report).toBeVisible();
  const income = report.getByRole('table', { name: 'Income' });
  await expect(income.locator('tr', { hasText: 'Cull and spent-hen sales' })).toContainText('₹69,000.00');   // 400 × 90 + 300 × 110
  const stands = report.getByRole('table', { name: 'Where it stands' });
  await expect(stands.locator('tr', { hasText: 'as in the books' })).toContainText('₹69,000.00');   // no costs in the seed for Batch-B
  await expect(report.getByLabel('Flock card')).toContainText('closed');
  await expect(report.getByRole('button', { name: 'Print' })).toBeVisible();

  await page.goto('/layer/flocks');
  await expect(page.getByRole('row', { name: /Batch-B/ })).toContainText('closed');
});

test('the owner reopens the flock', async ({ page }) => {
  await loginAs(page, 'admin', `/layer/flocks/${batchB}`);
  await page.getByRole('button', { name: 'Reopen flock' }).click();
  await expect(page.getByRole('status')).toContainText('Flock reopened');
  await expect(page.getByRole('button', { name: 'Close flock' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Report to date' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reopen flock' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Report to date' }).click();
  await expect(page.getByRole('region', { name: 'Flock report' })).toContainText('spent-hen sales');
  const f = (await api(page.request, 'admin', 'GET', `/layer/flocks/${batchB}/`)).body;
  expect(f.status).toBe('ACTIVE');
  expect(f.closed_on).toBeNull();
});
