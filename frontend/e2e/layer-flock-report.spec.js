// The flock report (accounting core, step 3): to date and for a period, lines that open to their
// entries, and the farm roll-up. Seed: Batch-A has five days of entries (840+ eggs a day) and no money.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api, daysAgo } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

let batchA;
const report = (page, name = 'Flock report') => page.getByRole('region', { name, exact: true });
const line = (page, table, text) => page.getByRole('table', { name: table }).locator('tr', { hasText: text }).first();

test('the owner reads a flock to date, opens a cost and picks a period', async ({ page, request }) => {
  const flocks = (await api(request, 'admin', 'GET', '/layer/flocks/?status=ACTIVE')).body;
  batchA = flocks.find(f => f.name === 'Batch-A').id;
  const trader = (await api(request, 'admin', 'GET', '/accounting/parties/?business=layer')).body
    .find(p => p.name === 'Egg Trader').id;
  const post = async (url, data) => expect((await api(request, 'admin', 'POST', url, data)).status, url).toBe(201);
  await post('/layer/expenses/', { date: daysAgo(10), account_code: 'LABOUR', amount: 3000, flock: batchA, split_across_flocks: false });
  await post('/layer/expenses/', { date: daysAgo(1), account_code: 'ELECTRICITY', amount: 1500 });
  await post('/layer/egg-sales/', { party: trader, flock: batchA, date: daysAgo(1), trays: 100, rate_per_tray: 170 });

  await loginAs(page, 'admin', `/layer/flocks/${batchA}`);
  await page.getByRole('button', { name: 'Report to date' }).click();
  await expect(report(page).getByLabel('Flock card')).toContainText('Laying');
  await expect(report(page)).toContainText('Breed not recorded yet');
  await expect(line(page, 'Costs', 'Labour and supervision')).toContainText('₹3,000.00');
  // Batch-A carries 995 of the 1,495 live birds on the two laying flocks
  await expect(line(page, 'Costs', 'Shed share')).toContainText('₹998.33');
  await expect(line(page, 'Costs', 'Shed share')).toContainText('split by live birds');
  await expect(line(page, 'Income', 'Egg sales billed')).toContainText('₹17,000.00');
  await expect(line(page, 'Income', 'Average egg rate')).toContainText('NECC');
  await expect(line(page, 'Production', 'Eggs used on the farm')).toContainText('Not recorded yet');
  await expect(page.getByRole('table', { name: 'Still due' })).toContainText('Egg Trader');

  await page.getByRole('button', { name: 'Labour and supervision' }).click();
  await expect(page.getByRole('table', { name: 'Entries' })).toContainText('₹3,000.00');

  await page.getByLabel('Period from').fill(daysAgo(3));
  const labour = line(page, 'Costs', 'Labour and supervision');
  await expect(labour.locator('td[data-label="Period"]')).toContainText('₹0.00');      // paid ten days ago
  await expect(labour.locator('td[data-label="To date"]')).toContainText('₹3,000.00');
  await expect(line(page, 'Income', 'Egg sales billed').locator('td[data-label="Period"]')).toContainText('₹17,000.00');
});

test('a manager reads it too, and the farm report adds up the flocks', async ({ page }) => {
  await loginAs(page, 'meena', `/layer/flocks/${batchA}`);
  await page.getByRole('button', { name: 'Report to date' }).click();
  await expect(line(page, 'Costs', 'Total costs')).toContainText('₹3,998.33');

  await page.goto('/layer/reports');
  await page.getByRole('button', { name: 'Farm report' }).click();
  await expect(line(page, 'Costs', 'Total costs')).toContainText('₹4,500.00');
  await expect(page.getByRole('table', { name: 'Flocks on this report' })).toContainText('Batch-B');
  await expect(report(page, 'Farm report')).toContainText('under Shared');
});
