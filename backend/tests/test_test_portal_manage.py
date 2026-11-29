"""Test Portal — real ZipGrade exports with a stream tag in ExternalID, plus the
test-management actions (edit, clear results, dismiss review, list summary).

The 26-Nov FPT-4 exports had ``ExternalID`` filled with "Integrated"/"Regular"
(the student's stream) and the PRN in ``ZipGradeID``. The parser trusted
ExternalID first, so every row went to review and the whole batch was marked
absent — which read as "the upload doesn't work".
"""

import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.modules.student.models.student_models import Student, StudentBatchMapping
from app.modules.tests.models.test_models import StudentMark, TestImportReview
from app.modules.tests.services import test_service
from app.modules.tests.services import zipgrade_csv as z

PHY = uuid.UUID("00000000-0000-0000-0000-000000000050")  # seed subject (Physics)

# Trimmed copy of the real export shape (header order + the Stu/Key columns).
HEADER = (
    "QuizName,QuizClass,FirstName,LastName,ZipGradeID,ExternalID,EarnedPts,"
    "PossiblePts,PercentCorrect,QuizCreated,DataExported,KeyVersion,"
    "Stu1,Key1,EarnedPt1,PossPt1\n"
)


def _row(first, last, zid, ext, pts, poss=50):
    return (
        f'FPT - 4 l IMPULSE l 26 NOV,,{first},{last},{zid},{ext},{pts}.0,'
        f'{poss}.0,{pts * 100 // poss}.0,Nov 26 2026 03:44 pm,'
        f'Nov 26 2026 04:25 pm,A,B,B,1.0,1.0\n'
    )


STREAM_TAG_EXPORT = (
    HEADER
    + _row("Ayush", "Kadam", "2701503", "Integrated", 18)
    + _row("Gauri", "Hire", "2701451", "Integrated", 14)
    + _row("Shraddha", "Charhate", "2701557", "Regular", 31)
    + _row("Stray", "Sheet", "9999999", "Integrated", 5)          # not in batch
    + _row("Gauri", "Hire", "2701451", "Integrated", 16)          # scanned twice
).encode("utf-8")


async def _students(db_session, seed_data, prns, batch_id=None):
    batch_id = batch_id or seed_data["batch"].id
    ids = {}
    for prn in prns:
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
        ids[prn] = s.id
    await db_session.flush()
    return ids


async def _omr_test(db_session, seed_data, total=50.0):
    test = await test_service.create_test(
        db_session,
        {
            "name": "FPT-4 IMPULSE", "batch_id": seed_data["batch"].id,
            "subject_id": seed_data["subject"].id, "total_marks": total,
        },
        current_user_id=seed_data["admin_user"].id,
    )
    await db_session.flush()
    return test


# ── parser ────────────────────────────────────────────────────────────────────


def test_parser_offers_every_id_and_prefers_numeric_for_display():
    rows = z.parse_zipgrade_csv(STREAM_TAG_EXPORT)
    assert rows[0]["id_candidates"] == ["Integrated", "2701503"]
    assert rows[0]["prn"] == "2701503"       # not the word "Integrated"
    assert rows[0]["name"] == "Ayush Kadam"
    assert rows[0]["score"] == 18.0


def test_parser_strips_spreadsheet_dot_zero_from_ids():
    csv = b"FirstName,LastName,ZipGradeID,ExternalID,EarnedPts\nA,B,2701503.0,,10\n"
    assert z.parse_zipgrade_csv(csv)[0]["prn"] == "2701503"


def test_subject_parser_accepts_a_zipgrade_export():
    rows = z.parse_subject_marks_csv(STREAM_TAG_EXPORT)
    assert rows[0]["id_candidates"] == ["Integrated", "2701503"]
    assert rows[0]["marks"] == 18.0
    assert rows[0]["name"] == "Ayush Kadam"


# ── OMR upload ────────────────────────────────────────────────────────────────


async def test_stream_tag_in_external_id_still_matches_on_zipgrade_id(db_session, seed_data):
    ids = await _students(db_session, seed_data, ["2701503", "2701451", "2701557", "2701999"])
    test = await _omr_test(db_session, seed_data)

    summary = await test_service.upload_result(
        db_session, test.id, seed_data["branch_a"].id, STREAM_TAG_EXPORT,
        current_user_id=seed_data["admin_user"].id,
    )

    assert summary["matched"] == 3            # unique students, not rows
    assert summary["needs_review"] == 1       # the stray sheet only
    assert summary["absent"] == 1             # 2701999
    assert summary["total_rows"] == 5
    assert len(summary["duplicates"]) == 1 and "Gauri Hire" in summary["duplicates"][0]

    # Duplicate scan: the later row wins.
    mark = (await db_session.execute(
        select(StudentMark).where(
            StudentMark.student_id == ids["2701451"], StudentMark.test_id == test.id,
            StudentMark.is_deleted == False,
        )
    )).scalar_one()
    assert mark.marks_obtained == 16.0

    review = (await db_session.execute(
        select(TestImportReview).where(TestImportReview.test_id == test.id)
    )).scalar_one()
    assert review.csv_prn == "9999999"        # shows the PRN, not "Integrated"


async def test_subject_upload_accepts_zipgrade_export(db_session, seed_data):
    await _students(db_session, seed_data, ["2701503", "2701451", "2701557"])
    test = await test_service.create_test(
        db_session,
        {
            "name": "FPT-4 per subject", "batch_ids": [seed_data["batch"].id],
            "subjects": [{"subject_id": PHY, "total_marks": 50.0}],
        },
        current_user_id=seed_data["admin_user"].id,
    )
    await db_session.flush()

    res = await test_service.upload_subject_csv(
        db_session, test.id, PHY, seed_data["branch_a"].id, STREAM_TAG_EXPORT,
        current_user_id=seed_data["admin_user"].id,
    )
    assert res["matched"] == 3
    assert res["unmatched"] == 1
    assert res["absent"] == 0
    assert any("more than once" in e for e in res["errors"])


# ── management ────────────────────────────────────────────────────────────────


async def test_edit_test_rescales_existing_marks(db_session, seed_data):
    ids = await _students(db_session, seed_data, ["2701503"])
    test = await _omr_test(db_session, seed_data, total=50.0)
    await test_service.upload_result(
        db_session, test.id, seed_data["branch_a"].id, STREAM_TAG_EXPORT,
        current_user_id=seed_data["admin_user"].id,
    )

    updated = await test_service.update_test_details(
        db_session, test.id, seed_data["branch_a"].id,
        {"name": "  FPT-4 (renamed) ", "total_marks": 100.0},
        current_user_id=seed_data["admin_user"].id,
    )
    assert updated.name == "FPT-4 (renamed)"
    assert updated.total_marks == 100.0
    mark = (await db_session.execute(
        select(StudentMark).where(StudentMark.student_id == ids["2701503"])
    )).scalar_one()
    assert mark.max_marks == 100.0
    assert mark.percentage == pytest.approx(18.0)


async def test_edit_test_rejects_blank_name_and_bad_total(db_session, seed_data):
    test = await _omr_test(db_session, seed_data)
    for bad in ({"name": "   "}, {"total_marks": 0}):
        with pytest.raises(HTTPException) as exc:
            await test_service.update_test_details(
                db_session, test.id, seed_data["branch_a"].id, bad,
                current_user_id=seed_data["admin_user"].id,
            )
        assert exc.value.status_code == 422


async def test_edit_subject_totals_resums_overall_total(db_session, seed_data):
    test = await test_service.create_test(
        db_session,
        {
            "name": "per subject", "batch_ids": [seed_data["batch"].id],
            "subjects": [{"subject_id": PHY, "total_marks": 50.0}],
        },
        current_user_id=seed_data["admin_user"].id,
    )
    await db_session.flush()
    updated = await test_service.update_test_details(
        db_session, test.id, seed_data["branch_a"].id,
        {"subject_totals": {PHY: 120.0}, "total_marks": 999.0},
        current_user_id=seed_data["admin_user"].id,
    )
    assert updated.total_marks == 120.0     # sum of subjects wins


async def test_edit_test_other_branch_forbidden(db_session, seed_data):
    test = await _omr_test(db_session, seed_data)
    with pytest.raises(HTTPException) as exc:
        await test_service.update_test_details(
            db_session, test.id, seed_data["branch_b"].id, {"name": "x"},
            current_user_id=seed_data["admin_user"].id,
        )
    assert exc.value.status_code == 403


async def test_clear_results_then_reupload(db_session, seed_data):
    await _students(db_session, seed_data, ["2701503", "2701451"])
    test = await _omr_test(db_session, seed_data)
    branch = seed_data["branch_a"].id
    user = seed_data["admin_user"].id
    await test_service.upload_result(db_session, test.id, branch, STREAM_TAG_EXPORT, current_user_id=user)

    res = await test_service.clear_results(db_session, test.id, branch, current_user_id=user)
    assert res["cleared"] == 2
    rl = await test_service.get_ranklist(db_session, test.id, branch)
    assert rl["ranked"] == [] and rl["absentees"] == [] and rl["needs_review"] == []

    summary = await test_service.upload_result(db_session, test.id, branch, STREAM_TAG_EXPORT, current_user_id=user)
    assert summary["matched"] == 2
    rl = await test_service.get_ranklist(db_session, test.id, branch)
    assert len(rl["ranked"]) == 2


async def test_dismiss_review_and_portal_summary(db_session, seed_data):
    await _students(db_session, seed_data, ["2701503", "2701451", "2701557", "2701999"])
    test = await _omr_test(db_session, seed_data)
    branch = seed_data["branch_a"].id
    user = seed_data["admin_user"].id
    await test_service.upload_result(db_session, test.id, branch, STREAM_TAG_EXPORT, current_user_id=user)

    summary = {s["test_id"]: s for s in await test_service.portal_summary(db_session, branch)}
    assert summary[test.id] == {"test_id": test.id, "appeared": 3, "absent": 1, "needs_review": 1}

    rl = await test_service.get_ranklist(db_session, test.id, branch)
    await test_service.dismiss_review(
        db_session, test.id, rl["needs_review"][0]["id"], branch, current_user_id=user,
    )
    rl = await test_service.get_ranklist(db_session, test.id, branch)
    assert rl["needs_review"] == []
    summary = {s["test_id"]: s for s in await test_service.portal_summary(db_session, branch)}
    assert summary[test.id]["needs_review"] == 0

    with pytest.raises(HTTPException) as exc:
        await test_service.dismiss_review(db_session, test.id, uuid.uuid4(), branch, current_user_id=user)
    assert exc.value.status_code == 404


async def test_portal_summary_skips_deleted_tests(db_session, seed_data):
    test = await _omr_test(db_session, seed_data)
    branch = seed_data["branch_a"].id
    await test_service.delete_test(db_session, test.id, branch, seed_data["admin_user"].id)
    assert all(s["test_id"] != test.id for s in await test_service.portal_summary(db_session, branch))
