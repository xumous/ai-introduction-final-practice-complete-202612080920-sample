# 智能文档问答系统（RAG）—— 《人工智能导论》期末实践 29

一个完全离线的检索增强问答应用：只依据所选文档回答，每条结论都附块编号、章节与原文引用；
当证据不足时明确回答“文档中未找到依据”，不编造。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 信息检索算法，不调用任何大模型 API、不联网。
- **前端**：Vue 3（本地 `vue.global.prod.js`），手写 SVG 图表，中英双语。
- **桌面版 + 网页版共用一个 EXE**：监听 `0.0.0.0:17859`，启动即打开无边框 Edge/Chrome 应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可自助注册，新账号为普通用户。管理员端提供用户管理、审计日志（可导出 CSV）与使用统计。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 仅网页服务
```

浏览器打开 <http://127.0.0.1:17859/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\RAGQA.exe`（约 12~18 MB），内嵌 `App.ico`、CPython、Flask、算法与前端。运行期数据位于
EXE 同目录（`data\app.db`、`data\logs\app.log`）；若目录只读则自动迁移到
`%LOCALAPPDATA%\AI101FinalPractice\ai101_29_rag_qa\`。

## 4. 功能

### 文档库

- 内置《计算机网络协议手册》节选（中英双语，10 节）：TCP/IP 分层、IPv4 编址、TCP 生命周期、
  拥塞控制、HTTP、DNS、TLS、UDP/QUIC、NAT、排障顺序，每种语言约 6800 字符。
- 可粘贴自定义文档（200~30000 字符），立即切块、建索引并保存在本地数据库。

### 问答页

- 句子感知切块：200~400 字符一块，相邻块重叠 40 字符。
- 混合检索：**BM25 + LSA**，两个权重滑块（默认 60/40）。
- 抽取式回答：从最相关块中挑出最相关原句，不生成新句子。
- 引用卡：块编号、章节、BM25 / LSA / 融合分数与命中句。
- 来源查看器：打开全文并高亮引用段落。
- 置信度仪表：分数密度、查询覆盖率、头名间距、引用支撑四个分项；低于阈值时改为诚实拒答。

### 检索调试

- 表格展示**每个块**的原始/归一化 BM25、原始/归一化 LSA 余弦、融合分数、排名与预览；
  前 12 名柱状图；LSA 各主成分解释方差。

### 内置评测

- 10 道题：8 道可回答（覆盖不同章节），2 道故意超出文档（BGP、OSPF）。
- 计算双语检索命中率（Hit@3）、引用覆盖率、拒答准确率与平均置信度。

### 其它页面

- 提问历史（可删除）、双语切换、深色/浅色主题、修改密码、体验反馈；
- 管理员：用户、审计、统计。

## 5. AI 方法映射

| 方法          | 代码位置                                             | 输入 → 输出                                     |
|-------------|--------------------------------------------------|---------------------------------------------|
| 句子感知切块      | `chunk_section()` / `chunk_document()`           | 章节正文 → 200~400 字符、重叠 40 字符、带全局偏移的块          |
| BM25        | `retrieve()` 调用 `core.ai_logic.bm25_rank`        | 查询 + 块文本 → 每块词法分数（k1=1.5，b=0.75），归一化到 [0,1] |
| LSA（截断 SVD） | `lsa_fit()` / `lsa_query()` / `lsa_similarity()` | TF-IDF 矩阵 → 4 维语义空间，查询用右奇异向量投影              |
| 混合融合        | `retrieve()`                                     | 归一化 BM25 与 LSA → `0.6·BM25 + 0.4·LSA` 加权分数  |
| 抽取式问答       | `extract_answer()` / `_score_sentence()`         | 前 2 个块 → 最相关原句，限制同章节避免拼接错主题                 |
| 置信度校准       | `calibrate_confidence()`                         | 密度、覆盖率、头名间距、引用支撑 → 0~1 置信度                  |
| 实体接地 / 拒答   | `_unknown_entities()` + 阈值                       | 问题中的实体不在文档中，或融合分数/覆盖率过低 → 拒答                |

全部离线完成：没有大模型 API、没有遥测、不依赖互联网。

## 6. HTTP 接口

| 方法与路径                                    | 作用                                                         |
|------------------------------------------|------------------------------------------------------------|
| `POST /api/auth/login`                   | `{username,password}` → `{token,user}`                     |
| `GET /api/engine/documents`              | 文档清单（块数、字符数）                                               |
| `POST /api/engine/document`              | `{title,text}` → 新增自定义文档并建索引                               |
| `GET /api/engine/document?doc=&lang=`    | 全文、章节偏移与全部块                                                |
| `POST /api/engine/ask`                   | `{question,doc,lang,weight_bm25,weight_lsa}` → 双语答案、引用、置信度 |
| `GET /api/engine/debug?q=&doc=&lang=`    | 每个块的 BM25 / LSA / 融合分数                                     |
| `GET /api/engine/eval?lang=both`         | 10 题评测与指标                                                  |
| `GET /api/engine/history`                | 当前用户的提问历史                                                  |
| `GET /api/admin/users`、`/audit`、`/stats` | 管理员接口                                                      |
| `GET /api/health`                        | 单实例探测的存活检查                                                 |

统一返回 `{"ok": true, "data": ...}`；错误返回 `{"ok": false, "error": "..."}` 与 4xx 状态码。

## 7. 排错

- **窗口没打开**：系统缺少 Edge/Chrome 时会退回默认浏览器；手动打开 `http://127.0.0.1:17859/`。
- **端口被占用**：启动器会识别“是否本应用”并复用端口（单实例），否则向后扫描 29 个端口，
  实际端口写在 `data/logs/app.log`。
- **杀毒软件误报**：PyInstaller 产物未签名，但只包含 Python 运行时与本项目代码，可按需加白名单。
- **自定义文档效果差**：请使用 UTF-8 纯文本（不要 HTML），系统按字面切块与检索。
- **总是被拒答**：问题可能超出文档，或融合分数/覆盖率低于侧栏展示的阈值；改用文档中出现过的术语再问。

## 8. 学术诚信说明

系统刻意采用“抽取 + 拒答”的设计：不生成文档外内容，证据不足就直接说没有。这对应课程要求
“带引用的回答，或者诚实地说文档里没有”，实现位于 `answer_question()` 与 `_unknown_entities()`。
