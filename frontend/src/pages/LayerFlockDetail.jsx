import { Fragment, useState, useEffect, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { todayISO } from '../utils/dates';
import { Panel, StatTile } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import ConfirmModal from '../components/ConfirmModal';
import SellSpentHens from '../components/SellSpentHens';
import FlockReport from '../components/FlockReport';
import { fmtDate } from '../utils/format';
import useLayerRules from '../utils/useLayerRules';
import useEggGrades, { gradesPayload } from '../utils/useEggGrades';
import GradeInputs from '../components/GradeInputs';
import LayerEntryEditor from '../components/LayerEntryEditor';
import ReasonDialog from '../components/ReasonDialog';
import useApprovalSave from '../utils/useApprovalSave';
import PendingChanges from '../components/PendingChanges';
import { changeRequestAPI } from '../api/client';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';

export default function LayerFlockDetail() {
  const { id } = useParams();
  const [summary, setSummary] = useState(null);
  const [entries, setEntries] = useState([]);
  const [showDaily, setShowDaily] = useState(false);
  const [daily, setDaily] = useState({ date: todayISO(), shed: '', eggs: '', broken: '', feed_kg: '', mortality: '', culls: '', egg_weight_g: '' });
  const [flock, setFlock] = useState(null);
  const [farmSheds, setFarmSheds] = useState([]);
  const [moves, setMoves] = useState([]);
  const [move, setMove] = useState({ from_shed: '', to_shed: '', birds: '', date: todayISO() });
  const [prodShed, setProdShed] = useState('');
  const [msg, setMsg] = useState('');
  const [editing, setEditing] = useState(null);          // date being edited
  const [prodView, setProdView] = useState('Daily');
  const [pending, setPending] = useState([]);
  const rules = useLayerRules();
  const bySheds = !!rules?.layer_track_by_shed;
  const { grades, gradedOn } = useEggGrades();
  const [dailyGrades, setDailyGrades] = useState({});
  const graded = gradedOn(daily.date);          // days before grading was switched on stay plain counts
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const { isAdmin } = useAuth();            // closing and reopening a flock is the owner's call
  const [showSell, setShowSell] = useState(false);
  const [report, setReport] = useState(null);
  const wantReport = useRef(false);         // an active flock shows its report only once asked for
  const [closing, setClosing] = useState(false);
  const [closeDate, setCloseDate] = useState(todayISO());
  const { run: saveWithApproval, dialogProps: reasonProps } = useApprovalSave();   // a back-dated entry asks for a reason
  const [savingDaily, setSavingDaily] = useState(false);

  const [prod, setProd] = useState(null);
  const load = () => {
    Promise.all([layerAPI.flockSummary(id), layerAPI.dailyEntries({ flock: id }), layerAPI.flockProduction(id, prodShed),
      layerAPI.flock(id), layerAPI.sheds(), layerAPI.shedTransfers(id)])
      .then(([s, e, p, f, sh, mv]) => {
        setSummary(s.data); setEntries(e.data); setProd(p.data);
        setFlock(f.data); setFarmSheds(sh.data.filter(x => x.farm === f.data.farm && x.active)); setMoves(mv.data);
        setLoading(false);
        // A closed flock always shows its report; an active one only after "Report to date".
        if (f.data.status === 'CLOSED' || wantReport.current) {
          layerAPI.flockReport(id).then(r => setReport(r.data)).catch(() => {});
        } else setReport(null);
      })
      .catch(() => setLoading(false));
    changeRequestAPI.list({ app: 'layer', flock: id, status: 'pending' }).then(r => setPending(r.data)).catch(() => setPending([]));
  };
  useEffect(load, [id, prodShed]);

  const errText = (err) => {
    const d = err.response?.data;
    return d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err);
  };
  const submitMove = async (e) => {
    e.preventDefault(); setError(''); setMsg('');
    try {
      await layerAPI.moveBirds({ flock: id, ...move, birds: parseInt(move.birds) || 0 });
      setMsg(`Moved ${move.birds} birds.`);
      setMove({ from_shed: '', to_shed: '', birds: '', date: todayISO() });
      load();
    } catch (err) { setError(errText(err)); }
  };

  const showReportNow = () => {
    wantReport.current = true;
    layerAPI.flockReport(id).then(r => setReport(r.data)).catch(err => setError(errText(err)));
  };
  const doClose = async () => {
    setClosing(false); setError(''); setMsg('');
    try {
      await layerAPI.closeFlock(id, { date: closeDate });
      setMsg(`${flock?.name || 'Flock'} closed.`);
      setShowSell(false);
      load();
    } catch (err) { setError(errText(err)); }
  };
  const doReopen = async () => {
    setError(''); setMsg('');
    try {
      await layerAPI.reopenFlock(id);
      wantReport.current = false;
      setMsg('Flock reopened.');
      load();
    } catch (err) { setError(errText(err)); }
  };

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '0';

  const submitDaily = async (e) => {
    e.preventDefault(); setError(''); setMsg('');
    setSavingDaily(true);
    try {
      const r = await saveWithApproval((extra) => layerAPI.createDailyEntry({
        flock: id, date: daily.date, ...(daily.shed ? { shed: Number(daily.shed) } : {}),
        ...(graded ? { grades: gradesPayload(dailyGrades) } : { eggs: parseInt(daily.eggs) || 0 }),
        broken: parseInt(daily.broken) || 0,
        feed_kg: parseFloat(daily.feed_kg) || 0,
        mortality: parseInt(daily.mortality) || 0, culls: parseInt(daily.culls) || 0,
        egg_weight_g: daily.egg_weight_g === '' ? null : daily.egg_weight_g,
        ...extra,
      }));
      if (r.cancelled) { setSavingDaily(false); return; }
      if (r.pending) setMsg('Sent to the owner for approval. Nothing changes until it is approved.');
      setShowDaily(false);
      setDaily({ date: todayISO(), shed: '', eggs: '', broken: '', feed_kg: '', mortality: '', culls: '', egg_weight_g: '' });
      setDailyGrades({});
      load();
    } catch (err) { setError(errText(err)); }
    setSavingDaily(false);
  };

  if (loading) return <p className="muted page">Loading…</p>;
  if (!summary) return <div className="empty-state"><p>Flock not found.</p></div>;

  const s = summary;
  const profit = s.net_position >= 0;
  const flockSheds = bySheds ? (flock?.sheds || []) : [];
  const split = flockSheds.length > 1;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <button className="back-link" onClick={() => navigate('/layer/flocks')}>&larr; Flocks</button>
          <h1>{s.flock_name}</h1>
          <p className="farm-meta">{s.farm_name} · placed {fmtDate(s.placement_date)} · week {Math.floor(s.age_days / 7)} (day {s.age_days}) · {fmt(s.bird_count)} birds placed
            {s.status !== 'ACTIVE' && ` · closed${flock?.closed_on ? ` ${fmtDate(flock.closed_on)}` : ''}`}</p>
        </div>
        <div className="no-print" style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          {s.status === 'ACTIVE' && <button className="btn btn-secondary" onClick={() => setShowSell(!showSell)}>Sell spent hens</button>}
          {s.status === 'ACTIVE' && !report && <button className="btn btn-secondary" onClick={showReportNow}>Report to date</button>}
          {isAdmin && s.status === 'ACTIVE' && (
            <button className="btn btn-secondary" disabled={s.live_birds > 0} onClick={() => { setCloseDate(todayISO()); setClosing(true); }}>Close flock</button>)}
          {isAdmin && s.status !== 'ACTIVE' && <button className="btn btn-secondary" onClick={doReopen}>Reopen flock</button>}
          {s.status === 'ACTIVE' && <button className="btn btn-primary" onClick={() => setShowDaily(!showDaily)}>+ Daily Entry</button>}
        </div>
      </div>
      {isAdmin && s.status === 'ACTIVE' && s.live_birds > 0 && (
        <p className="muted small no-print" role="note">{fmt(s.live_birds)} birds still in the flock — sell or record them first</p>
      )}

      {error && <div className="error-msg" role="alert">{error}</div>}
      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}

      {showSell && s.status === 'ACTIVE' && (
        <SellSpentHens flockId={id} sheds={flockSheds}
                       onCancel={() => setShowSell(false)}
                       onDone={(m) => { setShowSell(false); setMsg(m); load(); }} />
      )}

      {report && <FlockReport report={report} onPrint={() => window.print()} />}

      {showDaily && (
        <Panel title="Daily entry">
          <form onSubmit={submitDaily} className="panel-body">
            <div className="form-row">
              <div className="form-group"><label>Date *</label><input type="date" value={daily.date} max={todayISO()} onChange={e => setDaily({ ...daily, date: e.target.value })} required /></div>
              {split && (
                <div className="form-group"><label htmlFor="daily-shed">Shed *</label>
                  <select id="daily-shed" value={daily.shed} required onChange={e => setDaily({ ...daily, shed: e.target.value })}>
                    <option value="">Pick…</option>
                    {flockSheds.filter(x => x.live_birds > 0).map(x => <option key={x.shed} value={x.shed}>{x.name} ({x.live_birds.toLocaleString('en-IN')})</option>)}
                  </select></div>
              )}
              {!graded && <div className="form-group"><label>Eggs laid</label><input type="text" inputMode="numeric" value={daily.eggs} onChange={e => setDaily({ ...daily, eggs: e.target.value })} /></div>}
              <div className="form-group"><label>Broken</label><input type="text" inputMode="numeric" value={daily.broken} onChange={e => setDaily({ ...daily, broken: e.target.value })} /></div>
            </div>
            {graded && <GradeInputs grades={grades} values={dailyGrades} broken={daily.broken} onChange={setDailyGrades} />}
            <div className="form-row">
              <div className="form-group"><label>Feed (kg)</label><input type="text" inputMode="decimal" value={daily.feed_kg} onChange={e => setDaily({ ...daily, feed_kg: e.target.value })} /></div>
              <div className="form-group"><label>Mortality</label><input type="text" inputMode="numeric" value={daily.mortality} onChange={e => setDaily({ ...daily, mortality: e.target.value })} /></div>
              <div className="form-group"><label>Culls</label><input type="text" inputMode="numeric" value={daily.culls} onChange={e => setDaily({ ...daily, culls: e.target.value })} /></div>
              <div className="form-group"><label>Egg weight (g)</label><input type="text" inputMode="decimal" placeholder="optional" value={daily.egg_weight_g} onChange={e => setDaily({ ...daily, egg_weight_g: e.target.value })} /></div>
            </div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowDaily(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={savingDaily}>Save Entry</button>
            </div>
          </form>
        </Panel>
      )}

      <div className="stats-grid tiles">
        <StatTile label="Live birds" value={fmt(s.live_birds)} note={`${fmt(s.total_mortality)} dead · ${fmt(s.total_culls)} culled`} />
        <StatTile label="Total eggs" value={fmt(s.total_eggs)} note={`${fmt(s.eggs_sold)} sold`} />
        <StatTile label="Eggs in stock" value={fmt(s.egg_stock)} note={`${fmt(Math.floor(s.egg_stock / 30))} trays`} />
        <StatTile label="Cost per egg" value={s.cost_per_egg != null ? `₹${fmt(s.cost_per_egg)}` : '—'} />
      </div>
      <div className="stats-grid tiles">
        <StatTile label="Total cost" value={`₹${fmt(s.total_cost)}`} />
        <StatTile label="Egg sales" value={`₹${fmt(s.egg_revenue)}`} />
        <StatTile label="Net position" value={`₹${fmt(s.net_position)}`} tone={profit ? 'ok' : 'danger'} />
      </div>

      {flockSheds.length > 0 && (
        <Panel title="Sheds" actions={<span className="muted small">{flockSheds.length} shed{flockSheds.length === 1 ? '' : 's'}</span>}>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Shed</th><th className="r">Placed</th><th className="r">Live now</th></tr></thead>
              <tbody>
                {flockSheds.map(x => (
                  <tr key={x.shed}>
                    <td className="cell-main"><span className="cell-title">{x.name}</span></td>
                    <td data-label="Placed" className="r num">{fmt(x.placed)}</td>
                    <td data-label="Live now" className="r num"><strong>{fmt(x.live_birds)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {s.status === 'ACTIVE' && farmSheds.length > 1 && (
            <form className="inline-form" onSubmit={submitMove} aria-label="Move birds">
              <div className="form-group"><label htmlFor="mv-from">Move from</label>
                <select id="mv-from" value={move.from_shed} required onChange={e => setMove({ ...move, from_shed: e.target.value })}>
                  <option value="">Shed…</option>
                  {flockSheds.filter(x => x.live_birds > 0).map(x => <option key={x.shed} value={x.shed}>{x.name}</option>)}
                </select></div>
              <div className="form-group"><label htmlFor="mv-to">To</label>
                <select id="mv-to" value={move.to_shed} required onChange={e => setMove({ ...move, to_shed: e.target.value })}>
                  <option value="">Shed…</option>
                  {farmSheds.filter(x => String(x.id) !== String(move.from_shed)).map(x => <option key={x.id} value={x.id}>{x.name}</option>)}
                </select></div>
              <div className="form-group"><label htmlFor="mv-birds">Birds</label>
                <input id="mv-birds" inputMode="numeric" value={move.birds} required onChange={e => setMove({ ...move, birds: e.target.value })} /></div>
              <div className="form-group"><label htmlFor="mv-date">Date</label>
                <input id="mv-date" type="date" value={move.date} max={todayISO()} required onChange={e => setMove({ ...move, date: e.target.value })} /></div>
              <button type="submit" className="btn btn-secondary">Move birds</button>
            </form>
          )}
          {moves.length > 0 && (
            <p className="panel-foot">Moves: {moves.map(m => `${fmtDate(m.date)} ${m.birds.toLocaleString('en-IN')} ${m.from_name} → ${m.to_name}`).join(' · ')}</p>
          )}
        </Panel>
      )}

      <PendingChanges rows={pending} app="layer" title="Waiting for the owner's approval" onDecided={load} />

      <Panel title="Production" actions={<>
        <span className="seg" role="group" aria-label="Production view">
          {['Daily', 'Weekly'].map(v => <button key={v} type="button" className={`seg-btn ${prodView === v ? 'on' : ''}`} aria-pressed={prodView === v} onClick={() => setProdView(v)}>{v}</button>)}
        </span>
        {split && (
        <select className="filter-select" aria-label="Shed" value={prodShed} onChange={e => setProdShed(e.target.value)}>
          <option value="">Whole flock</option>
          {flockSheds.map(x => <option key={x.shed} value={x.shed}>{x.name}</option>)}
        </select>)}</>}>
        {prod && prod.rows.length ? (
          <>
            <div className="panel-body">
              <div className="stats-grid tiles">
                <StatTile label="Average laying" value={prod.avg_laying_pct} unit="%" />
                <StatTile label="Peak laying" value={prod.peak_laying_pct} unit="%" />
                <StatTile label="Feed per egg" value={prod.feed_per_egg_g != null ? prod.feed_per_egg_g : '—'} unit={prod.feed_per_egg_g != null ? 'g' : undefined} />
                <StatTile label="Total feed" value={fmt(prod.total_feed_kg)} unit="kg" />
              </div>
              <div className="stats-grid tiles">
                <StatTile label="Eggs per hen housed" value={prod.hen_housed_eggs ?? '—'} note={`${fmt(prod.birds_housed)} birds housed`} />
                <StatTile label="Feed per dozen" value={prod.feed_per_dozen_kg ?? '—'} unit={prod.feed_per_dozen_kg != null ? 'kg' : undefined} />
                <StatTile label="Egg weight" value={prod.avg_egg_weight_g ?? '—'} unit={prod.avg_egg_weight_g != null ? 'g' : undefined} note={prod.avg_egg_weight_g != null ? 'average of days weighed' : 'not weighed yet'} />
                <StatTile label="Peak week" value={prod.peak_week ?? '—'} note={prod.peak_week != null ? 'week of age' : undefined} />
              </div>
              {prodView === 'Weekly' && prod.weeks.length > 1 && (
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={prod.weeks}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4EAF0" vertical={false} />
                    <XAxis dataKey="week" label={{ value: 'Week of age', position: 'insideBottom', offset: -2 }} />
                    <YAxis yAxisId="pct" domain={[0, 100]} unit="%" width={44} />
                    <YAxis yAxisId="hh" orientation="right" width={44} />
                    <Tooltip />
                    <Legend />
                    <Line yAxisId="pct" type="monotone" dataKey="laying_pct" name="Laying %" stroke="#0E7C66" strokeWidth={2} />
                    <Line yAxisId="hh" type="monotone" dataKey="hen_housed_eggs" name="Eggs per hen housed" stroke="#1D4ED8" strokeWidth={1.5} />
                  </LineChart>
                </ResponsiveContainer>
              )}
              {prodView === 'Daily' && prod.rows.length > 1 && (
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={prod.rows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4EAF0" vertical={false} />
                    <XAxis dataKey="day" label={{ value: 'Day', position: 'insideBottom', offset: -2 }} />
                    <YAxis yAxisId="pct" domain={[0, 100]} unit="%" width={44} />
                    <YAxis yAxisId="g" orientation="right" unit=" g" width={52} />
                    <Tooltip />
                    <Legend />
                    <Line yAxisId="pct" type="monotone" dataKey="laying_pct" name="Laying %" stroke="#0E7C66" strokeWidth={2} dot={false} />
                    <Line yAxisId="g" type="monotone" dataKey="feed_per_egg_g" name="Feed per egg (g)" stroke="#C2410C" strokeWidth={1.5} strokeDasharray="4 4" dot={false} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
            {prodView === 'Weekly' && (
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="Production by week">
                <thead><tr><th>Week</th><th className="r">Eggs</th><th className="r">Laying %</th><th className="r">Per hen housed</th><th className="r">Feed/bird</th><th className="r">Feed/egg</th><th className="r">Feed/dozen</th><th className="r">Egg wt</th><th className="r">Losses</th><th className="r">Live</th></tr></thead>
                <tbody>
                  {prod.weeks.slice().reverse().map(w => (
                    <tr key={w.week}>
                      <td className="cell-main"><span className="cell-title">Week {w.week}</span> <span className="muted">{fmtDate(w.from)}{w.to !== w.from ? ` – ${fmtDate(w.to)}` : ''}{w.days < 7 ? ` · ${w.days} day${w.days === 1 ? '' : 's'}` : ''}</span></td>
                      <td data-label="Eggs" className="r num">{fmt(w.eggs)}</td>
                      <td data-label="Laying %" className="r num">{w.laying_pct}%</td>
                      <td data-label="Per hen housed" className="r num">{w.hen_housed_eggs ?? '—'}</td>
                      <td data-label="Feed/bird" className="r num">{w.feed_per_bird_g != null ? `${w.feed_per_bird_g} g` : '—'}</td>
                      <td data-label="Feed/egg" className="r num">{w.feed_per_egg_g != null ? `${w.feed_per_egg_g} g` : '—'}</td>
                      <td data-label="Feed/dozen" className="r num">{w.feed_per_dozen_kg != null ? `${w.feed_per_dozen_kg} kg` : '—'}</td>
                      <td data-label="Egg wt" className="r num">{w.egg_weight_g != null ? `${w.egg_weight_g} g` : '—'}</td>
                      <td data-label="Losses" className={`r num ${w.mortality + w.culls ? 'tone-warn' : ''}`}>{w.mortality + w.culls}{w.mortality_pct ? ` (${w.mortality_pct}%)` : ''}</td>
                      <td data-label="Live" className="r num">{fmt(w.live_birds)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
            {prodView === 'Daily' && (
            <div className="table-wrapper">
              <table className="data-table cards-on-phone">
                <thead><tr><th>Date</th><th></th><th className="r">Eggs</th><th className="r">Laying %</th><th className="r">Feed/egg</th><th className="r">Broken</th><th className="r">Feed kg</th><th className="r">Mort.</th><th className="r">Culls</th><th className="r">Live</th><th className="r">Total eggs</th></tr></thead>
                <tbody>
                  {prod.rows.slice().reverse().map((r) => {
                    const dayEntries = (entries || []).filter(e => e.date === r.date && (!prodShed || String(e.shed) === String(prodShed)));
                    return (
                    <Fragment key={r.date}>
                    <tr>
                      <td className="cell-main"><span className="cell-title">{fmtDate(r.date)}</span> <span className="muted">day {r.day}</span></td>
                      <td className="cell-action">{dayEntries.length > 0 && (
                        <button type="button" className="btn btn-secondary btn-sm" aria-label={`Edit ${r.date}`} onClick={() => setEditing(editing === r.date ? null : r.date)}>
                          {editing === r.date ? 'Close' : 'Edit'}</button>)}</td>
                      <td data-label="Eggs" className="r num">{fmt(r.eggs)}</td>
                      <td data-label="Laying %" className="r num">{r.laying_pct}%</td>
                      <td data-label="Feed/egg" className="r num">{r.feed_per_egg_g != null ? `${r.feed_per_egg_g} g` : '—'}</td>
                      <td data-label="Broken" className="r num">{r.broken}</td>
                      <td data-label="Feed kg" className="r num">{fmt(r.feed_kg)}</td>
                      <td data-label="Mort." className={`r num ${r.mortality ? 'tone-warn' : ''}`}>{r.mortality}</td>
                      <td data-label="Culls" className="r num">{r.culls}</td>
                      <td data-label="Live" className="r num">{fmt(r.live_birds)}</td>
                      <td data-label="Total eggs" className="r num">{fmt(r.cumulative_eggs)}</td>
                    </tr>
                    {editing === r.date && (
                      <tr><td colSpan={11} className="cell-detail">
                        {dayEntries.map(e => (
                          <LayerEntryEditor key={e.id} entry={e} onCancel={() => setEditing(null)}
                                            onDone={(m) => { setEditing(null); setMsg(m); load(); }} />
                        ))}
                      </td></tr>
                    )}
                    </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
            )}
          </>
        ) : <p className="panel-body muted">No daily entries yet. Add one to track laying % and feed per egg.</p>}
      </Panel>

      <Panel title="Cost breakdown">
        {s.cost_lines?.length ? (
          <div className="table-wrapper">
            <table className="data-table">
              <thead><tr><th>Category</th><th className="r">Amount</th><th className="r">Share</th></tr></thead>
              <tbody>
                {s.cost_lines.map((l, i) => (
                  <tr key={i}><td>{l.category}</td><td className="r num">₹{fmt(l.amount)}</td>
                    <td className="r num muted">{Number(s.total_cost) ? Math.round(Number(l.amount) / Number(s.total_cost) * 100) : 0}%</td></tr>
                ))}
              </tbody>
              <tfoot><tr className="row-total"><td>Total</td><td className="r num">₹{fmt(s.total_cost)}</td><td /></tr></tfoot>
            </table>
          </div>
        ) : <p className="panel-body muted">No costs charged yet.</p>}
      </Panel>
      <ReasonDialog {...reasonProps} title="Needs the owner's approval" />
      {closing && (
        <ConfirmModal open title="Close flock"
          message={<>Close {s.flock_name}? No birds are left in it. Its cost centre is retired and its figures are final; you can reopen it later.
            {' '}<label className="muted small" htmlFor="close-date">Closing date </label>
            <input id="close-date" type="date" value={closeDate} max={todayISO()} onChange={e => setCloseDate(e.target.value)} /></>}
          confirmText="Close flock" onConfirm={doClose} onCancel={() => setClosing(false)} />
      )}
    </div>
  );
}
