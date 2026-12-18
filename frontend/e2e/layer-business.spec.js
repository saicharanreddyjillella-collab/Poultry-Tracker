// Businesses as settings (B1): the owner edits the Layer business; invoices carry its letterhead and
// new numbers use its prefix; changing how the books are read asks first.
import { test, expect } from '@playwright/test';
import { reseed, loginAs, apiLogin, api, API } from './helpers';

test.describe.configure({ mode: 'serial' });
test.beforeAll(() => reseed());

test('the owner edits the business details', async ({ page }) => {
  await loginAs(page, 'admin', '/layer/settings');
  const panel = page.getByRole('region', { name: 'Business details' });
  await expect(panel.getByLabel('Business name')).toHaveValue('Sai Ram Layer Farm');
  await panel.getByLabel('Address').fill('Plot 4, Siddipet Road');
  await panel.getByLabel('Name on WhatsApp messages').fill('SR Eggs');
  await panel.getByLabel('Invoice number starts with').fill('EGG');
  await panel.getByRole('button', { name: 'Save details' }).click();
  await expect(panel.getByRole('status')).toHaveText('Saved.');
  await page.reload();
  await expect(panel.getByLabel('Address')).toHaveValue('Plot 4, Siddipet Road');
});

test('a new invoice uses the prefix, letterhead and WhatsApp name', async ({ page, request }) => {
  const { access } = await apiLogin(request, 'admin');
  const headers = { Authorization: `Bearer ${access}` };
  const parties = await (await request.get(`${API}/accounting/parties/?business=layer`, { headers })).json();
  const trader = (parties.results || parties).find(p => p.name === 'Egg Trader');
  const made = await request.post(`${API}/invoicing/invoices/`, { headers, data: {
    kind: 'SALE', business: 'layer', party: trader.id, date: new Date().toLocaleDateString('en-CA'),
    lines: [{ description: 'Manure', qty: 1, rate: 500, account: 'EGGSALES' }] } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const inv = await made.json();
  expect(inv.number).toMatch(/^EGG\//);

  await loginAs(page, 'meena', `/layer/invoices/${inv.id}`);
  const sheet = page.getByRole('article', { name: /Invoice EGG/ });
  await expect(sheet).toContainText('Plot 4, Siddipet Road');
  await expect(sheet).not.toContainText('Tax invoice');                 // not registered for GST
  await page.getByRole('button', { name: 'Send on WhatsApp' }).click();
  await expect(page.getByRole('status', { name: 'Message' })).toContainText('SR Eggs');
});

test('changing how the books are read asks first', async ({ page, request }) => {
  // switching GST on needs the business's GSTIN and state (checked), so they go in first
  expect((await api(request, 'admin', 'PATCH', '/accounting/businesses/layer/', { gstin: '36AAPFU0939F1ZW', state_code: '36' })).status).toBe(200);
  await loginAs(page, 'admin', '/layer/settings');
  const panel = page.getByRole('region', { name: 'Business details' });
  await panel.getByLabel('Registered for GST').check();
  await panel.getByRole('button', { name: 'Change how books are read' }).click();
  await expect(page.getByText('Change how the books are read?')).toBeVisible();
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(panel.getByLabel('Registered for GST')).not.toBeChecked();
  await panel.getByLabel('Registered for GST').check();
  await panel.getByRole('button', { name: 'Change how books are read' }).click();
  await page.getByRole('button', { name: 'Yes, change it' }).click();
  await expect(panel.getByRole('status')).toHaveText('Saved.');
});
