"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, Download, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { useToast } from "@/components/ui/toast";
import { downloadPerfJob, usePerfJob, usePtmRequestAction } from "../_hooks/use-performance";
import { JOB_STATE_LABEL, REQUEST_STATE_LABEL, requestScope } from "../_lib/ptm";
import type { PerfJobView, PtmRequestView } from "../_schemas/performance";
import { fmtDate } from "./shared";

function Bar({ percent, failed }: { percent: number; failed?: boolean }) {
  return (
    <div
      className="h-2 w-full overflow-hidden rounded bg-muted"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      aria-label="Progress"
    >
      <div className={`h-2 rounded transition-all ${failed ? "bg-destructive" : "bg-primary"}`} style={{ width: `${percent}%` }} />
    </div>
  );
}

export function JobRow({ job, branchId }: { job: PerfJobView; branchId: string | undefined }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const failed = job.state === "FAILED";
  return (
    <div className="flex flex-col gap-1.5 rounded-md border p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">
          {job.batch_name ?? "Batch"} · {job.students} student{job.students === 1 ? "" : "s"}
        </span>
        <Badge variant={failed ? "outline" : job.state === "DONE" ? "secondary" : "default"} className={failed ? "text-destructive" : ""}>
          {JOB_STATE_LABEL[job.state]}
        </Badge>
      </div>
      {(job.state === "QUEUED" || job.state === "RUNNING") && <Bar percent={job.percent} />}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          {failed ? <span className="text-destructive">{job.error}</span> : job.phase}
          {job.period.from && ` · ${fmtDate(job.period.from)} – ${fmtDate(job.period.to)}`}
          {job.expires_at && ` · available until ${fmtDate(job.expires_at)}`}
        </span>
        {job.downloadable && (
          <Button
            size="sm"
            disabled={busy}
            onClick={async () => {
              if (!branchId) return;
              setBusy(true);
              try {
                await downloadPerfJob(branchId, job);
              } catch (e) {
                toast.error("Download failed", apiErrorMessage(e, "Try again."));
              } finally {
                setBusy(false);
              }
            }}
          >
            <Download /> {busy ? "Downloading…" : "Download PDF"}
          </Button>
        )}
      </div>
    </div>
  );
}

/** Live progress for one job (polls every 2 s while it runs). */
export function JobProgress({ jobId, branchId }: { jobId: string; branchId: string | undefined }) {
  const q = usePerfJob(branchId, jobId);
  if (!q.data) return <div className="h-16 animate-pulse rounded-md border bg-muted/40" aria-busy="true" />;
  return <JobRow job={q.data} branchId={branchId} />;
}

export function RequestsTable({
  rows,
  isAdmin,
  branchId,
}: {
  rows: PtmRequestView[];
  isAdmin: boolean;
  branchId: string | undefined;
}) {
  const toast = useToast();
  const act = usePtmRequestAction(branchId);
  const [declining, setDeclining] = useState<PtmRequestView | null>(null);

  async function run(r: PtmRequestView, action: "approve" | "reject" | "cancel", note?: string) {
    try {
      const out = await act.mutateAsync({ id: r.id, action, note });
      toast.success(
        action === "approve"
          ? out.job_id
            ? "Approved — reports are being prepared in the background"
            : `Approved — ${out.report_ids.length} report(s) shared with ${r.requested_by_name}`
          : action === "reject"
            ? "Request declined"
            : "Request withdrawn",
      );
    } catch (e) {
      toast.error("Not done", apiErrorMessage(e, "Try again."));
    }
  }

  if (!rows.length) {
    return (
      <div className="rounded-md border border-dashed p-8 text-center text-sm text-muted-foreground">
        {isAdmin ? "No requests from teachers." : "You haven't requested any reports."}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      {rows.map((r) => (
        <div key={r.id} className="flex flex-col gap-2 rounded-md border p-3 text-sm">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="font-medium">
                {requestScope(r)} · {r.batch_name}
              </div>
              <div className="text-xs text-muted-foreground">
                {fmtDate(r.period.from)} – {fmtDate(r.period.to)} · asked by {r.requested_by_name} on {fmtDate(r.requested_at)}
              </div>
              {r.reason && <div className="mt-1 text-xs">“{r.reason}”</div>}
            </div>
            <Badge variant={r.state === "REQUESTED" ? "default" : "outline"}>{REQUEST_STATE_LABEL[r.state]}</Badge>
          </div>
          {r.decision_note && (
            <div className="text-xs text-muted-foreground">
              {r.decided_by_name}: {r.decision_note}
            </div>
          )}
          {r.state === "APPROVED" && r.job_id && <JobProgress jobId={r.job_id} branchId={branchId} />}
          {r.state === "APPROVED" && r.report_ids.length > 0 && (
            <div className="text-xs">
              {r.report_ids.length === 1 ? (
                <Link href={`/performance/ptm/${r.report_ids[0]}`} className="text-primary underline underline-offset-2">
                  Open the report
                </Link>
              ) : (
                <span>{r.report_ids.length} reports were shared — see “Shared with me”.</span>
              )}
            </div>
          )}
          {r.state === "REQUESTED" && (
            <div className="flex flex-wrap gap-2">
              {isAdmin && (
                <>
                  <Button size="sm" disabled={act.isPending} onClick={() => run(r, "approve")}>
                    <Check /> Approve &amp; generate
                  </Button>
                  <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => setDeclining(r)}>
                    <X /> Decline
                  </Button>
                </>
              )}
              {r.mine && (
                <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => run(r, "cancel")}>
                  Withdraw
                </Button>
              )}
            </div>
          )}
        </div>
      ))}
      <PromptDialog
        open={declining !== null}
        onOpenChange={(o) => !o && setDeclining(null)}
        title="Decline this request?"
        description="The teacher is notified with your note."
        label="Note to the teacher"
        placeholder="e.g. Batch PTM is scheduled next month"
        required
        confirmLabel="Decline"
        onConfirm={async (note) => {
          if (declining) await run(declining, "reject", note);
          setDeclining(null);
        }}
      />
    </div>
  );
}
