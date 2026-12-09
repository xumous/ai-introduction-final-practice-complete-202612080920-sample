# -*- coding: utf-8 -*-
# ↑ UTF-8 编码：本文件包含中文注释、中文短语与中文错误提示。
"""
domain.py —— TravelLingo（多语言旅游翻译官）的业务后端。

核心能力：
1. 文本翻译：短语表精确匹配 → 礼貌词/标点/同义词归一化 → 模糊匹配 → 句级组合，
   每一步都用训练好的 N-gram 语言模型计算流畅度（平均对数概率、困惑度）；
2. 场景/意图识别：多项式朴素贝叶斯分类器 + 关键词提示；
3. 语音识别演示：上传 PCM WAV → 重采样/裁剪静音 → MFCC(26 维) → 与 128 个
   预计算模板做 DTW → 输出短语、模板相似度、距离与前 5 候选；
4. 短语本：按场景筛选、全文搜索（中文/拼音/英文/日文/韩文/标签）；
5. 对话历史、个人统计、模型卡片与管理端总览；
6. 所有写操作都带归属校验与审计日志。

诚实边界：
- 语音识别是“封闭集短语模板匹配”，不是通用语音识别器；
- 文本翻译由受控短语表驱动，自由句会明确返回“超出短语库”；
- 语音合成由浏览器 SpeechSynthesis 完成，可用音色取决于操作系统。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值。

import json  # ↑ 解析模型文件与历史详情。
import math  # ↑ 置信度、对数与困惑度计算。
import os  # ↑ 读取上传文件与示例音频。
import re  # ↑ 文本清洗与句子切分。
import unicodedata  # ↑ Unicode 规范化：全角/半角、去声调搜索。

import numpy as np  # ↑ 加载 ASR 模板矩阵。
from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由与请求对象。

from . import config, db  # ↑ 路径与数据层。
from .auth import login_required, admin_required  # ↑ 登录/管理员校验。
from .core import audio, nlp, textlm  # ↑ 音频前端、编辑距离、N-gram/朴素贝叶斯。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("travel_lingo", __name__, url_prefix="/api/domain")


# ------------------------------ 数据加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO/解析异常。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回默认值。
        return default


# ↓ 短语种子数据：即使模型缺失，短语本仍可用。
PHRASES = _load_json(os.path.join(config.SEED_DIR, "phrases.json"), [])
# ↓ 场景定义。
SCENARIOS = _load_json(os.path.join(config.SEED_DIR, "scenarios.json"), [])
# ↓ 翻译模型：短语表 + 两个 N-gram。
TRANSLATION_MODEL = _load_json(os.path.join(config.MODEL_DIR, "translation_model.json"), {})
# ↓ 意图模型。
INTENT_MODEL = _load_json(os.path.join(config.MODEL_DIR, "intent_model.json"), {})
# ↓ ASR 元信息（参数与评测指标）。
ASR_META = _load_json(os.path.join(config.MODEL_DIR, "asr_meta.json"), {})
# ↓ 翻译评测结果（由训练脚本阶段 B 写入）。
TRANSLATION_EVAL = _load_json(os.path.join(config.MODEL_DIR, "translation_eval.json"), {})
# ↓ 模型卡片汇总。
MODEL_CARD = _load_json(os.path.join(config.MODEL_DIR, "model_card.json"), {})

# ↓ 场景 id -> 场景定义。
SCENARIO_BY_ID = {s.get("id"): s for s in SCENARIOS if isinstance(s, dict)}
# ↓ 短语 id -> 短语。
PHRASE_BY_ID = {p.get("id"): p for p in PHRASES if isinstance(p, dict)}
# ↓ 若模型里有短语表，优先使用模型版本（训练时的快照，保证与指标一致）。
MODEL_PHRASES = TRANSLATION_MODEL.get("phrase_table") if isinstance(TRANSLATION_MODEL, dict) else None
# ↓ 实际用于翻译的短语表。
TABLE_PHRASES = MODEL_PHRASES if isinstance(MODEL_PHRASES, list) and MODEL_PHRASES else PHRASES
# ↓ 用模型短语表补齐 id 映射，避免种子与模型版本不一致。
PHRASE_BY_ID = {p.get("id"): p for p in TABLE_PHRASES if isinstance(p, dict)} or PHRASE_BY_ID


def _load_lm(payload: dict, key: str):
    """从翻译模型字典恢复 N-gram；缺失时返回 None，业务层自动降级。"""
    # ↓ 取出子字典。
    sub = payload.get(key) if isinstance(payload, dict) else None
    # ↓ 不存在。
    if not isinstance(sub, dict):
        return None
    # ↓ 恢复；损坏时返回 None。
    try:
        return textlm.NGramLM.from_dict(sub)
    except Exception:
        return None


# ↓ 英文词级三元模型。
EN_LM = _load_lm(TRANSLATION_MODEL, "lm_en")
# ↓ 中文汉字级三元模型。
ZH_LM = _load_lm(TRANSLATION_MODEL, "lm_zh")


def _load_intent(payload: dict):
    """恢复朴素贝叶斯场景分类器。"""
    # ↓ 没有类别说明模型未训练。
    if not isinstance(payload, dict) or not payload.get("classes"):
        return None
    # ↓ 恢复。
    try:
        return textlm.NaiveBayesText.from_dict(payload)
    except Exception:
        return None


# ↓ 场景分类器。
INTENT = _load_intent(INTENT_MODEL)

# ------------------------------ 文本归一化 ------------------------------

# ↓ 英文缩写展开表：把口语缩写统一成完整形式，减少未登录组合。
EN_CONTRACTIONS = {
    "i'm": "i am", "i've": "i have", "i'll": "i will", "i'd": "i would",
    "you're": "you are", "you've": "you have", "you'll": "you will", "you'd": "you would",
    "we're": "we are", "we've": "we have", "we'll": "we will", "we'd": "we would",
    "they're": "they are", "they've": "they have", "they'll": "they will", "they'd": "they would",
    "he's": "he is", "she's": "she is", "it's": "it is", "that's": "that is",
    "there's": "there is", "what's": "what is", "where's": "where is", "who's": "who is",
    "how's": "how is", "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "can't": "cannot", "couldn't": "could not", "wouldn't": "would not", "shouldn't": "should not",
    "won't": "will not", "haven't": "have not", "hasn't": "has not", "hadn't": "had not",
    "let's": "let us",
}
# ↓ 英文单词级同义词：把常见替代表达映射到短语表中的规范词。
EN_WORD_SYNONYMS = {
    "toilet": "restroom", "toilets": "restrooms", "bathroom": "restroom", "bathrooms": "restrooms",
    "washroom": "restroom", "washrooms": "restrooms",
    "metro": "subway", "underground": "subway",
    "cab": "taxi", "cabs": "taxis",
    "check": "bill",
    "invoice": "receipt",
    "bigger": "larger", "largest": "larger",
    "tinier": "smaller", "tiniest": "smaller",
    "drugstore": "pharmacy", "chemist": "pharmacy",
}
# ↓ 英文多词同义词：在切词前做短语替换。
EN_PHRASE_SYNONYMS = [
    ("less expensive", "cheaper"),
    ("more expensive", "cheaper"),
    ("how much does this cost", "how much is this"),
    ("how much do i pay", "how much is this"),
    ("i would like to order", "i would like to order"),
    ("would you please", "could you"),
    ("do you have a toilet", "do you have a restroom"),
]
# ↓ 中文同义词：在去标点前替换，统一到短语表用词。
ZH_SYNONYMS = [
    ("卫生间", "洗手间"),
    ("厕所", "洗手间"),
    ("的士", "出租车"),
    ("什么价格", "多少钱"),
    ("能", "可以"),
    ("大夫", "医生"),
    ("诊所", "医院"),
]
# ↓ 英文礼貌前缀：从长到短匹配，避免 "could" 抢先于 "could you please"。
EN_POLITE_PREFIXES = [
    "could you please", "would you please", "excuse me", "i would like to",
    "i want to", "i need to", "could you", "can you", "would you",
    "may i", "hello", "please", "sorry", "hi",
]
# ↓ 英文礼貌后缀。
EN_POLITE_SUFFIXES = ["thank you very much", "thank you", "thanks", "please"]
# ↓ 中文礼貌前缀。
ZH_POLITE_PREFIXES = ["不好意思", "打扰一下", "麻烦您", "麻烦你", "请问", "劳驾", "您好", "你好", "麻烦", "请"]
# ↓ 中文礼貌后缀。
ZH_POLITE_SUFFIXES = ["非常感谢", "谢谢你", "谢谢您", "谢谢", "多谢", "好吗", "可以吗", "行吗", "麻烦你了"]
# ↓ 英文词匹配正则：字母/数字/撇号。
_EN_TOKEN_RE = re.compile(r"[a-z]+(?:'[a-z]+)?")
# ↓ 只保留汉字与数字。
_ZH_KEEP_RE = re.compile(r"[\u4e00-\u9fff0-9]")


def normalize_en(text: str) -> str:
    """英文归一化：NFKC → 小写 → 多词同义 → 缩写展开 → 去标点 → 单词同义 → 压缩空格。"""
    # ↓ 空值防御。
    raw = "" if text is None else str(text)
    # ↓ NFKC + 小写。
    raw = unicodedata.normalize("NFKC", raw).lower()
    # ↓ 多词同义替换（先长后短由列表顺序保证）。
    for old, new in EN_PHRASE_SYNONYMS:
        # ↓ 用词边界替换，避免误伤子串。
        raw = re.sub(r"\b" + re.escape(old) + r"\b", new, raw)
    # ↓ 缩写展开：只对完整单词/缩写替换。
    raw = _EN_TOKEN_RE.sub(lambda m: EN_CONTRACTIONS.get(m.group(0), m.group(0)), raw)
    # ↓ 去掉标点，只保留字母数字。
    raw = re.sub(r"[^a-z0-9\s]", " ", raw)
    # ↓ 单词同义映射。
    words = [EN_WORD_SYNONYMS.get(word, word) for word in raw.split()]
    # ↓ 合并空格。
    return " ".join(words).strip()


def normalize_zh(text: str) -> str:
    """中文归一化：NFKC → 去空白 → 同义词 → 只保留汉字/数字。"""
    # ↓ 空值防御。
    raw = "" if text is None else str(text)
    # ↓ NFKC。
    raw = unicodedata.normalize("NFKC", raw)
    # ↓ 去掉所有空白。
    raw = re.sub(r"\s+", "", raw)
    # ↓ 同义词替换。
    for old, new in ZH_SYNONYMS:
        # ↓ 直接替换即可（中文无词边界）。
        raw = raw.replace(old, new)
    # ↓ 只保留汉字与数字。
    raw = "".join(_ZH_KEEP_RE.findall(raw))
    # ↓ 返回。
    return raw


def _strip_politeness(text: str, lang: str) -> str:
    """反复剥离礼貌前后缀，返回“核心句”。

    为什么需要：同一句“请问洗手间在哪里”与“洗手间在哪里”语义相同，
    但字面不同；剥离礼貌词后可以稳定命中同一条短语。
    """
    # ↓ 选择语言对应的前后缀表。
    prefixes = EN_POLITE_PREFIXES if lang == "en" else ZH_POLITE_PREFIXES
    # ↓ 后缀表。
    suffixes = EN_POLITE_SUFFIXES if lang == "en" else ZH_POLITE_SUFFIXES
    # ↓ 当前文本。
    current = text
    # ↓ 最多剥离 3 轮，避免把整句剥空。
    for _ in range(3):
        # ↓ 本轮是否变化。
        changed = False
        # ↓ 前缀（已按长度降序）。
        for prefix in prefixes:
            # ↓ 命中且剩余部分足够长。
            if current.startswith(prefix) and len(current) > len(prefix) + 1:
                # ↓ 剥离。
                current = current[len(prefix):].strip()
                # ↓ 标记。
                changed = True
                # ↓ 重新开始下一轮。
                break
        # ↓ 后缀。
        for suffix in suffixes:
            # ↓ 命中且剩余部分足够长。
            if current.endswith(suffix) and len(current) > len(suffix) + 1:
                # ↓ 剥离。
                current = current[:-len(suffix)].strip()
                # ↓ 标记。
                changed = True
                # ↓ 重新开始。
                break
        # ↓ 没有变化则结束。
        if not changed:
            break
    # ↓ 返回核心句。
    return current


# ------------------------------ 索引构建 ------------------------------

def _build_index(lang: str):
    """为一组短语构建三层索引：原句、核心句、核心句列表。

    返回值：
    - direct: 归一化原句 -> 短语；
    - core: 归一化核心句 -> 短语（仅当核心句唯一）；
    - core_list: 核心句 -> 短语列表（用于检测歧义）。
    """
    # ↓ 原句索引。
    direct = {}
    # ↓ 核心句列表。
    core_list = {}
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 原文。
        text = phrase.get("zh" if lang == "zh" else "en", "")
        # ↓ 归一化。
        norm = normalize_zh(text) if lang == "zh" else normalize_en(text)
        # ↓ 空值跳过。
        if not norm:
            continue
        # ↓ 原句索引：重复时保留先出现的短语。
        direct.setdefault(norm, phrase)
        # ↓ 核心句。
        core = _strip_politeness(norm, lang)
        # ↓ 记录到列表。
        if core:
            core_list.setdefault(core, []).append(phrase)
    # ↓ 唯一核心句索引。
    core = {}
    # ↓ 遍历。
    for key, items in core_list.items():
        # ↓ 只有一个短语才安全使用。
        if len(items) == 1:
            core[key] = items[0]
        else:
            # ↓ 多个短语但译文完全相同也算唯一。
            targets = {item.get("en" if lang == "zh" else "zh") for item in items}
            if len(targets) == 1:
                core[key] = items[0]
    # ↓ 返回。
    return direct, core, core_list


# ↓ 中文索引。
ZH_DIRECT, ZH_CORE, ZH_CORE_LIST = _build_index("zh")
# ↓ 英文索引。
EN_DIRECT, EN_CORE, EN_CORE_LIST = _build_index("en")


def _similarity(a: str, b: str, lang: str) -> float:
    """文本相似度：中文用编辑距离比例；英文混合编辑距离与词集合 Jaccard。"""
    # ↓ 空串。
    if not a or not b:
        return 0.0
    # ↓ 最长长度。
    longest = max(len(a), len(b))
    # ↓ 编辑距离比例。
    edit = 1.0 - nlp.levenshtein(a, b) / float(longest)
    # ↓ 中文直接返回编辑比例。
    if lang == "zh":
        return round(edit, 4)
    # ↓ 英文词集合。
    set_a = set(a.split())
    # ↓ 另一侧词集合。
    set_b = set(b.split())
    # ↓ Jaccard。
    jaccard = len(set_a & set_b) / max(1, len(set_a | set_b))
    # ↓ 加权融合：编辑距离占 0.55，词集合占 0.45。
    return round(0.55 * edit + 0.45 * jaccard, 4)


def _nearest(text: str, lang: str, top_k: int = 3) -> list[dict]:
    """返回最相近的短语建议（用于“未命中”时的可解释反馈）。"""
    # ↓ 归一化输入。
    norm = normalize_zh(text) if lang == "zh" else normalize_en(text)
    # ↓ 空输入。
    if not norm:
        return []
    # ↓ 候选。
    scored = []
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 原文。
        target = phrase.get("zh" if lang == "zh" else "en", "")
        # ↓ 归一化。
        other = normalize_zh(target) if lang == "zh" else normalize_en(target)
        # ↓ 相似度。
        score = _similarity(norm, other, lang)
        # ↓ 保存。
        scored.append((score, phrase))
    # ↓ 排序。
    scored.sort(key=lambda item: -item[0])
    # ↓ 取前 top_k。
    result = []
    # ↓ 组装。
    for score, phrase in scored[:top_k]:
        # ↓ 只返回正相似度，避免误导。
        if score <= 0:
            continue
        # ↓ 追加。
        result.append({"id": phrase.get("id"), "zh": phrase.get("zh"), "en": phrase.get("en"),
                       "scenario": phrase.get("scenario"), "score": score})
    # ↓ 返回。
    return result


# ------------------------------ 场景识别 ------------------------------

def scenario_payload(scenario_id: str) -> dict:
    """把场景 id 转成前端可展示的对象（标签、颜色、图标）。"""
    # ↓ 查表。
    item = SCENARIO_BY_ID.get(scenario_id) or {}
    # ↓ 返回。
    return {
        "id": scenario_id or "",
        "label": item.get("label") or {"en": scenario_id or "unknown", "zh": scenario_id or "未知"},
        "color": item.get("color", "#0891B2"),
        "icon": item.get("icon", "book"),
    }


def _keyword_hits(text: str) -> dict:
    """统计每个场景在文本中命中的关键词数量。

    关键词来自 data_seed/scenarios.json，既用于规则兜底，也作为朴素贝叶斯的
    “先验提示”参与混合打分；它让模型在数据稀疏时仍能抓住“医院/地铁/菜单”等强信号。
    """
    # ↓ 小写文本用于英文匹配。
    low = (text or "").lower()
    # ↓ 结果。
    hits = {}
    # ↓ 逐场景。
    for scenario in SCENARIOS:
        # ↓ 场景 id。
        sid = scenario.get("id", "")
        # ↓ 计数。
        count = 0
        # ↓ 逐关键词。
        for keyword in scenario.get("keywords", []):
            # ↓ 空关键词跳过。
            if not keyword:
                continue
            # ↓ 中文直接包含，英文忽略大小写。
            if keyword in text or keyword.lower() in low:
                # ↓ 累加。
                count += 1
        # ↓ 保存。
        hits[sid] = count
    # ↓ 返回。
    return hits


def detect_scenario(text: str) -> dict:
    """识别输入属于点餐/问路/购物/紧急中的哪一类。

    采用“朴素贝叶斯对数似然 + 关键词命中数 × 权重”的混合打分：
    - 朴素贝叶斯学习 token 搭配，负责细粒度区分；
    - 关键词层提供可解释的强信号，缓解小语料下关键 token 被留出导致的偏差。
    """
    # ↓ 空文本。
    if not (text or "").strip():
        return {"id": "", "label": {"en": "Unknown", "zh": "未知"}, "confidence": 0.0,
                "probabilities": {}, "keywords": [], "method": "empty"}
    # ↓ 关键词命中。
    hits = _keyword_hits(text)
    # ↓ 概率表。
    probabilities = {}
    # ↓ 分类方式。
    method = "hybrid-nb-keyword"
    # ↓ 分类器存在则使用混合打分。
    if INTENT is not None:
        # ↓ 朴素贝叶斯概率。
        nb_probs = INTENT.predict_proba(text)
        # ↓ 关键词权重（训练时保存，默认 5.0）。
        weight = float(INTENT_MODEL.get("keyword_weight", 5.0) or 5.0)
        # ↓ 混合分数：对概率取对数，再叠加关键词命中。
        scores = {}
        # ↓ 逐类别。
        for cid, prob in nb_probs.items():
            # ↓ 概率下限保护。
            scores[cid] = math.log(max(prob, 1e-9)) + weight * float(hits.get(cid, 0))
        # ↓ softmax 归一化。
        values = textlm.softmax([scores[c] for c in scores])
        # ↓ 组装并四舍五入。
        probabilities = {cid: round(v, 4) for cid, v in zip(scores.keys(), values)}
    # ↓ 降级：纯关键词计数。
    if not probabilities:
        # ↓ 方式。
        method = "keyword-fallback"
        # ↓ 加 0.5 的平滑，避免全 0 时无法排序。
        total = sum(hits.values()) + 0.5 * max(1, len(hits))
        # ↓ 归一化。
        probabilities = {cid: round((count + 0.5) / total, 4) for cid, count in hits.items()}
    # ↓ 最高类别。
    top_id = max(probabilities, key=probabilities.get) if probabilities else ""
    # ↓ 置信度。
    confidence = float(probabilities.get(top_id, 0.0)) if top_id else 0.0
    # ↓ 命中的场景关键词：只展示最高类别的前 8 个，避免界面过长。
    found = []
    # ↓ 小写文本。
    low_text = (text or "").lower()
    # ↓ 查对应场景关键词。
    scenario_def = SCENARIO_BY_ID.get(top_id) or {}
    # ↓ 逐关键词。
    for keyword in scenario_def.get("keywords", []):
        # ↓ 中文直接包含，英文忽略大小写。
        if keyword and (keyword in text or keyword.lower() in low_text):
            # ↓ 去重加入。
            if keyword not in found:
                found.append(keyword)
        # ↓ 达到 8 个就停止。
        if len(found) >= 8:
            break
    # ↓ 若没有命中任何场景关键词，就保持空列表：
    #   分类器学到的 token 是“模型内部权重”，并不是输入中真实出现的词，
    #   把它们冒充“命中关键词”会误导用户；模型词表可在“方法/关于”页面单独查看。
    # ↓ 排序后的概率（便于前端展示）。
    sorted_probs = dict(sorted(probabilities.items(), key=lambda kv: -kv[1]))
    # ↓ 返回。
    return {
        "id": top_id,
        "label": (SCENARIO_BY_ID.get(top_id) or {}).get("label") or {"en": top_id, "zh": top_id},
        "confidence": round(confidence, 4),
        "probabilities": sorted_probs,
        "keywords": found,
        "keyword_hits": hits,
        "method": method,
    }


# ------------------------------ 文本翻译 ------------------------------

def _make_candidate(phrase: dict, confidence: float, method: str, target_lang: str) -> dict:
    """构造一个翻译候选，按目标语言选择英文或中文译文。

    为什么必须显式传目标语言：同一短语表同时支持中→英与英→中，
    如果固定取 en 字段，英→中方向会错误地返回英文原文。
    """
    # ↓ 目标字段。
    key = "en" if target_lang == "en" else "zh"
    # ↓ 返回候选结构。
    return {
        "phrase": phrase,
        "target_text": (phrase.get(key) if phrase else "") or "",
        "confidence": round(float(confidence), 4),
        "method": method,
    }


def _translate_single(text: str, direction: str) -> dict:
    """翻译单个句子片段，返回候选或未命中信息。

    这是翻译流水线的核心：
    1. 归一化；
    2. 原句精确匹配；
    3. 核心句（剥离礼貌词）精确匹配；
    4. 原句/核心句模糊匹配；
    5. 全部失败则返回未命中与最近建议。
    """
    # ↓ 源语言。
    src_lang = "zh" if direction == "zh-en" else "en"
    # ↓ 目标语言。
    tgt_lang = "en" if direction == "zh-en" else "zh"
    # ↓ 归一化。
    norm = normalize_zh(text) if src_lang == "zh" else normalize_en(text)
    # ↓ 空文本。
    if not norm:
        return {"candidate": None, "nearest": [], "normalized": ""}
    # ↓ 选择索引。
    direct = ZH_DIRECT if src_lang == "zh" else EN_DIRECT
    # ↓ 核心索引。
    core_index = ZH_CORE if src_lang == "zh" else EN_CORE
    # ↓ 1) 原句精确匹配。
    if norm in direct:
        # ↓ 返回高置信候选。
        return {"candidate": _make_candidate(direct[norm], 0.995, "phrase-table", tgt_lang),
                "nearest": [], "normalized": norm}
    # ↓ 2) 核心句匹配。
    core = _strip_politeness(norm, src_lang)
    # ↓ 命中核心索引。
    if core in core_index:
        # ↓ 置信度略低于原句精确匹配。
        return {"candidate": _make_candidate(core_index[core], 0.94, "polite-normalized", tgt_lang),
                "nearest": [], "normalized": norm}
    # ↓ 3) 模糊匹配：同时比较原句与核心句。
    best_score = 0.0
    # ↓ 最佳短语。
    best_phrase = None
    # ↓ 最佳匹配方式。
    best_method = "fuzzy-phrase"
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 原文。
        source = phrase.get("zh" if src_lang == "zh" else "en", "")
        # ↓ 归一化。
        other = normalize_zh(source) if src_lang == "zh" else normalize_en(source)
        # ↓ 原句相似度。
        score = _similarity(norm, other, src_lang)
        # ↓ 核心句相似度。
        other_core = _strip_politeness(other, src_lang)
        # ↓ 核心相似度。
        core_score = _similarity(core, other_core, src_lang)
        # ↓ 取较大者；核心匹配时方法名不同。
        if core_score > score:
            # ↓ 记录核心分。
            score = core_score
            # ↓ 方法。
            method = "fuzzy-core"
        else:
            # ↓ 方法。
            method = "fuzzy-phrase"
        # ↓ 更新最优。
        if score > best_score:
            # ↓ 保存分数。
            best_score = score
            # ↓ 保存短语。
            best_phrase = phrase
            # ↓ 保存方法。
            best_method = method
    # ↓ 阈值：中文 0.70，英文 0.76（英文词序变化更常见，阈值略高防止误配）。
    threshold = 0.70 if src_lang == "zh" else 0.76
    # ↓ 达到阈值。
    if best_phrase is not None and best_score >= threshold:
        # ↓ 把相似度映射到 0.55~0.93 的置信区间。
        confidence = 0.55 + 0.38 * (best_score - threshold) / max(1e-6, 1.0 - threshold)
        # ↓ 返回候选。
        return {"candidate": _make_candidate(best_phrase, confidence, best_method, tgt_lang),
                "nearest": _nearest(text, src_lang, 3), "normalized": norm}
    # ↓ 未命中：返回最近建议。
    return {"candidate": None, "nearest": _nearest(text, src_lang, 3), "normalized": norm}


def _split_sentences(text: str) -> list[str]:
    """按中英文句末标点切分，用于“多句组合翻译”。"""
    # ↓ 用正则切分；保留非空片段。
    parts = [part.strip() for part in re.split(r"[。！？!?;；\n]+", text or "") if part.strip()]
    # ↓ 返回。
    return parts


def translate_text(text: str, direction: str = "zh-en") -> dict:
    """纯函数翻译入口：不读写数据库，便于训练脚本回放与单元测试。"""
    # ↓ 规范化方向。
    direction = "en-zh" if str(direction).lower() in ("en-zh", "en2zh", "en→zh") else "zh-en"
    # ↓ 源语言。
    src_lang = "zh" if direction == "zh-en" else "en"
    # ↓ 目标语言。
    tgt_lang = "en" if direction == "zh-en" else "zh"
    # ↓ 原文去空格并限长。
    raw = (text or "").strip()[:500]
    # ↓ 场景识别。
    intent = detect_scenario(raw)
    # ↓ 默认结果骨架。
    result = {
        "direction": direction,
        "source_lang": src_lang,
        "target_lang": tgt_lang,
        "source_text": raw,
        "target_text": "",
        "source_pinyin": "",
        "target_pinyin": "",
        "scenario": scenario_payload(intent.get("id") or ""),
        "intent": intent,
        "confidence": 0.0,
        "method": "out-of-domain",
        "matched_phrase_id": "",
        "resolved": False,
        "nearest": [],
        "ngram": None,
        "limitations": "Phrase-level translation over a curated travel phrase table; free-form sentences are reported as out of domain.",
    }
    # ↓ 空输入直接返回。
    if not raw:
        return result
    # ↓ 候选列表（多个句子片段时会有多个）。
    candidates = []
    # ↓ 切句。
    segments = _split_sentences(raw)
    # ↓ 单句：直接翻译。
    if len(segments) <= 1:
        # ↓ 翻译。
        single = _translate_single(raw, direction)
        # ↓ 命中。
        if single["candidate"]:
            # ↓ 追加候选。
            candidates.append(single["candidate"])
        # ↓ 记录最近建议。
        result["nearest"] = single["nearest"]
    else:
        # ↓ 多句：逐句翻译，要求全部命中才组合。
        segment_results = []
        # ↓ 逐句。
        for segment in segments:
            # ↓ 翻译。
            segment_results.append(_translate_single(segment, direction))
        # ↓ 全部命中。
        if all(item["candidate"] for item in segment_results):
            # ↓ 逐句译文。
            targets = [item["candidate"]["target_text"] for item in segment_results]
            # ↓ 连接符：中文用逗号，英文用空格。
            separator = "，" if tgt_lang == "zh" else " "
            # ↓ 组合译文。
            composed = separator.join(targets)
            # ↓ 最低置信度。
            min_conf = min(item["candidate"]["confidence"] for item in segment_results)
            # ↓ 追加组合候选。
            candidates.append({
                "phrase": None,
                "target_text": composed,
                "confidence": round(min_conf * 0.95, 4),
                "method": "composed-sentences",
                "segments": [item["candidate"]["phrase"] for item in segment_results],
            })
            # ↓ 记录第一句最近建议。
            result["nearest"] = segment_results[0]["nearest"]
        else:
            # ↓ 有片段未命中：整体按单句再试一次，并记录最近建议。
            single = _translate_single(raw, direction)
            # ↓ 命中。
            if single["candidate"]:
                # ↓ 追加。
                candidates.append(single["candidate"])
            # ↓ 最近建议。
            result["nearest"] = single["nearest"]
    # ↓ 没有任何候选：明确返回未命中。
    if not candidates:
        # ↓ 用最近建议的最高分给出一个很低的置信度（仅用于排序/展示，不代表翻译成功）。
        top_score = result["nearest"][0]["score"] if result["nearest"] else 0.0
        # ↓ 置信度。
        result["confidence"] = round(min(0.35, top_score * 0.4), 4)
        # ↓ 未命中标记。
        result["method"] = "out-of-domain"
        # ↓ 返回。
        return result
    # ↓ 选择最佳候选：先比置信度，再比 N-gram 流畅度。
    scored = []
    # ↓ 对应的 LM。
    lm = EN_LM if tgt_lang == "en" else ZH_LM
    # ↓ 逐候选。
    for candidate in candidates:
        # ↓ 目标文本。
        target = candidate["target_text"]
        # ↓ N-gram 打分。
        score = lm.sentence_logprob(target) if (lm and target) else None
        # ↓ 流畅度（平均对数概率；缺失按 -10 处理，避免影响排序太多）。
        fluency = score["avg_logprob"] if score else -10.0
        # ↓ 保存。
        scored.append((candidate["confidence"], fluency, candidate, score))
    # ↓ 排序：置信度优先，流畅度次之。
    scored.sort(key=lambda item: (-item[0], -item[1]))
    # ↓ 最佳候选。
    best_conf, _, best, best_ngram = scored[0]
    # ↓ 目标文本。
    target_text = best["target_text"]
    # ↓ 命中短语。
    phrase = best.get("phrase")
    # ↓ 组合候选的短语可能是 None。
    phrase_id = phrase.get("id") if phrase else ""
    # ↓ 目标语言为中文时，pinyin 来自命中的短语。
    target_pinyin = phrase.get("pinyin", "") if (phrase and tgt_lang == "zh") else ""
    # ↓ 源语言为中文时，pinyin 来自命中的短语。
    source_pinyin = phrase.get("pinyin", "") if (phrase and src_lang == "zh") else ""
    # ↓ 组合候选：拼接各片段 pinyin。
    if not phrase and best.get("segments"):
        # ↓ 中文源拼音。
        if src_lang == "zh":
            source_pinyin = " ".join(seg.get("pinyin", "") for seg in best["segments"] if seg)
        # ↓ 中文目标拼音。
        if tgt_lang == "zh":
            target_pinyin = " ".join(seg.get("pinyin", "") for seg in best["segments"] if seg)
    # ↓ 场景：命中短语时以短语场景为准，否则用分类器结果。
    scenario_id = phrase.get("scenario") if phrase else (intent.get("id") or "")
    # ↓ 组装结果。
    result.update({
        "target_text": target_text,
        "source_pinyin": source_pinyin,
        "target_pinyin": target_pinyin,
        "scenario": scenario_payload(scenario_id),
        "confidence": round(float(best_conf), 4),
        "method": best["method"],
        "matched_phrase_id": phrase_id or "",
        "resolved": True,
        "ngram": ({"avg_logprob": best_ngram["avg_logprob"], "perplexity": best_ngram["perplexity"],
                   "tokens": best_ngram["tokens"],
                   "model": "English word trigram" if tgt_lang == "en" else "Chinese character trigram"} if best_ngram else None),
    })
    # ↓ 返回。
    return result


# ------------------------------ ASR ------------------------------

# ↓ 模板缓存：第一次识别时加载，之后复用，避免每个请求都读 3 MB 文件。
_TEMPLATE_CACHE: dict | None = None


def _load_templates() -> dict | None:
    """加载 asr_templates.npz；文件缺失时返回 None。"""
    # ↓ 已缓存。
    global _TEMPLATE_CACHE
    # ↓ 命中缓存。
    if _TEMPLATE_CACHE is not None:
        return _TEMPLATE_CACHE
    # ↓ 路径。
    path = os.path.join(config.MODEL_DIR, "asr_templates.npz")
    # ↓ 文件不存在。
    if not os.path.isfile(path):
        return None
    # ↓ 读取 npz；allow_pickle=False 保证安全（只含数字与字符串数组）。
    try:
        with np.load(path, allow_pickle=False) as data:
            # ↓ 复制到内存，关闭文件句柄后仍可使用。
            cache = {
                "features": np.array(data["features"], dtype=np.float32),
                "lengths": np.array(data["lengths"], dtype=np.int32),
                "phrase_ids": [str(x) for x in data["phrase_ids"].tolist()],
                "speeds": np.array(data["speeds"], dtype=np.float32),
                "pitches": np.array(data["pitches"], dtype=np.float32),
            }
    except Exception:
        # ↓ 损坏时返回 None，让接口给出明确错误。
        return None
    # ↓ 缓存。
    _TEMPLATE_CACHE = cache
    # ↓ 返回。
    return cache


def _rank_phrases(distances: dict, top_k: int = 5) -> tuple[list[dict], float]:
    """把“短语 -> 最小 DTW 距离”排序，并计算相对置信度。

    置信度仅表示“在候选模板之间的相对可能性”，不是校准后的识别概率；
    界面必须同时展示距离，并说明这是短语级模板匹配。
    """
    # ↓ 距离升序。
    ranking = sorted(distances.items(), key=lambda item: item[1])
    # ↓ 空。
    if not ranking:
        return [], 0.0
    # ↓ 取前 top_k。
    top = ranking[:top_k]
    # ↓ 距离列表。
    raw = [d for _, d in top]
    # ↓ 最优距离。
    best = raw[0]
    # ↓ 自适应温度：候选之间差距越大，分布越尖锐。
    spread = (max(raw) - min(raw)) if len(raw) > 1 else 0.0
    # ↓ 温度下限 0.008，避免除零。
    temperature = max(0.008, spread / 4.0)
    # ↓ softmax(-distance/T)，以最优为基准。
    exps = [math.exp(-(d - best) / temperature) for d in raw]
    # ↓ 归一化。
    total = sum(exps) or 1.0
    # ↓ 组装候选。
    items = []
    # ↓ 逐候选。
    for (phrase_id, distance), weight in zip(top, exps):
        # ↓ 短语。
        phrase = PHRASE_BY_ID.get(phrase_id) or {}
        # ↓ 追加。
        items.append({
            "phrase_id": phrase_id,
            "zh": phrase.get("zh", ""),
            "pinyin": phrase.get("pinyin", ""),
            "en": phrase.get("en", ""),
            "ja": phrase.get("ja", ""),
            "ko": phrase.get("ko", ""),
            "scenario": scenario_payload(phrase.get("scenario", "")),
            "distance": round(float(distance), 4),
            "confidence": round(float(weight / total), 4),
        })
    # ↓ 返回候选与最优距离。
    return items, float(best)


def recognize_file(path: str, top_k: int = 5) -> dict:
    """对 WAV 文件执行短语级识别，返回识别结果、候选与音频信息。

    步骤：
    1. wave 解码（仅 PCM）；
    2. 重采样到 16 kHz、裁静音；
    3. 26 维 MFCC（13 静态 + 13 delta，CMVN）；
    4. 与每个模板做 DTW，按短语取最小距离；
    5. 排序、计算相对置信度、给出低置信警告。
    """
    # ↓ 模板。
    templates = _load_templates()
    # ↓ 未训练。
    if templates is None:
        raise RuntimeError("ASR templates are missing. Run ml/train_translator.py first.")
    # ↓ 读取 WAV。
    samples, sr = audio.read_wav(path)
    # ↓ 时长。
    duration = len(samples) / float(sr) if sr else 0.0
    # ↓ 太短直接拒绝。
    if duration < 0.2:
        raise ValueError("The audio is shorter than 0.2 seconds.")
    # ↓ 特征。
    query = audio.prepare_features(samples, sr)
    # ↓ 少于 5 帧无法对齐。
    if query.shape[0] < 5:
        raise ValueError("The audio is too short to extract MFCC frames.")
    # ↓ 每个短语的最小距离。
    best: dict[str, float] = {}
    # ↓ 多维特征。
    features = templates["features"]
    # ↓ 长度。
    lengths = templates["lengths"]
    # ↓ 逐模板。
    for index in range(features.shape[0]):
        # ↓ 取有效帧。
        ref = features[index, :int(lengths[index]), :]
        # ↓ 维度必须一致。
        if ref.shape[1] != query.shape[1]:
            continue
        # ↓ DTW。
        distance = audio.dtw_distance(query, ref)
        # ↓ 短语 id。
        pid = templates["phrase_ids"][index]
        # ↓ 取最小。
        if pid not in best or distance < best[pid]:
            best[pid] = distance
    # ↓ 排序。
    candidates, best_distance = _rank_phrases(best, top_k=max(1, min(10, int(top_k))))
    # ↓ 没有任何候选。
    if not candidates:
        raise RuntimeError("No ASR templates could be matched.")
    # ↓ 最佳候选。
    top = candidates[0]
    # ↓ 最佳短语。
    phrase = PHRASE_BY_ID.get(top["phrase_id"]) or {}
    # ↓ 绝对质量：把距离映射到 0~1（仅为展示，不是概率）。
    quality = max(0.0, 1.0 - min(1.0, best_distance / 1.2))
    # ↓ 低置信判断：相对置信度低，或距离明显高于训练时的正确均值。
    mean_correct = float((ASR_META.get("evaluation") or {}).get("mean_distance_correct") or 0.0)
    # ↓ 阈值。
    low_confidence = bool(top["confidence"] < 0.30 or (mean_correct > 0 and best_distance > mean_correct * 2.2))
    # ↓ 返回结构化结果。
    return {
        "phrase": phrase,
        "phrase_id": top["phrase_id"],
        "candidates": candidates,
        "distance": round(best_distance, 4),
        "confidence": top["confidence"],
        "quality": round(quality, 4),
        "low_confidence": low_confidence,
        "duration": round(duration, 3),
        "sample_rate": int(sr),
        "frames": int(query.shape[0]),
        "templates": int(features.shape[0]),
    }


def _save_conversation(via: str, result: dict, asr_confidence: float = 0.0,
                       detail: dict | None = None, user_id: int | None = None) -> int:
    """把一次翻译写入对话历史，返回新记录 id。"""
    # ↓ 当前用户 id。
    uid = int(user_id if user_id is not None else g.user["id"])
    # ↓ 场景 id。
    scenario = (result.get("scenario") or {}).get("id", "")
    # ↓ 插入。
    new_id = db.execute(
        "INSERT INTO tl_conversations(user_id, via, direction, source_lang, target_lang, source_text, target_text, "
        "source_pinyin, target_pinyin, scenario, confidence, method, phrase_id, asr_confidence, resolved, detail_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, via, result.get("direction", ""), result.get("source_lang", ""), result.get("target_lang", ""),
         result.get("source_text", ""), result.get("target_text", ""), result.get("source_pinyin", ""),
         result.get("target_pinyin", ""), scenario, float(result.get("confidence", 0.0)),
         result.get("method", ""), result.get("matched_phrase_id", ""), float(asr_confidence),
         1 if result.get("resolved") else 0,
         json.dumps(detail or {"nearest": result.get("nearest", []), "ngram": result.get("ngram")}, ensure_ascii=False),
         db.now_iso()),
    )
    # ↓ 返回。
    return new_id


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表结构：对话与语音事件。
SCHEMA = """
         -- ↓ 对话历史：一条记录对应一次文本翻译或语音识别。
         CREATE TABLE IF NOT EXISTS tl_conversations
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
             via
             TEXT
             NOT
             NULL
             DEFAULT
             'text',        -- 来源：text / voice / demo
             direction
             TEXT
             NOT
             NULL
             DEFAULT
             'zh-en',       -- 翻译方向
             source_lang
             TEXT
             NOT
             NULL
             DEFAULT
             'zh',          -- 源语言
             target_lang
             TEXT
             NOT
             NULL
             DEFAULT
             'en',          -- 目标语言
             source_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原文
             target_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 译文
             source_pinyin
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原文拼音（中文时）
             target_pinyin
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 译文拼音（中文时）
             scenario
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 场景 id
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 翻译置信度
             method
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- phrase-table / fuzzy / composed / out-of-domain
             phrase_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 命中的短语 id
             asr_confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 语音识别的相对置信度
             resolved
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 是否成功翻译
             detail_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 候选、N-gram、ASR 详情
             created_at
             TEXT
             NOT
             NULL           -- UTC 时间
         );
-- ↓ 语音识别事件：用于统计与审计。
         CREATE TABLE IF NOT EXISTS tl_asr_events
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 用户
             stored_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 上传文件名 / 示例文件名
             phrase_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 识别到的短语
             distance
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 最佳 DTW 距离
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 相对置信度
             duration
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 音频时长（秒）
             sample_rate
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 原始采样率
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'upload',      -- upload / demo
             created_at
             TEXT
             NOT
             NULL           -- 时间
         );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_tl_conv_user ON tl_conversations(user_id, id DESC);
-- ↓ 按场景统计。
         CREATE INDEX IF NOT EXISTS idx_tl_conv_scenario ON tl_conversations(scenario);
-- ↓ 按用户查询语音事件。
         CREATE INDEX IF NOT EXISTS idx_tl_asr_user ON tl_asr_events(user_id, id DESC); \
         """


def seed(conn) -> None:
    """幂等创建业务表并写入演示数据（仅在表为空时）。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 已有数据则直接返回。
    count = conn.execute("SELECT COUNT(*) FROM tl_conversations").fetchone()[0]
    # ↓ 非空。
    if count:
        return
    # ↓ 找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到则只建表。
    if not demo:
        return
    # ↓ 用户 id。
    uid = int(demo[0])
    # ↓ 演示 1：文本翻译“这道菜辣吗？”
    phrase = PHRASE_BY_ID.get("ord_04") or {}
    # ↓ 详情。
    detail = {
        "nearest": [],
        "ngram": {"avg_logprob": -1.83, "perplexity": 6.24, "tokens": 11, "model": "English word trigram"},
        "demo": True,
    }
    # ↓ 插入。
    conn.execute(
        "INSERT INTO tl_conversations(user_id, via, direction, source_lang, target_lang, source_text, target_text, "
        "source_pinyin, target_pinyin, scenario, confidence, method, phrase_id, asr_confidence, resolved, detail_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, "text", "zh-en", "zh", "en", phrase.get("zh", "这道菜辣吗？"), phrase.get("en", "Is this dish spicy?"),
         phrase.get("pinyin", ""), "", "ordering", 0.995, "phrase-table", "ord_04", 0.0, 1,
         json.dumps(detail, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 演示 2：语音识别“请问洗手间在哪里？”
    phrase2 = PHRASE_BY_ID.get("dir_01") or {}
    # ↓ 语音详情。
    detail2 = {
        "asr": {"distance": 0.081, "confidence": 0.91, "duration": 1.42, "sample_rate": 16000,
                "candidates": [{"phrase_id": "dir_01", "distance": 0.081, "confidence": 0.91},
                               {"phrase_id": "dir_12", "distance": 0.126, "confidence": 0.09}]},
        "nearest": [],
    }
    # ↓ 插入。
    conv_id = conn.execute(
        "INSERT INTO tl_conversations(user_id, via, direction, source_lang, target_lang, source_text, target_text, "
        "source_pinyin, target_pinyin, scenario, confidence, method, phrase_id, asr_confidence, resolved, detail_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, "voice", "zh-en", "zh", "en", phrase2.get("zh", "请问洗手间在哪里？"),
         phrase2.get("en", "Excuse me, where is the restroom?"),
         phrase2.get("pinyin", ""), "", "directions", 0.995, "phrase-table", "dir_01", 0.91, 1,
         json.dumps(detail2, ensure_ascii=False), db.now_iso()),
    ).lastrowid
    # ↓ 插入语音事件。
    conn.execute(
        "INSERT INTO tl_asr_events(user_id, stored_name, phrase_id, distance, confidence, duration, sample_rate, source, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (uid, "dir_01.wav", "dir_01", 0.081, 0.91, 1.42, 16000, "demo", db.now_iso()),
    )
    # ↓ 让演示记录 id 可见（无实际副作用，保持代码可读）。
    _ = conv_id


# ------------------------------ 辅助查询 ------------------------------

def _parse_detail(row: dict) -> dict:
    """解析 detail_json；损坏时返回空字典。"""
    # ↓ try 包裹。
    try:
        return json.loads(row.get("detail_json") or "{}")
    except Exception:
        return {}


def _conversation_payload(row: dict, include_detail: bool = False) -> dict:
    """数据库行 -> 前端结构。"""
    # ↓ 场景。
    scenario = scenario_payload(row.get("scenario") or "")
    # ↓ 基础字段。
    payload = {
        "id": row.get("id"),
        "via": row.get("via"),
        "direction": row.get("direction"),
        "source_lang": row.get("source_lang"),
        "target_lang": row.get("target_lang"),
        "source_text": row.get("source_text"),
        "target_text": row.get("target_text"),
        "source_pinyin": row.get("source_pinyin"),
        "target_pinyin": row.get("target_pinyin"),
        "scenario": scenario,
        "confidence": row.get("confidence"),
        "method": row.get("method"),
        "phrase_id": row.get("phrase_id"),
        "asr_confidence": row.get("asr_confidence"),
        "resolved": bool(row.get("resolved")),
        "created_at": row.get("created_at"),
    }
    # ↓ 可选详情。
    if include_detail:
        # ↓ 解析。
        payload["detail"] = _parse_detail(row)
        # ↓ 附上短语对象。
        payload["phrase"] = PHRASE_BY_ID.get(row.get("phrase_id") or "") or None
    # ↓ 返回。
    return payload


def _owned_conversation(conversation_id: int) -> dict | None:
    """读取对话并校验归属：普通用户只能访问自己的，管理员可以访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM tl_conversations WHERE id = ?", (conversation_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属不符。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _safe_stored_name(name: str) -> str:
    """校验上传文件名：只允许纯文件名，禁止路径穿越。"""
    # ↓ 取 basename。
    base = os.path.basename(str(name or ""))
    # ↓ 必须与原文一致且不以点开头。
    if not base or base != str(name) or base.startswith("."):
        return ""
    # ↓ 返回。
    return base


def _upload_owned(stored_name: str) -> dict | None:
    """校验 stored_name 对应的上传记录是否属于当前用户（管理员可访问全部）。"""
    # ↓ 查询上传记录。
    row = db.query("SELECT * FROM uploads WHERE stored_name = ?", (stored_name,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


# ------------------------------ 路由：翻译与场景 ------------------------------

@bp.post("/translate")
@login_required
def translate_endpoint():
    """文本翻译接口：返回译文、场景、置信度、N-gram 流畅度与历史 id。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 文本。
    text = str(data.get("text", "")).strip()
    # ↓ 方向。
    direction = str(data.get("direction", "zh-en")).lower()
    # ↓ 空文本。
    if not text:
        return jsonify({"ok": False, "error": "empty", "message": "Please enter a phrase to translate."}), 400
    # ↓ 长度限制。
    if len(text) > 500:
        return jsonify(
            {"ok": False, "error": "too_long", "message": "Please keep the phrase under 500 characters."}), 400
    # ↓ 翻译。
    result = translate_text(text, direction)
    # ↓ 是否保存（训练脚本用纯函数，不走这里；前端默认保存）。
    save = data.get("save", True) is not False
    # ↓ 对话 id。
    conversation_id = 0
    # ↓ 保存。
    if save:
        # ↓ 写入。
        conversation_id = _save_conversation("text", result, detail={"nearest": result.get("nearest", []),
                                                                     "ngram": result.get("ngram")})
        # ↓ 审计。
        db.write_audit("travel.translate",
                       "direction=" + result["direction"] + " method=" + result["method"] + " resolved=" + str(
                           result["resolved"]))
    # ↓ 返回。
    return jsonify({"ok": True, "result": result, "conversation_id": conversation_id})


@bp.post("/scenario")
@login_required
def scenario_endpoint():
    """场景识别接口：只返回意图分布，不写数据库。"""
    # ↓ 文本。
    text = str((request.get_json(silent=True) or {}).get("text", "")).strip()[:500]
    # ↓ 空文本。
    if not text:
        return jsonify({"ok": False, "error": "empty", "message": "Please enter some text."}), 400
    # ↓ 识别。
    result = detect_scenario(text)
    # ↓ 返回。
    return jsonify({"ok": True, "intent": result, "scenario": scenario_payload(result.get("id") or "")})


# ------------------------------ 路由：短语本 ------------------------------

@bp.get("/scenarios")
@login_required
def list_scenarios():
    """返回场景列表与每个场景的短语数量。"""
    # ↓ 计数。
    counts = {}
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 场景。
        sid = phrase.get("scenario", "")
        # ↓ 累加。
        counts[sid] = counts.get(sid, 0) + 1
    # ↓ 组装。
    items = []
    # ↓ 逐场景。
    for scenario in SCENARIOS:
        # ↓ 复制并补充计数。
        item = dict(scenario)
        # ↓ 计数。
        item["count"] = counts.get(scenario.get("id"), 0)
        # ↓ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(TABLE_PHRASES)})


@bp.get("/phrases")
@login_required
def list_phrases():
    """短语本列表：支持场景筛选与全文搜索。"""
    # ↓ 查询词。
    query = str(request.args.get("q", "")).strip().lower()[:80]
    # ↓ 场景筛选。
    scenario = str(request.args.get("scenario", "")).strip()
    # ↓ 数量限制。
    try:
        limit = max(1, min(300, int(request.args.get("limit", 200))))
    except Exception:
        limit = 200
    # ↓ 结果。
    items = []
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 场景过滤。
        if scenario and scenario != "all" and phrase.get("scenario") != scenario:
            continue
        # ↓ 搜索文本。
        haystack = " ".join([
            phrase.get("zh", ""), phrase.get("pinyin", ""), phrase.get("en", ""),
            phrase.get("ja", ""), phrase.get("ko", ""), " ".join(phrase.get("tags", [])),
        ]).lower()
        # ↓ 查询词不匹配则跳过。
        if query and query not in haystack:
            continue
        # ↓ 复制短语并补充场景标签。
        item = dict(phrase)
        # ↓ 场景对象。
        item["scenario_info"] = scenario_payload(phrase.get("scenario", ""))
        # ↓ 追加。
        items.append(item)
        # ↓ 达到上限。
        if len(items) >= limit:
            break
    # ↓ 统计每个场景的数量（用于筛选条）。
    counts = {}
    # ↓ 逐短语。
    for phrase in TABLE_PHRASES:
        # ↓ 场景。
        sid = phrase.get("scenario", "")
        # ↓ 计数。
        counts[sid] = counts.get(sid, 0) + 1
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "count": len(items), "total": len(TABLE_PHRASES), "counts": counts})


# ------------------------------ 路由：ASR ------------------------------

@bp.post("/asr")
@login_required
def asr_endpoint():
    """语音识别接口：上传后的 stored_name -> 短语、相对置信度、候选与翻译。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 文件名。
    stored_name = _safe_stored_name(data.get("stored_name", ""))
    # ↓ 非法文件名。
    if not stored_name:
        return jsonify({"ok": False, "error": "bad_file", "message": "A valid stored_name is required."}), 400
    # ↓ 扩展名。
    if os.path.splitext(stored_name)[1].lower() != ".wav":
        return jsonify({"ok": False, "error": "bad_type", "message": "Only PCM WAV (.wav) is supported offline."}), 400
    # ↓ 归属校验。
    upload = _upload_owned(stored_name)
    # ↓ 无权或不存在。
    if not upload:
        return jsonify({"ok": False, "error": "not_found", "message": "Upload not found for this user."}), 404
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, stored_name)
    # ↓ 文件不存在。
    if not os.path.isfile(path):
        return jsonify(
            {"ok": False, "error": "missing_file", "message": "The uploaded file is no longer on disk."}), 404
    # ↓ 识别。
    try:
        recognized = recognize_file(path, top_k=int(data.get("top_k", 5) or 5))
    except ValueError as exc:
        # ↓ 音频格式/时长问题：返回 400。
        return jsonify({"ok": False, "error": "bad_audio", "message": str(exc)}), 400
    except RuntimeError as exc:
        # ↓ 模型缺失：返回 503，提示运行训练脚本。
        return jsonify({"ok": False, "error": "model_missing", "message": str(exc)}), 503
    # ↓ 识别到的中文短语。
    phrase = recognized["phrase"]
    # ↓ 没有短语。
    if not phrase:
        return jsonify({"ok": False, "error": "no_match", "message": "The audio did not match any template."}), 404
    # ↓ 用短语的中文原文走一遍翻译流水线，得到英文、拼音与场景。
    result = translate_text(phrase.get("zh", ""), "zh-en")
    # ↓ 详情。
    detail = {
        "asr": {
            "distance": recognized["distance"],
            "confidence": recognized["confidence"],
            "quality": recognized["quality"],
            "duration": recognized["duration"],
            "sample_rate": recognized["sample_rate"],
            "frames": recognized["frames"],
            "stored_name": stored_name,
            "candidates": recognized["candidates"],
        },
        "nearest": [],
        "ngram": result.get("ngram"),
    }
    # ↓ 保存对话（via=voice）。
    conversation_id = _save_conversation("voice", result, asr_confidence=recognized["confidence"], detail=detail)
    # ↓ 写语音事件。
    db.execute(
        "INSERT INTO tl_asr_events(user_id, stored_name, phrase_id, distance, confidence, duration, sample_rate, source, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (g.user["id"], stored_name, recognized["phrase_id"], recognized["distance"], recognized["confidence"],
         recognized["duration"], recognized["sample_rate"], "upload", db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("travel.asr", "phrase=" + recognized["phrase_id"] + " distance=" + str(recognized["distance"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "recognized": {
            "phrase_id": recognized["phrase_id"],
            "zh": phrase.get("zh", ""),
            "pinyin": phrase.get("pinyin", ""),
            "en": phrase.get("en", ""),
            "ja": phrase.get("ja", ""),
            "ko": phrase.get("ko", ""),
            "scenario": scenario_payload(phrase.get("scenario", "")),
            "confidence": recognized["confidence"],
            "quality": recognized["quality"],
            "distance": recognized["distance"],
            "low_confidence": recognized["low_confidence"],
        },
        "candidates": recognized["candidates"],
        "audio": {"duration": recognized["duration"], "sample_rate": recognized["sample_rate"],
                  "frames": recognized["frames"]},
        "result": result,
        "conversation_id": conversation_id,
        "scope": "Phrase-level demo over a curated Chinese phrase set; not a general speech recognizer.",
    })


@bp.post("/asr/demo")
@login_required
def asr_demo():
    """用内置合成示例音频跑一次识别，方便没有麦克风的环境体验。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 可用示例。
    samples = list((ASR_META.get("samples") or []))
    # ↓ 没有示例。
    if not samples:
        return jsonify(
            {"ok": False, "error": "no_samples", "message": "No demo audio was generated by the training script."}), 404
    # ↓ 允许指定文件名，否则取第一个。
    requested = _safe_stored_name(data.get("sample", ""))
    # ↓ 选择。
    filename = requested if requested in samples else samples[0]
    # ↓ 完整路径。
    path = os.path.join(config.MODEL_DIR, "samples", filename)
    # ↓ 文件不存在。
    if not os.path.isfile(path):
        return jsonify({"ok": False, "error": "missing_sample",
                        "message": "The demo audio file is missing from models/samples."}), 404
    # ↓ 识别。
    try:
        recognized = recognize_file(path, top_k=5)
    except (ValueError, RuntimeError) as exc:
        # ↓ 统一错误。
        return jsonify({"ok": False, "error": "asr_failed", "message": str(exc)}), 503
    # ↓ 短语。
    phrase = recognized["phrase"]
    # ↓ 翻译。
    result = translate_text(phrase.get("zh", ""), "zh-en")
    # ↓ 详情。
    detail = {
        "asr": {
            "distance": recognized["distance"],
            "confidence": recognized["confidence"],
            "quality": recognized["quality"],
            "duration": recognized["duration"],
            "sample_rate": recognized["sample_rate"],
            "frames": recognized["frames"],
            "stored_name": filename,
            "demo": True,
            "candidates": recognized["candidates"],
        },
        "nearest": [],
        "ngram": result.get("ngram"),
    }
    # ↓ 保存。
    conversation_id = _save_conversation("demo", result, asr_confidence=recognized["confidence"], detail=detail)
    # ↓ 语音事件。
    db.execute(
        "INSERT INTO tl_asr_events(user_id, stored_name, phrase_id, distance, confidence, duration, sample_rate, source, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (g.user["id"], filename, recognized["phrase_id"], recognized["distance"], recognized["confidence"],
         recognized["duration"], recognized["sample_rate"], "demo", db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("travel.asr_demo", "file=" + filename + " phrase=" + recognized["phrase_id"])
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "sample": filename,
        "recognized": {
            "phrase_id": recognized["phrase_id"],
            "zh": phrase.get("zh", ""),
            "pinyin": phrase.get("pinyin", ""),
            "en": phrase.get("en", ""),
            "ja": phrase.get("ja", ""),
            "ko": phrase.get("ko", ""),
            "scenario": scenario_payload(phrase.get("scenario", "")),
            "confidence": recognized["confidence"],
            "quality": recognized["quality"],
            "distance": recognized["distance"],
            "low_confidence": recognized["low_confidence"],
        },
        "candidates": recognized["candidates"],
        "audio": {"duration": recognized["duration"], "sample_rate": recognized["sample_rate"],
                  "frames": recognized["frames"]},
        "result": result,
        "conversation_id": conversation_id,
        "scope": "Phrase-level demo over a curated Chinese phrase set; not a general speech recognizer.",
    })


# ------------------------------ 路由：历史 ------------------------------

@bp.get("/history")
@login_required
def list_history():
    """对话历史列表（管理员可用 all=1 查看全部）。"""
    # ↓ 管理员全量。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 场景过滤。
    scenario = str(request.args.get("scenario", "")).strip()
    # ↓ 来源过滤。
    via = str(request.args.get("via", "")).strip()
    # ↓ 条数。
    try:
        limit = max(1, min(200, int(request.args.get("limit", 50))))
    except Exception:
        limit = 50
    # ↓ 条件与参数。
    clauses = []
    # ↓ 参数列表。
    params = []
    # ↓ 非管理员限制用户。
    if not show_all:
        clauses.append("user_id = ?")
        params.append(g.user["id"])
    # ↓ 场景。
    if scenario and scenario != "all":
        clauses.append("scenario = ?")
        params.append(scenario)
    # ↓ 来源。
    if via and via != "all":
        clauses.append("via = ?")
        params.append(via)
    # ↓ 拼接 WHERE。
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    # ↓ 查询。
    rows = db.query("SELECT * FROM tl_conversations" + where + " ORDER BY id DESC LIMIT ?", tuple(params + [limit]))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_conversation_payload(row) for row in rows]})


@bp.get("/history/<int:conversation_id>")
@login_required
def get_history(conversation_id: int):
    """历史详情：包含候选、N-gram 与 ASR 信息。"""
    # ↓ 校验归属。
    row = _owned_conversation(conversation_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Conversation not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "conversation": _conversation_payload(row, include_detail=True)})


@bp.delete("/history/<int:conversation_id>")
@login_required
def delete_history(conversation_id: int):
    """删除一条历史记录（校验归属）。"""
    # ↓ 校验。
    row = _owned_conversation(conversation_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Conversation not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM tl_conversations WHERE id = ?", (conversation_id,))
    # ↓ 审计。
    db.write_audit("travel.history_delete", "conversation=" + str(conversation_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.delete("/history")
@login_required
def clear_history():
    """清空当前用户的全部对话历史。"""
    # ↓ 删除当前用户记录。
    db.execute("DELETE FROM tl_conversations WHERE user_id = ?", (g.user["id"],))
    # ↓ 审计。
    db.write_audit("travel.history_clear", "user=" + str(g.user["id"]))
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 路由：统计与模型 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """当前用户的翻译统计：数量、方向、场景、按天趋势、最近记录、ASR 指标。"""
    # ↓ 用户 id。
    uid = int(g.user["id"])
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM tl_conversations WHERE user_id = ?", (uid,), one=True)["c"]
    # ↓ 成功数。
    resolved = \
        db.query("SELECT COUNT(*) AS c FROM tl_conversations WHERE user_id = ? AND resolved = 1", (uid,), one=True)["c"]
    # ↓ 文本次数。
    text_count = \
        db.query("SELECT COUNT(*) AS c FROM tl_conversations WHERE user_id = ? AND via = 'text'", (uid,), one=True)["c"]
    # ↓ 语音次数（含 demo）。
    voice_count = \
        db.query("SELECT COUNT(*) AS c FROM tl_conversations WHERE user_id = ? AND via <> 'text'", (uid,), one=True)[
            "c"]
    # ↓ 平均置信度。
    avg_row = db.query("SELECT AVG(confidence) AS a FROM tl_conversations WHERE user_id = ?", (uid,), one=True)
    # ↓ 场景分布。
    scenario_rows = db.query(
        "SELECT scenario, COUNT(*) AS c FROM tl_conversations WHERE user_id = ? GROUP BY scenario ORDER BY c DESC",
        (uid,))
    # ↓ 方向分布。
    direction_rows = db.query(
        "SELECT direction, COUNT(*) AS c FROM tl_conversations WHERE user_id = ? GROUP BY direction ORDER BY c DESC",
        (uid,))
    # ↓ 最近 7 天按天统计。
    day_rows = db.query(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS c FROM tl_conversations WHERE user_id = ? GROUP BY day ORDER BY day DESC LIMIT 7",
        (uid,))
    # ↓ 最近记录。
    recent_rows = db.query("SELECT * FROM tl_conversations WHERE user_id = ? ORDER BY id DESC LIMIT 6", (uid,))
    # ↓ 高频短语。
    phrase_rows = db.query(
        "SELECT phrase_id, COUNT(*) AS c FROM tl_conversations WHERE user_id = ? AND phrase_id <> '' GROUP BY phrase_id ORDER BY c DESC LIMIT 5",
        (uid,))
    # ↓ 语音事件数。
    asr_count = db.query("SELECT COUNT(*) AS c FROM tl_asr_events WHERE user_id = ?", (uid,), one=True)["c"]
    # ↓ 语音平均置信度。
    asr_avg = db.query("SELECT AVG(confidence) AS a FROM tl_asr_events WHERE user_id = ?", (uid,), one=True)
    # ↓ 组装场景。
    by_scenario = []
    # ↓ 逐场景行。
    for row in scenario_rows:
        # ↓ 场景 id。
        sid = row["scenario"] or "unknown"
        # ↓ 追加。
        by_scenario.append({"id": sid, "label": scenario_payload(sid)["label"], "count": row["c"]})
    # ↓ 组装高频短语。
    top_phrases = []
    # ↓ 逐行。
    for row in phrase_rows:
        # ↓ 短语。
        phrase = PHRASE_BY_ID.get(row["phrase_id"]) or {}
        # ↓ 追加。
        top_phrases.append(
            {"phrase_id": row["phrase_id"], "zh": phrase.get("zh", ""), "en": phrase.get("en", ""), "count": row["c"]})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "resolved": resolved,
        "text": text_count,
        "voice": voice_count,
        "avg_confidence": round(float(avg_row["a"] or 0.0), 4),
        "by_scenario": by_scenario,
        "by_direction": [{"direction": row["direction"], "count": row["c"]} for row in direction_rows],
        "by_day": [{"day": row["day"], "count": row["c"]} for row in reversed(day_rows)],
        "top_phrases": top_phrases,
        "recent": [_conversation_payload(row) for row in recent_rows],
        "asr": {"count": asr_count, "avg_confidence": round(float(asr_avg["a"] or 0.0), 4)},
        "model": {
            "phrases": len(TABLE_PHRASES),
            "lookup_accuracy": (TRANSLATION_EVAL.get("lookup") or {}).get("accuracy", 0.0),
            "variant_accuracy": (TRANSLATION_EVAL.get("variants") or {}).get("accuracy", 0.0),
            "intent_cv": (INTENT_MODEL.get("metrics") or {}).get("cv_accuracy", 0.0),
            "asr_top1": (ASR_META.get("evaluation") or {}).get("top1_accuracy", 0.0),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：翻译、语言模型、意图分类、ASR 的参数与指标。"""
    # ↓ 文件存在性。
    files = {}
    # ↓ 逐个检查。
    for name in ("translation_model.json", "intent_model.json", "asr_templates.npz", "asr_meta.json",
                 "translation_eval.json", "model_card.json"):
        # ↓ 完整路径。
        path = os.path.join(config.MODEL_DIR, name)
        # ↓ 记录存在与大小。
        files[name] = {"exists": os.path.isfile(path), "bytes": os.path.getsize(path) if os.path.isfile(path) else 0}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "app": "TravelLingo",
        "phrase_count": len(TABLE_PHRASES),
        "scenario_count": len(SCENARIOS),
        "translation": {
            "method": "phrase table + n-gram fluency + rule-based normalization",
            "lookup": TRANSLATION_EVAL.get("lookup") or {},
            "variants": TRANSLATION_EVAL.get("variants") or {},
        },
        "language_models": TRANSLATION_MODEL.get("lm_metrics") or {},
        "intent": INTENT_MODEL.get("metrics") or {},
        "intent_keywords": INTENT_MODEL.get("keywords") or {},
        "asr": ASR_META.get("evaluation") or {},
        "asr_params": {
            "sample_rate": ASR_META.get("sample_rate"),
            "feature": ASR_META.get("feature"),
            "dtw": ASR_META.get("dtw"),
            "templates": ASR_META.get("templates"),
        },
        "card": MODEL_CARD,
        "files": files,
        "limitations": MODEL_CARD.get("limitations") or [],
    })


@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理端总览：全站翻译量、用户排行、场景分布、最近记录。"""
    # ↓ 总对话数。
    total = db.query("SELECT COUNT(*) AS c FROM tl_conversations", one=True)["c"]
    # ↓ 有记录的用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM tl_conversations", one=True)["c"]
    # ↓ 语音事件数。
    asr_total = db.query("SELECT COUNT(*) AS c FROM tl_asr_events", one=True)["c"]
    # ↓ 平均置信度。
    avg_row = db.query("SELECT AVG(confidence) AS a FROM tl_conversations", one=True)
    # ↓ 成功数。
    resolved = db.query("SELECT COUNT(*) AS c FROM tl_conversations WHERE resolved = 1", one=True)["c"]
    # ↓ 场景分布。
    scenario_rows = db.query("SELECT scenario, COUNT(*) AS c FROM tl_conversations GROUP BY scenario ORDER BY c DESC")
    # ↓ 用户排行。
    user_rows = db.query(
        "SELECT u.username, u.display_name, COUNT(c.id) AS total, AVG(c.confidence) AS avg_conf "
        "FROM tl_conversations c JOIN users u ON u.id = c.user_id GROUP BY c.user_id ORDER BY total DESC LIMIT 10"
    )
    # ↓ 最近记录。
    recent_rows = db.query(
        "SELECT c.*, u.username FROM tl_conversations c JOIN users u ON u.id = c.user_id ORDER BY c.id DESC LIMIT 15"
    )
    # ↓ 高频短语。
    phrase_rows = db.query(
        "SELECT phrase_id, COUNT(*) AS c FROM tl_conversations WHERE phrase_id <> '' GROUP BY phrase_id ORDER BY c DESC LIMIT 8")
    # ↓ 组装场景。
    by_scenario = []
    # ↓ 逐行。
    for row in scenario_rows:
        # ↓ 场景 id。
        sid = row["scenario"] or "unknown"
        # ↓ 追加。
        by_scenario.append({"id": sid, "label": scenario_payload(sid)["label"], "count": row["c"]})
    # ↓ 组装用户。
    by_user = []
    # ↓ 逐行。
    for row in user_rows:
        # ↓ 追加。
        by_user.append({"username": row["username"], "display_name": row["display_name"], "total": row["total"],
                        "avg_confidence": round(float(row["avg_conf"] or 0.0), 4)})
    # ↓ 组装短语。
    top_phrases = []
    # ↓ 逐行。
    for row in phrase_rows:
        # ↓ 短语。
        phrase = PHRASE_BY_ID.get(row["phrase_id"]) or {}
        # ↓ 追加。
        top_phrases.append(
            {"phrase_id": row["phrase_id"], "zh": phrase.get("zh", ""), "en": phrase.get("en", ""), "count": row["c"]})
    # ↓ 最近记录转 payload 并补用户名。
    recent = []
    # ↓ 逐行。
    for row in recent_rows:
        # ↓ 转换。
        item = _conversation_payload(row)
        # ↓ 用户名。
        item["username"] = row.get("username")
        # ↓ 追加。
        recent.append(item)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "asr_total": asr_total,
        "resolved": resolved,
        "avg_confidence": round(float(avg_row["a"] or 0.0), 4),
        "by_scenario": by_scenario,
        "by_user": by_user,
        "recent": recent,
        "top_phrases": top_phrases,
    })


@bp.get("/ping")
@login_required
def ping():
    """连通性自检：返回模块名、短语数与模型状态。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "module": "travel_lingo",
        "user": g.user["username"],
        "phrases": len(TABLE_PHRASES),
        "translation_model": bool(EN_LM and ZH_LM),
        "intent_model": INTENT is not None,
        "asr_templates": os.path.isfile(os.path.join(config.MODEL_DIR, "asr_templates.npz")),
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
