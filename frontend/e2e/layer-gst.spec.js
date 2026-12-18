// GST in the accounting core (B4): tax on a supplier bill goes into cost for an unregistered business, shows on the
// bill, and the owner's "GST paid" page lists it. Sales of an unregistered business print as a Bill of Supply.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('GST on a supplier bill goes into cost and shows on the GST paid page', async ({ page, request }) => {
  const accounts = (await api(request, 'admin', 'GET', '/accounting/accounts/')).body;
  expect((await api(request, 'admin', 'POST', '/accounting/parties/', {
    name: 'Diesel Bunk', business: 'layer', party_type: 'SUPPLIER', control_account: accounts.find(a => a.code === 'CREDITORS').id })).status).toBe(201);
  await loginAs(page, 'admin', '/layer/invoices');
  await page.getByRole('button', { name: 'Supplier bills' }).click();
  await page.getByRole('button', { name: '+ Other bill' }).click();
  const form = page.getByRole('form', { name: 'New invoice' });
  await form.getByLabel('Supplier *').selectOption({ label: 'Diesel Bunk' });
  await form.getByLabel('Line 1 for').selectOption({ label: 'Transport' });
  await form.getByLabel('Line 1 description').fill('Diesel');
  await form.getByLabel('Line 1 qty').fill('20');
  await form.getByLabel('Line 1 rate').fill('100');
  await form.getByLabel('Line 1 GST').selectOption('18');
  await form.getByRole('button', { name: 'Save bill' }).click();
  const bill = page.getByRole('article', { name: /Bill SRL-B\// });
  await expect(bill.locator('.bill-final-net')).toContainText('₹2,360.00');
  await expect(bill).toContainText('CGST');

  await page.goto('/layer/gst');
  const table = page.getByRole('table', { name: 'GST paid on purchases' });
  await expect(table).toContainText('Diesel Bunk');
  await expect(table.locator('td[data-label="In cost"]')).toHaveText('₹360.00');
  await expect(page.getByText('Counted in the cost of goods')).toBeVisible();
});

test('a sale by an unregistered business prints as a Bill of Supply', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/invoices');
  await page.getByRole('button', { name: '+ Other sale' }).click();
  const form = page.getByRole('form', { name: 'New invoice' });
  await form.getByLabel('Customer *').selectOption({ label: 'Egg Trader' });
  await form.getByLabel('Line 1 description').fill('Spent hens');
  await form.getByLabel('Line 1 qty').fill('10');
  await form.getByLabel('Line 1 rate').fill('100');
  await expect(form.getByLabel('Line 1 GST')).toHaveCount(0);        // no tax to charge until the business is registered
  await form.getByRole('button', { name: 'Make invoice' }).click();
  const inv = page.getByRole('article', { name: /Invoice SRL/ });
  await expect(inv).toContainText('Bill of Supply');
  await expect(inv.locator('.bill-final-net')).toContainText('₹1,000.00');
});
