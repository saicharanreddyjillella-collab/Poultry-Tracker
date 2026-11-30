// Layer Farm build: signing in, signing out, sessions, first-login password change.
import { test, expect } from '@playwright/test';
import { reseed, uiLogin, loginAs, apiLogin, API, NEWBIE_PASSWORD } from './helpers';

test.beforeAll(() => reseed());

test('admin signs in and lands on the layer farm', async ({ page }) => {
  await uiLogin(page, 'admin');
  await expect(page).toHaveURL(/\/layer$/);
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Daily entry' })).toBeVisible();
  await expect(page.getByText('Switch Business')).toHaveCount(0);
});

test('wrong password is refused with a message', async ({ page }) => {
  await uiLogin(page, 'admin', 'not-the-password');
  await expect(page.getByText('Invalid username or password')).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test('signed-out visitors are sent to login', async ({ page }) => {
  for (const path of ['/layer', '/layer/entry', '/users']) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login/);
  }
});

test('a user with no Layer role is told to ask the owner, and the API agrees', async ({ page, request }) => {
  await uiLogin(page, 'sup_a');
  await expect(page.getByText(/don't have access to the farm yet/)).toBeVisible();
  await page.goto('/layer/entry');
  await expect(page.getByText(/don't have access to the farm yet/)).toBeVisible();
  const { access } = await apiLogin(request, 'sup_a');
  const r = await request.get(`${API}/layer/dashboard/`, { headers: { Authorization: `Bearer ${access}` } });
  expect(r.status()).toBe(403);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login/);
});

test('logout ends the session', async ({ page }) => {
  await loginAs(page, 'admin', '/layer');
  await page.locator('.nav-user-trigger').hover();
  await page.locator('.nav-dropdown-logout').click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto('/layer');
  await expect(page).toHaveURL(/\/login/);
});

test('stale access token is renewed silently', async ({ page }) => {
  await loginAs(page, 'admin', '/login');
  await page.evaluate(() => localStorage.setItem('access_token', 'stale.expired.token'));
  await page.goto('/layer/flocks');
  await expect(page.getByRole('link', { name: 'Batch-A' })).toBeVisible();
});

test('first login: an admin-set password must be changed before anything else', async ({ page }) => {
  await uiLogin(page, 'newbie', NEWBIE_PASSWORD);
  await expect(page).toHaveURL(/\/change-password/);
  await page.goto('/layer');
  await expect(page).toHaveURL(/\/change-password/);
});
