import axios from 'axios';

// Extract readable error message from API error
export function getErrorMessage(err) {
  const data = err.response?.data;
  if (!data) return 'Something went wrong. Please try again.';
  if (typeof data === 'string') return data;
  if (data.error) return data.error;
  if (data.detail) return data.detail;
  // DRF field errors: {field: ["message"]} or {field: "message"}
  const messages = [];
  for (const val of Object.values(data)) {
    const msg = Array.isArray(val) ? val.join(', ') : String(val);
    messages.push(msg);
  }
  return messages.join(' ') || 'Something went wrong.';
}

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

const API = axios.create({ baseURL: API_BASE });

// Add auth token to every request
API.interceptors.request.use(config => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// ── E15: silent token refresh ───────────────────────────────────────────────
// Access tokens are short-lived (30 min). On a 401 we swap the refresh token
// for a new pair and replay the request, so users are only signed out when
// the refresh token itself is dead (7 days idle, logout, password change).
//  * single-flight: concurrent 401s share one refresh call
//  * cross-tab: a Web Lock serialises refreshes between tabs; refresh tokens
//    rotate (old one is revoked), so a second tab must reuse the new pair
//    instead of replaying the old token
//  * auth endpoints and already-retried requests never trigger a refresh

const NO_REFRESH = ['/auth/login/', '/auth/token/refresh/', '/auth/logout/', '/auth/setup/'];
let refreshInFlight = null;

function clearSession() {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('user');
}

export function sessionExpired() {
  clearSession();
  if (window.location.pathname !== '/login') {
    window.location.href = '/login?expired=1';
  }
}

async function doRefresh(failedAccess) {
  // Another tab may already have refreshed while we waited for the lock.
  const current = localStorage.getItem('access_token');
  if (current && current !== failedAccess) return current;

  const refresh = localStorage.getItem('refresh_token');
  if (!refresh) throw new Error('no refresh token');
  // Bare axios: must not go through this interceptor.
  const res = await axios.post(`${API_BASE}/auth/token/refresh/`, { refresh });
  localStorage.setItem('access_token', res.data.access);
  if (res.data.refresh) localStorage.setItem('refresh_token', res.data.refresh);
  return res.data.access;
}

export function refreshAccessToken(failedAccess) {
  if (!refreshInFlight) {
    const run = () => doRefresh(failedAccess);
    const locked = typeof navigator !== 'undefined' && navigator.locks?.request
      ? navigator.locks.request('poultrytrack-token-refresh', run)
      : run();
    refreshInFlight = Promise.resolve(locked).finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

API.interceptors.response.use(
  res => res,
  async err => {
    const original = err.config;
    const status = err.response?.status;
    const url = original?.url || '';
    if (status !== 401 || !original || original._retried || NO_REFRESH.some(p => url.includes(p))) {
      if (status === 401 && original?._retried) sessionExpired();
      return Promise.reject(err);
    }
    original._retried = true;
    const failedAccess = (original.headers?.Authorization || '').replace(/^Bearer /, '') || null;
    try {
      const access = await refreshAccessToken(failedAccess);
      original.headers = { ...(original.headers || {}), Authorization: `Bearer ${access}` };
      return API(original);
    } catch {
      sessionExpired();
      return Promise.reject(err);
    }
  }
);

export { API };

export const authAPI = {
  checkSetup: () => API.get('/auth/check-setup/'),
  setup: (data) => API.post('/auth/setup/', data),
  login: (username, password) => API.post('/auth/login/', { username, password }),
  logout: (refresh) => API.post('/auth/logout/', { refresh }),
  me: () => API.get('/auth/me/'),
  changePassword: (current_password, new_password) => API.post('/auth/change-password/', { current_password, new_password }),
  listUsers: () => API.get('/auth/users/'),
  createUser: (data) => API.post('/auth/users/', data),
  updateUser: (id, data) => API.put(`/auth/users/${id}/`, data),
  deleteUser: (id) => API.delete(`/auth/users/${id}/`),
  listRegions: () => API.get('/auth/regions/'),
};

export const farmAPI = {
  list: () => API.get('/farms/'),
  create: (data) => API.post('/farms/', data),
  get: (id) => API.get(`/farms/${id}/`),
  update: (id, data) => API.put(`/farms/${id}/`, data),
  delete: (id) => API.delete(`/farms/${id}/`),
  cumulative: (id) => API.get(`/farms/${id}/cumulative/`),
  performanceHistory: (id) => API.get(`/farms/${id}/performance-history/`),
};

// E14 — admin Recycle Bin
export const trashAPI = {
  list: () => API.get('/trash/'),
  restore: (batch) => API.post(`/trash/${batch}/restore/`),
};

export const documentAPI = {
  list: (params) => API.get('/documents/', { params }),
  upload: (formData) => API.post('/documents/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  delete: (id) => API.delete(`/documents/${id}/`),
};

export const flockAPI = {
  list: () => API.get('/flocks/'),
  create: (data) => API.post('/flocks/', data),
  get: (id) => API.get(`/flocks/${id}/`),
  update: (id, data) => API.put(`/flocks/${id}/`, data),
  cumulative: (id) => API.get(`/flocks/${id}/cumulative/`),
};

export const dailyEntryAPI = {
  list: (flockId) => API.get(`/daily-entries/?flock=${flockId}`),
  create: (data) => API.post('/daily-entries/', data),
  update: (id, data) => API.put(`/daily-entries/${id}/`, data),
  delete: (id, data) => API.delete(`/daily-entries/${id}/`, data ? { data } : undefined),
};

export const saleAPI = {
  list: (flockId) => API.get(`/sales/?flock=${flockId}`),
  create: (data) => API.post('/sales/', data),
  update: (id, data) => API.put(`/sales/${id}/`, data),
  delete: (id, data) => API.delete(`/sales/${id}/`, data ? { data } : undefined),
};

export const feedRateAPI = {
  list: () => API.get('/feed-rates/'),
  create: (data) => API.post('/feed-rates/', data),
  update: (id, data) => API.put(`/feed-rates/${id}/`, data),
  delete: (id) => API.delete(`/feed-rates/${id}/`),
};

export const feedOrderAPI = {
  list: (params) => API.get('/feed-orders/', { params }),
  create: (data) => API.post('/feed-orders/', data),
  markSent: (id) => API.post(`/feed-orders/${id}/mark-sent/`),
  markDelivered: (id) => API.post(`/feed-orders/${id}/mark-delivered/`),
  cancel: (id) => API.post(`/feed-orders/${id}/cancel/`),
};

export const feedTransferAPI = {
  list: (farmId) => API.get(`/feed-transfers/${farmId ? `?farm=${farmId}` : ''}`),
  create: (data) => API.post('/feed-transfers/', data),
};

export const feedStockAPI = {
  list: (farmId) => API.get(`/feed-stock/${farmId ? `?farm=${farmId}` : ''}`),
};

export const medicationAPI = {
  list: (flockId) => API.get(`/medications/?flock=${flockId}`),
  create: (data) => API.post('/medications/', data),
};

export const changeRequestAPI = {
  list: (params) => API.get('/change-requests/', { params }),
  approve: (id, note) => API.post(`/change-requests/${id}/approve/`, { note }),
  reject: (id, note) => API.post(`/change-requests/${id}/reject/`, { note }),
};

export const feedTypeAPI = {
  list: () => API.get('/feed-types/'),
  create: (data) => API.post('/feed-types/', data),
  update: (id, data) => API.patch(`/feed-types/${id}/`, data),
  remove: (id) => API.delete(`/feed-types/${id}/`),
};

export const rulesAPI = {
  list: (app) => API.get('/settings/rules/', { params: app ? { app } : undefined }),
  save: (values, app) => API.put('/settings/rules/', values, { params: app ? { app } : undefined }),
};

export const dashboardAPI = {
  get: (scope) => API.get('/dashboard/', { params: scope ? { scope } : {} }),
};

export const reportAPI = {
  // scope: 'mine' (a supervisor's regions — their default) or 'all'
  monthly: (year, month, scope) => API.get('/reports/monthly/', { params: { year, month, ...(scope ? { scope } : {}) } }),
  region: (region, scope) => API.get('/reports/region/', { params: { ...(region ? { region } : {}), ...(scope ? { scope } : {}) } }),
  tillDate: (scope) => API.get('/reports/till-date/', { params: scope ? { scope } : {} }),
  feedForecast: (weeks) => API.get(`/reports/feed-forecast/${weeks ? `?weeks=${weeks}` : ''}`),
  ownerDashboard: (periodDays) => API.get(`/reports/owner-dashboard/${periodDays ? `?period_days=${periodDays}` : ''}`),
  breakEven: (finishAge) => API.get(`/reports/break-even/${finishAge ? `?finish_age=${finishAge}` : ''}`),
};

export const rateCardAPI = {
  list: () => API.get('/rate-cards/'),
  create: (data) => API.post('/rate-cards/', data),
  update: (id, data) => API.patch(`/rate-cards/${id}/`, data),
  remove: (id) => API.delete(`/rate-cards/${id}/`),
  makeDefault: (id) => API.post(`/rate-cards/${id}/make-default/`),
};

export const billAPI = {
  approve: (flockId, note) => API.post(`/flocks/${flockId}/bill/approve/`, { note }),
  addPayment: (flockId, data) => API.post(`/flocks/${flockId}/bill/payments/`, data),
  deletePayment: (paymentId) => API.delete(`/bill-payments/${paymentId}/`),
  list: (params) => API.get('/bills/', { params }),
  config: () => API.get('/bill-config/'),
  updateConfig: (data) => API.put('/bill-config/', data),
  closeAndBill: (flockId, flags) => API.post(`/flocks/${flockId}/close-and-bill/`, flags || {}),
  preview: (flockId, body) => API.post(`/flocks/${flockId}/bill-preview/`, body || {}),
  get: (flockId) => API.get(`/flocks/${flockId}/bill/`),
  reopen: (flockId, reason) => API.post(`/flocks/${flockId}/reopen-bill/`, { reason }),
  history: (flockId) => API.get(`/flocks/${flockId}/bill-history/`),
};

// ─── Accounting core ───
export const accountingAPI = {
  businesses: (params) => API.get('/accounting/businesses/', { params }),
  updateBusiness: (code, data) => API.patch(`/accounting/businesses/${code}/`, data),
  accounts: (params) => API.get('/accounting/accounts/', { params }),
  updateAccount: (id, data) => API.patch(`/accounting/accounts/${id}/`, data),
  groups: (params) => API.get('/accounting/groups/', { params }),
  createGroup: (data) => API.post('/accounting/groups/', data),
  updateGroup: (id, data) => API.patch(`/accounting/groups/${id}/`, data),
  deleteGroup: (id) => API.delete(`/accounting/groups/${id}/`),
  parties: (params) => API.get('/accounting/parties/', { params }),
  createParty: (data) => API.post('/accounting/parties/', data),
  updateParty: (id, data) => API.put(`/accounting/parties/${id}/`, data),
  partyStatement: (id, params) => API.get(`/accounting/reports/party/${id}/`, { params }),
  accountStatement: (id, params) => API.get(`/accounting/reports/account/${id}/`, { params }),
  trialBalance: (params) => API.get('/accounting/reports/trial-balance/', { params }),
  pnl: (params) => API.get('/accounting/reports/pnl/', { params }),
  cashBook: (params) => API.get('/accounting/reports/cash-book/', { params }),
  balanceSheet: (params) => API.get('/accounting/reports/balance-sheet/', { params }),
  outstanding: (params) => API.get('/accounting/reports/outstanding/', { params }),
  ageing: (params) => API.get('/accounting/reports/ageing/', { params }),
  openItems: (id, side = 'receivable') => API.get(`/accounting/parties/${id}/open-items/`, { params: { side } }),
  sendStatement: (id, reminder = false) => API.post(`/accounting/parties/${id}/statement/`, { reminder }),
  patchParty: (id, data) => API.patch(`/accounting/parties/${id}/`, data),
  costCentres: (params) => API.get('/accounting/cost-centres/', { params }),
  createCostCentre: (data) => API.post('/accounting/cost-centres/', data),
  updateCostCentre: (id, data) => API.patch(`/accounting/cost-centres/${id}/`, data),
  costCentreReport: (params) => API.get('/accounting/reports/cost-centres/', { params }),
  vouchers: (params) => API.get('/accounting/vouchers/', { params }),
  cashBankLedgers: (params) => API.get('/accounting/cash-bank-ledgers/', { params }),
  moveMoney: (data) => API.post('/accounting/contra/', data),
  fixedAssets: (params) => API.get('/accounting/fixed-assets/', { params }),
  fixedAssetOptions: (params) => API.get('/accounting/fixed-assets/options/', { params }),
  createFixedAsset: (data) => API.post('/accounting/fixed-assets/', data),
  updateFixedAsset: (id, data) => API.patch(`/accounting/fixed-assets/${id}/`, data),
  deleteFixedAsset: (id) => API.delete(`/accounting/fixed-assets/${id}/`),
  previewAssetSale: (id, data) => API.post(`/accounting/fixed-assets/${id}/sell-preview/`, data),
  sellFixedAsset: (id, data) => API.post(`/accounting/fixed-assets/${id}/sell/`, data),
  undoAssetSale: (id) => API.post(`/accounting/fixed-assets/${id}/undo-sale/`),
  gstSetoffPreview: (params) => API.get('/accounting/gst/setoff/preview/', { params }),
  gstSetoffRun: (data) => API.post('/accounting/gst/setoff/run/', data),
  gstSetoffs: (params) => API.get('/accounting/gst/setoffs/', { params }),
  gstSetoffUndo: (id) => API.post(`/accounting/gst/setoffs/${id}/undo/`),
  gstPayable: (params) => API.get('/accounting/gst/payable/', { params }),
  gstPay: (data) => API.post('/accounting/gst/pay/', data),
  depreciationPreview: (params) => API.get('/accounting/depreciation/preview/', { params }),
  runDepreciation: (data) => API.post('/accounting/depreciation/run/', data),
  depreciationRuns: (params) => API.get('/accounting/depreciation/runs/', { params }),
  undoDepreciation: (id) => API.post(`/accounting/depreciation/runs/${id}/undo/`),
  bookLock: (params) => API.get('/accounting/book-lock/', { params }),
  setBookLock: (data) => API.post('/accounting/book-lock/', data),
};

// ─── Invoices and bills (shared core) ───
export const invoicingAPI = {
  list: (params) => API.get('/invoicing/invoices/', { params }),
  get: (id) => API.get(`/invoicing/invoices/${id}/`),
  create: (data) => API.post('/invoicing/invoices/', data),
  note: (data) => API.post('/invoicing/invoices/note/', data),
  send: (id) => API.post(`/invoicing/invoices/${id}/send/`),
  cancel: (id) => API.post(`/invoicing/invoices/${id}/cancel/`),
  gstPurchases: (params) => API.get('/invoicing/reports/gst-purchases/', { params }),
  gstr1: (params) => API.get('/invoicing/reports/gstr1/', { params }),
  gstr3b: (params) => API.get('/invoicing/reports/gstr3b/', { params }),
  gstDownload: (which, params) => API.get(`/invoicing/reports/${which}/`, { params: { ...params, download: 'xlsx' }, responseType: 'blob' }),
};

// ─── Books: the core reports with drill-down ───
export const booksAPI = {
  report: (name, params) => API.get(`/accounting/books/${name}/`, { params }),
  ledger: (id, params) => API.get(`/accounting/books/ledger/${id}/`, { params }),
  voucher: (id, params) => API.get(`/accounting/books/voucher/${id}/`, { params }),
  stock: (params) => API.get('/inventory/stock-value/', { params }),
  download: (url, params) => API.get(url, { params: { ...params, download: 'xlsx' }, responseType: 'blob' }),
};

// ─── Inventory ───
export const inventoryAPI = {
  units: () => API.get('/inventory/units/'),
  createUnit: (data) => API.post('/inventory/units/', data),
  items: (params) => API.get('/inventory/items/', { params }),
  createItem: (data) => API.post('/inventory/items/', data),
  updateItem: (id, data) => API.put(`/inventory/items/${id}/`, data),
  stockOnHand: (params) => API.get('/inventory/stock-on-hand/', { params }),
  stockValue: (params) => API.get('/inventory/stock-value/', { params }),
  counts: (params) => API.get('/inventory/counts/', { params }),
  postCount: (data) => API.post('/inventory/counts/', data),
  patchItem: (id, data) => API.patch(`/inventory/items/${id}/`, data),
  stockGroups: (params) => API.get('/inventory/stock-groups/', { params }),
  createStockGroup: (data) => API.post('/inventory/stock-groups/', data),
};

// ─── Chicken Center ───
export const chickenAPI = {
  sales: (params) => API.get('/chicken/sales/', { params }),
  createSale: (data) => API.post('/chicken/sales/', data),
  purchases: () => API.get('/chicken/purchases/'),
  createPurchase: (data) => API.post('/chicken/purchases/', data),
  collections: () => API.get('/chicken/collections/'),
  createCollection: (data) => API.post('/chicken/collections/', data),
  payments: () => API.get('/chicken/payments/'),
  createPayment: (data) => API.post('/chicken/payments/', data),
  expenses: () => API.get('/chicken/expenses/'),
  createExpense: (data) => API.post('/chicken/expenses/', data),
  shrinkage: () => API.get('/chicken/shrinkage/'),
  createShrinkage: (data) => API.post('/chicken/shrinkage/', data),
  reverse: (kind, id) => API.post(`/chicken/reverse/${kind}/${id}/`),
  pendingBills: (params) => API.get('/chicken/pending-bills/', { params }),
  ageing: () => API.get('/chicken/ageing/'),
  sale: (id) => API.get(`/chicken/sales/${id}/`),
  openingParty: (data) => API.post('/chicken/opening/party/', data),
  openingCash: (data) => API.post('/chicken/opening/cash/', data),
  daybook: (params) => API.get('/chicken/daybook/', { params }),
  salesSummary: (params) => API.get('/chicken/sales-summary/', { params }),
  exportUrl: (kind, params) => {
    const q = params ? '?' + new URLSearchParams(params).toString() : '';
    return `${import.meta.env.VITE_API_URL || '/api'}/chicken/export/${kind}/${q}`;
  },
};

// Authenticated file download (blob) — reused by report export buttons.
export async function downloadFile(url, filename) {
  const token = localStorage.getItem('access_token');
  const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  if (!res.ok) throw new Error('Export failed');
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = window.URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  window.URL.revokeObjectURL(a.href);
}

// ─── Layer Farm ───
export const layerAPI = {
  farms: () => API.get('/layer/farms/'),
  createFarm: (data) => API.post('/layer/farms/', data),
  flocks: (params) => API.get('/layer/flocks/', { params }),
  createFlock: (data) => API.post('/layer/flocks/', data),
  flockSummary: (id) => API.get(`/layer/flocks/${id}/summary/`),
  flockCosts: (id) => API.get(`/layer/flocks/${id}/costs/`),
  flockProduction: (id, shed) => API.get(`/layer/flocks/${id}/production/`, { params: shed ? { shed } : undefined }),
  flock: (id) => API.get(`/layer/flocks/${id}/`),
  sheds: () => API.get('/layer/sheds/'),
  createShed: (data) => API.post('/layer/sheds/', data),
  updateShed: (id, data) => API.patch(`/layer/sheds/${id}/`, data),
  removeShed: (id) => API.delete(`/layer/sheds/${id}/`),
  eggGrades: () => API.get('/layer/egg-grades/'),
  createEggGrade: (data) => API.post('/layer/egg-grades/', data),
  updateEggGrade: (id, data) => API.patch(`/layer/egg-grades/${id}/`, data),
  removeEggGrade: (id) => API.delete(`/layer/egg-grades/${id}/`),
  shedTransfers: (flock) => API.get('/layer/shed-transfers/', { params: { flock } }),
  moveBirds: (data) => API.post('/layer/shed-transfers/', data),
  feedStock: () => API.get('/layer/feed-stock/'),
  dashboard: () => API.get('/layer/dashboard/'),
  dailyEntries: (params) => API.get('/layer/daily-entries/', { params }),
  createDailyEntry: (data) => API.post('/layer/daily-entries/', data),
  updateDailyEntry: (id, data) => API.patch(`/layer/daily-entries/${id}/`, data),
  deleteDailyEntry: (id, data) => API.delete(`/layer/daily-entries/${id}/`, { data }),
  purchases: () => API.get('/layer/purchases/'),
  createPurchase: (data) => API.post('/layer/purchases/', data),
  feedBatches: () => API.get('/layer/feed-batches/'),
  createFeedBatch: (data) => API.post('/layer/feed-batches/', data),
  feedToFlock: () => API.get('/layer/feed-to-flock/'),
  sendFeedToFlock: (data) => API.post('/layer/feed-to-flock/', data),
  applications: () => API.get('/layer/applications/'),
  createApplication: (data) => API.post('/layer/applications/', data),
  eggSales: (params) => API.get('/layer/egg-sales/', { params }),
  createEggSale: (data) => API.post('/layer/egg-sales/', data),
  birdSales: (params) => API.get('/layer/bird-sales/', { params }),
  createBirdSale: (data) => API.post('/layer/bird-sales/', data),
  flockReport: (id, params) => API.get(`/layer/flocks/${id}/report/`, { params }),
  flockReportEntries: (id, params) => API.get(`/layer/flocks/${id}/report/entries/`, { params }),
  overheadRules: () => API.get('/layer/overhead-rules/'),
  createOverheadRule: (data) => API.post('/layer/overhead-rules/', data),
  updateOverheadRule: (id, data) => API.patch(`/layer/overhead-rules/${id}/`, data),
  deleteOverheadRule: (id) => API.delete(`/layer/overhead-rules/${id}/`),
  overheadHeads: () => API.get('/layer/overhead/heads/'),
  overheadPreview: (month) => API.get('/layer/overhead/preview/', { params: { month } }),
  runOverheads: (month) => API.post('/layer/overhead/run/', { month }),
  overheadRuns: () => API.get('/layer/overhead/runs/'),
  farmReport: (params) => API.get('/layer/report/farm/', { params }),
  farmReportEntries: (params) => API.get('/layer/report/farm/entries/', { params }),
  closeFlock: (id, data) => API.post(`/layer/flocks/${id}/close/`, data || {}),
  reopenFlock: (id) => API.post(`/layer/flocks/${id}/reopen/`),
  collections: () => API.get('/layer/collections/'),
  createCollection: (data) => API.post('/layer/collections/', data),
  payments: () => API.get('/layer/payments/'),
  createPayment: (data) => API.post('/layer/payments/', data),
  expenses: () => API.get('/layer/expenses/'),
  createExpense: (data) => API.post('/layer/expenses/', data),
  reverse: (kind, id) => API.post(`/layer/reverse/${kind}/${id}/`),
  openingParty: (data) => API.post('/layer/opening/party/', data),
  openingCash: (data) => API.post('/layer/opening/cash/', data),
};

export default API;

// ─── Insights: feed audit, heat stress, hatcheries, lift planner ───
export const feedCountAPI = {
  list: (flockId) => API.get(`/feed-counts/?flock=${flockId}`),
  create: (data) => API.post('/feed-counts/', data),
  remove: (id) => API.delete(`/feed-counts/${id}/`),
};

export const insightsAPI = {
  feedAudit: (region) => API.get(`/reports/feed-audit/${region ? `?region=${encodeURIComponent(region)}` : ''}`),
  heatStress: (scope) => API.get('/reports/heat-stress/', { params: scope ? { scope } : {} }),
  hatcheries: (days) => API.get(`/reports/hatcheries/${days ? `?days=${days}` : ''}`),
  liftPlanner: (trend = true) => API.get(`/reports/lift-planner/${trend ? '' : '?trend=0'}`),
  growerRanking: (params = {}) => API.get('/reports/grower-ranking/', { params }),
};

export const marketRateAPI = {
  list: () => API.get('/market-rates/'),
  save: (data) => API.post('/market-rates/', data),
};

export const hatcheryAPI = {
  list: () => API.get('/hatcheries/'),
  create: (data) => API.post('/hatcheries/', data),
  update: (id, data) => API.patch(`/hatcheries/${id}/`, data),
  remove: (id) => API.delete(`/hatcheries/${id}/`),
};

/** Change only the chick-quality fields of a flock (hatchery, dead on arrival, chick weight). */
export const chickQualityAPI = {
  save: (flockId, data) => API.patch(`/flocks/${flockId}/`, data),
};

export const regionLocationAPI = {
  list: () => API.get('/region-locations/'),
  save: (region, latitude, longitude) => API.post('/region-locations/', { region, latitude, longitude }),
};

// ─── Settings → Features (switch optional features on/off) ───
export const featureAPI = {
  states: () => API.get('/features/'),
  list: () => API.get('/settings/features/'),
  set: (key, enabled) => API.patch(`/settings/features/${key}/`, { enabled }),
  health: () => API.get('/settings/health/'),
};

// ─── Shared audit trail (owner only): who created, changed, deleted or reversed what ───
export const auditAPI = {
  list: (params) => API.get('/audit-log/', { params }),
};
