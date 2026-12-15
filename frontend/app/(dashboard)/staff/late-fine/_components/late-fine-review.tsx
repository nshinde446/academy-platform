"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";
import {
  Dialog,
  DialogClose,
  DialogDescription,
  DialogPopup,
  DialogTitle,
} from "@/components/ui/dialog";
import apiClient, { apiErrorMessage } from "@/services/api-client";
import {
  DECISION_CHIP,
  DECISION_LABEL,
  ddmmyyyy,
  localToday,
  time12h,
  type FineDecision,
} from "@/lib/late-arrival";

export interface ReviewIntimation {
  expected_arrival: string;
  reason: string;
  submitted_at: string | null;
  informed_after_start: boolean;
  arrived_after_expected: boolean;
  /** Reason given after punching in (DOC-20261212 §4: allowed the same day). */
  informed_after_arrival?: boolean;
}

export interface ReviewRow {
  day_id: string;
  date: string;
  staff_id: string;
  name: string;
  employee_code: string;
  department: string | null;
  reference: string | null;
  reference_kind: string | null;
  in: string;
  late_minutes: number;
  fine: number;
  fine_after_decision: number;
  decision: FineDecision | null;
  decision_note: string | null;
  decided_by: string | null;
  decided_at: string | null;
  intimation: ReviewIntimation | null;
}

export interface ReviewResponse {
  start: string;
  end: string;
  rows: ReviewRow[];
  summary: {
    days: number;
    fine_total: number;
    waived_total: number;
    to_review: number;
    with_intimation: number;
  };
}

export type ReviewFilter = "all" | "intimated" | "PENDING" | "KEEP" | "WAIVE";

export const FILTERS: { value: ReviewFilter; label: string }[] = [
  { value: "all", label: "All fined days" },
  { value: "intimated", label: "Informed in advance" },
  { value: "PENDING", label: "Not reviewed" },
  { value: "WAIVE", label: "Waived" },
  { value: "KEEP", label: "Kept" },
];

export function filterParams(f: ReviewFilter): Record<string, string> {
  if (f === "intimated") return { only_intimated: "true" };
  if (f === "all") return {};
  return { decision: f };
}

function monthStart(today: string): string {
  return `${today.slice(0, 8)}01`;
}

/**
 * HR late-fine review (Prior Intimation spec §4). Every fined day with the
 * staff member's advance reason, if any; HR keeps (deducts) or waives each
 * day's fine. A waived fine drops out of reports, the staff portal and payroll.
 */
export function LateFineReview({ branchId }: { branchId: string | undefined }) {
  const toast = useToast();
  const qc = useQueryClient();
  const today = localToday();
  const [start, setStart] = useState(monthStart(today));
  const [end, setEnd] = useState(today);
  const [filter, setFilter] = useState<ReviewFilter>("all");
  const [target, setTarget] = useState<{ row: ReviewRow; decision: FineDecision } | null>(null);
  const [note, setNote] = useState("");

  const q = useQuery<ReviewResponse>({
    queryKey: ["late-fine-review", branchId ?? "", start, end, filter],
    queryFn: async () =>
      (await apiClient.get<ReviewResponse>("/api/v1/staff/late-fine-review", {
        params: { branch_id: branchId, start, end, ...filterParams(filter) },
      })).data,
    enabled: !!branchId && !!start && !!end && start <= end,
  });

  const decide = useMutation({
    mutationFn: async (v: { dayId: string; decision: FineDecision; note: string }) =>
      apiClient.post(`/api/v1/staff/late-fine-review/${v.dayId}/decision`,
        { decision: v.decision, note: v.note.trim() || null },
        { params: { branch_id: branchId } }),
    onSuccess: (_r, v) => {
      toast.success(v.decision === "WAIVE" ? "Fine waived" : "Fine kept");
      void qc.invalidateQueries({ queryKey: ["late-fine-review"] });
      setTarget(null);
      setNote("");
    },
    onError: (e) => toast.error("Could not save", apiErrorMessage(e, "Try again.")),
  });

  function open(row: ReviewRow, decision: FineDecision) {
    setNote(row.decision === decision ? row.decision_note ?? "" : "");
    setTarget({ row, decision });
  }

  const data = q.data;

  return (
    <section className="flex flex-col gap-3 rounded-lg border p-4">
      <div className="flex flex-col gap-0.5">
        <h2 className="text-sm font-semibold">Late fine review</h2>
        <p className="text-xs text-muted-foreground">
          Fines apply as per the rules. Where a staff member informed in advance, their reason
          is shown — keep or waive the fine for that day only.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rv_from">From</Label>
          <Input id="rv_from" type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rv_to">To</Label>
          <Input id="rv_to" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rv_filter">Show</Label>
          <select
            id="rv_filter"
            value={filter}
            onChange={(e) => setFilter(e.target.value as ReviewFilter)}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          >
            {FILTERS.map((f) => (
              <option key={f.value} value={f.value}>{f.label}</option>
            ))}
          </select>
        </div>
      </div>

      {data && (
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
          <span>{data.summary.days} fined days</span>
          <span>{data.summary.with_intimation} informed in advance</span>
          <span>{data.summary.to_review} not reviewed</span>
          <span>Fines ₹{data.summary.fine_total}</span>
          {data.summary.waived_total > 0 && <span>Waived ₹{data.summary.waived_total}</span>}
        </div>
      )}

      {q.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : q.isError ? (
        <p className="text-sm text-destructive">{apiErrorMessage(q.error, "Could not load fines.")}</p>
      ) : !data || data.rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No fined days for this selection.</p>
      ) : (
        <div className="-mx-4 overflow-x-auto sm:mx-0">
          <table className="w-full min-w-[860px] text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium">Date</th>
                <th className="px-3 py-2 font-medium">Staff</th>
                <th className="px-3 py-2 font-medium">Due · In</th>
                <th className="px-3 py-2 text-right font-medium">Late</th>
                <th className="px-3 py-2 text-right font-medium">Fine</th>
                <th className="px-3 py-2 font-medium">Prior intimation</th>
                <th className="px-3 py-2 font-medium">Decision</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.day_id} className="border-b align-top last:border-0">
                  <td className="whitespace-nowrap px-3 py-2">{ddmmyyyy(r.date)}</td>
                  <td className="px-3 py-2">
                    <div className="font-medium">{r.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {[r.employee_code, r.department].filter(Boolean).join(" · ")}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-xs">
                    {r.reference ?? "—"} · {r.in}
                    <div className="text-muted-foreground">
                      {r.reference_kind === "LECTURE" ? "1st lecture" : "Shift start"}
                    </div>
                  </td>
                  <td className="px-3 py-2 text-right">{r.late_minutes} min</td>
                  <td className="whitespace-nowrap px-3 py-2 text-right">
                    {r.decision === "WAIVE" ? (
                      <span className="text-muted-foreground line-through">₹{r.fine}</span>
                    ) : (
                      <>₹{r.fine}</>
                    )}
                  </td>
                  <td className="max-w-[18rem] px-3 py-2 text-xs">
                    {r.intimation ? (
                      <>
                        <div className="break-words">{r.intimation.reason}</div>
                        {!r.intimation.informed_after_arrival && (
                          <div className="text-muted-foreground">
                            Expected {time12h(r.intimation.expected_arrival)}
                          </div>
                        )}
                        <div className="mt-1 flex flex-wrap gap-1">
                          {r.intimation.informed_after_arrival ? (
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-800 dark:text-amber-200">
                              Informed after arrival
                            </span>
                          ) : r.intimation.informed_after_start && (
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-800 dark:text-amber-200">
                              Informed after start
                            </span>
                          )}
                          {r.intimation.arrived_after_expected && (
                            <span className="rounded bg-red-500/15 px-1.5 py-0.5 text-[10px] text-red-700 dark:text-red-300">
                              Later than informed
                            </span>
                          )}
                        </div>
                      </>
                    ) : (
                      <span className="text-muted-foreground">No reason available</span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-col items-start gap-1.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${DECISION_CHIP[r.decision ?? "PENDING"]}`}
                        title={r.decided_by ? `By ${r.decided_by}` : undefined}
                      >
                        {r.decision ? DECISION_LABEL[r.decision] : "Not reviewed"}
                      </span>
                      {r.decision_note && (
                        <span className="max-w-[12rem] break-words text-[11px] text-muted-foreground">
                          {r.decision_note}
                        </span>
                      )}
                      <div className="flex gap-1">
                        <Button size="sm" variant="outline" disabled={r.decision === "KEEP"}
                          onClick={() => open(r, "KEEP")}>Keep</Button>
                        <Button size="sm" variant="outline" disabled={r.decision === "WAIVE"}
                          onClick={() => open(r, "WAIVE")}>Waive</Button>
                      </div>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={!!target} onOpenChange={(o) => { if (!o && !decide.isPending) setTarget(null); }}>
        <DialogPopup className="max-w-md">
          <DialogTitle>
            {target?.decision === "WAIVE" ? "Waive this fine?" : "Keep this fine?"}
          </DialogTitle>
          <DialogDescription>
            {target
              ? `${target.row.name} · ${ddmmyyyy(target.row.date)} · ₹${target.row.fine}. ` +
                (target.decision === "WAIVE"
                  ? "It will not be deducted. Applies to this day only."
                  : "It will be deducted as per the rules.")
              : ""}
          </DialogDescription>
          <div className="mt-4 flex flex-col gap-1.5">
            <Label htmlFor="rv_note">Note (optional)</Label>
            <Input id="rv_note" value={note} maxLength={300}
              placeholder="e.g. Genuine breakdown, informed in time"
              onChange={(e) => setNote(e.target.value)} />
            <span className="text-[11px] text-muted-foreground">The staff member sees this in their portal.</span>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <DialogClose render={<Button variant="outline" type="button" disabled={decide.isPending}>Cancel</Button>} />
            <Button
              type="button"
              disabled={decide.isPending}
              onClick={() => target && decide.mutate({ dayId: target.row.day_id, decision: target.decision, note })}
            >
              {decide.isPending ? "Saving…" : target?.decision === "WAIVE" ? "Waive fine" : "Keep fine"}
            </Button>
          </div>
        </DialogPopup>
      </Dialog>
    </section>
  );
}
