import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import {
  FreshStartCard,
  describeFreshStart,
} from "@/app/(dashboard)/payroll/setup/_components/fresh-start-card";
import type { FreshStartSummary } from "@/hooks/use-payroll";

const previewMock = vi.fn();
const freshMutate = vi.fn();

vi.mock("@/hooks/use-payroll", () => ({
  useFreshStartPreview: (...a: unknown[]) => previewMock(...a),
  useFreshStart: () => ({ mutateAsync: freshMutate, isPending: false }),
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }),
}));

function summary(over: Partial<FreshStartSummary> = {}): FreshStartSummary {
  return {
    start_year: 2026, start_month: 12,
    months_cleared: ["Nov 2026"], staff_reset: 3, requests_cancelled: 0, blocked_by: [],
    ...over,
  };
}

describe("FreshStartCard", () => {
  beforeEach(() => {
    previewMock.mockReset();
    freshMutate.mockReset();
  });

  it("describes what a fresh start changes", () => {
    const text = describeFreshStart(summary({ requests_cancelled: 1 }));
    expect(text).toContain("Retires Nov 2026");
    expect(text).toContain("Resets 3 staff balances to 0");
    expect(text).toContain("Cancels 1 open extra-day request.");
  });

  it("sends the month and reason", async () => {
    previewMock.mockReturnValue({ data: summary() });
    freshMutate.mockResolvedValue(summary());
    render(<FreshStartCard branchId="br1" year={2026} month={12} />);
    fireEvent.click(screen.getByRole("button", { name: /start fresh from december 2026/i }));
    fireEvent.change(await screen.findByLabelText(/reason/i), { target: { value: "Go-live" } });
    fireEvent.click(screen.getByRole("button", { name: /^start fresh$/i }));
    await vi.waitFor(() =>
      expect(freshMutate).toHaveBeenCalledWith({ year: 2026, month: 12, reason: "Go-live" }),
    );
  });

  it("is blocked when the month is already closed", () => {
    previewMock.mockReturnValue({ data: summary({ blocked_by: ["Dec 2026"] }) });
    render(<FreshStartCard branchId="br1" year={2026} month={12} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Dec 2026 is already closed");
    expect(screen.getByRole("button", { name: /start fresh from/i })).toBeDisabled();
  });

  it("is disabled when there is nothing to reset", () => {
    previewMock.mockReturnValue({
      data: summary({ months_cleared: [], staff_reset: 0 }),
    });
    render(<FreshStartCard branchId="br1" year={2026} month={12} />);
    expect(screen.getByText(/already starts fresh/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /start fresh from/i })).toBeDisabled();
  });
});
