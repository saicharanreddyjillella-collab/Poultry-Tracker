import { useState } from 'react';

import { accountingAPI, layerAPI, getErrorMessage } from '../api/client';
import ConfirmModal from '../components/ConfirmModal';
import { Panel } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { todayISO } from '../utils/dates';
import { fmtDate, fmtNum } from '../utils/format';
import useLoader from '../utils/useLoader';

const errText = (err) => err.response?.data?.error || getErrorMessage(err);

/** Move money between cash, bank and UPI (a contra entry), for one business. */
export default function MoveMoney({ business, reverseVia = layerAPI.reverse }) {
  const { isAdmin } = useAuth();
  const [ledgers, setLedgers] = useState([]);
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ from_account: '', to_account: '', amount: '', date: todayISO(), narration: '' });
  const [version, setVersion] = useState(0);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [confirm, setConfirm] = useState({ open: false });

  useLoader((isCurrent) => {
    Promise.all([accountingAPI.cashBankLedgers({ business }), accountingAPI.vouchers({ business, type: 'CONTRA' })])
      .then(([a, v]) => {
        if (!isCurrent()) return;
        setLedgers(a.data);
        setRows(v.data.results || v.data);
      })
      .catch(err => { if (isCurrent()) setError(errText(err)); });
  }, [business, version]);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault(); setError(''); setMsg('');
    try {
      await accountingAPI.moveMoney({ business, ...form });
      setForm({ ...form, amount: '', narration: '' });
      setVersion(v => v + 1);
      setMsg('Money moved.');
    } catch (err) { setError(errText(err)); }
  };
  const undo = (v) => setConfirm({
    open: true, danger: true, title: 'Undo this move', confirmText: 'Undo',
    message: `₹${fmtNum(v.total_debit, 2)} on ${fmtDate(v.date)} goes back where it came from.`,
    onConfirm: async () => {
      setConfirm({ open: false });
      try { await reverseVia('contra', v.id); setVersion(n => n + 1); setMsg('Undone.'); } catch (err) { setError(errText(err)); }
    },
  });

  const pick = (id, label) => (
    <div className="form-group"><label htmlFor={id}>{label}</label>
      <select id={id} required value={form[id === 'mv-from' ? 'from_account' : 'to_account']} onChange={set(id === 'mv-from' ? 'from_account' : 'to_account')}>
        <option value="">Pick…</option>
        {ledgers.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
      </select></div>
  );

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Move money</h1>
          <p className="farm-meta">Cash put in the bank, cash taken out, bank to UPI. Only moves money between your own cash and bank accounts; profit does not change.</p>
        </div>
      </div>
      {error && <div className="error-msg" role="alert">{error}</div>}
      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}
      <Panel title="Move money">
        <form className="panel-body" onSubmit={submit} aria-label="Move money">
          <div className="form-row">
            {pick('mv-from', 'From')}
            {pick('mv-to', 'To')}
            <div className="form-group"><label htmlFor="mv-amount">Amount (₹)</label>
              <input id="mv-amount" type="number" min="0.01" step="0.01" required value={form.amount} onChange={set('amount')} /></div>
            <div className="form-group"><label htmlFor="mv-date">Date</label>
              <input id="mv-date" type="date" required max={todayISO()} value={form.date} onChange={set('date')} /></div>
          </div>
          <div className="form-actions"><button type="submit" className="btn btn-primary">Move</button></div>
        </form>
      </Panel>
      <Panel title="Recent moves">
        {rows.length ? (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Moves">
              <thead><tr><th>Date</th><th>What</th><th className="r">Amount</th><th /></tr></thead>
              <tbody>
                {rows.map(v => (
                  <tr key={v.id}>
                    <td className="cell-main">{fmtDate(v.date)}</td>
                    <td data-label="What">{v.narration}</td>
                    <td data-label="Amount" className="r num">₹{fmtNum(v.total_debit, 2)}</td>
                    <td className="r">{v.is_reversed || v.reverses ? <span className="muted">{v.reverses ? 'Undo entry' : 'Undone'}</span>
                      : isAdmin && <button type="button" className="btn btn-secondary btn-sm" onClick={() => undo(v)}>Undo</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="panel-body muted">Nothing moved yet.</p>}
      </Panel>
      <ConfirmModal {...confirm} onCancel={() => setConfirm({ open: false })} />
    </div>
  );
}
