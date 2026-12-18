// Fixed assets (accounting core, step 5): the owner switches the register on, adds a shed paid from cash,
// posts a month's depreciation, sells it at a loss and undoes the sale. A manager has no way in.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const [y, m] = daysAgo(0).split('-').map(Number);
const iso = (monthsBack, d) => new Date(Date.UTC(y, m - 1 - monthsBack, d)).toISOString().slice(0, 10);
const first = iso(2, 1);                // the 1st, two months back: a month that is over
const saleDay = iso(1, 15);             // mid-way through the month after

test('off by default: no menu entry', async ({ page }) => {
  await loginAs(page, 'admin', '/layer');
  await expect(page.getByRole('link', { name: 'Fixed assets' })).toHaveCount(0);
});

test('the owner adds a shed, posts a month, sells it and undoes the sale', async ({ page, request }) => {
  const on = await api(request, 'admin', 'PUT', '/settings/rules/?app=layer', { layer_fixed_assets: true });
  expect(on.status).toBeLessThan(300);

  await loginAs(page, 'admin', '/layer/assets');
  const form = page.getByRole('form', { name: 'Add an asset' });
  await form.getByLabel('Name').fill('Shed 3');
  await form.getByLabel('Kept under (asset ledger)').selectOption({ label: 'Fixed assets' });
  await form.getByLabel('Cost (₹)').fill('36500');
  await form.getByLabel('In use from').fill(first);
  await form.getByLabel('Method').selectOption('SL');
  await form.getByLabel('Rate (% a year)').fill('10');
  await form.getByLabel('Paid from').selectOption({ index: 1 });
  await form.getByRole('button', { name: 'Add asset' }).click();
  const register = page.getByRole('table', { name: 'Fixed assets' });
  await expect(register).toContainText('Shed 3');

  await page.getByRole('textbox', { name: 'Month' }).fill(first.slice(0, 7));
  await page.getByRole('button', { name: /^Post / }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Post' }).click();
  await expect(page.getByRole('table', { name: 'Depreciation posted' })).toContainText(/₹\d/);
  await expect(register.locator('tr', { hasText: 'Shed 3' })).not.toContainText('₹0.00 ₹36,500.00');

  await register.getByRole('button', { name: 'Sell' }).click();
  const sell = page.getByRole('form', { name: 'Sell an asset' });
  await sell.getByLabel('Sold on').fill(saleDay);
  await sell.getByLabel('Price (₹, 0 if scrapped)').fill('1000');
  await sell.getByRole('button', { name: 'Work out gain or loss' }).click();
  await expect(sell.getByRole('status')).toContainText('Loss of');
  await sell.getByRole('button', { name: 'Record the sale' }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Sell' }).click();
  await expect(register.locator('tr', { hasText: 'Shed 3' })).toContainText('Sold');

  await register.getByRole('button', { name: 'Undo sale' }).click();
  await expect(register.locator('tr', { hasText: 'Shed 3' })).not.toContainText('Sold');
});

test('a manager has no way in', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/assets');
  await expect(page).toHaveURL(/\/layer$/);
  await expect(page.getByRole('link', { name: 'Fixed assets' })).toHaveCount(0);
  const r = await api(page.request, 'meena', 'POST', '/accounting/fixed-assets/', { business: 'layer' });
  expect(r.status).toBe(403);
});
