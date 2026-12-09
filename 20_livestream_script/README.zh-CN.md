# 农村电商直播脚本生成器 — 《人工智能导论》期末实践（项目 20）

一个完全离线的农村电商直播工作台：填一份产品表单，立刻得到六段可以直接念出口的直播话术；
再进入直播模拟器，逐条分析观众评论的情感，并用 ε-贪婪多臂老虎机决定“这一条评论该用哪种话术策略回复”。

- **后端**：Python 3.11+ / Flask + SQLite（标准库），算法全部用纯 Python 实现（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）+ 手写 SVG 图表，中英双语。
- **桌面版与网页版同一个 EXE**：EXE 启动后在 `0.0.0.0:17850` 监听，并打开一个无地址栏的 Edge/Chrome 应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可以自助注册（新账号为普通用户）。管理员可以创建、停用、重置密码、删除账号，
最后一个管理员受保护（不能停用或删除）。

## 2. 源码运行

```powershell
# 在本目录下
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

浏览器打开 <http://127.0.0.1:17850/>；同一局域网的手机可访问 `http://<电脑IP>:17850/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\LivestreamScript.exe`（约 12~18 MB），内嵌 Python 运行时、Flask、算法模块、前端与图标，
在干净的 Windows 10/11 上双击即可运行。运行期数据写在 EXE 同级目录：

```
data/
  app.db            用户、会话、审计、业务记录、键值配置
  logs/app.log      运行日志
  browser_profile/  桌面窗口专用的 Edge 配置目录
```

若 EXE 所在目录不可写（例如 `Program Files`），数据会自动改写到
`%LOCALAPPDATA%\AI101FinalPractice\ai101_20_livestream_script\`。

## 4. 功能

### 脚本工作台

- 内置 12 个农产品（赣南脐橙、五常大米、洛川苹果、云南小粒咖啡、秦岭土蜂蜜、恩施玉露茶、
  赣南蜜薯、会理石榴、东北黑木耳、海南金钻凤梨、宁夏枸杞、云南紫皮大蒜），点一下自动填表。
- 产品表单：名称、产地、规格、价格、卖点（中英各一组）、受众、风格（亲切家常 / 专业理性 / 活泼热闹），
  每一栏都有前端校验（必填、价格格式、卖点数量）。
- 六段脚本：开场钩子、痛点共鸣、卖点证明、限时优惠、答疑、催单 CTA；每段 3 条可念的句式，
  其中一条按风格高亮为“主推句式”，并给出预计口播秒数与主持提示。
- 每条句子可在线编辑（中英各自独立），支持一键复制、导出 Markdown / 纯文本 / JSON，
  并统计全篇口播时长与英文词数。
- 关键词标签：从产品名、卖点、受众中抽取高频词，提示主播临场发挥。

### 直播模拟

- 确定性评论流：5 种情绪（好评、价格异议、咨询、质疑、围观），每种内置 4 条中英双语评论。
- 每条评论都做情感分析：极性、情感分、置信度、命中词证据，以及用于选策略的细粒度情绪。
- 推荐回复给出策略名、探索/利用模式、期望收益和 3 条备选；点“采纳”即记一次老虎机拉取。
- 手臂进度条 + 柱状图；“自动跑 20 轮”可以一次演示完整排练过程并更新学习器。

### 策略实验室

- 四条手臂：情感共鸣、稀缺促销、权威背书、互动提问。
- 每条手臂的平均收益、拉取次数、学习曲线（每次拉取的收益）、ε 值、当前最优手臂，
  以及情感分析器的“情绪判断一致率”。
- 策略 × 情绪 适配矩阵（环境真值），让老虎机的偏好可解释。
- 一键重置学习状态，方便课堂重复演示。

### 历史、设置与管理端

- 每次生成的脚本按账号保存在本地数据库（产品、风格、段落数、口播时长、关键词），可导出或删除。
- 修改密码、提交反馈、深色/浅色主题、中英文一键切换。
- 管理端：用户增删改查、审计日志（支持 CSV 导出）、数据统计看板（动作分布图）。

## 5. AI 方法映射（对应课程要求）

| 方法        | 代码位置                                                                    | 输入 → 输出                         |
|-----------|-------------------------------------------------------------------------|---------------------------------|
| 模板 NLG    | `domain/engine.py` 的 `PATTERNS`、`SEGMENTS`、`build_script()`             | 产品槽位 → 6 段 × 3 条双语话术 + 口播时长     |
| 词典法情感分析   | `ECOM_POSITIVE/NEGATIVE`、`analyze_comment()`                            | 一条评论 → 情感分、极性、命中词、置信度           |
| 规则情绪标注    | `analyze_comment()` 中的 `PRICE_HINTS` / `DOUBT_HINTS` / `QUESTION_HINTS` | 评论文本 → 价格异议 / 质疑 / 咨询 / 好评 / 围观 |
| ε-贪婪多臂老虎机 | `select_strategy()`、`apply_reward()`、`FIT` 矩阵                           | 情绪 + 手臂统计 → 策略选择、收益、更新后的均值      |
| 关键词提取     | `core/ai_logic.py` 的 `extract_keywords()`                               | 产品文本 → 带权重关键词列表                 |
| 确定性仿真     | `generate_comment()`、`reward_for()`（固定 `random.Random(seed)`）           | 种子 + 步骤 → 可复现的评论与收益             |

全部本地计算：不调用任何大模型 API，不上报任何数据，不依赖网络。

## 6. 接口一览（节选）

| 方法 & 路径                                     | 说明                                                   |
|---------------------------------------------|------------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`               |
| `GET /api/engine/products`                  | 12 个内置农产品 + 3 种直播风格                                  |
| `POST /api/engine/generate`                 | `{product{...}}` → 六段脚本、关键词、时长                       |
| `POST /api/engine/live/comment`             | `{product,step,session,emotion?}` → 评论 + 情感分析 + 推荐回复 |
| `POST /api/engine/live/reply`               | `{strategy,emotion,step,session}` → 收益 + 更新后的手臂统计    |
| `POST /api/engine/live/auto`                | `{product,rounds,session}` → 20 步排练轨迹                |
| `GET /api/engine/strategies`                | 手臂均值、拉取次数、学习曲线、适配矩阵                                  |
| `POST /api/engine/strategies/reset`         | 清空当前账号的学习状态                                          |
| `GET /api/engine/history`                   | 当前账号的脚本历史                                            |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                              |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计日志与统计                                              |
| `GET /api/health`                           | 存活探测（单实例启动器使用）                                       |

## 7. 目录结构

```
20_livestream_script/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   公共基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        脚本生成 + 情感分析 + 老虎机 + 路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               打包脚本（单文件、带图标、内嵌前端）
  README.md / README.zh-CN.md
```

## 8. 常见问题

- **窗口没有弹出来**：系统缺少 Edge/Chrome，程序会退回默认浏览器；服务仍在运行，
  手动打开 `http://127.0.0.1:17850/` 即可。
- **端口被占用**：启动器会先判断端口上是否就是本应用（单实例），否则顺延寻找下一个端口，
  实际端口写在 `data/logs/app.log`。
- **杀毒软件拦截 PyInstaller 生成的 EXE**：加入信任列表即可；程序未签名，但只包含 Python 运行时与本项目代码。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（数据会丢失）后重启，演示账号会重新创建。

## 9. 关于数据

批次号、库存倒计时、收益值都是**固定种子生成的模拟演示数据**，不代表真实销售数字。
这个项目要演示的是完整链路：表单 → 生成话术 → 模拟观众 → 老虎机更新。
