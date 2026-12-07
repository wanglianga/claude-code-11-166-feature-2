"""ORM models for the degree audit application.

Domain rules encoded here:
- Courses have a stable code; same name with different code is a different course.
- Credits are integer *half-credits* (half_credits column); 1 credit = 2 half credits.
- Grade facts are one of passed / failed / in_progress / unknown.
- The chosen cross-requirement recognition protocol is the *candidate route*:
  requirement reviewers grant CONDITIONAL approvals on explicit course sets;
  the registrar formalises one whole allocation at a time, at which point every
  course receives an exclusive formal usage for exactly one requirement.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Identity / org
# --------------------------------------------------------------------------- #
class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)


class User(Base):
    """Local account. Roles: student / counselor / college_admin /
    requirement_reviewer / registrar."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(120))  # local demo accounts, plaintext by design
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    # For reviewers: which requirement tree node they are responsible for
    reviewer_node_id: Mapped[int | None] = mapped_column(ForeignKey("requirement_nodes.id"))
    # For students: which program version applies
    program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id"))

    department: Mapped[Department | None] = relationship()


# --------------------------------------------------------------------------- #
# Catalog / programs / requirement tree
# --------------------------------------------------------------------------- #
class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    half_credits: Mapped[int] = mapped_column(Integer)  # integer half-credits
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    # 课程负责人（course_owner 岗位）：对具体成绩事实提供材料，不做核准
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class Program(Base):
    """A training program version maintained by the college."""

    __tablename__ = "programs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(40))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    nodes: Mapped[list["RequirementNode"]] = relationship(
        back_populates="program", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("name", "version", name="uq_program_version"),)


class RequirementNode(Base):
    """Controlled requirement tree.

    node_type:
      - all:      every child must be satisfied
      - at_least: at least ``min_groups`` child sub-groups satisfied
      - credits:  accepted courses must total >= min_half_credits half credits
      - leaf:     acceptance is driven by allowed course codes / substitutions
    """

    __tablename__ = "requirement_nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("requirement_nodes.id"))
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160))
    node_type: Mapped[str] = mapped_column(String(20))
    min_groups: Mapped[int | None] = mapped_column(Integer)
    min_half_credits: Mapped[int | None] = mapped_column(Integer)
    # leaf-only: comma separated allowed stable course codes
    allowed_course_codes: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    program: Mapped[Program] = relationship(back_populates="nodes")
    children: Mapped[list["RequirementNode"]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
        order_by="RequirementNode.sort_order",
    )
    parent: Mapped["RequirementNode | None"] = relationship(
        back_populates="children", remote_side="RequirementNode.id"
    )

    __table_args__ = (
        UniqueConstraint("program_id", "code", name="uq_node_program_code"),
        CheckConstraint(
            "node_type in ('all','at_least','credits','leaf')", name="ck_node_type"
        ),
    )


# --------------------------------------------------------------------------- #
# Student grade facts
# --------------------------------------------------------------------------- #
class GradeFact(Base):
    """A grade fact for one student + one course code.

    Repeats are separate rows; the program rule says exactly one effective
    passing attempt counts. ``voided`` marks a fact whose basis was corrected
    (grade correction) after it had been relied upon.
    """

    __tablename__ = "grade_facts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(20))  # passed / failed / in_progress / unknown
    half_credits: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    term: Mapped[str] = mapped_column(String(20))
    recorded_day: Mapped[int] = mapped_column(Integer, default=0)  # demo day index
    voided: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (
        # Only one *live* fact per (student, course, attempt); voided rows are
        # retained as history and may share the attempt number.
        Index(
            "uq_grade_attempt_live",
            "student_id", "course_code", "attempt",
            unique=True,
            sqlite_where=text("voided = 0"),
        ),
        CheckConstraint(
            "status in ('passed','failed','in_progress','unknown')", name="ck_grade_status"
        ),
    )


# --------------------------------------------------------------------------- #
# Substitutions / exemptions (per-student, per-program, per-target requirement)
# --------------------------------------------------------------------------- #
class Substitution(Base):
    """Approved substitution: this student may use ``source_course_code`` for
    ``target_node_code`` under ``program_id``. Name similarity is never enough.
    """

    __tablename__ = "substitutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    target_node_code: Mapped[str] = mapped_column(String(40))
    source_course_code: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="approved")  # approved / revoked
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    revoked_day: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(200))


class Exemption(Base):
    """Approved exemption of a *required item* (a leaf). It removes the
    requirement to satisfy that item but grants NO credits."""

    __tablename__ = "exemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="approved")
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    revoked_day: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(200))


# --------------------------------------------------------------------------- #
# Classification candidates & conditional approvals (candidate route)
# --------------------------------------------------------------------------- #
class ClassificationCandidate(Base):
    """A concrete proposal by student or counselor: use a specific course for
    a specific requirement leaf."""

    __tablename__ = "classification_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(30), default="proposed")
    # proposed / conditionally_approved / rejected / superseded / formalized
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_day: Mapped[int] = mapped_column(Integer, default=0)
    decided_day: Mapped[int | None] = mapped_column(Integer)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(String(300))
    # Set when formalised inside a registrar review
    formal_review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))

    __table_args__ = (
        UniqueConstraint(
            "student_id", "program_id", "node_code", "course_code",
            name="uq_candidate_triple",
        ),
    )


class ConditionalApproval(Base):
    """Reviewer decision on an explicit course SET for a requirement node.

    Conditional = the set meets the node's own conditions, but no course is
    formally occupied until the registrar confirms a whole consistent
    allocation. Approvals are scoped to exactly the listed courses; they are
    not open-ended permission to swap in other courses later.
    """

    __tablename__ = "conditional_approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40), index=True)
    # comma separated course codes explicitly covered by this approval
    course_codes: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / withdrawn
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    withdrawn_day: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))


# --------------------------------------------------------------------------- #
# Formal whole reviews (registrar) & formal usages
# --------------------------------------------------------------------------- #
class FormalReview(Base):
    """The registrar's whole-program pre-audit. A review only becomes
    ``confirmed`` when the entire allocation is simultaneously satisfiable."""

    __tablename__ = "formal_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    status: Mapped[str] = mapped_column(String(30), default="draft")
    # draft / confirmed / issued_basis_void
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_day: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # snapshot of the allocation: list of {node_code, course_code}
    allocation_json: Mapped[str | None] = mapped_column(Text)
    result_note: Mapped[str | None] = mapped_column(String(500))
    # set when a later basis correction voids the basis this review relied on
    basis_voided_day: Mapped[int | None] = mapped_column(Integer)

    usages: Mapped[list["FormalUsage"]] = relationship(
        back_populates="review", cascade="all, delete-orphan"
    )


class FormalUsage(Base):
    """Exclusive formal usage: within one degree's confirmed allocation a
    course code appears at most once."""

    __tablename__ = "formal_usages"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("formal_reviews.id"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40))
    course_code: Mapped[str] = mapped_column(String(30))
    half_credits: Mapped[int] = mapped_column(Integer)

    review: Mapped[FormalReview] = relationship(back_populates="usages")

    __table_args__ = (
        UniqueConstraint(
            "student_id", "program_id", "course_code", name="uq_formal_one_use_per_course"
        ),
    )


# --------------------------------------------------------------------------- #
# Objections / corrections / audit trail
# --------------------------------------------------------------------------- #
class Objection(Base):
    """Student objection against an audit conclusion."""

    __tablename__ = "objections"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open / answered
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class CorrectionTodo(Base):
    """Opened when grade correction / program change / substitution withdrawal
    undermines the basis of an unconfirmed review, or after a confirmed review
    (original allocation is preserved, a correction todo is opened)."""

    __tablename__ = "correction_todos"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))
    kind: Mapped[str] = mapped_column(String(40))
    # grade_correction / program_change / substitution_revoked / exemption_revoked
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open / resolved
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    resolved_day: Mapped[int | None] = mapped_column(Integer)
    resolved_note: Mapped[str | None] = mapped_column(String(300))


class AuditLog(Base):
    """Every request / approval / withdrawal / formal confirmation / correction
    is recorded here so the timeline can be compared truthfully."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    day: Mapped[int] = mapped_column(Integer, default=0)
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# =========================================================================== #
# 成绩单 / 课程尝试 / 更正办理域（feature-2）
#
# 正式生效办法（学校认可两种，本平台只实现并贯通 *成案发布 bundled_case*）：
#   学生把同一成绩单上的多门更正纳入一个有边界的发布案；课程事实由课程负责人
#   给材料、独立教务核准拟更正值；案内全部可发布事项（含不可拆关联组）齐核后
#   一次原子生效并签发一份完整成绩单。正式生效前的拟值只出现在明确标注的预览。
# 重修政策则两种都真实实现、都有样本验证：highest_valid / latest_valid。
# =========================================================================== #
class TranscriptProfile(Base):
    """Per-student transcript policy and the credit threshold used by the
    pre-audit impact view. One row per transcript student."""

    __tablename__ = "transcript_profiles"

    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    gpa_policy: Mapped[str] = mapped_column(String(20), default="highest_valid")
    required_credits: Mapped[int] = mapped_column(Integer, default=0)
    official_title: Mapped[str | None] = mapped_column(String(160))
    created_day: Mapped[int] = mapped_column(Integer, default=0)


class ExamSession(Base):
    """A shared exam sitting (e.g. one final exam of a course). Several
    students' attempts may belong to the same session, which is how the
    'two students corrected on the same sitting' scenario is tied together."""

    __tablename__ = "exam_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    term: Mapped[str] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(Text)


class Attempt(Base):
    """One course attempt of one student.

    Scores are integer 0..100. ``term_order`` orders actual terms and
    ``attempt_no`` is the actual sitting sequence; together they are the
    ``latest_valid`` ordering key. ``recorded_day`` is only when the row was
    entered/back-filled into the system and must never drive policy ordering.

    Lifecycle:
      active      - the row participates in policy selection;
      superseded  - replaced by an approved correction row (original kept);
      revoked     - the adopted attempt was annulled; policy falls back to the
                    previous legal active attempt under the same policy.
    """

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    course_name: Mapped[str] = mapped_column(String(160), default="")
    credits: Mapped[int] = mapped_column(Integer)  # integer credits (GPA regime)
    term: Mapped[str] = mapped_column(String(20))
    term_order: Mapped[int] = mapped_column(Integer, default=0)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # graded / withdrawn / in_progress / unknown
    attendance_state: Mapped[str] = mapped_column(String(20), default="graded")
    # active / superseded / revoked
    lifecycle: Mapped[str] = mapped_column(String(20), default="active", index=True)
    recorded_day: Mapped[int] = mapped_column(Integer, default=0)  # 补录/录入日
    exam_session: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    # seed / entry / correction
    source: Mapped[str] = mapped_column(String(20), default="seed")
    correction_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correction_of_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (
        Index(
            "uq_attempt_live_sitting",
            "student_id", "course_code", "term_order", "attempt_no",
            unique=True,
            sqlite_where=text("lifecycle = 'active'"),
        ),
        CheckConstraint(
            "score is null or (score between 0 and 100)", name="ck_attempt_score"
        ),
        CheckConstraint(
            "attendance_state in ('graded','withdrawn','in_progress','unknown')",
            name="ck_attempt_state",
        ),
        CheckConstraint(
            "lifecycle in ('active','superseded','revoked')", name="ck_attempt_lifecycle"
        ),
    )


class CorrectionGroup(Base):
    """An indivisible dependency group (e.g. a score/attribution swap between
    two courses or two students). Every item in the group is approved and
    applied atomically; neither release protocol may emit an intermediate
    state where one side already occupies the grade twice."""

    __tablename__ = "correction_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("correction_cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="linked")
    description: Mapped[str] = mapped_column(Text, default="")
    created_day: Mapped[int] = mapped_column(Integer, default=0)


class CorrectionCase(Base):
    """A bounded release case (成案发布). One case bundles one or more
    correction items for one transcript; all releasable items take effect in a
    single atomic release that signs one complete transcript per affected
    student."""

    __tablename__ = "correction_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    primary_student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    policy: Mapped[str] = mapped_column(String(20), default="highest_valid")
    release_protocol: Mapped[str] = mapped_column(String(30), default="bundled_case")
    # open / released
    status: Mapped[str] = mapped_column(String(30), default="open", index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    deadline_day: Mapped[int | None] = mapped_column(Integer)
    released_day: Mapped[int | None] = mapped_column(Integer)
    released_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    release_note: Mapped[str | None] = mapped_column(Text)
    # Day-4 insufficient-evidence handling: none / prompted /
    # student_split_confirmed / student_keep_waiting
    prompt_state: Mapped[str] = mapped_column(String(40), default="none")
    prompt_day: Mapped[int | None] = mapped_column(Integer)
    prompt_note: Mapped[str | None] = mapped_column(Text)
    split_to_case_id: Mapped[int | None] = mapped_column(ForeignKey("correction_cases.id"))
    moved_from_case_id: Mapped[int | None] = mapped_column(
        ForeignKey("correction_cases.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CorrectionItem(Base):
    """One concrete dispute against a specific attempt / attribution / score.

    The student's ``requested_value_json`` is a claim only. The independent
    registrar sets ``proposed_value_json`` after the course owner supplies
    factual materials; the proposed value is preview-only until the case is
    released. The GPA is never edited directly."""

    __tablename__ = "correction_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("correction_cases.id"), index=True)
    item_no: Mapped[str] = mapped_column(String(20))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    target_attempt_id: Mapped[int | None] = mapped_column(ForeignKey("attempts.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("correction_groups.id"))
    # score_correction / attribution_swap / attempt_revocation / withdrawal_fix
    issue_type: Mapped[str] = mapped_column(String(40))
    claim: Mapped[str] = mapped_column(Text)
    requested_value_json: Mapped[str | None] = mapped_column(Text)
    # submitted / fact_provided / approved / rejected / disputed /
    # supplementing / evidence_insufficient / moved_out / released
    status: Mapped[str] = mapped_column(String(30), default="submitted", index=True)
    proposed_value_json: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_day: Mapped[int | None] = mapped_column(Integer)
    decision_note: Mapped[str | None] = mapped_column(Text)
    student_response: Mapped[str | None] = mapped_column(Text)
    moved_from_case_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    released_doc_id: Mapped[int | None] = mapped_column(
        ForeignKey("transcript_documents.id"), nullable=True
    )
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EvidenceMaterial(Base):
    """Factual material attached to a correction item: course-owner gradebook
    / exam-paper evidence, or student supplement / rebuttal."""

    __tablename__ = "evidence_materials"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("correction_items.id"), index=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    provider_role: Mapped[str] = mapped_column(String(40))
    # gradebook / exam_paper / roster / student_statement / other
    kind: Mapped[str] = mapped_column(String(40), default="other")
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")
    fact_value_json: Mapped[str | None] = mapped_column(Text)
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TranscriptDocument(Base):
    """An actually issued, immutable complete transcript HTML document.

    The rendered HTML and the frozen snapshot are stored once and never
    rewritten. Lifecycle: current -> pending_correction (a case is open against
    it) -> superseded (a newer release replaces it). Historical originals stay
    readable; verification reports the correction state and replacement link.
    """

    __tablename__ = "transcript_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    verify_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("correction_cases.id"),
                                                nullable=True, index=True)
    # baseline / formal / stage
    kind: Mapped[str] = mapped_column(String(20), default="formal")
    policy: Mapped[str] = mapped_column(String(20))
    # current / pending_correction / superseded
    status: Mapped[str] = mapped_column(String(30), default="current", index=True)
    sequence_no: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(200), default="本科成绩与绩点正式成绩单")
    snapshot_json: Mapped[str] = mapped_column(Text)
    html_text: Mapped[str] = mapped_column(Text)
    payload_hash: Mapped[str] = mapped_column(String(64))
    content_hash: Mapped[str] = mapped_column(String(64))
    issued_day: Mapped[int] = mapped_column(Integer, default=0)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    effective_day: Mapped[int] = mapped_column(Integer, default=0)
    pending_json: Mapped[str] = mapped_column(Text, default="[]")
    replaces_doc_id: Mapped[int | None] = mapped_column(ForeignKey("transcript_documents.id"))
    replaced_by_doc_id: Mapped[int | None] = mapped_column(
        ForeignKey("transcript_documents.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text)


class InboxItem(Base):
    """A document bundle received by the local receiving/verification terminal.

    Internal issued documents can be registered here from ``doc_id``; the
    terminal also accepts external/stage formal slips (e.g. the per-course
    route's day-1 stage sheet marked with a pending item) as immutable
    bundles. Receiving a bundle never auto-issues any qualification."""

    __tablename__ = "inbox_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(20), default="external")  # internal/external
    doc_id: Mapped[int | None] = mapped_column(ForeignKey("transcript_documents.id"))
    external_doc_no: Mapped[str | None] = mapped_column(String(60))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    student_name: Mapped[str] = mapped_column(String(120), default="")
    policy: Mapped[str | None] = mapped_column(String(20), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="formal")  # formal/stage_formal
    issued_day: Mapped[int | None] = mapped_column(Integer)
    pending_json: Mapped[str] = mapped_column(Text, default="[]")
    snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    html_text: Mapped[str] = mapped_column(Text, default="")
    payload_hash: Mapped[str] = mapped_column(String(64), default="")
    received_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    received_day: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class InboxRegistration(Base):
    """A recipient's registration of a received document as the current grade
    record. Rows are immutable events: confirming a replacement marks the old
    holding ``replaced`` and links the new one; the older higher/lower record
    is never deleted or rewritten."""

    __tablename__ = "inbox_registrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    reg_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    inbox_item_id: Mapped[int] = mapped_column(ForeignKey("inbox_items.id"), index=True)
    recipient: Mapped[str] = mapped_column(String(120))
    clerk_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    student_name: Mapped[str] = mapped_column(String(120), default="")
    gpa_display: Mapped[str | None] = mapped_column(String(20), nullable=True)
    earned_credits: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # registered / confirmed / replaced
    state: Mapped[str] = mapped_column(String(20), default="registered", index=True)
    note: Mapped[str | None] = mapped_column(Text)
    registered_day: Mapped[int] = mapped_column(Integer, default=0)
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    confirmed_day: Mapped[int | None] = mapped_column(Integer)
    replaces_id: Mapped[int | None] = mapped_column(ForeignKey("inbox_registrations.id"))
    replaced_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbox_registrations.id"), nullable=True
    )


class DeliveryNotice(Base):
    """A notification that a document was sent to a recipient. Sending a
    notice does NOT update the recipient's registration; only an explicit
    receipt confirmation does."""

    __tablename__ = "delivery_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    notice_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    doc_id: Mapped[int | None] = mapped_column(ForeignKey("transcript_documents.id"))
    inbox_item_id: Mapped[int | None] = mapped_column(ForeignKey("inbox_items.id"))
    recipient: Mapped[str] = mapped_column(String(120))
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(String(40), default="local_inbox")
    # sent / acknowledged
    status: Mapped[str] = mapped_column(String(20), default="sent", index=True)
    day: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    acknowledged_day: Mapped[int | None] = mapped_column(Integer)


class InboxReceipt(Base):
    """Auditable receipt for register / confirm / confirm-replace actions."""

    __tablename__ = "inbox_receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("inbox_registrations.id"),
                                                index=True)
    action: Mapped[str] = mapped_column(String(40))  # register/confirm/confirm_replace
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    day: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
