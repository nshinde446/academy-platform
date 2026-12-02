"use client";

import { useState } from "react";
import Link from "next/link";
import { useBranchId, useRoles } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useToast } from "@/components/ui/toast";
import { apiErrorMessage } from "@/lib/api-error";
import {
  useAttendancePolicy,
  useRecalculateAttendance,
  useUpdateAttendancePolicy,
} from "../_hooks/use-attendance-policy";
import {
  hmToMinutes,
  minutesToHm,
  type AttendancePolicy,
} from "../_schemas/attendance-policy";

function localISO(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function firstOfMonth(): string {
  const d = new Date();
  return localISO(new Date(d.getFullYear(), d.getMonth(), 1));
}

export default function AttendanceRulesPage() {
  const { branchId } = useBranchId();
  const query = useAttendancePolicy(branchId);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Attendance rules"
        description="Late-fine and attendance rules for all staff. Teachers are judged on their first lecture of the day, non-teaching staff on their shift start. Changes apply to days judged from now on; use Recalculate to re-judge past days."
        actions={
          <>
            <Button variant="secondary" size="sm" render={<Link href="/staff/shifts" />}>
              Shifts
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/staff/exceptions" />}>
              Exceptions
            </Button>
          </>
        }
      />
      {query.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : query.isError || !query.data ? (
        <p className="text-sm text-destructive">Failed to load the rules.</p>
      ) : (
        <>
          {/* key → the form re-seeds after a save */}
          <PolicyForm key={JSON.stringify(query.data)} branchId={branchId} policy={query.data} />
          <RecalculateCard branchId={branchId} />
        </>
      )}
    </div>
  );
}

function PolicyForm({ branchId, policy }: { branchId?: string; policy: AttendancePolicy }) {
  const { isManager } = useRoles();
  const toast = useToast();
  const update = useUpdateAttendancePolicy(branchId);
  const [form, setForm] = useState({
    fine_mode: policy.fine_mode,
    fixed_fine_amount: String(policy.fixed_fine_amount),
    grace_minutes: String(policy.grace_minutes),
    half_day_enabled: policy.half_day_enabled,
    half_day: minutesToHm(policy.half_day_minutes),
    cap_on: policy.monthly_fine_cap != null,
    monthly_fine_cap: policy.monthly_fine_cap != null ? String(policy.monthly_fine_cap) : "",
    min_hours: minutesToHm(policy.default_min_work_minutes),
    comp_off_non_teaching: policy.comp_off_non_teaching,
    duplicate_punch_seconds: String(policy.duplicate_punch_seconds),
  });
  const [error, setError] = useState("");
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) =>
    setForm((f) => ({ ...f, [k]: v }));
  const disabled = !isManager;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    const amount = Number(form.fixed_fine_amount);
    const grace = Number(form.grace_minutes);
    const half = hmToMinutes(form.half_day);
    const minW = hmToMinutes(form.min_hours);
    const cap = form.cap_on ? Number(form.monthly_fine_cap) : null;
    const dup = Number(form.duplicate_punch_seconds);
    if (!(amount >= 0)) return setError("Fine amount must be 0 or more.");
    if (!(grace >= 0)) return setError("Grace must be 0 or more minutes.");
    if (Number.isNaN(half) || Number.isNaN(minW))
      return setError("Hours must look like 8:30 or 8.");
    if (cap != null && !(cap >= 0)) return setError("Monthly cap must be 0 or more.");
    if (!(dup >= 0)) return setError("Duplicate window must be 0 or more seconds.");
    try {
      await update.mutateAsync({
        fine_mode: form.fine_mode,
        fixed_fine_amount: amount,
        grace_minutes: grace,
        half_day_enabled: form.half_day_enabled,
        half_day_minutes: half ?? 240,
        monthly_fine_cap: cap,
        default_min_work_minutes: minW,
        comp_off_non_teaching: form.comp_off_non_teaching,
        duplicate_punch_seconds: dup,
      });
      toast.success("Attendance rules saved.");
    } catch (err) {
      setError(apiErrorMessage(err, "Failed to save the rules"));
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-5 rounded-lg border p-4">
      <h2 className="text-base font-semibold">Late fine</h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-mode">Fine type</Label>
          <select
            id="r-mode"
            disabled={disabled}
            value={form.fine_mode}
            onChange={(e) => set("fine_mode", e.target.value as "fixed" | "slab")}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          >
            <option value="fixed">Fixed amount per late day</option>
            <option value="slab">Slabs by minutes late (old rule)</option>
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-amount">Fixed fine (₹)</Label>
          <Input
            id="r-amount"
            inputMode="decimal"
            disabled={disabled || form.fine_mode !== "fixed"}
            value={form.fixed_fine_amount}
            onChange={(e) => set("fixed_fine_amount", e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-grace">Grace (minutes)</Label>
          <Input
            id="r-grace"
            inputMode="numeric"
            disabled={disabled}
            value={form.grace_minutes}
            onChange={(e) => set("grace_minutes", e.target.value)}
          />
          <span className="text-xs text-muted-foreground">0 = late even by one minute.</span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <label className="flex items-center gap-2 text-sm sm:pt-6">
          <Switch
            checked={form.cap_on}
            disabled={disabled}
            onCheckedChange={(v) => set("cap_on", v)}
            aria-label="Monthly fine cap"
          />
          Cap the fine per month
        </label>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-cap">Monthly cap (₹)</Label>
          <Input
            id="r-cap"
            inputMode="decimal"
            disabled={disabled || !form.cap_on}
            value={form.monthly_fine_cap}
            onChange={(e) => set("monthly_fine_cap", e.target.value)}
          />
        </div>
      </div>

      <h2 className="text-base font-semibold">Hours & days</h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-min">Default minimum hours</Label>
          <Input
            id="r-min"
            placeholder="blank = no check"
            disabled={disabled}
            value={form.min_hours}
            onChange={(e) => set("min_hours", e.target.value)}
          />
          <span className="text-xs text-muted-foreground">
            Used when a shift has no minimum of its own. Short Hours is a mention only.
          </span>
        </div>
        <label className="flex items-center gap-2 text-sm sm:pt-6">
          <Switch
            checked={form.half_day_enabled}
            disabled={disabled}
            onCheckedChange={(v) => set("half_day_enabled", v)}
            aria-label="Half-day rule"
          />
          Half-day rule (off for now)
        </label>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-half">Half day below (hours)</Label>
          <Input
            id="r-half"
            disabled={disabled || !form.half_day_enabled}
            value={form.half_day}
            onChange={(e) => set("half_day", e.target.value)}
          />
          <span className="text-xs text-muted-foreground">
            When on, a shorter day counts as ½ day in payroll.
          </span>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <label className="flex items-center gap-2 text-sm">
          <Switch
            checked={form.comp_off_non_teaching}
            disabled={disabled}
            onCheckedChange={(v) => set("comp_off_non_teaching", v)}
            aria-label="Comp-off for non-teaching"
          />
          Comp-off for non-teaching staff on weekly off
        </label>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-dup">Ignore repeat taps within (seconds)</Label>
          <Input
            id="r-dup"
            inputMode="numeric"
            disabled={disabled}
            value={form.duplicate_punch_seconds}
            onChange={(e) => set("duplicate_punch_seconds", e.target.value)}
          />
        </div>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}
      {isManager ? (
        <div>
          <Button type="submit" disabled={update.isPending}>
            {update.isPending ? "Saving…" : "Save rules"}
          </Button>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Only admins can change these rules.</p>
      )}
    </form>
  );
}

function RecalculateCard({ branchId }: { branchId?: string }) {
  const { isManager } = useRoles();
  const toast = useToast();
  const recalc = useRecalculateAttendance(branchId);
  const [start, setStart] = useState(firstOfMonth());
  const [end, setEnd] = useState(localISO(new Date()));
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  if (!isManager) return null;

  const days = Math.round((Date.parse(end) - Date.parse(start)) / 86400000) + 1;
  const invalid = !start || !end || days < 1 ? "Pick a valid range." : days > 62 ? "At most 62 days at a time." : "";

  return (
    <div className="flex flex-col gap-3 rounded-lg border p-4">
      <h2 className="text-base font-semibold">Recalculate past days</h2>
      <p className="text-sm text-muted-foreground">
        Changing a shift, a lecture time or these rules does not change days already recorded.
        Recalculate re-judges every staff day in the range with today&apos;s shifts, timetable and
        rules — fines, flags and payroll figures update. Manual entries keep their times.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rc-from">From</Label>
          <Input id="rc-from" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rc-to">To</Label>
          <Input id="rc-to" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
        <Button variant="outline" disabled={!!invalid || recalc.isPending} onClick={() => setConfirm(true)}>
          {recalc.isPending ? "Recalculating…" : "Recalculate"}
        </Button>
      </div>
      {(invalid || error) && <p className="text-sm text-destructive">{invalid || error}</p>}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={`Recalculate ${days} day${days === 1 ? "" : "s"}?`}
        description={`Every staff day from ${start} to ${end} is re-judged with the current shifts, timetable and rules. Fines in that period may change. A finalised payroll month is not changed until it is reopened.`}
        confirmLabel="Recalculate"
        onConfirm={async () => {
          setError("");
          try {
            const r = await recalc.mutateAsync({ start, end });
            toast.success(`Recalculated ${r.evaluated} staff days.`);
          } catch (err) {
            setError(apiErrorMessage(err, "Recalculation failed"));
          }
        }}
      />
    </div>
  );
}
