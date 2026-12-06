// Chart of accounts (B2): the owner adds a group and moves a ledger into it; reports don't change;
// a group with ledgers can't be deleted; a type-changing move asks first; the manager has no such screen.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, apiLogin, API } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

const pnlOpex = async (request) => {
  const { access } = await apiLogin(request, 'admin');
  const r = await request.get(`${API}/accounting/reports/pnl/?business=layer&from=2000-01-01&to=2099-12-31`,
    { headers: { Authorization: `Bearer ${access}` } });
  return (await r.json()).net_profit;
};

test('the owner adds a group and moves a ledger into it', async ({ page, request }) => {
  const before = await pnlOpex(request);
  await loginAs(page, 'admin', '/layer/accounts');
  const table = page.getByRole('table', { name: 'Chart of accounts' });
  await expect(table.getByRole('row', { name: /Indirect Expenses/ })).toBeVisible();
  await expect(table.getByRole('row', { name: /Labour/ })).toBeVisible();

  const form = page.getByRole('form', { name: 'Add group' });
  await form.getByLabel('Group name').fill('Farm admin');
  await form.getByLabel('Under').selectOption({ label: 'Indirect Expenses' });
  await form.getByRole('button', { name: 'Add group' }).click();
  await expect(page.getByRole('status')).toHaveText('Added Farm admin.');

  await page.getByRole('button', { name: 'Move ledger Labour' }).click();
  await page.getByLabel('Move Labour to').selectOption({ label: '— Farm admin' });
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('status')).toHaveText('Saved.');
  // The screen reloads after the save: wait until Labour is listed right under its new group.
  await expect.poll(async () => {
    const rows = await table.locator('tbody tr').allInnerTexts();
    const at = (re) => rows.findIndex(t => re.test(t));
    return at(/Farm admin/) < 0 ? null : at(/Labour/) - at(/Farm admin/);
  }).toBe(1);
  expect(await pnlOpex(request)).toBe(before);                 // same profit

  await page.getByRole('button', { name: 'Delete Farm admin' }).click();
  await expect(page.getByRole('alert')).toContainText('still has ledgers');
});

test('a move that changes how a ledger is read asks first', async ({ page, request }) => {
  const { access } = await apiLogin(request, 'admin');
  const headers = { Authorization: `Bearer ${access}` };
  const groups = await (await request.get(`${API}/accounting/groups/?business=layer`, { headers })).json();
  const indirect = groups.find(g => g.code === 'indirect_exp');
  const made = await request.post(`${API}/accounting/accounts/`, { headers, data: {
    code: 'STAFFADV', name: 'Staff advance', group: indirect.id, business: 'layer' } });
  expect(made.ok(), await made.text()).toBeTruthy();

  await loginAs(page, 'admin', '/layer/accounts');
  await page.getByRole('button', { name: 'Move ledger Staff advance' }).click();
  await page.getByLabel('Move Staff advance to').selectOption({ label: '— Loans & Advances (Asset)' });
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Change how this is read?')).toBeVisible();
  await page.locator('.modal-card').getByRole('button', { name: 'Cancel' }).click();
  const stays = await (await request.get(`${API}/accounting/accounts/?business=layer`, { headers })).json();
  expect(stays.find(a => a.code === 'STAFFADV').type).toBe('EXPENSE');              // nothing changed
  await page.getByLabel('Move Staff advance to').selectOption({ label: '— Loans & Advances (Asset)' });
  await page.getByRole('button', { name: 'Save' }).click();
  await page.getByRole('button', { name: 'Yes, move it' }).click();
  await expect(page.getByRole('status')).toHaveText('Saved.');
});

test('a manager has no chart of accounts', async ({ page }) => {
  await loginAs(page, 'meena', '/layer');
  await expect(page.getByRole('link', { name: 'Chart of accounts' })).toHaveCount(0);
});
