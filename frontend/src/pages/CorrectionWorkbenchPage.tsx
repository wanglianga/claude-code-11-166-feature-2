import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { Badge, ErrorCallout, InfoCallout, statusBadge } from '../components'
import type { TxCase, TxDocument, TxItem } from '../types'
import { HtmlFrame, ISSUE_TYPE_LABEL, valueText } from './tx-shared'

export default function CorrectionWorkbenchPage() {
  const { user } = useAuth()
  const role = user?.role ?? ''
  const canEvidence = role === 'course_owner' || role === 'college_admin'
  const canApprove = role === 'registrar'
  const [tab, setTab] = useState<'open' | 'all' | 'docs'>('open')
  const [cases, setCases] = useState<TxCase[]>([])
  const [docs, setDocs] = useState<TxDocument[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [preview, setPreview] = useState<{ id: number; html: string; gpa: string | null } | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const cs = await api.get<TxCase[]>('/api/transcript/cases')
      const withDetails = await Promise.all(cs.map((c) =>
        api.get<TxCase>(`/api/transcript/cases/${c.id}`).catch(() => c)))
      setCases(withDetails)
      setDocs(await api.get<TxDocument[]>('/api/transcript/documents'))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function doPreview(c: TxCase, scope: 'approved' | 'all') {
    try {
      const pv = await api.post<{ students: { snapshot: { totals: { gpa_display: string | null } }; preview_html: string }[] }>(
        `/api/transcript/cases/${c.id}/preview`, { scope })
      setPreview({ id: c.id, html: pv.students[0].preview_html, gpa: pv.students[0].snapshot.totals.gpa_display })
    } catch (e) { setError((e as ApiError).message) }
  }

  const visible = tab === 'open' ? cases.filter((c) => c.status === 'open') : cases

  return (
    <div>
      <h1 className="page-title">更正核准与成案发布工作台</h1>
      <p className="page-desc">
        职责分离：<b>课程负责人</b>对具体成绩事实提交材料（不能核准）；<b>独立教务</b>核准拟更正值、
        处理关联组与第4日分流，并在齐核后一次原子发布成案、签发完整成绩单。任何人都不能直接编辑总 GPA。
      </p>
      <ErrorCallout message={error} />
      {notice && <div className="callout success">{notice}</div>}
      {preview && (
        <div className="card">
          <div className="flex"><strong>案 #{preview.id} 拟值预览（非正式）GPA={preview.gpa ?? '无可计GPA'}</strong>
            <span className="spacer" /><button className="btn small secondary" onClick={() => setPreview(null)}>关闭预览</button></div>
          <iframe className="html-frame" title="预览" srcDoc={preview.html} />
        </div>
      )}

      <div className="pill-row" style={{ marginBottom: 14 }}>
        {([['open', '办理中案件'], ['all', '全部案件'], ['docs', '已签发单据']] as const).map(([k, label]) => (
          <button key={k} className={`btn small ${tab === k ? '' : 'secondary'}`} onClick={() => setTab(k)}>{label}</button>
        ))}
        <span className="spacer" />
        <button className="btn small secondary" onClick={load}>刷新</button>
      </div>

      {tab !== 'docs' && visible.map((c) => (
        <CaseWorkCard key={c.id} c={c} canEvidence={canEvidence} canApprove={canApprove}
          onChanged={load} setError={setError} setNotice={setNotice} onPreview={doPreview} />
      ))}
      {tab !== 'docs' && visible.length === 0 && <div className="card muted">暂无案件。</div>}

      {tab === 'docs' && (
        <div className="card">
          <h2>全部正式成绩单单据</h2>
          <table>
            <thead><tr><th>单号</th><th>学生</th><th>政策</th><th>GPA</th><th>已获</th><th>日</th><th>状态</th><th>HTML</th><th>核验</th></tr></thead>
            <tbody>
              {docs.map((d) => (
                <tr key={d.id}>
                  <td className="mono">{d.doc_no}<br /><span className="muted">{d.verify_code}</span></td>
                  <td>{d.student_name}</td>
                  <td>{d.policy_label}</td>
                  <td><strong>{d.snapshot.totals.gpa_display ?? '无可计GPA'}</strong></td>
                  <td>{d.snapshot.totals.earned_credits}</td>
                  <td>{d.issued_day}</td>
                  <td>{statusBadge(d.status)}{d.pending.length > 0 && <div className="muted">未决{d.pending.length}</div>}</td>
                  <td><a className="btn small" href={d.html_url} target="_blank" rel="noreferrer">打开</a></td>
                  <td><a className="btn small secondary" href={`/verify?code=${d.verify_code}`} target="_blank" rel="noreferrer">核验端</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function CaseWorkCard({ c, canEvidence, canApprove, onChanged, setError, setNotice, onPreview }: {
  c: TxCase
  canEvidence: boolean
  canApprove: boolean
  onChanged: () => Promise<void>
  setError: (s: string | null) => void
  setNotice: (s: string | null) => void
  onPreview: (c: TxCase, scope: 'approved' | 'all') => Promise<void>
}) {
  const [day, setDay] = useState(c.released_day ?? c.created_day + 1)
  const [busy, setBusy] = useState(false)
  const items = c.items ?? []

  async function call(fn: () => Promise<unknown>, ok: string) {
    setBusy(true); setError(null)
    try { await fn(); setNotice(ok); await onChanged() }
    catch (e) { setError((e as ApiError).message) }
    finally { setBusy(false) }
  }

  async function release() {
    await call(() => api.post(`/api/transcript/cases/${c.id}/release`, { day }),
      `案 ${c.case_no} 已齐核原子发布并签发完整成绩单。`)
  }

  return (
    <div className="card">
      <div className="flex">
        <h2 style={{ margin: 0 }}>{c.case_no} · {c.title}</h2>
        <span className="muted">学生：{c.primary_student_name}</span>
        <span className="muted">政策：{c.policy_label}</span>
        <span className="spacer" />
        {statusBadge(c.status)}
      </div>
      <p className="muted">
        发起第{c.created_day}日 · 期限第{c.deadline_day ?? '—'}日 · 事项 {c.item_count} · 关联组 {c.group_count}
        {c.released_day !== null && <> · 发布第{c.released_day}日 · {c.released_doc_nos.join('、')}</>}
      </p>
      {c.prompt_note && <div className="callout warn">{c.prompt_note}</div>}
      {c.release_note && <div className="callout success">{c.release_note}</div>}
      {c.groups && c.groups.length > 0 && (
        <div className="callout info">不可拆关联组：{c.groups.map((g) => <div key={g.id}><b>{g.group_no}</b>：{g.description}（发布时整组原子处理）</div>)}</div>
      )}

      {items.map((it) => (
        <ItemWorkRow key={it.id} item={it} day={day} canEvidence={canEvidence} canApprove={canApprove}
          busy={busy} call={call} />
      ))}

      {c.status === 'open' && (
        <div className="flex" style={{ marginTop: 12, borderTop: '1px solid var(--line)', paddingTop: 12 }}>
          <label style={{ margin: 0 }}>办理日</label>
          <input type="number" style={{ maxWidth: 90 }} value={day} onChange={(e) => setDay(Number(e.target.value))} />
          <button className="btn small secondary" onClick={() => onPreview(c, 'approved')}>预览已核准</button>
          <button className="btn small secondary" onClick={() => onPreview(c, 'all')}>预览全案</button>
          {canApprove && (
            <>
              <SplitControl c={c} day={day} call={call} />
              <span className="spacer" />
              <button className="btn" disabled={busy} onClick={release}>齐核后一次发布成案并签发</button>
            </>
          )}
        </div>
      )}
      {c.status === 'released' && c.released_document_ids.length > 0 && (
        <div style={{ marginTop: 10 }}>
          {c.released_document_ids.map((id, i) => (
            <a key={id} className="btn small" style={{ marginRight: 8 }}
              href={`/api/transcript/documents/${id}/html`} target="_blank" rel="noreferrer">
              查看 {c.released_doc_nos[i]}
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

function ItemWorkRow({ item, day, canEvidence, canApprove, busy, call }: {
  item: TxItem
  day: number
  canEvidence: boolean
  canApprove: boolean
  busy: boolean
  call: (fn: () => Promise<unknown>, ok: string) => Promise<void>
}) {
  const [material, setMaterial] = useState('')
  const [factScore, setFactScore] = useState<number | ''>('')
  const [score, setScore] = useState<number>(
    (item.proposed_value?.score as number) ?? (item.requested_value?.score as number) ?? item.target_attempt?.score ?? 80)
  const [rejectNote, setRejectNote] = useState('')
  const isScore = item.issue_type === 'score_correction' || item.issue_type === 'attribution_swap'

  return (
    <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 12, marginBottom: 10 }}>
      <div className="flex">
        <strong>{item.item_no} · {item.course_code}</strong>
        <span className="muted">（{item.student_name}）</span>
        <span className="muted">{ISSUE_TYPE_LABEL[item.issue_type]}</span>
        {item.group_no && <Badge kind="blue">关联组 {item.group_no}</Badge>}
        <span className="spacer" />
        {statusBadge(item.status)}
      </div>
      <div className="muted" style={{ margin: '4px 0' }}>
        诉求：{item.claim} ｜ 申请值：{valueText(item.requested_value)}
        {item.target_attempt && <> ｜ 目标尝试 #{item.target_attempt.id}：{item.target_attempt.term} 第{item.target_attempt.attempt_no}序
          原分数 {item.target_attempt.score ?? item.target_attempt.attendance_state}</>}
      </div>
      {item.proposed_value && <div><b>已核准拟值：</b><Badge kind="blue">{valueText(item.proposed_value)}</Badge>
        <span className="muted">（{item.approved_by_name} 第{item.approved_day}日；{item.decision_note}）</span></div>}
      {item.materials.map((m) => (
        <div key={m.id} className="callout info" style={{ marginBottom: 6 }}>
          [{m.kind}] {m.title} — {m.provider_name} 第{m.created_day}日：{m.content}
          {m.fact_value && <div className="muted">材料事实值：{valueText(m.fact_value)}</div>}
        </div>
      ))}

      {canEvidence && item.status !== 'released' && (
        <div className="flex" style={{ marginTop: 8 }}>
          <input style={{ flex: 2 }} placeholder="事实材料说明（成绩册/原卷/退课单等）" value={material} onChange={(e) => setMaterial(e.target.value)} />
          {isScore && <input type="number" style={{ maxWidth: 120 }} placeholder="事实分数" value={factScore}
            onChange={(e) => setFactScore(e.target.value === '' ? '' : Number(e.target.value))} />}
          <button className="btn small" disabled={busy || !material.trim()}
            onClick={() => call(() => api.post(`/api/transcript/items/${item.id}/evidence`, {
              kind: 'gradebook', title: '课程负责人事实材料', content: material,
              fact_value: factScore === '' ? null : { score: factScore }, day,
            }), '事实材料已提交；等待独立教务核准。')}>
            提交事实材料
          </button>
        </div>
      )}

      {canApprove && item.status !== 'released' && (
        <div style={{ marginTop: 8, borderTop: '1px dashed var(--line)', paddingTop: 8 }}>
          <div className="flex">
            <strong>独立教务核准拟值：</strong>
            {isScore && (
              <label style={{ margin: 0 }}>分数
                <input type="number" min={0} max={100} style={{ maxWidth: 110, marginLeft: 6 }}
                  value={score} onChange={(e) => setScore(Number(e.target.value))} />
              </label>
            )}
            {item.issue_type === 'withdrawal_fix' && <Badge kind="blue">attendance_state = withdrawn</Badge>}
            {item.issue_type === 'attempt_revocation' && <Badge kind="blue">action = revoke</Badge>}
            <span className="spacer" />
            <button className="btn small" disabled={busy}
              onClick={() => {
                const value = isScore ? { score }
                  : item.issue_type === 'withdrawal_fix' ? { attendance_state: 'withdrawn' }
                  : { action: 'revoke' }
                return call(() => api.post(`/api/transcript/items/${item.id}/approve`,
                  { proposed_value: value, note: '教务依据课程负责人材料独立核准', day }),
                  `事项 ${item.item_no} 拟值已核准（发布前仍为预览）。`)
              }}>
              核准拟更正值
            </button>
            <input style={{ maxWidth: 220 }} placeholder="驳回理由（必填，具体事实/缺口）" value={rejectNote}
              onChange={(e) => setRejectNote(e.target.value)} />
            <button className="btn small danger" disabled={busy || !rejectNote.trim()}
              onClick={() => call(() => api.post(`/api/transcript/items/${item.id}/reject`,
                { note: rejectNote, day }), `事项 ${item.item_no} 已驳回并写明理由。`)}>
              驳回
            </button>
          </div>
          <InfoCallout>核准只记录“拟更正值”，不直接改 GPA；只有成案发布才原子生效。学生可补证或保争议。</InfoCallout>
        </div>
      )}
    </div>
  )
}

function SplitControl({ c, day, call }: { c: TxCase; day: number; call: (fn: () => Promise<unknown>, ok: string) => Promise<void> }) {
  const [checking, setChecking] = useState(false)
  const [blocking, setBlocking] = useState<TxItem[] | null>(null)
  const [picked, setPicked] = useState<number[]>([])
  const [reason, setReason] = useState('')

  async function check() {
    setChecking(true)
    try {
      const r = await api.post<{ blocking: { id: number }[] }>(
        `/api/transcript/cases/${c.id}/day4-check?day=${day}`)
      const ids = r.blocking.map((b) => b.id)
      setBlocking((c.items ?? []).filter((it) => ids.includes(it.id)))
      setPicked(ids)
    } catch (e) {
      // surface via callers? keep simple: throw to console
      console.error(e)
    } finally { setChecking(false) }
  }

  return (
    <>
      <button className="btn small secondary" disabled={checking} onClick={check}>第4日检查/选未明项另案</button>
      {blocking && blocking.length > 0 && (
        <span className="flex" style={{ gap: 6 }}>
          {blocking.map((it) => (
            <label key={it.id} style={{ display: 'inline-flex', gap: 4, alignItems: 'center', margin: 0 }}>
              <input type="checkbox" style={{ width: 'auto' }} checked={picked.includes(it.id)}
                onChange={(e) => setPicked(e.target.checked
                  ? [...picked, it.id] : picked.filter((x) => x !== it.id))} />
              {it.item_no} {it.course_code}
            </label>
          ))}
          <input style={{ maxWidth: 200 }} placeholder="移出理由（必填）" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn small secondary" disabled={!reason.trim() || picked.length === 0}
            onClick={() => call(() => api.post(`/api/transcript/cases/${c.id}/split`,
              { item_ids: picked, reason, day }), '未明事项（含关联组整体）已移至新案。')}>
            移出另案
          </button>
        </span>
      )}
    </>
  )
}

// Re-export for potential future use
export { HtmlFrame }
