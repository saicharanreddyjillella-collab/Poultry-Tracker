import { fmtNum } from '../utils/format';
import { gradedTotal } from '../utils/useEggGrades';

/** One number input per egg grade (good eggs), with the total laid = graded + broken. */
export default function GradeInputs({ grades, values, onChange, broken, autoFocus }) {
  const good = gradedTotal(values);
  return (
    <fieldset className="grade-inputs">
      <legend>Good eggs by grade</legend>
      <div className="qe-grid qe-grid-3">
        {grades.map((g, i) => (
          <label key={g.id}>{g.name}<input inputMode="numeric" placeholder="0" autoFocus={autoFocus && i === 0}
            value={values?.[g.id] ?? ''} onChange={e => onChange({ ...values, [g.id]: e.target.value })} /></label>
        ))}
      </div>
      <p className="muted small" aria-live="polite">Eggs laid: <strong>{fmtNum(good + (parseInt(broken, 10) || 0))}</strong> ({fmtNum(good)} good + {fmtNum(parseInt(broken, 10) || 0)} broken)</p>
    </fieldset>
  );
}
