# Staff portal (all departments)

The self-service login that started as the "Teacher Portal" now serves **every
department**: teachers, office, housekeeping, security and the rest (Dec 2026,
migration 0082).

## Accounts

- Admin screen: **Administration → Staff Accounts** (`/teacher-accounts`; the
  path and the `/api/v1/admin/teacher-accounts` API keep their old names).
- Lists every active staff member in the branch with a department and an account
  status (`No account`, `Must change password`, `Active`, `Locked`, `Disabled`).
  Filter by department, status, or search.
- Tick the staff without an account → **Create N accounts**. Temporary passwords
  are shown once (download as CSV). Login = employee code + temporary password →
  forced password change → lockout after 5 wrong attempts.
- All accounts share the `teacher_portal` role (key unchanged), so the allowlist
  middleware limits them to `/api/v1/auth/*` and `/api/v1/me/*`.
- New accounts get a placeholder email `<emp_code>@staff.local` (older teacher
  accounts keep `@teacher.local`).

## What each person sees

| Section | Teaching | Non-teaching |
|---|---|---|
| Overview (IN/OUT, late minutes, fine) | judged vs first lecture | judged vs shift start ("Shift start") |
| Attendance, Leave, Weekend Work, Profile | yes | yes |
| Productivity, Weekend Plan, Self-Assessment | yes | hidden |

"Teaching" = `staff.staff_type = TEACHING` or a linked teacher record
(`/me/profile` → `is_teaching`). Fines follow `docs/staff-attendance-policy.md`
and the same "show fine after day close" setting for everyone.

## Leave

- Leave rows live in `teacher_leaves` (table name kept) keyed by **`staff_id`**.
  Teachers' rows also carry `teacher_id`, so an approved leave still blocks their
  lectures in scheduling. Non-teaching rows have `teacher_id = NULL`.
- Older rows keyed only by `teacher_id` (admin-entered from the schedule screen)
  are still read through `staff.linked_teacher_id`.
- Quotas (Leave Settings) are branch-wide, the same for every department.
- Approve/reject in **Leave Requests** (super_admin, branch_admin,
  academic_head); each request shows name, code, department, type and days.
- Weekly-Off (WOF) openings are per staff member for every department
  (`teacher_wof_openings.staff_id`); Leave Settings lists all staff with a
  department filter, and the WOF report has a Department column.
