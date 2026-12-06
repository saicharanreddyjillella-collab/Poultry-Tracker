import { useMemo, useState } from 'react';
import { accountingAPI, getErrorMessage } from '../api/client';
import ConfirmModal from '../components/ConfirmModal';
import { Chip, Panel } from '../components/ui';
import useLoader from '../utils/useLoader';
import { fmtNum } from '../utils/format';

/** Chart of accounts (owner): the group tree with every ledger under its group. Add your own groups,
 *  rename or move them, and move a ledger to another group. Built-in groups are fixed. */
export default function ChartOfAccounts({ business }) {
  const [groups, setGroups] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const [add, setAdd] = useState({ name: '', parent: '' });
  const [edit, setEdit] = useState(null);          // { kind: 'group'|'ledger', id, mode: 'move'|'rename', value }
  const [ask, setAsk] = useState(null);            // { text, retry }

  useLoader((isCurrent) => {
    Promise.all([accountingAPI.groups({ business }), accountingAPI.accounts({ business, include_shared: 1 })])
      .then(([g, a]) => { if (isCurrent()) { setGroups(g.data); setAccounts(a.data); } })
      .catch(e => { if (isCurrent()) setError(getErrorMessage(e)); });
  }, [business, version]);

  const kids = useMemo(() => {
    const m = {};
    groups.forEach(g => { (m[g.parent ?? 'top'] ||= []).push(g); });
    return m;
  }, [groups]);
  const ledgers = useMemo(() => {
    const m = {};
    accounts.forEach(a => { (m[a.group] ||= []).push(a); });
    return m;
  }, [accounts]);
  const options = useMemo(() => {                // every group, indented, for the pickers
    const out = [];
    const walk = (parent, depth) => (kids[parent] || []).forEach(g => { out.push({ ...g, depth }); walk(g.id, depth + 1); });
    walk('top', 0);
    return out;
  }, [kids]);

  const run = async (call, done) => {
    if (busy) return false;
    setBusy(true); setError(''); setMsg('');
    try { await call(false); setMsg(done); setEdit(null); setVersion(v => v + 1); setBusy(false); return true; }
    catch (e) {
      const d = e.response?.data;
      if (d?.confirm) setAsk({ text: [].concat(d.confirm).join(' '), retry: async () => {
        setAsk(null); setBusy(true);
        try { await call(true); setMsg(done); setEdit(null); setVersion(v => v + 1); }
        catch (e2) { setError(getErrorMessage(e2)); }
        setBusy(false);
      } });
      else setError(getErrorMessage(e));
    }
    setBusy(false);
    return false;
  };

  const addGroup = (e) => {
    e.preventDefault();
    run(() => accountingAPI.createGroup({ name: add.name.trim(), parent: add.parent }), `Added ${add.name.trim()}.`)
      .then(ok => { if (ok) setAdd(a => ({ ...a, name: '' })); });
  };
  const save = () => {
    const { kind, id, mode, value } = edit;
    const body = mode === 'rename' ? { name: value.trim() } : kind === 'group' ? { parent: value } : { group: value };
    const api = kind === 'group' ? accountingAPI.updateGroup : accountingAPI.updateAccount;
    run((confirm) => api(id, confirm ? { ...body, confirm: true } : body), 'Saved.');
  };
  const remove = (g) => run(() => accountingAPI.deleteGroup(g.id), `Deleted ${g.name}.`);

  const editor = (kind, item, current) => edit && edit.kind === kind && edit.id === item.id && (
    <span className="inline-form" style={{ display: 'inline-flex', gap: '0.4rem' }}>
      {edit.mode === 'rename'
        ? <input aria-label={`New name for ${item.name}`} value={edit.value} onChange={e => setEdit({ ...edit, value: e.target.value })} />
        : (
          <select aria-label={`Move ${item.name} to`} value={edit.value} onChange={e => setEdit({ ...edit, value: e.target.value })}>
            {options.filter(o => !o.nets_to_zero && o.id !== item.id).map(o => (
              <option key={o.id} value={o.id}>{'— '.repeat(o.depth)}{o.name}</option>))}
          </select>
        )}
      <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={save}>Save</button>
      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEdit(null)}>Cancel</button>
      {current}
    </span>
  );

  const rows = [];
  const walk = (parent, depth) => (kids[parent] || []).forEach(g => {
    const mine = ledgers[g.id] || [];
    rows.push(
      <tr key={`g${g.id}`} className="group-row">
        <td data-label="Name" style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}>
          <strong>{g.name}</strong> {g.reserved ? <Chip>built in</Chip> : <Chip tone="info">yours</Chip>}
          {editor('group', g)}
        </td>
        <td data-label="Kind">{g.nets_to_zero ? 'Charged to flocks' : g.nature.toLowerCase()}</td>
        <td className="r" data-label="Balance" />
        <td data-label="Actions">
          {!g.reserved && !edit && (
            <>
              <button className="btn btn-secondary btn-sm" aria-label={`Rename ${g.name}`}
                onClick={() => setEdit({ kind: 'group', id: g.id, mode: 'rename', value: g.name })}>Rename</button>{' '}
              <button className="btn btn-secondary btn-sm" aria-label={`Move group ${g.name}`}
                onClick={() => setEdit({ kind: 'group', id: g.id, mode: 'move', value: g.parent })}>Move</button>{' '}
              <button className="btn btn-danger btn-sm" aria-label={`Delete ${g.name}`} disabled={busy}
                onClick={() => remove(g)}>Delete</button>
            </>
          )}
        </td>
      </tr>);
    mine.forEach(a => rows.push(
      <tr key={`a${a.id}`}>
        <td data-label="Name" style={{ paddingLeft: `${0.75 + (depth + 1) * 1.25}rem` }}>
          {a.name} <span className="muted small">{a.code}</span>
          {editor('ledger', a)}
        </td>
        <td data-label="Kind">{a.is_party_control ? 'party ledger' : 'ledger'}</td>
        <td className="r num" data-label="Balance">{a.balance != null ? `₹${fmtNum(a.balance, 2)}` : ''}</td>
        <td data-label="Actions">
          {!g.nets_to_zero && !edit && (
            <button className="btn btn-secondary btn-sm" aria-label={`Move ledger ${a.name}`}
              onClick={() => setEdit({ kind: 'ledger', id: a.id, mode: 'move', value: a.group })}>Move</button>
          )}
        </td>
      </tr>));
    walk(g.id, depth + 1);
  });
  walk('top', 0);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Chart of accounts</h1>
          <p className="farm-meta">Every ledger sits under a group, as in Tally. Built-in groups are fixed; add your own
            and move ledgers between groups. Balances are this business&apos;s.</p>
        </div>
      </div>
      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}
      {error && <p className="error-msg" role="alert">{error}</p>}

      <Panel title="Add a group">
        <form className="inline-form" onSubmit={addGroup} aria-label="Add group">
          <div className="form-group"><label htmlFor="grp-name">Group name</label>
            <input id="grp-name" value={add.name} required maxLength={80} onChange={e => setAdd({ ...add, name: e.target.value })} /></div>
          <div className="form-group"><label htmlFor="grp-parent">Under</label>
            <select id="grp-parent" value={add.parent} required onChange={e => setAdd({ ...add, parent: e.target.value })}>
              <option value="">Choose…</option>
              {options.filter(o => !o.nets_to_zero).map(o => <option key={o.id} value={o.id}>{'— '.repeat(o.depth)}{o.name}</option>)}
            </select></div>
          <button type="submit" className="btn btn-primary" disabled={busy}>Add group</button>
        </form>
      </Panel>

      <Panel title="Groups and ledgers">
        <div className="table-wrapper">
          <table className="data-table cards-on-phone" aria-label="Chart of accounts">
            <thead><tr><th>Name</th><th>Kind</th><th className="r">Balance</th><th /></tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </div>
      </Panel>

      <ConfirmModal open={!!ask} title="Change how this is read?" message={ask?.text} danger confirmText="Yes, move it"
        onConfirm={() => ask.retry()} onCancel={() => setAsk(null)} />
    </div>
  );
}
