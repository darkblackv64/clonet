"use client";

import { Pencil, Trash2 } from "lucide-react";

import { DropdownMenu } from "@/components/ui/DropdownMenu";
import type { Deal } from "@/lib/types";

import { EditableRow } from "./EditableRow";
import { SidebarRow } from "./SidebarRow";

export interface SidebarProjectItemProps {
  deal: Deal;
  isActive: boolean;
  isEditing: boolean;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onRename: (next: string) => void | Promise<void>;
  onRequestDelete: (label: string) => void;
}

export function SidebarProjectItem({
  deal,
  isActive,
  isEditing,
  onStartEdit,
  onCancelEdit,
  onRename,
  onRequestDelete,
}: SidebarProjectItemProps) {
  if (isEditing) {
    return (
      <EditableRow
        initialValue={deal.name}
        onSubmit={onRename}
        onCancel={onCancelEdit}
      />
    );
  }

  return (
    <SidebarRow
      href={`/projects/${deal.id}`}
      label={deal.name}
      meta={deal.company_name ?? undefined}
      isActive={isActive}
      actions={
        <DropdownMenu
          buttonLabel={`Project options for ${deal.name}`}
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
              onSelect: () => onRequestDelete(deal.name),
            },
          ]}
        />
      }
    />
  );
}
