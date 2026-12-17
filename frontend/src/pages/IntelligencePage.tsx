import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  Clock,
  FlaskConical,
  History,
  Info,
  Lock,
  MessageSquare,
  RefreshCw,
  Send,
  Sparkles,
  UserCheck,
  XCircle,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import { LeadSelector } from "../components/LeadSelector";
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
} from "../components/ui";
import {
  confidencePct,
  formatBudget,
  formatDateTime,
  friendlyError,
  leadDisplayName,
  titleCase,
} from "../utils/format";
import type { ConversationContinueResponse, WhatIfSimulation } from "../types";

type Tab = "twin" | "whatif" | "interviewer";

const TABS: Array<{ id: Tab; label: string; icon: typeof BrainCircuit }> = [
  { id: "twin", label: "Digital Twin", icon: BrainCircuit },
  { id: "whatif", label: "What-If Simulator", icon: FlaskConical },
  { id: "interviewer", label: "Adaptive Interviewer", icon: MessageSquare },
];

const SIGNAL_LABELS: Record<string, string> = {
  need: "Defined requirement",
  budget: "Budget",
  timeline: "Timeline",
  authority: "Decision-maker",
  intent: "Intent",
};

export function IntelligencePage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const leadsQuery = useApi((signal) => api.leads({ page_size: 100, sort_by: "last_activity_at", sort_dir: "desc" }, signal), []);
  const [leadId, setLeadId] = useState(searchParams.get("lead_id") || "");
  const [tab, setTab] = useState<Tab>((searchParams.get("tab") as Tab) || "twin");

  const leads = leadsQuery.data?.items || [];

  useEffect(() => {
    if (!leadId && leads.length > 0) setLeadId(leads[0].id);
  }, [leadId, leads]);

  useEffect(() => {
    if (searchParams.get("lead_id")) setLeadId(searchParams.get("lead_id") || "");
  }, [searchParams]);

  function chooseLead(id: string) {
    setLeadId(id);
    const next = new URLSearchParams(searchParams);
    next.set("lead_id", id);
    next.set("tab", tab);
    setSearchParams(next, { replace: true });
  }

  function chooseTab(nextTab: Tab) {
    setTab(nextTab);
    const next = new URLSearchParams(searchParams);
    if (leadId) next.set("lead_id", leadId);
    next.set("tab", nextTab);
    setSearchParams(next, { replace: true });
  }

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={BrainCircuit}
        title="Lead Intelligence"
        subtitle="The lead digital twin, what-if scoring experiments and the adaptive interviewer. All three read real stored lead data."
        actions={
          <Link to="/identity" className="btn-secondary text-xs">
            Identity graph <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        }
      />

      <Panel>
        <div className="flex flex-wrap items-end gap-3">
          <LeadSelector leads={leads} value={leadId} onChange={chooseLead} loading={leadsQuery.loading} />
          <div className="flex flex-wrap gap-1.5 rounded-xl border border-white/[0.07] bg-black/20 p-1" role="tablist" aria-label="Lead intelligence views">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => chooseTab(id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  tab === id ? "bg-violet-500/20 text-violet-100" : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </Panel>

      {leadsQuery.error && <ErrorPanel message={leadsQuery.error.message} onRetry={leadsQuery.reload} />}
      {!leadsQuery.loading && leads.length === 0 && !leadsQuery.error && (
        <Panel>
          <EmptyState icon={BrainCircuit} title="No leads yet" description="Seed the synthetic demo or capture a lead in the Lead Inbox to explore its digital twin." action={<Link to="/leads" className="btn-primary">Open Lead Inbox</Link>} />
        </Panel>
      )}
      {leadId && tab === "twin" && <TwinTab leadId={leadId} />}
      {leadId && tab === "whatif" && <WhatIfTab leadId={leadId} onRefreshLeads={() => leadsQuery.reload()} />}
      {leadId && tab === "interviewer" && <InterviewerTab leadId={leadId} />}
      {!leadId && !leadsQuery.loading && leads.length > 0 && <LoadingPanel rows={4} />}
      {toast && null}
    </div>
  );
}

/* -------------------------------------------------------------------------- Digital twin */
function TwinTab({ leadId }: { leadId: string }) {
  const intelQuery = useApi((signal) => api.intelligence(leadId, signal), [leadId]);
  const timelineQuery = useApi((signal) => api.timeline(leadId, signal), [leadId]);

  if (intelQuery.loading && !intelQuery.data) return <Panel><LoadingPanel rows={8} /></Panel>;
  if (intelQuery.error) return <ErrorPanel message={intelQuery.error.message} onRetry={intelQuery.reload} />;
  const intel = intelQuery.data;
  if (!intel) return null;
  const lead = intel.lead;
  const events = timelineQuery.data?.events || intel.events;

  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-display text-xl font-semibold text-white">{leadDisplayName(lead)}</h2>
              <ClassificationBadge value={lead.classification} />
              <StatusBadge value={lead.lead_status} label={lead.lead_status_label} />
              <SyntheticBadge show={lead.is_synthetic} />
            </div>
            <p className="mt-1 text-sm text-slate-400">
              {lead.company || "No company"} · {lead.email || "No email"} · Score {lead.score ?? "—"}/100 · Confidence {confidencePct(lead.score_confidence)}
            </p>
          </div>
          <div className="flex gap-2">
            <ActionButton onClick={() => { intelQuery.reload(); timelineQuery.reload(); }} loading={intelQuery.loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
            </ActionButton>
            <Link to={`/leads/${lead.id}`} className="btn-secondary text-xs">Open lead</Link>
          </div>
        </div>
        <p className="mt-3 flex items-center gap-1.5 text-xs text-slate-500">
          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
          The timeline is append-only. Earlier events, AI decisions and human corrections are never rewritten.
        </p>
      </Panel>

      <div className="grid gap-5 lg:grid-cols-3">
        <Panel title="What we know" icon={CheckCircle2} className="lg:col-span-1">
          <ul className="space-y-1.5 text-sm text-slate-300">
            {intel.summary.what_we_know.map((item) => <li key={item} className="rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2">{item}</li>)}
          </ul>
        </Panel>
        <Panel title="What we do not know" icon={XCircle} className="lg:col-span-1">
          <ul className="space-y-1.5 text-sm text-amber-100/90">
            {intel.summary.what_we_do_not_know.map((item) => <li key={item} className="rounded-lg border border-amber-400/15 bg-amber-500/[0.05] px-3 py-2">{item}</li>)}
          </ul>
          <div className="mt-3 rounded-lg border border-violet-400/20 bg-violet-500/[0.06] p-3">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-violet-200">Recommended next action</p>
            <p className="mt-1 text-sm text-slate-200">{intel.recommended_next_action}</p>
          </div>
        </Panel>
        <Panel title="What changed and why" icon={History} className="lg:col-span-1">
          <p className="text-sm leading-relaxed text-slate-300">{intel.summary.why_classification_changed}</p>
          <ul className="mt-3 space-y-1.5 text-xs text-slate-400">
            {intel.summary.what_changed.map((item, index) => <li key={`${index}-${item}`}>• {item}</li>)}
          </ul>
          <p className="mt-3 text-xs text-slate-500">Next: {intel.summary.what_should_happen_next}</p>
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Panel title="Confirmed facts" subtitle="Captured payload fields or human confirmations.">
          {Object.keys(intel.facts.confirmed).length === 0 ? (
            <p className="text-sm text-slate-500">No confirmed facts are stored.</p>
          ) : (
            <dl className="space-y-3">
              {Object.entries(intel.facts.confirmed).map(([key, value]) => <KeyValue key={key} label={titleCase(key)}>{String(value)}</KeyValue>)}
            </dl>
          )}
        </Panel>
        <Panel title="AI inferences" subtitle="Extracted by the qualification stage. Not confirmed unless a human confirms them.">
          {Object.keys(intel.facts.inferred).length === 0 ? (
            <p className="text-sm text-slate-500">No AI inferences recorded.</p>
          ) : (
            <dl className="space-y-3">
              {Object.entries(intel.facts.inferred).map(([key, value]) => (
                <KeyValue key={key} label={titleCase(key)}>
                  {key.startsWith("budget") ? formatBudget(lead) : key === "decision_maker" ? (value === true ? "Yes (stated)" : "No (stated)") : String(value)}
                </KeyValue>
              ))}
            </dl>
          )}
          <FallbackBanner mode={lead.engine_mode} />
        </Panel>
        <Panel title="Unknown information" subtitle="Missing fields and score history.">
          <div className="flex flex-wrap gap-1.5">
            {intel.facts.unknown.length === 0 ? <span className="text-sm text-emerald-200">No critical gaps remain.</span> : intel.facts.unknown.map((u) => <span key={u} className="badge border-amber-400/25 bg-amber-500/10 text-amber-100">{u}</span>)}
          </div>
          <div className="mt-4 space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Score history ({intel.score_history.length})</p>
            {intel.score_history.map((item, i) => (
              <div key={i} className="flex items-center justify-between rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2 text-xs">
                <span className="font-semibold text-slate-100">{item.score ?? "—"}/100</span>
                <span className="text-slate-400">{confidencePct(item.confidence)} · {formatDateTime(item.at)}</span>
              </div>
            ))}
          </div>
          {intel.human_corrections.length > 0 && (
            <div className="mt-4 space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Human corrections</p>
              {intel.human_corrections.map((c) => <p key={c.id} className="rounded-lg border border-violet-400/20 bg-violet-500/[0.06] px-3 py-2 text-xs text-violet-100">{c.summary}</p>)}
            </div>
          )}
        </Panel>
      </div>

      <Panel
        title="Lead timeline"
        icon={Clock}
        subtitle={timelineQuery.loading ? "Refreshing timeline…" : `${events.length} append-only events in chronological order.`}
        action={<ActionButton onClick={timelineQuery.reload} loading={timelineQuery.loading}><RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh</ActionButton>}
      >
        {timelineQuery.error && <ErrorPanel message={timelineQuery.error.message} onRetry={timelineQuery.reload} />}
        {events.length === 0 ? (
          <EmptyState icon={History} title="No timeline events" description="Events are recorded when the lead is captured and processed." />
        ) : (
          <ol className="relative space-y-3 border-l border-white/10 pl-5">
            {events.map((event, index) => (
              <li key={event.id} className="relative rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                <span className="absolute -left-[27px] top-4 flex h-3 w-3 items-center justify-center rounded-full border border-violet-300/40 bg-violet-500/60" aria-hidden="true" />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-medium text-slate-100">
                    <span className="mr-2 text-xs text-slate-500">#{index + 1}</span>
                    {titleCase(event.event_type)}
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-slate-500">
                    <span className="badge border-white/10 bg-white/[0.03] text-slate-300">{event.actor}</span>
                    <span>{formatDateTime(event.created_at)}</span>
                  </div>
                </div>
                <p className="mt-1 text-sm text-slate-300">{event.summary}</p>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  );
}

/* -------------------------------------------------------------------------- What-if simulator */
function WhatIfTab({ leadId, onRefreshLeads }: { leadId: string; onRefreshLeads: () => void }) {
  const toast = useToast();
  const expQuery = useApi((signal) => api.experiments(leadId, signal), [leadId]);
  const [name, setName] = useState("Scenario");
  const [need, setNeed] = useState("");
  const [budgetMin, setBudgetMin] = useState("");
  const [budgetMax, setBudgetMax] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [timeline, setTimeline] = useState("");
  const [decisionMaker, setDecisionMaker] = useState("");
  const [intent, setIntent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [simulation, setSimulation] = useState<WhatIfSimulation | null>(null);

  useEffect(() => {
    setSimulation(null);
    setError(null);
  }, [leadId]);

  const experiments = expQuery.data?.items || [];
  const sensitivity = expQuery.data?.sensitivity;
  const nbq = expQuery.data?.next_best_question;

  async function runScenario() {
    if (busy) return;
    setBusy(true);
    setError(null);
    const overrides: Record<string, unknown> = {};
    if (need.trim()) overrides.need = need.trim();
    if (budgetMin !== "") overrides.budget_min = Number(budgetMin);
    if (budgetMax !== "") overrides.budget_max = Number(budgetMax);
    if (budgetMin !== "" || budgetMax !== "") overrides.budget_currency = currency;
    if (timeline.trim()) overrides.timeline = timeline.trim();
    if (decisionMaker !== "") overrides.decision_maker = decisionMaker === "true";
    if (intent !== "") overrides.purchase_intent = intent;
    if (Object.keys(overrides).length === 0) {
      setError("Change at least one hypothetical field before running a scenario.");
      setBusy(false);
      return;
    }
    try {
      const result = await api.createExperiment(leadId, { name: name.trim() || "Scenario", overrides, created_by: "Dashboard reviewer" });
      setSimulation(result.simulation);
      toast.success(`Hypothetical scenario saved: ${result.simulation.hypothetical_result.score}/100 (${result.simulation.hypothetical_result.classification}). The lead was not modified.`);
      expQuery.reload();
      onRefreshLeads();
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  if (expQuery.loading && !expQuery.data) return <Panel><LoadingPanel rows={8} /></Panel>;
  if (expQuery.error && !expQuery.data) return <ErrorPanel message={expQuery.error.message} onRetry={expQuery.reload} />;

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-amber-400/25 bg-amber-500/[0.06] px-4 py-3 text-sm text-amber-100">
        <span className="font-semibold">Hypothetical only.</span> Experiments reuse the deterministic scoring service. They never change the real lead, its score or its timeline.
      </div>

      <div className="grid gap-5 xl:grid-cols-5">
        <Panel title="Build a scenario" icon={FlaskConical} className="xl:col-span-2">
          <div className="space-y-3">
            <div>
              <label htmlFor="wi-name" className="mb-1 block text-xs text-slate-400">Scenario name</label>
              <input id="wi-name" className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={160} />
            </div>
            <div>
              <label htmlFor="wi-need" className="mb-1 block text-xs text-slate-400">Defined requirement</label>
              <input id="wi-need" className="input" value={need} onChange={(e) => setNeed(e.target.value)} placeholder="Leave empty to keep current" />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="wi-bmin" className="mb-1 block text-xs text-slate-400">Budget min</label>
                <input id="wi-bmin" type="number" min="0" className="input" value={budgetMin} onChange={(e) => setBudgetMin(e.target.value)} placeholder="e.g. 80000" />
              </div>
              <div>
                <label htmlFor="wi-bmax" className="mb-1 block text-xs text-slate-400">Budget max</label>
                <input id="wi-bmax" type="number" min="0" className="input" value={budgetMax} onChange={(e) => setBudgetMax(e.target.value)} placeholder="e.g. 80000" />
              </div>
            </div>
            <div>
              <label htmlFor="wi-currency" className="mb-1 block text-xs text-slate-400">Currency</label>
              <select id="wi-currency" className="input" value={currency} onChange={(e) => setCurrency(e.target.value)}>
                {["INR", "USD", "EUR", "GBP"].map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="wi-timeline" className="mb-1 block text-xs text-slate-400">Timeline statement</label>
              <input id="wi-timeline" className="input" value={timeline} onChange={(e) => setTimeline(e.target.value)} placeholder="e.g. within two weeks" />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="wi-dm" className="mb-1 block text-xs text-slate-400">Decision-maker</label>
                <select id="wi-dm" className="input" value={decisionMaker} onChange={(e) => setDecisionMaker(e.target.value)}>
                  <option value="">Keep current / unknown</option>
                  <option value="true">Confirmed decision-maker</option>
                  <option value="false">Not the decision-maker</option>
                </select>
              </div>
              <div>
                <label htmlFor="wi-intent" className="mb-1 block text-xs text-slate-400">Purchase intent</label>
                <select id="wi-intent" className="input" value={intent} onChange={(e) => setIntent(e.target.value)}>
                  <option value="">Keep current</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
            </div>
            {error && <p role="alert" className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</p>}
            <ActionButton variant="primary" loading={busy} onClick={runScenario}>
              <FlaskConical className="h-4 w-4" aria-hidden="true" /> Run and save scenario
            </ActionButton>
          </div>
        </Panel>

        <div className="space-y-5 xl:col-span-3">
          <Panel title="Latest result" icon={Sparkles} subtitle="Hypothetical recalculated score using the same deterministic rubric.">
            {!simulation ? (
              <EmptyState icon={FlaskConical} title="No scenario run in this session" description="Modify one or more fields and run a scenario. Saved experiments appear below." />
            ) : (
              <SimulationView simulation={simulation} />
            )}
          </Panel>

          <Panel title="Sensitivity analysis" icon={BrainCircuit} subtitle="Which missing information has the greatest potential impact on the deterministic score?">
            {!sensitivity || sensitivity.candidates.length === 0 ? (
              <EmptyState icon={CheckCircle2} title="No unknown fields to test" description="The lead has no missing critical qualification fields." />
            ) : (
              <div className="space-y-2">
                {sensitivity.candidates.map((candidate) => (
                  <div key={candidate.field} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2">
                    <div>
                      <p className="text-sm font-medium text-slate-100">{candidate.label}</p>
                      <p className="text-xs text-slate-500">Field: {titleCase(candidate.field)}</p>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className="font-semibold text-violet-200">+{candidate.potential_score_gain} pts</span>
                      <span className="text-slate-400">→ {candidate.resulting_score}/100 {candidate.resulting_classification}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
            {nbq && (
              <div className="mt-4 rounded-xl border border-cyan-400/20 bg-cyan-500/[0.06] p-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-200">Next best question</p>
                <p className="mt-1 text-sm text-slate-100">{nbq.question || "No question needed. Sufficient information is available."}</p>
                <p className="mt-1 text-xs text-slate-400">{nbq.rationale}</p>
              </div>
            )}
          </Panel>
        </div>
      </div>

      <Panel title="Saved experiments" subtitle="Experiment history is kept separate from real lead activity." action={<ActionButton onClick={expQuery.reload} loading={expQuery.loading}><RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh</ActionButton>}>
        {experiments.length === 0 ? (
          <EmptyState icon={History} title="No saved experiments" description="Run a scenario to compare it with other scenarios." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-2 py-2">Scenario</th>
                  <th className="px-2 py-2">Hypothetical changes</th>
                  <th className="px-2 py-2">Original</th>
                  <th className="px-2 py-2">Hypothetical</th>
                  <th className="px-2 py-2">Delta</th>
                  <th className="px-2 py-2">Created</th>
                </tr>
              </thead>
              <tbody>
                {experiments.map((exp) => (
                  <tr key={exp.id} className="border-t border-white/[0.05]">
                    <td className="px-2 py-2.5 text-slate-100">
                      <span className="badge mr-1 border-amber-400/25 bg-amber-500/10 text-amber-100">Hypothetical</span>
                      {exp.name}
                    </td>
                    <td className="px-2 py-2.5 text-slate-300">
                      {Object.entries(exp.overrides).map(([k, v]) => `${titleCase(k)}: ${String(v)}`).join(", ")}
                    </td>
                    <td className="px-2 py-2.5 text-slate-300">{exp.original_score}/100 · {exp.original_classification}</td>
                    <td className="px-2 py-2.5 text-slate-100">{exp.hypothetical_score}/100 · {exp.hypothetical_classification}</td>
                    <td className={`px-2 py-2.5 font-semibold ${(exp.hypothetical_score ?? 0) - (exp.original_score ?? 0) > 0 ? "text-emerald-200" : "text-slate-400"}`}>
                      {(exp.hypothetical_score ?? 0) - (exp.original_score ?? 0) >= 0 ? "+" : ""}{(exp.hypothetical_score ?? 0) - (exp.original_score ?? 0)}
                    </td>
                    <td className="px-2 py-2.5 text-slate-500">{formatDateTime(exp.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function SimulationView({ simulation }: { simulation: WhatIfSimulation }) {
  const original = simulation.original;
  const hypo = simulation.hypothetical_result;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Original lead (actual)</p>
          <p className="mt-1 font-display text-2xl font-semibold text-slate-100">{original.score ?? "—"}/100</p>
          <div className="mt-1 flex items-center gap-2"><ClassificationBadge value={original.classification} /> <span className="text-xs text-slate-400">Confidence {confidencePct(original.confidence)}</span></div>
        </div>
        <div className="rounded-xl border border-amber-400/25 bg-amber-500/[0.05] p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-amber-200">Hypothetical result (not saved to lead)</p>
          <p className="mt-1 font-display text-2xl font-semibold text-white">
            {hypo.score}/100 <span className="text-sm font-medium text-slate-400">({simulation.score_delta >= 0 ? "+" : ""}{simulation.score_delta})</span>
          </p>
          <div className="mt-1 flex items-center gap-2"><ClassificationBadge value={hypo.classification} /> <span className="text-xs text-slate-400">Confidence {confidencePct(hypo.confidence)} ({simulation.confidence_delta >= 0 ? "+" : ""}{simulation.confidence_delta})</span></div>
        </div>
      </div>

      {simulation.changed_signals.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Changed signals</p>
          {simulation.changed_signals.map((s) => (
            <div key={s.signal} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2 text-xs">
              <span className="text-slate-200">{SIGNAL_LABELS[s.signal] || titleCase(s.signal)}</span>
              <span className="text-slate-400">{s.original_points} → <span className="font-semibold text-violet-200">{s.hypothetical_points}</span> / {s.max}</span>
            </div>
          ))}
        </div>
      )}

      <div>
        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Scoring explanation</p>
        <ul className="space-y-1 text-xs text-slate-400">
          {simulation.scoring_explanation.map((e) => <li key={e.signal}>• <span className="text-slate-200">{SIGNAL_LABELS[e.signal] || e.signal}</span> ({e.points}/{e.max}): {e.reason}</li>)}
        </ul>
      </div>
      <p className="text-xs text-slate-500">Still missing in this hypothetical scenario: {simulation.missing_information.length ? simulation.missing_information.join(", ") : "none"}.</p>
      <p className="flex items-start gap-1.5 rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2 text-[11px] text-slate-400"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" /> {simulation.disclaimer}</p>
    </div>
  );
}

/* -------------------------------------------------------------------------- Adaptive interviewer */
function InterviewerTab({ leadId }: { leadId: string }) {
  const toast = useToast();
  const leadQuery = useApi((signal) => api.lead(leadId, signal), [leadId]);
  const qQuery = useApi((signal) => api.previewQuestion(leadId, signal), [leadId]);
  const [message, setMessage] = useState("");
  const [simulateSend, setSimulateSend] = useState(true);
  const [busy, setBusy] = useState<"reply" | "takeover" | "reset" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ConversationContinueResponse | null>(null);

  useEffect(() => {
    setResult(null);
    setMessage("");
    setError(null);
  }, [leadId]);

  const lead = leadQuery.data;
  const conversation = useMemo(() => lead?.conversations || [], [lead]);

  async function sendReply() {
    if (!message.trim() || busy) return;
    setBusy("reply");
    setError(null);
    try {
      const response = await api.continueConversation(leadId, { message: message.trim(), simulate_send: simulateSend });
      setResult(response);
      setMessage("");
      toast.success(`Reply processed. Score ${response.rescore.score}/100 (${response.rescore.classification}).`);
      leadQuery.reload();
      qQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(null);
    }
  }

  async function takeover() {
    if (busy) return;
    setBusy("takeover");
    setError(null);
    try {
      const response = await api.continueConversation(leadId, { message: "Human takeover requested.", takeover: true, actor: "Dashboard reviewer" });
      setResult(response);
      toast.success("Human takeover recorded. Automated questions are paused.");
      leadQuery.reload();
      qQuery.reload();
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(null);
    }
  }

  async function resetCycle() {
    if (busy) return;
    setBusy("reset");
    setError(null);
    try {
      await api.resetQuestionCycle(leadId);
      toast.success("Clarification cycle reset.");
      qQuery.reload();
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(null);
    }
  }

  if (leadQuery.loading && !lead) return <Panel><LoadingPanel rows={6} /></Panel>;
  if (leadQuery.error) return <ErrorPanel message={leadQuery.error.message} onRetry={leadQuery.reload} />;
  if (!lead) return null;
  const preview = qQuery.data as Record<string, any> | null;
  const fallbackMode = result?.engine_mode ? (result.engine_mode === "live" ? "live" : "deterministic_fallback") : lead.engine_mode;

  return (
    <div className="space-y-5">
      <Panel title="Next adaptive question" icon={MessageSquare} subtitle="Chosen from missing fields, confidence and previous answers. Maximum two questions per cycle." action={<ActionButton onClick={qQuery.reload} loading={qQuery.loading}><RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh</ActionButton>}>
        {qQuery.error && <ErrorPanel message={qQuery.error.message} onRetry={qQuery.reload} />}
        {preview && (
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <p className="text-xs text-slate-400">Questions asked: <span className="font-semibold text-slate-100">{preview.questions_asked ?? 0}</span> / {preview.max_questions ?? 2} · Language: <span className="font-semibold text-slate-100">{titleCase(preview.language || "English")}</span></p>
              {preview.should_ask ? (
                <p className="mt-2 rounded-xl border border-violet-400/25 bg-violet-500/[0.08] px-4 py-3 text-sm text-slate-100">{preview.question}</p>
              ) : (
                <p className="mt-2 rounded-xl border border-white/[0.07] bg-white/[0.02] px-4 py-3 text-sm text-slate-300">No question needed now ({titleCase(preview.reason)}).</p>
              )}
              {preview.rationale && <p className="mt-2 text-xs text-slate-500">{preview.rationale}</p>}
              {preview.questions_asked >= (preview.max_questions ?? 2) && <p className="mt-2 text-xs text-amber-200">The two-question limit is reached. Reset the cycle to start a new qualification round.</p>}
            </div>
            <div className="space-y-3">
              <div>
                <label htmlFor="int-reply" className="mb-1 block text-xs text-slate-400">Customer answer</label>
                <textarea id="int-reply" className="input min-h-[90px] resize-y" value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Type the customer reply, e.g. Customer support. Budget is 80000." maxLength={5000} disabled={lead.lead_status === "OPTED_OUT"} />
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input type="checkbox" checked={simulateSend} onChange={(e) => setSimulateSend(e.target.checked)} disabled={lead.lead_status === "OPTED_OUT"} />
                Simulated send allowed (follows AUTO_SEND_FOLLOWUPS; no real message is sent)
              </label>
              {error && <p role="alert" className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</p>}
              <div className="flex flex-wrap gap-2">
                <ActionButton variant="primary" loading={busy === "reply"} onClick={sendReply} disabled={!message.trim() || lead.lead_status === "OPTED_OUT"}>
                  <Send className="h-4 w-4" aria-hidden="true" /> Continue conversation
                </ActionButton>
                <ActionButton loading={busy === "takeover"} onClick={takeover}>
                  <UserCheck className="h-4 w-4" aria-hidden="true" /> Human takeover
                </ActionButton>
                <ActionButton loading={busy === "reset"} onClick={resetCycle}>
                  <RefreshCw className="h-4 w-4" aria-hidden="true" /> Reset cycle
                </ActionButton>
              </div>
            </div>
          </div>
        )}
      </Panel>

      {result && (
        <Panel title="Latest requalification" icon={Sparkles}>
          {result.human_takeover ? (
            <p className="text-sm text-emerald-200">{result.message || "Human takeover recorded."}</p>
          ) : (
            <div className="space-y-3">
              <FallbackBanner mode={fallbackMode} label={result.fallback_reason || undefined} />
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-white/[0.06] bg-white/[0.02] p-3 text-xs">
                  <p className="text-slate-500">Score</p>
                  <p className="mt-1 text-lg font-semibold text-white">{result.rescore.score}/100 <ClassificationBadge value={result.rescore.classification} /></p>
                  <p className="mt-1 text-slate-400">Previous: {result.rescore.previous.score ?? "—"} · Confidence {confidencePct(result.rescore.confidence)}</p>
                </div>
                <div className="rounded-lg border border-white/[0.06] bg-white/[0.02] p-3 text-xs">
                  <p className="text-slate-500">Changed fields</p>
                  <p className="mt-1 text-slate-200">{Object.keys(result.changed_fields).length ? Object.entries(result.changed_fields).map(([k, v]) => `${titleCase(k)}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(", ") : "No new facts extracted."}</p>
                </div>
                <div className="rounded-lg border border-white/[0.06] bg-white/[0.02] p-3 text-xs">
                  <p className="text-slate-500">Recommended action</p>
                  <p className="mt-1 text-slate-200">{titleCase(result.recommended_action)}</p>
                  <p className="mt-1 text-slate-400">Engine: {result.engine_mode} ({result.model_name})</p>
                </div>
              </div>
              {result.new_messages.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">New messages</p>
                  {result.new_messages.map((m) => (
                    <div key={m.id} className="rounded-lg border border-white/[0.06] bg-black/20 px-3 py-2 text-xs">
                      <span className="badge mr-2 border-white/10 bg-white/[0.03] text-slate-300">{titleCase(m.message_type)}</span>
                      <span className="badge mr-2 border-white/10 bg-white/[0.03] text-slate-300">{titleCase(m.delivery_status)}</span>
                      <span className="text-slate-200">{m.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Panel>
      )}

      <Panel title="Conversation history" icon={History} subtitle={`${conversation.length} stored messages for this lead.`}>
        {conversation.length === 0 ? (
          <EmptyState icon={MessageSquare} title="No messages stored" description="Conversation messages appear here after capture or a customer reply." />
        ) : (
          <div className="space-y-2">
            {conversation.map((c) => (
              <div key={c.id} className={`rounded-xl border px-3 py-2.5 text-sm ${c.direction === "inbound" ? "border-white/[0.06] bg-white/[0.02]" : "border-violet-400/20 bg-violet-500/[0.05]"}`}>
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <span className="font-semibold text-slate-300">{c.direction === "inbound" ? "Customer" : "System (simulated)"} · {titleCase(c.message_type)}</span>
                  <span>{titleCase(c.delivery_status)} · {formatDateTime(c.created_at)}</span>
                </div>
                <p className="text-slate-200">{c.message}</p>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
