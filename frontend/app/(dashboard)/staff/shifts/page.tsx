"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useBranchId, useRoles } from "@/store/user-store";
import { useRowSelection } from "@/hooks/use-row-selection";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  useCreateShiftOverride,
  useDeleteShiftOverride,
  useSetShiftWeek,
  useSetStaffType,
  useShiftOverrides,
  useStaffShifts,
} from "../_hooks/use-attendance-policy";
import {
  WEEKDAYS,
  shiftLabel,
  type ShiftDay,
  type ShiftOverride,
  type StaffShiftRow,
} from "../_schemas/attendance-policy";
import { ShiftWeekDialog } from "./_components/shift-week-dialog";
import { OverrideDialog } from "./_components/override-dialog";

function localISO(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

type Filter = "all" | "TEACHING" | "NON_TEACHING" | "unset";

export default function StaffShiftsPage() {
  const { branchId } = useBranchId();
  const { isManager } = useRoles();
  const toast = useToast();
  const shiftsQuery = useStaffShifts(branchId);
  const setWeek = useSetShiftWeek(branchId);
  const setType = useSetStaffType(branchId);
  const selection = useRowSelection();

  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  // Which staff the week dialog edits (null = closed).
  const [editing, setEditing] = useState<{ ids: string[]; label: string; week: ShiftDay[] } | null>(null);

  const today = localISO(new Date());
  const [ovStart, setOvStart] = useState(today);
  const [ovEnd, setOvEnd] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 30);
    return localISO(d);
  });
  const [ovOpen, setOvOpen] = useState(false);
  const [ovDelete, setOvDelete] = useState<ShiftOverride | null>(null);
  const overridesQuery = useShiftOverrides(branchId, ovStart, ovEnd);
  const createOverride = useCreateShiftOverride(branchId);
  const deleteOverride = useDeleteShiftOverride(branchId);

  const all = useMemo(() => shiftsQuery.data ?? [], [shiftsQuery.data]);
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return all.filter((r) => {
      if (filter === "unset" && r.configured) return false;
      if ((filter === "TEACHING" || filter === "NON_TEACHING") && r.staff_type !== filter) return false;
      if (!q) return true;
      return (
        r.name.toLowerCase().includes(q) ||
        r.emp_code.includes(q) ||
        r.department.toLowerCase().includes(q) ||
        (r.designation ?? "").toLowerCase().includes(q)
      );
    });
  }, [all, filter, search]);
  const unset = all.filter((r) => !r.configured).length;

  function openFor(targets: StaffShiftRow[]) {
    if (targets.length === 0) return;
    setEditing({
      ids: targets.map((t) => t.staff_id),
      label: targets.length === 1 ? targets[0].name : `${targets.length} selected staff`,
      week: targets[0].week,
    });
  }

  async function saveWeek(days: ShiftDay[]) {
    if (!editing) return;
    await setWeek.mutateAsync({ staff_ids: editing.ids, days });
    toast.success(`Shift saved for ${editing.label}.`);
    selection.clear();
  }

  const pageIds = rows.map((r) => r.staff_id);
  const allOn = pageIds.length > 0 && pageIds.every((id) => selection.isSelected(id));

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Staff shifts"
        description="Each staff member has a shift for every day of the week, set once and editable any time. Non-teaching staff are fined if they punch in after that day's shift start (no grace). Teachers are fined against their first lecture of the day instead; their shift decides weekly offs (comp-off) and the minimum-hours check."
        actions={
          <>
            <Button variant="secondary" size="sm" render={<Link href="/staff/attendance-rules" />}>
              Attendance rules
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/staff/exceptions" />}>
              Exceptions
            </Button>
            <Button variant="secondary" size="sm" render={<Link href="/staff" />}>
              Back to staff
            </Button>
          </>
        }
      />

      {unset > 0 && (
        <div className="rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          {unset} staff {unset === 1 ? "has" : "have"} no weekly shift saved yet — they use their old
          single shift time.{" "}
          <button className="underline" onClick={() => setFilter("unset")}>
            Show them
          </button>
        </div>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Input
          placeholder="Search name, code, department…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full sm:max-w-xs"
        />
        <select
          value={filter}
          onChange={(e) => setFilter(e.target.value as Filter)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          aria-label="Filter staff"
        >
          <option value="all">All staff</option>
          <option value="TEACHING">Teaching</option>
          <option value="NON_TEACHING">Non-teaching</option>
          <option value="unset">Shift not set</option>
        </select>
        <span className="text-sm text-muted-foreground">{rows.length} staff</span>
      </div>

      {isManager && selection.count > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2">
          <span className="text-sm font-medium">{selection.count} selected</span>
          <Button
            size="sm"
            onClick={() => openFor(all.filter((r) => selection.isSelected(r.staff_id)))}
          >
            Set weekly shift
          </Button>
          <Button variant="ghost" size="sm" onClick={selection.clear}>
            Clear
          </Button>
        </div>
      )}

      {shiftsQuery.isLoading ? (
        <TableSkeleton rows={8} />
      ) : shiftsQuery.isError ? (
        <p className="text-sm text-destructive">Failed to load shifts.</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No staff match.</p>
      ) : (
        <div className="overflow-hidden rounded-xl border ring-1 ring-foreground/10">
          <Table stickyHeader containerClassName="max-h-[65vh]">
            <TableHeader>
              <TableRow>
                {isManager && (
                  <TableHead className="w-8">
                    <input
                      type="checkbox"
                      aria-label="Select all"
                      checked={allOn}
                      onChange={() => selection.toggleAll(pageIds)}
                    />
                  </TableHead>
                )}
                <TableHead>Staff</TableHead>
                <TableHead>Type</TableHead>
                {WEEKDAYS.map((d) => (
                  <TableHead key={d} className="hidden lg:table-cell text-center">
                    {d}
                  </TableHead>
                ))}
                <TableHead className="lg:hidden">Week</TableHead>
                {isManager && <TableHead className="text-right">Action</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.staff_id}>
                  {isManager && (
                    <TableCell>
                      <input
                        type="checkbox"
                        aria-label={`Select ${r.name}`}
                        checked={selection.isSelected(r.staff_id)}
                        onChange={() => selection.toggle(r.staff_id)}
                      />
                    </TableCell>
                  )}
                  <TableCell>
                    <div className="font-medium">{r.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {r.emp_code} · {r.department}
                      {r.designation ? ` · ${r.designation}` : ""}
                    </div>
                    {!r.configured && (
                      <Badge variant="warning" className="mt-1 text-[10px]">
                        Shift not set
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    {isManager ? (
                      <select
                        value={r.staff_type}
                        aria-label={`Staff type for ${r.name}`}
                        disabled={setType.isPending}
                        onChange={(e) =>
                          setType.mutate({
                            id: r.staff_id,
                            staff_type: e.target.value as StaffShiftRow["staff_type"],
                          })
                        }
                        className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                      >
                        <option value="TEACHING">Teaching</option>
                        <option value="NON_TEACHING">Non-teaching</option>
                      </select>
                    ) : (
                      <span className="text-sm">
                        {r.staff_type === "TEACHING" ? "Teaching" : "Non-teaching"}
                      </span>
                    )}
                  </TableCell>
                  {r.week.map((d) => (
                    <TableCell
                      key={d.weekday}
                      className={`hidden lg:table-cell text-center text-xs tabular-nums ${d.is_weekly_off ? "text-muted-foreground" : ""}`}
                    >
                      {shiftLabel(d)}
                    </TableCell>
                  ))}
                  <TableCell className="lg:hidden text-xs text-muted-foreground">
                    {r.week
                      .map((d) => `${WEEKDAYS[d.weekday][0]} ${shiftLabel(d)}`)
                      .join(" · ")}
                  </TableCell>
                  {isManager && (
                    <TableCell className="text-right">
                      <Button variant="outline" size="sm" onClick={() => openFor([r])}>
                        Edit
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {/* One-day overrides */}
      <section className="flex flex-col gap-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-base font-semibold">One-day shifts</h2>
          <div className="flex flex-wrap items-center gap-2">
            <Input type="date" value={ovStart} onChange={(e) => setOvStart(e.target.value)} aria-label="From" className="w-40" />
            <Input type="date" value={ovEnd} onChange={(e) => setOvEnd(e.target.value)} aria-label="To" className="w-40" />
            {isManager && (
              <Button size="sm" onClick={() => setOvOpen(true)} disabled={all.length === 0}>
                Add one-day shift
              </Button>
            )}
          </div>
        </div>
        {overridesQuery.isLoading ? (
          <TableSkeleton rows={3} />
        ) : (overridesQuery.data ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">No one-day shifts in this period.</p>
        ) : (
          <div className="overflow-hidden rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Staff</TableHead>
                  <TableHead>Shift</TableHead>
                  <TableHead className="hidden sm:table-cell">Reason</TableHead>
                  {isManager && <TableHead className="text-right">Action</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {(overridesQuery.data ?? []).map((o) => (
                  <TableRow key={o.id}>
                    <TableCell className="tabular-nums">{o.override_date}</TableCell>
                    <TableCell>
                      {o.emp_code} · {o.name}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {o.is_weekly_off ? "Off" : `${o.shift_start}–${o.shift_end}`}
                    </TableCell>
                    <TableCell className="hidden sm:table-cell text-muted-foreground">{o.reason ?? "—"}</TableCell>
                    {isManager && (
                      <TableCell className="text-right">
                        <Button variant="ghost" size="sm" onClick={() => setOvDelete(o)}>
                          Remove
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </section>

      {editing && (
        <ShiftWeekDialog
          key={editing.ids.join(",")}
          targetLabel={editing.label}
          initial={editing.week}
          onSave={saveWeek}
          onClose={() => setEditing(null)}
          pending={setWeek.isPending}
        />
      )}
      {ovOpen && (
        <OverrideDialog
          staff={all}
          defaultDate={today}
          pending={createOverride.isPending}
          onClose={() => setOvOpen(false)}
          onSave={async (body) => {
            await createOverride.mutateAsync(body);
            toast.success("One-day shift saved.");
          }}
        />
      )}
      <ConfirmDialog
        open={!!ovDelete}
        onOpenChange={(o) => !o && setOvDelete(null)}
        title="Remove one-day shift?"
        description={
          ovDelete
            ? `${ovDelete.name} goes back to the regular shift on ${ovDelete.override_date}.`
            : ""
        }
        confirmLabel="Remove"
        destructive
        onConfirm={async () => {
          if (ovDelete) await deleteOverride.mutateAsync(ovDelete.id);
        }}
      />
    </div>
  );
}
