import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  hmToMinutes,
  minutesToHm,
  shiftLabel,
  validateWeek,
  type ShiftDay,
  type StaffShiftRow,
} from "@/app/(dashboard)/staff/_schemas/attendance-policy";
import {
  FlagBadges,
  formatRupees,
  staffTypeLabel,
} from "@/app/(dashboard)/staff/_components/attendance-flags";

const day = (weekday: number, p: Partial<ShiftDay> = {}): ShiftDay => ({
  weekday,
  is_weekly_off: false,
  shift_start: "08:00",
  shift_end: "17:00",
  min_work_minutes: null,
  ...p,
});
const WEEK: ShiftDay[] = [0, 1, 2, 3, 4, 5, 6].map((wd) =>
  wd === 6 ? day(wd, { is_weekly_off: true, shift_start: null, shift_end: null }) : day(wd),
);

describe("shift helpers", () => {
  it("parses hours with colon, dot, or whole hours", () => {
    expect(hmToMinutes("8:30")).toBe(510);
    expect(hmToMinutes("08.00")).toBe(480);
    expect(hmToMinutes("8")).toBe(480);
    expect(hmToMinutes("")).toBeNull();
    expect(hmToMinutes("eight")).toBeNaN();
  });

  it("formats minutes back to h:mm, blank for none", () => {
    expect(minutesToHm(510)).toBe("8:30");
    expect(minutesToHm(null)).toBe("");
    expect(minutesToHm(0)).toBe("");
  });

  it("labels a shift day", () => {
    expect(shiftLabel(WEEK[0])).toBe("08:00–17:00");
    expect(shiftLabel(WEEK[6])).toBe("Off");
    expect(shiftLabel(day(1, { shift_start: null }))).toBe("—");
  });

  it("validates a week: start/end required, end after start, offs skipped", () => {
    expect(validateWeek(WEEK)).toBeNull();
    expect(validateWeek([day(2, { shift_start: null })])).toMatch(/Wed: shift start/);
    expect(validateWeek([day(0, { shift_end: "07:00" })])).toMatch(/Mon: .*later/);
  });
});

describe("flag badges", () => {
  it("renders known flags, skips unknown and hidden ones", () => {
    render(<FlagBadges flags={["LATE", "COMP_OFF", "BOGUS", "MANUAL_PUNCH"]} hide={["MANUAL_PUNCH"]} />);
    expect(screen.getByText("Late")).toBeInTheDocument();
    expect(screen.getByText("Comp-off")).toBeInTheDocument();
    expect(screen.queryByText("Manual")).not.toBeInTheDocument();
    expect(screen.queryByText("BOGUS")).not.toBeInTheDocument();
  });

  it("formats rupees and staff types", () => {
    expect(formatRupees(1200)).toBe("₹1,200");
    expect(staffTypeLabel("TEACHING")).toBe("Teaching");
    expect(staffTypeLabel("NON_TEACHING")).toBe("Non-teaching");
  });
});

// ── Shifts page ────────────────────────────────────────────────────────────

const ROWS: StaffShiftRow[] = [
  {
    staff_id: "s1", emp_code: "101", name: "Asha Office", department: "Admin",
    designation: "Clerk", staff_type: "NON_TEACHING", configured: true, week: WEEK,
  },
  {
    staff_id: "s2", emp_code: "12", name: "Rahul Teacher", department: "MSA-Teachers",
    designation: null, staff_type: "TEACHING", configured: false, week: WEEK,
  },
] as StaffShiftRow[];

const setWeek = vi.fn().mockResolvedValue({});
const setType = vi.fn();
let manager = true;

vi.mock("@/store/user-store", () => ({
  useBranchId: () => ({ branchId: "br1", isResolving: false }),
  useRoles: () => ({ roles: [], hasRole: () => false, isManager: manager }),
}));
vi.mock("@/app/(dashboard)/staff/_hooks/use-attendance-policy", () => ({
  useStaffShifts: () => ({ data: ROWS, isLoading: false, isError: false }),
  useSetShiftWeek: () => ({ mutateAsync: setWeek, isPending: false }),
  useSetStaffType: () => ({ mutate: setType, isPending: false }),
  useShiftOverrides: () => ({ data: [], isLoading: false }),
  useCreateShiftOverride: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDeleteShiftOverride: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...p }: { href: string; children?: React.ReactNode }) => (
    <a href={href} {...p}>{children}</a>
  ),
}));

import StaffShiftsPage from "@/app/(dashboard)/staff/shifts/page";

beforeEach(() => {
  setWeek.mockClear();
  setType.mockClear();
  manager = true;
});

describe("StaffShiftsPage", () => {
  it("flags staff without a saved shift", () => {
    render(<StaffShiftsPage />);
    const row = screen.getByText("Rahul Teacher").closest("tr")!;
    expect(within(row).getByText("Shift not set")).toBeInTheDocument();
    expect(screen.getByText(/1 staff has no weekly shift/)).toBeInTheDocument();
  });

  it("changes a staff type inline", async () => {
    const user = userEvent.setup();
    render(<StaffShiftsPage />);
    await user.selectOptions(screen.getByLabelText("Staff type for Asha Office"), "TEACHING");
    expect(setType).toHaveBeenCalledWith({ id: "s1", staff_type: "TEACHING" });
  });

  it("applies one weekly shift to the selected staff", async () => {
    const user = userEvent.setup();
    render(<StaffShiftsPage />);
    await user.click(screen.getByLabelText("Select Asha Office"));
    await user.click(screen.getByLabelText("Select Rahul Teacher"));
    await user.click(screen.getByRole("button", { name: "Set weekly shift" }));
    expect(await screen.findByText(/Applies to 2 selected staff/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save shift" }));
    expect(setWeek).toHaveBeenCalledTimes(1);
    const arg = setWeek.mock.calls[0][0];
    expect(arg.staff_ids).toEqual(["s1", "s2"]);
    expect(arg.days).toHaveLength(7);
    expect(arg.days[6]).toMatchObject({ is_weekly_off: true, shift_start: null });
  });

  it("blocks saving a day whose end is before its start", async () => {
    const user = userEvent.setup();
    render(<StaffShiftsPage />);
    const row = screen.getByText("Asha Office").closest("tr")!;
    await user.click(within(row).getByRole("button", { name: "Edit" }));
    const end = await screen.findByLabelText("Mon end");
    await user.clear(end);
    await user.type(end, "07:00");
    await user.click(screen.getByRole("button", { name: "Save shift" }));
    expect(await screen.findByText(/Mon: shift end must be later/)).toBeInTheDocument();
    expect(setWeek).not.toHaveBeenCalled();
  });

  it("is read-only for non-admins", () => {
    manager = false;
    render(<StaffShiftsPage />);
    expect(screen.queryByLabelText("Select Asha Office")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Staff type for Asha Office")).not.toBeInTheDocument();
  });
});
