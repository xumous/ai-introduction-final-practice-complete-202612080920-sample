# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码：本文件包含大量中文文案、注释与语料。
"""
domain.py —— 农村电商直播脚本工作室（LiveSeller）的业务后端。

功能总览（全部位于 /api/domain/seller 下，除特别说明外都需要登录）：
- GET    /products                     八个本地农产品与两个说服角度
- POST   /script/generate              生成结构化直播脚本（钩子/产地/品质/优惠/异议/催单）
- POST   /ab/compare                   同一产品生成 A/B 两版脚本并给出说服力评分
- POST   /sessions/<id>/comments       模拟一批观众评论：情感分类 + K-Means 聚类
- GET    /sessions/<id>/bandit         当前 UCB 老虎机的手臂统计
- POST   /sessions/<id>/tactic         用 UCB 选择下一个互动策略并模拟收益、更新状态
- GET    /history                      历史会话列表（管理员可加 all=1）
- GET    /history/<id>                 会话详情：脚本、评论、老虎机状态
- DELETE /history/<id>                 删除会话及其脚本/评论/老虎机状态
- GET    /history/<id>/export          导出 Markdown 脚本
- GET    /stats                        个人使用统计与模型准确率
- GET    /model                        模型卡片、指标、公式、策略先验（Method 页使用）
- GET    /admin/overview               管理端总览（仅管理员）

算法说明：
1. 脚本生成 = 模板装配 + 语料检索（TF-IDF + BM25 混合召回），每个段落都附检索证据；
2. 情感分类 = 离线训练的线性 SVM（主）/ 多项式朴素贝叶斯（备），特征器与训练脚本共用
   app/core/seller.py，杜绝训练/推理不一致；
3. 评论聚类 = 运行时对当前批次做 K-Means（无监督，按需训练），用簇中心的高权重词命名；
4. 互动策略 = UCB1 多臂老虎机，手臂来自 tactics.json，先验来自训练脚本的收益模拟；
   奖励由“策略离线均值 + 当前房间情绪 + 噪声”合成，更新后写回数据库。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写会话快照、脚本与模型。
import math  # ↑ UCB 公式中的对数与平方根。
import os  # ↑ 读取模型与种子文件。
import random  # ↑ 模拟评论与收益噪声。
import re  # ↑ 模板占位符替换、数字计数。
import time  # ↑ 生成随机种子与时间戳。

import numpy as np  # ↑ 向量运算：SVM/NB 推理与聚类。

from flask import Blueprint, Response, g, jsonify, request  # ↑ Flask 蓝图、响应与请求对象。

from . import config, db, llm  # ↑ 路径、数据层、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import ml, nlp, rl, seller  # ↑ K-Means、词典情感降级、UCB 老虎机、共享特征器与 NB。

# ↓ 业务蓝图：固定前缀，避免与平台接口冲突。
bp = Blueprint("live_seller", __name__, url_prefix="/api/domain/seller")

# ------------------------------ 资源加载 ------------------------------

# ↓ 单条评论的最大长度：直播评论通常很短，超长文本会拖慢特征计算。
MAX_COMMENT_CHARS = 160
# ↓ 一次模拟评论的上限：20 条足够让页面滚动，又不会让聚类过慢。
MAX_BATCH = 20


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ 用 try 包住所有 IO 与解析异常。
    try:
        # ↓ UTF-8 打开。
        with open(path, "r", encoding="utf-8") as handle:
            # ↓ 解析并返回。
            return json.load(handle)
    except Exception:
        # ↓ 任何失败都降级为默认值。
        return default


# ↓ 训练好的情感模型（SVM 权重、NB 参数、特征器、指标、聚类参考、UCB 先验）。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "seller_models.json"), {})
# ↓ 产品目录：包含八个产品的全部卖点资料。
CATALOGUE = _load_json(os.path.join(config.SEED_DIR, "products.json"), {})
# ↓ 脚本模板：六个段落 × 两个说服角度。
TEMPLATES = _load_json(os.path.join(config.SEED_DIR, "script_templates.json"), {})
# ↓ 互动策略定义。
TACTIC_PAYLOAD = _load_json(os.path.join(config.SEED_DIR, "tactics.json"), {})
# ↓ 种子评论（同时用于训练与运行时模拟池）。
COMMENT_SEED = _load_json(os.path.join(config.SEED_DIR, "comments.json"), {})
# ↓ 方法论文档：Method 页展示与脚本检索共用。
CORPUS_DOCS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {}).get("documents") or []

# ↓ 产品列表。
PRODUCTS = CATALOGUE.get("products") or []
# ↓ 互动策略列表（按 arm 排序，保证下标与 UCB 手臂一致）。
TACTICS = sorted(TACTIC_PAYLOAD.get("arms") or [], key=lambda item: int(item.get("arm", 0)))
# ↓ 种子评论列表。
SEED_COMMENTS = COMMENT_SEED.get("comments") or []

# ↓ 特征器：从模型文件恢复；缺失时为 None，情感分析降级为词典法。
FEATURIZER: seller.Featurizer | None = (
    seller.Featurizer.from_dict(MODEL.get("featurizer") or {})
    if (MODEL.get("featurizer") or {}).get("vocab")
    else None
)
# ↓ 多项式 NB：从模型文件恢复；缺失时为 None。
NB_MODEL: seller.NaiveBayes | None = (
    seller.NaiveBayes.from_dict(MODEL.get("nb", {}).get("model") or {})
    if (MODEL.get("nb", {}).get("model") or {}).get("classes")
    else None
)
# ↓ SVM 权重矩阵：形状 (n_features, n_classes)；缺失时为空数组。
SVM_W = np.asarray((MODEL.get("svm") or {}).get("W") or [], dtype=np.float64)
# ↓ SVM 偏置向量。
SVM_B = np.asarray((MODEL.get("svm") or {}).get("b") or [], dtype=np.float64)
# ↓ SVM 的类别顺序（训练时由 np.unique 排序，运行时必须沿用）。
SVM_CLASSES = list((MODEL.get("svm") or {}).get("classes") or [])
# ↓ 线上主模型：'svm' 或 'nb'；模型文件缺失时用 'lexicon'。
ACTIVE_MODEL = MODEL.get("active_model") or ("svm" if SVM_W.size else "lexicon")
# ↓ 检索模型：加载 corpus.json，使用平台统一的 TF-IDF + BM25 混合召回。
BRAIN = llm.get_engine("live_seller", ["corpus.json"])
# ↓ 文档索引：把检索返回的文本映射回带标题的文档，便于前端展示“依据”。
CORPUS_INDEX: dict[str, dict] = {doc.get("text", ""): doc for doc in CORPUS_DOCS}


def _build_ngram_model() -> nlp.CharNGram:
    """在领域语料与模板台词上训练字符级 3-gram 模型。

    用途：脚本生成仍以“模板 + 检索”为主，n-gram 不负责凭空续写，而是作为
    语域检查器——每个段落的困惑度越低，说明措辞越接近本领域的真实表达。
    这样既保留了可控、具体的生成结果，又真实使用了课程要求中的 n-gram 语言模型。
    """
    # ↓ 训练文本片段：方法论文档优先。
    chunks = [str(doc.get("text", "")) for doc in CORPUS_DOCS]
    # ↓ 再加入所有模板台词的中英文版本，让模型熟悉直播话术的句式。
    for spec in TEMPLATES.get("sections") or []:
        # ↓ 该段落的两个角度。
        for variant in (spec.get("variants") or {}).values():
            # ↓ 逐句。
            for line in variant.get("lines") or []:
                # ↓ 英文。
                chunks.append(str(line.get("en", "")))
                # ↓ 中文。
                chunks.append(str(line.get("zh", "")))
    # ↓ 构造模型。
    model = nlp.CharNGram(n=3)
    # ↓ 训练。
    model.train("\n".join(chunks))
    # ↓ 返回。
    return model


# ↓ 全局 3-gram 模型：模块导入时训练一次，后续请求复用，避免重复计算。
NGRAM = _build_ngram_model()


def _fluency(lines: list[dict]) -> dict:
    """用字符 3-gram 困惑度衡量一段台词的语域自然度。

    PPL = exp( −(1/N) · Σ ln P(c_i | c_{i-2}, c_{i-1}) )
    困惑度越低，说明措辞越接近语料中的真实表达。这里只报告原始困惑度，
    不再映射成容易误导的百分比；它只是生成质量的辅助检查，不改变台词内容。
    """
    # ↓ 把中英文台词拼成一段文本。
    text = " ".join((line.get("en", "") + " " + line.get("zh", "")) for line in lines)
    # ↓ 模型未训练时返回 0，避免除零。
    if not getattr(NGRAM, "charset", None):
        # ↓ 返回占位。
        return {"order": 3, "perplexity": 0.0}
    # ↓ 计算困惑度。
    perplexity = float(NGRAM.perplexity(text))
    # ↓ 返回。
    return {"order": 3, "perplexity": round(perplexity, 2) if math.isfinite(perplexity) else 0.0}


# ↓ 情感标签的中英文名称。
SENTIMENT_LABELS = {
    "positive": {"en": "Positive", "zh": "正面"},
    "neutral": {"en": "Neutral", "zh": "中性"},
    "negative": {"en": "Negative", "zh": "负面"},
}

# ↓ 说服原则词典：用于给脚本打分，也为前端解释“为什么这句有效”。
PERSUASION_RULES = [
    {"key": "authority", "label_en": "Authority", "label_zh": "权威",
     "terms": ["地理标志", "认证", "检测", "报告", "许可", "非遗", "批次", "certif", "licence", "report", "batch"]},
    {"key": "social_proof", "label_en": "Social proof", "label_zh": "社会认同",
     "terms": ["回购", "销量", "评分", "好评", "卖了", "orders", "rating", "sold", "repeat"]},
    {"key": "scarcity", "label_en": "Scarcity", "label_zh": "稀缺",
     "terms": ["仅", "只剩", "限量", "卖完", "最后", "库存", "only", "left", "last", "closes", "stock"]},
    {"key": "reciprocity", "label_en": "Reciprocity", "label_zh": "互惠",
     "terms": ["送", "赠", "免费", "包邮", "教程", "free", "gift", "include"]},
    {"key": "value", "label_en": "Value framing", "label_zh": "价值框架",
     "terms": ["划算", "省", "半价", "比超市", "每份", "value", "cheaper", "half", "per serving"]},
    {"key": "consistency", "label_en": "Consistency", "label_zh": "一致性",
     "terms": ["一直", "老粉", "每次", "还是", "same", "always", "again"]},
]


# ------------------------------ 基础工具 ------------------------------

def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户只能访问自己的，管理员可以访问全部。"""
    # ↓ 按主键查询。
    row = db.query("SELECT * FROM seller_sessions WHERE id = ?", (session_id,), one=True)
    # ↓ 不存在直接返回 None。
    if not row:
        # ↓ 返回。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回会话。
        return row
    # ↓ 归属校验：用户 ID 必须一致。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 不匹配视为不存在，避免泄露他人数据。
        return None
    # ↓ 返回。
    return row


def _product(code: str) -> dict | None:
    """按产品编码查找产品资料。"""
    # ↓ 线性查找：只有八个产品，无需建索引。
    for item in PRODUCTS:
        # ↓ 命中。
        if item.get("code") == code:
            # ↓ 返回。
            return item
    # ↓ 未找到。
    return None


def _price_text(value) -> str:
    """把价格格式化为人类可读的字符串：整数不显示小数，其余保留一位。"""
    # ↓ 尝试转浮点。
    try:
        # ↓ 转换。
        number = float(value)
    except (TypeError, ValueError):
        # ↓ 非数字原样返回。
        return str(value)
    # ↓ 整数价格。
    if abs(number - round(number)) < 1e-9:
        # ↓ 返回整数文本。
        return str(int(round(number)))
    # ↓ 保留一位小数。
    return ("%.1f" % number).rstrip("0").rstrip(".")


def _clamp(value: float, low: float, high: float) -> float:
    """把数值夹在 [low, high] 区间内。"""
    # ↓ 先取较大值再取较小值。
    return max(low, min(high, float(value)))


def _fill(template: str, slots: dict) -> str:
    """替换模板中的 {占位符}；未知占位符替换为空串，避免 KeyError 中断生成。"""
    # ↓ 用正则匹配 {word}，回调里从字典取值。
    return re.sub(r"\{(\w+)\}", lambda match: str(slots.get(match.group(1), "")), template or "")


def _split_first_sentence(text: str, limit: int = 170) -> str:
    """取文本的第一句并截断，用于“为什么这样写”的教练提示。"""
    # ↓ 用平台分句器，兼容中英文标点。
    parts = nlp.split_sentences(text or "")
    # ↓ 没有句子则返回空串。
    if not parts:
        # ↓ 返回。
        return ""
    # ↓ 取第一句并限制长度。
    sentence = parts[0].strip()
    # ↓ 截断。
    if len(sentence) > limit:
        # ↓ 加省略号。
        sentence = sentence[:limit].rstrip() + "…"
    # ↓ 返回。
    return sentence


def _now() -> str:
    """返回 UTC ISO 时间字符串，统一由平台数据层生成。"""
    # ↓ 复用平台实现，保证全站时间格式一致。
    return db.now_iso()


def _json_dump(payload) -> str:
    """把对象序列化为 JSON 字符串（保留中文），用于写数据库。"""
    # ↓ ensure_ascii=False 让数据库里的中文可读。
    return json.dumps(payload, ensure_ascii=False)


def _json_load(text: str, default):
    """安全解析数据库中的 JSON 字段。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        return json.loads(text or "")
    except Exception:
        # ↓ 失败返回默认值。
        return default


def _count_words(text: str) -> int:
    """统计脚本字数：中文按汉字数，英文按单词数，二者相加。"""
    # ↓ 汉字数量。
    cjk = len(re.findall(r"[\u4e00-\u9fa5]", text or ""))
    # ↓ 英文单词数量。
    words = len(re.findall(r"[A-Za-z][A-Za-z'\-]*", text or ""))
    # ↓ 返回总和。
    return cjk + words


# ------------------------------ 情感分析 ------------------------------

def _predict_sentiment(text: str) -> dict:
    """对一条评论做情感三分类，返回标签、概率与使用的模型。

    推理顺序：
    1. 主模型为 SVM 且权重完整：TF-IDF 向量 → 线性得分 → softmax 得到概率；
    2. 主模型为 NB 且参数完整：词频向量 → 对数后验 → softmax；
    3. 模型文件缺失或维度不符：退回平台词典法 nlp.sentiment_score，保证功能不空白。
    """
    # ↓ 归一化文本：限制长度并压缩空白。
    clean = " ".join((text or "").split())[:MAX_COMMENT_CHARS]
    # ↓ 主模型 SVM。
    if ACTIVE_MODEL == "svm" and FEATURIZER is not None and SVM_W.size:
        # ↓ 转成 TF-IDF 向量。
        vector = FEATURIZER.transform(clean)
        # ↓ 维度校验：模型与特征器必须匹配。
        if vector.shape[0] == SVM_W.shape[0]:
            # ↓ 线性得分 = x·W + b。
            scores = vector @ SVM_W + SVM_B
            # ↓ softmax 转概率。
            probs = seller.softmax_rows(scores)[0]
            # ↓ 找出最大概率下标。
            best = int(np.argmax(probs))
            # ↓ 组装标签到概率的字典。
            mapping = {label: float(probs[i]) for i, label in enumerate(SVM_CLASSES)}
            # ↓ 返回。
            return {
                "label": SVM_CLASSES[best],
                "confidence": round(float(probs[best]), 4),
                "probs": {key: round(value, 4) for key, value in mapping.items()},
                "model": "LinearSVM",
            }
    # ↓ 主模型 NB。
    if ACTIVE_MODEL == "nb" and FEATURIZER is not None and NB_MODEL is not None and NB_MODEL.log_likelihood is not None:
        # ↓ 词频向量。
        counts = FEATURIZER.transform_counts(clean)
        # ↓ 维度校验。
        if counts.shape[0] == NB_MODEL.log_likelihood.shape[1]:
            # ↓ 概率（内部已做稳定 softmax）。
            probs = NB_MODEL.predict_proba(counts[None, :])[0]
            # ↓ 最大下标。
            best = int(np.argmax(probs))
            # ↓ 概率字典。
            mapping = {label: float(probs[i]) for i, label in enumerate(NB_MODEL.classes)}
            # ↓ 返回。
            return {
                "label": NB_MODEL.classes[best],
                "confidence": round(float(probs[best]), 4),
                "probs": {key: round(value, 4) for key, value in mapping.items()},
                "model": "NaiveBayes",
            }
    # ↓ 降级：词典法。
    result = nlp.sentiment_score(clean)
    # ↓ 分数映射到置信度：分数绝对值越大越自信。
    confidence = round(_clamp(0.45 + abs(float(result["score"])), 0.35, 0.92), 4)
    # ↓ 返回。
    return {
        "label": result["label"],
        "confidence": confidence,
        "probs": {result["label"]: confidence},
        "model": "Lexicon",
        "hits": result.get("hits", []),
    }


# ------------------------------ 脚本生成 ------------------------------

def _slots(product: dict, lang: str) -> dict:
    """把产品资料转成模板占位符字典。

    lang='en' 取英文卖点，lang='zh' 取中文卖点；两个字典分别渲染同一条模板的
    中英文版本，保证同一段落的中英文表达指向同一组事实。
    """
    # ↓ 语言后缀：en 或 zh。
    suffix = "_en" if lang == "en" else "_zh"
    # ↓ 事实列表。
    facts = product.get("facts" + suffix) or []
    # ↓ 异议列表。
    objections = product.get("objections") or []
    # ↓ 第一条异议（模板里会用到）。
    first = objections[0] if objections else {}
    # ↓ 组装占位符。
    return {
        "name": product.get("name" + suffix, ""),
        "origin": product.get("origin" + suffix, ""),
        "harvest": product.get("harvest" + suffix, ""),
        "taste": product.get("taste" + suffix, ""),
        "cert": product.get("certification" + suffix, ""),
        "price": _price_text(product.get("price", "")),
        "unit": product.get("unit" + suffix, ""),
        "audience": product.get("audience" + suffix, ""),
        "farmer": product.get("farmer" + suffix, ""),
        "offer": product.get("offer" + suffix, ""),
        "shipping": product.get("shipping" + suffix, ""),
        "batch": product.get("batch" + suffix, ""),
        "stock": product.get("stock", ""),
        "rating": product.get("rating", ""),
        "sales": product.get("sales", ""),
        "fact1": facts[0] if len(facts) > 0 else "",
        "fact2": facts[1] if len(facts) > 1 else "",
        "fact3": facts[2] if len(facts) > 2 else "",
        "obj_q": first.get("q" + suffix, ""),
        "obj_a": first.get("a" + suffix, ""),
        "keywords": "、".join(product.get("keywords") or []) if lang == "zh" else ", ".join(
            product.get("keywords") or []),
    }


def _evidence(query: str, product: dict) -> list[dict]:
    """检索与当前段落相关的知识片段，并转成前端可展示的证据结构。"""
    # ↓ 查询词 = 段落方法论 + 产品关键词，让检索既懂方法也懂品类。
    keywords = " ".join(str(item) for item in (product.get("keywords") or [])[:2])
    # ↓ 调用离线检索：TF-IDF 与 BM25 混合排序。
    hits = BRAIN.retrieve((query + " " + keywords).strip(), k=2)
    # ↓ 结果容器。
    evidence = []
    # ↓ 逐条整理。
    for hit in hits:
        # ↓ 分数太低的不展示，避免“为了有引用而引用”。
        if float(hit.get("score", 0)) <= 1e-6:
            # ↓ 跳过。
            continue
        # ↓ 通过文本前缀找到原始文档，拿到标题与单语正文。
        doc = None
        # ↓ 遍历索引。
        for key, value in CORPUS_INDEX.items():
            # ↓ 用前 60 个字符匹配，避免 JSON 转义导致的全等失败。
            if key[:60] == str(hit.get("text", ""))[:60]:
                # ↓ 命中。
                doc = value
                # ↓ 退出循环。
                break
        # ↓ 文档缺失时仍然返回片段，只是没有标题。
        evidence.append({
            "doc": (doc or {}).get("id", ""),
            "title_en": (doc or {}).get("title_en", "Knowledge base"),
            "title_zh": (doc or {}).get("title_zh", "知识库"),
            "snippet_en": _split_first_sentence((doc or {}).get("text_en", hit.get("text", ""))),
            "snippet_zh": _split_first_sentence((doc or {}).get("text_zh", hit.get("text", ""))),
            "score": round(float(hit.get("score", 0)), 4),
        })
    # ↓ 返回。
    return evidence


# ↓ 不同说服角度对原则的权重：A 更依赖权威与社会认同，B 更依赖价值与稀缺。
ANGLE_WEIGHTS = {
    "A": {"authority": 1.0, "social_proof": 1.0, "consistency": 0.6, "reciprocity": 0.4, "value": 0.3, "scarcity": 0.2},
    "B": {"value": 1.0, "scarcity": 1.0, "reciprocity": 0.6, "authority": 0.4, "social_proof": 0.5, "consistency": 0.4},
}


def _score_script(sections: list[dict], objections_used: int, angle: str = "A") -> dict:
    """给脚本打 0-100 的说服力分，并返回可解释的分解。

    评分结构（总和上限 100）：
    - 原则强度（约 36 分）：六个说服原则各自统计命中的关键词种类，最多算 4 种，
      再乘 1.4；这样“提到一次”与“反复强化”会得到不同分数，不会全部顶格；
    - 具体性（16 分）：不同数字（价格、年份、糖度、批次、库存）的种数，每种 2 分；
    - 异议处理（14 分）：处理一条真实异议得 7 分；
    - 节奏（12 分）：平均每句字数落在 12-30 之间得满分，过长或过短扣分；
    - 角度契合（12 分）：按 A/B 各自的原则权重计算，衡量文本是否真的符合该角度。
    这只是离线可解释的启发式分数，用于 A/B 初筛，不等于真实转化率。
    """
    # ↓ 拼接所有中英文台词。
    text_en = " ".join(" ".join(line.get("en", "") for line in section.get("lines", [])) for section in sections)
    # ↓ 中文台词。
    text_zh = " ".join(" ".join(line.get("zh", "") for line in section.get("lines", [])) for section in sections)
    # ↓ 合并并转小写，便于英文匹配。
    combined = (text_en + " " + text_zh).lower()
    # ↓ 分解明细。
    breakdown = []
    # ↓ 原则总分。
    principle_points = 0
    # ↓ 每个原则的命中强度，供角度契合度复用。
    strengths: dict[str, int] = {}
    # ↓ 逐条原则。
    for rule in PERSUASION_RULES:
        # ↓ 命中的不同关键词数量（不是出现次数），最多计 4 种。
        hits = sum(1 for term in rule["terms"] if term.lower() in combined)
        # ↓ 强度上限 4。
        strength = min(4, hits)
        # ↓ 保存。
        strengths[rule["key"]] = strength
        # ↓ 每个强度单位 1.4 分，四舍五入取整。
        points = int(round(strength * 1.4))
        # ↓ 累加。
        principle_points += points
        # ↓ 记录。
        breakdown.append({
            "key": rule["key"],
            "label_en": rule["label_en"],
            "label_zh": rule["label_zh"],
            "hit": hits > 0,
            "hits": hits,
            "points": points,
        })
    # ↓ 具体性：不同数字 token 的种数（重复的价格只算一次）。
    number_tokens = sorted(set(re.findall(r"\d+(?:\.\d+)?", combined)))
    # ↓ 每种 2 分，最高 16。
    specificity_points = min(16, len(number_tokens) * 2)
    # ↓ 异议处理分：每条 7 分，最高 14。
    objection_points = min(14, int(objections_used) * 7)
    # ↓ 平均每句字数：用中英文中较长的一侧估计，避免中文被低估。
    total_words = max(_count_words(text_en), _count_words(text_zh))
    # ↓ 台词总数。
    total_lines = max(1, sum(len(section.get("lines", [])) for section in sections))
    # ↓ 平均句长。
    average_line = total_words / total_lines
    # ↓ 理想区间 12-30 字；偏离越远扣分越多，最多扣 6 分。
    penalty = 0.0 if 12 <= average_line <= 30 else min(6.0, abs(average_line - 21) * 0.8)
    # ↓ 节奏分。
    rhythm_points = int(round(12 - penalty))
    # ↓ 角度权重。
    weights = ANGLE_WEIGHTS.get(angle, ANGLE_WEIGHTS["A"])
    # ↓ 加权强度。
    weighted = sum(weights.get(key, 0.0) * value for key, value in strengths.items())
    # ↓ 理论最大值：每个原则强度 4 乘以权重和。
    maximum = 4.0 * sum(weights.values())
    # ↓ 角度契合分。
    fit_points = int(round(12 * (weighted / maximum))) if maximum else 0
    # ↓ 总分。
    total = int(_clamp(principle_points + specificity_points + objection_points + rhythm_points + fit_points, 0, 100))
    # ↓ 返回。
    return {
        "total": total,
        "principles": principle_points,
        "specificity": specificity_points,
        "objections": objection_points,
        "rhythm": rhythm_points,
        "fit": fit_points,
        "number_tokens": len(number_tokens),
        "average_line": round(average_line, 2),
        "breakdown": breakdown,
    }


def _build_script(product: dict, angle: str = "A") -> dict:
    """核心生成函数：模板 + 检索 + 产品事实，输出完整结构化脚本。

    为什么不是“一句话生成”：直播脚本需要节奏。六个段落各有独立目标、时长与
    主播动作提示；模板保证结构稳定，产品事实保证内容具体，检索证据保证方法有依据。
    """
    # ↓ 角度信息。
    angles = TEMPLATES.get("angles") or {}
    # ↓ 角度标签（A/B）。
    angle_meta = angles.get(angle) or angles.get("A") or {"en": angle, "zh": angle}
    # ↓ 两个语言的占位符字典。
    slots_en = _slots(product, "en")
    # ↓ 中文占位符。
    slots_zh = _slots(product, "zh")
    # ↓ 产品异议列表。
    objections = product.get("objections") or []
    # ↓ 段落容器。
    sections = []
    # ↓ 检索分数累计，用于估计整体置信度。
    score_sum = 0.0
    # ↓ 有效检索条数。
    score_count = 0
    # ↓ 逐段落装配。
    for spec in TEMPLATES.get("sections") or []:
        # ↓ 该角度的模板变体；缺失时退回 A。
        variant = (spec.get("variants") or {}).get(angle) or (spec.get("variants") or {}).get("A") or {}
        # ↓ 台词列表。
        lines = []
        # ↓ 逐句渲染：中英文分别填充，保证指向同一事实。
        for item in variant.get("lines") or []:
            # ↓ 追加。
            lines.append({
                "en": _fill(item.get("en", ""), slots_en),
                "zh": _fill(item.get("zh", ""), slots_zh),
            })
        # ↓ 异议段：追加第二条产品异议，让脚本至少处理两个真实疑虑。
        if spec.get("key") == "objection" and len(objections) > 1:
            # ↓ 第二条异议。
            second = objections[1]
            # ↓ 追加中英文问答。
            lines.append({
                "en": (second.get("q_en", "") + " " + second.get("a_en", "")).strip(),
                "zh": (second.get("q_zh", "") + " " + second.get("a_zh", "")).strip(),
            })
        # ↓ 检索证据。
        evidence = _evidence(spec.get("query_en", ""), product)
        # ↓ 累计分数。
        for hit in evidence:
            # ↓ 累加。
            score_sum += float(hit["score"])
            # ↓ 计数。
            score_count += 1
        # ↓ 教练提示：取第一条证据的中/英第一句。
        coach_en = evidence[0]["snippet_en"] if evidence else ""
        # ↓ 中文教练提示。
        coach_zh = evidence[0]["snippet_zh"] if evidence else ""
        # ↓ 台词字数（取中文与英文中较长者，避免中文字符被低估）。
        section_words = max(
            _count_words(" ".join(line["en"] for line in lines)),
            _count_words(" ".join(line["zh"] for line in lines)),
        )
        # ↓ 组装段落。
        sections.append({
            "key": spec.get("key", ""),
            "order": int(spec.get("order", 0)),
            "start": int(spec.get("start", 0)),
            "end": int(spec.get("end", 0)),
            "duration": int(spec.get("end", 0)) - int(spec.get("start", 0)),
            "timing": f"{int(spec.get('start', 0)) // 60}:{int(spec.get('start', 0)) % 60:02d}–{int(spec.get('end', 0)) // 60}:{int(spec.get('end', 0)) % 60:02d}",
            "title": {"en": spec.get("title_en", ""), "zh": spec.get("title_zh", "")},
            "goal": {"en": spec.get("goal_en", ""), "zh": spec.get("goal_zh", "")},
            "technique": {"en": spec.get("technique_en", ""), "zh": spec.get("technique_zh", "")},
            "lines": lines,
            "cue": {"en": variant.get("cue_en", ""), "zh": variant.get("cue_zh", "")},
            "coach_note": {"en": coach_en, "zh": coach_zh},
            "evidence": evidence,
            "word_count": section_words,
            "fluency": _fluency(lines),
        })
    # ↓ 异议处理条数（第一条模板 + 第二条追加）。
    objections_used = 2 if len(objections) > 1 else (1 if objections else 0)
    # ↓ 说服力评分（传入角度，用于计算角度契合度）。
    score = _score_script(sections, objections_used, angle)
    # ↓ 总时长。
    total_duration = max((section["end"] for section in sections), default=300)
    # ↓ 总台词数。
    total_lines = sum(len(section["lines"]) for section in sections)
    # ↓ 总字数。
    total_words = sum(section["word_count"] for section in sections)
    # ↓ 检索置信度：平均分映射到 [0.5, 0.95]；没有证据时给 0.6。
    confidence = round(_clamp(0.5 + 0.45 * (score_sum / max(1, score_count)), 0.5, 0.95), 3) if score_count else 0.6
    # ↓ 名称（两种语言）。
    name_en = product.get("name_en", "")
    # ↓ 中文名。
    name_zh = product.get("name_zh", "")
    # ↓ 摘要。
    summary_en = (
        f"A {total_duration}-second {angle_meta['en'].lower()} script for {name_en}: "
        f"{len(sections)} sections, {total_lines} spoken lines, persuasion score {score['total']}/100."
    )
    # ↓ 中文摘要。
    summary_zh = (
        f"面向{name_zh}的 {total_duration} 秒“{angle_meta['zh']}”脚本："
        f"{len(sections)} 个段落、{total_lines} 句台词，说服力评分 {score['total']}/100。"
    )
    # ↓ 3-gram 语域检查的汇总：各段困惑度与分数的平均值。
    perplexities = [section["fluency"]["perplexity"] for section in sections if section["fluency"]["perplexity"] > 0]
    # ↓ 平均困惑度。
    average_perplexity = round(sum(perplexities) / len(perplexities), 2) if perplexities else 0.0
    # ↓ 汇总结构：只保留可解释的原始困惑度。
    lm_summary = {
        "order": 3,
        "documents": len(CORPUS_DOCS),
        "average_perplexity": average_perplexity,
    }
    # ↓ 返回完整脚本。
    return {
        "product_code": product.get("code", ""),
        "product_name": {"en": name_en, "zh": name_zh},
        "angle": angle,
        "angle_label": {"en": angle_meta.get("en", angle), "zh": angle_meta.get("zh", angle)},
        "angle_desc": {"en": angle_meta.get("desc_en", ""), "zh": angle_meta.get("desc_zh", "")},
        "confidence": confidence,
        "total_duration": total_duration,
        "total_lines": total_lines,
        "word_count": total_words,
        "persuasion_score": score["total"],
        "score_breakdown": score,
        "lm": lm_summary,
        "sections": sections,
        "summary": {"en": summary_en, "zh": summary_zh},
        "generated_at": _now(),
    }


def _markdown(script: dict, session: dict | None = None) -> str:
    """把脚本导出为 Markdown，便于老师保存进报告或发给运营。"""
    # ↓ 标题：产品名 + 角度。
    lines = ["# " + (script.get("product_name", {}).get("en") or "Live script") + " · " + (
            script.get("angle_label", {}).get("en") or script.get("angle", "")), ""]
    # ↓ 元信息。
    lines.append(f"- Generated: {script.get('generated_at', '')}")
    # ↓ 时长。
    lines.append(f"- Duration: {script.get('total_duration', 0)} s")
    # ↓ 说服力。
    lines.append(f"- Persuasion score: {script.get('persuasion_score', 0)}/100")
    # ↓ 置信度。
    lines.append(f"- Retrieval confidence: {script.get('confidence', 0)}")
    # ↓ 会话 ID（可选）。
    if session:
        # ↓ 追加。
        lines.append(f"- Session: #{session.get('id', '')}")
    # ↓ 空行。
    lines.append("")
    # ↓ 逐段落。
    for section in script.get("sections") or []:
        # ↓ 段落标题 + 时间。
        lines.append(
            f"## {section.get('order')}. {section.get('title', {}).get('en', '')} ({section.get('timing', '')})")
        # ↓ 段落目标。
        lines.append(f"_Goal: {section.get('goal', {}).get('en', '')}_")
        # ↓ 空行。
        lines.append("")
        # ↓ 台词：英文在前，中文在后，方便双语对照。
        for item in section.get("lines") or []:
            # ↓ 英文。
            lines.append("- EN: " + item.get("en", ""))
            # ↓ 中文。
            lines.append("  ZH: " + item.get("zh", ""))
        # ↓ 主播动作。
        lines.append("")
        # ↓ 英文提示。
        lines.append(f"**Host cue:** {section.get('cue', {}).get('en', '')}")
        # ↓ 中文提示。
        lines.append(f"**主播提示:** {section.get('cue', {}).get('zh', '')}")
        # ↓ 依据。
        if section.get("evidence"):
            # ↓ 取第一条。
            first = section["evidence"][0]
            # ↓ 追加。
            lines.append(f"> Why it works — {first.get('title_en', '')}: {first.get('snippet_en', '')}")
        # ↓ 段落间空行。
        lines.append("")
    # ↓ 返回 Markdown 文本。
    return "\n".join(lines)


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表：会话、脚本、老虎机状态、评论、事件。全部带 IF NOT EXISTS，保证 seed 幂等。
SCHEMA = """
         -- ↓ 会话表：一次“生成脚本 / A-B 对比”对应一条会话，是历史记录的顶层单位。
         CREATE TABLE IF NOT EXISTS seller_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户（所有权校验）
             product_code
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 产品编码
             title_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文标题（产品 + 角度）
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文标题
             mode
             TEXT
             NOT
             NULL
             DEFAULT
             'single',      -- single=单脚本, ab=A/B 对比
             product_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 产品快照（防止种子数据变化后历史失真）
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             last_active
             TEXT
             NOT
             NULL           -- 最近互动时间（评论/策略）
         );

-- ↓ 脚本表：一条会话可以有一个或两个脚本（A/B）。
         CREATE TABLE IF NOT EXISTS seller_scripts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             session_id
             INTEGER
             NOT
             NULL,          -- 所属会话
             user_id
             INTEGER
             NOT
             NULL,          -- 冗余用户 ID，便于统计
             variant
             TEXT
             NOT
             NULL
             DEFAULT
             'A',           -- 变体标识
             angle
             TEXT
             NOT
             NULL
             DEFAULT
             'A',           -- 说服角度
             persuasion_score
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 0-100 启发式评分
             word_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 字数
             script_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整脚本
             created_at
             TEXT
             NOT
             NULL,          -- 生成时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES seller_sessions
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 老虎机状态：每个会话 × 每个手臂一行，保存拉动次数与累计收益。
         CREATE TABLE IF NOT EXISTS seller_bandit
         (
             session_id
             INTEGER
             NOT
             NULL, -- 会话
             arm
             INTEGER
             NOT
             NULL, -- 手臂下标（0-4）
             count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,    -- 被选择次数
             total_reward
             REAL
             NOT
             NULL
             DEFAULT
             0,    -- 累计收益
             updated_at
             TEXT
             NOT
             NULL, -- 最后更新时间
             PRIMARY
             KEY
         (
             session_id,
             arm
         ), -- 复合主键，天然去重
             FOREIGN KEY
         (
             session_id
         ) REFERENCES seller_sessions
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 评论表：保存模拟评论、真实标签、预测标签与聚类编号。
         CREATE TABLE IF NOT EXISTS seller_comments
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             session_id
             INTEGER
             NOT
             NULL,          -- 会话
             text
             TEXT
             NOT
             NULL,          -- 评论原文
             true_label
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 模拟时的真实情感（用于演示一致率）
             label
             TEXT
             NOT
             NULL,          -- 模型预测情感
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 预测置信度
             cluster
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- K-Means 簇编号
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES seller_sessions
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 事件表：记录每批评论与每次策略选择，便于复盘。
         CREATE TABLE IF NOT EXISTS seller_events
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             session_id
             INTEGER
             NOT
             NULL,          -- 会话
             kind
             TEXT
             NOT
             NULL,          -- comments / tactic
             detail
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 详情 JSON
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES seller_sessions
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 历史列表按用户与时间倒序查询。
         CREATE INDEX IF NOT EXISTS idx_seller_sessions_user ON seller_sessions(user_id, id DESC);
-- ↓ 脚本按会话查询。
         CREATE INDEX IF NOT EXISTS idx_seller_scripts_session ON seller_scripts(session_id, id);
-- ↓ 评论按会话与时间查询。
         CREATE INDEX IF NOT EXISTS idx_seller_comments_session ON seller_comments(session_id, id DESC); \
         """


def seed(conn) -> None:
    """创建业务表，并在首次启动时写入一条演示会话（幂等）。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)
    # ↓ 已有会话则不重复插入。
    count = conn.execute("SELECT COUNT(*) FROM seller_sessions").fetchone()[0]
    # ↓ 幂等返回。
    if count:
        # ↓ 直接返回。
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到则跳过演示数据。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 演示产品：临安山核桃。
    product = _product("linan_pecan")
    # ↓ 产品缺失（数据文件损坏）则跳过。
    if not product:
        # ↓ 返回。
        return
    # ↓ 生成演示脚本：产地信任角度。
    script = _build_script(product, "A")
    # ↓ 标题。
    title_en = product["name_en"] + " · " + script["angle_label"]["en"]
    # ↓ 中文标题。
    title_zh = product["name_zh"] + " · " + script["angle_label"]["zh"]
    # ↓ 当前时间。
    now = _now()
    # ↓ 插入会话。
    cursor = conn.execute(
        "INSERT INTO seller_sessions(user_id, product_code, title_en, title_zh, mode, product_json, created_at, last_active) VALUES(?,?,?,?,?,?,?,?)",
        (demo[0], product["code"], title_en, title_zh, "single", _json_dump(product), now, now),
    )
    # ↓ 会话 ID。
    session_id = cursor.lastrowid
    # ↓ 插入脚本。
    conn.execute(
        "INSERT INTO seller_scripts(session_id, user_id, variant, angle, persuasion_score, word_count, script_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (session_id, demo[0], "A", "A", script["persuasion_score"], script["word_count"], _json_dump(script), now),
    )
    # ↓ 写入三条演示评论，让历史详情不是空的。
    for text in ["这个山核桃看着真香，已经下单了", "什么时候发货？", "有点贵，超市没这么贵"]:
        # ↓ 预测情感。
        result = _predict_sentiment(text)
        # ↓ 插入。
        conn.execute(
            "INSERT INTO seller_comments(session_id, text, true_label, label, confidence, cluster, created_at) VALUES(?,?,?,?,?,?,?)",
            (session_id, text, result["label"], result["label"], result["confidence"], 0, now),
        )
    # ↓ 提交由调用方统一执行，这里只保证语句已执行。
    return None


# ------------------------------ 产品与生成路由 ------------------------------

@bp.get("/products")
@login_required
def products():
    """返回八个农产品、两个说服角度与生成参数说明。"""
    # ↓ 只返回前端需要的字段，避免把整份种子数据全部暴露。
    items = [{
        "code": item.get("code"),
        "name_en": item.get("name_en"),
        "name_zh": item.get("name_zh"),
        "origin_en": item.get("origin_en"),
        "origin_zh": item.get("origin_zh"),
        "harvest_en": item.get("harvest_en"),
        "harvest_zh": item.get("harvest_zh"),
        "taste_en": item.get("taste_en"),
        "taste_zh": item.get("taste_zh"),
        "certification_en": item.get("certification_en"),
        "certification_zh": item.get("certification_zh"),
        "price": item.get("price"),
        "unit_en": item.get("unit_en"),
        "unit_zh": item.get("unit_zh"),
        "audience_en": item.get("audience_en"),
        "audience_zh": item.get("audience_zh"),
        "stock": item.get("stock"),
        "rating": item.get("rating"),
        "sales": item.get("sales"),
        "tags_en": item.get("tags_en"),
        "tags_zh": item.get("tags_zh"),
    } for item in PRODUCTS]
    # ↓ 角度。
    angles = [{"key": key, **value} for key, value in (TEMPLATES.get("angles") or {}).items()]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "angles": angles, "count": len(items)})


def _merge_product(data: dict) -> dict | None:
    """合并用户表单覆盖项与产品库存资料，返回可生成脚本的产品字典。"""
    # ↓ 先按编码取产品。
    base = _product(str(data.get("product_code", "")))
    # ↓ 允许完全自定义：只有名称时构造一个临时产品，便于老师现场录入。
    if base is None:
        # ↓ 没有名称无法生成。
        if not str(data.get("name_en") or data.get("name_zh") or "").strip():
            # ↓ 返回 None 由调用方报错。
            return None
        # ↓ 空模板。
        base = {
            "code": "custom",
            "name_en": "Custom product",
            "name_zh": "自定义产品",
            "origin_en": "a local farm",
            "origin_zh": "本地农场",
            "harvest_en": "this week",
            "harvest_zh": "本周",
            "taste_en": "fresh",
            "taste_zh": "新鲜",
            "certification_en": "supplier documents available",
            "certification_zh": "可提供供货资料",
            "price": 0,
            "unit_en": "one pack",
            "unit_zh": "一份",
            "audience_en": "local families",
            "audience_zh": "本地家庭",
            "facts_en": ["Small-batch production"],
            "facts_zh": ["小批量生产"],
            "offer_en": "Ask the host for today's bundle",
            "offer_zh": "今天的组合装请询问主播",
            "shipping_en": "Ships from the farm",
            "shipping_zh": "产地直发",
            "batch_en": "today",
            "batch_zh": "今日",
            "objections": [],
            "keywords": [],
            "stock": 50,
            "rating": 5.0,
            "sales": 0,
            "farmer_en": "the grower",
            "farmer_zh": "种植户",
        }
    # ↓ 复制，避免修改模块级缓存。
    product = json.loads(json.dumps(base, ensure_ascii=False))
    # ↓ 字段映射：表单字段 -> 产品字段，中英文都更新。
    overrides = {
        "name_en": data.get("name_en"),
        "name_zh": data.get("name_zh"),
        "origin_en": data.get("origin_en"),
        "origin_zh": data.get("origin_zh"),
        "harvest_en": data.get("harvest_en"),
        "harvest_zh": data.get("harvest_zh"),
        "taste_en": data.get("taste_en"),
        "taste_zh": data.get("taste_zh"),
        "certification_en": data.get("certification_en"),
        "certification_zh": data.get("certification_zh"),
        "audience_en": data.get("audience_en"),
        "audience_zh": data.get("audience_zh"),
    }
    # ↓ 逐字段覆盖：只有非空值才覆盖，避免把默认资料清空。
    for key, value in overrides.items():
        # ↓ 转字符串并去空白。
        text = str(value or "").strip()
        # ↓ 非空才覆盖。
        if text:
            # ↓ 写入。
            product[key] = text[:120]
    # ↓ 价格覆盖。
    if data.get("price") not in (None, ""):
        # ↓ 尝试转浮点。
        try:
            # ↓ 写入。
            product["price"] = round(float(data["price"]), 2)
        except (TypeError, ValueError):
            # ↓ 非法价格保持原值。
            pass
    # ↓ 返回。
    return product


@bp.post("/script/generate")
@login_required
def generate_script():
    """生成一份结构化直播脚本，并保存为一条历史会话。"""
    # ↓ 读取请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 合并产品。
    product = _merge_product(data)
    # ↓ 无产品则报错。
    if product is None:
        # ↓ 返回 400。
        return jsonify(
            {"ok": False, "error": "missing_product", "message": "Select a product or enter a product name."}), 400
    # ↓ 角度：只接受 A/B。
    angle = str(data.get("variant", "A")).upper()
    # ↓ 非法值回退 A。
    if angle not in ("A", "B"):
        # ↓ 回退。
        angle = "A"
    # ↓ 生成脚本。
    script = _build_script(product, angle)
    # ↓ 标题。
    title_en = product["name_en"] + " · " + script["angle_label"]["en"]
    # ↓ 中文标题。
    title_zh = product["name_zh"] + " · " + script["angle_label"]["zh"]
    # ↓ 当前时间。
    now = _now()
    # ↓ 插入会话。
    session_id = db.execute(
        "INSERT INTO seller_sessions(user_id, product_code, title_en, title_zh, mode, product_json, created_at, last_active) VALUES(?,?,?,?,?,?,?,?)",
        (g.user["id"], product["code"], title_en, title_zh, "single", _json_dump(product), now, now),
    )
    # ↓ 插入脚本。
    script_id = db.execute(
        "INSERT INTO seller_scripts(session_id, user_id, variant, angle, persuasion_score, word_count, script_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (session_id, g.user["id"], angle, angle, script["persuasion_score"], script["word_count"], _json_dump(script),
         now),
    )
    # ↓ 审计：记录生成动作但不记录整份脚本，避免日志膨胀。
    db.write_audit("seller.generate",
                   f"session={session_id} product={product['code']} angle={angle} score={script['persuasion_score']}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "script_id": script_id,
        "title": {"en": title_en, "zh": title_zh},
        "product": product,
        "script": script,
    })


@bp.post("/ab/compare")
@login_required
def ab_compare():
    """同一产品同时生成 A/B 两版脚本，保存为一条 mode=ab 的会话并返回对比。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 合并产品。
    product = _merge_product(data)
    # ↓ 校验。
    if product is None:
        # ↓ 返回 400。
        return jsonify(
            {"ok": False, "error": "missing_product", "message": "Select a product or enter a product name."}), 400
    # ↓ 生成 A。
    script_a = _build_script(product, "A")
    # ↓ 生成 B。
    script_b = _build_script(product, "B")
    # ↓ 当前时间。
    now = _now()
    # ↓ 标题。
    title_en = product["name_en"] + " · A/B comparison"
    # ↓ 中文标题。
    title_zh = product["name_zh"] + " · A/B 对比"
    # ↓ 插入会话。
    session_id = db.execute(
        "INSERT INTO seller_sessions(user_id, product_code, title_en, title_zh, mode, product_json, created_at, last_active) VALUES(?,?,?,?,?,?,?,?)",
        (g.user["id"], product["code"], title_en, title_zh, "ab", _json_dump(product), now, now),
    )
    # ↓ 两条脚本一起写。
    ids = {}
    # ↓ 逐个变体。
    for variant, script in (("A", script_a), ("B", script_b)):
        # ↓ 插入。
        ids[variant] = db.execute(
            "INSERT INTO seller_scripts(session_id, user_id, variant, angle, persuasion_score, word_count, script_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (session_id, g.user["id"], variant, variant, script["persuasion_score"], script["word_count"],
             _json_dump(script), now),
        )
    # ↓ 判定胜者：评分高者胜；相同则 A 胜（稳定输出）。
    winner = "A" if script_a["persuasion_score"] >= script_b["persuasion_score"] else "B"
    # ↓ 审计。
    db.write_audit("seller.ab_compare", f"session={session_id} product={product['code']} winner={winner}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "script_ids": ids,
        "product": product,
        "variants": {"A": script_a, "B": script_b},
        "winner": winner,
        "markdown": {"A": _markdown(script_a), "B": _markdown(script_b)},
    })


# ------------------------------ 评论流 ------------------------------

# ↓ 正向特征：用于生成产品相关的模拟评论。
SIM_POS_FEATURES = ["口感很好", "很新鲜", "包装很精致", "物流很快", "价格实惠", "分量很足", "回购两次了"]
# ↓ 负向特征。
SIM_NEG_FEATURES = ["有点贵", "发货太慢", "包装压坏了", "有陈味", "口感一般", "和直播里不一样"]
# ↓ 中性问题。
SIM_NEU_QUESTIONS = ["什么时候发货", "能开发票吗", "保质期多久", "产地是哪里", "有优惠券吗", "多大一包"]


def _label_sequence(count: int, tone: str, rng: random.Random) -> list[str]:
    """按语气权重生成本批评论的真实情感序列。"""
    # ↓ 权重表：mixed 接近真实直播间，positive 用于演示“暖场”，negative 用于演示“翻车”。
    weights = {
        "mixed": (0.50, 0.30, 0.20),
        "positive": (0.72, 0.20, 0.08),
        "negative": (0.15, 0.25, 0.60),
    }.get(tone, (0.50, 0.30, 0.20))
    # ↓ 标签顺序与权重一致。
    labels = ["positive", "neutral", "negative"]
    # ↓ 结果。
    result = []
    # ↓ 逐条抽样。
    for _ in range(count):
        # ↓ random.choices 按权重抽取一个标签。
        result.append(rng.choices(labels, weights=weights, k=1)[0])
    # ↓ 返回。
    return result


def _simulate_text(label: str, product: dict, rng: random.Random) -> tuple[str, str]:
    """为指定情感生成一条中英文评论，返回 (中文, 英文)。

    生成策略：一半来自人工种子评论（保证自然度），一半来自产品槽位模板
    （保证评论与当前直播的产品相关，而不是放之四海皆准的废话）。
    """
    # ↓ 该情感的种子池。
    pool = [item for item in SEED_COMMENTS if item.get("label") == label]
    # ↓ 一半概率使用种子。
    if pool and rng.random() < 0.5:
        # ↓ 随机取一条。
        item = rng.choice(pool)
        # ↓ 返回原文与英文对照。
        return str(item.get("text", "")), str(item.get("text_en", ""))
    # ↓ 使用产品模板。
    name = product.get("name_zh", "")
    # ↓ 英文名。
    name_en = product.get("name_en", "")
    # ↓ 正向模板。
    if label == "positive":
        # ↓ 特征。
        feature = rng.choice(SIM_POS_FEATURES)
        # ↓ 中文候选。
        candidates_zh = [
            name + "收到了，" + feature,
            "回购" + name + "第二次了，" + feature,
            "给爸妈买的" + name + "，" + feature,
            name + "确实" + feature,
        ]
        # ↓ 英文候选。
        candidates_en = [
            name_en + " arrived, it tastes great",
            "ordered " + name_en + " again, very fresh",
            "bought " + name_en + " for my parents, well packed",
        ]
        # ↓ 返回。
        return rng.choice(candidates_zh), rng.choice(candidates_en)
    # ↓ 中性模板。
    if label == "neutral":
        # ↓ 问题。
        question = rng.choice(SIM_NEU_QUESTIONS)
        # ↓ 中文。
        zh = name + question + "？"
        # ↓ 英文。
        en = "when will " + name_en + " ship" if "发货" in question else "question about " + name_en + ": " + question
        # ↓ 返回。
        return zh, en
    # ↓ 负向模板。
    feature = rng.choice(SIM_NEG_FEATURES)
    # ↓ 中文。
    zh = name + feature
    # ↓ 英文。
    en = name_en + " is too expensive" if "贵" in feature else name_en + ": " + feature
    # ↓ 返回。
    return zh, en


def _cluster_items(items: list[dict]) -> tuple[list[dict], dict]:
    """对一批已分类评论做 K-Means 聚类，返回 (带 cluster 的评论, 簇摘要)。"""
    # ↓ 少于两条无法形成有意义的簇，直接全部归为 0。
    if len(items) < 2 or FEATURIZER is None:
        # ↓ 逐条补 cluster 字段。
        for item in items:
            # ↓ 归簇。
            item["cluster"] = 0
        # ↓ 返回。
        return items, {"k": 1, "inertia": 0.0,
                       "clusters": [{"cluster": 0, "size": len(items), "dominant": "neutral", "top_terms": []}]}
    # ↓ 向量化：TF-IDF 对情感与主题都有区分度。
    matrix = FEATURIZER.transform_many([item["text"] for item in items], mode="tfidf")
    # ↓ 簇数：最多 3，且不超过样本数。
    k = max(1, min(3, len(items)))
    # ↓ 训练 K-Means；固定种子保证同一批数据结果可复现。
    model = ml.KMeans(n_clusters=k, n_init=5, seed=11).fit(matrix)
    # ↓ 写回 cluster。
    for index, item in enumerate(items):
        # ↓ numpy 整数转 Python int，保证 JSON 可序列化。
        item["cluster"] = int(model.labels_[index])
    # ↓ 簇摘要。
    clusters = []
    # ↓ 逐簇。
    for cluster_id in range(k):
        # ↓ 成员下标。
        members = [index for index, item in enumerate(items) if item["cluster"] == cluster_id]
        # ↓ 空簇跳过。
        if not members:
            # ↓ 继续。
            continue
        # ↓ 主导情感：该簇内预测标签的众数。
        counts = {}
        # ↓ 统计。
        for index in members:
            # ↓ 取标签。
            label = items[index]["label"]
            # ↓ 计数。
            counts[label] = counts.get(label, 0) + 1
        # ↓ 众数。
        dominant = max(counts, key=counts.get)
        # ↓ 簇中心的高权重词。
        terms = FEATURIZER.top_terms(model.cluster_centers[cluster_id], k=4)
        # ↓ 追加。
        clusters.append({
            "cluster": cluster_id,
            "size": len(members),
            "dominant": dominant,
            "counts": counts,
            "top_terms": terms,
        })
    # ↓ 返回。
    return items, {"k": int(k), "inertia": round(float(model.inertia), 4), "clusters": clusters}


@bp.post("/sessions/<int:session_id>/comments")
@login_required
def stream_comments(session_id: int):
    """模拟一批观众评论：生成 → 情感分类 → K-Means 聚类 → 写库 → 返回。"""
    # ↓ 校验会话归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 数量：夹在 1..MAX_BATCH。
    count = int(_clamp(data.get("count", 8), 1, MAX_BATCH))
    # ↓ 语气：mixed / positive / negative。
    tone = str(data.get("tone", "mixed")).lower()
    # ↓ 非法语气回退 mixed。
    if tone not in ("mixed", "positive", "negative"):
        # ↓ 回退。
        tone = "mixed"
    # ↓ 产品快照。
    product = _json_load(session.get("product_json"), {}) or {}
    # ↓ 已有点评数量：用于生成不同的随机种子与批次号。
    existing = db.query("SELECT COUNT(*) AS c FROM seller_comments WHERE session_id = ?", (session_id,), one=True)["c"]
    # ↓ 随机数：同一会话同一批次可复现，不同批次不同。
    rng = random.Random(int(session_id) * 7919 + int(existing) + 17)
    # ↓ 真实标签序列。
    truth = _label_sequence(count, tone, rng)
    # ↓ 评论容器。
    items = []
    # ↓ 逐条生成。
    for index, true_label in enumerate(truth):
        # ↓ 生成中英文文本。
        text_zh, text_en = _simulate_text(true_label, product, rng)
        # ↓ 12% 概率展示英文（模拟海外观众或双语直播间）。
        use_en = bool(text_en) and rng.random() < 0.12
        # ↓ 最终文本。
        text = (text_en if use_en else text_zh)[:MAX_COMMENT_CHARS]
        # ↓ 情感预测。
        result = _predict_sentiment(text)
        # ↓ 组装条目。
        items.append({
            "text": text,
            "text_extra": text_zh if use_en else text_en,
            "true_label": true_label,
            "label": result["label"],
            "confidence": result["confidence"],
            "probs": result.get("probs", {}),
            "model": result.get("model", ""),
            "audience": "viewer_" + str(rng.randint(1000, 9999)),
            "index": index,
        })
    # ↓ 聚类。
    items, cluster_summary = _cluster_items(items)
    # ↓ 当前时间。
    now = _now()
    # ↓ 逐条写库。
    for item in items:
        # ↓ 插入。
        db.execute(
            "INSERT INTO seller_comments(session_id, text, true_label, label, confidence, cluster, created_at) VALUES(?,?,?,?,?,?,?)",
            (session_id, item["text"], item["true_label"], item["label"], float(item["confidence"]),
             int(item["cluster"]), now),
        )
    # ↓ 更新会话活跃时间。
    db.execute("UPDATE seller_sessions SET last_active = ? WHERE id = ?", (now, session_id))
    # ↓ 统计情感分布。
    counts = {}
    # ↓ 逐条累计。
    for item in items:
        # ↓ 计数。
        counts[item["label"]] = counts.get(item["label"], 0) + 1
    # ↓ 与真实标签的一致率，用于演示模型效果。
    agreement = sum(1 for item in items if item["label"] == item["true_label"]) / max(1, len(items))
    # ↓ 写事件。
    db.execute(
        "INSERT INTO seller_events(session_id, kind, detail, created_at) VALUES(?,?,?,?)",
        (session_id, "comments", _json_dump({"count": count, "tone": tone, "counts": counts}), now),
    )
    # ↓ 审计。
    db.write_audit("seller.comments", f"session={session_id} count={count} tone={tone} agreement={round(agreement, 3)}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": items,
        "batch": int(existing) // max(1, count) + 1,
        "summary": {
            "counts": counts,
            "positive_ratio": round(counts.get("positive", 0) / max(1, len(items)), 4),
            "negative_ratio": round(counts.get("negative", 0) / max(1, len(items)), 4),
            "agreement": round(agreement, 4),
            "model": items[0]["model"] if items else "",
        },
        "clusters": cluster_summary,
        "total_comments": int(existing) + len(items),
    })


# ------------------------------ UCB 老虎机 ------------------------------

def _tactic_map() -> dict[int, dict]:
    """返回手臂下标到策略定义的映射。"""
    # ↓ 直接由 TACTICS 构建。
    return {int(item.get("arm", index)): item for index, item in enumerate(TACTICS)}


def _prior_rows() -> list[dict]:
    """返回离线先验：每个手臂的均值与伪计数；模型缺失时用 tactics.json 的值。"""
    # ↓ 模型中的先验。
    prior = (MODEL.get("bandit") or {}).get("prior") or []
    # ↓ 有则直接用。
    if prior:
        # ↓ 返回。
        return prior
    # ↓ 否则从策略文件构造。
    return [{
        "arm": int(item.get("arm", index)),
        "key": item.get("key", ""),
        "mean": float(item.get("prior_mean", 0.6)),
        "count": int(item.get("prior_count", 2)),
    } for index, item in enumerate(TACTICS)]


def _load_bandit(session_id: int) -> rl.BanditUCB:
    """从数据库恢复某个会话的 UCB 状态；没有记录时用先验初始化。"""
    # ↓ 创建空老虎机。
    bandit = rl.BanditUCB(len(TACTICS))
    # ↓ 读取数据库行。
    rows = {int(row["arm"]): row for row in db.query("SELECT * FROM seller_bandit WHERE session_id = ?", (session_id,))}
    # ↓ 有记录则恢复。
    if rows:
        # ↓ 逐臂填值。
        for arm in range(len(TACTICS)):
            # ↓ 该臂的行。
            row = rows.get(arm)
            # ↓ 没有记录时补 0，防止状态不完整导致除零。
            bandit.counts[arm] = int(row["count"]) if row else 0
            # ↓ 累计收益。
            bandit.values[arm] = float(row["total_reward"]) if row else 0.0
        # ↓ 总次数。
        bandit.total = sum(bandit.counts)
        # ↓ 返回。
        return bandit
    # ↓ 无记录：按先验初始化，形成“合理的冷启动”。
    for item in _prior_rows():
        # ↓ 手臂。
        arm = int(item.get("arm", 0))
        # ↓ 越界保护。
        if arm < 0 or arm >= bandit.n_arms:
            # ↓ 跳过。
            continue
        # ↓ 伪计数。
        prior_count = max(1, int(item.get("count", 2)))
        # ↓ 计数。
        bandit.counts[arm] = prior_count
        # ↓ 累计收益。
        bandit.values[arm] = float(item.get("mean", 0.6)) * prior_count
        # ↓ 总次数。
        bandit.total += prior_count
    # ↓ 返回。
    return bandit


def _bandit_stats(bandit: rl.BanditUCB, chosen: int | None = None) -> list[dict]:
    """把老虎机状态转成前端需要的统计：均值、探索奖励、UCB 分数与份额。"""
    # ↓ 策略映射。
    mapping = _tactic_map()
    # ↓ 结果。
    stats = []
    # ↓ 总拉动次数。
    total = max(1, bandit.total)
    # ↓ 逐臂。
    for arm in range(bandit.n_arms):
        # ↓ 计数。
        count = bandit.counts[arm]
        # ↓ 均值。
        mean = bandit.values[arm] / count if count else 0.0
        # ↓ 探索奖励：sqrt(2 ln N / n)；n=0 时给无穷大（先探索）。
        bonus = math.sqrt(2.0 * math.log(total + 1.0) / count) if count else float("inf")
        # ↓ UCB 分数。
        ucb = mean + bonus if count else float("inf")
        # ↓ 策略定义。
        meta = mapping.get(arm, {})
        # ↓ 追加。
        stats.append({
            "arm": arm,
            "key": meta.get("key", ""),
            "label": {"en": meta.get("label_en", ""), "zh": meta.get("label_zh", "")},
            "principle": {"en": meta.get("principle_en", ""), "zh": meta.get("principle_zh", "")},
            "cue": {"en": meta.get("cue_en", ""), "zh": meta.get("cue_zh", "")},
            "count": int(count),
            "mean": round(float(mean), 4),
            "bonus": round(float(bonus), 4) if math.isfinite(bonus) else None,
            "ucb": round(float(ucb), 4) if math.isfinite(ucb) else None,
            "share": round(count / total, 4),
            "chosen": chosen == arm,
        })
    # ↓ 返回。
    return stats


@bp.get("/sessions/<int:session_id>/bandit")
@login_required
def bandit_state(session_id: int):
    """返回当前会话的 UCB 手臂统计（未选择过时显示先验状态）。"""
    # ↓ 校验归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 恢复老虎机。
    bandit = _load_bandit(session_id)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "arms": _bandit_stats(bandit),
        "total": int(bandit.total),
        "formula": "UCB_i = mean_i + sqrt(2 ln N / n_i)",
    })


@bp.post("/sessions/<int:session_id>/tactic")
@login_required
def choose_tactic(session_id: int):
    """用 UCB 选择下一个互动策略，模拟一次观众反馈并更新状态。"""
    # ↓ 校验归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 恢复老虎机。
    bandit = _load_bandit(session_id)
    # ↓ UCB 选臂。
    arm = int(bandit.select())
    # ↓ 策略定义。
    meta = _tactic_map().get(arm, {})
    # ↓ 全部评论的情绪分布：让奖励对当前房间的整体温度有反应。
    recent = db.query(
        "SELECT label, COUNT(*) AS c FROM seller_comments WHERE session_id = ? GROUP BY label",
        (session_id,),
    )
    # ↓ 转字典。
    label_counts = {row["label"]: int(row["c"]) for row in recent}
    # ↓ 评论总数。
    comment_total = sum(label_counts.values())
    # ↓ 正向比例。
    pos_ratio = label_counts.get("positive", 0) / comment_total if comment_total else 0.35
    # ↓ 负向比例。
    neg_ratio = label_counts.get("negative", 0) / comment_total if comment_total else 0.2
    # ↓ 时间种子：同一秒内多次选择也尽量不同。
    rng = random.Random((int(time.time() * 1000) // 10) ^ (session_id * 131) ^ arm)
    # ↓ 离线真实均值。
    base = float(meta.get("prior_mean", 0.6))
    # ↓ 情绪修正：正面多则奖励高，负面多则奖励低。
    mood = 0.25 * (pos_ratio - 0.35) - 0.20 * neg_ratio
    # ↓ 观测奖励 = 均值 + 情绪 + 噪声，裁剪到 [0.02, 0.99]。
    reward = round(_clamp(base + mood + rng.gauss(0.0, 0.06), 0.02, 0.99), 4)
    # ↓ 更新老虎机。
    bandit.update(arm, reward)
    # ↓ 当前时间。
    now = _now()
    # ↓ 写回所有手臂：保证计数与累计收益一致。
    for index in range(bandit.n_arms):
        # ↓ 记录。
        db.execute(
            "INSERT OR REPLACE INTO seller_bandit(session_id, arm, count, total_reward, updated_at) VALUES(?,?,?,?,?)",
            (session_id, index, int(bandit.counts[index]), float(bandit.values[index]), now),
        )
    # ↓ 更新会话活跃时间。
    db.execute("UPDATE seller_sessions SET last_active = ? WHERE id = ?", (now, session_id))
    # ↓ 写事件。
    db.execute(
        "INSERT INTO seller_events(session_id, kind, detail, created_at) VALUES(?,?,?,?)",
        (session_id, "tactic", _json_dump(
            {"arm": arm, "key": meta.get("key", ""), "reward": reward, "pos_ratio": round(pos_ratio, 4),
             "neg_ratio": round(neg_ratio, 4)}), now),
    )
    # ↓ 审计。
    db.write_audit("seller.tactic", f"session={session_id} arm={arm} key={meta.get('key', '')} reward={reward}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "chosen": {
            "arm": arm,
            "key": meta.get("key", ""),
            "label": {"en": meta.get("label_en", ""), "zh": meta.get("label_zh", "")},
            "principle": {"en": meta.get("principle_en", ""), "zh": meta.get("principle_zh", "")},
            "cue": {"en": meta.get("cue_en", ""), "zh": meta.get("cue_zh", "")},
            "reward": reward,
        },
        "context": {
            "positive_ratio": round(pos_ratio, 4),
            "negative_ratio": round(neg_ratio, 4),
            "comments": comment_total,
            "mood_modifier": round(mood, 4),
            "base_mean": round(base, 4),
        },
        "arms": _bandit_stats(bandit, chosen=arm),
        "total": int(bandit.total),
    })


# ------------------------------ 历史与统计 ------------------------------

def _session_item(row: dict) -> dict:
    """把会话行转为历史列表需要的一条记录。"""
    # ↓ 产品快照。
    product = _json_load(row.get("product_json"), {}) or {}
    # ↓ 返回。
    return {
        "id": row["id"],
        "product_code": row.get("product_code", ""),
        "product_name": {"en": product.get("name_en", ""), "zh": product.get("name_zh", "")},
        "title": {"en": row.get("title_en", ""), "zh": row.get("title_zh", "")},
        "mode": row.get("mode", "single"),
        "script_count": int(row.get("script_count", 0) or 0),
        "comment_count": int(row.get("comment_count", 0) or 0),
        "best_score": int(row.get("best_score", 0) or 0),
        "created_at": row.get("created_at", ""),
        "last_active": row.get("last_active", ""),
    }


@bp.get("/history")
@login_required
def history():
    """返回当前用户的会话列表；管理员加 all=1 可看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 公共查询片段：脚本数与评论数用相关子查询，避免多表 JOIN 造成重复计数。
    base_sql = (
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM seller_scripts sc WHERE sc.session_id = s.id) AS script_count, "
        "(SELECT COUNT(*) FROM seller_comments cm WHERE cm.session_id = s.id) AS comment_count, "
        "(SELECT MAX(persuasion_score) FROM seller_scripts sc WHERE sc.session_id = s.id) AS best_score "
        "FROM seller_sessions s "
    )
    # ↓ 管理员分支。
    if show_all:
        # ↓ 全部会话。
        rows = db.query(base_sql + "ORDER BY s.id DESC LIMIT 200")
    else:
        # ↓ 本人会话。
        rows = db.query(base_sql + "WHERE s.user_id = ? ORDER BY s.id DESC LIMIT 200", (g.user["id"],))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_session_item(row) for row in rows]})


@bp.get("/history/<int:session_id>")
@login_required
def history_detail(session_id: int):
    """返回会话详情：产品快照、脚本、评论、老虎机状态与事件。"""
    # ↓ 校验归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 脚本行。
    script_rows = db.query("SELECT * FROM seller_scripts WHERE session_id = ? ORDER BY id", (session_id,))
    # ↓ 解析脚本 JSON。
    scripts = []
    # ↓ 逐条。
    for row in script_rows:
        # ↓ 解析。
        payload = _json_load(row["script_json"], {})
        # ↓ 追加。
        scripts.append({
            "id": row["id"],
            "variant": row["variant"],
            "angle": row["angle"],
            "persuasion_score": row["persuasion_score"],
            "word_count": row["word_count"],
            "created_at": row["created_at"],
            "script": payload,
        })
    # ↓ 评论（最近 60 条）。
    comments = db.query(
        "SELECT id, text, true_label, label, confidence, cluster, created_at FROM seller_comments WHERE session_id = ? ORDER BY id DESC LIMIT 60",
        (session_id,),
    )
    # ↓ 反转成正序，阅读更自然。
    comments = list(reversed(comments))
    # ↓ 评论总数（可能超过返回的 60 条，单独统计保证历史列表数字准确）。
    comment_total = db.query("SELECT COUNT(*) AS c FROM seller_comments WHERE session_id = ?", (session_id,), one=True)[
        "c"]
    # ↓ 老虎机状态。
    bandit = _load_bandit(session_id)
    # ↓ 事件。
    events = db.query(
        "SELECT kind, detail, created_at FROM seller_events WHERE session_id = ? ORDER BY id DESC LIMIT 30",
        (session_id,))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session": _session_item({**session, "script_count": len(scripts), "comment_count": int(comment_total)}),
        "product": _json_load(session.get("product_json"), {}),
        "scripts": scripts,
        "comments": comments,
        "bandit": {"arms": _bandit_stats(bandit), "total": int(bandit.total)},
        "events": events,
    })


@bp.delete("/history/<int:session_id>")
@login_required
def delete_session(session_id: int):
    """删除会话及其脚本、评论、老虎机状态与事件。"""
    # ↓ 校验归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 逐个表删除；虽然外键有级联，但显式删除更直观且不依赖 PRAGMA。
    for table in ("seller_scripts", "seller_comments", "seller_bandit", "seller_events"):
        # ↓ 删除该会话的对应行。
        db.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
    # ↓ 删除会话。
    db.execute("DELETE FROM seller_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("seller.delete", f"session={session_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/history/<int:session_id>/export")
@login_required
def export_session(session_id: int):
    """导出会话中的某个脚本为 Markdown 文件。"""
    # ↓ 校验归属。
    session = _owned_session(session_id)
    # ↓ 不存在。
    if not session:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 目标变体：默认 A。
    variant = str(request.args.get("variant", "A")).upper()
    # ↓ 查询脚本。
    row = db.query(
        "SELECT * FROM seller_scripts WHERE session_id = ? AND variant = ? ORDER BY id LIMIT 1",
        (session_id, variant),
        one=True,
    )
    # ↓ 指定变体不存在时退回第一条。
    if not row:
        # ↓ 再查一次。
        row = db.query("SELECT * FROM seller_scripts WHERE session_id = ? ORDER BY id LIMIT 1", (session_id,), one=True)
    # ↓ 仍然没有。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "no_script", "message": "This session has no script."}), 404
    # ↓ 解析脚本。
    script = _json_load(row["script_json"], {})
    # ↓ 生成 Markdown。
    text = _markdown(script, session)
    # ↓ 文件名只用 ASCII，避免 Content-Disposition 头编码问题。
    filename = f"liveseller_session_{session_id}_{row['variant']}.md"
    # ↓ 返回文件响应。
    return Response(
        text,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的使用统计与模型指标，用于 Insights 区块与首页卡片。"""
    # ↓ 会话总数。
    sessions = db.query("SELECT COUNT(*) AS c FROM seller_sessions WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 脚本总数。
    scripts = db.query("SELECT COUNT(*) AS c FROM seller_scripts WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 评论总数。
    comments = db.query(
        "SELECT COUNT(*) AS c FROM seller_comments cm JOIN seller_sessions s ON s.id = cm.session_id WHERE s.user_id = ?",
        (g.user["id"],),
        one=True,
    )["c"]
    # ↓ 平均说服力分。
    avg_score = db.query(
        "SELECT AVG(persuasion_score) AS v FROM seller_scripts WHERE user_id = ?",
        (g.user["id"],),
        one=True,
    )["v"] or 0
    # ↓ 情感分布（预测标签）。
    sentiment_rows = db.query(
        "SELECT cm.label, COUNT(*) AS c FROM seller_comments cm JOIN seller_sessions s ON s.id = cm.session_id WHERE s.user_id = ? GROUP BY cm.label",
        (g.user["id"],),
    )
    # ↓ 策略累计拉动次数：跨会话汇总，展示 UCB 长期偏好。
    tactic_rows = db.query(
        "SELECT b.arm, SUM(b.count) AS pulls, SUM(b.total_reward) AS reward FROM seller_bandit b JOIN seller_sessions s ON s.id = b.session_id WHERE s.user_id = ? GROUP BY b.arm ORDER BY b.arm",
        (g.user["id"],),
    )
    # ↓ 策略映射。
    mapping = _tactic_map()
    # ↓ 组装策略统计。
    tactics = []
    # ↓ 逐行。
    for row in tactic_rows:
        # ↓ 定义。
        meta = mapping.get(int(row["arm"]), {})
        # ↓ 拉动次数。
        pulls = int(row["pulls"] or 0)
        # ↓ 平均收益。
        avg = float(row["reward"] or 0) / pulls if pulls else 0.0
        # ↓ 追加。
        tactics.append({
            "arm": int(row["arm"]),
            "key": meta.get("key", ""),
            "label": {"en": meta.get("label_en", ""), "zh": meta.get("label_zh", "")},
            "pulls": pulls,
            "average": round(avg, 4),
        })
    # ↓ 最近会话。
    recent = db.query(
        "SELECT * FROM seller_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 5",
        (g.user["id"],),
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "sessions": int(sessions),
            "scripts": int(scripts),
            "comments": int(comments),
            "average_score": round(float(avg_score), 2),
        },
        "sentiment": {row["label"]: int(row["c"]) for row in sentiment_rows},
        "tactics": tactics,
        "recent": [_session_item({**row, "script_count": 0, "comment_count": 0, "best_score": 0}) for row in recent],
        "model": {
            "active": ACTIVE_MODEL,
            "accuracy": round(float((MODEL.get("svm", {}).get("metrics", {}) or {}).get("accuracy", 0)),
                              4) if ACTIVE_MODEL == "svm" else round(
                float((MODEL.get("nb", {}).get("metrics", {}) or {}).get("accuracy", 0)), 4),
            "vocab": len(FEATURIZER.vocab) if FEATURIZER else 0,
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片、指标、公式、策略先验与方法论文档，供 Method 页展示。"""
    # ↓ SVM 指标。
    svm_metrics = (MODEL.get("svm") or {}).get("metrics") or {}
    # ↓ NB 指标。
    nb_metrics = (MODEL.get("nb") or {}).get("metrics") or {}
    # ↓ 样本信息。
    samples = MODEL.get("samples") or {}
    # ↓ 策略先验。
    prior = (MODEL.get("bandit") or {}).get("prior") or []
    # ↓ 收益模拟表。
    payoff = (MODEL.get("bandit") or {}).get("payoff") or []
    # ↓ 策略定义（附先验均值）。
    tactic_defs = []
    # ↓ 逐条。
    for item in TACTICS:
        # ↓ 下标。
        arm = int(item.get("arm", 0))
        # ↓ 对应先验。
        prior_row = next((row for row in prior if int(row.get("arm", -1)) == arm), {})
        # ↓ 追加。
        tactic_defs.append({
            "arm": arm,
            "key": item.get("key", ""),
            "label": {"en": item.get("label_en", ""), "zh": item.get("label_zh", "")},
            "principle": {"en": item.get("principle_en", ""), "zh": item.get("principle_zh", "")},
            "cue": {"en": item.get("cue_en", ""), "zh": item.get("cue_zh", "")},
            "best_for": {"en": item.get("best_for_en", ""), "zh": item.get("best_for_zh", "")},
            "prior_mean": round(float(prior_row.get("mean", item.get("prior_mean", 0))), 4),
            "prior_count": int(prior_row.get("count", item.get("prior_count", 2))),
        })
    # ↓ 公式列表：前端以代码块展示。
    formulas = [
        {"name": "Linear SVM (one-vs-rest, hinge loss)",
         "formula": "min_w 0.5·||w||² + C·Σ max(0, 1 − y_i·(w·x_i + b))",
         "note_en": "Trained with stochastic sub-gradient descent on TF-IDF vectors.",
         "note_zh": "在 TF-IDF 向量上用随机次梯度下降训练。"},
        {"name": "Multinomial Naive Bayes",
         "formula": "P(c|x) ∝ P(c)·Π_t P(t|c)^{n_t},  P(t|c) = (count_tc + α)/(count_c + α|V|)",
         "note_en": "Laplace smoothing α=1 prevents zero probabilities for unseen words.",
         "note_zh": "拉普拉斯平滑 α=1，避免生词导致概率为零。"},
        {"name": "K-Means objective",
         "formula": "argmin_S Σ_k Σ_{x∈S_k} ||x − μ_k||²",
         "note_en": "Fitted at request time on the current comment batch; labelled by centroid terms.",
         "note_zh": "每次请求对当前评论批次重新拟合，用簇中心高权重词命名。"},
        {"name": "UCB1 bandit",
         "formula": "UCB_i = mean_i + sqrt(2·ln N / n_i)",
         "note_en": "Reward = offline mean + room sentiment modifier + noise, clipped to [0,1].",
         "note_zh": "奖励 = 离线均值 + 房间情绪修正 + 噪声，裁剪到 [0,1]。"},
        {"name": "TF-IDF retrieval",
         "formula": "idf(t) = ln((1+N)/(1+df_t)) + 1; fused = 0.45·cos + 0.55·BM25",
         "note_en": "Each script section retrieves one or two methodology passages as evidence.",
         "note_zh": "每个脚本段落检索一到两条方法论片段作为依据。"},
        {"name": "Character 3-gram fluency check",
         "formula": "PPL = exp( −(1/N)·Σ ln P(c_i | c_{i−2}, c_{i−1}) )",
         "note_en": "A 3-gram model trained on the corpus scores every section; low perplexity means the wording stays in the domain register.",
         "note_zh": "用领域语料训练的 3-gram 模型给每个段落打分；困惑度越低，措辞越贴近本领域语域。"},
    ]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": "Linear SVM + Multinomial NB sentiment classifier, K-Means comment clustering, UCB1 tactic bandit",
        "active_model": ACTIVE_MODEL,
        "accuracy": round(float((svm_metrics or {}).get("accuracy", 0)), 4) if ACTIVE_MODEL == "svm" else round(
            float((nb_metrics or {}).get("accuracy", 0)), 4),
        "labels": MODEL.get("labels") or ["positive", "neutral", "negative"],
        "trained_at": MODEL.get("trained_at", ""),
        "samples": samples,
        "vocab": len(FEATURIZER.vocab) if FEATURIZER else 0,
        "svm": {
            "accuracy": round(float((svm_metrics or {}).get("accuracy", 0)), 4),
            "report": (svm_metrics or {}).get("report", {}),
            "confusion": (svm_metrics or {}).get("confusion", []),
            "epochs": (MODEL.get("svm") or {}).get("epochs", 0),
            "C": (MODEL.get("svm") or {}).get("C", 0),
        },
        "nb": {
            "accuracy": round(float((nb_metrics or {}).get("accuracy", 0)), 4),
            "report": (nb_metrics or {}).get("report", {}),
            "confusion": (nb_metrics or {}).get("confusion", []),
            "alpha": (MODEL.get("nb", {}).get("model") or {}).get("alpha", 1.0),
        },
        "cluster_reference": MODEL.get("cluster_reference") or {},
        "bandit": {"prior": prior, "payoff": payoff, "simulations": (MODEL.get("bandit") or {}).get("simulations", 0)},
        "tactics": tactic_defs,
        "formulas": formulas,
        "documents": [{
            "id": doc.get("id", ""),
            "topic": doc.get("topic", ""),
            "title_en": doc.get("title_en", ""),
            "title_zh": doc.get("title_zh", ""),
            "text_en": doc.get("text_en", ""),
            "text_zh": doc.get("text_zh", ""),
        } for doc in CORPUS_DOCS],
        "limitations_en": [
            "Sentiment labels come from a synthetic, template-augmented corpus, not from a real platform export.",
            "Simulated comments and rewards are for demonstration; they are not marketplace conversions.",
            "The persuasion score is an interpretable heuristic, not a causal estimate of sales.",
        ],
        "limitations_zh": [
            "情感标签来自模板增强的合成语料，不是真实平台导出数据。",
            "模拟评论与收益仅用于演示，不代表真实成交。",
            "说服力评分是可解释的启发式指标，不是销量的因果估计。",
        ],
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的会话、产品分布与策略使用情况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 总会话。
    total_sessions = db.query("SELECT COUNT(*) AS c FROM seller_sessions", one=True)["c"]
    # ↓ 总脚本。
    total_scripts = db.query("SELECT COUNT(*) AS c FROM seller_scripts", one=True)["c"]
    # ↓ 总评论。
    total_comments = db.query("SELECT COUNT(*) AS c FROM seller_comments", one=True)["c"]
    # ↓ 活跃用户数。
    active_users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM seller_sessions", one=True)["c"]
    # ↓ 按产品分组。
    product_rows = db.query(
        "SELECT product_code, COUNT(*) AS c FROM seller_sessions GROUP BY product_code ORDER BY c DESC",
    )
    # ↓ 按模式分组。
    mode_rows = db.query("SELECT mode, COUNT(*) AS c FROM seller_sessions GROUP BY mode")
    # ↓ 策略使用。
    tactic_rows = db.query(
        "SELECT arm, SUM(count) AS pulls, SUM(total_reward) AS reward FROM seller_bandit GROUP BY arm ORDER BY arm",
    )
    # ↓ 策略映射。
    mapping = _tactic_map()
    # ↓ 组装策略统计。
    tactics = []
    # ↓ 逐行。
    for row in tactic_rows:
        # ↓ 定义。
        meta = mapping.get(int(row["arm"]), {})
        # ↓ 拉动次数。
        pulls = int(row["pulls"] or 0)
        # ↓ 平均收益。
        avg = float(row["reward"] or 0) / pulls if pulls else 0.0
        # ↓ 追加。
        tactics.append({
            "arm": int(row["arm"]),
            "key": meta.get("key", ""),
            "label": {"en": meta.get("label_en", ""), "zh": meta.get("label_zh", "")},
            "pulls": pulls,
            "average": round(avg, 4),
        })
    # ↓ 产品名称映射。
    name_map = {item.get("code"): {"en": item.get("name_en"), "zh": item.get("name_zh")} for item in PRODUCTS}
    # ↓ 最近会话。
    recent = db.query(
        "SELECT s.id, s.product_code, s.mode, s.created_at, s.last_active, u.username, "
        "(SELECT COUNT(*) FROM seller_comments cm WHERE cm.session_id = s.id) AS comment_count "
        "FROM seller_sessions s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 20",
    )
    # ↓ 补齐产品名。
    for row in recent:
        # ↓ 写入展示名。
        row["product_name"] = name_map.get(row.get("product_code"),
                                           {"en": row.get("product_code"), "zh": row.get("product_code")})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "sessions": int(total_sessions),
            "scripts": int(total_scripts),
            "comments": int(total_comments),
            "users": int(active_users),
        },
        "products": [{
            "code": row["product_code"],
            "name": name_map.get(row["product_code"], {"en": row["product_code"], "zh": row["product_code"]}),
            "sessions": int(row["c"]),
        } for row in product_rows],
        "modes": {row["mode"]: int(row["c"]) for row in mode_rows},
        "tactics": tactics,
        "recent": recent,
        "model": {
            "active": ACTIVE_MODEL,
            "accuracy": round(float(((MODEL.get("svm") or {}).get("metrics") or {}).get("accuracy", 0)), 4),
            "samples": (MODEL.get("samples") or {}).get("total", 0),
        },
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载到 Flask 应用。
    app.register_blueprint(bp)
