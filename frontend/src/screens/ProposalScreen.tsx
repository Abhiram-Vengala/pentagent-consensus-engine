import ProfilePicker, { needsConfirm, useProfiles } from "../components/ProfilePicker";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { del, get, post, postForm } from "../api";
import { CriteriaCards, FilePicker, FrameworkStatus } from "../components/common";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import { PROFILE_NAMES, text, when } from "../format";
import type { CompatReport, DocumentInfo, Workspace } from "../types";

const BANNER = {
  passed: ["success", "The draft follows the template"],
  warning: ["caution", "The draft can be evaluated, with warnings"],
  action_required: ["danger", "Action needed before evaluation"],
} as const;

function Compatibility({ report }: { report: CompatReport }) {
  const [tone, headline] = BANNER[report.status];
  return (
    <>
      <div className={`panel ${tone}`} role="status">
        <h2>{headline}</h2>
        <span className="chip bad">{report.counts.action_required} need action</span>{" "}
        <span className="chip warn">{report.counts.warning} warning(s)</span>{" "}
        <span className="chip info">{report.sections.filter((s) => s.matched).length} of {report.sections.length} sections found</span>
        <p>{report.disclaimer}</p>
      </div>
      {report.stale && <p className="panel caution">The draft or framework changed since this check. Check again.</p>}
      <section className="panel scroll">
        <h3>Sections</h3>
        <table>
          <thead><tr><th>Template</th><th>Your draft ({report.draft_filename})</th><th className="n">Words</th></tr></thead>
          <tbody>
            {report.sections.map((s) => (
              <tr key={s.number} className={s.matched || s.optional ? "" : "changed"}>
                <td>{s.number} {s.title}{s.optional && " (optional)"}</td>
                <td>{s.matched ? <>{s.draft_title}{s.draft_page ? ` (page ${s.draft_page})` : ""}</> : <em>not found</em>}</td>
                <td className="n">{s.matched ? s.word_count : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>{report.criteria.map((c) => (
          <span key={c.id} className={`chip ${c.covered ? "good" : "bad"}`}>{c.covered ? "✓" : "✕"} {c.criterion}</span>
        ))}</p>
      </section>
      {report.issues.length > 0 && (
        <section className="panel">
          <h3>Issues</h3>
          {report.issues.map((issue, i) => (
            <article key={i} className="issue">
              <p>
                <span className={`chip ${issue.severity === "warning" ? "warn" : "bad"}`}>
                  {issue.severity === "warning" ? "Warning" : "Action needed"}
                </span>{" "}
                {issue.message} <small>{issue.suggestion}</small>
              </p>
              {(issue.template_excerpt || issue.draft_ref) && (
                <div className="columns">
                  <blockquote>{issue.template_excerpt || "No template text for this issue."}<cite>Template</cite></blockquote>
                  <blockquote>{issue.draft_ref?.excerpt || "Nothing in the draft."}<cite>Your draft
                    {issue.draft_ref?.page ? `, page ${issue.draft_ref.page}` : ""}</cite></blockquote>
                </div>
              )}
            </article>
          ))}
        </section>
      )}
    </>
  );
}

function Evaluate({ id, report }: { id: string; report: CompatReport }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [profile, setProfile] = useState("fake");
  const [scenario, setScenario] = useState("agree");
  const [acknowledge, setAcknowledge] = useState(false);
  const [confirmPublic, setConfirmPublic] = useState(false);
  const start = useMutation({
    mutationFn: () => post<{ run_id: string }>(`/proposals/${id}/evaluate`,
      { profile, scenario, acknowledge, confirm_public: confirmPublic }),
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      client.invalidateQueries({ queryKey: ["workspace", id] });
      navigate(`/run/${data.run_id}`);
    },
  });
  const profiles = useProfiles();
  const info = profiles.data?.find((p) => p.name === profile);
  const confirmNeeded = needsConfirm(info, profile);
  const blocked = (report.counts.action_required > 0 && !acknowledge) || (confirmNeeded && !confirmPublic);
  return (
    <section className="panel run-dialog">
      <h2>Evaluate</h2>
      <p className="hint">About {report.package.est_tokens.toLocaleString()} tokens in {report.package.sections} section(s).
        {report.package.omitted_empty.length > 0 && ` Empty, so left out: ${report.package.omitted_empty.join(", ")}.`}</p>
      {report.package.injection_hits.length > 0 &&
        <p className="panel caution">Text that looks like instructions to a model: {text(report.package.injection_hits)}</p>}
      <ProfilePicker value={profile} onChange={setProfile} />
      {profile === "fake" && (
        <label>Scenario
          <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            <option value="agree">Agree</option><option value="disagree">Disagree</option>
            <option value="omission">Omission</option>
          </select>
        </label>
      )}
      {confirmNeeded && (
        <>
          {report.package.est_tokens > 6000 && info?.name === "dev-free" && (
            <p className="panel caution">Free models have small per-minute limits. A document this large may be slow or fail.</p>
          )}
          <label className="check">
            <input type="checkbox" checked={confirmPublic} onChange={(e) => setConfirmPublic(e.target.checked)} />
            This text is synthetic or already public. Development model services may keep what is sent to them.
          </label>
        </>
      )}
      {report.counts.action_required > 0 && (
        <label className="check">
          <input type="checkbox" checked={acknowledge} onChange={(e) => setAcknowledge(e.target.checked)} />
          I understand and want to evaluate anyway ({report.counts.action_required} unresolved issue(s)).
        </label>
      )}
      <button type="button" disabled={blocked || start.isPending} onClick={() => start.mutate()}>Run evaluation</button>
      <ErrorBox error={start.error} />
    </section>
  );
}

function Draft({ document, onDelete }: { document: DocumentInfo; onDelete: () => void }) {
  return (
    <div className="file">
      <div>
        <strong>{document.filename}</strong>
        <small>
          Version {document.version_no} · uploaded {when(document.created_at)}
          {document.stats && ` · ${document.stats.pages ? `${document.stats.pages} pages · ` : ""}${document.stats.words} words`}
        </small>
        {document.status === "FAILED" && <span className="chip bad">Unreadable</span>}
        {document.warnings.map((w) => <small key={w}>{w}</small>)}
      </div>
      <button type="button" className="quiet" onClick={onDelete}>Remove</button>
    </div>
  );
}

export default function ProposalScreen() {
  const { id = "" } = useParams();
  const client = useQueryClient();
  const key = ["workspace", id];
  const space = useQuery({ queryKey: key, queryFn: () => get<Workspace>(`/proposals/${id}/workspace`), staleTime: 0 });
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const check = useMutation({ mutationFn: () => post<CompatReport>(`/proposals/${id}/check`), onSettled: refresh });
  const upload = useMutation({
    mutationFn: ({ role, file }: { role: string; file: File }) =>
      postForm<DocumentInfo>(`/proposals/${id}/documents`, { role, file }),
    onSuccess: async (document) => {
      await refresh();
      if (document.status === "READY") check.mutate();
    },
  });
  const remove = useMutation({ mutationFn: (doc: string) => del(`/documents/${doc}`), onSettled: refresh });
  const fetchTemplate = useMutation({ mutationFn: () => post(`/proposals/${id}/template`), onSettled: refresh });

  if (space.isPending) return <Loading what="Loading your application" />;
  if (space.error) return <ErrorBox error={space.error} onRetry={() => space.refetch()} />;
  const { proposal, opportunity: o, framework, documents, template, report } = space.data;
  const draft = documents.filter((d) => d.role === "draft").at(-1);
  const uploadedTemplate = documents.filter((d) => d.role === "template").at(-1);
  const runs = proposal.runs;
  const frameworkLink = `/opportunity/${o.topic_id}?proposal=${id}`;
  const ready = (ok: boolean) => <span className={`dot ${ok ? "good" : "warn"}`}>{ok ? "✓" : "!"}</span>;

  return (
    <>
      <p><span className="chip good">Confirmed: {o.topic_id} · {o.title}</span></p>
      <h1>{proposal.proposal.title}</h1>
      <p className="lead">Upload your draft. CASI checks that it follows the template before anything is evaluated.</p>
      <div className="columns wide-left">
        <div>
          <section className="panel">
            <h2>Your proposal draft <span className="tag">Required</span></h2>
            {draft && <Draft document={draft} onDelete={() => remove.mutate(draft.id)} />}
            <FilePicker accept=".docx,.pdf" busy={upload.isPending}
              label={draft ? "Replace: drop your new draft here or choose a file (DOCX or PDF)"
                : "Drop your draft here or choose a file (DOCX or PDF, up to 25 MB)"}
              onFile={(file) => upload.mutate({ role: "draft", file })} />
            {draft && proposal.versions.length > 0 && <p><Link to={`/p/${id}/sections`}>Read the text as evaluated</Link></p>}
            <ErrorBox error={upload.error ?? remove.error} />
          </section>

          <section className="panel">
            <h2>Official Part B template <span className="tag">Used for the check</span></h2>
            {template.available ? (
              <>
                <p>{template.origin === "upload" ? "Uploaded by you" : "Fetched from the official source"} on{" "}
                  {template.retrieved_at?.slice(0, 10)} · {template.sections?.length} numbered sections</p>
                <details><summary>Sections the check expects</summary>
                  <ul>{template.sections?.map((s) => <li key={s.number}>{s.number} {s.title}</li>)}</ul></details>
              </>
            ) : (
              <>
                <p className="panel caution">{template.error ?? "The template has not been fetched."}</p>
                <button type="button" className="quiet" onClick={() => fetchTemplate.mutate()}
                  disabled={fetchTemplate.isPending}>Fetch the official template</button>
                <ErrorBox error={fetchTemplate.error} />
              </>
            )}
            {template.download_url && (
              <p><a href={template.download_url} target="_blank" rel="noreferrer">Download the public template</a>{" "}
                <small>(the binding version is inside the submission system)</small></p>
            )}
            {uploadedTemplate && <Draft document={uploadedTemplate} onDelete={() => remove.mutate(uploadedTemplate.id)} />}
            <details open={!template.available}>
              <summary>Upload a template instead</summary>
              <FilePicker accept=".docx,.pdf" busy={upload.isPending} label="Choose the Part B template (DOCX or PDF)"
                onFile={(file) => upload.mutate({ role: "template", file })} />
            </details>
          </section>
          <p className="hint">Supporting annexes (CVs, letters, budgets) are not read by this version.</p>

          {check.isPending && <Loading what="Checking compatibility" />}
          <ErrorBox error={check.error} />
          {report && <Compatibility report={report} />}
        </div>

        <div>
          <section className="panel">
            <h3>Document readiness</h3>
            <ul className="readiness">
              <li>{ready(!!draft && draft.status === "READY")} Draft readable</li>
              <li>{ready(template.available)} Template available</li>
              <li>{ready(!!report && !report.stale)} Structure checked</li>
              <li>{ready(!!framework && framework.status !== "rejected")} Evaluation framework</li>
            </ul>
            {draft && draft.status === "READY" && (
              <button type="button" className="quiet" onClick={() => check.mutate()} disabled={check.isPending}>
                Check compatibility again
              </button>
            )}
          </section>
          <section className="panel">
            <h3>Evaluation framework</h3>
            {framework ? (
              <>
                <FrameworkStatus status={framework.status} by={framework.verified_by} at={framework.verified_at} />
                <CriteriaCards framework={framework} />
                <p><Link to={`/framework/${framework.id}`}>Sources and verification</Link> ·{" "}
                  <Link to={frameworkLink}>Rebuild</Link></p>
              </>
            ) : <p><Link to={frameworkLink}>Build the evaluation framework</Link></p>}
          </section>
          {draft && draft.status === "READY" && report && !report.stale && framework && framework.status !== "rejected" && (
            <Evaluate key={draft.id} id={id} report={report} />
          )}
          <section className="panel">
            <h3>Runs</h3>
            {runs.length === 0 ? <p className="empty">No runs yet.</p> : (
              <ul className="runs">
                {runs.map((r) => (
                  <li key={r.id}>
                    <Link to={`/run/${r.id}`}>v{r.version} · {PROFILE_NAMES[r.profile] ?? r.profile} · {when(r.started_at)}</Link>
                    <StatusChip status={r.status} />
                  </li>
                ))}
              </ul>
            )}
            {proposal.versions.length > 1 && <Link to={`/compare?proposal=${id}`}>Compare versions</Link>}
          </section>
        </div>
      </div>
    </>
  );
}
