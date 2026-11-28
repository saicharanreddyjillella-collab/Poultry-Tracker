import { Fragment, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { insightsAPI, hatcheryAPI, getErrorMessage } from '../api/client';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import '../styles/insights.css';

const pct = (v) => (v == null ? '—' : `${v}%`);
const VERDICT_TONE = { high: 'danger', medium: 'warn', ok: 'ok' };
const VERDICT_TEXT = { high: 'Above limit', medium: 'Worse than average', ok: 'OK' };

function HatcheryList({ onChange }) {
  const [rows, setRows] = useState([]);
  const [name, setName] = useState('');
  const [msg, setMsg] = useState('');
  const load = () => hatcheryAPI.list().then(r => setRows(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  const act = async (fn, ok) => {
    setMsg('');
    try { await fn(); setMsg(ok); load(); onChange(); } catch (err) { setMsg(getErrorMessage(err)); }
  };
  return (
    <Panel title="Hatchery list">
      <p className="panel-body muted small" style={{ paddingBottom: 0 }}>Supervisors pick from this list when they place a flock.
        A hatchery that has flocks can't be removed — mark it “not used” so it disappears from new flocks but stays in history.</p>
      {msg && <div className="alert-banner" style={{ margin: '0.75rem 1rem 0' }}>{msg}</div>}
      <form className="loc-row inline-form" onSubmit={e => { e.preventDefault(); act(() => hatcheryAPI.create({ name }), `Added ${name}.`).then(() => setName('')); }}>
        <div className="form-group"><label>New hatchery</label>
          <input value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Sri Venkateswara Hatcheries" required /></div>
        <button type="submit" className="btn btn-primary">Add</button>
      </form>
      <div className="table-wrapper">
        <table className="data-table cards-on-phone">
          <thead><tr><th>Name</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {rows.map(h => (
              <tr key={h.id}>
                <td className="cell-main"><span className="cell-title">{h.name}</span></td>
                <td className="cell-action">{h.active ? <Chip tone="ok">In use</Chip> : <Chip>Not used</Chip>}</td>
                <td className="cell-wide row-actions">
                  <button className="btn btn-secondary btn-sm" onClick={() => act(() => hatcheryAPI.update(h.id, { active: !h.active }), `${h.name} updated.`)}>
                    {h.active ? 'Mark not used' : 'Use again'}
                  </button>
                  <button className="btn btn-secondary btn-sm btn-danger-text" onClick={() => act(() => hatcheryAPI.remove(h.id), `Removed ${h.name}.`)}>Remove</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

/** Admin: chick quality compared across hatcheries. */
export default function Hatcheries() {
  const [days, setDays] = useState(180);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [openRow, setOpenRow] = useState(null);
  const load = () => insightsAPI.hatcheries(days).then(r => { setData(r.data); setError(''); })
    .catch(err => setError(getErrorMessage(err)));
  useEffect(() => { load(); }, [days]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Chick Quality by Hatchery</h1>
          <p className="farm-meta">How each hatchery's chicks did on your farms: first-week mortality (days 1–7 — mostly chick
            quality), dead on arrival and chick weight. Use it when you complain to a hatchery or decide where to buy.</p>
        </div>
        <Link to="/insights" className="btn btn-secondary">← Insights</Link>
      </div>
      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          {data.hatcheries.length > 0 && (
            <div className="stats-grid tiles">
              <StatTile label="First-week mortality, all" value={pct(data.overall.week1_pct)} note={`limit ${data.first_week_limit_pct}%`}
                        tone={data.overall.week1_pct > data.first_week_limit_pct ? 'danger' : undefined} />
              <StatTile label="Dead on arrival, all" value={pct(data.overall.doa_pct)} />
              <StatTile label="Flocks" value={data.overall.flocks_count} />
            </div>
          )}
          <Panel title="Hatcheries" actions={
            <select className="filter-select" aria-label="Flocks placed in the last" value={days} onChange={e => setDays(parseInt(e.target.value))}>
              {[90, 180, 365, 730].map(d => <option key={d} value={d}>Placed in the last {d} days</option>)}
            </select>}>
            {data.hatcheries.length === 0 ? <p className="panel-body muted">No flocks placed in this period.</p> : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead>
                    <tr><th>Hatchery</th><th className="r">Flocks</th><th className="r">Chicks</th><th className="r">1st-week mortality</th><th className="r">Over limit</th>
                      <th className="r">Dead on arrival</th><th className="r">Avg chick wt</th><th className="r">Final mortality</th><th>Verdict</th></tr>
                  </thead>
                  <tbody>
                    {data.hatcheries.map(h => {
                      const key = h.hatchery_id ?? 'none';
                      return (
                        <Fragment key={key}>
                          <tr className="hatchery-row row-toggle" aria-expanded={openRow === key} onClick={() => setOpenRow(openRow === key ? null : key)}>
                            <td className="cell-main"><strong className="cell-title">{h.name}</strong>{h.active === false && <span className="muted"> · not used</span>}
                              <div className="cell-sub toggle-hint">{openRow === key ? '▾ hide flocks' : '▸ show flocks'}</div></td>
                            <td data-label="Flocks" className="r num">{h.flocks_count}</td>
                            <td data-label="Chicks" className="r num">{h.chicks.toLocaleString('en-IN')}</td>
                            <td data-label="1st-week mortality" className="r num"><strong>{pct(h.week1_pct)}</strong>{h.week1_flocks < h.flocks_count && <span className="cell-sub">{h.week1_flocks} past week 1</span>}</td>
                            <td data-label="Over limit" className="r num">{h.over_limit_flocks || '—'}</td>
                            <td data-label="Dead on arrival" className="r num">{h.doa} ({pct(h.doa_pct)})</td>
                            <td data-label="Avg chick wt" className="r num">{h.avg_chick_weight_g ? `${h.avg_chick_weight_g} g` : '—'}</td>
                            <td data-label="Final mortality" className="r num">{pct(h.final_mortality_pct)}</td>
                            <td data-label="Verdict">{h.verdict_level ? <span title={h.verdict}><Chip tone={VERDICT_TONE[h.verdict_level]}>{VERDICT_TEXT[h.verdict_level]}</Chip></span> : <span className="muted">too early</span>}</td>
                          </tr>
                          {openRow === key && (
                            <tr><td colSpan={9} className="cell-detail">
                              <p>{h.verdict}</p>
                              <div className="table-wrapper">
                                <table className="data-table">
                                  <thead><tr><th>Farm</th><th>Placed</th><th className="r">Chicks</th><th className="r">1st week</th><th className="r">DOA</th><th className="r">Chick wt</th></tr></thead>
                                  <tbody>
                                    {h.flocks.map(f => (
                                      <tr key={f.flock_id}>
                                        <td><Link to={`/flocks/${f.flock_id}`}>{f.farm_name}</Link></td>
                                        <td>{fmtDate(f.placement_date)}</td>
                                        <td className="r num">{f.chicks.toLocaleString('en-IN')}</td>
                                        <td className={`r num ${f.over_limit ? 'tone-danger' : ''}`}>{f.week1_pct == null ? <span className="muted">in week 1</span> : `${f.week1_mortality} (${f.week1_pct}%)`}</td>
                                        <td className="r num">{f.doa}</td>
                                        <td className="r num">{f.chick_weight_g ? `${f.chick_weight_g} g` : '—'}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            </td></tr>
                          )}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}
      <HatcheryList onChange={load} />
    </div>
  );
}
