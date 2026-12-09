# 学术论文阅读助手 —— 《人工智能导论》期末实践（项目 02）

把晦涩论文变成可以走进去的地图。粘贴论文全文（或载入内置的《AI-Newton》示例），立刻得到：
一句话总结、入门版与专家版摘要、带原文引用的核心贡献、方法流程、双语术语表、可点击的思维导图、
局限与未来工作、可引用金句，以及**每个回答都带句子编号引用**的论文问答。

全程离线：不调用任何大模型 API、不引用 CDN、不上报数据。Python 依赖只有 Flask，
算法全部用标准库与仓库共用的 `core/` 模块实现。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可直接注册（新账号为 `user` 角色）。管理员可创建、停用、重置口令、删除账号，
最后一个管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + HTTP 服务（0.0.0.0:17832）
.\.venv\Scripts\python app.py --web    # 只启动 Web 服务
```

浏览器打开 <http://127.0.0.1:17832/>。关闭桌面窗口后，后端仍继续运行。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\PaperReader.exe`（单文件，内嵌 `App.ico`、CPython、Flask 与前端）。
运行期数据写在 EXE 同级的 `data/`（`app.db`、`logs/`、`browser_profile/`）；
若该目录只读，会自动回退到 `%LOCALAPPDATA%\AI101FinalPractice\ai101_02_paper_reader\`。

## 4. 功能

### 学生端

- **论文输入**：最多 8 万字符，可填标题，或一键载入内置的 1500 词英文示例论文
  《AI-Newton: A Concept-Driven Physical Law Discovery System without Prior Physical Knowledge》
  （为本项目原创撰写，含摘要/引言/相关工作/方法/实验/结果/局限/结论）。
- **摘要标签页**：一句话总结、入门版（问题 → 做法 → 发现）、专家版（设置 → 方法 → 证据 → 结论）、
  3~5 条核心贡献（严格引用支撑句）、方法流程步骤、句子角色柱状图、按类型分组的局限、
  未来工作、可引用金句。
- **思维导图标签页**：SVG 树（根 → 小节分支 → 术语/句子叶子），节点可点击查看关联原文，
  画布上标注引用编号。
- **术语表标签页**：TF-IDF 权重最高的术语 + 中文译名 + 双语释义 + 权重条 + 出现句数与首次出现小节，
  并展示前 24 个高权重词。
- **论文问答标签页**：BM25 + LSA 混合检索，答案从带编号的句子中引用，并给出每条引用的
  BM25 / LSA 分数条；检索不到时明确回答“论文未提及”。
- 整份报告可导出 Markdown；引用可一键复制；默认英文，右上角切换中文；深浅色主题；改密与反馈。

### 管理端

- 用户增删改查、角色设置、停用/启用、重置口令，最后一个管理员保护。
- 审计日志（登录、分析、提问、管理动作）与 CSV 导出。
- 数据统计：用户数、业务记录数、审计总量、动作分布图、运行时长。

## 5. 用到的 AI 方法（与代码位置、输入输出对应）

| 方法              | 代码位置                                                                      | 输入 → 输出                                       |
|-----------------|---------------------------------------------------------------------------|-----------------------------------------------|
| 分节 + 分句         | `domain/engine.py` → `parse_paper()`                                      | 论文全文 → `{id, section, text, tokens}` 句子表      |
| TF-IDF          | `tfidf_table()`（调用 `core.ai_logic.tfidf_fit`）                             | 句子列表 → 词权重、关键词排序、每句信息量                        |
| LSA（PCA 近似 SVD） | `build_lsa()`、`project_query()`（调用 `core.mini_ai.pca_fit`）                | 90 维 TF-IDF 矩阵 → 3 维语义向量 + 解释方差               |
| TextRank        | `textrank_scores()`                                                       | 句子相似度图 → 每句 PageRank 分数（0~1）                  |
| BM25            | `bm25_scores()`（k1=1.5，b=0.75，含轻量词干化）                                     | 查询词 + 句子词 → 每句 BM25 分数                        |
| 混合检索            | `answer_question()`                                                       | 问题 → `0.6·BM25 + 0.4·LSA` 排序、前 3 条引用、命中/未命中判定 |
| 朴素贝叶斯句子角色       | `ROLE_MODEL`、`classify_role()`（调用 `core.mini_ai.naive_bayes_*`）           | 句子词 → 角色（背景/目标/方法/实验/结果/局限/结论）+ 概率            |
| 线索词规则           | `ROLE_CUES`、`QUERY_BRIDGE`                                                | 句子文本 → 线索命中加分；中文提问 → 英文查询词                    |
| 模板化双语 NLG       | `make_summaries()`、`make_contributions()`、`make_limits()`、`make_quotes()` | 结构化特征 → 中英文案，每句结论都挂句子编号                       |

为什么不是“假模拟”：摘要都是抽取式引用；关键词来自真实 TF-IDF 计算；检索分数在界面上可见；
句子角色分类器是训练过的多项式朴素贝叶斯模型，训练语料写在代码里可核对。

## 6. HTTP 接口

| 方法与路径                                                            | 请求体 / 参数                           | 作用                                   |
|------------------------------------------------------------------|------------------------------------|--------------------------------------|
| `GET /api/engine/paper/sample`                                   | –                                  | 内置示例论文 + 词数/句数                       |
| `POST /api/engine/analyze`                                       | `{text, title?}`                   | 完整阅读报告（`*_en` / `*_zh` 成对）+ `digest` |
| `POST /api/engine/ask`                                           | `{question, digest?, text?, lang}` | 回答 + 引用 + BM25/LSA 分数                |
| `GET /api/engine/history`                                        | –                                  | 当前用户的历史分析                            |
| `POST /api/auth/login`、`/register`、`/logout`、`/password`         | –                                  | 共用鉴权                                 |
| `GET/POST/PATCH/DELETE /api/admin/users...`                      | –                                  | 管理员用户管理                              |
| `GET /api/admin/audit`、`/api/admin/audit.csv`、`/api/admin/stats` | –                                  | 审计与统计                                |
| `GET /api/health`、`/api/meta`                                    | –                                  | 存活探测与元信息                             |

业务响应统一为 `{"ok": true, "data": ...}`；错误返回 `{"ok": false, "error": "..."}` 并带 4xx 状态码。

## 7. 目录结构

```
02_paper_reader/
  app.py                  入口：元信息 META（名称/标语/端口/方法清单）、演示账号
  core/                   共用基础设施（store、Flask 工厂、launcher、mini_ai、ai_logic）
  domain/engine.py        解析、TF-IDF、LSA、TextRank、BM25、贝叶斯角色分类、路由
  web/app.js              Vue 3 单页应用（登录、工作台、导图、术语、问答、管理端）
  web/style.css           专属样式（摘要卡、标签页、导图、引用卡、响应式）
  web/index.html          SPA 入口
  build.ps1 / App.ico     打包脚本与图标
  README.md / README.zh-CN.md
```

## 8. 排错

- **提示“至少 200 字符”**：分析需要真实正文，先点“载入示例论文”。
- **回答是“论文未提及”**：BM25 与 LSA 都低于阈值。请用论文里的术语提问
  （如 “description length”、“inverse-square law”）。
- **长论文较慢**：LSA 需要构建 90 维 TF-IDF 矩阵并做 PCA，1500 词论文约 1 秒；
  2 万词以上仍可运行，但耗时增加。
- **窗口没有弹出**：本机缺少 Edge/Chrome，手动打开 `http://127.0.0.1:17832/`。
- **端口被占用**：若占用者就是本应用会直接复用，否则自动向后扫描 29 个端口，
  实际端口写入 `data/logs/app.log`。
- **忘记管理员口令**：停止程序后删除 `data/app.db`（数据会丢失）并重启，演示账号会重建。

## 9. 学术诚信说明

系统生成的每一句话，要么是对被分析论文的原文引用，要么是对分析结果本身的陈述
（例如“第 23 句的 TextRank 分数最高”）。系统不会编造论文内容：检索不到时明确说明“论文未提及”。
