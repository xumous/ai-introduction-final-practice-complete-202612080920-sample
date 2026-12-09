# -*- coding: utf-8 -*-
"""mini_ai.py —— 纯 Python 实现的机器学习 / 深度学习算法库（零第三方依赖）。

为什么自己实现而不是用 scikit-learn / PyTorch：
1. 用户要求单文件 EXE 在“什么都没有的 Windows”上直接运行；sklearn/torch 会让 EXE 膨胀到
   数百 MB 且容易缺少 VC 运行库。这里所有算法只用 Python 列表与数学公式，打包后仅增加几十 KB；
2. 《人工智能导论》期末实践要求“应用所有常见 AI 方法”，自己实现能清楚展示每一步计算，
   每行都能对应教材公式；
3. 数据规模都是教学演示级别（几十到几百条），纯 Python 的速度完全够用。

本文件覆盖：线性回归、岭回归、逻辑回归、决策树、朴素贝叶斯、KNN、K-Means、PCA、LDA、
AdaBoost、线性 SVM、EM/GMM、前馈神经网络（BP）、卷积与池化、残差连接、自注意力（Transformer）、
以及分类指标。搜索 / 博弈 / 逻辑 / 文本算法在 ai_logic.py 中。

所有函数都遵循“输入普通 Python 结构（list/dict），输出普通 Python 结构”的约定，
方便 Flask 直接 jsonify，也方便前端直接画图。
"""

# 标准库：math 提供 exp/sqrt/log，random 提供可复现的随机数，用于初始化与打乱顺序。
import math  # 数学函数
import random  # 伪随机数（固定种子保证实验可复现）


# ---------------------------------------------------------------------------
# 一、基础向量 / 矩阵运算
# ---------------------------------------------------------------------------


def mean(values):  # 求均值
    """返回算术平均数；空列表返回 0.0，避免除零。"""
    if not values:  # 空输入
        return 0.0  # 返回 0，保证调用方不崩
    return sum(values) / float(len(values))  # 求和后除以个数


def variance(values):  # 求方差（总体方差）
    """返回总体方差；空列表返回 0.0。"""
    if not values:  # 空输入
        return 0.0  # 返回 0
    m = mean(values)  # 先求均值
    return sum((v - m) ** 2 for v in values) / float(len(values))  # 偏差平方的平均


def std(values):  # 求标准差
    """返回总体标准差。"""
    return math.sqrt(variance(values))  # 方差开方


def normalize(vec):  # L2 归一化
    """把向量缩放为单位长度；零向量原样返回。"""
    norm = math.sqrt(sum(v * v for v in vec))  # 计算 L2 范数
    if norm == 0:  # 零向量无法归一化
        return list(vec)  # 原样返回副本
    return [v / norm for v in vec]  # 每个分量除以范数


def dot(a, b):  # 向量点积
    """返回两个等长向量的点积。"""
    return sum(x * y for x, y in zip(a, b))  # 对应分量相乘再求和


def mat_vec(matrix, vec):  # 矩阵乘向量
    """返回 M×N 矩阵与长度 N 向量的乘积（长度 M）。"""
    return [dot(row, vec) for row in matrix]  # 每一行与向量做点积


def transpose(matrix):  # 矩阵转置
    """把 M×N 矩阵转成 N×M。"""
    if not matrix:  # 空矩阵
        return []  # 返回空
    return [list(col) for col in zip(*matrix)]  # zip(*m) 天然按列聚合


def mat_mul(a, b):  # 矩阵乘法
    """返回 A(M×K) 与 B(K×N) 的乘积 M×N。"""
    bt = transpose(b)  # 先转置 B，便于按行点积
    return [[dot(row, col) for col in bt] for row in a]  # 结果第 i 行第 j 列 = A 第 i 行 · B 第 j 列


def add_vec(a, b):  # 向量相加
    """逐分量相加。"""
    return [x + y for x, y in zip(a, b)]  # 列表推导


def sub_vec(a, b):  # 向量相减
    """逐分量相减。"""
    return [x - y for x, y in zip(a, b)]  # 列表推导


def scale_vec(a, k):  # 向量数乘
    """每个分量乘以标量 k。"""
    return [x * k for x in a]  # 列表推导


# ---------------------------------------------------------------------------
# 二、线性方程组与线性回归
# ---------------------------------------------------------------------------


def solve_linear_system(a, b):  # 高斯消元求解 Ax=b
    """用带部分主元的高斯消元法解线性方程组，返回 x；奇异矩阵时返回 None。"""
    n = len(a)  # 方程个数
    m = [list(row) + [b[i]] for i, row in enumerate(a)]  # 构造增广矩阵（深拷贝，避免修改入参）
    for col in range(n):  # 逐列消元
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))  # 选绝对值最大的行作主元，提升数值稳定性
        if abs(m[pivot][col]) < 1e-12:  # 主元接近 0
            return None  # 矩阵奇异，无唯一解
        m[col], m[pivot] = m[pivot], m[col]  # 交换行
        pv = m[col][col]  # 主元值
        m[col] = [v / pv for v in m[col]]  # 主元行归一化
        for r in range(n):  # 消去其它行的该列
            if r == col:  # 跳过主元行
                continue  # 继续
            factor = m[r][col]  # 待消去系数
            if factor != 0:  # 避免无意义运算
                m[r] = [vr - factor * vc for vr, vc in zip(m[r], m[col])]  # 行变换
    return [m[i][n] for i in range(n)]  # 最后一列即解


def linear_regression_fit(x_rows, y, ridge=0.0):  # 最小二乘 / 岭回归
    """拟合 y = Xw + b；ridge>0 时加入 L2 正则，返回 {"w": [...], "b": 截距}。"""
    n = len(x_rows)  # 样本数
    if n == 0:  # 无数据
        return {"w": [], "b": 0.0}  # 返回空模型
    d = len(x_rows[0])  # 特征维度
    xm = [mean([row[j] for row in x_rows]) for j in range(d)]  # 每个特征的均值
    ym = mean(y)  # 目标均值
    xc = [[row[j] - xm[j] for j in range(d)] for row in x_rows]  # 中心化特征
    yc = [v - ym for v in y]  # 中心化目标
    xtx = [[0.0] * d for _ in range(d)]  # 构造 X^T X
    for i in range(d):  # 遍历特征 i
        for j in range(d):  # 遍历特征 j
            xtx[i][j] = sum(xc[r][i] * xc[r][j] for r in range(n))  # 累加内积
        xtx[i][i] += ridge  # 对角线加正则项（岭回归的本质）
    xty = [sum(xc[r][i] * yc[r] for r in range(n)) for i in range(d)]  # 构造 X^T y
    w = solve_linear_system(xtx, xty)  # 解正规方程
    if w is None:  # 奇异（如特征共线）
        w = [0.0] * d  # 退化为零权重
    b = ym - sum(w[j] * xm[j] for j in range(d))  # 由中心化关系反推截距
    return {"w": w, "b": b}  # 返回模型


def linear_regression_predict(model, x):  # 线性模型预测
    """返回 w·x + b。"""
    return dot(model["w"], x) + model["b"]  # 点积加截距


def r2_score(y_true, y_pred):  # 决定系数 R²
    """越接近 1 拟合越好；真值全相同时返回 1.0。"""
    ym = mean(y_true)  # 真值均值
    ss_tot = sum((v - ym) ** 2 for v in y_true)  # 总平方和
    ss_res = sum((a - b) ** 2 for a, b in zip(y_true, y_pred))  # 残差平方和
    if ss_tot == 0:  # 真值无波动
        return 1.0 if ss_res == 0 else 0.0  # 完全一致才算 1
    return 1.0 - ss_res / ss_tot  # 标准定义


# ---------------------------------------------------------------------------
# 三、逻辑回归（二分类）
# ---------------------------------------------------------------------------


def sigmoid(z):  # Sigmoid 激活
    """把任意实数压到 (0,1)；对极大/极小值做了溢出保护。"""
    if z >= 0:  # 正数区间
        ez = math.exp(-z)  # exp(-z) 不会溢出
        return 1.0 / (1.0 + ez)  # 标准公式
    ez = math.exp(z)  # 负数区间改用等价变形
    return ez / (1.0 + ez)  # 避免 exp 溢出


def logistic_regression_fit(x_rows, y, lr=0.08, epochs=400, l2=0.001):  # 逻辑回归训练
    """用批量梯度下降训练二分类逻辑回归，返回 {"w","b"}。"""
    n = len(x_rows)  # 样本数
    if n == 0:  # 无数据
        return {"w": [], "b": 0.0}  # 空模型
    d = len(x_rows[0])  # 特征维度
    w = [0.0] * d  # 权重初始化
    b = 0.0  # 偏置初始化
    for _ in range(epochs):  # 迭代轮数
        gw = [0.0] * d  # 权重梯度累加器
        gb = 0.0  # 偏置梯度累加器
        for i in range(n):  # 遍历样本
            p = sigmoid(dot(w, x_rows[i]) + b)  # 预测概率
            err = p - y[i]  # 交叉熵对 logit 的梯度 = p - y
            for j in range(d):  # 累加每个特征
                gw[j] += err * x_rows[i][j]  # 链式法则
            gb += err  # 偏置梯度
        for j in range(d):  # 更新权重
            w[j] -= lr * (gw[j] / n + l2 * w[j])  # 平均梯度 + L2 正则
        b -= lr * gb / n  # 更新偏置
    return {"w": w, "b": b}  # 返回模型


def logistic_predict_proba(model, x):  # 预测正类概率
    """返回 0~1 之间的概率。"""
    return sigmoid(dot(model["w"], x) + model["b"])  # 线性组合后过 Sigmoid


def accuracy(y_true, y_pred):  # 准确率
    """预测正确的比例。"""
    if not y_true:  # 空输入
        return 0.0  # 返回 0
    return sum(1 for a, b in zip(y_true, y_pred) if a == b) / float(len(y_true))  # 相等计数 / 总数


def confusion_matrix(y_true, y_pred, labels=None):  # 混淆矩阵
    """返回 {"labels": [...], "matrix": [[...]]}，行是真值、列是预测。"""
    if labels is None:  # 未指定标签
        labels = sorted(set(list(y_true) + list(y_pred)))  # 自动收集
    index = {lab: i for i, lab in enumerate(labels)}  # 标签到下标的映射
    matrix = [[0] * len(labels) for _ in labels]  # 初始化方阵
    for t, p in zip(y_true, y_pred):  # 遍历每个样本
        matrix[index[t]][index[p]] += 1  # 对应格子加一
    return {"labels": labels, "matrix": matrix}  # 返回


def precision_recall_f1(y_true, y_pred, positive=1):  # 精确率 / 召回率 / F1
    """针对指定正类计算 P/R/F1。"""
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == positive and p == positive)  # 真正例
    fp = sum(1 for t, p in zip(y_true, y_pred) if t != positive and p == positive)  # 假正例
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == positive and p != positive)  # 假负例
    prec = tp / float(tp + fp) if (tp + fp) else 0.0  # 精确率
    rec = tp / float(tp + fn) if (tp + fn) else 0.0  # 召回率
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0  # F1
    return {"precision": prec, "recall": rec, "f1": f1}  # 返回


# ---------------------------------------------------------------------------
# 四、决策树（ID3 / 信息增益）与随机森林式集成所需的基础
# ---------------------------------------------------------------------------


def entropy(labels):  # 信息熵
    """返回标签分布的熵（以 2 为底）。"""
    total = len(labels)  # 样本总数
    if total == 0:  # 空集
        return 0.0  # 熵为 0
    counts = {}  # 计数表
    for lab in labels:  # 遍历标签
        counts[lab] = counts.get(lab, 0) + 1  # 累加
    ent = 0.0  # 熵累加器
    for c in counts.values():  # 遍历每类计数
        p = c / float(total)  # 类概率
        ent -= p * math.log(p, 2)  # -p log2 p
    return ent  # 返回熵


def gini(labels):  # 基尼不纯度（CART 用）
    """返回 1 - Σp²。"""
    total = len(labels)  # 总数
    if total == 0:  # 空集
        return 0.0  # 返回 0
    counts = {}  # 计数表
    for lab in labels:  # 统计
        counts[lab] = counts.get(lab, 0) + 1  # 累加
    return 1.0 - sum((c / float(total)) ** 2 for c in counts.values())  # 基尼公式


def _majority(labels):  # 取多数类
    """返回出现次数最多的标签。"""
    counts = {}  # 计数
    for lab in labels:  # 遍历
        counts[lab] = counts.get(lab, 0) + 1  # 累加
    return max(counts, key=counts.get) if counts else None  # 取最大


def decision_tree_fit(x_rows, y, feature_names=None, max_depth=5, min_samples=2):  # 训练决策树
    """递归构建 ID3 决策树，返回嵌套字典结构，可直接 jsonify 给前端画树。"""
    if feature_names is None:  # 未提供特征名
        feature_names = ["f%d" % i for i in range(len(x_rows[0]) if x_rows else 0)]  # 自动命名

    def build(rows_idx, depth):  # 内部递归函数
        labels = [y[i] for i in rows_idx]  # 当前节点的标签
        node = {"n": len(rows_idx), "dist": {str(l): labels.count(l) for l in set(labels)}}  # 节点统计，便于前端可视化
        if depth >= max_depth or len(set(labels)) <= 1 or len(rows_idx) < min_samples:  # 停止条件
            node["leaf"] = True  # 标记叶子
            node["label"] = _majority(labels)  # 叶子预测值
            return node  # 返回
        base = entropy(labels)  # 父节点熵
        best = None  # 最佳划分信息
        for f in range(len(feature_names)):  # 遍历每个特征
            values = sorted(set(x_rows[i][f] for i in rows_idx))  # 该特征的所有取值（决策树这里按离散值划分）
            if len(values) <= 1:  # 只有一个取值无法划分
                continue  # 跳过
            for v in values[:-1]:  # 尝试每个切分点（<=v 与 >v）
                left = [i for i in rows_idx if x_rows[i][f] <= v]  # 左子集
                right = [i for i in rows_idx if x_rows[i][f] > v]  # 右子集
                if not left or not right:  # 空子集无意义
                    continue  # 跳过
                cond = (len(left) * entropy([y[i] for i in left]) + len(right) * entropy([y[i] for i in right])) / len(
                    rows_idx)  # 条件熵
                gain = base - cond  # 信息增益
                if best is None or gain > best["gain"]:  # 更优划分
                    best = {"gain": gain, "f": f, "v": v, "left": left, "right": right}  # 记录
        if best is None or best["gain"] <= 1e-9:  # 无法继续提升纯度
            node["leaf"] = True  # 叶子
            node["label"] = _majority(labels)  # 多数类
            node["gain"] = 0.0  # 增益 0
            return node  # 返回
        node["leaf"] = False  # 内部节点
        node["feature"] = feature_names[best["f"]]  # 划分特征名
        node["feature_index"] = best["f"]  # 划分特征下标
        node["threshold"] = best["v"]  # 划分阈值
        node["gain"] = round(best["gain"], 6)  # 信息增益（保留 6 位）
        node["left"] = build(best["left"], depth + 1)  # 递归左子树
        node["right"] = build(best["right"], depth + 1)  # 递归右子树
        return node  # 返回节点

    return build(list(range(len(x_rows))), 0)  # 从根开始构建


def decision_tree_predict(tree, x):  # 决策树预测
    """沿树下降到叶子并返回叶子的类别。"""
    node = tree  # 当前节点
    while not node.get("leaf"):  # 直到叶子
        if x[node["feature_index"]] <= node["threshold"]:  # 走左分支
            node = node["left"]  # 更新
        else:  # 走右分支
            node = node["right"]  # 更新
    return node.get("label")  # 返回叶子类别


def tree_to_rules(tree, path=None):  # 把决策树导出为人类可读规则
    """返回 ["若 f0<=1.2 且 f1>3 则 类别A", ...]，用于界面解释模型。"""
    path = path or []  # 当前路径条件
    if tree.get("leaf"):  # 叶子
        cond = " AND ".join(path) if path else "TRUE"  # 条件拼接
        return ["IF %s THEN class=%s" % (cond, tree.get("label"))]  # 生成规则
    rules = []  # 规则收集
    rules += tree_to_rules(tree["left"], path + ["%s<=%s" % (tree["feature"], tree["threshold"])])  # 左分支
    rules += tree_to_rules(tree["right"], path + ["%s>%s" % (tree["feature"], tree["threshold"])])  # 右分支
    return rules  # 返回规则列表


# ---------------------------------------------------------------------------
# 五、K 近邻与朴素贝叶斯
# ---------------------------------------------------------------------------


def euclidean(a, b):  # 欧氏距离
    """返回两个向量的 L2 距离。"""
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))  # 平方和开方


def knn_predict(x_rows, y, target, k=3, weighted=True):  # KNN 分类
    """返回 (预测类别, 邻居列表)，邻居列表含距离与标签，便于前端解释。"""
    dists = []  # 距离列表
    for i, row in enumerate(x_rows):  # 遍历训练样本
        dists.append((euclidean(row, target), i, y[i]))  # (距离, 下标, 标签)
    dists.sort(key=lambda t: t[0])  # 按距离升序
    neighbors = dists[:max(1, k)]  # 取前 k 个
    votes = {}  # 加权投票表
    for dist, _, lab in neighbors:  # 遍历邻居
        weight = 1.0 / (dist + 1e-6) if weighted else 1.0  # 距离越近权重越大
        votes[lab] = votes.get(lab, 0.0) + weight  # 累加
    best = max(votes, key=votes.get) if votes else None  # 票数最高的类别
    return best, [{"distance": round(d, 4), "label": lab, "index": idx} for d, idx, lab in neighbors]  # 返回


def naive_bayes_fit(documents, labels, vocab=None, alpha=1.0):  # 多项式朴素贝叶斯
    """documents 为“词列表的列表”，返回包含先验、条件概率、词表的模型。"""
    if vocab is None:  # 未给定词表
        vocab = sorted({tok for doc in documents for tok in doc})  # 从训练集收集
    classes = sorted(set(labels))  # 所有类别
    counts = {c: {w: 0 for w in vocab} for c in classes}  # 每类每词的计数
    totals = {c: 0 for c in classes}  # 每类总词数
    priors = {c: 0 for c in classes}  # 每类文档数
    for doc, lab in zip(documents, labels):  # 遍历文档
        priors[lab] += 1  # 文档计数
        for tok in doc:  # 遍历词
            if tok in counts[lab]:  # 只统计词表内
                counts[lab][tok] += 1  # 词频
                totals[lab] += 1  # 总词数
    n_docs = float(len(documents)) if documents else 1.0  # 文档总数（防除零）
    probs = {}  # 条件概率
    for c in classes:  # 每个类别
        denom = totals[c] + alpha * len(vocab)  # 拉普拉斯平滑分母
        probs[c] = {w: (counts[c][w] + alpha) / denom for w in vocab}  # 平滑后的 P(w|c)
    return {"vocab": vocab, "classes": classes, "priors": {c: priors[c] / n_docs for c in classes},
            "probs": probs}  # 模型


def naive_bayes_predict(model, tokens):  # 朴素贝叶斯预测
    """返回 (类别, 各分类对数得分)，用对数避免下溢。"""
    scores = {}  # 各类得分
    for c in model["classes"]:  # 遍历类别
        score = math.log(model["priors"][c] + 1e-12)  # 先验对数
        for tok in tokens:  # 遍历词
            p = model["probs"][c].get(tok)  # 查条件概率
            if p:  # 词在词表中
                score += math.log(p)  # 累加对数概率
        scores[c] = score  # 记录
    best = max(scores, key=scores.get) if scores else None  # 取最高分
    return best, scores  # 返回


# ---------------------------------------------------------------------------
# 六、K-Means 聚类
# ---------------------------------------------------------------------------


def _dist2(a, b):  # 平方欧氏距离（聚类内部用，省一次开方）
    """返回 Σ(a-b)²。"""
    return sum((x - y) ** 2 for x, y in zip(a, b))  # 平方和


def kmeans_fit(x_rows, k=3, iterations=60, seed=42):  # K-Means（K-Means++ 初始化）
    """返回 {"centroids","labels","inertia","history"}，history 用于前端展示收敛过程。"""
    if not x_rows:  # 无数据
        return {"centroids": [], "labels": [], "inertia": 0.0, "history": []}  # 空结果
    rnd = random.Random(seed)  # 固定种子
    k = max(1, min(k, len(x_rows)))  # k 不能超过样本数
    centroids = [list(x_rows[rnd.randrange(len(x_rows))])]  # 第一个质心随机选
    for _ in range(1, k):  # 依次选剩余质心
        d2 = [min(_dist2(row, c) for c in centroids) for row in x_rows]  # 每个样本到最近质心的平方距离
        total = sum(d2)  # 总距离
        if total <= 0:  # 所有点重合
            centroids.append(list(x_rows[rnd.randrange(len(x_rows))]))  # 随机补一个
            continue  # 继续
        r = rnd.random() * total  # 轮盘赌随机数
        acc = 0.0  # 累计
        for row, w in zip(x_rows, d2):  # 遍历
            acc += w  # 累加
            if acc >= r:  # 命中
                centroids.append(list(row))  # 选为该质心
                break  # 结束
        else:  # 浮点误差导致没选中
            centroids.append(list(x_rows[-1]))  # 用最后一个兜底
    history = []  # 每轮惯性记录
    labels = [0] * len(x_rows)  # 标签数组
    for _ in range(iterations):  # 迭代
        new_labels = []  # 本轮标签
        for row in x_rows:  # 遍历样本
            dists = [_dist2(row, c) for c in centroids]  # 到各质心距离
            new_labels.append(min(range(k), key=lambda j: dists[j]))  # 取最近质心的下标
        inertia = sum(_dist2(x_rows[i], centroids[new_labels[i]]) for i in range(len(x_rows)))  # 本轮惯性
        history.append(round(inertia, 6))  # 记录
        if new_labels == labels:  # 标签不再变化
            labels = new_labels  # 更新
            break  # 提前收敛
        labels = new_labels  # 更新标签
        for j in range(k):  # 重新计算质心
            members = [x_rows[i] for i in range(len(x_rows)) if labels[i] == j]  # 属于第 j 类的样本
            if members:  # 非空
                centroids[j] = [mean([m[d] for m in members]) for d in range(len(members[0]))]  # 坐标均值
            else:  # 空簇
                centroids[j] = list(x_rows[random.randrange(len(x_rows))])  # 重新随机初始化，避免空簇
    inertia = sum(_dist2(x_rows[i], centroids[labels[i]]) for i in range(len(x_rows)))  # 最终惯性
    return {"centroids": centroids, "labels": labels, "inertia": inertia, "history": history}  # 返回


def silhouette_score(x_rows, labels):  # 轮廓系数
    """评估聚类质量，范围 [-1,1]，越大越好。"""
    n = len(x_rows)  # 样本数
    if n < 3:  # 太少无法评估
        return 0.0  # 返回 0
    clusters = {}  # 按标签分组
    for i, lab in enumerate(labels):  # 遍历
        clusters.setdefault(lab, []).append(i)  # 分组
    if len(clusters) < 2:  # 只有一簇
        return 0.0  # 返回 0
    scores = []  # 每个样本的轮廓值
    for i in range(n):  # 遍历样本
        own = clusters[labels[i]]  # 同簇成员
        if len(own) <= 1:  # 孤立点
            scores.append(0.0)  # 记 0
            continue  # 继续
        a = mean([euclidean(x_rows[i], x_rows[j]) for j in own if j != i])  # 簇内平均距离
        b = min(mean([euclidean(x_rows[i], x_rows[j]) for j in members]) for lab, members in clusters.items() if
                lab != labels[i])  # 最近异簇平均距离
        scores.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)  # 轮廓值
    return mean(scores)  # 平均


# ---------------------------------------------------------------------------
# 七、PCA（主成分分析）与 LDA（线性判别分析）
# ---------------------------------------------------------------------------


def jacobi_eigen(matrix, iterations=80):  # 对称矩阵特征分解（Jacobi 旋转法）
    """返回 (特征值列表, 特征向量列表)，按特征值降序。"""
    n = len(matrix)  # 维度
    a = [list(row) for row in matrix]  # 深拷贝，避免修改入参
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]  # 单位矩阵，累计旋转
    for _ in range(iterations):  # 迭代旋转
        off = 0.0  # 非对角元素平方和
        for i in range(n):  # 遍历上三角
            for j in range(i + 1, n):  # 遍历
                off += a[i][j] ** 2  # 累加
        if off < 1e-12:  # 已近似对角
            break  # 结束
        for p in range(n):  # 遍历列 p
            for q in range(p + 1, n):  # 遍历列 q
                if abs(a[p][q]) < 1e-15:  # 该元素已足够小
                    continue  # 跳过
                theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])  # 旋转角公式中的 cot(2θ)
                t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1.0))  # 数值稳定的 tan
                c = 1.0 / math.sqrt(t * t + 1.0)  # cos
                s = t * c  # sin
                for k in range(n):  # 更新行 p、q
                    akp = a[k][p]  # 暂存
                    akq = a[k][q]  # 暂存
                    a[k][p] = c * akp - s * akq  # 旋转
                    a[k][q] = s * akp + c * akq  # 旋转
                for k in range(n):  # 更新列（保持对称）
                    apk = a[p][k]  # 暂存
                    aqk = a[q][k]  # 暂存
                    a[p][k] = c * apk - s * aqk  # 旋转
                    a[q][k] = s * apk + c * aqk  # 旋转
                for k in range(n):  # 更新特征向量矩阵
                    vkp = v[k][p]  # 暂存
                    vkq = v[k][q]  # 暂存
                    v[k][p] = c * vkp - s * vkq  # 旋转
                    v[k][q] = s * vkp + c * vkq  # 旋转
    eigvals = [a[i][i] for i in range(n)]  # 对角即特征值
    eigvecs = [[v[i][j] for i in range(n)] for j in range(n)]  # 第 j 列是第 j 个特征向量
    order = sorted(range(n), key=lambda j: eigvals[j], reverse=True)  # 按特征值降序
    return [eigvals[j] for j in order], [eigvecs[j] for j in order]  # 返回排序后的结果


def pca_fit(x_rows, n_components=2):  # 主成分分析
    """返回 {"mean","components","explained_ratio","projected"}，用于降维与可视化。"""
    if not x_rows:  # 无数据
        return {"mean": [], "components": [], "explained_ratio": [], "projected": []}  # 空结果
    d = len(x_rows[0])  # 原始维度
    m = [mean([row[j] for row in x_rows]) for j in range(d)]  # 均值向量
    centered = [[row[j] - m[j] for j in range(d)] for row in x_rows]  # 中心化
    cov = [[0.0] * d for _ in range(d)]  # 协方差矩阵
    for i in range(d):  # 遍历维度
        for j in range(i, d):  # 上三角
            c = sum(centered[r][i] * centered[r][j] for r in range(len(x_rows))) / max(1, len(x_rows) - 1)  # 协方差
            cov[i][j] = c  # 对称写入
            cov[j][i] = c  # 对称写入
    vals, vecs = jacobi_eigen(cov)  # 特征分解
    k = max(1, min(n_components, d))  # 取前 k 个主成分
    comps = [vecs[j] for j in range(k)]  # 主成分方向
    total = sum(max(0.0, val) for val in vals)  # 特征值总和
    ratios = [(max(0.0, vals[j]) / total if total > 0 else 0.0) for j in range(k)]  # 解释方差比例
    projected = [[dot(row, comps[t]) for t in range(k)] for row in centered]  # 投影到低维
    return {"mean": m, "components": comps, "explained_ratio": ratios, "projected": projected}  # 返回


def lda_fit(x_rows, y):  # 线性判别分析（二分类）
    """返回 {"w","mean0","mean1"}；w 为 Fisher 最优投影方向。"""
    classes = sorted(set(y))  # 所有类别
    if len(classes) != 2 or not x_rows:  # 只支持二分类
        return {"w": [], "mean0": [], "mean1": []}  # 返回空模型
    d = len(x_rows[0])  # 维度
    m0 = [mean([row[j] for row, lab in zip(x_rows, y) if lab == classes[0]]) for j in range(d)]  # 类 0 均值
    m1 = [mean([row[j] for row, lab in zip(x_rows, y) if lab == classes[1]]) for j in range(d)]  # 类 1 均值
    sw = [[0.0] * d for _ in range(d)]  # 类内散度矩阵
    for row, lab in zip(x_rows, y):  # 遍历样本
        diff = sub_vec(row, m0 if lab == classes[0] else m1)  # 与类均值之差
        for i in range(d):  # 累加外积
            for j in range(d):  # 累加外积
                sw[i][j] += diff[i] * diff[j]  # S_w += diff·diff^T
    for i in range(d):  # 加一点正则，避免奇异
        sw[i][i] += 1e-6  # 岭正则
    w = solve_linear_system(sw, sub_vec(m1, m0))  # 解 S_w w = m1 - m0
    if w is None:  # 奇异兜底
        w = sub_vec(m1, m0)  # 直接用均值差
    return {"w": w, "mean0": m0, "mean1": m1, "classes": classes}  # 返回


def lda_project(model, x):  # 投影到一维
    """返回标量投影值。"""
    return dot(model["w"], x)  # 点积


# ---------------------------------------------------------------------------
# 八、AdaBoost（决策树桩）与线性 SVM
# ---------------------------------------------------------------------------


def _stump_fit(x_rows, y, weights):  # 训练一个最优决策树桩
    """在加权样本上搜索最佳 (特征, 阈值, 方向)，返回树桩字典。"""
    n = len(x_rows)  # 样本数
    d = len(x_rows[0])  # 特征数
    best = None  # 最佳树桩
    for f in range(d):  # 遍历特征
        values = sorted(set(row[f] for row in x_rows))  # 候选阈值
        thresholds = [(values[i] + values[i + 1]) / 2.0 for i in range(len(values) - 1)]  # 相邻值中点
        if not thresholds:  # 只有一个取值
            thresholds = [values[0]]  # 退化处理
        for th in thresholds:  # 遍历阈值
            for direction in (1, -1):  # 两个方向
                err = 0.0  # 加权错误率
                for i in range(n):  # 遍历样本
                    pred = 1 if direction * (x_rows[i][f] - th) > 0 else -1  # 树桩预测
                    if pred != y[i]:  # 预测错误
                        err += weights[i]  # 累加权重
                if best is None or err < best["error"]:  # 更优
                    best = {"feature": f, "threshold": th, "direction": direction, "error": err}  # 记录
    return best  # 返回树桩


def adaboost_fit(x_rows, y, rounds=25):  # AdaBoost 训练
    """y 必须是 +1/-1；返回 {"stumps","alphas","errors"}。"""
    n = len(x_rows)  # 样本数
    weights = [1.0 / n] * n  # 初始均匀权重
    stumps = []  # 树桩列表
    alphas = []  # 树桩权重
    errors = []  # 每轮错误率
    for _ in range(rounds):  # 迭代轮数
        stump = _stump_fit(x_rows, y, weights)  # 训练树桩
        if stump is None:  # 无法训练
            break  # 结束
        err = min(max(stump["error"], 1e-10), 1 - 1e-10)  # 避免 log(0)
        alpha = 0.5 * math.log((1 - err) / err)  # AdaBoost 权重公式
        for i in range(n):  # 更新样本权重
            pred = 1 if stump["direction"] * (x_rows[i][stump["feature"]] - stump["threshold"]) > 0 else -1  # 当前预测
            weights[i] *= math.exp(-alpha * y[i] * pred)  # 错分样本权重变大
        total = sum(weights)  # 归一化因子
        weights = [w / total for w in weights]  # 归一化
        stumps.append(stump)  # 保存树桩
        alphas.append(alpha)  # 保存权重
        errors.append(err)  # 保存错误率
        if err == 0:  # 完美分类
            break  # 提前结束
    return {"stumps": stumps, "alphas": alphas, "errors": errors}  # 返回模型


def adaboost_predict(model, x):  # AdaBoost 预测
    """返回 (类别, 置信度)，类别为 +1/-1。"""
    score = 0.0  # 加权投票
    for stump, alpha in zip(model["stumps"], model["alphas"]):  # 遍历弱分类器
        pred = 1 if stump["direction"] * (x[stump["feature"]] - stump["threshold"]) > 0 else -1  # 弱预测
        score += alpha * pred  # 加权累加
    return (1 if score >= 0 else -1), abs(score)  # 返回类别与置信度


def svm_fit(x_rows, y, lr=0.02, epochs=300, l2=0.01, seed=7):  # 线性 SVM（Pegasos 随机梯度）
    """y 必须是 +1/-1；返回 {"w","b"}。"""
    n = len(x_rows)  # 样本数
    if n == 0:  # 无数据
        return {"w": [], "b": 0.0}  # 空模型
    d = len(x_rows[0])  # 维度
    w = [0.0] * d  # 权重
    b = 0.0  # 偏置
    rnd = random.Random(seed)  # 固定随机
    steps = epochs * n  # 总步数
    for t in range(1, steps + 1):  # 迭代
        i = rnd.randrange(n)  # 随机取一个样本
        eta = lr / (1.0 + lr * l2 * t)  # 学习率衰减
        margin = y[i] * (dot(w, x_rows[i]) + b)  # 函数间隔
        if margin < 1:  # 间隔不足（可能误分类）
            w = [w[j] * (1 - eta * l2) + eta * y[i] * x_rows[i][j] for j in range(d)]  # 梯度下降 + 正则
            b += eta * y[i]  # 更新偏置
        else:  # 间隔足够
            w = [w[j] * (1 - eta * l2) for j in range(d)]  # 只做正则衰减
    return {"w": w, "b": b}  # 返回模型


def svm_predict(model, x):  # SVM 预测
    """返回 (类别, 决策函数值)。"""
    score = dot(model["w"], x) + model["b"]  # 决策函数
    return (1 if score >= 0 else -1), score  # 返回


# ---------------------------------------------------------------------------
# 九、EM 算法与高斯混合模型（GMM）
# ---------------------------------------------------------------------------


def _gauss_pdf(x, mu, var):  # 对角高斯概率密度
    """返回多维对角高斯的概率密度（var 为方差列表）。"""
    d = len(x)  # 维度
    coef = 1.0  # 归一化系数
    expo = 0.0  # 指数项
    for j in range(d):  # 逐维计算
        v = max(var[j], 1e-6)  # 方差下限，防止除零
        coef *= 1.0 / math.sqrt(2 * math.pi * v)  # 连乘 1/sqrt(2πσ²)
        expo += (x[j] - mu[j]) ** 2 / v  # 马氏距离平方
    return coef * math.exp(-0.5 * expo)  # 返回密度


def gmm_fit(x_rows, k=2, iterations=40, seed=11):  # EM 训练 GMM
    """返回 {"weights","means","vars","loglik","history"}，history 用于展示收敛曲线。"""
    n = len(x_rows)  # 样本数
    if n == 0:  # 无数据
        return {"weights": [], "means": [], "vars": [], "loglik": 0.0, "history": []}  # 空模型
    d = len(x_rows[0])  # 维度
    rnd = random.Random(seed)  # 固定随机
    means = [list(x_rows[rnd.randrange(n)]) for _ in range(k)]  # 初始均值：随机样本
    variances = [[variance([row[j] for row in x_rows]) + 1e-3 for j in range(d)] for _ in range(k)]  # 初始方差：全局方差
    weights = [1.0 / k] * k  # 初始混合权重
    history = []  # 对数似然历史
    resp = [[0.0] * k for _ in range(n)]  # 责任度矩阵
    for _ in range(iterations):  # EM 迭代
        loglik = 0.0  # 本轮对数似然
        for i in range(n):  # E 步：计算责任度
            probs = [weights[c] * _gauss_pdf(x_rows[i], means[c], variances[c]) + 1e-300 for c in range(k)]  # 加权密度
            s = sum(probs)  # 归一化因子
            for c in range(k):  # 写入责任度
                resp[i][c] = probs[c] / s  # 后验概率
            loglik += math.log(s)  # 累加对数似然
        history.append(round(loglik, 4))  # 记录
        for c in range(k):  # M 步：更新参数
            nk = sum(resp[i][c] for i in range(n)) + 1e-10  # 该分量的有效样本数
            weights[c] = nk / n  # 新权重
            means[c] = [sum(resp[i][c] * x_rows[i][j] for i in range(n)) / nk for j in range(d)]  # 新均值
            variances[c] = [max(1e-5, sum(resp[i][c] * (x_rows[i][j] - means[c][j]) ** 2 for i in range(n)) / nk) for j
                            in range(d)]  # 新方差
        if len(history) >= 2 and abs(history[-1] - history[-2]) < 1e-4:  # 收敛判断
            break  # 提前结束
    return {"weights": weights, "means": means, "vars": variances, "loglik": history[-1] if history else 0.0,
            "history": history}  # 返回


def gmm_predict_proba(model, x):  # GMM 后验概率
    """返回样本属于每个分量的概率列表。"""
    probs = [model["weights"][c] * _gauss_pdf(x, model["means"][c], model["vars"][c]) + 1e-300 for c in
             range(len(model["weights"]))]  # 加权密度
    s = sum(probs)  # 归一化
    return [p / s for p in probs]  # 返回


# ---------------------------------------------------------------------------
# 十、前馈神经网络（BP 反向传播）
# ---------------------------------------------------------------------------


def softmax(zs):  # Softmax
    """把 logits 转成概率分布；先减最大值防溢出。"""
    if not zs:  # 空输入
        return []  # 返回空
    m = max(zs)  # 最大值
    exps = [math.exp(z - m) for z in zs]  # 平移后取指数
    s = sum(exps)  # 归一化因子
    return [e / s for e in exps]  # 返回概率


def relu(z):  # ReLU 激活
    """返回 max(0, z)。"""
    return z if z > 0 else 0.0  # 单值版本


def tanh(z):  # tanh 激活（-1~1，零中心，适合小网络）
    """用 math.tanh 实现，注意 Python 的 math.tanh 已内置。"""
    return math.tanh(z)  # 直接调用标准库


def mlp_fit(x_rows, y, hidden=8, epochs=260, lr=0.08, l2=0.0005, seed=3):  # 单隐层 MLP 训练
    """返回 {"W1","b1","W2","b2","classes","loss_history"}，使用交叉熵 + 反向传播。"""
    n = len(x_rows)  # 样本数
    if n == 0:  # 无数据
        return {"W1": [], "b1": [], "W2": [], "b2": [], "classes": [], "loss_history": []}  # 空模型
    d = len(x_rows[0])  # 输入维度
    classes = sorted(set(y))  # 类别集合
    index = {c: i for i, c in enumerate(classes)}  # 类别 -> 下标
    k = len(classes)  # 输出维度
    hidden = max(1, int(hidden))  # 隐层宽度
    rnd = random.Random(seed)  # 固定随机
    W1 = [[rnd.uniform(-0.5, 0.5) for _ in range(hidden)] for _ in range(d)]  # 输入->隐层权重
    b1 = [0.0] * hidden  # 隐层偏置
    W2 = [[rnd.uniform(-0.5, 0.5) for _ in range(k)] for _ in range(hidden)]  # 隐层->输出权重
    b2 = [0.0] * k  # 输出偏置
    loss_history = []  # 损失曲线
    order = list(range(n))  # 样本顺序
    for epoch in range(epochs):  # 训练轮数
        rnd.shuffle(order)  # 每轮打乱，近似随机梯度下降
        total_loss = 0.0  # 本轮总损失
        for idx in order:  # 遍历样本
            x = x_rows[idx]  # 输入
            target = index[y[idx]]  # 目标类别下标
            h = [tanh(sum(x[i] * W1[i][j] for i in range(d)) + b1[j]) for j in range(hidden)]  # 隐层激活（W1 按“输入维度×隐层”组织）
            logits = [sum(h[j] * W2[j][c] for j in range(hidden)) + b2[c] for c in range(k)]  # 输出 logits
            p = softmax(logits)  # 概率
            total_loss += -math.log(max(p[target], 1e-12))  # 交叉熵
            delta2 = [p[c] - (1.0 if c == target else 0.0) for c in range(k)]  # 输出层梯度
            delta1 = []  # 隐层梯度
            for j in range(hidden):  # 遍历隐层单元
                back = sum(W2[j][c] * delta2[c] for c in range(k))  # 误差回传
                delta1.append((1 - h[j] * h[j]) * back)  # tanh 导数
            for j in range(hidden):  # 更新 W2
                for c in range(k):  # 遍历输出
                    W2[j][c] -= lr * (h[j] * delta2[c] + l2 * W2[j][c])  # 梯度下降 + L2
            for c in range(k):  # 更新输出偏置
                b2[c] -= lr * delta2[c]  # 梯度
            for i in range(d):  # 更新 W1 / b1
                for j in range(hidden):  # 遍历隐层
                    W1[i][j] -= lr * (x[i] * delta1[j] + l2 * W1[i][j])  # 梯度下降 + L2
            for j in range(hidden):  # 更新隐层偏置
                b1[j] -= lr * delta1[j]  # 梯度
        loss_history.append(round(total_loss / n, 6))  # 记录平均损失
        if epoch > 5 and abs(loss_history[-1] - loss_history[-2]) < 1e-6:  # 收敛
            break  # 提前结束
    return {"W1": W1, "b1": b1, "W2": W2, "b2": b2, "classes": classes, "loss_history": loss_history}  # 返回模型


def mlp_predict_proba(model, x):  # MLP 概率输出
    """返回各类别概率列表。"""
    hidden = len(model["b1"])  # 隐层宽度
    h = [tanh(dot([model["W1"][i][j] for i in range(len(x))], x) + model["b1"][j]) for j in range(hidden)]  # 前向：隐层
    logits = [sum(h[j] * model["W2"][j][c] for j in range(hidden)) + model["b2"][c] for c in
              range(len(model["b2"]))]  # 前向：输出
    return softmax(logits)  # 返回概率


def mlp_predict(model, x):  # MLP 预测类别
    """返回 (类别, 概率列表)。"""
    probs = mlp_predict_proba(model, x)  # 概率
    idx = max(range(len(probs)), key=lambda i: probs[i]) if probs else 0  # 最大概率下标
    return (model["classes"][idx] if model["classes"] else None), probs  # 返回


# ---------------------------------------------------------------------------
# 十一、卷积 / 池化 / 残差 / 自注意力（深度学习结构演示）
# ---------------------------------------------------------------------------


def conv2d(image, kernel, stride=1):  # 二维卷积（单通道）
    """返回卷积特征图；image/kernel 为二维列表，采用 valid padding。"""
    h = len(image)  # 图像高
    w = len(image[0]) if image else 0  # 图像宽
    kh = len(kernel)  # 卷积核高
    kw = len(kernel[0]) if kernel else 0  # 卷积核宽
    if h < kh or w < kw:  # 尺寸不足
        return []  # 返回空
    oh = (h - kh) // stride + 1  # 输出高
    ow = (w - kw) // stride + 1  # 输出宽
    out = [[0.0] * ow for _ in range(oh)]  # 输出初始化
    for i in range(oh):  # 遍历输出行
        for j in range(ow):  # 遍历输出列
            acc = 0.0  # 累加器
            for ki in range(kh):  # 遍历卷积核行
                for kj in range(kw):  # 遍历卷积核列
                    acc += image[i * stride + ki][j * stride + kj] * kernel[ki][kj]  # 乘加
            out[i][j] = acc  # 写入
    return out  # 返回特征图


def max_pool2d(feature_map, size=2, stride=2):  # 最大池化
    """返回下采样后的特征图。"""
    h = len(feature_map)  # 高
    w = len(feature_map[0]) if feature_map else 0  # 宽
    oh = (h - size) // stride + 1 if h >= size else 0  # 输出高
    ow = (w - size) // stride + 1 if w >= size else 0  # 输出宽
    out = []  # 输出
    for i in range(oh):  # 遍历输出行
        row = []  # 当前行
        for j in range(ow):  # 遍历输出列
            block = [feature_map[i * stride + a][j * stride + b] for a in range(size) for b in range(size)]  # 池化窗口
            row.append(max(block))  # 取最大值
        out.append(row)  # 加入输出
    return out  # 返回


def residual_forward(x, weight, bias):  # 残差连接演示
    """返回 ReLU(Wx + b) + x，展示 ResNet 的核心思想（缓解梯度消失）。"""
    transformed = [relu(w * v + bias) for w, v in zip(weight, x)]  # 主分支变换
    return [t + v for t, v in zip(transformed, x)]  # 加上短路连接


def attention(q, k, v):  # 缩放点积自注意力
    """q/k/v 为向量列表；返回每个位置的加权输出与注意力权重矩阵。"""
    if not q or not k:  # 空输入
        return [], []  # 返回空
    d = len(q[0])  # 维度
    scale = math.sqrt(d) if d else 1.0  # 缩放因子
    weights = []  # 权重矩阵
    outputs = []  # 输出向量
    for qi in q:  # 遍历查询
        scores = [dot(qi, kj) / scale for kj in k]  # 相似度
        probs = softmax(scores)  # 归一化
        weights.append([round(p, 6) for p in probs])  # 记录
        out = [0.0] * (len(v[0]) if v else 0)  # 输出初始化
        for p, vj in zip(probs, v):  # 加权求和
            for t in range(len(out)):  # 遍历维度
                out[t] += p * vj[t]  # 累加
        outputs.append(out)  # 记录
    return outputs, weights  # 返回


def positional_encoding(length, dim):  # 正弦位置编码
    """返回 length×dim 的位置编码矩阵（Transformer 用）。"""
    table = []  # 结果
    for pos in range(length):  # 每个位置
        row = []  # 当前行
        for i in range(dim):  # 每个维度
            angle = pos / (10000 ** (2 * (i // 2) / float(max(1, dim))))  # 频率
            row.append(math.sin(angle) if i % 2 == 0 else math.cos(angle))  # 偶数 sin，奇数 cos
        table.append(row)  # 加入
    return table  # 返回
