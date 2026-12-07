import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { ErrorCallout } from '../components'

const DEMO = [
  ['linxiao / 123456', '学生林晓：X/Y/Z 第0–3日主场景（毕业预审）'],
  ['sampleab / 123456', '学生沈样：A3学分60→80、B2学分70→50 成案标准时序'],
  ['polhigh / polrecent', '双政策样例：A先80后70，最高取80 / 最近取70'],
  ['chexiao / 123456', '车撤证：已发单后撤A80回退A60恢复1.40，RV_C长期待证'],
  ['wangmian / 123456', '学生王勉：半学分、重修、同名异课号、替代'],
  ['sudao / 123456', '苏辅导员：协助调整归类、代提异议'],
  ['chenadmin / 123456', '学院管理员：方案、课程、成绩、替代、免修'],
  ['laoli / 123456', '李老师：课程负责人，提交成绩事实材料'],
  ['shoujian / 123456', '周收件：本地收件登记与核验端'],
  ['zhoufj / wuxx / sunqt', '周/吴/孙老师：分要求审核员'],
  ['zhengjw / 123456', '郑老师：教务整审 + 更正核准 + 成案发布'],
]

export default function LoginPage() {
  const { login } = useAuth()
  const nav = useNavigate()
  const [username, setUsername] = useState('linxiao')
  const [password, setPassword] = useState('123456')
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await login(username.trim(), password)
      nav('/')
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={submit}>
        <h1>高校履修与毕业预审平台</h1>
        <p className="muted" style={{ marginTop: 0 }}>
          虚构院系 · 本地账号 · 不接真实学籍系统
        </p>
        <ErrorCallout message={error} />
        <div className="field">
          <label>账号</label>
          <input value={username} onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div className="field">
          <label>密码</label>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button className="btn" style={{ width: '100%' }}>登录</button>
        <div style={{ textAlign: 'center', marginTop: 10 }}>
          <a href="/verify" target="_blank" rel="noreferrer">无需登录 · 进入公开成绩单核验端 ↗</a>
        </div>
        <div className="login-accounts">
          <strong>演示账号（密码均为 123456）</strong>
          {DEMO.map(([acct, desc]) => (
            <div key={acct}>
              <code>{acct}</code> — {desc}
            </div>
          ))}
        </div>
      </form>
    </div>
  )
}
