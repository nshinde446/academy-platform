import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import apiClient from "@/services/api-client";
import { staffKeys } from "./use-staff";
import type {
  AttendancePolicy,
  ExceptionsResponse,
  RecalculateResult,
  ShiftDay,
  ShiftOverride,
  ShiftOverrideCreate,
  StaffCalendar,
  StaffShiftRow,
} from "../_schemas/attendance-policy";

export const policyKeys = {
  all: ["staff-policy"] as const,
  shifts: (b: string) => [...policyKeys.all, "shifts", b] as const,
  overrides: (b: string, s: string, e: string) =>
    [...policyKeys.all, "overrides", b, s, e] as const,
  policy: (b: string) => [...policyKeys.all, "policy", b] as const,
  exceptions: (b: string, s: string, e: string, t: string) =>
    [...policyKeys.all, "exceptions", b, s, e, t] as const,
  calendar: (b: string, staff: string, y: number, m: number) =>
    [...policyKeys.all, "calendar", b, staff, y, m] as const,
};

export function useStaffShifts(branchId: string | undefined) {
  return useQuery({
    queryKey: policyKeys.shifts(branchId ?? ""),
    queryFn: async () =>
      (
        await apiClient.get<StaffShiftRow[]>("/api/v1/staff/shifts", {
          params: { branch_id: branchId },
        })
      ).data,
    enabled: !!branchId,
  });
}

export function useSetShiftWeek(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { staff_ids: string[]; days: ShiftDay[] }) =>
      (
        await apiClient.put<StaffShiftRow[]>("/api/v1/staff/shifts", body, {
          params: { branch_id: branchId },
        })
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: policyKeys.all }),
  });
}

export function useShiftOverrides(
  branchId: string | undefined,
  start: string,
  end: string,
) {
  return useQuery({
    queryKey: policyKeys.overrides(branchId ?? "", start, end),
    queryFn: async () =>
      (
        await apiClient.get<ShiftOverride[]>("/api/v1/staff/shift-overrides", {
          params: { branch_id: branchId, start, end },
        })
      ).data,
    enabled: !!branchId && !!start && !!end && start <= end,
  });
}

export function useCreateShiftOverride(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: ShiftOverrideCreate) =>
      (
        await apiClient.post<ShiftOverride>("/api/v1/staff/shift-overrides", body, {
          params: { branch_id: branchId },
        })
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: policyKeys.all }),
  });
}

export function useDeleteShiftOverride(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      await apiClient.delete(`/api/v1/staff/shift-overrides/${id}`, {
        params: { branch_id: branchId },
      });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: policyKeys.all }),
  });
}

export function useAttendancePolicy(branchId: string | undefined) {
  return useQuery({
    queryKey: policyKeys.policy(branchId ?? ""),
    queryFn: async () =>
      (
        await apiClient.get<AttendancePolicy>("/api/v1/staff/attendance-policy", {
          params: { branch_id: branchId },
        })
      ).data,
    enabled: !!branchId,
  });
}

export function useUpdateAttendancePolicy(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Partial<Omit<AttendancePolicy, "branch_id">>) =>
      (
        await apiClient.put<AttendancePolicy>(
          "/api/v1/staff/attendance-policy",
          body,
          { params: { branch_id: branchId } },
        )
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: policyKeys.all }),
  });
}

export function useRecalculateAttendance(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { start: string; end: string; staff_ids?: string[] }) =>
      (
        await apiClient.post<RecalculateResult>(
          "/api/v1/staff/attendance/recalculate",
          body,
          { params: { branch_id: branchId } },
        )
      ).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: policyKeys.all });
      qc.invalidateQueries({ queryKey: ["staff-attendance"] });
    },
  });
}

export function useStaffExceptions(
  branchId: string | undefined,
  start: string,
  end: string,
  staffType: string,
) {
  return useQuery({
    queryKey: policyKeys.exceptions(branchId ?? "", start, end, staffType),
    queryFn: async () =>
      (
        await apiClient.get<ExceptionsResponse>("/api/v1/staff/exceptions", {
          params: {
            branch_id: branchId,
            start,
            end,
            staff_type: staffType || undefined,
          },
        })
      ).data,
    enabled: !!branchId && !!start && !!end && start <= end,
  });
}

export function useStaffCalendar(
  branchId: string | undefined,
  staffId: string,
  year: number,
  month: number,
) {
  return useQuery({
    queryKey: policyKeys.calendar(branchId ?? "", staffId, year, month),
    queryFn: async () =>
      (
        await apiClient.get<StaffCalendar>(`/api/v1/staff/${staffId}/calendar`, {
          params: { branch_id: branchId, year, month },
        })
      ).data,
    enabled: !!branchId && !!staffId,
  });
}

/** Staff type lives on the staff record; reuse the staff list cache. */
export function useSetStaffType(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      staff_type,
    }: {
      id: string;
      staff_type: "TEACHING" | "NON_TEACHING";
    }) => {
      await apiClient.patch(
        `/api/v1/staff/${id}`,
        { staff_type },
        { params: { branch_id: branchId } },
      );
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: policyKeys.all });
      qc.invalidateQueries({ queryKey: staffKeys.all });
    },
  });
}
