import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { get } from "../api";
import { num, text } from "../format";
import type { ResultCriterion, ResultEvaluator, RunResult } from "../types";
import { line } from "./ChairPanel";
import { FrameworkStatus } from "./common";
import Membership from "./Membership";
import ReportDownload from "./ReportDownload";
import { ErrorBox, Loading } from "./States";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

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
        <p className="muted small">{result.proposal_title}. An indicative AI assessment, not a European Commission
          decision and no guarantee of funding.{result.profile === "fake" && " This run used made-up test scores."}</p>
      </div>
      <div className="total">
        <p><b>{num(result.indicative.total_median)}</b>{outOf !== undefined && <span> / {num(outOf)}</span>}</p>
        <strong>{mark}</strong>
        {needs && <small>This call needs {needs}</small>}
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
          <Bar value={c.median} max={max} threshold={c.threshold} />
          <small>{c.threshold === null ? "No pass mark found" : `Pass mark ${num(c.threshold)}`}
            {c.status === "split" ? " · the evaluators were split" : ""}</small>
        </section>
      ))}
    </div>
  );
}

function Confidence({ result }: { result: RunResult }) {
  const level = String(text(result.confidence));
  const filled = ({ high: 3, medium: 2, low: 1 } as Record<string, number>)[level.toLowerCase()] ?? 0;
  return (
    <section className="card confidence">
      <span className="meter" aria-hidden="true">{[1, 2, 3].map((n) => <i key={n} className={n <= filled ? "on" : ""} />)}</span>
      <p><strong>Confidence in this evaluation: {cap(level)}</strong><br />
        <span className="muted">This is how closely the independent AI evaluators agreed, not how good the proposal is.</span></p>
    </section>
  );
}

interface Concern { criterion_id: string | null; criterion: string | null; text: string; raised_by: number; evaluators: number }

function Concerns({ result, verdict }: { result: RunResult; verdict: Verdict }) {
  const concerns = useQuery({
    queryKey: ["concerns", result.run_id],
    queryFn: () => get<{ concerns: Concern[] }>(`/runs/${result.run_id}/concerns`),
  });
  const colour = (id: string | null) => Math.max(0, result.criteria.findIndex((c) => c.axis_id === id)) % 3;
  return (
    <section className="card">
      <h2>{verdict === "promising" ? "What would strengthen it" : "Main concerns"}</h2>
      {concerns.isPending && <Loading />}
      <ErrorBox error={concerns.error} onRetry={() => concerns.refetch()} />
      {concerns.data?.concerns.length === 0 && <p className="muted">No specific concern was recorded.</p>}
      {concerns.data?.concerns.map((c) => (
        <div key={c.text} className={`concern k${colour(c.criterion_id)}`}>
          {c.criterion && <strong>{c.criterion}</strong>}
          <p>{c.text}</p>
        </div>
      ))}
    </section>
  );
}

function Bar({ value, max, threshold }: { value: number | null; max: number; threshold: number | null }) {
  const pct = (n: number) => `${Math.max(0, Math.min(100, (n / max) * 100))}%`;
  return (
    <div className="bar" role="img" aria-label={`${num(value)} out of ${num(max)}${threshold !== null ? `, pass mark ${num(threshold)}` : ""}`}>
      {value !== null && <i style={{ width: pct(value) }} />}
      {threshold !== null && <b style={{ left: pct(threshold) }} />}
    </div>
  );
}

function Domains({ result }: { result: RunResult }) {
  const max = result.framework.scale?.max ?? 5;
  return (
    <>
      {result.criteria.map((c: ResultCriterion) => (
        <div className="domain" key={c.axis_id}>
          <div className="row"><span>{c.name}</span><span>{num(c.median)}/{num(max)}</span></div>
          <Bar value={c.median} max={max} threshold={c.threshold} />
          <div className="bar-note">{c.threshold === null ? "No pass mark found" : `Pass mark ${num(c.threshold)}`}
            {c.status ? ` · ${cap(c.status.replace(/_/g, " "))}` : ""}</div>
        </div>
      ))}
    </>
  );
}

function Reviewers({ result }: { result: RunResult }) {
  const [open, setOpen] = useState<string | null>(null);
  // all five evaluators score; the Chair model (LLM1) is one of them, so it is shown too
  const shown = result.evaluators;
  const sel = shown.find((e) => e.id === open) as ResultEvaluator | undefined;
  return (
    <>
      <div className="tiles">
        {shown.map((e, i) => (
          <button key={e.id} type="button" className="tile" aria-expanded={open === e.id}
            onClick={() => setOpen(open === e.id ? null : e.id)}>
            <span className="score">{num(e.overall_score)}</span><span className="who">Evaluator {i + 1}{e.is_chair ? " (also Chair)" : ""}</span>
          </button>
        ))}
      </div>
      {sel && (
        <div className="inline-note">
          <strong>Evaluator {shown.indexOf(sel) + 1}{sel.is_chair ? " (also Chair)" : ""}</strong>
          {sel.criteria.map((c) => (
            <p key={c.axis_id}><strong>{c.name}: {num(c.score)}</strong><br />{c.justification ?? "No reasoning recorded."}</p>
          ))}
        </div>
      )}
      <p className="foot">Each AI evaluator scored the proposal on its own. Select one to read its reasoning.</p>
    </>
  );
}

function Points({ result }: { result: RunResult }) {
  const c = result.chair;
  const col = (title: string, items: unknown[], empty: string) => (
    <div><h3>{title}</h3>
      {items.length === 0 ? <p className="empty">{empty}</p> : <ul>{items.slice(0, 6).map((it, i) => <li key={i}>{line(it)}</li>)}</ul>}</div>
  );
  return (
    <div className="three-col">
      {col("Where the evaluators agree", c.agreements, "Nothing recorded.")}
      {col("Where they differ", [...c.disagreements, ...c.minority_views], "No disagreements recorded.")}
      {col("Missing or at risk", [...c.omitted_evidence, ...c.residual_risks], "Nothing flagged as missing.")}
    </div>
  );
}

function Evidence({ result }: { result: RunResult }) {
  const quotes = result.evaluators.flatMap((e) => e.criteria.flatMap((c) =>
    c.evidence.filter((x) => x.quote).map((x) => ({ criterion: c.name, quote: x.quote as string, verified: x.verified }))));
  if (quotes.length === 0) return <p className="empty">No quoted evidence was recorded.</p>;
  return (
    <details>
      <summary>Show {Math.min(quotes.length, 8)} of {quotes.length} quoted passages</summary>
      {quotes.slice(0, 8).map((q, i) => (
        <blockquote className="quote" key={i}>“{q.quote}”
          <cite>{q.criterion}{q.verified === true && " · found in your proposal"}{q.verified === false && " · not found in your proposal"}</cite></blockquote>
      ))}
    </details>
  );
}

function Trail({ result }: { result: RunResult }) {
  const audit = useQuery({
    queryKey: ["verify", result.run_id], staleTime: 0,
    queryFn: () => get<{ intact: boolean; problems: string[] }>(`/runs/${result.run_id}/verify`),
  });
  return (
    <>
      {audit.isPending ? <Loading what="Checking the saved record" />
        : audit.data?.intact ? <p><span className="pill">✓ Record intact</span> The saved record has not been changed since the evaluation.</p>
        : <p><span className="pill bad">✕ Problem found</span> {audit.data?.problems.join("; ") ?? "The record could not be checked."}</p>}
      {result.status === "VALID" && <p><ReportDownload runId={result.run_id} /></p>}
      <p><Link to={`?tab=report`}>Open the full report</Link> · <Link to={`?tab=audit`}>Technical audit</Link>
        {result.traceability && <> · <Link to={`?tab=sources`}>Sources and rules</Link></>}</p>
    </>
  );
}

export default function ResultSummary({ result }: { result: RunResult }) {
  const verdict = judge(result);
  const max = result.framework.scale?.max;
  const documents = result.flow === "documents";
  const back = documents ? `/p/${result.proposal_id}` : `/proposal/${result.proposal_id}`;
  const n = result.evaluators.length;
  const detail = (
    <details className="detail">
      <summary>{verdict === "none" ? "What was recorded (not a result)" : "See the detailed assessment"}</summary>
      <section className="card"><h2>Evaluation domains</h2><Domains result={result} />
        {max !== undefined && <p className="foot">Median of the evaluators' scores, out of {num(max)}. The dark tick marks the pass mark.</p>}</section>
      <section className="card"><h2>{n} independent AI evaluators</h2><Reviewers result={result} /></section>
      <section className="card"><h2>Agreement and disagreement</h2><Points result={result} /></section>
      <section className="card"><h2>Evidence and reasoning</h2><Evidence result={result} /></section>
      <section className="card"><h2>Audit trail</h2><Trail result={result} /></section>
    </details>
  );

  if (verdict === "none") {
    return (
      <>
        <section className="card lift">
          <h1>We couldn't reach a reliable result.</h1>
          <p className="muted">No score is shown. Your document and confirmed call are kept.</p>
          <div className="actions">
            <Link className="button" to={back}>Run the evaluation again</Link>
            <Link className="button quiet" to="/">Start over</Link>
          </div>
        </section>
        {detail}
      </>
    );
  }

  return (
    <>
      <Headline result={result} verdict={verdict} />
      <ScoreCards result={result} />
      <Confidence result={result} />
      <Concerns result={result} verdict={verdict} />
      <div className="actions result-actions">
        <ReportDownload runId={result.run_id} />
        <Link className="button quiet" to={`/run/${result.run_id}/improve`}>Improve this proposal</Link>
      </div>
      {result.traceability && <p className="muted small">Scoring framework: <FrameworkStatus status={result.traceability.status} /></p>}
      {verdict === "weak" && (
        <section className="card center">
          <h2>Would you like to reconsider this idea or explore a different funding opportunity?</h2>
          <p className="muted">A low score does not mean the idea cannot work. It may need a stronger case, or a
            better-matched call.</p>
          <div className="actions middle">
            <Link className="button" to={back}>Upload a revised draft</Link>
            <Link className="button quiet" to="/">Try a different call</Link>
          </div>
        </section>
      )}
      {verdict === "promising" && <Membership />}
      {detail}
    </>
  );
}
