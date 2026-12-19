import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { get } from "../api";
import { ErrorBox, Loading } from "../components/States";
import VersionCompare from "../components/VersionCompare";
import { PROFILE_NAMES, when } from "../format";
import type { Comparison, HistoryItem, RunSummary } from "../types";

const finished = (r: RunSummary) => r.status === "VALID" || r.status === "INVALID";

/** Latest finished runs of the two newest consecutive versions that both have one. */
function suggest(history: HistoryItem[], proposalId: string | null): [string, string] {
  for (const proposal of history) {
    if (proposalId && proposal.id !== proposalId) continue;
    const latest = new Map<number, string>();
    for (const run of proposal.runs) {
      if (finished(run) && !latest.has(run.version)) latest.set(run.version, run.id); // newest first
    }
    for (let n = proposal.latest_version - 1; n >= 1; n--) {
      const a = latest.get(n), b = latest.get(n + 1);
      if (a && b) return [a, b];
    }
  }
  return ["", ""];
}

export default function CompareScreen() {
  const [params, setParams] = useSearchParams();
  const history = useQuery({ queryKey: ["proposals"], queryFn: () => get<HistoryItem[]>("/proposals") });
  const [defaultA, defaultB] = suggest(history.data ?? [], params.get("proposal"));
  const a = params.get("a") ?? defaultA;
  const b = params.get("b") ?? defaultB;
  const comparison = useQuery({
    queryKey: ["compare", a, b],
    queryFn: () => get<Comparison>(`/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
    enabled: !!a && !!b,
  });

  if (history.isPending) return <Loading />;
  if (history.error) return <ErrorBox error={history.error} onRetry={() => history.refetch()} />;

  const picker = (label: string, value: string, key: "a" | "b") => (
    <label>{label}
      <select value={value} onChange={(e) => setParams({ a, b, [key]: e.target.value })}>
        <option value="">Choose a run</option>
        {history.data.map((p) => (
          <optgroup key={p.id} label={p.title}>
            {p.runs.filter(finished).map((r) => (
              <option key={r.id} value={r.id}>
                v{r.version} · {PROFILE_NAMES[r.profile] ?? r.profile} · {when(r.started_at)} · {r.status}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </label>
  );

  return (
    <>
      <p className="eyebrow">My work</p>
      <h1>Compare versions</h1>
      <p className="lead">See how the score changed between two evaluations of your proposal.</p>
      <div className="columns">{picker("Run A (before)", a, "a")}{picker("Run B (after)", b, "b")}</div>
      {(!a || !b) && <p className="empty">Choose two finished runs. Evaluate two versions of a proposal to fill these in.</p>}
      {a && b && comparison.isPending && <Loading what="Comparing" />}
      <ErrorBox error={comparison.error} onRetry={() => comparison.refetch()} />
      {comparison.data && <VersionCompare data={comparison.data} />}
    </>
  );
}
