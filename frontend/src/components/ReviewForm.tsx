import { useState } from "react";
import { UserCheck } from "lucide-react";
import { api } from "../services/api";
import type { LeadDetail } from "../types";
import { friendlyError, titleCase } from "../utils/format";
import { useToast } from "./Toast";
import { ActionButton } from "./ui";

export function ReviewForm({
  lead,
  onUpdated,
  heading = "Record a human review",
  className = "",
}: {
  lead: LeadDetail;
  onUpdated: (updated: LeadDetail) => void;
  heading?: string;
  className?: string;
}) {
  const toast = useToast();
  const [reviewer, setReviewer] = useState("Human reviewer");
  const [corrected, setCorrected] = useState<string>(lead.classification || "");
  const [owner, setOwner] = useState(lead.assigned_owner || "");
  const [notes, setNotes] = useState("");
  const [takeover, setTakeover] = useState(false);
  const [closeLead, setCloseLead] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!reviewer.trim()) {
      setError("Enter the reviewer name or role.");
      return;
    }
    setBusy(true);
    try {
      const payload: Record<string, unknown> = {
        reviewer: reviewer.trim(),
        reviewer_notes: notes.trim() || undefined,
        corrected_classification: corrected || undefined,
        assign_owner: owner.trim() || undefined,
        takeover,
        close_lead: closeLead,
        review_status: "resolved",
      };
      const updated = await api.reviewLead(lead.id, payload);
      onUpdated(updated);
      setNotes("");
      toast.success("Human review recorded. The original AI decision is preserved in the review history and audit log.");
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className={`space-y-3.5 ${className}`} aria-label="Human review form">
      <div>
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <UserCheck className="h-4 w-4 text-forge-violet" aria-hidden="true" />
          {heading}
        </h3>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          Original AI classification: <span className="font-medium text-slate-200">{lead.classification || "unscored"}</span>
          {lead.score !== null ? ` (${lead.score}/100)` : ""}. A correction never overwrites the original AI decision and
          never sends a message automatically.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="field-label" htmlFor={`reviewer-${lead.id}`}>Reviewer <span className="text-rose-300">*</span></label>
          <input id={`reviewer-${lead.id}`} className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={120} required />
        </div>
        <div>
          <label className="field-label" htmlFor={`corrected-${lead.id}`}>Corrected classification</label>
          <select id={`corrected-${lead.id}`} className="input" value={corrected} onChange={(e) => setCorrected(e.target.value)}>
            <option value="">No change to classification</option>
            <option value="HOT">HOT</option>
            <option value="WARM">WARM</option>
            <option value="COLD">COLD</option>
            <option value="SENSITIVE">SENSITIVE</option>
          </select>
        </div>
        <div>
          <label className="field-label" htmlFor={`owner-${lead.id}`}>Assign owner</label>
          <input id={`owner-${lead.id}`} className="input" value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="e.g. Priya · Enterprise Sales" maxLength={120} />
        </div>
        <div className="flex flex-col justify-end gap-2 pb-1">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
            <input type="checkbox" className="h-4 w-4 rounded border-white/20 bg-ink-900 accent-violet-500" checked={takeover} onChange={(e) => setTakeover(e.target.checked)} />
            Take over communication (human)
          </label>
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
            <input type="checkbox" className="h-4 w-4 rounded border-white/20 bg-ink-900 accent-violet-500" checked={closeLead} onChange={(e) => setCloseLead(e.target.checked)} />
            Close the lead after review
          </label>
        </div>
      </div>
      <div>
        <label className="field-label" htmlFor={`notes-${lead.id}`}>Reviewer notes</label>
        <textarea
          id={`notes-${lead.id}`}
          className="input min-h-[82px] resize-y"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="What did you verify? Why is the decision right or wrong? Do not include unnecessary personal data."
          maxLength={4000}
        />
      </div>
      {lead.guardrail_flags.length > 0 && (
        <p className="rounded-lg border border-violet-400/20 bg-violet-500/[0.06] px-3 py-2 text-xs leading-relaxed text-violet-100/85">
          Guardrail flags present: {lead.guardrail_flags.map((flag) => titleCase(flag.replace(/^sensitive:/, "").replace(/^prompt_injection:/, ""))).join(", ")}.
          Verify the original message before any outreach.
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-lg border border-rose-400/25 bg-rose-500/[0.07] px-3 py-2 text-xs text-rose-100">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11px] text-slate-500">Marking resolved records the reviewer, notes and timestamp.</p>
        <ActionButton type="submit" variant="primary" loading={busy}>
          Save human review
        </ActionButton>
      </div>
    </form>
  );
}
