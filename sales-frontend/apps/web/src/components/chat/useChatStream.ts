"use client";

import { useCallback, useRef, useState } from "react";

import { redirectToLogin } from "@/lib/api-client";
import { parseSseEvents } from "@/lib/chat/stream-parser";
import type {
  DeepAgentMessage,
  SubAgent,
  ToolCall,
} from "@/lib/deep-agent-types";
import { getSupabaseClient } from "@/lib/supabase/client";
import type { CrmConfirmation, SessionType } from "@/lib/types";

import type { MemoryStatus } from "./MemoryBanner";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// A random one of these is picked per message, the same way Claude Code's
// own CLI spinner does — replaces a static "Thinking…"/"Responding…" with
// something that actually has some personality, mixing generic creative
// words with a few tied to what Clonett is actually doing (working a lead,
// drafting outreach).
const THINKING_WORDS = [
  "Thinking",
  "Mulling it over",
  "Pondering",
  "Noodling",
  "Connecting the dots",
  "Sleuthing",
  "Digging in",
  "Untangling",
  "Working the angle",
  "Reading between the lines",
  "Sizing it up",
  "Piecing it together",
  "Scheming",
  "Getting the lay of the land",
];

const RESPONDING_WORDS = [
  "Responding",
  "Drafting",
  "Composing",
  "Writing it up",
  "Putting it together",
  "Typing",
  "Wrapping up",
  "Polishing",
  "Finishing the thought",
  "Making it make sense",
];

function _randomFrom(words: string[]): string {
  return words[Math.floor(Math.random() * words.length)];
}

async function _getAuthHeader(): Promise<Record<string, string>> {
  const supabase = getSupabaseClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function _extractCanvasContent(content: string): string {
  const headerMatch = content.match(/^(#\s+.+)/m);
  if (headerMatch && headerMatch.index !== undefined) {
    const sliced = content.slice(headerMatch.index).trim();
    return sliced || content;
  }
  return content;
}

const DEEP_RESEARCH_TOOL_NAME = "deep_research";

/**
 * Whether a reply gets its own Canvas workspace instead of appearing inline
 * in the chat. There's no separate "deep research mode" to toggle — the
 * orchestrator already has `deep_research` as one of its ordinary tools
 * (see `agents/orchestrator.py`) and calls it on its own when a question
 * warrants real multi-source digging, the same way it decides to call any
 * other tool. This just checks whether that happened during the turn, so
 * Canvas opening stays automatic and always accurate.
 */
function _usedDeepResearch(toolCalls: Record<string, ToolCall>): boolean {
  return Object.values(toolCalls).some((tc) => tc.name === DEEP_RESEARCH_TOOL_NAME);
}

export interface UseChatStreamOptions {
  initialMessages: DeepAgentMessage[];
  initialSessionId: string | null;
  initialDealId: string | null;
  initialSessionType: SessionType;
  redirectOnSessionCreated: boolean;
  onSessionCreated?: (sessionId: string) => void;
  onScrollRequested: () => void;
}

export interface ChatStreamState {
  messages: DeepAgentMessage[];
  sessionId: string | null;
  isLoading: boolean;
  streamingContent: string;
  activeToolCalls: ToolCall[];
  activeSubAgents: SubAgent[];
  canvasContent: string;
  canvasTitle: string;
  /** Whether the Canvas workspace should be shown at all. Most replies are
   * ordinary conversational messages and don't need it — see
   * `_usedDeepResearch`. */
  showCanvas: boolean;
  /** One randomly-chosen word for the pre-first-token phase of the current
   * turn, picked fresh in `submit`. */
  thinkingLabel: string;
  /** Same idea, for once tokens have started streaming in. */
  respondingLabel: string;
  memoryStatus: MemoryStatus;
  /** Provider the agent asked to connect this turn (e.g. "hubspot"), or
   * null when no connect popup should be shown. See
   * `IntegrationConnectPopup`. */
  integrationConnectRequest: string | null;
}

export interface ChatStreamApi extends ChatStreamState {
  setMessages: React.Dispatch<React.SetStateAction<DeepAgentMessage[]>>;
  setSessionId: React.Dispatch<React.SetStateAction<string | null>>;
  setMemoryStatus: React.Dispatch<React.SetStateAction<MemoryStatus>>;
  submit: (query: string) => Promise<void>;
  updateConfirmation: (confirmation: CrmConfirmation) => void;
  closeCanvas: () => void;
  dismissIntegrationConnectRequest: () => void;
  /** Called once the popup confirms the connection actually succeeded —
   * silently retries the turn that triggered it, so the user never has
   * to retype what they just asked. */
  resumeAfterIntegrationConnect: (provider: string) => void;
}

export function useChatStream({
  initialMessages,
  initialSessionId,
  initialDealId,
  initialSessionType,
  redirectOnSessionCreated,
  onSessionCreated,
  onScrollRequested,
}: UseChatStreamOptions): ChatStreamApi {
  const [messages, setMessages] = useState<DeepAgentMessage[]>(initialMessages);
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId);
  const [isLoading, setIsLoading] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [activeToolCalls, setActiveToolCalls] = useState<ToolCall[]>([]);
  const [activeSubAgents, setActiveSubAgents] = useState<SubAgent[]>([]);
  const [canvasContent, setCanvasContent] = useState("");
  const [canvasTitle, setCanvasTitle] = useState("Output");
  const [showCanvas, setShowCanvas] = useState(false);
  const [thinkingLabel, setThinkingLabel] = useState(THINKING_WORDS[0]);
  const [respondingLabel, setRespondingLabel] = useState(RESPONDING_WORDS[0]);
  const [memoryStatus, setMemoryStatus] = useState<MemoryStatus>({
    state: "idle",
  });
  const [integrationConnectRequest, setIntegrationConnectRequest] = useState<
    string | null
  >(null);

  const abortControllerRef = useRef<AbortController | null>(null);

  const submit = useCallback(
    async (query: string) => {
      if (isLoading) return;

      abortControllerRef.current?.abort();
      abortControllerRef.current = new AbortController();

      const userMessage: DeepAgentMessage = {
        id: crypto.randomUUID(),
        role: "user",
        content: query,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMessage]);
      setIsLoading(true);
      setStreamingContent("");
      setThinkingLabel(_randomFrom(THINKING_WORDS));
      setRespondingLabel(_randomFrom(RESPONDING_WORDS));
      // Canvas content/visibility is intentionally left alone here: most
      // turns are ordinary messages that never touch it. It only updates
      // below if this turn's reply actually used the deep_research tool
      // (see `_usedDeepResearch`), so a previous document stays visible as
      // reference instead of being blanked by every new short question.
      setActiveToolCalls([]);
      setActiveSubAgents([]);
      setMemoryStatus({ state: "idle" });
      setIntegrationConnectRequest(null);
      setTimeout(onScrollRequested, 100);

      const wasCreatingSession = sessionId === null;
      const endpoint = `${API_URL}/api/v1/chat/stream`;

      const authHeader = await _getAuthHeader();
      const body: Record<string, unknown> = {
        session_id: sessionId,
        message: query,
      };
      if (wasCreatingSession && initialSessionType === "deal" && initialDealId) {
        body.session_type = "deal";
        body.deal_id = initialDealId;
      }

      // Hoisted above the try block (not declared inside it) so that
      // whatever was already streamed/collected is still visible to the
      // catch block below — a turn that errors out after a tool ran or a
      // CRM confirmation was requested shouldn't silently lose that
      // progress from the resulting error message.
      let currentContent = "";
      const toolCalls: Record<string, ToolCall> = {};
      const subAgents: Record<string, SubAgent> = {};
      const confirmations: Record<string, CrmConfirmation> = {};

      try {
        const response = await fetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json", ...authHeader },
          body: JSON.stringify(body),
          signal: abortControllerRef.current.signal,
        });

        if (response.status === 401) {
          redirectToLogin();
          return;
        }
        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }
        if (!response.body) {
          throw new Error("No response body");
        }

        for await (const event of parseSseEvents(response.body)) {
          switch (event.type) {
            case "start":
              setSessionId(event.session_id);
              if (wasCreatingSession && redirectOnSessionCreated) {
                onSessionCreated?.(event.session_id);
              }
              break;
            case "memory_building":
              setMemoryStatus({
                state: "building",
                company: event.company_name ?? undefined,
                sources: event.sources,
              });
              break;
            case "memory_ready":
              setMemoryStatus({
                state: "ready",
                sources: event.sources_fetched,
              });
              break;
            case "token":
              currentContent += event.content;
              setStreamingContent(currentContent);
              if (_usedDeepResearch(toolCalls)) {
                setShowCanvas(true);
                setCanvasContent(currentContent);
              }
              setTimeout(onScrollRequested, 50);
              break;
            case "tool_start":
            case "tool_end":
              toolCalls[event.tool.id] = event.tool;
              setActiveToolCalls(Object.values(toolCalls));
              // The deep_research tool call can start after some tokens have
              // already streamed in without qualifying for Canvas yet (the
              // `token` check above only looks forward) — catch that here so
              // the switch to Canvas happens the moment the tool is invoked,
              // not only on the next token.
              if (_usedDeepResearch(toolCalls)) {
                setShowCanvas(true);
                setCanvasContent(currentContent);
              }
              break;
            case "subagent_start":
            case "subagent_end":
              subAgents[event.subAgent.id] = event.subAgent;
              setActiveSubAgents(Object.values(subAgents));
              break;
            case "confirmation_required":
              confirmations[event.confirmation.id] = event.confirmation;
              break;
            case "integration_connect_requested":
              setIntegrationConnectRequest(event.provider);
              break;
            case "complete": {
              const assistantMessage: DeepAgentMessage = {
                id: crypto.randomUUID(),
                role: "assistant",
                content: currentContent,
                toolCalls: Object.values(toolCalls),
                subAgents: Object.values(subAgents),
                confirmations: Object.values(confirmations),
                created_at: new Date().toISOString(),
              };
              setMessages((prev) => [...prev, assistantMessage]);
              setStreamingContent("");
              setActiveToolCalls([]);
              setActiveSubAgents([]);
              if (_usedDeepResearch(toolCalls)) {
                setCanvasContent(_extractCanvasContent(currentContent));
                setCanvasTitle("Research");
                setShowCanvas(true);
              }
              setIsLoading(false);
              break;
            }
            case "error": {
              console.error("Stream error:", event.error);
              const errorMessage: DeepAgentMessage = {
                id: crypto.randomUUID(),
                role: "assistant",
                content: `Error: ${event.error}`,
                toolCalls: Object.values(toolCalls),
                subAgents: Object.values(subAgents),
                confirmations: Object.values(confirmations),
                created_at: new Date().toISOString(),
              };
              setMessages((prev) => [...prev, errorMessage]);
              setIsLoading(false);
              break;
            }
            case "keepalive":
              break;
          }
        }
      } catch (error) {
        if ((error as Error).name === "AbortError") {
          return;
        }
        console.error("Error sending message:", error);
        const text = error instanceof Error ? error.message : "Unknown error";
        // Carries forward whatever had already streamed in or been
        // requested before the error (e.g. a CRM confirmation the backend
        // already created) — otherwise a mid-turn failure silently drops it
        // from the chat even though it's still sitting in /inbox.
        const errorMessage: DeepAgentMessage = {
          id: crypto.randomUUID(),
          role: "assistant",
          content: currentContent
            ? `${currentContent}\n\nError: ${text}`
            : `Error: ${text}`,
          toolCalls: Object.values(toolCalls),
          subAgents: Object.values(subAgents),
          confirmations: Object.values(confirmations),
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, errorMessage]);
        setIsLoading(false);
      }
    },
    [
      isLoading,
      sessionId,
      initialDealId,
      initialSessionType,
      redirectOnSessionCreated,
      onSessionCreated,
      onScrollRequested,
    ]
  );

  const closeCanvas = useCallback(() => setShowCanvas(false), []);

  const dismissIntegrationConnectRequest = useCallback(
    () => setIntegrationConnectRequest(null),
    []
  );

  const resumeAfterIntegrationConnect = useCallback(
    (provider: string) => {
      setIntegrationConnectRequest(null);
      const name = provider.charAt(0).toUpperCase() + provider.slice(1);
      // A synthetic follow-up, not the literal original text — the agent
      // already has the real request in history; this just tells it the
      // blocker is gone so it retries without the user typing anything.
      void submit(`${name} is connected now — please continue with what I just asked.`);
    },
    [submit]
  );

  const updateConfirmation = useCallback((updated: CrmConfirmation) => {
    setMessages((prev) =>
      prev.map((msg) => {
        if (!msg.confirmations?.some((c) => c.id === updated.id)) {
          return msg;
        }
        return {
          ...msg,
          confirmations: msg.confirmations.map((c) =>
            c.id === updated.id ? updated : c
          ),
        };
      })
    );
  }, []);

  return {
    messages,
    sessionId,
    isLoading,
    streamingContent,
    activeToolCalls,
    activeSubAgents,
    canvasContent,
    canvasTitle,
    showCanvas,
    thinkingLabel,
    respondingLabel,
    memoryStatus,
    integrationConnectRequest,
    setMessages,
    setSessionId,
    setMemoryStatus,
    submit,
    updateConfirmation,
    closeCanvas,
    dismissIntegrationConnectRequest,
    resumeAfterIntegrationConnect,
  };
}
