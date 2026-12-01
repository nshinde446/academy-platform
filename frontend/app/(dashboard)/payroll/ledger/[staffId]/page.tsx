"use client";

import { use, useState } from "react";
import Link from "next/link";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorState } from "@/components/ui/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import {
  downloadPayroll,
  useLedger,
  useStaffMonth,
  type CalendarDay,
  type LedgerRow,
  type StaffMonthHistory,
} from "@/hooks/use-payroll";
import { LIFECYCLE_LABEL, MONTHS, StatusBadge, num, signed } from "../../_components/payroll-ui";

function fmtWhen(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString();
}

const DAY_STYLE: Record<CalendarDay["kind"], { cls: string; label: string }> = {
  present: { cls: "bg-[color-mix(in_oklch,var(--success)_22%,white)] text-[var(--success)]", label: "Present" },
  late: { cls: "bg-[color-mix(in_oklch,var(--warning)_25%,white)] text-[oklch(0.42_0.13_75)]", label: "Late" },
  half: { cls: "bg-[color-mix(in_oklch,var(--warning)_15%,white)] text-[oklch(0.42_0.13_75)]", label: "Half day" },
  holiday: { cls: "bg-primary/10 text-primary", label: "Paid holiday" },
  weekly_off: { cls: "bg-muted text-muted-foreground", label: "Weekly off" },
  absent: { cls: "bg-destructive/10 text-destructive", label: "Absent" },
  none: { cls: "border border-dashed text-muted-foreground", label: "No record" },
};

function AttendanceCalendar({ days }: { days: CalendarDay[] }) {
  if (!days.length) return null;
  // Monday-first grid; pad the first week.
  const first = new Date(`${days[0].date}T00:00:00`);
  const pad = (first.getDay() + 6) % 7;
  return (
    <div className="flex flex-col gap-2">
      <div className="grid grid-cols-7 gap-1 text-center text-[11px] text-muted-foreground">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d}>{d}</span>)}
      </div>
      <ol className="grid grid-cols-7 gap-1" aria-label="Attendance calendar">
        {Array.from({ length: pad }).map((_, i) => <li key={`pad-${i}`} aria-hidden />)}
        {days.map((d) => {
          const st = DAY_STYLE[d.kind];
          const day = Number(d.date.slice(8, 10));
          const title = `${d.date}: ${st.label}${d.note ? ` (${d.note})` : ""}`;
          return (
            <li
              key={d.date}
              title={title}
              aria-label={title}
              className={`flex h-9 items-center justify-center rounded-md text-xs font-medium ${st.cls}`}
            >
              {day}
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap gap-2 text-[11px]">
        {(Object.keys(DAY_STYLE) as CalendarDay["kind"][]).map((k) => (
          <span key={k} className="flex items-center gap-1">
            <span className={`inline-block size-3 rounded-sm ${DAY_STYLE[k].cls}`} />
            {DAY_STYLE[k].label}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Banked days at the end of each finalised month, as bars around a zero line. */
function BalanceChart({ months }: { months: StaffMonthHistory[] }) {
  if (months.length === 0) {
    return <p className="text-sm text-muted-foreground">No finalised months yet.</p>;
  }
  const max = Math.max(1, ...months.map((m) => Math.abs(m.balance_out)));
  const W = 28;
  const H = 120;
  const mid = H / 2;
  return (
    <figure className="flex flex-col gap-1">
      <svg
        role="img"
        aria-label="Banked days at the end of each month"
        viewBox={`0 0 ${months.length * W} ${H + 18}`}
        className="h-40 w-full max-w-xl"
        preserveAspectRatio="xMinYMid meet"
      >
        <line x1={0} x2={months.length * W} y1={mid} y2={mid} stroke="currentColor" strokeOpacity={0.25} />
        {months.map((m, i) => {
          const h = (Math.abs(m.balance_out) / max) * (mid - 10);
          const neg = m.balance_out < 0;
          return (
            <g key={`${m.year}-${m.month}`}>
              <title>{`${m.label}: ${num(m.balance_out)} banked days`}</title>
              <rect
                x={i * W + 5}
                y={neg ? mid : mid - h}
                width={W - 10}
                height={Math.max(h, 1)}
                rx={2}
                fill={neg ? "var(--destructive)" : "var(--success)"}
              />
              <text x={i * W + W / 2} y={neg ? mid + h + 10 : mid - h - 3} fontSize={9} textAnchor="middle" fill="currentColor">
                {num(m.balance_out)}
              </text>
              <text x={i * W + W / 2} y={H + 14} fontSize={9} textAnchor="middle" fill="currentColor" opacity={0.6}>
                {MONTHS[m.month - 1].slice(0, 3)}
              </text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

export default function StaffPayrollPage({
  params,
  searchParams,
}: {
  params: Promise<{ staffId: string }>;
  searchParams: Promise<{ year?: string; month?: string }>;
}) {
  const { staffId } = use(params);
  const sp = use(searchParams);
  const { branchId } = useBranchId();
  const now = new Date();
  const [year, setYear] = useState(Number(sp.year) || now.getFullYear());
  const [month, setMonth] = useState(Number(sp.month) || now.getMonth() + 1);
  const [busy, setBusy] = useState(false);

  const ledger = useLedger(branchId, staffId);
  const detail = useStaffMonth(branchId, staffId, year, month);
  const data = ledger.data;
  const d = detail.data;
  const years = Array.from({ length: 6 }, (_, i) => now.getFullYear() - i);

  async function download(path: string, extra: Record<string, string>) {
    if (!branchId) return;
    setBusy(true);
    try {
      await downloadPayroll(path, { branch_id: branchId, ...extra });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={data ? data.name : "Staff payroll"}
        description="This person's month in plain words, their attendance calendar, banked days over time and every change to them. Download a payslip-style statement to hand over."
        actions={
          <>
            <Button variant="outline" render={<Link href="/payroll" />}>
              Back to report
            </Button>
            <Button
              disabled={busy || !d}
              onClick={() =>
                download(`/api/v1/payroll/staff/${staffId}/payslip`, {
                  year: String(year), month: String(month),
                })
              }
            >
              Payslip PDF
            </Button>
          </>
        }
      >
        {data && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono text-xs text-muted-foreground">{data.emp_code}</span>
            <Badge variant={data.current_balance < 0 ? "destructive" : "default"}>
              Banked days now: {num(data.current_balance)}
            </Badge>
          </div>
        )}
      </PageHeader>

      <section className="flex flex-col gap-3 rounded-md border p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-auto text-sm font-semibold">Month</h2>
          <select
            aria-label="Month"
            className="h-9 rounded-md border bg-background px-2 text-sm"
            value={month}
            onChange={(e) => setMonth(Number(e.target.value))}
          >
            {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
          </select>
          <select
            aria-label="Year"
            className="h-9 rounded-md border bg-background px-2 text-sm"
            value={year}
            onChange={(e) => setYear(Number(e.target.value))}
          >
            {years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
        </div>
        {detail.isLoading ? (
          <Skeleton className="h-40 w-full" />
        ) : detail.isError || !d ? (
          <ErrorState onRetry={() => detail.refetch()} />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge tone={d.row.status_tone} label={d.row.status_label} />
                <Badge variant="outline">
                  {d.practice ? "Practice" : (LIFECYCLE_LABEL[d.lifecycle] ?? d.lifecycle)}
                </Badge>
              </div>
              <ol className="list-inside list-decimal text-sm" aria-label="How this month was worked out">
                {d.row.explanation.map((line) => <li key={line}>{line}</li>)}
              </ol>
            </div>
            <AttendanceCalendar days={d.days} />
          </div>
        )}
      </section>

      <section className="flex flex-col gap-3 rounded-md border p-4">
        <h2 className="text-sm font-semibold">Banked days over time</h2>
        {data && <BalanceChart months={data.months ?? []} />}
        {(data?.months ?? []).length > 0 && (
          <ul className="flex flex-col divide-y text-sm">
            {[...(data?.months ?? [])].reverse().map((m) => (
              <li key={`${m.year}-${m.month}`} className="flex flex-wrap items-center gap-2 py-1.5">
                <span className="w-32 font-medium">{m.label}</span>
                <span className="text-muted-foreground">{m.summary}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-auto text-sm font-semibold">Every change to banked days</h2>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !data?.rows.length}
            onClick={() => download(`/api/v1/payroll/staff/${staffId}/ledger/export`, { fmt: "xlsx" })}
          >
            Excel
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !data?.rows.length}
            onClick={() => download(`/api/v1/payroll/staff/${staffId}/ledger/export`, { fmt: "pdf" })}
          >
            PDF
          </Button>
        </div>
        {ledger.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : ledger.isError ? (
          <ErrorState onRetry={() => ledger.refetch()} />
        ) : !data || data.rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No changes yet.</p>
        ) : (
          <Table containerClassName="rounded-md border">
            <TableHeader>
              <TableRow>
                <TableHead>Month</TableHead>
                <TableHead>What happened</TableHead>
                <TableHead className="text-right">Days</TableHead>
                <TableHead className="text-right">Banked days</TableHead>
                <TableHead>By</TableHead>
                <TableHead>When</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((r: LedgerRow) => (
                <TableRow key={r.seq}>
                  <TableCell>{MONTHS[r.month - 1].slice(0, 3)} {r.year}</TableCell>
                  <TableCell>{(r.description ?? r.entry_type).split(" (")[0]}</TableCell>
                  <TableCell className="text-right">{signed(r.days)}</TableCell>
                  <TableCell
                    className={`text-right font-medium ${r.running_balance < 0 ? "text-destructive" : ""}`}
                  >
                    {num(r.running_balance)}
                  </TableCell>
                  <TableCell className="text-muted-foreground">{r.created_by ?? "—"}</TableCell>
                  <TableCell className="text-muted-foreground">{fmtWhen(r.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </div>
  );
}
