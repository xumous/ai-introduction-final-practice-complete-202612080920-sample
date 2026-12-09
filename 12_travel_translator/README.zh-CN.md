# 多语言实时旅游翻译官 —— 《人工智能导论》期末实践（项目 12）

一个完全离线的四语（中 / 英 / 日 / 韩）旅行翻译系统：120 条常用句短语库、88 条词典、真实的语言识别、
双向对话模式、浏览器语音输入与朗读，以及一张能看出 token 如何对齐的注意力热力图。

- **后端**：Python 3.11+ / Flask + SQLite（标准库），规则 + 统计的机器翻译，全部纯 Python（不调用任何 API）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版同一个 EXE**：监听 `0.0.0.0:17842` 并打开无地址栏的 Edge 窗口；关闭窗口后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

浏览器打开 <http://127.0.0.1:17842/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\TravelTranslator.exe`（约 14–15 MB，已带图标）。

## 4. 功能

- **四种语言**：中文 / 英语 / 日语 / 韩语，支持任意方向（12 个有序语向 + 自动识别）。
- **短语本**：120 条旅行常用句，分 5 类（点餐、问路、购物、酒店、紧急），每条四语对照，可搜索，
  一键载入翻译台。
- **词典**：88 条词级兜底翻译，结果会明确标注“词典”方法，不冒充短语库质量。
- **翻译结果**：译文、识别语言及四语概率条、方法（短语 / 词典 / 混合）、置信度、逐句明细、
  未收录词，以及 **token 对齐热力图**（源 token × 目标 token 的 softmax 注意力权重）。
- **双向对话模式**：你说你的语言、对方用他的语言回答，两个方向都翻译，以气泡形式保留在会话里。
- **语音**：`SpeechRecognition` 负责听，`speechSynthesis` 负责念；浏览器不支持时给出明确提示，
  不会出现“按钮点了没反应”。
- **历史记录**：每次翻译按账号保存，一键复用。
- 中英双语（默认英文）、深浅主题、修改密码、体验反馈、管理端（用户 / 审计 / 统计）。

## 5. AI 方法与代码位置（课程要求对应表）

| 方法                | 代码位置                                                     | 输入 → 输出                                                                                             |
|-------------------|----------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| **短语级机器翻译**       | `domain/engine.py` → `match_phrase()`、`translate_text()` | 句子 → 先做归一化精确匹配（120 条翻译记忆库）；否则用 token 重合度做模糊匹配，≥ 0.86 视为命中，置信度 0.60–0.95。                            |
| **词典贪心最长匹配**      | `dictionary_translate()`                                 | 句子 → 逐词翻译。中日文按字符贪心（长词优先）；英韩按空格切词（避免 `where` 误命中 `is` 内部的 `i`）；译成中日韩时省略英文虚词。                         |
| **语言识别**          | `detect_language()`、`script_counts()`                    | 文本 → 脚本字符统计（汉字 / 假名 / 谚文 / 拉丁）+ 词典覆盖率 → 四语 softmax。假名指向日语、谚文指向韩语、纯汉字默认中文。                           |
| **表面分词**          | `surface_tokens()`                                       | 文本 → 有序 token（拉丁词、数字、单个汉字、假名串、谚文串、标点），供对齐与词典匹配使用。                                                   |
| **Softmax 注意力对齐** | `attention_alignment()`、`_anchor()`、`_char_embedding()`  | 源 token + 目标 token → 权重矩阵。打分 = 1.6 × 词典锚点 + 0.9 × 位置核 + 0.5 × 字形余弦，再按行 softmax。前端用 `UI.heatmap` 渲染。 |
| **规则式后处理**        | `_sentence_rule()`                                       | 译文 + 疑问标记 → 按目标语言补标点 / 疑问语尾。                                                                        |

全部本地计算：不调用翻译 API、不调用大模型、运行期不联网。

## 6. 目录结构

```
12_travel_translator/
  app.py                  入口 + META + 演示账号
  core/                   共用基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        120 条短语、88 条词典、语言识别、机器翻译、注意力对齐、路由
  web/app.js              完整 Vue 应用（翻译台、对话、短语本、历史、设置、管理端）
  web/style.css           项目样式（语言条、气泡、短语卡、热力图、响应式）
  build.ps1 / App.ico
  README.md / README.zh-CN.md
```

## 7. 接口一览

| 方法 & 路径                                                             | 作用                                                                      |
|---------------------------------------------------------------------|-------------------------------------------------------------------------|
| `POST /api/engine/translate`                                        | `{text, source, target, mode}` → 译文、识别语言与概率、方法、置信度、逐句明细、token、对齐矩阵、未收录词 |
| `POST /api/engine/detect`                                           | `{text}` → 语言、概率分布、脚本统计、token                                           |
| `GET /api/engine/phrases?category=&q=`                              | 短语本（四语）+ 分类                                                             |
| `GET /api/engine/languages`                                         | 支持的语言（含语音代码）、分类、短语/词典条数                                                 |
| `GET /api/engine/history`                                           | 当前账号的翻译历史                                                               |
| `POST /api/auth/login`、`GET /api/auth/me`、`POST /api/auth/password` | 共用鉴权                                                                    |
| `GET/POST/PATCH/DELETE /api/admin/users...`                         | 管理端用户管理                                                                 |
| `GET /api/admin/audit`、`/api/admin/stats`、`/api/admin/audit.csv`    | 审计与统计                                                                   |
| `GET /api/health`                                                   | 健康检查                                                                    |

成功：`{"ok": true, "data": ...}`；失败：`{"ok": false, "error": "..."}` + 4xx。

## 8. 排错

- **麦克风没反应**：`SpeechRecognition` 需要 Chrome/Edge，且页面必须来自 `localhost` 或 HTTPS；
  不支持时界面会提示改用键盘输入。
- **没有语音输出**：`speechSynthesis` 可能缺少对应语言的语音包；文字结果仍然正常显示，
  应用会明确提示限制，而不是静默失败。
- **端口被占用**：启动器发现是本应用就复用；否则向后扫描 29 个端口（真实端口见 `data/logs/app.log`）。
- **忘记管理员口令**：删除 `data/app.db` 后重启即可重建（数据会丢）。

## 9. 设计说明

- 120 条短语是质量的主要来源：游客真正会遇到的场景由短语库给出“人话”译文，词典兜底则明确标注。
- 对齐矩阵是真实的注意力计算（缩放点积思想 + 人工设计特征），不是装饰图：词典锚点会让对应格子变亮，
  位置核负责填补其余部分。
- `translate` 的 `mode: "dialog"` 只用于标记历史；翻译本身只取决于方向，因此同一接口同时服务
  单句与对话两种界面。
