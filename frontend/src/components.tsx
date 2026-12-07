import type { ReactNode } from 'react'
import type { TreeNodeResult } from './types'

export function Badge({ kind, children }: { kind: 'green' | 'amber' | 'red' | 'blue' | 'gray'; children: ReactNode }) {
  return <span className={`badge ${kind}`}>{children}</span>
}

export function statusBadge(status: string) {
  const map: Record<string, 'green' | 'amber' | 'red' | 'blue' | 'gray'> = {
    passed: 'green',
    failed: 'red',
    in_progress: 'amber',
    unknown: 'gray',
    proposed: 'gray',
    conditionally_approved: 'blue',
    rejected: 'red',
    superseded: 'gray',
    formalized: 'green',
    active: 'blue',
    withdrawn: 'gray',
    approved: 'green',
    revoked: 'red',
    draft: 'amber',
    confirmed: 'green',
    issued_basis_void: 'red',
    open: 'red',
    resolved: 'green',
    answered: 'green',
    // transcript domain
    released: 'green',
    current: 'green',
    pending_correction: 'amber',
    submitted: 'gray',
    fact_provided: 'blue',
    disputed: 'red',
    supplementing: 'amber',
    evidence_insufficient: 'amber',
    moved_out: 'gray',
    registered: 'amber',
    replaced: 'gray',
    sent: 'blue',
    acknowledged: 'green',
    prompted: 'amber',
    student_split_confirmed: 'green',
    student_keep_waiting: 'amber',
    graded: 'green',
  }
  const label: Record<string, string> = {
    passed: '通过',
    failed: '未通过',
    in_progress: '在修',
    unknown: '未知',
    proposed: '建议·待审',
    conditionally_approved: '有条件认可',
    rejected: '已驳回',
    superseded: '已替代',
    formalized: '正式用途',
    active: '有效',
    withdrawn: '已退课',
    approved: '已核准',
    revoked: '已撤销',
    draft: '草案（未确认）',
    confirmed: '已确认',
    issued_basis_void: '依据失效·待更正',
    open: '办理中',
    resolved: '已处理',
    answered: '已答复',
    released: '已发布生效',
    current: '当前有效单',
    pending_correction: '旧单·已知问题待更正',
    submitted: '已提交·待材料',
    fact_provided: '负责人已给事实材料',
    disputed: '学生保争议',
    supplementing: '学生补证中',
    evidence_insufficient: '证据不足',
    moved_out: '已移另案',
    registered: '已登记·待确认',
    replaced: '已被替换（留痕）',
    sent: '通知已发送',
    acknowledged: '对方已确认',
    prompted: '已提示第4日分流',
    student_split_confirmed: '学生确认分流发布',
    student_keep_waiting: '学生选择保未完成',
    graded: '有分数',
  }
  return <Badge kind={map[status] ?? 'gray'}>{label[status] ?? status}</Badge>
}

export function policyLabel(code: string) {
  return code === 'latest_valid' ? '最近有效成绩' : '最高有效成绩'
}

export function stageBadge(stage: string) {
  if (stage.includes('正式')) return <Badge kind="green">{stage}</Badge>
  if (stage.includes('有条件')) return <Badge kind="blue">{stage}</Badge>
  if (stage.includes('驳回')) return <Badge kind="red">{stage}</Badge>
  return <Badge kind="gray">{stage}</Badge>
}

export function halfCreditText(half: number) {
  return `${half} 半学分（${half / 2} 学分）`
}

interface TreeViewProps {
  nodes: TreeNodeResult[]
}

export function TreeView({ nodes }: TreeViewProps) {
  return (
    <div className="tree">
      {nodes.map((n) => (
        <TreeNode key={n.code} node={n} />
      ))}
    </div>
  )
}

function TreeNode({ node }: { node: TreeNodeResult }) {
  return (
    <ul>
      <li>
        <div className="node-line">
          {node.satisfied ? <Badge kind="green">满足</Badge> : <Badge kind="red">未满足</Badge>}
          <strong>{node.title}</strong>
          <span className="muted mono">{node.code}</span>
          <span className="muted">
            {node.node_type === 'credits' &&
              ` ${node.half_credits / 2} / ${(node.min_half_credits ?? 0) / 2} 学分`}
            {node.node_type === 'leaf' && node.courses.length > 0 && ` 分配：${node.courses.join('、')}`}
            {node.exempted && '（免修不增学分）'}
          </span>
        </div>
        <div className="muted" style={{ paddingLeft: 4 }}>{node.reason}</div>
        {node.children.length > 0 && <TreeView nodes={node.children} />}
      </li>
    </ul>
  )
}

export function ErrorCallout({ message }: { message: string | null }) {
  if (!message) return null
  return <div className="callout error">⚠ {message}</div>
}

export function InfoCallout({ children }: { children: ReactNode }) {
  return <div className="callout info">ℹ {children}</div>
}
