// Layer Farm build: admins land on the farm; anyone else gets a plain "ask the admin" page.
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

const as = (role, path) => {
  me.current = { id: 1, username: role, role, first_name: role, assigned_farm_ids: [], must_change_password: false };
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

test.each(['/', '/layer', '/layer/entry', '/users'])('supervisor opening %s is told to ask the admin', async (path) => {
  as('supervisor', path);
  expect(await screen.findByText(/this app is for the farm's admin/)).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Daily entry' })).not.toBeInTheDocument();
});

test('an old Feeds address goes to the farm', async () => {
  as('admin', '/farms');
  await screen.findByRole('link', { name: 'Daily entry' });
  await waitFor(() => expect(window.location.pathname).toBe('/layer'));
});
