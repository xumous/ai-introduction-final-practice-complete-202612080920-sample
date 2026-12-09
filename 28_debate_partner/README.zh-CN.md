# AI 辩论队队友 —— 《人工智能导论》期末实践（项目 28）

一个完全离线的辩论队友：先把你的立论**表示成论证图**，再让一个用 **minimax 搜索**的对手来攻击它，
最后给你的反驳打分并标出逻辑谬误。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 搜索与 NLP（不调用大模型，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG（论证图 / 环形 / 条形）、中英双语。
- **桌面版 + 网页版共用一个 EXE**：打包后在 `0.0.0.0:17858` 启动服务，并打开无地址栏的 Edge/Chrome
  应用窗口；**关闭窗口不会停止后端**。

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

本机访问 <http://127.0.0.1:17858/>，局域网其它设备访问 `http://<本机IP>:17858/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\DebatePartner.exe`。运行期数据写在 EXE 同级目录；若目录只读则落到
`%LOCALAPPDATA%\AI101FinalPractice\ai101_28_debate_partner\`。

## 4. 功能

### 立论

- 中英双语辩题（默认“人工智能利大于弊还是弊大于利”）与立场（正 / 反）。
- 从 **24 张论点卡**（科技、就业、伦理、教育、安全）中，用 TF-IDF 相关度 + 领域多样性奖励
  自动挑出三条理由。
- 每条理由都带证据、预先写好的反驳预案、对手最强一击、证据强度与易受攻击度。
- **论证图**：顶部主张，中间理由，底部证据与反驳预案；虚线表示防守关系，点击节点可看全文。
- **论证强度评分**：逻辑、证据、覆盖、反驳、谬误风险五个维度，配环形图与条形图。
- **口播提纲**：主张 → 理由 → 证据 → 反驳，一键复制；支持导出 JSON。

### 对手攻击

- 在论证图上做 **minimax + Alpha-Beta 剪枝**：对手最小化我方论证价值，我方用防守最大化
  （搜索深度 6 层 = 3 次攻击 + 3 次防守）。
- 返回**最狠的三条攻击**，每条包含伤害值、被打的理由与推荐防守，以及交锋后的最坏论证价值。

### 模拟辩论

- 根据搜索结果生成 1–5 轮攻防脚本。
- 你可以亲自输入反驳：系统从逻辑、证据、切题、反驳四个维度打分，教练给出“好在哪 / 怎么改”。
- **谬误检测**共 8 条规则（滑坡、人身攻击、以偏概全、诉诸权威、虚假两难、循环论证、转移话题、
  稻草人），命中时给出来源片段与双语解释。

### 论点库、历史与管理端

- 可按领域 / 立场筛选的 24 张卡，展示证据、对手一击与标准防守。
- 当前账号的立论、攻击、辩论、评分历史，可删除。
- 修改密码、语言（默认英文，可切中文）、深浅色主题、体验反馈。
- 管理员：用户增删改查、审计日志 + CSV 导出、统计仪表盘。

## 5. AI 方法映射（课程要求）

| 方法                   | 代码位置                                                             | 输入 → 输出                             |
|----------------------|------------------------------------------------------------------|-------------------------------------|
| 论证图（知识表示）            | `build_case`                                                     | 辩题 + 立场 → 主张 / 理由 / 证据 / 反驳节点与有类型的边 |
| TF-IDF + 余弦相关度       | `rank_arguments`、`relevance`（用 `core.ai_logic.tfidf_fit/cosine`） | 辩题 + 卡片文本 → 相关度                     |
| 贪心多样性选择              | `select_reasons`                                                 | 排序后的卡片 → 覆盖不同领域的三条理由                |
| Minimax + Alpha-Beta | `alpha_beta`、`simulate_attacks`                                  | 论证图 → 最狠攻击路径、防守路径、论证价值              |
| NLP 相似度评分            | `evaluate_text`                                                  | 用户反驳 → 逻辑 / 证据 / 切题 / 反驳四项分数        |
| 规则式谬误检测              | `FALLACY_RULES`、`detect_fallacies`                               | 文本 → 命中的谬误与片段                       |
| 论证强度模型               | `score_case`                                                     | 理由集合 → 0–100 总分与五个子分                |

全部在本机完成：不调用大模型 API，不上报数据，不依赖网络。

## 6. 目录结构

```
28_debate_partner/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   共用基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        24 张论点卡、立论、Alpha-Beta 攻击、评分、谬误检测、路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               PyInstaller 单文件打包
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                       | 用途                                                  |
|---------------------------------------------|-----------------------------------------------------|
| `GET /api/engine/library?domain=&stance=`   | 24 张论点卡 + 领域列表                                      |
| `POST /api/engine/case`                     | `{topic_en,topic_zh,stance,lang}` → 主张、理由、论证图、评分、提纲 |
| `POST /api/engine/attack`                   | 同样的请求体 → 三条攻击、防守、最坏论证价值                             |
| `POST /api/engine/debate`                   | `{...,rounds,message}` → 多轮对话 + 用户发言评分              |
| `POST /api/engine/score`                    | `{...,text}` → 评分卡 + 谬误 + 建议                        |
| `GET /api/engine/history`                   | 当前账号的立论 / 攻击 / 辩论 / 评分记录                            |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`              |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                             |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                               |
| `GET /api/health`                           | 单实例启动器使用的健康检查                                       |

示例：

```powershell
$body = '{"topic_en":"AI does more good than harm","stance":"pro","lang":"en"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17858/api/engine/attack -ContentType application/json -Body $body
```

## 8. 排错

- **没有弹出窗口**：缺少 Edge/Chrome 时会退化为默认浏览器；服务仍在运行，手动打开
  `http://127.0.0.1:17858/` 即可。
- **端口被占用**：若占用者是本应用会直接复用（单实例）；否则自动向后扫描 29 个端口，
  实际端口写入 `data/logs/app.log`。
- **攻击数量不够**：每条理由只能被攻击一次，因此三条理由正好对应三条攻击。
- **分数偏低**：评分是“实词数量 + 证据标记 + 余弦相关度”的启发式，一句话反驳通常在 40–55 分。
- **杀毒软件拦截 PyInstaller EXE**：加入白名单即可，二进制内只有 Python 运行时和本项目代码。

## 9. 学术诚信说明

24 张论点卡为教学而写，不抄自某篇具体文献；证据以推理或广为人知的案例表述，不编造引用。
搜索、相似度与谬误检测都是请求时现场计算的真实实现。
