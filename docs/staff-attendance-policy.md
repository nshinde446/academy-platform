# Staff Attendance Policy & Late Fine (FRS DOC-20261130 v1.0)

One rules engine judges every staff day — teaching and non-teaching — and stores
the verdict on the day row so that reports, the teacher portal and payroll all
read the same figures.

## What the FRS asked for → where it lives

| FRS rule | Implementation |
|---|---|
| Day-wise shift per staff (Mon–Sun, weekly off, min hours) | `staff_shift_patterns` (7 rows/staff), `/staff/shifts` |
| One-day override | `staff_shift_overrides`, "One-day shifts" on `/staff/shifts` |
| Late fine by minutes late, no grace, no half-day | `staff_attendance_policy` (branch-wide, defaults **slab** mode / 0 grace / half-day off), `/staff/attendance-rules`; bands in `late_fine_slabs` |
| First punch = IN, last = OUT; only IN = Incomplete | `staff_policy_service.collapse_punches` + `INCOMPLETE` flag |
| Duplicate taps don't create records | punches within `duplicate_punch_seconds` (default 120) collapse |
| Manual punch with mandatory reason | `StaffManualMarkRequest.reason` (min 3 chars), `manual_reason` column, `MANUAL_PUNCH` flag |
| Teacher fined vs FIRST lecture; none → no fine; reschedule uses new time | `PolicyContext.first_lecture` (cancelled excluded, rescheduled time used) |
| Teacher didn't take the lecture → Lecture Missed, no fine | `LECTURE_MISSED` when status `no_show` or another teacher delivered it |
| Non-teaching fined vs shift start (1 min late = late), even if hours complete | `reference_kind = SHIFT` |
| Short hours = flag only | `SHORT_HOURS` flag; only when a minimum is set |
| Work on weekly off / holiday = Comp-off | `COMP_OFF` flag; counts as a worked day so payroll banks it |
| Reports | `/staff/exceptions` (+ Excel: Fine Summary, Late Teaching, Late Non-Teaching, Lecture Missed, Short Hours, Incomplete, Comp-Off, Manual) and staff calendar |
| Past records not rewritten unless admin recalculates | Hourly beat judges *today* only; `/staff/attendance-rules` → Recalculate (≤62 days, audited) |
| Future toggles: half-day, grace, monthly cap | All present in the policy row, off by default |
| Non-teaching in payroll "as per designation" | `staff.staff_type` + per-type required days on the payroll month; type, late days and comp-off in the report |

## Late fine (client update, Dec 2026)

The fine for a late day goes by **minutes late**, for teaching and non-teaching
staff alike (`fine_mode = "slab"`, the default):

| Minutes late | Example (start 8:00) | Fine |
|---|---|---|
| 1–5 | 8:01–8:05 | ₹200 |
| 6–10 | 8:06–8:10 | ₹500 |
| 11+ | 8:11 onwards | ₹1000 |

**Teaching staff** (judged against the first lecture's scheduled start):

```
IF day is weekly off            -> no fine; grant Comp-Off
ELSE IF no lecture scheduled    -> no fine
ELSE IF teacher did not take the first lecture -> flag 'Lecture Missed' (no fine)
ELSE IF arrival > scheduled first-lecture time -> LATE: fine by minutes late (bands above)
ELSE                            -> on time, no fine
(Punch before shift start or before the lecture is always allowed.)
```

**Non-teaching staff** (judged against that day's shift start):

```
IF day is weekly off            -> no fine; grant Comp-Off
ELSE IF punch IN > shift start (even by 1 minute) -> LATE: fine by minutes late (bands above)
ELSE                            -> on time, no fine
(Late fine applies even if total hours are completed later.)
IF total hours < minimum hours  -> flag 'Short Hours' (no fine)
```

The bands live in `late_fine_slabs` (seeded by migration 0066; no edit screen
yet). The old flat amount is still available as `fine_mode = "fixed"`
(`fixed_fine_amount`) on `/staff/attendance-rules`. Prod switched fixed → slab on
2026-12-04 and 1–3 Dec 2026 were recalculated.

## Design choices

- **Stored, explainable verdicts.** Each day row keeps `reference_kind`,
  `reference_at`, the shift applied, `late_minutes`, `fine_amount`, `flags` and
  `evaluated_at`. A fine is never recomputed behind anyone's back; you can always
  answer "why ₹200 on the 4th?".
- **Legacy-safe.** Rows with `evaluated_at IS NULL` (before migration 0076) fall
  back to the old slab calculation in `day_figures`, so nothing changes until an
  admin recalculates. Exceptions page shows how many such rows remain.
- **One pure function.** `evaluate()` has no DB access; `PolicyContext` bulk-loads
  everything for a range so recalculation is O(queries) not O(days).
- **Arrival for teachers** = later of the punch IN and the recorded lecture
  start. Lecture Missed is raised only on an explicit signal, never inferred from
  missing actuals.
- **Staff without a weekly pattern** fall back to their legacy single shift time
  (the migration seeds patterns for everyone from that time).

## Operating it

1. Set staff types and weekly shifts on `/staff/shifts` (select rows → Set weekly shift).
2. Check the rules on `/staff/attendance-rules`.
3. Recalculate from the payroll go-live month (2026-12-01) so December is judged by the new rules.
4. Optionally set per-type required days on `/payroll/setup`.

## How a mature product would extend this (not built)

- **Effective-dated policy and shifts** — versioned rows with `valid_from` so a
  recalculation of March uses March's rules, not today's.
- **Regularisation requests** — staff raise "forgot to punch / was on exam duty"
  from the teacher portal; an approver accepts and the day is re-judged with an
  audit trail, instead of admins typing manual punches.
- **Leave-aware suppression** — approved leave or on-duty for part of a day
  waives the late fine automatically.
- **Late-count rules** — "3 lates = ½ day", escalating fines, or fine waivers
  for the first N lates per month.
- **Notifications** — same-day WhatsApp to the staff member (and weekly digest to
  the HoD) when a fine is applied, reusing the notification queue.
- **Fine ledger with approvals** — fines as ledger entries that a manager can
  waive with a reason before the payroll month closes.
- **Rotating / overnight shifts** — shift templates assigned by roster rather
  than a fixed week (explicitly out of scope in v1.0).
