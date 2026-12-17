import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Crosshair,
  Database,
  DollarSign,
  FileSearch,
  FlaskConical,
  Flame,
  Play,
  RefreshCw,
  Route,
  ShieldCheck,
  Target,
  Timer,
  XCircle,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import {
  ActionButton,
  EmptyState,
  ErrorPanel,
  LoadingPanel,
  PageHeader,
  Panel,
  StatCard,
} from "../components/ui";
import type { ComparisonRow, EvaluationRun, EvaluationRunResponse, PerClassMetric } from "../types";
import { formatCost, formatDateTime, formatMs, formatPct, titleCase } from "../utils/format";

const TOOLTIP_STYLE = {
  background: "#0f1020",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 12,
  fontSize: 12,
  color: "#e2e8f0",
};

function metricRow(run: EvaluationRun): ComparisonRow {
  const m = run.metrics;
  return {
    run_id: run.id,
    prompt_version: run.prompt_version,
    model_name: run.model_name,
    engine_mode: run.engine_mode,
    accuracy: m.accuracy,
    hot_precision: m.hot_precision,
    hot_recall: m.hot_recall,
    warm_precision: m.per_class?.WARM?.precision ?? null,
    warm_recall: m.per_class?.WARM?.recall ?? null,
    cold_precision: m.per_class?.COLD?.precision ?? null,
    cold_recall: m.per_class?.COLD?.recall ?? null,
    macro_f1: m.macro_f1,
    extraction_accuracy: m.extraction_accuracy,
    routing_correctness: m.routing_correctness,
    duplicate_handling_correctness: m.duplicate_handling_correctness,
    guardrail_correctness: m.guardrail_correctness,
    average_latency_ms: m.average_latency_ms,
    estimated_cost_per_lead: m.estimated_cost_per_lead,
  };
}

function flattenPaths(obj: Record<string, any> | null, prefix = ""): Array<{ label: string; value: string }> {
  if (!obj) return [];
  const out: Array<{ label: string; value: string }> = [];
  for (const [key, value] of Object.entries(obj)) {
    const label = prefix ? `${prefix} / ${key}` : key;
    if (value && typeof value === "object" && !Array.isArray(value)) out.push(...flattenPaths(value, label));
    else if (typeof value === "string") out.push({ label, value });
  }
  return out;
}

export function EvaluationPage() {
  const toast = useToast();
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [lastReportPaths, setLastReportPaths] = useState<Record<string, any> | null>(null);
  const [showFailedOnly, setShowFailedOnly] = useState(false);

  const datasetQuery = useApi((signal) => api.evaluationDataset("v1", signal), []);
  const runsQuery = useApi((signal) => api.evaluationRuns(signal), []);

  useEffect(() => {
    if (selectedRunId === null && runsQuery.data && runsQuery.data.items.length > 0) {
      setSelectedRunId(runsQuery.data.items[0].id);
    }
  }, [runsQuery.data, selectedRunId]);

  const runQuery = useApi(
    (signal) => (selectedRunId ? api.evaluationRun(selectedRunId, signal) : Promise.resolve(null)),
    [selectedRunId],
  );
  const run = runQuery.data;
  const metrics = run?.metrics;
  const cm = run?.confusion_matrix;

  const latestByPrompt = useMemo(() => {
    const items = runsQuery.data?.items || [];
    const find = (version: string) => items.find((item) => item.prompt_version === version) || null;
    return { v1: find("v1"), v2: find("v2"), items };
  }, [runsQuery.data]);

  const comparisonRows = useMemo(() => {
    const rows: ComparisonRow[] = [];
    if (latestByPrompt.v1) rows.push(metricRow(latestByPrompt.v1));
    if (latestByPrompt.v2) rows.push(metricRow(latestByPrompt.v2));
    return rows;
  }, [latestByPrompt]);

  const comparisonEngine = comparisonRows.some((row) => row.engine_mode === "live") ? "live" : "deterministic_fallback";
  const deltaAccuracy =
    latestByPrompt.v1 && latestByPrompt.v2 && latestByPrompt.v1.metrics.accuracy !== null && latestByPrompt.v2.metrics.accuracy !== null
      ? latestByPrompt.v2.metrics.accuracy - latestByPrompt.v1.metrics.accuracy
      : null;

  async function triggerRun(version: "v1" | "v2" | "both") {
    setRunning(version);
    setRunError(null);
    try {
      const result: EvaluationRunResponse = await api.runEvaluation(version, "v1");
      const last = result.runs[result.runs.length - 1];
      setLastReportPaths(result.report_paths || null);
      setSelectedRunId(last.id);
      toast.success(result.message || "Evaluation completed.");
      runsQuery.reload();
      datasetQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Evaluation failed";
      setRunError(message);
      toast.error(message);
    } finally {
      setRunning(null);
    }
  }

  const categoryChartData = useMemo(() => {
    if (!metrics?.categories) return [];
    return Object.entries(metrics.categories).map(([key, cat]) => ({
      name: cat.label.replace("Clearly ", "").replace(" and ", " & "),
      key,
      passed: cat.passed,
      failed: cat.cases - cat.passed,
    }));
  }, [metrics]);

  const visibleCases = (metrics?.cases || []).filter((item) => (showFailedOnly ? !item.passed : true));
  const reportEntries = flattenPaths(lastReportPaths);

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={FlaskConical}
        title="Evaluation Lab"
        subtitle="A repeatable harness runs the real workflow over 36 labelled synthetic leads. It stores metrics, confusion matrices, per-class precision/recall, failure analysis and V1 vs V2 comparison from actual execution."
        actions={
          <>
            <ActionButton onClick={() => { runsQuery.reload(); runQuery.reload(); datasetQuery.reload(); }} loading={runsQuery.loading || runQuery.loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
            </ActionButton>
            <ActionButton onClick={() => triggerRun("v1")} loading={running === "v1"} disabled={Boolean(running)}>
              <Play className="h-4 w-4" aria-hidden="true" /> Run V1
            </ActionButton>
            <ActionButton onClick={() => triggerRun("v2")} loading={running === "v2"} disabled={Boolean(running)}>
              <Play className="h-4 w-4" aria-hidden="true" /> Run V2
            </ActionButton>
            <ActionButton variant="primary" onClick={() => triggerRun("both")} loading={running === "both"} disabled={Boolean(running)}>
              <Flame className="h-4 w-4" aria-hidden="true" /> Compare V1 vs V2
            </ActionButton>
          </>
        }
      />

      {runError && (
        <div role="alert" className="rounded-xl border border-rose-400/25 bg-rose-500/[0.07] px-4 py-3 text-sm text-rose-100">
          {runError}
        </div>
      )}

      {datasetQuery.data && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="Dataset size" value={datasetQuery.data.case_count} hint={`Version ${datasetQuery.data.version} · all synthetic`} icon={Database} accent="violet" />
          <StatCard label="Categories" value={Object.keys(datasetQuery.data.category_counts).length} hint="Hot, warm, cold, ambiguous, duplicate, adversarial/sensitive, noisy" icon={FileSearch} accent="cyan" />
          <StatCard label="Stored evaluation runs" value={runsQuery.data?.total ?? "—"} hint="Every run saved with dataset + prompt versions" icon={FlaskConical} accent="fuchsia" />
          <StatCard label="Synthetic data" value="Yes" hint="No real personal information is used" icon={ShieldCheck} accent="emerald" />
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <Panel
          className="xl:col-span-8"
          title="Harness runs"
          subtitle="Stored in the database with dataset version, prompt version, model, metrics, confusion matrix, latency and cost."
          icon={FlaskConical}
          action={
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <span>Inspect run</span>
              <select
                className="input w-auto py-1.5 text-xs"
                value={selectedRunId ?? ""}
                onChange={(event) => setSelectedRunId(event.target.value ? Number(event.target.value) : null)}
                disabled={!latestByPrompt.items.length}
                aria-label="Select evaluation run"
              >
                {(latestByPrompt.items || []).map((item) => (
                  <option key={item.id} value={item.id}>
                    #{item.id} · {item.prompt_version} · {item.engine_mode === "live" ? "live" : "fallback"} · {item.dataset_version}
                  </option>
                ))}
              </select>
            </label>
          }
        >
          {runsQuery.error && !runsQuery.data ? (
            <ErrorPanel message={runsQuery.error.message} onRetry={runsQuery.reload} />
          ) : runsQuery.loading && !runsQuery.data ? (
            <LoadingPanel rows={4} />
          ) : latestByPrompt.items.length === 0 ? (
            <EmptyState
              icon={FlaskConical}
              title="No evaluation run stored yet"
              description="Trigger the real workflow harness on the labelled synthetic dataset. It runs in an isolated in-memory database so your leads are not polluted."
              action={
                <button type="button" className="btn-primary" onClick={() => triggerRun("both")} disabled={Boolean(running)}>
                  <Play className="h-4 w-4" aria-hidden="true" /> Run both prompts now
                </button>
              }
            />
          ) : (
            <div className="table-shell">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Prompt</th>
                    <th>Engine</th>
                    <th>Accuracy</th>
                    <th>Hot recall</th>
                    <th>Extraction</th>
                    <th>Routing</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {latestByPrompt.items.map((item) => (
                    <tr
                      key={item.id}
                      className={`cursor-pointer ${selectedRunId === item.id ? "bg-violet-500/[0.08]" : ""}`}
                      onClick={() => setSelectedRunId(item.id)}
                    >
                      <td className="font-semibold text-white">#{item.id}</td>
                      <td className="mono text-slate-300">{item.prompt_version}</td>
                      <td>
                        <span className={`badge ${item.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
                          {item.engine_mode === "live" ? "Live LLM" : "Fallback"}
                        </span>
                      </td>
                      <td>{formatPct(item.metrics.accuracy)}</td>
                      <td>{formatPct(item.metrics.hot_recall)}</td>
                      <td>{formatPct(item.metrics.extraction_accuracy)}</td>
                      <td>{formatPct(item.metrics.routing_correctness)}</td>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {datasetQuery.data?.notice && (
            <p className="mt-3 text-[11px] text-slate-500">{datasetQuery.data.notice}</p>
          )}
        </Panel>

        <Panel className="xl:col-span-4" title="Dataset coverage" subtitle="Label-led category mix in the version-controlled synthetic dataset." icon={FileSearch}>
          {datasetQuery.error && !datasetQuery.data ? (
            <ErrorPanel message={datasetQuery.error.message} onRetry={datasetQuery.reload} />
          ) : datasetQuery.loading && !datasetQuery.data ? (
            <LoadingPanel rows={6} />
          ) : datasetQuery.data ? (
            <ul className="space-y-2.5">
              {Object.entries(datasetQuery.data.category_counts).map(([key, value]) => {
                const total = datasetQuery.data?.case_count || 1;
                return (
                  <li key={key}>
                    <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                      <span className="text-slate-300">{value.label}</span>
                      <span className="font-semibold text-slate-200">{value.count}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                      <div className="h-full rounded-full bg-gradient-to-r from-violet-500 to-cyan-400" style={{ width: `${(value.count / total) * 100}%` }} />
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : null}
          <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-[11px] leading-relaxed text-slate-400">
            Classification metrics use only HOT / WARM / COLD expected cases. Sensitive, opt-out and guardrail-only cases are excluded from the confusion matrix.
          </div>
        </Panel>
      </div>

      {runQuery.error && !run ? (
        <ErrorPanel message={runQuery.error.message} onRetry={runQuery.reload} />
      ) : runQuery.loading && !run ? (
        <div className="glass-panel p-5"><LoadingPanel rows={8} /></div>
      ) : run && metrics && cm ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="badge border-violet-400/30 bg-violet-500/15 text-violet-200">Run #{run.id}</span>
            <span className={`badge ${run.engine_mode === "live" ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}`}>
              {run.engine_mode === "live" ? "Live LLM provider" : "Deterministic fallback engine"}
            </span>
            <span className="text-xs text-slate-400">
              Prompt <span className="mono text-slate-200">{run.prompt_version}</span> · model <span className="mono text-slate-200">{run.model_name}</span> · dataset <span className="mono text-slate-200">{run.dataset_version}</span> · {formatDateTime(run.created_at)}
            </span>
          </div>

          {metrics.fallback_warning && (
            <div role="note" className="flex items-start gap-2.5 rounded-2xl border border-amber-400/25 bg-amber-500/[0.07] px-4 py-3 text-sm text-amber-100">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>
                <span className="font-semibold">Fallback evaluation — not live LLM performance.</span> {metrics.fallback_warning}
              </p>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
            <StatCard label="Classification accuracy" value={formatPct(metrics.accuracy)} hint={`${metrics.classified_cases_evaluated} classified cases · ${metrics.excluded_from_classification} guardrail-only excluded`} icon={Target} accent="violet" />
            <StatCard label="Hot-lead recall" value={formatPct(metrics.hot_recall)} hint="Correctly found HOT / actual HOT" icon={Flame} accent="rose" />
            <StatCard label="Hot precision" value={formatPct(metrics.hot_precision)} hint="Correctly HOT / predicted HOT" icon={Crosshair} accent="amber" />
            <StatCard label="Macro F1" value={metrics.macro_f1 !== null ? metrics.macro_f1.toFixed(4) : "—"} hint="Unweighted mean of class F1" icon={Target} accent="cyan" />
            <StatCard label="Cases passed" value={`${metrics.cases_passed}/${metrics.dataset_size}`} hint={`${formatPct(metrics.cases_passed_rate)} with no automatic check failures`} icon={CheckCircle2} accent="emerald" />
            <StatCard label="Field extraction" value={formatPct(metrics.extraction_accuracy)} hint="Documented exact / normalised field matching" icon={FileSearch} accent="violet" />
            <StatCard label="Routing correctness" value={formatPct(metrics.routing_correctness)} hint="Expected action vs actual workflow decision" icon={Route} accent="cyan" />
            <StatCard label="Duplicate handling" value={formatPct(metrics.duplicate_handling_correctness)} hint={`Duplicate category: ${formatPct(metrics.duplicate_category_correctness)}`} icon={Copy} accent="fuchsia" />
            <StatCard label="Guardrail checks" value={formatPct(metrics.guardrail_correctness)} hint={`${metrics.guardrail_passed}/${metrics.guardrail_checks} checks passed`} icon={ShieldCheck} accent="emerald" />
            <StatCard label="Latency / cost" value={formatMs(metrics.average_latency_ms)} hint={`p95 ${formatMs(metrics.p95_latency_ms)} · ${formatCost(run.estimated_cost, run.engine_mode)} per lead`} icon={DollarSign} accent="amber" />
          </div>

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel className="xl:col-span-5" title="Confusion matrix" subtitle={`Rows = actual, columns = predicted · ${cm.evaluated_cases} evaluated, ${cm.excluded_cases} excluded from sales classes.`} icon={FlaskConical}>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[360px] border-separate border-spacing-1 text-center text-sm">
                  <thead>
                    <tr>
                      <th className="px-2 py-1.5 text-left text-[10px] font-semibold uppercase tracking-wider text-slate-500">Actual ↓ / Predicted →</th>
                      {cm.labels.map((label) => (
                        <th key={label} className="px-2 py-1.5 text-xs font-semibold text-slate-300">{label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {cm.labels.map((actual, rowIndex) => (
                      <tr key={actual}>
                        <th className="whitespace-nowrap px-2 py-3 text-left text-xs font-semibold text-slate-300">{actual}</th>
                        {cm.labels.map((predicted, colIndex) => {
                          const value = cm.matrix[rowIndex]?.[colIndex] ?? 0;
                          const correct = rowIndex === colIndex;
                          const cellClass =
                            value === 0
                              ? "border-white/[0.05] bg-white/[0.02] text-slate-600"
                              : correct
                                ? "border-emerald-400/40 bg-emerald-500/25 text-emerald-50"
                                : "border-rose-400/40 bg-rose-500/25 text-rose-50";
                          return (
                            <td key={predicted} className={`rounded-lg border px-3 py-4 text-base font-semibold ${cellClass}`} title={`Actual ${actual}, predicted ${predicted}: ${value}`}>
                              {value}
                              {value > 0 && (
                                <span className="block text-[10px] font-normal opacity-70">
                                  {correct ? "correct" : "error"}
                                </span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-xs leading-relaxed text-slate-400">
                <span className="font-medium text-slate-200">How to read it:</span> the diagonal holds correct predictions. Off-diagonal cells are misclassifications.{" "}
                <span className="text-slate-300">Hot recall = HOT diagonal ÷ actual HOT row = {formatPct(metrics.hot_recall)}.</span>{" "}
                Hot recall is prioritised over raw accuracy because missing a ready buyer costs more than reviewing a borderline lead.
              </div>
            </Panel>

            <Panel className="xl:col-span-4" title="Per-class metrics" subtitle="Precision, recall and F1 computed from the confusion matrix." icon={Target}>
              <div className="table-shell">
                <table className="data-table min-w-[300px]">
                  <thead>
                    <tr>
                      <th>Class</th>
                      <th className="text-right">Precision</th>
                      <th className="text-right">Recall</th>
                      <th className="text-right">F1</th>
                      <th className="text-right">Support</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cm.labels.map((label) => {
                      const row: PerClassMetric | undefined = metrics.per_class?.[label];
                      if (!row) return null;
                      return (
                        <tr key={label}>
                          <td><span className={`badge ${label === "HOT" ? "border-rose-400/30 bg-rose-500/15 text-rose-200" : label === "WARM" ? "border-amber-400/30 bg-amber-500/15 text-amber-200" : "border-sky-400/30 bg-sky-500/15 text-sky-200"}`}>{label}</span></td>
                          <td className="text-right">{formatPct(row.precision)}</td>
                          <td className="text-right">{formatPct(row.recall)}</td>
                          <td className="text-right">{row.f1.toFixed(3)}</td>
                          <td className="text-right">{row.support}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-slate-400">
                Accuracy {formatPct(metrics.accuracy)} · macro F1 {metrics.macro_f1 !== null ? metrics.macro_f1.toFixed(4) : "—"} · weighted F1 {metrics.weighted_f1 !== null ? metrics.weighted_f1.toFixed(4) : "—"}.
              </p>
              <div className="mt-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">How the rubric protects Hot recall</p>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                  A defined need (20), aligned budget (25) and urgent timeline (20) plus moderate-to-high intent reaches HOT without requiring confirmed authority. Unknown authority earns zero and weak evidence cannot create a false HOT. Prompt-injection attempts are diverted to human review regardless of the score.
                </p>
              </div>
            </Panel>

            <Panel className="xl:col-span-3" title="Category distribution" subtitle="Cases passed vs failed per labelled category." icon={FileSearch}>
              {categoryChartData.length === 0 ? (
                <EmptyState icon={FileSearch} title="No category data" />
              ) : (
                <div className="h-[260px] w-full" aria-label="Evaluation category distribution chart">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={categoryChartData} layout="vertical" margin={{ top: 4, right: 8, bottom: 0, left: 2 }}>
                      <CartesianGrid stroke="rgba(255,255,255,0.06)" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <YAxis type="category" dataKey="name" width={92} tick={{ fill: "#cbd5e1", fontSize: 10 }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="passed" name="Passed" stackId="a" fill="#34d399" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="failed" name="Failed" stackId="a" fill="#fb7185" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Panel>
          </div>

          <Panel
            title="Prompt comparison — V1 vs V2"
            subtitle="Latest stored run for each prompt version on the same dataset and model. No numbers are entered manually."
            icon={FlaskConical}
            action={
              <button type="button" className="btn-secondary text-xs" onClick={() => triggerRun("both")} disabled={Boolean(running)}>
                <Play className="h-3.5 w-3.5" aria-hidden="true" /> Re-run comparison
              </button>
            }
          >
            {comparisonRows.length === 0 ? (
              <EmptyState
                icon={FlaskConical}
                title="Run both prompt versions to compare"
                description="V1 and V2 use the same dataset, model and workflow so that differences come from prompt text only."
                action={<button type="button" className="btn-primary" onClick={() => triggerRun("both")} disabled={Boolean(running)}><Play className="h-4 w-4" aria-hidden="true" /> Compare V1 vs V2</button>}
              />
            ) : (
              <>
                {comparisonEngine !== "live" && (
                  <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] px-3.5 py-3 text-xs leading-relaxed text-amber-100">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <p>
                      <span className="font-semibold">Deterministic fallback mode:</span> V1 and V2 produce identical quality metrics because the fallback extractor does not read prompt text. Prompt comparison becomes meaningful only after configuring a live LLM. These numbers must not be presented as live LLM performance.
                    </p>
                  </div>
                )}
                <div className="table-shell">
                  <table className="data-table min-w-[1120px]">
                    <thead>
                      <tr>
                        <th>Prompt</th>
                        <th>Model · run</th>
                        <th className="text-right">Accuracy</th>
                        <th className="text-right">Hot P</th>
                        <th className="text-right">Hot R</th>
                        <th className="text-right">Warm P</th>
                        <th className="text-right">Warm R</th>
                        <th className="text-right">Cold P</th>
                        <th className="text-right">Cold R</th>
                        <th className="text-right">Extraction</th>
                        <th className="text-right">Routing</th>
                        <th className="text-right">Dupes</th>
                        <th className="text-right">Avg latency</th>
                        <th className="text-right">Cost / lead</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comparisonRows.map((row) => (
                        <tr key={row.prompt_version}>
                          <td><span className="badge border-violet-400/30 bg-violet-500/15 text-violet-200">{row.prompt_version}</span></td>
                          <td className="text-xs text-slate-400"><span className="mono">{row.model_name}</span> · run #{row.run_id}</td>
                          <td className="text-right font-medium text-white">{formatPct(row.accuracy)}</td>
                          <td className="text-right">{formatPct(row.hot_precision)}</td>
                          <td className="text-right">{formatPct(row.hot_recall)}</td>
                          <td className="text-right">{formatPct(row.warm_precision)}</td>
                          <td className="text-right">{formatPct(row.warm_recall)}</td>
                          <td className="text-right">{formatPct(row.cold_precision)}</td>
                          <td className="text-right">{formatPct(row.cold_recall)}</td>
                          <td className="text-right">{formatPct(row.extraction_accuracy)}</td>
                          <td className="text-right">{formatPct(row.routing_correctness)}</td>
                          <td className="text-right">{formatPct(row.duplicate_handling_correctness)}</td>
                          <td className="text-right">{formatMs(row.average_latency_ms)}</td>
                          <td className="text-right">{formatCost(row.estimated_cost_per_lead, row.engine_mode)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {latestByPrompt.v1 && latestByPrompt.v2 ? (
                  <p className="mt-3 text-xs text-slate-400">
                    V2 − V1 accuracy delta: <span className="font-semibold text-slate-200">{deltaAccuracy !== null ? `${deltaAccuracy >= 0 ? "+" : ""}${(deltaAccuracy * 100).toFixed(2)} pp` : "—"}</span>. Same dataset, same model, same workflow — prompt text is the only isolated variable.
                  </p>
                ) : (
                  <p className="mt-3 text-xs text-slate-400">
                    Only one prompt version has a stored run. Click <span className="font-medium text-slate-200">Re-run comparison</span> to store both.
                  </p>
                )}
              </>
            )}
          </Panel>

          {reportEntries.length > 0 && (
            <Panel title="Report files written" subtitle="The harness wrote these artifacts from the latest trigger on this page." icon={FileSearch}>
              <ul className="grid gap-2 md:grid-cols-2">
                {reportEntries.map((entry) => (
                  <li key={entry.label} className="rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2 text-xs">
                    <span className="block text-[10px] uppercase tracking-wider text-slate-500">{titleCase(entry.label)}</span>
                    <span className="mono mt-0.5 block break-all text-slate-300">{entry.value}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}

          <Panel
            title="Failure analysis"
            subtitle="Automatically generated for this run from expected vs actual outcomes, with proposed improvements. Failed cases are never hidden."
            icon={XCircle}
          >
            {metrics.failures.length === 0 ? (
              <div className="rounded-xl border border-amber-400/20 bg-amber-500/[0.05] p-4 text-sm leading-relaxed text-amber-100/90">
                <p className="flex items-center gap-2 font-semibold text-amber-100">
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> No automatic checks failed on run #{run.id}.
                </p>
                <p className="mt-2 text-xs leading-relaxed text-slate-300">
                  This is a rule-consistency result, not proof of real-world accuracy. In fallback mode the labels and extractor share deterministic rules, so the dataset cannot measure language-model generalisation. Known limitations and next improvements are maintained in <span className="mono">docs/FAILURE_ANALYSIS.md</span>.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {metrics.failures.map((failure) => (
                  <article key={failure.case_id} className="rounded-xl border border-rose-400/20 bg-rose-500/[0.04] p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="badge border-rose-400/30 bg-rose-500/15 text-rose-200">{failure.case_id}</span>
                      <span className="text-xs text-slate-400">{failure.category} · prompt {failure.prompt_version}</span>
                    </div>
                    <div className="mt-2.5 grid gap-2 text-xs sm:grid-cols-2">
                      <p className="rounded-lg border border-white/[0.06] bg-black/20 p-2.5 text-slate-300"><span className="font-semibold text-slate-200">Expected:</span> {failure.expected.classification || "guardrail"} → {(failure.expected.routing || []).join(", ")}</p>
                      <p className="rounded-lg border border-white/[0.06] bg-black/20 p-2.5 text-slate-300"><span className="font-semibold text-slate-200">Actual:</span> {failure.actual.classification || "unscored"} → {(failure.actual.routing || []).join(", ")}</p>
                    </div>
                    <p className="mt-2.5 whitespace-pre-wrap text-xs leading-relaxed text-rose-100/90">{failure.reason}</p>
                    {failure.extracted_fields && Object.keys(failure.extracted_fields).length > 0 && (
                      <p className="mt-2 text-[11px] text-slate-400">
                        Extracted fields: <span className="mono">{JSON.stringify(failure.extracted_fields)}</span>
                      </p>
                    )}
                    {failure.proposed_improvement && (
                      <p className="mt-2 text-xs leading-relaxed text-amber-100/85"><span className="font-semibold">Proposed improvement:</span> {failure.proposed_improvement}</p>
                    )}
                  </article>
                ))}
              </div>
            )}
          </Panel>

          <Panel
            title="Case results"
            subtitle={`All ${metrics.dataset_size} labelled synthetic cases from run #${run.id}. Toggle to show only cases with a failed check.`}
            icon={FileSearch}
            action={
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input type="checkbox" className="h-4 w-4 rounded border-white/20 bg-ink-900 accent-violet-500" checked={showFailedOnly} onChange={(event) => setShowFailedOnly(event.target.checked)} />
                Failed only
              </label>
            }
          >
            {visibleCases.length === 0 ? (
              <EmptyState icon={CheckCircle2} title="No failed cases" description="Every case in this run passed its classification, extraction, routing, duplicate and guardrail checks." />
            ) : (
              <div className="max-h-[520px] overflow-auto rounded-xl border border-white/[0.06]">
                <table className="data-table min-w-[1000px]">
                  <thead className="sticky top-0 z-10 bg-ink-900/95 backdrop-blur">
                    <tr>
                      <th>Case</th>
                      <th>Category</th>
                      <th>Expected</th>
                      <th>Actual</th>
                      <th>Score</th>
                      <th>Routing (expected → actual)</th>
                      <th className="text-right">Fields</th>
                      <th>Dup</th>
                      <th>Guardrails</th>
                      <th className="text-right">Latency</th>
                      <th>Passed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleCases.map((item) => (
                      <tr key={item.case_id}>
                        <td>
                          <span className="font-medium text-slate-100">{item.case_id}</span>
                          {!item.passed && (
                            <span className="mt-1 block text-[11px] leading-relaxed text-rose-200/85">
                              {(item.failure_reasons || []).join(" · ")}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap text-xs text-slate-400">{item.category_label}</td>
                        <td>{item.expected_classification || "—"}</td>
                        <td>
                          <span className={item.classification_correct ? "text-slate-200" : "font-semibold text-rose-300"}>
                            {item.actual_classification || "unscored"}
                          </span>
                        </td>
                        <td className="text-slate-200">{item.score ?? "—"}</td>
                        <td className="max-w-[240px] text-[11px]">
                          <span className="text-slate-500">{(item.routing_expected || []).join(" → ")}</span>
                          <span className="mt-0.5 block text-slate-200">
                            {(item.routing_actual || []).map((value) => value.replace(/_/g, " ")).join(" → ")}
                          </span>
                        </td>
                        <td className="text-right">{item.fields_correct}/{item.fields_total}</td>
                        <td>
                          <span className={item.duplicate_correct ? "text-emerald-300" : "text-rose-300"}>{item.duplicate_correct ? "OK" : "FAIL"}</span>
                        </td>
                        <td>
                          <span className={item.guardrail_passed === item.guardrail_checks ? "text-emerald-300" : "text-rose-300"}>
                            {item.guardrail_passed}/{item.guardrail_checks}
                          </span>
                        </td>
                        <td className="text-right whitespace-nowrap text-xs text-slate-400">{formatMs(item.latency_ms)}</td>
                        <td>
                          <span className={`badge ${item.passed ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200" : "border-rose-400/30 bg-rose-500/15 text-rose-200"}`}>
                            {item.passed ? "Pass" : "Fail"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Timer className="h-3.5 w-3.5" aria-hidden="true" /> Average qualification-stage latency {formatMs(metrics.average_llm_latency_ms)} · estimated cost {formatCost(run.estimated_cost, run.engine_mode)} per lead.
            </span>
            <span>Evaluation runs use an isolated in-memory database, so captured leads are never modified.</span>
          </div>
        </>
      ) : (
        runQuery.error && <ErrorPanel message={runQuery.error.message} onRetry={runQuery.reload} />
      )}
    </div>
  );
}
