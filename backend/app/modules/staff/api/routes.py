import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.modules.attendance.services import (
    staff_daily_service,
    staff_faculty_service,
    staff_report_service,
)
from app.modules.auth.permissions.rbac import (
    get_current_user,
    require_manager_or_audit,
    require_roles,
)
from app.modules.staff.schemas.staff_schemas import (
    BulkDeleteSummary,
    BulkStaffDelete,
    DepartmentWithAllocation,
    ImportSummary,
    LinkTeacherRequest,
    ProductivitySummaryResponse,
    StaffCreate,
    AttendancePolicyResponse,
    AttendancePolicyUpdate,
    ExceptionsResponse,
    RecalculateRequest,
    RecalculateResponse,
    ShiftOverrideCreate,
    ShiftOverrideRow,
    ShiftWeekUpdate,
    StaffCalendarResponse,
    StaffDayRegisterRow,
    StaffManualMarkRequest,
    StaffResponse,
    StaffShiftRow,
    StaffUpdate,
)
from app.modules.staff.services import import_service, staff_service
from app.modules.teacher_portal.schemas.portal_schemas import FineDecision

router = APIRouter(prefix="/staff", tags=["staff"])


def _download(filename: str, data: bytes, media_type: str) -> Response:
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/departments", response_model=list[DepartmentWithAllocation])
async def list_departments(
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Departments + code-range fill (powers the create dialog's next-ID preview)."""
    return await staff_service.list_departments(session, branch_id)


@router.post("", response_model=StaffResponse)
async def create_staff(
    body: StaffCreate,
    request: Request,
    current_user: dict = Depends(
        require_roles(["super_admin", "branch_admin", "floor_coordinator"])
    ),
    session: AsyncSession = Depends(get_db),
):
    return await staff_service.create_staff(
        session, body, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.get("", response_model=list[StaffResponse])
async def list_staff(
    branch_id: uuid.UUID = Query(...),
    department_id: uuid.UUID | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await staff_service.list_staff(session, branch_id, department_id)


@router.post("/bulk-delete", response_model=BulkDeleteSummary)
async def bulk_delete_staff(
    body: BulkStaffDelete,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_manager_or_audit("Delete", "staff")),
    session: AsyncSession = Depends(get_db),
):
    """Soft-delete a selected set of staff. Literal path — before ``/{staff_id}``."""
    return await staff_service.bulk_delete_staff(
        session, branch_id, body.staff_ids, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.post("/sync-teachers")
async def sync_teachers(
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(["super_admin", "branch_admin"])),
    session: AsyncSession = Depends(get_db),
):
    """Backfill/refresh linked Staff rows for every teacher (MSA-Teachers).
    Idempotent — already-linked teachers are skipped. Literal path."""
    return await staff_service.sync_teachers_to_staff(
        session, branch_id, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.post("/import", response_model=ImportSummary)
async def import_staff(
    request: Request,
    file: UploadFile = File(...),
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(["super_admin", "branch_admin"])),
    session: AsyncSession = Depends(get_db),
):
    return await import_service.import_staff(
        session, file, branch_id, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.get("/reports")
async def download_staff_report(
    branch_id: uuid.UUID = Query(...),
    kind: str = Query(..., description="performance | present | absent | late_in | early_out | early_in | over_time | half_day | mis_punch | in_out | short_performance | gps_*"),
    frequency: str = Query("monthly", description="daily | weekly | monthly"),
    start: date = Query(...),
    end: date = Query(...),
    fmt: str = Query("pdf", description="pdf | xlsx"),
    department_ids: list[uuid.UUID] | None = Query(None),
    staff_ids: list[uuid.UUID] | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Staff attendance report — the parameterized TeamOffice-style grid + typed
    list reports, department-wise or single-staff, as PDF or Excel. Literal path,
    before ``/{staff_id}``."""
    filename, data, mime = await staff_report_service.generate(
        session, branch_id=branch_id, kind=kind, frequency=frequency,
        department_ids=department_ids, staff_ids=staff_ids,
        start=start, end=end, fmt=fmt,
    )
    return _download(filename, data, mime)


@router.get("/date-wise-report")
async def download_date_wise_report(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    fmt: str = Query("pdf", description="pdf | xlsx"),
    department_ids: list[uuid.UUID] | None = Query(
        None, description="omit for All Groups"
    ),
    staff_ids: list[uuid.UUID] | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Staff Monthly "Date Wise Attendance" — one row per staff with a coded cell
    per calendar day (P/A/L/HD/WO/HL) + totals, as landscape PDF or Excel. All
    Groups by default; a department/group filter narrows the roster."""
    filename, data, mime = await staff_report_service.generate_datewise(
        session, branch_id=branch_id, department_ids=department_ids,
        staff_ids=staff_ids, start=start, end=end, fmt=fmt,
    )
    return _download(filename, data, mime)


@router.get("/faculty-activity")
async def download_faculty_activity(
    branch_id: uuid.UUID = Query(...),
    teacher_id: uuid.UUID = Query(...),
    day: date = Query(...),
    fmt: str = Query("pdf", description="pdf | xlsx"),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Daily Faculty Activity Report — a teacher's biometric IN/OUT joined with
    the lectures they delivered that day (scheduled vs effective, delays)."""
    filename, data, mime = await staff_faculty_service.daily_report(
        session, branch_id=branch_id, teacher_id=teacher_id, day=day, fmt=fmt,
    )
    return _download(filename, data, mime)


@router.get("/late-fine-report")
async def download_late_fine_report(
    branch_id: uuid.UUID = Query(...),
    staff_id: uuid.UUID = Query(...),
    start: date = Query(..., description="From date"),
    end: date = Query(..., description="To date (defaults to From for a single day)"),
    fmt: str = Query("pdf", description="pdf | xlsx"),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Staff Late Fine Report — per-staff lateness vs the First Lecture Start Time
    with per-day fines from the configurable slabs, for a single day or a range."""
    from app.modules.attendance.services import staff_late_fine_service

    filename, data, mime = await staff_late_fine_service.generate(
        session, branch_id=branch_id, staff_id=staff_id, start=start, end=end, fmt=fmt,
    )
    return _download(filename, data, mime)


_FINE_REVIEWERS = ["super_admin", "branch_admin", "payroll_admin"]


@router.get("/late-fine-review")
async def late_fine_review(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    only_intimated: bool = Query(False),
    decision: str | None = Query(None, description="PENDING | KEEP | WAIVE"),
    current_user: dict = Depends(require_roles(_FINE_REVIEWERS)),
    session: AsyncSession = Depends(get_db),
):
    """Every fined day in the range with the staff member's prior intimation
    (reason, expected time) and HR's keep/waive decision."""
    from app.modules.attendance.services import staff_fine_review_service

    return await staff_fine_review_service.list_fined_days(
        session, branch_id=branch_id, start=start, end=end,
        only_intimated=only_intimated, decision=decision,
    )


@router.post("/late-fine-review/{day_id}/decision")
async def decide_late_fine(
    day_id: uuid.UUID,
    body: FineDecision,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_FINE_REVIEWERS)),
    session: AsyncSession = Depends(get_db),
):
    """Keep (deduct) or waive one day's late fine. Applies to that day only."""
    from app.modules.attendance.services import staff_fine_review_service

    return await staff_fine_review_service.decide(
        session, branch_id=branch_id, day_id=day_id, decision=body.decision,
        note=body.note, actor_id=current_user["user_id"],
        ip=request.client.host if request.client else None,
    )


@router.get("/faculty-activity/summary")
async def download_faculty_summary(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    fmt: str = Query("pdf", description="pdf | xlsx"),
    teacher_ids: list[uuid.UUID] | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Teacher Productivity summary (present days, lectures, scheduled + delivered
    hours) with subject/teacher pie data — as Excel or PDF."""
    filename, data, mime = await staff_faculty_service.summary_report(
        session, branch_id=branch_id, start=start, end=end,
        teacher_ids=teacher_ids, fmt=fmt,
    )
    return _download(filename, data, mime)


@router.get(
    "/faculty-activity/summary-data", response_model=ProductivitySummaryResponse
)
async def faculty_summary_data(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    teacher_ids: list[uuid.UUID] | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """JSON for the Teacher Productivity page: the document summary table plus the
    subject-wise and teacher-wise lecture counts for the two pie charts."""
    return await staff_faculty_service.summary_data(
        session, branch_id=branch_id, start=start, end=end, teacher_ids=teacher_ids,
    )


@router.get("/day-register", response_model=list[StaffDayRegisterRow])
async def staff_day_register(
    branch_id: uuid.UUID = Query(...),
    day: date = Query(...),
    department_id: uuid.UUID | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """One day's staff attendance roster — per-staff IN/OUT/work/status, so staff
    attendance is tracked daily alongside the student day register."""
    return await staff_daily_service.day_register(
        session, branch_id=branch_id, day=day, department_id=department_id,
    )


@router.post("/manual-mark", response_model=StaffDayRegisterRow)
async def staff_manual_mark(
    body: StaffManualMarkRequest,
    branch_id: uuid.UUID = Query(...),
    # Manager-only, like the student manual mark; denied attempts are audited.
    current_user: dict = Depends(require_manager_or_audit("Manual Attendance", "staff")),
    session: AsyncSession = Depends(get_db),
):
    """Enter a staff member's In Time (and optional Out Time) by hand when the
    device didn't capture it. Records a MANUAL row stamped with the logged-in
    user (the "Manually Marked by" audit trail). Literal path — before
    ``/{staff_id}``."""
    await staff_daily_service.manual_mark(
        session, staff_id=body.staff_id, branch_id=branch_id, day=body.day,
        in_time=body.in_time, out_time=body.out_time,
        user_id=current_user["user_id"], reason=body.reason,
    )
    # Return the refreshed register row for that staff so the UI updates in place.
    rows = await staff_daily_service.day_register(
        session, branch_id=branch_id, day=body.day,
    )
    return next(r for r in rows if r["staff_id"] == body.staff_id)


# ── Shifts, attendance policy, exceptions (Staff Attendance & Late Fine FRS) ──
# Literal paths — declared before ``/{staff_id}``.

_POLICY_ADMINS = ["super_admin", "branch_admin"]


@router.get("/shifts", response_model=list[StaffShiftRow])
async def list_shifts(
    branch_id: uuid.UUID = Query(...),
    department_id: uuid.UUID | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Every staff member with staff type and day-wise weekly shift."""
    from app.modules.attendance.services import staff_shift_service

    return await staff_shift_service.overview(
        session, branch_id=branch_id, department_id=department_id,
    )


@router.put("/shifts", response_model=list[StaffShiftRow])
async def set_shifts(
    body: ShiftWeekUpdate,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_POLICY_ADMINS)),
    session: AsyncSession = Depends(get_db),
):
    """Save one weekly shift (Mon–Sun) for the selected staff. Past day records
    are not rewritten (recalculate explicitly for that)."""
    from app.modules.attendance.services import staff_shift_service

    await staff_shift_service.set_week(
        session, branch_id=branch_id, staff_ids=body.staff_ids,
        days=[d.model_dump() for d in body.days], user_id=current_user["user_id"],
    )
    return await staff_shift_service.overview(session, branch_id=branch_id)


@router.get("/shift-overrides", response_model=list[ShiftOverrideRow])
async def list_shift_overrides(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    from app.modules.attendance.services import staff_shift_service

    return await staff_shift_service.list_overrides(
        session, branch_id=branch_id, start=start, end=end,
    )


@router.post("/shift-overrides", response_model=ShiftOverrideRow)
async def create_shift_override(
    body: ShiftOverrideCreate,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_POLICY_ADMINS)),
    session: AsyncSession = Depends(get_db),
):
    """One-day shift for a single date; replaces any override for that date."""
    from app.modules.attendance.services import staff_shift_service

    row = await staff_shift_service.upsert_override(
        session, branch_id=branch_id, staff_id=body.staff_id,
        override_date=body.override_date, is_weekly_off=body.is_weekly_off,
        shift_start=body.shift_start, shift_end=body.shift_end,
        min_work_minutes=body.min_work_minutes, reason=body.reason,
        user_id=current_user["user_id"],
    )
    rows = await staff_shift_service.list_overrides(
        session, branch_id=branch_id, start=row.override_date, end=row.override_date,
    )
    return next(r for r in rows if r["id"] == row.id)


@router.delete("/shift-overrides/{override_id}", status_code=204)
async def delete_shift_override(
    override_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_POLICY_ADMINS)),
    session: AsyncSession = Depends(get_db),
):
    from app.modules.attendance.services import staff_shift_service

    await staff_shift_service.delete_override(
        session, branch_id=branch_id, override_id=override_id,
        user_id=current_user["user_id"],
    )
    return Response(status_code=204)


@router.get("/attendance-policy", response_model=AttendancePolicyResponse)
async def get_attendance_policy(
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    from app.modules.attendance.services import staff_shift_service

    return await staff_shift_service.get_policy(session, branch_id)


@router.put("/attendance-policy", response_model=AttendancePolicyResponse)
async def update_attendance_policy(
    body: AttendancePolicyUpdate,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_POLICY_ADMINS)),
    session: AsyncSession = Depends(get_db),
):
    """Change the late-fine rules. Applies to days judged from now on; use
    Recalculate to re-judge past days."""
    from app.modules.attendance.services import staff_shift_service
    from app.modules.audit.services import audit_service

    before = await staff_shift_service.get_policy(session, branch_id)
    changes = body.model_dump(exclude_unset=True)
    after = await staff_shift_service.update_policy(
        session, branch_id=branch_id, changes=changes, user_id=current_user["user_id"],
    )
    await audit_service.log_action(
        session, user_id=current_user["user_id"], action="Update Staff Attendance Policy",
        table_name="staff_attendance_policy", record_id=before["branch_id"],
        old_values={k: before.get(k) for k in changes},
        new_values=changes,
        ip_address=request.client.host if request.client else None,
        branch_id=branch_id,
    )
    return after


@router.post("/attendance/recalculate", response_model=RecalculateResponse)
async def recalculate_attendance(
    body: RecalculateRequest,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(_POLICY_ADMINS)),
    session: AsyncSession = Depends(get_db),
):
    """Explicitly re-judge past staff days against the current shifts,
    timetable and rules (FRS §9). At most 62 days per call."""
    from fastapi import HTTPException

    from app.modules.attendance.services import staff_policy_service
    from app.modules.audit.services import audit_service

    if body.start > body.end:
        raise HTTPException(status_code=422, detail="From date must not be after To date")
    if (body.end - body.start).days + 1 > 62:
        raise HTTPException(status_code=422, detail="Recalculate at most 62 days at a time")
    out = await staff_policy_service.recalculate(
        session, branch_id=branch_id, start=body.start, end=body.end,
        staff_ids=body.staff_ids,
    )
    await audit_service.log_action(
        session, user_id=current_user["user_id"], action="Recalculate Staff Attendance",
        table_name="staff_daily_attendance", record_id=branch_id,
        new_values={
            "start": body.start.isoformat(), "end": body.end.isoformat(),
            "staff": out["staff"], "evaluated": out["evaluated"],
        },
        ip_address=request.client.host if request.client else None,
        branch_id=branch_id,
    )
    return out


@router.get("/exceptions", response_model=ExceptionsResponse)
async def staff_exceptions(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    staff_type: str | None = Query(None, description="TEACHING | NON_TEACHING"),
    department_id: uuid.UUID | None = Query(None),
    staff_id: uuid.UUID | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Late / Lecture Missed / Short Hours / Incomplete / Comp-Off / Manual
    lists plus the per-staff fine summary for a period (FRS §8)."""
    from app.modules.attendance.services import staff_exceptions_service

    return await staff_exceptions_service.exceptions(
        session, branch_id=branch_id, start=start, end=end, staff_type=staff_type,
        department_id=department_id, staff_id=staff_id,
    )


@router.get("/exceptions/export")
async def staff_exceptions_export(
    branch_id: uuid.UUID = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    staff_type: str | None = Query(None),
    department_id: uuid.UUID | None = Query(None),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """The same lists as an Excel workbook (one sheet per list)."""
    from app.core.config.settings import get_settings
    from app.modules.attendance.services import staff_exceptions_service as svc

    data = await svc.exceptions(
        session, branch_id=branch_id, start=start, end=end, staff_type=staff_type,
        department_id=department_id,
    )
    body = svc.build_xlsx(data, get_settings().ACADEMY_BRAND_NAME)
    return _download(
        f"StaffAttendanceExceptions_{start.isoformat()}_to_{end.isoformat()}.xlsx",
        body, svc.XLSX_MIME,
    )


@router.get("/{staff_id}/calendar", response_model=StaffCalendarResponse)
async def staff_calendar(
    staff_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    year: int = Query(...),
    month: int = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Staff-wise month calendar: status, IN/OUT, flags and fine per day."""
    from app.modules.attendance.services import staff_exceptions_service

    return await staff_exceptions_service.calendar(
        session, branch_id=branch_id, staff_id=staff_id, year=year, month=month,
    )


@router.get("/{staff_id}", response_model=StaffResponse)
async def get_staff(
    staff_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await staff_service.get_staff(session, staff_id, branch_id)


@router.get("/{staff_id}/photo")
async def staff_face_photo(
    staff_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """The staff member's enrolled face photo (JPEG) from the biometric backup,
    for the roster/profile avatar. Any signed-in user may view it (cookie auth, so
    an ``<img>`` works). 404 when we have no photo for this staff."""
    from fastapi import HTTPException, status

    from app.modules.attendance.services import provisioning_service
    from app.modules.staff.repositories import staff_repository

    staff = await staff_repository.get_by_id(session, staff_id)
    jpeg = (
        await provisioning_service.face_photo_by_uid(
            session, branch_id, staff.emp_code or ""
        )
        if staff is not None and staff.branch_id == branch_id
        else None
    )
    if jpeg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No face photo.")
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.patch("/{staff_id}", response_model=StaffResponse)
async def update_staff(
    staff_id: uuid.UUID,
    body: StaffUpdate,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(
        require_roles(["super_admin", "branch_admin", "floor_coordinator"])
    ),
    session: AsyncSession = Depends(get_db),
):
    return await staff_service.update_staff(
        session, staff_id, body, branch_id, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.post("/{staff_id}/link-teacher", response_model=StaffResponse)
async def link_teacher(
    staff_id: uuid.UUID,
    body: LinkTeacherRequest,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_roles(["super_admin", "branch_admin"])),
    session: AsyncSession = Depends(get_db),
):
    return await staff_service.link_teacher(
        session, staff_id, body.teacher_id, branch_id, current_user["user_id"],
        request.client.host if request.client else None,
    )


@router.delete("/{staff_id}", status_code=204)
async def delete_staff(
    staff_id: uuid.UUID,
    request: Request,
    branch_id: uuid.UUID = Query(...),
    current_user: dict = Depends(require_manager_or_audit("Delete", "staff")),
    session: AsyncSession = Depends(get_db),
):
    await staff_service.delete_staff(
        session, staff_id, branch_id, current_user["user_id"],
        request.client.host if request.client else None,
    )
