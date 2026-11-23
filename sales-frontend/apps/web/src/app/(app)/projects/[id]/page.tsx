"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { MainContent } from "@/components/layout";
import {
  BackToProjectsLink,
  ProjectChatList,
  ProjectContextPanel,
  ProjectDialogs,
  ProjectHeader,
  ProjectMemoryPanel,
  ProjectTeamPanel,
  type ProjectPageDialog,
} from "@/components/projects";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonText } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import type { Deal, SessionResponse } from "@/lib/types";

const SESSIONS_PAGE_SIZE = 50;

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const dealId = params?.id;

  const [deal, setDeal] = useState<Deal | null>(null);
  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isCreatingChat, setIsCreatingChat] = useState(false);
  const [dialog, setDialog] = useState<ProjectPageDialog>({ kind: "none" });

  const closeDialog = useCallback(() => setDialog({ kind: "none" }), []);

  useEffect(() => {
    if (!dealId) return;
    let cancelled = false;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const [dealData, sessionList] = await Promise.all([
          apiClient.deals.get(dealId),
          apiClient.sessions.list({
            deal_id: dealId,
            type: "deal",
            limit: SESSIONS_PAGE_SIZE,
          }),
        ]);
        if (cancelled) return;
        setDeal(dealData);
        setSessions(sessionList);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load project");
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [dealId]);

  const handleCreateChat = async (title: string | null) => {
    if (!dealId || isCreatingChat) return;
    setIsCreatingChat(true);
    try {
      const session = await apiClient.sessions.create({
        type: "deal",
        deal_id: dealId,
        title,
      });
      router.push(`/chat/${session.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start chat");
      setIsCreatingChat(false);
    }
  };

  const handleRenameProject = async (nextName: string) => {
    if (!dealId || !deal) return;
    const updated = await apiClient.deals.update(dealId, { name: nextName });
    setDeal(updated);
    closeDialog();
  };

  const handleDeleteProject = async () => {
    if (!dealId) return;
    await apiClient.deals.delete(dealId);
    router.push("/projects");
  };

  const handleRenameChat = async (nextTitle: string) => {
    if (dialog.kind !== "renameChat") return;
    const sessionId = dialog.session.id;
    const updated = await apiClient.sessions.update(sessionId, {
      title: nextTitle,
    });
    setSessions((prev) =>
      prev.map((session) => (session.id === sessionId ? updated : session))
    );
    closeDialog();
  };

  const handleDeleteChat = async () => {
    if (dialog.kind !== "deleteChat") return;
    const sessionId = dialog.session.id;
    await apiClient.sessions.delete(sessionId);
    setSessions((prev) => prev.filter((session) => session.id !== sessionId));
    closeDialog();
  };

  if (!dealId) return null;

  if (isLoading) {
    return (
      <MainContent className="pt-10">
        <SkeletonText lines={2} className="mb-6 max-w-sm" />
        <SkeletonText lines={5} />
      </MainContent>
    );
  }

  if (error || !deal) {
    return (
      <MainContent className="pt-10">
        <BackToProjectsLink />
        <ErrorBanner message={error ?? "Project not found"} className="mt-4" />
      </MainContent>
    );
  }

  return (
    <MainContent className="pt-8">
      <BackToProjectsLink />

      <ProjectHeader
        deal={deal}
        isCreatingChat={isCreatingChat}
        onNewChat={() => setDialog({ kind: "newChat" })}
        onRenameProject={() => setDialog({ kind: "renameProject" })}
        onDeleteProject={() => setDialog({ kind: "deleteProject" })}
      />

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-3">
          <ProjectChatList
            sessions={sessions}
            onRename={(session) => setDialog({ kind: "renameChat", session })}
            onDelete={(session) => setDialog({ kind: "deleteChat", session })}
          />
        </div>
        <div className="lg:col-span-2">
          <ProjectTeamPanel
            deal={deal}
            onChanged={() => {
              // Role and owner can change (handoff, leaving): refetch the deal.
              apiClient.deals
                .get(deal.id)
                .then(setDeal)
                .catch(() => router.push("/projects"));
            }}
          />
          <ProjectContextPanel deal={deal} />
          <ProjectMemoryPanel
            deal={deal}
            onRefreshed={(memory) => {
              setDeal((current) =>
                current
                  ? {
                      ...current,
                      memory: memory.memory,
                      memory_updated_at: memory.memory_updated_at,
                      data_sources: memory.data_sources,
                    }
                  : current
              );
            }}
          />
        </div>
      </div>

      <ProjectDialogs
        dialog={dialog}
        deal={deal}
        onClose={closeDialog}
        onCreateChat={handleCreateChat}
        onRenameProject={handleRenameProject}
        onDeleteProject={handleDeleteProject}
        onRenameChat={handleRenameChat}
        onDeleteChat={handleDeleteChat}
      />
    </MainContent>
  );
}
