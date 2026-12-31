import { Link } from "react-router-dom";
import { num } from "../format";
import type { ProgrammeResult, RunResult } from "../types";

type Verdict = "promising" | "weak" | "unmarked" | "none";

/** Read from the confirmed call's own pass marks. No universal threshold: without marks there is no verdict. */
export function judge(r: RunResult): Verdict {
  if (r.status !== "VALID" || r.criteria.length === 0 || r.criteria.some((c) => c.median === null)) return "none";
  const checks = r.criteria.filter((c) => c.threshold !== null).map((c) => c.median! >= c.threshold!);
  const { total_median: total, threshold } = r.indicative;
  if (total !== null && threshold !== null) checks.push(total >= threshold);
  if (checks.length === 0) return "unmarked";
  return checks.every(Boolean) ? "promising" : "weak";
}

const VERDICTS: Record<Exclude<Verdict, "none">, [string, string, string]> = {
  promising: ["Your proposal shows funding potential.",
    "Your proposal has a promising foundation, but some areas may need improvement to strengthen its competitiveness.",
    "Meets every pass mark"],
  weak: ["Your proposal needs significant improvement.",
    "Based on the available evaluation criteria, this proposal currently shows substantial weaknesses. It may be difficult to compete successfully in its current form.",
    "Below a pass mark"],
  unmarked: ["Your evaluation is ready.",
    "No pass marks were found for this call, so Pentagent does not say whether these scores are enough.",
    "No pass mark found"],
};

function Potential({ result, outOf }: { result: RunResult; outOf?: number }) {
  if (!result.potential) return null;
  return <p className="potential">Estimated potential score <b>{num(result.potential.total)}{outOf !== undefined && ` / ${num(outOf)}`}</b></p>;
}

function Headline({ result, verdict }: { result: RunResult; verdict: Exclude<Verdict, "none"> }) {
  const [title, text_, mark] = VERDICTS[verdict];
  const max = result.framework.scale?.max;
  const outOf = max !== undefined && result.framework.aggregation === "sum" ? max * result.criteria.length : max;
  const marks = [...new Set(result.criteria.map((c) => c.threshold).filter((t): t is number => t !== null))];
  const overall = result.indicative.threshold;
  const needs = [overall !== null ? `${num(overall)} overall` : "",
    marks.length === 1 ? `${num(marks[0])} in each area` : ""].filter(Boolean).join(" and ");
  return (
    <section className={`card lift verdict-card ${verdict}`}>
      <div>
        <h1>{title}</h1>
        <p>{text_}</p>
      </div>
      <div className="total">
        <p><b>{num(result.indicative.total_median)}</b>{outOf !== undefined && <span> / {num(outOf)}</span>}</p>
        <strong>{mark}</strong>
        {needs && <small>This call needs {needs}</small>}
        <Potential result={result} outOf={outOf} />
      </div>
    </section>
  );
}

function ScoreCards({ result }: { result: RunResult }) {
  const max = result.framework.scale?.max ?? 5;
  return (
    <div className="score-cards">
      {result.criteria.map((c, i) => (
        <section className={`score-card k${i % 3}`} key={c.axis_id}>
          <h2>{c.name}</h2>
          <p><b>{num(c.median)}</b><span> / {num(max)}</span></p>
          <div className="meterline" aria-hidden="true">
            <i style={{ width: `${Math.min(100, ((c.median ?? 0) / max) * 100)}%` }} />
            {c.threshold !== null && <u style={{ left: `${(c.threshold / max) * 100}%` }} />}
          </div>
          {c.threshold !== null && <small>Pass mark {num(c.threshold)}</small>}
        </section>
      ))}
    </div>
  );
}

/** A programme's own result: its criteria, its arithmetic and its pass marks. One line on eligibility. */
function ProgrammeSummary({ result, report }: { result: RunResult; report: ProgrammeResult }) {
  const verdict = report.meets_thresholds ? "promising" : "weak";
  const all = report.criteria.length === 2 ? "both" : "all";
  const title = report.meets_thresholds ? `Your proposal meets ${all} pass marks.`
    : "Your proposal is below a pass mark.";
  return (
    <>
      <section className={`card lift verdict-card ${verdict}`}>
        <div>
          <h1>{title}</h1>
          <p>{report.meets_thresholds
            ? "Meeting the pass marks does not mean it would be funded."
            : `Below the pass mark in: ${report.below.join(", ")}.`}</p>
        </div>
        <div className="total">
          <p><b>{num(report.total)}</b><span> / {num(report.total_max)}</span></p>
          <strong>Weighted total</strong>
          <small>Each area has its own pass mark</small>
          <Potential result={result} outOf={report.total_max} />
        </div>
      </section>
      {report.eligibility?.notice && (
        <p className="panel danger" role="status">{report.eligibility.notice}</p>
      )}
      <div className="score-cards">
        {report.criteria.map((c, i) => (
          <section className={`score-card k${i % 3}`} key={c.axis_id}>
            <h2>{c.name}</h2>
            <p><b>{num(c.score)}</b><span> / {num(report.total_max)}</span></p>
            <div className="meterline" aria-hidden="true">
              <i style={{ width: `${Math.min(100, (c.score / report.total_max) * 100)}%` }} />
              <u style={{ left: `${(c.threshold / report.total_max) * 100}%` }} />
            </div>
            <small>Pass mark {num(c.threshold)}, weight {Math.round(c.weight * 100)}%</small>
          </section>
        ))}
      </div>
      <div className="actions middle">
        <Link className="button reasons" to="?view=reasons">See detailed reasons</Link>
      </div>
      <p className="muted small center">AI assessment, not an official EU decision.
        {result.profile === "fake" && " Test run with made-up scores."}</p>
    </>
  );
}

/** The free result: the verdict, the marks and one way to the reasons. Nothing else. */
export default function ResultSummary({ result }: { result: RunResult }) {
  const { name, acronym } = result.identity ?? { name: "", acronym: "" };
  return (
    <>
      {(name || acronym) && (
        <p className="proposal-id center">{acronym && <b>{acronym}</b>}{acronym && name && " · "}{name}</p>
      )}
      <Summary result={result} />
    </>
  );
}

function Summary({ result }: { result: RunResult }) {
  const report = result.programme_result;
  if (report?.valid) return <ProgrammeSummary result={result} report={report} />;
  const verdict = report ? "none" : judge(result);
  if (verdict === "none") {
    const again = result.flow === "documents" ? `/p/${result.proposal_id}/evaluate` : `/proposal/${result.proposal_id}`;
    return (
      <section className="card lift center">
        <h1>We couldn't reach a reliable result.</h1>
        <p className="muted">No score is shown.</p>
        <div className="actions middle">
          <Link className="button" to={again} state={{ go: true }}>Try again</Link>
          <Link className="button quiet" to="/">Start over</Link>
        </div>
      </section>
    );
  }
  return (
    <>
      <Headline result={result} verdict={verdict} />
      <ScoreCards result={result} />
      <div className="actions middle">
        <Link className="button reasons" to="?view=reasons">See detailed reasons</Link>
      </div>
      <p className="muted small center">AI assessment, not an official EU decision.
        {result.profile === "fake" && " Test run with made-up scores."}</p>
    </>
  );
}
