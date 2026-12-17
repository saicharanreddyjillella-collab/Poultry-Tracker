// Overhead sharing (accounting core, step 4): the owner switches it on, sets a rule, shares a month's
// electricity bill across the flocks by eggs laid, sees it on a flock's report, and undoes it.
import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { reseed, loginAs, api, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const BACKEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../backend');
// The 15th, two months back: a whole month that is over, and clear of the seed's last five days of entries.
const day = (() => {
  const [y, m] = daysAgo(0).split('-').map(Number);
  return new Date(Date.UTC(y, m - 3, 15)).toISOString().slice(0, 10);
})();
const month = day.slice(0, 7);

// Sharing only counts from the day it is switched on, so the test moves that day back.
function switchedOnLongAgo() {
  execFileSync(process.env.E2E_PYTHON || 'python', ['manage.py', 'shell', '-c',
    "import datetime; from django.utils import timezone; from core.models import AppSetting; " +
    "AppSetting.objects.filter(key='layer_overhead_rules').update(updated_at=timezone.now() - datetime.timedelta(days=400))"], {
    cwd: BACKEND,
    env: { ...process.env, DEBUG: 'True', SECRET_KEY: 'e2e-only-not-a-secret', SQLITE_PATH: process.env.E2E_SQLITE_PATH },
    stdio: 'pipe',
  });
}

test('off by default: no menu entry, and the page says how to switch it on', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/overheads');
  await expect(page.getByRole('note')).toContainText('switched off');
  await expect(page.getByRole('link', { name: 'Share overheads' })).toHaveCount(0);
});

test('the owner shares a month by eggs laid and undoes it', async ({ page, request }) => {
  const call = async (method, url, data) => {
    const r = await api(request, 'admin', method, url, data);
    expect(r.status, `${method} ${url}`).toBeLessThan(300);
    return r.body;
  };
  await call('PUT', '/settings/rules/?app=layer', { layer_overhead_rules: true });
  switchedOnLongAgo();
  const flocks = await call('GET', '/layer/flocks/?status=ACTIVE');
  const id = (name) => flocks.find(f => f.name === name).id;
  await call('POST', '/layer/daily-entries/', { flock: id('Batch-A'), date: day, eggs: 750 });
  await call('POST', '/layer/daily-entries/', { flock: id('Batch-B'), date: day, eggs: 250 });

  await loginAs(page, 'admin', '/layer/overheads');
  const form = page.getByRole('form', { name: 'Add a sharing rule' });
  await form.getByLabel('Cost').selectOption('ELECTRICITY');
  await form.getByLabel('Shared by').selectOption('EGGS');
  await form.getByRole('button', { name: 'Add rule' }).click();
  await expect(page.getByRole('table', { name: 'Sharing rules' })).toContainText('Electricity');

  // With the rule in place, a shared bill waits instead of being split on the spot.
  await call('POST', '/layer/expenses/', { date: day, account_code: 'ELECTRICITY', amount: 4000 });
  await page.reload();
  await page.getByRole('textbox', { name: 'Month' }).fill(month);
  const shares = page.getByRole('table', { name: 'Electricity shares' });
  await expect(shares.locator('tr', { hasText: 'Batch-A' })).toContainText('₹3,000.00');
  await expect(shares.locator('tr', { hasText: 'Batch-B' })).toContainText('₹1,000.00');

  await page.getByRole('button', { name: /^Share / }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Share' }).click();
  const done = page.getByRole('table', { name: 'Shared so far' });
  await expect(done).toContainText('Batch-A ₹3,000.00');
  await expect(page.getByRole('region', { name: 'Electricity to share' })).toContainText('nothing waiting');

  await page.goto(`/layer/flocks/${id('Batch-A')}`);
  await page.getByRole('button', { name: 'Report to date' }).click();
  await expect(page.getByRole('table', { name: 'Costs' }).locator('tr', { hasText: 'Shed share' }).first()).toContainText('₹3,000.00');

  await page.goto('/layer/overheads');
  await page.getByRole('table', { name: 'Shared so far' }).getByRole('button', { name: 'Undo' }).click();
  await page.locator('.modal-card').getByRole('button', { name: 'Undo' }).click();
  await expect(page.getByRole('table', { name: 'Shared so far' })).toContainText('Undone');
  await page.getByRole('textbox', { name: 'Month' }).fill(month);
  await expect(page.getByRole('region', { name: 'Electricity to share' })).toContainText('₹4,000.00 waiting');
});

test('a manager has no way in', async ({ page }) => {
  await loginAs(page, 'meena', '/layer/overheads');
  await expect(page).toHaveURL(/\/layer$/);
  await expect(page.getByRole('link', { name: 'Share overheads' })).toHaveCount(0);
  expect((await api(page.request, 'meena', 'GET', '/layer/overhead/runs/')).status).toBe(403);
});
