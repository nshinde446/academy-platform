"use client";

import { use, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, ArrowLeft, Copy, Download, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogDescription, DialogPopup, DialogTitle } from "@/components/ui/dialog";
import { ErrorState } from "@/components/ui/error-state";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { CompiledResultView } from "../../_components/compiled-result";
import { fmtDate } from "../../_components/shared";
import {
  downloadCompiled,
  useCompiledAction,
  useCompiledList,
  useRegenerateCompiled,
} from "../../_hooks/use-performance";
import type { RankChange } from "../../_schemas/performance";

function rankText(r: number | null) {
  return r === null ? "—" : String(r);
}

export default function CompiledListPage({ params }: { params: Promise<{ listId: string }> }) {
  const { listId } = use(params);
  const { branchId } = useBranchId();
  const router = useRouter();
  const toast = useToast();
  const q = useCompiledList(branchId, listId);
  const regen = useRegenerateCompiled(branchId, listId);
  const actions = useCompiledAction(branchId);
  const [diff, setDiff] = useState<RankChange[] | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState<"" | "pdf" | "xlsx">("");

  if (q.isError) {
    const status = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={status === 403 ? "This list belongs to a batch not assigned to you" : status === 404 ? "List not found" : "Could not load the list"}
        onRetry={status === 403 || status === 404 ? undefined : () => q.refetch()}
      />
    );
  }
  const d = q.data;
  if (!d) return <TableSkeleton rows={8} />;
  const st = d.status;
  const removed = new Set(st.removed_tests);

  async function previewRegenerate() {
    try {
      const r = await regen.mutateAsync(false);
      setDiff(r.changes);
    } catch (e) {
      toast.error("Could not regenerate", apiErrorMessage(e, "Try again."));
    }
  }

  async function applyRegenerate() {
    try {
      await regen.mutateAsync(true);
      setDiff(null);
      toast.success("List regenerated with the latest marks");
    } catch (e) {
      toast.error("Could not regenerate", apiErrorMessage(e, "Try again."));
    }
  }

  async function exportAs(format: "pdf" | "xlsx") {
    if (!branchId || !d) return;
    setBusy(format);
    try {
      await downloadCompiled(branchId, format, { listId, name: d.name });
    } catch (e) {
      toast.error("Export failed", apiErrorMessage(e, "Try again."));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={d.name}
        description="Reopening shows the saved snapshot. Regenerate recalculates with the latest marks and shows what changed before you replace it."
        actions={
          <>
            <Button variant="ghost" size="sm" render={<Link href="/performance/compiled" />}>
              <ArrowLeft /> Saved lists
            </Button>
            <Button variant="secondary" size="sm" disabled={!!busy} onClick={() => exportAs("xlsx")}>
              <Download /> {busy === "xlsx" ? "Exporting…" : "Excel"}
            </Button>
            <Button variant="secondary" size="sm" disabled={!!busy} onClick={() => exportAs("pdf")}>
              <Download /> {busy === "pdf" ? "Exporting…" : "PDF"}
            </Button>
          </>
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <span>
            {d.batch_name} · {d.tests} tests
            {d.period?.from && ` · ${fmtDate(d.period.from)} – ${fmtDate(d.period.to)}`} · saved by {d.created_by_name} on{" "}
            {fmtDate(d.created_at)}
          </span>
          <div className="flex flex-wrap gap-1">
            <Button size="sm" variant="ghost" onClick={previewRegenerate} disabled={regen.isPending}>
              <RefreshCw /> Regenerate
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={async () => {
                try {
                  const c = await actions.duplicate.mutateAsync(listId);
                  router.push(`/performance/compiled/${c.id}`);
                } catch (e) {
                  toast.error("Could not duplicate", apiErrorMessage(e, "Try again."));
                }
              }}
            >
              <Copy /> Duplicate
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setRenaming(true)}>
              <Pencil /> Rename
            </Button>
            {d.can_delete && (
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setDeleting(true)}>
                <Trash2 /> Delete
              </Button>
            )}
          </div>
        </div>
      </PageHeader>

      {(st.data_changed || st.removed_tests.length > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[color-mix(in_oklch,var(--warning)_40%,white)] bg-[color-mix(in_oklch,var(--warning)_8%,white)] p-3 text-sm">
          <span className="flex items-center gap-2">
            <AlertTriangle className="size-4 text-[oklch(0.55_0.13_75)]" />
            {st.data_changed && "Underlying data changed since this list was saved — regenerate to update. "}
            {st.removed_tests.length > 0 &&
              `${st.removed_tests.length} test(s) were deleted and are marked Removed: ${d.result.tests
                .filter((t) => removed.has(t.test_id))
                .map((t) => t.name)
                .join(", ")}.`}
          </span>
          <Button size="sm" onClick={previewRegenerate} disabled={regen.isPending}>
            Regenerate
          </Button>
        </div>
      )}
      {st.mode_differs && (
        <p className="rounded-md border p-3 text-sm text-muted-foreground">
          This list was made with absent mode <b>{d.mode}</b>; the batch setting is now <b>{st.current_mode}</b>. The list keeps
          its own mode — make a new list to use the new setting.
        </p>
      )}

      <Card>
        <CardContent className="p-4">
          <CompiledResultView result={d.result} />
        </CardContent>
      </Card>

      <Dialog open={diff !== null} onOpenChange={(o) => !o && setDiff(null)}>
        <DialogPopup className="max-w-xl">
          <DialogTitle>Regenerate with the latest marks?</DialogTitle>
          <DialogDescription>
            {diff && diff.length === 0
              ? "Nothing changes — every rank and percentage is the same."
              : `${diff?.length ?? 0} student(s) change. The saved snapshot is replaced only if you apply.`}
          </DialogDescription>
          {diff && diff.length > 0 && (
            <div className="mt-3 max-h-72 overflow-auto rounded-md border">
              <table className="w-full text-sm">
                <thead className="bg-muted text-xs">
                  <tr>
                    <th className="px-2 py-1 text-left">Student</th>
                    <th className="px-2 py-1 text-right">Rank</th>
                    <th className="px-2 py-1 text-right">%</th>
                  </tr>
                </thead>
                <tbody>
                  {diff.map((c) => (
                    <tr key={c.student_id} className="border-t">
                      <td className="px-2 py-1">
                        {c.name}
                        {c.change !== "changed" && <span className="ml-1 text-xs text-muted-foreground">({c.change})</span>}
                      </td>
                      <td className="px-2 py-1 text-right tabular-nums">
                        {rankText(c.old_rank)} → {rankText(c.new_rank)}
                      </td>
                      <td className="px-2 py-1 text-right tabular-nums">
                        {c.old_pct ?? "—"} → {c.new_pct ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDiff(null)}>
              Keep saved version
            </Button>
            <Button onClick={applyRegenerate} disabled={regen.isPending || (diff?.length === 0 && !st.data_changed && st.removed_tests.length === 0)}>
              {regen.isPending ? "Applying…" : "Apply"}
            </Button>
          </div>
        </DialogPopup>
      </Dialog>

      <PromptDialog
        open={renaming}
        onOpenChange={setRenaming}
        title="Rename list"
        label="New name"
        placeholder={d.name}
        required
        confirmLabel="Rename"
        onConfirm={async (v) => {
          try {
            await actions.rename.mutateAsync({ id: listId, name: v });
            toast.success("Renamed");
          } catch (e) {
            toast.error("Could not rename", apiErrorMessage(e, "Use 2–200 characters."));
          }
        }}
      />
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this list?"
        description={`"${d.name}" will be removed from saved lists. Test marks are not affected.`}
        confirmLabel="Delete list"
        destructive
        onConfirm={async () => {
          try {
            await actions.remove.mutateAsync(listId);
            toast.success("List deleted");
            router.push("/performance/compiled");
          } catch (e) {
            toast.error("Could not delete", apiErrorMessage(e, "Try again."));
          }
        }}
      />
    </div>
  );
}
