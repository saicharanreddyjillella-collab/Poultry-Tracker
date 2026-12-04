import { useState, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import ConfirmModal from '../components/ConfirmModal';
import { Chip, Panel } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { fmtDate } from '../utils/format';
import useLoader from '../utils/useLoader';

const TABS = [
  { key: 'purchase', label: 'Purchases', fetch: () => layerAPI.purchases() },
  { key: 'feed-batch', label: 'Feed Batches', fetch: () => layerAPI.feedBatches() },
  { key: 'feed-to-flock', label: 'Feed→Flock', fetch: () => layerAPI.feedToFlock() },
  { key: 'application', label: 'Applications', fetch: () => layerAPI.applications() },
  { key: 'egg-sale', label: 'Egg Sales', fetch: () => layerAPI.eggSales() },
  { key: 'bird-sale', label: 'Bird sales', fetch: () => layerAPI.birdSales() },
  { key: 'collection', label: 'Collections', fetch: () => layerAPI.collections() },
  { key: 'payment', label: 'Payments', fetch: () => layerAPI.payments() },
  { key: 'expense', label: 'Expenses', fetch: () => layerAPI.expenses() },
];

export default function LayerTransactions() {
  const { isAdmin } = useAuth();   // undoing a posted transaction is the owner's call
  const [tabKey, setTabKey] = useState('purchase');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [confirm, setConfirm] = useState({ open: false });
  const navigate = useNavigate();

  const tab = TABS.find(t => t.key === tabKey);
  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '—';

  // BUG-034: a slow answer for the previous kind must not overwrite the list for the kind now shown.
  const latest = useRef(0);
  const load = () => {
    const ticket = ++latest.current;
    setLoading(true); setError('');
    tab.fetch()
      .then(r => { if (ticket === latest.current) { setRows(r.data); setLoading(false); } })
      .catch(e => { if (ticket === latest.current) { setError(getErrorMessage(e)); setLoading(false); } });
  };
  useLoader(() => load(), [tabKey]);


  const doReverse = (id) => {
    setConfirm({
      open: true, danger: true, title: `Reverse ${tab.label.replace(/s$/, '')}`,
      message: 'This posts an equal-and-opposite entry — money, stock and flock cost are undone, and the record is kept marked reversed. Continue?',
      onConfirm: async () => {
        setConfirm({ open: false });
        try { await layerAPI.reverse(tabKey, id); load(); }
        catch (e) { setError(getErrorMessage(e)); }
      },
    });
  };

  // How many trailing columns are numbers (right-aligned).
  const RIGHT = { purchase: 3, 'feed-batch': 3, 'feed-to-flock': 3, application: 1, 'egg-sale': 1, 'bird-sale': 3, collection: 2, payment: 2, expense: 2 };
  const cols = {
    purchase: ['Date', 'Vendor', 'Kind', 'Item', 'Qty', 'Rate', 'Amount'],
    'feed-batch': ['Date', 'Feed', 'Output', 'Total', 'Cost/kg'],
    'feed-to-flock': ['Date', 'Flock', 'Feed', 'Qty', '₹/kg', 'Amount'],
    application: ['Date', 'Flock', 'Kind', 'Amount'],
    'egg-sale': ['Date', 'Trader', 'Flock', 'Trays', 'Rate', 'Amount', 'Status'],
    'bird-sale': ['Date', 'Trader', 'Flock', 'Birds', 'Kg', 'Amount'],
    collection: ['Date', 'Trader', 'Amount', 'Mode'],
    payment: ['Date', 'Vendor', 'Amount', 'Mode'],
    expense: ['Date', 'Head', 'Amount', 'Mode'],
  }[tabKey];

  // First cell is the card title on phones; the rest carry their column name as a label.
  const cells = (vals, rightFrom) => vals.map((v, i) => (i === 0
    ? <td key={i} className="cell-main"><span className="cell-title">{v}</span></td>
    : <td key={i} data-label={cols[i]} className={i >= rightFrom ? 'r num' : ''}>{v}</td>));
  const PAY_TONE = { PAID: 'ok', PARTLY: 'warn', PENDING: 'danger' };
  const renderCells = (r) => {
    const d = r.invoice
      ? <>{fmtDate(r.date)} <Link className="muted small" to={`/layer/invoices/${r.invoice}`}>{r.invoice_number}</Link></>
      : fmtDate(r.date);
    const n = cols.length - RIGHT[tabKey];
    switch (tabKey) {
      case 'purchase': return cells([d, r.vendor_name, r.kind, r.item_name || '—', fmt(r.qty), `₹${fmt(r.rate)}`, `₹${fmt(r.amount)}`], n);
      case 'feed-batch': return cells([d, r.feed_name, `${fmt(r.output_kg)} kg`, `₹${fmt(r.total_cost)}`, `₹${fmt(r.cost_per_kg)}`], n);
      case 'feed-to-flock': return cells([d, r.flock_name, r.feed_name, `${fmt(r.qty_kg)} kg`, `₹${fmt(r.cost_per_kg)}`, `₹${fmt(r.amount)}`], n);
      case 'application': return cells([d, r.flock_name, r.kind, `₹${fmt(r.amount)}`], n);
      case 'egg-sale': return [...cells([d, r.party_name, r.flock_name, fmt(r.trays), `₹${fmt(r.rate_per_tray)}`, `₹${fmt(r.amount)}`], 3),
        <td key="st" data-label="Status"><Chip tone={PAY_TONE[r.status]}>{r.status === 'PARTLY' ? 'Part paid' : r.status === 'PAID' ? 'Paid' : 'Pending'}</Chip></td>];
      case 'bird-sale': return cells([d, r.party_name, r.shed_name ? `${r.flock_name} · ${r.shed_name}` : r.flock_name, fmt(r.birds), r.weight_kg != null ? fmt(r.weight_kg) : '—', `₹${fmt(r.amount)}`], n);
      case 'collection': return cells([d, r.party_name, `₹${fmt(r.amount)}`, r.mode], n);
      case 'payment': return cells([d, r.party_name, `₹${fmt(r.amount)}`, r.mode], n);
      case 'expense': return cells([d, r.account_code, `₹${fmt(r.amount)}`, r.mode], n);
      default: return null;
    }
  };

  const canReverse = (r) => r.is_reversed !== undefined ? !r.is_reversed : true;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Transactions</h1>
          <p className="farm-meta">Everything posted to the books. A mistake is undone by reversing it — the record stays, marked reversed.</p>
        </div>
        <button className="btn btn-primary" onClick={() => navigate('/layer/new')}>+ New Entry</button>
      </div>

      <div className="filter-row">
        <span className="seg seg-wrap" role="group" aria-label="Kind">
          {TABS.map(t => (
            <button key={t.key} type="button" className={`seg-btn ${tabKey === t.key ? 'on' : ''}`} aria-pressed={tabKey === t.key} onClick={() => setTabKey(t.key)}>{t.label}</button>
          ))}
        </span>
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}

      <Panel title={tab.label} actions={!loading && <span className="muted small">{rows.length || 'none'}</span>}>
        {loading ? <p className="panel-body muted">Loading…</p> : rows.length === 0 ? (
          <p className="panel-body muted">No {tab.label.toLowerCase()} yet.</p>
        ) : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr>{cols.map((c, i) => <th key={c} className={i >= cols.length - RIGHT[tabKey] ? 'r' : ''}>{c}</th>)}<th></th></tr></thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.id} className={r.is_reversed ? 'row-reversed' : ''}>
                    {renderCells(r)}
                    <td className="cell-action">
                      {canReverse(r) && isAdmin
                        ? <button className="btn btn-secondary btn-sm btn-danger-text" onClick={() => doReverse(r.id)}>Reverse</button>
                        : r.is_reversed ? <Chip tone="danger">Reversed</Chip> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <ConfirmModal open={confirm.open} title={confirm.title} message={confirm.message} danger confirmText="Yes, reverse" onConfirm={confirm.onConfirm} onCancel={() => setConfirm({ open: false })} />
    </div>
  );
}
