# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8：本文件包含大量中英文模板、心理学术语与中文注释。
"""
domain.py —— MindCare 心理健康陪伴机器人的业务后端。

核心设计（与课程要求逐项对应）：
1. 情感识别：加载 ml/train_mindcare.py 训练好的线性 SVM；若模型缺失，退回多项式朴素贝叶斯，
   再退回平台词典法。三套路径都返回「标签 + 概率 + 解释性命中词」。
2. 风险分级：加载 CART 决策树，输出 low / medium / high 与可审计的判断路径；
   规则层在其上做安全兜底——出现明确自伤/自杀表达时，规则直接提升为 high，模型不能否决。
3. 共情对话：先用 TF-IDF 在双语模板库中检索最相关的“反映句”和“CBT 提问”，
   再用字符级 3-gram 语言模型对候选做流畅度排序（困惑度越低越自然）；
   最后与共情开场、小实验、收尾语拼接。模板保证语气稳定，检索保证内容贴合。
4. 安全升级：high 风险立即返回危机回应与本地资源，并写入 mindcare_alerts；
   管理员可在“资源与隐私”页看到告警总览。所有回复都声明 AI 不替代专业医疗。
5. 心情日记：记录心情/焦虑/睡眠/标签/备注，提供按天聚合的趋势、移动平均与线性斜率。
6. 接地练习：从 data_seed/exercises.json 读取分步骤练习，前端用计时器逐步引导。
7. 隐私：所有数据只写本地 SQLite；用户可一键删除自己创建的全部 MindCare 记录。

接口统一位于 /api/domain/mindcare 下，除健康检查外都需要登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 读取模型、种子数据与消息元信息。
import math  # ↑ 计算对数、困惑度与归一化。
import os  # ↑ 拼接资源路径。
import re  # ↑ 英文短语按单词边界匹配。
from collections import Counter  # ↑ 统计词频与标签分布。
from datetime import datetime, timedelta, timezone  # ↑ 生成 UTC 时间、趋势截止日期与连续天数。

import numpy as np  # ↑ 模型权重与特征向量的数值运算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、当前用户与请求体。

from . import config, db  # ↑ 资源路径与数据访问层。
from .auth import login_required  # ↑ 登录校验。
from .core import ml, nlp  # ↑ 平台算法：移动平均、线性趋势、TF-IDF、字符 n-gram、分词。

# ↓ 业务蓝图：所有接口以 /api/domain/mindcare 开头，避免与平台接口冲突。
bp = Blueprint("mindcare", __name__, url_prefix="/api/domain/mindcare")


# ============================================================
# 一、资源加载：模型、模板、语料、练习、资源目录
# ============================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。

    为什么不让异常向上抛：EXE 首次运行、用户误删 models/ 或杀毒软件隔离文件时，
    应用应该降级为规则模式，而不是直接白屏。
    """
    # ↓ try 包裹所有 IO 与解析错误。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回调用方给的默认值。
        return default


# ↓ 特征词典与词表：训练脚本导出的“单一事实来源”。
VECTORIZER = _load_json(os.path.join(config.MODEL_DIR, "vectorizer.json"), {})
# ↓ 线性 SVM 情感模型。
SVM_MODEL = _load_json(os.path.join(config.MODEL_DIR, "sentiment_svm.json"), {})
# ↓ 多项式朴素贝叶斯情感模型。
NB_MODEL = _load_json(os.path.join(config.MODEL_DIR, "sentiment_nb.json"), {})
# ↓ 风险决策树模型。
RISK_MODEL = _load_json(os.path.join(config.MODEL_DIR, "risk_tree.json"), {})
# ↓ 汇总指标。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "mindcare_meta.json"), {})
# ↓ 对话模板。
DIALOGUE = _load_json(os.path.join(config.SEED_DIR, "dialogue_templates.json"), {})
# ↓ 资源、热线、隐私说明。
RESOURCES = _load_json(os.path.join(config.SEED_DIR, "resources.json"), {})
# ↓ 双语微技能语料。
CORPUS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"items": []})
# ↓ 接地练习。
EXERCISE_FILE = _load_json(os.path.join(config.SEED_DIR, "exercises.json"), {"exercises": []})
# ↓ 心情演示数据。
MOOD_SEED = _load_json(os.path.join(config.SEED_DIR, "mood_seed.json"), {"entries": []})

# ↓ 词典分组与顺序。
LEXICON = VECTORIZER.get("lexicon", {})
# ↓ 14 个词典组的固定顺序。
LEXICON_ORDER = VECTORIZER.get("lexicon_order", [])
# ↓ NB 使用的词表。
TOKENS = VECTORIZER.get("tokens", [])
# ↓ 派生特征顺序。
DERIVED_ORDER = VECTORIZER.get("derived", [])

# ↓ 模型缺失时的最小危机词表：即使 models/ 被删，安全兜底仍然有效。
FALLBACK_CRISIS = [
    "kill myself", "suicide", "want to die", "end my life", "hurt myself", "self-harm",
    "better off dead", "no reason to live", "don't want to live", "do not want to live",
    "don't want to be here", "do not want to be here", "ending it all",
    "自杀", "自残", "想死", "不想活", "活不下去", "结束生命", "伤害自己", "割腕", "轻生",
]

# ↓ 情感标签的双语文案。
SENTIMENT_LABELS = {
    "positive": {"en": "Positive", "zh": "积极"},
    "neutral": {"en": "Neutral", "zh": "中性"},
    "negative": {"en": "Negative", "zh": "消极"},
}

# ↓ 风险等级的双语文案。措辞避免诊断化。
RISK_LABELS = {
    "low": {"en": "Low concern", "zh": "低风险"},
    "medium": {"en": "Elevated concern", "zh": "需要关注"},
    "high": {"en": "High concern", "zh": "高风险"},
}

# ↓ 词典组到界面文案的映射，用于“风险驱动因素”。
GROUP_LABELS = {
    "crisis": {"en": "Crisis language", "zh": "危机表达"},
    "hopeless": {"en": "Hopelessness", "zh": "绝望感"},
    "self_worth": {"en": "Self-criticism", "zh": "自我否定"},
    "anxiety": {"en": "Anxiety", "zh": "焦虑"},
    "sadness": {"en": "Low mood", "zh": "情绪低落"},
    "sleep": {"en": "Sleep trouble", "zh": "睡眠困扰"},
    "isolation": {"en": "Loneliness", "zh": "孤独隔离"},
    "anger": {"en": "Anger", "zh": "愤怒"},
    "positive": {"en": "Positive moments", "zh": "积极体验"},
    "negation": {"en": "Negation", "zh": "否定表达"},
    "help_seek": {"en": "Help-seeking", "zh": "求助意愿"},
    "academic": {"en": "Academic stress", "zh": "学业压力"},
    "physical": {"en": "Physical symptoms", "zh": "躯体不适"},
    "relationships": {"en": "Relationships", "zh": "人际关系"},
}


# ============================================================
# 二、特征工程（必须与 ml/train_mindcare.py 完全一致）
# ============================================================

def _count_phrase(text_low: str, phrase: str) -> int:
    """统计一个短语的命中次数；英文按单词边界，中文按子串。"""
    # ↓ 统一小写，避免大小写漏匹配。
    needle = phrase.lower()
    # ↓ 纯英文短语使用 \b 边界，防止 "die" 命中 "diet"。
    if needle.isascii() and any(ch.isalpha() for ch in needle):
        # ↓ 转义正则元字符。
        pattern = r"\b" + re.escape(needle) + r"\b"
        # ↓ 返回命中次数。
        return len(re.findall(pattern, text_low))
    # ↓ 中文或混合短语直接计数。
    return text_low.count(needle)


def _lexicon_counts(text: str) -> list[float]:
    """返回 14 个词典组的命中次数（截断到 4），顺序由 vectorizer.json 固定。"""
    # ↓ 统一小写。
    low = (text or "").lower()
    # ↓ 结果。
    counts: list[float] = []
    # ↓ 按固定顺序逐组统计。
    for group in LEXICON_ORDER:
        # ↓ 组内累计。
        total = 0
        # ↓ 逐短语。
        for phrase in LEXICON.get(group, []):
            # ↓ 计数。
            total += _count_phrase(low, phrase)
        # ↓ 截断到 4。
        counts.append(float(min(4, total)))
    # ↓ 返回。
    return counts


def _derived_features(counts: list[float]) -> list[float]:
    """计算与训练脚本一致的四个派生特征：distress、risk_combo、polarity、no_signal。"""
    # ↓ 建立组名到下标映射；模型缺失时返回全零。
    index = {name: i for i, name in enumerate(LEXICON_ORDER)}

    # ↓ 取各组计数，缺失时按 0 处理。
    def _get(name: str) -> float:
        # ↓ 取下标。
        pos = index.get(name)
        # ↓ 越界保护。
        return counts[pos] if pos is not None and pos < len(counts) else 0.0

    # ↓ 危机。
    crisis = _get("crisis")
    # ↓ 绝望。
    hopeless = _get("hopeless")
    # ↓ 自我否定。
    self_worth = _get("self_worth")
    # ↓ 焦虑。
    anxiety = _get("anxiety")
    # ↓ 低落。
    sadness = _get("sadness")
    # ↓ 睡眠。
    sleep = _get("sleep")
    # ↓ 孤独。
    isolation = _get("isolation")
    # ↓ 愤怒。
    anger = _get("anger")
    # ↓ 积极。
    positive = _get("positive")
    # ↓ 总痛苦度：危机词权重加倍，截断到 10。
    distress = min(10.0, crisis * 2 + hopeless + self_worth + sadness + isolation + anxiety + sleep)
    # ↓ 风险组合，截断到 8。
    risk_combo = min(8.0, hopeless + self_worth)
    # ↓ 情感极性：正向减去负向，允许为负。
    polarity = positive - (crisis * 2 + hopeless + self_worth + sadness + anxiety + anger + isolation)
    # ↓ 无信号标记。
    signal = crisis + hopeless + self_worth + anxiety + sadness + isolation + anger + positive
    # ↓ 三目表达式。
    no_signal = 1.0 if signal <= 0 else 0.0
    # ↓ 固定顺序返回。
    return [float(distress), float(risk_combo), float(polarity), float(no_signal)]


def featurize(text: str) -> np.ndarray:
    """把文本转成 18 维特征：14 个词典计数 + 4 个派生特征。"""
    # ↓ 词典计数。
    counts = _lexicon_counts(text)
    # ↓ 拼接派生。
    feats = counts + _derived_features(counts)
    # ↓ 转 float64。
    return np.asarray(feats, dtype=np.float64)


def _token_counts(text: str) -> np.ndarray:
    """把文本转成词表上的原始计数，供朴素贝叶斯使用。"""
    # ↓ 建立 token 到列下标的映射。
    index = {token: i for i, token in enumerate(TOKENS)}
    # ↓ 计数向量。
    counts = np.zeros(len(TOKENS), dtype=np.float64)
    # ↓ 分词。
    for token in nlp.tokenize(text or ""):
        # ↓ 只统计词表内 token。
        col = index.get(token)
        # ↓ 命中累加。
        if col is not None:
            counts[col] += 1.0
    # ↓ 返回。
    return counts


def _crisis_matches(text: str) -> list[str]:
    """返回文本中命中的危机短语（去重、保留原文短语）。"""
    # ↓ 小写文本。
    low = (text or "").lower()
    # ↓ 短语列表：优先用模型导出的词典，缺失时用内置兜底。
    phrases = LEXICON.get("crisis") or FALLBACK_CRISIS
    # ↓ 命中集合。
    hits: list[str] = []
    # ↓ 逐短语。
    for phrase in phrases:
        # ↓ 命中且未记录。
        if _count_phrase(low, phrase) > 0 and phrase not in hits:
            hits.append(phrase)
    # ↓ 去掉被更长命中短语包含的短短语（例如“不想活”与“不想活了”只保留后者）。
    filtered = [hit for hit in hits if not any(hit != other and hit in other for other in hits)]
    # ↓ 返回。
    return filtered


# ============================================================
# 三、模型推理
# ============================================================

def _softmax(scores) -> np.ndarray:
    """数值稳定的 softmax：先减最大值，防止 exp 溢出。"""
    # ↓ 转 float64。
    arr = np.asarray(scores, dtype=np.float64)
    # ↓ 减去最大值。
    arr = arr - arr.max()
    # ↓ 指数。
    exp = np.exp(arr)
    # ↓ 归一化。
    return exp / max(float(exp.sum()), 1e-12)


def _svm_probs(text: str) -> dict | None:
    """用线性 SVM 预测情感概率；模型不完整时返回 None。"""
    # ↓ 检查权重与标准化参数。
    if not SVM_MODEL or not SVM_MODEL.get("W") or not SVM_MODEL.get("mean"):
        return None
    # ↓ try 包裹，防止模型字段损坏导致整个接口 500。
    try:
        # ↓ 权重矩阵。
        weights = np.asarray(SVM_MODEL["W"], dtype=np.float64)
        # ↓ 偏置。
        bias = np.asarray(SVM_MODEL["b"], dtype=np.float64)
        # ↓ 均值。
        mean = np.asarray(SVM_MODEL["mean"], dtype=np.float64)
        # ↓ 标准差。
        std = np.asarray(SVM_MODEL["std"], dtype=np.float64)
        # ↓ 原始特征。
        feat = featurize(text)
        # ↓ 维度保护：模型与特征不一致时放弃。
        if feat.shape[0] != mean.shape[0] or feat.shape[0] != weights.shape[0]:
            return None
        # ↓ 标准化。
        x = (feat - mean) / np.maximum(std, 1e-9)
        # ↓ 线性得分。
        logits = x @ weights + bias
        # ↓ softmax 概率。
        probs = _softmax(logits)
        # ↓ 转成类别字典。
        return {str(cls): float(probs[i]) for i, cls in enumerate(SVM_MODEL.get("classes", []))}
    except Exception:
        # ↓ 推理失败返回 None，由上层降级。
        return None


def _nb_probs(text: str) -> dict | None:
    """用多项式朴素贝叶斯预测情感概率；模型不完整时返回 None。"""
    # ↓ 检查参数。
    if not NB_MODEL or not NB_MODEL.get("log_likelihood") or not TOKENS:
        return None
    # ↓ try 包裹。
    try:
        # ↓ 先验。
        prior = np.asarray(NB_MODEL["log_prior"], dtype=np.float64)
        # ↓ 对数似然矩阵 (类别, 词)。
        likelihood = np.asarray(NB_MODEL["log_likelihood"], dtype=np.float64)
        # ↓ 词频。
        counts = _token_counts(text)
        # ↓ 维度保护。
        if likelihood.shape[1] != counts.shape[0]:
            return None
        # ↓ 得分 = 先验 + 词频 × 似然。
        scores = prior + likelihood @ counts
        # ↓ softmax。
        probs = _softmax(scores)
        # ↓ 类别字典。
        return {str(cls): float(probs[i]) for i, cls in enumerate(NB_MODEL.get("classes", []))}
    except Exception:
        # ↓ 失败降级。
        return None


def analyze_sentiment(text: str) -> dict:
    """综合分析情感：SVM 为主、NB 为第二视角、词典为兜底与解释。"""
    # ↓ 词典法结果：分数与命中词，用于展示“为什么”。
    lexicon_result = nlp.sentiment_score(text or "")
    # ↓ SVM 概率。
    svm_probs = _svm_probs(text)
    # ↓ NB 概率。
    nb_probs = _nb_probs(text)
    # ↓ 模型标签来源。
    model_name = "lexicon"
    # ↓ 概率字典。
    probs: dict[str, float] = {}
    # ↓ 优先 SVM。
    if svm_probs:
        # ↓ 使用 SVM 概率。
        probs = svm_probs
        # ↓ 记录来源。
        model_name = "svm"
    # ↓ 其次 NB。
    elif nb_probs:
        # ↓ 使用 NB 概率。
        probs = nb_probs
        # ↓ 记录来源。
        model_name = "naive_bayes"
    # ↓ 都没有则用词典标签构造伪概率。
    else:
        # ↓ 词典标签。
        label = lexicon_result.get("label", "neutral")
        # ↓ 伪概率：主标签 0.7，其余均分。
        probs = {name: (0.7 if name == label else 0.15) for name in ("negative", "neutral", "positive")}
    # ↓ 概率最大的标签。
    label = max(probs, key=probs.get)
    # ↓ 危机语言必须被视为强烈负向，避免模型把“想死”判成中性。
    crisis = _crisis_matches(text)
    # ↓ 有危机命中时覆盖。
    if crisis:
        # ↓ 标签覆盖。
        label = "negative"
        # ↓ 概率覆盖为高置信负向。
        probs = {"negative": 0.95, "neutral": 0.03, "positive": 0.02}
        # ↓ 来源标记。
        model_name = "crisis_override"
    # ↓ 置信度。
    confidence = float(probs.get(label, 0.0))
    # ↓ 返回结构化结果。
    return {
        "label": label,
        "label_text": SENTIMENT_LABELS.get(label, {"en": label, "zh": label}),
        "score": round(float(lexicon_result.get("score", 0.0)), 4),
        "probabilities": {key: round(float(value), 4) for key, value in probs.items()},
        "confidence": round(confidence, 4),
        "model": model_name,
        "hits": lexicon_result.get("hits", [])[:8],
        "nb": {key: round(float(value), 4) for key, value in (nb_probs or {}).items()},
    }


class TreePredictor:
    """决策树推理器：直接遍历导出的 JSON 树，不依赖训练类。

    为什么单独实现：模型文件可以独立分发，前端也能拿到同一棵树做可视化；
    概率来自叶节点的类别分布（拉普拉斯平滑），因此可以给出置信度与判断路径。
    """

    def __init__(self, payload: dict):
        # ↓ 树根。
        self.root = payload.get("tree", {})
        # ↓ 特征名。
        self.features = payload.get("features", [])
        # ↓ 标签顺序。
        self.labels = payload.get("labels", [])

    def _leaf(self, row: list[float]) -> dict:
        """沿树下行到叶节点。"""
        # ↓ 从根开始。
        node = self.root
        # ↓ 空树保护。
        if not node:
            return {"leaf": True, "distribution": {}}
        # ↓ 循环直到叶节点。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 当前特征值。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 左子树 <= 阈值，右子树 > 阈值。
            node = node.get("left") if value <= threshold else node.get("right")
            # ↓ 异常保护。
            if node is None:
                return {"leaf": True, "distribution": {}}
        # ↓ 返回叶节点。
        return node

    def predict_proba(self, row: list[float]) -> dict[str, float]:
        """返回每个类别的平滑概率。"""
        # ↓ 叶节点。
        leaf = self._leaf(row)
        # ↓ 类别分布。
        dist = leaf.get("distribution", {}) or {}
        # ↓ 总样本数 + 类别数（拉普拉斯平滑）。
        total = sum(int(v) for v in dist.values()) + max(1, len(self.labels))
        # ↓ 结果。
        probs: dict[str, float] = {}
        # ↓ 逐类别。
        for label in self.labels:
            # ↓ 导出时分布键是类别字符串。
            count = int(dist.get(str(label), 0))
            # ↓ 平滑概率。
            probs[str(label)] = (count + 1) / total
        # ↓ 归一化，防止浮点误差。
        s = sum(probs.values()) or 1.0
        # ↓ 返回四舍五入。
        return {key: round(value / s, 4) for key, value in probs.items()}

    def path(self, row: list[float]) -> list[dict]:
        """返回判断路径：每一步用了哪个特征、阈值多少、走向哪边。"""
        # ↓ 当前节点。
        node = self.root
        # ↓ 路径。
        steps: list[dict] = []
        # ↓ 空树。
        if not node:
            return steps
        # ↓ 下行。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 取值。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 方向。
            go_left = value <= threshold
            # ↓ 记录。
            steps.append({
                "feature": self.features[idx] if idx < len(self.features) else ("f" + str(idx)),
                "value": round(value, 3),
                "threshold": round(threshold, 3),
                "direction": "left" if go_left else "right",
                "samples": int(node.get("samples", 0)),
            })
            # ↓ 前进。
            node = node.get("left") if go_left else node.get("right")
        # ↓ 返回。
        return steps


# ↓ 模型实例；缺失时为 None。
PREDICTOR = TreePredictor(RISK_MODEL) if RISK_MODEL else None

# ↓ 严重度排序，用于规则与模型取更保守的一档。
SEVERITY = {"low": 0, "medium": 1, "high": 2}


def _rule_level(counts: dict[str, float]) -> str:
    """规则层风险等级：危机词直接 high；明显绝望/自我否定或多项信号叠加为 medium。"""
    # ↓ 危机表达优先级最高。
    if counts.get("crisis", 0) > 0:
        return "high"
    # ↓ 计算痛苦信号（绝望与自我否定权重更高）。
    distress = (
            counts.get("hopeless", 0) * 2
            + counts.get("self_worth", 0) * 2
            + counts.get("sadness", 0)
            + counts.get("anxiety", 0)
            + counts.get("isolation", 0)
            + counts.get("sleep", 0) * 0.5
    )
    # ↓ 任一条强信号或总分达到 3 即为 medium。
    if counts.get("hopeless", 0) > 0 or counts.get("self_worth", 0) > 0 or distress >= 3:
        return "medium"
    # ↓ 其余为 low。
    return "low"


def _adjust_probs(probs: dict[str, float], target: str) -> dict[str, float]:
    """把目标类别的概率抬到至少 0.62，其余类别按比例缩小。"""
    # ↓ 复制，避免修改原字典。
    out = {key: float(probs.get(key, 0.0)) for key in ("low", "medium", "high")}
    # ↓ 目标概率下限。
    out[target] = max(out.get(target, 0.0), 0.62)
    # ↓ 其它类别总和。
    others = sum(value for key, value in out.items() if key != target)
    # ↓ 剩余概率。
    remaining = max(0.0, 1.0 - out[target])
    # ↓ 按比例分配。
    if others > 0:
        # ↓ 逐类缩放。
        for key in out:
            # ↓ 跳过目标。
            if key != target:
                # ↓ 缩放。
                out[key] = out[key] / others * remaining
    # ↓ 返回四舍五入。
    return {key: round(value, 4) for key, value in out.items()}


def analyze_risk(text: str) -> dict:
    """综合分析风险：决策树为主，规则层安全兜底，输出等级、分数、驱动因素与路径。"""
    # ↓ 18 维特征。
    feat = featurize(text)
    # ↓ 特征转列表，供树推理器使用。
    row = feat.tolist()
    # ↓ 树概率。
    tree_probs: dict[str, float] = {}
    # ↓ 树等级。
    tree_level = "low"
    # ↓ 判断路径。
    path: list[dict] = []
    # ↓ 有模型则推理。
    if PREDICTOR:
        # ↓ 概率。
        tree_probs = PREDICTOR.predict_proba(row)
        # ↓ 取最大。
        tree_level = max(tree_probs, key=tree_probs.get)
        # ↓ 路径。
        path = PREDICTOR.path(row)
    # ↓ 各词典组计数。
    counts = dict(zip(LEXICON_ORDER, _lexicon_counts(text)))
    # ↓ 规则等级。
    rule_level = _rule_level(counts)
    # ↓ 危机命中。
    crisis = _crisis_matches(text)
    # ↓ 最终等级与来源。
    if crisis:
        # ↓ 危机规则直接 high。
        level = "high"
        # ↓ 概率覆盖。
        probs = {"low": 0.01, "medium": 0.04, "high": 0.95}
        # ↓ 来源。
        source = "crisis_rule"
    elif tree_probs:
        # ↓ 默认采用树的结果。
        level = tree_level
        # ↓ 概率。
        probs = tree_probs
        # ↓ 来源。
        source = "decision_tree"
        # ↓ 如果规则更保守，则升级。
        if SEVERITY.get(rule_level, 0) > SEVERITY.get(level, 0):
            # ↓ 升级。
            level = rule_level
            # ↓ 调整概率。
            probs = _adjust_probs(probs, level)
            # ↓ 来源。
            source = "rule_escalation"
    else:
        # ↓ 无模型时完全用规则。
        level = rule_level
        # ↓ 伪概率。
        probs = {name: (0.7 if name == level else 0.15) for name in ("low", "medium", "high")}
        # ↓ 来源。
        source = "rule_only"
    # ↓ 置信度。
    confidence = float(probs.get(level, 0.5))
    # ↓ 派生特征中的痛苦度。
    derived = _derived_features(_lexicon_counts(text))
    # ↓ 基础分。
    base = {"low": 18.0, "medium": 50.0, "high": 84.0}.get(level, 18.0)
    # ↓ 加上痛苦度修正。
    score = base + min(12.0, float(derived[0]) * 2.5)
    # ↓ 危机至少 95 分。
    if crisis:
        # ↓ 提升。
        score = max(score, 95.0)
    # ↓ 低风险封顶 34。
    if level == "low":
        # ↓ 封顶。
        score = min(score, 34.0)
    # ↓ 中风险限制在 38-69。
    elif level == "medium":
        # ↓ 上下限。
        score = min(69.0, max(38.0, score))
    # ↓ 高风险至少 78。
    else:
        # ↓ 下限。
        score = min(99.0, max(78.0, score))
    # ↓ 驱动因素：只展示正命中的组，按次数排序。
    drivers = []
    # ↓ 逐组。
    for key in LEXICON_ORDER:
        # ↓ 计数。
        count = int(counts.get(key, 0))
        # ↓ 只保留有信号的组。
        if count > 0:
            # ↓ 追加。
            drivers.append({"key": key, "label": GROUP_LABELS.get(key, {"en": key, "zh": key}), "count": count})
    # ↓ 按次数降序，取前 4。
    drivers.sort(key=lambda item: -item["count"])
    # ↓ 截断。
    drivers = drivers[:4]
    # ↓ 返回。
    return {
        "level": level,
        "label": RISK_LABELS.get(level, {"en": level, "zh": level}),
        "score": round(float(score), 1),
        "confidence": round(confidence, 4),
        "probabilities": {key: round(float(value), 4) for key, value in probs.items()},
        "crisis": bool(crisis),
        "matches": crisis,
        "drivers": drivers,
        "tree_path": path,
        "tree_level": tree_level,
        "rule_level": rule_level,
        "source": source,
    }


# ============================================================
# 四、检索与对话生成
# ============================================================

class TextIndex:
    """轻量 TF-IDF 检索器：对一组带元信息的文档建立索引。"""

    def __init__(self, docs: list[dict]):
        # ↓ 文档列表。
        self.docs = docs
        # ↓ 文本列表。
        self.texts = [doc.get("text", "") for doc in docs]
        # ↓ TF-IDF 实例。
        self.tfidf = nlp.TFIDF(min_df=1)
        # ↓ 非空才训练。
        if self.texts:
            # ↓ 训练。
            self.tfidf.fit(self.texts)
        # ↓ 就绪标记。
        self.ready = bool(self.texts)

    def ranked(self, query: str, k: int = 12) -> list[dict]:
        """返回按相似度降序的文档（附带 score）。"""
        # ↓ 未就绪。
        if not self.ready:
            return []
        # ↓ 相似度。
        sims = self.tfidf.similarity(query or "", self.texts)
        # ↓ 排序。
        order = np.argsort(sims)[::-1][:k]
        # ↓ 结果。
        results = []
        # ↓ 遍历。
        for idx in order:
            # ↓ 跳过零分。
            if float(sims[int(idx)]) <= 1e-6:
                continue
            # ↓ 复制元信息并附加分数。
            item = dict(self.docs[int(idx)])
            item["score"] = round(float(sims[int(idx)]), 4)
            # ↓ 追加。
            results.append(item)
        # ↓ 返回。
        return results


def _build_template_docs(locale: str) -> list[dict]:
    """把对话模板拍平成检索文档，保留 kind/tag/id。"""
    # ↓ 结果。
    docs: list[dict] = []
    # ↓ 六类模板：负向体验的反映/提问，积极与中性体验的反映/提问。
    for kind, key in (
            ("reflection", "reflections"),
            ("cbt", "cbt_questions"),
            ("positive_reflection", "positive_reflections"),
            ("positive_cbt", "positive_questions"),
            ("neutral_reflection", "neutral_reflections"),
            ("neutral_cbt", "neutral_questions"),
    ):
        # ↓ 逐条。
        for item in DIALOGUE.get(key, []):
            # ↓ 取对应语言，缺失回退英文。
            text = item.get(locale) or item.get("en") or ""
            # ↓ 非空才加入。
            if text:
                # ↓ 追加。
                docs.append({"kind": kind, "tag": item.get("tag", "general"), "id": item.get("id", ""), "text": text})
    # ↓ 返回。
    return docs


def _build_corpus_docs(locale: str) -> list[dict]:
    """把双语微技能拍平成检索文档。"""
    # ↓ 结果。
    docs: list[dict] = []
    # ↓ 逐条。
    for item in CORPUS.get("items", []):
        # ↓ 取语言文本。
        text = item.get(locale) or item.get("en") or ""
        # ↓ 非空。
        if text:
            # ↓ 追加。
            docs.append(
                {"kind": "skill", "tag": (item.get("tags") or ["general"])[0], "id": item.get("id", ""), "text": text})
    # ↓ 返回。
    return docs


# ↓ 英文与中文各建一套索引，避免跨语言相似度失真。
TEMPLATE_INDEX = {"en": TextIndex(_build_template_docs("en")), "zh": TextIndex(_build_template_docs("zh"))}
# ↓ 语料索引。
CORPUS_INDEX = {"en": TextIndex(_build_corpus_docs("en")), "zh": TextIndex(_build_corpus_docs("zh"))}

# ↓ 训练字符级 3-gram 语言模型：用于对检索候选做流畅度排序。
FLUENCY = nlp.CharNGram(n=3)
# ↓ 把所有模板与语料拼成训练文本；两种语言都包含，模型只关心字符转移。
FLUENCY_TEXT = "\n".join(
    [doc["text"] for docs in
     (TEMPLATE_INDEX["en"].docs, TEMPLATE_INDEX["zh"].docs, CORPUS_INDEX["en"].docs, CORPUS_INDEX["zh"].docs) for doc in
     docs]
)
# ↓ 训练。
FLUENCY.train(FLUENCY_TEXT)


def _pick_template(kind: str, tag: str, query: str, locale: str) -> dict | None:
    """检索指定类型的模板；先用标签过滤，再用 n-gram 困惑度选最自然的一句。"""
    # ↓ 选择索引。
    index = TEMPLATE_INDEX.get(locale) or TEMPLATE_INDEX["en"]
    # ↓ 对全部文档打分，建立 id -> 相似度 映射。
    ranked = index.ranked(query, k=max(16, len(index.docs)))
    # ↓ 分数映射。
    score_map = {item.get("id", ""): item.get("score", 0.0) for item in ranked}
    # ↓ 先按类型筛选出全部候选。
    pool = [doc for doc in index.docs if doc.get("kind") == kind]
    # ↓ 标签优先：如果该主题有专属模板，就只在专属模板中选，避免答非所问。
    if tag and tag != "general":
        # ↓ 同标签候选。
        tagged = [doc for doc in pool if doc.get("tag") == tag]
        # ↓ 有则替换。
        if tagged:
            pool = tagged
    # ↓ 按检索分数降序排列；没有分数的模板排后面，但仍保留为候选。
    pool.sort(key=lambda doc: -float(score_map.get(doc.get("id", ""), 0.0)))
    # ↓ 空候选返回 None。
    if not pool:
        return None
    # ↓ 只在前 4 个候选中用困惑度挑选，避免选出语义不相关但“顺口”的句子。
    top = pool[:4]
    # ↓ 语言模型困惑度越低越自然。
    return min(top, key=lambda item: FLUENCY.perplexity(item.get("text", "")))


def _pick_skill(query: str, locale: str) -> dict | None:
    """检索一条最相关的微技能。"""
    # ↓ 索引。
    index = CORPUS_INDEX.get(locale) or CORPUS_INDEX["en"]
    # ↓ 候选。
    ranked = index.ranked(query, k=6)
    # ↓ 空则 None。
    if not ranked:
        return None
    # ↓ 前 3 中用困惑度选最自然。
    top = ranked[:3]
    # ↓ 返回。
    return min(top, key=lambda item: FLUENCY.perplexity(item.get("text", "")))


# ↓ 主题关键词：用于在检索前给模板加一个先验标签。
TOPIC_KEYWORDS = {
    "anxiety": ["anxious", "anxiety", "panic", "worry", "nervous", "stress", "紧张", "焦虑", "担心", "害怕", "压力",
                "慌"],
    "sadness": ["sad", "depressed", "depression", "cry", "crying", "empty", "numb", "难过", "伤心", "抑郁", "哭",
                "低落", "空虚"],
    "academic": ["exam", "deadline", "thesis", "assignment", "grade", "study", "presentation", "考试", "论文", "作业",
                 "成绩", "复习", "答辩", "汇报"],
    "sleep": ["sleep", "insomnia", "tired", "awake", "nightmare", "失眠", "睡不着", "熬夜", "累", "噩梦", "困"],
    "loneliness": ["lonely", "alone", "isolated", "no friends", "孤独", "孤单", "没人", "一个人", "孤立"],
    "anger": ["angry", "anger", "frustrated", "irritated", "生气", "愤怒", "烦", "恼火"],
    "self_worth": ["worthless", "failure", "useless", "not good enough", "hate myself", "没用", "失败", "不够好",
                   "自卑", "废物", "讨厌自己"],
    "relationships": ["friend", "family", "parents", "partner", "roommate", "breakup", "朋友", "家人", "父母", "室友",
                      "分手", "关系"],
}


def detect_topic(text: str) -> str:
    """按关键词命中数判断主题；没有命中时返回 general。"""
    # ↓ 小写。
    low = (text or "").lower()
    # ↓ 计分。
    scores = {}
    # ↓ 逐主题。
    for topic, words in TOPIC_KEYWORDS.items():
        # ↓ 命中数。
        scores[topic] = sum(1 for word in words if word in low)
    # ↓ 最大分。
    best = max(scores, key=scores.get) if scores else "general"
    # ↓ 全零则 general。
    return best if scores.get(best, 0) > 0 else "general"


def _pick_opener(message: str, locale: str) -> str:
    """按消息的字符和选择一条共情开场，保证同一句话稳定复现。"""
    # ↓ 开场列表。
    openers = DIALOGUE.get("empathy_openers", [])
    # ↓ 空则返回通用句。
    if not openers:
        return "I'm here with you." if locale == "en" else "我在这里陪着你。"
    # ↓ 稳定下标。
    idx = sum(ord(ch) for ch in (message or "")) % len(openers)
    # ↓ 取对应语言。
    return openers[idx].get(locale) or openers[idx].get("en", "")


def _pick_closing(message: str, locale: str) -> str:
    """按消息的字符和选择一条收尾语。"""
    # ↓ 收尾列表。
    closings = DIALOGUE.get("closings", [])
    # ↓ 空则返回空串。
    if not closings:
        return ""
    # ↓ 稳定下标。
    idx = sum(ord(ch) for ch in (message or "x")) % len(closings)
    # ↓ 取语言。
    return closings[idx].get(locale) or closings[idx].get("en", "")


def _hotline_text(locale: str, limit: int = 4) -> str:
    """把热线拼成适合放进回复的短列表。"""
    # ↓ 热线列表。
    hotlines = RESOURCES.get("hotlines", [])[:limit]
    # ↓ 逐条格式化。
    lines = []
    # ↓ 遍历。
    for item in hotlines:
        # ↓ 名称。
        name = (item.get("name") or {}).get(locale) or (item.get("name") or {}).get("en", "Hotline")
        # ↓ 号码。
        number = item.get("number", "")
        # ↓ 拼接。
        lines.append("• " + name + ": " + number)
    # ↓ 没有数据时给出通用提示。
    if not lines:
        return "• Local emergency number" if locale == "en" else "• 当地急救电话"
    # ↓ 用换行连接。
    return "\n".join(lines)


def _safety_resources(locale: str) -> dict:
    """返回安全资源的结构化版本，供前端风险横幅渲染。"""
    # ↓ 取前 4 条热线。
    hotlines = []
    # ↓ 遍历。
    for item in RESOURCES.get("hotlines", [])[:4]:
        # ↓ 追加精简字段。
        hotlines.append({
            "id": item.get("id", ""),
            "name": (item.get("name") or {}).get(locale) or (item.get("name") or {}).get("en", ""),
            "number": item.get("number", ""),
            "hours": (item.get("hours") or {}).get(locale) or (item.get("hours") or {}).get("en", ""),
            "region": (item.get("region") or {}).get(locale) or (item.get("region") or {}).get("en", ""),
            "demo": bool(item.get("demo", True)),
        })
    # ↓ 急救号码。
    emergency = []
    # ↓ 遍历。
    for item in RESOURCES.get("emergency", []):
        # ↓ 追加。
        emergency.append({
            "name": (item.get("name") or {}).get(locale) or (item.get("name") or {}).get("en", ""),
            "number": item.get("number", ""),
            "region": (item.get("region") or {}).get(locale) or (item.get("region") or {}).get("en", ""),
        })
    # ↓ 返回。
    return {
        "hotlines": hotlines,
        "emergency": emergency,
        "disclaimer": (RESOURCES.get("disclaimer") or {}).get(locale) or (RESOURCES.get("disclaimer") or {}).get("en",
                                                                                                                 ""),
        "dataset_note": ((RESOURCES.get("meta") or {}).get("note") or {}).get(locale) or "",
    }


def compose_reply(message: str, sentiment: dict, risk: dict, locale: str) -> tuple[str, dict]:
    """根据风险与主题生成回复，并返回可解释的生成元信息。

    安全优先：危机消息不进入普通模板流程，直接使用危机回应 + 热线。
    """
    # ↓ 免责声明。
    disclaimer = (DIALOGUE.get("disclaimer") or {}).get(locale) or (DIALOGUE.get("disclaimer") or {}).get("en", "")
    # ↓ 危机分支。
    if risk.get("crisis"):
        # ↓ 危机模板。
        template = (DIALOGUE.get("crisis_reply") or {}).get(locale) or (DIALOGUE.get("crisis_reply") or {}).get("en",
                                                                                                                "")
        # ↓ 把热线占位符替换成真实号码。
        reply = template.replace("{hotlines}", _hotline_text(locale, 4))
        # ↓ 返回。
        return reply, {"safety_mode": True, "topic": "crisis", "resources": _safety_resources(locale), "evidence": []}
    # ↓ 主题。
    topic = detect_topic(message)
    # ↓ 情感标签：决定使用“负向、积极还是中性”模板组。
    label = sentiment.get("label", "neutral")
    # ↓ 低风险 + 积极：使用积极模板，避免把好消息回应成危机。
    if risk.get("level") == "low" and label == "positive":
        # ↓ 积极反映。
        reflection = _pick_template("positive_reflection", "positive", message, locale)
        # ↓ 积极提问。
        question = _pick_template("positive_cbt", "positive", message, locale)
        # ↓ 不需要额外微技能。
        skill = None
        # ↓ 组装。
        parts = [_pick_opener(message, locale), (reflection or {}).get("text", ""), (question or {}).get("text", "")]
    # ↓ 低风险 + 中性：使用中性模板，保持日常对话感。
    elif risk.get("level") == "low" and label == "neutral":
        # ↓ 中性反映。
        reflection = _pick_template("neutral_reflection", "neutral", message, locale)
        # ↓ 中性提问。
        question = _pick_template("neutral_cbt", "neutral", message, locale)
        # ↓ 不需要微技能。
        skill = None
        # ↓ 组装。
        parts = [_pick_opener(message, locale), (reflection or {}).get("text", ""), (question or {}).get("text", "")]
    else:
        # ↓ 负向或中高风险：使用 CBT 反映与提问。
        reflection = _pick_template("reflection", topic, message, locale)
        # ↓ CBT 提问。
        question = _pick_template("cbt", topic, message, locale)
        # ↓ 微技能。
        skill = _pick_skill(message, locale)
        # ↓ 组装。
        parts = [_pick_opener(message, locale), (reflection or {}).get("text", ""), (question or {}).get("text", "")]
    # ↓ 中高风险加入求助提示。
    if risk.get("level") == "high":
        # ↓ 强提示。
        parts.append((DIALOGUE.get("high_note") or {}).get(locale) or (DIALOGUE.get("high_note") or {}).get("en", ""))
    elif risk.get("level") == "medium":
        # ↓ 中等提示。
        parts.append(
            (DIALOGUE.get("medium_note") or {}).get(locale) or (DIALOGUE.get("medium_note") or {}).get("en", ""))
    # ↓ 微技能前缀。
    if skill:
        # ↓ 英文/中文前缀。
        prefix = "A small experiment: " if locale == "en" else "一个小实验："
        # ↓ 追加。
        parts.append(prefix + skill.get("text", ""))
    # ↓ 收尾。
    parts.append(_pick_closing(message, locale))
    # ↓ 免责声明。
    parts.append(disclaimer)
    # ↓ 过滤空段落并拼接。
    reply = "\n\n".join([part for part in parts if part])
    # ↓ 资源仅在中高风险时返回。
    safety = _safety_resources(locale) if risk.get("level") in ("medium", "high") else None
    # ↓ 证据元信息。
    evidence = [
        {"kind": "reflection", "id": (reflection or {}).get("id", ""), "score": (reflection or {}).get("score", 0)},
        {"kind": "cbt", "id": (question or {}).get("id", ""), "score": (question or {}).get("score", 0)},
        {"kind": "skill", "id": (skill or {}).get("id", ""), "score": (skill or {}).get("score", 0)},
    ]
    # ↓ 返回。
    return reply, {
        "safety_mode": False,
        "topic": topic,
        "resources": safety,
        "evidence": evidence,
        "fluency": "char-3gram perplexity ranking",
    }


# ============================================================
# 五、数据库结构
# ============================================================

# ↓ 业务表：会话、消息、心情、告警。
SCHEMA = """
         -- ↓ 会话表：一次连续对话。
         CREATE TABLE IF NOT EXISTS mindcare_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 列表标题（第一条消息摘要）
             sentiment
             TEXT
             NOT
             NULL
             DEFAULT
             'neutral',     -- 最近一条用户消息的情感
             risk
             TEXT
             NOT
             NULL
             DEFAULT
             'low',         -- 最近一条用户消息的风险
             message_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 消息数量
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间（UTC ISO）
             updated_at
             TEXT
             NOT
             NULL           -- 最后更新时间
         );
-- ↓ 消息表：user / bot 两种角色。
         CREATE TABLE IF NOT EXISTS mindcare_messages
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             session_id
             INTEGER
             NOT
             NULL,          -- 所属会话
             user_id
             INTEGER
             NOT
             NULL,          -- 冗余用户，便于按用户统计
             role
             TEXT
             NOT
             NULL,          -- user / bot
             content
             TEXT
             NOT
             NULL,          -- 文本内容
             sentiment
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 情感标签（用户消息）
             risk
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 风险等级（用户消息/回复继承）
             meta_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析 JSON（概率、路径、证据）
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES mindcare_sessions
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 心情日记表。
         CREATE TABLE IF NOT EXISTS mindcare_moods
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             mood
             INTEGER
             NOT
             NULL,          -- 心情 1-10
             anxiety
             INTEGER
             NOT
             NULL,          -- 焦虑 1-10
             sleep_hours
             REAL
             NOT
             NULL
             DEFAULT
             7,             -- 睡眠小时
             tags
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 标签 JSON 数组
             note
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 备注
             created_at
             TEXT
             NOT
             NULL           -- 记录时间（UTC ISO）
         );
-- ↓ 风险告警表：管理员总览读取。
         CREATE TABLE IF NOT EXISTS mindcare_alerts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 触发用户
             session_id
             INTEGER
             NOT
             NULL,          -- 所在会话
             message_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 触发消息
             risk
             TEXT
             NOT
             NULL
             DEFAULT
             'high',        -- 风险等级
             trigger
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 触发文本（截断）
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'open',        -- open / acknowledged / resolved
             created_at
             TEXT
             NOT
             NULL           -- 时间
         );
-- ↓ 按用户与更新时间查询会话。
         CREATE INDEX IF NOT EXISTS idx_mindcare_sessions_user ON mindcare_sessions(user_id, updated_at DESC);
-- ↓ 按会话查询消息。
         CREATE INDEX IF NOT EXISTS idx_mindcare_messages_session ON mindcare_messages(session_id, id);
-- ↓ 按用户与时间查询心情。
         CREATE INDEX IF NOT EXISTS idx_mindcare_moods_user ON mindcare_moods(user_id, created_at DESC);
-- ↓ 按状态查询告警。
         CREATE INDEX IF NOT EXISTS idx_mindcare_alerts_status ON mindcare_alerts(status, id DESC); \
         """


def seed(conn) -> None:
    """创建业务表，并为 demo 用户写入演示会话、告警与心情记录（幂等）。"""
    # ↓ 建表与索引；IF NOT EXISTS 保证重复启动安全。
    conn.executescript(SCHEMA)
    # ↓ 提交建表。
    conn.commit()
    # ↓ 查找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户时只建表。
    if not demo:
        # ↓ 返回。
        return
    # ↓ demo 用户 ID。
    demo_id = int(demo[0])
    # ↓ 会话数量。
    session_count = conn.execute("SELECT COUNT(*) FROM mindcare_sessions WHERE user_id=?", (demo_id,)).fetchone()[0]
    # ↓ 为空才插入演示会话。
    if not session_count:
        # ↓ 两条演示：一条中风险学业焦虑，一条高风险危机（带告警）。
        demos = [
            ("Thesis defense nerves", "I've been feeling anxious about my thesis defense and I cannot sleep."),
            ("Safety check-in (demo)", "There are days I feel like I don't want to be here anymore."),
        ]
        # ↓ 逐条。
        for title, text in demos:
            # ↓ 分析情感。
            sentiment = analyze_sentiment(text)
            # ↓ 分析风险。
            risk = analyze_risk(text)
            # ↓ 生成回复。
            reply, meta = compose_reply(text, sentiment, risk, "en")
            # ↓ 插入会话。
            cur = conn.execute(
                "INSERT INTO mindcare_sessions(user_id, title, sentiment, risk, message_count, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                (demo_id, title, sentiment["label"], risk["level"], 2, db.now_iso(), db.now_iso()),
            )
            # ↓ 会话 ID。
            sid = int(cur.lastrowid)
            # ↓ 插入用户消息。
            msg_cur = conn.execute(
                "INSERT INTO mindcare_messages(session_id, user_id, role, content, sentiment, risk, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (sid, demo_id, "user", text, sentiment["label"], risk["level"],
                 json.dumps({"sentiment": sentiment, "risk": risk}, ensure_ascii=False), db.now_iso()),
            )
            # ↓ 用户消息 ID。
            mid = int(msg_cur.lastrowid)
            # ↓ 插入机器人回复。
            conn.execute(
                "INSERT INTO mindcare_messages(session_id, user_id, role, content, sentiment, risk, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (sid, demo_id, "bot", reply, "", risk["level"],
                 json.dumps({"kind": "reply", "meta": meta}, ensure_ascii=False), db.now_iso()),
            )
            # ↓ 高风险写入告警。
            if risk["level"] == "high":
                # ↓ 插入。
                conn.execute(
                    "INSERT INTO mindcare_alerts(user_id, session_id, message_id, risk, trigger, status, created_at) VALUES(?,?,?,?,?,?,?)",
                    (demo_id, sid, mid, "high", text[:300], "open", db.now_iso()),
                )
    # ↓ 心情记录数量。
    mood_count = conn.execute("SELECT COUNT(*) FROM mindcare_moods WHERE user_id=?", (demo_id,)).fetchone()[0]
    # ↓ 为空才插入演示心情。
    if not mood_count:
        # ↓ 当前 UTC 时间。
        now = datetime.now(timezone.utc)
        # ↓ 逐条种子。
        for entry in MOOD_SEED.get("entries", []):
            # ↓ 相对天数。
            days_ago = int(entry.get("days_ago", 0))
            # ↓ 计算日期，固定在 20:00 UTC 便于按天聚合。
            stamp = (now - timedelta(days=days_ago)).replace(hour=20, minute=0, second=0, microsecond=0)
            # ↓ 插入。
            conn.execute(
                "INSERT INTO mindcare_moods(user_id, mood, anxiety, sleep_hours, tags, note, created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    demo_id,
                    max(1, min(10, int(entry.get("mood", 5)))),
                    max(1, min(10, int(entry.get("anxiety", 5)))),
                    max(0.0, min(24.0, float(entry.get("sleep", 7)))),
                    json.dumps(entry.get("tags", []), ensure_ascii=False),
                    str(entry.get("note", ""))[:500],
                    stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                ),
            )
    # ↓ 提交所有演示数据。
    conn.commit()


# ============================================================
# 六、权限与序列化辅助
# ============================================================

def _owned_session(session_id: int, allow_admin: bool = False) -> dict | None:
    """读取会话并校验归属。

    普通用户只能访问自己的会话；allow_admin=True 时管理员可以查看任意会话，
    用于管理端排查看守告警。聊天接口始终 allow_admin=False，避免管理员“扮演”他人。
    """
    # ↓ 按主键查询。
    row = db.query("SELECT * FROM mindcare_sessions WHERE id = ?", (session_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 自己的会话直接放行。
    if int(row["user_id"]) == int(g.user["id"]):
        return row
    # ↓ 管理员且允许时放行。
    if allow_admin and g.user["role"] == "admin":
        return row
    # ↓ 其它情况视为不存在，避免泄露会话是否存在。
    return None


def _parse_json(text: str) -> dict:
    """安全解析 JSON 字段。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        return json.loads(text or "{}")
    except Exception:
        # ↓ 失败返回空字典。
        return {}


def _session_payload(row: dict) -> dict:
    """会话行的前端结构。"""
    # ↓ 返回。
    return {
        "id": row["id"],
        "title": row["title"],
        "sentiment": row["sentiment"],
        "sentiment_label": SENTIMENT_LABELS.get(row["sentiment"], {"en": row["sentiment"], "zh": row["sentiment"]}),
        "risk": row["risk"],
        "risk_label": RISK_LABELS.get(row["risk"], {"en": row["risk"], "zh": row["risk"]}),
        "message_count": row["message_count"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _message_payload(row: dict) -> dict:
    """消息行的前端结构。"""
    # ↓ 解析元信息。
    meta = _parse_json(row.get("meta_json", "{}"))
    # ↓ 返回。
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "sentiment": row["sentiment"],
        "sentiment_label": SENTIMENT_LABELS.get(row["sentiment"], {"en": row["sentiment"], "zh": row["sentiment"]}) if
        row["sentiment"] else None,
        "risk": row["risk"],
        "risk_label": RISK_LABELS.get(row["risk"], {"en": row["risk"], "zh": row["risk"]}) if row["risk"] else None,
        "meta": meta,
        "created_at": row["created_at"],
    }


def _mood_payload(row: dict) -> dict:
    """心情行的前端结构。"""
    # ↓ 解析标签。
    tags = _parse_json(row.get("tags", "[]"))
    # ↓ 如果解析成字典（异常数据），转为空列表。
    if not isinstance(tags, list):
        tags = []
    # ↓ 返回。
    return {
        "id": row["id"],
        "mood": row["mood"],
        "anxiety": row["anxiety"],
        "sleep_hours": row["sleep_hours"],
        "tags": tags,
        "note": row["note"],
        "created_at": row["created_at"],
    }


# ============================================================
# 七、接口：聊天与会话
# ============================================================

@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：算法、样本量、准确率与类别，供前端展示。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "trained_at": MODEL_META.get("trained_at", ""),
        "dataset": MODEL_META.get("dataset", {}),
        "classes": MODEL_META.get("classes", {}),
        "metrics": MODEL_META.get("metrics", {}),
        "sentiment": {
            "algorithm": SVM_MODEL.get("method", "linear SVM"),
            "accuracy": SVM_MODEL.get("accuracy", 0),
            "features": len(VECTORIZER.get("feature_names", [])),
            "vocabulary": len(TOKENS),
        },
        "naive_bayes": {
            "algorithm": NB_MODEL.get("method", "multinomial naive Bayes"),
            "accuracy": NB_MODEL.get("accuracy", 0),
            "vocabulary": NB_MODEL.get("vocab_size", len(TOKENS)),
        },
        "risk": {
            "algorithm": RISK_MODEL.get("method", "CART decision tree"),
            "accuracy": RISK_MODEL.get("accuracy", 0),
            "features": len(RISK_MODEL.get("features", [])),
        },
    })


@bp.post("/chat")
@login_required
def chat():
    """发送一条消息：分析情感/风险，生成共情回复，必要时写入告警。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 文本内容，限制长度防止拖慢模型。
    message = str(data.get("message", "")).strip()[:4000]
    # ↓ 界面语言。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 空消息拒绝。
    if not message:
        return jsonify({"ok": False, "error": "empty", "message": "Please write something first."}), 400
    # ↓ 会话 ID（0 表示新会话）。
    try:
        session_id = int(data.get("session_id") or 0)
    except Exception:
        session_id = 0
    # ↓ 已有会话时校验归属（不允许管理员替他人聊天）。
    if session_id:
        # ↓ 查询。
        row = _owned_session(session_id, allow_admin=False)
        # ↓ 不存在或无权。
        if not row:
            return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    else:
        # ↓ 新会话：用首条消息生成标题。
        title = message[:60]
        # ↓ 插入占位会话，情感/风险稍后更新。
        session_id = db.execute(
            "INSERT INTO mindcare_sessions(user_id, title, sentiment, risk, message_count, created_at, updated_at) VALUES(?,?,?,?,0,?,?)",
            (g.user["id"], title, "neutral", "low", db.now_iso(), db.now_iso()),
        )
        # ↓ 读取新会话行。
        row = db.query("SELECT * FROM mindcare_sessions WHERE id = ?", (session_id,), one=True)
    # ↓ 情感分析。
    sentiment = analyze_sentiment(message)
    # ↓ 风险分析。
    risk = analyze_risk(message)
    # ↓ 生成回复。
    reply, meta = compose_reply(message, sentiment, risk, locale)
    # ↓ 用户消息元信息。
    user_meta = {"sentiment": sentiment, "risk": risk, "topic": meta.get("topic", "general")}
    # ↓ 写入用户消息。
    message_id = db.execute(
        "INSERT INTO mindcare_messages(session_id, user_id, role, content, sentiment, risk, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (session_id, g.user["id"], "user", message, sentiment["label"], risk["level"],
         json.dumps(user_meta, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 告警 ID。
    alert_id = 0
    # ↓ 高风险写入告警。
    if risk["level"] == "high":
        # ↓ 插入。
        alert_id = db.execute(
            "INSERT INTO mindcare_alerts(user_id, session_id, message_id, risk, trigger, status, created_at) VALUES(?,?,?,?,?,?,?)",
            (g.user["id"], session_id, message_id, "high", message[:300], "open", db.now_iso()),
        )
    # ↓ 机器人消息元信息。
    bot_meta = {"kind": "reply", "safety_mode": meta.get("safety_mode", False), "topic": meta.get("topic", "general"),
                "alert_id": alert_id, "evidence": meta.get("evidence", []), "fluency": meta.get("fluency", "")}
    # ↓ 写入机器人回复，risk 继承本轮等级，便于会话列表直接显示。
    db.execute(
        "INSERT INTO mindcare_messages(session_id, user_id, role, content, sentiment, risk, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (session_id, g.user["id"], "bot", reply, "", risk["level"], json.dumps(bot_meta, ensure_ascii=False),
         db.now_iso()),
    )
    # ↓ 更新会话摘要。
    db.execute(
        "UPDATE mindcare_sessions SET sentiment=?, risk=?, message_count=message_count+2, updated_at=? WHERE id=?",
        (sentiment["label"], risk["level"], db.now_iso(), session_id),
    )
    # ↓ 审计：只记录等级与会话，不记录敏感原文。
    db.write_audit("mindcare.chat",
                   "session=" + str(session_id) + " risk=" + risk["level"] + " sentiment=" + sentiment["label"])
    # ↓ 返回完整结果。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "reply": reply,
        "sentiment": sentiment,
        "risk": risk,
        "crisis": risk["crisis"],
        "alert_id": alert_id,
        "safety_resources": meta.get("resources"),
        "evidence": meta.get("evidence", []),
        "topic": meta.get("topic", "general"),
        "disclaimer": (DIALOGUE.get("disclaimer") or {}).get(locale) or (DIALOGUE.get("disclaimer") or {}).get("en",
                                                                                                               ""),
        "message_id": message_id,
    })


@bp.get("/sessions")
@login_required
def list_sessions():
    """列出当前用户的会话；管理员可加 all=1 查看全部。"""
    # ↓ 管理员查看全部。
    if g.user["role"] == "admin" and request.args.get("all") == "1":
        # ↓ 全部会话。
        rows = db.query("SELECT * FROM mindcare_sessions ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 自己的会话。
        rows = db.query("SELECT * FROM mindcare_sessions WHERE user_id=? ORDER BY updated_at DESC LIMIT 100",
                        (g.user["id"],))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_session_payload(row) for row in rows]})


@bp.get("/sessions/<int:session_id>")
@login_required
def get_session(session_id: int):
    """返回会话详情与全部消息。"""
    # ↓ 校验归属；管理员可查看。
    row = _owned_session(session_id, allow_admin=True)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 消息列表。
    messages = db.query("SELECT * FROM mindcare_messages WHERE session_id=? ORDER BY id", (session_id,))
    # ↓ 返回。
    return jsonify(
        {"ok": True, "session": _session_payload(row), "messages": [_message_payload(item) for item in messages]})


@bp.delete("/sessions/<int:session_id>")
@login_required
def delete_session(session_id: int):
    """删除会话及其消息与关联告警。"""
    # ↓ 校验归属；管理员可删除。
    row = _owned_session(session_id, allow_admin=True)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除消息。
    db.execute("DELETE FROM mindcare_messages WHERE session_id=?", (session_id,))
    # ↓ 删除告警。
    db.execute("DELETE FROM mindcare_alerts WHERE session_id=?", (session_id,))
    # ↓ 删除会话。
    db.execute("DELETE FROM mindcare_sessions WHERE id=?", (session_id,))
    # ↓ 审计。
    db.write_audit("mindcare.session_delete", "session=" + str(session_id))
    # ↓ 返回。
    return jsonify({"ok": True})


# ============================================================
# 八、接口：心情日记与趋势
# ============================================================

def _clamp_int(value, low: int, high: int, default: int) -> int:
    """把输入夹到整数区间；非法输入返回默认值。"""
    # ↓ try 包裹类型转换。
    try:
        # ↓ 转整数。
        number = int(round(float(value)))
    except Exception:
        # ↓ 失败用默认值。
        return default
    # ↓ 夹紧。
    return max(low, min(high, number))


@bp.post("/moods")
@login_required
def add_mood():
    """新增一条心情记录。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 心情 1-10。
    mood = _clamp_int(data.get("mood"), 1, 10, 5)
    # ↓ 焦虑 1-10。
    anxiety = _clamp_int(data.get("anxiety"), 1, 10, 5)
    # ↓ 睡眠小时 0-24。
    try:
        # ↓ 转浮点。
        sleep_hours = float(data.get("sleep_hours", 7) or 7)
    except Exception:
        # ↓ 默认 7。
        sleep_hours = 7.0
    # ↓ 夹紧。
    sleep_hours = max(0.0, min(24.0, sleep_hours))
    # ↓ 标签：只接受字符串列表，去重并限制 8 个。
    raw_tags = data.get("tags") or []
    # ↓ 清洗。
    tags = []
    # ↓ 遍历。
    if isinstance(raw_tags, list):
        # ↓ 逐个。
        for tag in raw_tags:
            # ↓ 转字符串。
            text = str(tag).strip()[:24]
            # ↓ 非空且未重复。
            if text and text not in tags:
                tags.append(text)
    # ↓ 截断。
    tags = tags[:8]
    # ↓ 备注。
    note = str(data.get("note", "")).strip()[:500]
    # ↓ 插入。
    mood_id = db.execute(
        "INSERT INTO mindcare_moods(user_id, mood, anxiety, sleep_hours, tags, note, created_at) VALUES(?,?,?,?,?,?,?)",
        (g.user["id"], mood, anxiety, sleep_hours, json.dumps(tags, ensure_ascii=False), note, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("mindcare.mood_add", "mood=" + str(mood) + " anxiety=" + str(anxiety))
    # ↓ 返回。
    return jsonify({"ok": True, "id": mood_id, "message": "Saved."})


@bp.get("/moods")
@login_required
def list_moods():
    """列出最近的心情记录。"""
    # ↓ 限制条数。
    limit = _clamp_int(request.args.get("limit", 50), 1, 200, 50)
    # ↓ 查询。
    rows = db.query("SELECT * FROM mindcare_moods WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT ?",
                    (g.user["id"], limit))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_mood_payload(row) for row in rows]})


@bp.get("/moods/trend")
@login_required
def mood_trend():
    """返回按天聚合的心情趋势、移动平均、线性斜率与分布。"""
    # ↓ 天数 7-90。
    days = _clamp_int(request.args.get("days", 30), 7, 90, 30)
    # ↓ 截止日期：包含今天在内的 days 天。
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days - 1)).strftime("%Y-%m-%dT00:00:00Z")
    # ↓ SQL 按天聚合；substr 取 ISO 字符串前 10 位即日期。
    rows = db.query(
        "SELECT substr(created_at,1,10) AS day, "
        "ROUND(AVG(mood),2) AS mood, ROUND(AVG(anxiety),2) AS anxiety, "
        "ROUND(AVG(sleep_hours),2) AS sleep, COUNT(*) AS count "
        "FROM mindcare_moods WHERE user_id=? AND created_at>=? "
        "GROUP BY day ORDER BY day",
        (g.user["id"], cutoff),
    )
    # ↓ 转前端结构。
    points = [{
        "date": row["day"],
        "mood": float(row["mood"] or 0),
        "anxiety": float(row["anxiety"] or 0),
        "sleep": float(row["sleep"] or 0),
        "count": int(row["count"] or 0),
    } for row in rows]
    # ↓ 移动平均（窗口 3）：平滑短期波动。
    ma = []
    # ↓ 有数据才计算。
    if points:
        # ↓ 复用平台实现。
        smooth = ml.moving_average([point["mood"] for point in points], window=3)
        # ↓ 转列表并四舍五入。
        ma = [round(float(value), 2) for value in smooth]
    # ↓ 线性趋势：斜率为正表示心情在改善。
    slope = 0.0
    # ↓ 至少两个点才有意义。
    if len(points) >= 2:
        # ↓ 复用平台实现。
        slope = float(ml.linear_trend([point["mood"] for point in points])[0])
    # ↓ 分布：低 1-4、中 5-7、高 8-10。
    distribution = {"low": 0, "mid": 0, "high": 0}
    # ↓ 遍历点。
    for point in points:
        # ↓ 判断区间。
        if point["mood"] <= 4:
            # ↓ 低。
            distribution["low"] += point["count"]
        elif point["mood"] <= 7:
            # ↓ 中。
            distribution["mid"] += point["count"]
        else:
            # ↓ 高。
            distribution["high"] += point["count"]
    # ↓ 平均值。
    average = {
        "mood": round(float(np.mean([point["mood"] for point in points])), 2) if points else 0,
        "anxiety": round(float(np.mean([point["anxiety"] for point in points])), 2) if points else 0,
        "sleep": round(float(np.mean([point["sleep"] for point in points])), 2) if points else 0,
    }
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "days": days,
        "points": points,
        "moving_average": ma,
        "trend_slope": round(slope, 4),
        "distribution": distribution,
        "average": average,
    })


# ============================================================
# 九、接口：练习、资源、统计与隐私
# ============================================================

@bp.get("/exercises")
@login_required
def exercises():
    """返回全部接地练习。"""
    # ↓ 返回。
    return jsonify({"ok": True, "items": EXERCISE_FILE.get("exercises", [])})


@bp.get("/resources")
@login_required
def resources():
    """返回资源目录、隐私说明、模型卡片与练习数量。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "resources": RESOURCES,
        "privacy": RESOURCES.get("privacy", {}),
        "disclaimer": RESOURCES.get("disclaimer", {}),
        "meta": RESOURCES.get("meta", {}),
        "hotlines": RESOURCES.get("hotlines", []),
        "emergency": RESOURCES.get("emergency", []),
        "self_help": RESOURCES.get("self_help", []),
        "campus": RESOURCES.get("campus", []),
        "exercises_count": len(EXERCISE_FILE.get("exercises", [])),
        "model": {
            "trained_at": MODEL_META.get("trained_at", ""),
            "dataset": MODEL_META.get("dataset", {}),
            "metrics": MODEL_META.get("metrics", {}),
        },
    })


def _streak_days(days: list[str]) -> int:
    """计算连续记录天数：从今天（或昨天）向前数连续存在记录的日期。"""
    # ↓ 去重集合。
    day_set = set(days)
    # ↓ 空返回 0。
    if not day_set:
        return 0
    # ↓ 今天（UTC）。
    cursor = datetime.now(timezone.utc).date()
    # ↓ 如果今天没有记录，从昨天开始数，避免早上还没记录就把连续天数归零。
    if cursor.isoformat() not in day_set:
        cursor = cursor - timedelta(days=1)
    # ↓ 计数。
    count = 0
    # ↓ 向前推进。
    while cursor.isoformat() in day_set:
        # ↓ 加一。
        count += 1
        # ↓ 前一天。
        cursor = cursor - timedelta(days=1)
    # ↓ 返回。
    return count


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的 MindCare 使用统计。"""
    # ↓ 会话数。
    sessions = db.query("SELECT COUNT(*) AS c FROM mindcare_sessions WHERE user_id=?", (g.user["id"],), one=True)["c"]
    # ↓ 消息数。
    messages = db.query("SELECT COUNT(*) AS c FROM mindcare_messages WHERE user_id=?", (g.user["id"],), one=True)["c"]
    # ↓ 心情记录数。
    moods = db.query("SELECT COUNT(*) AS c FROM mindcare_moods WHERE user_id=?", (g.user["id"],), one=True)["c"]
    # ↓ 平均心情/焦虑/睡眠。
    averages = db.query(
        "SELECT ROUND(AVG(mood),2) AS mood, ROUND(AVG(anxiety),2) AS anxiety, ROUND(AVG(sleep_hours),2) AS sleep FROM mindcare_moods WHERE user_id=?",
        (g.user["id"],), one=True,
    )
    # ↓ 风险分布（只统计用户消息）。
    risk_rows = db.query(
        "SELECT risk, COUNT(*) AS c FROM mindcare_messages WHERE user_id=? AND role='user' AND risk<>'' GROUP BY risk",
        (g.user["id"],),
    )
    # ↓ 转为字典。
    risk_distribution = {row["risk"]: int(row["c"]) for row in risk_rows}
    # ↓ 未处理告警数。
    open_alerts = \
        db.query("SELECT COUNT(*) AS c FROM mindcare_alerts WHERE user_id=? AND status='open'", (g.user["id"],),
                 one=True)[
            "c"]
    # ↓ 心情日期列表（去重）。
    day_rows = db.query("SELECT DISTINCT substr(created_at,1,10) AS day FROM mindcare_moods WHERE user_id=?",
                        (g.user["id"],))
    # ↓ 日期列表。
    days = [row["day"] for row in day_rows if row["day"]]
    # ↓ 标签统计。
    tag_rows = db.query("SELECT tags FROM mindcare_moods WHERE user_id=?", (g.user["id"],))
    # ↓ 计数器。
    tag_counts = Counter()
    # ↓ 逐条解析。
    for row in tag_rows:
        # ↓ 解析 JSON。
        tags = _parse_json(row["tags"])
        # ↓ 只处理列表。
        if isinstance(tags, list):
            # ↓ 计数。
            for tag in tags:
                # ↓ 累加。
                tag_counts[str(tag)] += 1
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "sessions": int(sessions or 0),
        "messages": int(messages or 0),
        "moods": int(moods or 0),
        "open_alerts": int(open_alerts or 0),
        "average": {
            "mood": float(averages["mood"] or 0) if averages else 0,
            "anxiety": float(averages["anxiety"] or 0) if averages else 0,
            "sleep": float(averages["sleep"] or 0) if averages else 0,
        },
        "risk_distribution": risk_distribution,
        "streak_days": _streak_days(days),
        "top_tags": [{"tag": tag, "count": count} for tag, count in tag_counts.most_common(6)],
        "model": MODEL_META.get("metrics", {}),
    })


@bp.delete("/mydata")
@login_required
def delete_my_data():
    """删除当前用户创建的全部 MindCare 数据（隐私控制）。"""
    # ↓ 先取出会话 ID。
    session_rows = db.query("SELECT id FROM mindcare_sessions WHERE user_id=?", (g.user["id"],))
    # ↓ 逐个删除消息与告警。
    for row in session_rows:
        # ↓ 删除消息。
        db.execute("DELETE FROM mindcare_messages WHERE session_id=?", (row["id"],))
        # ↓ 删除告警。
        db.execute("DELETE FROM mindcare_alerts WHERE session_id=?", (row["id"],))
    # ↓ 删除会话。
    db.execute("DELETE FROM mindcare_sessions WHERE user_id=?", (g.user["id"],))
    # ↓ 删除心情。
    db.execute("DELETE FROM mindcare_moods WHERE user_id=?", (g.user["id"],))
    # ↓ 删除遗留告警（例如会话已被单独删除）。
    db.execute("DELETE FROM mindcare_alerts WHERE user_id=?", (g.user["id"],))
    # ↓ 审计。
    db.write_audit("mindcare.data_delete", "sessions=" + str(len(session_rows)))
    # ↓ 返回。
    return jsonify({"ok": True, "deleted_sessions": len(session_rows)})


# ============================================================
# 十、接口：管理员安全总览
# ============================================================

@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理员安全总览：告警、风险分布与使用量。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 最近 100 条告警，附带用户名。
    alerts = db.query(
        "SELECT a.id, a.user_id, a.session_id, a.message_id, a.risk, a.trigger, a.status, a.created_at, u.username "
        "FROM mindcare_alerts a JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 100"
    )
    # ↓ 风险分布。
    risk_rows = db.query(
        "SELECT risk, COUNT(*) AS c FROM mindcare_messages WHERE role='user' AND risk<>'' GROUP BY risk")
    # ↓ 总会话。
    sessions = db.query("SELECT COUNT(*) AS c FROM mindcare_sessions", one=True)["c"]
    # ↓ 总消息。
    messages = db.query("SELECT COUNT(*) AS c FROM mindcare_messages", one=True)["c"]
    # ↓ 心情记录。
    moods = db.query("SELECT COUNT(*) AS c FROM mindcare_moods", one=True)["c"]
    # ↓ 活跃用户（有会话或心情）。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM mindcare_sessions", one=True)["c"]
    # ↓ 未处理告警。
    open_alerts = db.query("SELECT COUNT(*) AS c FROM mindcare_alerts WHERE status='open'", one=True)["c"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "alerts": alerts,
        "risk_distribution": {row["risk"]: int(row["c"]) for row in risk_rows},
        "totals": {
            "sessions": int(sessions or 0),
            "messages": int(messages or 0),
            "moods": int(moods or 0),
            "active_users": int(users or 0),
            "open_alerts": int(open_alerts or 0),
        },
    })


@bp.patch("/admin/alerts/<int:alert_id>")
@login_required
def update_alert(alert_id: int):
    """管理员更新告警状态（open / acknowledged / resolved）。"""
    # ↓ 权限检查。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 状态白名单。
    status = str(data.get("status", "acknowledged"))
    # ↓ 非法状态。
    if status not in ("open", "acknowledged", "resolved"):
        return jsonify({"ok": False, "error": "bad_status", "message": "Unsupported status."}), 400
    # ↓ 更新。
    db.execute("UPDATE mindcare_alerts SET status=? WHERE id=?", (status, alert_id))
    # ↓ 审计。
    db.write_audit("mindcare.alert_update", "alert=" + str(alert_id) + " status=" + status)
    # ↓ 返回。
    return jsonify({"ok": True, "status": status})


# ============================================================
# 十一、注册蓝图
# ============================================================

def register(app) -> None:
    """把业务蓝图挂到 Flask 应用。"""
    # ↓ 注册。
    app.register_blueprint(bp)
