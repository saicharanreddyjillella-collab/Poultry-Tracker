import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import ErrorBoundary from './components/ErrorBoundary';
import Login from './pages/Login';
import Setup from './pages/Setup';
import UserManagement from './pages/UserManagement';
import ChangePassword from './pages/ChangePassword';
import LayerDashboard from './pages/LayerDashboard';
import LayerFlocks from './pages/LayerFlocks';
import LayerFlockDetail from './pages/LayerFlockDetail';
import LayerNewEntry from './pages/LayerNewEntry';
import LayerQuickEntry from './pages/LayerQuickEntry';
import LayerSettings from './pages/LayerSettings';
import LayerFeedMill from './pages/LayerFeedMill';
import LayerTransactions from './pages/LayerTransactions';
import LayerMasters from './pages/LayerMasters';
import LayerReports from './pages/LayerReports';
import LayerDayClose from './pages/LayerDayClose';
import './App.css';
import './styles/print.css';
import './styles/bill.css';
import './styles/components.css';
import './styles/business.css';
import './styles/theme.css';
import AppShell from './components/AppShell';
import brand from './config/brand';

// Layer Farm build (release/layer): this app is the layer farm only. Other businesses live on main.

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="loading">Loading...</div>;
  if (!user) return <Navigate to="/login" replace />;
  // Password set by an admin → must choose their own before anything else.
  if (user.must_change_password && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />;
  }
  return children;
}

/** Signed in, but not an admin: the layer farm is admin-only for now. */
function NoAccess() {
  const { user, logout } = useAuth();
  return (
    <div className="page empty-state">
      <h1>{brand.layerName}</h1>
      <p>{user?.username} — this app is for the farm's admin. Ask the admin for access.</p>
      <button type="button" className="btn btn-secondary" onClick={logout}>Sign out</button>
    </div>
  );
}

function AdminRoute({ children }) {
  const { user, isAdmin } = useAuth();
  if (user && !isAdmin) return <Navigate to="/no-access" replace />;
  return <ProtectedRoute>{children}</ProtectedRoute>;
}

function LayerShell({ children }) {
  const groups = [
    { label: 'Farm', links: [
      { to: '/layer', label: 'Today', icon: 'today', end: true },
      { to: '/layer/entry', label: 'Daily entry', icon: 'entry' },
      { to: '/layer/flocks', label: 'Flocks', icon: 'egg' },
      { to: '/layer/new', label: 'Sales & purchases', icon: 'plus' },
      { to: '/layer/feed', label: 'Feed Mill', icon: 'feed' },
    ] },
    { label: 'Accounts', links: [
      { to: '/layer/transactions', label: 'Transactions', icon: 'entry' },
      { to: '/layer/masters', label: 'Masters', icon: 'ledger' },
      { to: '/layer/reports', label: 'Reports', icon: 'reports' },
      { to: '/layer/day-close', label: 'Day Close', icon: 'entry' },
      { to: '/layer/settings', label: 'Settings', icon: 'settings' },
    ] },
    { label: 'Admin', links: [
      { to: '/users', label: 'Users', icon: 'users' },
    ] },
  ];
  // Phones: today, flocks, the daily entry in the middle, and sales/purchases.
  const bottom = [
    { to: '/layer', label: 'Today', icon: 'today', end: true },
    { to: '/layer/flocks', label: 'Flocks', icon: 'egg' },
    { to: '/layer/entry', label: 'Entry', icon: 'plus', primary: true },
    { to: '/layer/new', label: 'Sales', icon: 'entry' },
  ];
  return <AppShell brandName={brand.layerName} logo={brand.layerLogo} home="/layer" groups={groups} bottomNav={bottom} showSettings={false}>{children}</AppShell>;
}

function AppRoutes() {
  const location = useLocation();
  const { user, isAdmin } = useAuth();
  const path = location.pathname;
  const plain = !user || !isAdmin || path === '/login' || path === '/setup' || path === '/no-access';

  const routes = (
        <ErrorBoundary resetKey={location.pathname}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/setup" element={<Setup />} />
          <Route path="/no-access" element={<ProtectedRoute><NoAccess /></ProtectedRoute>} />
          <Route path="/change-password" element={<ProtectedRoute><ChangePassword /></ProtectedRoute>} />
          <Route path="/users" element={<AdminRoute><UserManagement /></AdminRoute>} />
          <Route path="/" element={<AdminRoute><Navigate to="/layer" replace /></AdminRoute>} />
          <Route path="/layer" element={<AdminRoute><LayerDashboard /></AdminRoute>} />
          <Route path="/layer/flocks" element={<AdminRoute><LayerFlocks /></AdminRoute>} />
          <Route path="/layer/flocks/:id" element={<AdminRoute><LayerFlockDetail /></AdminRoute>} />
          <Route path="/layer/new" element={<AdminRoute><LayerNewEntry /></AdminRoute>} />
          <Route path="/layer/entry" element={<AdminRoute><LayerQuickEntry /></AdminRoute>} />
          <Route path="/layer/settings" element={<AdminRoute><LayerSettings /></AdminRoute>} />
          <Route path="/layer/feed" element={<AdminRoute><LayerFeedMill /></AdminRoute>} />
          <Route path="/layer/transactions" element={<AdminRoute><LayerTransactions /></AdminRoute>} />
          <Route path="/layer/masters" element={<AdminRoute><LayerMasters /></AdminRoute>} />
          <Route path="/layer/reports" element={<AdminRoute><LayerReports /></AdminRoute>} />
          <Route path="/layer/day-close" element={<AdminRoute><LayerDayClose /></AdminRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </ErrorBoundary>
  );

  if (plain) return <main className="main-content main-plain">{routes}</main>;
  return <LayerShell>{routes}</LayerShell>;
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
