"use client";

import { Suspense, use, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { BarChart, LineChart } from "../../_components/charts";
import {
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
import { useBatchAnalysis } from "../../_hooks/use-performance";
import { usePeriod } from "../../_hooks/use-period";

export default function BatchPerformancePage({ params }: { params: Promise<{ batchId: string }> }) {
  const { batchId } = use(params);
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <BatchPerformance batchId={batchId} />
    </Suspense>
  );
}

function BatchPerformance({ batchId }: { batchId: string }) {
  const { branchId } = useBranchId();
  const { from, to, setPeriod, query } = usePeriod();
  const q = useBatchAnalysis(branchId, batchId, from, to);
  const d = q.data;
  const [filter, setFilter] = useState("");
  const students = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (d?.students ?? []).filter(
      (s) => !f || s.name.toLowerCase().includes(f) || (s.roll ?? "").toLowerCase().includes(f),
    );
  }, [d, filter]);

  if (q.isError) {
    const status = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={status === 403 ? "This batch is not assigned to you" : "Could not load this batch"}
        onRetry={status === 403 ? undefined : () => q.refetch()}
      />
    );
  }
  if (!d) return <TableSkeleton rows={8} />;
  const k = d.kpis;

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={d.batch.name}
        description="Batch averages follow the absent mode (A: absentees count as 0, B: excluded). Topper and lowest are always taken from students who attended."
        actions={
          <Button variant="ghost" size="sm" render={<Link href={`/performance?${query}`} />}>
            <ArrowLeft /> Performance
          </Button>
        }
      >
        <PeriodFilter from={from} to={to} onChange={setPeriod} />
      </PageHeader>

      <ModeLine policy={d.policy} />
      <DataWarnings warnings={d.warnings} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Tile label="Students" value={k.students} />
        <Tile label="Tests" value={k.tests} />
        <Tile label="Batch average" value={pctText(k.avg_pct)} />
        <Tile label="Test attendance" value={pctText(k.attendance_pct)} />
        <Tile
          label="Topper / lowest"
          value={<span className="text-base">{k.topper ? `${pctText(k.topper.pct)}` : "N/A"}</span>}
          hint={k.topper ? `${k.topper.name} · lowest ${k.lowest?.name} ${pctText(k.lowest?.pct)}` : undefined}
        />
      </div>

      {k.tests === 0 ? (
        <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
          No tests with results in this period.
        </p>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Batch performance trend" policy={d.policy} footer="Average, topper and lowest % per test (hover a point for details).">
              <LineChart
                ariaLabel="Batch average percentage per test"
                labels={d.tests.map((t) => shortDate(t.date) || t.name)}
                series={[
                  { name: "Batch average", values: d.tests.map((t) => t.avg_pct) },
                  { name: "Topper", values: d.tests.map((t) => t.topper?.pct ?? null) },
                  { name: "Lowest", values: d.tests.map((t) => t.lowest?.pct ?? null) },
                ]}
                showAb={false}
              />
            </ChartCard>
            <ChartCard title="Marks distribution (students by average %)" policy={d.policy}>
              <BarChart
                ariaLabel="Number of students in each marks band"
                categories={d.distribution.map((b) => `${b.band}%`)}
                groups={[{ name: "Students", values: d.distribution.map((b) => b.count) }]}
                valueSuffix=" students"
              />
            </ChartCard>
          </div>

          {d.subjects.length > 0 && (
            <ChartCard
              title="Subject-wise analysis"
              policy={d.policy}
              footer={
                <>
                  {d.strongest_subject && <>Strongest: <b>{d.strongest_subject}</b>. </>}
                  {d.weakest_subject && <>Weakest: <b>{d.weakest_subject}</b>. </>}
                  {d.tests_without_subject_marks > 0 && `${d.tests_without_subject_marks} test(s) without subject-wise marks are skipped.`}
                </>
              }
            >
              <div className="grid gap-4 lg:grid-cols-2">
                <BarChart
                  ariaLabel="Average percentage per subject"
                  categories={d.subjects.map((s) => s.subject)}
                  groups={[{ name: "Average %", values: d.subjects.map((s) => s.avg_pct) }]}
                  yMax={100}
                />
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Subject</TableHead>
                        <TableHead className="text-right">Avg</TableHead>
                        <TableHead>Highest</TableHead>
                        <TableHead>Lowest</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.subjects.map((s) => (
                        <TableRow key={s.subject}>
                          <TableCell className="font-medium">{s.subject}</TableCell>
                          <TableCell className="text-right tabular-nums">{pctText(s.avg_pct)}</TableCell>
                          <TableCell className="text-xs">{s.highest ? `${s.highest.name} ${pctText(s.highest.pct)}` : "—"}</TableCell>
                          <TableCell className="text-xs">{s.lowest ? `${s.lowest.name} ${pctText(s.lowest.pct)}` : "—"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            </ChartCard>
          )}

          <div className="flex flex-col gap-2">
            <h2 className="text-sm font-medium">Per test</h2>
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Test</TableHead>
                    <TableHead>Date</TableHead>
                    <TableHead className="text-right">Average</TableHead>
                    <TableHead className="text-right">Attendance</TableHead>
                    <TableHead className="hidden md:table-cell">Topper</TableHead>
                    <TableHead className="hidden md:table-cell">Lowest</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.tests.map((t) => (
                    <TableRow key={t.test_id}>
                      <TableCell className="font-medium">{t.name}</TableCell>
                      <TableCell className="tabular-nums text-muted-foreground">{fmtDate(t.date)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pctText(t.avg_pct)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {t.attended}/{t.conducted} <span className="text-muted-foreground">({pctText(t.attendance_pct, "—")})</span>
                      </TableCell>
                      <TableCell className="hidden text-xs md:table-cell">
                        {t.topper ? `${t.topper.name} · ${marksText(t.topper.marks)}/${marksText(t.max_marks)}` : "—"}
                      </TableCell>
                      <TableCell className="hidden text-xs md:table-cell">
                        {t.lowest ? `${t.lowest.name} · ${marksText(t.lowest.marks)}/${marksText(t.max_marks)}` : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        </>
      )}

      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium">Students ({d.students.length})</h2>
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter name or roll"
            className="h-8 w-full sm:w-56"
            aria-label="Filter students"
          />
        </div>
        <div className="overflow-x-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Student</TableHead>
                <TableHead className="text-right">Average</TableHead>
                <TableHead className="text-right">Attended</TableHead>
                <TableHead className="hidden sm:table-cell">Attendance</TableHead>
                <TableHead className="hidden text-right md:table-cell">Latest</TableHead>
                <TableHead>Trend</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {students.map((s) => (
                <TableRow key={s.student_id}>
                  <TableCell>
                    <Link href={`/performance/students/${s.student_id}?${query}`} className="font-medium hover:underline">
                      {s.name}
                    </Link>
                    {s.roll && <span className="ml-1 text-xs text-muted-foreground">{s.roll}</span>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{s.attended ? pctText(s.avg_pct) : "N/A"}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {s.attended}/{s.conducted}
                  </TableCell>
                  <TableCell className="hidden sm:table-cell">
                    <BandBadge band={s.attendance_band} />
                  </TableCell>
                  <TableCell className="hidden text-right tabular-nums md:table-cell">
                    {s.conducted ? (s.latest_pct === null ? <span className="italic text-muted-foreground">AB</span> : pctText(s.latest_pct)) : "—"}
                  </TableCell>
                  <TableCell>
                    <TrendBadge trend={s.trend} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </div>
    </div>
  );
}
