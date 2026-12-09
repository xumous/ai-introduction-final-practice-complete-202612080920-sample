# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须用 UTF-8 保存与读取。
"""
train_debate.py —— 训练辩论论点强度模型，并预计算 TF-IDF / LSA 证据索引。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_debate.py

本脚本完成四件事：
1. 从 data_seed/arguments.json 与 corpus.json 抽取可解释的论点特征；
2. 用“人工评分规则”生成连续强度标签，再用岭回归（Ridge）拟合强度分数；
3. 用逻辑回归（Logistic Regression）学习“强论点 / 弱论点”二分类；
4. 对证据语料做 TF-IDF 与 LSA，保存词表、IDF、主题投影矩阵，供运行时检索与评分复用；
5. 同时保存博弈树叶子评估权重（证据、具体性、相关性、谬误惩罚、深度衰减）。

为什么在构建期训练：
- 课程要求运行时完全离线、启动快，因此模型只做推理；
- 论点特征全部可解释，老师可以逐项核对系数；
- 语料固定，预计算 TF-IDF/LSA 可以避免每次请求重复拟合。

输出文件：
- models/debate_strength.json  岭回归系数、逻辑回归权重、指标、博弈评估权重
- models/debate_tfidf.json     TF-IDF 词表/IDF、LSA 投影、语料文档列表
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读取种子 JSON、写出模型 JSON。
import math  # ↑ 计算均方根误差与对数。
import os  # ↑ 路径拼接。
import random  # ↑ 生成确定性的合成扰动样本。
import sys  # ↑ 修改模块搜索路径。
from datetime import datetime, timezone  # ↑ 写入可追溯的训练时间。

# ↓ 把项目根目录加入 sys.path，保证脚本能导入 app.core。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ dirname 两次：ml/ -> 项目根。
sys.path.insert(0, ROOT)
# ↑ 插入到最前面，避免同名包冲突。

import numpy as np  # noqa: E402  ↑ 数值计算；放在 sys.path 之后导入。

from app.core.ml import LSA, LogisticRegression, Ridge, confusion_matrix  # noqa: E402  ↑ 复用平台已测试的实现。
from app.core.nlp import TFIDF, tokenize  # noqa: E402  ↑ 复用离线 NLP 工具。

# ↓ 论点特征名：顺序必须与 app/domain.py 完全一致，否则推理会错位。
FEATURE_NAMES = [
    "evidence_count",  # 0 证据条数（归一化到 0-1）
    "source_diversity",  # 1 证据来源种类（归一化）
    "specificity",  # 2 主张具体性（人工标注）
    "relevance",  # 3 与辩题的相关性（人工标注）
    "clarity",  # 4 表达清晰度（人工标注）
    "impact",  # 5 影响规模（人工标注）
    "fallacy_count",  # 6 谬误标记数量（归一化）
    "quantification",  # 7 是否包含数字或百分比
    "word_count_norm",  # 8 主张长度（归一化）
    "attack_degree",  # 9 可攻击的对手论点数量（归一化）
    "type_fact",  # 10 事实型指示变量
    "type_value",  # 11 价值型指示变量
    "type_policy",  # 12 政策型指示变量
]

# ↓ 强论点阈值：标签 >= 0.765 视为“强”，让正负样本更均衡（约 42% 正类）。
STRONG_THRESHOLD = 0.765

# ↓ 带标签的人工评分公式权重：这是训练标签的来源，而不是模型本身。
LABEL_WEIGHTS = {
    "evidence": 0.26,  # 证据数量最重要。
    "source": 0.08,  # 来源多样性防止单一来源堆砌。
    "specificity": 0.20,  # 具体性让主张可检验。
    "relevance": 0.18,  # 相关性保证不跑题。
    "clarity": 0.10,  # 清晰度影响裁判理解。
    "impact": 0.14,  # 影响规模决定胜负权重。
    "fallacy": -0.24,  # 谬误直接扣分。
    "quantification": 0.04,  # 数据化表达加分。
}

# ↓ 博弈树叶子评估权重：运行时 domain.py 会加载同一份参数，保证训练与搜索一致。
GAME_EVAL_WEIGHTS = {
    "evidence_weight": 0.34,  # 有证据的论点在交锋中更稳。
    "specificity_weight": 0.20,  # 具体主张更难被泛化反驳。
    "relevance_weight": 0.20,  # 相关性决定是否正面回应。
    "impact_weight": 0.16,  # 影响规模决定裁判权重。
    "fallacy_penalty": 0.30,  # 带谬误的论点被反击时损失更大。
    "depth_decay": 0.06,  # 交锋越深，初始优势衰减越多。
    "initiative_bonus": 0.04,  # 最后发言方获得少量主动权。
}


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证训练脚本可诊断。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取，避免中文乱码。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认值。
        return default


def _norm(value: float, cap: float) -> float:
    """把计数特征归一化到 0-1：value/cap 后截断，避免长尾支配模型。"""
    # ↓ 防御除零。
    if cap <= 0:
        # ↓ 非法容量返回 0。
        return 0.0
    # ↓ 线性缩放。
    scaled = float(value) / float(cap)
    # ↓ 截断到 [0,1]。
    return max(0.0, min(1.0, scaled))


def argument_features(arg: dict, corpus_by_id: dict) -> list[float]:
    """把一条论点转换成 13 维数值特征。

    设计原则：
    - 每个特征都能用一句话解释，便于报告与答辩；
    - 计数特征做归一化，避免“证据越多分数无限高”；
    - 类型用 one-hot，让模型学习事实/价值/政策论点的不同权重。
    """
    # ↓ 证据 ID 列表。
    evidence = arg.get("evidence", []) or []
    # ↓ 来源集合：同一机构的多条证据只算一次。
    sources = set()
    # ↓ 遍历证据。
    for cid in evidence:
        # ↓ 查语料。
        doc = corpus_by_id.get(cid)
        # ↓ 存在则记录来源。
        if doc:
            # ↓ 来源字符串。
            sources.add(str(doc.get("source", "")))
    # ↓ 主张文本（英文为主，中文也加入以覆盖双语数字）。
    claim = str(arg.get("claim_en", "")) + " " + str(arg.get("claim_zh", ""))
    # ↓ 是否包含数字或百分号。
    has_number = 1.0 if any(ch.isdigit() for ch in claim) or "%" in claim else 0.0
    # ↓ 词数：用平台的 tokenize 统一中英文口径。
    words = tokenize(claim)
    # ↓ 类型字符串。
    arg_type = str(arg.get("type", "fact"))
    # ↓ 组装特征向量。
    return [
        _norm(len(evidence), 3.0),  # 证据条数
        _norm(len(sources), 3.0),  # 来源多样性
        float(arg.get("specificity", 0.0)),  # 具体性
        float(arg.get("relevance", 0.0)),  # 相关性
        float(arg.get("clarity", 0.0)),  # 清晰度
        float(arg.get("impact", 0.0)),  # 影响规模
        _norm(len(arg.get("fallacies", []) or []), 3.0),  # 谬误数量
        has_number,  # 数据化表达
        _norm(len(words), 32.0),  # 主张长度
        _norm(len(arg.get("attacks", []) or []), 3.0),  # 攻击广度
        1.0 if arg_type == "fact" else 0.0,  # 事实型
        1.0 if arg_type == "value" else 0.0,  # 价值型
        1.0 if arg_type == "policy" else 0.0,  # 政策型
    ]


def label_strength(features: list[float]) -> float:
    """用人工评分公式把特征映射成 0-1 强度标签。

    注意：这是“教师评分规则”，不是模型预测。模型的任务是学习这个规则，
    并在新论点上给出连续分数；因此指标会偏高，报告中需说明标签来源。
    """
    # ↓ 逐项加权，索引与 FEATURE_NAMES 对应。
    score = (
            LABEL_WEIGHTS["evidence"] * features[0]
            + LABEL_WEIGHTS["source"] * features[1]
            + LABEL_WEIGHTS["specificity"] * features[2]
            + LABEL_WEIGHTS["relevance"] * features[3]
            + LABEL_WEIGHTS["clarity"] * features[4]
            + LABEL_WEIGHTS["impact"] * features[5]
            + LABEL_WEIGHTS["fallacy"] * features[6]
            + LABEL_WEIGHTS["quantification"] * features[7]
    )
    # ↓ 截断到合理区间，避免 0 或 1 造成概率饱和。
    return max(0.05, min(0.98, score))


def build_dataset(arguments: list[dict], corpus_by_id: dict, seed: int = 28, copies: int = 24):
    """构造训练集：真实论点 + 确定性扰动样本。

    为什么需要扰动：
    - 只有 48 条真实论点，直接训练容易过拟合；
    - 扰动模拟“同一论点在不同证据强度下”的变化，让线性模型学到稳定斜率；
    - 固定随机种子，结果可复现，老师可重新运行得到相同指标。
    """
    # ↓ 固定随机数发生器。
    rng = random.Random(seed)
    # ↓ 特征矩阵与标签。
    rows: list[list[float]] = []
    targets: list[float] = []
    # ↓ 逐条真实论点。
    for arg in arguments:
        # ↓ 基础特征。
        base = argument_features(arg, corpus_by_id)
        # ↓ 加入原始样本。
        rows.append(base)
        # ↓ 标签。
        targets.append(label_strength(base))
        # ↓ 生成多个扰动副本。
        for _ in range(copies):
            # ↓ 复制，避免修改基础向量。
            noisy = list(base)
            # ↓ 只扰动前 10 个连续特征，类型 one-hot 保持不变。
            for idx in range(10):
                # ↓ 高斯噪声标准差 0.05，足够产生差异又不破坏语义。
                noisy[idx] = max(0.0, min(1.0, noisy[idx] + rng.gauss(0.0, 0.05)))
            # ↓ 追加扰动样本。
            rows.append(noisy)
            # ↓ 用扰动后的特征重新计算标签，保持标签与输入一致。
            targets.append(label_strength(noisy))
    # ↓ 转成 NumPy 数组。
    return np.asarray(rows, dtype=np.float64), np.asarray(targets, dtype=np.float64)


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """均方根误差：衡量连续强度预测的平均偏差。"""
    # ↓ 先算平方误差均值，再开方。
    return float(np.sqrt(np.mean((np.asarray(y_true) - np.asarray(y_pred)) ** 2)))


def f1_binary(y_true, y_pred) -> float:
    """二分类 F1：兼顾精确率与召回率，适合“强论点”这类正类较少的场景。"""
    # ↓ 转整数数组。
    truth = np.asarray(y_true, dtype=int)
    # ↓ 预测。
    pred = np.asarray(y_pred, dtype=int)
    # ↓ 真正例。
    tp = int(((truth == 1) & (pred == 1)).sum())
    # ↓ 假正例。
    fp = int(((truth == 0) & (pred == 1)).sum())
    # ↓ 假负例。
    fn = int(((truth == 1) & (pred == 0)).sum())
    # ↓ 精确率。
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    # ↓ 召回率。
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    # ↓ F1。
    return 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0


def build_tfidf_lsa(corpus: list[dict]):
    """在证据语料上训练 TF-IDF 与 LSA，并返回可序列化的参数。

    TF-IDF：把每条证据转成 L2 归一化向量，余弦相似度用于“相关度”评分。
    LSA：对 TF-IDF 做截断 SVD，得到 8 个语义主题，用于展示聚类与降维。
    """
    # ↓ 文档文本：标题 + 中英引文 + 来源，保证检索能命中关键实体。
    docs = []
    # ↓ 逐条证据。
    for doc in corpus:
        # ↓ 拼接文本。
        text = " ".join([
            str(doc.get("title_en", "")),
            str(doc.get("title_zh", "")),
            str(doc.get("quote_en", "")),
            str(doc.get("quote_zh", "")),
            str(doc.get("source", "")),
        ])
        # ↓ 追加。
        docs.append(text)
    # ↓ 训练 TF-IDF：限制 900 维，控制模型 JSON 体积。
    vectorizer = TFIDF(min_df=1, max_features=900)
    # ↓ 拟合并转换。
    matrix = vectorizer.fit_transform(docs)
    # ↓ 训练 LSA：8 个主题足够展示语义空间。
    lsa = LSA(n_components=8)
    # ↓ 投影。
    projected = lsa.fit_transform(matrix)
    # ↓ 总方差：用于计算解释方差比例。
    total_var = float(np.var(matrix, axis=0).sum()) or 1.0
    # ↓ 保留方差比例。
    explained = float((lsa.singular_values ** 2).sum() / total_var) if lsa.singular_values is not None else 0.0
    # ↓ 返回可 JSON 序列化的结构。
    return {
        "vocab": vectorizer.vocab,  # 词 -> 下标
        "idf": [round(float(v), 6) for v in vectorizer.idf],  # IDF 向量
        "lsa": {
            "n_components": int(lsa.components.shape[1]) if lsa.components is not None else 0,
            "mean": [round(float(v), 6) for v in (lsa.mean if lsa.mean is not None else [])],
            "components": [[round(float(v), 6) for v in row] for row in
                           (lsa.components if lsa.components is not None else [])],
            "singular_values": [round(float(v), 6) for v in
                                (lsa.singular_values if lsa.singular_values is not None else [])],
            "explained_variance": round(explained, 4),
        },
        "documents": [
            {
                "id": doc.get("id"),
                "motion": doc.get("motion"),
                "source": doc.get("source"),
                "year": doc.get("year"),
                "text": docs[i][:1200],
            }
            for i, doc in enumerate(corpus)
        ],
        "projection_sample": [[round(float(v), 4) for v in row] for row in projected[:10]],
        "dimensions": int(matrix.shape[1]),
        "docs": int(matrix.shape[0]),
    }


def evaluate_position(strengths: list[float], fallacies: list[float], depth: int, initiative: float) -> float:
    """博弈树叶子评估函数（训练期定义，运行时 domain.py 复用同一公式）。

    参数：
    - strengths：当前交锋线上“我方论点强度”序列；
    - fallacies：同一序列对应论点的谬误数量归一化值；
    - depth：已进行的交锋层数；
    - initiative：+1 表示最后发言方是我方，-1 表示对手。

    返回 [-1, 1] 的我方优势分数；搜索算法按零和博弈解释该分数。
    """
    # ↓ 空序列表示没有论点，直接中立。
    if not strengths:
        # ↓ 返回 0。
        return 0.0
    # ↓ 平均强度。
    avg = float(np.mean(strengths))
    # ↓ 平均谬误。
    penalty = float(np.mean(fallacies)) if fallacies else 0.0
    # ↓ 证据/具体性/相关性/影响四项在 strength 中已合成，这里加谬误与深度修正。
    score = avg - GAME_EVAL_WEIGHTS["fallacy_penalty"] * penalty
    # ↓ 深度衰减：越深的交锋越接近均势，避免无限放大初始优势。
    score -= GAME_EVAL_WEIGHTS["depth_decay"] * min(depth, 6) / 6.0
    # ↓ 主动权奖励。
    score += GAME_EVAL_WEIGHTS["initiative_bonus"] * initiative
    # ↓ 截断到 [-1,1]。
    return max(-1.0, min(1.0, score))


def main() -> int:
    """训练、评估、保存所有模型产物。"""
    # ↓ 读取论点。
    arguments_doc = _load_json(os.path.join(ROOT, "data_seed", "arguments.json"), {"arguments": []})
    # ↓ 读取语料。
    corpus_doc = _load_json(os.path.join(ROOT, "data_seed", "corpus.json"), {"documents": []})
    # ↓ 取出列表。
    arguments = arguments_doc.get("arguments", [])
    # ↓ 语料列表。
    corpus = corpus_doc.get("documents", [])
    # ↓ 证据索引：id -> 文档。
    corpus_by_id = {doc["id"]: doc for doc in corpus if doc.get("id")}
    # ↓ 防御：没有数据就不产出坏模型。
    if not arguments or not corpus:
        # ↓ 打印错误。
        print("ERROR: data_seed/arguments.json or corpus.json is empty.")
        # ↓ 返回失败码。
        return 1

    # ↓ 构造训练集。
    X, y = build_dataset(arguments, corpus_by_id)
    # ↓ 固定随机划分：80% 训练，20% 测试。
    rng = np.random.default_rng(28)
    # ↓ 打乱下标。
    order = rng.permutation(len(y))
    # ↓ 切分点。
    cut = int(len(y) * 0.8)
    # ↓ 训练下标。
    train_idx = order[:cut]
    # ↓ 测试下标。
    test_idx = order[cut:]
    # ↓ 训练矩阵。
    X_train, y_train = X[train_idx], y[train_idx]
    # ↓ 测试矩阵。
    X_test, y_test = X[test_idx], y[test_idx]

    # ↓ 岭回归：alpha=0.5 在 13 维特征上足够稳定。
    ridge = Ridge(alpha=0.5)
    # ↓ 拟合。
    ridge.fit(X_train, y_train)
    # ↓ 测试集预测。
    pred_test = ridge.predict(X_test)
    # ↓ 训练集预测。
    pred_train = ridge.predict(X_train)
    # ↓ R²：解释方差比例。
    r2 = float(ridge.score(X_test, y_test))
    # ↓ 测试 RMSE。
    test_rmse = rmse(y_test, pred_test)
    # ↓ 训练 RMSE。
    train_rmse = rmse(y_train, pred_train)

    # ↓ 逻辑回归：学习强/弱论点二分类。
    logistic = LogisticRegression(lr=0.35, epochs=700, l2=1e-3, seed=28)
    # ↓ 标签二值化。
    y_train_bin = (y_train >= STRONG_THRESHOLD).astype(int)
    # ↓ 测试标签。
    y_test_bin = (y_test >= STRONG_THRESHOLD).astype(int)
    # ↓ 拟合。
    logistic.fit(X_train, y_train_bin)
    # ↓ 预测。
    logit_pred = logistic.predict(X_test).astype(int)
    # ↓ 准确率。
    logit_acc = float((logit_pred == y_test_bin).mean())
    # ↓ F1。
    logit_f1 = f1_binary(y_test_bin, logit_pred)
    # ↓ 混淆矩阵：行=真实，列=预测。
    cm = confusion_matrix(y_test_bin, logit_pred, labels=[0, 1])
    # ↓ 正类概率用于展示“强论点置信度”。
    proba = logistic.predict_proba(X_test)

    # ↓ 预计算 TF-IDF / LSA。
    tfidf_payload = build_tfidf_lsa(corpus)
    # ↓ 输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保存在。
    os.makedirs(out_dir, exist_ok=True)

    # ↓ 每条真实论点的预测强度：方便前端直接展示，也便于人工抽查。
    strengths = {}
    # ↓ 逐条。
    for arg in arguments:
        # ↓ 特征。
        feats = argument_features(arg, corpus_by_id)
        # ↓ 预测并截断。
        value = float(np.asarray(feats) @ ridge.coef + ridge.intercept)
        # ↓ 保存保留三位小数。
        strengths[arg["id"]] = round(max(0.05, min(0.98, value)), 4)

    # ↓ 模型主体。
    model_payload = {
        "name": "debate argument strength model",
        "features": FEATURE_NAMES,
        "ridge": {
            "alpha": 0.5,
            "coef": [round(float(v), 6) for v in ridge.coef],
            "intercept": round(float(ridge.intercept), 6),
        },
        "logistic": {
            "W": [[round(float(v), 6) for v in row] for row in logistic.W],
            "b": [round(float(v), 6) for v in logistic.b],
            "classes": [int(v) for v in logistic.classes],
        },
        "scoring": {
            "label_weights": LABEL_WEIGHTS,
            "strong_threshold": STRONG_THRESHOLD,
            "strength_range": [0.05, 0.98],
        },
        "game_eval": GAME_EVAL_WEIGHTS,
        "metrics": {
            "samples": int(len(y)),
            "train": int(len(y_train)),
            "test": int(len(y_test)),
            "ridge_r2": round(r2, 4),
            "ridge_rmse": round(test_rmse, 4),
            "ridge_train_rmse": round(train_rmse, 4),
            "logistic_accuracy": round(logit_acc, 4),
            "logistic_f1": round(logit_f1, 4),
            "confusion_matrix": cm.tolist(),
            "positive_rate": round(float(y_test_bin.mean()), 4),
            "mean_positive_proba": round(float(proba[:, 1].mean()), 4) if proba.shape[1] > 1 else 0.0,
        },
        "argument_strengths": strengths,
        "tfidf": {
            "vocabulary": len(tfidf_payload["vocab"]),
            "dimensions": tfidf_payload["dimensions"],
            "documents": tfidf_payload["docs"],
            "lsa_components": tfidf_payload["lsa"]["n_components"],
            "explained_variance": tfidf_payload["lsa"]["explained_variance"],
        },
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "Labels come from a transparent rubric in label_strength(); jittered copies are synthetic, so metrics measure rubric recovery, not human debate outcomes.",
    }
    # ↓ 写强度模型。
    with open(os.path.join(out_dir, "debate_strength.json"), "w", encoding="utf-8") as fh:
        # ↓ 保证中文可读。
        json.dump(model_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 写检索模型。
    with open(os.path.join(out_dir, "debate_tfidf.json"), "w", encoding="utf-8") as fh:
        # ↓ 保留中文。
        json.dump(tfidf_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 控制台摘要：报告里直接引用这些数字。
    print("arguments:", len(arguments), "corpus:", len(corpus))
    print("dataset:", len(y), "features:", len(FEATURE_NAMES))
    print("ridge: R2=%.4f RMSE=%.4f train_RMSE=%.4f" % (r2, test_rmse, train_rmse))
    print("logistic: acc=%.4f F1=%.4f" % (logit_acc, logit_f1))
    print("tfidf vocab:", len(tfidf_payload["vocab"]), "lsa explained:",
          round(tfidf_payload["lsa"]["explained_variance"], 4))
    print("saved:", os.path.join(out_dir, "debate_strength.json"))
    print("saved:", os.path.join(out_dir, "debate_tfidf.json"))
    # ↓ 成功。
    return 0


# ↓ 只有直接运行脚本时才训练；被导入时不产生副作用。
if __name__ == "__main__":
    # ↓ 用返回值作为进程退出码。
    sys.exit(main())
