import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within, fireEvent } from "@testing-library/react";
import PayrollReportPage from "@/app/(dashboard)/payroll/page";
import type { ReportResponse, ReportRow } from "@/hooks/use-payroll";

const reportMock = vi.fn();
const deptsMock = vi.fn();

vi.mock("@/store/user-store", () => ({
  useBranchId: () => ({ branchId: "br1" }),
}));

vi.mock("@/hooks/use-payroll", () => ({
  usePayrollReport: (...a: unknown[]) => reportMock(...a),
  usePayrollDepartments: (...a: unknown[]) => deptsMock(...a),
  downloadPayroll: vi.fn(),
}));

function row(over: Partial<ReportRow>): ReportRow {
  return {
    staff_id: "s1", emp_code: "91000", name: "Asha Rao", department: "MSA-Teachers",
    required_days: 26, present_days: 27, half_days: 0, paid_leave_days: 0,
    net_days: 1, balance_in: 0, balance_out: 1, balance_change: 1, uncovered_days: 0,
    deferred_days: 0, late_fine_total: 0, makeup_days: 0, effective_required: 26,
    status_code: "extra", status_label: "1 day extra, banked", status_tone: "good",
    explanation: ["Required: 26 days.", "Worked: 27 days.", "Result: 1 day extra."],
    ...over,
  };
}

function setReport(over: Partial<ReportResponse> & { isLoading?: boolean; isError?: boolean }) {
  const data: ReportResponse = {
    year: 2026, month: 6, lifecycle: over.lifecycle ?? "OPEN",
    practice: over.practice ?? false, payroll_start: over.payroll_start ?? null,
    in_progress: over.in_progress ?? false, as_of: over.as_of ?? null,
    rows: over.rows ?? [],
    totals: over.totals ?? { staff_count: 0, present_days: 0, uncovered_days: 0, late_fine_total: 0 },
  };
  reportMock.mockReturnValue({
    data: over.isLoading || over.isError ? undefined : data,
    isLoading: over.isLoading ?? false,
    isError: over.isError ?? false,
    refetch: vi.fn(),
  });
}

const RAVI = row({
  staff_id: "s2", emp_code: "91001", name: "Ravi Kumar", present_days: 24, net_days: -2,
  balance_out: -2, balance_change: -2, late_fine_total: 1500,
  status_code: "short_owed", status_label: "2 days short, owes 2 days", status_tone: "warn",
  explanation: ["Required: 26 days.", "Worked: 24 days.", "Result: 2 days short."],
});

describe("PayrollReportPage", () => {
  beforeEach(() => {
    reportMock.mockReset();
    deptsMock.mockReset();
    deptsMock.mockReturnValue({ data: [{ id: "d1", name: "MSA-Teachers" }] });
  });

  it("shows a plain-language status per row and a totals line", () => {
    setReport({
      lifecycle: "OPEN",
      rows: [row({}), RAVI],
      totals: { staff_count: 2, present_days: 51, uncovered_days: 0, late_fine_total: 1500, needs_attention: 1 },
    });
    render(<PayrollReportPage />);

    const table = screen.getByRole("table");
    expect(within(table).getByText("1 day extra, banked")).toBeInTheDocument();
    expect(within(table).getByText("2 days short, owes 2 days")).toBeInTheDocument();
    expect(within(table).getByText(/Totals · 2 staff/)).toBeInTheDocument();
    // Plain column names, with the meaning on hover.
    expect(within(table).getByText("Banked (start)")).toHaveAttribute("title");
    expect(within(table).queryByText("Net")).not.toBeInTheDocument();
    // An open month is a "Draft".
    expect(screen.getByText("Draft")).toBeInTheDocument();
  });

  it("expands a row to show how it was worked out", () => {
    setReport({ rows: [RAVI], totals: { staff_count: 1, present_days: 24, uncovered_days: 0, late_fine_total: 0 } });
    render(<PayrollReportPage />);
    fireEvent.click(screen.getByText("2 days short, owes 2 days"));
    const list = screen.getByRole("list", { name: /explanation for ravi kumar/i });
    expect(within(list).getByText("Result: 2 days short.")).toBeInTheDocument();
  });

  it("filters to the rows that need attention", () => {
    setReport({
      rows: [row({}), RAVI],
      totals: { staff_count: 2, present_days: 51, uncovered_days: 0, late_fine_total: 0, needs_attention: 1 },
    });
    render(<PayrollReportPage />);
    fireEvent.click(screen.getByRole("button", { name: /needs attention \(1\)/i }));
    expect(screen.queryByText("Asha Rao")).not.toBeInTheDocument();
    expect(screen.getByText("Ravi Kumar")).toBeInTheDocument();
  });

  it("shows progress, not month-end figures, while the month is running", () => {
    setReport({
      in_progress: true, as_of: "2026-12-06",
      rows: [row({
        in_progress: true, as_of: "2026-12-06", net_days: -22, balance_out: -22, balance_change: -22,
        status_code: "on_track", status_label: "On track", status_tone: "good",
      })],
      totals: { staff_count: 1, present_days: 5, uncovered_days: 0, late_fine_total: 0, needs_attention: 0 },
    });
    render(<PayrollReportPage />);
    expect(screen.getByRole("status")).toHaveTextContent("is still running");
    const table = screen.getByRole("table");
    expect(within(table).getByText("On track")).toBeInTheDocument();
    // Change / Banked (end) wait for the month to be finalised.
    expect(within(table).queryByText("-22")).not.toBeInTheDocument();
    expect(within(table).getAllByTitle("Worked out when the month is finalised.")).toHaveLength(2);
  });

  it("labels a month before go-live as practice", () => {
    setReport({ practice: true, payroll_start: "December 2026", rows: [row({})],
      totals: { staff_count: 1, present_days: 27, uncovered_days: 0, late_fine_total: 0 } });
    render(<PayrollReportPage />);
    expect(screen.getByText("Practice")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("before payroll go-live (December 2026)");
  });

  it("shows a set-up hint when the month is not configured", () => {
    setReport({ lifecycle: "NOT_SET", rows: [] });
    render(<PayrollReportPage />);
    expect(screen.getByText(/has not been set up/)).toBeInTheDocument();
  });

  it("shows the error state on failure", () => {
    setReport({ isError: true });
    render(<PayrollReportPage />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
