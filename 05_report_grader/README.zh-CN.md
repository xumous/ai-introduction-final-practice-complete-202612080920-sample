# 智能实验报告批改系统（《人工智能导论》期末实践 · 项目 05）

一个完全离线的实验报告批改工作台：解析报告结构、对提交的 Python 代码做静态分析、按五维量规
逐条打分并给出段落级证据，再用“20 份教师已评分样本”训练线性回归把规则分校准到教师口径，
最后用决策树给出 A~F 等级。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 算法（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版共用同一个 EXE**：EXE 监听 `0.0.0.0:17835` 并打开无边框 Edge/Chrome 应用窗口，
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可自助注册；管理员可以创建 / 停用 / 重置 / 删除账号，并且是唯一能修改量规权重的角色。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17835/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\ReportGrader.exe`（单文件、内嵌图标，目标机器无需 Python / Node）。
运行期数据（`data/app.db`、`data/logs/app.log`、`data/browser_profile/`）生成在 EXE 同级目录。

## 4. 功能

### 批改台（单份）

- 三栏布局：报告正文、学生代码、批改结果并排对照。
- 报告结构解析：目的 / 方法 / 结果 / 讨论 / 结论，支持 `Purpose: ...` 这类行内标题；
  显示章节覆盖率与缺失章节。
- AST 静态分析：函数数、圈复杂度、循环嵌套、注释率、文档字符串、最长行，并识别裸 `except`、
  `eval`/`exec`、空 `pass` 块、缺文档字符串、函数/行过长、注释不足等问题（带行号）。
- 五维量规（正确性 / 方法与过程 / 结果分析 / 规范性 / 学术诚信），每维 0~100 分、双语评语，
  并给出最多 4 条“段落或代码行”级证据。
- 总分：先算加权规则分，再用**线性回归校准**到教师口径；界面显示 R²、截距与各维系数。
- 等级：用**ID3 决策树**（特征：加权分 / 章节覆盖率 / 代码质量）给出 A~F，并把树导出为可读的
  IF/THEN 规则展示出来。
- 个性化改进建议：按 `(100 − 维度分) × 权重` 排序，每条都标注“去哪个章节/哪一行改”。
- 支持导出 JSON 与一键复制摘要。

### 批量批改

- 粘贴 JSON 数组（最多 30 份）或载入演示批次，得到逐份得分、等级分布柱状图、平均/最高/最低分与结果表。

### 量规、样本与历史

- 五个维度的权重滑块，保存前自动归一化；管理员可保存，任何人可一键恢复默认。
- 样本库：20 份教师已评分报告，显示质量档位、教师总分与五维分。
- 历史：单份与批量记录，可删除。

### 双语与管理端

默认英文，右上角一键切换中文（侧边栏与设置页同样可切）；深浅色主题、修改密码、提交反馈。
管理端包含用户管理、审计日志（CSV 导出）与数据统计。

## 5. 用到的 AI 方法（对应课程要求）

| 方法             | 代码位置                                                                                                | 输入 → 输出                                                       |
|----------------|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------|
| AST 静态分析       | `domain/engine.py::analyze_code`、`_loop_depth`、`_annotate_parents`                                  | Python 源码 → `{metrics, functions, issues}`（行数、复杂度、注释率、带行号的模式） |
| 规则量规评分 + 证据抽取  | `_score_correctness`、`_score_method`、`_score_analysis`、`_score_norm`、`_score_integrity`、`_evidence` | 解析后的报告 + 代码分析 + 相似度 → 每维 `{score, evidence[]}`                |
| TF-IDF + 余弦相似度 | `TFIDF_MODEL = tfidf_fit(...)`、`_similarity`                                                        | 报告文本 + 20 份样本 → `{max, match_id, top[3]}` 相似度排名               |
| 线性回归校准         | `_train_models`、`linear_regression_fit`、`linear_regression_predict`                                 | 20 样本 × 加权规则分 → 教师总分（斜率 0.88、截距 9.5、R² 0.84）                  |
| ID3 决策树分级      | `_train_models`、`decision_tree_fit`、`decision_tree_predict`、`tree_to_rules`                         | `[校准分, 覆盖率, 代码质量]` → `A~F` 等级 + 可读规则                          |
| 文本结构解析         | `parse_report`、`_match_section`、`split_sentences`                                                   | 原始报告 → 章节、句子、覆盖率、缺失列表                                         |

全部计算在本机完成：不调用大模型 API、不上报遥测、不访问网络。

## 6. HTTP 接口（节选）

| 方法与路径                                       | 用途                                                 |
|---------------------------------------------|----------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`             |
| `POST /api/engine/grade`                    | `{title,report,code}` → 分数、等级、五维、证据、建议             |
| `POST /api/engine/batch`                    | `{items:[{title,report,code}]}` → `{items, stats}` |
| `GET /api/engine/rubric`                    | 当前权重、维度定义、样本统计、是否可编辑                               |
| `POST /api/engine/rubric`                   | `{weights}` → 归一化后的权重（仅管理员）                        |
| `GET /api/engine/samples`                   | 20 份已评分样本（`?full=1` 附带报告与代码）                       |
| `GET /api/records?kind=report_grade`        | 当前用户批改历史                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 用户管理                                               |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                              |
| `GET /api/health`                           | 单实例探测用的存活检查                                        |

## 7. 量规与评分模型

| 维度    | 键             | 默认权重 | 主要信号                     |
|-------|---------------|------|--------------------------|
| 正确性   | `correctness` | 30%  | 目的—结果—结论闭环、量化数据、单位、代码可解析 |
| 方法与过程 | `method`      | 20%  | 器材、参数、步骤词、函数封装、注释        |
| 结果分析  | `analysis`    | 25%  | 因果词、误差来源、不足与改进、篇幅        |
| 规范性   | `norm`        | 15%  | 五章节齐全、注释率、文档字符串、行宽、图表引用  |
| 学术诚信  | `integrity`   | 10%  | 与样本相似度、数据来源说明、句子重复率      |

等级阈值：A ≥ 90、B ≥ 80、C ≥ 70、D ≥ 60、F < 60。决策树在“校准分 / 章节覆盖率 / 代码质量”上训练；
最终等级取“决策树判断”与“阈值判断”中**更保守**的一档，避免“高分但缺章节、代码异常却判 A”的不一致。
两个判断值与决策树规则都会显示在结果面板中。

## 8. 常见问题

- **没有弹出窗口**：缺少 Edge/Chrome 时会回退到默认浏览器，后端仍在运行，手动打开
  `http://127.0.0.1:17835/` 即可。
- **端口被占用**：启动器发现是同一应用会直接复用（单实例）；否则顺延端口并把真实端口写入日志。
- **杀毒软件报警**：PyInstaller 产物未签名，可加排除项；EXE 内只有 CPython、Flask 与本项目代码。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（会丢数据）后重启，演示账号会自动重建。
