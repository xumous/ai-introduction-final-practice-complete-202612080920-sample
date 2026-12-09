# 代码导师智能体 —— 《人工智能导论》期末实践（项目 01）

一个完全离线的全栈教学智能体：读取学生的代码与报错日志，定位根因，用苏格拉底式提问引导修复，
**绝不直接给出完整答案**。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、纯 Python 实现的 AI 算法（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版同一个 EXE**：启动后监听 `0.0.0.0:17831`，并打开无地址栏的 Edge/Chrome 应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册（角色固定为普通用户）。管理员可创建、停用、重置口令、删除账号，
并且系统保护“最后一个启用中的管理员”。

## 2. 源码运行

```powershell
# 在本目录执行
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页版，不打开窗口
```

本机访问 <http://127.0.0.1:17831/>；局域网设备访问 `http://<本机IP>:17831/`。
服务始终绑定 `0.0.0.0`，无需额外参数。

## 3. 构建单文件 EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\CodeTutor.exe`（约 12–18 MB）。它内嵌 CPython、Flask、AI 模块、Vue 前端与 `App.ico`，
在“什么都没有”的 Windows 10/11 上双击即可运行，无需安装 Python、Node 或 VC++ 运行库。
首次运行会在 EXE 旁创建：

```
data/
  app.db            SQLite 数据库（用户、会话、审计、业务记录）
  logs/app.log      轮转日志
  browser_profile/  桌面窗口专用的 Edge 配置目录
```

若 EXE 所在目录只读（例如 `Program Files`），数据会自动迁移到
`%LOCALAPPDATA%\AI101FinalPractice\ai101_01_code_tutor\`。

## 4. 功能清单

### 学生端

- 粘贴代码与 traceback，或载入 5 个内置案例（NameError、IndexError、差一错误、除零、嵌套循环超时）。
- 诊断卡片（严重度、知识点、证据）+ 代码质量分数环 + 逻辑回归失败风险估计。
- 三层提示逐级解锁：观察 → 概念 → 具体行。
- 代码度量（行数、圈复杂度、循环嵌套、注释比例、最长函数）、建议测试用例、JSON 报告导出。
- 知识点地图与掌握度、自适应选择/填空/编程练习、逐题解析。
- 中英双语（默认英文）、深浅主题、修改密码、体验反馈。

### 管理员端

- 用户增删改查、角色控制、停用、重置口令、最后管理员保护。
- 审计日志（登录/登出、分析、管理操作），支持 CSV 导出。
- 数据统计：用户数、记录数、审计总数、动作分布图、运行时长。

## 5. AI 方法映射（对应课程要求）

| 方法           | 使用位置                                                                      |
|--------------|---------------------------------------------------------------------------|
| 谓词逻辑 / 产生式规则 | `domain/engine.py` 中的 `DIAGNOSIS_RULES`：`IF 异常类型+消息 AND 代码特征 THEN 知识点+建议` |
| 专家系统         | 12 个知识点的规则库与分层提示                                                          |
| 抽象语法树静态分析    | `ast.parse` → 函数、变量、分支、循环深度、McCabe 复杂度                                    |
| 朴素贝叶斯        | 对错误日志分类：语法 / 运行时 / 逻辑 / 环境                                                |
| 逻辑回归         | 5 个代码度量特征预测“仍然失败”的概率                                                      |
| 知识追踪         | 指数滑动平均更新每个知识点的掌握度                                                         |
| 启发式规划        | 提示阶梯、最弱知识点优先推荐                                                            |
| 自然语言处理       | 分词、意图识别、双语模板生成                                                            |

全部计算都在本机完成：不调用任何大模型 API，不上传数据，不依赖网络。

## 6. 目录结构

```
01_code_tutor/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   共用基础设施
    store.py              SQLite：用户/会话/审计/记录/配置
    server.py             Flask 工厂：鉴权、管理 API、静态托管
    launcher.py           单实例、后台线程服务器、Edge 应用窗口
    mini_ai.py            机器学习/深度学习算法（回归、树、SVM、GMM、MLP、CNN、注意力）
    ai_logic.py           搜索、博弈、逻辑、知识图谱、因果、TF-IDF、强化学习
  domain/engine.py        代码导师业务逻辑与路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1 / app.spec    打包脚本
  README.md / README.zh-CN.md
```

## 7. 主要接口

| 方法与路径                                            | 用途                                        |
|--------------------------------------------------|-------------------------------------------|
| `POST /api/auth/login`                           | `{username,password}` → `{token,user}`    |
| `GET /api/auth/me`                               | 当前用户与最近记录                                 |
| `POST /api/engine/analyze`                       | `{code,error_log,language}` → 完整诊断报告      |
| `POST /api/engine/chat`                          | `{message,code,error_log,lang}` → 苏格拉底式回复 |
| `GET /api/engine/concepts`                       | 知识点与掌握度                                   |
| `GET /api/engine/exercises?concept=&difficulty=` | 生成练习题                                     |
| `POST /api/engine/exercises/check`               | 判题并更新掌握度                                  |
| `GET/POST/PATCH/DELETE /api/admin/users...`      | 管理员用户管理                                   |
| `GET /api/admin/audit`、`/api/admin/stats`        | 审计与统计                                     |
| `GET /api/health`                                | 启动器用于单实例探测的存活检查                           |

## 8. 常见问题

- **没有弹出窗口**：系统缺少 Edge/Chrome 时会退回默认浏览器；后端仍在运行，可手动打开
  `http://127.0.0.1:17831/`。
- **端口被占用**：如果占用者是本应用则直接复用（单实例）；否则自动顺延 29 个端口，
  实际端口写入 `data/logs/app.log`。
- **杀毒软件拦截 PyInstaller 程序**：加入信任即可；EXE 未签名，但只包含 Python 运行时与项目代码。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（会丢数据）后重启即可重建演示账号，
  建议提前创建第二个管理员。

## 9. 学术诚信说明

导师会“拒绝直接给答案”，这是题目要求（“定位问题并给出修改建议，而不是直接给出答案”）的实现：
`tutor_reply()` 中识别 `answer` 意图并返回引导式回复，而不是完整代码。
