"""Seed a LOCAL demo database for the KT / user-guide screenshots.

Everything here is made-up demo data (fictional names, phone numbers 90000…),
so the guide never shows real students or staff. Never run against production.

    DATABASE_URL=postgresql+asyncpg://postgres:pw@localhost:15433/kt \
      backend/.venv/Scripts/python.exe scripts/kt/seed_demo.py

Logins it creates (all password ``Demo@1234``, local only) are listed in
``LOGINS`` and printed at the end.
"""

from __future__ import annotations

import asyncio
import os
import random
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

assert "localhost" in os.environ.get("DATABASE_URL", ""), "local demo database only"

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import app.main  # noqa: E402,F401  (registers every model)
from app.modules.academic.models.academic_models import AcademicYear, Course, Subject  # noqa: E402
from app.modules.attendance.models.attendance_models import (  # noqa: E402
    RawPunchLog,
    StaffRawPunchLog,
)
from app.modules.attendance.services import daily_service  # noqa: E402
from app.modules.attendance.services import staff_policy_service as policy  # noqa: E402
from app.modules.auth.models.access_models import BatchCoordinator  # noqa: E402
from app.modules.auth.models.auth_models import Branch, Role, User, UserBranchRole, UserRole  # noqa: E402
from app.modules.auth.services.auth_service import hash_password  # noqa: E402
from app.modules.batch.models.batch_models import Batch, BatchSubjectMapping  # noqa: E402
from app.modules.classroom.models.classroom_models import Classroom  # noqa: E402
from app.modules.lectures.models.lecture_models import Holiday, Lecture  # noqa: E402
from app.modules.staff.models.staff_models import Department, Staff  # noqa: E402
from app.modules.student.models.student_models import Student, StudentBatchMapping  # noqa: E402
from app.modules.teacher.models.teacher_models import (  # noqa: E402
    Teacher,
    TeacherLeave,
    TeacherSubjectMapping,
    WeekendWork,
)

IST = timezone(timedelta(hours=5, minutes=30))
PASSWORD = "Demo@1234"
TODAY = datetime.now(IST).date()
random.seed(20261216)

FIRST = ["Aarav", "Vihaan", "Aditya", "Sai", "Arjun", "Reyansh", "Krishna", "Ishaan",
         "Ananya", "Diya", "Saanvi", "Aadhya", "Pari", "Myra", "Anika", "Kiara",
         "Rohan", "Kabir", "Atharv", "Yash", "Tanvi", "Riya", "Sneha", "Pooja"]
LAST = ["Sharma", "Patil", "Deshmukh", "Kulkarni", "Joshi", "Pawar", "Shinde", "Jadhav",
        "More", "Gaikwad", "Chavan", "Bhosale", "Rao", "Nair", "Iyer", "Mehta"]

# email / username → (first, last, role)
LOGINS = {
    "superadmin@example.com": ("Sunita", "Admin", "super_admin"),
    "branchadmin@example.com": ("Rakesh", "Manager", "branch_admin"),
    "academichead@example.com": ("Meera", "Academic", "academic_head"),
    "coordinator@example.com": ("Nikhil", "Floor", "floor_coordinator"),
    "accounts@example.com": ("Priya", "Accounts", "accounts"),
    "payroll@example.com": ("Vikram", "Payroll", "payroll_admin"),
    "teacher@example.com": ("Anil", "Teacher", "teacher"),
}


def ist(d: date, h: int, m: int) -> datetime:
    return datetime.combine(d, time(h, m), tzinfo=IST).astimezone(timezone.utc)


def days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


async def main() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as s:
        # ── Branch, academics ───────────────────────────────────────────────
        branch = Branch(name="Demo Science Academy – Main", code="MAIN",
                        timezone="Asia/Kolkata", phone="9000000000", address="Demo Road, Pune")
        s.add(branch)
        await s.flush()
        B = branch.id
        ay = AcademicYear(branch_id=B, name="2026-2027", start_year=2026, end_year=2027)
        s.add(ay)
        await s.flush()
        jee = Course(branch_id=B, name="JEE (PCM)", code="JEE", duration_years=2)
        neet = Course(branch_id=B, name="NEET (PCB)", code="NEET", duration_years=2)
        s.add_all([jee, neet])
        await s.flush()
        subj = {}
        for course, names in ((jee, ["Physics", "Chemistry", "Maths"]),
                              (neet, ["Physics", "Chemistry", "Biology"])):
            for n in names:
                sub = Subject(branch_id=B, academic_year_id=ay.id, course_id=course.id,
                              name=n, code=f"{course.code}-{n[:3].upper()}")
                s.add(sub)
                subj[(course.code, n)] = sub
        await s.flush()
        batches = {
            "11th Impulse": (jee, "08:00", "13:00"), "11th Sprint": (jee, "08:00", "13:00"),
            "12th Target": (jee, "13:30", "18:30"), "12th NEET Achievers": (neet, "08:00", "13:00"),
        }
        batch_rows = {}
        for i, (name, (course, st, en)) in enumerate(batches.items()):
            b = Batch(branch_id=B, start_academic_year_id=ay.id, end_academic_year_id=ay.id,
                      course_id=course.id, name=name, code=f"B{i+1}", capacity=40,
                      class_start_time=st, class_end_time=en)
            s.add(b)
            batch_rows[name] = b
        rooms = [Classroom(branch_id=B, name=f"Room {n}", code=f"R{n}", capacity=40)
                 for n in (101, 102, 201, 202)]
        s.add_all(rooms)
        await s.flush()
        for name, b in batch_rows.items():
            for (code, _), sub in subj.items():
                if code == batches[name][0].code:
                    s.add(BatchSubjectMapping(batch_id=b.id, subject_id=sub.id, branch_id=B))

        # ── Roles + admin logins ────────────────────────────────────────────
        roles = {r.name: r for r in (await s.execute(select(Role))).scalars()}
        for name, disp in (("super_admin", "Super Admin"), ("teacher_portal", "Staff Portal")):
            if name not in roles:
                roles[name] = Role(name=name, display_name=disp)
                s.add(roles[name])
        await s.flush()
        users = {}
        for email, (fn, ln, role) in LOGINS.items():
            u = User(email=email, username=email.split("@")[0], password_hash=hash_password(PASSWORD),
                     first_name=fn, last_name=ln, primary_branch_id=B, must_change_password=False,
                     phone="9000000001")
            s.add(u)
            await s.flush()
            s.add(UserRole(user_id=u.id, role_id=roles[role].id))
            s.add(UserBranchRole(user_id=u.id, branch_id=B, role_id=roles[role].id))
            users[role] = u
        await s.flush()
        for name in ("11th Impulse", "11th Sprint"):
            s.add(BatchCoordinator(user_id=users["floor_coordinator"].id,
                                   batch_id=batch_rows[name].id, branch_id=B))

        # ── Departments, staff, teachers ────────────────────────────────────
        depts = {}
        for name, lo in (("Teaching", 10000), ("Office", 20000), ("Housekeeping", 30000),
                         ("Security", 40000)):
            depts[name] = Department(branch_id=B, name=name, id_range_start=lo + 1,
                                     id_range_end=lo + 999)
            s.add(depts[name])
        await s.flush()
        teacher_specs = [("Anil", "Kulkarni", "Physics"), ("Kavita", "Joshi", "Chemistry"),
                         ("Suresh", "Patil", "Maths"), ("Deepa", "Nair", "Biology"),
                         ("Rahul", "Deshmukh", "Physics"), ("Neha", "Iyer", "Maths")]
        teachers, staff = [], []
        for i, (fn, ln, subject_name) in enumerate(teacher_specs):
            t = Teacher(branch_id=B, first_name=fn, last_name=ln, phone=f"90000100{i:02d}",
                        qualification="M.Sc.", years_experience=5 + i,
                        user_id=users["teacher"].id if i == 0 else None)
            s.add(t)
            await s.flush()
            for (code, n), sub in subj.items():
                if n == subject_name:
                    s.add(TeacherSubjectMapping(teacher_id=t.id, subject_id=sub.id, branch_id=B))
            st = Staff(branch_id=B, emp_code=str(10001 + i), title="Prof.", first_name=fn,
                       last_name=ln, department_id=depts["Teaching"].id,
                       designation=f"{subject_name} Faculty", linked_teacher_id=t.id,
                       phone=f"90000100{i:02d}", shift_start="08:00", shift_end="16:00",
                       weekly_off_days="", staff_type="TEACHING")
            s.add(st)
            teachers.append((t, subject_name))
            staff.append(st)
        for dept, specs in (("Office", [("Sanjay", "More", "Office Executive"),
                                        ("Komal", "Pawar", "Receptionist")]),
                            ("Housekeeping", [("Ramesh", "Jadhav", "Housekeeping"),
                                              ("Lata", "Gaikwad", "Housekeeping")]),
                            ("Security", [("Ganesh", "Chavan", "Security Guard")])):
            for j, (fn, ln, desig) in enumerate(specs):
                st = Staff(branch_id=B, emp_code=str(depts[dept].id_range_start + j),
                           first_name=fn, last_name=ln, department_id=depts[dept].id,
                           designation=desig, phone=f"9000020{len(staff):03d}",
                           shift_start="09:00", shift_end="18:00", weekly_off_days="",
                           staff_type="NON_TEACHING")
                s.add(st)
                staff.append(st)
        await s.flush()

        # Staff portal logins: a teacher (10001) and an office staff member (20001).
        for st in (staff[0], next(x for x in staff if x.emp_code == "20001")):
            u = User(email=f"{st.emp_code}@staff.example.com", username=st.emp_code,
                     password_hash=hash_password(PASSWORD), first_name=st.first_name,
                     last_name=st.last_name, staff_id=st.id, primary_branch_id=B,
                     must_change_password=False)
            s.add(u)
            await s.flush()
            s.add(UserRole(user_id=u.id, role_id=roles["teacher_portal"].id))
            users[f"portal_{st.emp_code}"] = u

        # ── Students ────────────────────────────────────────────────────────
        students = []
        n = 0
        for name, b in batch_rows.items():
            for _ in range(12):
                n += 1
                fn, ln = random.choice(FIRST), random.choice(LAST)
                stu = Student(branch_id=B, academic_year_id=ay.id, first_name=fn, last_name=ln,
                              enrollment_number=f"PRN{26000 + n}", phone=f"9000300{n:03d}",
                              parent_mobile=f"9000400{n:03d}", gender=random.choice(["M", "F"]),
                              course_id=batches[name][0].id, standard=name[:4],
                              target_exam=batches[name][0].code, fees_status="Paid")
                s.add(stu)
                students.append((stu, b))
        await s.flush()
        for stu, b in students:
            s.add(StudentBatchMapping(student_id=stu.id, batch_id=b.id, branch_id=B))
        s.add(Holiday(branch_id=B, holiday_date=TODAY - timedelta(days=20), name="Demo Holiday"))
        await s.commit()

        # ── Lectures: 3 per batch per working day, last 14 days → next 7 ────
        slots = {"08:00": [(8, 0), (9, 30), (11, 0)], "13:30": [(13, 30), (15, 0), (16, 30)]}
        by_subject: dict[str, list] = {}
        for t, sn in teachers:
            by_subject.setdefault(sn, []).append(t)
        for d in days(TODAY - timedelta(days=14), TODAY + timedelta(days=7)):
            if d.weekday() == 6:
                continue
            for bi, (name, b) in enumerate(batch_rows.items()):
                course = batches[name][0]
                names = [k[1] for k in subj if k[0] == course.code]
                for li, (h, m) in enumerate(slots[batches[name][1]]):
                    sn = names[(li + d.toordinal() + bi) % 3]
                    t = by_subject[sn][(d.toordinal() + bi) % len(by_subject[sn])]
                    start, end = ist(d, h, m), ist(d, h, m) + timedelta(minutes=80)
                    lec = Lecture(teacher_id=t.id, batch_id=b.id, subject_id=subj[(course.code, sn)].id,
                                  classroom_id=rooms[bi].id, scheduled_start=start, scheduled_end=end,
                                  branch_id=B, academic_year_id=ay.id, lecture_status="scheduled",
                                  delivery_mode="offline")
                    if d < TODAY or (d == TODAY and h < 10):
                        r = random.random()
                        if r < 0.06:
                            lec.lecture_status = "no_show"
                        else:
                            late = random.choice([0, 0, 0, 0, 3, 7])
                            short = random.choice([0, 0, 0, 0, 5])
                            lec.lecture_status = "completed"
                            lec.actual_start = start + timedelta(minutes=late)
                            lec.actual_end = end - timedelta(minutes=short)
                            lec.late_flag = late > 0
                            lec.actual_duration_min = 80 - late - short
                    s.add(lec)
        await s.commit()

        # ── Student punches → daily attendance (last 14 days) ───────────────
        for d in days(TODAY - timedelta(days=14), TODAY - timedelta(days=1)):
            if d.weekday() == 6:
                continue
            for stu, b in students:
                if random.random() < 0.12:
                    continue  # absent
                h0 = 7 if batches[b.name][1] == "08:00" else 13
                first = ist(d, h0, random.choice([35, 45, 50, 55, 58]) if random.random() > 0.1 else 59) \
                    + timedelta(minutes=random.choice([0, 0, 0, 12]))
                s.add(RawPunchLog(device_id="DEMO-DEVICE", student_id=stu.id, punch_timestamp=first,
                                  branch_id=B))
                s.add(RawPunchLog(device_id="DEMO-DEVICE", student_id=stu.id,
                                  punch_timestamp=first + timedelta(hours=5, minutes=10), branch_id=B))
        await s.commit()
        for d in days(TODAY - timedelta(days=14), TODAY - timedelta(days=1)):
            if d.weekday() == 6:
                continue
            for stu, _ in students:
                await daily_service.rebuild_daily(s, student_id=stu.id, branch_id=B, day=d,
                                                  tz_name="Asia/Kolkata")
            await s.commit()

        # ── Staff punches (1 Nov → yesterday) + late-fine evaluation ────────
        start = date(TODAY.year, TODAY.month, 1) - timedelta(days=1)
        start = date(start.year, start.month, 1)
        for d in days(start, TODAY - timedelta(days=1)):
            for st in staff:
                if d.weekday() == 6 or random.random() < 0.08:
                    continue
                base_h = 7 if st.staff_type == "TEACHING" else 8
                mins = random.choice([40, 45, 50, 55, 58, 59, 62, 66, 75])
                first = ist(d, base_h, 0) + timedelta(minutes=mins)
                s.add(StaffRawPunchLog(device_id="DEMO-DEVICE", staff_id=st.id,
                                       punch_timestamp=first, branch_id=B))
                if random.random() > 0.05:  # a few missing punch-outs
                    s.add(StaffRawPunchLog(device_id="DEMO-DEVICE", staff_id=st.id,
                                           punch_timestamp=first + timedelta(hours=8, minutes=20),
                                           branch_id=B))
        await s.commit()
        await policy.get_policy_row(s, B, create=True)
        await policy.recalculate(s, branch_id=B, start=start, end=TODAY - timedelta(days=1))
        await s.commit()

        # ── Switches: staff portal + payroll on (local only) ────────────────
        await s.execute(text("update teacher_portal_config set value = 'true' where key = 'teacher_login_enabled'"))
        await s.execute(text("update payroll_config set value = 'true' where key = 'payroll_enabled'"))
        await s.commit()

        # ── Workflow data through the real services ─────────────────────────
        from app.modules.payroll.services import month_service
        from app.modules.teacher_portal.schemas.portal_schemas import (
            SelfAssessmentItemIn,
            SelfAssessmentWrite,
        )
        from app.modules.teacher_portal.services import (
            first_lecture_service,
            late_intimation_service,
            leave_service,
            self_assessment_service,
        )
        from app.modules.tests.services import test_service

        admin = users["super_admin"]
        for y, mth in ({(start.year, start.month), (TODAY.year, TODAY.month)}):
            await month_service.upsert_month(
                s, branch_id=B, year=y, month=mth, required_days=26, notes="Demo month",
                reason=None, user_id=admin.id, ip=None, required_days_teaching=24,
                required_days_non_teaching=26)
        await s.commit()

        t_staff, office = staff[0], next(x for x in staff if x.emp_code == "20001")
        tomorrow = TODAY + timedelta(days=1 if TODAY.weekday() != 5 else 2)
        await leave_service.apply_leave(s, staff_id=staff[1].id, user_id=admin.id, leave_type="casual",
                                        start_date=TODAY + timedelta(days=3), end_date=TODAY + timedelta(days=3),
                                        half_day=False, reason="Family function")
        await leave_service.apply_leave(s, staff_id=office.id, user_id=admin.id, leave_type="sick",
                                        start_date=TODAY + timedelta(days=5), end_date=TODAY + timedelta(days=6),
                                        half_day=False, reason="Medical check-up")
        s.add(TeacherLeave(branch_id=B, staff_id=staff[2].id, teacher_id=staff[2].linked_teacher_id,
                           start_date=TODAY - timedelta(days=4), end_date=TODAY - timedelta(days=4),
                           approval_status="approved", leave_type="casual", reason="Personal work"))
        await late_intimation_service.submit(s, staff_id=t_staff.id, user_id=admin.id, day=tomorrow,
                                             expected_arrival="10:15", reason="Vehicle service appointment")
        await late_intimation_service.submit(s, staff_id=office.id, user_id=admin.id, day=TODAY,
                                             expected_arrival="16:30", reason="Child's school meeting",
                                             kind="EARLY_LEAVE")
        await first_lecture_service.set_time(s, staff_id=staff[3].id, user_id=admin.id, day=tomorrow,
                                             first_lecture_time="10:00", reason="Batch timing changed")
        form = await self_assessment_service.form_definition(s, staff_id=t_staff.id)
        pick = {it["name"]: it for c in form["categories"] for it in c["items"]}

        def item(prefix, v):
            it = next(x for k, x in pick.items() if k.startswith(prefix))
            return SelfAssessmentItemIn(item_master_id=it["id"], selected_value=v)

        for back, submit in ((1, True), (2, True), (3, False)):
            d = TODAY - timedelta(days=back)
            await self_assessment_service.save(
                s, staff_id=t_staff.id, user_id=users[f"portal_{t_staff.emp_code}"].id, submit=submit,
                data=SelfAssessmentWrite(assess_date=d, items=[
                    item("Regular lecture", "3"), item("Doubt session", "1"),
                    item("Paper checking", "2"), item("Responsibility of weekly test", "Yes")]))
        s.add(WeekendWork(branch_id=B, staff_id=staff[4].id,
                          work_date=TODAY - timedelta(days=(TODAY.weekday() + 1) % 7 or 7),
                          pre_approved_by=admin.id, approval_status="PENDING",
                          work_content="Doubt-solving session for 12th Target", origin="ADMIN"))
        await s.commit()

        # Tests: one PCM test for two batches (per-subject marks) + one NEET test.
        import io  # noqa: F401
        for tname, bnames, course in (("Weekly Test 7 – PCM", ["11th Impulse", "11th Sprint"], "JEE"),
                                      ("NEET Mock Test 3", ["12th NEET Achievers"], "NEET")):
            subjects = [subj[k] for k in subj if k[0] == course]
            test = await test_service.create_test(s, {
                "name": tname, "batch_ids": [batch_rows[n].id for n in bnames],
                "subjects": [{"subject_id": x.id, "total_marks": 100.0} for x in subjects],
                "scheduled_at": ist(TODAY - timedelta(days=3), 9, 0),
            }, current_user_id=admin.id)
            await s.flush()
            roster = [stu for stu, b in students if b.name in bnames]
            for x in subjects:
                lines = ["Student Name,PRN Number,Marks Obtained"]
                for stu in roster:
                    mark = "AB" if random.random() < 0.05 else str(random.choice(range(35, 98)))
                    lines.append(f"{stu.first_name} {stu.last_name},{stu.enrollment_number},{mark}")
                await test_service.upload_subject_csv(s, test.id, x.id, B, "\n".join(lines).encode(),
                                                      current_user_id=admin.id)
            await s.commit()

    await engine.dispose()
    print("Demo data ready. Logins (password", PASSWORD + "):")
    for email, (_, _, role) in LOGINS.items():
        print(f"  {role:18} {email}")
    print("  staff portal       10001 (teacher), 20001 (office)")


if __name__ == "__main__":
    asyncio.run(main())
