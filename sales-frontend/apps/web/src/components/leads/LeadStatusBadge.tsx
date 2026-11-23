import { cn } from "@/lib/utils";
import type { LeadStatus } from "@/lib/types";

const STATUS_STYLES: Record<LeadStatus, string> = {
  new: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  invalid_email: "bg-red-500/15 text-red-400 border-red-500/30",
  ready: "bg-sky-500/15 text-sky-400 border-sky-500/30",
  drafted: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  pending_approval: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  sent: "bg-indigo-500/15 text-indigo-400 border-indigo-500/30",
  replied: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  bounced: "bg-red-500/15 text-red-400 border-red-500/30",
  do_not_contact: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  closed: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  converted: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  awaiting_decision: "bg-amber-500/15 text-amber-400 border-amber-500/30",
};

const STATUS_LABELS: Record<LeadStatus, string> = {
  new: "New",
  invalid_email: "Invalid email",
  ready: "Ready",
  drafted: "Drafted",
  pending_approval: "Pending approval",
  sent: "Sent",
  replied: "Replied",
  bounced: "Bounced",
  do_not_contact: "Do not contact",
  closed: "Closed",
  converted: "Converted to deal",
  awaiting_decision: "Needs your decision",
};

export function LeadStatusBadge({ status }: { status: LeadStatus }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        STATUS_STYLES[status]
      )}
    >
      {STATUS_LABELS[status]}
    </span>
  );
}
