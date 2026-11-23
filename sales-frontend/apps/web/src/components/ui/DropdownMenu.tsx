"use client";

import { MoreHorizontal } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { cn } from "@/lib/utils";

export interface DropdownItem {
  label: string;
  icon?: React.ReactNode;
  onSelect: () => void;
  variant?: "default" | "danger";
}

export interface DropdownMenuProps {
  items: DropdownItem[];
  buttonLabel: string;
  triggerClassName?: string;
  align?: "start" | "end";
  size?: "sm" | "md";
}

export function DropdownMenu({
  items,
  buttonLabel,
  triggerClassName,
  align = "end",
  size = "sm",
}: DropdownMenuProps) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [coords, setCoords] = useState<{ top: number; left: number } | null>(
    null
  );

  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const menuWidth = size === "sm" ? 160 : 200;
    const left =
      align === "end" ? rect.right - menuWidth : rect.left;
    setCoords({ top: rect.bottom + 4, left: Math.max(8, left) });
  }, [open, align, size]);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (
        triggerRef.current?.contains(target) ||
        menuRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    const onScroll = () => setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [open]);

  const handleSelect = (item: DropdownItem) => {
    setOpen(false);
    item.onSelect();
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={buttonLabel}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setOpen((prev) => !prev);
        }}
        className={cn(
          "p-1 rounded-md text-[var(--text-tertiary)]",
          "opacity-40 group-hover:opacity-100 focus:opacity-100",
          "hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]",
          open && "opacity-100 text-[var(--text-primary)] bg-[var(--bg-hover)]",
          triggerClassName
        )}
      >
        <MoreHorizontal size={14} />
      </button>

      {open &&
        coords &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            role="menu"
            style={{ top: coords.top, left: coords.left }}
            className={cn(
              "fixed z-[3100] py-1 rounded-md shadow-lg text-[13px]",
              "border border-[var(--border-default)] bg-[var(--bg-sidebar)]",
              size === "sm" ? "min-w-[160px]" : "min-w-[200px]"
            )}
          >
            {items.map((item) => (
              <button
                key={item.label}
                type="button"
                role="menuitem"
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  handleSelect(item);
                }}
                className={cn(
                  "w-full flex items-center gap-2 px-3 py-1.5 text-left",
                  "hover:bg-[var(--bg-hover)]",
                  item.variant === "danger"
                    ? "text-red-400 hover:text-red-300"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                )}
              >
                {item.icon && (
                  <span className="flex-shrink-0">{item.icon}</span>
                )}
                <span>{item.label}</span>
              </button>
            ))}
          </div>,
          document.body
        )}
    </>
  );
}
