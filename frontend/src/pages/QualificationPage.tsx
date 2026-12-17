import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  Circle,
  Clock,
  FileJson,
  Loader2,
  MessageSquare,
  Sparkles,
  XCircle,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import {
  ActionButton,
  ClassificationBadge,
  EmptyState,
  ErrorPanel,
  FallbackBanner,
  KeyValue,
  LoadingPanel,
  PageHeader,
  Panel,
  StatusBadge,
  SyntheticBadge,
  OutcomeBadge,
} from "../components/ui";
import type { Stage, Workflow } from "../types";
import { formatDateTime, formatMs, formatPct, leadDisplayName, sourceLabel, titleCase } from "../utils/format";

const STAGE_ORDER = ["capture", "normalise", "deduplicate", "qualify", "validate", "score", "route", "act", "audit"];

function stageIcon(status: string) {
  if (status === "completed") return CheckCircle2;
  if (status === "failed") return XCircle;
  if (status === "running") return Loader2;
  if (status === "skipped") return Circle;
  return Clock;
}

function stageTone(status: string): string {
  if (status === "completed") return "border-emerald-400/30 bg-emerald-500/10 text-emerald-200";
  if (status === "failed") return "border-rose-400/30 bg-rose-500/10 text-rose-200";
  if (status === "running") return "border-violet-400/30 bg-violet-500/15 text-violet-200";
  if (status === "skipped") return "border-slate-500/30 bg-slate-500/10 text-slate-400";
  return "border-white/10 bg-white/[0.03] text-slate-400";
}

function formatDetailValue(value: unknown): string {
  if (value === null || value === undefined) return "Unknown";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function QualificationPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlLeadId = searchParams.get("lead_id") || "";
  const leadsQuery = useApi((signal) => api.leads({ page_size: 60, sort_by: "created_at", sort_dir: "desc" }, signal), []);
  const [selectedLeadId, setSelectedLeadId] = useState(urlLeadId);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [selectedStageName, setSelectedStageName] = useState<string | null>(null);

  useEffect(() => {
    if (urlLeadId) {
      setSelectedLeadId(urlLeadId);
    } else if (!selectedLeadId && leadsQuery.data?.items.length) {
      setSelectedLeadId(leadsQuery.data.items[0].id);
    }
  }, [urlLeadId, leadsQuery.data, selectedLeadId]);

  useEffect(() => {
    setSelectedRunId(null);
    setSelectedStageName(null);
  }, [selectedLeadId]);

  const leadDetail = useApi(
    (signal) => (selectedLeadId ? api.lead(selectedLeadId, signal) : Promise.resolve(null)),
    [selectedLeadId],
  );
  const workflowsQuery = useApi(
    (signal) => (selectedLeadId ? api.workflows({ lead_id: selectedLeadId, page_size: 12 }, signal) : Promise.resolve(null)),
    [selectedLeadId],
  );

  useEffect(() => {
    if (!workflowsQuery.data) return;
    const items = workflowsQuery.data.items;
    if (items.length === 0) {
      setSelectedRunId(null);
      return;
    }
    if (selectedRunId === null || !items.some((item) => item.id === selectedRunId)) {
      setSelectedRunId(items[0].id);
    }
  }, [workflowsQuery.data, selectedRunId]);

  const runQuery = useApi(
    (signal) => (selectedRunId ? api.workflow(selectedRunId, signal) : Promise.resolve(null)),
    [selectedRunId],
  );
  const run: Workflow | null = runQuery.data;

  useEffect(() => {
    if (!run) return;
    setSelectedStageName((current) => {
      if (current && run.stages.some((stage) => stage.name === current)) return current;
      const failed = run.stages.find((stage) => stage.status === "failed");
      if (failed) return failed.name;
      const qualify = run.stages.find((stage) => stage.name === "qualify" && stage.status !== "pending");
      if (qualify) return qualify.name;
      const firstActive = run.stages.find((stage) => stage.status !== "pending");
      return firstActive?.name || run.stages[0]?.name || null;
    });
  }, [run]);

  const selectedLead = leadsQuery.data?.items.find((item) => item.id === selectedLeadId) || leadDetail.data;
  const selectedStage: Stage | undefined = useMemo(
    () => run?.stages.find((stage) => stage.name === selectedStageName),
    [run, selectedStageName],
  );

  const extraction = (selectedStage?.detail?.extracted_fields || {}) as Record<string, unknown>;
  const validationErrors = (selectedStage?.name === "validate" ? selectedStage.detail?.errors : undefined) as unknown[] | undefined;

  function chooseLead(id: string) {
    setSelectedLeadId(id);
    setSelectedStageName(null);
    setSelectedRunId(null);
    if (id) setSearchParams({ lead_id: id });
    else setSearchParams({});
  }

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={Sparkles}
        title="AI Qualification"
        subtitle="Inspect what the workflow actually did: Capture → Normalise → Deduplicate → Qualify → Validate → Score → Route → Act → Audit. The AI extracts facts; Python validates and scores."
        actions={
          <>
            <ActionButton onClick={() => { leadsQuery.reload(); workflowsQuery.reload(); runQuery.reload(); leadDetail.reload(); }} loading={leadsQuery.loading || runQuery.loading}>
              Refresh
            </ActionButton>
            {selectedLead && (
              <Link to={`/leads/${selectedLead.id}`} className="btn-secondary">
                Open lead detail <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            )}
          </>
        }
      />

      {run?.engine_mode && <FallbackBanner mode={run.engine_mode} label={run.engine_mode === "live" ? "Live provider output captured for this run." : "This run used the rule-based fallback extractor, not a live LLM."} />}

      {leadsQuery.error && !leadsQuery.data ? (
        <ErrorPanel message={leadsQuery.error.message} onRetry={leadsQuery.reload} />
      ) : leadsQuery.loading && !leadsQuery.data ? (
        <div className="glass-panel p-5"><LoadingPanel rows={6} /></div>
      ) : !leadsQuery.data || leadsQuery.data.items.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title="No leads to qualify yet"
          description="Capture an enquiry from the Lead Inbox simulator or load the synthetic demo scenarios. Every workflow run is inspectable here."
          action={<Link to="/leads" className="btn-primary">Open Lead Inbox</Link>}
        />
      ) : (
        <>
          <Panel className="!p-4">
            <div className="grid gap-3 md:grid-cols-12 md:items-end">
              <div className="md:col-span-5">
                <label className="field-label" htmlFor="qualification-lead">Lead</label>
                <select id="qualification-lead" className="input" value={selectedLeadId} onChange={(event) => chooseLead(event.target.value)}>
                  <option value="">Select a lead…</option>
                  {leadsQuery.data.items.map((lead) => (
                    <option key={lead.id} value={lead.id}>
                      {leadDisplayName(lead)} — {lead.classification || "unscored"} · {sourceLabel(lead.source)} · {lead.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-4">
                <label className="field-label" htmlFor="qualification-run">Workflow run</label>
                <select
                  id="qualification-run"
                  className="input"
                  value={selectedRunId ?? ""}
                  onChange={(event) => { setSelectedRunId(event.target.value ? Number(event.target.value) : null); setSelectedStageName(null); }}
                  disabled={!workflowsQuery.data || workflowsQuery.data.items.length === 0}
                >
                  {(workflowsQuery.data?.items || []).map((item) => (
                    <option key={item.id} value={item.id}>
                      Run #{item.id} — {titleCase(item.status)} · {formatDateTime(item.started_at)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap items-center gap-2 md:col-span-3 md:justify-end">
                {selectedLead && <ClassificationBadge value={selectedLead.classification} />}
                {selectedLead && <StatusBadge value={selectedLead.lead_status} label={selectedLead.lead_status_label} />}
                <SyntheticBadge show={selectedLead?.is_synthetic} />
              </div>
            </div>
          </Panel>

          {selectedLead && leadDetail.data && (
            <div className="grid gap-4 lg:grid-cols-3">
              <Panel className="lg:col-span-2" title="Source message" subtitle="Raw untrusted customer text used for extraction and guardrail checks." icon={MessageSquare}>
                <blockquote className="rounded-xl border border-white/[0.07] bg-black/25 px-4 py-3.5 text-sm leading-relaxed text-slate-200">
                  {leadDetail.data.original_message || "No message stored."}
                </blockquote>
                <p className="mt-2 text-[11px] text-slate-500">
                  Captured {formatDateTime(leadDetail.data.created_at)} from {sourceLabel(leadDetail.data.source)} · lead {leadDetail.data.id}
                </p>
              </Panel>
              <Panel title="Current decision" icon={BrainCircuit}>
                <dl className="grid grid-cols-2 gap-3">
                  <KeyValue label="Score">{leadDetail.data.score !== null ? `${leadDetail.data.score}/100` : "Not scored"}</KeyValue>
                  <KeyValue label="Confidence">{formatPct(leadDetail.data.score_confidence)}</KeyValue>
                  <KeyValue label="Routing">{titleCase(leadDetail.data.routing_action || "not routed")}</KeyValue>
                  <KeyValue label="Missing">{leadDetail.data.missing_fields.length ? leadDetail.data.missing_fields.map(titleCase).join(", ") : "None"}</KeyValue>
                </dl>
                {leadDetail.data.guardrail_flags.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {leadDetail.data.guardrail_flags.map((flag) => (
                      <span key={flag} className="badge border-violet-400/30 bg-violet-500/10 text-violet-200">{titleCase(flag.replace(/^sensitive:/, "").replace(/^prompt_injection:/, ""))}</span>
                    ))}
                  </div>
                )}
              </Panel>
            </div>
          )}

          {workflowsQuery.error ? (
            <ErrorPanel message={workflowsQuery.error.message} onRetry={workflowsQuery.reload} />
          ) : !workflowsQuery.data && workflowsQuery.loading ? (
            <div className="glass-panel p-5"><LoadingPanel rows={5} /></div>
          ) : !selectedLeadId ? (
            <EmptyState icon={Sparkles} title="Select a lead to inspect its workflow" />
          ) : workflowsQuery.data && workflowsQuery.data.items.length === 0 ? (
            <EmptyState icon={Sparkles} title="No workflow runs for this lead" description="Run Requalify from the lead detail page to create a new workflow run." />
          ) : runQuery.loading && !run ? (
            <div className="glass-panel p-5"><LoadingPanel rows={7} /></div>
          ) : runQuery.error && !run ? (
            <ErrorPanel message={runQuery.error.message} onRetry={runQuery.reload} />
          ) : run ? (
            <div className="grid gap-5 xl:grid-cols-12">
              <Panel className="xl:col-span-5" title={`Workflow run #${run.id}`} subtitle={`${sourceLabel(run.source)} · started ${formatDateTime(run.started_at)}`} icon={Sparkles}>
                <div className="mb-4 flex flex-wrap items-center gap-2">
                  <span className={`badge ${run.status === "completed" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : run.status === "failed" ? "border-rose-400/30 bg-rose-500/15 text-rose-200" : "border-violet-400/30 bg-violet-500/15 text-violet-200"}`}>
                    {titleCase(run.status)}
                  </span>
                  <span className={`badge ${run.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
                    {run.engine_mode === "live" ? "Live LLM" : "Deterministic fallback"}
                  </span>
                  <span className="mono text-slate-400">{run.model_name || "model unknown"}</span>
                  <span className="mono text-slate-500">prompt {run.prompt_version || "—"}</span>
                  <span className="text-xs text-slate-500">{formatMs(run.duration_ms)}</span>
                </div>
                {run.error && (
                  <div role="alert" className="mb-4 rounded-xl border border-rose-400/25 bg-rose-500/[0.07] p-3 text-xs leading-relaxed text-rose-100">
                    <span className="font-semibold">Recorded failure:</span> {run.error}
                  </div>
                )}
                <ol className="space-y-2" aria-label="Workflow stages">
                  {STAGE_ORDER.map((name, index) => {
                    const stage = run.stages.find((item) => item.name === name);
                    const status = stage?.status || "pending";
                    const Icon = stageIcon(status);
                    const active = selectedStageName === name;
                    return (
                      <li key={name}>
                        <button
                          type="button"
                          onClick={() => setSelectedStageName(name)}
                          className={`flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition ${
                            active ? "border-violet-400/40 bg-violet-500/[0.1]" : "border-white/[0.06] bg-white/[0.02] hover:border-white/15"
                          }`}
                          aria-pressed={active}
                        >
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-black/20 text-[11px] font-semibold text-slate-400">
                            {index + 1}
                          </span>
                          <Icon className={`h-4 w-4 shrink-0 ${status === "running" ? "animate-spin" : ""}`} aria-hidden="true" />
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-medium text-slate-100">{titleCase(name)}</span>
                            <span className="block text-[11px] text-slate-500">
                              {status === "skipped" ? `Skipped · ${stage?.detail?.reason || "earlier outcome"}` : status === "pending" ? "Not executed" : `${titleCase(status)}${stage?.duration_ms !== null && stage?.duration_ms !== undefined ? ` · ${formatMs(stage.duration_ms)}` : ""}`}
                            </span>
                          </span>
                          <span className={`badge shrink-0 ${stageTone(status)}`}>{status}</span>
                        </button>
                      </li>
                    );
                  })}
                </ol>
              </Panel>

              <div className="space-y-5 xl:col-span-7">
                <Panel
                  title={selectedStage ? `${titleCase(selectedStage.name)} stage` : "Stage detail"}
                  subtitle="Real execution data from the stored workflow run. No demo values are injected."
                  icon={FileJson}
                  action={selectedStage && <span className={`badge ${stageTone(selectedStage.status)}`}>{selectedStage.status}</span>}
                >
                  {!selectedStage ? (
                    <EmptyState icon={FileJson} title="Select a stage to inspect its execution detail" />
                  ) : (
                    <>
                      {selectedStage.name === "qualify" && (
                        <div className="mb-4">
                          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                            {[
                              ["Engine mode", selectedStage.detail.engine_mode],
                              ["Model", selectedStage.detail.model_name],
                              ["Prompt version", selectedStage.detail.prompt_version],
                              ["Attempts", selectedStage.detail.attempts],
                              ["Stage latency", selectedStage.detail.latency_ms !== undefined ? formatMs(Number(selectedStage.detail.latency_ms)) : null],
                              ["Estimated cost", selectedStage.detail.estimated_cost],
                              ["Fallback reason", selectedStage.detail.fallback_reason || "Not in fallback"],
                            ].map(([label, value]) => (
                              <div key={String(label)} className="rounded-lg border border-white/[0.06] bg-black/20 p-2.5">
                                <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
                                <p className="mt-0.5 break-words text-xs text-slate-200">{value === null || value === undefined || value === "" ? "—" : String(value)}</p>
                              </div>
                            ))}
                          </div>
                          <h3 className="mt-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Structured extraction output (Pydantic-validated)</h3>
                          {Object.keys(extraction).length === 0 ? (
                            <p className="mt-2 text-sm text-slate-400">No extraction fields stored for this stage. Check the failure detail below.</p>
                          ) : (
                            <dl className="mt-2 grid gap-x-5 gap-y-3 sm:grid-cols-2">
                              {Object.entries(extraction).map(([key, value]) => (
                                <div key={key} className="border-b border-white/[0.05] pb-2">
                                  <dt className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">{titleCase(key)}</dt>
                                  <dd className={`mt-0.5 break-words text-sm ${value === null || value === undefined ? "text-slate-500" : "text-slate-200"}`}>{formatDetailValue(value)}</dd>
                                </div>
                              ))}
                            </dl>
                          )}
                        </div>
                      )}

                      {selectedStage.name === "validate" && (
                        <div className="mb-4 grid gap-3 sm:grid-cols-2">
                          <div className="rounded-xl border border-white/[0.07] bg-white/[0.025] p-3">
                            <p className="text-[10px] uppercase tracking-wider text-slate-500">Checks</p>
                            <ul className="mt-1.5 space-y-1 text-xs text-slate-300">
                              {(selectedStage.detail.checks || []).map((check: string) => (
                                <li key={check} className="mono">{check}</li>
                              ))}
                            </ul>
                          </div>
                          <div className="rounded-xl border border-white/[0.07] bg-white/[0.025] p-3">
                            <p className="text-[10px] uppercase tracking-wider text-slate-500">Validation result</p>
                            <p className="mt-1.5 text-xs text-slate-300">
                              Valid: <span className={selectedStage.detail.valid ? "text-emerald-300" : "text-rose-300"}>{selectedStage.detail.valid ? "Yes" : "No"}</span>
                            </p>
                            <p className="mt-1 text-xs text-slate-400">
                              Missing fields: {(selectedStage.detail.missing_fields || []).length ? selectedStage.detail.missing_fields.join(", ") : "none"}
                            </p>
                            {validationErrors && validationErrors.length > 0 && (
                              <p className="mt-2 text-xs text-rose-200">Errors: {validationErrors.map(String).join("; ")}</p>
                            )}
                          </div>
                        </div>
                      )}

                      {selectedStage.name === "score" && selectedStage.detail.signals && (
                        <div className="mb-4">
                          <div className="flex flex-wrap items-center gap-2">
                            <ClassificationBadge value={selectedStage.detail.classification} />
                            <span className="text-sm font-semibold text-white">{selectedStage.detail.score}/100</span>
                            <span className="text-xs text-slate-400">confidence {formatPct(selectedStage.detail.confidence)}</span>
                          </div>
                          <div className="mt-3 grid gap-2 sm:grid-cols-5">
                            {Object.entries(selectedStage.detail.signals as Record<string, number>).map(([signal, points]) => (
                              <div key={signal} className="rounded-lg border border-white/[0.06] bg-black/20 p-2.5 text-center">
                                <p className="text-[10px] uppercase tracking-wider text-slate-500">{signal}</p>
                                <p className="mt-1 text-lg font-semibold text-white">{points}</p>
                              </div>
                            ))}
                          </div>
                          <p className="mt-2 text-[11px] text-slate-500">Deterministic rubric weights: need 20, budget 25, timeline 20, authority 15, intent 20. Sum must equal the score.</p>
                        </div>
                      )}

                      {selectedStage.name === "route" && selectedStage.detail.action && (
                        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-white/[0.07] bg-white/[0.025] p-3 text-sm">
                          <OutcomeBadge outcome={selectedStage.detail.action} />
                          <span className="text-slate-300">target status {titleCase(selectedStage.detail.target_status)}</span>
                          <span className="text-xs text-slate-500">human review: {selectedStage.detail.requires_human_review ? "yes" : "no"}</span>
                          {selectedStage.detail.review_reason && <span className="text-xs text-amber-200">reason: {selectedStage.detail.review_reason}</span>}
                          <p className="w-full text-xs leading-relaxed text-slate-400">{selectedStage.detail.explanation}</p>
                        </div>
                      )}

                      {selectedStage.name === "capture" && selectedStage.detail.lead_id && (
                        <div className="mb-4 grid gap-3 sm:grid-cols-2">
                          <KeyValue label="Lead ID" mono>{selectedStage.detail.lead_id}</KeyValue>
                          <KeyValue label="Source">{sourceLabel(selectedStage.detail.source)}</KeyValue>
                          <KeyValue label="External identity" mono>{selectedStage.detail.external_id || "Not provided"}</KeyValue>
                          <KeyValue label="Synthetic demo">{selectedStage.detail.synthetic ? "Yes" : "No"}</KeyValue>
                        </div>
                      )}

                      {selectedStage.name === "deduplicate" && (
                        <div className="mb-4 grid gap-3 sm:grid-cols-2">
                          <KeyValue label="Duplicate found">{selectedStage.detail.duplicate ? "Yes" : "No"}</KeyValue>
                          <KeyValue label="Method">{selectedStage.detail.method || "—"}</KeyValue>
                          <KeyValue label="Match score">{selectedStage.detail.match_score ?? "—"}</KeyValue>
                          <KeyValue label="Merged">{selectedStage.detail.merged || "—"}</KeyValue>
                          {Array.isArray(selectedStage.detail.candidates) && selectedStage.detail.candidates.length > 0 && (
                            <div className="sm:col-span-2">
                              <p className="text-[10px] uppercase tracking-wider text-slate-500">Weak candidates for manual review only (never auto-merged)</p>
                              <ul className="mt-1.5 space-y-1 text-xs text-slate-300">
                                {selectedStage.detail.candidates.map((candidate: any) => (
                                  <li key={candidate.lead_id} className="mono">
                                    {candidate.lead_id.slice(0, 8)} · score {candidate.score} · {JSON.stringify(candidate.evidence)}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      )}

                      {selectedStage.name === "act" && Object.keys(selectedStage.detail).length > 0 && (
                        <div className="mb-4 grid gap-3 sm:grid-cols-2">
                          <KeyValue label="Action">{titleCase(selectedStage.detail.action || "—")}</KeyValue>
                          <KeyValue label="Sent">{selectedStage.detail.sent ? "Yes (simulated)" : "No"}</KeyValue>
                          <KeyValue label="Delivery status">{titleCase(selectedStage.detail.delivery_status || "—")}</KeyValue>
                          <KeyValue label="Conversation ID">{selectedStage.detail.conversation_id ?? "—"}</KeyValue>
                          {selectedStage.detail.reason && <KeyValue label="Reason">{titleCase(selectedStage.detail.reason)}</KeyValue>}
                          {selectedStage.detail.review_reason && <KeyValue label="Review reason">{titleCase(selectedStage.detail.review_reason)}</KeyValue>}
                        </div>
                      )}

                      {selectedStage.name === "normalise" && (
                        <div className="mb-4 grid gap-3 sm:grid-cols-2">
                          <KeyValue label="Payload hash" mono>{selectedStage.detail.payload_hash || "—"}</KeyValue>
                          <KeyValue label="Idempotency key" mono>{selectedStage.detail.idempotency_key || "—"}</KeyValue>
                          <KeyValue label="Rules">{(selectedStage.detail.rules || "—").toString()}</KeyValue>
                        </div>
                      )}

                      {selectedStage.name === "audit" && (
                        <div className="mb-4">
                          <KeyValue label="Audit outcome">{titleCase(selectedStage.detail.outcome || "—")}</KeyValue>
                        </div>
                      )}

                      {selectedStage.status === "failed" && (
                        <div role="alert" className="mb-4 rounded-xl border border-rose-400/25 bg-rose-500/[0.07] p-3 text-sm text-rose-100">
                          <p className="font-semibold">{titleCase(selectedStage.detail.error_type || "stage failure")}</p>
                          <p className="mt-1 text-xs leading-relaxed">{selectedStage.detail.error || "No error message recorded."}</p>
                          {selectedStage.detail.attempts !== undefined && (
                            <p className="mt-1 text-xs text-rose-100/75">Attempts: {selectedStage.detail.attempts}. The lead is preserved and handed to review / queued for bounded retry.</p>
                          )}
                        </div>
                      )}

                      <details className="mt-3">
                        <summary className="cursor-pointer text-xs text-slate-400 hover:text-slate-200">Show raw stage detail JSON</summary>
                        <pre className="mt-2 max-h-72 overflow-auto rounded-lg border border-white/[0.06] bg-black/35 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                          {JSON.stringify(selectedStage.detail, null, 2)}
                        </pre>
                      </details>
                    </>
                  )}
                </Panel>

                {run.output && Object.keys(run.output).length > 0 && (
                  <Panel title="Run output" subtitle="Stored summary of the workflow outcome." icon={FileJson}>
                    <div className="mb-3 flex flex-wrap items-center gap-2">
                      {run.output.outcome && <OutcomeBadge outcome={run.output.outcome} />}
                      {run.output.sent && <span className="badge border-emerald-400/30 bg-emerald-500/15 text-emerald-200">Simulated delivery recorded</span>}
                      {run.output.human_review && <span className="badge border-amber-400/30 bg-amber-500/15 text-amber-100">Human review</span>}
                    </div>
                    <pre className="max-h-64 overflow-auto rounded-lg border border-white/[0.06] bg-black/35 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                      {JSON.stringify(run.output, null, 2)}
                    </pre>
                  </Panel>
                )}
              </div>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
