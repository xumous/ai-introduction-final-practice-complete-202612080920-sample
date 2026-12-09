# 农产品价格波动预测（AgriPrice）

> 结合气象与历史价格，预测未来一周走势，辅助农户决策采摘时间。

**课程：** 《人工智能导论》期末实践 第 19 题  
**领域：** finance  
**版本：** 1.0.0  
**完全离线运行**，不需要联网。

## 一、项目简介

价格预测工作台：季节分解、带气象特征的岭回归与小规模循环式神经网络输出 7 天预测、置信区间与采摘建议。

## 二、功能清单

- 历史价格浏览
- 气象特征融合
- 带区间的 7 天预测
- 采摘时机建议
- 模型对比图
- CSV 导入

桌面窗口与网页版共用同一个单文件 EXE。管理员端包含用户管理、公告、审计日志、系统健康与数据导出；用户端包含领域工作区与个人中心。

## 三、人工智能方法

- **Ridge Regression**: 岭回归在最小二乘上加入 L2 惩罚，在多重共线性下稳定估计；闭式解为 (X^T X + αI)^-1 X^T y。
- **Seasonal decomposition**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。
- **Recurrent neural network (numpy)**: 多层加权求和与非线性激活逼近复杂映射，训练使用反向传播与梯度下降。项目把网络控制在小规模，既能在
  CPU 上训练，也能逐层解释。
- **Moving average**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。
- **Confidence interval estimation**: 该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。

所有算法都在 `app/core/` 中以纯 NumPy 实现，并配有逐行中文注释；业务调用位于 `app/domain.py`。`REPORT.docx`
详细说明了公式、设计决策与评估结果。

## 四、快速开始

### 桌面版（默认）

双击 `AgriPrice.exe`，会打开原生窗口并访问 `http://127.0.0.1:47137`。关闭窗口**不会**结束后端；可通过系统托盘重新打开界面或彻底退出。

### 网页版（无窗口）

```bat
AgriPrice.exe --web
```

服务监听 `0.0.0.0:47137`，不会打开浏览器。同一局域网内的其它设备可访问 `http://<本机IP>:47137`。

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
19_AgriPrice/
  AgriPrice.exe      最终单文件可执行程序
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

脚本会自动安装 PyInstaller（如缺失），打包 `frontend/`、`models/`、`data_seed/` 与 `App.ico`，并把 `AgriPrice.exe` 复制到项目根目录。

## 十、常见问题

- **端口被占用：**
  可能已有一个实例在运行。启动器会识别并打开已有界面；若被其它程序占用，请关闭它，或用 `AgriPrice.exe --port 49xxx` 换端口。
- **窗口空白：** 查看 `data/logs/app.log`；若嵌入式 WebView 不可用，启动器会自动退回 Edge 应用窗口。
- **防火墙提示：** 网页版监听 `0.0.0.0` 供局域网访问；如不需要，可在防火墙中阻止。
- **重置数据：** 关闭程序，删除 `data/app.db`，重新启动即可重建演示数据与账号。

## 十一、说明与限制

本项目为教学原型。医疗、法律、金融输出仅用于演示，不能替代专业判断。离线语言模型是轻量的检索 + N-gram
系统，并非云端大模型，设计目标是可解释、启动快、完全离线。
