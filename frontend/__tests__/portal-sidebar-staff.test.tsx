import { describe, it, expect, vi, beforeEach } from "vitest";
import type { ReactNode } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { PortalSidebar } from "@/components/layout/portal-sidebar";
import { filterAccounts, type StaffAccountRow } from "@/app/(dashboard)/teacher-accounts/_components/accounts";

// The staff portal serves every department. Teaching-only sections
// (Productivity, Weekend Plan, Self-Assessment) appear only for teachers.

let profile: { is_teaching: boolean; department: string | null } | null = null;

vi.mock("next/navigation", () => ({
  usePathname: () => "/my-day",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
}));
vi.mock("@/components/layout/intent-link", () => ({
  IntentLink: ({
    children,
    href,
    className,
  }: {
    children: ReactNode;
    href: string;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));
vi.mock("@/components/layout/notification-bell", () => ({ NotificationBell: () => null }));
vi.mock("@/store/user-store", () => ({
  useUserStore: (selector: (s: unknown) => unknown) =>
    selector({ user: { first_name: "Ravi", last_name: "Kale", roles: ["teacher_portal"] } }),
}));
vi.mock("@/store/auth-store", () => ({
  useAuthStore: (selector: (s: unknown) => unknown) => selector({ logout: vi.fn() }),
}));
vi.mock("@/services/api-client", () => ({
  default: {
    get: vi.fn(() =>
      profile ? Promise.resolve({ data: profile }) : Promise.reject(new Error("no profile")),
    ),
  },
}));

const TEACHING_ONLY = ["Productivity", "Weekend Plan", "Self-Assessment"];
const EVERYONE = ["Overview", "Attendance", "Leave", "Weekend Work", "Profile"];

describe("PortalSidebar for all departments", () => {
  beforeEach(() => {
    profile = null;
  });

  it("hides teaching-only sections for non-teaching staff", async () => {
    profile = { is_teaching: false, department: "Housekeeping" };
    render(<PortalSidebar />);
    await waitFor(() => expect(screen.getByText("Housekeeping")).toBeInTheDocument());
    for (const label of EVERYONE) expect(screen.getByText(label)).toBeInTheDocument();
    for (const label of TEACHING_ONLY) expect(screen.queryByText(label)).toBeNull();
    expect(screen.getByText("Staff Portal")).toBeInTheDocument();
  });

  it("shows teaching sections for teachers", async () => {
    profile = { is_teaching: true, department: "MSA-Teachers" };
    render(<PortalSidebar />);
    await waitFor(() => expect(screen.getByText("Productivity")).toBeInTheDocument());
    for (const label of [...EVERYONE, ...TEACHING_ONLY])
      expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("keeps teaching sections hidden until the profile loads", () => {
    render(<PortalSidebar />);
    for (const label of TEACHING_ONLY) expect(screen.queryByText(label)).toBeNull();
  });
});

describe("filterAccounts", () => {
  const row = (code: string, dept: string | null, status: string): StaffAccountRow => ({
    staff_id: code, employee_code: code, name: `Name ${code}`, department_id: null,
    department: dept, staff_type: null, has_account: status !== "none", status,
    last_login_at: null,
  });
  const rows = [
    row("94001", "Housekeeping", "none"),
    row("95001", "Security", "active"),
    row("91001", "MSA-Teachers", "none"),
    row("99001", null, "locked"),
  ];

  it("filters by department, status and search", () => {
    expect(filterAccounts(rows, "Security", "all", "").map((r) => r.employee_code)).toEqual(["95001"]);
    expect(filterAccounts(rows, "all", "none", "").map((r) => r.employee_code)).toEqual(["94001", "91001"]);
    expect(filterAccounts(rows, "—", "all", "").map((r) => r.employee_code)).toEqual(["99001"]);
    expect(filterAccounts(rows, "all", "all", "name 9100").map((r) => r.employee_code)).toEqual(["91001"]);
  });
});
