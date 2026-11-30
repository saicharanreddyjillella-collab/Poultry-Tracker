import { useEffect, useState } from 'react';
import { layerAPI, getErrorMessage } from '../api/client';
import RulesSection from '../components/RulesSection';
import { Chip, Panel } from '../components/ui';
import { fmtNum } from '../utils/format';

/** Layer farm settings: the admin's switches, and the sheds on each farm. */
export default function LayerSettings() {
  const [farms, setFarms] = useState([]);
  const [sheds, setSheds] = useState([]);
  const [form, setForm] = useState({ farm: '', name: '', capacity: '' });
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');

  const load = () => Promise.all([layerAPI.farms(), layerAPI.sheds()]).then(([f, s]) => {
    setFarms(f.data); setSheds(s.data);
    setForm(x => ({ ...x, farm: x.farm || (f.data[0]?.id ?? '') }));
  }).catch(e => setError(getErrorMessage(e)));
  useEffect(() => { load(); }, []);

  const act = async (fn, done, after) => {
    setError(''); setMsg('');
    try { await fn(); after?.(); setMsg(done); await load(); } catch (e) {
      const d = e.response?.data;
      setError(d && typeof d === 'object' ? Object.values(d).flat().join(' ') : getErrorMessage(e));
    }
  };

  const add = (e) => {
    e.preventDefault();
    act(() => layerAPI.createShed({ farm: form.farm, name: form.name.trim(), capacity: form.capacity || 0, sort_order: sheds.length + 1 }),
      `Added ${form.name.trim()}.`, () => setForm(f => ({ ...f, name: '', capacity: '' })));
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p className="farm-meta">Switches for how the layer farm is kept. Only the admin can change them.</p>
        </div>
      </div>

      <RulesSection app="layer" />

      <Panel title="Sheds" actions={<span className="muted small">used when “Track flocks by shed” is on</span>}>
        {msg && <div className="alert-banner alert-banner-success" style={{ margin: '0.75rem 1rem 0' }} role="status">{msg}</div>}
        {error && <p className="error-msg" role="alert" style={{ margin: '0.75rem 1rem 0' }}>{error}</p>}
        <form className="inline-form" onSubmit={add} aria-label="Add shed">
          {farms.length > 1 && (
            <div className="form-group"><label htmlFor="shed-farm">Farm</label>
              <select id="shed-farm" value={form.farm} onChange={e => setForm({ ...form, farm: e.target.value })}>
                {farms.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select></div>
          )}
          <div className="form-group"><label htmlFor="shed-name">Shed name</label>
            <input id="shed-name" value={form.name} required placeholder="e.g. Shed 4" onChange={e => setForm({ ...form, name: e.target.value })} /></div>
          <div className="form-group"><label htmlFor="shed-cap">Capacity (birds)</label>
            <input id="shed-cap" inputMode="numeric" value={form.capacity} placeholder="optional" onChange={e => setForm({ ...form, capacity: e.target.value })} /></div>
          <button type="submit" className="btn btn-primary" disabled={!farms.length}>Add shed</button>
        </form>
        {!farms.length && <p className="panel-body muted">Add a farm first (Flocks → + Farm).</p>}
        {sheds.length > 0 && (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Shed</th><th>Farm</th><th className="r">Capacity</th><th>Status</th><th></th></tr></thead>
              <tbody>
                {sheds.map(s => (
                  <tr key={s.id}>
                    <td className="cell-main"><span className="cell-title">{s.name}</span></td>
                    <td data-label="Farm">{s.farm_name}</td>
                    <td data-label="Capacity" className="r num">{s.capacity ? fmtNum(s.capacity) : '—'}</td>
                    <td className="cell-action">{s.active ? <Chip tone="ok">In use</Chip> : <Chip>Not in use</Chip>}</td>
                    <td className="cell-wide row-actions">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => act(() => layerAPI.updateShed(s.id, { active: !s.active }), `${s.name} updated.`)}>
                        {s.active ? 'Mark not in use' : 'Use again'}</button>
                      <button type="button" className="btn btn-secondary btn-sm btn-danger-text" onClick={() => act(() => layerAPI.removeShed(s.id), `Removed ${s.name}.`)}>Remove</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
