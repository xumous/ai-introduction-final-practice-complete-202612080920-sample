# -*- coding: utf-8 -*-
# ↑ 声明 UTF-8 编码：本文件包含大量中文注释与中文语料处理逻辑，必须保证跨平台读取不乱码。
"""
textlm.py —— 旅游翻译项目需要的两个“文本统计模型”：平滑 N-gram 语言模型与朴素贝叶斯场景分类器。

为什么这两个算法要单独放进 app/core：
1. 平台的 nlp.py 提供了字符级 CharNGram，但它只支持“训练 + 采样生成”，
   没有“给定上下文计算概率 / 困惑度 / 平滑插值 / JSON 持久化”，而本项目的翻译解码与模型评测需要这些能力；
2. 平台的 ml.py 没有“文本多项式朴素贝叶斯”；而“意图/场景识别”正好是朴素贝叶斯的经典应用，
   放在独立文件里可以让算法与业务代码分离，训练脚本与运行时复用同一份实现，避免“训练/推理不一致”；
3. 两个类都只依赖标准库，模型可保存为 JSON，体积小、可解释、完全离线。

知识点：
- N-gram 语言模型：用前 n-1 个 token 预测下一个 token 的概率；
- 绝对折扣 + 插值平滑：给高频 n-gram 打折，把省下的概率质量分给低阶模型，避免未登录组合概率为 0；
- 多项式朴素贝叶斯：假设特征条件独立，用“类别先验 × 各 token 似然”做分类，拉普拉斯平滑处理未登录词；
- 困惑度（perplexity）：语言模型对测试语料的“平均分支数”，越低说明模型越不惊讶，通常越好。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销，并允许 list[str] 这类新语法。

import json  # ↑ 模型序列化：把计数表写成 JSON，EXE 打包后可直接读取。
import math  # ↑ 对数运算：概率连乘容易下溢，统一在对数域相加。
import re  # ↑ 正则：英文分词、标点清洗。
import unicodedata  # ↑ Unicode 规范化：把全角字母/数字转成半角，避免同义字符被当成不同 token。

# ↓ n-gram 上下文分隔符：用不可见控制字符，确保 token 本身含空格时也不会把上下文切错。
_CONTEXT_SEP = "\u0001"
# ↓ 英文 token 正则：只保留小写字母、数字与撇号；撇号用于 I'm / don't 等缩写。
_WORD_RE = re.compile(r"[a-z0-9']+")
# ↓ 句子边界符号：训练与打分时显式加入，让模型学到“句子如何开始/结束”。
_BOS = "<s>"
# ↓ 句子结束符号。
_EOS = "</s>"
# ↓ 中文保留字符：CJK 统一表意文字、中日韩标点中的中文标点会被下面的标点正则去掉；数字保留。
_CJK_RE = re.compile(r"[\u4e00-\u9fff0-9]")


def normalize_text(text: str) -> str:
    """把任意文本规范化为“适合统计”的形式：NFKC、小写、压缩空白。

    为什么要 NFKC：全角字符（如 Ａ、１）与半角字符在视觉上相近，
    但程序会当成不同字符；NFKC 会把它们统一，减少无意义的未登录词。
    """
    # ↓ 空值防御：None 也当作空串，避免调用方到处判空。
    raw = "" if text is None else str(text)
    # ↓ NFKC 规范化：全角转半角、兼容字符统一。
    raw = unicodedata.normalize("NFKC", raw)
    # ↓ 英文模型全部小写：Where 与 where 应共享统计。
    raw = raw.lower()
    # ↓ 连续空白压成一个空格，避免 token 之间出现空串。
    raw = re.sub(r"\s+", " ", raw).strip()
    # ↓ 返回规范文本。
    return raw


def tokenize_words(text: str) -> list[str]:
    """英文按“词”切分：正则找出字母/数字/撇号序列。

    知识点：英文天然以空格分词，但标点会黏在词上（menu, → menu），
    所以用正则提取“词字符”序列，而不是简单 split()。
    """
    # ↓ 先规范化，再提取 token。
    return _WORD_RE.findall(normalize_text(text))


def tokenize_chars(text: str) -> list[str]:
    """中文按“字”切分：只保留汉字与数字，去掉标点、空格与拉丁字母。

    为什么按字而不是按词：离线环境没有中文分词词典；
    字符级模型对未登录词更稳健，也更容易解释。
    """
    # ↓ 逐个字符筛选，返回列表。
    return [ch for ch in normalize_text(text) if _CJK_RE.match(ch)]


def intent_tokens(text: str) -> list[str]:
    """场景分类器的特征：英文词 + 中文单字 + 中文双字组合。

    为什么同时用单字和双字：
    - 单字覆盖广，能处理没见过的组合；
    - 双字携带更强的搭配信息（如“洗手”“过敏”“多少”），分类更有判别力。
    英文则直接用词，避免字符级噪声。
    """
    # ↓ 规范化文本。
    norm = normalize_text(text)
    # ↓ 英文词特征。
    feats = ["w:" + token for token in _WORD_RE.findall(norm)]
    # ↓ 中文单字序列。
    chars = [ch for ch in norm if _CJK_RE.match(ch)]
    # ↓ 加入单字特征。
    feats.extend("c:" + ch for ch in chars)
    # ↓ 加入相邻双字特征（bigram），提升搭配判别力。
    feats.extend("b:" + chars[i] + chars[i + 1] for i in range(len(chars) - 1))
    # ↓ 返回特征列表（允许重复，多项式朴素贝叶斯按出现次数累计）。
    return feats


def softmax(values: list[float], temperature: float = 1.0) -> list[float]:
    """数值稳定的 softmax：把任意实数分数变成和为 1 的概率。

    知识点：先减去最大值再取指数，避免 exp(大数) 溢出；
    temperature 越大分布越平缓，越小越尖锐。
    """
    # ↓ 空输入返回空列表。
    if not values:
        return []
    # ↓ 温度下限保护：避免除以 0。
    temp = max(1e-6, float(temperature))
    # ↓ 缩放并取最大值。
    scaled = [float(v) / temp for v in values]
    # ↓ 最大值用于数值稳定。
    peak = max(scaled)
    # ↓ 指数化。
    exps = [math.exp(v - peak) for v in scaled]
    # ↓ 归一化因子。
    total = sum(exps) or 1.0
    # ↓ 返回概率。
    return [v / total for v in exps]


class NGramLM:
    """带绝对折扣插值平滑的 N-gram 语言模型（词级或字符级）。

    概率公式（以三元为例）：
        P(w|a,b) = max(c(a,b,w) - d, 0) / c(a,b)
                   + d * N1+(a,b) / c(a,b) * P(w|b)
        P(w|b)   = max(c(b,w) - d, 0) / c(b)
                   + d * N1+(b) / c(b) * P(w)
        P(w)     = (c(w) + alpha) / (N + alpha * |V|)
    其中 d 是折扣常数，N1+ 是“后面至少出现过一个不同词”的上下文数量，
    alpha 是一元模型的一元加性平滑参数。这样既保留高频组合的准确性，
    又不会让没见过的组合概率变成 0（翻译解码时非常重要）。
    """

    def __init__(self, order: int = 3, tokenizer: str = "word", discount: float = 0.75, alpha: float = 0.2):
        # ↓ 阶数：3 表示使用前 2 个 token 作为上下文；至少为 2。
        self.order = max(2, int(order))
        # ↓ 分词方式：word / char。
        self.tokenizer = tokenizer if tokenizer in ("word", "char") else "word"
        # ↓ 绝对折扣常数，通常取 0.5~0.9。
        self.discount = float(discount)
        # ↓ 一元平滑参数。
        self.alpha = float(alpha)
        # ↓ 计数表：counts[k-1] 保存“k 阶上下文 -> {下一个 token: 次数}”。
        self.counts: list[dict[str, dict[str, int]]] = [dict() for _ in range(self.order)]
        # ↓ 上下文总计数：context -> 出现次数。
        self.totals: list[dict[str, int]] = [dict() for _ in range(self.order)]
        # ↓ 上下文的不同后继数量：context -> N1+。
        self.distinct: list[dict[str, int]] = [dict() for _ in range(self.order)]
        # ↓ 词表：用于一元平滑的分母。
        self.vocab: set[str] = set()
        # ↓ 训练过的 token 总数（一元计数总和），方便自检。
        self.token_total = 0

    def _split(self, text: str) -> list[str]:
        """按配置的分词方式切分文本。"""
        # ↓ 字符级。
        if self.tokenizer == "char":
            return tokenize_chars(text)
        # ↓ 默认词级。
        return tokenize_words(text)

    def train(self, sentences: list[str]) -> "NGramLM":
        """统计语料中的所有 1..n 阶转移。

        句子两端补 <s>/</s>：让模型知道“句首更可能是什么词”，
        这在给候选译文打 fluency 分数时能让完整句子比残缺片段得分更合理。
        """
        # ↓ 重新训练前清空旧统计，保证可重复调用。
        self.counts = [dict() for _ in range(self.order)]
        # ↓ 清空总数。
        self.totals = [dict() for _ in range(self.order)]
        # ↓ 清空不同后继计数。
        self.distinct = [dict() for _ in range(self.order)]
        # ↓ 清空词表。
        self.vocab = set()
        # ↓ 重置 token 总数。
        self.token_total = 0
        # ↓ 逐句训练。
        for sentence in sentences or []:
            # ↓ 切分正文。
            body = self._split(sentence)
            # ↓ 过滤空句，避免只统计边界符号。
            if not body:
                continue
            # ↓ 左边补 order-1 个 <s>，右边补 </s>。
            tokens = [_BOS] * (self.order - 1) + body + [_EOS]
            # ↓ 把这个句子的 token 加入词表。
            self.vocab.update(tokens)
            # ↓ 累计一元 token 总数。
            self.token_total += len(tokens)
            # ↓ 逐位置统计。
            for i in range(len(tokens)):
                # ↓ 依次统计 1 阶到 order 阶。
                for k in range(1, self.order + 1):
                    # ↓ 上下文长度 k-1；越界时自然截断到句首。
                    start = max(0, i - (k - 1))
                    # ↓ 上下文 token 列表。
                    context_tokens = tokens[start:i]
                    # ↓ 拼成字符串键；一元上下文为空串。
                    context = _CONTEXT_SEP.join(context_tokens)
                    # ↓ 当前要预测的 token。
                    nxt = tokens[i]
                    # ↓ 取出该阶的计数表。
                    table = self.counts[k - 1]
                    # ↓ 惰性创建上下文。
                    bucket = table.get(context)
                    # ↓ 不存在则新建。
                    if bucket is None:
                        bucket = {}
                        table[context] = bucket
                    # ↓ 累计该后继的计数。
                    bucket[nxt] = bucket.get(nxt, 0) + 1
                    # ↓ 累计上下文总次数。
                    self.totals[k - 1][context] = self.totals[k - 1].get(context, 0) + 1
                    # ↓ 如果是该上下文第一次见到这个后继，就增加 N1+。
                    if bucket[nxt] == 1:
                        self.distinct[k - 1][context] = self.distinct[k - 1].get(context, 0) + 1
        # ↓ 返回自身，支持链式调用。
        return self

    def _unigram_prob(self, token: str) -> float:
        """一元概率：加 alpha 平滑，未登录 token 也有非零概率。"""
        # ↓ 词表大小；至少为 1，避免分母为 0。
        vocab_size = max(1, len(self.vocab))
        # ↓ 该 token 的一元计数。
        count = self.counts[0].get("", {}).get(token, 0)
        # ↓ 平滑后的分母。
        denominator = self.token_total + self.alpha * vocab_size
        # ↓ 防御：没有训练数据时返回均匀分布。
        if denominator <= 0:
            return 1.0 / vocab_size
        # ↓ 返回平滑概率。
        return (count + self.alpha) / denominator

    def _prob(self, context_tokens: list[str], token: str) -> float:
        """递归计算 P(token | context)，从最高阶回退到一元。"""
        # ↓ 实际可用的最高阶：不超过 order，也不超过上下文长度 + 1。
        top = min(self.order - 1, len(context_tokens))
        # ↓ 从高阶向低阶递减。
        for k in range(top, 0, -1):
            # ↓ 取最近 k 个 token 作为上下文。
            context = _CONTEXT_SEP.join(context_tokens[-k:])
            # ↓ 该上下文的总次数。
            total = self.totals[k].get(context, 0)
            # ↓ 没见过的上下文：继续回退。
            if total <= 0:
                continue
            # ↓ 该后继的计数。
            count = self.counts[k].get(context, {}).get(token, 0)
            # ↓ 不同后继数量。
            unique = self.distinct[k].get(context, 0)
            # ↓ 折扣后保留的概率质量。
            kept = max(count - self.discount, 0.0) / total
            # ↓ 回退概率质量。
            backoff = self.discount * unique / total
            # ↓ 递归到低一阶。
            lower = self._prob(context_tokens[-k + 1:] if k > 1 else [], token)
            # ↓ 插值返回。
            return kept + backoff * lower
        # ↓ 到达一元。
        return self._unigram_prob(token)

    def sentence_logprob(self, text: str) -> dict:
        """计算一句话的平均对数概率与困惑度。

        返回值：
        - logprob：整句（含边界）的对数概率和；
        - avg_logprob：除以 token 数，便于跨长度比较；
        - perplexity：exp(-avg_logprob)，越低越流畅；
        - tokens：实际参与统计的 token 数量。
        """
        # ↓ 切分正文。
        body = self._split(text)
        # ↓ 空文本：返回中性结果，避免除零。
        if not body:
            return {"logprob": 0.0, "avg_logprob": 0.0, "perplexity": 1.0, "tokens": 0}
        # ↓ 加入边界。
        tokens = [_BOS] * (self.order - 1) + body + [_EOS]
        # ↓ 对数概率累加器。
        total = 0.0
        # ↓ 从第一个正文 token 开始打分；边界 token 本身作为上下文，不作为预测目标。
        for i in range(self.order - 1, len(tokens)):
            # ↓ 上下文。
            context = tokens[max(0, i - (self.order - 1)):i]
            # ↓ 当前 token。
            token = tokens[i]
            # ↓ 概率下限保护，避免 log(0)。
            prob = max(self._prob(context, token), 1e-12)
            # ↓ 累加对数概率。
            total += math.log(prob)
        # ↓ 参与打分的 token 数（正文 + 句尾）。
        count = max(1, len(tokens) - (self.order - 1))
        # ↓ 平均对数概率。
        avg = total / count
        # ↓ 返回结构化结果。
        return {"logprob": round(total, 4), "avg_logprob": round(avg, 4), "perplexity": round(math.exp(-avg), 3),
                "tokens": count}

    def corpus_perplexity(self, sentences: list[str]) -> float:
        """语料级困惑度：把多句的对数概率合计后统一取指数。

        为什么不是“每句困惑度求平均”：短句的困惑度波动很大，
        语料级困惑度按 token 加权，更稳定、更符合教材定义。
        """
        # ↓ 对数概率总和。
        total = 0.0
        # ↓ token 总数。
        count = 0
        # ↓ 逐句累计。
        for sentence in sentences or []:
            # ↓ 单句结果。
            result = self.sentence_logprob(sentence)
            # ↓ 累加对数概率。
            total += result["logprob"]
            # ↓ 累加 token 数。
            count += result["tokens"]
        # ↓ 没有 token 时返回 1。
        if count <= 0:
            return 1.0
        # ↓ 困惑度。
        return round(math.exp(-total / count), 3)

    def to_dict(self) -> dict:
        """导出为 JSON 可序列化的字典。

        counts 的每一阶从 dict 转成普通对象；上下文键本身是字符串，可直接作为 JSON 键。
        """
        # ↓ 复制各阶计数，避免外部修改内部状态。
        return {
            "order": self.order,
            "tokenizer": self.tokenizer,
            "discount": self.discount,
            "alpha": self.alpha,
            "counts": [dict(table) for table in self.counts],
            "totals": [dict(table) for table in self.totals],
            "distinct": [dict(table) for table in self.distinct],
            "vocab": sorted(self.vocab),
            "token_total": self.token_total,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "NGramLM":
        """从训练脚本保存的字典恢复模型。"""
        # ↓ 用保存的超参数创建实例。
        model = cls(
            order=int(payload.get("order", 3)),
            tokenizer=str(payload.get("tokenizer", "word")),
            discount=float(payload.get("discount", 0.75)),
            alpha=float(payload.get("alpha", 0.2)),
        )
        # ↓ 恢复计数表；缺失时使用空表，保证模型仍可打分（退化为均匀分布）。
        model.counts = [dict(table) for table in payload.get("counts", [{} for _ in range(model.order)])]
        # ↓ 恢复上下文总数。
        model.totals = [dict(table) for table in payload.get("totals", [{} for _ in range(model.order)])]
        # ↓ 恢复不同后继计数。
        model.distinct = [dict(table) for table in payload.get("distinct", [{} for _ in range(model.order)])]
        # ↓ 恢复词表。
        model.vocab = set(payload.get("vocab", []))
        # ↓ 恢复 token 总数。
        model.token_total = int(payload.get("token_total", 0))
        # ↓ 防止计数表数量与阶数不一致。
        while len(model.counts) < model.order:
            model.counts.append({})
        # ↓ 同步补齐 totals。
        while len(model.totals) < model.order:
            model.totals.append({})
        # ↓ 同步补齐 distinct。
        while len(model.distinct) < model.order:
            model.distinct.append({})
        # ↓ 返回模型。
        return model

    def info(self) -> dict:
        """返回模型规模摘要，供“方法/关于”页面展示。"""
        # ↓ 汇总各阶上下文数量。
        return {
            "order": self.order,
            "tokenizer": self.tokenizer,
            "discount": self.discount,
            "alpha": self.alpha,
            "vocabulary": len(self.vocab),
            "token_total": self.token_total,
            "contexts": [len(table) for table in self.counts],
        }


class NaiveBayesText:
    """文本多项式朴素贝叶斯分类器（场景/意图识别）。

    公式：
        P(c|x) ∝ P(c) * Π P(t|c)^{count(t,x)}
        P(t|c) = (count(t,c) + alpha) / (total_tokens(c) + alpha * |V|)
    取对数后相加，避免连乘下溢；alpha 为拉普拉斯平滑。
    """

    def __init__(self, alpha: float = 1.0):
        # ↓ 平滑参数。
        self.alpha = float(alpha)
        # ↓ 类别列表。
        self.classes: list[str] = []
        # ↓ 类别先验对数概率。
        self.log_prior: dict[str, float] = {}
        # ↓ 每个类别的 token 计数。
        self.token_counts: dict[str, dict[str, int]] = {}
        # ↓ 每个类别的 token 总数。
        self.class_totals: dict[str, int] = {}
        # ↓ 全局词表。
        self.vocab: set[str] = set()
        # ↓ 每个类别最具判别力的关键词（训练后计算，用于解释）。
        self.keywords: dict[str, list[str]] = {}

    def train(self, texts: list[str], labels: list[str]) -> "NaiveBayesText":
        """用带标签文本训练分类器。"""
        # ↓ 清空旧状态。
        self.classes = sorted(set(labels))
        # ↓ 初始化结构。
        self.token_counts = {c: {} for c in self.classes}
        # ↓ 初始化类别计数。
        doc_counts = {c: 0 for c in self.classes}
        # ↓ 初始化 token 总数。
        self.class_totals = {c: 0 for c in self.classes}
        # ↓ 清空词表。
        self.vocab = set()
        # ↓ 逐条样本统计。
        for text, label in zip(texts, labels):
            # ↓ 未知标签防御。
            if label not in self.token_counts:
                continue
            # ↓ 文档计数。
            doc_counts[label] += 1
            # ↓ 提取特征。
            tokens = intent_tokens(text)
            # ↓ 累加 token 计数。
            for token in tokens:
                bucket = self.token_counts[label]
                bucket[token] = bucket.get(token, 0) + 1
                self.class_totals[label] += 1
                self.vocab.add(token)
        # ↓ 文档总数。
        total_docs = sum(doc_counts.values()) or 1
        # ↓ 先验对数概率。
        self.log_prior = {c: math.log(max(doc_counts[c], 1) / total_docs) for c in self.classes}
        # ↓ 计算每个类别的判别关键词：该类对数似然减去其它类平均值，取最大的若干个。
        vocab_size = max(1, len(self.vocab))
        # ↓ 逐个类别计算。
        for c in self.classes:
            # ↓ 该类 token 总数。
            total = self.class_totals[c] or 1
            # ↓ 打分列表。
            scored = []
            # ↓ 遍历词表（模型很小，直接遍历即可）。
            for token in self.vocab:
                # ↓ 该类平滑对数似然。
                p_c = math.log((self.token_counts[c].get(token, 0) + self.alpha) / (total + self.alpha * vocab_size))
                # ↓ 其它类平均对数似然。
                others = []
                # ↓ 逐个其它类别。
                for other in self.classes:
                    if other == c:
                        continue
                    # ↓ 其它类总数。
                    other_total = self.class_totals[other] or 1
                    # ↓ 其它类平滑对数似然。
                    others.append(math.log((self.token_counts[other].get(token, 0) + self.alpha) / (
                            other_total + self.alpha * vocab_size)))
                # ↓ 判别分。
                score = p_c - (sum(others) / len(others) if others else 0.0)
                # ↓ 记录。
                scored.append((score, token))
            # ↓ 取判别力最强的 12 个；去掉类型前缀以便界面展示。
            scored.sort(reverse=True)
            # ↓ 保存关键词，保留前缀会显得杂乱，因此切掉 "w:/c:/b:"。
            self.keywords[c] = [token.split(":", 1)[-1] for _, token in scored[:12]]
        # ↓ 返回自身。
        return self

    def _scores(self, text: str) -> dict[str, float]:
        """计算每个类别的未归一化对数分数。"""
        # ↓ 提取特征。
        tokens = intent_tokens(text)
        # ↓ 词表大小。
        vocab_size = max(1, len(self.vocab))
        # ↓ 结果。
        scores = {}
        # ↓ 逐类别。
        for c in self.classes:
            # ↓ 从先验开始。
            score = self.log_prior.get(c, 0.0)
            # ↓ 该类 token 总数。
            total = self.class_totals.get(c, 0) or 1
            # ↓ 分母。
            denominator = total + self.alpha * vocab_size
            # ↓ 取出计数表。
            bucket = self.token_counts.get(c, {})
            # ↓ 累加每个特征的似然。
            for token in tokens:
                # ↓ 拉普拉斯平滑；未登录词也会得到很小的非零概率。
                score += math.log((bucket.get(token, 0) + self.alpha) / denominator)
            # ↓ 保存。
            scores[c] = score
        # ↓ 返回。
        return scores

    def predict_proba(self, text: str) -> dict[str, float]:
        """返回归一化后的类别概率。"""
        # ↓ 未训练时返回空。
        if not self.classes:
            return {}
        # ↓ 原始分数。
        scores = self._scores(text)
        # ↓ 按类别顺序取分数。
        values = [scores[c] for c in self.classes]
        # ↓ softmax 归一化。
        probs = softmax(values, temperature=1.0)
        # ↓ 组装字典并按概率降序。
        result = {c: round(p, 4) for c, p in zip(self.classes, probs)}
        # ↓ 返回。
        return dict(sorted(result.items(), key=lambda kv: -kv[1]))

    def predict(self, text: str) -> str:
        """返回概率最大的类别。"""
        # ↓ 概率表。
        probs = self.predict_proba(text)
        # ↓ 空表回退。
        if not probs:
            return ""
        # ↓ 最大概率类别。
        return max(probs, key=probs.get)

    def to_dict(self) -> dict:
        """序列化为 JSON。"""
        # ↓ 保存所有训练统计，保证运行时可完全复现。
        return {
            "alpha": self.alpha,
            "classes": self.classes,
            "log_prior": self.log_prior,
            "token_counts": self.token_counts,
            "class_totals": self.class_totals,
            "vocab": sorted(self.vocab),
            "keywords": self.keywords,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "NaiveBayesText":
        """从 JSON 字典恢复分类器。"""
        # ↓ 创建实例。
        model = cls(alpha=float(payload.get("alpha", 1.0)))
        # ↓ 恢复类别。
        model.classes = list(payload.get("classes", []))
        # ↓ 恢复先验。
        model.log_prior = {k: float(v) for k, v in (payload.get("log_prior") or {}).items()}
        # ↓ 恢复计数。
        model.token_counts = {c: dict(t) for c, t in (payload.get("token_counts") or {}).items()}
        # ↓ 恢复总数。
        model.class_totals = {c: int(v) for c, v in (payload.get("class_totals") or {}).items()}
        # ↓ 恢复词表。
        model.vocab = set(payload.get("vocab", []))
        # ↓ 恢复关键词。
        model.keywords = {c: list(words) for c, words in (payload.get("keywords") or {}).items()}
        # ↓ 返回。
        return model


def save_json(path: str, payload: dict) -> None:
    """把模型字典写成 UTF-8 JSON（ensure_ascii=False 保留中文可读性）。"""
    # ↓ 以覆盖方式写入；indent=1 在体积与可读性之间折中。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(payload, fh, ensure_ascii=False, indent=1)
