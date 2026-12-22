"""Test Portal — rank list (spec Section 3) + per-subject columns + history.

Two subjects over two batches, crafted so two students tie on total — exercises
the tie-aware ranking (same total → same rank, next rank skips), the per-subject
columns in the rank list and its exports, and the per-subject breakdown that the
student profile's Test History shows.
"""

import uuid

import pytest
from sqlalchemy import select

from app.modules.academic.models.academic_models import Subject
from app.modules.student.models.student_models import Student, StudentBatchMapping
from app.modules.student.repositories import student_repository
from app.modules.tests.services import ranklist_export, test_service

PHY = uuid.UUID("00000000-0000-0000-0000-000000000050")


async def _student(db_session, seed_data, prn, batch_id) -> uuid.UUID:
    s = Student(
        id=uuid.uuid4(), branch_id=seed_data["branch_a"].id,
        academic_year_id=seed_data["academic_year"].id,
        first_name=prn, last_name="S", enrollment_number=prn,
        status="active", is_deleted=False,
    )
    db_session.add(s)
    db_session.add(StudentBatchMapping(
        student_id=s.id, batch_id=batch_id, branch_id=seed_data["branch_a"].id,
        status="active", is_deleted=False,
    ))
    await db_session.flush()
    return s.id


async def _setup(db_session, seed_data):
    chem = Subject(
        id=uuid.uuid4(), branch_id=seed_data["branch_a"].id,
        academic_year_id=seed_data["academic_year"].id,
        course_id=seed_data["course"].id, name="Chemistry", code="CHEM",
        is_deleted=False,
    )
    db_session.add(chem)
    await db_session.flush()
    a, b = seed_data["batch"].id, seed_data["batch_b"].id
    st = {
        "PRNA": await _student(db_session, seed_data, "PRNA", a),
        "PRNB": await _student(db_session, seed_data, "PRNB", a),
        "PRNC": await _student(db_session, seed_data, "PRNC", b),
        "PRND": await _student(db_session, seed_data, "PRND", b),
    }
    test = await test_service.create_test(
        db_session,
        {
            "name": "PCP Test — ranking",
            "batch_ids": [a, b],
            "subjects": [
                {"subject_id": PHY, "total_marks": 80.0},
                {"subject_id": chem.id, "total_marks": 80.0},
            ],
        },
        current_user_id=seed_data["admin_user"].id,
    )
    await db_session.flush()
    # Totals: A 70+60=130, B 65+65=130 (tie), C 50+50=100, D 40+40=80.
    await test_service.upload_subject_csv(
        db_session, test.id, PHY, seed_data["branch_a"].id,
        b"Student Name,PRN Number,Marks Obtained\nA,PRNA,70\nB,PRNB,65\nC,PRNC,50\nD,PRND,40\n",
        current_user_id=seed_data["admin_user"].id,
    )
    await test_service.upload_subject_csv(
        db_session, test.id, chem.id, seed_data["branch_a"].id,
        b"Student Name,PRN Number,Marks Obtained\nA,PRNA,60\nB,PRNB,65\nC,PRNC,50\nD,PRND,40\n",
        current_user_id=seed_data["admin_user"].id,
    )
    await db_session.flush()
    return test, chem, st


@pytest.mark.usefixtures("seed_data")
async def test_ranklist_tie_aware_and_subject_columns(db_session, seed_data):
    test, chem, st = await _setup(db_session, seed_data)
    rl = await test_service.get_ranklist(db_session, test.id, seed_data["branch_a"].id)

    # A and B tie on 130 → both Rank 1 and the next is Rank 3 (DOC-20261221
    # §3.1). The PCM order (no Maths here) only decides who is listed first:
    # A has more Physics (70 > 65).
    by_prn = {r["prn"]: r for r in rl["ranked"]}
    assert rl["tie_break"] == {"stream": "PCM", "order": ["Physics", "Chemistry"]}
    assert [r["prn"] for r in rl["ranked"]] == ["PRNA", "PRNB", "PRNC", "PRND"]
    assert by_prn["PRNA"]["rank"] == 1
    assert by_prn["PRNB"]["rank"] == 1
    assert by_prn["PRNC"]["rank"] == 3
    assert by_prn["PRND"]["rank"] == 4
    # One test for two batches (§7.2/§7.3): each row names its batch + colour.
    assert rl["multi_batch"] is True and len(rl["batches"]) == 2
    assert by_prn["PRNA"]["batch_id"] == seed_data["batch"].id
    assert by_prn["PRNC"]["batch_id"] == seed_data["batch_b"].id
    assert by_prn["PRNA"]["batch_color"] != by_prn["PRNC"]["batch_color"]
    assert by_prn["PRNA"]["marks_obtained"] == 130

    # Per-subject columns present and populated.
    assert [s["subject_name"] for s in rl["subjects"]] == ["Physics", "Chemistry"]
    assert by_prn["PRNA"]["subject_marks"] == {"Physics": 70, "Chemistry": 60}
    assert rl["total_marks"] == 160


@pytest.mark.usefixtures("seed_data")
async def test_ranklist_exports_carry_subject_columns(db_session, seed_data):
    test, chem, st = await _setup(db_session, seed_data)
    rl = await test_service.get_ranklist(db_session, test.id, seed_data["branch_a"].id)

    html = ranklist_export.ranklist_html(brand="Matrix Science Academy", ranklist=rl)
    # Headers carry the per-subject / overall max marks from the test setup.
    assert "<th class='c'>Physics (80)</th>" in html
    assert "<th class='c'>Chemistry (80)</th>" in html
    assert "<th class='c'>Total (160)</th>" in html
    # The % column is gone.
    assert "<th>%</th>" not in html and "<th class='c'>%</th>" not in html
    # Column colour scale reaches the PDF HTML: the top total (130) is painted.
    assert "background:#" in html

    # Multi-batch: a Batch column, and the tie-break rule is printed.
    assert "<th>Batch</th>" in html
    assert "Equal totals share the same rank; listed by Physics, then Chemistry (PCM)." in html

    xlsx = ranklist_export.ranklist_xlsx(brand="Matrix Science Academy", ranklist=rl)
    assert xlsx[:2] == b"PK"  # a real .xlsx (zip) came back


def test_colour_scale_endpoints_ties_and_flat():
    # Highest → green, lowest → red, midpoint → white.
    assert ranklist_export._scale_rgb(50, 10, 50) == ranklist_export._GREEN
    assert ranklist_export._scale_rgb(10, 10, 50) == ranklist_export._RED
    assert ranklist_export._scale_rgb(30, 10, 50) == ranklist_export._WHITE
    # Ties resolve to the same colour.
    assert ranklist_export._scale_rgb(42, 10, 50) == ranklist_export._scale_rgb(42, 10, 50)
    # No spread (everyone tied / single student) → no colour at all.
    assert ranklist_export._scale_rgb(20, 20, 20) is None


def test_colour_scale_ignores_absentees():
    rl = {
        "ranked": [
            {"marks_obtained": 90, "subject_marks": {"Physics": 45}},
            {"marks_obtained": 30, "subject_marks": {"Physics": 15}},
        ],
        "absentees": [{"marks_obtained": None, "subject_marks": {}}],
        "subjects": [{"subject_name": "Physics"}],
    }
    bounds = ranklist_export._column_bounds(rl)
    # Bounds come only from the two appeared students, not the absentee's blank.
    assert bounds["__total__"] == (30, 90)
    assert bounds["Physics"] == (15, 45)


@pytest.mark.usefixtures("seed_data")
async def test_student_history_has_subject_breakdown(db_session, seed_data):
    test, chem, st = await _setup(db_session, seed_data)
    await db_session.commit()
    history = await student_repository.get_test_history(
        db_session, st["PRNA"], seed_data["branch_a"].id,
    )
    row = next(h for h in history if h["test_id"] == test.id)
    assert row["subject_marks"] == {"Physics": 70, "Chemistry": 60}
    assert row["marks_obtained"] == 130
    assert row["is_absent"] is False


def test_tie_break_plan_and_key():
    """DOC-20261221 §3.2: PCB = Biology → Physics → Chemistry, PCM = Maths →
    Physics → Chemistry; Botany + Zoology count as Biology."""
    pcb = test_service.tie_break_plan(["Physics", "Chemistry", "Botany", "Zoology"])
    assert pcb == {"stream": "PCB", "order": ["Biology", "Physics", "Chemistry"]}
    pcm = test_service.tie_break_plan(["Mathematics", "Physics", "Chemistry"])
    assert pcm == {"stream": "PCM", "order": ["Maths", "Physics", "Chemistry"]}
    a = test_service.tie_break_key(300, {"Botany": 50, "Zoology": 60, "Physics": 90,
                                         "Chemistry": 100}, pcb["order"])
    b = test_service.tie_break_key(300, {"Botany": 70, "Zoology": 30, "Physics": 95,
                                         "Chemistry": 105}, pcb["order"])
    assert a > b  # Biology 110 beats 100 before Physics is looked at
    c = test_service.tie_break_key(200, {"Mathematics": 80, "Physics": None,
                                         "Chemistry": 60}, pcm["order"])
    assert c == (200.0, 80.0, 0.0, 60.0)  # absent in a subject counts as 0


def _rank_rows(rows):
    """Run the real ranking step on (name, {subject: marks}) rows."""
    order = test_service.tie_break_plan(list(rows[0][1]))["order"]
    return test_service.rank_order([
        (n, n, test_service.tie_break_key(sum(m.values()), m, order)) for n, m in rows
    ])


def test_doc_20261221_worked_examples():
    """§3.3 PCM and §3.4 PCB examples exactly as printed in the document."""
    pcm = [
        ("Student C", {"Maths": 85, "Physics": 80, "Chemistry": 75}),
        ("Student D", {"Maths": 80, "Physics": 75, "Chemistry": 70}),
        ("Student A", {"Maths": 90, "Physics": 80, "Chemistry": 70}),
        ("Student B", {"Maths": 85, "Physics": 85, "Chemistry": 70}),
    ]
    assert _rank_rows(pcm) == [("Student A", 1), ("Student B", 1),
                               ("Student C", 1), ("Student D", 4)]
    pcb = [
        ("Student R", {"Biology": 80, "Physics": 75, "Chemistry": 72}),
        ("Student Q", {"Biology": 88, "Physics": 82, "Chemistry": 70}),
        ("Student P", {"Biology": 92, "Physics": 78, "Chemistry": 70}),
    ]
    assert _rank_rows(pcb) == [("Student P", 1), ("Student Q", 1), ("Student R", 3)]
    # Point 6: equal on every subject → same rank, alphabetical by name.
    same = [("zara", {"Maths": 50, "Physics": 50, "Chemistry": 50}),
            ("Aman", {"Maths": 50, "Physics": 50, "Chemistry": 50})]
    assert _rank_rows(same) == [("Aman", 1), ("zara", 1)]
