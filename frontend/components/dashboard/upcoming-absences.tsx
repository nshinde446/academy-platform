"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent } from "@/components/ui/card";
import { SectionLabel } from "@/components/dashboard/kpi-block";
import apiClient from "@/services/api-client";
import { ddmmyyyy, time12h } from "@/lib/late-arrival";

export interface UpcomingLateArrival {
  id: string;
  kind?: "LATE_ARRIVAL" | "EARLY_LEAVE";
  staff_id: string;
  name: string;
  employee_code: string | null;
  department: string | null;
  date: string;
  expected_arrival: string;
  reason: string;
  submitted_at: string | null;
  arrived: boolean;
}

export interface UpcomingLeave {
  id: string;
  staff_id: string | null;
  name: string;
  employee_code: string | null;
  department: string | null;
  leave_type: string;
  half_day: boolean;
  start_date: string;
  end_date: string;
  days: number | null;
  status: "pending" | "approved";
  reason: string | null;
}

export interface UpcomingAbsences {
  today: string;
  until: string;
  late_arrivals: UpcomingLateArrival[];
  leaves: UpcomingLeave[];
}

const LEAVE_TYPE: Record<string, string> = {
  casual: "Casual",
  sick: "Sick",
  paid: "Paid",
  lwp: "LWP",
  wof: "WOF/LEAVE",
};

/** What the right-hand time column says for a notice. */
export function noticeWhen(a: UpcomingLateArrival): string {
  if (a.kind === "EARLY_LEAVE") return `Leaving ${time12h(a.expected_arrival)}`;
  return a.arrived ? "Arrived" : `by ${time12h(a.expected_arrival)}`;
}

export function useUpcomingAbsences(branchId: string | undefined, enabled = true) {
  return useQuery<UpcomingAbsences>({
    queryKey: ["upcoming-absences", branchId ?? ""],
    queryFn: async () =>
      (await apiClient.get<UpcomingAbsences>("/api/v1/admin/leave-requests/upcoming", {
        params: { branch_id: branchId, days: 14 },
      })).data,
    enabled: enabled && !!branchId,
    refetchInterval: 60_000,
  });
}

export function dayLabel(iso: string, today: string): string {
  if (iso === today) return "Today";
  const t = new Date(`${today}T00:00:00Z`);
  t.setUTCDate(t.getUTCDate() + 1);
  if (iso === t.toISOString().slice(0, 10)) return "Tomorrow";
  return ddmmyyyy(iso);
}

function leaveSpan(l: UpcomingLeave, today: string): string {
  const a = dayLabel(l.start_date, today);
  if (l.start_date === l.end_date) return l.half_day ? `${a} (half day)` : a;
  return `${a} → ${dayLabel(l.end_date, today)}`;
}

/**
 * Admin dashboard "Upcoming Leaves & Late Arrivals" (Prior Intimation spec §3):
 * every staff late-arrival notice and pending/approved leave for the next two
 * weeks, so classes and duties can be arranged in time.
 */
export function UpcomingAbsencesSection({ branchId }: { branchId: string | undefined }) {
  const q = useUpcomingAbsences(branchId);
  const data = q.data;

  return (
    <section id="upcoming-absences" className="flex scroll-mt-4 flex-col gap-3">
      <SectionLabel>Upcoming Leaves &amp; Late Arrivals</SectionLabel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardContent className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Late arrivals &amp; early leaves</h3>
              <span className="text-xs text-muted-foreground">
                {data ? data.late_arrivals.length : "…"}
              </span>
            </div>
            {q.isLoading ? (
              <p className="text-sm text-muted-foreground">Loading…</p>
            ) : q.isError ? (
              <p className="text-sm text-destructive">Could not load late arrivals.</p>
            ) : !data || data.late_arrivals.length === 0 ? (
              <p className="text-sm text-muted-foreground">No one has informed a late arrival or early leave.</p>
            ) : (
              <ul className="flex flex-col divide-y">
                {data.late_arrivals.map((a) => (
                  <li key={a.id} className="flex items-start justify-between gap-3 py-2">
                    <div className="min-w-0">
                      <div className="text-sm font-medium">
                        {a.name}
                        <span className="ml-1 text-xs font-normal text-muted-foreground">
                          {[a.employee_code, a.department].filter(Boolean).join(" · ")}
                        </span>
                      </div>
                      <div className="break-words text-xs text-muted-foreground">
                        {a.kind === "EARLY_LEAVE" ? "Early leave · " : ""}
                        {a.reason}
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="text-xs font-medium">{dayLabel(a.date, data.today)}</div>
                      <div className="text-xs text-muted-foreground">{noticeWhen(a)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Leaves</h3>
              <Link href="/leave-requests" className="text-xs text-primary underline">
                Leave requests
              </Link>
            </div>
            {q.isLoading ? (
              <p className="text-sm text-muted-foreground">Loading…</p>
            ) : q.isError ? (
              <p className="text-sm text-destructive">Could not load leaves.</p>
            ) : !data || data.leaves.length === 0 ? (
              <p className="text-sm text-muted-foreground">No staff leave in the next two weeks.</p>
            ) : (
              <ul className="flex flex-col divide-y">
                {data.leaves.map((l) => (
                  <li key={l.id} className="flex items-start justify-between gap-3 py-2">
                    <div className="min-w-0">
                      <div className="text-sm font-medium">
                        {l.name}
                        <span className="ml-1 text-xs font-normal text-muted-foreground">
                          {[l.employee_code, l.department].filter(Boolean).join(" · ")}
                        </span>
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {LEAVE_TYPE[l.leave_type] ?? l.leave_type}
                        {l.reason ? ` · ${l.reason}` : ""}
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="text-xs font-medium">{leaveSpan(l, data.today)}</div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium capitalize ${
                          l.status === "approved"
                            ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                            : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                        }`}
                      >
                        {l.status}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </section>
  );
}
