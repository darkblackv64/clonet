"use client";

import { ArrowRightLeft, UserMinus, UserPlus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import {
  ORG_FUNCTIONS,
  type Deal,
  type DealMember,
  type Handoff,
  type OrgFunction,
  type OrgMemberInfo,
} from "@/lib/types";

const SELECT_CLASS =
  "h-8 min-w-0 flex-1 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-sm text-[var(--text-primary)] outline-none focus-visible:ring-[3px] focus-visible:ring-[var(--accent-primary)]/30";

function functionLabel(value: OrgFunction | null | undefined): string {
  if (!value) return "";
  return ORG_FUNCTIONS.find((f) => f.value === value)?.label ?? value;
}

function nameOf(email: string | null | undefined): string {
  return email ? email.split("@")[0] : "Teammate";
}

export interface ProjectTeamPanelProps {
  deal: Deal;
  /** Called after a change that affects the deal itself (role, owner). */
  onChanged: () => void;
}

export function ProjectTeamPanel({ deal, onChanged }: ProjectTeamPanelProps) {
  const [members, setMembers] = useState<DealMember[]>([]);
  const [roster, setRoster] = useState<OrgMemberInfo[]>([]);
  const [handoffs, setHandoffs] = useState<Handoff[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [addId, setAddId] = useState("");
  const [handoffId, setHandoffId] = useState("");
  const [note, setNote] = useState("");
  const [showHandoff, setShowHandoff] = useState(false);
  const [busy, setBusy] = useState(false);

  const isOwner = deal.my_role === "owner";

  const load = useCallback(async () => {
    try {
      const [m, h, org] = await Promise.all([
        apiClient.deals.members(deal.id),
        apiClient.deals.handoffs(deal.id),
        apiClient.org.get(),
      ]);
      setMembers(m);
      setHandoffs(h);
      setRoster(org.members);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the team.");
    }
  }, [deal.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = async (action: () => Promise<unknown>, after?: () => void) => {
    setBusy(true);
    try {
      await action();
      await load();
      after?.();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  const onProject = new Set(members.map((m) => m.user_id));
  const addable = roster.filter((r) => !onProject.has(r.user_id));
  const handoffTargets = roster.filter((r) => !r.is_me);
  const emailById = new Map(roster.map((r) => [r.user_id, r.email]));

  return (
    <section className="mt-6 rounded-lg border border-[var(--border-default)] p-4">
      <h2 className="mb-3 text-sm font-medium text-[var(--text-primary)]">
        Team on this project
      </h2>
      {error && <ErrorBanner message={error} className="mb-3" />}

      <ul className="space-y-2">
        {members.map((m) => (
          <li key={m.user_id} className="flex items-center gap-2 text-sm">
            <span className="min-w-0 flex-1 truncate text-[var(--text-primary)]">
              {nameOf(m.email)}
              {m.is_me && (
                <span className="ml-1 text-xs text-[var(--text-secondary)]">
                  (you)
                </span>
              )}
              {m.function && (
                <span className="ml-2 text-xs text-[var(--text-secondary)]">
                  {functionLabel(m.function)}
                </span>
              )}
            </span>
            <span className="text-xs capitalize text-[var(--text-secondary)]">
              {m.role}
            </span>
            {m.role !== "owner" && (isOwner || m.is_me) && (
              <Button
                variant="ghost"
                size="icon-xs"
                disabled={busy}
                aria-label={m.is_me ? "Leave project" : `Remove ${nameOf(m.email)}`}
                onClick={() =>
                  void run(() => apiClient.deals.removeMember(deal.id, m.user_id))
                }
              >
                <UserMinus />
              </Button>
            )}
          </li>
        ))}
      </ul>

      {isOwner && (
        <div className="mt-4 space-y-3">
          <div className="flex items-center gap-2">
            <select
              aria-label="Add a teammate"
              className={SELECT_CLASS}
              value={addId}
              onChange={(e) => setAddId(e.target.value)}
            >
              <option value="">
                {addable.length === 0
                  ? "Everyone on your team is already here"
                  : "Add a teammate…"}
              </option>
              {addable.map((r) => (
                <option key={r.user_id} value={r.user_id}>
                  {nameOf(r.email)} · {functionLabel(r.function)}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              variant="outline"
              disabled={busy || !addId}
              onClick={() =>
                void run(
                  () => apiClient.deals.addMember(deal.id, addId),
                  () => setAddId("")
                )
              }
            >
              <UserPlus />
              Add
            </Button>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Teammates see this project&apos;s CRM data and chats. Raw email and
            Slack content is never shared; each person searches their own.
          </p>

          {!showHandoff ? (
            <Button
              size="sm"
              variant="outline"
              disabled={handoffTargets.length === 0}
              onClick={() => setShowHandoff(true)}
            >
              <ArrowRightLeft />
              Hand off project
            </Button>
          ) : (
            <div className="space-y-2 rounded-md border border-[var(--border-default)] p-3">
              <select
                aria-label="Hand off to"
                className={`${SELECT_CLASS} w-full`}
                value={handoffId}
                onChange={(e) => setHandoffId(e.target.value)}
              >
                <option value="">Hand off to…</option>
                {handoffTargets.map((r) => (
                  <option key={r.user_id} value={r.user_id}>
                    {nameOf(r.email)} · {functionLabel(r.function)}
                  </option>
                ))}
              </select>
              <textarea
                aria-label="Handoff note"
                className="min-h-[72px] w-full rounded-md border border-[var(--border-default)] bg-transparent p-2 text-sm text-[var(--text-primary)] outline-none focus-visible:ring-[3px] focus-visible:ring-[var(--accent-primary)]/30"
                placeholder="What should they know? Promises made, next step, who the contact is."
                maxLength={2000}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <p className="text-xs text-[var(--text-secondary)]">
                You stay on the project as a collaborator. The new owner gets
                the alerts and can manage the team.
              </p>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={busy || !handoffId}
                  onClick={() =>
                    void run(
                      () =>
                        apiClient.deals.handoff(deal.id, {
                          to_user_id: handoffId,
                          note: note.trim() || null,
                        }),
                      () => {
                        setShowHandoff(false);
                        setHandoffId("");
                        setNote("");
                      }
                    )
                  }
                >
                  Hand off
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => setShowHandoff(false)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {handoffs.length > 0 && (
        <div className="mt-4">
          <h3 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">
            Handoff history
          </h3>
          <ul className="space-y-2">
            {handoffs.map((h) => (
              <li key={h.id} className="text-sm text-[var(--text-primary)]">
                {nameOf(emailById.get(h.from_user_id))} →{" "}
                {nameOf(emailById.get(h.to_user_id))}
                <span className="ml-2 text-xs text-[var(--text-secondary)]">
                  {new Date(h.created_at).toLocaleDateString()}
                </span>
                {h.note && (
                  <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                    {h.note}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
