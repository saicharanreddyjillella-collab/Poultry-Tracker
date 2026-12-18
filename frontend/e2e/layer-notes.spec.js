// Contra and credit notes (accounting core, step 6 / B3): money moved from cash to bank and back, and a credit
// note that takes eggs back off an invoice.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('the owner moves cash to the bank and undoes it', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/move-money');
  const form = page.getByRole('form', { name: 'Move money' });
  await form.getByLabel('From').selectOption({ label: 'Cash' });
  await form.getByLabel('To').selectOption({ label: 'Bank' });
  await form.getByLabel('Amount (₹)').fill('500');
  await form.getByRole('button', { name: 'Move' }).click();
  const moves = page.getByRole('table', { name: 'Moves' });
  await expect(moves).toContainText('₹500.00');
  await moves.getByRole('button', { name: 'Undo' }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Undo' }).click();
  await expect(moves).toContainText('Undone');
  // and same ledger both sides is refused in plain words
  await form.getByLabel('From').selectOption({ label: 'Cash' });
  await form.getByLabel('To').selectOption({ label: 'Cash' });
  await form.getByLabel('Amount (₹)').fill('10');
  await form.getByRole('button', { name: 'Move' }).click();
  await expect(page.getByRole('alert')).toContainText('two different');
});

test('a credit note takes eggs back off an invoice', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const sale = page.locator('.panel form');
  await field(sale, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flock = field(sale, 'Flock *');
  await flock.selectOption(await flock.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await field(sale, 'Trays (30 eggs) *').fill('10');
  await field(sale, 'Rate / tray *').fill('150');
  await sale.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/Egg Sale saved/);

  await page.goto('/layer/invoices');
  await page.getByRole('link', { name: /SRL\/\d\d-\d\d\/0001/ }).click();
  await page.getByRole('button', { name: 'Credit note' }).click();
  const note = page.getByRole('form', { name: 'Credit note' });
  await note.getByLabel(/Take back from Eggs/).fill('2');
  await note.getByRole('button', { name: 'Make credit note' }).click();
  const made = page.getByRole('article', { name: /Credit note SRL-CN\/\d\d-\d\d\/0001/ });
  await expect(made.locator('.bill-final-net')).toContainText('₹300.00');
  await expect(made).toContainText('Against');

  await page.goto('/layer/invoices');
  await page.getByRole('link', { name: /SRL\/\d\d-\d\d\/0001/ }).click();
  await expect(page.getByRole('article', { name: /Invoice SRL/ })).toContainText('Credit / debit notes');
  await page.goto('/layer/invoices');
  await page.getByRole('button', { name: 'Credit notes' }).click();
  await expect(page.getByRole('table', { name: 'Invoices' })).toContainText('SRL-CN');
});
