"use client";

import {
  FolderKanban,
  Inbox,
  LayoutDashboard,
  ListChecks,
  LogOut,
  MessageSquare,
  MessageSquarePlus,
  Plus,
  Settings,
  Sparkles,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NewProjectModal } from "@/components/projects";
import { apiClient } from "@/lib/api-client";
import { getSupabaseClient } from "@/lib/supabase/client";
import type { Deal, SessionResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

import { useSidebar } from "./SidebarContext";
import { WorkspaceLabel } from "./WorkspaceLabel";
import {
  DeleteSidebarItemDialog,
  SidebarChatItem,
  SidebarProjectItem,
  SidebarRow,
  type DeleteSidebarItemTarget,
} from "./sidebar";

const RECENT_CHATS_LIMIT = 12;
const RECENT_PROJECTS_LIMIT = 8;
const PENDING_FETCH_LIMIT = 50;
const PROJECTS_TAGLINE = "deals, pitches, whatever closes";

export function Sidebar() {
  const pathname = usePathname();
  const { isExpanded, isMobile, isTablet, closeSidebar, refreshToken } =
    useSidebar();
  const [recentChats, setRecentChats] = useState<SessionResponse[]>([]);
  const [recentProjects, setRecentProjects] = useState<Deal[]>([]);
  const [pendingCount, setPendingCount] = useState<number>(0);
  // The team overview is for admins of a team with more than one person.
  const [showOverview, setShowOverview] = useState(false);
  const [isProjectModalOpen, setIsProjectModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] =
    useState<DeleteSidebarItemTarget | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [sessions, deals, pending] = await Promise.all([
        apiClient.sessions.list({ type: "general", limit: RECENT_CHATS_LIMIT }),
        apiClient.deals.list({ limit: RECENT_PROJECTS_LIMIT }),
        apiClient.crmConfirmations
          .list({ status: "pending", limit: PENDING_FETCH_LIMIT })
          .catch(() => []),
      ]);
      setRecentChats(sessions);
      setRecentProjects(deals);
      setPendingCount(Array.isArray(pending) ? pending.length : 0);
      apiClient.org
        .get()
        .then((org) =>
          setShowOverview(org.my_permission === "admin" && org.members.length > 1)
        )
        .catch(() => setShowOverview(false));
    } catch {
    }
  }, []);

  useEffect(() => {
    // Fetches on mount, then only when something explicitly calls
    // `refreshSidebarData()` (see SidebarContext) — not on every navigation.
    void refresh();
  }, [refresh, refreshToken]);

  const isHome = pathname === "/" || pathname === "/home";
  const isTeam = pathname?.startsWith("/settings/account/team") ?? false;
  const isSettings = (pathname?.startsWith("/settings") ?? false) && !isTeam;
  const isProjects = pathname?.startsWith("/projects") ?? false;
  const isInbox = pathname?.startsWith("/inbox") ?? false;
  const isOverview = pathname?.startsWith("/overview") ?? false;
  const isBacklog = pathname?.startsWith("/backlog") ?? false;

  const handleRenameChat = useCallback(
    async (sessionId: string, title: string) => {
      try {
        const updated = await apiClient.sessions.update(sessionId, { title });
        setRecentChats((prev) =>
          prev.map((session) => (session.id === sessionId ? updated : session))
        );
      } catch (error) {
        console.error("Failed to rename chat", error);
      } finally {
        setEditingId(null);
      }
    },
    []
  );

  const handleRenameProject = useCallback(
    async (dealId: string, name: string) => {
      try {
        const updated = await apiClient.deals.update(dealId, { name });
        setRecentProjects((prev) =>
          prev.map((deal) => (deal.id === dealId ? updated : deal))
        );
      } catch (error) {
        console.error("Failed to rename project", error);
      } finally {
        setEditingId(null);
      }
    },
    []
  );

  const handleLogout = useCallback(async () => {
    try {
      await getSupabaseClient().auth.signOut();
    } catch (error) {
      console.error("Failed to sign out", error);
    }
    // Full page load, not router.push: drops every in-memory cache (chat
    // state, sidebar lists) so the next login never shows the previous
    // user's data.
    window.location.assign("/login");
  }, []);

  const handleConfirmDelete = useCallback(async () => {
    if (!deleteTarget) return;
    try {
      if (deleteTarget.kind === "chat") {
        await apiClient.sessions.delete(deleteTarget.id);
        setRecentChats((prev) =>
          prev.filter((session) => session.id !== deleteTarget.id)
        );
      } else {
        await apiClient.deals.delete(deleteTarget.id);
        setRecentProjects((prev) =>
          prev.filter((deal) => deal.id !== deleteTarget.id)
        );
      }
    } catch (error) {
      console.error("Failed to delete", error);
    } finally {
      setDeleteTarget(null);
    }
  }, [deleteTarget]);

  return (
    <>
      {(isMobile || isTablet) && isExpanded && (
        <div
          className="sidebar-backdrop fixed inset-0 bg-black/20 z-[1999] transition-opacity"
          onClick={closeSidebar}
          aria-hidden="true"
        />
      )}

      <aside
        id="sidebar"
        className={cn(
          "fixed top-0 left-0 h-full z-[2000]",
          "bg-[var(--bg-sidebar)] border-r border-[var(--border-default)]",
          "transition-all duration-300 ease-in-out",
          "flex flex-col",
          isExpanded ? "w-[240px] translate-x-0" : "w-[240px] -translate-x-full",
          isMobile && "max-w-[280px]"
        )}
        aria-label="Main navigation"
      >
        <Link
          href="/"
          className="flex items-center gap-2 px-4 pt-5 pb-4 shrink-0 min-w-0 rounded-md hover:opacity-80 transition-opacity"
        >
          <div className="flex items-center justify-center w-7 h-7 rounded-lg bg-[var(--accent-primary)] text-white font-bold text-sm shrink-0">
            C
          </div>
          <WorkspaceLabel />
        </Link>

        <nav className="flex flex-col flex-1 pb-4 min-h-0">
          <Link
            href="/"
            className={cn(
              "flex items-center justify-center gap-2 mx-2 mb-1 px-3 py-2 rounded-md shrink-0",
              "text-[13px] font-medium transition-colors",
              isHome
                ? "bg-[var(--accent-primary)] text-white"
                : "bg-[var(--accent-primary)]/10 text-[var(--accent-primary)] hover:bg-[var(--accent-primary)]/20"
            )}
          >
            <MessageSquarePlus size={14} />
            New chat
          </Link>

          <SidebarSectionHeading label="Recent chats" />
          <SidebarScrollList empty={recentChats.length === 0 ? "No chats yet" : undefined}>
            {recentChats.map((session) => (
              <SidebarChatItem
                key={session.id}
                session={session}
                isActive={pathname === `/chat/${session.id}`}
                isEditing={editingId === `chat:${session.id}`}
                onStartEdit={() => setEditingId(`chat:${session.id}`)}
                onCancelEdit={() => setEditingId(null)}
                onRename={(next) => handleRenameChat(session.id, next)}
                onRequestDelete={(label) =>
                  setDeleteTarget({ kind: "chat", id: session.id, label })
                }
              />
            ))}
          </SidebarScrollList>

          <ProjectsHeader
            isActive={isProjects}
            onCreateProject={() => setIsProjectModalOpen(true)}
          />
          {/* Pinned above the scrollable list (not inside it) so it stays
              reachable no matter how many projects there are -- with,
              say, 100 projects, a link placed after the mapped items would
              scroll out of view along with them. */}
          <ViewAllProjectsLink />
          <SidebarScrollList empty={recentProjects.length === 0 ? "No projects yet" : undefined}>
            {recentProjects.map((deal) => (
              <SidebarProjectItem
                key={deal.id}
                deal={deal}
                isActive={pathname === `/projects/${deal.id}`}
                isEditing={editingId === `deal:${deal.id}`}
                onStartEdit={() => setEditingId(`deal:${deal.id}`)}
                onCancelEdit={() => setEditingId(null)}
                onRename={(next) => handleRenameProject(deal.id, next)}
                onRequestDelete={(label) =>
                  setDeleteTarget({ kind: "deal", id: deal.id, label })
                }
              />
            ))}
          </SidebarScrollList>

          <div className="flex flex-col gap-0.5 pt-2 mt-2 border-t border-[var(--border-default)]/60 mx-2 shrink-0">
            <SidebarRow
              href="/backlog"
              label="Backlog"
              icon={<ListChecks size={14} />}
              isActive={isBacklog}
            />
            <SidebarRow
              href="/inbox"
              label="Inbox"
              icon={<Inbox size={14} />}
              badge={pendingCount}
              isActive={isInbox}
            />
            {showOverview && (
              <SidebarRow
                href="/overview"
                label="Team overview"
                icon={<LayoutDashboard size={14} />}
                isActive={isOverview}
              />
            )}
            <SidebarRow
              href="#"
              label="Share feedback"
              icon={<MessageSquare size={14} />}
            />
            <SidebarRow
              href="#"
              label="What's new?"
              icon={<Sparkles size={14} />}
            />
            <SidebarRow
              href="/settings/account/team"
              label="Team"
              icon={<Users size={14} />}
              isActive={isTeam}
            />
            <SidebarRow
              href="/settings/account/connections"
              label="Settings"
              icon={<Settings size={14} />}
              isActive={isSettings}
            />
            <button
              type="button"
              onClick={() => void handleLogout()}
              className={cn(
                "flex items-center gap-2 px-3 py-1.5 mx-2 rounded-md transition-colors text-left",
                "text-[13px] text-[var(--text-secondary)]",
                "hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              )}
            >
              <span className="flex-shrink-0 text-[var(--text-tertiary)]">
                <LogOut size={14} />
              </span>
              Log out
            </button>
          </div>
        </nav>
      </aside>

      <NewProjectModal
        open={isProjectModalOpen}
        onClose={() => setIsProjectModalOpen(false)}
        onCreated={(deal) => {
          setRecentProjects((prev) =>
            [deal, ...prev].slice(0, RECENT_PROJECTS_LIMIT)
          );
        }}
      />

      <DeleteSidebarItemDialog
        target={deleteTarget}
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}

interface SidebarSectionHeadingProps {
  label: string;
}

function SidebarSectionHeading({ label }: SidebarSectionHeadingProps) {
  return (
    <div className="mt-5 flex items-center justify-between px-4 mb-1 shrink-0">
      <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-tertiary)]">
        {label}
      </span>
    </div>
  );
}

interface ProjectsHeaderProps {
  isActive: boolean;
  onCreateProject: () => void;
}

function ProjectsHeader({ isActive, onCreateProject }: ProjectsHeaderProps) {
  return (
    <div className="mt-5 px-4 mb-1 shrink-0">
      <div className="flex items-center justify-between">
        <Link
          href="/projects"
          className={cn(
            "flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider",
            isActive
              ? "text-[var(--text-primary)]"
              : "text-[var(--text-tertiary)] hover:text-[var(--text-secondary)]"
          )}
        >
          <FolderKanban size={12} />
          Projects
        </Link>
        <button
          type="button"
          onClick={onCreateProject}
          className="p-1 rounded-md hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
          aria-label="New project"
          title="New project"
        >
          <Plus size={14} />
        </button>
      </div>
      <p className="text-[10px] italic text-[var(--text-tertiary)] mt-0.5 lowercase">
        ({PROJECTS_TAGLINE})
      </p>
    </div>
  );
}

interface SidebarScrollListProps {
  empty?: string;
  children: React.ReactNode;
}

function SidebarScrollList({ empty, children }: SidebarScrollListProps) {
  return (
    <div className="flex-1 flex flex-col overflow-y-auto min-h-[120px] pr-1">
      {empty ? (
        <p className="px-4 py-1 text-[12px] text-[var(--text-tertiary)]">
          {empty}
        </p>
      ) : (
        children
      )}
    </div>
  );
}

function ViewAllProjectsLink() {
  return (
    <Link
      href="/projects"
      className="flex items-center gap-2 mx-2 px-3 py-1.5 mt-1 rounded-md text-[12px] text-[var(--text-tertiary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-secondary)] shrink-0"
    >
      <MessageSquarePlus size={12} />
      View all projects
    </Link>
  );
}
