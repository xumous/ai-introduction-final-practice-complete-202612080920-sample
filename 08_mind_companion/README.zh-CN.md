# 心理健康陪伴机器人 — 《人工智能导论》期末实践（项目 08）

一个完全离线、中英双语的“心理健康陪伴”应用：它按结构化顺序倾听——复述、命名情绪、探索，最后才给一个
很小的可执行步骤。它**不是**心理治疗，也从不假装能诊断；一旦出现危机表达，对话立刻切换到包含热线的
安全协议。

- **后端**：Python 3.11+ / Flask + SQLite，算法全部自行实现（不依赖 scikit-learn，不调用任何大模型 API）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英一键切换。
- **桌面 + 网页同一个 EXE**：监听 `0.0.0.0:17838`，同时打开无边框 Edge 应用窗口。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通成员 | `student` | `Student@2026` |

登录页支持自助注册；管理员可新建、停用、重置密码、删除账号（最后一个管理员受保护，逻辑在共用
`core/server.py` 中）。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17838/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\MindCompanion.exe`（约 12–18 MB，带 `App.ico` 图标，内嵌 CPython + Flask + 前端）。
运行期数据生成在 EXE 旁边：`data/app.db`、`data/logs/app.log`、`data/browser_profile/`。

## 4. 功能

### 陪伴对话

- 六阶段对话状态机：**倾听 → 复述 → 共情 → 探索 → 建议 → 资源**，页面上方有阶段轨道，每轮自动推进。
- 所有回复由内置双语句库生成，完全离线；“复述”阶段会引用用户自己的原话。
- 每条回复下方显示情感分、意图与置信度、风险等级与所处阶段。
- 出现危机表达时自动弹出危机横幅（热线是可直接拨打的 `tel:` 链接），并把该轮记录为风险事件。
- “开始新的对话”会把状态机重置回倾听阶段。

### 情绪打卡

- 1–5 分打卡 + 主题标签 + 自由备注。
- EMA（指数滑动平均，α = 0.35）趋势折线 + 原始分数分布柱状图。
- 统计：次数、平均分、最好/最差、走向（好转/下降/平稳）、高频标签。

### 练习

- CBT 三栏表（情境 / 自动念头 / 平衡回应），配套 8 种认知扭曲说明、已保存行与“让念头松动的提问”。
- 4-7-8 呼吸计时器：圆环动画、阶段倒计时、四轮后自动记录本次练习。
- 5-4-3-2-1 接地练习 + 四个日常小练习。

### 资源

- 6 条危机热线（中国大陆 + 国际），可一键拨打。
- 8 篇心理教育短文（焦虑、睡眠、情绪低落、自我批评、关系、呼吸原理、何时求助、如何陪伴朋友）、
  正念脚本、5 条自助要点，以及固定的边界声明。

### 管理端

- 用户管理（增删改、重置密码、启用停用）、审计日志 + CSV 导出、数据统计，
  以及**风险事件**（`GET /api/engine/risk?all=1`）的等级分布与按天趋势。

## 5. 用到的 AI 方法（对应课程要求）

| 方法       | 代码位置                                                                                 | 输入 → 输出                                             |
|----------|--------------------------------------------------------------------------------------|-----------------------------------------------------|
| 情感词典分析   | `domain/engine.py` 的 `chat()` 调用 `core.ai_logic.sentiment_analyze`                   | 一句话 → `{score: -1~1, label, hits[]}`，含否定词与程度副词处理    |
| 多项式朴素贝叶斯 | `INTENT_CORPUS` + `INTENT_MODEL` + `classify_intent()`（`core.mini_ai.naive_bayes_*`） | 分词后的话 → 意图标签、置信度、完整类别分布                             |
| 对话状态机    | `STAGES`、`STAGE_META`、`_next_stage()`、`SESSIONS`                                     | (轮次, 意图, 风险) → 下一阶段 + 话术模板                          |
| 多因子风险评分  | `HIGH_RISK_TERMS` / `MEDIUM_RISK_TERMS` / `PROTECTIVE_TERMS`、`assess_risk()`         | 原话 + 情感分 + 连续负向轮数 → `{score 0~1, level, reasons[]}` |
| EMA 情绪趋势 | `_mood_points()`，`MOOD_ALPHA = 0.35`                                                 | 打卡序列 → 平滑曲线与走向判定                                    |

为什么是“真算法”而非 if-else：NB 会从带标签的双语语料估计先验与拉普拉斯平滑后的似然，输出的是概率
分布而不是写死的分支；风险分是三类独立证据的加权合成，并逐条给出原因；EMA 是递归滤波，不是简单平均。

## 6. HTTP 接口

| 方法与路径                            | 用途                                            |
|----------------------------------|-----------------------------------------------|
| `POST /api/engine/chat`          | `{message, session_id}` → 双语回复、阶段、情感、意图、风险、热线 |
| `POST /api/engine/session/reset` | 重置状态机                                         |
| `POST /api/engine/mood`          | `{score 1-5, tags[], note}` → 保存打卡并返回 EMA     |
| `GET /api/engine/mood?days=30`   | 打卡点、x 轴标签、EMA、统计、分数量表                         |
| `GET /api/engine/mood/tags`      | 双语预置标签                                        |
| `GET /api/engine/exercises`      | CBT 三栏表、呼吸阶段、接地步骤、日常练习                        |
| `POST /api/engine/exercise/log`  | `{type, duration, entry}` → 记录一次练习            |
| `GET /api/engine/resources`      | 热线、文章、正念脚本、自助要点、免责声明                          |
| `GET /api/engine/risk[?all=1]`   | 本人风险事件；管理员可看全部 + 等级/按天统计                      |
| `GET /api/records?kind=chat      | mood                                          |risk_event` | 历史列表（共用核心接口） |
| `/api/admin/*`                   | 共用的用户 / 审计 / 统计管理                             |

## 7. 安全设计（边界写进代码而不是只写在文案里）

1. 风险等级为 `high` / `critical` 时，接口一定会返回 `HOTLINES`，前端无法隐藏。
2. 每次回复都带 `disclaimer_en` / `disclaimer_zh`；聊天页顶部还有常驻的边界条，用户发第一条消息之前
   就能看到限制。
3. 风险事件以 `kind="risk_event"` 落库，保存等级、分数、原因和截断后的触发内容，形成可审计的安全留痕，
   同时尽量少存个人文本。
4. 用户谈到自杀时不会拒绝交流：协议是“承认痛苦、保持具体、给出真实的人、鼓励与身边的人待在一起”。

## 8. 目录结构

```
08_mind_companion/
  app.py                入口 + META + 演示账号
  core/                 共用基础设施（store、server、launcher、mini_ai、ai_logic）
  domain/engine.py      对话引擎、风险评分、情绪 EMA、练习与资源、路由
  web/                  index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  dist/MindCompanion.exe
```

## 9. 排错

- **窗口没有弹出**：系统缺少 Edge/Chrome → 自动回退到默认浏览器，可手动打开上面的地址。
- **端口被占用**：启动器发现端口属于本应用会直接复用，否则向后扫描 29 个端口，实际端口写入
  `data/logs/app.log`。
- **杀毒软件报毒**：PyInstaller 产物未签名，加入排除项即可；二进制内只有 CPython 与本项目代码。
- **忘记管理员密码**：停掉程序、删除 `data/app.db` 后重启，演示账号会被重新创建。

## 10. 关于本作业

算法使用标准库 + 共用 `core` 模块从零实现，运行期不发起任何网络请求：词典、语料、热线与文章全部内置
在源码里。
