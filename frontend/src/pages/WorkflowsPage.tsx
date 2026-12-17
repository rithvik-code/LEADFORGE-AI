import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Circle,
  Clock,
  FileJson,
  Filter,
  Loader2,
  RefreshCw,
  Workflow as WorkflowIcon,
  XCircle,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import {
  ActionButton,
  EmptyState,
  ErrorPanel,
  LoadingPanel,
  OutcomeBadge,
  PageHeader,
  Pagination,
  Panel,
  StatusBadge,
} from "../components/ui";
import type { Stage, Workflow } from "../types";
import { formatDateTime, formatMs, leadDisplayName, sourceLabel, titleCase } from "../utils/format";

const STAGE_ORDER = ["capture", "normalise", "deduplicate", "qualify", "validate", "score", "route", "act", "audit"];

function statusIcon(status: string) {
  if (status === "completed") return CheckCircle2;
  if (status === "failed") return XCircle;
  if (status === "running") return Loader2;
  if (status === "skipped") return Circle;
  return Clock;
}

function statusColor(status: string): string {
  if (status === "completed") return "text-emerald-300";
  if (status === "failed") return "text-rose-300";
  if (status === "running") return "text-violet-300";
  if (status === "skipped") return "text-slate-500";
  if (status === "pending") return "text-slate-500";
  return "text-amber-300";
}

function statusBadge(status: string): string {
  if (status === "completed") return "border-emerald-400/30 bg-emerald-500/15 text-emerald-200";
  if (status === "failed") return "border-rose-400/30 bg-rose-500/15 text-rose-200";
  if (status === "running") return "border-violet-400/30 bg-violet-500/15 text-violet-200";
  if (status === "skipped") return "border-slate-500/30 bg-slate-500/10 text-slate-400";
  return "border-white/10 bg-white/[0.03] text-slate-400";
}

export function WorkflowsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const leadIdFilter = searchParams.get("lead_id") || "";
  const [status, setStatus] = useState("");
  const [source, setSource] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(15);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);

  const workflowsQuery = useApi(
    (signal) =>
      api.workflows(
        {
          status: status || undefined,
          source: source || undefined,
          lead_id: leadIdFilter || undefined,
          page,
          page_size: pageSize,
        },
        signal,
      ),
    [status, source, leadIdFilter, page, pageSize],
  );

  const items: Workflow[] = workflowsQuery.data?.items || [];

  useEffect(() => {
    if (items.length === 0) {
      setSelectedRunId(null);
      return;
    }
    if (selectedRunId === null || !items.some((item) => item.id === selectedRunId)) {
      setSelectedRunId(items[0].id);
    }
  }, [items, selectedRunId]);

  const runQuery = useApi(
    (signal) => (selectedRunId ? api.workflow(selectedRunId, signal) : Promise.resolve(null)),
    [selectedRunId],
  );
  const run: Workflow | null = runQuery.data;

  function clearLeadFilter() {
    setSearchParams({});
    setPage(1);
    setSelectedRunId(null);
  }

  function clearFilters() {
    setStatus("");
    setSource("");
    setPage(1);
    setSelectedRunId(null);
    if (leadIdFilter) setSearchParams({});
  }

  const hasFilters = Boolean(status || source || leadIdFilter);

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={WorkflowIcon}
        title="Workflow Monitor"
        subtitle="Every lead runs through one inspectable pipeline. See which stages completed, failed, were skipped or retried, and open the stored execution detail for any run."
        actions={
          <>
            <ActionButton onClick={() => { workflowsQuery.reload(); runQuery.reload(); }} loading={workflowsQuery.loading || runQuery.loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
            </ActionButton>
            {run?.lead_id && (
              <Link to={`/qualification?lead_id=${run.lead_id}`} className="btn-secondary">
                Open in AI Qualification <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            )}
          </>
        }
      />

      {workflowsQuery.error && !workflowsQuery.data ? (
        <ErrorPanel message={workflowsQuery.error.message} onRetry={workflowsQuery.reload} />
      ) : workflowsQuery.loading && !workflowsQuery.data ? (
        <div className="glass-panel p-5"><LoadingPanel rows={7} /></div>
      ) : workflowsQuery.data ? (
        <>
          <Panel
            title="Stage health across matching runs"
            subtitle={`Aggregated from the latest ${Math.min(200, workflowsQuery.data.total)} run${workflowsQuery.data.total === 1 ? "" : "s"} matching the current filters.`}
            icon={WorkflowIcon}
          >
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {workflowsQuery.data.stage_overview.map((stage) => {
                const completed = stage.counts.completed || 0;
                const failed = stage.counts.failed || 0;
                const running = stage.counts.running || 0;
                const skipped = stage.counts.skipped || 0;
                const pending = stage.counts.pending || 0;
                const total = stage.total || 0;
                const donePct = total > 0 ? (completed / total) * 100 : 0;
                return (
                  <div key={stage.name} className="rounded-xl border border-white/[0.07] bg-white/[0.025] p-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-slate-100">{stage.label}</p>
                      <span className="text-[11px] text-slate-500">
                        {completed}/{total} completed
                      </span>
                    </div>
                    <div className="mt-2.5 flex h-2 overflow-hidden rounded-full bg-white/[0.06]">
                      <span className="bg-emerald-400" style={{ width: `${donePct}%` }} title={`${completed} completed`} />
                      <span className="bg-rose-400" style={{ width: `${total > 0 ? (failed / total) * 100 : 0}%` }} title={`${failed} failed`} />
                      <span className="bg-violet-400" style={{ width: `${total > 0 ? (running / total) * 100 : 0}%` }} title={`${running} running`} />
                      <span className="bg-slate-600" style={{ width: `${total > 0 ? (skipped / total) * 100 : 0}%` }} title={`${skipped} skipped`} />
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-400">
                      <span className="text-emerald-300">Completed {completed}</span>
                      <span className="text-rose-300">Failed {failed}</span>
                      <span className="text-violet-300">Running {running}</span>
                      <span className="text-slate-400">Waiting {pending}</span>
                      <span className="text-slate-500">Skipped {skipped}</span>
                      <span className="text-cyan-300">Retried {stage.counts.retried || 0}</span>
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
              Stage order: Capture → Normalise → Deduplicate → Qualify → Validate → Score → Route → Act → Audit. Failed stages skip later stages safely; duplicate webhooks create no new run.
            </p>
          </Panel>

          {leadIdFilter && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-violet-400/25 bg-violet-500/[0.07] px-4 py-2.5 text-xs text-violet-100">
              <span>Showing workflow runs for lead <span className="mono">{leadIdFilter}</span></span>
              <button type="button" className="btn-ghost px-2 py-1 text-xs" onClick={clearLeadFilter}>Show all leads</button>
            </div>
          )}

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-7"
              title="Runs"
              subtitle="Select a run to inspect its real stage output. Filters use workflow status and capture source."
              icon={Filter}
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <label className="sr-only" htmlFor="wf-status">Workflow status</label>
                  <select id="wf-status" className="input w-auto py-1.5 text-xs" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
                    <option value="">All statuses</option>
                    <option value="completed">Completed</option>
                    <option value="failed">Failed</option>
                    <option value="running">Running</option>
                  </select>
                  <label className="sr-only" htmlFor="wf-source">Source</label>
                  <select id="wf-source" className="input w-auto py-1.5 text-xs" value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }}>
                    <option value="">All sources</option>
                    <option value="website">Website</option>
                    <option value="instagram">Instagram</option>
                  </select>
                  {hasFilters && (
                    <button type="button" className="btn-ghost px-2 py-1.5 text-xs" onClick={clearFilters}>Clear</button>
                  )}
                </div>
              }
            >
              {items.length === 0 ? (
                <EmptyState
                  icon={WorkflowIcon}
                  title={hasFilters ? "No workflow runs match these filters" : "No workflow runs yet"}
                  description={hasFilters ? "Clear or change the filters to inspect other workflow runs." : "Capture a lead from the Lead Inbox simulator. Every processed webhook creates one inspectable run."}
                  action={hasFilters ? <button type="button" className="btn-secondary" onClick={clearFilters}>Clear filters</button> : <Link to="/leads" className="btn-primary">Open Lead Inbox</Link>}
                />
              ) : (
                <>
                  <div className="table-shell">
                    <table className="data-table min-w-[760px]">
                      <thead>
                        <tr>
                          <th>Run</th>
                          <th>Source</th>
                          <th>Status</th>
                          <th>Outcome</th>
                          <th>Engine</th>
                          <th>Started</th>
                          <th className="text-right">Duration</th>
                        </tr>
                      </thead>
                      <tbody>
                        {items.map((item) => (
                          <tr
                            key={item.id}
                            onClick={() => setSelectedRunId(item.id)}
                            className={`cursor-pointer ${selectedRunId === item.id ? "bg-violet-500/[0.08]" : ""}`}
                          >
                            <td>
                              <span className="font-semibold text-white">#{item.id}</span>
                              <span className="mt-0.5 block text-[11px] text-slate-500">
                                {item.lead_id ? <Link to={`/leads/${item.lead_id}`} className="hover:text-violet-200" onClick={(event) => event.stopPropagation()}>lead {item.lead_id.slice(0, 8)}</Link> : "no lead"}
                              </span>
                            </td>
                            <td className="whitespace-nowrap text-xs text-slate-400">{sourceLabel(item.source)}</td>
                            <td>
                              <span className={`badge ${item.status === "completed" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : item.status === "failed" ? "border-rose-400/30 bg-rose-500/15 text-rose-200" : "border-violet-400/30 bg-violet-500/15 text-violet-200"}`}>
                                {item.status}
                              </span>
                            </td>
                            <td>{item.output?.outcome ? <OutcomeBadge outcome={item.output.outcome} /> : <span className="text-xs text-slate-500">—</span>}</td>
                            <td>
                              <span className={`badge ${item.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
                                {item.engine_mode === "live" ? "live" : "fallback"}
                              </span>
                            </td>
                            <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(item.started_at)}</td>
                            <td className="text-right whitespace-nowrap text-xs text-slate-400">{formatMs(item.duration_ms)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination
                    page={workflowsQuery.data.page}
                    pages={workflowsQuery.data.pages}
                    total={workflowsQuery.data.total}
                    pageSize={pageSize}
                    onPage={setPage}
                    onPageSize={(size) => { setPageSize(size); setPage(1); }}
                  />
                </>
              )}
            </Panel>

            <div className="space-y-5 xl:col-span-5">
              {!selectedRunId ? (
                <Panel>
                  <EmptyState icon={FileJson} title="Select a workflow run" description="Choose a run in the table to inspect each stage's real execution detail, failures and retries." />
                </Panel>
              ) : runQuery.error && !run ? (
                <ErrorPanel message={runQuery.error.message} onRetry={runQuery.reload} />
              ) : runQuery.loading && !run ? (
                <div className="glass-panel p-5"><LoadingPanel rows={7} /></div>
              ) : run ? (
                <Panel
                  title={`Run #${run.id}`}
                  subtitle={`${sourceLabel(run.source)} · ${formatDateTime(run.started_at)} · ${run.model_name || "model unknown"}`}
                  icon={FileJson}
                  action={<span className={`badge ${statusBadge(run.status)}`}>{run.status}</span>}
                >
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    {run.output?.outcome && <OutcomeBadge outcome={run.output.outcome} />}
                    <span className={`badge ${run.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
                      {run.engine_mode === "live" ? "Live LLM" : "Deterministic fallback"}
                    </span>
                    <span className="mono text-slate-400">prompt {run.prompt_version || "—"}</span>
                    <span className="text-xs text-slate-500">{formatMs(run.duration_ms)}</span>
                    {run.lead_id && (
                      <Link to={`/leads/${run.lead_id}`} className="btn-ghost ml-auto px-2 py-1 text-xs">
                        Open lead <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    )}
                  </div>
                  {run.error && (
                    <div role="alert" className="mb-3 rounded-xl border border-rose-400/25 bg-rose-500/[0.07] p-3 text-xs leading-relaxed text-rose-100">
                      <span className="font-semibold">Failure:</span> {run.error}
                    </div>
                  )}
                  {run.lead_id && run.status === "failed" && (
                    <p className="mb-3 text-xs leading-relaxed text-amber-100/85">
                      The lead was preserved and handed to human review or queued in{" "}
                      <Link to="/system" className="underline underline-offset-2 hover:text-white">System Health</Link>{" "}
                      for bounded manual retry. A retry reuses the saved lead and never recreates it.
                    </p>
                  )}
                  <div className="space-y-1.5">
                    {STAGE_ORDER.map((name, index) => {
                      const stage: Stage | undefined = run.stages.find((item) => item.name === name);
                      const stageStatus = stage?.status || "pending";
                      const Icon = statusIcon(stageStatus);
                      const hasDetail = stage && stage.detail && Object.keys(stage.detail).length > 0;
                      return (
                        <details key={name} className="group rounded-xl border border-white/[0.06] bg-white/[0.02]" open={stageStatus === "failed"}>
                          <summary className="flex cursor-pointer list-none items-center gap-2.5 px-3 py-2.5 text-xs">
                            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-white/10 bg-black/20 text-[10px] font-semibold text-slate-400">{index + 1}</span>
                            <Icon className={`h-4 w-4 shrink-0 ${statusColor(stageStatus)} ${stageStatus === "running" ? "animate-spin" : ""}`} aria-hidden="true" />
                            <span className="font-medium text-slate-200">{titleCase(name)}</span>
                            <span className={`badge ml-auto ${statusBadge(stageStatus)}`}>{stageStatus}</span>
                            <span className="w-16 text-right text-[11px] text-slate-500">{stage?.duration_ms !== null && stage?.duration_ms !== undefined ? formatMs(stage.duration_ms) : "—"}</span>
                          </summary>
                          <div className="border-t border-white/[0.06] px-3 py-2.5">
                            {stageStatus === "failed" && stage?.detail?.error && (
                              <p className="mb-2 text-xs leading-relaxed text-rose-200">
                                {stage.detail.error_type ? `${titleCase(stage.detail.error_type)}: ` : ""}{String(stage.detail.error)}
                              </p>
                            )}
                            {hasDetail ? (
                              <pre className="max-h-56 overflow-auto rounded-lg border border-white/[0.06] bg-black/35 p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">
                                {JSON.stringify(stage?.detail, null, 2)}
                              </pre>
                            ) : (
                              <p className="text-[11px] text-slate-500">No stage detail stored ({titleCase(stageStatus)}).</p>
                            )}
                          </div>
                        </details>
                      );
                    })}
                  </div>
                  <details className="mt-3 rounded-xl border border-white/[0.06] bg-white/[0.02]">
                    <summary className="cursor-pointer px-3 py-2.5 text-xs text-slate-400 hover:text-slate-200">Show full run JSON</summary>
                    <pre className="max-h-64 overflow-auto border-t border-white/[0.06] p-3 font-mono text-[10px] leading-relaxed text-slate-400">
                      {JSON.stringify(run, null, 2)}
                    </pre>
                  </details>
                </Panel>
              ) : null}

              <Panel title="Stage legend" subtitle="What each state means." icon={WorkflowIcon}>
                <ul className="space-y-2 text-xs leading-relaxed text-slate-400">
                  <li className="flex items-center gap-2"><CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" aria-hidden="true" /><span><span className="text-slate-200">Completed</span> — stage finished and recorded its detail.</span></li>
                  <li className="flex items-center gap-2"><Loader2 className="h-3.5 w-3.5 text-violet-300" aria-hidden="true" /><span><span className="text-slate-200">Running</span> — stage is in progress.</span></li>
                  <li className="flex items-center gap-2"><XCircle className="h-3.5 w-3.5 text-rose-300" aria-hidden="true" /><span><span className="text-slate-200">Failed</span> — error recorded in error queue; later stages are skipped.</span></li>
                  <li className="flex items-center gap-2"><Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" /><span><span className="text-slate-200">Waiting</span> — not executed yet (e.g. retry pending).</span></li>
                  <li className="flex items-center gap-2"><Circle className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" /><span><span className="text-slate-200">Skipped</span> — intentionally not run (duplicate linked, or an earlier failure).</span></li>
                  <li className="flex items-center gap-2"><RefreshCw className="h-3.5 w-3.5 text-cyan-300" aria-hidden="true" /><span><span className="text-slate-200">Retried</span> — a bounded manual retry re-ran this stage on the same run.</span></li>
                </ul>
              </Panel>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
