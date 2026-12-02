"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogPopup,
  DialogTitle,
  DialogDescription,
  DialogClose,
} from "@/components/ui/dialog";
import { apiErrorMessage } from "@/lib/api-error";
import {
  WEEKDAYS,
  hmToMinutes,
  minutesToHm,
  validateWeek,
  type ShiftDay,
} from "../../_schemas/attendance-policy";

interface Props {
  /** Names shown in the description (one staff, or "N staff"). */
  targetLabel: string;
  initial: ShiftDay[];
  onSave: (days: ShiftDay[]) => Promise<void>;
  onClose: () => void;
  pending: boolean;
}

type Row = ShiftDay & { minText: string };

const FRS_EXAMPLE: ShiftDay[] = WEEKDAYS.map((_, wd) =>
  wd === 6
    ? { weekday: wd, is_weekly_off: true, shift_start: null, shift_end: null, min_work_minutes: null }
    : {
        weekday: wd,
        is_weekly_off: false,
        shift_start: wd === 5 ? "10:00" : "08:00",
        shift_end: wd === 5 ? "19:00" : "17:00",
        min_work_minutes: null,
      },
);

// Day-wise weekly shift editor (FRS §3). Mount with a `key` so each open starts
// from that staff's saved week.
export function ShiftWeekDialog({ targetLabel, initial, onSave, onClose, pending }: Props) {
  const [rows, setRows] = useState<Row[]>(() =>
    initial.map((d) => ({ ...d, minText: minutesToHm(d.min_work_minutes) })),
  );
  const [error, setError] = useState("");

  function update(wd: number, patch: Partial<Row>) {
    setRows((prev) => prev.map((r) => (r.weekday === wd ? { ...r, ...patch } : r)));
  }

  function copyMondayToWeekdays() {
    const mon = rows[0];
    setRows((prev) =>
      prev.map((r) =>
        r.weekday >= 1 && r.weekday <= 4
          ? { ...mon, weekday: r.weekday }
          : r,
      ),
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    const days: ShiftDay[] = [];
    for (const r of rows) {
      const min = r.is_weekly_off ? null : hmToMinutes(r.minText);
      if (Number.isNaN(min)) {
        setError(`${WEEKDAYS[r.weekday]}: minimum hours must look like 8:30 or 8`);
        return;
      }
      days.push({
        weekday: r.weekday,
        is_weekly_off: r.is_weekly_off,
        shift_start: r.is_weekly_off ? null : r.shift_start || null,
        shift_end: r.is_weekly_off ? null : r.shift_end || null,
        min_work_minutes: min,
      });
    }
    const invalid = validateWeek(days);
    if (invalid) {
      setError(invalid);
      return;
    }
    try {
      await onSave(days);
      onClose();
    } catch (err) {
      setError(apiErrorMessage(err, "Failed to save the shift"));
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogPopup className="sm:max-w-2xl">
        <DialogTitle>Weekly shift</DialogTitle>
        <DialogDescription>
          {`Applies to ${targetLabel}. Past days keep their old figures until you recalculate them under Attendance rules.`}
        </DialogDescription>
        <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" size="sm" onClick={copyMondayToWeekdays}>
              Copy Monday to Tue–Fri
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                setRows(FRS_EXAMPLE.map((d) => ({ ...d, minText: "" })))
              }
            >
              Use Mon–Fri 8–5, Sat 10–7, Sun off
            </Button>
          </div>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  <th className="px-2 py-2 text-left">Day</th>
                  <th className="px-2 py-2 text-left">Weekly off</th>
                  <th className="px-2 py-2 text-left">Start</th>
                  <th className="px-2 py-2 text-left">End</th>
                  <th className="px-2 py-2 text-left">Min. hours</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.weekday} className="border-t">
                    <td className="px-2 py-1.5 font-medium">{WEEKDAYS[r.weekday]}</td>
                    <td className="px-2 py-1.5">
                      <Switch
                        checked={r.is_weekly_off}
                        onCheckedChange={(v) => update(r.weekday, { is_weekly_off: v })}
                        aria-label={`${WEEKDAYS[r.weekday]} weekly off`}
                      />
                    </td>
                    <td className="px-2 py-1.5">
                      <Input
                        type="time"
                        step={60}
                        disabled={r.is_weekly_off}
                        value={r.is_weekly_off ? "" : (r.shift_start ?? "")}
                        onChange={(e) => update(r.weekday, { shift_start: e.target.value })}
                        aria-label={`${WEEKDAYS[r.weekday]} start`}
                        className="min-w-24"
                      />
                    </td>
                    <td className="px-2 py-1.5">
                      <Input
                        type="time"
                        step={60}
                        disabled={r.is_weekly_off}
                        value={r.is_weekly_off ? "" : (r.shift_end ?? "")}
                        onChange={(e) => update(r.weekday, { shift_end: e.target.value })}
                        aria-label={`${WEEKDAYS[r.weekday]} end`}
                        className="min-w-24"
                      />
                    </td>
                    <td className="px-2 py-1.5">
                      <Input
                        placeholder="e.g. 8:00"
                        disabled={r.is_weekly_off}
                        value={r.is_weekly_off ? "" : r.minText}
                        onChange={(e) => update(r.weekday, { minText: e.target.value })}
                        aria-label={`${WEEKDAYS[r.weekday]} minimum hours`}
                        className="w-24"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted-foreground">
            Minimum hours only raise a Short Hours flag — no fine, no deduction. Leave blank to skip
            the check. Overnight shifts are not supported.
          </p>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex justify-end gap-2">
            <DialogClose render={<Button type="button" variant="outline">Cancel</Button>} />
            <Button type="submit" disabled={pending}>
              {pending ? "Saving…" : "Save shift"}
            </Button>
          </div>
        </form>
      </DialogPopup>
    </Dialog>
  );
}
