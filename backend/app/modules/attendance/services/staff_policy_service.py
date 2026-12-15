"""Staff attendance policy engine (Staff Attendance & Late Fine FRS v1.0).

One place decides, for one staff member on one local day:

- which shift applies (one-day override → weekly pattern → legacy per-staff
  shift / branch default),
- what the late reference is — **teachers: the first lecture of the day**
  (rescheduled lectures carry their new time), **non-teaching staff: that day's
  shift start**,
- the late minutes, the fine (fixed amount or the legacy slabs), and the flags:
  LATE / LECTURE_MISSED / SHORT_HOURS / INCOMPLETE / COMP_OFF / MANUAL_PUNCH /
  NO_SHIFT,
- the day_status payroll reads (PRESENT / LATE / HALF_DAY only when the
  half-day rule is switched on).

:func:`evaluate` is pure (no I/O) so every FRS scenario is a unit test.
:class:`PolicyContext` bulk-loads everything a date range needs in a handful of
queries, so a month-wide recalculation stays well inside the HTTP timeout.

The result is stored on ``staff_daily_attendance`` and every reader (late-fine
report, exceptions report, payroll, teacher portal) reads the stored figures —
so a record keeps the reason it was fined, and a later shift or timetable edit
changes it only when the admin explicitly recalculates (FRS §9).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings
from app.modules.attendance.models.attendance_models import (
    LateFineSlab,
    StaffAttendancePolicy,
    StaffDailyAttendance,
    StaffFirstLectureSetting,
    StaffRawPunchLog,
    StaffShiftOverride,
    StaffShiftPattern,
)
from app.modules.attendance.time_utils import (
    day_bounds,
    get_tz,
    local_date_of,
    local_time_on,
    parse_hhmm,
)
from app.modules.staff.models.staff_models import Staff

TEACHING = "TEACHING"
NON_TEACHING = "NON_TEACHING"
STAFF_TYPES = (TEACHING, NON_TEACHING)

LATE = "LATE"
LECTURE_MISSED = "LECTURE_MISSED"
SHORT_HOURS = "SHORT_HOURS"
INCOMPLETE = "INCOMPLETE"
COMP_OFF = "COMP_OFF"
MANUAL_PUNCH = "MANUAL_PUNCH"
NO_SHIFT = "NO_SHIFT"
# The teacher set their own First Lecture Time for the day (DOC-20261212 §5).
LECTURE_SET = "LECTURE_SET"
ALL_FLAGS = (LATE, LECTURE_MISSED, SHORT_HOURS, INCOMPLETE, COMP_OFF, MANUAL_PUNCH, NO_SHIFT,
             LECTURE_SET)

FLAG_LABELS = {
    LATE: "Late",
    LECTURE_MISSED: "Lecture Missed",
    SHORT_HOURS: "Short Hours",
    INCOMPLETE: "Incomplete",
    COMP_OFF: "Comp-Off",
    MANUAL_PUNCH: "Manual Punch",
    NO_SHIFT: "No shift set",
    LECTURE_SET: "First lecture set by teacher",
}

POLICY_DEFAULTS = {
    "fine_mode": "slab",
    "fixed_fine_amount": 200.0,
    "grace_minutes": 0,
    "half_day_enabled": False,
    "half_day_minutes": 240,
    "monthly_fine_cap": None,
    "default_min_work_minutes": None,
    "comp_off_non_teaching": True,
    "duplicate_punch_seconds": 120,
}

# Lecture statuses that never count as "the first lecture" (it didn't happen).
_IGNORED_LECTURE_STATUSES = ("cancelled",)


# ── Value objects ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AppliedShift:
    """The shift a day is judged against. ``source`` = OVERRIDE | PATTERN |
    DEFAULT (no pattern set up yet → legacy per-staff / branch default)."""

    is_off: bool
    start: str | None
    end: str | None
    min_work_minutes: int | None
    source: str


@dataclass(frozen=True)
class FirstLecture:
    scheduled_start: datetime
    actual_start: datetime | None
    missed: bool  # no-show, or delivered by someone else (substitute)
    lecture_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Policy:
    fine_mode: str = "slab"
    fixed_fine_amount: float = 200.0
    grace_minutes: int = 0
    half_day_enabled: bool = False
    half_day_minutes: int = 240
    monthly_fine_cap: float | None = None
    default_min_work_minutes: int | None = None
    comp_off_non_teaching: bool = True
    duplicate_punch_seconds: int = 120

    @classmethod
    def from_row(cls, row: StaffAttendancePolicy | None) -> "Policy":
        if row is None:
            return cls()
        return cls(
            fine_mode=row.fine_mode or "slab",
            fixed_fine_amount=float(row.fixed_fine_amount or 0),
            grace_minutes=int(row.grace_minutes or 0),
            half_day_enabled=bool(row.half_day_enabled),
            half_day_minutes=int(row.half_day_minutes or 240),
            monthly_fine_cap=(
                float(row.monthly_fine_cap) if row.monthly_fine_cap is not None else None
            ),
            default_min_work_minutes=row.default_min_work_minutes,
            comp_off_non_teaching=bool(row.comp_off_non_teaching),
            duplicate_punch_seconds=int(row.duplicate_punch_seconds or 0),
        )


@dataclass
class Evaluation:
    first_in: datetime | None
    last_out: datetime | None
    signoff: str  # COMPLETE | MISSING | NA
    work_minutes: int
    ot_minutes: int
    day_status: str
    staff_type: str
    shift: AppliedShift
    reference_kind: str | None = None  # LECTURE | SHIFT
    reference_at: datetime | None = None
    late_minutes: int = 0
    fine_amount: float = 0.0
    flags: list[str] = field(default_factory=list)


# ── Pure helpers ─────────────────────────────────────────────────────────────


def _utc(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _floor_min(dt: datetime) -> datetime:
    return dt.replace(second=0, microsecond=0)


def minutes_late(arrival: datetime, reference: datetime) -> int:
    """Whole minutes after the reference, seconds ignored. Exactly on the
    reference minute = 0 (on time); one minute later = 1 (FRS §9)."""
    a, r = _floor_min(_utc(arrival)), _floor_min(_utc(reference))
    return max(0, int((a - r).total_seconds() // 60))


def _weekday_set(raw: str | None) -> set[int]:
    return {int(p) for p in (raw or "").split(",") if p.strip().isdigit()}


def _hhmm(value: str | None) -> str | None:
    hm = parse_hhmm(value)
    return f"{hm[0]:02d}:{hm[1]:02d}" if hm else None


def resolve_shift(
    day: date,
    staff: Staff,
    patterns: dict[int, StaffShiftPattern] | None,
    override: StaffShiftOverride | None,
) -> AppliedShift:
    """FRS §3: a one-day override beats the weekly pattern; the pattern picks the
    day's own shift (N6). A staff member with no pattern yet falls back to their
    legacy single shift / the branch default so nothing breaks before setup."""
    if override is not None:
        return AppliedShift(
            is_off=bool(override.is_weekly_off),
            start=None if override.is_weekly_off else _hhmm(override.shift_start),
            end=None if override.is_weekly_off else _hhmm(override.shift_end),
            min_work_minutes=override.min_work_minutes,
            source="OVERRIDE",
        )
    if patterns:
        p = patterns.get(day.weekday())
        if p is None:
            return AppliedShift(False, None, None, None, "PATTERN")
        return AppliedShift(
            is_off=bool(p.is_weekly_off),
            start=None if p.is_weekly_off else _hhmm(p.shift_start),
            end=None if p.is_weekly_off else _hhmm(p.shift_end),
            min_work_minutes=p.min_work_minutes,
            source="PATTERN",
        )
    s = get_settings()
    offs = _weekday_set(
        staff.weekly_off_days if staff.weekly_off_days is not None else s.STAFF_WEEKLY_OFF_DAYS
    )
    if day.weekday() in offs:
        return AppliedShift(True, None, None, None, "DEFAULT")
    return AppliedShift(
        is_off=False,
        start=_hhmm(staff.shift_start) or _hhmm(s.STAFF_SHIFT_START),
        end=_hhmm(staff.shift_end) or _hhmm(s.STAFF_SHIFT_END),
        min_work_minutes=None,
        source="DEFAULT",
    )


def fine_for_minutes(
    minutes: int, policy: Policy, slabs: list[LateFineSlab]
) -> float:
    """Fine for a late day: the fixed amount (FRS default) or, in slab mode, the
    legacy minutes bands. Not late → 0."""
    if minutes <= 0:
        return 0.0
    if policy.fine_mode == "slab":
        for slab in slabs:
            if minutes >= slab.min_minutes and (
                slab.max_minutes is None or minutes <= slab.max_minutes
            ):
                return float(slab.fine_amount)
        return 0.0
    return float(policy.fixed_fine_amount)


def collapse_punches(
    punches: list[datetime], duplicate_seconds: int
) -> tuple[datetime | None, datetime | None]:
    """First punch = IN, last punch = OUT (FRS §4.1, N9). A last punch within the
    duplicate window of the first is the same tap repeated → no OUT (the day is
    Incomplete, never a 0-minute "complete" day)."""
    ordered = sorted(_utc(p) for p in punches if p is not None)
    if not ordered:
        return None, None
    first = ordered[0]
    last = ordered[-1]
    if len(ordered) == 1 or (last - first).total_seconds() <= duplicate_seconds:
        return first, None
    return first, last


def evaluate(
    *,
    day: date,
    tz_name: str,
    staff_type: str,
    shift: AppliedShift,
    first_in: datetime | None,
    last_out: datetime | None,
    is_holiday: bool,
    first_lecture: FirstLecture | None,
    policy: Policy,
    slabs: list[LateFineSlab],
    manual: bool = False,
    set_first_lecture: datetime | None = None,
) -> Evaluation:
    """Apply the FRS §4 pseudo-logic to one day. Pure.

    ``set_first_lecture`` is the teacher's own First Lecture Time for the day
    (DOC-20261212 §5). It replaces the timetable's first lecture: the teacher is
    judged on reaching campus (first punch) by that time."""
    first_in, last_out = _utc(first_in), _utc(last_out)

    if first_in is None:
        status = "HOLIDAY" if is_holiday else ("WO" if shift.is_off else "ABSENT")
        return Evaluation(
            first_in=None, last_out=None, signoff="NA", work_minutes=0, ot_minutes=0,
            day_status=status, staff_type=staff_type, shift=shift,
        )

    flags: list[str] = []
    if manual:
        flags.append(MANUAL_PUNCH)

    if last_out is not None:
        signoff = "COMPLETE"
        work = max(0, int((last_out - first_in).total_seconds() // 60))
    else:
        signoff = "MISSING"
        work = 0
        flags.append(INCOMPLETE)

    ot = 0
    if last_out is not None and shift.end:
        h, m = parse_hhmm(shift.end) or (0, 0)
        ot = max(0, int((last_out - local_time_on(day, tz_name, h, m)).total_seconds() // 60))

    ev = Evaluation(
        first_in=first_in, last_out=last_out, signoff=signoff, work_minutes=work,
        ot_minutes=ot, day_status="PRESENT", staff_type=staff_type, shift=shift,
        flags=flags,
    )

    # Weekly off / holiday: no fine; Comp-Off (FRS §4.2/§4.3, T9/N7).
    if shift.is_off or is_holiday:
        if staff_type == TEACHING or policy.comp_off_non_teaching:
            flags.append(COMP_OFF)
        return ev

    late_min = 0
    if staff_type == TEACHING and set_first_lecture is not None:
        ev.reference_kind = "LECTURE"
        ev.reference_at = _utc(set_first_lecture)
        flags.append(LECTURE_SET)
        late_min = minutes_late(first_in, ev.reference_at)
    elif staff_type == TEACHING:
        if first_lecture is None:
            pass  # T6: no lecture → nothing to compare against
        elif first_lecture.missed:
            ev.reference_kind = "LECTURE"
            ev.reference_at = _utc(first_lecture.scheduled_start)
            flags.append(LECTURE_MISSED)  # T5: flag only, no fine
        else:
            ev.reference_kind = "LECTURE"
            ev.reference_at = _utc(first_lecture.scheduled_start)
            # Arrival for the lecture = the later of reaching campus and the
            # recorded lecture start (T2/T4); punching early is always fine (T1).
            arrival = first_in
            actual = _utc(first_lecture.actual_start)
            if actual is not None and actual > arrival:
                arrival = actual
            late_min = minutes_late(arrival, ev.reference_at)
    else:
        if not shift.start:
            flags.append(NO_SHIFT)  # §9: cannot evaluate without a shift
        else:
            h, m = parse_hhmm(shift.start) or (0, 0)
            ev.reference_kind = "SHIFT"
            ev.reference_at = local_time_on(day, tz_name, h, m)
            late_min = minutes_late(first_in, ev.reference_at)

    is_late = late_min > policy.grace_minutes
    ev.late_minutes = late_min if is_late else 0
    if is_late:
        flags.append(LATE)
        ev.fine_amount = fine_for_minutes(late_min, policy, slabs)

    min_work = shift.min_work_minutes or policy.default_min_work_minutes
    if signoff == "COMPLETE" and min_work and work < min_work:
        flags.append(SHORT_HOURS)  # mention only, no fine (FRS §4.1)

    if policy.half_day_enabled and signoff == "COMPLETE" and work < policy.half_day_minutes:
        ev.day_status = "HALF_DAY"
    elif is_late:
        ev.day_status = "LATE"
    return ev


def apply_to_row(row: StaffDailyAttendance, ev: Evaluation) -> None:
    """Write an evaluation onto a day row (punch/manual fields stay the
    caller's concern for MANUAL rows)."""
    row.first_in = ev.first_in
    row.last_out = ev.last_out
    row.signoff = ev.signoff
    row.work_minutes = ev.work_minutes
    row.ot_minutes = ev.ot_minutes
    row.break_minutes = 0
    row.day_status = ev.day_status
    row.staff_type = ev.staff_type
    row.shift_start_applied = ev.shift.start
    row.shift_end_applied = ev.shift.end
    row.min_work_minutes_applied = ev.shift.min_work_minutes
    row.reference_kind = ev.reference_kind
    row.reference_at = ev.reference_at
    row.late_minutes = ev.late_minutes
    row.fine_amount = round(ev.fine_amount, 2)
    row.flags = list(ev.flags)
    row.evaluated_at = datetime.now(timezone.utc)


# ── Loading ──────────────────────────────────────────────────────────────────


async def get_policy_row(
    session: AsyncSession, branch_id: uuid.UUID, *, create: bool = False
) -> StaffAttendancePolicy | None:
    row = (await session.execute(
        select(StaffAttendancePolicy).where(
            StaffAttendancePolicy.branch_id == branch_id,
            StaffAttendancePolicy.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if row is None and create:
        row = StaffAttendancePolicy(branch_id=branch_id, **POLICY_DEFAULTS)
        session.add(row)
        await session.flush()
    return row


async def get_policy(session: AsyncSession, branch_id: uuid.UUID) -> Policy:
    return Policy.from_row(await get_policy_row(session, branch_id))


async def load_slabs(session: AsyncSession) -> list[LateFineSlab]:
    return list((await session.execute(
        select(LateFineSlab).where(LateFineSlab.is_deleted == False)  # noqa: E712
        .order_by(LateFineSlab.min_minutes)
    )).scalars().all())


@dataclass
class PolicyContext:
    """Everything needed to evaluate a set of staff over [start, end], loaded in
    bulk. Build with :meth:`load`."""

    branch_id: uuid.UUID
    tz_name: str
    policy: Policy
    slabs: list[LateFineSlab]
    patterns: dict[uuid.UUID, dict[int, StaffShiftPattern]]
    overrides: dict[tuple[uuid.UUID, date], StaffShiftOverride]
    holidays: set[date]
    lectures: dict[tuple[uuid.UUID, date], list]  # (teacher_id, local day) → lectures
    punches: dict[tuple[uuid.UUID, date], list[datetime]]
    # (staff_id, day) → the teacher's own First Lecture Time "HH:MM" (§5).
    lecture_settings: dict[tuple[uuid.UUID, date], str] = field(default_factory=dict)

    @classmethod
    async def load(
        cls,
        session: AsyncSession,
        *,
        branch_id: uuid.UUID,
        staff: list[Staff],
        start: date,
        end: date,
        tz_name: str | None = None,
        with_punches: bool = True,
    ) -> "PolicyContext":
        from app.modules.attendance.services.daily_service import branch_timezone
        from app.modules.lectures.models.lecture_models import Holiday, Lecture

        tz_name = tz_name or await branch_timezone(session, branch_id)
        staff_ids = [s.id for s in staff]
        lo, _ = day_bounds(start, tz_name)
        _, hi = day_bounds(end, tz_name)

        patterns: dict[uuid.UUID, dict[int, StaffShiftPattern]] = defaultdict(dict)
        overrides: dict[tuple[uuid.UUID, date], StaffShiftOverride] = {}
        punches: dict[tuple[uuid.UUID, date], list[datetime]] = defaultdict(list)
        lectures: dict[tuple[uuid.UUID, date], list] = defaultdict(list)
        lecture_settings: dict[tuple[uuid.UUID, date], str] = {}

        if staff_ids:
            for p in (await session.execute(
                select(StaffShiftPattern).where(
                    StaffShiftPattern.staff_id.in_(staff_ids),
                    StaffShiftPattern.is_deleted == False,  # noqa: E712
                )
            )).scalars().all():
                patterns[p.staff_id][p.weekday] = p
            for o in (await session.execute(
                select(StaffShiftOverride).where(
                    StaffShiftOverride.staff_id.in_(staff_ids),
                    StaffShiftOverride.override_date >= start,
                    StaffShiftOverride.override_date <= end,
                    StaffShiftOverride.is_deleted == False,  # noqa: E712
                )
            )).scalars().all():
                overrides[(o.staff_id, o.override_date)] = o
            for ls in (await session.execute(
                select(StaffFirstLectureSetting).where(
                    StaffFirstLectureSetting.staff_id.in_(staff_ids),
                    StaffFirstLectureSetting.lecture_date >= start,
                    StaffFirstLectureSetting.lecture_date <= end,
                    StaffFirstLectureSetting.is_deleted == False,  # noqa: E712
                )
            )).scalars().all():
                lecture_settings[(ls.staff_id, ls.lecture_date)] = ls.first_lecture_time
            if with_punches:
                for sid, ts in (await session.execute(
                    select(StaffRawPunchLog.staff_id, StaffRawPunchLog.punch_timestamp).where(
                        StaffRawPunchLog.staff_id.in_(staff_ids),
                        StaffRawPunchLog.branch_id == branch_id,
                        StaffRawPunchLog.punch_timestamp >= lo,
                        StaffRawPunchLog.punch_timestamp < hi,
                        StaffRawPunchLog.is_deleted == False,  # noqa: E712
                    )
                )).all():
                    punches[(sid, local_date_of(ts, tz_name))].append(_utc(ts))

        teacher_ids = [s.linked_teacher_id for s in staff if s.linked_teacher_id]
        if teacher_ids:
            for lec in (await session.execute(
                select(Lecture).where(
                    Lecture.branch_id == branch_id,
                    Lecture.scheduled_start >= lo,
                    Lecture.scheduled_start < hi,
                    Lecture.is_deleted == False,  # noqa: E712
                    Lecture.lecture_status.notin_(_IGNORED_LECTURE_STATUSES),
                    or_(
                        Lecture.teacher_id.in_(teacher_ids),
                        Lecture.actual_teacher_id.in_(teacher_ids),
                    ),
                )
            )).scalars().all():
                d = local_date_of(lec.scheduled_start, tz_name)
                for tid in {lec.teacher_id, lec.actual_teacher_id} - {None}:
                    if tid in teacher_ids:
                        lectures[(tid, d)].append(lec)

        holidays = set((await session.execute(
            select(Holiday.holiday_date).where(
                Holiday.branch_id == branch_id,
                Holiday.holiday_date >= start,
                Holiday.holiday_date <= end,
                Holiday.is_deleted == False,  # noqa: E712
            )
        )).scalars().all())

        return cls(
            branch_id=branch_id, tz_name=tz_name,
            policy=await get_policy(session, branch_id),
            slabs=await load_slabs(session),
            patterns=dict(patterns), overrides=overrides, holidays=holidays,
            lectures=dict(lectures), punches=dict(punches),
            lecture_settings=lecture_settings,
        )

    def shift_for(self, staff: Staff, day: date) -> AppliedShift:
        return resolve_shift(
            day, staff, self.patterns.get(staff.id), self.overrides.get((staff.id, day))
        )

    def set_first_lecture(self, staff: Staff, day: date) -> datetime | None:
        """The teacher's own First Lecture Time for the day (§5), as a UTC
        instant, or None when they did not set one."""
        raw = self.lecture_settings.get((staff.id, day))
        hm = parse_hhmm(raw) if raw else None
        if hm is None:
            return None
        return _utc(local_time_on(day, self.tz_name, hm[0], hm[1]))

    def first_lecture(self, staff: Staff, day: date) -> FirstLecture | None:
        """The teacher's first lecture of the day (FRS §4.2, T3/T7/T8). Counts
        lectures they were scheduled for or actually delivered; cancelled ones
        are skipped. Missed = marked no-show, or delivered by somebody else."""
        tid = staff.linked_teacher_id
        if tid is None:
            return None
        lecs = self.lectures.get((tid, day)) or []
        if not lecs:
            return None
        first = min(lecs, key=lambda lec: _utc(lec.scheduled_start))
        effective = first.actual_teacher_id or first.teacher_id
        missed = first.lecture_status == "no_show" or effective != tid
        return FirstLecture(
            scheduled_start=_utc(first.scheduled_start),
            actual_start=_utc(first.actual_start),
            missed=missed,
            lecture_id=first.id,
        )

    def evaluate_staff_day(
        self,
        staff: Staff,
        day: date,
        *,
        first_in: datetime | None = None,
        last_out: datetime | None = None,
        manual: bool = False,
    ) -> Evaluation:
        """Evaluate from the loaded punches, or from explicit IN/OUT for a
        manual row."""
        if not manual:
            first_in, last_out = collapse_punches(
                self.punches.get((staff.id, day), []), self.policy.duplicate_punch_seconds
            )
        staff_type = staff.staff_type if staff.staff_type in STAFF_TYPES else NON_TEACHING
        return evaluate(
            day=day, tz_name=self.tz_name, staff_type=staff_type,
            shift=self.shift_for(staff, day), first_in=first_in, last_out=last_out,
            is_holiday=day in self.holidays,
            first_lecture=self.first_lecture(staff, day) if staff_type == TEACHING else None,
            policy=self.policy, slabs=self.slabs, manual=manual,
            set_first_lecture=(
                self.set_first_lecture(staff, day) if staff_type == TEACHING else None),
        )


# ── Writing ──────────────────────────────────────────────────────────────────


async def rebuild_day(
    session: AsyncSession,
    ctx: PolicyContext,
    staff: Staff,
    day: date,
    existing: StaffDailyAttendance | None,
) -> StaffDailyAttendance | None:
    """(Re)evaluate one staff-day and persist it. A MANUAL row keeps its
    hand-entered IN/OUT but is re-judged (flags/fine) like any other day. A day
    with no punches and no row is left alone (absent days have no row)."""
    if existing is not None and existing.source == "MANUAL":
        ev = ctx.evaluate_staff_day(
            staff, day, first_in=existing.first_in, last_out=existing.last_out, manual=True,
        )
        apply_to_row(existing, ev)
        existing.source = "MANUAL"
        await session.flush()
        return existing

    ev = ctx.evaluate_staff_day(staff, day)
    if existing is None and ev.first_in is None:
        return None
    if existing is None:
        existing = StaffDailyAttendance(
            staff_id=staff.id, branch_id=ctx.branch_id, attendance_date=day,
        )
        session.add(existing)
    apply_to_row(existing, ev)
    existing.source = "BIOMETRIC" if ev.first_in is not None else "SYSTEM"
    existing.is_deleted = False
    await session.flush()
    return existing


async def recalculate(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    start: date,
    end: date,
    staff_ids: list[uuid.UUID] | None = None,
) -> dict:
    """Explicit admin recalculation (FRS §9) — re-judge every staff-day in the
    range against the current shifts, timetable and policy. Bulk-loaded."""
    q = select(Staff).where(Staff.branch_id == branch_id, Staff.is_deleted == False)  # noqa: E712
    if staff_ids:
        q = q.where(Staff.id.in_(staff_ids))
    staff = list((await session.execute(q)).scalars().all())
    ctx = await PolicyContext.load(
        session, branch_id=branch_id, staff=staff, start=start, end=end,
    )
    rows = {
        (r.staff_id, r.attendance_date): r
        for r in (await session.execute(
            select(StaffDailyAttendance).where(
                StaffDailyAttendance.branch_id == branch_id,
                StaffDailyAttendance.attendance_date >= start,
                StaffDailyAttendance.attendance_date <= end,
                StaffDailyAttendance.staff_id.in_([s.id for s in staff] or [uuid.uuid4()]),
                StaffDailyAttendance.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    evaluated = 0
    day = start
    while day <= end:
        for s in staff:
            if await rebuild_day(session, ctx, s, day, rows.get((s.id, day))) is not None:
                evaluated += 1
        day += timedelta(days=1)
    return {"evaluated": evaluated, "staff": len(staff), "start": start, "end": end}


# ── Reading (stored figures, legacy fallback) ────────────────────────────────


def stored_flags(row: StaffDailyAttendance) -> list[str]:
    return [f for f in (row.flags or []) if f in ALL_FLAGS]


def legacy_fine(
    row: StaffDailyAttendance, staff: Staff, tz_name: str, slabs: list[LateFineSlab]
) -> tuple[int, float, str]:
    """(late_minutes, fine, reference HH:MM) the pre-policy way, for a row that
    was never evaluated (FRS: history is not rewritten without a recalc)."""
    from app.modules.attendance.services import staff_late_fine_service as lf

    ref = lf.start_for_day(row.attendance_date, staff)
    in_utc = _utc(row.first_in)
    if in_utc is None:
        return 0, 0.0, ref
    mins = lf.late_minutes(ref, in_utc.astimezone(get_tz(tz_name)))
    fine, _ = lf.fine_for(mins, slabs)
    return mins, float(fine), ref


def day_figures(
    row: StaffDailyAttendance, staff: Staff, tz_name: str, slabs: list[LateFineSlab]
) -> dict:
    """The late/fine/flags figures every report shows for a day row — stored
    evaluation when present, legacy computation otherwise.

    An HR waiver (``fine_decision == WAIVE``) is applied here, the one place
    every reader (late-fine report, register, exceptions, portal, payroll) gets
    its fine from: ``fine`` becomes 0 and ``fine_raw`` keeps the original."""
    tz = get_tz(tz_name)
    if row.evaluated_at is not None:
        ref = _utc(row.reference_at)
        return _with_decision(row, {
            "late_minutes": int(row.late_minutes or 0),
            "fine": float(row.fine_amount or 0),
            "reference_kind": row.reference_kind,
            "reference": ref.astimezone(tz).strftime("%H:%M") if ref else None,
            "flags": stored_flags(row),
            "evaluated": True,
        })
    mins, fine, ref = legacy_fine(row, staff, tz_name, slabs)
    flags = [LATE] if mins > 0 else []
    if row.signoff == "MISSING" and row.first_in is not None:
        flags.append(INCOMPLETE)
    if row.source == "MANUAL":
        flags.append(MANUAL_PUNCH)
    return _with_decision(row, {
        "late_minutes": mins, "fine": fine, "reference_kind": "SHIFT",
        "reference": _hhmm(ref), "flags": flags, "evaluated": False,
    })


FINE_KEEP = "KEEP"
FINE_WAIVE = "WAIVE"


def _with_decision(row: StaffDailyAttendance, fig: dict) -> dict:
    raw = fig["fine"]
    decision = getattr(row, "fine_decision", None) if raw > 0 else None
    fig["fine_raw"] = raw
    fig["fine_decision"] = decision
    fig["waived"] = decision == FINE_WAIVE
    if fig["waived"]:
        fig["fine"] = 0.0
    return fig


def cap_monthly(total: float, policy: Policy) -> float:
    """Apply the (optional, default off) monthly fine cap."""
    if policy.monthly_fine_cap is not None and policy.monthly_fine_cap >= 0:
        return round(min(total, policy.monthly_fine_cap), 2)
    return round(total, 2)
