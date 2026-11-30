import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { Chip } from '../components/ui';
import { todayISO } from '../utils/dates';
import { fmtNum } from '../utils/format';

const blank = () => ({ eggs: '', broken: '', feed_kg: '', mortality: '', culls: '' });
const FIELDS = [
  ['eggs', 'Eggs laid', 'numeric'], ['broken', 'Broken', 'numeric'],
  ['feed_kg', 'Feed (kg)', 'decimal'], ['mortality', 'Mortality', 'numeric'], ['culls', 'Culls', 'numeric'],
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

  const load = () => layerAPI.dashboard().then(r => { setData(r.data); return r.data; }).catch(() => { setData({ flocks: [] }); return null; });
  useEffect(() => { load(); }, []);

  const today = data?.today;
  const rows = (data?.flocks || []).filter(f => f.status === 'ACTIVE');
  const isDue = (f) => !f.entry_today && (!today || f.age_days >= 1);
  const due = rows.filter(isDue);
  const done = rows.filter(f => f.entry_today);

  const start = (f) => { setOpen(f.flock_id); setForm(blank()); setError(''); };

  const save = async (e, f) => {
    e.preventDefault();
    setSaving(true); setError('');
    const n = (v) => (v === '' ? 0 : v);
    try {
      await layerAPI.createDailyEntry({
        flock: f.flock_id, date: todayISO(),
        eggs: n(form.eggs), broken: n(form.broken), feed_kg: n(form.feed_kg), mortality: n(form.mortality), culls: n(form.culls),
      });
      const fresh = await load();
      const next = (fresh?.flocks || []).find(x => x.status === 'ACTIVE' && !x.entry_today && x.age_days >= 1);
      if (next) start(next); else setOpen(null);
      setJustSaved(f.flock_name);
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setSaving(false);
  };

  const card = (f) => {
    const isOpen = open === f.flock_id;
    return (
      <li key={f.flock_id} className={`qe-card ${isOpen ? 'open' : ''}`}>
        <button type="button" className="qe-head" aria-expanded={isOpen} onClick={() => (isOpen ? setOpen(null) : !f.entry_today && start(f))}>
          <span className="qe-farm"><strong>{f.flock_name}</strong> <span className="muted">{f.farm_name} · {f.age_weeks} wk · {fmtNum(f.live_birds)} birds</span></span>
          {f.entry_today ? <Chip tone="ok">Done{f.last_entry_by ? ` · ${f.last_entry_by}` : ''}</Chip> : <Chip tone="warn">Due</Chip>}
        </button>
        {f.entry_today && <p className="qe-done muted small">{fmtNum(f.eggs_today)} eggs · {f.laying_pct_today}% laying</p>}
        {isOpen && (
          <form className="qe-form" onSubmit={e => save(e, f)} aria-label={`Entry for ${f.flock_name}`}>
            <div className="qe-grid qe-grid-3">
              {FIELDS.map(([k, label, mode], i) => (
                <label key={k}>{label}<input inputMode={mode} value={form[k]} autoFocus={i === 0} placeholder="0"
                  onChange={e => setForm({ ...form, [k]: e.target.value })} /></label>
              ))}
            </div>
            {form.eggs !== '' && f.live_birds > 0 && (
              <p className="muted small">Laying {(Number(form.eggs) / f.live_birds * 100).toFixed(1)}% of {fmtNum(f.live_birds)} birds</p>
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
