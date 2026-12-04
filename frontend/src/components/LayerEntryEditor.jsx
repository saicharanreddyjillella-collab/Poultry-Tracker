import { useState } from 'react';
import { layerAPI, getErrorMessage } from '../api/client';
import useApprovalSave from '../utils/useApprovalSave';
import ReasonDialog from './ReasonDialog';
import { fmtDate } from '../utils/format';

const FIELDS = [['eggs', 'Eggs laid', 'numeric'], ['broken', 'Broken', 'numeric'], ['feed_kg', 'Feed (kg)', 'decimal'],
  ['mortality', 'Mortality', 'numeric'], ['culls', 'Culls', 'numeric']];

/** Change or delete one layer daily entry. Inside the edit window it saves at once; older dates
 *  ask for a reason and go to the owner for approval (the owner is never limited). */
export default function LayerEntryEditor({ entry, onDone, onCancel }) {
  const [form, setForm] = useState(Object.fromEntries(FIELDS.map(([k]) => [k, String(entry[k] ?? '')])));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const { run, dialogProps } = useApprovalSave();

  const go = async (call, done) => {
    setBusy(true); setError('');
    try {
      const r = await run(call);
      if (r.pending) onDone('Sent to the owner for approval. Nothing changes until it is approved.');
      else if (!r.cancelled) onDone(done);
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setBusy(false);
  };

  const save = (e) => {
    e.preventDefault();
    const changed = Object.fromEntries(FIELDS.map(([k]) => [k, form[k] === '' ? 0 : form[k]]));
    go((extra) => layerAPI.updateDailyEntry(entry.id, { ...changed, ...extra }), `Saved ${fmtDate(entry.date)}.`);
  };
  const remove = () => go((extra) => layerAPI.deleteDailyEntry(entry.id, extra), `Deleted the entry for ${fmtDate(entry.date)}.`);

  return (
    <>
    <form className="entry-editor" onSubmit={save} aria-label={`Edit entry ${entry.date}${entry.shed_name ? ` ${entry.shed_name}` : ''}`}>
      <p className="muted small">{fmtDate(entry.date)}{entry.shed_name ? ` · ${entry.shed_name}` : ''}{entry.entered_by ? ` · entered by ${entry.entered_by}` : ''}</p>
      <div className="qe-grid qe-grid-3">
        {FIELDS.map(([k, label, mode]) => (
          <label key={k}>{label}<input inputMode={mode} value={form[k]} onChange={e => setForm({ ...form, [k]: e.target.value })} /></label>
        ))}
      </div>
      {error && <p className="error-msg" role="alert">{error}</p>}
      <div className="form-actions">
        <button type="button" className="btn btn-secondary btn-danger-text" disabled={busy} onClick={remove}>Delete entry</button>
        <span className="head-spacer" />
        <button type="button" className="btn btn-secondary" onClick={onCancel}>Cancel</button>
        <button type="submit" className="btn btn-primary" disabled={busy}>Save changes</button>
      </div>
    </form>
    {/* outside the form: a form inside a form would submit the outer one */}
    <ReasonDialog {...dialogProps} title="Needs the owner's approval" />
    </>
  );
}
