import { useId, type ReactNode } from "react";
import { num } from "../format";
import type { FrameworkRecord, Rule, SourceDoc } from "../types";

const STATUS: Record<FrameworkRecord["status"], [string, string]> = {
  auto_extracted: ["warn", "Auto-extracted, not yet verified"],
  verified: ["good", "Verified by a person"],
  rejected: ["bad", "Rejected"],
  fallback_default: ["bad", "Fallback default, not from official sources"],
};

export function FrameworkStatus({ status, by, at }: { status: string; by?: string | null; at?: string | null }) {
  const [tone, label] = STATUS[status as FrameworkRecord["status"]] ?? ["idle", status];
  return (
    <span className={`chip ${tone}`}>{label}{status === "verified" && by ? ` (${by}, ${at?.slice(0, 10)})` : ""}</span>
  );
}

export function CriteriaCards({ framework }: { framework: FrameworkRecord }) {
  return (
    <>
      <div className="criteria-cards">
        {framework.criteria.map((c) => (
          <div key={c.id}>
            <strong>{c.name}</strong>
            <span>Threshold: {c.threshold === null ? "not found" : `${num(c.threshold)} / ${num(framework.scale.max)}`}</span>
            <span>Weight: {num(c.weight)}</span>
          </div>
        ))}
      </div>
      <p>
        Scale {num(framework.scale.min)} to {num(framework.scale.max)} in steps of {num(framework.scale.step)}
        {framework.checks.step === "default_not_found_in_source" && " (step not stated in the source; default used)"}.{" "}
        Overall threshold: {framework.overall_threshold === null ? "none applied" : num(framework.overall_threshold)}.{" "}
        Stage: {framework.stage === "stage1" ? "first stage" : "full application"}.
      </p>
    </>
  );
}

export function RulesPanel({ rules }: { rules: Rule[] }) {
  return (
    <section className="panel caution">
      <h3>Rules Pentagent does not apply automatically</h3>
      {rules.length === 0 ? <p>No special wording was detected. Read the topic conditions yourself.</p> : (
        <ul>{rules.map((r) => <li key={r.sentence}>{r.sentence}</li>)}</ul>
      )}
    </section>
  );
}

export function SourceList({ sources }: { sources: SourceDoc[] }) {
  if (sources.length === 0) return <p className="empty">No source documents stored yet.</p>;
  return (
    <ul className="sources">
      {sources.map((s) => (
        <li key={s.sha256}>
          <strong>{s.url.startsWith("https://") ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}</strong>
          <small>
            {s.origin === "upload" ? "Uploaded by you" : "Downloaded"} {s.retrieved_at.slice(0, 10)} ·{" "}
            <code title={s.sha256}>SHA-256 {s.sha256.slice(0, 12)}…</code>
          </small>
        </li>
      ))}
    </ul>
  );
}

/** A drop zone that is also an ordinary, keyboard-usable file input. */
export function FilePicker({ label, accept, busy, onFile, big, sub, button = "Choose file" }:
  { label: ReactNode; accept: string; busy?: boolean; onFile: (file: File) => void;
    big?: boolean; sub?: ReactNode; button?: string }) {
  const id = useId();
  const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]; if (file) onFile(file); e.target.value = "";
  };
  return (
    <div className={big ? "drop big" : "drop"} onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => { e.preventDefault(); const file = e.dataTransfer.files[0]; if (file && !busy) onFile(file); }}>
      {big ? (
        <>
          <label htmlFor={id}>{busy ? "Uploading and reading…" : label}</label>
          {sub && <p className="sub">{sub}</p>}
          <input id={id} type="file" accept={accept} disabled={busy} onChange={pick} />
          <label htmlFor={id} className="pick">{button}</label>
        </>
      ) : (
        <>
          <label htmlFor={id}>{busy ? "Uploading and reading…" : label}</label>
          <input id={id} type="file" accept={accept} disabled={busy} onChange={pick} />
        </>
      )}
    </div>
  );
}
