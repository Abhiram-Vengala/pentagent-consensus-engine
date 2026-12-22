import type { RunState } from "../types";

const STAGES = [
  ["EVALUATING", "Reviewers read your proposal"],
  ["REREVIEW", "Second look"],
  ["DELIBERATING", "Comparing views"],
  ["SEALED", "Saving the record"],
] as const;

function minutes(start: string | null | undefined): string {
  const t = start ? Date.parse(start) : NaN;
  if (Number.isNaN(t)) return "";
  const m = Math.max(0, Math.floor((Date.now() - t) / 60000));
  return m < 1 ? "Started less than a minute ago" : `Running for about ${m} minute${m === 1 ? "" : "s"}`;
}

/** A plain progress card. No event log and no model names: managers do not need them. */
export default function RunProgress({ run }: { run: RunState }) {
  const stage = run.stage === "REPORTING" ? "DELIBERATING" : run.stage;
  const current = STAGES.findIndex(([key]) => key === stage);
  // every evaluator is a reviewer (the Chair model is one of the five); the engine writes a "call" event
  // with outcome "ok" each time one reviewer's assessment has been received
  const total = run.evaluators.length || 5;
  const done = new Set(run.events.filter((e) => e.type === "call" && e.data.kind === "evaluator" && e.data.outcome === "ok")
    .map((e) => String(e.data.evaluator ?? ""))).size;
  const reviewed = run.events.some((e) => e.type === "rereview");
  return (
    <section className="card progress-card" aria-live="polite">
      <p className="eyebrow">Evaluation in progress</p>
      {run.status === "QUEUED" ? (
        <>
          <h2><span className="spinner" aria-hidden="true" />Waiting for its turn</h2>
          <p className="sub">One evaluation runs at a time. It will start by itself.</p>
        </>
      ) : (
        <>
          <div className="count">{Math.min(done, total)} of {total}</div>
          <p className="sub">reviewers have finished their independent assessment</p>
        </>
      )}
      <ol className="stages">
        {STAGES.map(([key, label], i) => {
          const skipped = key === "REREVIEW" && !reviewed && current > i;
          if (skipped) return null;
          const state = run.status === "QUEUED" ? "" : i === current ? "now" : i < current ? "done" : "";
          return <li key={key} className={state} aria-current={state === "now" ? "step" : undefined}>{state === "done" ? "✓ " : ""}{label}</li>;
        })}
      </ol>
      <p className="foot">{minutes(run.events.find((e) => e.ts)?.ts) || "Just started"}. This usually takes a few minutes. You can leave this page and come back.</p>
    </section>
  );
}
