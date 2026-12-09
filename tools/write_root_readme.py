# -*- coding: utf-8 -*-
"""生成仓库根目录 README（30 个项目总览，中英双语），数据来自 project_specs.py。"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from project_specs import PROJECTS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    """写 README.md。"""
    # ↓ 英文表格行。
    rows_en = []
    rows_zh = []
    for p in PROJECTS:
        methods = ", ".join(p["ai_methods"][:4])
        rows_en.append(
            f"| {p['num']} | [{p['title_en']}](projects/{p['folder']}/README.md) | `{p['folder']}` | {p['port']} | `{p['app_name']}.exe` | {methods} |"
        )
        rows_zh.append(
            f"| {p['num']} | [{p['title_zh']}](projects/{p['folder']}/README_zh.md) | `{p['folder']}` | {p['port']} | `{p['app_name']}.exe` | {methods} |"
        )
    content = f"""# Introduction to Artificial Intelligence — Final Practice (30 Offline AI Systems)

This repository contains all 30 final-practice projects of the course **Introduction to Artificial Intelligence**.
Every project is a complete, independent, **fully offline** application with:

- a Python backend (Flask + Waitress) and a Vue 3 frontend (local assets, no CDN);
- a trained model or a genuine algorithmic pipeline implemented from first principles in NumPy;
- an administrator console (users, announcements, audit log, system health, data export) and an end-user workspace;
- a **single-file Windows executable** with the `App.ico` icon, a native desktop window by default, and a headless
  web mode on a unique uncommon port;
- bilingual README (English + Chinese) and a bilingual `REPORT.docx` that explains how AI methods are applied;
- detailed Chinese comments on every executable line.

## 1. Quick start

Each project folder contains its final executable at the root. Double-click it, or run:

```bat
cd projects\\01_CodeTutor
CodeTutor.exe
```

The desktop window opens at `http://127.0.0.1:<port>`. Closing the window does **not** stop the backend; use the
tray icon to reopen it or quit.

Web mode (server only, listens on `0.0.0.0:<port>`, does not open a browser):

```bat
CodeTutor.exe --web
```

Data is stored in `data/` next to the executable (falling back to `%LOCALAPPDATA%` if that folder is read-only).

## 2. Accounts

| Role | Username | Password |
| --- | --- | --- |
| Administrator | `admin` | `admin123` |
| End user | `demo` | `demo123` |

Self-registration is enabled for end users. Change the demo passwords after the first sign-in.

## 3. Project index

| # | Project | Folder | Port | Executable | Core AI methods (first four) |
|---|---|---|---|---|---|
{os.linesep.join(rows_en)}

## 4. AI method coverage

The assignment requires the application of predicate logic, knowledge-graph reasoning, causal inference,
heuristic search, adversarial search, Monte Carlo tree search, regression, decision trees, LDA, AdaBoost, SVM,
K-means, PCA, latent semantic analysis, EM, shallow/feed-forward/BP/deep neural networks, CNN, ResNet,
Transformers, reinforcement learning and game theory. The matrix below shows where each method is genuinely
implemented and used. All implementations live in `app/core/` (shared, copied into every project) with full
Chinese comments, plus project-specific modules where noted.

| Method | Representative projects |
| --- | --- |
| Predicate logic / forward chaining | 07 TCM, 10 RareDx, 23 LegalAid |
| Knowledge graph | 01 CodeTutor, 07 TCM, 10 RareDx, 22 SmartHome, 23 LegalAid, 28 DebateMate |
| Causal inference (SCM) | 06 MedReport, 13 TrafficOracle |
| Heuristic search (A*) | 01, 11 HangzhouPlanner, 13 TrafficOracle, 14 AccessNav, 26 DispatchRL |
| Adversarial search (minimax + alpha-beta) | 25 BargainBot, 28 DebateMate |
| Monte Carlo Tree Search | 28 DebateMate |
| Regression (linear/ridge/AR) | 11, 13, 17, 19, 24, 30 |
| Decision tree | 01, 03, 08, 16, 17, 24, 30 |
| LDA | 05, 16 |
| AdaBoost | 05, 16 |
| SVM | 08, 20, 27 |
| K-means | 03, 13, 16, 18, 20, 27 |
| PCA | 10, 14, 15, 27 |
| Latent semantic analysis | 02, 05, 10, 23, 24, 29 |
| EM / GMM | 10, 27 |
| Shallow / feed-forward / BP / deep NN | 03, 05, 09, 10, 16, 19, 24, 30 |
| CNN | 06, 14, 15, 18 |
| ResNet (residual CNN) | 15, 18 |
| Transformer-style attention | 27 (attention pooling), 29 (retrieval re-ranking) |
| Reinforcement learning (Q-learning) | 21, 22, 25, 26 |
| Game theory | 25 BargainBot, 28 DebateMate |
| RAG / retrieval | 02, 23, 29, 30 |

## 5. Build from source

Each project is self-contained. With Python 3.12:

```powershell
cd projects\\01_CodeTutor
py -3.12 -m venv .venv
.venv\\Scripts\\pip install -r requirements.txt
.\\build.ps1
```

`build.ps1` runs PyInstaller with `build.spec`, bundles `frontend/`, `models/`, `data_seed/` and `App.ico`, and
copies the single-file executable to the project root.

## 6. Verification

`tools/qa_all.py` launches every executable in web mode, checks `/api/health`, logs in as administrator, verifies
`/api/admin/stats`, `/` and `/pages/pages.js`, then stops the process tree. The latest machine-readable result is
`qa_report.json`.

## 7. Repository layout

```
projects/01_CodeTutor ... projects/30_PromptSmith   30 independent deliverables
tools/template/                                     shared platform source copied into each project
tools/project_specs.py                              project metadata (titles, ports, methods, features)
tools/scaffold.py, docs.py, qa_all.py               scaffolding, document generation, verification
```

---

# 《人工智能导论》期末实践（30 个离线 AI 系统）

本仓库包含《人工智能导论》期末实践的 30 个题目。每个项目都是完整、独立、**完全离线**的应用：

- Python 后端（Flask + Waitress）与 Vue 3 前端（本地资源，不依赖 CDN）；
- 用 NumPy 从零实现并真实训练的模型或算法流水线；
- 管理员端（用户、公告、审计、系统健康、数据导出）与用户端；
- 带 `App.ico` 图标的**单文件 Windows EXE**，默认打开桌面窗口，网页版监听唯一且不常见的端口；
- 中英文 README 与双语 `REPORT.docx`，重点说明人工智能方法的应用；
- 每一行可执行代码都有详细中文注释。

## 一、快速开始

双击项目根目录下的 EXE，或执行：

```bat
cd projects\\01_CodeTutor
CodeTutor.exe
```

桌面窗口访问 `http://127.0.0.1:<端口>`。关闭窗口**不会**结束后端，可通过托盘图标重新打开或退出。

网页版（只启动服务，监听 `0.0.0.0:<端口>`，不打开浏览器）：

```bat
CodeTutor.exe --web
```

数据保存在 EXE 旁的 `data/` 目录；若该目录只读，则自动回退到 `%LOCALAPPDATA%`。

## 二、账号密码

| 角色 | 用户名 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `admin123` |
| 普通用户 | `demo` | `demo123` |

普通用户可自助注册；首次登录后请修改演示密码。

## 三、项目总览

| # | 项目 | 目录 | 端口 | 可执行文件 | 核心 AI 方法（前四项） |
|---|---|---|---|---|---|
{os.linesep.join(rows_zh)}

## 四、构建与验证

每个项目独立：安装 `requirements.txt` 后运行 `build.ps1` 即可重新生成根目录 EXE。
`tools/qa_all.py` 会逐个启动 EXE，验证健康检查、管理员登录、管理统计与前端资源，最新结果见 `qa_report.json`。

## 五、说明

所有数据与模型均随包离线提供；医疗、法律、金融类输出仅用于教学演示，不能替代专业判断。
"""
    # ↓ 写入。
    with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(content)
    # ↓ 提示。
    print("README.md written, projects:", len(PROJECTS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
