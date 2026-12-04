"use client";

import { Suspense, useMemo, useState } from "react";
import Link from "next/link";
import { Building2, ListOrdered, MessagesSquare, Search, Settings2, Trophy, UserRound, Users } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { useDebounce } from "@/hooks/use-debounce";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { usePerfBatches, usePerfMe, useStudentSearch } from "./_hooks/use-performance";
import { usePeriod } from "./_hooks/use-period";

export default function PerformanceHomePage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <PerformanceHome />
    </Suspense>
  );
}

function PerformanceHome() {
  const { branchId } = useBranchId();
  const { query } = usePeriod();
  const me = usePerfMe(branchId);
  const batches = usePerfBatches(branchId);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("");
  const dq = useDebounce(q, 250);
  const hits = useStudentSearch(branchId, dq);
  const isAdmin = !!me.data?.is_admin;

  const rows = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (batches.data ?? []).filter((b) => !f || b.batch_name.toLowerCase().includes(f));
  }, [batches.data, filter]);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Performance"
        description="How each student, batch and the whole academy perform over time, from uploaded test results. Absent tests show as AB and follow the absent mode (A = counted as 0, B = excluded). Teachers see only their assigned batches."
        actions={
          <>
            <Button variant="secondary" size="sm" render={<Link href="/performance/compiled" />}>
              <ListOrdered /> Compiled rank lists
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/performance/ptm" />}>
              <MessagesSquare /> PTM reports
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/performance/matrix" />}>
              <Trophy /> MATRIX
            </Button>
            {isAdmin && (
              <Button variant="secondary" size="sm" render={<Link href="/performance/settings" />}>
                <Settings2 /> Rules
              </Button>
            )}
          </>
        }
      />

      <div className={`grid gap-4 ${isAdmin ? "md:grid-cols-3" : "md:grid-cols-2"}`}>
        <Card>
          <CardContent className="flex flex-col gap-3 p-4">
            <div className="flex items-center gap-2 font-medium">
              <UserRound className="size-4 text-primary" /> Student
            </div>
            <p className="text-xs text-muted-foreground">Profile, test-wise marks, trends, attendance vs marks.</p>
            <div className="relative">
              <Search className="absolute left-2 top-2 size-4 text-muted-foreground" />
              <Input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Search name or roll no."
                className="h-8 pl-8"
                aria-label="Search students"
              />
            </div>
            {dq.trim().length >= 2 && (
              <div className="max-h-56 overflow-auto rounded-md border">
                {hits.isLoading ? (
                  <p className="p-2 text-xs text-muted-foreground">Searching…</p>
                ) : (hits.data ?? []).length === 0 ? (
                  <p className="p-2 text-xs text-muted-foreground">No students found in your batches.</p>
                ) : (
                  (hits.data ?? []).map((h) => (
                    <Link
                      key={`${h.student_id}-${h.batch_id}`}
                      href={`/performance/students/${h.student_id}?${query}`}
                      className="flex items-center justify-between gap-2 px-2 py-1.5 text-sm hover:bg-muted"
                    >
                      <span className="truncate">
                        {h.name}
                        {h.roll && <span className="ml-1 text-xs text-muted-foreground">{h.roll}</span>}
                      </span>
                      <span className="shrink-0 text-xs text-muted-foreground">{h.batch_name}</span>
                    </Link>
                  ))
                )}
              </div>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex flex-col gap-2 p-4">
            <div className="flex items-center gap-2 font-medium">
              <Users className="size-4 text-primary" /> Batch
            </div>
            <p className="text-xs text-muted-foreground">
              Average, topper and lowest per test, subject strengths, marks distribution and every student&apos;s
              trend. Pick a batch below.
            </p>
          </CardContent>
        </Card>
        {isAdmin && (
          <Card>
            <CardContent className="flex flex-col gap-2 p-4">
              <div className="flex items-center gap-2 font-medium">
                <Building2 className="size-4 text-primary" /> Academy
              </div>
              <p className="text-xs text-muted-foreground">Subject-wise comparison across batches and the monthly trend.</p>
              <div>
                <Button size="sm" variant="secondary" render={<Link href={`/performance/academy?${query}`} />}>
                  Open academy view
                </Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium">Batches</h2>
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter batches"
            className="h-8 w-full sm:w-56"
            aria-label="Filter batches"
          />
        </div>
        {batches.isError ? (
          <ErrorState title="Could not load batches" onRetry={() => batches.refetch()} />
        ) : batches.isLoading ? (
          <TableSkeleton rows={6} />
        ) : rows.length === 0 ? (
          <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
            {isAdmin ? "No batches found." : "No batches are assigned to you yet. Ask an admin to assign your batches."}
          </p>
        ) : (
          <div className="rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Batch</TableHead>
                  <TableHead className="text-right">Students</TableHead>
                  <TableHead className="text-right">Tests (all time)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((b) => (
                  <TableRow key={b.batch_id}>
                    <TableCell>
                      <Link href={`/performance/batches/${b.batch_id}?${query}`} className="font-medium hover:underline">
                        {b.batch_name}
                      </Link>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{b.students}</TableCell>
                    <TableCell className="text-right tabular-nums">{b.tests}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </div>
    </div>
  );
}
