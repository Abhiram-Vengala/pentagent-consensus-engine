import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post, put } from "../api";
import type { CompatReport, CompatStatus, DraftHeading, Issue, MappingChange } from "../types";
import { ErrorBox } from "./States";

const BANNER: Record<CompatStatus, [string, string]> = {
  passed: ["", "The draft follows the template"],
  warning: ["warn", "Can be evaluated, with warnings"],
  needs_review: ["warn", "A few items need your review"],
  action_required: ["bad", "Action needed before evaluation"],
};
const LABEL: Record<CompatStatus, [string, string]> = {
  action_required: ["bad", "Action needed"],
  needs_review: ["info", "Needs your review"],
  warning: ["warn", "Warnings"],
  passed: ["good", "Passed"],
};

function Choose({ report, section, headings, onChoose, busy }: {
  report: CompatReport; section: string; headings: DraftHeading[]; busy: boolean;
  onChoose: (change: MappingChange) => void;
}) {
  const found = report.sections.find((s) => s.number === section);
  if (!found) return null;
  const reviewable = found.requirement !== "mandatory" ||
    report.issues.some((i) => i.template_ref === section && i.status === "needs_review");
  const value = found.not_applicable ? "na" : found.matched ? String(found.draft_block) : "";
  return (
    <label className="choose">Which heading in your draft is “{found.number} {found.title}”?
      <select value={value} disabled={busy} onChange={(e) => {
        const v = e.target.value;
        onChoose({ template_section: section, draft_block_index: v === "" || v === "na" ? null : Number(v),
          not_applicable: v === "na" });
      }}>
        <option value="">{found.mapping ? "Undo my choice" : "Not chosen"}</option>
        {reviewable && <option value="na">This section does not apply to us</option>}
        {headings.map((h) => (
          <option key={h.block} value={h.block}>
            {h.page ? `p${h.page} · ` : ""}{h.number ? `${h.number} ` : ""}{h.title.slice(0, 70)}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function Compatibility({ id, report }: { id: string; report: CompatReport }) {
  const client = useQueryClient();
  const base = `/proposals/${id}/versions/${report.draft_id}`;
  const headings = useQuery({ queryKey: ["headings", report.draft_id], queryFn: () => get<DraftHeading[]>(`${base}/headings`) });
  const save = useMutation({
    mutationFn: (change: MappingChange) => put<CompatReport>(`${base}/mappings`, { mappings: [change] }),
    onSettled: () => client.invalidateQueries({ queryKey: ["workspace", id] }),
  });
  const [publicTitles, setPublicTitles] = useState(false);
  const ask = useMutation({
    mutationFn: () => post<CompatReport>(`/proposals/${id}/check`, { semantic_profile: "mesh-basic", confirm_public: publicTitles }),
    onSettled: () => client.invalidateQueries({ queryKey: ["workspace", id] }),
  });
  const [tone, headline] = BANNER[report.status];
  const choose = { report, headings: headings.data ?? [], onChoose: save.mutate, busy: save.isPending || !!report.stale };

  const card = (issue: Issue, key: number) => (
    <article key={key} className="issue">
      <p><strong>{issue.message}</strong><br />
        <small>{issue.reason} {issue.how_to_fix}
          {issue.requirement !== "mandatory" && ` (Template: ${issue.requirement}.)`}</small></p>
      {(issue.template_excerpt || issue.evidence) && (
        <div className="columns">
          <blockquote>{issue.template_excerpt || "No template text for this item."}<cite>Template</cite></blockquote>
          <blockquote>{issue.evidence?.excerpt || "Nothing found in the draft."}<cite>Your draft
            {issue.evidence?.page ? `, page ${issue.evidence.page}` : ""}</cite></blockquote>
        </div>
      )}
      {issue.code.startsWith("SECTION_") && issue.status !== "warning" &&
        <Choose {...choose} section={issue.template_ref} />}
      {issue.code === "SEMANTIC_SUGGESTION" && issue.evidence && (
        <button type="button" className="quiet" disabled={save.isPending} onClick={() => save.mutate(
          { template_section: issue.template_ref, draft_block_index: issue.evidence!.block, accepted_suggestion: true })}>
          Accept this suggestion
        </button>
      )}
    </article>
  );
  const group = (status: "action_required" | "needs_review" | "warning", open: boolean) => {
    const items = report.issues.filter((i) => i.status === status);
    if (items.length === 0) return null;
    return (
      <details className="card group" open={open}>
        <summary><span className={`chip ${LABEL[status][0]}`}>{LABEL[status][1]}</span> {items.length}</summary>
        {items.map(card)}
      </details>
    );
  };

  return (
    <>
      <section className="card" role="status">
        <div className="card-head">
          <div>
            <p className="eyebrow">Structure check</p>
            <h2>{headline}</h2>
          </div>
          <span className={`pill ${tone}`}>{LABEL[report.status][1]}</span>
        </div>
        <div className="facts-row">
          {(Object.keys(LABEL) as CompatStatus[]).map((s) => (
            <div key={s}><span>{LABEL[s][1]}</span><strong>{report.counts[s]}</strong></div>
          ))}
        </div>
        <p className="foot">{report.disclaimer}</p>
        {report.semantic?.enabled && <p className="foot">Heading suggestions: {report.semantic.status}</p>}
      </section>
      {report.semantic?.enabled && (report.counts.needs_review > 0 || report.counts.action_required > 0) && (
        <section className="card">
          <label className="check">
            <input type="checkbox" checked={publicTitles} onChange={(e) => setPublicTitles(e.target.checked)} />
            My headings are synthetic or already public. Only headings are sent to the Mesh model service.
          </label>
          <button type="button" className="quiet" disabled={!publicTitles || ask.isPending} onClick={() => ask.mutate()}>
            Ask a model for heading suggestions
          </button>
          <ErrorBox error={ask.error} />
        </section>
      )}
      {report.stale && <p className="panel caution">The draft or framework changed since this check. Check again.</p>}
      <ErrorBox error={save.error ?? headings.error} />
      {group("action_required", true)}
      {group("needs_review", true)}
      {group("warning", false)}
      {report.passed.length > 0 && (
        <details className="card group">
          <summary><span className="chip good">Passed</span> {report.passed.length}</summary>
          <ul>{report.passed.map((p) => <li key={p}>{p}</li>)}</ul>
        </details>
      )}
      <details className="card group">
        <summary>Sections and matches ({report.sections.filter((s) => s.matched).length} of {report.sections.length} found)</summary>
        <div className="scroll">
          <table>
            <thead><tr><th>Template</th><th>Your draft ({report.draft_filename})</th><th className="n">Words</th></tr></thead>
            <tbody>
              {report.sections.map((s) => (
                <tr key={s.number}>
                  <td>{s.number} {s.title}{s.requirement !== "mandatory" && ` (${s.requirement})`}</td>
                  <td>{s.matched ? <>{s.draft_title}{s.draft_page ? ` (page ${s.draft_page})` : ""}
                    {s.mapping && <small> {s.mapping === "suggestion" ? "suggested by a model, confirmed by you" : "chosen by you"}</small>}</>
                    : <em>{s.not_applicable ? "marked not applicable by you" : "not found"}</em>}</td>
                  <td className="n">{s.matched ? s.word_count : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="hint">Wrong match? Choose the right heading.</p>
        {report.sections.map((s) => <Choose key={s.number} {...choose} section={s.number} />)}
      </details>
      <p className="chips">{report.criteria.map((c) => (
        <span key={c.id} className={`chip ${c.covered ? "good" : "bad"}`}>{c.covered ? "✓" : "✕"} {c.criterion}</span>
      ))}</p>
    </>
  );
}
