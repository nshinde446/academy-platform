"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Trash2 } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ErrorState } from "@/components/ui/error-state";
import { Input } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import {
  useClearBatchPolicy,
  usePerfBatches,
  usePerfMe,
  usePolicySettings,
  useSavePolicy,
} from "../_hooks/use-performance";
import type { AbsentMode, EffectivePolicy, PolicyUpdate, Thresholds } from "../_schemas/performance";
import { parseSubjects, validatePolicyForm } from "../_lib/policy-form";

const THRESHOLD_FIELDS: { key: keyof Thresholds; label: string; hint: string }[] = [
  { key: "attendance_high", label: "Attendance High from (%)", hint: "Student analytics: High at or above this" },
  { key: "attendance_medium", label: "Attendance Medium from (%)", hint: "Below this is Low" },
  { key: "trend_flat_pp", label: "Flat trend band (± pp)", hint: "Change within this many points = flat" },
  { key: "ptm_attendance_low", label: "PTM: attendance low below (%)", hint: "Used for Red / Amber flags" },
  { key: "ptm_falling_pp", label: "PTM: marks falling by more than (pp)", hint: "Latest half vs earlier half of tests" },
  { key: "matrix_participation_pct", label: "MATRIX: participation minimum (%)", hint: "Option B: share of member-test slots attended" },
];

function GlobalForm({ policy, onSave, saving }: { policy: EffectivePolicy; onSave: (b: PolicyUpdate) => void; saving: boolean }) {
  const [mode, setMode] = useState<AbsentMode>(policy.absent_mode);
  const [min, setMin] = useState(String(policy.min_rank_attendance_pct));
  const [subjects, setSubjects] = useState(policy.priority_subjects.join(", "));
  const [th, setTh] = useState<Record<string, string>>(
    Object.fromEntries(THRESHOLD_FIELDS.map((f) => [f.key, String(policy.thresholds[f.key])])),
  );
  const error = validatePolicyForm({ min, thresholds: th });

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (error) return;
        onSave({
          absent_mode: mode,
          min_rank_attendance_pct: Number(min),
          priority_subjects: parseSubjects(subjects),
          thresholds: Object.fromEntries(THRESHOLD_FIELDS.map((f) => [f.key, th[f.key] === "" ? null : Number(th[f.key])])),
        });
      }}
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-medium">Absent handling (academy default)</legend>
        {(["A", "B"] as const).map((m) => (
          <label key={m} className="flex cursor-pointer items-start gap-2 rounded-md border p-3 text-sm has-[:checked]:border-primary has-[:checked]:bg-primary/5">
            <input type="radio" name="mode" value={m} checked={mode === m} onChange={() => setMode(m)} className="mt-0.5" />
            <span>
              <span className="font-medium">{m === "A" ? "A — Count as 0" : "B — Exclude test"}</span>
              <span className="block text-xs text-muted-foreground">
                {m === "A"
                  ? "An absent student gets 0; the test's max marks stay in the total."
                  : "An absent test is ignored for that student; averages use attended tests only (ranked by average %)."}
              </span>
            </span>
          </label>
        ))}
        <p className="text-xs text-muted-foreground">Changing the mode never changes stored marks — only how they are calculated. Saved lists keep the mode they were made with.</p>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">
          Minimum attendance to be ranked (%, mode B)
          <Input type="number" min={0} max={100} value={min} onChange={(e) => setMin(e.target.value)} className="h-8" />
          <span className="text-xs text-muted-foreground">0 turns it off. Students below it are listed as Unranked.</span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Tie-break subject priority
          <Input value={subjects} onChange={(e) => setSubjects(e.target.value)} placeholder="Maths, Physics, Chemistry" className="h-8" />
          <span className="text-xs text-muted-foreground">Comma-separated, highest priority first.</span>
        </label>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {THRESHOLD_FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1 text-sm">
            {f.label}
            <Input
              type="number"
              min={0}
              max={100}
              value={th[f.key]}
              onChange={(e) => setTh((p) => ({ ...p, [f.key]: e.target.value }))}
              className="h-8"
            />
            <span className="text-xs text-muted-foreground">{f.hint}</span>
          </label>
        ))}
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div>
        <Button type="submit" disabled={saving || !!error}>
          {saving ? "Saving…" : "Save academy rules"}
        </Button>
      </div>
    </form>
  );
}

function OverrideForm({
  batches,
  onSave,
  saving,
}: {
  batches: { batch_id: string; batch_name: string }[];
  onSave: (batchId: string, b: PolicyUpdate) => void;
  saving: boolean;
}) {
  const [batchId, setBatchId] = useState("");
  const [mode, setMode] = useState<"" | AbsentMode>("");
  const [min, setMin] = useState("");
  const [subjects, setSubjects] = useState("");
  const error = min !== "" && (Number(min) < 0 || Number(min) > 100) ? "Minimum attendance must be 0–100." : null;
  const empty = !mode && min === "" && !subjects.trim();
  return (
    <form
      className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 lg:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        if (!batchId || error || empty) return;
        const body: PolicyUpdate = {};
        if (mode) body.absent_mode = mode;
        if (min !== "") body.min_rank_attendance_pct = Number(min);
        if (subjects.trim()) body.priority_subjects = parseSubjects(subjects);
        onSave(batchId, body);
        setBatchId("");
        setMode("");
        setMin("");
        setSubjects("");
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        Batch
        <select value={batchId} onChange={(e) => setBatchId(e.target.value)} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Batch">
          <option value="">Pick a batch…</option>
          {batches.map((b) => (
            <option key={b.batch_id} value={b.batch_id}>
              {b.batch_name}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Absent mode
        <select value={mode} onChange={(e) => setMode(e.target.value as "" | AbsentMode)} className="h-8 rounded-md border bg-background px-2 text-sm" aria-label="Absent mode">
          <option value="">Inherit</option>
          <option value="A">A — Count as 0</option>
          <option value="B">B — Exclude test</option>
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Min. attendance %
        <Input type="number" min={0} max={100} value={min} onChange={(e) => setMin(e.target.value)} placeholder="Inherit" className="h-8" />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Subject priority
        <Input value={subjects} onChange={(e) => setSubjects(e.target.value)} placeholder="Inherit" className="h-8" />
      </label>
      <Button type="submit" disabled={saving || !batchId || !!error || empty}>
        Save override
      </Button>
      {error && <p className="text-sm text-destructive sm:col-span-2 lg:col-span-5">{error}</p>}
    </form>
  );
}

function WorkflowForm({ policy, onSave, saving }: { policy: EffectivePolicy; onSave: (b: PolicyUpdate) => void; saving: boolean }) {
  const [approval, setApproval] = useState(!!policy.ptm_request_approval);
  const [days, setDays] = useState(String(policy.matrix_auto_close_days ?? 3));
  const n = Number(days);
  const error = days === "" || !Number.isInteger(n) || n < 0 || n > 31 ? "Auto-close must be a whole number of days, 0–31." : null;
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!error) onSave({ ptm_request_approval: approval, matrix_auto_close_days: n });
      }}
    >
      <h3 className="text-sm font-medium">Workflow</h3>
      <label className="flex cursor-pointer items-start gap-2 text-sm">
        <input type="checkbox" checked={approval} onChange={(e) => setApproval(e.target.checked)} className="mt-0.5" aria-label="Require approval for PTM reports" />
        <span>
          <span className="font-medium">Teachers request PTM reports; an admin approves</span>
          <span className="block text-xs text-muted-foreground">
            Off (default): teachers generate reports for their batches instantly. On: they send a request, admins are notified, and approved reports are shared with the teacher.
          </span>
        </span>
      </label>
      <label className="flex max-w-sm flex-col gap-1 text-sm">
        Close MATRIX competitions automatically after month end (days)
        <Input type="number" min={0} max={31} value={days} onChange={(e) => setDays(e.target.value)} className="h-8" aria-label="Auto-close days" />
        <span className="text-xs text-muted-foreground">
          Grace period for late test uploads. 0 = an admin or teacher closes it by hand. Teachers get a reminder when the month ends either way.
        </span>
      </label>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div>
        <Button type="submit" variant="secondary" disabled={saving || !!error}>
          {saving ? "Saving…" : "Save workflow"}
        </Button>
      </div>
    </form>
  );
}

export default function PerformanceSettingsPage() {
  const { branchId } = useBranchId();
  const toast = useToast();
  const me = usePerfMe(branchId);
  const isAdmin = !!me.data?.is_admin;
  const settings = usePolicySettings(branchId, isAdmin);
  const batches = usePerfBatches(branchId);
  const save = useSavePolicy(branchId);
  const clear = useClearBatchPolicy(branchId);
  const [removing, setRemoving] = useState<{ id: string; name: string } | null>(null);

  const available = useMemo(() => {
    const taken = new Set((settings.data?.batch_overrides ?? []).map((o) => o.batch_id));
    return (batches.data ?? []).filter((b) => !taken.has(b.batch_id));
  }, [batches.data, settings.data]);

  async function doSave(batchId: string | null, body: PolicyUpdate) {
    try {
      await save.mutateAsync({ batchId, body });
      toast.success(batchId ? "Batch override saved" : "Academy rules saved", "Every report recalculates with the new rules.");
    } catch (e) {
      toast.error("Could not save", apiErrorMessage(e, "Please check the values and try again."));
    }
  }

  if (me.data && !isAdmin) return <ErrorState title="Only an admin can change performance rules" />;
  if (settings.isError) return <ErrorState title="Could not load the rules" onRetry={() => settings.refetch()} />;
  if (!settings.data) return <TableSkeleton rows={6} />;
  const s = settings.data;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Performance rules"
        description="Absent handling and thresholds used by student analytics, compiled rank lists, PTM reports and MATRIX. Precedence: competition / list > batch > academy default."
        actions={
          <Button variant="ghost" size="sm" render={<Link href="/performance" />}>
            <ArrowLeft /> Performance
          </Button>
        }
      />
      <Card>
        <CardContent className="p-4">
          {/* key: remount with fresh values after a save */}
          <GlobalForm key={JSON.stringify(s.global)} policy={s.global} onSave={(b) => doSave(null, b)} saving={save.isPending} />
        </CardContent>
      </Card>
      <Card>
        <CardContent className="p-4">
          <WorkflowForm
            key={`${s.global.ptm_request_approval}-${s.global.matrix_auto_close_days}`}
            policy={s.global}
            onSave={(b) => doSave(null, b)}
            saving={save.isPending}
          />
        </CardContent>
      </Card>

      <div className="flex flex-col gap-3">
        <h2 className="text-sm font-medium">Batch overrides</h2>
        <Card>
          <CardContent className="p-4">
            <OverrideForm batches={available} onSave={(id, b) => doSave(id, b)} saving={save.isPending} />
          </CardContent>
        </Card>
        {s.batch_overrides.length === 0 ? (
          <p className="text-sm text-muted-foreground">No batch overrides — every batch uses the academy rules.</p>
        ) : (
          <div className="overflow-x-auto rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Batch</TableHead>
                  <TableHead>Absent mode</TableHead>
                  <TableHead className="text-right">Min. attendance</TableHead>
                  <TableHead>Subject priority</TableHead>
                  <TableHead className="w-10" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {s.batch_overrides.map((o) => (
                  <TableRow key={o.batch_id}>
                    <TableCell className="font-medium">{o.batch_name}</TableCell>
                    <TableCell>
                      {o.absent_mode ? <Badge variant="default">{o.absent_mode}</Badge> : <span className="text-xs text-muted-foreground">inherit ({o.effective.absent_mode})</span>}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {o.min_rank_attendance_pct ?? <span className="text-xs text-muted-foreground">inherit</span>}
                    </TableCell>
                    <TableCell className="text-xs">{o.priority_subjects.length ? o.priority_subjects.join(" › ") : <span className="text-muted-foreground">inherit</span>}</TableCell>
                    <TableCell>
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        aria-label={`Remove override for ${o.batch_name}`}
                        onClick={() => setRemoving({ id: o.batch_id, name: o.batch_name })}
                      >
                        <Trash2 />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title="Remove batch override?"
        description={`${removing?.name ?? "This batch"} will go back to the academy rules. Stored marks are not changed.`}
        confirmLabel="Remove override"
        destructive
        onConfirm={async () => {
          if (!removing) return;
          try {
            await clear.mutateAsync(removing.id);
            toast.success("Override removed");
          } catch (e) {
            toast.error("Could not remove", apiErrorMessage(e, "Try again."));
          }
          setRemoving(null);
        }}
      />
    </div>
  );
}
