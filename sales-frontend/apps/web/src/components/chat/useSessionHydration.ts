"use client";

import { useEffect, useRef, useState } from "react";

import { apiClient } from "@/lib/api-client";
import type { DeepAgentMessage } from "@/lib/deep-agent-types";
import type { Message, SessionWithMessages } from "@/lib/types";

export function messageToDeepAgent(message: Message): DeepAgentMessage {
  return {
    id: message.id,
    role: message.role === "user" ? "user" : "assistant",
    content: message.content,
    author_user_id: message.author_user_id ?? null,
    created_at: message.created_at,
  };
}

export interface UseSessionHydrationOptions {
  sessionId: string | null | undefined;
  preloaded?: SessionWithMessages;
  onLoaded: (session: SessionWithMessages) => void;
}

export interface SessionHydrationResult {
  isHydrating: boolean;
}

export function useSessionHydration({
  sessionId,
  preloaded,
  onLoaded,
}: UseSessionHydrationOptions): SessionHydrationResult {
  const [isHydrating, setIsHydrating] = useState(
    Boolean(sessionId && !preloaded)
  );

  // `onLoaded` is rebuilt every render by callers (it closes over state that
  // changes constantly, e.g. the streaming hook's returned object). Reading
  // it through a ref — rather than listing it as a dependency below — keeps
  // the fetch effect from re-running on every unrelated re-render, which
  // previously caused it to refetch mid-stream and clobber live message
  // state with a stale DB snapshot.
  const onLoadedRef = useRef(onLoaded);
  useEffect(() => {
    onLoadedRef.current = onLoaded;
  }, [onLoaded]);

  useEffect(() => {
    if (!sessionId || preloaded) {
      setIsHydrating(false);
      return;
    }
    let cancelled = false;
    setIsHydrating(true);
    const run = async () => {
      try {
        // The shared client adds auth and sends an expired login to /login.
        const data = await apiClient.sessions.get(sessionId);
        if (cancelled) return;
        onLoadedRef.current(data);
      } catch (error) {
        console.error("Failed to load session:", error);
      } finally {
        if (!cancelled) setIsHydrating(false);
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, [sessionId, preloaded]);

  return { isHydrating };
}
