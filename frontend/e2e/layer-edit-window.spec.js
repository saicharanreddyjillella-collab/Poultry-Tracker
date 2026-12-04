// Layer edit window: the manager corrects recent entries at once; older ones go to the owner.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const openFlock = async (page, who) => {
  await loginAs(page, who, '/layer/flocks');
  await page.getByRole('link', { name: 'Batch-A' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Batch-A');
};

test('a recent entry is corrected at once', async ({ page }) => {
  await openFlock(page, 'meena');
  await page.getByRole('button', { name: `Edit ${daysAgo(1)}` }).click();
  const ed = page.getByRole('form', { name: `Edit entry ${daysAgo(1)}` });
  await ed.getByLabel('Eggs laid').fill('900');
  await ed.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('status')).toContainText('Saved');
  const prod = page.locator('.panel').filter({ has: page.getByRole('heading', { name: 'Production' }) });
  await expect(prod.locator('tbody tr').first()).toContainText('900');
});

test('an older entry needs a reason and waits for the owner, who approves it', async ({ page, request }) => {
  await openFlock(page, 'meena');
  await page.getByRole('button', { name: `Edit ${daysAgo(5)}` }).click();
  const ed = page.getByRole('form', { name: `Edit entry ${daysAgo(5)}` });
  await ed.getByLabel('Mortality').fill('6');
  await ed.getByRole('button', { name: 'Save changes' }).click();
  const dlg = page.getByRole('dialog');
  await expect(dlg).toContainText("Needs the owner's approval");
  await expect(dlg).toContainText('outside the 3-day edit window');
  await dlg.getByLabel('Reason *').fill('found 5 more dead in the corner cage');
  await dlg.getByRole('button', { name: 'Send for approval' }).click();
  await expect(page.getByRole('status')).toContainText('Sent to the owner for approval');
  const waiting = page.getByRole('region', { name: "Waiting for the owner's approval" });
  await expect(waiting).toContainText('Mortality 1 → 6');
  await expect(waiting.getByRole('button', { name: 'Approve' })).toHaveCount(0);       // the manager can't approve

  await loginAs(page, 'admin', '/layer');
  const onToday = page.getByRole('region', { name: "Waiting for the owner's approval" });
  await expect(onToday).toContainText('Batch-A');
  await expect(onToday).toContainText('found 5 more dead');
  await onToday.getByRole('button', { name: 'Approve' }).click();
  await expect(onToday).toHaveCount(0);
  const rows = (await api(request, 'admin', 'GET', '/layer/daily-entries/')).body;
  expect(rows.find(e => e.date === daysAgo(5)).mortality).toBe(6);
});

test('the owner edits any day without asking', async ({ page }) => {
  await openFlock(page, 'admin');
  await page.getByRole('button', { name: `Edit ${daysAgo(4)}` }).click();
  const ed = page.getByRole('form', { name: `Edit entry ${daysAgo(4)}` });
  await ed.getByLabel('Broken').fill('9');
  await ed.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('status')).toContainText('Saved');
});
