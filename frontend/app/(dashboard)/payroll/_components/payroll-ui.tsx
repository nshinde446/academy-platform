"use client";

import { Badge } from "@/components/ui/badge";
import type { StatusTone } from "@/hooks/use-payroll";

export const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** 26 → "26", 25.5 → "25.5". */
export function num(v: number): string {
  return v === Math.trunc(v) ? String(v) : v.toFixed(1);
}

export function signed(v: number): string {
  return `${v > 0 ? "+" : ""}${num(v)}`;
}

const TONE_VARIANT: Record<StatusTone, "success" | "warning" | "destructive" | "secondary"> = {
  good: "success",
  warn: "warning",
  danger: "destructive",
  muted: "secondary",
};

export function StatusBadge({ tone, label }: { tone: StatusTone; label: string }) {
  return <Badge variant={TONE_VARIANT[tone] ?? "secondary"}>{label}</Badge>;
}

/** Month lifecycle in plain words (backend values stay OPEN/CLOSED/LOCKED). */
export const LIFECYCLE_LABEL: Record<string, string> = {
  NOT_SET: "Not set up",
  OPEN: "Draft",
  CLOSED: "Finalised",
  LOCKED: "Paid & locked",
};

export const LIFECYCLE_VARIANT: Record<string, "secondary" | "default" | "success" | "outline"> = {
  NOT_SET: "outline",
  OPEN: "secondary",
  CLOSED: "default",
  LOCKED: "success",
};

/** One word per idea, used in headers, hovers and the glossary. */
export const TERMS = {
  required: "Days the staff member must work this month (after any approved make-up days).",
  worked: "Days present, from biometric attendance. Half days count as 0.5.",
  paid: "Declared paid holidays and leaves, counted as worked days.",
  bankedStart: "Banked days carried in from last month. Negative means days owed.",
  change: "How banked days moved this month: + extra days worked, − short days.",
  bankedEnd: "Banked days carried into next month.",
  unpaid: "Short days the bank could not cover. These are a salary deduction.",
  lateFine: "Sum of the daily late fines this month.",
};

export function Glossary() {
  return (
    <dl className="grid gap-1 text-xs">
      <div><dt className="inline font-semibold">Banked days: </dt><dd className="inline">off days carried from month to month. Work extra and they go up; work less and they go down. Negative = days owed.</dd></div>
      <div><dt className="inline font-semibold">Short days: </dt><dd className="inline">days below the required count this month.</dd></div>
      <div><dt className="inline font-semibold">Unpaid days: </dt><dd className="inline">short days the bank could not cover, deducted from salary.</dd></div>
      <div><dt className="inline font-semibold">Draft / Finalised / Paid &amp; locked: </dt><dd className="inline">a draft month is a live preview; finalising freezes the figures and moves banked days; locking marks payroll as paid.</dd></div>
    </dl>
  );
}
