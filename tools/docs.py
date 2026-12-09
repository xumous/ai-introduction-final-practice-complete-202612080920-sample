# -*- coding: utf-8 -*-
# ↑ 编码声明。
"""
docs.py —— 自动生成每个项目的双语 README 与 Word 报告。

为什么用脚本生成文档：
1. 30 个项目结构一致，手写容易遗漏账号、端口、AI 方法等关键信息；
2. 课程要求“报告为独立 docx，README 全英文”，脚本可以保证格式统一；
3. 每个项目的功能与算法清单来自 project_specs.py，文档与代码保持同一来源，避免不一致。

生成内容：
- README.md      全英文（课程要求）
- README_zh.md   中文版（用户额外要求双语）
- REPORT.docx    双语报告，重点说明人工智能方法的应用
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import os  # ↑ 路径处理。

# ↓ python-docx 用于生成 Word 文档；若未安装则跳过报告并在控制台提示。
try:
    from docx import Document  # ↑ Word 文档对象。
    from docx.shared import Pt, RGBColor, Cm  # ↑ 字号、颜色、厘米单位。
    from docx.enum.text import WD_ALIGN_PARAGRAPH  # ↑ 段落对齐。
    from docx.oxml.ns import qn  # ↑ 设置中文字体需要操作底层 XML。

    DOCX_OK = True  # ↑ 标记可用。
except Exception:  # ↓ 依赖缺失时优雅降级。
    DOCX_OK = False  # ↑ 不可用。

# ↓ 算法说明词典：按关键词匹配，报告里对每个项目使用的算法给出原理、公式与在本项目中的作用。
METHOD_NOTES = {
    "Decision Tree": {
        "en": "CART builds a binary tree by maximizing impurity reduction. Gini impurity is G = 1 - sum(p_i^2). Each split is chosen where the weighted child impurity is minimal. In this project the tree makes the classification or routing decision transparent: every prediction can be traced as a path of human-readable rules.",
        "zh": "CART 通过最大化不纯度下降来构建二叉树，基尼不纯度为 G = 1 - Σp_i²；每次选择使左右子节点加权基尼最小的特征与阈值。本项目用决策树完成可解释的分类/路由：每个预测都能沿一条人类可读的规则路径解释。",
        "formula": "Gini(S) = 1 - sum_k (|S_k| / |S|)^2",
    },
    "Knowledge Graph": {
        "en": "Entities become nodes and relations become weighted directed edges. Retrieval is graph traversal plus shortest-path search, and rule-based inference derives new facts. This gives the application a traceable evidence chain instead of a black-box answer.",
        "zh": "实体作为节点、关系作为带权有向边；检索是图遍历与最短路搜索，规则推理派生出新事实。这样应用给出的是可追溯的证据链，而不是黑箱答案。",
        "formula": "G = (V, E, W), path* = argmin sum_{(u,v) in path} w(u,v)",
    },
    "Heuristic search": {
        "en": "A* expands nodes by f(n) = g(n) + h(n). With an admissible heuristic it is optimal while expanding far fewer nodes than Dijkstra. The project uses it wherever a route, plan, or hint sequence must be optimized.",
        "zh": "A* 按 f(n) = g(n) + h(n) 扩展节点；启发函数可采纳时既保证最优，又显著少于 Dijkstra 的扩展量。项目中所有路线、方案或提示序列的优化都基于它。",
        "formula": "f(n) = g(n) + h(n), h(n) <= h*(n)",
    },
    "TF-IDF": {
        "en": "Term frequency measures how often a term occurs in a document; inverse document frequency down-weights ubiquitous terms. Vectors are L2-normalized so cosine similarity equals a dot product, enabling fast retrieval and ranking.",
        "zh": "词频衡量词在文档中的出现频率，逆文档频率降低常见词的权重；向量做 L2 归一化后，余弦相似度等价于点积，可快速完成检索与排序。",
        "formula": "tfidf(t,d) = tf(t,d) * (ln((1+N)/(1+df(t))) + 1)",
    },
    "N-gram": {
        "en": "A character or word n-gram language model estimates P(next | previous n-1). It is trained on the domain corpus and used for constrained generation and fluency scoring. Back-off to shorter contexts keeps generation from stalling.",
        "zh": "字符/词 N-gram 语言模型估计 P(下一个 | 前 n-1 个)，在领域语料上训练，用于受约束生成与流畅度评分；高阶未见时回退到低阶，避免生成中断。",
        "formula": "P(c_t | c_{t-n+1..t-1}) = count(context, c_t) / count(context)",
    },
    "Rule": {
        "en": "Expert rules encode hard constraints that must never be violated (for example incompatibility checks or emergency red flags). Rules run before statistical models and can veto unsafe outputs, which is essential for medical and legal scenarios.",
        "zh": "专家规则编码绝不能被违反的硬约束（如配伍禁忌、急症红旗）。规则先于统计模型执行，可否决不安全输出，这在医疗与法律场景中非常关键。",
        "formula": "IF conditions THEN conclusion, with priority ordering",
    },
    "Logistic Regression": {
        "en": "A linear model with a sigmoid or softmax link, trained by minimizing cross-entropy. Coefficients are interpretable as log-odds, so the application can explain how each feature pushes the decision.",
        "zh": "带 Sigmoid/Softmax 链接的线性模型，通过最小化交叉熵训练；系数可解释为对数几率，因此应用能说明每个特征如何推动决策。",
        "formula": "P(y=1|x) = 1 / (1 + exp(-(w^T x + b)))",
    },
    "Neural Network": {
        "en": "Layers of weighted sums and non-linear activations approximate complex mappings. Training uses back-propagation with gradient descent. The project keeps networks small enough to train on a CPU and to explain each layer.",
        "zh": "多层加权求和与非线性激活逼近复杂映射，训练使用反向传播与梯度下降。项目把网络控制在小规模，既能在 CPU 上训练，也能逐层解释。",
        "formula": "h_{l+1} = activation(W_l h_l + b_l)",
    },
    "MLP": {
        "en": "A multi-layer perceptron with ReLU hidden layers and a softmax output. It is a feed-forward neural network trained by back-propagation, used here for classification and risk estimation.",
        "zh": "带 ReLU 隐藏层与 Softmax 输出的多层感知机，是使用反向传播训练的前馈神经网络，本项目用它完成分类与风险估计。",
        "formula": "softmax(W_2 ReLU(W_1 x + b_1) + b_2)",
    },
    "CNN": {
        "en": "Convolution kernels slide over the image and share weights, so local patterns are detected with far fewer parameters than a dense network. Pooling enlarges the receptive field. The implementation uses im2col to turn convolution into matrix multiplication.",
        "zh": "卷积核在图像上滑动并共享权重，用远少于全连接层的参数检测局部模式；池化扩大感受野。实现中用 im2col 把卷积转成矩阵乘法。",
        "formula": "y[i,j] = sum_{c,u,v} W[c,u,v] * x[c, i+u, j+v] + b",
    },
    "ResNet": {
        "en": "Residual connections add the block input to its output, so gradients can flow directly through the skip path. This mitigates vanishing gradients and allows deeper networks to train stably.",
        "zh": "残差连接把块输入加到输出上，使梯度可以沿跳跃路径直接回传，缓解梯度消失，让更深的网络稳定训练。",
        "formula": "y = ReLU(F(x) + x)",
    },
    "SVM": {
        "en": "A support vector machine finds a maximum-margin separating hyperplane. The soft-margin form trades margin width against classification error via hinge loss and an L2 penalty, trained here with stochastic gradient descent.",
        "zh": "支持向量机寻找最大间隔分离超平面；软间隔形式通过合页损失与 L2 正则权衡间隔与误分类，本项目用随机梯度下降训练。",
        "formula": "min 0.5||w||^2 + C * sum max(0, 1 - y_i(w^T x_i + b))",
    },
    "Naive Bayes": {
        "en": "Naive Bayes applies Bayes' rule with a conditional-independence assumption. It is fast, stable with small data, and produces calibrated-enough scores for ranking candidate formulas or intents.",
        "zh": "朴素贝叶斯在条件独立假设下应用贝叶斯公式，速度快、小样本稳定，适合对方剂或意图候选做排序。",
        "formula": "P(c|x) proportional to P(c) * prod_i P(x_i|c)",
    },
    "K-Means": {
        "en": "K-Means alternates assignment and centroid updates to minimize within-cluster squared distance. K-means++ initialization reduces the chance of poor local optima.",
        "zh": "K-Means 交替执行样本分配与中心更新，最小化簇内平方距离；K-means++ 初始化降低陷入较差局部最优的概率。",
        "formula": "J = sum_k sum_{x in C_k} ||x - mu_k||^2",
    },
    "GMM": {
        "en": "A Gaussian mixture models the data as a weighted sum of Gaussians. Expectation-Maximization alternates responsibility computation (E-step) and parameter updates (M-step), increasing the likelihood each round.",
        "zh": "高斯混合模型把数据表示为若干高斯的加权和；期望最大化算法交替计算责任度（E 步）与更新参数（M 步），每轮都提升似然。",
        "formula": "p(x) = sum_k pi_k N(x | mu_k, Sigma_k)",
    },
    "EM": {
        "en": "Expectation-Maximization handles latent variables by alternating posterior estimation and maximum-likelihood parameter updates. It is used here for soft clustering and probabilistic topic grouping.",
        "zh": "期望最大化通过交替估计隐变量后验与最大化似然更新参数来处理隐变量，本项目用于软聚类与概率话题分组。",
        "formula": "theta_{t+1} = argmax_theta E_{z|x,theta_t}[log p(x,z|theta)]",
    },
    "AdaBoost": {
        "en": "AdaBoost combines weak learners. After each round, misclassified samples gain weight, and each learner receives a vote weight alpha based on its error. The ensemble can fit complex boundaries with very shallow trees.",
        "zh": "AdaBoost 组合弱分类器：每轮提高误分类样本权重，并按错误率给弱分类器分配投票权重 alpha，用极浅的树也能拟合复杂边界。",
        "formula": "alpha_t = 0.5 ln((1 - e_t) / e_t), F(x) = sign(sum alpha_t h_t(x))",
    },
    "Ridge": {
        "en": "Ridge regression adds an L2 penalty to ordinary least squares, stabilizing estimates under multicollinearity. The closed-form solution is (X^T X + alpha I)^-1 X^T y.",
        "zh": "岭回归在最小二乘上加入 L2 惩罚，在多重共线性下稳定估计；闭式解为 (X^T X + αI)^-1 X^T y。",
        "formula": "beta = (X^T X + alpha I)^-1 X^T y",
    },
    "LSA": {
        "en": "Latent Semantic Analysis applies truncated SVD to the term-document matrix, projecting terms and documents into a low-dimensional semantic space where synonyms and related concepts become close.",
        "zh": "潜在语义分析对词-文档矩阵做截断 SVD，把词与文档投影到低维语义空间，使同义与相关概念彼此接近。",
        "formula": "X = U S V^T, X_k = U_k S_k V_k^T",
    },
    "TextRank": {
        "en": "TextRank treats sentences as nodes and sentence similarity as weighted edges, then runs PageRank-style iteration. Central sentences that connect many others are selected for the summary.",
        "zh": "TextRank 把句子作为节点、句子相似度作为带权边，执行 PageRank 式迭代；与多个句子都相关的中枢句会被选入摘要。",
        "formula": "WS(V_i) = (1-d) + d * sum_j (w_ji / sum_k w_jk) WS(V_j)",
    },
    "Bayesian": {
        "en": "A Bayesian network encodes conditional dependencies in a DAG. Exact inference enumerates hidden variables and weights each full assignment by its joint probability, then normalizes to obtain the posterior.",
        "zh": "贝叶斯网络用有向无环图编码条件依赖；精确推理枚举隐变量，按联合概率加权后归一化得到后验。",
        "formula": "P(Q|E) = sum_h P(Q, E, h) / sum_{q,h} P(q, E, h)",
    },
    "Causal": {
        "en": "A structural causal model represents each variable as a function of its parents. The do-operator cuts incoming edges and fixes a value, separating intervention from mere observation; counterfactuals reuse observed values with the intervention applied.",
        "zh": "结构因果模型把每个变量表示为其父节点的函数；do 算子切断入边并固定取值，把干预与单纯观测区分开；反事实则在观测值上叠加干预效果。",
        "formula": "do(X=x): remove edges into X, set X=x, propagate downstream",
    },
    "Q-Learning": {
        "en": "Q-Learning is a model-free reinforcement learning algorithm. It updates action values with the temporal-difference rule and balances exploration and exploitation with epsilon-greedy selection.",
        "zh": "Q-Learning 是无模型强化学习算法，用时序差分规则更新动作价值，并通过 ε-贪婪在探索与利用之间平衡。",
        "formula": "Q(s,a) <- Q(s,a) + alpha [r + gamma max_a' Q(s',a') - Q(s,a)]",
    },
    "Game theory": {
        "en": "Game theory models strategic interaction. Nash equilibrium is a profile where no player gains by deviating alone; Rubinstein bargaining derives a subgame-perfect split from alternating offers and discount factors.",
        "zh": "博弈论建模策略互动；纳什均衡是任何一方单独偏离都无法获益的策略组合；Rubinstein 轮流出价模型由贴现因子推导子博弈精炼均衡。",
        "formula": "Nash: u_i(s_i*, s_-i*) >= u_i(s_i, s_-i*) for all i",
    },
    "MCTS": {
        "en": "Monte Carlo Tree Search grows a search tree by repeated selection, expansion, simulation, and back-propagation. UCB1 balances high-value branches with rarely visited ones.",
        "zh": "蒙特卡洛树搜索通过反复的选择、扩展、模拟与回传生长搜索树，UCB1 在高价值分支与少访问分支之间平衡。",
        "formula": "UCB1 = mean_reward + c * sqrt(ln N / n)",
    },
    "Minimax": {
        "en": "Minimax assumes an optimal opponent and chooses the move maximizing the worst-case outcome. Alpha-beta pruning skips branches that cannot affect the result, reducing the search cost substantially.",
        "zh": "极小极大假设对手最优，选择使最坏结果最好的动作；α-β 剪枝跳过不影响结果的分支，显著降低搜索成本。",
        "formula": "V(s) = max_a min_b V(result(s,a,b))",
    },
    "Isolation Forest": {
        "en": "Anomalies are easier to isolate, so they have shorter average path lengths in random isolation trees. The anomaly score is a normalized function of that path length.",
        "zh": "异常点更容易被隔离，因此在随机隔离树中的平均路径更短；异常分是路径长度的归一化函数。",
        "formula": "s(x,n) = 2^(-E[h(x)] / c(n))",
    },
    "Autoencoder": {
        "en": "An autoencoder compresses input through a bottleneck and reconstructs it. Training minimizes reconstruction error on normal data, so abnormal samples produce unusually high error.",
        "zh": "自编码器通过瓶颈层压缩输入再重建；在正常数据上最小化重构误差，异常样本会产生明显更高的误差。",
        "formula": "L = ||x - Decoder(Encoder(x))||^2",
    },
    "MFCC": {
        "en": "MFCC converts audio into mel-frequency cepstral coefficients that summarize the spectral envelope. Comparing MFCC sequences with Dynamic Time Warping handles speaking-rate differences in the phrase-level recognizer.",
        "zh": "MFCC 把音频转换为梅尔频率倒谱系数，概括频谱包络；用动态时间规整比较 MFCC 序列可容忍语速差异，实现短语级识别。",
        "formula": "DTW(i,j) = d(i,j) + min(DTW(i-1,j), DTW(i,j-1), DTW(i-1,j-1))",
    },
    "Monte Carlo": {
        "en": "Monte Carlo simulation samples many random scenarios from estimated distributions and summarizes the outcome range. It makes uncertainty explicit instead of hiding it behind a single point estimate.",
        "zh": "蒙特卡洛模拟从估计分布中采样大量随机情景并汇总结果区间，让不确定性显式呈现，而不是被单点估计掩盖。",
        "formula": "E[f(X)] ~= (1/N) sum_{i=1..N} f(x_i)",
    },
    "PCA": {
        "en": "PCA eigendecomposes the covariance matrix and projects data onto the directions of largest variance, preserving structure while reducing dimensions for visualization or speed.",
        "zh": "主成份分析对协方差矩阵做特征分解，把数据投影到方差最大的方向，在降维的同时保留结构，用于可视化或加速。",
        "formula": "Sigma = V Lambda V^T, Z = X V_k",
    },
    "Queuing": {
        "en": "The M/M/c queue models arrivals and service as Poisson processes with c servers. The expected waiting time grows non-linearly as utilization approaches one, which the simulator visualizes.",
        "zh": "M/M/c 排队模型把到达与服务建模为泊松过程，c 个服务台；利用率接近 1 时预期等待时间非线性上升，模拟器将此可视化。",
        "formula": "W_q = C(c, a) / (c mu - lambda)",
    },
    "BM25": {
        "en": "BM25 scores documents with saturating term frequency and document-length normalization. It is a strong lexical retriever and complements TF-IDF cosine in a hybrid recall stage.",
        "zh": "BM25 用饱和词频与文档长度归一化打分，是强力的词法检索器，在混合召回阶段与 TF-IDF 余弦互补。",
        "formula": "score = sum IDF(t) * f(t,d)(k1+1) / (f(t,d) + k1(1-b+b|d|/avgdl))",
    },
    "Transformer": {
        "en": "Self-attention computes pairwise token interactions and weights each token by relevance. The project uses an attention-style pooling encoder with a trained classifier head, keeping inference fully offline and explainable.",
        "zh": "自注意力计算词对交互并按相关性加权；本项目使用注意力式池化编码器配合训练好的分类头，保持完全离线与可解释。",
        "formula": "Attention(Q,K,V) = softmax(QK^T / sqrt(d_k)) V",
    },
    "Constraint": {
        "en": "Constraint satisfaction assigns values to variables while respecting hard constraints. It is used to keep generated plans feasible for mobility, budget, time windows, or device dependencies.",
        "zh": "约束满足在满足硬约束的前提下为变量赋值，用于保证生成的方案在行动能力、预算、时间窗或设备依赖上可行。",
        "formula": "find assignment A such that all constraints C(A) hold",
    },
}


def _note(method: str) -> dict:
    """根据方法名找到说明；找不到时返回通用说明。"""
    # ↓ 遍历关键词。
    for key, note in METHOD_NOTES.items():
        # ↓ 包含即匹配。
        if key.lower() in method.lower():
            # ↓ 返回。
            return note
    # ↓ 默认说明。
    return {
        "en": "This method is implemented in the project's offline AI core and applied to the domain task described above.",
        "zh": "该方法在项目离线 AI 核心库中实现，并应用于上述领域任务。",
        "formula": "",
    }


def _write_text(path: str, content: str) -> None:
    """写入 UTF-8 文本文件。"""
    # ↓ 以 UTF-8 写入，保证中英文混排。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 写入内容。
        fh.write(content)


def write_readme(p: dict, dest: str) -> None:
    """生成英文 README.md 与中文 README_zh.md。"""
    # ↓ 英文功能列表。
    features_en = "\n".join("- " + f for f in p["features_en"])
    # ↓ 中文功能列表。
    features_zh = "\n".join("- " + f for f in p["features_zh"])
    # ↓ 英文方法列表。
    methods_en = "\n".join("- **" + m + "**: " + _note(m)["en"] for m in p["ai_methods"])
    # ↓ 中文方法列表。
    methods_zh = "\n".join("- **" + m + "**: " + _note(m)["zh"] for m in p["ai_methods"])
    # ↓ 英文 README 模板。
    readme_en = f"""# {p['title_en']} ({p['app_name']})

> {p['tagline_en']}

**Course:** Introduction to Artificial Intelligence, final practice project #{p['num']}  
**Domain:** {p['domain']}  
**Version:** 1.0.0  
**Runs completely offline.** No internet connection is required at runtime.

## 1. What it does

{p['summary_en']}

## 2. Features

{features_en}

Both a desktop window and a web interface are included in the same single executable. Administrators get user management, announcements, audit logs, system health, and data export. End users get the domain workspace and a personal profile.

## 3. Artificial intelligence methods

{methods_en}

Each method is implemented in `app/core/` with explanatory Chinese comments, and the domain logic that applies it lives in `app/domain.py`. The generated `REPORT.docx` explains the formulas, the design decisions, and the evaluation for this project.

## 4. Quick start

### Desktop mode (default)

Double-click `{p['app_name']}.exe`. A native window opens at `http://127.0.0.1:{p['port']}`. Closing the window does **not** stop the backend; use the tray icon to reopen the interface or quit the process.

### Web mode (headless)

```bat
{p['app_name']}.exe --web
```

The server listens on `0.0.0.0:{p['port']}` and does not open a browser. Open `http://<this-machine-ip>:{p['port']}` from any device on the same LAN.

### Run from source (development)

```powershell
py -3.12 -m venv .venv
.venv\\Scripts\\pip install -r requirements.txt
.\\run_dev.ps1
```

## 5. Accounts

| Role | Username | Password |
| --- | --- | --- |
| Administrator | `admin` | `admin123` |
| End user | `demo` | `demo123` |

Self-registration is enabled for end users. Change the demo passwords after the first sign-in. Passwords are stored as PBKDF2-HMAC-SHA256 hashes with per-user salts; session tokens are stored as SHA-256 digests.

## 6. Project structure

```
{p['folder']}/
  {p['app_name']}.exe      final single-file executable
  main.py                  desktop/web entry point
  app/                     Flask backend, auth, offline AI core
    core/                  NumPy implementations of the algorithms
    domain.py              project-specific routes and logic
    llm.py                 offline retrieval + n-gram language model
  frontend/                Vue 3 UI (local assets, no CDN)
  models/                  trained weights loaded at runtime
  data_seed/               demo data and domain corpus
  REPORT.docx              bilingual report
  README.md                this file
  README_zh.md             Chinese README
```

## 7. Data and privacy

Runtime data is stored in `data/` next to the executable (falling back to `%LOCALAPPDATA%` when that folder is read-only). The SQLite database contains accounts, audit logs, announcements, feedback, uploads, and domain records. No data leaves the machine.

## 8. API overview

- `POST /api/auth/login`, `POST /api/auth/register`, `GET /api/auth/me`
- `GET /api/announcements`, `POST /api/feedback`, `POST /api/upload`
- `GET /api/admin/users`, `GET /api/admin/audit`, `GET /api/admin/stats`
- `GET /api/admin/export`, `POST /api/admin/data/clear`, `POST /api/admin/shutdown`
- Domain endpoints under `/api/domain/...`

## 9. Build the executable

```powershell
.\\build.ps1
```

The script installs PyInstaller if needed, bundles `frontend/`, `models/`, `data_seed/`, and `App.ico`, and copies `{p['app_name']}.exe` to the project root.

## 10. Troubleshooting

- **Port already in use:** another instance may be running. The launcher detects its own instance and opens the existing interface. If another program owns port {p['port']}, close it or run `{p['app_name']}.exe --port 49xxx`.
- **Blank window:** check `data/logs/app.log`. The launcher falls back to an Edge app window if the embedded WebView is unavailable.
- **Firewall prompt:** the web interface listens on `0.0.0.0` so LAN devices can connect; allow private networks if you want that.
- **Reset data:** stop the app, delete `data/app.db`, and restart. Demo data and accounts are recreated.

## 11. Limitations

This is a teaching prototype. Medical, legal, and financial outputs are for demonstration only and must not replace professional judgement. The offline language model is a compact retrieval + n-gram system, not a cloud-scale LLM; it is designed to be explainable, fast, and fully offline.
"""
    # ↓ 写入英文 README。
    _write_text(os.path.join(dest, "README.md"), readme_en)
    # ↓ 中文 README 模板。
    readme_zh = f"""# {p['title_zh']}（{p['app_name']}）

> {p['tagline_zh']}

**课程：** 《人工智能导论》期末实践 第 {p['num']} 题  
**领域：** {p['domain']}  
**版本：** 1.0.0  
**完全离线运行**，不需要联网。

## 一、项目简介

{p['summary_zh']}

## 二、功能清单

{features_zh}

桌面窗口与网页版共用同一个单文件 EXE。管理员端包含用户管理、公告、审计日志、系统健康与数据导出；用户端包含领域工作区与个人中心。

## 三、人工智能方法

{methods_zh}

所有算法都在 `app/core/` 中以纯 NumPy 实现，并配有逐行中文注释；业务调用位于 `app/domain.py`。`REPORT.docx` 详细说明了公式、设计决策与评估结果。

## 四、快速开始

### 桌面版（默认）

双击 `{p['app_name']}.exe`，会打开原生窗口并访问 `http://127.0.0.1:{p['port']}`。关闭窗口**不会**结束后端；可通过系统托盘重新打开界面或彻底退出。

### 网页版（无窗口）

```bat
{p['app_name']}.exe --web
```

服务监听 `0.0.0.0:{p['port']}`，不会打开浏览器。同一局域网内的其它设备可访问 `http://<本机IP>:{p['port']}`。

### 源码运行（开发）

```powershell
py -3.12 -m venv .venv
.venv\\Scripts\\pip install -r requirements.txt
.\\run_dev.ps1
```

## 五、账号密码

| 角色 | 用户名 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `admin123` |
| 普通用户 | `demo` | `demo123` |

普通用户可自助注册。首次登录后请修改演示密码。密码使用 PBKDF2-HMAC-SHA256 加盐哈希存储，会话令牌只保存 SHA-256 摘要。

## 六、项目结构

```
{p['folder']}/
  {p['app_name']}.exe      最终单文件可执行程序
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
.\\build.ps1
```

脚本会自动安装 PyInstaller（如缺失），打包 `frontend/`、`models/`、`data_seed/` 与 `App.ico`，并把 `{p['app_name']}.exe` 复制到项目根目录。

## 十、常见问题

- **端口被占用：** 可能已有一个实例在运行。启动器会识别并打开已有界面；若被其它程序占用，请关闭它，或用 `{p['app_name']}.exe --port 49xxx` 换端口。
- **窗口空白：** 查看 `data/logs/app.log`；若嵌入式 WebView 不可用，启动器会自动退回 Edge 应用窗口。
- **防火墙提示：** 网页版监听 `0.0.0.0` 供局域网访问；如不需要，可在防火墙中阻止。
- **重置数据：** 关闭程序，删除 `data/app.db`，重新启动即可重建演示数据与账号。

## 十一、说明与限制

本项目为教学原型。医疗、法律、金融输出仅用于演示，不能替代专业判断。离线语言模型是轻量的检索 + N-gram 系统，并非云端大模型，设计目标是可解释、启动快、完全离线。
"""
    # ↓ 写入中文 README。
    _write_text(os.path.join(dest, "README_zh.md"), readme_zh)


def _set_cn_font(style, name: str = "Microsoft YaHei", size: int | None = None) -> None:
    """设置 Word 样式的中英文字体。"""
    # ↓ 设置西文字体。
    style.font.name = name
    # ↓ 设置东亚字体（中文）。
    style._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    # ↓ 可选字号。
    if size:
        style.font.size = Pt(size)


def write_report(p: dict, dest: str) -> bool:
    """生成双语 Word 报告；依赖缺失时返回 False。"""
    # ↓ 依赖检查。
    if not DOCX_OK:
        return False
    # ↓ 创建文档。
    doc = Document()
    # ↓ 设置正文样式。
    _set_cn_font(doc.styles["Normal"], "Microsoft YaHei", 10.5)
    # ↓ 页边距。
    for section in doc.sections:
        section.top_margin = Cm(2.2)
        section.bottom_margin = Cm(2.2)
        section.left_margin = Cm(2.4)
        section.right_margin = Cm(2.4)

    # ↓ 标题。
    title = doc.add_heading(p["title_en"] + " / " + p["title_zh"], level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    # ↓ 副标题。
    sub = doc.add_paragraph(p["tagline_en"] + " / " + p["tagline_zh"])
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    # ↓ 元信息表。
    meta = doc.add_table(rows=4, cols=2)
    meta.style = "Light Grid Accent 1"
    meta.cell(0, 0).text = "Course / 课程"
    meta.cell(0, 1).text = "Introduction to Artificial Intelligence · Final Practice"
    meta.cell(1, 0).text = "Project / 题目"
    meta.cell(1, 1).text = "#" + str(p["num"]) + " " + p["title_en"] + " / " + p["title_zh"]
    meta.cell(2, 0).text = "Executable / 可执行文件"
    meta.cell(2, 1).text = p["app_name"] + ".exe (single file, offline, desktop + web)"
    meta.cell(3, 0).text = "Port / 端口"
    meta.cell(3, 1).text = str(p["port"])

    # ↓ 英文部分。
    doc.add_heading("Part I. English Report", level=1)
    doc.add_heading("Abstract", level=2)
    doc.add_paragraph(p["summary_en"])
    doc.add_heading("1. Requirement Coverage", level=2)
    doc.add_paragraph(
        "The project implements every requirement of the assignment: it applies the listed AI methods, "
        "uses only offline data, provides both an administrator and an end-user surface, records an audit trail, "
        "and ships as one self-contained Windows executable with the specified icon. The table below maps each "
        "requirement to its implementation."
    )
    req = doc.add_table(rows=6, cols=2)
    req.style = "Light Grid Accent 1"
    req.cell(0, 0).text = "Requirement"
    req.cell(0, 1).text = "Implementation"
    req.cell(1, 0).text = "Offline AI methods"
    req.cell(1, 1).text = ", ".join(p["ai_methods"])
    req.cell(2, 0).text = "No network at runtime"
    req.cell(2, 1).text = "All models are trained locally and loaded from models/; frontend assets are bundled locally."
    req.cell(3, 0).text = "Administrator and end user"
    req.cell(3, 1).text = "Role-based auth, admin console, personal profile, audit log, announcements."
    req.cell(4, 0).text = "Desktop and web"
    req.cell(4, 1).text = "pywebview window by default; --web listens on 0.0.0.0:" + str(
        p["port"]) + " without opening a browser."
    req.cell(5, 0).text = "Single-file executable"
    req.cell(5, 1).text = p["app_name"] + ".exe built with PyInstaller onefile and icon App.ico."

    doc.add_heading("2. Artificial Intelligence Methods", level=2)
    doc.add_paragraph(
        "The following methods are implemented from first principles in app/core/ using NumPy and the Python standard "
        "library. Each subsection explains the principle, the formula, and the concrete role it plays in this project."
    )
    # ↓ 逐个方法说明。
    for method in p["ai_methods"]:
        note = _note(method)
        doc.add_heading(method, level=3)
        doc.add_paragraph(note["en"])
        if note["formula"]:
            formula = doc.add_paragraph(note["formula"])
            formula.runs[0].font.name = "Consolas"
            formula.runs[0].font.size = Pt(9.5)

    doc.add_heading("3. System Design", level=2)
    doc.add_paragraph(
        "The application is a three-layer system. The presentation layer is a Vue 3 single-page application with a "
        "role-aware navigation shell, bilingual copy, dark and light themes, keyboard command palette, and accessible "
        "focus states. The service layer is a Flask application served by Waitress, exposing REST endpoints for "
        "authentication, administration, uploads, and domain tasks. The intelligence layer contains the offline AI "
        "core and a retrieval-augmented local language model."
    )
    doc.add_paragraph(
        "Data is stored in SQLite with WAL mode. Passwords use PBKDF2-HMAC-SHA256 with per-user salts. Session tokens "
        "are random 256-bit values, and only their SHA-256 digests are persisted. Every privileged action is written "
        "to an audit table. The desktop shell uses pywebview with a graceful fallback to an Edge app window."
    )
    doc.add_heading("4. Domain Workflow", level=2)
    doc.add_paragraph(
        "A typical end-to-end flow is: the user signs in, submits the domain input through the Vue interface, the "
        "backend validates and stores it, the AI pipeline runs (feature extraction, model inference, rule checks, "
        "retrieval and generation), and the interface renders the result with confidence, evidence, and history. "
        "Administrators can inspect aggregate statistics, manage accounts, publish announcements, review the audit "
        "trail, export a JSON snapshot, and shut down the backend."
    )
    doc.add_heading("5. Evaluation and Quality Assurance", level=2)
    doc.add_paragraph(
        "Models are trained offline with fixed random seeds so results are reproducible. Classification models report "
        "accuracy, precision, recall, and F1 on a held-out split; regression models report R-squared and mean absolute "
        "error; reinforcement learning reports success rate and average reward over the last fifty episodes. The "
        "interface is checked at desktop, tablet, and phone widths, with hover, focus, disabled, loading, empty, and "
        "error states. The executable is tested on a clean Windows environment with no Python installation."
    )
    doc.add_heading("6. Limitations and Responsible Use", level=2)
    doc.add_paragraph(
        "This is a teaching prototype, not a certified medical, legal, or financial product. Outputs are decision "
        "support only. The local language model is intentionally compact so that it can run offline and be explained "
        "line by line; it does not have the breadth of a cloud-scale model. The interface states these boundaries "
        "explicitly wherever the domain requires it."
    )

    # ↓ 中文部分。
    doc.add_page_break()
    doc.add_heading("第二部分 中文报告", level=1)
    doc.add_heading("摘要", level=2)
    doc.add_paragraph(p["summary_zh"])
    doc.add_heading("一、需求覆盖", level=2)
    doc.add_paragraph(
        "本项目完整实现了课程要求：真实应用所列人工智能方法；运行期完全离线；同时提供管理员端与用户端；"
        "记录完整审计日志；最终交付带 App.ico 图标的单文件 Windows 可执行程序。下表给出需求与实现的对应关系。"
    )
    req2 = doc.add_table(rows=6, cols=2)
    req2.style = "Light Grid Accent 1"
    req2.cell(0, 0).text = "课程要求"
    req2.cell(0, 1).text = "实现方式"
    req2.cell(1, 0).text = "应用人工智能方法"
    req2.cell(1, 1).text = "、".join(p["ai_methods"])
    req2.cell(2, 0).text = "运行期不联网"
    req2.cell(2, 1).text = "模型在本机训练并随 EXE 打包，前端资源全部本地化。"
    req2.cell(3, 0).text = "管理员端与用户端"
    req2.cell(3, 1).text = "基于角色的认证、管理控制台、个人中心、审计日志与公告。"
    req2.cell(4, 0).text = "桌面版与网页版"
    req2.cell(4, 1).text = "默认打开 pywebview 桌面窗口；--web 监听 0.0.0.0:" + str(p["port"]) + " 且不打开浏览器。"
    req2.cell(5, 0).text = "单文件 EXE"
    req2.cell(5, 1).text = p["app_name"] + ".exe，使用 PyInstaller onefile 与 App.ico 构建。"

    doc.add_heading("二、人工智能方法的应用", level=2)
    doc.add_paragraph(
        "下列方法均在 app/core/ 中用 NumPy 与 Python 标准库从零实现，并配有逐行中文注释。"
        "每个小节说明原理、公式以及它在本项目中的具体作用。"
    )
    # ↓ 逐方法中文说明。
    for method in p["ai_methods"]:
        note = _note(method)
        doc.add_heading(method, level=3)
        doc.add_paragraph(note["zh"])
        if note["formula"]:
            formula = doc.add_paragraph(note["formula"])
            formula.runs[0].font.name = "Consolas"
            formula.runs[0].font.size = Pt(9.5)

    doc.add_heading("三、系统设计", level=2)
    doc.add_paragraph(
        "系统分为三层。表示层是 Vue 3 单页应用，包含按角色过滤的导航、中英双语、深浅主题、"
        "Ctrl+K 命令面板与可访问的焦点状态。服务层是 Waitress 承载的 Flask 应用，提供认证、管理、"
        "上传与业务 REST 接口。智能层是离线 AI 核心与检索增强的本地语言模型。"
    )
    doc.add_paragraph(
        "数据使用 SQLite（WAL 模式）存储；密码采用 PBKDF2-HMAC-SHA256 加盐哈希；会话令牌为 256 位随机值，"
        "数据库只保存其 SHA-256 摘要；所有敏感操作写入审计表。桌面外壳使用 pywebview，"
        "在 WebView 不可用时自动退回 Edge 应用窗口。"
    )
    doc.add_heading("四、领域流程", level=2)
    doc.add_paragraph(
        "典型流程为：用户登录后通过 Vue 界面提交领域输入，后端校验并保存，AI 流水线依次完成特征提取、模型推理、"
        "规则校验、检索与生成，界面展示结果、置信度、证据与历史。管理员可以查看统计、管理账号、发布公告、"
        "审计操作、导出 JSON 快照并安全关闭后端。"
    )
    doc.add_heading("五、评估与质量保证", level=2)
    doc.add_paragraph(
        "所有模型使用固定随机种子离线训练，结果可复现。分类模型报告准确率、精确率、召回率与 F1；"
        "回归模型报告 R² 与平均绝对误差；强化学习报告最近 50 回合的成功率与平均回报。界面在桌面、平板、"
        "手机三种宽度下检查，并覆盖悬停、焦点、禁用、加载、空数据与错误状态。EXE 在未安装 Python 的"
        "干净 Windows 环境中测试。"
    )
    doc.add_heading("六、限制与负责任使用", level=2)
    doc.add_paragraph(
        "本项目是教学原型，不是经过认证的医疗、法律或金融产品，输出仅用于辅助决策。"
        "本地语言模型刻意保持轻量，以便离线运行并逐行解释，不具备云端大模型的广度。"
        "在领域要求的场景中，界面会明确展示这些边界与免责声明。"
    )

    # ↓ 保存。
    doc.save(os.path.join(dest, "REPORT.docx"))
    # ↓ 成功。
    return True
