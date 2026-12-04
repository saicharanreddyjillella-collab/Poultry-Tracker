// Drop alerts on Today: each flock against its own last 7 days, margins from Layer Settings.
import { test, expect } from '@playwright/test';
import { reseed, loginAs } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const alerts = (page) => page.getByRole('list', { name: 'Alerts' }).locator('li');

test('a day with deaths over the margin shows on Today', async ({ page }) => {
  await loginAs(page, 'admin', '/layer');
  // Batch-A lost 1 of ~996 birds yesterday: 0.1004% is over the 0.1% default
  await expect(alerts(page)).toHaveCount(1);
  await expect(alerts(page).first()).toContainText('Deaths');
  await expect(alerts(page).first()).toContainText('Batch-A: 1 bird died yesterday');
});

test('a laying drop entered on the phone is flagged; the link opens the flock', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'meena', '/layer/entry');
  await page.locator('.qe-card').filter({ hasText: 'Batch-A' }).locator('.qe-head').click();
  const form = page.getByRole('form', { name: 'Entry for Batch-A' });
  await form.getByLabel('Eggs laid').fill('760');
  await form.getByLabel('Feed (kg)').fill('112');
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('status')).toContainText('Saved Batch-A');
  await page.goto('/layer');
  const drop = alerts(page).filter({ hasText: 'Laying drop' });
  await expect(drop).toContainText(/laying 76\.\d% today, \d+\.\d points below the last 7 days/);
  await drop.getByRole('link', { name: 'Open →' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Batch-A');
});

test('setting a margin to 0 turns that alert off', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const rules = page.getByRole('form', { name: 'Rules' });
  await rules.getByLabel(/Laying drop alert/).fill('0');
  await rules.getByRole('button', { name: 'Save rules' }).click();
  await expect(rules.getByRole('status')).toHaveText('Saved.');
  await page.goto('/layer');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(alerts(page).filter({ hasText: 'Laying drop' })).toHaveCount(0);
});
