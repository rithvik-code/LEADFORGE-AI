import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Ban,
  CheckCircle2,
  Filter,
  MessageSquare,
  RefreshCw,
  Send,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import {
  ActionButton,
  ClassificationBadge,
  DeliveryBadge,
  EmptyState,
  ErrorPanel,
  PageHeader,
  Pagination,
  Panel,
  StatusBadge,
  SyntheticBadge,
} from "../components/ui";
import type { Conversation } from "../types";
import { formatDateTime, leadDisplayName, sourceLabel, titleCase } from "../utils/format";

export function ConversationsPage() {
  const toast = useToast();
  const [direction, setDirection] = useState("");
  const [delivery, setDelivery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const conversations = useApi(
    (signal) =>
      api.conversations(
        {
          direction: direction || undefined,
          delivery_status: delivery || undefined,
          page,
          page_size: pageSize,
        },
        signal,
      ),
    [direction, delivery, page, pageSize],
  );

  async function handleAction(conversation: Conversation, action: "approve" | "send") {
    setBusyId(conversation.id);
    setActionError(null);
    try {
      if (action === "approve") {
        await api.approveConversation(conversation.id, "Conversations reviewer");
        toast.success("Message approved. It is not sent until a simulated send is recorded.");
      } else {
        const result = await api.simulateSend(conversation.id);
        toast.success(result.message || "Simulated send recorded.");
      }
      conversations.reload();
      window.dispatchEvent(new Event("leadforge:refresh"));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Action failed");
      toast.error(error instanceof Error ? error.message : "Action failed");
    } finally {
      setBusyId(null);
    }
  }

  const data = conversations.data;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={MessageSquare}
        title="Conversations"
        subtitle="Every inbound message and approved outbound follow-up. Outbound delivery is simulated locally and labelled — no real customer is contacted."
        actions={
          <ActionButton onClick={conversations.reload} loading={conversations.loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </ActionButton>
        }
      />

      {actionError && (
        <div role="alert" className="rounded-xl border border-rose-400/25 bg-rose-500/[0.07] px-4 py-3 text-sm text-rose-100">
          {actionError}
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <Panel
          className="xl:col-span-8"
          title="Message history"
          subtitle="Inbound messages are preserved; generated outbound messages stay visible even when pending approval or failed."
          icon={MessageSquare}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <Filter className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
              <label className="sr-only" htmlFor="conv-direction">Direction</label>
              <select id="conv-direction" className="input w-auto py-1.5 text-xs" value={direction} onChange={(e) => { setDirection(e.target.value); setPage(1); }}>
                <option value="">All directions</option>
                <option value="inbound">Inbound</option>
                <option value="outbound">Outbound</option>
              </select>
              <label className="sr-only" htmlFor="conv-delivery">Delivery status</label>
              <select id="conv-delivery" className="input w-auto py-1.5 text-xs" value={delivery} onChange={(e) => { setDelivery(e.target.value); setPage(1); }}>
                <option value="">All delivery states</option>
                <option value="pending_approval">Pending approval</option>
                <option value="simulated">Simulated</option>
                <option value="failed">Failed</option>
                <option value="received">Received</option>
              </select>
            </div>
          }
        >
          {conversations.error && !data ? (
            <ErrorPanel message={conversations.error.message} onRetry={conversations.reload} />
          ) : conversations.loading && !data ? (
            <div className="space-y-3">
              {Array.from({ length: 6 }).map((_, index) => (
                <div key={index} className="skeleton h-24 w-full" />
              ))}
            </div>
          ) : !data || data.items.length === 0 ? (
            <EmptyState
              icon={MessageSquare}
              title={direction || delivery ? "No conversations match these filters" : "No conversations yet"}
              description={
                direction || delivery
                  ? "Clear or change the filters to see other messages."
                  : "Capture a lead from the Lead Inbox simulator; inbound messages and any generated follow-ups appear here."
              }
              action={
                direction || delivery ? (
                  <button type="button" className="btn-secondary" onClick={() => { setDirection(""); setDelivery(""); setPage(1); }}>Clear filters</button>
                ) : (
                  <Link to="/leads" className="btn-primary">Open Lead Inbox</Link>
                )
              }
            />
          ) : (
            <>
              <div className="space-y-3">
                {data.items.map((conversation) => {
                  const isOutbound = conversation.direction === "outbound";
                  const canApprove = isOutbound && !conversation.approved;
                  const canSend = isOutbound && conversation.approved && !["simulated", "sent", "delivered"].includes(conversation.delivery_status);
                  const delivered = isOutbound && ["simulated", "sent", "delivered"].includes(conversation.delivery_status);
                  return (
                    <article
                      key={conversation.id}
                      className={`rounded-2xl border p-4 ${isOutbound ? "border-violet-400/15 bg-violet-500/[0.035]" : "border-white/[0.07] bg-black/20"}`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex min-w-0 flex-wrap items-center gap-2">
                          <Link to={`/leads/${conversation.lead_id}`} className="truncate text-sm font-semibold text-slate-100 hover:text-violet-200">
                            {conversation.lead_name || conversation.lead_company || conversation.lead_email || `Lead ${conversation.lead_id.slice(0, 8)}`}
                          </Link>
                          <SyntheticBadge show={conversation.is_synthetic} />
                          <ClassificationBadge value={conversation.lead_classification} />
                          {conversation.lead_status && <StatusBadge value={conversation.lead_status} />}
                        </div>
                        <span className="text-[11px] text-slate-500">{formatDateTime(conversation.created_at)}</span>
                      </div>

                      <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs">
                        <span className={`badge ${isOutbound ? "border-violet-400/30 bg-violet-500/15 text-violet-200" : "border-slate-500/30 bg-slate-500/10 text-slate-300"}`}>
                          {isOutbound ? "Outbound" : "Inbound"}
                        </span>
                        <span className="text-slate-400">{titleCase(conversation.message_type)}</span>
                        <DeliveryBadge value={conversation.delivery_status} />
                        {isOutbound && !conversation.approved && <span className="badge border-amber-400/30 bg-amber-500/15 text-amber-100">Awaiting approval</span>}
                        {conversation.is_opted_out && (
                          <span className="badge border-rose-400/30 bg-rose-500/15 text-rose-200">
                            <Ban className="h-3 w-3" aria-hidden="true" /> Lead opted out
                          </span>
                        )}
                        {conversation.assigned_owner && (
                          <span className="inline-flex items-center gap-1 text-slate-400">
                            <UserCheck className="h-3 w-3" aria-hidden="true" /> {conversation.assigned_owner}
                          </span>
                        )}
                      </div>

                      <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-200">{conversation.message}</p>

                      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.06] pt-3">
                        <p className="text-[11px] leading-relaxed text-slate-500">
                          {isOutbound
                            ? conversation.simulated
                              ? "Simulated message stored in the local outbox. No real email, DM or WhatsApp was sent."
                              : "Delivery state reported by the configured adapter."
                            : "Inbound message as received from the customer."}
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          {canApprove && (
                            <ActionButton
                              className="px-2.5 py-1.5 text-xs"
                              onClick={() => handleAction(conversation, "approve")}
                              loading={busyId === conversation.id}
                              disabled={Boolean(busyId) || Boolean(conversation.is_opted_out)}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                            </ActionButton>
                          )}
                          {canSend && (
                            <ActionButton
                              variant="primary"
                              className="px-2.5 py-1.5 text-xs"
                              onClick={() => handleAction(conversation, "send")}
                              loading={busyId === conversation.id}
                              disabled={Boolean(busyId) || Boolean(conversation.is_opted_out)}
                              title={conversation.is_opted_out ? "Blocked: customer opted out" : "Record simulated send"}
                            >
                              <Send className="h-3.5 w-3.5" aria-hidden="true" /> Simulate send
                            </ActionButton>
                          )}
                          {delivered && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Recorded
                            </span>
                          )}
                          <Link to={`/leads/${conversation.lead_id}`} className="btn-ghost px-2.5 py-1.5 text-xs">
                            Lead <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </Link>
                        </div>
                      </div>
                      {isOutbound && conversation.delivery_status === "failed" && (
                        <p className="mt-2 text-xs leading-relaxed text-rose-200/85">
                          Delivery failed. The lead and this failed message were preserved. Retry the queued error in{" "}
                          <Link to="/system" className="underline underline-offset-2 hover:text-white">System Health</Link>{" "}
                          — the retry reuses this message instead of creating a new one.
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>
              <Pagination
                page={data.page}
                pages={data.pages}
                total={data.total}
                pageSize={pageSize}
                onPage={setPage}
                onPageSize={(size) => { setPageSize(size); setPage(1); }}
              />
            </>
          )}
        </Panel>

        <div className="space-y-5 xl:col-span-4">
          <Panel title="Human takeover & opt-out" subtitle="How the platform keeps communication safe." icon={ShieldAlert}>
            <ul className="space-y-3 text-sm leading-relaxed text-slate-300">
              <li className="flex gap-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-400" aria-hidden="true" />
                <span><span className="font-medium text-slate-100">Human takeover is explicit.</span> A reviewer takes over communication from the lead detail or Human Review page; this never auto-triggers outreach.</span>
              </li>
              <li className="flex gap-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-400" aria-hidden="true" />
                <span><span className="font-medium text-slate-100">Opt-out beats every action.</span> Opted-out leads block approval, simulated send and requalification before any delivery adapter is called.</span>
              </li>
              <li className="flex gap-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" aria-hidden="true" />
                <span><span className="font-medium text-slate-100">Three messages maximum.</span> Automated outbound messages are capped per lead (configurable) and every attempt is stored with an idempotency key.</span>
              </li>
              <li className="flex gap-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" aria-hidden="true" />
                <span><span className="font-medium text-slate-100">Approval mode.</span> When auto-send is off, generated messages wait as <span className="mono text-amber-200">pending_approval</span>. Approve first, then simulate send.</span>
              </li>
            </ul>
          </Panel>
          <Panel title="Template safety" subtitle="Constrained generation rules for follow-ups." icon={CheckCircle2}>
            <ul className="space-y-2 text-xs leading-relaxed text-slate-400">
              <li>• Hot: approved consultation invitation with the configured booking URL — never invents availability.</li>
              <li>• Warm: personalised follow-up with at most two questions about genuinely missing information.</li>
              <li>• Cold: parked for nurture; no aggressive follow-up is generated.</li>
              <li>• No invented pricing, discounts or business commitments.</li>
              <li>• Every outbound message is prefixed <span className="mono text-cyan-300">[SIMULATED EMAIL]</span> or <span className="mono text-cyan-300">[SIMULATED INSTAGRAM DM]</span>.</li>
            </ul>
            <p className="mt-3 text-[11px] text-slate-500">Channels in scope: {sourceLabel("website")} and {sourceLabel("instagram")}. Delivery adapter interface is pluggable for a future sandbox.</p>
          </Panel>
        </div>
      </div>
    </div>
  );
}
