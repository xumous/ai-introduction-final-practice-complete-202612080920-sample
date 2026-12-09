# 智能投顾理财助手（WealthAdvisor）

> 评估风险偏好、优化资产配置，并对组合做压力测试。

**课程：** 《人工智能导论》期末实践 第 17 题  
**领域：** finance  
**版本：** 1.0.0  
**完全离线运行**，不需要联网。

## 一、项目简介

仅用于演示的智能投顾：逻辑回归/决策树把问卷映射为风险画像，Markowitz 均值-方差优化给出配置权重，蒙特卡洛模拟展示收益区间并明确免责声明。

## 二、功能清单

- 风险问卷与评分
- 风险画像解释
- 均值-方差组合优化
- 蒙特卡洛收益模拟
- 宏观资讯摘要（离线语料）
- 仅演示免责声明

桌面窗口与网页版共用同一个单文件 EXE。管理员端包含用户管理、公告、审计日志、系统健康与数据导出；用户端包含领域工作区与个人中心。

## 三、人工智能方法

- **Logistic Regression**: 带 Sigmoid/Softmax 链接的线性模型，通过最小化交叉熵训练；系数可解释为对数几率，因此应用能说明每个特征如何推动决策。
- **Decision Tree**: CART 通过最大化不纯度下降来构建二叉树，基尼不纯度为 G = 1 -
  Σp_i²；每次选择使左右子节点加权基尼最小的特征与阈值。本项目用决策树完成可解释的分类/路由：每个预测都能沿一条人类可读的规则路径解释。
- **Markowitz quadratic optimization**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。
- **Monte Carlo simulation**: 蒙特卡洛模拟从估计分布中采样大量随机情景并汇总结果区间，让不确定性显式呈现，而不是被单点估计掩盖。
- **Retrieval summarization**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。

所有算法都在 `app/core/` 中以纯 NumPy 实现，并配有逐行中文注释；业务调用位于 `app/domain.py`。`REPORT.docx`
详细说明了公式、设计决策与评估结果。

## 四、快速开始

### 桌面版（默认）

双击 `WealthAdvisor.exe`，会打开原生窗口并访问 `http://127.0.0.1:47133`。关闭窗口**不会**结束后端；可通过系统托盘重新打开界面或彻底退出。

### 网页版（无窗口）

```bat
WealthAdvisor.exe --web
```

服务监听 `0.0.0.0:47133`，不会打开浏览器。同一局域网内的其它设备可访问 `http://<本机IP>:47133`。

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
17_WealthAdvisor/
  WealthAdvisor.exe      最终单文件可执行程序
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

脚本会自动安装 PyInstaller（如缺失），打包 `frontend/`、`models/`、`data_seed/` 与 `App.ico`，并把 `WealthAdvisor.exe`
复制到项目根目录。

## 十、常见问题

- **端口被占用：**
  可能已有一个实例在运行。启动器会识别并打开已有界面；若被其它程序占用，请关闭它，或用 `WealthAdvisor.exe --port 49xxx` 换端口。
- **窗口空白：** 查看 `data/logs/app.log`；若嵌入式 WebView 不可用，启动器会自动退回 Edge 应用窗口。
- **防火墙提示：** 网页版监听 `0.0.0.0` 供局域网访问；如不需要，可在防火墙中阻止。
- **重置数据：** 关闭程序，删除 `data/app.db`，重新启动即可重建演示数据与账号。

## 十一、说明与限制

本项目为教学原型。医疗、法律、金融输出仅用于演示，不能替代专业判断。离线语言模型是轻量的检索 + N-gram
系统，并非云端大模型，设计目标是可解释、启动快、完全离线。
