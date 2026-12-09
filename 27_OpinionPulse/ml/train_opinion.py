# -*- coding: utf-8 -*-
# ↑ 编码声明：文档、类别名与语料都包含中文，必须用 UTF-8 读写。

"""
train_opinion.py —— 舆情监测项目的离线训练脚本。

训练内容（全部只用 NumPy，运行时不依赖 sklearn）：
1. TF-IDF 文本向量化：中文按“单字 + 二元组”切分，英文按单词切分（见 app/core/nlp.py）；
2. 线性 SVM 情感分类器（合页损失 + L2 正则 + SGD，一对多策略），这是运行时真正使用的模型；
3. 多项式朴素贝叶斯（MultinomialNB）基线，用于对比“最大间隔”与“概率生成模型”的差异；
4. K-Means 话题聚类参数（k-means++ 初始化，多次重启取最优）；
5. GMM / EM 话题概率模型参数（对角协方差，记录每轮对数似然，证明 EM 单调收敛）；
6. 关键词词典：从 SVM 权重与聚类中心中抽取最有判别力的词，供“注意力池化”解释使用。

为什么在构建期训练：
- 课程要求“模型事先训练好、运行时只推理”，启动不必等待训练；
- 固定随机种子后结果可复现，老师可以重新运行本脚本核对指标；
- 模型保存为 JSON，运行时用 app/core 里同一套算法加载，不需要 pickle 的安全风险。

运行方式（项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_opinion.py
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读写语料与模型 JSON。
import os  # ↑ 拼接项目路径。
import random  # ↑ 数据增强与固定随机种子。
import sys  # ↑ 修改模块搜索路径。
import time  # ↑ 记录训练耗时并写入模型元数据。

# ↓ 把项目根目录加入 sys.path，保证脚本能导入 app.core。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ ROOT 指向 27_OpinionPulse/。
sys.path.insert(0, ROOT)  # ↑ 插入到最前面，优先使用项目内代码。

import numpy as np  # noqa: E402  ↑ 数值计算；放在 sys.path 之后导入是脚本的常规做法。

from app.core.ml import (  # noqa: E402  ↑ 复用平台已测试的机器学习算法。
    GMM,  # ↑ 高斯混合模型（EM）。
    KMeans,  # ↑ K-Means 聚类。
    LinearSVM,  # ↑ 线性支持向量机。
    accuracy,  # ↑ 准确率。
    classification_report,  # ↑ 每类 precision/recall/F1。
    confusion_matrix,  # ↑ 混淆矩阵。
    train_test_split,  # ↑ 固定种子的训练/测试划分。
)
from app.core.nlp import TFIDF  # noqa: E402  ↑ TF-IDF 向量化器（与运行时完全一致）。

# ↓ 模型输出路径：EXE 打包时 models/ 会一起进入资源目录。
MODEL_PATH = os.path.join(ROOT, "models", "opinion_model.json")
# ↓ 数据集路径：324 条带情感标签的中文校园帖子。
DATA_PATH = os.path.join(ROOT, "data_seed", "posts.json")
# ↓ 事件与子议题词典：用于给聚类结果起可读的名字。
TOPICS_PATH = os.path.join(ROOT, "data_seed", "topics.json")
# ↓ 语料文件：提供背景新闻与模拟流的模板。
CORPUS_PATH = os.path.join(ROOT, "data_seed", "corpus.json")

# ↓ 情感类别顺序固定，运行时按同一顺序解释 SVM 输出列。
LABELS = ["negative", "neutral", "positive"]
# ↑ 保留该顺序，前端与数据库都以此为准。

# ↓ 中文同义词替换表：只做不影响语义的轻微扰动，用于数据增强。
SYNONYMS = [
    ("食堂", "饭堂"),  # ↑ 同义地点。
    ("涨价", "提价"),  # ↑ 同义动作。
    ("价格", "价钱"),  # ↑ 同义名词。
    ("同学", "学生"),  # ↑ 同义称呼。
    ("真的", "确实"),  # ↑ 语气副词替换。
    ("太", "非常"),  # ↑ 程度副词替换。
    ("排队", "等候"),  # ↑ 同义动作。
    ("卫生", "清洁"),  # ↑ 近义名词。
    ("预约", "预订"),  # ↑ 同义动作。
    ("占座", "霸座"),  # ↑ 口语近义。
    ("噪音", "噪声"),  # ↑ 同义名词。
    ("插座", "电源"),  # ↑ 近义设施。
    ("电动车", "电瓶车"),  # ↑ 同义交通工具。
    ("充电", "蓄电"),  # ↑ 近义动作。
    ("通勤", "上下课"),  # ↑ 近义场景。
    ("政策", "规定"),  # ↑ 同义名词。
    ("建议", "希望"),  # ↑ 语气替换。
    ("失望", "寒心"),  # ↑ 近义情绪。
    ("点赞", "好评"),  # ↑ 近义褒扬。
]


class MultinomialNB:
    """多项式朴素贝叶斯基线（拉普拉斯平滑）。

    公式：
    - 先验：log P(c) = log(N_c / N)
    - 条件概率：log P(t|c) = log((count(t,c) + α) / (Σ_t count(t,c) + α·|V|))
    - 预测：argmax_c [ log P(c) + Σ_t x_t · log P(t|c) ]

    为什么用它做基线：NB 训练只需一次计数，速度极快，而且与 SVM 的判别式思路相反，
    用同一份 TF-IDF 特征对比两者，可以说明“最大间隔”在小样本文本上是否真的更好。
    """

    def __init__(self, alpha: float = 1.0):
        # ↓ 平滑系数：α=1 即拉普拉斯平滑，避免未见词导致概率为 0。
        self.alpha = float(alpha)
        # ↓ 每个类别的对数先验。
        self.log_prior: np.ndarray | None = None
        # ↓ 每个类别的对数条件概率矩阵 (n_classes, n_features)。
        self.log_prob: np.ndarray | None = None
        # ↓ 类别列表。
        self.classes: list[str] = []

    def fit(self, X: np.ndarray, y: list[str]) -> "MultinomialNB":
        """统计词频并估计参数。"""
        # ↓ 转成浮点矩阵，方便按列求和。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 去重并排序，保证类别顺序稳定。
        self.classes = sorted(set(y))
        # ↓ 特征维度。
        n_features = X.shape[1]
        # ↓ 初始化条件概率矩阵。
        self.log_prob = np.zeros((len(self.classes), n_features))
        # ↓ 初始化先验。
        self.log_prior = np.zeros(len(self.classes))
        # ↓ 逐类别统计。
        for i, label in enumerate(self.classes):
            # ↓ 该类样本的布尔掩码。
            mask = np.array([label == item for item in y])
            # ↓ 该类的特征计数和（TF-IDF 非负，可直接视作加权词频）。
            counts = X[mask].sum(axis=0)
            # ↓ 平滑后的分母：总词频 + α·词表大小。
            denominator = counts.sum() + self.alpha * n_features
            # ↓ 条件概率取对数。
            self.log_prob[i] = np.log((counts + self.alpha) / max(denominator, 1e-12))
            # ↓ 先验取对数，mask.sum() 为该类样本数。
            self.log_prior[i] = np.log(max(mask.sum(), 1) / len(y))
        # ↓ 返回自身，支持链式调用。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """返回后验得分最高的类别。"""
        # ↓ 参数未训练时给出明确错误。
        if self.log_prob is None or self.log_prior is None:
            raise RuntimeError("MultinomialNB has not been fitted.")
        # ↓ 线性得分 = X·logP^T + logPrior。
        scores = np.asarray(X, dtype=np.float64) @ self.log_prob.T + self.log_prior
        # ↓ 取最大下标并映射回标签。
        return np.array([self.classes[i] for i in scores.argmax(axis=1)])


def load_dataset() -> tuple[list[str], list[str]]:
    """读取帖子语料与情感标签。"""
    # ↓ 以 UTF-8 打开种子文件。
    with open(DATA_PATH, "r", encoding="utf-8") as fh:
        # ↓ 解析 JSON。
        payload = json.load(fh)
    # ↓ 取出帖子列表。
    posts = payload.get("posts", [])
    # ↓ 防御：数据量不足时直接报错，避免训练出不可用的模型。
    if len(posts) < 300:
        raise RuntimeError("Expected at least 300 labelled posts in data_seed/posts.json")
    # ↓ 文本列表。
    texts = [str(row["text"]) for row in posts]
    # ↓ 标签列表。
    labels = [str(row["sentiment"]) for row in posts]
    # ↓ 检查标签是否都在约定集合内。
    unknown = sorted(set(labels) - set(LABELS))
    # ↓ 有未知标签立即报错，防止运行时 proba 列错位。
    if unknown:
        raise RuntimeError("Unknown sentiment labels: " + ",".join(unknown))
    # ↓ 返回。
    return texts, labels


def augment(text: str, rng: random.Random, copies: int = 1) -> list[str]:
    """对一条训练文本做同义词替换，生成额外样本。

    注意：只在训练集上做增强，测试集保持原始文本，避免指标虚高。
    """
    # ↓ 收集增强结果。
    variants: list[str] = []
    # ↓ 生成指定份数。
    for _ in range(copies):
        # ↓ 当前变体。
        current = text
        # ↓ 随机挑 2 组同义词尝试替换。
        for source, target in rng.sample(SYNONYMS, k=2):
            # ↓ 只有原文包含该词才替换，且只替换一次。
            if source in current:
                current = current.replace(source, target, 1)
        # ↓ 与原文不同才加入，避免完全重复样本。
        if current != text:
            variants.append(current)
    # ↓ 返回。
    return variants


def top_terms(weights: np.ndarray, terms: list[str], k: int = 8) -> list[str]:
    """从权重向量中取绝对值最大的可读词。

    只保留长度 ≥2 的词（中文二元组或英文单词），单字通常区分度低且不美观。
    """
    # ↓ 按权重从大到小排序的下标。
    order = np.argsort(-np.asarray(weights))
    # ↓ 结果列表。
    picked: list[str] = []
    # ↓ 遍历排序后的下标。
    for idx in order:
        # ↓ 词。
        term = terms[int(idx)]
        # ↓ 过滤单字与纯数字。
        if len(term) < 2 or term.isdigit():
            continue
        # ↓ 去重后加入。
        if term not in picked:
            picked.append(term)
        # ↓ 数量够了就停止。
        if len(picked) >= k:
            break
    # ↓ 返回。
    return picked


def load_keyword_dictionary() -> list[str]:
    """从事件定义与语料中收集领域关键词词典。

    为什么要人工词典：
    1) 中文字级 n-gram 会产出“理角”“方回”这类跨词噪声，聚类与词云不可读；
    2) 课程的“关键词抽取”本来就允许使用领域词典；
    3) 词典只用于“解释与展示”，情感分类仍由 TF-IDF + SVM 学习得到。
    """
    # ↓ 读取事件定义。
    with open(TOPICS_PATH, "r", encoding="utf-8") as fh:
        topics = json.load(fh)
    # ↓ 读取语料中的通用舆情词。
    with open(CORPUS_PATH, "r", encoding="utf-8") as fh:
        corpus = json.load(fh)
    # ↓ 有序去重集合。
    terms: list[str] = []
    # ↓ 事件级关键词。
    for topic in topics:
        # ↓ 逐个加入。
        for term in topic.get("keywords", []):
            # ↓ 去重。
            if term not in terms:
                terms.append(term)
        # ↓ 子议题关键词。
        for aspect in topic.get("aspects", []):
            # ↓ 逐个加入。
            for term in aspect.get("keywords", []):
                # ↓ 去重。
                if term not in terms:
                    terms.append(term)
    # ↓ 通用情感/评价词。
    for term in corpus.get("opinion_terms", []):
        # ↓ 去重。
        if term not in terms:
            terms.append(term)
    # ↓ 返回。
    return terms


def aspect_profiles(texts: list[str], aspects: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """把每条帖子压缩为“子议题关注度分布”。

    做法：统计一条帖子命中每个子议题关键词的次数，再按总命中数归一化，
    得到 4 维概率分布（价格/卫生/服务/替代，或预约/噪音/时间/设施……）。
    为什么这样做：
    - 直接对 2500 维词表做 K-Means 时，公共词会把大多数帖子拉进同一个巨簇；
    - 子议题分布维度低、可解释，K-Means 与 GMM 的簇中心能直接对回业务概念；
    - 没有命中任何子议题词的帖子单独作为“综合讨论”簇，不再污染其它簇。
    返回 (非零分布矩阵, 非零掩码)。
    """
    # ↓ 初始化原始计数。
    raw = np.zeros((len(texts), len(aspects)), dtype=np.float64)
    # ↓ 逐条帖子。
    for i, text in enumerate(texts):
        # ↓ 逐子议题。
        for j, aspect in enumerate(aspects):
            # ↓ 关键词命中总次数。
            raw[i, j] = float(sum(text.count(word) for word in aspect.get("keywords", [])))
    # ↓ 总命中数。
    totals = raw.sum(axis=1)
    # ↓ 非零掩码。
    mask = totals > 0
    # ↓ 归一化为分布。
    profiles = raw[mask] / np.maximum(totals[mask, None], 1e-12)
    # ↓ 返回。
    return profiles, mask


def load_topics() -> list[dict]:
    """读取三个事件及其子议题定义。"""
    # ↓ UTF-8 打开。
    with open(TOPICS_PATH, "r", encoding="utf-8") as fh:
        # ↓ 返回列表。
        return json.load(fh)


def aspect_cluster_labels(texts: list[str], labels: np.ndarray, k: int, topic: dict) -> list[dict]:
    """用子议题词典给每个簇命名，并给出命中关键词。

    做法：统计簇内帖子对每个子议题关键词的命中次数，命中最多者作为簇名；
    若所有子议题都没有命中，则退回事件级关键词，保证界面上总有可读名称。
    """
    # ↓ 子议题列表。
    aspects = topic.get("aspects", [])
    # ↓ 结果。
    result: list[dict] = []
    # ↓ 已使用的子议题代码：保证 4 个簇的名字互不重复，方便界面区分。
    used: set[str] = set()
    # ↓ 逐簇。
    for cluster in range(k):
        # ↓ 簇内文本。
        subset = [text for text, label in zip(texts, labels) if int(label) == cluster]
        # ↓ 候选得分列表。
        candidates: list[tuple[int, dict]] = []
        # ↓ 所有关键词命中统计（跨子议题合并，供气泡展示）。
        merged: dict[str, int] = {}
        # ↓ 逐个候选。
        for aspect in aspects:
            # ↓ 当前子议题得分。
            score = 0
            # ↓ 逐关键词。
            for keyword in aspect.get("keywords", []):
                # ↓ 簇内命中帖子数。
                hit = sum(1 for text in subset if keyword in text)
                # ↓ 记录。
                merged[keyword] = max(merged.get(keyword, 0), hit)
                # ↓ 累加。
                score += hit
            # ↓ 记录候选。
            candidates.append((score, aspect))
        # ↓ 按得分降序。
        candidates.sort(key=lambda item: -item[0])
        # ↓ 优先选择未使用过的子议题。
        best = None
        # ↓ 遍历候选。
        for score, aspect in candidates:
            # ↓ 跳过已用。
            if aspect.get("code") in used:
                continue
            # ↓ 选中。
            best = aspect
            # ↓ 结束。
            break
        # ↓ 全部用过则退回最高分。
        if best is None:
            best = candidates[0][1] if candidates else None
        # ↓ 记录已用。
        if best is not None:
            used.add(best.get("code"))
        # ↓ 排序取代表词。
        ranked = sorted(merged.items(), key=lambda item: -item[1])
        # ↓ 过滤零命中。
        terms = [word for word, hit in ranked if hit > 0][:6]
        # ↓ 一个都没命中时退回事件关键词。
        if not terms:
            terms = list(topic.get("keywords", []))[:6]
        # ↓ 记录。
        result.append({
            "aspect": (best or {}).get("code", "general"),
            "label_en": (best or {}).get("en", topic.get("title_en", "")),
            "label_zh": (best or {}).get("zh", topic.get("title_zh", "")),
            "terms": terms,
            "size": len(subset),
        })
    # ↓ 返回。
    return result


def macro_f1(report: dict) -> float:
    """从 classification_report 中计算宏平均 F1。"""
    # ↓ 收集每个类别的 F1。
    values = [report[label]["f1"] for label in LABELS if label in report]
    # ↓ 平均；空列表返回 0。
    return float(np.mean(values)) if values else 0.0


def main() -> int:
    """执行完整训练流程并写出模型 JSON。"""
    # ↓ 开始计时。
    started = time.time()
    # ↓ 固定全局随机种子，保证增强数据可复现。
    random.seed(7)
    # ↓ 创建随机数生成器。
    rng = random.Random(7)
    # ↓ 加载数据。
    texts, labels = load_dataset()
    # ↓ 先划分训练/测试，再增强训练集，避免测试集泄漏。
    idx_train, idx_test = [], []
    # ↓ 按标签分层划分：每个类别内部按 80/20 切分，使测试集类别均衡。
    for label in LABELS:
        # ↓ 该类别全部下标。
        group = [i for i, value in enumerate(labels) if value == label]
        # ↓ 打乱顺序。
        rng.shuffle(group)
        # ↓ 20% 进入测试集，至少 1 条。
        n_test = max(1, int(round(len(group) * 0.2)))
        # ↓ 前 n_test 条测试。
        idx_test.extend(group[:n_test])
        # ↓ 其余训练。
        idx_train.extend(group[n_test:])
    # ↓ 训练文本与标签。
    train_texts = [texts[i] for i in idx_train]
    train_labels = [labels[i] for i in idx_train]
    # ↓ 测试文本与标签（不做增强）。
    test_texts = [texts[i] for i in idx_test]
    test_labels = [labels[i] for i in idx_test]
    # ↓ 对训练集做一次增强，提升对同义表达的鲁棒性。
    aug_texts, aug_labels = [], []
    # ↓ 逐条增强。
    for text, label in zip(train_texts, train_labels):
        # ↓ 每条生成 2 个变体。
        variants = augment(text, rng, copies=2)
        # ↓ 记录变体文本。
        aug_texts.extend(variants)
        # ↓ 标签保持一致。
        aug_labels.extend([label] * len(variants))
    # ↓ 合并原始训练集与增强样本。
    fit_texts = train_texts + aug_texts
    # ↓ 合并标签。
    fit_labels = train_labels + aug_labels

    # ------------------------------ TF-IDF ------------------------------
    # ↓ 词表上限 2500：覆盖校园话题常用二元组，同时控制模型体积。
    vectorizer = TFIDF(min_df=1, max_features=2500)
    # ↓ 只在训练集上拟合词表与 IDF，杜绝测试集信息泄漏。
    X_train = vectorizer.fit_transform(fit_texts)
    # ↓ 用同一词表转换测试集。
    X_test = vectorizer.transform(test_texts)
    # ↓ 取词表反查表：下标 → 词。
    terms = [""] * len(vectorizer.vocab)
    # ↓ 遍历词表填充反查表。
    for term, index in vectorizer.vocab.items():
        terms[index] = term
    # ------------------------------ SVM ------------------------------
    # ↓ 学习率 0.05、120 轮、C=0.6：在演示数据上收敛快且间隔足够。
    svm = LinearSVM(lr=0.05, epochs=120, C=0.6, seed=7)
    # ↓ 拟合训练集。
    svm.fit(X_train, np.asarray(fit_labels))
    # ↓ 测试集预测。
    svm_pred = svm.predict(X_test)
    # ↓ 准确率。
    svm_acc = accuracy(test_labels, svm_pred)
    # ↓ 分类报告。
    svm_report = classification_report(test_labels, svm_pred, labels=LABELS)
    # ↓ 混淆矩阵（行=真实，列=预测）。
    svm_cm = confusion_matrix(test_labels, svm_pred, labels=LABELS)
    # ↓ 宏平均 F1。
    svm_f1 = macro_f1(svm_report)

    # ------------------------------ 朴素贝叶斯基线 ------------------------------
    # ↓ 训练 NB。
    nb = MultinomialNB(alpha=1.0).fit(X_train, fit_labels)
    # ↓ 预测。
    nb_pred = nb.predict(X_test)
    # ↓ 准确率。
    nb_acc = accuracy(test_labels, nb_pred)
    # ↓ 报告。
    nb_report = classification_report(test_labels, nb_pred, labels=LABELS)
    # ↓ 混淆矩阵。
    nb_cm = confusion_matrix(test_labels, nb_pred, labels=LABELS)
    # ↓ 宏平均 F1。
    nb_f1 = macro_f1(nb_report)

    # ------------------------------ 分事件聚类（K-Means + GMM） ------------------------------
    # 为什么不把三个事件混在一起聚类：
    #   三个事件的主题词差异太大，混聚类会退化成“按事件分堆”，失去子议题价值；
    #   真实舆情系统也是先按事件分区，再在事件内部发现“价格/卫生/服务”等子话题。
    topics = load_topics()
    # ↓ 帖子所属事件：与 texts 一一对应。
    post_topics = []
    # ↓ 重新读取原始 JSON 以拿到 topic 字段。
    with open(DATA_PATH, "r", encoding="utf-8") as fh:
        # ↓ 帖子列表。
        raw_posts = json.load(fh).get("posts", [])
    # ↓ 填充事件列表。
    for row in raw_posts:
        post_topics.append(str(row.get("topic", "")))
    # ↓ 领域关键词词典：用于给簇挑代表词。
    dictionary = load_keyword_dictionary()
    # ↓ 每个事件的聚类结果。
    clusters_by_topic: dict[str, dict] = {}
    # ↓ 逐事件训练。
    for topic in topics:
        # ↓ 事件代码。
        code = str(topic.get("code", ""))
        # ↓ 该事件的帖子下标。
        subset_idx = [i for i, value in enumerate(post_topics) if value == code]
        # ↓ 该事件的文本。
        subset_texts = [texts[i] for i in subset_idx]
        # ↓ 子议题列表。
        aspects = topic.get("aspects", [])
        # ↓ 子议题关注度分布：只对有命中的帖子聚类，未命中的归入“综合讨论”。
        profiles, mask = aspect_profiles(subset_texts, aspects)
        # ↓ 有命中的文本。
        active_texts = [text for text, keep in zip(subset_texts, mask.tolist()) if keep]
        # ↓ 综合讨论帖子数。
        general_count = int(len(subset_texts) - len(active_texts))
        # ↓ 子议题簇数量：最多 4，样本太少时至少 2。
        k_topic = max(2, min(len(aspects), 4, len(active_texts) // 8 or 2))
        # ↓ K-Means。
        kmeans_topic = KMeans(n_clusters=k_topic, n_init=8, max_iter=120, seed=7)
        # ↓ 拟合非零分布。
        kmeans_topic.fit(profiles)
        # ↓ 簇命名与关键词。
        kmeans_clusters = aspect_cluster_labels(active_texts, kmeans_topic.labels_, k_topic, topic)
        # ↓ 追加综合讨论簇。
        kmeans_clusters.append({
            "aspect": "general",
            "label_en": "General discussion",
            "label_zh": "综合讨论",
            "terms": list(topic.get("keywords", []))[:6],
            "size": general_count,
        })
        # ↓ 各簇规模（含综合讨论）。
        kmeans_sizes = [int((kmeans_topic.labels_ == k).sum()) for k in range(k_topic)] + [general_count]
        # ↓ GMM/EM：与 K-Means 相同的分量数，30 轮迭代。
        gmm_topic = GMM(n_components=k_topic, max_iter=30, seed=7)
        # ↓ 在子议题分布上拟合。
        gmm_topic.fit(profiles)
        # ↓ 责任度。
        resp_topic = gmm_topic.predict_proba(profiles)
        # ↓ 硬分配。
        gmm_labels_topic = resp_topic.argmax(axis=1)
        # ↓ 分量命名。
        gmm_clusters = aspect_cluster_labels(active_texts, gmm_labels_topic, k_topic, topic)
        # ↓ 追加综合讨论。
        gmm_clusters.append({
            "aspect": "general",
            "label_en": "General discussion",
            "label_zh": "综合讨论",
            "terms": list(topic.get("keywords", []))[:6],
            "size": general_count,
        })
        # ↓ 保存该事件的结果（运行时用于展示训练参数）。
        clusters_by_topic[code] = {
            "posts": len(subset_texts),
            "features": "aspect focus distribution (L1-normalised keyword hits)",
            "aspects": [aspect.get("code", "") for aspect in aspects],
            "kmeans": {
                "k": k_topic,
                "inertia": round(float(kmeans_topic.inertia), 4),
                "centers": np.round(kmeans_topic.cluster_centers, 6).tolist(),
                "sizes": kmeans_sizes,
                "clusters": kmeans_clusters,
            },
            "gmm": {
                "components": k_topic,
                "weights": np.round(gmm_topic.weights, 6).tolist(),
                "means": np.round(gmm_topic.means, 6).tolist(),
                "vars": np.round(gmm_topic.vars, 8).tolist(),
                "sizes": [round(float(v), 2) for v in resp_topic.sum(axis=0)] + [float(general_count)],
                "clusters": gmm_clusters,
                "final_log_likelihood": round(float(gmm_topic.log_likelihood_history[-1]), 4),
                "log_likelihood_history": [round(float(v), 2) for v in gmm_topic.log_likelihood_history],
            },
        }

    # ------------------------------ 情感关键词词典 ------------------------------
    # ↓ SVM 类别列顺序。
    class_index = {label: i for i, label in enumerate(svm.classes.tolist())}
    # ↓ “正向证据”权重：positive 列减去 negative 列。
    positive_weights = svm.W[:, class_index["positive"]] - svm.W[:, class_index["negative"]]
    # ↓ “负向证据”权重：negative 列减去 positive 列。
    negative_weights = svm.W[:, class_index["negative"]] - svm.W[:, class_index["positive"]]
    # ↓ 取判别力最强的正向词。
    positive_terms = top_terms(positive_weights, terms, k=25)
    # ↓ 取判别力最强的负向词。
    negative_terms = top_terms(negative_weights, terms, k=25)

    # ------------------------------ 保存模型 ------------------------------
    # ↓ 确保 models 目录存在。
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    # ↓ 模型字典：运行时只需要词表、IDF 与 SVM 参数即可推理。
    model = {
        "version": 1,
        "task": "chinese_social_sentiment_and_topic_clustering",
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "labels": LABELS,
        "vectorizer": {
            "min_df": 1,
            "max_features": 2500,
            "vocab": vectorizer.vocab,
            "idf": [round(float(v), 6) for v in vectorizer.idf.tolist()],
        },
        "svm": {
            "classes": [str(c) for c in svm.classes.tolist()],
            "W": np.round(svm.W, 6).tolist(),
            "b": np.round(svm.b, 6).tolist(),
            "lr": 0.05,
            "epochs": 120,
            "C": 0.6,
        },
        "metrics": {
            "svm": {
                "accuracy": round(float(svm_acc), 4),
                "macro_f1": round(float(svm_f1), 4),
                "per_class": svm_report,
                "confusion": svm_cm.tolist(),
            },
            "nb": {
                "accuracy": round(float(nb_acc), 4),
                "macro_f1": round(float(nb_f1), 4),
                "per_class": nb_report,
                "confusion": nb_cm.tolist(),
            },
            "split": "stratified 80/20 random split, seed 7",
            "train_samples": len(train_texts),
            "augmented_samples": len(aug_texts),
            "test_samples": len(test_texts),
            "seed_posts": len(texts),
        },
        "clusters": {
            "method": "LSA(12) -> KMeans(4) and GMM(4, EM) per event; re-estimated at runtime for live posts",
            "per_topic": clusters_by_topic,
        },
        "lexicon": {
            "positive": positive_terms,
            "negative": negative_terms,
            "dictionary": dictionary,
            "dictionary_size": len(dictionary),
        },
    }
    # ↓ 写文件：ensure_ascii=False 让中文词表可读，indent=1 控制体积。
    with open(MODEL_PATH, "w", encoding="utf-8") as fh:
        json.dump(model, fh, ensure_ascii=False, indent=1)
    # ↓ 训练耗时。
    elapsed = time.time() - started
    # ↓ 控制台输出关键指标，便于构建日志留档。
    print("posts:", len(texts), "| train:", len(train_texts), "+aug", len(aug_texts), "| test:", len(test_texts))
    print("vocab:", len(vectorizer.vocab), "| svm accuracy:", round(float(svm_acc), 4), "macro_f1:",
          round(float(svm_f1), 4))
    print("nb   accuracy:", round(float(nb_acc), 4), "macro_f1:", round(float(nb_f1), 4))
    print("clusters:", {code: info["kmeans"]["sizes"] for code, info in clusters_by_topic.items()})
    print("saved:", MODEL_PATH, "| size:", os.path.getsize(MODEL_PATH), "bytes |", round(elapsed, 2), "s")
    # ↓ 成功退出。
    return 0


# ↓ 直接运行脚本时执行训练。
if __name__ == "__main__":
    # ↓ 用返回值作为退出码，便于构建脚本判断成功与否。
    sys.exit(main())
