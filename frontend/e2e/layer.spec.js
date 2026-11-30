// Layer Farm: today's picture, the phone daily entry, a flock's production, and an egg sale.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('today: entries due, eggs and stock', async ({ page }) => {
  await loginAs(page, 'admin', '/layer');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  const tile = (label) => page.locator('.stat-card').filter({ has: page.locator('.stat-label', { hasText: label }) });
  await expect(tile('Daily entries')).toContainText('0');
  await expect(tile('Daily entries')).toContainText('of 2');
  await expect(tile('Eggs in stock')).toContainText('4,190');        // 5 days × ~843 eggs − 5 broken a day
  const row = page.locator('tr').filter({ hasText: 'Batch-A' });
  await expect(row).toContainText('21 wk');
  await expect(row.getByText('Enter today')).toBeVisible();
  await expect(page.locator('.panel-foot')).toContainText('Batch-2025');   // closed flock listed apart
});

test('phone: daily entry from the bottom bar, then the next flock opens', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'admin', '/layer');
  const bar = page.getByRole('navigation', { name: 'Quick' });
  for (const l of ['Today', 'Flocks', 'Entry', 'Sales']) await expect(bar.getByRole('link', { name: l })).toBeVisible();
  await bar.getByRole('link', { name: 'Entry' }).click();
  await expect(page).toHaveURL(/\/layer\/entry$/);
  await expect(page.getByRole('heading', { name: "Today's entries" })).toBeVisible();

  await page.locator('.qe-card').filter({ hasText: 'Batch-A' }).getByRole('button').first().click();
  const form = page.getByRole('form', { name: 'Entry for Batch-A' });
  await form.getByLabel('Eggs laid').fill('850');
  await expect(form).toContainText('Laying 85.4% of 995 birds');
  await form.getByLabel('Broken').fill('6');
  await form.getByLabel('Feed (kg)').fill('114');
  await form.getByLabel('Mortality').fill('2');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('status')).toContainText('Saved Batch-A');
  await expect(page.locator('.qe-card').filter({ hasText: 'Batch-A' })).toContainText('Done · Sai');
  // Batch-B is next and already open
  await expect(page.getByRole('form', { name: 'Entry for Batch-B' })).toBeVisible();
  await page.getByRole('form', { name: 'Entry for Batch-B' }).getByLabel('Eggs laid').fill('900');
  await page.getByRole('form', { name: 'Entry for Batch-B' }).getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('form', { name: 'Entry for Batch-B' }).getByRole('alert')).toContainText('more than the 500 live birds');
});

test('flock page shows production and the entry just made', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-A' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Batch-A');
  await expect(page.locator('.stat-card').filter({ hasText: 'Live birds' })).toContainText('993');
  const prod = page.locator('.panel').filter({ hasText: 'Production' });
  await expect(prod.locator('tbody tr').first()).toContainText('850');
  await expect(prod.locator('tbody tr').first()).toContainText('85.6%');
});

test('egg sale from stock, too many trays refused', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flockSel = field(form, 'Flock *');
  await flockSel.selectOption(await flockSel.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await field(form, 'Trays (30 eggs) *').fill('500');
  await field(form, 'Rate / tray *').fill('150');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('alert')).toContainText('in stock');
  await field(form, 'Trays (30 eggs) *').fill('100');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/saved|recorded/i);
  await page.goto('/layer/transactions');
  await page.getByRole('button', { name: 'Egg Sales' }).click();
  await expect(page.locator('tbody tr').first()).toContainText('Egg Trader');
  await expect(page.locator('tbody tr').first()).toContainText('Pending');
});

test('supervisors never reach the layer farm', async ({ page }) => {
  await loginAs(page, 'sup_a', '/layer');
  await expect(page).not.toHaveURL(/\/layer$/);
});
