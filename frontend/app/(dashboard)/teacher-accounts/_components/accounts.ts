// Staff portal accounts for EVERY department (teachers, office, housekeeping,
// security, …). Shared types + the pure filter used by the page.

export interface StaffAccountRow {
  staff_id: string;
  employee_code: string;
  name: string;
  department_id: string | null;
  department: string | null;
  staff_type: string | null;
  has_account: boolean;
  /** none | active | locked | disabled | must_change_password */
  status: string;
  last_login_at: string | null;
}

export const STATUS_LABEL: Record<string, string> = {
  none: "No account",
  active: "Active",
  locked: "Locked",
  disabled: "Disabled",
  must_change_password: "Must change password",
};

export const STATUS_FILTERS = [
  "all",
  "none",
  "active",
  "must_change_password",
  "locked",
  "disabled",
];

/** Rows matching the department / status / search filters. */
export function filterAccounts(
  rows: StaffAccountRow[],
  dept: string,
  status: string,
  search: string,
): StaffAccountRow[] {
  const q = search.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (dept === "all" || (r.department ?? "—") === dept) &&
      (status === "all" || r.status === status) &&
      (!q ||
        r.employee_code?.toLowerCase().includes(q) ||
        r.name.toLowerCase().includes(q)),
  );
}
