import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { API_URL, get, post, put } from "../api";
import { ErrorBox, Loading } from "../components/States";
import type { ImproveChange, ImproveItem, ImprovePlan } from "../types";

const CHANGE_WORDS: Record<ImproveChange, string> = {
  fixed: "Fixed", still_open: "Still open", new: "New", needs_review: "Needs review",
};

function Suggest({ runId, item, profile }: { runId: string; item: ImproveItem; profile: string }) {
  const fake = profile === "fake";
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const ask = useMutation({
    mutationFn: () => post(`/runs/${runId}/improve/items/${item.id}/suggest`,
      { profile, confirm_public: confirm }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["improve", runId] }),
  });
  const s = item.suggestion;
  return (
    <div className="suggest">
      {s && (
        <div className="suggestion">
          <p className="small-label">{s.label}{s.stand_in && " (stand-in from the fake profile, no model wrote this)"}</p>
          {s.status === "needs_review" && <p className="warn-text">Needs review. This wording adds: {s.flagged.join("; ")}.</p>}
          <p className="quote-text">{s.text}</p>
        </div>
      )}
      {!fake && (
        <label className="check"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
          {" "}This paragraph is synthetic or already public</label>
      )}
      <button type="button" className="quiet" disabled={ask.isPending || (!fake && !confirm)} onClick={() => ask.mutate()}>
        {ask.isPending ? "Asking…" : s ? "Suggest wording again" : "Suggest wording"}
      </button>
      <ErrorBox error={ask.error} />
    </div>
  );
}

function Item({ runId, item, profile }: { runId: string; item: ImproveItem; profile: string }) {
  const client = useQueryClient();
  const [note, setNote] = useState(item.note);
  const save = useMutation({
    mutationFn: (v: { status: ImproveItem["status"]; note: string }) => put(`/runs/${runId}/improve/items/${item.id}`, v),
    onSuccess: () => client.invalidateQueries({ queryKey: ["improve", runId] }),
  });
  const [open, setOpen] = useState(false);
  const done = item.status === "done" && !open;
  const where = item.where;
  return (
    <li className={`imp-item ${item.status}`}>
      <div className="imp-head">
        <span className="imp-num">{item.number}</span>
        <span className={`action ${item.action.toLowerCase()}`}>{item.action}</span>
        <strong className="imp-title">{item.title}</strong>
        {item.change && <span className={`tag ${item.change}`}>{CHANGE_WORDS[item.change]}</span>}
        {item.needs_review && <span className="tag needs_review">Needs review</span>}
        {item.status !== "open" && <span className="tag">{item.status === "done" ? "Done" : "Skipped"}</span>}
        {done && <button type="button" className="quiet small" onClick={() => setOpen(true)}>Show</button>}
      </div>
      {!done && (
        <>
          {(where.paragraph_start || where.note || where.section) && (
            <p className="where"><b>Where:</b> {where.section ?? "not stated"}
              {where.paragraph_start && <>, paragraph beginning “{where.paragraph_start}”</>}
              {!where.paragraph_start && where.note && <> ({where.note})</>}</p>
          )}
          <p className="instruction">{item.instruction}</p>
          {item.replacements?.length ? (
            <ul className="repl">{item.replacements.map((r) => <li key={r.from + r.to}>{r.from} → {r.to}</li>)}</ul>
          ) : null}
          {item.action === "Replace" && <Suggest runId={runId} item={item} profile={profile} />}
          <p className="why"><b>Why:</b> {item.why}. <b>Priority:</b> {item.priority}.
            {item.reopened && " You marked this done, but the new evaluation still shows it."}</p>
          <div className="imp-actions">
            <button type="button" disabled={save.isPending} onClick={() => save.mutate({ status: "done", note })}>Done</button>
            <button type="button" className="quiet" disabled={save.isPending} onClick={() => save.mutate({ status: "skipped", note })}>Skip</button>
            {item.status !== "open" && (
              <button type="button" className="quiet" disabled={save.isPending} onClick={() => save.mutate({ status: "open", note })}>Reopen</button>
            )}
            <input type="text" maxLength={500} value={note} placeholder="Add a note (optional)" aria-label={`Note for ${item.number}`}
              onChange={(e) => setNote(e.target.value)}
              onBlur={() => note !== item.note && save.mutate({ status: item.status, note })} />
          </div>
          <ErrorBox error={save.error} />
        </>
      )}
    </li>
  );
}

function Changes({ plan }: { plan: ImprovePlan }) {
  const c = plan.change;
  if (!c) return null;
  return (
    <section className="card">
      <h2>Since version {c.previous_version}</h2>
      <p className="sub">{c.counts.fixed} fixed · {c.counts.still_open} still open · {c.counts.new} new · {c.counts.needs_review} need review</p>
      {c.notes.map((n) => <p key={n} className="hint">{n}</p>)}
      {c.score_changes.length > 0 && (
        <table><thead><tr><th>Criterion</th><th>Before</th><th>After</th><th>Change</th></tr></thead>
          <tbody>{c.score_changes.map((s) => (
            <tr key={s.name}><td>{s.name}</td><td>{s.before ?? "not found"}</td><td>{s.after ?? "not found"}</td>
              <td>{s.delta === null ? "not found" : s.delta > 0 ? `+${s.delta}` : s.delta}</td></tr>))}</tbody></table>
      )}
      {c.fixed.length > 0 && (
        <ul className="plain">{c.fixed.map((g) => <li key={g.id}>{g.number} {g.title} <span className={`tag ${g.label}`}>{CHANGE_WORDS[g.label]}</span></li>)}</ul>
      )}
    </section>
  );
}

export default function ImproveScreen() {
  const { runId = "" } = useParams();
  const plan = useQuery({ queryKey: ["improve", runId], queryFn: () => get<ImprovePlan>(`/runs/${runId}/improve`), staleTime: 0 });
  if (plan.isPending) return <Loading what="Preparing your revision instructions" />;
  if (!plan.data) {
    return (<><p className="crumbs"><Link to={`/run/${runId}`}>Back to the result</Link></p>
      <ErrorBox error={plan.error} onRetry={() => plan.refetch()} /></>);
  }
  const p = plan.data;
  const fake = p.profile === "fake";
  const base = `${API_URL}/api/runs/${runId}`;
  return (
    <>
      <p className="crumbs"><Link to={`/run/${runId}`}>Back to the result</Link></p>
      <section className="card">
        <div className="card-head">
          <div>
            <p className="eyebrow">Improve</p>
            <h1>Improve your proposal</h1>
            <p className="sub">{p.proposal_title ?? "Proposal"}{p.version ? `, version ${p.version}` : ""}</p>
          </div>
          <details className="menu">
            <summary>Download revision instructions</summary>
            <div className="menu-list">
              <a href={`${base}/improve.docx?download=1`}>Word (.docx)</a>
              <a href={`${base}/improve.md?download=1`}>Markdown (.md)</a>
            </div>
          </details>
        </div>
        <div className="stats">
          <div className="stat"><div className="label">Open</div><div className="value">{p.summary.open}</div><div className="note">of {p.summary.items} steps to take</div></div>
          <div className="stat"><div className="label">High priority</div><div className="value">{p.summary.high_open}</div><div className="note">still open</div></div>
        </div>
        <p className="foot">{p.notice} This tool does not edit your file: you make the changes in your own document.
          {fake && " This run used made-up test scores, so these findings are test data."}</p>
      </section>
      <Changes plan={p} />
      {p.steps.map((step) => (
        <section className="card" key={step.number}>
          <h2>STEP {step.number}: {step.name}</h2>
          {step.items.length === 0
            ? <p className="empty">{step.empty_message ?? "Nothing to do here."}</p>
            : <ol className="imp-list">{step.items.map((i) => <Item key={i.id + i.status + i.note} runId={runId} item={i} profile={p.profile} />)}</ol>}
        </section>
      ))}
    </>
  );
}
