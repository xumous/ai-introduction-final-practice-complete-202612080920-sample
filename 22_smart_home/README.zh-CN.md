# 智能家居中央控制大脑 — 《人工智能导论》期末实践（项目 22）

一个完全离线的智能家居中控：一句自然语言就是一个可执行计划——朴素贝叶斯识别意图、
正则与词典抽取槽位、有限状态机校验每一次设备状态转移，规则引擎处理时间 / 温度 / 湿度自动化。

- **后端**：Python 3.11+ / Flask + SQLite（标准库），算法全部纯 Python 实现（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）+ 手写 SVG 图表，中英双语。
- **桌面版与网页版同一个 EXE**：EXE 启动后在 `0.0.0.0:17852` 监听，并打开无地址栏应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

管理员可以创建、停用、重置密码、删除账号（最后一个管理员受保护），并可以管理设备目录。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

浏览器打开 <http://127.0.0.1:17852/>；同一局域网可访问。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\SmartHome.exe`（约 12~18 MB）。运行期数据在 EXE 同级目录：
`data/app.db`、`data/logs/app.log`、`data/browser_profile/`。

## 4. 功能

### 中央控制台

- 指令栏 + 8 条快捷短语，例如“我要看电影了”“我有点冷”“把客厅灯调暗”“半小时后关空调”“打开卧室窗帘”。
- 解析卡：意图与置信度、八类意图概率条、四个槽位框（设备 / 动作 / 数值 / 时间）、
  规则层的纠正说明，以及每一次设备状态转移（from → to）。
- 四个一键场景：观影、睡眠、回家、离家，一次推动多台设备。
- 两个房间共 9 台设备（客厅：主灯、空调、窗帘、电视、音箱；卧室：灯、空调、窗帘、加湿器），
  每张卡都有开关、滑杆与 ± 按钮；面板操作与自然语言指令走的是同一套状态机。
- 除即时指令外还有定时任务（“半小时后……”），后端在时间到达后自动执行。
- 模拟传感器（温度 / 湿度 / 时间）驱动规则引擎，每次刷新都会评估一次。

### 自动化

- 内置四条规则：高于 28 度 → 客厅空调 25 度；湿度低于 35% → 加湿器 3 档；
  23:00 之后 → 关闭客厅主灯；07:00 起 → 打开客厅窗帘。
- 规则卡展示 IF/THEN 结构、当前传感器值下的“条件成立 / 不成立”徽章，并支持删除。
- 行内新建规则：触发类型、比较符、阈值、目标设备、动作、动作数值。
- “立即评估”会真的执行所有成立的规则并更新设备状态。

### 能耗统计

- 今日总能耗、电费与电价、分设备占比条与柱状图、24 小时分时曲线、近 7 天柱状图。
  按额定功率 × 固定的小时使用曲线估算，并随设备开关状态变化（界面已标注为演示数据）。

### 历史、设置与管理端

- 每条指令都会记录意图、槽位摘要与设备变化数量，可删除。
- 修改密码、提交反馈、深色/浅色主题、中英文切换。
- 管理端：设备管理（改名称与额定功率，立即影响能耗估算）、用户管理、
  审计日志（CSV 导出）、统计看板。

## 5. AI 方法映射（对应课程要求）

| 方法            | 代码位置                                                                      | 输入 → 输出                      |
|---------------|---------------------------------------------------------------------------|------------------------------|
| 朴素贝叶斯意图识别     | `TRAINING`、`NB_MODEL`、`intent_probs()`、`parse_command()`                  | 一句话 → 八类意图概率分布               |
| 槽位抽取（正则 + 词典） | `extract_slots()`                                                         | 一句话 → 设备 / 数值 / 分钟 / 钟点 / 场景 |
| 规则纠正          | `parse_command()` 中的 `time_slot`、`query_word`、`dimmer_override`、`feeling` | 模型结果 + 槽位 → 最终意图             |
| 有限状态机         | `DEFAULT_STATE`、`transition()`、`describe_state()`                         | (设备, 动作, 数值) → 新状态 或 拒绝原因    |
| 规则引擎          | `SEED_AUTOMATIONS`、`evaluate_rules()`、`_compare()`                        | 传感器 + 规则 → 命中规则与设备变化         |
| 场景编排          | `SCENES`、`apply_scene()`                                                  | 场景 id → 多设备目标状态              |
| 能耗估算          | `HOURLY_PROFILE`、`energy_report()`                                        | 设备状态 → 分时 kWh、占比、一周趋势        |

全部本地计算：不调用大模型 API、不上报数据、不依赖网络。

## 6. 接口一览（节选）

| 方法 & 路径                                                | 说明                                              |
|--------------------------------------------------------|-------------------------------------------------|
| `POST /api/auth/login`                                 | `{username,password}` → `{token,user}`          |
| `GET /api/engine/devices?temperature=&humidity=&time=` | 分房间设备、定时任务、规则评估结果                               |
| `POST /api/engine/command`                             | `{text,temperature,humidity,time}` → 意图、槽位、状态转移 |
| `POST /api/engine/device`                              | `{device_id,action,value}` → 直接驱动状态机            |
| `PATCH /api/engine/devices/<id>`                       | 管理员：改设备名称或功率                                    |
| `POST /api/engine/scene`                               | `{scene}` → 多设备变化                               |
| `GET /api/engine/automations`                          | 规则列表 + 条件预览                                     |
| `POST /api/engine/automations`                         | 新建规则                                            |
| `DELETE /api/engine/automations/<id>`                  | 删除规则                                            |
| `POST /api/engine/automations/evaluate`                | 按给定传感器评估并执行                                     |
| `GET /api/engine/energy`                               | 今日 kWh、电费、分设备、分时、一周                             |
| `GET /api/engine/history`                              | 当前账号的指令历史                                       |
| `GET/POST/PATCH/DELETE /api/admin/users...`            | 管理员用户管理                                         |
| `GET /api/admin/audit`、`/api/admin/stats`              | 审计日志与统计                                         |
| `GET /api/health`                                      | 存活探测（单实例启动器使用）                                  |

## 7. 目录结构

```
22_smart_home/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   公共基础设施
  domain/engine.py        NLU、状态机、场景、规则引擎、能耗、路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               打包脚本
  README.md / README.zh-CN.md
```

## 8. 常见问题

- **没有弹出窗口**：缺少 Edge/Chrome 时会退回默认浏览器；服务仍在运行，
  手动打开 `http://127.0.0.1:17852/`。
- **端口被占用**：启动器会先判断是否本应用（单实例），否则顺延端口，实际端口见 `data/logs/app.log`。
- **某条指令没反应**：看解析卡——槽位框会显示哪一部分没识别出来，把设备名说清楚即可（例如“客厅主灯”）。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（数据会丢失）后重启。

## 9. 关于数据

本项目没有真实硬件：设备状态存在 SQLite 里，传感器数值由界面输入，
能耗是按额定功率与固定使用曲线估算的演示数据。要演示的重点是链路：
一句话 → 槽位 → 状态机 → 规则评估 → 可解释的结果。
