import { Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { useAuth } from './auth'
import LoginPage from './pages/LoginPage'
import ProgramPage from './pages/ProgramPage'
import StudentPage from './pages/StudentPage'
import ReviewPage from './pages/ReviewPage'
import RegistrarPage from './pages/RegistrarPage'
import AuditPage from './pages/AuditPage'
import TranscriptPage from './pages/TranscriptPage'
import CorrectionWorkbenchPage from './pages/CorrectionWorkbenchPage'
import InboxPage from './pages/InboxPage'
import VerifyPage from './pages/VerifyPage'
import type { Role } from './types'

const NAV: { key: string; label: string; roles: Role[] }[] = [
  { key: 'transcript', label: '成绩单与更正办理', roles: ['student', 'counselor'] },
  { key: 'student', label: '学生课单与归类候选', roles: ['student', 'counselor'] },
  { key: 'workbench', label: '更正核准与成案发布', roles: ['course_owner', 'registrar', 'college_admin'] },
  { key: 'inbox', label: '收件登记与核验端', roles: ['inbox_clerk', 'registrar', 'college_admin'] },
  { key: 'program', label: '培养方案与事实维护', roles: ['college_admin'] },
  { key: 'review', label: '分要求审查与课程承诺', roles: ['requirement_reviewer'] },
  { key: 'registrar', label: '正式整审与异议更正', roles: ['registrar'] },
  {
    key: 'audit', label: '办理记录（时间线）',
    roles: ['student', 'counselor', 'college_admin', 'requirement_reviewer', 'registrar',
      'course_owner', 'inbox_clerk'],
  },
]

function Shell() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  if (!user) return <Navigate to="/login" replace />
  const items = NAV.filter((n) => n.roles.includes(user.role))
  const roleLabel: Record<Role, string> = {
    student: '学生',
    counselor: '辅导员',
    college_admin: '学院管理员',
    requirement_reviewer: '分要求审核员',
    registrar: '教务',
    course_owner: '课程负责人',
    inbox_clerk: '收件登记员',
  }
  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>履修 · 绩点 · 成绩单更正</h1>
        <div className="sub">候选路线预审 ＋ 双政策GPA ＋ 成案发布</div>
        {items.map((n) => (
          <button key={n.key} onClick={() => nav(`/${n.key}`)}>
            {n.label}
          </button>
        ))}
        <a className="sidebar-verify" href="/verify" target="_blank" rel="noreferrer">
          公开核验端 ↗
        </a>
        <div className="who">
          {user.display_name}
          <br />
          岗位：{roleLabel[user.role]}
          <br />
          <button style={{ marginTop: 10 }} onClick={() => { logout(); nav('/login') }}>
            退出登录
          </button>
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Navigate to={items[0] ? `/${items[0].key}` : '/audit'} replace />} />
          <Route path="/transcript" element={<TranscriptPage />} />
          <Route path="/workbench" element={<CorrectionWorkbenchPage />} />
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="/student" element={<StudentPage />} />
          <Route path="/program" element={<ProgramPage />} />
          <Route path="/review" element={<ReviewPage />} />
          <Route path="/registrar" element={<RegistrarPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/verify" element={<VerifyPage />} />
      <Route path="/*" element={<Shell />} />
    </Routes>
  )
}
