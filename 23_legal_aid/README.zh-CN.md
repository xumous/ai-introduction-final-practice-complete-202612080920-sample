# 法律援助与咨询助手 —— 《人工智能导论》期末实践 23

一个离线的法律援助助手，覆盖 **劳动纠纷 / 租房合同 / 消费维权** 三类日常争议。
你用日常语言描述事实，系统判断案由、检索相关法条，并把事实转换成带时限的维权步骤、证据清单和可下载文书。

- **后端**：Python 3.11+ / Flask，SQLite（标准库），纯 Python 实现的 AI 算法（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版同一个 EXE**：程序启动即在 `0.0.0.0:17853` 监听，并打开一个无地址栏的 Edge/Chrome 应用窗口；
  关闭窗口不会停止后端。

> **免责声明**：结果由内置规则与法条自动生成，**不构成正式法律意见**；正式立案前请咨询执业律师。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册（新账号为普通用户）。管理员可创建、停用、重置密码、删除账号，最后一个管理员受保护。

## 2. 从源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17853/>；服务绑定 `0.0.0.0`，局域网内可用 `http://<本机IP>:17853/` 访问。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\LegalAid.exe`（单文件，内嵌 `App.ico`、CPython、Flask 与整个前端）。
运行期数据生成在 EXE 同级目录：`data/app.db`、`data/logs/app.log`、`data/browser_profile/`。

## 4. 功能

### 咨询工作台

- 自由输入案情，另有 3 个内置案例（欠薪未签合同 / 押金不退 / 耳机假货），可手动指定案由、填写当事人与日期。
- **案由与置信度**：朴素贝叶斯给出三类案由的后验概率（柱状图），环形图显示所选案由的置信度，
  并标注“贝叶斯预测”与“手动覆盖”。
- **识别到的事实**：13 条产生式规则从文本中抽取真实发生过的事（欠薪、未签合同、加班费、社保、辞退、
  押金、涨租、维修、提前退租、假货、拒退、虚假宣传、预付卡跑路）。
- **法条引用**：内置 28 条条文（劳动合同法、劳动法、民法典合同编、三年诉讼时效、消费者权益保护法）。
  每张卡片给出法律名称、条文号、一句话要点、完整要点、BM25 原始分、归一化相关度与“规则命中”标记。
- **维权步骤时间线**：每个案由 4 个阶段（协商 → 投诉/调解 → 仲裁/诉讼 → 执行），
  并给出法定时限（劳动仲裁一年时效、45 日审限、15 日起诉期、网购 7 日无理由退货、民事三年时效等）。
- **证据清单**：可勾选已掌握的材料；因识别到的事实而追加的项目会单独标注；带收集进度条与“复制清单”。
- **风险提示**：案由基础风险 + 事实触发风险（例如三倍赔偿需证明欺诈故意，仅有瑕疵不够）。
- **文书模板**：催告函、投诉书、仲裁/起诉申请书，支持预览、复制、下载 `.txt`，并可一键按当前案情重新生成。
- 报告 JSON 导出、历史记录、双语界面（默认英文）、深/浅主题。

### 管理员控制台

- **法条库管理**：浏览与 BM25 检索全部条文，新增自定义条文，删除自定义条文（内置条文受保护）；
  新增条文立即进入同一检索流水线。
- 用户管理（增删改停用、重置密码）、审计日志（CSV 导出）、数据统计（动作分布图）。

## 5. 用到的 AI 方法（与课程要求的对应关系）

| 方法            | 代码位置                                                             | 输入 → 输出             |
|---------------|------------------------------------------------------------------|---------------------|
| 多项式朴素贝叶斯      | `NB_MODEL`、`classify_case()`                                     | 分词后的案情 → 案由 + 后验概率  |
| 对数得分的 softmax | `classify_case()`                                                | 各类对数得分 → 归一化概率      |
| BM25 检索       | `retrieve_statutes()`（调用 `core.ai_logic.bm25_rank`）              | 案情文本 → 排序后的法条与分数    |
| 规则推理（产生式系统）   | `FACT_RULES`、`detect_facts()`、`build_timeline()`、`build_risks()` | 命中事实 → 法条 + 步骤 + 风险 |
| 关键词抽取         | `extract_keywords()`（`core.ai_logic`）                            | 案情文本 → 主要术语（界面解释用）  |
| 正则信息抽取        | `extract_amount()`                                               | 文本 → 人民币金额          |
| 模板化自然语言生成     | `build_templates()`、`build_summary()`                            | 事实 + 法条 + 表单 → 双语文书 |

全程本地计算：不调用任何大模型 API，无遥测，无外网依赖。

## 6. 目录结构

```
23_legal_aid/
  app.py                  入口 + META + 演示账号
  core/                   共用基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        法条库、事实规则、时间线、模板与路由
  web/                    index.html / app.js / style.css / base.css / ui.js / vue.global.prod.js
  build.ps1               PyInstaller 打包脚本
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                       | 作用                                                             |
|---------------------------------------------|----------------------------------------------------------------|
| `POST /api/engine/analyze`                  | `{text, case_type, claimant, respondent, date}` → 完整报告         |
| `GET /api/engine/statutes`                  | 法条库；`?q=` 走 BM25 检索，`?case=labor                               |rental|consumer` 过滤案由 |
| `POST /api/engine/statutes`                 | （管理员）新增自定义法条                                                   |
| `DELETE /api/engine/statutes/<id>`          | （管理员）删除自定义法条                                                   |
| `GET /api/engine/templates`                 | `?case_type=&text=&amount=&claimant=&respondent=&date=` → 三种文书 |
| `GET /api/engine/history`                   | 当前账号的历史分析                                                      |
| `POST /api/auth/login`、`GET /api/auth/me`   | 登录与会话                                                          |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 用户管理                                                           |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                                          |
| `GET /api/health`                           | 单实例探测的存活检查                                                     |

所有响应统一为 `{"ok": true, "data": ...}`；错误为 `{"ok": false, "error": "..."}` + 4xx 状态码。

## 8. 排错

- **窗口没有弹出**：机器缺少 Edge/Chrome 时会回退到默认浏览器；后端仍在运行，可手动打开
  <http://127.0.0.1:17853/>。
- **端口被占用**：若占用者就是本应用则复用（单实例），否则顺延扫描后续 29 个端口，实际端口写入
  `data/logs/app.log`。
- **案由判断不准**：用“案由”下拉框手动指定；报告会同时显示贝叶斯预测与手动覆盖标记。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（会丢数据）后重启，演示账号会重建；
  建议提前创建第二个管理员账号。

## 9. 语言与数据说明

- 界面文案集中在 `web/app.js` 的 `T = { en: {...}, zh: {...} }`，侧边栏一键切换并记住选择。
- 所有接口同时返回 `*_en` 与 `*_zh` 字段，报告可用任一语言渲染。
- 案情正文以 2 000 字符截断后存入本地 SQLite，用于历史页回看。
