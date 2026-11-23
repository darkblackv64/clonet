"use client";

import { useState } from "react";
import { X } from "lucide-react";

interface StripeKeyModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (apiKey: string) => void;
}

export function StripeKeyModal({ isOpen, onClose, onSubmit }: StripeKeyModalProps) {
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState("");

  if (!isOpen) return null;
  const handleSubmit = (e: { preventDefault: () => void }) => {
    e.preventDefault();
    if (!apiKey.trim()) {
      setError("API key is required");
      return;
    }
    if (!apiKey.startsWith("sk_") && !apiKey.startsWith("rk_")) {
      setError("API key must start with sk_ or rk_");
      return;
    }
    onSubmit(apiKey);
    setApiKey("");
    setError("");
  };

  const handleClose = () => {
    setApiKey("");
    setError("");
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm">
      <div className="bg-[var(--bg-secondary)] rounded-xl shadow-xl border border-[var(--border-default)] max-w-md w-full overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-[var(--border-default)]">
          <h2 className="text-lg font-semibold text-[var(--text-primary)]">
            Connect Stripe
          </h2>
          <button
            onClick={handleClose}
            className="text-[var(--text-tertiary)] hover:text-[var(--text-primary)] transition-colors"
          >
            <X size={20} />
          </button>
        </div>

        {/* Content */}
        <form onSubmit={handleSubmit} className="p-6">
          <div className="mb-4">
            <label
              htmlFor="stripe-key"
              className="block text-sm font-medium text-[var(--text-primary)] mb-2"
            >
              Stripe API Key
            </label>
            <input
              id="stripe-key"
              type="password"
              value={apiKey}
              onChange={(e) => {
                setApiKey(e.target.value);
                setError("");
              }}
              placeholder="sk_live_... or rk_live_..."
              className="w-full px-4 py-2.5 bg-[var(--bg-primary)] border border-[var(--border-default)] rounded-lg text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)] focus:outline-none focus:border-[var(--accent-primary)] transition-colors"
              autoFocus
            />
            {error && (
              <p className="mt-2 text-sm text-[var(--error)]">{error}</p>
            )}
          </div>

          <div className="text-xs text-[var(--text-secondary)] mb-6 space-y-3">
            <p>
              Find your API key in your{" "}
              <a
                href="https://dashboard.stripe.com/apikeys"
                target="_blank"
                rel="noopener noreferrer"
                className="text-[var(--accent-primary)] hover:underline"
              >
                Stripe Dashboard
              </a>
              .
            </p>

            <div className="bg-[var(--bg-tertiary)] border border-[var(--border-default)] rounded-lg p-3">
              <p className="font-medium text-[var(--text-primary)] mb-2">
                Recommended permissions (Restricted Key):
              </p>
              <ul className="space-y-1 text-[var(--text-secondary)]">
                <li>• Customers: <span className="font-medium">Read</span> - Check if prospects are existing customers</li>
                <li>• Payment Intents: <span className="font-medium">Read</span> - View payment history and status</li>
                <li>• Charges: <span className="font-medium">Read</span> - Review customer lifetime value</li>
                <li>• Subscriptions: <span className="font-medium">Read</span> - Monitor active subscriptions</li>
              </ul>
            </div>
          </div>

          {/* Actions */}
          <div className="flex gap-3">
            <button
              type="button"
              onClick={handleClose}
              className="flex-1 px-4 py-2.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] font-medium transition-colors rounded-lg hover:bg-[var(--bg-tertiary)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="flex-1 px-4 py-2.5 bg-[var(--accent-primary)] hover:bg-[var(--accent-hover)] text-white font-medium rounded-lg transition-colors"
            >
              Connect
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
