// Screenshot every screen of the app for the KT / user guide, per role.
//
// Runs against a LOCAL demo instance (scripts/kt/seed_demo.py) — never prod.
//   cd frontend && node ../scripts/kt/capture.mjs [onlyRole]
// Env: KT_BASE (default http://localhost:3100), KT_OUT (default public/documentation/img)
//
// Each shot: { id, path, clicks?: [text…], wait?: ms, full?: bool }. Output is
// <out>/<role>/<id>.png plus <out>/manifest.json (role → shots, with any
// console errors), which the guide builder reads.

import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

// Resolve Playwright from the frontend's node_modules (run from frontend/).
const { chromium } = createRequire(path.join(process.cwd(), "x.js"))("@playwright/test");

const BASE = process.env.KT_BASE ?? "http://localhost:3100";
const OUT = path.resolve(process.env.KT_OUT ?? "public/documentation/img");
// Page text per screen (for writing the guide) — kept out of the served folder.
const MANIFEST = path.resolve(process.env.KT_MANIFEST ?? "../scripts/kt/manifest.json");
const API = "http://localhost:8000/api/v1";
const PASSWORD = "Demo@1234";

const ATT = (id, name) => ({ id: `attendance-${id}`, path: "/attendance", clicks: [name] });

const ADMIN_SHOTS = [
  { id: "home", path: "/home", full: true },
  { id: "today", path: "/today" },
  { id: "students", path: "/students" },
  { id: "students-create", path: "/students", clicks: ["Create Student"] },
  { id: "students-import", path: "/students", clicks: ["Import Students"] },
  { id: "student-profile", path: "/students/{studentId}", full: true },
  { id: "teachers", path: "/teachers" },
  { id: "teacher-profile", path: "/teachers/{teacherId}" },
  { id: "teachers-productivity", path: "/teachers/productivity" },
  { id: "teachers-faculty-activity", path: "/teachers/faculty-activity" },
  { id: "attendance", path: "/attendance", full: true },
  { id: "staff", path: "/staff" },
  { id: "staff-add", path: "/staff", clicks: ["Add Staff"] },
  { id: "staff-reports", path: "/staff/reports" },
  { id: "staff-date-wise", path: "/staff/date-wise" },
  { id: "staff-late-fine", path: "/staff/late-fine", full: true },
  { id: "staff-exceptions", path: "/staff/exceptions" },
  { id: "staff-exceptions-calendar", path: "/staff/exceptions", clicks: ["Staff calendar"] },
  { id: "staff-shifts", path: "/staff/shifts" },
  { id: "staff-attendance-rules", path: "/staff/attendance-rules" },
  { id: "lectures", path: "/lectures" },
  { id: "lectures-schedule", path: "/lectures", clicks: ["Schedule Lecture"] },
  { id: "lectures-calendar", path: "/lectures?view=calendar" },
  { id: "lectures-insights", path: "/lectures?view=insights" },
  ATT("overview", "Today at a glance"),
  ATT("defaulters", "Defaulters"),
  ATT("month", "Batch month grid"),
  ATT("day", "Day register"),
  ATT("staff", "Staff attendance"),
  ATT("lecture", "Mark a lecture"),
  ATT("reports", "Download reports"),
  ATT("device", "Device sync"),
  { id: "test-portal", path: "/test-portal" },
  { id: "test-portal-ranklist", path: "/test-portal", clicks: ["Weekly Test 7 – PCM"], full: true },
  { id: "performance", path: "/performance" },
  { id: "performance-academy", path: "/performance/academy" },
  { id: "performance-batch", path: "/performance/batches/{batchId}" },
  { id: "performance-compiled", path: "/performance/compiled" },
  { id: "performance-compiled-new", path: "/performance/compiled/new" },
  { id: "performance-matrix", path: "/performance/matrix" },
  { id: "performance-ptm", path: "/performance/ptm" },
  { id: "performance-ptm-new", path: "/performance/ptm/new" },
  { id: "performance-settings", path: "/performance/settings" },
  { id: "insights", path: "/insights" },
  { id: "materials", path: "/materials" },
  { id: "question-bank", path: "/question-bank" },
  { id: "papers", path: "/papers" },
  { id: "courses", path: "/courses" },
  { id: "batches", path: "/batches" },
  { id: "classrooms", path: "/classrooms" },
  { id: "academic-years", path: "/academic-years" },
  { id: "syllabus", path: "/syllabus" },
  { id: "payroll", path: "/payroll" },
  { id: "payroll-setup", path: "/payroll/setup", full: true },
  { id: "payroll-opening-balances", path: "/payroll/opening-balances" },
  { id: "payroll-requests", path: "/payroll/requests" },
  { id: "payroll-settings", path: "/payroll/settings" },
  { id: "users", path: "/users" },
  { id: "staff-accounts", path: "/teacher-accounts" },
  { id: "leave-requests", path: "/leave-requests" },
  { id: "leave-settings", path: "/leave-settings" },
  { id: "weekend-work", path: "/weekend-work" },
  { id: "approvals", path: "/approvals" },
  { id: "access-control", path: "/access-control" },
  { id: "accounts", path: "/accounts" },
  { id: "audit-log", path: "/audit-log" },
  { id: "whatsapp-log", path: "/whatsapp-log" },
  { id: "settings", path: "/settings" },
];

const PORTAL_SHOTS = [
  { id: "my-day", path: "/my-day", full: true },
  { id: "attendance", path: "/my-day/attendance", full: true },
  { id: "productivity", path: "/my-day/productivity" },
  { id: "leave", path: "/my-day/leave", full: true },
  { id: "late-early", path: "/my-day/late-arrival" },
  { id: "late-early-early-leave", path: "/my-day/late-arrival", clicks: ["Early leave"] },
  { id: "first-lecture", path: "/my-day/first-lecture" },
  { id: "weekend-work", path: "/my-day/weekend-work" },
  { id: "weekend-plan", path: "/my-day/weekend-plan" },
  { id: "self-assessment", path: "/my-day/self-assessment", full: true },
  { id: "profile", path: "/my-day/profile" },
];

const LANDING = (extra = []) => [{ id: "landing", path: "/home" }, ...extra];

const ROLES = {
  "super-admin": { login: "superadmin@example.com", shots: ADMIN_SHOTS },
  "branch-admin": { login: "branchadmin@example.com", shots: LANDING() },
  "academic-head": { login: "academichead@example.com", shots: LANDING([
    { id: "lectures", path: "/lectures" }, { id: "approvals", path: "/approvals" }]) },
  coordinator: { login: "coordinator@example.com", shots: [
    { id: "landing", path: "/attendance" }, { id: "students", path: "/students" },
    { id: "lectures", path: "/lectures" }, { id: "test-portal", path: "/test-portal" }] },
  accounts: { login: "accounts@example.com", shots: LANDING([{ id: "accounts", path: "/accounts" }]) },
  "payroll-admin": { login: "payroll@example.com", shots: LANDING([{ id: "payroll", path: "/payroll" }]) },
  teacher: { login: "teacher@example.com", shots: LANDING() },
  "portal-teacher": { login: "10001", shots: PORTAL_SHOTS },
  "portal-staff": { login: "20001", shots: PORTAL_SHOTS.filter(
    (s) => !["productivity", "first-lecture", "weekend-plan", "self-assessment"].includes(s.id)) },
};

async function ids(request) {
  const r = await request.post(`${API}/auth/login`, { data: { email: "superadmin@example.com", password: PASSWORD } });
  const me = await (await request.get(`${API}/auth/me`)).json();
  const branch = me.branch_roles?.[0]?.branch_id;
  const q = (p) => request.get(`${API}${p}`, { params: { branch_id: branch } }).then((x) => x.json());
  const students = await q("/students");
  const teachers = await q("/teachers");
  const batches = await q("/batches");
  const first = (x) => (Array.isArray(x) ? x : x.items ?? x.data ?? [])[0]?.id;
  if (!r.ok()) throw new Error("admin login failed");
  return { studentId: first(students), teacherId: first(teachers), batchId: first(batches) };
}

async function settle(page, ms = 1500) {
  await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(ms);
}

async function main() {
  const only = process.argv[2];
  const browser = await chromium.launch();
  const manifest = fs.existsSync(MANIFEST)
    ? JSON.parse(fs.readFileSync(MANIFEST, "utf8")) : {};
  const ctx0 = await browser.newContext();
  const vars = await ids(ctx0.request);
  await ctx0.close();
  console.log("ids", vars);

  // The sign-in page itself.
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await page.goto(`${BASE}/login`);
    await settle(page, 800);
    fs.mkdirSync(path.join(OUT, "common"), { recursive: true });
    await page.screenshot({ path: path.join(OUT, "common", "login.png") });
    await ctx.close();
  }

  for (const [role, cfg] of Object.entries(ROLES)) {
    if (only && role !== only) continue;
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 200)));
    await page.goto(`${BASE}/login`);
    await page.locator("#identifier").fill(cfg.login);
    await page.locator("#password").fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30000 });
    await settle(page);
    const dir = path.join(OUT, role);
    fs.mkdirSync(dir, { recursive: true });
    manifest[role] = [];
    for (const shot of cfg.shots) {
      const url = shot.path.replace(/\{(\w+)\}/g, (_, k) => vars[k]);
      const before = errors.length;
      try {
        await page.goto(`${BASE}${url}`);
        await settle(page);
        for (const c of shot.clicks ?? []) {
          let target = null;
          for (const role of ["tab", "radio", "button"]) {
            const loc = page.getByRole(role, { name: c, exact: true });
            if (await loc.count()) { target = loc.first(); break; }
          }
          target ??= page.getByText(c, { exact: false }).first();
          await target.click({ timeout: 8000 });
          await settle(page, 1200);
        }
        await page.screenshot({ path: path.join(dir, `${shot.id}.png`), fullPage: !!shot.full });
        const text = await page.locator("main").first().innerText({ timeout: 3000 })
          .catch(() => page.locator("body").innerText());
        const buttons = await page.locator("main button, main a[role=button], main [role=tab]")
          .allInnerTexts().catch(() => []);
        manifest[role].push({ id: shot.id, path: url, final: new URL(page.url()).pathname,
          errors: errors.slice(before), text: text.slice(0, 2500),
          buttons: [...new Set(buttons.map((b) => b.trim()).filter(Boolean))].slice(0, 40) });
        console.log(role, shot.id, "ok", new URL(page.url()).pathname);
      } catch (e) {
        manifest[role].push({ id: shot.id, path: url, failed: String(e).slice(0, 200) });
        console.log(role, shot.id, "FAILED", String(e).slice(0, 120));
      }
    }
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 2));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
