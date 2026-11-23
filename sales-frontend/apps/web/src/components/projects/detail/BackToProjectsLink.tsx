"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";

export function BackToProjectsLink() {
  return (
    <Link
      href="/projects"
      className="inline-flex items-center gap-1.5 text-sm text-[var(--text-secondary)] hover:text-[var(--text-primary)] mb-4"
    >
      <ArrowLeft size={14} />
      Back to projects
    </Link>
  );
}
