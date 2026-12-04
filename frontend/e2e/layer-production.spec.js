// Production tracking: the flock's weeks of age with laying %, eggs per hen housed, feed per dozen
// and egg weight; point-of-lay flocks start at the age they came in at.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const openBatchA = async (page) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-A' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Batch-A');
};

test('weekly figures by week of age', async ({ page }) => {
  await openBatchA(page);
  await expect(page.locator('.tile').filter({ hasText: 'Eggs per hen housed' })).toContainText('4.2');
  await page.getByRole('button', { name: 'Weekly' }).click();
  const weeks = page.getByRole('table', { name: 'Production by week' }).locator('tbody tr');
  await expect(weeks).toHaveCount(2);
  await expect(weeks.nth(0)).toContainText('Week 21');
  await expect(weeks.nth(0)).toContainText('3 days');
  await expect(weeks.nth(0)).toContainText('2,526');
  await expect(weeks.nth(1)).toContainText('Week 20');
  await expect(weeks.nth(1)).toContainText('1,689');
  await expect(weeks.nth(1)).toContainText('1.591 kg');        // 224 kg feed × 12 / 1,689 eggs
});

test('egg weight on the daily entry shows in the week', async ({ page }) => {
  await openBatchA(page);
  await page.getByRole('button', { name: '+ Daily Entry' }).click();
  const form = page.locator('.panel form').first();
  await field(form, 'Eggs laid').fill('850');
  await field(form, 'Feed (kg)').fill('112');
  await field(form, 'Egg weight (g)').fill('57.5');
  await form.getByRole('button', { name: /Save/ }).click();
  await page.getByRole('button', { name: 'Weekly' }).click();
  const week21 = page.getByRole('table', { name: 'Production by week' }).locator('tbody tr').first();
  await expect(week21).toContainText('57.5 g');
  await expect(week21).toContainText('4 days');
  await expect(page.locator('.tile').filter({ hasText: 'Egg weight' })).toContainText('57.5');
});

test('a point-of-lay flock starts at its age', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('button', { name: '+ Flock' }).click();
  const form = page.locator('.panel form').first();
  await field(form, 'Farm *').selectOption({ index: 1 });
  await field(form, 'Flock name *').fill('POL-1');
  await field(form, 'Birds placed *').fill('3000');
  await field(form, 'Placement date *').fill(daysAgo(3));
  await page.getByLabel('Age when placed (weeks)').fill('17');
  await form.getByRole('button', { name: 'Place Flock' }).click();
  const row = page.locator('tr').filter({ hasText: 'POL-1' });
  await expect(row).toContainText('17 wk');
  await expect(row).toContainText('122 d');
});
