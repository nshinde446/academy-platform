"""Performance engine — pure-function tests.

The core fixture is the PRD §12 worked example (CET B1, November 2026): every
number in the PRD tables must reproduce exactly.
"""

import uuid
from datetime import date

import pytest

from app.modules.analytics.services import performance_engine as pe

T = [uuid.uuid4() for _ in range(4)]
TESTS = [
    pe.TestMeta(T[i], f"Test {i + 1}", date(2026, 11, 3 + 7 * i), 100.0)
    for i in range(4)
]
AB = None
MARKS = {
    "Aarav": [82, 78, 85, 90],
    "Bhavna": [70, AB, 75, 80],
    "Chirag": [60, 55, AB, AB],
    "Diya": [90, 88, 92, 94],
    "Esha": [AB, 65, 70, 72],
    "Farhan": [55, 60, 58, 62],
}
IDS = {n: uuid.uuid4() for n in MARKS}


def _results(name):
    return {
        T[i]: pe.Result(T[i], m is not None, None if m is None else float(m))
        for i, m in enumerate(MARKS[name])
    }


def _agg(name):
    return pe.aggregate(TESTS, _results(name))


def _rank_inputs():
    return [pe.RankInput(IDS[n], n, _agg(n)) for n in MARKS]


# ── aggregation ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name,total_a,pct_a,att_total,att_max,pct_b", [
    ("Diya", 364, 91.0, 364, 400, 91.0),
    ("Aarav", 335, 83.75, 335, 400, 83.75),
    ("Bhavna", 225, 56.25, 225, 300, 75.0),
    ("Esha", 207, 51.75, 207, 300, 69.0),
    ("Farhan", 235, 58.75, 235, 400, 58.75),
    ("Chirag", 115, 28.75, 115, 200, 57.5),
])
def test_prd_compiled_table(name, total_a, pct_a, att_total, att_max, pct_b):
    a = _agg(name)
    assert a.total_a == total_a
    assert a.pct_a == pytest.approx(pct_a)
    assert (a.total_attended, a.max_attended) == (att_total, att_max)
    assert a.pct_b == pytest.approx(pct_b)
    assert a.normalised is False


def test_ab_is_not_zero_in_series():
    pts = pe.series(TESTS, _results("Chirag"))
    assert [p is None for _, p in pts] == [False, False, True, True]
    assert pts[0][1] == pytest.approx(60.0) and pts[1][1] == pytest.approx(55.0)


def test_all_absent_student():
    res = {t: pe.Result(t, False) for t in T}
    a = pe.aggregate(TESTS, res)
    assert a.attended == 0 and a.conducted == 4
    assert a.pct_a == 0.0 and a.pct_b is None


def test_mid_period_joiner_only_counts_own_tests():
    res = {T[2]: pe.Result(T[2], True, 80.0), T[3]: pe.Result(T[3], True, 70.0)}
    a = pe.aggregate(TESTS, res)
    assert a.conducted == 2 and a.pct_a == pytest.approx(75.0)


def test_different_max_is_normalised_to_mean_of_test_pct():
    tests = [pe.TestMeta(T[0], "a", date(2026, 1, 1), 200.0),
             pe.TestMeta(T[1], "b", date(2026, 1, 2), 20.0)]
    res = {T[0]: pe.Result(T[0], True, 100.0), T[1]: pe.Result(T[1], True, 20.0)}
    a = pe.aggregate(tests, res)
    assert a.normalised is True
    assert a.pct_b == pytest.approx(75.0)  # (50% + 100%) / 2, not 120/220


def test_subject_aggregate_rules():
    tests = [pe.TestMeta(T[0], "a", date(2026, 1, 1), 100.0, {"Maths": 50.0, "Physics": 50.0}),
             pe.TestMeta(T[1], "b", date(2026, 1, 2), 50.0, {"Physics": 50.0})]
    res = {
        T[0]: pe.Result(T[0], True, 60.0, {"Maths": 40.0, "Physics": 20.0}),
        T[1]: pe.Result(T[1], True, 30.0, {"Physics": None}),  # attended, no section mark
    }
    maths = pe.aggregate(tests, res, subject="Maths")
    assert maths.conducted == 1 and maths.pct_b == pytest.approx(80.0)
    phy = pe.aggregate(tests, res, subject="Physics")
    assert phy.conducted == 2 and phy.attended == 1
    assert phy.pct_a == pytest.approx(20.0)   # (20 + 0) / 100
    assert phy.pct_b == pytest.approx(40.0)   # excluded in B


# ── ranking ──────────────────────────────────────────────────────────────────


def test_prd_rank_option_b():
    rows = pe.rank_students(_rank_inputs(), "B", min_attendance_pct=50)
    assert [(r.name, r.rank) for r in rows] == [
        ("Diya", 1), ("Aarav", 2), ("Bhavna", 3), ("Esha", 4), ("Farhan", 5), ("Chirag", 6),
    ]
    assert all(r.status == "RANKED" for r in rows)  # Chirag 50% meets the minimum


def test_prd_rank_option_a():
    rows = pe.rank_students(_rank_inputs(), "A")
    assert [r.name for r in rows] == ["Diya", "Aarav", "Farhan", "Bhavna", "Esha", "Chirag"]


def test_min_attendance_unranks_with_reason():
    rows = pe.rank_students(_rank_inputs(), "B", min_attendance_pct=60)
    chirag = next(r for r in rows if r.name == "Chirag")
    assert chirag.status == "UNRANKED" and chirag.rank is None
    assert "2/4" in chirag.reason
    assert rows[-1].name == "Chirag"  # unranked listed below ranked


def test_min_attendance_zero_disables_but_zero_attended_always_unranked():
    inputs = _rank_inputs() + [pe.RankInput(uuid.uuid4(), "Ghost", pe.aggregate(TESTS, {t: pe.Result(t, False) for t in T}))]
    rows = pe.rank_students(inputs, "B", min_attendance_pct=0)
    ghost = next(r for r in rows if r.name == "Ghost")
    assert ghost.status == "UNRANKED" and ghost.reason == "No tests attended"


def _tie_agg(pct_b, attended=4, latest=None):
    return pe.Aggregate(4, attended, 0, 400, 0, 400, pct_b, pct_b, False, latest)


def test_tie_break_chain_and_shared_rank():
    a, b, c, d, e = (uuid.uuid4() for _ in range(5))
    rows = pe.rank_students([
        pe.RankInput(a, "A", _tie_agg(80, latest=70), [90.0]),
        pe.RankInput(b, "B", _tie_agg(80, latest=70), [95.0]),       # wins on priority subject
        pe.RankInput(c, "C", _tie_agg(70, attended=4, latest=50), [60.0]),
        pe.RankInput(d, "D", _tie_agg(70, attended=3, latest=90), [60.0]),  # loses on attended
        pe.RankInput(e, "E", _tie_agg(70, attended=3, latest=90), [60.0]),  # exact tie with D
    ], "B", min_attendance_pct=0)
    assert [(r.name, r.rank, r.tie_break) for r in rows] == [
        ("B", 1, None), ("A", 2, "priority_subject"),
        ("C", 3, None), ("D", 4, "tests_attended"), ("E", 4, "shared"),
    ]


def test_competition_ranks_skip():
    assert pe.competition_ranks([(9,), (8,), (8,), (7,)]) == [1, 2, 2, 4]


# ── trends & flags ──────────────────────────────────────────────────────────


def test_trend_labels():
    assert pe.trend_label([60, 55]) == "falling"
    assert pe.trend_label([65, 70, 72]) == "rising"
    assert pe.trend_label([70, 71, 69, 72]) == "flat"
    assert pe.trend_label([70]) is None


def test_attendance_band_thresholds():
    assert pe.attendance_band(85) == "High"
    assert pe.attendance_band(84.9) == "Medium"
    assert pe.attendance_band(70) == "Medium"
    assert pe.attendance_band(69) == "Low"
    assert pe.attendance_band(None) is None


def test_prd_ptm_flags():
    chirag = pe.ptm_flag([60, 55], 50.0)
    assert chirag.color == "red" and chirag.status == "Declining"
    assert chirag.talking_point.startswith("Improve attendance first")
    esha = pe.ptm_flag([65, 70, 72], 75.0)
    assert esha.color == "green" and esha.talking_point == "Keep up the consistency."
    diya = pe.ptm_flag([90, 88, 92, 94], 100.0)
    assert diya.color == "green"


def test_ptm_amber_and_grey():
    falling = pe.ptm_flag([80, 70, 60], 95.0, weakest_subject="Chemistry")
    assert falling.color == "amber" and "Chemistry" in falling.talking_point
    low_stable = pe.ptm_flag([70, 70, 71], 60.0)
    assert low_stable.color == "amber" and low_stable.code == "LOW_ATTENDANCE_STABLE"
    assert pe.ptm_flag([70], 100.0).color == "grey"


def test_halves_rule_independent_of_slope():
    # Same fitted slope band but the halves dropped by > 5 pp.
    assert pe.marks_falling([80, 80, 72, 74]) is True


def test_correlation_sentence_needs_four_points_and_both_kinds():
    assert pe.correlation_sentence([(True, 70), (False, 50), (True, 74)]) is None
    assert pe.correlation_sentence([(True, 70)] * 4) is None
    s = pe.correlation_sentence([(True, 70), (True, 74), (False, 50), (False, 46)])
    assert s == "In weeks with full attendance, average marks were 72%; in weeks with absences, 48%."


def test_percentile():
    assert pe.percentile(90, [50, 60, 90]) == pytest.approx(5 / 6 * 100)


# ── MATRIX ───────────────────────────────────────────────────────────────────


def test_prd_matrix_scores():
    tt = [_agg("Aarav"), _agg("Chirag"), _agg("Farhan")]
    bb = [_agg("Diya"), _agg("Bhavna"), _agg("Esha")]
    a_tt, a_bb = pe.group_score(tt, "A"), pe.group_score(bb, "A")
    assert (a_tt.score, a_bb.score) == (685, 796)
    b_tt, b_bb = pe.group_score(tt, "B"), pe.group_score(bb, "B")
    assert b_tt.score == pytest.approx(68.5) and b_bb.score == pytest.approx(79.6)
    assert (b_tt.attended_slots, b_tt.total_slots) == (10, 12)
    assert b_tt.participation_pct == pytest.approx(83.33, abs=0.01) and b_tt.eligible
    assert pe.rank_groups([b_tt, b_bb]) == [2, 1]


def test_matrix_participation_and_empty_group():
    weak = [_agg("Chirag"), pe.aggregate(TESTS, {t: pe.Result(t, False) for t in T})]
    s = pe.group_score(weak, "B", participation_min=60)
    assert s.eligible is False and s.reason == "Below participation minimum"
    nobody = pe.group_score([pe.aggregate(TESTS, {t: pe.Result(t, False) for t in T})], "B")
    assert nobody.eligible is False and nobody.score == 0.0
    assert pe.rank_groups([s, nobody]) == [None, None]


def test_balanced_groups_snake_draft():
    studs = [(uuid.uuid4(), float(p)) for p in (90, 80, 70, 60, 50, 40)]
    groups = pe.balanced_groups(studs, 3)
    assert [len(g) for g in groups] == [3, 3]
    by_id = dict(studs)
    sums = [sum(by_id[s] for s in g) for g in groups]
    assert abs(sums[0] - sums[1]) <= 20
