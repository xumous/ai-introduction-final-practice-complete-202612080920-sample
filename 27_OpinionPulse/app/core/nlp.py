# -*- coding: utf-8 -*-
# ↑ 编码声明。
"""
nlp.py —— 纯 Python/NumPy 的自然语言处理工具箱。

覆盖课程相关知识点：
- 分词与词袋模型（Bag of Words）
- TF-IDF 与余弦相似度
- BM25 检索（RAG 的经典召回算法）
- TextRank 抽取式摘要（把句子当节点、相似度当边，做 PageRank）
- 情感分析（词典 + 否定词 + 程度副词）
- 编辑距离（模糊匹配、方言口音容错）
- 字符级 N-gram 语言模型（离线“小模型”生成文本）
- 简易命名实体识别（基于领域词表 + 最长匹配）

所有函数都不依赖联网与第三方 NLP 库，确保单文件 EXE 在离线环境可用。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import math  # ↑ 对数、平方根。
import re  # ↑ 正则切分中英文。
from collections import Counter, defaultdict  # ↑ 词频与转移计数。
from typing import Iterable, Sequence  # ↑ 类型提示。

import numpy as np  # ← 数值计算。

# ↓ 英文停用词：这些词几乎不携带主题信息，检索与关键词抽取时过滤。
STOPWORDS_EN = {
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "so", "of", "to", "in", "on", "at", "by",
    "for", "with", "about", "as", "is", "are", "was", "were", "be", "been", "being", "it", "its", "this",
    "that", "these", "those", "i", "you", "he", "she", "we", "they", "them", "his", "her", "our", "your",
    "my", "me", "us", "do", "does", "did", "have", "has", "had", "not", "no", "yes", "can", "could", "will",
    "would", "should", "may", "might", "from", "into", "over", "under", "again", "very", "too", "also",
}

# ↓ 中文停用词：演示规模下使用精简集合，避免误删专业术语。
STOPWORDS_ZH = {
    "的", "了", "和", "是", "在", "我", "有", "就", "不", "人", "都", "一", "一个", "上", "也", "很", "到",
    "说", "要", "去", "你", "会", "着", "没有", "看", "好", "自己", "这", "那", "他", "她", "它", "我们",
    "你们", "他们", "以及", "并且", "但是", "如果", "因为", "所以", "对于", "关于", "通过", "可以", "进行",
    "这个", "那个", "一些", "什么", "怎么", "为什么", "如何", "与其", "然后", "还是", "或者", "而且",
}


def split_sentences(text: str) -> list[str]:
    """把长文本切成句子：中英文标点都作为分隔符，保留标点更自然。

    知识点：正则里的字符类 [。！？!?；;\\n] 表示“任意一个分隔符”，
    加号表示连续分隔符合并处理；strip 去掉首尾空白。
    """
    # ↓ 用正则按句末标点切分；保留标点会丢失语气，所以切分后重新补回不必要，摘要只需语义。
    parts = re.split(r"(?<=[。！？!?；;\n])", text.strip())
    # ↓ 过滤空串与纯空白。
    return [p.strip() for p in parts if p and p.strip()]


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """中英文混合分词：
    - 英文按单词切分并转小写；
    - 中文按“单字 + 双字”切分，兼顾召回与实现简单（无需 jieba 依赖）。

    为什么中文用字级与二元组：单字可召回，二元组能保留部分词序信息，
    对演示项目的检索与关键词抽取已经足够。
    """
    # ↓ 转小写，统一英文大小写。
    text = (text or "").lower()
    # ↓ 提取英文单词（连续字母/数字）与中文片段。
    tokens: list[str] = []
    # ↓ 用 findall 找英文单词。
    for word in re.findall(r"[a-z][a-z0-9_\-]{1,}", text):
        # ↓ 停用词过滤。
        if remove_stopwords and word in STOPWORDS_EN:
            continue
        # ↓ 保留。
        tokens.append(word)
    # ↓ 找中文连续片段。
    for chunk in re.findall(r"[\u4e00-\u9fa5]+", text):
        # ↓ 单字。
        for ch in chunk:
            # ↓ 停用字过滤。
            if remove_stopwords and ch in STOPWORDS_ZH:
                continue
            # ↓ 保留单字。
            tokens.append(ch)
        # ↓ 二元组：保留相邻字组合，提升区分度。
        for i in range(len(chunk) - 1):
            bigram = chunk[i:i + 2]
            # ↓ 如果两个字都是停用字则跳过。
            if remove_stopwords and bigram in STOPWORDS_ZH:
                continue
            # ↓ 保留。
            tokens.append(bigram)
    # ↓ 返回。
    return tokens


class TFIDF:
    """TF-IDF 向量化器：把文档转成稀疏/稠密向量，用于检索与相似度。

    公式：
    - TF(t,d) = 词频 / 文档长度
    - IDF(t) = ln((1+N)/(1+df)) + 1（加 1 平滑，避免除零）
    - 向量做 L2 归一化，使余弦相似度等价于点积
    """

    def __init__(self, min_df: int = 1, max_features: int = 4000):
        # ↓ 词表：词 → 下标。
        self.vocab: dict[str, int] = {}
        # ↓ IDF 向量。
        self.idf: np.ndarray | None = None
        # ↓ 最小文档频率：过滤只出现一次的词，降低噪声。
        self.min_df = max(1, min_df)
        # ↓ 最大词表规模，控制内存。
        self.max_features = max_features

    def fit(self, docs: Sequence[str]) -> "TFIDF":
        """统计词表与 IDF。"""
        # ↓ 统计文档频率。
        df = Counter()
        # ↓ 逐文档。
        for doc in docs:
            # ↓ 去重后的词集合。
            for token in set(tokenize(doc)):
                # ↓ 计数。
                df[token] += 1
        # ↓ 过滤低频词，并按文档频率降序取前 max_features 个。
        items = [(t, c) for t, c in df.items() if c >= self.min_df]
        # ↓ 排序。
        items.sort(key=lambda x: (-x[1], x[0]))
        # ↓ 截断。
        items = items[: self.max_features]
        # ↓ 构建词表。
        self.vocab = {t: i for i, (t, _) in enumerate(items)}
        # ↓ 文档总数。
        n = max(1, len(docs))
        # ↓ 计算 IDF。
        idf = np.ones(len(self.vocab), dtype=np.float64)
        # ↓ 填充。
        for token, idx in self.vocab.items():
            # ↓ 平滑 IDF。
            idf[idx] = math.log((1 + n) / (1 + df[token])) + 1.0
        # ↓ 保存。
        self.idf = idf
        # ↓ 返回。
        return self

    def transform(self, docs: Sequence[str]) -> np.ndarray:
        """把文档转成 TF-IDF 矩阵 (n_docs, n_features)。"""
        # ↓ 防御。
        if self.idf is None:
            raise RuntimeError("TFIDF has not been fitted.")
        # ↓ 初始化矩阵。
        matrix = np.zeros((len(docs), len(self.vocab)), dtype=np.float64)
        # ↓ 逐文档。
        for i, doc in enumerate(docs):
            # ↓ 分词。
            tokens = tokenize(doc)
            # ↓ 空文档跳过。
            if not tokens:
                continue
            # ↓ 词频。
            counts = Counter(tokens)
            # ↓ 文档长度。
            length = len(tokens)
            # ↓ 填充 TF-IDF。
            for token, count in counts.items():
                # ↓ 只保留词表中的词。
                idx = self.vocab.get(token)
                # ↓ 不在词表则跳过。
                if idx is None:
                    continue
                # ↓ TF * IDF。
                matrix[i, idx] = (count / length) * self.idf[idx]
        # ↓ L2 归一化：每行除以模长。
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        # ↓ 防止除零。
        norms[norms < 1e-12] = 1.0
        # ↓ 返回归一化矩阵。
        return matrix / norms

    def fit_transform(self, docs: Sequence[str]) -> np.ndarray:
        """训练并转换。"""
        # ↓ 训练。
        self.fit(docs)
        # ↓ 转换。
        return self.transform(docs)

    def similarity(self, query: str, docs: Sequence[str]) -> np.ndarray:
        """计算查询与每篇文档的余弦相似度。"""
        # ↓ 查询向量。
        q = self.transform([query])[0]
        # ↓ 文档矩阵。
        D = self.transform(docs)
        # ↓ 点积即余弦（都已归一化）。
        return D @ q


class BM25:
    """BM25 检索：TF-IDF 的改进版，考虑文档长度归一与词频饱和，是 RAG 常用的召回算法。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        # ↓ 词频饱和参数。
        self.k1 = k1
        # ↓ 文档长度归一参数。
        self.b = b
        # ↓ 文档词频列表。
        self.doc_tfs: list[Counter] = []
        # ↓ 文档长度。
        self.doc_lens: list[int] = []
        # ↓ 平均长度。
        self.avg_len: float = 0.0
        # ↓ 文档频率。
        self.df: Counter = Counter()
        # ↓ 文档数。
        self.n_docs: int = 0

    def fit(self, docs: Sequence[str]) -> "BM25":
        """统计语料。"""
        # ↓ 清空。
        self.doc_tfs = []
        self.doc_lens = []
        self.df = Counter()
        # ↓ 逐文档。
        for doc in docs:
            # ↓ 分词。
            tokens = tokenize(doc)
            # ↓ 词频。
            tf = Counter(tokens)
            # ↓ 保存。
            self.doc_tfs.append(tf)
            self.doc_lens.append(len(tokens))
            # ↓ 文档频率。
            for token in set(tokens):
                self.df[token] += 1
        # ↓ 文档数。
        self.n_docs = len(docs)
        # ↓ 平均长度。
        self.avg_len = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 0.0
        # ↓ 返回。
        return self

    def scores(self, query: str) -> np.ndarray:
        """计算查询对每篇文档的 BM25 得分。"""
        # ↓ 查询词。
        q_tokens = tokenize(query)
        # ↓ 结果。
        result = np.zeros(self.n_docs, dtype=np.float64)
        # ↓ 逐文档。
        for i, tf in enumerate(self.doc_tfs):
            # ↓ 文档长度。
            dl = self.doc_lens[i] or 1
            # ↓ 得分。
            score = 0.0
            # ↓ 逐查询词。
            for token in q_tokens:
                # ↓ 词频。
                f = tf.get(token, 0)
                # ↓ 未出现则跳过。
                if f == 0:
                    continue
                # ↓ 文档频率。
                df = self.df.get(token, 0)
                # ↓ IDF。
                idf = math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
                # ↓ BM25 公式。
                denom = f + self.k1 * (1 - self.b + self.b * dl / max(self.avg_len, 1e-9))
                # ↓ 累加。
                score += idf * (f * (self.k1 + 1)) / max(denom, 1e-9)
            # ↓ 保存。
            result[i] = score
        # ↓ 返回。
        return result

    def top_k(self, query: str, k: int = 3) -> list[tuple[int, float]]:
        """返回得分最高的 k 篇文档下标与分数。"""
        # ↓ 得分。
        s = self.scores(query)
        # ↓ 排序。
        order = np.argsort(s)[::-1][:k]
        # ↓ 组装。
        return [(int(i), float(s[i])) for i in order if s[i] > 0]


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """计算两个向量的余弦相似度。"""
    # ↓ 转数组。
    a = np.asarray(a, dtype=np.float64)
    # ↓ 转数组。
    b = np.asarray(b, dtype=np.float64)
    # ↓ 模长乘积。
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    # ↓ 防止除零。
    if denom < 1e-12:
        return 0.0
    # ↓ 点积 / 模长积。
    return float(np.dot(a, b) / denom)


def textrank_summary(text: str, top_k: int = 3) -> list[str]:
    """TextRank 抽取式摘要：把句子作为节点，句子相似度作为边，迭代计算重要性。

    为什么有效：与“词频最高”不同，TextRank 会选出与多个句子都相关的中枢句，
    摘要更连贯；这也是 PageRank 思想在 NLP 中的经典应用。
    """
    # ↓ 切句。
    sentences = split_sentences(text)
    # ↓ 句子太少直接返回。
    if len(sentences) <= top_k:
        return sentences
    # ↓ 每句的分词集合。
    token_sets = [set(tokenize(s)) for s in sentences]
    # ↓ 句子数。
    n = len(sentences)
    # ↓ 相似度矩阵。
    sim = np.zeros((n, n))
    # ↓ 两两计算。
    for i in range(n):
        # ↓ 只算上三角，利用对称性。
        for j in range(i + 1, n):
            # ↓ 交集与并集。
            inter = len(token_sets[i] & token_sets[j])
            # ↓ Jaccard 相似度（比余弦更直观）。
            union = len(token_sets[i] | token_sets[j]) or 1
            # ↓ 保存。
            sim[i, j] = sim[j, i] = inter / union
    # ↓ 行归一化，得到转移概率。
    row_sum = sim.sum(axis=1, keepdims=True)
    # ↓ 防止孤立句导致除零。
    row_sum[row_sum < 1e-12] = 1.0
    # ↓ 转移矩阵。
    trans = sim / row_sum
    # ↓ 初始分数均匀。
    score = np.full(n, 1.0 / n)
    # ↓ 阻尼系数：0.85 是 PageRank 的经典取值。
    damping = 0.85
    # ↓ 迭代 30 次。
    for _ in range(30):
        # ↓ PageRank 更新。
        score = (1 - damping) / n + damping * (trans.T @ score)
    # ↓ 取分数最高的 top_k。
    top_idx = np.argsort(score)[::-1][:top_k]
    # ↓ 按原文顺序返回，保证摘要可读。
    return [sentences[i] for i in sorted(top_idx)]


# ↓ 情感词典：正负词带权重；演示项目使用人工整理的小词典，可扩展为训练模型。
POSITIVE_WORDS = {
    "好": 1.0, "优秀": 1.2, "满意": 1.0, "喜欢": 1.0, "开心": 1.1, "快乐": 1.0, "成功": 1.0, "进步": 0.9,
    "希望": 0.8, "感谢": 0.8, "温暖": 0.9, "安全": 0.8, "稳定": 0.7, "健康": 1.0, "推荐": 0.7, "赞": 1.0,
    "good": 1.0, "great": 1.2, "excellent": 1.3, "happy": 1.0, "love": 1.1, "success": 1.0, "safe": 0.8,
    "stable": 0.7, "recommend": 0.8, "improve": 0.8, "helpful": 0.9, "positive": 0.8, "wonderful": 1.2,
}
# ↓ 负向词。
NEGATIVE_WORDS = {
    "差": -1.0, "糟糕": -1.2, "失望": -1.0, "难过": -1.1, "焦虑": -1.0, "抑郁": -1.3, "危险": -1.2,
    "失败": -1.0, "问题": -0.6, "错误": -0.8, "讨厌": -1.0, "愤怒": -1.1, "担心": -0.8, "害怕": -1.0,
    "bad": -1.0, "terrible": -1.3, "awful": -1.2, "sad": -1.0, "angry": -1.1, "fail": -1.0, "risk": -0.7,
    "danger": -1.2, "problem": -0.6, "worried": -0.8, "anxious": -1.0, "depressed": -1.3, "hate": -1.1,
}
# ↓ 否定词：出现后翻转情感极性。
NEGATIONS = {"不", "没", "没有", "无", "非", "别", "未", "not", "no", "never", "none", "cannot", "can't", "don't",
             "isn't"}
# ↓ 程度副词：放大或缩小情感强度。
INTENSIFIERS = {"非常": 1.5, "很": 1.2, "特别": 1.4, "极其": 1.6, "有点": 0.6, "稍微": 0.5, "太": 1.3,
                "very": 1.4, "extremely": 1.6, "slightly": 0.5, "really": 1.3, "so": 1.2}


def sentiment_score(text: str) -> dict:
    """词典法情感分析：返回得分、标签与命中的情感词。

    处理流程：分词 → 查情感词典 → 检查前一个词是否否定/程度副词 → 累加 → 归一化到 [-1,1]。
    """
    # ↓ 分词时保留停用词，因为否定词本身可能就是停用词。
    tokens = tokenize(text, remove_stopwords=False)
    # ↓ 总分。
    total = 0.0
    # ↓ 命中词列表，便于前端解释。
    hits = []
    # ↓ 遍历。
    for i, token in enumerate(tokens):
        # ↓ 情感权重。
        weight = 0.0
        # ↓ 正向词。
        if token in POSITIVE_WORDS:
            weight = POSITIVE_WORDS[token]
        # ↓ 负向词。
        elif token in NEGATIVE_WORDS:
            weight = NEGATIVE_WORDS[token]
        # ↓ 无情感则跳过。
        if weight == 0.0:
            continue
        # ↓ 查看前一个词。
        prev = tokens[i - 1] if i > 0 else ""
        # ↓ 程度副词放大。
        if prev in INTENSIFIERS:
            weight *= INTENSIFIERS[prev]
        # ↓ 否定词翻转。
        if prev in NEGATIONS or (i > 1 and tokens[i - 2] in NEGATIONS):
            weight *= -1.0
        # ↓ 累加。
        total += weight
        # ↓ 记录命中。
        hits.append({"word": token, "weight": round(weight, 3)})
    # ↓ 用词数归一化，避免长文本分数过大。
    normalized = max(-1.0, min(1.0, total / max(3.0, len(tokens) ** 0.5)))
    # ↓ 标签：>0.15 正面，<-0.15 负面，否则中性。
    label = "positive" if normalized > 0.15 else ("negative" if normalized < -0.15 else "neutral")
    # ↓ 返回结构化结果。
    return {"score": round(normalized, 4), "label": label, "hits": hits[:20]}


def extract_keywords(text: str, top_k: int = 8) -> list[str]:
    """关键词抽取：统计词频与词长，过滤停用词后取 TF-IDF 风格的 top-k。"""
    # ↓ 分词。
    tokens = tokenize(text)
    # ↓ 词频。
    counts = Counter(tokens)
    # ↓ 打分：词频 × (1 + 词长权重)，二元词略加权。
    scored = []
    # ↓ 遍历。
    for token, count in counts.items():
        # ↓ 单字降权，避免高频虚词占榜。
        length_bonus = 1.0 if len(token) >= 2 else 0.55
        # ↓ 得分。
        scored.append((token, count * length_bonus))
    # ↓ 排序。
    scored.sort(key=lambda x: (-x[1], x[0]))
    # ↓ 返回前 k 个词。
    return [t for t, _ in scored[:top_k]]


def levenshtein(a: str, b: str) -> int:
    """计算编辑距离：插入/删除/替换的最少操作次数。

    动态规划：dp[i][j] 表示 a 前 i 个字符与 b 前 j 个字符的距离。
    时间复杂度 O(len(a)*len(b))，演示文本很短，完全可接受。
    """
    # ↓ 空串处理。
    if not a:
        return len(b)
    # ↓ 空串处理。
    if not b:
        return len(a)
    # ↓ 初始化第一行。
    prev = list(range(len(b) + 1))
    # ↓ 逐行递推。
    for i, ca in enumerate(a, 1):
        # ↓ 当前行。
        cur = [i]
        # ↓ 逐列。
        for j, cb in enumerate(b, 1):
            # ↓ 三种操作的代价。
            insert = cur[j - 1] + 1
            # ↓ 删除。
            delete = prev[j] + 1
            # ↓ 替换。
            replace = prev[j - 1] + (ca != cb)
            # ↓ 取最小。
            cur.append(min(insert, delete, replace))
        # ↓ 滚动。
        prev = cur
    # ↓ 返回。
    return prev[-1]


def fuzzy_match(query: str, candidates: Sequence[str], threshold: float = 0.6) -> list[tuple[str, float]]:
    """模糊匹配：用 1 - 归一化编辑距离作为相似度，返回超过阈值的结果。"""
    # ↓ 结果。
    out = []
    # ↓ 逐个候选。
    for cand in candidates:
        # ↓ 最大长度。
        m = max(len(query), len(cand), 1)
        # ↓ 相似度。
        sim = 1.0 - levenshtein(query, cand) / m
        # ↓ 超过阈值。
        if sim >= threshold:
            out.append((cand, round(sim, 3)))
    # ↓ 按相似度降序。
    out.sort(key=lambda x: -x[1])
    # ↓ 返回。
    return out


def extract_entities(text: str, gazetteer: dict[str, str]) -> list[dict]:
    """基于词表的命名实体识别：最长匹配优先，返回实体、类型与位置。

    参数 gazetteer：{实体名: 类型}，例如 {"钱学森": "person", "两弹一星": "event"}。
    为什么最长优先：避免“钱学森”被识别成“钱”+“学森”之类错误。
    """
    # ↓ 按长度降序排列词表，保证最长匹配。
    names = sorted(gazetteer.keys(), key=len, reverse=True)
    # ↓ 结果。
    found = []
    # ↓ 已占用的位置，避免重叠。
    occupied = [False] * len(text)
    # ↓ 逐个词表项。
    for name in names:
        # ↓ 从位置 0 开始查找所有出现。
        start = 0
        # ↓ 循环查找。
        while True:
            # ↓ 找下一个位置。
            idx = text.find(name, start)
            # ↓ 找不到结束。
            if idx < 0:
                break
            # ↓ 检查是否与已识别实体重叠。
            if not any(occupied[idx:idx + len(name)]):
                # ↓ 记录。
                found.append({"text": name, "type": gazetteer[name], "start": idx, "end": idx + len(name)})
                # ↓ 标记占用。
                for k in range(idx, idx + len(name)):
                    occupied[k] = True
            # ↓ 继续向后找。
            start = idx + 1
    # ↓ 按出现位置排序。
    found.sort(key=lambda x: x["start"])
    # ↓ 返回。
    return found


class CharNGram:
    """字符级 N-gram 语言模型：统计前 n-1 个字符后接每个字符的频率，按概率采样生成文本。

    这是“离线小语言模型”的核心：
    - 训练：统计语料中的转移计数；
    - 生成：从种子开始，每一步在条件分布中采样；
    - 回退：若高阶 n-gram 未见，则退到低阶，避免生成中断。
    """

    def __init__(self, n: int = 3):
        # ↓ 阶数：3 表示用前 2 个字符预测下一个字符。
        self.n = max(2, int(n))
        # ↓ 各阶转移表：context -> Counter(next_char)。
        self.tables: list[dict[str, Counter]] = [defaultdict(Counter) for _ in range(self.n)]
        # ↓ 训练语料字符集，用于随机起点。
        self.charset: list[str] = []

    def train(self, text: str) -> "CharNGram":
        """统计语料。"""
        # ↓ 清空旧表，支持重复训练。
        self.tables = [defaultdict(Counter) for _ in range(self.n)]
        # ↓ 清洗：把连续空白压成一个空格。
        text = re.sub(r"\s+", " ", text or "")
        # ↓ 空语料直接返回。
        if not text:
            return self
        # ↓ 记录字符集（去重）。
        self.charset = sorted(set(text))
        # ↓ 逐位置统计 1..n-1 阶上下文。
        for i in range(1, len(text)):
            # ↓ 当前字符。
            nxt = text[i]
            # ↓ 不同阶。
            for order in range(1, self.n):
                # ↓ 上下文。
                context = text[max(0, i - order):i]
                # ↓ 只在上下文长度等于阶数时统计，避免开头污染低阶表。
                if len(context) == order:
                    # ↓ 计数。
                    self.tables[order][context][nxt] += 1
        # ↓ 返回。
        return self

    def _distribution(self, context: str) -> tuple[list[str], np.ndarray]:
        """获取给定上下文的下一个字符分布（带回退）。"""
        # ↓ 从最高阶开始尝试。
        for order in range(min(len(context), self.n - 1), 0, -1):
            # ↓ 取上下文末尾 order 个字符。
            ctx = context[-order:]
            # ↓ 查表。
            counter = self.tables[order].get(ctx)
            # ↓ 找到且有数据则使用。
            if counter:
                # ↓ 字符列表。
                chars = list(counter.keys())
                # ↓ 计数转概率。
                counts = np.array([counter[c] for c in chars], dtype=np.float64)
                # ↓ 归一化。
                return chars, counts / counts.sum()
        # ↓ 全部回退失败：使用全局字符集均匀分布。
        if not self.charset:
            return [], np.array([])
        # ↓ 均匀概率。
        return self.charset, np.full(len(self.charset), 1.0 / len(self.charset))

    def generate(self, seed: str = "", length: int = 80, temperature: float = 1.0,
                 rng: np.random.Generator | None = None) -> str:
        """生成文本。

        参数 temperature：<1 更保守（更连贯），>1 更随机（更有创意）。
        """
        # ↓ 防御：未训练。
        if not self.charset:
            return ""
        # ↓ 随机数生成器。
        rng = rng or np.random.default_rng(42)
        # ↓ 起点：没给种子则随机选字符。
        text = seed or rng.choice(self.charset)
        # ↓ 生成指定长度。
        for _ in range(max(1, int(length))):
            # ↓ 获取分布。
            chars, probs = self._distribution(text)
            # ↓ 无分布则结束。
            if not chars:
                break
            # ↓ 温度调节：对概率取 1/T 次幂再归一化。
            if temperature != 1.0:
                # ↓ 防止温度过小导致除零。
                t = max(0.1, float(temperature))
                # ↓ 调整。
                probs = np.power(probs, 1.0 / t)
                # ↓ 归一化。
                probs = probs / probs.sum()
            # ↓ 采样下一个字符。
            nxt = rng.choice(chars, p=probs)
            # ↓ 拼接。
            text += nxt
        # ↓ 返回生成结果。
        return text

    def perplexity(self, text: str) -> float:
        """计算困惑度：越小表示模型越“不意外”，是语言模型的常用指标。"""
        # ↓ 空文本返回无穷大。
        if len(text) < 2:
            return float("inf")
        # ↓ 对数概率累计。
        logp = 0.0
        # ↓ 计数。
        count = 0
        # ↓ 逐字符。
        for i in range(1, len(text)):
            # ↓ 分布。
            chars, probs = self._distribution(text[max(0, i - self.n + 1):i])
            # ↓ 当前字符概率。
            p = 0.0
            # ↓ 查找。
            if nxt := text[i]:
                # ↓ 找到则取概率。
                if nxt in chars:
                    p = float(probs[chars.index(nxt)])
            # ↓ 平滑，避免 log(0)。
            logp += math.log(max(p, 1e-8))
            # ↓ 计数。
            count += 1
        # ↓ 困惑度 = exp(-平均对数概率)。
        return float(math.exp(-logp / max(1, count)))


def chunk_text(text: str, size: int = 500, overlap: int = 80) -> list[str]:
    """把长文档切分成带重叠的片段，用于 RAG 检索。

    为什么重叠：问题答案可能跨片段边界，重叠区能保证至少一个片段包含完整语义。
    """
    # ↓ 清洗。
    text = re.sub(r"\n{3,}", "\n\n", text or "").strip()
    # ↓ 空文本。
    if not text:
        return []
    # ↓ 片段列表。
    chunks = []
    # ↓ 起点。
    start = 0
    # ↓ 循环。
    while start < len(text):
        # ↓ 结束位置。
        end = min(len(text), start + size)
        # ↓ 如果没到结尾，尽量在句号/换行处断开，避免切断句子。
        if end < len(text):
            # ↓ 找最近的句末标点。
            window = text[start:end]
            # ↓ 候选位置。
            cut = max(window.rfind("。"), window.rfind("！"), window.rfind("？"), window.rfind("\n"), window.rfind(". "))
            # ↓ 找到合理断点（不要切得太短）。
            if cut > size * 0.5:
                end = start + cut + 1
        # ↓ 取片段。
        chunks.append(text[start:end].strip())
        # ↓ 下一段起点（带重叠）。
        start = max(start + 1, end - overlap)
    # ↓ 返回非空片段。
    return [c for c in chunks if c]
