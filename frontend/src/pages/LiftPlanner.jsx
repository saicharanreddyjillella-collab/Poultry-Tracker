import { Fragment, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { insightsAPI, marketRateAPI, getErrorMessage } from '../api/client';
import { todayISO } from '../utils/dates';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import FeatureOff from '../components/FeatureOff';
import { useFeatures } from '../utils/features';
import '../styles/insights.css';

const rs = (n) => `₹${Math.round(Number(n || 0)).toLocaleString('en-IN')}`;
const signed = (n) => (n > 0 ? `+${rs(n)}` : n < 0 ? `−${rs(-n)}` : '₹0');

function MarketRates({ onSaved, highlight }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ date: todayISO(), rate_per_kg: '', notes: '' });
  const [msg, setMsg] = useState('');
  const load = () => marketRateAPI.list().then(r => setRows(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  const save = async (e) => {
    e.preventDefault();
    setMsg('');
    try {
      await marketRateAPI.save(form);
      setMsg(`Saved ₹${form.rate_per_kg}/kg for ${form.date}.`);
      setForm({ ...form, rate_per_kg: '', notes: '' });
      load(); onSaved();
    } catch (err) { setMsg(getErrorMessage(err)); }
  };
  return (
    <Panel title="Market rate" className={highlight ? 'panel-highlight' : ''}>
      <p className="panel-body muted small" style={{ paddingBottom: 0 }}>The day's live-bird rate (₹/kg) — association rate or a
        trader's quote. Saving a date that already has a rate corrects it.</p>
      {msg && <div className="alert-banner" style={{ margin: '0.75rem 1rem 0' }}>{msg}</div>}
      <form className="loc-row inline-form" onSubmit={save}>
        <div className="form-group"><label>Date</label>
          <input type="date" value={form.date} max={todayISO()} required onChange={e => setForm({ ...form, date: e.target.value })} /></div>
        <div className="form-group"><label>Rate ₹/kg</label>
          <input value={form.rate_per_kg} inputMode="decimal" required placeholder="e.g. 108" onChange={e => setForm({ ...form, rate_per_kg: e.target.value })} /></div>
        <div className="form-group"><label>Source (optional)</label>
          <input value={form.notes} placeholder="e.g. Association rate" onChange={e => setForm({ ...form, notes: e.target.value })} /></div>
        <button type="submit" className="btn btn-primary">Save Rate</button>
      </form>
      {rows.length > 0 && (
        <p className="panel-foot">
          Recent: {rows.slice(0, 10).map(r => `${fmtDate(r.date)} ₹${Number(r.rate_per_kg)}`).join(' · ')}
        </p>
      )}
    </Panel>
  );
}

/** Admin: for each flock old enough to lift — sell now, or hold and gain? */
export default function LiftPlanner() {
  const { loaded, isOn } = useFeatures();
  if (loaded && !isOn('lift_planner')) return <FeatureOff name="Best Day to Lift" />;
  return <LiftPlannerPage />;
}

function LiftPlannerPage() {
  const [trend, setTrend] = useState(true);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);
  const load = () => insightsAPI.liftPlanner(trend).then(r => { setData(r.data); setError(''); })
    .catch(err => setError(getErrorMessage(err)));
  useEffect(() => { load(); }, [trend]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Best Day to Lift</h1>
          <p className="farm-meta">For each flock aged {data?.min_age ?? 28}+ days: the value of lifting today versus each of the
            next {data?.horizon_days ?? 10} days — birds left × projected weight × (market price − grower charge), minus the
            feed they eat meanwhile.</p>
        </div>
        <Link to="/insights" className="btn btn-secondary">← Insights</Link>
      </div>
      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data?.needs_rate && (
        <>
          <div className="alert-banner alert-banner-warning">{data.error}</div>
          <MarketRates onSaved={load} highlight />
        </>
      )}
      {data && !data.needs_rate && (
        <>
          <div className="stats-grid tiles">
            <StatTile label="Price used" value={`₹${data.price.per_kg}/kg`} note={data.price.source} />
            <StatTile label="Lift now" value={data.summary.lift_now} />
            <StatTile label="Better to hold" value={data.summary.hold} />
            <StatTile label="Extra value by waiting" value={rs(data.summary.total_gain)} tone={data.summary.total_gain > 0 ? 'ok' : undefined} />
          </div>

          <Panel title="Flocks" actions={
            <label className="check-inline">
              <input type="checkbox" checked={trend} onChange={e => setTrend(e.target.checked)} />
              Follow the recent price trend
            </label>}>
            <p className="panel-body muted small" style={{ paddingBottom: 0 }}>
              Recent change {data.price.recent_trend_per_day >= 0 ? '+' : ''}₹{data.price.recent_trend_per_day}/kg a day;
              assumed {data.price.assumed_change_per_day >= 0 ? '+' : ''}₹{data.price.assumed_change_per_day}/day
              (half of it, capped). Feed ₹{data.costs.feed_per_kg}/kg · grower ₹{data.costs.grower_charge_per_kg}/kg.
              Weight follows each flock's growth against the Cobb standard; deaths follow its last 7 days.
            </p>
            {data.flocks.length === 0 ? <p className="panel-body">No active flock is {data.min_age}+ days old yet.</p> : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead><tr><th>Farm</th><th className="r">Age</th><th className="r">Live birds</th><th className="r">Weight now</th><th>Best day</th><th className="r">Gain vs today</th><th>Advice</th></tr></thead>
                  <tbody>
                    {data.flocks.map(f => (
                      <Fragment key={f.flock_id}>
                        <tr className="lift-row row-toggle" aria-expanded={open === f.flock_id} onClick={() => setOpen(open === f.flock_id ? null : f.flock_id)}>
                          <td className="cell-main"><Link to={`/flocks/${f.flock_id}`} className="cell-title" onClick={e => e.stopPropagation()}>{f.farm_name}</Link>
                            <div className="cell-sub toggle-hint">{open === f.flock_id ? '▾ hide days' : '▸ day by day'}</div></td>
                          <td data-label="Age" className="r num">{f.age_today}d</td>
                          <td data-label="Live birds" className="r num">{f.live_birds.toLocaleString('en-IN')}</td>
                          <td data-label="Weight now" className="r num">{f.weight_today_kg} kg <span className="cell-sub">{f.weight_source}</span></td>
                          <td data-label="Best day">{f.best_in_days === 0 ? <Chip tone="danger">Now</Chip> : <span>{fmtDate(f.best_date)} <span className="cell-sub">day {f.best_age} · in {f.best_in_days} d</span></span>}</td>
                          <td data-label="Gain vs today" className={`r num ${f.gain_vs_today > 0 ? 'tone-ok' : ''}`}>{signed(f.gain_vs_today)}</td>
                          <td data-label="Advice" className="cell-wide advice-cell">{f.advice}</td>
                        </tr>
                        {open === f.flock_id && (
                          <tr><td colSpan={7} className="cell-detail">
                            <div className="table-wrapper">
                              <table className="data-table">
                                <thead><tr><th>Date</th><th className="r">Age</th><th className="r">Birds</th><th className="r">Weight</th><th className="r">Price</th><th className="r">Feed from today</th><th className="r">vs today</th></tr></thead>
                                <tbody>
                                  {f.days.map(d => (
                                    <tr key={d.date} className={d.date === f.best_date ? 'row-best' : undefined}>
                                      <td>{fmtDate(d.date)}</td><td className="r num">{d.age}</td><td className="r num">{d.birds.toLocaleString('en-IN')}</td>
                                      <td className="r num">{d.weight_kg} kg</td><td className="r num">₹{d.price}</td><td className="r num">{rs(d.feed_cost)}</td><td className="r num">{signed(d.gain_vs_today)}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </td></tr>
                        )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="panel-foot">An estimate to support the decision — catching crews, trader demand and disease risk still matter.</p>
          </Panel>
          <MarketRates onSaved={load} />
        </>
      )}
    </div>
  );
}
