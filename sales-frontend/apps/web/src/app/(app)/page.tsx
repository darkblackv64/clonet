"use client";

import { ChatView } from "@/components/chat";

export default function Home() {
  return <ChatView showLanding redirectOnSessionCreated />;
}
