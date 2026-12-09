# -*- coding: utf-8 -*-
# ↑ 编码声明：本脚本含大量中文注释，必须用 UTF-8 保存。
"""
train_advisor.py —— 训练智能投顾的“问卷 → 风险画像”模型，并预计算组合参数。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_advisor.py

为什么在构建期训练：
1. 课程要求模型事先训练好，EXE 运行时只做推理，启动快且结果可复现；
2. 问卷答案本身就是结构化数值（每个选项已归一化到 0..1），
   用逻辑回归学习“线性风险分数”，用决策树学习“可读的阈值规则”，两者互补；
3. 组合优化需要的期望收益、波动率、相关系数来自 data_seed/assets.json，
   本脚本把它们换算成协方差矩阵，并保存蒙特卡洛参数，运行时无需重复推导。

生成的文件：
- models/advisor_logreg.json   逻辑回归权重、标准化参数、评估指标
- models/advisor_tree.json     决策树结构、特征名、类别、评估指标
- models/advisor_meta.json     两模型对比、混淆矩阵、宏平均 F1、数据生成说明
- models/portfolio_model.json  6 类资产的 μ、Σ、相关系数、风险厌恶与战略配置、蒙特卡洛参数
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import itertools  # ↑ 枚举问卷选项的全部组合，保证训练数据覆盖整个输入空间。
import json  # ↑ 读取种子 JSON、保存模型 JSON。
import os  # ↑ 拼接路径、创建 models 目录。
import sys  # ↑ 修改 sys.path 以导入 app.core。

# ↓ 项目根目录：本文件在 <根>/ml/ 下，向上两级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入模块搜索路径，保证能 import app.core.ml。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算、协方差与标准化。

# ↓ 复用平台已实现并测试过的逻辑回归、决策树与评估函数。
from app.core.ml import (  # noqa: E402
    DecisionTree,
    LogisticRegression,
    accuracy,
    classification_report,
    confusion_matrix,
    softmax,
    standardize,
    train_test_split,
)

# ↓ 固定随机种子：任何一次重新训练都得到同样的模型与指标，便于报告复现。
SEED = 20261208
# ↓ 风险画像的四个类别，顺序即业务展示顺序。
LABELS = ["conservative", "balanced", "growth", "aggressive"]
# ↓ 每个特征的业务含义，写入模型文件供前端展示。
FEATURE_LABELS = {
    "age": {"en": "Age group", "zh": "年龄段"},
    "horizon": {"en": "Investment horizon", "zh": "投资期限"},
    "income_stability": {"en": "Income stability", "zh": "收入稳定性"},
    "loss_tolerance": {"en": "Loss tolerance", "zh": "亏损容忍度"},
    "experience": {"en": "Experience", "zh": "投资经验"},
    "goal": {"en": "Goal", "zh": "理财目标"},
    "risk_score": {"en": "Weighted risk score", "zh": "加权风险分数"},
}


def load_json(name: str) -> dict:
    """从 data_seed 读取种子文件；缺失时直接报错，避免训练出“空模型”。"""
    # ↓ 完整路径。
    path = os.path.join(ROOT, "data_seed", name)
    # ↓ UTF-8 读取，保证中文正常。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 返回解析后的字典。
        return json.load(fh)


def build_feature_options(questionnaire: dict) -> tuple[list[str], list[list[float]]]:
    """提取每个问题的候选数值，用于枚举组合。

    问卷的每个选项已经带有 0..1 的 value，直接使用这些真实可选值训练，
    可以保证模型见到的输入分布与用户提交时完全一致。
    """
    # ↓ 特征顺序由问卷文件声明，训练与推理必须共用同一顺序。
    features = list(questionnaire["feature_order"])
    # ↓ 逐题收集去重后的选项值。
    options: list[list[float]] = []
    # ↓ 建立 id -> 题目 的映射，避免依赖题目数组顺序。
    by_id = {q["id"]: q for q in questionnaire["questions"]}
    # ↓ 按特征顺序遍历。
    for feature in features:
        # ↓ 取题目。
        question = by_id[feature]
        # ↓ 收集值并去重、排序，保证可复现。
        values = sorted({float(opt["value"]) for opt in question["options"]})
        # ↓ 追加。
        options.append(values)
    # ↓ 返回特征名与候选值。
    return features, options


def build_dataset(questionnaire: dict):
    """合成“问卷答案 → 风险画像”数据集。

    做法：
    1. 枚举 6 个问题所有选项组合（本项目共 5×5×4×5×4×4 = 8000 种）；
    2. 按问卷声明的权重计算加权风险分数；
    3. 把 6 个答案与风险分数一起作为 7 维特征。风险分数是问卷评分层的输出，
       显式提供给模型可以避免决策树用大量轴对齐切分去逼近一个线性边界；
    4. 用分数区间映射到 4 个画像；
    5. 对 4% 的样本做“相邻类别翻转”，模拟真实问卷中边界样本的歧义，
       使评估指标不会虚假地等于 100%，更接近真实场景。
    """
    # ↓ 特征与候选值（只含 6 个问题）。
    features, options = build_feature_options(questionnaire)
    # ↓ 权重。
    weights = questionnaire["feature_weights"]
    # ↓ 权重向量，与特征顺序一致。
    weight_vec = np.asarray([float(weights[f]) for f in features], dtype=np.float64)
    # ↓ 画像分界：保守 <0.38，稳健 <0.58，成长 <0.78，其余进取。
    cuts = [0.38, 0.58, 0.78]
    # ↓ 枚举全部组合：itertools.product 等价于嵌套循环，但更简洁。
    combos = list(itertools.product(*options))
    # ↓ 六个答案的特征矩阵。
    answers = np.asarray(combos, dtype=np.float64)
    # ↓ 原始加权分数：评分层的结果，也是数据标签的依据。
    scores = answers @ weight_vec
    # ↓ 建模特征 = 六个答案 + 风险分数（第 7 列）。
    X = np.column_stack([answers, scores])
    # ↓ 标签索引：searchsorted 返回分数应落入的区间编号。
    y = np.searchsorted(np.asarray(cuts), scores, side="right")
    # ↓ 固定随机数生成器。
    rng = np.random.default_rng(SEED)
    # ↓ 生成 4% 的翻转掩码。
    flip = rng.random(len(y)) < 0.04
    # ↓ 翻转时随机向左或向右移动一个类别，模拟边界歧义。
    shift = rng.choice(np.asarray([-1, 1]), size=len(y))
    # ↓ 应用翻转，并裁剪到 0..3，防止越界。
    y = np.where(flip, np.clip(y + shift, 0, 3), y)
    # ↓ 把整数索引转成业务标签字符串。
    labels = np.asarray([LABELS[int(i)] for i in y])
    # ↓ 返回特征、标签、分数与组合数，供训练与报告使用。
    return features, X, labels, scores, combos


def metrics_for(y_true, y_pred, labels: list[str]) -> dict:
    """计算准确率、宏平均 F1 与分类报告。"""
    # ↓ 逐类别报告。
    report = classification_report(y_true, y_pred, labels=labels)
    # ↓ 宏平均 F1：四个类别 F1 的算术平均，避免类别不平衡掩盖弱势类别。
    macro_f1 = float(np.mean([report[label]["f1"] for label in labels]))
    # ↓ 混淆矩阵，行是真实类别，列是预测类别。
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    # ↓ 返回结构化指标。
    return {
        "accuracy": round(float(accuracy(y_true, y_pred)), 4),
        "macro_f1": round(macro_f1, 4),
        "per_class": {label: report[label] for label in labels},
        "confusion_matrix": cm.tolist(),
    }


def log_loss(y_true, proba: np.ndarray, labels: list[str]) -> float:
    """多分类交叉熵：衡量概率质量，而不仅是“是否猜对”。"""
    # ↓ 标签到列下标。
    index = {label: i for i, label in enumerate(labels)}
    # ↓ 取真实类别对应的概率。
    picked = np.asarray([proba[i, index[str(label)]] for i, label in enumerate(y_true)])
    # ↓ 限制到很小的正数，避免 log(0)。
    picked = np.clip(picked, 1e-12, 1.0)
    # ↓ 负对数似然均值。
    return float(-np.mean(np.log(picked)))


def build_portfolio_model(assets_doc: dict, glide_doc: dict) -> dict:
    """把资产假设换算成协方差矩阵，并保存蒙特卡洛参数。"""
    # ↓ 资产列表，顺序就是权重向量的顺序。
    assets = assets_doc["assets"]
    # ↓ 资产数量。
    n = len(assets)
    # ↓ 期望收益向量 μ。
    mu = np.asarray([float(a["expected_return"]) for a in assets], dtype=np.float64)
    # ↓ 波动率向量。
    vols = np.asarray([float(a["volatility"]) for a in assets], dtype=np.float64)
    # ↓ 相关系数矩阵。
    corr = np.asarray(assets_doc["correlation_matrix"], dtype=np.float64)
    # ↓ 用 σ_i σ_j ρ_ij 构造协方差矩阵 Σ。
    cov = np.outer(vols, vols) * corr
    # ↓ 数值上强制对称，消除浮点误差。
    cov = (cov + cov.T) / 2.0
    # ↓ 检查正定性：Cholesky 分解成功才说明矩阵可用于蒙特卡洛。
    np.linalg.cholesky(cov + np.eye(n) * 1e-10)
    # ↓ 验证每条战略配置之和为 1 且落在上下限内。
    for profile in glide_doc["profiles"]:
        # ↓ 按资产顺序取权重。
        w = np.asarray([float(profile["glidepath"][a["id"]]) for a in assets], dtype=np.float64)
        # ↓ 和必须为 1（允许极小浮点误差）。
        assert abs(w.sum() - 1.0) < 1e-9, profile["id"] + " glidepath does not sum to 1"
        # ↓ 逐资产检查上下限。
        for i, a in enumerate(assets):
            # ↓ 越界直接报错，避免训练出不可行的战略配置。
            assert float(a["min_weight"]) - 1e-9 <= w[i] <= float(a["max_weight"]) + 1e-9
    # ↓ 返回可 JSON 序列化的组合模型。
    return {
        "asset_ids": [a["id"] for a in assets],
        "asset_names": [{"en": a["name_en"], "zh": a["name_zh"]} for a in assets],
        "mu": mu.tolist(),
        "volatility": vols.tolist(),
        "correlation": corr.tolist(),
        "covariance": cov.tolist(),
        "risk_free_rate": float(assets_doc["risk_free_rate"]),
        "profiles": glide_doc["profiles"],
        "monte_carlo": {
            "n_paths": 2000,
            "default_horizon_years": 10,
            "max_horizon_years": 30,
            "seed": SEED,
            "model": "correlated multivariate normal annual returns with annual rebalancing",
        },
        "note": "Teaching assumptions; not forecasts and not investment advice.",
    }


def main() -> int:
    """训练两个分类器、评估、保存模型与组合参数。"""
    # ↓ 读取问卷。
    questionnaire = load_json("questionnaire.json")
    # ↓ 读取资产假设。
    assets_doc = load_json("assets.json")
    # ↓ 读取战略配置。
    glide_doc = load_json("glidepaths.json")
    # ↓ 构造数据集。
    features, X, y, scores, combos = build_dataset(questionnaire)
    # ↓ 模型特征在六个答案之后追加评分层输出，顺序必须与推理端完全一致。
    features = features + ["risk_score"]
    # ↓ 划分训练/测试集：固定种子保证可复现。
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, seed=SEED)
    # ↓ 标准化：逻辑回归对尺度敏感；均值与标准差会写入模型，推理时复用。
    X_tr_s, mean, std = standardize(X_tr)
    # ↓ 用训练集的均值/标准差变换测试集，绝不能重新拟合测试集。
    X_te_s = (X_te - mean) / std
    # ↓ 训练逻辑回归：多分类 softmax + 交叉熵，900 轮足以收敛。
    logreg = LogisticRegression(lr=0.25, epochs=900, l2=1e-3, seed=SEED)
    # ↓ 拟合。
    logreg.fit(X_tr_s, y_tr)
    # ↓ 训练集预测。
    lr_train_pred = logreg.predict(X_tr_s)
    # ↓ 测试集预测。
    lr_test_pred = logreg.predict(X_te_s)
    # ↓ 测试集概率；列顺序由 logreg.classes 决定（按字母序），不是 LABELS 顺序。
    lr_test_proba = logreg.predict_proba(X_te_s)
    # ↓ 逻辑回归指标。
    lr_metrics = metrics_for(y_te, lr_test_pred, LABELS)
    # ↓ 训练集准确率，用于观察是否过拟合。
    lr_train_acc = round(float(accuracy(y_tr, lr_train_pred)), 4)
    # ↓ 交叉熵：必须按模型自己的类别顺序取列，否则会读到错误的概率。
    lr_loss = round(log_loss(y_te, lr_test_proba, [str(c) for c in logreg.classes.tolist()]), 4)
    # ↓ 训练决策树：风险分数已提供，深度 5 足够表达四个区间并保留少量修正规则。
    tree = DecisionTree(max_depth=5, min_samples=8)
    # ↓ 决策树不需要标准化，直接用原始 0..1 特征，阈值更易解释。
    tree.fit(X_tr, y_tr)
    # ↓ 训练集预测。
    tree_train_pred = tree.predict(X_tr)
    # ↓ 测试集预测。
    tree_test_pred = tree.predict(X_te)
    # ↓ 决策树指标。
    tree_metrics = metrics_for(y_te, tree_test_pred, LABELS)
    # ↓ 训练集准确率。
    tree_train_acc = round(float(accuracy(y_tr, tree_train_pred)), 4)
    # ↓ 两模型在测试集上的预测一致率：一致率高说明结论稳健。
    agreement = round(float(np.mean(lr_test_pred == tree_test_pred)), 4)
    # ↓ 软投票集成：决策树占 60%，逻辑回归占 40%。
    #    树在评分边界上更准确，逻辑回归提供平滑概率，二者互补。
    tree_proba_test = tree.predict_proba(X_te)
    # ↓ 决策树的概率列按类别字母序排列，与 logreg.classes 一致。
    tree_classes = sorted({str(v) for v in y_tr.tolist()})
    # ↓ 防御：若某类别在训练集缺席，列数会不一致，此时退化为纯逻辑回归。
    if len(tree_classes) != len(LABELS):
        # ↓ 直接用逻辑回归概率。
        ensemble_proba = lr_test_proba
    else:
        # ↓ 加权平均两路概率。
        ensemble_proba = 0.6 * tree_proba_test + 0.4 * lr_test_proba
    # ↓ 归一化，防止浮点误差。
    ensemble_proba = ensemble_proba / np.maximum(ensemble_proba.sum(axis=1, keepdims=True), 1e-12)
    # ↓ 集成预测：取概率最大的类别，再映射回业务标签。
    ensemble_pred = np.asarray([tree_classes[int(i)] for i in np.argmax(ensemble_proba, axis=1)])
    # ↓ 集成指标。
    ensemble_metrics = metrics_for(y_te, ensemble_pred, LABELS)
    # ↓ 集成交叉熵：列顺序使用 tree_classes（与概率矩阵一致）。
    ensemble_loss = round(log_loss(y_te, ensemble_proba, tree_classes), 4)
    # ↓ 逻辑回归权重矩阵 (n_features, n_classes)。
    W = logreg.W.tolist()
    # ↓ 偏置向量。
    b = logreg.b.tolist()
    # ↓ 特征重要性：树的分裂增益归一化后即为重要性。
    importance = tree.importance.tolist() if tree.importance is not None else [0.0] * len(features)
    # ↓ 输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保存在。
    os.makedirs(out_dir, exist_ok=True)
    # ↓ 逻辑回归模型文件。
    logreg_payload = {
        "version": 1,
        "algorithm": "multinomial logistic regression (softmax)",
        "features": features,
        "feature_labels": FEATURE_LABELS,
        "labels": LABELS,
        "classes": [str(c) for c in logreg.classes.tolist()],
        "mean": mean.tolist(),
        "std": std.tolist(),
        "W": W,
        "b": b,
        "train_accuracy": lr_train_acc,
        "metrics": lr_metrics,
        "log_loss": lr_loss,
        "samples": int(len(y)),
        "train_samples": int(len(y_tr)),
        "test_samples": int(len(y_te)),
        "seed": SEED,
        "hyperparameters": {"learning_rate": 0.25, "epochs": 900, "l2": 1e-3},
    }
    # ↓ 写入逻辑回归文件。
    with open(os.path.join(out_dir, "advisor_logreg.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文特征说明。
        json.dump(logreg_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 决策树模型文件。
    tree_payload = {
        "version": 1,
        "algorithm": "CART decision tree (Gini impurity)",
        "features": features,
        "feature_labels": FEATURE_LABELS,
        "labels": LABELS,
        "tree": tree.export(),
        "feature_importance": [round(float(v), 4) for v in importance],
        "train_accuracy": tree_train_acc,
        "metrics": tree_metrics,
        "samples": int(len(y)),
        "train_samples": int(len(y_tr)),
        "test_samples": int(len(y_te)),
        "seed": SEED,
        "hyperparameters": {"max_depth": 5, "min_samples": 8},
    }
    # ↓ 写入决策树文件。
    with open(os.path.join(out_dir, "advisor_tree.json"), "w", encoding="utf-8") as fh:
        # ↓ 保留中文。
        json.dump(tree_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 组合模型。
    portfolio = build_portfolio_model(assets_doc, glide_doc)
    # ↓ 写入组合模型。
    with open(os.path.join(out_dir, "portfolio_model.json"), "w", encoding="utf-8") as fh:
        # ↓ 资产名称含中文，必须保留原文。
        json.dump(portfolio, fh, ensure_ascii=False, indent=2)
    # ↓ 汇总元数据：报告与 Method 页面直接读取。
    meta_payload = {
        "version": 1,
        "generated_by": "ml/train_advisor.py",
        "dataset": {
            "samples": int(len(y)),
            "combinations": len(combos),
            "label_noise": 0.04,
            "score_weights": questionnaire["feature_weights"],
            "score_cuts": [0.38, 0.58, 0.78],
            "note": "All option combinations of the six questionnaire questions. Each sample carries the six normalised answers plus the weighted risk score as a seventh feature. Labels are score bands with 4% adjacent-class noise.",
        },
        "logreg": {
            "algorithm": "multinomial logistic regression (softmax)",
            "train_accuracy": lr_train_acc,
            "test_accuracy": lr_metrics["accuracy"],
            "macro_f1": lr_metrics["macro_f1"],
            "log_loss": lr_loss,
            "confusion_matrix": lr_metrics["confusion_matrix"],
        },
        "tree": {
            "algorithm": "CART decision tree",
            "train_accuracy": tree_train_acc,
            "test_accuracy": tree_metrics["accuracy"],
            "macro_f1": tree_metrics["macro_f1"],
            "confusion_matrix": tree_metrics["confusion_matrix"],
            "feature_importance": [round(float(v), 4) for v in importance],
        },
        "ensemble": {
            "algorithm": "0.6 * decision tree probability + 0.4 * logistic regression probability",
            "test_accuracy": ensemble_metrics["accuracy"],
            "macro_f1": ensemble_metrics["macro_f1"],
            "log_loss": ensemble_loss,
            "confusion_matrix": ensemble_metrics["confusion_matrix"],
            "per_class": ensemble_metrics["per_class"],
        },
        "agreement": agreement,
        "labels": LABELS,
        "features": features,
    }
    # ↓ 写入元数据。
    with open(os.path.join(out_dir, "advisor_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ 保留中文说明。
        json.dump(meta_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 在控制台打印关键指标，便于把真实数字写进报告。
    print("dataset:", len(y), "samples from", len(combos), "combinations")
    print("logreg: train_acc=%.4f test_acc=%.4f macro_f1=%.4f log_loss=%.4f" % (
        lr_train_acc, lr_metrics["accuracy"], lr_metrics["macro_f1"], lr_loss))
    print("tree:   train_acc=%.4f test_acc=%.4f macro_f1=%.4f" % (
        tree_train_acc, tree_metrics["accuracy"], tree_metrics["macro_f1"]))
    print("ensemble: test_acc=%.4f macro_f1=%.4f log_loss=%.4f" % (
        ensemble_metrics["accuracy"], ensemble_metrics["macro_f1"], ensemble_loss))
    print("agreement:", agreement)
    print("saved models to", out_dir)
    # ↓ 成功退出。
    return 0


# ↓ 只有直接运行脚本时才训练，被其它模块 import 时不会产生副作用。
if __name__ == "__main__":
    # ↓ 用系统退出码返回执行结果。
    sys.exit(main())
