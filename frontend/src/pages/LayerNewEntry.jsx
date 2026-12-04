import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { layerAPI, accountingAPI, inventoryAPI, getErrorMessage } from '../api/client';
import { Panel } from '../components/ui';
import { todayISO } from '../utils/dates';
import useEggGrades from '../utils/useEggGrades';
import { useAuth } from '../context/AuthContext';
import { fmtDate, fmtNum } from '../utils/format';

const BIZ = { business: 'layer' };
const TABS = ['Purchase', 'Feed → Flock', 'Apply', 'Egg Sale', 'Collection', 'Payment', 'Expense'];
const MODES = ['CASH', 'UPI', 'BANK'];
const EXPENSE_HEADS = ['LABOUR', 'ELECTRICITY', 'FUEL', 'TRANSPORT', 'RENT', 'MISC'];
const PURCHASE_KINDS = [['RAW', 'Raw Material'], ['PREMIX', 'Premix'], ['MEDICINE', 'Medicine'], ['VACCINE', 'Vaccine'], ['CHICK', 'Chicks']];
const n = (v) => (v == null ? v : String(v).replace(/,/g, '').trim());   // "1,500" → "1500"
const APPLY_KINDS = [['MEDICINE', 'Medicine'], ['VACCINE', 'Vaccine'], ['PREMIX', 'Premix']];

export default function LayerNewEntry() {
  const [tab, setTab] = useState('Purchase');
  const [vendors, setVendors] = useState([]);
  const [traders, setTraders] = useState([]);
  const [items, setItems] = useState([]);
  const [units, setUnits] = useState([]);
  const [flocks, setFlocks] = useState([]);
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');
  const [saving, setSaving] = useState(false);
  const navigate = useNavigate();
  const { grades } = useEggGrades();
  const { isAdmin } = useAuth();

  const today = todayISO();
  const [form, setForm] = useState({ date: today, mode: 'CASH', account_code: 'LABOUR', kind: 'RAW', split_across_flocks: true });

  useEffect(() => {
    accountingAPI.parties(BIZ).then(r => {
      setVendors(r.data.filter(p => p.party_type === 'SUPPLIER' || p.party_type === 'BOTH'));
      setTraders(r.data.filter(p => p.party_type === 'CUSTOMER' || p.party_type === 'BOTH'));
    }).catch(() => {});
    inventoryAPI.items(BIZ).then(r => setItems(r.data)).catch(() => {});
    inventoryAPI.units().then(r => setUnits(r.data)).catch(() => {});
    layerAPI.flocks({ status: 'ACTIVE' }).then(r => setFlocks(r.data)).catch(() => {});
  }, []);

  const [billsFor, setBillsFor] = useState({ key: '', data: null });   // open bills of the party on Collection / Payment
  const [against, setAgainst] = useState({});      // {bill voucher id: amount}
  const [overLimit, setOverLimit] = useState(false);
  const billSide = tab === 'Collection' ? 'receivable' : tab === 'Payment' ? 'payable' : null;
  const billKey = billSide && form.party ? `${billSide}-${form.party}` : '';
  const bills = billKey && billsFor.key === billKey ? billsFor.data : null;
  const loadBills = () => {
    if (!billKey) return;
    const key = billKey;
    accountingAPI.openItems(form.party, billSide).then(r => setBillsFor({ key, data: r.data })).catch(() => {});
  };
  useEffect(loadBills, [billKey]);   // eslint-disable-line react-hooks/exhaustive-deps
  const againstList = () => Object.entries(against).filter(([, v]) => Number(n(v)) > 0).map(([bill, amount]) => ({ bill: Number(bill), amount: n(amount) }));
  const pickedTotal = Object.values(against).reduce((t, v) => t + (Number(n(v)) || 0), 0);
  const set = (k, v) => { if (k === 'party') setAgainst({}); setForm(f => ({ ...f, [k]: v })); };
  const reset = () => setForm({ date: todayISO(), mode: 'CASH', account_code: 'LABOUR', kind: form.kind, split_across_flocks: true });

  const feedItems = items; // everything is a stock item

  const submit = async (e) => {
    e.preventDefault(); setError(''); setOk(''); setSaving(true);
    try {
      let res;
      if (tab === 'Purchase') {
        const body = { vendor: form.vendor, kind: form.kind, date: form.date, qty: n(form.qty), rate: n(form.rate), note: form.note || '', bill_no: form.bill_no || '' };
        if (form.kind === 'CHICK') body.flock = form.flock;
        else { body.item = form.item; body.unit = form.unit; }
        res = await layerAPI.createPurchase(body);
      } else if (tab === 'Feed → Flock') {
        res = await layerAPI.sendFeedToFlock({ flock: form.flock, feed_item: form.feed_item, date: form.date, qty_kg: n(form.qty_kg), cost_per_kg: n(form.cost_per_kg) || undefined, note: form.note || '' });
      } else if (tab === 'Apply') {
        res = await layerAPI.createApplication({ flock: form.flock, kind: form.apply_kind || 'MEDICINE', date: form.date, amount: n(form.amount), item: form.item || undefined, qty: n(form.qty) || 0, note: form.note || '' });
      } else if (tab === 'Egg Sale') {
        res = await layerAPI.createEggSale({ party: form.party, flock: form.flock, date: form.date, trays: n(form.trays), rate_per_tray: n(form.rate_per_tray), note: form.note || '',
          ...(grades?.length ? { grade: form.grade || null } : {}), ...(overLimit ? { allow_over_limit: true } : {}) });
      } else if (tab === 'Collection') {
        res = await layerAPI.createCollection({ party: form.party, date: form.date, amount: n(form.amount), mode: form.mode, note: form.note || '', against: againstList() });
      } else if (tab === 'Payment') {
        res = await layerAPI.createPayment({ party: form.party, date: form.date, amount: n(form.amount), mode: form.mode, note: form.note || '', against: againstList() });
      } else if (tab === 'Expense') {
        res = await layerAPI.createExpense({ date: form.date, account_code: form.account_code, amount: n(form.amount), mode: form.mode, split_across_flocks: form.split_across_flocks, flock: form.split_across_flocks ? undefined : form.flock, note: form.note || '' });
      }
      let msg = `${tab} saved${res?.data?.invoice_number ? ` — ${res.data.invoice_number}` : ''}.`;
      if ((tab === 'Egg Sale' || tab === 'Collection') && res?.data?.whatsapp_status) msg += ` WhatsApp: ${res.data.whatsapp_status}.`;
      setOk(msg); reset(); setAgainst({}); setOverLimit(false);
      loadBills();
    } catch (err) { setError(getErrorMessage(err)); }
    setSaving(false);
  };

  const flockSelect = (required = true) => (
    <div className="form-group">
      <label>Flock {required ? '*' : ''}</label>
      <select value={form.flock || ''} onChange={e => set('flock', e.target.value)} required={required}>
        <option value="">Select flock…</option>
        {flocks.map(f => <option key={f.id} value={f.id}>{f.name} ({f.farm_code}, {f.live_birds} birds)</option>)}
      </select>
    </div>
  );

  const itemSelect = (required = false) => (
    <div className="form-group">
      <label>Item{required ? ' *' : ''}</label>
      <select value={form.item || ''} onChange={e => set('item', e.target.value)} required={required}>
        <option value="">Select item…</option>
        {items.map(it => <option key={it.id} value={it.id}>{it.name} ({it.base_unit_symbol})</option>)}
      </select>
    </div>
  );

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Sales &amp; purchases</h1>
          <p className="farm-meta">Egg sales, money in and out, purchases, feed and medicine for flocks. Eggs laid go in the daily entry.</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => navigate('/layer/transactions')}>Transactions</button>
      </div>

      <div className="filter-row">
        <span className="seg seg-wrap" role="group" aria-label="Entry type">
          {TABS.map(t => (
            <button key={t} type="button" className={`seg-btn ${tab === t ? 'on' : ''}`} aria-pressed={tab === t} onClick={() => { setTab(t); setError(''); setOk(''); setAgainst({}); }}>{t}</button>
          ))}
        </span>
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}
      {ok && <div className="alert-banner alert-banner-success" role="status">{ok}</div>}

      <Panel title={tab}>
      <form onSubmit={submit} className="panel-body form-narrow">
        <div className="form-group"><label>Date *</label><input type="date" value={form.date} max={today} onChange={e => set('date', e.target.value)} required /></div>

        {/* PURCHASE */}
        {tab === 'Purchase' && (
          <>
            <div className="form-group">
              <label>Vendor *</label>
              <select value={form.vendor || ''} onChange={e => set('vendor', e.target.value)} required>
                <option value="">Select vendor…</option>
                {vendors.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label>Kind *</label>
              <select value={form.kind} onChange={e => set('kind', e.target.value)}>
                {PURCHASE_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            {form.kind === 'CHICK' ? flockSelect() : (
              <div className="form-row">
                {itemSelect(true)}
                <div className="form-group">
                  <label>Unit</label>
                  <select value={form.unit || ''} onChange={e => set('unit', e.target.value)}>
                    <option value="">Select…</option>
                    {units.map(u => <option key={u.id} value={u.id}>{u.symbol}</option>)}
                  </select>
                </div>
              </div>
            )}
            <div className="form-group"><label>Supplier's bill no.</label><input value={form.bill_no || ''} onChange={e => set('bill_no', e.target.value)} /></div>
            <div className="form-row">
              <div className="form-group"><label>{form.kind === 'CHICK' ? 'Birds' : 'Qty'} *</label><input type="text" inputMode="decimal" value={form.qty || ''} onChange={e => set('qty', e.target.value)} required /></div>
              <div className="form-group"><label>Rate *</label><input type="text" inputMode="decimal" value={form.rate || ''} onChange={e => set('rate', e.target.value)} required /></div>
            </div>
          </>
        )}

        {/* FEED -> FLOCK */}
        {tab === 'Feed → Flock' && (
          <>
            {flockSelect()}
            <div className="form-group">
              <label>Feed item *</label>
              <select value={form.feed_item || ''} onChange={e => set('feed_item', e.target.value)} required>
                <option value="">Select feed…</option>
                {feedItems.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group"><label>Quantity (kg) *</label><input type="text" inputMode="decimal" value={form.qty_kg || ''} onChange={e => set('qty_kg', e.target.value)} required /></div>
              <div className="form-group"><label>Cost/kg (blank = batch avg)</label><input type="text" inputMode="decimal" value={form.cost_per_kg || ''} onChange={e => set('cost_per_kg', e.target.value)} /></div>
            </div>
          </>
        )}

        {/* APPLY */}
        {tab === 'Apply' && (
          <>
            {flockSelect()}
            <div className="form-group">
              <label>Kind *</label>
              <select value={form.apply_kind || 'MEDICINE'} onChange={e => set('apply_kind', e.target.value)}>
                {APPLY_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            {itemSelect()}
            <div className="form-row">
              <div className="form-group"><label>Qty (optional)</label><input type="text" inputMode="decimal" value={form.qty || ''} onChange={e => set('qty', e.target.value)} /></div>
              <div className="form-group"><label>Amount (₹) *</label><input type="text" inputMode="decimal" value={form.amount || ''} onChange={e => set('amount', e.target.value)} required /></div>
            </div>
          </>
        )}

        {/* EGG SALE */}
        {tab === 'Egg Sale' && (
          <>
            <div className="form-group">
              <label>Trader *</label>
              <select value={form.party || ''} onChange={e => set('party', e.target.value)} required>
                <option value="">Select trader…</option>
                {traders.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </div>
            {flockSelect()}
            {grades?.length > 0 && (
              <div className="form-group"><label htmlFor="sale-grade">Grade *</label>
                <select id="sale-grade" value={form.grade || ''} onChange={e => set('grade', e.target.value)} required>
                  <option value="">Select grade…</option>
                  {grades.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
                  <option value="ungraded">Ungraded (entered before grading)</option>
                </select></div>
            )}
            <div className="form-row">
              <div className="form-group"><label>Trays (30 eggs) *</label><input type="text" inputMode="decimal" value={form.trays || ''} onChange={e => set('trays', e.target.value)} required /></div>
              <div className="form-group"><label>Rate / tray *</label><input type="text" inputMode="decimal" value={form.rate_per_tray || ''} onChange={e => set('rate_per_tray', e.target.value)} required /></div>
            </div>
            {form.trays && form.rate_per_tray && <p className="farm-meta">Amount: <strong>₹{(Number(n(form.trays)) * Number(n(form.rate_per_tray))).toLocaleString('en-IN')}</strong></p>}
            {isAdmin && /credit limit/.test(error) && (
              <label className="toggle-label"><input type="checkbox" checked={overLimit} onChange={e => setOverLimit(e.target.checked)} /> Allow this sale over the credit limit</label>
            )}
          </>
        )}

        {/* COLLECTION / PAYMENT */}
        {(tab === 'Collection' || tab === 'Payment') && (
          <>
            <div className="form-group">
              <label>{tab === 'Collection' ? 'Trader' : 'Vendor'} *</label>
              <select value={form.party || ''} onChange={e => set('party', e.target.value)} required>
                <option value="">Select…</option>
                {(tab === 'Collection' ? traders : vendors).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="form-group"><label>Amount (₹) *</label><input type="text" inputMode="decimal" value={form.amount || ''} onChange={e => set('amount', e.target.value)} required /></div>
            <div className="form-group"><label>Mode *</label><select value={form.mode} onChange={e => set('mode', e.target.value)}>{MODES.map(m => <option key={m} value={m}>{m}</option>)}</select></div>
            {bills && bills.bills.length > 0 && (
              <fieldset className="bill-pick" aria-label="Set against bills">
                <legend>Set against bills <span className="muted small">(optional — the rest goes to the oldest bill first)</span></legend>
                {bills.bills.map(b => (
                  <div className="bill-pick-row" key={b.voucher_id}>
                    <label htmlFor={`ag-${b.voucher_id}`}>{fmtDate(b.date)} · ₹{fmtNum(b.due)} due<span className="muted small"> of ₹{fmtNum(b.amount)}</span></label>
                    <input id={`ag-${b.voucher_id}`} inputMode="decimal" placeholder="0" value={against[b.voucher_id] ?? ''}
                      onChange={e => setAgainst({ ...against, [b.voucher_id]: e.target.value })} />
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setAgainst({ ...against, [b.voucher_id]: String(b.due) })}>Full</button>
                  </div>
                ))}
                {pickedTotal > 0 && <p className={`small ${form.amount && pickedTotal > Number(n(form.amount)) ? 'tone-danger' : 'muted'}`}>Set against ₹{fmtNum(pickedTotal)}{form.amount ? ` of ₹${fmtNum(form.amount)}` : ''}</p>}
              </fieldset>
            )}
            {bills && Number(bills.total) !== 0 && <p className="farm-meta">{tab === 'Collection' ? 'Owes' : 'We owe'} ₹{fmtNum(bills.total)}{Number(bills.advance) ? ` (₹${fmtNum(bills.advance)} advance)` : ''}</p>}
          </>
        )}

        {/* EXPENSE */}
        {tab === 'Expense' && (
          <>
            <div className="form-group"><label>Expense head *</label><select value={form.account_code} onChange={e => set('account_code', e.target.value)}>{EXPENSE_HEADS.map(h => <option key={h} value={h}>{h}</option>)}</select></div>
            <div className="form-group"><label>Amount (₹) *</label><input type="text" inputMode="decimal" value={form.amount || ''} onChange={e => set('amount', e.target.value)} required /></div>
            <div className="form-group"><label>Mode *</label><select value={form.mode} onChange={e => set('mode', e.target.value)}>{MODES.map(m => <option key={m} value={m}>{m}</option>)}</select></div>
            <label className="toggle-label"><input type="checkbox" checked={form.split_across_flocks} onChange={e => set('split_across_flocks', e.target.checked)} /> Split across active flocks</label>
            {!form.split_across_flocks && flockSelect()}
          </>
        )}

        <div className="form-group"><label>Note</label><input value={form.note || ''} onChange={e => set('note', e.target.value)} /></div>
        <div className="form-actions">
          <button type="button" className="btn btn-secondary" onClick={() => navigate('/layer')}>Done</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : `Save ${tab}`}</button>
        </div>
      </form>
      </Panel>
    </div>
  );
}
