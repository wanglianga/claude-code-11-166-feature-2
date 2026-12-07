"""Local receiving/verification terminal.

Public read-only verification by code/doc number (the 核验端 page may be
opened without a login). The inbox clerk role receives document bundles —
including externally issued stage formal slips that still mark pending items —
registers them as current grade records, and confirms replacements through an
immutable receipt chain. Sending a notification never updates a holding; only
an explicit acknowledgement does. The terminal never auto-issues a final
academic qualification.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require_roles
from ..database import get_db
from ..models import InboxItem, User
from ..schemas import AckIn, IntakeIn, RegisterIn
from ..services import transcript_flow as flow

verify_router = APIRouter(prefix="/api/verify", tags=["verify"])
inbox_router = APIRouter(prefix="/api/inbox", tags=["inbox"])

CLERK_ROLES = ("inbox_clerk", "registrar", "college_admin")


@verify_router.get("/docs/{code}")
def verify_doc(code: str, db: Session = Depends(get_db)):
    try:
        return flow.verify_lookup(db, code)
    except Exception as e:  # defensive: verification must not 500 on bad codes
        raise HTTPException(404, f"核验失败：{e}")


@verify_router.get("/docs/{code}/html", response_class=HTMLResponse)
def verify_doc_html(code: str, db: Session = Depends(get_db)):
    found = flow.get_verifiable_html(db, code)
    if found is None:
        raise HTTPException(404, "未找到该核验码对应的单据原件")
    html, _ctype = found
    return HTMLResponse(html)


@verify_router.post("/intake")
def intake(body: IntakeIn, db: Session = Depends(get_db),
           clerk: User = Depends(require_roles(*CLERK_ROLES))):
    try:
        item = flow.intake_bundle(db, clerk, body.model_dump(), body.day)
        db.commit()
        db.refresh(item)
        return flow.inbox_item_to_dict(db, item)
    except flow.FlowError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@inbox_router.get("/items")
def list_items(db: Session = Depends(get_db),
               _: User = Depends(require_roles(*CLERK_ROLES, "counselor"))):
    items = list(db.scalars(select(InboxItem).order_by(InboxItem.id.desc())).all())
    return [flow.inbox_item_to_dict(db, i) for i in items]


@inbox_router.post("/registrations")
def register(body: RegisterIn, db: Session = Depends(get_db),
              clerk: User = Depends(require_roles(*CLERK_ROLES))):
    try:
        reg = flow.register_document(
            db, clerk, inbox_item_id=body.inbox_item_id, doc_id=body.doc_id,
            recipient=body.recipient, day=body.day, note=body.note)
        db.commit()
        db.refresh(reg)
        return flow.registration_to_dict(reg)
    except flow.FlowError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@inbox_router.post("/registrations/{reg_id}/acknowledge")
def acknowledge(reg_id: int, body: AckIn, db: Session = Depends(get_db),
                clerk: User = Depends(require_roles(*CLERK_ROLES))):
    try:
        reg = flow.acknowledge_registration(db, clerk, reg_id, day=body.day,
                                             note=body.note)
        db.commit()
        db.refresh(reg)
        return flow.registration_to_dict(reg)
    except flow.FlowError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@inbox_router.get("/holdings")
def holdings(student_id: int | None = None, recipient: str | None = None,
             db: Session = Depends(get_db),
             _: User = Depends(require_roles(*CLERK_ROLES, "counselor",
                                             "requirement_reviewer"))):
    return flow.holdings(db, student_id=student_id, recipient=recipient)


@inbox_router.get("/receipts")
def receipts(db: Session = Depends(get_db),
             _: User = Depends(require_roles(*CLERK_ROLES))):
    return flow.holdings(db)["receipts"]
