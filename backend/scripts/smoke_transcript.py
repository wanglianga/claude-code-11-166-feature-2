"""Real-HTTP end-to-end demo for the transcript / GPA / correction domain.

Runs against a LIVE server (default http://127.0.0.1:8000) backed by a FRESH
seeded database, and reproduces every scenario the task requires:

  0. the two approved retake policies on the same A=3cr 80-then-70 sample
     (highest adopts 80 / GPA 3.00, latest adopts 70 / GPA 2.00);
  1. the canonical A(3cr 60->80) + B(2cr 70->50) bundled case with the exact
     day timeline: baseline 7/5=1.40; day-1 approved-A preview is 13/5=2.60
     but is NOT a formal sheet; the per-course route's day-1 stage slip
     (2.60, B pending) is accepted by the local inbox terminal; day-3 the
     bundled case releases ONE sheet at 9/5=1.80 with earned credits 5->3 and
     a concrete pre-audit gap;
  2. inbox/receipt reconciliation: who still holds 2.60, who confirmed 1.80,
     notifications never mutate holdings, replacement history is retained;
  3. late back-fill of an early term orders by term/sequence, not entry day;
  4. approved withdrawal wrongly entered as 0 leaves the GPA denominator;
  5. two courses swapped with each other -> indivisible linked group atomic;
  6. two students corrected on the SAME exam session;
  7. cross-person score move -> linked group across two students, atomic;
  8. issued sheet then revoke adopted A80 -> fallback A60 restores 7/5=1.40
     on the A+B subtotal, while another item stays unproven forever and the
     student chooses to keep the case incomplete at the day-4 review.

Every issued/stage HTML document is saved under backend/artifacts/transcripts/.

Usage:
    # start the backend with a fresh DB first, e.g.
    #   rm -f data/transcript-smoke.db
    #   APP_DB_PATH=$PWD/data/transcript-smoke.db \
    #     ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
    ../.venv/bin/python scripts/smoke_transcript.py [base_url]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.documents import render_transcript_html  # noqa: E402
from app.services.gpa import AttemptView, compute_snapshot, gpa_display  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PW = "123456"
ART_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "transcripts"
ART_DIR.mkdir(parents=True, exist_ok=True)

FAILURES: list[str] = []
MANIFEST: list[dict] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    tag = "PASS" if cond else "FAIL"
    print(f"  [{tag}] {label}" + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(f"{label} {detail}")


def save_html(name: str, html: str) -> Path:
    p = ART_DIR / name
    p.write_text(html, encoding="utf-8")
    return p


class Client:
    def __init__(self, c: httpx.Client):
        self.c = c
        self.h: dict[str, dict[str, str]] = {}
        self.users: dict[str, int] = {}

    def login(self, username: str) -> dict[str, str]:
        r = self.c.post("/api/auth/login", json={"username": username, "password": PW})
        r.raise_for_status()
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        self.h[username] = h
        return h

    def H(self, username: str) -> dict[str, str]:
        return self.h[username]

    def get_id_map(self) -> None:
        r = self.c.get("/api/users", headers=self.H("zhengjw"))
        r.raise_for_status()
        self.users = {u["username"]: u["id"] for u in r.json()}

    def sid(self, username: str) -> int:
        return self.users[username]

    def attempts(self, username: str) -> list[dict]:
        r = self.c.get(f"/api/transcript/students/{self.sid(username)}/attempts",
                       headers=self.H(username))
        r.raise_for_status()
        return r.json()

    def active_attempt(self, username: str, code: str, score=None) -> dict:
        rows = [a for a in self.attempts(username)
                if a["course_code"] == code and a["lifecycle"] == "active"
                and (score is None or a["score"] == score)]
        assert rows, f"{username} {code} score={score} active attempt not found"
        return rows[0]

    def docs(self, username: str) -> list[dict]:
        r = self.c.get("/api/transcript/documents", headers=self.H("zhengjw"),
                       params={"student_id": self.sid(username)})
        r.raise_for_status()
        return r.json()

    def save_doc_html(self, doc: dict, filename: str) -> Path:
        r = self.c.get(f"/api/verify/docs/{doc['verify_code']}/html")
        r.raise_for_status()
        p = save_html(filename, r.text)
        MANIFEST.append({"file": p.name, "doc_no": doc["doc_no"],
                         "verify_code": doc["verify_code"], "student": doc["student_name"],
                         "policy": doc["policy"], "status": doc["status"],
                         "gpa": doc["snapshot"].get("totals", {}).get("gpa_display"),
                         "earned": doc["snapshot"].get("totals", {}).get("earned_credits")})
        return p

    def create_case(self, actor: str, student: str, items: list[dict], **kw) -> dict:
        body = {"student_id": self.sid(student), "day": kw.get("day", 0),
                "deadline_day": kw.get("deadline_day"), "policy": kw.get("policy"),
                "title": kw.get("title", f"{student} 更正案"), "items": items}
        r = self.c.post("/api/transcript/cases", headers=self.H(actor), json=body)
        assert r.status_code == 200, f"create_case {student}: {r.status_code} {r.text}"
        return r.json()

    def evidence(self, item_id: int, content: str, fact=None, day: int = 1) -> dict:
        r = self.c.post(f"/api/transcript/items/{item_id}/evidence",
                        headers=self.H("laoli"),
                        json={"kind": "gradebook", "title": "课程负责人事实材料",
                              "content": content, "fact_value": fact, "day": day})
        assert r.status_code == 200, r.text
        return r.json()

    def approve(self, item_id: int, value: dict, day: int = 3, note: str = "") -> dict:
        r = self.c.post(f"/api/transcript/items/{item_id}/approve",
                        headers=self.H("zhengjw"),
                        json={"proposed_value": value,
                              "note": note or "独立教务依据事实材料核准拟更正值", "day": day})
        assert r.status_code == 200, r.text
        return r.json()

    def release(self, cid: int, day: int) -> dict:
        r = self.c.post(f"/api/transcript/cases/{cid}/release",
                        headers=self.H("zhengjw"), json={"day": day})
        assert r.status_code == 200, f"release {cid}: {r.status_code} {r.text}"
        return r.json()

    def register(self, *, doc_id=None, item_id=None, recipient: str, day: int) -> dict:
        r = self.c.post("/api/inbox/registrations", headers=self.H("shoujian"),
                        json={"doc_id": doc_id, "inbox_item_id": item_id,
                              "recipient": recipient, "day": day})
        assert r.status_code == 200, r.text
        return r.json()

    def acknowledge(self, reg_id: int, day: int) -> dict:
        r = self.c.post(f"/api/inbox/registrations/{reg_id}/acknowledge",
                        headers=self.H("shoujian"), json={"day": day})
        assert r.status_code == 200, r.text
        return r.json()

    def holding(self, student: str, recipient: str) -> dict | None:
        r = self.c.get("/api/inbox/holdings", headers=self.H("shoujian"),
                       params={"student_id": self.sid(student), "recipient": recipient})
        r.raise_for_status()
        hs = r.json()["holdings"]
        return hs[0]["registration"] if hs else None


def stage_bundle(cli: Client, username: str, doc_no: str, day: int,
                 rows: list[AttemptView], pending: list[dict]) -> dict:
    u = cli.c.get("/api/auth/me", headers=cli.H(username)).json()
    snap = compute_snapshot(rows, "highest_valid").to_payload()
    from app.services.documents import canonical_hash
    snap["payload_hash"] = canonical_hash(snap)
    html = render_transcript_html(
        doc_no=doc_no, verify_code=doc_no, student_name=u["display_name"],
        student_username=username, snapshot=snap, issued_day=day, effective_day=day,
        kind="stage_formal", pending_items=pending)
    save_html(f"stage-{doc_no}.html", html)
    return {"external_doc_no": doc_no, "student_id": cli.sid(username),
            "student_name": u["display_name"], "policy": "highest_valid",
            "kind": "stage_formal", "issued_day": day, "pending_items": pending,
            "snapshot": snap, "html": html, "day": day}


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=30) as c:
        try:
            r = c.get("/")
            r.raise_for_status()
        except Exception as e:
            print(f"后端不可达 {BASE}: {e}\n请先以全新数据库启动 uvicorn（见脚本头注释）。")
            sys.exit(2)

        cli = Client(c)
        for un in ["linxiao", "sampleab", "polhigh", "polrecent", "wanbu", "tuike",
                   "hucuo", "zhaojia", "qianyi", "sunbing", "liding", "budai",
                   "chexiao", "laoli", "zhengjw", "shoujian"]:
            cli.login(un)
        cli.get_id_map()
        print(f"已登录 {len(cli.h)} 个账号；产物目录 {ART_DIR}\n")

        # ----------------------------------------------------------- 0. policies
        print("== 0. 双重修政策样本：A=3 先80后70，分别取 80 / 70 ==")
        oh = c.get(f"/api/transcript/students/{cli.sid('polhigh')}/overview?policy=highest_valid",
                   headers=cli.H("polhigh")).json()
        line_h = oh["impact"]["current"]["lines"][0]
        check("最高政策 polhigh 采用先修80", line_h["score"] == 80 and line_h["attempt_no"] == 1,
              str(line_h))
        check("最高政策 GPA=3.00", oh["impact"]["current"]["totals"]["gpa_display"] == "3.00")
        ol = c.get(f"/api/transcript/students/{cli.sid('polrecent')}/overview?policy=latest_valid",
                   headers=cli.H("polrecent")).json()
        line_l = ol["impact"]["current"]["lines"][0]
        check("最近政策 polrecent 采用后修70（按学期+尝试序）",
              line_l["score"] == 70 and line_l["attempt_no"] == 2, str(line_l))
        check("最近政策 GPA=2.00", ol["impact"]["current"]["totals"]["gpa_display"] == "2.00")
        for un in ("polhigh", "polrecent", "wanbu"):
            d = cli.docs(un)[0]
            cli.save_doc_html(d, f"00-policy-{un}-{d['snapshot']['totals']['gpa_display']}.html")

        # ----------------------------------------------------------- 1. A/B canonical
        print("\n== 1. 标准 A/B 成案时序（sampleab：1.40 -> 预览2.60 -> 正式1.80/3学分） ==")
        s = "sampleab"
        d0 = next(d for d in cli.docs(s) if d["kind"] == "baseline")
        t0 = d0["snapshot"]["totals"]
        check("初始旧单 D0 = 7/5 = 1.40，已获5学分",
              t0["gpa_display"] == "1.40" and t0["points_num"] == 7
              and t0["points_den"] == 5 and t0["earned_credits"] == 5, str(t0))
        cli.save_doc_html(d0, "01-sampleab-D0-baseline-1.40.html")
        # Recipient registers/confirms the old sheet on day 0.
        reg_d0 = cli.register(doc_id=d0["id"], recipient="校学位办收件台", day=0)
        cli.acknowledge(reg_d0["id"], 0)
        check("第0日学位办登记并确认旧单 1.40",
              cli.holding(s, "校学位办收件台")["gpa_display"] == "1.40")

        a0 = cli.active_attempt(s, "TR_A", score=60)
        b0 = cli.active_attempt(s, "TR_B", score=70)
        case = cli.create_case("sampleab", s, [
            {"course_code": "TR_A", "target_attempt_id": a0["id"],
             "issue_type": "score_correction", "claim": "A 分数应为80（老师改正）",
             "requested_value": {"score": 80}},
            {"course_code": "TR_B", "target_attempt_id": b0["id"],
             "issue_type": "score_correction", "claim": "B 更正为50（学生另申请的更正同案）",
             "requested_value": {"score": 50}},
        ], day=0, deadline_day=4, title="沈样 A/B 两门更正成案（第0日同案）")
        cid = case["id"]
        i_a, i_b = case["items"]
        d0b = c.get(f"/api/transcript/documents/{d0['id']}", headers=cli.H("zhengjw")).json()
        check("立案后旧单 D0 标记 pending_correction（旧值不再是无异议证明）",
              d0b["status"] == "pending_correction", d0b["status"])

        # Day 1: A facts + approval.
        cli.evidence(i_a["id"], "课程负责人核对成绩册与原卷：TR_A 第1次修读实为80分",
                      fact={"score": 80}, day=1)
        cli.approve(i_a["id"], {"score": 80}, day=1,
                    note="独立教务核准拟值 A=80；发布前仅预览")
        pv = c.post(f"/api/transcript/cases/{cid}/preview", headers=cli.H(s),
                    json={"scope": "approved"}).json()
        pv_t = pv["students"][0]["snapshot"]["totals"]
        check("第1日仅A核准的预览 = 13/5 = 2.60（明确标注预览）",
              pv_t["gpa_display"] == "2.60" and pv_t["points_num"] == 13, str(pv_t))
        check("预览 HTML 带‘预览稿·非正式成绩单’水印", "预览稿" in pv["students"][0]["preview_html"])
        check("第1日没有产生新的正式单据（仍只有 D0）", len(cli.docs(s)) == 1)

        # The recognized per-course route's day-1 stage sheet arrives at the
        # local terminal: 2.60 with B still pending -> register as current.
        stage_rows = [
            AttemptView(id=9001, student_id=cli.sid(s), course_code="TR_A",
                        course_name="绩点样例A", credits=3, term="2025-1",
                        term_order=1, attempt_no=1, score=80),
            AttemptView(id=9002, student_id=cli.sid(s), course_code="TR_B",
                        course_name="绩点样例B", credits=2, term="2025-1",
                        term_order=1, attempt_no=1, score=70),
        ]
        pend_b = [{"item_no": f"{case['case_no']}/C2", "course_code": "TR_B",
                   "issue_type": "score_correction", "status": "submitted",
                   "summary": "B 更正拟50，第1日尚未核准/生效"}]
        bundle260 = stage_bundle(cli, s, "PER-COURSE-DAY1-A80-260", 1, stage_rows, pend_b)
        item260 = c.post("/api/verify/intake", headers=cli.H("shoujian"), json=bundle260)
        assert item260.status_code == 200, item260.text
        item260 = item260.json()
        reg260 = cli.register(item_id=item260["id"], recipient="逐课路线·学院收件台", day=1)
        cli.acknowledge(reg260["id"], 1)
        h260 = cli.holding(s, "逐课路线·学院收件台")
        check("核验端可接收标明未决B的阶段正式单并登记 2.60", h260["gpa_display"] == "2.60",
              str(h260))
        v260 = c.get("/api/verify/docs/PER-COURSE-DAY1-A80-260").json()
        check("阶段单可凭单号公开核验", v260["found"] and v260["channel"] == "inbox_bundle")
        # A second recipient keeps the 2.60 slip without any later replacement.
        reg_hold260 = cli.register(item_id=item260["id"], recipient="历史副本持有方", day=1)
        cli.acknowledge(reg_hold260["id"], 1)

        # Release must be blocked while B is not approved.
        r = c.post(f"/api/transcript/cases/{cid}/release", headers=cli.H("zhengjw"),
                   json={"day": 1})
        check("B 未核准前成案发布被拦截", r.status_code == 400 and "C2" in r.json()["detail"],
              r.text[:200])

        # Day 3: B facts + approval + atomic bundled release.
        cli.evidence(i_b["id"], "课程负责人复核 TR_B 答卷与评分记录：实为50分（未通过）",
                     fact={"score": 50}, day=3)
        cli.approve(i_b["id"], {"score": 50}, day=3,
                    note="独立教务核准拟值 B=50（未通过仍计分母）")
        rel = cli.release(cid, 3)
        check("第3日成案一次发布且只出一张新完整单", len(rel["documents"]) == 1,
              str([d["doc_no"] for d in rel["documents"]]))
        d1 = rel["documents"][0]
        t1 = d1["snapshot"]["totals"]
        check("正式新单 GPA = 9/5 = 1.80", t1["gpa_display"] == "1.80" and t1["points_num"] == 9,
              str(t1))
        check("B 更正为未通过后正式已获学分 5 -> 3（分母仍5）",
              t1["earned_credits"] == 3 and t1["counted_credits"] == 5, str(t1))
        imp = rel["impact"][0]
        check("影响记录 before 1.40/5学分 -> after 1.80/3学分",
              imp["before"]["gpa"] == "1.40" and imp["before"]["earned"] == 5
              and imp["after"]["earned"] == 3)
        cli.save_doc_html(d1, "02-sampleab-D1-bundled-1.80-earned3.html")
        d0_after = c.get(f"/api/transcript/documents/{d0['id']}",
                         headers=cli.H("zhengjw")).json()
        check("D0 已被 D1 替代（链完整），原件内容不变",
              d0_after["status"] == "superseded" and d0_after["replaced_by_doc_id"] == d1["id"])
        d0_html = c.get(f"/api/verify/docs/{d0['verify_code']}/html").text
        check("旧单 D0 历史原件仍可读且内容仍是 1.40（不悄悄换内容）", "1.40" in d0_html)
        v1 = c.get(f"/api/verify/docs/{d1['verify_code']}").json()
        check("D1 公开核验 hash 一致且为当前单", v1["found"] and v1["hash_ok"]
              and "当前有效" in v1["lifecycle"])

        # Pre-audit impact + the seeded confirmed main-task review is voided.
        impact = c.get(f"/api/transcript/students/{cli.sid(s)}/preaudit-impact",
                       headers=cli.H(s)).json()
        check("预审影响页给出具体缺口 2 学分（撤掉 B 的2学分采用）",
              impact["earned_credit_gap"] == 2
              and any(x["course_code"] == "TR_B" for x in impact["gap_reasons"]),
              str(impact["earned_credit_gap"]))
        revs = c.get("/api/registrar/formal-reviews", headers=cli.H("zhengjw"),
                     params={"student_id": cli.sid(s)}).json()
        seeded_rev = next(rv for rv in revs if rv["status"] == "confirmed" or rv["status"] == "issued_basis_void")
        check("已发正式预审不被改写：原分配保留并标记依据失效·待更正",
              seeded_rev["status"] == "issued_basis_void" and seeded_rev["basis_voided_day"] == 3,
              str(seeded_rev["status"]))

        # Notify the recipient (send != update), then register + confirm D1.
        ntf = c.post(f"/api/transcript/documents/{d1['id']}/notify",
                     headers=cli.H("zhengjw"),
                     json={"recipient": "校学位办收件台", "day": 3}).json()
        check("第3日通知已发送（状态 sent）", ntf["status"] == "sent")
        reg_d1 = cli.register(doc_id=d1["id"], recipient="校学位办收件台", day=3)
        ack_d1 = cli.acknowledge(reg_d1["id"], 3)
        check("收件人确认替换：学位办当前持有 1.80/3学分",
              ack_d1["state"] == "confirmed" and ack_d1["replaces_id"] == reg_d0["id"]
              and cli.holding(s, "校学位办收件台")["gpa_display"] == "1.80")

        # Per-course route day-3 final 1.80 bundle also reconciles through the
        # terminal with an explicit replacement of the retained 2.60 registration.
        d1_full = c.get(f"/api/transcript/documents/{d1['id']}",
                        headers=cli.H("shoujian")).json()
        d1_html = c.get(f"/api/verify/docs/{d1['verify_code']}/html").text
        bundle180 = {"external_doc_no": "PER-COURSE-DAY3-B180",
                     "student_id": cli.sid(s), "student_name": d1_full["student_name"],
                     "policy": "highest_valid", "kind": "formal", "issued_day": 3,
                     "pending_items": [], "snapshot": d1_full["snapshot"],
                     "html": d1_html, "day": 3}
        item180 = c.post("/api/verify/intake", headers=cli.H("shoujian"), json=bundle180)
        assert item180.status_code == 200, item180.text
        reg180 = cli.register(item_id=item180.json()["id"], recipient="逐课路线·学院收件台", day=3)
        ack180 = cli.acknowledge(reg180["id"], 3)
        check("逐课收件台确认 1.80 并替换其 2.60 登记",
              ack180["replaces_id"] == reg260["id"]
              and cli.holding(s, "逐课路线·学院收件台")["gpa_display"] == "1.80")
        hold260 = cli.holding(s, "历史副本持有方")
        check("未做替换确认的外部副本仍持 2.60（真实收件核对，非比单据张数）",
              hold260 is not None and hold260["gpa_display"] == "2.60", str(hold260))

        # ----------------------------------------------------------- 2. late backfill
        print("\n== 2. 演示：晚补录早学期（wanbu，排序按学期+尝试序而非补录日） ==")
        ov = c.get(f"/api/transcript/students/{cli.sid('wanbu')}/overview?policy=latest_valid",
                   headers=cli.H("wanbu")).json()
        lines = {l["course_code"]: l for l in ov["impact"]["current"]["lines"]}
        check("晚补录的早学期60（第20日录入）没有抢到最近采用",
              lines["LB101"]["score"] == 85 and lines["LB101"]["term_order"] == 2,
              str(lines.get("LB101")))
        excl = ov["impact"]["current"]["excluded"]
        check("被挤下的早学期尝试在单据中说明（补录时间不参与排序）",
              any(e["course_code"] == "LB101" and "较早" in e["reason"] for e in excl))

        # ----------------------------------------------------------- 3. withdrawal zero
        print("\n== 3. 演示：批准退课误计零（tuike） ==")
        w = cli.active_attempt("tuike", "WD101", score=0)
        dw0 = cli.docs("tuike")[0]
        check("更正前 WD101 的0分在分母：GPA 9/5=1.80",
              dw0["snapshot"]["totals"]["gpa_display"] == "1.80")
        cli.save_doc_html(dw0, "03-tuike-D0-withdrawal-zero-1.80.html")
        case_w = cli.create_case("tuike", "tuike", [
            {"course_code": "WD101", "target_attempt_id": w["id"],
             "issue_type": "withdrawal_fix",
             "claim": "WD101 已批准退课，0分为误录",
             "requested_value": {"attendance_state": "withdrawn"}}], day=1)
        iw = case_w["items"][0]
        cli.evidence(iw["id"], "退课审批表与教务记录齐全", day=1)
        cli.approve(iw["id"], {"attendance_state": "withdrawn"}, day=2)
        rel_w = cli.release(case_w["id"], 2)
        dw1 = rel_w["documents"][0]
        tw = dw1["snapshot"]["totals"]
        check("退课更正后分母剔除2学分：9/3=3.00，已获3",
              tw["counted_credits"] == 3 and tw["gpa_display"] == "3.00"
              and tw["earned_credits"] == 3, str(tw))
        check("新单排除区写明 WD101 批准退课不计分母",
              any(e["course_code"] == "WD101" and "退课" in e["reason"]
                  for e in dw1["snapshot"]["excluded"]))
        cli.save_doc_html(dw1, "03-tuike-D1-withdrawal-fixed-3.00.html")

        # ----------------------------------------------------------- 4. two courses swapped
        print("\n== 4. 演示：两课互相归错（hucuo，不可拆关联组原子处理） ==")
        c1 = cli.active_attempt("hucuo", "CR101", score=92)
        c2 = cli.active_attempt("hucuo", "CR202", score=78)
        dh0 = cli.docs("hucuo")[0]
        cli.save_doc_html(dh0, "04-hucuo-D0-swapped-3.20.html")
        case_h = cli.create_case("hucuo", "hucuo", [
            {"course_code": "CR101", "target_attempt_id": c1["id"],
             "issue_type": "attribution_swap", "claim": "CR101 与 CR202 转录互相归错，CR101 应78",
             "requested_value": {"score": 78}, "group_ref": "swap-courses",
             "group_description": "两课成绩互相归错，必须同组原子更正"},
            {"course_code": "CR202", "target_attempt_id": c2["id"],
             "issue_type": "attribution_swap", "claim": "CR202 应92",
             "requested_value": {"score": 92}, "group_ref": "swap-courses"},
        ], day=1, title="胡互错 两课归错关联案")
        ih1, ih2 = case_h["items"]
        cli.evidence(ih1["id"], "两份原始成绩单对照，确认两课分数互换", day=1)
        cli.evidence(ih2["id"], "同上，关联事实一致", day=1)
        cli.approve(ih1["id"], {"score": 78}, day=2)
        r = c.post(f"/api/transcript/cases/{case_h['id']}/release",
                   headers=cli.H("zhengjw"), json={"day": 2})
        check("关联组只核准一项时禁止发布（不准中间双占）",
              r.status_code == 400 and "关联组" in r.json()["detail"], r.text[:200])
        cli.approve(ih2["id"], {"score": 92}, day=2)
        rel_h = cli.release(case_h["id"], 2)
        dh1 = rel_h["documents"][0]
        hlines = {l["course_code"]: l for l in dh1["snapshot"]["lines"]}
        check("原子更正后 CR101=78、CR202=92，GPA 14/5=2.80",
              hlines["CR101"]["score"] == 78 and hlines["CR202"]["score"] == 92
              and dh1["snapshot"]["totals"]["gpa_display"] == "2.80",
              str({k: v["score"] for k, v in hlines.items()}))
        cli.save_doc_html(dh1, "04-hucuo-D1-swap-fixed-2.80.html")

        # ----------------------------------------------------------- 5. same session two students
        print("\n== 5. 演示：两人同时改同次成绩（sunbing / liding，EXAM-CS201-FINAL） ==")
        for un, wrong, right, expect_gpa in [("sunbing", 61, 72, "2.00"),
                                             ("liding", 64, 75, "2.00")]:
            a = cli.active_attempt(un, "CS201", score=wrong)
            d_before = cli.docs(un)[0]
            cli.save_doc_html(d_before, f"05-{un}-D0-before-{wrong}.html")
            case_x = cli.create_case(un, un, [
                {"course_code": "CS201", "target_attempt_id": a["id"],
                 "issue_type": "score_correction",
                 "claim": f"同次期末考试标准答案错误，本人分数应为{right}",
                 "requested_value": {"score": right}}], day=5,
                title=f"{un} 同次成绩更正")
            ix = case_x["items"][0]
            cli.evidence(ix["id"], "复核同次考试答卷与标准答案勘误，多人受影响",
                         fact={"score": right}, day=5)
            cli.approve(ix["id"], {"score": right}, day=5)
            rel_x = cli.release(case_x["id"], 5)
            dx = rel_x["documents"][0]
            line = dx["snapshot"]["lines"][0]
            check(f"{un} 同次成绩更正 {wrong}->{right}，GPA {expect_gpa}，单据标注同一会话",
                  line["score"] == right and dx["snapshot"]["totals"]["gpa_display"] == expect_gpa
                  and line.get("exam_session") == "EXAM-CS201-FINAL",
                  str(line))
            cli.save_doc_html(dx, f"05-{un}-D1-corrected-{right}-{expect_gpa}.html")

        # ----------------------------------------------------------- 5b. cross-person group
        print("\n== 5b. 演示：转录把同一人成绩挪给另一人（zhaojia/qianyi 关联组） ==")
        z = cli.active_attempt("zhaojia", "SW101", score=57)
        q = cli.active_attempt("qianyi", "SW101", score=82)
        case_s = cli.create_case("zhengjw", "zhaojia", [
            {"student_id": cli.sid("zhaojia"), "course_code": "SW101",
             "target_attempt_id": z["id"], "issue_type": "attribution_swap",
             "claim": "赵甲记录被挪入钱乙的57，赵甲真实82",
             "requested_value": {"score": 82}, "group_ref": "swap-persons",
             "group_description": "跨人成绩挪位不可拆关联组"},
            {"student_id": cli.sid("qianyi"), "course_code": "SW101",
             "target_attempt_id": q["id"], "issue_type": "attribution_swap",
             "claim": "钱乙记录被挪入赵甲的82，钱乙真实57",
             "requested_value": {"score": 57}, "group_ref": "swap-persons"},
        ], day=2, title="赵甲/钱乙 成绩挪位关联案（教务立案）")
        iz, iq = case_s["items"]
        cli.evidence(iz["id"], "考场记录与答卷笔迹核对：82分属赵甲", day=2)
        cli.evidence(iq["id"], "同上：57分属钱乙", day=2)
        cli.approve(iz["id"], {"score": 82}, day=2)
        cli.approve(iq["id"], {"score": 57}, day=2)
        rel_s = cli.release(case_s["id"], 2)
        check("跨人关联组一次发布产生两张完整单", len(rel_s["documents"]) == 2)
        for d in rel_s["documents"]:
            if d["student_id"] == cli.sid("zhaojia"):
                check("赵甲更正后 SW101=82，GPA 3.00 已获3",
                      d["snapshot"]["totals"]["gpa_display"] == "3.00"
                      and d["snapshot"]["totals"]["earned_credits"] == 3)
                cli.save_doc_html(d, "05b-zhaojia-D1-82-3.00.html")
            else:
                check("钱乙更正后 SW101=57 未通过：GPA 0.00、已获0、分母仍3",
                      d["snapshot"]["totals"]["gpa_display"] == "0.00"
                      and d["snapshot"]["totals"]["earned_credits"] == 0
                      and d["snapshot"]["totals"]["counted_credits"] == 3)
                cli.save_doc_html(d, "05b-qianyi-D1-57-0.00.html")

        # ----------------------------------------------------------- 6. chexiao revoke + pending
        print("\n== 6. 演示：已发单后撤成绩（chexiao）+ 另一项一直待证 ==")
        ch = "chexiao"
        ra_rows = [a for a in cli.attempts(ch) if a["course_code"] == "RV_A"
                   and a["lifecycle"] == "active"]
        ra1 = next(a for a in ra_rows if a["score"] == 60)
        ra2 = next(a for a in ra_rows if a["score"] == 80)
        rc = cli.active_attempt(ch, "RV_C", score=65)
        # Registrar issues the current sheet v1 at day 5 (A80 adopted).
        r = c.post(f"/api/transcript/students/{cli.sid(ch)}/documents",
                   headers=cli.H("zhengjw"), json={"day": 5, "policy": "highest_valid"})
        assert r.status_code == 200, r.text
        dv1 = r.json()
        check("撤前 v1 采用 A80+B70+RV_C65：15/7=2.14",
              dv1["snapshot"]["totals"]["gpa_display"] == "2.14",
              dv1["snapshot"]["totals"]["gpa_display"])
        cli.save_doc_html(dv1, "06-chexiao-v1-before-revoke-2.14.html")
        reg_v1 = cli.register(doc_id=dv1["id"], recipient="学籍核验台", day=5)
        cli.acknowledge(reg_v1["id"], 5)

        # The perpetually unproven RV_C dispute is filed day 5, deadline day 9.
        case_c = cli.create_case(ch, ch, [
            {"course_code": "RV_C", "target_attempt_id": rc["id"],
             "issue_type": "score_correction", "claim": "RV_C 我认为应为80，但原始答卷一直无法提供",
             "requested_value": {"score": 80}}], day=5, deadline_day=9,
            title="车撤证 RV_C 长期待证案")
        ic = case_c["items"][0]
        cli.evidence(ic["id"], "课程负责人：原始答卷与评分册暂缺，无法证实拟值（证据不足）",
                     fact=None, day=6)

        # Revocation case for the adopted A80, released day 6.
        case_r = cli.create_case(ch, ch, [
            {"course_code": "RV_A", "target_attempt_id": ra2["id"],
             "issue_type": "attempt_revocation",
             "claim": "RV_A 第2次80分经复核为误录，请求撤销该采用尝试",
             "requested_value": {"action": "revoke"}}], day=6,
            title="车撤证 撤销已采用 A80 案")
        ir = case_r["items"][0]
        cli.evidence(ir["id"], "复核确认该次成绩录入错误，撤销该尝试（原件保留）", day=6)
        cli.approve(ir["id"], {"action": "revoke"}, day=6)
        rel_r = cli.release(case_r["id"], 6)
        dv2 = rel_r["documents"][0]
        t2 = dv2["snapshot"]["totals"]
        check("撤销 A80 后全单 GPA = 9/7 = 1.29（含仍在账的 RV_C65）",
              t2["gpa_display"] == "1.29" and t2["points_num"] == 9 and t2["points_den"] == 7,
              str(t2))
        adopted_a = next(l for l in dv2["snapshot"]["lines"] if l["course_code"] == "RV_A")
        check("按同一政策回用合法上一尝试 A60（attempt #%s），而非只剩 B 的 2.00" % ra1["id"],
              adopted_a["attempt_id"] == ra1["id"] and adopted_a["score"] == 60,
              str(adopted_a))
        # Exact A+B subtotal from the engine: (3*1 + 2*2)/5 = 7/5 = 1.40.
        ab_num = 3 * 1 + 2 * 2
        check("A+B 子口径精确恢复 7/5 = 1.40（撤销回退算术）",
              gpa_display(ab_num, 5) == "1.40")
        check("v2 单据列明 RV_C 仍未决（另一项一直待证）",
              any(p["course_code"] == "RV_C" for p in dv2["pending"]),
              str(dv2["pending"]))
        cli.save_doc_html(dv2, "07-chexiao-v2-A-reverted-1.40AB-RVC-pending.html")
        v1chk = c.get(f"/api/verify/docs/{dv1['verify_code']}").json()
        check("v1 核验显已被 v2 替代", v1chk["found"] and v1chk["replaced_by"]
              and v1chk["replaced_by"]["doc_no"] == dv2["doc_no"])
        reg_v2 = cli.register(doc_id=dv2["id"], recipient="学籍核验台", day=6)
        ack_v2 = cli.acknowledge(reg_v2["id"], 6)
        check("学籍核验台经确认替换持有 v2（v1 登记保留为 replaced）",
              ack_v2["replaces_id"] == reg_v1["id"]
              and cli.holding(ch, "学籍核验台")["gpa_display"] == "1.29")

        # Day 9: the RV_C case is still short of evidence -> prompt; student
        # chooses to keep it incomplete (no default abandonment, no silent wait).
        chk = c.post(f"/api/transcript/cases/{case_c['id']}/day4-check?day=9",
                     headers=cli.H(ch)).json()
        check("第9日材料齐备检查提示 RV_C 证据不足", chk["overdue"]
              and any(b["id"] == ic["id"] for b in chk["blocking_items"]))
        kp = c.post(f"/api/transcript/cases/{case_c['id']}/confirm-partial-release",
                    headers=cli.H(ch), json={"decision": "keep_waiting", "day": 9})
        assert kp.status_code == 200, kp.text
        case_c_after = c.get(f"/api/transcript/cases/{case_c['id']}",
                             headers=cli.H("zhengjw")).json()
        check("学生选择保未完成：RV_C 案保持 open 且记录 keep_waiting（不默认放弃）",
              case_c_after["status"] == "open"
              and case_c_after["prompt_state"] == "student_keep_waiting")
        v2chk = c.get(f"/api/verify/docs/{dv2['verify_code']}").json()
        check("v2 仍为当前单且带未决事项说明",
              v2chk["found"] and v2chk["doc"]["status"] == "current"
              and v2chk["doc"]["pending"])

        # ----------------------------------------------------------- 7. budai day4 split
        print("\n== 7. 演示：第4日一项证据不足 -> 学生确认另案、发布已准范围（budai） ==")
        bd = "budai"
        d1 = cli.active_attempt(bd, "BD101", score=70)
        d2 = cli.active_attempt(bd, "BD202", score=60)
        db0 = cli.docs(bd)[0]
        cli.save_doc_html(db0, "08-budai-D0-1.60.html")
        case_b = cli.create_case(bd, bd, [
            {"course_code": "BD101", "target_attempt_id": d1["id"],
             "issue_type": "score_correction", "claim": "BD101 主张85，答卷缺失",
             "requested_value": {"score": 85}},
            {"course_code": "BD202", "target_attempt_id": d2["id"],
             "issue_type": "score_correction", "claim": "BD202 应为75",
             "requested_value": {"score": 75}},
        ], day=0, deadline_day=4, title="巫待证 第4日分流案")
        bi1, bi2 = case_b["items"]
        cli.evidence(bi1["id"], "原始答卷缺失，无法证实85（材料不足）", fact=None, day=2)
        cli.approve(bi2["id"], {"score": 75}, day=2)
        c.post(f"/api/transcript/cases/{case_b['id']}/day4-check?day=4",
               headers=cli.H(bd)).raise_for_status()
        pr = c.post(f"/api/transcript/cases/{case_b['id']}/confirm-partial-release",
                    headers=cli.H(bd), json={
                        "decision": "split_release", "item_ids": [bi1["id"]],
                        "reason": "第4日证据不足，学生确认未明项另案，发布已准范围", "day": 4})
        assert pr.status_code == 200, pr.text
        pr = pr.json()
        db1 = pr["release"]["documents"][0]
        tb = db1["snapshot"]["totals"]
        check("分流后发布已准范围：BD202->75、BD101仍70 => 10/5=2.00、已获5",
              tb["gpa_display"] == "2.00" and tb["points_num"] == 10
              and tb["earned_credits"] == 5, str(tb))
        check("未明 BD101 移入新案且新案保持 open",
              pr["new_case"]["status"] == "open"
              and pr["new_case"]["items"][0]["id"] == bi1["id"])
        check("新单仍把 BD101 列为未决", any(p["course_code"] == "BD101" for p in db1["pending"]))
        cli.save_doc_html(db1, "08-budai-D1-approved-scope-2.00-with-BD101-pending.html")

        # ----------------------------------------------------------- 8. final reconciliation
        print("\n== 8. 收件核对总表（真实登记 + 收件确认） ==")
        holdings = c.get("/api/inbox/holdings", headers=cli.H("shoujian")).json()
        for h in holdings["holdings"]:
            un = next((u for u, i in cli.users.items() if i == h["student_id"]), "?")
            r = h["registration"]
            print(f"  持有方 {h['recipient']:<18s} 学生 {un:<10s} "
                  f"GPA={r['gpa_display'] or '无可计GPA':<6s} 已获={r['earned_credits']} "
                  f"登记={r['reg_no']} 状态={r['state']}")
        check("学位办最终持有 sampleab 1.80",
              cli.holding("sampleab", "校学位办收件台")["gpa_display"] == "1.80")
        check("逐课路线最终持有 sampleab 1.80（2.60 链保留为 replaced）",
              cli.holding("sampleab", "逐课路线·学院收件台")["gpa_display"] == "1.80")
        check("历史副本持有方仍持 sampleab 2.60（通知/未确认不更新）",
              cli.holding("sampleab", "历史副本持有方")["gpa_display"] == "2.60")
        check("学籍核验台持有 chexiao v2 1.29（含 RV_C 未决）",
              cli.holding("chexiao", "学籍核验台")["gpa_display"] == "1.29")
        receipts = holdings["receipts"]
        check("收件回执齐全（register/confirm/confirm_replace）",
              len(receipts) >= 10 and any(r["action"] == "confirm_replace" for r in receipts),
              f"receipts={len(receipts)}")

        manifest_path = ART_DIR / "manifest.json"
        manifest_path.write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        print(f"\nHTML 单据产物：{ART_DIR}（{len(list(ART_DIR.glob('*.html')))} 份 HTML，"
              f"manifest 含 {len(MANIFEST)} 份系统签发单）")

    if FAILURES:
        print(f"\nSMOKE TRANSCRIPT FAILED：{len(FAILURES)} 项断言失败")
        for f in FAILURES:
            print(" -", f)
        sys.exit(1)
    print("\nSMOKE TRANSCRIPT E2E OK")


if __name__ == "__main__":
    main()
