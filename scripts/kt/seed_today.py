"""Add today's morning punches to the LOCAL demo database so the "today" screens
(Home, Today, Attendance overview, staff day register) look live in the guide.
Run after seed_demo.py; safe to re-run (skips if today already has punches)."""

from __future__ import annotations

import asyncio
import os
import random
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
assert "localhost" in os.environ.get("DATABASE_URL", ""), "local demo database only"

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import app.main  # noqa: E402,F401
from app.modules.attendance.models.attendance_models import RawPunchLog, StaffRawPunchLog  # noqa: E402
from app.modules.attendance.services import daily_service  # noqa: E402
from app.modules.attendance.services import staff_policy_service as policy  # noqa: E402
from app.modules.auth.models.auth_models import Branch  # noqa: E402
from app.modules.batch.models.batch_models import Batch  # noqa: E402
from app.modules.staff.models.staff_models import Staff  # noqa: E402
from app.modules.student.models.student_models import StudentBatchMapping  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
random.seed(16)


def ist(d, h, m):
    return datetime.combine(d, time(h, m), tzinfo=IST).astimezone(timezone.utc)


async def main() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    Session = async_sessionmaker(engine, expire_on_commit=False)
    today = datetime.now(IST).date()
    async with Session() as s:
        branch = (await s.execute(select(Branch))).scalars().first()
        lo = ist(today, 0, 0)
        if (await s.execute(select(func.count()).select_from(RawPunchLog)
                            .where(RawPunchLog.punch_timestamp >= lo))).scalar():
            print("today already seeded")
            return
        rows = (await s.execute(select(StudentBatchMapping.student_id, Batch.class_start_time)
                                .join(Batch, Batch.id == StudentBatchMapping.batch_id))).all()
        for sid, start in rows:
            if random.random() < 0.1:
                continue
            h = 7 if start == "08:00" else 13
            s.add(RawPunchLog(device_id="DEMO-DEVICE", student_id=sid, branch_id=branch.id,
                              punch_timestamp=ist(today, h, random.choice([35, 45, 52, 58, 59]))
                              + timedelta(minutes=random.choice([0, 0, 0, 9]))))
        staff = list((await s.execute(select(Staff))).scalars())
        for st in staff:
            if random.random() < 0.1:
                continue
            h = 7 if st.staff_type == "TEACHING" else 8
            s.add(StaffRawPunchLog(device_id="DEMO-DEVICE", staff_id=st.id, branch_id=branch.id,
                                   punch_timestamp=ist(today, h, 0) + timedelta(minutes=random.choice([45, 52, 58, 62, 70]))))
        await s.commit()
        for sid, _ in rows:
            await daily_service.rebuild_daily(s, student_id=sid, branch_id=branch.id, day=today,
                                              tz_name="Asia/Kolkata")
        await policy.recalculate(s, branch_id=branch.id, start=today, end=today)
        await s.commit()
    await engine.dispose()
    print("today's punches added")


if __name__ == "__main__":
    asyncio.run(main())
