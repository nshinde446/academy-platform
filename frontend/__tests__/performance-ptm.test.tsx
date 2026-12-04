import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FlagBadge, PtmReportView } from "@/app/(dashboard)/performance/_components/ptm-report";
import { periodError, periodParams } from "@/app/(dashboard)/performance/_lib/ptm";
import type { PtmBatchSummary, PtmReportBody } from "@/app/(dashboard)/performance/_schemas/performance";

const REPORT: PtmReportBody = {
  student: { id: "s1", name: "Chirag", roll: "R-Chi", joined: null },
  batch: { id: "b1", name: "CET B1" },
  period: { from: "2026-11-01", to: "2026-11-30" },
  mode: "B",
  mode_label: "Absent Mode: B (Excluded, ranked by average %)",
  mode_note: "AB tests excluded from average.",
  standing: {
    rank: 6, status: "RANKED", of: 6, pct: 57.5, total: 115, max_applicable: 200, attended: 2, conducted: 4,
    batch_avg_pct: 72.4, top3: [{ rank: 1, name: "Diya", pct: 91 }, { rank: 2, name: "Aarav", pct: 83.75 }],
  },
  tests: [
    { test_id: "t1", name: "Test 1", date: "2026-11-03", max_marks: 100, attended: true, marks: 60, pct: 60, batch_avg_pct: 71, rank: 5, of: 5 },
    { test_id: "t3", name: "Test 3", date: "2026-11-17", max_marks: 100, attended: false, marks: null, pct: null, batch_avg_pct: 76, rank: null, of: 5 },
  ],
  compact: false,
  subjects: [],
  attendance: {
    basis: "test", pct: 50, tests_conducted: 4, tests_attended: 2, test_attendance_pct: 50, class: null,
    missed: [{ name: "Test 3", date: "2026-11-17" }],
  },
  attendance_vs_marks: {
    points: [
      { name: "Test 1", date: "2026-11-03", pct: 60, attended: true },
      { name: "Test 3", date: "2026-11-17", pct: null, attended: false },
    ],
    sentence: null,
  },
  insight: {
    status: "Declining", color: "red", code: "LOW_ATTENDANCE_FALLING",
    talking_point: "Improve attendance first, marks are expected to improve after that.",
    why: "test attendance 50% < 75% and marks -5.0 pp over 2 tests (falling).",
  },
  messages: ["No class attendance recorded for this period — test attendance is shown instead."],
  data_as_of: "2026-12-04T05:00:00Z",
  generated_by: "Admin User",
};

/** What the server sends for view=parent (already redacted). */
const PARENT: PtmReportBody = {
  ...REPORT,
  standing: { ...REPORT.standing!, top3: [{ rank: 1, pct: 91 }, { rank: 2, pct: 83.75 }] },
  insight: { status: "Declining", suggestion: "Let's plan the bus timing together." },
};

const SUMMARY: PtmBatchSummary = {
  batch: { id: "b1", name: "CET B1" },
  period: { from: "2026-11-04", to: "2026-12-04" },
  mode_label: "Absent Mode: B",
  tests: 4,
  counts: { red: 1, amber: 0, grey: 0, green: 1 },
  students: [
    { student_id: "s1", name: "Chirag", roll: null, color: "red", status: "Declining", code: "X", why: "attendance 50%", average_pct: 57.5, rank: 6, attendance_pct: 50, attendance_basis: "test", tests_attended: 2, tests_conducted: 4, latest_report: null },
    { student_id: "s2", name: "Diya", roll: null, color: "green", status: "Improving", code: "Y", why: "ok", average_pct: 91, rank: 1, attendance_pct: 100, attendance_basis: "test", tests_attended: 4, tests_conducted: 4, latest_report: null },
  ],
  warnings: [],
};

const genMut = vi.fn();
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...p }: { href: string; children?: React.ReactNode }) => (
    <a href={href} {...p}>{children}</a>
  ),
}));
vi.mock("@/store/user-store", () => ({ useBranchId: () => ({ branchId: "br1", isResolving: false }) }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }) }));
const jobMut = vi.fn();
const reqMut = vi.fn();
let me: Record<string, unknown> = {};
vi.mock("@/app/(dashboard)/performance/_hooks/use-performance", () => ({
  usePerfBatches: () => ({ data: [{ batch_id: "b1", batch_name: "CET B1", students: 2, tests: 4 }] }),
  usePtmSummary: (_b: string, batchId: string) => ({ data: batchId ? SUMMARY : undefined, isLoading: false, isError: false }),
  useGeneratePtm: () => ({ mutateAsync: genMut, isPending: false }),
  usePerfMe: () => ({ data: me }),
  useCreatePtmJob: () => ({ mutateAsync: jobMut, isPending: false }),
  useCreatePtmRequest: () => ({ mutateAsync: reqMut, isPending: false }),
  usePerfJob: () => ({ data: undefined }),
  downloadPerfJob: vi.fn(),
  downloadPtmPdf: vi.fn(),
}));

import NewPtmPage from "@/app/(dashboard)/performance/ptm/new/page";

beforeEach(() => {
  me = { is_admin: true, batch_ids: null, ptm_request_approval: false, background_from: 30 };
  jobMut.mockReset();
  reqMut.mockReset();
  genMut.mockReset();
  push.mockReset();
});

describe("ptm helpers", () => {
  it("maps period choices to API params", () => {
    expect(periodParams("1m", "", "")).toEqual({ preset: "1m" });
    expect(periodParams("custom", "2026-11-01", "2026-11-30")).toEqual({ date_from: "2026-11-01", date_to: "2026-11-30" });
  });
  it("validates custom ranges", () => {
    expect(periodError("2m", "", "")).toBeNull();
    expect(periodError("custom", "", "2026-11-30")).toMatch(/both/);
    expect(periodError("custom", "2026-12-01", "2026-11-30")).toMatch(/on or before/);
    expect(periodError("custom", "2026-01-01", "2026-11-30")).toMatch(/6 months/);
    expect(periodError("custom", "2026-11-01", "2026-11-30")).toBeNull();
  });
  it("labels flags in words, not colour alone", () => {
    render(<FlagBadge color="red" />);
    expect(screen.getByText("Needs attention")).toBeInTheDocument();
  });
});

describe("PtmReportView", () => {
  it("teacher view shows the talking point, AB, missed tests and top-3 names", () => {
    render(<PtmReportView report={REPORT} />);
    expect(screen.getByText("Talking point")).toBeInTheDocument();
    expect(screen.getByText(/Improve attendance first/)).toBeInTheDocument();
    expect(screen.getByText(/Diya/)).toBeInTheDocument();
    const row = screen.getByRole("cell", { name: "Test 3" }).closest("tr")!;
    expect(within(row).getAllByText("AB")[0]).toHaveClass("italic");
    expect(screen.getByText(/Missed tests: Test 3/)).toBeInTheDocument();
    expect(screen.getByText(/AB tests excluded from average/)).toBeInTheDocument();
  });

  it("an edited talking point replaces the suggestion in teacher view", () => {
    render(<PtmReportView report={REPORT} talkingPoint="Talk about the bus." />);
    expect(screen.getByText("Talk about the bus.")).toBeInTheDocument();
    expect(screen.queryByText(/Improve attendance first/)).not.toBeInTheDocument();
  });

  it("parent view uses the redacted payload: three numbered blocks, no names, no test table", () => {
    render(<PtmReportView report={PARENT} parent />);
    expect(screen.getByText("1. Where your child stands")).toBeInTheDocument();
    expect(screen.getByText("2. How attendance connects to marks")).toBeInTheDocument();
    expect(screen.getByText("3. What we suggest next")).toBeInTheDocument();
    expect(screen.getByText("Let's plan the bus timing together.")).toBeInTheDocument();
    expect(screen.queryByText(/Diya/)).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText(/Needs attention/)).not.toBeInTheDocument();
  });
});

describe("NewPtmPage", () => {
  it("lists students by flag and generates for the selection, opening a single report", async () => {
    const user = userEvent.setup();
    genMut.mockResolvedValue([{ id: "r1" }]);
    render(<NewPtmPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    const rows = screen.getAllByRole("row").slice(1);
    expect(within(rows[0]).getByText("Chirag")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Needs attention")).toBeInTheDocument();
    await user.click(screen.getByLabelText("Chirag"));
    await user.click(screen.getByRole("button", { name: "Generate for 1" }));
    expect(genMut).toHaveBeenCalledWith({ batch_id: "b1", student_ids: ["s1"], preset: "1m" });
    expect(push).toHaveBeenCalledWith("/performance/ptm/r1");
  });

  it("generates for the whole batch and offers a batch PDF", async () => {
    const user = userEvent.setup();
    genMut.mockResolvedValue([{ id: "r1" }, { id: "r2" }]);
    render(<NewPtmPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    await user.click(screen.getByRole("button", { name: "Generate for all 2" }));
    expect(genMut).toHaveBeenCalledWith({ batch_id: "b1", preset: "1m" });
    expect(await screen.findByRole("button", { name: /Print all/ })).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });
});

describe("NewPtmPage workflow modes", () => {
  it("sends a request instead of generating when approval is on (teacher)", async () => {
    const user = userEvent.setup();
    me = { is_admin: false, batch_ids: ["b1"], ptm_request_approval: true, background_from: 30 };
    reqMut.mockResolvedValue({ id: "q1" });
    render(<NewPtmPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    expect(screen.getByText(/asks an admin to approve PTM reports/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Request for all 2" }));
    await user.type(await screen.findByLabelText("Note for the admin (optional)"), "Saturday PTM");
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(reqMut).toHaveBeenCalledWith({ batch_id: "b1", preset: "1m", reason: "Saturday PTM" });
    expect(genMut).not.toHaveBeenCalled();
  });

  it("runs big batches as a background job with a cover page", async () => {
    const user = userEvent.setup();
    me = { is_admin: true, batch_ids: null, ptm_request_approval: false, background_from: 2 };
    jobMut.mockResolvedValue({ id: "j1" });
    render(<NewPtmPage />);
    await user.selectOptions(screen.getByLabelText("Batch"), "b1");
    await user.click(screen.getByRole("button", { name: "Generate + PDF for all 2" }));
    expect(jobMut).toHaveBeenCalledWith({ batch_id: "b1", preset: "1m", cover: true });
    expect(await screen.findByText(/Generating reports and the PDF in the background/)).toBeInTheDocument();
    expect(genMut).not.toHaveBeenCalled();
  });
});
