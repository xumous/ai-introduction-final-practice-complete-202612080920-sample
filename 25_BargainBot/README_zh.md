# 二手交易砍价助手（BargainBot）

> 基于博弈论模拟买卖议价，在保护隐私的前提下达成交易平衡。

**课程：** 《人工智能导论》期末实践 第 25 题  
**领域：** community  
**版本：** 1.0.0  
**完全离线运行**，不需要联网。

## 一、项目简介

议价沙盒：Rubinstein 轮流出价与纳什均衡分析解释公平分配，Q-Learning 智能体学习策略，隐私过滤器在展示前去除个人标识。

## 二、功能清单

- 买卖双方角色扮演
- 出价历史与让步曲线
- 纳什/Rubinstein 公平价分析
- 强化学习议价智能体
- 隐私脱敏
- 成交或放弃建议

桌面窗口与网页版共用同一个单文件 EXE。管理员端包含用户管理、公告、审计日志、系统健康与数据导出；用户端包含领域工作区与个人中心。

## 三、人工智能方法

- **Game theory (Nash, Rubinstein)**: 博弈论建模策略互动；纳什均衡是任何一方单独偏离都无法获益的策略组合；Rubinstein
  轮流出价模型由贴现因子推导子博弈精炼均衡。
- **Q-Learning negotiation**: Q-Learning 是无模型强化学习算法，用时序差分规则更新动作价值，并通过 ε-贪婪在探索与利用之间平衡。
- **Minimax adversarial planning**: 极小极大假设对手最优，选择使最坏结果最好的动作；α-β 剪枝跳过不影响结果的分支，显著降低搜索成本。
- **Privacy entity masking**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。
- **Strategy simulation**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。

所有算法都在 `app/core/` 中以纯 NumPy 实现，并配有逐行中文注释；业务调用位于 `app/domain.py`。`REPORT.docx`
详细说明了公式、设计决策与评估结果。

## 四、快速开始

### 桌面版（默认）

双击 `BargainBot.exe`，会打开原生窗口并访问 `http://127.0.0.1:47149`。关闭窗口**不会**结束后端；可通过系统托盘重新打开界面或彻底退出。

### 网页版（无窗口）

```bat
BargainBot.exe --web
```

服务监听 `0.0.0.0:47149`，不会打开浏览器。同一局域网内的其它设备可访问 `http://<本机IP>:47149`。

### 源码运行（开发）

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\run_dev.ps1
```

## 五、账号密码

| 角色   | 用户名     | 密码         |
|------|---------|------------|
| 管理员  | `admin` | `admin123` |
| 普通用户 | `demo`  | `demo123`  |

普通用户可自助注册。首次登录后请修改演示密码。密码使用 PBKDF2-HMAC-SHA256 加盐哈希存储，会话令牌只保存 SHA-256 摘要。

## 六、项目结构

```
25_BargainBot/
  BargainBot.exe      最终单文件可执行程序
  main.py                  桌面/网页入口
  app/                     Flask 后端、认证、离线 AI 核心
    core/                  纯 NumPy 算法实现
    domain.py              项目业务路由与逻辑
    llm.py                 离线检索 + N-gram 语言模型
  frontend/                Vue 3 界面（本地资源，无 CDN）
  models/                  运行时加载的训练权重
  data_seed/               演示数据与领域语料
  REPORT.docx              双语报告
  README.md                英文 README
  README_zh.md             本文件
```

## 七、数据与隐私

运行数据保存在 EXE 旁的 `data/` 目录（若只读则回退到 `%LOCALAPPDATA%`）。SQLite 数据库包含账号、审计日志、公告、反馈、上传文件与业务记录，所有数据都不会离开本机。

## 八、接口概览

- `POST /api/auth/login`、`POST /api/auth/register`、`GET /api/auth/me`
- `GET /api/announcements`、`POST /api/feedback`、`POST /api/upload`
- `GET /api/admin/users`、`GET /api/admin/audit`、`GET /api/admin/stats`
- `GET /api/admin/export`、`POST /api/admin/data/clear`、`POST /api/admin/shutdown`
- 业务接口位于 `/api/domain/...`

## 九、构建 EXE

```powershell
.\build.ps1
```

脚本会自动安装 PyInstaller（如缺失），打包 `frontend/`、`models/`、`data_seed/` 与 `App.ico`，并把 `BargainBot.exe` 复制到项目根目录。

## 十、常见问题

- **端口被占用：**
  可能已有一个实例在运行。启动器会识别并打开已有界面；若被其它程序占用，请关闭它，或用 `BargainBot.exe --port 49xxx` 换端口。
- **窗口空白：** 查看 `data/logs/app.log`；若嵌入式 WebView 不可用，启动器会自动退回 Edge 应用窗口。
- **防火墙提示：** 网页版监听 `0.0.0.0` 供局域网访问；如不需要，可在防火墙中阻止。
- **重置数据：** 关闭程序，删除 `data/app.db`，重新启动即可重建演示数据与账号。

## 十一、说明与限制

本项目为教学原型。医疗、法律、金融输出仅用于演示，不能替代专业判断。离线语言模型是轻量的检索 + N-gram
系统，并非云端大模型，设计目标是可解释、启动快、完全离线。
