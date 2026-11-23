'use client';

import { useState } from 'react';
import Image from 'next/image';
import { BookDemoButton } from '@/components/BookDemoButton';

export default function PricingSection() {
    const [billing, setBilling] = useState<'yearly' | 'monthly'>('yearly');

    const starterPrice = billing === 'yearly' ? 29 : 39;
    const teamPrice = billing === 'yearly' ? 44 : 59;
    const billingLabel = billing === 'yearly' ? 'billed yearly' : 'billed monthly';

    return (
        <section className="w-full pt-15" id="pricing">
            <div className="flex items-start justify-between gap-8 border-b border-line pricing-hero">
                <div className="flex-[0_0_auto] max-w-[480px] min-w-0">
                    <div className="pt-15 pb-10 pl-[var(--gutter)]">
                        <h2 className="m-0 mb-2 text-[56px] font-normal text-[var(--text)] leading-tight text-left">Flexible pricing for any scale</h2>
                        <p className="m-0 text-[20px] font-normal text-[var(--text-muted)] leading-normal text-left">clonett connects across your stack and keeps your team&apos;s context in sync.</p>
                    </div>
                </div>
                <div className="flex-1 min-w-0 w-full">
                    <Image src="/images/pricing.webp" alt="" width={800} height={400} loading="lazy" className="w-full h-auto object-contain" />
                </div>
            </div>
            <div className="py-3 pl-[var(--gutter)] border-b border-line">
                <div className="inline-flex items-stretch bg-[rgba(26,26,24,0.07)] rounded-[50px] p-1 gap-0" role="group" aria-label="Billing period">
                    <button
                        type="button"
                        onClick={() => setBilling('monthly')}
                        className={`inline-flex items-center gap-1.5 py-2 px-5 text-[17px] font-medium rounded-[50px] cursor-pointer transition-colors ${billing === 'monthly'
                            ? 'bg-[#1a1a18] text-[#f5f5f0]'
                            : 'bg-transparent text-[rgba(26,26,24,0.6)] hover:text-[#1a1a18]'
                            }`}
                    >
                        Monthly
                    </button>
                    <button
                        type="button"
                        onClick={() => setBilling('yearly')}
                        className={`inline-flex items-center gap-1.5 py-2 px-5 text-[17px] font-medium rounded-[50px] cursor-pointer transition-colors ${billing === 'yearly'
                            ? 'bg-[#1a1a18] text-[#f5f5f0]'
                            : 'bg-transparent text-[rgba(26,26,24,0.6)] hover:text-[#1a1a18]'
                            }`}
                    >
                        <span>Yearly</span>
                        <span className="text-[15px] font-semibold text-[#4fa76b]" style={{ letterSpacing: '-0.2px' }}>SAVE 25%</span>
                    </button>
                </div>
            </div>
            <div className="grid grid-cols-3 w-full gap-0 pricing-plans">
                {/* Starter */}
                <div className="pricing-plan grid grid-rows-[subgrid] grid-row-span-6 min-w-0 py-8 px-6 border-l border-line box-border first:border-l-0">
                    <h3 className="m-0 mb-2 text-[26px] font-normal text-[var(--text)] leading-tight">Starter</h3>
                    <div>
                        <p className="m-0 mb-0.5 text-[38px] font-normal text-[var(--text)] leading-tight">
                            <span className="font-semibold">${starterPrice}</span>
                            <span className="text-[18px] font-normal text-[var(--text-muted)]">/user/month</span>
                        </p>
                        <p className="m-0 mb-1 text-[15px] text-[var(--text-muted)] italic">({billingLabel})</p>
                        <p className="m-0 mb-5 text-[16px] text-[var(--text-muted)] leading-snug">Up to 10 users - Minimum 3 seats</p>
                    </div>
                    <BookDemoButton size="sm" fullWidth className="mb-6 justify-center" />
                    <div className="mb-6 -mx-6 w-[calc(100%+3rem)]">
                        <Image src="/images/pricing1.avif" alt="" width={300} height={180} className="w-full h-auto object-contain" />
                    </div>
                    <ul className="m-0 p-0 list-none text-[17px] font-normal text-[var(--text-muted)] leading-normal pricing-plan__features">
                        <li className="mb-2 pl-6 relative">Revenue coordination copilot</li>
                        <li className="mb-2 pl-6 relative">Deal Truth</li>
                        <li className="mb-2 pl-6 relative">Meetings as input</li>
                        <li className="mb-2 pl-6 relative">Agent mode (Draft)</li>
                        <li className="mb-2 pl-6 relative">CRM Sync (HubSpot, Salesforce)</li>
                        <li className="mb-2 pl-6 relative">Team tools (Slack, Gmail / Outlook, Google Calendar)</li>
                        <li className="mb-2 pl-6 relative">Handoff packets</li>
                        <li className="mb-2 pl-6 relative">Basic reports</li>
                        <li className="mb-0 pl-0 pricing-plan__features-item--no-check">No training on your data</li>
                    </ul>
                </div>
                {/* Team */}
                <div className="pricing-plan grid grid-rows-[subgrid] grid-row-span-6 min-w-0 py-8 px-6 border-l border-line box-border">
                    <h3 className="m-0 mb-2 text-[26px] font-normal text-[var(--text)] leading-tight">Team</h3>
                    <div>
                        <p className="m-0 mb-0.5 text-[38px] font-normal text-[var(--text)] leading-tight">
                            <span className="font-semibold">${teamPrice}</span>
                            <span className="text-[18px] font-normal text-[var(--text-muted)]">/user/month</span>
                        </p>
                        <p className="m-0 mb-1 text-[15px] text-[var(--text-muted)] italic">({billingLabel})</p>
                        <p className="m-0 mb-5 text-[16px] text-[var(--text-muted)] leading-snug">Up to 30 users - Minimum 3 seats</p>
                    </div>
                    <BookDemoButton size="sm" fullWidth className="mb-6 justify-center" />
                    <div className="mb-6 -mx-6 w-[calc(100%+3rem)]">
                        <Image src="/images/pricing%202.avif" alt="" width={300} height={180} className="w-full h-auto object-contain" />
                    </div>
                    <ul className="m-0 p-0 list-none text-[17px] font-normal text-[var(--text-muted)] leading-normal pricing-plan__features">
                        <li className="mb-0 pl-0 pricing-plan__features-item--no-check">Everything in Starter, plus:</li>
                        <li className="mb-2 pl-6 relative">Agent mode (Run with guardrails)</li>
                        <li className="mb-2 pl-6 relative">Auto Slack deal updates</li>
                        <li className="mb-2 pl-6 relative">Advanced reports (forecast changes, pipeline changes, SDR/BDR performance)</li>
                        <li className="mb-2 pl-6 relative">Deal Truth rules</li>
                        <li className="mb-2 pl-6 relative">More CRM customization</li>
                        <li className="mb-0 pl-0 pricing-plan__features-item--no-check">No training on your data</li>
                    </ul>
                </div>
                {/* Enterprise */}
                <div className="pricing-plan grid grid-rows-[subgrid] grid-row-span-6 min-w-0 py-8 px-6 border-l border-line box-border">
                    <h3 className="m-0 mb-2 text-[26px] font-normal text-[var(--text)] leading-tight">Enterprise</h3>
                    <div>
                        <p className="m-0 mb-1 text-[32px] font-semibold text-[var(--text)] leading-tight">Contact us</p>
                        <p className="m-0 mb-5 text-[16px] text-[var(--text-muted)] leading-snug">Unlimited users</p>
                    </div>
                    <BookDemoButton size="sm" fullWidth className="mb-6 justify-center">
                        Contact us
                    </BookDemoButton>
                    <div className="mb-6 -mx-6 w-[calc(100%+3rem)]">
                        <Image src="/images/pricing3.avif" alt="" width={300} height={180} className="w-full h-auto object-contain" />
                    </div>
                    <ul className="m-0 p-0 list-none text-[17px] font-normal text-[var(--text-muted)] leading-normal pricing-plan__features">
                        <li className="mb-0 pl-0 pricing-plan__features-item--no-check">Everything in Team, plus:</li>
                        <li className="mb-2 pl-6 relative">Unlimited users</li>
                        <li className="mb-2 pl-6 relative">SSO (SAML) + SCIM</li>
                        <li className="mb-2 pl-6 relative">Audit logs</li>
                        <li className="mb-2 pl-6 relative">Advanced RBAC + permissions</li>
                        <li className="mb-2 pl-6 relative">Dedicated success + priority support</li>
                        <li className="mb-2 pl-6 relative">Enterprise integrations + custom workflows</li>
                        <li className="mb-2 pl-6 relative">Security controls</li>
                        <li className="mb-0 pl-0 pricing-plan__features-item--no-check">No training on your data</li>
                    </ul>
                </div>
            </div>
        </section>
    );
}
