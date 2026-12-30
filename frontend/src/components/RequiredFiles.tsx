import { useId, useState } from "react";
import { fileProblem } from "../flow";

export interface Extras { organisations: string; letters: File[]; budget: File | null; confirmed: boolean }
export interface Needs { letters: boolean; budget_table: boolean }

export const NO_EXTRAS: Extras = { organisations: "", letters: [], budget: null, confirmed: false };

/** A whole number from 1 to 200, else null. */
export const organisationCount = (text: string) => {
  const n = Number(text);
  return /^\d+$/.test(text.trim()) && n >= 1 && n <= 200 ? n : null;
};

const same = (a: File, b: File) => a.name === b.name && a.size === b.size;

/** What a call needs besides the proposal: the number of organisations, the documents this call asks for,
 *  and a confirmation that the text may be sent to development model services. */
export default function RequiredFiles({ needs, value, busy, onChange }:
  { needs: Needs; value: Extras; busy?: boolean; onChange: (next: Extras) => void }) {
  const id = useId();
  const [problem, setProblem] = useState("");
  const count = organisationCount(value.organisations);
  const missing = count === null ? null : Math.max(count - value.letters.length, 0);
  const add = (list: FileList | null) => {
    const picked = Array.from(list ?? []);
    const bad = picked.find((f) => fileProblem(f));
    setProblem(bad ? `${bad.name}: ${fileProblem(bad)}` : "");
    const fresh = picked.filter((f) => !fileProblem(f) && !value.letters.some((l) => same(l, f)));
    if (fresh.length) onChange({ ...value, letters: [...value.letters, ...fresh] });
  };
  return (
    <div className="extras">
      <label className="field">How many organisations are in your consortium?
        <input type="number" min={1} max={200} inputMode="numeric" value={value.organisations} disabled={busy}
          onChange={(e) => onChange({ ...value, organisations: e.target.value })} />
      </label>

      {needs.budget_table && (
        <>
          <label className="field" htmlFor={`${id}-budget`}>Detailed budget table (Excel, PDF or Word)</label>
          <input id={`${id}-budget`} type="file" accept=".xlsx,.pdf,.docx" disabled={busy}
            onChange={(e) => onChange({ ...value, budget: e.target.files?.[0] ?? null })} />
          <p className={value.budget ? "muted small" : "panel caution"} role="status">
            {value.budget ? `${value.budget.name} added. It is not read.`
              : "Not added. You can continue, but the application is incomplete without it."}
          </p>
        </>
      )}

      {needs.letters && (<>
      <label className="field" htmlFor={id}>Letters of commitment, one from each organisation (PDF or Word)</label>
      <input id={id} type="file" multiple accept=".pdf,.docx" disabled={busy}
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      {value.letters.length > 0 && (
        <ul className="letters">
          {value.letters.map((f) => (
            <li key={`${f.name}/${f.size}`}>{f.name}{" "}
              <button type="button" className="link" disabled={busy}
                onClick={() => onChange({ ...value, letters: value.letters.filter((l) => l !== f) })}>
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      {problem && <p className="panel danger" role="alert">{problem}</p>}
      {missing !== null && (
        <p className={missing ? "panel caution" : "muted small"} role="status">
          {missing
            ? `${missing} of ${count} letters still missing. You can continue, but the proposal is not eligible without them.`
            : `${count} of ${count} letters added. They are counted, not read.`}
        </p>
      )}
      </>)}

      <label className="tick">
        <input type="checkbox" checked={value.confirmed} disabled={busy}
          onChange={(e) => onChange({ ...value, confirmed: e.target.checked })} />
        {" "}This is public or test text. I understand it may be kept by the model services used.
      </label>
    </div>
  );
}
