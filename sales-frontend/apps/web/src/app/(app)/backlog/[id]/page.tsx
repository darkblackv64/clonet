"use client";

import { useParams } from "next/navigation";

import { LeadDetailPanel } from "@/components/leads/LeadDetailPanel";
import { MainContent } from "@/components/layout";

export default function LeadDetailPage() {
  const params = useParams<{ id: string }>();

  return (
    <MainContent className="pt-10">
      <LeadDetailPanel leadId={params.id} />
    </MainContent>
  );
}
