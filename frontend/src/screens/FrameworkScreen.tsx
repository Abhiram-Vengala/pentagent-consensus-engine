import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { get, post } from "../api";
import { CriteriaCards, FrameworkStatus } from "../components/common";
import { ErrorBox, Loading } from "../components/States";
import type { FrameworkRecord } from "../types";

const RULE_NAMES: Record<string, string> = {
  max_score: "Maximum score", criterion_threshold: "Threshold per criterion", overall_threshold: "Overall threshold",
  impact_weight_ia: "Impact weight (Innovation actions)", stage1_threshold: "First-stage threshold",
  stage1_overall_note: "First-stage overall threshold", half_marks: "Half marks",
};

function PageText({ sha, page, quote }: { sha: string; page: number; quote: string }) {
  const [open, setOpen] = useState(false);
  const source = useQuery({
    queryKey: ["page", sha, page], queryFn: () => get<{ text: string }>(`/sources/${sha}/pages/${page}`), enabled: open,
  });
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Show page {page} of the source</summary>
      {source.isPending && open && <Loading />}
      <ErrorBox error={source.error} />
      {source.data && <pre aria-label={`Source page ${page}, containing: ${quote}`}>{source.data.text}</pre>}
    </details>
  );
}

function Aspects({ framework, criterion }: { framework: FrameworkRecord; criterion: FrameworkRecord["criteria"][number] }) {
  const client = useQueryClient();
  const [text, setText] = useState(criterion.aspects.join("\n"));
  const save = useMutation({
    mutationFn: () => post<FrameworkRecord>(`/frameworks/${framework.id}/aspects`,
      { criterion: criterion.id, aspects: text.split("\n") }),
    onSuccess: (data) => client.setQueryData(["framework", framework.id], data),
  });
  return (
    <section className="panel">
      <h3>{criterion.name}</h3>
      {criterion.aspects.length === 0 ? <p className="empty">No aspects were read.</p> : (
        <ul>{criterion.aspects.map((a, i) => <li key={a}>{a} <small>(page {criterion.aspect_pages[i]})</small></li>)}</ul>
      )}
      {framework.status !== "fallback_default" && (
        <details>
          <summary>Correct the aspects</summary>
          <label>One per line, copied word for word from the source
            <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <button type="button" className="quiet" onClick={() => save.mutate()} disabled={save.isPending}>Save aspects</button>
          <ErrorBox error={save.error} />
        </details>
      )}
    </section>
  );
}

export default function FrameworkScreen() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const found = useQuery({
    queryKey: ["framework", id], queryFn: () => get<FrameworkRecord>(`/frameworks/${id}`), staleTime: 0,
  });
  const review = useMutation({
    mutationFn: (action: "verify" | "reject") => post<FrameworkRecord>(`/frameworks/${id}/${action}`, { name }),
    onSuccess: (data) => client.setQueryData(["framework", id], data),
  });
  if (found.isPending) return <Loading what="Loading framework" />;
  if (found.error) return <ErrorBox error={found.error} onRetry={() => found.refetch()} />;
  const f = found.data;

  return (
    <div className="narrow">
      <h1>Verify the evaluation framework</h1>
      <p className="lead">Check that each value below matches the quoted sentence from the official source.</p>
      <p><FrameworkStatus status={f.status} by={f.verified_by} at={f.verified_at} /> <code>{f.protocol_id}</code></p>
      <CriteriaCards framework={f} />
      <p>Source: {f.source.url.startsWith("https://")
        ? <a href={f.source.url} target="_blank" rel="noreferrer">{f.source.title}</a> : f.source.title}
        {f.source.sha256 && <> · <code>SHA-256 {f.source.sha256}</code></>}</p>
      <h2>Values and the sentences they were read from</h2>
      {Object.keys(f.numbers).length === 0 && <p className="empty">No quoted values: nothing was read from a source.</p>}
      {Object.entries(f.numbers).map(([key, n]) => (
        <section key={key} className="card">
          <h3>{RULE_NAMES[key] ?? key}{n.value !== null && `: ${n.value}`}</h3>
          <blockquote>“{n.quote}”<cite>page {n.page}</cite></blockquote>
          <PageText sha={f.source.sha256} page={n.page} quote={n.quote} />
        </section>
      ))}
      {!!f.checks.numbers_missing?.length &&
        <p className="panel danger">Not found in the source: {f.checks.numbers_missing.join(", ")}.</p>}
      <h2>Assessment aspects</h2>
      {f.criteria.map((c) => <Aspects key={`${c.id}-${c.aspects.length}`} framework={f} criterion={c} />)}
      {!!f.checks.seed_differences?.length && (
        <section className="panel caution"><h3>Differences from the earlier hand-written protocol</h3>
          <ul>{f.checks.seed_differences.map((d) => <li key={d}>{d}</li>)}</ul></section>
      )}
      {f.checks.warnings.map((w) => <p key={w} className="panel caution">{w}</p>)}
      {f.checks.descriptors && <p className="hint">{f.checks.descriptors}</p>}
      <section className="panel">
        <h3>Your decision</h3>
        <label className="field">Your name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div className="actions">
          <button type="button" disabled={!name.trim() || review.isPending || f.status === "fallback_default"}
            onClick={() => review.mutate("verify")}>Mark as verified</button>
          <button type="button" className="quiet" disabled={!name.trim() || review.isPending}
            onClick={() => review.mutate("reject")}>Reject</button>
          <button type="button" className="quiet" onClick={() => navigate(-1)}>Back</button>
        </div>
        <p className="hint">A rejected framework blocks evaluation.</p>
        <ErrorBox error={review.error} />
      </section>
    </div>
  );
}
