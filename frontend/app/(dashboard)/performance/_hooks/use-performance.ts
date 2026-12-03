import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import apiClient from "@/services/api-client";
import type {
  AcademyAnalysis,
  BatchAnalysis,
  PerfBatch,
  PerfMe,
  PolicySettings,
  PolicyUpdate,
  StudentHit,
  StudentProfile,
} from "../_schemas/performance";

export const perfKeys = {
  all: ["performance"] as const,
  me: (b: string) => [...perfKeys.all, "me", b] as const,
  batches: (b: string) => [...perfKeys.all, "batches", b] as const,
  search: (b: string, q: string) => [...perfKeys.all, "search", b, q] as const,
  student: (b: string, id: string, f: string, t: string) => [...perfKeys.all, "student", b, id, f, t] as const,
  batch: (b: string, id: string, f: string, t: string) => [...perfKeys.all, "batch", b, id, f, t] as const,
  academy: (b: string, f: string, t: string) => [...perfKeys.all, "academy", b, f, t] as const,
  policy: (b: string) => [...perfKeys.all, "policy", b] as const,
};

function range(from: string, to: string) {
  return { ...(from ? { date_from: from } : {}), ...(to ? { date_to: to } : {}) };
}

export function usePerfMe(branchId: string | undefined) {
  return useQuery({
    queryKey: perfKeys.me(branchId ?? ""),
    queryFn: async () => (await apiClient.get<PerfMe>("/api/v1/performance/me", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
    staleTime: 5 * 60_000,
  });
}

export function usePerfBatches(branchId: string | undefined) {
  return useQuery({
    queryKey: perfKeys.batches(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<PerfBatch[]>("/api/v1/performance/batches", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
  });
}

export function useStudentSearch(branchId: string | undefined, q: string) {
  return useQuery({
    queryKey: perfKeys.search(branchId ?? "", q),
    queryFn: async () =>
      (await apiClient.get<StudentHit[]>("/api/v1/performance/students/search", { params: { branch_id: branchId, q } }))
        .data,
    enabled: !!branchId && q.trim().length >= 2,
    placeholderData: keepPreviousData,
  });
}

export function useStudentProfile(branchId: string | undefined, studentId: string, from: string, to: string) {
  return useQuery({
    queryKey: perfKeys.student(branchId ?? "", studentId, from, to),
    queryFn: async () =>
      (
        await apiClient.get<StudentProfile>(`/api/v1/performance/students/${studentId}`, {
          params: { branch_id: branchId, ...range(from, to) },
        })
      ).data,
    enabled: !!branchId && !!studentId,
    placeholderData: keepPreviousData,
  });
}

export function useBatchAnalysis(branchId: string | undefined, batchId: string, from: string, to: string) {
  return useQuery({
    queryKey: perfKeys.batch(branchId ?? "", batchId, from, to),
    queryFn: async () =>
      (
        await apiClient.get<BatchAnalysis>(`/api/v1/performance/batches/${batchId}`, {
          params: { branch_id: branchId, ...range(from, to) },
        })
      ).data,
    enabled: !!branchId && !!batchId,
    placeholderData: keepPreviousData,
  });
}

export function useAcademyAnalysis(branchId: string | undefined, from: string, to: string, enabled = true) {
  return useQuery({
    queryKey: perfKeys.academy(branchId ?? "", from, to),
    queryFn: async () =>
      (
        await apiClient.get<AcademyAnalysis>("/api/v1/performance/academy", {
          params: { branch_id: branchId, ...range(from, to) },
        })
      ).data,
    enabled: !!branchId && enabled,
    placeholderData: keepPreviousData,
  });
}

export function usePolicySettings(branchId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: perfKeys.policy(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<PolicySettings>("/api/v1/performance/policy", { params: { branch_id: branchId } })).data,
    enabled: !!branchId && enabled,
  });
}

/** Save global (batchId null) or a batch override; invalidates every view so
 *  figures recalculate with the new mode. */
export function useSavePolicy(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ batchId, body }: { batchId: string | null; body: PolicyUpdate }) =>
      (
        await apiClient.put<PolicySettings>(
          batchId ? `/api/v1/performance/policy/batches/${batchId}` : "/api/v1/performance/policy/global",
          body,
          { params: { branch_id: branchId } },
        )
      ).data,
    onSuccess: (data) => {
      qc.setQueryData(perfKeys.policy(branchId ?? ""), data);
      qc.invalidateQueries({ queryKey: perfKeys.all });
    },
  });
}

export function useClearBatchPolicy(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (batchId: string) =>
      (
        await apiClient.delete<PolicySettings>(`/api/v1/performance/policy/batches/${batchId}`, {
          params: { branch_id: branchId },
        })
      ).data,
    onSuccess: (data) => {
      qc.setQueryData(perfKeys.policy(branchId ?? ""), data);
      qc.invalidateQueries({ queryKey: perfKeys.all });
    },
  });
}
