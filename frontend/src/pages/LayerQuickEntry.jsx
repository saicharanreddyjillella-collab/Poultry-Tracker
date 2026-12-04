import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { Chip } from '../components/ui';
import { todayISO } from '../utils/dates';
import { fmtNum } from '../utils/format';
import useEggGrades, { gradedTotal, gradesPayload } from '../utils/useEggGrades';
import GradeInputs from '../components/GradeInputs';

const blank = () => ({ eggs: '', broken: '', feed_kg: '', mortality: '', culls: '', egg_weight_g: '', grades: {} });
const FIELDS = [
  ['eggs', 'Eggs laid', 'numeric'], ['broken', 'Broken', 'numeric'],
  ['feed_kg', 'Feed (kg)', 'decimal'], ['mortality', 'Mortality', 'numeric'], ['culls', 'Culls', 'numeric'],
  ['egg_weight_g', 'Egg weight (g)', 'decimal'],
];

/** Today's layer entries, made for a phone in the shed: every active flock, due first;
 *  tap a flock, fill eggs / broken / feed / deaths, save — the next due flock opens. */
export default function LayerQuickEntry() {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);
  const [form, setForm] = useState(blank());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [justSaved, setJustSaved] = useState('');
  const { grades } = useEggGrades();
  const graded = grades?.length > 0;
  const fields = graded ? FIELDS.filter(([k]) => k !== 'eggs') : FIELDS;
  const eggsLaid = graded ? gradedTotal(form.grades) + (parseInt(form.broken, 10) || 0) : form.eggs;

  const load = () => layerAPI.dashboard().then(r => { setData(r.data); return r.data; }).catch(() => { setData({ flocks: [] }); return null; });
  useEffect(() => { load(); }, []);

  // One card per flock, or per shed when the flock is tracked by shed.
  const unitsOf = (flocks) => flocks.filter(f => f.status === 'ACTIVE' && f.age_days >= 1).flatMap(f => (f.sheds?.length
    ? f.sheds.map(sh => ({ ...f, key: `${f.flock_id}-${sh.shed}`, shed: sh.shed, shed_name: sh.name, live_birds: sh.live_birds,
      entry_today: sh.entry_today, last_entry_by: sh.entered_by, eggs_today: sh.eggs_today, laying_pct_today: sh.laying_pct_today }))
    : [{ ...f, key: String(f.flock_id), shed: null }]));
  const rows = unitsOf(data?.flocks || []);
  const due = rows.filter(f => !f.entry_today);
  const done = rows.filter(f => f.entry_today);
  const title = (f) => (f.shed_name ? `${f.flock_name} · ${f.shed_name}` : f.flock_name);

  const start = (f) => { setOpen(f.key); setForm(blank()); setError(''); };

  const save = async (e, f) => {
    e.preventDefault();
    setSaving(true); setError('');
    const n = (v) => (v === '' ? 0 : v);
    try {
      await layerAPI.createDailyEntry({
        flock: f.flock_id, date: todayISO(), ...(f.shed ? { shed: f.shed } : {}),
        ...(graded ? { grades: gradesPayload(form.grades) } : { eggs: n(form.eggs) }),
        broken: n(form.broken), feed_kg: n(form.feed_kg), mortality: n(form.mortality), culls: n(form.culls),
        egg_weight_g: form.egg_weight_g === '' ? null : form.egg_weight_g,
      });
      const fresh = await load();
      const next = unitsOf(fresh?.flocks || []).find(x => !x.entry_today);
      if (next) start(next); else setOpen(null);
      setJustSaved(title(f));
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setSaving(false);
  };

  const card = (f) => {
    const isOpen = open === f.key;
    return (
      <li key={f.key} className={`qe-card ${isOpen ? 'open' : ''}`}>
        <button type="button" className="qe-head" aria-expanded={isOpen} onClick={() => (isOpen ? setOpen(null) : !f.entry_today && start(f))}>
          <span className="qe-farm"><strong>{title(f)}</strong> <span className="muted">{f.farm_name} · {f.age_weeks} wk · {fmtNum(f.live_birds)} birds</span></span>
          {f.entry_today ? <Chip tone="ok">Done{f.last_entry_by ? ` · ${f.last_entry_by}` : ''}</Chip> : <Chip tone="warn">Due</Chip>}
        </button>
        {f.entry_today && f.eggs_today != null && <p className="qe-done muted small">{fmtNum(f.eggs_today)} eggs{f.laying_pct_today != null ? ` · ${f.laying_pct_today}% laying` : ''}</p>}
        {isOpen && (
          <form className="qe-form" onSubmit={e => save(e, f)} aria-label={`Entry for ${title(f)}`}>
            {graded && <GradeInputs grades={grades} values={form.grades} broken={form.broken} autoFocus
              onChange={g => setForm({ ...form, grades: g })} />}
            <div className="qe-grid qe-grid-3">
              {fields.map(([k, label, mode], i) => (
                <label key={k}>{label}<input inputMode={mode} value={form[k]} autoFocus={!graded && i === 0} placeholder={k === 'egg_weight_g' ? 'optional' : '0'}
                  onChange={e => setForm({ ...form, [k]: e.target.value })} /></label>
              ))}
            </div>
            {eggsLaid !== '' && Number(eggsLaid) > 0 && f.live_birds > 0 && (
              <p className="muted small">Laying {(Number(eggsLaid) / f.live_birds * 100).toFixed(1)}% of {fmtNum(f.live_birds)} birds</p>
            )}
            {error && <p className="error-msg" role="alert">{error}</p>}
            <div className="qe-actions">
              <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Save entry'}</button>
              <Link to={`/layer/flocks/${f.flock_id}`} className="btn btn-secondary">Open flock</Link>
            </div>
          </form>
        )}
      </li>
    );
  };

  return (
    <div className="page quick-entry">
      <div className="page-header">
        <div>
          <h1>Today's entries</h1>
          <p className="farm-meta">{new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}
            {rows.length > 0 && <> · {done.length} of {done.length + due.length} done</>}</p>
        </div>
      </div>
      {justSaved && <div className="alert-banner alert-banner-success" role="status">Saved {justSaved}.{due.length === 0 && ' All entries for today are done.'}</div>}
      {!data ? <p className="muted">Loading…</p> : rows.length === 0 ? (
        <p className="panel panel-body muted">No active flocks. <Link to="/layer/flocks">Add a flock →</Link></p>
      ) : (
        <>
          {due.length > 0 && <><h2 className="section-h">To enter ({due.length})</h2><ul className="qe-list">{due.map(card)}</ul></>}
          {done.length > 0 && <><h2 className="section-h">Done today ({done.length})</h2><ul className="qe-list">{done.map(card)}</ul></>}
        </>
      )}
    </div>
  );
}
