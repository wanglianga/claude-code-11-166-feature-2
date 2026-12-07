# 高校履修、绩点与成绩单更正办理系统（全栈）

面向高校的履修管理、毕业预审与**成绩单 / 课程尝试 / GPA / 更正办理**演示系统。
React + TypeScript + Vite 前端，FastAPI + SQLAlchemy + SQLite 后端，全部使用虚构院系与本地账号，不接真实学籍系统。

本仓库在既有「候选路线毕业预审」0-1 交付之上，完成本次迭代任务（feature-2）：
**课程尝试、双政策绩点、成绩单更正办案、成案发布、不可变 HTML 正式成绩单、本地收件登记与核验端、更正影响（预审缺口）页**，
并附带可一键复跑的 54 个 pytest 场景测试与两个真实 HTTP 端到端剧本。

---

## 一、本次任务的协议选择（明确只采用一套正式生效办法）

题目允许两种跨课程更正的正式生效办法，**本平台只实现并全流程贯通「成案发布（bundled_case）」**：

1. 学生把同一成绩单上的多门更正纳入一个**有边界的发布案**（`CorrectionCase`）；
2. 学生对**具体尝试 / 归属 / 分数**提出异议，可附材料；
3. **课程负责人**（`course_owner`，账号 `laoli`）对每课成绩事实提交材料（成绩册 / 原卷 / 退课单等），**只给事实、不核准**；
4. **独立教务**（`registrar`，账号 `zhengjw`）逐事项核准**拟更正值**（`proposed_value`）。系统没有任何“直接编辑总 GPA”的入口；
5. 案内全部可发布事项（含**不可拆关联组**）齐核后，教务一次发布：所有变更在**一个数据库事务**内原子生效，
   并为每名受影响学生签发**一份完整 HTML 成绩单**（含所采用尝试、政策、生效/签发时点、未决事项、替代关系、核验码与哈希）；
6. 正式生效前，拟值只出现在**明确标注“预览稿·非正式成绩单”**的预览中（`POST /api/transcript/cases/{id}/preview`），
   不写尝试、不更新 GPA 依据、不影响预审、不会让学生提前通过。

> 题目给出的另一种「逐课独立生效」路线，其第 1 日阶段单（A80 后 GPA 2.60、B 仍待决）在本系统中通过
> **核验端的“来件接收”能力**（`POST /api/verify/intake`）被真实接收、登记与确认替换——核验端协议无关，
> 可接收标明未决 B 的阶段正式单作当前成绩登记，但**不据此自动发放最终学业资格**。
> 两条路线的关键算术由测试与冒烟剧本逐项对照（见第六节）。

### 1.1 两种重修政策都真实实现（不是菜单取舍）

`backend/app/services/gpa.py` 同时实现两种政策，且各有独立学生样本验证（A=3 学分，先 80 后 70）：

| 政策 | 排序/选择规则 | 样例学生 | 采用尝试 | GPA |
| --- | --- | --- | --- | --- |
| `highest_valid` 最高有效成绩 | 取最高分；**同分取实际学期+尝试序较晚的有效尝试** | `polhigh`（高策） | 第 1 次 80 | **3.00（取 80）** |
| `latest_valid` 最近有效成绩 | 按 `(term_order, attempt_no)` 取最近；**不按补录/录入时间 `recorded_day`** | `polrecent`（林近） | 第 2 次 70 | **2.00（取 70）** |

纯引擎测试 `tests/test_06_gpa_engine.py` 与 HTTP 测试 `test_seeded_policy_samples_api` 双重证明；
冒烟剧本第 0 节在真实服务上复核。

### 1.2 GPA 与学分口径（严格按题面）

- 成绩为 **0–100 整数**；绩点分段（下界含本数）：`≥90→4`、`≥80→3`、`≥70→2`、`≥60→1`、`<60→0`。
- GPA = **所采用课次**的 `Σ(学分 × 绩点) / Σ学分`；内部分子分母保持精确整数（`Fraction`），
  展示两位小数用 `Decimal.quantize(ROUND_HALF_UP)` —— **非负四舍五入**（如 1/8=0.125 → `0.13`，不是银行家舍入的 0.12）。
- 分母为 0 时显示 **“无可计GPA”**（`gpa_display=null`），绝不显示 0。
- **未通过**的采用课次（如 B=50）：绩点 0、**仍计 GPA 分母**，但**不增加已获学分**。
- **批准退课**（`attendance_state='withdrawn'`）：整课移出分母、不计已获。
- **在修 / 未知**：没有最终分数，**不冒零分**、不计分母。
- 撤销已采用尝试（如 A 先 60 后 80、B=70，撤销 A80）：该行置 `revoked` 保留原件，引擎在**同一政策**下回用合法上一尝试
  → 恢复 `(3×1 + 2×2)/5 = 7/5 = 1.40`，而不是只剩 B 的 `2×2/2 = 2.00`。
- 题目未指定全量/累计等其他聚合算法，本系统 GPA 只按上表“所采用课次”计算，单据中明确写出口径。

### 1.3 标准 A/B 样例时序（冒烟剧本第 1 节，数字逐项断言）

样例学生 `sampleab`（沈样）：A=3 学分原 60（绩点1），B=2 学分原 70（绩点2）→ 原分子 7、分母 5、**GPA 1.40**，已获 5 学分。
第 0 日学生把两门独立更正纳入同一成案（A→80、B→50），期限第 4 日：

| 时点 | 事件 | 结果 |
| --- | --- | --- |
| 第0日 | 初始完整单 D0（1.40）登记收件；立案后 D0 标记“旧单·已知问题待更正” | 旧值不再是无异议结论证明 |
| 第1日 | A 事实材料 + 教务核准 A=80；B 仍待办 | 已核准预览 = `(3×3+2×2)/5 = 13/5 =` **2.60**，仅预览、无新正式单；逐课路线阶段单（2.60、标明 B 未决）被核验端接收登记 |
| 第3日 | B 核准 50；成案原子发布 | **只出一张新完整单 D1**：`(3×3+2×0)/5 = 9/5 =` **1.80**；分母仍 5，**正式已获学分 5→3**；D0 被 D1 替代但原件 HTML 不变、仍可读且仍是 1.40 |
| 第3日 | 预审影响 | 撤掉 B 的 2 学分采用，**具体缺口 2 学分**；种子已发正式预审 `#…` 被标记 `issued_basis_void`、原分配与证据保留并开更正待办 |
| 收件核对 | 学位办确认 D1 替换 D0 登记 → 持 1.80/3 学分；逐课收件台确认 1.80 替换其 2.60 登记（2.60 行保留为 `replaced`）；“历史副本持有方”只登记确认了第1日 2.60 阶段单、未确认替换 → **仍持 2.60** | 通知发送（`sent`）不等于对方更新；一切以真实登记 + 收件确认为准 |

### 1.4 六个必演场景（`scripts/smoke_transcript.py` 全部真实 HTTP 断言通过）

1. **晚补录早学期** `wanbu`：`LB101` 早学期 2024-1 的 60 分在第 20 日才补录，晚学期 2024-2 的 85 分第 2 日录入；最近政策按学期取 85，补录时间不参与排序。
2. **退课误计零** `tuike`：`WD101`（2 学分）批准退课被误录 0 分，原 GPA 9/5=1.80；更正为退课后移出分母 → 9/3=**3.00**。
3. **两课互相归错** `hucuo`：`CR101`(3cr) 与 `CR202`(2cr) 分数互换（错单 92/78 → 3.20）；同一关联组两项齐核后原子更正为 78/92 → **2.80**；只核准一项时发布被拦截且数据库无任何变更。
4. **两人同时改同次成绩** `sunbing`/`liding`：同一考试会话 `EXAM-CS201-FINAL` 标准答案错误，61→72、64→75，各自独立成案、同日核准发布，单据标注同一会话。
5. **已发单后撤成绩 + 另一项一直待证** `chexiao`：第5日签发 v1（A80 采用，全单 15/7=2.14）；第6日撤销 A80 → v2 回用 A60，全单 9/7=1.29，A+B 子口径精确恢复 **7/5=1.40**；`RV_C` 异议始终证据不足，第9日检查后学生选择“保未完成”，案件保持 `open`、`student_keep_waiting`，v2 仍为当前单且列明 RV_C 未决。
6. **第4日证据不足分流** `budai`：一案两项，`BD202` 事实清楚核准 60→75，`BD101` 主张 85 但答卷缺失；第4日提示后学生确认“未明项另案、发布已准范围” → 新案承接 BD101 保持打开，原案一次发布 `(3×2+2×2)/5 = 10/5 =` **2.00**，新单仍把 BD101 列为未决。

另有**跨人成绩挪位关联组** `zhaojia`/`qianyi`（同一 `SW101` 会话，转录把两人分数互串）：教务以一个含两项的关联案立案，齐核后原子处理，一次产出两张完整单——赵甲 82 → GPA 3.00/已获3，钱乙 57 → GPA 0.00/已获0 且分母仍 3；不存在中间态“同一 82 双占”。

### 1.5 旧单、核验端与收件登记

- 每份正式单在签发时**冻结快照 JSON 与自包含 HTML**（内联 CSS、转义动态文本、含核验码与载荷 SHA-256），之后**永不重写**；
  旧单生命周期 `current → pending_correction（立案即标记已知问题）→ superseded（被新单替代，带 `replaced_by` 链）`。
- 历史原件仍可通过 `/api/verify/docs/{code}/html` 只读访问；核验接口返回哈希是否一致、生命周期、替代链、未决事项与收件登记。
- 无法收回的未知外部副本，在单据“单据替代关系”章节如实说明以本系统记录为准。
- 收件端表：`InboxItem`（来件包，内部单/外部阶段单）、`InboxRegistration`（登记事件，不可删）、`InboxReceipt`（register/confirm/confirm_replace 回执）、`DeliveryNotice`（通知，与登记解耦）。

---

## 二、既有毕业预审（候选路线）保持可用

原 0-1 交付的「候选路线」完整保留并仍由 23 个旧测试 + `scripts/smoke_e2e.py` 覆盖：
学生/辅导员提交具体 `课程→要求叶子` 候选 → 分要求审核员对**明确课程集合**给有条件认可 →
教务对整份分配做全组合校验（独占性、成绩依据、叶子认可、认可覆盖、整棵要求树），全部成立才一次正式确认。
成绩单更正**正式生效**时会按课程码联动：把依赖该课程的已确认预审标记 `issued_basis_void`、保留原分配并开 `grade_correction` 待办；
拟值不触发任何预审变更。前端「学生课单与归类候选 / 培养方案与事实维护 / 分要求审查 / 正式整审 / 办理记录」页面与原 API 不变。

---

## 三、目录结构

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI 入口（注册全部路由、启动建表+种子）
│   │   ├── models.py               ORM：原有预审域 + 成绩单域 12 张新表
│   │   ├── schemas.py              Pydantic 模型（含全部成绩单请求体）
│   │   ├── seed.py                 基础种子 + 轻量列迁移
│   │   ├── seed_transcript.py      成绩单域种子：12 个场景学生、负责人/收件员、尝试、初始单、样例预审
│   │   ├── workflow.py              候选路线/整审/基础更正工作流（保留）
│   │   ├── auth.py                 本地令牌 + 岗位依赖（新增 course_owner/inbox_clerk 角色）
│   │   ├── services/
│   │   │   ├── rules.py            要求树/候选/整份组合规则引擎（保留）
│   │   │   ├── gpa.py              ★ 双政策尝试选择 + 精确 GPA/四舍五入（纯函数）
│   │   │   ├── documents.py         ★ 不可变 HTML 成绩单渲染 + 哈希
│   │   │   └── transcript_flow.py  ★ 案件/证据/核准/关联组/分流/成案原子发布/收件核验
│   │   └── routers/
│   │       ├── students.py review.py registrar.py catalog.py common.py auth.py（保留）
│   │       ├── transcript.py        ★ /api/transcript/* 成绩单域路由
│   │       └── verify.py           ★ /api/verify/* 公开核验 + /api/inbox/* 收件登记
│   ├── tests/
│   │   ├── test_01..test_05        原有 23 个场景测试（全绿）
│   │   ├── test_06_gpa_engine.py   ★ 21 个 GPA/政策/舍入/回退纯引擎测试
│   │   └── test_07_transcript_flow.py ★ 10 个 HTTP 端到端流程测试
│   ├── scripts/
│   │   ├── smoke_e2e.py            原候选路线真实 HTTP 冒烟（SMOKE E2E OK）
│   │   └── smoke_transcript.py     ★ 本次六场景 + A/B 时序 + 收件核对真实 HTTP 剧本
│   ├── artifacts/transcripts/      ★ 冒烟实际生成的 20 份 HTML 单据 + manifest.json
│   ├── requirements.txt / Dockerfile / pytest.ini
├── frontend/
│   ├── src/
│   │   ├── pages/
│   │   │   ├── TranscriptPage.tsx        ★ 学生/辅导员：GPA、尝试、建案、案件办理、预览、影响、核验
│   │   │   ├── CorrectionWorkbenchPage.tsx ★ 课程负责人材料 + 教务核准/分流/发布工作台
│   │   │   ├── InboxPage.tsx             ★ 收件登记/确认替换/持有核对/来件导入/核验
│   │   │   ├── VerifyPage.tsx            ★ 公开核验端（/verify，免登录，支持 ?code=）
│   │   │   ├── tx-shared.tsx             ★ 快照表/GPA 卡/HTML 框架共享组件
│   │   │   └── （原有 Login/Student/Program/Review/Registrar/Audit 页面）
│   │   ├── types.ts / api.ts / auth.tsx / components.tsx / App.tsx / styles.css
│   │   ├── Dockerfile + nginx.conf（/api 代理 + SPA 回退，/verify 可直接访问）
│   └── package.json
├── docker-compose.yml              一键启动 backend(8000) + frontend(8080)
└── README.md
```

---

## 四、本地启动

### 方式 A：Docker Compose 一键启动（验收推荐）

```bash
docker compose up --build
# 前端（含公开核验端 http://localhost:8080/verify）：http://localhost:8080
# 后端 API / Swagger UI：http://localhost:8000/docs
```

数据保存在命名卷 `audit-data` 的 `/data/app.db`；首次启动自动建表并写入全部种子。
停止：`docker compose down`（加 `-v` 同时清数据）。

### 方式 B：容器内预装运行时的本地进程开发（本次验证使用的方式）

后端（Python 3.12.10，固定解释器 `/opt/python-3.12/bin/python3`）：

```bash
cd backend
/opt/python-3.12/bin/python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
# 用全新库启动（冒烟剧本要求干净种子）
rm -f ../data/transcript-smoke.db
APP_DB_PATH=$PWD/../data/transcript-smoke.db \
  ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

前端（Node 22.14.0 / npm 10.9.2，源已配置 npmmirror；若 `/home/node/.npm` 缓存不可写，加 `--cache /tmp/npm-cache`）：

```bash
cd frontend
/opt/node-22/bin/npm install --registry=https://registry.npmmirror.com
/opt/node-22/bin/npm run dev        # http://localhost:5173 ，/api 自动代理到 8000
# 生产构建与类型检查：
/opt/node-22/bin/node node_modules/typescript/bin/tsc -b
/opt/node-22/bin/node node_modules/vite/bin/vite.js build
```

---

## 五、演示账号（密码均为 `123456`，全部虚构本地账号）

| 账号 | 岗位 | 用途 |
| --- | --- | --- |
| `linxiao` | 学生林晓 | 原 X/Y/Z 候选路线主场景（student_id=1） |
| `wangmian` | 学生王勉 | 半学分/重修/同名异课号/替代免修边界 |
| **`sampleab`** | 学生沈样 | **A/B 标准成案时序（1.40→预览2.60→正式1.80/3学分、缺口2）** |
| **`polhigh`** | 学生高策 | 最高政策样例：A 先80后70 取 80，GPA 3.00 |
| **`polrecent`** | 学生林近 | 最近政策样例：同史取 70，GPA 2.00 |
| **`wanbu`** | 学生晚补录 | 晚补录早学期，按学期排序取 85 |
| **`tuike`** | 学生退课案例 | 退课误计零更正（1.80→3.00） |
| **`hucuo`** | 学生胡互错 | 两课互相归错关联组（3.20→2.80） |
| **`zhaojia` / `qianyi`** | 学生赵甲/钱乙 | 跨人成绩挪位关联组（82/57 互换纠正） |
| **`sunbing` / `liding`** | 学生孙丙/李丁 | 同一考试会话同时改分（61→72、64→75） |
| **`budai`** | 学生巫待证 | 第4日证据不足：确认另案、发布已准范围（→2.00） |
| **`chexiao`** | 学生车撤证 | 已发单后撤 A80 回退 A60（A+B 恢复1.40）；RV_C 长期待证 |
| `sudao` | 苏辅导员 | 代学生提交候选/案件/回应 |
| `chenadmin` | 陈老师（学院管理员） | 课程目录、要求树、成绩事实维护 |
| **`laoli`** | 李老师（课程负责人 `course_owner`） | **逐课提交事实材料（不能核准）** |
| `zhoufj` / `wuxx` / `sunqt` | 周/吴/孙老师 | 分要求审核员（原候选路线） |
| `zhengjw` | 郑老师（教务 `registrar`） | 整份正式预审 + **更正拟值核准、分流、成案发布、发通知** |
| **`shoujian`** | 周收件（`inbox_clerk`） | **本地收件登记、收件确认替换、核验端/来件导入** |

前端登录后左侧按岗位出现三个新入口：「成绩单与更正办理」（学生/辅导员）、「更正核准与成案发布」（课程负责人/教务/学院管理员）、
「收件登记与核验端」（收件员/教务/学院管理员）；登录页与侧边栏均有免登录「公开核验端」入口（`/verify`）。

---

## 六、验证方式与**实际执行结果**（本会话已真实运行）

### 1. 自动化测试（Python 3.12 venv）

```bash
cd backend
../.venv/bin/python -m pytest tests -p no:warnings
# 实际结果：54 passed in ~3.5s
#   test_01..test_05 原有 23 个（候选路线/树/更正保证据/重提）全部保持通过；
#   test_06_gpa_engine.py 21 个（分段、ROUND_HALF_UP、零分母、两政策80/70、同分、
#       补录时间不排序、退课/在修/未知口径、撤销回退1.40）；
#   test_07_transcript_flow.py 10 个（A/B 成案+收件替换链、政策API样本、
#       两课/跨人关联组原子、退课、撤销回退、第4日分流两分支、已生效不可移出、角色权限与公开核验）。
```

### 2. 真实 HTTP 端到端剧本（先按方式 B 以全新库启动 8000）

```bash
cd backend
../.venv/bin/python scripts/smoke_transcript.py            # 实际输出末行：SMOKE TRANSCRIPT E2E OK（50+ 断言全 PASS）
../.venv/bin/python scripts/smoke_e2e.py                    # 实际输出末行：SMOKE E2E OK（原候选路线剧本）
```

`smoke_transcript.py` 以真实登录令牌、真实提交与收件确认核对：
谁仍持 2.60（历史副本持有方）、谁已确认 1.80（学位办/逐课收件台）、通知未确认不更新、
关联组半组不可发布且零变更、第4日两种学生选择、撤销回退精确算术；
并把每份单据 HTML 写入 `backend/artifacts/transcripts/`（本次运行生成 **20 份 HTML + `manifest.json`**，
含 `01-sampleab-D0-baseline-1.40.html`、`02-sampleab-D1-bundled-1.80-earned3.html`、
`stage-PER-COURSE-DAY1-A80-260.html`（标明未决 B 的阶段单）、
`07-chexiao-v2-A-reverted-1.40AB-RVC-pending.html` 等）。

### 3. 前端类型检查与生产构建（Node 22）

```bash
cd frontend
/opt/node-22/bin/node node_modules/typescript/bin/tsc -b   # 实际：退出码 0，无错误
/opt/node-22/bin/node node_modules/vite/bin/vite.js build  # 实际：✓ 45 modules transformed，built in ~2.4s
#   dist/index.html + assets/index-*.css 4.86 kB + index-*.js 259.11 kB（gzip 77.35 kB）
```

另以 `vite --host 127.0.0.1 --port 5173` 实跑开发服务器验证：`/` 返回应用 HTML；
经 5173 代理 `POST /api/auth/login`（shoujian）成功、`GET /api/verify/docs/PER-COURSE-DAY1-A80-260`
经代理返回阶段来件 JSON；未带令牌访问 `/api/transcript/policies` 返回 401（代理与鉴权链路正常）。

### 4. 容器化

`docker-compose.yml`、`backend/Dockerfile`、`frontend/Dockerfile`、`frontend/nginx.conf` 已随功能核对
（后端新模块均在 `app/` 内被 COPY；前端新页面随 `src/` 构建；nginx 对 `/api/` 代理并对 `/verify` 等 SPA 路径回退 `index.html`）。
**本验证容器内没有 `docker` CLI（`docker: command not found`），因此未实际执行 `docker compose build/up`**；
容器启动路径等价于已验证的本地 uvicorn + 构建产物，评估环境可直接 `docker compose up --build` 复现。

---

## 七、新增 API 摘要（完整字段以 `http://localhost:8000/docs` Swagger 为准）

所有业务接口除 `/api/verify/docs/{code}` 与 `/api/verify/docs/{code}/html` 外均需 `Authorization: Bearer <token>`。

- 政策与口径：`GET /api/transcript/policies`
- 学生成绩单：`GET /api/transcript/students/{id}/overview?policy=`（档案+当前快照+影响）、
  `GET .../attempts`、`GET .../preaudit-impact?policy=`、`POST .../documents`（教务签发当前完整单）
- 尝试录入（学院/课程负责人/教务）：`POST /api/transcript/attempts`
- 案件：`POST /api/transcript/cases`、`GET /api/transcript/cases[?student_id=]`、`GET /api/transcript/cases/{id}`
- 办理动作：`POST /cases/{id}/preview`（`scope=approved|all`）、`POST /cases/{id}/release`、
  `POST /cases/{id}/day4-check?day=`、`POST /cases/{id}/confirm-partial-release`（`split_release|keep_waiting`）、
  `POST /cases/{id}/split`（未明项含关联组整体另案，需理由；已生效项拒绝）
- 事项：`POST /items/{id}/evidence`（课程负责人/学院）、`POST /items/{id}/student-response`（学生/辅导员：补证或保争议）、
  `POST /items/{id}/approve`（教务，拟值）、`POST /items/{id}/reject`（教务，必填理由）
- 单据：`GET /api/transcript/documents[?student_id=]`、`GET /documents/{id}`、`GET /documents/{id}/html`、
  `POST /documents/{id}/notify`（发送通知）
- 核验与收件：`GET /api/verify/docs/{code}`（公开，JSON 核验）、`GET /api/verify/docs/{code}/html`（公开原件）、
  `POST /api/verify/intake`（接收内部/外部/阶段来件包）；
  `GET /api/inbox/items`、`POST /api/inbox/registrations`、`POST /api/inbox/registrations/{id}/acknowledge`（确认/替换）、
  `GET /api/inbox/holdings[?student_id=&recipient=]`、`GET /api/inbox/receipts`

既有 API（`/api/auth`、`/api/courses`、`/api/programs/...`、`/api/students/...`、`/api/review/...`、
`/api/registrar/...`、`/api/audit-logs`）保持不变。

---

## 八、手工验收路径（页面操作对照题面）

1. `zhengjw/123456` 登录 →「更正核准与成案发布」可见 `sampleab` 第0日案件；用 `laoli` 登录在同一事项提交事实材料；
   切回 `zhengjw` 对 C1(A) 核准 80 → 在 `sampleab` 学生页点「预览已核准范围」可见 2.60 水印预览且单据仍只有 D0。
2. `laoli` 提交 B 材料 → `zhengjw` 核准 B=50 → 点「齐核后一次发布成案并签发」→ 出现 1.80 新单；
   学生页「更正影响」显示缺口 2 学分与被作废的旧预审。
3. `shoujian` 登录 →「收件登记与核验端」：在「单据核验」输入 D1 的核验码查看哈希/替代链与 HTML；
   在「收件登记/确认」登记 D1 给“校学位办收件台”并确认；「谁持哪版核对」查看各持有方。
4. 浏览器开 `http://localhost:5173/verify`（或 8080/verify）输入 `PER-COURSE-DAY1-A80-260`（冒烟剧本生成的阶段单）
   可免登录看到“标明未决 B 的 2.60 阶段正式单”原件。
5. 依次查看 `hucuo`（关联组）、`zhaojia/qianyi`（跨人组）、`sunbing/liding`（同会话）、
   `tuike`（退课）、`wanbu`（晚补录）、`budai`（第4日分流）、`chexiao`（撤销回退+长期待证）的案件与产物 HTML。
