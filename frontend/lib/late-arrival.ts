/** Shared helpers for the late-arrival prior intimation + HR fine review. */

export type FineDecision = "KEEP" | "WAIVE";

/** LATE_ARRIVAL = arriving late; EARLY_LEAVE = leaving early (DOC-20261212 §4). */
export type NoticeKind = "LATE_ARRIVAL" | "EARLY_LEAVE";

export const KIND_LABEL: Record<NoticeKind, string> = {
  LATE_ARRIVAL: "Late arrival",
  EARLY_LEAVE: "Early leave",
};

export interface LateArrivalNotice {
  id: string;
  kind?: NoticeKind; // absent on old payloads = LATE_ARRIVAL
  date: string; // yyyy-mm-dd
  expected_arrival: string; // HH:MM (24h): arrival, or leaving time for EARLY_LEAVE
  reason: string;
  submitted_at: string | null;
  informed_after_arrival?: boolean;
  can_cancel: boolean;
  fine_decision: FineDecision | null;
  fine_decision_note: string | null;
}

export interface MyLateArrivals {
  today: string;
  upcoming: LateArrivalNotice[];
  past: LateArrivalNotice[];
}

export const REASON_MIN = 3;
export const REASON_MAX = 300;
export const MAX_DAYS_AHEAD = 30;
/** DOC-20261221 §2: a late arrival reason can be given up to 7 calendar days back. */
export const LATE_BACKDATE_DAYS = 7;

/** "10:40" → "10:40 AM", "13:05" → "1:05 PM". Unparseable input is returned as-is. */
export function time12h(hhmm: string | null | undefined): string {
  if (!hhmm) return "—";
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm);
  if (!m) return hhmm;
  const h = Number(m[1]);
  const suffix = h < 12 ? "AM" : "PM";
  return `${h % 12 || 12}:${m[2]} ${suffix}`;
}

/** yyyy-mm-dd → dd-mm-yyyy. */
export function ddmmyyyy(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}-${m}-${y}`;
}

/** yyyy-mm-dd shifted by ``days`` (calendar arithmetic, no timezone drift). */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** Local (browser) today as yyyy-mm-dd. */
export function localToday(now: Date = new Date()): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** Client-side check before submit; the server re-validates everything.
 * A late arrival reason may be given on the day itself (also after arriving
 * late) or up to LATE_BACKDATE_DAYS calendar days later; an early leave only
 * for today or later. */
export function validateNotice(
  input: { date: string; time: string; reason: string; kind?: NoticeKind },
  today: string,
): string | null {
  if (!input.date) return "Pick the date.";
  if (input.date < today) {
    if (input.kind === "EARLY_LEAVE") return "That day is over — an early leave can be informed only on the day itself.";
    if (input.date < addDays(today, -LATE_BACKDATE_DAYS))
      return `A late arrival reason can be given for the last ${LATE_BACKDATE_DAYS} days only.`;
  }
  if (input.date > addDays(today, MAX_DAYS_AHEAD)) return `You can inform at most ${MAX_DAYS_AHEAD} days ahead.`;
  if (!/^\d{2}:\d{2}$/.test(input.time))
    return input.kind === "EARLY_LEAVE" ? "Enter the time you are leaving." : "Enter your arrival time.";
  const r = input.reason.trim();
  if (r.length < REASON_MIN) return "Please enter a reason / remark.";
  if (r.length > REASON_MAX) return `Reason must be at most ${REASON_MAX} characters.`;
  return null;
}

export const DECISION_LABEL: Record<FineDecision, string> = {
  KEEP: "Fine kept",
  WAIVE: "Fine waived",
};

export const DECISION_CHIP: Record<FineDecision | "PENDING", string> = {
  KEEP: "bg-red-500/15 text-red-700 dark:text-red-300",
  WAIVE: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  PENDING: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
};

/** How a day's fine reads once HR has reviewed it. */
export function fineLabel(
  fine: number | null | undefined,
  decision: FineDecision | null | undefined,
  original: number | null | undefined,
): string {
  if (decision === "WAIVE") return original ? `Waived (was ₹${original})` : "Waived";
  if (!fine) return "—";
  return decision === "KEEP" ? `₹${fine} · reviewed` : `₹${fine}`;
}
