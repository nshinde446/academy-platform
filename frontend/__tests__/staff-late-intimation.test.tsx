import { describe, it, expect, vi, beforeEach } from "vitest";
import type { ReactNode } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  addDays,
  fineLabel,
  time12h,
  validateNotice,
} from "@/lib/late-arrival";
import { notificationHref } from "@/lib/notification-links";
import {
  UpcomingAbsencesSection,
  dayLabel,
  type UpcomingAbsences,
} from "@/components/dashboard/upcoming-absences";
import {
  LateFineReview,
  filterParams,
  type ReviewResponse,
} from "@/app/(dashboard)/staff/late-fine/_components/late-fine-review";

// Staff Prior Intimation & Late Fine Review: staff inform late arrival in
// advance, admins see it on the dashboard, HR keeps or waives each fine.

const getMock = vi.fn();
vi.mock("@/services/api-client", () => ({
  default: { get: (...a: unknown[]) => getMock(...a), post: vi.fn() },
  apiErrorMessage: (_e: unknown, fallback: string) => fallback,
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}));

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("late-arrival helpers", () => {
  it("formats times in 12h", () => {
    expect(time12h("10:40")).toBe("10:40 AM");
    expect(time12h("13:05")).toBe("1:05 PM");
    expect(time12h("00:15")).toBe("12:15 AM");
    expect(time12h(null)).toBe("—");
  });

  it("validates the notice like the server does", () => {
    const today = "2026-12-09";
    const ok = { date: today, time: "10:40", reason: "Vehicle breakdown" };
    expect(validateNotice(ok, today)).toBeNull();
    expect(validateNotice({ ...ok, reason: "  " }, today)).toMatch(/reason/i);
    // DOC-20261221 §2: late arrival up to 7 calendar days back; early leave not.
    expect(validateNotice({ ...ok, date: "2026-12-08" }, today)).toBeNull();
    expect(validateNotice({ ...ok, date: "2026-12-02" }, today)).toBeNull();
    expect(validateNotice({ ...ok, date: "2026-12-01" }, today)).toMatch(/last 7 days/);
    expect(validateNotice({ ...ok, date: "2026-12-08", kind: "EARLY_LEAVE" }, today)).toMatch(/day is over/);
    expect(validateNotice({ ...ok, time: "" }, today)).toMatch(/arrival time/);
    expect(validateNotice({ ...ok, time: "", kind: "EARLY_LEAVE" }, today)).toMatch(/leaving/);
    expect(validateNotice({ ...ok, date: addDays(today, 31) }, today)).toMatch(/30 days/);
    // DOC-20261212 §4: a time that already passed today is fine (late, telling afterwards).
    expect(validateNotice({ ...ok, time: "07:00" }, today)).toBeNull();
  });

  it("labels a reviewed fine", () => {
    expect(fineLabel(0, "WAIVE", 200)).toBe("Waived (was ₹200)");
    expect(fineLabel(200, "KEEP", null)).toBe("₹200 · reviewed");
    expect(fineLabel(500, null, null)).toBe("₹500");
    expect(fineLabel(0, null, null)).toBe("—");
  });

  it("routes the new notifications", () => {
    expect(notificationHref({ record_type: "late_arrival", record_id: "x" })).toBe("/home#upcoming-absences");
    expect(notificationHref({ record_type: "leave_request", record_id: "x" })).toBe("/leave-requests");
    expect(notificationHref({ record_type: "fine_decision", record_id: "x" })).toBe("/my-day/attendance");
  });

  it("maps review filters to query params", () => {
    expect(filterParams("all")).toEqual({});
    expect(filterParams("intimated")).toEqual({ only_intimated: "true" });
    expect(filterParams("PENDING")).toEqual({ decision: "PENDING" });
  });

  it("labels days relative to today", () => {
    expect(dayLabel("2026-12-09", "2026-12-09")).toBe("Today");
    expect(dayLabel("2026-12-10", "2026-12-09")).toBe("Tomorrow");
    expect(dayLabel("2026-12-12", "2026-12-09")).toBe("12-12-2026");
  });
});

describe("Upcoming Leaves & Late Arrivals", () => {
  beforeEach(() => getMock.mockReset());

  it("lists late arrivals and leave", async () => {
    const data: UpcomingAbsences = {
      today: "2026-12-09",
      until: "2026-12-23",
      late_arrivals: [{
        id: "1", staff_id: "s1", name: "Ravi Kale", employee_code: "94001",
        department: "Housekeeping", date: "2026-12-09", expected_arrival: "10:40",
        reason: "Vehicle breakdown", submitted_at: null, arrived: false,
      }],
      leaves: [{
        id: "2", staff_id: "s2", name: "Asha Rao", employee_code: "95001",
        department: "Security", leave_type: "casual", half_day: false,
        start_date: "2026-12-10", end_date: "2026-12-11", days: 2,
        status: "approved", reason: null,
      }],
    };
    getMock.mockResolvedValue({ data });
    wrap(<UpcomingAbsencesSection branchId="b1" />);
    expect(await screen.findByText("Ravi Kale")).toBeInTheDocument();
    expect(screen.getByText("Vehicle breakdown")).toBeInTheDocument();
    expect(screen.getByText("by 10:40 AM")).toBeInTheDocument();
    expect(screen.getByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("Tomorrow → 11-12-2026")).toBeInTheDocument();
    expect(getMock).toHaveBeenCalledWith("/api/v1/admin/leave-requests/upcoming", {
      params: { branch_id: "b1", days: 14 },
    });
  });

  it("shows empty states", async () => {
    getMock.mockResolvedValue({
      data: { today: "2026-12-09", until: "2026-12-23", late_arrivals: [], leaves: [] },
    });
    wrap(<UpcomingAbsencesSection branchId="b1" />);
    expect(await screen.findByText(/No one has informed/)).toBeInTheDocument();
    expect(screen.getByText(/No staff leave/)).toBeInTheDocument();
  });
});

describe("Late fine review", () => {
  beforeEach(() => getMock.mockReset());

  it("shows the prior reason, flags and the decision", async () => {
    const data: ReviewResponse = {
      start: "2026-12-01",
      end: "2026-12-09",
      summary: { days: 2, fine_total: 200, waived_total: 1000, to_review: 1, with_intimation: 1 },
      rows: [
        {
          day_id: "d1", date: "2026-12-08", staff_id: "s1", name: "Ravi Kale",
          employee_code: "94001", department: "Housekeeping", reference: "10:00",
          reference_kind: "SHIFT", in: "10:50", late_minutes: 50, fine: 1000,
          fine_after_decision: 0, decision: "WAIVE", decision_note: "Genuine",
          decided_by: "Admin User", decided_at: null,
          intimation: {
            expected_arrival: "10:40", reason: "Vehicle breakdown", submitted_at: null,
            informed_after_start: false, arrived_after_expected: true,
          },
        },
        {
          day_id: "d2", date: "2026-12-05", staff_id: "s2", name: "Deepak Singh",
          employee_code: "91008", department: "MSA-Teachers", reference: "08:00",
          reference_kind: "LECTURE", in: "08:00", late_minutes: 5, fine: 200,
          fine_after_decision: 200, decision: null, decision_note: null,
          decided_by: null, decided_at: null, intimation: null,
        },
      ],
    };
    getMock.mockResolvedValue({ data });
    wrap(<LateFineReview branchId="b1" />);
    expect(await screen.findByText("Vehicle breakdown")).toBeInTheDocument();
    expect(screen.getByText("Later than informed")).toBeInTheDocument();
    expect(screen.queryByText("Informed after start")).not.toBeInTheDocument();
    expect(screen.getByText("Fine waived")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Not reviewed")).toBeInTheDocument();
    expect(screen.getByText("No reason available")).toBeInTheDocument();
    expect(screen.getByText("1st lecture")).toBeInTheDocument();
    await waitFor(() =>
      expect(getMock).toHaveBeenCalledWith(
        "/api/v1/staff/late-fine-review",
        expect.objectContaining({ params: expect.objectContaining({ branch_id: "b1" }) }),
      ),
    );
  });
});
