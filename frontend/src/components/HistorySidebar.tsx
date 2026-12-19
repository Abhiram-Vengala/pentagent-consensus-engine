import { useQuery } from "@tanstack/react-query";
import { Link, NavLink } from "react-router-dom";
import { get } from "../api";
import { PROFILE_NAMES, when } from "../format";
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
          <NavLink to={proposal.flow === "documents" ? `/p/${proposal.id}` : `/proposal/${proposal.id}`}
            className="history-title">{proposal.title}</NavLink>
          <small>{proposal.topic_title}{proposal.versions[0] && ` · ${when(proposal.versions[0].created_at)}`}</small>
          {[...proposal.versions].reverse().map((version) => (
            <div key={version.id}>
              <Link to={proposal.flow === "documents" ? `/p/${proposal.id}/sections?v=${version.id}`
                : `/proposal/${proposal.id}?v=${version.version}`} className="history-version">
                Version {version.version}
              </Link>
              <ul>
                {proposal.runs.filter((run) => run.version_id === version.id).map((run) => (
                  <li key={run.id}>
                    <NavLink to={`/run/${run.id}`}>
                      <span>{PROFILE_NAMES[run.profile] ?? run.profile} · {when(run.started_at)}
                        {run.total_median != null && <strong> · score {run.total_median}</strong>}</span>
                      <StatusChip status={run.status} />
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}
