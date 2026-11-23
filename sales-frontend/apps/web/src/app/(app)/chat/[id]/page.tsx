"use client";

import { useParams } from "next/navigation";

import { ChatView } from "@/components/chat";

export default function ChatPage() {
  const params = useParams<{ id: string }>();
  const sessionId = params?.id;

  if (!sessionId) {
    return null;
  }

  return <ChatView initialSessionId={sessionId} />;
}
