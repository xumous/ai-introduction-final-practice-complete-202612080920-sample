# 智慧社区养老陪伴机器人 — 《人工智能导论》期末实践（项目 21）

一个完全离线的社区养老陪伴系统：老人友好的大字号界面、到点弹窗并语音播报的用药提醒、
听得懂方言并能判断意图的聊天、一按即达的紧急呼救、带趋势图的健康打卡，以及只读的家属视图。

- **后端**：Python 3.11+ / Flask + SQLite（标准库），算法全部纯 Python 实现（不依赖 scikit-learn，不联网）。
- **前端**：Vue 3（本地 `vue.global.prod.js`）+ 手写 SVG 图表，中英双语；
  大字号、高对比、最小可点区域 48px、离线语音合成（`speechSynthesis`）。
- **桌面版与网页版同一个 EXE**：EXE 启动后在 `0.0.0.0:17851` 监听，并打开无地址栏应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可自助注册（普通用户）。管理员可以创建、停用、重置密码、删除账号；最后一个管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页服务
```

浏览器打开 <http://127.0.0.1:17851/>；同一局域网的平板也可以访问。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物：`dist\ElderCare.exe`（约 12~18 MB）。运行期数据在 EXE 同级目录：
`data/app.db`、`data/logs/app.log`、`data/browser_profile/`。

## 4. 功能

### 首页

- 超大时钟与日期、按时段变化的问候语（“早上好，张桂芳”）、年龄、房号与慢病标签。
- 四个大号快捷方块：该吃药了 / 想说话 / 健康打卡 / 紧急呼救。
- 今天的用药时间轴（可标记已服用）、下一次提醒时刻、红色呼救面板。

### 用药提醒

- 完整增删改查（药品名、剂量、时间、频次、备注），校验 `HH:MM` 时间格式、每天最多 4 次。
- 频次：每天一次 / 每天两次 / 每天三次 / 隔天一次。
- 后端计算“下一次该吃药”的时刻；前端每 15 秒轮询，到点弹出全屏提醒并语音播报（离线合成）。

### 聊天

- 先做方言归一化：吴语（侬好/困觉/晓得）、川渝（啥子/莫得/巴适）、粤语（唔该/冇/点解）、
  北方口语（俺/咋/唠嗑）→ 普通话，命中的方言词会显示在气泡下方。
- 朴素贝叶斯意图分类：问候 / 用药 / 身体不适 / 求助 / 闲聊 / 紧急六类，界面上画出六类概率条。
- 模型之上再叠一层安全规则：出现摔倒、胸痛、喘不上气、救护车等词时直接判为紧急；
  出现用药词汇但模型判成闲聊时自动纠正为“用药”。
- 回复温和简短并自动朗读；情感分析为负面时，先加一句安抚再说建议。
  快捷说法里特意放了一句方言，方便课堂演示。

### 紧急呼救（SOS）

- 大红按钮 → 二次确认 → 后端记录 → 紧急信息卡（联系人、登记住址、现在该做什么、急救电话），
  并显示历史呼救记录。

### 健康打卡

- 血压（高压/低压）、睡眠小时、心情、备注，全部有范围校验。
- 规则分级（血压分级、睡眠分级）+ 3~4 条中英双语建议。
- 收缩压与睡眠两张趋势图、平均值统计、最近记录表。

### 家属视图与管理端

- 家属视图：居民卡、联系人、最近 7 次打卡、最近聊天、呼救记录。
- 管理端：居民档案增删改查（至少保留一位）、用户管理、审计日志（CSV 导出）、统计看板。

## 5. AI 方法映射（对应课程要求）

| 方法         | 代码位置                                                         | 输入 → 输出             |
|------------|--------------------------------------------------------------|---------------------|
| 方言关键词映射    | `DIALECT_MAP`、`normalize_dialect()`                          | 方言句子 → 普通话 + 命中词列表  |
| 朴素贝叶斯分类    | `TRAINING`、`NB_MODEL`、`intent_scores()`、`classify_intent()`  | 一句话 → 六类意图概率分布      |
| 规则引擎（安全优先） | `classify_intent()` 中的 `EMERGENCY_WORDS` / `MED_WORDS`       | 一句话 → 强制意图 + 命中规则   |
| 定时调度       | `_next_due()`、`next_reminder_time()`、`due_medication_text()` | 用药计划 → 下一次提醒时刻与待吃清单 |
| 词典法情感分析    | `build_chat_reply()` 调用 `sentiment_analyze()`                | 一句话 → 情感分，用于调整语气    |
| 规则化健康分级    | `bp_category()`、`sleep_category()`、`checkin_advice()`        | 血压/睡眠 → 分级 + 建议     |

全部本地计算：不调用大模型 API、不上报数据、不依赖网络；所有健康表述都标注“仅供参考，不构成医疗建议”。

## 6. 接口一览（节选）

| 方法 & 路径                                          | 说明                                                      |
|--------------------------------------------------|---------------------------------------------------------|
| `POST /api/auth/login`                           | `{username,password}` → `{token,user}`                  |
| `GET /api/engine/profile`                        | 居民档案、用药、今日待办、最近打卡、呼救记录                                  |
| `POST /api/engine/chat`                          | `{message}` → 归一化文本、方言命中、意图与概率、回复                       |
| `GET /api/engine/meds`                           | 用药列表 + 今日待办 + 下一次提醒                                     |
| `POST /api/engine/meds`                          | `{name,dose,times[],frequency,note}` → 新建提醒             |
| `PATCH /api/engine/meds/<id>`                    | 修改一条提醒                                                  |
| `DELETE /api/engine/meds/<id>`                   | 删除一条提醒                                                  |
| `POST /api/engine/sos`                           | `{reason}` → 紧急信息卡（联系人、定位、步骤）                           |
| `POST /api/engine/checkin`                       | `{systolic,diastolic,sleep_hours,mood,note}` → 分级、建议、趋势 |
| `GET /api/engine/checkin`                        | 记录、趋势序列、平均值                                             |
| `GET /api/engine/family`                         | 家属视图数据                                                  |
| `GET/POST/PATCH/DELETE /api/engine/residents...` | 管理员居民管理                                                 |
| `GET/POST/PATCH/DELETE /api/admin/users...`      | 管理员用户管理                                                 |
| `GET /api/admin/audit`、`/api/admin/stats`        | 审计日志与统计                                                 |
| `GET /api/health`                                | 存活探测（单实例启动器使用）                                          |

## 7. 目录结构

```
21_elder_care/
  app.py                  启动入口 + 元信息 + 演示账号
  core/                   公共基础设施
  domain/engine.py        方言映射、意图模型、规则、调度、路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1               打包脚本
  README.md / README.zh-CN.md
```

## 8. 常见问题

- **没有弹出窗口**：缺少 Edge/Chrome 时会退回默认浏览器；服务仍在运行，
  手动打开 `http://127.0.0.1:17851/`。
- **没有声音**：浏览器要求先有一次用户点击才允许语音；先随便点一下页面按钮即可。
- **端口被占用**：启动器会先判断是否本应用（单实例），否则顺延端口，实际端口见 `data/logs/app.log`。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（数据会丢失）后重启。

## 9. 关于数据

内置的六位居民、联系人电话、用药时间、呼救升级流程都是**模拟演示数据**。
系统不会真的拨打电话，“通知家属”演示的是业务流程。
