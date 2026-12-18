import { useState, useEffect } from 'react';
import { inventoryAPI, accountingAPI, layerAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { todayISO } from '../utils/dates';

const BIZ = { business: 'layer' };
const blankParty = () => ({ name: '', phone: '', email: '', address: '', state: '', state_code: '', gst_number: '', pan: '', party_type: 'BOTH', opening_balance: '', opening_as_of: todayISO(), credit_limit: '', credit_days: '' });
const CASH_ACCS = [['CASH', 'Cash'], ['BANK', 'Bank'], ['UPI', 'UPI']];

export default function LayerMasters() {
  const { isAdmin } = useAuth();   // opening balances: owner only
  const [tab, setTab] = useState('Stock Items');   // BUG-033: was 'Items', which matched no section
  const [editItemId, setEditItemId] = useState(null);
  const [editPartyId, setEditPartyId] = useState(null);
  const [ok, setOk] = useState('');
  const today = todayISO();
  const [opening, setOpening] = useState({ mode: 'party', as_of: today, account_code: 'CASH' });
  const [items, setItems] = useState([]);
  const [units, setUnits] = useState([]);
  const [groups, setGroups] = useState([]);
  const [showGroup, setShowGroup] = useState(false);
  const [groupForm, setGroupForm] = useState({ name: '', under: '' });
  const [parties, setParties] = useState([]);
  const [showItem, setShowItem] = useState(false);
  const [showParty, setShowParty] = useState(false);
  const [itemForm, setItemForm] = useState({ name: '', base_unit: '', stock_group: '', hsn: '', gst_rate: '0', gst_exempt: false });
  const [partyForm, setPartyForm] = useState(blankParty);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = () => {
    Promise.all([inventoryAPI.items(BIZ), inventoryAPI.units(), accountingAPI.parties(BIZ), inventoryAPI.stockGroups(BIZ)])
      .then(([i, u, p, g]) => { setItems(i.data); setUnits(u.data); setParties(p.data); setGroups(g.data); setLoading(false); })
      .catch(() => setLoading(false));
  };
  useEffect(load, []);

  const fmt = (n) => Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 });

  const submitItem = async (e) => {
    e.preventDefault(); setError('');
    try {
      const payload = { name: itemForm.name, base_unit: itemForm.base_unit, stock_group: itemForm.stock_group || undefined, business: 'layer', hsn: itemForm.hsn, gst_rate: itemForm.gst_rate, gst_exempt: itemForm.gst_exempt };
      if (editItemId) await inventoryAPI.updateItem(editItemId, payload);
      else await inventoryAPI.createItem(payload);
      setShowItem(false); setEditItemId(null); setItemForm({ name: '', base_unit: '', stock_group: '', hsn: '', gst_rate: '0', gst_exempt: false }); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const editItem = (it) => { setEditItemId(it.id); setItemForm({ name: it.name, base_unit: it.base_unit, stock_group: it.stock_group || '', hsn: it.hsn || '', gst_rate: String(Number(it.gst_rate || 0)), gst_exempt: !!it.gst_exempt }); setShowItem(true); setError(''); };

  const submitGroup = async (e) => {
    e.preventDefault(); setError('');
    try {
      await inventoryAPI.createStockGroup({ name: groupForm.name, under: groupForm.under || undefined, business: 'layer' });
      setShowGroup(false); setGroupForm({ name: '', under: '' }); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const submitParty = async (e) => {
    e.preventDefault(); setError('');
    try {
      const accRes = await accountingAPI.accounts();
      const wantCode = partyForm.party_type === 'SUPPLIER' ? 'CREDITORS' : 'DEBTORS';
      const ctrl = accRes.data.find(a => a.code === wantCode);
      const payload = { ...partyForm, control_account: ctrl.id, business: 'layer' };
      if (!payload.opening_balance) { delete payload.opening_balance; delete payload.opening_as_of; }
      // Credit terms are the owner's: sent only by the owner, null when left blank.
      if (isAdmin) {
        const lim = String(partyForm.credit_limit ?? '').replace(/,/g, '').trim();
        const days = String(partyForm.credit_days ?? '').trim();
        payload.credit_limit = lim === '' ? null : lim;
        payload.credit_days = days === '' ? null : parseInt(days, 10);
      } else { delete payload.credit_limit; delete payload.credit_days; }
      if (editPartyId) await accountingAPI.updateParty(editPartyId, payload);
      else await accountingAPI.createParty(payload);
      setShowParty(false); setEditPartyId(null); setPartyForm(blankParty()); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const editParty = (p) => { setEditPartyId(p.id); setPartyForm({ name: p.name, phone: p.phone || '', email: p.email || '', address: p.address || '', state: p.state || '', state_code: p.state_code || '', gst_number: p.gst_number || '', pan: p.pan || '', party_type: p.party_type, opening_balance: '', opening_as_of: todayISO(), credit_limit: p.credit_limit ?? '', credit_days: p.credit_days ?? '' }); setShowParty(true); setError(''); };

  const submitOpening = async (e) => {
    e.preventDefault(); setError(''); setOk('');
    try {
      if (opening.mode === 'party') await layerAPI.openingParty({ party: opening.party, amount: opening.amount, as_of: opening.as_of });
      else await layerAPI.openingCash({ account_code: opening.account_code, amount: opening.amount, as_of: opening.as_of });
      setOk('Opening balance recorded.'); setOpening({ mode: opening.mode, as_of: opening.as_of, account_code: 'CASH' }); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  if (loading) return <div className="loading">Loading…</div>;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Masters</h1>
          <p className="farm-meta">Stock items, stock groups, vendors and egg traders, and opening balances.</p>
        </div>
      </div>

      <div className="filter-row"><span className="seg seg-wrap" role="group" aria-label="Section">
        {['Stock Items', 'Stock Groups', 'Vendors & Traders', ...(isAdmin ? ['Opening Balances'] : [])].map(t => (
          <button key={t} type="button" className={`seg-btn ${tab === t ? 'on' : ''}`} aria-pressed={tab === t} onClick={() => { setTab(t); setError(''); setOk(''); }}>{t}</button>
        ))}
      </span></div>

      {error && <div className="error-msg">{error}</div>}
      {ok && <div className="alert-banner alert-banner-success">{ok}</div>}

      {tab === 'Opening Balances' && isAdmin && (
        <form onSubmit={submitOpening} className="form-card" style={{ maxWidth: 520 }}>
          <h3>Record Opening Balance</h3>
          <p className="farm-meta" style={{ marginBottom: '0.75rem' }}>What was owed, and starting cash, when you began. +ve = owes us / cash in hand; −ve = we owe.</p>
          <div className="form-group">
            <label>Type</label>
            <select value={opening.mode} onChange={e => setOpening({ ...opening, mode: e.target.value })}>
              <option value="party">Vendor / Trader</option>
              <option value="cash">Cash / Bank</option>
            </select>
          </div>
          <div className="form-group"><label>As of date *</label><input type="date" value={opening.as_of} max={today} onChange={e => setOpening({ ...opening, as_of: e.target.value })} required /></div>
          {opening.mode === 'party' ? (
            <div className="form-group">
              <label>Party *</label>
              <select value={opening.party || ''} onChange={e => setOpening({ ...opening, party: e.target.value })} required>
                <option value="">Select…</option>
                {parties.map(p => <option key={p.id} value={p.id}>{p.name} ({p.party_type})</option>)}
              </select>
            </div>
          ) : (
            <div className="form-group">
              <label>Account *</label>
              <select value={opening.account_code} onChange={e => setOpening({ ...opening, account_code: e.target.value })}>
                {CASH_ACCS.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </div>
          )}
          <div className="form-group"><label>Amount (₹) *</label><input type="text" inputMode="decimal" value={opening.amount || ''} onChange={e => setOpening({ ...opening, amount: e.target.value })} required placeholder="+owes us / −we owe" /></div>
          <div className="form-actions"><button type="submit" className="btn btn-primary">Record</button></div>
        </form>
      )}

      {tab === 'Stock Items' && (
        <>
          <button className="btn btn-primary" onClick={() => { setEditItemId(null); setItemForm({ name: "", base_unit: "", stock_group: "", hsn: "", gst_rate: "0", gst_exempt: false }); setShowItem(!showItem); }} style={{ marginBottom: '1rem' }}>+ Stock Item</button>
          {showItem && (
            <form onSubmit={submitItem} className="form-card" style={{ maxWidth: 520, marginBottom: '1.5rem' }}>
              <h3>{editItemId ? "Edit Stock Item" : "Add Stock Item"}</h3>
              <div className="form-group"><label>Name *</label><input value={itemForm.name} onChange={e => setItemForm({ ...itemForm, name: e.target.value })} required placeholder="e.g. Maize, Layer Feed, Table Eggs" /></div>
              <div className="form-row">
                <div className="form-group">
                  <label>Stock group *</label>
                  <select value={itemForm.stock_group} onChange={e => setItemForm({ ...itemForm, stock_group: e.target.value })} required>
                    <option value="">Select group…</option>
                    {groups.map(g => <option key={g.id} value={g.id}>{g.path}</option>)}
                  </select>
                </div>
                <div className="form-group">
                  <label>Unit *</label>
                  <select value={itemForm.base_unit} onChange={e => setItemForm({ ...itemForm, base_unit: e.target.value })} required>
                    <option value="">Select…</option>
                    {units.map(u => <option key={u.id} value={u.id}>{u.symbol}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-row">
                <div className="form-group"><label htmlFor="item-hsn">HSN code</label>
                  <input id="item-hsn" maxLength={8} value={itemForm.hsn} onChange={e => setItemForm({ ...itemForm, hsn: e.target.value })} /></div>
                <div className="form-group"><label htmlFor="item-gst">GST rate</label>
                  <select id="item-gst" value={itemForm.gst_rate} onChange={e => setItemForm({ ...itemForm, gst_rate: e.target.value })}>
                    {['0', '5', '12', '18', '28'].map(r => <option key={r} value={r}>{r}%</option>)}</select></div>
              </div>
              <label className="check-inline"><input type="checkbox" checked={itemForm.gst_exempt} onChange={e => setItemForm({ ...itemForm, gst_exempt: e.target.checked })} /> Exempt from GST (nil-rated)</label>
              <div className="form-actions">
                <button type="button" className="btn btn-secondary" onClick={() => setShowItem(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">{editItemId ? "Save Changes" : "Save Stock Item"}</button>
              </div>
            </form>
          )}
          {items.length ? (
            <div className="table-wrapper">
              <table className="data-table">
                <thead><tr><th>Name</th><th>Group</th><th>Unit</th><th>Stock</th><th></th></tr></thead>
                <tbody>
                  {items.map(it => (
                    <tr key={it.id}><td>{it.name}</td><td className="farm-meta">{it.stock_group_path || '—'}</td><td>{it.base_unit_symbol}</td><td>{fmt(it.stock_on_hand)} {it.base_unit_symbol}</td><td><button className="btn-action" onClick={() => editItem(it)}>Edit</button></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="farm-meta">No stock items yet. Create groups first, then add items (maize, feed, eggs…).</p>}
        </>
      )}

      {tab === 'Stock Groups' && (
        <>
          <button className="btn btn-primary" onClick={() => setShowGroup(!showGroup)} style={{ marginBottom: '1rem' }}>+ Stock Group</button>
          {showGroup && (
            <form onSubmit={submitGroup} className="form-card" style={{ maxWidth: 520, marginBottom: '1.5rem' }}>
              <h3>Add Stock Group</h3>
              <div className="form-group"><label>Name *</label><input value={groupForm.name} onChange={e => setGroupForm({ ...groupForm, name: e.target.value })} required placeholder="e.g. Raw Materials" /></div>
              <div className="form-group">
                <label>Under group</label>
                <select value={groupForm.under} onChange={e => setGroupForm({ ...groupForm, under: e.target.value })}>
                  <option value="">Primary (default)</option>
                  {groups.map(g => <option key={g.id} value={g.id}>{g.path}</option>)}
                </select>
              </div>
              <div className="form-actions">
                <button type="button" className="btn btn-secondary" onClick={() => setShowGroup(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Group</button>
              </div>
            </form>
          )}
          <div className="table-wrapper" style={{ maxWidth: 520 }}>
            <table className="data-table">
              <thead><tr><th>Group</th><th>Items</th></tr></thead>
              <tbody>
                {groups.map(g => (
                  <tr key={g.id}><td>{g.path}{g.is_primary ? ' (default)' : ''}</td><td>{items.filter(i => i.stock_group === g.id).length}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'Vendors & Traders' && (
        <>
          <button className="btn btn-primary" onClick={() => { setEditPartyId(null); setPartyForm(blankParty()); setShowParty(!showParty); }} style={{ marginBottom: '1rem' }}>+ Party</button>
          {showParty && (
            <form onSubmit={submitParty} className="form-card" style={{ maxWidth: 520, marginBottom: '1.5rem' }}>
              <h3>{editPartyId ? "Edit Ledger" : "Add Ledger"}</h3>
              <div className="form-row">
                <div className="form-group"><label>Name *</label><input value={partyForm.name} onChange={e => setPartyForm({ ...partyForm, name: e.target.value })} required /></div>
                <div className="form-group">
                  <label>Type *</label>
                  <select value={partyForm.party_type} onChange={e => setPartyForm({ ...partyForm, party_type: e.target.value })}>
                    <option value="BOTH">Both</option>
                    <option value="SUPPLIER">Vendor (supplier)</option>
                    <option value="CUSTOMER">Trader (customer)</option>
                  </select>
                </div>
              </div>
              <div className="form-row">
                <div className="form-group"><label>Phone (WhatsApp)</label><input value={partyForm.phone} onChange={e => setPartyForm({ ...partyForm, phone: e.target.value })} /></div>
                <div className="form-group"><label>Email</label><input value={partyForm.email} onChange={e => setPartyForm({ ...partyForm, email: e.target.value })} /></div>
              </div>
              <div className="form-group"><label>Address</label><input value={partyForm.address} onChange={e => setPartyForm({ ...partyForm, address: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-group"><label>State</label><input value={partyForm.state} onChange={e => setPartyForm({ ...partyForm, state: e.target.value })} /></div>
                <div className="form-group"><label>GST No.</label><input value={partyForm.gst_number} maxLength={15} onChange={e => setPartyForm({ ...partyForm, gst_number: e.target.value.toUpperCase() })} /></div>
                <div className="form-group"><label>State code (if no GST No.)</label><input value={partyForm.state_code} maxLength={2} placeholder="e.g. 36" onChange={e => setPartyForm({ ...partyForm, state_code: e.target.value })} /></div>
                <div className="form-group"><label>PAN</label><input value={partyForm.pan} onChange={e => setPartyForm({ ...partyForm, pan: e.target.value })} /></div>
              </div>
              {isAdmin && (
                <div className="form-row">
                  <div className="form-group"><label htmlFor="party-credit-limit">Credit limit (₹)</label>
                    <input id="party-credit-limit" type="text" inputMode="decimal" placeholder="no limit" value={partyForm.credit_limit} onChange={e => setPartyForm({ ...partyForm, credit_limit: e.target.value })} /></div>
                  <div className="form-group"><label htmlFor="party-credit-days">Credit days</label>
                    <input id="party-credit-days" type="text" inputMode="numeric" placeholder="none" value={partyForm.credit_days} onChange={e => setPartyForm({ ...partyForm, credit_days: e.target.value })} /></div>
                </div>
              )}
              {!editPartyId && (
                <div className="form-row">
                  <div className="form-group"><label>Opening balance (₹)</label><input type="text" inputMode="decimal" value={partyForm.opening_balance} onChange={e => setPartyForm({ ...partyForm, opening_balance: e.target.value })} placeholder="+owes us / −we owe" /></div>
                  <div className="form-group"><label>As of</label><input type="date" value={partyForm.opening_as_of} max={todayISO()} onChange={e => setPartyForm({ ...partyForm, opening_as_of: e.target.value })} /></div>
                </div>
              )}
              <div className="form-actions">
                <button type="button" className="btn btn-secondary" onClick={() => setShowParty(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">{editPartyId ? "Save Changes" : "Save Party"}</button>
              </div>
            </form>
          )}
          {parties.length ? (
            <div className="table-wrapper">
              <table className="data-table">
                <thead><tr><th>Name</th><th>Type</th><th>Phone</th><th>Balance</th><th></th></tr></thead>
                <tbody>
                  {parties.map(p => (
                    <tr key={p.id}><td>{p.name}</td><td>{p.party_type}</td><td>{p.phone || '—'}</td>
                      <td className={p.balance >= 0 ? 'text-ok' : 'text-danger'}>{p.balance >= 0 ? `₹${fmt(p.balance)}` : `₹${fmt(-p.balance)} (we owe)`}</td><td><button className="btn-action" onClick={() => editParty(p)}>Edit</button></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="farm-meta">No vendors/traders yet.</p>}
        </>
      )}
    </div>
  );
}
