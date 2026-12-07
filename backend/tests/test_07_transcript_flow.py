"""End-to-end tests for the transcript correction domain over the real
FastAPI app (TestClient + the seeded session DB). Dedicated students are
created per test so the exact sample arithmetic stays hermetic.

Covers the task's hard requirements:
* canonical A=3cr 60->80 / B=2cr 70->50 bundled timeline: 1.40 baseline,
  day-1 approved-A preview is only a labelled preview (2.60, no formal doc),
  day-3 one atomic release -> 1.80 with earned credits 5->3 and a concrete
  pre-audit gap;
* the inbox/verify terminal accepts a stage slip marked pending B (2.60),
  registrations go through explicit confirmation/replacement and history is
  retained (who still holds 2.60 vs who confirmed 1.80);
* indivisible linked groups (two-course swap and cross-person swap) release
  atomically;
* withdrawal mis-entered as zero leaves the GPA denominator;
* revoking the adopted A80 falls back to A60 under the same policy -> 7/5=1.40;
* day-4 insufficient evidence: student confirms split -> approved scope
  releases and the unresolved item moves to a new case; keep_waiting leaves
  the case open and blocks release;
* role separation and public verification.
"""
from __future__ import annotations

import json

from app.database import SessionLocal
from app.models import (
    Attempt,
    CorrectionTodo,
    FormalReview,
    TranscriptDocument,
    TranscriptProfile,
    User,
)
from app.services.documents import canonical_hash, render_transcript_html
from app.services.gpa import (
    AttemptView,
    POLICY_HIGHEST,
    compute_snapshot,
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _login(client, username: str) -> dict:
    r = client.post("/api/auth/login",
                    json={"username": username, "password": "123456"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_student(username: str, policy: str = "highest_valid", required: int = 5,
                 display: str | None = None) -> int:
    db = SessionLocal()
    try:
        u = User(username=username, password="123456",
                 display_name=display or f"测试_{username}", role="student",
                 program_id=1)
        db.add(u)
        db.flush()
        db.add(TranscriptProfile(student_id=u.id, gpa_policy=policy,
                                 required_credits=required))
        db.commit()
        return u.id
    finally:
        db.close()


def add_attempt(sid: int, code: str, name: str, credits: int, score, *,
                term="2025-1", term_order=1, attempt_no=1, recorded_day=0,
                state="graded", session=None, note=None) -> int:
    db = SessionLocal()
    try:
        a = Attempt(student_id=sid, course_code=code, course_name=name,
                    credits=credits, term=term, term_order=term_order,
                    attempt_no=attempt_no, score=score if state == "graded" else None,
                    attendance_state=state, lifecycle="active",
                    recorded_day=recorded_day, exam_session=session,
                    source="test", note=note)
        db.add(a)
        db.commit()
        return a.id
    finally:
        db.close()


def seed_confirmed_review(sid: int, codes: list[str]) -> int:
    db = SessionLocal()
    try:
        rv = FormalReview(
            student_id=sid, program_id=1, status="confirmed", created_day=0,
            confirmed_day=0, created_by=1,
            allocation_json=json.dumps(
                [{"node_code": "GPA_CASE_LEAF", "course_codes": codes}],
                ensure_ascii=False),
            result_note="测试用已发正式预审")
        db.add(rv)
        db.commit()
        return rv.id
    finally:
        db.close()


def get_doc(db_session_factory, doc_id: int) -> TranscriptDocument:
    db = SessionLocal()
    try:
        return db.get(TranscriptDocument, doc_id)
    finally:
        db.close()


def create_case(client, headers, sid, items, *, day=0, deadline=4, policy="highest_valid",
                title="测试更正案"):
    return client.post("/api/transcript/cases", headers=headers, json={
        "student_id": sid, "title": title, "policy": policy, "day": day,
        "deadline_day": deadline, "items": items,
    })


def evidence(client, owner_h, item_id, content="事实材料", fact=None, day=1,
             kind="gradebook"):
    return client.post(f"/api/transcript/items/{item_id}/evidence", headers=owner_h, json={
        "kind": kind, "title": "课程负责人事实材料", "content": content,
        "fact_value": fact, "day": day,
    })


def approve(client, reg_h, item_id, value, note="独立教务核准", day=3):
    return client.post(f"/api/transcript/items/{item_id}/approve", headers=reg_h, json={
        "proposed_value": value, "note": note, "day": day})


def stage_bundle(sid, username, name, rows, pending, doc_no, day):
    snap = compute_snapshot(rows, POLICY_HIGHEST).to_payload()
    snap["payload_hash"] = canonical_hash(snap)
    html = render_transcript_html(
        doc_no=doc_no, verify_code=doc_no, student_name=name,
        student_username=username, snapshot=snap, issued_day=day,
        effective_day=day, kind="stage_formal", pending_items=pending)
    return {"external_doc_no": doc_no, "student_id": sid, "student_name": name,
            "policy": POLICY_HIGHEST, "kind": "stage_formal", "issued_day": day,
            "pending_items": pending, "snapshot": snap, "html": html, "day": day}


# --------------------------------------------------------------------------- #
# Canonical A/B bundled timeline + inbox replacement chain
# --------------------------------------------------------------------------- #
def test_canonical_ab_bundled_timeline_preview_release_and_inbox(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    clerk = _login(client, "shoujian")
    sid = make_student("t7ab", required=5, display="沈样测试")
    stu = _login(client, "t7ab")
    name = "测试_沈样测试"

    a_id = add_attempt(sid, "T7_A", "样例A（3学分）", 3, 60)
    b_id = add_attempt(sid, "T7_B", "样例B（2学分）", 2, 70)
    seed_confirmed_review(sid, ["T7_A", "T7_B"])

    # Baseline complete transcript: (3*1 + 2*2)/5 = 7/5 = 1.40.
    r = client.post(f"/api/transcript/students/{sid}/documents", headers=reg,
                    json={"day": 0, "policy": "highest_valid"})
    assert r.status_code == 200, r.text
    d0 = r.json()
    assert d0["snapshot"]["totals"] == {
        "counted_credits": 5, "earned_credits": 5, "points_num": 7,
        "points_den": 5, "gpa_exact": "7/5", "gpa_display": "1.40", "has_gpa": True}
    d0_id, d0_code = d0["id"], d0["verify_code"]

    # Day 0: student puts both independent corrections in ONE bounded case.
    r = create_case(client, stu, sid, [
        {"course_code": "T7_A", "target_attempt_id": a_id, "issue_type": "score_correction",
         "claim": "A 实际应为80", "requested_value": {"score": 80}},
        {"course_code": "T7_B", "target_attempt_id": b_id, "issue_type": "score_correction",
         "claim": "B 实际应为50（未通过）", "requested_value": {"score": 50}},
    ])
    assert r.status_code == 200, r.text
    case = r.json()
    cid = case["id"]
    i_a, i_b = case["items"]
    assert i_a["item_no"] == "C1" and i_b["item_no"] == "C2"

    # The old sheet is now flagged as having a known problem.
    d0_now = client.get(f"/api/transcript/documents/{d0_id}", headers=reg).json()
    assert d0_now["status"] == "pending_correction"

    # Day 1: course owner gives facts for A; independent registrar approves 80.
    assert evidence(client, owner, i_a["id"], content="成绩册与原卷复核，A=80",
                    fact={"score": 80}, day=1).status_code == 200
    r = approve(client, reg, i_a["id"], {"score": 80}, day=1)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    # The approved-only preview is exactly the per-course day-1 figure 13/5=2.60,
    # but it is a labelled preview and creates NO formal document.
    pv = client.post(f"/api/transcript/cases/{cid}/preview", headers=stu,
                     json={"scope": "approved"}).json()
    st = pv["students"][0]["snapshot"]["totals"]
    assert st["points_num"] == 13 and st["points_den"] == 5
    assert st["gpa_display"] == "2.60"
    assert "预览稿" in pv["students"][0]["preview_html"]
    docs = client.get("/api/transcript/documents", headers=reg,
                      params={"student_id": sid}).json()
    assert len(docs) == 1

    # Releasing while B is not approved must be blocked (no partial bundled release).
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 1})
    assert r.status_code == 400 and "C2" in r.json()["detail"]

    # Day 3: B facts + approval (B -> 50).
    assert evidence(client, owner, i_b["id"], content="复核 B 答卷，确为50",
                    fact={"score": 50}, day=3).status_code == 200
    assert approve(client, reg, i_b["id"], {"score": 50}, day=3).status_code == 200

    # Atomic bundled release: ONE new complete transcript, 9/5 = 1.80, earned 3.
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 3})
    assert r.status_code == 200, r.text
    rel = r.json()
    assert len(rel["documents"]) == 1
    d1 = rel["documents"][0]
    t1 = d1["snapshot"]["totals"]
    assert t1["points_num"] == 9 and t1["points_den"] == 5
    assert t1["gpa_display"] == "1.80" and t1["earned_credits"] == 3
    impact = rel["impact"][0]
    assert impact["before"]["gpa"] == "1.40" and impact["before"]["earned"] == 5
    assert impact["after"]["gpa"] == "1.80" and impact["after"]["earned"] == 3

    # Old sheet superseded with an explicit replacement link; original HTML intact.
    d0_after = client.get(f"/api/transcript/documents/{d0_id}", headers=reg).json()
    assert d0_after["status"] == "superseded"
    assert d0_after["replaced_by_doc_id"] == d1["id"]

    # Public verification (no token) reports hash-ok current document; HTML serves.
    v = client.get(f"/api/verify/docs/{d1['verify_code']}").json()
    assert v["found"] and v["hash_ok"] is True
    assert "当前有效" in v["lifecycle"]
    html_resp = client.get(f"/api/verify/docs/{d1['verify_code']}/html")
    assert html_resp.status_code == 200 and "1.80" in html_resp.text

    # Pre-audit impact: the 2-credit B adoption is removed and the gap is concrete;
    # the seeded confirmed pre-review is voided but its original evidence kept.
    impact_view = client.get(f"/api/transcript/students/{sid}/preaudit-impact",
                             headers=stu).json()
    assert impact_view["earned_credit_gap"] == 2
    assert any(x["course_code"] == "T7_B" and "未满60" in x["reason"]
               for x in impact_view["gap_reasons"])
    db = SessionLocal()
    try:
        rv = db.query(FormalReview).filter_by(student_id=sid).first()
        assert rv.status == "issued_basis_void"
        todos = [t.detail for t in db.query(CorrectionTodo).filter_by(student_id=sid).all()]
        assert any("transcript_correction" in t.kind or "成案" in t.detail
                   for t in db.query(CorrectionTodo).filter_by(student_id=sid).all())
    finally:
        db.close()

    # ---- Internal document inbox chain: register 1.80, confirm replacement ----
    r = client.post("/api/inbox/registrations", headers=clerk, json={
        "doc_id": d1["id"], "recipient": "学位办收件台", "day": 3,
        "note": "成案路线第3日正式单"})
    assert r.status_code == 200, r.text
    reg1 = r.json()
    assert reg1["state"] == "registered" and reg1["gpa_display"] == "1.80"
    r = client.post(f"/api/inbox/registrations/{reg1['id']}/acknowledge",
                    headers=clerk, json={"day": 3})
    assert r.status_code == 200 and r.json()["state"] == "confirmed"
    h = client.get("/api/inbox/holdings", headers=clerk,
                   params={"student_id": sid, "recipient": "学位办收件台"}).json()
    assert h["holdings"][0]["registration"]["gpa_display"] == "1.80"
    assert h["holdings"][0]["registration"]["earned_credits"] == 3

    # A notice to another recipient is sent but does NOT update any holding.
    r = client.post(f"/api/transcript/documents/{d1['id']}/notify", headers=reg,
                    json={"recipient": "未确认收件人", "day": 3})
    assert r.status_code == 200 and r.json()["status"] == "sent"
    h2 = client.get("/api/inbox/holdings", headers=clerk,
                    params={"student_id": sid, "recipient": "未确认收件人"}).json()
    assert h2["holdings"] == []

    # ---- The terminal also accepts the recognized per-course route's day-1
    # stage slip: 2.60 with B still pending, as a current registration ----
    stage_rows = [
        AttemptView(id=9101, student_id=sid, course_code="T7_A", course_name="样例A",
                    credits=3, term="2025-1", term_order=1, attempt_no=1, score=80),
        AttemptView(id=9102, student_id=sid, course_code="T7_B", course_name="样例B",
                    credits=2, term="2025-1", term_order=1, attempt_no=1, score=70),
    ]
    pending_b = [{"item_no": "CC/C2", "course_code": "T7_B", "issue_type": "score_correction",
                  "status": "submitted", "summary": "B 更正拟50，材料/核准未完成"}]
    bundle260 = stage_bundle(sid, "t7ab", name, stage_rows, pending_b, "PC-DAY1-A260", 1)
    r = client.post("/api/verify/intake", headers=clerk, json=bundle260)
    assert r.status_code == 200, r.text
    item260 = r.json()
    v260 = client.get("/api/verify/docs/PC-DAY1-A260").json()
    assert v260["found"] and v260["channel"] == "inbox_bundle"

    r = client.post("/api/inbox/registrations", headers=clerk, json={
        "inbox_item_id": item260["id"], "recipient": "逐课路线收件台", "day": 1})
    reg260 = r.json()
    client.post(f"/api/inbox/registrations/{reg260['id']}/acknowledge",
                headers=clerk, json={"day": 1})
    h3 = client.get("/api/inbox/holdings", headers=clerk,
                    params={"student_id": sid, "recipient": "逐课路线收件台"}).json()
    assert h3["holdings"][0]["registration"]["gpa_display"] == "2.60"

    # Day-3 per-course final 1.80 bundle arrives and is confirmed as replacement;
    # the old 2.60 registration row is retained (never deleted to pretend unused).
    db = SessionLocal()
    try:
        d1_row = db.get(TranscriptDocument, d1["id"])
        d1_snap = json.loads(d1_row.snapshot_json)
        d1_html = d1_row.html_text
    finally:
        db.close()
    bundle180 = {"external_doc_no": "PC-DAY3-B180", "student_id": sid,
                 "student_name": name, "policy": "highest_valid", "kind": "formal",
                 "issued_day": 3, "pending_items": [], "snapshot": d1_snap,
                 "html": d1_html, "day": 3}
    item180 = client.post("/api/verify/intake", headers=clerk, json=bundle180).json()
    reg180 = client.post("/api/inbox/registrations", headers=clerk, json={
        "inbox_item_id": item180["id"], "recipient": "逐课路线收件台", "day": 3}).json()
    ack = client.post(f"/api/inbox/registrations/{reg180['id']}/acknowledge",
                       headers=clerk, json={"day": 3}).json()
    assert ack["state"] == "confirmed" and ack["replaces_id"] == reg260["id"]

    h4 = client.get("/api/inbox/holdings", headers=clerk,
                    params={"student_id": sid, "recipient": "逐课路线收件台"}).json()
    assert h4["holdings"][0]["registration"]["gpa_display"] == "1.80"
    by_no = {r["reg_no"]: r for r in h4["registrations"]}
    old = next(r for r in h4["registrations"] if r["id"] == reg260["id"])
    assert old["state"] == "replaced" and old["gpa_display"] == "2.60"

    # A different recipient that registered the 2.60 stage slip but never
    # confirmed the 1.80 replacement still holds 2.60 — notifications do not
    # update the counterparty.
    reg_hold = client.post("/api/inbox/registrations", headers=clerk, json={
        "inbox_item_id": item260["id"], "recipient": "历史副本持有方", "day": 1}).json()
    client.post(f"/api/inbox/registrations/{reg_hold['id']}/acknowledge",
                headers=clerk, json={"day": 1})
    h5 = client.get("/api/inbox/holdings", headers=clerk,
                   params={"student_id": sid, "recipient": "历史副本持有方"}).json()
    assert h5["holdings"][0]["registration"]["gpa_display"] == "2.60"
    print("\n[T7-AB] 2.60 持有方:", [h["recipient"] for h in h5["holdings"]],
          "| 1.80 确认方: 学位办/逐课路线")


# --------------------------------------------------------------------------- #
# Seeded dual-policy samples via the API
# --------------------------------------------------------------------------- #
def test_seeded_policy_samples_take_80_and_70(client):
    high = _login(client, "polhigh")
    recent = _login(client, "polrecent")
    hid = client.get("/api/users", headers=_login(client, "sudao")).json()
    ids = {u["username"]: u["id"] for u in hid}

    oh = client.get(f"/api/transcript/students/{ids['polhigh']}/overview?policy=highest_valid",
                     headers=high).json()
    th = oh["impact"]["current"]["totals"]
    adopted_h = oh["impact"]["current"]["lines"][0]
    assert adopted_h["course_code"] == "PA_A" and adopted_h["score"] == 80
    assert th["gpa_display"] == "3.00"

    ol = client.get(f"/api/transcript/students/{ids['polrecent']}/overview?policy=latest_valid",
                   headers=recent).json()
    tl = ol["impact"]["current"]["totals"]
    adopted_l = ol["impact"]["current"]["lines"][0]
    assert adopted_l["score"] == 70 and adopted_l["attempt_no"] == 2
    assert tl["gpa_display"] == "2.00"

    # The engine supports both policies for either student (no menu-only choice).
    cross = client.get(
        f"/api/transcript/students/{ids['polhigh']}/overview?policy=latest_valid",
        headers=high).json()
    assert cross["impact"]["current"]["lines"][0]["score"] == 70


# --------------------------------------------------------------------------- #
# Linked groups: two-course swap
# --------------------------------------------------------------------------- #
def test_two_course_swap_group_is_atomic(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    stu_u = "t7grp"
    sid = make_student(stu_u, required=5)
    stu = _login(client, stu_u)
    g1 = add_attempt(sid, "T7C1", "归错课一", 3, 92)   # wrong: true 78
    g2 = add_attempt(sid, "T7C2", "归错课二", 2, 78)   # wrong: true 92
    client.post(f"/api/transcript/students/{sid}/documents", headers=reg,
                json={"day": 0})

    r = create_case(client, stu, sid, [
        {"course_code": "T7C1", "target_attempt_id": g1, "issue_type": "attribution_swap",
         "claim": "两课成绩互相归错，T7C1 应为78", "requested_value": {"score": 78},
         "group_ref": "swap-courses", "group_description": "两课互归错不可拆"},
        {"course_code": "T7C2", "target_attempt_id": g2, "issue_type": "attribution_swap",
         "claim": "T7C2 应为92", "requested_value": {"score": 92},
         "group_ref": "swap-courses"},
    ])
    cid = r.json()["id"]
    items = r.json()["items"]
    evidence(client, owner, items[0]["id"], day=1)
    evidence(client, owner, items[1]["id"], day=1)
    approve(client, reg, items[0]["id"], {"score": 78}, day=2)

    # Half the group approved -> release blocked and nothing is applied.
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 2})
    assert r.status_code == 400 and "关联组" in r.json()["detail"]
    db = SessionLocal()
    try:
        rows = db.query(Attempt).filter_by(student_id=sid).order_by(Attempt.id).all()
        assert len(rows) == 2
        assert {a.id: (a.score, a.lifecycle) for a in rows} == {
            g1: (92, "active"), g2: (78, "active")}
    finally:
        db.close()

    approve(client, reg, items[1]["id"], {"score": 92}, day=2)
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 2})
    assert r.status_code == 200, r.text
    docs = r.json()["documents"]
    assert len(docs) == 1
    snap = docs[0]["snapshot"]
    by_code = {l["course_code"]: l for l in snap["lines"]}
    assert by_code["T7C1"]["score"] == 78 and by_code["T7C2"]["score"] == 92
    assert snap["totals"]["points_num"] == 14 and snap["totals"]["gpa_display"] == "2.80"


# --------------------------------------------------------------------------- #
# Linked group across two students (score moved to another person)
# --------------------------------------------------------------------------- #
def test_cross_person_swap_group_atomic_no_double_occupation(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sa = make_student("t7pa", required=3)
    sb = make_student("t7pb", required=3)
    pa = add_attempt(sa, "T7SW", "跨人归错课", 3, 57, session="SESS-T7-SW")
    pb = add_attempt(sb, "T7SW", "跨人归错课", 3, 82, session="SESS-T7-SW")

    # A cross-person dependency case is filed by the registrar/counselor side:
    # a student may only file items against their own record.
    r = create_case(client, reg, sa, [
        {"student_id": sa, "course_code": "T7SW", "target_attempt_id": pa,
         "issue_type": "attribution_swap", "claim": "赵甲记录被挪入钱乙的57，本人实为82",
         "requested_value": {"score": 82}, "group_ref": "swap-persons",
         "group_description": "同一成绩在两人间挪位，必须关联组原子处理"},
        {"student_id": sb, "course_code": "T7SW", "target_attempt_id": pb,
         "issue_type": "attribution_swap", "claim": "钱乙记录被挪入赵甲的82，本人实为57",
         "requested_value": {"score": 57}, "group_ref": "swap-persons"},
    ], title="跨人成绩挪位关联案")
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    items = r.json()["items"]
    for it in items:
        evidence(client, owner, it["id"], day=1)
        assert approve(client, reg, it["id"],
                       {"score": 82 if it["student_id"] == sa else 57}, day=2
                       ).status_code == 200

    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 2})
    assert r.status_code == 200, r.text
    docs = r.json()["documents"]
    assert {d["student_id"] for d in docs} == {sa, sb}

    db = SessionLocal()
    try:
        active = db.query(Attempt).filter_by(exam_session="SESS-T7-SW",
                                             lifecycle="active").all()
        scores = {a.student_id: a.score for a in active}
        assert scores == {sa: 82, sb: 57}
        # exactly one active sitting row per student
        assert len(active) == 2
    finally:
        db.close()
    for d in docs:
        t = d["snapshot"]["totals"]
        if d["student_id"] == sa:
            assert t["gpa_display"] == "3.00" and t["earned_credits"] == 3
        else:
            assert t["gpa_display"] == "0.00" and t["earned_credits"] == 0
            assert t["counted_credits"] == 3  # failed still counts denominator


# --------------------------------------------------------------------------- #
# Withdrawal wrongly counted as zero
# --------------------------------------------------------------------------- #
def test_withdrawal_fix_removes_course_from_denominator(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sid = make_student("t7wd", required=3)
    stu = _login(client, "t7wd")
    w = add_attempt(sid, "T7WD", "退课误计", 2, 0)
    add_attempt(sid, "T7OK", "正常课", 3, 80)
    d0 = client.post(f"/api/transcript/students/{sid}/documents", headers=reg,
                     json={"day": 0}).json()
    assert d0["snapshot"]["totals"]["gpa_display"] == "1.80"  # 9/5

    r = create_case(client, stu, sid, [
        {"course_code": "T7WD", "target_attempt_id": w, "issue_type": "withdrawal_fix",
         "claim": "该课已批准退课，0分是误录",
         "requested_value": {"attendance_state": "withdrawn"}},
    ])
    cid, item = r.json()["id"], r.json()["items"][0]
    evidence(client, owner, item["id"], content="退课审批单齐全", day=1)
    approve(client, reg, item["id"], {"attendance_state": "withdrawn"}, day=2)
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 2})
    assert r.status_code == 200, r.text
    d1 = r.json()["documents"][0]
    t = d1["snapshot"]["totals"]
    assert t["counted_credits"] == 3 and t["points_num"] == 9
    assert t["gpa_display"] == "3.00" and t["earned_credits"] == 3
    assert any(e["course_code"] == "T7WD" and "退课" in e["reason"]
               for e in d1["snapshot"]["excluded"])

    db = SessionLocal()
    try:
        old = db.get(Attempt, w)
        assert old.lifecycle == "superseded"
        new_wd = db.query(Attempt).filter_by(student_id=sid, course_code="T7WD",
                                             lifecycle="active").one()
        assert new_wd.attendance_state == "withdrawn" and new_wd.score is None
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Revocation fallback under the same policy -> exact 1.40
# --------------------------------------------------------------------------- #
def test_revoke_adopted_a80_restores_1_40_not_b_only_2(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sid = make_student("t7rv", required=5)
    stu = _login(client, "t7rv")
    a1 = add_attempt(sid, "T7RV_A", "撤销A", 3, 60, term_order=1, attempt_no=1)
    a2 = add_attempt(sid, "T7RV_A", "撤销A", 3, 80, term_order=2, attempt_no=2,
                     recorded_day=1)
    add_attempt(sid, "T7RV_B", "撤销B", 2, 70, term_order=1)
    d0 = client.post(f"/api/transcript/students/{sid}/documents", headers=reg,
                     json={"day": 2}).json()
    assert d0["snapshot"]["totals"]["gpa_display"] == "2.60"  # 13/5

    r = create_case(client, stu, sid, [
        {"course_code": "T7RV_A", "target_attempt_id": a2, "issue_type": "attempt_revocation",
         "claim": "第2次 A=80 经复核为误录，请求撤销该采用尝试"},
    ], title="已发单后撤成绩案")
    cid, item = r.json()["id"], r.json()["items"][0]
    evidence(client, owner, item["id"], content="该次成绩录入错误，撤销该尝试", day=3)
    approve(client, reg, item["id"], {"action": "revoke"}, day=3)
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 3})
    assert r.status_code == 200, r.text
    d1 = r.json()["documents"][0]
    t = d1["snapshot"]["totals"]
    assert t["counted_credits"] == 5 and t["points_num"] == 7
    assert t["gpa_display"] == "1.40"
    adopted_a = next(l for l in d1["snapshot"]["lines"] if l["course_code"] == "T7RV_A")
    assert adopted_a["attempt_id"] == a1 and adopted_a["score"] == 60
    db = SessionLocal()
    try:
        assert db.get(Attempt, a2).lifecycle == "revoked"
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Day-4 insufficient evidence: split + release approved scope
# --------------------------------------------------------------------------- #
def test_day4_split_unresolved_and_release_approved_scope(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sid = make_student("t7d4", required=5)
    stu = _login(client, "t7d4")
    d1 = add_attempt(sid, "T7D1", "待证课", 3, 70)
    d2 = add_attempt(sid, "T7D2", "已准课", 2, 60)
    client.post(f"/api/transcript/students/{sid}/documents", headers=reg, json={"day": 0})

    r = create_case(client, stu, sid, [
        {"course_code": "T7D1", "target_attempt_id": d1, "issue_type": "score_correction",
         "claim": "主张应为85但答卷缺失", "requested_value": {"score": 85}},
        {"course_code": "T7D2", "target_attempt_id": d2, "issue_type": "score_correction",
         "claim": "D2 应为75", "requested_value": {"score": 75}},
    ], day=0, deadline=4)
    cid = r.json()["id"]
    i1, i2 = r.json()["items"]
    # Owner provides only an inconclusive material for the unresolved item.
    evidence(client, owner, i1["id"], content="原始答卷缺失，无法证实85", fact=None, day=2)
    approve(client, reg, i2["id"], {"score": 75}, day=2)

    chk = client.post(f"/api/transcript/cases/{cid}/day4-check?day=4", headers=stu)
    assert chk.status_code == 200
    body = chk.json()
    assert body["overdue"] is True
    assert [b["id"] for b in body["blocking_items"]] == [i1["id"]]
    assert body["case"]["prompt_state"] == "prompted"

    r = client.post(f"/api/transcript/cases/{cid}/confirm-partial-release", headers=stu,
                    json={"decision": "split_release", "item_ids": [i1["id"]],
                          "reason": "第4日证据不足，学生确认未明项另案", "day": 4})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decision"] == "split_release"
    new_case = out["new_case"]
    assert len(new_case["items"]) == 1 and new_case["items"][0]["id"] == i1["id"]
    assert new_case["items"][0]["status"] == "submitted"
    rel = out["release"]
    doc = rel["documents"][0]
    t = doc["snapshot"]["totals"]
    # D1 stays 70 (6 points), D2 now 75 (4 points): 10/5 = 2.00.
    assert t["points_num"] == 10 and t["gpa_display"] == "2.00" and t["earned_credits"] == 5
    # The released sheet still lists the moved unresolved item as pending.
    assert any(p["course_code"] == "T7D1" for p in doc["pending"])
    orig = client.get(f"/api/transcript/cases/{cid}", headers=reg).json()
    assert orig["status"] == "released"


def test_day4_keep_waiting_keeps_case_open_and_blocks_release(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sid = make_student("t7wait", required=3)
    stu = _login(client, "t7wait")
    add_attempt(sid, "T7W1", "一直待证课", 3, 70)
    client.post(f"/api/transcript/students/{sid}/documents", headers=reg, json={"day": 0})
    r = create_case(client, stu, sid, [
        {"course_code": "T7W1", "issue_type": "score_correction",
         "claim": "对分数有异议但长期无材料", "requested_value": {"score": 90}},
    ], deadline=4)
    cid, item = r.json()["id"], r.json()["items"][0]
    evidence(client, owner, item["id"], content="材料不足", day=3)
    client.post(f"/api/transcript/cases/{cid}/day4-check?day=4", headers=stu)
    r = client.post(f"/api/transcript/cases/{cid}/confirm-partial-release", headers=stu,
                    json={"decision": "keep_waiting", "day": 4})
    assert r.status_code == 200 and r.json()["decision"] == "keep_waiting"
    case = client.get(f"/api/transcript/cases/{cid}", headers=reg).json()
    assert case["status"] == "open" and case["prompt_state"] == "student_keep_waiting"
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 5})
    assert r.status_code == 400
    docs = client.get("/api/transcript/documents", headers=reg,
                      params={"student_id": sid}).json()
    assert len(docs) == 1  # only the baseline, no early new sheet


def test_released_items_cannot_be_moved_out_or_undone(client, auth):
    reg = auth["registrar"]
    owner = _login(client, "laoli")
    sid = make_student("t7lock", required=3)
    stu = _login(client, "t7lock")
    a = add_attempt(sid, "T7L1", "锁定课", 3, 70)
    client.post(f"/api/transcript/students/{sid}/documents", headers=reg, json={"day": 0})
    r = create_case(client, stu, sid, [
        {"course_code": "T7L1", "target_attempt_id": a, "issue_type": "score_correction",
         "claim": "70->80", "requested_value": {"score": 80}},
    ])
    cid, item = r.json()["id"], r.json()["items"][0]
    evidence(client, owner, item["id"], day=1)
    approve(client, reg, item["id"], {"score": 80}, day=2)
    assert client.post(f"/api/transcript/cases/{cid}/release", headers=reg,
                       json={"day": 2}).status_code == 200
    # A released case cannot have its effective item moved to another case.
    r = client.post(f"/api/transcript/cases/{cid}/split", headers=reg,
                    json={"item_ids": [item["id"]], "reason": "试图撤回已生效项", "day": 3})
    assert r.status_code == 400 and "已正式发布" in r.json()["detail"]
    # Releasing the same case again is refused (no duplicate issuance).
    r = client.post(f"/api/transcript/cases/{cid}/release", headers=reg, json={"day": 3})
    assert r.status_code == 400


# --------------------------------------------------------------------------- #
# Role separation + public verification
# --------------------------------------------------------------------------- #
def test_role_separation_and_public_verify(client):
    reg = _login(client, "zhengjw")
    owner = _login(client, "laoli")
    clerk = _login(client, "shoujian")
    sid = make_student("t7perm", required=3)
    other = make_student("t7other", required=3)
    stu = _login(client, "t7perm")
    add_attempt(sid, "T7P1", "权限课", 3, 70)
    doc = client.post(f"/api/transcript/students/{sid}/documents", headers=reg,
                      json={"day": 0}).json()

    r = create_case(client, stu, sid, [
        {"course_code": "T7P1", "issue_type": "score_correction",
         "claim": "异议", "requested_value": {"score": 80}},
    ])
    cid, item = r.json()["id"], r.json()["items"][0]

    # Student and course owner cannot approve the proposed value.
    assert client.post(f"/api/transcript/items/{item['id']}/approve", headers=stu,
                       json={"proposed_value": {"score": 80}, "day": 1}).status_code == 403
    assert client.post(f"/api/transcript/items/{item['id']}/approve", headers=owner,
                       json={"proposed_value": {"score": 80}, "day": 1}).status_code == 403
    # Course owner CAN supply factual material.
    assert client.post(f"/api/transcript/items/{item['id']}/evidence", headers=owner,
                       json={"title": "材料", "content": "事实", "day": 1}).status_code == 200
    # Inbox clerk cannot create correction cases.
    assert client.post("/api/transcript/cases", headers=clerk, json={
        "student_id": sid, "items": [{"course_code": "X"}]}).status_code == 403
    # Student cannot file a case for another student.
    r = client.post("/api/transcript/cases", headers=stu, json={
        "student_id": other, "items": [{"course_code": "X"}]})
    assert r.status_code == 403

    # Public verification works without any token.
    v = client.get(f"/api/verify/docs/{doc['verify_code']}").json()
    assert v["found"] is True and v["hash_ok"] is True
    assert client.get(f"/api/verify/docs/{doc['verify_code']}/html").status_code == 200
    bad = client.get("/api/verify/docs/VT-DOES-NOT-EXIST").json()
    assert bad["found"] is False
