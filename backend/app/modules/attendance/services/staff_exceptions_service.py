"""Staff attendance exceptions + fine summary (FRS §8 reports).

One query over the stored day evaluations feeds every list the FRS asks for:

- daily late list (teaching and non-teaching separately) with fine amount,
- Lecture Missed list, Short Hours list, Incomplete punch list (to fix with a
  manual punch), Comp-Off register,
- monthly fine summary per staff and total,
- a staff-wise month calendar.

The same numbers feed the Excel export, so screen and file always match.
"""

from __future__ import annotations

import uuid
from calendar import monthrange
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.attendance.services import staff_policy_service as policy
from app.modules.attendance.services.daily_service import branch_timezone
from app.modules.attendance.time_utils import get_tz
from app.modules.staff.models.staff_models import Department, Staff

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_RANGE_DAYS = 62


def _name(s: Staff) -> str:
    return " ".join(x for x in (s.title, s.first_name, s.last_name) if x)


def _t(dt: datetime | None, tz) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).strftime("%H:%M")


async def exceptions(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    start: date,
    end: date,
    staff_type: str | None = None,
    department_id: uuid.UUID | None = None,
    staff_id: uuid.UUID | None = None,
) -> dict:
    if start > end:
        raise HTTPException(status_code=422, detail="From date must not be after To date")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail=f"Pick at most {MAX_RANGE_DAYS} days")
    if staff_type is not None and staff_type not in policy.STAFF_TYPES:
        raise HTTPException(status_code=422, detail="staff_type must be TEACHING or NON_TEACHING")

    tz_name = await branch_timezone(session, branch_id)
    tz = get_tz(tz_name)
    pol = await policy.get_policy(session, branch_id)
    slabs = await policy.load_slabs(session)

    q = select(Staff).where(Staff.branch_id == branch_id, Staff.is_deleted == False)  # noqa: E712
    if staff_type:
        q = q.where(Staff.staff_type == staff_type)
    if department_id:
        q = q.where(Staff.department_id == department_id)
    if staff_id:
        q = q.where(Staff.id == staff_id)
    staff = {s.id: s for s in (await session.execute(q)).scalars().all()}
    depts = {
        d.id: d.name for d in (await session.execute(
            select(Department).where(Department.branch_id == branch_id)
        )).scalars().all()
    }

    day_rows = [] if not staff else (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.branch_id == branch_id,
            StaffDailyAttendance.attendance_date >= start,
            StaffDailyAttendance.attendance_date <= end,
            StaffDailyAttendance.staff_id.in_(list(staff)),
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        ).order_by(StaffDailyAttendance.attendance_date)
    )).scalars().all()

    rows: list[dict] = []
    summary: dict[uuid.UUID, dict] = {}
    unevaluated = 0
    for r in day_rows:
        s = staff[r.staff_id]
        fig = policy.day_figures(r, s, tz_name, slabs)
        if not fig["evaluated"]:
            unevaluated += 1
        stype = r.staff_type or s.staff_type or policy.NON_TEACHING
        sm = summary.setdefault(s.id, {
            "staff_id": s.id, "emp_code": s.emp_code, "name": _name(s),
            "department": depts.get(s.department_id, "—"), "designation": s.designation,
            "staff_type": s.staff_type or policy.NON_TEACHING,
            "present_days": 0, "late_days": 0, "fine_raw": 0.0,
            **{f.lower(): 0 for f in policy.ALL_FLAGS if f != policy.LATE},
        })
        if r.first_in is not None:
            sm["present_days"] += 1
        for f in fig["flags"]:
            if f == policy.LATE:
                sm["late_days"] += 1
            else:
                sm[f.lower()] += 1
        sm["fine_raw"] += fig["fine"]
        if not fig["flags"]:
            continue
        rows.append({
            "date": r.attendance_date,
            "staff_id": s.id, "emp_code": s.emp_code, "name": _name(s),
            "department": depts.get(s.department_id, "—"),
            "designation": s.designation, "staff_type": stype,
            "shift_start": r.shift_start_applied, "shift_end": r.shift_end_applied,
            "reference_kind": fig["reference_kind"], "reference": fig["reference"],
            "in_time": _t(r.first_in, tz), "out_time": _t(r.last_out, tz),
            "work_minutes": int(r.work_minutes or 0),
            "min_work_minutes": r.min_work_minutes_applied or pol.default_min_work_minutes,
            "late_minutes": fig["late_minutes"], "fine": fig["fine"],
            "flags": fig["flags"], "manual_reason": r.manual_reason,
            "day_status": r.day_status,
        })

    summ = []
    for sm in sorted(summary.values(), key=lambda x: x["emp_code"]):
        raw = round(sm.pop("fine_raw"), 2)
        sm["fine_total"] = policy.cap_monthly(raw, pol)
        sm["fine_before_cap"] = raw
        summ.append(sm)
    return {
        "start": start, "end": end,
        "rows": rows,
        "summary": summ,
        "totals": {
            "fine_total": round(sum(x["fine_total"] for x in summ), 2),
            "late_days": sum(x["late_days"] for x in summ),
            "lecture_missed": sum(x["lecture_missed"] for x in summ),
            "short_hours": sum(x["short_hours"] for x in summ),
            "incomplete": sum(x["incomplete"] for x in summ),
            "comp_off": sum(x["comp_off"] for x in summ),
            "manual_punch": sum(x["manual_punch"] for x in summ),
            "no_shift": sum(x["no_shift"] for x in summ),
        },
        "unevaluated_days": unevaluated,
        "policy": {
            "fine_mode": pol.fine_mode, "fixed_fine_amount": pol.fixed_fine_amount,
            "grace_minutes": pol.grace_minutes, "monthly_fine_cap": pol.monthly_fine_cap,
        },
    }


async def calendar(
    session: AsyncSession, *, branch_id: uuid.UUID, staff_id: uuid.UUID, year: int, month: int,
) -> dict:
    """Staff-wise attendance calendar (FRS §8): every day of the month with its
    status, IN/OUT, flags and fine — absent / weekly-off days resolved too."""
    staff = (await session.execute(
        select(Staff).where(
            Staff.id == staff_id, Staff.branch_id == branch_id,
            Staff.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if staff is None:
        raise HTTPException(status_code=404, detail="Staff not found in this branch")
    if not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="month must be 1-12")
    start, end = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    tz_name = await branch_timezone(session, branch_id)
    tz = get_tz(tz_name)
    ctx = await policy.PolicyContext.load(
        session, branch_id=branch_id, staff=[staff], start=start, end=end,
        tz_name=tz_name, with_punches=False,
    )
    by_day = {
        r.attendance_date: r for r in (await session.execute(
            select(StaffDailyAttendance).where(
                StaffDailyAttendance.staff_id == staff_id,
                StaffDailyAttendance.branch_id == branch_id,
                StaffDailyAttendance.attendance_date >= start,
                StaffDailyAttendance.attendance_date <= end,
                StaffDailyAttendance.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    days = []
    fine_raw = 0.0
    for n in range(1, end.day + 1):
        d = date(year, month, n)
        r = by_day.get(d)
        shift = ctx.shift_for(staff, d)
        if r is None:
            status = "HOLIDAY" if d in ctx.holidays else ("WO" if shift.is_off else "ABSENT")
            days.append({
                "date": d, "status": status, "in_time": None, "out_time": None,
                "shift_start": shift.start, "shift_end": shift.end,
                "late_minutes": 0, "fine": 0.0, "flags": [],
            })
            continue
        fig = policy.day_figures(r, staff, tz_name, ctx.slabs)
        fine_raw += fig["fine"]
        days.append({
            "date": d, "status": r.day_status, "in_time": _t(r.first_in, tz),
            "out_time": _t(r.last_out, tz),
            "shift_start": r.shift_start_applied or shift.start,
            "shift_end": r.shift_end_applied or shift.end,
            "late_minutes": fig["late_minutes"], "fine": fig["fine"], "flags": fig["flags"],
        })
    return {
        "staff_id": staff.id, "emp_code": staff.emp_code, "name": _name(staff),
        "staff_type": staff.staff_type, "year": year, "month": month, "days": days,
        "fine_total": policy.cap_monthly(fine_raw, ctx.policy),
    }


# ── Excel ────────────────────────────────────────────────────────────────────


def _fmt_d(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _hm(minutes: int | None) -> str:
    if not minutes:
        return "—"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def build_xlsx(data: dict, brand: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from app.modules.attendance.services import staff_export_service as ex

    wb = Workbook()
    period = f"{_fmt_d(data['start'])} to {_fmt_d(data['end'])}"

    def sheet(title: str, headers: list[str], body: list[list], widths: list[int]):
        ws = wb.create_sheet(title[:31])
        ws["A1"] = f"{brand} — {title}"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = period
        for c, h in enumerate(headers, start=1):
            cell = ws.cell(row=4, column=c, value=h)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F3A5F")
        for i, row in enumerate(body, start=5):
            for c, v in enumerate(row, start=1):
                ws.cell(row=i, column=c, value=v)
        if not body:
            ws.cell(row=5, column=1, value="Nothing to show for this period.")
        for c, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(c)].width = w
        ws.freeze_panes = "A5"
        return ws

    rows = data["rows"]

    def has(f):
        return [r for r in rows if f in r["flags"]]

    late_h = ["Date", "Emp Code", "Name", "Department", "Judged Against", "Reference",
              "IN", "Late (min)", "Fine"]

    def late_body(stype):
        return [
            [_fmt_d(r["date"]), r["emp_code"], r["name"], r["department"],
             "First lecture" if r["reference_kind"] == "LECTURE" else "Shift start",
             r["reference"], r["in_time"], r["late_minutes"], r["fine"]]
            for r in has(policy.LATE) if r["staff_type"] == stype
        ]

    w_late = [12, 10, 26, 18, 14, 10, 8, 10, 10]
    sheet("Late - Teaching", late_h, late_body(policy.TEACHING), w_late)
    sheet("Late - Non-Teaching", late_h, late_body(policy.NON_TEACHING), w_late)
    sheet(
        "Lecture Missed", ["Date", "Emp Code", "Name", "First Lecture", "IN"],
        [[_fmt_d(r["date"]), r["emp_code"], r["name"], r["reference"], r["in_time"]]
         for r in has(policy.LECTURE_MISSED)],
        [12, 10, 26, 14, 8],
    )
    sheet(
        "Short Hours", ["Date", "Emp Code", "Name", "Type", "IN", "OUT", "Worked", "Minimum"],
        [[_fmt_d(r["date"]), r["emp_code"], r["name"], _type_label(r["staff_type"]),
          r["in_time"], r["out_time"], _hm(r["work_minutes"]), _hm(r["min_work_minutes"])]
         for r in has(policy.SHORT_HOURS)],
        [12, 10, 26, 14, 8, 8, 10, 10],
    )
    sheet(
        "Incomplete Punch", ["Date", "Emp Code", "Name", "Type", "IN", "Action"],
        [[_fmt_d(r["date"]), r["emp_code"], r["name"], _type_label(r["staff_type"]),
          r["in_time"], "Add OUT via manual punch"]
         for r in has(policy.INCOMPLETE)],
        [12, 10, 26, 14, 8, 26],
    )
    sheet(
        "Comp-Off Register", ["Date", "Emp Code", "Name", "Type", "IN", "OUT", "Worked"],
        [[_fmt_d(r["date"]), r["emp_code"], r["name"], _type_label(r["staff_type"]),
          r["in_time"], r["out_time"], _hm(r["work_minutes"])]
         for r in has(policy.COMP_OFF)],
        [12, 10, 26, 14, 8, 8, 10],
    )
    sheet(
        "Manual Punches", ["Date", "Emp Code", "Name", "IN", "OUT", "Reason"],
        [[_fmt_d(r["date"]), r["emp_code"], r["name"], r["in_time"], r["out_time"],
          r["manual_reason"] or "—"]
         for r in has(policy.MANUAL_PUNCH)],
        [12, 10, 26, 8, 8, 40],
    )
    summ = data["summary"]
    ws = sheet(
        "Fine Summary",
        ["Emp Code", "Name", "Type", "Department", "Present", "Late days", "Fine",
         "Lecture Missed", "Short Hours", "Incomplete", "Comp-Off"],
        [[s["emp_code"], s["name"], _type_label(s["staff_type"]), s["department"],
          s["present_days"], s["late_days"], s["fine_total"], s["lecture_missed"],
          s["short_hours"], s["incomplete"], s["comp_off"]] for s in summ],
        [10, 26, 14, 18, 9, 10, 10, 14, 12, 11, 10],
    )
    if summ:
        tr = 5 + len(summ)
        ws.cell(row=tr, column=2, value="Total").font = Font(bold=True)
        ws.cell(row=tr, column=7, value=data["totals"]["fine_total"]).font = Font(bold=True)
    # Put the summary first; drop the default empty sheet.
    wb.remove(wb["Sheet"])
    wb.move_sheet("Fine Summary", offset=-(len(wb.sheetnames) - 1))
    return ex._xlsx_bytes(wb)


def _type_label(t: str | None) -> str:
    return "Teaching" if t == policy.TEACHING else "Non-Teaching"
