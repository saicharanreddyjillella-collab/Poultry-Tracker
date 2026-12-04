// Invoices and bills (shared core C8): every egg sale is a numbered invoice; other sales are made
// with lines; print view, WhatsApp text, and the owner cancels.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('an egg sale makes a numbered invoice', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flockSel = field(form, 'Flock *');
  await flockSel.selectOption(await flockSel.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await field(form, 'Trays (30 eggs) *').fill('10');
  await field(form, 'Rate / tray *').fill('150');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/Egg Sale saved — SRL\/\d\d-\d\d\/0001/);

  await page.goto('/layer/transactions');
  await page.getByRole('button', { name: 'Egg Sales' }).click();
  await page.getByRole('link', { name: /SRL\/\d\d-\d\d\/0001/ }).click();
  const inv = page.getByRole('article', { name: /Invoice SRL/ });
  await expect(inv).toContainText('Eggs (Batch-A)');
  await expect(inv).toContainText('10 trays');
  await expect(inv.locator('.bill-final-net')).toContainText('₹1,500.00');
  await expect(inv).toContainText('Unpaid');
  await page.getByRole('button', { name: 'Send on WhatsApp' }).click();
  await expect(page.getByRole('status', { name: 'Message' })).toContainText('• Eggs (Batch-A): 10 trays × ₹150 = ₹1,500');
  await expect(page.getByRole('button', { name: /Cancel invoice/ })).toHaveCount(0);      // manager can't cancel
});

test('another sale with lines and a discount; the owner cancels it', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/invoices');
  await page.getByRole('button', { name: '+ Other sale' }).click();
  const form = page.getByRole('form', { name: 'New invoice' });
  await form.getByLabel('Customer *').selectOption({ label: 'Egg Trader' });
  await form.getByLabel('Line 1 for').selectOption({ label: 'Cull / spent hens' });
  await form.getByLabel('Line 1 description').fill('Spent hens');
  await form.getByLabel('Line 1 qty').fill('100');
  await form.getByLabel('Line 1 unit').fill('birds');
  await form.getByLabel('Line 1 rate').fill('180');
  await form.getByRole('button', { name: '+ Line' }).click();
  await form.getByLabel('Line 2 for').selectOption({ label: 'Manure' });
  await form.getByLabel('Line 2 description').fill('Manure');
  await form.getByLabel('Line 2 qty').fill('2');
  await form.getByLabel('Line 2 rate').fill('750');
  await form.getByLabel('Line 2 discount').fill('500');
  await expect(form.locator('tfoot')).toContainText('₹19,000.00');
  await form.getByRole('button', { name: 'Make invoice' }).click();
  const inv = page.getByRole('article', { name: /Invoice SRL\/\d\d-\d\d\/0002/ });
  await expect(inv.locator('.bill-final-net')).toContainText('₹19,000.00');
  await expect(inv).toContainText('Discount');

  await page.goto('/layer/invoices');
  await expect(page.getByRole('table', { name: 'Invoices' }).locator('tbody tr')).toHaveCount(2);

  await page.getByRole('link', { name: /0002/ }).click();
  await page.getByRole('button', { name: 'Cancel invoice' }).click();
  await page.getByRole('button', { name: 'Cancel it' }).click();
  await expect(page.getByRole('article', { name: /0002/ })).toContainText('Cancelled');
  await page.goto('/layer/receivables');
  await expect(page.getByRole('table', { name: 'Ageing' }).locator('tr.row-toggle').filter({ hasText: 'Egg Trader' })
    .locator('td[data-label="Total"]')).toHaveText('₹1,500');
});
