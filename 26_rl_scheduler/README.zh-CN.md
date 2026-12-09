# 基于强化学习的资源调度模拟器 —— 《人工智能导论》期末实践（项目 26）

一个完全离线的模拟器：快递员在 10×10 的网格城市里用 **表格型 Q-Learning** 自己学会派件路线，
线性回归负责给动态拥堵定价，Dijkstra 提供精确最优解作为基线。

- **后端**：Python 3.11+ / Flask、SQLite（标准库）、手写强化学习与图搜索（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）、手写 SVG 图表、中英双语。
- **桌面版 + 网页版共用一个 EXE**：打包后的 EXE 在 `0.0.0.0:17856` 启动 HTTP 服务，并打开一个
  无地址栏的 Edge/Chrome 应用窗口。**关闭窗口不会停止后端**。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可以直接注册，新账号角色为 `user`。管理员可以新建、停用、重置口令、删除账号
（最后一个启用的管理员受保护）。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

本机访问 <http://127.0.0.1:17856/>，局域网其它设备访问 `http://<本机IP>:17856/`。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\RLScheduler.exe`。运行期数据（`data/app.db`、`data/logs/app.log`）写在 EXE 同级目录；
若目录只读，则自动落到 `%LOCALAPPDATA%\AI101FinalPractice\ai101_26_rl_scheduler\`。

## 4. 功能

### 模拟器（主面板）

- 超参数：**训练回合 50–800、学习率 α、折扣 γ、探索率 ε、时刻 0–23**，前端校验 + 后端再次裁剪。
- 10×10 城市网格：建筑、五个配送站点、代价热力（紫色越深越拥堵）、起终点标记、快递员圆点动画。
- 学习曲线（每回合回报 + 滑动平均），用内联 SVG 绘制，无第三方图表库。
- 指标卡：成功率、贪心路径步数、路径代价、Dijkstra 代价、与最优差距、已学到的状态动作对。
- 路线回放：按 320ms 一帧播放学到的策略轨迹。
- **突发路况注入**：点击格子标记“突发拥堵”或“道路封闭”，点击“注入并重新规划”，
  智能体在新环境下重新训练，界面展示绕行路线、新代价与额外代价。

### 策略与拥堵

- 策略热力图：颜色深浅 = 归一化状态价值，箭头 = 贪心动作，数字 = 最大 Q 值。
- 拥堵模型卡：R²、样本数、回归系数（早高峰、晚高峰、中心度、截距），说明“代价是怎么算出来的”。
- 24 小时平均拥堵柱状图，直观看到早晚高峰。

### 算法对比

- 同一时刻、同一地图下，Q-Learning 与 Dijkstra 的代价、步数、更新的状态动作对数、
  确定最短路的节点数，以及谁更便宜。

### 历史、设置与管理端

- 当前账号的训练记录与配送回放记录，支持删除。
- 修改密码、语言（默认英文，可切中文）、深浅色主题、体验反馈。
- 管理员：用户增删改查、审计日志 + CSV 导出、统计仪表盘。

## 5. AI 方法映射（课程要求）

| 方法                   | 代码位置                                         | 输入 → 输出                    |
|----------------------|----------------------------------------------|----------------------------|
| 表格型 Q-Learning（时序差分） | `domain/engine.py :: train_q_learning`       | 回合数、α、γ、ε → Q 表、回报曲线、成功率   |
| ε-贪婪 + 线性衰减          | `train_q_learning` / `_greedy_action`        | 回合序号 → 当前探索概率              |
| 贪心策略回放               | `rollout`、`policy_snapshot`                  | Q 表 → 路径、代价、价值矩阵与箭头矩阵      |
| Dijkstra 最短路         | `dijkstra_plan`（复用 `core.ai_logic.dijkstra`） | 带权网格图 → 最优路径、代价、访问节点数      |
| 线性回归拥堵模型             | `_fit_congestion_model`、`congestion_factor`  | `[早高峰, 晚高峰, 中心度]` → 拥堵倍率   |
| 动态重规划                | `/api/engine/simulate`                       | 注入封路 / 拥堵格子 → 重新训练的路线与额外代价 |

全部在本机完成：不调用任何大模型 API，不上报数据，不依赖网络。

## 6. 目录结构

```
26_rl_scheduler/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   共用基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        Q-Learning、Dijkstra、拥堵回归、Flask 路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               PyInstaller 单文件打包
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                       | 用途                                                             |
|---------------------------------------------|----------------------------------------------------------------|
| `POST /api/engine/train`                    | `{episodes,alpha,gamma,epsilon,hour,injections}` → 曲线、策略、路径、基线 |
| `POST /api/engine/simulate`                 | 同样的请求体 → 逐帧回放 + 突发事件后的重规划                                      |
| `GET /api/engine/compare`                   | `?hour=&episodes=` → Q-Learning 与 Dijkstra 指标对比                |
| `GET /api/engine/congestion`                | 24 小时拥堵曲线 + 回归系数                                               |
| `GET /api/engine/history`                   | 当前用户的训练 / 回放记录                                                 |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                         |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                                        |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                                          |
| `GET /api/health`                           | 单实例启动器使用的健康检查                                                  |

示例：

```powershell
$body = '{"episodes":300,"alpha":0.15,"gamma":0.92,"epsilon":0.15,"hour":8}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17856/api/engine/train -ContentType application/json -Body $body
```

## 8. 排错

- **没有弹出窗口**：系统缺少 Edge/Chrome 时会退化为默认浏览器；服务仍在运行，手动打开
  `http://127.0.0.1:17856/` 即可。
- **端口被占用**：若占用者是本应用会直接复用（单实例）；否则自动向后扫描 29 个端口，
  实际端口写入 `data/logs/app.log`。
- **训练感觉慢**：10×10 网格上 800 回合也远小于 1 秒；若浏览器渲染卡顿，把回合数降到 200。
- **杀毒软件拦截 PyInstaller EXE**：加入白名单即可，二进制内只有 Python 运行时和本项目代码。
- **忘记管理员密码**：停止程序、删除 `data/app.db`（数据会丢失）后重启，演示账号会重新创建。

## 9. 学术诚信说明

拥堵数据是**确定性合成**的（固定种子），保证离线可复现；但强化学习、图搜索与回归都是真实实现，
不是写死的动画：界面上每条曲线、每条路径、每个系数都是请求时现场计算出来的。
