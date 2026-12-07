"""Seed data for the transcript / GPA / correction domain.

All accounts are fictional local accounts with password ``123456``. The data
is arranged so the six required demo scenarios are drivable over real HTTP:

* sampleab  — canonical A(3cr 60→80) + B(2cr 70→50) bundled case; baseline
              sheet 7/5 = 1.40 and a seeded confirmed main-task pre-review;
* polhigh / polrecent — the same A=3 attempts 80-then-70 under the two
              approved retake policies (highest adopts 80, latest adopts 70);
* wanbu     — an early-term score back-filled late (ordering by term/seq);
* tuike     — approved withdrawal wrongly entered as a 0 score;
* hucuo     — two courses' scores swapped with each other (linked group);
* zhaojia / qianyi — one person's score moved to another (cross-person group);
* sunbing / liding — two students corrected on the same exam session;
* budai     — day-4 insufficient evidence → split unresolved item, release scope;
* chexiao   — issued sheet then revoke adopted A80 → fallback A60 restores 1.40;
              another item (RV_C) stays unproven across the whole demo.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    Course,
    Department,
    ExamSession,
    FormalReview,
    FormalUsage,
    RequirementNode,
    TranscriptProfile,
    User,
)
from .services import transcript_flow as flow


def _user(db: Session, username: str) -> User | None:
    return db.scalars(select(User).where(User.username == username)).first()


def _course(db: Session, code: str) -> Course | None:
    return db.scalars(select(Course).where(Course.code == code)).first()


def _add_attempt(db, *, student: User, code: str, name: str, credits: int,
                 term: str, term_order: int, attempt_no: int = 1,
                 score: int | None, state: str = "graded",
                 recorded_day: int = 0, session: str | None = None,
                 note: str | None = None) -> None:
    from .models import Attempt
    db.add(Attempt(
        student_id=student.id, course_code=code, course_name=name, credits=credits,
        term=term, term_order=term_order, attempt_no=attempt_no, score=score,
        attendance_state=state, lifecycle="active", recorded_day=recorded_day,
        exam_session=session, source="seed", note=note,
    ))


def seed_transcript_data(db: Session) -> None:
    d1 = db.scalars(select(Department).where(Department.code == "FICT")).first()
    assert d1 is not None

    # ------------------------------------------------------------- staff accounts
    laoli = _user(db, "laoli")
    if laoli is None:
        laoli = User(username="laoli", password="123456",
                     display_name="李守正（课程负责人）", role="course_owner",
                     department_id=d1.id)
        db.add(laoli)
    shoujian = _user(db, "shoujian")
    if shoujian is None:
        shoujian = User(username="shoujian", password="123456",
                        display_name="周收件（本地收件登记/核验端）",
                        role="inbox_clerk", department_id=d1.id)
        db.add(shoujian)
    db.flush()

    # ------------------------------------------------------------- transcript courses
    course_specs = [
        ("TR_A", "绩点样例A（3学分）", 6),
        ("TR_B", "绩点样例B（2学分）", 4),
        ("PA_A", "双政策样例A（3学分）", 6),
        ("LB101", "晚补录导论（3学分）", 6),
        ("WD101", "退课误计课（2学分）", 4),
        ("OK101", "正常计绩课（3学分）", 6),
        ("WZ102", "已批准退课课（1学分）", 2),
        ("CR101", "互相归错课一（3学分）", 6),
        ("CR202", "互相归错课二（2学分）", 4),
        ("SW101", "数据结构（归错会话，3学分）", 6),
        ("CS201", "程序设计（同次阅卷，3学分）", 6),
        ("BD101", "证据待证课（3学分）", 6),
        ("BD202", "已准范围课（2学分）", 4),
        ("RV_A", "撤销样例A（3学分）", 6),
        ("RV_B", "撤销样例B（2学分）", 4),
        ("RV_C", "长期待证课（2学分）", 4),
    ]
    for code, name, half in course_specs:
        c = _course(db, code)
        if c is None:
            db.add(Course(code=code, name=name, half_credits=half,
                          department_id=d1.id, owner_id=laoli.id))
    db.flush()

    # ------------------------------------------------------------- exam sessions
    for code, course, term, desc in [
        ("EXAM-SW101-20252", "SW101", "2025-2", "数据结构期末统考，转录时两人成绩互串"),
        ("EXAM-CS201-FINAL", "CS201", "2025-2", "程序设计期末，标准答案错误影响多名学生"),
    ]:
        if db.scalars(select(ExamSession).where(ExamSession.code == code)).first() is None:
            db.add(ExamSession(code=code, course_code=course, term=term, description=desc))
    db.flush()

    # The seeded main-task pre-review for sampleab references the synthetic
    # node code GPA_CASE_LEAF in its allocation snapshot only. We deliberately
    # do NOT add that node to the controlled requirement tree: adding a leaf
    # under ROOT (an `all` node) would make every baseline whole-tree check
    # fail on the extra unallocated leaf. The transcript domain has its own
    # GPA basis; the formal review is used solely to demonstrate that a real
    # issued pre-review is flagged and preserved when corrections release.
    lin_user = db.scalars(select(User).where(User.username == "linxiao")).first()
    program_id = lin_user.program_id if lin_user else 1

    # ------------------------------------------------------------- demo students
    student_specs = [
        ("sampleab", "沈样（A/B标准样例）", "highest_valid", 5),
        ("polhigh", "高策（最高政策样例）", "highest_valid", 6),
        ("polrecent", "林近（最近政策样例）", "latest_valid", 6),
        ("wanbu", "晚补录同学", "latest_valid", 3),
        ("tuike", "退课案例同学", "highest_valid", 3),
        ("hucuo", "胡互错（两课归错）", "highest_valid", 5),
        ("zhaojia", "赵甲（成绩被挪）", "highest_valid", 3),
        ("qianyi", "钱乙（成绩被挪）", "highest_valid", 3),
        ("sunbing", "孙丙（同次改分）", "highest_valid", 3),
        ("liding", "李丁（同次改分）", "highest_valid", 3),
        ("budai", "巫待证（第4日分流）", "highest_valid", 5),
        ("chexiao", "车撤证（撤成绩+待证）", "highest_valid", 7),
    ]
    students: dict[str, User] = {}
    for username, display, policy, required in student_specs:
        u = _user(db, username)
        if u is None:
            u = User(username=username, password="123456", display_name=display,
                     role="student", department_id=d1.id, program_id=program_id)
            db.add(u)
            db.flush()
        students[username] = u
        prof = db.get(TranscriptProfile, u.id)
        if prof is None:
            db.add(TranscriptProfile(student_id=u.id, gpa_policy=policy,
                                    required_credits=required, created_day=0))
    db.flush()

    # ------------------------------------------------------------- attempts
    if not _attempts_exist(db, students["sampleab"].id):
        s = students["sampleab"]
        _add_attempt(db, student=s, code="TR_A", name="绩点样例A（3学分）", credits=3,
                     term="2025-1", term_order=1, attempt_no=1, score=60, recorded_day=0,
                     note="原采用 A=60（绩点1）")
        _add_attempt(db, student=s, code="TR_B", name="绩点样例B（2学分）", credits=2,
                     term="2025-1", term_order=1, attempt_no=1, score=70, recorded_day=0,
                     note="原采用 B=70（绩点2）；原分子 3*1+2*2=7，分母5，GPA1.40")

        # Seed the already-issued main-task pre-review that relies on TR_A/TR_B.
        review = FormalReview(
            student_id=s.id, program_id=program_id, status="confirmed",
            created_day=0, confirmed_day=0, created_by=db.get(User, _user_id(db, "zhengjw")).id
            if _user(db, "zhengjw") else s.id,
            allocation_json='[{"node_code":"GPA_CASE_LEAF","course_codes":["TR_A","TR_B"]}]',
            result_note="种子：基于 TR_A=60、TR_B=70 的已发正式预审（保留原证据）",
        )
        db.add(review)
        db.flush()
        db.add_all([
            FormalUsage(review_id=review.id, student_id=s.id, program_id=program_id,
                        node_code="GPA_CASE_LEAF", course_code="TR_A", half_credits=6),
            FormalUsage(review_id=review.id, student_id=s.id, program_id=program_id,
                        node_code="GPA_CASE_LEAF", course_code="TR_B", half_credits=4),
        ])

        # The original complete transcript D0 = 7/5 = 1.40.
        flow.issue_document(db, student=s, policy="highest_valid", day=0,
                            kind="baseline", note="样例初始完整成绩单（1.40）")

    _seed_policy_pair(db, students)
    _seed_wanbu(db, students["wanbu"])
    _seed_tuike(db, students["tuike"])
    _seed_hucuo(db, students["hucuo"])
    _seed_swap_persons(db, students)
    _seed_same_session(db, students)
    _seed_budai(db, students["budai"])
    _seed_chexiao(db, students["chexiao"])

    db.flush()


def _user_id(db: Session, username: str) -> int | None:
    u = _user(db, username)
    return u.id if u else None


def _attempts_exist(db: Session, student_id: int) -> bool:
    from .models import Attempt
    return db.scalars(select(Attempt).where(Attempt.student_id == student_id)).first() is not None


def _seed_policy_pair(db: Session, students: dict[str, User]) -> None:
    for username, policy, expected_doc_gpa in [
        ("polhigh", "highest_valid", "3.00"),
        ("polrecent", "latest_valid", "2.00"),
    ]:
        s = students[username]
        if _attempts_exist(db, s.id):
            continue
        # Identical raw history: A=3cr, first sitting 80 in 2025-1,
        # second sitting 70 in 2025-2 (normal sequence).
        _add_attempt(db, student=s, code="PA_A", name="双政策样例A（3学分）", credits=3,
                     term="2025-1", term_order=1, attempt_no=1, score=80, recorded_day=0,
                     note="先修 80（绩点3）")
        _add_attempt(db, student=s, code="PA_A", name="双政策样例A（3学分）", credits=3,
                     term="2025-2", term_order=2, attempt_no=2, score=70, recorded_day=1,
                     note="后修 70（绩点2）；最高取80，最近取70")
        db.flush()
        flow.issue_document(db, student=s, policy=policy, day=1, kind="baseline",
                            note=f"政策样例初始单（{policy} 应采用 {'80' if policy=='highest_valid' else '70'}，GPA {expected_doc_gpa}）")


def _seed_wanbu(db: Session, s: User) -> None:
    if _attempts_exist(db, s.id):
        return
    # Early term 2024-1 score 60 was only back-filled on demo day 20 (newest
    # recorded row), while the later term 2024-2 score 85 was entered day 2.
    _add_attempt(db, student=s, code="LB101", name="晚补录导论（3学分）", credits=3,
                 term="2024-1", term_order=1, attempt_no=1, score=60, recorded_day=20,
                 note="早学期成绩第20日才补录；排序不得使用补录时间")
    _add_attempt(db, student=s, code="LB101", name="晚补录导论（3学分）", credits=3,
                 term="2024-2", term_order=2, attempt_no=1, score=85, recorded_day=2,
                 note="较晚学期的正常录入成绩")
    db.flush()
    flow.issue_document(db, student=s, policy="latest_valid", day=20, kind="baseline",
                         note="晚补录样例：最近政策按学期取 2024-2 的 85（GPA 3.00），不被第20日补录的早学期60抢先")


def _seed_tuike(db: Session, s: User) -> None:
    if _attempts_exist(db, s.id):
        return
    _add_attempt(db, student=s, code="WD101", name="退课误计课（2学分）", credits=2,
                 term="2025-1", term_order=1, attempt_no=1, score=0, recorded_day=0,
                 note="批准退课被误录为 0 分（待更正为退课、移出分母）")
    _add_attempt(db, student=s, code="OK101", name="正常计绩课（3学分）", credits=3,
                 term="2025-1", term_order=1, attempt_no=1, score=80, recorded_day=0)
    _add_attempt(db, student=s, code="WZ102", name="已批准退课课（1学分）", credits=1,
                 term="2024-2", term_order=2, attempt_no=1, score=None,
                 state="withdrawn", recorded_day=1, note="正式批准退课：不计分母")
    db.flush()
    flow.issue_document(db, student=s, policy="highest_valid", day=0, kind="baseline",
                         note="退课误计前：WD101 的0分错误计入分母（9/5=1.80）")


def _seed_hucuo(db: Session, s: User) -> None:
    if _attempts_exist(db, s.id):
        return
    # True facts: CR101=78, CR202=92. Transcription swapped the two scores.
    _add_attempt(db, student=s, code="CR101", name="互相归错课一（3学分）", credits=3,
                 term="2025-2", term_order=2, attempt_no=1, score=92, recorded_day=0,
                 note="成绩单转录时与 CR202 互相归错：本应是78")
    _add_attempt(db, student=s, code="CR202", name="互相归错课二（2学分）", credits=2,
                 term="2025-2", term_order=2, attempt_no=1, score=78, recorded_day=0,
                 note="成绩单转录时与 CR101 互相归错：本应是92")
    db.flush()
    flow.issue_document(db, student=s, policy="highest_valid", day=0, kind="baseline",
                         note="两课互相归错的旧单（16/5=3.20，错误）")


def _seed_swap_persons(db: Session, students: dict[str, User]) -> None:
    zhao, qian = students["zhaojia"], students["qianyi"]
    if _attempts_exist(db, zhao.id):
        return
    sess = "EXAM-SW101-20252"
    # Transcription moved Qian's 57 onto Zhao and Zhao's 82 onto Qian.
    _add_attempt(db, student=zhao, code="SW101", name="数据结构（归错会话，3学分）",
                 credits=3, term="2025-2", term_order=2, attempt_no=1, score=57,
                 recorded_day=0, session=sess, note="被挪入钱乙的真实57分；赵甲真实为82")
    _add_attempt(db, student=qian, code="SW101", name="数据结构（归错会话，3学分）",
                 credits=3, term="2025-2", term_order=2, attempt_no=1, score=82,
                 recorded_day=0, session=sess, note="被挪入赵甲的真实82分；钱乙真实为57")
    db.flush()
    flow.issue_document(db, student=zhao, policy="highest_valid", day=0, kind="baseline",
                        note="跨人归错旧单（赵甲显示57，错误）")
    flow.issue_document(db, student=qian, policy="highest_valid", day=0, kind="baseline",
                        note="跨人归错旧单（钱乙显示82，错误）")


def _seed_same_session(db: Session, students: dict[str, User]) -> None:
    sun, li = students["sunbing"], students["liding"]
    if _attempts_exist(db, sun.id):
        return
    sess = "EXAM-CS201-FINAL"
    _add_attempt(db, student=sun, code="CS201", name="程序设计（同次阅卷，3学分）",
                 credits=3, term="2025-2", term_order=2, attempt_no=1, score=61,
                 recorded_day=0, session=sess, note="标准答案错误致低分；复核应为72")
    _add_attempt(db, student=li, code="CS201", name="程序设计（同次阅卷，3学分）",
                 credits=3, term="2025-2", term_order=2, attempt_no=1, score=64,
                 recorded_day=0, session=sess, note="同次阅卷错误；复核应为75")
    db.flush()
    flow.issue_document(db, student=sun, policy="highest_valid", day=0, kind="baseline",
                         note="同次成绩更正前旧单（61）")
    flow.issue_document(db, student=li, policy="highest_valid", day=0, kind="baseline",
                        note="同次成绩更正前旧单（64）")


def _seed_budai(db: Session, s: User) -> None:
    if _attempts_exist(db, s.id):
        return
    _add_attempt(db, student=s, code="BD101", name="证据待证课（3学分）", credits=3,
                 term="2025-1", term_order=1, attempt_no=1, score=70, recorded_day=0,
                 note="学生主张应为85，但原始答卷缺失，证据不足")
    _add_attempt(db, student=s, code="BD202", name="已准范围课（2学分）", credits=2,
                 term="2025-1", term_order=1, attempt_no=1, score=60, recorded_day=0,
                 note="事实清楚，将核准更正为75")
    db.flush()
    flow.issue_document(db, student=s, policy="highest_valid", day=0, kind="baseline",
                         note="第4日分流样例旧单（BD101=70、BD202=60，8/5=1.60）")


def _seed_chexiao(db: Session, s: User) -> None:
    if _attempts_exist(db, s.id):
        return
    # Exact revocation arithmetic: A 60 then A 80; B 70. Revoking A80 must
    # fall back to A60 -> (3*1 + 2*2)/5 = 7/5 = 1.40 (not B-only 2.00).
    _add_attempt(db, student=s, code="RV_A", name="撤销样例A（3学分）", credits=3,
                 term="2025-1", term_order=1, attempt_no=1, score=60, recorded_day=0,
                 note="A 第一次 60（合法上一尝试）")
    _add_attempt(db, student=s, code="RV_A", name="撤销样例A（3学分）", credits=3,
                 term="2025-2", term_order=2, attempt_no=2, score=80, recorded_day=1,
                 note="A 重修 80（将在已发单后被正式撤销）")
    _add_attempt(db, student=s, code="RV_B", name="撤销样例B（2学分）", credits=2,
                 term="2025-1", term_order=1, attempt_no=1, score=70, recorded_day=0)
    _add_attempt(db, student=s, code="RV_C", name="长期待证课（2学分）", credits=2,
                 term="2025-2", term_order=2, attempt_no=1, score=65, recorded_day=1,
                 note="另一项异议始终证据不足，跨整个演示保持未决")
    # No baseline document here: the demo script issues v1 at day 5 from the
    # current state (A80 adopted -> A80+B70+RV_C65), then revokes A80.
    db.flush()
