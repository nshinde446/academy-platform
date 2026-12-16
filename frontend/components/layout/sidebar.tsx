"use client";

import { useState } from "react";
import { IntentLink } from "@/components/layout/intent-link";
import { usePathname } from "next/navigation";
import { BookOpen, KeyRound, LogIn, LogOut } from "lucide-react";
import { useUserStore } from "@/store/user-store";
import { useAuthStore } from "@/store/auth-store";
import { usePayrollEnabled } from "@/hooks/use-payroll";
import { ChangePasswordDialog } from "@/components/layout/change-password-dialog";
import { NotificationBell } from "@/components/layout/notification-bell";

interface NavItem {
  label: string;
  href: string;
  isNew?: boolean;
  badge?: number;
}

interface NavSection {
  // Empty string means no label — used for the top, primary section.
  label: string;
  items: NavItem[];
}

const SECTIONS: NavSection[] = [
  {
    label: "",
    items: [
      { label: "Home", href: "/home" },
      { label: "Today", href: "/today" },
      { label: "Students", href: "/students" },
      { label: "Teachers", href: "/teachers" },
      { label: "Staff", href: "/staff", isNew: true },
      { label: "Lectures", href: "/lectures" },
      { label: "Attendance", href: "/attendance" },
      { label: "Test Portal", href: "/test-portal", isNew: true },
      { label: "Performance", href: "/performance", isNew: true },
      { label: "Insights", href: "/insights" },
    ],
  },
  {
    label: "Content",
    items: [
      { label: "Materials", href: "/materials" },
      { label: "Question Bank", href: "/question-bank" },
      { label: "Papers", href: "/papers", isNew: true },
    ],
  },
  {
    label: "Academics",
    items: [
      { label: "Courses", href: "/courses" },
      { label: "Batches", href: "/batches" },
      { label: "Classrooms", href: "/classrooms" },
      { label: "Academic Years", href: "/academic-years" },
      { label: "Syllabus", href: "/syllabus" },
    ],
  },
];

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <IntentLink
      href={item.href}
      className={`relative flex items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-[13px] transition-colors ${
        active
          ? "bg-muted font-medium text-foreground"
          : "text-foreground hover:bg-muted"
      }`}
    >
      {active && (
        <span
          aria-hidden
          className="absolute -left-1 top-1/2 h-3.5 w-[2px] -translate-y-1/2 rounded-sm bg-primary"
        />
      )}
      <span className="truncate">{item.label}</span>
      {item.isNew && (
        <span className="rounded border border-border px-1.5 text-[9.5px] font-medium uppercase tracking-wide text-muted-foreground">
          NEW
        </span>
      )}
      {item.badge != null && (
        <span className="min-w-[18px] rounded-full bg-primary px-1.5 text-center text-[10px] font-semibold leading-[1.4] text-primary-foreground">
          {item.badge}
        </span>
      )}
    </IntentLink>
  );
}

const ADMIN_ROLES = ["super_admin", "branch_admin"];

// Restricted navs for the RBAC roles. A Floor Coordinator works attendance +
// scheduling for their batches (and can add students/teachers); Accounts is
// fees-first (attendance appears but the server gates it to granted batches).
// Existing roles (Manager, teacher, academic_head, …) are unaffected.
const COORDINATOR_SECTIONS: NavSection[] = [
  {
    label: "",
    items: [
      // No Home — the institute dashboard redirects them here anyway; Attendance
      // is a coordinator's landing.
      { label: "Attendance", href: "/attendance" },
      { label: "Students", href: "/students" },
      { label: "Teachers", href: "/teachers" },
      // Scoped to their assigned batches (a lean schedule/list view).
      { label: "Lectures", href: "/lectures" },
      // Floor coordinators enter test marks (upload subject/result CSVs).
      { label: "Test Portal", href: "/test-portal" },
      { label: "Performance", href: "/performance" },
    ],
  },
];
const ACCOUNTS_SECTIONS: NavSection[] = [
  {
    label: "",
    items: [
      { label: "Home", href: "/home" },
      { label: "Accounts", href: "/accounts" },
      { label: "Attendance", href: "/attendance" },
    ],
  },
];

// Only branch/super admins manage staff accounts.
const ADMIN_SECTION: NavSection = {
  label: "Administration",
  items: [
    { label: "Users", href: "/users" },
    { label: "Staff Accounts", href: "/teacher-accounts" },
    { label: "Leave Requests", href: "/leave-requests" },
    { label: "Leave Settings", href: "/leave-settings" },
    { label: "Weekend Work", href: "/weekend-work", isNew: true },
    { label: "Approvals", href: "/approvals", isNew: true },
    { label: "Access Control", href: "/access-control" },
    { label: "Accounts", href: "/accounts" },
    { label: "Audit Log", href: "/audit-log" },
    { label: "WhatsApp Log", href: "/whatsapp-log" },
    { label: "Settings", href: "/settings" },
  ],
};

// Developer-only — gated by is_developer (email allowlist), independent of role.
const DEV_SECTION: NavSection = {
  label: "Developer",
  items: [{ label: "Monitoring", href: "/dev" }],
};

// Payroll — admin-only and dormant until the payroll_enabled switch is flipped
// (§14 rollout). Hidden entirely while disabled.
const PAYROLL_SECTION: NavSection = {
  label: "Payroll",
  items: [
    { label: "Report", href: "/payroll" },
    { label: "Month Setup", href: "/payroll/setup" },
    { label: "Opening Balances", href: "/payroll/opening-balances" },
    { label: "Requests", href: "/payroll/requests" },
    { label: "Settings", href: "/payroll/settings" },
  ],
};

export function Sidebar() {
  const pathname = usePathname() ?? "";
  const user = useUserStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const [changePwOpen, setChangePwOpen] = useState(false);

  const roles = user?.roles ?? [];
  const isAdmin = roles.some((r) => ADMIN_ROLES.includes(r));
  // Payroll shows for admins and the dedicated payroll_admin role, and only once
  // the payroll_enabled switch is flipped (dormant until then).
  const canPayroll =
    isAdmin || roles.includes("payroll_admin") || roles.includes("accounts");
  const payrollEnabled = usePayrollEnabled(canPayroll);
  const showPayroll = canPayroll && payrollEnabled;
  // Managers get everything; the two restricted roles get a curated nav; all
  // other existing roles keep the default sections unchanged.
  const baseSections = isAdmin
    ? [
        ...SECTIONS,
        ...(showPayroll ? [PAYROLL_SECTION] : []),
        ADMIN_SECTION,
      ]
    : roles.includes("floor_coordinator")
      ? COORDINATOR_SECTIONS
      : roles.includes("accounts")
        ? [...ACCOUNTS_SECTIONS, ...(showPayroll ? [PAYROLL_SECTION] : [])]
        : roles.includes("payroll_admin")
          ? [...SECTIONS, ...(showPayroll ? [PAYROLL_SECTION] : [])]
          : SECTIONS;
  // Append the developer section only for the developer (email-gated on the
  // server; this just shows/hides the nav entry).
  const sections = user?.is_developer
    ? [...baseSections, DEV_SECTION]
    : baseSections;

  const initials =
    user?.first_name && user?.last_name
      ? `${user.first_name[0]}${user.last_name[0]}`.toUpperCase()
      : "AP";
  const fullName = user
    ? `${user.first_name ?? ""} ${user.last_name ?? ""}`.trim() || "Signed in"
    : "Not signed in";
  const roleLabel = user?.roles?.join(", ") ?? "—";

  return (
    <aside className="flex w-60 shrink-0 flex-col border-r bg-sidebar">
      {/* Brand — Matrix Science Academy */}
      <div className="flex h-14 items-center gap-2.5 border-b px-4">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo.svg" alt="" className="h-7 w-7 shrink-0" aria-hidden />
        <div className="flex min-w-0 flex-col leading-tight">
          <span className="truncate text-[13px] font-semibold">
            Matrix Science Academy
          </span>
          <span className="truncate text-[9.5px] font-semibold uppercase tracking-[0.06em] text-brand-gold">
            JEE · NEET · MHT-CET
          </span>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 overflow-y-auto p-2">
        {sections.map((section) => (
          <div key={section.label || "top"} className="flex flex-col gap-0.5">
            {section.label ? (
              <div className="px-3 pb-1 pt-3.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                {section.label}
              </div>
            ) : null}
            {section.items.map((item) => (
              <NavLink
                key={item.href}
                item={item}
                active={
                  pathname === item.href ||
                  pathname.startsWith(item.href + "/")
                }
              />
            ))}
          </div>
        ))}
      </nav>

      {/* Footer */}
      <div className="flex flex-col gap-2 border-t px-3 py-2.5">
        <div className="flex items-center gap-2.5">
          <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full border bg-muted text-[11px] font-semibold text-foreground">
            {initials}
          </div>
          <div className="flex min-w-0 flex-1 flex-col leading-tight">
            <span className="truncate text-[12.5px] font-medium">{fullName}</span>
            <span className="truncate text-[11px] text-muted-foreground">
              {roleLabel}
            </span>
          </div>
          <NotificationBell />
        </div>
        {user ? (
          <>
            <a
              href="/documentation"
              target="_blank"
              rel="noopener"
              className="mb-1.5 flex items-center justify-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-[12.5px] font-medium text-foreground transition-colors hover:bg-muted"
              title="How to use each screen, with screenshots (opens in a new tab)"
            >
              <BookOpen className="h-3.5 w-3.5" aria-hidden />
              User guide
            </a>
            <div className="flex gap-1.5">
              <button
                onClick={() => setChangePwOpen(true)}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-[12.5px] font-medium text-foreground transition-colors hover:bg-muted"
                title="Change password"
              >
                <KeyRound className="h-3.5 w-3.5" aria-hidden />
                Password
              </button>
              <button
                onClick={logout}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-[12.5px] font-medium text-foreground transition-colors hover:bg-muted"
                title="Sign out"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden />
                Sign out
              </button>
            </div>
          </>
        ) : (
          <IntentLink
            href="/login"
            className="flex items-center justify-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-[12.5px] font-medium text-foreground transition-colors hover:bg-muted"
          >
            <LogIn className="h-3.5 w-3.5" aria-hidden />
            Sign in
          </IntentLink>
        )}
      </div>
      <ChangePasswordDialog open={changePwOpen} onOpenChange={setChangePwOpen} />
    </aside>
  );
}
