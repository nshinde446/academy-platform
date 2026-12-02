"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useBranchId, useRoles } from "@/store/user-store";
import apiClient from "@/services/api-client";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { TableSkeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { StaffManualMarkDialog } from "../../attendance/_components/staff-manual-mark-dialog";
import type { StaffDayRegisterRow } from "../../attendance/_schemas/staff-attendance";
import { useStaffExceptions } from "../_hooks/use-attendance-policy";
import type { ExceptionRow } from "../_schemas/attendance-policy";
import {
  FlagBadges,
  formatRupees,
  staffTypeLabel,
  type AttendanceFlag,
} from "../_components/attendance-flags";
import { StaffCalendarView } from "./_components/staff-calendar";

function localISO(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function fmtDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}-${m}-${y}`;
}

function fmtHm(min: number | null | undefined): string {
  if (!min) return "—";
  return `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m`;
}

type Tab =
  | "summary"
  | "LATE"
  | "LECTURE_MISSED"
  | "SHORT_HOURS"
  | "INCOMPLETE"
  | "COMP_OFF"
  | "MANUAL_PUNCH"
  | "calendar";

const TABS: { key: Tab; label: string; total?: string }[] = [
  { key: "summary", label: "Fine summary" },
  { key: "LATE", label: "Late", total: "late_days" },
  { key: "LECTURE_MISSED", label: "Lecture missed", total: "lecture_missed" },
  { key: "SHORT_HOURS", label: "Short hours", total: "short_hours" },
  { key: "INCOMPLETE", label: "Incomplete punch", total: "incomplete" },
  { key: "COMP_OFF", label: "Comp-off register", total: "comp_off" },
  { key: "MANUAL_PUNCH", label: "Manual punches", total: "manual_punch" },
  { key: "calendar", label: "Staff calendar" },
];

export default function StaffExceptionsPage() {
  const { branchId } = useBranchId();
  const { isManager } = useRoles();
  const now = new Date();
  const [start, setStart] = useState(localISO(new Date(now.getFullYear(), now.getMonth(), 1)));
  const [end, setEnd] = useState(localISO(now));
  const [staffType, setStaffType] = useState("");
  const [tab, setTab] = useState<Tab>("summary");
  const [fix, setFix] = useState<ExceptionRow | null>(null);
  const [busy, setBusy] = useState(false);

  const q = useStaffExceptions(branchId, start, end, staffType);
  const data = q.data;
  const rows = useMemo(
    () =>
      tab === "summary" || tab === "calendar" || !data
        ? []
        : data.rows.filter((r) => r.flags.includes(tab)),
    [data, tab],
  );

  async function exportXlsx() {
    if (!branchId) return;
    setBusy(true);
    try {
      const params = new URLSearchParams({ branch_id: branchId, start, end });
      if (staffType) params.set("staff_type", staffType);
      const res = await apiClient.get(`/api/v1/staff/exceptions/export?${params}`, {
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(res.data as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `StaffAttendanceExceptions_${start}_to_${end}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } finally {
      setBusy(false);
    }
  }

  const rangeError = start > end ? "From date must not be after To date." : "";

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Staff attendance exceptions"
        description="Late arrivals (teachers vs first lecture, non-teaching vs shift start) with fines, missed lectures, short hours, incomplete punches, comp-off days and manual punches — plus the fine total per staff."
        actions={
          <>
            <Button variant="secondary" size="sm" render={<Link href="/staff/shifts" />}>
              Shifts
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/staff/attendance-rules" />}>
              Rules
            </Button>
            <Button size="sm" onClick={exportXlsx} disabled={busy || !!rangeError || !data}>
              {busy ? "Exporting…" : "Export Excel"}
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label="From" className="sm:w-40" />
        <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} aria-label="To" className="sm:w-40" />
        <select
          value={staffType}
          onChange={(e) => setStaffType(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          aria-label="Staff type"
        >
          <option value="">Teaching + non-teaching</option>
          <option value="TEACHING">Teaching only</option>
          <option value="NON_TEACHING">Non-teaching only</option>
        </select>
      </div>
      {rangeError && <p className="text-sm text-destructive">{rangeError}</p>}

      {data && data.unevaluated_days > 0 && (
        <div className="rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          {data.unevaluated_days} day record(s) in this period were recorded before the new rules
          and still show the old slab fine.{" "}
          {isManager ? (
            <Link className="underline" href="/staff/attendance-rules">
              Recalculate them
            </Link>
          ) : (
            "An admin can recalculate them."
          )}
        </div>
      )}

      {data && (
        <Card size="sm">
          <CardContent>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              <Kpi label="Total fine" value={formatRupees(data.totals.fine_total ?? 0)} />
              <Kpi label="Late days" value={data.totals.late_days ?? 0} />
              <Kpi label="Lecture missed" value={data.totals.lecture_missed ?? 0} />
              <Kpi label="Short hours" value={data.totals.short_hours ?? 0} />
              <Kpi label="Incomplete" value={data.totals.incomplete ?? 0} />
              <Kpi label="Comp-off" value={data.totals.comp_off ?? 0} />
              <Kpi label="No shift set" value={data.totals.no_shift ?? 0} />
            </div>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap gap-1 border-b" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${
              tab === t.key
                ? "border-primary font-medium text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {t.label}
            {t.total && data ? ` (${data.totals[t.total] ?? 0})` : ""}
          </button>
        ))}
      </div>

      {tab === "calendar" ? (
        <StaffCalendarView branchId={branchId} />
      ) : q.isLoading ? (
        <TableSkeleton rows={6} />
      ) : q.isError || !data ? (
        <p className="text-sm text-destructive">Failed to load exceptions.</p>
      ) : tab === "summary" ? (
        data.summary.length === 0 ? (
          <p className="text-sm text-muted-foreground">No attendance in this period.</p>
        ) : (
          <div className="overflow-hidden rounded-xl border">
            <Table stickyHeader containerClassName="max-h-[60vh]">
              <TableHeader>
                <TableRow>
                  <TableHead>Staff</TableHead>
                  <TableHead className="hidden sm:table-cell">Type</TableHead>
                  <TableHead className="text-right">Present</TableHead>
                  <TableHead className="text-right">Late</TableHead>
                  <TableHead className="text-right">Fine</TableHead>
                  <TableHead className="hidden md:table-cell text-right">Missed</TableHead>
                  <TableHead className="hidden md:table-cell text-right">Short</TableHead>
                  <TableHead className="hidden md:table-cell text-right">Incompl.</TableHead>
                  <TableHead className="hidden md:table-cell text-right">Comp-off</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.summary.map((s) => (
                  <TableRow key={s.staff_id}>
                    <TableCell>
                      <div className="font-medium">{s.name}</div>
                      <div className="text-xs text-muted-foreground">
                        {s.emp_code} · {s.department}
                      </div>
                    </TableCell>
                    <TableCell className="hidden sm:table-cell">{staffTypeLabel(s.staff_type)}</TableCell>
                    <TableCell className="text-right tabular-nums">{s.present_days}</TableCell>
                    <TableCell className="text-right tabular-nums">{s.late_days}</TableCell>
                    <TableCell className="text-right tabular-nums font-medium">
                      {formatRupees(s.fine_total)}
                      {s.fine_before_cap > s.fine_total && (
                        <span className="block text-[11px] text-muted-foreground" title="Monthly cap applied">
                          capped from {formatRupees(s.fine_before_cap)}
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="hidden md:table-cell text-right tabular-nums">{s.lecture_missed}</TableCell>
                    <TableCell className="hidden md:table-cell text-right tabular-nums">{s.short_hours}</TableCell>
                    <TableCell className="hidden md:table-cell text-right tabular-nums">{s.incomplete}</TableCell>
                    <TableCell className="hidden md:table-cell text-right tabular-nums">{s.comp_off}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing in this list for the period.</p>
      ) : (
        <ExceptionTable
          tab={tab as AttendanceFlag}
          rows={rows}
          onFix={isManager && tab === "INCOMPLETE" ? setFix : undefined}
        />
      )}

      {fix && (
        <StaffManualMarkDialog
          key={`${fix.staff_id}-${fix.date}`}
          branchId={branchId}
          day={fix.date}
          staff={toRegisterRow(fix)}
          onClose={() => setFix(null)}
        />
      )}
    </div>
  );
}

function toRegisterRow(r: ExceptionRow): StaffDayRegisterRow {
  return {
    staff_id: r.staff_id,
    emp_code: r.emp_code,
    name: r.name,
    department: r.department,
    in_time: r.in_time,
    out_time: r.out_time,
    work_minutes: r.work_minutes,
    ot_minutes: 0,
    status: r.day_status,
    missed_signoff: r.flags.includes("INCOMPLETE"),
    entry_type: r.flags.includes("MANUAL_PUNCH") ? "MANUAL" : "BIOMETRIC",
    marked_by: null,
    marked_at: null,
    manual_reason: r.manual_reason,
  };
}

function ExceptionTable({
  tab,
  rows,
  onFix,
}: {
  tab: AttendanceFlag;
  rows: ExceptionRow[];
  onFix?: (r: ExceptionRow) => void;
}) {
  return (
    <div className="overflow-hidden rounded-xl border">
      <Table stickyHeader containerClassName="max-h-[60vh]">
        <TableHeader>
          <TableRow>
            <TableHead>Date</TableHead>
            <TableHead>Staff</TableHead>
            <TableHead className="hidden sm:table-cell">Type</TableHead>
            {tab === "LATE" || tab === "LECTURE_MISSED" ? (
              <TableHead>Judged against</TableHead>
            ) : null}
            <TableHead>IN</TableHead>
            <TableHead className="hidden sm:table-cell">OUT</TableHead>
            {tab === "LATE" && <TableHead className="text-right">Late</TableHead>}
            {tab === "LATE" && <TableHead className="text-right">Fine</TableHead>}
            {(tab === "SHORT_HOURS" || tab === "COMP_OFF") && (
              <TableHead className="text-right">Worked</TableHead>
            )}
            {tab === "SHORT_HOURS" && <TableHead className="text-right">Minimum</TableHead>}
            {tab === "MANUAL_PUNCH" && <TableHead>Reason</TableHead>}
            <TableHead className="hidden lg:table-cell">Other flags</TableHead>
            {onFix && <TableHead className="text-right">Action</TableHead>}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={`${r.staff_id}-${r.date}`}>
              <TableCell className="tabular-nums">{fmtDate(r.date)}</TableCell>
              <TableCell>
                <div className="font-medium">{r.name}</div>
                <div className="text-xs text-muted-foreground">{r.emp_code}</div>
              </TableCell>
              <TableCell className="hidden sm:table-cell">{staffTypeLabel(r.staff_type)}</TableCell>
              {tab === "LATE" || tab === "LECTURE_MISSED" ? (
                <TableCell className="text-sm">
                  {r.reference_kind === "LECTURE" ? "First lecture" : "Shift start"}{" "}
                  <span className="tabular-nums">{r.reference ?? "—"}</span>
                </TableCell>
              ) : null}
              <TableCell className="tabular-nums">{r.in_time ?? "—"}</TableCell>
              <TableCell className="hidden sm:table-cell tabular-nums">{r.out_time ?? "—"}</TableCell>
              {tab === "LATE" && (
                <TableCell className="text-right tabular-nums">{r.late_minutes} min</TableCell>
              )}
              {tab === "LATE" && (
                <TableCell className="text-right tabular-nums">{formatRupees(r.fine)}</TableCell>
              )}
              {(tab === "SHORT_HOURS" || tab === "COMP_OFF") && (
                <TableCell className="text-right tabular-nums">{fmtHm(r.work_minutes)}</TableCell>
              )}
              {tab === "SHORT_HOURS" && (
                <TableCell className="text-right tabular-nums">{fmtHm(r.min_work_minutes)}</TableCell>
              )}
              {tab === "MANUAL_PUNCH" && (
                <TableCell className="text-sm text-muted-foreground">{r.manual_reason ?? "—"}</TableCell>
              )}
              <TableCell className="hidden lg:table-cell">
                <FlagBadges flags={r.flags} hide={[tab]} />
              </TableCell>
              {onFix && (
                <TableCell className="text-right">
                  <Button size="sm" variant="outline" onClick={() => onFix(r)}>
                    Add OUT
                  </Button>
                </TableCell>
              )}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-xl font-semibold tabular-nums">{value}</span>
    </div>
  );
}
