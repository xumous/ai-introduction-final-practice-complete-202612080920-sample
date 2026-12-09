# 无障碍出行导航助手 —— 《人工智能导论》期末实践（项目 14）

一个中英双语、完全离线的无障碍路线规划器：把“无障碍”当作**硬约束**而不是事后补丁——
同一张 12×12 园区地图，会针对轮椅使用者、视障者、老年人重新定价，再用 A\* 搜索，
最后逐条验收约束。

- **后端**：Python 3.11+ / Flask，算法全部用标准库与 `core/` 自研实现（不调用任何地图 API，运行期不联网）。
- **前端**：Vue 3（本地文件，无 CDN）、手写 SVG 地图，默认英文，一键切中文。
- **桌面 + 网页同一个 EXE**：监听 `0.0.0.0:17844` 并打开无边框 Edge/Chrome 应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册（新账号为 `user` 角色）。管理员可创建、停用、重置密码、删除账号，
最后一个启用中的管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 仅网页服务
```

本机访问 <http://127.0.0.1:17844/>，局域网内其它设备访问 `http://<局域网IP>:17844/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\AccessNav.exe`（单文件，内嵌 CPython、Flask、算法模块、Vue 前端与 `App.ico`）。
运行期数据写在 EXE 旁的 `data/`（`app.db`、`logs/app.log`、`browser_profile/`）；
若目录只读会自动改用 `%LOCALAPPDATA%\AI101FinalPractice\ai101_14_access_nav\`。

## 4. 功能说明

### 路线规划

- 12×12 SVG 园区地图：人行道、台阶、电梯、无障碍卫生间、盲道、休息区、建筑与动态障碍。
- 三种出行身份，各自拥有独立的**代价函数**与**约束集**。
- 加权栅格 A\*：启发函数 = 曼哈顿距离 × 全局最小步长代价，保证可采纳，因此首次弹出终点即最优解。
- 逐步导航指令（方向 + 米数 + 路面类型 + 最近地标），支持浏览器 `speechSynthesis` 朗读与全局朗读开关。
- 每种身份的约束验收清单（无台阶、电梯连通、两格内有设施、盲道覆盖率、台阶上限、
  最长无休息点距离），每条都附带数字证据。
- 搜索可视化：访问过的节点会淡色显示，直观看出不同身份搜索范围的差异。
- 障碍闭环：点选格子 → 填写描述 → 朴素贝叶斯分类 → 规则引擎提升严重度 → 立即重新规划。
  “模拟传感器障碍”随机注入传感器事件，“清空障碍”一键恢复初始地图。

### 设施 / 历史 / 设置

- 6 处无障碍设施，含楼层、开放时间与详情弹窗。
- 路线与障碍上报两类历史记录，可逐条删除。
- 修改密码、语言/主题切换、体验反馈、清除本地障碍。

### 管理端

- 用户增删改查、启用/停用、重置密码、最后一个管理员保护。
- 审计日志 + CSV 导出。
- 统计：用户、记录、审计总量、动作分布图、运行时长。

## 5. AI 方法与代码位置（课程要求映射）

| 方法        | 代码位置                                        | 输入 → 输出                    |
|-----------|---------------------------------------------|----------------------------|
| A\* 启发式搜索 | `domain/engine.py` 的 `_astar_weighted()`    | 加权栅格 + 身份 → 最优路径、代价、扩展节点数  |
| 可采纳启发函数设计 | `_astar_weighted()` 内的 `goal_h`             | 曼哈顿距离 × 最小步长代价 → 剩余代价下界    |
| 约束满足（CSP） | `COSTS`（变量域）+ `_constraint_report()`        | 路径 + 身份 → 每条约束是否满足及证据      |
| 朴素贝叶斯文本分类 | `OBSTACLE_CORPUS` + `classify_obstacle()`   | 市民/传感器描述 → 类别、置信度、责任部门     |
| 规则引擎      | `SEVERITY_KEYWORDS` + `classify_obstacle()` | 关键词 + 初始严重度 → 1~5 级严重度与优先级 |
| 基线对照      | `core/ai_logic.py` 的 `astar_grid()`         | 0/1 可通行矩阵 → 普通成年人最短路径长度    |

全部离线计算：不调用大模型、不上报数据、不依赖外网。

## 6. 目录结构

```
14_access_nav/
  app.py                  入口、META（名称/标语/端口/AI 方法）、演示账号
  core/                   共用基础设施（store、server 工厂、launcher、mini_ai、ai_logic）
  domain/engine.py        地图、身份、A*、CSP、朴素贝叶斯与 Flask 蓝图 bp
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               PyInstaller 打包脚本
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                                            | 作用                                                   |
|------------------------------------------------------------------|------------------------------------------------------|
| `POST /api/auth/login`                                           | `{username,password}` → `{token,user}`               |
| `GET /api/engine/map`                                            | 格子、图例、身份、设施、当前障碍                                     |
| `POST /api/engine/route`                                         | `{profile,start,goal}` → 路径、指令、约束、摘要                 |
| `POST /api/engine/obstacle`                                      | `{cell,description,severity,profile}` → 分类结果 + 重规划路线 |
| `POST /api/engine/obstacle/random`                               | `{profile,seed?}` → 随机传感器障碍 + 新路线                    |
| `POST /api/engine/obstacle/clear`                                | 清空全部障碍并恢复默认路线                                        |
| `GET /api/engine/facilities`                                     | 设施列表 + 距入口距离                                         |
| `GET /api/engine/history`                                        | 当前用户的路线与障碍记录                                         |
| `GET /api/engine/summary`                                        | 顶部 KPI 卡数据                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...`                      | 管理员用户管理                                              |
| `GET /api/admin/audit`、`/api/admin/audit.csv`、`/api/admin/stats` | 审计与统计                                                |
| `GET /api/health`                                                | 单实例启动器的存活探测                                          |

统一响应结构 `{"ok": true, "data": ...}`；错误返回 `{"ok": false, "error": "..."}` 并带 4xx 状态码。

## 8. 常见问题

- **没有弹出窗口**：缺少 Edge/Chrome 时会回退到默认浏览器；手动打开 `http://127.0.0.1:17844/` 即可。
- **端口被占用**：若占用者是本应用则直接复用（单实例），否则向后扫描 29 个端口，
  实际端口写在 `data/logs/app.log`。
- **没有声音**：`speechSynthesis` 需要系统安装 `en-US` / `zh-CN` 语音；文字指令仍然可用，
  每条指令都有独立“朗读”按钮。
- **杀毒软件报警**：EXE 未签名但只打包了 Python、Flask 与本项目代码，加入白名单即可。
- **忘记管理员密码**：停止程序后删除 `data/app.db`（会丢数据）再启动可重建演示账号，
  或者提前创建第二个管理员。

## 9. 设计说明

- 障碍保存在进程内存中，方便演示时秒级重置；账号与历史落 SQLite。
- 一格按 6 米计算，界面上的距离都是真实尺度估算，而不是格子计数。
- 每条约束都给出自己的证据（“路线上的台阶格数：0”），界面不会在没有数字支撑时宣称“合规”。
