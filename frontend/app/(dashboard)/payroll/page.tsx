"use client";

import { Fragment, useState } from "react";
import Link from "next/link";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { InfoHint } from "@/components/ui/info-hint";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorState } from "@/components/ui/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import {
  downloadPayroll,
  usePayrollDepartments,
  usePayrollReport,
  type ReportRow,
} from "@/hooks/use-payroll";
import {
  Glossary,
  LIFECYCLE_LABEL,
  LIFECYCLE_VARIANT,
  MONTHS,
  StatusBadge,
  TERMS,
  num,
  signed,
} from "./_components/payroll-ui";

const PENDING_HINT = "Worked out when the month is finalised.";

/** "2026-12-06" → "6 Dec". */
function fmtShort(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** A banked-days cell: red when negative (days owed). */
function banked(v: number, { sign = false }: { sign?: boolean } = {}) {
  const text = sign ? signed(v) : num(v);
  return v < 0 ? <span className="font-semibold text-destructive">{text}</span> : text;
}

function Head({ children, hint, right = true }: { children: string; hint?: string; right?: boolean }) {
  return (
    <TableHead className={right ? "text-right" : undefined} title={hint}>
      {children}
    </TableHead>
  );
}

export default function PayrollReportPage() {
  const { branchId } = useBranchId();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [departmentId, setDepartmentId] = useState("");
  const [attentionOnly, setAttentionOnly] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const depts = usePayrollDepartments(branchId).data ?? [];
  const report = usePayrollReport(branchId, year, month, departmentId || undefined);

  async function exportAs(fmt: "pdf" | "xlsx") {
    if (!branchId) return;
    setBusy(true);
    try {
      await downloadPayroll("/api/v1/payroll/report/export", {
        branch_id: branchId,
        year: String(year),
        month: String(month),
        fmt,
        ...(departmentId ? { department_id: departmentId } : {}),
      });
    } finally {
      setBusy(false);
    }
  }

  const data = report.data;
  const rows = (data?.rows ?? []).filter(
    (r) => !attentionOnly || r.status_tone === "warn" || r.status_tone === "danger",
  );
  const attention = data?.totals.needs_attention ?? 0;
  const years = Array.from({ length: 6 }, (_, i) => now.getFullYear() - i);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Payroll Report"
        description="Each staff member's month in plain words: complete, extra days banked, or short. Click a row to see exactly how it was worked out. A draft month is a live preview; the figures freeze once it is finalised."
        actions={
          <>
            <Button variant="outline" render={<Link href="/payroll/setup" />}>
              Month Setup
            </Button>
            <Button variant="outline" render={<Link href="/payroll/opening-balances" />}>
              Starting Banked Days
            </Button>
            <Button variant="outline" disabled={busy || !data?.rows.length} onClick={() => exportAs("xlsx")}>
              Excel
            </Button>
            <Button variant="outline" disabled={busy || !data?.rows.length} onClick={() => exportAs("pdf")}>
              PDF
            </Button>
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Month"
            className="h-9 rounded-md border bg-background px-2 text-sm"
            value={month}
            onChange={(e) => setMonth(Number(e.target.value))}
          >
            {MONTHS.map((m, i) => (
              <option key={m} value={i + 1}>{m}</option>
            ))}
          </select>
          <select
            aria-label="Year"
            className="h-9 rounded-md border bg-background px-2 text-sm"
            value={year}
            onChange={(e) => setYear(Number(e.target.value))}
          >
            {years.map((y) => (
              <option key={y} value={y}>{y}</option>
            ))}
          </select>
          <select
            aria-label="Department"
            className="h-9 rounded-md border bg-background px-2 text-sm"
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
          >
            <option value="">All departments</option>
            {depts.map((d) => (
              <option key={d.id} value={d.id}>{d.name}</option>
            ))}
          </select>
          {data && (
            <Badge variant={data.practice ? "warning" : (LIFECYCLE_VARIANT[data.lifecycle] ?? "outline")}>
              {data.practice ? "Practice" : (LIFECYCLE_LABEL[data.lifecycle] ?? data.lifecycle)}
            </Badge>
          )}
          {data && data.rows.length > 0 && (
            <Button
              size="sm"
              variant={attentionOnly ? "default" : "outline"}
              aria-pressed={attentionOnly}
              onClick={() => setAttentionOnly((v) => !v)}
            >
              Needs attention ({attention})
            </Button>
          )}
          <InfoHint label="What do these words mean?" text={<Glossary />} />
        </div>
      </PageHeader>

      {data?.in_progress && !data.practice && data.rows.length > 0 && (
        <p className="rounded-md border bg-muted/40 px-3 py-2 text-sm" role="status">
          {MONTHS[month - 1]} is still running. Statuses compare each person&apos;s days with
          the working days so far{data.as_of ? ` (up to ${fmtShort(data.as_of)})` : ""}.
          Banked days change only when the month is finalised.
        </p>
      )}

      {data?.practice && (
        <p className="rounded-md border border-dashed bg-muted/40 px-3 py-2 text-sm" role="status">
          This month is before payroll go-live ({data.payroll_start}). It is a practice
          run: you can preview it, but it can&apos;t be finalised and never affects banked days.
        </p>
      )}

      {report.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-9 w-full" />
          ))}
        </div>
      ) : report.isError ? (
        <ErrorState onRetry={() => report.refetch()} />
      ) : !data || data.rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {data?.lifecycle === "NOT_SET"
            ? "This month has not been set up yet. Open Month Setup to set the required days."
            : "No staff for this selection."}
        </p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nobody needs attention this month.</p>
      ) : (
        <Table containerClassName="rounded-md border">
          <TableHeader>
            <TableRow>
              <Head right={false}>Code</Head>
              <Head right={false}>Name</Head>
              <Head right={false}>Status</Head>
              <Head hint={TERMS.required}>Required</Head>
              <Head hint={TERMS.worked}>Worked</Head>
              <Head hint={TERMS.paid}>Paid holidays</Head>
              <Head hint={TERMS.bankedStart}>Banked (start)</Head>
              <Head hint={TERMS.change}>Change</Head>
              <Head hint={TERMS.bankedEnd}>Banked (end)</Head>
              <Head hint={TERMS.unpaid}>Unpaid</Head>
              <Head hint={TERMS.lateFine}>Late fine</Head>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r: ReportRow) => {
              const expanded = open === r.staff_id;
              return (
                <Fragment key={r.staff_id}>
                  <TableRow
                    className="cursor-pointer"
                    onClick={() => setOpen(expanded ? null : r.staff_id)}
                    aria-expanded={expanded}
                  >
                    <TableCell className="font-mono text-xs">{r.emp_code}</TableCell>
                    <TableCell>
                      <Link
                        href={`/payroll/ledger/${r.staff_id}?year=${year}&month=${month}`}
                        className="text-foreground underline-offset-2 hover:underline"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {r.name}
                      </Link>
                      <div className="text-xs text-muted-foreground">
                        {r.department}
                        {r.staff_type ? ` · ${r.staff_type === "TEACHING" ? "Teaching" : "Non-teaching"}` : ""}
                      </div>
                    </TableCell>
                    <TableCell>
                      <StatusBadge tone={r.status_tone} label={r.status_label} />
                    </TableCell>
                    <TableCell className="text-right">{num(r.effective_required || r.required_days)}</TableCell>
                    <TableCell className="text-right">
                      {num(r.present_days)}
                      {r.half_days > 0 && (
                        <span className="ml-1 text-xs text-muted-foreground">({r.half_days}½)</span>
                      )}
                      {(r.comp_off_days ?? 0) > 0 && (
                        <span
                          className="block text-[11px] text-muted-foreground"
                          title="Days worked on a weekly off or holiday — counted as worked, so they bank as extra days."
                        >
                          incl. {num(r.comp_off_days ?? 0)} comp-off
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="text-right">{num(r.paid_leave_days)}</TableCell>
                    <TableCell className="text-right">{banked(r.balance_in)}</TableCell>
                    <TableCell className="text-right" title={r.in_progress ? PENDING_HINT : undefined}>
                      {r.in_progress ? "—" : banked(r.balance_change, { sign: true })}
                    </TableCell>
                    <TableCell className="text-right" title={r.in_progress ? PENDING_HINT : undefined}>
                      {r.in_progress ? "—" : banked(r.balance_out)}
                    </TableCell>
                    <TableCell className="text-right">
                      {r.uncovered_days > 0 ? (
                        <span className="font-medium text-destructive">{num(r.uncovered_days)}</span>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      {r.late_fine_total > 0 ? `₹${num(r.late_fine_total)}` : "—"}
                      {(r.late_days ?? 0) > 0 && (
                        <span className="block text-[11px] text-muted-foreground">
                          {r.late_days} late day{r.late_days === 1 ? "" : "s"}
                        </span>
                      )}
                    </TableCell>
                  </TableRow>
                  {expanded && (
                    <TableRow className="bg-muted/30 hover:bg-muted/30">
                      <TableCell colSpan={11}>
                        <div className="flex flex-col gap-2 py-1">
                          <p className="text-xs font-semibold">How this was worked out</p>
                          <ol className="list-inside list-decimal text-sm" aria-label={`Explanation for ${r.name}`}>
                            {r.explanation.map((line) => (
                              <li key={line}>{line}</li>
                            ))}
                          </ol>
                          <div>
                            <Button
                              size="sm"
                              variant="outline"
                              render={<Link href={`/payroll/ledger/${r.staff_id}?year=${year}&month=${month}`} />}
                            >
                              Open staff page
                            </Button>
                          </div>
                        </div>
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              );
            })}
            <TableRow className="border-t-2 font-medium">
              <TableCell colSpan={4}>Totals · {data.totals.staff_count} staff</TableCell>
              <TableCell className="text-right">{num(data.totals.present_days)}</TableCell>
              <TableCell colSpan={4} />
              <TableCell className="text-right">{num(data.totals.uncovered_days)}</TableCell>
              <TableCell className="text-right">₹{num(data.totals.late_fine_total)}</TableCell>
            </TableRow>
          </TableBody>
        </Table>
      )}
    </div>
  );
}
