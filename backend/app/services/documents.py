"""Immutable HTML transcript document rendering.

Every issued transcript is a self-contained HTML page (inline CSS, escaped
dynamic text) frozen from a canonical snapshot. The stored HTML is never
rewritten when a newer transcript replaces it; verification reads the frozen
document and the database lifecycle separately.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from html import escape
from typing import Any

from .gpa import POLICIES, GRADE_SCALE


def canonical_hash(payload: dict[str, Any]) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def html_hash(html: str) -> str:
    return hashlib.sha256(html.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _row(d: dict[str, Any], *keys: str, default: str = "") -> str:
    for k in keys:
        if k in d and d[k] is not None:
            return str(d[k])
    return default


def render_transcript_html(
    *,
    doc_no: str,
    verify_code: str,
    student_name: str,
    student_username: str,
    snapshot: dict[str, Any],
    issued_day: int,
    issued_at: datetime | None = None,
    effective_day: int | None = None,
    kind: str = "formal",
    pending_items: list[dict[str, Any]] | None = None,
    replaces: dict[str, Any] | None = None,
    case_info: dict[str, Any] | None = None,
    verification_base: str = "/api/verify/docs",
    preview: bool = False,
) -> str:
    """Render the complete transcript HTML.

    ``preview=True`` renders a clearly watermarked preview that carries no
    verification code and must never be registered as a formal document.
    """
    pending_items = pending_items or []
    totals = snapshot.get("totals", {})
    policy = snapshot.get("policy", "highest_valid")
    policy_meta = POLICIES.get(policy, {"label": policy, "rule": ""})
    issued_iso = (issued_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")

    if preview:
        banner = (
            '<div class="banner preview-banner">预览稿 · 非正式成绩单：'
            "其中拟更正值尚未正式生效，不得作为成绩登记或学业资格依据。</div>"
        )
        doc_no_line = "预览（无正式单号）"
        verify_line = "—（预览无核验码）"
    elif kind == "stage_formal":
        banner = (
            '<div class="banner stage-banner">阶段正式单：本单在成案/逐课办理过程中签发，'
            "明确标注未决事项；可作当前成绩登记，但不据此自动发放最终学业资格。</div>"
        )
        doc_no_line = doc_no
        verify_line = verify_code
    else:
        banner = ""
        doc_no_line = doc_no
        verify_line = verify_code

    scale_rows = "".join(
        f"<tr><td>≥ {b['min_score'] if b['min_score'] else 0}</td>"
        f"<td>{b['grade_point']}</td></tr>" for b in GRADE_SCALE[:-1]
    )

    adopted_rows = []
    for l in snapshot.get("lines", []):
        virtual = '<span class="tag virtual">拟值预览</span>' if l.get("is_virtual") else ""
        adopted_rows.append(
            "<tr>"
            f"<td>{escape(l['course_code'])}<br><span class='muted'>{escape(l['course_name'])}</span></td>"
            f"<td class='num'>{l['credits']}</td>"
            f"<td>{escape(l['term'])} · 第{l['attempt_no']}序<br><span class='muted'>尝试 #{l.get('attempt_id') or '虚拟'}</span></td>"
            f"<td class='num score'>{l['score']}</td>"
            f"<td class='num'>{l['grade_point']}</td>"
            f"<td class='num'>{l['points']}</td>"
            f"<td>{'已获学分' if l['earned'] else '未通过·不计已获学分（仍计分母）'}</td>"
            f"<td class='basis'>{escape(l['basis'])} {virtual}</td>"
            "</tr>"
        )
    adopted_table = (
        "<table><thead><tr>"
        "<th>课程</th><th>学分</th><th>采用尝试（学期/序）</th><th>分数</th>"
        "<th>绩点</th><th>学分×绩点</th><th>已获学分</th><th>采用依据</th>"
        "</tr></thead><tbody>" + "".join(adopted_rows) + "</tbody></table>"
        if adopted_rows else "<p class='muted'>本政策下没有可计绩点的 graded 尝试。</p>"
    )

    excluded_rows = []
    for e in snapshot.get("excluded", []):
        score = "—" if e.get("score") is None else e["score"]
        excluded_rows.append(
            "<tr>"
            f"<td>{escape(e['course_code'])}<br><span class='muted'>{escape(e['course_name'])}</span></td>"
            f"<td class='num'>{e['credits']}</td>"
            f"<td>{escape(e['term'])} · 第{e['attempt_no']}序<br><span class='muted'>尝试 #{e.get('attempt_id') or '虚拟'}</span></td>"
            f"<td class='num'>{score}</td>"
            f"<td>{escape(e['attendance_state'])} / {escape(e['lifecycle'])}</td>"
            f"<td class='basis'>{escape(e['reason'])}</td>"
            "</tr>"
        )
    excluded_table = (
        "<table><thead><tr><th>课程</th><th>学分</th><th>尝试</th><th>分数</th>"
        "<th>状态/生命周期</th><th>未采用或不计入原因</th></tr></thead><tbody>"
        + "".join(excluded_rows) + "</tbody></table>"
        if excluded_rows else "<p class='muted'>无其他尝试记录。</p>"
    )

    if totals.get("has_gpa"):
        gpa_big = escape(totals["gpa_display"])
        gpa_exact = escape(totals.get("gpa_exact") or "")
        gpa_formula = (
            f"GPA = ({totals['points_num']}) / ({totals['counted_credits']}) "
            f"= {gpa_exact} ≈ <strong>{gpa_big}</strong>（两位小数，非负四舍五入）"
        )
    else:
        gpa_big = "无可计GPA"
        gpa_formula = "所采用课次的计绩点学分为 0（无有效 graded 尝试），按规则显示“无可计GPA”，不记为 0。"

    pending_html = ""
    if pending_items:
        lis = []
        for p in pending_items:
            lis.append(
                "<li>"
                f"<strong>{escape(p.get('item_no',''))} · {escape(p.get('course_code',''))}</strong> "
                f"（{escape(p.get('issue_type',''))}，状态：{escape(p.get('status',''))}）："
                f"{escape(p.get('summary',''))}"
                + (f" <span class='muted'>关联组 {escape(p['group_no'])} 不可拆</span>" if p.get("group_no") else "")
                + "</li>"
            )
        pending_html = (
            '<section class="block pending"><h2>未决事项（本单签发时仍未结）</h2>'
            "<ul class='pending-list'>" + "".join(lis) + "</ul>"
            "<p class='muted'>本单GPA与学分仅反映已正式核准范围；未决事项不得被当作无异议结论，"
            "核验端可将本单登记为当前成绩，但不会据此自动发放最终学业资格。</p></section>"
        )

    replace_html = ""
    if replaces:
        replace_html = (
            '<section class="block replace"><h2>单据替代关系</h2>'
            f"<p>本单替代历史单据 <strong>{escape(replaces.get('doc_no',''))}</strong>"
            f"（签发日 第{replaces.get('issued_day','?')}日，原GPA "
            f"{escape(str(replaces.get('gpa_display') or '无可计GPA'))}）。"
            "历史原件仍可只读核验，内容不被悄悄替换；外部无法收回的未知副本以本说明为准。</p></section>"
        )

    case_html = ""
    if case_info:
        case_html = (
            '<section class="block"><h2>更正办理案</h2>'
            f"<p>案号 <span class='mono'>{escape(case_info.get('case_no',''))}</span> "
            f"《{escape(case_info.get('title',''))}》；生效办法："
            f"<strong>成案发布（多课齐核后一次原子生效、一次签发）</strong>；"
            f"本案发布日：第{issued_day}日。</p></section>"
        )

    verify_block = ""
    if not preview:
        verify_url = f"{verification_base}/{verify_code}"
        verify_block = (
            '<section class="block verify"><h2>核验</h2>'
            f"<p>核验码：<span class='mono big-code'>{escape(verify_code)}</span><br>"
            f"核验入口：<span class='mono'>{escape(verify_url)}</span> "
            "（或在核验端输入核验码/单号）。文档载荷哈希："
            f"<span class='mono hash'>{escape(snapshot.get('payload_hash',''))}</span></p>"
            "<p class='muted'>核验结果会同时给出单据生命周期（当前/待更正/已被替代）、"
            "未决事项与替代链；哈希不一致即非本系统签发原件。</p></section>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(doc_no_line)} 成绩与绩点正式成绩单</title>
<style>
  body {{ font-family: 'PingFang SC','Microsoft YaHei','Segoe UI',sans-serif; color:#1f2733;
         background:#eef1f6; margin:0; padding:28px; }}
  .sheet {{ max-width: 980px; margin:0 auto; background:#fff; border:1px solid #d3dae8;
            border-radius:14px; padding:34px 40px; box-shadow:0 6px 24px rgba(24,35,58,.08); }}
  header.head {{ border-bottom:3px solid #18233a; padding-bottom:16px; margin-bottom:18px; }}
  h1 {{ font-size:24px; margin:0 0 6px; color:#18233a; }}
  .school {{ color:#2f5bd8; font-weight:700; letter-spacing:2px; }}
  .meta {{ display:flex; flex-wrap:wrap; gap:6px 26px; font-size:13px; color:#475467; margin-top:10px; }}
  .meta b {{ color:#1f2733; }}
  .banner {{ border-radius:10px; padding:12px 16px; margin:14px 0 18px; font-size:14px; font-weight:600; }}
  .preview-banner {{ background:#fdeceb; color:#b42318; border:1px solid #f3c2bd; }}
  .stage-banner {{ background:#fdf3e2; color:#b45309; border:1px solid #f0d8b0; }}
  .block {{ margin:22px 0; }}
  h2 {{ font-size:16px; margin:0 0 10px; color:#18233a; border-left:4px solid #2f5bd8; padding-left:10px; }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; margin:6px 0; }}
  th,td {{ border:1px solid #dde3ee; padding:7px 8px; text-align:left; vertical-align:top; }}
  th {{ background:#f6f8fd; color:#475467; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  td.score {{ font-weight:700; }}
  .muted {{ color:#667085; font-size:11.5px; }}
  .basis {{ font-size:11.5px; color:#475467; max-width:260px; }}
  .tag {{ display:inline-block; padding:1px 7px; border-radius:999px; font-size:11px; }}
  .tag.virtual {{ background:#fdeceb; color:#b42318; }}
  .totals {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin:14px 0; }}
  .stat {{ background:#f6f8fd; border:1px solid #dde3ee; border-radius:10px; padding:14px; text-align:center; }}
  .stat .v {{ font-size:24px; font-weight:800; color:#18233a; }}
  .stat .l {{ font-size:12px; color:#667085; margin-top:4px; }}
  .gpa-line {{ background:#eaf0fe; border:1px solid #c6d4f5; border-radius:10px; padding:12px 16px; font-size:14px; }}
  .pending {{ background:#fffaf0; border:1px solid #f0d8b0; border-radius:10px; padding:14px 18px; }}
  .pending-list {{ margin:6px 0; padding-left:20px; }}
  .pending-list li {{ margin:6px 0; font-size:13px; }}
  .replace {{ background:#f4f6fa; border:1px solid #dde3ee; border-radius:10px; padding:14px 18px; }}
  .verify {{ background:#f0f7f1; border:1px solid #b7e0c4; border-radius:10px; padding:14px 18px; }}
  .big-code {{ font-size:16px; letter-spacing:2px; }}
  .hash {{ word-break:break-all; font-size:11px; }}
  .scale {{ display:flex; gap:8px; flex-wrap:wrap; margin:6px 0; }}
  .scale span {{ background:#eef1f6; border-radius:6px; padding:3px 9px; font-size:12px; }}
  footer {{ margin-top:26px; border-top:1px solid #dde3ee; padding-top:12px; color:#667085; font-size:12px;
            display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
  .seal {{ color:#b42318; border:2px solid #b42318; border-radius:8px; padding:6px 14px; font-weight:700;
           transform:rotate(-6deg); display:inline-block; }}
  @media print {{ body {{ background:#fff; padding:0; }} .sheet {{ box-shadow:none; border:0; }} }}
</style>
</head>
<body>
<div class="sheet">
  <header class="head">
    <div class="school">虚构智能科学与技术大学 · 教务处（演示系统，非真实学籍文件）</div>
    <h1>本科成绩与绩点正式成绩单</h1>
    <div class="meta">
      <span>姓名：<b>{escape(student_name)}</b>（账号 {escape(student_username)}）</span>
      <span>单号：<span class="mono">{escape(doc_no_line)}</span></span>
      <span>采用政策：<b>{escape(policy_meta['label'])}</b></span>
      <span>生效日（演示日）：第 {effective_day if effective_day is not None else issued_day} 日</span>
      <span>签发时点：{escape(issued_iso)}</span>
    </div>
    <div class="meta"><span class="muted">政策规则：{escape(policy_meta['rule'])}</span></div>
  </header>

  {banner}

  <section class="block">
    <h2>一、绩点换算与合计口径</h2>
    <div class="scale">
      <span>90–100 → 4.0</span><span>80–89 → 3.0</span><span>70–79 → 2.0</span>
      <span>60–69 → 1.0</span><span>0–59 → 0</span>
    </div>
    <div class="totals">
      <div class="stat"><div class="v">{gpa_big}</div><div class="l">GPA（两位小数·四舍五入）</div></div>
      <div class="stat"><div class="v">{totals.get('counted_credits', 0)}</div><div class="l">计 GPA 学分（分母）</div></div>
      <div class="stat"><div class="v">{totals.get('earned_credits', 0)}</div><div class="l">正式已获学分</div></div>
      <div class="stat"><div class="v">{totals.get('points_num', 0)}/{totals.get('counted_credits', 0)}</div><div class="l">精确分子/分母</div></div>
    </div>
    <div class="gpa-line">{gpa_formula}</div>
    <p class="muted">未通过的采用课次仍计入 GPA 分母（绩点 0）但不增加已获学分；批准退课不计分母；在修与未知不冒零分、不计分母。
    本单不指定全量/累计等其他聚合算法，GPA 仅按上表“所采用课次”计算。</p>
  </section>

  <section class="block">
    <h2>二、所采用课次与逐课计算（{len(snapshot.get('lines', []))} 门）</h2>
    {adopted_table}
  </section>

  <section class="block">
    <h2>三、其余尝试与不计入记录（原件全部保留）</h2>
    {excluded_table}
  </section>

  {case_html}
  {pending_html}
  {replace_html}
  {verify_block}

  <footer>
    <span>本单据由本地演示系统按真实办理流程生成；事实由课程负责人材料与独立教务核准，软件与学生均不能直接改写总 GPA。</span>
    <span class="seal">教务处 · 成绩专用章（虚构）</span>
  </footer>
</div>
</body>
</html>"""
