// Mirrors the shift / policy / exceptions schemas in
// backend app/modules/staff/schemas/staff_schemas.py.
import type { StaffType } from "./staff";

export interface ShiftDay {
  weekday: number; // 0 = Mon … 6 = Sun
  is_weekly_off: boolean;
  shift_start: string | null;
  shift_end: string | null;
  min_work_minutes: number | null;
}

export interface StaffShiftRow {
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  designation: string | null;
  staff_type: StaffType;
  linked_teacher: boolean;
  configured: boolean;
  week: ShiftDay[];
}

export interface ShiftOverrideCreate {
  staff_id: string;
  override_date: string;
  is_weekly_off: boolean;
  shift_start: string | null;
  shift_end: string | null;
  min_work_minutes: number | null;
  reason: string | null;
}

export interface ShiftOverride extends ShiftOverrideCreate {
  id: string;
  emp_code: string;
  name: string;
}

export interface AttendancePolicy {
  branch_id: string;
  fine_mode: "fixed" | "slab";
  fixed_fine_amount: number;
  grace_minutes: number;
  half_day_enabled: boolean;
  half_day_minutes: number;
  monthly_fine_cap: number | null;
  default_min_work_minutes: number | null;
  comp_off_non_teaching: boolean;
  duplicate_punch_seconds: number;
}

export interface RecalculateResult {
  evaluated: number;
  staff: number;
  start: string;
  end: string;
}

export interface ExceptionRow {
  date: string;
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  designation: string | null;
  staff_type: StaffType;
  shift_start: string | null;
  shift_end: string | null;
  reference_kind: "LECTURE" | "SHIFT" | null;
  reference: string | null;
  in_time: string | null;
  out_time: string | null;
  work_minutes: number;
  min_work_minutes: number | null;
  late_minutes: number;
  fine: number;
  flags: string[];
  manual_reason: string | null;
  day_status: string;
}

export interface ExceptionSummaryRow {
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  designation: string | null;
  staff_type: StaffType;
  present_days: number;
  late_days: number;
  fine_total: number;
  fine_before_cap: number;
  lecture_missed: number;
  short_hours: number;
  incomplete: number;
  comp_off: number;
  manual_punch: number;
  no_shift: number;
}

export interface ExceptionsResponse {
  start: string;
  end: string;
  rows: ExceptionRow[];
  summary: ExceptionSummaryRow[];
  totals: Record<string, number>;
  unevaluated_days: number;
  policy: {
    fine_mode: string;
    fixed_fine_amount: number;
    grace_minutes: number;
    monthly_fine_cap: number | null;
  };
}

export interface StaffCalendarDay {
  date: string;
  status: string;
  in_time: string | null;
  out_time: string | null;
  shift_start: string | null;
  shift_end: string | null;
  late_minutes: number;
  fine: number;
  flags: string[];
}

export interface StaffCalendar {
  staff_id: string;
  emp_code: string;
  name: string;
  staff_type: StaffType;
  year: number;
  month: number;
  days: StaffCalendarDay[];
  fine_total: number;
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** "08:00" + "17:00" → "8:00–17:00"; off → "Off". */
export function shiftLabel(d: ShiftDay): string {
  if (d.is_weekly_off) return "Off";
  if (!d.shift_start) return "—";
  return `${d.shift_start}–${d.shift_end ?? "?"}`;
}

/** 510 → "8:30"; null → "". */
export function minutesToHm(min: number | null | undefined): string {
  if (min == null || min === 0) return "";
  return `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;
}

/** "8:30" / "8.5"(h) / "8" → minutes; blank → null; invalid → NaN. */
export function hmToMinutes(v: string): number | null {
  const s = v.trim();
  if (!s) return null;
  const m = s.match(/^(\d{1,2})[:.](\d{2})$/);
  if (m) return Number(m[1]) * 60 + Number(m[2]);
  if (/^\d{1,2}$/.test(s)) return Number(s) * 60;
  return Number.NaN;
}

/** Client-side mirror of the server's shift-day validation. */
export function validateWeek(days: ShiftDay[]): string | null {
  for (const d of days) {
    if (d.is_weekly_off) continue;
    const name = WEEKDAYS[d.weekday];
    if (!d.shift_start) return `${name}: shift start is required`;
    if (!d.shift_end) return `${name}: shift end is required`;
    if (d.shift_end <= d.shift_start)
      return `${name}: shift end must be later than shift start`;
  }
  return null;
}
