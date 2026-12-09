import type { SubAgent, ToolCall } from "@/lib/deep-agent-types";
import type { CrmConfirmation } from "@/lib/types";

export type SseEvent =
  | { type: "start"; session_id: string }
  | {
      type: "memory_building";
      company_name?: string | null;
      sources?: string[];
      deal_id?: string | null;
    }
  | {
      type: "memory_ready";
      sources_fetched?: string[];
      deal_id?: string | null;
    }
  | { type: "token"; content: string }
  | { type: "tool_start"; tool: ToolCall }
  | { type: "tool_end"; tool: ToolCall }
  | { type: "subagent_start"; subAgent: SubAgent }
  | { type: "subagent_end"; subAgent: SubAgent }
  | { type: "confirmation_required"; confirmation: CrmConfirmation }
  | { type: "integration_connect_requested"; provider: string }
  | { type: "complete"; session_id?: string }
  | { type: "error"; error: string }
  | { type: "keepalive" };

function normalizeEvent(eventType: string, data: unknown): SseEvent | null {
  const payload =
    data && typeof data === "object" ? (data as Record<string, unknown>) : {};

  switch (eventType) {
    case "start":
      return {
        type: "start",
        session_id: String(payload.session_id ?? ""),
      };
    case "memory_building":
      return {
        type: "memory_building",
        company_name: (payload.company_name as string | null) ?? null,
        sources: Array.isArray(payload.sources)
          ? (payload.sources as string[])
          : undefined,
        deal_id: (payload.deal_id as string | null) ?? null,
      };
    case "memory_ready":
      return {
        type: "memory_ready",
        sources_fetched: Array.isArray(payload.sources_fetched)
          ? (payload.sources_fetched as string[])
          : undefined,
        deal_id: (payload.deal_id as string | null) ?? null,
      };
    case "token":
      return {
        type: "token",
        content: typeof payload.content === "string" ? payload.content : "",
      };
    case "tool_start":
    case "tool_end": {
      const tool =
        payload.tool && typeof payload.tool === "object"
          ? (payload.tool as ToolCall)
          : (payload as unknown as ToolCall);
      return { type: eventType, tool };
    }
    case "subagent_start":
    case "subagent_end": {
      const subAgent =
        payload.subAgent && typeof payload.subAgent === "object"
          ? (payload.subAgent as SubAgent)
          : (payload as unknown as SubAgent);
      return { type: eventType, subAgent };
    }
    case "confirmation_required": {
      const confirmation =
        payload.confirmation && typeof payload.confirmation === "object"
          ? (payload.confirmation as CrmConfirmation)
          : (payload as unknown as CrmConfirmation);
      return { type: "confirmation_required", confirmation };
    }
    case "integration_connect_requested":
      return {
        type: "integration_connect_requested",
        provider: String(payload.provider ?? ""),
      };
    case "complete":
      return {
        type: "complete",
        session_id:
          typeof payload.session_id === "string"
            ? payload.session_id
            : undefined,
      };
    case "error":
      return {
        type: "error",
        error:
          typeof payload.error === "string"
            ? payload.error
            : JSON.stringify(payload),
      };
    case "ping":
    case "keepalive":
      return { type: "keepalive" };
    default:
      return null;
  }
}

/** Parse an SSE response body into typed events. */
export async function* parseSseEvents(
  body: ReadableStream<Uint8Array>
): AsyncGenerator<SseEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let eventType = "message";
  let dataLines: string[] = [];

  const flush = (): SseEvent | null => {
    if (dataLines.length === 0) {
      eventType = "message";
      return null;
    }
    const raw = dataLines.join("\n");
    dataLines = [];
    const currentType = eventType;
    eventType = "message";

    let parsed: unknown = raw;
    try {
      parsed = JSON.parse(raw);
    } catch {
      // keep raw string
    }

    if (
      parsed &&
      typeof parsed === "object" &&
      "type" in (parsed as object) &&
      currentType === "message"
    ) {
      const obj = parsed as Record<string, unknown>;
      return normalizeEvent(String(obj.type), obj);
    }

    return normalizeEvent(currentType, parsed);
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let newlineIndex = buffer.indexOf("\n");
      while (newlineIndex >= 0) {
        let line = buffer.slice(0, newlineIndex);
        buffer = buffer.slice(newlineIndex + 1);
        if (line.endsWith("\r")) line = line.slice(0, -1);

        if (line === "") {
          const event = flush();
          if (event) yield event;
        } else if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }

        newlineIndex = buffer.indexOf("\n");
      }
    }

    if (buffer.length > 0) {
      const line = buffer.endsWith("\r") ? buffer.slice(0, -1) : buffer;
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    const trailing = flush();
    if (trailing) yield trailing;
  } finally {
    reader.releaseLock();
  }
}
