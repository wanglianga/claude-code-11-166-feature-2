import { useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { ErrorCallout } from '../components'
import type { TxVerifyResult } from '../types'

export default function VerifyPage() {
  const [code, setCode] = useState('')
  const [result, setResult] = useState<TxVerifyResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function run(raw?: string) {
    const c = (raw ?? code).trim()
    if (!c) return
    setError(null)
    try {
      setResult(await api.get<TxVerifyResult>(`/api/verify/docs/${encodeURIComponent(c)}`))
    } catch (e) {
      setError((e as ApiError).message)
    }
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const q = params.get('code')
    if (q) { setCode(q); void run(q) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const htmlCode = result?.doc?.verify_code ?? result?.inbox_item?.receipt_no ?? code.trim()

  return (
    <div className="verify-public">
      <div className="verify-header">
        <div>
          <h1>成绩单核验端（公开）</h1>
          <p className="muted">
            输入核验码 / 单号 / 收件回执号，核验 HTML 成绩单的哈希、生命周期与替代链。
            本端只核验与登记，<b>不自动发放最终学业资格</b>。
          </p>
        </div>
        <a className="btn secondary" href="/login">返回登录</a>
      </div>

      <div className="card">
        <div className="flex">
          <input style={{ maxWidth: 420 }} placeholder="例如 VT-XXXXXXXXXX / TR-DEMO-0002 / RCV-0001"
            value={code} onChange={(e) => setCode(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && run()} />
          <button className="btn" onClick={() => run()}>核验</button>
        </div>
        <ErrorCallout message={error} />
        {result && (
          <div style={{ marginTop: 14 }}>
            {result.found ? (
              <>
                <div className={`callout ${result.hash_ok === false ? 'error' : 'success'}`}>
                  <b>{result.lifecycle}</b>
                  ｜渠道：{result.channel === 'issued_document' ? '本系统签发单' : '收件来件'}
                  ｜哈希：{result.hash_ok === undefined ? '按接收内容留存' : result.hash_ok ? '一致' : '不一致'}
                  {result.replaced_by && <>｜已被 <b>{result.replaced_by.doc_no}</b> 替代</>}
                  {result.replaces_chain && result.replaces_chain.length > 0 && (
                    <div className="muted">替代链：{result.replaces_chain.map((c) => `${c.doc_no}(${c.status})`).join(' → ')}</div>
                  )}
                </div>
                {result.doc && (
                  <div className="callout info">
                    {result.doc.student_name}（学号/账号 #{result.doc.student_id}）·
                    政策 {result.doc.policy_label} · GPA <b>{result.doc.snapshot.totals.gpa_display ?? '无可计GPA'}</b>
                    （精确 {result.doc.snapshot.totals.gpa_exact ?? '—'}）· 计 GPA 学分 {result.doc.snapshot.totals.counted_credits}
                    / 已获 {result.doc.snapshot.totals.earned_credits} · 第 {result.doc.effective_day} 日生效 ·
                    未决 {result.doc.pending.length} 项
                  </div>
                )}
                {result.inbox_item && (
                  <div className="callout warn">
                    来件 {result.inbox_item.receipt_no}（{result.inbox_item.external_doc_no}，{result.inbox_item.kind}）：
                    {result.inbox_item.student_name} · GPA {result.inbox_item.snapshot.totals.gpa_display ?? '无可计GPA'} ·
                    未决 {result.inbox_item.pending.length} 项（阶段单可作当前登记，不自动发资格）。
                  </div>
                )}
                <iframe className="html-frame" title="成绩单原件"
                  src={`/api/verify/docs/${encodeURIComponent(htmlCode)}/html`} />
              </>
            ) : <ErrorCallout message={result.message ?? '未找到对应单据，请核对核验码'} />}
          </div>
        )}
      </div>
    </div>
  )
}
