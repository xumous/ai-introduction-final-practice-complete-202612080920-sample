# Introduction to Artificial Intelligence — Final Practice (30 Offline AI Systems)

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
cd projects\01_CodeTutor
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

| Role          | Username | Password   |
|---------------|----------|------------|
| Administrator | `admin`  | `admin123` |
| End user      | `demo`   | `demo123`  |

Self-registration is enabled for end users. Change the demo passwords after the first sign-in.

## 3. Project index

| # | Project                                             | Folder         | Port  | Executable      | Core AI methods (first four)                                                                                                            |
|---|-----------------------------------------------------|----------------|-------|-----------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| 1 | [Code Tutor Agent](projects/01_CodeTutor/README.md) | `01_CodeTutor` | 47101 | `CodeTutor.exe` | Decision Tree (CART, Gini), Knowledge Graph reasoning, Heuristic search over hint space, TF-IDF retrieval + n-gram local language model |

| 2 | [Academic Paper Reader](projects/02_PaperReader/README.md) | `02_PaperReader` | 47103 | `PaperReader.exe` |
TF-IDF, Latent Semantic Analysis (LSA/SVD), TextRank graph ranking, N-gram language model |

| 3 | [Adaptive Exercise Generator](projects/03_ExerciseForge/README.md) | `03_ExerciseForge` |
47105 | `ExerciseForge.exe` | Logistic Regression (IRT-style), Shallow Neural Network, Decision Tree for difficulty
routing, Template-based NLG with n-gram smoothing |

| 4 | [Civic Value Miner](projects/04_CivicsMiner/README.md) | `04_CivicsMiner` | 47107 | `CivicsMiner.exe` | Gazetteer
NER with longest matching, TF-IDF keyword extraction, Rule-based event extraction, TextRank summarization |

| 5 | [Lab Report Grader](projects/05_LabGrader/README.md) | `05_LabGrader` | 47109 | `LabGrader.exe` | Static AST
analysis, Ridge Regression, LSA text similarity, Decision Tree rubric routing |

| 6 | [Medical Report Interpreter](projects/06_MedReport/README.md) | `06_MedReport` | 47111 | `MedReport.exe` | CNN (
layout/character recognition), Logistic Regression risk model, Rule-based information extraction, Causal model for risk
factors |

| 7 | [TCM Prescription & Safety](projects/07_TCMHerb/README.md) | `07_TCMHerb` | 47113 | `TCMHerb.exe` | Knowledge
Graph, Predicate logic forward chaining, Naive Bayes scoring, Graph shortest path |

| 8 | [MindCare Companion](projects/08_MindCare/README.md) | `08_MindCare` | 47115 | `MindCare.exe` | SVM / Naive Bayes
sentiment, Decision Tree risk triage, Retrieval + template dialogue, N-gram response generation |

| 9 | [Smart Triage Guide](projects/09_TriageGo/README.md) | `09_TriageGo` | 47117 | `TriageGo.exe` | MLP (feedforward
neural network), TF-IDF + cosine similarity, Shallow neural network, Queuing theory (M/M/c simulation) |

| 10 | [Rare Disease Assistant](projects/10_RareDx/README.md) | `10_RareDx` | 47119 | `RareDx.exe` | Bayesian Network
inference, EM / GMM for phenotype clustering, Knowledge Graph retrieval, Predicate logic rules |

| 11 | [Hangzhou Journey Designer](projects/11_HangzhouPlanner/README.md) | `11_HangzhouPlanner` |
47121 | `HangzhouPlanner.exe` | A* heuristic search, 2-opt local search, Ridge Regression for crowd prediction,
Constraint satisfaction |

| 12 | [Travel Lingo Interpreter](projects/12_TravelLingo/README.md) | `12_TravelLingo` | 47123 | `TravelLingo.exe` |
MFCC feature extraction, Dynamic Time Warping / template matching, N-gram translation model, Sequence similarity |

| 13 | [Traffic Forecast & Reroute](projects/13_TrafficOracle/README.md) | `13_TrafficOracle` |
47125 | `TrafficOracle.exe` | Ridge Regression / AR time series, Causal inference (SCM), A* rerouting, K-Means traffic
pattern clustering |

| 14 | [Accessible Navigation](projects/14_AccessNav/README.md) | `14_AccessNav` | 47127 | `AccessNav.exe` | CNN image
classification, PCA feature compression, A* with accessibility costs, Rule-based safety alerts |

| 15 | [AR Heritage Guide](projects/15_ARGuide/README.md) | `15_ARGuide` | 47129 | `ARGuide.exe` | Residual Neural
Network (ResNet), CNN feature extraction, PCA visualization, Knowledge retrieval |

| 16 | [Fraud Detection Agent](projects/16_FraudGuard/README.md) | `16_FraudGuard` | 47131 | `FraudGuard.exe` |
Isolation Forest, K-Means clustering, AdaBoost, Autoencoder (deep neural network) |

| 17 | [Robo-Advisor Studio](projects/17_WealthAdvisor/README.md) | `17_WealthAdvisor` | 47133 | `WealthAdvisor.exe` |
Logistic Regression, Decision Tree, Markowitz quadratic optimization, Monte Carlo simulation |

| 18 | [Crop Doctor](projects/18_CropDoctor/README.md) | `18_CropDoctor` | 47135 | `CropDoctor.exe` | CNN, Residual
Neural Network, Data augmentation, K-Means for symptom grouping |

| 19 | [Agri Price Forecaster](projects/19_AgriPrice/README.md) | `19_AgriPrice` | 47137 | `AgriPrice.exe` | Ridge
Regression, Seasonal decomposition, Recurrent neural network (numpy), Moving average |

| 20 | [Livestream Script Studio](projects/20_LiveSeller/README.md) | `20_LiveSeller` | 47139 | `LiveSeller.exe` | UCB
multi-armed bandit, SVM sentiment analysis, K-Means comment clustering, Template + n-gram generation |

| 21 | [ElderCare Companion](projects/21_ElderCare/README.md) | `21_ElderCare` | 47141 | `ElderCare.exe` | Naive Bayes
intent classification, Levenshtein fuzzy matching, Rule-based emergency detection, Q-Learning reminder policy |

| 22 | [Smart Home Brain](projects/22_SmartHome/README.md) | `22_SmartHome` | 47143 | `SmartHome.exe` | Intent
classification + slot filling, Knowledge Graph device model, Rule engine, Q-Learning energy policy |

| 23 | [Legal Aid Assistant](projects/23_LegalAid/README.md) | `23_LegalAid` | 47145 | `LegalAid.exe` | Knowledge Graph,
TF-IDF + LSA retrieval, Predicate logic inference, TextRank summarization |

| 24 | [Resume Screen & Interview](projects/24_HireLoop/README.md) | `24_HireLoop` | 47147 | `HireLoop.exe` | TF-IDF
cosine matching, Logistic Regression, Logistic IRT ability estimation, Decision Tree question routing |

| 25 | [Bargain Negotiator](projects/25_BargainBot/README.md) | `25_BargainBot` | 47149 | `BargainBot.exe` | Game
theory (Nash, Rubinstein), Q-Learning negotiation, Minimax adversarial planning, Privacy entity masking |

| 26 | [RL Dispatch Simulator](projects/26_DispatchRL/README.md) | `26_DispatchRL` | 47151 | `DispatchRL.exe` |
Q-Learning (reinforcement learning), A* baseline, ε-greedy exploration, Markov decision process |

| 27 | [Opinion Pulse Dashboard](projects/27_OpinionPulse/README.md) | `27_OpinionPulse` | 47153 | `OpinionPulse.exe` |
SVM sentiment classification, K-Means clustering, GMM / EM topic modeling, Transformer-style attention pooling |

| 28 | [AI Debate Partner](projects/28_DebateMate/README.md) | `28_DebateMate` | 47155 | `DebateMate.exe` | Minimax with
alpha-beta pruning, Monte Carlo Tree Search, Knowledge Graph, TF-IDF retrieval |

| 29 | [Document Q&A (RAG)](projects/29_DocRAG/README.md) | `29_DocRAG` | 47157 | `DocRAG.exe` | BM25, TF-IDF, LSA (
latent semantic analysis), Hybrid re-ranking |

| 30 | [Prompt Engineer](projects/30_PromptSmith/README.md) | `30_PromptSmith` | 47159 | `PromptSmith.exe` | Decision
Tree clarification, Ridge Regression quality scoring, Template-based NLG, TF-IDF retrieval of patterns |

## 4. AI method coverage

The assignment requires the application of predicate logic, knowledge-graph reasoning, causal inference,
heuristic search, adversarial search, Monte Carlo tree search, regression, decision trees, LDA, AdaBoost, SVM,
K-means, PCA, latent semantic analysis, EM, shallow/feed-forward/BP/deep neural networks, CNN, ResNet,
Transformers, reinforcement learning and game theory. The matrix below shows where each method is genuinely
implemented and used. All implementations live in `app/core/` (shared, copied into every project) with full
Chinese comments, plus project-specific modules where noted.

| Method                                    | Representative projects                                                   |
|-------------------------------------------|---------------------------------------------------------------------------|
| Predicate logic / forward chaining        | 07 TCM, 10 RareDx, 23 LegalAid                                            |
| Knowledge graph                           | 01 CodeTutor, 07 TCM, 10 RareDx, 22 SmartHome, 23 LegalAid, 28 DebateMate |
| Causal inference (SCM)                    | 06 MedReport, 13 TrafficOracle                                            |
| Heuristic search (A*)                     | 01, 11 HangzhouPlanner, 13 TrafficOracle, 14 AccessNav, 26 DispatchRL     |
| Adversarial search (minimax + alpha-beta) | 25 BargainBot, 28 DebateMate                                              |
| Monte Carlo Tree Search                   | 28 DebateMate                                                             |
| Regression (linear/ridge/AR)              | 11, 13, 17, 19, 24, 30                                                    |
| Decision tree                             | 01, 03, 08, 16, 17, 24, 30                                                |
| LDA                                       | 05, 16                                                                    |
| AdaBoost                                  | 05, 16                                                                    |
| SVM                                       | 08, 20, 27                                                                |
| K-means                                   | 03, 13, 16, 18, 20, 27                                                    |
| PCA                                       | 10, 14, 15, 27                                                            |
| Latent semantic analysis                  | 02, 05, 10, 23, 24, 29                                                    |
| EM / GMM                                  | 10, 27                                                                    |
| Shallow / feed-forward / BP / deep NN     | 03, 05, 09, 10, 16, 19, 24, 30                                            |
| CNN                                       | 06, 14, 15, 18                                                            |
| ResNet (residual CNN)                     | 15, 18                                                                    |
| Transformer-style attention               | 27 (attention pooling), 29 (retrieval re-ranking)                         |
| Reinforcement learning (Q-learning)       | 21, 22, 25, 26                                                            |
| Game theory                               | 25 BargainBot, 28 DebateMate                                              |
| RAG / retrieval                           | 02, 23, 29, 30                                                            |

## 5. Build from source

Each project is self-contained. With Python 3.12:

```powershell
cd projects\01_CodeTutor
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\build.ps1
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
cd projects\01_CodeTutor
CodeTutor.exe
```

桌面窗口访问 `http://127.0.0.1:<端口>`。关闭窗口**不会**结束后端，可通过托盘图标重新打开或退出。

网页版（只启动服务，监听 `0.0.0.0:<端口>`，不打开浏览器）：

```bat
CodeTutor.exe --web
```

数据保存在 EXE 旁的 `data/` 目录；若该目录只读，则自动回退到 `%LOCALAPPDATA%`。

## 二、账号密码

| 角色   | 用户名     | 密码         |
|------|---------|------------|
| 管理员  | `admin` | `admin123` |
| 普通用户 | `demo`  | `demo123`  |

普通用户可自助注册；首次登录后请修改演示密码。

## 三、项目总览

| # | 项目                                            | 目录             | 端口    | 可执行文件           | 核心 AI 方法（前四项）                                                                                                                           |
|---|-----------------------------------------------|----------------|-------|-----------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| 1 | [代码导师智能体](projects/01_CodeTutor/README_zh.md) | `01_CodeTutor` | 47101 | `CodeTutor.exe` | Decision Tree (CART, Gini), Knowledge Graph reasoning, Heuristic search over hint space, TF-IDF retrieval + n-gram local language model |

| 2 | [学术论文阅读助手](projects/02_PaperReader/README_zh.md) | `02_PaperReader` | 47103 | `PaperReader.exe` | TF-IDF,
Latent Semantic Analysis (LSA/SVD), TextRank graph ranking, N-gram language model |

| 3 | [个性化习题生成器](projects/03_ExerciseForge/README_zh.md) | `03_ExerciseForge` | 47105 | `ExerciseForge.exe` |
Logistic Regression (IRT-style), Shallow Neural Network, Decision Tree for difficulty routing, Template-based NLG with
n-gram smoothing |

| 4 | [课堂思政内容挖掘工具](projects/04_CivicsMiner/README_zh.md) | `04_CivicsMiner` | 47107 | `CivicsMiner.exe` |
Gazetteer NER with longest matching, TF-IDF keyword extraction, Rule-based event extraction, TextRank summarization |

| 5 | [智能实验报告批改系统](projects/05_LabGrader/README_zh.md) | `05_LabGrader` | 47109 | `LabGrader.exe` | Static AST
analysis, Ridge Regression, LSA text similarity, Decision Tree rubric routing |

| 6 | [医疗报告解读助手](projects/06_MedReport/README_zh.md) | `06_MedReport` | 47111 | `MedReport.exe` | CNN (
layout/character recognition), Logistic Regression risk model, Rule-based information extraction, Causal model for risk
factors |

| 7 | [中医药方推荐与禁忌核查](projects/07_TCMHerb/README_zh.md) | `07_TCMHerb` | 47113 | `TCMHerb.exe` | Knowledge
Graph, Predicate logic forward chaining, Naive Bayes scoring, Graph shortest path |

| 8 | [心理健康陪伴机器人](projects/08_MindCare/README_zh.md) | `08_MindCare` | 47115 | `MindCare.exe` | SVM / Naive
Bayes sentiment, Decision Tree risk triage, Retrieval + template dialogue, N-gram response generation |

| 9 | [智能分诊导诊系统](projects/09_TriageGo/README_zh.md) | `09_TriageGo` | 47117 | `TriageGo.exe` | MLP (feedforward
neural network), TF-IDF + cosine similarity, Shallow neural network, Queuing theory (M/M/c simulation) |

| 10 | [罕见病辅助诊断分析](projects/10_RareDx/README_zh.md) | `10_RareDx` | 47119 | `RareDx.exe` | Bayesian Network
inference, EM / GMM for phenotype clustering, Knowledge Graph retrieval, Predicate logic rules |

| 11 | [杭州文旅规划师](projects/11_HangzhouPlanner/README_zh.md) | `11_HangzhouPlanner` |
47121 | `HangzhouPlanner.exe` | A* heuristic search, 2-opt local search, Ridge Regression for crowd prediction,
Constraint satisfaction |

| 12 | [多语言旅游翻译官](projects/12_TravelLingo/README_zh.md) | `12_TravelLingo` | 47123 | `TravelLingo.exe` | MFCC
feature extraction, Dynamic Time Warping / template matching, N-gram translation model, Sequence similarity |

| 13 | [智能交通拥堵预测与诱导](projects/13_TrafficOracle/README_zh.md) | `13_TrafficOracle` |
47125 | `TrafficOracle.exe` | Ridge Regression / AR time series, Causal inference (SCM), A* rerouting, K-Means traffic
pattern clustering |

| 14 | [无障碍出行导航助手](projects/14_AccessNav/README_zh.md) | `14_AccessNav` | 47127 | `AccessNav.exe` | CNN image
classification, PCA feature compression, A* with accessibility costs, Rule-based safety alerts |

| 15 | [历史景点 AR 讲解员](projects/15_ARGuide/README_zh.md) | `15_ARGuide` | 47129 | `ARGuide.exe` | Residual Neural
Network (ResNet), CNN feature extraction, PCA visualization, Knowledge retrieval |

| 16 | [金融欺诈检测与预警](projects/16_FraudGuard/README_zh.md) | `16_FraudGuard` | 47131 | `FraudGuard.exe` |
Isolation Forest, K-Means clustering, AdaBoost, Autoencoder (deep neural network) |

| 17 | [智能投顾理财助手](projects/17_WealthAdvisor/README_zh.md) | `17_WealthAdvisor` | 47133 | `WealthAdvisor.exe` |
Logistic Regression, Decision Tree, Markowitz quadratic optimization, Monte Carlo simulation |

| 18 | [农业病虫害识别与防治](projects/18_CropDoctor/README_zh.md) | `18_CropDoctor` | 47135 | `CropDoctor.exe` | CNN,
Residual Neural Network, Data augmentation, K-Means for symptom grouping |

| 19 | [农产品价格波动预测](projects/19_AgriPrice/README_zh.md) | `19_AgriPrice` | 47137 | `AgriPrice.exe` | Ridge
Regression, Seasonal decomposition, Recurrent neural network (numpy), Moving average |

| 20 | [农村电商直播脚本生成器](projects/20_LiveSeller/README_zh.md) | `20_LiveSeller` | 47139 | `LiveSeller.exe` | UCB
multi-armed bandit, SVM sentiment analysis, K-Means comment clustering, Template + n-gram generation |

| 21 | [智慧社区养老陪伴机器人](projects/21_ElderCare/README_zh.md) | `21_ElderCare` | 47141 | `ElderCare.exe` | Naive
Bayes intent classification, Levenshtein fuzzy matching, Rule-based emergency detection, Q-Learning reminder policy |

| 22 | [智能家居中央控制大脑](projects/22_SmartHome/README_zh.md) | `22_SmartHome` | 47143 | `SmartHome.exe` | Intent
classification + slot filling, Knowledge Graph device model, Rule engine, Q-Learning energy policy |

| 23 | [法律援助与咨询助手](projects/23_LegalAid/README_zh.md) | `23_LegalAid` | 47145 | `LegalAid.exe` | Knowledge
Graph, TF-IDF + LSA retrieval, Predicate logic inference, TextRank summarization |

| 24 | [简历筛选与面试模拟官](projects/24_HireLoop/README_zh.md) | `24_HireLoop` | 47147 | `HireLoop.exe` | TF-IDF
cosine matching, Logistic Regression, Logistic IRT ability estimation, Decision Tree question routing |

| 25 | [二手交易砍价助手](projects/25_BargainBot/README_zh.md) | `25_BargainBot` | 47149 | `BargainBot.exe` | Game
theory (Nash, Rubinstein), Q-Learning negotiation, Minimax adversarial planning, Privacy entity masking |

| 26 | [强化学习资源调度模拟器](projects/26_DispatchRL/README_zh.md) | `26_DispatchRL` | 47151 | `DispatchRL.exe` |
Q-Learning (reinforcement learning), A* baseline, ε-greedy exploration, Markov decision process |

| 27 | [网络舆情监测仪表盘](projects/27_OpinionPulse/README_zh.md) | `27_OpinionPulse` | 47153 | `OpinionPulse.exe` |
SVM sentiment classification, K-Means clustering, GMM / EM topic modeling, Transformer-style attention pooling |

| 28 | [AI 辩论队队友](projects/28_DebateMate/README_zh.md) | `28_DebateMate` | 47155 | `DebateMate.exe` | Minimax with
alpha-beta pruning, Monte Carlo Tree Search, Knowledge Graph, TF-IDF retrieval |

| 29 | [智能文档问答系统（RAG）](projects/29_DocRAG/README_zh.md) | `29_DocRAG` | 47157 | `DocRAG.exe` | BM25, TF-IDF,
LSA (latent semantic analysis), Hybrid re-ranking |

| 30 | [提示词工程优化师](projects/30_PromptSmith/README_zh.md) | `30_PromptSmith` | 47159 | `PromptSmith.exe` |
Decision Tree clarification, Ridge Regression quality scoring, Template-based NLG, TF-IDF retrieval of patterns |

## 四、构建与验证

每个项目独立：安装 `requirements.txt` 后运行 `build.ps1` 即可重新生成根目录 EXE。
`tools/qa_all.py` 会逐个启动 EXE，验证健康检查、管理员登录、管理统计与前端资源，最新结果见 `qa_report.json`。

## 五、说明

所有数据与模型均随包离线提供；医疗、法律、金融类输出仅用于教学演示，不能替代专业判断。
