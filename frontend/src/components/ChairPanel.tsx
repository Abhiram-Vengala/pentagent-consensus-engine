import { text } from "../format";
import type { Chair } from "../types";

const words = (value: unknown) => text(value).replace(/_/g, " ");

/** One readable sentence for the Chair's structured disagreement and minority entries. */
export function line(item: unknown): string {
  if (typeof item !== "object" || item === null) return words(item);
  const e = item as Record<string, unknown>;
  if (e.summary !== undefined) {
    return `${words(e.dimension_id)}: ${text(e.summary)} Evidence ${words(e.evidence_assessment)}; better supported: `
      + `${text(e.better_supported_position)}; ${e.resolved ? "resolved" : "unresolved"}.`;
  }
  if (e.position !== undefined) {
    return `${text(e.evaluator_label)} on ${words(e.dimension_id)}: ${text(e.position)} Chair: ${text(e.chair_assessment)}`;
  }
  return text(item);
}

const SECTIONS = [
  ["agreements", "Agreements"],
  ["disagreements", "Disagreements"],
  ["minority_views", "Minority views"],
  ["omitted_evidence", "Omitted evidence"],
  ["residual_risks", "Residual risks"],
] as const;

export default function ChairPanel({ chair, labelMap }: { chair: Chair; labelMap: Record<string, unknown> }) {
  const labels = Object.entries(labelMap);
  const other = Object.entries(chair.other).filter(([, v]) => !(Array.isArray(v) && v.length === 0));
  return (
    <>
      <p className="hint">The Chair synthesises. It cannot change any score.</p>
      {SECTIONS.map(([key, title]) => (
        <section key={key} className="panel">
          <h3>{title}</h3>
          {chair[key].length === 0 ? <p className="empty">None recorded.</p>
            : <ul>{chair[key].map((item, i) => <li key={i}>{line(item)}</li>)}</ul>}
        </section>
      ))}
      {other.length > 0 && (
        <section className="panel">
          <h3>Other Chair output</h3>
          <ul>{other.map(([k, v]) => <li key={k}><strong>{k.replace(/_/g, " ")}:</strong> {text(v)}</li>)}</ul>
        </section>
      )}
      {labels.length > 0 && (
        <p className="hint">Anonymised labels the Chair saw: {labels.map(([k, v]) => `${k} = ${text(v)}`).join(", ")}.</p>
      )}
    </>
  );
}
