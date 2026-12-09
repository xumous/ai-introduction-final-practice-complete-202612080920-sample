# -*- coding: utf-8 -*-
# ↑ 编码声明：本模块包含大量中文注释与中英双语文本，必须使用 UTF-8。

"""
domain.py —— AI 辩论队队友（DebateMate）的业务后端。

核心能力与数据流：
1. 论点知识图谱：把 arguments.json 中的主张、证据（corpus.json）、攻击关系建成图；
2. 论点强度模型：加载 ml/train_debate.py 训练好的 Ridge 系数，给每条主张打 0-1 分；
3. 构建立论稿：按“定义—框架—论点—预防性反驳—总结”生成双边双语演讲稿；
4. 攻击推演：在论点图上运行“极小极大 + α-β 剪枝”，找出对手最强的攻击线；
5. 策略规划：用 MCTS（UCT）从当前局面进行多轮重新规划，给出我方应对序列；
6. 反驳评分：用 TF-IDF 相关性、证据密度、清晰度、正面交锋度与谬误检测给用户打分；
7. 对练与评分卡：逐轮记录用户与 AI 的交锋，汇总为可解释的评分卡；
8. 历史、统计、模型信息与管理端总览，全部带归属校验与审计日志。

所有接口都挂在 /api/domain 下；除管理端总览外均要求登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读取种子 JSON、解析会话内容、写入评分卡。
import math  # ↑ 计算余弦相似度、对数与无穷大。
import os  # ↑ 拼接资源路径。
import random  # ↑ MCTS 模拟与确定性随机数。
import re  # ↑ 谬误模式匹配、证据编号识别。
from collections import Counter  # ↑ 统计词频，复现 TF-IDF。
from typing import Any  # ↑ 类型提示，帮助阅读复杂返回值。

import numpy as np  # ↑ 特征向量、余弦相似度与矩阵运算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户与请求对象。

from . import config, db  # ↑ 路径常量与数据访问层。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import search  # ↑ 平台已验证的 MCTS 实现。
from .core.logic import KnowledgeGraph  # ↑ 知识图谱数据结构。
from .core.nlp import tokenize  # ↑ 中英混合分词，保证检索口径一致。

# ↓ 业务蓝图：所有接口以 /api/domain 开头，避免与平台接口冲突。
bp = Blueprint("debate", __name__, url_prefix="/api/domain")


# ============================================================
# 一、种子数据加载
# ============================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。

    为什么在模块导入期读取：
    - 这些知识库是只读资源，启动后不会变化；
    - 提前加载并建图，可以把请求延迟降到最低；
    - 出错时降级为空结构，页面会显示空状态而不是 500。
    """
    # ↓ 用 try 包住所有 IO 与解析异常。
    try:
        # ↓ UTF-8 打开，确保中文与特殊符号正确。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析 JSON 并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回调用方给出的默认值。
        return default


# ↓ 辩题文档。
MOTIONS_DOC = _load_json(os.path.join(config.SEED_DIR, "motions.json"), {"motions": []})
# ↑ 完整结构保留，便于统计版本与备注。
MOTIONS = MOTIONS_DOC.get("motions", []) or []
# ↑ 列表形式便于前端遍历。
MOTION_BY_ID = {motion["id"]: motion for motion in MOTIONS}
# ↑ id -> 辩题，O(1) 查询。

# ↓ 论点文档。
ARGUMENTS_DOC = _load_json(os.path.join(config.SEED_DIR, "arguments.json"), {"arguments": []})
# ↑ 原始结构。
ARGUMENTS = ARGUMENTS_DOC.get("arguments", []) or []
# ↑ 论点列表。
ARG_BY_ID = {arg["id"]: arg for arg in ARGUMENTS}
# ↑ id -> 论点。

# ↓ 证据语料。
CORPUS_DOC = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"documents": []})
# ↑ 原始结构。
CORPUS = CORPUS_DOC.get("documents", []) or []
# ↑ 证据列表。
CORPUS_BY_ID = {doc["id"]: doc for doc in CORPUS}
# ↑ id -> 证据。

# ↓ 预写反驳库。
REBUTTALS_DOC = _load_json(os.path.join(config.SEED_DIR, "rebuttals.json"), {"rebuttals": []})
# ↑ 原始结构。
REBUTTALS = REBUTTALS_DOC.get("rebuttals", []) or []
# ↑ 反驳列表。
REBUTTAL_BY_PAIR = {(item.get("against"), item.get("argument")): item for item in REBUTTALS}
# ↑ (被攻击论点, 我方回应论点) -> 反驳文本，用于博弈边与建议回复。

# ↓ 谬误目录。
FALLACIES_DOC = _load_json(os.path.join(config.SEED_DIR, "fallacies.json"), {"fallacies": []})
# ↑ 原始结构。
FALLACIES = FALLACIES_DOC.get("fallacies", []) or []
# ↑ 谬误列表。
for _fallacy in FALLACIES:
    # ↓ 预编译正则：避免每次评分都重新编译，提高响应速度。
    _fallacy["_patterns"] = [re.compile(pattern, re.IGNORECASE) for pattern in (_fallacy.get("patterns") or [])]
# ↑ 循环在模块导入时执行一次，复杂度 O(谬误数 × 模式数)。

# ↓ 训练得到的强度模型。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "debate_strength.json"), {})
# ↑ 缺失时为空字典，下面会启用规则公式降级。
MODEL_FEATURES = MODEL.get("features", [])
# ↑ 特征名，仅用于展示与一致性检查。
RIDGE_COEF = np.asarray(MODEL.get("ridge", {}).get("coef", []), dtype=np.float64) if MODEL else np.asarray([],
                                                                                                           dtype=np.float64)
# ↑ 岭回归系数；为空时长度 0，推理走降级分支。
RIDGE_INTERCEPT = float(MODEL.get("ridge", {}).get("intercept", 0.0)) if MODEL else 0.0
# ↑ 截距。
MODEL_METRICS = MODEL.get("metrics", {}) if MODEL else {}
# ↑ 指标字典，供模型信息接口展示。
GAME_WEIGHTS = MODEL.get("game_eval", {}) if MODEL else {}
# ↑ 博弈评估权重；缺失时使用下面默认值。
if not GAME_WEIGHTS:
    # ↓ 默认权重与训练脚本保持一致。
    GAME_WEIGHTS = {
        "evidence_weight": 0.34,
        "specificity_weight": 0.20,
        "relevance_weight": 0.20,
        "impact_weight": 0.16,
        "fallacy_penalty": 0.30,
        "depth_decay": 0.06,
        "initiative_bonus": 0.04,
    }

# ↓ 预计算的 TF-IDF / LSA 索引。
TFIDF_MODEL = _load_json(os.path.join(config.MODEL_DIR, "debate_tfidf.json"), {})


# ============================================================
# 二、论点强度模型
# ============================================================

def _norm(value: float, cap: float) -> float:
    """把计数特征归一化到 0-1，与训练脚本完全一致。"""
    # ↓ 防御除零。
    if cap <= 0:
        # ↓ 非法容量返回 0。
        return 0.0
    # ↓ 线性缩放并截断。
    return max(0.0, min(1.0, float(value) / float(cap)))


def _feature_vector(arg: dict) -> list[float]:
    """把一条论点转为 13 维特征；顺序必须与 ml/train_debate.py 完全一致。"""
    # ↓ 证据列表。
    evidence = arg.get("evidence", []) or []
    # ↓ 来源集合。
    sources = set()
    # ↓ 遍历证据。
    for cid in evidence:
        # ↓ 查语料。
        doc = CORPUS_BY_ID.get(cid)
        # ↓ 存在则记录来源。
        if doc:
            # ↓ 来源字符串。
            sources.add(str(doc.get("source", "")))
    # ↓ 主张文本：中英文都检查数字。
    claim = str(arg.get("claim_en", "")) + " " + str(arg.get("claim_zh", ""))
    # ↓ 是否包含数字或百分号。
    has_number = 1.0 if any(ch.isdigit() for ch in claim) or "%" in claim else 0.0
    # ↓ 词数。
    words = tokenize(claim)
    # ↓ 类型。
    arg_type = str(arg.get("type", "fact"))
    # ↓ 返回特征向量。
    return [
        _norm(len(evidence), 3.0),
        _norm(len(sources), 3.0),
        float(arg.get("specificity", 0.0)),
        float(arg.get("relevance", 0.0)),
        float(arg.get("clarity", 0.0)),
        float(arg.get("impact", 0.0)),
        _norm(len(arg.get("fallacies", []) or []), 3.0),
        has_number,
        _norm(len(words), 32.0),
        _norm(len(arg.get("attacks", []) or []), 3.0),
        1.0 if arg_type == "fact" else 0.0,
        1.0 if arg_type == "value" else 0.0,
        1.0 if arg_type == "policy" else 0.0,
    ]


def _fallback_strength(features: list[float]) -> float:
    """模型文件缺失时的规则降级：仍能给出合理分数，而不是让应用崩溃。"""
    # ↓ 与训练标签公式近似，但把谬误惩罚单独保留。
    score = (
            0.26 * features[0]
            + 0.08 * features[1]
            + 0.20 * features[2]
            + 0.18 * features[3]
            + 0.10 * features[4]
            + 0.14 * features[5]
            - 0.24 * features[6]
            + 0.04 * features[7]
    )
    # ↓ 截断。
    return max(0.05, min(0.98, score))


def _predict_strength(arg: dict) -> float:
    """用岭回归预测论点强度；失败时退回规则公式。"""
    # ↓ 特征。
    features = _feature_vector(arg)
    # ↓ 模型可用性检查：系数长度必须与特征数一致。
    if RIDGE_COEF.size == len(features):
        # ↓ 线性组合。
        value = float(np.asarray(features, dtype=np.float64) @ RIDGE_COEF + RIDGE_INTERCEPT)
        # ↓ 截断到训练时约定的范围。
        return max(0.05, min(0.98, value))
    # ↓ 降级。
    return _fallback_strength(features)


# ↓ 模块级强度缓存：48 条论点只算一次，所有请求复用。
ARG_STRENGTH = {arg["id"]: _predict_strength(arg) for arg in ARGUMENTS}


def _strength(arg_id: str) -> float:
    """读取论点强度，未知 id 返回中性 0.5。"""
    # ↓ 字典 get + 默认值。
    return float(ARG_STRENGTH.get(arg_id, 0.5))


def _arg_brief(arg_id: str) -> dict:
    """返回前端需要的论点摘要，避免暴露整份 JSON。"""
    # ↓ 查论点。
    arg = ARG_BY_ID.get(arg_id, {})
    # ↓ 组装。
    return {
        "id": arg_id,
        "label_en": arg.get("claim_en", arg_id),
        "label_zh": arg.get("claim_zh", arg_id),
        "side": arg.get("side", ""),
        "type": arg.get("type", "fact"),
        "motion": arg.get("motion", ""),
        "strength": round(_strength(arg_id), 4),
        "claim_en": arg.get("claim_en", ""),
        "claim_zh": arg.get("claim_zh", ""),
    }


def _citation(doc_id: str) -> dict | None:
    """把证据 ID 转成引用对象；缺失时返回 None。"""
    # ↓ 查语料。
    doc = CORPUS_BY_ID.get(doc_id)
    # ↓ 不存在。
    if not doc:
        # ↓ 返回空。
        return None
    # ↓ 组装前端需要的字段。
    return {
        "id": doc.get("id"),
        "source": doc.get("source", ""),
        "year": doc.get("year", ""),
        "kind": doc.get("kind", ""),
        "title_en": doc.get("title_en", ""),
        "title_zh": doc.get("title_zh", ""),
        "quote_en": doc.get("quote_en", ""),
        "quote_zh": doc.get("quote_zh", ""),
        "url": doc.get("url", ""),
        "credibility": doc.get("credibility", 0),
    }


def _citations_for(arg: dict) -> list[dict]:
    """返回一条论点引用的全部证据对象。"""
    # ↓ 列表推导 + 过滤 None。
    return [item for item in (_citation(cid) for cid in (arg.get("evidence") or [])) if item]


# ============================================================
# 三、TF-IDF 检索（使用训练期预计算的词表与 IDF）
# ============================================================

class SavedTfidf:
    """复用训练期 TF-IDF 参数，避免每次请求重新拟合语料。

    运行时只做 transform：分词 → 词频 → 乘 IDF → L2 归一化。
    因为向量都已归一化，余弦相似度退化为点积，计算非常快。
    """

    def __init__(self, payload: dict):
        # ↓ 词表：词 -> 下标。
        self.vocab: dict[str, int] = payload.get("vocab", {}) or {}
        # ↓ IDF 向量。
        self.idf = np.asarray(payload.get("idf", []), dtype=np.float64)
        # ↓ 文档 id 列表。
        self.documents = payload.get("documents", []) or []
        # ↓ 文档向量缓存。
        self._doc_vectors: dict[str, np.ndarray] = {}
        # ↑ 第一次检索时惰性计算并缓存。
        # ↓ 论点向量缓存。
        self._arg_vectors: dict[str, np.ndarray] = {}

    def vector(self, text: str) -> np.ndarray:
        """把文本转成 L2 归一化的 TF-IDF 向量。"""
        # ↓ 维度。
        dim = len(self.vocab)
        # ↓ 空词表或空文本返回零向量。
        if dim == 0 or not text:
            # ↓ 零向量。
            return np.zeros(max(1, dim), dtype=np.float64)
        # ↓ 分词。
        tokens = tokenize(text)
        # ↓ 初始化。
        vec = np.zeros(dim, dtype=np.float64)
        # ↓ 空 token。
        if not tokens:
            # ↓ 直接返回。
            return vec
        # ↓ 词频。
        counts = Counter(tokens)
        # ↓ 文档长度。
        length = float(len(tokens))
        # ↓ 填充。
        for token, count in counts.items():
            # ↓ 查下标。
            idx = self.vocab.get(token)
            # ↓ 不在词表则跳过。
            if idx is None:
                # ↓ 继续。
                continue
            # ↓ TF * IDF。
            vec[idx] = (count / length) * float(self.idf[idx])
        # ↓ L2 范数。
        norm = float(np.linalg.norm(vec))
        # ↓ 非零归一化。
        if norm > 1e-12:
            # ↓ 除以范数。
            vec = vec / norm
        # ↓ 返回。
        return vec

    def cosine_texts(self, a: str, b: str) -> float:
        """两段文本的余弦相似度，范围 0-1（非负 TF-IDF）。"""
        # ↓ 两个向量。
        va, vb = self.vector(a), self.vector(b)
        # ↓ 维度不一致时返回 0，避免广播错误。
        if va.shape != vb.shape:
            # ↓ 返回。
            return 0.0
        # ↓ 点积。
        return max(0.0, min(1.0, float(va @ vb)))

    def doc_vector(self, doc: dict) -> np.ndarray:
        """返回某条证据的向量，首次调用时计算。"""
        # ↓ 缓存键。
        key = str(doc.get("id", ""))
        # ↓ 命中缓存。
        if key in self._doc_vectors:
            # ↓ 返回。
            return self._doc_vectors[key]
        # ↓ 文本：训练产物中的 documents 只保存了拼接后的 text，优先使用它。
        text = str(doc.get("text") or "")
        # ↓ 兼容直接传入完整语料字典的情况。
        if not text:
            # ↓ 逐字段拼接。
            text = " ".join([
                str(doc.get("title_en", "")),
                str(doc.get("title_zh", "")),
                str(doc.get("quote_en", "")),
                str(doc.get("quote_zh", "")),
                str(doc.get("source", "")),
            ])
        # ↓ 计算并缓存。
        self._doc_vectors[key] = self.vector(text)
        # ↓ 返回。
        return self._doc_vectors[key]

    def best_document(self, text: str, motion_id: str | None = None) -> dict:
        """在语料中找与文本最相似的证据，返回 {id, score}。"""
        # ↓ 查询向量。
        q = self.vector(text)
        # ↓ 最佳分数与 id。
        best_score, best_id = 0.0, ""
        # ↓ 遍历文档。
        for doc in self.documents:
            # ↓ 指定辩题时过滤。
            if motion_id and doc.get("motion") != motion_id:
                # ↓ 跳过。
                continue
            # ↓ 文档向量。
            v = self.doc_vector(doc)
            # ↓ 维度检查。
            if v.shape != q.shape:
                # ↓ 跳过。
                continue
            # ↓ 点积。
            score = float(v @ q)
            # ↓ 更新最优。
            if score > best_score:
                # ↓ 记录。
                best_score, best_id = score, str(doc.get("id", ""))
        # ↓ 返回。
        return {"id": best_id, "score": round(best_score, 4)}

    def arg_vector(self, arg: dict) -> np.ndarray:
        """返回论点的语义向量（主张 + 理由 + 标签）。"""
        # ↓ 缓存键。
        key = str(arg.get("id", ""))
        # ↓ 命中。
        if key in self._arg_vectors:
            # ↓ 返回。
            return self._arg_vectors[key]
        # ↓ 文本。
        text = " ".join([
            str(arg.get("claim_en", "")),
            str(arg.get("claim_zh", "")),
            str(arg.get("warrant_en", "")),
            str(arg.get("warrant_zh", "")),
            " ".join(arg.get("tags", []) or []),
        ])
        # ↓ 计算并缓存。
        self._arg_vectors[key] = self.vector(text)
        # ↓ 返回。
        return self._arg_vectors[key]

    def similarity_to_arg(self, text: str, arg: dict) -> float:
        """文本与单条论点的余弦相似度。"""
        # ↓ 查询向量。
        q = self.vector(text)
        # ↓ 论点向量。
        v = self.arg_vector(arg)
        # ↓ 维度检查。
        if q.shape != v.shape:
            # ↓ 返回 0。
            return 0.0
        # ↓ 点积。
        return max(0.0, min(1.0, float(q @ v)))


# ↓ 实例化预计算检索器；缺失时退化为空词表，评分仍能工作但相关性较弱。
TFIDF = SavedTfidf(TFIDF_MODEL)


# ============================================================
# 四、谬误检测与论点图
# ============================================================

def _fallacy_scan(text: str) -> list[dict]:
    """扫描文本中的谬误信号，返回命中的谬误列表（按严重度排序）。

    注意：这是启发式信号，不是最终判决；前端会明确标注“可能”。
    """
    # ↓ 空文本。
    if not text:
        # ↓ 返回空列表。
        return []
    # ↓ 结果。
    hits: list[dict] = []
    # ↓ 已命中 id，避免同一谬误重复。
    seen = set()
    # ↓ 遍历谬误。
    for fallacy in FALLACIES:
        # ↓ 已命中则跳过。
        if fallacy.get("id") in seen:
            # ↓ 继续。
            continue
        # ↓ 逐个模式。
        for pattern in fallacy.get("_patterns", []):
            # ↓ 搜索。
            match = pattern.search(text)
            # ↓ 未命中。
            if not match:
                # ↓ 继续。
                continue
            # ↓ 记录。
            hits.append({
                "id": fallacy.get("id"),
                "name_en": fallacy.get("name_en", ""),
                "name_zh": fallacy.get("name_zh", ""),
                "severity": fallacy.get("severity", "medium"),
                "counter_en": fallacy.get("counter_en", ""),
                "counter_zh": fallacy.get("counter_zh", ""),
                "match": match.group(0)[:80],
            })
            # ↓ 标记已命中并跳出模式循环。
            seen.add(fallacy.get("id"))
            break
    # ↓ 严重度排序：high > medium > low。
    order = {"high": 0, "medium": 1, "low": 2}
    # ↓ 排序。
    hits.sort(key=lambda item: order.get(item["severity"], 3))
    # ↓ 返回。
    return hits


def _fallacy_risk(hits: list[dict]) -> float:
    """把谬误命中转成 0-1 风险值，供总分扣分。"""
    # ↓ 无命中。
    if not hits:
        # ↓ 无风险。
        return 0.0
    # ↓ 权重。
    weight = {"high": 1.0, "medium": 0.65, "low": 0.35}
    # ↓ 取最大值，并叠加少量次高命中。
    values = [weight.get(item.get("severity"), 0.5) for item in hits]
    # ↓ 最大值。
    peak = max(values)
    # ↓ 其余命中最多再加 0.15，避免过度惩罚。
    extra = min(0.15, 0.05 * (len(values) - 1))
    # ↓ 截断。
    return min(1.0, peak + extra)


# ↓ 论点知识图谱：节点 = 辩题 / 主张 / 证据，边 = 属于 / 引用 / 攻击。
KG = KnowledgeGraph()
# ↓ 添加辩题节点。
for _motion in MOTIONS:
    # ↓ 节点属性。
    KG.add_node("motion:" + _motion["id"], type="motion", label_en=_motion["title_en"], label_zh=_motion["title_zh"])
# ↑ 循环把四个辩题加入图。
# ↓ 添加论点与证据。
for _arg in ARGUMENTS:
    # ↓ 论点节点。
    KG.add_node("arg:" + _arg["id"], type="argument", side=_arg.get("side"), motion=_arg.get("motion"),
                label_en=_arg.get("claim_en"), label_zh=_arg.get("claim_zh"), arg_type=_arg.get("type"))
    # ↓ 论点 -> 辩题。
    KG.add_edge("arg:" + _arg["id"], "motion:" + _arg.get("motion", ""), "addresses", 1.0)
    # ↓ 引用证据。
    for _cid in _arg.get("evidence", []) or []:
        # ↓ 证据节点只添加一次，属性来自语料。
        if "doc:" + _cid not in KG.nodes:
            # ↓ 语料。
            _doc = CORPUS_BY_ID.get(_cid, {})
            # ↓ 添加。
            KG.add_node("doc:" + _cid, type="evidence", source=_doc.get("source"), year=_doc.get("year"),
                        label_en=_doc.get("title_en"), label_zh=_doc.get("title_zh"), url=_doc.get("url"))
        # ↓ 引用边。
        KG.add_edge("arg:" + _arg["id"], "doc:" + _cid, "cites", 1.0)
    # ↓ 攻击边。
    for _target in _arg.get("attacks", []) or []:
        # ↓ 只连存在且属于同一辩题的论点。
        if _target in ARG_BY_ID and ARG_BY_ID[_target].get("motion") == _arg.get("motion"):
            # ↓ 添加。
            KG.add_edge("arg:" + _arg["id"], "arg:" + _target, "attacks", 1.0)


def _attacks_of(arg_id: str) -> list[str]:
    """返回某论点主动攻击的目标列表。"""
    # ↓ 查论点并读取 attacks。
    return list((ARG_BY_ID.get(arg_id, {}).get("attacks") or []))


def _counters_of(arg_id: str, side: str) -> list[dict]:
    """返回某方可以用来回应 arg_id 的论点（即攻击 arg_id 的己方论点）。"""
    # ↓ 结果。
    result = []
    # ↓ 遍历该方论点。
    for arg in ARGUMENTS:
        # ↓ 过滤辩题与立场由调用方保证，这里检查攻击关系。
        if arg.get("side") != side:
            # ↓ 跳过。
            continue
        # ↓ 是否攻击目标。
        if arg_id in (arg.get("attacks") or []):
            # ↓ 反驳文本。
            rebuttal = REBUTTAL_BY_PAIR.get((arg_id, arg["id"]))
            # ↓ 追加。
            result.append({
                "arg_id": arg["id"],
                "weight": round(0.55 + 0.45 * _strength(arg["id"]) + (
                    0.05 * float(rebuttal.get("strength", 0)) if rebuttal else 0.0), 4),
                "kind": "rebuttal" if rebuttal else "attack",
                "rebuttal": rebuttal,
            })
    # ↓ 按权重降序。
    result.sort(key=lambda item: item["weight"], reverse=True)
    # ↓ 返回。
    return result


# ============================================================
# 五、博弈树：状态、动作、评估
# ============================================================

class DebateGame:
    """把论点图包装成 search.minimax / search.mcts 需要的游戏接口。

    状态结构：
        {"path": [论点 id, ...], "turn": 1 或 -1, "depth": 已走层数}
    player = 1 表示“我方”，player = -1 表示“对手”。
    搜索算法只关心 moves / apply / is_terminal / evaluate / simulate。
    """

    def __init__(self, our_side: str, max_depth: int = 4, max_branch: int = 5):
        # ↓ 我方立场：pro / con。
        self.our_side = our_side
        # ↓ 对手立场。
        self.opp_side = "con" if our_side == "pro" else "pro"
        # ↓ 最大交锋层数：控制搜索规模。
        self.max_depth = max(1, int(max_depth))
        # ↓ 每层最多展开的动作数：α-β 与 MCTS 都受益于排序后的少量强动作。
        self.max_branch = max(2, int(max_branch))

    def side_for(self, player: int) -> str:
        """把玩家编号映射为立场字符串。"""
        # ↓ 1 = 我方，-1 = 对手。
        return self.our_side if player == 1 else self.opp_side

    def current_player(self, state: dict) -> int:
        """返回当前轮到谁行动；MCTS 会调用这个接口。"""
        # ↓ 状态中直接保存。
        return int(state.get("turn", 1))

    def _last(self, state: dict) -> dict:
        """返回状态路径上最后一个论点对象。"""
        # ↓ 路径。
        path = state.get("path", [])
        # ↓ 空路径返回空字典。
        if not path:
            # ↓ 防御。
            return {}
        # ↓ 查论点。
        return ARG_BY_ID.get(path[-1], {})

    def moves(self, state: dict, player: int) -> list[dict]:
        """生成当前玩家可用的动作：优先正面反驳，其次主题相关，最后强论点兜底。"""
        # ↓ 当前要回应的论点。
        last = self._last(state)
        # ↓ 已使用集合，避免同一论点重复出场。
        used = set(state.get("path", []))
        # ↓ 玩家立场。
        side = self.side_for(player)
        # ↓ 候选动作。
        candidates: list[dict] = []
        # ↓ 第一优先级：攻击当前论点的己方论点（真正的交锋）。
        for arg in ARGUMENTS:
            # ↓ 过滤立场、辩题与重复。
            if arg.get("side") != side or arg.get("id") in used:
                # ↓ 跳过。
                continue
            # ↓ 辩题必须一致。
            if last and arg.get("motion") != last.get("motion"):
                # ↓ 跳过。
                continue
            # ↓ 是否攻击当前论点。
            if last.get("id") in (arg.get("attacks") or []):
                # ↓ 反驳文本。
                rebuttal = REBUTTAL_BY_PAIR.get((last.get("id"), arg.get("id")))
                # ↓ 基础分：论点强度。
                base = _strength(arg["id"])
                # ↓ 有预写反驳则额外加权。
                bonus = 0.12 * float(rebuttal.get("strength", 0)) if rebuttal else 0.0
                # ↓ 追加动作。
                candidates.append({
                    "arg_id": arg["id"],
                    "kind": "rebuttal" if rebuttal else "attack",
                    "weight": round(base + bonus + 0.15, 4),
                })
                # ↑ +0.15 让“直接攻击”优先于主题包抄，保证搜索首先走真正的交锋线。
        # ↓ 第二优先级：主题相关但未直接攻击当前论点的回应，增加分支宽度。
        #  真实辩论中，对手不必逐条对准原句，也可以用同一价值框架包抄；
        #  用 TF-IDF 语义相似度与标签重叠来量化这种“包抄”。
        if last:
            # ↓ 当前论点文本：主张 + 理由 + 标签。
            last_text = " ".join([
                str(last.get("claim_en", "")),
                str(last.get("claim_zh", "")),
                str(last.get("warrant_en", "")),
                " ".join(last.get("tags", []) or []),
            ])
            # ↓ 已加入的直接动作 id。
            direct_ids = {item["arg_id"] for item in candidates}
            # ↓ 主题候选。
            thematic: list[dict] = []
            # ↓ 遍历同方论点。
            for arg in ARGUMENTS:
                # ↓ 过滤立场、辩题、重复与已直接加入。
                if arg.get("side") != side or arg.get("id") in used or arg.get("id") in direct_ids:
                    # ↓ 跳过。
                    continue
                # ↓ 辩题一致。
                if arg.get("motion") != last.get("motion"):
                    # ↓ 跳过。
                    continue
                # ↓ 语义相似度。
                sim = TFIDF.similarity_to_arg(last_text, arg)
                # ↓ 标签重叠数。
                overlap = len(set(last.get("tags", []) or []) & set(arg.get("tags", []) or []))
                # ↓ 相似度太低且没有标签重叠则不纳入，避免无关跑题。
                if sim < 0.03 and overlap == 0:
                    # ↓ 跳过。
                    continue
                # ↓ 综合权重：语义 0.45、标签 0.2、强度 0.35。
                weight = 0.45 * sim + 0.20 * min(1.0, overlap / 2.0) + 0.35 * _strength(arg["id"])
                # ↓ 追加。
                thematic.append({"arg_id": arg["id"], "kind": "thematic", "weight": round(weight, 4)})
            # ↓ 按权重排序。
            thematic.sort(key=lambda item: item["weight"], reverse=True)
            # ↓ 合并到候选。
            candidates.extend(thematic[: max(1, self.max_branch - len(candidates))])
        # ↓ 第三优先级：仍无动作时，选该方剩余最强论点，保证搜索树不会因无动作而中断。
        if not candidates:
            # ↓ 同方剩余论点。
            leftovers = [arg for arg in ARGUMENTS if arg.get("side") == side and arg.get("id") not in used]
            # ↓ 按强度排序。
            leftovers.sort(key=lambda arg: _strength(arg["id"]), reverse=True)
            # ↓ 取前若干个。
            for arg in leftovers[:3]:
                # ↓ 追加兜底动作。
                candidates.append({"arg_id": arg["id"], "kind": "reinforce", "weight": round(_strength(arg["id"]), 4)})
        # ↓ 按权重降序。
        candidates.sort(key=lambda item: item["weight"], reverse=True)
        # ↓ 截断分支数。
        return candidates[: self.max_branch]

    def apply(self, state: dict, action: dict, player: int) -> dict:
        """执行动作，返回新状态；不修改原状态，保证搜索可回溯。"""
        # ↓ 动作可能是 dict，也可能被外部简化为字符串。
        arg_id = action.get("arg_id") if isinstance(action, dict) else str(action)
        # ↓ 新路径。
        path = list(state.get("path", [])) + [arg_id]
        # ↓ 新状态。
        return {"path": path, "turn": -int(player), "depth": int(state.get("depth", 0)) + 1}

    def is_terminal(self, state: dict) -> bool:
        """达到深度上限即视为终局；动作耗尽由 moves 的兜底逻辑避免。"""
        # ↓ 深度判断。
        return int(state.get("depth", 0)) >= self.max_depth

    def evaluate(self, state: dict, player: int = 1) -> float:
        """评估局面，始终返回“我方优势”分数，范围 [-1, 1]。

        关键约定：极小极大的 max/min 已经由行动方决定，因此评估函数必须使用
        固定视角（我方），否则父节点比较子节点时会发生符号翻转错误。
        player 参数保留是为了兼容平台接口，但分数不随它变号。
        """
        # ↓ 路径。
        path = state.get("path", [])
        # ↓ 我方论点。
        ours = [ARG_BY_ID[arg_id] for arg_id in path if ARG_BY_ID.get(arg_id, {}).get("side") == self.our_side]
        # ↓ 对手论点。
        theirs = [ARG_BY_ID[arg_id] for arg_id in path if ARG_BY_ID.get(arg_id, {}).get("side") == self.opp_side]
        # ↓ 平均强度。
        our_mean = float(np.mean([_strength(arg["id"]) for arg in ours])) if ours else 0.0
        # ↓ 对手平均强度。
        opp_mean = float(np.mean([_strength(arg["id"]) for arg in theirs])) if theirs else 0.0
        # ↓ 基础优势。
        score = our_mean - opp_mean
        # ↓ 证据覆盖率：路径上引用过的不同证据数，最多 6 条。
        evidence_ids = set()
        # ↓ 遍历双方论点。
        for arg in ours + theirs:
            # ↓ 收集证据。
            evidence_ids.update(arg.get("evidence", []) or [])
        # ↓ 覆盖奖励（对我方和对手对称，但只加在“我方优势”上会破坏零和，所以只做轻微正向偏移后按比例）。
        coverage = min(1.0, len(evidence_ids) / 6.0)
        # ↓ 证据覆盖让双方都更“扎实”，因此对差值影响很小，只作为稳定项。
        score += 0.02 * coverage
        # ↓ 谬误惩罚：只惩罚我方路径上的谬误（对手谬误由裁判另行扣分，这里保守处理）。
        our_fallacy = float(np.mean([_norm(len(arg.get("fallacies", []) or []), 2.0) for arg in ours])) if ours else 0.0
        # ↓ 扣分。
        score -= float(GAME_WEIGHTS.get("fallacy_penalty", 0.30)) * our_fallacy
        # ↓ 深度衰减。
        score -= float(GAME_WEIGHTS.get("depth_decay", 0.06)) * min(int(state.get("depth", 0)), 6) / 6.0
        # ↓ 主动权：最后一个论点属于我方则加分。
        last_side = ARG_BY_ID.get(path[-1], {}).get("side") if path else ""
        # ↓ 主动权符号。
        initiative = 1.0 if last_side == self.our_side else -1.0
        # ↓ 加上主动权。
        score += float(GAME_WEIGHTS.get("initiative_bonus", 0.04)) * initiative
        # ↓ 截断。
        score = max(-1.0, min(1.0, score))
        # ↓ 始终返回我方视角，供极小极大的 max/min 使用。
        return float(score)

    def simulate(self, state: dict, player: int, rng: random.Random) -> float:
        """MCTS 的随机模拟：从当前状态随机走到底，返回 player 视角收益。"""
        # ↓ 当前状态。
        current = dict(state)
        # ↓ 最多再走 8 层，防止异常情况下死循环。
        for _ in range(8):
            # ↓ 终局则停止。
            if self.is_terminal(current):
                # ↓ 跳出。
                break
            # ↓ 当前玩家。
            turn = int(current.get("turn", 1))
            # ↓ 可用动作。
            moves = self.moves(current, turn)
            # ↓ 无动作则停止。
            if not moves:
                # ↓ 跳出。
                break
            # ↓ 随机选择一个动作（MCTS 的“模拟”阶段）。
            action = moves[rng.randrange(len(moves))]
            # ↓ 前进。
            current = self.apply(current, action, turn)
        # ↓ 固定视角的我方优势。
        fixed = self.evaluate(current, 1)
        # ↓ 转成调用方（通常是 MCTS 根玩家）视角：根是对手时取反，根才会正确最大化自己的收益。
        return float(fixed if player == 1 else -fixed)


def _node_payload(arg_id: str, node: dict) -> dict:
    """把搜索树节点转成前端可渲染的结构。"""
    # ↓ 论点摘要。
    brief = _arg_brief(arg_id)
    # ↓ 返回。
    return {
        "id": arg_id,
        "name": brief["label_en"],
        "name_zh": brief["label_zh"],
        "side": brief["side"],
        "type": brief["type"],
        "strength": brief["strength"],
        "score": node.get("score"),
        "our_score": node.get("our_score"),
        "depth": node.get("depth"),
        "terminal": bool(node.get("terminal")),
        "pruned": int(node.get("pruned", 0)),
        "best_arg": node.get("best_arg"),
        "children": [child["payload"] for child in node.get("children", [])],
    }


def _tree_search(game: DebateGame, state: dict, depth: int, player: int,
                 alpha: float, beta: float, budget: dict, max_children: int = 5) -> dict:
    """极小极大 + α-β 剪枝，并保留搜索树用于可视化。

    返回值是内部节点字典：
    - score：固定“我方视角”的优势分数；
    - our_score：与 score 相同，保留字段是为了前端语义清晰；
    - children：子节点（内部结构）；
    - best_arg：当前行动方选出的最佳动作。
    """
    # ↓ 统计节点数。
    budget["nodes"] = int(budget.get("nodes", 0)) + 1
    # ↓ 当前路径最后一个论点。
    path = state.get("path", [])
    # ↓ 当前论点 id。
    current_id = path[-1] if path else ""
    # ↓ 内部节点。
    node = {
        "id": current_id,
        "score": 0.0,
        "our_score": 0.0,
        "depth": int(state.get("depth", 0)),
        "terminal": False,
        "pruned": 0,
        "best_arg": None,
        "children": [],
    }
    # ↓ 叶子：深度用尽或终局。
    if depth <= 0 or game.is_terminal(state):
        # ↓ 评估（固定我方视角）。
        score = game.evaluate(state, player)
        # ↓ 保存。
        node["score"] = round(float(score), 4)
        # ↓ 固定视角，our_score 与 score 一致。
        node["our_score"] = round(float(score), 4)
        # ↓ 标记叶子。
        node["terminal"] = True
        # ↓ 返回。
        return node
    # ↓ 生成动作。
    moves = game.moves(state, player)[:max_children]
    # ↓ 没有动作则按叶子处理。
    if not moves:
        # ↓ 评估。
        score = game.evaluate(state, player)
        # ↓ 保存。
        node["score"] = round(float(score), 4)
        # ↓ 固定视角。
        node["our_score"] = round(float(score), 4)
        # ↓ 标记。
        node["terminal"] = True
        # ↓ 返回。
        return node
    # ↓ 初始化最优值：我方最大化，对手最小化。
    best_score = -math.inf if player == 1 else math.inf
    # ↓ 最优动作。
    best_action = None
    # ↓ 遍历动作，保留下标用于计算剪枝数量。
    for index, action in enumerate(moves):
        # ↓ α ≥ β 时剪枝，剩余动作不再搜索。
        if beta <= alpha:
            # ↓ 记录本节点剪枝数。
            node["pruned"] += len(moves) - index
            # ↓ 累计全局剪枝数。
            budget["pruned"] = int(budget.get("pruned", 0)) + (len(moves) - index)
            # ↓ 跳出。
            break
        # ↓ 子状态。
        child_state = game.apply(state, action, player)
        # ↓ 递归，行动方切换。
        child = _tree_search(game, child_state, depth - 1, -player, alpha, beta, budget, max_children)
        # ↓ 保存动作，便于前端显示“为什么走这一步”。
        child["action"] = action
        # ↓ 附加渲染数据。
        child["payload"] = _node_payload(child["id"], child)
        # ↓ 挂到当前节点。
        node["children"].append(child)
        # ↓ 子节点分数（子节点行动方视角）。
        score = float(child["score"])
        # ↓ 我方最大化。
        if player == 1:
            # ↓ 更优则更新。
            if score > best_score:
                # ↓ 记录。
                best_score = score
                # ↓ 动作。
                best_action = action
            # ↓ 更新 α。
            alpha = max(alpha, best_score)
        else:
            # ↓ 对手最小化。
            if score < best_score:
                # ↓ 记录。
                best_score = score
                # ↓ 动作。
                best_action = action
            # ↓ 更新 β。
            beta = min(beta, best_score)
    # ↓ 防御：理论上至少有一个子节点。
    if best_action is None and node["children"]:
        # ↓ 取第一个。
        best_action = node["children"][0].get("action")
        # ↓ 分数。
        best_score = float(node["children"][0]["score"])
    # ↓ 保存固定视角分数。
    node["score"] = round(float(best_score), 4) if best_score not in (-math.inf, math.inf) else 0.0
    # ↓ 固定视角下两者相同。
    node["our_score"] = round(float(node["score"]), 4)
    # ↓ 最佳动作 id。
    node["best_arg"] = best_action.get("arg_id") if isinstance(best_action, dict) else best_action
    # ↓ 返回。
    return node


def _principal_line(node: dict) -> list[dict]:
    """沿着每个节点的最佳动作，提取主变线（principal variation）。"""
    # ↓ 结果。
    line = []
    # ↓ 从当前节点开始。
    current = node
    # ↓ 最多 8 层。
    for _ in range(8):
        # ↓ 最佳动作。
        best = current.get("best_arg")
        # ↓ 没有则结束。
        if not best:
            # ↓ 跳出。
            break
        # ↓ 找到对应子节点。
        child = next((item for item in current.get("children", []) if item.get("id") == best), None)
        # ↓ 找不到则结束。
        if not child:
            # ↓ 跳出。
            break
        # ↓ 追加摘要。
        line.append({
            "arg_id": child.get("id"),
            **_arg_brief(child.get("id", "")),
            "score": child.get("our_score"),
        })
        # ↓ 前进。
        current = child
    # ↓ 返回。
    return line


def _plan_with_mcts(game: DebateGame, state: dict, plies: int = 3, iterations: int = 160) -> dict:
    """用 MCTS 逐层重新规划，得到多轮策略线。

    为什么逐层重规划：
    平台提供的 search.mcts 只返回根节点的最佳动作，不暴露整棵树；
    在每一步重新运行 MCTS，既真实使用了算法，又能得到可解释的多轮序列。
    """
    # ↓ 当前状态。
    current = dict(state)
    # ↓ 策略线。
    line = []
    # ↓ 总访问次数。
    total_visits = 0
    # ↓ 多轮。
    for index in range(max(1, int(plies))):
        # ↓ 终局停止。
        if game.is_terminal(current):
            # ↓ 跳出。
            break
        # ↓ 当前玩家。
        turn = game.current_player(current)
        # ↓ 运行 MCTS；固定种子保证同一请求可复现。
        result = search.mcts(current, game, iterations=max(20, int(iterations)), seed=28 + index)
        # ↓ 无动作则停止。
        if not result.get("action"):
            # ↓ 跳出。
            break
        # ↓ 动作。
        action = result["action"]
        # ↓ 记录。
        line.append({
            "player": "ours" if turn == 1 else "opponent",
            "arg_id": action.get("arg_id") if isinstance(action, dict) else str(action),
            **_arg_brief(action.get("arg_id") if isinstance(action, dict) else str(action)),
            "visits": int(result.get("visits", 0)),
            "value": round(float(result.get("value", 0.0)) * (1 if turn == 1 else -1), 4),
        })
        # ↓ 累计访问。
        total_visits += int(result.get("visits", 0))
        # ↓ 前进。
        current = game.apply(current, action, turn)
    # ↓ 返回。
    return {"line": line, "visits": total_visits, "final_depth": int(current.get("depth", 0))}


def _root_argument(motion_id: str, side: str) -> dict:
    """选择立论根节点：优先核心论点中强度最高者。"""
    # ↓ 候选。
    pool = [arg for arg in ARGUMENTS if arg.get("motion") == motion_id and arg.get("side") == side]
    # ↓ 空则返回空字典。
    if not pool:
        # ↓ 防御。
        return {}
    # ↓ 核心优先。
    cores = [arg for arg in pool if arg.get("core")]
    # ↓ 在核心中按强度排序。
    ranked = sorted(cores or pool, key=lambda arg: _strength(arg["id"]), reverse=True)
    # ↓ 返回第一个。
    return ranked[0]


# ============================================================
# 六、立论稿构建
# ============================================================

def _ranked_arguments(motion_id: str, side: str) -> list[dict]:
    """按模型强度对某方论点排序。"""
    # ↓ 过滤。
    pool = [arg for arg in ARGUMENTS if arg.get("motion") == motion_id and arg.get("side") == side]
    # ↓ 排序。
    return sorted(pool, key=lambda arg: _strength(arg["id"]), reverse=True)


def _pick_claims(motion_id: str, side: str, count: int = 3) -> list[dict]:
    """挑选立论主张：优先核心，再按类型多样性补齐。"""
    # ↓ 排序后的候选。
    ranked = _ranked_arguments(motion_id, side)
    # ↓ 结果。
    picked: list[dict] = []
    # ↓ 已用类型。
    used_types = set()
    # ↓ 先选核心。
    for arg in ranked:
        # ↓ 够了就停。
        if len(picked) >= count:
            # ↓ 跳出。
            break
        # ↓ 核心且类型未重复。
        if arg.get("core") and arg.get("type") not in used_types:
            # ↓ 加入。
            picked.append(arg)
            # ↓ 记录类型。
            used_types.add(arg.get("type"))
    # ↓ 不足则按强度补齐。
    for arg in ranked:
        # ↓ 够了就停。
        if len(picked) >= count:
            # ↓ 跳出。
            break
        # ↓ 跳过已选。
        if arg in picked:
            # ↓ 继续。
            continue
        # ↓ 加入。
        picked.append(arg)
    # ↓ 返回。
    return picked[:count]


def _section(key: str, heading_en: str, heading_zh: str, paragraphs: list[dict],
             argument_ids: list[str] | None = None, citations: list[dict] | None = None) -> dict:
    """构造一个演讲稿段落。"""
    # ↓ 返回统一结构，前端无需关心内容来源。
    return {
        "key": key,
        "heading_en": heading_en,
        "heading_zh": heading_zh,
        "paragraphs": paragraphs,
        "argument_ids": argument_ids or [],
        "citations": citations or [],
    }


def _build_case_data(motion_id: str, side: str) -> dict:
    """生成双边立论稿的完整数据（不写数据库，便于种子与接口复用）。"""
    # ↓ 辩题。
    motion = MOTION_BY_ID.get(motion_id, {})
    # ↓ 防御。
    if not motion:
        # ↓ 返回空。
        return {}
    # ↓ 立场标签。
    side_info = (motion.get("sides") or {}).get(side, {})
    # ↓ 主张。
    claims = _pick_claims(motion_id, side, 3)
    # ↓ 对方立场。
    opp_side = "con" if side == "pro" else "pro"
    # ↓ 对方核心论点。
    opp_ranked = _ranked_arguments(motion_id, opp_side)
    # ↓ 对方最强论点。
    opp_top = opp_ranked[0] if opp_ranked else {}
    # ↓ 我方用于预防性反驳的论点：优先攻击对方最强论点。
    preempt = [arg for arg in _ranked_arguments(motion_id, side) if opp_top.get("id") in (arg.get("attacks") or [])]
    # ↓ 若没有直接攻击，退化为主题最接近的两条。
    if not preempt:
        # ↓ 共享标签。
        tags = set(opp_top.get("tags", []) or [])
        # ↓ 按重叠排序。
        preempt = sorted(_ranked_arguments(motion_id, side), key=lambda arg: len(tags & set(arg.get("tags", []) or [])),
                         reverse=True)
    # ↓ 取前两条。
    preempt = preempt[:2]
    # ↓ 段落列表。
    sections: list[dict] = []
    # ↓ 引用集合。
    all_citations: dict[str, dict] = {}

    # ---------- 开场 ----------
    # ↓ 开场选最强的价值型论点；没有则用第一条。
    value_claims = [arg for arg in claims if arg.get("type") == "value"] or claims
    # ↓ 开场论点。
    opening_arg = value_claims[0] if value_claims else {}
    # ↓ 开场段落。
    sections.append(_section(
        "opening",
        "Opening and framing",
        "开场与框架",
        [
            {
                "en": motion.get("context_en", "") + " We stand " + (
                    "for" if side == "pro" else "against") + " the motion because " + motion.get("weighing_en", ""),
                "zh": motion.get("context_zh", "") + " 我方" + (
                    "支持" if side == "pro" else "反对") + "该辩题，因为" + motion.get("weighing_zh", ""),
            },
            {
                "en": opening_arg.get("claim_en", "") + " " + opening_arg.get("warrant_en", ""),
                "zh": opening_arg.get("claim_zh", "") + " " + opening_arg.get("warrant_zh", ""),
            },
        ],
        [opening_arg.get("id")] if opening_arg else [],
        _citations_for(opening_arg) if opening_arg else [],
    ))
    # ↑ 开场包含语境、比较标准与第一条价值主张。

    # ---------- 定义与举证责任 ----------
    # ↓ 定义列表。
    defs = motion.get("definitions_en", []) or []
    # ↓ 中文定义。
    defs_zh = motion.get("definitions_zh", []) or []
    # ↓ 段落。
    def_paragraphs = []
    # ↓ 逐条对齐中英文。
    for index in range(min(len(defs), len(defs_zh))):
        # ↓ 追加。
        def_paragraphs.append({"en": defs[index], "zh": defs_zh[index]})
    # ↓ 追加举证责任。
    def_paragraphs.append({
        "en": "Burden: " + str(side_info.get("burden_en", "")),
        "zh": "举证责任：" + str(side_info.get("burden_zh", "")),
    })
    # ↓ 段落。
    sections.append(_section("definitions", "Definitions and burden", "定义与举证责任", def_paragraphs))

    # ---------- 核心论点 ----------
    # ↓ 逐条。
    for index, arg in enumerate(claims, 1):
        # ↓ 证据。
        citations = _citations_for(arg)
        # ↓ 合并引用。
        for item in citations:
            # ↓ 记录。
            all_citations[item["id"]] = item
        # ↓ 证据句。
        evidence_en = " ".join(
            "According to " + str(item.get("source", "")) + " (" + str(item.get("year", "")) + "), \"" + str(
                item.get("quote_en", "")) + "\"."
            for item in citations
        )
        # ↓ 中文证据句。
        evidence_zh = " ".join(
            str(item.get("source", "")) + "（" + str(item.get("year", "")) + "）指出：“" + str(
                item.get("quote_zh", "")) + "”。"
            for item in citations
        )
        # ↓ 组装段落。
        sections.append(_section(
            "claim_" + str(index),
            "Contention " + str(index) + " (" + str(arg.get("type", "fact")) + ")",
            "论点 " + str(index) + "（" + {"fact": "事实", "value": "价值", "policy": "政策"}.get(arg.get("type"),
                                                                                                 "事实") + "）",
            [
                {"en": arg.get("claim_en", ""), "zh": arg.get("claim_zh", "")},
                {"en": arg.get("warrant_en", ""), "zh": arg.get("warrant_zh", "")},
                {"en": evidence_en, "zh": evidence_zh},
            ],
            [arg.get("id")],
            citations,
        ))
        # ↑ 每条主张包含主张、理由与证据引文，满足“带引用”的要求。

    # ---------- 预防性反驳 ----------
    # ↓ 段落。
    preempt_paragraphs = []
    # ↓ 论点 id。
    preempt_ids = []
    # ↓ 引用。
    preempt_citations = []
    # ↓ 逐条。
    for arg in preempt:
        # ↓ 该论点攻击的对方论点。
        targets = [ARG_BY_ID[t] for t in (arg.get("attacks") or []) if t in ARG_BY_ID]
        # ↓ 选最强目标。
        targets.sort(key=lambda item: _strength(item["id"]), reverse=True)
        # ↓ 目标。
        target = targets[0] if targets else opp_top
        # ↓ 反驳文本。
        rebuttal = REBUTTAL_BY_PAIR.get((target.get("id"), arg.get("id")))
        # ↓ 证据。
        citations = _citations_for(arg)
        # ↓ 合并引用。
        for item in citations:
            # ↓ 记录。
            all_citations[item["id"]] = item
            # ↓ 追加。
            preempt_citations.append(item)
        # ↓ 英文段落。
        en = ("They will argue that " + str(target.get("claim_en", "")) + " We answer: " + str(
            arg.get("claim_en", "")) + " " + str(arg.get("warrant_en", "")))
        # ↓ 若存在预写反驳，补充一句。
        if rebuttal:
            # ↓ 追加。
            en += " " + str(rebuttal.get("text_en", ""))
        # ↓ 中文段落。
        zh = ("对方可能主张：“" + str(target.get("claim_zh", "")) + "”。我方回应：" + str(
            arg.get("claim_zh", "")) + " " + str(arg.get("warrant_zh", "")))
        # ↓ 中文反驳。
        if rebuttal:
            # ↓ 追加。
            zh += " " + str(rebuttal.get("text_zh", ""))
        # ↓ 追加段落。
        preempt_paragraphs.append({"en": en, "zh": zh})
        # ↓ 记录 id。
        preempt_ids.append(arg.get("id"))
    # ↓ 若没有预防段落，给出一句通用说明。
    if not preempt_paragraphs:
        # ↓ 兜底。
        preempt_paragraphs.append({
            "en": "We are ready to answer the opposition's strongest case in the rebuttal.",
            "zh": "我方已准备在驳论环节回应对方最强论证。",
        })
    # ↓ 加入段落。
    sections.append(_section("preemption", "Pre-emptive rebuttal", "预防性反驳", preempt_paragraphs, preempt_ids,
                             preempt_citations))

    # ---------- 总结 ----------
    # ↓ 总结选最强论点。
    closing = claims[0] if claims else {}
    # ↓ 证据。
    closing_citations = _citations_for(closing)
    # ↓ 合并。
    for item in closing_citations:
        # ↓ 记录。
        all_citations[item["id"]] = item
    # ↓ 总结段落。
    sections.append(_section(
        "closing",
        "Closing and weighing",
        "总结与比较",
        [
            {
                "en": "Even if the opposition wins a local point, our case wins the overall comparison: " + str(
                    motion.get("weighing_en", "")) + " Our strongest claim is that " + str(
                    closing.get("claim_en", "")) + ".",
                "zh": "即使对方在局部得分，我方仍赢在整体比较：" + str(
                    motion.get("weighing_zh", "")) + " 我方最强主张是：" + str(closing.get("claim_zh", "")) + "。",
            }
        ],
        [closing.get("id")] if closing else [],
        closing_citations,
    ))

    # ↓ 全文英文。
    full_en = "\n\n".join(
        section["heading_en"] + "\n" + "\n".join(p["en"] for p in section["paragraphs"]) for section in sections)
    # ↓ 全文中文。
    full_zh = "\n\n".join(
        section["heading_zh"] + "\n" + "\n".join(p["zh"] for p in section["paragraphs"]) for section in sections)
    # ↓ 统计英文词数。
    word_count = len(full_en.split())
    # ↓ 引用列表。
    citations = list(all_citations.values())
    # ↓ 返回。
    return {
        "motion": {
            "id": motion.get("id"),
            "title_en": motion.get("title_en"),
            "title_zh": motion.get("title_zh"),
            "debate_type": motion.get("debate_type"),
        },
        "side": side,
        "side_label": side_info,
        "sections": sections,
        "full_text_en": full_en,
        "full_text_zh": full_zh,
        "citations": citations,
        "evidence_count": len(citations),
        "word_count": word_count,
        "claims": [
            {
                **_arg_brief(arg.get("id")),
                "warrant_en": arg.get("warrant_en", ""),
                "warrant_zh": arg.get("warrant_zh", ""),
                "evidence": _citations_for(arg),
            }
            for arg in claims
        ],
        "model": {"strength_formula": "Ridge on 13 argument features", "source": "models/debate_strength.json"},
    }


# ============================================================
# 七、评分与建议防守
# ============================================================

def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """把数值截断到 [low, high]。"""
    # ↓ 先取 max 再取 min。
    return max(low, min(high, float(value)))


def _grade_rebuttal(text: str, attack_arg: dict | None, motion_id: str, side: str) -> dict:
    """给用户的反驳打分。

    五个维度：
    - relevance：与对方攻击点的语义相关性（TF-IDF 余弦）；
    - evidence：证据密度（引用编号、数字、来源词、语料最佳匹配）；
    - clarity：长度、句长、连接词、全大写比例；
    - clash：与攻击文本的关键词重叠（是否正面回应）；
    - fallacy_risk：谬误信号（越低越好）。
    """
    # ↓ 清洗文本：限制长度，避免超长输入拖慢。
    clean = (text or "").strip()[:4000]
    # ↓ 攻击文本：英文与中文分开，避免中英混合稀释 TF-IDF 相似度。
    attack_text_en = ""
    # ↓ 中文攻击文本。
    attack_text_zh = ""
    # ↓ 攻击论点存在则拼接主张与理由。
    if attack_arg:
        # ↓ 英文主张 + 理由 + 标签。
        attack_text_en = " ".join([
            str(attack_arg.get("claim_en", "")),
            str(attack_arg.get("warrant_en", "")),
            " ".join(attack_arg.get("tags", []) or []),
        ])
        # ↓ 中文主张 + 理由 + 标签。
        attack_text_zh = " ".join([
            str(attack_arg.get("claim_zh", "")),
            str(attack_arg.get("warrant_zh", "")),
            " ".join(attack_arg.get("tags", []) or []),
        ])
    # ↓ 没有攻击论点时用辩题语境。
    if not attack_text_en:
        # ↓ 辩题。
        motion = MOTION_BY_ID.get(motion_id, {})
        # ↓ 英文上下文。
        attack_text_en = str(motion.get("context_en", ""))
        # ↓ 中文上下文。
        attack_text_zh = str(motion.get("context_zh", ""))
    # ↓ 空输入直接给最低分。
    if len(clean) < 8:
        # ↓ 返回结构化结果。
        return {
            "overall": 0.05,
            "verdict": "empty",
            "dimensions": {"relevance": 0.0, "evidence": 0.0, "clarity": 0.0, "clash": 0.0, "fallacy_risk": 0.0},
            "fallacies": [],
            "evidence_matches": [],
            "tips": ["Write at least one complete sentence that answers the attack."],
            "tips_zh": ["至少写出一句完整的话，正面回应攻击。"],
        }
    # ↓ 相关性：取英文与中文两条攻击文本中较高的一条。
    relevance = max(TFIDF.cosine_texts(clean, attack_text_en), TFIDF.cosine_texts(clean, attack_text_zh))
    # ↓ 语料最佳匹配。
    best_doc = TFIDF.best_document(clean, motion_id)
    # ↓ 证据编号（C01 形式）。
    citation_hits = len(re.findall(r"\bC\d{2}\b", clean, re.IGNORECASE))
    # ↓ 数字与百分比。
    number_hits = len(re.findall(r"\d+(?:\.\d+)?\s*%?", clean))
    # ↓ 来源词。
    source_words = len(
        re.findall(r"(study|report|data|research|survey|according to|percent|研究|报告|数据|调查|统计)", clean,
                   re.IGNORECASE))
    # ↓ 证据密度：三类信号 + 语料匹配。
    evidence_score = _clamp(0.35 * min(1.0, citation_hits / 2.0) + 0.25 * min(1.0, number_hits / 3.0) + 0.20 * min(1.0,
                                                                                                                   source_words / 2.0) + 0.20 *
                            best_doc["score"])
    # ↓ 词数。
    words = tokenize(clean)
    # ↓ 句子切分：中英文句号、问号、感叹号、分号。
    sentences = [item for item in re.split(r"[。！？!?；;.\n]+", clean) if item.strip()]
    # ↓ 平均句长。
    avg_len = len(words) / max(1, len(sentences))
    # ↓ 连接词。
    connectors = len(re.findall(
        r"(because|therefore|however|first|second|although|since|thus|because of|因此|但是|首先|其次|因为|所以|尽管)",
        clean, re.IGNORECASE))
    # ↓ 全大写字母比例（过度强调会降低清晰度）。
    letters = [ch for ch in clean if ch.isalpha()]
    # ↓ 大写比例。
    caps_ratio = (sum(1 for ch in letters if ch.isupper()) / len(letters)) if letters else 0.0
    # ↓ 清晰度：长度适中、句长适中、有连接词、无全大写刷屏。
    length_score = 1.0 if 20 <= len(words) <= 120 else (0.6 if len(words) < 20 else 0.7)
    # ↓ 句长分。
    sentence_score = 1.0 if 6 <= avg_len <= 26 else 0.5
    # ↓ 连接词分。
    connector_score = min(1.0, connectors / 2.0)
    # ↓ 大写惩罚。
    caps_penalty = 0.25 if caps_ratio > 0.5 and len(letters) > 20 else 0.0
    # ↓ 清晰度合成。
    clarity = _clamp(0.45 * length_score + 0.30 * sentence_score + 0.25 * connector_score - caps_penalty)
    # ↓ 关键词重叠。
    attack_tokens = set(tokenize(attack_text_en + " " + attack_text_zh))
    # ↓ 用户 token 集合。
    user_tokens = set(words)
    # ↑ 集合用于 Jaccard。
    # ↓ 交集。
    overlap = len(attack_tokens & user_tokens)
    # ↓ 重叠占攻击关键词比例。
    clash = _clamp(overlap / max(1, min(len(attack_tokens), 18)) / 0.55)
    # ↓ 谬误扫描。
    fallacies = _fallacy_scan(clean)
    # ↓ 谬误风险。
    risk = _fallacy_risk(fallacies)
    # ↓ 总分：相关性 0.32、证据 0.24、清晰度 0.18、交锋 0.16、无谬误 0.10。
    overall = _clamp(0.32 * relevance + 0.24 * evidence_score + 0.18 * clarity + 0.16 * clash + 0.10 * (1.0 - risk))
    # ↓ 评级。
    if overall >= 0.70:
        # ↓ 强。
        verdict = "strong"
    elif overall >= 0.56:
        # ↓ 稳。
        verdict = "solid"
    elif overall >= 0.38:
        # ↓ 待改进。
        verdict = "developing"
    else:
        # ↓ 弱。
        verdict = "weak"
    # ↓ 建议列表。
    tips = []
    # ↓ 中文建议。
    tips_zh = []
    # ↓ 相关性低。
    if relevance < 0.35:
        # ↓ 追加。
        tips.append("Restate the opponent's exact point before answering so the clash is obvious.")
        tips_zh.append("先复述对方的准确观点，再回应，让交锋更清楚。")
    # ↓ 证据低。
    if evidence_score < 0.45:
        # ↓ 追加。
        tips.append("Add one concrete number, study or citation instead of general assertion.")
        tips_zh.append("补充一个具体数字、研究或引用，而不是泛泛断言。")
    # ↓ 清晰度低。
    if clarity < 0.55:
        # ↓ 追加。
        tips.append("Use one claim per sentence and signpost it with because / therefore.")
        tips_zh.append("一句话只放一个主张，并用“因为/所以”标出逻辑。")
    # ↓ 交锋度低。
    if clash < 0.4:
        # ↓ 追加。
        tips.append("Answer the mechanism the opponent challenged, not a related theme.")
        tips_zh.append("回应对方质疑的机制，而不是相关但不同的话题。")
    # ↓ 谬误风险。
    if risk > 0.5:
        # ↓ 追加。
        tips.append("Remove the flagged fallacy: name the evidence, not the person or emotion.")
        tips_zh.append("去掉被标记的谬误：诉诸证据，而不是人身或情绪。")
    # ↓ 没有建议则给正面反馈。
    if not tips:
        # ↓ 追加。
        tips.append("Strong clash. Keep the same structure and add a second independent evidence source.")
        tips_zh.append("交锋有力。保持结构，再补充第二个独立证据来源。")
    # ↓ 证据匹配。
    matches = []
    # ↓ 最佳文档存在。
    if best_doc["id"]:
        # ↓ 引用对象。
        doc = _citation(best_doc["id"])
        # ↓ 存在则加入。
        if doc:
            # ↓ 追加。
            matches.append({"score": best_doc["score"], **doc})
    # ↓ 返回。
    return {
        "overall": round(overall, 4),
        "verdict": verdict,
        "dimensions": {
            "relevance": round(relevance, 4),
            "evidence": round(evidence_score, 4),
            "clarity": round(clarity, 4),
            "clash": round(clash, 4),
            "fallacy_risk": round(risk, 4),
        },
        "fallacies": fallacies,
        "evidence_matches": matches,
        "tips": tips,
        "tips_zh": tips_zh,
        "word_count": len(words),
        "sentence_count": len(sentences),
    }


def _suggest_defense(attack_arg: dict | None, side: str, motion_id: str) -> dict:
    """根据攻击点选择我方最佳回应论点，并生成双语建议稿。"""
    # ↓ 防御：没有攻击点则取对方最强论点。
    if not attack_arg:
        # ↓ 对方。
        opp_side = "con" if side == "pro" else "pro"
        # ↓ 排序。
        ranked = _ranked_arguments(motion_id, opp_side)
        # ↓ 取第一。
        attack_arg = ranked[0] if ranked else {}
    # ↓ 攻击 id。
    attack_id = attack_arg.get("id", "")
    # ↓ 候选：我方直接攻击该论点的论点。
    candidates = _counters_of(attack_id, side)
    # ↓ 没有直接候选则按主题相似度。
    if not candidates:
        # ↓ 攻击标签。
        tags = set(attack_arg.get("tags", []) or [])
        # ↓ 我方候选。
        pool = _ranked_arguments(motion_id, side)
        # ↓ 排序。
        pool.sort(key=lambda arg: len(tags & set(arg.get("tags", []) or [])), reverse=True)
        # ↓ 转成动作结构。
        candidates = [{"arg_id": arg["id"], "weight": _strength(arg["id"]), "kind": "thematic", "rebuttal": None} for
                      arg in pool[:3]]
    # ↓ 无候选则返回空。
    if not candidates:
        # ↓ 防御。
        return {"argument_id": "", "text_en": "No prepared response found.", "text_zh": "未找到可用回应。",
                "evidence": []}
    # ↓ 最佳候选。
    best = candidates[0]
    # ↓ 论点。
    arg = ARG_BY_ID.get(best["arg_id"], {})
    # ↓ 预写反驳。
    rebuttal = best.get("rebuttal") or REBUTTAL_BY_PAIR.get((attack_id, best["arg_id"]))
    # ↓ 证据。
    citations = _citations_for(arg)
    # ↓ 英文稿。
    text_en = (
            "Concede only what is true about their point, then pivot. They say: \"" + str(
        attack_arg.get("claim_en", "")) + "\". "
                                          "Our answer is: " + str(arg.get("claim_en", "")) + " " + str(
        arg.get("warrant_en", ""))
    )
    # ↓ 有预写反驳则追加。
    if rebuttal:
        # ↓ 追加。
        text_en += " " + str(rebuttal.get("text_en", ""))
    # ↓ 有证据则追加引文。
    if citations:
        # ↓ 取第一条。
        first = citations[0]
        # ↓ 追加。
        text_en += " Evidence: " + str(first.get("source", "")) + " (" + str(
            first.get("year", "")) + ") reports that " + str(first.get("quote_en", ""))
    # ↓ 中文稿。
    text_zh = (
            "先承认对方观点中成立的部分，再转向。对方说：“" + str(attack_arg.get("claim_zh", "")) + "”。"
                                                                                                 "我方回应是：" + str(
        arg.get("claim_zh", "")) + " " + str(arg.get("warrant_zh", ""))
    )
    # ↓ 追加反驳。
    if rebuttal:
        # ↓ 追加。
        text_zh += " " + str(rebuttal.get("text_zh", ""))
    # ↓ 追加证据。
    if citations:
        # ↓ 取第一条。
        first = citations[0]
        # ↓ 追加。
        text_zh += " 证据：" + str(first.get("source", "")) + "（" + str(first.get("year", "")) + "）指出：“" + str(
            first.get("quote_zh", "")) + "”。"
    # ↓ 攻击点中的谬误。
    attack_fallacies = _fallacy_scan(str(attack_arg.get("claim_en", "")) + " " + str(attack_arg.get("warrant_en", "")))
    # ↓ 返回。
    return {
        "argument_id": arg.get("id"),
        "claim_en": arg.get("claim_en", ""),
        "claim_zh": arg.get("claim_zh", ""),
        "text_en": text_en,
        "text_zh": text_zh,
        "evidence": citations,
        "attack_fallacies": attack_fallacies,
        "kind": best.get("kind"),
    }


# ============================================================
# 八、会话与评分卡
# ============================================================

SCHEMA = """
         -- ↓ 辩论会话：一次立论、反驳或对练对应一条记录。
         CREATE TABLE IF NOT EXISTS debate_sessions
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
             motion_id
             TEXT
             NOT
             NULL,          -- 辩题 id
             side
             TEXT
             NOT
             NULL
             DEFAULT
             'pro',         -- pro / con
             mode
             TEXT
             NOT
             NULL
             DEFAULT
             'debate',      -- debate / defend / spar
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 列表标题
             speech_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 立论稿
             scorecard_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 评分卡
             turns
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 交锋轮数
             avg_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 平均分
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 更新时间
         );
-- ↓ 对话轮次：保存用户与 AI 的每一轮内容、论点 id 与评分。
         CREATE TABLE IF NOT EXISTS debate_turns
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
             role
             TEXT
             NOT
             NULL,          -- user / ai / system
             content
             TEXT
             NOT
             NULL,          -- 内容
             argument_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 关联论点
             score_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 该轮评分
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES debate_sessions
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_debate_sessions_user ON debate_sessions(user_id, created_at DESC);
-- ↓ 按会话查询轮次。
         CREATE INDEX IF NOT EXISTS idx_debate_turns_session ON debate_turns(session_id, id); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户只能访问自己的，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM debate_sessions WHERE id = ?", (session_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回空。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 返回空。
        return None
    # ↓ 返回。
    return row


def _session_payload(row: dict) -> dict:
    """把数据库行转换为前端结构。"""
    # ↓ 解析立论稿。
    try:
        # ↓ JSON 解析。
        speech = json.loads(row.get("speech_json") or "{}")
    except Exception:
        # ↓ 失败置空。
        speech = {}
    # ↓ 解析评分卡。
    try:
        # ↓ JSON 解析。
        scorecard = json.loads(row.get("scorecard_json") or "{}")
    except Exception:
        # ↓ 失败置空。
        scorecard = {}
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "motion_id": row.get("motion_id"),
        "motion_title": {
            "en": MOTION_BY_ID.get(row.get("motion_id"), {}).get("title_en", row.get("motion_id")),
            "zh": MOTION_BY_ID.get(row.get("motion_id"), {}).get("title_zh", row.get("motion_id")),
        },
        "side": row.get("side"),
        "mode": row.get("mode"),
        "title": row.get("title"),
        "turns": int(row.get("turns", 0)),
        "avg_score": float(row.get("avg_score", 0)),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "speech": speech,
        "scorecard": scorecard,
    }


def _aggregate_scorecard(turns: list[dict]) -> dict:
    """把多轮评分汇总成一张可解释的评分卡。"""
    # ↓ 只取用户轮次且包含评分的。
    graded = []
    # ↓ 遍历。
    for turn in turns:
        # ↓ 只处理用户。
        if turn.get("role") != "user":
            # ↓ 跳过。
            continue
        # ↓ 解析评分。
        try:
            # ↓ JSON。
            score = json.loads(turn.get("score_json") or "{}")
        except Exception:
            # ↓ 跳过坏数据。
            continue
        # ↓ 有 overall 才计入。
        if "overall" in score:
            # ↓ 追加。
            graded.append(score)
    # ↓ 无评分。
    if not graded:
        # ↓ 返回空卡。
        return {
            "overall": 0.0,
            "rounds": 0,
            "empty": True,
            "dimensions": {"relevance": 0, "evidence": 0, "clarity": 0, "clash": 0, "fallacy_risk": 0},
            "fallacies": [],
            "tips": ["Start sparring to receive a scorecard."],
            "tips_zh": ["开始对练后即可获得评分卡。"],
        }
    # ↓ 维度名。
    dims = ["relevance", "evidence", "clarity", "clash", "fallacy_risk"]
    # ↓ 平均维度。
    averages = {}
    # ↓ 逐维。
    for dim in dims:
        # ↓ 取值列表。
        values = [float(item.get("dimensions", {}).get(dim, 0)) for item in graded]
        # ↓ 平均。
        averages[dim] = round(sum(values) / max(1, len(values)), 4)
    # ↓ 平均总分。
    overall = round(sum(float(item.get("overall", 0)) for item in graded) / len(graded), 4)
    # ↓ 谬误汇总。
    fallacy_counts: dict[str, dict] = {}
    # ↓ 遍历评分。
    for item in graded:
        # ↓ 遍历谬误。
        for fallacy in item.get("fallacies", []) or []:
            # ↓ id。
            key = fallacy.get("id", "unknown")
            # ↓ 初始化。
            record = fallacy_counts.setdefault(key, {
                "id": key,
                "name_en": fallacy.get("name_en", key),
                "name_zh": fallacy.get("name_zh", key),
                "count": 0,
                "severity": fallacy.get("severity", "medium"),
            })
            # ↓ 计数。
            record["count"] += 1
    # ↓ 排序后的谬误。
    fallacies = sorted(fallacy_counts.values(), key=lambda item: item["count"], reverse=True)
    # ↓ 最弱维度。
    weakest = min(dims[:4], key=lambda dim: averages.get(dim, 0))
    # ↓ 建议。
    tips = []
    tips_zh = []
    # ↓ 按最弱维度给建议。
    if weakest == "relevance":
        # ↓ 相关性。
        tips.append("Mirror the opponent's wording before answering.")
        tips_zh.append("回应前先复述对方的用词。")
    elif weakest == "evidence":
        # ↓ 证据。
        tips.append("Anchor each response in one citation or number.")
        tips_zh.append("每个回应都锚定一个引用或数字。")
    elif weakest == "clash":
        # ↓ 交锋。
        tips.append("Name the mechanism you are defending, not a nearby theme.")
        tips_zh.append("明确指出你在捍卫的机制，而不是相近话题。")
    else:
        # ↓ 清晰度。
        tips.append("Shorten sentences and use explicit because / therefore links.")
        tips_zh.append("缩短句子，并用明确的“因为/所以”连接。")
    # ↓ 谬误建议。
    if fallacies:
        # ↓ 追加。
        tips.append("Remove the most frequent fallacy: " + fallacies[0]["name_en"] + ".")
        tips_zh.append("优先去掉最高频谬误：" + fallacies[0]["name_zh"] + "。")
    # ↓ 评级。
    verdict = "strong" if overall >= 0.70 else (
        "solid" if overall >= 0.56 else ("developing" if overall >= 0.38 else "weak"))
    # ↓ 返回。
    return {
        "overall": overall,
        "rounds": len(graded),
        "empty": False,
        "verdict": verdict,
        "dimensions": averages,
        "fallacies": fallacies,
        "tips": tips,
        "tips_zh": tips_zh,
        "timeline": [
            {"round": index + 1, "overall": round(float(item.get("overall", 0)), 4)}
            for index, item in enumerate(graded)
        ],
    }


def _update_session_metrics(session_id: int) -> dict:
    """根据轮次重算会话评分卡并写回数据库。"""
    # ↓ 读取轮次。
    turns = db.query("SELECT * FROM debate_turns WHERE session_id = ? ORDER BY id", (session_id,))
    # ↑ 按 id 保证时间顺序。
    # ↓ 汇总。
    scorecard = _aggregate_scorecard(turns)
    # ↓ 用户轮数。
    user_turns = sum(1 for turn in turns if turn.get("role") == "user")
    # ↓ 更新。
    db.execute(
        "UPDATE debate_sessions SET scorecard_json = ?, turns = ?, avg_score = ?, updated_at = ? WHERE id = ?",
        (json.dumps(scorecard, ensure_ascii=False), user_turns, float(scorecard.get("overall", 0)), db.now_iso(),
         session_id),
    )
    # ↓ 返回。
    return scorecard


def _create_session(motion_id: str, side: str, mode: str, title: str, speech: dict | None = None) -> int:
    """创建会话并返回 id。"""
    # ↓ 写入。
    return db.execute(
        "INSERT INTO debate_sessions(user_id, motion_id, side, mode, title, speech_json, scorecard_json, turns, avg_score, created_at, updated_at) VALUES(?,?,?,?,?,?,?,0,0,?,?)",
        (
            g.user["id"],
            motion_id,
            side,
            mode,
            title[:160],
            json.dumps(speech or {}, ensure_ascii=False),
            "{}",
            db.now_iso(),
            db.now_iso(),
        ),
    )


def _insert_turn(session_id: int, role: str, content: str, argument_id: str = "", score: dict | None = None) -> int:
    """写入一条对话轮次。"""
    # ↓ 插入。
    return db.execute(
        "INSERT INTO debate_turns(session_id, role, content, argument_id, score_json, created_at) VALUES(?,?,?,?,?,?)",
        (
            session_id, role, content[:4000], argument_id or "", json.dumps(score or {}, ensure_ascii=False),
            db.now_iso()),
    )


# ============================================================
# 九、接口
# ============================================================

@bp.get("/motions")
@login_required
def list_motions():
    """返回所有辩题、双边立场与论点统计。"""
    # ↓ 结果。
    items = []
    # ↓ 遍历辩题。
    for motion in MOTIONS:
        # ↓ 该辩题论点。
        args = [arg for arg in ARGUMENTS if arg.get("motion") == motion["id"]]
        # ↓ 计数。
        counts = {
            "pro": sum(1 for arg in args if arg.get("side") == "pro"),
            "con": sum(1 for arg in args if arg.get("side") == "con"),
            "fact": sum(1 for arg in args if arg.get("type") == "fact"),
            "value": sum(1 for arg in args if arg.get("type") == "value"),
            "policy": sum(1 for arg in args if arg.get("type") == "policy"),
        }
        # ↓ 最强论点。
        top = max(args, key=lambda arg: _strength(arg["id"])) if args else None
        # ↓ 追加。
        items.append({
            **motion,
            "counts": counts,
            "top_argument": _arg_brief(top["id"]) if top else None,
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "granularity": MOTIONS_DOC.get("version", 1)})


@bp.get("/arguments")
@login_required
def list_arguments():
    """论点库：支持关键词、辩题、立场、类型过滤。"""
    # ↓ 查询参数。
    query = str(request.args.get("q", "")).strip().lower()
    # ↓ 辩题。
    motion_id = str(request.args.get("motion", "")).strip()
    # ↓ 立场。
    side = str(request.args.get("side", "")).strip()
    # ↓ 类型。
    arg_type = str(request.args.get("type", "")).strip()
    # ↓ 结果。
    items = []
    # ↓ 遍历论点。
    for arg in ARGUMENTS:
        # ↓ 过滤辩题。
        if motion_id and arg.get("motion") != motion_id:
            # ↓ 跳过。
            continue
        # ↓ 过滤立场。
        if side and arg.get("side") != side:
            # ↓ 跳过。
            continue
        # ↓ 过滤类型。
        if arg_type and arg.get("type") != arg_type:
            # ↓ 跳过。
            continue
        # ↓ 关键词匹配：主张、理由、标签、证据来源。
        if query:
            # ↓ 拼接可检索文本。
            haystack = " ".join([
                str(arg.get("claim_en", "")),
                str(arg.get("claim_zh", "")),
                str(arg.get("warrant_en", "")),
                str(arg.get("warrant_zh", "")),
                " ".join(arg.get("tags", []) or []),
                " ".join(str(CORPUS_BY_ID.get(cid, {}).get("source", "")) for cid in (arg.get("evidence") or [])),
            ]).lower()
            # ↓ 不包含则跳过。
            if query not in haystack:
                # ↓ 跳过。
                continue
        # ↓ 证据。
        citations = _citations_for(arg)
        # ↓ 追加。
        items.append({
            **_arg_brief(arg["id"]),
            "warrant_en": arg.get("warrant_en", ""),
            "warrant_zh": arg.get("warrant_zh", ""),
            "tags": arg.get("tags", []),
            "core": bool(arg.get("core")),
            "attacks": [_arg_brief(target) for target in (arg.get("attacks") or []) if target in ARG_BY_ID],
            "citations": citations,
            "links": arg.get("links", []),
            "fallacies": arg.get("fallacies", []),
        })
    # ↓ 按强度排序。
    items.sort(key=lambda item: item["strength"], reverse=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": items,
        "total": len(items),
        "all_total": len(ARGUMENTS),
        "motions": [{"id": motion["id"], "title_en": motion["title_en"], "title_zh": motion["title_zh"]} for motion in
                    MOTIONS],
    })


@bp.get("/graph")
@login_required
def argument_graph():
    """返回论点知识图谱（可按辩题与立场过滤），供可视化使用。"""
    # ↓ 过滤参数。
    motion_id = str(request.args.get("motion", "")).strip()
    # ↓ 立场。
    side = str(request.args.get("side", "")).strip()
    # ↓ 选中的论点。
    selected = [arg for arg in ARGUMENTS if
                (not motion_id or arg.get("motion") == motion_id) and (not side or arg.get("side") == side)]
    # ↓ id 集合。
    ids = {arg["id"] for arg in selected}
    # ↓ 节点。
    nodes = [_arg_brief(arg["id"]) | {"core": bool(arg.get("core")), "tags": arg.get("tags", [])} for arg in selected]
    # ↑ 字典合并保留论点摘要并补充图属性。
    # ↓ 边。
    edges = []
    # ↓ 攻击边。
    for arg in selected:
        # ↓ 目标。
        for target in arg.get("attacks") or []:
            # ↓ 目标在选中集合内才加入。
            if target in ids:
                # ↓ 追加。
                edges.append({"source": arg["id"], "target": target, "relation": "attacks",
                              "weight": round(_strength(arg["id"]), 3)})
    # ↓ 证据节点与引用边。
    evidence_seen = set()
    # ↓ 遍历。
    for arg in selected:
        # ↓ 证据。
        for cid in arg.get("evidence") or []:
            # ↓ 节点只加一次。
            if cid not in evidence_seen:
                # ↓ 标记。
                evidence_seen.add(cid)
                # ↓ 引用对象。
                doc = _citation(cid)
                # ↓ 存在则加入。
                if doc:
                    # ↓ 证据节点。
                    nodes.append(
                        {"id": cid, "label_en": doc["title_en"], "label_zh": doc["title_zh"], "side": "evidence",
                         "type": "evidence", "strength": doc.get("credibility", 0)})
            # ↓ 引用边。
            edges.append({"source": arg["id"], "target": cid, "relation": "cites", "weight": 1.0})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "arguments": len(selected),
            "evidence": len(evidence_seen),
            "attack_edges": sum(1 for edge in edges if edge["relation"] == "attacks"),
            "kg_nodes": len(KG.nodes),
            "kg_edges": sum(len(value) for value in KG.edges.values()),
        },
    })


@bp.post("/build-case")
@login_required
def build_case():
    """构建立论稿并保存会话。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 辩题。
    motion_id = str(data.get("motion_id", "")).strip()
    # ↓ 立场。
    side = str(data.get("side", "pro")).strip()
    # ↓ 校验。
    if motion_id not in MOTION_BY_ID:
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_motion", "message": "Unknown motion."}), 400
    # ↓ 校验立场。
    if side not in ("pro", "con"):
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_side", "message": "Side must be pro or con."}), 400
    # ↓ 生成。
    speech = _build_case_data(motion_id, side)
    # ↓ 标题。
    motion = MOTION_BY_ID[motion_id]
    # ↓ 标题文本。
    title = motion["title_en"] + " · " + ("Pro" if side == "pro" else "Con")
    # ↓ 创建会话。
    session_id = _create_session(motion_id, side, "debate", title, speech)
    # ↓ 审计。
    db.write_audit("debate.build_case", "session=" + str(session_id) + " motion=" + motion_id + " side=" + side)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "motion": {"id": motion_id, "title_en": motion["title_en"], "title_zh": motion["title_zh"],
                   "debate_type": motion.get("debate_type")},
        "side": side,
        "speech": speech,
        "scorecard": _aggregate_scorecard([]),
    })


@bp.post("/attack-plan")
@login_required
def attack_plan():
    """运行极小极大 + α-β 与 MCTS，返回对手最强攻击和我方策略。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 辩题。
    motion_id = str(data.get("motion_id", "")).strip()
    # ↓ 立场。
    side = str(data.get("side", "pro")).strip()
    # ↓ 深度：限制在 2-5，避免指数爆炸。
    depth = max(2, min(5, int(data.get("depth", 4) or 4)))
    # ↓ MCTS 迭代次数：限制在 40-600。
    iterations = max(40, min(600, int(data.get("iterations", 220) or 220)))
    # ↓ 校验。
    if motion_id not in MOTION_BY_ID or side not in ("pro", "con"):
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_request", "message": "Valid motion_id and side are required."}), 400
    # ↓ 候选根论点：分析我方前三条立论，找出最脆弱的一条。
    roots = _ranked_arguments(motion_id, side)[:3]
    # ↓ 无根论点。
    if not roots:
        # ↓ 400。
        return jsonify({"ok": False, "error": "no_arguments", "message": "No arguments for this motion and side."}), 400
    # ↓ 游戏实例：所有根共用同一深度与分支上限。
    game = DebateGame(side, max_depth=depth, max_branch=5)
    # ↓ 总搜索预算。
    budget = {"nodes": 0, "pruned": 0}
    # ↓ 每条根论点的搜索结果。
    per_root = []
    # ↓ 遍历根论点。
    for candidate_root in roots:
        # ↓ 根状态：对手先行动，寻找对我方最不利的攻击。
        root_state = {"path": [candidate_root["id"]], "turn": -1, "depth": 0}
        # ↓ 单根预算。
        local_budget = {"nodes": 0, "pruned": 0}
        # ↓ 运行搜索树。
        tree = _tree_search(game, root_state, depth, -1, -math.inf, math.inf, local_budget, max_children=5)
        # ↓ 累计节点。
        budget["nodes"] = int(budget.get("nodes", 0)) + int(local_budget.get("nodes", 0))
        # ↓ 累计剪枝。
        budget["pruned"] = int(budget.get("pruned", 0)) + int(local_budget.get("pruned", 0))
        # ↓ 保存。
        per_root.append({"root": candidate_root, "state": root_state, "tree": tree, "budget": local_budget})
    # ↓ 选择最脆弱的根：根节点 our_score 越低，说明对手的最强攻击越有效。
    focus = min(per_root, key=lambda item: float(item["tree"].get("our_score", 0)))
    # ↓ 聚焦根论点。
    root = focus["root"]
    # ↓ 聚焦根状态。
    root_state = focus["state"]
    # ↓ 聚焦搜索树。
    tree = focus["tree"]
    # ↓ 根节点渲染。
    root_payload = _node_payload(root["id"], tree)
    # ↓ 对手攻击线。
    attacks = []
    # ↓ 遍历每条根的对手动作，合并成统一排行。
    for entry in per_root:
        # ↓ 该根。
        entry_root = entry["root"]
        # ↓ 该根的子节点（对手动作）。
        for child in entry["tree"].get("children", []):
            # ↓ 动作。
            action = child.get("action") or {}
            # ↓ 论点。
            arg = ARG_BY_ID.get(child.get("id"), {})
            # ↓ 主变线。
            line = _principal_line(child)
            # ↓ 我方最佳回应：主变线第一步。
            response = line[0] if line else None
            # ↓ 预写反驳：被攻击论点 -> 我方回应论点。
            rebuttal = REBUTTAL_BY_PAIR.get((child.get("id"), response.get("arg_id"))) if response else None
            # ↓ 追加。
            attacks.append({
                "action": action,
                "root": _arg_brief(entry_root["id"]),
                "attack": _arg_brief(child.get("id", "")),
                "claim_en": arg.get("claim_en", ""),
                "claim_zh": arg.get("claim_zh", ""),
                "warrant_en": arg.get("warrant_en", ""),
                "warrant_zh": arg.get("warrant_zh", ""),
                "evidence": _citations_for(arg),
                "our_score": child.get("our_score"),
                "line": line,
                "best_response": response,
                "kind": action.get("kind", "attack"),
                "fallacies": _fallacy_scan(str(arg.get("claim_en", "")) + " " + str(arg.get("warrant_en", ""))),
                "rebuttal_hint": rebuttal,
            })
    # ↓ 同一对手论点可能攻击多个根，只保留“对我方最不利”的那条。
    deduped: dict[str, dict] = {}
    # ↓ 遍历。
    for item in attacks:
        # ↓ 键。
        key = item["attack"]["id"]
        # ↓ 首次出现或更低分则替换。
        if key not in deduped or float(item.get("our_score", 0)) < float(deduped[key].get("our_score", 0)):
            # ↓ 记录。
            deduped[key] = item
    # ↓ 去重后的攻击线。
    attacks = list(deduped.values())
    # ↓ 按我方分数升序：越低说明对手越强。
    attacks.sort(key=lambda item: float(item.get("our_score", 0)))
    # ↓ 如果全局最强攻击来自另一条根论点，则把展示与策略焦点切换到那条根，保证状态合法。
    if attacks and attacks[0]["root"]["id"] != root["id"]:
        # ↓ 找到对应根。
        matched = next((item for item in per_root if item["root"]["id"] == attacks[0]["root"]["id"]), None)
        # ↓ 存在则切换。
        if matched:
            # ↓ 根论点。
            root = matched["root"]
            # ↓ 根状态。
            root_state = matched["state"]
            # ↓ 搜索树。
            tree = matched["tree"]
            # ↓ 重新渲染根节点。
            root_payload = _node_payload(root["id"], tree)
    # ↓ MCTS 对手选择：从最脆弱根开始。
    mcts_opp = search.mcts(root_state, game, iterations=iterations, seed=28)
    # ↓ 对手动作。
    mcts_action = mcts_opp.get("action")
    # ↓ 对手动作摘要。
    mcts_attack = _arg_brief(
        mcts_action.get("arg_id") if isinstance(mcts_action, dict) else "") if mcts_action else None
    # ↓ 我方策略：从对手最强攻击之后的局面开始规划。
    strategy = {"line": [], "visits": 0, "final_depth": 0}
    # ↓ 有攻击线则继续。
    if attacks:
        # ↓ 最强攻击动作。
        strongest = attacks[0].get("action")
        # ↓ 存在则构造我方回合。
        if strongest:
            # ↓ 应用对手动作。
            reply_state = game.apply(root_state, strongest, -1)
            # ↓ MCTS 多轮规划。
            strategy = _plan_with_mcts(game, reply_state, plies=3, iterations=max(60, iterations // 2))
    # ↓ 我方回应摘要。
    response_brief = _arg_brief(strategy["line"][0]["arg_id"]) if strategy["line"] else None
    # ↓ 审计。
    db.write_audit("debate.attack_plan",
                   "motion=" + motion_id + " side=" + side + " depth=" + str(depth) + " nodes=" + str(
                       budget.get("nodes")))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "motion": {"id": motion_id, "title_en": MOTION_BY_ID[motion_id]["title_en"],
                   "title_zh": MOTION_BY_ID[motion_id]["title_zh"]},
        "side": side,
        "root": _arg_brief(root["id"]),
        "root_state": {"path": root_state["path"], "turn": root_state["turn"]},
        "minimax": {
            "depth": depth,
            "nodes": int(budget.get("nodes", 0)),
            "pruned": int(budget.get("pruned", 0)),
            "roots_analyzed": [item["root"]["id"] for item in per_root],
            "root_score": tree.get("our_score"),
            "best_attack": attacks[0]["attack"] if attacks else None,
            "best_attack_our_score": attacks[0]["our_score"] if attacks else None,
            "lines": attacks[:5],
        },
        "mcts": {
            "iterations": iterations,
            "attack": mcts_attack,
            "visits": int(mcts_opp.get("visits", 0)),
            "value": round(float(mcts_opp.get("value", 0)), 4),
            "strategy": strategy["line"],
            "strategy_visits": strategy["visits"],
        },
        "best_response": response_brief,
        "tree": root_payload,
        "evaluation": {
            "weights": GAME_WEIGHTS,
            "note": "Leaf evaluation combines argument strength, evidence coverage, fallacy penalty, depth decay and initiative.",
        },
    })


@bp.post("/defend")
@login_required
def defend():
    """评分用户反驳，并给出建议防守；可选写入会话。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 辩题。
    motion_id = str(data.get("motion_id", "")).strip()
    # ↓ 立场。
    side = str(data.get("side", "pro")).strip()
    # ↓ 文本。
    text = str(data.get("text", "")).strip()
    # ↓ 攻击 id。
    attack_id = str(data.get("attack_id", "")).strip()
    # ↓ 会话 id。
    session_id = int(data.get("session_id", 0) or 0)
    # ↓ 校验辩题。
    if motion_id not in MOTION_BY_ID or side not in ("pro", "con"):
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_request", "message": "Valid motion_id and side are required."}), 400
    # ↓ 文本不能为空。
    if not text:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Rebuttal text is required."}), 400
    # ↓ 攻击论点。
    attack_arg = ARG_BY_ID.get(attack_id) if attack_id else None
    # ↓ 没有指定则取对方最强论点。
    if not attack_arg:
        # ↓ 对方。
        opp_side = "con" if side == "pro" else "pro"
        # ↓ 排序。
        ranked = _ranked_arguments(motion_id, opp_side)
        # ↓ 取第一。
        attack_arg = ranked[0] if ranked else None
    # ↓ 评分。
    grade = _grade_rebuttal(text, attack_arg, motion_id, side)
    # ↓ 建议防守。
    defense = _suggest_defense(attack_arg, side, motion_id)
    # ↓ 若没有会话则创建。
    if not session_id:
        # ↓ 标题。
        title = MOTION_BY_ID[motion_id]["title_en"] + " · defense drill"
        # ↓ 创建。
        session_id = _create_session(motion_id, side, "defend", title, {})
    else:
        # ↓ 校验归属。
        row = _owned_session(session_id)
        # ↓ 无权。
        if not row:
            # ↓ 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 写入用户轮次。
    _insert_turn(session_id, "user", text, attack_arg.get("id", "") if attack_arg else "", grade)
    # ↓ 建议文本按语言选择。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 建议内容。
    suggested = defense["text_zh"] if locale == "zh" else defense["text_en"]
    # ↓ 写入 AI 轮次。
    _insert_turn(session_id, "ai", suggested, defense.get("argument_id", ""), {})
    # ↓ 重算评分卡。
    scorecard = _update_session_metrics(session_id)
    # ↓ 审计。
    db.write_audit("debate.defend", "session=" + str(session_id) + " score=" + str(grade["overall"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "grade": grade,
        "suggested_defense": defense,
        "attack": _arg_brief(attack_arg["id"]) if attack_arg else None,
        "scorecard": scorecard,
    })


def _pick_ai_argument(motion_id: str, side: str, user_text: str, used_ids: set) -> dict:
    """为 AI 选择下一轮论点：语义相关、强度高、未被使用。"""
    # ↓ 对方立场。
    opp_side = "con" if side == "pro" else "pro"
    # ↓ 候选。
    pool = [arg for arg in ARGUMENTS if arg.get("motion") == motion_id and arg.get("side") == opp_side]
    # ↓ 优先未使用。
    fresh = [arg for arg in pool if arg.get("id") not in used_ids] or pool
    # ↓ 打分。
    scored = []
    # ↓ 遍历。
    for arg in fresh:
        # ↓ 语义相关。
        sim = TFIDF.similarity_to_arg(user_text, arg)
        # ↓ 综合分：相关 + 强度 + 核心加权。
        score = 0.55 * sim + 0.35 * _strength(arg["id"]) + (0.10 if arg.get("core") else 0.0)
        # ↓ 追加。
        scored.append((score, arg))
    # ↓ 排序。
    scored.sort(key=lambda item: item[0], reverse=True)
    # ↓ 返回最佳。
    return scored[0][1] if scored else {}


def _ai_reply(arg: dict, locale: str) -> str:
    """把论点转成有压迫感的对练回复。"""
    # ↓ 防御。
    if not arg:
        # ↓ 兜底。
        return "Make a specific claim so I can attack it." if locale != "zh" else "请给出一个明确主张，我才能攻击它。"
    # ↓ 证据。
    citations = _citations_for(arg)
    # ↓ 中文分支。
    if locale == "zh":
        # ↓ 基础。
        text = "我反问你：“" + str(arg.get("claim_zh", "")) + "”。" + str(arg.get("warrant_zh", ""))
        # ↓ 有证据则追加。
        if citations:
            # ↓ 第一条。
            first = citations[0]
            # ↓ 追加。
            text += " " + str(first.get("source", "")) + "（" + str(first.get("year", "")) + "）指出：“" + str(
                first.get("quote_zh", "")) + "”。"
        # ↓ 追问。
        text += " 请正面回应这一点，而不是换一个话题。"
        # ↓ 返回。
        return text
    # ↓ 英文分支。
    text = "I press you on this: \"" + str(arg.get("claim_en", "")) + "\" " + str(arg.get("warrant_en", ""))
    # ↓ 有证据则追加英文引文。
    if citations:
        # ↓ 第一条。
        first = citations[0]
        # ↓ 追加。
        text += " " + str(first.get("source", "")) + " (" + str(first.get("year", "")) + ") reports that " + str(
            first.get("quote_en", ""))
    # ↓ 追问。
    text += " Answer that specific mechanism, not a nearby theme."
    # ↓ 返回。
    return text


@bp.post("/spar")
@login_required
def spar():
    """回合制对练：用户发言 → 评分 → AI 攻击 → 更新评分卡。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 会话 id。
    session_id = int(data.get("session_id", 0) or 0)
    # ↓ 文本。
    message = str(data.get("message", "")).strip()
    # ↓ 语言。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 文本非空。
    if not message:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Message is required."}), 400
    # ↓ 会话行。
    row = None
    # ↓ 指定会话时校验。
    if session_id:
        # ↓ 读取。
        row = _owned_session(session_id)
        # ↓ 无权。
        if not row:
            # ↓ 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    else:
        # ↓ 新建会话需要辩题与立场。
        motion_id = str(data.get("motion_id", "")).strip()
        # ↓ 立场。
        side = str(data.get("side", "pro")).strip()
        # ↓ 校验。
        if motion_id not in MOTION_BY_ID or side not in ("pro", "con"):
            # ↓ 400。
            return jsonify({"ok": False, "error": "bad_request",
                            "message": "motion_id and side are required to start a session."}), 400
        # ↓ 标题。
        title = MOTION_BY_ID[motion_id]["title_en"] + " · sparring"
        # ↓ 创建。
        session_id = _create_session(motion_id, side, "spar", title, {})
        # ↓ 重新读取。
        row = _owned_session(session_id)
    # ↓ 会话参数。
    motion_id = row["motion_id"]
    # ↓ 立场。
    side = row["side"]
    # ↓ 已有轮次。
    turns = db.query("SELECT * FROM debate_turns WHERE session_id = ? ORDER BY id", (session_id,))
    # ↓ 已使用论点。
    used_ids = {turn.get("argument_id") for turn in turns if turn.get("argument_id")}
    # ↓ 上一条 AI 论点 id。
    last_ai = next(
        (turn.get("argument_id") for turn in reversed(turns) if turn.get("role") == "ai" and turn.get("argument_id")),
        "")
    # ↓ 评分上下文：优先上一条 AI 攻击，否则按语义挑一条对手论点。
    attack_arg = ARG_BY_ID.get(last_ai) if last_ai else None
    # ↓ 没有则用 AI 选点逻辑挑一条“假想攻击”。
    if not attack_arg:
        # ↓ 选择。
        attack_arg = _pick_ai_argument(motion_id, side, message, used_ids)
    # ↓ 评分。
    grade = _grade_rebuttal(message, attack_arg, motion_id, side)
    # ↓ 写入用户轮次。
    _insert_turn(session_id, "user", message, attack_arg.get("id", "") if attack_arg else "", grade)
    # ↓ 选择 AI 下一轮论点。
    ai_arg = _pick_ai_argument(motion_id, side, message, used_ids | {attack_arg.get("id", "")})
    # ↓ 生成回复。
    reply = _ai_reply(ai_arg, locale)
    # ↓ 写入 AI 轮次。
    _insert_turn(session_id, "ai", reply, ai_arg.get("id", ""), {})
    # ↓ 重算评分卡。
    scorecard = _update_session_metrics(session_id)
    # ↓ 审计。
    db.write_audit("debate.spar", "session=" + str(session_id) + " score=" + str(grade["overall"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "reply": reply,
        "ai_argument": _arg_brief(ai_arg["id"]) if ai_arg else None,
        "grade": grade,
        "scorecard": scorecard,
        "turn": len(turns) + 2,
    })


@bp.get("/scorecard")
@login_required
def scorecard():
    """返回指定会话（或最近一次会话）的评分卡。"""
    # ↓ 查询参数。
    session_id = int(request.args.get("session_id", 0) or 0)
    # ↓ 未指定则取最近一条。
    if not session_id:
        # ↓ 管理员可看全部。
        if g.user["role"] == "admin":
            # ↓ 查询。
            row = db.query("SELECT id FROM debate_sessions ORDER BY id DESC LIMIT 1", one=True)
        else:
            # ↓ 个人。
            row = db.query("SELECT id FROM debate_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],),
                           one=True)
        # ↓ 不存在。
        if not row:
            # ↓ 返回空卡。
            return jsonify({"ok": True, "scorecard": _aggregate_scorecard([]), "session": None})
        # ↓ 会话 id。
        session_id = int(row["id"])
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 汇总。
    card = _update_session_metrics(session_id)
    # ↓ 返回。
    return jsonify({"ok": True, "scorecard": card, "session": _session_payload(row)})


@bp.get("/sessions")
@login_required
def list_sessions():
    """列出历史会话（管理员可加 all=1 查看全部）。"""
    # ↓ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部。
        rows = db.query("SELECT * FROM debate_sessions ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 个人。
        rows = db.query("SELECT * FROM debate_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 轻量列表。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 辩题。
        motion = MOTION_BY_ID.get(row["motion_id"], {})
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "motion_id": row["motion_id"],
            "motion_title": {"en": motion.get("title_en", row["motion_id"]),
                             "zh": motion.get("title_zh", row["motion_id"])},
            "side": row["side"],
            "mode": row["mode"],
            "title": row["title"],
            "turns": row["turns"],
            "avg_score": row["avg_score"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/sessions/<int:session_id>")
@login_required
def get_session(session_id: int):
    """返回会话详情、轮次与评分卡。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 轮次。
    turns = db.query("SELECT * FROM debate_turns WHERE session_id = ? ORDER BY id", (session_id,))
    # ↓ 解析每轮评分。
    for turn in turns:
        # ↓ 解析。
        try:
            # ↓ JSON。
            turn["score"] = json.loads(turn.get("score_json") or "{}")
        except Exception:
            # ↓ 失败置空。
            turn["score"] = {}
        # ↓ 删除原始字段，减少响应。
        turn.pop("score_json", None)
    # ↓ 返回。
    return jsonify({"ok": True, "session": _session_payload(row), "turns": turns})


@bp.delete("/sessions/<int:session_id>")
@login_required
def delete_session(session_id: int):
    """删除会话及其轮次。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除轮次。
    db.execute("DELETE FROM debate_turns WHERE session_id = ?", (session_id,))
    # ↓ 删除会话。
    db.execute("DELETE FROM debate_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("debate.delete", "session=" + str(session_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的辩论统计与模型概况。"""
    # ↓ 会话总数。
    total = db.query("SELECT COUNT(*) AS c FROM debate_sessions WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 有评分的会话。
    graded = db.query(
        "SELECT COUNT(*) AS c, AVG(avg_score) AS a, MAX(avg_score) AS m FROM debate_sessions WHERE user_id = ? AND avg_score > 0",
        (g.user["id"],), one=True)
    # ↓ 按辩题。
    by_motion = db.query(
        "SELECT motion_id, COUNT(*) AS c, AVG(avg_score) AS a FROM debate_sessions WHERE user_id = ? GROUP BY motion_id ORDER BY c DESC",
        (g.user["id"],),
    )
    # ↓ 按立场。
    by_side = db.query(
        "SELECT side, COUNT(*) AS c FROM debate_sessions WHERE user_id = ? GROUP BY side",
        (g.user["id"],),
    )
    # ↓ 按模式。
    by_mode = db.query(
        "SELECT mode, COUNT(*) AS c FROM debate_sessions WHERE user_id = ? GROUP BY mode",
        (g.user["id"],),
    )
    # ↓ 最近评分趋势：取最近 12 条有评分的会话。
    trend_rows = db.query(
        "SELECT id, avg_score, created_at FROM debate_sessions WHERE user_id = ? AND avg_score > 0 ORDER BY id DESC LIMIT 12",
        (g.user["id"],),
    )
    # ↓ 反转成时间正序。
    trend = [
        {"id": row["id"], "score": round(float(row["avg_score"]), 4), "created_at": row["created_at"]}
        for row in reversed(trend_rows)
    ]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "graded": graded["c"] or 0,
        "avg_score": round(float(graded["a"] or 0), 4),
        "best_score": round(float(graded["m"] or 0), 4),
        "by_motion": [
            {
                "motion_id": row["motion_id"],
                "title_en": MOTION_BY_ID.get(row["motion_id"], {}).get("title_en", row["motion_id"]),
                "title_zh": MOTION_BY_ID.get(row["motion_id"], {}).get("title_zh", row["motion_id"]),
                "count": row["c"],
                "avg_score": round(float(row["a"] or 0), 4),
            }
            for row in by_motion
        ],
        "by_side": by_side,
        "by_mode": by_mode,
        "trend": trend,
        "knowledge": {
            "motions": len(MOTIONS),
            "arguments": len(ARGUMENTS),
            "evidence": len(CORPUS),
            "rebuttals": len(REBUTTALS),
            "fallacies": len(FALLACIES),
            "attack_edges": sum(len(arg.get("attacks", []) or []) for arg in ARGUMENTS),
        },
        "model": {
            "name": MODEL.get("name", "debate argument strength model"),
            "accuracy": MODEL_METRICS.get("logistic_accuracy", 0),
            "f1": MODEL_METRICS.get("logistic_f1", 0),
            "r2": MODEL_METRICS.get("ridge_r2", 0),
            "features": len(MODEL_FEATURES),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型指标、系数、博弈评估权重与检索规模。"""
    # ↓ 特征名与系数配对。
    coefficients = []
    # ↓ 系数数组与特征名长度一致时逐项配对。
    if RIDGE_COEF.size and len(MODEL_FEATURES) == RIDGE_COEF.size:
        # ↓ 遍历。
        for name, value in zip(MODEL_FEATURES, RIDGE_COEF):
            # ↓ 追加。
            coefficients.append({"feature": name, "weight": round(float(value), 6)})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": MODEL.get("name", "debate argument strength model"),
        "features": MODEL_FEATURES,
        "coefficients": coefficients,
        "intercept": round(float(RIDGE_INTERCEPT), 6),
        "metrics": MODEL_METRICS,
        "game_eval": GAME_WEIGHTS,
        "scoring": MODEL.get("scoring", {}),
        "tfidf": {
            "vocabulary": len(TFIDF.vocab),
            "documents": len(TFIDF.documents),
            "lsa_components": (MODEL.get("tfidf", {}) or {}).get("lsa_components", 0),
            "explained_variance": (MODEL.get("tfidf", {}) or {}).get("explained_variance", 0),
        },
        "graph": {
            "nodes": len(KG.nodes),
            "edges": sum(len(value) for value in KG.edges.values()),
            "arguments": len(ARGUMENTS),
            "attack_edges": sum(len(arg.get("attacks", []) or []) for arg in ARGUMENTS),
        },
        "trained_at": MODEL.get("trained_at", ""),
        "note": MODEL.get("note", ""),
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的会话、辩题分布与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden"}), 403
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM debate_sessions", one=True)["c"]
    # ↓ 活跃用户。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM debate_sessions", one=True)["c"]
    # ↓ 平均分。
    avg = db.query("SELECT AVG(avg_score) AS a FROM debate_sessions WHERE avg_score > 0", one=True)["a"]
    # ↓ 按辩题。
    by_motion = db.query("SELECT motion_id, COUNT(*) AS c FROM debate_sessions GROUP BY motion_id ORDER BY c DESC")
    # ↓ 按立场。
    by_side = db.query("SELECT side, COUNT(*) AS c FROM debate_sessions GROUP BY side")
    # ↓ 最近记录。
    recent = db.query(
        "SELECT s.id, s.motion_id, s.side, s.mode, s.avg_score, s.turns, s.created_at, u.username "
        "FROM debate_sessions s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 20"
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "avg_score": round(float(avg or 0), 4),
        "by_motion": by_motion,
        "by_side": by_side,
        "recent": recent,
        "knowledge": {
            "arguments": len(ARGUMENTS),
            "evidence": len(CORPUS),
            "fallacies": len(FALLACIES),
        },
    })


# ============================================================
# 十、注册与种子
# ============================================================

def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)


def seed(conn) -> None:
    """创建业务表并写入演示会话（仅当表为空）。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 检查是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM debate_sessions").fetchone()[0]
    # ↓ 有数据则返回，保证幂等。
    if count:
        # ↓ 结束。
        return
    # ↓ 找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username = 'demo'").fetchone()
    # ↓ 找不到则结束。
    if not demo:
        # ↓ 结束。
        return
    # ↓ 生成示例立论。
    speech = _build_case_data("ai_good", "pro")
    # ↓ 标题。
    title = "AI does more good than harm · Pro"
    # ↓ 插入会话。
    cur = conn.execute(
        "INSERT INTO debate_sessions(user_id, motion_id, side, mode, title, speech_json, scorecard_json, turns, avg_score, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            demo[0], "ai_good", "pro", "debate", title, json.dumps(speech, ensure_ascii=False), "{}", 2, 0.71,
            db.now_iso(),
            db.now_iso()),
    )
    # ↓ 会话 id。
    session_id = cur.lastrowid
    # ↓ 示例用户反驳。
    sample_rebuttal = (
        "The productivity evidence is strong, but the opposition is right that gains are concentrated. "
        "C01 shows investment at 252 billion dollars, yet C10 shows ownership is concentrated, so the proposition "
        "must pair innovation with redistribution rather than deny the distribution problem."
    )
    # ↓ 评分。
    grade = _grade_rebuttal(sample_rebuttal, ARG_BY_ID.get("B01"), "ai_good", "pro")
    # ↓ 插入用户轮次。
    conn.execute(
        "INSERT INTO debate_turns(session_id, role, content, argument_id, score_json, created_at) VALUES(?,?,?,?,?,?)",
        (session_id, "user", sample_rebuttal, "B01", json.dumps(grade, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 建议防守。
    defense = _suggest_defense(ARG_BY_ID.get("B01"), "pro", "ai_good")
    # ↓ 插入 AI 轮次。
    conn.execute(
        "INSERT INTO debate_turns(session_id, role, content, argument_id, score_json, created_at) VALUES(?,?,?,?,?,?)",
        (session_id, "ai", defense.get("text_en", ""), defense.get("argument_id", ""), "{}", db.now_iso()),
    )
    # ↓ 汇总示例评分卡。
    card = _aggregate_scorecard([
        {"role": "user", "score_json": json.dumps(grade, ensure_ascii=False)},
    ])
    # ↓ 写回。
    conn.execute(
        "UPDATE debate_sessions SET scorecard_json = ?, turns = 1, avg_score = ? WHERE id = ?",
        (json.dumps(card, ensure_ascii=False), float(card.get("overall", 0)), session_id),
    )
    # ↑ 演示会话让首次打开历史页就有内容。
