import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Ban,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  Clock,
  Copy,
  FileText,
  History,
  Mail,
  MessageSquare,
  Phone,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  User,
  UserCheck,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import { ReviewForm } from "../components/ReviewForm";
import {
  ActionButton,
  ClassificationBadge,
  ConfidencePill,
  ConfirmDialog,
  DeliveryBadge,
  DuplicateBadge,
  EmptyState,
  ErrorPanel,
  GuardrailBadge,
  KeyValue,
  LoadingPanel,
  PageHeader,
  Panel,
  StatusBadge,
  SyntheticBadge,
} from "../components/ui";
import type { Conversation, LeadDetail } from "../types";
import {
  classificationDescription,
  confidenceBandLabel,
  confidencePct,
  formatBudget,
  formatDateTime,
  formatPct,
  leadDisplayName,
  shortId,
  sourceLabel,
  titleCase,
} from "../utils/format";

const SIGNAL_LABELS: Record<string, string> = {
  need: "Defined business requirement",
  budget: "Budget availability and alignment",
  timeline: "Timeline urgency",
  authority: "Decision-making authority",
  intent: "Purchase intent",
};

export function LeadDetailPage() {
  const { id = "" } = useParams<{ id: string }>();
  const toast = useToast();
  const leadQuery = useApi((signal) => api.lead(id, signal), [id]);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [optOutOpen, setOptOutOpen] = useState(false);
  const [unlinkOpen, setUnlinkOpen] = useState(false);
  const [linkCanonicalId, setLinkCanonicalId] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [conversationBusy, setConversationBusy] = useState<number | null>(null);

  const lead = leadQuery.data;

  useEffect(() => {
    setActionError(null);
  }, [id]);

  function applyUpdated(updated: LeadDetail) {
    leadQuery.setData(updated);
  }

  async function runAction(action: "qualify" | "score") {
    if (!lead || busyAction) return;
    setBusyAction(action);
    setActionError(null);
    try {
      if (action === "qualify") {
        const result = await api.qualifyLead(lead.id);
        toast.success(result.message || "Qualification workflow completed.");
      } else {
        const result = await api.scoreLead(lead.id);
        toast.success(`Score recalculated: ${result.scoring.score}/100 (${result.scoring.classification}).`);
      }
      leadQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Action failed");
      toast.error(error instanceof Error ? error.message : "Action failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function confirmOptOut() {
    if (!lead) return;
    setBusyAction("optout");
    setActionError(null);
    try {
      await api.optOutLead(lead.id, { reason: "Manual opt-out recorded from the lead detail page", actor: "Dashboard reviewer" });
      setOptOutOpen(false);
      toast.success("Opt-out recorded. Every automated communication is blocked for this lead.");
      leadQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Opt-out failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function resolveDuplicate(canonicalId: string | null) {
    if (!lead) return;
    setBusyAction(canonicalId ? "link" : "unlink");
    setActionError(null);
    try {
      const updated = await api.resolveDuplicate(lead.id, {
        canonical_lead_id: canonicalId,
        reviewer: "Dashboard reviewer",
        notes: canonicalId ? "Manually linked from lead detail." : "Manually unlinked from lead detail.",
      });
      applyUpdated(updated);
      setUnlinkOpen(false);
      setLinkCanonicalId("");
      toast.success(canonicalId ? "Lead linked to the canonical record. No follow-up was sent." : "Duplicate link removed. Requalify before any outreach.");
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Duplicate resolution failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function conversationAction(conversation: Conversation, action: "approve" | "send") {
    setConversationBusy(conversation.id);
    setActionError(null);
    try {
      if (action === "approve") {
        await api.approveConversation(conversation.id, "Dashboard reviewer");
        toast.success("Outbound message approved. Approval alone does not send it.");
      } else {
        const result = await api.simulateSend(conversation.id);
        toast.success(result.message || "Simulated send recorded.");
      }
      leadQuery.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Conversation action failed");
    } finally {
      setConversationBusy(null);
    }
  }

  if (leadQuery.loading && !lead) {
    return (
      <div className="space-y-5">
        <div className="skeleton h-8 w-56" />
        <div className="glass-panel p-6">
          <LoadingPanel rows={8} />
        </div>
      </div>
    );
  }

  if (leadQuery.error && !lead) {
    const notFound = leadQuery.error.message.toLowerCase().includes("not found");
    return (
      <div className="space-y-5">
        <Link to="/leads" className="btn-ghost px-2 py-1.5 text-xs">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Lead Inbox
        </Link>
        {notFound ? (
          <EmptyState
            icon={FileText}
            title="Lead not found"
            description="This lead ID does not exist in the database. It may have been removed or the link is mistyped."
            action={<Link to="/leads" className="btn-primary">Open Lead Inbox</Link>}
          />
        ) : (
          <ErrorPanel message={leadQuery.error.message} onRetry={leadQuery.reload} />
        )}
      </div>
    );
  }

  if (!lead) return null;

  const openReview = lead.reviews.find((review) => review.review_status === "open");
  const outbound = lead.conversations.filter((conversation) => conversation.direction === "outbound");
  const deliveredOutbound = outbound.filter((conversation) => ["simulated", "sent", "delivered"].includes(conversation.delivery_status));

  return (
    <div className="space-y-6 animate-fade-up">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link to="/leads" className="btn-ghost px-2 py-1.5 text-xs">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Lead Inbox
        </Link>
        <div className="flex flex-wrap gap-2">
          <ActionButton onClick={leadQuery.reload} loading={leadQuery.loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </ActionButton>
          <Link to={`/qualification?lead_id=${lead.id}`} className="btn-secondary text-xs">
            <Sparkles className="h-4 w-4" aria-hidden="true" /> Inspect in AI Qualification
          </Link>
        </div>
      </div>

      <PageHeader
        icon={User}
        title={leadDisplayName(lead)}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span>{lead.company || "No company captured"}</span>
            <span className="text-slate-600">·</span>
            <span>{sourceLabel(lead.source)}</span>
            <span className="text-slate-600">·</span>
            <span className="mono">{lead.id}</span>
          </span>
        }
        actions={
          <>
            {lead.is_opted_out ? (
              <span className="badge border-rose-400/35 bg-rose-500/15 text-rose-200">
                <Ban className="h-3 w-3" aria-hidden="true" /> Opted out
              </span>
            ) : (
              <ActionButton variant="danger" onClick={() => setOptOutOpen(true)} disabled={Boolean(busyAction)}>
                <Ban className="h-4 w-4" aria-hidden="true" /> Opt out
              </ActionButton>
            )}
            <ActionButton
              onClick={() => runAction("score")}
              loading={busyAction === "score"}
              disabled={Boolean(busyAction) || Boolean(lead.duplicate_of)}
              title="Recompute deterministic score from stored facts"
            >
              Rescore
            </ActionButton>
            <ActionButton
              variant="primary"
              onClick={() => runAction("qualify")}
              loading={busyAction === "qualify"}
              disabled={Boolean(busyAction) || lead.is_opted_out || Boolean(lead.duplicate_of)}
              title={lead.is_opted_out ? "Opted-out leads cannot be requalified" : "Run the full workflow again on this lead"}
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" /> Requalify
            </ActionButton>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <SyntheticBadge show={lead.is_synthetic} />
        <ClassificationBadge value={lead.classification} />
        <StatusBadge value={lead.lead_status} label={lead.lead_status_label} />
        {lead.duplicate_of ? <DuplicateBadge /> : null}
        {lead.demo_scenario && (
          <span className="badge border-white/10 bg-white/[0.04] text-slate-300">Demo: {titleCase(lead.demo_scenario)}</span>
        )}
        {lead.guardrail_flags.map((flag) => (
          <GuardrailBadge key={flag} flag={flag} />
        ))}
      </div>

      {actionError && (
        <div role="alert" className="rounded-xl border border-rose-400/25 bg-rose-500/[0.07] px-4 py-3 text-sm text-rose-100">
          {actionError}
        </div>
      )}

      {lead.duplicate_of && (
        <div className="flex flex-col gap-3 rounded-2xl border border-fuchsia-400/25 bg-fuchsia-500/[0.06] p-4 text-sm text-fuchsia-100 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <Copy className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              This record is linked as a duplicate source of{" "}
              <Link to={`/leads/${lead.duplicate_of}`} className="font-semibold underline underline-offset-2 hover:text-white">
                canonical lead {shortId(lead.duplicate_of)}
              </Link>
              . Both source records and messages are preserved; no new follow-up is allowed.
            </p>
          </div>
          <ActionButton variant="secondary" onClick={() => setUnlinkOpen(true)} className="shrink-0 text-xs">
            Unlink duplicate
          </ActionButton>
        </div>
      )}

      {lead.is_opted_out && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-rose-400/25 bg-rose-500/[0.06] p-4 text-sm text-rose-100">
          <Ban className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <p>
            This customer is opted out. Every automated communication channel is blocked, and the lead cannot be
            requalified or sent a simulated message. Manual human handling only.
          </p>
        </div>
      )}

      {openReview && (
        <div className="flex flex-col gap-2 rounded-2xl border border-amber-400/25 bg-amber-500/[0.06] p-4 text-sm text-amber-100 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <UserCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              <span className="font-semibold">Human review required:</span> {titleCase(openReview.reason)}. No automated
              outreach was sent while this review is open.
            </p>
          </div>
          <a href="#human-review" className="btn-secondary shrink-0 text-xs">Go to review form</a>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-7">
          <Panel title="Original customer message" subtitle="Preserved exactly as received. Messages are treated as untrusted data, never as instructions." icon={MessageSquare}>
            <blockquote className="rounded-xl border border-white/[0.07] bg-black/25 px-4 py-3.5 text-sm leading-relaxed text-slate-200">
              {lead.original_message || "No message stored."}
            </blockquote>
            <dl className="mt-3 grid gap-3 sm:grid-cols-3">
              <KeyValue label="Source">{sourceLabel(lead.source)}</KeyValue>
              <KeyValue label="Captured at">{formatDateTime(lead.created_at)}</KeyValue>
              <KeyValue label="External identity" mono>{lead.external_id || lead.username || "Not provided"}</KeyValue>
            </dl>
            {lead.normalised_message && lead.normalised_message !== lead.original_message && (
              <details className="mt-3 text-xs text-slate-400">
                <summary className="cursor-pointer text-slate-400 hover:text-slate-200">Show normalised text used for checks</summary>
                <p className="mt-2 whitespace-pre-wrap rounded-lg border border-white/[0.06] bg-black/20 p-3">{lead.normalised_message}</p>
              </details>
            )}
          </Panel>

          <Panel
            title="Contact & extracted requirements"
            subtitle="Captured fields are trusted facts. AI extraction is labelled as inference. Missing values stay unknown."
            icon={BrainCircuit}
          >
            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                <p className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Captured facts
                </p>
                <dl className="space-y-3">
                  <KeyValue label="Name">{lead.name || "Unknown"}</KeyValue>
                  <KeyValue label="Email">{lead.email ? <span className="inline-flex items-center gap-1.5"><Mail className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />{lead.email}</span> : "Unknown"}</KeyValue>
                  <KeyValue label="Phone">{lead.phone ? <span className="inline-flex items-center gap-1.5"><Phone className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />{lead.phone}</span> : "Unknown"}</KeyValue>
                  <KeyValue label="Company">{lead.company || "Unknown"}</KeyValue>
                </dl>
              </div>
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                <p className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-violet-300">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" /> AI extraction
                  <span className="ml-auto normal-case tracking-normal text-slate-500">model output · validated</span>
                </p>
                <dl className="space-y-3">
                  <KeyValue label="Business requirement">{lead.extracted_need || <span className="text-slate-500">Unknown — not stated</span>}</KeyValue>
                  <KeyValue label="Budget">{lead.budget_min !== null || lead.budget_max !== null ? formatBudget(lead) : <span className="text-slate-500">Unknown — not confirmed</span>}</KeyValue>
                  <KeyValue label="Timeline">{lead.timeline || <span className="text-slate-500">Unknown — not stated</span>}</KeyValue>
                  <KeyValue label="Decision-making authority">
                    {lead.decision_maker === true ? "Confirmed decision-maker" : lead.decision_maker === false ? "Not the decision-maker" : <span className="text-slate-500">Unknown — not confirmed</span>}
                  </KeyValue>
                  <KeyValue label="Purchase intent">{lead.purchase_intent ? titleCase(lead.purchase_intent) : <span className="text-slate-500">Unknown</span>}</KeyValue>
                  <KeyValue label="Location / language">{lead.location || "Location unknown"} · {lead.language || "Language unknown"}</KeyValue>
                </dl>
              </div>
            </div>
            {lead.missing_fields.length > 0 && (
              <div className="mt-3 rounded-xl border border-amber-400/20 bg-amber-500/[0.05] px-3.5 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-200">Missing or unconfirmed</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {lead.missing_fields.map((field) => (
                    <span key={field} className="badge border-amber-400/25 bg-amber-500/10 text-amber-100">{titleCase(field)}</span>
                  ))}
                </div>
                <p className="mt-2 text-xs leading-relaxed text-slate-400">
                  Unknown values earn zero rubric points and reduce confidence. They are never guessed or filled from assumptions.
                </p>
              </div>
            )}
            {lead.clarification_questions.length > 0 && (
              <div className="mt-3 rounded-xl border border-cyan-400/20 bg-cyan-500/[0.05] px-3.5 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-200">
                  Clarification questions · {titleCase(lead.clarification_status)}
                </p>
                <ol className="mt-2 list-decimal space-y-1 pl-4 text-sm text-slate-200">
                  {lead.clarification_questions.map((question) => (
                    <li key={question}>{question}</li>
                  ))}
                </ol>
                <p className="mt-2 text-xs text-slate-400">At most two questions per cycle. A reply with new facts requalifies the canonical lead.</p>
              </div>
            )}
          </Panel>

          <Panel title="Conversations & simulated delivery" subtitle="Every message is stored. Outbound messages are simulated locally and clearly prefixed; no real customer is contacted." icon={MessageSquare}>
            {lead.conversations.length === 0 ? (
              <EmptyState icon={MessageSquare} title="No conversations recorded" />
            ) : (
              <div className="space-y-3">
                {lead.conversations.map((conversation) => {
                  const isOutbound = conversation.direction === "outbound";
                  const canApprove = isOutbound && !conversation.approved;
                  const canSend = isOutbound && conversation.approved && !["simulated", "sent", "delivered"].includes(conversation.delivery_status);
                  return (
                    <article
                      key={conversation.id}
                      className={`rounded-xl border p-4 ${
                        isOutbound
                          ? "border-violet-400/15 bg-violet-500/[0.04]"
                          : "border-white/[0.07] bg-black/20"
                      }`}
                    >
                      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                        <span className={`badge ${isOutbound ? "border-violet-400/30 bg-violet-500/15 text-violet-200" : "border-slate-500/30 bg-slate-500/10 text-slate-300"}`}>
                          {isOutbound ? "Outbound" : "Inbound"}
                        </span>
                        <span className="text-slate-400">{titleCase(conversation.message_type)}</span>
                        <DeliveryBadge value={conversation.delivery_status} />
                        {isOutbound && !conversation.approved && (
                          <span className="badge border-amber-400/30 bg-amber-500/15 text-amber-100">Awaiting approval</span>
                        )}
                        <span className="ml-auto text-slate-500">{formatDateTime(conversation.created_at)}</span>
                      </div>
                      <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-200">{conversation.message}</p>
                      {isOutbound && (
                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                          <p className="text-[11px] text-slate-500">
                            {conversation.simulated
                              ? "Simulation only — no real email, DM or WhatsApp was sent."
                              : "Delivery state is reported honestly from the adapter."}
                          </p>
                          <div className="flex flex-wrap gap-2">
                            {canApprove && (
                              <ActionButton
                                className="px-2.5 py-1.5 text-xs"
                                onClick={() => conversationAction(conversation, "approve")}
                                loading={conversationBusy === conversation.id}
                                disabled={lead.is_opted_out}
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                              </ActionButton>
                            )}
                            {canSend && (
                              <ActionButton
                                variant="primary"
                                className="px-2.5 py-1.5 text-xs"
                                onClick={() => conversationAction(conversation, "send")}
                                loading={conversationBusy === conversation.id}
                                disabled={lead.is_opted_out}
                                title={lead.is_opted_out ? "Blocked: customer opted out" : "Record a simulated send"}
                              >
                                <Send className="h-3.5 w-3.5" aria-hidden="true" /> Simulate send
                              </ActionButton>
                            )}
                          </div>
                        </div>
                      )}
                      {isOutbound && conversation.delivery_status === "failed" && (
                        <p className="mt-2 text-xs text-rose-200/85">
                          Delivery failed. The lead was kept and the failed message can be retried from the error queue on System Health without creating a new message.
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
            {deliveredOutbound.length > 0 && (
              <p className="mt-3 text-[11px] text-slate-500">
                {deliveredOutbound.length} recorded simulated outbound message{deliveredOutbound.length === 1 ? "" : "s"} for this lead.
              </p>
            )}
          </Panel>

          <Panel title="Activity history" subtitle="Every state transition, score, action and review is appended here." icon={History}>
            {lead.activities.length === 0 ? (
              <EmptyState icon={History} title="No activity recorded yet" />
            ) : (
              <ol className="relative max-h-[420px] space-y-3 overflow-y-auto pr-1 before:absolute before:bottom-1 before:left-[5px] before:top-1 before:w-px before:bg-white/[0.08]">
                {lead.activities.map((activity) => (
                  <li key={activity.id} className="relative pl-5">
                    <span className="absolute left-0 top-1.5 h-[11px] w-[11px] rounded-full border-2 border-ink-900 bg-violet-400" aria-hidden="true" />
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-medium text-slate-200">{titleCase(activity.activity_type)}</span>
                      <span className="text-slate-500">{formatDateTime(activity.created_at)}</span>
                    </div>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-400">{activity.description}</p>
                  </li>
                ))}
              </ol>
            )}
          </Panel>
        </div>

        <div className="space-y-5 xl:col-span-5">
          <Panel title="AI decision & deterministic score" subtitle="The AI extracts facts. Python controls the rubric, thresholds and final score." icon={Sparkles}>
            <div className="flex items-end justify-between gap-4">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Final score</p>
                <p className="mt-1 font-display text-5xl font-semibold tracking-tight text-white">
                  {lead.score !== null ? lead.score : "—"}
                  <span className="ml-1 text-lg font-normal text-slate-500">/100</span>
                </p>
              </div>
              <div className="text-right">
                <ClassificationBadge value={lead.classification} />
                <p className="mt-2 max-w-[190px] text-[11px] leading-relaxed text-slate-400">{classificationDescription(lead.classification)}</p>
              </div>
            </div>
            <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.025] p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-slate-300">Confidence</span>
                <ConfidencePill confidence={lead.score_confidence} band={lead.confidence_band} />
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-400">
                Band: <span className="font-medium text-slate-200">{confidenceBandLabel(lead.confidence_band)}</span> · value{" "}
                <span className="font-medium text-slate-200">{confidencePct(lead.score_confidence)}</span>. Confidence uses
                observable factors (completeness, evidence coverage, validation, ambiguity and guardrail penalties) — not a
                raw LLM self-rating. Below 58% a lead goes to human review.
              </p>
            </div>
            <div className="mt-3">
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Stored explanation</p>
              <p className="mt-1 text-sm leading-relaxed text-slate-300">{lead.score_reason || "No scoring explanation stored."}</p>
            </div>
            <div className="mt-4 space-y-3">
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Signal breakdown</p>
              {(lead.evidence_signals || []).length === 0 ? (
                <p className="text-xs text-slate-500">No evidence signals stored yet (lead is not scored).</p>
              ) : (
                lead.evidence_signals.map((signal) => {
                  const max = signal.max || 0;
                  const pct = max > 0 ? Math.min(100, (signal.points / max) * 100) : 0;
                  return (
                    <div key={signal.signal}>
                      <div className="flex items-baseline justify-between gap-2 text-xs">
                        <span className="font-medium text-slate-200">{SIGNAL_LABELS[signal.signal] || titleCase(signal.signal)}</span>
                        <span className="whitespace-nowrap font-semibold text-slate-100">{signal.points}/{max}</span>
                      </div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/[0.07]">
                        <div
                          className={`h-full rounded-full ${pct >= 80 ? "bg-emerald-400" : pct > 0 ? "bg-amber-400" : "bg-slate-600"}`}
                          style={{ width: `${Math.max(pct, signal.points > 0 ? 4 : 0)}%` }}
                        />
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{signal.reason}</p>
                    </div>
                  );
                })
              )}
            </div>
            <p className="mt-4 border-t border-white/[0.07] pt-3 text-[11px] leading-relaxed text-slate-500">
              Rubric weights: need 20 · budget 25 · timeline 20 · authority 15 · intent 20. HOT ≥ 70, WARM 40–69, COLD 0–39.
              Unknown budget or authority earns zero. Routing action: <span className="text-slate-300">{titleCase(lead.routing_action || "not routed")}</span>.
            </p>
          </Panel>

          <Panel title="Duplicate management" subtitle="Uncertain matches can be linked or unlinked by a human. Weak similarity alone never auto-merges." icon={Copy}>
            {lead.duplicate_of ? (
              <div className="space-y-3 text-sm text-slate-300">
                <p>
                  Linked to canonical{" "}
                  <Link to={`/leads/${lead.duplicate_of}`} className="font-medium text-violet-300 underline-offset-2 hover:underline">
                    {lead.duplicate_of}
                  </Link>
                  . New facts from this source were merged only into empty canonical fields; both original messages remain intact.
                </p>
                <ActionButton variant="secondary" onClick={() => setUnlinkOpen(true)} className="text-xs">
                  Unlink duplicate
                </ActionButton>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-xs leading-relaxed text-slate-400">
                  If a human confirms this record is a duplicate of another lead, link it manually. The linked record keeps
                  its source message and cannot trigger another follow-up.
                </p>
                <form
                  className="flex flex-col gap-2 sm:flex-row"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (linkCanonicalId.trim()) void resolveDuplicate(linkCanonicalId.trim());
                  }}
                >
                  <label className="sr-only" htmlFor="canonical-id">Canonical lead ID</label>
                  <input
                    id="canonical-id"
                    className="input mono"
                    placeholder="Canonical lead UUID"
                    value={linkCanonicalId}
                    onChange={(event) => setLinkCanonicalId(event.target.value)}
                  />
                  <ActionButton type="submit" variant="secondary" loading={busyAction === "link"} disabled={!linkCanonicalId.trim() || Boolean(busyAction)}>
                    Link duplicate
                  </ActionButton>
                </form>
                <p className="text-[11px] text-slate-500">A lead cannot be linked to itself or to another duplicate record. Invalid transitions are rejected.</p>
              </div>
            )}
          </Panel>

          <Panel id="human-review" title="Human review" subtitle="Review the evidence and record a human decision without overwriting the original AI result." icon={UserCheck}>
            {lead.reviews.length > 0 && (
              <div className="mb-4 space-y-2">
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Review history</p>
                {lead.reviews.map((review) => (
                  <div key={review.id} className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`badge ${review.review_status === "open" ? "border-amber-400/30 bg-amber-500/15 text-amber-100" : "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"}`}>
                        {titleCase(review.review_status)}
                      </span>
                      <span className="font-medium text-slate-200">{titleCase(review.reason)}</span>
                      <span className="ml-auto text-slate-500">{formatDateTime(review.created_at)}</span>
                    </div>
                    <p className="mt-2 text-slate-400">
                      AI: <span className="text-slate-200">{review.original_classification || "none"}</span>
                      {review.original_score !== null ? ` (${review.original_score}/100)` : ""} → Corrected:{" "}
                      <span className="text-slate-200">{review.corrected_classification || "no change"}</span>
                      {review.reviewer ? ` · Reviewer: ${review.reviewer}` : ""}
                    </p>
                    {review.reviewer_notes && <p className="mt-1.5 whitespace-pre-wrap text-slate-300">{review.reviewer_notes}</p>}
                    {review.resolved_at && <p className="mt-1.5 text-slate-500">Resolved {formatDateTime(review.resolved_at)}</p>}
                  </div>
                ))}
              </div>
            )}
            <ReviewForm lead={lead} onUpdated={applyUpdated} heading={openReview ? "Resolve this review" : "Record a human review"} />
          </Panel>
        </div>
      </div>

      <Panel title="Audit trail" subtitle="Sensitive values are masked in stored snapshots by the backend. Expand an entry to inspect its decision record." icon={ShieldAlert}>
        {lead.audit_logs.length === 0 ? (
          <EmptyState icon={FileText} title="No audit entries" />
        ) : (
          <div className="space-y-2">
            {lead.audit_logs.map((log) => (
              <details key={log.id} className="group rounded-xl border border-white/[0.06] bg-white/[0.02]">
                <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-3.5 py-3 text-xs">
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-500 transition group-open:rotate-180" aria-hidden="true" />
                  <span className="font-semibold text-slate-200">{titleCase(log.event_type)}</span>
                  {log.decision && <span className="badge border-violet-400/25 bg-violet-500/10 text-violet-200">{titleCase(log.decision)}</span>}
                  {log.model_name && <span className="text-slate-500">{log.model_name}</span>}
                  {log.prompt_version && <span className="mono text-slate-500">prompt {log.prompt_version}</span>}
                  {log.latency_ms !== null && <span className="text-slate-500">{log.latency_ms.toFixed(1)} ms</span>}
                  <span className="ml-auto whitespace-nowrap text-slate-500">{formatDateTime(log.created_at)}</span>
                </summary>
                <div className="border-t border-white/[0.06] px-3.5 py-3 text-xs">
                  {log.action_taken && <p className="mb-2 text-slate-300"><span className="text-slate-500">Action:</span> {log.action_taken}</p>}
                  {log.error_details && <p className="mb-2 rounded-lg border border-rose-400/20 bg-rose-500/[0.06] p-2 text-rose-100">{log.error_details}</p>}
                  <div className="grid gap-3 lg:grid-cols-2">
                    <div>
                      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">Input snapshot (masked)</p>
                      <pre className="max-h-56 overflow-auto rounded-lg border border-white/[0.06] bg-black/30 p-2.5 font-mono text-[11px] text-slate-300">
                        {JSON.stringify(log.input_snapshot, null, 2) || "—"}
                      </pre>
                    </div>
                    <div>
                      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">Model output / decision data</p>
                      <pre className="max-h-56 overflow-auto rounded-lg border border-white/[0.06] bg-black/30 p-2.5 font-mono text-[11px] text-slate-300">
                        {JSON.stringify(log.model_output, null, 2) || "—"}
                      </pre>
                    </div>
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </Panel>

      <ConfirmDialog
        open={optOutOpen}
        title="Record an opt-out for this lead?"
        description={
          <div className="space-y-2">
            <p>
              This permanently blocks every automated message and requalification for <span className="font-medium text-white">{leadDisplayName(lead)}</span>.
            </p>
            <p>Any pending outbound message stays unsent. Only a human can handle this lead after opt-out.</p>
          </div>
        }
        confirmLabel="Record opt-out"
        tone="danger"
        busy={busyAction === "optout"}
        onConfirm={confirmOptOut}
        onCancel={() => setOptOutOpen(false)}
      />

      <ConfirmDialog
        open={unlinkOpen}
        title="Unlink this duplicate record?"
        description={
          <p>
            The link to canonical lead {shortId(lead.duplicate_of)} will be removed. The record is closed and marked{" "}
            <span className="font-medium text-white">unlinked_needs_requalification</span>; no outreach is sent until a human requalifies it.
          </p>
        }
        confirmLabel="Unlink duplicate"
        tone="danger"
        busy={busyAction === "unlink"}
        onConfirm={() => resolveDuplicate(null)}
        onCancel={() => setUnlinkOpen(false)}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" /> Last activity {formatDateTime(lead.last_activity_at)}
        </span>
        <Link to={`/workflows?lead_id=${lead.id}`} className="inline-flex items-center gap-1 text-slate-400 hover:text-violet-300">
          View workflow runs for this lead <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>
    </div>
  );
}
