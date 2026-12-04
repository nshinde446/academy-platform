"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Download } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { FlagBadge } from "../../_components/ptm-report";
import { JobProgress } from "../../_components/ptm-workflow";
import { DataWarnings, localISO, pctText } from "../../_components/shared";
import {
  downloadPtmPdf,
  useCreatePtmJob,
  useCreatePtmRequest,
  useGeneratePtm,
  usePerfBatches,
  usePerfMe,
  usePtmSummary,
} from "../../_hooks/use-performance";
import { FLAG_META, type PeriodChoice, periodError, periodParams, runsInBackground, STATE_LABEL } from "../../_lib/ptm";
import type { FlagColor, PtmSummary } from "../../_schemas/performance";

export default function NewPtmPage() {
  const { branchId } = useBranchId();
  const router = useRouter();
  const toast = useToast();
  const batches = usePerfBatches(branchId);
  const [batchId, setBatchId] = useState("");
  const [choice, setChoice] = useState<PeriodChoice>("1m");
  const today = new Date();
  const [from, setFrom] = useState(localISO(new Date(today.getFullYear(), today.getMonth() - 1, today.getDate())));
  const [to, setTo] = useState(localISO(today));
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [generated, setGenerated] = useState<PtmSummary[] | null>(null);
  const [cover, setCover] = useState(true);
  const [printing, setPrinting] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [requestFor, setRequestFor] = useState<string[] | null>(null); // [] = whole batch
  const me = usePerfMe(branchId);
  const needsRequest = !!me.data && !me.data.is_admin && !!me.data.ptm_request_approval;
  const job = useCreatePtmJob(branchId);
  const request = useCreatePtmRequest(branchId);

  const perr = periodError(choice, from, to);
  const period = periodParams(choice, from, to);
  const summary = usePtmSummary(branchId, perr ? "" : batchId, period);
  const gen = useGeneratePtm(branchId);
  const students = useMemo(() => summary.data?.students ?? [], [summary.data]);
  const busy = gen.isPending || job.isPending || request.isPending;
  const verb = needsRequest
    ? "Request"
    : runsInBackground(selected.size || students.length, me.data?.background_from)
      ? "Generate + PDF"
      : "Generate";

  function toggle(id: string) {
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  async function generate(ids: string[] | null) {
    const count = ids?.length ?? students.length;
    if (needsRequest) {
      setRequestFor(ids ?? []);
      return;
    }
    if (runsInBackground(count, me.data?.background_from)) {
      try {
        const j = await job.mutateAsync({ batch_id: batchId, ...(ids ? { student_ids: ids } : {}), ...period, cover });
        setJobId(j.id);
        setGenerated(null);
        setSelected(new Set());
        toast.success("Started in the background", "You can leave this page — you'll be notified when the PDF is ready.");
      } catch (e) {
        toast.error("Could not start", apiErrorMessage(e, "Try again."));
      }
      return;
    }
    try {
      const out = await gen.mutateAsync({ batch_id: batchId, ...(ids ? { student_ids: ids } : {}), ...period });
      if (out.length === 1) {
        router.push(`/performance/ptm/${out[0].id}`);
        return;
      }
      setGenerated(out);
      setSelected(new Set());
      toast.success(`${out.length} reports generated`);
    } catch (e) {
      toast.error("Could not generate", apiErrorMessage(e, "Try again."));
    }
  }

  async function printAll() {
    if (!branchId || !generated) return;
    setPrinting(true);
    try {
      await downloadPtmPdf(branchId, generated.map((g) => g.id), `PTM_${summary.data?.batch.name ?? "batch"}`, cover);
    } catch (e) {
      toast.error("PDF failed", apiErrorMessage(e, "Try again."));
    } finally {
      setPrinting(false);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="New PTM report"
        description="Pick a batch and period. Every student is listed with their flag (red first) so you can decide whom to meet first; tick students to generate their reports, or generate for the whole batch."
        actions={
          <Button variant="ghost" size="sm" render={<Link href="/performance/ptm" />}>
            <ArrowLeft /> PTM reports
          </Button>
        }
      />

      <Card>
        <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1 text-sm">
            Batch
            <select
              value={batchId}
              onChange={(e) => {
                setBatchId(e.target.value);
                setSelected(new Set());
                setGenerated(null);
              }}
              className="h-8 rounded-md border bg-background px-2 text-sm"
              aria-label="Batch"
            >
              <option value="">Pick a batch…</option>
              {(batches.data ?? []).map((b) => (
                <option key={b.batch_id} value={b.batch_id}>
                  {b.batch_name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Period
            <select
              value={choice}
              onChange={(e) => {
                setChoice(e.target.value as PeriodChoice);
                setGenerated(null);
              }}
              className="h-8 rounded-md border bg-background px-2 text-sm"
              aria-label="Period"
            >
              <option value="1m">Last 1 month</option>
              <option value="2m">Last 2 months</option>
              <option value="custom">Custom…</option>
            </select>
          </label>
          {choice === "custom" && (
            <>
              <label className="flex flex-col gap-1 text-sm">
                From
                <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="h-8" />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                To
                <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} className="h-8" />
              </label>
            </>
          )}
          {perr && <p className="text-xs text-destructive sm:col-span-2 lg:col-span-4">{perr}</p>}
        </CardContent>
      </Card>

      {jobId && (
        <div className="flex flex-col gap-1">
          <p className="text-sm text-muted-foreground">
            Generating reports and the PDF in the background. It also appears under PTM reports → Background PDFs.
          </p>
          <JobProgress jobId={jobId} branchId={branchId} />
        </div>
      )}

      {generated && (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
            <span>
              {generated.length} reports generated. Open one from the list below, or print them all (one student per page).
            </span>
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-1.5 text-xs">
                <input type="checkbox" checked={cover} onChange={(e) => setCover(e.target.checked)} /> Cover page
              </label>
              <Button size="sm" onClick={printAll} disabled={printing}>
                <Download /> {printing ? "Preparing PDF…" : "Print all (PDF)"}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {!batchId ? (
        <p className="text-sm text-muted-foreground">Pick a batch to see its students.</p>
      ) : summary.isLoading ? (
        <TableSkeleton rows={8} />
      ) : summary.isError ? (
        <p className="text-sm text-destructive">{apiErrorMessage(summary.error, "Could not load the batch.")}</p>
      ) : summary.data ? (
        <div className="flex flex-col gap-3">
          <DataWarnings warnings={summary.data.warnings} />
          {needsRequest && (
            <p className="rounded-md border bg-muted/40 p-2 text-xs text-muted-foreground">
              Your academy asks an admin to approve PTM reports. Send a request — the reports arrive in “Shared with me” once approved.
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              {(Object.keys(FLAG_META) as FlagColor[]).map((c) => (
                <span key={c} className="flex items-center gap-1">
                  <FlagBadge color={c} /> {summary.data!.counts[c]}
                </span>
              ))}
              <span className="text-xs text-muted-foreground">· {summary.data.tests} tests · {summary.data.mode_label}</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {!needsRequest && runsInBackground(selected.size || students.length, me.data?.background_from) && (
                <label className="flex items-center gap-1.5 text-xs">
                  <input type="checkbox" checked={cover} onChange={(e) => setCover(e.target.checked)} /> Cover page
                </label>
              )}
              <Button size="sm" variant="secondary" disabled={!selected.size || busy} onClick={() => generate([...selected])}>
                {verb} for {selected.size || "selected"}
              </Button>
              <Button size="sm" disabled={!students.length || busy} onClick={() => generate(null)}>
                {gen.isPending ? "Generating…" : `${verb} for all ${students.length}`}
              </Button>
            </div>
          </div>
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-sm">
              <thead className="bg-muted text-xs">
                <tr>
                  <th className="w-8 px-2 py-2">
                    <input
                      type="checkbox"
                      aria-label="Select all students"
                      checked={students.length > 0 && selected.size === students.length}
                      onChange={(e) => setSelected(e.target.checked ? new Set(students.map((s) => s.student_id)) : new Set())}
                    />
                  </th>
                  <th className="px-2 py-2 text-left">Student</th>
                  <th className="px-2 py-2 text-left">Flag</th>
                  <th className="hidden px-2 py-2 text-left md:table-cell">Why</th>
                  <th className="px-2 py-2 text-right">Avg %</th>
                  <th className="px-2 py-2 text-right">Attendance</th>
                  <th className="hidden px-2 py-2 text-left sm:table-cell">Last report</th>
                </tr>
              </thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.student_id} className="border-t">
                    <td className="px-2 py-1.5 text-center">
                      <input type="checkbox" aria-label={s.name} checked={selected.has(s.student_id)} onChange={() => toggle(s.student_id)} />
                    </td>
                    <td className="px-2 py-1.5">
                      {s.name}
                      {s.rank && <span className="ml-1 text-xs text-muted-foreground">#{s.rank}</span>}
                    </td>
                    <td className="px-2 py-1.5">
                      <FlagBadge color={s.color} />
                      <div className="text-xs text-muted-foreground">{s.status}</div>
                    </td>
                    <td className="hidden max-w-[320px] px-2 py-1.5 text-xs text-muted-foreground md:table-cell">{s.why}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{pctText(s.average_pct)}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">
                      {pctText(s.attendance_pct)}
                      <div className="text-xs text-muted-foreground">{s.attendance_basis === "class" ? "class" : "tests"}</div>
                    </td>
                    <td className="hidden px-2 py-1.5 text-xs sm:table-cell">
                      {s.latest_report ? (
                        <Link href={`/performance/ptm/${s.latest_report.id}`} className="text-primary hover:underline">
                          {STATE_LABEL[s.latest_report.state]}
                        </Link>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </td>
                  </tr>
                ))}
                {students.length === 0 && (
                  <tr>
                    <td colSpan={7} className="p-6 text-center text-muted-foreground">
                      No students in this batch.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <PromptDialog
        open={requestFor !== null}
        onOpenChange={(o) => !o && setRequestFor(null)}
        title={`Request PTM reports${requestFor && requestFor.length ? ` for ${requestFor.length} student${requestFor.length === 1 ? "" : "s"}` : " for the whole batch"}?`}
        description="An admin approves the request; the reports then appear in “Shared with me” and you're notified."
        label="Note for the admin (optional)"
        placeholder="e.g. PTM on Saturday 10 am"
        confirmLabel="Send request"
        onConfirm={async (reason) => {
          try {
            await request.mutateAsync({
              batch_id: batchId,
              ...(requestFor && requestFor.length ? { student_ids: requestFor } : {}),
              ...period,
              ...(reason ? { reason } : {}),
            });
            toast.success("Request sent", "You'll be notified when an admin approves it.");
            setSelected(new Set());
            setRequestFor(null);
          } catch (e) {
            toast.error("Could not send", apiErrorMessage(e, "Try again."));
          }
        }}
      />
    </div>
  );
}
