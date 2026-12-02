import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import apiClient from "@/services/api-client";

// ── types (mirror backend payroll schemas) ──────────────────────────────────

export interface PayrollConfig {
  payroll_enabled: boolean;
  holiday_treatment: string;
  allow_half_day: boolean;
  carry_forward_cap: number;
  carry_forward_expiry_months: number;
  allow_payout: boolean;
  allow_negative_balance: boolean;
  unapproved_shortfall: string;
  request_raiser_roles: string[];
  request_approver_role: string;
  allow_manager_approver: boolean;
  prorate_on_join_leave: boolean;
  prorate_rounding: number;
  /** Go-live month "YYYY-MM"; earlier months are practice (preview only). */
  payroll_start_month: string | null;
  /** Weekly off days, Python weekday numbers (Mon=0 … Sun=6). */
  weekly_off_days: number[];
}

export interface Holiday {
  id: string;
  holiday_date: string;
  title: string;
  kind: string;
  credit_days: number;
}

export interface MonthCalendar {
  days_in_month: number;
  weekly_offs: number;
  weekly_off_names: string[];
  holidays: number;
  suggested_required: number;
}

export interface MonthSettings {
  year: number;
  month: number;
  required_days: number;
  /** Per staff-type targets; null = use required_days. */
  required_days_teaching?: number | null;
  required_days_non_teaching?: number | null;
  lifecycle: "OPEN" | "CLOSED" | "LOCKED" | "NOT_SET";
  notes: string | null;
  holidays: Holiday[];
  calendar?: MonthCalendar | null;
  practice?: boolean;
  payroll_start?: string | null;
}

export interface MonthCheckItem {
  level: "error" | "warning";
  code: string;
  message: string;
}

export interface MonthChecks {
  year: number;
  month: number;
  can_close: boolean;
  items: MonthCheckItem[];
  low_attendance: number;
  pending_requests: number;
}

export type StatusTone = "good" | "warn" | "danger" | "muted";

export interface ReportRow {
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  designation?: string | null;
  /** TEACHING | NON_TEACHING — decides required days + how late was judged. */
  staff_type?: "TEACHING" | "NON_TEACHING";
  late_days?: number;
  comp_off_days?: number;
  flag_counts?: Record<string, number>;
  required_days: number;
  present_days: number;
  half_days: number;
  paid_leave_days: number;
  net_days: number;
  balance_in: number;
  balance_out: number;
  /** Extra-days movement this month = balance_out − balance_in (client Point 1). */
  balance_change: number;
  uncovered_days: number;
  deferred_days: number;
  late_fine_total: number;
  makeup_days: number;
  effective_required: number;
  /** Plain-language status + the arithmetic behind it (backend explain_service). */
  status_code: string;
  status_label: string;
  status_tone: StatusTone;
  explanation: string[];
  /** Draft month still running: judged on progress so far (to as_of). */
  in_progress?: boolean;
  as_of?: string | null;
  elapsed_working_days?: number;
  total_working_days?: number;
  expected_so_far?: number;
  credited_so_far?: number;
}

export interface CalendarDay {
  date: string;
  kind: "present" | "late" | "half" | "holiday" | "weekly_off" | "absent" | "none";
  note: string | null;
}

export interface StaffMonthDetail {
  year: number;
  month: number;
  lifecycle: string;
  practice: boolean;
  row: ReportRow;
  days: CalendarDay[];
}

export interface StaffMonthHistory {
  year: number;
  month: number;
  label: string;
  status_code: string;
  status_label: string;
  status_tone: StatusTone;
  present_days: number;
  required_days: number;
  balance_out: number;
  summary: string;
}

// ── opening balances (client Point 1) ────────────────────────────────────────

export interface OpeningBalanceRow {
  staff_id: string;
  emp_code: string;
  name: string;
  department: string;
  opening_balance: number;
}

export interface OpeningBalancesResponse {
  effective_year: number;
  effective_month: number;
  locked: boolean;
  rows: OpeningBalanceRow[];
}

export interface OpeningBalanceImportRow {
  staff_id: string;
  emp_code: string;
  name: string;
  opening_balance: number;
}

export interface OpeningBalanceImportResult {
  matched: OpeningBalanceImportRow[];
  unmatched: string[];
}

export interface ReportResponse {
  year: number;
  month: number;
  lifecycle: string;
  practice?: boolean;
  payroll_start?: string | null;
  in_progress?: boolean;
  as_of?: string | null;
  rows: ReportRow[];
  totals: {
    staff_count: number;
    present_days: number;
    uncovered_days: number;
    late_fine_total: number;
    needs_attention?: number;
    late_days?: number;
    comp_off_days?: number;
    teaching_count?: number;
    non_teaching_count?: number;
  };
}

export interface LedgerRow {
  year: number;
  month: number;
  seq: number;
  entry_type: string;
  days: number;
  running_balance: number;
  note: string | null;
  created_by: string | null;
  created_at: string | null;
  description?: string;
}

export interface LedgerResponse {
  staff_id: string;
  emp_code: string;
  name: string;
  current_balance: number;
  months?: StaffMonthHistory[];
  rows: LedgerRow[];
}

export interface ExtraDayRequestDto {
  id: string;
  staff_id: string;
  source_year: number;
  source_month: number;
  target_year: number;
  target_month: number;
  shortfall_days: number;
  request_status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED" | "EXPIRED";
  requested_by: string;
  decided_by: string | null;
  note: string | null;
}

export const payrollKeys = {
  all: ["payroll"] as const,
  config: () => [...payrollKeys.all, "config"] as const,
  months: (b: string, y?: number) => [...payrollKeys.all, "months", b, y ?? "all"] as const,
  month: (b: string, y: number, m: number) => [...payrollKeys.all, "month", b, y, m] as const,
  report: (b: string, y: number, m: number, d?: string, s?: string) =>
    [...payrollKeys.all, "report", b, y, m, d ?? "", s ?? ""] as const,
  ledger: (b: string, s: string) => [...payrollKeys.all, "ledger", b, s] as const,
  requests: (b: string, status?: string) =>
    [...payrollKeys.all, "requests", b, status ?? "all"] as const,
};

// ── config ───────────────────────────────────────────────────────────────────

export function usePayrollConfig(enabled = true) {
  return useQuery<PayrollConfig>({
    queryKey: payrollKeys.config(),
    queryFn: async () => (await apiClient.get<PayrollConfig>("/api/v1/payroll/config")).data,
    enabled,
  });
}

/**
 * Whether payroll is switched on (the module is dormant until then). Pass
 * `active = false` to skip the fetch entirely (e.g. for roles that never see
 * payroll), in which case it resolves to false.
 */
export function usePayrollEnabled(active = true): boolean {
  const { data } = usePayrollConfig(active);
  return active && !!data?.payroll_enabled;
}

export interface DepartmentLite {
  id: string;
  name: string;
}

export interface StaffLite {
  id: string;
  emp_code: string;
  first_name: string;
  last_name: string;
}

/** Staff list for the request raiser's staff picker (reuses the staff endpoint). */
export function usePayrollStaff(branchId: string | undefined) {
  return useQuery<StaffLite[]>({
    queryKey: [...payrollKeys.all, "staff", branchId ?? ""],
    queryFn: async () =>
      (await apiClient.get<StaffLite[]>("/api/v1/staff", {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId,
  });
}

/** Departments for the report filter (reuses the staff module's endpoint). */
export function usePayrollDepartments(branchId: string | undefined) {
  return useQuery<DepartmentLite[]>({
    queryKey: [...payrollKeys.all, "departments", branchId ?? ""],
    queryFn: async () =>
      (await apiClient.get<DepartmentLite[]>("/api/v1/staff/departments", {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId,
  });
}

export function useUpdatePayrollConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (changes: Partial<PayrollConfig>) =>
      (await apiClient.put<PayrollConfig>("/api/v1/payroll/config", changes)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

// ── month setup ───────────────────────────────────────────────────────────────

export function useMonth(branchId: string | undefined, year: number, month: number) {
  return useQuery<MonthSettings>({
    queryKey: payrollKeys.month(branchId!, year, month),
    queryFn: async () =>
      (await apiClient.get<MonthSettings>(`/api/v1/payroll/months/${year}/${month}`, {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId,
  });
}

export function useMonths(branchId: string | undefined, year?: number) {
  return useQuery<MonthSettings[]>({
    queryKey: payrollKeys.months(branchId!, year),
    queryFn: async () =>
      (await apiClient.get<MonthSettings[]>("/api/v1/payroll/months", {
        params: { branch_id: branchId, year },
      })).data,
    enabled: !!branchId,
  });
}

export function useUpsertMonth(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: {
      year: number; month: number; required_days: number; notes?: string | null; reason?: string | null;
      required_days_teaching?: number | null; required_days_non_teaching?: number | null;
    }) =>
      (await apiClient.put<MonthSettings>(`/api/v1/payroll/months/${v.year}/${v.month}`, {
        required_days: v.required_days, notes: v.notes ?? null, reason: v.reason ?? null,
        required_days_teaching: v.required_days_teaching ?? null,
        required_days_non_teaching: v.required_days_non_teaching ?? null,
      }, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useAddHoliday(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { year: number; month: number; holiday_date: string; title: string; kind: string; credit_days: number }) =>
      (await apiClient.post<MonthSettings>(`/api/v1/payroll/months/${v.year}/${v.month}/holidays`, {
        holiday_date: v.holiday_date, title: v.title, kind: v.kind, credit_days: v.credit_days,
      }, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useRemoveHoliday(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { year: number; month: number; holidayId: string }) =>
      (await apiClient.delete<MonthSettings>(
        `/api/v1/payroll/months/${v.year}/${v.month}/holidays/${v.holidayId}`,
        { params: { branch_id: branchId } },
      )).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useMonthLifecycle(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { year: number; month: number; verb: "close" | "lock" | "reopen"; reason?: string | null }) =>
      (await apiClient.post<MonthSettings>(`/api/v1/payroll/months/${v.year}/${v.month}/${v.verb}`, {
        reason: v.reason ?? null,
      }, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

// ── fresh start ───────────────────────────────────────────────────────────────

export interface FreshStartSummary {
  start_year: number;
  start_month: number;
  months_cleared: string[];
  staff_reset: number;
  requests_cancelled: number;
  blocked_by: string[];
}

export function useFreshStartPreview(
  branchId: string | undefined,
  year: number,
  month: number,
  enabled: boolean,
) {
  return useQuery<FreshStartSummary>({
    queryKey: [...payrollKeys.all, "fresh-start", branchId ?? "", year, month],
    queryFn: async () =>
      (await apiClient.get<FreshStartSummary>("/api/v1/payroll/fresh-start/preview", {
        params: { branch_id: branchId, year, month },
      })).data,
    enabled: !!branchId && enabled,
  });
}

export function useFreshStart(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { year: number; month: number; reason: string }) =>
      (await apiClient.post<FreshStartSummary>("/api/v1/payroll/fresh-start", {
        start_year: v.year, start_month: v.month, reason: v.reason,
      }, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

// ── report + ledger ────────────────────────────────────────────────────────────

export function usePayrollReport(
  branchId: string | undefined,
  year: number,
  month: number,
  departmentId?: string,
  staffId?: string,
) {
  return useQuery<ReportResponse>({
    queryKey: payrollKeys.report(branchId!, year, month, departmentId, staffId),
    queryFn: async () =>
      (await apiClient.get<ReportResponse>("/api/v1/payroll/report", {
        params: {
          branch_id: branchId, year, month,
          department_id: departmentId || undefined, staff_id: staffId || undefined,
        },
      })).data,
    enabled: !!branchId,
  });
}

export function useLedger(branchId: string | undefined, staffId: string | undefined) {
  return useQuery<LedgerResponse>({
    queryKey: payrollKeys.ledger(branchId!, staffId!),
    queryFn: async () =>
      (await apiClient.get<LedgerResponse>(`/api/v1/payroll/staff/${staffId}/ledger`, {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId && !!staffId,
  });
}

export function useStaffMonth(
  branchId: string | undefined,
  staffId: string | undefined,
  year: number,
  month: number,
) {
  return useQuery<StaffMonthDetail>({
    queryKey: [...payrollKeys.all, "staff-month", branchId ?? "", staffId ?? "", year, month],
    queryFn: async () =>
      (await apiClient.get<StaffMonthDetail>(`/api/v1/payroll/staff/${staffId}/month`, {
        params: { branch_id: branchId, year, month },
      })).data,
    enabled: !!branchId && !!staffId,
  });
}

export function useMonthChecks(
  branchId: string | undefined,
  year: number,
  month: number,
  enabled = true,
) {
  return useQuery<MonthChecks>({
    queryKey: [...payrollKeys.all, "checks", branchId ?? "", year, month],
    queryFn: async () =>
      (await apiClient.get<MonthChecks>(`/api/v1/payroll/months/${year}/${month}/checks`, {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId && enabled,
  });
}

// ── opening balances ─────────────────────────────────────────────────────────

export function useOpeningBalances(
  branchId: string | undefined,
  year: number,
  month: number,
) {
  return useQuery<OpeningBalancesResponse>({
    queryKey: [...payrollKeys.all, "opening-balances", branchId ?? "", year, month],
    queryFn: async () =>
      (await apiClient.get<OpeningBalancesResponse>("/api/v1/payroll/opening-balances", {
        params: { branch_id: branchId, year, month },
      })).data,
    enabled: !!branchId,
  });
}

export function useSetOpeningBalances(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: {
      effective_year: number;
      effective_month: number;
      entries: { staff_id: string; balance: number }[];
    }) =>
      (await apiClient.put<{ written: number }>("/api/v1/payroll/opening-balances", v, {
        params: { branch_id: branchId },
      })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useImportOpeningBalances(branchId: string | undefined) {
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await apiClient.post<OpeningBalanceImportResult>(
        "/api/v1/payroll/opening-balances/import",
        form,
        { params: { branch_id: branchId } },
      )).data;
    },
  });
}

// ── extra-day requests ─────────────────────────────────────────────────────

export interface RequestHistoryRow {
  from_status: string | null;
  to_status: string;
  changed_by: string | null;
  note: string | null;
  changed_at: string | null;
}

export function useRequests(branchId: string | undefined, status?: string) {
  return useQuery<ExtraDayRequestDto[]>({
    queryKey: payrollKeys.requests(branchId!, status),
    queryFn: async () =>
      (await apiClient.get<ExtraDayRequestDto[]>("/api/v1/payroll/requests", {
        params: { branch_id: branchId, status: status || undefined },
      })).data,
    enabled: !!branchId,
  });
}

export function useRaiseRequest(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { staff_id: string; source_year: number; source_month: number; shortfall_days: number; note?: string }) =>
      (await apiClient.post<ExtraDayRequestDto>("/api/v1/payroll/requests", v, {
        params: { branch_id: branchId },
      })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useDecideRequest(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { id: string; verb: "approve" | "reject" | "cancel"; note?: string }) =>
      (await apiClient.post<ExtraDayRequestDto>(`/api/v1/payroll/requests/${v.id}/${v.verb}`, {
        note: v.note ?? null,
      }, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: payrollKeys.all }),
  });
}

export function useRequestHistory(branchId: string | undefined, requestId: string | undefined) {
  return useQuery<RequestHistoryRow[]>({
    queryKey: [...payrollKeys.all, "history", branchId ?? "", requestId ?? ""],
    queryFn: async () =>
      (await apiClient.get<RequestHistoryRow[]>(`/api/v1/payroll/requests/${requestId}/history`, {
        params: { branch_id: branchId },
      })).data,
    enabled: !!branchId && !!requestId,
  });
}

/** Trigger a browser download of the report or ledger export. */
export async function downloadPayroll(path: string, params: Record<string, string>) {
  const qs = new URLSearchParams(params).toString();
  const res = await apiClient.get(`${path}?${qs}`, { responseType: "blob" });
  const disposition = res.headers["content-disposition"] as string | undefined;
  const filename = disposition?.match(/filename="?([^"]+)"?/)?.[1] ?? "payroll";
  const url = window.URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}
