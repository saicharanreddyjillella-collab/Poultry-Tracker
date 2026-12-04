import { useState } from 'react';
import { ReportSkeleton } from '../components/Skeletons';
import { feedOrderAPI, feedStockAPI, feedRateAPI, feedTransferAPI, farmAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { todayISO } from '../utils/dates';
import FeedBadge from '../components/FeedBadge';
import { Chip, Panel } from '../components/ui';
import { fmtDate } from '../utils/format';

const ORDER_TONE = { pending: 'warn', sent: 'info', delivered: 'ok', cancelled: undefined };
import useFeedTypes from '../utils/useFeedTypes';
import useLoader from '../utils/useLoader';

export default function FeedStock() {
  const { isAdmin, isPlant } = useAuth();
  const feedTypes = useFeedTypes();
  const firstFeed = feedTypes.active[0]?.key || '';
  const lastFeed = feedTypes.active[feedTypes.active.length - 1]?.key || '';
  const feedOptions = () => feedTypes.active.map(t => <option key={t.key} value={t.key}>{t.code}{t.name ? ` (${t.name})` : ''}</option>);
  const [stock, setStock] = useState([]);
  const [orders, setOrders] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [farms, setFarms] = useState([]);
  const [feedRates, setFeedRates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showOrderForm, setShowOrderForm] = useState(false);
  const [showRateForm, setShowRateForm] = useState(false);
  const [showTransferForm, setShowTransferForm] = useState(false);
  const [orderForm, setOrderForm] = useState({ farm: '', flock: '', feed_type: '', quantity_bags: '', notes: '' });
  const [rateForm, setRateForm] = useState({ week_start_date: todayISO(), feed_type: '', rate_per_kg: '', notes: '' });
  const [transferForm, setTransferForm] = useState({ from_farm: '', to_farm: '', feed_type: '', quantity_bags: '', date: todayISO(), notes: '' });
  const [filter, setFilter] = useState('all');
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const [stockRes, ordersRes, farmsRes, ratesRes, transfersRes] = await Promise.all([
        feedStockAPI.list(),
        feedOrderAPI.list({ status: filter !== 'all' ? filter : undefined }),
        farmAPI.list(),
        (isAdmin || isPlant) ? feedRateAPI.list() : Promise.resolve({ data: [] }),   // prices: admin + mill
        feedTransferAPI.list(),
      ]);
      setStock(stockRes.data);
      setOrders(ordersRes.data);
      setFarms(farmsRes.data);
      setFeedRates(ratesRes.data);
      setTransfers(transfersRes.data);
    } catch { /* a failed list leaves the page empty; the next load tries again */ }
    setLoading(false);
  };

  useLoader(() => load(), [filter]);

  const handleOrder = async (e) => {
    e.preventDefault(); setError('');
    try {
      await feedOrderAPI.create({
        farm: parseInt(orderForm.farm),
        flock: orderForm.flock ? parseInt(orderForm.flock) : null,
        feed_type: orderForm.feed_type || firstFeed,
        quantity_bags: parseInt(orderForm.quantity_bags),
        notes: orderForm.notes,
      });
      setShowOrderForm(false);
      setOrderForm({ farm: '', flock: '', feed_type: '', quantity_bags: '', notes: '' });
      load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const handleRate = async (e) => {
    e.preventDefault(); setError('');
    try {
      await feedRateAPI.create(rateForm);
      setShowRateForm(false);
      setRateForm({ week_start_date: todayISO(), feed_type: '', rate_per_kg: '', notes: '' });
      load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const handleTransfer = async (e) => {
    e.preventDefault(); setError('');
    try {
      await feedTransferAPI.create({
        from_farm: parseInt(transferForm.from_farm),
        to_farm: parseInt(transferForm.to_farm),
        feed_type: transferForm.feed_type || lastFeed,
        quantity_bags: parseInt(transferForm.quantity_bags),
        date: transferForm.date,
        notes: transferForm.notes,
      });
      setShowTransferForm(false);
      setTransferForm({ from_farm: '', to_farm: '', feed_type: '', quantity_bags: '', date: todayISO(), notes: '' });
      load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const handleAction = async (orderId, action) => {
    try {
      if (action === 'sent') await feedOrderAPI.markSent(orderId);
      else if (action === 'delivered') await feedOrderAPI.markDelivered(orderId);
      else if (action === 'cancel') await feedOrderAPI.cancel(orderId);
      load();
    } catch (err) { alert(getErrorMessage(err)); }
  };

  const fmtDec = (n) => Number(n).toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

  // Get latest rate per type
  const latestRates = {};
  feedRates.forEach(r => { if (!latestRates[r.feed_type]) latestRates[r.feed_type] = r; });
  // columns: active types + any retired type a farm still holds
  const stockTypes = feedTypes.types.filter(t => t.active || stock.some(st => st.stock[t.key]));

  if (loading) return <ReportSkeleton />;

  return (
    <div className="page">
      <div className="page-header">
        <h1>Feed Stock & Orders</h1>
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          {isAdmin && <button className="btn btn-secondary" onClick={() => { setShowRateForm(!showRateForm); setShowOrderForm(false); setShowTransferForm(false); }}>Update Rate</button>}
          {!isPlant && <button className="btn btn-secondary" onClick={() => { setShowTransferForm(!showTransferForm); setShowOrderForm(false); setShowRateForm(false); }}>Transfer Feed</button>}
          {!isPlant && <button className="btn btn-primary" onClick={() => { setShowOrderForm(!showOrderForm); setShowRateForm(false); setShowTransferForm(false); }}>+ Order Feed</button>}
        </div>
      </div>

      {error && <div className="error-msg">{error}</div>}

      {/* RATE FORM */}
      {showRateForm && (
        <form onSubmit={handleRate} className="form-card" style={{ marginBottom: '1.5rem' }}>
          <h3>Update Feed Rate</h3>
          <div className="form-row">
            <div className="form-group">
              <label>Week Start Date *</label>
              <input type="date" value={rateForm.week_start_date} onChange={e => setRateForm({ ...rateForm, week_start_date: e.target.value })} required />
            </div>
            <div className="form-group">
              <label>Feed Type *</label>
              <select value={rateForm.feed_type || lastFeed} onChange={e => setRateForm({ ...rateForm, feed_type: e.target.value })}>
                {feedOptions()}
              </select>
            </div>
            <div className="form-group">
              <label>Rate per kg (₹) *</label>
              <input type="text" inputMode="decimal" value={rateForm.rate_per_kg} onChange={e => setRateForm({ ...rateForm, rate_per_kg: e.target.value })} required placeholder="e.g. 32.50" />
            </div>
          </div>
          <div className="form-group">
            <label>Notes</label>
            <input value={rateForm.notes} onChange={e => setRateForm({ ...rateForm, notes: e.target.value })} placeholder="Optional" />
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setShowRateForm(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Save Rate</button>
          </div>
        </form>
      )}

      {/* ORDER FORM */}
      {showOrderForm && (
        <form onSubmit={handleOrder} className="form-card" style={{ marginBottom: '1.5rem' }}>
          <h3>Place Feed Order</h3>
          <div className="form-row">
            <div className="form-group">
              <label>Farm *</label>
              <select value={orderForm.farm} onChange={e => setOrderForm({ ...orderForm, farm: e.target.value, flock: '' })} required>
                <option value="">Select farm...</option>
                {farms.map(f => (
                  <option key={f.id} value={f.id}>{f.farm_code} — {f.name}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Flock *</label>
              <select value={orderForm.flock} onChange={e => setOrderForm({ ...orderForm, flock: e.target.value })} required>
                <option value="">Select flock...</option>
                {orderForm.farm && farms.find(f => String(f.id) === String(orderForm.farm))?.active_flocks?.map(fl => (
                  <option key={fl.id} value={fl.id}>Placed {fl.placement_date} — {fl.chick_count?.toLocaleString()} chicks (Day {fl.age_days})</option>
                ))}
              </select>
            </div>
          </div>
          <div className="form-row">
            <div className="form-group">
              <label>Feed Type *</label>
              <select value={orderForm.feed_type || firstFeed} onChange={e => setOrderForm({ ...orderForm, feed_type: e.target.value })}>
                {feedOptions()}
              </select>
            </div>
            <div className="form-group">
              <label>Quantity (bags) *</label>
              <input type="text" inputMode="numeric" pattern="[0-9]*" value={orderForm.quantity_bags} onChange={e => setOrderForm({ ...orderForm, quantity_bags: e.target.value })} required placeholder="e.g. 10" />
            </div>
          </div>
          <div className="form-group">
            <label>Notes</label>
            <input value={orderForm.notes} onChange={e => setOrderForm({ ...orderForm, notes: e.target.value })} placeholder="Optional" />
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setShowOrderForm(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Place Order</button>
          </div>
        </form>
      )}

      {/* TRANSFER FORM */}
      {showTransferForm && (
        <form onSubmit={handleTransfer} className="form-card" style={{ marginBottom: '1.5rem' }}>
          <h3>Transfer Feed Between Farms</h3>
          <div className="form-row">
            <div className="form-group">
              <label>From Farm *</label>
              <select value={transferForm.from_farm} onChange={e => setTransferForm({ ...transferForm, from_farm: e.target.value })} required>
                <option value="">Select...</option>
                {farms.map(f => {
                  const s = stock.find(st => st.farm_id === f.id);
                  return <option key={f.id} value={f.id}>{f.farm_code} — {f.name} {s ? `(${s.stock.total} bags)` : ''}</option>;
                })}
              </select>
            </div>
            <div className="form-group">
              <label>To Farm *</label>
              <select value={transferForm.to_farm} onChange={e => setTransferForm({ ...transferForm, to_farm: e.target.value })} required>
                <option value="">Select...</option>
                {farms.filter(f => String(f.id) !== String(transferForm.from_farm)).map(f => (
                  <option key={f.id} value={f.id}>{f.farm_code} — {f.name}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="form-row">
            <div className="form-group">
              <label>Feed Type *</label>
              <select value={transferForm.feed_type || lastFeed} onChange={e => setTransferForm({ ...transferForm, feed_type: e.target.value })}>
                {feedOptions()}
              </select>
            </div>
            <div className="form-group">
              <label>Bags *</label>
              <input type="text" inputMode="numeric" pattern="[0-9]*" value={transferForm.quantity_bags} onChange={e => setTransferForm({ ...transferForm, quantity_bags: e.target.value })} required placeholder="e.g. 5" />
            </div>
            <div className="form-group">
              <label>Date *</label>
              <input type="date" value={transferForm.date} onChange={e => setTransferForm({ ...transferForm, date: e.target.value })} required />
            </div>
          </div>
          <div className="form-group">
            <label>Notes</label>
            <input value={transferForm.notes} onChange={e => setTransferForm({ ...transferForm, notes: e.target.value })} placeholder="e.g. Flock closed, leftover feed" />
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setShowTransferForm(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Transfer</button>
          </div>
        </form>
      )}

      {/* CURRENT RATES — company prices: admin and the feed mill only */}
      {(isAdmin || isPlant) && <>
      <h2 className="section-title">Current Feed Rates</h2>
      <div className="stats-grid" style={{ marginBottom: '1.5rem' }}>
        {feedTypes.types.filter(t => t.active || latestRates[t.key]).map(t => (
          <div className="stat-card" key={t.key} style={{ borderTop: `3px solid ${t.colour}` }}>
            <span className="stat-label">{t.code}{t.active ? '' : ' (retired)'}</span>
            <span className="stat-value">{latestRates[t.key] ? `₹${latestRates[t.key].rate_per_kg}/kg` : 'Not set'}</span>
            {latestRates[t.key] && <span className="stat-sub">from {latestRates[t.key].week_start_date}</span>}
          </div>
        ))}
      </div>

      {/* RATE HISTORY */}
      {feedRates.length > 0 && (
        <details className="feed-history" style={{ marginBottom: '1.5rem' }}>
          <summary>Feed Rate History ({feedRates.length} entries)</summary>
          <div className="table-wrapper" style={{ marginTop: '0.5rem' }}>
            <table>
              <thead><tr><th>Week Start</th><th>Type</th><th>Rate (₹/kg)</th><th>Notes</th></tr></thead>
              <tbody>
                {feedRates.map(r => (
                  <tr key={r.id}>
                    <td>{r.week_start_date}</td>
                    <td><FeedBadge type={r.feed_type} /></td>
                    <td>₹{r.rate_per_kg}</td>
                    <td>{r.notes || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      </>}

      {/* STOCK TABLE */}
      <Panel title="Current stock (bags at farm)" className="feed-block">
        <div className="table-wrapper">
          <table className="data-table cards-on-phone">
            <thead>
              <tr>
                <th>Farm</th>
                {stockTypes.map(t => <th key={t.key} className="r">{t.code}</th>)}
                <th className="r">Total</th>
                <th>Pending orders</th>
              </tr>
            </thead>
            <tbody>
              {stock.map(s => {
                const totalPending = Object.values(s.pending_orders || {}).reduce((a, b) => a + b, 0);
                return (
                  <tr key={s.farm_id}>
                    <td className="cell-main"><strong>{s.farm_name}</strong> <span className="muted">{s.farm_code}</span></td>
                    {stockTypes.map(t => {
                      const v = s.stock[t.key] || 0;
                      return <td key={t.key} data-label={t.code} className={`r num ${v < 0 ? 'tone-danger' : ''}`}>{v ? fmtDec(v) : <span className="muted">—</span>}</td>;
                    })}
                    <td data-label="Total" className="r num"><strong>{fmtDec(s.stock.total)}</strong></td>
                    <td data-label="Pending orders">{totalPending > 0 ? <Chip tone="warn">{fmtDec(totalPending)} bags</Chip> : <span className="muted">—</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* ORDERS TABLE */}
      <Panel title="Orders" className="feed-block" actions={
        <span className="seg" role="group" aria-label="Order status">
          {['all', 'pending', 'sent', 'delivered'].map(f => (
            <button key={f} type="button" className={`seg-btn ${filter === f ? 'on' : ''}`} aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {f.charAt(0).toUpperCase() + f.slice(1)}
            </button>
          ))}
        </span>}>
        {orders.length === 0 ? <p className="panel-body muted">No orders found</p> : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead>
                <tr>
                  <th>Farm</th><th>Date</th><th>Type</th><th className="r">Bags</th><th>Status</th><th>Ordered by</th><th>Sent</th><th>Delivered</th><th>Notes</th><th></th>
                </tr>
              </thead>
              <tbody>
                {orders.map(o => (
                  <tr key={o.id}>
                    <td className="cell-main"><strong>{o.farm_name}</strong> <span className="muted">{o.farm_code}</span></td>
                    <td data-label="Date">{fmtDate(o.order_date)}</td>
                    <td data-label="Type"><FeedBadge type={o.feed_type} /></td>
                    <td data-label="Bags" className="r num"><strong>{o.quantity_bags}</strong></td>
                    <td data-label="Status"><Chip tone={ORDER_TONE[o.status]}>{o.status.charAt(0).toUpperCase() + o.status.slice(1)}</Chip></td>
                    <td data-label="Ordered by" className={o.ordered_by_name ? '' : 'opt-empty'}>{o.ordered_by_name || '—'}</td>
                    <td data-label="Sent" className={o.sent_date ? '' : 'opt-empty'}>{o.sent_date ? fmtDate(o.sent_date) : '—'}</td>
                    <td data-label="Delivered" className={o.delivered_date ? '' : 'opt-empty'}>{o.delivered_date ? fmtDate(o.delivered_date) : '—'}</td>
                    <td data-label="Notes" className={o.notes ? '' : 'opt-empty'}>{o.notes || '—'}</td>
                    <td className="row-actions">
                      {o.status === 'pending' && (isPlant || isAdmin) && (
                        <button className="btn btn-primary btn-sm" onClick={() => handleAction(o.id, 'sent')}>Mark Sent</button>
                      )}
                      {o.status === 'sent' && !isPlant && (
                        <button className="btn btn-primary btn-sm" onClick={() => handleAction(o.id, 'delivered')}>Confirm Delivery</button>
                      )}
                      {(o.status === 'pending' || o.status === 'sent') && !isPlant && (
                        <button className="btn btn-secondary btn-sm" onClick={() => handleAction(o.id, 'cancel')}>Cancel</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* TRANSFERS */}
      {transfers.length > 0 && (
        <Panel title="Feed transfers" className="feed-block">
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead>
                <tr><th>Date</th><th>From</th><th>To</th><th>Type</th><th className="r">Bags</th><th>By</th><th>Notes</th></tr>
              </thead>
              <tbody>
                {transfers.map(t => (
                  <tr key={t.id}>
                    <td className="cell-main">{fmtDate(t.date)}</td>
                    <td data-label="From">{t.from_farm_name} <span className="muted">{t.from_farm_code}</span></td>
                    <td data-label="To">{t.to_farm_name} <span className="muted">{t.to_farm_code}</span></td>
                    <td data-label="Type"><FeedBadge type={t.feed_type} /></td>
                    <td data-label="Bags" className="r num"><strong>{t.quantity_bags}</strong></td>
                    <td data-label="By">{t.transferred_by_name}</td>
                    <td data-label="Notes" className={t.notes ? '' : 'opt-empty'}>{t.notes || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
