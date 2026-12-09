# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本内含中文注释，必须使用 UTF-8，否则 Windows 默认 GBK 会报错。
"""
train_grader.py —— 训练实验报告评分模型（Ridge 回归 + 决策树 + AdaBoost）。

设计思路：
1. 真实场景中“人工评分”成本很高，因此这里按量规（rubric）合成一份有标签的数据集：
   先抽取一个隐变量“学生能力”，再由它生成 15 个可观测特征，最后用线性加权 + 噪声得到 0-100 的分数。
   这样特征与分数之间存在可解释的相关性，模型学到的权重也能与量规权重互相印证。
2. 三个模型分工不同，共同组成集成评分器：
   - Ridge 回归：输出连续分数，负责“打多少分”；
   - 决策树：把分数映射到 A/B/C/D 等级，负责“等级路由”，可导出为 JSON 供前端展示；
   - AdaBoost：以 60 分为界做二分类，输出“及格概率”，为置信度提供第二路证据。
3. 训练完成后把标准化参数、回归系数、树结构、弱分类器与评估指标写入 models/grader_model.json，
   运行时 app/domain.py 只读加载，不依赖训练代码，也不联网。

运行方式（项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_grader.py
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 写出模型 JSON。
import os  # ↑ 拼接模型目录。
import sys  # ↑ 修改模块搜索路径，保证能导入 app.core。
from datetime import datetime, timezone  # ↑ 记录训练时间，便于报告与模型版本管理。

import numpy as np  # ↑ 数值计算：合成数据、标准化、评估指标。

# ↓ 项目根目录：本文件位于 <root>/ml/，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录插入 sys.path[0]，这样 `from app.core import ml` 才能找到包。
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ↓ 复用平台已实现并测试过的机器学习算法，避免重复造轮子。
from app.core import ml  # noqa: E402  （放在 sys.path 修改之后导入是必要写法）

# ↓ 特征名顺序必须与 app/domain.py 中的 FEATURE_NAMES 完全一致，否则预测会错位。
FEATURES = [
    "has_syntax",  # 代码能否被 ast 解析（0/1）
    "function_count",  # 函数数量归一化
    "loop_count",  # 循环数量归一化
    "exception_handling",  # 是否使用 try/except
    "main_guard",  # 是否有 __main__ 入口保护
    "comment_ratio",  # 注释与文档字符串密度
    "naming_score",  # 标识符命名规范程度
    "low_complexity",  # 低分支复杂度得分（越高越好）
    "report_structure",  # 五个标准章节的覆盖率
    "report_depth",  # 报告篇幅深度
    "method_coverage",  # 方法术语覆盖度
    "numeric_evidence",  # 数字/指标证据密度
    "similarity",  # 与参考报告的语义相似度
    "cleanliness",  # 静态问题清洁度
    "results_section",  # 是否有独立结果章节
]

# ↓ 合成数据时使用的“真实”权重，合计为 1.0；它们与量规设计的直觉一致。
TRUE_WEIGHTS = np.array([
    0.10,  # 语法正确是最基本要求，权重较高
    0.07,  # 函数体现结构化能力
    0.04,  # 循环是实验脚本的常见结构
    0.05,  # 异常处理体现健壮性
    0.03,  # 主入口是工程习惯
    0.08,  # 注释帮助读者理解
    0.09,  # 命名直接影响可读性
    0.06,  # 复杂度低更容易维护
    0.10,  # 报告结构是书面表达的核心
    0.07,  # 篇幅过短通常信息不足
    0.10,  # 方法术语覆盖反映理解深度
    0.06,  # 量化证据支撑结论
    0.05,  # 与参考报告相似说明写法贴近规范
    0.04,  # 静态问题越少越好
    0.06,  # 结果章节是实验报告的必要部分
], dtype=np.float64)

# ↓ 二值特征的下标：这些特征在现实中只有 0/1 两种取值。
BINARY_INDEX = {0, 3, 4, 14}
# ↓ 二值特征的“翻转阈值”：能力高于阈值时记为 1。
BINARY_THRESHOLD = {0: 0.18, 3: 0.42, 4: 0.52, 14: 0.34}


def synthesize(n: int = 1400, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """合成 (X, y)：X 为 15 维特征，y 为 0-100 的分数。

    知识点：用隐变量（学生能力）驱动所有特征，可以保留特征之间的相关性；
    如果每个特征独立均匀采样，模型会高估单个特征的贡献，评估指标也会偏乐观。
    """
    # ↓ 固定随机种子，保证每次训练得到同一份数据与同一组指标（可复现）。
    rng = np.random.default_rng(seed)
    # ↓ 隐变量“能力”：Beta(2.2, 1.8) 偏向中等偏上，比较符合班级分布。
    ability = rng.beta(2.2, 1.8, size=n)
    # ↓ 初始化特征矩阵。
    X = np.zeros((n, len(FEATURES)), dtype=np.float64)
    # ↓ 逐特征生成。
    for index in range(len(FEATURES)):
        # ↓ 连续特征：能力 + 个体噪声，再截断到 [0,1]。
        noise = rng.normal(0.0, 0.18, size=n)
        # ↓ 组合。
        values = np.clip(ability + noise, 0.0, 1.0)
        # ↓ 二值特征改为阈值判断，模拟“会不会写 try/except”这类离散行为。
        if index in BINARY_INDEX:
            # ↓ 加一点噪声后与阈值比较。
            values = (ability + rng.normal(0.0, 0.15, size=n) > BINARY_THRESHOLD[index]).astype(np.float64)
        # ↓ 写入矩阵。
        X[:, index] = values
    # ↓ 线性加权得到基础分。
    base = X @ TRUE_WEIGHTS * 100.0
    # ↓ 加入一个温和的交互项：语法正确且有函数时额外加分，模拟“能跑且有结构”的协同效果。
    interaction = 4.0 * X[:, 0] * X[:, 1]
    # ↓ 评分噪声：教师评分不可能完全一致，用标准差 3.5 的高斯噪声模拟。
    noise = rng.normal(0.0, 3.5, size=n)
    # ↓ 组合并截断到 5-100，避免出现 0 分或超过满分的不真实标签。
    y = np.clip(base + interaction + noise, 5.0, 100.0)
    # ↓ 返回特征与分数。
    return X, y


def band_of(score: float) -> str:
    """把分数映射到等级：A>=85，B>=70，C>=55，其余 D。"""
    # ↓ 从高到低判断，保证命中第一个满足条件的等级。
    if score >= 85:
        # ↓ 85 分及以上为 A。
        return "A"
    # ↓ 70 分及以上为 B。
    if score >= 70:
        # ↓ 返回 B。
        return "B"
    # ↓ 55 分及以上为 C。
    if score >= 55:
        # ↓ 返回 C。
        return "C"
    # ↓ 其余为 D。
    return "D"


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    """计算回归指标：MAE、RMSE、R²。"""
    # ↓ 真实值与预测值都转 float，避免整型相减产生意外结果。
    y_true = np.asarray(y_true, dtype=np.float64)
    # ↓ 预测值。
    y_pred = np.asarray(y_pred, dtype=np.float64)
    # ↓ 平均绝对误差：直观表示“平均差几分”。
    mae = float(np.mean(np.abs(y_true - y_pred)))
    # ↓ 均方根误差：对大误差更敏感。
    rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
    # ↓ 残差平方和。
    ss_res = float(np.sum((y_true - y_pred) ** 2))
    # ↓ 总平方和。
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    # ↓ R²：1 表示完美，0 表示只相当于用均值预测。
    r2 = 1.0 - ss_res / max(ss_tot, 1e-12)
    # ↓ 返回四舍五入后的结果，便于写入 JSON 与报告。
    return {"mae": round(mae, 4), "rmse": round(rmse, 4), "r2": round(r2, 4)}


def main() -> int:
    """训练、评估并保存模型；返回进程退出码。"""
    # ↓ 打印数据集规模，方便确认生成过程正常。
    print("[1/5] Synthesizing rubric-labelled dataset ...")
    # ↓ 生成 1400 条样本。
    X, y = synthesize(n=1400, seed=42)
    # ↓ 固定划分训练集与测试集（80/20）。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, y, test_size=0.2, seed=42)
    # ↓ 用训练集统计量做 Z-Score 标准化；测试集必须复用同一组 mean/std，防止数据泄漏。
    X_train_s, mean, std = ml.standardize(X_train)
    # ↓ 测试集复用训练集参数。
    X_test_s = (X_test - mean) / std

    # ------------------------------ Ridge 回归 ------------------------------
    print("[2/5] Training Ridge regression ...")
    # ↓ alpha=1.0 是温和的正则强度，足以稳定共线特征又不至于欠拟合。
    ridge = ml.Ridge(alpha=1.0).fit(X_train_s, y_train)
    # ↓ 训练集/测试集预测。
    train_pred = np.clip(ridge.predict(X_train_s), 0.0, 100.0)
    # ↓ 测试集预测。
    test_pred = np.clip(ridge.predict(X_test_s), 0.0, 100.0)
    # ↓ 计算回归指标。
    reg_metrics = metrics(y_test, test_pred)
    # ↓ 训练集指标也计算，便于判断是否过拟合。
    train_metrics = metrics(y_train, train_pred)

    # ------------------------------ 决策树分类 ------------------------------
    print("[3/5] Training decision tree for grade bands ...")
    # ↓ 把连续分数转成等级标签。
    y_band_train = np.array([band_of(value) for value in y_train])
    # ↓ 测试集等级标签。
    y_band_test = np.array([band_of(value) for value in y_test])
    # ↓ 深度 6 足以表达等级边界，同时保持树结构可读。
    tree = ml.DecisionTree(max_depth=6, min_samples=8).fit(X_train_s, y_band_train)
    # ↓ 测试集预测。
    band_pred = tree.predict(X_test_s)
    # ↓ 等级准确率。
    band_accuracy = float((band_pred == y_band_test).mean())

    # ------------------------------ AdaBoost ------------------------------
    print("[4/5] Training AdaBoost pass/fail classifier ...")
    # ↓ 以 60 分为界构造二分类标签：1=及格，0=不及格。
    pass_train = (y_train >= 60).astype(int)
    # ↓ 测试集标签。
    pass_test = (y_test >= 60).astype(int)
    # ↓ 18 个决策树桩足以捕捉主要信号，训练时间也可控。
    boost = ml.AdaBoost(n_estimators=18).fit(X_train_s, pass_train)
    # ↓ 预测。
    pass_pred = boost.predict(X_test_s)
    # ↓ 及格分类准确率。
    pass_accuracy = float((pass_pred == pass_test).mean())

    # ------------------------------ 保存模型 ------------------------------
    print("[5/5] Saving model and metrics ...")
    # ↓ 决策树导出为可 JSON 序列化的嵌套字典，运行时直接遍历，无需训练类。
    tree_json = tree.export()
    # ↓ 把弱分类器转成纯字典，运行时只需按阈值比较即可复现 AdaBoost。
    stumps = []
    # ↓ 逐个树桩保存。
    for stump, alpha in zip(boost.stumps, boost.alphas):
        # ↓ 追加结构化数据。
        stumps.append({
            "feature": int(stump.feature),
            "threshold": round(float(stump.threshold), 6),
            "left_label": int(stump.left_label),
            "right_label": int(stump.right_label),
            "alpha": round(float(alpha), 6),
        })
    # ↓ 组装模型文件；字段名与 app/domain.py 的读取代码一一对应。
    payload = {
        "version": "1.0",
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "features": FEATURES,
        "true_weights": [round(float(w), 4) for w in TRUE_WEIGHTS],
        "scaler": {
            "mean": [round(float(v), 6) for v in mean],
            "std": [round(float(v), 6) for v in std],
        },
        "ridge": {
            "alpha": 1.0,
            "coef": [round(float(v), 6) for v in ridge.coef],
            "intercept": round(float(ridge.intercept), 6),
        },
        "tree": tree_json,
        "tree_labels": ["A", "B", "C", "D"],
        "adaboost": {
            "pos_label": 1,
            "neg_label": 0,
            "stumps": stumps,
        },
        "metrics": {
            "samples": int(len(X)),
            "train_size": int(len(X_train)),
            "test_size": int(len(X_test)),
            "mae": reg_metrics["mae"],
            "rmse": reg_metrics["rmse"],
            "r2": reg_metrics["r2"],
            "train_mae": train_metrics["mae"],
            "train_r2": train_metrics["r2"],
            "band_accuracy": round(band_accuracy, 4),
            "pass_accuracy": round(pass_accuracy, 4),
        },
    }
    # ↓ 模型目录：项目根下的 models/。
    model_dir = os.path.join(ROOT, "models")
    # ↓ 确保目录存在。
    os.makedirs(model_dir, exist_ok=True)
    # ↓ 模型文件路径。
    path = os.path.join(model_dir, "grader_model.json")
    # ↓ 写入 JSON；ensure_ascii=False 保留可读文本，indent=1 控制体积。
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    # ↓ 打印关键指标，便于把结果写进答辩材料。
    print("Ridge test  : MAE = %.3f | RMSE = %.3f | R2 = %.4f" % (
        reg_metrics["mae"], reg_metrics["rmse"], reg_metrics["r2"]))
    # ↓ 训练集指标。
    print("Ridge train : MAE = %.3f | R2 = %.4f" % (train_metrics["mae"], train_metrics["r2"]))
    # ↓ 等级路由准确率。
    print("Decision tree band accuracy = %.4f" % band_accuracy)
    # ↓ AdaBoost 及格分类准确率。
    print("AdaBoost pass accuracy      = %.4f" % pass_accuracy)
    # ↓ 输出模型文件路径与大小，方便核对打包内容。
    print("Saved model -> %s (%d bytes)" % (path, os.path.getsize(path)))
    # ↓ 正常退出。
    return 0


# ↓ 只有直接运行脚本时才训练；被 import 时不会产生副作用。
if __name__ == "__main__":
    # ↓ 用 sys.exit 传递退出码，便于构建脚本判断训练是否成功。
    sys.exit(main())
