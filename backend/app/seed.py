"""Idempotent demo seed: fictional departments, local accounts, one program
with a controlled requirement tree, and grade facts covering every scenario
the task asks to be demonstrable."""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .database import Base, engine
from .models import (
    ClassificationCandidate,
    Course,
    Department,
    GradeFact,
    Program,
    RequirementNode,
    Substitution,
    User,
)
from .seed_transcript import seed_transcript_data


def init_db() -> None:
    Base.metadata.create_all(engine)
    _ensure_columns()
    from .database import SessionLocal
    db = SessionLocal()
    try:
        if db.scalars(select(User)).first() is not None:
            return
        _seed(db)
        db.commit()
    finally:
        db.close()


def _ensure_columns() -> None:
    """Lightweight additive migrations for databases created by the baseline
    deliverable (create_all never alters existing tables)."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(courses)"))}
        if "owner_id" not in cols:
            conn.execute(text("ALTER TABLE courses ADD COLUMN owner_id INTEGER"))


def _add_grade(db, student_id, code, status, half, attempt, term, day, note=None):
    db.add(GradeFact(
        student_id=student_id, course_code=code, status=status,
        half_credits=half, attempt=attempt, term=term,
        recorded_day=day, note=note,
    ))


def _seed(db: Session) -> None:
    # --------------------------------------------------------------- departments
    d1 = Department(code="FICT", name="虚构智能科学与技术学院")
    d2 = Department(code="FHUM", name="虚构人文与通识学院")
    db.add_all([d1, d2])
    db.flush()

    # --------------------------------------------------------------- courses
    courses = [
        Course(code="X101", name="跨学科方法论", half_credits=6, department_id=d1.id),
        Course(code="Y102", name="数理基础", half_credits=6, department_id=d1.id),
        Course(code="Z103", name="前沿专题研讨", half_credits=6, department_id=d1.id),
        Course(code="H050", name="人文工坊（半学分）", half_credits=1, department_id=d2.id),
        Course(code="H051", name="科技伦理研讨（半学分）", half_credits=1, department_id=d2.id),
        Course(code="H052", name="学术写作（半学分）", half_credits=1, department_id=d2.id),
        Course(code="R201", name="程序设计实践", half_credits=6, department_id=d1.id),
        # 同名不同课号：两门“独立研究”互不等价
        Course(code="N301", name="独立研究", half_credits=4, department_id=d1.id),
        Course(code="N302", name="独立研究", half_credits=4, department_id=d2.id),
        Course(code="S401", name="校外实践学分课", half_credits=4, department_id=d1.id),
    ]
    db.add_all(courses)

    # --------------------------------------------------------------- program tree
    prog = Program(name="智能科技与人文交叉培养方案", version="2024版",
                   department_id=d1.id, active=True)
    db.add(prog)
    db.flush()

    def node(**kw):
        n = RequirementNode(program_id=prog.id, **kw)
        db.add(n)
        db.flush()
        return n

    root = node(code="ROOT", title="毕业要求总纲", node_type="all", sort_order=0)
    foundation = node(code="FOUNDATION", title="基础必修（至少3学分）",
                      node_type="credits", min_half_credits=6,
                      parent_id=root.id, sort_order=1)
    f_leaf = node(code="FOUNDATION_LEAF", title="基础课认可叶子（允许 X101、Y102）",
                  node_type="leaf", allowed_course_codes="X101,Y102",
                  parent_id=foundation.id, sort_order=0)
    elective = node(code="ELECTIVE", title="选修（至少3学分）",
                    node_type="credits", min_half_credits=6,
                    parent_id=root.id, sort_order=2)
    e_leaf = node(code="ELECTIVE_LEAF", title="选修课认可叶子（允许 X101、Z103）",
                  node_type="leaf", allowed_course_codes="X101,Z103",
                  parent_id=elective.id, sort_order=0)
    atleast = node(code="AT_LEAST", title="至少完成1个子组（叶子直接挂在该节点下）",
                   node_type="at_least", min_groups=1,
                   parent_id=root.id, sort_order=3)
    ga_leaf = node(code="GROUP_A_LEAF", title="子组A叶子（允许 H050、H052 半学分课）",
                   node_type="leaf", allowed_course_codes="H050,H052",
                   parent_id=atleast.id, sort_order=0)
    gb_leaf = node(code="GROUP_B_LEAF", title="子组B叶子（允许 H051、N301）",
                   node_type="leaf", allowed_course_codes="H051,N301",
                   parent_id=atleast.id, sort_order=1)

    # --------------------------------------------------------------- users
    linxiao = User(username="linxiao", password="123456", display_name="林晓（学生）",
                   role="student", department_id=d1.id, program_id=prog.id)
    wangmian = User(username="wangmian", password="123456", display_name="王勉（学生·边界案例）",
                    role="student", department_id=d1.id, program_id=prog.id)
    sudao = User(username="sudao", password="123456", display_name="苏辅导员",
                 role="counselor", department_id=d1.id)
    chen = User(username="chenadmin", password="123456", display_name="陈老师（学院管理员）",
                role="college_admin", department_id=d1.id)
    zhou = User(username="zhoufj", password="123456", display_name="周老师（基础审核员）",
                role="requirement_reviewer", department_id=d1.id,
                reviewer_node_id=foundation.id)
    wu = User(username="wuxx", password="123456", display_name="吴老师（选修审核员）",
              role="requirement_reviewer", department_id=d1.id,
              reviewer_node_id=elective.id)
    zheng = User(username="zhengjw", password="123456", display_name="郑老师（教务处）",
                 role="registrar", department_id=d1.id)
    sun = User(username="sunqt", password="123456", display_name="孙老师（子组审核员）",
               role="requirement_reviewer", department_id=d1.id,
               reviewer_node_id=atleast.id)
    db.add_all([linxiao, wangmian, sudao, chen, zhou, wu, zheng, sun])
    db.flush()

    # --------------------------------------------------------------- grade facts
    # Main scenario (the task's X/Y/Z example): X & Y passed on day 0, Z in progress.
    _add_grade(db, linxiao.id, "X101", "passed", 6, 1, "2025-2", 0)
    _add_grade(db, linxiao.id, "Y102", "passed", 6, 1, "2025-2", 0)
    _add_grade(db, linxiao.id, "Z103", "in_progress", 6, 1, "2026-1", 0)
    # unknown-status fact to show the fourth grade state
    _add_grade(db, linxiao.id, "H050", "unknown", 1, 1, "2025-1", 0,
               note="成绩尚未录入，状态未知")
    # one passed half-credit course so the at_least group can be satisfied
    _add_grade(db, linxiao.id, "H051", "passed", 1, 1, "2025-1", 0)

    # Edge-case student: half credits, repeat (one effective pass), same-name
    # different codes, failed/unknown states.
    _add_grade(db, wangmian.id, "H050", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "H052", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "H051", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "Z103", "passed", 6, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "R201", "failed", 6, 1, "2025-1", 0,
               note="第一次重修前未通过")
    _add_grade(db, wangmian.id, "R201", "passed", 6, 2, "2025-2", 1,
               note="重修后有效通过，按方案只计一次")
    _add_grade(db, wangmian.id, "N301", "passed", 4, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "N302", "passed", 4, 1, "2025-2", 1,
               note="与 N301 同名但课号不同，不能按名字近似放行")
    _add_grade(db, wangmian.id, "S401", "passed", 4, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "X101", "in_progress", 6, 1, "2026-1", 2,
               note="在修不计为已得")

    # Per-student approved substitutions for the edge-case student. S401 alone
    # is only 2 credits, so R201 (the repeated-then-passed course) is also
    # approved to reach the 3-credit foundation threshold.
    db.add_all([
        Substitution(
            student_id=wangmian.id, program_id=prog.id,
            target_node_code="FOUNDATION_LEAF", source_course_code="S401",
            status="approved", created_day=1,
            reason="校外实践经学院批准替代基础课叶子（仅对本生、本方案有效）",
        ),
        Substitution(
            student_id=wangmian.id, program_id=prog.id,
            target_node_code="FOUNDATION_LEAF", source_course_code="R201",
            status="approved", created_day=1,
            reason="重修有效通过的实践课经批准计入基础课叶子",
        ),
    ])

    # Feature-2 transcript / GPA / correction domain (accounts, attempts,
    # policy samples, scenario data and initial immutable transcripts).
    seed_transcript_data(db)
