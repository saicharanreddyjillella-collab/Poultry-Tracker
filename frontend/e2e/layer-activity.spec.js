// One audit trail: the owner sees who added or changed what on the layer farm, with before → after.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('the owner sees the manager\'s entry and a later change, with before and after', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/entry');
  await page.locator('.qe-card').filter({ hasText: 'Batch-A' }).getByRole('button').first().click();
  const form = page.getByRole('form', { name: 'Entry for Batch-A' });
  await form.getByLabel('Eggs laid').fill('830');
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.locator('.qe-card').filter({ hasText: 'Batch-A' })).toContainText('Done · Meena');
  // the manager corrects it through the API (screens for editing come with the edit window step)
  const entries = (await api(request, 'meena', 'GET', '/layer/daily-entries/')).body;
  const today = entries.find(e => e.eggs === 830);
  expect((await api(request, 'meena', 'PATCH', `/layer/daily-entries/${today.id}/`, { eggs: 835 })).status).toBe(200);

  await loginAs(page, 'admin', '/layer/activity');
  await expect(page.getByRole('heading', { name: 'Activity' })).toBeVisible();
  const added = page.locator('tbody tr').filter({ hasText: 'Added' }).filter({ hasText: 'Daily entry' }).filter({ hasText: 'Meena' });
  await expect(added).toHaveCount(1);
  const changed = page.locator('tbody tr').filter({ hasText: 'Changed' }).filter({ hasText: 'Daily entry' });
  await changed.click();
  await expect(page.locator('.change-list')).toContainText('Eggs: 830 → 835');
  await page.getByLabel('Person').selectOption('Meena');
  await expect(page.locator('tbody tr.row-toggle')).toHaveCount(2);
});

test('a settings change shows up in plain words', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const rules = page.getByRole('form', { name: 'Rules' });
  await rules.getByLabel('Track flocks by shed').check();
  await rules.getByRole('button', { name: 'Save rules' }).click();
  await expect(rules.getByRole('status')).toHaveText('Saved.');
  await page.goto('/layer/activity');
  await page.getByLabel('Kind').selectOption('Setting');
  await expect(page.locator('tbody tr.row-toggle').first()).toContainText('Track flocks by shed: on');
  await expect(page.locator('tbody tr.row-toggle').first()).toContainText('Sai');
});

test('the manager cannot open the activity log', async ({ page, request }) => {
  await loginAs(page, 'meena', '/layer/activity');
  await expect(page).toHaveURL(/\/layer$/);
  expect((await api(request, 'meena', 'GET', '/audit-log/?app=layer')).status).toBe(403);
});
