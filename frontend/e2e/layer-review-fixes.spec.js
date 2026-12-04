// Reviewed Layer fixes seen in the browser: balance sheet and cash book are drawn, a manager's
// back-dated entry asks for a reason, deleting an entry asks first, credit terms on a party are the
// owner's, and placing flocks / farms is hidden from the manager.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, daysAgo, istToday, field } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('the balance sheet and cash book are drawn', async ({ page, request }) => {
  const r = await api(request, 'admin', 'POST', '/layer/opening/cash/', { account_code: 'CASH', amount: '5000', as_of: istToday() });
  expect(r.status).toBe(201);
  await loginAs(page, 'admin', '/layer/reports');

  await page.getByRole('button', { name: 'Balance Sheet' }).click();
  const sheet = page.getByRole('table', { name: 'Balance sheet' });
  await expect(sheet).toContainText('Total assets');
  await expect(sheet).toContainText('Total liabilities');
  await expect(sheet).toContainText('Total equity');
  await expect(sheet.locator('tr').filter({ hasText: /^Cash/ })).toContainText('₹5,000.00');
  await expect(page.getByText('Balanced', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Cash Book' }).click();
  const cash = page.getByRole('table', { name: 'Cash book Cash' });
  await expect(cash).toContainText('Opening');
  await expect(cash).toContainText('Received');
  await expect(cash).toContainText('Paid');
  await expect(cash).toContainText('Closing');
  await expect(cash.locator('tbody tr')).toContainText('₹5,000.00');
});

test('a manager\'s back-dated entry from the flock page asks for a reason and goes to the owner', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-B' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Batch-B');
  await page.getByRole('button', { name: '+ Daily Entry' }).click();
  const form = page.locator('form').filter({ has: page.getByRole('button', { name: 'Save Entry' }) });
  await form.locator('input[type="date"]').fill(daysAgo(6));
  await field(form, 'Eggs laid').fill('400');
  await field(form, 'Feed (kg)').fill('50');
  await form.getByRole('button', { name: 'Save Entry' }).click();
  const dlg = page.getByRole('dialog');
  await expect(dlg).toContainText("Needs the owner's approval");
  await dlg.getByLabel('Reason *').fill('forgot to enter it that day');
  await dlg.getByRole('button', { name: 'Send for approval' }).click();
  await expect(page.getByRole('status')).toContainText('Sent to the owner for approval');
  const rows = (await api(request, 'admin', 'GET', '/layer/daily-entries/')).body;
  expect(rows.filter(e => e.date === daysAgo(6) && e.eggs === 400)).toHaveLength(0);     // nothing changes until approved
  const waiting = (await api(request, 'admin', 'GET', '/change-requests/?app=layer&status=pending')).body;
  expect(waiting.some(c => c.reason === 'forgot to enter it that day')).toBeTruthy();
});

test('deleting an entry asks first', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-A' }).click();
  await page.getByRole('button', { name: `Edit ${daysAgo(1)}` }).click();
  const ed = page.getByRole('form', { name: `Edit entry ${daysAgo(1)}` });
  await ed.getByRole('button', { name: 'Delete entry' }).click();
  await expect(page.getByRole('heading', { name: 'Delete this entry?' })).toBeVisible();
  let rows = (await api(request, 'admin', 'GET', '/layer/daily-entries/')).body;
  expect(rows.some(e => e.date === daysAgo(1) && e.eggs === 841)).toBeTruthy();         // nothing deleted yet
  await page.locator('.modal-card').getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('heading', { name: 'Delete this entry?' })).toHaveCount(0);
  rows = (await api(request, 'admin', 'GET', '/layer/daily-entries/')).body;
  expect(rows.some(e => e.date === daysAgo(1))).toBeTruthy();                           // cancelled: still there

  await ed.getByRole('button', { name: 'Delete entry' }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Delete entry' }).click();
  await expect(page.getByRole('status')).toContainText('Deleted the entry');
  rows = (await api(request, 'admin', 'GET', '/layer/daily-entries/')).body;
  expect(rows.some(e => e.date === daysAgo(1) && e.flock === rows[0].flock && e.eggs === 841)).toBeFalsy();
});

test('credit limit and days are the owner\'s on the party form', async ({ page, request }) => {
  await loginAs(page, 'admin', '/layer/masters');
  await page.getByRole('button', { name: 'Vendors & Traders' }).click();
  await page.getByRole('button', { name: '+ Party' }).click();
  const form = page.locator('form').filter({ has: page.getByRole('button', { name: 'Save Party' }) });
  await field(form, 'Name *').fill('Credit Trader');
  await field(form, 'Type *').selectOption('CUSTOMER');
  await form.getByLabel('Credit limit (₹)').fill('50,000');
  await form.getByLabel('Credit days').fill('15');
  await form.getByRole('button', { name: 'Save Party' }).click();
  await expect(page.getByRole('cell', { name: 'Credit Trader' })).toBeVisible();
  const parties = (await api(request, 'admin', 'GET', '/accounting/parties/?business=layer')).body;
  let p = parties.find(x => x.name === 'Credit Trader');
  expect([Number(p.credit_limit), p.credit_days]).toEqual([50000, 15]);

  // editing with the fields cleared sends null
  await page.locator('tr').filter({ hasText: 'Credit Trader' }).getByRole('button', { name: 'Edit' }).click();
  const edit = page.locator('form').filter({ has: page.getByRole('button', { name: 'Save Changes' }) });
  await expect(edit.getByLabel('Credit limit (₹)')).toHaveValue('50000.00');
  await edit.getByLabel('Credit limit (₹)').fill('');
  await edit.getByLabel('Credit days').fill('');
  await edit.getByRole('button', { name: 'Save Changes' }).click();
  await expect(edit).toHaveCount(0);
  p = (await api(request, 'admin', 'GET', '/accounting/parties/?business=layer')).body.find(x => x.name === 'Credit Trader');
  expect([p.credit_limit, p.credit_days]).toEqual([null, null]);

  // the manager doesn't see the fields
  await loginAs(page, 'meena', '/layer/masters');
  await page.getByRole('button', { name: 'Vendors & Traders' }).click();
  await page.getByRole('button', { name: '+ Party' }).click();
  await expect(page.getByRole('button', { name: 'Save Party' })).toBeVisible();
  await expect(page.getByLabel('Credit limit (₹)')).toHaveCount(0);
  await expect(page.getByLabel('Credit days')).toHaveCount(0);
});

test('placing flocks and farms is the owner\'s: the manager sees no buttons and the server says no', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/flocks');
  await expect(page.getByRole('heading', { name: 'Flocks', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: '+ Flock' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '+ Farm' })).toHaveCount(0);
  const farm = (await api(request, 'admin', 'GET', '/layer/farms/')).body[0];
  const r = await api(request, 'meena', 'POST', '/layer/flocks/', { farm: farm.id, name: 'Sneaky', bird_count: 10, placement_date: istToday() });
  expect(r.status).toBe(403);
  await loginAs(page, 'admin', '/layer/flocks');
  await expect(page.getByRole('button', { name: '+ Flock' })).toBeVisible();
  await expect(page.getByRole('button', { name: '+ Farm' })).toBeVisible();
});
