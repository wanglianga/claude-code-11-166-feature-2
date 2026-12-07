"""Pydantic request/response schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str
    department_id: int | None = None
    reviewer_node_id: int | None = None
    program_id: int | None = None

    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------- #
# Catalog / programs
# --------------------------------------------------------------------------- #
class CourseIn(BaseModel):
    code: str
    name: str
    half_credits: int = Field(ge=1)


class CourseOut(CourseIn):
    id: int
    model_config = {"from_attributes": True}


class NodeIn(BaseModel):
    code: str
    title: str
    node_type: str
    parent_code: str | None = None
    min_groups: int | None = None
    min_half_credits: int | None = None
    allowed_course_codes: str | None = None
    sort_order: int = 0


class NodeOut(BaseModel):
    id: int
    code: str
    title: str
    node_type: str
    parent_id: int | None
    min_groups: int | None
    min_half_credits: int | None
    allowed_course_codes: str | None
    sort_order: int
    model_config = {"from_attributes": True}


class ProgramIn(BaseModel):
    name: str
    version: str
    department_id: int


class ProgramOut(BaseModel):
    id: int
    name: str
    version: str
    department_id: int
    active: bool
    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------- #
# Grade facts
# --------------------------------------------------------------------------- #
class GradeIn(BaseModel):
    student_id: int
    course_code: str
    status: str  # passed / failed / in_progress / unknown
    half_credits: int = Field(ge=1)
    attempt: int = Field(ge=1, default=1)
    term: str = "2026-1"
    recorded_day: int = 0
    note: str | None = None


class GradeOut(GradeIn):
    id: int
    voided: bool
    model_config = {"from_attributes": True}


class GradeCorrectionIn(BaseModel):
    grade_fact_id: int
    new_status: str
    note: str | None = None


# --------------------------------------------------------------------------- #
# Substitutions / exemptions
# --------------------------------------------------------------------------- #
class SubstitutionIn(BaseModel):
    student_id: int
    target_node_code: str
    source_course_code: str
    reason: str | None = None


class SubstitutionOut(SubstitutionIn):
    id: int
    program_id: int
    status: str
    created_day: int
    revoked_day: int | None
    model_config = {"from_attributes": True}


class ExemptionIn(BaseModel):
    student_id: int
    node_code: str
    reason: str | None = None


class ExemptionOut(ExemptionIn):
    id: int
    program_id: int
    status: str
    created_day: int
    revoked_day: int | None
    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------- #
# Candidates / approvals
# --------------------------------------------------------------------------- #
class CandidateIn(BaseModel):
    student_id: int
    node_code: str
    course_code: str
    day: int = 0


class CandidateOut(BaseModel):
    id: int
    student_id: int
    program_id: int
    node_code: str
    course_code: str
    status: str
    submitted_by: int
    submitted_day: int
    decided_day: int | None
    decision_note: str | None
    model_config = {"from_attributes": True}


class ReviewDecisionIn(BaseModel):
    candidate_id: int
    approve: bool
    note: str | None = None
    day: int = 0


class ApprovalWithdrawIn(BaseModel):
    approval_id: int
    day: int = 0
    note: str | None = None


class ApprovalOut(BaseModel):
    id: int
    student_id: int
    program_id: int
    node_code: str
    course_codes: str
    status: str
    reviewer_id: int
    created_day: int
    withdrawn_day: int | None
    note: str | None
    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------- #
# Formal review
# --------------------------------------------------------------------------- #
class AllocationEntry(BaseModel):
    node_code: str
    course_codes: list[str]


class FormalReviewIn(BaseModel):
    student_id: int
    allocation: list[AllocationEntry]
    day: int = 0


class FormalReviewOut(BaseModel):
    id: int
    student_id: int
    program_id: int
    status: str
    created_day: int
    confirmed_day: int | None
    allocation_json: str | None
    result_note: str | None
    basis_voided_day: int | None
    model_config = {"from_attributes": True}


class ObjectionIn(BaseModel):
    content: str
    review_id: int | None = None
    day: int = 0


class ObjectionOut(ObjectionIn):
    id: int
    student_id: int
    status: str
    created_day: int
    answer: str | None
    model_config = {"from_attributes": True}


class CorrectionOut(BaseModel):
    id: int
    student_id: int
    review_id: int | None
    kind: str
    detail: str
    status: str
    created_day: int
    resolved_day: int | None
    resolved_note: str | None
    model_config = {"from_attributes": True}


class AuditLogOut(BaseModel):
    id: int
    student_id: int | None
    actor_id: int
    day: int
    action: str
    detail: str
    model_config = {"from_attributes": True}


# =========================================================================== #
# Transcript / attempts / correction cases (feature-2)
# =========================================================================== #
class AttemptIn(BaseModel):
    student_id: int
    course_code: str
    course_name: str | None = None
    credits: int = Field(ge=1, le=20)
    term: str
    term_order: int = Field(ge=0)
    attempt_no: int = Field(ge=1, default=1)
    score: int | None = Field(default=None, ge=0, le=100)
    attendance_state: str = "graded"  # graded/withdrawn/in_progress/unknown
    recorded_day: int = 0
    exam_session: str | None = None
    note: str | None = None


class CaseItemIn(BaseModel):
    student_id: int | None = None
    course_code: str
    target_attempt_id: int | None = None
    issue_type: str = "score_correction"
    claim: str = ""
    requested_value: dict | None = None
    group_ref: str | None = None
    group_kind: str = "linked"
    group_description: str | None = None
    materials: list[dict] | None = None


class CaseCreateIn(BaseModel):
    student_id: int
    title: str | None = None
    policy: str | None = None  # highest_valid / latest_valid
    day: int = 0
    deadline_day: int | None = None
    items: list[CaseItemIn] = Field(min_length=1)


class EvidenceIn(BaseModel):
    kind: str = "gradebook"
    title: str = ""
    content: str = ""
    fact_value: dict | None = None
    day: int = 0


class StudentResponseIn(BaseModel):
    content: str
    supplement: bool = True
    dispute: bool = False
    day: int = 0


class ApproveItemIn(BaseModel):
    proposed_value: dict
    note: str | None = None
    day: int = 0


class RejectItemIn(BaseModel):
    note: str
    day: int = 0


class PreviewIn(BaseModel):
    scope: str = "approved"  # approved / all


class SplitIn(BaseModel):
    item_ids: list[int] = Field(min_length=1)
    reason: str
    day: int = 0
    new_title: str | None = None


class PartialReleaseIn(BaseModel):
    decision: str  # split_release / keep_waiting
    item_ids: list[int] | None = None
    reason: str | None = None
    day: int = 0


class ReleaseIn(BaseModel):
    day: int = 0


class IssueDocIn(BaseModel):
    policy: str | None = None
    day: int = 0


class IntakeIn(BaseModel):
    doc_id: int | None = None
    external_doc_no: str | None = None
    student_id: int | None = None
    student_name: str | None = None
    policy: str | None = None
    kind: str = "formal"
    stage: bool = False
    issued_day: int | None = None
    pending_items: list[dict] | None = None
    snapshot: dict | None = None
    html: str | None = None
    day: int = 0


class RegisterIn(BaseModel):
    inbox_item_id: int | None = None
    doc_id: int | None = None
    recipient: str
    day: int = 0
    note: str | None = None


class AckIn(BaseModel):
    day: int = 0
    note: str | None = None


class NotifyIn(BaseModel):
    doc_id: int | None = None
    inbox_item_id: int | None = None
    recipient: str
    day: int = 0
