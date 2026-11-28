import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { insightsAPI, regionLocationAPI, getErrorMessage } from '../api/client';
import { Panel, StatTile } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import '../styles/insights.css';

const LEVEL_TEXT = { none: 'OK', watch: 'Watch', danger: 'Danger', emergency: 'Emergency' };
const dayLabel = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
const Level = ({ level }) => <span className={`heat heat-${level}`}>{LEVEL_TEXT[level]}</span>;

function RegionLocations({ onSaved }) {
  const [rows, setRows] = useState([]);
  const [edits, setEdits] = useState({});
  const [msg, setMsg] = useState('');
  const load = () => regionLocationAPI.list().then(r => setRows(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);

  const value = (region, k) => edits[region]?.[k] ?? rows.find(r => r.region === region)?.[k] ?? '';
  const set = (region, k, v) => setEdits(e => ({ ...e, [region]: { ...e[region], [k]: v } }));
  const here = (region) => navigator.geolocation?.getCurrentPosition(
    p => setEdits(e => ({ ...e, [region]: { latitude: p.coords.latitude.toFixed(5), longitude: p.coords.longitude.toFixed(5) } })),
    () => setMsg('Could not read your location — allow location access, or type the numbers.'));
  const save = async (region) => {
    setMsg('');
    try {
      await regionLocationAPI.save(region, value(region, 'latitude'), value(region, 'longitude'));
      setEdits(e => { const n = { ...e }; delete n[region]; return n; });
      setMsg(`Saved ${region}.`);
      load(); onSaved();
    } catch (err) { setMsg(getErrorMessage(err)); }
  };

  return (
    <Panel title="Region locations">
      <p className="panel-body muted small" style={{ paddingBottom: 0 }}>One map point per region is used for its weather. In Google
        Maps, long-press the middle of the region and copy the two numbers (e.g. 17.38500, 78.48670) — or tap “Use my location”
        while you are there.</p>
      {msg && <div className="alert-banner" style={{ margin: '0.75rem 1rem 0' }}>{msg}</div>}
      {rows.map(r => (
        <div className="loc-row inline-form" key={r.region} data-region={r.region}>
          <strong className="loc-name">{r.region}</strong>
          <div className="form-group"><label>Latitude</label>
            <input value={value(r.region, 'latitude')} onChange={e => set(r.region, 'latitude', e.target.value)} placeholder="17.38500" inputMode="decimal" /></div>
          <div className="form-group"><label>Longitude</label>
            <input value={value(r.region, 'longitude')} onChange={e => set(r.region, 'longitude', e.target.value)} placeholder="78.48670" inputMode="decimal" /></div>
          <button type="button" className="btn btn-secondary" onClick={() => here(r.region)}>Use my location</button>
          <button type="button" className="btn btn-primary" onClick={() => save(r.region)}>Save</button>
        </div>
      ))}
    </Panel>
  );
}

/** Next 5 days of heat risk per farm (admin: all farms; supervisor: their regions). */
export default function HeatStress() {
  const { isAdmin } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const load = () => insightsAPI.heatStress().then(r => { setData(r.data); setError(''); })
    .catch(err => setError(getErrorMessage(err)));
  useEffect(() => { load(); }, []);

  const levelsSeen = new Set((data?.farms || []).flatMap(f => f.days.map(c => c.level)));

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Heat Stress Forecast</h1>
          <p className="farm-meta">Next 5 days from each region's weather forecast, adjusted for the birds' age that day (heavy birds
            28+ days suffer most) and the shed (EC sheds are better protected).</p>
        </div>
        {isAdmin && <Link to="/insights" className="btn btn-secondary">← Insights</Link>}
      </div>
      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          {data.summary.regions_missing_location.length > 0 && (
            <div className="alert-banner alert-banner-warning">
              No location set for {data.summary.regions_missing_location.join(', ')} — their farms are not checked.
              {isAdmin ? ' Set them under Region locations below.' : ' Ask the admin to set them.'}
            </div>
          )}
          {data.regions.filter(r => r.error).map(r => (
            <div key={r.region} className="alert-banner alert-banner-warning">{r.region}: {r.error}</div>
          ))}
          <div className="stats-grid tiles">
            <StatTile label="Farms at danger or worse" value={data.summary.at_risk_next_3_days} note="next 3 days"
                      tone={data.summary.at_risk_next_3_days ? 'danger' : 'ok'} />
            <StatTile label="At emergency" value={data.summary.emergency_next_3_days} note="next 3 days"
                      tone={data.summary.emergency_next_3_days ? 'danger' : undefined} />
          </div>

          <Panel title="Farms" actions={
            <span className="heat-legend">
              {['none', 'watch', 'danger', 'emergency'].map(l => <Level key={l} level={l} />)}
              <span className="muted small">cell = birds' age that day</span>
            </span>}>
            {data.farms.length === 0 ? <p className="panel-body muted">No active flocks with a weather forecast.</p> : (
              <div className="table-wrapper">
                <table className="data-table heat-grid">
                  <thead><tr><th>Farm</th><th>Shed</th>{data.dates.map(d => <th key={d}>{dayLabel(d)}</th>)}</tr></thead>
                  <tbody>
                    {data.farms.map(f => (
                      <tr key={f.flock_id}>
                        <td className="sticky-col"><Link to={`/flocks/${f.flock_id}`} className="cell-title">{f.farm_name}</Link><div className="cell-sub">{f.region}</div></td>
                        <td>{f.shed_type === 'EC' ? 'EC' : 'Open'}</td>
                        {f.days.map(c => (
                          <td key={c.date} className="heat-cell"><Level level={c.level} /><small>day {c.age}</small></td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          {['watch', 'danger', 'emergency'].some(l => levelsSeen.has(l)) && (
            <Panel title="What to do">
              <ul className="todo-list">
                {['watch', 'danger', 'emergency'].filter(l => levelsSeen.has(l)).map(l => (
                  <li key={l}><Level level={l} /> <span>{data.advice[l]}</span></li>
                ))}
              </ul>
            </Panel>
          )}

          {data.regions.some(r => r.days.length) && (
            <Panel title="Weather by region">
              <div className="table-wrapper">
                <table className="data-table heat-grid">
                  <thead><tr><th>Region</th>{data.dates.map(d => <th key={d}>{dayLabel(d)}</th>)}</tr></thead>
                  <tbody>
                    {data.regions.filter(r => r.days.length).map(r => (
                      <tr key={r.region}>
                        <td className="sticky-col"><strong>{r.region}</strong></td>
                        {r.days.map(d => (
                          <td key={d.date} className="heat-cell">
                            <Level level={d.level} />
                            <small>{d.peak_temp}°C · {d.peak_rh}% at {d.peak_hour}:00</small>
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
      {isAdmin && <RegionLocations onSaved={load} />}
    </div>
  );
}
