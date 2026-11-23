"use client";

import { NewChatDialog } from "@/components/chat";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { PromptDialog } from "@/components/ui/PromptDialog";
import type { Deal, SessionResponse } from "@/lib/types";

export type ProjectPageDialog =
  | { kind: "none" }
  | { kind: "newChat" }
  | { kind: "renameProject" }
  | { kind: "deleteProject" }
  | { kind: "renameChat"; session: SessionResponse }
  | { kind: "deleteChat"; session: SessionResponse };

export interface ProjectDialogsProps {
  dialog: ProjectPageDialog;
  deal: Deal;
  onClose: () => void;
  onCreateChat: (title: string | null) => void | Promise<void>;
  onRenameProject: (name: string) => void | Promise<void>;
  onDeleteProject: () => void | Promise<void>;
  onRenameChat: (title: string) => void | Promise<void>;
  onDeleteChat: () => void | Promise<void>;
}

export function ProjectDialogs({
  dialog,
  deal,
  onClose,
  onCreateChat,
  onRenameProject,
  onDeleteProject,
  onRenameChat,
  onDeleteChat,
}: ProjectDialogsProps) {
  const renameChatInitial =
    dialog.kind === "renameChat" ? dialog.session.title ?? "" : "";
  const deleteChatTitle =
    dialog.kind === "deleteChat"
      ? dialog.session.title ?? "Untitled chat"
      : "";

  return (
    <>
      <NewChatDialog
        open={dialog.kind === "newChat"}
        projectName={deal.name}
        onCancel={onClose}
        onSubmit={async (title) => {
          onClose();
          await onCreateChat(title);
        }}
      />

      <PromptDialog
        open={dialog.kind === "renameProject"}
        title="Rename project"
        label="Project name"
        placeholder="Acme Q2 expansion"
        initialValue={deal.name}
        confirmLabel="Save"
        onSubmit={onRenameProject}
        onCancel={onClose}
      />

      <ConfirmDialog
        open={dialog.kind === "deleteProject"}
        variant="danger"
        title="Delete project?"
        message={<DeleteProjectMessage name={deal.name} />}
        confirmLabel="Delete"
        onConfirm={onDeleteProject}
        onCancel={onClose}
      />

      <PromptDialog
        open={dialog.kind === "renameChat"}
        title="Rename chat"
        label="Title"
        initialValue={renameChatInitial}
        confirmLabel="Save"
        onSubmit={onRenameChat}
        onCancel={onClose}
      />

      <ConfirmDialog
        open={dialog.kind === "deleteChat"}
        variant="danger"
        title="Delete chat?"
        message={
          dialog.kind === "deleteChat" ? (
            <DeleteChatMessage title={deleteChatTitle} />
          ) : null
        }
        confirmLabel="Delete"
        onConfirm={onDeleteChat}
        onCancel={onClose}
      />
    </>
  );
}

interface DeleteProjectMessageProps {
  name: string;
}

function DeleteProjectMessage({ name }: DeleteProjectMessageProps) {
  return (
    <>
      <span className="font-medium text-[var(--text-primary)]">{name}</span>
      {" "}
      and all of its chats and memory will be permanently removed. This
      can&apos;t be undone.
    </>
  );
}

interface DeleteChatMessageProps {
  title: string;
}

function DeleteChatMessage({ title }: DeleteChatMessageProps) {
  return (
    <>
      <span className="font-medium text-[var(--text-primary)]">{title}</span>
      {" "}
      will be permanently removed. This can&apos;t be undone.
    </>
  );
}
