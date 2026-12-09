# Staff Prior Intimation & Late Fine Review

Spec: *Feature Specification: Staff Prior Intimation & Late Fine Review System*
(Matrix Science Academy, 8 Dec 2026). Migration `0083`.

## What it does

| Who | Where | What |
|---|---|---|
| Staff (any department) | Staff Portal → **Late Arrival** | Inform in advance: date, expected arrival time, required reason. |
| Admin | Bell + Home → **Upcoming Leaves & Late Arrivals** | Notified on each notice and leave; sees the next 14 days. |
| HR / Admin | Staff → Late Fine Report → **Late fine review** | Every fined day with the reason; **Keep** or **Waive** per day. |

**Key rule:** a notice never cancels a fine by itself. The fine applies by the
normal rules ([staff-attendance-policy.md](staff-attendance-policy.md)); the
reason is shown to HR, who decide.

## Notifications (in-app bell)

| When | To | Message |
|---|---|---|
| Late arrival submitted (today) | admins | `Staff [Name] is arriving late today at [Time]. Reason: …` |
| Late arrival submitted (future) | admins | `Staff [Name] will arrive late on Tue 12 Dec at [Time]. Reason: …` |
| Notice updated / cancelled | admins | same, marked "(updated)" / "cancelled" |
| Leave applied | admins | `Staff [Name] has applied for casual leave: 12 Dec – 13 Dec (awaiting approval).` |
| Leave approved | other admins | `Staff [Name] is on Leave: 12 Dec – 13 Dec.` |
| Fine kept / waived | the staff member | `Your late fine of ₹200 for 8 Dec has been waived. Note: …` |

Admins = active users with `super_admin`, `branch_admin` or `academic_head`
whose primary branch is the branch (or unset).

## Decisions taken for the spec's §6 questions

1. **Deadline:** none. A notice is accepted for today (before punching in, and
   only while the expected time is still ahead) or up to 30 days ahead. A notice
   sent after that day's reference time (shift start / first lecture) is tagged
   **Informed after start** for HR.
2. **HR note:** optional on both Keep and Waive; the staff member sees it.
3. **Staff see the decision:** yes. It shows in the portal (Attendance, Overview,
   Late Arrival history), and they are notified.
4. **Arrived later than informed:** tagged **Later than informed** in the review
   and the report.

Other rules:
- One notice per person per day. Submitting again updates it.
- It can be cancelled until the person punches in that day.
- No notice on a day with a pending or approved full-day leave.
- Fine decisions are locked once that month's payroll is CLOSED/LOCKED.

## How a waiver flows

The decision is stored on the day row (`staff_daily_attendance.fine_decision`
KEEP | WAIVE, plus note/by/at). `fine_amount` keeps the original fine, and a
**Recalculate** does not clear the decision.

`staff_policy_service.day_figures()` is the single function every fine reader
uses (late-fine PDF/Excel, day register, exceptions, staff portal, payroll). It
applies a WAIVE: `fine` → 0, with `fine_raw` / `fine_decision` / `waived` for
display. A waived day therefore drops out of payroll's late-fine total
automatically.

## Report columns

The Staff Late Fine Report (PDF/Excel) gains:
- **Prior Intimation**: e.g. `Expected 10:40 — Vehicle breakdown [Later than informed]`,
  or `No reason available`.
- **HR Decision**: `Not reviewed` / `Kept — note` / `Waived (was Rs 200) — note`.

The total excludes waived days.

## API

| Method | Path | Who |
|---|---|---|
| GET/POST | `/api/v1/me/late-arrivals` | staff portal (self) |
| DELETE | `/api/v1/me/late-arrivals/{id}` | staff portal (self) |
| GET | `/api/v1/admin/leave-requests/upcoming?branch_id&days=14` | super/branch admin, academic head, payroll admin |
| GET | `/api/v1/staff/late-fine-review?branch_id&start&end[&only_intimated][&decision=PENDING\|KEEP\|WAIVE]` | super/branch admin, payroll admin |
| POST | `/api/v1/staff/late-fine-review/{day_id}/decision?branch_id` `{decision, note}` | super/branch admin, payroll admin |

Every write is audit-logged.
