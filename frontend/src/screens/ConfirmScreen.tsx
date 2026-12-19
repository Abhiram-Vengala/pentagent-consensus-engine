import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { get, post, postForm } from "../api";
import { CriteriaCards, FilePicker, FrameworkStatus, RulesPanel, SourceList } from "../components/common";
import { ErrorBox, Loading } from "../components/States";
import type { FrameworkRecord, Job, Opportunity } from "../types";

const STEP_NAMES: Record<string, string> = {
  FETCH_TOPIC: "Topic text", FETCH_WORK_PROGRAMME: "Work programme", FETCH_ANNEXES: "General Annexes",
  FETCH_TEMPLATE: "Part B template", EXTRACT_FRAMEWORK: "Read the award criteria",
};
const UPLOADS: Record<string, string> = {
  general_annexes: "General Annexes", work_programme: "work programme",
};

export default function ConfirmScreen() {
  const { topicId = "" } = useParams();
  const [params] = useSearchParams();
  const forProposal = params.get("proposal");
  const navigate = useNavigate();
  const client = useQueryClient();
  const [stage, setStage] = useState("");
  const [title, setTitle] = useState("");
  const [useFallback, setUseFallback] = useState(false);

  const topic = useQuery({
    queryKey: ["opportunity", topicId], queryFn: () => get<Opportunity>(`/opportunities/${topicId}`),
  });
  const started = useQuery({
    queryKey: ["rules-job-start", topicId, stage],
    queryFn: () => post<Job>("/rules-jobs", { topic_id: topicId, stage: stage || null }),
    enabled: !!topic.data, staleTime: Infinity, retry: false,
  });
  const polled = useQuery({
    queryKey: ["rules-job", started.data?.id],
    queryFn: () => get<Job>(`/rules-jobs/${started.data!.id}`),
    enabled: started.data?.state === "RUNNING",
    refetchInterval: (q) => (q.state.data?.state === "READY" || q.state.data?.state === "FAILED" ? false : 1000),
  });
  const job = polled.data ?? started.data;
  const framework = useQuery({
    queryKey: ["framework", job?.framework_id],
    queryFn: () => get<FrameworkRecord>(`/frameworks/${job!.framework_id}`),
    enabled: !!job?.framework_id, staleTime: 0,
  });
  const fallback = useMutation({ mutationFn: () => post<FrameworkRecord>("/frameworks/fallback", {}) });
  const upload = useMutation({
    mutationFn: ({ kind, file }: { kind: string; file: File }) =>
      postForm("/sources/upload", { kind, topic_id: topicId, file }),
    onSuccess: () => started.refetch(),
  });
  const chosen = fallback.data ?? framework.data;
  const proceed = useMutation({
    mutationFn: async () => {
      if (forProposal) {
        await post(`/proposals/${forProposal}/framework`, { framework_id: chosen!.id });
        return { proposal_id: forProposal };
      }
      return post<{ proposal_id: string }>("/applications",
        { topic_id: topicId, title, stage: chosen!.stage, framework_id: chosen!.id });
    },
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      client.invalidateQueries({ queryKey: ["workspace", data.proposal_id] });
      navigate(`/p/${data.proposal_id}`);
    },
  });

  if (topic.isPending) return <Loading what="Loading the topic" />;
  if (topic.error) return <ErrorBox error={topic.error} onRetry={() => topic.refetch()} />;
  const o = topic.data;
  const text = (value: string) => value || "Not found in the source.";

  const facts: [string, string][] = [
    ["Action type", o.action_type || "not found"], ["Stages", o.two_stage ? "Two-stage" : "Single stage"],
    ["Deadline", o.deadlines.join(", ") || "not found"], ["Budget", o.budget_total || "not found"],
  ];
  return (
    <>
      <div className="narrow">
      <section className="card">
        <p className="eyebrow">Step 1 · Confirm</p>
        <div className="card-head">
          <div>
            <h1>{o.title}</h1>
            <p className="sub">{[o.programme, o.cluster, o.call_id, o.topic_id].filter(Boolean).join(" · ")}</p>
          </div>
          {o.status && <span className="pill idle">{o.status}</span>}
        </div>
        <hr className="divider" />
        <div className="facts-row">
          {facts.map(([k, v]) => <div key={k}><span>{k}</span><strong>{v}</strong></div>)}
        </div>
        {o.two_stage && (
          <label className="field">Which stage is this proposal for?
            <select value={stage || job?.stage || ""} onChange={(e) => { fallback.reset(); setStage(e.target.value); }}>
              <option value="stage1">First stage</option>
              <option value="full">Full application</option>
            </select>
          </label>
        )}
        <details className="more"><summary>Read the topic text (scope, expected outcomes, conditions)</summary>
          <h3>Scope</h3><p className="prewrap clamp">{text(o.scope_text)}</p>
          <h3>Expected outcomes</h3><p className="prewrap">{text(o.expected_outcomes_text)}</p>
          <h3>Conditions</h3><p className="prewrap">{text(o.conditions_text)}</p>
        </details>
      </section>

          <section className="card">
            <h2>How your proposal will be scored</h2>
            <p className="sub">Criteria, scale and pass marks are read from the official documents, not assumed.</p>
            {job && (
              <ul className="steps">
                {job.steps.map((s) => (
                  <li key={s.name} className={s.state}>
                    <strong>{STEP_NAMES[s.name] ?? s.name}</strong> <span>{s.state}</span>
                    {s.message && <small>{s.message}</small>}
                  </li>
                ))}
              </ul>
            )}
            {(started.isFetching || job?.state === "RUNNING") && <Loading what="Fetching official documents" />}
            <ErrorBox error={started.error ?? polled.error ?? framework.error} onRetry={() => started.refetch()} />
            {job?.state === "FAILED" && (
              <div className="panel danger" role="alert">
                <p><strong>No framework could be built.</strong> {job.error}</p>
                {job.excerpt && <details><summary>Text that was read</summary><pre>{job.excerpt}</pre></details>}
                {job.needs_upload.filter((k) => k in UPLOADS).map((kind) => (
                  <FilePicker key={kind} accept=".pdf" busy={upload.isPending}
                    label={`Upload the official ${UPLOADS[kind]} (PDF)`}
                    onFile={(file) => upload.mutate({ kind, file })} />
                ))}
                <button type="button" className="quiet" onClick={() => started.refetch()}>Try again</button>
                <ErrorBox error={upload.error} />
                <label className="check">
                  <input type="checkbox" checked={useFallback} onChange={(e) => setUseFallback(e.target.checked)} />
                  I understand that the fallback default was typed by hand, is not this call's framework, and will be
                  labelled that way on every report.
                </label>
                <button type="button" className="quiet" disabled={!useFallback || fallback.isPending}
                  onClick={() => fallback.mutate()}>Use the fallback default</button>
                <ErrorBox error={fallback.error} />
              </div>
            )}
            {chosen && (
              <>
                <FrameworkStatus status={chosen.status} by={chosen.verified_by} at={chosen.verified_at} />
                <CriteriaCards framework={chosen} />
                {chosen.checks.warnings.map((w) => <p key={w} className="panel caution">{w}</p>)}
                <p><Link to={`/framework/${chosen.id}`}>Check the quoted sources and verify this framework</Link></p>
              </>
            )}
          </section>
          <details className="card more"><summary>Sources and special rules</summary>
          {job && <RulesPanel rules={job.rules} />}
          <section>
            <h3>Source documents</h3>
            <p className="hint">Each source is recorded for traceability.</p>
            {job && <SourceList sources={job.sources} />}
            {o.source_url && <p><a href={o.source_url} target="_blank" rel="noreferrer">Open the topic's source</a></p>}
            {job?.needs_upload.includes("application_form") && (
              <p className="panel caution">The Part B template could not be fetched. You can upload it on the next screen.</p>
            )}
          </section>
          <p className="hint">Different topics have different rules. CASI configures the evaluation for the selected topic and stage.</p>
          </details>
      <section className="card confirm">
        {!forProposal && (
          <label className="field">Name your application
            <input value={title} placeholder={o.title} onChange={(e) => setTitle(e.target.value)} />
          </label>
        )}
        <button type="button" disabled={!chosen || chosen.status === "rejected" || proceed.isPending}
          onClick={() => proceed.mutate()}>
          {forProposal ? "Use this framework" : "This is right: add my proposal"}
        </button>
        <Link to="/">Choose another opportunity</Link>
        <ErrorBox error={proceed.error} />
      </section>
      </div>
    </>
  );
}
