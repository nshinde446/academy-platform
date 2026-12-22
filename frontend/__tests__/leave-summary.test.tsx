import { describe, it, expect } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { LeaveSummary, leaveSummaryRows, type LeaveBalance } from "@/app/my-day/_components/leave-summary";

// DOC-20261221 §1.4: December, 2 carried + 6 new = 8, 4 taken → 4 left.
const DEC: LeaveBalance = {
  opening: 0, opening_as_of: "2026-10-31", year: 2026, month: 12, set_up: true,
  required_days: 25, carry_forward: 2, current_month: 6, worked_off_days: 0,
  total_available: 8, taken: 4, remaining: 4,
};

describe("LeaveSummary", () => {
  it("shows the §1.4 rows in order", () => {
    expect(leaveSummaryRows(DEC).map((r) => [r.label, r.value])).toEqual([
      ["Carry-Forward Leave", 2],
      ["Current Month Leave", 6],
      ["Total Available Leave", 8],
      ["Leave Taken", 4],
      ["Remaining Balance", 4],
    ]);
    render(<LeaveSummary balance={DEC} />);
    expect(screen.getByText("Leave Summary · December 2026")).toBeInTheDocument();
    const row = screen.getByText("Remaining Balance").closest("tr")!;
    expect(within(row).getByText("4")).toBeInTheDocument();
  });

  it("adds a holidays-worked row and shows a negative balance in red", () => {
    const b = { ...DEC, worked_off_days: 2, total_available: 10, taken: 12, remaining: -2 };
    expect(leaveSummaryRows(b).map((r) => r.label)).toContain("Holidays worked (+)");
    render(<LeaveSummary balance={b} />);
    const cell = within(screen.getByText("Remaining Balance").closest("tr")!).getByText("-2");
    expect(cell).toHaveClass("text-destructive");
  });

  it("explains when there is no balance yet or the month is not set up", () => {
    const { rerender } = render(<LeaveSummary balance={null} />);
    expect(screen.getByText(/Not available yet/)).toBeInTheDocument();
    rerender(<LeaveSummary balance={{ ...DEC, set_up: false, required_days: 24 }} />);
    expect(screen.getByText(/not set up in payroll yet/)).toBeInTheDocument();
  });
});
