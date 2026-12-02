"""Plain-language status and explanation for one staff-month.

The report used to show ledger mechanics (Opening / This month / Closing /
Uncovered / Net) and left HR to work out what they meant. This module turns a
report row into:

- a **status** (code + short label) that answers "is this person fine, banking
  extra days, or short?", and
- an **explanation**: the arithmetic behind every number, one line each.

The screen, the PDF/Excel exports and the payslip all use it, so the wording is
identical everywhere.

Vocabulary (one word per idea):
- *Banked days*: the running off-day balance carried month to month.
- *Short days*: days below the required count this month.
- *Unpaid days*: short days the bank could not cover (salary deduction).
"""

from __future__ import annotations

import calendar

# Status codes (stable; the UI keys colours off them).
NO_SETUP = "no_setup"
NO_ATTENDANCE = "no_attendance"
ON_TARGET = "on_target"
EXTRA = "extra"
SHORT_COVERED = "short_covered"
SHORT_OWED = "short_owed"
SHORT_UNPAID = "short_unpaid"
# A draft month that is still running: judged on progress so far.
NOT_STARTED = "not_started"
ON_TRACK = "on_track"
AHEAD = "ahead"
BEHIND = "behind"
NO_ATTENDANCE_YET = "no_attendance_yet"

TONE = {
    NO_SETUP: "muted",
    NO_ATTENDANCE: "danger",
    ON_TARGET: "good",
    EXTRA: "good",
    SHORT_COVERED: "warn",
    SHORT_OWED: "warn",
    SHORT_UNPAID: "danger",
    NOT_STARTED: "muted",
    ON_TRACK: "good",
    AHEAD: "good",
    BEHIND: "warn",
    NO_ATTENDANCE_YET: "danger",
}

# Behind by up to this many days still reads "On track" (a missed punch or
# a day of lag shouldn't flag the whole staff).
_BEHIND_SLACK = 1.0


def n(v: float) -> str:
    """26.0 → "26", 25.5 → "25.5"."""
    f = round(float(v), 2)
    return str(int(f)) if f == int(f) else f"{f:g}"


def days(v: float) -> str:
    v = abs(float(v))
    return f"{n(v)} day" if v == 1 else f"{n(v)} days"


def month_label(year: int, month: int) -> str:
    return f"{calendar.month_name[month]} {year}"


def prev_month_label(year: int, month: int) -> str:
    y, m = (year - 1, 12) if month == 1 else (year, month - 1)
    return month_label(y, m)


def status(row: dict) -> tuple[str, str]:
    """(code, label) for a report row."""
    required = float(row.get("effective_required") or row["required_days"])
    net = float(row["net_days"])
    present = float(row["present_days"])
    # No required days means the month isn't set up yet: every worked day would
    # otherwise read as "extra, banked", which is misleading.
    if required <= 0:
        return NO_SETUP, "Month not set up"
    if row.get("in_progress"):
        return _pace_status(row)
    if present == 0 and float(row["paid_leave_days"]) == 0:
        return NO_ATTENDANCE, "No attendance recorded"
    if net == 0:
        return ON_TARGET, "Complete"
    if net > 0:
        return EXTRA, f"{days(net)} extra, banked"
    if float(row["uncovered_days"]) > 0:
        return SHORT_UNPAID, f"{days(row['uncovered_days'])} unpaid"
    if float(row["balance_out"]) < 0:
        return SHORT_OWED, f"{days(net)} short, owes {days(row['balance_out'])}"
    return SHORT_COVERED, f"{days(net)} short, covered by banked days"


def _pace_status(row: dict) -> tuple[str, str]:
    expected = float(row["expected_so_far"])
    credited = float(row["credited_so_far"])
    if int(row.get("elapsed_working_days") or 0) == 0:
        return NOT_STARTED, "Month just started"
    if credited == 0 and int(row["elapsed_working_days"]) >= 3:
        return NO_ATTENDANCE_YET, "No attendance yet this month"
    diff = credited - expected
    if diff >= 1:
        return AHEAD, f"Ahead by {days(diff)}"
    if diff >= -_BEHIND_SLACK:
        return ON_TRACK, "On track"
    return BEHIND, f"Behind by {days(diff)} so far"


def _short_date(d) -> str:
    return f"{d.day} {calendar.month_abbr[d.month]}"


def _explain_progress(row: dict) -> list[str]:
    required = float(row.get("effective_required") or row["required_days"])
    expected = float(row["expected_so_far"])
    credited = float(row["credited_so_far"])
    gone = int(row["elapsed_working_days"])
    total = int(row["total_working_days"])
    left = max(0, total - gone)
    still = max(0.0, required - credited)
    lines = [
        f"This month is still running. Figures are up to {_short_date(row['as_of'])} "
        f"({gone} of {total} working days gone).",
        f"Required for the whole month: {days(required)}.",
        f"Counted so far: {days(credited)}"
        + (f" (incl. {row['half_days']} half day{'s' if row['half_days'] != 1 else ''})"
           if row.get("half_days") else "") + ".",
        f"Expected by now: {days(expected)}.",
    ]
    diff = credited - expected
    if diff >= 1:
        lines.append(f"Ahead of pace by {days(diff)}.")
    elif diff >= -_BEHIND_SLACK:
        lines.append("On pace for the month.")
    else:
        lines.append(f"Behind pace by {days(diff)}.")
    lines.append(
        f"Still needed: {days(still)} in the {left} working day{'s' if left != 1 else ''} left."
        if still > 0 else "Already met the month's requirement."
    )
    b_in = float(row["balance_in"])
    lines.append(
        f"Banked days at the start: {n(b_in)}. They change only when the month is finalised."
    )
    fine = float(row.get("late_fine_total") or 0)
    if fine > 0:
        lines.append(f"Late fine so far: ₹{n(fine)}.")
    return lines


def explain(row: dict, year: int, month: int) -> list[str]:
    """The arithmetic behind the row, one plain sentence per step."""
    required = float(row["required_days"])
    makeup = float(row.get("makeup_days") or 0)
    effective = float(row.get("effective_required") or required + makeup)
    present = float(row["present_days"])
    half = int(row.get("half_days") or 0)
    paid = float(row["paid_leave_days"])
    counted = present + paid
    net = float(row["net_days"])
    b_in = float(row["balance_in"])
    b_out = float(row["balance_out"])
    unpaid = float(row["uncovered_days"])

    if effective > 0 and row.get("in_progress"):
        return _explain_progress(row)
    if effective <= 0:
        return [
            "This month is not set up yet, so there is nothing to compare "
            "attendance against. Set the required days in Month Setup.",
            f"Worked so far: {days(present)}.",
        ]

    lines: list[str] = []
    req = f"Required: {days(required)}"
    if makeup:
        req += f" + {days(makeup)} make-up from an approved request = {days(effective)}"
    elif effective != required:
        req += f" (reduced to {days(effective)} for holidays)"
    lines.append(req + ".")

    worked = f"Worked: {days(present)}"
    if half:
        worked += f" (incl. {half} half day{'s' if half != 1 else ''})"
    if paid:
        worked += f" + {days(paid)} paid holiday/leave = {days(counted)} counted"
    lines.append(worked + ".")

    if net == 0:
        lines.append("Result: exactly on target. Banked days unchanged.")
    elif net > 0:
        lines.append(f"Result: {days(net)} extra.")
    else:
        lines.append(f"Result: {days(net)} short.")

    carried = (
        f"Banked days at the start: {n(b_in)} (carried from {prev_month_label(year, month)})."
        if b_in != 0 else "Banked days at the start: 0."
    )
    lines.append(carried)
    if b_out != b_in:
        lines.append(f"Banked days at the end: {n(b_in)} {'+' if b_out > b_in else '−'} "
                     f"{n(abs(b_out - b_in))} = {n(b_out)}.")
    if b_out < 0:
        lines.append(f"A negative balance means {days(b_out)} are owed and must be "
                     "made up by working extra days later.")
    if unpaid > 0:
        lines.append(f"Unpaid: {days(unpaid)} the bank could not cover (salary deduction).")
    deferred = float(row.get("deferred_days") or 0)
    if deferred > 0:
        lines.append(f"Deferred: {days(deferred)} to be made up next month (approved request).")
    fine = float(row.get("late_fine_total") or 0)
    if fine > 0:
        lines.append(f"Late fine: ₹{n(fine)}.")
    return lines


def annotate(row: dict, year: int, month: int) -> dict:
    """Add status_code / status_label / status_tone / explanation to a row."""
    code, label = status(row)
    row["status_code"] = code
    row["status_label"] = label
    row["status_tone"] = TONE[code]
    row["explanation"] = explain(row, year, month)
    return row
