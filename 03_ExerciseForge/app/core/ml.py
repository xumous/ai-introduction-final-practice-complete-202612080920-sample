# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文解释。
"""
ml.py —— 纯 NumPy 实现的经典机器学习算法集合。

实现原则：
1. 每个算法都包含 fit（训练）、predict（预测）等标准方法，接口风格贴近 scikit-learn；
2. 所有随机过程都接受 seed 参数，保证结果可复现（老师演示时不会“每次不一样”）；
3. 数值计算注意 dtype=float64、防止除零、矩阵维度对齐；
4. 注释解释“为什么这样写”，而不仅是“这一行做了什么”。

覆盖课程要求的方法：
K-均值聚类、主成份分析、潜在语义分析、期望最大化、线性判别分析、AdaBoost、
支持向量机、决策树、回归分析、浅层神经网络、前馈神经网络、反馈神经网络（BP）、深度神经网络。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 决策树导出为 JSON，便于前端可视化。
from typing import Any, Sequence  # ↑ 类型提示，提升可读性。

import numpy as np  # ↑ 唯一第三方依赖：向量化数值计算，速度远快于纯 Python 循环。


# ============================================================
# 基础工具：标准化、切分、评估
# ============================================================

def standardize(X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """按列做 Z-Score 标准化：x' = (x - mean) / std。

    为什么需要：KNN、SVM、K-Means、PCA、神经网络对特征尺度敏感，
    例如“金额 100000”和“年龄 30”放在一起，距离会被金额主导。
    返回 (标准化矩阵, 均值, 标准差)，后两者用于对新样本做同样变换。
    """
    # ↓ 转 float64 并复制，避免修改调用方数组；astype 同时兼容整数输入。
    X = np.asarray(X, dtype=np.float64)
    # ↓ 按列求均值，axis=0 表示沿样本维度聚合。
    mean = X.mean(axis=0)
    # ↓ 按列求标准差。
    std = X.std(axis=0)
    # ↓ 标准差为 0 的列（常量特征）替换为 1，避免除零产生 NaN。
    std = np.where(std < 1e-12, 1.0, std)
    # ↓ 广播减法与除法，得到标准化结果。
    return (X - mean) / std, mean, std


def train_test_split(X: np.ndarray, y: np.ndarray, test_size: float = 0.2, seed: int = 42):
    """随机划分训练集与测试集，返回 (X_train, X_test, y_train, y_test)。

    为什么固定 seed：课程演示需要可复现；每次运行结果不同会让评分难以解释。
    """
    # ↓ 转数组，保证支持列表输入。
    X = np.asarray(X)
    # ↓ 标签同样转数组。
    y = np.asarray(y)
    # ↓ 样本数量。
    n = len(X)
    # ↓ 随机数生成器：PCG64 是现代默认算法，性能好。
    rng = np.random.default_rng(seed)
    # ↓ 生成 0..n-1 的随机排列。
    idx = rng.permutation(n)
    # ↓ 测试集大小，至少 1 个样本。
    n_test = max(1, int(round(n * test_size)))
    # ↓ 前 n_test 个作为测试集。
    test_idx = idx[:n_test]
    # ↓ 其余作为训练集。
    train_idx = idx[n_test:]
    # ↓ 按索引取子集并返回。
    return X[train_idx], X[test_idx], y[train_idx], y[test_idx]


def accuracy(y_true: Sequence, y_pred: Sequence) -> float:
    """计算分类准确率：预测正确的样本数 / 总样本数。"""
    # ↓ 转 numpy 数组便于逐元素比较。
    y_true = np.asarray(y_true)
    # ↓ 预测标签。
    y_pred = np.asarray(y_pred)
    # ↓ 空输入返回 0，避免除零。
    if len(y_true) == 0:
        return 0.0
    # ↓ 相等判断产生布尔数组，mean 得到比例。
    return float((y_true == y_pred).mean())


def confusion_matrix(y_true: Sequence, y_pred: Sequence, labels: Sequence | None = None) -> np.ndarray:
    """计算混淆矩阵：行=真实类别，列=预测类别。

    知识点：混淆矩阵是分类评估的基础，可派生精确率、召回率、F1。
    """
    # ↓ 转数组。
    y_true = np.asarray(y_true)
    # ↓ 预测。
    y_pred = np.asarray(y_pred)
    # ↓ 未指定标签时使用真实+预测的并集，并排序保证稳定。
    if labels is None:
        labels = np.unique(np.concatenate([y_true, y_pred]))
    # ↓ 标签列表。
    labels = list(labels)
    # ↓ 建立标签到下标的映射。
    index = {label: i for i, label in enumerate(labels)}
    # ↓ 初始化零矩阵。
    matrix = np.zeros((len(labels), len(labels)), dtype=int)
    # ↓ 逐样本累加。
    for t, p in zip(y_true, y_pred):
        # ↓ 只统计已知标签，防止异常值导致 KeyError。
        if t in index and p in index:
            matrix[index[t], index[p]] += 1
    # ↓ 返回矩阵。
    return matrix


def classification_report(y_true: Sequence, y_pred: Sequence, labels: Sequence | None = None) -> dict:
    """输出每个类别的 precision / recall / f1 / support 与总体准确率。"""
    # ↓ 先算混淆矩阵。
    cm = confusion_matrix(y_true, y_pred, labels)
    # ↓ 真实的标签顺序。
    if labels is None:
        labels = np.unique(np.concatenate([np.asarray(y_true), np.asarray(y_pred)]))
    # ↓ 结果字典。
    report = {}
    # ↓ 逐类别计算。
    for i, label in enumerate(labels):
        # ↓ 真阳性：对角线元素。
        tp = int(cm[i, i])
        # ↓ 该类的预测总数（列和）。
        pred_total = int(cm[:, i].sum())
        # ↓ 该类的真实总数（行和）。
        true_total = int(cm[i, :].sum())
        # ↓ 精确率：预测为该类且正确的比例。
        precision = tp / pred_total if pred_total else 0.0
        # ↓ 召回率：真实为该类且被找出的比例。
        recall = tp / true_total if true_total else 0.0
        # ↓ F1：精确率与召回率的调和平均。
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        # ↓ 写入报告；标签转字符串便于 JSON 序列化。
        report[str(label)] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
                              "support": true_total}
    # ↓ 总体准确率。
    report["accuracy"] = round(accuracy(y_true, y_pred), 4)
    # ↓ 返回。
    return report


def one_hot(y: Sequence, n_classes: int | None = None) -> np.ndarray:
    """把整数标签转成 one-hot 矩阵，用于神经网络训练。"""
    # ↓ 转整数数组。
    y = np.asarray(y, dtype=int)
    # ↓ 类别数默认取最大值 + 1。
    if n_classes is None:
        n_classes = int(y.max()) + 1 if len(y) else 1
    # ↓ 初始化零矩阵。
    out = np.zeros((len(y), n_classes), dtype=np.float64)
    # ↓ 用高级索引一次性赋值 1。
    out[np.arange(len(y)), y] = 1.0
    # ↓ 返回。
    return out


def softmax(z: np.ndarray) -> np.ndarray:
    """数值稳定的 softmax：先减去每行最大值，防止 exp 溢出。"""
    # ↓ 转 float 并保持二维。
    z = np.asarray(z, dtype=np.float64)
    # ↓ keepdims=True 保持 (n,1)，便于广播。
    z = z - z.max(axis=1, keepdims=True)
    # ↓ 指数运算。
    exp = np.exp(z)
    # ↓ 归一化到概率。
    return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)


# ============================================================
# K 近邻（KNN）
# ============================================================

class KNN:
    """K 近邻分类器：惰性学习，预测时找距离最近的 k 个训练样本投票。"""

    def __init__(self, k: int = 5):
        # ↓ 邻居数量，必须为正整数。
        self.k = max(1, int(k))
        # ↓ 训练数据占位。
        self.X: np.ndarray | None = None
        # ↓ 训练标签占位。
        self.y: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: Sequence) -> "KNN":
        """保存训练集；KNN 没有显式训练过程，这是它被称为“惰性学习”的原因。"""
        # ↓ 转 float64。
        self.X = np.asarray(X, dtype=np.float64)
        # ↓ 标签保留原类型。
        self.y = np.asarray(y)
        # ↓ 返回自身，支持链式调用。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """对每个样本计算欧氏距离并投票。"""
        # ↓ 防御：未训练直接报错，比返回错误结果更容易排查。
        if self.X is None or self.y is None:
            raise RuntimeError("KNN has not been fitted.")
        # ↓ 查询样本。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 用广播计算 (n_query, n_train, n_features) 的差值，再求平方和。
        diff = X[:, None, :] - self.X[None, :, :]
        # ↓ 平方和开根号得到欧氏距离。
        dist = np.sqrt(np.maximum((diff ** 2).sum(axis=2), 0.0))
        # ↓ 预测结果列表。
        preds = []
        # ↓ 逐样本处理（演示数据量小，循环足够快且逻辑清晰）。
        for row in dist:
            # ↓ argsort 返回升序下标，取前 k 个。
            idx = np.argsort(row)[: self.k]
            # ↓ 取出邻居标签。
            labels = self.y[idx]
            # ↓ 统计出现次数；np.unique 返回 (值, 计数)。
            values, counts = np.unique(labels, return_counts=True)
            # ↓ 取出现最多的标签作为预测。
            preds.append(values[int(np.argmax(counts))])
        # ↓ 返回数组。
        return np.asarray(preds)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """返回每个类别的投票比例，便于前端展示置信度。"""
        # ↓ 查询样本。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 距离矩阵。
        diff = X[:, None, :] - self.X[None, :, :]
        # ↓ 欧氏距离。
        dist = np.sqrt(np.maximum((diff ** 2).sum(axis=2), 0.0))
        # ↓ 类别列表。
        classes = np.unique(self.y)
        # ↓ 概率矩阵。
        probs = np.zeros((len(X), len(classes)))
        # ↓ 逐样本统计。
        for i, row in enumerate(dist):
            # ↓ 最近 k 个。
            idx = np.argsort(row)[: self.k]
            # ↓ 邻居标签。
            labels = self.y[idx]
            # ↓ 统计。
            for j, c in enumerate(classes):
                probs[i, j] = (labels == c).mean()
        # ↓ 返回。
        return probs


# ============================================================
# 决策树（CART，基尼指数）
# ============================================================

class _TreeNode:
    """决策树节点：既可能是内部节点（带特征与阈值），也可能是叶节点（带预测值）。"""

    def __init__(self):
        # ↓ 分裂特征下标；叶节点为 -1。
        self.feature: int = -1
        # ↓ 分裂阈值：左子树为 <= 阈值。
        self.threshold: float = 0.0
        # ↓ 左子节点。
        self.left: "_TreeNode | None" = None
        # ↓ 右子节点。
        self.right: "_TreeNode | None" = None
        # ↓ 叶节点的类别（内部节点为空）。
        self.value: Any = None
        # ↓ 叶节点的类别分布，用于概率输出。
        self.distribution: dict = {}
        # ↓ 当前节点的样本数。
        self.samples: int = 0


class DecisionTree:
    """CART 分类树：用基尼指数选择最优分裂，支持最大深度与最小分裂样本数。"""

    def __init__(self, max_depth: int = 6, min_samples: int = 2):
        # ↓ 最大深度：防止无限分裂导致过拟合，同时控制前端可视化规模。
        self.max_depth = max(1, int(max_depth))
        # ↓ 节点最少样本数。
        self.min_samples = max(1, int(min_samples))
        # ↓ 根节点。
        self.root: _TreeNode | None = None
        # ↓ 特征数量。
        self.n_features: int = 0
        # ↓ 特征重要性累计。
        self.importance: np.ndarray | None = None

    @staticmethod
    def _gini(y: np.ndarray) -> float:
        """基尼不纯度：1 - Σ p_i^2；越小表示节点越纯。"""
        # ↓ 空节点纯度为 0。
        if len(y) == 0:
            return 0.0
        # ↓ 统计类别频率。
        _, counts = np.unique(y, return_counts=True)
        # ↓ 转概率。
        p = counts / len(y)
        # ↓ 基尼公式。
        return float(1.0 - np.sum(p ** 2))

    def _best_split(self, X: np.ndarray, y: np.ndarray):
        """遍历所有特征与候选阈值，返回 (最佳特征, 最佳阈值, 加权基尼)。"""
        # ↓ 初始化为最差情况。
        best = (-1, 0.0, float("inf"))
        # ↓ 当前节点样本数。
        n = len(y)
        # ↓ 父节点基尼。
        parent = self._gini(y)
        # ↓ 逐特征搜索。
        for feat in range(X.shape[1]):
            # ↓ 取该列所有取值作为候选阈值；去重后减少计算量。
            values = np.unique(X[:, feat])
            # ↓ 只有一个取值无法分裂。
            if len(values) <= 1:
                continue
            # ↓ 为了速度，最多评估 24 个分位点（数据量大时仍可控制训练时间）。
            if len(values) > 24:
                # ↓ 用分位数取候选，避免排序后逐个枚举。
                values = np.unique(np.quantile(values, np.linspace(0.05, 0.95, 24)))
            # ↓ 逐个候选阈值。
            for t in values:
                # ↓ 左子集掩码。
                mask = X[:, feat] <= t
                # ↓ 左右样本数。
                nl = int(mask.sum())
                # ↓ 右边数量。
                nr = n - nl
                # ↓ 任意一边为空则跳过。
                if nl == 0 or nr == 0:
                    continue
                # ↓ 加权基尼 = 左占比*左基尼 + 右占比*右基尼。
                score = (nl / n) * self._gini(y[mask]) + (nr / n) * self._gini(y[~mask])
                # ↓ 比当前最优更小则更新。
                if score < best[2]:
                    # ↓ 记录特征、阈值、得分。
                    best = (feat, float(t), float(score))
        # ↓ 如果没有任何有效分裂，返回特征 -1。
        if best[0] < 0:
            return -1, 0.0, parent
        # ↓ 返回最优分裂。
        return best

    def _build(self, X: np.ndarray, y: np.ndarray, depth: int) -> _TreeNode:
        """递归构建树。"""
        # ↓ 创建节点并记录样本数。
        node = _TreeNode()
        # ↓ 样本数。
        node.samples = len(y)
        # ↓ 统计当前节点类别分布。
        values, counts = np.unique(y, return_counts=True)
        # ↓ 分布字典，键转字符串便于 JSON。
        node.distribution = {str(v): int(c) for v, c in zip(values, counts)}
        # ↓ 叶节点条件：达到深度、样本太少、或完全纯净。
        if depth >= self.max_depth or len(y) < self.min_samples or len(values) == 1:
            # ↓ 取多数类作为叶节点预测。
            node.value = values[int(np.argmax(counts))]
            # ↓ 返回叶节点。
            return node
        # ↓ 寻找最优分裂。
        feat, threshold, score = self._best_split(X, y)
        # ↓ 找不到有效分裂则退化为叶节点。
        if feat < 0:
            # ↓ 多数类。
            node.value = values[int(np.argmax(counts))]
            # ↓ 返回。
            return node
        # ↓ 计算分裂带来的不纯度下降，用于特征重要性。
        gain = self._gini(y) - score
        # ↓ 累计到对应特征。
        self.importance[feat] += max(gain, 0.0) * len(y)
        # ↓ 记录分裂信息。
        node.feature = feat
        node.threshold = threshold
        # ↓ 左子集掩码。
        mask = X[:, feat] <= threshold
        # ↓ 递归构建左子树，深度 +1。
        node.left = self._build(X[mask], y[mask], depth + 1)
        # ↓ 递归构建右子树。
        node.right = self._build(X[~mask], y[~mask], depth + 1)
        # ↓ 返回内部节点。
        return node

    def fit(self, X: np.ndarray, y: Sequence) -> "DecisionTree":
        """训练决策树。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 特征数。
        self.n_features = X.shape[1]
        # ↓ 初始化特征重要性。
        self.importance = np.zeros(self.n_features, dtype=np.float64)
        # ↓ 从深度 0 开始递归。
        self.root = self._build(X, y, 0)
        # ↓ 归一化重要性，便于展示为百分比。
        total = self.importance.sum()
        # ↓ 避免除零。
        if total > 0:
            self.importance = self.importance / total
        # ↓ 返回自身。
        return self

    def _predict_one(self, x: np.ndarray) -> Any:
        """单样本沿树下行。"""
        # ↓ 从根开始。
        node = self.root
        # ↓ 防御：未训练。
        if node is None:
            raise RuntimeError("DecisionTree has not been fitted.")
        # ↓ 循环直到叶节点。
        while node.value is None:
            # ↓ 根据阈值选择左右。
            node = node.left if x[node.feature] <= node.threshold else node.right
            # ↓ 异常保护：数据异常导致子节点为空时返回当前分布众数。
            if node is None:
                return None
        # ↓ 返回叶节点类别。
        return node.value

    def predict(self, X: np.ndarray) -> np.ndarray:
        """批量预测。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 逐样本预测。
        return np.asarray([self._predict_one(x) for x in X])

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """返回叶节点类别分布（拉普拉斯平滑），用于置信度展示。"""
        # ↓ 收集所有类别。
        classes = sorted(self._collect_classes(self.root))
        # ↓ 类别到下标。
        index = {c: i for i, c in enumerate(classes)}
        # ↓ 概率矩阵。
        probs = np.zeros((len(X), len(classes)))
        # ↓ 逐样本找到叶节点。
        for i, x in enumerate(np.asarray(X, dtype=np.float64)):
            # ↓ 从根开始。
            node = self.root
            # ↓ 下行到叶。
            while node is not None and node.value is None:
                # ↓ 左右选择。
                node = node.left if x[node.feature] <= node.threshold else node.right
            # ↓ 极端情况回退均匀分布。
            if node is None or not node.distribution:
                probs[i, :] = 1.0 / len(classes)
                continue
            # ↓ 总样本数。
            total = sum(node.distribution.values()) + len(classes)
            # ↓ 拉普拉斯平滑：每个类别先加 1，避免出现 0 概率。
            for cls, count in node.distribution.items():
                if cls in index:
                    probs[i, index[cls]] = (count + 1) / total
        # ↓ 返回。
        return probs

    def _collect_classes(self, node: "_TreeNode | None") -> set:
        """递归收集树中出现的所有类别。"""
        # ↓ 空节点返回空集合。
        if node is None:
            return set()
        # ↓ 叶子直接返回分布键。
        if node.value is not None:
            return set(node.distribution.keys())
        # ↓ 内部节点合并左右子树。
        return self._collect_classes(node.left) | self._collect_classes(node.right)

    def export(self) -> dict:
        """导出为可 JSON 序列化的嵌套字典，前端可画树状图。"""

        # ↓ 递归转换。
        def _dump(node: _TreeNode | None) -> dict | None:
            # ↓ 空节点。
            if node is None:
                return None
            # ↓ 叶节点。
            if node.value is not None:
                return {"leaf": True, "value": str(node.value), "samples": node.samples,
                        "distribution": node.distribution}
            # ↓ 内部节点。
            return {
                "leaf": False,
                "feature": node.feature,
                "threshold": round(node.threshold, 6),
                "samples": node.samples,
                "left": _dump(node.left),
                "right": _dump(node.right),
            }

        # ↓ 返回根节点结构。
        return _dump(self.root) or {}


# ============================================================
# 随机森林
# ============================================================

class RandomForest:
    """随机森林：训练多棵决策树，每棵使用自助采样与随机特征子集，投票降低方差。"""

    def __init__(self, n_estimators: int = 15, max_depth: int = 7, seed: int = 42):
        # ↓ 树的数量。
        self.n_estimators = max(1, int(n_estimators))
        # ↓ 单树最大深度。
        self.max_depth = max_depth
        # ↓ 随机种子。
        self.seed = seed
        # ↓ 训练后的树列表。
        self.trees: list[DecisionTree] = []
        # ↓ 每棵树使用的特征下标。
        self.feature_sets: list[np.ndarray] = []
        # ↓ 类别列表。
        self.classes: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: Sequence) -> "RandomForest":
        """训练森林。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 记录类别。
        self.classes = np.unique(y)
        # ↓ 随机数生成器。
        rng = np.random.default_rng(self.seed)
        # ↓ 清空旧模型，支持重复训练。
        self.trees = []
        self.feature_sets = []
        # ↓ 特征总数。
        n_features = X.shape[1]
        # ↓ 每次使用的特征数：分类任务常用 sqrt(n)。
        m = max(1, int(np.sqrt(n_features)))
        # ↓ 逐棵树训练。
        for _ in range(self.n_estimators):
            # ↓ 自助采样：有放回地抽取 n 个样本（约 63% 不重复）。
            idx = rng.integers(0, len(X), size=len(X))
            # ↓ 随机选特征子集。
            feats = np.sort(rng.choice(n_features, size=m, replace=False))
            # ↓ 构建并训练一棵树。
            tree = DecisionTree(max_depth=self.max_depth, min_samples=2)
            tree.fit(X[np.ix_(idx, feats)], y[idx])
            # ↓ 保存。
            self.trees.append(tree)
            self.feature_sets.append(feats)
        # ↓ 返回自身。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """多数投票预测。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 收集每棵树预测。
        all_preds = []
        # ↓ 逐树预测。
        for tree, feats in zip(self.trees, self.feature_sets):
            # ↓ 只取该树的特征子集。
            all_preds.append(tree.predict(X[:, feats]))
        # ↓ 转置为 (n_samples, n_trees)。
        stacked = np.stack(all_preds, axis=1)
        # ↓ 逐样本投票。
        result = []
        # ↓ 遍历。
        for row in stacked:
            # ↓ 统计。
            values, counts = np.unique(row, return_counts=True)
            # ↓ 多数类。
            result.append(values[int(np.argmax(counts))])
        # ↓ 返回。
        return np.asarray(result)

    def feature_importance(self) -> np.ndarray:
        """把各树的特征重要性映射回原始特征空间并平均。"""
        # ↓ 特征总数取最大下标 + 1。
        n_features = 0
        # ↓ 遍历特征集合。
        for feats in self.feature_sets:
            # ↓ 更新最大维度。
            n_features = max(n_features, int(feats.max()) + 1)
        # ↓ 初始化累计数组。
        total = np.zeros(n_features)
        # ↓ 累加每棵树的重要性。
        for tree, feats in zip(self.trees, self.feature_sets):
            # ↓ 树的重要性向量长度与特征子集一致。
            if tree.importance is not None:
                # ↓ 按特征下标累加。
                total[feats] += tree.importance
        # ↓ 平均并归一化。
        if len(self.trees):
            total /= len(self.trees)
        # ↓ 返回。
        return total


# ============================================================
# AdaBoost（决策树桩）
# ============================================================

class _Stump:
    """决策树桩：只分裂一次的最浅决策树，是 AdaBoost 的经典弱分类器。"""

    def __init__(self):
        # ↓ 特征下标。
        self.feature = 0
        # ↓ 阈值。
        self.threshold = 0.0
        # ↓ 左侧预测标签。
        self.left_label: Any = 0
        # ↓ 右侧预测标签。
        self.right_label: Any = 0
        # ↓ 左右两侧的带权错误率（用于计算 alpha）。
        self.error = 0.5

    def predict(self, X: np.ndarray) -> np.ndarray:
        """按阈值输出左右标签。"""
        # ↓ 布尔掩码。
        mask = X[:, self.feature] <= self.threshold
        # ↓ 用 np.where 组合两侧标签。
        return np.where(mask, self.left_label, self.right_label)


class AdaBoost:
    """AdaBoost 二分类器：逐步提高被误分类样本的权重，并让每轮弱分类器按错误率投票。"""

    def __init__(self, n_estimators: int = 25):
        # ↓ 弱分类器数量。
        self.n_estimators = max(1, int(n_estimators))
        # ↓ 弱分类器列表。
        self.stumps: list[_Stump] = []
        # ↓ 每个弱分类器的权重 alpha。
        self.alphas: list[float] = []
        # ↓ 两个类别（标签映射为 -1 / +1 便于公式推导）。
        self.neg_label: Any = 0
        # ↓ 正类标签。
        self.pos_label: Any = 1

    def fit(self, X: np.ndarray, y: Sequence) -> "AdaBoost":
        """训练 AdaBoost（要求二分类）。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 类别必须恰好两个，否则抛错提示调用方改用多分类方案。
        classes = np.unique(y)
        # ↓ 校验。
        if len(classes) != 2:
            raise ValueError("AdaBoost in this library supports binary classification only.")
        # ↓ 记录正负标签。
        self.neg_label, self.pos_label = classes[0], classes[1]
        # ↓ 映射到 -1 / +1。
        y_signed = np.where(y == self.pos_label, 1.0, -1.0)
        # ↓ 样本权重初始化为均匀分布。
        w = np.full(len(y), 1.0 / len(y))
        # ↓ 清空旧模型。
        self.stumps = []
        self.alphas = []
        # ↓ 逐轮训练。
        for _ in range(self.n_estimators):
            # ↓ 寻找当前权重下错误率最低的树桩。
            best_stump = None
            # ↓ 最低错误率。
            best_error = 1.0
            # ↓ 遍历特征。
            for feat in range(X.shape[1]):
                # ↓ 候选阈值取分位点，控制计算量。
                values = np.unique(np.quantile(X[:, feat], np.linspace(0.05, 0.95, 12)))
                # ↓ 遍历阈值。
                for t in values:
                    # ↓ 左侧掩码。
                    left = X[:, feat] <= t
                    # ↓ 尝试两种标签方向，取更优者。
                    for left_label, right_label in ((self.pos_label, self.neg_label), (self.neg_label, self.pos_label)):
                        # ↓ 预测。
                        pred = np.where(left, left_label, right_label)
                        # ↓ 加权错误率。
                        err = float(w[pred != y].sum())
                        # ↓ 更新最优。
                        if err < best_error:
                            best_error = err
                            # ↓ 构造树桩。
                            stump = _Stump()
                            stump.feature = feat
                            stump.threshold = float(t)
                            stump.left_label = left_label
                            stump.right_label = right_label
                            stump.error = max(err, 1e-10)
                            best_stump = stump
            # ↓ 没找到有效弱分类器则提前停止。
            if best_stump is None:
                break
            # ↓ 计算 alpha：错误率越低权重越大。
            alpha = 0.5 * np.log((1 - best_error) / max(best_error, 1e-10))
            # ↓ 保存。
            self.stumps.append(best_stump)
            self.alphas.append(float(alpha))
            # ↓ 更新样本权重：误分类样本权重放大。
            pred = best_stump.predict(X)
            # ↓ 指数损失更新。
            w = w * np.exp(-alpha * np.where(pred == y, 1.0, -1.0))
            # ↓ 归一化，保持总和为 1。
            w = w / w.sum()
            # ↓ 错误率为 0 时已完美分类，提前结束。
            if best_error < 1e-10:
                break
        # ↓ 返回自身。
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        """返回加权投票得分；大于 0 判为正类。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 初始得分全 0。
        score = np.zeros(len(X))
        # ↓ 累加每个弱分类器的贡献。
        for stump, alpha in zip(self.stumps, self.alphas):
            # ↓ 预测标签转 ±1。
            signed = np.where(stump.predict(X) == self.pos_label, 1.0, -1.0)
            # ↓ 加权。
            score += alpha * signed
        # ↓ 返回。
        return score

    def predict(self, X: np.ndarray) -> np.ndarray:
        """按得分符号输出原始标签。"""
        # ↓ 得分。
        score = self.decision_function(X)
        # ↓ 映射回原始标签。
        return np.where(score >= 0, self.pos_label, self.neg_label)


# ============================================================
# 逻辑回归（二分类 / 多分类）
# ============================================================

class LogisticRegression:
    """逻辑回归：线性模型 + Sigmoid/Softmax，用梯度下降优化交叉熵。"""

    def __init__(self, lr: float = 0.15, epochs: int = 400, l2: float = 1e-3, seed: int = 42):
        # ↓ 学习率。
        self.lr = lr
        # ↓ 迭代轮数。
        self.epochs = epochs
        # ↓ L2 正则系数，抑制过拟合。
        self.l2 = l2
        # ↓ 随机种子（用于初始化）。
        self.seed = seed
        # ↓ 权重矩阵 (n_features, n_classes)。
        self.W: np.ndarray | None = None
        # ↓ 偏置向量。
        self.b: np.ndarray | None = None
        # ↓ 类别列表。
        self.classes: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: Sequence) -> "LogisticRegression":
        """用全批量梯度下降训练。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 类别。
        self.classes = np.unique(y)
        # ↓ 类别数。
        k = len(self.classes)
        # ↓ 建立标签到下标映射。
        index = {c: i for i, c in enumerate(self.classes)}
        # ↓ 转 one-hot。
        Y = np.zeros((len(y), k))
        # ↓ 填值。
        for i, label in enumerate(y):
            Y[i, index[label]] = 1.0
        # ↓ 随机初始化权重（小方差，避免对称性）。
        rng = np.random.default_rng(self.seed)
        self.W = rng.normal(0, 0.01, size=(X.shape[1], k))
        # ↓ 偏置初始化为 0。
        self.b = np.zeros(k)
        # ↓ 梯度下降。
        for _ in range(self.epochs):
            # ↓ 线性得分。
            logits = X @ self.W + self.b
            # ↓ softmax 概率。
            P = softmax(logits)
            # ↓ 误差 = 预测 - 真实。
            diff = P - Y
            # ↓ 权重梯度 = X^T @ 误差 / n + L2 正则。
            grad_W = X.T @ diff / len(X) + self.l2 * self.W
            # ↓ 偏置梯度 = 误差均值。
            grad_b = diff.mean(axis=0)
            # ↓ 更新参数。
            self.W -= self.lr * grad_W
            self.b -= self.lr * grad_b
        # ↓ 返回自身。
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """输出类别概率。"""
        # ↓ 防御。
        if self.W is None or self.b is None:
            raise RuntimeError("LogisticRegression has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ softmax。
        return softmax(X @ self.W + self.b)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """取概率最大的类别。"""
        # ↓ 概率。
        P = self.predict_proba(X)
        # ↓ 映射回原始标签。
        return self.classes[np.argmax(P, axis=1)]


# ============================================================
# 支持向量机（线性软间隔，Hinge Loss + SGD）
# ============================================================

class LinearSVM:
    """线性支持向量机：用合页损失与 L2 正则训练，适合中小规模特征。"""

    def __init__(self, lr: float = 0.01, epochs: int = 400, C: float = 0.5, seed: int = 42):
        # ↓ 学习率。
        self.lr = lr
        # ↓ 迭代轮数。
        self.epochs = epochs
        # ↓ 正则强度的倒数：C 越大越不容忍误分类。
        self.C = C
        # ↓ 随机种子。
        self.seed = seed
        # ↓ 权重。
        self.W: np.ndarray | None = None
        # ↓ 偏置。
        self.b: float = 0.0
        # ↓ 类别。
        self.classes: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: Sequence) -> "LinearSVM":
        """训练多分类 SVM（一对多策略）。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 类别。
        self.classes = np.unique(y)
        # ↓ 多分类时训练 k 个二分类器，权重矩阵每列一个。
        self.W = np.zeros((X.shape[1], len(self.classes)))
        # ↓ 偏置向量。
        self.b = np.zeros(len(self.classes))
        # ↓ 随机数（用于打乱样本顺序）。
        rng = np.random.default_rng(self.seed)
        # ↓ 逐个类别训练。
        for ci, cls in enumerate(self.classes):
            # ↓ 当前类的 ±1 标签。
            t = np.where(y == cls, 1.0, -1.0)
            # ↓ 初始化当前列权重。
            w = np.zeros(X.shape[1])
            # ↓ 偏置。
            b = 0.0
            # ↓ 迭代。
            for _ in range(self.epochs):
                # ↓ 每轮打乱顺序，SGD 收敛更稳。
                order = rng.permutation(len(X))
                # ↓ 逐样本更新。
                for i in order:
                    # ↓ 间隔：t * (w·x + b)。
                    margin = t[i] * (w @ X[i] + b)
                    # ↓ 合页损失梯度：间隔小于 1 时才产生梯度。
                    if margin < 1:
                        # ↓ 损失对 w 的梯度为 -C*t*x；正则项梯度为 w/n，因此 w 加上 -lr*梯度。
                        w -= self.lr * (-self.C * t[i] * X[i] + w / len(X))
                        # ↓ 损失对 b 的梯度为 -C*t，同样取负号后更新。
                        b -= self.lr * (-self.C * t[i])
                    else:
                        # ↓ 间隔足够大时只做正则衰减。
                        w -= self.lr * (w / len(X))
            # ↓ 保存当前类参数。
            self.W[:, ci] = w
            self.b[ci] = b
        # ↓ 返回。
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        """返回各类别得分。"""
        # ↓ 防御。
        if self.W is None:
            raise RuntimeError("LinearSVM has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 线性得分。
        return X @ self.W + self.b

    def predict(self, X: np.ndarray) -> np.ndarray:
        """取得分最高的类别。"""
        # ↓ 得分。
        scores = self.decision_function(X)
        # ↓ 映射回原始标签。
        return self.classes[np.argmax(scores, axis=1)]


# ============================================================
# 线性判别分析（LDA）
# ============================================================

class LDA:
    """线性判别分析：假设各类共享协方差，寻找类间散度/类内散度最大的投影方向。"""

    def __init__(self):
        # ↓ 类别均值。
        self.means: list[np.ndarray] = []
        # ↓ 先验概率。
        self.priors: list[float] = []
        # ↓ 共享协方差的逆。
        self.inv_cov: np.ndarray | None = None
        # ↓ 类别列表。
        self.classes: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: Sequence) -> "LDA":
        """估计类均值、先验与池化协方差。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 类别。
        self.classes = np.unique(y)
        # ↓ 特征数。
        d = X.shape[1]
        # ↓ 池化协方差累计。
        cov = np.zeros((d, d))
        # ↓ 清空旧状态。
        self.means = []
        self.priors = []
        # ↓ 逐类统计。
        for cls in self.classes:
            # ↓ 该类样本。
            Xc = X[y == cls]
            # ↓ 类均值。
            mu = Xc.mean(axis=0) if len(Xc) else np.zeros(d)
            # ↓ 保存。
            self.means.append(mu)
            # ↓ 先验。
            self.priors.append(len(Xc) / len(X))
            # ↓ 类内散度：中心化后的协方差（有偏估计，分母用 n）。
            if len(Xc) > 1:
                # ↓ 中心化。
                centered = Xc - mu
                # ↓ 累加。
                cov += centered.T @ centered
        # ↓ 池化协方差除以 (n - k)，无偏估计。
        denom = max(1, len(X) - len(self.classes))
        # ↓ 得到协方差。
        cov = cov / denom
        # ↓ 加入微小对角项，保证矩阵可逆（防止特征共线）。
        cov += np.eye(d) * 1e-6
        # ↓ 求逆。
        self.inv_cov = np.linalg.pinv(cov)
        # ↓ 返回。
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        """计算每个类别的判别得分（线性判别函数）。"""
        # ↓ 防御。
        if self.inv_cov is None:
            raise RuntimeError("LDA has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 每个类别的得分。
        scores = np.zeros((len(X), len(self.classes)))
        # ↓ 逐类计算：x^T Σ^-1 μ - 0.5 μ^T Σ^-1 μ + ln P(c)。
        for i, (mu, prior) in enumerate(zip(self.means, self.priors)):
            # ↓ 投影。
            proj = X @ (self.inv_cov @ mu)
            # ↓ 常数项。
            const = 0.5 * mu @ self.inv_cov @ mu
            # ↓ 组合。
            scores[:, i] = proj - const + np.log(max(prior, 1e-12))
        # ↓ 返回得分。
        return scores

    def predict(self, X: np.ndarray) -> np.ndarray:
        """判别得分最大的类别。"""
        # ↓ 得分。
        scores = self.decision_function(X)
        # ↓ 映射标签。
        return self.classes[np.argmax(scores, axis=1)]


# ============================================================
# K-Means 聚类
# ============================================================

class KMeans:
    """K-Means：交替“分配样本→更新中心”，直到中心稳定。"""

    def __init__(self, n_clusters: int = 3, n_init: int = 5, max_iter: int = 100, seed: int = 42):
        # ↓ 簇数量。
        self.n_clusters = max(1, int(n_clusters))
        # ↓ 多次随机初始化取最优，缓解局部最优。
        self.n_init = max(1, int(n_init))
        # ↓ 单次最大迭代次数。
        self.max_iter = max_iter
        # ↓ 随机种子。
        self.seed = seed
        # ↓ 簇中心。
        self.cluster_centers: np.ndarray | None = None
        # ↓ 样本所属簇。
        self.labels_: np.ndarray | None = None
        # ↓ 簇内平方和（惯性）。
        self.inertia: float = float("inf")

    def _run_once(self, X: np.ndarray, rng: np.random.Generator):
        """执行一次完整的 K-Means。"""
        # ↓ 用 k-means++ 初始化：第一个中心随机，后续按距离平方概率选择，收敛更快。
        centers = [X[rng.integers(0, len(X))]]
        # ↓ 逐个选择剩余中心。
        for _ in range(1, self.n_clusters):
            # ↓ 每个样本到最近中心的距离平方。
            d2 = np.min(np.stack([((X - c) ** 2).sum(axis=1) for c in centers], axis=1), axis=1)
            # ↓ 概率与距离平方成正比。
            prob = d2 / max(d2.sum(), 1e-12)
            # ↓ 按概率抽样。
            centers.append(X[rng.choice(len(X), p=prob)])
        # ↓ 堆叠成矩阵。
        centers = np.stack(centers)
        # ↓ 迭代。
        labels = np.zeros(len(X), dtype=int)
        for _ in range(self.max_iter):
            # ↓ 计算每个样本到每个中心的距离。
            dist = np.stack([((X - c) ** 2).sum(axis=1) for c in centers], axis=1)
            # ↓ 分配到最近中心。
            new_labels = np.argmin(dist, axis=1)
            # ↓ 更新中心为簇内均值。
            new_centers = centers.copy()
            # ↓ 逐簇。
            for k in range(self.n_clusters):
                # ↓ 该簇样本。
                members = X[new_labels == k]
                # ↓ 空簇保持原中心，避免 NaN。
                if len(members):
                    new_centers[k] = members.mean(axis=0)
            # ↓ 判断是否收敛：中心几乎不动或标签不再变化。
            if np.allclose(new_centers, centers, atol=1e-8) or np.array_equal(new_labels, labels):
                # ↓ 更新并退出。
                centers = new_centers
                labels = new_labels
                break
            # ↓ 继续下一轮。
            centers = new_centers
            labels = new_labels
        # ↓ 计算惯性：所有样本到所属中心的平方距离和。
        inertia = float(np.sum((X - centers[labels]) ** 2))
        # ↓ 返回。
        return centers, labels, inertia

    def fit(self, X: np.ndarray) -> "KMeans":
        """多次运行取惯性最小的一次。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 随机数生成器。
        rng = np.random.default_rng(self.seed)
        # ↓ 最优结果占位。
        best = None
        # ↓ 多次初始化。
        for _ in range(self.n_init):
            # ↓ 运行一次。
            result = self._run_once(X, rng)
            # ↓ 比较惯性。
            if best is None or result[2] < best[2]:
                best = result
        # ↓ 保存最优。
        self.cluster_centers, self.labels_, self.inertia = best
        # ↓ 返回。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """把新样本分配到最近中心。"""
        # ↓ 防御。
        if self.cluster_centers is None:
            raise RuntimeError("KMeans has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 距离矩阵。
        dist = np.stack([((X - c) ** 2).sum(axis=1) for c in self.cluster_centers], axis=1)
        # ↓ 最近簇。
        return np.argmin(dist, axis=1)


# ============================================================
# PCA 主成份分析
# ============================================================

class PCA:
    """主成份分析：对中心化数据做特征值分解，保留方差最大的方向。"""

    def __init__(self, n_components: int = 2):
        # ↓ 主成份数量。
        self.n_components = max(1, int(n_components))
        # ↓ 均值。
        self.mean: np.ndarray | None = None
        # ↓ 投影矩阵 (n_features, n_components)。
        self.components: np.ndarray | None = None
        # ↓ 各主成份解释方差比例。
        self.explained_variance_ratio: np.ndarray | None = None

    def fit(self, X: np.ndarray) -> "PCA":
        """计算主成份。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 均值。
        self.mean = X.mean(axis=0)
        # ↓ 中心化。
        Xc = X - self.mean
        # ↓ 协方差矩阵（除以 n-1 为无偏估计）。
        cov = (Xc.T @ Xc) / max(1, len(X) - 1)
        # ↓ 对称矩阵特征值分解：eigh 返回升序特征值与特征向量。
        values, vectors = np.linalg.eigh(cov)
        # ↓ 取最大的 k 个（从后往前）。
        idx = np.argsort(values)[::-1][: self.n_components]
        # ↓ 特征值。
        top_values = values[idx]
        # ↓ 特征向量按列组成投影矩阵。
        self.components = vectors[:, idx]
        # ↓ 解释方差比例。
        total = values.sum()
        # ↓ 防止除零。
        self.explained_variance_ratio = top_values / total if total > 1e-12 else np.zeros_like(top_values)
        # ↓ 返回。
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        """把数据投影到主成份空间。"""
        # ↓ 防御。
        if self.components is None or self.mean is None:
            raise RuntimeError("PCA has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 中心化后投影。
        return (X - self.mean) @ self.components

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        """训练并转换。"""
        # ↓ 先 fit。
        self.fit(X)
        # ↓ 再 transform。
        return self.transform(X)


# ============================================================
# LSA 潜在语义分析
# ============================================================

class LSA:
    """潜在语义分析：对 TF-IDF 矩阵做截断 SVD，得到低维语义向量。

    为什么能降维：词共现矩阵中同义/相关词会落在相近方向，
    SVD 保留最大的奇异值方向，相当于把“词面”压缩为“语义主题”。
    """

    def __init__(self, n_components: int = 8):
        # ↓ 主题数量。
        self.n_components = max(1, int(n_components))
        # ↓ 词项均值（用于中心化）。
        self.mean: np.ndarray | None = None
        # ↓ 投影矩阵。
        self.components: np.ndarray | None = None
        # ↓ 奇异值。
        self.singular_values: np.ndarray | None = None

    def fit(self, X: np.ndarray) -> "LSA":
        """对稀疏矩阵做 SVD（这里用 numpy 的完整 SVD，演示规模足够）。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 均值。
        self.mean = X.mean(axis=0)
        # ↓ 中心化。
        Xc = X - self.mean
        # ↓ SVD 分解：Xc = U S V^T。
        try:
            # ↓ full_matrices=False 只计算经济型分解，速度更快。
            _, S, Vt = np.linalg.svd(Xc, full_matrices=False)
        except np.linalg.LinAlgError:
            # ↓ 极端情况下退化为随机投影（几乎不会发生）。
            S = np.ones(min(X.shape))
            Vt = np.eye(X.shape[1])[: len(S)]
        # ↓ 取前 k 个右奇异向量作为主题方向。
        k = min(self.n_components, len(S))
        self.components = Vt[:k].T
        # ↓ 保存奇异值。
        self.singular_values = S[:k]
        # ↓ 返回。
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        """把文档向量投影到语义空间。"""
        # ↓ 防御。
        if self.components is None or self.mean is None:
            raise RuntimeError("LSA has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 中心化后投影。
        return (X - self.mean) @ self.components

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        """训练并转换。"""
        # ↓ 训练。
        self.fit(X)
        # ↓ 转换。
        return self.transform(X)


# ============================================================
# 高斯混合模型 + EM 期望最大化
# ============================================================

class GMM:
    """高斯混合模型：用 EM 算法估计多个高斯分量的参数，可用于软聚类与异常检测。"""

    def __init__(self, n_components: int = 3, max_iter: int = 60, seed: int = 42):
        # ↓ 分量数。
        self.n_components = max(1, int(n_components))
        # ↓ 最大迭代次数。
        self.max_iter = max_iter
        # ↓ 随机种子。
        self.seed = seed
        # ↓ 分量权重。
        self.weights: np.ndarray | None = None
        # ↓ 各分量均值。
        self.means: np.ndarray | None = None
        # ↓ 各分量方差（对角协方差，数值稳定）。
        self.vars: np.ndarray | None = None
        # ↓ 对数似然历史，前端可画收敛曲线。
        self.log_likelihood_history: list[float] = []

    def _gaussian_pdf(self, X: np.ndarray, mean: np.ndarray, var: np.ndarray) -> np.ndarray:
        """对角高斯概率密度。"""
        # ↓ 防止方差为 0。
        var = np.maximum(var, 1e-6)
        # ↓ 归一化系数。
        coef = 1.0 / np.sqrt((2 * np.pi) ** X.shape[1] * np.prod(var))
        # ↓ 指数项。
        expo = -0.5 * np.sum((X - mean) ** 2 / var, axis=1)
        # ↓ 返回密度。
        return coef * np.exp(expo)

    def fit(self, X: np.ndarray) -> "GMM":
        """EM 训练：E 步计算责任度，M 步更新参数。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 样本数、特征数。
        n, d = X.shape
        # ↓ 随机数。
        rng = np.random.default_rng(self.seed)
        # ↓ 用 K-Means 初始化均值，收敛更稳。
        km = KMeans(n_clusters=self.n_components, seed=self.seed).fit(X)
        # ↓ 均值。
        self.means = km.cluster_centers.copy()
        # ↓ 方差初始化为全局方差。
        global_var = X.var(axis=0) + 1e-3
        # ↓ 每个分量一组方差。
        self.vars = np.tile(global_var, (self.n_components, 1))
        # ↓ 权重均匀。
        self.weights = np.full(self.n_components, 1.0 / self.n_components)
        # ↓ 清空历史。
        self.log_likelihood_history = []
        # ↓ 迭代。
        for _ in range(self.max_iter):
            # ↓ E 步：计算每个样本属于每个分量的未归一化概率。
            weighted = np.zeros((n, self.n_components))
            # ↓ 逐分量。
            for k in range(self.n_components):
                weighted[:, k] = self.weights[k] * self._gaussian_pdf(X, self.means[k], self.vars[k])
            # ↓ 每行总和（似然）。
            total = weighted.sum(axis=1, keepdims=True)
            # ↓ 防止除零。
            total = np.maximum(total, 1e-300)
            # ↓ 责任度 γ。
            gamma = weighted / total
            # ↓ 记录对数似然，监控收敛。
            self.log_likelihood_history.append(float(np.log(total).sum()))
            # ↓ M 步：更新权重。
            nk = gamma.sum(axis=0)
            # ↓ 新权重。
            self.weights = nk / n
            # ↓ 更新均值。
            for k in range(self.n_components):
                # ↓ 加权平均。
                self.means[k] = (gamma[:, k:k + 1] * X).sum(axis=0) / max(nk[k], 1e-10)
                # ↓ 更新方差。
                self.vars[k] = (gamma[:, k:k + 1] * (X - self.means[k]) ** 2).sum(axis=0) / max(nk[k], 1e-10)
                # ↓ 方差下限，避免退化成尖峰。
                self.vars[k] = np.maximum(self.vars[k], 1e-6)
        # ↓ 返回。
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """返回软分配概率（责任度）。"""
        # ↓ 防御。
        if self.weights is None or self.means is None or self.vars is None:
            raise RuntimeError("GMM has not been fitted.")
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 加权密度。
        weighted = np.zeros((len(X), self.n_components))
        # ↓ 逐分量。
        for k in range(self.n_components):
            weighted[:, k] = self.weights[k] * self._gaussian_pdf(X, self.means[k], self.vars[k])
        # ↓ 归一化。
        total = np.maximum(weighted.sum(axis=1, keepdims=True), 1e-300)
        # ↓ 返回。
        return weighted / total

    def predict(self, X: np.ndarray) -> np.ndarray:
        """硬分配：取概率最大的分量。"""
        # ↓ 概率。
        return np.argmax(self.predict_proba(X), axis=1)


# ============================================================
# 多层感知机（前馈神经网络 + BP 反向传播）
# ============================================================

class MLP:
    """多层感知机：支持任意隐藏层结构，ReLU 激活 + Softmax 输出，SGD + 动量训练。

    课程对应：浅层神经网络（1 个隐藏层）、前馈神经网络、反馈神经网络（BP）、深度神经网络（多层）。
    """

    def __init__(self, hidden: tuple[int, ...] = (32, 16), epochs: int = 200, lr: float = 0.1, l2: float = 1e-4,
                 seed: int = 42, batch_size: int = 32):
        # ↓ 隐藏层维度，例如 (64, 32) 表示两层。
        self.hidden = tuple(hidden)
        # ↓ 训练轮数。
        self.epochs = epochs
        # ↓ 学习率。
        self.lr = lr
        # ↓ L2 正则。
        self.l2 = l2
        # ↓ 随机种子。
        self.seed = seed
        # ↓ 批大小。
        self.batch_size = batch_size
        # ↓ 权重列表：第 i 层权重形状 (in, out)。
        self.weights: list[np.ndarray] = []
        # ↓ 偏置列表。
        self.biases: list[np.ndarray] = []
        # ↓ 类别列表。
        self.classes: np.ndarray | None = None
        # ↓ 训练损失历史。
        self.loss_history: list[float] = []

    def _init_params(self, n_features: int, n_classes: int, rng: np.random.Generator) -> None:
        """He 初始化：适用于 ReLU 网络，能缓解梯度消失。"""
        # ↓ 各层维度：输入 → 隐藏... → 输出。
        dims = [n_features, *self.hidden, n_classes]
        # ↓ 清空。
        self.weights = []
        self.biases = []
        # ↓ 逐层初始化。
        for i in range(len(dims) - 1):
            # ↓ 输入维度。
            fan_in = dims[i]
            # ↓ He 初始化标准差。
            std = np.sqrt(2.0 / max(1, fan_in))
            # ↓ 权重矩阵。
            self.weights.append(rng.normal(0, std, size=(dims[i], dims[i + 1])))
            # ↓ 偏置全 0。
            self.biases.append(np.zeros(dims[i + 1]))

    def _forward(self, X: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """前向传播，返回每层激活值与线性输出（反向传播需要缓存）。"""
        # ↓ 激活列表，第 0 项是输入。
        activations = [X]
        # ↓ 线性输出列表。
        zs = []
        # ↓ 当前输入。
        h = X
        # ↓ 遍历除最后一层外的所有层。
        for i in range(len(self.weights) - 1):
            # ↓ 线性变换。
            z = h @ self.weights[i] + self.biases[i]
            # ↓ 记录。
            zs.append(z)
            # ↓ ReLU 激活。
            h = np.maximum(z, 0.0)
            # ↓ 记录激活。
            activations.append(h)
        # ↓ 输出层线性变换。
        z_out = h @ self.weights[-1] + self.biases[-1]
        # ↓ 记录。
        zs.append(z_out)
        # ↓ 返回。
        return activations, zs

    def fit(self, X: np.ndarray, y: Sequence) -> "MLP":
        """训练网络。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y)
        # ↓ 类别。
        self.classes = np.unique(y)
        # ↓ 标签映射。
        index = {c: i for i, c in enumerate(self.classes)}
        # ↓ 整数标签。
        y_idx = np.array([index[v] for v in y])
        # ↓ one-hot。
        Y = one_hot(y_idx, len(self.classes))
        # ↓ 随机数。
        rng = np.random.default_rng(self.seed)
        # ↓ 参数初始化。
        self._init_params(X.shape[1], len(self.classes), rng)
        # ↓ 动量缓存：与参数同形状，初始为 0。
        vW = [np.zeros_like(w) for w in self.weights]
        # ↓ 偏置动量。
        vb = [np.zeros_like(b) for b in self.biases]
        # ↓ 清空损失历史。
        self.loss_history = []
        # ↓ 训练轮。
        for _ in range(self.epochs):
            # ↓ 打乱样本。
            order = rng.permutation(len(X))
            # ↓ 本轮总损失。
            epoch_loss = 0.0
            # ↓ 小批量训练。
            for start in range(0, len(X), self.batch_size):
                # ↓ 批索引。
                batch = order[start:start + self.batch_size]
                # ↓ 批输入。
                Xb = X[batch]
                # ↓ 批标签。
                Yb = Y[batch]
                # ↓ 前向。
                activations, zs = self._forward(Xb)
                # ↓ 输出概率。
                P = softmax(zs[-1])
                # ↓ 交叉熵损失（加上 L2）。
                loss = -np.mean(np.sum(Yb * np.log(np.maximum(P, 1e-12)), axis=1))
                # ↓ 累加。
                epoch_loss += loss * len(batch)
                # ↓ 输出层误差：P - Y。
                delta = (P - Yb) / len(batch)
                # ↓ 反向传播。
                for layer in range(len(self.weights) - 1, -1, -1):
                    # ↓ 当前层输入激活。
                    a_prev = activations[layer]
                    # ↓ 权重梯度。
                    grad_W = a_prev.T @ delta + self.l2 * self.weights[layer]
                    # ↓ 偏置梯度。
                    grad_b = delta.sum(axis=0)
                    # ↓ 计算传给上一层的误差（除第 0 层外）。
                    if layer > 0:
                        # ↓ 先对线性输出求导。
                        delta_prev = delta @ self.weights[layer].T
                        # ↓ ReLU 导数：z>0 处为 1。
                        delta_prev *= (zs[layer - 1] > 0)
                        # ↓ 更新 delta。
                        delta = delta_prev
                    # ↓ 动量更新：v = 0.9v - lr*grad；w += v。
                    vW[layer] = 0.9 * vW[layer] - self.lr * grad_W
                    # ↓ 偏置动量。
                    vb[layer] = 0.9 * vb[layer] - self.lr * grad_b
                    # ↓ 应用更新。
                    self.weights[layer] += vW[layer]
                    self.biases[layer] += vb[layer]
            # ↓ 记录平均损失。
            self.loss_history.append(float(epoch_loss / len(X)))
        # ↓ 返回。
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """输出概率。"""
        # ↓ 防御。
        if not self.weights:
            raise RuntimeError("MLP has not been fitted.")
        # ↓ 前向。
        _, zs = self._forward(np.asarray(X, dtype=np.float64))
        # ↓ softmax。
        return softmax(zs[-1])

    def predict(self, X: np.ndarray) -> np.ndarray:
        """输出类别。"""
        # ↓ 概率。
        P = self.predict_proba(X)
        # ↓ 映射标签。
        return self.classes[np.argmax(P, axis=1)]


# ============================================================
# 回归分析：线性回归与岭回归
# ============================================================

class LinearRegression:
    """普通最小二乘线性回归：β = (X^T X)^-1 X^T y。"""

    def __init__(self, fit_intercept: bool = True):
        # ↓ 是否拟合截距。
        self.fit_intercept = fit_intercept
        # ↓ 系数。
        self.coef: np.ndarray | None = None
        # ↓ 截距。
        self.intercept: float = 0.0

    def fit(self, X: np.ndarray, y: Sequence) -> "LinearRegression":
        """闭式解训练。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 目标值。
        y = np.asarray(y, dtype=np.float64)
        # ↓ 需要截距时给 X 加一列 1。
        if self.fit_intercept:
            # ↓ 拼接常数列。
            Xd = np.hstack([np.ones((len(X), 1)), X])
        else:
            # ↓ 不加。
            Xd = X
        # ↓ 用最小二乘求解，lstsq 比直接求逆更稳定（可处理秩亏）。
        beta, *_ = np.linalg.lstsq(Xd, y, rcond=None)
        # ↓ 拆分截距与系数。
        if self.fit_intercept:
            # ↓ 截距。
            self.intercept = float(beta[0])
            # ↓ 系数。
            self.coef = beta[1:]
        else:
            # ↓ 无截距。
            self.intercept = 0.0
            # ↓ 系数。
            self.coef = beta
        # ↓ 返回。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """线性预测。"""
        # ↓ 防御。
        if self.coef is None:
            raise RuntimeError("LinearRegression has not been fitted.")
        # ↓ 矩阵乘法 + 截距。
        return np.asarray(X, dtype=np.float64) @ self.coef + self.intercept

    def score(self, X: np.ndarray, y: Sequence) -> float:
        """R² 决定系数：1 表示完美拟合，0 表示与均值预测相当。"""
        # ↓ 预测。
        pred = self.predict(X)
        # ↓ 真实值。
        y = np.asarray(y, dtype=np.float64)
        # ↓ 残差平方和。
        ss_res = float(((y - pred) ** 2).sum())
        # ↓ 总平方和。
        ss_tot = float(((y - y.mean()) ** 2).sum())
        # ↓ 防止除零。
        return 1.0 - ss_res / max(ss_tot, 1e-12)


class Ridge:
    """岭回归：在最小二乘上加入 L2 正则，缓解多重共线性。"""

    def __init__(self, alpha: float = 1.0, fit_intercept: bool = True):
        # ↓ 正则强度。
        self.alpha = alpha
        # ↓ 是否拟合截距。
        self.fit_intercept = fit_intercept
        # ↓ 系数。
        self.coef: np.ndarray | None = None
        # ↓ 截距。
        self.intercept: float = 0.0

    def fit(self, X: np.ndarray, y: Sequence) -> "Ridge":
        """闭式解：β = (X^T X + αI)^-1 X^T y。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 目标。
        y = np.asarray(y, dtype=np.float64)
        # ↓ 中心化处理截距：先减均值，求系数后再还原截距。
        if self.fit_intercept:
            # ↓ 均值。
            x_mean = X.mean(axis=0)
            # ↓ 目标均值。
            y_mean = y.mean()
            # ↓ 中心化。
            Xc = X - x_mean
            # ↓ 中心化目标。
            yc = y - y_mean
        else:
            # ↓ 不中心化。
            Xc = X
            # ↓ 目标不变。
            yc = y
            # ↓ 占位。
            x_mean = np.zeros(X.shape[1])
            # ↓ 占位。
            y_mean = 0.0
        # ↓ 正则矩阵。
        reg = self.alpha * np.eye(Xc.shape[1])
        # ↓ 求解。
        self.coef = np.linalg.solve(Xc.T @ Xc + reg, Xc.T @ yc)
        # ↓ 还原截距。
        self.intercept = float(y_mean - x_mean @ self.coef) if self.fit_intercept else 0.0
        # ↓ 返回。
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """预测。"""
        # ↓ 防御。
        if self.coef is None:
            raise RuntimeError("Ridge has not been fitted.")
        # ↓ 线性组合。
        return np.asarray(X, dtype=np.float64) @ self.coef + self.intercept

    def score(self, X: np.ndarray, y: Sequence) -> float:
        """R²。"""
        # ↓ 预测。
        pred = self.predict(X)
        # ↓ 真实值。
        y = np.asarray(y, dtype=np.float64)
        # ↓ 残差与总平方和。
        ss_res = float(((y - pred) ** 2).sum())
        # ↓ 总平方和。
        ss_tot = float(((y - y.mean()) ** 2).sum())
        # ↓ 返回。
        return 1.0 - ss_res / max(ss_tot, 1e-12)


# ============================================================
# 简单时间序列工具：移动平均、线性趋势、季节性分解
# ============================================================

def moving_average(values: Sequence, window: int = 7) -> np.ndarray:
    """计算移动平均：用滑动窗口均值平滑噪声。

    边界处理：前 window-1 个点用已有数据的均值，保证输出长度与输入一致。
    """
    # ↓ 转数组。
    arr = np.asarray(values, dtype=np.float64)
    # ↓ 窗口至少 1。
    window = max(1, int(window))
    # ↓ 结果。
    out = np.zeros(len(arr))
    # ↓ 逐点计算。
    for i in range(len(arr)):
        # ↓ 窗口起点。
        start = max(0, i - window + 1)
        # ↓ 均值。
        out[i] = arr[start:i + 1].mean()
    # ↓ 返回。
    return out


def linear_trend(values: Sequence) -> tuple[float, float]:
    """拟合 y = a*t + b 的线性趋势，返回 (斜率, 截距)。"""
    # ↓ 转数组。
    arr = np.asarray(values, dtype=np.float64)
    # ↓ 时间轴。
    t = np.arange(len(arr), dtype=np.float64)
    # ↓ 用最小二乘求斜率与截距（polyfit 返回高次到低次）。
    slope, intercept = np.polyfit(t, arr, 1)
    # ↓ 返回。
    return float(slope), float(intercept)


def z_scores(values: Sequence) -> np.ndarray:
    """计算每个点的 Z 分数，用于异常检测。"""
    # ↓ 转数组。
    arr = np.asarray(values, dtype=np.float64)
    # ↓ 均值与标准差。
    mu = arr.mean()
    # ↓ 标准差。
    sigma = arr.std()
    # ↓ 防止除零。
    if sigma < 1e-12:
        return np.zeros_like(arr)
    # ↓ 标准化。
    return (arr - mu) / sigma
