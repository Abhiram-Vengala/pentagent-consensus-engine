import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { get } from "../api";
import Membership from "../components/Membership";
import ResultSummary from "../components/ResultSummary";
import ResultTabs from "../components/ResultTabs";
import RunProgress from "../components/RunProgress";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import { PROFILE_NAMES } from "../format";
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

  // the old full report has no link any more; it opens only when its address is typed
  const details = search.has("tab");
  const again = data.flow === "documents" ? `/p/${data.proposal_id}/evaluate` : `/proposal/${data.proposal_id}`;
  return (
    <>
      <ErrorBox error={run.error} onRetry={() => run.refetch()} />
      {data.status === "FAILED" && (
        <section className="card lift center narrow" role="alert">
          <h1>The evaluation did not finish.</h1>
          <p className="muted">{data.error ?? "Please try again."}</p>
          <div className="actions middle">
            <Link className="button" to={again} state={{ go: true }}>Try again</Link>
            <Link className="button quiet" to="/">Start over</Link>
          </div>
        </section>
      )}
      {!finished && data.status !== "FAILED" && <RunProgress run={data} />}
      {finished && result.isPending && <Loading what="Loading result" />}
      {finished && <ErrorBox error={result.error} onRetry={() => result.refetch()} />}
      {finished && result.data && (
        details ? (
          <>
            <p><Link to="?">Back to your result</Link></p>
            {data.structure_note && <p className="panel caution">{data.structure_note}</p>}
            <h1>{data.proposal_title} <span className="chip info">Version {data.version}</span></h1>
            <p className="hint">{data.call_title} · {data.topic_title} · {PROFILE_NAMES[data.profile] ?? data.profile} · {data.run_id}</p>
            <ResultTabs result={result.data} />
            <details className="progress-log"><summary>Run status</summary><StatusChip status={data.status} /></details>
          </>
        ) : search.get("view") === "reasons" && result.data.status === "VALID" ? <Membership runId={data.run_id} />
          : <ResultSummary result={result.data} />
      )}
    </>
  );
}
