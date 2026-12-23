// Indicative premium preview for forms ONLY. The server (backend/app/finance) is the source of
// truth and recalculates every amount. Integer math mirrors Actual/365 + ROUND_HALF_UP + cap.
export function previewPremiumCents(annualCents: number, days: number): number {
  if (days <= 0 || annualCents <= 0) return 0;
  const rounded = Math.floor((2 * annualCents * days + 365) / 730); // round half up of annual*days/365
  return Math.min(rounded, annualCents);
}
