// Layer Farm: flocks are tracked as one by default; the admin can switch on tracking by shed.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, field, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('off by default: no shed choices anywhere', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('button', { name: '+ Flock' }).click();
  await expect(page.getByText('Birds per shed')).toHaveCount(0);
  await page.goto('/layer/entry');
  await expect(page.locator('.qe-card').filter({ hasText: 'Batch-A' }).locator('strong')).toHaveText('Batch-A');
});

test('admin adds sheds and switches tracking by shed on', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const add = page.getByRole('form', { name: 'Add shed' });
  for (const [name, cap] of [['Shed 1', '6000'], ['Shed 2', '6000'], ['Shed 3', '4000']]) {
    await add.getByLabel('Shed name').fill(name);
    await add.getByLabel('Capacity (birds)').fill(cap);
    await add.getByRole('button', { name: 'Add shed' }).click();
    await expect(page.getByRole('status')).toContainText(`Added ${name}`);
  }
  await expect(page.getByRole('region', { name: 'Sheds' }).locator('tbody tr')).toHaveCount(3);
  const rules = page.getByRole('form', { name: 'Rules' });
  await rules.getByLabel('Track flocks by shed').check();
  await rules.getByRole('button', { name: 'Save rules' }).click();
  await expect(rules.getByRole('status')).toHaveText('Saved.');
});

test('place a flock across two sheds; the numbers must add up', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('button', { name: '+ Flock' }).click();
  const form = page.locator('.panel form').first();
  await field(form, 'Farm *').selectOption({ index: 1 });
  await field(form, 'Flock name *').fill('Batch-C');
  await field(form, 'Birds placed *').fill('10000');
  await field(form, 'Placement date *').fill(daysAgo(120));
  await form.getByLabel(/^Shed 1/).fill('6000');
  await form.getByLabel(/^Shed 2/).fill('3000');
  await expect(form).toContainText('9,000 of 10,000 placed');
  await form.getByRole('button', { name: 'Place Flock' }).click();
  await expect(page.getByRole('alert')).toContainText('add up to 9000');
  await form.getByLabel(/^Shed 2/).fill('4000');
  await form.getByRole('button', { name: 'Place Flock' }).click();
  await expect(page.locator('tr').filter({ hasText: 'Batch-C' })).toContainText('Shed 1, Shed 2');
});

test('daily entry per shed on a phone; flock is done when every shed is in', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAs(page, 'admin', '/layer/entry');
  const card = (t) => page.locator('.qe-card').filter({ hasText: t });
  await card('Batch-C · Shed 1').getByRole('button').first().click();
  const f1 = page.getByRole('form', { name: 'Entry for Batch-C · Shed 1' });
  await f1.getByLabel('Eggs laid').fill('6001');
  await f1.getByRole('button', { name: 'Save entry' }).click();
  await expect(f1.getByRole('alert')).toContainText('6000 live birds in Shed 1');
  await f1.getByLabel('Eggs laid').fill('5100');
  await f1.getByLabel('Mortality').fill('4');
  await f1.getByRole('button', { name: 'Save entry' }).click();
  await expect(page.getByRole('status')).toContainText('Saved Batch-C · Shed 1');
  await expect(card('Batch-C · Shed 1')).toContainText('Done');
  await page.goto('/layer');
  await expect(page.locator('tr').filter({ hasText: 'Batch-C' })).toContainText('1 of 2 sheds');
});

test('move birds between sheds and read production for one shed', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-C' }).click();
  const sheds = page.locator('.panel').filter({ has: page.getByRole('heading', { name: 'Sheds' }) });
  await expect(sheds.locator('tbody tr').filter({ hasText: 'Shed 1' })).toContainText('5,996');
  const mv = page.getByRole('form', { name: 'Move birds' });
  await mv.getByLabel('Move from').selectOption({ label: 'Shed 2' });
  await mv.getByLabel('To').selectOption({ label: 'Shed 3' });
  await mv.getByLabel('Birds').fill('1500');
  await mv.getByRole('button', { name: 'Move birds' }).click();
  await expect(page.getByRole('status')).toContainText('Moved 1500 birds');
  await expect(sheds.locator('tbody tr').filter({ hasText: 'Shed 3' })).toContainText('1,500');
  await expect(sheds.locator('tbody tr').filter({ hasText: 'Shed 2' })).toContainText('2,500');
  await page.getByLabel('Shed', { exact: true }).selectOption({ label: 'Shed 1' });
  const prod = page.locator('.panel').filter({ has: page.getByRole('heading', { name: 'Production' }) });
  await expect(prod.locator('tbody tr').first()).toContainText('5,100');
});
