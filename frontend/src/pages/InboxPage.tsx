import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { Badge, ErrorCallout, statusBadge } from '../components'
import type { TxDocument, TxHoldings, TxInboxItem, TxRegistration, TxVerifyResult } from '../types'

type Tab = 'verify' | 'register' | 'holdings' | 'intake'

export default function InboxPage() {
  const { user } = useAuth()
  const [tab, setTab] = useState<Tab>('verify')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  return (
    <div>
      <h1 className="page-title">本地收件登记与核验端</h1>
      <p className="page-desc">
        收件台可核验系统签发的不可变 HTML 成绩单，也可接收标明未决事项的阶段正式单作当前成绩登记；
        登记须经收件人确认替换，旧登记保留不删。<b>本端不据此自动发放最终学业资格</b>。
        当前岗位：{user?.display_name}（{user?.role}）。
        <a href="/verify" target="_blank" rel="noreferrer" style={{ marginLeft: 10 }}>打开公开核验页 ↗</a>
      </p>
      <ErrorCallout message={error} />
      {notice && <div className="callout success">{notice}</div>}

      <div className="pill-row" style={{ marginBottom: 14 }}>
        {([['verify', '单据核验'], ['register', '收件登记/确认'], ['holdings', '谁持哪版核对'], ['intake', '导入外部/阶段来件']] as [Tab, string][])
          .map(([k, label]) => (
            <button key={k} className={`btn small ${tab === k ? '' : 'secondary'}`} onClick={() => setTab(k)}>{label}</button>
          ))}
      </div>

      {tab === 'verify' && <VerifyPanel setError={setError} />}
      {tab === 'register' && <RegisterPanel setError={setError} setNotice={setNotice} />}
      {tab === 'holdings' && <HoldingsPanel setError={setError} />}
      {tab === 'intake' && <IntakePanel setError={setError} setNotice={setNotice} />}
    </div>
  )
}

function VerifyPanel({ setError }: { setError: (s: string | null) => void }) {
  const [code, setCode] = useState('')
  const [result, setResult] = useState<TxVerifyResult | null>(null)

  async function run() {
    if (!code.trim()) return
    try {
      setResult(await api.get<TxVerifyResult>(`/api/verify/docs/${encodeURIComponent(code.trim())}`))
    } catch (e) { setError((e as ApiError).message) }
  }

  const htmlCode = result?.doc?.verify_code ?? result?.inbox_item?.receipt_no ?? code.trim()

  return (
    <div className="card">
      <div className="flex">
        <input style={{ maxWidth: 380 }} placeholder="核验码 / 单号 / 来件回执号（VT-…、TR-DEMO-…、RCV-…、外部单号）"
          value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && run()} />
        <button className="btn" onClick={run}>核验</button>
        <a className="btn secondary" href={`/api/verify/docs/${encodeURIComponent(htmlCode)}/html`} target="_blank" rel="noreferrer">
          直接打开原件 HTML
        </a>
      </div>
      {result && (
        <div style={{ marginTop: 14 }}>
          {result.found ? (
            <>
              <div className={`callout ${result.hash_ok === false ? 'error' : 'success'}`}>
                渠道：{result.channel === 'issued_document' ? '本系统签发单' : '收件来件'}；
                生命周期/结论：<b>{result.lifecycle}</b>；
                哈希：{result.hash_ok === undefined ? '来件包（按接收内容留存）' : result.hash_ok ? '一致' : '不一致'}
                {result.replaced_by && <>；已被 <b>{result.replaced_by.doc_no}</b> 替代</>}
                {result.replaces_chain && result.replaces_chain.length > 0 && (
                  <div className="muted">替代链（旧→新）：{result.replaces_chain.map((c) => `${c.doc_no}(${c.status})`).join(' → ')}</div>
                )}
              </div>
              {result.doc && (
                <table>
                  <tbody>
                    <tr><th>学生</th><td>{result.doc.student_name}（#{result.doc.student_id}）</td>
                      <th>政策</th><td>{result.doc.policy_label}</td></tr>
                    <tr><th>GPA</th><td><strong>{result.doc.snapshot.totals.gpa_display ?? '无可计GPA'}</strong>
                      （精确 {result.doc.snapshot.totals.gpa_exact ?? '—'}）</td>
                      <th>学分</th><td>分母 {result.doc.snapshot.totals.counted_credits} / 已获 {result.doc.snapshot.totals.earned_credits}</td></tr>
                    <tr><th>生效/签发</th><td>第 {result.doc.effective_day} 日 / {result.doc.issued_at}</td>
                      <th>未决</th><td>{result.doc.pending.length} 项 {result.doc.pending.map((p) => p.course_code).join('、')}</td></tr>
                  </tbody>
                </table>
              )}
              {result.inbox_item && (
                <table>
                  <tbody>
                    <tr><th>来件</th><td>{result.inbox_item.receipt_no}（{result.inbox_item.external_doc_no}，{result.inbox_item.kind}）</td>
                      <th>学生</th><td>{result.inbox_item.student_name}</td></tr>
                    <tr><th>GPA</th><td>{result.inbox_item.snapshot.totals.gpa_display ?? '无可计GPA'}</td>
                      <th>未决</th><td>{result.inbox_item.pending.length} 项</td></tr>
                  </tbody>
                </table>
              )}
              <iframe className="html-frame" title="核验原件" src={`/api/verify/docs/${encodeURIComponent(htmlCode)}/html`} />
            </>
          ) : <ErrorCallout message={result.message ?? '未找到'} />}
        </div>
      )}
    </div>
  )
}

function RegisterPanel({ setError, setNotice }: { setError: (s: string | null) => void; setNotice: (s: string | null) => void }) {
  const [docs, setDocs] = useState<TxDocument[]>([])
  const [items, setItems] = useState<TxInboxItem[]>([])
  const [regs, setRegs] = useState<TxRegistration[]>([])
  const [docId, setDocId] = useState<number | ''>('')
  const [itemId, setItemId] = useState<number | ''>('')
  const [recipient, setRecipient] = useState('校学位办收件台')
  const [day, setDay] = useState(3)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setDocs(await api.get<TxDocument[]>('/api/transcript/documents'))
    setItems(await api.get<TxInboxItem[]>('/api/inbox/items'))
    const h = await api.get<TxHoldings>('/api/inbox/holdings')
    setRegs(h.registrations)
  }, [])
  useEffect(() => { load().catch((e) => setError((e as ApiError).message)) }, [load, setError])

  async function register() {
    if (!recipient.trim() || (docId === '' && itemId === '')) { setError('请选择单据/来件并填写收件方'); return }
    setBusy(true); setError(null)
    try {
      await api.post('/api/inbox/registrations', {
        doc_id: docId === '' ? null : docId,
        inbox_item_id: itemId === '' ? null : itemId,
        recipient, day,
      })
      setNotice('已登记为收件记录；请在下方由收件人确认（替换旧持有）。')
      setDocId(''); setItemId('')
      await load()
    } catch (e) { setError((e as ApiError).message) } finally { setBusy(false) }
  }

  async function ack(r: TxRegistration) {
    setBusy(true); setError(null)
    try {
      await api.post(`/api/inbox/registrations/${r.id}/acknowledge`, { day })
      setNotice(`登记 ${r.reg_no} 已确认${r.state === 'confirmed' ? '' : '；若该收件方有旧持有，已自动标记替换并留痕'}。`)
      await load()
    } catch (e) { setError((e as ApiError).message) } finally { setBusy(false) }
  }

  return (
    <div>
      <div className="card">
        <h2>新增收件登记</h2>
        <div className="grid2">
          <div className="field">
            <label>本系统签发单（按单号）</label>
            <select value={docId} onChange={(e) => { setDocId(e.target.value === '' ? '' : Number(e.target.value)); setItemId('') }}>
              <option value="">— 选择系统单据 —</option>
              {docs.map((d) => <option key={d.id} value={d.id}>{d.doc_no} · {d.student_name} · {d.snapshot.totals.gpa_display ?? '无GPA'} · {d.status}</option>)}
            </select>
          </div>
          <div className="field">
            <label>或已导入来件（含外部/阶段单）</label>
            <select value={itemId} onChange={(e) => { setItemId(e.target.value === '' ? '' : Number(e.target.value)); setDocId('') }}>
              <option value="">— 选择收件来件 —</option>
              {items.map((i) => <option key={i.id} value={i.id}>{i.receipt_no} · {i.external_doc_no} · {i.student_name} · {i.kind}</option>)}
            </select>
          </div>
          <div className="field"><label>收件方</label><input value={recipient} onChange={(e) => setRecipient(e.target.value)} /></div>
          <div className="field"><label>登记日（演示日）</label><input type="number" value={day} onChange={(e) => setDay(Number(e.target.value))} /></div>
        </div>
        <button className="btn" disabled={busy} onClick={register}>登记收件</button>
      </div>

      <div className="card">
        <h2>登记与确认链（旧记录不删除）</h2>
        <table>
          <thead><tr><th>登记号</th><th>收件方</th><th>学生</th><th>GPA/已获</th><th>登记日</th><th>状态</th><th>替换关系</th><th>确认</th></tr></thead>
          <tbody>
            {regs.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.reg_no}</td>
                <td>{r.recipient}</td>
                <td>{r.student_name}</td>
                <td>{r.gpa_display ?? '无可计GPA'} / {r.earned_credits ?? '—'}</td>
                <td>第{r.registered_day}日{r.confirmed_day !== null && ` / 确认第${r.confirmed_day}日`}</td>
                <td>{statusBadge(r.state)}</td>
                <td className="muted">{r.replaces_id ? `替换 REG#${r.replaces_id}` : ''}{r.replaced_by_id ? ` 被 REG#${r.replaced_by_id} 替换` : ''}</td>
                <td>{r.state === 'registered'
                  ? <button className="btn small" disabled={busy} onClick={() => ack(r)}>收件人确认</button>
                  : <Badge kind="green">已确认</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function HoldingsPanel({ setError }: { setError: (s: string | null) => void }) {
  const [h, setH] = useState<TxHoldings | null>(null)
  const [sid, setSid] = useState('')
  const [recipient, setRecipient] = useState('')

  const load = useCallback(async () => {
    const q = new URLSearchParams()
    if (sid.trim()) q.set('student_id', sid.trim())
    if (recipient.trim()) q.set('recipient', recipient.trim())
    setH(await api.get<TxHoldings>(`/api/inbox/holdings?${q.toString()}`))
  }, [sid, recipient])
  useEffect(() => { load().catch((e) => setError((e as ApiError).message)) }, [load, setError])

  return (
    <div className="card">
      <h2>谁仍持哪一版（按收件方已确认登记）</h2>
      <div className="flex" style={{ marginBottom: 12 }}>
        <input style={{ maxWidth: 160 }} placeholder="学生ID（可选）" value={sid} onChange={(e) => setSid(e.target.value)} />
        <input style={{ maxWidth: 220 }} placeholder="收件方（可选）" value={recipient} onChange={(e) => setRecipient(e.target.value)} />
        <button className="btn" onClick={load}>查询</button>
        <span className="muted">通知发送≠对方更新；只有“收件人确认”才改变持有。</span>
      </div>
      <table>
        <thead><tr><th>收件方</th><th>学生</th><th>当前确认登记</th><th>GPA</th><th>已获学分</th><th>确认日</th></tr></thead>
        <tbody>
          {h?.holdings.map((x) => (
            <tr key={`${x.recipient}-${x.student_id}`}>
              <td><strong>{x.recipient}</strong></td>
              <td>{x.registration.student_name}（#{x.student_id}）</td>
              <td className="mono">{x.registration.reg_no}</td>
              <td><strong>{x.registration.gpa_display ?? '无可计GPA'}</strong></td>
              <td>{x.registration.earned_credits}</td>
              <td>第{x.registration.confirmed_day}日</td>
            </tr>
          ))}
          {h && h.holdings.length === 0 && <tr><td colSpan={6} className="muted">暂无已确认持有。</td></tr>}
        </tbody>
      </table>
      <h2 style={{ marginTop: 18 }}>通知记录</h2>
      <table>
        <thead><tr><th>通知号</th><th>收件方</th><th>单据</th><th>日</th><th>状态</th></tr></thead>
        <tbody>
          {h?.notices.map((n) => (
            <tr key={n.id}>
              <td className="mono">{n.notice_no}</td><td>{n.recipient}</td>
              <td>{n.doc_id ? `文档#${n.doc_id}` : n.inbox_item_id ? `来件#${n.inbox_item_id}` : '—'}</td>
              <td>第{n.day}日</td><td>{statusBadge(n.status)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2 style={{ marginTop: 18 }}>收件回执</h2>
      <table>
        <thead><tr><th>回执号</th><th>动作</th><th>登记</th><th>日</th><th>说明</th></tr></thead>
        <tbody>
          {h?.receipts.map((r) => (
            <tr key={r.id}><td className="mono">{r.receipt_no}</td><td>{r.action}</td>
              <td>REG#{r.registration_id}</td><td>第{r.day}日</td><td className="muted">{r.detail}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function IntakePanel({ setError, setNotice }: { setError: (s: string | null) => void; setNotice: (s: string | null) => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit() {
    setBusy(true); setError(null)
    try {
      const bundle = JSON.parse(text)
      const item = await api.post<TxInboxItem>('/api/verify/intake', bundle)
      setNotice(`来件已接收：${item.receipt_no}（${item.external_doc_no ?? ''}）。可在“收件登记/确认”中登记。`)
      setText('')
    } catch (e) {
      setError(`JSON/接收失败：${(e as ApiError).message}`)
    } finally { setBusy(false) }
  }

  return (
    <div className="card">
      <h2>导入外部 / 阶段正式单包（JSON）</h2>
      <p className="muted">
        学校认可逐课与成案两种生效办法；本平台只贯通成案，但核验端协议无关：可接收逐课路线第1日那种
        “标明未决 B、GPA 2.60”的阶段正式单作为当前成绩登记。包字段：external_doc_no、student_id/student_name、
        policy、kind（stage_formal）、issued_day、pending_items、snapshot、html。演示脚本
        <code>scripts/smoke_transcript.py</code> 会用真实提交完成该流程。
      </p>
      <textarea rows={14} placeholder='粘贴来件 bundle JSON …' value={text} onChange={(e) => setText(e.target.value)} />
      <button className="btn" style={{ marginTop: 10 }} disabled={busy || !text.trim()} onClick={submit}>接收来件</button>
    </div>
  )
}
