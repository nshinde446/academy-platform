import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import apiClient from "@/services/api-client";
import type {
  AcademyAnalysis,
  CompiledRequest,
  CompiledResult,
  CompiledSaved,
  CompiledSummary,
  EffectivePolicy,
  MatrixCreate,
  MatrixDetail,
  MatrixGroupDraft,
  MatrixSummary,
  PerfJobView,
  PickerTest,
  PtmRequestView,
  PtmBatchSummary,
  PtmDetail,
  PtmEdits,
  PtmPeriod,
  PtmSummary,
  RankChange,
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

// ── Compiled rank list ─────────────────────────────────────────────────────

export const compiledKeys = {
  all: [...perfKeys.all, "compiled"] as const,
  list: (b: string) => [...compiledKeys.all, "list", b] as const,
  one: (b: string, id: string) => [...compiledKeys.all, "one", b, id] as const,
  picker: (b: string, batch: string, f: string, t: string) => [...compiledKeys.all, "picker", b, batch, f, t] as const,
};

export function useTestPicker(branchId: string | undefined, batchId: string, from: string, to: string) {
  return useQuery({
    queryKey: compiledKeys.picker(branchId ?? "", batchId, from, to),
    queryFn: async () =>
      (
        await apiClient.get<PickerTest[]>(`/api/v1/performance/batches/${batchId}/tests`, {
          params: { branch_id: branchId, ...range(from, to) },
        })
      ).data,
    enabled: !!branchId && !!batchId,
  });
}

export function useCompiledLists(branchId: string | undefined) {
  return useQuery({
    queryKey: compiledKeys.list(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<CompiledSummary[]>("/api/v1/performance/compiled", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
  });
}

export function useCompiledList(branchId: string | undefined, listId: string) {
  return useQuery({
    queryKey: compiledKeys.one(branchId ?? "", listId),
    queryFn: async () =>
      (await apiClient.get<CompiledSaved>(`/api/v1/performance/compiled/${listId}`, { params: { branch_id: branchId } }))
        .data,
    enabled: !!branchId && !!listId,
  });
}

export function useCompiledPreview(branchId: string | undefined) {
  return useMutation({
    mutationFn: async (body: CompiledRequest) =>
      (await apiClient.post<CompiledResult>("/api/v1/performance/compiled/preview", body, { params: { branch_id: branchId } }))
        .data,
  });
}

export function useSaveCompiled(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: CompiledRequest) =>
      (await apiClient.post<CompiledSaved>("/api/v1/performance/compiled", body, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: compiledKeys.all }),
  });
}

export function useRegenerateCompiled(branchId: string | undefined, listId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (apply: boolean) =>
      (
        await apiClient.post<{ changes: RankChange[]; result: CompiledResult; applied: boolean }>(
          `/api/v1/performance/compiled/${listId}/regenerate`,
          null,
          { params: { branch_id: branchId, apply } },
        )
      ).data,
    onSuccess: (d) => {
      if (d.applied) qc.invalidateQueries({ queryKey: compiledKeys.all });
    },
  });
}

export function useCompiledAction(branchId: string | undefined) {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: compiledKeys.all });
  return {
    duplicate: useMutation({
      mutationFn: async (id: string) =>
        (await apiClient.post<CompiledSaved>(`/api/v1/performance/compiled/${id}/duplicate`, null, { params: { branch_id: branchId } }))
          .data,
      onSuccess: done,
    }),
    rename: useMutation({
      mutationFn: async ({ id, name }: { id: string; name: string }) =>
        (await apiClient.patch<CompiledSaved>(`/api/v1/performance/compiled/${id}`, { name }, { params: { branch_id: branchId } }))
          .data,
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: async (id: string) => {
        await apiClient.delete(`/api/v1/performance/compiled/${id}`, { params: { branch_id: branchId } });
      },
      onSuccess: done,
    }),
  };
}

/** Download a compiled list (saved: by id; unsaved preview: by request body). */
export async function downloadCompiled(
  branchId: string,
  format: "pdf" | "xlsx",
  target: { listId: string; name: string } | { body: CompiledRequest; name: string },
) {
  const res =
    "listId" in target
      ? await apiClient.get(`/api/v1/performance/compiled/${target.listId}/export`, {
          params: { branch_id: branchId, format },
          responseType: "blob",
        })
      : await apiClient.post("/api/v1/performance/compiled/preview/export", target.body, {
          params: { branch_id: branchId, format },
          responseType: "blob",
        });
  const url = window.URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${target.name.replace(/[^A-Za-z0-9._-]+/g, "_") || "CompiledRankList"}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

/** One batch's effective policy (teachers may read it; only admins change it). */
export function useBatchPolicy(branchId: string | undefined, batchId: string) {
  return useQuery({
    queryKey: [...perfKeys.policy(branchId ?? ""), "batch", batchId],
    queryFn: async () =>
      (
        await apiClient.get<EffectivePolicy>("/api/v1/performance/policy", {
          params: { branch_id: branchId, batch_id: batchId },
        })
      ).data,
    enabled: !!branchId && !!batchId,
  });
}

// ── PTM reports ────────────────────────────────────────────────────────────

export const ptmKeys = {
  all: [...perfKeys.all, "ptm"] as const,
  list: (b: string, f: Record<string, unknown>) => [...ptmKeys.all, "list", b, f] as const,
  one: (b: string, id: string, view: string) => [...ptmKeys.all, "one", b, id, view] as const,
  summary: (b: string, batch: string, p: PtmPeriod) => [...ptmKeys.all, "summary", b, batch, p] as const,
};

export function usePtmSummary(branchId: string | undefined, batchId: string, p: PtmPeriod) {
  return useQuery({
    queryKey: ptmKeys.summary(branchId ?? "", batchId, p),
    queryFn: async () =>
      (
        await apiClient.get<PtmBatchSummary>(`/api/v1/performance/ptm/batches/${batchId}/summary`, {
          params: { branch_id: branchId, ...p },
        })
      ).data,
    enabled: !!branchId && !!batchId,
  });
}

export function usePtmList(branchId: string | undefined, f: { batch_id?: string; inbox?: boolean } = {}) {
  return useQuery({
    queryKey: ptmKeys.list(branchId ?? "", f),
    queryFn: async () =>
      (await apiClient.get<PtmSummary[]>("/api/v1/performance/ptm", { params: { branch_id: branchId, ...f } })).data,
    enabled: !!branchId,
  });
}

export function usePtmReport(branchId: string | undefined, id: string, view: "teacher" | "parent" = "teacher", enabled = true) {
  return useQuery({
    queryKey: ptmKeys.one(branchId ?? "", id, view),
    queryFn: async () =>
      (await apiClient.get<PtmDetail>(`/api/v1/performance/ptm/${id}`, { params: { branch_id: branchId, view } })).data,
    enabled: !!branchId && !!id && enabled,
  });
}

export function useGeneratePtm(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { batch_id: string; student_ids?: string[] } & PtmPeriod) =>
      (await apiClient.post<PtmSummary[]>("/api/v1/performance/ptm", body, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ptmKeys.all }),
  });
}

export function usePtmActions(branchId: string | undefined, id: string) {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ptmKeys.all });
  const params = { params: { branch_id: branchId } };
  return {
    update: useMutation({
      mutationFn: async (body: Partial<PtmEdits> & { discussed?: boolean }) =>
        (await apiClient.patch<PtmDetail>(`/api/v1/performance/ptm/${id}`, body, params)).data,
      onSuccess: done,
    }),
    regenerate: useMutation({
      mutationFn: async () => (await apiClient.post<PtmDetail>(`/api/v1/performance/ptm/${id}/regenerate`, null, params)).data,
      onSuccess: done,
    }),
    share: useMutation({
      mutationFn: async (userId: string) =>
        (await apiClient.post<PtmDetail>(`/api/v1/performance/ptm/${id}/share`, { user_id: userId }, params)).data,
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: async () => {
        await apiClient.delete(`/api/v1/performance/ptm/${id}`, params);
      },
      onSuccess: done,
    }),
  };
}

export function usePtmShareTargets(branchId: string | undefined, id: string, enabled: boolean) {
  return useQuery({
    queryKey: [...ptmKeys.all, "targets", branchId ?? "", id],
    queryFn: async () =>
      (
        await apiClient.get<{ user_id: string; name: string }[]>(`/api/v1/performance/ptm/${id}/share-targets`, {
          params: { branch_id: branchId },
        })
      ).data,
    enabled: !!branchId && !!id && enabled,
  });
}

/** One report's PDF, or several (one student per page, optional cover). */
export async function downloadPtmPdf(branchId: string, ids: string[], name: string, cover = false) {
  const res =
    ids.length === 1
      ? await apiClient.get(`/api/v1/performance/ptm/${ids[0]}/pdf`, { params: { branch_id: branchId }, responseType: "blob" })
      : await apiClient.post(
          "/api/v1/performance/ptm/pdf",
          { report_ids: ids, cover },
          { params: { branch_id: branchId }, responseType: "blob" },
        );
  const url = window.URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name.replace(/[^A-Za-z0-9._-]+/g, "_") || "PTM"}_PTM.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

// ── MATRIX competition ─────────────────────────────────────────────────────

export const matrixKeys = {
  all: [...perfKeys.all, "matrix"] as const,
  list: (b: string) => [...matrixKeys.all, "list", b] as const,
  one: (b: string, id: string) => [...matrixKeys.all, "one", b, id] as const,
};

export function useMatrixList(branchId: string | undefined) {
  return useQuery({
    queryKey: matrixKeys.list(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<MatrixSummary[]>("/api/v1/performance/matrix", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
  });
}

export function useMatrix(branchId: string | undefined, id: string) {
  return useQuery({
    queryKey: matrixKeys.one(branchId ?? "", id),
    queryFn: async () =>
      (await apiClient.get<MatrixDetail>(`/api/v1/performance/matrix/${id}`, { params: { branch_id: branchId } })).data,
    enabled: !!branchId && !!id,
    refetchInterval: (q) => (q.state.data?.state === "ACTIVE" ? 60_000 : false), // live leaderboard
  });
}

export function useMatrixTeachers(branchId: string | undefined, batchId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...matrixKeys.all, "teachers", branchId ?? "", batchId],
    queryFn: async () =>
      (
        await apiClient.get<{ user_id: string; name: string }[]>(`/api/v1/performance/matrix/teachers/${batchId}`, {
          params: { branch_id: branchId },
        })
      ).data,
    enabled: !!branchId && !!batchId && enabled,
  });
}

export function useCreateMatrix(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: MatrixCreate) =>
      (await apiClient.post<MatrixDetail>("/api/v1/performance/matrix", body, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: matrixKeys.all }),
  });
}

export function useMatrixActions(branchId: string | undefined, id: string) {
  const qc = useQueryClient();
  const params = { params: { branch_id: branchId } };
  const set = (d: MatrixDetail) => {
    qc.setQueryData(matrixKeys.one(branchId ?? "", id), d);
    qc.invalidateQueries({ queryKey: matrixKeys.list(branchId ?? "") });
  };
  const post = (path: string, body: unknown = null) => async () =>
    (await apiClient.post<MatrixDetail>(`/api/v1/performance/matrix/${id}/${path}`, body, params)).data;
  return {
    saveGroups: useMutation({
      mutationFn: async (groups: MatrixGroupDraft[]) =>
        (
          await apiClient.put<MatrixDetail>(
            `/api/v1/performance/matrix/${id}/groups`,
            { groups: groups.map((g) => ({ id: g.id, name: g.name, emoji: g.emoji, color: g.color, student_ids: g.student_ids })) },
            params,
          )
        ).data,
      onSuccess: set,
    }),
    settings: useMutation({
      mutationFn: async (body: Partial<MatrixCreate> & { name?: string }) =>
        (await apiClient.patch<MatrixDetail>(`/api/v1/performance/matrix/${id}`, body, params)).data,
      onSuccess: set,
    }),
    lock: useMutation({ mutationFn: post("lock"), onSuccess: set }),
    unlock: useMutation({ mutationFn: post("unlock"), onSuccess: set }),
    close: useMutation({ mutationFn: post("close"), onSuccess: set }),
    reopen: useMutation({
      mutationFn: async (reason: string) => post("reopen", { reason })(),
      onSuccess: set,
    }),
    lateJoiner: useMutation({
      mutationFn: async (b: { group_id: string; student_id: string }) => post("late-joiner", b)(),
      onSuccess: set,
    }),
    remove: useMutation({
      mutationFn: async () => {
        await apiClient.delete(`/api/v1/performance/matrix/${id}`, params);
      },
      onSuccess: () => qc.invalidateQueries({ queryKey: matrixKeys.all }),
    }),
  };
}

export async function fetchMatrixSuggestion(branchId: string, id: string) {
  return (
    await apiClient.get<{ groups: { name: string; emoji: string; color: string; student_ids: string[]; avg_prior_pct: number | null }[]; issues: string[]; based_on_tests?: number }>(
      `/api/v1/performance/matrix/${id}/suggest`,
      { params: { branch_id: branchId } },
    )
  ).data;
}

export async function downloadMatrixCertificate(branchId: string, id: string, groupId: string, name: string) {
  const res = await apiClient.get(`/api/v1/performance/matrix/${id}/certificate`, {
    params: { branch_id: branchId, group_id: groupId },
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `MATRIX_${name.replace(/[^A-Za-z0-9._-]+/g, "_")}_certificate.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

// ── PTM requests + background jobs ─────────────────────────────────────────

export const workflowKeys = {
  requests: (b: string) => [...ptmKeys.all, "requests", b] as const,
  jobs: (b: string) => [...ptmKeys.all, "jobs", b] as const,
  job: (b: string, id: string) => [...ptmKeys.all, "job", b, id] as const,
};

const running = (s?: string) => s === "QUEUED" || s === "RUNNING";

export function usePtmRequests(branchId: string | undefined) {
  return useQuery({
    queryKey: workflowKeys.requests(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<PtmRequestView[]>("/api/v1/performance/ptm/requests", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
  });
}

export function useCreatePtmRequest(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { batch_id: string; student_ids?: string[]; reason?: string } & PtmPeriod) =>
      (await apiClient.post<PtmRequestView>("/api/v1/performance/ptm/requests", body, { params: { branch_id: branchId } }))
        .data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ptmKeys.all }),
  });
}

export function usePtmRequestAction(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, action, note }: { id: string; action: "approve" | "reject" | "cancel"; note?: string }) =>
      (
        await apiClient.post<PtmRequestView>(
          `/api/v1/performance/ptm/requests/${id}/${action}`,
          action === "cancel" ? null : { note: note ?? null },
          { params: { branch_id: branchId } },
        )
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ptmKeys.all }),
  });
}

export function usePerfJobs(branchId: string | undefined) {
  return useQuery({
    queryKey: workflowKeys.jobs(branchId ?? ""),
    queryFn: async () =>
      (await apiClient.get<PerfJobView[]>("/api/v1/performance/ptm/jobs", { params: { branch_id: branchId } })).data,
    enabled: !!branchId,
    refetchInterval: (q) => ((q.state.data ?? []).some((j) => running(j.state)) ? 3000 : false),
  });
}

export function usePerfJob(branchId: string | undefined, id: string | null) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: workflowKeys.job(branchId ?? "", id ?? ""),
    queryFn: async () => {
      const job = (
        await apiClient.get<PerfJobView>(`/api/v1/performance/ptm/jobs/${id}`, { params: { branch_id: branchId } })
      ).data;
      if (job.state === "DONE") qc.invalidateQueries({ queryKey: ptmKeys.list(branchId ?? "", {}) });
      return job;
    },
    enabled: !!branchId && !!id,
    refetchInterval: (q) => (running(q.state.data?.state ?? "QUEUED") ? 2000 : false),
  });
}

export function useCreatePtmJob(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { batch_id: string; student_ids?: string[]; cover?: boolean } & PtmPeriod) =>
      (await apiClient.post<PerfJobView>("/api/v1/performance/ptm/jobs", body, { params: { branch_id: branchId } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: workflowKeys.jobs(branchId ?? "") }),
  });
}

export async function downloadPerfJob(branchId: string, job: Pick<PerfJobView, "id" | "file_name">) {
  const res = await apiClient.get(`/api/v1/performance/ptm/jobs/${job.id}/download`, {
    params: { branch_id: branchId },
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = job.file_name ?? "PTM.pdf";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}
