"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Plus, Trophy } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/error-state";
import { Input } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { useCreateMatrix, useMatrixList, useMatrixTeachers, usePerfBatches, usePerfMe } from "../_hooks/use-performance";
import type { AbsentMode, MatrixState } from "../_schemas/performance";

const STATE: Record<MatrixState, string> = { DRAFT: "Draft", ACTIVE: "Active", CLOSED: "Closed" };

function monthLabel(iso: string) {
  return new Date(`${iso.slice(0, 7)}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

function CreateForm({ branchId, onDone }: { branchId: string | undefined; onDone: () => void }) {
  const toast = useToast();
  const router = useRouter();
  const batches = usePerfBatches(branchId);
  const create = useCreateMatrix(branchId);
  const now = new Date();
  const [batchId, setBatchId] = useState("");
  const [month, setMonth] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`);
  const [size, setSize] = useState(5);
  const [plusOne, setPlusOne] = useState(false);
  const [mode, setMode] = useState<AbsentMode | "">("");
  const [minPart, setMinPart] = useState("");
  const [teacher, setTeacher] = useState("");
  const teachers = useMatrixTeachers(branchId, batchId, !!batchId);
  const batch = batches.data?.find((b) => b.batch_id === batchId);
  const tooSmall = !!batch && batch.students < 5;

  async function submit() {
    try {
      const c = await create.mutateAsync({
        batch_id: batchId,
        month: `${month}-01`,
        group_size: size,
        allow_plus_one: plusOne,
        absent_mode: mode || null,
        min_participation_pct: minPart === "" ? null : Number(minPart),
        teacher_user_id: teacher || null,
      });
      toast.success("Competition created");
      onDone();
      router.push(`/performance/matrix/${c.id}`);
    } catch (e) {
      toast.error("Could not create", apiErrorMessage(e, "Check the details."));
    }
  }

  return (
    <Card>
      <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <label className="flex flex-col gap-1 text-sm">
          Batch
          <select value={batchId} onChange={(e) => setBatchId(e.target.value)} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Batch">
            <option value="">Pick a batch…</option>
            {(batches.data ?? []).map((b) => (
              <option key={b.batch_id} value={b.batch_id}>
                {b.batch_name} ({b.students})
              </option>
            ))}
          </select>
          {tooSmall && <span className="text-xs text-destructive">A competition needs at least 5 students.</span>}
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Month
          <Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className="h-8" aria-label="Month" />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Group size
          <select value={size} onChange={(e) => setSize(Number(e.target.value))} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Group size">
            <option value={5}>5</option>
            <option value={10}>10</option>
          </select>
          <span className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={plusOne} onChange={(e) => setPlusOne(e.target.checked)} /> Allow one group of {size + 1}
          </span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Absent mode
          <select value={mode} onChange={(e) => setMode(e.target.value as AbsentMode | "")} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Absent mode">
            <option value="">Batch setting</option>
            <option value="A">A — Count as 0</option>
            <option value="B">B — Exclude (pooled average)</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Min participation % (mode B)
          <Input type="number" min={0} max={100} value={minPart} onChange={(e) => setMinPart(e.target.value)} placeholder="Default 60" className="h-8" />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Teacher
          <select value={teacher} onChange={(e) => setTeacher(e.target.value)} disabled={!batchId} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Teacher">
            <option value="">{teachers.data?.length === 0 ? "No teacher assigned to this batch" : "Any teacher of the batch"}</option>
            {(teachers.data ?? []).map((t) => (
              <option key={t.user_id} value={t.user_id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-end gap-2 sm:col-span-2">
          <Button onClick={submit} disabled={!batchId || tooSmall || create.isPending}>
            {create.isPending ? "Creating…" : "Create competition"}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
          <span className="text-xs text-muted-foreground">Counts every test of the month; the admin can switch to a manual selection later.</span>
        </div>
      </CardContent>
    </Card>
  );
}

export default function MatrixListPage() {
  const { branchId } = useBranchId();
  const me = usePerfMe(branchId);
  const q = useMatrixList(branchId);
  const [creating, setCreating] = useState(false);
  const closed = (q.data ?? []).filter((c) => c.state === "CLOSED" && c.winners.length);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="MATRIX competition"
        description="A monthly, batch-wise team competition. Teachers build groups, lock and start; the leaderboard updates as tests are uploaded; at month end the winner is declared and kept in the history."
        actions={
          <>
            <Button variant="ghost" size="sm" render={<Link href="/performance" />}>
              <ArrowLeft /> Performance
            </Button>
            {me.data?.is_admin && !creating && (
              <Button size="sm" onClick={() => setCreating(true)}>
                <Plus /> New competition
              </Button>
            )}
          </>
        }
      />
      {creating && <CreateForm branchId={branchId} onDone={() => setCreating(false)} />}

      {q.isError ? (
        <ErrorState title="Could not load competitions" onRetry={() => q.refetch()} />
      ) : q.isLoading ? (
        <TableSkeleton rows={4} />
      ) : (q.data ?? []).length === 0 ? (
        <div className="rounded-md border border-dashed p-8 text-center text-sm text-muted-foreground">
          No competitions yet{me.data?.is_admin ? " — create the first one." : "."}
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {(q.data ?? []).map((c) => (
            <Link key={c.id} href={`/performance/matrix/${c.id}`} className="rounded-xl border p-4 transition hover:bg-muted/40">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{c.batch_name}</span>
                <Badge variant={c.state === "ACTIVE" ? "default" : "outline"}>{STATE[c.state]}</Badge>
              </div>
              <div className="text-sm text-muted-foreground">{monthLabel(c.month)}</div>
              <div className="mt-2 text-xs text-muted-foreground">
                Groups of {c.group_size} · Mode {c.absent_mode}
                {c.teacher_name ? ` · ${c.teacher_name}` : ""}
              </div>
              {c.winners.length > 0 && (
                <div className="mt-2 flex items-center gap-1.5 text-sm">
                  <Trophy className="size-4 text-[oklch(0.7_0.15_80)]" /> {c.winners.map((w) => `${w.emoji ?? ""} ${w.name}`).join(" & ")}
                </div>
              )}
            </Link>
          ))}
        </div>
      )}

      {closed.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-medium">Hall of winners</h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {closed.map((c) => (
              <Card key={c.id}>
                <CardContent className="flex flex-col gap-1 p-4">
                  <div className="text-xs text-muted-foreground">
                    {monthLabel(c.month)} · {c.batch_name}
                  </div>
                  {c.winners.map((w) => (
                    <div key={w.group_id}>
                      <div className="text-lg font-semibold">
                        {w.emoji} {w.name}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {c.absent_mode === "B" ? `${w.score.toFixed(2)}%` : `${w.score} marks`} · Mode {c.absent_mode}
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
