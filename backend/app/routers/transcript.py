"""Transcript domain routes: attempts, GPA overview, correction cases with
evidence / independent approval / bundled release, documents and pre-audit
impact. The GPA is never edited through these endpoints — only a registrar
approval records a *proposed* value, and only a case release makes it real."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require_roles
from ..database import get_db
from ..models import (
    AuditLog,
    Attempt,
    CorrectionCase,
    CorrectionItem,
    TranscriptDocument,
    User,
)
from ..schemas import (
    AckIn,
    ApproveItemIn,
    CaseCreateIn,
    EvidenceIn,
    IssueDocIn,
    NotifyIn,
    PartialReleaseIn,
    PreviewIn,
    RejectItemIn,
    RegisterIn,
    ReleaseIn,
    SplitIn,
    StudentResponseIn,
)
from ..services.gpa import POLICIES
from ..services import transcript_flow as flow

router = APIRouter(prefix="/api/transcript", tags=["transcript"])

STAFF_ROLES = ("counselor", "college_admin", "registrar", "course_owner",
               "inbox_clerk", "requirement_reviewer")


def _fail(exc: flow.FlowError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _student_or_staff(db: Session, actor: User, student_id: int) -> None:
    if actor.role == "student":
        if actor.id != student_id:
            raise HTTPException(403, "学生只能查看/办理本人成绩单")
    elif actor.role not in STAFF_ROLES:
        raise HTTPException(403, "当前岗位无权访问成绩单域")


def _case_visible(db: Session, actor: User, case: CorrectionCase) -> bool:
    if actor.role != "student":
        return actor.role in STAFF_ROLES
    if case.primary_student_id == actor.id or case.created_by == actor.id:
        return True
    return bool(db.scalars(
        select(CorrectionItem.id).where(
            CorrectionItem.case_id == case.id,
            CorrectionItem.student_id == actor.id,
        )
    ).first())


# --------------------------------------------------------------------------- #
# Policies / overview / attempts
# --------------------------------------------------------------------------- #
@router.get("/policies")
def policies(_: User = Depends(current_user)):
    return {"policies": list(POLICIES.values()),
            "grade_scale": [
                {"min_score": 90, "grade_point": 4},
                {"min_score": 80, "grade_point": 3},
                {"min_score": 70, "grade_point": 2},
                {"min_score": 60, "grade_point": 1},
                {"min_score": 0, "grade_point": 0},
            ],
            "release_protocol": {
                "code": "bundled_case",
                "label": "成案发布（本平台唯一贯通实现）",
                "rule": "多课更正组成有边界发布案；事实材料→独立教务核准→齐核后原子一次生效并签发完整成绩单。",
            }}


@router.get("/students/{student_id}/overview")
def overview(student_id: int, policy: str | None = None,
             db: Session = Depends(get_db), actor: User = Depends(current_user)):
    _student_or_staff(db, actor, student_id)
    try:
        impact = flow.preaudit_impact(db, student_id, policy)
        db.commit()
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)
    profile = flow.get_profile(db, student_id)
    return {
        "student": {"id": student_id,
                    "name": db.get(User, student_id).display_name if db.get(User, student_id) else ""},
        "profile": {"gpa_policy": profile.gpa_policy,
                    "required_credits": profile.required_credits},
        "impact": impact,
    }


@router.get("/students/{student_id}/attempts")
def list_attempts(student_id: int, db: Session = Depends(get_db),
                  actor: User = Depends(current_user)):
    _student_or_staff(db, actor, student_id)
    rows = list(db.scalars(
        select(Attempt).where(Attempt.student_id == student_id)
        .order_by(Attempt.term_order, Attempt.attempt_no, Attempt.id)
    ).all())
    return [flow.attempt_to_dict(a) for a in rows]


@router.post("/attempts")
def create_attempt(body: dict, db: Session = Depends(get_db),
                   actor: User = Depends(require_roles("college_admin", "course_owner", "registrar"))):
    """Enter a course attempt fact (staff only). Late back-fill is just a
    row with a later ``recorded_day``; ordering still uses term/attempt."""
    from ..schemas import AttemptIn
    try:
        data = AttemptIn.model_validate(body)
    except Exception as e:  # pydantic validation
        raise HTTPException(422, f"尝试数据非法：{e}")
    student = db.get(User, data.student_id)
    if student is None or student.role != "student":
        raise HTTPException(404, "学生不存在")
    if data.attendance_state not in ("graded", "withdrawn", "in_progress", "unknown"):
        raise HTTPException(400, "attempt 状态非法")
    if data.attendance_state != "graded" and data.score is not None:
        raise HTTPException(400, "非 graded 尝试不应携带分数（不得把在修/未知/退课冒成零分）")
    course_name = data.course_name or data.course_code
    a = Attempt(
        student_id=data.student_id, course_code=data.course_code,
        course_name=course_name, credits=data.credits, term=data.term,
        term_order=data.term_order, attempt_no=data.attempt_no,
        score=data.score if data.attendance_state == "graded" else None,
        attendance_state=data.attendance_state, lifecycle="active",
        recorded_day=data.recorded_day, exam_session=data.exam_session,
        source="entry", note=data.note,
    )
    db.add(a)
    db.add(AuditLog(
        actor_id=actor.id, student_id=data.student_id, day=data.recorded_day,
        action="attempt_entered",
        detail=f"录入尝试 {data.course_code} {data.term} 第{data.attempt_no}序 "
               f"状态={data.attendance_state} 分数={data.score}（补录日第{data.recorded_day}日）"))
    db.commit()
    db.refresh(a)
    return flow.attempt_to_dict(a)


@router.get("/students/{student_id}/preaudit-impact")
def preaudit_impact(student_id: int, policy: str | None = None,
                    db: Session = Depends(get_db), actor: User = Depends(current_user)):
    _student_or_staff(db, actor, student_id)
    try:
        out = flow.preaudit_impact(db, student_id, policy)
        db.commit()
        return out
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/students/{student_id}/documents")
def issue_document(student_id: int, body: IssueDocIn, db: Session = Depends(get_db),
                   actor: User = Depends(require_roles("registrar", "college_admin"))):
    try:
        doc = flow.issue_current(db, actor, student_id, body.policy, body.day)
        db.commit()
        db.refresh(doc)
        return flow.document_to_dict(db, doc)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #
@router.get("/documents")
def list_documents(student_id: int | None = None, db: Session = Depends(get_db),
                    actor: User = Depends(current_user)):
    stmt = select(TranscriptDocument).order_by(TranscriptDocument.id.desc())
    if student_id is not None:
        _student_or_staff(db, actor, student_id)
        stmt = stmt.where(TranscriptDocument.student_id == student_id)
    elif actor.role == "student":
        stmt = stmt.where(TranscriptDocument.student_id == actor.id)
    elif actor.role not in STAFF_ROLES:
        raise HTTPException(403, "无权查看成绩单")
    return [flow.document_to_dict(db, d) for d in db.scalars(stmt).all()]


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, db: Session = Depends(get_db),
                  actor: User = Depends(current_user)):
    doc = db.get(TranscriptDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "单据不存在")
    _student_or_staff(db, actor, doc.student_id)
    return flow.document_to_dict(db, doc)


@router.get("/documents/{doc_id}/html", response_class=HTMLResponse)
def document_html(doc_id: int, db: Session = Depends(get_db),
                 actor: User = Depends(current_user)):
    doc = db.get(TranscriptDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "单据不存在")
    _student_or_staff(db, actor, doc.student_id)
    return HTMLResponse(doc.html_text)


@router.post("/documents/{doc_id}/notify")
def notify_document(doc_id: int, body: NotifyIn, db: Session = Depends(get_db),
                     actor: User = Depends(require_roles("registrar", "inbox_clerk",
                                                       "college_admin"))):
    doc = db.get(TranscriptDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "单据不存在")
    try:
        notice = flow.send_notice(db, actor, doc_id=doc_id, inbox_item_id=body.inbox_item_id,
                                  recipient=body.recipient, day=body.day)
        db.commit()
        return {"id": notice.id, "notice_no": notice.notice_no, "status": notice.status}
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


# --------------------------------------------------------------------------- #
# Correction cases
# --------------------------------------------------------------------------- #
@router.post("/cases")
def create_case(body: CaseCreateIn, db: Session = Depends(get_db),
                actor: User = Depends(require_roles("student", "counselor", "registrar",
                                                     "college_admin"))):
    if actor.role == "student":
        if body.student_id != actor.id:
            raise HTTPException(403, "学生只能为本人提交更正案")
        for it in body.items:
            if it.student_id is not None and it.student_id != actor.id:
                raise HTTPException(403, "学生提交的事项只能针对本人")
    try:
        case = flow.create_case(
            db, actor, title=body.title, student_id=body.student_id,
            policy=body.policy, day=body.day, deadline_day=body.deadline_day,
            items=[it.model_dump() for it in body.items],
        )
        db.commit()
        db.refresh(case)
        return flow.case_to_dict(db, case)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.get("/cases")
def list_cases(student_id: int | None = None, db: Session = Depends(get_db),
               actor: User = Depends(current_user)):
    stmt = select(CorrectionCase).order_by(CorrectionCase.id.desc())
    if actor.role == "student":
        # own primary cases + cases containing an item against the student
        own_item_cases = select(CorrectionItem.case_id).where(
            CorrectionItem.student_id == actor.id)
        stmt = stmt.where(
            (CorrectionCase.primary_student_id == actor.id)
            | CorrectionCase.id.in_(own_item_cases)
        )
    elif student_id is not None:
        stmt = stmt.where(CorrectionCase.primary_student_id == student_id)
    elif actor.role not in STAFF_ROLES:
        raise HTTPException(403, "无权查看更正案")
    cases = list(db.scalars(stmt).all())
    return [flow.case_to_dict(db, c, with_items=False) for c in cases]


@router.get("/cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db),
             actor: User = Depends(current_user)):
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise HTTPException(404, "更正案不存在")
    if not _case_visible(db, actor, case):
        raise HTTPException(403, "无权查看该更正案")
    return flow.case_to_dict(db, case)


@router.post("/cases/{case_id}/preview")
def case_preview(case_id: int, body: PreviewIn, db: Session = Depends(get_db),
                 actor: User = Depends(current_user)):
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise HTTPException(404, "更正案不存在")
    if not _case_visible(db, actor, case):
        raise HTTPException(403, "无权预览该更正案")
    try:
        return flow.preview_case(db, case_id, body.scope)
    except flow.FlowError as e:
        raise _fail(e)


@router.post("/cases/{case_id}/release")
def release_case(case_id: int, body: ReleaseIn, db: Session = Depends(get_db),
                 registrar: User = Depends(require_roles("registrar"))):
    try:
        out = flow.release_case(db, registrar, case_id, day=body.day)
        db.commit()
        return out
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/cases/{case_id}/day4-check")
def day4_check(case_id: int, day: int = 0, db: Session = Depends(get_db),
               actor: User = Depends(current_user)):
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise HTTPException(404, "更正案不存在")
    if not _case_visible(db, actor, case):
        raise HTTPException(403, "无权查看该更正案")
    try:
        out = flow.day4_check(db, case_id, day)
        db.commit()
        return out
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/cases/{case_id}/confirm-partial-release")
def confirm_partial(case_id: int, body: PartialReleaseIn, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles("student", "counselor", "registrar"))):
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise HTTPException(404, "更正案不存在")
    if actor.role == "student" and case.primary_student_id != actor.id and not _case_visible(db, actor, case):
        raise HTTPException(403, "只能确认本人更正案")
    try:
        out = flow.confirm_partial_release(
            db, actor, case_id, decision=body.decision, item_ids=body.item_ids,
            reason=body.reason, day=body.day)
        db.commit()
        return out
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/cases/{case_id}/split")
def split_case(case_id: int, body: SplitIn, db: Session = Depends(get_db),
                registrar: User = Depends(require_roles("registrar"))):
    try:
        new_case = flow.split_items(db, registrar, case_id, body.item_ids,
                                    body.reason, body.day, new_title=body.new_title)
        db.commit()
        return flow.case_to_dict(db, new_case)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


# --------------------------------------------------------------------------- #
# Items: evidence / student response / registrar decision
# --------------------------------------------------------------------------- #
@router.post("/items/{item_id}/evidence")
def add_evidence(item_id: int, body: EvidenceIn, db: Session = Depends(get_db),
                 actor: User = Depends(require_roles("course_owner", "college_admin"))):
    try:
        item = flow.add_evidence(
            db, actor, item_id, kind=body.kind, title=body.title,
            content=body.content, fact_value=body.fact_value, day=body.day)
        db.commit()
        return flow.item_to_dict(db, item)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/items/{item_id}/student-response")
def student_response(item_id: int, body: StudentResponseIn,
                     db: Session = Depends(get_db),
                     actor: User = Depends(require_roles("student", "counselor"))):
    item = db.get(CorrectionItem, item_id)
    if item is None:
        raise HTTPException(404, "更正事项不存在")
    if actor.role == "student" and item.student_id != actor.id:
        raise HTTPException(403, "只能对本人事项回应")
    try:
        out = flow.add_student_response(
            db, actor, item_id, content=body.content, supplement=body.supplement,
            dispute=body.dispute, day=body.day)
        db.commit()
        return flow.item_to_dict(db, out)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/items/{item_id}/approve")
def approve_item(item_id: int, body: ApproveItemIn, db: Session = Depends(get_db),
                 registrar: User = Depends(require_roles("registrar"))):
    try:
        item = flow.approve_item(db, registrar, item_id,
                                 proposed_value=body.proposed_value,
                                 note=body.note, day=body.day)
        db.commit()
        return flow.item_to_dict(db, item)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)


@router.post("/items/{item_id}/reject")
def reject_item(item_id: int, body: RejectItemIn, db: Session = Depends(get_db),
                registrar: User = Depends(require_roles("registrar"))):
    try:
        item = flow.reject_item(db, registrar, item_id, note=body.note, day=body.day)
        db.commit()
        return flow.item_to_dict(db, item)
    except flow.FlowError as e:
        db.rollback()
        raise _fail(e)
