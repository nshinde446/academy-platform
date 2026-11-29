import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import apiClient from "@/services/api-client";
import type {
  PortalTestSummary,
  RankList,
  ScheduleTestInput,
  SubjectUploadSummary,
  TestSummary,
  TestUpdateInput,
  UploadResultSummary,
} from "../_schemas/test-portal";

export const testPortalKeys = {
  all: ["test-portal"] as const,
  tests: (branchId: string) => [...testPortalKeys.all, "tests", branchId] as const,
  ranklist: (branchId: string, testId: string) =>
    [...testPortalKeys.all, "ranklist", branchId, testId] as const,
  summary: (branchId: string) => [...testPortalKeys.all, "summary", branchId] as const,
};

// After results change, refresh both the test's rank list and the list badges.
function invalidateResults(
  qc: ReturnType<typeof useQueryClient>,
  branchId: string | undefined,
  testId: string,
) {
  if (!branchId) return;
  qc.invalidateQueries({ queryKey: testPortalKeys.ranklist(branchId, testId) });
  qc.invalidateQueries({ queryKey: testPortalKeys.summary(branchId) });
}

// Scheduled tests for the branch (paper_type TEST included). Filtered client-side
// to the OMR test-portal tests.
export function useTests(branchId: string | undefined) {
  return useQuery<TestSummary[]>({
    queryKey: testPortalKeys.tests(branchId!),
    queryFn: async () => {
      const res = await apiClient.get<TestSummary[]>("/api/v1/tests", {
        params: { branch_id: branchId, limit: 200 },
      });
      return res.data;
    },
    enabled: !!branchId,
  });
}

export function useScheduleTest(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (data: ScheduleTestInput) => {
      const res = await apiClient.post<TestSummary>("/api/v1/tests", {
        ...data,
        paper_type: "TEST",
      });
      return res.data;
    },
    onSuccess: () => {
      if (branchId) {
        qc.invalidateQueries({ queryKey: testPortalKeys.tests(branchId) });
      }
    },
  });
}

export function useUploadResult(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ testId, file }: { testId: string; file: File }) => {
      const form = new FormData();
      form.append("file", file);
      const res = await apiClient.post<UploadResultSummary>(
        `/api/v1/tests/${testId}/upload-result`,
        form,
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    onSuccess: (_data, vars) => invalidateResults(qc, branchId, vars.testId),
  });
}

// Per-subject marks CSV upload (per-subject flow) — one file per subject.
export function useUploadSubjectCsv(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      testId,
      subjectId,
      file,
    }: {
      testId: string;
      subjectId: string;
      file: File;
    }) => {
      const form = new FormData();
      form.append("file", file);
      const res = await apiClient.post<SubjectUploadSummary>(
        `/api/v1/tests/${testId}/upload-csv/${subjectId}`,
        form,
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    onSuccess: (_data, vars) => invalidateResults(qc, branchId, vars.testId),
  });
}

export function useRankList(branchId: string | undefined, testId: string | undefined) {
  return useQuery<RankList>({
    queryKey: testPortalKeys.ranklist(branchId!, testId!),
    queryFn: async () => {
      const res = await apiClient.get<RankList>(
        `/api/v1/tests/${testId}/ranklist`,
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    enabled: !!branchId && !!testId,
  });
}

// Resolve an unmatched needs-review row onto a chosen student.
export function useResolveReview(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      testId,
      reviewId,
      studentId,
    }: {
      testId: string;
      reviewId: string;
      studentId: string;
    }) => {
      const res = await apiClient.post(
        `/api/v1/tests/${testId}/review/${reviewId}/resolve`,
        { student_id: studentId },
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    onSuccess: (_data, vars) => invalidateResults(qc, branchId, vars.testId),
  });
}

// Upload an answer-key file (kept for reference; not scored against).
export function useUploadAnswerKey(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ testId, file }: { testId: string; file: File }) => {
      const form = new FormData();
      form.append("file", file);
      const res = await apiClient.post(
        `/api/v1/tests/${testId}/answer-key`,
        form,
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    onSuccess: () => {
      if (branchId) {
        qc.invalidateQueries({ queryKey: testPortalKeys.tests(branchId) });
      }
    },
  });
}

// Download a test's stored answer-key file as a blob and save it.
export function useDownloadAnswerKey(branchId: string | undefined) {
  return useMutation({
    mutationFn: async ({ testId }: { testId: string }) => {
      const res = await apiClient.get(`/api/v1/tests/${testId}/answer-key`, {
        params: { branch_id: branchId },
        responseType: "blob",
      });
      const cd = res.headers["content-disposition"] as string | undefined;
      const match = cd?.match(/filename="?([^"]+)"?/);
      const filename = match?.[1] ?? "answer-key";
      const url = URL.createObjectURL(res.data as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    },
  });
}

// Download the rank list (PDF / Excel) as a blob and save it.
export function useDownloadRankList(branchId: string | undefined) {
  return useMutation({
    mutationFn: async ({ testId, format }: { testId: string; format: "pdf" | "xlsx" }) => {
      const res = await apiClient.get(`/api/v1/tests/${testId}/ranklist/download`, {
        params: { branch_id: branchId, format },
        responseType: "blob",
      });
      const cd = res.headers["content-disposition"] as string | undefined;
      const match = cd?.match(/filename="?([^"]+)"?/);
      const filename = match?.[1] ?? `rank-list.${format}`;
      const url = URL.createObjectURL(res.data as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    },
  });
}

// Per-test result counts for the list (status badges).
export function usePortalSummary(branchId: string | undefined) {
  return useQuery<Record<string, PortalTestSummary>>({
    queryKey: testPortalKeys.summary(branchId!),
    queryFn: async () => {
      const res = await apiClient.get<PortalTestSummary[]>(
        "/api/v1/tests/portal-summary",
        { params: { branch_id: branchId } },
      );
      return Object.fromEntries(res.data.map((s) => [s.test_id, s]));
    },
    enabled: !!branchId,
  });
}

// Edit a test's name / date / totals / OMR type.
export function useUpdateTest(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ testId, data }: { testId: string; data: TestUpdateInput }) => {
      const res = await apiClient.patch<TestSummary>(`/api/v1/tests/${testId}`, data, {
        params: { branch_id: branchId },
      });
      return res.data;
    },
    onSuccess: (_data, vars) => {
      if (!branchId) return;
      qc.invalidateQueries({ queryKey: testPortalKeys.tests(branchId) });
      invalidateResults(qc, branchId, vars.testId);
    },
  });
}

// Delete one or more tests (soft delete). Reports how many failed so a partial
// failure isn't silent.
export function useDeleteTests(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (testIds: string[]) => {
      const results = await Promise.allSettled(
        testIds.map((id) =>
          apiClient.delete(`/api/v1/tests/${id}`, { params: { branch_id: branchId } }),
        ),
      );
      const failed = results.filter((r) => r.status === "rejected").length;
      if (failed === testIds.length) {
        throw (results[0] as PromiseRejectedResult).reason;
      }
      return { deleted: testIds.length - failed, failed };
    },
    onSettled: () => {
      if (!branchId) return;
      qc.invalidateQueries({ queryKey: testPortalKeys.tests(branchId) });
      qc.invalidateQueries({ queryKey: testPortalKeys.summary(branchId) });
    },
  });
}

// Wipe a test's uploaded results so it can be re-uploaded cleanly.
export function useClearResults(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ testId }: { testId: string }) => {
      const res = await apiClient.delete<{ cleared: number }>(
        `/api/v1/tests/${testId}/results`,
        { params: { branch_id: branchId } },
      );
      return res.data;
    },
    onSuccess: (_data, vars) => invalidateResults(qc, branchId, vars.testId),
  });
}

// Discard an unmatched review row without assigning it.
export function useDismissReview(branchId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ testId, reviewId }: { testId: string; reviewId: string }) => {
      await apiClient.delete(`/api/v1/tests/${testId}/review/${reviewId}`, {
        params: { branch_id: branchId },
      });
    },
    onSuccess: (_data, vars) => invalidateResults(qc, branchId, vars.testId),
  });
}
