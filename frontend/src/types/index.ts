export type Classification = "HOT" | "WARM" | "COLD" | "SENSITIVE" | null;

export type LeadStatus =
  | "NEW"
  | "QUALIFYING"
  | "SCORED"
  | "FOLLOW_UP_SENT"
  | "HANDED_OVER"
  | "CLOSED"
  | "OPTED_OUT"
  | "DUPLICATE";

export interface EvidenceSignal {
  signal: string;
  points: number;
  max: number;
  reason: string;
  evidence?: string[];
}

export interface Lead {
  id: string;
  source: "website" | "instagram";
  external_id: string | null;
  name: string | null;
  email: string | null;
  phone: string | null;
  company: string | null;
  location: string | null;
  extracted_need: string | null;
  budget_min: number | null;
  budget_max: number | null;
  budget_currency: string | null;
  timeline: string | null;
  decision_maker: boolean | null;
  purchase_intent: string | null;
  missing_fields: string[];
  score: number | null;
  classification: Classification;
  score_reason: string | null;
  score_confidence: number | null;
  confidence_band: string | null;
  evidence_signals: EvidenceSignal[];
  qualification_status: string | null;
  lead_status: LeadStatus | string;
  lead_status_label: string | null;
  assigned_owner: string | null;
  is_opted_out: boolean;
  duplicate_of: string | null;
  is_synthetic: boolean;
  demo_scenario: string | null;
  language: string | null;
  guardrail_flags: string[];
  routing_action: string | null;
  clarification_questions: string[];
  clarification_status: string | null;
  engine_mode: string | null;
  username: string | null;
  created_at: string | null;
  updated_at: string | null;
  last_activity_at: string | null;
}

export interface Activity {
  id: number;
  lead_id: string;
  activity_type: string;
  description: string;
  metadata: Record<string, unknown>;
  created_at: string | null;
  lead_name?: string | null;
  lead_company?: string | null;
  classification?: Classification;
  is_synthetic?: boolean;
}

export interface Conversation {
  id: number;
  lead_id: string;
  direction: "inbound" | "outbound";
  message: string;
  message_type: string;
  delivery_status: string;
  approved: boolean;
  simulated: boolean;
  idempotency_key: string | null;
  created_at: string | null;
  lead_name?: string | null;
  lead_email?: string | null;
  lead_company?: string | null;
  lead_classification?: Classification;
  lead_status?: string | null;
  is_opted_out?: boolean;
  assigned_owner?: string | null;
  is_synthetic?: boolean;
}

export interface Review {
  id: number;
  lead_id: string;
  reason: string;
  original_classification: Classification;
  original_score: number | null;
  corrected_classification: Classification;
  reviewer: string | null;
  reviewer_notes: string | null;
  review_status: "open" | "resolved" | string;
  created_at: string | null;
  resolved_at: string | null;
  lead_name?: string | null;
  lead_email?: string | null;
  lead_company?: string | null;
  lead_classification?: Classification;
  lead_score?: number | null;
  lead_status?: string | null;
  is_synthetic?: boolean;
}

export interface AuditLog {
  id: number;
  lead_id: string | null;
  run_id: number | null;
  event_type: string;
  input_snapshot: Record<string, unknown> | null;
  model_output: Record<string, unknown> | null;
  decision: string | null;
  action_taken: string | null;
  model_name: string | null;
  prompt_version: string | null;
  latency_ms: number | null;
  error_details: string | null;
  created_at: string | null;
}

export interface LeadDetail extends Lead {
  original_message: string | null;
  normalised_message: string | null;
  activities: Activity[];
  conversations: Conversation[];
  reviews: Review[];
  audit_logs: AuditLog[];
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface LeadListResponse extends Paginated<Lead> {
  filters: Record<string, unknown>;
}

export interface Stage {
  name: string;
  label?: string | null;
  status: "pending" | "running" | "completed" | "failed" | "skipped" | string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  detail: Record<string, any>;
}

export interface Workflow {
  id: number;
  lead_id: string | null;
  correlation_id: string;
  source: string;
  status: "running" | "completed" | "failed" | string;
  current_stage: string | null;
  engine_mode: string | null;
  prompt_version: string | null;
  model_name: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  error: string | null;
  output: Record<string, any>;
  stages: Stage[];
}

export interface WorkflowList extends Paginated<Workflow> {
  stage_overview: Array<{
    name: string;
    label: string;
    counts: Record<string, number>;
    total: number;
  }>;
}

export interface IngestResponse {
  duplicate_webhook: boolean;
  outcome: string;
  message: string;
  lead: Lead | null;
  workflow: Workflow | null;
  duplicate_of?: string | null;
  duplicate_lead_id?: string | null;
  dedup_method?: string | null;
  match_score?: number | null;
}

export interface EvaluationSummary {
  id: number;
  prompt_version: string;
  model_name: string;
  engine_mode: string;
  accuracy: number | null;
  hot_recall: number | null;
  hot_precision: number | null;
  extraction_accuracy: number | null;
  routing_correctness: number | null;
  dataset_size: number | null;
  created_at: string | null;
}

export interface DashboardSummary {
  total_leads: number;
  hot_leads: number;
  warm_leads: number;
  cold_leads: number;
  sensitive_leads: number;
  unscored_leads: number;
  pending_human_reviews: number;
  follow_ups_sent: number;
  duplicate_detections: number;
  synthetic_leads: number;
  captured_leads: number;
  pipeline: Record<string, number>;
  distribution: Array<{ name: string; key: string; value: number; color: string }>;
  recent_leads: Lead[];
  activity_feed: Activity[];
  workflow_health: {
    total: number;
    completed: number;
    failed: number;
    running: number;
    success_rate: number | null;
    average_duration_ms: number | null;
    open_errors: number;
  };
  evaluation_summary: EvaluationSummary | null;
  engine_mode: string;
  engine_mode_label: string;
  llm_live_configured: boolean;
  fallback_active: boolean;
  generated_at: string;
}

export interface PerClassMetric {
  precision: number;
  recall: number;
  f1: number;
  support: number;
}

export interface EvalCase {
  case_id: string;
  category: string;
  category_label: string;
  description: string;
  expected_classification: Classification;
  actual_classification: Classification;
  classification_correct: boolean;
  routing_expected: string[];
  routing_actual: string[];
  routing_all_correct: boolean;
  fields_correct: number;
  fields_total: number;
  duplicate_correct: boolean;
  guardrail_passed: number;
  guardrail_checks: number;
  latency_ms: number;
  score: number | null;
  confidence: number | null;
  passed: boolean;
  failure_reasons?: string[];
}

export interface FailureAnalysis {
  case_id: string;
  category: string;
  prompt_version: string;
  reason: string;
  reasons: string[];
  proposed_improvement: string | null;
  expected: Record<string, any>;
  actual: Record<string, any>;
  extracted_fields: Record<string, any>;
}

export interface EvaluationMetrics {
  dataset_size: number;
  classified_cases_evaluated: number;
  excluded_from_classification: number;
  accuracy: number | null;
  macro_f1: number | null;
  weighted_f1: number | null;
  hot_recall: number | null;
  hot_precision: number | null;
  per_class: Record<string, PerClassMetric>;
  extraction_accuracy: number | null;
  extraction_exact_case_accuracy: number | null;
  routing_correctness: number | null;
  duplicate_handling_correctness: number | null;
  duplicate_category_correctness: number | null;
  guardrail_correctness: number | null;
  guardrail_checks: number;
  guardrail_passed: number;
  cases_passed: number;
  cases_passed_rate: number | null;
  average_latency_ms: number | null;
  p95_latency_ms: number | null;
  average_llm_latency_ms: number | null;
  estimated_cost_per_lead: number | null;
  total_estimated_cost: number | null;
  pricing_configured: boolean;
  failure_count: number;
  failures: FailureAnalysis[];
  cases: EvalCase[];
  categories: Record<string, { label: string; cases: number; passed: number; classifications: Record<string, number> }>;
  fallback_warning: string | null;
  engine_mode: string;
  field_accuracy: Record<string, { correct: number; total: number; accuracy: number }>;
}

export interface EvaluationRun {
  id: number;
  dataset_version: string;
  prompt_version: string;
  model_name: string;
  engine_mode: string;
  latency: number | null;
  estimated_cost: number | null;
  created_at: string | null;
  metrics: EvaluationMetrics;
  confusion_matrix: {
    labels: string[];
    matrix: number[][];
    orientation: string;
    evaluated_cases: number;
    excluded_cases: number;
  };
}

export interface ComparisonRow {
  run_id: number | null;
  prompt_version: string;
  model_name: string;
  engine_mode: string;
  accuracy: number | null;
  hot_precision: number | null;
  hot_recall: number | null;
  warm_precision: number | null;
  warm_recall: number | null;
  cold_precision: number | null;
  cold_recall: number | null;
  macro_f1: number | null;
  extraction_accuracy: number | null;
  routing_correctness: number | null;
  duplicate_handling_correctness: number | null;
  guardrail_correctness: number | null;
  average_latency_ms: number | null;
  estimated_cost_per_lead: number | null;
}

export interface Comparison {
  dataset_version: string | null;
  engine_mode: string;
  live_prompt_comparison: boolean;
  note: string;
  rows: ComparisonRow[];
  delta_v2_minus_v1: Record<string, number> | null;
  created_at: string;
}

export interface EvaluationRunResponse {
  mode: string;
  engine_mode: string;
  fallback_warning: string | null;
  runs: EvaluationRun[];
  comparison: Comparison;
  report_paths: Record<string, any>;
  message: string;
}

export interface DatasetCase {
  id: string;
  category: string;
  category_label: string;
  synthetic: boolean;
  description: string;
  steps: Array<{ source: string; payload: Record<string, any>; expected_routing?: string; expected_guardrail?: string[] }>;
  expected: Record<string, any>;
}

export interface DatasetResponse {
  version: string;
  name: string;
  synthetic: boolean;
  notice: string | null;
  matching_rules: Record<string, any> | null;
  case_count: number;
  category_counts: Record<string, { label: string; count: number }>;
  cases: DatasetCase[];
}

export interface ErrorItem {
  id: number;
  lead_id: string | null;
  run_id: number | null;
  stage: string;
  error_type: string;
  error_message: string;
  retry_count: number;
  status: string;
  created_at: string | null;
  resolved_at: string | null;
}

export interface PublicConfig {
  app_env: string;
  llm_provider: string;
  llm_model: string;
  llm_base_url: string;
  live_llm_configured: boolean;
  active_mode: string;
  prompt_version: string;
  low_confidence_threshold: number;
  min_budget_inr: number;
  auto_send_followups: boolean;
  max_automated_messages: number;
  max_error_retries: number;
  booking_url: string;
  admin_key_required: boolean;
  pricing_configured: boolean;
  langfuse_configured: boolean;
  database_backend: string;
}

export interface SystemHealth {
  status: string;
  backend: { status: string; environment?: string; version?: string; [key: string]: unknown };
  database: { status: string; backend: string; [key: string]: unknown };
  llm: {
    provider: string;
    model: string;
    live_configured: boolean;
    mode: string;
    fallback_active: boolean;
    fallback_label: string;
    warning?: string | null;
    [key: string]: unknown;
  };
  errors: {
    open_errors: number;
    total_errors: number;
    failed_workflows: number;
    total_retries: number;
    recent: ErrorItem[];
    [key: string]: unknown;
  };
  workflow_latency: { average_ms: number | null; p95_ms: number | null; sample_size: number };
  config?: PublicConfig;
  [key: string]: unknown;
}

export interface AssistantResponse {
  answer: string;
  mode: "live" | "local_help" | "local_help_fallback" | string;
  engine_mode: string;
  model_name: string;
  latency_ms: number;
  sources: string[];
  notice: string | null;
}

export interface DemoScenarioResult {
  scenario: string;
  label: string;
  synthetic: boolean;
  outcomes: string[];
  duplicate_webhook: boolean;
  lead_ids: string[];
  primary_lead: Lead | null;
}

export interface DemoSeedResponse {
  synthetic: boolean;
  notice: string;
  engine_mode: string | null;
  scenarios: DemoScenarioResult[];
}

export interface WebhookResult extends IngestResponse {}

export interface IntelligenceEvent {
  id: number;
  lead_id: string;
  event_type: string;
  category: string;
  summary: string;
  data: Record<string, any>;
  actor: string;
  created_at: string | null;
}

export interface LeadIntelligence {
  lead_id: string;
  saved_at: string;
  lead: Lead;
  facts: {
    confirmed: Record<string, any>;
    inferred: Record<string, any>;
    unknown: string[];
    missing_fields: string[];
  };
  classification_history: Array<{ score: number | null; classification: string | null; confidence: number | null; at: string | null; event_id: number }>;
  score_history: Array<{ score: number | null; confidence: number | null; at: string | null }>;
  human_corrections: IntelligenceEvent[];
  previous_actions: IntelligenceEvent[];
  outbound_action_count: number;
  recommended_next_action: string;
  summary: {
    what_we_know: string[];
    what_we_do_not_know: string[];
    what_changed: string[];
    why_classification_changed: string;
    what_should_happen_next: string;
  };
  events: IntelligenceEvent[];
  event_count: number;
}

export interface TimelineResponse {
  lead_id: string;
  immutable: boolean;
  total: number;
  events: IntelligenceEvent[];
}

export interface WhatIfSimulation {
  hypothetical: boolean;
  disclaimer: string;
  lead_id: string;
  overrides: Record<string, any>;
  original: { score: number | null; classification: string | null; confidence: number | null; confidence_band: string; signals: Record<string, number>; missing_fields: string[] };
  hypothetical_result: {
    score: number;
    classification: string;
    confidence: number;
    confidence_band: string;
    signals: Record<string, number>;
    missing_fields: string[];
    reason: string;
    human_review_recommended: boolean;
    human_review_reason: string | null;
  };
  score_delta: number;
  confidence_delta: number;
  changed_signals: Array<{ signal: string; original_points: number; hypothetical_points: number; max: number; explanation: string }>;
  scoring_explanation: Array<{ signal: string; points: number; max: number; reason: string }>;
  missing_information: string[];
}

export interface ExperimentRecord {
  id: number;
  lead_id: string;
  name: string;
  overrides: Record<string, any>;
  original_score: number | null;
  original_classification: string | null;
  hypothetical_score: number | null;
  hypothetical_classification: string | null;
  result: WhatIfSimulation;
  created_by: string;
  created_at: string | null;
  hypothetical: boolean;
}

export interface SensitivityResponse {
  hypothetical: boolean;
  lead_id: string;
  baseline_score: number;
  baseline_classification: string;
  candidates: Array<{ field: string; label: string; hypothetical_value: any; potential_score_gain: number; potential_confidence_gain: number; resulting_score: number; resulting_classification: string }>;
}

export interface NextBestQuestion {
  lead_id: string;
  sufficient_information: boolean;
  question: string | null;
  field: string | null;
  language: string;
  potential_score_gain: number;
  potential_confidence_gain: number;
  rationale: string;
  ranked_gaps?: Array<{ field: string; label: string; potential_score_gain: number; resulting_score: number; resulting_classification: string }>;
}

export interface ExperimentsResponse {
  lead_id: string;
  items: ExperimentRecord[];
  total: number;
  sensitivity: SensitivityResponse;
  next_best_question: NextBestQuestion;
}

export interface ConversationContinueResponse {
  lead: Lead;
  hypothetical: false;
  engine_mode: string;
  model_name: string;
  fallback: boolean;
  fallback_reason: string | null;
  extraction: Record<string, any>;
  changed_fields: Record<string, any>;
  rescore: { previous: { score: number | null; classification: string | null; confidence: number | null }; score: number; classification: string; confidence: number; signals: Record<string, number>; reason: string; missing_fields: string[] };
  next_question: { should_ask: boolean; question: string; field: string; language: string; questions_asked: number; questions_remaining: number } | null;
  question_decision: Record<string, any>;
  new_messages: Conversation[];
  recommended_action: string;
  human_takeover: boolean;
  message?: string;
}

export interface IdentityNode {
  id: string;
  label: string;
  type: string;
  subtitle?: string;
  score?: number | null;
  classification?: string | null;
  lead_status?: string;
  lead_id?: string;
  summary?: string;
  created_at?: string | null;
  [key: string]: any;
}

export interface IdentityEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  confidence: number;
  explanation: string;
  status?: string;
  match_id?: number;
  relationship_types?: string[];
}

export interface IdentityMatchItem {
  id: number;
  lead_a_id: string;
  lead_b_id: string;
  lead_a_name?: string | null;
  lead_b_name?: string | null;
  lead_a_source?: string | null;
  lead_b_source?: string | null;
  lead_a_email?: string | null;
  lead_b_email?: string | null;
  relationship_type: string;
  relationship_types: string[];
  confidence: number;
  status: string;
  evidence: { summary?: string; details?: Record<string, any>; weights?: Record<string, number> };
  reviewed_by: string | null;
  notes: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface IdentityGraphResponse {
  generated_from: string;
  focus_lead_id: string | null;
  nodes: IdentityNode[];
  edges: IdentityEdge[];
  matches: Array<Record<string, any>>;
  lead_details: Record<string, Record<string, any>>;
  relationship_weights: Record<string, number>;
  relationship_types: string[];
  status_definitions: Record<string, string>;
}

export interface IdentityMatchesResponse {
  items: IdentityMatchItem[];
  total: number;
  relationship_weights: Record<string, number>;
  relationship_types: string[];
}

export interface PolicyRule {
  rule: string;
  passed: boolean;
  effect: string;
  explanation: string;
}

export interface ActionPolicyDecision {
  action: string;
  action_label: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  decision: "ALLOW" | "HUMAN_REVIEW" | "BLOCK";
  reason: string;
  required_approval: boolean;
  policy_version: string;
  triggered_rules: PolicyRule[];
  rules: PolicyRule[];
  context: Record<string, any>;
  simulated: boolean;
  notice: string;
}

export interface ActionPoliciesResponse {
  policy_version: string;
  risk_levels: string[];
  decisions: string[];
  actions: Array<{ action: string; label: string; description: string; outbound: boolean }>;
  rules: Array<{ rule: string; description: string; risk: string }>;
  limits: { max_automated_messages: number; low_confidence_threshold: number };
}

export interface ActionPolicyAuditItem {
  id: number;
  lead_id: string | null;
  action: string;
  risk_level: string;
  decision: string;
  reason: string;
  required_approval: boolean;
  policy_version: string;
  triggered_rules: PolicyRule[];
  detail: Record<string, any>;
  simulated: boolean;
  created_at: string | null;
}
