# 金融欺诈检测与预警智能体 —— 《人工智能导论》期末实践（项目 16）

一个离线、中英双语的风控监控台：120 笔固定种子合成交易，由“透明逻辑回归 + Z-Score 检验 +
6 条业务硬规则”打分，高风险交易自动进入调查队列，并能一键生成中英双语调查报告。

- **后端**：Python 3.11+ / Flask，机器学习全部用 `core/mini_ai.py`、`core/ai_logic.py` 实现（不依赖 scikit-learn，运行期不联网）。
- **前端**：Vue 3（本地文件）、手写 SVG 图表，默认英文，可切中文。
- **桌面 + 网页同一个 EXE**：监听 `0.0.0.0:17846` 并打开无边框 Edge/Chrome 窗口；关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册；管理员可创建、停用、重置密码、删除账号，最后一个管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 仅网页服务
```

浏览器打开 <http://127.0.0.1:17846/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物 `dist\FraudDetection.exe`。运行期数据（`data/app.db`、日志、浏览器配置）写在 EXE 旁；
目录只读时改用 `%LOCALAPPDATA%\AI101FinalPractice\ai101_16_fraud_detection\`。

## 4. 功能说明

### 预警队列（首页）

- KPI 卡：交易总数、高风险笔数、交易总额、平均风险、待处理预警、Z 分数异常笔数。
- 风险 ≥ 0.60 的交易进入优先级队列，状态可流转 `待处理 → 调查中 → 已结案`（持久化在 KV 表），
  并支持填写调查备注。
- 金额-时段散点图，按风险等级着色，夜间大额簇一眼可见。

### 交易流水

- 120 笔完整流水，含风险分、等级、Z 分数、命中规则数与所属簇。
- 筛选：关键词（交易号/类别）、风险等级、商户类别，回车即可查询。
- 详情弹窗：模型概率、规则得分、Z 分数、**特征贡献**（权重 × 取值，红色推高风险、绿色降低风险）、
  每条命中规则及数字证据、该笔交易所属的行为分群。

### 调查报告

- “生成报告”输出双语报告（结论 → 证据 → 客群 → 处置建议 → 数据说明），可复制或下载为
  `fraud-report-<交易号>.txt`。

### 数据洞察

- 逻辑回归权重、偏置、准确率/精确率/召回率/F1、混淆矩阵热力图。
- 风险分布、商户类别交易量、K-Means 分群画像（规模、平均金额、夜间占比、欺诈占比）、
  轮廓系数、预警状态分布。

### 历史 / 设置 / 管理端

- 检测记录与报告历史，可逐条删除。
- 修改密码、语言/主题切换、体验反馈。
- 管理端：用户增删改查、审计日志 + CSV 导出、系统统计。

## 5. AI 方法与代码位置（课程要求映射）

| 方法           | 代码位置                                                    | 输入 → 输出                            |
|--------------|---------------------------------------------------------|------------------------------------|
| 逻辑回归         | `domain/engine.py` 的 `MODEL`（`logistic_regression_fit`） | 7 维特征 → 欺诈概率，权重在界面可视化              |
| 特征工程         | `FEATURES` 列表（含 `fn` 取值函数）                              | 原始交易 → 金额、深夜、异地、新设备、失败次数、类别风险、时段偏离 |
| Z-Score 异常检测 | `AMOUNT_Z`、`core/ai_logic.zscore_anomalies()`           | 金额序列 → 每笔 z 分数与异常集合                |
| 规则引擎         | `RULES` + `_rules_for()`                                | 交易 → 命中规则、权重与双语证据                  |
| K-Means 聚类   | `CLUSTER_MODEL`（`kmeans_fit`，k=4）+ `_cluster_profile()` | 4 维行为向量 → 簇编号、中心画像、轮廓系数            |
| 模型评估         | `accuracy`、`precision_recall_f1`、`confusion_matrix`     | 预测 vs 标签 → 指标与混淆矩阵                 |
| 可解释性         | `DETECTIONS[i]["contributions"]`                        | 权重 × 取值分解 → 每个特征的贡献条               |

数据由 `random.Random(42)` 确定性合成，并且**故意重叠**：6 笔“看起来可疑的正常交易”
（出差、大件、刚换手机）和 2 笔“伪装正常的欺诈”。因此指标是可信的（准确率约 0.98、召回率 0.80），
而不是一眼假的 100%。

## 6. 目录结构

```
16_fraud_detection/
  app.py                  入口、META、演示账号
  core/                   共用基础设施（store、server 工厂、launcher、mini_ai、ai_logic）
  domain/engine.py        数据合成、模型训练、规则、聚类、报告与 Flask 蓝图 bp
  web/app.js              Vue 3 单页界面
  web/style.css           监控台 / 贡献条 / 报告样式
  build.ps1               PyInstaller 打包脚本
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                                            | 作用                                     |
|------------------------------------------------------------------|----------------------------------------|
| `POST /api/auth/login`                                           | `{username,password}` → `{token,user}` |
| `GET /api/engine/transactions?q=&level=&category=&limit=`        | 带风险标注的交易流水                             |
| `GET /api/engine/alerts`                                         | 预警队列与状态计数                              |
| `PATCH /api/engine/alerts/<id>`                                  | `{status,note}` → 更新预警                 |
| `POST /api/engine/detect`                                        | `{transaction_id}` → 完整检测、特征贡献、分群、预警   |
| `POST /api/engine/report`                                        | `{transaction_id}` → 双语调查报告            |
| `GET /api/engine/stats`                                          | KPI、模型指标、权重、散点、风险分布、分群、类别              |
| `GET /api/engine/history`                                        | 当前用户的检测与报告记录                           |
| `GET/POST/PATCH/DELETE /api/admin/users...`                      | 管理员用户管理                                |
| `GET /api/admin/audit`、`/api/admin/audit.csv`、`/api/admin/stats` | 审计与统计                                  |
| `GET /api/health`                                                | 单实例启动器的存活探测                            |

## 8. 常见问题

- **端口被占用**：若占用者是本应用则复用（单实例），否则向后扫描 29 个端口，实际端口写在
  `data/logs/app.log`。
- **没有弹窗**：缺少 Edge/Chrome 时回退默认浏览器，服务仍在 17846 端口运行。
- **预警状态被重置**：状态按安装实例持久化在 `data/app.db` 的 KV 表中；删除数据库会恢复初始队列。
- **杀毒软件报警**：EXE 未签名，但只打包了 Python、Flask 与本项目，加入白名单即可。
- **数字与文档不一致**：所有数据由种子决定，若修改 `_synthesize_transactions()` 请重新查看
  `GET /api/engine/stats` 的指标。

## 9. 设计说明

- 风险分 = `0.5 × 模型 + 0.2 × 归一化|z| + 0.3 × 规则分`。三个弱信号一致时才更可信，
  单一强信号容易被绕过；融合权重在界面上公开，便于审计。
- Z 分量用 `(|z| − 1) / 2.5`，只让真正偏离均值的金额产生贡献，避免大额直接拉满分数。
- 报告会如实写明模型自身的局限（召回率 0.80），而不是宣称“零漏报”。
