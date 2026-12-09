# -*- coding: utf-8 -*-
# ↑ UTF-8 编码声明：脚本含中文语料与中文输出。
"""
train_seller.py —— 训练直播评论情感模型（线性 SVM + 多项式朴素贝叶斯）并生成 UCB 先验表。

运行方式（在项目根目录执行）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_seller.py

流程（与课程要求的“合成数据 → 特征工程 → 训练 → 评估 → 保存”一致）：
1. 读取 data_seed/comments.json 的人工标注评论与 products.json 的八个产品；
2. 用“前缀/后缀扰动 + 槽位模板”做数据增强，每类补足到 TARGET_PER_CLASS 条，
   同时保留少部分英文评论，使模型在英文界面下也能工作；
3. 用 app/core/seller.py 的 Featurizer 统计词表与 IDF（训练与推理共用同一实现）；
4. 分层切分 80% 训练 / 20% 测试，保证三类在测试集里的比例与整体一致；
5. 训练线性 SVM（TF-IDF + 合页损失 + L2）与多项式 NB（词频 + 拉普拉斯平滑）；
6. 在测试集上计算准确率、每类 P/R/F1 与混淆矩阵，选准确率更高的作为线上模型；
7. 用 K-Means 对全部训练向量做一次参考聚类，记录惯性、簇大小、主导情感与高频词；
8. 模拟 400 次 UCB 互动，生成每个互动策略的“先验均值 / 被拉动次数 / 平均收益”表；
9. 把所有权重、指标与先验写入 models/seller_models.json（纯 JSON，随 EXE 打包）。

为什么把 NB 也训练并保存：老师可以对比两种模型；运行时若 SVM 权重损坏，还可以自动
降级到 NB，应用不会因为一个模型文件缺失而失去情感分析能力。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写数据与模型 JSON。
import os  # ↑ 路径拼接。
import random  # ↑ 可复现的文本增强与切分。
import sys  # ↑ 修改模块搜索路径。
from datetime import datetime, timezone  # ↑ 记录训练时间。

# ↓ 项目根目录：本文件位于 <root>/ml/，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根插入 sys.path 首位，保证可以直接 import app.core.*。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算。

from app.core import ml  # noqa: E402  ↑ 平台算法库：LinearSVM、KMeans、评估函数。
from app.core import rl  # noqa: E402  ↑ BanditUCB：生成先验与收益表。
from app.core.seller import Featurizer, NaiveBayes  # noqa: E402  ↑ 共享特征器与 NB。

# ↓ 数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 固定随机种子：保证每次训练得到完全一致的数据与权重，便于报告复现。
GEN_SEED = 20261208
# ↓ 每个类别补足到的样本数（不含英文种子）。
TARGET_PER_CLASS = 300
# ↓ 词表上限：700 个特征在体积与表达力之间比较平衡。
MAX_FEATURES = 700
# ↓ 最小文档频率：只出现一次的词多为噪声或笔误。
MIN_DF = 2
# ↓ UCB 模拟次数。
UCB_SIMULATIONS = 400


def load_json(path: str, default):
    """读取 JSON；文件缺失或损坏时返回默认值，保证训练脚本给出明确错误而不是崩溃。"""
    # ↓ 不存在则返回默认值。
    if not os.path.isfile(path):
        # ↓ 明确返回。
        return default
    # ↓ UTF-8 打开。
    with open(path, "r", encoding="utf-8") as handle:
        # ↓ 解析并返回。
        return json.load(handle)


def cjk_len(text: str) -> int:
    """统计字符串中实际可见字符数（用于日志，不影响模型）。"""
    # ↓ 去空白后取长度。
    return len((text or "").strip())


# ============================================================
# 一、数据增强
# ============================================================

# ↓ 正向特征短语：形容口感、物流、包装、价格等具体优点。
POS_FEATURES_ZH = [
    "口感很好", "很新鲜", "包装很精致", "物流很快", "价格实惠", "分量很足",
    "豆香很浓", "甜度刚刚好", "回购三次了", "没有陈味", "检测报告很清楚", "客服回复很快",
]
# ↓ 负向特征短语：价格、物流、品质、服务四类常见抱怨。
NEG_FEATURES_ZH = [
    "有点贵", "发货太慢", "包装压坏了", "有陈味", "口感一般", "太咸了",
    "分量偏少", "客服不回消息", "和直播里不一样", "坏了好几颗", "退款一直不处理", "茶叶碎得厉害",
]
# ↓ 中性特征短语：询问型，不含褒贬。
NEU_FEATURES_ZH = [
    "什么时候发货", "保质期多久", "能开发票吗", "多大一包", "产地在哪里",
    "有优惠券吗", "怎么保存", "可以货到付款吗", "几个人吃合适", "有礼盒装吗",
]

# ↓ 正向模板：{product} 产品名，{origin} 产地，{feature} 特征短语。
POS_TEMPLATES_ZH = [
    "{product}收到了，{feature}",
    "买了{product}，{feature}，很满意",
    "{origin}的{product}确实不一样，{feature}",
    "第一次买{product}，{feature}，会回购",
    "给家里人买的{product}，{feature}",
    "关注主播很久了，这次的{product}{feature}",
]
# ↓ 中性模板：以问句为主，模型需要学会“问句不等于负评”。
NEU_TEMPLATES_ZH = [
    "{product}{feature}？",
    "问一下，{product}{feature}",
    "{product}的{feature}？",
    "刚进来，想了解{product}{feature}",
    "主播能说一下{product}{feature}吗",
]
# ↓ 负向模板：包含“失望、不会再来”等显式负面表达与纯事实抱怨。
NEG_TEMPLATES_ZH = [
    "{product}{feature}",
    "买了{product}，{feature}，有点失望",
    "{product}这次{feature}，不会再买了",
    "{origin}的{product}也就那样，{feature}",
    "说实话{product}{feature}",
]

# ↓ 英文正向特征。
POS_FEATURES_EN = ["tastes great", "very fresh", "well packed", "fast delivery", "good value", "not oily"]
# ↓ 英文负向特征。
NEG_FEATURES_EN = ["is too expensive", "shipping was slow", "the box was crushed", "tastes average", "is too salty",
                   "customer service never replies"]
# ↓ 英文中性特征。
NEU_FEATURES_EN = ["ship", "keep", "come in a gift box", "contain sugar", "need an invoice"]

# ↓ 英文正向模板。
POS_TEMPLATES_EN = [
    "the {product} arrived, it {feature}",
    "ordered {product} twice, it {feature}",
    "very happy with {product}, it {feature}",
    "bought {product} for my parents, it {feature}",
]
# ↓ 英文负向模板。
NEG_TEMPLATES_EN = [
    "{product} {feature}",
    "ordered {product}, {feature}",
    "the {product} {feature}, disappointed",
]
# ↓ 英文中性模板。
NEU_TEMPLATES_EN = [
    "when will {product} {feature}",
    "does {product} {feature}",
    "how long does {product} {feature}",
]

# ↓ 中文评论前缀：模拟不同观众的口吻，提升模型对噪声的鲁棒性。
PREFIXES_ZH = ["", "主播", "姐妹", "老板", "刚进来，", "说真的，", "问一下，", "家里人让我问，"]
# ↓ 中文评论后缀。
SUFFIXES_ZH = ["", "？", "。", "，谢谢", "，求回复", "，等答案", "，急"]
# ↓ 英文前缀。
PREFIXES_EN = ["", "host, ", "hi, ", "quick question, "]


def build_training_rows(seed_comments: list[dict], products: list[dict], rng: random.Random) -> tuple[
    list[str], list[str]]:
    """构造训练集：人工种子 + 扰动增强 + 模板合成，返回 (texts, labels)。

    设计考虑：
    - 只做“加前缀/后缀”的扰动，不改变否定结构，避免把正向改成负向；
    - 模板按产品与特征组合生成，覆盖八个产品的不同卖点与常见抱怨；
    - 每个类别补足到 TARGET_PER_CLASS，使三类先验接近均匀，
      避免模型在“负面评论较少”的偏斜数据上把负面判成中性。
    """
    # ↓ 文本与标签容器。
    texts: list[str] = []
    labels: list[str] = []
    # ↓ 去重集合：同一句重复出现会让模型过拟合。
    seen: set[str] = set()

    def add(text: str, label: str) -> None:
        """内部函数：去重后加入数据集。"""
        # ↓ 归一化空白。
        clean = " ".join((text or "").split()).strip()
        # ↓ 太短的句子丢弃（例如只有一个“？”）。
        if len(clean) < 3:
            # ↓ 返回。
            return
        # ↓ 去重键：小写 + 去空格，避免仅大小写/空格不同。
        key = clean.lower().replace(" ", "")
        # ↓ 已存在则跳过。
        if key in seen:
            # ↓ 返回。
            return
        # ↓ 记录。
        seen.add(key)
        # ↓ 加入。
        texts.append(clean)
        labels.append(label)

    # ↓ 第一步：人工种子（中文原文 + 英文对照）。
    for item in seed_comments:
        # ↓ 中文原文。
        add(item.get("text", ""), item["label"])
        # ↓ 英文对照（如果有），作为独立样本。
        if item.get("text_en"):
            # ↓ 加入。
            add(item["text_en"], item["label"])

    # ↓ 第二步：种子扰动：给每条中文种子随机加前缀与后缀，生成两个变体。
    for item in seed_comments:
        # ↓ 原文。
        base = item.get("text", "")
        # ↓ 标签。
        label = item["label"]
        # ↓ 生成两个变体即可，过多会让某些句子权重过大。
        for _ in range(2):
            # ↓ 前缀与后缀。
            prefix = rng.choice(PREFIXES_ZH)
            # ↓ 后缀。
            suffix = rng.choice(SUFFIXES_ZH)
            # ↓ 拼接。
            add(prefix + base + suffix, label)

    # ↓ 第三步：模板合成，按类别补齐。
    for label, templates, features in (
            ("positive", POS_TEMPLATES_ZH, POS_FEATURES_ZH),
            ("neutral", NEU_TEMPLATES_ZH, NEU_FEATURES_ZH),
            ("negative", NEG_TEMPLATES_ZH, NEG_FEATURES_ZH),
    ):
        # ↓ 当前类别已有数量。
        current = labels.count(label)
        # ↓ 最大尝试次数，防止槽位组合耗尽导致死循环。
        attempts = 0
        # ↓ 补到目标数量。
        while current < TARGET_PER_CLASS and attempts < TARGET_PER_CLASS * 40:
            # ↓ 计数。
            attempts += 1
            # ↓ 随机产品。
            product = rng.choice(products)
            # ↓ 随机特征。
            feature = rng.choice(features)
            # ↓ 随机模板。
            template = rng.choice(templates)
            # ↓ 填充槽位：中文产品名与中文产地。
            sentence = template.format(product=product["name_zh"], origin=product["origin_zh"], feature=feature)
            # ↓ 前加入。
            before = len(texts)
            # ↓ 加入。
            add(sentence, label)
            # ↓ 只有真正新增才更新计数。
            if len(texts) > before:
                # ↓ 计数加一。
                current += 1

    # ↓ 第四步：英文模板，数量较少，只为让模型认识英文关键词。
    for label, templates, features in (
            ("positive", POS_TEMPLATES_EN, POS_FEATURES_EN),
            ("neutral", NEU_TEMPLATES_EN, NEU_FEATURES_EN),
            ("negative", NEG_TEMPLATES_EN, NEG_FEATURES_EN),
    ):
        # ↓ 生成 40 条英文样本。
        for _ in range(40):
            # ↓ 随机产品与特征。
            product = rng.choice(products)
            # ↓ 特征。
            feature = rng.choice(features)
            # ↓ 模板。
            template = rng.choice(templates)
            # ↓ 填充：英文模板使用英文产品名。
            sentence = template.format(product=product["name_en"], feature=feature)
            # ↓ 加英文前缀。
            add(rng.choice(PREFIXES_EN) + sentence, label)
    # ↓ 返回。
    return texts, labels


def stratified_split(texts: list[str], labels: list[str], test_size: float = 0.2, seed: int = 42):
    """分层切分：每个类别按相同比例进入测试集，避免小类别在测试集中缺失。"""
    # ↓ 随机数生成器。
    rng = np.random.default_rng(seed)
    # ↓ 训练/测试下标容器。
    train_idx: list[int] = []
    test_idx: list[int] = []
    # ↓ 逐类别处理。
    for label in sorted(set(labels)):
        # ↓ 该类所有下标。
        indices = np.array([i for i, value in enumerate(labels) if value == label])
        # ↓ 打乱。
        rng.shuffle(indices)
        # ↓ 测试数量（至少 1 条）。
        n_test = max(1, int(round(len(indices) * test_size)))
        # ↓ 前 n_test 条作为测试。
        test_idx.extend(int(i) for i in indices[:n_test])
        # ↓ 其余作为训练。
        train_idx.extend(int(i) for i in indices[n_test:])
    # ↓ 再整体打乱训练顺序，SGD 不会被类别块影响。
    rng.shuffle(train_idx)
    # ↓ 返回文本与标签子集。
    return (
        [texts[i] for i in train_idx],
        [texts[i] for i in test_idx],
        [labels[i] for i in train_idx],
        [labels[i] for i in test_idx],
    )


def evaluate(name: str, y_true: list[str], y_pred: list[str], labels: list[str]) -> dict:
    """计算准确率、每类 P/R/F1 与混淆矩阵，并打印到控制台。"""
    # ↓ 平台函数计算报告。
    report = ml.classification_report(y_true, y_pred, labels)
    # ↓ 混淆矩阵转列表，便于 JSON。
    matrix = ml.confusion_matrix(y_true, y_pred, labels).tolist()
    # ↓ 打印概要。
    print(f"  {name:<4} accuracy={report['accuracy']:.4f}  (n={len(y_true)})")
    # ↓ 逐类打印。
    for label in labels:
        # ↓ 取出指标。
        row = report.get(label, {})
        # ↓ 打印。
        print(
            f"       {label:<8} P={row.get('precision', 0):.3f} R={row.get('recall', 0):.3f} F1={row.get('f1', 0):.3f} n={row.get('support', 0)}")
    # ↓ 返回。
    return {"accuracy": report["accuracy"], "report": {k: v for k, v in report.items() if k != "accuracy"},
            "confusion": matrix}


def build_bandit_tables(tactics: list[dict], seed: int = GEN_SEED) -> dict:
    """生成 UCB 先验与收益模拟表。

    为什么需要先验：真实直播间里不可能让每个策略都冷启动；用离线先验（prior_mean）
    配合伪计数（prior_count=2）初始化，可以让第一场直播就有一个合理的起点，
    同时保留探索空间（伪计数很小，真实反馈会很快覆盖先验）。
    """
    # ↓ 手臂数量。
    n_arms = len(tactics)
    # ↓ 真实收益（模拟环境使用先验均值作为“真值”，用于演示 UCB 能否学回来）。
    true_means = [float(item.get("prior_mean", 0.6)) for item in tactics]
    # ↓ 随机数。
    rng = np.random.default_rng(seed)
    # ↓ 按先验初始化老虎机：counts = 伪计数，values = 均值 × 伪计数。
    bandit = rl.BanditUCB(n_arms)
    # ↓ 逐臂初始化。
    for arm, item in enumerate(tactics):
        # ↓ 伪计数。
        prior_count = int(item.get("prior_count", 2))
        # ↓ 写入计数。
        bandit.counts[arm] = max(1, prior_count)
        # ↓ 写入累计收益。
        bandit.values[arm] = true_means[arm] * bandit.counts[arm]
        # ↓ 总拉动次数。
        bandit.total += bandit.counts[arm]
    # ↓ 模拟互动：每次按 UCB 选臂，观测带噪声的奖励并更新。
    for _ in range(UCB_SIMULATIONS):
        # ↓ 选臂。
        arm = bandit.select()
        # ↓ 奖励 = 真值 + 高斯噪声，裁剪到 [0,1]。
        reward = float(np.clip(true_means[arm] + rng.normal(0.0, 0.10), 0.0, 1.0))
        # ↓ 更新。
        bandit.update(arm, reward)
    # ↓ 先验表。
    prior = []
    # ↓ 收益表。
    payoff = []
    # ↓ 总拉动次数（用于计算份额）。
    total_pulls = max(1, bandit.total)
    # ↓ 逐臂汇总。
    for arm, item in enumerate(tactics):
        # ↓ 先验条目。
        prior.append({
            "arm": arm,
            "key": item["key"],
            "mean": round(true_means[arm], 4),
            "count": int(item.get("prior_count", 2)),
        })
        # ↓ 模拟后的估计均值。
        estimate = bandit.values[arm] / max(1, bandit.counts[arm])
        # ↓ 收益条目。
        payoff.append({
            "arm": arm,
            "key": item["key"],
            "true_mean": round(true_means[arm], 4),
            "pulls": int(bandit.counts[arm]),
            "estimated_mean": round(float(estimate), 4),
            "share": round(bandit.counts[arm] / total_pulls, 4),
        })
    # ↓ 返回。
    return {"simulations": UCB_SIMULATIONS, "prior": prior, "payoff": payoff}


def cluster_reference(featurizer: Featurizer, vectors: np.ndarray, labels: list[str], k: int = 4) -> dict:
    """用 K-Means 做一次参考聚类，记录惯性、簇大小、主导情感与高频词。

    运行时的聚类是在“当前一批评论”上重新训练的（无监督、按需），
    这里的参考聚类用全部训练样本，用于 Method 页面说明算法效果与惯性量级。
    """
    # ↓ 簇数不能超过样本数。
    k = max(1, min(k, len(vectors)))
    # ↓ 训练 K-Means。
    model = ml.KMeans(n_clusters=k, n_init=5, seed=42).fit(vectors)
    # ↓ 结果容器。
    clusters = []
    # ↓ 逐簇汇总。
    for cluster_id in range(k):
        # ↓ 成员下标。
        members = np.where(model.labels_ == cluster_id)[0]
        # ↓ 空簇跳过。
        if len(members) == 0:
            # ↓ 继续。
            continue
        # ↓ 成员标签计数。
        counts = {label: int((np.asarray(labels)[members] == label).sum()) for label in sorted(set(labels))}
        # ↓ 主导情感。
        dominant = max(counts, key=counts.get)
        # ↓ 簇中心。
        center = model.cluster_centers[cluster_id]
        # ↓ 高频词。
        terms = featurizer.top_terms(center, k=4)
        # ↓ 追加。
        clusters.append({
            "cluster": cluster_id,
            "size": int(len(members)),
            "dominant": dominant,
            "counts": counts,
            "top_terms": terms,
        })
    # ↓ 返回。
    return {"k": int(k), "inertia": round(float(model.inertia), 4), "clusters": clusters}


def main() -> int:
    """训练入口：返回进程退出码。"""
    # ↓ 固定 Python random 与 NumPy 的种子，保证数据增强可复现。
    random.seed(GEN_SEED)
    # ↓ 创建随机数对象。
    rng = random.Random(GEN_SEED)
    # ↓ 读取种子评论。
    seed_payload = load_json(os.path.join(SEED_DIR, "comments.json"), {})
    # ↓ 读取产品目录。
    product_payload = load_json(os.path.join(SEED_DIR, "products.json"), {})
    # ↓ 读取策略表。
    tactic_payload = load_json(os.path.join(SEED_DIR, "tactics.json"), {})
    # ↓ 评论列表。
    seed_comments = seed_payload.get("comments") or []
    # ↓ 产品列表。
    products = product_payload.get("products") or []
    # ↓ 策略列表。
    tactics = tactic_payload.get("arms") or []
    # ↓ 校验必要数据。
    if not seed_comments or not products or not tactics:
        # ↓ 明确报错。
        print("Missing seed data: comments.json / products.json / tactics.json")
        # ↓ 非零退出。
        return 2
    # ↓ 构造训练集。
    texts, labels = build_training_rows(seed_comments, products, rng)
    # ↓ 各类别样本数：先算成普通字典，避免在 f-string 里嵌套花括号导致语法歧义。
    label_counts = {label: labels.count(label) for label in sorted(set(labels))}
    # ↓ 打印规模。
    print(f"Dataset: {len(texts)} unique samples, labels={label_counts}")
    # ↓ 分层切分。
    train_texts, test_texts, train_labels, test_labels = stratified_split(texts, labels, test_size=0.2, seed=42)
    # ↓ 打印切分结果。
    print(f"Split: train={len(train_texts)} test={len(test_texts)}")
    # ↓ 训练特征器（只用训练集拟合，测试集不参与，防止信息泄漏）。
    featurizer = Featurizer(min_df=MIN_DF, max_features=MAX_FEATURES)
    # ↓ 拟合词表与 IDF。
    featurizer.fit(train_texts)
    # ↓ 打印词表规模。
    print(f"Vocabulary: {len(featurizer.vocab)} features")
    # ↓ 训练集 TF-IDF。
    X_train = featurizer.transform_many(train_texts, mode="tfidf")
    # ↓ 测试集 TF-IDF。
    X_test = featurizer.transform_many(test_texts, mode="tfidf")
    # ↓ 训练集词频（NB 使用）。
    C_train = featurizer.transform_many(train_texts, mode="counts")
    # ↓ 测试集词频。
    C_test = featurizer.transform_many(test_texts, mode="counts")
    # ↓ 类别顺序：negative < neutral < positive（字母序），与 NB 内部一致。
    labels_order = sorted(set(labels))

    # ------------------------------ 线性 SVM ------------------------------
    print("Training LinearSVM (hinge loss + L2, one-vs-rest)...")
    # ↓ 构造 SVM：学习率 0.05、120 轮、C=0.8；参数在演示规模下较稳。
    svm = ml.LinearSVM(lr=0.05, epochs=120, C=0.8, seed=42)
    # ↓ 训练。
    svm.fit(X_train, train_labels)
    # ↓ 预测。
    svm_pred = [str(value) for value in svm.predict(X_test)]
    # ↓ 评估。
    svm_metrics = evaluate("SVM", test_labels, svm_pred, labels_order)

    # ------------------------------ 多项式 NB ------------------------------
    print("Training Multinomial Naive Bayes (Laplace smoothing alpha=1.0)...")
    # ↓ 构造 NB。
    nb = NaiveBayes(alpha=1.0)
    # ↓ 训练。
    nb.fit(C_train, train_labels)
    # ↓ 预测。
    nb_pred = nb.predict(C_test)
    # ↓ 评估。
    nb_metrics = evaluate("NB", test_labels, nb_pred, labels_order)
    # ↓ 选择准确率更高的模型作为线上主模型。
    active = "svm" if svm_metrics["accuracy"] >= nb_metrics["accuracy"] else "nb"
    # ↓ 打印。
    print(f"Active model: {active.upper()}")

    # ------------------------------ 参考聚类 ------------------------------
    print("Running reference K-Means clustering (k=4)...")
    # ↓ 用训练集 TF-IDF 做参考聚类（运行时会在每批评论上重新训练）。
    cluster_info = cluster_reference(featurizer, X_train, train_labels, k=4)
    # ↓ 打印簇规模。
    print(f"  inertia={cluster_info['inertia']} clusters={[item['size'] for item in cluster_info['clusters']]}")

    # ------------------------------ UCB 先验 ------------------------------
    print("Simulating UCB payoffs for five interaction tactics...")
    # ↓ 生成先验与收益表。
    bandit_tables = build_bandit_tables(tactics)
    # ↓ 每臂拉动次数拼成一行文本，便于确认探索确实发生。
    pull_text = ", ".join(str(item["key"]) + "=" + str(item["pulls"]) for item in bandit_tables["payoff"])
    # ↓ 打印。
    print("  pulls: " + pull_text)

    # ------------------------------ 保存模型 ------------------------------
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 组装模型负载。
    payload = {
        "version": "1.0.0",
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "labels": labels_order,
        "featurizer": featurizer.to_dict(),
        "svm": {
            "W": [[round(float(value), 6) for value in row] for row in svm.W.tolist()],
            "b": [round(float(value), 6) for value in svm.b.tolist()],
            "classes": [str(value) for value in svm.classes.tolist()],
            "lr": svm.lr,
            "epochs": svm.epochs,
            "C": svm.C,
            "metrics": svm_metrics,
        },
        "nb": {
            "model": nb.to_dict(),
            "metrics": nb_metrics,
        },
        "active_model": active,
        "samples": {
            "total": len(texts),
            "train": len(train_texts),
            "test": len(test_texts),
            "by_label": {label: labels.count(label) for label in labels_order},
            "seed_comments": len(seed_comments),
            "augmented": len(texts) - len(seed_comments),
        },
        "cluster_reference": cluster_info,
        "bandit": bandit_tables,
    }
    # ↓ 输出路径。
    model_path = os.path.join(MODEL_DIR, "seller_models.json")
    # ↓ 写文件：保留中文、缩进 2 空格，便于人工检查。
    with open(model_path, "w", encoding="utf-8") as handle:
        # ↓ 序列化。
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    # ↓ 打印文件大小。
    size_kb = os.path.getsize(model_path) / 1024.0
    # ↓ 打印完成。
    print(f"Saved {model_path} ({size_kb:.1f} KB)")
    # ↓ 正常退出。
    return 0


# ↓ 只有直接运行脚本时才执行训练，被 import 时不会自动训练。
if __name__ == "__main__":
    # ↓ 以返回值作为退出码。
    sys.exit(main())
