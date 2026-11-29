"use client";

import { useMemo, useState } from "react";
import { useBranchId, useRoles } from "@/store/user-store";
import { PageHeader } from "@/components/layout/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { useRowSelection } from "@/hooks/use-row-selection";
import {
  useDeleteTests,
  usePortalSummary,
  useRankList,
  useScheduleTest,
  useTests,
  useUpdateTest,
} from "./_hooks/use-test-portal";
import type { ScheduleTestInput, TestSummary, TestUpdateInput } from "./_schemas/test-portal";
import { ScheduleTestDialog } from "./_components/schedule-test-dialog";
import { RankList } from "./_components/rank-list";
import { TestList, fmtDate } from "./_components/test-list";
import { EditTestDialog } from "./_components/edit-test-dialog";

export default function TestPortalPage() {
  const { branchId } = useBranchId();
  const { roles } = useRoles();
  const toast = useToast();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editing, setEditing] = useState<TestSummary | null>(null);
  const [pendingDelete, setPendingDelete] = useState<string[] | null>(null);
  const selection = useRowSelection();

  // Only test creators (admins) schedule, edit or delete tests; marks-entry
  // staff (device operators, floor coordinators) upload marks on tests that
  // already exist, so they don't see actions the backend would reject.
  const canManage = roles.some((r) =>
    ["super_admin", "branch_admin", "academic_head"].includes(r),
  );

  const testsQuery = useTests(branchId);
  const summaryQuery = usePortalSummary(branchId);
  const schedule = useScheduleTest(branchId);
  const updateTest = useUpdateTest(branchId);
  const deleteTests = useDeleteTests(branchId);

  // Only offline tests (paper_type TEST) belong in the Test Portal — both the
  // OMR and the per-subject flows. Composer papers (DPP/CPP) live on Papers.
  const tests = useMemo(
    () => (testsQuery.data ?? []).filter((t) => t.paper_type === "TEST"),
    [testsQuery.data],
  );
  const selected = tests.find((t) => t.id === selectedId) ?? null;
  const deleteNames = (pendingDelete ?? [])
    .map((id) => tests.find((t) => t.id === id)?.name)
    .filter(Boolean);

  async function handleSchedule(data: ScheduleTestInput) {
    const created = await schedule.mutateAsync(data);
    toast.success("Test scheduled", data.name);
    setSelectedId(created.id);
  }

  async function handleUpdate(testId: string, data: TestUpdateInput) {
    await updateTest.mutateAsync({ testId, data });
    toast.success("Test updated", data.name);
  }

  async function handleDelete() {
    const ids = pendingDelete ?? [];
    const res = await deleteTests.mutateAsync(ids);
    ids.forEach((id) => selection.isSelected(id) && selection.toggle(id));
    if (selectedId && ids.includes(selectedId)) setSelectedId(null);
    if (res.failed) {
      toast.error("Some tests weren't deleted", `${res.deleted} deleted · ${res.failed} failed`);
    } else {
      toast.success(res.deleted === 1 ? "Test deleted" : `${res.deleted} tests deleted`);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Test Portal"
        description="Schedule offline OMR tests, upload the ZipGrade results CSV, and get an automatic rank list. Rows match students by PRN — from the ZipGrade Student ID or External ID column, whichever is in the batch."
        actions={
          canManage ? (
            <ScheduleTestDialog
              branchId={branchId}
              onSubmit={handleSchedule}
              isPending={schedule.isPending}
            />
          ) : undefined
        }
      />

      <div className="grid items-start gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
        {testsQuery.isLoading ? (
          <TableSkeleton rows={5} />
        ) : testsQuery.isError ? (
          <p className="text-sm text-destructive">Failed to load tests.</p>
        ) : (
          <TestList
            tests={tests}
            summary={summaryQuery.data}
            selectedId={selectedId}
            onSelect={setSelectedId}
            canManage={canManage}
            selection={selection}
            deleting={deleteTests.isPending}
            onEdit={setEditing}
            onDelete={setPendingDelete}
          />
        )}

        <div className="min-w-0">
          {!selected ? (
            <Card size="sm">
              <CardContent>
                <p className="text-sm text-muted-foreground">
                  Select a test to upload its results and view the rank list.
                </p>
              </CardContent>
            </Card>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="min-w-0 break-words text-base font-semibold">{selected.name}</h2>
                <span className="text-xs text-muted-foreground">
                  {fmtDate(selected.scheduled_at)} · {selected.total_marks} marks
                </span>
                {selected.omr_type && <Badge variant="secondary">{selected.omr_type}</Badge>}
                {canManage && (
                  <span className="ml-auto flex gap-1">
                    <Button size="sm" variant="outline" onClick={() => setEditing(selected)}>
                      Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-destructive"
                      onClick={() => setPendingDelete([selected.id])}
                    >
                      Delete
                    </Button>
                  </span>
                )}
              </div>
              <RankList branchId={branchId} test={selected} />
            </div>
          )}
        </div>
      </div>

      {editing && (
        <EditTestLoader
          key={editing.id}
          branchId={branchId}
          test={editing}
          onClose={() => setEditing(null)}
          onSubmit={(data) => handleUpdate(editing.id, data)}
        />
      )}

      <ConfirmDialog
        open={pendingDelete !== null}
        onOpenChange={(o) => !o && setPendingDelete(null)}
        title={deleteNames.length === 1 ? "Delete this test?" : `Delete ${deleteNames.length} tests?`}
        description={`${deleteNames.slice(0, 5).join(", ")}${
          deleteNames.length > 5 ? ` and ${deleteNames.length - 5} more` : ""
        } will be removed from the Test Portal along with their rank lists. This is a soft delete — an admin can restore it if needed.`}
        confirmLabel="Delete"
        destructive
        onConfirm={handleDelete}
      />
    </div>
  );
}

// The edit form needs the test's per-subject totals, which live on its rank
// list (usually already cached). Render the form once they're known so its
// initial state is right.
function EditTestLoader({
  branchId,
  test,
  onClose,
  onSubmit,
}: {
  branchId: string | undefined;
  test: TestSummary;
  onClose: () => void;
  onSubmit: (data: TestUpdateInput) => Promise<void>;
}) {
  const rl = useRankList(branchId, test.id);
  if (rl.isLoading) return null;
  return (
    <EditTestDialog
      test={test}
      subjects={rl.data?.subjects ?? []}
      open
      onOpenChange={(o) => !o && onClose()}
      onSubmit={onSubmit}
    />
  );
}
