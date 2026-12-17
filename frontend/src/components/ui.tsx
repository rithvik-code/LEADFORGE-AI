import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Copy,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
  type LucideIcon,
} from "lucide-react";
import type { IngestResponse } from "../types";
import { leadDisplayName, shortId } from "../utils/format";
import type { Classification } from "../types";
import { confidenceBandLabel, confidencePct, outcomeLabel, titleCase } from "../utils/format";

const CLASS_CLASSES: Record<string, string> = {
  HOT: "border-rose-400/35 bg-rose-500/15 text-rose-200",
  WARM: "border-amber-400/35 bg-amber-500/15 text-amber-200",
  COLD: "border-sky-400/35 bg-sky-500/15 text-sky-200",
  SENSITIVE: "border-violet-400/40 bg-violet-500/20 text-violet-200",
  UNSCORED: "border-slate-500/35 bg-slate-500/10 text-slate-300",
};

const STATUS_CLASSES: Record<string, string> = {
  NEW: "border-cyan-400/35 bg-cyan-500/10 text-cyan-200",
  QUALIFYING: "border-violet-400/35 bg-violet-500/15 text-violet-200",
  SCORED: "border-indigo-400/35 bg-indigo-500/15 text-indigo-200",
  FOLLOW_UP_SENT: "border-emerald-400/35 bg-emerald-500/15 text-emerald-200",
  HANDED_OVER: "border-amber-400/35 bg-amber-500/15 text-amber-100",
  CLOSED: "border-slate-500/35 bg-slate-500/10 text-slate-300",
  OPTED_OUT: "border-rose-400/35 bg-rose-500/15 text-rose-200",
  DUPLICATE: "border-fuchsia-400/35 bg-fuchsia-500/15 text-fuchsia-200",
};

const DELIVERY_CLASSES: Record<string, string> = {
  simulated: "border-cyan-400/35 bg-cyan-500/10 text-cyan-200",
  pending_approval: "border-amber-400/35 bg-amber-500/15 text-amber-100",
  failed: "border-rose-400/35 bg-rose-500/15 text-rose-200",
  received: "border-slate-500/35 bg-slate-500/10 text-slate-300",
  sending: "border-violet-400/35 bg-violet-500/15 text-violet-200",
  sent: "border-emerald-400/35 bg-emerald-500/15 text-emerald-200",
  delivered: "border-emerald-400/35 bg-emerald-500/15 text-emerald-200",
};

export function ClassificationBadge({ value }: { value: Classification | string | null | undefined }) {
  const key = value || "UNSCORED";
  return (
    <span className={`badge ${CLASS_CLASSES[key] || CLASS_CLASSES.UNSCORED}`} title={titleCase(key)}>
      {key === "UNSCORED" ? "Unscored" : key}
    </span>
  );
}

export function StatusBadge({ value, label }: { value: string | null | undefined; label?: string | null }) {
  const key = value || "UNKNOWN";
  return (
    <span className={`badge ${STATUS_CLASSES[key] || "border-slate-500/35 bg-slate-500/10 text-slate-300"}`}>
      {label || titleCase(key)}
    </span>
  );
}

export function DeliveryBadge({ value }: { value: string | null | undefined }) {
  const key = value || "unknown";
  return (
    <span className={`badge ${DELIVERY_CLASSES[key] || "border-slate-500/35 bg-slate-500/10 text-slate-300"}`}>
      {titleCase(key)}
    </span>
  );
}

export function OutcomeBadge({ outcome }: { outcome: string | null | undefined }) {
  const key = outcome || "unknown";
  const tone =
    key === "hot_consultation"
      ? "border-rose-400/35 bg-rose-500/15 text-rose-200"
      : key === "warm_followup"
        ? "border-amber-400/35 bg-amber-500/15 text-amber-100"
        : key === "cold_nurture"
          ? "border-sky-400/35 bg-sky-500/15 text-sky-200"
          : key === "duplicate_linked" || key === "duplicate_webhook"
            ? "border-fuchsia-400/35 bg-fuchsia-500/15 text-fuchsia-200"
            : key === "delivery_failed" || key === "failed"
              ? "border-rose-400/35 bg-rose-500/15 text-rose-200"
              : "border-violet-400/35 bg-violet-500/15 text-violet-200";
  return <span className={`badge ${tone}`}>{outcomeLabel(outcome)}</span>;
}

export function ConfidencePill({
  confidence,
  band,
}: {
  confidence: number | null | undefined;
  band?: string | null;
}) {
  if (confidence === null || confidence === undefined) {
    return <span className="text-xs text-slate-500">Confidence —</span>;
  }
  const tone =
    confidence >= 0.8
      ? "bg-emerald-400"
      : confidence >= 0.58
        ? "bg-amber-400"
        : "bg-rose-400";
  const textTone =
    confidence >= 0.8
      ? "text-emerald-200"
      : confidence >= 0.58
        ? "text-amber-200"
        : "text-rose-200";
  return (
    <span className="inline-flex items-center gap-2 text-xs text-slate-400" title="Calibrated observable confidence, not raw LLM self-rating">
      <span className="h-1.5 w-16 overflow-hidden rounded-full bg-white/10" aria-hidden="true">
        <span className={`block h-full rounded-full ${tone}`} style={{ width: `${Math.round(confidence * 100)}%` }} />
      </span>
      <span className={`font-medium ${textTone}`}>{confidencePct(confidence)}</span>
      <span className="text-slate-500">{band ? confidenceBandLabel(band) : ""}</span>
    </span>
  );
}

export function SyntheticBadge({ show }: { show?: boolean | null }) {
  if (!show) return null;
  return (
    <span
      className="badge border-cyan-300/35 bg-cyan-400/10 text-cyan-200"
      title="This record was created from fictional demonstration data, not a real customer."
    >
      <Sparkles className="h-3 w-3" aria-hidden="true" />
      Synthetic demo
    </span>
  );
}

export function FallbackBanner({ mode, label }: { mode?: string | null; label?: string | null }) {
  if (mode === "live") {
    return (
      <div className="flex items-start gap-2.5 rounded-xl border border-emerald-400/25 bg-emerald-500/[0.07] px-4 py-3 text-sm text-emerald-100">
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <p>
          <span className="font-semibold">Live LLM mode is active.</span> Model outputs are generated by the configured
          OpenAI-compatible provider. Deterministic Python still validates and scores every lead.
        </p>
      </div>
    );
  }
  return (
    <div className="flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] px-4 py-3 text-sm text-amber-100">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <p>
        <span className="font-semibold">Deterministic fallback mode is active.</span>{" "}
        {label || "A rule-based extractor is used instead of a live LLM."} No LLM API key is configured, so results
        are labelled and must not be read as live model performance.
      </p>
    </div>
  );
}

export function Panel({
  children,
  className = "",
  title,
  subtitle,
  action,
  icon: Icon,
  id,
}: {
  children?: ReactNode;
  className?: string;
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  icon?: LucideIcon;
  id?: string;
}) {
  return (
    <section id={id} className={`glass-panel p-5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              {Icon && <Icon className="h-4 w-4 text-forge-violet" aria-hidden="true" />}
              {title}
            </h2>
            {subtitle && <p className="mt-1 text-xs leading-relaxed text-slate-400">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  accent = "violet",
  loading,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon: LucideIcon;
  accent?: "violet" | "cyan" | "rose" | "amber" | "emerald" | "sky" | "fuchsia";
  loading?: boolean;
}) {
  const accents: Record<string, string> = {
    violet: "from-violet-500/25 to-violet-500/5 text-violet-200 border-violet-400/20",
    cyan: "from-cyan-500/25 to-cyan-500/5 text-cyan-200 border-cyan-400/20",
    rose: "from-rose-500/25 to-rose-500/5 text-rose-200 border-rose-400/20",
    amber: "from-amber-500/25 to-amber-500/5 text-amber-200 border-amber-400/20",
    emerald: "from-emerald-500/25 to-emerald-500/5 text-emerald-200 border-emerald-400/20",
    sky: "from-sky-500/25 to-sky-500/5 text-sky-200 border-sky-400/20",
    fuchsia: "from-fuchsia-500/25 to-fuchsia-500/5 text-fuchsia-200 border-fuchsia-400/20",
  };
  return (
    <div className="glass-panel group relative overflow-hidden p-4 transition hover:border-white/[0.12]">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">{label}</p>
          {loading ? (
            <div className="skeleton mt-3 h-8 w-16" />
          ) : (
            <p className="mt-2 font-display text-2xl font-semibold tracking-tight text-white">{value}</p>
          )}
          {hint && <p className="mt-1.5 text-xs leading-snug text-slate-400">{hint}</p>}
        </div>
        <span
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border bg-gradient-to-br ${accents[accent]}`}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
        </span>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  icon: Icon,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-3">
        {Icon && (
          <span className="mt-0.5 hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-violet-400/20 bg-violet-500/10 text-violet-200 sm:flex">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </span>
        )}
        <div className="min-w-0">
          <h1 className="page-title">{title}</h1>
          {subtitle && <div className="page-subtitle mt-1 max-w-3xl">{subtitle}</div>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function LoadingPanel({ rows = 4, className = "" }: { rows?: number; className?: string }) {
  return (
    <div className={`space-y-3 ${className}`} aria-label="Loading" role="status">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton h-12 w-full" />
      ))}
      <span className="sr-only">Loading data…</span>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  const FallbackIcon = Icon || AlertCircle;
  return (
    <div className="flex flex-col items-center justify-center px-4 py-10 text-center">
      <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-slate-400">
        <FallbackIcon className="h-5 w-5" aria-hidden="true" />
      </span>
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      {description && <p className="mt-1.5 max-w-md text-sm leading-relaxed text-slate-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorPanel({
  message,
  onRetry,
  title = "Could not load this data",
}: {
  message: string;
  onRetry?: () => void;
  title?: string;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-start gap-3 rounded-2xl border border-rose-400/25 bg-rose-500/[0.06] p-5 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-300" aria-hidden="true" />
        <div>
          <p className="text-sm font-semibold text-rose-100">{title}</p>
          <p className="mt-1 text-sm leading-relaxed text-rose-100/75">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn-secondary shrink-0">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry
        </button>
      )}
    </div>
  );
}

export function InlineSpinner({ label = "Working…" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-slate-300" role="status">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      {label}
    </span>
  );
}

export function Pagination({
  page,
  pages,
  total,
  onPage,
  pageSize,
  onPageSize,
}: {
  page: number;
  pages: number;
  total: number;
  onPage: (page: number) => void;
  pageSize?: number;
  onPageSize?: (size: number) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 pt-3 text-xs text-slate-400">
      <p>
        Page <span className="font-semibold text-slate-200">{page}</span> of{" "}
        <span className="font-semibold text-slate-200">{Math.max(1, pages)}</span> · {total} total
      </p>
      <div className="flex items-center gap-2">
        {onPageSize && (
          <label className="flex items-center gap-1.5">
            <span className="sr-only">Rows per page</span>
            <select
              className="input w-auto py-1.5 text-xs"
              value={pageSize}
              onChange={(event) => onPageSize(Number(event.target.value))}
              aria-label="Rows per page"
            >
              {[10, 20, 50].map((size) => (
                <option key={size} value={size}>
                  {size} / page
                </option>
              ))}
            </select>
          </label>
        )}
        <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </button>
        <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </button>
      </div>
    </div>
  );
}

export function KeyValue({ label, children, mono = false }: { label: string; children: ReactNode; mono?: boolean }) {
  return (
    <div>
      <dt className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">{label}</dt>
      <dd className={`mt-1 text-sm text-slate-200 ${mono ? "mono break-all" : "break-words"}`}>{children}</dd>
    </div>
  );
}

export function ConfidenceHint({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-xs leading-relaxed text-slate-500">{children}</p>;
}

export function GuardrailBadge({ flag }: { flag: string }) {
  const isSensitive = flag.startsWith("sensitive:");
  return (
    <span
      className={`badge ${
        isSensitive
          ? "border-violet-400/35 bg-violet-500/15 text-violet-200"
          : "border-rose-400/35 bg-rose-500/15 text-rose-200"
      }`}
      title={isSensitive ? "Sensitive category detected by deterministic guardrails" : "Prompt-injection indicator detected by deterministic guardrails"}
    >
      <ShieldAlert className="h-3 w-3" aria-hidden="true" />
      {titleCase(flag.replace(/^sensitive:/, "").replace(/^prompt_injection:/, ""))}
    </span>
  );
}

export function DuplicateBadge() {
  return (
    <span className="badge border-fuchsia-400/35 bg-fuchsia-500/15 text-fuchsia-200" title="Linked duplicate source record; no new follow-up is allowed">
      <Copy className="h-3 w-3" aria-hidden="true" />
      Duplicate
    </span>
  );
}

export interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "danger" | "primary";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  tone = "primary",
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm" role="presentation" onClick={() => !busy && onCancel()}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        className="glass-panel w-full max-w-md border-white/12 bg-ink-850/95 p-5 shadow-glow animate-fade-up"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id="confirm-dialog-title" className="text-base font-semibold text-white">
            {title}
          </h2>
          <button type="button" className="btn-ghost p-1.5" onClick={onCancel} disabled={busy} aria-label="Close dialog">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="mt-2 text-sm leading-relaxed text-slate-300">{description}</div>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={tone === "danger" ? "btn-danger" : "btn-primary"}
            onClick={onConfirm}
            disabled={busy}
          >
            {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

export function IngestResultCard({ result }: { result: IngestResponse }) {
  const lead = result.lead;
  const workflow = result.workflow;
  const stages = workflow?.stages || [];
  return (
    <div className="glass-panel-soft border-violet-400/20 bg-violet-500/[0.04] p-4" role="status">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <OutcomeBadge outcome={result.outcome} />
          {result.duplicate_webhook && <span className="badge border-slate-500/35 bg-slate-500/10 text-slate-300">Idempotent replay</span>}
          {workflow?.engine_mode && (
            <span className={`badge ${workflow.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
              {workflow.engine_mode === "live" ? "Live LLM" : "Deterministic fallback"}
            </span>
          )}
          {workflow?.status && <span className="text-xs text-slate-400">Workflow: <span className="font-medium text-slate-200">{titleCase(workflow.status)}</span></span>}
        </div>
        {lead && (
          <Link to={`/leads/${lead.id}`} className="btn-secondary px-2.5 py-1.5 text-xs">
            Open lead <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>
      <p className="mt-2.5 text-sm leading-relaxed text-slate-300">{result.message}</p>
      <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
        {lead && (
          <div className="rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2">
            <p className="text-[10px] uppercase tracking-wider text-slate-500">Lead</p>
            <p className="mt-0.5 flex flex-wrap items-center gap-2 font-medium text-slate-100">
              {leadDisplayName(lead)}
              <ClassificationBadge value={lead.classification} />
              <span className="text-slate-400">{lead.score !== null ? `${lead.score}/100` : "unscored"}</span>
            </p>
          </div>
        )}
        <div className="rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2">
          <p className="text-[10px] uppercase tracking-wider text-slate-500">Routing / dedup</p>
          <p className="mt-0.5 text-slate-200">
            {result.dedup_method ? `Matched by ${titleCase(result.dedup_method)}` : titleCase(lead?.routing_action || workflow?.output?.outcome || result.outcome)}
            {result.duplicate_of ? ` → canonical ${shortId(result.duplicate_of)}` : ""}
            {result.duplicate_lead_id ? ` · new source record ${shortId(result.duplicate_lead_id)}` : ""}
          </p>
        </div>
      </div>
      {stages.length > 0 && (
        <div className="mt-3">
          <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">Workflow stages</p>
          <div className="flex flex-wrap gap-1.5">
            {stages.map((stage) => (
              <span
                key={stage.name}
                className={`rounded-md border px-2 py-0.5 text-[11px] ${
                  stage.status === "completed"
                    ? "border-emerald-400/25 bg-emerald-500/10 text-emerald-200"
                    : stage.status === "failed"
                      ? "border-rose-400/25 bg-rose-500/10 text-rose-200"
                      : stage.status === "skipped"
                        ? "border-slate-500/25 bg-slate-500/10 text-slate-400"
                        : "border-white/10 bg-white/[0.03] text-slate-300"
                }`}
              >
                {titleCase(stage.name)}: {stage.status}
              </span>
            ))}
          </div>
        </div>
      )}
      {workflow?.status === "failed" && (
        <p className="mt-2.5 text-xs leading-relaxed text-rose-200/85">
          The failure was recorded with the lead preserved. Open System Health to inspect the error queue and run a bounded manual retry.
        </p>
      )}
    </div>
  );
}

export function ActionButton({
  children,
  variant = "secondary",
  loading,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; loading?: boolean }) {
  const className = `${variant === "primary" ? "btn-primary" : variant === "danger" ? "btn-danger" : variant === "ghost" ? "btn-ghost" : "btn-secondary"} ${props.className || ""}`;
  return (
    <button {...props} className={className} disabled={props.disabled || loading}>
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
