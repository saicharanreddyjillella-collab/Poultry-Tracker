// Roles per app: a Layer manager works the farm (entries, sales, money) but the owner keeps
// settings, day close, opening balances, undoing transactions and users.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, uiLogin, api } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('manager signs in and lands on the layer farm, without owner pages', async ({ page }) => {
  await uiLogin(page, 'meena');
  await expect(page).toHaveURL(/\/layer$/);
  const nav = page.getByRole('navigation', { name: 'Main' });
  for (const l of ['Today', 'Daily entry', 'Flocks', 'Sales & purchases', 'Transactions', 'Masters', 'Reports']) {
    await expect(nav.getByRole('link', { name: l, exact: true })).toBeVisible();
  }
  for (const l of ['Day Close', 'Settings', 'Switch Business']) await expect(nav.getByRole('link', { name: l })).toHaveCount(0);
  // the owner's pages send the manager back to Today
  for (const path of ['/layer/settings', '/layer/day-close']) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/layer$/);
  }
});

test('manager makes the daily entry and sees money', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/entry');
  await page.locator('.qe-card').filter({ hasText: 'Batch-A' }).getByRole('button').first().click();
  const form = page.getByRole('form', { name: 'Entry for Batch-A' });
  await form.getByLabel('Eggs laid').fill('840');
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.locator('.qe-card').filter({ hasText: 'Batch-A' })).toContainText('Done · Meena');
  await page.goto('/layer');
  await expect(page.locator('.stat-card').filter({ hasText: 'Net position' })).toContainText('₹');
  await page.goto('/layer/reports');
  await expect(page.getByRole('button', { name: 'P&L' })).toBeVisible();
});

test('manager cannot undo transactions or set opening balances', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/masters');
  await expect(page.getByRole('button', { name: 'Opening Balances' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Vendors & Traders' })).toBeVisible();
  await page.goto('/layer/transactions');
  await expect(page.getByRole('button', { name: 'Reverse' })).toHaveCount(0);
  const r = await api(request, 'meena', 'POST', '/layer/opening/cash/', { amount: 100, as_of: '2026-01-01' });
  expect(r.status).toBe(403);
});

test('manager has no Feeds screens', async ({ page, request }) => {
  await loginAs(page, 'meena', '/farms');
  await expect(page).toHaveURL(/\/layer$/);
  expect((await api(request, 'meena', 'GET', '/farms/')).status).toBe(403);
});

test('admin gives a user Layer access from the Users page', async ({ page, request }) => {
  await loginAs(page, 'admin', '/users');
  await page.getByRole('button', { name: '+ Add User' }).click();
  await page.locator('input[name="new-user-username"]').fill('eggmgr');
  await page.getByRole('button', { name: 'Generate' }).click();
  const access = page.getByLabel('Access *');                       // single-app (Layer) build
  if (await access.count()) await access.selectOption('manager');
  else {
    await page.getByLabel('Role *').selectOption('staff');
    await page.getByLabel('Layer Farm access').selectOption('manager');
  }
  await page.getByRole('button', { name: 'Create User' }).click();
  await expect(page.getByRole('status')).toContainText('User eggmgr created');
  await expect(page.locator('tr').filter({ hasText: 'eggmgr' })).toContainText(/Layer Farm: manager|Manager/);
  const users = (await api(request, 'admin', 'GET', '/auth/users/')).body;
  expect(users.find(u => u.username === 'eggmgr').app_roles).toEqual({ layer: 'manager' });
});
