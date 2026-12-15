import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { get } from "../api";
import ResultTabs from "../components/ResultTabs";
import RunProgress from "../components/RunProgress";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import { PROFILE_NAMES, text } from "../format";
import type { RunResult, RunState } from "../types";

export default function RunScreen() {
  const { runId = "" } = useParams();
  const client = useQueryClient();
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

  return (
    <>
      <h1>
        {data.proposal_title} <span className="chip info">Version {data.version}</span> <StatusChip status={data.status} />
        {data.recorded && <span className="chip warn">Recorded</span>}
      </h1>
      <p className="hint">
        {data.call_title} · {data.topic_title} · {data.destination_title} · {data.protocol_id} · {PROFILE_NAMES[data.profile] ?? data.profile} · {data.run_id}
      </p>
      <p><Link to={data.flow === "documents" ? `/p/${data.proposal_id}` : `/proposal/${data.proposal_id}`}>
        {data.flow === "documents" ? "Back to the application" : "Revise this proposal"}</Link></p>
      <ErrorBox error={run.error} onRetry={() => run.refetch()} />
      {data.status === "FAILED" && (
        <div className="panel danger" role="alert">
          <h3>The run failed</h3>
          <p>{data.error ?? "No error message was recorded."}</p>
          <p>Go back to the proposal and run again, or choose Replay or Fake.</p>
        </div>
      )}
      {!finished && <RunProgress run={data} />}
      {finished && result.isPending && <Loading what="Loading result" />}
      {finished && <ErrorBox error={result.error} onRetry={() => result.refetch()} />}
      {finished && result.data && (
        <>
          {result.data.status === "INVALID" && (
            <div className="panel danger" role="alert">
              <h3>INVALID run: no recommendation</h3>
              <ul>{result.data.invalid_reasons.map((r, i) => <li key={i}>{text(r)}</li>)}</ul>
            </div>
          )}
          <ResultTabs result={result.data} />
          <details className="progress-log">
            <summary>Run progress and event log</summary>
            <RunProgress run={data} />
          </details>
        </>
      )}
    </>
  );
}
