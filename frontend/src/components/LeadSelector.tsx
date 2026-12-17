import type { Lead } from "../types";
import { leadDisplayName, shortId, sourceLabel } from "../utils/format";

export function LeadSelector({
  leads,
  value,
  onChange,
  loading,
  id = "lead-selector",
  label = "Select a lead",
}: {
  leads: Lead[];
  value: string;
  onChange: (leadId: string) => void;
  loading?: boolean;
  id?: string;
  label?: string;
}) {
  return (
    <div className="min-w-[240px] flex-1">
      <label htmlFor={id} className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">
        {label}
      </label>
      <select
        id={id}
        className="input"
        value={value}
        disabled={loading || leads.length === 0}
        onChange={(event) => onChange(event.target.value)}
      >
        {leads.length === 0 && <option value="">{loading ? "Loading leads…" : "No leads available"}</option>}
        {leads.map((lead) => (
          <option key={lead.id} value={lead.id}>
            {leadDisplayName(lead)} · {sourceLabel(lead.source)} · {lead.classification || "unscored"} · {shortId(lead.id)}
          </option>
        ))}
      </select>
    </div>
  );
}
