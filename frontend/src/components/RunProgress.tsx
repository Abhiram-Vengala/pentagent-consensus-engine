import type { RunState } from "../types";
import Stages, { AnalysingHead, HowItWorks } from "./Stages";

function minutes(start: string | null | undefined): string {
  const t = start ? Date.parse(start) : NaN;
  if (Number.isNaN(t)) return "Just started";
  const m = Math.max(0, Math.floor((Date.now() - t) / 60000));
  return m < 1 ? "Started less than a minute ago" : `Running for about ${m} minute${m === 1 ? "" : "s"}`;
}

/** Progress of a started run. No event log, model names or reviewer counter: the user does not need them. */
export default function RunProgress({ run }: { run: RunState }) {
  const current = ["DELIBERATING", "REPORTING", "SEALED"].includes(run.stage ?? "") ? 3 : 2;
  return (
    <div className="narrow" aria-live="polite">
      <AnalysingHead />
      <p className="lead">
        {run.status === "QUEUED" ? "One evaluation runs at a time. Yours will start by itself." :
          `${minutes(run.events.find((e) => e.ts)?.ts)}. This usually takes a few minutes.`}{" "}
        You can leave this page and come back.
      </p>
      <section className="card"><Stages current={current} /></section>
      <HowItWorks />
    </div>
  );
}
