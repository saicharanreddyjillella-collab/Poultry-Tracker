import { useEffect, useState } from 'react';
import { accountingAPI, layerAPI, getErrorMessage } from '../api/client';
import BusinessSection from '../components/BusinessSection';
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
  const [grades, setGrades] = useState([]);
  const [gradeName, setGradeName] = useState('');
  const [centres, setCentres] = useState([]);
  const [centre, setCentre] = useState({ name: '', kind: 'VEHICLE' });
  const [busy, setBusy] = useState(false);          // one add at a time: a double click must not add twice

  const load = () => Promise.all([layerAPI.farms(), layerAPI.sheds(), layerAPI.eggGrades(),
    accountingAPI.costCentres({ business: 'layer' })]).then(([f, s, g, c]) => {
    setFarms(f.data); setSheds(s.data);
    setCentres(c.data.filter(x => !x.source_module));
    setGrades([...g.data].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)));
    setForm(x => ({ ...x, farm: x.farm || (f.data[0]?.id ?? '') }));
  }).catch(e => setError(getErrorMessage(e)));
  useEffect(() => { load(); }, []);

  const act = async (fn, done, after) => {
    if (busy) return;
    setError(''); setMsg(''); setBusy(true);
    // The message comes after the reload: it is the sign the screen is ready for the next click.
    try { await fn(); after?.(); await load(); setMsg(done); } catch (e) {
      const d = e.response?.data;
      setError(d && typeof d === 'object' ? Object.values(d).flat().join(' ') : getErrorMessage(e));
    }
    setBusy(false);
  };

  const add = (e) => {
    e.preventDefault();
    act(() => layerAPI.createShed({ farm: form.farm, name: form.name.trim(), capacity: form.capacity || 0, sort_order: sheds.length + 1 }),
      `Added ${form.name.trim()}.`, () => setForm(f => ({ ...f, name: '', capacity: '' })));
  };

  const addGrade = (e) => {
    e.preventDefault();
    const name = gradeName.trim();
    act(() => layerAPI.createEggGrade({ name, sort_order: grades.length + 1 }), `Added ${name}.`, () => setGradeName(''));
  };

  const addCentre = (e) => {
    e.preventDefault();
    const name = centre.name.trim();
    act(() => accountingAPI.createCostCentre({ name, kind: centre.kind, business: 'layer' }), `Added ${name}.`,
      () => setCentre({ name: '', kind: centre.kind }));
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p className="farm-meta">Switches for how the layer farm is kept. Only the admin can change them.</p>
        </div>
      </div>

      <BusinessSection codes={['layer']} />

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
          <button type="submit" className="btn btn-primary" disabled={!farms.length || busy}>Add shed</button>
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

      <Panel title="Egg grades" actions={<span className="muted small">used when “Grade eggs” is on</span>}>
        <form className="inline-form" onSubmit={addGrade} aria-label="Add grade">
          <div className="form-group"><label htmlFor="grade-name">Grade name</label>
            <input id="grade-name" value={gradeName} required placeholder="e.g. Jumbo" onChange={e => setGradeName(e.target.value)} /></div>
          <button type="submit" className="btn btn-primary" disabled={busy}>Add grade</button>
        </form>
        {grades.length > 0 && (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Egg grades">
              <thead><tr><th>Grade</th><th>Status</th><th></th></tr></thead>
              <tbody>
                {grades.map(g => (
                  <tr key={g.id}>
                    <td className="cell-main"><span className="cell-title">{g.name}</span></td>
                    <td className="cell-action">{g.active ? <Chip tone="ok">In use</Chip> : <Chip>Not in use</Chip>}</td>
                    <td className="cell-wide row-actions">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => act(() => layerAPI.updateEggGrade(g.id, { active: !g.active }), `${g.name} updated.`)}>
                        {g.active ? 'Mark not in use' : 'Use again'}</button>
                      <button type="button" className="btn btn-secondary btn-sm btn-danger-text" onClick={() => act(() => layerAPI.removeEggGrade(g.id), `Removed ${g.name}.`)}>Remove</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="Other cost centres" actions={<span className="muted small">each flock is one already; add vehicles, sheds or anything else to see its profit</span>}>
        <form className="inline-form" onSubmit={addCentre} aria-label="Add cost centre">
          <div className="form-group"><label htmlFor="cc-name">Name</label>
            <input id="cc-name" value={centre.name} required placeholder="e.g. Tractor" onChange={e => setCentre({ ...centre, name: e.target.value })} /></div>
          <div className="form-group"><label htmlFor="cc-kind">Kind</label>
            <select id="cc-kind" value={centre.kind} onChange={e => setCentre({ ...centre, kind: e.target.value })}>
              <option value="VEHICLE">Vehicle</option><option value="SHED">Shed</option><option value="BATCH">Batch</option><option value="OTHER">Other</option>
            </select></div>
          <button type="submit" className="btn btn-primary" disabled={busy}>Add</button>
        </form>
        {centres.length > 0 && (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Cost centres">
              <tbody>
                {centres.map(c => (
                  <tr key={c.id}>
                    <td className="cell-main"><span className="cell-title">{c.name}</span> <span className="muted small">{c.kind.toLowerCase()}</span></td>
                    <td className="cell-action">{c.active ? <Chip tone="ok">In use</Chip> : <Chip>Not in use</Chip>}</td>
                    <td className="cell-wide row-actions">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => act(() => accountingAPI.updateCostCentre(c.id, { active: !c.active }), `${c.name} updated.`)}>
                        {c.active ? 'Mark not in use' : 'Use again'}</button>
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
