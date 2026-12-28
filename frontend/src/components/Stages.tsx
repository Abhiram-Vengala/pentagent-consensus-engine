const STAGES = ["Checking your proposal", "Reviewing funding requirements", "Evaluating proposal quality",
  "Preparing your results"];

/** The four steps the user sees. `current` is the index of the step being worked on. */
export default function Stages({ current, paused }: { current: number; paused?: boolean }) {
  return (
    <ol className={paused ? "stages paused" : "stages"}>
      {STAGES.map((label, i) => (
        <li key={label} className={i < current ? "done" : i === current ? "now" : ""}
          aria-current={i === current ? "step" : undefined}>
          <i aria-hidden="true">{i < current ? "✓" : i + 1}</i>
          <span>{label}{i < current && <span className="visually-hidden">, done</span>}</span>
        </li>
      ))}
    </ol>
  );
}

export const AnalysingHead = () => (
  <h1 className="analysing">Pentagent is analysing your proposal against the funding requirements.</h1>
);

export const HowItWorks = () => (
  <div className="how">
    <h2>How the assessment works</h2>
    <p>Several independent AI evaluators assess your proposal without seeing each other's scores. Pentagent then
      compares their views and tells you how closely they agreed.</p>
  </div>
);
