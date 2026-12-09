import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { get, getText } from "../api";
import { num, text } from "../format";
import type { RunResult } from "../types";
import ChairPanel from "./ChairPanel";
import EvaluatorPanel from "./EvaluatorPanel";
import { ErrorBox, Indicative, Loading } from "./States";
import StatusChip from "./StatusChip";
import ThresholdTable from "./ThresholdTable";

const TABS = [
  ["overview", "Overview"], ["criteria", "Criteria and thresholds"], ["evaluators", "Evaluators"],
  ["chair", "Chair"], ["report", "Report"], ["audit", "Audit"],
] as const;

function Overview({ result }: { result: RunResult }) {
  const { indicative } = result;
  const figure = result.framework.aggregation === "sum" ? "total" : "overall score";
  return (
    <>
      <Indicative />
      <dl className="facts big">
        <div><dt>Status</dt><dd><StatusChip status={result.status} /></dd></div>
        {result.status === "VALID" && (
          <div className="wide"><dt>Final recommendation</dt><dd>{result.final_recommendation ?? "n/a"}</dd></div>
        )}
        <div>
          <dt>Indicative {figure} (median)</dt>
          <dd>{num(indicative.total_median)}{indicative.threshold !== null && <small> threshold {num(indicative.threshold)}</small>}</dd>
        </div>
        <div><dt>Indicative {figure} (mean)</dt><dd>{num(indicative.total_mean)}</dd></div>
        <div><dt>Confidence</dt><dd>{text(result.confidence)}</dd></div>
        <div><dt>Consensus PCS</dt><dd>{num(result.pcs)}</dd></div>
        <div><dt>CV (variation between evaluators)</dt><dd>{result.cv === null ? "n/a" : `${num(result.cv * 100)}%`}</dd></div>
        <div><dt>Rounds used</dt><dd>{result.rounds_used ?? "n/a"}</dd></div>
      </dl>
      <section className="panel">
        <h3>Engine notes</h3>
        {result.notes.length === 0 ? <p className="empty">No notes.</p>
          : <ul>{result.notes.map((n, i) => <li key={i}>{text(n)}</li>)}</ul>}
      </section>
      {result.triggers.length > 0 && (
        <section className="panel"><h3>Review triggers</h3>
          <ul>{result.triggers.map((t, i) => <li key={i}>{text(t)}</li>)}</ul></section>
      )}
      {result.minority_flags.length > 0 && (
        <section className="panel"><h3>Minority flags</h3>
          <ul>{result.minority_flags.map((f, i) => <li key={i}>{text(f)}</li>)}</ul></section>
      )}
    </>
  );
}

function Report({ runId }: { runId: string }) {
  const report = useQuery({ queryKey: ["report", runId], queryFn: () => getText(`/runs/${runId}/report`) });
  if (report.isPending) return <Loading what="Loading report" />;
  if (report.error) return <ErrorBox error={report.error} onRetry={() => report.refetch()} />;
  return (
    <>
      <Indicative />
      <iframe title="Engine report" className="report" sandbox="" srcDoc={report.data} />
    </>
  );
}

function Audit({ runId }: { runId: string }) {
  const audit = useQuery({
    queryKey: ["verify", runId],
    queryFn: () => get<{ intact: boolean; problems: string[] }>(`/runs/${runId}/verify`),
    staleTime: 0,
  });
  if (audit.isPending) return <Loading what="Verifying the sealed run" />;
  if (audit.error) return <ErrorBox error={audit.error} onRetry={() => audit.refetch()} />;
  return (
    <section className={`panel ${audit.data.intact ? "success" : "danger"}`}>
      <h3>{audit.data.intact ? "✓ Sealed run intact" : "✕ Integrity problems"}</h3>
      {audit.data.problems.length > 0 && <ul>{audit.data.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      <p>Run id <code>{runId}</code></p>
      <button type="button" className="quiet" onClick={() => audit.refetch()} disabled={audit.isFetching}>
        Verify again
      </button>
    </section>
  );
}

export default function ResultTabs({ result }: { result: RunResult }) {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([key]) => key === params.get("tab"))?.[0] ?? "overview";
  return (
    <>
      <div className="tabs" role="tablist">
        {TABS.map(([key, title]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            onClick={() => setParams({ tab: key }, { replace: true })}>{title}</button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "overview" && <Overview result={result} />}
        {tab === "criteria" && <ThresholdTable result={result} />}
        {tab === "evaluators" && result.evaluators.map((e) => <EvaluatorPanel key={e.id} evaluator={e} />)}
        {tab === "chair" && <ChairPanel chair={result.chair} labelMap={result.label_map} />}
        {tab === "report" && <Report runId={result.run_id} />}
        {tab === "audit" && <Audit runId={result.run_id} />}
      </div>
    </>
  );
}
