/** One short answer about the draft and the template. The full check stays behind "Details". */
import type { ReactNode } from "react";
import type { CompatReport, DocumentInfo, TemplateState } from "../types";

const many = (n: number, one: string, more: string) => `${n} ${n === 1 ? one : more}`;

/** True when the report belongs to the draft and template shown now. */
export function isCurrent(report: CompatReport | null, draft: DocumentInfo | undefined, template: TemplateState) {
  return !!report && !report.stale && report.draft_id === draft?.id && report.template_sha256 === template.sha256;
}

/** The most important blocking problem in one sentence. */
function reason(report: CompatReport): string {
  const blocking = report.issues.filter((i) => i.status === "action_required");
  const kinds: [string, (n: number) => string][] = [
    ["UNREADABLE_CONTENT", () => "The draft has almost no readable text"],
    ["SECTION_MISSING", (n) => many(n, "required section is missing", "required sections are missing")],
    ["SECTION_EMPTY", (n) => many(n, "required section has too little text", "required sections have too little text")],
    ["TABLE_MISSING", (n) => many(n, "required table is missing", "required tables are missing")],
    ["PAGE_LIMIT_EXCEEDED", () => "The draft is over the page limit"],
    ["CRITERION_NOT_COVERED", (n) => many(n, "award criterion has no text", "award criteria have no text")],
  ];
  for (const [code, say] of kinds) {
    const n = blocking.filter((i) => i.code === code).length;
    if (n === 0) continue;
    const rest = report.counts.action_required - n;
    return `${say(n)}${rest > 0 ? `, plus ${many(rest, "other problem", "other problems")}` : ""}.`;
  }
  return `${many(report.counts.action_required, "problem needs", "problems need")} fixing.`;
}

export function verdict(report: CompatReport): [string, string, string] {
  const { action_required: blocked, needs_review: review } = report.counts;
  if (report.template_match && !report.template_match.looks_like_template)
    return [blocked ? "bad" : "warn", blocked ? "✕" : "!", "This draft doesn't look like this template."];
  if (blocked) return ["bad", "✕", reason(report)];
  if (report.issues.some((i) => i.code === "TEMPLATE_UNPARSEABLE"))
    return ["warn", "!", "The template's headings could not be read, so the structure was not checked."];
  if (review) return ["warn", "!", `${many(review, "small thing", "small things")} to look at.`];
  return ["good", "✓", "No structure problems found."];
}

export default function TemplateSummary({ template, actionType, stage, uploaded, report, current, checking,
  canCheck, onCheck, changeOpen, onChange, detailsOpen, onDetails, children }: {
  template: TemplateState; actionType: string; stage: string; uploaded?: DocumentInfo;
  report: CompatReport | null; current: boolean; checking: boolean; canCheck: boolean; onCheck: () => void;
  changeOpen: boolean; onChange: (open: boolean) => void;
  detailsOpen: boolean; onDetails: (open: boolean) => void;
  /** The upload tools shown under "Change template". */
  children: ReactNode;
}) {
  const date = template.retrieved_at?.slice(0, 10);
  const name = template.origin === "upload"
    ? `the Part B template you uploaded (${uploaded ? `“${uploaded.filename}”, ` : ""}${date})`
    : `Horizon Europe ${actionType}${stage === "stage1" ? " stage 1" : ""} Part B template (fetched ${date})`;
  const shown = current && !checking ? report : null;
  const [tone, mark, sentence] = shown ? verdict(shown) : ["", "", ""];
  const open = changeOpen || !template.available;
  return (
    <section className="card summary">
      {template.available && <p className="against">{shown ? "Checked against" : "Template"}: {name}</p>}
      <div role="status">
        {shown && <p className={`verdict ${tone}`}><span aria-hidden="true">{mark}</span> {sentence}</p>}
        {checking && <p className="verdict"><span className="spinner" aria-hidden="true" /> Checking your draft…</p>}
        {!shown && !checking && template.available && (
          <p className="hint">{!canCheck ? "Upload your draft to check it against this template."
            : report ? "Something changed since the last check." : "Your draft has not been checked yet."}</p>
        )}
      </div>
      {!shown && !checking && template.available && canCheck &&
        <button type="button" className="quiet" onClick={onCheck}>Check my draft</button>}
      <p className="summary-links">
        {report && template.available && (
          <button type="button" className="link" aria-expanded={detailsOpen} onClick={() => onDetails(!detailsOpen)}>
            {detailsOpen ? "Hide details" : "Details"}
          </button>
        )}
        {template.available && (
          <button type="button" className="link" aria-expanded={open} onClick={() => onChange(!changeOpen)}>
            Change template
          </button>
        )}
      </p>
      {open && <div id="change-template">{children}</div>}
    </section>
  );
}
