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
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { CompiledResultView } from "../../_components/compiled-result";
import { fmtDate, localISO, marksText } from "../../_components/shared";
import {
  downloadCompiled,
  useBatchPolicy,
  useCompiledPreview,
  usePerfBatches,
  usePerfMe,
  useSaveCompiled,
  useTestPicker,
} from "../../_hooks/use-performance";
import { defaultListName, selectionError, selectionSummary } from "../../_lib/compiled";
import type { AbsentMode, CompiledRequest } from "../../_schemas/performance";

export default function NewCompiledListPage() {
  const { branchId } = useBranchId();
  const router = useRouter();
  const toast = useToast();
  const me = usePerfMe(branchId);
  const isAdmin = !!me.data?.is_admin;
  const batches = usePerfBatches(branchId);
  const now = new Date();
  const [batchId, setBatchId] = useState("");
  const [from, setFrom] = useState(localISO(new Date(now.getFullYear(), now.getMonth(), 1)));
  const [to, setTo] = useState(localISO(now));
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [modeOverride, setModeOverride] = useState<AbsentMode | "">("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<"" | "pdf" | "xlsx">("");

  const picker = useTestPicker(branchId, batchId, from, to);
  const preview = useCompiledPreview(branchId);
  const save = useSaveCompiled(branchId);
  const tests = useMemo(() => picker.data ?? [], [picker.data]);
  const summary = selectionSummary(tests, selected);
  const selErr = selectionError(summary.count);
  const batchName = batches.data?.find((b) => b.batch_id === batchId)?.batch_name ?? "";

  // Pre-filled from the batch/academy setting (PRD §4.3 step 3); admins may override.
  const batchPolicy = useBatchPolicy(branchId, batchId).data ?? null;
  const mode: AbsentMode | "" = modeOverride || batchPolicy?.absent_mode || "";

  const request: CompiledRequest = {
    batch_id: batchId,
    test_ids: tests.filter((t) => selected.has(t.test_id)).map((t) => t.test_id),
    absent_mode: mode || null,
    name: name.trim() || defaultListName(batchName, from),
  };

  function toggle(id: string) {
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
    preview.reset();
  }

  async function generate() {
    try {
      await preview.mutateAsync(request);
      if (!name) setName(defaultListName(batchName, from));
    } catch (e) {
      toast.error("Could not generate", apiErrorMessage(e, "Check the selected tests."));
    }
  }

  async function doSave() {
    try {
      const saved = await save.mutateAsync({ ...request, name: name.trim() });
      toast.success("List saved");
      router.push(`/performance/compiled/${saved.id}`);
    } catch (e) {
      toast.error("Could not save", apiErrorMessage(e, "Try again."));
    }
  }

  async function exportAs(format: "pdf" | "xlsx") {
    if (!branchId) return;
    setBusy(format);
    try {
      await downloadCompiled(branchId, format, { body: request, name: request.name ?? "CompiledRankList" });
    } catch (e) {
      toast.error("Export failed", apiErrorMessage(e, "Try again."));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="New compiled rank list"
        description="Pick a batch and tick two or more of its tests. The absent mode comes from the batch (admins can change it for this list)."
        actions={
          <Button variant="ghost" size="sm" render={<Link href="/performance/compiled" />}>
            <ArrowLeft /> Saved lists
          </Button>
        }
      />

      <Card>
        <CardContent className="flex flex-col gap-4 p-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex flex-col gap-1 text-sm">
              Batch
              <select
                value={batchId}
                onChange={(e) => {
                  setBatchId(e.target.value);
                  setModeOverride("");
                  setSelected(new Set());
                  preview.reset();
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
              Tests from
              <Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} className="h-8" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              to
              <Input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} className="h-8" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              Absent mode
              <select
                value={mode}
                disabled={!isAdmin || !batchId}
                onChange={(e) => {
                  setModeOverride(e.target.value as AbsentMode);
                  preview.reset();
                }}
                className="h-8 rounded-md border bg-background px-2 text-sm disabled:opacity-70"
                aria-label="Absent mode"
              >
                <option value="A">A — Count as 0</option>
                <option value="B">B — Exclude test (rank by average %)</option>
              </select>
              {batchPolicy && (
                <span className="text-xs text-muted-foreground">
                  {isAdmin ? `Batch setting: ${batchPolicy.absent_mode}` : "Set by the admin"}
                </span>
              )}
            </label>
          </div>

          {!batchId ? (
            <p className="text-sm text-muted-foreground">Pick a batch to see its tests.</p>
          ) : picker.isLoading ? (
            <TableSkeleton rows={4} />
          ) : tests.length === 0 ? (
            <p className="text-sm text-muted-foreground">No tests for this batch in this period.</p>
          ) : (
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium" aria-live="polite">
                  {summary.text}
                </span>
                <div className="flex gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setSelected(new Set(tests.filter((t) => !t.void_reason).map((t) => t.test_id)));
                      preview.reset();
                    }}
                  >
                    Select all with results
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setSelected(new Set());
                      preview.reset();
                    }}
                  >
                    Clear
                  </Button>
                </div>
              </div>
              <ul className="divide-y rounded-md border">
                {tests.map((t) => (
                  <li key={t.test_id}>
                    <label className={`flex items-center gap-3 px-3 py-2 text-sm ${t.void_reason ? "opacity-60" : "cursor-pointer hover:bg-muted/50"}`}>
                      <input
                        type="checkbox"
                        checked={selected.has(t.test_id)}
                        disabled={!!t.void_reason}
                        onChange={() => toggle(t.test_id)}
                        aria-label={t.name}
                      />
                      <span className="flex-1">
                        <span className="font-medium">{t.name}</span>
                        <span className="ml-2 text-xs text-muted-foreground">
                          {fmtDate(t.date)} · {marksText(t.max_marks)} marks
                          {t.subjects.length > 0 && ` · ${t.subjects.join(", ")}`}
                        </span>
                        {t.void_reason && <span className="block text-xs text-[oklch(0.5_0.13_75)]">{t.void_reason}</span>}
                      </span>
                      {!t.void_reason && (
                        <span className="text-xs tabular-nums text-muted-foreground">
                          {t.attended}/{t.results} appeared
                        </span>
                      )}
                    </label>
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-center gap-3">
                <Button onClick={generate} disabled={!!selErr || preview.isPending}>
                  {preview.isPending ? "Generating…" : "Generate"}
                </Button>
                {selErr && <span className="text-xs text-muted-foreground">{selErr}</span>}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {preview.data && (
        <Card>
          <CardContent className="flex flex-col gap-4 p-4">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <label className="flex min-w-[260px] flex-1 flex-col gap-1 text-sm">
                List name
                <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} className="h-8" placeholder="CET B1 - November 2026" />
              </label>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" disabled={!!busy} onClick={() => exportAs("xlsx")}>
                  <Download /> {busy === "xlsx" ? "Exporting…" : "Excel"}
                </Button>
                <Button variant="secondary" size="sm" disabled={!!busy} onClick={() => exportAs("pdf")}>
                  <Download /> {busy === "pdf" ? "Exporting…" : "PDF"}
                </Button>
                <Button size="sm" onClick={doSave} disabled={save.isPending || name.trim().length < 2}>
                  {save.isPending ? "Saving…" : "Save list"}
                </Button>
              </div>
            </div>
            <CompiledResultView result={preview.data} />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
