export interface Criterion { id: string; name: string; threshold: number | null; weight: number | null }
export interface Framework {
  protocol_id: string;
  axis_noun_plural: string;
  scale: { min: number; max: number; step: number | null };
  overall_threshold: number | null;
  aggregation: string | null;
  criteria: Criterion[];
  provenance: { status: string | null };
}
export interface Call {
  call_id: string;
  title: string;
  action_type: string;
  programme?: string;
  stage?: string;
  status: "available" | "planned";
  note?: string;
  default_sample_id?: string;
  topics?: { topic_id: string; title: string }[];
  destinations?: { destination_id: string; title: string }[];
  framework?: Framework;
}
export interface Catalogue { label: string; calls: Call[] }
export interface Section { id: string; title: string; text: string }
export interface Sample { title: string; sections: Section[] }
export interface CheckReport {
  sha256: string;
  sections: number | unknown[];
  chars: number;
  est_tokens: number;
  problems: unknown[];
  injection_hits: unknown[];
  ok: boolean;
}
export type RunStatus = "QUEUED" | "RUNNING" | "VALID" | "INVALID" | "FAILED";
export interface RunSummary {
  id: string;
  version_id: string;
  version: number;
  profile: string;
  status: RunStatus;
  stage: string | null;
  error: string | null;
  started_at: string;
  recommendation: string | null;
  total_median: number | null;
}
export interface Version {
  id: string;
  version: number;
  package_sha256: string;
  note: string | null;
  created_at: string;
  sections?: Section[];
  check?: CheckReport;
}
export interface Proposal {
  id: string;
  title: string;
  call_id: string;
  call_title: string;
  topic_title: string;
  destination_title: string;
  protocol_id: string;
  flow: "documents" | "sample";
  latest_version: number;
  latest_run_status: RunStatus | null;
}
export type HistoryItem = Proposal & { versions: Version[]; runs: RunSummary[] };
export interface ProposalDetail { proposal: Proposal; versions: Version[]; runs: RunSummary[] }
export interface ProfileInfo {
  name: string; label: string; live: boolean; development: boolean;
  models: { id: string; model: string }[]; key_vars: string[]; missing_keys: string[]; priced: boolean;
}
export interface RunCost {
  usd: number; input_tokens: number; output_tokens: number; calls: number; calls_without_cost: number; note: string;
}
export interface ReplaySource { source_run_id: string; label: string }

export interface RunHeader {
  run_id: string;
  status: RunStatus;
  profile: string;
  recorded: boolean;
  error: string | null;
  version: number;
  proposal_id: string;
  proposal_title: string;
  version_id: string;
  flow: "documents" | "sample";
  call_title: string;
  topic_title: string;
  destination_title: string;
  protocol_id: string;
  /** Set when the run was started although the structure check had blocking items. */
  structure_note?: string | null;
}
export interface EvaluatorMeta { id: string; provider: string | null; model: string | null; is_chair: boolean }
export interface RunEvent { type: string; ts: string | null; data: Record<string, unknown> }
export interface RunState extends RunHeader {
  stage: string | null;
  round: number | null;
  evaluators: EvaluatorMeta[];
  events: RunEvent[];
}
export interface ResultCriterion {
  axis_id: string;
  name: string;
  threshold: number | null;
  scores: Record<string, number | null>;
  median: number | null;
  mean: number | null;
  status: string | null;
}
export interface ResultEvaluator extends EvaluatorMeta {
  round: number | null;
  overall_score: number | null;
  recommendation: unknown;
  reliability: unknown;
  verified_quotes: number | null;
  total_quotes: number | null;
  criteria: {
    axis_id: string;
    name: string;
    score: number | null;
    justification: string | null;
    evidence: { quote: string | null; locator: unknown; verified: boolean | null }[];
  }[];
}
export interface Chair {
  agreements: unknown[];
  disagreements: unknown[];
  minority_views: unknown[];
  omitted_evidence: unknown[];
  residual_risks: unknown[];
  other: Record<string, unknown>;
}
export interface RunResult extends RunHeader {
  cost?: RunCost | null;
  framework: Framework;
  invalid_reasons: unknown[];
  final_recommendation: string | null;
  pcs: number | null;
  cv: number | null;
  confidence: unknown;
  rounds_used: number | null;
  indicative: { total_median: number | null; total_mean: number | null; threshold: number | null };
  notes: unknown[];
  triggers: unknown[];
  minority_flags: unknown[];
  label_map: Record<string, unknown>;
  chair: Chair;
  criteria: ResultCriterion[];
  evaluators: ResultEvaluator[];
  traceability: Traceability | null;
  /** The Chair's estimate of the total if the fixable weaknesses were fixed. */
  potential?: { total: number } | null;
  /** The proposal's own name and acronym, when its first pages state them. */
  identity?: { name: string; acronym: string } | null;
  /** Present when a programme computes its own result (EIC). It replaces the generic verdict. */
  programme_result?: ProgrammeResult | null;
}
export interface ProgrammeResult {
  valid: boolean;
  total: number | null;
  total_max: number;
  meets_thresholds: boolean | null;
  below: string[];
  criteria: { axis_id: string; name: string; score: number; threshold: number; weight: number; meets: boolean }[];
  eligibility: { line: string; problem: boolean; notice?: string | null } | null;
}
export interface Traceability {
  status: string;
  framework_id: string | null;
  topic_id: string | null;
  topic_sha256: string | null;
  sources: { sha256: string; title: string; url: string; retrieved_at: string; origin: string }[];
  warnings: string[];
  rules: Quote[];
}
export interface Quote { rule: string; document: string; page: number; quote: string; sha256: string }
export interface CompareSide {
  run_id: string;
  version: number;
  profile: string;
  status: RunStatus;
  total_median: number | null;
  recommendation: string | null;
}
export interface Comparison {
  a: CompareSide;
  b: CompareSide;
  criteria: {
    axis_id: string;
    name: string;
    threshold: number | null;
    median_a: number | null;
    median_b: number | null;
    delta: number | null;
    status_a: string | null;
    status_b: string | null;
    status_changed: boolean;
    by_evaluator: { evaluator_id: string; a: number | null; b: number | null; delta: number | null }[];
  }[];
  total_delta: number | null;
  scale: Framework["scale"];
  aggregation: string | null;
  warnings: string[];
  label: string;
}

export interface Opportunity {
  topic_id: string;
  title: string;
  programme: string;
  cluster: string;
  destination: string;
  destination_note: string;
  call_id: string;
  call_title: string;
  action_type: string;
  status: string;
  status_note: string;
  opening_date: string;
  deadlines: string[];
  two_stage: boolean;
  lump_sum: boolean;
  budget_total: string;
  contribution_range: string;
  scope_text: string;
  expected_outcomes_text: string;
  conditions_text: string;
  documents: { kind: string; title: string; url: string }[];
  source: string;
  source_url: string;
  source_sha256: string;
  source_pages: number[];
  fetched_at: string;
}
export type OpportunityRow = Pick<Opportunity, "topic_id" | "title" | "call_id" | "cluster" | "destination" |
  "action_type" | "status" | "deadlines" | "two_stage">;
export interface Resolved {
  kind: "topic" | "call";
  identifier: string;
  notes: string[];
  source: string;
  fetched_at: string;
  opportunity?: Opportunity;
  topics?: Opportunity[];
}
export interface Facets {
  work_programmes: { id: string; label: string; period: string }[];
  offline: boolean;
  stored_topics: number;
}
export interface Rule { sentence: string; keywords: string[] }
export interface SourceDoc {
  sha256: string; kind: string; url: string; title: string; period: string;
  size: number; retrieved_at: string; origin: string;
}
export interface Job {
  id: string;
  topic_id: string;
  stage: string;
  state: "RUNNING" | "READY" | "FAILED";
  steps: { name: string; state: string; message: string }[];
  error: string | null;
  error_code: string | null;
  excerpt: string;
  framework_id: string | null;
  needs_upload: string[];
  template_url: string;
  rules: Rule[];
  sources: SourceDoc[];
}
export interface FrameworkRecord {
  id: string;
  status: "auto_extracted" | "verified" | "rejected" | "fallback_default";
  protocol_id: string;
  protocol_sha256: string;
  verified_by: string | null;
  verified_at: string | null;
  action_type: string;
  stage: string;
  period: string;
  /** EIC only: what the call asks for besides the proposal. */
  needs?: { letters: boolean; budget_table: boolean };
  criteria: {
    id: string; name: string; threshold: number | null; weight: number;
    aspects: string[]; aspect_pages: number[];
  }[];
  numbers: Record<string, { value: number | null; quote: string; page: number }>;
  scale: { min: number; max: number; step: number };
  overall_threshold: number | null;
  checks: {
    warnings: string[]; numbers_missing?: string[]; seed_differences?: string[];
    aspects_machine_readable?: boolean; step?: string; descriptors?: string; changed_since_previous?: string[];
  };
  source: { sha256: string; title: string; url: string; retrieved_at: string; origin: string };
  extracted_at: string;
}
export interface DocumentInfo {
  id: string;
  version_no: number;
  role: "draft" | "template" | "commitment_letter";
  filename: string;
  sha256: string;
  size: number;
  status: "READY" | "FAILED";
  created_at: string;
  warnings: string[];
  stats: { pages: number | null; words: number; headings: number; tables: number } | null;
}
export type CompatStatus = "passed" | "warning" | "needs_review" | "action_required";
export interface Issue {
  code: string;
  status: Exclude<CompatStatus, "passed">;
  requirement: "mandatory" | "optional" | "conditional" | "informational";
  message: string;
  reason: string;
  how_to_fix: string;
  template_ref: string;
  template_excerpt: string;
  evidence: { block: number; page: number | null; excerpt: string } | null;
}
export interface DraftHeading { block: number; number: string | null; title: string; page: number | null; excerpt: string }
export interface MappingChange {
  template_section: string;
  draft_block_index: number | null;
  not_applicable?: boolean;
  accepted_suggestion?: boolean;
}
export interface Suggestion {
  template_section: string; draft_block_index: number; title: string; page: number | null; explanation: string;
}
export interface CompatReport {
  id: string;
  status: CompatStatus;
  counts: Record<CompatStatus, number>;
  sections: {
    number: string; title: string; level: number; optional: boolean; matched: boolean;
    requirement: Issue["requirement"]; not_applicable: boolean; mapping: "user" | "suggestion" | null;
    draft_block: number | null; draft_title: string | null; draft_page: number | null; word_count: number;
  }[];
  criteria: { id: string; criterion: string; covered: boolean; sections: string[] }[];
  issues: Issue[];
  passed: string[];
  semantic?: { enabled: boolean; status: string; suggestions: Suggestion[] };
  disclaimer: string;
  package: { sections: number; omitted_empty: string[]; est_tokens: number; injection_hits: unknown[]; problems: unknown[] };
  draft_id: string;
  draft_filename: string;
  draft_version: number;
  template_sha256: string;
  template_match?: { expected: number; found: number; looks_like_template: boolean };
  stale?: boolean;
}
export interface TemplateState {
  available: boolean;
  download_url: string;
  error?: string;
  origin?: string;
  retrieved_at?: string;
  sha256?: string;
  title?: string;
  sections?: { number: string; title: string; level: number; optional: boolean }[];
  tables?: string[];
}
export interface Workspace {
  proposal: ProposalDetail;
  stage: string;
  opportunity: Opportunity;
  framework: FrameworkRecord | null;
  documents: DocumentInfo[];
  template: TemplateState;
  report: CompatReport | null;
}

// ---- Improve step ---------------------------------------------------------------------------------
export type ImproveAction = "Remove" | "Replace" | "Add" | "Clarify" | "Fix";
export type ImproveStatus = "open" | "done" | "skipped";
export type ImproveChange = "fixed" | "still_open" | "new" | "needs_review";
export interface ImproveSuggestion {
  status: "ok" | "needs_review" | "stand_in"; stand_in: boolean; flagged: string[]; text: string; label: string;
}
export interface ImproveItem {
  id: string; number: string; action: ImproveAction; title: string; instruction: string; why: string;
  priority: "high" | "medium" | "low"; minority: boolean; needs_review: boolean; kind: string;
  where: { section: string | null; paragraph_start: string | null; verified: boolean | null; note: string | null };
  raised_by: { count: number; total: number } | null;
  replacements?: { from: string; to: string }[];
  change: ImproveChange | null; reopened?: boolean;
  status: ImproveStatus; note: string; suggestion: ImproveSuggestion | null;
}
export interface ImproveStep { number: number; name: string; items: ImproveItem[]; empty_message?: string }
export interface ImproveChangeBlock {
  previous_version: number; comparable: boolean; notes: string[];
  counts: Record<ImproveChange, number>;
  fixed: { id: string; number: string; title: string; label: "fixed" | "needs_review" }[];
  score_changes: { name: string; before: number | null; after: number | null; delta: number | null }[];
  total_delta: number | null;
}
export interface ImprovePlan {
  title: string; notice: string; run_id: string; profile: string; proposal_title: string | null; version: number | null;
  steps: ImproveStep[]; change: ImproveChangeBlock | null;
  summary: { items: number; open: number; done: number; skipped: number; high_open: number };
}
