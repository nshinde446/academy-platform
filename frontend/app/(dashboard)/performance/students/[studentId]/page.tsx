"use client";

import { Suspense, use } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ComboChart, LineChart, seriesColor } from "../../_components/charts";
import {
  AbCell,
  BandBadge,
  ChartCard,
  DataWarnings,
  ModeLine,
  PeriodFilter,
  Tile,
  TrendBadge,
  fmtDate,
  marksText,
  pctText,
  shortDate,
} from "../../_components/shared";
import { useStudentProfile } from "../../_hooks/use-performance";
import { usePeriod } from "../../_hooks/use-period";

export default function StudentPerformancePage({ params }: { params: Promise<{ studentId: string }> }) {
  const { studentId } = use(params);
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <StudentPerformance studentId={studentId} />
    </Suspense>
  );
}

function StudentPerformance({ studentId }: { studentId: string }) {
  const { branchId } = useBranchId();
  const { from, to, setPeriod, query } = usePeriod();
  const q = useStudentProfile(branchId, studentId, from, to);
  const d = q.data;

  if (q.isError) {
    const status = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={status === 403 ? "This student is not in a batch assigned to you" : "Could not load this student"}
        onRetry={status === 403 ? undefined : () => q.refetch()}
      />
    );
  }
  if (!d) return <TableSkeleton rows={8} />;

  const labels = d.trend.points.map((p) => shortDate(p.date) || p.name);
  const t = d.tiles;
  const ind = d.attendance_vs_marks.indicator;
  const avm = d.attendance_vs_marks.points;
  const hasClassAtt = avm.some((p) => p.week_class_attendance_pct !== null);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={d.student.name}
        description="Tests count for a student only from when they were in the batch. Average follows the absent mode shown; topper/lowest consider attended students only."
        actions={
          <Button variant="ghost" size="sm" render={<Link href={`/performance/batches/${d.student.batches[0]?.id}?${query}`} />}>
            <ArrowLeft /> {d.student.batches[0]?.name ?? "Back"}
          </Button>
        }
      >
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="text-sm text-muted-foreground">
            {d.student.roll && <span className="mr-3">Roll {d.student.roll}</span>}
            {d.student.batches.map((b) => b.name).join(", ")}
            {d.student.enrollment_date && <span className="ml-3">Joined {fmtDate(d.student.enrollment_date)}</span>}
          </div>
          <PeriodFilter from={from} to={to} onChange={setPeriod} />
        </div>
      </PageHeader>

      <ModeLine policy={d.policy} />
      <DataWarnings warnings={d.warnings} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile label="Tests conducted" value={t.conducted} />
        <Tile label="Attended" value={t.attended} hint={t.attendance_pct !== null ? `${t.attendance_pct}% test attendance` : undefined} />
        <Tile label="Missed" value={t.missed} tone={t.missed ? "bad" : undefined} />
        <Tile
          label={d.policy.absent_mode === "A" ? "Average % (AB = 0)" : "Average % (attended)"}
          value={pctText(t.average_pct)}
          hint={t.normalised ? "Different max marks — each test weighted equally" : undefined}
        />
      </div>

      {t.conducted === 0 ? (
        <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
          No tests in this period. Try a longer period.
        </p>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard
              title="Overall performance trend"
              policy={d.policy}
              footer={
                d.trend.label ? (
                  <span className="inline-flex items-center gap-2">
                    <TrendBadge trend={d.trend.label} /> {d.trend.change_pp !== null && `${d.trend.change_pp > 0 ? "+" : ""}${d.trend.change_pp} pp over the period`}
                  </span>
                ) : (
                  "A trend needs at least 2 attended tests."
                )
              }
            >
              <LineChart
                ariaLabel="Test percentage over time"
                labels={labels}
                series={[{ name: "Test %", values: d.trend.points.map((p) => p.pct) }]}
              />
            </ChartCard>
            <ChartCard
              title="Attendance vs marks"
              policy={d.policy}
              footer={
                ind ? (
                  <span className="inline-flex flex-wrap items-center gap-2">
                    <BandBadge band={ind.attendance_band} /> <TrendBadge trend={ind.marks_trend} /> {ind.message}
                  </span>
                ) : null
              }
            >
              <ComboChart
                ariaLabel="Attendance compared with marks per test"
                labels={avm.map((p) => shortDate(p.date) || p.name)}
                bars={avm.map((p) => (hasClassAtt ? p.week_class_attendance_pct : p.attended ? 100 : 0))}
                line={avm.map((p) => p.pct)}
                barName={hasClassAtt ? "Class attendance that week" : "Test attended"}
                lineName="Marks %"
              />
            </ChartCard>
          </div>

          {d.subjects.length > 0 && (
            <div className="flex flex-col gap-2">
              <h2 className="text-sm font-medium">Subject-wise trend</h2>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {d.subjects.map((s, i) => (
                  <ChartCard
                    key={s.subject}
                    title={`${s.subject} · ${pctText(s.avg_pct)}`}
                    footer={<TrendBadge trend={s.trend} />}
                  >
                    <LineChart
                      ariaLabel={`${s.subject} percentage over time`}
                      height={170}
                      labels={s.points.map((p) => shortDate(p.date) || p.name)}
                      series={[{ name: s.subject, values: s.points.map((p) => p.pct), color: seriesColor(i, s.subject) }]}
                    />
                  </ChartCard>
                ))}
              </div>
              {d.tests_without_subject_marks > 0 && (
                <p className="text-xs text-muted-foreground">
                  {d.tests_without_subject_marks} test(s) have no subject-wise marks and are left out of subject charts.
                </p>
              )}
            </div>
          )}

          {d.missed.length > 0 && (
            <Card className="border-destructive/30 bg-destructive/5">
              <CardContent className="p-4">
                <h3 className="text-sm font-medium text-destructive">Missed tests ({d.missed.length})</h3>
                <ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
                  {d.missed.map((m) => (
                    <li key={m.test_id}>
                      <span className="tabular-nums text-muted-foreground">{fmtDate(m.date)}</span> · {m.name}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}

          <div className="flex flex-col gap-2">
            <h2 className="text-sm font-medium">Test-wise marks</h2>
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Test</TableHead>
                    <TableHead>Date</TableHead>
                    <TableHead className="text-right">Marks</TableHead>
                    <TableHead className="text-right">%</TableHead>
                    <TableHead className="hidden md:table-cell">Subjects</TableHead>
                    <TableHead className="text-right">Batch rank</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Batch avg</TableHead>
                    <TableHead className="hidden text-right lg:table-cell" title="Share of attended batch-mates who scored lower (relative standing — not affected by how hard the paper was)">
                      Percentile
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.tests.map((r) => (
                    <TableRow key={r.test_id}>
                      <TableCell className="font-medium">{r.name}</TableCell>
                      <TableCell className="tabular-nums text-muted-foreground">{fmtDate(r.date)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {r.attended ? `${marksText(r.marks)} / ${marksText(r.max_marks)}` : <AbCell />}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{r.attended ? pctText(r.pct) : <AbCell />}</TableCell>
                      <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                        {r.subjects.length
                          ? r.subjects.map((s) => `${s.subject.slice(0, 4)} ${r.attended ? marksText(s.marks) : "AB"}/${marksText(s.max)}`).join(" · ")
                          : "—"}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {r.batch_rank ? `${r.batch_rank} / ${r.batch_attended}` : <AbCell />}
                      </TableCell>
                      <TableCell className="hidden text-right tabular-nums sm:table-cell">{pctText(r.batch_avg_pct, "—")}</TableCell>
                      <TableCell className="hidden text-right tabular-nums lg:table-cell">
                        {r.percentile !== null ? `${Math.round(r.percentile)}` : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
