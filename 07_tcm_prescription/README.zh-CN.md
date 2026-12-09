# 中医药方推荐与禁忌核查（《人工智能导论》期末实践 · 项目 07）

一个完全离线的工作台：把勾选的症状变成排序后的经典方剂，然后**证明**这个组合是否安全——
每一对药材都要经过“十八反 / 十九畏”的 Prolog 式 Horn 子句反向链推理核查。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 算法（不依赖 scikit-learn，不调用大模型，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手绘分层 SVG 知识图谱、中英双语。
- **桌面版 + 网页版共用同一个 EXE**：EXE 监听 `0.0.0.0:17837` 并打开无边框 Edge/Chrome 应用窗口，
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可自助注册，新账号为普通用户。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17837/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\TcmPrescription.exe`（单文件、内嵌图标，目标机器无需 Python / Node）。
运行期数据（`data/app.db`、`data/logs/app.log`、`data/browser_profile/`）生成在 EXE 同级目录。

## 4. 功能

### 方剂推荐

- 30 个症状以标签形式提供勾选，另有自由文本框（中英文别名都能匹配）。
- 排序分 = `0.7 × TF-IDF 余弦相似度 + 0.3 × 症状覆盖率`，覆盖 18 首经典方剂。
- 前三名卡片显示：综合分、覆盖率、命中症状、功效、主治、含剂量的组成表、常用剂量范围、
  煎服方法、经典加减法与注意事项。
- 知识图谱（症状 → 方剂 → 药材 → 禁忌边）用分层 SVG 绘制，可切换方剂；禁忌边为红色虚线。
- 方剂详情弹窗与药材详情弹窗（四气、五味、归经、剂量、功效、注意事项）。

### 配伍禁忌核查（本项目核心）

- 可搜索并勾选 74 味药材，每味可填剂量。
- 23 条古典药对规则**逐条**评估并显示“命中 / 未命中”，缺药的行也会说明“药方中缺少其中一味”。
- 每个命中都由 `core.ai_logic.backward_chain` 证明：事实 `herb_pair(a,b,type)`，规则
  `conflict(?a,?b,?t) :- herb_pair(?a,?b,?t)` 与对称规则 `conflict(?a,?b,?t) :- conflict(?b,?a,?t)`。
- 同时返回剂量提示（超过常用上限 1.5 倍）、妊娠/特殊人群提示、未识别药材、风险汇总，
  以及逻辑引擎规模（事实数 / 规则数）。
- 每首推荐方剂都会自动跑一次同样的核查，界面用绿色“通过”或红色“存在配伍禁忌”标记。

### 知识库、历史与双语

- 方剂页（18 张卡片含症状与功效）与药材页（74 味，可搜索，点击看详情）。
- 推荐历史按账号保存，可删除。
- 默认英文，右上角一键切换中文（侧边栏与设置页同样可切）；深浅色主题、修改密码、提交反馈。
- 管理端包含用户管理、审计日志（CSV 导出）与数据统计。

## 5. 用到的 AI 方法（对应课程要求）

| 方法             | 代码位置                                                                                             | 输入 → 输出                                                          |
|----------------|--------------------------------------------------------------------------------------------------|------------------------------------------------------------------|
| 知识图谱           | `domain/engine.py::KG`（基于 `core.ai_logic.KnowledgeGraph`）、`_kg_payload`                          | 症状/方剂/药材/禁忌三元组 → 分层 `{nodes[], edges[], width, height}` 供 SVG 绘制 |
| 一阶逻辑 / Horn 子句 | `CONFLICT_LIST`、`PAIR_FACTS`、`LOGIC_RULES`、`_prove_conflict`、`_conflict_table`（`backward_chain`） | 药对 → `{是否命中, 类型, 证明}`；23 条规则的命中/未命中表                             |
| TF-IDF + 余弦相似度 | `_formula_document`、`FORMULA_CORPUS`、`TFIDF`、`_recommend`                                        | 症状 id + 自由文本 → 排序方剂 `[{score, similarity, coverage, matched}]`   |
| 产生式规则          | `_conflict_table` 的剂量检查、`compatibility`（剂量/妊娠/风险汇总）、`_recommend`（dose_warnings）                  | 药材 + 剂量 → 警告与风险提示                                                |
| 双语生成           | `_reasons` 与各 `*_en` / `*_zh` 字段                                                                 | 结构化结果 → 双语卡片文案                                                   |

全部计算在本机完成：不调用大模型 API、不上报遥测、不访问网络。

## 6. HTTP 接口（节选）

| 方法与路径                                       | 用途                                             |
|---------------------------------------------|------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`         |
| `POST /api/engine/recommend`                | `{symptoms:[id], text}` → 前三方剂 + 配伍核查 + 推荐理由   |
| `POST /api/engine/compatibility`            | `{herbs:[{name,dose}]}` → 23 条规则结果、冲突项、剂量/妊娠提示 |
| `GET /api/engine/formulas`                  | 18 首方剂（组成、功效、主治、煎服、加减法）+ 症状词典                  |
| `GET /api/engine/herbs`                     | 74 味药材（性味归经、剂量范围、功效、注意事项）                      |
| `GET /api/engine/kg?formula=<key>`          | 某首方剂的三层子图 + 图谱规模统计                             |
| `GET /api/records?kind=tcm_recommend`       | 推荐历史                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 用户管理                                           |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                          |
| `GET /api/health`                           | 单实例探测用的存活检查                                    |

## 7. 知识库规模

- 30 个症状（表证、肺、脾、胃、心、肝、肾、津液、血分等）。
- 18 首经典方剂，出自《伤寒论》《温病条辨》《太平惠民和剂局方》《脾胃论》《医林改错》等。
- 74 味药材，包含仅出现在禁忌规则中的药材（甘遂、大戟、海藻、芫花、川乌、藜芦、硫黄、朴硝等）。
- 23 条禁忌规则：十八反 14 条、十九畏 9 条。

## 8. 安全声明

古典条文只是参考，不是个体化处方。应用始终显示免责声明，不声称可以替代执业中医师。
每味被选药材都会给出妊娠与毒性提示；剂量超过常用上限 1.5 倍时触发剂量警告。

## 9. 常见问题

- **没有弹出窗口**：缺少 Edge/Chrome 时会回退到默认浏览器，后端仍在运行，手动打开
  `http://127.0.0.1:17837/` 即可。
- **端口被占用**：启动器发现是同一应用会直接复用（单实例）；否则顺延端口并把真实端口写入日志。
- **药材名没被识别**：可用中文名、拼音 key（如 `gancao`）或英文名；配伍页列出了全部 74 个名称，
  未识别输入会明确提示。
- **杀毒软件报警**：PyInstaller 产物未签名，可加排除项；EXE 内只有 CPython、Flask 与本项目代码。
