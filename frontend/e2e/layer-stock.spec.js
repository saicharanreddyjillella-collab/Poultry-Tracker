// Stock valuation and counts (shared core C11): average cost, stock value, reorder level, a
// physical count, the low-stock alert on Today and closing stock in the P&L.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, istToday } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('purchases value the stock at average cost', async ({ page, request }) => {
  const accounts = (await api(request, 'admin', 'GET', '/accounting/accounts/')).body;
  const units = (await api(request, 'admin', 'GET', '/inventory/units/')).body;
  const kg = (units.find(u => u.symbol === 'kg') || (await api(request, 'admin', 'POST', '/inventory/units/', { name: 'Kilogram', symbol: 'kg', factor_to_base: '1' })).body).id;
  const vendor = (await api(request, 'admin', 'POST', '/accounting/parties/', { name: 'Medicine Co', business: 'layer',
    party_type: 'SUPPLIER', control_account: accounts.find(a => a.code === 'CREDITORS').id })).body.id;
  const item = (await api(request, 'admin', 'POST', '/inventory/items/', { name: 'Vitamin mix', base_unit: kg, business: 'layer', kind: 'RAW' })).body.id;
  for (const rate of ['100', '140']) {
    const r = await api(request, 'admin', 'POST', '/layer/purchases/', { vendor, kind: 'MEDICINE', item, unit: kg, date: istToday(), qty: '10', rate });
    expect(r.status).toBe(201);
  }
  await loginAs(page, 'admin', '/layer/stock');
  const row = page.getByRole('table', { name: 'Stock on hand' }).locator('tr').filter({ hasText: 'Vitamin mix' });
  await expect(row.locator('td[data-label="On hand"]')).toHaveText('20 kg');
  await expect(row.locator('td[data-label="Avg cost"]')).toHaveText('₹120.00/kg');
  await expect(row.locator('td[data-label="Value"]')).toHaveText('₹2,400');
  await page.getByLabel('Reorder level Vitamin mix').fill('18');
  await row.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('status')).toContainText('Reorder level saved');
});

test('the manager counts the stock; the shortfall is valued and flagged', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/stock');
  await page.getByRole('button', { name: 'Count stock' }).click();
  await page.getByLabel('Counted Vitamin mix').fill('17');
  await expect(page.getByRole('table', { name: 'Stock on hand' })).toContainText('-3');
  await page.getByRole('button', { name: 'Save count' }).click();
  await expect(page.getByRole('status')).toContainText('Difference ₹360.00 short');
  const row = page.getByRole('table', { name: 'Stock on hand' }).locator('tr').filter({ hasText: 'Vitamin mix' });
  await expect(row.locator('td[data-label="On hand"]')).toHaveText('17 kg');
  await expect(row).toContainText('Low');
  await expect(page.getByRole('table', { name: 'Past counts' })).toContainText('₹-360.00');

  await page.goto('/layer');
  const alert = page.getByRole('list', { name: 'Alerts' }).locator('li').filter({ hasText: 'Low stock' });
  await expect(alert).toContainText('Vitamin mix: 17 kg left — reorder level 18 kg.');
  await alert.getByRole('link', { name: 'Open →' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Stock');
});

test('the P&L: revenue − cost of goods sold = gross profit; − expenses = net profit', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/reports');
  const pnl = page.getByLabel('Profit and loss');
  await expect(pnl.locator('tr').filter({ hasText: 'Closing stock' })).toContainText('₹2,040.00');
  await expect(pnl.locator('tr').filter({ hasText: 'Medicine Purchases' })).toContainText('₹2,400.00');
  // 0 opening + 2,400 bought − 2,040 still in the store = 360 used (the 3 kg short in the count)
  await expect(pnl.locator('tr.bill-t-total').filter({ hasText: 'Cost of goods sold' })).toContainText('₹360.00');
  await expect(pnl.locator('.bill-final-line').first()).toContainText('Gross profit');
  await expect(pnl.locator('.bill-final-line').first()).toContainText('₹-360.00');
  await expect(pnl.locator('.bill-final-net')).toContainText('₹-360.00');
});
