"""In-app notifications to the academy's admins and to a staff member's own login.

Used by the Prior Intimation flow (late arrival, leave) and the HR fine review.
Notifications land in ``portal_notifications`` and show in the sidebar bell of
both the admin dashboard and the staff portal (``/me/notifications``).
"""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models.auth_models import Role, User, UserRole
from app.modules.teacher_portal.services.workflow_common import notify

# Who hears about staff late arrivals and leave (spec §3 "Admin").
ADMIN_NOTIFY_ROLES = ("super_admin", "branch_admin", "academic_head")

RECORD_LATE_ARRIVAL = "late_arrival"
RECORD_LEAVE = "leave_request"
RECORD_FINE_DECISION = "fine_decision"
RECORD_FIRST_LECTURE = "first_lecture"


async def admin_recipients(session: AsyncSession, branch_id: uuid.UUID) -> list[uuid.UUID]:
    """Active admin users of this branch (or with no primary branch set)."""
    rows = (await session.execute(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            Role.name.in_(ADMIN_NOTIFY_ROLES),
            User.is_deleted == False,  # noqa: E712
            User.status == "active",
            UserRole.is_deleted == False,  # noqa: E712
            or_(User.primary_branch_id == branch_id, User.primary_branch_id.is_(None)),
        )
    )).scalars().all()
    return list(dict.fromkeys(rows))  # de-dupe, keep order


async def notify_admins(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    record_type: str,
    record_id: uuid.UUID,
    message: str,
    actor_user_id: uuid.UUID | None = None,
    skip_user_id: uuid.UUID | None = None,
) -> int:
    sent = 0
    for uid in await admin_recipients(session, branch_id):
        if uid == skip_user_id:
            continue
        await notify(
            session, branch_id=branch_id, user_id=uid, record_type=record_type,
            record_id=record_id, message=message[:500], actor_user_id=actor_user_id,
        )
        sent += 1
    return sent


async def notify_staff_login(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    staff_id: uuid.UUID,
    record_type: str,
    record_id: uuid.UUID,
    message: str,
    actor_user_id: uuid.UUID | None = None,
) -> bool:
    """Notify the staff member's own portal login, if they have one."""
    uid = (await session.execute(
        select(User.id).where(
            User.staff_id == staff_id,
            User.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()
    if uid is None:
        return False
    await notify(
        session, branch_id=branch_id, user_id=uid, record_type=record_type,
        record_id=record_id, message=message[:500], actor_user_id=actor_user_id,
    )
    return True


def fmt_time_12h(hhmm: str) -> str:
    """'10:40' -> '10:40 AM', '13:05' -> '1:05 PM'."""
    h, m = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    return f"{(h % 12) or 12}:{m:02d} {suffix}"


def fmt_day(d, today) -> str:
    if d == today:
        return "today"
    return f"on {d.strftime('%a')} {d.day} {d.strftime('%b')}"
