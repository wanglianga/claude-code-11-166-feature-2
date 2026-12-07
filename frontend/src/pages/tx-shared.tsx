import type { TxSnapshot, TxTotals } from '../types'
import { Badge } from '../components'

export function GpaStats({ totals, policyLabel }: { totals: TxTotals; policyLabel?: string }) {
  return (
    <div className="grid3" style={{ marginBottom: 14 }}>
      <div className="stat">
        <div className="num">{totals.has_gpa ? totals.gpa_display : '无可计GPA'}</div>
        <div className="lbl">GPA（两位小数·非负四舍五入）{policyLabel ? `·${policyLabel}` : ''}</div>
      </div>
      <div className="stat">
        <div className="num">{totals.counted_credits}</div>
        <div className="lbl">计 GPA 学分（分母）{totals.has_gpa ? `，精确 ${totals.points_num}/${totals.points_den}` : ''}</div>
      </div>
      <div className="stat">
        <div className="num">{totals.earned_credits}</div>
        <div className="lbl">正式已获学分（未通过计分母但不增此数）</div>
      </div>
    </div>
  )
}

export function SnapshotTables({ snap }: { snap: TxSnapshot }) {
  return (
    <div>
      <h2>所采用课次（{snap.lines.length} 门）</h2>
      <table>
        <thead>
          <tr>
            <th>课程</th><th>学分</th><th>采用尝试</th><th>分数</th><th>绩点</th>
            <th>学分×绩点</th><th>已获学分</th><th>采用依据</th>
          </tr>
        </thead>
        <tbody>
          {snap.lines.map((l) => (
            <tr key={`${l.course_code}-${l.attempt_id ?? 'v'}`}>
              <td>
                {l.course_code}<br /><span className="muted">{l.course_name}</span>
                {l.is_virtual && <div><Badge kind="red">拟值预览</Badge></div>}
              </td>
              <td>{l.credits}</td>
              <td>{l.term} · 第{l.attempt_no}序<br /><span className="muted">尝试 #{l.attempt_id ?? '虚拟'}</span></td>
              <td><strong>{l.score}</strong></td>
              <td>{l.grade_point}</td>
              <td>{l.points}</td>
              <td>{l.earned ? '是' : <Badge kind="red">否（未通过仍计分母）</Badge>}</td>
              <td className="muted" style={{ maxWidth: 240 }}>{l.basis}</td>
            </tr>
          ))}
          {snap.lines.length === 0 && (
            <tr><td colSpan={8} className="muted">本政策下没有可计绩点的 graded 尝试。</td></tr>
          )}
        </tbody>
      </table>

      {snap.excluded.length > 0 && (
        <>
          <h2 style={{ marginTop: 18 }}>其余尝试与不计入记录（原件保留）</h2>
          <table>
            <thead>
              <tr><th>课程</th><th>学分</th><th>尝试</th><th>分数</th><th>状态/生命周期</th><th>原因</th></tr>
            </thead>
            <tbody>
              {snap.excluded.map((e, i) => (
                <tr key={`${e.course_code}-${e.attempt_id ?? i}`}>
                  <td>{e.course_code}<br /><span className="muted">{e.course_name}</span></td>
                  <td>{e.credits}</td>
                  <td>{e.term} · 第{e.attempt_no}序<br /><span className="muted">#{e.attempt_id ?? '虚拟'}</span></td>
                  <td>{e.score === null ? '—' : e.score}</td>
                  <td>{e.attendance_state} / {e.lifecycle}</td>
                  <td className="muted" style={{ maxWidth: 300 }}>{e.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

export function HtmlFrame({ url, title = '成绩单原件 HTML' }: { url: string; title?: string }) {
  return (
    <div className="html-frame-wrap">
      <div className="flex" style={{ marginBottom: 8 }}>
        <strong>{title}</strong>
        <span className="spacer" />
        <a className="btn secondary small" href={url} target="_blank" rel="noreferrer">新标签打开</a>
      </div>
      <iframe className="html-frame" src={url} title={title} />
    </div>
  )
}

export function valueText(v: Record<string, unknown> | null | undefined): string {
  if (!v) return '—'
  return Object.entries(v).map(([k, val]) => `${k}=${String(val)}`).join('，')
}

export const ISSUE_TYPE_LABEL: Record<string, string> = {
  score_correction: '分数更正',
  attribution_swap: '归属/成绩互串更正（关联组）',
  attempt_revocation: '撤销已采用尝试',
  withdrawal_fix: '退课误计修正',
}
