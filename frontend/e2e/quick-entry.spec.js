// Phones: bottom navigation and the "Today's entries" screen for quick daily entries.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, flockIdOf, istToday } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('the bottom bar takes a supervisor to today\'s entries on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'sup_a', '/feeds');
  const bar = page.getByRole('navigation', { name: 'Quick' });
  await expect(bar).toBeVisible();
  for (const l of ['Today', 'Farms', 'Entry', 'Feed']) await expect(bar.getByRole('link', { name: l })).toBeVisible();
  await bar.getByRole('link', { name: 'Entry' }).click();
  await expect(page).toHaveURL(/\/entry$/);
  await expect(page.getByRole('heading', { name: "Today's entries" })).toBeVisible();
  // Menu opens the full side menu
  await bar.getByRole('button', { name: 'Menu' }).click();
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Reports' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('quick entry: open a due farm, save, it moves to done', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'sup_a', '/entry');
  const due = page.locator('.qe-card').filter({ hasText: 'Lakshmi Farm' });
  await due.getByRole('button').first().click();
  const form = page.getByRole('form', { name: 'Entry for Lakshmi Farm' });
  await form.getByLabel('Mortality').fill('3');
  await form.getByLabel('Feed', { exact: true }).selectOption('BSC');
  await expect(form).toContainText('100 in stock');
  await form.getByLabel('Bags', { exact: true }).fill('2');
  await form.getByLabel('Water (L)').fill('900');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('status')).toContainText('Saved Lakshmi Farm');
  await expect(page.locator('.qe-card').filter({ hasText: 'Lakshmi Farm' })).toContainText('Done · Ravi');
  const flock = await flockIdOf(request, 'A1');
  const rows = (await api(request, 'sup_a', 'GET', `/flocks/${flock}/cumulative/`)).body.entries;
  const today = rows.find(r => r.date === istToday());
  expect(today.daily_mortality).toBe(3);
  expect(today.feed_bags).toEqual({ BSC: 2 });
});

test('mistakes are shown in the form (more bags than in stock)', async ({ page }) => {
  await loginAs(page, 'sup_b', '/entry');
  const card = page.locator('.qe-card').filter({ hasText: 'Venkat Farm' });
  await card.getByRole('button').first().click();
  const form = page.getByRole('form', { name: 'Entry for Venkat Farm' });
  await form.getByLabel('Feed', { exact: true }).selectOption('BFP');
  await form.getByLabel('Bags', { exact: true }).fill('9999');
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(form.getByRole('alert')).toContainText('bags in stock');
});

test('no bottom bar on a computer', async ({ page }) => {
  await loginAs(page, 'sup_a', '/feeds');
  await expect(page.getByRole('navigation', { name: 'Quick' })).toBeHidden();
});
