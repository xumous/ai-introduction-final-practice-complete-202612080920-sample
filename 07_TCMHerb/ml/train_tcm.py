# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本内含中文注释与中文输出，必须用 UTF-8 保存。
"""
train_tcm.py —— 训练“症状 → 方剂”朴素贝叶斯排序模型。

设计说明（与课程要求对应）：
1. 数据来源：只读取 data_seed 下的方剂、症状、舌象、脉象 JSON，完全离线、可复现；
2. 样本构造：以每首方剂自带的症状集合为“正例模板”，按概率保留模板症状、加入少量噪声症状，
   并随机搭配舌象/脉象，模拟真实问诊中“症状不齐、描述有偏差”的情况；
3. 模型：多项式朴素贝叶斯（二值特征 + 拉普拉斯平滑），输出每个方剂的对数先验与对数似然；
4. 评估：固定随机种子划分训练/测试集，报告准确率、Top-3 命中率、宏平均精确率/召回率/F1 与混淆矩阵；
5. 导出：把特征表、类别表、对数概率、训练配置、评估指标与规则统计写入 models/tcm_nb.json，
   运行时的 domain.py 直接加载该 JSON，不依赖训练代码。

为什么用朴素贝叶斯而不是深度模型：
- 症状特征维度不高、标注数据来自知识库，朴素贝叶斯在小样本下稳定；
- 每个症状对每个方剂的贡献可以单独查看，便于在界面上解释“为什么推荐这个方剂”；
- 训练和推理都只需要标准库，打包体积小、启动快。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写 JSON 数据与模型文件。
import math  # ↑ 计算对数概率。
import os  # ↑ 拼接路径、创建模型目录。
import random  # ↑ 固定种子的随机采样，保证训练可复现。
import time  # ↑ 记录训练耗时，写入模型卡片。
from collections import Counter  # ↑ 统计类别与特征频次。
from datetime import datetime, timezone  # ↑ 生成 UTC 训练时间戳。

# ↓ 项目根目录：本脚本位于 <项目根>/ml/train_tcm.py，向上两级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 种子数据目录：方剂、药材、症状、规则都在这里。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录：运行时只读加载。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 输出模型文件名。
MODEL_PATH = os.path.join(MODEL_DIR, "tcm_nb.json")


def load_json(filename: str):
    """从 data_seed 读取 JSON；文件缺失时直接抛错，避免训练出空模型。"""
    # ↓ 拼接完整路径。
    path = os.path.join(SEED_DIR, filename)
    # ↓ 以 UTF-8 打开，保证中文药名可读。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析并返回。
        return json.load(fh)


def build_feature_space(symptoms: dict, formulas: list[dict]) -> list[str]:
    """构造特征表：全部症状 + 舌象 + 脉象，舌象/脉象加前缀避免与症状重名。"""
    # ↓ 症状 ID 列表。
    features = [item["id"] for item in symptoms.get("symptoms", [])]
    # ↓ 舌象特征：前缀 tongue:。
    features.extend(["tongue:" + item["id"] for item in symptoms.get("tongues", [])])
    # ↓ 脉象特征：前缀 pulse:。
    features.extend(["pulse:" + item["id"] for item in symptoms.get("pulses", [])])
    # ↓ 去重并保持顺序（防御数据里出现重复 ID）。
    seen = set()
    # ↓ 结果列表。
    unique = []
    # ↓ 逐项过滤。
    for name in features:
        # ↓ 第一次出现才保留。
        if name not in seen:
            # ↓ 记录。
            seen.add(name)
            # ↓ 追加。
            unique.append(name)
    # ↓ 返回特征表。
    return unique


def formula_features(formula: dict) -> set[str]:
    """把一首方剂转换为正例特征集合。"""
    # ↓ 集合用于快速判断包含关系。
    result = set(formula.get("symptoms", []))
    # ↓ 舌象特征。
    if formula.get("tongue"):
        # ↓ 加前缀。
        result.add("tongue:" + formula["tongue"])
    # ↓ 脉象特征。
    if formula.get("pulse"):
        # ↓ 加前缀。
        result.add("pulse:" + formula["pulse"])
    # ↓ 返回集合。
    return result


def generate_dataset(symptoms: dict, formulas: list[dict], per_class: int = 60, seed: int = 42) -> list[
    tuple[set, str]]:
    """按方剂模板生成带噪声的合成问诊样本。

    参数 per_class 控制每首方剂的样本量；seed 固定后每次运行结果一致。
    """
    # ↓ 初始化随机数生成器。
    rng = random.Random(seed)
    # ↓ 全部症状 ID。
    all_symptoms = [item["id"] for item in symptoms.get("symptoms", [])]
    # ↓ 全部舌象 ID。
    all_tongues = [item["id"] for item in symptoms.get("tongues", [])]
    # ↓ 全部脉象 ID。
    all_pulses = [item["id"] for item in symptoms.get("pulses", [])]
    # ↓ 样本列表。
    dataset: list[tuple[set, str]] = []
    # ↓ 逐首方剂生成样本。
    for formula in formulas:
        # ↓ 该方剂的正例症状。
        positive_symptoms = list(formula.get("symptoms", []))
        # ↓ 该方剂对应的舌象。
        formula_tongue = formula.get("tongue") or ""
        # ↓ 该方剂对应的脉象。
        formula_pulse = formula.get("pulse") or ""
        # ↓ 生成 per_class 条样本。
        for _ in range(per_class):
            # ↓ 当前样本特征集合。
            row: set[str] = set()
            # ↓ 遍历正例症状：以 0.72 的概率保留，模拟“患者漏报”。
            for symptom in positive_symptoms:
                # ↓ 伯努利采样。
                if rng.random() < 0.72:
                    # ↓ 记录症状。
                    row.add(symptom)
            # ↓ 防御：如果所有正例症状都被漏掉，强制补一个，避免空样本。
            if not row:
                # ↓ 随机选一个正例。
                row.add(rng.choice(positive_symptoms))
            # ↓ 遍历非正例症状：以 0.05 的概率加入噪声，模拟“描述不典型”。
            for symptom in all_symptoms:
                # ↓ 正例已经处理过。
                if symptom in positive_symptoms:
                    # ↓ 跳过。
                    continue
                # ↓ 小概率噪声。
                if rng.random() < 0.05:
                    # ↓ 加入。
                    row.add(symptom)
            # ↓ 舌象：以 0.62 的概率与方剂匹配。
            if formula_tongue and rng.random() < 0.62:
                # ↓ 加入匹配舌象。
                row.add("tongue:" + formula_tongue)
            # ↓ 否则随机挑一个舌象，模拟舌象不典型。
            elif all_tongues:
                # ↓ 随机舌象。
                row.add("tongue:" + rng.choice(all_tongues))
            # ↓ 脉象：以 0.62 的概率与方剂匹配。
            if formula_pulse and rng.random() < 0.62:
                # ↓ 加入匹配脉象。
                row.add("pulse:" + formula_pulse)
            # ↓ 否则随机挑一个脉象。
            elif all_pulses:
                # ↓ 随机脉象。
                row.add("pulse:" + rng.choice(all_pulses))
            # ↓ 保存样本与标签。
            dataset.append((row, formula["id"]))
    # ↓ 打乱数据集，避免同类样本连续排列影响划分。
    rng.shuffle(dataset)
    # ↓ 返回。
    return dataset


def train_naive_bayes(dataset: list[tuple[set, str]], features: list[str], labels: list[str],
                      alpha: float = 1.0) -> dict:
    """训练二值多项式朴素贝叶斯，返回可 JSON 序列化的参数字典。"""
    # ↓ 词表大小。
    vocab_size = len(features)
    # ↓ 每个类别的文档数。
    class_doc = Counter(label for _, label in dataset)
    # ↓ 每个类别下每个特征出现的文档数。
    class_feature = {label: Counter() for label in labels}
    # ↓ 逐样本累计。
    for row, label in dataset:
        # ↓ 遍历样本特征。
        for feature in row:
            # ↓ 只统计词表内的特征，防止脏数据引入未知特征。
            if feature in features:
                # ↓ 频次加一（二值特征，每个样本最多计一次）。
                class_feature[label][feature] += 1
    # ↓ 总样本数。
    total_docs = max(1, sum(class_doc.values()))
    # ↓ 对数先验。
    log_prior: dict[str, float] = {}
    # ↓ 每个类别的特征总计数（用于拉普拉斯平滑的分母）。
    class_total: dict[str, int] = {}
    # ↓ 对数似然。
    log_likelihood: dict[str, dict[str, float]] = {}
    # ↓ 逐类别计算。
    for label in labels:
        # ↓ 文档数，防止零除。
        docs = class_doc.get(label, 0)
        # ↓ 先验概率；加一平滑避免 log(0)。
        log_prior[label] = math.log((docs + 1.0) / (total_docs + len(labels)))
        # ↓ 该类别特征总计数。
        total = sum(class_feature[label].values())
        # ↓ 保存总计数。
        class_total[label] = total
        # ↓ 平滑分母：总计数 + alpha * 词表大小。
        denominator = total + alpha * vocab_size
        # ↓ 当前类别的似然表。
        table: dict[str, float] = {}
        # ↓ 逐特征计算条件概率。
        for feature in features:
            # ↓ 计数。
            count = class_feature[label].get(feature, 0)
            # ↓ 拉普拉斯平滑后的概率。
            probability = (count + alpha) / denominator
            # ↓ 取对数。
            table[feature] = math.log(probability)
        # ↓ 保存。
        log_likelihood[label] = table
    # ↓ 返回模型参数。
    return {
        "alpha": alpha,
        "vocab_size": vocab_size,
        "class_doc": dict(class_doc),
        "class_total": class_total,
        "log_prior": log_prior,
        "log_likelihood": log_likelihood,
    }


def predict_scores(model: dict, row: set[str]) -> dict[str, float]:
    """对一个样本计算所有类别的对数后验分数。"""
    # ↓ 结果。
    scores: dict[str, float] = {}
    # ↓ 遍历类别。
    for label, prior in model["log_prior"].items():
        # ↓ 从先验开始。
        score = prior
        # ↓ 当前类别的似然表。
        table = model["log_likelihood"][label]
        # ↓ 累加样本中每个特征的似然。
        for feature in row:
            # ↓ 未知特征忽略（运行时可能收到词表外的输入）。
            if feature in table:
                # ↓ 累加。
                score += table[feature]
        # ↓ 保存。
        scores[label] = score
    # ↓ 返回。
    return scores


def predict_topk(model: dict, row: set[str], k: int = 3) -> list[str]:
    """返回对数后验最高的前 k 个类别。"""
    # ↓ 计算分数。
    scores = predict_scores(model, row)
    # ↓ 按分数降序排序。
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    # ↓ 取前 k 个类别名。
    return [label for label, _ in ordered[:k]]


def evaluate(model: dict, test_set: list[tuple[set, str]], labels: list[str]) -> dict:
    """在测试集上计算准确率、Top-3、逐类指标与混淆矩阵。"""
    # ↓ 混淆矩阵：真实类别 -> 预测类别 -> 次数。
    confusion = {label: Counter() for label in labels}
    # ↓ 正确数。
    correct = 0
    # ↓ Top-3 命中数。
    top3_hits = 0
    # ↓ 遍历测试集。
    for row, truth in test_set:
        # ↓ 计算排名。
        ranked = predict_topk(model, row, k=len(labels))
        # ↓ 预测类别。
        prediction = ranked[0]
        # ↓ 混淆矩阵累加。
        confusion[truth][prediction] += 1
        # ↓ 判断是否命中。
        if prediction == truth:
            # ↓ 正确数加一。
            correct += 1
        # ↓ 判断 Top-3。
        if truth in ranked[:3]:
            # ↓ 命中数加一。
            top3_hits += 1
    # ↓ 测试集大小。
    total = max(1, len(test_set))
    # ↓ 逐类精确率、召回率、F1。
    per_class = {}
    # ↓ 遍历类别。
    for label in labels:
        # ↓ 真正例。
        tp = confusion[label][label]
        # ↓ 预测为该类的总数。
        predicted = sum(confusion[other][label] for other in labels)
        # ↓ 真实为该类的总数。
        actual = sum(confusion[label].values())
        # ↓ 精确率。
        precision = tp / predicted if predicted else 0.0
        # ↓ 召回率。
        recall = tp / actual if actual else 0.0
        # ↓ F1。
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        # ↓ 保存。
        per_class[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": actual,
        }
    # ↓ 宏平均。
    macro_precision = sum(item["precision"] for item in per_class.values()) / max(1, len(labels))
    # ↓ 宏平均召回率。
    macro_recall = sum(item["recall"] for item in per_class.values()) / max(1, len(labels))
    # ↓ 宏平均 F1。
    macro_f1 = sum(item["f1"] for item in per_class.values()) / max(1, len(labels))
    # ↓ 返回指标。
    return {
        "accuracy": round(correct / total, 4),
        "top3_accuracy": round(top3_hits / total, 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "macro_f1": round(macro_f1, 4),
        "test_size": len(test_set),
        "per_class": per_class,
        "confusion_matrix": {label: dict(confusion[label]) for label in labels},
    }


def top_features(model: dict, labels: list[str], k: int = 6) -> dict[str, list[str]]:
    """为每个方剂找出最具区分度的特征，写入模型卡片供界面展示。"""
    # ↓ 结果。
    result: dict[str, list[str]] = {}
    # ↓ 遍历类别。
    for label in labels:
        # ↓ 当前类别的似然表。
        table = model["log_likelihood"][label]
        # ↓ 按对数似然降序，取前 k 个；这些特征最能代表该方剂。
        ordered = sorted(table.items(), key=lambda item: item[1], reverse=True)
        # ↓ 只保存特征名。
        result[label] = [name for name, _ in ordered[:k]]
    # ↓ 返回。
    return result


def main() -> None:
    """训练入口：读取数据、生成样本、训练、评估、保存模型。"""
    # ↓ 记录开始时间。
    started = time.time()
    # ↓ 读取症状目录。
    symptoms = load_json("symptoms.json")
    # ↓ 读取方剂库。
    formulas = load_json("formulas.json")["formulas"]
    # ↓ 读取规则库，仅用于写入“规则统计”文档。
    rules = load_json("rules.json")
    # ↓ 特征表。
    features = build_feature_space(symptoms, formulas)
    # ↓ 类别表（方剂 ID）。
    labels = [item["id"] for item in formulas]
    # ↓ 每类样本量。
    per_class = 60
    # ↓ 生成数据集。
    dataset = generate_dataset(symptoms, formulas, per_class=per_class, seed=42)
    # ↓ 固定划分种子，保证评估可复现。
    split_rng = random.Random(2026)
    # ↓ 复制一份再打乱，避免修改原列表。
    shuffled = dataset[:]
    # ↓ 打乱。
    split_rng.shuffle(shuffled)
    # ↓ 测试集比例 20%。
    test_size = max(len(labels), int(len(shuffled) * 0.2))
    # ↓ 测试集。
    test_set = shuffled[:test_size]
    # ↓ 训练集。
    train_set = shuffled[test_size:]
    # ↓ 训练模型。
    model = train_naive_bayes(train_set, features, labels, alpha=1.0)
    # ↓ 评估。
    metrics = evaluate(model, test_set, labels)
    # ↓ 保存每类最有区分度的特征。
    signature_features = top_features(model, labels, k=6)
    # ↓ 组装导出结构。
    payload = {
        "name": "tcm_symptom_naive_bayes",
        "version": 1,
        "algorithm": "Multinomial Naive Bayes with binary symptom features and Laplace smoothing",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "feature_count": len(features),
        "features": features,
        "labels": labels,
        "label_count": len(labels),
        "alpha": model["alpha"],
        "vocab_size": model["vocab_size"],
        "log_prior": model["log_prior"],
        "log_likelihood": model["log_likelihood"],
        "class_doc": model["class_doc"],
        "class_total": model["class_total"],
        "training": {
            "per_class": per_class,
            "total_samples": len(dataset),
            "train_size": len(train_set),
            "test_size": len(test_set),
            "split_seed": 2026,
            "sample_seed": 42,
            "symptom_keep_probability": 0.72,
            "noise_probability": 0.05,
            "tongue_match_probability": 0.62,
            "pulse_match_probability": 0.62,
            "duration_seconds": round(time.time() - started, 3),
        },
        "metrics": metrics,
        "signature_features": signature_features,
        "rule_documentation": {
            "incompatibility_pairs": len(rules.get("incompatibilities", [])),
            "antagonism_pairs": len(rules.get("antagonisms", [])),
            "pregnancy_cautions": len(rules.get("pregnancy_cautions", [])),
            "overdose_limits": len(rules.get("overdose_limits", [])),
            "engine": "predicate-logic forward chaining over herb-presence facts",
            "note_en": "The scoring model only ranks candidates. Safety is decided separately by the forward-chaining rule engine.",
            "note_zh": "打分模型只负责候选排序，安全性由前向推理规则引擎独立判定。",
        },
    }
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 写入模型 JSON，保留中文，缩进便于人工检查。
    with open(MODEL_PATH, "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 打印训练摘要，便于课程报告记录真实指标。
    print("=" * 64)
    print("TCM Naive Bayes training finished")
    print("formulas:", len(labels), "| features:", len(features), "| samples:", len(dataset))
    print("train:", len(train_set), "| test:", len(test_set))
    print("accuracy:", metrics["accuracy"], "| top3:", metrics["top3_accuracy"])
    print("macro precision:", metrics["macro_precision"], "| recall:", metrics["macro_recall"], "| f1:",
          metrics["macro_f1"])
    print("model saved to:", MODEL_PATH)
    print("=" * 64)


# ↓ 只有直接运行脚本时才执行训练；被导入时不产生副作用。
if __name__ == "__main__":
    # ↓ 调用主函数。
    main()
