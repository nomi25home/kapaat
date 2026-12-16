export function formatMoney(value: number | null | undefined, currency: string, locale?: string): string {
  if (value === null || value === undefined) return "";
  try {
    return new Intl.NumberFormat(locale, { style: "currency", currency }).format(value);
  } catch {
    return `${value.toFixed(2)} ${currency}`;
  }
}

/** Accepts "12", "12.5", "12.50", "1,234.50"; returns a canonical "1234.50" or null when empty/invalid. */
export function parseMoney(input: string): string | null {
  const cleaned = input.replace(/[\s,]/g, "");
  if (!cleaned) return null;
  if (!/^\d{1,10}(\.\d{1,2})?$/.test(cleaned)) return null;
  return Number(cleaned).toFixed(2);
}

const DAY = 86_400_000;

/** Whole days from `today` to an ISO date (YYYY-MM-DD), using calendar dates so time zones don't shift it. */
export function daysUntil(isoDate: string, today: Date = new Date()): number {
  const [y, m, d] = isoDate.split("-").map(Number);
  const target = Date.UTC(y, m - 1, d);
  const now = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((target - now) / DAY);
}

export type WarrantyStatus = { label: string; tone: "ok" | "soon" | "expired" };

export function warrantyStatus(isoDate: string | null, today: Date = new Date(), soonDays = 30): WarrantyStatus | null {
  if (!isoDate) return null;
  const days = daysUntil(isoDate, today);
  if (days < 0) return { label: "Warranty expired", tone: "expired" };
  if (days === 0) return { label: "Warranty ends today", tone: "soon" };
  if (days <= soonDays) return { label: `Warranty ends in ${days} day${days === 1 ? "" : "s"}`, tone: "soon" };
  return { label: "Under warranty", tone: "ok" };
}

/** Local calendar date `days` from today as YYYY-MM-DD. */
export function isoDaysFromNow(days: number, today: Date = new Date()): string {
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function isOverdue(dueAt: string | null | undefined, now: Date = new Date()): boolean {
  return !!dueAt && new Date(dueAt).getTime() < now.getTime();
}
