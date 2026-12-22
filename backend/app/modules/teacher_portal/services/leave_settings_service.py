"""Admin leave settings — per-year quota per leave type + WOF opening balances
(Teacher Portal Changes §3 + WOF). Super Admin only (enforced in the routes).

Quotas are branch-wide (every department). WOF openings are per staff member,
teaching and non-teaching alike (migration 0082)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher.models.teacher_models import (
    LeaveTypeQuota,
    TeacherWofOpening,
)
from app.modules.teacher_portal.services import wof_service
from app.modules.teacher_portal.services.leave_service import QUOTA_TYPES


async def get_quotas(session: AsyncSession, branch_id: uuid.UUID, year: int) -> dict:
    rows = (await session.execute(
        select(LeaveTypeQuota).where(
            LeaveTypeQuota.branch_id == branch_id,
            LeaveTypeQuota.year == year,
            LeaveTypeQuota.is_deleted == False,  # noqa: E712
        )
    )).scalars().all()
    by_type = {r.leave_type: float(r.quota_days) for r in rows}
    return {"year": year, "quotas": {t: by_type.get(t) for t in QUOTA_TYPES}}


async def set_quotas(
    session: AsyncSession, *, branch_id: uuid.UUID, year: int,
    quotas: dict[str, float], user_id: uuid.UUID,
) -> dict:
    existing = {
        r.leave_type: r for r in (await session.execute(
            select(LeaveTypeQuota).where(
                LeaveTypeQuota.branch_id == branch_id,
                LeaveTypeQuota.year == year,
                LeaveTypeQuota.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    for lt, val in quotas.items():
        if lt not in QUOTA_TYPES or val is None:
            continue
        row = existing.get(lt)
        if row is None:
            session.add(LeaveTypeQuota(
                branch_id=branch_id, year=year, leave_type=lt,
                quota_days=val, created_by=user_id,
            ))
        else:
            row.quota_days = val
            row.updated_by = user_id
    await session.flush()
    return await get_quotas(session, branch_id, year)


async def _active_staff(
    session: AsyncSession, branch_id: uuid.UUID
) -> list[tuple[Staff, str | None]]:
    return list((await session.execute(
        select(Staff, Department.name)
        .outerjoin(Department, Department.id == Staff.department_id)
        .where(
            Staff.branch_id == branch_id, Staff.is_deleted == False,  # noqa: E712
            Staff.status == "active",
        )
        .order_by(Staff.emp_code)
    )).all())


async def list_wof(session: AsyncSession, branch_id: uuid.UUID) -> list[dict]:
    """Every active staff member (all departments) with their Opening Balance
    and this month's Leave Summary (DOC-20261221 §1)."""
    out: list[dict] = []
    for s, dept in await _active_staff(session, branch_id):
        o = await wof_service.opening_for(session, s)
        bal = await wof_service.balance(session, s)
        out.append({
            "staff_id": str(s.id),
            "teacher_id": str(s.linked_teacher_id) if s.linked_teacher_id else None,
            "emp_code": s.emp_code,
            "name": f"{s.first_name} {s.last_name}".strip(),
            "department": dept,
            "opening_balance": float(o.opening_balance) if o else None,
            "as_of_date": o.as_of_date.isoformat() if o else None,
            "carry_forward": bal["carry_forward"] if bal else None,
            "current_month": bal["current_month"] if bal else None,
            "worked_off_days": bal["worked_off_days"] if bal else None,
            "total_available": bal["total_available"] if bal else None,
            "taken": bal["taken"] if bal else None,
            "current_balance": bal["remaining"] if bal else None,
        })
    out.sort(key=lambda r: ((r["department"] or "").lower(), r["name"].lower()))
    return out


async def set_wof_opening(
    session: AsyncSession, *, branch_id: uuid.UUID, opening_balance: float,
    as_of_date: date, user_id: uuid.UUID, staff_id: uuid.UUID | None = None,
    teacher_id: uuid.UUID | None = None,
) -> dict:
    """Set one staff member's opening. ``teacher_id`` is accepted for older
    clients and resolved to the linked staff record."""
    q = select(Staff).where(Staff.branch_id == branch_id, Staff.is_deleted == False)  # noqa: E712
    if staff_id is not None:
        q = q.where(Staff.id == staff_id)
    elif teacher_id is not None:
        q = q.where(Staff.linked_teacher_id == teacher_id)
    else:
        raise HTTPException(status_code=422, detail="staff_id is required")
    s = (await session.execute(q)).scalars().first()
    if s is None:
        raise HTTPException(status_code=404, detail="Staff member not found in this branch")
    row = await wof_service.opening_for(session, s)
    if row is None:
        session.add(TeacherWofOpening(
            staff_id=s.id, teacher_id=s.linked_teacher_id, branch_id=branch_id,
            opening_balance=opening_balance, as_of_date=as_of_date, created_by=user_id,
        ))
    else:
        row.staff_id = s.id
        row.opening_balance = opening_balance
        row.as_of_date = as_of_date
        row.updated_by = user_id
        row.updated_at = datetime.now(timezone.utc)
    await session.flush()
    return {"staff_id": str(s.id), "opening_balance": opening_balance,
            "as_of_date": as_of_date.isoformat()}


# ── WOF roster report (PDF / Excel) ──────────────────────────────────────────

_WOF_HEADERS = ["Sr No", "Name", "Code", "Department", "Opening", "Carry-Forward",
                "Current Month", "Holidays Worked", "Total Available", "Leave Taken",
                "Remaining Balance"]


async def wof_report(
    session: AsyncSession, *, branch_id: uuid.UUID, fmt: str
) -> tuple[str, bytes, str]:
    """A roster of every staff member's leave balance for the running month —
    Carry-Forward + Current Month (+ Holidays Worked) − Leave Taken =
    Remaining (DOC-20261221 §1) — as PDF or Excel."""
    from app.core.config.settings import get_settings
    from app.modules.attendance.services import staff_export_service as ex
    from app.modules.attendance.services.daily_service import branch_timezone

    if fmt not in ("pdf", "xlsx"):
        raise HTTPException(status_code=422, detail="fmt must be pdf or xlsx")

    rows = await list_wof(session, branch_id)
    # Only staff with a balance to report (an Opening or a set-up month).
    rows = [r for r in rows if r["current_balance"] is not None]
    brand = get_settings().ACADEMY_BRAND_NAME
    gen = ex.generated_stamp(await branch_timezone(session, branch_id))

    def num(v) -> str:
        return "—" if v is None else f"{v:g}"

    def cells(i: int, r: dict) -> list[str]:
        opening = "—" if r["opening_balance"] is None else (
            f"{r['opening_balance']:g} (as of {r['as_of_date']})")
        return [
            str(i), r["name"], r["emp_code"] or "—", r["department"] or "—", opening,
            num(r["carry_forward"]), num(r["current_month"]), num(r["worked_off_days"]),
            num(r["total_available"]), num(r["taken"]), num(r["current_balance"]),
        ]

    base = "Leave_Balance_Report"
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        ws = wb.active
        ws.title = "Leave Balance"
        ws["A1"] = brand
        ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = "Leave Balance (Carry-Forward) — All Staff"
        ws["A2"].font = Font(bold=True, size=12)
        head = 4
        for c, h in enumerate(_WOF_HEADERS, start=1):
            ws.cell(row=head, column=c, value=h).font = Font(bold=True)
        for i, r in enumerate(rows, start=1):
            for c, val in enumerate(cells(i, r), start=1):
                ws.cell(row=head + i, column=c, value=val)
        for c, w in enumerate((6, 26, 10, 18, 22, 13, 13, 15, 14, 12, 16), start=1):
            ws.column_dimensions[get_column_letter(c)].width = w
        return f"{base}.xlsx", ex._xlsx_bytes(wb), \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    ths = "".join(f"<th>{ex._esc(h)}</th>" for h in _WOF_HEADERS)
    body = "".join(
        "<tr>" + "".join(f"<td class='c'>{ex._esc(v)}</td>" for v in cells(i, r)) + "</tr>"
        for i, r in enumerate(rows, start=1)
    )
    empty = "" if rows else "<p class='sub'>No leave balances yet.</p>"
    doc = (
        f"<h1>{ex._esc(brand)} — Leave Balance (Carry-Forward)</h1>"
        f"<p class='sub'>All staff · {len(rows)} shown</p>"
        f"<table><tr>{ths}</tr>{body}</table>{empty}"
    )
    return f"{base}.pdf", await ex.render_html_to_pdf(ex._doc(doc, gen)), "application/pdf"
