# 网络舆情监测与分析仪表盘 —— 《人工智能导论》期末实践（项目 27）

一个完全离线的舆情监测仪表盘，回答每个院长都在问的问题：**校园里对“AI 进入大学课堂”到底是什么态度？**
内置 60 条中英双语帖子，跑通情感分析、情绪分类、话题聚类、PCA 降维、PageRank 影响力排序，
并自动生成双语舆情简报。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 实现 NLP / 机器学习（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版共用一个 EXE**：打包后在 `0.0.0.0:17857` 启动服务，并打开无地址栏的 Edge/Chrome 应用窗口；
  **关闭窗口不会停止后端**。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可直接注册，新账号角色为 `user`。管理员可新建、停用、重置口令、删除账号
（最后一个启用的管理员受保护）。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

本机访问 <http://127.0.0.1:17857/>，局域网其它设备访问 `http://<本机IP>:17857/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\OpinionDashboard.exe`。运行期数据写在 EXE 同级目录；若目录只读则落到
`%LOCALAPPDATA%\AI101FinalPractice\ai101_27_opinion_dashboard\`。

## 4. 功能

### 监测仪表盘

- **筛选**：关键词、情感（正 / 中 / 负）、情绪、账号、话题簇、话题数量（3–5）、负面告警阈值。
- **告警条**：负面占比超阈值显示红色；担忧情绪集中显示黄色；一切正常显示绿色。
- **KPI 卡**：分析帖子数、负面占比、总互动量、活跃账号、平均情感分、话题簇数。
- **逐小时趋势**：折线是帖子量，柱状是负面占比。
- **情感分布**：词典法（含否定词与程度副词）+ 教育领域词表；环形图显示负面占比。
- **情绪标签**：朴素贝叶斯判断语气（支持 / 担忧 / 批评 / 期待 / 中立），并用情感极性校准。
- **话题聚类**：TF-IDF → LSA → K-Means；每个簇显示规模、主题词、负面占比，点击即筛选全站。
- **语义地图**：PCA 把每条帖子投影到二维，按簇着色。
- **帖子流**：作者、身份、时间、情感、情绪、点赞、转发、所属话题。
- **导出**：当前筛选结果可一键导出为 CSV（UTF-8 带 BOM，Excel 直接打开不乱码）。
- **影响力榜**：在转发关系图上跑带权 PageRank；点击账号即可筛选。

### 舆情简报

- 一键生成**标题 + 四段正文**（总体态势 / 传播趋势 / 风险研判 / 应对建议），中英各一份，
  使用仪表盘当前的筛选条件。
- 支持复制到剪贴板、下载 Markdown；每次生成都会写入历史。

### 导入、历史与管理端

- 粘贴 JSON 数组（author、content_en/content_zh、likes、reposts、created_at），逐行校验后
  保存到当前账号，并合并进每一次分析；可一键清空导入内容。
- 当前账号的分析与简报历史，可删除。
- 修改密码、语言（默认英文，可切中文）、深浅色主题、体验反馈。
- 管理员：用户增删改查、审计日志 + CSV 导出、统计仪表盘。

## 5. AI 方法映射（课程要求）

| 方法          | 代码位置                                                      | 输入 → 输出                  |
|-------------|-----------------------------------------------------------|--------------------------|
| 词典情感 + 否定处理 | `analyze_sentiment`（封装 `core.ai_logic.sentiment_analyze`） | 帖子正文 → [-1,1] 分数、三分类、命中词 |
| 领域词表融合      | `DOMAIN_POSITIVE` / `DOMAIN_NEGATIVE`                     | 词集合 → 领域极性               |
| 朴素贝叶斯情绪     | `EMOTION_MODEL`、`classify_emotion`                        | 词序列 → 情绪标签 + Top-3 概率    |
| TF-IDF      | `core.ai_logic.tfidf_fit`（在 `cluster_posts` 中调用）          | 文档集合 → L2 归一化向量          |
| K-Means     | `core.mini_ai.kmeans_fit`                                 | 向量 → 簇标签、质心、惯性           |
| PCA（LSA）    | `core.mini_ai.pca_fit`                                    | 140 维 → 5 维语义空间 + 二维散点   |
| PageRank    | `pagerank` / `build_edges`                                | 转发图 → 每个账号的影响力分数         |
| 简报生成        | `make_brief`                                              | 统计指标 → 四段式双语文本           |

全部在本机完成：不调用大模型 API，不上报数据，不依赖网络。

## 6. 目录结构

```
27_opinion_dashboard/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   共用基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        60 条帖子、情感、NB 情绪、K-Means、PCA、PageRank、简报、路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               PyInstaller 单文件打包
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                       | 用途                                                                   |
|---------------------------------------------|----------------------------------------------------------------------|
| `GET /api/engine/dashboard`                 | 首屏默认分析                                                               |
| `POST /api/engine/analyze`                  | `{keyword,sentiment,emotion,author,cluster,k,threshold,lang}` → 完整分析 |
| `POST /api/engine/import`                   | `{posts:"[{...}]"}` → 导入并重新分析                                        |
| `POST /api/engine/import/clear`             | 清空当前账号的导入内容                                                          |
| `POST /api/engine/brief`                    | 同样的筛选体 → 四段式双语简报                                                     |
| `GET /api/engine/history`                   | 当前账号的分析 / 简报 / 导入记录                                                  |
| `GET /api/engine/authors`                   | 账号目录 + 实时 PageRank                                                   |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                               |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                                              |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                                                |
| `GET /api/health`                           | 单实例启动器使用的健康检查                                                        |

示例：

```powershell
$body = '{"k":4,"threshold":0.3,"sentiment":"negative","lang":"zh"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17857/api/engine/analyze -ContentType application/json -Body $body
```

## 8. 排错

- **没有弹出窗口**：缺少 Edge/Chrome 时会退化为默认浏览器；服务仍在运行，手动打开
  `http://127.0.0.1:17857/` 即可。
- **端口被占用**：若占用者是本应用会直接复用（单实例）；否则自动向后扫描 29 个端口，
  实际端口写入 `data/logs/app.log`。
- **某个话题显示“综合讨论”**：无监督聚类的命名只依据关键词重合度，它是提示而不是标准答案，
  请结合旁边的主题词一起看。
- **导入被拒绝**：每行至少要有 `content_en` 或 `content_zh`（≤400 字），一次最多 40 条。
- **杀毒软件拦截 PyInstaller EXE**：加入白名单即可，二进制内只有 Python 运行时和本项目代码。

## 9. 学术诚信说明

60 条帖子是合成的，但按真实校园讨论的语义与语气撰写；时间戳固定，保证每次演示可复现。
情感分析、聚类、PCA、PageRank、朴素贝叶斯都是请求时现场计算的真实实现，界面上的图表
不是预制动画。
