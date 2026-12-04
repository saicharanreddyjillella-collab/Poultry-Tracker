// Egg grading (Layer setting): the owner keeps the grades and switches grading on; the daily entry
// then splits good eggs by grade, stock is shown per grade, and a sale is checked against its grade.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field, api, istToday, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('owner adds a grade and switches grading on', async ({ page, request }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const list = page.getByRole('table', { name: 'Egg grades' });
  for (const g of ['Large', 'Medium', 'Small', 'Double yolk', 'Dirty']) await expect(list).toContainText(g);
  const add = page.getByRole('form', { name: 'Add grade' });
  await add.getByLabel('Grade name').fill('Jumbo');
  await add.getByRole('button', { name: 'Add grade' }).click();
  await expect(page.getByRole('status').first()).toContainText('Added Jumbo');
  await list.locator('tr').filter({ hasText: 'Dirty' }).getByRole('button', { name: 'Mark not in use' }).click();
  await expect(list.locator('tr').filter({ hasText: 'Dirty' })).toContainText('Not in use');
  const rules = page.getByRole('form', { name: 'Rules' });
  await rules.getByLabel('Grade eggs').check();
  await rules.getByRole('button', { name: 'Save rules' }).click();
  await expect(rules.getByRole('status')).toHaveText('Saved.');
  await page.reload();
  await expect(page.getByRole('form', { name: 'Rules' })).toContainText('On since');
  // the manager can read the grades but not change them
  expect((await api(request, 'meena', 'GET', '/layer/egg-grades/')).status).toBe(200);
  expect((await api(request, 'meena', 'POST', '/layer/egg-grades/', { name: 'Tiny' })).status).toBe(403);
});

test('phone entry splits good eggs by grade; eggs laid is worked out', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'meena', '/layer/entry');
  const card = page.locator('.qe-card').filter({ hasText: 'Batch-A' });
  await card.locator('.qe-head').click();
  const form = page.getByRole('form', { name: 'Entry for Batch-A' });
  await expect(form.getByLabel('Eggs laid')).toHaveCount(0);
  await expect(form.getByLabel('Dirty')).toHaveCount(0);          // retired grade
  await form.getByLabel('Large').fill('500');
  await form.getByLabel('Medium').fill('300');
  await form.getByLabel('Broken').fill('10');
  await expect(form).toContainText('Eggs laid: 810');
  await form.getByLabel('Feed (kg)').fill('110');
  await form.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('status')).toContainText('Saved Batch-A');
});

test('stock by grade on Today; a sale is checked against its grade', async ({ page }) => {
  await loginAs(page, 'admin', '/layer');
  const stock = page.getByRole('region', { name: 'Eggs in stock by grade' });
  await expect(stock).toContainText('Large: 500');
  await expect(stock).toContainText('Medium: 300');
  await expect(stock).toContainText('Ungraded');                  // eggs entered before grading

  await page.goto('/layer/new');
  await page.getByRole('button', { name: 'Egg Sale', exact: true }).click();
  const form = page.locator('.panel form');
  await field(form, 'Trader *').selectOption({ label: 'Egg Trader' });
  const flockSel = field(form, 'Flock *');
  await flockSel.selectOption(await flockSel.locator('option', { hasText: 'Batch-A' }).getAttribute('value'));
  await page.getByLabel('Grade *').selectOption({ label: 'Medium' });
  await field(form, 'Trays (30 eggs) *').fill('11');
  await field(form, 'Rate / tray *').fill('150');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('alert')).toContainText('Only 300 Medium eggs');
  await field(form, 'Trays (30 eggs) *').fill('10');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.getByRole('status')).toContainText(/saved/i);

  await page.goto('/layer');
  await expect(page.getByRole('region', { name: 'Eggs in stock by grade' })).not.toContainText('Medium');
});

test('a graded entry is corrected by grade', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-A' }).click();
  const today = istToday();
  await page.getByRole('button', { name: `Edit ${today}` }).click();
  const ed = page.getByRole('form', { name: `Edit entry ${today}` });
  await expect(ed.getByLabel('Large')).toHaveValue('500');
  await ed.getByLabel('Large').fill('450');
  await expect(ed).toContainText('Eggs laid: 760');
  await ed.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('status')).toContainText('Saved');
  const prod = page.locator('.panel').filter({ has: page.getByRole('heading', { name: 'Production' }) });
  await expect(prod.locator('tbody tr').first()).toContainText('760');
});

test('a late entry for a day before grading was switched on is a plain egg count', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-B' }).click();
  await page.getByRole('button', { name: '+ Daily Entry' }).click();
  const form = page.locator('.panel form').first();
  await expect(form.getByText('Good eggs by grade')).toBeVisible();          // today: by grade
  await field(form, 'Date *').fill(daysAgo(1));
  await expect(form.getByText('Good eggs by grade')).toHaveCount(0);         // yesterday: before grading
  await field(form, 'Eggs laid').fill('400');
  await field(form, 'Feed (kg)').fill('55');
  await form.getByRole('button', { name: /Save/ }).click();
  await expect(page.locator('.tile').filter({ hasText: 'Total eggs' })).toContainText('400');
});
