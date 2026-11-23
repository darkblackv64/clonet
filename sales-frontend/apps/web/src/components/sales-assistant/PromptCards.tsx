"use client";

import { useMemo, useState } from "react";

import { PromptCard } from "./PromptCard";

const QUICK_ACTION_PROMPTS: Record<string, string> = {
  "plan-pipeline": `Plan my pipeline from the projects I work in Clonett.

Start with my Clonett projects (not an external CRM). Rank them by urgency using what you
know: quiet projects, handoffs I just received, close dates coming up or passed, proposals
waiting, and large deals. Give me the top few to work this week, each with the reason and
one concrete next step. Then, only if a CRM is connected, point out where the CRM disagrees
with what the team has told you.`,

  "fix-stalled-deals": `Which of my projects have gone quiet?

List them, longest quiet first. For each: how long it has been quiet, what the CRM says,
and the latest handoff note if there is one. For the most important one, draft the next
message I should send.`,

  "attention-today": `What needs my attention today?

Look at my Clonett projects, rank them by urgency, and for each of the top few say why it
needs me and give one concrete next step. Do not ask me what "attention" means.`,

  "prepare-handoffs": `Prepare smooth handoffs between sales stages or team members.

Gather:
- Complete deal context and history
- Key stakeholder information and relationships
- Outstanding commitments and promises made
- Technical requirements and documentation
- Next steps and action items

Create a comprehensive handoff document with all critical information.`,

  "draft-followups": `Draft personalized follow-up messages for my deals.

Consider:
- Deal stage and context
- Last interaction and conversation history
- Outstanding commitments or promises
- Next logical step in the sales process
- Stakeholder preferences and communication style

Generate tailored follow-up messages for each deal that needs attention.`,

  "update-crm": `Review my recent sales activity and suggest CRM updates.

Identify:
- Deals that need stage updates based on recent progress
- Missing information that should be logged
- Activities that need to be recorded
- Contact information that needs updating
- Notes and call summaries that should be added

Provide a prioritized list of CRM updates with specific recommendations.`,

  "show-risks": `Identify risks and potential issues in my sales pipeline.

Analyze:
- Deals at risk of stalling or losing
- Competitive threats and market changes
- Internal blockers or resource constraints
- Customer satisfaction signals
- Contract or legal concerns

Flag all risks with severity levels and recommended mitigation strategies.`,

  "what-promised-acme": `Find all commitments and promises made to ACME.

Search through:
- Email threads and conversations
- Meeting notes and call recordings
- CRM activity history
- Proposal documents and contracts
- Internal team communications

Compile a complete list of all promises, commitments, and deliverables for ACME.`,

  "who-blocking-deal": `Identify who or what is blocking a specific deal from progressing.

Investigate:
- Decision makers and approval processes
- Missing information or requirements
- Budget or procurement constraints
- Competitive factors
- Internal blockers or resource issues

Provide a clear analysis of blockers with actionable recommendations to remove them.`,
};

const ALL_PROMPTS = [
  { id: "plan-pipeline", text: "Plan my pipeline", icons: ["chart", "salesforce", "hubspot"] },
  { id: "fix-stalled-deals", text: "Fix stalled deals", icons: ["alert-circle", "salesforce", "refresh"] },
  { id: "prepare-handoffs", text: "Prepare handoffs", icons: ["users", "file-text", "arrow-right"] },
  { id: "draft-followups", text: "Draft follow-ups", icons: ["mail", "message-square", "calendar"] },
  { id: "update-crm", text: "Update CRM", icons: ["database", "edit", "check-circle"] },
  { id: "attention-today", text: "What needs my attention today?", icons: ["alert-circle", "eye", "check-circle"] },
  { id: "what-promised-acme", text: "What did we promise ACME?", icons: ["file-check", "search", "list"] },
  { id: "who-blocking-deal", text: "Who is blocking this deal?", icons: ["user-x", "lock", "help-circle"] },
];

interface PromptCardsProps {
  onPromptSelect: (promptText: string) => void;
  shuffleKey?: number;
}

export function PromptCards({ onPromptSelect, shuffleKey = 0 }: PromptCardsProps) {
  const [displayCount] = useState(8);

  const shuffledPrompts = useMemo(() => {
    const shuffled = [...ALL_PROMPTS];
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(((shuffleKey + i) * 9301 + 49297) % 233280 / 233280 * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    return shuffled.slice(0, displayCount);
  }, [shuffleKey, displayCount]);

  const leftColumn = shuffledPrompts.slice(0, Math.ceil(shuffledPrompts.length / 2));
  const rightColumn = shuffledPrompts.slice(Math.ceil(shuffledPrompts.length / 2));

  const handlePromptClick = (promptId: string, displayText: string) => {
    const fullPrompt = QUICK_ACTION_PROMPTS[promptId] || displayText;
    onPromptSelect(fullPrompt);
  };

  return (
    <section className="w-full">
      {/* Section Header */}
      <h2 className="text-[20px] md:text-[22px] font-semibold text-[var(--text-primary)] mb-6">
        Quick Actions
      </h2>

      {/* Cards Grid - 2 columns on desktop, 1 on mobile */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Left Column */}
        <div className="flex flex-col gap-4">
          {leftColumn.map((prompt) => (
            <PromptCard
              key={prompt.id}
              text={prompt.text}
              icons={prompt.icons}
              onClick={() => handlePromptClick(prompt.id, prompt.text)}
            />
          ))}
        </div>

        {/* Right Column */}
        <div className="flex flex-col gap-4">
          {rightColumn.map((prompt) => (
            <PromptCard
              key={prompt.id}
              text={prompt.text}
              icons={prompt.icons}
              onClick={() => handlePromptClick(prompt.id, prompt.text)}
            />
          ))}
        </div>
      </div>
    </section>
  );
}
