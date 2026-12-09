import { text } from "../format";
import type { RunState } from "../types";

const STEPS = [
  ["EVALUATING", "Evaluating"], ["REREVIEW", "Re-review"],
  ["DELIBERATING", "Deliberating"], ["SEALED", "Sealed"],
] as const;

export default function RunProgress({ run }: { run: RunState }) {
  const stage = run.stage === "REPORTING" ? "DELIBERATING" : run.stage;
  const current = STEPS.findIndex(([key]) => key === stage);
  const reviewed = run.events.some((e) => e.type === "rereview");
  return (
    <>
      <ol className="stepper">
        {STEPS.map(([key, label], i) => {
          const skipped = key === "REREVIEW" && !reviewed && current > i;
          const state = i === current ? "now" : i < current && !skipped ? "done" : "";
          return (
            <li key={key} className={state} aria-current={i === current ? "step" : undefined}>
              {state === "done" ? "✓ " : ""}{label}{skipped ? " (not needed)" : ""}
            </li>
          );
        })}
      </ol>
      {run.status === "QUEUED" && <p className="hint">Waiting: one run executes at a time.</p>}
      <section className="panel">
        <h3>Evaluators</h3>
        <table>
          <thead><tr><th>Evaluator</th><th>Provider</th><th>Model</th></tr></thead>
          <tbody>
            {run.evaluators.map((e) => (
              <tr key={e.id}><td>{e.id}{e.is_chair ? " (Chair)" : ""}</td><td>{e.provider}</td><td>{e.model}</td></tr>
            ))}
          </tbody>
        </table>
        {run.evaluators.length === 0 && <p className="empty">Listed once the run starts.</p>}
      </section>
      <section className="panel">
        <h3>Event log</h3>
        {run.events.length === 0 ? <p className="empty">No events yet.</p> : (
          <ul className="events">
            {[...run.events].reverse().map((e, i) => (
              <li key={run.events.length - i}>
                <time>{e.ts ? new Date(e.ts).toLocaleTimeString() : ""}</time>
                <strong>{e.type}</strong>
                <span>{Object.keys(e.data).length ? text(e.data).replace(/\b([0-9a-f]{8})[0-9a-f]{24,}\b/g, "$1…") : ""}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
