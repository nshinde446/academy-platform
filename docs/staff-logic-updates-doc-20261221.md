# DOC-20261221 — leave carry-forward, backdated late arrival, rank ties

Feature Specification & Logic Document dated 21 December 2026 (v1.0). Migration
**0085**. The client's answers to the document's confirmation points are below;
anything not listed there follows the document as written.

## Client decisions (confirmation points)

| # | Question | Decision |
|---|---|---|
| — | What is "Current Month Leave"? | The month's weekly-off allowance from Payroll Month Setup: days in month − Required Days |
| 1 | Does working a holiday/off day add to the balance? | **Add** (+1 per holiday worked, half day +0.5) |
| 2 | Cap or expiry on carry-forward? | No cap, no expiry |
| 3 | Leave taken more than the balance? | The balance **goes negative** and carries into next month |
| 4 | Opening Balance edited later? | Recalculate months not yet closed; closed payroll months keep their figures |
| 5 | Does a late arrival reason remove the fine? | No — HR keeps or waives it (unchanged behaviour) |
| 6 | Equal on total and every subject? | Same rank, alphabetical by name |

## §1 Leave carry-forward (`teacher_portal/services/wof_service.py`)

Each month, for every staff member:

```
Total Available = Carry-Forward + Current Month Leave + Holidays Worked
Remaining       = Total Available − Leave Taken   → next month's Carry-Forward
```

- **Opening Balance** — Super Admin, Leave Settings → "Leave balances". It is
  the Carry-Forward into the month after its "as of" date. Without one, the
  balance starts at 0 in the branch's first payroll month that is set up.
- **Current Month Leave** — floor(days in month − Required Days). Required
  Days come from Payroll Month Setup (teaching / non-teaching target). A month
  that is not set up uses the `wof_required_days` setting (24).
- **Holidays Worked** — a timetable holiday or Month Setup paid holiday on which
  the staff member was present (half day 0.5).
- **Leave Taken** — past days of the month (up to yesterday) not worked:
  absences, unworked fixed weekly offs and WOF/LEAVE; a half day counts 0.5.
  Days on an approved Casual / Sick / Paid leave or LWP are **not** counted —
  they come out of their own yearly quota (or are unpaid).
- **Closed months** — when a payroll month is closed its figures are stored in
  `staff_leave_month_balances`; reopening the month deletes them so it is
  recalculated. Hooks: `payroll/services/month_service.change_lifecycle`.
- **WOF/LEAVE** applications in the running month are limited to the Remaining
  Balance (carry-forward included) minus WOF/LEAVE already planned.
- **Staff login** — Leave page shows the §1.4 Leave Summary; the Attendance page
  shows the balance line. Payroll pay figures are unchanged.

## §2 Backdated late arrival (`teacher_portal/services/late_intimation_service.py`)

A late arrival reason can be submitted for today or any of the last **7
calendar days** (Sundays and holidays count; today − 7 is the last allowed
date), with the actual arrival time. It is flagged "informed after arrival",
admins are notified with the day, and the fine stays until HR decides. Early
leave notices still need today or a later date.

## §3 Rank list (`tests/services/test_service.rank_order`)

- Same total → same rank; the next rank skips (1, 1, 1, 4).
- Display order for equal totals: PCM Maths → Physics → Chemistry; PCB Biology
  (Botany + Zoology) → Physics → Chemistry; higher first; then name A–Z.
- Screen, PDF and Excel note: "Equal totals share the same rank; listed by …".
- The compiled (multi-test) rank list in Performance is separate and keeps its
  own configurable tie-break rules.
