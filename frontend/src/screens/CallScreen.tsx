import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { get, post, postForm } from "../api";
import { CriteriaCards, FrameworkStatus, RulesPanel } from "../components/common";
import FileDrop from "../components/FileDrop";
import ProfilePicker, { DEFAULT_PROFILE, needsConfirm, useProfiles } from "../components/ProfilePicker";
import { ErrorBox, Loading } from "../components/States";
import { flow } from "../flow";
import type { DocumentInfo, FrameworkRecord, Job, Opportunity } from "../types";

const short = (text: string, limit = 320) =>
  text.length <= limit ? text : `${text.slice(0, text.lastIndexOf(" ", limit))}…`;

/** Screen 2: the user confirms what CASI found before anything is evaluated. */
export default function CallScreen() {
  const { topicId = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [file, setFile] = useState<File | null>(flow.file);
  const [stage, setStage] = useState("");
  const [profile, setProfile] = useState(DEFAULT_PROFILE);
  const [scenario, setScenario] = useState("agree");
  const [confirmPublic, setConfirmPublic] = useState(false);
  const created = useRef<{ key: string; id: string } | null>(null);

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
  const profiles = useProfiles();
  const confirmNeeded = needsConfirm(profiles.data?.find((p) => p.name === profile), profile);
  const chosen = framework.data;

  const proceed = useMutation({
    mutationFn: async () => {
      const key = `${topicId}/${chosen!.id}`;  // a retry must not create a second application
      if (created.current?.key !== key) {
        const made = await post<{ proposal_id: string }>("/applications",
          { topic_id: topicId, title: "", stage: chosen!.stage, framework_id: chosen!.id });
        created.current = { key, id: made.proposal_id };
      }
      const id = created.current.id;
      const document = await postForm<DocumentInfo>(`/proposals/${id}/documents`, { role: "draft", file: file! });
      return { id, document };
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["proposals"] }),
  });
  // callbacks given to mutate() do not run once the screen is gone, so leaving cancels the next step
  const confirm = () => proceed.mutate(undefined, {
    onSuccess: ({ id, document }) => {
      if (document.status !== "READY") return;
      flow.file = null;
      flow.candidates = [];
      navigate(`/p/${id}/evaluate`, { state: { go: true, profile, scenario, confirmPublic } });
    },
  });

  if (topic.isPending) return <Loading what="Loading the call" />;
  if (topic.error) return <ErrorBox error={topic.error} onRetry={() => topic.refetch()} />;
  const o = topic.data;
  const others = flow.candidates.filter((c) => c.identifier !== o.topic_id && c.identifier !== o.call_id);
  const unreadable = proceed.data && proceed.data.document.status !== "READY" ? proceed.data.document : null;
  const facts: [string, string][] = [
    ["Programme", o.programme], ["Destination or cluster", o.destination || o.cluster],
    ["Type of action", o.action_type], ["Submission deadline", o.deadlines.join(", ")],
    ["Call", o.call_id], ["Status", o.status],
  ];
  const description = o.expected_outcomes_text || o.scope_text;

  return (
    <div className="narrow">
      <h1>Is this your funding call?</h1>
      <p className="lead">Check the details before anything is evaluated.</p>

      {others.length > 0 && (
        <div className="panel caution">
          <strong>We found more than one ID in your document.</strong> Shown below is {o.topic_id}. If another one is
          right, choose it:
          <ul className="others">
            {others.map((c) => (
              <li key={c.identifier}>
                <button type="button" className="link" onClick={() => post<{ opportunity?: Opportunity }>("/resolve",
                  { input: c.identifier })
                  .then((r) => r.opportunity ? navigate(`/confirm/${r.opportunity.topic_id}`) : navigate("/", { state: { manual: true } }))
                  .catch(() => navigate("/", { state: { manual: true } }))}>{c.identifier}</button>{" "}
                <span>({c.where})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <section className="card lift">
        <p className="idline">{o.topic_id}</p>
        <h2 className="call-title">{o.title || "Title not found in the source"}</h2>
        {description && <p className="muted">{short(description)}</p>}
        <dl className="call-facts">
          {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "Not found in the source"}</dd></div>)}
        </dl>
        <p className="retrieved">Retrieved from {o.source}{o.fetched_at && ` on ${o.fetched_at.slice(0, 10)}`}.
          {o.source_url && <> <a href={o.source_url} target="_blank" rel="noreferrer">Open the source</a></>}</p>

        {o.two_stage && (
          <label className="field">Which stage is this proposal for?
            <select value={stage || job?.stage || ""} onChange={(e) => setStage(e.target.value)}>
              <option value="stage1">First stage</option>
              <option value="full">Full application</option>
            </select>
          </label>
        )}

        {(started.isFetching || job?.state === "RUNNING") && <Loading what="Reading the official scoring rules" />}
        <ErrorBox error={started.error ?? polled.error ?? framework.error} onRetry={() => started.refetch()} />
        {job?.state === "FAILED" && (
          <div className="panel danger" role="alert">
            <p><strong>The scoring rules could not be read.</strong> {job.error}</p>
            <p><Link to={`/opportunity/${topicId}`}>Upload the official documents or try again</Link></p>
          </div>
        )}
        {chosen && (
          <details className="more">
            <summary>How it will be scored <FrameworkStatus status={chosen.status} by={chosen.verified_by}
              at={chosen.verified_at} /></summary>
            <CriteriaCards framework={chosen} />
            {chosen.checks.warnings.map((w) => <p key={w} className="panel caution">{w}</p>)}
            {job && job.rules.length > 0 && <RulesPanel rules={job.rules} />}
            <p><Link to={`/framework/${chosen.id}`}>Sources and verification</Link></p>
          </details>
        )}

        <div className="your-file">
          <FileDrop file={file} busy={proceed.isPending}
            onChange={(next) => { flow.file = next; setFile(next); proceed.reset(); }} />
        </div>

        {confirmNeeded && (
          <label className="check">
            <input type="checkbox" checked={confirmPublic} onChange={(e) => setConfirmPublic(e.target.checked)} />
            This proposal is synthetic or already public. Development model services may keep what is sent to them.
          </label>
        )}
        <details className="more">
          <summary>Test settings (for developers)</summary>
          <ProfilePicker value={profile} onChange={setProfile} />
          {profile === "fake" && (
            <label>Scenario
              <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
                <option value="agree">Agree</option><option value="disagree">Disagree</option>
                <option value="omission">Omission</option>
              </select>
            </label>
          )}
        </details>

        {unreadable && (
          <div className="panel danger" role="alert">
            <p><strong>Your file could not be read.</strong> {unreadable.warnings.join(" ")}</p>
          </div>
        )}
        <ErrorBox error={proceed.error} />
        <div className="actions">
          <button type="button" onClick={confirm}
            disabled={!file || !chosen || chosen.status === "rejected" || (confirmNeeded && !confirmPublic) || proceed.isPending}>
            {proceed.isPending ? "Uploading your file…" : "Yes, this is my call — continue"}
          </button>
          <button type="button" className="quiet" disabled={proceed.isPending}
            onClick={() => navigate("/", { state: { manual: true } })}>
            This is not correct
          </button>
        </div>
      </section>
    </div>
  );
}
