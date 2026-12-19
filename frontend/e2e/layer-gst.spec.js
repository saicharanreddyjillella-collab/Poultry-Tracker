// GST in the accounting core (B4): tax on a supplier bill goes into cost for an unregistered business, shows on the
// bill, and the owner's "GST paid" page lists it. Sales of an unregistered business print as a Bill of Supply.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, daysAgo } from './helpers';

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
  await page.getByLabel('Month').fill(new Date().toISOString().slice(0, 7));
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

test('a registered business sets off input tax and pays what is left', async ({ page, request }) => {
  const day = daysAgo(40);
  const ym = day.slice(0, 7);
  const gstin = '36AAPFU0939F1ZW';
  const accounts = (await api(request, 'admin', 'GET', '/accounting/accounts/')).body;
  expect((await api(request, 'admin', 'PATCH', '/accounting/businesses/layer/',
    { gstin, state_code: '36', gst_registered: true, gst_registered_from: daysAgo(60), confirm: true })).status).toBe(200);
  const party = async (name, type, code) => (await api(request, 'admin', 'POST', '/accounting/parties/', {
    name, business: 'layer', party_type: type, gst_number: type === 'SUPPLIER' ? gstin : '', state_code: '36',
    control_account: accounts.find(a => a.code === code).id })).body.id;
  const buyer = await party('GST Buyer', 'CUSTOMER', 'DEBTORS');
  const seller = await party('GST Seller', 'SUPPLIER', 'CREDITORS');
  const make = (kind, p, account, rate) => api(request, 'admin', 'POST', '/invoicing/invoices/', {
    kind, business: 'layer', party: p, date: day, lines: [{ description: 'Goods', qty: 1, rate, account, gst_rate: 18 }] });
  expect((await make('SALE', buyer, 'CULLSALES', 1000)).status).toBe(201);
  expect((await make('BILL', seller, 'MEDPUR', 400)).status).toBe(201);

  await loginAs(page, 'admin', '/layer/gst');
  await page.getByLabel('Month').fill(ym);
  await page.getByRole('button', { name: 'GSTR-3B' }).click();
  const r3b = page.getByRole('table', { name: 'GSTR-3B' });
  await expect(r3b).toContainText('₹1,000.00');
  await expect(r3b.locator('tr', { hasText: 'Tax payable after set-off' })).toContainText('₹54.00');
  await page.getByRole('button', { name: 'GSTR-1' }).click();
  await expect(page.getByRole('table', { name: 'GSTR-1 other sales' })).toContainText('₹1,000.00');     // no GSTIN: B2C

  await page.getByRole('button', { name: 'Set-off' }).click();
  await page.getByRole('button', { name: /^Set off / }).click();
  await expect(page.getByRole('status')).toContainText('GST set off');
  await page.getByLabel('Pay from').selectOption({ label: 'Cash' });
  await page.getByRole('button', { name: /^Pay ₹108.00/ }).click();
  await expect(page.getByRole('status')).toContainText('GST paid');
});
