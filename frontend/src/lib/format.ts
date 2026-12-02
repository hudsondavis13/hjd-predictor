/** Number and date formatting. Negative numbers use a true minus sign (−). */

export const MINUS = "−";

const formatters = new Map<number, Intl.NumberFormat>();
function nf(digits: number): Intl.NumberFormat {
  let f = formatters.get(digits);
  if (!f) {
    f = new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    formatters.set(digits, f);
  }
  return f;
}

/** True when `n` would display as zero at this precision (avoids "−0.0"). */
function showsZero(n: number, digits: number): boolean {
  return Math.round(Math.abs(n) * 10 ** digits) === 0;
}

export function fmtNumber(n: number, digits = 0): string {
  return nf(digits).format(n);
}

export function fmtMoney(n: number, digits = 0): string {
  const body = "$" + nf(digits).format(Math.abs(n));
  return n < 0 && !showsZero(n, digits) ? MINUS + body : body;
}

export function fmtSignedMoney(n: number, digits = 0): string {
  if (showsZero(n, digits)) return "$" + nf(digits).format(0);
  return (n > 0 ? "+" : MINUS) + "$" + nf(digits).format(Math.abs(n));
}

/** Compact money for axis ticks: full under 10,000, then 12K / 1.5M. */
export function fmtAxisMoney(n: number): string {
  const abs = Math.abs(n);
  if (abs < 10_000) return fmtMoney(n);
  const sign = n < 0 ? MINUS : "";
  if (abs < 1_000_000) return `${sign}$${nf(0).format(abs / 1000)}K`;
  return `${sign}$${nf(1).format(abs / 1_000_000)}M`;
}

/** Share as a percentage: 0.4011 -> "40.1%". */
export function fmtPct(x: number, digits = 1): string {
  return nf(digits).format(x * 100) + "%";
}

export function fmtSignedPct(x: number, digits = 1): string {
  const v = x * 100;
  if (showsZero(v, digits)) return nf(digits).format(0) + "%";
  return (v > 0 ? "+" : MINUS) + nf(digits).format(Math.abs(v)) + "%";
}

/** Signed value in percentage points: 0.31 -> "+0.31 pts". */
export function fmtPts(pts: number, digits = 2): string {
  if (showsZero(pts, digits)) return nf(digits).format(0) + " pts";
  return (pts > 0 ? "+" : MINUS) + nf(digits).format(Math.abs(pts)) + " pts";
}

/** Signed decimal without a unit: 0.5 -> "+0.5", -1 -> "−1.0", 0 -> "0". */
export function fmtSignedDec(n: number, digits = 1): string {
  if (showsZero(n, digits)) return "0";
  return (n > 0 ? "+" : MINUS) + nf(digits).format(Math.abs(n));
}

/** Signed axis label without a unit: 2 -> "+2", -1 -> "−1", 0 -> "0". */
export function fmtSignedTick(n: number): string {
  if (n === 0) return "0";
  return (n > 0 ? "+" : MINUS) + nf(0).format(Math.abs(n));
}

export function fmtOdds(american: number): string {
  return american > 0 ? `+${american}` : `${MINUS}${Math.abs(american)}`;
}

export function fmtLogLoss(x: number): string {
  return x.toFixed(3);
}

/** Dates arrive as YYYY-MM-DD; parse at local noon so no timezone can shift the day. */
export function parseDay(iso: string): Date {
  return new Date(`${iso}T12:00:00`);
}

export function fmtDate(iso: string): string {
  return parseDay(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export function fmtDateLong(d: Date): string {
  return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });
}

/** Accepts "-110", "+150", "−110" (true minus). Returns null if not valid American odds. */
export function parseOdds(input: string): number | null {
  const t = input.trim().replace(MINUS, "-").replace(/^\+/, "");
  if (!/^-?\d+$/.test(t)) return null;
  const n = Number(t);
  return Math.abs(n) >= 100 ? n : null;
}
