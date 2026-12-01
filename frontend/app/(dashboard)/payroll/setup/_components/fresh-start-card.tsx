"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { useToast } from "@/components/ui/toast";
import { apiErrorMessage } from "@/lib/api-error";
import { useFreshStart, useFreshStartPreview, type FreshStartSummary } from "@/hooks/use-payroll";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

export function describeFreshStart(p: FreshStartSummary | undefined): string {
  if (!p) return "Checking what will change…";
  const parts: string[] = [];
  parts.push(
    p.months_cleared.length
      ? `Retires ${p.months_cleared.join(", ")} (hidden from setup and reports).`
      : "No earlier months to retire.",
  );
  parts.push(
    p.staff_reset
      ? `Resets ${p.staff_reset} staff balance${p.staff_reset === 1 ? "" : "s"} to 0.`
      : "Every balance is already 0.",
  );
  if (p.requests_cancelled) {
    parts.push(`Cancels ${p.requests_cancelled} open extra-day request${p.requests_cancelled === 1 ? "" : "s"}.`);
  }
  parts.push("Old rows stay on each staff ledger for audit. Enter a reason (audited).");
  return parts.join(" ");
}

/**
 * "Start payroll fresh from this month": retires earlier (trial) months and
 * opens the selected month with a 0 balance for everyone.
 */
export function FreshStartCard({
  branchId,
  year,
  month,
}: {
  branchId: string | undefined;
  year: number;
  month: number;
}) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const preview = useFreshStartPreview(branchId, year, month, true);
  const freshStart = useFreshStart(branchId);
  const p = preview.data;
  const label = `${MONTHS[month - 1]} ${year}`;
  const blocked = (p?.blocked_by.length ?? 0) > 0;
  const nothingToDo = !!p && p.months_cleared.length === 0 && p.staff_reset === 0 && p.requests_cancelled === 0;

  return (
    <section className="flex flex-col gap-2 rounded-md border border-dashed p-4">
      <h2 className="text-sm font-semibold">Go live: start payroll fresh from {label}</h2>
      <p className="text-sm text-muted-foreground">
        Use this once, when payroll goes live. Months before {label} are retired,
        every staff member starts {label} with 0 banked days, and {label} becomes
        the go-live month (earlier months can only be practice runs from then on).
      </p>
      {blocked && (
        <p className="text-sm text-destructive" role="alert">
          {p!.blocked_by.join(", ")} is already closed. Reopen it first.
        </p>
      )}
      {nothingToDo && !blocked && (
        <p className="text-sm text-muted-foreground">
          Nothing to reset: {label} already starts fresh.
        </p>
      )}
      <div>
        <Button
          variant="outline"
          className="text-destructive"
          disabled={!p || blocked || nothingToDo || freshStart.isPending}
          onClick={() => setOpen(true)}
        >
          Start fresh from {label}…
        </Button>
      </div>

      <PromptDialog
        open={open}
        onOpenChange={setOpen}
        title={`Start payroll fresh from ${label}?`}
        description={describeFreshStart(p)}
        label="Reason"
        placeholder="e.g. Payroll go-live; earlier months were a trial"
        required
        confirmLabel="Start fresh"
        onConfirm={async (reason) => {
          try {
            const out = await freshStart.mutateAsync({ year, month, reason });
            toast.success(
              `Payroll starts fresh from ${label}`,
              `${out.months_cleared.length} month(s) retired · ${out.staff_reset} balance(s) reset`,
            );
          } catch (e) {
            toast.error("Could not start fresh", apiErrorMessage(e, "Please try again."));
          } finally {
            setOpen(false);
          }
        }}
      />
    </section>
  );
}
