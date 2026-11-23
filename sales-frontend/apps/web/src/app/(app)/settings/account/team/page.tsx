"use client";

import { Check, Copy, Trash2, UserMinus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { MainContent } from "@/components/layout";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import {
  ORG_FUNCTIONS,
  type OrgFunction,
  type OrgInfo,
  type OrgInvite,
  type OrgInviteCreated,
  type OrgPermission,
} from "@/lib/types";

const SELECT_CLASS =
  "h-8 rounded-md border border-[var(--border-default)] bg-transparent px-2 text-sm text-[var(--text-primary)] outline-none focus-visible:ring-[3px] focus-visible:ring-[var(--accent-primary)]/30";

function functionLabel(value: OrgFunction): string {
  return ORG_FUNCTIONS.find((f) => f.value === value)?.label ?? value;
}

export default function TeamPage() {
  const [org, setOrg] = useState<OrgInfo | null>(null);
  const [invites, setInvites] = useState<OrgInvite[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<OrgInviteCreated | null>(null);
  const [copied, setCopied] = useState(false);
  const [inviteFunction, setInviteFunction] = useState<OrgFunction>("sdr");
  const [invitePermission, setInvitePermission] =
    useState<OrgPermission>("member");
  const [inviteEmail, setInviteEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [teamName, setTeamName] = useState("");
  const [removing, setRemoving] = useState<string | null>(null);
  const [reassignTo, setReassignTo] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const isAdmin = org?.my_permission === "admin";

  const load = useCallback(async () => {
    try {
      const info = await apiClient.org.get();
      setOrg(info);
      setTeamName((current) => current || info.name);
      setInvites(
        info.my_permission === "admin" ? await apiClient.org.listInvites() : []
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load your team.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const createInvite = async () => {
    setBusy(true);
    setCopied(false);
    try {
      const invite = await apiClient.org.createInvite({
        function: inviteFunction,
        permission: invitePermission,
        invited_email: inviteEmail.trim() || null,
      });
      setCreated(invite);
      setInviteEmail("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create the invite.");
    } finally {
      setBusy(false);
    }
  };

  const inviteLink = created
    ? `${window.location.origin}${created.join_path}`
    : "";

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(inviteLink);
      setCopied(true);
    } catch {
      setError("Copy failed. Select the link and copy it manually.");
    }
  };

  const revoke = async (id: string) => {
    try {
      await apiClient.org.revokeInvite(id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not revoke the invite.");
    }
  };

  const changeMember = async (
    userId: string,
    body: { function?: OrgFunction; permission?: OrgPermission }
  ) => {
    try {
      await apiClient.org.updateMember(userId, body);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the member.");
    }
  };

  const saveName = async () => {
    const name = teamName.trim();
    if (!name || name === org?.name) return;
    setBusy(true);
    try {
      const info = await apiClient.org.rename(name);
      setOrg(info);
      setTeamName(info.name);
      setNotice("Team name saved.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not rename the team.");
    } finally {
      setBusy(false);
    }
  };

  const confirmRemove = async (userId: string) => {
    setBusy(true);
    try {
      const out = await apiClient.org.removeMember(userId, reassignTo || undefined);
      const who = org?.members.find((m) => m.user_id === out.reassigned_to);
      setNotice(
        out.reassigned_projects > 0
          ? `Removed. ${out.reassigned_projects} project${out.reassigned_projects === 1 ? "" : "s"} moved to ${who?.is_me ? "you" : (who?.email ?? "your team")}.`
          : "Removed from the team."
      );
      setRemoving(null);
      setReassignTo("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not remove that person.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <MainContent>
      <h1 className="text-2xl font-semibold text-[var(--text-primary)]">
        Team
      </h1>
      <p className="mt-1 mb-6 text-sm text-[var(--text-secondary)]">
        Invite teammates so SDRs, AEs and customer success work the same
        Projects. Admins can see every Project in the team.
      </p>

      {error && <ErrorBanner message={error} className="mb-4" />}
      {notice && (
        <p role="status" className="mb-4 rounded-md border border-[var(--border-default)] px-3 py-2 text-sm text-[var(--text-primary)]">
          {notice}
        </p>
      )}

      {org && (
        <section className="mb-8">
          <label className="mb-1 block text-xs text-[var(--text-secondary)]" htmlFor="team-name">
            Team name
          </label>
          {isAdmin ? (
            <div className="flex items-center gap-2">
              <input
                id="team-name"
                className={`${SELECT_CLASS} w-full max-w-sm`}
                value={teamName}
                maxLength={80}
                onChange={(e) => {
                  setTeamName(e.target.value);
                  setNotice(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void saveName();
                }}
              />
              <Button
                size="sm"
                variant="outline"
                disabled={busy || !teamName.trim() || teamName.trim() === org.name}
                onClick={() => void saveName()}
              >
                Save
              </Button>
            </div>
          ) : (
            <p className="text-sm text-[var(--text-primary)]">{org.name}</p>
          )}
        </section>
      )}

      <section className="mb-8">
        <h2 className="mb-3 text-sm font-medium text-[var(--text-primary)]">
          Members {org ? `(${org.members.length})` : ""}
        </h2>
        <div className="divide-y divide-[var(--border-default)] rounded-lg border border-[var(--border-default)]">
          {org === null && (
            <p className="p-4 text-sm text-[var(--text-secondary)]">Loading…</p>
          )}
          {org?.members.map((m) => (
            <div key={m.user_id}>
            <div className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="w-full min-w-0 sm:w-auto sm:flex-1">
                <p className="truncate text-sm text-[var(--text-primary)]">
                  {m.email ?? "Unknown"}
                  {m.is_me && (
                    <span className="ml-2 text-xs text-[var(--text-secondary)]">
                      (you)
                    </span>
                  )}
                </p>
              </div>
              {isAdmin || m.is_me ? (
                <select
                  aria-label={`Function for ${m.email ?? "member"}`}
                  className={SELECT_CLASS}
                  value={m.function}
                  onChange={(e) =>
                    void changeMember(m.user_id, {
                      function: e.target.value as OrgFunction,
                    })
                  }
                >
                  {ORG_FUNCTIONS.map((f) => (
                    <option key={f.value} value={f.value}>
                      {f.label}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="text-sm text-[var(--text-secondary)]">
                  {functionLabel(m.function)}
                </span>
              )}
              {isAdmin ? (
                <select
                  aria-label={`Permission for ${m.email ?? "member"}`}
                  className={SELECT_CLASS}
                  value={m.permission}
                  onChange={(e) =>
                    void changeMember(m.user_id, {
                      permission: e.target.value as OrgPermission,
                    })
                  }
                >
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                </select>
              ) : (
                <span className="text-sm capitalize text-[var(--text-secondary)]">
                  {m.permission}
                </span>
              )}
              {isAdmin && !m.is_me && (
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Remove ${m.email ?? "member"} from the team`}
                  onClick={() => {
                    setRemoving(removing === m.user_id ? null : m.user_id);
                    setReassignTo("");
                  }}
                >
                  <UserMinus />
                </Button>
              )}
            </div>
            {removing === m.user_id && (
              <div className="space-y-2 border-t border-[var(--border-default)] bg-[var(--bg-tertiary)]/40 px-4 py-3 text-sm">
                <p className="text-[var(--text-primary)]">
                  Remove {m.email ?? "this person"} from the team? They lose access to every
                  shared project. Their email, Slack and CRM connections stay theirs.
                </p>
                <label className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                  Give the projects they own to
                  <select
                    className={SELECT_CLASS}
                    value={reassignTo}
                    onChange={(e) => setReassignTo(e.target.value)}
                  >
                    <option value="">Me</option>
                    {org?.members
                      .filter((x) => !x.is_me && x.user_id !== m.user_id)
                      .map((x) => (
                        <option key={x.user_id} value={x.user_id}>
                          {x.email}
                        </option>
                      ))}
                  </select>
                </label>
                <div className="flex gap-2">
                  <Button size="sm" variant="destructive" disabled={busy} onClick={() => void confirmRemove(m.user_id)}>
                    Remove from team
                  </Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRemoving(null)}>
                    Cancel
                  </Button>
                </div>
              </div>
            )}
            </div>
          ))}
        </div>
      </section>

      {isAdmin && (
        <section className="mb-8">
          <h2 className="mb-3 text-sm font-medium text-[var(--text-primary)]">
            Invite someone
          </h2>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-xs text-[var(--text-secondary)]">
              Function
              <select
                className={SELECT_CLASS}
                value={inviteFunction}
                onChange={(e) =>
                  setInviteFunction(e.target.value as OrgFunction)
                }
              >
                {ORG_FUNCTIONS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-[var(--text-secondary)]">
              Access
              <select
                className={SELECT_CLASS}
                value={invitePermission}
                onChange={(e) =>
                  setInvitePermission(e.target.value as OrgPermission)
                }
              >
                <option value="member">Member</option>
                <option value="admin">Admin</option>
              </select>
            </label>
            <label className="flex min-w-[220px] flex-1 flex-col gap-1 text-xs text-[var(--text-secondary)]">
              Only this email can join (optional)
              <input
                type="email"
                className={`${SELECT_CLASS} w-full`}
                placeholder="name@company.com"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
              />
            </label>
            <Button onClick={() => void createInvite()} disabled={busy}>
              Create invite link
            </Button>
          </div>

          {created && (
            <div className="mt-4 rounded-lg border border-[var(--border-default)] p-4">
              <p className="mb-2 text-sm text-[var(--text-primary)]">
                Copy this link now. It is shown once and works for 7 days.
              </p>
              <div className="flex items-center gap-2">
                <input
                  readOnly
                  value={inviteLink}
                  className={`${SELECT_CLASS} w-full font-mono text-xs`}
                  onFocus={(e) => e.currentTarget.select()}
                />
                <Button variant="outline" size="sm" onClick={() => void copyLink()}>
                  {copied ? <Check /> : <Copy />}
                  {copied ? "Copied" : "Copy"}
                </Button>
              </div>
            </div>
          )}

          {invites.length > 0 && (
            <div className="mt-4">
              <h3 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">
                Pending invites
              </h3>
              <div className="divide-y divide-[var(--border-default)] rounded-lg border border-[var(--border-default)]">
                {invites.map((i) => (
                  <div key={i.id} className="flex items-center gap-3 px-4 py-2">
                    <p className="flex-1 text-sm text-[var(--text-primary)]">
                      {functionLabel(i.function)} · {i.permission}
                      {i.invited_email ? ` · ${i.invited_email}` : ""}
                    </p>
                    <span className="text-xs text-[var(--text-secondary)]">
                      expires {new Date(i.expires_at).toLocaleDateString()}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label="Revoke invite"
                      onClick={() => void revoke(i.id)}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}
    </MainContent>
  );
}
