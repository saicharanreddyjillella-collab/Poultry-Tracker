import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { todayISO } from '../utils/dates';
import { Chip, Panel } from '../components/ui';
import { fmtDate } from '../utils/format';
import useLayerRules from '../utils/useLayerRules';
import { useAuth } from '../context/AuthContext';

export default function LayerFlocks() {
  const [flocks, setFlocks] = useState([]);
  const [farms, setFarms] = useState([]);
  const [sheds, setSheds] = useState([]);
  const [alloc, setAlloc] = useState({});           // shed id -> birds, when flocks are tracked by shed
  const rules = useLayerRules();
  const { isAdmin } = useAuth();                  // placing flocks and adding farms is the owner's
  const [saving, setSaving] = useState(false);
  const bySheds = !!rules?.layer_track_by_shed;
  const [showFlock, setShowFlock] = useState(false);
  const [showFarm, setShowFarm] = useState(false);
  const [flockForm, setFlockForm] = useState({ farm: '', name: '', placement_date: todayISO(), bird_count: '', age_at_placement_weeks: '' });
  const [farmForm, setFarmForm] = useState({ name: '', code: '', location: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = () => {
    Promise.all([layerAPI.flocks(), layerAPI.farms(), layerAPI.sheds()]).then(([fl, fa, sh]) => {
      setFlocks(fl.data); setFarms(fa.data); setSheds(sh.data); setLoading(false);
    }).catch(() => setLoading(false));
  };
  useEffect(load, []);

  const fmt = (n) => Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 });

  const submitFarm = async (e) => {
    e.preventDefault(); setError('');
    if (saving) return;
    setSaving(true);
    try {
      await layerAPI.createFarm(farmForm);
      setShowFarm(false); setFarmForm({ name: '', code: '', location: '' }); load();
    } catch (err) { setError(getErrorMessage(err)); }
    setSaving(false);
  };

  const submitFlock = async (e) => {
    e.preventDefault(); setError('');
    if (saving) return;
    setSaving(true);
    try {
      const placements = Object.entries(alloc).filter(([, n]) => parseInt(n) > 0).map(([shed, n]) => ({ shed: Number(shed), birds: parseInt(n) }));
      await layerAPI.createFlock({ ...flockForm, bird_count: parseInt(String(flockForm.bird_count).replace(/,/g, '')), age_at_placement_weeks: parseInt(flockForm.age_at_placement_weeks) || 0, ...(placements.length ? { placements } : {}) });
      setShowFlock(false); setFlockForm({ farm: '', name: '', placement_date: todayISO(), bird_count: '', age_at_placement_weeks: '' }); setAlloc({}); load();
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setSaving(false);
  };

  if (loading) return <p className="muted page">Loading…</p>;

  const active = flocks.filter(f => f.status === 'ACTIVE').length;
  const farmSheds = sheds.filter(sh => sh.active && String(sh.farm) === String(flockForm.farm));
  const allocated = Object.values(alloc).reduce((a, n) => a + (parseInt(n) || 0), 0);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Flocks</h1>
          <p className="farm-meta">{active} active · {flocks.length - active} closed · {farms.length} farm{farms.length === 1 ? '' : 's'}{bySheds ? ` · ${sheds.filter(x => x.active).length} sheds` : ''}</p>
        </div>
        <div className="header-actions">
          {isAdmin && <button className="btn btn-secondary" onClick={() => { setShowFarm(!showFarm); setShowFlock(false); }}>+ Farm</button>}
          {isAdmin && <button className="btn btn-primary" onClick={() => { setShowFlock(!showFlock); setShowFarm(false); }}>+ Flock</button>}
        </div>
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}

      {isAdmin && showFarm && (
        <Panel title="Add farm">
          <form onSubmit={submitFarm} className="panel-body form-narrow">
            <div className="form-row">
              <div className="form-group"><label>Name *</label><input value={farmForm.name} onChange={e => setFarmForm({ ...farmForm, name: e.target.value })} required /></div>
              <div className="form-group"><label>Code *</label><input value={farmForm.code} onChange={e => setFarmForm({ ...farmForm, code: e.target.value })} required /></div>
            </div>
            <div className="form-group"><label>Location</label><input value={farmForm.location} onChange={e => setFarmForm({ ...farmForm, location: e.target.value })} /></div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowFarm(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={saving}>Save Farm</button>
            </div>
          </form>
        </Panel>
      )}

      {isAdmin && showFlock && (
        <Panel title="Place new flock">
          <form onSubmit={submitFlock} className="panel-body form-narrow">
            {farms.length === 0 && <p className="farm-meta">Add a farm first.</p>}
            <div className="form-group">
              <label>Farm *</label>
              <select value={flockForm.farm} onChange={e => { setFlockForm({ ...flockForm, farm: e.target.value }); setAlloc({}); }} required>
                <option value="">Select farm…</option>
                {farms.map(f => <option key={f.id} value={f.id}>{f.code} — {f.name}</option>)}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group"><label>Flock name *</label><input value={flockForm.name} onChange={e => setFlockForm({ ...flockForm, name: e.target.value })} required placeholder="e.g. Batch-2026-A" /></div>
              <div className="form-group"><label>Birds placed *</label><input type="text" inputMode="numeric" value={flockForm.bird_count} onChange={e => setFlockForm({ ...flockForm, bird_count: e.target.value })} required /></div>
            </div>
            {bySheds && flockForm.farm && (
              <fieldset className="shed-alloc">
                <legend>Birds per shed <span className="muted small">({allocated.toLocaleString('en-IN')} of {(parseInt(flockForm.bird_count) || 0).toLocaleString('en-IN')} placed)</span></legend>
                {farmSheds.length === 0 ? <p className="muted small">No sheds on this farm yet — add them under Settings, or leave this and the flock is kept as one.</p>
                  : farmSheds.map(sh => (
                    <div className="form-group shed-alloc-row" key={sh.id}>
                      <label htmlFor={`alloc-${sh.id}`}>{sh.name}{sh.capacity ? <span className="muted small"> · holds {sh.capacity.toLocaleString('en-IN')}</span> : null}</label>
                      <input id={`alloc-${sh.id}`} inputMode="numeric" placeholder="0" value={alloc[sh.id] ?? ''}
                             onChange={e => setAlloc({ ...alloc, [sh.id]: e.target.value })} />
                    </div>
                  ))}
              </fieldset>
            )}
            <div className="form-row">
              <div className="form-group"><label>Placement date *</label><input type="date" value={flockForm.placement_date} max={todayISO()} onChange={e => setFlockForm({ ...flockForm, placement_date: e.target.value })} required /></div>
              <div className="form-group"><label htmlFor="age-placed">Age when placed (weeks)</label>
                <input id="age-placed" inputMode="numeric" placeholder="0 = day-old chicks" value={flockForm.age_at_placement_weeks}
                  onChange={e => setFlockForm({ ...flockForm, age_at_placement_weeks: e.target.value })} />
                <span className="muted small">e.g. 17 for point-of-lay birds bought in</span></div>
            </div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowFlock(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={saving}>Place Flock</button>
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
                    <td className="cell-main"><Link to={`/layer/flocks/${f.id}`} className="cell-title">{f.name}</Link> <span className="muted">{f.farm_code}</span>
                      {bySheds && f.sheds?.length > 0 && <div className="cell-sub">{f.sheds.map(x => x.name).join(', ')}</div>}</td>
                    <td className="cell-action">{f.status === 'ACTIVE' ? <Chip tone="ok">Active</Chip> : <><Chip>Closed</Chip>{f.closed_on && <div className="cell-sub">closed {fmtDate(f.closed_on)}</div>}</>}</td>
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
        ) : <p className="panel-body muted">No flocks yet.{isAdmin ? ' Add a farm or shed, then place a flock.' : ' The owner places flocks.'}</p>}
      </Panel>
    </div>
  );
}
