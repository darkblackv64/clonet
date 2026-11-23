"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useSidebar } from "@/components/layout";
import { MainInput } from "@/components/sales-assistant";
import type { MainInputHandle } from "@/components/sales-assistant";
import { Skeleton, SkeletonText } from "@/components/ui/skeleton";
import { apiClient } from "@/lib/api-client";
import type { SessionType, SessionWithMessages } from "@/lib/types";
import { cn } from "@/lib/utils";

import { CanvasPane } from "./CanvasPane";
import { ChatColumnHeader } from "./ChatColumnHeader";
import { ChatLanding } from "./ChatLanding";
import { IntegrationConnectPopup } from "./IntegrationConnectPopup";
import { MemoryBanner } from "./MemoryBanner";
import { MessageList, type MessageAuthors } from "./MessageList";
import {
  messageToDeepAgent,
  useSessionHydration,
} from "./useSessionHydration";
import { useChatStream } from "./useChatStream";

export interface ChatViewProps {
  initialSessionId?: string;
  initialSession?: SessionWithMessages;
  initialDealId?: string | null;
  initialSessionType?: SessionType;
  showLanding?: boolean;
  chatTitle?: string;
  redirectOnSessionCreated?: boolean;
  header?: React.ReactNode;
}

export function ChatView({
  initialSessionId,
  initialSession,
  initialDealId = null,
  initialSessionType = "general",
  showLanding = false,
  chatTitle = "Clonett Assistant",
  redirectOnSessionCreated = false,
  header,
}: ChatViewProps) {
  const inputRef = useRef<MainInputHandle>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const [shuffleKey] = useState(0);
  // Teammate names for a shared project chat. Best-effort: without it every
  // message simply reads "You", exactly as before teams existed.
  const [authors, setAuthors] = useState<MessageAuthors | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    apiClient.org
      .get()
      .then((org) => {
        if (cancelled) return;
        const names: Record<string, string> = {};
        let myUserId: string | null = null;
        for (const m of org.members) {
          names[m.user_id] = m.email ? m.email.split("@")[0] : "Teammate";
          if (m.is_me) myUserId = m.user_id;
        }
        setAuthors({ myUserId, names });
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  const { refreshSidebarData, isExpanded, isMobile, isTablet } = useSidebar();
  // Same rule MainContent uses elsewhere: shift right when the sidebar is
  // expanded on desktop, so its 240px panel doesn't sit on top of this
  // view's content. This layout bypasses MainContent entirely (it needs
  // the full-height two-pane shell), so it has to apply the rule itself.
  const shouldOffsetForSidebar = isExpanded && !isMobile && !isTablet;

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const handleSessionCreated = useCallback(
    (sessionId: string) => {
      // A real Next.js navigation here (`router.replace`) would unmount this
      // component while the assistant's reply is still streaming, orphaning
      // the response (it finishes server-side but no UI is left listening).
      // Updating the URL directly keeps this same instance mounted for the
      // whole turn. usePathname() elsewhere won't reactively see this change
      // until a real navigation happens — acceptable (only affects the
      // Sidebar's active-chat highlight for a few seconds) next to the
      // alternative of losing the message.
      window.history.replaceState(null, "", `/chat/${sessionId}`);
      refreshSidebarData();
    },
    [refreshSidebarData]
  );

  const stream = useChatStream({
    initialMessages: initialSession?.messages.map(messageToDeepAgent) ?? [],
    initialSessionId: initialSession?.id ?? initialSessionId ?? null,
    initialDealId,
    initialSessionType,
    redirectOnSessionCreated,
    onSessionCreated: handleSessionCreated,
    onScrollRequested: scrollToBottom,
  });

  const { isHydrating } = useSessionHydration({
    sessionId: initialSessionId,
    preloaded: initialSession,
    onLoaded: useCallback(
      (data: SessionWithMessages) => {
        stream.setMessages(data.messages.map(messageToDeepAgent));
        stream.setSessionId(data.id);
      },
      [stream]
    ),
  });

  useEffect(() => {
    if (stream.memoryStatus.state !== "ready") return;
    const timer = setTimeout(
      () => stream.setMemoryStatus({ state: "idle" }),
      4000
    );
    return () => clearTimeout(timer);
  }, [stream]);

  const handleFileUpload = useCallback((files: File[]) => {
    console.log("Files uploaded:", files);
  }, []);

  const handlePromptSelect = useCallback((text: string) => {
    if (!inputRef.current) return;
    inputRef.current.setValue(text);
    inputRef.current.focus();
    const inputElement = document.querySelector(".chat-input-container");
    inputElement?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, []);

  const hasMessages = stream.messages.length > 0;

  if (isHydrating) {
    return (
      <div className={cn("flex h-screen overflow-hidden bg-[var(--bg-primary)] pt-4 transition-all duration-300 ease-in-out", shouldOffsetForSidebar && "lg:ml-[280px]")}>
        <div className="w-1/2 flex flex-col border-r border-[var(--border-default)] p-4 space-y-4">
          <Skeleton className="h-6 w-1/3" />
          <SkeletonText lines={3} className="max-w-md" />
          <SkeletonText lines={2} className="max-w-sm ml-auto" />
        </div>
      </div>
    );
  }

  if (showLanding && !hasMessages && !stream.isLoading) {
    return (
      <ChatLanding
        ref={inputRef}
        onSubmit={stream.submit}
        onFileUpload={handleFileUpload}
        onPromptSelect={handlePromptSelect}
        shuffleKey={shuffleKey}
      />
    );
  }

  const chatStatusText = stream.isLoading
    ? stream.streamingContent
      ? `${stream.respondingLabel}…`
      : `${stream.thinkingLabel}…`
    : "Ready";
  const canvasStatusText = stream.isLoading
    ? stream.streamingContent
      ? `${stream.respondingLabel}…`
      : `${stream.thinkingLabel}…`
    : stream.canvasContent
      ? "Up to date"
      : "Ready";

  return (
    <div className={cn("flex h-screen overflow-hidden bg-[var(--bg-primary)] pt-4 transition-all duration-300 ease-in-out", shouldOffsetForSidebar && "lg:ml-[280px]")}>
      <div
        className={cn(
          "flex-col",
          // On mobile, the chat and Canvas are never shown side by side —
          // there isn't room. When Canvas is open, the chat column hides
          // entirely on small screens (Canvas takes the full screen; its
          // close button returns here) and only resumes a 50/50 split at
          // the md breakpoint and up.
          stream.showCanvas
            ? "hidden md:flex md:w-1/2 border-r border-[var(--border-default)]"
            : "flex w-full"
        )}
      >
        <ChatColumnHeader
          title={chatTitle}
          isLoading={stream.isLoading}
          statusText={chatStatusText}
        />

        {header}

        <MemoryBanner status={stream.memoryStatus} />

        <MessageList
          ref={messagesEndRef}
          authors={authors}
          messages={stream.messages}
          isLoading={stream.isLoading}
          streamingContent={stream.streamingContent}
          activeToolCalls={stream.activeToolCalls}
          activeSubAgents={stream.activeSubAgents}
          onConfirmationUpdated={stream.updateConfirmation}
        />

        <div className="p-4">
          <div className="mx-auto w-full max-w-5xl">
            <MainInput
              ref={inputRef}
              onSubmit={stream.submit}
              onFileUpload={handleFileUpload}
              placeholder="Send a message..."
            />
          </div>
        </div>
      </div>

      {stream.showCanvas && (
        <CanvasPane
          title={stream.canvasTitle}
          content={stream.canvasContent}
          isLoading={stream.isLoading}
          statusText={canvasStatusText}
          onClose={stream.closeCanvas}
        />
      )}

      {stream.integrationConnectRequest && (
        <IntegrationConnectPopup
          provider={stream.integrationConnectRequest}
          onClose={stream.dismissIntegrationConnectRequest}
          onConnected={stream.resumeAfterIntegrationConnect}
        />
      )}
    </div>
  );
}
