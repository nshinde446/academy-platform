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
import { FlagBadge } from "../_components/ptm-report";
import { JobRow, RequestsTable } from "../_components/ptm-workflow";
import { fmtDate } from "../_components/shared";
import { usePerfJobs, usePerfMe, usePtmList, usePtmRequests } from "../_hooks/use-performance";
import { STATE_LABEL } from "../_lib/ptm";
import type { PtmState } from "../_schemas/performance";

export default function PtmHomePage() {
  const { branchId } = useBranchId();
  const [tab, setTab] = useState<"all" | "inbox" | "requests" | "jobs">("all");
  const [state, setState] = useState<PtmState | "">("");
  const [filter, setFilter] = useState("");
  const all = usePtmList(branchId);
  const inbox = usePtmList(branchId, { inbox: true });
  const q = tab === "inbox" ? inbox : all;
  const unseen = (inbox.data ?? []).filter((r) => r.state === "SHARED").length;
  const me = usePerfMe(branchId);
  const requests = usePtmRequests(branchId);
  const jobs = usePerfJobs(branchId);
  const pending = (requests.data ?? []).filter((r) => r.state === "REQUESTED").length;
  const showRequests = !!me.data?.ptm_request_approval || (requests.data ?? []).length > 0;

  const rows = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (q.data ?? []).filter(
      (r) =>
        (!state || r.state === state) &&
        (!f || r.student_name.toLowerCase().includes(f) || r.batch_name.toLowerCase().includes(f)),
    );
  }, [q.data, state, filter]);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="PTM reports"
        description="Parent-teacher meeting reports: marks, rank, attendance and a suggested talking point for each student. Open a report to show the Parent View on screen or print the PDF."
        actions={
          <>
            <Button variant="ghost" size="sm" render={<Link href="/performance" />}>
              <ArrowLeft /> Performance
            </Button>
            <Button size="sm" render={<Link href="/performance/ptm/new" />}>
              <Plus /> New report
            </Button>
          </>
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="tablist" aria-label="Reports">
          <Button size="sm" role="tab" aria-selected={tab === "all"} variant={tab === "all" ? "default" : "secondary"} onClick={() => setTab("all")}>
            All reports
          </Button>
          <Button size="sm" role="tab" aria-selected={tab === "inbox"} variant={tab === "inbox" ? "default" : "secondary"} onClick={() => setTab("inbox")}>
            Shared with me{unseen > 0 && <Badge className="ml-1">{unseen}</Badge>}
          </Button>
          {showRequests && (
            <Button size="sm" role="tab" aria-selected={tab === "requests"} variant={tab === "requests" ? "default" : "secondary"} onClick={() => setTab("requests")}>
              Requests{pending > 0 && <Badge className="ml-1">{pending}</Badge>}
            </Button>
          )}
          <Button size="sm" role="tab" aria-selected={tab === "jobs"} variant={tab === "jobs" ? "default" : "secondary"} onClick={() => setTab("jobs")}>
            Background PDFs
          </Button>
        </div>
        {(tab === "all" || tab === "inbox") && (<>
        <select
          value={state}
          onChange={(e) => setState(e.target.value as PtmState | "")}
          className="h-8 rounded-md border bg-background px-2 text-sm"
          aria-label="Status"
        >
          <option value="">Any status</option>
          {(Object.keys(STATE_LABEL) as PtmState[]).map((s) => (
            <option key={s} value={s}>
              {STATE_LABEL[s]}
            </option>
          ))}
        </select>
        <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Student or batch" className="h-8 w-full sm:w-56" aria-label="Filter reports" />
        </>)}
      </div>
      {tab === "requests" ? (
        requests.isError ? (
          <ErrorState title="Could not load requests" onRetry={() => requests.refetch()} />
        ) : requests.isLoading ? (
          <TableSkeleton rows={4} />
        ) : (
          <RequestsTable rows={requests.data ?? []} isAdmin={!!me.data?.is_admin} branchId={branchId} />
        )
      ) : tab === "jobs" ? (
        jobs.isError ? (
          <ErrorState title="Could not load background PDFs" onRetry={() => jobs.refetch()} />
        ) : jobs.isLoading ? (
          <TableSkeleton rows={3} />
        ) : (jobs.data ?? []).length === 0 ? (
          <div className="rounded-md border border-dashed p-8 text-center text-sm text-muted-foreground">
            No background PDFs yet. Generating reports for a large batch runs here, with a download link when ready.
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {(jobs.data ?? []).map((j) => (
              <JobRow key={j.id} job={j} branchId={branchId} />
            ))}
          </div>
        )
      ) : q.isError ? (
        <ErrorState title="Could not load reports" onRetry={() => q.refetch()} />
      ) : q.isLoading ? (
        <TableSkeleton rows={6} />
      ) : rows.length === 0 ? (
        <div className="rounded-md border border-dashed p-8 text-center text-sm text-muted-foreground">
          {tab === "inbox" ? "No reports have been shared with you." : "No reports yet."}{" "}
          <Link href="/performance/ptm/new" className="text-primary underline underline-offset-2">
            Generate one
          </Link>
          .
        </div>
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Student</TableHead>
                <TableHead className="hidden sm:table-cell">Batch</TableHead>
                <TableHead>Flag</TableHead>
                <TableHead className="hidden md:table-cell">Period</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden lg:table-cell">Generated</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <Link href={`/performance/ptm/${r.id}`} className="font-medium hover:underline">
                      {r.student_name}
                    </Link>
                    <div className="text-xs text-muted-foreground">{r.code}</div>
                  </TableCell>
                  <TableCell className="hidden sm:table-cell">{r.batch_name}</TableCell>
                  <TableCell>
                    <FlagBadge color={r.flag_color} />
                  </TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                    {fmtDate(r.period_from)} – {fmtDate(r.period_to)}
                  </TableCell>
                  <TableCell>
                    <Badge variant={r.state === "DISCUSSED" ? "secondary" : "outline"}>{STATE_LABEL[r.state]}</Badge>
                    {r.shared_with_name && <div className="text-xs text-muted-foreground">to {r.shared_with_name}</div>}
                  </TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">
                    {fmtDate(r.generated_at)} · {r.created_by_name}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
