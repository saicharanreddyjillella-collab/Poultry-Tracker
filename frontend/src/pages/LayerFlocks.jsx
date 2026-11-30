import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { todayISO } from '../utils/dates';
import { Chip, Panel } from '../components/ui';
import { fmtDate } from '../utils/format';

export default function LayerFlocks() {
  const [flocks, setFlocks] = useState([]);
  const [farms, setFarms] = useState([]);
  const [showFlock, setShowFlock] = useState(false);
  const [showFarm, setShowFarm] = useState(false);
  const [flockForm, setFlockForm] = useState({ farm: '', name: '', placement_date: todayISO(), bird_count: '' });
  const [farmForm, setFarmForm] = useState({ name: '', code: '', location: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = () => {
    Promise.all([layerAPI.flocks(), layerAPI.farms()]).then(([fl, fa]) => {
      setFlocks(fl.data); setFarms(fa.data); setLoading(false);
    }).catch(() => setLoading(false));
  };
  useEffect(load, []);

  const fmt = (n) => Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 });

  const submitFarm = async (e) => {
    e.preventDefault(); setError('');
    try {
      await layerAPI.createFarm(farmForm);
      setShowFarm(false); setFarmForm({ name: '', code: '', location: '' }); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  const submitFlock = async (e) => {
    e.preventDefault(); setError('');
    try {
      await layerAPI.createFlock({ ...flockForm, bird_count: parseInt(flockForm.bird_count) });
      setShowFlock(false); setFlockForm({ farm: '', name: '', placement_date: todayISO(), bird_count: '' }); load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  if (loading) return <p className="muted page">Loading…</p>;

  const active = flocks.filter(f => f.status === 'ACTIVE').length;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Flocks</h1>
          <p className="farm-meta">{active} active · {flocks.length - active} closed · {farms.length} farm{farms.length === 1 ? '' : 's'} / sheds</p>
        </div>
        <div className="header-actions">
          <button className="btn btn-secondary" onClick={() => { setShowFarm(!showFarm); setShowFlock(false); }}>+ Farm / shed</button>
          <button className="btn btn-primary" onClick={() => { setShowFlock(!showFlock); setShowFarm(false); }}>+ Flock</button>
        </div>
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}

      {showFarm && (
        <Panel title="Add farm / shed">
          <form onSubmit={submitFarm} className="panel-body form-narrow">
            <div className="form-row">
              <div className="form-group"><label>Name *</label><input value={farmForm.name} onChange={e => setFarmForm({ ...farmForm, name: e.target.value })} required /></div>
              <div className="form-group"><label>Code *</label><input value={farmForm.code} onChange={e => setFarmForm({ ...farmForm, code: e.target.value })} required /></div>
            </div>
            <div className="form-group"><label>Location</label><input value={farmForm.location} onChange={e => setFarmForm({ ...farmForm, location: e.target.value })} /></div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowFarm(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Farm</button>
            </div>
          </form>
        </Panel>
      )}

      {showFlock && (
        <Panel title="Place new flock">
          <form onSubmit={submitFlock} className="panel-body form-narrow">
            {farms.length === 0 && <p className="farm-meta">Add a farm first.</p>}
            <div className="form-group">
              <label>Farm *</label>
              <select value={flockForm.farm} onChange={e => setFlockForm({ ...flockForm, farm: e.target.value })} required>
                <option value="">Select farm…</option>
                {farms.map(f => <option key={f.id} value={f.id}>{f.code} — {f.name}</option>)}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group"><label>Flock name *</label><input value={flockForm.name} onChange={e => setFlockForm({ ...flockForm, name: e.target.value })} required placeholder="e.g. Batch-2026-A" /></div>
              <div className="form-group"><label>Birds placed *</label><input type="text" inputMode="numeric" value={flockForm.bird_count} onChange={e => setFlockForm({ ...flockForm, bird_count: e.target.value })} required /></div>
            </div>
            <div className="form-group"><label>Placement date *</label><input type="date" value={flockForm.placement_date} max={todayISO()} onChange={e => setFlockForm({ ...flockForm, placement_date: e.target.value })} required /></div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowFlock(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Place Flock</button>
            </div>
          </form>
        </Panel>
      )}

      <Panel title="All flocks">
        {flocks.length ? (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Flock</th><th>Status</th><th>Placed</th><th className="r">Age</th><th className="r">Birds placed</th><th className="r">Live</th><th className="r">Cost</th><th className="r">Egg sales</th></tr></thead>
              <tbody>
                {flocks.map(f => (
                  <tr key={f.id}>
                    <td className="cell-main"><Link to={`/layer/flocks/${f.id}`} className="cell-title">{f.name}</Link> <span className="muted">{f.farm_code}</span></td>
                    <td className="cell-action">{f.status === 'ACTIVE' ? <Chip tone="ok">Active</Chip> : <Chip>Closed</Chip>}</td>
                    <td data-label="Placed">{fmtDate(f.placement_date)}</td>
                    <td data-label="Age" className="r num">{Math.floor(f.age_days / 7)} wk <span className="cell-sub">{f.age_days} d</span></td>
                    <td data-label="Birds placed" className="r num">{fmt(f.bird_count)}</td>
                    <td data-label="Live" className="r num">{fmt(f.live_birds)}</td>
                    <td data-label="Cost" className="r num">₹{fmt(f.total_cost)}</td>
                    <td data-label="Egg sales" className="r num tone-ok">₹{fmt(f.egg_revenue)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="panel-body muted">No flocks yet. Add a farm or shed, then place a flock.</p>}
      </Panel>
    </div>
  );
}
