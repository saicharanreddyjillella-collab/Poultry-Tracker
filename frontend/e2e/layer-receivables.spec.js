// Who owes what (shared core C10): ageing, open bills, part payments set against a picked bill,
// statements on WhatsApp, and the owner's credit terms.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field, api, daysAgo, istToday } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const flockId = async (request) => (await api(request, 'admin', 'GET', '/layer/flocks/')).body.find(f => f.name === 'Batch-A').id;
const traderId = async (request) => (await api(request, 'admin', 'GET', '/accounting/parties/?business=layer')).body.find(p => p.name === 'Egg Trader').id;

test('egg sales show by age; a reminder lists the open bills', async ({ page, request }) => {
  const [flock, party] = [await flockId(request), await traderId(request)];
  for (const [date, trays] of [[daysAgo(40), 10], [istToday(), 5]]) {
    const r = await api(request, 'admin', 'POST', '/layer/egg-sales/', { party, flock, date, trays, rate_per_tray: '150' });
    expect(r.status).toBe(201);
  }
  await loginAs(page, 'admin', '/layer/receivables');
  const row = page.getByRole('table', { name: 'Ageing' }).locator('tr.row-toggle').filter({ hasText: 'Egg Trader' });
  await expect(row.locator('td[data-label="0–30"]')).toHaveText('750');
  await expect(row.locator('td[data-label="31–60"]')).toHaveText('1,500');
  await expect(row.locator('td[data-label="Total"]')).toHaveText('₹2,250');
  await row.click();
  await expect(page.getByRole('table', { name: 'Open bills Egg Trader' }).locator('tbody tr')).toHaveCount(2);
  await page.getByRole('button', { name: 'Send reminder' }).click();
  const m = page.getByRole('status', { name: 'Message' });
  await expect(m).toContainText('A reminder of the bills still open');
  await expect(m).toContainText('Total due: ₹2,250');
});

test('owner sets a credit limit; a sale over it needs the owner to allow it', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/receivables');
  await page.getByRole('table', { name: 'Ageing' }).locator('tr.row-toggle').filter({ hasText: 'Egg Trader' }).click();
  const terms = page.getByRole('form', { name: 'Credit terms Egg Trader' });
  await terms.getByLabel('Credit limit (₹)').fill('2500');
  await terms.getByLabel('Credit days').fill('30');
  await terms.getByRole('button', { name: 'Save terms' }).click();
  await expect(page.getByRole('status').first()).toContainText('Credit terms saved');
  const row = page.getByRole('table', { name: 'Ageing' }).locator('tr.row-toggle').filter({ hasText: 'Egg Trader' });
  await expect(row).toContainText('₹1,500 overdue');                   // the 40-day bill, 30 days allowed

  await page.goto('/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flockSel = field(form, 'Flock *');
  await flockSel.selectOption(await flockSel.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await field(form, 'Trays (30 eggs) *').fill('10');
  await field(form, 'Rate / tray *').fill('150');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('alert')).toContainText('over their credit limit');
  await page.getByLabel('Allow this sale over the credit limit').check();
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/saved/i);
});

test('a collection set against a picked bill', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/new');
  await page.getByRole('button', { name: 'Collection', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const pick = page.getByRole('group', { name: 'Set against bills' });
  await expect(pick.locator('.bill-pick-row')).toHaveCount(3);
  await expect(form).toContainText('Owes ₹3,750');
  await field(form, 'Amount (₹) *').fill('750');
  await pick.locator('.bill-pick-row').filter({ hasText: '₹750 due' }).getByRole('button', { name: 'Full' }).click();
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/saved/i);

  await page.goto('/layer/receivables');
  const row = page.getByRole('table', { name: 'Ageing' }).locator('tr.row-toggle').filter({ hasText: 'Egg Trader' });
  await expect(row.locator('td[data-label="31–60"]')).toHaveText('1,500');      // the old bill is still open
  await expect(row.locator('td[data-label="Total"]')).toHaveText('₹3,000');
  await row.click();
  await expect(page.getByRole('form', { name: 'Credit terms Egg Trader' })).toHaveCount(0);   // manager: no terms form
  await expect(page.getByText('Credit limit ₹2,500 · 30 days to pay')).toBeVisible();
});
