import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Database,
  HeartPulse,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import {
  ActionButton,
  EmptyState,
  ErrorPanel,
  FallbackBanner,
  KeyValue,
  LoadingPanel,
  PageHeader,
  Panel,
  StatCard,
} from "../components/ui";
import type { ErrorItem } from "../types";
import { formatDateTime, formatMs, formatNumber, friendlyError, titleCase } from "../utils/format";

function statusTone(value: string | undefined): "ok" | "warn" | "bad" {
  const normalized = (value || "").toLowerCase();
  if (["ok", "healthy", "up", "connected"].includes(normalized)) return "ok";
  if (["degraded", "warning", "configured_missing", "unconfigured"].includes(normalized)) return "warn";
  return "bad";
}

function ErrorRow({
  item,
  maxRetries,
  retrying,
  onRetry,
}: {
  item: ErrorItem;
  maxRetries: number;
  retrying: boolean;
  onRetry: (item: ErrorItem) => void;
}) {
  const canRetry = item.status !== "resolved" && item.status !== "abandoned";
  return (
    <tr>
      <td className="align-top">
        <span className="font-semibold text-slate-100">#{item.id}</span>
        <span className="mt-0.5 block text-[11px] text-slate-500">{formatDateTime(item.created_at)}</span>
      </td>
      <td className="align-top">
        <span className="badge border-white/10 bg-white/[0.04] text-slate-300">{titleCase(item.stage)}</span>
        <span className="mono mt-1 block text-[11px] text-rose-200">{item.error_type}</span>
      </td>
      <td className="max-w-[360px] align-top">
        <p className="break-words text-xs leading-relaxed text-slate-300">{item.error_message}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
          <span>Retries {item.retry_count}/{maxRetries}</span>
          {item.lead_id && (
            <Link to={`/leads/${item.lead_id}`} className="text-violet-300 hover:underline">
              lead {item.lead_id.slice(0, 8)}
            </Link>
          )}
          {item.run_id && (
            <Link to="/workflows" className="text-slate-400 hover:text-violet-200">
              run #{item.run_id}
            </Link>
          )}
        </div>
      </td>
      <td className="align-top">
        <span
          className={`badge ${
            item.status === "open"
              ? "border-rose-400/30 bg-rose-500/15 text-rose-200"
              : item.status === "resolved"
                ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"
                : item.status === "abandoned"
                  ? "border-slate-500/30 bg-slate-500/10 text-slate-400"
                  : "border-amber-400/30 bg-amber-500/15 text-amber-100"
          }`}
        >
          {titleCase(item.status)}
        </span>
        {item.resolved_at && <span className="mt-1 block text-[11px] text-slate-500">{formatDateTime(item.resolved_at)}</span>}
      </td>
      <td className="text-right align-top">
        {canRetry ? (
          <ActionButton
            className="px-2.5 py-1.5 text-xs"
            onClick={() => onRetry(item)}
            loading={retrying}
            title="Retry the saved lead/run without creating a new lead or message"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
          </ActionButton>
        ) : (
          <span className="text-[11px] text-slate-500">{item.status === "resolved" ? "Resolved" : "Manual only"}</span>
        )}
      </td>
    </tr>
  );
}

export function SystemPage() {
  const toast = useToast();
  const [errorFilter, setErrorFilter] = useState("open");
  const [retryingId, setRetryingId] = useState<number | null>(null);

  const healthQuery = useApi((signal) => api.health(signal), []);
  const errorsQuery = useApi(
    (signal) => api.errors({ status: errorFilter === "all" ? undefined : errorFilter, limit: 100 }, signal),
    [errorFilter],
  );
  const configQuery = useApi((signal) => api.config(signal), []);

  const health = healthQuery.data;
  const config = configQuery.data || health?.config;

  async function retry(item: ErrorItem) {
    setRetryingId(item.id);
    try {
      const result = await api.retryError(item.id);
      if (result.retried) {
        toast.success(`Retry completed for error #${item.id}. Outcome: ${(result.outcome || "completed").replace(/_/g, " ")}.`);
      } else {
        toast.info(result.message || "This error is already resolved.");
      }
    } catch (error) {
      toast.error(friendlyError(error));
    } finally {
      setRetryingId(null);
      healthQuery.reload();
      errorsQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    }
  }

  const maxRetries = config?.max_error_retries ?? 3;
  const overallTone = health ? statusTone(health.status) : "warn";

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={HeartPulse}
        title="System Health"
        subtitle="Live backend, database, LLM provider, error queue and workflow latency. Secrets are read on the server and never returned."
        actions={
          <ActionButton onClick={() => { healthQuery.reload(); errorsQuery.reload(); configQuery.reload(); }} loading={healthQuery.loading || errorsQuery.loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh health
          </ActionButton>
        }
      />

      {healthQuery.error && !health ? (
        <ErrorPanel message={healthQuery.error.message} onRetry={healthQuery.reload} title="Cannot reach system health endpoint" />
      ) : healthQuery.loading && !health ? (
        <div className="glass-panel p-5"><LoadingPanel rows={7} /></div>
      ) : health ? (
        <>
          <div
            className={`flex flex-col gap-3 rounded-2xl border p-4 sm:flex-row sm:items-center sm:justify-between ${
              overallTone === "ok"
                ? "border-emerald-400/25 bg-emerald-500/[0.06]"
                : overallTone === "warn"
                  ? "border-amber-400/25 bg-amber-500/[0.06]"
                  : "border-rose-400/25 bg-rose-500/[0.06]"
            }`}
          >
            <div className="flex items-start gap-3">
              {overallTone === "ok" ? (
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" aria-hidden="true" />
              ) : (
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" aria-hidden="true" />
              )}
              <div>
                <p className="text-sm font-semibold text-white">
                  Overall platform status: <span className="capitalize">{health.status === "healthy" ? "Healthy" : titleCase(health.status)}</span>
                </p>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">
                  Environment <span className="text-slate-200">{String(health.backend?.environment ?? "—")}</span> · database{" "}
                  <span className="text-slate-200">{String(health.database?.backend ?? "—")}</span> · LLM mode{" "}
                  <span className="text-slate-200">{String(health.llm?.mode ?? "—")}</span>.
                  {health.llm?.warning ? ` ${health.llm.warning}` : ""}
                </p>
              </div>
            </div>
            <span className="self-start text-[11px] text-slate-500">Health is computed per request from live checks.</span>
          </div>

          {health.llm && <FallbackBanner mode={health.llm.mode} label={health.llm.fallback_label || health.llm.warning || undefined} />}

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <StatCard label="Backend" value={titleCase(String(health.backend?.status ?? "unknown"))} hint={`Environment: ${String(health.backend?.environment ?? "—")}`} icon={Server} accent={statusTone(String(health.backend?.status)) === "ok" ? "emerald" : "amber"} />
            <StatCard label="Database" value={titleCase(String(health.database?.status ?? "unknown"))} hint={`Backend: ${String(health.database?.backend ?? "—")}`} icon={Database} accent={statusTone(String(health.database?.status)) === "ok" ? "cyan" : "rose"} />
            <StatCard label="LLM provider" value={health.llm?.live_configured ? "Live configured" : "Fallback"} hint={`${String(health.llm?.provider ?? "—")} · ${String(health.llm?.model ?? "—")}`} icon={Sparkles} accent={health.llm?.live_configured ? "emerald" : "amber"} />
            <StatCard label="Open errors" value={health.errors?.open_errors ?? 0} hint={`${health.errors?.total_errors ?? 0} total · ${health.errors?.failed_workflows ?? 0} failed workflow runs`} icon={AlertTriangle} accent={(health.errors?.open_errors ?? 0) > 0 ? "rose" : "emerald"} />
            <StatCard label="Workflow latency" value={formatMs(health.workflow_latency?.average_ms)} hint={`p95 ${formatMs(health.workflow_latency?.p95_ms)} across ${health.workflow_latency?.sample_size ?? 0} completed runs`} icon={Clock} accent="violet" />
          </div>

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel className="xl:col-span-5" title="LLM & reliability configuration" subtitle="Effective non-secret configuration used by the backend." icon={Sparkles}>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3.5">
                <KeyValue label="Provider">{titleCase(String(health.llm?.provider ?? "—"))}</KeyValue>
                <KeyValue label="Model" mono>{String(health.llm?.model ?? "—")}</KeyValue>
                <KeyValue label="Mode">{health.llm?.live_configured ? "Live OpenAI-compatible" : "Deterministic fallback (not an LLM)"}</KeyValue>
                <KeyValue label="API key configured">{health.llm?.live_configured ? "Yes (value never exposed)" : "No"}</KeyValue>
                <KeyValue label="Timeout">{String(health.llm?.timeout_seconds ?? "—")} s</KeyValue>
                <KeyValue label="LLM max retries">{String(health.llm?.max_retries ?? "—")}</KeyValue>
                <KeyValue label="Pricing configured">{health.llm?.pricing_configured ? "Yes" : "No — cost reported as unavailable"}</KeyValue>
                <KeyValue label="Langfuse observability">{config?.langfuse_configured ? "Configured" : "Not configured"}</KeyValue>
              </dl>
              <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-[11px] leading-relaxed text-slate-400">
                Fallbacks are labelled in every response. When <span className="mono text-slate-300">LLM_API_KEY</span> is set with a non-deterministic provider, the real OpenAI-compatible model is invoked with timeouts, bounded retries, token usage and cost tracking. Credentials live only in backend environment variables.
              </div>
            </Panel>

            <Panel className="xl:col-span-4" title="Error queue & retries" subtitle="Bounded manual retry for qualification and delivery failures." icon={RotateCcw}>
              <dl className="grid grid-cols-2 gap-3">
                <div className="glass-panel-soft p-3">
                  <dt className="text-[10px] uppercase tracking-wider text-slate-500">Open errors</dt>
                  <dd className={`mt-1 text-2xl font-semibold ${(health.errors?.open_errors ?? 0) > 0 ? "text-rose-300" : "text-white"}`}>{formatNumber(health.errors?.open_errors ?? 0)}</dd>
                </div>
                <div className="glass-panel-soft p-3">
                  <dt className="text-[10px] uppercase tracking-wider text-slate-500">Failed workflows</dt>
                  <dd className="mt-1 text-2xl font-semibold text-white">{formatNumber(health.errors?.failed_workflows ?? 0)}</dd>
                </div>
                <div className="glass-panel-soft p-3">
                  <dt className="text-[10px] uppercase tracking-wider text-slate-500">Total errors</dt>
                  <dd className="mt-1 text-2xl font-semibold text-white">{formatNumber(health.errors?.total_errors ?? 0)}</dd>
                </div>
                <div className="glass-panel-soft p-3">
                  <dt className="text-[10px] uppercase tracking-wider text-slate-500">Total retries</dt>
                  <dd className="mt-1 text-2xl font-semibold text-white">{formatNumber(health.errors?.total_retries ?? 0)}</dd>
                </div>
              </dl>
              <p className="mt-3 text-xs leading-relaxed text-slate-400">
                Each error can be retried at most <span className="font-semibold text-slate-200">{maxRetries}</span> times
                (configured by <span className="mono">MAX_ERROR_RETRIES</span>). A successful retry reuses the saved lead and
                failed message; it never recreates the lead or sends a second message. Exhausted errors become{" "}
                <span className="text-slate-300">abandoned</span> for manual handling.
              </p>
            </Panel>

            <Panel className="xl:col-span-3" title="Safety posture" subtitle="Runtime guarantees observed in this environment." icon={ShieldCheck}>
              <ul className="space-y-2.5 text-xs leading-relaxed text-slate-400">
                <li className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" /><span>Secrets never returned by health or config APIs.</span></li>
                <li className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" /><span>Simulated delivery only; outbox is local and labelled.</span></li>
                <li className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" /><span>Admin routes optionally protected by <span className="mono">X-Admin-Key</span>.</span></li>
                <li className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" /><span>PII masked in audit snapshots and application logs.</span></li>
                <li className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" /><span>Opted-out leads blocked before any adapter call.</span></li>
              </ul>
              <p className="mt-3 text-[11px] text-slate-500">Admin key required: {config?.admin_key_required ? "yes" : "no"}. OpenAPI docs are served by the backend at <span className="mono">/docs</span>.</p>
            </Panel>
          </div>

          <Panel
            title="Error queue"
            subtitle="Inspect failures and trigger bounded retries. Messages return the real retry result; failures stay visible."
            icon={AlertTriangle}
            action={
              <label className="flex items-center gap-2 text-xs text-slate-400">
                <span>Status</span>
                <select className="input w-auto py-1.5 text-xs" value={errorFilter} onChange={(event) => setErrorFilter(event.target.value)} aria-label="Filter error queue by status">
                  <option value="open">Open</option>
                  <option value="resolved">Resolved</option>
                  <option value="abandoned">Abandoned</option>
                  <option value="all">All statuses</option>
                </select>
              </label>
            }
          >
            {errorsQuery.error && !errorsQuery.data ? (
              <ErrorPanel message={errorsQuery.error.message} onRetry={errorsQuery.reload} />
            ) : errorsQuery.loading && !errorsQuery.data ? (
              <LoadingPanel rows={4} />
            ) : !errorsQuery.data || errorsQuery.data.items.length === 0 ? (
              <EmptyState
                icon={CheckCircle2}
                title={errorFilter === "open" ? "No open errors" : "No error records for this filter"}
                description="Qualification failures and delivery failures are queued here with their saved lead and run context. Everything else is healthy."
              />
            ) : (
              <div className="table-shell">
                <table className="data-table min-w-[860px]">
                  <thead>
                    <tr>
                      <th>Error</th>
                      <th>Stage / type</th>
                      <th>Message & context</th>
                      <th>Status</th>
                      <th className="text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {errorsQuery.data.items.map((item) => (
                      <ErrorRow key={item.id} item={item} maxRetries={maxRetries} retrying={retryingId === item.id} onRetry={retry} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          {Array.isArray(health.errors?.recent) && health.errors.recent.length > 0 && (
            <Panel title="Recent error events (health snapshot)" subtitle="Most recent entries included in the live health check." icon={Activity}>
              <ul className="space-y-2 text-xs">
                {(health.errors.recent as ErrorItem[]).slice(0, 5).map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2">
                    <span className="font-semibold text-slate-200">#{item.id}</span>
                    <span className="badge border-white/10 bg-white/[0.04] text-slate-300">{titleCase(item.stage)}</span>
                    <span className="mono text-rose-200">{item.error_type}</span>
                    <span className="text-slate-400">{item.status} · retries {item.retry_count}</span>
                    <span className="ml-auto text-slate-500">{formatDateTime(item.created_at)}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </>
      ) : null}
    </div>
  );
}
