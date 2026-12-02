"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogPopup,
  DialogTitle,
  DialogDescription,
  DialogClose,
} from "@/components/ui/dialog";
import { apiErrorMessage } from "@/lib/api-error";
import { hmToMinutes, type ShiftOverrideCreate, type StaffShiftRow } from "../../_schemas/attendance-policy";

interface Props {
  staff: StaffShiftRow[];
  defaultDate: string;
  onSave: (body: ShiftOverrideCreate) => Promise<void>;
  onClose: () => void;
  pending: boolean;
}

// One-day shift for a single date (FRS §3 "One-Day Override", scenario N10).
export function OverrideDialog({ staff, defaultDate, onSave, onClose, pending }: Props) {
  const [staffId, setStaffId] = useState("");
  const [day, setDay] = useState(defaultDate);
  const [off, setOff] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [minText, setMinText] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!staffId) return setError("Pick a staff member.");
    if (!day) return setError("Pick a date.");
    if (!off) {
      if (!start || !end) return setError("Enter the start and end time.");
      if (end <= start) return setError("End must be later than start.");
    }
    const min = off ? null : hmToMinutes(minText);
    if (Number.isNaN(min)) return setError("Minimum hours must look like 8:30 or 8.");
    try {
      await onSave({
        staff_id: staffId,
        override_date: day,
        is_weekly_off: off,
        shift_start: off ? null : start,
        shift_end: off ? null : end,
        min_work_minutes: min,
        reason: reason.trim() || null,
      });
      onClose();
    } catch (err) {
      setError(apiErrorMessage(err, "Failed to save the override"));
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogPopup>
        <DialogTitle>One-day shift</DialogTitle>
        <DialogDescription>
          Replaces the regular shift for one date only. An existing override for the same staff and
          date is replaced.
        </DialogDescription>
        <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <Label htmlFor="ov-staff">Staff</Label>
            <select
              id="ov-staff"
              value={staffId}
              onChange={(e) => setStaffId(e.target.value)}
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
            >
              <option value="">Select staff…</option>
              {staff.map((s) => (
                <option key={s.staff_id} value={s.staff_id}>
                  {s.emp_code} · {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1">
              <Label htmlFor="ov-date">Date</Label>
              <Input id="ov-date" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
            </div>
            <label className="flex items-center gap-2 pt-6 text-sm">
              <Switch checked={off} onCheckedChange={setOff} aria-label="Off day" />
              Make this an off day
            </label>
          </div>
          {!off && (
            <div className="grid grid-cols-3 gap-3">
              <div className="flex flex-col gap-1">
                <Label htmlFor="ov-start">Start</Label>
                <Input id="ov-start" type="time" step={60} value={start} onChange={(e) => setStart(e.target.value)} />
              </div>
              <div className="flex flex-col gap-1">
                <Label htmlFor="ov-end">End</Label>
                <Input id="ov-end" type="time" step={60} value={end} onChange={(e) => setEnd(e.target.value)} />
              </div>
              <div className="flex flex-col gap-1">
                <Label htmlFor="ov-min">Min. hours</Label>
                <Input id="ov-min" placeholder="8:00" value={minText} onChange={(e) => setMinText(e.target.value)} />
              </div>
            </div>
          )}
          <div className="flex flex-col gap-1">
            <Label htmlFor="ov-reason">Reason (optional)</Label>
            <Input id="ov-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Exam duty, event…" />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex justify-end gap-2">
            <DialogClose render={<Button type="button" variant="outline">Cancel</Button>} />
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </div>
        </form>
      </DialogPopup>
    </Dialog>
  );
}
