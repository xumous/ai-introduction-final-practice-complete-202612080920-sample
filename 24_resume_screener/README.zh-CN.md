# 简历筛选与面试模拟官 —— 《人工智能导论》期末实践 24

一个离线的招聘助手：粘贴 1 份 JD 与最多 6 份简历，系统会解析双方信息、按五个维度打分并排序，
用决策树给出推荐结论并解释原因，再把能力缺口变成 8 道模拟面试题，最后按量规给每个回答打 1~5 分。

- **后端**：Python 3.11+ / Flask，SQLite（标准库），纯 Python AI 算法（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版同一个 EXE**：启动即在 `0.0.0.0:17854` 监听并打开无地址栏的 Edge/Chrome 窗口；
  关闭窗口不会停止后端。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册。管理员可创建、停用、重置密码、删除账号，最后一个管理员受保护。

## 2. 从源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17854/>；服务绑定 `0.0.0.0`，局域网可用 `http://<本机IP>:17854/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\ResumeScreener.exe`（单文件，内嵌图标、CPython、Flask 与前端）。

## 4. 功能

### 筛选工作台

- **输入**：JD 文本框 + 最多 6 个简历块（姓名 + 正文）；一键载入示例 JD 与 6 份示例简历
  （强匹配 / 中匹配 / 转岗 / 应届 / 数据岗 / 弱匹配）。
- **JD 解析**：必需技能（带出现频次权重）、学历要求、年限要求与关键词全部展示，用户能看到匹配依据。
- **排序表**：排名、总分、五维迷你柱、按量规给出的推荐结论（强烈推荐 / 推荐 / 待定 / 不推荐）与每行操作。
- **候选人详情**：解析出的画像（邮箱、电话、年限、学历、TF-IDF 余弦）、五维柱状图、已满足与缺失要求、
  亮点/短板句子、项目列表、决策树的判定路径，以及决策树结论是否与量规一致。
- **可解释性**：界面直接打印五维权重与决策树前几条 IF-THEN 规则。
- **导出**：排序 CSV 与 JSON 报告（筛选结果 + 面试评分卡）。

### 面试间

- 依据缺口生成 8 道题：5 道技术题（最强技能深挖、缺失技能学习力、系统设计、调试、影响力证据）
    + 3 道行为题（冲突、失败复盘、动机）。
- 聊天式面试：逐题回答，得到 1~5 分与四项量规条（要点覆盖、篇幅、结构、具体性）、
  优点、改进建议与一句追问。
- 评分卡：平均分、技术均分、行为均分、最终结论与逐题柱状图；支持重新面试、提前结束、删除历史。

### 管理员控制台

- 用户管理（增删改停用、重置密码）、审计日志（CSV 导出）、数据统计（动作分布图）。

## 5. 用到的 AI 方法（与课程要求的对应关系）

| 方法                  | 代码位置                                                        | 输入 → 输出                  |
|---------------------|-------------------------------------------------------------|--------------------------|
| TF-IDF（JD + 简历共享词表） | `screen()` 调用 `core.ai_logic.tfidf_fit`                     | 文档 → L2 归一化向量            |
| 余弦相似度               | `score_candidate()` 调用 `core.ai_logic.cosine`               | JD 向量 vs 简历向量 → 0~1 语义匹配 |
| 词表 + 正则信息抽取         | `extract_skills / degree / years / projects / contact`      | 原始文本 → 结构化画像             |
| 加权评分量规              | `score_candidate()`、`WEIGHTS`                               | 五个特征 → 0~100 总分          |
| ID3 决策树             | `train_decision_tree()` 调用 `core.mini_ai.decision_tree_fit` | 量化后的五维分数 → 推荐类别（交叉校验）    |
| 规则导出（可解释）           | `tree_to_rules()` + `_tree_path()`                          | 决策树 → IF-THEN 规则与单人判定路径  |
| 模板化 NLG             | `generate_questions()`                                      | 能力缺口 → 8 道双语面试题          |
| 回答评分量规              | `score_answer()`                                            | 回答 + 期望关键词 → 1~5 分与四项分解  |
| 关键词抽取               | `extract_keywords()`（`core.ai_logic`）                       | JD 文本 → 主要术语             |

全程本地计算：不调用任何大模型 API，无遥测，无外网依赖。

## 6. 目录结构

```
24_resume_screener/
  app.py                  入口 + META + 演示账号
  core/                   共用基础设施
  domain/engine.py        技能词表、解析、打分、决策树、面试评分与路由
  web/                    index.html / app.js / style.css / base.css / ui.js / vue.global.prod.js
  build.ps1               PyInstaller 打包脚本
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                       | 作用                                                              |
|---------------------------------------------|-----------------------------------------------------------------|
| `POST /api/engine/screen`                   | `{jd, resumes:[{name,text}]}` → 排序、五维分数、缺口、决策树规则                |
| `POST /api/engine/questions`                | `{jd, resume_text, name}` → 8 道题与缺口摘要                           |
| `POST /api/engine/interview`                | `{action:"start"\|"answer"\|"summary", ...}` → 开场白 / 量规评分 / 评分卡 |
| `GET /api/engine/history`                   | 当前账号的筛选与面试历史                                                    |
| `POST /api/auth/login`、`GET /api/auth/me`   | 登录与会话                                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 用户管理                                                            |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                                           |
| `GET /api/health`                           | 单实例探测的存活检查                                                      |

所有响应统一为 `{"ok": true, "data": ...}`；错误为 `{"ok": false, "error": "..."}` + 4xx 状态码。

## 8. 排错

- **窗口没有弹出**：缺少 Edge/Chrome 时回退到默认浏览器；后端仍在运行，可手动打开
  <http://127.0.0.1:17854/>。
- **端口被占用**：若占用者是本应用则复用（单实例），否则顺延扫描后续 29 个端口，实际端口写入
  `data/logs/app.log`。
- **分数全是 0**：简历里需要出现可识别的技能、年限与学历；载入示例简历可看到期望格式。
- **忘记管理员密码**：停止程序、删除 `data/app.db`（会丢数据）后重启，演示账号会重建。

## 9. 数据说明

- 技能词表：52 个规范技能，含中英别名（如 `js` → JavaScript、`机器学习` → machine learning）。
- 决策树在启动时用 800 条固定种子的合成样本训练（`random.Random(20261208)`），特征按 0.1 量化，
  因此同一份构建每次得到相同的规则；它作为量规结论的交叉校验展示，并给出每个候选人的判定路径。
- JD 与简历以截断形式存入本地 SQLite，供历史页回看。
