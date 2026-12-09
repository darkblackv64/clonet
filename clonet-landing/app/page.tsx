'use client';

import Image from 'next/image';
import { BookDemoButton } from '@/components/BookDemoButton';
import PricingSection from './PricingSection';

export default function HomePage() {
  return (
    <>
      <header className="sticky top-0 z-[100] h-[var(--header-height)] flex items-center bg-[var(--bg)] border-b border-[var(--line)] backdrop-blur-sm bg-opacity-95">
        <div className="w-full flex items-center justify-between">
          {/* Left: logo + main nav */}
          <div className="flex items-center gap-10">
            <a href="/" className="inline-flex items-center gap-2 sm:gap-2.5 no-underline text-[var(--text)] text-[22px] sm:text-2xl lg:text-3xl font-medium">
              <Image src="/images/logo_dark.png" alt="" width={40} height={40} className="block w-7 h-7 sm:w-8 sm:h-8 lg:w-10 lg:h-10" />
              <span>Clonett</span>
            </a>
            <div className="nav-links flex items-center gap-8">
              <a href="#integrations" className="text-[var(--text-muted)] no-underline text-[20px] font-normal hover:text-[var(--text)]">Integrations</a>
              <a href="#pricing" className="text-[var(--text-muted)] no-underline text-[20px] font-normal hover:text-[var(--text)]">Pricing</a>
            </div>
          </div>
          {/* Right: CTA */}
          <nav className="flex items-center gap-4">
            <BookDemoButton size="md" variant="ghost" />
          </nav>
        </div>
      </header>

      <div className="main-content">
        <div className="layout-line layout-line--left" aria-hidden />
        <div className="layout-line layout-line--right" aria-hidden />

        {/* Hero */}
        <section className="hero-section w-full min-h-[480px] sm:min-h-[620px] lg:min-h-[820px] flex flex-col items-center justify-center text-center py-16 px-4 relative overflow-hidden">
          <div className="absolute inset-0 hero-grain pointer-events-none" aria-hidden />

          <div className="max-w-[1500px] mx-auto relative z-[1]">
            <h1 className="m-0 mb-8 hero-title text-[120px] font-bold leading-[1.02] tracking-[-0.03em]">
              Make your revenue <br /> team{' '}
              <span className="hero-swoosh-wrap">
                move as one
                <svg className="hero-swoosh" viewBox="0 0 600 44" aria-hidden>
                  <path pathLength={1} d="M6 28 C 80 4, 150 40, 250 22 S 400 2, 480 24 S 560 36, 594 10" />
                </svg>
              </span>
            </h1>
            <div className="mb-10">
              <p className="m-0 hero-sub text-[26px] font-normal leading-snug">
                Clonett keeps one shared truth for every deal and runs the next steps across your tools.
              </p>
              <p className="m-0 mt-1 hero-sub text-[26px] font-normal leading-snug">
                So SDRs, AEs, and CS never lose context, and your CRM stays accurate without busywork.
              </p>
            </div>
            {/* CTAs */}
            <div className="flex flex-col items-center gap-4">
              <BookDemoButton size="xl" variant="solid" />
              {/* Trust line: keep it verifiable. No user counts until they are real. */}
              <p className="m-0 hero-proof text-[18px] font-normal">
                Open source. Nothing is sent until you approve it.
              </p>
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Compare */}
        <section className="compare-section w-full pt-15 relative">
          <div className="w-full pb-15 border-b border-[#373737] relative z-[2]">
            <h2 className="m-0 mx-auto font-normal text-[var(--text)] flex flex-col items-center text-center max-w-full">
              <span className="text-[38px] leading-tight">Single-player AI makes reps faster.</span>
              <span className="text-[56px] leading-tight">Multiplayer AI makes teams move together.</span>
            </h2>
          </div>
          <div className="compare-grid flex w-full relative">
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 pt-15 px-4 flex flex-col items-center">
              <div className="flex flex-col gap-6 items-center text-center w-full flex-1">
                <div className="flex gap-2 items-center justify-center w-full">
                  <Image src="/images/singleplayer_vertical.svg" alt="" width={80} height={175} priority className="block h-[175px] w-auto" />
                  <div className="flex flex-col items-center text-center flex-[0_1_auto] max-w-fit">
                    <h3 className="m-0 mb-2 text-[26px] font-normal text-[var(--text)]">Single-player (AI 1.0)</h3>
                    <ul className="m-0 mx-auto pl-5 text-[19px] text-[var(--text-muted)] leading-snug list-disc text-left max-w-full">
                      <li>Each rep has their own notes and chats</li>
                      <li>Insights stay private</li>
                      <li>CRM gets updated late (or never)</li>
                      <li>Handoffs break (SDR → AE → CS)</li>
                      <li>Managers still chase status</li>
                    </ul>
                  </div>
                </div>
                <div className="w-[calc(100%+2rem)] -mx-4 mt-auto flex-shrink-0">
                  <Image src="/images/singleplayer.webp" alt="Single-player AI" width={470} height={300} priority className="w-full h-auto object-contain object-bottom" />
                </div>
              </div>
            </div>
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 pt-15 px-4 flex flex-col items-center">
              <div className="flex flex-col gap-6 items-center text-center w-full flex-1">
                <div className="flex gap-2 items-center justify-center w-full">
                  <Image src="/images/multiplayer_vertical.svg" alt="" width={80} height={175} priority className="block h-[175px] w-auto" />
                  <div className="flex flex-col items-center text-center flex-[0_1_auto] max-w-fit">
                    <h3 className="m-0 mb-2 text-[26px] font-normal text-[var(--text)]">Multiplayer (AI 2.0)</h3>
                    <ul className="m-0 mx-auto pl-5 text-[19px] text-[var(--text)] leading-snug list-disc text-left max-w-full">
                      <li>One shared Deal Truth for everyone</li>
                      <li>Decisions, owners, and deadlines are visible</li>
                      <li>Updates run across HubSpot/Salesforce + Slack + email</li>
                      <li>Clean handoffs (SDR → AE → CS) with full context</li>
                      <li>Everyone can ask based on one organizational memory.</li>
                    </ul>
                  </div>
                </div>
                <div className="w-[calc(100%+2rem)] -mx-4 mt-auto flex-shrink-0">
                  <Image src="/images/multiplayer.webp" alt="Multiplayer AI" width={470} height={300} priority className="w-full h-auto object-contain object-bottom" />
                </div>
              </div>
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* COMMENTED OUT: Tagline + Workflow + Meetings sections (kept for later) -- Tagline
        <section className="tagline-section w-full">
          <div className="py-15 border-b border-[#373737]">
            <p className="m-0 font-normal text-[var(--text)] text-center text-[38px] leading-tight mb-1">Notetakers record meetings. Clonett coordinates the team.</p>
            <p className="m-0 font-normal text-[var(--text)] text-center text-[56px] leading-tight">From meeting to execution — automatically.</p>
          </div>
        </section>

        Workflow
        <section className="workflow-section w-full">
          <div className="workflow-block flex w-full min-h-[463px] items-stretch [&:not(:last-child)]:border-b border-line">
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 flex flex-col justify-center py-12 px-[var(--gutter)]">
              <h3 className="m-0 mb-6 text-[32px] font-normal text-[var(--text)] leading-tight text-left">Before the meeting: Ready, Automatically.</h3>
              <ul className="m-0 pl-5 w-full max-w-[520px] text-[19px] font-normal text-[var(--text)] leading-relaxed list-disc text-left">
                <li className="mb-2">Pulls the latest Deal Truth from your CRM, email, Slack, and past calls</li>
                <li className="mb-2">Shows what matters now: goal, risks, blockers, and next step</li>
                <li className="mb-2">Lists open promises with owners and due dates</li>
                <li className="mb-2">Suggests 3-5 best questions to move the deal forward</li>
                <li className="mb-2">For team meetings, shows what changed since the last review</li>
              </ul>
            </div>
            <div className="workflow-img-wrap flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 overflow-hidden">
              <Image src="/images/before.webp" alt="Before the meeting" width={731} height={463} loading="lazy" className="w-full h-full object-cover block" />
            </div>
          </div>
          <div className="workflow-block flex w-full min-h-[463px] items-stretch [&:not(:last-child)]:border-b border-line">
            <div className="workflow-img-wrap flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 overflow-hidden">
              <Image src="/images/during.webp" alt="During the meeting" width={731} height={463} loading="lazy" className="w-full h-full object-cover block" />
            </div>
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 flex flex-col justify-center py-12 px-[var(--gutter)]">
              <h3 className="m-0 mb-6 text-[32px] font-normal text-[var(--text)] leading-tight text-left">During the meeting: Aligned, Automatically.</h3>
              <ul className="m-0 pl-5 w-full max-w-[520px] text-[19px] font-normal text-[var(--text)] leading-relaxed list-disc text-left">
                <li className="mb-2">Ask Clonett: &quot;What did we promise?&quot; &quot;What&apos;s the real blocker?&quot;</li>
                <li className="mb-2">Captures decisions + commitments (not notes)</li>
                <li className="mb-2">Turns vague talk into clear owners and exact deadlines</li>
                <li className="mb-2">Flags changes that impact forecast (stage, amount, close date)</li>
                <li className="mb-2">Builds a live Deal Truth draft you can approve</li>
              </ul>
            </div>
          </div>
          <div className="workflow-block flex w-full min-h-[463px] items-stretch [&:not(:last-child)]:border-b border-line">
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 flex flex-col justify-center py-12 px-[var(--gutter)]">
              <h3 className="m-0 mb-6 text-[32px] font-normal text-[var(--text)] leading-tight text-left">After the meeting: Execute, Automatically.</h3>
              <ul className="m-0 pl-5 w-full max-w-[520px] text-[19px] font-normal text-[var(--text)] leading-relaxed list-disc text-left">
                <li className="mb-2">Produces the official Deal Truth update (not a recap)</li>
                <li className="mb-2">In agent mode, it can:
                  <ul className="mt-1 mb-1 ml-6 pl-6 list-[circle] leading-snug [&>li]:mb-[0.15em]">
                    <li>update HubSpot/Salesforce fields</li>
                    <li>draft and send follow-ups</li>
                    <li>create tasks for Legal/Security/RevOps</li>
                    <li>post a deal update in Slack</li>
                    <li>schedule the next meeting</li>
                    <li>more...</li>
                  </ul>
                </li>
                <li className="mb-2">Generates a clean handoff packet (SDR → AE → CS) when needed</li>
                <li className="mb-2">Everything is logged, shareable, and easy to find later</li>
              </ul>
            </div>
            <div className="workflow-img-wrap flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 overflow-hidden">
              <Image src="/images/after.webp" alt="After the meeting" width={731} height={463} loading="lazy" className="w-full h-full object-cover block" />
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        Meetings
        <section className="meetings-section w-full">
          <div className="pt-15 pb-15 text-center">
            <h2 className="m-0 mb-2 font-normal text-[var(--text)] flex flex-col items-center gap-0">
              <span className="text-[56px] leading-tight block">Two meeting streams.</span>
              <span className="text-[56px] leading-tight block">One shared Deal Truth.</span>
            </h2>
            <p className="m-0 text-[22px] font-normal text-[var(--text-muted)] leading-normal text-center">
              Clonett learns from customer and team meetings, keeps everyone aligned, and runs the next steps.
            </p>
          </div>
          <div className="flex w-full items-stretch relative meetings-section__row">
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 flex flex-col">
              <Image src="/images/customer_meetings.webp" alt="Customer meetings" width={670} height={361} loading="lazy" className="w-full h-auto block" />
              <div className="py-6 px-6 max-w-[520px] mx-auto text-center">
                <h3 className="m-0 mb-3 text-[30px] font-normal text-[var(--text)] leading-snug">
                  Customer meetings <br /> (with prospects &amp; customers)
                </h3>
                <ul className="m-0 mx-auto pl-5 text-[19px] font-normal text-[var(--text-muted)] leading-normal list-disc text-left">
                  <li className="mb-1.5">Captures commitments, risks, and next steps</li>
                  <li className="mb-1.5">Tracks what we promised, who owns it, and when it&apos;s due</li>
                  <li>Updates the Deal Truth so the whole team sees the same reality</li>
                </ul>
              </div>
            </div>
            <div className="flex-[0_0_50%] w-1/2 max-w-[50%] min-w-0 flex flex-col">
              <Image src="/images/team_meetings.webp" alt="Team meetings" width={670} height={361} loading="lazy" className="w-full h-auto block" />
              <div className="py-6 px-6 max-w-[520px] mx-auto text-center">
                <h3 className="m-0 mb-3 text-[30px] font-normal text-[var(--text)] leading-snug">
                  Team meetings <br /> (pipeline, forecast, handoffs)
                </h3>
                <ul className="m-0 mx-auto pl-5 text-[19px] font-normal text-[var(--text-muted)] leading-normal list-disc text-left">
                  <li className="mb-1.5">Captures decisions, owners, and priorities</li>
                  <li className="mb-1.5">Flags what changed: stage, amount, close date, blockers</li>
                  <li>Creates clean handoffs across SDR → AE → CS</li>
                </ul>
              </div>
            </div>
          </div>
        </section>
        */}

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Roles intro */}
        <section className="w-full roles-intro">
          <div className="py-15 px-[var(--gutter)]">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Built for every revenue role</h2>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">SDRs, BDRs, AEs, CS, managers, and founders all use the same Clonett—so everyone works from the same deal truth. Examples by role:</p>
          </div>
          <div className="grid grid-cols-2 w-full roles-intro__row">
            <div className="roles-intro__cell border-l border-line box-border overflow-hidden" style={{ aspectRatio: '367/379' }}>
              <Image src="/images/hos.webp" alt="" width={367} height={379} loading="lazy" className="w-full h-auto block" />
            </div>
            <div className="roles-intro__cell border-l border-line box-border overflow-hidden" style={{ aspectRatio: '367/379' }}>
              <Image src="/images/sdr.webp" alt="" width={367} height={379} loading="lazy" className="w-full h-auto block" />
            </div>
            <div className="roles-intro__cell border-l border-line box-border overflow-hidden" style={{ aspectRatio: '367/379' }}>
              <Image src="/images/cs.webp" alt="" width={367} height={379} loading="lazy" className="w-full h-auto block" />
            </div>
            <div className="roles-intro__cell border-l border-line box-border overflow-hidden" style={{ aspectRatio: '367/379' }}>
              <Image src="/images/hor.webp" alt="" width={367} height={379} loading="lazy" className="w-full h-auto block" />
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Features two - first grid */}
        <section className="features-two grid grid-cols-2 auto-rows-auto gap-y-15 w-full relative pt-15">
          <div className="px-[var(--gutter)] min-w-0">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Feature Rich.</h2>
            <p className="m-0 mb-3 text-[22px] font-normal text-[var(--text)] leading-snug">Ask or Act (Agent Mode).</p>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">Ask questions or tell Clonett to run the next steps across your tools—powered by calls, meetings, and your revenue stack.</p>
          </div>
          <div className="px-[var(--gutter)] min-w-0">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Reliable Responses.</h2>
            <p className="m-0 mb-3 text-[22px] font-normal text-[var(--text)] leading-snug">One Deal Truth, not scattered notes.</p>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">Clonett answers from real sources and keeps one shared Deal Truth—so everyone sees the same reality and the CRM stays accurate.</p>
          </div>
          <div className="min-w-0">
            <Image src="/images/feature.webp" alt="" width={600} height={400} loading="lazy" className="w-full h-auto object-contain object-left-top" />
          </div>
          <div className="min-w-0">
            <Image src="/images/reliable.webp" alt="" width={600} height={400} loading="lazy" className="w-full h-auto object-contain object-left-top" />
          </div>
        </section>

        {/* Features two - second grid */}
        <section className="features-two grid grid-cols-2 auto-rows-auto gap-y-15 w-full relative pt-15">
          <div className="px-[var(--gutter)] min-w-0">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Customizable.</h2>
            <p className="m-0 mb-3 text-[22px] font-normal text-[var(--text)] leading-snug">Fits your revenue motion.</p>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">Match Clonett to your process.</p>
            <ul className="mt-2 mb-0 pl-5 text-[20px] font-normal text-[var(--text-muted)] leading-tight list-disc [&>li]:mb-0.5 last:[&>li]:mb-0">
              <li>Stages + fields (HubSpot/Salesforce)</li>
              <li>Handoffs (SDR → AE → CS)</li>
              <li>Slack update rules</li>
              <li>Agent permissions (draft vs auto-run)</li>
            </ul>
          </div>
          <div className="px-[var(--gutter)] min-w-0">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Built for teams.</h2>
            <p className="m-0 mb-3 text-[22px] font-normal text-[var(--text)] leading-snug">Shared memory that compounds.</p>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left max-w-[380px]">Every question, decision, and action updates the same team memory—so handoffs don&apos;t break and managers don&apos;t chase status.</p>
          </div>
          <div className="min-w-0">
            <Image src="/images/customizable.webp" alt="" width={600} height={400} loading="lazy" className="w-full h-auto object-contain object-left-top" />
          </div>
          <div className="min-w-0">
            <Image src="/images/teams.webp" alt="" width={600} height={400} loading="lazy" className="w-full h-auto object-contain object-left-top" />
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Pricing */}
        <PricingSection />

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Integrations */}
        <section className="integrations-section flex items-center justify-between gap-8 w-full" id="integrations">
          <div className="flex-[0_0_auto] max-w-[520px] min-w-0 py-15 pl-[var(--gutter)]">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Connect Clonett to all your revenue tools</h2>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">Clonett connects across your stack and keeps your team&apos;s context in sync.</p>
          </div>
          <div className="flex-1 min-w-0 p-0">
            <Image src="/images/integrations.webp" alt="Integrations" width={800} height={400} loading="lazy" className="w-full h-auto object-contain object-right" />
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Proactive intelligence */}
        <section className="w-full pt-15 proactive-section">
          <div className="pb-15 text-center">
            <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight">Clonett works even when you&apos;re not looking</h2>
            <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal">Proactive by default — Clonett reaches out when something needs your attention, so nothing slips between check-ins.</p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-10 pb-15">
            <div className="flex flex-col items-start px-[var(--gutter)]">
              <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative mb-4" aria-hidden />
              <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug text-left">Proactive deal intelligence</h3>
              <p className="m-0 text-[17px] font-normal text-[var(--text-muted)] leading-normal text-left">Clonett watches your pipeline and messages you in Slack when something needs attention — a deal&apos;s gone quiet, or a deal you&apos;re still working already shows Closed Won/Lost in the CRM.</p>
            </div>
            <div className="flex flex-col items-start px-[var(--gutter)]">
              <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative mb-4" aria-hidden />
              <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug text-left">Timezone-aware scheduling</h3>
              <p className="m-0 text-[17px] font-normal text-[var(--text-muted)] leading-normal text-left">Booking a meeting with a lead in a different timezone, Clonett proposes times that work for both sides — and says so explicitly, rather than guessing.</p>
            </div>
            <div className="flex flex-col items-start px-[var(--gutter)]">
              <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative mb-4" aria-hidden />
              <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug text-left">Edit before you send</h3>
              <p className="m-0 text-[17px] font-normal text-[var(--text-muted)] leading-normal text-left">Every drafted email or CRM update can be edited inline before you approve it — not just approved or rejected.</p>
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />

        {/* Security */}
        <section className="flex items-center justify-between gap-8 w-full pt-15 pb-15 security-section">
          <div className="flex-[0_0_auto] w-[52%] max-w-[630px] min-w-0">
            <Image src="/images/security.webp" alt="" width={630} height={400} loading="lazy" className="w-full h-auto object-contain object-left" />
          </div>
          <div className="flex-1 min-w-0 pl-8 security-section__content">
            <h2 className="m-0 mb-6 pr-[45px] text-[44px] font-normal text-[var(--text)] leading-tight text-left">Enterprise-grade privacy, reliability, and security – at scale</h2>
            <div className="flex flex-col gap-6 security-section__blocks">
              <div className="flex gap-4 items-start">
                <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative" aria-hidden />
                <div className="flex-1 min-w-0">
                  <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug">Safe agent mode (with guardrails)</h3>
                  <p className="m-0 mb-2 text-[17px] font-normal text-[var(--text-muted)] leading-normal">Actions never &quot;go rogue&quot;. You control what Clonett can do.</p>
                  <ul className="mt-2 mb-0 pl-4 text-[16px] font-normal text-[var(--text-muted)] leading-normal list-disc [&>li]:mb-0.5">
                    <li>Draft vs Auto-run</li>
                    <li>Approval required for CRM + email sends</li>
                    <li>Allowed apps + allowed actions (whitelist)</li>
                  </ul>
                  <div className="flex flex-wrap gap-2 mt-2">
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Approvals</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Action policies</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Read/Write controls</span>
                  </div>
                </div>
              </div>
              <div className="flex gap-4 items-start">
                <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative" aria-hidden />
                <div className="flex-1 min-w-0">
                  <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug">Role-based access + audit trail</h3>
                  <p className="m-0 mb-2 text-[17px] font-normal text-[var(--text-muted)] leading-normal">The right people see the right deals — and every change is logged.</p>
                  <ul className="mt-2 mb-0 pl-4 text-[16px] font-normal text-[var(--text-muted)] leading-normal list-disc [&>li]:mb-0.5"><li>RBAC (roles + permissions)</li></ul>
                  <div className="flex flex-wrap gap-2 mt-2">
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> SSO</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> RBAC</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Audit log</span>
                  </div>
                </div>
              </div>
              <div className="flex gap-4 items-start">
                <div className="security-block__icon flex-shrink-0 w-9 h-9 border border-line rounded-md bg-[rgba(26,26,24,0.04)] relative" aria-hidden />
                <div className="flex-1 min-w-0">
                  <h3 className="m-0 mb-1.5 text-[19px] font-semibold text-[var(--text)] leading-snug">Reliability at scale</h3>
                  <p className="m-0 mb-2 text-[17px] font-normal text-[var(--text-muted)] leading-normal">Built for busy revenue teams and high meeting volume.</p>
                  <ul className="mt-2 mb-0 pl-4 text-[16px] font-normal text-[var(--text-muted)] leading-normal list-disc [&>li]:mb-0.5">
                    <li>High uptime + monitoring</li>
                    <li>Priority support (Enterprise)</li>
                    <li>Rate limits + backoff for connectors</li>
                  </ul>
                  <div className="flex flex-wrap gap-2 mt-2">
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Uptime</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Monitoring</span>
                    <span className="inline-flex items-center gap-1.5 py-1.5 px-2.5 text-[15px] font-normal text-[var(--text-muted)] bg-[rgba(26,26,24,0.06)] rounded-md border border-[rgba(26,26,24,0.1)]"><span className="text-green-500 font-bold text-[14px]">✓</span> Priority support</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <div className="section-separator" role="presentation" aria-hidden />
      </div >

      {/* Footer */}
      < footer
        className="w-[calc(100%+2*var(--layout-side))] -ml-[var(--layout-side)] -mr-[var(--layout-side)] py-12 px-[var(--layout-side)] box-border bg-[var(--bg)] relative z-10"
      >
        <div className="flex items-start justify-between gap-12 max-w-full">
          <div className="flex-[0_0_auto] min-w-0">
            <a href="/" className="inline-flex items-center gap-2 no-underline text-[var(--text)] text-[22px] font-medium mb-2 hover:opacity-90">
              <Image src="/images/logo_dark.png" alt="" width={28} height={28} className="block" />
              <span>Clonett</span>
            </a>
            <p className="m-0 mb-6 text-[17px] font-normal text-[var(--text-muted)] leading-snug">Revenue collaborative intelligence</p>
            <div className="flex items-center gap-5">
              <a href="https://x.com/ClonetApp" className="text-[16px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)] transition-colors" target="_blank" rel="noopener noreferrer">X</a>
              <a href="https://www.linkedin.com/company/clonetos" className="text-[16px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)] transition-colors" target="_blank" rel="noopener noreferrer">LinkedIn</a>
            </div>
          </div>
          <nav className="flex items-start gap-16">
            <div className="flex-[0_0_auto]">
              <h3 className="m-0 mb-3 text-[16px] font-semibold text-[var(--text)] uppercase tracking-wide">Company</h3>
              <ul className="m-0 p-0 list-none">
                <li className="mb-2"><a href="#" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">About</a></li>
                <li><a href="#" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">Careers</a></li>
              </ul>
            </div>
            <div className="flex-[0_0_auto]">
              <h3 className="m-0 mb-3 text-[16px] font-semibold text-[var(--text)] uppercase tracking-wide">Legal</h3>
              <ul className="m-0 p-0 list-none">
                <li className="mb-2"><a href="/terms" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">Terms of Use</a></li>
                <li className="mb-2"><a href="/privacy" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">Privacy Policy</a></li>
                <li className="mb-2"><a href="#" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">Acceptable Use</a></li>
                <li><a href="#" className="text-[17px] font-normal text-[var(--text-muted)] no-underline hover:text-[var(--text)]">Cookie Settings</a></li>
              </ul>
            </div>
          </nav>
        </div>
      </footer >
    </>
  );
}
