# 个性化习题生成器 —— 《人工智能导论》期末实践（项目 03）

在恰好合适的难度上生成下一道题。系统用 2PL 项目反应理论估计学习者能力 θ，挑 Fisher 信息量最大的
题目，用指数平滑更新知识点掌握度，并用 SM-2 间隔重复安排复习。

全程离线：不调用大模型 API、不引用 CDN、不上报数据。Python 依赖只有 Flask。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可直接注册。管理员可创建、停用、重置口令、删除账号，最后一个管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + HTTP 服务（0.0.0.0:17833）
.\.venv\Scripts\python app.py --web    # 只启动 Web 服务
```

浏览器打开 <http://127.0.0.1:17833/>。关闭桌面窗口后后端继续运行。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\ExerciseGenerator.exe`。运行期数据（SQLite、日志、Edge 配置）写在 EXE 同级 `data/`；
若该目录只读，自动回退到 `%LOCALAPPDATA%\AI101FinalPractice\ai101_03_exercise_generator\`。

## 4. 功能

### 学生端

- **生成器面板**：章节（神经网络基础 / CNN / RNN / Transformer / 强化学习）、题型（选择 / 填空 / 编程）、
  难度（简单 / 混合 / 困难）、每组题量（3 / 5 / 8），并显示当前 θ、掌握度与目标正确率。
- **答题器**：一题一屏，带进度条；选择题四个选项、填空题数值输入、编程题代码框。提交后显示
  对错、θ 变化、掌握度变化、标准答案、解析、该知识点的 SM-2 下次复习日期，以及**下一题为什么变难/变易**。
- **结果页**：θ 曲线（从初始估计开始，每题一个点）、出题难度柱状图、逐题回顾表、正确率、起止 θ。
- **学习进度页**：平均 θ、平均掌握度、作答次数、累计正确率曲线、各章掌握度条与 θ、最弱章节推荐、最近作答。
- **复习计划**：SM-2 卡片表（间隔、易度因子、连续记住次数、下次复习日期、剩余天数、是否到期），按紧急度排序。
- **历史、设置**（改密、语言、主题、反馈）。

### 管理端

- **题库统计**：30 个参数化模板的理论 b / a、作答次数、经验 p 值、由 `log((1-p)/p)` 反推的经验 b；
  以及各章模板数、各题型模板数、难度分布三张图。
- 用户管理（增删改查、停用、重置、删除）、审计日志（含 CSV 导出）、数据统计仪表盘。

## 5. 用到的 AI 方法（与代码位置、输入输出对应）

| 方法                 | 代码位置                                     | 输入 → 输出                                 |
|--------------------|------------------------------------------|-----------------------------------------|
| IRT 2PL 反应函数       | `domain/engine.py` → `irt_probability()` | θ、难度 b、区分度 a → 答对概率 P                   |
| Fisher 信息量         | `irt_information()`                      | θ、b、a → `a²P(1-P)`                      |
| 能力估计（在线 MLE 一步）    | `update_theta()`                         | θ、对错、a、b → 新 θ（裁剪到 ±3）                  |
| CAT 选题             | `select_template()`、`next_question()`    | θ、目标正确率、章节、题型 → 最佳模板                    |
| 决策策略（题型轮转 + 知识点去重） | `select_type()`、`select_template()`      | 会话状态 → 下一题题型与知识点                        |
| 知识追踪（EMA）          | `mastery_update()`                       | 旧掌握度、对错 → 新掌握度                          |
| SM-2 间隔重复          | `sm2_update()`                           | 卡片（易度、次数、间隔）、对错 → 新间隔 / 易度 / 到期日        |
| 参数化题目生成            | `TEMPLATES`（30 个生成函数）、`build_question()` | 随机种子 → 双语题干、选项、答案、解析                    |
| 规则判分               | `grade_item()`                           | 题目 + 学生答案 → 对错 + 判分说明（下标 / 数值容差 / 正则等价） |
| 经验题目标定             | `bank()`                                 | 全部作答记录 → 每个模板的 p 值与经验 b                 |

为什么是“真自适应”：每次作答后 θ 都会更新，选题打分随之变化，下一题由
`I(θ) − 2·max(0, |P(θ) − target| − 0.12)` 选出。目标正确率本身按 one-up / one-down 阶梯移动：
答对则把目标正确率下调 0.15（下一题更难），答错则上调 0.15（下一题更易）。因此答对 → θ 上升并且目标正确率下降
→ 出的题变难；界面同时显示预测正确率与 IRT 难度 `b`，机制可被核对。由于题型轮转，不同题型的题库难度不同，
`b` 也可能因换题型而变化，判分反馈里会明确说明这一点。

## 6. HTTP 接口

| 方法与路径                                                                             | 请求体 / 参数                                | 作用                            |
|-----------------------------------------------------------------------------------|-----------------------------------------|-------------------------------|
| `GET /api/engine/chapters`                                                        | –                                       | 章节、知识点、各题型模板数、θ 与掌握度          |
| `POST /api/engine/generate`                                                       | `{chapter, types[], difficulty, count}` | 创建会话，返回第一题与选题理由               |
| `POST /api/engine/check`                                                          | `{session_id, qid, answer}`             | 判分、更新 θ / 掌握度 / SM-2，返回下一题或总结 |
| `GET /api/engine/progress`                                                        | –                                       | 各章 θ 与掌握度、正确率曲线、推荐章节          |
| `GET /api/engine/review`                                                          | –                                       | SM-2 复习卡与到期日                  |
| `GET /api/engine/bank`                                                            | –                                       | 题库统计（仅管理员）                    |
| `GET /api/records?kind=exercise_attempt`、`DELETE /api/records/<id>`               | –                                       | 作答历史                          |
| `POST /api/auth/login`、`/register`、`/logout`、`/password`                          | –                                       | 共用鉴权                          |
| `GET/POST/PATCH/DELETE /api/admin/users...`、`/api/admin/audit`、`/api/admin/stats` | –                                       | 管理端                           |
| `GET /api/health`、`/api/meta`                                                     | –                                       | 存活探测与元信息                      |

业务响应统一为 `{"ok": true, "data": ...}`；错误返回 `{"ok": false, "error": "..."}` 并带 4xx 状态码。

## 7. 目录结构

```
03_exercise_generator/
  app.py                  入口：元信息 META（名称/标语/端口/方法清单）、演示账号
  core/                   共用基础设施（store、Flask 工厂、launcher、mini_ai、ai_logic）
  domain/engine.py        30 个题目模板、IRT、CAT、EMA、SM-2、判分、路由
  web/app.js              Vue 3 单页应用（生成器、答题器、结果、进度、复习、管理端）
  web/style.css           专属样式（选项、代码框、反馈块、章节卡、响应式）
  web/index.html          SPA 入口
  build.ps1 / App.ico     打包脚本与图标
  README.md / README.zh-CN.md
```

## 8. 排错

- **提示 “session not found”**：会话保存在服务端内存，重启后端会失效，请重新生成一组题目。
- **提示 “this question was already answered”**：同一题被重复提交（例如双击）。刷新页面后继续下一题。
- **编程题被判错**：判分接受若干等价写法；对照反馈里的标准答案，且只提交“一条表达式”。
- **题库统计 p 值为空**：p 值来自真实作答，先用普通账号做几道题。
- **窗口没有弹出**：本机缺少 Edge/Chrome，手动打开 `http://127.0.0.1:17833/`。
- **端口被占用**：若占用者就是本应用会复用，否则自动向后扫描 29 个端口，实际端口写入 `data/logs/app.log`。
- **忘记管理员口令**：停止程序后删除 `data/app.db`（数据会丢失）并重启。

## 9. 设计说明

- 预测正确率始终显示，自适应过程可被审计，而不是黑箱。
- 题库由参数化模板生成，而不是写死几十道题，所以同一模板在后续会话里可能以不同数字再次出现。
- SM-2 的质量映射刻意简化（记住 = 4，答错 = 2），让间隔计算在复习表里可被逐行核对。
