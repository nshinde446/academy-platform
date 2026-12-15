"""Teacher portal — read-only ``/api/v1/me/*`` endpoints (self only).

The staff id comes ONLY from the login session. Any ``staff_id`` /
``employee_code`` / ``user_id`` in the query, path or body is ignored, and the
attempt is logged as an ``idor_attempt`` auth event (spec section 1/3). While a
teacher account must change its password, every data route returns 403
``PASSWORD_CHANGE_REQUIRED`` (the gate is enforced here and by the allowlist
middleware).
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.modules.auth.models.auth_models import User
from app.modules.auth.permissions.rbac import get_current_user
from app.modules.teacher_portal.schemas.portal_schemas import (
    FirstLectureSet,
    LateArrivalSubmit,
    LeaveApply,
    MonthSummary,
    ProfileContactUpdate,
    SelfAssessmentWrite,
    TeacherProfile,
    TeacherSession,
    WeekendPlanWrite,
    WeekendWorkContent,
)
from app.modules.teacher_portal.services import (
    auth_events,
    config_service,
    first_lecture_service,
    late_intimation_service,
    leave_service,
    notification_inbox_service,
    portal_service,
    productivity_service,
    self_assessment_service,
    weekend_plan_service,
    weekend_work_service,
    wof_service,
)

me_router = APIRouter(prefix="/me", tags=["teacher-portal"])

# Any of these in the request is an IDOR probe — the id is session-derived, so
# we ignore the value and log the attempt.
_IDOR_PARAMS = ("staff_id", "staffId", "employee_code", "employeeCode", "user_id", "userId")


async def _resolve_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = (await session.execute(
        select(User).where(User.id == user_id)
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


async def _log_idor_if_present(
    session: AsyncSession, request: Request, user_id: uuid.UUID
) -> None:
    """If the request carries any identity override, log it (the value is never
    used — identity is the session's own staff link)."""
    qp = request.query_params
    if any(p in qp for p in _IDOR_PARAMS):
        await auth_events.record(
            session, event="idor_attempt", user_id=user_id,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            detail=f"identity override ignored on {request.url.path}: "
                   + ",".join(p for p in _IDOR_PARAMS if p in qp),
        )


async def get_current_teacher(
    request: Request,
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TeacherSession:
    """Resolve the logged-in teacher's own staff id from the session. Enforces
    the forced-password-change gate and logs any identity-override attempt."""
    user_id = current_user["user_id"]
    user = await _resolve_user(session, user_id)

    if user.must_change_password:
        # The global exception handler reshapes HTTPException into
        # {"error": {"code", "message"}}; carry the machine-readable marker in
        # the message so the client can route to the change-password screen.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="PASSWORD_CHANGE_REQUIRED",
        )
    if user.staff_id is None:
        # Not a staff-linked (teacher) account — the portal has no data for them.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to a staff record.",
        )
    await _log_idor_if_present(session, request, user_id)
    return TeacherSession(
        user_id=user_id, staff_id=user.staff_id, branch_id=current_user.get("branch_id"),
    )


async def _check_history_window(session: AsyncSession, day_: date) -> None:
    """Dates are limited to the last ``history_days`` and never in the future."""
    cfg = await config_service.get_config(session)
    import datetime as _dt
    today = _dt.date.today()
    if day_ > today:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Date cannot be in the future.")
    history = int(cfg.get("history_days") or 90)
    if (today - day_).days > history:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date is outside the allowed {history}-day window.",
        )


@me_router.get("/profile", response_model=TeacherProfile)
async def my_profile(
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await portal_service.profile(session, me.staff_id)


@me_router.patch("/profile", response_model=TeacherProfile)
async def update_my_profile(
    body: ProfileContactUpdate,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Self-service contact update — phone / email only. The staff id is the
    session's own (never from the body), so a teacher can only edit themselves.
    ``model_fields_set`` tells us which fields were actually sent."""
    if not body.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one of: phone, email.",
        )
    return await portal_service.update_contact(
        session, me.staff_id, actor_user_id=me.user_id,
        phone=body.phone, email=body.email,
        phone_set="phone" in body.model_fields_set,
        email_set="email" in body.model_fields_set,
        ip=request.client.host if request.client else None,
    )


@me_router.get("/day")
async def my_day(
    me: TeacherSession = Depends(get_current_teacher),
    date_: date | None = Query(default=None, alias="date"),
    session: AsyncSession = Depends(get_db),
):
    import datetime as _dt
    day_ = date_ or _dt.date.today()
    await _check_history_window(session, day_)
    return await portal_service.day(session, me.staff_id, day_)


@me_router.get("/month-summary", response_model=MonthSummary)
async def my_month_summary(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    import datetime as _dt
    today = _dt.date.today()
    y, m = year or today.year, month or today.month
    if not (1 <= m <= 12):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month must be 1-12")
    if (y, m) > (today.year, today.month):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month cannot be in the future")
    data = await portal_service.month_summary(session, me.staff_id, y, m)
    return MonthSummary(**data)


@me_router.get("/attendance")
async def my_attendance(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    """Per-day attendance for the signed-in teacher (Change 1). Either a month
    (year+month, default current month) or an explicit from/to range."""
    import calendar as _cal
    import datetime as _dt

    today = _dt.date.today()
    if from_ is not None or to is not None:
        start = from_ or to
        end = to or from_
    else:
        y, m = year or today.year, month or today.month
        if not (1 <= m <= 12):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month must be 1-12")
        start = date(y, m, 1)
        end = date(y, m, _cal.monthrange(y, m)[1])
    return await portal_service.attendance(session, me.staff_id, start, end)


# ── leave (self-service: apply / list / withdraw) ────────────────────────────


@me_router.get("/productivity")
async def my_productivity(
    range: str = Query(default="month"),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Factual productivity metrics for the signed-in teacher, bucketed for a
    chart (week / month / quarter / year)."""
    return await productivity_service.productivity(session, me.staff_id, range)


@me_router.get("/leaves")
async def my_leaves(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    leave_status: str | None = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_db),
):
    return await leave_service.my_leaves(
        session, me.staff_id, year=year, month=month, status_filter=leave_status,
    )


@me_router.get("/leave-balance")
async def my_leave_balance(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    import datetime as _dt
    return await leave_service.balance(session, me.staff_id, year or _dt.date.today().year)


@me_router.get("/wof")
async def my_wof(
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """The teacher's Weekly-Off / banked-leave balance (None if not seeded)."""
    from app.modules.staff.models.staff_models import Staff as _Staff
    s = (await session.execute(
        select(_Staff).where(_Staff.id == me.staff_id)
    )).scalar_one_or_none()
    if s is None:
        raise HTTPException(status_code=404, detail="Staff not found")
    return await wof_service.balance(session, s)


@me_router.get("/weekend-work")
async def my_weekend_work(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    """The signed-in teacher's pre-approved weekend days (Point 5), with biometric
    IN/OUT + the work content they've written, for a month (default current)."""
    import calendar as _cal
    import datetime as _dt

    today = _dt.date.today()
    y, m = year or today.year, month or today.month
    if not (1 <= m <= 12):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month must be 1-12")
    start = date(y, m, 1)
    end = date(y, m, _cal.monthrange(y, m)[1])
    return await weekend_work_service.list_for_teacher(
        session, staff_id=me.staff_id, start=start, end=end,
    )


@me_router.patch("/weekend-work/{work_id}")
async def submit_my_weekend_work_content(
    work_id: uuid.UUID,
    body: WeekendWorkContent,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Step 2 — write/update the work content for a pre-approved weekend day."""
    return await weekend_work_service.submit_work_content(
        session, staff_id=me.staff_id, work_id=work_id, content=body.content,
        user_id=me.user_id, ip=request.client.host if request.client else None,
    )


# ── Weekend Plan (teacher-initiated work plan + approval, SRD §5.1) ───────────


def _month_range(year: int | None, month: int | None) -> tuple[date, date]:
    import calendar as _cal
    import datetime as _dt
    today = _dt.date.today()
    y, m = year or today.year, month or today.month
    if not (1 <= m <= 12):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="month must be 1-12")
    return date(y, m, 1), date(y, m, _cal.monthrange(y, m)[1])


@me_router.get("/weekend-plan-meta")
async def my_weekend_plan_meta(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    """Date-picker + dropdown data for the plan form (holidays, work types,
    default approver) for a month (default current)."""
    start, end = _month_range(year, month)
    return await weekend_plan_service.plan_meta(
        session, staff_id=me.staff_id, start=start, end=end)


@me_router.get("/weekend-plans")
async def my_weekend_plans(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    start, end = _month_range(year, month)
    return await weekend_plan_service.list_plans(
        session, staff_id=me.staff_id, start=start, end=end)


@me_router.post("/weekend-plans", status_code=status.HTTP_201_CREATED)
async def create_weekend_plan(
    body: WeekendPlanWrite,
    request: Request,
    submit: bool = Query(default=False),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Create a plan as Draft, or submit it straight away with ``?submit=true``."""
    return await weekend_plan_service.create_plan(
        session, staff_id=me.staff_id, user_id=me.user_id, data=body,
        submit=submit, ip=request.client.host if request.client else None)


@me_router.get("/weekend-plans/{plan_id}")
async def get_weekend_plan(
    plan_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await weekend_plan_service.get_plan(
        session, staff_id=me.staff_id, plan_id=plan_id)


@me_router.put("/weekend-plans/{plan_id}")
async def update_weekend_plan(
    plan_id: uuid.UUID,
    body: WeekendPlanWrite,
    submit: bool = Query(default=False),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Edit a Draft/Rejected plan (WP09); optionally resubmit with ``?submit=true``."""
    return await weekend_plan_service.update_plan(
        session, staff_id=me.staff_id, plan_id=plan_id, user_id=me.user_id,
        data=body, submit=submit)


@me_router.post("/weekend-plans/{plan_id}/submit")
async def submit_weekend_plan(
    plan_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    approver_id: uuid.UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    return await weekend_plan_service.submit_plan(
        session, staff_id=me.staff_id, plan_id=plan_id, user_id=me.user_id,
        approver_id=approver_id)


@me_router.post("/weekend-plans/{plan_id}/withdraw")
async def withdraw_weekend_plan(
    plan_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await weekend_plan_service.withdraw_plan(
        session, staff_id=me.staff_id, plan_id=plan_id, user_id=me.user_id)


@me_router.delete("/weekend-plans/{plan_id}")
async def delete_weekend_plan(
    plan_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    await weekend_plan_service.delete_plan(
        session, staff_id=me.staff_id, plan_id=plan_id, user_id=me.user_id)
    return {"message": "deleted"}


# ── Teacher Star System: daily self-assessment (SRD §5.2) ────────────────────


@me_router.get("/self-assessment-form")
async def my_self_assessment_form(
    on: date | None = Query(None),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """The form definition: categories, items + options + star values, who
    fills each item, and (with ``on``) the deductions detected for that day."""
    return await self_assessment_service.form_definition(
        session, staff_id=me.staff_id, on=on)


@me_router.get("/self-assessments")
async def my_self_assessments(
    me: TeacherSession = Depends(get_current_teacher),
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    start, end = _month_range(year, month)
    return await self_assessment_service.list_assessments(
        session, staff_id=me.staff_id, start=start, end=end)


@me_router.get("/self-assessments/by-date")
async def my_self_assessment_for_date(
    me: TeacherSession = Depends(get_current_teacher),
    date_: date | None = Query(default=None, alias="date"),
    session: AsyncSession = Depends(get_db),
):
    import datetime as _dt
    day_ = date_ or _dt.date.today()
    return await self_assessment_service.get_for_date(session, staff_id=me.staff_id, on=day_)


@me_router.put("/self-assessments")
async def save_self_assessment(
    body: SelfAssessmentWrite,
    submit: bool = Query(default=False),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    """Upsert the assessment for its date; ``?submit=true`` sends it for approval."""
    return await self_assessment_service.save(
        session, staff_id=me.staff_id, user_id=me.user_id, data=body, submit=submit)


@me_router.post("/self-assessments/{assessment_id}/submit")
async def submit_self_assessment(
    assessment_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    approver_id: uuid.UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    return await self_assessment_service.submit_existing(
        session, staff_id=me.staff_id, assessment_id=assessment_id,
        user_id=me.user_id, approver_id=approver_id)


@me_router.post("/self-assessments/{assessment_id}/withdraw")
async def withdraw_self_assessment(
    assessment_id: uuid.UUID,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await self_assessment_service.withdraw(
        session, staff_id=me.staff_id, assessment_id=assessment_id, user_id=me.user_id)


# ── In-app notifications (any logged-in user: teacher or approver) ────────────
# These use the raw session user (not get_current_teacher) so approver accounts,
# which have no staff link, can read their own notifications too.


@me_router.get("/notifications")
async def my_notifications(
    current_user: dict = Depends(get_current_user),
    only_unread: bool = Query(default=False),
    session: AsyncSession = Depends(get_db),
):
    return await notification_inbox_service.list_notifications(
        session, user_id=current_user["user_id"], only_unread=only_unread)


@me_router.get("/notifications/unread-count")
async def my_unread_count(
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return {"count": await notification_inbox_service.unread_count(
        session, user_id=current_user["user_id"])}


@me_router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    await notification_inbox_service.mark_read(
        session, user_id=current_user["user_id"], notification_id=notification_id)
    return {"message": "read"}


@me_router.post("/notifications/read-all")
async def mark_all_notifications_read(
    current_user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    n = await notification_inbox_service.mark_all_read(
        session, user_id=current_user["user_id"])
    return {"marked": n}


@me_router.post("/leaves", status_code=status.HTTP_201_CREATED)
async def apply_leave(
    body: LeaveApply,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await leave_service.apply_leave(
        session, staff_id=me.staff_id, user_id=me.user_id,
        leave_type=body.leave_type, start_date=body.start_date, end_date=body.end_date,
        half_day=body.half_day, reason=body.reason,
        ip=request.client.host if request.client else None,
    )


@me_router.delete("/leaves/{leave_id}")
async def withdraw_leave(
    leave_id: uuid.UUID,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    await leave_service.cancel_leave(
        session, staff_id=me.staff_id, leave_id=leave_id, user_id=me.user_id,
        ip=request.client.host if request.client else None,
    )
    return {"message": "withdrawn"}


# ── Late arrival prior intimation (Staff Prior Intimation spec §2) ────────────


@me_router.get("/late-arrivals")
async def my_late_arrivals(
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await late_intimation_service.my_list(session, staff_id=me.staff_id)


@me_router.post("/late-arrivals", status_code=status.HTTP_201_CREATED)
async def submit_late_arrival(
    body: LateArrivalSubmit,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await late_intimation_service.submit(
        session, staff_id=me.staff_id, user_id=me.user_id, day=body.date,
        expected_arrival=body.expected_arrival, reason=body.reason, kind=body.kind,
        ip=request.client.host if request.client else None,
    )


@me_router.delete("/late-arrivals/{intimation_id}")
async def cancel_late_arrival(
    intimation_id: uuid.UUID,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    await late_intimation_service.cancel(
        session, staff_id=me.staff_id, user_id=me.user_id, intimation_id=intimation_id,
        ip=request.client.host if request.client else None,
    )
    return {"message": "cancelled"}


# ── Teacher First Lecture Time for the day (DOC-20261212 §5) ─────────────────


@me_router.get("/first-lecture")
async def my_first_lecture_days(
    days: int = Query(7, ge=1, le=30),
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await first_lecture_service.my_days(session, staff_id=me.staff_id, days=days)


@me_router.put("/first-lecture")
async def set_first_lecture(
    body: FirstLectureSet,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await first_lecture_service.set_time(
        session, staff_id=me.staff_id, user_id=me.user_id, day=body.date,
        first_lecture_time=body.first_lecture_time, reason=body.reason,
        ip=request.client.host if request.client else None,
    )


@me_router.delete("/first-lecture/{day}")
async def clear_first_lecture(
    day: date,
    request: Request,
    me: TeacherSession = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_db),
):
    return await first_lecture_service.clear(
        session, staff_id=me.staff_id, user_id=me.user_id, day=day,
        ip=request.client.host if request.client else None,
    )
