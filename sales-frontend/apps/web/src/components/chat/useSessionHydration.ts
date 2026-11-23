"use client";

import { useEffect, useRef, useState } from "react";

import type { DeepAgentMessage } from "@/lib/deep-agent-types";
import { getSupabaseClient } from "@/lib/supabase/client";
import type { Message, SessionWithMessages } from "@/lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function _authHeaders(): Promise<Record<string, string>> {
  const supabase = getSupabaseClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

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
        const headers = await _authHeaders();
        const response = await fetch(
          `${API_URL}/api/v1/chat/sessions/${sessionId}`,
          { headers }
        );
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        const data: SessionWithMessages = await response.json();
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
