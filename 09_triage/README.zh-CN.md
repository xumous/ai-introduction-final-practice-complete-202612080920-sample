# 智能分诊导诊系统 — 《人工智能导论》期末实践（项目 09）

一个完全离线的分诊助手：自由文本症状被分到 8 个科室之一，ID3 决策树给出紧急度，红旗症状会直接覆盖
统计结论、强制转急诊，最后用 M/M/c 排队模型估算每个科室的等待时间。

- **后端**：Python 3.11+ / Flask + SQLite，算法自行实现（不依赖 scikit-learn，不调用大模型 API）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、SVG 图表、中英一键切换。
- **桌面 + 网页同一个 EXE**：监听 `0.0.0.0:17839`，同时打开无边框 Edge 应用窗口。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通成员 | `student` | `Student@2026` |

登录页支持自助注册；管理员在管理端维护账号。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17839/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\TriageAssistant.exe`（约 12–18 MB，带图标，内嵌 CPython + Flask + 前端）。

## 4. 功能

### 分诊

- 输入：症状描述（3–1200 字）、年龄、病程（天）、自评严重度 1–10。
- 内置 5 个示例病例（胸痛、儿童发热出疹、皮肤瘙痒、痛经、咽痛鼻塞）。
- 结果卡：主科室 + 置信度、紧急度徽章、预计排队时间、容量利用率、排队 + 就诊总时长；
  两个备选科室各自带等待时间。
- 科室概率柱状图（主科室高亮）、命中的症状词、检测到的红旗症状、
  本次样本实际走过的决策树路径（特征、取值、阈值、方向），以及决策树导出的规则集。
- 急症时显示红色横幅；支持复制结论摘要与导出 JSON。

### 科室与排队

- 8 张卡片：λ（到达率/小时）、μ（单窗口服务率/小时）、c（开放窗口）、利用率进度条、平均队长、
  需要等待的概率，以及一句自然语言说明。
- 各科室等待时间对比柱状图，最忙科室高亮。
- 模型透明面板：NB 词表大小、语料条数、类别数，以及导出的决策树规则。
- 管理员可修改每个科室的 λ/μ/c（写入 SQLite kv，接口 `POST /api/engine/queue`）。

### 历史、设置、管理端

- 分诊历史：科室/紧急度徽章、结论摘要、删除、科室分布统计。
- 账号信息、改密、语言/主题切换、体验反馈。
- 管理端：用户增删改、审计日志 + CSV 导出、数据统计（复用共用 `/api/admin/*`）。

## 5. 用到的 AI 方法（对应课程要求）

| 方法                  | 代码位置                                                              | 输入 → 输出                                          |
|---------------------|-------------------------------------------------------------------|--------------------------------------------------|
| 多项式朴素贝叶斯            | `DEPT_CORPUS`、`DEPT_MODEL`、`classify_department()`                | 分词后的症状文本 → 8 个科室的后验概率（对数似然做 softmax）+ 命中的词表特征    |
| ID3 决策树             | `TREE_ROWS`、`decision_tree_fit`、`assess_urgency()`、`_tree_path()` | `[年龄, 病程, 严重度, 红旗数, 发热, 加重]` → 紧急度标签 0–3 与完整判定路径 |
| M/M/c 排队论（Erlang-C） | `queue_stats()` 调用 `core.ai_logic.mmc_queue`                      | (λ, μ, c) → 利用率 ρ、需要等待概率、平均等待分钟、平均队长、是否稳定        |
| 规则引擎（红旗症状）          | `RED_FLAGS`、`detect_red_flags()`                                  | 症状文本 → 命中的红旗；任一命中即强制紧急度=危重、科室=急诊                 |

为什么是“真算法”：NB 从 96 条带标签的双语主诉中估计先验与拉普拉斯平滑后的词似然，输出归一化概率分布；
决策树按信息增益（熵）递归生长，并能导出人类可读规则；Erlang-C 是 M/M/c 的解析公式，等待时间会随
λ、μ、c 变化，而不是写死的数字。

安全顺序在 `run_triage()` 中是显式的：**先**评估红旗，**再**接受统计结果；`assess_urgency()` 在命中红旗时
会覆盖决策树的叶子输出。

## 6. HTTP 接口

| 方法与路径                          | 用途                                                                               |
|--------------------------------|----------------------------------------------------------------------------------|
| `POST /api/engine/triage`      | `{symptoms, age, duration_days, severity}` → 科室、紧急度、排队、证据、树路径                    |
| `GET /api/engine/departments`  | 8 个科室的排队指标、平均等待、最忙科室                                                             |
| `POST /api/engine/queue`       | `{department_id, arrival_rate, service_rate, servers, save}` → M/M/c 指标（管理员可持久化） |
| `GET /api/engine/history`      | 本人分诊历史 + 科室分布                                                                    |
| `GET /api/engine/redflags`     | 红旗症状清单                                                                           |
| `GET /api/engine/model`        | 决策树规则、特征名、词表大小、类别                                                                |
| `GET /api/records?kind=triage` | 原始记录（共用核心接口）                                                                     |
| `/api/admin/*`                 | 共用的用户 / 审计 / 统计管理                                                                |

## 7. 目录结构

```
09_triage/
  app.py                入口 + META + 演示账号
  core/                 共用基础设施（store、server、launcher、mini_ai、ai_logic）
  domain/engine.py      科室语料、朴素贝叶斯、决策树、M/M/c、路由
  web/                  index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  dist/TriageAssistant.exe
```

## 8. 排错

- **窗口没有弹出**：系统缺少 Edge/Chrome → 自动回退到默认浏览器，可手动打开地址。
- **端口被占用**：启动器发现端口属于本应用会复用，否则向后扫描 29 个端口。
- **等待时间显示“—”**：说明 ρ ≥ 1，即需求超过服务能力；请加开窗口（c）或提高 μ。
- **杀毒软件报毒**：PyInstaller 产物未签名，加入排除项即可。

## 9. 关于本作业

运行期不访问网络：科室语料、红旗词表与排队参数全部内置在源码中，每条建议都附带产生它的数字。
