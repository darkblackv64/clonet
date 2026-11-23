import Link from 'next/link';

export const metadata = {
  title: 'Terms and Conditions — Clonett',
  description: 'Clonett Terms and Conditions',
};

export default function TermsPage() {
  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <header className="sticky top-0 z-[100] h-[var(--header-height)] flex items-center bg-[var(--bg)] border-b border-[var(--line)]">
        <div className="w-full flex items-center justify-between px-[var(--layout-side)]">
          <Link href="/" className="text-[#AEAEA4] hover:text-[var(--text)] text-[15px] no-underline">
            ← Back to home
          </Link>
        </div>
      </header>
      <main className="max-w-[720px] mx-auto py-12 px-6">
        <h1 className="text-3xl font-normal mb-8">Terms and Conditions</h1>
        <div className="prose prose-invert prose-p:text-[var(--text-muted)] prose-p:leading-relaxed max-w-none">
          <p className="text-[var(--text)]/70">
            Clonett is an AI Revenue Coordination System for B2B sales. These terms govern access and use. Usage implies full acceptance.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Acceptance of Terms</h2>
          <p>
            By registering or using Clonett, you accept these terms and third-party conditions (e.g., Notion API). Reject by not using. Updates notified via email/platform; continued use accepts changes.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Service Description</h2>
          <p>
            Clonett provides AI tools for Deal Truth extraction, coordination across HubSpot, Salesforce, Gmail, Google Calendar, Stripe, Notion. Write actions require explicit user confirmation.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Accounts and Security</h2>
          <p>
            Provide accurate info; secure credentials. Notify unauthorized use immediately. Suspension possible for violations. Minimal data processing for B2B sales.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Permitted and Prohibited Use</h2>
          <p>
            For internal B2B sales. Prohibited: fabricating data, unconfirmed actions, law violations, competition. Verify all AI outputs.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Intellectual Property</h2>
          <p>
            You retain input rights; grant us operation license. Clonett owns prompts/outputs; you may use in your org. No training other AIs without permission.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Termination</h2>
          <p>
            Cancel via dashboard. Termination for breach with notice. Data retained 30 days post-termination.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Limitation of Liability</h2>
          <p>
            Service &quot;as is&quot;; no uptime/accuracy guarantees. Liability capped at prior fees. No indirect losses (e.g., lost deals).
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Notion Integration</h2>
          <p>
            Clonett integrates via official API for pages/databases (deal notes, playbooks). Authorize with Internal Integration Token; specific permissions.
          </p>
          <ul className="list-disc pl-6 space-y-2 text-[var(--text-muted)] leading-relaxed my-4">
            <li>Complies with Notion Developer Terms: No data sales, no unconsented AI training, revocable anytime.</li>
            <li>Writes (e.g., notion_update_page) need confirmation; data for Clonett features only.</li>
            <li>Revoke: Notion Settings &gt; Integrations. No scraping.</li>
            <li>Transient processing; no permanent storage without approval.</li>
          </ul>
          <p>
            Disconnect limits Notion features.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Dispute Resolution</h2>
          <p>
            Peru law. Disputes via arbitration in Lima. No class actions.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">General Provisions</h2>
          <p>
            Full agreement. Contact: hello@clonet.app .Effective: February 2026.
          </p>
        </div>
      </main>
    </div>
  );
}
