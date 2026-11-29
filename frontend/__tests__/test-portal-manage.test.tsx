import { describe, it, expect, vi } from "vitest";
import { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRowSelection } from "@/hooks/use-row-selection";
import { TestList } from "@/app/(dashboard)/test-portal/_components/test-list";
import { EditTestDialog } from "@/app/(dashboard)/test-portal/_components/edit-test-dialog";
import {
  testStatus,
  type PortalTestSummary,
  type TestSummary,
} from "@/app/(dashboard)/test-portal/_schemas/test-portal";

function mkTest(id: string, name: string, date: string, extra: Partial<TestSummary> = {}): TestSummary {
  return {
    id, name, paper_type: "TEST", batch_id: "b1", batch_ids: ["b1"],
    subject_id: "s1", subject_ids: ["s1"], scheduled_at: date, total_marks: 50,
    question_type: "NA", omr_type: "50Q", answer_key_file: null, test_status: "SCHEDULED",
    ...extra,
  };
}

const TESTS = [
  mkTest("t1", "FPT-4 IMPULSE", "2026-11-26T00:00:00Z"),
  mkTest("t2", "FPT-4 IMPULSE MATHS", "2026-11-27T00:00:00Z"),
  mkTest("t3", "Unit Test 2", "2026-10-01T00:00:00Z"),
];

const SUMMARY: Record<string, PortalTestSummary> = {
  t1: { test_id: "t1", appeared: 100, absent: 5, needs_review: 2 },
  t2: { test_id: "t2", appeared: 98, absent: 7, needs_review: 0 },
};

function Harness({
  canManage = true,
  onEdit = vi.fn(),
  onDelete = vi.fn(),
}: {
  canManage?: boolean;
  onEdit?: (t: TestSummary) => void;
  onDelete?: (ids: string[]) => void;
}) {
  const selection = useRowSelection();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  return (
    <TestList
      tests={TESTS}
      summary={SUMMARY}
      selectedId={selectedId}
      onSelect={setSelectedId}
      canManage={canManage}
      selection={selection}
      deleting={false}
      onEdit={onEdit}
      onDelete={onDelete}
    />
  );
}

describe("testStatus", () => {
  it("derives awaiting / review / ready from the result counts", () => {
    expect(testStatus(undefined)).toBe("awaiting");
    expect(testStatus({ test_id: "x", appeared: 0, absent: 0, needs_review: 0 })).toBe("awaiting");
    expect(testStatus(SUMMARY.t1)).toBe("review");
    expect(testStatus(SUMMARY.t2)).toBe("ready");
  });
});

describe("Test Portal TestList", () => {
  it("lists newest first with a status badge per test", () => {
    render(<Harness />);
    const items = screen.getAllByRole("listitem");
    expect(within(items[0]).getByText("FPT-4 IMPULSE MATHS")).toBeInTheDocument();
    expect(within(items[0]).getByText("Results ready")).toBeInTheDocument();
    expect(within(items[1]).getByText("Needs review")).toBeInTheDocument();
    expect(within(items[2]).getByText("Awaiting results")).toBeInTheDocument();
  });

  it("filters by search text and by status", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(screen.getByRole("searchbox", { name: /search tests/i }), "maths");
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    await user.clear(screen.getByRole("searchbox", { name: /search tests/i }));
    await user.click(screen.getByRole("button", { name: "Awaiting" }));
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(1);
    expect(within(items[0]).getByText("Unit Test 2")).toBeInTheDocument();
  });

  it("bulk-deletes only the explicitly selected tests", async () => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    render(<Harness onDelete={onDelete} />);
    await user.click(screen.getByRole("checkbox", { name: "Select FPT-4 IMPULSE" }));
    await user.click(screen.getByRole("checkbox", { name: "Select Unit Test 2" }));
    expect(screen.getByText("2 tests selected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /delete selected/i }));
    expect(onDelete).toHaveBeenCalledWith(["t1", "t3"]);
  });

  it("offers edit and delete from each row's menu", async () => {
    const onEdit = vi.fn();
    const onDelete = vi.fn();
    const user = userEvent.setup();
    render(<Harness onEdit={onEdit} onDelete={onDelete} />);
    await user.click(screen.getByRole("button", { name: "Actions for Unit Test 2" }));
    await user.click(await screen.findByRole("menuitem", { name: /edit details/i }));
    expect(onEdit).toHaveBeenCalledWith(TESTS[2]);
    await user.click(screen.getByRole("button", { name: "Actions for Unit Test 2" }));
    await user.click(await screen.findByRole("menuitem", { name: /delete test/i }));
    expect(onDelete).toHaveBeenCalledWith(["t3"]);
  });

  it("hides selection and actions from marks-entry staff", () => {
    render(<Harness canManage={false} />);
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /actions for/i })).not.toBeInTheDocument();
  });
});

describe("Test Portal EditTestDialog", () => {
  it("saves name, date, OMR type and total for an OMR test", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const onOpenChange = vi.fn();
    const user = userEvent.setup();
    render(
      <EditTestDialog test={TESTS[0]} subjects={[]} open onOpenChange={onOpenChange} onSubmit={onSubmit} />,
    );
    const name = screen.getByLabelText("Test name");
    await user.clear(name);
    await user.type(name, "FPT-4 Integrated");
    const total = screen.getByLabelText("Total marks");
    await user.clear(total);
    await user.type(total, "100");
    await user.click(screen.getByRole("button", { name: /save changes/i }));
    expect(onSubmit).toHaveBeenCalledWith({
      name: "FPT-4 Integrated",
      scheduled_at: new Date("2026-11-26").toISOString(),
      total_marks: 100,
      omr_type: "50Q",
    });
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("edits per-subject totals instead of a single total", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(
      <EditTestDialog
        test={TESTS[0]}
        subjects={[
          { subject_id: "phy", subject_name: "Physics", total_marks: 50 },
          { subject_id: "mat", subject_name: "Maths", total_marks: 100 },
        ]}
        open
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    expect(screen.queryByLabelText("Total marks")).not.toBeInTheDocument();
    const phy = screen.getByLabelText("Physics");
    await user.clear(phy);
    await user.type(phy, "60");
    await user.click(screen.getByRole("button", { name: /save changes/i }));
    expect(onSubmit.mock.calls[0][0].subject_totals).toEqual({ phy: 60, mat: 100 });
  });

  it("validates and shows the server error without closing", async () => {
    const onSubmit = vi.fn().mockRejectedValue({
      response: { data: { error: { message: "No access to this branch" } } },
    });
    const onOpenChange = vi.fn();
    const user = userEvent.setup();
    render(
      <EditTestDialog test={TESTS[0]} subjects={[]} open onOpenChange={onOpenChange} onSubmit={onSubmit} />,
    );
    await user.clear(screen.getByLabelText("Test name"));
    await user.click(screen.getByRole("button", { name: /save changes/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Test name is required");
    expect(onSubmit).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Test name"), "X");
    await user.click(screen.getByRole("button", { name: /save changes/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No access to this branch");
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });
});
