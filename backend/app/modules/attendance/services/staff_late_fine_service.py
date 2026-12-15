"""Staff Late Fine Report (requirement doc).

Late minutes = IN Time − First Lecture Start Time for the same date (minute
precision, seconds ignored; never negative). The fine comes from configurable
slabs (``late_fine_slabs``). One shared function (:func:`late_minutes` +
:func:`fine_for`) feeds both the data and every export so the numbers always
match. No forgiveness rule until the client confirms (every late day is fined
strictly per the slabs).
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings
from app.modules.attendance.models.attendance_models import (
    LateFineSlab,
    StaffDailyAttendance,
)
from app.modules.attendance.services import daily_service
from app.modules.attendance.services import staff_export_service as ex
from app.modules.attendance.time_utils import get_tz
from app.modules.staff.models.staff_models import Staff

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF_MIME = "application/pdf"


def _parse_hhmm(value: str | None) -> tuple[int, int] | None:
    """Parse a wall-clock time the staff's First Lecture Start Time is entered
    as. Tolerant of the separator the academy actually uses: ``08:00``, ``08.00``
    (dot), ``8-00``, ``0800`` and ``800`` all parse to (8, 0). Returns None only
    when no valid hour/minute can be read."""
    if value is None:
        return None
    digits = re.findall(r"\d+", str(value))
    if len(digits) >= 2:
        h, m = int(digits[0]), int(digits[1])
    elif len(digits) == 1 and len(digits[0]) in (3, 4):
        d = digits[0].zfill(4)  # "800" -> "0800"
        h, m = int(d[:2]), int(d[2:])
    else:
        return None
    return (h, m) if 0 <= h < 24 and 0 <= m < 60 else None


def late_minutes(start_hhmm: str | None, in_local: datetime | None) -> int:
    """Whole minutes late = local IN minute-of-day − shift-start minute-of-day,
    floored at 0 (early/on-time = 0). Seconds are ignored."""
    hm = _parse_hhmm(start_hhmm)
    if hm is None or in_local is None:
        return 0
    start = hm[0] * 60 + hm[1]
    arrived = in_local.hour * 60 + in_local.minute
    return max(0, arrived - start)


def fine_for(minutes: int, slabs: list[LateFineSlab]) -> tuple[float, LateFineSlab | None]:
    """The fine + matching slab for ``minutes`` late. 0 minutes → no fine."""
    if minutes <= 0:
        return 0.0, None
    for slab in slabs:
        if minutes >= slab.min_minutes and (slab.max_minutes is None or minutes <= slab.max_minutes):
            return slab.fine_amount, slab
    return 0.0, None


def start_for_day(day: date, staff: Staff) -> str:
    """The "First Lecture Start Time" to judge a given day against. A staff
    member's own ``shift_start`` wins when set; otherwise the institute shift —
    08:00 on weekdays (Mon–Fri), 10:00 on the weekend (Sat/Sun)."""
    if staff.shift_start:
        return staff.shift_start
    s = get_settings()
    return s.LATE_FINE_WEEKEND_START if day.weekday() >= 5 else s.LATE_FINE_WEEKDAY_START


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _fmt_in(in_local: datetime | None) -> str:
    return in_local.strftime("%H:%M") if in_local else "—"


async def _load_slabs(session: AsyncSession) -> list[LateFineSlab]:
    return list((await session.execute(
        select(LateFineSlab).where(LateFineSlab.is_deleted == False)  # noqa: E712
        .order_by(LateFineSlab.min_minutes)
    )).scalars().all())


async def generate(
    session: AsyncSession, *, branch_id: uuid.UUID, staff_id: uuid.UUID,
    start: date, end: date, fmt: str,
) -> tuple[str, bytes, str]:
    """The Staff Late Fine Report for one staff member over [start, end], as PDF
    or Excel. Default rows = every date in the range with an IN punch."""
    if fmt not in ("pdf", "xlsx"):
        raise HTTPException(status_code=422, detail="fmt must be pdf or xlsx")
    if start > end:
        raise HTTPException(status_code=422, detail="From date must not be after To date")

    staff = (await session.execute(
        select(Staff).where(Staff.id == staff_id, Staff.is_deleted == False)  # noqa: E712
    )).scalar_one_or_none()
    if staff is None or staff.branch_id != branch_id:
        raise HTTPException(status_code=404, detail="Staff not found in this branch")

    tz_name = await daily_service.branch_timezone(session, branch_id)
    tz = get_tz(tz_name)
    slabs = await _load_slabs(session)

    days = (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.staff_id == staff_id,
            StaffDailyAttendance.branch_id == branch_id,
            StaffDailyAttendance.attendance_date >= start,
            StaffDailyAttendance.attendance_date <= end,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
            StaffDailyAttendance.first_in.isnot(None),
        ).order_by(StaffDailyAttendance.attendance_date)
    )).scalars().all()

    from app.modules.attendance.services import staff_policy_service as policy

    from app.modules.attendance.services import staff_fine_review_service as review

    pol = await policy.get_policy(session, branch_id)
    intimations = await review.intimations_by_day(
        session, branch_id=branch_id, start=start, end=end, staff_id=staff_id)
    rows: list[dict] = []
    any_evaluated = False
    for d in days:
        in_utc = d.first_in
        if in_utc is not None and in_utc.tzinfo is None:
            in_utc = in_utc.replace(tzinfo=timezone.utc)  # stored UTC; SQLite drops tzinfo
        in_local = in_utc.astimezone(tz) if in_utc else None
        fig = policy.day_figures(d, staff, tz_name, slabs)
        any_evaluated = any_evaluated or fig["evaluated"]
        mins, fine = fig["late_minutes"], fig["fine"]
        if fig["evaluated"]:
            _, slab = fine_for(mins, slabs) if pol.fine_mode == "slab" else (0, None)
            color = slab.color_hex if slab else ("#FF6B6B" if mins > 0 else None)
        else:
            _, slab = fine_for(mins, slabs)
            color = slab.color_hex if slab else None
        rows.append({
            "date": d.attendance_date.strftime("%d-%m-%Y"),
            "start": fig["reference"] or "—",
            "in": _fmt_in(in_local),
            "late_in": _hhmm(mins),
            "late_minutes": mins,
            "fine": fine,
            "color": color,
            "basis": (
                _BASIS_SET if policy.LECTURE_SET in fig["flags"]
                else _BASIS.get(fig["reference_kind"], "—")),
            "flags": ", ".join(policy.FLAG_LABELS[f] for f in fig["flags"]),
            "intimation": _intimation_text(
                intimations.get((staff.id, d.attendance_date)), d.attendance_date,
                in_local, fig["reference"], tz) if fig["fine_raw"] > 0 else "",
            "decision": _decision_text(fig, d.fine_decision_note),
        })

    total = policy.cap_monthly(sum(r["fine"] for r in rows), pol)
    name = f"{staff.first_name} {staff.last_name}".strip()
    period = f"{start.strftime('%d-%m-%Y')} to {end.strftime('%d-%m-%Y')}"
    base = f"LateFine_{staff.emp_code}_{start.isoformat()}_to_{end.isoformat()}"
    brand = get_settings().ACADEMY_BRAND_NAME
    gen = ex.generated_stamp(tz_name)
    note_heading, note_lines = (
        _policy_note(pol) if any_evaluated and pol.fine_mode == "fixed" else _fine_note(slabs)
    )
    report = {
        "brand": brand, "emp_code": staff.emp_code, "name": name,
        "staff_type": "Teaching" if staff.staff_type == "TEACHING" else "Non-Teaching",
        "headers": _headers(staff.staff_type),
        "period": period, "rows": rows, "total": total,
        "note_heading": note_heading, "note_lines": note_lines,
    }

    if fmt == "xlsx":
        return f"{base}.xlsx", _xlsx(report), XLSX_MIME
    return f"{base}.pdf", await ex.render_html_to_pdf(_html(report, gen)), PDF_MIME


# ── Renderers ────────────────────────────────────────────────────────────────

_HEADERS = ["Date", "First Lecture Time", "IN Time", "Late IN",
            "Late Minutes", "Fine Amount", "Judged Against", "Flags",
            "Prior Intimation", "HR Decision"]


def _headers(staff_type: str | None) -> list[str]:
    """Column 2 is "First Lecture Time" (DOC-20261212 §1, was "Reference
    Time"). Non-teaching staff are judged on their shift start, not a lecture,
    so their report names it "Shift Start Time"."""
    if staff_type == "TEACHING":
        return list(_HEADERS)
    return [_HEADERS[0], "Shift Start Time", *_HEADERS[2:]]


def _intimation_text(i, day, in_local, reference_hhmm, tz) -> str:
    """The staff member's advance reason for a fined day (spec §4), e.g.
    ``Expected 10:40 — Vehicle breakdown [Later than informed]``."""
    if i is None:
        return "No reason available"
    from app.modules.attendance.services import staff_fine_review_service as review

    f = review.intimation_flags(
        i, day=day, in_local=in_local, reference_hhmm=reference_hhmm, tz=tz)
    tags = []
    if f["informed_after_arrival"]:
        tags.append("Informed after arrival")
    elif f["informed_after_start"]:
        tags.append("Informed after start")
    if f["arrived_after_expected"]:
        tags.append("Later than informed")
    text = (i.reason if f["informed_after_arrival"]
            else f"Expected {i.expected_arrival} — {i.reason}")
    return text + (f" [{'; '.join(tags)}]" if tags else "")


def _decision_text(fig: dict, note: str | None) -> str:
    if fig.get("fine_raw", 0) <= 0:
        return ""
    d = fig.get("fine_decision")
    if d is None:
        return "Not reviewed"
    text = f"Waived (was Rs {fig['fine_raw']:g})" if d == "WAIVE" else "Kept"
    return text + (f" — {note}" if note else "")

_BASIS = {"LECTURE": "First lecture", "SHIFT": "Shift start"}
_BASIS_SET = "First lecture (set by teacher)"

# The fine-slab note printed below the table (like the Faculty Report policy
# note). Built from the live slabs so it always matches what is actually charged.
_FINE_NOTE_HEADING = "NOTES:"


def _fine_note(slabs: list[LateFineSlab]) -> tuple[str, list[str]]:
    """Heading + one line per fine slab, in minutes-late order, e.g.
    ``1 to 5 min = Rs 200`` / ``11 min & above = Rs 1000``."""
    if not slabs:
        return _FINE_NOTE_HEADING, []
    lines = [
        "Late fine is based on the minutes late "
        "(IN Time − First Lecture Start Time):"
    ]
    for s in slabs:
        rng = (
            f"{s.min_minutes} min & above" if s.max_minutes is None
            else f"{s.min_minutes} to {s.max_minutes} min"
        )
        lines.append(f"{rng} = Rs {s.fine_amount:g}")
    return _FINE_NOTE_HEADING, lines


def _policy_note(pol) -> tuple[str, list[str]]:
    """Note for the FRS fixed-fine policy: teachers vs first lecture,
    non-teaching vs shift start, the amount and grace."""
    lines = [
        "Teachers are judged on their first lecture of the day; non-teaching "
        "staff on that day's shift start.",
        f"Late (even by 1 minute after {pol.grace_minutes} min grace) = fixed "
        f"fine Rs {pol.fixed_fine_amount:g} per late day.",
        "Weekly off / holiday work = Comp-Off (no fine). Short hours are "
        "mentioned only (no fine).",
    ]
    if pol.monthly_fine_cap is not None:
        lines.append(f"Monthly fine capped at Rs {pol.monthly_fine_cap:g}.")
    return _FINE_NOTE_HEADING, lines


def _note_html(r: dict) -> str:
    if not r.get("note_lines"):
        return ""
    lines = "".join(f"<div>{ex._esc(ln)}</div>" for ln in r["note_lines"])
    return (
        "<div class='sub' style='margin-top:14px'>"
        f"<b>{ex._esc(r['note_heading'])}</b>{lines}</div>"
    )


def _html(r: dict, gen: str) -> str:
    ths = "".join(f"<th>{ex._esc(h)}</th>" for h in r.get("headers", _HEADERS))
    body = "".join(
        "<tr>"
        f"<td class='c'>{ex._esc(row['date'])}</td>"
        f"<td class='c'>{ex._esc(row['start'])}</td>"
        f"<td class='c'>{ex._esc(row['in'])}</td>"
        f"<td class='c'>{ex._esc(row['late_in'])}</td>"
        f"<td class='c'"
        + (f" style='background:{row['color']}'" if row["color"] else "")
        + f">{row['late_minutes']}</td>"
        f"<td class='c'>{int(row['fine'])}</td>"
        f"<td class='c'>{ex._esc(row.get('basis', ''))}</td>"
        f"<td>{ex._esc(row.get('flags', ''))}</td>"
        f"<td>{ex._esc(row.get('intimation', ''))}</td>"
        f"<td>{ex._esc(row.get('decision', ''))}</td>"
        "</tr>"
        for row in r["rows"]
    )
    empty = "" if r["rows"] else "<p class='sub'>No attendance data for this selection.</p>"
    total_row = (
        f"<tr><td colspan='5' style='text-align:right;font-weight:bold'>Total Fine</td>"
        f"<td class='c' style='font-weight:bold'>{int(r['total'])}</td><td colspan='4'></td></tr>"
        if r["rows"] else ""
    )
    doc = (
        f"<h1>{ex._esc(r['brand'])} — Staff Late Fine Report</h1>"
        f"<p class='sub'>Empcode: {ex._esc(r['emp_code'])} · {ex._esc(r['name'])} · "
        f"{ex._esc(r.get('staff_type', ''))} · {ex._esc(r['period'])}</p>"
        f"<table><tr>{ths}</tr>{body}{total_row}</table>{empty}{_note_html(r)}"
    )
    return ex._doc(doc, gen)


def _xlsx(r: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Late Fine"
    ws["A1"] = r["brand"]
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "Staff Late Fine Report"
    ws["A2"].font = Font(bold=True, size=12)
    ws["A3"] = f"Empcode: {r['emp_code']} · {r['name']} · {r.get('staff_type', '')}"
    ws["A4"] = r["period"]

    head = 6
    for c, h in enumerate(r.get("headers", _HEADERS), start=1):
        ws.cell(row=head, column=c, value=h).font = Font(bold=True)
    for i, row in enumerate(r["rows"], start=head + 1):
        ws.cell(row=i, column=1, value=row["date"])
        ws.cell(row=i, column=2, value=row["start"])
        ws.cell(row=i, column=3, value=row["in"])
        ws.cell(row=i, column=4, value=row["late_in"])
        cell = ws.cell(row=i, column=5, value=row["late_minutes"])
        if row["color"]:
            hexval = row["color"].lstrip("#").upper()
            cell.fill = PatternFill("solid", fgColor=hexval)
        ws.cell(row=i, column=6, value=int(row["fine"]))
        ws.cell(row=i, column=7, value=row.get("basis", ""))
        ws.cell(row=i, column=8, value=row.get("flags", ""))
        ws.cell(row=i, column=9, value=row.get("intimation", ""))
        ws.cell(row=i, column=10, value=row.get("decision", ""))
    if r["rows"]:
        tr = head + 1 + len(r["rows"])
        ws.cell(row=tr, column=4, value="Total Fine").font = Font(bold=True)
        ws.cell(row=tr, column=6, value=int(r["total"])).font = Font(bold=True)
        last = tr
    else:
        ws.cell(row=head + 1, column=1, value="No attendance data for this selection.")
        last = head + 1

    # Fine-slab note below the table (mirrors the PDF).
    if r.get("note_lines"):
        nr = last + 2
        ws.cell(row=nr, column=1, value=r["note_heading"]).font = Font(bold=True)
        for i, ln in enumerate(r["note_lines"], start=1):
            ws.cell(row=nr + i, column=1, value=ln)

    for c, w in enumerate((12, 16, 10, 10, 14, 14, 16, 30, 40, 26), start=1):
        from openpyxl.utils import get_column_letter
        ws.column_dimensions[get_column_letter(c)].width = w
    return ex._xlsx_bytes(wb)
