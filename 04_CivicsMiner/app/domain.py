# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中文字符串，必须使用 UTF-8。
"""
domain.py —— 课堂思政内容挖掘工具（CivicsMiner）的业务后端。

核心流程：
1. 文档导入：接收粘贴或上传的计算机发展史文本，做长度与空白清洗；
2. 实体抽取：用 data_seed/gazetteer.json 词表 + 最长匹配识别人物、事件、机构；
3. 主题关联：规则引擎（实体主题票 + 主题关键词命中）与训练好的 TF-IDF 主题质心模型加权融合，
   得到“科技报国 / 自主创新 / 艰苦奋斗 / 协同攻关 / 求真务实”等思政主题的置信度；
4. 摘要与关键词：TextRank 抽取式摘要、TF-IDF 关键词排序、词典情感分析；
5. 时间线：从人物里程碑与事件年份规则生成可排序的时间线；
6. 教学案例：把人物、事件、主题、讨论题组织成可直接授课的双语叙事，并支持导出；
7. 数据管理：文档 / 分析 / 案例三张表，所有读写都做归属校验并写审计日志。

所有接口位于 /api/domain/civics 下，除特别说明外都需要登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 解析种子数据、模型文件与数据库里的 JSON 字段。
import os  # ↑ 拼接资源路径。
import re  # ↑ 清洗文本、构造导出文件名。
from collections import Counter  # ↑ 统计词频与实体类型数量。

import numpy as np  # ↑ 向量点积、模长与余弦相似度。

from flask import Blueprint, Response, g, jsonify, request  # ↑ Flask 路由、响应与请求。

from . import config, db, llm  # ↑ 路径配置、SQLite 数据层、离线语言模型门面。
from .auth import login_required  # ↑ 所有业务接口要求登录。
from .core import nlp  # ↑ 分词、TF-IDF、TextRank、情感分析、词表 NER。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("civics_miner", __name__, url_prefix="/api/domain/civics")


# ------------------------------ 资源加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ 以 UTF-8 打开文件，确保中文种子数据不乱码。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认值，由调用方决定降级策略。
        return default


# ↓ 示例历史文档（5 篇，满足“至少两篇中文历史文档”的要求）。
DOCUMENTS = _load_json(os.path.join(config.SEED_DIR, "documents.json"), {"documents": []}).get("documents", [])
# ↓ 词表：人物、事件、机构及其别名、简介、里程碑。
GAZETTEER = _load_json(os.path.join(config.SEED_DIR, "gazetteer.json"), {"entities": []}).get("entities", [])
# ↓ 思政主题定义。
THEMES = _load_json(os.path.join(config.SEED_DIR, "themes.json"), {"themes": []}).get("themes", [])
# ↓ 教学语料：既用于离线检索引擎，也作为训练时的语料来源。
CORPUS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), [])
# ↓ 训练好的 TF-IDF 模型（由 ml/train_civics.py 生成）。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "civics_model.json"), {})
# ↓ 词表：词 -> 下标。
VOCAB = MODEL.get("vocab", {}) or {}
# ↓ 下标 -> 词的反查表，关键词抽取时使用。
INV_VOCAB = {int(idx): token for token, idx in VOCAB.items()}
# ↓ IDF 数组；模型缺失时为空数组，代码会自动降级为纯规则。
IDF = np.asarray(MODEL.get("idf", []) or [], dtype=np.float64)
# ↓ 模型评估指标，展示在界面“模型卡片”中。
MODEL_METRICS = MODEL.get("metrics", {}) or {}


def _dense_centroid(sparse, size: int) -> np.ndarray:
    """把模型里的稀疏主题质心 [[下标, 权重], ...] 还原成稠密 NumPy 向量。"""
    # ↓ 初始化全零向量。
    vector = np.zeros(max(1, size), dtype=np.float64)
    # ↓ 逐个非零分量填回去。
    for item in sparse or []:
        # ↓ 防御：条目必须是长度为 2 的列表。
        if isinstance(item, (list, tuple)) and len(item) == 2:
            # ↓ 下标。
            idx = int(item[0])
            # ↓ 越界保护，避免坏模型导致崩溃。
            if 0 <= idx < vector.size:
                # ↓ 写入权重。
                vector[idx] = float(item[1])
    # ↓ 返回。
    return vector


# ↓ 主题质心：主题 id -> 稠密向量。
CENTROIDS = {
    tid: _dense_centroid(sparse, len(IDF))
    for tid, sparse in (MODEL.get("theme_centroids", {}) or {}).items()
}
# ↓ 主题字典：id -> 主题定义，便于 O(1) 取名称与颜色。
THEME_BY_ID = {theme.get("id"): theme for theme in THEMES}

# ↓ 实体元数据：规范名 -> 词条。
META = {entity.get("name"): entity for entity in GAZETTEER}
# ↓ 匹配表：规范名或别名 -> 规范名。
MATCH = {}
# ↓ 类型表：规范名或别名 -> 实体类型（供 nlp.extract_entities 使用）。
TYPE_MAP = {}
# ↓ 遍历词条。
for entity in GAZETTEER:
    # ↓ 规范名。
    canonical = entity.get("name")
    # ↓ 防御：没有名字的条目跳过。
    if not canonical:
        # ↓ 继续下一项。
        continue
    # ↓ 规范名映射到自己。
    MATCH[canonical] = canonical
    # ↓ 规范名类型。
    TYPE_MAP[canonical] = entity.get("type", "other")
    # ↓ 别名映射到同一个规范名。
    for alias in entity.get("aliases", []):
        # ↓ 防御空别名。
        if alias:
            # ↓ 别名 -> 规范名。
            MATCH[alias] = canonical
            # ↓ 别名类型与规范名一致。
            TYPE_MAP[alias] = entity.get("type", "other")

# ↓ 实体类型的中英文与排序权重：人物优先、事件其次、机构最后。
TYPE_LABELS = {
    "person": {"en": "People", "zh": "人物", "order": 0},
    "event": {"en": "Events", "zh": "事件", "order": 1},
    "org": {"en": "Organizations", "zh": "机构", "order": 2},
    "other": {"en": "Other", "zh": "其他", "order": 3},
}

# ↓ 离线语言模型：加载 corpus.json，用于案例生成时的证据检索与语气参考。
BRAIN = llm.get_engine("civics_miner", ["corpus.json"])


# ------------------------------ 基础工具 ------------------------------

def _vectorize(text: str):
    """把文本转成与训练时完全一致的 TF-IDF 向量；模型缺失时返回 None。"""
    # ↓ 没有词表或 IDF 就无法向量化。
    if not VOCAB or IDF.size == 0:
        # ↓ 返回 None，调用方走规则降级。
        return None
    # ↓ 分词（与训练脚本使用同一个 nlp.tokenize）。
    tokens = nlp.tokenize(text or "")
    # ↓ 空文本。
    if not tokens:
        # ↓ 返回 None。
        return None
    # ↓ 词频统计。
    counts = Counter(tokens)
    # ↓ 初始化向量。
    vector = np.zeros(IDF.size, dtype=np.float64)
    # ↓ 文档长度：用于计算 TF。
    length = len(tokens)
    # ↓ 逐词填充。
    for token, count in counts.items():
        # ↓ 查词表下标。
        idx = VOCAB.get(token)
        # ↓ 词表外跳过。
        if idx is None:
            # ↓ 继续。
            continue
        # ↓ TF * IDF。
        vector[int(idx)] = (count / length) * float(IDF[int(idx)])
    # ↓ L2 模长。
    norm = float(np.linalg.norm(vector))
    # ↓ 非零才归一化。
    if norm > 1e-12:
        # ↓ 归一化后余弦相似度等价于点积。
        vector = vector / norm
    # ↓ 返回。
    return vector


def _model_theme_scores(text: str) -> dict:
    """用训练好的主题质心计算文档与每个主题的余弦相似度，并归一化到 0-1。"""
    # ↓ 文档向量。
    vector = _vectorize(text)
    # ↓ 模型不可用。
    if vector is None:
        # ↓ 返回空字典，调用方只使用规则。
        return {}
    # ↓ 逐个主题计算点积（两向量都已归一化）。
    scores = {tid: max(0.0, float(vector @ centroid)) for tid, centroid in CENTROIDS.items()}
    # ↓ 最大得分。
    top = max(scores.values()) if scores else 0.0
    # ↓ 除以最大值做相对归一化，便于与规则分加权。
    if top > 1e-9:
        # ↓ 归一化。
        scores = {tid: value / top for tid, value in scores.items()}
    # ↓ 返回。
    return scores


def _sentences(text: str) -> list:
    """切句并去掉空串，供证据定位与摘要使用。"""
    # ↓ 复用平台分词工具中的句子切分。
    return [item for item in nlp.split_sentences(text or "") if item.strip()]


def _clip(text: str, limit: int = 240) -> str:
    """把证据句裁剪到固定长度，避免前端展示过长。"""
    # ↓ 去掉首尾空白。
    value = (text or "").strip()
    # ↓ 超过限制时截断并加省略号。
    if len(value) > limit:
        # ↓ 截断。
        value = value[:limit] + "…"
    # ↓ 返回。
    return value


# ------------------------------ 实体抽取 ------------------------------

def _extract_entities(text: str):
    """基于词表 + 最长匹配抽取实体，并汇总出现次数、证据句与主题标签。"""
    # ↓ 空文本直接返回。
    if not (text or "").strip():
        # ↓ 空结果。
        return [], {}
    # ↓ 预切句子，供证据定位。
    sentences = _sentences(text)
    # ↓ 调用平台 NER：传入“名称/别名 -> 类型”的字典。
    found = nlp.extract_entities(text, TYPE_MAP)
    # ↓ 聚合结果：规范名 -> 记录。
    records = {}
    # ↓ 遍历原始命中。
    for item in found:
        # ↓ 原始文本。
        raw = item.get("text", "")
        # ↓ 映射到规范名。
        canonical = MATCH.get(raw, raw)
        # ↓ 取出词条元数据。
        entry = META.get(canonical, {})
        # ↓ 第一次出现则创建记录。
        if canonical not in records:
            # ↓ 记录结构：前端需要的字段全部在这里准备。
            records[canonical] = {
                "name": canonical,
                "type": entry.get("type", item.get("type", "other")),
                "count": 0,
                "aliases": [],
                "positions": [],
                "themes": list(entry.get("themes", [])),
                "role_en": entry.get("role_en", ""),
                "role_zh": entry.get("role_zh", ""),
                "summary_en": entry.get("summary_en", ""),
                "summary_zh": entry.get("summary_zh", ""),
                "years": entry.get("years", []),
                "evidence": "",
            }
        # ↓ 计数加一。
        records[canonical]["count"] += 1
        # ↓ 记录位置。
        records[canonical]["positions"].append(int(item.get("start", 0)))
        # ↓ 别名与规范名不同则记录，便于前端提示“文中又称……”。
        if raw != canonical and raw not in records[canonical]["aliases"]:
            # ↓ 追加别名。
            records[canonical]["aliases"].append(raw)
    # ↓ 为每个实体寻找第一句证据。
    for canonical, record in records.items():
        # ↓ 候选写法：规范名 + 所有别名。
        variants = [canonical] + record["aliases"]
        # ↓ 逐句查找。
        for sentence in sentences:
            # ↓ 任意写法出现即作为证据。
            if any(variant in sentence for variant in variants):
                # ↓ 保存裁剪后的证据句。
                record["evidence"] = _clip(sentence)
                # ↓ 找到即停止。
                break
    # ↓ 排序：出现次数降序，其次类型顺序，最后名称。
    items = sorted(
        records.values(),
        key=lambda row: (-row["count"], TYPE_LABELS.get(row["type"], TYPE_LABELS["other"])["order"], row["name"]),
    )
    # ↓ 统计每类实体数量。
    counts = Counter(row["type"] for row in items)
    # ↓ 返回实体列表与类型计数。
    return items, dict(counts)


# ------------------------------ 主题关联 ------------------------------

def _theme_evidence(theme: dict, entities: list, sentences: list) -> list:
    """为主题收集证据句：优先包含关联实体的句子，其次包含主题关键词的句子。"""
    # ↓ 关联实体名称集合。
    names = set()
    # ↓ 遍历实体。
    for entity in entities:
        # ↓ 该实体是否标注了当前主题。
        if theme.get("id") in entity.get("themes", []):
            # ↓ 加入名称。
            names.add(entity.get("name"))
    # ↓ 主题关键词。
    keywords = list(theme.get("keywords", []))
    # ↓ 结果。
    evidence = []
    # ↓ 先找实体句。
    for sentence in sentences:
        # ↓ 命中任一实体名。
        if any(name and name in sentence for name in names):
            # ↓ 裁剪后加入。
            evidence.append(_clip(sentence))
        # ↓ 最多三句。
        if len(evidence) >= 3:
            # ↓ 停止。
            break
    # ↓ 如果不够，再补关键词句。
    if len(evidence) < 3:
        # ↓ 遍历句子。
        for sentence in sentences:
            # ↓ 已收录则跳过。
            if _clip(sentence) in evidence:
                # ↓ 继续。
                continue
            # ↓ 命中关键词。
            if any(keyword and keyword in sentence for keyword in keywords):
                # ↓ 加入。
                evidence.append(_clip(sentence))
            # ↓ 最多三句。
            if len(evidence) >= 3:
                # ↓ 停止。
                break
    # ↓ 去重并返回。
    return list(dict.fromkeys(evidence))


def _theme_analysis(text: str, entities: list, sentences: list) -> list:
    """规则 + 模型融合的主题关联：返回按置信度排序的主题列表。"""
    # ↓ 模型相对得分。
    model_scores = _model_theme_scores(text)
    # ↓ 实体对每个主题的投票：出现次数取平方根，避免长文档单一实体过度主导。
    entity_votes = {theme.get("id"): 0.0 for theme in THEMES}
    # ↓ 遍历实体。
    for entity in entities:
        # ↓ 遍历该实体的主题标签。
        for tid in entity.get("themes", []):
            # ↓ 只统计已知主题。
            if tid in entity_votes:
                # ↓ 投票累加。
                entity_votes[tid] += float(entity.get("count", 1)) ** 0.5
    # ↓ 关键词命中次数。
    keyword_hits = {}
    # ↓ 遍历主题。
    for theme in THEMES:
        # ↓ 主题 id。
        tid = theme.get("id")
        # ↓ 统计关键词在原文中出现次数。
        keyword_hits[tid] = sum((text or "").count(str(keyword)) for keyword in theme.get("keywords", []) if keyword)
    # ↓ 最大实体票。
    max_votes = max(entity_votes.values()) if entity_votes else 0.0
    # ↓ 最大关键词命中。
    max_hits = max(keyword_hits.values()) if keyword_hits else 0.0
    # ↓ 规则原始分。
    rule_raw = {}
    # ↓ 逐个主题。
    for theme in THEMES:
        # ↓ 主题 id。
        tid = theme.get("id")
        # ↓ 实体分量。
        vote_part = (entity_votes.get(tid, 0.0) / max_votes) if max_votes > 0 else 0.0
        # ↓ 关键词分量。
        hit_part = (keyword_hits.get(tid, 0.0) / max_hits) if max_hits > 0 else 0.0
        # ↓ 规则分：实体 65%，关键词 35%，兼顾“谁出现”与“文本怎么说”。
        rule_raw[tid] = 0.65 * vote_part + 0.35 * hit_part
    # ↓ 规则分归一化。
    max_rule = max(rule_raw.values()) if rule_raw else 0.0
    # ↓ 结果列表。
    results = []
    # ↓ 逐个主题组装。
    for theme in THEMES:
        # ↓ 主题 id。
        tid = theme.get("id")
        # ↓ 规则分归一化到 0-1。
        rule_score = (rule_raw.get(tid, 0.0) / max_rule) if max_rule > 0 else 0.0
        # ↓ 模型分（没有模型时为 0）。
        model_score = float(model_scores.get(tid, 0.0))
        # ↓ 融合：规则 70% + 训练模型 30%。规则保证可解释，模型补充语义泛化。
        score = 0.70 * rule_score + 0.30 * model_score
        # ↓ 关联实体名称。
        matched_entities = [entity.get("name") for entity in entities if tid in entity.get("themes", [])]
        # ↓ 命中的主题关键词（去重，最多 8 个）。
        matched_keywords = []
        # ↓ 遍历关键词。
        for keyword in theme.get("keywords", []):
            # ↓ 原文出现且未记录。
            if keyword and keyword in text and keyword not in matched_keywords:
                # ↓ 加入。
                matched_keywords.append(keyword)
        # ↓ 证据句。
        evidence = _theme_evidence(theme, entities, sentences)
        # ↓ 过滤明显无关的主题：既没有实体/关键词证据，融合分又很低时丢弃。
        if not matched_entities and not matched_keywords and score < 0.25:
            # ↓ 跳过。
            continue
        # ↓ 分数过低一律丢弃。
        if score < 0.05:
            # ↓ 跳过。
            continue
        # ↓ 组装。
        results.append({
            "id": tid,
            "name_en": theme.get("name_en", tid),
            "name_zh": theme.get("name_zh", tid),
            "tagline_en": theme.get("tagline_en", ""),
            "tagline_zh": theme.get("tagline_zh", ""),
            "description_en": theme.get("description_en", ""),
            "description_zh": theme.get("description_zh", ""),
            "color": theme.get("color", "#9A3412"),
            "order": theme.get("order", 99),
            "score": round(float(score), 4),
            "rule_score": round(float(rule_score), 4),
            "model_score": round(float(model_score), 4),
            "entities": matched_entities,
            "keywords": matched_keywords[:8],
            "evidence": evidence,
        })
    # ↓ 按融合得分降序，其次按人工定义顺序。
    results.sort(key=lambda row: (-row["score"], row["order"]))
    # ↓ 最多返回 5 个主题，避免界面过长。
    return results[:5]


# ------------------------------ 关键词 / 摘要 / 情感 ------------------------------

# ↓ 通用高频词：即使 TF-IDF 权重不低，也不适合作为“主题关键词”展示。
GENERIC_TERMS = {
    "中国", "成功", "研究", "一号", "学家", "工作", "进行", "可以", "已经", "没有", "这个", "他们",
    "我们", "自己", "一个", "不是", "就是", "以及", "通过", "对于", "因为", "所以", "但是", "而且",
    "如果", "同时", "这些", "那些", "什么", "怎么", "为什么", "如何", "需要", "应该", "能够", "可能",
    "主要", "重要", "相关", "方面", "问题", "时候", "起来", "出来", "进入", "成为", "不能", "不会",
    "一切", "当时", "后来", "其中", "为了", "三个", "两个", "一句", "得到", "开始", "继续", "再次",
    "在中", "我的", "国的", "工学", "理工", "做学", "他被", "一颗", "在于", "也要", "要有", "既要",
    "不来", "到龙", "的自", "空的", "星导", "航系", "这种", "那种", "一种", "一些", "之后", "之前",
    "以上", "以下", "之间", "也是", "还是", "可是", "然而", "因此", "只有", "只要", "无论", "虽然",
    "尽管", "并且", "或者", "此外", "例如", "比如", "包括", "等等", "他的", "她的", "它的", "你们",
    "她们", "咱们", "那个", "由于", "根据", "经过", "按照", "随着", "不断", "逐渐", "正在", "将要",
    "必须", "发生", "出现", "具有", "作为", "实现", "建设", "发展", "生活", "当时", "这时", "那时",
    "这样", "那样", "不仅", "而是", "只能", "只是", "不能", "不会", "没有", "还有", "无论", "即使",
    "参与", "新中", "学问", "事业", "第一", "一项", "作系", "和应", "与协", "上万", "上不", "一天",
    "万人", "不再", "与制", "这一", "一次", "重大", "过程", "其中", "之上", "之下", "以来", "以后",
}


def _is_entity_fragment(term: str) -> bool:
    """判断一个二元词是否只是实体名的碎片，例如“钱学”“学森”应被过滤。"""
    # ↓ 遍历所有规范名。
    for name in META:
        # ↓ 词是更长的实体名的一部分，且本身不是完整实体名。
        if term != name and len(name) > len(term) and term in name:
            # ↓ 视为碎片。
            return True
    # ↓ 不是碎片。
    return False


def _keyword_scores(text: str, entities: list) -> list:
    """TF-IDF 关键词排序：模型权重 + 实体名加权，输出词与分数。"""
    # ↓ 分数表。
    scores = {}
    # ↓ 文档向量。
    vector = _vectorize(text)
    # ↓ 有模型时直接用每个词的分量作为权重。
    if vector is not None:
        # ↓ 只遍历非零分量，避免扫描整个词表。
        for idx in np.nonzero(vector)[0]:
            # ↓ 还原词。
            term = INV_VOCAB.get(int(idx), "")
            # ↓ 过滤：太短、纯数字、通用词、实体碎片。
            if len(term) < 2 or term.isdigit() or term in GENERIC_TERMS or _is_entity_fragment(term):
                # ↓ 跳过。
                continue
            # ↓ 记录权重。
            scores[term] = float(vector[int(idx)])
    # ↓ 模型缺失时用词频降级。
    if not scores:
        # ↓ 统计词频。
        counts = Counter(nlp.tokenize(text))
        # ↓ 选择合法词。
        for term, count in counts.items():
            # ↓ 同样的过滤条件。
            if len(term) < 2 or term.isdigit() or term in GENERIC_TERMS or _is_entity_fragment(term):
                # ↓ 跳过。
                continue
            # ↓ 词频作为分数。
            scores[term] = float(count)
    # ↓ 实体名必须出现在关键词里，并给较高权重，保证“人物/事件”可见。
    for entity in entities:
        # ↓ 名称。
        name = entity.get("name", "")
        # ↓ 防御空名。
        if not name:
            # ↓ 继续。
            continue
        # ↓ 基础分：已有权重与出现次数共同决定。
        base = scores.get(name, 0.0)
        # ↓ 实体权重至少为 0.25 + 0.05 × 次数。
        scores[name] = max(base, 0.25 + 0.05 * float(entity.get("count", 1)))
    # ↓ 排序并截断。
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:12]
    # ↓ 组装成前端友好的结构。
    return [{"term": term, "score": round(float(score), 4)} for term, score in ranked]


def _summarize(text: str, top_k: int = 4) -> list:
    """TextRank 摘要；优先走离线语言模型门面，文本过短时直接返回原句。"""
    # ↓ 离线模型已就绪时用它的摘要接口（内部仍是 TextRank，便于统一入口）。
    if BRAIN.ready:
        # ↓ 调用离线引擎。
        summary = BRAIN.summarize(text or "", sentences=top_k)
    else:
        # ↓ 模型未就绪时直接调用平台 TextRank。
        summary = nlp.textrank_summary(text or "", top_k=top_k)
    # ↓ 没有结果时退化为前几句。
    if not summary:
        # ↓ 切句并取前三句。
        summary = _sentences(text)[:3]
    # ↓ 去重并返回。
    return list(dict.fromkeys(summary))


# ↓ 思政语料的褒扬词：平台通用情感词典不认识“报国、奉献、自主”等词，
#   因此业务层补充一个领域态度词典，让“崇敬/赞扬”语气可以被识别出来。
CIVIC_POSITIVE = {
    "报国": 1.2, "爱国": 1.1, "奉献": 1.0, "奋斗": 0.8, "严谨": 0.8, "求真": 0.8,
    "自主": 0.8, "创新": 0.8, "团结": 0.7, "协作": 0.7, "担当": 0.8, "使命": 0.7,
    "坚持": 0.6, "成功": 0.5, "突破": 0.7, "光荣": 0.8, "精神": 0.5, "攻关": 0.6,
    "服务": 0.6, "回国": 0.4, "牺牲": 0.5, "奉献精神": 1.2,
}
# ↓ 领域负向词：描述困难、封锁与事故，权重较低，因为教学叙事本身是正面立意。
CIVIC_NEGATIVE = {
    "封锁": 0.8, "阻挠": 0.8, "软禁": 0.7, "艰苦": 0.3, "事故": 0.7, "辐射": 0.6,
    "困难": 0.4, "卡脖子": 0.7, "失败": 0.6, "牺牲": 0.2,
}


def _sentiment(text: str) -> dict:
    """情感/态度分析：通用词典 + 思政领域词典，输出总分、标签与命中词。"""
    # ↓ 通用词典结果。
    base = nlp.sentiment_score(text or "")
    # ↓ 领域得分。
    civic = 0.0
    # ↓ 领域命中词。
    civic_hits = []
    # ↓ 遍历正向词。
    for word, weight in CIVIC_POSITIVE.items():
        # ↓ 出现次数。
        count = (text or "").count(word)
        # ↓ 有命中则累加。
        if count:
            # ↓ 累加权重（出现多次有轻微上限）。
            civic += weight * min(count, 3)
            # ↓ 记录。
            civic_hits.append({"word": word, "weight": round(weight, 2)})
    # ↓ 遍历负向词。
    for word, weight in CIVIC_NEGATIVE.items():
        # ↓ 出现次数。
        count = (text or "").count(word)
        # ↓ 有命中则扣分。
        if count:
            # ↓ 负向只扣 60%，避免“牺牲/艰苦”等词把整体语气拉成负面。
            civic -= weight * min(count, 3) * 0.6
    # ↓ 用词数平方根归一化，避免长文本分数过大。
    tokens = nlp.tokenize(text or "")
    # ↓ 归一化领域分。
    civic_score = civic / max(3.0, len(tokens) ** 0.5)
    # ↓ 融合分：通用分 40% + 领域分 60%。
    score = 0.4 * float(base.get("score", 0.0)) + 0.6 * civic_score
    # ↓ 限制在 [-1, 1]。
    score = max(-1.0, min(1.0, score))
    # ↓ 标签阈值：大于 0.10 正面，小于 -0.10 负面，否则中性。
    label = "positive" if score > 0.10 else ("negative" if score < -0.10 else "neutral")
    # ↓ 返回。
    return {
        "score": round(score, 4),
        "label": label,
        "hits": (base.get("hits", []) + civic_hits)[:12],
        "civic_score": round(civic_score, 4),
    }


# ------------------------------ 时间线 ------------------------------

# ↓ 时间线主题词：同一主题、同一年份的多个里程碑只保留一条，避免 1964 年出现三次“原子弹”。
TIMELINE_TOPICS = ["原子弹", "氢弹", "东方红", "卫星", "银河", "龙芯", "北斗", "神舟", "激光照排", "核潜艇", "两弹一星",
                   "载人航天"]


def _timeline_topic(title: str) -> str:
    """从里程碑标题中提取主题词；提不出时用标题本身作为去重键。"""
    # ↓ 逐个主题词判断。
    for word in TIMELINE_TOPICS:
        # ↓ 标题包含该词。
        if word in title:
            # ↓ “东方红”与“卫星”统一归到东方红一号，避免同一年出现多个卫星节点。
            if word in ("东方红", "卫星"):
                # ↓ 返回统一主题。
                return "东方红一号"
            # ↓ 返回主题词。
            return word
    # ↓ 没有主题词则用标题。
    return title


def _build_timeline(text: str, entities: list) -> list:
    """根据实体命中结果与里程碑关键词，生成可排序的时间线。"""
    # ↓ 时间线条目。
    items = []
    # ↓ 去重集合：同一年同一主题只出现一次。
    seen = set()
    # ↓ 遍历实体。
    for entity in entities:
        # ↓ 取词条元数据。
        entry = META.get(entity.get("name"), {})
        # ↓ 实体类型。
        kind = entry.get("type", entity.get("type", "other"))
        # ↓ 里程碑列表。
        milestones = entry.get("milestones", []) or []
        # ↓ 该实体命中的里程碑。
        picked = []
        # ↓ 逐个里程碑判断。
        for milestone in milestones:
            # ↓ 匹配词任一出现在原文，视为文档提到了这个节点。
            if any(str(keyword) and str(keyword) in text for keyword in milestone.get("match", [])):
                # ↓ 加入。
                picked.append(milestone)
        # ↓ 人物没有命中任何里程碑时跳过；事件至少保留第一个节点。
        if not picked and kind == "event" and milestones:
            # ↓ 取第一个。
            picked = [milestones[0]]
        # ↓ 遍历命中的里程碑。
        for milestone in picked:
            # ↓ 年份。
            year = int(milestone.get("year", 0) or 0)
            # ↓ 没有年份的节点无法上时间线。
            if year <= 0:
                # ↓ 跳过。
                continue
            # ↓ 去重键：年份 + 主题词。
            key = (year, _timeline_topic(milestone.get("title_zh", "")))
            # ↓ 已存在则跳过。
            if key in seen:
                # ↓ 继续。
                continue
            # ↓ 标记。
            seen.add(key)
            # ↓ 加入条目。
            items.append({
                "year": year,
                "title_en": milestone.get("title_en", ""),
                "title_zh": milestone.get("title_zh", ""),
                "detail_en": milestone.get("detail_en", ""),
                "detail_zh": milestone.get("detail_zh", ""),
                "type": "person" if kind == "person" else "event",
                "entity": entity.get("name", ""),
            })
    # ↓ 事件本身没有里程碑时，用 years[0] 兜底。
    for entity in entities:
        # ↓ 词条。
        entry = META.get(entity.get("name"), {})
        # ↓ 只处理事件。
        if entry.get("type") != "event":
            # ↓ 跳过。
            continue
        # ↓ 是否有里程碑。
        if entry.get("milestones"):
            # ↓ 有则已经处理过。
            continue
        # ↓ 年份。
        years = entry.get("years", [])
        # ↓ 防御。
        if not years:
            # ↓ 跳过。
            continue
        # ↓ 年份。
        year = int(years[0])
        # ↓ 去重键：年份 + 主题词。
        key = (year, _timeline_topic(entry.get("name", "")))
        # ↓ 已存在则跳过。
        if key in seen:
            # ↓ 继续。
            continue
        # ↓ 标记。
        seen.add(key)
        # ↓ 加入。
        items.append({
            "year": year,
            "title_en": entry.get("name", ""),
            "title_zh": entry.get("name", ""),
            "detail_en": entry.get("summary_en", ""),
            "detail_zh": entry.get("summary_zh", ""),
            "type": "event",
            "entity": entry.get("name", ""),
        })
    # ↓ 按年份排序。
    items.sort(key=lambda row: (row["year"], row["title_zh"]))
    # ↓ 最多 16 条，防止时间线过密。
    return items[:16]


# ------------------------------ 分析流水线 ------------------------------

def _analyze_text(title: str, source: str, text: str, title_en: str = "", title_zh: str = "", source_en: str = "",
                  source_zh: str = "") -> dict:
    """对一篇文档执行完整分析，返回可直接存库/返回前端的结构。"""
    # ↓ 清洗：把三个以上换行压成两个，去掉首尾空白。
    clean = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    # ↓ 切句。
    sentences = _sentences(clean)
    # ↓ 实体抽取。
    entities, entity_counts = _extract_entities(clean)
    # ↓ 主题关联。
    themes = _theme_analysis(clean, entities, sentences)
    # ↓ 时间线。
    timeline = _build_timeline(clean, entities)
    # ↓ 关键词。
    keywords = _keyword_scores(clean, entities)
    # ↓ 摘要。
    summary = _summarize(clean, top_k=4)
    # ↓ 情感/态度。
    sentiment = _sentiment(clean)
    # ↓ 统计信息。
    stats = {
        "chars": len(clean),
        "sentences": len(sentences),
        "paragraphs": len([block for block in clean.split("\n\n") if block.strip()]),
        "entities": len(entities),
        "persons": int(entity_counts.get("person", 0)),
        "events": int(entity_counts.get("event", 0)),
        "orgs": int(entity_counts.get("org", 0)),
        "themes": len(themes),
        "timeline": len(timeline),
    }
    # ↓ 模型卡片：训练指标会展示在界面上，方便老师核查。
    model_card = {
        "name": MODEL.get("name", "rule-based fallback"),
        "trained_at": MODEL.get("trained_at", ""),
        "top1_accuracy": float(MODEL_METRICS.get("top1_accuracy", 0.0) or 0.0),
        "top2_recall": float(MODEL_METRICS.get("top2_recall", 0.0) or 0.0),
        "mrr": float(MODEL_METRICS.get("mrr", 0.0) or 0.0),
        "vocab_size": int(MODEL.get("vocab_size", 0) or 0),
        "documents": int((MODEL.get("corpus", {}) or {}).get("documents", 0) or 0),
        "paragraphs": int((MODEL.get("corpus", {}) or {}).get("paragraphs", 0) or 0),
    }
    # ↓ 文档元信息。
    document = {
        "title": title,
        "title_en": title_en or title,
        "title_zh": title_zh or title,
        "source": source,
        "source_en": source_en or source,
        "source_zh": source_zh or source,
        "chars": len(clean),
        "sentences": len(sentences),
    }
    # ↓ 返回完整分析。
    return {
        "document": document,
        "text": clean,
        "entities": entities,
        "entity_counts": entity_counts,
        "themes": themes,
        "timeline": timeline,
        "keywords": keywords,
        "summary": summary,
        "sentiment": sentiment,
        "stats": stats,
        "model": model_card,
    }


# ------------------------------ 教学案例生成 ------------------------------

# ↓ 通用综合讨论题：引导学生把历史故事联系到自身。
SYNTHESIS_QUESTION = {
    "en": "How can your own study and future work serve the country and society in a concrete way?",
    "zh": "你今天的专业学习与未来的工作，可以怎样具体地服务国家和社会？",
}
# ↓ 通用课后活动。
EXTENSION_ACTIVITY = {
    "en": "Choose one scientist from the document, verify two facts with a reliable source, and present a three-minute story to the class.",
    "zh": "从文档中选择一位科学家，用可靠资料核实两个事实，并向全班做三分钟讲述。",
}


def _first_sentence(text: str) -> str:
    """取文本第一句，作为人物贡献的摘要。"""
    # ↓ 切句。
    parts = _sentences(text)
    # ↓ 有句子则返回第一句，否则返回原文。
    return parts[0] if parts else (text or "")


def _build_narrative(analysis: dict) -> dict:
    """把分析结果组织成可直接授课的双语案例叙事。"""
    # ↓ 文档元信息。
    document = analysis.get("document", {})
    # ↓ 实体列表。
    entities = analysis.get("entities", [])
    # ↓ 主题列表。
    themes = analysis.get("themes", [])
    # ↓ 时间线。
    timeline = analysis.get("timeline", [])
    # ↓ 摘要。
    summary = analysis.get("summary", [])
    # ↓ 关键词。
    keywords = [item.get("term") for item in analysis.get("keywords", [])]
    # ↓ 人物实体：按出现次数排序。
    persons = [entity for entity in entities if entity.get("type") == "person"]
    # ↓ 事件实体。
    events = [entity for entity in entities if entity.get("type") == "event"]
    # ↓ 核心主题：最多三个。
    top_themes = themes[:3]
    # ↓ 标题：优先使用示例文档的双语标题。
    title_en = document.get("title_en") or document.get("title") or "Teaching case"
    # ↓ 中文标题。
    title_zh = document.get("title_zh") or document.get("title") or "教学案例"
    # ↓ 副标题。
    subtitle_en = "A ready-to-teach civics case generated from a computing-history document."
    # ↓ 中文副标题。
    subtitle_zh = "由计算机发展史文档自动生成的课堂思政教学案例。"
    # ↓ 教学目标：取前三个主题的目标。
    objectives = []
    # ↓ 遍历主题。
    for theme in top_themes:
        # ↓ 主题定义。
        definition = THEME_BY_ID.get(theme.get("id"), {})
        # ↓ 目标存在才加入。
        if definition.get("objective_en") or definition.get("objective_zh"):
            # ↓ 双语目标。
            objectives.append({
                "en": definition.get("objective_en", ""),
                "zh": definition.get("objective_zh", ""),
            })
    # ↓ 总览：中文用摘要前两句，英文用模板句。
    overview_zh = "".join(summary[:2]) if summary else "本文档提供了可用于课堂思政教学的历史素材。"
    # ↓ 英文总览：拼接人物与事件名称。
    person_names = "、".join([entity.get("name", "") for entity in persons[:3]])
    # ↓ 事件名称。
    event_names = "、".join([entity.get("name", "") for entity in events[:3]])
    # ↓ 英文模板。
    overview_en = (
            "This case is built from the document \"" + str(
        document.get("title_en") or document.get("title") or "") + "\". "
                                                                   "It follows " + (
                    person_names or "the scientists in the text") + " and key milestones such as " + (
                    event_names or "the events described") + ". "
                                                             "Use the narrative, timeline and questions below to run a 45-minute class."
    )
    # ↓ 关键人物：最多四位。
    figures = []
    # ↓ 遍历人物。
    for entity in persons[:4]:
        # ↓ 词条。
        entry = META.get(entity.get("name"), {})
        # ↓ 加入。
        figures.append({
            "name": entity.get("name", ""),
            "role_en": entity.get("role_en", ""),
            "role_zh": entity.get("role_zh", ""),
            "years": entry.get("years", []),
            "contribution_en": _first_sentence(entity.get("summary_en", "")),
            "contribution_zh": _first_sentence(entity.get("summary_zh", "")),
            "themes": entity.get("themes", []),
            "evidence": entity.get("evidence", ""),
        })
    # ↓ 如果文档没有人物，用事件补充“关键对象”。
    if not figures:
        # ↓ 遍历事件。
        for entity in events[:3]:
            # ↓ 加入事件卡片。
            figures.append({
                "name": entity.get("name", ""),
                "role_en": entity.get("role_en", ""),
                "role_zh": entity.get("role_zh", ""),
                "years": entity.get("years", []),
                "contribution_en": _first_sentence(entity.get("summary_en", "")),
                "contribution_zh": _first_sentence(entity.get("summary_zh", "")),
                "themes": entity.get("themes", []),
                "evidence": entity.get("evidence", ""),
            })
    # ↓ 主题分析卡片。
    theme_cards = []
    # ↓ 遍历核心主题。
    for theme in top_themes:
        # ↓ 定义。
        definition = THEME_BY_ID.get(theme.get("id"), {})
        # ↓ 关联实体名称。
        linked = "、".join(theme.get("entities", [])[:5])
        # ↓ 中文分析：主题描述 + 证据。
        analysis_zh = definition.get("description_zh", "")
        # ↓ 有证据则追加一句。
        if theme.get("evidence"):
            # ↓ 追加。
            analysis_zh += " 文中可以找到这样的依据：" + theme.get("evidence", [""])[0]
        # ↓ 英文分析：主题描述 + 实体名。
        analysis_en = definition.get("description_en", "")
        # ↓ 追加本文明证。
        if linked:
            # ↓ 追加。
            analysis_en += " In this document the theme is carried by " + linked + "."
        # ↓ 加入。
        theme_cards.append({
            "id": theme.get("id"),
            "name_en": theme.get("name_en", ""),
            "name_zh": theme.get("name_zh", ""),
            "color": theme.get("color", "#9A3412"),
            "score": theme.get("score", 0.0),
            "analysis_en": analysis_en,
            "analysis_zh": analysis_zh,
            "evidence": theme.get("evidence", []),
            "keywords": theme.get("keywords", []),
        })
    # ↓ 讨论题。
    questions = []
    # ↓ 从主题讨论题中取前两个主题、每个两题。
    for theme in top_themes[:2]:
        # ↓ 定义。
        definition = THEME_BY_ID.get(theme.get("id"), {})
        # ↓ 遍历讨论题。
        for question in definition.get("discussion", [])[:2]:
            # ↓ 加入。
            questions.append({"en": question.get("en", ""), "zh": question.get("zh", "")})
    # ↓ 加一个人物追问。
    if persons:
        # ↓ 取第一位人物。
        first = META.get(persons[0].get("name"), {})
        # ↓ 有专属问题则加入。
        if first.get("question_en") or first.get("question_zh"):
            # ↓ 加入。
            questions.append({"en": first.get("question_en", ""), "zh": first.get("question_zh", "")})
    # ↓ 加综合题。
    questions.append(SYNTHESIS_QUESTION)
    # ↓ 按中文去重并限制 6 题。
    unique_questions = []
    # ↓ 已见集合。
    seen_questions = set()
    # ↓ 遍历。
    for question in questions:
        # ↓ 去重键。
        key = question.get("zh", "")
        # ↓ 新题才加入。
        if key and key not in seen_questions:
            # ↓ 标记。
            seen_questions.add(key)
            # ↓ 加入。
            unique_questions.append(question)
    # ↓ 截断。
    unique_questions = unique_questions[:6]
    # ↓ 课后活动。
    activities = []
    # ↓ 第一个主题的活动。
    if top_themes:
        # ↓ 定义。
        definition = THEME_BY_ID.get(top_themes[0].get("id"), {})
        # ↓ 加入。
        activities.append({"en": definition.get("activity_en", ""), "zh": definition.get("activity_zh", "")})
    # ↓ 通用活动。
    activities.append(EXTENSION_ACTIVITY)
    # ↓ 参考文献。
    references = [
        {"en": "Source document: " + str(document.get("source_en") or document.get("source") or ""),
         "zh": "来源文档：" + str(document.get("source_zh") or document.get("source") or "")},
        {"en": "Model: TF-IDF theme centroid + rule-based gazetteer NER, fully offline.",
         "zh": "模型：TF-IDF 主题质心 + 规则词表 NER，完全离线运行。"},
    ]
    # ↓ 返回叙事。
    return {
        "title_en": title_en,
        "title_zh": title_zh,
        "subtitle_en": subtitle_en,
        "subtitle_zh": subtitle_zh,
        "objectives": objectives,
        "overview_en": overview_en,
        "overview_zh": overview_zh,
        "figures": figures,
        "milestones": timeline,
        "themes": theme_cards,
        "questions": unique_questions,
        "activities": activities,
        "keywords": keywords,
        "sentiment": analysis.get("sentiment", {}),
        "references": references,
        "meta": {
            "generated_at": db.now_iso(),
            "model": analysis.get("model", {}),
            "stats": analysis.get("stats", {}),
        },
    }


def _render_case_text(narrative: dict, locale: str = "en") -> str:
    """把案例叙事渲染成 Markdown 文本，用于复制与导出。"""
    # ↓ 语言判定：不是 zh 一律按英文。
    zh = locale == "zh"
    # ↓ 标题。
    title = narrative.get("title_zh" if zh else "title_en", "")
    # ↓ 副标题。
    subtitle = narrative.get("subtitle_zh" if zh else "subtitle_en", "")
    # ↓ 行列表。
    lines = ["# " + str(title), "", "> " + str(subtitle), ""]
    # ↓ 教学目标。
    lines.append("## " + ("教学目标" if zh else "Learning objectives"))
    # ↓ 逐条。
    for objective in narrative.get("objectives", []):
        # ↓ 取对应语言。
        text = objective.get("zh" if zh else "en", "")
        # ↓ 非空才写。
        if text:
            # ↓ 列表项。
            lines.append("- " + str(text))
    # ↓ 空行。
    lines.append("")
    # ↓ 案例导读。
    lines.append("## " + ("案例导读" if zh else "Case overview"))
    # ↓ 正文。
    lines.append(str(narrative.get("overview_zh" if zh else "overview_en", "")))
    # ↓ 空行。
    lines.append("")
    # ↓ 关键人物。
    lines.append("## " + ("关键人物" if zh else "Key figures"))
    # ↓ 逐个人物。
    for figure in narrative.get("figures", []):
        # ↓ 姓名。
        name = figure.get("name", "")
        # ↓ 角色。
        role = figure.get("role_zh" if zh else "role_en", "")
        # ↓ 贡献。
        contribution = figure.get("contribution_zh" if zh else "contribution_en", "")
        # ↓ 组装。
        lines.append("### " + str(name) + ((" · " + str(role)) if role else ""))
        # ↓ 贡献段落。
        lines.append(str(contribution))
        # ↓ 空行。
        lines.append("")
    # ↓ 时间线。
    lines.append("## " + ("历史时间线" if zh else "Timeline"))
    # ↓ 逐条。
    for item in narrative.get("milestones", []):
        # ↓ 标题。
        item_title = item.get("title_zh" if zh else "title_en", "")
        # ↓ 细节。
        detail = item.get("detail_zh" if zh else "detail_en", "")
        # ↓ 写一行。
        lines.append(
            "- **" + str(item.get("year", "")) + "** · " + str(item_title) + (("：" + str(detail)) if detail else ""))
    # ↓ 空行。
    lines.append("")
    # ↓ 主题分析。
    lines.append("## " + ("思政主题分析" if zh else "Civic theme analysis"))
    # ↓ 逐主题。
    for theme in narrative.get("themes", []):
        # ↓ 名称。
        name = theme.get("name_zh" if zh else "name_en", "")
        # ↓ 分析。
        analysis_text = theme.get("analysis_zh" if zh else "analysis_en", "")
        # ↓ 组装。
        lines.append("### " + str(name) + " (" + str(round(float(theme.get("score", 0)) * 100)) + "%)")
        # ↓ 段落。
        lines.append(str(analysis_text))
        # ↓ 空行。
        lines.append("")
    # ↓ 讨论题。
    lines.append("## " + ("课堂讨论题" if zh else "Discussion questions"))
    # ↓ 逐题。
    for index, question in enumerate(narrative.get("questions", []), 1):
        # ↓ 取语言。
        text = question.get("zh" if zh else "en", "")
        # ↓ 写题号。
        lines.append(str(index) + ". " + str(text))
    # ↓ 空行。
    lines.append("")
    # ↓ 课后活动。
    lines.append("## " + ("课后拓展" if zh else "Extension activities"))
    # ↓ 逐条。
    for activity in narrative.get("activities", []):
        # ↓ 取语言。
        text = activity.get("zh" if zh else "en", "")
        # ↓ 非空。
        if text:
            # ↓ 列表。
            lines.append("- " + str(text))
    # ↓ 关键词。
    lines.append("")
    # ↓ 标题。
    lines.append("## " + ("关键词" if zh else "Keywords"))
    # ↓ 逗号连接。
    lines.append("、".join([str(word) for word in narrative.get("keywords", []) if word]))
    # ↓ 引用。
    lines.append("")
    # ↓ 标题。
    lines.append("## " + ("参考与说明" if zh else "References and notes"))
    # ↓ 逐条。
    for reference in narrative.get("references", []):
        # ↓ 取语言。
        text = reference.get("zh" if zh else "en", "")
        # ↓ 非空。
        if text:
            # ↓ 列表。
            lines.append("- " + str(text))
    # ↓ 用换行连接。
    return "\n".join(lines)


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 文档表：保存用户导入并分析的原始文档。
         CREATE TABLE IF NOT EXISTS civics_documents
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户，用于归属校验
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 文档标题
             source
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 来源说明
             text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 清洗后的正文
             chars
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 字符数，便于列表展示
             created_at
             TEXT
             NOT
             NULL           -- 创建时间（UTC ISO）
         );
-- ↓ 分析表：一次分析对应一条记录，保存各类结果的 JSON 副本，便于列表/统计快速读取。
         CREATE TABLE IF NOT EXISTS civics_analyses
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             document_id
             INTEGER
             NOT
             NULL,          -- 关联文档
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 文档标题冗余，避免列表联表
             themes_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 主题结果
             entities_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 实体结果
             keywords_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 关键词结果
             summary_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 摘要结果
             timeline_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 时间线结果
             sentiment_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 情感/态度结果
             stats_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 统计信息
             payload_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果（前端详情直接使用）
             model_version
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 生成该结果的模型版本
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             document_id
         ) REFERENCES civics_documents
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 案例表：保存由分析生成的教学案例叙事。
         CREATE TABLE IF NOT EXISTS civics_cases
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             analysis_id
             INTEGER
             NOT
             NULL,          -- 关联分析
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文标题
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文标题
             theme_ids
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 逗号分隔的主题 id
             narrative_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整双语叙事
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL,          -- 更新时间
             FOREIGN
             KEY
         (
             analysis_id
         ) REFERENCES civics_analyses
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 用户按时间查询分析。
         CREATE INDEX IF NOT EXISTS idx_civics_analyses_user ON civics_analyses(user_id, created_at DESC);
-- ↓ 文档按用户查询。
         CREATE INDEX IF NOT EXISTS idx_civics_documents_user ON civics_documents(user_id, created_at DESC);
-- ↓ 案例按用户查询。
         CREATE INDEX IF NOT EXISTS idx_civics_cases_user ON civics_cases(user_id, created_at DESC);
-- ↓ 案例按分析查询，删除分析时级联清理。
         CREATE INDEX IF NOT EXISTS idx_civics_cases_analysis ON civics_cases(analysis_id); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表。"""
    # ↓ executescript 可以一次执行多条建表语句。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建表，并为首个示例文档生成一条演示分析与案例（仅当表为空）。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有文档则说明种子已导入，直接返回，保证幂等。
    count = conn.execute("SELECT COUNT(*) FROM civics_documents").fetchone()[0]
    # ↓ 有数据。
    if count:
        # ↓ 返回。
        return
    # ↓ 查找 demo 用户；平台初始化时一定存在。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到则跳过业务种子，不影响启动。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 用户 id。
    user_id = int(demo[0])
    # ↓ 没有示例文档也跳过。
    if not DOCUMENTS:
        # ↓ 返回。
        return
    # ↓ 取第一篇作为演示。
    doc = DOCUMENTS[0]
    # ↓ 运行完整分析。
    analysis = _analyze_text(
        doc.get("title_zh") or doc.get("title_en") or "示例文档",
        doc.get("source_zh") or doc.get("source_en") or "示例来源",
        doc.get("text", ""),
        title_en=doc.get("title_en", ""),
        title_zh=doc.get("title_zh", ""),
        source_en=doc.get("source_en", ""),
        source_zh=doc.get("source_zh", ""),
    )
    # ↓ 插入文档。
    cur = conn.execute(
        "INSERT INTO civics_documents(user_id, title, source, text, chars, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, doc.get("title_zh") or doc.get("title_en", ""), doc.get("source_zh") or doc.get("source_en", ""),
         analysis["text"], analysis["stats"]["chars"], db.now_iso()),
    )
    # ↓ 文档 id。
    document_id = int(cur.lastrowid)
    # ↓ 把文档 id 写回分析结果，前端详情可以引用。
    analysis["document"]["id"] = document_id
    # ↓ 插入分析。
    cur2 = conn.execute(
        "INSERT INTO civics_analyses(document_id, user_id, title, themes_json, entities_json, keywords_json, summary_json, timeline_json, sentiment_json, stats_json, payload_json, model_version, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            document_id,
            user_id,
            analysis["document"]["title"],
            json.dumps(analysis["themes"], ensure_ascii=False),
            json.dumps(analysis["entities"], ensure_ascii=False),
            json.dumps(analysis["keywords"], ensure_ascii=False),
            json.dumps(analysis["summary"], ensure_ascii=False),
            json.dumps(analysis["timeline"], ensure_ascii=False),
            json.dumps(analysis["sentiment"], ensure_ascii=False),
            json.dumps(analysis["stats"], ensure_ascii=False),
            json.dumps(analysis, ensure_ascii=False),
            str(analysis["model"].get("name", "")),
            db.now_iso(),
        ),
    )
    # ↓ 分析 id。
    analysis_id = int(cur2.lastrowid)
    # ↓ 生成案例。
    narrative = _build_narrative(analysis)
    # ↓ 主题 id 串。
    theme_ids = ",".join([str(theme.get("id", "")) for theme in analysis["themes"][:3]])
    # ↓ 插入案例。
    conn.execute(
        "INSERT INTO civics_cases(analysis_id, user_id, title_en, title_zh, theme_ids, narrative_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (
            analysis_id,
            user_id,
            narrative.get("title_en", ""),
            narrative.get("title_zh", ""),
            theme_ids,
            json.dumps(narrative, ensure_ascii=False),
            db.now_iso(),
            db.now_iso(),
        ),
    )


# ------------------------------ 行转换与归属 ------------------------------

def _parse_json(value, default):
    """解析数据库里的 JSON 字段，损坏时返回默认值。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        return json.loads(value or "")
    except Exception:
        # ↓ 返回默认值。
        return default


def _owned_analysis(analysis_id: int):
    """读取分析并校验归属：普通用户只能访问自己的，管理员可以访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM civics_analyses WHERE id = ?", (analysis_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 None。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 无权。
        return None
    # ↓ 返回。
    return row


def _owned_case(case_id: int):
    """读取案例并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM civics_cases WHERE id = ?", (case_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 None。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 无权。
        return None
    # ↓ 返回。
    return row


def _analysis_payload(row: dict) -> dict:
    """把分析行转为前端结构：优先用完整 payload，缺失时用各列重建。"""
    # ↓ 解析完整结果。
    payload = _parse_json(row.get("payload_json"), {})
    # ↓ 如果 payload 为空，用列字段兜底。
    if not payload:
        # ↓ 重建最小结构。
        payload = {
            "document": {"id": row.get("document_id"), "title": row.get("title", ""), "title_en": row.get("title", ""),
                         "title_zh": row.get("title", "")},
            "entities": _parse_json(row.get("entities_json"), []),
            "themes": _parse_json(row.get("themes_json"), []),
            "keywords": _parse_json(row.get("keywords_json"), []),
            "summary": _parse_json(row.get("summary_json"), []),
            "timeline": _parse_json(row.get("timeline_json"), []),
            "sentiment": _parse_json(row.get("sentiment_json"), {}),
            "stats": _parse_json(row.get("stats_json"), {}),
            "entity_counts": {},
            "model": {},
        }
    # ↓ 补充数据库主键与时间。
    payload["analysis_id"] = row.get("id")
    # ↓ 创建时间。
    payload["created_at"] = row.get("created_at")
    # ↓ 文档 id 兜底。
    if isinstance(payload.get("document"), dict):
        # ↓ 补充文档 id。
        payload["document"].setdefault("id", row.get("document_id"))
    # ↓ 返回。
    return payload


def _case_payload(row: dict, analysis_payload: dict | None = None) -> dict:
    """把案例行转为前端结构。"""
    # ↓ 解析叙事。
    narrative = _parse_json(row.get("narrative_json"), {})
    # ↓ 主题 id 列表。
    theme_ids = [item for item in str(row.get("theme_ids", "")).split(",") if item]
    # ↓ 主题标签。
    themes = []
    # ↓ 逐个映射。
    for tid in theme_ids:
        # ↓ 定义。
        definition = THEME_BY_ID.get(tid, {})
        # ↓ 加入。
        themes.append({
            "id": tid,
            "name_en": definition.get("name_en", tid),
            "name_zh": definition.get("name_zh", tid),
            "color": definition.get("color", "#9A3412"),
        })
    # ↓ 来源标题。
    source_title = ""
    # ↓ 有分析结果则取文档标题。
    if analysis_payload:
        # ↓ 文档字典。
        document = analysis_payload.get("document", {})
        # ↓ 取标题。
        source_title = document.get("title_zh") or document.get("title_en") or document.get("title") or ""
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "analysis_id": row.get("analysis_id"),
        "title_en": row.get("title_en", ""),
        "title_zh": row.get("title_zh", ""),
        "themes": themes,
        "narrative": narrative,
        "source_title": source_title,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


# ------------------------------ 路由：示例与模型 ------------------------------

@bp.get("/samples")
@login_required
def samples():
    """返回内置示例文档，供老师一键体验。"""
    # ↓ 组装列表。
    items = []
    # ↓ 遍历。
    for doc in DOCUMENTS:
        # ↓ 只返回展示与填充所需字段。
        items.append({
            "key": doc.get("key", ""),
            "title_en": doc.get("title_en", ""),
            "title_zh": doc.get("title_zh", ""),
            "source_en": doc.get("source_en", ""),
            "source_zh": doc.get("source_zh", ""),
            "era_en": doc.get("era_en", ""),
            "era_zh": doc.get("era_zh", ""),
            "themes": doc.get("themes", []),
            "text": doc.get("text", ""),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/model")
@login_required
def model_info():
    """返回模型名称、训练规模与评估指标，便于报告与答辩展示。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "model": {
            "name": MODEL.get("name", "rule-based fallback"),
            "version": MODEL.get("version", 1),
            "trained_at": MODEL.get("trained_at", ""),
            "description": MODEL.get("description", ""),
            "corpus": MODEL.get("corpus", {}),
            "vocab_size": MODEL.get("vocab_size", 0),
            "metrics": MODEL_METRICS,
        },
    })


# ------------------------------ 路由：分析 ------------------------------

@bp.post("/analyze")
@login_required
def analyze():
    """分析一篇历史文档：实体、主题、时间线、关键词、摘要、情感，并保存结果。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 正文。
    text = str(data.get("text", "")).strip()
    # ↓ 标题。
    title = str(data.get("title", "")).strip()[:160]
    # ↓ 来源。
    source = str(data.get("source", "")).strip()[:200]
    # ↓ 双语标题（示例文档会传入）。
    title_en = str(data.get("title_en", "")).strip()[:200]
    # ↓ 中文标题。
    title_zh = str(data.get("title_zh", "")).strip()[:200]
    # ↓ 双语来源。
    source_en = str(data.get("source_en", "")).strip()[:200]
    # ↓ 中文来源。
    source_zh = str(data.get("source_zh", "")).strip()[:200]
    # ↓ 正文长度下限：太短无法抽取实体与主题。
    if len(text) < 20:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "too_short",
                        "message": "Please provide at least 20 characters of history text."}), 400
    # ↓ 正文上限，防止超长文本拖慢分析。
    text = text[:30000]
    # ↓ 标题兜底。
    title = title or (title_zh or title_en) or "Untitled history document"
    # ↓ 运行分析。
    analysis = _analyze_text(title, source, text, title_en=title_en, title_zh=title_zh, source_en=source_en,
                             source_zh=source_zh)
    # ↓ 写文档。
    document_id = db.execute(
        "INSERT INTO civics_documents(user_id, title, source, text, chars, created_at) VALUES(?,?,?,?,?,?)",
        (g.user["id"], title, source, analysis["text"], analysis["stats"]["chars"], db.now_iso()),
    )
    # ↓ 文档 id 写回。
    analysis["document"]["id"] = document_id
    # ↓ 写分析。
    analysis_id = db.execute(
        "INSERT INTO civics_analyses(document_id, user_id, title, themes_json, entities_json, keywords_json, summary_json, timeline_json, sentiment_json, stats_json, payload_json, model_version, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            document_id,
            g.user["id"],
            title,
            json.dumps(analysis["themes"], ensure_ascii=False),
            json.dumps(analysis["entities"], ensure_ascii=False),
            json.dumps(analysis["keywords"], ensure_ascii=False),
            json.dumps(analysis["summary"], ensure_ascii=False),
            json.dumps(analysis["timeline"], ensure_ascii=False),
            json.dumps(analysis["sentiment"], ensure_ascii=False),
            json.dumps(analysis["stats"], ensure_ascii=False),
            json.dumps(analysis, ensure_ascii=False),
            str(analysis["model"].get("name", "")),
            db.now_iso(),
        ),
    )
    # ↓ 审计：记录分析规模，便于管理端追踪。
    db.write_audit("civics.analyze",
                   f"analysis={analysis_id} chars={analysis['stats']['chars']} entities={analysis['stats']['entities']}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "analysis_id": analysis_id,
        "document_id": document_id,
        "analysis": analysis,
        "created_at": db.now_iso(),
    })


@bp.get("/analyses")
@login_required
def list_analyses():
    """列出当前用户的分析记录；管理员可加 all=1 查看全部。"""
    # ↓ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部记录。
        rows = db.query("SELECT * FROM civics_analyses ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 自己的记录。
        rows = db.query("SELECT * FROM civics_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 组装轻量列表。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 解析主题与统计。
        themes = _parse_json(row.get("themes_json"), [])
        # ↓ 统计。
        stats = _parse_json(row.get("stats_json"), {})
        # ↓ 加入。
        items.append({
            "id": row.get("id"),
            "title": row.get("title", ""),
            "themes": [{"id": theme.get("id"), "name_en": theme.get("name_en"), "name_zh": theme.get("name_zh"),
                        "color": theme.get("color"), "score": theme.get("score")} for theme in themes[:3]],
            "entities": int(stats.get("entities", 0) or 0),
            "timeline": int(stats.get("timeline", 0) or 0),
            "chars": int(stats.get("chars", 0) or 0),
            "created_at": row.get("created_at"),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/analyses/<int:analysis_id>")
@login_required
def get_analysis(analysis_id: int):
    """返回单条分析的完整结果与关联案例。"""
    # ↓ 校验归属。
    row = _owned_analysis(analysis_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404，避免泄露记录是否存在。
        return jsonify({"ok": False, "error": "not_found", "message": "Analysis not found."}), 404
    # ↓ 组装分析。
    payload = _analysis_payload(row)
    # ↓ 关联案例。
    cases = db.query("SELECT * FROM civics_cases WHERE analysis_id = ? ORDER BY id DESC", (analysis_id,))
    # ↓ 返回。
    return jsonify({"ok": True, "analysis": payload, "cases": [
        {"id": case.get("id"), "title_en": case.get("title_en"), "title_zh": case.get("title_zh"),
         "created_at": case.get("created_at")} for case in cases]})


@bp.delete("/analyses/<int:analysis_id>")
@login_required
def delete_analysis(analysis_id: int):
    """删除分析及其案例和文档。"""
    # ↓ 校验归属。
    row = _owned_analysis(analysis_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Analysis not found."}), 404
    # ↓ 先删除关联案例。
    db.execute("DELETE FROM civics_cases WHERE analysis_id = ?", (analysis_id,))
    # ↓ 再删除分析。
    db.execute("DELETE FROM civics_analyses WHERE id = ?", (analysis_id,))
    # ↓ 删除文档；文档可能只被这一条分析引用。
    db.execute("DELETE FROM civics_documents WHERE id = ?", (row.get("document_id"),))
    # ↓ 审计。
    db.write_audit("civics.delete_analysis", f"analysis={analysis_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 路由：实体与时间线 ------------------------------

@bp.post("/entities")
@login_required
def entities_from_text():
    """无状态实体抽取：直接提交文本，返回实体列表，不写数据库。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 文本。
    text = str(data.get("text", "")).strip()[:30000]
    # ↓ 空文本。
    if not text:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please provide some text."}), 400
    # ↓ 抽取。
    entities, counts = _extract_entities(text)
    # ↓ 返回。
    return jsonify({"ok": True, "entities": entities, "entity_counts": counts})


@bp.get("/entities")
@login_required
def entities_from_analysis():
    """按 analysis_id 返回已保存的实体结果。"""
    # ↓ 读取查询参数。
    analysis_id = request.args.get("analysis_id", type=int) or 0
    # ↓ 校验归属。
    row = _owned_analysis(analysis_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Analysis not found."}), 404
    # ↓ 解析实体。
    entities = _parse_json(row.get("entities_json"), [])
    # ↓ 计数。
    counts = Counter(entity.get("type", "other") for entity in entities)
    # ↓ 返回。
    return jsonify({"ok": True, "entities": entities, "entity_counts": dict(counts)})


@bp.post("/timeline")
@login_required
def timeline_from_text():
    """无状态时间线：直接提交文本，返回人物里程碑与事件节点。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 文本。
    text = str(data.get("text", "")).strip()[:30000]
    # ↓ 空文本。
    if not text:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please provide some text."}), 400
    # ↓ 先抽实体，再生成时间线。
    entities, _counts = _extract_entities(text)
    # ↓ 生成。
    timeline = _build_timeline(text, entities)
    # ↓ 返回。
    return jsonify({"ok": True, "timeline": timeline})


@bp.get("/timeline")
@login_required
def timeline_from_analysis():
    """按 analysis_id 返回已保存的时间线。"""
    # ↓ 读取参数。
    analysis_id = request.args.get("analysis_id", type=int) or 0
    # ↓ 校验归属。
    row = _owned_analysis(analysis_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Analysis not found."}), 404
    # ↓ 解析。
    timeline = _parse_json(row.get("timeline_json"), [])
    # ↓ 返回。
    return jsonify({"ok": True, "timeline": timeline})


# ------------------------------ 路由：教学案例 ------------------------------

@bp.post("/cases")
@login_required
def create_case():
    """根据一条分析生成教学案例，并保存到案例库。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 分析 id。
    analysis_id = int(data.get("analysis_id", 0) or 0)
    # ↓ 校验归属。
    row = _owned_analysis(analysis_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Analysis not found."}), 404
    # ↓ 组装分析结构。
    analysis = _analysis_payload(row)
    # ↓ 生成叙事。
    narrative = _build_narrative(analysis)
    # ↓ 主题 id 串。
    theme_ids = ",".join([str(theme.get("id", "")) for theme in analysis.get("themes", [])[:3]])
    # ↓ 时间。
    now = db.now_iso()
    # ↓ 插入案例。
    case_id = db.execute(
        "INSERT INTO civics_cases(analysis_id, user_id, title_en, title_zh, theme_ids, narrative_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (analysis_id, g.user["id"], narrative.get("title_en", ""), narrative.get("title_zh", ""), theme_ids,
         json.dumps(narrative, ensure_ascii=False), now, now),
    )
    # ↓ 审计。
    db.write_audit("civics.create_case", f"case={case_id} analysis={analysis_id}")
    # ↓ 取新行。
    saved = db.query("SELECT * FROM civics_cases WHERE id = ?", (case_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "case": _case_payload(saved, analysis)})


@bp.get("/cases")
@login_required
def list_cases():
    """列出当前用户的案例；管理员可加 all=1 查看全部。"""
    # ↓ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询：联表拿分析标题。
    if show_all:
        # ↓ 全部。
        rows = db.query(
            "SELECT c.*, a.title AS analysis_title FROM civics_cases c JOIN civics_analyses a ON a.id=c.analysis_id ORDER BY c.id DESC LIMIT 200")
    else:
        # ↓ 自己的。
        rows = db.query(
            "SELECT c.*, a.title AS analysis_title FROM civics_cases c JOIN civics_analyses a ON a.id=c.analysis_id WHERE c.user_id = ? ORDER BY c.id DESC LIMIT 200",
            (g.user["id"],))
    # ↓ 组装列表。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 主题 id。
        theme_ids = [item for item in str(row.get("theme_ids", "")).split(",") if item]
        # ↓ 主题标签。
        themes = []
        # ↓ 映射。
        for tid in theme_ids:
            # ↓ 定义。
            definition = THEME_BY_ID.get(tid, {})
            # ↓ 加入。
            themes.append(
                {"id": tid, "name_en": definition.get("name_en", tid), "name_zh": definition.get("name_zh", tid),
                 "color": definition.get("color", "#9A3412")})
        # ↓ 加入。
        items.append({
            "id": row.get("id"),
            "analysis_id": row.get("analysis_id"),
            "title_en": row.get("title_en", ""),
            "title_zh": row.get("title_zh", ""),
            "themes": themes,
            "source_title": row.get("analysis_title", ""),
            "created_at": row.get("created_at"),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/cases/<int:case_id>")
@login_required
def get_case(case_id: int):
    """返回单个案例的完整叙事与来源分析摘要。"""
    # ↓ 校验归属。
    row = _owned_case(case_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Case not found."}), 404
    # ↓ 读取来源分析。
    analysis_row = db.query("SELECT * FROM civics_analyses WHERE id = ?", (row.get("analysis_id"),), one=True)
    # ↓ 组装分析。
    analysis = _analysis_payload(analysis_row) if analysis_row else None
    # ↓ 组装案例。
    payload = _case_payload(row, analysis)
    # ↓ 附加来源分析摘要。
    if analysis:
        # ↓ 摘要。
        payload["analysis"] = {
            "id": analysis.get("analysis_id"),
            "title": analysis.get("document", {}).get("title", ""),
            "summary": analysis.get("summary", []),
            "entities": analysis.get("entities", [])[:8],
            "themes": analysis.get("themes", []),
            "timeline": analysis.get("timeline", []),
            "stats": analysis.get("stats", {}),
        }
    # ↓ 返回。
    return jsonify({"ok": True, "case": payload})


@bp.delete("/cases/<int:case_id>")
@login_required
def delete_case(case_id: int):
    """删除案例。"""
    # ↓ 校验归属。
    row = _owned_case(case_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Case not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM civics_cases WHERE id = ?", (case_id,))
    # ↓ 审计。
    db.write_audit("civics.delete_case", f"case={case_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/cases/<int:case_id>/export")
@login_required
def export_case(case_id: int):
    """导出案例：支持 Markdown / 纯文本 / JSON 三种格式。"""
    # ↓ 校验归属。
    row = _owned_case(case_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Case not found."}), 404
    # ↓ 解析叙事。
    narrative = _parse_json(row.get("narrative_json"), {})
    # ↓ 语言。
    locale = "zh" if request.args.get("locale") == "zh" else "en"
    # ↓ 格式。
    fmt = str(request.args.get("format", "md")).lower()
    # ↓ 文件名使用纯 ASCII，避免 HTTP 头出现非 ASCII 字符导致编码异常。
    filename = "civics_case_" + str(case_id) + (".json" if fmt == "json" else (".md" if fmt == "md" else ".txt"))
    # ↓ JSON 格式：直接返回叙事。
    if fmt == "json":
        # ↓ 响应。
        return Response(
            json.dumps(narrative, ensure_ascii=False, indent=2),
            mimetype="application/json",
            headers={"Content-Disposition": "attachment; filename=" + filename},
        )
    # ↓ 渲染文本。
    text = _render_case_text(narrative, locale)
    # ↓ 加 UTF-8 BOM，Windows 记事本打开中文不乱码。
    body = "\ufeff" + text
    # ↓ 审计导出动作。
    db.write_audit("civics.export_case", f"case={case_id} format={fmt} locale={locale}")
    # ↓ 返回附件。
    return Response(
        body,
        mimetype="text/markdown" if fmt == "md" else "text/plain",
        headers={"Content-Disposition": "attachment; filename=" + filename},
    )


# ------------------------------ 路由：主题知识与统计 ------------------------------

@bp.get("/themes")
@login_required
def theme_knowledge():
    """返回思政主题知识：每个主题关联的人物、事件、机构与示例文档。"""
    # ↓ 结果。
    items = []
    # ↓ 遍历主题。
    for theme in THEMES:
        # ↓ 主题 id。
        tid = theme.get("id")
        # ↓ 关联实体。
        linked = []
        # ↓ 遍历词条。
        for entity in GAZETTEER:
            # ↓ 主题匹配。
            if tid in entity.get("themes", []):
                # ↓ 加入实体摘要。
                linked.append({
                    "name": entity.get("name", ""),
                    "type": entity.get("type", "other"),
                    "role_en": entity.get("role_en", ""),
                    "role_zh": entity.get("role_zh", ""),
                    "summary_en": entity.get("summary_en", ""),
                    "summary_zh": entity.get("summary_zh", ""),
                    "years": entity.get("years", []),
                })
        # ↓ 关联示例文档。
        documents = []
        # ↓ 遍历示例文档。
        for doc in DOCUMENTS:
            # ↓ 文档主题包含当前主题。
            if tid in doc.get("themes", []):
                # ↓ 加入。
                documents.append({
                    "key": doc.get("key", ""),
                    "title_en": doc.get("title_en", ""),
                    "title_zh": doc.get("title_zh", ""),
                    "era_en": doc.get("era_en", ""),
                    "era_zh": doc.get("era_zh", ""),
                })
        # ↓ 组装。
        items.append({
            "id": tid,
            "name_en": theme.get("name_en", tid),
            "name_zh": theme.get("name_zh", tid),
            "tagline_en": theme.get("tagline_en", ""),
            "tagline_zh": theme.get("tagline_zh", ""),
            "description_en": theme.get("description_en", ""),
            "description_zh": theme.get("description_zh", ""),
            "keywords": theme.get("keywords", []),
            "color": theme.get("color", "#9A3412"),
            "order": theme.get("order", 99),
            "objective_en": theme.get("objective_en", ""),
            "objective_zh": theme.get("objective_zh", ""),
            "discussion": theme.get("discussion", []),
            "activity_en": theme.get("activity_en", ""),
            "activity_zh": theme.get("activity_zh", ""),
            "linked_entities": linked,
            "entity_count": len(linked),
            "documents": documents,
        })
    # ↓ 按人工顺序排序。
    items.sort(key=lambda row: row.get("order", 99))
    # ↓ 返回。
    return jsonify({"ok": True, "themes": items})


@bp.get("/stats")
@login_required
def stats():
    """返回使用统计：分析数、案例数、主题分布、高频实体与近期趋势。"""
    # ↓ 管理员可查看全局。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 分析记录查询。
    if show_all:
        # ↓ 全部。
        rows = db.query("SELECT * FROM civics_analyses ORDER BY id DESC LIMIT 500")
        # ↓ 案例数。
        case_count = db.query("SELECT COUNT(*) AS c FROM civics_cases", one=True)["c"]
        # ↓ 文档数。
        doc_count = db.query("SELECT COUNT(*) AS c FROM civics_documents", one=True)["c"]
    else:
        # ↓ 自己的。
        rows = db.query("SELECT * FROM civics_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 500", (g.user["id"],))
        # ↓ 案例数。
        case_count = db.query("SELECT COUNT(*) AS c FROM civics_cases WHERE user_id = ?", (g.user["id"],), one=True)[
            "c"]
        # ↓ 文档数。
        doc_count = db.query("SELECT COUNT(*) AS c FROM civics_documents WHERE user_id = ?", (g.user["id"],), one=True)[
            "c"]
    # ↓ 主题计数。
    theme_counter = Counter()
    # ↓ 实体计数。
    entity_counter = Counter()
    # ↓ 每日计数。
    day_counter = Counter()
    # ↓ 遍历分析。
    for row in rows:
        # ↓ 主题：只统计前三个主题，避免弱相关主题稀释分布。
        for theme in _parse_json(row.get("themes_json"), [])[:3]:
            # ↓ 有效主题才计数。
            if theme.get("id"):
                # ↓ 计数。
                theme_counter[theme.get("id")] += 1
        # ↓ 实体。
        for entity in _parse_json(row.get("entities_json"), []):
            # ↓ 名称。
            if entity.get("name"):
                # ↓ 计数。
                entity_counter[entity.get("name")] += 1
        # ↓ 日期。
        day = str(row.get("created_at", ""))[:10]
        # ↓ 有效日期才计数。
        if day:
            # ↓ 计数。
            day_counter[day] += 1
    # ↓ 主题分布：保证 5 个主题都出现，便于前端画图。
    by_theme = []
    # ↓ 遍历主题。
    for theme in THEMES:
        # ↓ 组装。
        by_theme.append({
            "id": theme.get("id"),
            "name_en": theme.get("name_en", ""),
            "name_zh": theme.get("name_zh", ""),
            "color": theme.get("color", "#9A3412"),
            "count": int(theme_counter.get(theme.get("id"), 0)),
        })
    # ↓ 高频实体。
    top_entities = [{"name": name, "count": count} for name, count in entity_counter.most_common(10)]
    # ↓ 近期趋势：按日期倒序取 7 天，再按时间正序返回。
    recent = [{"date": day, "count": count} for day, count in sorted(day_counter.items(), reverse=True)[:7]]
    # ↓ 反转成正序。
    recent.reverse()
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "analyses": len(rows),
            "cases": int(case_count or 0),
            "documents": int(doc_count or 0),
        },
        "by_theme": by_theme,
        "top_entities": top_entities,
        "recent": recent,
        "model": {
            "name": MODEL.get("name", "rule-based fallback"),
            "top1_accuracy": float(MODEL_METRICS.get("top1_accuracy", 0.0) or 0.0),
            "top2_recall": float(MODEL_METRICS.get("top2_recall", 0.0) or 0.0),
            "mrr": float(MODEL_METRICS.get("mrr", 0.0) or 0.0),
            "vocab_size": int(MODEL.get("vocab_size", 0) or 0),
        },
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
