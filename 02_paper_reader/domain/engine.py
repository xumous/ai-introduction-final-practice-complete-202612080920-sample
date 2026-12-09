# -*- coding: utf-8 -*-
"""domain/engine.py —— “学术论文阅读助手”的业务核心（算法 + 路由）。

项目的 AI 定位（对应《人工智能导论》课程要求）：
- TF-IDF：把每句话当成一篇“文档”，算出词的重要度，用于术语表与句子打分的加权；
- LSA（潜在语义分析）：对 TF-IDF 矩阵做主成分分析（PCA 近似 SVD），得到低维语义向量，
  使得“检索问题”与“论文句子”可以在语义空间里做余弦相似度比较；
- TextRank：把句子当节点、句子相似度当边，迭代 PageRank，得到抽取式摘要；
- BM25：经典概率检索模型，按词频、逆文档频率与长度归一化给句子打分；
- 朴素贝叶斯 + 线索词：把句子分类为“背景 / 目标 / 方法 / 实验 / 结果 / 局限 / 结论”，
  用于生成贡献列表、方法流程与局限清单；
- 模板化自然语言生成（NLG）：把上面这些结构化结果拼成双语摘要与解释，绝不编造论文内容。

设计原则：
1. 完全离线：不调用任何大模型 API，所有结论都能回溯到“第 N 句”的原文；
2. 引用可验证：问答的每个答案都带句子编号与原文，检索不到时明确回答“论文未提及”；
3. 中英双语：所有展示文案都成对给出 *_en / *_zh，前端按语言切换。

阅读顺序建议（也是本文件的结构）：
一、内置论文样例 → 二、文本解析（分节/分句）→ 三、特征与向量（TF-IDF / LSA）
→ 四、句子排序与分类（TextRank / 朴素贝叶斯）→ 五、七个结构化产物
→ 六、检索问答（BM25 + LSA）→ 七、Flask 路由。
"""

# ---------------------------------------------------------------------------
# 标准库与公共库导入
# ---------------------------------------------------------------------------
import hashlib  # 生成文本指纹，作为缓存键，避免重复做昂贵的 LSA 计算
import math  # 计算 log、exp 等数学函数
import re  # 正则：识别小节标题、线索词、中文同义词
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求/响应对象

from core.ai_logic import tokenize, split_sentences, tfidf_fit, cosine  # 复用的 NLP 基础算法
from core.mini_ai import naive_bayes_fit, naive_bayes_predict, pca_fit, mean, normalize, dot  # 分类与降维

# 蓝图对象：core/server.py 会把它挂到 /api 前缀下，因此真实路径是 /api/engine/...
bp = Blueprint("paper_reader_engine", __name__)

# ---------------------------------------------------------------------------
# 一、内置论文样例（自写，1000~1500 词英文，含摘要/方法/实验/局限）
# 说明：样例用于离线演示，不依赖任何外部下载；结构模仿真实 AI 论文的常见小节划分。
# ---------------------------------------------------------------------------
SAMPLE_TITLE = "AI-Newton: A Concept-Driven Physical Law Discovery System without Prior Physical Knowledge"  # 论文标题

SAMPLE_PAPER = """AI-Newton: A Concept-Driven Physical Law Discovery System without Prior Physical Knowledge

Abstract
Discovering the equations that govern a physical system directly from observation is a long-standing goal of artificial intelligence for science.
Most existing systems inject domain priors, such as the functional form of forces, conservation constraints, or a hand-built library of candidate terms.
Such priors make discovery faster, but they also restrict the system to rediscovering laws that physicists already know.
We present AI-Newton, a concept-driven system that recovers interpretable laws from raw trajectory data without any prior physical knowledge.
AI-Newton represents observations as a concept graph, searches over a compact set of algebraic operators, and guides the search with a symbolic policy that is learned from self-generated experiments.
On three benchmark families - damped oscillators, two-body gravitation, and coupled heat transfer - AI-Newton recovers the governing equations with a median relative error of 1.8 percent.
The system rediscovers the inverse-square law from 400 noisy trajectories in 26 minutes on a single CPU core.
An ablation study shows that concept abstraction, and not the search budget, accounts for most of the improvement.
The system fails when the data contain unobserved degrees of freedom, a limitation that we analyse and outline as future work.

1 Introduction
Physics has always advanced by turning measurements into equations.
Kepler summarised decades of astronomical tables into three laws of planetary motion, and Newton then explained those laws with a single force relation.
The step from data to law is normally performed by a human who already knows which quantities matter and which functional forms are plausible.
The central difficulty is that the space of possible equations is enormous, while the data are finite and noisy.
Existing equation discovery systems reduce this difficulty with prior physical knowledge.
Some systems assume that the governing equation is a sparse linear combination of a fixed library of terms.
Others encode symmetries, conservation laws, or the known form of the force.
We argue that a discovery system should instead build its own abstractions from the data, and only then search for equations over those abstractions.
We introduce AI-Newton, which constructs a concept graph from observed trajectories, proposes candidate relations between concepts with a learned symbolic policy, and keeps the simplest relation that explains the data.
Our contributions are threefold: a representation that turns raw trajectories into discrete concepts, a search procedure that learns which operator to apply next, and an evaluation protocol that measures recovery of the exact functional form rather than one-step prediction error.
We show that the system recovers the inverse-square law, the damped oscillator equation, and a coupled heat transfer relation from noisy observations alone.

2 Related Work
Equation discovery has a long history in scientific machine learning.
Sparse regression methods fit a linear combination of candidate terms and use a sparsity penalty to select a small subset.
They are fast and interpretable, but the candidate library is supplied by a human and bounds what can be found.
Symbolic regression searches over expression trees with genetic programming or reinforcement learning.
Neural systems learn a differentiable surrogate of the dynamics and then attempt to distil it into an equation.
Distillation is powerful, but the distilled equation is only as good as the surrogate, and the mapping from network weights to symbols is often unstable.
Our work differs from all of the above in one respect: the operator set is small and fixed, while the concepts that the operators act on are learned from data.
This separation keeps the search tractable without telling the system what a force is.

3 Method
AI-Newton operates in three stages: concept construction, relation proposal, and model selection.
In the concept construction stage we segment each trajectory into windows of equal duration and summarise every window with a vector of measured positions and velocities.
We cluster the window vectors with k-means and treat each cluster centre as a discrete concept, so that a trajectory becomes a sequence of concept tokens.
The number of concepts is chosen by a silhouette criterion rather than fixed in advance.
In the relation proposal stage a policy network observes the current concept sequence and proposes an algebraic operator from a compact library.
The library contains addition, multiplication, division, squaring, square root, and time differentiation, and nothing else.
The policy is a two-layer perceptron that is trained with policy gradient updates, where the reward is the negative description length of the resulting equation.
Self-generated experiments provide the training signal: the system simulates simple systems with known equations, hides the equations, and rewards proposals that lead to compact and accurate recoveries.
We deliberately avoid a reward for matching a known physical form, because that would reintroduce the prior knowledge we want to remove.
In the model selection stage every proposed relation is fitted to the data by least squares on the observed windows.
We score a candidate equation by its description length, which is the number of symbols plus the number of bits needed to encode the residuals.
The search keeps a beam of eight candidates and stops when the best description length has not improved for three rounds.
To make the procedure robust to noise we smooth the estimated velocities with a Savitzky-Golay filter before differentiation, and we repeat the whole search on five bootstrap samples and keep the equation that appears most often.
The final output is a ranked list of equations, each with the concepts it relates and the residual error on held-out trajectories.

4 Experiments
We evaluate AI-Newton on three benchmark families.
The damped oscillator family contains 120 trajectories generated with random damping ratios and random initial amplitudes.
The two-body gravitation family contains 400 trajectories of a small body around a heavy body, with Gaussian noise of two percent added to positions.
The coupled heat transfer family contains 80 trajectories of two bodies exchanging heat, generated from a linear relaxation model.
We compare against three baselines: sparse regression with a polynomial library, genetic-programming symbolic regression, and a neural surrogate with post-hoc distillation.
All methods receive exactly the same observations, the same noise level, and the same wall-clock budget of 30 minutes on one CPU core.
We measure the median relative error between the recovered right-hand side and the true one, and the exact recovery rate, defined as the fraction of runs whose recovered equation has the same functional form after algebraic simplification.

5 Results
AI-Newton recovers the inverse-square law with a median relative error of 1.8 percent and an exact recovery rate of 82 percent.
Sparse regression reaches a lower error on the gravitation family, 1.1 percent, but only when the true term is inside its library.
On the heat transfer family the sparse baseline fails completely, because the correct relation needs a ratio of differences that its library does not contain.
Genetic programming recovers the correct form in 54 percent of runs but needs four times more wall-clock time.
The neural surrogate fits the trajectories accurately yet distils to the correct form in only 31 percent of runs, which confirms that good prediction does not imply a correct law.
The ablation study is the most informative result.
Removing concept abstraction and searching directly over raw variables drops the exact recovery rate from 82 percent to 24 percent.
Reducing the search budget by a factor of four lowers the rate only to 74 percent, so the learned policy and the concept representation matter far more than raw compute.
Replacing the learned policy with uniform random proposals costs 11 percentage points, which shows that the policy contributes but is not the main ingredient.
The system is stable across noise levels up to five percent, and its accuracy degrades gracefully beyond that point.

6 Limitations and Future Work
The most important limitation is that AI-Newton assumes all relevant degrees of freedom are observed.
When a hidden variable influences the trajectory, the concept graph absorbs its effect into the visible concepts and the recovered equation is systematically biased.
We observed this failure on a three-body configuration in which one mass was omitted from the input.
A second limitation is computational: the description-length score must be recomputed for every candidate, and the cost grows with the number of concepts.
A third limitation concerns interpretability: the concepts are cluster centres, so their physical meaning must be assigned by a human after discovery.
Future work will extend the concept graph with a latent node that can stand for an unobserved quantity, and will replace the beam search with a learned value function to reduce the number of scored candidates.
We also plan to test the system on real laboratory data, where noise is correlated and calibration errors are common.

7 Conclusion
We presented AI-Newton, a system that discovers physical laws from trajectories without prior physical knowledge.
By separating a small fixed operator set from data-driven concepts, the system keeps symbolic search tractable while avoiding hand-built term libraries.
Experiments on three benchmark families show that the approach recovers familiar laws and that concept abstraction, rather than search budget, drives the improvement.
"""  # 样例论文结束

# 小节标题的规范名映射：把 “3 Method”“methods”“approach” 等统一成展示用的名字。
SECTION_ALIASES = {  # 字典：小写标题 → 规范名
    "abstract": "Abstract",  # 摘要
    "introduction": "Introduction",  # 引言
    "related work": "Related Work",  # 相关工作
    "method": "Method", "methods": "Method", "approach": "Method",  # 方法（多种写法）
    "experiment": "Experiments", "experiments": "Experiments",  # 实验
    "evaluation": "Experiments",  # 评估并入实验
    "result": "Results", "results": "Results",  # 结果
    "discussion": "Discussion",  # 讨论
    "limitation": "Limitations", "limitations": "Limitations",  # 局限
    "limitations and future work": "Limitations",  # 局限与未来工作
    "future work": "Limitations",  # 未来工作并入局限
    "conclusion": "Conclusion", "conclusions": "Conclusion",  # 结论
    "references": "References", "appendix": "Appendix",  # 参考文献 / 附录
}  # 映射结束

# 小节名的中文翻译：前端展示与中文文案生成都要用。
SECTION_ZH = {  # 字典：规范名 → 中文
    "Abstract": "摘要", "Introduction": "引言", "Related Work": "相关工作",  # 前三个
    "Method": "方法", "Experiments": "实验", "Results": "结果",  # 中间三个
    "Discussion": "讨论", "Limitations": "局限与未来工作", "Conclusion": "结论",  # 后三个
    "References": "参考文献", "Appendix": "附录",  # 附加
}  # 结束

# 术语表词典：把论文里的高频术语翻译成中文并给出双语释义（离线内置，保证不联网）。
GLOSSARY = {  # 键为英文术语（小写）
    "concept": ("概念", "A discrete abstraction built from data, used as the unit that equations relate.",
                "从数据中抽象出的离散单元，是方程所关联的对象。"),  # 概念
    "concept graph": ("概念图", "A graph whose nodes are learned concepts and whose edges are candidate relations.",
                      "节点是学习到的概念、边是候选关系的图结构。"),  # 概念图
    "symbolic regression": ("符号回归", "Searching over mathematical expressions rather than numeric parameters.",
                            "在数学表达式空间中搜索，而不是只拟合数值参数。"),  # 符号回归
    "sparse regression": ("稀疏回归", "Fitting a linear combination of candidate terms with a sparsity penalty.",
                          "在候选项上做带稀疏惩罚的线性拟合。"),  # 稀疏回归
    "prior": ("先验", "Knowledge injected before seeing the data, which biases what can be discovered.",
              "在看到数据之前注入的知识，会限制可被发现的范围。"),  # 先验
    "prior physical knowledge": ("物理先验知识", "Assumptions such as known force forms or conservation laws.",
                                 "诸如已知力的形式或守恒律这样的假设。"),  # 物理先验
    "trajectory": ("轨迹", "A time series of states produced by a dynamical system.", "动力系统产生的状态时间序列。"),
    # 轨迹
    "equation": ("方程", "A mathematical relation that predicts how quantities change.", "描述各量如何变化的数学关系。"),
    # 方程
    "operator": (
        "算子", "A primitive operation such as addition, multiplication or differentiation.",
        "加法、乘法、微分等基本运算。"),
    # 算子
    "policy": ("策略", "A function that chooses the next action, here the next operator to apply.",
               "选择下一步动作的函数，这里指选择下一个算子。"),  # 策略
    "policy gradient": ("策略梯度", "A reinforcement-learning rule that increases the probability of rewarded actions.",
                        "提高被奖励动作概率的强化学习规则。"),  # 策略梯度
    "reward": (
        "奖励", "A scalar signal that tells the learner how good an action was.", "告诉学习器某个动作好坏的标量信号。"),
    # 奖励
    "description length": (
        "描述长度", "The number of bits needed to encode a model plus its residuals.", "编码模型及其残差所需的比特数。"),
    # 描述长度
    "ablation study": (
        "消融实验", "Removing one component at a time to measure its contribution.", "逐个去掉组件以衡量其贡献。"),
    # 消融实验
    "benchmark": (
        "基准测试", "A standard dataset and protocol used to compare methods.", "用于比较方法的标准数据集与流程。"),
    # 基准测试
    "baseline": ("基线方法", "A reference method that a new method is compared against.", "用于对照的参考方法。"),  # 基线
    "inverse-square law": (
        "平方反比定律", "The gravitational force decreases with the square of distance.", "引力随距离的平方衰减。"),
    # 平方反比定律
    "damped oscillator": (
        "阻尼振子", "A spring-mass system whose amplitude decays over time.", "振幅随时间衰减的弹簧振子系统。"),  # 阻尼振子
    "degrees of freedom": (
        "自由度", "The independent quantities needed to describe a system's state.", "描述系统状态所需的独立变量个数。"),
    # 自由度
    "noise": ("噪声", "Random measurement error added to observations.", "观测中叠加的随机测量误差。"),  # 噪声
    "median relative error": (
        "中位相对误差", "The median of |prediction - truth| / |truth| over runs.",
        "多次运行中预测与真值相对误差的中位数。"),
    # 相对误差
    "exact recovery rate": (
        "精确恢复率", "The fraction of runs that recover the correct functional form.",
        "恢复出正确函数形式的运行比例。"),
    # 精确恢复率
    "generalisation": (
        "泛化", "Accuracy on conditions that were not used for fitting.", "在未参与拟合的条件上的准确度。"),  # 泛化
    "surrogate": (
        "代理模型", "A learned model that mimics the behaviour of the real system.", "模仿真实系统行为的学习模型。"),
    # 代理模型
    "distillation": (
        "蒸馏", "Converting a learned model into a simpler symbolic form.", "把学习到的模型转成更简单的符号形式。"),
    # 蒸馏
    "k-means": ("K 均值聚类", "A clustering algorithm that assigns points to the nearest centre.",
                "把样本分配到最近中心的聚类算法。"),  # K 均值
    "silhouette": ("轮廓系数", "A clustering quality measure based on within- and between-cluster distances.",
                   "基于簇内与簇间距离的聚类质量指标。"),  # 轮廓系数
    "least squares": (
        "最小二乘", "Choosing parameters that minimise the squared residual.", "让残差平方和最小的参数选择方法。"),
    # 最小二乘
    "bootstrap": (
        "自助重采样", "Resampling the data with replacement to estimate stability.", "有放回重采样以估计结果稳定性。"),
    # 自助法
    "beam search": (
        "束搜索", "Keeping the best k partial candidates at every step.", "每一步只保留最好的 k 个部分候选。"),  # 束搜索
    "finite difference": ("有限差分", "Estimating a derivative from nearby samples.", "用相邻采样点估计导数。"),  # 有限差分
    "hidden variable": (
        "隐变量", "A quantity that influences observations but is not measured.", "影响观测但未被测量的量。"),  # 隐变量
    "latent node": ("隐节点", "A graph node that represents an unobserved quantity.", "表示未观测量的图节点。"),  # 隐节点
    "cluster centre": ("聚类中心", "The representative point of a cluster of observations.", "一簇观测的代表点。"),
    # 聚类中心
    "robustness": (
        "鲁棒性", "The ability to keep working when data are noisy or incomplete.",
        "数据有噪声或不完整时仍能工作的能力。"),
    # 鲁棒性
    "interpretability": (
        "可解释性", "How easily a human can understand why a model made a decision.",
        "人类理解模型决策原因的难易程度。"),
    # 可解释性
    "reinforcement learning": (
        "强化学习", "Learning actions from reward signals through trial and error.", "通过试错与奖励信号学习动作。"),
    # 强化学习
    "neural network": (
        "神经网络", "A stack of differentiable layers trained by gradient descent.", "由梯度下降训练的可微分层堆叠。"),
    # 神经网络
    "representation": ("表示", "The way data are encoded before a model processes them.", "数据进入模型前的编码方式。"),
    # 表示
    "conservation law": (
        "守恒律", "A quantity that stays constant during the evolution of a system.", "在系统演化过程中保持不变的量。"),
    # 守恒律
    "symmetry": ("对称性", "A transformation that leaves the system unchanged.", "使系统保持不变的变换。"),  # 对称性
    "calibration error": (
        "标定误差", "Systematic error caused by imperfect sensor calibration.", "传感器标定不完善造成的系统误差。"),
    # 标定误差
    "held-out": ("留出", "Data kept aside and not used during fitting.", "拟合时留出、不参与训练的数据。"),  # 留出
}  # 术语词典结束

# 句子角色：七类，覆盖论文的论证结构。值为双语显示名。
ROLES = {  # 角色字典
    "background": ("Background", "背景"),  # 领域背景 / 已知事实
    "objective": ("Goal / claim", "目标与主张"),  # 论文要解决的问题与主张
    "method": ("Method", "方法"),  # 做法与技术细节
    "experiment": ("Experiment setup", "实验设置"),  # 数据、基线、指标
    "result": ("Result", "结果"),  # 数值结果与发现
    "limitation": ("Limitation", "局限"),  # 局限与风险
    "conclusion": ("Conclusion", "结论"),  # 总结与展望
}  # 结束

# 角色线索词：正则在句子上匹配，命中就加分（对数空间），与朴素贝叶斯互补。
ROLE_CUES = {  # 字典：角色 → 线索正则列表
    "background": [r"\b(has always|long-standing|recent years|existing|prior work|history|traditionally)\b",
                   r"^(physics|science|modern)\b"],  # 背景
    "objective": [r"\bwe (present|propose|introduce|argue|ask|aim|address)\b",
                  r"\b(this paper|our contributions|contribution)\b", r"\bwhether\b"],  # 目标
    "method": [r"\bwe (construct|build|cluster|compute|search|score|train|smooth|repeat|segment|summarise|estimate)\b",
               r"\bstage\b", r"\bpolicy\b", r"\blibrary\b"],  # 方法
    "experiment": [r"\b(dataset|benchmark|baseline|trajectories|noise level|wall-clock|metric|repeated|seeds?)\b",
                   r"\bwe (evaluate|compare|measure|report)\b"],  # 实验
    "result": [r"\b(reach|reaches|achiev|recover|improv|drops?|lowers?|costs?|shows?|stable|degrades?)\b",
               r"\bpercent\b", r"\bpoints?\b"],  # 结果
    "limitation": [r"\b(limitation|fail|fails|assumes|bias|hidden|unobserved|cannot|only as good)\b",
                   r"\bfuture work\b"],  # 局限
    "conclusion": [r"\b(conclude|in summary|we believe|we presented|overall)\b"],  # 结论
}  # 结束

# 朴素贝叶斯的训练语料：每个角色给若干条“典型句子”，用它的分词结果做监督信号。
ROLE_TRAINING = [  # (句子, 角色) 列表
    ("Physics has always advanced by turning measurements into equations", "background"),  # 背景
    ("Existing systems reduce this difficulty with prior physical knowledge", "background"),  # 背景
    ("Equation discovery has a long history in scientific machine learning", "background"),  # 背景
    ("Recent years have seen growing interest in learned surrogates", "background"),  # 背景
    ("We present a concept-driven system that recovers interpretable laws", "objective"),  # 目标
    ("We argue that a discovery system should build its own abstractions", "objective"),  # 目标
    ("This paper asks whether such a system can recover familiar laws", "objective"),  # 目标
    ("Our contributions are threefold", "objective"),  # 目标
    ("We construct a concept graph from observed trajectories", "method"),  # 方法
    ("We cluster the window vectors and treat each centre as a concept", "method"),  # 方法
    ("The policy is trained with policy gradient updates", "method"),  # 方法
    ("We score a candidate equation by its description length", "method"),  # 方法
    ("We evaluate the system on three benchmark families", "experiment"),  # 实验
    ("All methods receive the same observations and the same budget", "experiment"),  # 实验
    ("We measure the median relative error on held-out conditions", "experiment"),  # 实验
    ("Each configuration is repeated ten times with different seeds", "experiment"),  # 实验
    ("The system recovers the inverse-square law with a median error of 1.8 percent", "result"),  # 结果
    ("The exact recovery rate drops from 82 percent to 24 percent", "result"),  # 结果
    ("Reducing the search budget lowers the rate only to 74 percent", "result"),  # 结果
    ("The system is stable across noise levels up to five percent", "result"),  # 结果
    ("The most important limitation is that all degrees of freedom must be observed", "limitation"),  # 局限
    ("The system fails when a hidden variable influences the trajectory", "limitation"),  # 局限
    ("A second limitation is computational", "limitation"),  # 局限
    ("Future work will extend the concept graph with a latent node", "limitation"),  # 局限
    ("We presented a system that discovers laws from trajectories", "conclusion"),  # 结论
    ("In summary, learned abstractions keep symbolic search tractable", "conclusion"),  # 结论
    ("We believe that learned abstractions are a practical route", "conclusion"),  # 结论
    ("Overall, the approach recovers familiar laws without priors", "conclusion"),  # 结论
]  # 语料结束

# 训练一次即可，模块加载时完成（几十毫秒），后续每次请求直接复用。
ROLE_MODEL = naive_bayes_fit([tokenize(s) for s, _ in ROLE_TRAINING],  # 文档 = 句子分词
                             [r for _, r in ROLE_TRAINING])  # 标签 = 角色

# 中文提问 → 英文关键词的桥接表：论文是英文，但用户可能用中文提问，这里做最小同义扩展。
QUERY_BRIDGE = {  # 字典：中文词 → 英文词
    "方法": "method", "办法": "method", "模型": "model", "系统": "system",  # 方法 / 模型
    "实验": "experiment", "数据": "data", "数据集": "dataset", "基准": "benchmark",  # 实验 / 数据
    "结果": "result", "精度": "accuracy", "误差": "error", "性能": "performance",  # 结果
    "局限": "limitation", "缺点": "limitation", "不足": "limitation", "未来": "future",  # 局限
    "贡献": "contribution", "创新": "novel", "结论": "conclusion",  # 贡献 / 结论
    "训练": "training", "策略": "policy", "算子": "operator", "概念": "concept",  # 方法细节
    "噪声": "noise", "轨迹": "trajectory", "方程": "equation", "定律": "law",  # 物理
    "基线": "baseline", "消融": "ablation", "为什么": "why", "怎么": "how",  # 其它
    "什么": "what", "对比": "compare", "时间": "time", "算力": "compute",  # 其它
}  # 桥接表结束


# ---------------------------------------------------------------------------
# 二、文本解析：分节 + 分句
# ---------------------------------------------------------------------------
def _strip_numbering(line):  # 去掉小节标题前的编号
    """把 '3 Method' / '2.1 Datasets' 变成 'Method' / 'Datasets'，便于查别名表。"""
    return re.sub(r"^[\s\d.、]+", "", line.strip())  # 只删前导数字、点号与空白


def _heading_name(line):  # 判断一行是否是小节标题
    """是小节标题则返回规范名，否则返回 None。"""
    text = line.strip()  # 去首尾空白
    if not text or len(text) > 70:  # 空行或过长（标题不会太长）
        return None  # 不是标题
    if text.endswith(".") and not text.lower().startswith("abstract"):  # 以句号结尾说明是正文
        return None  # 不是标题
    bare = _strip_numbering(text)  # 去掉编号
    key = bare.lower().strip(" :：")  # 统一小写并去冒号
    if key in SECTION_ALIASES:  # 命中别名表
        return SECTION_ALIASES[key]  # 返回规范名
    if len(bare.split()) <= 6 and bare[:1].isupper() and text != bare:  # “3 某某方法”这类带编号的短行
        return bare  # 当作自定义小节名
    return None  # 其它都不是标题


def parse_paper(text):  # 解析论文全文
    """返回 {"title","sections","sentences","words"}。

    sentences 是全局编号的列表（从 1 开始），每个元素保存：编号、所属小节、原文、分词结果。
    所有后续算法都以“句子编号”为引用单位，保证结论可回溯。
    """
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n")  # 统一换行符，避免 Windows/macOS 差异
    lines = raw.split("\n")  # 按行切分，便于识别标题
    title = SAMPLE_TITLE  # 默认标题（用户粘贴自定义文本时可能没有标题）
    sections = []  # 小节列表：[{"name","text"}]
    current = {"name": "Abstract", "text": ""}  # 当前小节（默认从摘要开始）
    first_content = True  # 标记是否还在文件开头
    for line in lines:  # 逐行扫描
        stripped = line.strip()  # 去空白
        if not stripped:  # 空行
            if current["text"]:  # 已有内容时补一个空格，防止句子粘连
                current["text"] += " "  # 补空格
            continue  # 处理下一行
        if first_content and (":" in stripped and len(stripped) < 200) and not stripped.endswith(
                "."):  # 第一行常常是“标题: 副标题”
            title = stripped  # 记录标题
            first_content = False  # 标题只可能是第一行
            continue  # 跳过标题行
        name = _heading_name(stripped)  # 尝试识别小节标题
        if name:  # 是标题
            if current["text"].strip():  # 上一节有内容才落库
                sections.append(current)  # 保存上一节
            current = {"name": name, "text": ""}  # 开启新的一节
            first_content = False  # 已经处理过标题
            continue  # 继续下一行
        first_content = False  # 正文出现了
        current["text"] += (" " if current["text"] else "") + stripped  # 追加正文，句间用空格分隔
    if current["text"].strip():  # 收尾：最后一节
        sections.append(current)  # 保存
    if not sections:  # 极端兜底：整段文本没有可识别标题
        sections = [{"name": "Abstract", "text": raw.strip()}]  # 全部当成摘要
    sentences = []  # 全局句子表
    for section in sections:  # 遍历每一节
        for sent in split_sentences(section["text"]):  # 用公共分词器切句
            text_s = sent.strip()  # 去空白
            if len(text_s) < 12:  # 过短的碎片（如 “et al.”）丢弃
                continue  # 跳过
            sentences.append({  # 记录一句
                "id": len(sentences) + 1,  # 全局编号从 1 开始
                "section": section["name"],  # 所属小节
                "text": text_s,  # 原文
                "tokens": tokenize(text_s),  # 分词结果（后面多处复用）
            })  # 结束
    return {  # 返回解析结果
        "title": title,  # 标题
        "sections": [{"name": s["name"], "words": len(s["text"].split()), "sentences": len(split_sentences(s["text"]))}
                     for s in sections],  # 小节概览
        "sentences": sentences,  # 句子表
        "words": len(raw.split()),  # 词数
    }  # 结束


# ---------------------------------------------------------------------------
# 三、TF-IDF 与 LSA：词重要度 + 低维语义空间
# ---------------------------------------------------------------------------
def _sentence_docs(sentences):  # 把句子变成“文档”
    """返回句子文本列表，作为 TF-IDF 的语料（每句一篇文档）。"""
    return [s["text"] for s in sentences]  # 直接取原文


def tfidf_table(sentences):  # 计算全句 TF-IDF 表
    """返回 {"model","term_weights","keywords","sent_score"}。

    - model：core.ai_logic.tfidf_fit 的训练结果（词表、IDF、归一化句向量）；
    - term_weights：每个词在整个语料中的累计权重（Σ tf×idf），用于术语表排序；
    - keywords：按权重降序的 [(词, 权重, 出现句数)]；
    - sent_score：每句的信息量（归一化前向量各分量之和），用作“重要性”的底分。
    """
    docs = _sentence_docs(sentences)  # 取句子文本
    model = tfidf_fit(docs)  # 训练 TF-IDF（含 IDF 与 L2 归一化向量）
    vocab = model["vocab"]  # 词表
    idf = model["idf"]  # IDF 表
    term_weights = {w: 0.0 for w in vocab}  # 累计权重容器
    df = {w: 0 for w in vocab}  # 文档频率（出现该词的句子数）
    sent_score = []  # 每句信息量
    for idx, toks in enumerate(model["token_docs"]):  # 遍历每句的分词
        tf = {}  # 词频表
        for tok in toks:  # 统计词频
            tf[tok] = tf.get(tok, 0) + 1  # 累加
        total = 0.0  # 该句的加权词数
        for w, c in tf.items():  # 遍历该句的词
            weight = c * idf.get(w, 1.0)  # TF × IDF
            term_weights[w] += weight  # 累计到全局
            total += weight  # 累计到该句
            df[w] += 1  # 文档频率加一
        sent_score.append(total)  # 保存该句信息量
    max_w = max(term_weights.values()) if term_weights else 1.0  # 归一化基准
    keywords = []  # 关键词列表
    for w, weight in term_weights.items():  # 遍历词表
        if len(w) < 4:  # 太短的词通常是虚词或缩写，过滤
            continue  # 跳过
        if re.fullmatch(r"[\d._]+", w):  # 纯数字词过滤
            continue  # 跳过
        keywords.append((w, round(weight / max_w, 4), df[w]))  # 归一化权重 + 出现句数
    keywords.sort(key=lambda t: (-t[1], -t[2], t[0]))  # 权重降序，同权按出现次数
    return {"model": model, "term_weights": term_weights, "keywords": keywords, "sent_score": sent_score}  # 返回


def build_lsa(sentences, tfidf, top_terms=90, k=3):  # 构建 LSA 语义空间
    """返回 {"terms","matrix","pca","explained","vectors"}。

    为什么只取 top_terms 个词：LSA 要对词维协方差矩阵做特征分解，维度等于词表大小；
    PCA 的时间复杂度近似 O(维数³)，全词表（上千维）会慢到无法交互，因此先用 TF-IDF
    权重筛出最具信息量的 90 个词作为特征维，既保留语义又保证响应速度。
    """
    terms = [w for w, _weight, _df in tfidf["keywords"][:top_terms]]  # 取权重最高的若干词作为特征维
    idf = tfidf["model"]["idf"]  # 复用 IDF
    matrix = []  # 句子 × 词 的特征矩阵
    for sent in sentences:  # 遍历句子
        tf = {}  # 词频
        for tok in sent["tokens"]:  # 统计
            tf[tok] = tf.get(tok, 0) + 1  # 累加
        row = [tf.get(w, 0) * idf.get(w, 1.0) for w in terms]  # 只保留入选的 90 维
        matrix.append(normalize(row))  # L2 归一化，减小句子长度差异
    if not matrix or not terms:  # 空语料兜底
        return {"terms": [], "matrix": [], "pca": None, "explained": [], "vectors": []}  # 返回空模型
    pca = pca_fit(matrix, n_components=min(k, len(terms)))  # PCA 近似 SVD，得到主成分
    return {  # 返回模型
        "terms": terms,  # 特征词
        "matrix": matrix,  # 原始特征矩阵
        "pca": pca,  # PCA 参数（mean/components）
        "explained": [round(r, 4) for r in pca["explained_ratio"]],  # 各主成分解释方差比例
        "vectors": pca["projected"],  # 每句的低维语义向量
    }  # 结束


def project_query(lsa, text):  # 把新文本投影到 LSA 空间
    """返回低维向量；模型为空或查询词全部不在词表内时返回空列表（表示无语义信号）。"""
    if not lsa or not lsa["terms"] or not lsa["pca"]:  # 没有模型
        return []  # 返回空
    tf = {}  # 词频
    for tok in tokenize(text):  # 对查询分词
        tf[tok] = tf.get(tok, 0) + 1  # 累加
    if not any(w in tf for w in lsa["terms"]):  # 查询词与论文词表完全无交集
        return []  # 返回空，避免“零向量中心化后仍与非零余弦”的假阳性
    vec = [tf.get(w, 0) * 1.0 for w in lsa["terms"]]  # 组成与特征维对齐的向量
    vec = normalize(vec)  # 归一化
    centered = [vec[i] - lsa["pca"]["mean"][i] for i in range(len(vec))]  # 用训练均值中心化（与 PCA 一致）
    return [dot(centered, comp) for comp in lsa["pca"]["components"]]  # 投影到各主成分


# ---------------------------------------------------------------------------
# 四、句子排序（TextRank）与角色分类（朴素贝叶斯 + 线索词）
# ---------------------------------------------------------------------------
def _jaccard(a_tokens, b_tokens):  # 两个句子的词集合相似度
    """Jaccard = 交集 / 并集；空集合返回 0。"""
    sa, sb = set(a_tokens), set(b_tokens)  # 转成集合
    if not sa or not sb:  # 有一方为空
        return 0.0  # 无相似度
    return len(sa & sb) / float(len(sa | sb))  # 交集除以并集


def textrank_scores(sentences, iterations=30, damping=0.85):  # TextRank 句子打分
    """把句子当节点、相似度当边，迭代 PageRank；返回每句的分数（已归一化到 0~1）。

    与 core.ai_logic.textrank_summarize 的思路一致，区别是本函数保留“句子下标”，
    这样摘要、贡献、金句都能引用具体的句子编号。
    """
    n = len(sentences)  # 句子数
    if n == 0:  # 空输入
        return []  # 返回空
    if n == 1:  # 只有一句
        return [1.0]  # 它本身就是最重要的
    sim = [[0.0] * n for _ in range(n)]  # 相似度矩阵
    for i in range(n):  # 两两计算
        for j in range(i + 1, n):  # 上三角
            s = _jaccard(sentences[i]["tokens"], sentences[j]["tokens"])  # Jaccard 相似度
            sim[i][j] = s  # 对称写入
            sim[j][i] = s  # 对称写入
    weights = [sum(row) or 1e-9 for row in sim]  # 每个节点的出边权重和
    scores = [1.0] * n  # 初始分数相同
    for _ in range(iterations):  # 迭代
        new_scores = []  # 新一轮分数
        for i in range(n):  # 每个节点
            total = 0.0  # 累加他人贡献
            for j in range(n):  # 遍历所有节点
                if i == j or sim[j][i] == 0:  # 跳过自身与无边
                    continue  # 继续
                total += sim[j][i] / weights[j] * scores[j]  # 按边权比例传递分数
            new_scores.append((1 - damping) + damping * total)  # 阻尼系数防止悬挂节点
        scores = new_scores  # 更新
    top = max(scores) or 1.0  # 归一化基准
    return [round(s / top, 4) for s in scores]  # 返回 0~1 分数


def classify_role(sentence, nb_model=ROLE_MODEL):  # 给句子打角色标签
    """返回 (角色 id, 各角色概率字典, 命中的线索词列表)。

    做法：朴素贝叶斯的对数得分 + 线索词加分 + 小节先验，取最大者。
    三个信号互补：NB 看整体用词，线索词看显式措辞，小节先验看论文结构位置。
    """
    _label, log_scores = naive_bayes_predict(nb_model, sentence["tokens"])  # 朴素贝叶斯对数得分
    scores = dict(log_scores)  # 复制一份，准备加偏置
    hits = []  # 命中的线索词（用于解释）
    for role, patterns in ROLE_CUES.items():  # 遍历每个角色的线索正则
        for pattern in patterns:  # 遍历该角色的模式
            if re.search(pattern, sentence["text"], re.I):  # 命中
                scores[role] = scores.get(role, 0.0) + 4.0  # 对数空间加 4（约 e^4 倍）
                hits.append(pattern)  # 记录命中
    prior = {  # 小节先验：结构位置对角色有强提示
        "Abstract": {"objective": 2.0, "result": 2.0},  # 摘要多为主张与结果
        "Introduction": {"background": 2.5, "objective": 1.5},  # 引言多为背景与目标
        "Related Work": {"background": 2.5},  # 相关工作多为背景
        "Method": {"method": 3.0},  # 方法节多为方法
        "Experiments": {"experiment": 3.0},  # 实验节多为实验设置
        "Results": {"result": 3.0},  # 结果节多为结果
        "Limitations": {"limitation": 3.0},  # 局限节多为局限
        "Conclusion": {"conclusion": 3.0},  # 结论节多为结论
        "Discussion": {"result": 1.0, "limitation": 1.0},  # 讨论介于两者
    }.get(sentence["section"], {})  # 取出本节先验
    for role, bonus in prior.items():  # 加先验
        scores[role] = scores.get(role, 0.0) + bonus  # 对数空间加偏置
    best = max(scores, key=scores.get)  # 取最高分的角色
    exps = {r: math.exp(v - max(scores.values())) for r, v in scores.items()}  # 减去最大值再取指数，防溢出
    total = sum(exps.values()) or 1.0  # 归一化分母
    probs = {r: round(v / total, 4) for r, v in exps.items()}  # 概率分布
    return best, probs, hits  # 返回


# ---------------------------------------------------------------------------
# 五、七个结构化产物：摘要、贡献、流程、术语、思维导图、局限、金句
# ---------------------------------------------------------------------------
def _pick(sentences, section=None, role=None, contains=None, limit=3):  # 按条件挑句子（保持原文顺序）
    """辅助函数：section 过滤小节，role 过滤角色，contains 匹配正则。"""
    out = []  # 结果容器
    for s in sentences:  # 遍历句子
        if section and s["section"] != section:  # 小节不符
            continue  # 跳过
        if role and s["role"] != role:  # 角色不符
            continue  # 跳过
        if contains and not re.search(contains, s["text"], re.I):  # 正则不符
            continue  # 跳过
        out.append(s)  # 收录
        if len(out) >= limit:  # 够数就停
            break  # 结束
    return out  # 返回


def _short(text, limit=260):  # 截断过长句子（展示用）
    """超过 limit 字符时截断并加省略号，避免界面被超长句撑破。"""
    return text if len(text) <= limit else text[:limit].rstrip() + "..."  # 截断


def make_summaries(sentences, scores, title):  # 生成一句话总结 + 入门版 / 专家版摘要
    """返回 dict：one_liner / beginner / expert（均为 *_en 与 *_zh 成对）。"""
    abstract = [s for s in sentences if s["section"] == "Abstract"] or sentences[:3]  # 摘要句（没有摘要节时用前三句）
    ranked = sorted(abstract, key=lambda s: scores[s["id"] - 1], reverse=True)  # 按 TextRank 分数排序
    best = ranked[0] if ranked else sentences[0]  # 最重要的一句
    second = ranked[1] if len(ranked) > 1 else best  # 次重要的一句
    one_en = "**%s** — %s" % (title, _short(best["text"], 300))  # 英文一句话总结
    one_zh = "**%s** —— %s" % (
        title, "论文的核心结论是第 %d 句：%s" % (best["id"], _short(best["text"], 300)))  # 中文一句话总结
    # 入门版：问题 → 做法 → 发现，用三段固定框架降低阅读门槛。
    problem = _pick(sentences, contains=r"\b(difficult|challenge|goal|long-standing|asks? whether|we argue)\b",
                    limit=1)  # 找“问题”
    method = _pick(sentences, section="Method", contains=r"\bwe (construct|build|search|train|score|segment)\b",
                   limit=1)  # 找“做法”
    finding = _pick(sentences, section="Results", role="result", limit=1) or _pick(sentences, role="result",
                                                                                   limit=1)  # 找“发现”
    prob_s = problem[0] if problem else best  # 兜底
    meth_s = method[0] if method else second  # 兜底
    find_s = finding[0] if finding else best  # 兜底
    beginner_en = ("**The problem.** %s\n\n**What they built.** %s\n\n**What they found.** %s\n\n"
                   "In short: the paper replaces hand-built physical priors with concepts learned from data, "
                   "then searches for simple equations over those concepts." % (
                       _short(prob_s["text"]), _short(meth_s["text"]), _short(find_s["text"])))  # 英文入门版
    beginner_zh = ("**要解决的问题。** 第 %d 句：%s\n\n**他们做了什么。** 第 %d 句：%s\n\n**发现了什么。** 第 %d 句：%s\n\n"
                   "一句话概括：论文不再预置物理先验，而是先从数据里学出“概念”，再在概念上搜索简单方程。" % (
                       prob_s["id"], _short(prob_s["text"]), meth_s["id"], _short(meth_s["text"]),
                       find_s["id"], _short(find_s["text"])))  # 中文入门版
    # 专家版：设置 → 方法 → 证据 → 结论，用更多句子并保留引用编号。
    setting = _pick(sentences, section="Method", contains=r"stage|library|operator", limit=2)  # 技术设置
    evidence = _pick(sentences, section="Results", limit=2) or _pick(sentences, role="result", limit=2)  # 实验证据
    takeaway = _pick(sentences, section="Conclusion", limit=1) or _pick(sentences, role="objective", limit=1)  # 结论

    def _join(items, fallback):  # 把若干句子拼成带编号的段落
        if not items:  # 空列表
            items = [fallback]  # 用兜底句
        return " ".join("[%d] %s" % (s["id"], _short(s["text"], 300)) for s in items)  # 编号 + 原文

    expert_en = ("**Setting.** %s\n\n**Method.** %s\n\n**Evidence.** %s\n\n**Takeaway.** %s" % (
        _join(setting, meth_s), _join(_pick(sentences, section="Method", limit=2), meth_s),
        _join(evidence, find_s), _join(takeaway, best)))  # 英文专家版
    expert_zh = ("**研究设置。** %s\n\n**技术路线。** %s\n\n**实验证据。** %s\n\n**结论与影响。** %s\n\n"
                 "（以上引文保持英文原文，句子编号对应论文中的位置。）" % (
                     _join(setting, meth_s), _join(_pick(sentences, section="Method", limit=2), meth_s),
                     _join(evidence, find_s), _join(takeaway, best)))  # 中文专家版
    return {  # 返回三种摘要
        "one_liner_en": one_en, "one_liner_zh": one_zh,  # 一句话总结
        "beginner_en": beginner_en, "beginner_zh": beginner_zh,  # 入门版
        "expert_en": expert_en, "expert_zh": expert_zh,  # 专家版
        "key_sentence_ids": [best["id"], second["id"]],  # 关键句编号
    }  # 结束


def make_contributions(sentences, scores):  # 核心贡献列表（带原文引用）
    """按“主张/结果/方法 + 高分 + 强动词”挑选 3~5 条贡献。"""
    strong = r"\b(we (present|propose|introduce|show|demonstrate|recover|argue)|our contributions|contribution)\b"  # 强动词线索
    candidates = []  # 候选
    for s in sentences:  # 遍历句子
        if s["role"] not in ("objective", "result", "method"):  # 只考虑主张/结果/方法
            continue  # 跳过
        if not re.search(strong, s["text"], re.I) and s["role"] != "result":  # 非强动词且不是结果句
            continue  # 跳过
        if len(s["text"]) > 330:  # 太长的句子不适合当贡献
            continue  # 跳过
        weight = scores[s["id"] - 1] + (0.35 if s["role"] == "objective" else 0.0) + (
            0.2 if s["role"] == "result" else 0.0)  # 综合权重
        candidates.append((weight, s))  # 记录
    candidates.sort(key=lambda t: -t[0])  # 高分在前
    picked = candidates[:5]  # 最多五条
    tag = {"objective": ("Claim", "主张"), "result": ("Evidence", "证据"), "method": ("Method", "方法")}  # 角色 → 标签
    out = []  # 结果
    for idx, (weight, s) in enumerate(picked, start=1):  # 编号
        label_en, label_zh = tag.get(s["role"], ("Claim", "主张"))  # 取标签
        out.append({  # 组装一条贡献
            "index": idx,  # 序号
            "sentence_id": s["id"],  # 引用编号
            "section": s["section"],  # 所属小节
            "section_zh": SECTION_ZH.get(s["section"], s["section"]),  # 小节中文
            "tag_en": label_en, "tag_zh": label_zh,  # 类型标签
            "quote": s["text"],  # 原文引用（可核对）
            "score": round(weight, 3),  # 排序分
            "note_en": "Contribution %d is supported by sentence %d in %s." % (idx, s["id"], s["section"]),  # 英文说明
            "note_zh": "第 %d 条贡献由第 %d 句（%s）支撑。" % (idx, s["id"], SECTION_ZH.get(s["section"], s["section"])),
            # 中文说明
        })  # 结束
    return out  # 返回


# 方法步骤的标题模板：关键词命中则用对应标题，否则退化为通用“设计细节”。
STEP_TITLES = [  # 列表：(关键词, 英文标题, 中文标题)
    (("concept", "cluster", "segment"), "Concept construction", "概念构建"),  # 第一步：概念
    (("operator", "library", "algebraic"), "Operator library", "算子库"),  # 算子集合
    (("policy", "reward", "gradient"), "Learned symbolic policy", "学习式符号策略"),  # 策略
    (("description length", "score", "least squares"), "Model selection by MDL", "最小描述长度模型选择"),  # 模型选择
    (("beam", "refine", "prun"), "Beam search and pruning", "束搜索与剪枝"),  # 搜索
    (("noise", "smooth", "bootstrap", "robust"), "Noise robustness", "噪声鲁棒性处理"),  # 噪声
    (("output", "rank", "held-out"), "Output and evaluation", "输出与评估"),  # 输出
]  # 结束


def make_method_steps(sentences, scores):  # 生成方法流程步骤
    """从 Method 小节抽取按顺序执行的步骤；每步都带原文句子编号。"""
    method_sents = [s for s in sentences if s["section"] == "Method"]  # 方法节句子
    if not method_sents:  # 没有方法节（自定义文本可能没有）
        method_sents = [s for s in sentences if s["role"] == "method"]  # 退化为角色过滤
    method_sents.sort(key=lambda s: s["id"])  # 保持原文顺序（流程顺序）
    steps = []  # 结果
    for s in method_sents:  # 遍历句子
        low = s["text"].lower()  # 小写便于匹配
        title_en, title_zh = "Design detail", "设计细节"  # 默认标题
        for keys, en, zh in STEP_TITLES:  # 遍历模板
            if any(k in low for k in keys):  # 命中关键词
                title_en, title_zh = en, zh  # 采用模板
                break  # 一个句子只用一个标题
        steps.append({  # 组装一步
            "sentence_id": s["id"],  # 引用编号
            "title_en": title_en, "title_zh": title_zh,  # 步骤标题
            "detail_en": _short(s["text"], 320),  # 英文原文
            "detail_zh": "第 %d 句原文：%s" % (s["id"], _short(s["text"], 320)),  # 中文说明 + 原文
        })  # 结束
    # 去重：同一标题可能连续出现，只保留信息量（TextRank 分）最高的那条，最多 7 步。
    best_by_title = {}  # 标题 → 最佳步骤
    for step, s in zip(steps, method_sents):  # 一一对应
        key = step["title_en"]  # 用英文标题做键
        if key not in best_by_title or scores[s["id"] - 1] > best_by_title[key][0]:  # 分数更高
            best_by_title[key] = (scores[s["id"] - 1], step)  # 替换
    ordered = sorted(best_by_title.values(), key=lambda t: t[1]["sentence_id"])[:7]  # 按原文顺序，最多七步
    out = []  # 输出
    for idx, (_score, step) in enumerate(ordered, start=1):  # 重新编号
        step["step"] = idx  # 步骤号
        out.append(step)  # 收录
    return out  # 返回


def make_glossary(keywords, sentences):  # 术语表（TF-IDF 关键词 + 双语释义）
    """取前 14 个关键词，逐个给出中文名、释义、出现句数与首次出现位置。"""
    out = []  # 结果
    for term, weight, df in keywords:  # 遍历关键词
        if len(out) >= 14:  # 够 14 个就停
            break  # 结束
        zh, def_en, def_zh = GLOSSARY.get(term, ("", "", ""))  # 查内置词典
        section = ""  # 首次出现的小节
        first_id = 0  # 首次出现的句子编号
        for s in sentences:  # 找第一次出现
            if term in s["tokens"]:  # 该句包含这个词
                section, first_id = s["section"], s["id"]  # 记录
                break  # 找到即停
        if not zh:  # 词典没收录
            zh = "专业术语"  # 通用中文名
            def_en = "A recurring term in this paper (appears in %d sentences, first in %s)." % (
                df, section or "the abstract")  # 英文通用释义
            def_zh = "论文中的高频术语，出现在 %d 个句子中，首次出现在“%s”部分。" % (
                df, SECTION_ZH.get(section, section) or "摘要")  # 中文通用释义
        out.append({  # 组装一条
            "term": term,  # 英文术语
            "zh": zh,  # 中文译名
            "weight": weight,  # TF-IDF 归一化权重
            "count": df,  # 出现句数
            "section": section,  # 首次出现小节
            "section_zh": SECTION_ZH.get(section, section),  # 小节中文
            "sentence_id": first_id,  # 首次出现句子编号
            "def_en": def_en,  # 英文释义
            "def_zh": def_zh,  # 中文释义
        })  # 结束
    return out  # 返回


def make_mindmap(title, sentences, keywords, scores):  # 思维导图树（根 → 分支 → 叶）
    """返回一棵可直接渲染的树：根是论文，分支是小节，叶是该节的关键概念与被引用的句子。"""
    nodes = []  # 扁平节点表（前端画图更方便）
    counter = {"n": 0}  # 节点编号计数器

    def new_node(label_en, label_zh, level, parent, sentence_id=0, hint_en="", hint_zh=""):  # 创建节点
        counter["n"] += 1  # 自增
        node = {  # 组装节点
            "id": "n%d" % counter["n"],  # 唯一 id
            "parent": parent,  # 父节点 id
            "level": level,  # 层级：0 根 / 1 分支 / 2 叶
            "label_en": label_en,  # 英文标签
            "label_zh": label_zh,  # 中文标签
            "sentence_id": sentence_id,  # 关联句子（可点击定位）
            "hint_en": hint_en,  # 英文提示
            "hint_zh": hint_zh,  # 中文提示
        }  # 结束
        nodes.append(node)  # 加入表
        return node["id"]  # 返回 id

    root = new_node(_short(title, 64), _short(title, 64), 0, None, 0,
                    "The paper as a whole.", "整篇论文。")  # 根节点
    for section in [s["name"] for s in parse_sections_of(sentences)]:  # 遍历实际出现的小节
        sec_sents = [s for s in sentences if s["section"] == section]  # 该节句子
        if not sec_sents:  # 空节
            continue  # 跳过
        top = sorted(sec_sents, key=lambda s: scores[s["id"] - 1], reverse=True)[:1]  # 该节最重要的一句
        branch = new_node(section + " (%d sentences)" % len(sec_sents),  # 分支英文名（带句数）
                          SECTION_ZH.get(section, section) + "（%d 句）" % len(sec_sents),  # 分支中文名
                          1, root, top[0]["id"] if top else 0,  # 关联句子
                          "Section with %d sentences." % len(sec_sents),  # 英文提示
                          "该节共 %d 句。" % len(sec_sents))  # 中文提示
        # 叶子 1：该节出现次数最多的两个关键词（概念）。
        local_terms = []  # 局部关键词
        for term, weight, _df in keywords:  # 遍历全局关键词
            if any(term in s["tokens"] for s in sec_sents):  # 该节出现过
                local_terms.append((term, weight))  # 收录
            if len(local_terms) >= 2:  # 最多两个
                break  # 结束
        for term, weight in local_terms:  # 每个关键词一个叶子
            new_node(term, GLOSSARY.get(term, ("术语",))[0], 2, branch, 0,  # 创建叶子
                     "Key term, TF-IDF weight %.2f." % weight,  # 英文提示
                     "关键术语，TF-IDF 权重 %.2f。" % weight)  # 中文提示
        # 叶子 2：该节得分最高的一句（用引号呈现），便于从树上直接读原文。
        if top:  # 有句子
            new_node("\"%s\"" % _short(top[0]["text"], 88),  # 英文叶子：原文片段
                     "“%s”" % _short(top[0]["text"], 88),  # 中文叶子：同一片段
                     2, branch, top[0]["id"],  # 关联句子
                     "Most central sentence of this section.",  # 英文提示
                     "该节最核心的一句。")  # 中文提示
    return {"root": root, "nodes": nodes}  # 返回整棵树


def parse_sections_of(sentences):  # 从句子表里还原小节顺序
    """返回 [{"name": 小节名}]，去重且保持首次出现顺序。"""
    seen, out = set(), []  # 去重集合与结果
    for s in sentences:  # 按顺序遍历
        if s["section"] not in seen:  # 第一次见到
            seen.add(s["section"])  # 记录
            out.append({"name": s["section"]})  # 收录
    return out  # 返回


def make_limits(sentences, scores):  # 局限与未来工作
    """把局限句按类型分组，并单独抽出“未来工作”句子。"""
    kind_rules = [  # (正则, 英文类型, 中文类型)
        (r"unobserved|hidden|latent|degrees of freedom", "Data coverage", "数据覆盖"),  # 隐变量
        (r"comput|cost|time|budget", "Compute cost", "计算成本"),  # 算力
        (r"noise|calibrat|correlated", "Noise sensitivity", "噪声敏感性"),  # 噪声
        (r"interpret|meaning|human", "Interpretability", "可解释性"),  # 可解释性
        (r"surrogate|distil|network", "Surrogate fidelity", "代理模型精度"),  # 代理模型
    ]  # 结束
    limits, futures = [], []  # 两个结果列表
    for s in sentences:  # 遍历句子
        low = s["text"].lower()  # 小写
        is_limit = s["role"] == "limitation" or s["section"] == "Limitations"  # 是否局限句
        is_future = bool(re.search(r"future work|we (also )?plan|will extend|next step", low))  # 是否未来工作
        if is_future:  # 未来工作
            futures.append({  # 组装
                "sentence_id": s["id"],  # 编号
                "quote": s["text"],  # 原文
                "text_en": _short(s["text"], 300),  # 英文
                "text_zh": "第 %d 句：%s" % (s["id"], _short(s["text"], 300)),  # 中文
                "score": scores[s["id"] - 1],  # 重要度
            })  # 结束
        if not is_limit:  # 不是局限句
            continue  # 跳过
        kind_en, kind_zh = "Scope", "适用范围"  # 默认类型
        for pattern, en, zh in kind_rules:  # 匹配类型
            if re.search(pattern, low):  # 命中
                kind_en, kind_zh = en, zh  # 采用
                break  # 结束
        limits.append({  # 组装一条局限
            "sentence_id": s["id"],  # 编号
            "kind_en": kind_en, "kind_zh": kind_zh,  # 类型
            "quote": s["text"],  # 原文
            "text_en": _short(s["text"], 300),  # 英文正文
            "text_zh": "第 %d 句（%s）：%s" % (s["id"], kind_zh, _short(s["text"], 300)),  # 中文正文
            "score": scores[s["id"] - 1],  # 重要度
        })  # 结束
    limits.sort(key=lambda d: -d["score"])  # 按重要度排序
    futures.sort(key=lambda d: -d["score"])  # 按重要度排序
    return limits[:8], futures[:4]  # 各取前若干条


def make_quotes(sentences, scores):  # 可引用金句
    """挑短而有力的句子（有强论述动词、长度适中、分数高），最多 6 条。"""
    cues = r"\b(we (show|present|introduce|argue|believe|demonstrate)|only|first|most important|novel|significantly)\b"  # 金句线索
    pool = []  # 候选
    for s in sentences:  # 遍历句子
        if not re.search(cues, s["text"], re.I):  # 没有强论述词
            continue  # 跳过
        if len(s["text"]) > 220 or len(s["text"]) < 40:  # 太长或太短
            continue  # 跳过
        pool.append((scores[s["id"] - 1], s))  # 记录（分数，句子）
    pool.sort(key=lambda t: -t[0])  # 高分在前
    out = []  # 结果
    for idx, (score, s) in enumerate(pool[:6], start=1):  # 最多六条
        out.append({  # 组装
            "index": idx,  # 序号
            "sentence_id": s["id"],  # 编号
            "section": s["section"],  # 小节
            "quote": s["text"],  # 原文
            "score": round(score, 3),  # 分数
            "why_en": "Sentence %d, section %s: short, assertive and central to the argument." % (
                s["id"], s["section"]),  # 英文理由
            "why_zh": "第 %d 句（%s）：短、有论断力，且位于论证中心。" % (
                s["id"], SECTION_ZH.get(s["section"], s["section"])),  # 中文理由
        })  # 结束
    return out  # 返回


# ---------------------------------------------------------------------------
# 六、检索问答：BM25 + LSA 双通道打分
# ---------------------------------------------------------------------------
def expand_query(question):  # 中英混合查询扩展
    """把中文提问里的关键词映射成英文，拼接在原查询后面（英文论文才能匹配）。"""
    extra = []  # 追加的英文词
    for zh, en in QUERY_BRIDGE.items():  # 遍历桥接表
        if zh in (question or ""):  # 中文词出现
            extra.append(en)  # 追加英文
    return (question or "") + (" " + " ".join(extra) if extra else "")  # 拼接


def _stem(token):  # 极简英文词干化
    """把 limitations / fails / trajectories 之类的变形还原成词根。

    为什么要它：BM25 是词面匹配，documents 用的是 “limitation”，用户写的是 “limitations”，
    不还原就会漏召回。这里只处理最常见的复数与动词后缀，规则短小、行为可预期。
    """
    t = token  # 复制一份
    if len(t) <= 3:  # 太短的词不动
        return t  # 直接返回
    if t.endswith("ies") and len(t) > 4:  # trajectories → trajectory
        return t[:-3] + "y"  # 变 y
    if t.endswith("sses"):  # classes → class
        return t[:-2]  # 去 es
    if t.endswith("s") and not t.endswith("ss") and not t.endswith("us"):  # limitations → limitation
        t = t[:-1]  # 去 s
    if t.endswith("ing") and len(t) > 6:  # recovering → recover
        t = t[:-3]  # 去 ing
    elif t.endswith("ed") and len(t) > 5:  # recovered → recover
        t = t[:-2]  # 去 ed
    return t  # 返回词干


def bm25_scores(query_tokens, doc_tokens, k1=1.5, b=0.75):  # BM25 打分（带词干化）
    """返回与 doc_tokens 等长的分数列表。

    BM25 公式：Σ idf(t) · tf·(k1+1) / (tf + k1·(1-b+b·|d|/avgdl))，
    其中 idf(t) = ln(1 + (N - df + 0.5) / (df + 0.5))，|d| 是句子长度，avgdl 是平均句长。
    k1 控制词频饱和速度，b 控制长度归一化强度，二者取检索领域常用默认值。
    """
    q = [_stem(t) for t in (query_tokens or [])]  # 查询词干化
    docs = [[_stem(t) for t in d] for d in doc_tokens]  # 文档词干化
    n = len(docs)  # 句子数
    if not q or not n:  # 空输入
        return [0.0] * n  # 全零
    avgdl = mean([len(d) for d in docs]) or 1.0  # 平均句长
    df = {}  # 文档频率
    for d in docs:  # 遍历文档
        for w in set(d):  # 去重
            df[w] = df.get(w, 0) + 1  # 计数
    scores = []  # 结果
    for d in docs:  # 逐句打分
        tf = {}  # 词频
        for w in d:  # 统计
            tf[w] = tf.get(w, 0) + 1  # 累加
        score = 0.0  # 该句得分
        for term in set(q):  # 查询词去重
            freq = tf.get(term, 0)  # 该句词频
            if freq == 0:  # 未出现
                continue  # 跳过
            idf = math.log(1 + (n - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))  # IDF
            denom = freq + k1 * (1 - b + b * len(d) / avgdl)  # 长度归一化分母
            score += idf * (freq * (k1 + 1)) / denom  # BM25 主项
        scores.append(score)  # 记录
    return scores  # 返回


def answer_question(question, bundle, lang="en"):  # 论文问答主函数
    """返回 {"found","answer_en","answer_zh","citations","query_terms","best_score"}。

    bundle 是 analyze_paper() 的结果（含句子、TF-IDF、LSA），避免重复做昂贵的向量化。
    打分：final = 0.6 × 归一化 BM25 + 0.4 × LSA 余弦；两者都低就明确说“论文未提及”。
    """
    question = (question or "").strip()  # 去空白
    sentences = bundle.get("_sentences") or bundle["sentences"]  # 句子表（优先用含分词的内部表）
    if not question or not sentences:  # 空问题
        return {"found": False, "answer_en": "Please type a question first.",  # 英文提示
                "answer_zh": "请先输入一个问题。", "citations": [], "query_terms": [], "best_score": 0.0}  # 中文提示
    texts = [s["text"] for s in sentences]  # 纯文本列表（展示用）
    query = expand_query(question)  # 中英桥接后的查询
    raw = bm25_scores(tokenize(query), [s["tokens"] for s in sentences])  # BM25 词面得分
    bm25_max = max(raw or [0.0]) or 1.0  # 归一化基准
    q_vec = project_query(bundle["lsa"], query)  # 查询的 LSA 向量
    scored = []  # 综合得分
    for idx, s in enumerate(sentences):  # 遍历句子
        sem = cosine(q_vec, bundle["lsa"]["vectors"][idx]) if q_vec else 0.0  # 语义相似度
        keyword = raw[idx] / bm25_max  # 归一化词面得分
        final = 0.6 * keyword + 0.4 * max(0.0, sem)  # 加权融合
        scored.append({  # 记录
            "id": s["id"],  # 句子编号
            "text": s["text"],  # 原文
            "section": s["section"],  # 小节
            "section_zh": SECTION_ZH.get(s["section"], s["section"]),  # 小节中文
            "score": round(final, 4),  # 综合分
            "bm25": round(keyword, 4),  # 词面得分
            "lsa": round(max(0.0, sem), 4),  # 语义得分
        })  # 结束
    scored.sort(key=lambda d: -d["score"])  # 高分在前
    top = scored[:3]  # 取前三句
    best = top[0] if top else {"score": 0.0, "bm25": 0.0, "lsa": 0.0}  # 最佳
    # 判定“是否检索到”：必须真的命中词表（bm25>0），或语义明显接近，否则视为“论文未提及”。
    found = (best["bm25"] >= 0.22) or (q_vec and best["lsa"] >= 0.32)  # 阈值经过样例调参
    query_terms = sorted(set(tokenize(expand_query(question))))[:8]  # 关键词（用于展示）
    if not found:  # 没检索到
        return {  # 明确回答“未提及”
            "found": False,  # 标记
            "answer_en": "The paper does not mention this. Try asking about the method, the benchmarks, the reported numbers, or the limitations.",
            # 英文
            "answer_zh": "论文未提及这个问题。可以试着问：方法是什么、用了哪些基准、报告了哪些数值、有哪些局限。",  # 中文
            "citations": [],  # 无引用
            "query_terms": query_terms,  # 关键词
            "best_score": best["score"],  # 最佳分（便于调试）
        }  # 结束
    cited = [d for d in top if d["score"] > 0.05] or [best]  # 至少引用一条
    join_en = " ".join("[%d] %s" % (d["id"], d["text"]) for d in cited)  # 英文答案：直接引用原文
    answer_en = ("Based on %d sentence(s) of the paper: %s\n\nWhy these: BM25 matched the wording, "
                 "LSA matched the meaning (best combined score %.2f)." % (len(cited), join_en, best["score"]))  # 英文答案
    ids_zh = "、".join(str(d["id"]) for d in cited)  # 编号中文化
    answer_zh = ("论文第 %s 句可以回答这个问题：\n%s\n\n依据：BM25 负责词面匹配，LSA 负责语义匹配，"
                 "综合得分最高为 %.2f；若想进一步确认，请点开右侧引用卡片查看上下文。" % (
                     ids_zh, join_en, best["score"]))  # 中文答案
    return {  # 返回答案
        "found": True,  # 命中
        "answer_en": answer_en, "answer_zh": answer_zh,  # 双语文案
        "citations": cited,  # 引用卡片
        "query_terms": query_terms,  # 关键词
        "best_score": best["score"],  # 最佳分
    }  # 结束


# ---------------------------------------------------------------------------
# 七、总分析函数：把上面所有产物组装成一次响应
# ---------------------------------------------------------------------------
_CACHE = {}  # 模块级缓存：文本指纹 → 分析结果（ask 复用，避免重复 PCA）


def analyze_paper(text, title_hint=""):  # 主分析入口
    """返回完整分析报告；结果里所有 *_en / *_zh 成对出现，便于前端切换语言。"""
    parsed = parse_paper(text)  # 解析分节与分句
    sentences = parsed["sentences"]  # 句子表
    if title_hint.strip():  # 调用方给了标题
        parsed["title"] = title_hint.strip()  # 覆盖识别结果
    tf = tfidf_table(sentences)  # TF-IDF
    scores = textrank_scores(sentences)  # TextRank 句子分数
    lsa = build_lsa(sentences, tf)  # LSA 语义空间
    for idx, s in enumerate(sentences):  # 给每个句子补两个特征
        role, probs, hits = classify_role(s)  # 角色分类
        s["role"] = role  # 角色 id
        s["role_en"], s["role_zh"] = ROLES.get(role, ("Other", "其它"))  # 角色显示名
        s["role_conf"] = round(max(probs.values()) if probs else 0.0, 3)  # 置信度
        s["score"] = scores[idx]  # TextRank 分数
        s["info"] = round(tf["sent_score"][idx], 3)  # 信息量
        s["cues"] = hits[:2]  # 命中的线索（最多两个）
    summaries = make_summaries(sentences, scores, parsed["title"])  # 三种摘要
    contributions = make_contributions(sentences, scores)  # 贡献
    steps = make_method_steps(sentences, scores)  # 方法流程
    glossary = make_glossary(tf["keywords"], sentences)  # 术语表
    mindmap = make_mindmap(parsed["title"], sentences, tf["keywords"], scores)  # 思维导图
    limits, futures = make_limits(sentences, scores)  # 局限与未来工作
    quotes = make_quotes(sentences, scores)  # 金句
    role_counts = {}  # 角色统计
    for s in sentences:  # 遍历
        role_counts[s["role"]] = role_counts.get(s["role"], 0) + 1  # 累加
    section_list = []  # 小节概览
    for sec in parse_sections_of(sentences):  # 按顺序
        names = [s for s in sentences if s["section"] == sec["name"]]  # 该节句子
        section_list.append({  # 组装
            "name": sec["name"],  # 英文名
            "name_zh": SECTION_ZH.get(sec["name"], sec["name"]),  # 中文名
            "sentences": len(names),  # 句数
            "words": sum(len(s["text"].split()) for s in names),  # 词数
        })  # 结束
    bundle = {  # 组装结果
        "title": parsed["title"],  # 标题
        "word_count": parsed["words"],  # 词数
        "sentence_count": len(sentences),  # 句数
        "section_count": len(section_list),  # 小节数
        "sections": section_list,  # 小节概览
        "one_liner_en": summaries["one_liner_en"], "one_liner_zh": summaries["one_liner_zh"],  # 一句话总结
        "beginner_en": summaries["beginner_en"], "beginner_zh": summaries["beginner_zh"],  # 入门版
        "expert_en": summaries["expert_en"], "expert_zh": summaries["expert_zh"],  # 专家版
        "key_sentence_ids": summaries["key_sentence_ids"],  # 关键句
        "contributions": contributions,  # 贡献
        "method_steps": steps,  # 方法流程
        "glossary": glossary,  # 术语表
        "mindmap": mindmap,  # 思维导图
        "limitations": limits, "future_work": futures,  # 局限 / 未来工作
        "quotes": quotes,  # 金句
        "keywords": [{"term": w, "weight": wt, "count": df} for w, wt, df in tf["keywords"][:24]],  # 关键词
        "roles": [{"id": rid, "en": ROLES[rid][0], "zh": ROLES[rid][1], "count": c} for rid, c in
                  sorted(role_counts.items(), key=lambda t: -t[1])],  # 角色统计
        "lsa_explained": lsa["explained"],  # LSA 解释方差
        "stats": {  # 更多统计
            "vocab": len(tf["model"]["vocab"]),  # 词表大小
            "avg_sentence_words": round(mean([len(s["text"].split()) for s in sentences]) if sentences else 0, 1),
            # 平均句长
            "max_sentence_score": max(scores) if scores else 0,  # 最高句分
            "lsa_terms": len(lsa["terms"]),  # LSA 维数
        },  # 结束
        "sentences": [  # 句子明细（前端高亮与引用都用它）
            {"id": s["id"], "section": s["section"], "section_zh": SECTION_ZH.get(s["section"], s["section"]),  # 编号与小节
             "text": s["text"], "role": s["role"], "role_en": s["role_en"], "role_zh": s["role_zh"],  # 原文与角色
             "score": s["score"], "role_conf": s["role_conf"]}  # 分数与置信度
            for s in sentences  # 遍历
        ],  # 结束
        "lsa": lsa,  # 内部模型（供问答复用，响应前会删掉）
        "_tf": tf,  # 内部 TF-IDF（同上）
        "_sentences": sentences,  # 内部句子表（含分词与角色，问答需要）
    }  # 组装结束
    return bundle  # 返回


def public_view(bundle):  # 去掉仅供后端复用的重对象
    """生成可 JSON 序列化的响应：移除 numpy 不需要但体积大的 lsa 矩阵与 tf 模型。"""
    view = {k: v for k, v in bundle.items() if k not in ("lsa", "_tf", "_sentences")}  # 过滤内部字段
    return view  # 返回


# ---------------------------------------------------------------------------
# 八、路由（Flask Blueprint）
# ---------------------------------------------------------------------------
def _store():  # 取数据仓库
    """从 Flask 应用扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回 Store


def _current_user():  # 解析当前用户（可为 None）
    """允许游客试用分析，但历史与审计只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/paper/sample")  # 内置样例论文
def paper_sample():  # 视图函数
    """返回示例论文文本与统计，供前端“载入示例”按钮使用。"""
    return jsonify({"ok": True, "data": {  # 统一响应结构
        "title": SAMPLE_TITLE,  # 标题
        "text": SAMPLE_PAPER,  # 全文
        "word_count": len(SAMPLE_PAPER.split()),  # 词数
        "sentence_count": len(split_sentences(SAMPLE_PAPER)),  # 句子数
    }})  # 结束


@bp.post("/engine/analyze")  # 论文分析
def analyze():  # 视图函数
    """接收 {text, title}，返回完整阅读报告；登录用户额外保存历史与审计。"""
    data = request.get_json(silent=True) or {}  # 宽容解析请求体
    text = (data.get("text") or "").strip()  # 论文全文
    title = (data.get("title") or "").strip()  # 可选标题
    if len(text) < 200:  # 太短无法分析
        return jsonify({"ok": False, "error": "Please paste at least 200 characters of paper text."}), 400  # 返回 400
    if len(text) > 80000:  # 太长（保护内存与响应时间）
        return jsonify({"ok": False, "error": "Paper is too long (limit 80000 characters)."}), 413  # 返回 413
    bundle = analyze_paper(text, title)  # 执行分析
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()  # 文本指纹
    _CACHE[digest] = bundle  # 缓存内部模型供问答使用
    if len(_CACHE) > 4:  # 只保留最近 4 篇
        for key in list(_CACHE.keys())[:-4]:  # 遍历旧键
            _CACHE.pop(key, None)  # 删除
    view = public_view(bundle)  # 可序列化视图
    view["digest"] = digest  # 前端问答时回传指纹，避免重复分析
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "paper_analysis", {  # 写业务记录
            "title": bundle["title"],  # 标题
            "text": text[:20000],  # 正文（截断，供“重新打开”）
            "summary_en": bundle["one_liner_en"],  # 英文摘要
            "summary_zh": bundle["one_liner_zh"],  # 中文摘要
            "words": bundle["word_count"],  # 词数
            "sentences": bundle["sentence_count"],  # 句数
            "digest": digest,  # 指纹
        })  # 结束
        _store().log(user["username"], "paper_analyze",
                     {"words": bundle["word_count"], "sentences": bundle["sentence_count"]})  # 审计
    return jsonify({"ok": True, "data": view})  # 返回


@bp.post("/engine/ask")  # 基于论文的问答
def ask():  # 视图函数
    """接收 {question, text, digest, lang}；text 或 digest 二者之一用于定位论文。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    question = (data.get("question") or "").strip()  # 问题
    if not question:  # 空问题
        return jsonify({"ok": False, "error": "question required"}), 400  # 400
    if len(question) > 400:  # 过长问题
        return jsonify({"ok": False, "error": "question too long"}), 413  # 413
    digest = (data.get("digest") or "").strip()  # 指纹
    bundle = _CACHE.get(digest) if digest else None  # 先查缓存
    if bundle is None:  # 缓存未命中
        text = (data.get("text") or "").strip()  # 取正文
        if len(text) < 200:  # 没有正文也没缓存
            return jsonify({"ok": False, "error": "Analyze a paper first, or send the paper text."}), 400  # 400
        bundle = analyze_paper(text, data.get("title") or "")  # 现场分析
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()  # 计算指纹
        _CACHE[digest] = bundle  # 写入缓存
    result = answer_question(question, bundle, data.get("lang") or "en")  # 回答问题
    user = _current_user()  # 当前用户
    if user:  # 登录用户记录审计
        _store().log(user["username"], "paper_ask", {"found": result["found"], "score": result["best_score"]})  # 审计
        _store().add_record(user["id"], "paper_question", {  # 存问答历史
            "question": question, "found": result["found"], "score": result["best_score"],  # 基本字段
            "citations": [c["id"] for c in result["citations"]],  # 引用编号
        })  # 结束
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/history")  # 我的分析历史
def history():  # 视图函数
    """返回当前用户最近的论文分析记录（新的在前）。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空列表
    records = _store().list_records(user_id=user["id"], kind="paper_analysis", limit=30)  # 查询记录
    items = []  # 结果
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 取负载
        items.append({  # 组装
            "id": r["id"],  # 记录 id
            "created_at": r["created_at"],  # 时间
            "title": payload.get("title", ""),  # 标题
            "summary_en": payload.get("summary_en", ""),  # 英文摘要
            "summary_zh": payload.get("summary_zh", ""),  # 中文摘要
            "words": payload.get("words", 0),  # 词数
            "sentences": payload.get("sentences", 0),  # 句数
            "digest": payload.get("digest", ""),  # 指纹
            "text": (payload.get("text") or "")[:20000],  # 正文（可重新打开）
        })  # 结束
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
