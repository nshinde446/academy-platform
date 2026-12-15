# Staff, Teacher Portal & Rank List updates (DOC-20261212)

Client: Matrix Science Academy · Spec: *Feature Specification Document — Staff,
Teacher Portal and Rank List Updates* (12 Dec 2026) · Migration **0084**.

| # | Area | What changed | Where |
|---|------|--------------|-------|
| 1 | Late Fine Report | Column "Reference Time" → **First Lecture Time** (non-teaching staff: **Shift Start Time**, since they are judged on the shift) | `attendance/services/staff_late_fine_service.py` |
| 2 | Leave | New type **WOF/LEAVE** (`wof`) | `teacher_portal/services/leave_service.py`, portal Leave page |
| 3 | Staff attendance | **Automatic WOF**: first *Total − Required* absences of a month show as WOF | `attendance/services/staff_wof_service.py` |
| 4 | Staff intimation | Late reason **any time during the day** (also after punching in) + new **Early Leave** | `teacher_portal/services/late_intimation_service.py`, portal *Late / Early* page |
| 5 | Teacher login | Teacher sets **First Lecture Time** for a day; the late fine is judged against it | `teacher_portal/services/first_lecture_service.py`, portal *First Lecture* page |
| 6 | Star system | Stars **awarded automatically** per the spec table; deductions detected from attendance/lectures, conduct deductions set by the approver | `teacher_portal/services/star_rules.py`, `assessment_catalog.py` |
| 7 | Rank list | **Tie-breakers** (PCM / PCB), **batch name** per student, **colour per batch** | `tests/services/test_service.get_ranklist`, `ranklist_export.py`, rank list UI |

## Rules as built (decisions taken where the spec was silent)

### §2 WOF/LEAVE
- No yearly quota. It uses the month's WOF allowance. The Leave page shows
  **"WOF left this month"** = allowance − WOFs already used − WOF/LEAVE planned.
- Applying for more WOF/LEAVE in the running month than is left is blocked. Other
  months are not checked, because their allowance isn't known until Month Setup.
- An approved WOF/LEAVE day is an absence, so it is shown as WOF while inside the
  allowance.

### §3 Automatic WOF
- Allowance = days in month − Required days from **Payroll Month Setup**. The
  teaching / non-teaching target is used when it is set. Fractions round down,
  e.g. 30 − 24.5 → 5.
- An **absence** is a past day with no attendance that is not a holiday (timetable
  or paid holiday) and not a fixed weekly-off day. They are marked in date order.
- Fixed weekly offs (if a staff member has weekly-off days set) use the same
  allowance first, so the total days off never exceed *Total − Required*.
- Today is never marked. The running month is marked up to yesterday.
- **Month not set up → nothing is marked** and absences stay Absent.
- Display only. Payroll already counts present days against Required days, so
  payroll figures do not change.
- Shown in: the staff day register, the Date-Wise report (new **WOF** code and
  total), the Performance grid, the Absent list reports (WOF days are left out),
  and the portal Attendance page.

### §4 Late arrival / Early leave
- Same page, with two kinds: Late arrival (arrival time + reason) and Early leave
  (leaving time + reason).
- Allowed for today and up to 30 days ahead. **Past days are closed**: "later the
  same day" is honoured, "next day" is not.
- A late reason submitted after punching in is flagged **"Informed after
  arrival"** to HR. It shows in the review and in the report, and the "Later than
  informed" check is skipped for it.
- Notices can be edited or cancelled until the day is over.
- Admins are notified. Early leaves show on Home → *Upcoming Leaves & Late
  Arrivals* and in the staff day register.

### §5 Teacher First Lecture Time
- **Teaching staff only.** Allowed for today and up to 30 days ahead.
- **Anti-abuse rule:** for today it can be set, changed or removed only while
  the day's current first lecture time (the one already set, else the
  timetable's) has not passed, and the new time must be later than now. A late
  teacher therefore can't move the time after arriving.
- The day is judged on the teacher's first punch against the set time. Flag
  `LECTURE_SET` ("1st lecture set") is added. The report's *Judged Against*
  column reads "First lecture (set by teacher)".
- Admins are notified, and an already-punched day is re-judged immediately.

### §6 Automatic stars
- Each item has a **star value** (admin-editable). Count items score count × value
  (3 lectures → +3). Yes/No items score the value once. Deductions are negative.
- **Final Total Star = earned + deductions**, computed on the server. The manual
  1–5 category rating is gone.
- **System-detected deductions** are recomputed on save, on submit and on approval:
  - **informed leave** −1: a leave applied before 9:00 PM the previous day.
  - **uninformed leave** −2: a leave applied later than that, or absent on a
    lecture day with no leave.
  - **late entry** −1 per lecture that started late.
  - **off lecture** −1 per scheduled lecture not taken.
  - **short lecture** −1 per lecture that ended early.
  - **no punch** −1: punched in with no punch-out, or taught without punching in.
  - A WOF/LEAVE is not a leave deduction, and on a leave day the lecture and punch
    deductions are not added on top.
- **Office-rule deductions** (break misuse, mobile misuse, improper dress,
  misbehaviour) are set by the **approver** when approving. A teacher can't
  fairly self-report these.
- The existing catalog is upgraded in place the first time it loads. Items are
  renamed to the spec wording, IDs are kept, and the retired items (Supervision,
  Planned Leave, Half Day) are switched off.

### §7 Rank list
- A test with any Biology-family subject (Biology / Botany / Zoology, summed) is
  **PCB**: Biology → Physics → Chemistry → Maths. Otherwise it is **PCM**: Maths →
  Physics → Chemistry. Only subjects the test has are checked, and an absent
  subject counts as 0.
- Students equal on everything still share a rank.
- Single-total (OMR) tests have no subject marks, so ties stay shared as before.
- Multi-batch test: the student's batch shows as a coloured pill beside the name.
  The PDF and Excel get a coloured **Batch** column, and the tie-break rule is
  printed under the table.

## Open points for the client
1. "Uninformed leave (considered as 1.5 day leave)": built as the −2 star
   deduction only. The **1.5-day payroll effect is not applied** and needs
   confirmation of how it should hit salary.
2. PCB third subject: Chemistry is checked before Maths (spec says
   "Maths / Chemistry").
3. Late / short lecture deductions use the strict lecture timing already used for
   the lecture KPI (any minute late or early counts).
