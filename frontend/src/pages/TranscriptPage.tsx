import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { Badge, ErrorCallout, InfoCallout, statusBadge } from '../components'
import type {
  TxCase, TxDocument, TxImpact, TxAttempt, TxItem, TxVerifyResult, User,
} from '../types'
import { GpaStats, HtmlFrame, ISSUE_TYPE_LABEL, SnapshotTables, valueText } from './tx-shared'

type Policy = 'highest_valid' | 'latest_valid'

export default function TranscriptPage() {
  const { user } = useAuth()
  const isCounselor = user?.role === 'counselor'
  const [students, setStudents] = useState<User[]>([])
  const [sid, setSid] = useState<number>(user?.id ?? 0)
  const [policy, setPolicy] = useState<Policy>('highest_valid')
  const [impact, setImpact] = useState<TxImpact | null>(null)
  const [attempts, setAttempts] = useState<TxAttempt[]>([])
  const [cases, setCases] = useState<TxCase[]>([])
  const [docs, setDocs] = useState<TxDocument[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [caseDetail, setCaseDetail] = useState<TxCase | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [verifyCode, setVerifyCode] = useState('')
  const [verify, setVerify] = useState<TxVerifyResult | null>(null)

  useEffect(() => {
    if (isCounselor) {
      api.get<User[]>('/api/users?role=student').then((us) => {
        setStudents(us)
        if (!sid && us.length) setSid(us[0].id)
      }).catch(() => undefined)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const load = useCallback(async (studentId: number, pol: Policy) => {
    if (!studentId) return
    setError(null)
    try {
      const [ov, at, cs, ds] = await Promise.all([
        api.get<{ impact: TxImpact }>(`/api/transcript/students/${studentId}/overview?policy=${pol}`),
        api.get<TxAttempt[]>(`/api/transcript/students/${studentId}/attempts`),
        api.get<TxCase[]>(`/api/transcript/cases?student_id=${studentId}`),
        api.get<TxDocument[]>(`/api/transcript/documents?student_id=${studentId}`),
      ])
      setImpact(ov.impact)
      setAttempts(at)
      setCases(cs)
      setDocs(ds)
      setSelectedId(null)
      setCaseDetail(null)
    } catch (e) {
      setError((e as ApiError).message)
    }
  }, [])

  useEffect(() => {
    if (sid) load(sid, policy)
  }, [sid, policy, load])

  async function openCase(id: number) {
    setSelectedId(id)
    try {
      setCaseDetail(await api.get<TxCase>(`/api/transcript/cases/${id}`))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }

  async function refreshAll() {
    await load(sid, policy)
    if (selectedId) await openCase(selectedId)
  }

  async function runVerify(code: string) {
    if (!code.trim()) return
    try {
      setVerify(await api.get<TxVerifyResult>(`/api/verify/docs/${encodeURIComponent(code.trim())}`))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }

  const activeAttempts = useMemo(() => attempts.filter((a) => a.lifecycle === 'active'), [attempts])

  return (
    <div>
      <h1 className="page-title">成绩单、绩点与更正办理</h1>
      <p className="page-desc">
        双重修政策均真实计算（最高有效 / 最近有效，按实际学期与尝试序）；更正须经课程负责人材料与独立教务核准，
        本平台采用<b>成案发布</b>：多课齐核后一次原子生效并签发完整成绩单。正式生效前拟值仅为标注预览。
        <a href="/verify" target="_blank" rel="noreferrer" style={{ marginLeft: 10 }}>打开公开核验端 ↗</a>
      </p>

      <ErrorCallout message={error} />
      {notice && <div className="callout success">{notice}</div>}

      {isCounselor && (
        <div className="card">
          <label>选择学生（辅导员可代查代办）</label>
          <select value={sid} onChange={(e) => setSid(Number(e.target.value))}>
            {students.map((u) => <option key={u.id} value={u.id}>{u.display_name}（{u.username}）</option>)}
          </select>
        </div>
      )}

      <div className="card">
        <div className="flex" style={{ marginBottom: 12 }}>
          <strong>绩点政策（方案批准的两种重修政策，均已实现）</strong>
          <span className="spacer" />
          <div className="pill-row">
            {(['highest_valid', 'latest_valid'] as Policy[]).map((p) => (
              <button key={p} className={`btn small ${policy === p ? '' : 'secondary'}`}
                onClick={() => setPolicy(p)}>
                {p === 'highest_valid' ? '最高有效成绩（同分取较晚尝试）' : '最近有效成绩（学期+尝试序，非补录时间）'}
              </button>
            ))}
          </div>
        </div>
        {impact && (
          <>
            <GpaStats totals={impact.current.totals} policyLabel={impact.policy_label} />
            <div className="callout info">{impact.statement}</div>
            <SnapshotTables snap={impact.current} />
            {impact.earned_credit_gap > 0 && (
              <div className="callout warn">
                预审信用缺口：要求 {impact.required_credits} 学分，正式已获 {impact.current.totals.earned_credits}，
                缺口 <b>{impact.earned_credit_gap}</b> 学分。
                <ul style={{ margin: '6px 0 0 18px' }}>
                  {impact.gap_reasons.map((g, i) => (
                    <li key={i}>{g.course_code} {g.course_name}（{g.credits} 学分）：{g.reason}</li>
                  ))}
                </ul>
                {impact.preview_only_totals && (
                  <div className="muted" style={{ marginTop: 6 }}>
                    另有已核准但未发布的拟值预览 GPA 为 {impact.preview_only_totals.gpa_display ?? '无可计GPA'}
                    ，<b>不更新预审依据、不提前让学生通过</b>。
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>

      <CreateCaseCard sid={sid} attempts={activeAttempts} onCreated={async (cid) => {
        setNotice('更正案已创建；请等待课程负责人提交事实材料与独立教务核准。')
        await refreshAll()
        await openCase(cid)
      }} />

      <div className="card">
        <h2>更正案（{cases.length}）</h2>
        {cases.length === 0 && <p className="muted">尚无更正案。可在上方对具体尝试发起异议。</p>}
        <table>
          <thead><tr><th>案号</th><th>标题</th><th>政策</th><th>事项</th><th>期限</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.id}>
                <td className="mono">{c.case_no}</td>
                <td>{c.title}</td>
                <td>{c.policy_label}</td>
                <td>{c.item_count}（关联组 {c.group_count}）</td>
                <td>第 {c.deadline_day ?? '—'} 日</td>
                <td>{statusBadge(c.status)}{c.prompt_state !== 'none' && <div>{statusBadge(c.prompt_state)}</div>}</td>
                <td><button className="btn small secondary" onClick={() => openCase(c.id)}>查看/办理</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {caseDetail && (
        <CaseDetailCard
          key={caseDetail.id}
          c={caseDetail}
          isOwn={user?.role === 'student' ? caseDetail.primary_student_id === user.id : true}
          onChanged={refreshAll}
          onClose={() => { setCaseDetail(null); setSelectedId(null) }}
          setError={setError}
          setNotice={setNotice}
        />
      )}

      <div className="card">
        <h2>正式成绩单单据（不可变 HTML，含采用尝试/政策/时点/未决/替代链）</h2>
        <table>
          <thead><tr><th>单号/核验码</th><th>版本</th><th>政策</th><th>GPA</th><th>已获</th><th>签发日</th><th>状态</th><th>原件</th></tr></thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td className="mono">{d.doc_no}<br /><span className="muted">{d.verify_code}</span></td>
                <td>v{d.sequence_no} {d.kind === 'baseline' ? '初始' : d.kind === 'stage_formal' ? '阶段单' : '正式'}</td>
                <td>{d.policy_label}</td>
                <td><strong>{d.snapshot.totals.gpa_display ?? '无可计GPA'}</strong></td>
                <td>{d.snapshot.totals.earned_credits}</td>
                <td>第{d.issued_day}日</td>
                <td>{statusBadge(d.status)}{d.pending.length > 0 && <div><Badge kind="amber">未决 {d.pending.length}</Badge></div>}</td>
                <td>
                  <a className="btn small" href={d.html_url} target="_blank" rel="noreferrer">查看HTML</a>
                  <button className="btn small secondary" style={{ marginLeft: 6 }}
                    onClick={() => { setVerifyCode(d.verify_code); runVerify(d.verify_code) }}>核验</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="flex" style={{ marginTop: 14 }}>
          <input style={{ maxWidth: 320 }} placeholder="输入核验码或单号（如 VT-XXXX / TR-DEMO-0002）"
            value={verifyCode} onChange={(e) => setVerifyCode(e.target.value)} />
          <button className="btn" onClick={() => runVerify(verifyCode)}>核验单据</button>
        </div>
        {verify && (
          <div style={{ marginTop: 12 }}>
            {verify.found ? (
              <>
                <div className={`callout ${verify.hash_ok ? 'success' : 'error'}`}>
                  核验结果：{verify.lifecycle}；哈希校验：{verify.hash_ok ? '一致（原件未被篡改）' : '不一致！'}
                  {verify.replaced_by && <>；已被 {verify.replaced_by.doc_no} 替代</>}
                </div>
                {verify.doc && <HtmlFrame url={verify.doc.html_url} />}
                {verify.inbox_item && (
                  <>
                    <InfoCallout>这是收件终端登记的来件（{verify.inbox_item.source} / {verify.inbox_item.kind}）：
                      {verify.inbox_item.student_name}，GPA {verify.inbox_item.snapshot.totals.gpa_display ?? '无可计GPA'}；
                      未决事项 {verify.inbox_item.pending.length} 项。可作当前成绩登记，但不自动发放学业资格。</InfoCallout>
                    <HtmlFrame url={`/api/verify/docs/${verify.inbox_item.receipt_no}/html`} />
                  </>
                )}
              </>
            ) : <ErrorCallout message={verify.message ?? '未找到单据'} />}
          </div>
        )}
      </div>

      <div className="card">
        <h2>主任务预审与更正待办（正式生效才更新依据）</h2>
        {impact && (
          <>
            <table>
              <thead><tr><th>预审</th><th>状态</th><th>创建/确认/失效日</th><th>说明</th></tr></thead>
              <tbody>
                {impact.formal_reviews.map((r) => (
                  <tr key={r.id}>
                    <td className="mono">#{r.id}</td>
                    <td>{statusBadge(r.status)}</td>
                    <td>第{r.created_day} / {r.confirmed_day ?? '—'} / {r.basis_voided_day ?? '—'} 日</td>
                    <td className="muted">{r.result_note}</td>
                  </tr>
                ))}
                {impact.formal_reviews.length === 0 && <tr><td colSpan={4} className="muted">该学生暂无主任务整份预审。</td></tr>}
              </tbody>
            </table>
            <h2 style={{ marginTop: 16 }}>更正待办</h2>
            {impact.correction_todos.map((t) => (
              <div key={t.id} className="callout warn" style={{ marginBottom: 8 }}>
                #{t.id} [{t.kind}] {t.detail}
                <div className="muted">状态：{t.status} · 第{t.created_day}日</div>
              </div>
            ))}
            {impact.correction_todos.length === 0 && <p className="muted">暂无更正待办。</p>}
          </>
        )}
      </div>
    </div>
  )
}

// --------------------------------------------------------------------------- #
// Create case form
// --------------------------------------------------------------------------- #
function CreateCaseCard({ sid, attempts, onCreated }: {
  sid: number; attempts: TxAttempt[]; onCreated: (cid: number) => void
}) {
  const [attemptId, setAttemptId] = useState<number | ''>('')
  const [issueType, setIssueType] = useState<TxItem['issue_type']>('score_correction')
  const [score, setScore] = useState<number>(80)
  const [claim, setClaim] = useState('')
  const [groupRef, setGroupRef] = useState('')
  const [day, setDay] = useState(0)
  const [deadline, setDeadline] = useState<number>(4)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const selected = attempts.find((a) => a.id === attemptId)

  async function submit() {
    setErr(null)
    if (!attemptId) { setErr('请选择要异议的具体尝试（课号/学期/序/分数）'); return }
    setBusy(true)
    try {
      const value = issueType === 'score_correction' || issueType === 'attribution_swap'
        ? { score: Number(score) }
        : issueType === 'withdrawal_fix'
          ? { attendance_state: 'withdrawn' }
          : { action: 'revoke' }
      const body = {
        student_id: sid, day: Number(day), deadline_day: Number(deadline),
        items: [{
          course_code: selected!.course_code, target_attempt_id: attemptId,
          issue_type: issueType, claim: claim || `对 ${selected!.course_code} 该次尝试提出更正`,
          requested_value: value,
          ...(groupRef.trim() ? { group_ref: groupRef.trim(), group_description: `关联组 ${groupRef.trim()}（不可拆）` } : {}),
        }],
      }
      const c = await api.post<TxCase>('/api/transcript/cases', body)
      onCreated(c.id)
      setClaim('')
    } catch (e) {
      setErr((e as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card">
      <h2>发起成绩单更正（针对具体尝试 / 归属 / 分数）</h2>
      <p className="muted">学生的诉求只是<b>申请值</b>；课程负责人给事实材料、独立教务核准拟更正值后，才可能在成案发布时生效。软件与学生都不能直接改总 GPA。</p>
      <ErrorCallout message={err} />
      <div className="grid2">
        <div className="field">
          <label>目标尝试（原件保留，可查学期/尝试序/补录日）</label>
          <select value={attemptId} onChange={(e) => {
            const v = Number(e.target.value)
            setAttemptId(v)
            const a = attempts.find((x) => x.id === v)
            if (a && a.score !== null && a.score !== undefined) setScore(a.score)
          }}>
            <option value="">— 选择具体尝试 —</option>
            {attempts.map((a) => (
              <option key={a.id} value={a.id}>
                #{a.id} {a.course_code}《{a.course_name}》 {a.term} 第{a.attempt_no}序
                {' '}分数={a.score === null ? a.attendance_state : a.score}（补录第{a.recorded_day}日）
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>更正类型</label>
          <select value={issueType} onChange={(e) => setIssueType(e.target.value as TxItem['issue_type'])}>
            {Object.entries(ISSUE_TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        {(issueType === 'score_correction' || issueType === 'attribution_swap') && (
          <div className="field">
            <label>申请更正分数（0–100 整数）</label>
            <input type="number" min={0} max={100} value={score} onChange={(e) => setScore(Number(e.target.value))} />
          </div>
        )}
        <div className="field">
          <label>关联组标识（多课/跨人依赖更正填写同一标识，将不可拆、原子处理）</label>
          <input value={groupRef} placeholder="例如 swap-courses-01；留空表示单事项" onChange={(e) => setGroupRef(e.target.value)} />
        </div>
        <div className="field">
          <label>发起演示日</label>
          <input type="number" value={day} onChange={(e) => setDay(Number(e.target.value))} />
        </div>
        <div className="field">
          <label>材料齐备期限日（第4日分流用）</label>
          <input type="number" value={deadline} onChange={(e) => setDeadline(Number(e.target.value))} />
        </div>
      </div>
      <div className="field">
        <label>异议说明（事实经过、证据线索）</label>
        <textarea rows={2} value={claim} onChange={(e) => setClaim(e.target.value)} />
      </div>
      <button className="btn" disabled={busy} onClick={submit}>{busy ? '提交中…' : '提交更正案'}</button>
    </div>
  )
}

// --------------------------------------------------------------------------- #
// Case detail + student responses / day-4 choice / preview
// --------------------------------------------------------------------------- #
function CaseDetailCard({ c, isOwn, onChanged, onClose, setError, setNotice }: {
  c: TxCase
  isOwn: boolean
  onChanged: () => Promise<void>
  onClose: () => void
  setError: (s: string | null) => void
  setNotice: (s: string | null) => void
}) {
  const [reply, setReply] = useState('')
  const [preview, setPreview] = useState<{ scope: string; html: string; totals: TxTotalsLike } | null>(null)
  const [check, setCheck] = useState<{ blocking: { id: number; item_no: string; course_code: string }[]; prompt?: string } | null>(null)
  const [day, setDay] = useState(c.deadline_day ?? 4)
  const [busy, setBusy] = useState(false)
  const items = c.items ?? []

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true)
    setError(null)
    try {
      await fn()
      setNotice(ok)
      await onChanged()
    } catch (e) {
      setError((e as ApiError).message)
    } finally {
      setBusy(false)
    }
  }

  async function doPreview(scope: 'approved' | 'all') {
    try {
      const pv = await api.post<{ students: { snapshot: { totals: TxTotalsLike }; preview_html: string }[] }>(
        `/api/transcript/cases/${c.id}/preview`, { scope })
      const st = pv.students[0]
      setPreview({ scope, html: st.preview_html, totals: st.snapshot.totals })
    } catch (e) { setError((e as ApiError).message) }
  }

  async function day4() {
    try {
      const r = await api.post<{ blocking: { id: number; item_no: string; course_code: string }[]; prompt?: string }>(
        `/api/transcript/cases/${c.id}/day4-check?day=${day}`)
      setCheck(r)
    } catch (e) { setError((e as ApiError).message) }
  }

  return (
    <div className="card">
      <div className="flex">
        <h2 style={{ margin: 0 }}>更正案 {c.case_no} · {c.title}</h2>
        <span className="spacer" />
        {statusBadge(c.status)}
        <button className="btn small secondary" onClick={onClose}>关闭</button>
      </div>
      <p className="muted">
        政策：{c.policy_label} ｜ 生效办法：成案发布（齐核后一次原子生效、一次签发完整单）｜
        发起第{c.created_day}日 ｜ 期限第{c.deadline_day ?? '—'}日
        {c.released_day !== null && <> ｜ 已于第{c.released_day}日发布：{c.released_doc_nos.join('、')}</>}
      </p>
      {c.prompt_note && <div className="callout warn">{c.prompt_note}</div>}
      {c.release_note && <div className="callout success">{c.release_note}</div>}

      {c.groups && c.groups.length > 0 && (
        <div className="callout info">不可拆关联组：
          {c.groups.map((g) => <div key={g.id}><Badge kind="blue">{g.group_no}</Badge> {g.description}</div>)}
        </div>
      )}

      {items.map((it: TxItem) => (
        <div key={it.id} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 12, marginBottom: 12 }}>
          <div className="flex">
            <strong>{it.item_no} · {it.course_code}</strong>
            <span className="muted">（{it.student_name}）</span>
            <span className="spacer" />
            {statusBadge(it.status)}
          </div>
          <div className="muted" style={{ margin: '4px 0' }}>类型：{ISSUE_TYPE_LABEL[it.issue_type] ?? it.issue_type}</div>
          <div>学生诉求：{it.claim}　<span className="muted">申请值：{valueText(it.requested_value)}</span></div>
          {it.target_attempt && (
            <div className="muted">
              目标尝试 #{it.target_attempt.id}：{it.target_attempt.term} 第{it.target_attempt.attempt_no}序
              分数={it.target_attempt.score ?? it.target_attempt.attendance_state}
              （补录第{it.target_attempt.recorded_day}日；生命周期 {it.target_attempt.lifecycle}）
            </div>
          )}
          <div style={{ margin: '6px 0' }}>
            <b>教务核准拟值：</b>
            {it.proposed_value ? <Badge kind="blue">{valueText(it.proposed_value)}</Badge> : <span className="muted">尚未核准（发布前仅可预览）</span>}
            {it.approved_by_name && <span className="muted">　核准人：{it.approved_by_name} 第{it.approved_day}日；{it.decision_note}</span>}
            {it.decision_note && it.status === 'rejected' && <div className="callout error" style={{ marginTop: 6 }}>驳回理由：{it.decision_note}</div>}
          </div>
          {it.materials.map((m) => (
            <div key={m.id} className="callout info" style={{ marginBottom: 6 }}>
              [{m.kind}] {m.title} — {m.provider_name}（第{m.created_day}日）：{m.content}
              {m.fact_value && <div className="muted">事实值：{valueText(m.fact_value)}</div>}
            </div>
          ))}
          {it.student_response && <div className="callout warn">学生回应：{it.student_response}</div>}

          {isOwn && c.status === 'open' && it.status !== 'released' && (
            <div className="flex" style={{ marginTop: 8 }}>
              <input style={{ flex: 1 }} placeholder="补充证据 / 对核准意见的回应" value={reply}
                onChange={(e) => setReply(e.target.value)} />
              <button className="btn small" disabled={busy || !reply.trim()}
                onClick={() => act(() => api.post(`/api/transcript/items/${it.id}/student-response`,
                  { content: reply, supplement: true, dispute: false, day }), '补证材料已提交，事项回到办理中。')}>
                提交补证
              </button>
              <button className="btn small danger" disabled={busy || !reply.trim()}
                onClick={() => act(() => api.post(`/api/transcript/items/${it.id}/student-response`,
                  { content: reply, supplement: false, dispute: true, day }), '已记录学生不接受意见、保留争议；案件不因此关闭。')}>
                不接受·保争议
              </button>
            </div>
          )}
        </div>
      ))}

      {c.status === 'open' && (
        <div className="card" style={{ background: '#f8fafd', marginBottom: 12 }}>
          <div className="flex">
            <strong>拟值预览（非正式单据）</strong>
            <span className="spacer" />
            <button className="btn small secondary" onClick={() => doPreview('approved')}>预览已核准范围</button>
            <button className="btn small secondary" onClick={() => doPreview('all')}>预览全案申请值</button>
          </div>
          {preview && (
            <div style={{ marginTop: 10 }}>
              <div className="callout warn">预览范围：{preview.scope === 'approved' ? '仅已教务核准项' : '全案（含学生申请值）'}；
                拟值尚未生效，GPA 预览 = {preview.totals.gpa_display ?? '无可计GPA'}，不得作为正式登记依据。</div>
              <iframe className="html-frame" title="预览 HTML" srcDoc={preview.html} />
            </div>
          )}
          <div className="flex" style={{ marginTop: 12 }}>
            <label style={{ margin: 0 }}>检查日</label>
            <input type="number" style={{ maxWidth: 100 }} value={day} onChange={(e) => setDay(Number(e.target.value))} />
            <button className="btn small secondary" onClick={day4}>材料齐备 / 第4日检查</button>
          </div>
          {check && (
            <div style={{ marginTop: 8 }}>
              {check.blocking.length > 0 ? (
                <>
                  <div className="callout warn">仍有未结事项：{check.blocking.map((b) => `${b.item_no}(${b.course_code})`).join('、')}。
                    学生可确认把未明项另案并发布已准范围；不确认则保未完成，系统不默认放弃。</div>
                  {isOwn && (
                    <div className="flex">
                      <button className="btn small" disabled={busy}
                        onClick={() => act(() => api.post(`/api/transcript/cases/${c.id}/confirm-partial-release`, {
                          decision: 'split_release', item_ids: check.blocking.map((b) => b.id),
                          reason: `第${day}日证据不足，学生确认未明项另案`, day,
                        }), '已将未明项整体移入新案，并原子发布已准范围。')}>
                        确认未明项另案·发布已准范围
                      </button>
                      <button className="btn small secondary" disabled={busy}
                        onClick={() => act(() => api.post(`/api/transcript/cases/${c.id}/confirm-partial-release`, {
                          decision: 'keep_waiting', day,
                        }), '已记录：学生选择保未完成、继续补证；本案保持打开。')}>
                        不确认·保未完成
                      </button>
                    </div>
                  )}
                </>
              ) : <div className="callout success">全部事项已核准，可由教务在工作台一次发布。</div>}
            </div>
          )}
        </div>
      )}

      {c.released_document_ids.length > 0 && (
        <div>
          <strong>本案签发的完整成绩单：</strong>
          {c.released_doc_nos.map((no, i) => {
            const docId = c.released_document_ids[i]
            return <a key={no} className="btn small" style={{ marginLeft: 8 }}
              href={`/api/transcript/documents/${docId}/html`} target="_blank" rel="noreferrer">{no} HTML</a>
          })}
        </div>
      )}
    </div>
  )
}

type TxTotalsLike = TxImpact['current']['totals']
