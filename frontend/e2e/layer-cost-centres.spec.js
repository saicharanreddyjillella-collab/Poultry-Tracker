// Cost centres (shared core C12): each flock is one; the owner adds others (a tractor); money is
// tagged to them and Reports → By flock shows profit per centre.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, istToday } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const byCentre = (page, name) => page.getByRole('table', { name: 'By cost centre' }).locator('tr').filter({ hasText: name });

test('a flock earns from its egg sales', async ({ page, request }) => {
  const flock = (await api(request, 'admin', 'GET', '/layer/flocks/')).body.find(f => f.name === 'Batch-A').id;
  const party = (await api(request, 'admin', 'GET', '/accounting/parties/?business=layer')).body.find(p => p.name === 'Egg Trader').id;
  expect((await api(request, 'admin', 'POST', '/layer/egg-sales/', { party, flock, date: istToday(), trays: 10, rate_per_tray: '150' })).status).toBe(201);
  await loginAs(page, 'admin', '/layer/reports');
  await page.getByRole('button', { name: 'By flock' }).click();
  await expect(byCentre(page, 'Batch-A').locator('td[data-label="Income"]')).toHaveText('₹1,500.00');
  await expect(byCentre(page, 'Batch-2025')).toHaveCount(0);                 // closed, nothing in the period
});

test('owner adds a tractor; a bill tagged to it shows as its cost', async ({ page, request }) => {
  const sup = await api(request, 'admin', 'POST', '/accounting/parties/', {
    name: 'Diesel Bunk', business: 'layer', party_type: 'SUPPLIER',
    control_account: (await api(request, 'admin', 'GET', '/accounting/accounts/')).body.find(a => a.code === 'CREDITORS').id });
  expect(sup.status).toBe(201);
  await loginAs(page, 'admin', '/layer/settings');
  const add = page.getByRole('form', { name: 'Add cost centre' });
  await add.getByLabel('Name').fill('Tractor');
  await add.getByRole('button', { name: 'Add' }).click();
  await expect(page.getByRole('table', { name: 'Cost centres' })).toContainText('Tractor');

  await page.goto('/layer/invoices');
  await page.getByRole('button', { name: 'Supplier bills' }).click();
  await page.getByRole('button', { name: '+ Other bill' }).click();
  const form = page.getByRole('form', { name: 'New invoice' });
  await form.getByLabel('Supplier *').selectOption({ label: 'Diesel Bunk' });
  await form.getByLabel('Flock / cost centre').selectOption({ label: 'Tractor' });
  await form.getByLabel('Line 1 for').selectOption({ label: 'Transport' });
  await form.getByLabel('Line 1 description').fill('Diesel');
  await form.getByLabel('Line 1 qty').fill('20');
  await form.getByLabel('Line 1 rate').fill('100');
  await form.getByRole('button', { name: 'Save bill' }).click();
  await expect(page.getByRole('article', { name: /Bill SRL-B\// })).toContainText('Diesel Bunk');

  await page.goto('/layer/reports');
  await page.getByRole('button', { name: 'By flock' }).click();
  await expect(byCentre(page, 'Tractor').locator('td[data-label="Costs"]')).toHaveText('₹2,000.00');
  await expect(byCentre(page, 'Tractor').locator('td[data-label="Profit"]')).toHaveText('₹-2,000.00');
});
