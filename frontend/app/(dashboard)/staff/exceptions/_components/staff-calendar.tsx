"use client";

import { useState } from "react";
import { useStaff } from "../../_hooks/use-staff";
import { useStaffCalendar } from "../../_hooks/use-attendance-policy";
import { FlagBadges, formatRupees, staffTypeLabel } from "../../_components/attendance-flags";

const STATUS: Record<string, { label: string; cls: string }> = {
  PRESENT: { label: "P", cls: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300" },
  LATE: { label: "L", cls: "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-300" },
  HALF_DAY: { label: "HD", cls: "bg-sky-50 text-sky-700 dark:bg-sky-950/40 dark:text-sky-300" },
  ABSENT: { label: "A", cls: "bg-muted text-foreground" },
  WO: { label: "WO", cls: "bg-muted/40 text-muted-foreground" },
  HOLIDAY: { label: "HL", cls: "bg-muted/40 text-muted-foreground" },
};

const WEEK_HEAD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// Staff-wise month calendar (FRS §8): status, IN/OUT, flags and fine per day.
export function StaffCalendarView({ branchId }: { branchId: string | undefined }) {
  const staffQuery = useStaff(branchId);
  const now = new Date();
  const [staffId, setStaffId] = useState("");
  const [ym, setYm] = useState(
    `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`,
  );
  const [y, m] = ym.split("-").map(Number);
  const cal = useStaffCalendar(branchId, staffId, y, m);

  // Monday-first offset for the 1st of the month.
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <select
          value={staffId}
          onChange={(e) => setStaffId(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm sm:max-w-sm"
          aria-label="Staff"
        >
          <option value="">Select staff…</option>
          {(staffQuery.data ?? []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.emp_code} · {s.first_name} {s.last_name}
            </option>
          ))}
        </select>
        <input
          type="month"
          value={ym}
          onChange={(e) => e.target.value && setYm(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          aria-label="Month"
        />
        {cal.data && (
          <span className="text-sm text-muted-foreground">
            {staffTypeLabel(cal.data.staff_type)} · fine this month{" "}
            <span className="font-medium text-foreground">{formatRupees(cal.data.fine_total)}</span>
          </span>
        )}
      </div>

      {!staffId ? (
        <p className="text-sm text-muted-foreground">Pick a staff member to see their month.</p>
      ) : cal.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : cal.isError || !cal.data ? (
        <p className="text-sm text-destructive">Failed to load the calendar.</p>
      ) : (
        <div className="grid grid-cols-7 gap-1 text-xs">
          {WEEK_HEAD.map((d) => (
            <div key={d} className="px-1 py-1 text-center font-medium text-muted-foreground">
              {d}
            </div>
          ))}
          {Array.from({ length: lead }).map((_, i) => (
            <div key={`pad-${i}`} />
          ))}
          {cal.data.days.map((d) => {
            const st = STATUS[d.status] ?? STATUS.ABSENT;
            return (
              <div
                key={d.date}
                className={`flex min-h-20 flex-col gap-0.5 rounded-md border p-1 ${st.cls}`}
                title={d.shift_start ? `Shift ${d.shift_start}–${d.shift_end ?? "?"}` : undefined}
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium">{Number(d.date.slice(8))}</span>
                  <span className="font-semibold">{st.label}</span>
                </div>
                {d.in_time && (
                  <span className="tabular-nums">
                    {d.in_time}–{d.out_time ?? "?"}
                  </span>
                )}
                {d.fine > 0 && <span className="font-medium">{formatRupees(d.fine)}</span>}
                <span className="hidden sm:block">
                  <FlagBadges flags={d.flags} hide={["LATE"]} />
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
