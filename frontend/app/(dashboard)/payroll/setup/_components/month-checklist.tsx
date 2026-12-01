"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogDescription,
  DialogPopup,
  DialogTitle,
} from "@/components/ui/dialog";
import type { MonthChecks, MonthSettings } from "@/hooks/use-payroll";

type StepState = "done" | "current" | "todo" | "attention";

export interface Step {
  key: string;
  title: string;
  detail: string;
  state: StepState;
  href?: string;
  linkLabel?: string;
}

/** The month as a guided checklist instead of bare OPEN/CLOSED/LOCKED words. */
export function buildSteps(month: MonthSettings | undefined, checks: MonthChecks | undefined): Step[] {
  const lifecycle = month?.lifecycle ?? "NOT_SET";
  const setUp = lifecycle !== "NOT_SET";
  const finalised = lifecycle === "CLOSED" || lifecycle === "LOCKED";
  const paid = lifecycle === "LOCKED";
  const attendanceIssues = (checks?.items ?? []).filter((i) =>
    ["low_attendance", "no_attendance", "month_not_over"].includes(i.code),
  ).length;
  const pending = checks?.pending_requests ?? 0;

  const steps: Step[] = [
    {
      key: "setup",
      title: "Set required days & holidays",
      detail: setUp
        ? `${month!.required_days} required days, ${month!.holidays.length} holiday(s)`
        : "Create the month with its required working days.",
      state: setUp ? "done" : "current",
    },
    {
      key: "attendance",
      title: "Review attendance",
      detail: !setUp
        ? "Check staff with very low attendance before finalising."
        : finalised
          ? "Reviewed"
          : attendanceIssues
            ? `${attendanceIssues} thing(s) to check`
            : "No attendance gaps found",
      state: finalised ? "done" : !setUp ? "todo" : attendanceIssues ? "attention" : "done",
      href: "/payroll",
      linkLabel: "Open report",
    },
    {
      key: "requests",
      title: "Decide extra-day requests",
      detail: pending ? `${pending} waiting for a decision` : "Nothing waiting",
      state: finalised ? "done" : !setUp ? "todo" : pending ? "attention" : "done",
      href: "/payroll/requests",
      linkLabel: "Open requests",
    },
    {
      key: "finalise",
      title: "Finalise the month",
      detail: finalised ? "Figures frozen and banked days moved" : "Freezes the figures and moves banked days.",
      state: finalised ? "done" : setUp ? "current" : "todo",
    },
    {
      key: "paid",
      title: "Mark as paid (lock)",
      detail: paid ? "Payroll paid, month locked" : "Lock the month once salaries are paid.",
      state: paid ? "done" : finalised ? "current" : "todo",
    },
  ];
  // Only the first not-done step is "current".
  let seenCurrent = false;
  return steps.map((s) => {
    if (s.state === "current" || s.state === "attention") {
      if (seenCurrent && s.state === "current") return { ...s, state: "todo" as const };
      seenCurrent = true;
    }
    return s;
  });
}

const DOT: Record<StepState, string> = {
  done: "bg-[var(--success)] text-white",
  current: "bg-primary text-primary-foreground",
  attention: "bg-[var(--warning)] text-white",
  todo: "bg-muted text-muted-foreground",
};

export function MonthChecklist({ steps }: { steps: Step[] }) {
  return (
    <ol className="grid gap-2 sm:grid-cols-5" aria-label="Month checklist">
      {steps.map((s, i) => (
        <li
          key={s.key}
          className="flex gap-2 rounded-md border p-2.5"
          aria-current={s.state === "current" || s.state === "attention" ? "step" : undefined}
          data-state={s.state}
        >
          <span
            className={`flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${DOT[s.state]}`}
            aria-hidden
          >
            {s.state === "done" ? "✓" : s.state === "attention" ? "!" : i + 1}
          </span>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-sm font-medium">{s.title}</span>
            <span className="text-xs text-muted-foreground">{s.detail}</span>
            {s.href && s.state === "attention" && (
              <Link href={s.href} className="text-xs text-primary underline-offset-2 hover:underline">
                {s.linkLabel}
              </Link>
            )}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** Pre-close check: errors block; warnings must be read and confirmed. */
export function FinaliseDialog({
  open,
  onOpenChange,
  monthLabel,
  checks,
  loading,
  busy,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  monthLabel: string;
  checks: MonthChecks | undefined;
  loading: boolean;
  busy: boolean;
  onConfirm: () => void;
}) {
  const errors = checks?.items.filter((i) => i.level === "error") ?? [];
  const warnings = checks?.items.filter((i) => i.level === "warning") ?? [];
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogPopup className="max-w-lg">
        <DialogTitle>Finalise {monthLabel}?</DialogTitle>
        <DialogDescription>
          Finalising freezes every figure and moves each person&apos;s banked days. You can
          reopen it later with a reason, but check these first.
        </DialogDescription>
        <div className="mt-3 flex flex-col gap-2 text-sm">
          {loading || !checks ? (
            <p className="text-muted-foreground">Running checks…</p>
          ) : errors.length === 0 && warnings.length === 0 ? (
            <p className="text-[var(--success)]">✓ All checks passed.</p>
          ) : (
            <ul className="flex flex-col gap-1.5" aria-label="Checks">
              {errors.map((i) => (
                <li key={i.code} className="rounded-md bg-destructive/10 px-2.5 py-1.5 text-destructive">
                  ✕ {i.message}
                </li>
              ))}
              {warnings.map((i) => (
                <li key={i.code} className="rounded-md bg-muted px-2.5 py-1.5">
                  ⚠ {i.message}
                </li>
              ))}
            </ul>
          )}
          {errors.length > 0 && (
            <p className="text-xs text-muted-foreground">Fix the items marked ✕ before finalising.</p>
          )}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <DialogClose render={<Button variant="outline" disabled={busy}>Cancel</Button>} />
          <Button
            onClick={onConfirm}
            disabled={busy || loading || !checks || !checks.can_close}
          >
            {busy ? "Finalising…" : warnings.length ? "Finalise anyway" : "Finalise"}
          </Button>
        </div>
      </DialogPopup>
    </Dialog>
  );
}
