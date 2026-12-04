import type { FlagColor, PerfJobState, PtmPeriod, PtmRequestState, PtmRequestView, PtmState } from "../_schemas/performance";

/** Flag display — always a text label too, never colour alone. */
export const FLAG_META: Record<FlagColor, { label: string; className: string; dot: string }> = {
  red: { label: "Needs attention", className: "border-destructive/40 bg-destructive/10 text-destructive", dot: "bg-destructive" },
  amber: { label: "Watch", className: "border-[oklch(0.75_0.13_75)] bg-[oklch(0.96_0.05_85)] text-[oklch(0.45_0.12_70)]", dot: "bg-[oklch(0.75_0.15_75)]" },
  green: { label: "On track", className: "border-[var(--success)]/40 bg-[color-mix(in_oklch,var(--success)_10%,white)] text-[var(--success)]", dot: "bg-[var(--success)]" },
  grey: { label: "Not enough data", className: "border-border bg-muted text-muted-foreground", dot: "bg-muted-foreground/50" },
};

export const STATE_LABEL: Record<PtmState, string> = {
  GENERATED: "Generated",
  SHARED: "Shared",
  DISCUSSED: "Discussed",
};

export type PeriodChoice = "1m" | "2m" | "custom";

/** API params for the chosen period (PRD §5.3: last 1 / 2 months or custom). */
export function periodParams(choice: PeriodChoice, from: string, to: string): PtmPeriod {
  if (choice === "custom") return { ...(from ? { date_from: from } : {}), ...(to ? { date_to: to } : {}) };
  return { preset: choice };
}

/** Why the custom range is invalid, or null. */
export function periodError(choice: PeriodChoice, from: string, to: string): string | null {
  if (choice !== "custom") return null;
  if (!from || !to) return "Pick both dates.";
  if (from > to) return "'From' must be on or before 'to'.";
  const days = (new Date(`${to}T00:00:00`).getTime() - new Date(`${from}T00:00:00`).getTime()) / 86_400_000;
  if (days > 190) return "Pick a period of 6 months or less.";
  return null;
}

// ── requests + background jobs ─────────────────────────────────────────────

export const REQUEST_STATE_LABEL: Record<PtmRequestState, string> = {
  REQUESTED: "Requested",
  APPROVED: "Approved",
  REJECTED: "Declined",
  CANCELLED: "Withdrawn",
};

export const JOB_STATE_LABEL: Record<PerfJobState, string> = {
  QUEUED: "Waiting",
  RUNNING: "In progress",
  DONE: "Ready",
  FAILED: "Failed",
  EXPIRED: "Expired",
};

/** "Diya", "3 students" or "Whole batch". */
export function requestScope(r: Pick<PtmRequestView, "whole_batch" | "student_names">): string {
  if (r.whole_batch) return "Whole batch";
  return r.student_names.length === 1 ? r.student_names[0] : `${r.student_names.length} students`;
}

/** Whether generating ``count`` reports should run as a background job. */
export function runsInBackground(count: number, threshold: number | undefined): boolean {
  return count >= (threshold ?? 30);
}
