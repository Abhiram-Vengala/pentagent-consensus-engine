import ProfilePicker, { DEFAULT_PROFILE, needsConfirm, useProfiles } from "../components/ProfilePicker";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { del, get, post, postForm } from "../api";
import { CriteriaCards, FilePicker, FrameworkStatus } from "../components/common";
import Compatibility from "../components/CompatReport";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import TemplateSummary, { isCurrent } from "../components/TemplateSummary";
import { PROFILE_NAMES, text, when } from "../format";
import type { CompatReport, DocumentInfo, Workspace } from "../types";

function Evaluate({ id, report, onNewDraft, onNewTemplate }: {
  id: string; report: CompatReport; onNewDraft: () => void; onNewTemplate: () => void;
}) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [profile, setProfile] = useState(DEFAULT_PROFILE);
  const [scenario, setScenario] = useState("agree");
  const [confirmPublic, setConfirmPublic] = useState(false);
  const start = useMutation({
    mutationFn: () => post<{ run_id: string }>(`/proposals/${id}/evaluate`,
      // the button says "Evaluate anyway" whenever either of these is sent as true
      { profile, scenario, confirm_public: confirmPublic,
        acknowledge: report.counts.needs_review > 0, proceed_anyway: report.counts.action_required > 0 }),
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      client.invalidateQueries({ queryKey: ["workspace", id] });
      navigate(`/run/${data.run_id}`);
    },
  });
  const profiles = useProfiles();
  const info = profiles.data?.find((p) => p.name === profile);
  const confirmNeeded = needsConfirm(info, profile);
  const problems = report.counts.action_required > 0;
  const anyway = problems || report.counts.needs_review > 0;
  const wrongTemplate = report.template_match?.looks_like_template === false;
  const waiting = confirmNeeded && !confirmPublic;
  return (
    <section className="panel run-dialog">
      <h2>{problems ? "Evaluate" : "Ready to evaluate"}</h2>
      <p className="hint">{report.package.sections} section(s) will be read by five independent reviewers.
        {report.package.omitted_empty.length > 0 && ` Empty, so left out: ${report.package.omitted_empty.join(", ")}.`}</p>
      {report.package.injection_hits.length > 0 &&
        <p className="panel caution">Text that looks like instructions to a model: {text(report.package.injection_hits)}</p>}
      <details className="inline-note">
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
      <div className="actions">
        {(problems || wrongTemplate) && (
          <>
            <button type="button" className={wrongTemplate ? "quiet" : ""} onClick={onNewDraft}>
              Upload a different draft
            </button>
            <button type="button" className={wrongTemplate ? "first" : "quiet"} onClick={onNewTemplate}>
              Use a different template
            </button>
          </>
        )}
        <button type="button" className={problems || wrongTemplate ? "quiet" : ""}
          disabled={waiting || start.isPending} onClick={() => start.mutate()}>
          {anyway ? "Evaluate anyway" : "Evaluate my proposal"}
        </button>
      </div>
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
  // run the check again after the draft or the template changed, if there is a readable draft
  const recheck = () => {
    const latest = client.getQueryData<Workspace>(key)?.documents.filter((d) => d.role === "draft").at(-1);
    if (latest?.status === "READY") check.mutate();
  };
  const [changeOpen, setChangeOpen] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const draftPanel = useRef<HTMLElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const upload = useMutation({
    mutationFn: ({ role, file }: { role: string; file: File }) =>
      postForm<DocumentInfo>(`/proposals/${id}/documents`, { role, file }),
    onSuccess: async (document) => {
      await refresh();
      if (document.status === "READY") {
        if (document.role === "template") setChangeOpen(false);
        recheck();
      }
    },
  });
  const remove = useMutation({
    mutationFn: (doc: DocumentInfo) => del(`/documents/${doc.id}`),
    onSuccess: async (_, doc) => {
      await refresh();
      if (doc.role === "template") recheck();
    },
  });
  const fetchTemplate = useMutation({
    mutationFn: () => post(`/proposals/${id}/template`),
    onSuccess: async () => {
      await refresh();
      recheck();
    },
  });

  if (space.isPending) return <Loading what="Loading your application" />;
  if (space.error) return <ErrorBox error={space.error} onRetry={() => space.refetch()} />;
  const { proposal, opportunity: o, framework, documents, template, report } = space.data;
  const draft = documents.filter((d) => d.role === "draft").at(-1);
  const uploadedTemplate = documents.filter((d) => d.role === "template").at(-1);
  const runs = proposal.runs;
  const frameworkLink = `/opportunity/${o.topic_id}?proposal=${id}`;
  const current = isCurrent(report, draft, template);
  const newDraft = () => draftPanel.current?.querySelector<HTMLInputElement>("input[type=file]")?.click();
  const newTemplate = () => {
    setChangeOpen(true);
    summary.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const ready = (ok: boolean) => <span className={`dot ${ok ? "good" : "warn"}`}>{ok ? "✓" : "!"}</span>;

  return (
    <>
      <p><span className="chip good">Confirmed: {o.topic_id} · {o.title}</span></p>
      <h1>{proposal.proposal.title}</h1>
      <p className="lead">Upload your draft. Pentagent checks that it follows the template before anything is evaluated.</p>
      <div className="columns wide-left">
        <div>
          <section className="panel" ref={draftPanel}>
            <h2>Your proposal draft <span className="tag">Required</span></h2>
            {draft && <Draft document={draft} onDelete={() => remove.mutate(draft)} />}
            <FilePicker big accept=".docx,.pdf" busy={upload.isPending}
              label={draft ? "Replace your draft" : "Drop your proposal draft here"}
              sub="Word (.docx) or PDF, up to 25 MB" button={draft ? "Choose a new file" : "Choose file"}
              onFile={(file) => upload.mutate({ role: "draft", file })} />
            {(!draft || draft.filename.toLowerCase().endsWith(".pdf")) &&
              <p className="hint">A Word file (.docx) is read more accurately than a PDF. A PDF is needed to count pages.</p>}
            {draft && proposal.versions.length > 0 && <p><Link to={`/p/${id}/sections`}>Read the text as evaluated</Link></p>}
            <ErrorBox error={(upload.variables?.role === "draft" ? upload.error : null) ?? remove.error} />
          </section>

          <div ref={summary}>
            <TemplateSummary template={template} actionType={o.action_type} stage={space.data.stage}
              uploaded={uploadedTemplate} report={report} current={current} checking={check.isPending}
              canCheck={draft?.status === "READY"} onCheck={() => check.mutate()}
              changeOpen={changeOpen} onChange={setChangeOpen} detailsOpen={detailsOpen} onDetails={setDetailsOpen}>
              {!template.available && (
                <>
                  <p className="panel caution">{template.error ?? "The template has not been fetched."}</p>
                  <button type="button" className="quiet" onClick={() => fetchTemplate.mutate()}
                    disabled={fetchTemplate.isPending}>Fetch the official template</button>
                  <ErrorBox error={fetchTemplate.error} />
                </>
              )}
              {uploadedTemplate && <Draft document={uploadedTemplate} onDelete={() => remove.mutate(uploadedTemplate)} />}
              <FilePicker accept=".docx,.pdf" busy={upload.isPending} label="Choose the Part B template (DOCX or PDF)"
                onFile={(file) => upload.mutate({ role: "template", file })} />
              <ErrorBox error={upload.variables?.role === "template" ? upload.error : null} />
              {template.available && (
                <details><summary>Sections the check expects ({template.sections?.length})</summary>
                  <ul>{template.sections?.map((s) => <li key={s.number}>{s.number} {s.title}</li>)}</ul></details>
              )}
              {template.download_url && (
                <p><a href={template.download_url} target="_blank" rel="noreferrer">Download the public template</a>{" "}
                  <small>(the binding version is inside the submission system)</small></p>
              )}
            </TemplateSummary>
          </div>
          <ErrorBox error={check.error} />
          {report && detailsOpen && <Compatibility id={id} report={report} />}
          {draft && draft.status === "READY" && report && current && !check.isPending
            && framework && framework.status !== "rejected" && (
            <Evaluate key={`${draft.id}-${report.id}`} id={id} report={report}
              onNewDraft={newDraft} onNewTemplate={newTemplate} />
          )}
          <p className="hint">Supporting annexes (CVs, letters, budgets) are not read by this version.</p>
        </div>

        <div>
          <section className="panel">
            <h3>Document readiness</h3>
            <ul className="readiness">
              <li>{ready(!!draft && draft.status === "READY")} Draft readable</li>
              <li>{ready(template.available)} Template available</li>
              <li>{ready(current)} Structure checked</li>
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
