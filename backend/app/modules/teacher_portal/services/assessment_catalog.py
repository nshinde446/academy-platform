"""Teacher Star-System catalog + automatic award rules (SRD 5.2.1, updated by
Feature Spec DOC-20261212 §6) and idempotent per-branch seeding.

Every item carries ``star_value`` — the stars it is worth per unit:

- a count item scores ``count × star_value`` (3 regular lectures → +3),
- a Yes/No item scores ``star_value`` once when "Yes",
- deductions carry a negative value (Misbehaviour −2).

The Final Total Star is the sum over all items (earned + deductions), computed
on the server; teachers no longer rate categories by hand.

Deductions come from two places:

- **detected by the system** (``auto_key``) from attendance, leave and the
  timetable — late entry for a lecture, off lecture, short lecture, no punch,
  informed / uninformed leave (see ``star_rules``). The teacher can't edit them;
  they are recomputed on save and again when the approver decides.
- **set by the approver** (``auto_key = APPROVER``) — break / mobile misuse,
  improper dress, misbehaviour: conduct the teacher can't fairly self-report.

``ensure_seeded`` adds what is missing and upgrades a pre-DOC-20261212 catalog
in place (renames, new types, star values) the first time it runs, keeping item
ids so saved forms still read. Items an admin has already configured (a
non-null ``star_value``) are never overwritten.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.teacher_portal.models.workflow_models import (
    AssessmentCategory,
    AssessmentItemMaster,
)

# Option sets.
COUNT_OPTIONS = ["0", "1", "2", "3", "4", "5", "6", "7", "8+"]
STATUS_OPTIONS = ["Not Applicable", "Not Done", "Partially Done", "Done"]
YESNO_OPTIONS = ["No", "Yes"]
DEDUCTION_YESNO = ["No", "Yes"]
DEDUCTION_COUNT = ["0", "1", "2", "3", "4", "5"]

_OPTIONS_FOR = {
    "COUNT": COUNT_OPTIONS,
    "STATUS": STATUS_OPTIONS,
    "YESNO": YESNO_OPTIONS,
    "DEDUCTION_YESNO": DEDUCTION_YESNO,
    "DEDUCTION_COUNT": DEDUCTION_COUNT,
}

# auto_key values: detected by the system, or set by the approver.
AUTO_INFORMED_LEAVE = "INFORMED_LEAVE"
AUTO_UNINFORMED_LEAVE = "UNINFORMED_LEAVE"
AUTO_LATE_ENTRY = "LATE_ENTRY"
AUTO_OFF_LECTURE = "OFF_LECTURE"
AUTO_SHORT_LECTURE = "SHORT_LECTURE"
AUTO_NO_PUNCH = "NO_PUNCH"
SYSTEM_KEYS = (AUTO_INFORMED_LEAVE, AUTO_UNINFORMED_LEAVE, AUTO_LATE_ENTRY,
               AUTO_OFF_LECTURE, AUTO_SHORT_LECTURE, AUTO_NO_PUNCH)
APPROVER = "APPROVER"


@dataclass(frozen=True)
class ItemSpec:
    name: str
    type_key: str
    stars: float
    auto_key: str | None = None
    aliases: tuple[str, ...] = ()  # names it had in the first (SRD) catalog


# (category, is_deduction, items) — DOC-20261212 §6.1–§6.6.
DEFAULT_CATALOG: list[tuple[str, bool, list[ItemSpec]]] = [
    ("Classroom Work", False, [
        ItemSpec("Regular lecture (1.25 to 1.5 hours)", "COUNT", 1,
                 aliases=("Lectures Conducted",)),
        ItemSpec("Notebook test and checking", "COUNT", 1,
                 aliases=("Notebook/Test Checking",)),
        ItemSpec("Doubt session / solving doubts", "COUNT", 1, aliases=("Doubt Solving",)),
        ItemSpec("Full 1 to 1.5 hour lecture recording (effective teaching)", "COUNT", 2,
                 aliases=("Lecture Recording",)),
    ]),
    ("Student & Parent Engagement", False, [
        ItemSpec("Student viva of 1.5 hours (5 students per 45 minutes)", "COUNT", 1,
                 aliases=("Student Viva",)),
        ItemSpec("Student counselling (discussing marks and guidance)", "COUNT", 1,
                 aliases=("Student Counselling",)),
        ItemSpec("Parent counselling (one to one)", "COUNT", 1,
                 aliases=("Parent Counselling",)),
        ItemSpec("Parent meet (batch of 30 parents for 45 minutes)", "COUNT", 1,
                 aliases=("Parent Meeting",)),
    ]),
    ("Evaluation System", False, [
        ItemSpec("Preparing test paper (5 weekly)", "COUNT", 1,
                 aliases=("Test Paper Preparation",)),
        ItemSpec("Maintaining academic records", "YESNO", 1,
                 aliases=("Academic Records Update",)),
        ItemSpec("Monthly analysis of performance", "YESNO", 1, aliases=("Monthly Analysis",)),
        ItemSpec("Responsibility of weekly test", "YESNO", 5,
                 aliases=("Weekly Test Responsibility",)),
    ]),
    ("General Work", False, [
        ItemSpec("Paper checking", "COUNT", 1, aliases=("Paper Checking",)),
        ItemSpec("School relations", "COUNT", 1, aliases=("School Relations",)),
        ItemSpec("Agam entries", "COUNT", 1, aliases=("Agam Entries",)),
        ItemSpec("Lecture replacement", "COUNT", 1, aliases=("Lecture Replacement",)),
    ]),
    ("Discipline Deductions", True, [
        ItemSpec("Informed leave (informed before 9:00 PM on the previous day)",
                 "DEDUCTION_YESNO", -1, AUTO_INFORMED_LEAVE, aliases=("Informed Leave",)),
        ItemSpec("Uninformed leave (considered as 1.5 day leave)", "DEDUCTION_YESNO", -2,
                 AUTO_UNINFORMED_LEAVE, aliases=("Uninformed Leave",)),
        ItemSpec("Late entry for lecture", "DEDUCTION_COUNT", -1, AUTO_LATE_ENTRY,
                 aliases=("Late Entry",)),
        ItemSpec("Off lecture", "DEDUCTION_COUNT", -1, AUTO_OFF_LECTURE,
                 aliases=("Off Lecture",)),
        ItemSpec("Short lecture (ending before time)", "DEDUCTION_COUNT", -1,
                 AUTO_SHORT_LECTURE),
    ]),
    ("General Office Rules", True, [
        ItemSpec("No punch in / punch out", "DEDUCTION_YESNO", -1, AUTO_NO_PUNCH),
        # item_name is String(80): keep every name within it.
        ItemSpec("Break misuse (allowed: 1 lunch 30 min + 2 tea breaks 20 min)",
                 "DEDUCTION_COUNT", -1, APPROVER),
        ItemSpec("Mobile misuse", "DEDUCTION_COUNT", -1, APPROVER),
        ItemSpec("Improper dress", "DEDUCTION_YESNO", -1, APPROVER),
        ItemSpec("Misbehaviour", "DEDUCTION_COUNT", -2, APPROVER),
    ]),
]

# First-catalog items with no place in DOC-20261212 — switched off on upgrade.
RETIRED_ITEMS = ("Supervision", "Planned Leave", "Half Day")


def _stored_input_type(key: str) -> str:
    return "DEDUCTION" if key.startswith("DEDUCTION") else key


def _apply(it: AssessmentItemMaster, spec: ItemSpec, order: int) -> None:
    it.item_name = spec.name
    it.input_type = _stored_input_type(spec.type_key)
    it.options = list(_OPTIONS_FOR[spec.type_key])
    it.star_value = spec.stars
    it.auto_key = spec.auto_key
    it.sort_order = order
    it.active = True


async def ensure_seeded(session: AsyncSession, *, branch_id: uuid.UUID) -> None:
    """Seed / upgrade the default catalog for ``branch_id``. Idempotent."""
    existing_cats = {
        c.name: c
        for c in (await session.execute(
            select(AssessmentCategory).where(
                AssessmentCategory.branch_id == branch_id,
                AssessmentCategory.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }

    for cat_order, (cat_name, is_ded, items) in enumerate(DEFAULT_CATALOG):
        cat = existing_cats.get(cat_name)
        if cat is None:
            cat = AssessmentCategory(
                branch_id=branch_id, name=cat_name, sort_order=cat_order,
                is_deduction=is_ded, active=True,
            )
            session.add(cat)
            await session.flush()
            existing_cats[cat_name] = cat

        by_name = {
            i.item_name: i
            for i in (await session.execute(
                select(AssessmentItemMaster).where(
                    AssessmentItemMaster.category_id == cat.id,
                    AssessmentItemMaster.is_deleted == False,  # noqa: E712
                )
            )).scalars().all()
        }
        for item_order, spec in enumerate(items):
            it = by_name.get(spec.name) or next(
                (by_name[a] for a in spec.aliases if a in by_name), None)
            if it is None:
                it = AssessmentItemMaster(branch_id=branch_id, category_id=cat.id)
                _apply(it, spec, item_order)
                session.add(it)
            elif it.star_value is None:
                _apply(it, spec, item_order)  # upgrade a first-catalog item in place
        for name in RETIRED_ITEMS:
            old = by_name.get(name)
            if old is not None and old.star_value is None and old.active:
                old.active = False
    await session.flush()
