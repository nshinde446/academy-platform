import { Suspense } from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BarChart, LineChart } from "@/app/(dashboard)/performance/_components/charts";
import { DataWarnings, pctText } from "@/app/(dashboard)/performance/_components/shared";
import { parseSubjects, validatePolicyForm } from "@/app/(dashboard)/performance/_lib/policy-form";
import type { BatchAnalysis, PolicySettings } from "@/app/(dashboard)/performance/_schemas/performance";

const POLICY = {
  absent_mode: "B" as const,
  mode_label: "Absent Mode: B (Excluded, ranked by average %)",
  min_rank_attendance_pct: 50,
  priority_subjects: [],
  thresholds: {
    attendance_high: 85,
    attendance_medium: 70,
    trend_flat_pp: 3,
    ptm_attendance_low: 75,
    ptm_falling_pp: 5,
    matrix_participation_pct: 60,
  },
  sources: { absent_mode: "default" },
  mode_source_label: "from default",
};

const BATCH: BatchAnalysis = {
  batch: { id: "b1", name: "CET B1" },
  period: { from: "2026-11-01", to: "2026-11-30" },
  policy: POLICY,
  kpis: {
    students: 2,
    tests: 2,
    avg_pct: 74.4,
    attendance_pct: 75,
    topper: { student_id: "s1", name: "Diya", pct: 91 },
    lowest: { student_id: "s2", name: "Chirag", pct: 57.5 },
  },
  tests: [
    { test_id: "t1", name: "Test 1", date: "2026-11-03", max_marks: 100, conducted: 2, attended: 2, attendance_pct: 100, avg_pct: 75, topper: { student_id: "s1", name: "Diya", pct: 90, marks: 90 }, lowest: { student_id: "s2", name: "Chirag", pct: 60, marks: 60 } },
    { test_id: "t2", name: "Test 2", date: "2026-11-10", max_marks: 100, conducted: 2, attended: 1, attendance_pct: 50, avg_pct: 88, topper: { student_id: "s1", name: "Diya", pct: 88, marks: 88 }, lowest: { student_id: "s1", name: "Diya", pct: 88, marks: 88 } },
  ],
  subjects: [],
  strongest_subject: null,
  weakest_subject: null,
  tests_without_subject_marks: 2,
  distribution: [
    { band: "0-25", count: 0 },
    { band: "25-50", count: 0 },
    { band: "50-75", count: 1 },
    { band: "75-100", count: 1 },
  ],
  students: [
    { student_id: "s1", name: "Diya", roll: "R1", conducted: 2, attended: 2, attendance_pct: 100, avg_pct: 89, latest_pct: 88, trend: "flat", attendance_band: "High" },
    { student_id: "s2", name: "Chirag", roll: "R2", conducted: 2, attended: 1, attendance_pct: 50, avg_pct: 60, latest_pct: null, trend: null, attendance_band: "Low" },
  ],
  warnings: [{ test_id: "v1", test_name: "FPT void", date: "2026-11-20", reason: "Everyone is marked absent — results were probably not uploaded", rows: 2 }],
};

const SETTINGS: PolicySettings = {
  global: POLICY,
  defaults: { absent_mode: "B", min_rank_attendance_pct: 50, thresholds: POLICY.thresholds },
  batch_overrides: [],
};

let isAdmin = true;
const savePolicy = vi.fn();

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("from=2026-11-01&to=2026-11-30"),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/performance/batches/b1",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...p }: { href: string; children?: React.ReactNode }) => (
    <a href={href} {...p}>{children}</a>
  ),
}));
vi.mock("@/store/user-store", () => ({
  useBranchId: () => ({ branchId: "br1", isResolving: false }),
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }),
}));
vi.mock("@/app/(dashboard)/performance/_hooks/use-performance", () => ({
  useBatchAnalysis: () => ({ data: BATCH, isError: false }),
  usePerfMe: () => ({ data: { is_admin: isAdmin, batch_ids: isAdmin ? null : ["b1"] } }),
  usePerfBatches: () => ({ data: [{ batch_id: "b1", batch_name: "CET B1", students: 2, tests: 2 }] }),
  usePolicySettings: () => ({ data: SETTINGS, isError: false }),
  useSavePolicy: () => ({ mutateAsync: savePolicy, isPending: false }),
  useClearBatchPolicy: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

import BatchPerformancePage from "@/app/(dashboard)/performance/batches/[batchId]/page";
import PerformanceSettingsPage from "@/app/(dashboard)/performance/settings/page";

beforeEach(() => {
  isAdmin = true;
  savePolicy.mockReset();
});

describe("chart kit", () => {
  it("draws AB for absent tests instead of a zero, and No data when empty", () => {
    const { container, rerender } = render(
      <LineChart ariaLabel="t" labels={["T1", "T2", "T3"]} series={[{ name: "Test %", values: [60, null, 70] }]} />,
    );
    expect(screen.getByText("AB")).toBeInTheDocument();
    // two separate runs of one point each -> no polyline joins across the gap
    expect(container.querySelectorAll("polyline")).toHaveLength(0);
    rerender(<LineChart ariaLabel="t" labels={[]} series={[{ name: "x", values: [] }]} />);
    expect(screen.getByText("No data")).toBeInTheDocument();
  });

  it("renders grouped bars with a legend for several series", () => {
    render(
      <BarChart ariaLabel="b" categories={["A", "B"]} groups={[{ name: "Physics", values: [50, 60] }, { name: "Chemistry", values: [70, null] }]} />,
    );
    expect(screen.getByText("Physics")).toBeInTheDocument();
    expect(screen.getByText("Chemistry")).toBeInTheDocument();
  });
});

describe("helpers", () => {
  it("formats percentages with N/A for missing", () => {
    expect(pctText(57.5)).toBe("57.5%");
    expect(pctText(null)).toBe("N/A");
  });
  it("parses subject priority and validates thresholds", () => {
    expect(parseSubjects(" Maths, Physics ,, Chemistry")).toEqual(["Maths", "Physics", "Chemistry"]);
    expect(validatePolicyForm({ min: "50", thresholds: { attendance_high: "85", attendance_medium: "70" } })).toBeNull();
    expect(validatePolicyForm({ min: "150", thresholds: {} })).toMatch(/0 and 100/);
    expect(validatePolicyForm({ min: "50", thresholds: { attendance_high: "60", attendance_medium: "70" } })).toMatch(/Medium/);
  });
  it("lists left-out tests with the reason", () => {
    render(<DataWarnings warnings={BATCH.warnings} />);
    expect(screen.getByText(/1 test is left out/)).toBeInTheDocument();
    expect(screen.getByText("FPT void")).toBeInTheDocument();
  });
});

describe("BatchPerformancePage", () => {
  it("shows KPIs, the mode, AB for an absent latest test, and links students with the period", async () => {
    // React's use() reads a thenable synchronously once it is tagged fulfilled.
    const params = Object.assign(Promise.resolve({ batchId: "b1" }), {
      status: "fulfilled",
      value: { batchId: "b1" },
    });
    render(
      <Suspense fallback="loading">
        <BatchPerformancePage params={params} />
      </Suspense>,
    );
    expect(await screen.findByText("CET B1")).toBeInTheDocument();
    expect(screen.getByText(/Absent Mode: B/)).toBeInTheDocument();
    expect(screen.getByText(/1 test is left out/)).toBeInTheDocument();
    const chirag = screen.getAllByText("Chirag").find((el) => el.tagName === "A")!;
    expect(chirag).toHaveAttribute("href", "/performance/students/s2?from=2026-11-01&to=2026-11-30");
    const row = chirag.closest("tr")!;
    expect(within(row).getByText("AB")).toBeInTheDocument();
    expect(within(row).getByText("1/2")).toBeInTheDocument();
  });
});

describe("PerformanceSettingsPage", () => {
  it("blocks non-admins", () => {
    isAdmin = false;
    render(<PerformanceSettingsPage />);
    expect(screen.getByText(/Only an admin/)).toBeInTheDocument();
  });

  it("saves the academy rules with the chosen mode", async () => {
    const user = userEvent.setup();
    render(<PerformanceSettingsPage />);
    await user.click(screen.getByLabelText(/A — Count as 0/));
    await user.click(screen.getByRole("button", { name: "Save academy rules" }));
    expect(savePolicy).toHaveBeenCalledWith(
      expect.objectContaining({ batchId: null, body: expect.objectContaining({ absent_mode: "A", min_rank_attendance_pct: 50 }) }),
    );
  });

  it("disables save when Medium is above High", async () => {
    const user = userEvent.setup();
    render(<PerformanceSettingsPage />);
    const medium = screen.getByLabelText(/Attendance Medium from/);
    await user.clear(medium);
    await user.type(medium, "90");
    expect(screen.getByText(/Medium must not be above High/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save academy rules" })).toBeDisabled();
  });
});
