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
import ChartOfAccounts from './pages/ChartOfAccounts';
import Activity from './pages/Activity';
import LayerFeedMill from './pages/LayerFeedMill';
import LayerTransactions from './pages/LayerTransactions';
import LayerMasters from './pages/LayerMasters';
import LayerReports from './pages/LayerReports';
import LayerReceivables from './pages/LayerReceivables';
import LayerInvoices from './pages/LayerInvoices';
import LayerStock from './pages/LayerStock';
import InvoiceView from './pages/InvoiceView';
import LayerDayClose from './pages/LayerDayClose';
import LayerOverheads from './pages/LayerOverheads';
import FixedAssets from './pages/FixedAssets';
import GstReports from './pages/GstReports';
import Books from './pages/Books';
import MoveMoney from './pages/MoveMoney';
import useLayerRules from './utils/useLayerRules';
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

/** Signed in, but with no role in the layer farm (the owner gives one on the Users page). */
function NoAccess() {
  const { user, logout } = useAuth();
  return (
    <div className="page empty-state">
      <h1>{brand.layerName}</h1>
      <p>{user?.username} — you don't have access to the farm yet. Ask the owner to give you access.</p>
      <button type="button" className="btn btn-secondary" onClick={logout}>Sign out</button>
    </div>
  );
}

// The farm: its owner (admin) and anyone with a Layer role (manager). Owner-only pages pass ownerOnly.
function LayerRoute({ children, ownerOnly }) {
  const { user, isAdmin, appRole } = useAuth();
  if (user && !appRole('layer')) return <Navigate to="/no-access" replace />;
  if (user && ownerOnly && !isAdmin) return <Navigate to="/layer" replace />;
  return <ProtectedRoute>{children}</ProtectedRoute>;
}

function LayerShell({ children }) {
  const { isAdmin } = useAuth();
  const rules = useLayerRules();
  const groups = [
    { label: 'Farm', links: [
      { to: '/layer', label: 'Today', icon: 'today', end: true },
      { to: '/layer/entry', label: 'Daily entry', icon: 'entry' },
      { to: '/layer/flocks', label: 'Flocks', icon: 'egg' },
      { to: '/layer/new', label: 'Sales & purchases', icon: 'plus' },
      { to: '/layer/feed', label: 'Feed Mill', icon: 'feed' },
      { to: '/layer/stock', label: 'Stock', icon: 'feed' },
    ] },
    { label: 'Accounts', links: [
      { to: '/layer/transactions', label: 'Transactions', icon: 'entry' },
      { to: '/layer/invoices', label: 'Invoices & bills', icon: 'reports' },
      { to: '/layer/receivables', label: 'Who owes what', icon: 'ledger' },
      { to: '/layer/move-money', label: 'Move money', icon: 'ledger' },
      { to: '/layer/masters', label: 'Masters', icon: 'ledger' },
      { to: '/layer/reports', label: 'Reports', icon: 'reports' },
      { to: '/layer/books', label: 'Books', icon: 'reports' },
      ...(isAdmin ? [                                   // owner only
        { to: '/layer/accounts', label: 'Chart of accounts', icon: 'ledger' },
        { to: '/layer/gst', label: 'GST', icon: 'reports' },
        ...(rules?.layer_fixed_assets ? [{ to: '/layer/assets', label: 'Fixed assets', icon: 'ledger' }] : []),
        ...(rules?.layer_overhead_rules ? [{ to: '/layer/overheads', label: 'Share overheads', icon: 'ledger' }] : []),
        { to: '/layer/day-close', label: 'Day Close', icon: 'entry' },
        { to: '/layer/activity', label: 'Activity', icon: 'reports' },
        { to: '/layer/settings', label: 'Settings', icon: 'settings' },
      ] : []),
    ] },
    { label: 'Admin', links: isAdmin ? [{ to: '/users', label: 'Users', icon: 'users' }] : [] },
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
  const { user, appRole } = useAuth();
  const path = location.pathname;
  const plain = !user || !appRole('layer') || path === '/login' || path === '/setup' || path === '/no-access';

  const routes = (
        <ErrorBoundary resetKey={location.pathname}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/setup" element={<Setup />} />
          <Route path="/no-access" element={<ProtectedRoute><NoAccess /></ProtectedRoute>} />
          <Route path="/change-password" element={<ProtectedRoute><ChangePassword /></ProtectedRoute>} />
          <Route path="/users" element={<LayerRoute ownerOnly><UserManagement app="layer" /></LayerRoute>} />
          <Route path="/" element={<LayerRoute><Navigate to="/layer" replace /></LayerRoute>} />
          <Route path="/layer" element={<LayerRoute><LayerDashboard /></LayerRoute>} />
          <Route path="/layer/flocks" element={<LayerRoute><LayerFlocks /></LayerRoute>} />
          <Route path="/layer/flocks/:id" element={<LayerRoute><LayerFlockDetail /></LayerRoute>} />
          <Route path="/layer/new" element={<LayerRoute><LayerNewEntry /></LayerRoute>} />
          <Route path="/layer/entry" element={<LayerRoute><LayerQuickEntry /></LayerRoute>} />
          <Route path="/layer/settings" element={<LayerRoute ownerOnly><LayerSettings /></LayerRoute>} />
          <Route path="/layer/accounts" element={<LayerRoute ownerOnly><ChartOfAccounts business="layer" /></LayerRoute>} />
          <Route path="/layer/activity" element={<LayerRoute ownerOnly><Activity app="layer" /></LayerRoute>} />
          <Route path="/layer/feed" element={<LayerRoute><LayerFeedMill /></LayerRoute>} />
          <Route path="/layer/transactions" element={<LayerRoute><LayerTransactions /></LayerRoute>} />
          <Route path="/layer/masters" element={<LayerRoute><LayerMasters /></LayerRoute>} />
          <Route path="/layer/reports" element={<LayerRoute><LayerReports /></LayerRoute>} />
          <Route path="/layer/receivables" element={<LayerRoute><LayerReceivables /></LayerRoute>} />
          <Route path="/layer/invoices" element={<LayerRoute><LayerInvoices /></LayerRoute>} />
          <Route path="/layer/stock" element={<LayerRoute><LayerStock /></LayerRoute>} />
          <Route path="/layer/invoices/:id" element={<LayerRoute><InvoiceView /></LayerRoute>} />
          <Route path="/layer/move-money" element={<LayerRoute><MoveMoney business="layer" /></LayerRoute>} />
          <Route path="/layer/assets" element={<LayerRoute ownerOnly><FixedAssets business="layer" /></LayerRoute>} />
          <Route path="/layer/books" element={<LayerRoute><Books business="layer" invoiceBase="/layer" /></LayerRoute>} />
          <Route path="/layer/gst" element={<LayerRoute ownerOnly><GstReports business="layer" /></LayerRoute>} />
          <Route path="/layer/overheads" element={<LayerRoute ownerOnly><LayerOverheads /></LayerRoute>} />
          <Route path="/layer/day-close" element={<LayerRoute ownerOnly><LayerDayClose /></LayerRoute>} />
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
