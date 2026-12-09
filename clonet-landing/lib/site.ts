/** Public URLs used across the marketing site. */

/**
 * Booking link behind the "Book a demo" button.
 * Set NEXT_PUBLIC_BOOK_DEMO_URL in `.env`; falls back to the contact email so a
 * fresh clone never links to someone else's calendar.
 */
export const BOOK_DEMO_URL: string =
  process.env.NEXT_PUBLIC_BOOK_DEMO_URL || 'mailto:hello@clonet.app?subject=Clonet%20demo';
