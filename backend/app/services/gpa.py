"""Course-attempt selection and GPA engine.

Two retake policies are implemented side by side and BOTH are real, tested
behaviours — the platform never turns the policy into a cosmetic menu:

* ``highest_valid`` (方案批准的最高有效成绩): among the student's active
  graded attempts for one course the highest score is adopted. On a tie the
  LATER valid attempt wins, ordered by actual term order then attempt
  sequence.
* ``latest_valid`` (方案批准的最近有效成绩): the attempt with the greatest
  ``(term_order, attempt_no)`` is adopted — the actual enrolment term and
  the attempt sequence within that course. The system-entry / backfill day
  (``recorded_day``) and ``created_at`` are deliberately NOT ordering keys:
  a late transcription of an early term must not jump ahead of a later term.

Grade points (integer scores 0..100, inclusive lower bounds)::

    score >= 90 -> 4   score >= 80 -> 3
    score >= 70 -> 2   score >= 60 -> 1
    otherwise   -> 0

GPA is ``sum(credits * grade_point_of_adopted_attempt) / sum(credits)`` over
the adopted course instances. The numerator/denominator are kept as exact
integers/Fractions internally; the displayed value is rounded to two decimals
with non-negative round-half-up (Chinese 四舍五入, not banker's rounding).
A zero denominator yields ``None`` display = "无可计GPA", never 0.

Inclusion rules (do NOT assume zero for missing facts):
* a graded attempt (score 0..100) is selectable; a failed adopted attempt
  still sits in the GPA denominator with grade point 0 but earns no credits;
* an approved withdrawal (``attendance_state='withdrawn'``) is excluded from
  the denominator entirely;
* in-progress / unknown attempts are excluded entirely (no冒零分).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from typing import Any, Iterable

POLICY_HIGHEST = "highest_valid"
POLICY_LATEST = "latest_valid"

POLICIES: dict[str, dict[str, str]] = {
    POLICY_HIGHEST: {
        "code": POLICY_HIGHEST,
        "label": "最高有效成绩",
        "short": "最高",
        "rule": "同一课号多次有效修读，取分数最高的有效尝试；同分取实际学期/尝试序较晚者。",
    },
    POLICY_LATEST: {
        "code": POLICY_LATEST,
        "label": "最近有效成绩",
        "short": "最近",
        "rule": "按实际修读学期与尝试序取最近一次有效尝试；不按补录/录入时间排序。",
    },
}

GRADE_SCALE: list[dict[str, int]] = [
    {"min_score": 90, "grade_point": 4},
    {"min_score": 80, "grade_point": 3},
    {"min_score": 70, "grade_point": 2},
    {"min_score": 60, "grade_point": 1},
    {"min_score": 0, "grade_point": 0},
]

STATE_GRADED = "graded"
STATE_WITHDRAWN = "withdrawn"
STATE_IN_PROGRESS = "in_progress"
STATE_UNKNOWN = "unknown"

LIFECYCLE_ACTIVE = "active"
LIFECYCLE_SUPERSEDED = "superseded"
LIFECYCLE_REVOKED = "revoked"


def grade_point(score: int | None) -> int | None:
    """Integer grade point for an integer 0..100 score; None when no score."""
    if score is None:
        return None
    if score < 0 or score > 100:
        raise ValueError(f"成绩必须是 0..100 的整数，收到 {score!r}")
    for band in GRADE_SCALE:
        if score >= band["min_score"]:
            return band["grade_point"]
    return 0  # pragma: no cover - the last band covers 0


def gpa_display(points_num: int, counted_credits: int) -> str | None:
    """Two-decimal non-negative round-half-up text; None on zero denominator."""
    if counted_credits <= 0:
        return None
    q = (Decimal(points_num) / Decimal(counted_credits)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return f"{q:.2f}"


def exact_gpa_text(points_num: int, counted_credits: int) -> str | None:
    if counted_credits <= 0:
        return None
    f = Fraction(points_num, counted_credits)
    return f"{f.numerator}/{f.denominator}"


@dataclass
class AttemptView:
    """Policy-engine view of one attempt (ORM row or a virtual projection)."""

    id: int | None
    student_id: int
    course_code: str
    course_name: str
    credits: int
    term: str
    term_order: int
    attempt_no: int
    score: int | None = None
    attendance_state: str = STATE_GRADED
    lifecycle: str = LIFECYCLE_ACTIVE
    recorded_day: int = 0
    exam_session: str | None = None
    source: str = "seed"
    correction_item_id: int | None = None
    correction_of_id: int | None = None
    is_virtual: bool = False
    note: str | None = None

    @property
    def order_key(self) -> tuple[int, int]:
        return (self.term_order, self.attempt_no)


@dataclass
class AdoptedLine:
    course_code: str
    course_name: str
    credits: int
    attempt_id: int | None
    term: str
    term_order: int
    attempt_no: int
    score: int
    grade_point: int
    points: int
    earned: bool
    basis: str
    exam_session: str | None = None
    is_virtual: bool = False
    correction_item_id: int | None = None


@dataclass
class ExcludedAttempt:
    course_code: str
    course_name: str
    credits: int
    attempt_id: int | None
    term: str
    attempt_no: int
    score: int | None
    attendance_state: str
    lifecycle: str
    reason: str
    is_virtual: bool = False


@dataclass
class TranscriptSnapshot:
    student_id: int
    policy: str
    lines: list[AdoptedLine] = field(default_factory=list)
    excluded: list[ExcludedAttempt] = field(default_factory=list)
    counted_credits: int = 0
    earned_credits: int = 0
    points_num: int = 0
    points_den: int = 0

    @property
    def gpa_text(self) -> str | None:
        return gpa_display(self.points_num, self.points_den)

    @property
    def gpa_exact(self) -> str | None:
        return exact_gpa_text(self.points_num, self.points_den)

    def to_payload(self) -> dict[str, Any]:
        return {
            "student_id": self.student_id,
            "policy": self.policy,
            "policy_label": POLICIES[self.policy]["label"],
            "lines": [
                {
                    "course_code": l.course_code,
                    "course_name": l.course_name,
                    "credits": l.credits,
                    "attempt_id": l.attempt_id,
                    "term": l.term,
                    "term_order": l.term_order,
                    "attempt_no": l.attempt_no,
                    "score": l.score,
                    "grade_point": l.grade_point,
                    "points": l.points,
                    "earned": l.earned,
                    "basis": l.basis,
                    "exam_session": l.exam_session,
                    "is_virtual": l.is_virtual,
                    "correction_item_id": l.correction_item_id,
                }
                for l in self.lines
            ],
            "excluded": [
                {
                    "course_code": e.course_code,
                    "course_name": e.course_name,
                    "credits": e.credits,
                    "attempt_id": e.attempt_id,
                    "term": e.term,
                    "attempt_no": e.attempt_no,
                    "score": e.score,
                    "attendance_state": e.attendance_state,
                    "lifecycle": e.lifecycle,
                    "reason": e.reason,
                }
                for e in self.excluded
            ],
            "totals": {
                "counted_credits": self.counted_credits,
                "earned_credits": self.earned_credits,
                "points_num": self.points_num,
                "points_den": self.points_den,
                "gpa_exact": self.gpa_exact,
                "gpa_display": self.gpa_text,
                "has_gpa": self.counted_credits > 0,
            },
        }


def _selection_basis(policy: str, adopted: AttemptView, candidates: list[AttemptView]) -> str:
    if policy == POLICY_HIGHEST:
        others = [c for c in candidates if c.id != adopted.id]
        if not others:
            return "唯一有效 graded 尝试，按最高有效成绩采用"
        max_score = max(c.score for c in candidates)
        if adopted.score == max_score and sum(1 for c in candidates if c.score == max_score) > 1:
            return f"最高分 {adopted.score} 同分，取实际学期/尝试序较晚者（{adopted.term} 第{adopted.attempt_no}序）"
        return f"最高有效成绩 {adopted.score}（候选 {len(candidates)} 次）"
    others = [c for c in candidates if c.id != adopted.id]
    if not others:
        return "唯一有效 graded 尝试，按最近有效成绩采用"
    return f"按实际修读学期 {adopted.term} 与尝试序 {adopted.attempt_no} 取最近（不按补录时间）"


def select_adopted_for_course(
    attempts: Iterable[AttemptView], policy: str
) -> tuple[AttemptView | None, list[AttemptView]]:
    """Return (adopted attempt, all selectable graded candidates).

    ``attempts`` should be the active rows/views for one course; rows that are
    superseded/revoked or non-graded states are filtered by the caller via
    :func:`group_and_compute` (which also builds exclusion explanations).
    """
    if policy not in POLICIES:
        raise ValueError(f"未知重修政策：{policy}")
    graded = [
        a
        for a in attempts
        if a.lifecycle == LIFECYCLE_ACTIVE
        and a.attendance_state == STATE_GRADED
        and a.score is not None
    ]
    if not graded:
        return None, graded
    if policy == POLICY_HIGHEST:
        adopted = max(graded, key=lambda a: (a.score, a.order_key))
    else:
        adopted = max(graded, key=lambda a: a.order_key)
    return adopted, graded


def _exclusion_reason(a: AttemptView) -> str:
    if a.lifecycle == LIFECYCLE_SUPERSEDED:
        return "原尝试已被正式核准的更正替代，原件保留备查"
    if a.lifecycle == LIFECYCLE_REVOKED:
        return "该采用尝试已被正式撤销，按同一政策回用合法上一尝试"
    if a.attendance_state == STATE_WITHDRAWN:
        return "经批准退课：不计入 GPA 分母，也不计已获学分"
    if a.attendance_state == STATE_IN_PROGRESS:
        return "在修：尚无最终成绩，不冒零分、不计分母"
    if a.attendance_state == STATE_UNKNOWN:
        return "成绩未知：不冒零分、不计分母"
    if a.score is None:
        return "无分数事实，不计入"
    return "未被政策采用"


def compute_snapshot(attempts: Iterable[AttemptView], policy: str) -> TranscriptSnapshot:
    """Compute the full transcript snapshot for one student under ``policy``.

    Input may mix courses and students; callers filter to one student.
    """
    if policy not in POLICIES:
        raise ValueError(f"未知重修政策：{policy}")
    rows = list(attempts)
    student_ids = {a.student_id for a in rows}
    student_id = next(iter(student_ids), 0)
    snap = TranscriptSnapshot(student_id=student_id, policy=policy)

    by_course: dict[str, list[AttemptView]] = {}
    for a in rows:
        by_course.setdefault(a.course_code, []).append(a)

    for code in sorted(by_course):
        course_rows = by_course[code]
        adopted, candidates = select_adopted_for_course(course_rows, policy)
        candidate_ids = {id(c) for c in candidates}
        for a in sorted(course_rows, key=lambda x: (x.term_order, x.attempt_no, x.id or 0)):
            if adopted is not None and a is adopted:
                continue
            # Anything not the adopted graded candidate is explained.
            if a in candidates:
                reason = (
                    f"未采用：{'分数较低' if policy == POLICY_HIGHEST else '实际学期/尝试序较早'}"
                    f"（本政策采用 {adopted.score if adopted else '?'} 分）"
                )
            else:
                reason = _exclusion_reason(a)
            snap.excluded.append(
                ExcludedAttempt(
                    course_code=a.course_code,
                    course_name=a.course_name,
                    credits=a.credits,
                    attempt_id=a.id,
                    term=a.term,
                    attempt_no=a.attempt_no,
                    score=a.score,
                    attendance_state=a.attendance_state,
                    lifecycle=a.lifecycle,
                    reason=reason,
                    is_virtual=a.is_virtual,
                )
            )
        if adopted is None:
            continue
        gp = grade_point(adopted.score)  # type: ignore[arg-type]
        assert gp is not None
        points = adopted.credits * gp
        earned = adopted.score >= 60  # type: ignore[operator]
        snap.lines.append(
            AdoptedLine(
                course_code=code,
                course_name=adopted.course_name,
                credits=adopted.credits,
                attempt_id=adopted.id,
                term=adopted.term,
                term_order=adopted.term_order,
                attempt_no=adopted.attempt_no,
                score=adopted.score,  # type: ignore[arg-type]
                grade_point=gp,
                points=points,
                earned=earned,
                basis=_selection_basis(policy, adopted, candidates),
                exam_session=adopted.exam_session,
                is_virtual=adopted.is_virtual,
                correction_item_id=adopted.correction_item_id,
            )
        )
        snap.counted_credits += adopted.credits
        snap.points_num += points
        snap.points_den += adopted.credits
        if earned:
            snap.earned_credits += adopted.credits

    snap.lines.sort(key=lambda l: (l.term_order, l.course_code))
    return snap


def compute_gpa_summary(attempts: Iterable[AttemptView], policy: str) -> dict[str, Any]:
    """Convenience wrapper returning the totals block plus adopted codes."""
    snap = compute_snapshot(attempts, policy)
    payload = snap.to_payload()
    return {
        "policy": policy,
        "policy_label": POLICIES[policy]["label"],
        "totals": payload["totals"],
        "adopted": [
            {
                "course_code": l.course_code,
                "attempt_id": l.attempt_id,
                "score": l.score,
                "grade_point": l.grade_point,
                "credits": l.credits,
                "points": l.points,
                "earned": l.earned,
                "term": l.term,
                "attempt_no": l.attempt_no,
            }
            for l in snap.lines
        ],
    }
