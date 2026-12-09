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
  latest_version: number;
  latest_run_status: RunStatus | null;
}
export type HistoryItem = Proposal & { versions: Version[]; runs: RunSummary[] };
export interface ProposalDetail { proposal: Proposal; versions: Version[]; runs: RunSummary[] }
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
  call_title: string;
  topic_title: string;
  destination_title: string;
  protocol_id: string;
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
}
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
