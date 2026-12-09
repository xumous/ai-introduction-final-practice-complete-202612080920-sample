# 智能投顾理财助手 —— 《人工智能导论》期末实践（项目 17）

一个完全离线的智能投顾演示：8 题风险测评 → Markowitz 均值-方差组合 → 有效前沿 → 10 年定投投影。
所有数字都在本机计算，不联网、不调用任何外部行情或大模型接口。

- **后端**：Python 3.11+ / Flask，SQLite（标准库），纯 Python 数值算法。
- **前端**：Vue 3（本地 `vue.global.prod.js`），手写 SVG 图表，中英双语。
- **桌面版 + 网页版共用一个 EXE**：监听 `0.0.0.0:17847`，同时打开无地址栏的 Edge 应用窗口；
  关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页可自助注册，新账号默认为普通用户。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17847/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物为 `dist\RoboAdvisor.exe`（单文件、带图标、内嵌前端）。运行期数据写在 EXE 旁的 `data/`；
若目录只读则自动改用 `%LOCALAPPDATA%\AI101FinalPractice\ai101_17_robo_advisor\`。

## 4. 功能

### 风险测评

- 8 道双语题目：年龄、投资期限、经验、最大可承受亏损、目标、收入稳定性、下跌 15% 时的反应、流动性需求。
- 每个选项带 1~4 的风险权重，原始总分（8~32）线性映射为 0~100 的风险分数。
- 分数 → 保守 / 平衡 / 激进画像 → 风险厌恶系数 λ（9.0 → 1.5）与风险预算。

### 组合构建

- 5 类资产：货币基金、债券、沪深300、海外股票、黄金，各自带预期收益、波动率与固定相关系数矩阵。
- 带约束的均值-方差优化 `max μᵀw − λ/2·wᵀΣw`（约束 `Σw = 1`、`w ≥ 0`），
  用投影梯度上升求解（有约束时没有闭式解）。
- 组合预期收益、年化波动、夏普比率、一年 95% VaR。
- 每个资产的权重、每月投入金额与双语配置理由。
- 扫描 λ ∈ [0.4, 20] 画出有效前沿，并高亮当前方案。
- 对 5×5 协方差矩阵做 Jacobi 特征分解（PCA），展示解释方差与前两个主成分载荷。
- 10 年定投投影：逐月复利 + 定投，再用最小二乘拟合趋势线，给出斜率与 R²。
- 内置 8 条宏观资讯，用词典情感分析（含否定词与程度副词）微调各资产预期收益，幅度上限 ±1.2 个百分点。
- 明确免责声明：仅供课程模拟，不构成投资建议。

### 账号功能

- 每次优化的方案按账号保存，可删除、可导出 JSON。
- 修改密码、深浅色主题、中英文切换、体验反馈。
- 管理端：用户增删改查、停用、重置密码、审计日志（CSV 导出）、数据统计。

## 5. AI 方法映射（课程要求）

| 方法                     | 代码位置                                                              | 输入 → 输出                          |
|------------------------|-------------------------------------------------------------------|----------------------------------|
| 带约束的 Markowitz 均值-方差优化 | `domain/engine.py` → `solve_mean_variance()`、`optimize_weights()` | μ 向量、Σ 矩阵、λ → 5 个权重、收益、波动、夏普、VaR |
| 有效前沿（扫描 λ）             | `efficient_frontier()`                                            | λ 网格 → 32 个风险/收益散点               |
| 协方差矩阵 PCA              | `pca_factors()`（调用 `core.mini_ai.jacobi_eigen`）                   | 5×5 协方差 → 解释方差比例、PC1/PC2 载荷      |
| 线性回归投影                 | `build_projection()`（`linear_regression_fit` / `r2_score`）        | 逐月市值序列 → 趋势线、斜率、R²、期末终值          |
| 基于词典的情感分析              | `analyse_headlines()`（`core.ai_logic.sentiment_analyze`）          | 8 条资讯 → 情感分、命中词、资产收益调整           |
| 风险评分与画像                | `compute_profile()`、`build_traits()`                              | 8 个答案 → 分数、画像、λ、风险预算、特征          |

## 6. 目录结构

```
17_robo_advisor/
  app.py                  入口 + 元信息 + 演示账号
  core/                   公共基础设施（store / server / launcher / mini_ai / ai_logic）
  domain/engine.py        全部业务算法与路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1 / App.ico     打包
  README.md / README.zh-CN.md
```

## 7. HTTP 接口（节选）

| 方法与路径                                       | 作用                                                       |
|---------------------------------------------|----------------------------------------------------------|
| `GET /api/engine/questions`                 | 8 道双语测评题                                                 |
| `POST /api/engine/profile`                  | `{answers:[8 个 0..3]}` → 分数、画像、λ、风险预算                    |
| `POST /api/engine/optimize`                 | `{answers, monthly, years, sentiment}` → 权重、理由、PCA、投影、资讯 |
| `GET /api/engine/frontier?risk_aversion=3`  | 有效前沿散点 + 当前组合点                                           |
| `GET /api/engine/headlines`                 | 资讯情感与资产收益调整                                              |
| `GET /api/engine/history`                   | 当前账号保存的方案                                                |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                                  |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                                    |
| `GET /api/health`                           | 单实例启动器使用的存活探测                                            |

成功响应统一为 `{"ok": true, "data": ...}`，失败为 `{"ok": false, "error": "..."}` 并带 4xx/5xx。

## 8. 排错

- **没有弹窗**：机器缺少 Edge/Chrome 时会退回默认浏览器；后端仍在运行，手动打开
  `http://127.0.0.1:17847/` 即可。
- **端口被占用**：启动器会先判断占用者是不是本应用；不是则顺延最多 29 个端口，实际端口写入
  `data/logs/app.log`。
- **杀毒软件误报 EXE**：PyInstaller 产物通常没有签名，添加信任即可。
- **忘记管理员密码**：停止程序，删除 `data/app.db`（会丢数据）后重启，演示账号会重新创建。
