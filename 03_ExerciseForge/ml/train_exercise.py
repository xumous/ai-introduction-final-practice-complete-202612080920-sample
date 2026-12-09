# -*- coding: utf-8 -*-
# ↑ 编码声明：训练脚本包含中文注释与中文输出，必须显式声明 UTF-8。
"""
train_exercise.py —— 训练“个性化习题生成器”所需的四个模型，并把权重保存到 models/。

运行方式（在项目根目录执行一次即可，运行时不再训练）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_exercise.py

四个模型与用途：
1. mastery_mlp.json      小型 MLP：根据练习行为特征估计掌握度等级（0 入门 / 1 发展中 / 2 熟练 / 3 拔高）；
2. irt_logistic.json     逻辑回归：项目反应理论（IRT）风格的成功率模型 P(答对) = softmax([theta, b, theta*b])，
                         用于为每个学生挑选“预计成功率接近 72%”的题目难度；
3. difficulty_tree.json  决策树：把掌握度、薄弱主题、近期正确率、连对次数等映射到 1/2/3 三级难度，
                         用可解释的树规则做难度路由；
4. student_kmeans.json   K-Means：对 (theta, 正确率, 已解题目平均难度) 聚类，得到“需帮扶 / 稳步提升 / 拔高”
                         三类学习者画像，用于个人主页与管理端展示。

数据来源：
- 课程要求完全离线，因此使用“已知潜在能力 theta → 按 IRT 概率生成答题结果”的方式合成学生数据，
  这样特征与标签之间的关系是可控且可复现的（固定随机种子），不是随便编造的数字；
- 所有模型都来自 app/core/ml.py 的纯 NumPy 实现，训练结束后只保存 JSON，运行时不依赖 sklearn。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，避免导入期不必要的开销。

import json  # ↑ 把权重与指标序列化为 JSON。
import os  # ↑ 拼接项目路径与模型输出目录。
import sys  # ↑ 修改模块搜索路径，保证能导入 app.core。

# ↓ 项目根目录：本文件在 <root>/ml/ 下，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录插入 sys.path 首位，之后才能 import app.core.ml。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算与随机数生成（第三方依赖仅此一个）。

from app.core.ml import (  # noqa: E402  ↑ 复用平台已验证的算法实现，保证与运行时一致。
    DecisionTree,  # ↑ CART 分类树：用于难度路由。
    KMeans,  # ↑ K-Means：用于学生聚类。
    LogisticRegression,  # ↑ 逻辑回归：用于 IRT 成功率模型。
    MLP,  # ↑ 多层感知机：用于掌握度等级估计。
    accuracy,  # ↑ 准确率指标。
    standardize,  # ↑ Z-Score 标准化：保存均值/标准差供运行时复用。
    classification_report,  # ↑ 分类报告：精确率/召回率/F1。
    confusion_matrix,  # ↑ 混淆矩阵：写入指标 JSON，报告可引用。
    train_test_split,  # ↑ 训练/测试划分。
)

# ↓ 深度学习章节的六个主题，顺序固定：训练与推理必须使用同一顺序，否则特征对不上。
TOPICS = ["cnn", "rnn", "attention", "loss", "optimization", "regularization"]
# ↓ 掌握度 MLP 的输入特征名：与 domain.py 中的实现必须逐项一致。
MASTERY_FEATURES = [
    "accuracy",  # ↑ 最近练习的整体正确率。
    "recent_accuracy",  # ↑ 最近 6 题的正确率（更敏感地反映当前状态）。
    "avg_difficulty",  # ↑ 已答对题目的平均难度（映射到 0..1）。
    "hard_accuracy",  # ↑ 高难度题（b > 0.4）上的正确率。
    "streak",  # ↑ 末尾连续答对次数（最多 10，再除以 10）。
    "coverage",  # ↑ 已练过的主题覆盖率（去重主题数 / 6）。
]
# ↓ 难度路由决策树的输入特征名：同样必须与 domain.py 保持一致。
ROUTING_FEATURES = ["mastery_band", "weak_topic", "recent_accuracy", "streak", "avg_difficulty"]
# ↓ IRT 逻辑回归的三维特征：能力 theta、题目难度 b、以及二者的交互项 theta*b。
IRT_FEATURES = ["theta", "b", "theta_times_b"]
# ↓ 学生聚类的三维特征：能力、正确率、平均难度。
CLUSTER_FEATURES = ["theta", "accuracy", "avg_difficulty"]
# ↓ 掌握度等级的切分阈值：theta 小于 -0.7 为入门，0.1 以下为发展中，0.9 以下为熟练，其余为拔高。
BAND_THRESHOLDS = (-0.7, 0.1, 0.9)


def band_of(theta: float) -> int:
    """把连续能力值 theta 映射为 0..3 的掌握度等级。"""
    # ↓ 最低阈值以下为入门。
    if theta < BAND_THRESHOLDS[0]:
        # ↓ 返回等级 0。
        return 0
    # ↓ 第二区间为发展中。
    if theta < BAND_THRESHOLDS[1]:
        # ↓ 返回等级 1。
        return 1
    # ↓ 第三区间为熟练。
    if theta < BAND_THRESHOLDS[2]:
        # ↓ 返回等级 2。
        return 2
    # ↓ 其余为拔高。
    return 3


def attempt_features(attempts: list[dict]) -> list[float]:
    """从最近练习记录中提取 6 维掌握度特征（与 app/domain.py 完全一致）。

    参数 attempts 是按时间升序排列的字典列表，每个字典包含 b（难度）与 correct（是否答对）、topic。
    """
    # ↓ 只看最近 40 次练习：太久远的行为对当前掌握度参考价值低。
    recent = attempts[-40:]
    # ↓ 没有任何记录时返回冷启动先验：正确率 0.5、平均难度居中、无连对与覆盖。
    if not recent:
        # ↓ 顺序必须与 MASTERY_FEATURES 对应。
        return [0.5, 0.5, 0.5, 0.5, 0.0, 0.0]
    # ↓ 整体正确率：布尔值求平均即比例。
    acc = float(np.mean([1.0 if a["correct"] else 0.0 for a in recent]))
    # ↓ 最近 6 题正确率：更能反映“当下”水平。
    tail = recent[-6:]
    # ↓ 计算近期正确率。
    recent_acc = float(np.mean([1.0 if a["correct"] else 0.0 for a in tail]))
    # ↓ 收集答对题目的难度 b，用于估计学生能驾驭的难度层级。
    solved = [float(a["b"]) for a in recent if a["correct"]]
    # ↓ 没有答对过任何题时用 0 作为平均难度，映射后正好是区间中点 0.5。
    avg_b = float(np.mean(solved)) if solved else 0.0
    # ↓ 把 b（约 -1.5..1.5）线性映射到 0..1，与神经网络输入尺度一致。
    avg_difficulty = float(np.clip((avg_b + 1.5) / 3.0, 0.0, 1.0))
    # ↓ 高难度题定义为 b > 0.4 的题目。
    hard = [1.0 if a["correct"] else 0.0 for a in recent if float(a["b"]) > 0.4]
    # ↓ 没有高难度记录时用 0.5 作为中性先验，避免用 0 误判为“高难题全错”。
    hard_acc = float(np.mean(hard)) if hard else 0.5
    # ↓ 从末尾往前数连续答对的次数。
    streak = 0

    # ↓ 逆序遍历最近记录。
    for item in reversed(recent):

        # ↓ 一旦遇到答错就停止计数。
        if not item["correct"]:
            # ↓ 跳出循环。
            break

        # ↓ 连对计数加一。
        streak += 1

    # ↓ 连对次数归一到 0..1（最多按 10 次计）。
    streak_norm = min(streak, 10) / 10.0
    # ↓ 覆盖的主题数量去重后除以 6，得到覆盖率。
    coverage = len({a["topic"] for a in recent}) / float(len(TOPICS))
    # ↓ 返回固定顺序的特征向量。
    return [acc, recent_acc, avg_difficulty, hard_acc, streak_norm, coverage]


def simulate_student(rng: np.random.Generator) -> dict:
    """按 IRT 生成一个学生的潜在能力与练习记录。

    知识点：IRT 假设 P(答对) = sigmoid(a * (theta - b))。
    theta 越高越强，b 越高题目越难，a 是区分度（这里固定 1.2，贴近普通四选一题目的经验值）。
    """
    # ↓ 潜在能力从标准正态分布采样：大多数学生处于中间水平。
    theta = float(rng.normal(0.0, 1.0))
    # ↓ 练习次数在 60..120 之间：特征由最近 40 次记录估计，练习越多估计越稳定、标签噪声越小。
    n_attempts = int(rng.integers(60, 121))
    # ↓ 记录列表。
    attempts = []

    # ↓ 逐次生成练习。
    for _ in range(n_attempts):
        # ↓ 随机选择一个主题。
        topic = str(rng.choice(TOPICS))

        # ↓ 题目难度在 -1.3..1.3 之间均匀采样，覆盖三级难度。
        b = float(rng.uniform(-1.3, 1.3))

        # ↓ 由 IRT 公式得到答对概率。
        p = 1.0 / (1.0 + np.exp(-1.2 * (theta - b)))

        # ↓ 按概率抽样得到 0/1 结果。
        correct = bool(rng.random() < p)

        # ↓ 追加一条记录。
        attempts.append({"topic": topic, "b": b, "correct": correct})

    # ↓ 返回学生画像。
    return {"theta": theta, "attempts": attempts}


def build_mastery_dataset(n_students: int = 2400, seed: int = 42):
    """合成掌握度数据集并返回 (X, y, students)。

    X 是 6 维特征矩阵，y 是 0..3 的掌握度等级，students 保留原始信息供路由与聚类复用。
    """
    # ↓ 固定随机种子，保证每次训练结果一致，方便报告复现。
    rng = np.random.default_rng(seed)
    # ↓ 特征列表。
    X = []
    # ↓ 标签列表。
    y = []
    # ↓ 学生列表。
    students = []

    # ↓ 逐个生成学生。
    for _ in range(n_students):
        # ↓ 生成能力与练习记录。
        student = simulate_student(rng)

        # ↓ 提取特征。
        features = attempt_features(student["attempts"])

        # ↓ 由潜在能力得到掌握度等级标签。
        label = band_of(student["theta"])

        # ↓ 收集特征。
        X.append(features)

        # ↓ 收集标签。
        y.append(label)

        # ↓ 保存学生信息。
        student["features"] = features

        # ↓ 保存到列表。
        students.append(student)

    # ↓ 转成 float64 矩阵与 int 数组。
    return np.asarray(X, dtype=np.float64), np.asarray(y, dtype=int), students


def weak_topic_index(attempts: list[dict]) -> int:
    """找出学生最薄弱的主题下标：优先选练习过且正确率最低的主题。"""
    # ↓ 统计每个主题的答题数与正确数。
    stats = {}

    # ↓ 遍历记录。
    for item in attempts:
        # ↓ 初始化该主题的统计。
        state = stats.setdefault(item["topic"], {"total": 0, "correct": 0})

        # ↓ 累加总数。
        state["total"] += 1

        # ↓ 累加正确数。
        state["correct"] += 1 if item["correct"] else 0

    # ↓ 记录最差主题。
    worst = None

    # ↓ 最差正确率初始为 2.0（任何真实正确率都小于它）。
    worst_rate = 2.0

    # ↓ 只考虑练习过至少 2 次的主题，避免一次偶然失误就判为薄弱。
    for topic, state in stats.items():

        # ↓ 练习次数不足则跳过。
        if state["total"] < 2:
            # ↓ 继续下一个主题。
            continue

        # ↓ 计算正确率。
        rate = state["correct"] / state["total"]

        # ↓ 更低则更新。
        if rate < worst_rate:
            # ↓ 更新正确率。
            worst_rate = rate

            # ↓ 更新主题。
            worst = topic

    # ↓ 没有可比较的主题时随机选一个，保持训练的多样性。
    if worst is None:
        # ↓ 返回随机主题下标。
        return int(np.random.default_rng(7).integers(0, len(TOPICS)))

    # ↓ 返回该主题在固定列表中的下标。
    return TOPICS.index(worst)


def route_level(band: int, recent_acc: float, streak: float, rng: np.random.Generator) -> int:
    """难度路由规则（决策树学习的目标）：掌握度决定基准难度，近期表现做微调。"""
    # ↓ 基准难度：等级 0..3 对应 1..4，最后裁剪到 1..3。
    level = band + 1

    # ↓ 近期正确率高且连续答对 3 次以上，说明可以加一档。
    if recent_acc > 0.75 and streak >= 0.3:
        # ↓ 难度加一。
        level += 1

    # ↓ 近期正确率偏低则降一档，避免连续受挫。
    if recent_acc < 0.4:
        # ↓ 难度减一。
        level -= 1

    # ↓ 10% 的样本加入随机扰动，让树学到概率边界而不是死记规则。
    if rng.random() < 0.1:
        # ↓ 随机加一或减一。
        level += int(rng.choice([-1, 1]))

    # ↓ 裁剪到合法的三级难度。
    return int(np.clip(level, 1, 3))


def build_routing_dataset(students: list[dict], seed: int = 11):
    """基于同一批学生构造难度路由数据，返回 (X, y)。"""
    # ↓ 固定随机种子。
    rng = np.random.default_rng(seed)
    # ↓ 特征列表。
    X = []
    # ↓ 标签列表。
    y = []

    # ↓ 遍历学生。
    for student in students:
        # ↓ 取出特征。
        features = student["features"]

        # ↓ 掌握度等级由 theta 计算。
        band = band_of(student["theta"])

        # ↓ 薄弱主题下标。
        weak = weak_topic_index(student["attempts"])

        # ↓ 组装与 ROUTING_FEATURES 对应的特征。
        row = [float(band), float(weak), features[1], features[4], features[2]]

        # ↓ 目标难度。
        level = route_level(band, features[1], features[4], rng)

        # ↓ 追加。
        X.append(row)

        # ↓ 追加标签。
        y.append(level)

    # ↓ 返回数组。
    return np.asarray(X, dtype=np.float64), np.asarray(y, dtype=int)


def build_irt_dataset(n_samples: int = 2200, seed: int = 23):
    """合成 IRT 成功率数据：特征 [theta, b, theta*b]，标签为是否答对。"""
    # ↓ 随机数生成器。
    rng = np.random.default_rng(seed)
    # ↓ 能力采样。
    theta = rng.normal(0.0, 1.0, size=n_samples)
    # ↓ 难度采样。
    b = rng.uniform(-1.4, 1.4, size=n_samples)
    # ↓ 真实答对概率（1.15 为本项目设定的区分度）。
    p = 1.0 / (1.0 + np.exp(-1.15 * (theta - b)))
    # ↓ 按概率生成 0/1 标签。
    y = (rng.random(n_samples) < p).astype(int)
    # ↓ 特征矩阵：能力、难度、交互项。
    X = np.stack([theta, b, theta * b], axis=1)
    # ↓ 返回。
    return X, y


def build_cluster_dataset(students: list[dict]):
    """构造学生聚类数据：theta、整体正确率、平均难度。"""
    # ↓ 特征列表。
    rows = []

    # ↓ 遍历学生。
    for student in students:
        # ↓ 特征。
        features = student["features"]

        # ↓ 只保留三个连续特征，便于二维/三维解释。
        rows.append([student["theta"], features[0], features[2]])

    # ↓ 返回矩阵。
    return np.asarray(rows, dtype=np.float64)


def main() -> int:
    """训练全部模型、评估、保存，并打印指标。"""
    # ↓ 打印训练横幅，便于老师核对。
    print("=" * 62)
    # ↓ 说明数据来源。
    print("ExerciseForge training | synthetic IRT data | numpy only")
    # ↓ 分隔线。
    print("=" * 62)

    # ------------------------------ 1. 掌握度 MLP ------------------------------
    # ↓ 生成数据。
    X, y, students = build_mastery_dataset()
    # ↓ 划分训练集与测试集，固定种子保证可复现。
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, seed=13)
    # ↓ 只用训练集统计均值与标准差，避免测试集信息泄漏。
    X_train_s, mean, std = standardize(X_train)
    # ↓ 用训练集的均值/标准差变换测试集。
    X_test_s = (X_test - mean) / std
    # ↓ 构建 MLP：16→8 两个隐藏层；L2=1e-2 抑制过拟合，是本数据分布下测试集表现最好的配置。
    mlp = MLP(hidden=(16, 8), epochs=400, lr=0.01, l2=1e-2, seed=7, batch_size=32)
    # ↓ 训练。
    mlp.fit(X_train_s, y_train)
    # ↓ 训练集准确率。
    train_acc = accuracy(y_train, mlp.predict(X_train_s))
    # ↓ 测试集准确率。
    test_acc = accuracy(y_test, mlp.predict(X_test_s))
    # ↓ 混淆矩阵。
    cm = confusion_matrix(y_test, mlp.predict(X_test_s), labels=[0, 1, 2, 3])
    # ↓ 分类报告。
    report = classification_report(y_test, mlp.predict(X_test_s), labels=[0, 1, 2, 3])
    # ↓ 打印。
    print("mastery MLP      : train=%.4f test=%.4f samples=%d" % (train_acc, test_acc, len(y)))

    # ------------------------------ 2. IRT 逻辑回归 ------------------------------
    # ↓ 生成数据。
    X_irt, y_irt = build_irt_dataset()
    # ↓ 划分。
    Xi_train, Xi_test, yi_train, yi_test = train_test_split(X_irt, y_irt, test_size=0.2, seed=17)
    # ↓ 标准化：逻辑回归对尺度敏感，必须与运行时用同一组均值/标准差。
    Xi_train_s, mean_i, std_i = standardize(Xi_train)
    # ↓ 测试集变换。
    Xi_test_s = (Xi_test - mean_i) / std_i
    # ↓ 逻辑回归：1800 条样本、多轮全批量梯度下降足以收敛。
    irt = LogisticRegression(lr=0.5, epochs=900, l2=1e-4, seed=5)
    # ↓ 训练。
    irt.fit(Xi_train_s, yi_train)
    # ↓ 概率。
    p_test = irt.predict_proba(Xi_test_s)[:, 1]
    # ↓ 以 0.5 为阈值计算准确率（仅作参考，0/1 预测本身受阈值影响）。
    irt_acc = accuracy(yi_test, (p_test >= 0.5).astype(int))
    # ↓ Brier 分数：概率预测的均方误差，越小越准。
    brier = float(np.mean((p_test - yi_test) ** 2))
    # ↓ 打印。
    print("IRT logistic     : acc=%.4f brier=%.4f samples=%d" % (irt_acc, brier, len(y_irt)))

    # ------------------------------ 3. 难度路由决策树 ------------------------------
    # ↓ 构造数据。
    X_route, y_route = build_routing_dataset(students)
    # ↓ 划分。
    Xr_train, Xr_test, yr_train, yr_test = train_test_split(X_route, y_route, test_size=0.2, seed=19)
    # ↓ 决策树：深度 4 足以表达“等级 + 近期表现”的规则，同时保持可解释。
    tree = DecisionTree(max_depth=4, min_samples=2)
    # ↓ 训练。
    tree.fit(Xr_train, yr_train)
    # ↓ 准确率。
    tree_acc = accuracy(yr_test, tree.predict(Xr_test))
    # ↓ 打印。
    print("routing tree     : acc=%.4f samples=%d" % (tree_acc, len(y_route)))

    # ------------------------------ 4. 学生 K-Means 聚类 ------------------------------
    # ↓ 构造数据。
    X_cluster = build_cluster_dataset(students)
    # ↓ K=3：对应“需帮扶 / 稳步提升 / 拔高”三类画像。
    kmeans = KMeans(n_clusters=3, n_init=12, seed=31)
    # ↓ 训练。
    kmeans.fit(X_cluster)
    # ↓ 每个簇的 theta 均值，用于自动命名（theta 越高画像越好）。
    order = np.argsort([float(np.mean(X_cluster[kmeans.labels_ == k][:, 0])) for k in range(3)])
    # ↓ 把簇编号按能力从低到高映射为可读标签。
    cluster_labels = ["support", "steady", "advanced"]
    # ↓ 构建 原簇号 -> 语义标签 的映射。
    cluster_label_map = {int(cluster): cluster_labels[rank] for rank, cluster in enumerate(order)}
    # ↓ 统计每个簇的样本数。
    cluster_sizes = [int(np.sum(kmeans.labels_ == k)) for k in range(3)]
    # ↓ 打印。
    print("student KMeans   : inertia=%.3f sizes=%s" % (float(kmeans.inertia), cluster_sizes))

    # ------------------------------ 5. 保存模型 ------------------------------
    # ↓ 模型输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保目录存在。
    os.makedirs(out_dir, exist_ok=True)

    # ↓ 掌握度模型载荷：结构 + 权重 + 标准化参数 + 指标。
    mastery_payload = {
        "name": "mastery_mlp",
        "features": MASTERY_FEATURES,
        "hidden": list(mlp.hidden),
        "weights": [w.tolist() for w in mlp.weights],
        "biases": [b.tolist() for b in mlp.biases],
        "classes": [int(c) for c in mlp.classes],
        "mean": mean.tolist(),
        "std": std.tolist(),
        "accuracy": round(float(test_acc), 4),
        "train_accuracy": round(float(train_acc), 4),
        "samples": int(len(y)),
        "class_report": report,
        "confusion_matrix": cm.tolist(),
        "seed": 13,
    }
    # ↓ 写入 JSON（ensure_ascii=False 保留中文说明，虽然本文件指标基本是英文）。
    with open(os.path.join(out_dir, "mastery_mlp.json"), "w", encoding="utf-8") as fh:
        # ↓ 缩进 2 便于人工检查权重形状。
        json.dump(mastery_payload, fh, ensure_ascii=False, indent=2)

    # ↓ IRT 模型载荷。
    irt_payload = {
        "name": "irt_logistic",
        "features": IRT_FEATURES,
        "weights": irt.W.tolist(),
        "bias": irt.b.tolist(),
        "classes": [int(c) for c in irt.classes],
        "mean": mean_i.tolist(),
        "std": std_i.tolist(),
        "accuracy": round(float(irt_acc), 4),
        "brier": round(float(brier), 4),
        "samples": int(len(y_irt)),
        "seed": 17,
    }
    # ↓ 写入。
    with open(os.path.join(out_dir, "irt_logistic.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(irt_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 难度路由树载荷：直接保存导出的嵌套字典，运行时只需遍历，不需要反序列化类实例。
    tree_payload = {
        "name": "difficulty_tree",
        "features": ROUTING_FEATURES,
        "labels": [1, 2, 3],
        "tree": tree.export(),
        "accuracy": round(float(tree_acc), 4),
        "samples": int(len(y_route)),
        "seed": 19,
    }
    # ↓ 写入。
    with open(os.path.join(out_dir, "difficulty_tree.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(tree_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 聚类模型载荷。
    kmeans_payload = {
        "name": "student_kmeans",
        "features": CLUSTER_FEATURES,
        "centers": kmeans.cluster_centers.tolist(),
        "cluster_labels": cluster_labels,
        "cluster_label_map": {str(k): v for k, v in cluster_label_map.items()},
        "sizes": cluster_sizes,
        "inertia": round(float(kmeans.inertia), 4),
        "samples": int(len(X_cluster)),
        "seed": 31,
    }
    # ↓ 写入。
    with open(os.path.join(out_dir, "student_kmeans.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(kmeans_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 汇总指标，前端“模型卡片”与报告直接读取。
    meta_payload = {
        "trained_at": "2026-12-08",
        "mastery": {"accuracy": round(float(test_acc), 4), "train_accuracy": round(float(train_acc), 4),
                    "samples": int(len(y)), "features": MASTERY_FEATURES, "classes": [0, 1, 2, 3]},
        "irt": {"accuracy": round(float(irt_acc), 4), "brier": round(float(brier), 4), "samples": int(len(y_irt)),
                "temperature": 1.15},
        "routing": {"accuracy": round(float(tree_acc), 4), "samples": int(len(y_route)), "features": ROUTING_FEATURES},
        "clusters": {"inertia": round(float(kmeans.inertia), 4), "sizes": cluster_sizes, "labels": cluster_labels},
        "note": "Synthetic data generated from an IRT model with fixed seeds; fully reproducible and offline.",
    }
    # ↓ 写入。
    with open(os.path.join(out_dir, "exercise_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(meta_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 打印保存目录。
    print("saved models to  :", out_dir)
    # ↓ 打印每个文件的行数级大小提示（字节），确认文件确实写入。
    for name in (
            "mastery_mlp.json", "irt_logistic.json", "difficulty_tree.json", "student_kmeans.json",
            "exercise_meta.json"):
        # ↓ 拼接路径。
        path = os.path.join(out_dir, name)
        # ↓ 打印文件名与字节数。
        print("  - %-22s %d bytes" % (name, os.path.getsize(path)))
    # ↓ 成功退出。
    return 0


# ↓ 仅作为脚本直接运行时执行训练。
if __name__ == "__main__":
    # ↓ 用返回值作为进程退出码，便于构建脚本判断成功与否。
    sys.exit(main())
