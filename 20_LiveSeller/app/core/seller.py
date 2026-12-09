# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码：本文件包含大量中文注释与中文字符集处理。
"""
seller.py —— 直播脚本生成器共享的文本特征器与多项式朴素贝叶斯。

为什么需要这个文件：
1. 训练脚本（ml/train_seller.py）与运行时（app/domain.py）必须使用完全相同的分词、
   词表与 IDF 计算方式；只要有一处分词规则不同，模型在运行时的输入分布就会偏移，
   准确率会无声地下降。把特征器放进 app/core 后，两边 import 同一个类，从结构上
   杜绝“训练与推理不一致”的经典错误。
2. 多项式朴素贝叶斯（Multinomial Naive Bayes）在平台算法库中缺失；本文件提供
   训练、导出、从权重恢复三种能力，训练脚本用它训练，运行时用它推理。
3. 所有类都提供 to_dict()/from_dict()，权重可以存成纯 JSON，便于放入单文件 EXE。

特征设计：
- 复用 app/core/nlp.py 的 tokenize（英文按词、中文按单字 + 二元组），无需 jieba；
- 词表按文档频率降序截断，控制模型体积；
- SVM 使用 TF-IDF（L2 归一化）向量，NB 使用原始词频向量（多项分布假设）；
- IDF 采用平滑公式 ln((1+N)/(1+df)) + 1，避免除零并抑制高频词的权重。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销并避免循环引用。

from collections import Counter  # ↑ 统计文档频率与词频。

import numpy as np  # ↑ 向量化计算，训练与推理都依赖。

from . import nlp  # ↑ 平台已验证的中英文分词器（字符级 + 英文单词）。


class Featurizer:
    """把评论文本转换为稀疏计数向量或 TF-IDF 向量。

    使用步骤：
    - 训练阶段：featurizer.fit(全部文档) 得到词表与 IDF，再 transform_counts / transform；
    - 运行阶段：Featurizer.from_dict(模型文件里的 featurizer 字段)，对单条评论调用同一方法；
    - 因为词表与 IDF 都来自训练集，运行时不会重新拟合，保证线上输入与训练输入同分布。
    """

    def __init__(self, vocab: list[str] | None = None, idf: list[float] | None = None,
                 min_df: int = 1, max_features: int = 800):
        # ↓ 词表：下标即特征下标，顺序在训练时固定。
        self.vocab: list[str] = list(vocab or [])
        # ↓ IDF 权重：长度与词表一致；None 表示尚未训练。
        self.idf: np.ndarray | None = np.asarray(idf, dtype=np.float64) if idf is not None else None
        # ↓ 词到下标的映射，查询速度 O(1)；由 vocab 派生，避免重复序列化。
        self.index: dict[str, int] = {token: i for i, token in enumerate(self.vocab)}
        # ↓ 最小文档频率：只出现一次的词在短评论里噪声很大。
        self.min_df = max(1, int(min_df))
        # ↓ 最大词表规模：控制 JSON 体积与推理耗时。
        self.max_features = max(20, int(max_features))

    # ------------------------------ 训练 ------------------------------

    def fit(self, docs: list[str]) -> "Featurizer":
        """统计词表与 IDF。

        为什么用文档频率排序：评论里“这个”“发货”等词出现极多，但区分度低；
        按 df 降序并截断到 max_features 能保留覆盖面最广的词，同时把维度控制住。
        注意：这里不做 IDF 加权排序，因为高频词同样需要被保留，否则短评论会变成全零向量。
        """
        # ↓ 统计每个词出现在多少篇文档里（不是总词频）。
        df: Counter = Counter()
        # ↓ 逐篇文档。
        for doc in docs:
            # ↓ set 去重：同一篇里出现十次也只算一个文档频率。
            for token in set(nlp.tokenize(doc)):
                # ↓ 累加文档频率。
                df[token] += 1
        # ↓ 过滤低于 min_df 的词，再按 (文档频率降序, 词本身升序) 排序，保证结果可复现。
        items = [(token, count) for token, count in df.items() if count >= self.min_df]
        # ↓ 排序：频率高的在前；频率相同按字母/编码顺序，避免训练两次得到不同词表。
        items.sort(key=lambda pair: (-pair[1], pair[0]))
        # ↓ 截断到最大特征数。
        items = items[: self.max_features]
        # ↓ 生成词表与索引。
        self.vocab = [token for token, _ in items]
        # ↓ 重建索引。
        self.index = {token: i for i, token in enumerate(self.vocab)}
        # ↓ 文档总数。
        n_docs = max(1, len(docs))
        # ↓ IDF 数组，默认 1（平滑后的最小值）。
        idf = np.ones(len(self.vocab), dtype=np.float64)
        # ↓ 逐词计算平滑 IDF。
        for token, idx in self.index.items():
            # ↓ 公式：ln((1+N)/(1+df)) + 1；加 1 保证出现于所有文档的词权重仍为正。
            idf[idx] = float(np.log((1.0 + n_docs) / (1.0 + df[token])) + 1.0)
        # ↓ 保存为 NumPy 数组，便于向量化乘法。
        self.idf = idf
        # ↓ 返回自身，支持链式调用。
        return self

    # ------------------------------ 推理 ------------------------------

    def transform_counts(self, text: str) -> np.ndarray:
        """把一条文本转为原始词频向量（供多项式 NB 使用）。

        为什么 NB 不用 TF-IDF：多项式 NB 的似然假设特征服从“计数”分布，
        使用原始词频与拉普拉斯平滑才是标准做法；TF-IDF 是连续值，会破坏该假设。
        """
        # ↓ 初始化全零向量，长度等于词表。
        vector = np.zeros(len(self.vocab), dtype=np.float64)
        # ↓ 统计词频。
        counts = Counter(nlp.tokenize(text or ""))
        # ↓ 只保留词表内的词。
        for token, count in counts.items():
            # ↓ 查下标。
            idx = self.index.get(token)
            # ↓ 不在词表则跳过（训练时未见过，NB 没有对应参数）。
            if idx is None:
                continue
            # ↓ 直接累加词频。
            vector[idx] += float(count)
        # ↓ 返回。
        return vector

    def transform(self, text: str) -> np.ndarray:
        """把一条文本转为 TF-IDF 向量（L2 归一化，供线性 SVM 使用）。

        公式与 nlp.TFIDF.transform 保持一致：
        tf = 词频 / 文档词数，tfidf = tf * idf，最后除以 L2 范数。
        """
        # ↓ 先取词频向量。
        vector = self.transform_counts(text)
        # ↓ 词表中所有词的总出现次数（不是去重后的词数），用于长度归一化。
        total = float(vector.sum())
        # ↓ 空文本直接返回零向量，避免除零。
        if total <= 1e-12 or self.idf is None:
            # ↓ 返回。
            return vector
        # ↓ TF 归一化后乘 IDF。
        vector = (vector / total) * self.idf
        # ↓ L2 范数。
        norm = float(np.linalg.norm(vector))
        # ↓ 归一化：余弦相似度等价于点积，SVM 的间隔也更稳定。
        if norm > 1e-12:
            # ↓ 除以范数。
            vector = vector / norm
        # ↓ 返回。
        return vector

    def transform_many(self, texts: list[str], mode: str = "tfidf") -> np.ndarray:
        """批量转换，返回 (n_texts, n_features) 矩阵。

        参数 mode：'tfidf' 供 SVM / K-Means 使用，'counts' 供 NB 使用。
        批量接口避免在循环里反复判断模式，也让聚类代码更简洁。
        """
        # ↓ 选择单条转换函数。
        func = self.transform_counts if mode == "counts" else self.transform
        # ↓ 逐条转换后堆叠；空列表返回 (0, V) 矩阵。
        if not texts:
            # ↓ 空矩阵。
            return np.zeros((0, len(self.vocab)), dtype=np.float64)
        # ↓ np.stack 把多个一维向量堆成二维矩阵。
        return np.stack([func(text) for text in texts], axis=0)

    # ------------------------------ 序列化 ------------------------------

    def to_dict(self) -> dict:
        """导出为可 JSON 序列化的字典。"""
        # ↓ IDF 可能为 None，导出为空列表。
        return {
            "vocab": list(self.vocab),
            "idf": [round(float(value), 6) for value in (self.idf.tolist() if self.idf is not None else [])],
            "min_df": self.min_df,
            "max_features": self.max_features,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "Featurizer":
        """从模型文件恢复特征器；缺字段时使用安全默认值。"""
        # ↓ 直接构造：构造函数会重建索引。
        return cls(
            vocab=payload.get("vocab") or [],
            idf=payload.get("idf") or None,
            min_df=int(payload.get("min_df", 1)),
            max_features=int(payload.get("max_features", 800)),
        )

    def top_terms(self, vector: np.ndarray, k: int = 4) -> list[str]:
        """返回权重最高的 k 个词，用于给 K-Means 簇打标签。

        只保留长度 ≥ 2 的词：单字（如“好”“贵”）区分度太低，
        二元组（如“发货”“口感”）对主播更有行动意义。
        """
        # ↓ 防御：空向量或空词表。
        if vector.size == 0 or not self.vocab:
            # ↓ 返回空列表。
            return []
        # ↓ 按权重降序取下标。
        order = np.argsort(np.asarray(vector, dtype=np.float64))[::-1]
        # ↓ 结果容器。
        terms: list[str] = []
        # ↓ 遍历候选。
        for idx in order:
            # ↓ 转成 Python int，避免 numpy 整数参与字典查询时出现类型问题。
            token = self.vocab[int(idx)]
            # ↓ 跳过单字与重复。
            if len(token) < 2 or token in terms:
                continue
            # ↓ 收集。
            terms.append(token)
            # ↓ 达到数量即停止。
            if len(terms) >= k:
                break
        # ↓ 返回。
        return terms


def softmax_rows(scores: np.ndarray) -> np.ndarray:
    """按行做数值稳定的 softmax，把 SVM 得分或 NB 对数后验转成概率。

    为什么要减最大值：exp(800) 会溢出成 inf，减掉每行最大值后最大的指数是 exp(0)=1，
    既避免溢出，又保持概率比值不变。
    """
    # ↓ 转 float64 并保证二维。
    scores = np.atleast_2d(np.asarray(scores, dtype=np.float64))
    # ↓ 减去每行最大值。
    shifted = scores - scores.max(axis=1, keepdims=True)
    # ↓ 指数。
    exp = np.exp(shifted)
    # ↓ 归一化；防止全零导致除零。
    return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)


class NaiveBayes:
    """多项式朴素贝叶斯（Multinomial NB），用于评论情感三分类。

    原理：
    - 先验 P(c) = 类别 c 的文档数 / 总文档数；
    - 似然 P(t|c) = (类别 c 中词 t 的计数 + α) / (类别 c 的总词数 + α·|V|)；
    - 预测时取 log P(c) + Σ_t count_t · log P(t|c) 最大的类别。

    为什么用对数：几百个概率相乘会下溢成 0，取对数后变成加法，数值稳定。
    为什么加 α（拉普拉斯平滑）：训练集里没出现过的词会让概率为 0，
    一条评论里只要有一个生词就会把整个类别的概率乘成 0，平滑可以避免这种脆弱性。
    """

    def __init__(self, alpha: float = 1.0):
        # ↓ 平滑系数，1.0 即标准拉普拉斯平滑。
        self.alpha = float(alpha)
        # ↓ 类别标签列表，顺序固定。
        self.classes: list[str] = []
        # ↓ 类别对数先验。
        self.log_prior: np.ndarray | None = None
        # ↓ 类别-词对数似然矩阵，形状 (n_classes, n_features)。
        self.log_likelihood: np.ndarray | None = None
        # ↓ 特征维度，用于校验。
        self.n_features: int = 0

    def fit(self, X: np.ndarray, y: list[str]) -> "NaiveBayes":
        """用计数矩阵训练 NB。"""
        # ↓ 转成 float64 矩阵，避免整数乘法溢出。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签转数组。
        labels = np.asarray(y)
        # ↓ 类别按排序固定，保证多次训练顺序一致。
        self.classes = sorted(set(y))
        # ↓ 特征数。
        self.n_features = X.shape[1]
        # ↓ 类别数。
        n_classes = len(self.classes)
        # ↓ 先验容器。
        priors = np.zeros(n_classes, dtype=np.float64)
        # ↓ 似然分子（带平滑）。
        likelihood = np.zeros((n_classes, self.n_features), dtype=np.float64)
        # ↓ 逐类别统计。
        for ci, label in enumerate(self.classes):
            # ↓ 该类别的所有文档计数矩阵。
            subset = X[labels == label]
            # ↓ 先验：文档比例；若类别为空则给极小值避免 log(0)。
            priors[ci] = max(len(subset) / max(1, len(X)), 1e-9)
            # ↓ 该类别每个词的总计数（按列求和）。
            token_counts = subset.sum(axis=0) if len(subset) else np.zeros(self.n_features)
            # ↓ 拉普拉斯平滑后的条件概率。
            likelihood[ci] = (token_counts + self.alpha) / (token_counts.sum() + self.alpha * self.n_features)
        # ↓ 取对数保存，预测时只需加法。
        self.log_prior = np.log(priors)
        # ↓ 对数似然。
        self.log_likelihood = np.log(np.maximum(likelihood, 1e-12))
        # ↓ 返回自身。
        return self

    def predict_log_proba(self, X: np.ndarray) -> np.ndarray:
        """返回每个类别的未归一化对数后验。"""
        # ↓ 防御：必须先训练。
        if self.log_prior is None or self.log_likelihood is None:
            # ↓ 抛错比返回错误结果更容易定位问题。
            raise RuntimeError("NaiveBayes has not been fitted.")
        # ↓ 计数矩阵。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 矩阵乘法：每个样本对每个类别的 Σ count_t · log P(t|c)。
        return self.log_prior[None, :] + X @ self.log_likelihood.T

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """把对数后验转为概率。"""
        # ↓ 用稳定 softmax。
        return softmax_rows(self.predict_log_proba(X))

    def predict(self, X: np.ndarray) -> list[str]:
        """返回概率最大的类别标签。"""
        # ↓ 取最大概率下标。
        indices = np.argmax(self.predict_proba(X), axis=1)
        # ↓ 映射回标签。
        return [self.classes[int(i)] for i in indices]

    def to_dict(self) -> dict:
        """导出权重为 JSON 友好结构。"""
        # ↓ 未训练时导出空结构，调用方可通过 classes 是否为空判断。
        return {
            "alpha": self.alpha,
            "classes": list(self.classes),
            "log_prior": [round(float(v), 6) for v in (self.log_prior.tolist() if self.log_prior is not None else [])],
            "log_likelihood": [
                [round(float(v), 6) for v in row]
                for row in (self.log_likelihood.tolist() if self.log_likelihood is not None else [])
            ],
            "n_features": self.n_features,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "NaiveBayes":
        """从 JSON 权重恢复模型，运行时不需要重新训练。"""
        # ↓ 创建实例。
        model = cls(alpha=float(payload.get("alpha", 1.0)))
        # ↓ 恢复类别。
        model.classes = list(payload.get("classes") or [])
        # ↓ 恢复对数先验。
        prior = payload.get("log_prior") or []
        model.log_prior = np.asarray(prior, dtype=np.float64) if prior else None
        # ↓ 恢复对数似然。
        likelihood = payload.get("log_likelihood") or []
        model.log_likelihood = np.asarray(likelihood, dtype=np.float64) if likelihood else None
        # ↓ 特征维度。
        model.n_features = int(payload.get("n_features", 0))
        # ↓ 返回。
        return model
