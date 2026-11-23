"use client";

import type { SessionResponse } from "@/lib/types";

import { ProjectChatItem } from "./ProjectChatItem";

export interface ProjectChatListProps {
  sessions: SessionResponse[];
  onRename: (session: SessionResponse) => void;
  onDelete: (session: SessionResponse) => void;
}

export function ProjectChatList({
  sessions,
  onRename,
  onDelete,
}: ProjectChatListProps) {
  return (
    <div className="space-y-3">
      <h2 className="text-sm font-semibold text-[var(--text-secondary)] uppercase tracking-wider">
        Chats ({sessions.length})
      </h2>
      {sessions.length === 0 ? (
        <div className="text-sm text-[var(--text-tertiary)] border border-dashed border-[var(--border-default)] rounded-xl p-6 text-center">
          No chats yet. Start the first conversation for this project.
        </div>
      ) : (
        <ul className="space-y-2">
          {sessions.map((session) => (
            <ProjectChatItem
              key={session.id}
              session={session}
              onRename={onRename}
              onDelete={onDelete}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
