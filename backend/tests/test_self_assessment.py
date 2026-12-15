"""Teacher Star-System self-assessment — SRD §5.2.

Form definition (seeded catalog), draft/submit, one-per-date lock (SA-06),
option validation (SA-02), approver decision round-trip, and admin config.

DOC-20261212 §6: the Final Total Star is automatic — count × stars per item,
Yes = stars once, deductions negative; conduct deductions set by the approver."""

import uuid
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.modules.auth.models.auth_models import User
from app.modules.auth.services.auth_service import hash_password
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher_portal.schemas.portal_schemas import (
    SelfAssessmentItemIn,
    SelfAssessmentWrite,
)
from app.modules.teacher_portal.services import approvals_service as appr
from app.modules.teacher_portal.services import assessment_config_service as cfg
from app.modules.teacher_portal.services import self_assessment_service as sa
from app.modules.teacher_portal.services import workflow_common as wf

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
APPROVER = uuid.UUID("00000000-0000-0000-0000-000000000100")
DAY = date(2026, 11, 16)


async def _teacher(db, emp_code="95000"):
    dept = Department(branch_id=BRANCH, name=f"SA-{emp_code}",
                      id_range_start=95000, id_range_end=95999)
    db.add(dept)
    await db.flush()
    s = Staff(branch_id=BRANCH, emp_code=emp_code, first_name="Kiran", last_name="P",
              department_id=dept.id)
    db.add(s)
    await db.flush()
    u = User(email=f"{emp_code}@t.com", password_hash=hash_password("x"),
             first_name="Kiran", last_name="P", username=emp_code, staff_id=s.id,
             primary_branch_id=BRANCH)
    db.add(u)
    await db.flush()
    return s, u


def _item(form, name_start):
    for c in form["categories"]:
        for it in c["items"]:
            if it["name"].startswith(name_start):
                return it
    raise AssertionError(name_start)


def _pick(form, **values):
    """SelfAssessmentItemIn list from {name prefix: value}."""
    return [SelfAssessmentItemIn(item_master_id=_item(form, k.replace("_", " "))["id"],
                                 selected_value=v) for k, v in values.items()]


@pytest.mark.usefixtures("seed_data")
async def test_form_definition_has_six_categories_with_star_values(db_session, seed_data):
    s, _ = await _teacher(db_session)
    form = await sa.form_definition(db_session, staff_id=s.id)
    names = [c["name"] for c in form["categories"]]
    assert names == ["Classroom Work", "Student & Parent Engagement", "Evaluation System",
                     "General Work", "Discipline Deductions", "General Office Rules"]
    assert not any(c["rated"] for c in form["categories"])  # no manual rating now
    assert _item(form, "Full 1 to 1.5 hour lecture recording")["star_value"] == 2
    assert _item(form, "Responsibility of weekly test")["star_value"] == 5
    assert _item(form, "Misbehaviour")["star_value"] == -2
    assert _item(form, "Misbehaviour")["filled_by"] == "APPROVER"
    assert _item(form, "Late entry for lecture")["filled_by"] == "SYSTEM"
    assert _item(form, "Regular lecture")["filled_by"] == "TEACHER"
    for c in form["categories"]:
        for it in c["items"]:
            assert it["options"]


@pytest.mark.usefixtures("seed_data")
async def test_save_draft_awards_stars_automatically(db_session, seed_data):
    s, _ = await _teacher(db_session, "95001")
    form = await sa.form_definition(db_session, staff_id=s.id)
    items = _pick(form, **{"Regular lecture": "3", "Full 1 to 1": "1",
                           "Responsibility of weekly test": "Yes",
                           "Maintaining academic records": "No"})
    # A teacher can't set a system or approver deduction themselves.
    items.append(SelfAssessmentItemIn(item_master_id=_item(form, "Misbehaviour")["id"],
                                      selected_value="3"))
    out = await sa.save(db_session, staff_id=s.id, user_id=APPROVER, submit=False,
                        data=SelfAssessmentWrite(assess_date=DAY, items=items))
    assert out["status"] == "DRAFT"
    assert out["final_total_star"] == 10.0  # 3×1 + 1×2 + 5
    assert out["star_breakdown"]["earned"] == 10.0
    assert out["star_breakdown"]["deducted"] == 0.0


@pytest.mark.usefixtures("seed_data")
async def test_invalid_option_rejected(db_session, seed_data):
    s, _ = await _teacher(db_session, "95002")
    form = await sa.form_definition(db_session, staff_id=s.id)
    item = form["categories"][0]["items"][0]
    with pytest.raises(HTTPException) as ei:
        await sa.save(db_session, staff_id=s.id, user_id=APPROVER, submit=False,
                      data=SelfAssessmentWrite(
                          assess_date=DAY,
                          items=[SelfAssessmentItemIn(item_master_id=item["id"],
                                                      selected_value="NONSENSE")]))
    assert ei.value.status_code == 400


@pytest.mark.usefixtures("seed_data")
async def test_one_per_date_and_submit_then_locked(db_session, seed_data):
    s, _ = await _teacher(db_session, "95004")
    await sa.save(db_session, staff_id=s.id, user_id=APPROVER, submit=True,
                  data=SelfAssessmentWrite(assess_date=DAY))
    # Second save for the same date, now PENDING → blocked (SA-06 + edit-lock).
    with pytest.raises(HTTPException) as ei:
        await sa.save(db_session, staff_id=s.id, user_id=APPROVER, submit=False,
                      data=SelfAssessmentWrite(assess_date=DAY))
    assert ei.value.status_code == 409


@pytest.mark.usefixtures("seed_data")
async def test_full_round_trip_with_approver(db_session, seed_data):
    s, u = await _teacher(db_session, "95005")
    form = await sa.form_definition(db_session, staff_id=s.id)
    out = await sa.save(
        db_session, staff_id=s.id, user_id=APPROVER, submit=True,
        data=SelfAssessmentWrite(
            assess_date=DAY, miscellaneous_text="Busy day",
            items=_pick(form, **{"Regular lecture": "4", "Paper checking": "2"})))
    assert out["status"] == "PENDING" and out["final_total_star"] == 6.0

    detail = await appr.detail(db_session, branch_id=BRANCH,
                               record_type=wf.RECORD_SELF_ASSESSMENT, record_id=out["id"])
    conduct = {it["name"]: it for it in detail["approver_items"]}
    assert "Mobile misuse" in conduct and "Misbehaviour" in conduct

    with pytest.raises(HTTPException) as ei:  # only approver items, valid options
        await appr.decide(
            db_session, branch_id=BRANCH, record_type=wf.RECORD_SELF_ASSESSMENT,
            record_id=out["id"], approver_user_id=APPROVER, action="APPROVE",
            comment="Nice work this week.",
            deductions={_item(form, "Regular lecture")["id"]: "1"})
    assert ei.value.status_code == 400

    decided = await appr.decide(
        db_session, branch_id=BRANCH, record_type=wf.RECORD_SELF_ASSESSMENT,
        record_id=out["id"], approver_user_id=APPROVER, action="APPROVE",
        comment="Nice work this week.",
        deductions={conduct["Mobile misuse"]["id"]: "1"})
    assert decided["status"] == "APPROVED"
    assert decided["final_total_star"] == 5.0  # 6 earned − 1 mobile misuse
    # Teacher sees it reflected.
    back = await sa.get_for_date(db_session, staff_id=s.id, on=DAY)
    assert back["status"] == "APPROVED"
    assert back["latest_approver_comment"] == "Nice work this week."


@pytest.mark.usefixtures("seed_data")
async def test_admin_config_add_and_toggle_item(db_session, seed_data):
    s, _ = await _teacher(db_session, "95006")
    cat = (await sa.form_definition(db_session, staff_id=s.id))["categories"][0]
    added = await cfg.add_item(
        db_session, branch_id=BRANCH, user_id=APPROVER, category_id=cat["id"],
        item_name="Extra Duty", input_type="STATUS", options=["Not Done", "Done"])
    cat_now = next(c for c in (await cfg.catalog(db_session, branch_id=BRANCH))["categories"]
                   if c["id"] == cat["id"])
    assert any(it["name"] == "Extra Duty" for it in cat_now["items"])
    await cfg.update_item(db_session, branch_id=BRANCH, user_id=APPROVER,
                          item_id=added["id"], active=False)
    form = await sa.form_definition(db_session, staff_id=s.id)
    cat_form = next(c for c in form["categories"] if c["id"] == cat["id"])
    assert all(it["name"] != "Extra Duty" for it in cat_form["items"])  # inactive hidden
