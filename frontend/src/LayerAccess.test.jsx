// Layer Farm build: the owner and managers land on the farm (managers without owner pages);
// anyone without a Layer role gets a plain "ask the owner" page.
import { render, screen, waitFor } from '@testing-library/react';
import { vi, beforeEach } from 'vitest';
import App from './App';

const { me } = vi.hoisted(() => ({ me: { current: null } }));
vi.mock('./utils/errorReporting', () => ({ reportClientError: vi.fn() }));
vi.mock('./api/client', async (orig) => {
  const real = await orig();
  const ok = (data) => Promise.resolve({ data });
  return {
    ...real,
    authAPI: { ...real.authAPI, me: () => ok(me.current) },
    alertAPI: Object.fromEntries(Object.keys(real.alertAPI || {}).map(k => [k, () => ok([])])),
    layerAPI: { ...real.layerAPI, dashboard: () => ok({ flocks: [], entries_today: { done: 0, due: 0 }, trend_eggs: [], total_cost: 0, total_revenue: 0, net_position: 0, active_birds: 0, eggs_today: 0, egg_stock: 0 }) },
  };
});

const as = (role, path, app_roles = {}) => {
  me.current = { id: 1, username: role, role, first_name: role, assigned_farm_ids: [], must_change_password: false, app_roles };
  localStorage.setItem('access_token', 't');
  localStorage.setItem('user', JSON.stringify(me.current));
  window.history.pushState({}, '', path);
  return render(<App />);
};

beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}));

test('admin opening the app lands on the layer farm, with no business switcher or Settings', async () => {
  as('admin', '/');
  expect(await screen.findByRole('link', { name: 'Daily entry' })).toBeInTheDocument();
  await waitFor(() => expect(window.location.pathname).toBe('/layer'));
  expect(screen.queryByRole('link', { name: /Switch Business/ })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Users' })).toBeInTheDocument();
});

test.each(['/', '/layer', '/layer/entry', '/users'])('a user with no Layer role opening %s is told to ask the owner', async (path) => {
  as('supervisor', path);
  expect(await screen.findByText(/don't have access to the farm yet/)).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Daily entry' })).not.toBeInTheDocument();
});

test('an old Feeds address goes to the farm', async () => {
  as('admin', '/farms');
  await screen.findByRole('link', { name: 'Daily entry' });
  await waitFor(() => expect(window.location.pathname).toBe('/layer'));
});

test('a manager gets the farm without owner pages', async () => {
  as('staff', '/', { layer: 'manager' });
  expect(await screen.findByRole('link', { name: 'Daily entry' })).toBeInTheDocument();
  await waitFor(() => expect(window.location.pathname).toBe('/layer'));
  for (const name of ['Users', 'Settings', 'Day Close']) expect(screen.queryByRole('link', { name })).not.toBeInTheDocument();
});

test.each(['/users', '/layer/settings', '/layer/day-close'])('a manager opening owner page %s goes to Today', async (path) => {
  as('staff', path, { layer: 'manager' });
  await screen.findByRole('link', { name: 'Daily entry' });
  await waitFor(() => expect(window.location.pathname).toBe('/layer'));
});
