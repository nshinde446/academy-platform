"""Academic performance engine — PURE functions, no DB.

Every figure in the Performance suite (student analytics, compiled rank list,
PTM report, MATRIX leaderboard) is computed here so the four products can never
disagree. Callers load facts once and pass plain dataclasses in.

Spec: docs/academic-performance-suite.md (PRD v1.0 §2 formulas, §4.6 ranking,
§5.6 flags, §6.6 group scoring).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Sequence

# Bump when a rule changes: snapshots record it, so an old PTM PDF or compiled
# list can always be explained by the rules that produced it.
ENGINE_VERSION = "1"

Mode = Literal["A", "B"]
TrendLabel = Literal["rising", "flat", "falling"]

MODE_LABELS: dict[str, str] = {
    "A": "Absent Mode: A (Absent counted as 0)",
    "B": "Absent Mode: B (Excluded, ranked by average %)",
}

_EPS = 1e-9


# ── Facts ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TestMeta:
    id: uuid.UUID
    name: str
    date: date | None
    max_marks: float
    # subject name -> max marks for that section (empty = no subject split)
    subject_max: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    """One student's outcome in one test. ``attended=False`` is AB — never 0."""

    test_id: uuid.UUID
    attended: bool
    marks: float | None = None
    # subject name -> marks (None = absent / no section mark for that subject)
    subject_marks: dict[str, float | None] = field(default_factory=dict)


def pct(marks: float | None, max_marks: float | None) -> float | None:
    """Test % = marks / max x 100. None when either side is missing/zero."""
    if marks is None or not max_marks:
        return None
    return marks / max_marks * 100.0


def _round_half_up(x: float, places: int) -> float:
    # Display rounding people expect (28.75 -> 28.8), not banker's rounding;
    # snap to 9 places first so binary noise (115/400*100 = 28.7499999…) doesn't flip it.
    return float(Decimal(repr(round(x, 9))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def r1(x: float | None) -> float | None:
    return None if x is None else _round_half_up(x, 1)


def r2(x: float | None) -> float | None:
    return None if x is None else _round_half_up(x, 2)


# ── Aggregation (PRD §2.2 standard formulas) ────────────────────────────────


@dataclass
class Aggregate:
    conducted: int          # tests that counted for this student
    attended: int
    total_a: float          # Option A total: sum of marks, AB = 0
    max_all: float          # sum of max of all conducted tests
    total_attended: float   # sum of marks in attended tests
    max_attended: float     # sum of max of attended tests
    pct_a: float | None     # Option A %
    pct_b: float | None     # Option B average %
    normalised: bool        # True when max marks differed -> mean of test %
    latest_pct: float | None  # % in the most recent conducted test (AB -> None)

    def metric(self, mode: Mode) -> float | None:
        return self.pct_a if mode == "A" else self.pct_b

    def total(self, mode: Mode) -> float:
        return self.total_a if mode == "A" else self.total_attended

    def max_applicable(self, mode: Mode) -> float:
        return self.max_all if mode == "A" else self.max_attended

    @property
    def attendance_pct(self) -> float | None:
        return self.attended / self.conducted * 100.0 if self.conducted else None


def _section(test: TestMeta, res: Result, subject: str | None) -> tuple[float, float | None] | None:
    """(max, marks-or-None) for the whole test or one subject section; None when
    the test has no such section (it is skipped, not counted)."""
    if subject is None:
        return test.max_marks, (res.marks if res.attended else None)
    if subject not in test.subject_max:
        return None
    mx = test.subject_max[subject]
    if not res.attended:
        return mx, None
    return mx, res.subject_marks.get(subject)


def aggregate(
    tests: Sequence[TestMeta],
    results: dict[uuid.UUID, Result],
    *,
    subject: str | None = None,
) -> Aggregate:
    """Aggregate one student's results over ``tests`` (only tests the student
    has a result row for are 'conducted' for them).

    With a subject: a student who attended but has no section mark counts as 0
    in Option A and is excluded in Option B (PRD §4.6).

    When the tests' max marks differ, percentages are normalised: each test
    weighs equally (mean of test %). With equal max this is identical to the
    PRD's pooled formula, so the worked example reproduces exactly."""
    rows: list[tuple[TestMeta, float, float | None, bool]] = []
    for t in sorted(tests, key=lambda t: (t.date or date.min, t.name)):
        res = results.get(t.id)
        if res is None:
            continue  # not conducted for this student (joined later, etc.)
        sec = _section(t, res, subject)
        if sec is None:
            continue
        mx, marks = sec
        if not mx:
            continue
        # "attended" for a subject = attended the test AND has a section mark
        rows.append((t, mx, marks, res.attended and marks is not None))

    conducted = len(rows)
    attended_rows = [r for r in rows if r[3]]
    total_a = sum((r[2] or 0.0) for r in rows if r[3]) + 0.0
    max_all = sum(r[1] for r in rows)
    total_att = sum(r[2] for r in attended_rows) + 0.0  # type: ignore[misc]
    max_att = sum(r[1] for r in attended_rows)
    normalised = len({r[1] for r in rows}) > 1

    if normalised:
        pcts_a = [((r[2] or 0.0) / r[1] * 100.0) if r[3] else 0.0 for r in rows]
        pcts_b = [r[2] / r[1] * 100.0 for r in attended_rows]  # type: ignore[operator]
        pct_a = sum(pcts_a) / len(pcts_a) if pcts_a else None
        pct_b = sum(pcts_b) / len(pcts_b) if pcts_b else None
    else:
        pct_a = (total_a / max_all * 100.0) if max_all else None
        pct_b = (total_att / max_att * 100.0) if max_att else None
    if conducted and not attended_rows:
        pct_a = 0.0  # Option A: all AB -> 0%; Option B stays None (N/A)

    latest = rows[-1] if rows else None
    latest_pct = (latest[2] / latest[1] * 100.0) if latest and latest[3] else None  # type: ignore[operator]

    return Aggregate(
        conducted=conducted, attended=len(attended_rows),
        total_a=total_a, max_all=max_all,
        total_attended=total_att, max_attended=max_att,
        pct_a=pct_a, pct_b=pct_b, normalised=normalised, latest_pct=latest_pct,
    )


def series(
    tests: Sequence[TestMeta],
    results: dict[uuid.UUID, Result],
    *,
    subject: str | None = None,
) -> list[tuple[TestMeta, float | None]]:
    """Chronological (test, %) points for conducted tests; None = AB (a gap in
    the line, never a drop to zero)."""
    out: list[tuple[TestMeta, float | None]] = []
    for t in sorted(tests, key=lambda t: (t.date or date.min, t.name)):
        res = results.get(t.id)
        if res is None:
            continue
        sec = _section(t, res, subject)
        if sec is None or not sec[0]:
            continue
        out.append((t, pct(sec[1], sec[0])))
    return out


# ── Ranking (PRD §4.6) ───────────────────────────────────────────────────────


TIE_STEPS = ("metric", "priority_subject", "tests_attended", "latest_test", "shared")


@dataclass
class RankInput:
    student_id: uuid.UUID
    name: str
    agg: Aggregate
    # % in each priority subject, in priority order (None = no data)
    priority_pcts: list[float | None] = field(default_factory=list)


@dataclass
class RankedRow:
    student_id: uuid.UUID
    name: str
    agg: Aggregate
    rank: int | None              # None = unranked
    status: Literal["RANKED", "UNRANKED"]
    reason: str | None            # why unranked
    tie_break: str | None         # which step separated this row from the one above


def _q(x: float | None) -> float:
    """Comparable value: None sorts lowest; float noise rounded away."""
    return float("-inf") if x is None else round(x, 6)


def _key(r: RankInput, mode: Mode) -> tuple:
    return (
        _q(r.agg.metric(mode)),
        tuple(_q(p) for p in r.priority_pcts),
        r.agg.attended,
        _q(r.agg.latest_pct),
    )


def _deciding_step(a: tuple, b: tuple) -> str:
    for idx, name in enumerate(TIE_STEPS[:-1]):
        if a[idx] != b[idx]:
            return name
    return "shared"


def competition_ranks(keys: Sequence[tuple]) -> list[int]:
    """Standard competition ranking (1, 2, 2, 4): rank = 1 + count strictly greater."""
    return [1 + sum(1 for o in keys if o > k) for k in keys]


def rank_students(
    rows: Sequence[RankInput], mode: Mode, *, min_attendance_pct: float = 50.0
) -> list[RankedRow]:
    """Ranked students first (competition ranking with the PRD tie-break chain),
    then unranked students with the reason.

    * 0 attended tests -> always unranked.
    * Option B only: attended / conducted below ``min_attendance_pct`` ->
      unranked (0 disables), so one lucky test cannot top the list."""
    eligible: list[RankInput] = []
    unranked: list[RankedRow] = []
    for r in rows:
        reason = None
        if r.agg.attended == 0:
            reason = "No tests attended"
        elif mode == "B" and min_attendance_pct > 0 and r.agg.conducted:
            att = r.agg.attended / r.agg.conducted * 100.0
            if att + _EPS < min_attendance_pct:
                reason = (
                    f"Attended {r.agg.attended}/{r.agg.conducted} tests "
                    f"({att:.0f}%) — below the {min_attendance_pct:.0f}% minimum"
                )
        if reason:
            unranked.append(RankedRow(r.student_id, r.name, r.agg, None, "UNRANKED", reason, None))
        else:
            eligible.append(r)

    keyed = [(_key(r, mode), r) for r in eligible]
    # Name order first, then a stable sort by key: exact ties stay alphabetical,
    # so output is deterministic.
    keyed.sort(key=lambda kr: kr[1].name.lower())
    keyed.sort(key=lambda kr: kr[0], reverse=True)
    keys = [k for k, _ in keyed]
    ranks = competition_ranks(keys)
    out: list[RankedRow] = []
    for i, ((k, r), rank) in enumerate(zip(keyed, ranks)):
        step = None
        if i > 0 and keys[i - 1][0] == k[0]:
            step = _deciding_step(keys[i - 1], k)
        out.append(RankedRow(r.student_id, r.name, r.agg, rank, "RANKED", None, step))
    unranked.sort(key=lambda u: (-(u.agg.attended), u.name.lower()))
    return out + unranked


# ── Trends & attendance (PRD §3.6, §5.6) ────────────────────────────────────


def slope(values: Sequence[float]) -> float | None:
    """Least-squares slope of values over their index (pp per test)."""
    n = len(values)
    if n < 2:
        return None
    mx = (n - 1) / 2.0
    my = sum(values) / n
    den = sum((i - mx) ** 2 for i in range(n))
    return sum((i - mx) * (v - my) for i, v in enumerate(values)) / den


def trend_label(values: Sequence[float], *, flat_pp: float = 3.0) -> TrendLabel | None:
    """rising / flat / falling from the fitted change across the period; flat
    when it stays within ±flat_pp percentage points. None with < 2 points."""
    s = slope(values)
    if s is None:
        return None
    change = s * (len(values) - 1)
    if abs(change) <= flat_pp + _EPS:
        return "flat"
    return "rising" if change > 0 else "falling"


def fitted_change(values: Sequence[float]) -> float | None:
    s = slope(values)
    return None if s is None else s * (len(values) - 1)


def halves_drop(values: Sequence[float]) -> float | None:
    """Earlier-half average minus latest-half average (positive = dropped).
    Odd counts leave the middle test out so the halves stay equal."""
    n = len(values)
    if n < 2:
        return None
    h = n // 2
    early, late = values[:h], values[n - h:]
    return sum(early) / len(early) - sum(late) / len(late)


def marks_falling(values: Sequence[float], *, falling_pp: float = 5.0, flat_pp: float = 3.0) -> bool:
    """PRD §5.6: falling when the latest half averages more than ``falling_pp``
    below the earlier half, OR the fitted slope is negative beyond the flat band."""
    if len(values) < 2:
        return False
    drop = halves_drop(values) or 0.0
    return drop > falling_pp + _EPS or trend_label(values, flat_pp=flat_pp) == "falling"


def attendance_band(att_pct: float | None, *, high: float = 85.0, medium: float = 70.0) -> str | None:
    if att_pct is None:
        return None
    if att_pct + _EPS >= high:
        return "High"
    if att_pct + _EPS >= medium:
        return "Medium"
    return "Low"


def percentile(value: float, population: Sequence[float]) -> float | None:
    """Batch percentile of ``value`` (mid-rank: below + half of equals)."""
    if not population:
        return None
    below = sum(1 for p in population if p < value - _EPS)
    equal = sum(1 for p in population if abs(p - value) <= _EPS)
    return (below + 0.5 * equal) / len(population) * 100.0


# ── PTM flags (PRD §5.6) ────────────────────────────────────────────────────


@dataclass
class PtmFlag:
    color: Literal["red", "amber", "green", "grey"]
    code: str
    status: Literal["Improving", "Stable", "Declining", "Not enough data"]
    talking_point: str
    why: str  # the rule + numbers that fired it


def ptm_flag(
    pcts: Sequence[float],
    attendance_pct: float | None,
    *,
    attendance_low: float = 75.0,
    falling_pp: float = 5.0,
    flat_pp: float = 3.0,
    weakest_subject: str | None = None,
    attendance_source: str = "test",
) -> PtmFlag:
    n = len(pcts)
    att_txt = "no attendance data" if attendance_pct is None else f"{attendance_source} attendance {attendance_pct:.0f}%"
    if n < 2:
        return PtmFlag(
            "grey", "NOT_ENOUGH_DATA", "Not enough data",
            "Not enough tests yet to see a trend — review the marks together.",
            f"{n} attended test(s); a trend needs at least 2.",
        )
    falling = marks_falling(pcts, falling_pp=falling_pp, flat_pp=flat_pp)
    label = trend_label(pcts, flat_pp=flat_pp)
    status = "Declining" if falling else ("Improving" if label == "rising" else "Stable")
    low = attendance_pct is not None and attendance_pct + _EPS < attendance_low
    change = fitted_change(pcts) or 0.0
    marks_txt = f"marks {change:+.1f} pp over {n} tests"
    if low and falling:
        return PtmFlag("red", "LOW_ATTENDANCE_FALLING", status,
                       "Improve attendance first, marks are expected to improve after that.",
                       f"{att_txt} < {attendance_low:.0f}% and {marks_txt} (falling).")
    if falling:
        weak = f" ({weakest_subject})" if weakest_subject else ""
        return PtmFlag("amber", "FALLING_GOOD_ATTENDANCE", status,
                       f"Attendance is good, so discuss study habits and weak subjects{weak}.",
                       f"{marks_txt} (falling) with {att_txt}.")
    if low:
        return PtmFlag("amber", "LOW_ATTENDANCE_STABLE", status,
                       "Marks are holding, but regular attendance will make them better.",
                       f"{att_txt} < {attendance_low:.0f}%; {marks_txt}.")
    return PtmFlag("green", "ON_TRACK", status, "Keep up the consistency.",
                   f"{att_txt}; {marks_txt}.")


def correlation_sentence(points: Sequence[tuple[bool, float]]) -> str | None:
    """Plain-language attendance-vs-marks sentence from (full-attendance-week?,
    test %) points. Needs ≥ 4 points and both kinds of week; else None."""
    if len(points) < 4:
        return None
    full = [p for ok, p in points if ok]
    gaps = [p for ok, p in points if not ok]
    if not full or not gaps:
        return None
    return (
        f"In weeks with full attendance, average marks were {sum(full) / len(full):.0f}%; "
        f"in weeks with absences, {sum(gaps) / len(gaps):.0f}%."
    )


# ── MATRIX group scoring (PRD §6.6) ─────────────────────────────────────────


@dataclass
class GroupScore:
    score: float            # A: total marks; B: pooled %
    pct_of_max: float | None
    total_marks: float
    max_possible: float
    attended_slots: int
    total_slots: int
    participation_pct: float | None
    eligible: bool
    reason: str | None
    latest_test_score: float | None


def group_score(
    member_aggs: Sequence[Aggregate],
    mode: Mode,
    *,
    participation_min: float = 60.0,
    latest_test_score: float | None = None,
) -> GroupScore:
    """A: group score = sum of member Option A totals; % of max also shown.
    B: pooled % = marks in attended tests / max of those attended tests.
    Participation (B only) = attended member-test slots / all slots."""
    total_a = sum(a.total_a for a in member_aggs)
    max_all = sum(a.max_all for a in member_aggs)
    total_att = sum(a.total_attended for a in member_aggs)
    max_att = sum(a.max_attended for a in member_aggs)
    slots = sum(a.conducted for a in member_aggs)
    att_slots = sum(a.attended for a in member_aggs)
    part = (att_slots / slots * 100.0) if slots else None

    if mode == "A":
        score = total_a
        pct_max = (total_a / max_all * 100.0) if max_all else None
        total = total_a
    else:
        score = (total_att / max_att * 100.0) if max_att else 0.0
        pct_max = (total_att / max_all * 100.0) if max_all else None
        total = total_att

    eligible, reason = True, None
    if att_slots == 0:
        eligible, reason = False, "Nobody in the group attended a test"
    elif mode == "B" and participation_min > 0 and (part or 0.0) + _EPS < participation_min:
        eligible, reason = False, "Below participation minimum"
    return GroupScore(score, pct_max, total, max_all, att_slots, slots, part,
                      eligible, reason, latest_test_score)


def rank_groups(scores: Sequence[GroupScore]) -> list[int | None]:
    """Winner order: score, then % of max, then member attendance, then latest
    test score; still tied -> shared rank (joint winners). Ineligible groups get
    no rank (listed below)."""
    keys = [
        (_q(s.score), _q(s.pct_of_max), _q(s.participation_pct), _q(s.latest_test_score))
        for s in scores
    ]
    elig = [k for k, s in zip(keys, scores) if s.eligible]
    return [
        (1 + sum(1 for o in elig if o > k)) if s.eligible else None
        for k, s in zip(keys, scores)
    ]


def balanced_groups(
    students: Sequence[tuple[uuid.UUID, float | None]], group_size: int
) -> list[list[uuid.UUID]]:
    """Snake-draft students (by prior average %, best first) into
    ceil(n/size) groups so group strength is even. An assist only."""
    n = len(students)
    if n == 0 or group_size <= 0:
        return []
    k = max(1, -(-n // group_size))
    ordered = sorted(students, key=lambda s: _q(s[1]), reverse=True)
    groups: list[list[uuid.UUID]] = [[] for _ in range(k)]
    for i, (sid, _) in enumerate(ordered):
        rnd, pos = divmod(i, k)
        groups[pos if rnd % 2 == 0 else k - 1 - pos].append(sid)
    return groups
