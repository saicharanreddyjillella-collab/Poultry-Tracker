// The core reports with drill-down (B6): a group opens to its ledgers, a ledger to its entries, an entry to the record
// behind it; Excel downloads.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('an egg sale opens from the trial balance down to its invoice', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flock = field(form, 'Flock *');
  await flock.selectOption(await flock.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await field(form, 'Trays (30 eggs) *').fill('10');
  await field(form, 'Rate / tray *').fill('150');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/Egg Sale saved/);

  await page.goto('/layer/books');
  await expect(page.getByRole('status')).toContainText('Debits and credits agree');
  const tb = page.getByRole('table', { name: 'Trial balance' });
  await tb.getByRole('button', { name: 'Egg Sales' }).click();                         // the ledger
  const entries = page.getByRole('table', { name: 'Ledger entries' });
  await expect(entries).toContainText('₹1,500.00');
  await entries.getByRole('button').first().click();                                  // the entry
  await expect(page.getByRole('table', { name: 'Voucher entries' })).toContainText('Egg Sales');
  await page.getByRole('link', { name: /SRL\/\d\d-\d\d\/0001/ }).click();            // the record it came from
  await expect(page.getByRole('article', { name: /Invoice SRL/ })).toContainText('Eggs');
});

test('the balance sheet, profit and loss, books and stock open, and Excel downloads', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/books');
  await page.getByRole('button', { name: 'Balance sheet' }).click();
  await expect(page.getByRole('status')).toContainText('balances');
  await page.getByRole('button', { name: 'Profit & loss' }).click();
  await expect(page.getByText(/Net profit/)).toBeVisible();
  await page.getByRole('button', { name: 'Cash & bank' }).click();
  await page.getByRole('button', { name: 'Day book' }).click();
  await expect(page.getByRole('table', { name: 'Day book' })).toBeVisible();
  await page.getByRole('button', { name: 'Outstandings' }).click();
  await page.getByRole('button', { name: 'Stock summary' }).click();
  await expect(page.getByRole('table', { name: 'Stock summary' })).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Excel' }).click()]);
  expect(file.suggestedFilename()).toMatch(/\.xlsx$/);
});
