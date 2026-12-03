"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Plus } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/error-state";
import { Input } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fmtDate } from "../_components/shared";
import { useCompiledLists } from "../_hooks/use-performance";

export default function CompiledListsPage() {
  const { branchId } = useBranchId();
  const q = useCompiledLists(branchId);
  const [filter, setFilter] = useState("");
  const rows = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (q.data ?? []).filter((r) => !f || r.name.toLowerCase().includes(f) || r.batch_name.toLowerCase().includes(f));
  }, [q.data, filter]);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Compiled rank lists"
        description="Rank a batch across several tests (for example all tests of a month). Saved lists keep a snapshot of the result and the absent mode used, and warn you if marks change later."
        actions={
          <>
            <Button variant="ghost" size="sm" render={<Link href="/performance" />}>
              <ArrowLeft /> Performance
            </Button>
            <Button size="sm" render={<Link href="/performance/compiled/new" />}>
              <Plus /> New list
            </Button>
          </>
        }
      />
      <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by name or batch" className="h-8 w-full sm:w-64" aria-label="Filter lists" />
      {q.isError ? (
        <ErrorState title="Could not load saved lists" onRetry={() => q.refetch()} />
      ) : q.isLoading ? (
        <TableSkeleton rows={5} />
      ) : rows.length === 0 ? (
        <div className="rounded-md border border-dashed p-8 text-center text-sm text-muted-foreground">
          No saved lists yet.{" "}
          <Link href="/performance/compiled/new" className="text-primary underline underline-offset-2">
            Create the first one
          </Link>
          .
        </div>
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Batch</TableHead>
                <TableHead className="text-right">Tests</TableHead>
                <TableHead>Mode</TableHead>
                <TableHead className="hidden md:table-cell">Period</TableHead>
                <TableHead className="hidden sm:table-cell">Created by</TableHead>
                <TableHead className="hidden lg:table-cell">Date</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <Link href={`/performance/compiled/${r.id}`} className="font-medium hover:underline">
                      {r.name}
                    </Link>
                  </TableCell>
                  <TableCell>{r.batch_name}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.tests}</TableCell>
                  <TableCell>
                    <Badge variant="outline">{r.mode}</Badge>
                  </TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                    {r.period?.from ? `${fmtDate(r.period.from)} – ${fmtDate(r.period.to)}` : "—"}
                  </TableCell>
                  <TableCell className="hidden sm:table-cell">{r.created_by_name}</TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">{fmtDate(r.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
