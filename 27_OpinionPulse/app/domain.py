# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中文数据字典，必须使用 UTF-8。

"""
domain.py —— 网络舆情监测仪表盘的业务后端。

业务闭环：
1. 三个校园热点事件（食堂涨价、图书馆预约、电动车禁令）作为监测对象；
2. 演示帖子在首次启动时由训练好的 TF-IDF + 线性 SVM 逐条判定情感；
3. “模拟实时流”按游标批量注入新帖子，每次都用真实模型重新推理；
4. K-Means 与 GMM/EM 在事件内部发现子话题簇（价格、卫生、排队……）；
5. 注意力池化用“TF-IDF 相关度 × 情感显著度”聚合关键词，作为简报重点；
6. 阈值规则检测负面比例、声量突增与情绪走低，生成预警并可确认；
7. 简报生成、文章导入、历史记录、个人统计、管理员总览全部落库并写审计。

所有接口位于 /api/domain/opinion 下，默认需要登录；管理员接口额外要求 admin 角色。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import csv  # ↑ 解析用户导入的 CSV。
import io  # ↑ 把字符串包装成文件对象，供 csv 读取。
import json  # ↑ 读写模型、关键词与指标 JSON。
import math  # ↑ 注意力池化中的对数与指数运算。
import os  # ↑ 拼接模型与种子文件路径。
import random  # ↑ 为模拟流生成可复现的互动量。
import re  # ↑ 清理导入文本中的多余空白。
from datetime import datetime, timedelta, timezone  # ↑ 时间戳、窗口与分桶。

import numpy as np  # ↑ 向量化推理与聚类距离计算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户与请求对象。

from . import config, db  # ↑ 路径配置与 SQLite 数据层。
from .auth import admin_required, login_required  # ↑ 登录与管理员校验装饰器。
from .core import nlp  # ↑ 分词、TF-IDF、情感词典与关键词抽取。
from .core.ml import GMM, KMeans  # ↑ 高斯混合模型（EM）与 K-Means。

# ↓ 业务蓝图：所有接口统一以 /api/domain/opinion 开头，避免与平台路由冲突。
bp = Blueprint("opinion", __name__, url_prefix="/api/domain/opinion")

# ------------------------------ 常量与词表 ------------------------------

# ↓ 平台代码：与前端 i18n 的标签一一对应。
PLATFORMS = ["weibo", "xiaohongshu", "zhihu", "douyin"]
# ↓ 校区/区域代码：用于区域分布图。
REGIONS = ["east", "west", "south", "north", "off_campus"]
# ↓ 情感类别顺序：与训练脚本保存的 SVM 列顺序一致。
SENTIMENTS = ["negative", "neutral", "positive"]
# ↓ 模拟流的作者池：轮换使用，避免所有帖子作者相同。
STREAM_AUTHORS = [
    "校园观察君", "东区小王", "图书馆常客", "食堂测评员", "骑车去上课", "夜猫子小林",
    "匿名同学07", "考研冲刺中", "实验室打工人", "宿舍长阿明", "南区干饭王", "通勤两公里",
]
# ↓ 默认预警阈值：可在界面上修改并写入 settings 表。
DEFAULT_THRESHOLDS = {
    "negative_ratio": 0.35,  # ↑ 24 小时负面占比达到 35% 触发（校园舆情更敏感）。
    "volume_spike": 1.6,  # ↑ 24 小时声量达到近 7 日日均的 1.6 倍触发。
    "avg_score": -0.20,  # ↑ 最近 6 小时平均情感低于 -0.20 触发。
}

# ↓ 子议题配置缓存：事件代码 → 子议题列表。
_ASPECTS_BY_TOPIC: dict[str, list[dict]] = {}
# ↓ 事件配置缓存：事件代码 → 事件字典。
_TOPIC_BY_CODE: dict[str, dict] = {}
# ↓ 三个事件的完整列表（用于接口返回）。
_TOPICS: list[dict] = []
# ↓ 语料文件：包含背景新闻、模拟流模板与通用评价词。
_CORPUS: dict = {}
# ↓ 领域关键词词典（全局去重），用于注意力池化。
_DOMAIN_TERMS: list[str] = []
# ↓ 停用词集合：用于过滤通用关键词兜底结果。
_STOPWORDS: set = set()
# ↓ 模型缓存：只加载一次，后续请求复用。
_MODEL: dict = {"ready": False, "vectorizer": None, "W": None, "b": None, "classes": [], "raw": {}}
# ↓ 聚类结果缓存：键包含事件、用户与帖子数量，帖子变化时自动失效。
_CLUSTER_CACHE: dict = {}


def _read_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证程序仍可启动。"""
    # ↓ 用 try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 任何失败都退化为默认值。
        return default


def _load_seed_definitions() -> None:
    """加载事件、子议题与关键词词典（模块导入时执行一次）。"""
    # ↓ 声明要修改的模块级变量。
    global _TOPICS, _TOPIC_BY_CODE, _ASPECTS_BY_TOPIC, _DOMAIN_TERMS, _CORPUS, _STOPWORDS
    # ↓ 读取事件定义。
    _TOPICS = _read_json(os.path.join(config.SEED_DIR, "topics.json"), [])
    # ↓ 读取语料与通用评价词。
    _CORPUS = _read_json(os.path.join(config.SEED_DIR, "corpus.json"), {})
    # ↓ 建立事件索引。
    for topic in _TOPICS:
        # ↓ 事件代码。
        code = str(topic.get("code", ""))
        # ↓ 保存事件。
        _TOPIC_BY_CODE[code] = topic
        # ↓ 保存子议题。
        _ASPECTS_BY_TOPIC[code] = topic.get("aspects", [])
    # ↓ 收集全局词典：有序去重。
    terms: list[str] = []
    # ↓ 事件与子议题关键词。
    for topic in _TOPICS:
        # ↓ 事件级。
        for term in topic.get("keywords", []):
            # ↓ 去重。
            if term not in terms:
                terms.append(term)
        # ↓ 子议题级。
        for aspect in topic.get("aspects", []):
            # ↓ 逐词。
            for term in aspect.get("keywords", []):
                # ↓ 去重。
                if term not in terms:
                    terms.append(term)
    # ↓ 通用评价词。
    for term in _CORPUS.get("opinion_terms", []):
        # ↓ 去重。
        if term not in terms:
            terms.append(term)
    # ↓ 保存。
    _DOMAIN_TERMS = terms
    # ↓ 读取停用词，过滤通用关键词兜底结果。
    stop_payload = _read_json(os.path.join(config.SEED_DIR, "stopwords.json"), {})
    # ↓ 合并中文、英文与标点三类停用词。
    _STOPWORDS = set(stop_payload.get("zh", [])) | set(stop_payload.get("en", [])) | set(stop_payload.get("punct", []))


# ↓ 模块导入时加载定义；即使文件缺失也只是空词典，不影响其它接口。
_load_seed_definitions()


def _load_model() -> dict:
    """惰性加载训练好的 TF-IDF + SVM 模型。

    为什么惰性加载：seed 阶段与每个请求都可能用到模型，但只有第一次真正需要时才读文件，
    启动更快；文件缺失时把 ready 置为 False，后续自动退回词典情感规则。
    """
    # ↓ 已经加载过（成功或失败）都直接返回缓存。
    if _MODEL.get("checked"):
        # ↓ 返回缓存。
        return _MODEL
    # ↓ 标记已检查，失败也不会反复读盘。
    _MODEL["checked"] = True
    # ↓ 模型路径。
    path = os.path.join(config.MODEL_DIR, "opinion_model.json")
    # ↓ 读取模型。
    payload = _read_json(path, {})
    # ↓ 缺少关键字段视为不可用。
    if not payload or "vectorizer" not in payload or "svm" not in payload:
        # ↓ 记录不可用。
        _MODEL["ready"] = False
        # ↓ 返回。
        return _MODEL
    # ↓ 取出向量化配置。
    vector_cfg = payload["vectorizer"]
    # ↓ 新建 TF-IDF 实例：只借用它的 transform 实现，词表与 IDF 来自训练结果。
    vectorizer = nlp.TFIDF(min_df=int(vector_cfg.get("min_df", 1)), max_features=len(vector_cfg.get("vocab", {})))
    # ↓ 还原词表：JSON 的键是词，值是下标。
    vectorizer.vocab = {str(term): int(index) for term, index in vector_cfg.get("vocab", {}).items()}
    # ↓ 还原 IDF 向量。
    vectorizer.idf = np.asarray(vector_cfg.get("idf", []), dtype=np.float64)
    # ↓ SVM 配置。
    svm = payload.get("svm", {})
    # ↓ 权重矩阵：形状 (n_features, n_classes)。
    _MODEL["W"] = np.asarray(svm.get("W", []), dtype=np.float64)
    # ↓ 偏置向量。
    _MODEL["b"] = np.asarray(svm.get("b", []), dtype=np.float64)
    # ↓ 类别顺序。
    _MODEL["classes"] = [str(c) for c in svm.get("classes", [])]
    # ↓ 向量化器。
    _MODEL["vectorizer"] = vectorizer
    # ↓ 完整模型（供 /model 接口读取指标）。
    _MODEL["raw"] = payload
    # ↓ 校验维度：权重行数必须等于词表大小，否则退回规则。
    _MODEL["ready"] = bool(len(vectorizer.vocab) and _MODEL["W"].shape[0] == len(vectorizer.vocab))
    # ↓ 返回缓存。
    return _MODEL


def _softmax(scores: np.ndarray, temperature: float = 1.8) -> np.ndarray:
    """按行做数值稳定的 Softmax，把 SVM 得分转成概率。

    知识点：先减去每行最大值再取指数，避免 exp(大数) 溢出；
    temperature 放大间隔，让置信度更接近“强意见/弱意见”的直觉。
    """
    # ↓ 转浮点数组。
    values = np.asarray(scores, dtype=np.float64) * float(temperature)
    # ↓ 每行最大值。
    row_max = values.max(axis=1, keepdims=True)
    # ↓ 稳定指数。
    expo = np.exp(values - row_max)
    # ↓ 归一化。
    return expo / np.maximum(expo.sum(axis=1, keepdims=True), 1e-12)


def _classify(texts: list[str]) -> list[dict]:
    """批量情感分类：优先使用训练好的 SVM，缺失时退回词典规则。

    返回每条的 sentiment / score / confidence / probabilities：
    - sentiment：negative / neutral / positive；
    - score：正类概率减负类概率，范围 -1..1，供趋势图使用；
    - confidence：最大类别概率。
    """
    # ↓ 加载模型。
    model = _load_model()
    # ↓ 空输入直接返回空列表。
    if not texts:
        # ↓ 返回。
        return []
    # ↓ 有可用模型时走真实推理。
    if model.get("ready"):
        # ↓ 向量化：与训练完全相同的 tokenize + TF-IDF。
        matrix = model["vectorizer"].transform(texts)
        # ↓ 线性判别得分。
        scores = matrix @ model["W"] + model["b"]
        # ↓ 转概率。
        probs = _softmax(scores)
        # ↓ 类别列表。
        classes = model["classes"]
        # ↓ 负类下标。
        neg_index = classes.index("negative") if "negative" in classes else 0
        # ↓ 正类下标。
        pos_index = classes.index("positive") if "positive" in classes else len(classes) - 1
        # ↓ 结果列表。
        results: list[dict] = []
        # ↓ 逐条组装。
        for row in probs:
            # ↓ 最大类别下标。
            best = int(np.argmax(row))
            # ↓ 情感标签。
            label = classes[best] if best < len(classes) else "neutral"
            # ↓ 情感分数。
            score = float(row[pos_index] - row[neg_index])
            # ↓ 追加。
            results.append({
                "sentiment": label,
                "score": round(score, 4),
                "confidence": round(float(row[best]), 4),
                "probabilities": {classes[i]: round(float(row[i]), 4) for i in range(len(classes))},
            })
        # ↓ 返回。
        return results
    # ↓ 模型缺失时的词典规则兜底。
    results = []
    # ↓ 逐条。
    for text in texts:
        # ↓ 调用平台情感词典。
        rule = nlp.sentiment_score(text)
        # ↓ 追加：置信度较低，提示前端处于规则模式。
        results.append({
            "sentiment": rule["label"],
            "score": round(float(rule["score"]), 4),
            "confidence": 0.4,
            "probabilities": {label: (0.4 if label == rule["label"] else 0.3) for label in SENTIMENTS},
        })
    # ↓ 返回。
    return results


def _dictionary(topic_code: str | None) -> list[str]:
    """返回某个事件可用的关键词词典；未指定事件时使用全局词典。"""
    # ↓ 指定事件时优先使用该事件与子议题词。
    if topic_code and topic_code in _TOPIC_BY_CODE:
        # ↓ 事件定义。
        topic = _TOPIC_BY_CODE[topic_code]
        # ↓ 结果。
        terms = list(topic.get("keywords", []))
        # ↓ 加入子议题关键词。
        for aspect in topic.get("aspects", []):
            # ↓ 逐词去重。
            for term in aspect.get("keywords", []):
                # ↓ 去重。
                if term not in terms:
                    terms.append(term)
        # ↓ 再加入通用评价词，让“支持/失望”等也能进入词云。
        for term in _CORPUS.get("opinion_terms", []):
            # ↓ 去重。
            if term not in terms:
                terms.append(term)
        # ↓ 返回。
        return terms
    # ↓ 全局词典兜底。
    return _DOMAIN_TERMS


def _attention_terms(texts: list[str], scores: list[float], topic_code: str | None = None, top_k: int = 12) -> list[
    dict]:
    """注意力池化：用 TF-IDF 相关度与情感显著度加权聚合关键词。

    公式（每条帖子内部做一次 softmax）：
    - 相关度 rel(t) = tf(t,d) × idf(t)；
    - 显著度 sal(d) = 0.4 + |score(d)|，情绪越强，词越重要；
    - logit(t) = rel(t) × (1 + sal)；
    - α(t) = softmax(logit)；
    - 全局权重 w(t) += α(t) × (1 + sal)。

    这样得到的词云既偏向“事件相关词”，也偏向“高情绪帖子里的词”，
    比单纯词频更能反映舆情焦点。
    """
    # ↓ 取得词典。
    terms = _dictionary(topic_code)
    # ↓ 没有文本或词典时返回空。
    if not texts or not terms:
        # ↓ 返回。
        return []
    # ↓ 文档数。
    n_docs = len(texts)
    # ↓ 文档频率：包含该词的帖子数。
    df = {term: sum(1 for text in texts if term in text) for term in terms}
    # ↓ 平滑 IDF。
    idf = {term: math.log((1.0 + n_docs) / (1.0 + df[term])) + 1.0 for term in terms}
    # ↓ 聚合权重。
    weights: dict[str, float] = {}
    # ↓ 逐帖子计算注意力。
    for text, score in zip(texts, scores):
        # ↓ 出现在该帖子中的词典词。
        present = [term for term in terms if term in text]
        # ↓ 没有任何词典词则跳过（后续用通用抽取兜底）。
        if not present:
            continue
        # ↓ 词频。
        counts = {term: float(text.count(term)) for term in present}
        # ↓ 总词频。
        total = sum(counts.values()) or 1.0
        # ↓ 显著度。
        salience = 0.4 + min(1.0, abs(float(score)))
        # ↓ 未归一化 logit。
        logits = []
        # ↓ 逐词。
        for term in present:
            # ↓ 相关度。
            relevance = (counts[term] / total) * idf[term]
            # ↓ 相关度 × 显著度。
            logits.append(relevance * (1.0 + salience))
        # ↓ 稳定 softmax。
        max_logit = max(logits)
        # ↓ 指数。
        expo = [math.exp(value - max_logit) for value in logits]
        # ↓ 分母。
        denom = sum(expo) or 1.0
        # ↓ 逐词累加。
        for term, value in zip(present, expo):
            # ↓ 注意力权重 × 显著度。
            weights[term] = weights.get(term, 0.0) + (value / denom) * (1.0 + salience)
    # ↓ 没有命中任何词典词时退化为通用关键词频率。
    if not weights:
        # ↓ 临时计数器。
        fallback: dict[str, int] = {}
        # ↓ 逐条抽取。
        for text in texts:
            # ↓ 平台关键词抽取。
            for term in nlp.extract_keywords(text, top_k=6):
                # ↓ 过滤单字、纯数字与停用词。
                if len(term) < 2 or term.isdigit() or term in _STOPWORDS:
                    continue
                # ↓ 累加。
                fallback[term] = fallback.get(term, 0) + 1
        # ↓ 排序转成权重。
        ranked = sorted(fallback.items(), key=lambda item: -item[1])[:top_k]
        # ↓ 归一化。
        total_fallback = sum(value for _, value in ranked) or 1
        # ↓ 返回统一结构。
        return [{"term": term, "weight": round(value / total_fallback, 4)} for term, value in ranked]
    # ↓ 取前 top_k。
    ranked = sorted(weights.items(), key=lambda item: -item[1])[:top_k]
    # ↓ 最大值用于归一化。
    maximum = ranked[0][1] if ranked else 1.0
    # ↓ 返回 0..1 的权重，便于前端画条形图。
    return [{"term": term, "weight": round(value / maximum, 4)} for term, value in ranked]


def _aspect_profile(text: str, aspects: list[dict]) -> np.ndarray:
    """把一条帖子转换为“子议题关注度分布”。

    统计每条帖子命中各子议题关键词的次数，再按总命中数归一化。
    维度等于子议题数量（4），既低维稳定，又能直接解释为“价格/卫生/服务/替代”。
    """
    # ↓ 原始计数。
    raw = np.array([float(sum(text.count(word) for word in aspect.get("keywords", []))) for aspect in aspects],
                   dtype=np.float64)
    # ↓ 总命中数。
    total = float(raw.sum())
    # ↓ 无命中返回全零向量。
    if total <= 0:
        # ↓ 零向量。
        return raw
    # ↓ 归一化为分布。
    return raw / total


def _aspect_profiles(texts: list[str], aspects: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """批量版本：返回 (非零分布矩阵, 非零掩码)。"""
    # ↓ 逐条计算。
    rows = [_aspect_profile(text, aspects) for text in texts]
    # ↓ 堆叠矩阵（空列表时给空矩阵）。
    matrix = np.vstack(rows) if rows else np.zeros((0, len(aspects)))
    # ↓ 非零掩码。
    mask = matrix.sum(axis=1) > 0
    # ↓ 只返回有命中的行。
    return matrix[mask], mask


def _utcnow() -> datetime:
    """返回带时区的当前 UTC 时间。"""
    # ↓ timezone.utc 避免受机器时区影响。
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    """把 datetime 格式化为与数据库一致的 UTC ISO 字符串。"""
    # ↓ 秒级精度并加 Z 后缀，便于字符串比较。
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    """解析数据库中的 UTC ISO 字符串。"""
    # ↓ 用固定格式解析，并补上 UTC 时区。
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _visible_clause(alias: str = "p") -> tuple[str, list]:
    """构造帖子可见性条件：系统帖（owner_id=0）+ 本人帖子，管理员可见全部。"""
    # ↓ 管理员不加限制。
    if g.user["role"] == "admin":
        # ↓ 恒真条件。
        return "1=1", []
    # ↓ 普通用户只能看系统帖与自己的帖子。
    return f"({alias}.owner_id = 0 OR {alias}.owner_id = ?)", [int(g.user["id"])]


def _fetch_posts(topic_id: int | None, hours: int | None = None, limit: int = 2000) -> list[dict]:
    """按事件与时间窗查询当前用户可见的帖子。"""
    # ↓ 可见性条件。
    clause, params = _visible_clause("p")
    # ↓ 基础 SQL。
    sql = "SELECT p.* FROM posts p WHERE " + clause
    # ↓ 事件过滤。
    if topic_id:
        # ↓ 追加条件。
        sql += " AND p.topic_id = ?"
        # ↓ 参数。
        params.append(int(topic_id))
    # ↓ 时间窗过滤。
    if hours:
        # ↓ 截止时间。
        cutoff = _utcnow() - timedelta(hours=int(hours))
        # ↓ 追加条件。
        sql += " AND p.created_at >= ?"
        # ↓ 参数。
        params.append(_iso(cutoff))
    # ↓ 最新在前。
    sql += " ORDER BY p.created_at DESC LIMIT ?"
    # ↓ 限制数量。
    params.append(int(limit))
    # ↓ 执行。
    return db.query(sql, tuple(params))


def _post_dict(row: dict, include_text: bool = True) -> dict:
    """把帖子行转换为前端友好的字典，并解析关键词 JSON。"""
    # ↓ 解析关键词。
    try:
        # ↓ JSON 数组。
        keywords = json.loads(row.get("keywords") or "[]")
    except Exception:
        # ↓ 损坏时返回空数组。
        keywords = []
    # ↓ 基础字段。
    item = {
        "id": int(row["id"]),
        "topic_id": int(row["topic_id"]),
        "platform": row["platform"],
        "region": row["region"],
        "author": row["author"],
        "sentiment": row["sentiment"],
        "score": round(float(row["score"]), 4),
        "confidence": round(float(row["confidence"]), 4),
        "keywords": keywords,
        "likes": int(row["likes"]),
        "comments": int(row["comments"]),
        "shares": int(row["shares"]),
        "source": row["source"],
        "owner_id": int(row["owner_id"]),
        "created_at": row["created_at"],
        "engagement": int(row["likes"]) + int(row["comments"]) * 2 + int(row["shares"]) * 3,
    }
    # ↓ 文本可选：列表接口可能只需要摘要，但本项目所有列表都展示文本。
    if include_text:
        # ↓ 原文。
        item["text"] = row["text"]
    # ↓ 返回。
    return item


# ------------------------------ 建表与种子数据 ------------------------------

# ↓ 业务表结构：所有语句使用 IF NOT EXISTS，保证重复启动安全。
SCHEMA = """
         -- ↓ 事件表：三个校园热点话题。
         CREATE TABLE IF NOT EXISTS topics
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             code
             TEXT
             NOT
             NULL
             UNIQUE,
             title_en
             TEXT
             NOT
             NULL,
             title_zh
             TEXT
             NOT
             NULL,
             summary_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             summary_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             hashtag
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             keywords
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',
             created_at
             TEXT
             NOT
             NULL
         );

-- ↓ 帖子表：情感、置信度与关键词都是模型推理结果，不是随机值。
         CREATE TABLE IF NOT EXISTS posts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             topic_id
             INTEGER
             NOT
             NULL,
             owner_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             platform
             TEXT
             NOT
             NULL,
             region
             TEXT
             NOT
             NULL,
             author
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             text
             TEXT
             NOT
             NULL,
             sentiment
             TEXT
             NOT
             NULL,
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,
             keywords
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',
             cluster_id
             INTEGER,
             likes
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             comments
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             shares
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'seed',
             created_at
             TEXT
             NOT
             NULL,
             FOREIGN
             KEY
         (
             topic_id
         ) REFERENCES topics
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 模拟流状态表：每个用户每个事件一行，cursor 记录已投递到模板池的位置。
         CREATE TABLE IF NOT EXISTS streams
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             user_id
             INTEGER
             NOT
             NULL,
             topic_id
             INTEGER
             NOT
             NULL,
             cursor
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'running',
             created_at
             TEXT
             NOT
             NULL,
             updated_at
             TEXT
             NOT
             NULL,
             UNIQUE
         (
             user_id,
             topic_id
         )
             );

-- ↓ 预警表：按用户隔离，dedupe_key 保证同一天同一规则只提醒一次。
         CREATE TABLE IF NOT EXISTS alerts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             user_id
             INTEGER
             NOT
             NULL,
             topic_id
             INTEGER
             NOT
             NULL,
             rule
             TEXT
             NOT
             NULL,
             level
             TEXT
             NOT
             NULL
             DEFAULT
             'warning',
             metric
             REAL
             NOT
             NULL
             DEFAULT
             0,
             threshold
             REAL
             NOT
             NULL
             DEFAULT
             0,
             message_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             message_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'open',
             dedupe_key
             TEXT
             NOT
             NULL,
             created_at
             TEXT
             NOT
             NULL,
             ack_at
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             UNIQUE
         (
             user_id,
             dedupe_key
         )
             );

-- ↓ 简报表：保存 Markdown 正文与结构化指标，支持复制与下载。
         CREATE TABLE IF NOT EXISTS briefs
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             user_id
             INTEGER
             NOT
             NULL,
             topic_id
             INTEGER
             NOT
             NULL,
             title
             TEXT
             NOT
             NULL,
             content
             TEXT
             NOT
             NULL,
             metrics
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',
             locale
             TEXT
             NOT
             NULL
             DEFAULT
             'en',
             created_at
             TEXT
             NOT
             NULL
         );

-- ↓ 常用查询索引。
         CREATE INDEX IF NOT EXISTS idx_posts_topic_time ON posts(topic_id, created_at DESC);
         CREATE INDEX IF NOT EXISTS idx_posts_owner ON posts(owner_id);
         CREATE INDEX IF NOT EXISTS idx_alerts_user_status ON alerts(user_id, status);
         CREATE INDEX IF NOT EXISTS idx_briefs_user ON briefs(user_id, created_at DESC); \
         """


def seed(conn) -> None:
    """创建业务表并导入演示数据；必须幂等。

    帖子情感不是写死的标签，而是导入时用训练好的 SVM 逐条预测，
    这样“情感分析是真实的”这一点可以从数据库内容直接验证。
    """
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 提交表结构。
    conn.commit()
    # ↓ 事件数量。
    topic_count = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    # ↓ 只有空表才插入事件。
    if topic_count == 0:
        # ↓ 当前时间。
        created = _iso(_utcnow())
        # ↓ 逐事件插入。
        for topic in _TOPICS:
            # ↓ 执行插入。
            conn.execute(
                "INSERT INTO topics(code, title_en, title_zh, summary_en, summary_zh, hashtag, keywords, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    topic.get("code", ""),
                    topic.get("title_en", ""),
                    topic.get("title_zh", ""),
                    topic.get("summary_en", ""),
                    topic.get("summary_zh", ""),
                    topic.get("hashtag", ""),
                    json.dumps(topic.get("keywords", []), ensure_ascii=False),
                    created,
                ),
            )
        # ↓ 提交事件。
        conn.commit()
    # ↓ 建立事件代码 → 数据库 ID 的映射。
    topic_map = {row["code"]: int(row["id"]) for row in conn.execute("SELECT id, code FROM topics").fetchall()}
    # ↓ 帖子数量。
    post_count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    # ↓ 只有空表才导入演示帖子。
    if post_count == 0:
        # ↓ 读取种子帖子。
        payload = _read_json(os.path.join(config.SEED_DIR, "posts.json"), {})
        # ↓ 帖子列表。
        posts = payload.get("posts", [])
        # ↓ 逐条导入。
        for row in posts:
            # ↓ 文本。
            text = str(row.get("text", "")).strip()
            # ↓ 空文本跳过。
            if not text:
                continue
            # ↓ 真实情感推理。
            result = _classify([text])[0]
            # ↓ 关键词：注意力权重。
            keywords = _attention_terms([text], [result["score"]], row.get("topic"), top_k=5)
            # ↓ 事件 ID。
            topic_id = topic_map.get(str(row.get("topic", "")))
            # ↓ 事件缺失跳过。
            if not topic_id:
                continue
            # ↓ 计算相对时间。
            created = _iso(_utcnow() - timedelta(hours=float(row.get("hours_ago", 1.0))))
            # ↓ 插入。
            conn.execute(
                "INSERT INTO posts(topic_id, owner_id, platform, region, author, text, sentiment, score, confidence, keywords, cluster_id, likes, comments, shares, source, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    topic_id,
                    0,
                    str(row.get("platform", "weibo")),
                    str(row.get("region", "east")),
                    str(row.get("author", "匿名同学")),
                    text,
                    result["sentiment"],
                    float(result["score"]),
                    float(result["confidence"]),
                    json.dumps(keywords, ensure_ascii=False),
                    None,
                    int(row.get("likes", 0)),
                    int(row.get("comments", 0)),
                    int(row.get("shares", 0)),
                    "seed",
                    created,
                ),
            )
        # ↓ 提交帖子。
        conn.commit()
    # ↓ 结束。


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)


# ------------------------------ 事件与模型接口 ------------------------------

@bp.get("/topics")
@login_required
def topics_list():
    """返回三个监测事件及其当前数据概况。"""
    # ↓ 基础事件列表。
    rows = db.query("SELECT * FROM topics ORDER BY id")
    # ↓ 可见性条件。
    clause, params = _visible_clause("p")
    # ↓ 结果。
    items = []
    # ↓ 逐事件补充统计。
    for row in rows:
        # ↓ 总数。
        total = db.query("SELECT COUNT(*) AS c FROM posts p WHERE " + clause + " AND p.topic_id = ?",
                         tuple(params + [row["id"]]), one=True)
        # ↓ 24 小时范围。
        cutoff = _iso(_utcnow() - timedelta(hours=24))
        # ↓ 近 24 小时总数。
        recent = db.query(
            "SELECT COUNT(*) AS c, SUM(CASE WHEN p.sentiment='negative' THEN 1 ELSE 0 END) AS neg FROM posts p WHERE "
            + clause + " AND p.topic_id = ? AND p.created_at >= ?",
            tuple(params + [row["id"], cutoff]),
            one=True,
        )
        # ↓ 解析关键词。
        try:
            # ↓ JSON。
            keywords = json.loads(row["keywords"] or "[]")
        except Exception:
            # ↓ 容错。
            keywords = []
        # ↓ 追加。
        items.append({
            "id": int(row["id"]),
            "code": row["code"],
            "title_en": row["title_en"],
            "title_zh": row["title_zh"],
            "summary_en": row["summary_en"],
            "summary_zh": row["summary_zh"],
            "hashtag": row["hashtag"],
            "keywords": keywords,
            "total": int(total["c"] if total else 0),
            "recent_24h": int(recent["c"] if recent else 0),
            "negative_24h": int(recent["neg"] or 0) if recent else 0,
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/model")
@login_required
def model_info():
    """返回模型结构与训练指标，供方法页展示。"""
    # ↓ 加载模型。
    model = _load_model()
    # ↓ 原始 JSON。
    raw = model.get("raw", {})
    # ↓ 不可用时的降级信息。
    if not model.get("ready"):
        # ↓ 返回。
        return jsonify({
            "ok": True,
            "available": False,
            "message": "Model file missing; rule-based sentiment fallback is active.",
            "lexicon": {"positive": [], "negative": [], "dictionary_size": len(_DOMAIN_TERMS)},
        })
    # ↓ 指标。
    metrics = raw.get("metrics", {})
    # ↓ 词表大小。
    vocab_size = len(raw.get("vectorizer", {}).get("vocab", {}))
    # ↓ 聚类按事件组织。
    clusters = raw.get("clusters", {})
    # ↓ 返回精简后的信息（不返回 2500×3 权重，避免响应过大）。
    return jsonify({
        "ok": True,
        "available": True,
        "trained_at": raw.get("trained_at", ""),
        "labels": raw.get("labels", SENTIMENTS),
        "vocab_size": vocab_size,
        "svm": {
            "accuracy": metrics.get("svm", {}).get("accuracy", 0),
            "macro_f1": metrics.get("svm", {}).get("macro_f1", 0),
            "per_class": metrics.get("svm", {}).get("per_class", {}),
            "confusion": metrics.get("svm", {}).get("confusion", []),
            "lr": raw.get("svm", {}).get("lr", 0),
            "epochs": raw.get("svm", {}).get("epochs", 0),
            "C": raw.get("svm", {}).get("C", 0),
        },
        "nb": metrics.get("nb", {}),
        "data": {
            "seed_posts": metrics.get("seed_posts", 0),
            "train_samples": metrics.get("train_samples", 0),
            "augmented_samples": metrics.get("augmented_samples", 0),
            "test_samples": metrics.get("test_samples", 0),
            "split": metrics.get("split", ""),
        },
        "clusters": clusters,
        "lexicon": raw.get("lexicon", {}),
        "dictionary_size": len(_DOMAIN_TERMS),
    })


# ------------------------------ 情感分析接口 ------------------------------

def _analyze_items(texts: list[str], topic_id: int | None) -> tuple[list[dict], dict]:
    """对一批文本做“情感 + 关键词 + 簇归属”，返回明细与汇总。"""
    # ↓ 批量分类。
    results = _classify(texts)
    # ↓ 事件代码。
    topic_code = None
    # ↓ 指定事件时查询代码。
    if topic_id:
        # ↓ 查询。
        row = db.query("SELECT code FROM topics WHERE id = ?", (int(topic_id),), one=True)
        # ↓ 取代码。
        topic_code = row["code"] if row else None
    # ↓ 簇信息：仅当指定事件且帖子足够时计算。
    bundle = _cluster_bundle(topic_id) if topic_id else None
    # ↓ 明细列表。
    items = []
    # ↓ 汇总计数。
    counts = {label: 0 for label in SENTIMENTS}
    # ↓ 分数和。
    score_sum = 0.0
    # ↓ 逐条。
    for text, result in zip(texts, results):
        # ↓ 关键词。
        keywords = _attention_terms([text], [result["score"]], topic_code, top_k=6)
        # ↓ 簇归属。
        cluster = None
        # ↓ 有聚类结果时计算最近中心。
        if bundle and bundle.get("clusters"):
            # ↓ 文本的子议题分布。
            vector = _aspect_profile(text, bundle["aspects"])
            # ↓ 无任何子议题词时归入“综合讨论”簇。
            if float(vector.sum()) <= 0:
                # ↓ 综合簇下标。
                index = int(bundle["general_index"])
                # ↓ 描述。
                info = next((c for c in bundle["clusters"] if c["index"] == index), None)
                # ↓ 记录。
                cluster = {
                    "index": index,
                    "label_en": info["label_en"] if info else "General discussion",
                    "label_zh": info["label_zh"] if info else "综合讨论",
                    "distance": 0.0,
                }
            else:
                # ↓ 到各中心的距离。
                distances = np.sum((bundle["centers"] - vector) ** 2, axis=1)
                # ↓ 最近簇。
                index = int(np.argmin(distances))
                # ↓ 找到簇描述。
                info = next((c for c in bundle["clusters"] if c["index"] == index), None)
                # ↓ 记录。
                cluster = {
                    "index": index,
                    "label_en": info["label_en"] if info else "",
                    "label_zh": info["label_zh"] if info else "",
                    "distance": round(float(distances[index]), 4),
                }
        # ↓ 计数。
        counts[result["sentiment"]] = counts.get(result["sentiment"], 0) + 1
        # ↓ 分数和。
        score_sum += result["score"]
        # ↓ 追加明细。
        items.append({
            "text": text,
            "sentiment": result["sentiment"],
            "score": result["score"],
            "confidence": result["confidence"],
            "probabilities": result["probabilities"],
            "keywords": keywords,
            "cluster": cluster,
        })
    # ↓ 汇总。
    summary = {
        "total": len(items),
        "counts": counts,
        "avg_score": round(score_sum / max(1, len(items)), 4),
    }
    # ↓ 返回。
    return items, summary


@bp.post("/analyze")
@login_required
def analyze():
    """分析一批文本（不落库），用于导入前预览或自由测试。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 原始文本列表。
    raw = data.get("texts", [])
    # ↓ 保证是列表。
    if not isinstance(raw, list):
        # ↓ 参数错误。
        return jsonify({"ok": False, "error": "bad_texts", "message": "texts must be an array."}), 400
    # ↓ 清洗并限制 50 条、每条 500 字。
    texts = [str(item).strip()[:500] for item in raw if str(item).strip()][:50]
    # ↓ 空输入。
    if not texts:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Provide at least one non-empty text."}), 400
    # ↓ 事件 ID。
    topic_id = int(data.get("topic_id") or 0) or None
    # ↓ 分析。
    items, summary = _analyze_items(texts, topic_id)
    # ↓ 审计。
    db.write_audit("opinion.analyze", f"texts={len(texts)} topic={topic_id or 0}")
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "summary": summary})


# ------------------------------ 实时流 ------------------------------

def _stream_row(user_id: int, topic_id: int) -> dict:
    """取得或创建某个用户在某事件上的流游标。"""
    # ↓ 先查。
    row = db.query("SELECT * FROM streams WHERE user_id = ? AND topic_id = ?", (int(user_id), int(topic_id)), one=True)
    # ↓ 已存在直接返回。
    if row:
        # ↓ 返回。
        return row
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 插入。
    db.execute(
        "INSERT INTO streams(user_id, topic_id, cursor, status, created_at, updated_at) VALUES(?,?,0,'running',?,?)",
        (int(user_id), int(topic_id), now, now),
    )
    # ↓ 重新查询。
    return db.query("SELECT * FROM streams WHERE user_id = ? AND topic_id = ?", (int(user_id), int(topic_id)), one=True)


@bp.get("/stream")
@login_required
def stream_batch():
    """模拟实时流：按游标从模板池取一批帖子，真实推理后入库。

    cursor 就是“延迟游标”：前端每隔几秒调用一次，后端只返回下一批，
    并返回建议的下一次轮询间隔，从而形成可解释的实时感。
    """
    # ↓ 事件 ID。
    topic_id = int(request.args.get("topic_id") or 0)
    # ↓ 必须存在。
    topic = db.query("SELECT * FROM topics WHERE id = ?", (topic_id,), one=True)
    # ↓ 不存在返回 404。
    if not topic:
        # ↓ 错误。
        return jsonify({"ok": False, "error": "not_found", "message": "Unknown topic."}), 404
    # ↓ 批次大小：1..20。
    try:
        # ↓ 解析。
        limit = max(1, min(20, int(request.args.get("limit") or 5)))
    except Exception:
        # ↓ 非法值用默认。
        limit = 5
    # ↓ 流游标。
    row = _stream_row(g.user["id"], topic_id)
    # ↓ 当前游标。
    cursor = int(row["cursor"] or 0)
    # ↓ 模板池。
    pool = _CORPUS.get("stream_pool", {}).get(topic["code"], [])
    # ↓ 没有模板。
    if not pool:
        # ↓ 错误。
        return jsonify({"ok": False, "error": "no_pool", "message": "No stream templates for this topic."}), 400
    # ↓ 这一批文本。
    texts = [str(pool[(cursor + i) % len(pool)]) for i in range(limit)]
    # ↓ 批量真实推理。
    results = _classify(texts)
    # ↓ 当前时间。
    now = _utcnow()
    # ↓ 已插入的帖子。
    items = []
    # ↓ 新游标。
    next_cursor = cursor + limit
    # ↓ 逐条入库。
    for i, (text, result) in enumerate(zip(texts, results)):
        # ↓ 平台：按游标轮换，保证四个平台都有。
        platform = PLATFORMS[(next_cursor + i) % len(PLATFORMS)]
        # ↓ 区域。
        region = REGIONS[(next_cursor + i) % len(REGIONS)]
        # ↓ 作者。
        author = STREAM_AUTHORS[(next_cursor + i) % len(STREAM_AUTHORS)]
        # ↓ 关键词。
        keywords = _attention_terms([text], [result["score"]], topic["code"], top_k=5)
        # ↓ 可复现的互动量：种子由游标决定。
        rng = random.Random((next_cursor + i) * 97 + topic_id)
        # ↓ 点赞。
        likes = rng.randint(2, 80)
        # ↓ 评论。
        comments = rng.randint(0, 18)
        # ↓ 转发。
        shares = rng.randint(0, 8)
        # ↓ 时间：错开几秒，避免完全同一时刻。
        created = _iso(now - timedelta(seconds=(limit - i) * 2))
        # ↓ 插入。
        new_id = db.execute(
            "INSERT INTO posts(topic_id, owner_id, platform, region, author, text, sentiment, score, confidence, keywords, cluster_id, likes, comments, shares, source, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                topic_id,
                int(g.user["id"]),
                platform,
                region,
                author,
                text,
                result["sentiment"],
                float(result["score"]),
                float(result["confidence"]),
                json.dumps(keywords, ensure_ascii=False),
                None,
                likes,
                comments,
                shares,
                "stream",
                created,
            ),
        )
        # ↓ 追加返回项。
        items.append({
            "id": new_id,
            "text": text,
            "platform": platform,
            "region": region,
            "author": author,
            "sentiment": result["sentiment"],
            "score": result["score"],
            "confidence": result["confidence"],
            "keywords": keywords,
            "created_at": created,
            "topic_id": topic_id,
        })
    # ↓ 更新游标。
    db.execute(
        "UPDATE streams SET cursor = ?, updated_at = ?, status = 'running' WHERE id = ?",
        (next_cursor, db.now_iso(), row["id"]),
    )
    # ↓ 检查阈值并生成预警。
    alerts = _ensure_alerts(topic_id)
    # ↓ 审计。
    db.write_audit("opinion.stream", f"topic={topic_id} batch={limit} cursor={next_cursor}")
    # ↓ 本批情感汇总。
    counts = {label: sum(1 for item in items if item["sentiment"] == label) for label in SENTIMENTS}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "stream_id": int(row["id"]),
        "cursor": next_cursor,
        "pool_size": len(pool),
        "delay_ms": 2400,
        "items": items,
        "summary": {"counts": counts, "avg_score": round(sum(item["score"] for item in items) / max(1, len(items)), 4)},
        "new_alerts": alerts,
    })


# ------------------------------ 聚合与仪表盘 ------------------------------

def _sentiment_counts(posts: list[dict]) -> dict:
    """统计情感数量。"""
    # ↓ 初始化。
    counts = {label: 0 for label in SENTIMENTS}
    # ↓ 逐条累加。
    for post in posts:
        # ↓ 未知标签归入 neutral。
        label = post["sentiment"] if post["sentiment"] in counts else "neutral"
        # ↓ 加一。
        counts[label] += 1
    # ↓ 返回。
    return counts


def _breakdown(posts: list[dict], field: str) -> list[dict]:
    """按平台或区域聚合数量、负面数与平均情感。"""
    # ↓ 中间字典。
    buckets: dict[str, dict] = {}
    # ↓ 逐条。
    for post in posts:
        # ↓ 键值。
        key = post[field]
        # ↓ 初始化。
        bucket = buckets.setdefault(key, {"key": key, "total": 0, "negative": 0, "positive": 0, "neutral": 0,
                                          "score_sum": 0.0})
        # ↓ 累计。
        bucket["total"] += 1
        # ↓ 情感。
        bucket[post["sentiment"]] = bucket.get(post["sentiment"], 0) + 1
        # ↓ 分数。
        bucket["score_sum"] += float(post["score"])
    # ↓ 结果。
    items = []
    # ↓ 逐个整理。
    for bucket in buckets.values():
        # ↓ 平均分。
        bucket["avg_score"] = round(bucket.pop("score_sum") / max(1, bucket["total"]), 4)
        # ↓ 负面比例。
        bucket["negative_ratio"] = round(bucket["negative"] / max(1, bucket["total"]), 4)
        # ↓ 追加。
        items.append(bucket)
    # ↓ 按数量降序。
    items.sort(key=lambda item: -item["total"])
    # ↓ 返回。
    return items


def _trend(posts: list[dict], hours: int) -> list[dict]:
    """按小时或天分桶，返回情感趋势与声量。"""
    # ↓ 桶数量：24 小时按小时，其它按天。
    if hours <= 24:
        # ↓ 24 个小时桶。
        bucket_count = 24
        # ↓ 步长 1 小时。
        step = timedelta(hours=1)
        # ↓ 起点。
        start = _utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    else:
        # ↓ 天数。
        days = max(1, min(14, hours // 24))
        # ↓ 桶数。
        bucket_count = days
        # ↓ 步长 1 天。
        step = timedelta(days=1)
        # ↓ 起点：当天零点往前。
        start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    # ↓ 初始化桶。
    buckets = []
    # ↓ 逐桶生成。
    for i in range(bucket_count):
        # ↓ 桶起点。
        begin = start + step * i
        # ↓ 追加。
        buckets.append({
            "start": _iso(begin),
            "negative": 0,
            "neutral": 0,
            "positive": 0,
            "total": 0,
            "score_sum": 0.0,
        })
    # ↓ 起点时间。
    start_time = start
    # ↓ 逐条帖子归桶。
    for post in posts:
        # ↓ 解析时间。
        try:
            # ↓ 时间对象。
            created = _parse_iso(post["created_at"])
        except Exception:
            # ↓ 解析失败跳过。
            continue
        # ↓ 计算下标。
        index = int((created - start_time).total_seconds() // step.total_seconds())
        # ↓ 越界跳过。
        if index < 0 or index >= bucket_count:
            continue
        # ↓ 目标桶。
        bucket = buckets[index]
        # ↓ 累计。
        bucket["total"] += 1
        # ↓ 情感。
        bucket[post["sentiment"]] = bucket.get(post["sentiment"], 0) + 1
        # ↓ 分数。
        bucket["score_sum"] += float(post["score"])
    # ↓ 整理平均分。
    for bucket in buckets:
        # ↓ 平均。
        bucket["avg_score"] = round(bucket.pop("score_sum") / max(1, bucket["total"]), 4)
    # ↓ 返回。
    return buckets


def _aggregate(topic_id: int | None, hours: int) -> dict:
    """核心聚合：KPI、趋势、平台/区域分布、注意力关键词与热门帖子。"""
    # ↓ 查询时间窗内帖子。
    posts = _fetch_posts(topic_id, hours=hours, limit=1500)
    # ↓ 情感计数。
    counts = _sentiment_counts(posts)
    # ↓ 总数。
    total = len(posts)
    # ↓ 平均分。
    avg_score = round(sum(float(post["score"]) for post in posts) / max(1, total), 4)
    # ↓ 近 6 小时与上一个 6 小时。
    now = _utcnow()
    # ↓ 6 小时前。
    six_ago = now - timedelta(hours=6)
    # ↓ 12 小时前。
    twelve_ago = now - timedelta(hours=12)
    # ↓ 近 6 小时数量。
    recent6 = 0
    # ↓ 前一个 6 小时数量。
    prev6 = 0
    # ↓ 遍历。
    for post in posts:
        # ↓ 解析。
        try:
            # ↓ 时间。
            created = _parse_iso(post["created_at"])
        except Exception:
            # ↓ 跳过。
            continue
        # ↓ 近 6 小时。
        if created >= six_ago:
            # ↓ 加一。
            recent6 += 1
        # ↓ 上一个 6 小时。
        elif created >= twelve_ago:
            # ↓ 加一。
            prev6 += 1
    # ↓ 增长率。
    growth = round((recent6 - prev6) / max(1, prev6), 4)
    # ↓ 趋势。
    trend = _trend(posts, hours)
    # ↓ 平台分布。
    platforms = _breakdown(posts, "platform")
    # ↓ 区域分布。
    regions = _breakdown(posts, "region")
    # ↓ 事件代码：用于选择本事件的关键词词典。
    topic_code = None
    # ↓ 指定事件时查询。
    if topic_id:
        # ↓ 查询代码。
        topic_row = db.query("SELECT code FROM topics WHERE id = ?", (int(topic_id),), one=True)
        # ↓ 取代码。
        topic_code = topic_row["code"] if topic_row else None
    # ↓ 关键词：最多取最近 300 条，控制注意力计算量。
    sample = posts[:300]
    # ↓ 注意力池化。
    keywords = _attention_terms([post["text"] for post in sample], [float(post["score"]) for post in sample],
                                topic_code, top_k=14)
    # ↓ 热门帖子：互动量排序。
    top_posts = sorted(posts,
                       key=lambda post: -(int(post["likes"]) + int(post["comments"]) * 2 + int(post["shares"]) * 3))[:6]
    # ↓ 未确认预警。
    alerts = db.query(
        "SELECT * FROM alerts WHERE user_id = ? AND status = 'open' AND (? = 0 OR topic_id = ?) ORDER BY id DESC LIMIT 5",
        (int(g.user["id"]), int(topic_id or 0), int(topic_id or 0)),
    )
    # ↓ 返回。
    return {
        "total": total,
        "counts": counts,
        "negative_ratio": round(counts["negative"] / max(1, total), 4),
        "neutral_ratio": round(counts["neutral"] / max(1, total), 4),
        "positive_ratio": round(counts["positive"] / max(1, total), 4),
        "avg_score": avg_score,
        "velocity": {"last_6h": recent6, "prev_6h": prev6, "growth": growth},
        "trend": trend,
        "platforms": platforms,
        "regions": regions,
        "keywords": keywords,
        "top_posts": [_post_dict(post) for post in top_posts],
        "alerts": alerts,
    }


@bp.get("/dashboard")
@login_required
def dashboard():
    """仪表盘聚合接口。"""
    # ↓ 事件 ID。
    topic_id = int(request.args.get("topic_id") or 0) or None
    # ↓ 时间窗：24h / 7d / all。
    window = str(request.args.get("window") or "7d")
    # ↓ 映射小时数。
    hours = 24 if window == "24h" else (24 * 14 if window == "all" else 24 * 7)
    # ↓ 先检查阈值，保证首屏就有预警。
    new_alerts = _ensure_alerts(topic_id) if topic_id else []
    # ↓ 聚合。
    stats = _aggregate(topic_id, hours)
    # ↓ 模型概况。
    raw = _load_model().get("raw", {})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "topic_id": topic_id,
        "window": window,
        "stats": stats,
        "new_alerts": new_alerts,
        "model": {
            "available": bool(_load_model().get("ready")),
            "accuracy": raw.get("metrics", {}).get("svm", {}).get("accuracy", 0),
            "macro_f1": raw.get("metrics", {}).get("svm", {}).get("macro_f1", 0),
        },
    })


# ------------------------------ 话题聚类 ------------------------------

def _cluster_label_for(subset: list[dict], aspect_terms: dict, used: set, topic_code: str | None = None) -> dict:
    """为一个簇挑选唯一子议题名，并返回命中的关键词。"""
    # ↓ 得分统计。
    scores: dict[str, tuple[int, dict]] = {}
    # ↓ 逐子议题。
    for code, aspect in aspect_terms.items():
        # ↓ 分数。
        score = 0
        # ↓ 逐关键词。
        for keyword in aspect.get("keywords", []):
            # ↓ 命中帖子数。
            score += sum(1 for post in subset if keyword in post["text"])
        # ↓ 记录。
        scores[code] = (score, aspect)
    # ↓ 依据得分降序。
    ordered = sorted(scores.values(), key=lambda item: -item[0])
    # ↓ 选第一个未使用。
    chosen = None
    # ↓ 遍历。
    for _, aspect in ordered:
        # ↓ 跳过已用。
        if aspect.get("code") in used:
            continue
        # ↓ 选中。
        chosen = aspect
        # ↓ 结束。
        break
    # ↓ 全部用过则取最高分。
    if chosen is None:
        # ↓ 最高分。
        chosen = ordered[0][1] if ordered else {"code": "general", "en": "General", "zh": "综合讨论"}
    # ↓ 标记已用。
    used.add(chosen.get("code"))
    # ↓ 该簇关键词：注意力池化（使用本事件词典，避免跨事件串词）。
    keywords = _attention_terms([post["text"] for post in subset], [float(post["score"]) for post in subset],
                                topic_code, top_k=6)
    # ↓ 返回。
    return {"aspect": chosen.get("code", "general"), "label_en": chosen.get("en", "General"),
            "label_zh": chosen.get("zh", "综合讨论"), "keywords": keywords}


def _cluster_bundle(topic_id: int | None, force: bool = False) -> dict:
    """对某个事件的最新帖子做 K-Means + GMM 聚类，并缓存结果。

    聚类特征使用“子议题关键词 TF-IDF”而不是全词表：
    维度低、可解释、GMM 数值稳定，而且簇名可以直接对回价格/卫生/排队等业务概念。
    """
    # ↓ 未指定事件时返回空结构。
    if not topic_id:
        # ↓ 空。
        return {"clusters": [], "terms": [], "centers": np.zeros((0, 0)), "labels": {}}
    # ↓ 帖子：最多 500 条，覆盖演示规模。
    posts = _fetch_posts(int(topic_id), hours=None, limit=500)
    # ↓ 事件信息。
    topic = db.query("SELECT * FROM topics WHERE id = ?", (int(topic_id),), one=True)
    # ↓ 事件缺失。
    if not topic:
        # ↓ 空。
        return {"clusters": [], "terms": [], "centers": np.zeros((0, 0)), "labels": {}}
    # ↓ 缓存键：事件 + 用户 + 数量 + 最新 ID。
    key = (int(topic_id), int(g.user["id"]), len(posts), max([post["id"] for post in posts], default=0))
    # ↓ 命中缓存。
    if not force and key in _CLUSTER_CACHE:
        # ↓ 返回。
        return _CLUSTER_CACHE[key]
    # ↓ 帖子太少时不聚类。
    if len(posts) < 8:
        # ↓ 空结构。
        result = {"clusters": [], "terms": [], "centers": np.zeros((0, 0)), "labels": {}}
        # ↓ 缓存。
        _CLUSTER_CACHE[key] = result
        # ↓ 返回。
        return result
    # ↓ 子议题列表。
    aspects = _ASPECTS_BY_TOPIC.get(topic["code"], [])
    # ↓ 文本。
    texts = [post["text"] for post in posts]
    # ↓ 子议题关注度分布 + 非零掩码。
    profiles, mask = _aspect_profiles(texts, aspects)
    # ↓ 有命中的帖子。
    active_posts = [post for post, keep in zip(posts, mask.tolist()) if keep]
    # ↓ 有命中的文本。
    active_texts = [text for text, keep in zip(texts, mask.tolist()) if keep]
    # ↓ 没有命中子议题的帖子（综合讨论）。
    general_posts = [post for post, keep in zip(posts, mask.tolist()) if not keep]
    # ↓ 有命中帖子太少时只返回综合簇。
    if len(active_posts) < 6:
        # ↓ 综合簇下标。
        general_index = 0
        # ↓ 名称与关键词。
        naming = _cluster_label_for(general_posts, {a.get("code", ""): a for a in aspects}, set(),
                                    topic["code"]) if general_posts else {"aspect": "general",
                                                                          "label_en": "General discussion",
                                                                          "label_zh": "综合讨论", "keywords": []}
        # ↓ 只保留综合讨论。
        result = {
            "clusters": [{
                "index": 0,
                "size": len(general_posts),
                "share": 1.0 if general_posts else 0.0,
                "aspect": "general",
                "label_en": "General discussion",
                "label_zh": "综合讨论",
                "keywords": naming.get("keywords", []),
                "sentiment": _sentiment_counts(general_posts),
                "negative_ratio": round(
                    sum(1 for post in general_posts if post["sentiment"] == "negative") / max(1, len(general_posts)),
                    4),
                "avg_score": round(sum(float(post["score"]) for post in general_posts) / max(1, len(general_posts)), 4),
                "gmm_mass": float(len(general_posts)),
                "samples": [_post_dict(post) for post in general_posts[:3]],
            }],
            "terms": [word for aspect in aspects for word in aspect.get("keywords", [])],
            "aspects": aspects,
            "centers": np.zeros((0, len(aspects))),
            "general_index": general_index,
            "labels": {int(post["id"]): general_index for post in general_posts},
            "kmeans": {"k": 0, "inertia": 0},
            "gmm": {"components": 0, "weights": [], "final_log_likelihood": 0, "iterations": 0},
            "posts": len(posts),
        }
        # ↓ 缓存并返回。
        _CLUSTER_CACHE[key] = result
        # ↓ 返回。
        return result
    # ↓ 簇数量：最多 4、不超过子议题数，样本少时至少 2。
    k = max(2, min(len(aspects), 4, len(active_posts) // 8))
    # ↓ K-Means：固定随机种子保证同一天多次打开结果一致。
    kmeans = KMeans(n_clusters=k, n_init=8, max_iter=120, seed=7)
    # ↓ 拟合子议题分布。
    kmeans.fit(profiles)
    # ↓ GMM/EM：4 维特征下数值稳定。
    gmm = GMM(n_components=k, max_iter=30, seed=7)
    # ↓ 拟合。
    gmm.fit(profiles)
    # ↓ 责任度。
    responsibilities = gmm.predict_proba(profiles)
    # ↓ 子议题映射。
    aspect_map = {aspect.get("code", ""): aspect for aspect in aspects}
    # ↓ 已使用名称。
    used: set = set()
    # ↓ 簇列表。
    clusters = []
    # ↓ 帖子 ID → 簇下标。
    labels: dict[int, int] = {}
    # ↓ 逐簇整理。
    for index in range(k):
        # ↓ 成员帖子（只含有子议题命中的帖子）。
        members = [post for post, label in zip(active_posts, kmeans.labels_) if int(label) == index]
        # ↓ 记录归属。
        for post in members:
            labels[int(post["id"])] = index
        # ↓ 情感计数。
        counts = _sentiment_counts(members)
        # ↓ 名称与关键词。
        naming = _cluster_label_for(members, aspect_map, used, topic["code"]) if members else {"aspect": "general",
                                                                                               "label_en": "General discussion",
                                                                                               "label_zh": "综合讨论",
                                                                                               "keywords": []}
        # ↓ 热门样例。
        samples = sorted(members, key=lambda post: -(int(post["likes"]) + int(post["comments"]) * 2))[:3]
        # ↓ 追加。
        clusters.append({
            "index": index,
            "size": len(members),
            "share": round(len(members) / max(1, len(posts)), 4),
            "aspect": naming["aspect"],
            "label_en": naming["label_en"],
            "label_zh": naming["label_zh"],
            "keywords": naming["keywords"],
            "sentiment": counts,
            "negative_ratio": round(counts["negative"] / max(1, len(members)), 4),
            "avg_score": round(sum(float(post["score"]) for post in members) / max(1, len(members)), 4),
            "gmm_mass": round(float(responsibilities[:, index].sum()), 2),
            "samples": [_post_dict(post) for post in samples],
        })
    # ↓ 综合讨论簇下标。
    general_index = k
    # ↓ 记录综合帖归属。
    for post in general_posts:
        labels[int(post["id"])] = general_index
    # ↓ 综合簇关键词。
    general_keywords = _attention_terms([post["text"] for post in general_posts],
                                        [float(post["score"]) for post in general_posts], topic["code"],
                                        top_k=5) if general_posts else []
    # ↓ 综合簇。
    general_counts = _sentiment_counts(general_posts)
    clusters.append({
        "index": general_index,
        "size": len(general_posts),
        "share": round(len(general_posts) / max(1, len(posts)), 4),
        "aspect": "general",
        "label_en": "General discussion",
        "label_zh": "综合讨论",
        "keywords": general_keywords,
        "sentiment": general_counts,
        "negative_ratio": round(general_counts["negative"] / max(1, len(general_posts)), 4),
        "avg_score": round(sum(float(post["score"]) for post in general_posts) / max(1, len(general_posts)), 4),
        "gmm_mass": float(len(general_posts)),
        "samples": [_post_dict(post) for post in sorted(general_posts, key=lambda post: -int(post["likes"]))[:3]],
    })
    # ↓ 按规模降序，前端优先展示大簇。
    clusters.sort(key=lambda item: -item["size"])
    # ↓ 结果。
    result = {
        "clusters": clusters,
        "terms": [word for aspect in aspects for word in aspect.get("keywords", [])],
        "aspects": aspects,
        "centers": kmeans.cluster_centers,
        "general_index": general_index,
        "labels": labels,
        "kmeans": {"k": k, "inertia": round(float(kmeans.inertia), 4)},
        "gmm": {
            "components": k,
            "weights": [round(float(value), 4) for value in gmm.weights.tolist()],
            "final_log_likelihood": round(float(gmm.log_likelihood_history[-1]), 4),
            "iterations": len(gmm.log_likelihood_history),
        },
        "posts": len(posts),
    }
    # ↓ 控制缓存规模。
    if len(_CLUSTER_CACHE) > 12:
        # ↓ 清空旧缓存。
        _CLUSTER_CACHE.clear()
    # ↓ 写入缓存。
    _CLUSTER_CACHE[key] = result
    # ↓ 返回。
    return result


@bp.get("/clusters")
@login_required
def clusters():
    """返回事件内部的话题簇（K-Means 硬分配 + GMM 软质量）。"""
    # ↓ 事件 ID。
    topic_id = int(request.args.get("topic_id") or 0)
    # ↓ 必须指定事件。
    if not topic_id:
        # ↓ 400。
        return jsonify({"ok": False, "error": "missing_topic", "message": "topic_id is required."}), 400
    # ↓ 是否强制重算。
    force = str(request.args.get("refresh") or "") in ("1", "true")
    # ↓ 计算。
    bundle = _cluster_bundle(topic_id, force=force)
    # ↓ 返回（去掉 numpy 数组）。
    return jsonify({
        "ok": True,
        "topic_id": topic_id,
        "posts": bundle.get("posts", 0),
        "clusters": bundle.get("clusters", []),
        "kmeans": bundle.get("kmeans", {}),
        "gmm": bundle.get("gmm", {}),
    })


# ------------------------------ 预警 ------------------------------

def _thresholds(user_id: int) -> dict:
    """读取用户的预警阈值，缺失时使用默认值。"""
    # ↓ 读取设置。
    raw = db.get_setting("opinion_thresholds_" + str(int(user_id)), "")
    # ↓ 无设置。
    if not raw:
        # ↓ 返回默认副本。
        return dict(DEFAULT_THRESHOLDS)
    # ↓ 解析。
    try:
        # ↓ JSON。
        data = json.loads(raw)
    except Exception:
        # ↓ 损坏时用默认。
        return dict(DEFAULT_THRESHOLDS)
    # ↓ 合并默认值，防止旧版本缺少字段。
    merged = dict(DEFAULT_THRESHOLDS)
    # ↓ 只接受数字。
    for key in DEFAULT_THRESHOLDS:
        # ↓ 存在且可转数字。
        if key in data:
            # ↓ 尝试转换。
            try:
                # ↓ 覆盖。
                merged[key] = float(data[key])
            except Exception:
                # ↓ 忽略非法值。
                pass
    # ↓ 返回。
    return merged


def _ensure_alerts(topic_id: int) -> list[dict]:
    """根据阈值规则生成预警；同一天同一规则只生成一次。

    三条规则：
    1) negative_ratio：近 24 小时负面占比超过阈值；
    2) volume_spike：近 24 小时声量超过近 7 日日均的阈值倍数；
    3) avg_score：近 6 小时平均情感低于阈值（情绪走低）。
    """
    # ↓ 事件信息。
    topic = db.query("SELECT * FROM topics WHERE id = ?", (int(topic_id),), one=True)
    # ↓ 事件不存在返回空。
    if not topic:
        # ↓ 空。
        return []
    # ↓ 阈值。
    limits = _thresholds(int(g.user["id"]))
    # ↓ 近 24 小时帖子。
    recent = _fetch_posts(int(topic_id), hours=24, limit=2000)
    # ↓ 近 7 天帖子（用于基线）。
    week = _fetch_posts(int(topic_id), hours=24 * 7, limit=4000)
    # ↓ 今日键。
    today = _utcnow().strftime("%Y-%m-%d")
    # ↓ 规则结果。
    rules = []
    # ↓ 数据量足够时才判断负面比例。
    if len(recent) >= 8:
        # ↓ 负面数。
        negative = sum(1 for post in recent if post["sentiment"] == "negative")
        # ↓ 比例。
        ratio = negative / max(1, len(recent))
        # ↓ 超过阈值。
        if ratio >= limits["negative_ratio"]:
            # ↓ 追加规则。
            rules.append({
                "rule": "negative_ratio",
                "level": "danger" if ratio >= limits["negative_ratio"] + 0.15 else "warning",
                "metric": round(ratio, 4),
                "threshold": limits["negative_ratio"],
                "message_en": f"Negative sentiment reached {round(ratio * 100)}% in the last 24 hours ({negative}/{len(recent)} posts).",
                "message_zh": f"近 24 小时负面占比达到 {round(ratio * 100)}%（{negative}/{len(recent)} 条），超过阈值。",
            })
    # ↓ 近 24 小时帖子 ID 集合。
    recent_ids = {int(post["id"]) for post in recent}
    # ↓ 声量基线：近 7 天减去近 24 小时，再除以 6 天。
    older = [post for post in week if int(post["id"]) not in recent_ids]
    # ↓ 日均基线，至少 2 条避免小样本倍数爆炸。
    baseline = max(2.0, len(older) / 6.0)
    # ↓ 声量倍数。
    spike = len(recent) / baseline
    # ↓ 触发声量预警。
    if len(recent) >= 10 and spike >= limits["volume_spike"]:
        # ↓ 追加规则。
        rules.append({
            "rule": "volume_spike",
            "level": "warning",
            "metric": round(spike, 4),
            "threshold": limits["volume_spike"],
            "message_en": f"Volume is {round(spike, 2)}x the 7-day daily average ({len(recent)} posts in 24h).",
            "message_zh": f"近 24 小时声量达到近 7 日日均的 {round(spike, 2)} 倍（{len(recent)} 条），出现讨论升温。",
        })
    # ↓ 近 6 小时帖子。
    six = _fetch_posts(int(topic_id), hours=6, limit=1000)
    # ↓ 样本足够才判断情绪走低。
    if len(six) >= 5:
        # ↓ 平均分。
        avg = sum(float(post["score"]) for post in six) / len(six)
        # ↓ 低于阈值。
        if avg <= limits["avg_score"]:
            # ↓ 追加规则。
            rules.append({
                "rule": "avg_score",
                "level": "danger" if avg <= limits["avg_score"] - 0.15 else "warning",
                "metric": round(avg, 4),
                "threshold": limits["avg_score"],
                "message_en": f"The 6-hour average sentiment dropped to {round(avg, 3)}.",
                "message_zh": f"近 6 小时平均情感降至 {round(avg, 3)}，情绪明显走低。",
            })
    # ↓ 新建的预警。
    created = []
    # ↓ 逐条写入。
    for rule in rules:
        # ↓ 去重键。
        dedupe = f"{topic_id}:{rule['rule']}:{today}"
        # ↓ 检查是否存在。
        exists = db.query(
            "SELECT id FROM alerts WHERE user_id = ? AND dedupe_key = ?",
            (int(g.user["id"]), dedupe),
            one=True,
        )
        # ↓ 已存在则跳过。
        if exists:
            # ↓ 继续。
            continue
        # ↓ 插入。
        new_id = db.execute(
            "INSERT INTO alerts(user_id, topic_id, rule, level, metric, threshold, message_en, message_zh, status, dedupe_key, created_at) VALUES(?,?,?,?,?,?,?,?, 'open', ?, ?)",
            (
                int(g.user["id"]),
                int(topic_id),
                rule["rule"],
                rule["level"],
                float(rule["metric"]),
                float(rule["threshold"]),
                rule["message_en"],
                rule["message_zh"],
                dedupe,
                db.now_iso(),
            ),
        )
        # ↓ 记录返回项。
        created.append({
            "id": new_id,
            "topic_id": int(topic_id),
            "rule": rule["rule"],
            "level": rule["level"],
            "metric": rule["metric"],
            "threshold": rule["threshold"],
            "message_en": rule["message_en"],
            "message_zh": rule["message_zh"],
            "status": "open",
            "created_at": db.now_iso(),
        })
    # ↓ 返回。
    return created


@bp.get("/alerts")
@login_required
def alerts_list():
    """列出当前用户的预警。"""
    # ↓ 状态过滤。
    status = str(request.args.get("status") or "all")
    # ↓ 事件过滤。
    topic_id = int(request.args.get("topic_id") or 0)
    # ↓ 条件。
    sql = "SELECT a.*, t.title_en AS topic_title_en, t.title_zh AS topic_title_zh FROM alerts a LEFT JOIN topics t ON t.id = a.topic_id WHERE a.user_id = ?"
    # ↓ 参数。
    params = [int(g.user["id"])]
    # ↓ 状态条件。
    if status in ("open", "ack"):
        # ↓ 追加。
        sql += " AND a.status = ?"
        # ↓ 参数。
        params.append(status)
    # ↓ 事件条件。
    if topic_id:
        # ↓ 追加。
        sql += " AND a.topic_id = ?"
        # ↓ 参数。
        params.append(topic_id)
    # ↓ 排序与限制。
    sql += " ORDER BY a.id DESC LIMIT 100"
    # ↓ 查询。
    rows = db.query(sql, tuple(params))
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows})


@bp.post("/alerts/<int:alert_id>/ack")
@login_required
def alert_ack(alert_id: int):
    """确认一条预警；只能确认自己的预警。"""
    # ↓ 查询归属。
    row = db.query("SELECT * FROM alerts WHERE id = ? AND user_id = ?", (int(alert_id), int(g.user["id"])), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
    # ↓ 更新状态。
    db.execute("UPDATE alerts SET status = 'ack', ack_at = ? WHERE id = ?", (db.now_iso(), int(alert_id)))
    # ↓ 审计。
    db.write_audit("opinion.alert_ack", f"alert={alert_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/thresholds")
@login_required
def thresholds_get():
    """读取当前用户的预警阈值。"""
    # ↓ 返回。
    return jsonify({"ok": True, "thresholds": _thresholds(int(g.user["id"])), "defaults": DEFAULT_THRESHOLDS})


@bp.post("/thresholds")
@login_required
def thresholds_set():
    """保存预警阈值。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 当前值。
    current = _thresholds(int(g.user["id"]))
    # ↓ 逐个校验。
    try:
        # ↓ 负面比例 0.2..0.9。
        negative_ratio = min(0.9, max(0.2, float(data.get("negative_ratio", current["negative_ratio"]))))
        # ↓ 声量倍数 1.1..5。
        volume_spike = min(5.0, max(1.1, float(data.get("volume_spike", current["volume_spike"]))))
        # ↓ 情感均分 -0.8..0。
        avg_score = min(0.0, max(-0.8, float(data.get("avg_score", current["avg_score"]))))
    except Exception:
        # ↓ 非法输入。
        return jsonify({"ok": False, "error": "bad_number", "message": "Thresholds must be numbers."}), 400
    # ↓ 新值。
    values = {"negative_ratio": round(negative_ratio, 4), "volume_spike": round(volume_spike, 4),
              "avg_score": round(avg_score, 4)}
    # ↓ 写设置。
    db.set_setting("opinion_thresholds_" + str(int(g.user["id"])), json.dumps(values))
    # ↓ 审计。
    db.write_audit("opinion.thresholds", json.dumps(values))
    # ↓ 返回。
    return jsonify({"ok": True, "thresholds": values})


# ------------------------------ 帖子列表与详情 ------------------------------

@bp.get("/posts")
@login_required
def posts_list():
    """分页、筛选、搜索帖子。"""
    # ↓ 参数。
    topic_id = int(request.args.get("topic_id") or 0)
    # ↓ 情感。
    sentiment = str(request.args.get("sentiment") or "")
    # ↓ 平台。
    platform = str(request.args.get("platform") or "")
    # ↓ 区域。
    region = str(request.args.get("region") or "")
    # ↓ 来源。
    source = str(request.args.get("source") or "")
    # ↓ 簇。
    cluster = request.args.get("cluster")
    # ↓ 搜索词。
    query_text = str(request.args.get("q") or "").strip()[:80]
    # ↓ 页码。
    try:
        # ↓ 至少 1。
        page = max(1, int(request.args.get("page") or 1))
    except Exception:
        # ↓ 默认。
        page = 1
    # ↓ 每页数量。
    try:
        # ↓ 5..50。
        size = max(5, min(50, int(request.args.get("size") or 12)))
    except Exception:
        # ↓ 默认。
        size = 12
    # ↓ 可见性。
    clause, params = _visible_clause("p")
    # ↓ 基础条件。
    where = [clause]
    # ↓ 事件。
    if topic_id:
        # ↓ 追加。
        where.append("p.topic_id = ?")
        # ↓ 参数。
        params.append(topic_id)
    # ↓ 情感白名单。
    if sentiment in SENTIMENTS:
        # ↓ 追加。
        where.append("p.sentiment = ?")
        # ↓ 参数。
        params.append(sentiment)
    # ↓ 平台白名单。
    if platform in PLATFORMS:
        # ↓ 追加。
        where.append("p.platform = ?")
        # ↓ 参数。
        params.append(platform)
    # ↓ 区域白名单。
    if region in REGIONS:
        # ↓ 追加。
        where.append("p.region = ?")
        # ↓ 参数。
        params.append(region)
    # ↓ 来源白名单。
    if source in ("seed", "stream", "import"):
        # ↓ 追加。
        where.append("p.source = ?")
        # ↓ 参数。
        params.append(source)
    # ↓ 全文搜索：LIKE 通配符。
    if query_text:
        # ↓ 追加。
        where.append("(p.text LIKE ? OR p.author LIKE ?)")
        # ↓ 参数。
        params.extend(["%" + query_text + "%", "%" + query_text + "%"])
    # ↓ 簇过滤：需要先计算当前事件聚类。
    if cluster is not None and cluster != "" and topic_id:
        # ↓ 解析下标。
        try:
            # ↓ 簇下标。
            index = int(cluster)
        except Exception:
            # ↓ 非法值忽略。
            index = -1
        # ↓ 合法时取帖子 ID。
        if index >= 0:
            # ↓ 聚类结果。
            bundle = _cluster_bundle(topic_id)
            # ↓ 该簇的帖子 ID。
            ids = [post_id for post_id, label in bundle.get("labels", {}).items() if int(label) == index]
            # ↓ 空簇直接返回空页。
            if not ids:
                # ↓ 返回。
                return jsonify({"ok": True, "items": [], "total": 0, "page": page, "pages": 0, "size": size})
            # ↓ 占位符。
            where.append("p.id IN (" + ",".join(["?"] * len(ids)) + ")")
            # ↓ 参数。
            params.extend(ids)
    # ↓ 组合 WHERE。
    where_sql = " AND ".join(where)
    # ↓ 总数。
    total_row = db.query("SELECT COUNT(*) AS c FROM posts p WHERE " + where_sql, tuple(params), one=True)
    # ↓ 总数。
    total = int(total_row["c"] if total_row else 0)
    # ↓ 页数。
    pages = int(math.ceil(total / size)) if total else 0
    # ↓ 偏移。
    offset = (page - 1) * size
    # ↓ 查询当前页。
    rows = db.query(
        "SELECT p.*, t.title_en AS topic_title_en, t.title_zh AS topic_title_zh FROM posts p LEFT JOIN topics t ON t.id = p.topic_id WHERE "
        + where_sql
        + " ORDER BY p.created_at DESC LIMIT ? OFFSET ?",
        tuple(params + [size, offset]),
    )
    # ↓ 整理。
    items = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 转换。
        item = _post_dict(row)
        # ↓ 补充事件标题。
        item["topic_title_en"] = row.get("topic_title_en", "")
        # ↓ 中文标题。
        item["topic_title_zh"] = row.get("topic_title_zh", "")
        # ↓ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": total, "page": page, "pages": pages, "size": size})


@bp.get("/posts/<int:post_id>")
@login_required
def post_detail(post_id: int):
    """返回单条帖子详情；越权访问返回 404。"""
    # ↓ 可见性。
    clause, params = _visible_clause("p")
    # ↓ 查询。
    row = db.query(
        "SELECT p.*, t.title_en AS topic_title_en, t.title_zh AS topic_title_zh, t.code AS topic_code FROM posts p LEFT JOIN topics t ON t.id = p.topic_id WHERE p.id = ? AND "
        + clause,
        tuple([int(post_id)] + params),
        one=True,
    )
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Post not found."}), 404
    # ↓ 转换。
    item = _post_dict(row)
    # ↓ 事件信息。
    item["topic_title_en"] = row.get("topic_title_en", "")
    # ↓ 中文。
    item["topic_title_zh"] = row.get("topic_title_zh", "")
    # ↓ 代码。
    item["topic_code"] = row.get("topic_code", "")
    # ↓ 返回。
    return jsonify({"ok": True, "item": item})


# ------------------------------ 导入 ------------------------------

@bp.post("/import")
@login_required
def import_posts():
    """导入纯文本或 CSV 帖子，逐条真实推理后写入数据库。

    支持的格式：
    - 纯文本：一行一条；
    - 带分隔：platform|region|text 或 platform,region,text；
    - CSV：首行可包含 platform,region,text,author 表头。
    """
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 事件 ID。
    topic_id = int(data.get("topic_id") or 0)
    # ↓ 事件必须存在。
    topic = db.query("SELECT * FROM topics WHERE id = ?", (topic_id,), one=True)
    # ↓ 不存在。
    if not topic:
        # ↓ 400。
        return jsonify({"ok": False, "error": "missing_topic", "message": "Please choose a topic first."}), 400
    # ↓ 原始内容。
    content = str(data.get("content") or "")[:300000]
    # ↓ 空内容。
    if not content.strip():
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Paste some posts or upload a CSV file."}), 400
    # ↓ 格式。
    fmt = str(data.get("format") or "auto").lower()
    # ↓ 解析出的条目。
    parsed: list[dict] = []
    # ↓ CSV 解析。
    if fmt == "csv" or (fmt == "auto" and content.lstrip().lower().startswith("platform,")):
        # ↓ 用 csv 读取。
        reader = csv.DictReader(io.StringIO(content))
        # ↓ 逐行。
        for row in reader:
            # ↓ 文本列兼容 text/content/message。
            text = str(row.get("text") or row.get("content") or row.get("message") or "").strip()
            # ↓ 空行跳过。
            if not text:
                continue
            # ↓ 平台。
            platform = str(row.get("platform") or "").strip().lower()
            # ↓ 区域。
            region = str(row.get("region") or "").strip().lower()
            # ↓ 作者。
            author = str(row.get("author") or "").strip()
            # ↓ 追加。
            parsed.append({
                "text": text[:500],
                "platform": platform if platform in PLATFORMS else PLATFORMS[len(parsed) % len(PLATFORMS)],
                "region": region if region in REGIONS else REGIONS[len(parsed) % len(REGIONS)],
                "author": author[:40] or "Imported",
            })
    # ↓ 纯文本解析。
    else:
        # ↓ 逐行。
        for line in content.splitlines():
            # ↓ 去空白。
            line = line.strip()
            # ↓ 空行跳过。
            if not line:
                continue
            # ↓ 默认值。
            platform = PLATFORMS[len(parsed) % len(PLATFORMS)]
            # ↓ 区域。
            region = REGIONS[len(parsed) % len(REGIONS)]
            # ↓ 作者。
            author = "Imported"
            # ↓ 文本。
            text = line
            # ↓ 竖线分隔。
            if "|" in line:
                # ↓ 最多切三份。
                parts = [part.strip() for part in line.split("|", 2)]
                # ↓ 三份且平台合法。
                if len(parts) == 3 and parts[0].lower() in PLATFORMS:
                    # ↓ 平台。
                    platform = parts[0].lower()
                    # ↓ 区域。
                    region = parts[1].lower() if parts[1].lower() in REGIONS else region
                    # ↓ 文本。
                    text = parts[2]
            # ↓ 追加。
            parsed.append({"text": text[:500], "platform": platform, "region": region, "author": author})
    # ↓ 限制 500 条。
    parsed = parsed[:500]
    # ↓ 没有有效内容。
    if not parsed:
        # ↓ 400。
        return jsonify({"ok": False, "error": "no_rows", "message": "No valid posts were found."}), 400
    # ↓ 批量推理。
    results = _classify([item["text"] for item in parsed])
    # ↓ 当前时间。
    now = _utcnow()
    # ↓ 入库结果。
    stored = []
    # ↓ 逐条。
    for index, (item, result) in enumerate(zip(parsed, results)):
        # ↓ 关键词。
        keywords = _attention_terms([item["text"]], [result["score"]], topic["code"], top_k=5)
        # ↓ 时间错开 1 秒，保持稳定排序。
        created = _iso(now - timedelta(seconds=index))
        # ↓ 插入。
        new_id = db.execute(
            "INSERT INTO posts(topic_id, owner_id, platform, region, author, text, sentiment, score, confidence, keywords, cluster_id, likes, comments, shares, source, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                topic_id,
                int(g.user["id"]),
                item["platform"],
                item["region"],
                item["author"],
                item["text"],
                result["sentiment"],
                float(result["score"]),
                float(result["confidence"]),
                json.dumps(keywords, ensure_ascii=False),
                None,
                0,
                0,
                0,
                "import",
                created,
            ),
        )
        # ↓ 记录。
        stored.append({
            "id": new_id,
            "text": item["text"],
            "platform": item["platform"],
            "region": item["region"],
            "sentiment": result["sentiment"],
            "score": result["score"],
            "confidence": result["confidence"],
            "created_at": created,
        })
    # ↓ 阈值检查。
    new_alerts = _ensure_alerts(topic_id)
    # ↓ 审计。
    db.write_audit("opinion.import", f"topic={topic_id} rows={len(stored)}")
    # ↓ 汇总。
    counts = {label: sum(1 for item in stored if item["sentiment"] == label) for label in SENTIMENTS}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "imported": len(stored),
        "items": stored[:20],
        "summary": {"counts": counts,
                    "avg_score": round(sum(item["score"] for item in stored) / max(1, len(stored)), 4)},
        "new_alerts": new_alerts,
    })


# ------------------------------ 简报 ------------------------------

def _compose_brief(locale: str, topic: dict, stats: dict, clusters: list[dict], alerts: list[dict], window_days: int) -> \
        tuple[str, str]:
    """生成中英文 Markdown 简报。

    内容全部来自真实聚合结果：KPI、平台/区域、注意力关键词、聚类簇、预警与热门帖子；
    建议部分使用可解释的规则（例如负面比例超阈值则建议优先回应）。
    """
    # ↓ 语言开关。
    zh = locale == "zh"
    # ↓ 事件标题。
    title = (topic["title_zh"] if zh else topic["title_en"]) + (" 舆情简报" if zh else " — Opinion Brief")
    # ↓ 名称映射。
    platform_names = {
        "weibo": "微博" if zh else "Weibo",
        "xiaohongshu": "小红书" if zh else "Xiaohongshu",
        "zhihu": "知乎" if zh else "Zhihu",
        "douyin": "抖音" if zh else "Douyin",
    }
    # ↓ 区域映射。
    region_names = {
        "east": "东区" if zh else "East campus",
        "west": "西区" if zh else "West campus",
        "south": "南区" if zh else "South campus",
        "north": "北区" if zh else "North campus",
        "off_campus": "校外" if zh else "Off-campus",
    }
    # ↓ 情感名。
    sentiment_names = {"negative": "负面" if zh else "Negative", "neutral": "中性" if zh else "Neutral",
                       "positive": "正面" if zh else "Positive"}
    # ↓ 行列表。
    lines: list[str] = []
    # ↓ 标题。
    lines.append("# " + title)
    # ↓ 元信息。
    lines.append("")
    lines.append(("**监测事件：** " if zh else "**Topic:** ") + topic["title_zh" if zh else "title_en"])
    # ↓ 时间。
    lines.append(("**统计窗口：** 近 " if zh else "**Window:** last ") + str(window_days) + (" 天" if zh else " day(s)"))
    # ↓ 生成时间。
    lines.append(("**生成时间：** " if zh else "**Generated:** ") + db.now_iso())
    # ↓ 摘要。
    lines.append("")
    lines.append("## " + ("一、总体态势" if zh else "1. Situation overview"))
    # ↓ 摘要句。
    if zh:
        # ↓ 中文摘要。
        lines.append(
            f"窗口内共监测到 **{stats['total']}** 条讨论，负面占比 **{round(stats['negative_ratio'] * 100)}%**，"
            f"平均情感 **{stats['avg_score']}** ；近 6 小时声量 {stats['velocity']['last_6h']} 条，"
            f"较前 6 小时变化 **{round(stats['velocity']['growth'] * 100)}%**。"
        )
    else:
        # ↓ 英文摘要。
        lines.append(
            f"**{stats['total']}** posts were monitored in this window. Negative share is **{round(stats['negative_ratio'] * 100)}%**, "
            f"average sentiment is **{stats['avg_score']}**. The last 6 hours saw {stats['velocity']['last_6h']} posts "
            f"(**{round(stats['velocity']['growth'] * 100)}%** vs the previous 6 hours)."
        )
    # ↓ KPI 表格。
    lines.append("")
    lines.append(("| 指标 | 数值 |" if zh else "| Metric | Value |"))
    lines.append("| --- | --- |")
    # ↓ 逐项。
    lines.append(("| 讨论总量 | " if zh else "| Posts | ") + str(stats["total"]) + " |")
    # ↓ 负面。
    lines.append(("| 负面占比 | " if zh else "| Negative share | ") + str(round(stats["negative_ratio"] * 100)) + "% |")
    # ↓ 正面。
    lines.append(("| 正面占比 | " if zh else "| Positive share | ") + str(round(stats["positive_ratio"] * 100)) + "% |")
    # ↓ 平均情感。
    lines.append(("| 平均情感 | " if zh else "| Average sentiment | ") + str(stats["avg_score"]) + " |")
    # ↓ 情感分布。
    lines.append("")
    lines.append("## " + ("二、情感与渠道" if zh else "2. Sentiment and channels"))
    # ↓ 情感明细。
    lines.append("- " + (
        f"负面 {stats['counts']['negative']} 条，中性 {stats['counts']['neutral']} 条，正面 {stats['counts']['positive']} 条。" if zh else f"Negative {stats['counts']['negative']}, neutral {stats['counts']['neutral']}, positive {stats['counts']['positive']}."))
    # ↓ 平台前缀。
    lines.append("- " + ("平台分布：" if zh else "Platforms: "))
    # ↓ 追加平台。
    platform_bits = []
    # ↓ 逐平台。
    for item in stats["platforms"][:4]:
        # ↓ 文案。
        platform_bits.append(
            f"{platform_names.get(item['key'], item['key'])} {item['total']} ({round(item['negative_ratio'] * 100)}%)")
    # ↓ 拼接。
    lines[-1] = lines[-1] + "，".join(platform_bits) if zh else lines[-1] + ", ".join(platform_bits)
    # ↓ 区域行。
    lines.append("- " + ("区域分布：" if zh else "Regions: "))
    # ↓ 区域片段。
    region_bits = []
    # ↓ 逐区域。
    for item in stats["regions"][:5]:
        # ↓ 文案。
        region_bits.append(f"{region_names.get(item['key'], item['key'])} {item['total']}")
    # ↓ 拼接。
    lines[-1] = lines[-1] + ("，".join(region_bits) if zh else ", ".join(region_bits))
    # ↓ 关键词。
    lines.append("")
    lines.append("## " + ("三、注意力关键词" if zh else "3. Attention keywords"))
    # ↓ 说明。
    lines.append((
        "> 注意力权重 = TF-IDF 相关度 × 情感显著度，数值越高代表越接近当前舆情焦点。" if zh else "> Attention weight = TF-IDF relevance x sentiment salience. Higher means closer to the current focal point."))
    # ↓ 词列表。
    for word in stats["keywords"][:10]:
        # ↓ 文案。
        lines.append(f"- **{word['term']}** — {word['weight']}")
    # ↓ 聚类。
    lines.append("")
    lines.append("## " + ("四、话题簇" if zh else "4. Topic clusters"))
    # ↓ 表格。
    lines.append(("| 簇 | 规模 | 负面占比 | 关键词 |" if zh else "| Cluster | Size | Negative | Keywords |"))
    lines.append("| --- | --- | --- | --- |")
    # ↓ 逐簇。
    for cluster in clusters[:6]:
        # ↓ 名称。
        name = cluster["label_zh"] if zh else cluster["label_en"]
        # ↓ 关键词。
        words = ", ".join(item["term"] for item in cluster.get("keywords", [])[:4])
        # ↓ 行。
        lines.append(f"| {name} | {cluster['size']} | {round(cluster['negative_ratio'] * 100)}% | {words} |")
    # ↓ 预警。
    lines.append("")
    lines.append("## " + ("五、预警" if zh else "5. Alerts"))
    # ↓ 无预警。
    if not alerts:
        # ↓ 文案。
        lines.append("- " + ("当前没有未确认预警。" if zh else "No open alerts at the moment."))
    else:
        # ↓ 逐条。
        for alert in alerts[:8]:
            # ↓ 文案。
            lines.append(f"- **{alert['level']}** · " + (alert["message_zh"] if zh else alert["message_en"]))
    # ↓ 热门帖子。
    lines.append("")
    lines.append("## " + ("六、代表性帖子" if zh else "6. Representative posts"))
    # ↓ 逐条。
    for post in stats["top_posts"][:5]:
        # ↓ 平台。
        platform = platform_names.get(post["platform"], post["platform"])
        # ↓ 情感。
        sentiment = sentiment_names.get(post["sentiment"], post["sentiment"])
        # ↓ 文案。
        lines.append(f"- [{platform} · {sentiment} · {post['engagement']}] {post['text']}")
    # ↓ 建议。
    lines.append("")
    lines.append("## " + ("七、处置建议" if zh else "7. Recommended actions"))
    # ↓ 规则建议。
    recommendations: list[str] = []
    # ↓ 负面比例高。
    if stats["negative_ratio"] >= 0.45:
        # ↓ 建议。
        recommendations.append(
            "负面情绪占比偏高，建议在 24 小时内发布针对性回应，并公布整改时间表。" if zh else "Negative sentiment is high. Publish a targeted response within 24 hours and commit to a remediation timeline.")
    # ↓ 声量突增。
    if stats["velocity"]["growth"] >= 0.2:
        # ↓ 建议。
        recommendations.append(
            "讨论量正在快速上升，建议加强监测频率并准备统一口径的问答材料。" if zh else "Volume is rising quickly. Increase monitoring frequency and prepare a consistent Q&A brief.")
    # ↓ 最大簇。
    if clusters:
        # ↓ 最大簇。
        top_cluster = max(clusters, key=lambda item: item["size"])
        # ↓ 建议。
        name = top_cluster["label_zh"] if zh else top_cluster["label_en"]
        recommendations.append((
            f"当前最大话题簇为“{name}”，建议优先回应其中的具体诉求。" if zh else f"The largest cluster is \u201c{name}\u201d; address its concrete requests first."))
    # ↓ 平台。
    if stats["platforms"]:
        # ↓ 负面率最高的平台。
        worst = max(stats["platforms"], key=lambda item: item["negative_ratio"])
        # ↓ 建议。
        recommendations.append((
            f"平台 {platform_names.get(worst['key'], worst['key'])} 的负面率最高（{round(worst['negative_ratio'] * 100)}%），建议重点监测。" if zh else f"{platform_names.get(worst['key'], worst['key'])} has the highest negative share ({round(worst['negative_ratio'] * 100)}%); monitor it closely."))
    # ↓ 兜底建议。
    if not recommendations:
        # ↓ 默认。
        recommendations.append(
            "整体舆情平稳，建议保持日常监测节奏。" if zh else "Overall sentiment is stable. Keep the regular monitoring cadence.")
    # ↓ 写入。
    for text in recommendations[:4]:
        # ↓ 列表项。
        lines.append("- " + text)
    # ↓ 结尾。
    lines.append("")
    lines.append(("---" if zh else "---"))
    lines.append((
        "本简报由 OpinionPulse 离线生成，情感与聚类结果均来自本地模型。" if zh else "Generated offline by OpinionPulse. Sentiment and clusters come from local models."))
    # ↓ 返回标题与正文。
    return title, "\n".join(lines)


def _brief_context(topic_id: int, days: int, locale: str) -> tuple[dict, dict, list, list, str, str]:
    """收集生成简报所需的数据并返回标题与 Markdown。"""
    # ↓ 事件。
    topic = db.query("SELECT * FROM topics WHERE id = ?", (int(topic_id),), one=True)
    # ↓ 聚合统计。
    stats = _aggregate(int(topic_id), 24 * int(days))
    # ↓ 聚类。
    bundle = _cluster_bundle(int(topic_id))
    # ↓ 未确认预警。
    alerts = db.query(
        "SELECT * FROM alerts WHERE user_id = ? AND topic_id = ? AND status = 'open' ORDER BY id DESC LIMIT 8",
        (int(g.user["id"]), int(topic_id)),
    )
    # ↓ 生成正文。
    title, content = _compose_brief(locale, topic, stats, bundle.get("clusters", []), alerts, int(days))
    # ↓ 返回。
    return topic, stats, bundle.get("clusters", []), alerts, title, content


@bp.post("/brief")
@login_required
def generate_brief():
    """生成并保存一份 Markdown 简报。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 事件。
    topic_id = int(data.get("topic_id") or 0)
    # ↓ 校验事件。
    if not db.query("SELECT id FROM topics WHERE id = ?", (topic_id,), one=True):
        # ↓ 400。
        return jsonify({"ok": False, "error": "missing_topic", "message": "Please choose a topic first."}), 400
    # ↓ 窗口天数 1..14。
    try:
        # ↓ 解析。
        days = max(1, min(14, int(data.get("window_days") or 7)))
    except Exception:
        # ↓ 默认 7 天。
        days = 7
    # ↓ 语言。
    locale = "zh" if str(data.get("locale") or "") == "zh" else "en"
    # ↓ 生成前刷新预警，确保简报引用的是最新状态。
    _ensure_alerts(topic_id)
    # ↓ 收集并生成。
    topic, stats, clusters, alerts, title, content = _brief_context(topic_id, days, locale)
    # ↓ 指标 JSON。
    metrics = {
        "total": stats["total"],
        "negative_ratio": stats["negative_ratio"],
        "positive_ratio": stats["positive_ratio"],
        "avg_score": stats["avg_score"],
        "counts": stats["counts"],
        "velocity": stats["velocity"],
        "platforms": stats["platforms"],
        "regions": stats["regions"],
        "keywords": stats["keywords"][:10],
        "clusters": [{"label_en": c["label_en"], "label_zh": c["label_zh"], "size": c["size"],
                      "negative_ratio": c["negative_ratio"]} for c in clusters],
        "window_days": days,
    }
    # ↓ 入库。
    new_id = db.execute(
        "INSERT INTO briefs(user_id, topic_id, title, content, metrics, locale, created_at) VALUES(?,?,?,?,?,?,?)",
        (int(g.user["id"]), topic_id, title, content, json.dumps(metrics, ensure_ascii=False), locale, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("opinion.brief", f"topic={topic_id} brief={new_id} days={days}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "item": {
            "id": new_id,
            "topic_id": topic_id,
            "topic_title_en": topic["title_en"],
            "topic_title_zh": topic["title_zh"],
            "title": title,
            "content": content,
            "metrics": metrics,
            "locale": locale,
            "created_at": db.now_iso(),
        },
    })


@bp.get("/briefs")
@login_required
def briefs_list():
    """列出当前用户的历史简报。"""
    # ↓ 查询。
    rows = db.query(
        "SELECT b.id, b.topic_id, b.title, b.locale, b.created_at, t.title_en AS topic_title_en, t.title_zh AS topic_title_zh FROM briefs b LEFT JOIN topics t ON t.id = b.topic_id WHERE b.user_id = ? ORDER BY b.id DESC LIMIT 30",
        (int(g.user["id"]),),
    )
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows})


@bp.get("/briefs/<int:brief_id>")
@login_required
def brief_detail(brief_id: int):
    """读取一份简报的完整 Markdown。"""
    # ↓ 查询归属。
    row = db.query("SELECT * FROM briefs WHERE id = ? AND user_id = ?", (int(brief_id), int(g.user["id"])), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Brief not found."}), 404
    # ↓ 解析指标。
    try:
        # ↓ JSON。
        metrics = json.loads(row["metrics"] or "{}")
    except Exception:
        # ↓ 容错。
        metrics = {}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "item": {
            "id": int(row["id"]),
            "topic_id": int(row["topic_id"]),
            "title": row["title"],
            "content": row["content"],
            "metrics": metrics,
            "locale": row["locale"],
            "created_at": row["created_at"],
        },
    })


# ------------------------------ 历史与统计 ------------------------------

@bp.get("/history")
@login_required
def history():
    """返回当前用户最近的流帖子、导入帖子与简报。"""
    # ↓ 数量。
    try:
        # ↓ 1..50。
        limit = max(1, min(50, int(request.args.get("limit") or 20)))
    except Exception:
        # ↓ 默认。
        limit = 20
    # ↓ 用户帖子。
    posts = db.query(
        "SELECT p.*, t.title_en AS topic_title_en, t.title_zh AS topic_title_zh FROM posts p LEFT JOIN topics t ON t.id = p.topic_id WHERE p.owner_id = ? AND p.source IN ('stream','import') ORDER BY p.id DESC LIMIT ?",
        (int(g.user["id"]), limit),
    )
    # ↓ 简报。
    briefs = db.query(
        "SELECT id, title, locale, created_at FROM briefs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (int(g.user["id"]), limit),
    )
    # ↓ 流状态。
    streams = db.query(
        "SELECT s.*, t.title_en, t.title_zh FROM streams s LEFT JOIN topics t ON t.id = s.topic_id WHERE s.user_id = ? ORDER BY s.id DESC",
        (int(g.user["id"]),),
    )
    # ↓ 帖子整理。
    items = []
    # ↓ 逐条。
    for row in posts:
        # ↓ 转换。
        item = _post_dict(row)
        # ↓ 标题。
        item["topic_title_en"] = row.get("topic_title_en", "")
        # ↓ 中文标题。
        item["topic_title_zh"] = row.get("topic_title_zh", "")
        # ↓ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "posts": items, "briefs": briefs, "streams": streams})


@bp.get("/stats")
@login_required
def stats():
    """个人使用统计与模型概况。"""
    # ↓ 用户 ID。
    user_id = int(g.user["id"])
    # ↓ 自己产生的帖子。
    own = db.query("SELECT COUNT(*) AS c FROM posts WHERE owner_id = ?", (user_id,), one=True)
    # ↓ 流帖子。
    stream_posts = db.query("SELECT COUNT(*) AS c FROM posts WHERE owner_id = ? AND source = 'stream'", (user_id,),
                            one=True)
    # ↓ 导入帖子。
    imports = db.query("SELECT COUNT(*) AS c FROM posts WHERE owner_id = ? AND source = 'import'", (user_id,), one=True)
    # ↓ 简报数。
    briefs = db.query("SELECT COUNT(*) AS c FROM briefs WHERE user_id = ?", (user_id,), one=True)
    # ↓ 预警总数。
    alerts = db.query("SELECT COUNT(*) AS c FROM alerts WHERE user_id = ?", (user_id,), one=True)
    # ↓ 未确认。
    open_alerts = db.query("SELECT COUNT(*) AS c FROM alerts WHERE user_id = ? AND status = 'open'", (user_id,),
                           one=True)
    # ↓ 全局可见帖子。
    clause, params = _visible_clause("p")
    # ↓ 查询。
    visible = db.query("SELECT COUNT(*) AS c FROM posts p WHERE " + clause, tuple(params), one=True)
    # ↓ 模型指标。
    raw = _load_model().get("raw", {})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "stats": {
            "own_posts": int(own["c"] if own else 0),
            "stream_posts": int(stream_posts["c"] if stream_posts else 0),
            "imported_posts": int(imports["c"] if imports else 0),
            "briefs": int(briefs["c"] if briefs else 0),
            "alerts": int(alerts["c"] if alerts else 0),
            "open_alerts": int(open_alerts["c"] if open_alerts else 0),
            "visible_posts": int(visible["c"] if visible else 0),
        },
        "model": {
            "available": bool(_load_model().get("ready")),
            "accuracy": raw.get("metrics", {}).get("svm", {}).get("accuracy", 0),
            "macro_f1": raw.get("metrics", {}).get("svm", {}).get("macro_f1", 0),
            "vocab_size": len(raw.get("vectorizer", {}).get("vocab", {})),
        },
    })


# ------------------------------ 管理员总览 ------------------------------

@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理员总览：数据规模、来源、平台、预警与最近审计。"""
    # ↓ 各表行数。
    counts = {
        "topics": int(db.query("SELECT COUNT(*) AS c FROM topics", one=True)["c"]),
        "posts": int(db.query("SELECT COUNT(*) AS c FROM posts", one=True)["c"]),
        "streams": int(db.query("SELECT COUNT(*) AS c FROM streams", one=True)["c"]),
        "alerts": int(db.query("SELECT COUNT(*) AS c FROM alerts", one=True)["c"]),
        "briefs": int(db.query("SELECT COUNT(*) AS c FROM briefs", one=True)["c"]),
        "users": int(db.query("SELECT COUNT(*) AS c FROM users", one=True)["c"]),
    }
    # ↓ 来源分布。
    sources = db.query("SELECT source, COUNT(*) AS c FROM posts GROUP BY source ORDER BY c DESC")
    # ↓ 平台分布。
    platforms = db.query("SELECT platform, COUNT(*) AS c FROM posts GROUP BY platform ORDER BY c DESC")
    # ↓ 情感分布。
    sentiments = db.query("SELECT sentiment, COUNT(*) AS c FROM posts GROUP BY sentiment ORDER BY c DESC")
    # ↓ 预警状态。
    alert_status = db.query("SELECT status, COUNT(*) AS c FROM alerts GROUP BY status")
    # ↓ 最近业务审计。
    audit = db.query(
        "SELECT id, username, action, detail, created_at FROM audit WHERE action LIKE 'opinion.%' ORDER BY id DESC LIMIT 15")
    # ↓ 模型指标。
    raw = _load_model().get("raw", {})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "counts": counts,
        "sources": sources,
        "platforms": platforms,
        "sentiments": sentiments,
        "alert_status": alert_status,
        "audit": audit,
        "model": {
            "available": bool(_load_model().get("ready")),
            "accuracy": raw.get("metrics", {}).get("svm", {}).get("accuracy", 0),
            "macro_f1": raw.get("metrics", {}).get("svm", {}).get("macro_f1", 0),
            "trained_at": raw.get("trained_at", ""),
            "vocab_size": len(raw.get("vectorizer", {}).get("vocab", {})),
        },
    })
