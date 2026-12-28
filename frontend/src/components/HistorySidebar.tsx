import { useQuery } from "@tanstack/react-query";
import { NavLink } from "react-router-dom";
import { get } from "../api";
import { when } from "../format";
import type { HistoryItem } from "../types";
import { ErrorBox, Loading } from "./States";
import StatusChip from "./StatusChip";

export default function HistorySidebar() {
  const history = useQuery({
    queryKey: ["proposals"],
    queryFn: () => get<HistoryItem[]>("/proposals"),
    refetchInterval: (query) =>
      query.state.data?.some((p) => p.runs.some((r) => r.status === "QUEUED" || r.status === "RUNNING"))
        ? 2000 : false,
  });

  return (
    <div className="history" aria-label="History">
      {history.isPending && <Loading />}
      <ErrorBox error={history.error} onRetry={() => history.refetch()} />
      {history.data?.length === 0 && <p className="empty">No proposals yet.</p>}
      {history.data?.map((proposal) => (
        <section key={proposal.id} className="card history-item">
          <strong className="history-title">{proposal.title}</strong>
          <small>{proposal.topic_title}</small>
          <ul>
            {proposal.runs.map((run) => (
              <li key={run.id}>
                <NavLink to={`/run/${run.id}`}>
                  <span>{when(run.started_at)}
                    {run.total_median != null && <strong> · score {run.total_median}</strong>}</span>
                  <StatusChip status={run.status} />
                </NavLink>
              </li>
            ))}
          </ul>
          {proposal.runs.length === 0 && <p className="muted small">Not evaluated yet.</p>}
        </section>
      ))}
    </div>
  );
}
