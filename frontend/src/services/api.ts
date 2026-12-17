import type {
  ActionPoliciesResponse,
  ActionPolicyAuditItem,
  ActionPolicyDecision,
  AssistantResponse,
  Conversation,
  DashboardSummary,
  DatasetResponse,
  DemoSeedResponse,
  ErrorItem,
  ExperimentsResponse,
  EvaluationRun,
  EvaluationRunResponse,
  IdentityGraphResponse,
  IdentityMatchItem,
  IdentityMatchesResponse,
  IngestResponse,
  IntelligenceEvent,
  Lead,
  LeadDetail,
  LeadIntelligence,
  LeadListResponse,
  NextBestQuestion,
  Paginated,
  PublicConfig,
  Review,
  SystemHealth,
  TimelineResponse,
  WhatIfSimulation,
  Workflow,
  WorkflowList,
  ConversationContinueResponse,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/$/, "");
const ADMIN_KEY_STORAGE = "leadforge.adminKey";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  errors?: unknown;

  constructor(message: string, status: number, detail?: unknown, errors?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.errors = errors;
  }
}

export function getAdminKey(): string {
  try {
    return sessionStorage.getItem(ADMIN_KEY_STORAGE) || "";
  } catch {
    return "";
  }
}

export function setAdminKey(value: string): void {
  try {
    if (value.trim()) sessionStorage.setItem(ADMIN_KEY_STORAGE, value.trim());
    else sessionStorage.removeItem(ADMIN_KEY_STORAGE);
  } catch {
    // Storage can be disabled in privacy mode; the key simply is not persisted.
  }
}

function buildQuery(params?: Record<string, string | number | boolean | null | undefined>): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

function errorMessage(status: number, data: any, fallback: string): string {
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item?.msg === "string" ? item.msg : null))
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  if (typeof data?.message === "string") return data.message;
  return fallback || `Request failed with HTTP ${status}`;
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    headers?: Record<string, string>;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...(options.headers || {}) };
  const adminKey = getAdminKey();
  if (adminKey) headers["X-Admin-Key"] = adminKey;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    throw new ApiError(
      `Cannot reach the LEADFORGE backend at ${API_BASE}. Check that the FastAPI server is running on 127.0.0.1:8000.`,
      0,
    );
  }

  const text = await response.text();
  let data: any = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const message = errorMessage(response.status, data, response.statusText);
    throw new ApiError(message, response.status, data?.detail, data?.errors);
  }
  return data as T;
}

const get = <T>(path: string, params?: Record<string, string | number | boolean | null | undefined>, signal?: AbortSignal) =>
  request<T>(`${path}${buildQuery(params)}`, { signal });

const post = <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
  request<T>(path, { method: "POST", body: body ?? {}, headers });

const patch = <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body });

export const api = {
  config: (signal?: AbortSignal) => get<PublicConfig>("/system/config", undefined, signal),
  health: (signal?: AbortSignal) => get<SystemHealth>("/system/health", undefined, signal),
  errors: (params?: { status?: string; stage?: string; limit?: number }, signal?: AbortSignal) =>
    get<{ items: ErrorItem[]; total: number }>("/system/errors", params, signal),
  retryError: (errorId: number) =>
    post<{ retried: boolean; outcome?: string; message?: string; lead_id?: string; run_id?: number; error_id?: number }>(
      `/system/errors/${errorId}/retry`,
    ),

  dashboard: (signal?: AbortSignal) => get<DashboardSummary>("/dashboard/summary", undefined, signal),
  activities: (params?: { page?: number; page_size?: number; lead_id?: string }, signal?: AbortSignal) =>
    get<Paginated<any>>("/activities", params, signal),
  conversations: (
    params?: { lead_id?: string; direction?: string; delivery_status?: string; page?: number; page_size?: number },
    signal?: AbortSignal,
  ) => get<Paginated<Conversation>>("/conversations", params, signal),
  approveConversation: (id: number, reviewer = "Dashboard reviewer") =>
    post<{ conversation: Conversation; message: string }>(`/conversations/${id}/approve`, { reviewer }),
  simulateSend: (id: number) =>
    post<{ conversation: Conversation; lead_status: string | null; message: string }>(`/conversations/${id}/simulate-send`),

  leads: (
    params?: {
      search?: string;
      classification?: string;
      status?: string;
      source?: string;
      synthetic?: boolean | string;
      page?: number;
      page_size?: number;
      sort_by?: string;
      sort_dir?: string;
    },
    signal?: AbortSignal,
  ) => get<LeadListResponse>("/leads", params, signal),
  lead: (id: string, signal?: AbortSignal) => get<LeadDetail>(`/leads/${id}`, undefined, signal),
  patchLead: (id: string, body: Record<string, unknown>) => patch<Lead>(`/leads/${id}`, body),
  qualifyLead: (id: string) => post<IngestResponse>(`/leads/${id}/qualify`),
  scoreLead: (id: string) =>
    post<{ lead: Lead; scoring: { score: number; classification: string; confidence: number; signals: Record<string, number>; reason: string } }>(
      `/leads/${id}/score`,
    ),
  reviewLead: (id: string, body: Record<string, unknown>) => post<LeadDetail>(`/leads/${id}/review`, body),
  optOutLead: (id: string, body: { reason: string; actor?: string }) => post<Lead>(`/leads/${id}/opt-out`, body),
  resolveDuplicate: (id: string, body: { canonical_lead_id: string | null; reviewer: string; notes?: string }) =>
    post<LeadDetail>(`/leads/${id}/resolve-duplicate`, body),

  websiteWebhook: (payload: Record<string, unknown>) =>
    post<IngestResponse>("/webhooks/website", payload),
  instagramWebhook: (payload: Record<string, unknown>) =>
    post<IngestResponse>("/webhooks/instagram", payload),

  reviews: (params?: { status?: string; reason?: string; page?: number; page_size?: number }, signal?: AbortSignal) =>
    get<Paginated<Review> & { open_count: number }>("/reviews", params, signal),

  workflows: (
    params?: { status?: string; source?: string; lead_id?: string; page?: number; page_size?: number },
    signal?: AbortSignal,
  ) => get<WorkflowList>("/workflows", params, signal),
  workflow: (id: number | string, signal?: AbortSignal) => get<Workflow>(`/workflows/${id}`, undefined, signal),

  evaluationRuns: (signal?: AbortSignal) => get<{ items: EvaluationRun[]; total: number }>("/evaluation/runs", undefined, signal),
  evaluationRun: (id: number, signal?: AbortSignal) => get<EvaluationRun>(`/evaluation/runs/${id}`, undefined, signal),
  evaluationDataset: (version = "v1", signal?: AbortSignal) => get<DatasetResponse>("/evaluation/dataset", { version }, signal),
  runEvaluation: (prompt_version: "v1" | "v2" | "both" = "both", dataset_version = "v1") =>
    post<EvaluationRunResponse>("/evaluation/run", { prompt_version, dataset_version }),

  assistantChat: (payload: { message: string; page_context?: string; lead_id?: string | null; evaluation_run_id?: number | null }, signal?: AbortSignal) =>
    request<AssistantResponse>("/assistant/chat", { method: "POST", body: payload, signal }),

  seedDemo: () => post<DemoSeedResponse>("/demo/seed"),

  // Advanced intelligence: digital twin, what-if simulator, adaptive interviewer
  intelligence: (leadId: string, signal?: AbortSignal) => get<LeadIntelligence>(`/leads/${leadId}/intelligence`, undefined, signal),
  timeline: (leadId: string, signal?: AbortSignal) => get<TimelineResponse>(`/leads/${leadId}/timeline`, undefined, signal),
  experiments: (leadId: string, signal?: AbortSignal) => get<ExperimentsResponse>(`/leads/${leadId}/experiments`, undefined, signal),
  createExperiment: (leadId: string, body: { name?: string; overrides: Record<string, unknown>; created_by?: string }) =>
    post<{ experiment: any; simulation: WhatIfSimulation; lead_modified: boolean }>(`/leads/${leadId}/experiments`, body),
  nextBestQuestion: (leadId: string) => post<NextBestQuestion>(`/leads/${leadId}/next-best-question`),
  previewQuestion: (leadId: string, signal?: AbortSignal) => get<Record<string, any>>(`/leads/${leadId}/conversation/next-question`, undefined, signal),
  continueConversation: (leadId: string, body: { message: string; simulate_send?: boolean; takeover?: boolean; actor?: string }) =>
    post<ConversationContinueResponse>(`/leads/${leadId}/conversation/continue`, body),
  resetQuestionCycle: (leadId: string) => post<Record<string, any>>(`/leads/${leadId}/conversation/reset-cycle`),

  // Identity graph
  identityGraph: (leadId: string, signal?: AbortSignal) => get<IdentityGraphResponse>(`/leads/${leadId}/identity-graph`, undefined, signal),
  globalIdentityGraph: (signal?: AbortSignal) => get<IdentityGraphResponse>("/identity/graph", undefined, signal),
  identityMatches: (params?: { status?: string; min_confidence?: number }, signal?: AbortSignal) =>
    get<IdentityMatchesResponse>("/identity/matches", params, signal),
  confirmMatch: (matchId: number, body: { reviewer: string; notes?: string }) => post<IdentityMatchItem>(`/identity/matches/${matchId}/confirm`, body),
  rejectMatch: (matchId: number, body: { reviewer: string; notes?: string }) => post<IdentityMatchItem>(`/identity/matches/${matchId}/reject`, body),
  mergeIdentity: (body: { source_lead_id: string; target_lead_id: string; reviewer: string; notes?: string }) =>
    post<Record<string, any>>("/identity/merge", body),

  // Action risk policy
  simulateAction: (body: Record<string, unknown>) => post<ActionPolicyDecision>("/actions/simulate", body),
  actionPolicies: (signal?: AbortSignal) => get<ActionPoliciesResponse>("/actions/policies", undefined, signal),
  actionAudit: (params?: { lead_id?: string; decision?: string; limit?: number }, signal?: AbortSignal) =>
    get<{ items: ActionPolicyAuditItem[]; total: number; policy_version: string }>("/actions/audit", params, signal),
};
