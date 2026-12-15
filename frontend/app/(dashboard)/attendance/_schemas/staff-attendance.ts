// Staff day-register row — one staff member's attendance for a single day,
// mirroring the student ClassroomRegisterRow but for the staff biometric path.
export interface StaffDayRegisterRow {
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  in_time: string | null;
  out_time: string | null;
  work_minutes: number;
  ot_minutes: number;
  status: string;
  missed_signoff: boolean;
  // Manual-entry audit trail (PDF3). entry_type: "BIOMETRIC" | "MANUAL" | null
  // (no entry yet). marked_by is "Name (Role)" for a manual entry, else null.
  entry_type: string | null;
  marked_by: string | null;
  marked_at: string | null;
  manual_reason?: string | null;
  // Attendance policy (Staff Attendance & Late Fine FRS).
  staff_type?: "TEACHING" | "NON_TEACHING";
  shift_start?: string | null;
  shift_end?: string | null;
  reference_kind?: "LECTURE" | "SHIFT" | null;
  reference?: string | null;
  late_minutes?: number;
  fine?: number;
  // HR review (prior intimation spec): the fine before a waiver + KEEP/WAIVE.
  fine_original?: number;
  fine_decision?: "KEEP" | "WAIVE" | null;
  flags?: string[];
  // The staff member's advance notice of late arrival for this day.
  intimation?: { expected_arrival: string; reason: string } | null;
  // Early-leave notice for the day (DOC-20261212 §4.2); expected_arrival = leaving time.
  early_leave?: { expected_arrival: string; reason: string } | null;
}

// Manager hand-enters a staff In Time (and optionally Out Time) when the device
// missed the punch. Times are "HH:MM" (24h), branch-local.
export interface StaffManualMarkRequest {
  staff_id: string;
  day: string;
  in_time: string;
  out_time: string | null;
  /** Mandatory (FRS §4.1): why the punch is being added by hand. */
  reason: string;
}
