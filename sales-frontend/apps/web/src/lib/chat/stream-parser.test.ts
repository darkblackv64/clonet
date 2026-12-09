import { describe, expect, it } from "vitest";

import { parseSseEvents } from "./stream-parser";

/** Turns a raw SSE-formatted string into the ReadableStream<Uint8Array> the
 * real parser consumes from a fetch() response body. */
function streamFrom(raw: string): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(raw));
      controller.close();
    },
  });
}

async function collect(raw: string) {
  const events = [];
  for await (const event of parseSseEvents(streamFrom(raw))) {
    events.push(event);
  }
  return events;
}

describe("parseSseEvents", () => {
  it("parses a default-type event with a JSON data payload carrying its own type", async () => {
    const raw = `data: ${JSON.stringify({ type: "start", session_id: "abc-123" })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "start", session_id: "abc-123" }]);
  });

  it("parses an explicit event: line combined with a data: line", async () => {
    const raw = `event: token\ndata: ${JSON.stringify({ content: "Hello" })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "token", content: "Hello" }]);
  });

  it("parses multiple events separated by blank lines", async () => {
    const raw =
      `data: ${JSON.stringify({ type: "start", session_id: "s1" })}\n\n` +
      `data: ${JSON.stringify({ type: "token", content: "Hi" })}\n\n` +
      `data: ${JSON.stringify({ type: "complete" })}\n\n`;
    const events = await collect(raw);
    expect(events.map((e) => e.type)).toEqual(["start", "token", "complete"]);
  });

  it("handles a tool_start event with a nested tool payload", async () => {
    const raw = `event: tool_start\ndata: ${JSON.stringify({
      tool: { id: "t1", name: "deep_research", status: "pending" },
    })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([
      { type: "tool_start", tool: { id: "t1", name: "deep_research", status: "pending" } },
    ]);
  });

  it("handles a confirmation_required event with a nested confirmation payload", async () => {
    const confirmation = {
      id: "c1",
      user_id: "u1",
      session_id: null,
      deal_id: null,
      lead_id: null,
      provider: "gmail",
      action: "send_email",
      status: "pending",
      summary: "Send email to lead@acme.com",
      payload: {},
      result: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
    const raw = `event: confirmation_required\ndata: ${JSON.stringify({ confirmation })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "confirmation_required", confirmation }]);
  });

  it("handles an integration_connect_requested event", async () => {
    const raw = `event: integration_connect_requested\ndata: ${JSON.stringify({ provider: "gmail" })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "integration_connect_requested", provider: "gmail" }]);
  });

  it("normalizes both 'ping' and 'keepalive' event names to keepalive", async () => {
    const raw = `event: ping\ndata: \n\nevent: keepalive\ndata: \n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "keepalive" }, { type: "keepalive" }]);
  });

  it("non-JSON error data doesn't carry the raw text through (normalizeEvent only accepts object payloads)", async () => {
    const raw = `event: error\ndata: something broke\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "error", error: "{}" }]);
  });

  it("preserves the real error message when error data is proper JSON", async () => {
    const raw = `event: error\ndata: ${JSON.stringify({ error: "provider down" })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "error", error: "provider down" }]);
  });

  it("drops an unrecognized event type silently", async () => {
    const raw = `event: some_future_event\ndata: {"foo": "bar"}\n\ndata: ${JSON.stringify({ type: "complete" })}\n\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "complete", session_id: undefined }]);
  });

  it("handles a trailing event with no final blank line", async () => {
    const raw = `data: ${JSON.stringify({ type: "start", session_id: "s1" })}`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "start", session_id: "s1" }]);
  });

  it("strips trailing \\r from CRLF-terminated lines", async () => {
    const raw = `event: token\r\ndata: ${JSON.stringify({ content: "Hi" })}\r\n\r\n`;
    const events = await collect(raw);
    expect(events).toEqual([{ type: "token", content: "Hi" }]);
  });

  it("splits a single event across multiple stream chunks", async () => {
    const encoder = new TextEncoder();
    const payload = JSON.stringify({ type: "start", session_id: "chunked" });
    const full = `data: ${payload}\n\n`;
    const splitPoint = Math.floor(full.length / 2);
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(full.slice(0, splitPoint)));
        controller.enqueue(encoder.encode(full.slice(splitPoint)));
        controller.close();
      },
    });
    const events = [];
    for await (const event of parseSseEvents(stream)) {
      events.push(event);
    }
    expect(events).toEqual([{ type: "start", session_id: "chunked" }]);
  });

  it("returns no events for an empty stream", async () => {
    const events = await collect("");
    expect(events).toEqual([]);
  });
});
