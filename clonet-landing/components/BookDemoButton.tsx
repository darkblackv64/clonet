'use client';

import { forwardRef } from 'react';
import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { BOOK_DEMO_URL } from '@/lib/site';
import { cn } from '@/lib/cn';

const sizeStyles = {
  sm: 'py-2.5 px-4 text-[16px] font-medium gap-1.5',
  md: 'py-2.5 px-6 text-[19px] font-medium gap-2',
  lg: 'py-3.5 px-8 text-[18px] font-semibold gap-2 min-h-[48px]',
  xl: 'py-4 px-10 text-[22px] font-semibold gap-2.5 min-h-[60px]',
} as const;

export type BookDemoButtonSize = keyof typeof sizeStyles;

/**
 * `light` (default): the cream/white pill used for persistent, lower-stakes
 * placements (header, pricing cards) -- it's always on screen, so it stays quiet.
 * `solid`: a filled champagne button (the page's warm light) with no black for the single highest-stakes CTA on a
 * page (the hero) -- the one moment the page should visually shout "click me".
 */
const variantStyles = {
  light: cn(
    'text-[var(--text)]',
    'bg-gradient-to-b from-white via-white to-[#e6e6e1]',
    'border border-[var(--line)]/90',
    'shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(0,0,0,0.05),0_8px_28px_-8px_rgba(0,0,0,0.12)]',
    'hover:shadow-[inset_0_1px_0_rgba(255,255,255,1),0_4px_14px_rgba(0,0,0,0.08),0_18px_40px_-10px_rgba(0,0,0,0.14)]',
  ),
  solid: 'btn-warm',
  ghost: 'btn-ghost',
} as const;

export type BookDemoButtonVariant = keyof typeof variantStyles;

export type BookDemoButtonProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> & {
  /** Defaults to the site Calendly URL. */
  href?: string;
  size?: BookDemoButtonSize;
  /** Visual weight -- see variantStyles above. Defaults to 'light'. */
  variant?: BookDemoButtonVariant;
  fullWidth?: boolean;
  /** Soft pulse ring (header / hero). */
  showGlow?: boolean;
  children?: ReactNode;
};

function CalendarGlyph({ className }: { className?: string }) {
  return (
    <svg
      className={cn('shrink-0', className)}
      width={18}
      height={18}
      viewBox="0 0 24 24"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
    >
      <path
        d="M8 2v3m8-3v3M3.5 9.09h17M21 8.5V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8.5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"
        stroke="currentColor"
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ChevronGlyph({ className }: { className?: string }) {
  return (
    <svg
      className={cn('shrink-0', className)}
      width={16}
      height={16}
      viewBox="0 0 24 24"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
    >
      <path
        d="M9 18l6-6-6-6"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/**
 * Primary marketing CTA: opens Calendly in a new tab.
 * Uses `forwardRef` so parents can measure or focus the anchor when needed.
 */
export const BookDemoButton = forwardRef<HTMLAnchorElement, BookDemoButtonProps>(
  function BookDemoButton(
    {
      href = BOOK_DEMO_URL,
      size = 'md',
      variant = 'light',
      fullWidth = false,
      showGlow = false,
      className,
      children = 'Book a Demo',
      ...rest
    },
    ref,
  ) {
    const showLeadingIcon = size !== 'sm';

    const link = (
      <a
        ref={ref}
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className={cn(
          'book-demo-btn group relative z-[1] inline-flex items-center justify-center rounded-full no-underline',
          'transition-all duration-200 ease-out',
          'hover:-translate-y-0.5',
          'active:translate-y-0 active:scale-[0.99]',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[rgba(26,26,24,0.35)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]',
          variantStyles[variant],
          sizeStyles[size],
          fullWidth && 'w-full',
          className,
        )}
        {...rest}
      >
        {showLeadingIcon && <CalendarGlyph className={variant === 'solid' ? 'opacity-100' : 'opacity-[0.72] group-hover:opacity-90'} />}
        <span className="tracking-tight">{children}</span>
        <ChevronGlyph className={cn('transition-all duration-200 group-hover:translate-x-0.5', variant === 'solid' ? 'opacity-100' : 'opacity-45 group-hover:opacity-70')} />
      </a>
    );

    if (!showGlow) {
      return link;
    }

    return (
      <span className={cn('relative inline-flex', fullWidth && 'w-full')}>
        <span className={cn('pointer-events-none absolute inset-0 rounded-full hero-glow-ring',)} aria-hidden />
        {link}
      </span>
    );
  },
);

BookDemoButton.displayName = 'BookDemoButton';
