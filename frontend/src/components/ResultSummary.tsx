import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { get } from "../api";
import { num, text } from "../format";
import type { ResultCriterion, ResultEvaluator, RunResult } from "../types";
import { line } from "./ChairPanel";
import { FrameworkStatus } from "./common";
import ReportDownload from "./ReportDownload";
import { Loading } from "./States";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function outcome(r: RunResult): [string, string, string] {
  if (r.status === "INVALID") return ["No result", "bad", "This run could not give a recommendation."];
  const st = r.indicative.total_median !== null && r.indicative.threshold !== null
    ? (r.indicative.total_median >= r.indicative.threshold ? "meets" : "below") : null;
  const rec = r.final_recommendation ? cap(text(r.final_recommendation).replace(/_/g, " ")) : null;
  if (st === "below") return [rec ?? "Below the pass mark", "bad", "The overall score is under the pass mark."];
  const c = String(text(r.confidence)).toLowerCase();
  if (c === "low") return [rec ?? "Reviewers split", "warn", "The reviewers did not fully agree. Read the points below."];
  return [rec ?? "Consensus reached", "", st === "meets" ? "The overall score meets the pass mark." : "The reviewers largely agree."];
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
  const list = result.evaluators.filter((e) => !e.is_chair);
  const shown = list.length ? list : result.evaluators;
  const sel = shown.find((e) => e.id === open) as ResultEvaluator | undefined;
  return (
    <>
      <div className="tiles">
        {shown.map((e, i) => (
          <button key={e.id} type="button" className="tile" aria-expanded={open === e.id}
            onClick={() => setOpen(open === e.id ? null : e.id)}>
            <span className="score">{num(e.overall_score)}</span><span className="who">Reviewer {i + 1}</span>
          </button>
        ))}
      </div>
      {sel && (
        <div className="inline-note">
          <strong>Reviewer {shown.indexOf(sel) + 1}</strong>
          {sel.criteria.map((c) => (
            <p key={c.axis_id}><strong>{c.name}: {num(c.score)}</strong><br />{c.justification ?? "No reasoning recorded."}</p>
          ))}
        </div>
      )}
      <p className="foot">Each reviewer scored the proposal on their own. Select one to read their reasoning.</p>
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
      {col("Where reviewers agree", c.agreements, "Nothing recorded.")}
      {col("Where they differ", [...c.disagreements, ...c.minority_views], "No disagreements recorded.")}
      {col("Missing or at risk", [...c.omitted_evidence, ...c.residual_risks], "Nothing flagged as missing.")}
    </div>
  );
}

function Evidence({ result }: { result: RunResult }) {
  const quotes = result.evaluators.filter((e) => !e.is_chair).flatMap((e) => e.criteria.flatMap((c) =>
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

export default function ResultSummary({ result, title }: { result: RunResult; title: string }) {
  const [label, tone, why] = outcome(result);
  const fig = result.framework.aggregation === "sum" ? "total" : "overall score";
  const max = result.framework.scale?.max;
  const n = result.evaluators.filter((e) => !e.is_chair).length || result.evaluators.length;
  const count = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven"][n] ?? String(n);
  return (
    <>
      <section className="card">
        <div className="card-head">
          <div>
            <p className="eyebrow">Pentagent evaluation</p>
            <h1>{title}</h1>
            <p className="sub">Evaluation complete</p>
          </div>
          <span className={`pill ${tone}`}>{label}</span>
        </div>
        <p className="sub">{why}</p>
        <hr className="divider" />
        <div className="stats">
          <div className="stat">
            <div className="label">Overall {fig}</div>
            <div className="value">{num(result.indicative.total_median)}</div>
            <div className="note">{result.indicative.threshold !== null ? `Pass mark ${num(result.indicative.threshold)}` : "No overall pass mark"}</div>
          </div>
          <div className="stat">
            <div className="label">Confidence</div>
            <div className="value ink">{cap(text(result.confidence))}</div>
            <div className="note">How closely the reviewers agree</div>
          </div>
        </div>
        {result.status === "VALID" && <div className="report-actions"><ReportDownload runId={result.run_id} /></div>}
        {result.status === "VALID" && (
          <p className="cta"><Link to={`/run/${result.run_id}/improve`} className="pill-button">Improve this proposal</Link></p>
        )}
        <p className="foot">Indicative, not an official evaluation result.{result.profile === "fake" && " This run used made-up test scores."}
          {result.traceability && <> Framework: <FrameworkStatus status={result.traceability.status} /></>}</p>
      </section>

      <section className="card"><h2>Evaluation domains</h2><Domains result={result} />
        {max !== undefined && <p className="foot">Median of the reviewers' scores, out of {num(max)}. The dark tick marks the pass mark.</p>}</section>
      <section className="card"><h2>{count} independent reviewers</h2><Reviewers result={result} /></section>
      <section className="card"><h2>Agreement and disagreement</h2><Points result={result} /></section>
      <section className="card"><h2>Evidence and reasoning</h2><Evidence result={result} /></section>
      <section className="card"><h2>Audit trail</h2><Trail result={result} /></section>
    </>
  );
}
