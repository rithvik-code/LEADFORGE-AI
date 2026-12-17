import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  CheckCircle2,
  Clock,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { ReviewForm } from "../components/ReviewForm";
import {
  ActionButton,
  ClassificationBadge,
  ConfidencePill,
  EmptyState,
  ErrorPanel,
  GuardrailBadge,
  LoadingPanel,
  PageHeader,
  Panel,
  StatusBadge,
  SyntheticBadge,
} from "../components/ui";
import type { LeadDetail, Review } from "../types";
import { confidencePct, formatBudget, formatDateTime, leadDisplayName, shortId, titleCase } from "../utils/format";

type ReviewFilter = "open" | "resolved" | "all";

export function HumanReviewPage() {
  const [filter, setFilter] = useState<ReviewFilter>("open");
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  const reviewsQuery = useApi(
    (signal) =>
      api.reviews(
        {
          status: filter === "all" ? undefined : filter,
          page,
          page_size: 30,
        },
        signal,
      ),
    [filter, page],
  );

  const items: Review[] = reviewsQuery.data?.items || [];

  useEffect(() => {
    if (items.length === 0) {
      setSelectedLeadId(null);
      return;
    }
    if (!selectedLeadId || !items.some((item) => item.lead_id === selectedLeadId)) {
      setSelectedLeadId(items[0].lead_id);
    }
  }, [items, selectedLeadId]);

  const leadQuery = useApi(
    (signal) => (selectedLeadId ? api.lead(selectedLeadId, signal) : Promise.resolve(null)),
    [selectedLeadId],
  );
  const lead: LeadDetail | null = leadQuery.data;
  const selectedReview = items.find((item) => item.lead_id === selectedLeadId);

  function handleFilter(next: ReviewFilter) {
    setFilter(next);
    setPage(1);
    setSelectedLeadId(null);
  }

  function handleUpdated(updated: LeadDetail) {
    leadQuery.setData(updated);
    reviewsQuery.reload();
    window.dispatchEvent(new Event("leadforge:refresh"));
  }

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={UserCheck}
        title="Human Review"
        subtitle="Sensitive cases, prompt-injection indicators and low-confidence leads wait here for a human. Review the original message and evidence, then correct, assign and resolve without overwriting the AI record."
        actions={
          <>
            <ActionButton onClick={() => { reviewsQuery.reload(); leadQuery.reload(); }} loading={reviewsQuery.loading || leadQuery.loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh queue
            </ActionButton>
            <div className="flex rounded-xl border border-white/[0.08] bg-black/20 p-1" role="tablist" aria-label="Review status filter">
              {(["open", "resolved", "all"] as ReviewFilter[]).map((value) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={filter === value}
                  onClick={() => handleFilter(value)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    filter === value ? "bg-violet-500/20 text-white shadow-[inset_0_0_0_1px_rgba(168,85,247,0.3)]" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {titleCase(value)}
                </button>
              ))}
            </div>
          </>
        }
      />

      <div className="grid gap-5 xl:grid-cols-12">
        <Panel
          className="xl:col-span-4"
          title="Review queue"
          subtitle={reviewsQuery.data ? `${reviewsQuery.data.open_count ?? 0} open review${(reviewsQuery.data.open_count ?? 0) === 1 ? "" : "s"} across the platform.` : "Loading queue…"}
          icon={UserCheck}
        >
          {reviewsQuery.error && !reviewsQuery.data ? (
            <ErrorPanel message={reviewsQuery.error.message} onRetry={reviewsQuery.reload} />
          ) : reviewsQuery.loading && !reviewsQuery.data ? (
            <LoadingPanel rows={5} />
          ) : items.length === 0 ? (
            <EmptyState
              icon={CheckCircle2}
              title={filter === "open" ? "The open queue is empty" : filter === "resolved" ? "No resolved reviews yet" : "No human reviews yet"}
              description={
                filter === "open"
                  ? "Sensitive cases, prompt-injection flags and low-confidence leads appear here automatically. You can also open any lead and record a manual review."
                  : "Switch the filter to see other review records."
              }
              action={
                filter !== "all" ? (
                  <button type="button" className="btn-secondary" onClick={() => handleFilter("all")}>View all reviews</button>
                ) : (
                  <Link to="/leads" className="btn-primary">Open Lead Inbox</Link>
                )
              }
            />
          ) : (
            <ul className="space-y-2">
              {items.map((review) => {
                const active = review.lead_id === selectedLeadId;
                return (
                  <li key={review.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedLeadId(review.lead_id)}
                      className={`w-full rounded-xl border p-3.5 text-left transition ${
                        active ? "border-violet-400/40 bg-violet-500/[0.1]" : "border-white/[0.06] bg-white/[0.02] hover:border-white/15"
                      }`}
                      aria-pressed={active}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-semibold text-slate-100">{review.lead_name || review.lead_company || `Lead ${shortId(review.lead_id)}`}</span>
                        <SyntheticBadge show={review.is_synthetic} />
                        <span className={`badge ml-auto ${review.review_status === "open" ? "border-amber-400/30 bg-amber-500/15 text-amber-100" : "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"}`}>
                          {titleCase(review.review_status)}
                        </span>
                      </div>
                      <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                        <span className="font-medium text-violet-200">{titleCase(review.reason)}</span>
                        <ClassificationBadge value={review.lead_classification} />
                        {review.lead_status === "OPTED_OUT" && <span className="badge border-rose-400/30 bg-rose-500/15 text-rose-200"><Ban className="h-3 w-3" aria-hidden="true" /> Opted out</span>}
                      </p>
                      <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-500">
                        <Clock className="h-3 w-3" aria-hidden="true" /> {formatDateTime(review.created_at)}
                        <span className="ml-auto">AI: {review.original_classification || "none"}{review.original_score !== null ? ` (${review.original_score})` : ""}</span>
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {reviewsQuery.data && reviewsQuery.data.pages > 1 && (
            <div className="mt-3 flex items-center justify-between text-xs text-slate-400">
              <span>Page {reviewsQuery.data.page} of {reviewsQuery.data.pages}</span>
              <div className="flex gap-2">
                <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button>
                <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" disabled={page >= reviewsQuery.data.pages} onClick={() => setPage((value) => value + 1)}>Next</button>
              </div>
            </div>
          )}
        </Panel>

        <div className="space-y-5 xl:col-span-8">
          {!selectedLeadId ? (
            <Panel>
              <EmptyState
                icon={UserCheck}
                title="Select a review from the queue"
                description="Choose a review on the left to inspect the original customer message, AI extraction, scoring evidence and guardrail flags before deciding."
              />
            </Panel>
          ) : leadQuery.error && !lead ? (
            <ErrorPanel message={leadQuery.error.message} onRetry={leadQuery.reload} />
          ) : leadQuery.loading && !lead ? (
            <div className="glass-panel p-5"><LoadingPanel rows={8} /></div>
          ) : lead ? (
            <>
              <Panel
                title={`Review context · ${leadDisplayName(lead)}`}
                subtitle={selectedReview ? `Escalated because: ${titleCase(selectedReview.reason)} · lead status ${titleCase(lead.lead_status)}` : `Lead status ${titleCase(lead.lead_status)}`}
                icon={MessageSquare}
                action={
                  <Link to={`/leads/${lead.id}`} className="btn-secondary text-xs">
                    Full lead detail <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                }
              >
                <div className="flex flex-wrap items-center gap-2">
                  <ClassificationBadge value={lead.classification} />
                  <StatusBadge value={lead.lead_status} label={lead.lead_status_label} />
                  <SyntheticBadge show={lead.is_synthetic} />
                  {lead.lead_status === "OPTED_OUT" && <span className="badge border-rose-400/30 bg-rose-500/15 text-rose-200"><Ban className="h-3 w-3" aria-hidden="true" /> Opted out</span>}
                  {lead.guardrail_flags.map((flag) => <GuardrailBadge key={flag} flag={flag} />)}
                  <span className="ml-auto text-xs text-slate-400">Score <span className="font-semibold text-white">{lead.score !== null ? `${lead.score}/100` : "—"}</span></span>
                </div>

                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Original message (untrusted input)</p>
                    <blockquote className="mt-2 rounded-xl border border-white/[0.07] bg-black/25 p-3.5 text-sm leading-relaxed text-slate-200">
                      {lead.original_message || "No message stored."}
                    </blockquote>
                    {lead.score_confidence !== null && (
                      <div className="mt-2.5">
                        <ConfidencePill confidence={lead.score_confidence} band={lead.confidence_band} />
                        <p className="mt-1 text-[11px] text-slate-500">Confidence {confidencePct(lead.score_confidence)} — below the threshold triggers human review.</p>
                      </div>
                    )}
                  </div>
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">AI extraction & evidence</p>
                    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                      <div><dt className="text-slate-500">Need</dt><dd className="mt-0.5 text-slate-200">{lead.extracted_need || "Unknown"}</dd></div>
                      <div><dt className="text-slate-500">Budget</dt><dd className="mt-0.5 text-slate-200">{formatBudget(lead)}</dd></div>
                      <div><dt className="text-slate-500">Timeline</dt><dd className="mt-0.5 text-slate-200">{lead.timeline || "Unknown"}</dd></div>
                      <div><dt className="text-slate-500">Decision-maker</dt><dd className="mt-0.5 text-slate-200">{lead.decision_maker === true ? "Yes" : lead.decision_maker === false ? "No" : "Unknown"}</dd></div>
                    </dl>
                    <p className="mt-2.5 rounded-lg border border-white/[0.06] bg-white/[0.02] p-2.5 text-xs leading-relaxed text-slate-300">
                      <span className="font-medium text-slate-100">Why this decision:</span> {lead.score_reason || "No scoring explanation stored."}
                    </p>
                    {lead.missing_fields.length > 0 && (
                      <p className="mt-2 text-xs text-slate-400">Missing: {lead.missing_fields.map(titleCase).join(", ")}</p>
                    )}
                    {lead.guardrail_flags.length > 0 && (
                      <p className="mt-2 inline-flex items-start gap-1.5 rounded-lg border border-violet-400/20 bg-violet-500/[0.06] px-2.5 py-2 text-[11px] leading-relaxed text-violet-100/85">
                        <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                        Guardrails flagged this message. The deterministic score ignored any embedded instructions; a human must verify before any outreach.
                      </p>
                    )}
                  </div>
                </div>
              </Panel>

              <Panel id="review-form" title="Review decision" subtitle="Corrections are recorded as human overrides; the original AI classification stays in the review row and audit trail." icon={UserCheck}>
                {lead.reviews.length > 0 && (
                  <div className="mb-4 grid gap-2 sm:grid-cols-2">
                    {lead.reviews.slice(0, 4).map((review) => (
                      <div key={review.id} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`badge ${review.review_status === "open" ? "border-amber-400/30 bg-amber-500/15 text-amber-100" : "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"}`}>{titleCase(review.review_status)}</span>
                          <span className="font-medium text-slate-200">{titleCase(review.reason)}</span>
                          <span className="ml-auto text-slate-500">{formatDateTime(review.created_at)}</span>
                        </div>
                        <p className="mt-2 text-slate-400">
                          AI {review.original_classification || "none"} → corrected {review.corrected_classification || "no change"}
                          {review.reviewer ? ` · ${review.reviewer}` : ""}
                        </p>
                        {review.reviewer_notes && <p className="mt-1 text-slate-300">{review.reviewer_notes}</p>}
                      </div>
                    ))}
                  </div>
                )}
                <ReviewForm lead={lead} onUpdated={handleUpdated} heading={lead.reviews.some((review) => review.review_status === "open") ? "Resolve selected review" : "Record a manual review"} />
              </Panel>

              {lead.conversations.length > 0 && (
                <Panel title="Conversation snapshot" subtitle="What the customer sent and whether anything was outbound. No automated outreach runs while a review is open." icon={MessageSquare}>
                  <div className="space-y-2.5">
                    {lead.conversations.map((conversation) => (
                      <div key={conversation.id} className="rounded-xl border border-white/[0.06] bg-black/20 p-3">
                        <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                          <span className="badge border-white/10 bg-white/[0.04] text-slate-300">{titleCase(conversation.direction)}</span>
                          <span>{titleCase(conversation.message_type)}</span>
                          <span>{titleCase(conversation.delivery_status)}</span>
                          <span className="ml-auto">{formatDateTime(conversation.created_at)}</span>
                        </div>
                        <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-300">{conversation.message}</p>
                      </div>
                    ))}
                  </div>
                </Panel>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
