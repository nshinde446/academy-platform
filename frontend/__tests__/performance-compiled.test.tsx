import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CompiledResultView } from "@/app/(dashboard)/performance/_components/compiled-result";
import { defaultListName, selectionError, selectionSummary } from "@/app/(dashboard)/performance/_lib/compiled";
import type { CompiledResult, PickerTest } from "@/app/(dashboard)/performance/_schemas/performance";

const PICKER: PickerTest[] = [
  { test_id: "t1", name: "Test 1", date: "2026-11-03", max_marks: 100, results: 6, attended: 6, subjects: [], void_reason: null },
  { test_id: "t2", name: "Test 2", date: "2026-11-10", max_marks: 100, results: 6, attended: 5, subjects: [], void_reason: null },
  { test_id: "t3", name: "FPT void", date: "2026-11-20", max_marks: 200, results: 6, attended: 0, subjects: [], void_reason: "Everyone is marked absent — results were probably not uploaded" },
];

const RESULT: CompiledResult = {
  batch: { id: "b1", name: "CET B1" },
  tests: [
    { test_id: "t1", name: "Test 1", date: "2026-11-03", max_marks: 100, subjects: [{ subject: "Maths", max: 100 }] },
    { test_id: "t2", name: "Test 2", date: "2026-11-10", max_marks: 100, subjects: [{ subject: "Maths", max: 100 }] },
  ],
  excluded_tests: [],
  period: { from: "2026-11-03", to: "2026-11-10" },
  mode: "B",
  mode_label: "Absent Mode: B (Excluded, ranked by average %)",
  mode_source: "batch",
  min_rank_attendance_pct: 60,
  priority_subjects: ["Maths"],
  tie_break: "Ties broken by: priority subject %…",
  normalised: false,
  total_max: 200,
  generated_at: "2026-12-04T05:00:00Z",
  generated_by: "Admin User",
  engine_version: "1",
  overall: [
    { rank: 1, status: "RANKED", student_id: "s1", name: "Diya", roll: "R1", cells: [{ state: "OK", marks: 90 }, { state: "OK", marks: 88 }], total: 178, max_applicable: 200, pct: 89, attended: 2, conducted: 2, remarks: null, tie_break: null },
    { rank: 2, status: "RANKED", student_id: "s2", name: "Bhavna", roll: "R2", cells: [{ state: "OK", marks: 70 }, { state: "AB" }], total: 70, max_applicable: 100, pct: 70, attended: 1, conducted: 2, remarks: null, tie_break: null },
    { rank: null, status: "UNRANKED", student_id: "s3", name: "Ghost", roll: null, cells: [{ state: "AB" }, { state: "AB" }], total: 0, max_applicable: 0, pct: null, attended: 0, conducted: 2, remarks: "No tests attended", tie_break: null },
  ],
  subjects: [
    {
      subject: "Maths",
      tests: ["t1", "t2"],
      rows: [{ rank: 1, status: "RANKED", student_id: "s2", name: "Bhavna", roll: "R2", cells: [{ state: "OK", marks: 95 }, { state: "AB" }], total: 95, max_applicable: 100, pct: 95, attended: 1, conducted: 2, remarks: null, tie_break: null }],
    },
  ],
};

let isAdmin = false;
const previewMut = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...p }: { href: string; children?: React.ReactNode }) => (
    <a href={href} {...p}>{children}</a>
  ),
}));
vi.mock("@/store/user-store", () => ({ useBranchId: () => ({ branchId: "br1", isResolving: false }) }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }) }));
vi.mock("@/app/(dashboard)/performance/_hooks/use-performance", () => ({
  usePerfMe: () => ({ data: { is_admin: isAdmin, batch_ids: ["b1"] } }),
  usePerfBatches: () => ({ data: [{ batch_id: "b1", batch_name: "CET B1", students: 6, tests: 3 }] }),
  useBatchPolicy: () => ({ data: { absent_mode: "B", mode_label: "Absent Mode: B" } }),
  useTestPicker: () => ({ data: PICKER, isLoading: false }),
  useCompiledPreview: () => ({ mutateAsync: previewMut, reset: vi.fn(), isPending: false, data: undefined }),
  useSaveCompiled: () => ({ mutateAsync: vi.fn(), isPending: false }),
  downloadCompiled: vi.fn(),
}));

import NewCompiledListPage from "@/app/(dashboard)/performance/compiled/new/page";

beforeEach(() => {
  isAdmin = false;
  previewMut.mockReset();
});

describe("compiled helpers", () => {
  it("summarises the live selection", () => {
    expect(selectionSummary(PICKER, new Set(["t1", "t2"])).text).toBe("2 tests, 200 marks");
    expect(selectionSummary(PICKER, new Set(["t1"])).text).toBe("1 test, 100 marks");
  });
  it("blocks fewer than 2 tests", () => {
    expect(selectionError(0)).toMatch(/Tick/);
    expect(selectionError(1)).toMatch(/at least 2/);
    expect(selectionError(2)).toBeNull();
  });
  it("suggests a list name from batch and month", () => {
    expect(defaultListName("CET B1", "2026-11-01")).toBe("CET B1 - November 2026");
    expect(defaultListName("", "2026-11-01")).toBe("");
  });
});

describe("CompiledResultView", () => {
  it("shows the mode, AB in italics, unranked with reason, and subject tabs", async () => {
    const user = userEvent.setup();
    render(<CompiledResultView result={RESULT} />);
    expect(screen.getByText(/Absent Mode: B/)).toBeInTheDocument();
    expect(screen.getByText(/Ranked only if ≥ 60%/)).toBeInTheDocument();
    const bhavna = screen.getByText("Bhavna").closest("tr")!;
    expect(within(bhavna).getByText("AB")).toHaveClass("italic");
    const ghost = screen.getByText("Ghost").closest("tr")!;
    expect(within(ghost).getByText("Unranked")).toBeInTheDocument();
    expect(within(ghost).getByText("No tests attended")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /Average %/ })).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Maths" }));
    expect(screen.queryByText("Diya")).not.toBeInTheDocument();
    expect(screen.getAllByText("95").length).toBeGreaterThan(0);
  });
});

describe("NewCompiledListPage", () => {
  it("lets a teacher pick tests (void ones disabled) but not change the mode", async () => {
    const user = userEvent.setup();
    render(<NewCompiledListPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    expect(screen.getByLabelText("Absent mode")).toBeDisabled();
    expect(screen.getByText("Set by the admin")).toBeInTheDocument();
    expect(screen.getByLabelText("FPT void")).toBeDisabled();

    const generate = screen.getByRole("button", { name: "Generate" });
    await user.click(screen.getByLabelText("Test 1"));
    expect(screen.getByText("1 test, 100 marks")).toBeInTheDocument();
    expect(generate).toBeDisabled();
    await user.click(screen.getByLabelText("Test 2"));
    expect(screen.getByText("2 tests, 200 marks")).toBeInTheDocument();
    await user.click(generate);
    expect(previewMut).toHaveBeenCalledWith(
      expect.objectContaining({ batch_id: "b1", test_ids: ["t1", "t2"], absent_mode: "B" }),
    );
  });

  it("lets an admin switch the mode for this list", async () => {
    isAdmin = true;
    const user = userEvent.setup();
    render(<NewCompiledListPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    await user.selectOptions(screen.getByLabelText("Absent mode"), "A");
    await user.click(screen.getByRole("button", { name: "Select all with results" }));
    await user.click(screen.getByRole("button", { name: "Generate" }));
    expect(previewMut).toHaveBeenCalledWith(expect.objectContaining({ absent_mode: "A", test_ids: ["t1", "t2"] }));
  });
});
