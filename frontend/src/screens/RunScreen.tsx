import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { get } from "../api";
import ResultSummary from "../components/ResultSummary";
import ResultTabs from "../components/ResultTabs";
import RunProgress from "../components/RunProgress";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import { PROFILE_NAMES, text } from "../format";
import type { RunResult, RunState } from "../types";

export default function RunScreen() {
  const { runId = "" } = useParams();
  const client = useQueryClient();
  const [search] = useSearchParams();
  const run = useQuery({
    queryKey: ["run", runId],
    queryFn: () => get<RunState>(`/runs/${runId}`),
    staleTime: 0,
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === "QUEUED" || status === "RUNNING" ? 2000 : false;
    },
  });
  const status = run.data?.status;
  const finished = status === "VALID" || status === "INVALID";
  const result = useQuery({
    queryKey: ["result", runId], queryFn: () => get<RunResult>(`/runs/${runId}/result`), enabled: finished,
  });

  useEffect(() => {
    if (status) client.invalidateQueries({ queryKey: ["proposals"] });
  }, [status, client]);

  if (run.isPending) return <Loading what="Loading run" />;
  if (!run.data) return <ErrorBox error={run.error} onRetry={() => run.refetch()} />;
  const data = run.data;

  const details = search.has("tab");
  const back = data.flow === "documents" ? `/p/${data.proposal_id}` : `/proposal/${data.proposal_id}`;
  return (
    <>
      <p className="crumbs"><Link to={back}>{data.flow === "documents" ? "Back to the application" : "Revise this proposal"}</Link>
        {finished && result.data && !details && <> · <Link to="?tab=overview">Full details</Link></>}
        {details && <> · <Link to="?">Back to the summary</Link></>}</p>
      <ErrorBox error={run.error} onRetry={() => run.refetch()} />
      {data.structure_note && <p className="panel caution">{data.structure_note}</p>}
      {data.status === "FAILED" && (
        <div className="panel danger" role="alert">
          <h3>The evaluation did not finish</h3>
          <p>{data.error ?? "No error message was recorded."}</p>
          <p>Go back to the proposal and run it again.</p>
        </div>
      )}
      {!finished && data.status !== "FAILED" && <RunProgress run={data} />}
      {finished && result.isPending && <Loading what="Loading result" />}
      {finished && <ErrorBox error={result.error} onRetry={() => result.refetch()} />}
      {finished && result.data && (
        <>
          {result.data.status === "INVALID" && (
            <div className="panel danger" role="alert">
              <h3>No recommendation could be made</h3>
              <ul>{result.data.invalid_reasons.map((r, i) => <li key={i}>{text(r)}</li>)}</ul>
            </div>
          )}
          {details ? (
            <>
              <h1>{data.proposal_title} <span className="chip info">Version {data.version}</span></h1>
              <p className="hint">{data.call_title} · {data.topic_title} · {PROFILE_NAMES[data.profile] ?? data.profile} · {data.run_id}</p>
              <ResultTabs result={result.data} />
              <details className="progress-log"><summary>Run status</summary><StatusChip status={data.status} /></details>
            </>
          ) : <ResultSummary result={result.data} title={data.proposal_title} />}
        </>
      )}
    </>
  );
}
