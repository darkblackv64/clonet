"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { cn } from "@/lib/utils";

export interface EditableRowProps {
  initialValue: string;
  onSubmit: (next: string) => void | Promise<void>;
  onCancel: () => void;
}

export function EditableRow({
  initialValue,
  onSubmit,
  onCancel,
}: EditableRowProps) {
  const [value, setValue] = useState(initialValue);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  const commit = () => {
    const next = value.trim();
    if (!next || next === initialValue) {
      onCancel();
      return;
    }
    void onSubmit(next);
  };

  const handleKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      commit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
    }
  };

  return (
    <div className="mx-2 px-3 py-1 rounded-md bg-[var(--bg-hover)]">
      <input
        ref={inputRef}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={handleKey}
        onBlur={commit}
        className={cn(
          "w-full bg-transparent outline-none",
          "text-[13px] text-[var(--text-primary)]"
        )}
      />
    </div>
  );
}
