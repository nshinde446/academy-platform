"use client";

import { Suspense } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { BarChart, LineChart, seriesColor } from "../_components/charts";
import { ChartCard, DataWarnings, ModeLine, PeriodFilter, pctText } from "../_components/shared";
import { useAcademyAnalysis } from "../_hooks/use-performance";
import { usePeriod } from "../_hooks/use-period";

export default function AcademyPerformancePage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <AcademyPerformance />
    </Suspense>
  );
}

function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
}

function AcademyPerformance() {
  const { branchId } = useBranchId();
  const { from, to, setPeriod, query } = usePeriod();
  const q = useAcademyAnalysis(branchId, from, to);
  const d = q.data;

  if (q.isError) {
    const status = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={status === 403 ? "The academy view is for admins only" : "Could not load the academy view"}
        onRetry={status === 403 ? undefined : () => q.refetch()}
      />
    );
  }
  if (!d) return <TableSkeleton rows={8} />;
  const withSubjects = d.batches.filter((b) => Object.keys(b.subjects).length > 0);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Academy performance"
        description="Every batch side by side. Uses the academy-wide absent mode so batches are compared on the same rule."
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

      {d.batches.length === 0 ? (
        <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
          No batch has test results in this period.
        </p>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Academy average by month" policy={d.policy}>
              <LineChart
                ariaLabel="Academy average percentage by month"
                labels={d.monthly.map((m) => monthLabel(m.month))}
                series={[{ name: "Academy average", values: d.monthly.map((m) => m.avg_pct) }]}
                showAb={false}
              />
            </ChartCard>
            <ChartCard title="Subject-wise average (all batches)" policy={d.policy}>
              <BarChart
                ariaLabel="Average percentage per subject across the academy"
                categories={d.subjects}
                groups={[{ name: "Average %", values: d.subjects.map((s) => d.overall_subjects[s] ?? null) }]}
                yMax={100}
              />
            </ChartCard>
          </div>

          {withSubjects.length > 0 && d.subjects.length > 0 && (
            <ChartCard title="Subject-wise average per batch" policy={d.policy}>
              <BarChart
                ariaLabel="Average percentage per subject for each batch"
                height={260}
                categories={withSubjects.map((b) => b.batch_name)}
                groups={d.subjects.map((s, i) => ({
                  name: s,
                  color: seriesColor(i, s),
                  values: withSubjects.map((b) => b.subjects[s] ?? null),
                }))}
                yMax={100}
              />
            </ChartCard>
          )}

          <div className="flex flex-col gap-2">
            <h2 className="text-sm font-medium">Batch comparison</h2>
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Batch</TableHead>
                    <TableHead className="text-right">Students</TableHead>
                    <TableHead className="text-right">Tests</TableHead>
                    <TableHead className="text-right">Average</TableHead>
                    <TableHead className="text-right">Attendance</TableHead>
                    <TableHead className="text-right">Top score</TableHead>
                    {d.subjects.map((s) => (
                      <TableHead key={s} className="hidden text-right lg:table-cell">
                        {s}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.batches.map((b) => (
                    <TableRow key={b.batch_id}>
                      <TableCell>
                        <Link href={`/performance/batches/${b.batch_id}?${query}`} className="font-medium hover:underline">
                          {b.batch_name}
                        </Link>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{b.students}</TableCell>
                      <TableCell className="text-right tabular-nums">{b.tests}</TableCell>
                      <TableCell className="text-right tabular-nums">{pctText(b.avg_pct)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pctText(b.attendance_pct)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pctText(b.topper_pct, "—")}</TableCell>
                      {d.subjects.map((s) => (
                        <TableCell key={s} className="hidden text-right tabular-nums lg:table-cell">
                          {pctText(b.subjects[s], "—")}
                        </TableCell>
                      ))}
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
