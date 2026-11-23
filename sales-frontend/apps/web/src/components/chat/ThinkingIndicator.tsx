"use client";

export function ThinkingIndicator() {
  return (
    <div className="flex justify-start">
      <div className="bg-[var(--bg-secondary)] border border-[var(--border-default)] rounded-2xl px-4 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex gap-1">
            <BounceDot delay="0ms" />
            <BounceDot delay="150ms" />
            <BounceDot delay="300ms" />
          </div>
          <span className="text-xs text-[var(--text-tertiary)]">
            Thinking...
          </span>
        </div>
      </div>
    </div>
  );
}

interface BounceDotProps {
  delay: string;
}

function BounceDot({ delay }: BounceDotProps) {
  return (
    <span
      className="w-1.5 h-1.5 bg-[var(--accent-primary)] rounded-full animate-bounce"
      style={{ animationDelay: delay }}
    />
  );
}
