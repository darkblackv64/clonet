"use client";

import { Pencil, Trash2 } from "lucide-react";

import { DropdownMenu } from "@/components/ui/DropdownMenu";
import type { SessionResponse } from "@/lib/types";

import { EditableRow } from "./EditableRow";
import { SidebarRow } from "./SidebarRow";

export interface SidebarChatItemProps {
  session: SessionResponse;
  isActive: boolean;
  isEditing: boolean;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onRename: (next: string) => void | Promise<void>;
  onRequestDelete: (label: string) => void;
}

export function SidebarChatItem({
  session,
  isActive,
  isEditing,
  onStartEdit,
  onCancelEdit,
  onRename,
  onRequestDelete,
}: SidebarChatItemProps) {
  const label = session.title ?? "Untitled chat";

  if (isEditing) {
    return (
      <EditableRow
        initialValue={label}
        onSubmit={onRename}
        onCancel={onCancelEdit}
      />
    );
  }

  return (
    <SidebarRow
      href={`/chat/${session.id}`}
      label={label}
      isActive={isActive}
      actions={
        <DropdownMenu
          buttonLabel={`Chat options for ${label}`}
          items={[
            {
              label: "Rename",
              icon: <Pencil size={13} />,
              onSelect: onStartEdit,
            },
            {
              label: "Delete",
              icon: <Trash2 size={13} />,
              variant: "danger",
              onSelect: () => onRequestDelete(label),
            },
          ]}
        />
      }
    />
  );
}
