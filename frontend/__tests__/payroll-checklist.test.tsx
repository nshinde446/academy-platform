import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import {
  FinaliseDialog,
  MonthChecklist,
  buildSteps,
} from "@/app/(dashboard)/payroll/setup/_components/month-checklist";
import type { MonthChecks, MonthSettings } from "@/hooks/use-payroll";

function month(over: Partial<MonthSettings> = {}): MonthSettings {
  return { year: 2026, month: 12, required_days: 26, lifecycle: "OPEN", notes: null, holidays: [], ...over };
}

function checks(over: Partial<MonthChecks> = {}): MonthChecks {
  return { year: 2026, month: 12, can_close: true, items: [], low_attendance: 0, pending_requests: 0, ...over };
}

describe("month checklist", () => {
  it("starts at set-up for a month that doesn't exist", () => {
    const steps = buildSteps(month({ lifecycle: "NOT_SET" }), undefined);
    expect(steps.map((s) => s.state)).toEqual(["current", "todo", "todo", "todo", "todo"]);
  });

  it("flags attendance and pending requests on a draft month", () => {
    const steps = buildSteps(month(), checks({
      pending_requests: 2,
      items: [{ level: "warning", code: "low_attendance", message: "x" }],
    }));
    expect(steps[1].state).toBe("attention");
    expect(steps[2].detail).toBe("2 waiting for a decision");
    render(<MonthChecklist steps={steps} />);
    expect(screen.getByRole("link", { name: "Open requests" })).toHaveAttribute("href", "/payroll/requests");
  });

  it("is all done once paid and locked", () => {
    const steps = buildSteps(month({ lifecycle: "LOCKED" }), checks());
    expect(steps.every((s) => s.state === "done")).toBe(true);
  });
});

describe("FinaliseDialog", () => {
  it("blocks finalising when a check fails", () => {
    render(
      <FinaliseDialog
        open onOpenChange={vi.fn()} monthLabel="November 2026" loading={false} busy={false}
        onConfirm={vi.fn()}
        checks={checks({ can_close: false, items: [
          { level: "error", code: "required_too_high", message: "Required days (36) is more than the 30 days in November 2026." },
        ] })}
      />,
    );
    expect(screen.getByText(/36\) is more than the 30 days/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^finalise$/i })).toBeDisabled();
  });

  it("asks to finalise anyway when there are only warnings", () => {
    const onConfirm = vi.fn();
    render(
      <FinaliseDialog
        open onOpenChange={vi.fn()} monthLabel="December 2026" loading={false} busy={false}
        onConfirm={onConfirm}
        checks={checks({ items: [{ level: "warning", code: "month_not_over", message: "December 2026 is not over yet." }] })}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /finalise anyway/i }));
    expect(onConfirm).toHaveBeenCalled();
  });
});
