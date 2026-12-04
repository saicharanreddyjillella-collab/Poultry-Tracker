// Layer settings: the owner sets the edit window, alert margins and egg grading, grouped on one page.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, api } from './helpers';

test.beforeAll(() => reseed());

test('owner sets the layer rules; wrong values are explained', async ({ page, request }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const rules = page.getByRole('form', { name: 'Rules' });
  for (const g of ['How the farm is kept', 'Edits', 'Alerts']) await expect(rules.getByRole('heading', { name: g })).toBeVisible();
  await expect(rules.getByLabel('Edit window (days)')).toHaveValue('3');
  await rules.getByLabel('Deaths alert (% of birds a day)').fill('0.25');
  await rules.getByLabel('Grade eggs').check();
  await rules.getByRole('button', { name: 'Save rules' }).click();
  await expect(rules.getByRole('status')).toHaveText('Saved.');
  const saved = Object.fromEntries((await api(request, 'admin', 'GET', '/settings/rules/?app=layer')).body.map(r => [r.key, r.value]));
  expect(saved.layer_alert_mortality_pct).toBe(0.25);
  expect(saved.layer_egg_grading).toBe(true);
  // the box itself refuses an out-of-range number, and so does the server
  await rules.getByLabel('Edit window (days)').fill('400');
  expect(await rules.getByLabel('Edit window (days)').evaluate(el => el.validity.valid)).toBe(false);
  const r = await api(request, 'admin', 'PUT', '/settings/rules/?app=layer', { layer_edit_window_days: 400 });
  expect(r.status).toBe(400);
  expect(r.body.layer_edit_window_days).toContain('Must be between 0 and 365');
});
