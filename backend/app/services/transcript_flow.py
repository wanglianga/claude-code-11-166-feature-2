"""Transcript correction workflow — attempts, cases, evidence, independent
registrar approval, the chosen *bundled-case* release protocol, immutable
HTML documents, and the local inbox / verification terminal.

Protocol choice (the school recognises two; this platform implements one end
to end): **bundled-case release (成案发布)**. A case bounds a multi-course
correction; course owners supply factual materials; the independent registrar
approves each item's proposed value (the GPA is never edited directly); when
every releasable item — including indivisible linked groups — is approved,
the case applies all changes atomically and signs ONE complete transcript per
affected student. Approved-but-unreleased proposed values are preview-only.

The two retake policies (highest_valid / latest_valid) are both fully
implemented in :mod:`app.services.gpa` and exercised by separate students.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AuditLog,
    Attempt,
    CorrectionCase,
    CorrectionGroup,
    CorrectionItem,
    CorrectionTodo,
    DeliveryNotice,
    EvidenceMaterial,
    FormalReview,
    InboxItem,
    InboxReceipt,
    InboxRegistration,
    TranscriptDocument,
    TranscriptProfile,
    User,
)
from . import documents as docsvc
from .gpa import (
    AttemptView,
    POLICIES,
    STATE_GRADED,
    compute_snapshot,
)


class FlowError(Exception):
    """Business-rule violation surfaced as HTTP 400."""


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _log(db: Session, actor_id: int | None, action: str, detail: str,
         student_id: int | None = None, day: int = 0) -> None:
    db.add(AuditLog(actor_id=actor_id or 0, action=action, detail=detail,
                    student_id=student_id, day=day))


def _next_id(db: Session, model) -> int:
    return int(db.scalar(select(func.max(model.id))) or 0) + 1


def _code(prefix: str, db: Session, model, field: str = "id") -> str:
    n = _next_id(db, model)
    return f"{prefix}-{n:04d}"


def _verify_code() -> str:
    return "VT-" + secrets.token_hex(5).upper()


def _jload(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def get_profile(db: Session, student_id: int) -> TranscriptProfile:
    prof = db.get(TranscriptProfile, student_id)
    if prof is None:
        student = db.get(User, student_id)
        if student is None or student.role != "student":
            raise FlowError("学生不存在")
        prof = TranscriptProfile(student_id=student_id,
                                 gpa_policy="highest_valid", required_credits=0)
        db.add(prof)
        db.flush()
    return prof


def load_views(db: Session, student_id: int) -> list[AttemptView]:
    rows = list(db.scalars(
        select(Attempt).where(Attempt.student_id == student_id)
        .order_by(Attempt.term_order, Attempt.attempt_no, Attempt.id)
    ).all())
    return [
        AttemptView(
            id=a.id, student_id=a.student_id, course_code=a.course_code,
            course_name=a.course_name, credits=a.credits, term=a.term,
            term_order=a.term_order, attempt_no=a.attempt_no, score=a.score,
            attendance_state=a.attendance_state, lifecycle=a.lifecycle,
            recorded_day=a.recorded_day, exam_session=a.exam_session,
            source=a.source, correction_item_id=a.correction_item_id,
            correction_of_id=a.correction_of_id, note=a.note,
        )
        for a in rows
    ]


# --------------------------------------------------------------------------- #
# serialization
# --------------------------------------------------------------------------- #
def attempt_to_dict(a: Attempt) -> dict[str, Any]:
    return {
        "id": a.id, "student_id": a.student_id, "course_code": a.course_code,
        "course_name": a.course_name, "credits": a.credits, "term": a.term,
        "term_order": a.term_order, "attempt_no": a.attempt_no, "score": a.score,
        "attendance_state": a.attendance_state, "lifecycle": a.lifecycle,
        "recorded_day": a.recorded_day, "exam_session": a.exam_session,
        "source": a.source, "correction_item_id": a.correction_item_id,
        "correction_of_id": a.correction_of_id, "note": a.note,
    }


def evidence_to_dict_db(db: Session, e: EvidenceMaterial) -> dict[str, Any]:
    provider = db.get(User, e.provider_id)
    return {
        "id": e.id, "item_id": e.item_id, "provider_id": e.provider_id,
        "provider_name": provider.display_name if provider else f"用户#{e.provider_id}",
        "provider_role": e.provider_role, "kind": e.kind, "title": e.title,
        "content": e.content, "fact_value": _jload(e.fact_value_json, None),
        "created_day": e.created_day,
    }


def item_to_dict(db: Session, item: CorrectionItem) -> dict[str, Any]:
    materials = list(db.scalars(
        select(EvidenceMaterial).where(EvidenceMaterial.item_id == item.id)
        .order_by(EvidenceMaterial.id)
    ).all())
    target = db.get(Attempt, item.target_attempt_id) if item.target_attempt_id else None
    group = db.get(CorrectionGroup, item.group_id) if item.group_id else None
    student = db.get(User, item.student_id)
    approver = db.get(User, item.approved_by) if item.approved_by else None
    return {
        "id": item.id, "case_id": item.case_id, "item_no": item.item_no,
        "student_id": item.student_id,
        "student_name": student.display_name if student else f"#{item.student_id}",
        "course_code": item.course_code,
        "target_attempt_id": item.target_attempt_id,
        "target_attempt": attempt_to_dict(target) if target else None,
        "group_id": item.group_id,
        "group_no": group.group_no if group else None,
        "group_description": group.description if group else None,
        "issue_type": item.issue_type, "claim": item.claim,
        "requested_value": _jload(item.requested_value_json, None),
        "status": item.status,
        "proposed_value": _jload(item.proposed_value_json, None),
        "approved_by": item.approved_by,
        "approved_by_name": approver.display_name if approver else None,
        "approved_day": item.approved_day,
        "decision_note": item.decision_note,
        "student_response": item.student_response,
        "moved_from_case_id": item.moved_from_case_id,
        "released_doc_id": item.released_doc_id,
        "created_day": item.created_day,
        "materials": [evidence_to_dict_db(db, m) for m in materials],
    }


def case_to_dict(db: Session, case: CorrectionCase, *, with_items: bool = True) -> dict[str, Any]:
    primary = db.get(User, case.primary_student_id)
    items = list(db.scalars(
        select(CorrectionItem).where(CorrectionItem.case_id == case.id)
        .order_by(CorrectionItem.id)
    ).all())
    groups = list(db.scalars(
        select(CorrectionGroup).where(CorrectionGroup.case_id == case.id)
    ).all())
    docs = list(db.scalars(
        select(TranscriptDocument).where(TranscriptDocument.case_id == case.id)
        .order_by(TranscriptDocument.id)
    ).all())
    data: dict[str, Any] = {
        "id": case.id, "case_no": case.case_no, "title": case.title,
        "primary_student_id": case.primary_student_id,
        "primary_student_name": primary.display_name if primary else f"#{case.primary_student_id}",
        "policy": case.policy,
        "policy_label": POLICIES.get(case.policy, {}).get("label", case.policy),
        "release_protocol": case.release_protocol,
        "status": case.status,
        "created_by": case.created_by, "created_day": case.created_day,
        "deadline_day": case.deadline_day, "released_day": case.released_day,
        "released_at": case.released_at.isoformat() if case.released_at else None,
        "release_note": case.release_note,
        "prompt_state": case.prompt_state, "prompt_day": case.prompt_day,
        "prompt_note": case.prompt_note,
        "split_to_case_id": case.split_to_case_id,
        "moved_from_case_id": case.moved_from_case_id,
        "group_count": len(groups),
        "item_count": len(items),
        "released_document_ids": [d.id for d in docs],
        "released_doc_nos": [d.doc_no for d in docs],
        "created_at": case.created_at.isoformat() if case.created_at else None,
    }
    if with_items:
        data["groups"] = [
            {"id": g.id, "group_no": g.group_no, "kind": g.kind,
             "description": g.description}
            for g in groups
        ]
        data["items"] = [item_to_dict(db, it) for it in items]
    return data


def document_to_dict(db: Session, doc: TranscriptDocument) -> dict[str, Any]:
    student = db.get(User, doc.student_id)
    snap = _jload(doc.snapshot_json, {})
    return {
        "id": doc.id, "doc_no": doc.doc_no, "verify_code": doc.verify_code,
        "student_id": doc.student_id,
        "student_name": student.display_name if student else "",
        "case_id": doc.case_id, "kind": doc.kind, "policy": doc.policy,
        "policy_label": POLICIES.get(doc.policy, {}).get("label", doc.policy),
        "status": doc.status, "sequence_no": doc.sequence_no,
        "title": doc.title, "issued_day": doc.issued_day,
        "issued_at": doc.issued_at.isoformat() if doc.issued_at else None,
        "effective_day": doc.effective_day,
        "pending": _jload(doc.pending_json, []),
        "replaces_doc_id": doc.replaces_doc_id,
        "replaced_by_doc_id": doc.replaced_by_doc_id,
        "payload_hash": doc.payload_hash, "content_hash": doc.content_hash,
        "snapshot": snap, "note": doc.note,
        "html_url": f"/api/verify/docs/{doc.verify_code}/html",
        "verify_url": f"/api/verify/docs/{doc.verify_code}",
    }


# --------------------------------------------------------------------------- #
# Case creation
# --------------------------------------------------------------------------- #
VALID_ISSUE_TYPES = {
    "score_correction", "attribution_swap", "attempt_revocation", "withdrawal_fix",
}


def create_case(
    db: Session, actor: User, *, title: str, student_id: int, policy: str | None,
    day: int, deadline_day: int | None, items: list[dict[str, Any]],
) -> CorrectionCase:
    student = db.get(User, student_id)
    if student is None or student.role != "student":
        raise FlowError("学生不存在")
    if not items:
        raise FlowError("更正案至少包含一个具体更正事项")
    prof = get_profile(db, student_id)
    used_policy = policy or prof.gpa_policy or "highest_valid"
    if used_policy not in POLICIES:
        raise FlowError(f"未知绩点政策：{used_policy}")

    case = CorrectionCase(
        case_no=_code("CC", db, CorrectionCase),
        title=title or f"{student.display_name}成绩单更正案",
        primary_student_id=student_id, policy=used_policy,
        release_protocol="bundled_case", status="open",
        created_by=actor.id, created_day=day, deadline_day=deadline_day,
    )
    db.add(case)
    db.flush()

    group_refs: dict[str, CorrectionGroup] = {}
    for idx, spec in enumerate(items, start=1):
        it_student_id = int(spec.get("student_id") or student_id)
        it_student = db.get(User, it_student_id)
        if it_student is None or it_student.role != "student":
            raise FlowError(f"事项 {idx} 的学生不存在")
        issue_type = spec.get("issue_type", "score_correction")
        if issue_type not in VALID_ISSUE_TYPES:
            raise FlowError(f"事项 {idx} 的更正类型非法：{issue_type}")
        course_code = (spec.get("course_code") or "").strip()
        if not course_code:
            raise FlowError(f"事项 {idx} 缺少课号")
        target_id = spec.get("target_attempt_id")
        target = db.get(Attempt, target_id) if target_id else None
        if target is not None and target.student_id != it_student_id:
            raise FlowError(f"事项 {idx} 目标尝试不属于该学生")
        if target is not None and target.course_code != course_code:
            raise FlowError(f"事项 {idx} 目标尝试课号与申报课号不一致")

        group_id = None
        group_ref = spec.get("group_ref")
        if group_ref:
            grp = group_refs.get(str(group_ref))
            if grp is None:
                grp = CorrectionGroup(
                    group_no=_code("GRP", db, CorrectionGroup),
                    case_id=case.id, kind=spec.get("group_kind", "linked"),
                    description=spec.get("group_description") or f"关联组 {group_ref}：不可拆更正",
                    created_day=day,
                )
                db.add(grp)
                db.flush()
                group_refs[str(group_ref)] = grp
            group_id = grp.id

        item = CorrectionItem(
            case_id=case.id, item_no=f"C{idx}", student_id=it_student_id,
            course_code=course_code, target_attempt_id=target.id if target else None,
            group_id=group_id, issue_type=issue_type,
            claim=spec.get("claim") or "学生对该尝试的成绩/归属/分数提出异议",
            requested_value_json=_jdump(spec.get("requested_value")) if spec.get("requested_value") is not None else None,
            status="submitted", created_day=day,
        )
        db.add(item)
        db.flush()
        # Optional initial evidence supplied with the claim.
        for mat in spec.get("materials") or []:
            db.add(EvidenceMaterial(
                item_id=item.id, provider_id=actor.id, provider_role=actor.role,
                kind=mat.get("kind", "student_statement"),
                title=mat.get("title", "随申请提交的材料"),
                content=mat.get("content", ""),
                fact_value_json=_jdump(mat["fact_value"]) if mat.get("fact_value") is not None else None,
                created_day=day,
            ))
        _log(db, actor.id, "correction_case_created",
             f"创建发布案 {case.case_no}：{case.title}，{len(items)} 个事项，政策 {used_policy}",
             student_id, day)

    # Opening a case marks the student's latest issued transcript as
    # 'pending correction' — the old sheet is no longer an undisputed proof.
    affected = {student_id} | {int(s.get("student_id") or student_id) for s in items}
    for sid in affected:
        _flag_latest_doc_pending(db, sid, case.id, day)
    db.flush()
    return case


def _flag_latest_doc_pending(db: Session, student_id: int, case_id: int, day: int) -> None:
    doc = db.scalars(
        select(TranscriptDocument)
        .where(TranscriptDocument.student_id == student_id,
               TranscriptDocument.status.in_(["current", "pending_correction"]))
        .order_by(TranscriptDocument.sequence_no.desc(), TranscriptDocument.id.desc())
    ).first()
    if doc is not None and doc.status == "current":
        doc.status = "pending_correction"
        doc.note = (doc.note or "") + f" | 第{day}日更正案 #{case_id} 立案：旧单存在已知问题，待案结"


# --------------------------------------------------------------------------- #
# Evidence / approval / student response
# --------------------------------------------------------------------------- #
def add_evidence(db: Session, actor: User, item_id: int, *, kind: str, title: str,
                 content: str, fact_value: Any, day: int) -> CorrectionItem:
    item = db.get(CorrectionItem, item_id)
    if item is None:
        raise FlowError("更正事项不存在")
    mat = EvidenceMaterial(
        item_id=item.id, provider_id=actor.id, provider_role=actor.role,
        kind=kind or "gradebook", title=title or "课程负责人事实材料",
        content=content or "",
        fact_value_json=_jdump(fact_value) if fact_value is not None else None,
        created_day=day,
    )
    db.add(mat)
    if item.status in ("submitted", "evidence_insufficient", "disputed", "supplementing"):
        item.status = "fact_provided"
    _log(db, actor.id, "correction_evidence",
         f"事项 {item.item_no}（{item.course_code}）收到{actor.display_name}的事实材料：{title}",
         item.student_id, day)
    db.flush()
    return item


def add_student_response(db: Session, actor: User, item_id: int, *, content: str,
                         supplement: bool, dispute: bool, day: int) -> CorrectionItem:
    item = db.get(CorrectionItem, item_id)
    if item is None:
        raise FlowError("更正事项不存在")
    db.add(EvidenceMaterial(
        item_id=item.id, provider_id=actor.id, provider_role=actor.role,
        kind="student_statement",
        title=("学生补证材料" if supplement else "学生异议陈述"),
        content=content, created_day=day,
    ))
    item.student_response = content
    if dispute:
        item.status = "disputed"
        _log(db, actor.id, "correction_dispute_kept",
             f"事项 {item.item_no} 学生不接受核准意见，保留争议并可继续补证",
             item.student_id, day)
    else:
        item.status = "supplementing"
        _log(db, actor.id, "correction_supplement",
             f"事项 {item.item_no} 学生补充证据：{content[:80]}", item.student_id, day)
    db.flush()
    return item


def _validate_proposed_value(item: CorrectionItem, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise FlowError("拟更正值必须是对象")
    if item.issue_type in ("score_correction", "attribution_swap"):
        score = value.get("score")
        if not isinstance(score, int) or isinstance(score, bool) or not (0 <= score <= 100):
            raise FlowError("拟更正分数必须是 0..100 的整数")
        out = {"score": score}
        if value.get("new_student_id") is not None:
            out["new_student_id"] = int(value["new_student_id"])
        if value.get("new_course_code"):
            out["new_course_code"] = str(value["new_course_code"]).strip()
        return out
    if item.issue_type == "withdrawal_fix":
        state = value.get("attendance_state", "withdrawn")
        if state != "withdrawn":
            raise FlowError("退课更正的拟值必须是 attendance_state=withdrawn")
        return {"attendance_state": "withdrawn"}
    if item.issue_type == "attempt_revocation":
        action = value.get("action", "revoke")
        if action != "revoke":
            raise FlowError("撤销尝试的拟值必须是 action=revoke")
        return {"action": "revoke"}
    raise FlowError("未知更正类型")  # pragma: no cover


def approve_item(db: Session, registrar: User, item_id: int, *, proposed_value: Any,
                 note: str | None, day: int) -> CorrectionItem:
    item = db.get(CorrectionItem, item_id)
    if item is None:
        raise FlowError("更正事项不存在")
    if item.status == "released":
        raise FlowError("事项已随案正式生效，不能再核准")
    value = _validate_proposed_value(item, proposed_value)
    item.proposed_value_json = _jdump(value)
    item.status = "approved"
    item.approved_by = registrar.id
    item.approved_day = day
    item.decision_note = note or "独立教务依据课程负责人事实材料核准拟更正值"
    _log(db, registrar.id, "correction_item_approved",
         f"事项 {item.item_no}（{item.course_code}）核准拟值 {value}；"
         "核准值在发布前仅为预览，不直接改写 GPA", item.student_id, day)
    db.flush()
    return item


def reject_item(db: Session, registrar: User, item_id: int, *, note: str,
               day: int) -> CorrectionItem:
    item = db.get(CorrectionItem, item_id)
    if item is None:
        raise FlowError("更正事项不存在")
    if not note:
        raise FlowError("驳回必须写明理由（具体事实或材料缺口）")
    item.status = "rejected"
    item.approved_by = registrar.id
    item.approved_day = day
    item.decision_note = note
    _log(db, registrar.id, "correction_item_rejected",
         f"事项 {item.item_no}（{item.course_code}）驳回：{note}", item.student_id, day)
    db.flush()
    return item


# --------------------------------------------------------------------------- #
# Preview (explicitly non-formal)
# --------------------------------------------------------------------------- #
def _virtual_views_for_case(db: Session, case: CorrectionCase, *, scope: str) -> dict[int, list[AttemptView]]:
    """Build projected views after the case's proposed changes WITHOUT writing.

    scope='approved' projects only registrar-approved items (the day-1 state
    where A is approved and B is still pending); scope='all' projects every
    item that has a usable proposed/requested value."""
    items = list(db.scalars(
        select(CorrectionItem).where(CorrectionItem.case_id == case.id)
        .order_by(CorrectionItem.id)
    ).all())
    by_student: dict[int, list[AttemptView]] = {}
    for it in items:
        if scope == "approved":
            if it.status != "approved" or not it.proposed_value_json:
                continue
            value = _jload(it.proposed_value_json, {})
        else:
            value = _jload(it.proposed_value_json) or _jload(it.requested_value_json)
            if not value:
                continue
        views = by_student.setdefault(it.student_id, load_views(db, it.student_id))
        _project_one(views, it, value, virtual=True)
        # attribution redistribution may move the row to another student
        new_sid = value.get("new_student_id") if isinstance(value, dict) else None
        if new_sid and int(new_sid) != it.student_id:
            target = db.get(Attempt, it.target_attempt_id) if it.target_attempt_id else None
            if target is not None:
                other = by_student.setdefault(int(new_sid), load_views(db, int(new_sid)))
                other.append(AttemptView(
                    id=None, student_id=int(new_sid),
                    course_code=value.get("new_course_code") or target.course_code,
                    course_name=target.course_name, credits=target.credits,
                    term=target.term, term_order=target.term_order,
                    attempt_no=target.attempt_no,
                    score=value.get("score", target.score),
                    attendance_state=STATE_GRADED, is_virtual=True,
                    correction_item_id=it.id, source="correction-preview",
                ))
    return by_student


def _project_one(views: list[AttemptView], item: CorrectionItem, value: dict,
                 *, virtual: bool) -> None:
    target_id = item.target_attempt_id
    target_view = next((v for v in views if v.id == target_id), None)
    if item.issue_type == "attempt_revocation":
        if target_view is not None:
            target_view.lifecycle = "revoked"
        return
    if item.issue_type == "withdrawal_fix":
        if target_view is not None:
            target_view.lifecycle = "superseded"
            views.append(AttemptView(
                id=None, student_id=item.student_id, course_code=item.course_code,
                course_name=target_view.course_name if target_view else item.course_code,
                credits=target_view.credits if target_view else 0,
                term=target_view.term if target_view else "",
                term_order=target_view.term_order if target_view else 0,
                attempt_no=target_view.attempt_no if target_view else 1,
                score=None, attendance_state="withdrawn", lifecycle="active",
                is_virtual=virtual, correction_item_id=item.id,
                source="correction-preview",
            ))
        return
    # score / attribution correction
    new_score = int(value["score"])
    if target_view is not None:
        target_view.lifecycle = "superseded"
        views.append(AttemptView(
            id=None, student_id=item.student_id,
            course_code=value.get("new_course_code") or item.course_code,
            course_name=target_view.course_name, credits=target_view.credits,
            term=target_view.term, term_order=target_view.term_order,
            attempt_no=target_view.attempt_no, score=new_score,
            attendance_state=STATE_GRADED, lifecycle="active",
            is_virtual=virtual, correction_item_id=item.id,
            source="correction-preview",
        ))
    else:
        views.append(AttemptView(
            id=None, student_id=item.student_id, course_code=item.course_code,
            course_name=item.course_code, credits=int(value.get("credits", 0)),
            term=str(value.get("term", "")), term_order=int(value.get("term_order", 0)),
            attempt_no=int(value.get("attempt_no", 1)), score=new_score,
            is_virtual=virtual, correction_item_id=item.id,
            source="correction-preview",
        ))


def preview_case(db: Session, case_id: int, scope: str = "approved") -> dict[str, Any]:
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise FlowError("更正案不存在")
    if scope not in ("approved", "all"):
        raise FlowError("预览范围只能是 approved 或 all")
    projected = _virtual_views_for_case(db, case, scope=scope)
    students: list[dict[str, Any]] = []
    for sid, views in projected.items():
        snap = compute_snapshot(views, case.policy)
        payload = snap.to_payload()
        payload["payload_hash"] = docsvc.canonical_hash(payload)
        students.append({
            "student_id": sid,
            "student_name": (db.get(User, sid).display_name if db.get(User, sid) else f"#{sid}"),
            "snapshot": payload,
            "preview_html": docsvc.render_transcript_html(
                doc_no="", verify_code="",
                student_name=(db.get(User, sid).display_name or ""),
                student_username=(db.get(User, sid).username or ""),
                snapshot=payload, issued_day=case.created_day,
                effective_day=case.created_day, kind="formal",
                pending_items=[], case_info=None, preview=True,
            ),
        })
    return {
        "case_id": case.id, "case_no": case.case_no, "scope": scope,
        "preview_only": True,
        "warning": "预览稿含拟更正值，尚未正式生效；不得作为正式成绩单或成绩登记依据。",
        "policy": case.policy, "students": students,
    }


# --------------------------------------------------------------------------- #
# Splitting unresolved items into another case / day-4 handling
# --------------------------------------------------------------------------- #
def _case_items(db: Session, case_id: int) -> list[CorrectionItem]:
    return list(db.scalars(
        select(CorrectionItem).where(CorrectionItem.case_id == case_id)
        .order_by(CorrectionItem.id)
    ).all())


def split_items(db: Session, actor: User, case_id: int, item_ids: list[int],
                reason: str, day: int, *, new_title: str | None = None) -> CorrectionCase:
    """Move unresolved items out of a case into a new bounded case.

    Released items can never be moved (what has taken effect cannot be
    undone as if it never happened). Linked groups move as a whole so a
    dependency group is never split across release boundaries."""
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise FlowError("更正案不存在")
    if case.status == "released":
        raise FlowError("本案已正式发布；已生效事项不能移出，未决事项请另立新案")
    if not reason or not reason.strip():
        raise FlowError("移出另案必须填写理由")
    wanted = set(item_ids)
    items = _case_items(db, case_id)
    by_id = {it.id: it for it in items}
    missing = wanted - set(by_id)
    if missing:
        raise FlowError(f"事项 {sorted(missing)} 不属于本案")
    for iid in wanted:
        it = by_id[iid]
        if it.status == "released":
            raise FlowError(f"事项 {it.item_no} 已正式生效，不能移出")
    # Expand to whole linked groups.
    move_ids: set[int] = set(wanted)
    for it in items:
        if it.id in wanted and it.group_id:
            for mate in items:
                if mate.group_id == it.group_id:
                    move_ids.add(mate.id)
    moving = [by_id[i] for i in sorted(move_ids)]
    if not moving:
        raise FlowError("没有可移出的事项")

    new_case = CorrectionCase(
        case_no=_code("CC", db, CorrectionCase),
        title=new_title or f"{case.title} — 未明事项另案",
        primary_student_id=case.primary_student_id, policy=case.policy,
        release_protocol="bundled_case", status="open",
        created_by=actor.id, created_day=day,
        deadline_day=None, moved_from_case_id=case.id,
    )
    db.add(new_case)
    db.flush()
    # Move groups that belong exclusively to moved items.
    moved_group_ids = {it.group_id for it in moving if it.group_id}
    for gid in moved_group_ids:
        g = db.get(CorrectionGroup, gid)
        if g is not None:
            g.case_id = new_case.id
    for it in moving:
        it.case_id = new_case.id
        it.moved_from_case_id = case.id
        if it.status in ("approved", "fact_provided"):
            # A moved item returns to an open handling state in the new case
            # but keeps its materials/approval record; registrar re-confirms
            # in the new boundary before release.
            it.status = "submitted" if it.status == "fact_provided" else "approved"
    case.split_to_case_id = new_case.id
    _log(db, actor.id, "correction_items_split",
         f"案 {case.case_no} 将 {len(moving)} 个事项（含关联组整体）移至新案 {new_case.case_no}；理由：{reason}",
         case.primary_student_id, day)
    db.flush()
    return new_case


def day4_check(db: Session, case_id: int, day: int) -> dict[str, Any]:
    """Material-completeness review at/after the deadline. Returns the blocking
    items and records a prompt when an item lacks sufficient evidence."""
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise FlowError("更正案不存在")
    items = _case_items(db, case_id)
    blocking = [it for it in items if it.status not in ("approved", "released", "moved_out")]
    approved = [it for it in items if it.status == "approved"]
    overdue = case.deadline_day is not None and day >= case.deadline_day
    insufficient = [
        {"id": it.id, "item_no": it.item_no, "course_code": it.course_code,
         "status": it.status, "claim": it.claim}
        for it in blocking
        if it.status in ("submitted", "fact_provided", "evidence_insufficient", "disputed", "supplementing", "rejected")
    ]
    if overdue and insufficient and case.prompt_state == "none":
        case.prompt_state = "prompted"
        case.prompt_day = day
        case.prompt_note = (
            f"第{day}日材料齐备检查：{len(insufficient)} 个事项证据不足/未结；"
            "请学生确认是否将未明项另案并发布已准范围；学生未确认前本案保持未完成。"
        )
        _log(db, case.created_by, "case_day4_prompt", case.prompt_note,
             case.primary_student_id, day)
    db.flush()
    return {
        "case": case_to_dict(db, case),
        "overdue": overdue,
        "deadline_day": case.deadline_day,
        "approved_items": [it.id for it in approved],
        "blocking_items": insufficient,
        "prompt": case.prompt_note,
        "next_action": (
            "学生可确认 split_release（未明项另案、发布已准范围）或 keep_waiting（保未完成继续补证）"
            if insufficient else "全部事项已核准，可直接发布"
        ),
    }


def confirm_partial_release(db: Session, actor: User, case_id: int, *,
                            decision: str, item_ids: list[int] | None,
                            reason: str | None, day: int) -> dict[str, Any]:
    """Student's day-4 choice.

    * ``split_release``: move the unresolved items (whole groups) to a new
      case with the stated reason, then release the approved scope now.
    * ``keep_waiting``: record that the student keeps the case incomplete;
      nothing is released and the deadline-not-met state stays visible.
    """
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise FlowError("更正案不存在")
    if decision == "keep_waiting":
        case.prompt_state = "student_keep_waiting"
        case.prompt_day = day
        case.prompt_note = (
            f"第{day}日学生选择保未完成、继续补证；期限未达/事项未结，"
            "系统不默认放弃，已核准事项也不提前生效。"
        )
        _log(db, actor.id, "case_keep_waiting", case.prompt_note,
             case.primary_student_id, day)
        db.flush()
        return {"decision": "keep_waiting", "case": case_to_dict(db, case), "release": None}
    if decision != "split_release":
        raise FlowError("decision 必须是 split_release 或 keep_waiting")
    items = _case_items(db, case_id)
    unresolved = [it for it in items if it.status not in ("approved", "released")]
    move_ids = item_ids or [it.id for it in unresolved]
    if not move_ids:
        raise FlowError("没有需要另案的未明事项")
    new_case = split_items(db, actor, case_id, move_ids,
                           reason or "第4日证据不足，学生确认将未明项另案", day)
    case.prompt_state = "student_split_confirmed"
    case.prompt_day = day
    case.prompt_note = f"第{day}日学生确认未明项另案 {new_case.case_no}，发布已准范围"
    db.flush()
    release = release_case(db, actor, case_id, day=day)
    return {"decision": "split_release", "new_case": case_to_dict(db, new_case),
            "case": case_to_dict(db, case), "release": release}


# --------------------------------------------------------------------------- #
# Atomic release + document issuance
# --------------------------------------------------------------------------- #
def _release_blockers(db: Session, case: CorrectionCase) -> list[str]:
    items = _case_items(db, case.id)
    blockers: list[str] = []
    active = [it for it in items if it.status != "moved_out"]
    if not active:
        return ["本案没有可发布事项"]
    for it in active:
        if it.status != "approved":
            blockers.append(f"事项 {it.item_no}（{it.course_code}）状态为 {it.status}，尚未经独立教务核准")
        elif not it.proposed_value_json:
            blockers.append(f"事项 {it.item_no} 已核准但缺少拟更正值")
    # Linked groups must be wholly approved.
    groups = list(db.scalars(
        select(CorrectionGroup).where(CorrectionGroup.case_id == case.id)
    ).all())
    for g in groups:
        mates = [it for it in active if it.group_id == g.id]
        bad = [it.item_no for it in mates if it.status != "approved"]
        if bad:
            blockers.append(f"关联组 {g.group_no} 不可拆：{', '.join(bad)} 尚未全部核准，禁止部分发布")
    if not any(it.status == "approved" for it in active):
        blockers.append("本案没有任何已核准事项")
    return blockers


def _apply_item(db: Session, item: CorrectionItem, day: int, case_no: str) -> None:
    value = _jload(item.proposed_value_json, {}) or {}
    target = db.get(Attempt, item.target_attempt_id) if item.target_attempt_id else None

    if item.issue_type == "attempt_revocation":
        if target is None:
            raise FlowError(f"事项 {item.item_no} 缺少目标尝试，无法撤销")
        target.lifecycle = "revoked"
        target.note = (target.note or "") + (
            f" | 第{day}日经案 {case_no} 核准撤销该采用尝试；政策回用合法上一尝试")
        db.add(AuditLog(actor_id=item.approved_by or 0, student_id=item.student_id,
                        day=day, action="attempt_revoked",
                        detail=f"{item.course_code} 尝试 #{target.id}（{target.term} 第{target.attempt_no}序 "
                               f"{target.score}分）被正式撤销，原件保留"))
        return

    if item.issue_type == "withdrawal_fix":
        if target is None:
            raise FlowError(f"事项 {item.item_no} 缺少目标尝试")
        target.lifecycle = "superseded"
        target.note = (target.note or "") + f" | 第{day}日更正为批准退课（原误计为 {target.score} 分）"
        db.flush()
        new_row = Attempt(
            student_id=target.student_id, course_code=target.course_code,
            course_name=target.course_name, credits=target.credits, term=target.term,
            term_order=target.term_order, attempt_no=target.attempt_no, score=None,
            attendance_state="withdrawn", lifecycle="active", recorded_day=day,
            exam_session=target.exam_session, source="correction",
            correction_item_id=item.id, correction_of_id=target.id,
            note=f"退课更正生效（原尝试 #{target.id} 误计零分）",
        )
        db.add(new_row)
        db.flush()
        return

    # score_correction / attribution_swap
    new_score = int(value["score"])
    new_student_id = int(value["new_student_id"]) if value.get("new_student_id") else item.student_id
    new_course = value.get("new_course_code") or item.course_code
    if target is not None:
        target.lifecycle = "superseded"
        target.note = (target.note or "") + (
            f" | 第{day}日经案 {case_no} 核准更正：{target.score}→{new_score}（原尝试保留）")
        db.flush()
        new_row = Attempt(
            student_id=new_student_id, course_code=new_course,
            course_name=target.course_name, credits=target.credits, term=target.term,
            term_order=target.term_order, attempt_no=target.attempt_no, score=new_score,
            attendance_state=STATE_GRADED, lifecycle="active", recorded_day=day,
            exam_session=target.exam_session, source="correction",
            correction_item_id=item.id, correction_of_id=target.id,
            note=f"正式更正后尝试（原尝试 #{target.id}）",
        )
    else:
        new_row = Attempt(
            student_id=new_student_id, course_code=new_course, course_name="",
            credits=int(value.get("credits", 1)), term=str(value.get("term", "")),
            term_order=int(value.get("term_order", 0)),
            attempt_no=int(value.get("attempt_no", 1)), score=new_score,
            attendance_state=STATE_GRADED, lifecycle="active", recorded_day=day,
            source="correction", correction_item_id=item.id,
            note=f"更正案 {case_no} 新增尝试",
        )
    db.add(new_row)
    db.flush()
    db.add(AuditLog(actor_id=item.approved_by or 0, student_id=item.student_id,
                    day=day, action="attempt_corrected_effective",
                    detail=f"{new_course} 正式更正值 {new_score} 分生效（事项 {item.item_no}，案 {case_no}）"))


def _pending_items_for_student(db: Session, student_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(CorrectionItem, CorrectionCase).join(
            CorrectionCase, CorrectionItem.case_id == CorrectionCase.id
        ).where(
            CorrectionItem.student_id == student_id,
            CorrectionCase.status == "open",
            CorrectionItem.status.notin_(["released", "moved_out"]),
        ).order_by(CorrectionItem.id)
    ).all()
    out = []
    for it, case in rows:
        group = db.get(CorrectionGroup, it.group_id) if it.group_id else None
        out.append({
            "item_no": f"{case.case_no}/{it.item_no}",
            "course_code": it.course_code,
            "issue_type": it.issue_type,
            "status": it.status,
            "summary": it.claim,
            "group_no": group.group_no if group else None,
            "case_no": case.case_no,
        })
    return out


def issue_document(
    db: Session, *, student: User, policy: str, day: int, kind: str = "formal",
    case: CorrectionCase | None = None, pending_items: list[dict[str, Any]] | None = None,
    replaces: TranscriptDocument | None = None, note: str | None = None,
) -> TranscriptDocument:
    """Compute the current snapshot and freeze an immutable HTML document."""
    if policy not in POLICIES:
        raise FlowError(f"未知政策 {policy}")
    views = load_views(db, student.id)
    snap = compute_snapshot(views, policy).to_payload()
    payload_hash = docsvc.canonical_hash(snap)
    snap["payload_hash"] = payload_hash

    seq = int(db.scalar(
        select(func.coalesce(func.max(TranscriptDocument.sequence_no), 0))
        .where(TranscriptDocument.student_id == student.id)
    ) or 0) + 1
    doc_id_hint = _next_id(db, TranscriptDocument)
    doc_no = f"TR-DEMO-{doc_id_hint:04d}"
    verify_code = _verify_code()
    issued_at = datetime.now(timezone.utc)
    pending = pending_items or _pending_items_for_student(db, student.id)

    replaces_info = None
    if replaces is not None:
        old_snap = _jload(replaces.snapshot_json, {})
        replaces_info = {
            "doc_no": replaces.doc_no, "issued_day": replaces.issued_day,
            "gpa_display": old_snap.get("totals", {}).get("gpa_display"),
        }

    case_info = None
    if case is not None:
        case_info = {"case_no": case.case_no, "title": case.title}

    html = docsvc.render_transcript_html(
        doc_no=doc_no, verify_code=verify_code,
        student_name=student.display_name, student_username=student.username,
        snapshot=snap, issued_day=day, issued_at=issued_at, effective_day=day,
        kind=kind if kind in ("formal", "stage_formal") else "formal",
        pending_items=pending, replaces=replaces_info, case_info=case_info,
    )
    doc = TranscriptDocument(
        doc_no=doc_no, verify_code=verify_code, student_id=student.id,
        case_id=case.id if case else None, kind=kind, policy=policy,
        status="current", sequence_no=seq,
        snapshot_json=_jdump(snap), html_text=html,
        payload_hash=payload_hash, content_hash=docsvc.html_hash(html),
        issued_day=day, issued_at=issued_at, effective_day=day,
        pending_json=_jdump(pending),
        replaces_doc_id=replaces.id if replaces else None, note=note,
    )
    db.add(doc)
    db.flush()
    if replaces is not None:
        replaces.status = "superseded"
        replaces.replaced_by_doc_id = doc.id
    return doc


def release_case(db: Session, registrar: User | None, case_id: int, *, day: int) -> dict[str, Any]:
    case = db.get(CorrectionCase, case_id)
    if case is None:
        raise FlowError("更正案不存在")
    if case.status == "released":
        raise FlowError(f"案 {case.case_no} 已发布，不能重复发布")
    blockers = _release_blockers(db, case)
    if blockers:
        raise FlowError("发布条件不满足：" + "；".join(blockers))

    items = _case_items(db, case_id)
    released_items = [it for it in items if it.status == "approved"]
    affected_student_ids = sorted({it.student_id for it in released_items})
    affected_codes = sorted({it.course_code for it in released_items})

    # Before-state totals for the impact record (computed before any mutation).
    before: dict[int, dict[str, Any]] = {}
    for sid in affected_student_ids:
        s = compute_snapshot(load_views(db, sid), case.policy)
        before[sid] = {"earned": s.earned_credits, "counted": s.counted_credits,
                       "num": s.points_num, "den": s.points_den,
                       "gpa": s.gpa_text}

    # Atomic application of every approved item (groups land together here).
    for it in released_items:
        _apply_item(db, it, day, case.case_no)

    case.status = "released"
    case.released_day = day
    case.released_at = datetime.now(timezone.utc)

    documents: list[TranscriptDocument] = []
    impact_rows: list[dict[str, Any]] = []
    for sid in affected_student_ids:
        student = db.get(User, sid)
        assert student is not None
        # The latest sheet for this student is the one this release replaces.
        prev = db.scalars(
            select(TranscriptDocument)
            .where(TranscriptDocument.student_id == sid,
                   TranscriptDocument.status.in_(["current", "pending_correction"]))
            .order_by(TranscriptDocument.sequence_no.desc(), TranscriptDocument.id.desc())
        ).first()
        pending = _pending_items_for_student(db, sid)
        doc = issue_document(
            db, student=student, policy=case.policy, day=day, kind="formal",
            case=case, pending_items=pending, replaces=prev,
            note=f"成案 {case.case_no} 齐核后一次正式生效签发",
        )
        documents.append(doc)
        for it in released_items:
            if it.student_id == sid:
                it.status = "released"
                it.released_doc_id = doc.id
        after_snap = compute_snapshot(load_views(db, sid), case.policy)
        b = before[sid]
        impact_rows.append({
            "student_id": sid,
            "student_name": student.display_name,
            "before": b,
            "after": {"earned": after_snap.earned_credits,
                      "counted": after_snap.counted_credits,
                      "num": after_snap.points_num, "den": after_snap.points_den,
                      "gpa": after_snap.gpa_text},
            "doc_no": doc.doc_no,
            "removed_or_changed": [
                {
                    "course_code": l.course_code, "score": l.score,
                    "credits": l.credits, "earned": l.earned,
                }
                for l in after_snap.lines
            ],
        })
        # Main-task pre-audit integration: formal effectiveness is the only
        # thing that updates earned credits / audit basis. Open a concrete
        # correction todo and void any confirmed formal pre-review that relied
        # on the changed courses (original evidence is preserved).
        detail = (
            f"成案 {case.case_no} 成绩单更正正式生效（第{day}日，单据 {doc.doc_no}）："
            f"已获学分 {b['earned']}→{after_snap.earned_credits}，"
            f"GPA {b['gpa'] or '无可计GPA'}→{after_snap.gpa_text or '无可计GPA'}；"
            f"涉及课程 {','.join(affected_codes)}。预审须按新采用成绩撤掉失效采用并列具体缺口。"
        )
        db.add(CorrectionTodo(
            student_id=sid, review_id=None, kind="transcript_correction",
            detail=detail, status="open", created_day=day,
        ))
        for code in affected_codes:
            _void_related_formal_reviews(db, sid, code, day, case.case_no)
        _log(db, registrar.id if registrar else case.created_by,
             "case_released",
             f"成案 {case.case_no} 原子发布：{len(released_items)} 事项、"
             f"{len(documents)} 份完整成绩单 {[d.doc_no for d in documents]}；{detail}",
             sid, day)

    case.release_note = (
        f"第{day}日齐核发布：{len(released_items)} 个事项一次生效，"
        f"签发 {len(documents)} 份完整成绩单；关联组均原子处理。"
    )
    db.flush()
    return {
        "case": case_to_dict(db, case),
        "documents": [document_to_dict(db, d) for d in documents],
        "impact": impact_rows,
    }


def _void_related_formal_reviews(db: Session, student_id: int, course_code: str,
                                 day: int, case_no: str) -> None:
    """Mirror the baseline basis-void rule for the transcript domain: a
    confirmed formal pre-review that used the changed course keeps its
    original allocation but is flagged and gets a correction todo."""
    reviews = list(db.scalars(
        select(FormalReview).where(FormalReview.student_id == student_id)
    ).all())
    for rv in reviews:
        uses = False
        if rv.allocation_json:
            try:
                alloc = json.loads(rv.allocation_json)
                uses = any(course_code in e.get("course_codes", []) for e in alloc)
            except json.JSONDecodeError:
                uses = False
        if not uses:
            continue
        if rv.status == "confirmed":
            rv.status = "issued_basis_void"
            rv.basis_voided_day = day
            db.add(CorrectionTodo(
                student_id=student_id, review_id=rv.id, kind="grade_correction",
                detail=f"已发正式预审 #{rv.id} 原分配保留；成案 {case_no} 中课程 {course_code} "
                       f"更正已正式生效，须另开更正复核，保原证据",
                created_day=day,
            ))
        elif rv.status == "draft":
            rv.result_note = (rv.result_note or "") + (
                f" | 第{day}日成案 {case_no}：课程 {course_code} 成绩已正式更正，依据更新")


def issue_current(db: Session, actor: User, student_id: int, policy: str | None,
                  day: int) -> TranscriptDocument:
    student = db.get(User, student_id)
    if student is None or student.role != "student":
        raise FlowError("学生不存在")
    prof = get_profile(db, student_id)
    used = policy or prof.gpa_policy
    prev = db.scalars(
        select(TranscriptDocument)
        .where(TranscriptDocument.student_id == student_id,
               TranscriptDocument.status.in_(["current", "pending_correction"]))
        .order_by(TranscriptDocument.sequence_no.desc(), TranscriptDocument.id.desc())
    ).first()
    doc = issue_document(db, student=student, policy=used, day=day, kind="formal",
                         replaces=prev if prev and prev.status == "current" else None,
                         note="教务按当前有效尝试签发的完整成绩单")
    if prev is not None and prev.id != doc.id and prev.status == "pending_correction":
        # A manual current issuance while cases are open keeps the old flagged
        # sheet in the chain but the new sheet carries the pending list.
        pass
    _log(db, actor.id, "transcript_issued",
         f"为 {student.display_name} 签发当前完整成绩单 {doc.doc_no}（政策 {used}）",
         student_id, day)
    db.flush()
    return doc


# --------------------------------------------------------------------------- #
# Pre-audit impact (main task integration view)
# --------------------------------------------------------------------------- #
def preaudit_impact(db: Session, student_id: int, policy: str | None = None) -> dict[str, Any]:
    student = db.get(User, student_id)
    if student is None:
        raise FlowError("学生不存在")
    prof = get_profile(db, student_id)
    used = policy or prof.gpa_policy
    snap = compute_snapshot(load_views(db, student_id), used)
    payload = snap.to_payload()

    open_cases = list(db.scalars(
        select(CorrectionCase).where(CorrectionCase.primary_student_id == student_id,
                                     CorrectionCase.status == "open")
        .order_by(CorrectionCase.id)
    ).all())
    case_views = []
    preview_totals: dict[str, Any] | None = None
    for c in open_cases:
        detail = case_to_dict(db, c)
        case_views.append(detail)
    # Approved-but-unreleased proposals are preview-only and never move the
    # audit basis.
    projected = _virtual_views_for_case_safe(db, open_cases, used)
    if projected is not None:
        preview_totals = projected.to_payload()["totals"]

    reviews = list(db.scalars(
        select(FormalReview).where(FormalReview.student_id == student_id)
        .order_by(FormalReview.id.desc())
    ).all())
    todos = list(db.scalars(
        select(CorrectionTodo).where(CorrectionTodo.student_id == student_id)
        .order_by(CorrectionTodo.id.desc())
    ).all())
    docs = list(db.scalars(
        select(TranscriptDocument).where(TranscriptDocument.student_id == student_id)
        .order_by(TranscriptDocument.sequence_no.desc())
    ).all())

    gap = max(0, prof.required_credits - snap.earned_credits)
    return {
        "student_id": student_id,
        "student_name": student.display_name,
        "policy": used,
        "policy_label": POLICIES[used]["label"],
        "required_credits": prof.required_credits,
        "current": payload,
        "earned_credit_gap": gap,
        "gap_reasons": [
            {
                "course_code": l.course_code, "course_name": l.course_name,
                "credits": l.credits, "score": l.score,
                "reason": "成绩未满60，未通过：计 GPA 分母但不增加已获学分"
                if not l.earned else "已通过并计入已获学分",
            }
            for l in snap.lines if not l.earned
        ] + [
            {"course_code": e.course_code, "course_name": e.course_name,
             "credits": e.credits, "score": e.score,
             "reason": e.reason}
            for e in snap.excluded if e.attendance_state == "withdrawn"
        ],
        "preview_only_totals": preview_totals,
        "open_cases": case_views,
        "formal_reviews": [
            {"id": r.id, "status": r.status, "created_day": r.created_day,
             "confirmed_day": r.confirmed_day, "basis_voided_day": r.basis_voided_day,
             "result_note": r.result_note}
            for r in reviews
        ],
        "correction_todos": [
            {"id": t.id, "kind": t.kind, "detail": t.detail, "status": t.status,
             "created_day": t.created_day}
            for t in todos[:20]
        ],
        "documents": [document_to_dict(db, d) for d in docs[:10]],
        "statement": (
            f"正式已获学分 {snap.earned_credits} / 要求 {prof.required_credits}，"
            f"缺口 {gap} 学分；拟值在正式发布前不更新预审依据，学生不会因拟值提前通过。"
        ),
    }


def _virtual_views_for_case_safe(db: Session, open_cases: list[CorrectionCase],
                                 policy: str):
    """Project ALL approved-but-unreleased items across the student's open
    cases into one snapshot (preview only)."""
    if not open_cases:
        return None
    sid = open_cases[0].primary_student_id
    views = load_views(db, sid)
    touched = False
    for c in open_cases:
        items = _case_items(db, c.id)
        for it in items:
            if it.status == "approved" and it.proposed_value_json:
                value = _jload(it.proposed_value_json, {})
                _project_one(views, it, value, virtual=True)
                touched = True
    if not touched:
        return None
    return compute_snapshot(views, policy)


# --------------------------------------------------------------------------- #
# Verification terminal + local inbox registration
# --------------------------------------------------------------------------- #
def verify_lookup(db: Session, code: str) -> dict[str, Any]:
    code = code.strip()
    doc = db.scalars(
        select(TranscriptDocument).where(
            (TranscriptDocument.verify_code == code) | (TranscriptDocument.doc_no == code)
        )
    ).first()
    if doc is not None:
        stored = _jload(doc.snapshot_json, {})
        base = {k: v for k, v in stored.items() if k != "payload_hash"}
        hash_ok = doc.payload_hash == docsvc.canonical_hash(base)
        result = {
            "found": True, "channel": "issued_document",
            "code": code, "doc": document_to_dict(db, doc),
            "hash_ok": hash_ok,
            "lifecycle": _lifecycle_text(doc),
        }
        chain = []
        cur = doc
        seen = set()
        while cur is not None and cur.replaces_doc_id and cur.id not in seen:
            seen.add(cur.id)
            prev = db.get(TranscriptDocument, cur.replaces_doc_id)
            if prev is None:
                break
            chain.append({"doc_no": prev.doc_no, "verify_code": prev.verify_code,
                          "status": prev.status, "issued_day": prev.issued_day})
            cur = prev
        result["replaces_chain"] = chain
        next_doc = db.get(TranscriptDocument, doc.replaced_by_doc_id) if doc.replaced_by_doc_id else None
        result["replaced_by"] = (
            {"doc_no": next_doc.doc_no, "verify_code": next_doc.verify_code,
             "issued_day": next_doc.issued_day} if next_doc else None
        )
        items = list(db.scalars(
            select(InboxItem).where(InboxItem.doc_id == doc.id)
        ).all())
        result["inbox_items"] = [inbox_item_to_dict(db, i) for i in items]
        return result

    item = db.scalars(
        select(InboxItem).where(
            (InboxItem.receipt_no == code)
            | (InboxItem.external_doc_no == code)
        )
    ).first()
    if item is not None:
        return {
            "found": True, "channel": "inbox_bundle",
            "code": code, "inbox_item": inbox_item_to_dict(db, item),
            "hash_ok": True, "lifecycle": "收件来件（外部/阶段单）",
        }
    return {"found": False, "code": code, "message": "未找到对应核验码或单号"}


def _lifecycle_text(doc: TranscriptDocument) -> str:
    if doc.status == "current":
        pending = _jload(doc.pending_json, [])
        return "当前有效正式单" + ("（含未决事项，见 pending）" if pending else "")
    if doc.status == "pending_correction":
        return "旧单存在已知更正问题、本案未结：不得作为当前无异议结论证明"
    if doc.status == "superseded":
        return f"已被 {doc.replaced_by_doc_id and '新单'} 替代，历史原件只读可验"
    return doc.status


def get_verifiable_html(db: Session, code: str) -> tuple[str, str] | None:
    doc = db.scalars(
        select(TranscriptDocument).where(
            (TranscriptDocument.verify_code == code) | (TranscriptDocument.doc_no == code)
        )
    ).first()
    if doc is not None:
        return doc.html_text, "text/html; charset=utf-8"
    item = db.scalars(
        select(InboxItem).where(
            (InboxItem.receipt_no == code) | (InboxItem.external_doc_no == code)
        )
    ).first()
    if item is not None and item.html_text:
        return item.html_text, "text/html; charset=utf-8"
    return None


def intake_bundle(db: Session, clerk: User, bundle: dict[str, Any], day: int) -> InboxItem:
    """Receive an immutable document bundle at the local terminal.

    Used both for internal documents (``doc_id``) and for external/stage
    formal slips recognised under the per-course route (e.g. a day-1 sheet
    showing GPA 2.60 with B still pending)."""
    doc_id = bundle.get("doc_id")
    doc = db.get(TranscriptDocument, doc_id) if doc_id else None
    snapshot = bundle.get("snapshot") or (_jload(doc.snapshot_json, {}) if doc else {})
    html = bundle.get("html") or (doc.html_text if doc else "")
    if not html:
        raise FlowError("来件必须包含 HTML 文档内容")
    pending = bundle.get("pending_items") or (_jload(doc.pending_json, []) if doc else [])
    item = InboxItem(
        receipt_no=_code("RCV", db, InboxItem),
        source="internal" if doc is not None else "external",
        doc_id=doc.id if doc else None,
        external_doc_no=bundle.get("external_doc_no") or (doc.doc_no if doc else None),
        student_id=bundle.get("student_id") or (doc.student_id if doc else None),
        student_name=bundle.get("student_name") or (
            db.get(User, doc.student_id).display_name if doc else ""),
        policy=bundle.get("policy") or (doc.policy if doc else None),
        kind=bundle.get("kind", "stage_formal" if bundle.get("stage") else "formal"),
        issued_day=bundle.get("issued_day", doc.issued_day if doc else day),
        pending_json=_jdump(pending), snapshot_json=_jdump(snapshot),
        html_text=html, payload_hash=docsvc.canonical_hash(snapshot) if snapshot else "",
        received_by=clerk.id, received_day=day,
    )
    db.add(item)
    _log(db, clerk.id, "inbox_intake",
         f"收件登记来件 {item.receipt_no}（{item.external_doc_no}，{item.kind}）",
         item.student_id, day)
    db.flush()
    return item


def inbox_item_to_dict(db: Session, item: InboxItem) -> dict[str, Any]:
    regs = list(db.scalars(
        select(InboxRegistration).where(InboxRegistration.inbox_item_id == item.id)
        .order_by(InboxRegistration.id)
    ).all())
    return {
        "id": item.id, "receipt_no": item.receipt_no, "source": item.source,
        "doc_id": item.doc_id, "external_doc_no": item.external_doc_no,
        "student_id": item.student_id, "student_name": item.student_name,
        "policy": item.policy, "kind": item.kind, "issued_day": item.issued_day,
        "pending": _jload(item.pending_json, []),
        "snapshot": _jload(item.snapshot_json, {}),
        "payload_hash": item.payload_hash, "received_day": item.received_day,
        "registrations": [registration_to_dict(r) for r in regs],
    }


def register_document(db: Session, clerk: User, *, inbox_item_id: int | None = None,
                       doc_id: int | None = None, recipient: str, day: int,
                       note: str | None = None) -> InboxRegistration:
    if not recipient or not recipient.strip():
        raise FlowError("收件方名称必填")
    item: InboxItem | None = None
    if inbox_item_id:
        item = db.get(InboxItem, inbox_item_id)
    elif doc_id:
        doc = db.get(TranscriptDocument, doc_id)
        if doc is None:
            raise FlowError("单据不存在")
        item = InboxItem(
            receipt_no=_code("RCV", db, InboxItem), source="internal", doc_id=doc.id,
            external_doc_no=doc.doc_no, student_id=doc.student_id,
            student_name=db.get(User, doc.student_id).display_name,
            policy=doc.policy, kind=doc.kind, issued_day=doc.issued_day,
            pending_json=doc.pending_json, snapshot_json=doc.snapshot_json,
            html_text=doc.html_text, payload_hash=doc.payload_hash,
            received_by=clerk.id, received_day=day,
        )
        db.add(item)
        db.flush()
    if item is None:
        raise FlowError("必须提供 inbox_item_id 或 doc_id")
    snap = _jload(item.snapshot_json, {})
    totals = snap.get("totals", {})
    reg = InboxRegistration(
        reg_no=_code("REG", db, InboxRegistration), inbox_item_id=item.id,
        recipient=recipient.strip(), clerk_id=clerk.id,
        student_id=item.student_id, student_name=item.student_name,
        gpa_display=totals.get("gpa_display"),
        earned_credits=totals.get("earned_credits"),
        state="registered", note=note, registered_day=day,
    )
    db.add(reg)
    db.flush()
    db.add(InboxReceipt(
        receipt_no=_code("RCP", db, InboxReceipt), registration_id=reg.id,
        action="register", actor_id=clerk.id, day=day,
        detail=f"收件方 {recipient} 登记 {item.external_doc_no}（GPA {reg.gpa_display or '无可计GPA'}）",
    ))
    _log(db, clerk.id, "inbox_register",
         f"{recipient} 登记 {item.external_doc_no}：GPA {reg.gpa_display or '无可计GPA'}，"
         f"已获 {reg.earned_credits} 学分（登记号 {reg.reg_no}）",
         item.student_id, day)
    db.flush()
    return reg


def acknowledge_registration(db: Session, clerk: User, reg_id: int, *, day: int,
                             note: str | None = None) -> InboxRegistration:
    reg = db.get(InboxRegistration, reg_id)
    if reg is None:
        raise FlowError("收件登记不存在")
    if reg.state == "confirmed":
        raise FlowError("该登记已确认")
    item = db.get(InboxItem, reg.inbox_item_id)
    # Find the recipient's previous confirmed holding for the same student.
    prev = None
    if reg.student_id is not None:
        prev = db.scalars(
            select(InboxRegistration).where(
                InboxRegistration.recipient == reg.recipient,
                InboxRegistration.student_id == reg.student_id,
                InboxRegistration.state == "confirmed",
                InboxRegistration.id != reg.id,
            ).order_by(InboxRegistration.confirmed_day.desc(), InboxRegistration.id.desc())
        ).first()
    reg.state = "confirmed"
    reg.confirmed_day = day
    if note:
        reg.note = (reg.note or "") + f" | 确认：{note}"
    action = "confirm"
    detail = f"收件方 {reg.recipient} 确认登记 {reg.reg_no}（{reg.gpa_display or '无可计GPA'}）"
    if prev is not None:
        prev.state = "replaced"
        prev.replaced_by_id = reg.id
        reg.replaces_id = prev.id
        action = "confirm_replace"
        detail += f"；同时确认替换旧登记 {prev.reg_no}（旧值 {prev.gpa_display or '无可计GPA'} 保留不删）"
    db.add(InboxReceipt(
        receipt_no=_code("RCP", db, InboxReceipt), registration_id=reg.id,
        action=action, actor_id=clerk.id, day=day, detail=detail,
    ))
    # Acknowledging also acknowledges any notice tied to this inbox item/doc.
    notices = list(db.scalars(
        select(DeliveryNotice).where(
            DeliveryNotice.status == "sent",
            ((DeliveryNotice.inbox_item_id == reg.inbox_item_id)
             | (DeliveryNotice.doc_id == (item.doc_id if item else None))),
        )
    ).all())
    for n in notices:
        n.status = "acknowledged"
        n.acknowledged_day = day
    _log(db, clerk.id, "inbox_acknowledge", detail, reg.student_id, day)
    db.flush()
    return reg


def send_notice(db: Session, sender: User, *, doc_id: int | None,
                inbox_item_id: int | None, recipient: str, day: int) -> DeliveryNotice:
    if not recipient.strip():
        raise FlowError("通知收件方必填")
    notice = DeliveryNotice(
        notice_no=_code("NTF", db, DeliveryNotice), doc_id=doc_id,
        inbox_item_id=inbox_item_id, recipient=recipient.strip(),
        sender_id=sender.id, status="sent", day=day,
    )
    db.add(notice)
    ref = ""
    if doc_id:
        d = db.get(TranscriptDocument, doc_id)
        ref = d.doc_no if d else str(doc_id)
    elif inbox_item_id:
        i = db.get(InboxItem, inbox_item_id)
        ref = i.receipt_no if i else str(inbox_item_id)
    _log(db, sender.id, "delivery_notice_sent",
         f"向 {recipient} 发送单据通知 {ref}；通知发送不代表对方已更新登记", None, day)
    db.flush()
    return notice


def registration_to_dict(r: InboxRegistration) -> dict[str, Any]:
    return {
        "id": r.id, "reg_no": r.reg_no, "inbox_item_id": r.inbox_item_id,
        "recipient": r.recipient, "clerk_id": r.clerk_id,
        "student_id": r.student_id, "student_name": r.student_name,
        "gpa_display": r.gpa_display, "earned_credits": r.earned_credits,
        "state": r.state, "note": r.note, "registered_day": r.registered_day,
        "registered_at": r.registered_at.isoformat() if r.registered_at else None,
        "confirmed_day": r.confirmed_day, "replaces_id": r.replaces_id,
        "replaced_by_id": r.replaced_by_id,
    }


def holdings(db: Session, student_id: int | None = None,
             recipient: str | None = None) -> dict[str, Any]:
    regs = list(db.scalars(
        select(InboxRegistration).order_by(InboxRegistration.id)
    ).all())
    if student_id is not None:
        regs = [r for r in regs if r.student_id == student_id]
    if recipient:
        regs = [r for r in regs if r.recipient == recipient]
    # Current confirmed holding per (recipient, student).
    current: dict[tuple[str, int | None], InboxRegistration] = {}
    for r in regs:
        if r.state == "confirmed":
            key = (r.recipient, r.student_id)
            old = current.get(key)
            if old is None or (r.confirmed_day or 0) >= (old.confirmed_day or 0):
                current[key] = r
    return {
        "holdings": [
            {"recipient": k[0], "student_id": k[1],
             "registration": registration_to_dict(r)}
            for k, r in sorted(current.items())
        ],
        "registrations": [registration_to_dict(r) for r in regs],
        "notices": [
            {"id": n.id, "notice_no": n.notice_no, "doc_id": n.doc_id,
             "inbox_item_id": n.inbox_item_id, "recipient": n.recipient,
             "status": n.status, "day": n.day,
             "acknowledged_day": n.acknowledged_day}
            for n in db.scalars(select(DeliveryNotice).order_by(DeliveryNotice.id)).all()
        ],
        "receipts": [
            {"id": rc.id, "receipt_no": rc.receipt_no,
             "registration_id": rc.registration_id, "action": rc.action,
             "actor_id": rc.actor_id, "day": rc.day, "detail": rc.detail}
            for rc in db.scalars(select(InboxReceipt).order_by(InboxReceipt.id)).all()
        ],
    }
