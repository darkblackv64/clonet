import Link from 'next/link';

export const metadata = {
  title: 'Privacy Policy — Clonett',
  description: 'Clonett Privacy Policy',
};

export default function PrivacyPage() {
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
        <h1 className="text-3xl font-normal mb-8">Privacy Policy</h1>
        <div className="prose prose-invert prose-p:text-[var(--text-muted)] prose-p:leading-relaxed max-w-none">
          <p className="text-[var(--text)]/70">
            Clonett is committed to protecting user privacy. This policy explains how we collect, use, and safeguard personal data in our B2B sales AI system.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Information We Collect</h2>
          <p>
            We collect only minimal necessary data:
          </p>
          <ul className="list-disc pl-6 space-y-1 text-[var(--text-muted)] leading-relaxed my-4">
            <li><strong className="text-[var(--text)]/80">Account data</strong>: Name, email, integration credentials (e.g., HubSpot, Gmail, Notion API tokens)</li>
            <li><strong className="text-[var(--text)]/80">Usage data</strong>: Clonett interactions, deal queries, generated outputs</li>
            <li><strong className="text-[var(--text)]/80">Integration data</strong>: Content accessed via tools (emails, CRM records, Notion pages) processed transiently</li>
            <li><strong className="text-[var(--text)]/80">Technical data</strong>: IP, device info, security logs</li>
          </ul>
          <p>
            No unnecessary sensitive data collection; sales-focused only.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">How We Use Data</h2>
          <p>
            Data powers:
          </p>
          <ul className="list-disc pl-6 space-y-1 text-[var(--text-muted)] leading-relaxed my-4">
            <li>Service delivery: Deal Truth generation, action coordination</li>
            <li>Improvements: Anonymized aggregate analysis</li>
            <li>Security: Fraud/abuse detection</li>
            <li>Compliance: Legal obligations</li>
          </ul>
          <p>
            Integration data (e.g., Notion pages) processed only for specific requests; never used for AI training.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Data Sharing</h2>
          <p>
            We don&apos;t sell data. Shared only with:
          </p>
          <ul className="list-disc pl-6 space-y-1 text-[var(--text-muted)] leading-relaxed my-4">
            <li>Trusted providers (AWS hosting, Stripe payments) under DPAs</li>
            <li>Authorized third-parties (Notion API for confirmed writes)</li>
            <li>Legal authorities when required</li>
          </ul>
          <p>
            International transfers use SCCs for GDPR compliance.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">User Rights</h2>
          <p>
            GDPR/LGPD rights apply: Access, rectification, deletion; Objection, portability; Withdraw consent.
          </p>
          <p>
            Contact hello@clonet.app. Response within 30 days.
          </p>
          <div className="overflow-x-auto my-6">
            <table className="w-full border-collapse border border-[var(--text)]/10 text-[var(--text-muted)] text-[15px]">
              <thead>
                <tr className="border-b border-[var(--text)]/10">
                  <th className="text-left py-3 px-4 font-semibold text-[var(--text)]/90">Right</th>
                  <th className="text-left py-3 px-4 font-semibold text-[var(--text)]/90">How to Exercise</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-[var(--text)]/10">
                  <td className="py-3 px-4">Access</td>
                  <td className="py-3 px-4">Email account details</td>
                </tr>
                <tr className="border-b border-[var(--text)]/10">
                  <td className="py-3 px-4">Deletion</td>
                  <td className="py-3 px-4">Dashboard/email request</td>
                </tr>
                <tr>
                  <td className="py-3 px-4">Portability</td>
                  <td className="py-3 px-4">JSON/CSV export</td>
                </tr>
              </tbody>
            </table>
          </div>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Data Security</h2>
          <ul className="list-disc pl-6 space-y-1 text-[var(--text-muted)] leading-relaxed my-4">
            <li>Encryption in transit/rest (TLS/AES-256)</li>
            <li>Role-based access; regular audits</li>
            <li>Retention: 30 days post-termination; logs 90 days</li>
            <li>Breaches: Notify within 72h if user impact</li>
          </ul>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Notion Integration</h2>
          <p>
            Notion data accessed only via authorized tokens. Processed transiently for features like <code className="bg-[var(--text)]/10 px-1.5 py-0.5 rounded text-[14px]">notion_search</code>. No permanent storage without approval. Complies with Notion Developer Terms (zero-retention, no training use).
          </p>
          <p>
            Revoke access: Notion Settings &gt; Integrations.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Cookies &amp; Tracking</h2>
          <p>
            Essential cookies for sessions only. Optional analytics (opt-out available). EU consent banner.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Changes to Policy</h2>
          <p>
            Updates notified via email/dashboard. Effective: February 2026.
          </p>

          <h2 className="text-xl font-normal text-[var(--text)] mt-8 mb-4">Contact</h2>
          <p>
            <a>hello@clonet.app</a>
          </p>
        </div>
      </main>
    </div>
  );
}
