import { Link } from "react-router-dom";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock,
  Copy,
  Flame,
  Inbox,
  MessageSquare,
  Send,
  ShieldAlert,
  Snowflake,
  Sparkles,
  Sun,
  UserCheck,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import {
  ActionButton,
  ClassificationBadge,
  EmptyState,
  ErrorPanel,
  FallbackBanner,
  LoadingPanel,
  OutcomeBadge,
  PageHeader,
  Panel,
  StatCard,
  StatusBadge,
  SyntheticBadge,
} from "../components/ui";
import type { DashboardSummary } from "../types";
import { formatDateTime, formatMs, formatPct, formatTime, leadDisplayName, outcomeLabel, titleCase } from "../utils/format";

const PIPELINE_ORDER: Array<{ key: string; label: string; color: string }> = [
  { key: "NEW", label: "New", color: "bg-cyan-400" },
  { key: "QUALIFYING", label: "Qualifying", color: "bg-violet-400" },
  { key: "SCORED", label: "Scored", color: "bg-indigo-400" },
  { key: "FOLLOW_UP_SENT", label: "Follow-up sent", color: "bg-emerald-400" },
  { key: "HANDED_OVER", label: "Human handover", color: "bg-amber-400" },
  { key: "CLOSED", label: "Closed / nurture", color: "bg-slate-400" },
  { key: "OPTED_OUT", label: "Opted out", color: "bg-rose-400" },
  { key: "DUPLICATE", label: "Duplicate record", color: "bg-fuchsia-400" },
];

export function OverviewPage() {
  const toast = useToast();
  const summary = useApi((signal) => api.dashboard(signal), []);

  async function loadDemo() {
    try {
      const result = await api.seedDemo();
      const fresh = result.scenarios.filter((scenario) => !scenario.duplicate_webhook).length;
      toast.success(
        fresh > 0
          ? `Seeded ${fresh} synthetic scenarios through the real workflow.`
          : "Demo data already exists; seeding was idempotent.",
      );
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not seed demo data");
    }
  }

  if (summary.error && !summary.data) {
    return (
      <div>
        <PageHeader title="Overview" subtitle="Live operational snapshot of the LEADFORGE pipeline." />
        <ErrorPanel message={summary.error.message} onRetry={summary.reload} />
      </div>
    );
  }

  const data: DashboardSummary | null = summary.data;
  const loading = summary.loading && !data;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={Activity}
        title="Overview"
        subtitle="Every number below is computed from the live backend database at request time — no hardcoded dashboard metrics."
        actions={
          <>
            <ActionButton onClick={summary.reload} loading={summary.loading} aria-label="Refresh dashboard">
              Refresh
            </ActionButton>
            <ActionButton variant="primary" onClick={loadDemo}>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              Load synthetic demo data
            </ActionButton>
          </>
        }
      />

      {data && <FallbackBanner mode={data.engine_mode} label={data.engine_mode_label} />}

      {loading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-7">
          {Array.from({ length: 7 }).map((_, index) => (
            <div key={index} className="glass-panel p-4">
              <div className="skeleton h-3 w-20" />
              <div className="skeleton mt-3 h-8 w-12" />
            </div>
          ))}
        </div>
      ) : data ? (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-7">
            <StatCard label="Total leads" value={data.total_leads} hint={`${data.synthetic_leads} synthetic · ${data.total_leads - data.synthetic_leads} captured live`} icon={Inbox} accent="violet" />
            <StatCard label="Hot leads" value={data.hot_leads} hint="Score 70–100" icon={Flame} accent="rose" />
            <StatCard label="Warm leads" value={data.warm_leads} hint="Score 40–69" icon={Sun} accent="amber" />
            <StatCard label="Cold leads" value={data.cold_leads} hint="Score 0–39" icon={Snowflake} accent="sky" />
            <StatCard label="Pending reviews" value={data.pending_human_reviews} hint="Human handover queue" icon={UserCheck} accent="fuchsia" />
            <StatCard label="Follow-ups sent" value={data.follow_ups_sent} hint="Simulated deliveries only" icon={Send} accent="emerald" />
            <StatCard label="Duplicate detections" value={data.duplicate_detections} hint="Linked records + webhook repeats" icon={Copy} accent="cyan" />
          </div>

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-5"
              title="Lead distribution"
              subtitle="Classification mix across captured records, from the database."
              icon={Sparkles}
            >
              {data.total_leads === 0 ? (
                <EmptyState
                  icon={Inbox}
                  title="No leads yet"
                  description="Load the synthetic demo scenarios, or submit a website / Instagram enquiry from the Lead Inbox simulator."
                  action={
                    <Link to="/leads" className="btn-secondary">
                      Open Lead Inbox <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Link>
                  }
                />
              ) : (
                <div className="grid items-center gap-4 sm:grid-cols-[190px_1fr]">
                  <div className="h-[190px] w-full" aria-label="Lead classification distribution chart">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={data.distribution.filter((item) => item.value > 0)}
                          dataKey="value"
                          nameKey="name"
                          innerRadius={52}
                          outerRadius={82}
                          paddingAngle={3}
                          stroke="rgba(7,7,15,0.9)"
                          strokeWidth={2}
                        >
                          {data.distribution
                            .filter((item) => item.value > 0)
                            .map((entry) => (
                              <Cell key={entry.key} fill={entry.color} />
                            ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            background: "#0f1020",
                            border: "1px solid rgba(255,255,255,0.1)",
                            borderRadius: 12,
                            fontSize: 12,
                            color: "#e2e8f0",
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <ul className="space-y-2">
                    {data.distribution.map((item) => (
                      <li key={item.key} className="flex items-center justify-between gap-3 text-sm">
                        <span className="flex items-center gap-2 text-slate-300">
                          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: item.color }} aria-hidden="true" />
                          {item.name}
                        </span>
                        <span className="font-semibold text-white">{item.value}</span>
                      </li>
                    ))}
                    <li className="flex items-center justify-between gap-3 border-t border-white/[0.07] pt-2 text-xs text-slate-500">
                      <span>Unscored / in-flight</span>
                      <span>{data.unscored_leads}</span>
                    </li>
                  </ul>
                </div>
              )}
            </Panel>

            <Panel
              className="xl:col-span-4"
              title="Pipeline overview"
              subtitle="Current lead state machine counts (NEW → OPTED_OUT / DUPLICATE)."
              icon={Inbox}
            >
              <ul className="space-y-2.5">
                {PIPELINE_ORDER.map((stage) => {
                  const count = data.pipeline[stage.key] ?? 0;
                  const pct = data.total_leads > 0 ? (count / data.total_leads) * 100 : 0;
                  return (
                    <li key={stage.key}>
                      <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                        <span className="flex items-center gap-2 text-slate-300">
                          <span className={`h-1.5 w-1.5 rounded-full ${stage.color}`} aria-hidden="true" />
                          {stage.label}
                        </span>
                        <span className="font-semibold text-slate-200">{count}</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                        <div className={`h-full rounded-full ${stage.color} transition-all`} style={{ width: `${Math.max(pct, count > 0 ? 2 : 0)}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ul>
            </Panel>

            <Panel
              className="xl:col-span-3"
              title="Workflow health"
              subtitle="Live execution outcomes and queued failures."
              icon={Activity}
            >
              <div className="space-y-3">
                <div className="rounded-xl border border-emerald-400/20 bg-emerald-500/[0.06] p-3.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">Success rate</p>
                  <p className="mt-1 font-display text-3xl font-semibold text-white">{formatPct(data.workflow_health.success_rate)}</p>
                  <p className="mt-1 text-xs text-slate-400">
                    {data.workflow_health.completed} completed · {data.workflow_health.failed} failed
                  </p>
                </div>
                <dl className="grid grid-cols-2 gap-2.5 text-sm">
                  <div className="glass-panel-soft p-3">
                    <dt className="text-[10px] uppercase tracking-wider text-slate-500">Avg duration</dt>
                    <dd className="mt-1 font-semibold text-slate-100">{formatMs(data.workflow_health.average_duration_ms)}</dd>
                  </div>
                  <div className="glass-panel-soft p-3">
                    <dt className="text-[10px] uppercase tracking-wider text-slate-500">Open errors</dt>
                    <dd className={`mt-1 font-semibold ${data.workflow_health.open_errors > 0 ? "text-rose-300" : "text-slate-100"}`}>
                      {data.workflow_health.open_errors}
                    </dd>
                  </div>
                </dl>
                <Link to="/workflows" className="btn-secondary w-full justify-center text-xs">
                  Inspect workflows <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            </Panel>
          </div>

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-7"
              title="Recent leads"
              subtitle="Newest captured records across both sources."
              icon={Inbox}
              action={
                <Link to="/leads" className="btn-ghost px-2.5 py-1.5 text-xs">
                  View all <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              }
            >
              {data.recent_leads.length === 0 ? (
                <EmptyState icon={Inbox} title="No leads captured yet" description="Use the Lead Inbox simulator or load demo data to see the workflow run end to end." />
              ) : (
                <div className="table-shell -mx-2">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Lead</th>
                        <th>Class</th>
                        <th>Status</th>
                        <th className="text-right">Score</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.recent_leads.map((lead) => (
                        <tr key={lead.id}>
                          <td>
                            <Link to={`/leads/${lead.id}`} className="group block">
                              <span className="flex flex-wrap items-center gap-2 font-medium text-slate-100 group-hover:text-violet-200">
                                {leadDisplayName(lead)}
                                <SyntheticBadge show={lead.is_synthetic} />
                              </span>
                              <span className="mt-0.5 block text-xs text-slate-500">
                                {lead.company || lead.email || lead.source} · {formatDateTime(lead.created_at)}
                              </span>
                            </Link>
                          </td>
                          <td><ClassificationBadge value={lead.classification} /></td>
                          <td><StatusBadge value={lead.lead_status} label={lead.lead_status_label} /></td>
                          <td className="text-right font-semibold text-white">{lead.score ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <div className="space-y-5 xl:col-span-5">
              <Panel
                title="Evaluation summary"
                subtitle="Latest stored harness run. Metrics are produced from the labelled dataset."
                icon={CheckCircle2}
                action={
                  <Link to="/evaluation" className="btn-ghost px-2.5 py-1.5 text-xs">
                    Evaluation Lab <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                }
              >
                {!data.evaluation_summary ? (
                  <EmptyState
                    icon={Sparkles}
                    title="No evaluation run stored"
                    description="Run the evaluation harness to measure classification accuracy, hot-lead recall, extraction, routing, duplicates and guardrails."
                    action={
                      <Link to="/evaluation" className="btn-primary">
                        Open Evaluation Lab
                      </Link>
                    }
                  />
                ) : (
                  <div>
                    <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                      <span className={`badge ${data.evaluation_summary.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
                        {data.evaluation_summary.engine_mode === "live" ? "Live LLM" : "Deterministic fallback"}
                      </span>
                      <span className="text-slate-400">
                        Prompt {data.evaluation_summary.prompt_version} · {data.evaluation_summary.dataset_size} synthetic cases
                      </span>
                    </div>
                    {data.evaluation_summary.engine_mode !== "live" && (
                      <p className="mb-3 rounded-lg border border-amber-400/20 bg-amber-500/[0.06] px-3 py-2 text-[11px] leading-relaxed text-amber-100/85">
                        Fallback run: measures the rule-based engine, not live LLM performance.
                      </p>
                    )}
                    <dl className="grid grid-cols-2 gap-2.5">
                      {[
                        ["Accuracy", data.evaluation_summary.accuracy],
                        ["Hot recall", data.evaluation_summary.hot_recall],
                        ["Hot precision", data.evaluation_summary.hot_precision],
                        ["Extraction", data.evaluation_summary.extraction_accuracy],
                        ["Routing", data.evaluation_summary.routing_correctness],
                      ].map(([label, value]) => (
                        <div key={String(label)} className="glass-panel-soft p-3">
                          <dt className="text-[10px] uppercase tracking-wider text-slate-500">{label}</dt>
                          <dd className="mt-1 text-lg font-semibold text-white">{formatPct(value as number | null)}</dd>
                        </div>
                      ))}
                    </dl>
                    <p className="mt-2.5 text-[11px] text-slate-500">Recorded {formatDateTime(data.evaluation_summary.created_at)}</p>
                  </div>
                )}
              </Panel>

              <Panel title="AI activity feed" subtitle="Latest workflow events and decisions." icon={Clock}>
                {data.activity_feed.length === 0 ? (
                  <EmptyState icon={Activity} title="No activity yet" description="Workflow stages append activities to this feed as leads are processed." />
                ) : (
                  <ol className="relative space-y-3 before:absolute before:bottom-1 before:left-[5px] before:top-1 before:w-px before:bg-white/[0.08]">
                    {data.activity_feed.slice(0, 8).map((item) => (
                      <li key={item.id} className="relative pl-5">
                        <span className="absolute left-0 top-1.5 h-[11px] w-[11px] rounded-full border-2 border-ink-900 bg-violet-400" aria-hidden="true" />
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          <Link to={`/leads/${item.lead_id}`} className="font-medium text-slate-200 hover:text-violet-200">
                            {item.lead_name || item.lead_company || "Lead"}
                          </Link>
                          {typeof item.classification === "string" && item.classification && <ClassificationBadge value={item.classification} />}
                          <span className="text-slate-600">{formatTime(item.created_at)}</span>
                        </div>
                        <p className="mt-0.5 text-xs leading-relaxed text-slate-400">{item.description}</p>
                      </li>
                    ))}
                  </ol>
                )}
              </Panel>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <ShieldAlert className="h-3.5 w-3.5 text-violet-300" aria-hidden="true" />
              Guardrails are deterministic Python, not model output.
            </span>
            <span>Snapshot generated {formatDateTime(data.generated_at)}</span>
          </div>
        </>
      ) : null}
    </div>
  );
}
