"use client";

import { use, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, ArrowLeft, CheckCircle2, Download, Eye, RefreshCw, Send, Trash2, X } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { FlagBadge, PtmReportView } from "../../_components/ptm-report";
import { fmtDate } from "../../_components/shared";
import { downloadPtmPdf, usePtmActions, usePtmList, usePtmReport, usePtmShareTargets } from "../../_hooks/use-performance";
import { STATE_LABEL } from "../../_lib/ptm";
import type { PtmDetail } from "../../_schemas/performance";

const textareaCls = "min-h-[72px] w-full rounded-md border bg-background px-2 py-1.5 text-sm";

/** Teacher edits. Keyed by report+generation so it re-initialises from props
 *  instead of syncing state in an effect. */
function EditsPanel({ d, branchId }: { d: PtmDetail; branchId: string | undefined }) {
  const toast = useToast();
  const actions = usePtmActions(branchId, d.id);
  const e = d.edits!;
  const [talking, setTalking] = useState(e.talking_point ?? d.report.insight.talking_point ?? "");
  const [notes, setNotes] = useState(e.notes ?? "");
  const [outcome, setOutcome] = useState(e.outcome ?? "");
  const [incTalk, setIncTalk] = useState(e.include_talking_point_in_pdf);
  const [incNotes, setIncNotes] = useState(e.include_notes_in_pdf);
  const auto = d.report.insight.talking_point ?? "";

  async function save(extra: { discussed?: boolean } = {}) {
    try {
      await actions.update.mutateAsync({
        talking_point: talking.trim() === auto.trim() ? "" : talking,
        notes,
        outcome,
        include_talking_point_in_pdf: incTalk,
        include_notes_in_pdf: incNotes,
        ...extra,
      });
      toast.success(extra.discussed ? "Marked as discussed" : "Saved");
    } catch (err) {
      toast.error("Could not save", apiErrorMessage(err, "Try again."));
    }
  }

  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4">
        <h2 className="text-sm font-medium">Teacher&apos;s panel</h2>
        <div className="rounded-md border bg-muted/40 p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <FlagBadge color={d.report.insight.color} />
            <span className="font-medium">{d.report.insight.status}</span>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">Why: {d.report.insight.why}</p>
        </div>
        <label className="flex flex-col gap-1 text-sm">
          Talking point (suggested — edit before printing)
          <textarea className={textareaCls} value={talking} maxLength={4000} onChange={(ev) => setTalking(ev.target.value)} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={incTalk} onChange={(ev) => setIncTalk(ev.target.checked)} />
          Show the talking point to the parent (Parent View and PDF)
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Private notes (never shown to the parent)
          <textarea className={textareaCls} value={notes} maxLength={4000} onChange={(ev) => setNotes(ev.target.value)} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={incNotes} onChange={(ev) => setIncNotes(ev.target.checked)} />
          Include notes in the PDF
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Meeting outcome
          <textarea className={textareaCls} value={outcome} maxLength={4000} onChange={(ev) => setOutcome(ev.target.value)} placeholder="What was agreed with the parent" />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => save()} disabled={actions.update.isPending}>
            {actions.update.isPending ? "Saving…" : "Save"}
          </Button>
          {d.state !== "DISCUSSED" ? (
            <Button size="sm" variant="secondary" onClick={() => save({ discussed: true })} disabled={actions.update.isPending}>
              <CheckCircle2 /> Save & mark discussed
            </Button>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => save({ discussed: false })} disabled={actions.update.isPending}>
              Undo discussed
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function ShareControl({ d, branchId }: { d: PtmDetail; branchId: string | undefined }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState("");
  const targets = usePtmShareTargets(branchId, d.id, open);
  const actions = usePtmActions(branchId, d.id);
  if (!open) {
    return (
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>
        <Send /> {d.shared_with ? "Share again" : "Share with teacher"}
      </Button>
    );
  }
  return (
    <div className="flex items-center gap-1">
      <select value={target} onChange={(e) => setTarget(e.target.value)} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Teacher">
        <option value="">{targets.isLoading ? "Loading…" : targets.data?.length ? "Pick a teacher…" : "No teacher assigned to this batch"}</option>
        {(targets.data ?? []).map((t) => (
          <option key={t.user_id} value={t.user_id}>
            {t.name}
          </option>
        ))}
      </select>
      <Button
        size="sm"
        disabled={!target || actions.share.isPending}
        onClick={async () => {
          try {
            await actions.share.mutateAsync(target);
            toast.success("Shared — it is in the teacher's inbox");
            setOpen(false);
          } catch (e) {
            toast.error("Could not share", apiErrorMessage(e, "Try again."));
          }
        }}
      >
        Share
      </Button>
      <Button size="sm" variant="ghost" aria-label="Cancel" onClick={() => setOpen(false)}>
        <X />
      </Button>
    </div>
  );
}

function ParentView({ id, branchId, onExit }: { id: string; branchId: string | undefined; onExit: () => void }) {
  const q = usePtmReport(branchId, id, "parent");
  return (
    <div className="fixed inset-0 z-50 overflow-auto bg-background" role="dialog" aria-label="Parent View">
      <div className="mx-auto flex max-w-5xl flex-col gap-4 p-4 sm:p-8">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="text-sm text-muted-foreground">Progress report</div>
            <h1 className="text-3xl font-semibold">{q.data?.report.student.name ?? "…"}</h1>
          </div>
          <Button onClick={onExit}>
            <X /> Exit Parent View
          </Button>
        </div>
        {q.isError ? (
          <ErrorState title="Could not load the Parent View" onRetry={() => q.refetch()} />
        ) : q.data ? (
          <PtmReportView report={q.data.report} parent />
        ) : (
          <TableSkeleton rows={6} />
        )}
      </div>
    </div>
  );
}

export default function PtmReportPage({ params }: { params: Promise<{ reportId: string }> }) {
  const { reportId } = use(params);
  const { branchId } = useBranchId();
  const router = useRouter();
  const toast = useToast();
  const q = usePtmReport(branchId, reportId);
  const actions = usePtmActions(branchId, reportId);
  const siblings = usePtmList(branchId, q.data ? { batch_id: q.data.batch_id } : undefined);
  const [parentOpen, setParentOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [printing, setPrinting] = useState(false);

  if (q.isError) {
    const st = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={st === 403 ? "This report belongs to a batch not assigned to you" : st === 404 ? "Report not found" : "Could not load the report"}
        onRetry={st === 403 || st === 404 ? undefined : () => q.refetch()}
      />
    );
  }
  const d = q.data;
  if (!d) return <TableSkeleton rows={10} />;
  const sameRun = (siblings.data ?? []).filter((r) => r.period_from === d.period_from && r.period_to === d.period_to);

  async function pdf() {
    if (!branchId || !d) return;
    setPrinting(true);
    try {
      await downloadPtmPdf(branchId, [d.id], d.student_name);
    } catch (e) {
      toast.error("PDF failed", apiErrorMessage(e, "Try again."));
    } finally {
      setPrinting(false);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={d.student_name}
        description="Teacher View shows everything, including the flag, the rule behind it and your private notes. Parent View and the PDF hide flags, notes and other students' names."
        actions={
          <>
            <Button variant="ghost" size="sm" render={<Link href="/performance/ptm" />}>
              <ArrowLeft /> PTM reports
            </Button>
            <Button variant="secondary" size="sm" onClick={pdf} disabled={printing}>
              <Download /> {printing ? "Preparing…" : "PDF"}
            </Button>
            <Button size="sm" onClick={() => setParentOpen(true)}>
              <Eye /> Parent View
            </Button>
          </>
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <span className="flex flex-wrap items-center gap-2">
            {d.code} · <Badge variant="outline">{STATE_LABEL[d.state]}</Badge>
            {d.shared_with_name && <span>shared with {d.shared_with_name}</span>}
            <span>· generated {fmtDate(d.generated_at)} by {d.created_by_name}</span>
          </span>
          <div className="flex flex-wrap gap-1">
            {d.can_share && <ShareControl d={d} branchId={branchId} />}
            {d.can_delete && (
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setDeleting(true)}>
                <Trash2 /> Delete
              </Button>
            )}
          </div>
        </div>
      </PageHeader>

      {d.status.outdated && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[color-mix(in_oklch,var(--warning)_40%,white)] bg-[color-mix(in_oklch,var(--warning)_8%,white)] p-3 text-sm">
          <span className="flex items-center gap-2">
            <AlertTriangle className="size-4 text-[oklch(0.55_0.13_75)]" />
            Outdated — marks changed or new tests were added since this report was generated.
          </span>
          <Button
            size="sm"
            disabled={actions.regenerate.isPending}
            onClick={async () => {
              try {
                await actions.regenerate.mutateAsync();
                toast.success("Report refreshed; your notes were kept");
              } catch (e) {
                toast.error("Could not regenerate", apiErrorMessage(e, "Try again."));
              }
            }}
          >
            <RefreshCw /> Regenerate
          </Button>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[220px_1fr]">
        <nav aria-label="Students in this batch" className="hidden lg:block">
          <div className="sticky top-4 flex max-h-[80vh] flex-col overflow-auto rounded-md border">
            <div className="border-b bg-muted px-3 py-2 text-xs font-medium">{d.batch_name}</div>
            {sameRun.map((r) => (
              <Link
                key={r.id}
                href={`/performance/ptm/${r.id}`}
                className={`flex items-center justify-between gap-2 border-b px-3 py-1.5 text-sm last:border-b-0 hover:bg-muted/50 ${r.id === d.id ? "bg-muted font-medium" : ""}`}
              >
                <span className="truncate">{r.student_name}</span>
                <FlagBadge color={r.flag_color} />
              </Link>
            ))}
          </div>
        </nav>
        <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
          <PtmReportView report={d.report} talkingPoint={d.edits?.talking_point} />
          {d.edits && <EditsPanel key={`${d.id}-${d.generated_at}`} d={d} branchId={branchId} />}
        </div>
      </div>

      {parentOpen && <ParentView id={d.id} branchId={branchId} onExit={() => setParentOpen(false)} />}
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this report?"
        description={`The PTM report for ${d.student_name} will be removed. Marks and attendance are not affected.`}
        confirmLabel="Delete report"
        destructive
        onConfirm={async () => {
          try {
            await actions.remove.mutateAsync();
            toast.success("Report deleted");
            router.push("/performance/ptm");
          } catch (e) {
            toast.error("Could not delete", apiErrorMessage(e, "Try again."));
          }
        }}
      />
    </div>
  );
}
