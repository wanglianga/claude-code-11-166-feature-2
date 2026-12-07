"""Pure engine tests for the two retake policies and the exact GPA math.

The headline requirement: the SAME A=3-credit history (first 80, then 70)
must adopt 80 under highest_valid and 70 under latest_valid — two different
student samples (and here direct engine calls) prove both policies are real
implementations, not a menu choice.
"""
from __future__ import annotations

import pytest

from app.services.gpa import (
    AttemptView,
    POLICY_HIGHEST,
    POLICY_LATEST,
    STATE_IN_PROGRESS,
    STATE_UNKNOWN,
    STATE_WITHDRAWN,
    compute_snapshot,
    grade_point,
    gpa_display,
)


def av(**kw) -> AttemptView:
    base = dict(id=kw.pop("id", 1), student_id=1, course_code="A", course_name="样例A",
                credits=3, term="2025-1", term_order=1, attempt_no=1, score=60)
    base.update(kw)
    return AttemptView(**base)


# --------------------------------------------------------------------------- #
# Grade bands & rounding
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("score,gp", [
    (100, 4), (90, 4), (89, 3), (80, 3), (79, 2), (70, 2), (69, 1), (60, 1), (59, 0), (0, 0),
])
def test_grade_point_bands_inclusive(score, gp):
    assert grade_point(score) == gp


def test_grade_point_rejects_out_of_range():
    with pytest.raises(ValueError):
        grade_point(101)
    with pytest.raises(ValueError):
        grade_point(-1)


def test_round_half_up_two_decimals_not_banker():
    # 1/8 = 0.125 -> 0.13 under 四舍五入 (Python f"{0.125:.2f}" would give 0.12)
    assert gpa_display(1, 8) == "0.13"
    assert gpa_display(13, 5) == "2.60"
    assert gpa_display(7, 5) == "1.40"
    assert gpa_display(9, 5) == "1.80"
    assert gpa_display(14, 5) == "2.80"
    assert gpa_display(2, 3) == "0.67"  # 0.666... -> 0.67


def test_zero_denominator_is_no_gpa_not_zero():
    assert gpa_display(0, 0) is None
    snap = compute_snapshot([av(score=None, attendance_state=STATE_WITHDRAWN)], POLICY_HIGHEST)
    assert snap.counted_credits == 0
    assert snap.gpa_text is None
    payload = snap.to_payload()
    assert payload["totals"]["has_gpa"] is False


# --------------------------------------------------------------------------- #
# The required dual-policy sample: A=3cr first 80 then 70
# --------------------------------------------------------------------------- #
def _a_80_then_70() -> list[AttemptView]:
    return [
        av(id=1, score=80, term="2025-1", term_order=1, attempt_no=1, recorded_day=0),
        av(id=2, score=70, term="2025-2", term_order=2, attempt_no=2, recorded_day=1),
    ]


def test_highest_policy_adopts_the_80():
    snap = compute_snapshot(_a_80_then_70(), POLICY_HIGHEST)
    assert len(snap.lines) == 1
    line = snap.lines[0]
    assert line.score == 80 and line.attempt_id == 1
    assert line.grade_point == 3 and line.points == 9
    assert snap.points_num == 9 and snap.points_den == 3
    assert snap.gpa_text == "3.00"


def test_latest_policy_adopts_the_70():
    snap = compute_snapshot(_a_80_then_70(), POLICY_LATEST)
    line = snap.lines[0]
    assert line.score == 70 and line.attempt_id == 2
    assert line.grade_point == 2 and line.points == 6
    assert snap.gpa_text == "2.00"


def test_highest_tie_prefers_later_valid_attempt():
    rows = [
        av(id=1, score=80, term="2025-1", term_order=1, attempt_no=1),
        av(id=2, score=80, term="2025-2", term_order=2, attempt_no=2),
    ]
    snap = compute_snapshot(rows, POLICY_HIGHEST)
    assert snap.lines[0].attempt_id == 2  # same max score -> later term/seq


def test_latest_orders_by_term_and_seq_not_backfill_day():
    # The early-term row was back-filled much later (recorded_day=20) but the
    # later-term row was entered on day 2. Latest must still take the later
    # term row (85), never the newest-recorded early row (60).
    rows = [
        av(id=1, score=60, term="2024-1", term_order=1, attempt_no=1, recorded_day=20),
        av(id=2, score=85, term="2024-2", term_order=2, attempt_no=1, recorded_day=2),
    ]
    snap = compute_snapshot(rows, POLICY_LATEST)
    assert snap.lines[0].score == 85 and snap.lines[0].attempt_id == 2

    # Same term, two attempt sequences: higher attempt_no is the later sitting.
    rows2 = [
        av(id=3, score=90, term="2025-1", term_order=3, attempt_no=1, recorded_day=5),
        av(id=4, score=70, term="2025-1", term_order=3, attempt_no=2, recorded_day=6),
    ]
    snap2 = compute_snapshot(rows2, POLICY_LATEST)
    assert snap2.lines[0].attempt_id == 4 and snap2.lines[0].score == 70


# --------------------------------------------------------------------------- #
# Inclusion rules
# --------------------------------------------------------------------------- #
def test_failed_adopted_still_counts_denominator_but_not_earned():
    rows = [
        av(id=1, course_code="A", credits=3, score=50),   # gp0
        av(id=2, course_code="B", credits=2, score=70),  # gp2
    ]
    # different course codes -> build via two groups is automatic
    rows[1].course_code = "B"
    snap = compute_snapshot(rows, POLICY_HIGHEST)
    assert snap.counted_credits == 5
    assert snap.points_num == 4          # 3*0 + 2*2
    assert snap.earned_credits == 2      # only B earned
    assert snap.gpa_text == "0.80"


def test_withdrawn_excluded_from_denominator():
    rows = [
        av(id=1, course_code="W", credits=2, score=None, attendance_state=STATE_WITHDRAWN),
        av(id=2, course_code="O", credits=3, score=80),
    ]
    snap = compute_snapshot(rows, POLICY_HIGHEST)
    assert snap.counted_credits == 3
    assert snap.earned_credits == 3
    assert snap.points_num == 9
    assert snap.gpa_text == "3.00"
    assert any(e.course_code == "W" and "退课" in e.reason for e in snap.excluded)


def test_in_progress_and_unknown_are_not_zero():
    rows = [
        av(id=1, course_code="P", credits=3, score=None, attendance_state=STATE_IN_PROGRESS),
        av(id=2, course_code="U", credits=2, score=None, attendance_state=STATE_UNKNOWN),
        av(id=3, course_code="O", credits=1, score=90),
    ]
    snap = compute_snapshot(rows, POLICY_HIGHEST)
    assert snap.counted_credits == 1
    assert snap.gpa_text == "4.00"
    excluded_codes = {e.course_code for e in snap.excluded}
    assert {"P", "U"} <= excluded_codes


# --------------------------------------------------------------------------- #
# Revocation fallback under the same policy
# --------------------------------------------------------------------------- #
def test_revoking_adopted_a80_falls_back_to_a60_restoring_1_40():
    # A: first 60 (legal previous), then 80 adopted by highest. B: 70.
    rows = [
        av(id=1, course_code="A", credits=3, score=60, term_order=1, attempt_no=1),
        av(id=2, course_code="A", credits=3, score=80, term_order=2, attempt_no=2),
        av(id=3, course_code="B", credits=2, score=70, term_order=1, attempt_no=1),
    ]
    before = compute_snapshot(rows, POLICY_HIGHEST)
    assert before.gpa_text == "2.60"  # (3*3 + 2*2)/5 = 13/5

    # The adopted A80 attempt is revoked (lifecycle='revoked'); the engine
    # must reuse the legal previous A60 under the SAME policy.
    rows[1].lifecycle = "revoked"
    after = compute_snapshot(rows, POLICY_HIGHEST)
    assert after.counted_credits == 5          # not B-only denominator 2
    assert after.points_num == 7              # 3*1 + 2*2
    assert after.gpa_text == "1.40"
    adopted_a = next(l for l in after.lines if l.course_code == "A")
    assert adopted_a.attempt_id == 1 and adopted_a.score == 60
    # The wrong "only B" result would be 2.00 on denominator 2 — explicitly
    # ruled out by the denominator assertion above.
