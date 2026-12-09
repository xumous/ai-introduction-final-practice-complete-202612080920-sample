# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含中文注释与中文字符串，必须用 UTF-8 保存。
"""
domain.py —— 二手交易砍价助手的业务后端。

功能概览：
1. 商品与人格：从 data_seed 读取 8 个二手商品、8 种买卖人格与双语句式库；
2. 人机谈判：用户选择商品、角色（买家/卖家）和保留价，与 AI 轮流出价；
   AI 用训练好的 Q 表选择“接受 / 小幅还价 / 大幅还价 / 走开”，
   并用极小极大规划评估对手强硬时的最坏结果；
3. AI 对 AI 模拟：两套人格自动谈判，返回完整时间线与成交结果；
4. 策略实验室：Rubinstein 轮流出价均衡、纳什议价公平价、ZOPA 与公平度；
5. 隐私脱敏：所有入库与展示的谈判文本都经过实体掩码（姓名/电话/地址/学号等）；
6. 历史、统计、模型卡片与管理端总览，所有数据按用户归属隔离并写审计日志。

所有接口挂在 /api/domain/bargain 下，除健康检查外都需要登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写商品快照、模型指标与报价元数据。
import os  # ↑ 拼接资源路径。
import random  # ↑ 选择模拟种子与句式变体。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由与响应对象。

from . import config, db, llm  # ↑ 资源路径、数据层、离线语言模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import bargain as gt  # ↑ 议价核心算法（博弈论、Q 学习、极小极大、脱敏）。

# ↓ 业务蓝图：前缀与平台约定一致，避免与其它项目冲突。
bp = Blueprint("bargain_bot", __name__, url_prefix="/api/domain/bargain")


# ------------------------------ 资源加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹，避免单个坏文件让整个应用起不来。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认值。
        return default


# ↓ 商品原始数据。
ITEM_DATA = _load_json(os.path.join(config.SEED_DIR, "items.json"), {"items": []})
# ↓ 商品 id 到记录的映射，查询 O(1)。
ITEMS = {item["id"]: item for item in ITEM_DATA.get("items", [])}
# ↓ 人格原始数据。
PERSONA_DATA = _load_json(os.path.join(config.SEED_DIR, "personas.json"), {"personas": []})
# ↓ 完整人格列表（顺序即 Q 状态中的 persona 下标，训练与推理必须一致）。
PERSONAS = PERSONA_DATA.get("personas", [])
# ↓ 人格键到记录的映射。
PERSONA_MAP = {p["key"]: p for p in PERSONAS}
# ↓ 人格键到全局下标的映射。
PERSONA_INDEX = {p["key"]: i for i, p in enumerate(PERSONAS)}
# ↓ 双语句式库。
PHRASES = _load_json(os.path.join(config.SEED_DIR, "phrases.json"), {"categories": {}})
# ↓ 离线语言模型：用语料解释博弈论概念。
BRAIN = llm.get_engine("bargain_bot", ["corpus.json"])
# ↓ Q 表文件路径。
QTABLE_PATH = os.path.join(config.MODEL_DIR, "qtable.json")
# ↓ 加载 Q 智能体；文件缺失时内部自动降级为启发式策略。
QAGENT = gt.QAgent.load(QTABLE_PATH)
# ↓ Q 表原始 JSON（模型卡片展示训练元数据）。
QMODEL_RAW = _load_json(QTABLE_PATH, {})
# ↓ 训练评估指标（由 ml/train_bargain.py 生成）。
METRICS = _load_json(os.path.join(config.MODEL_DIR, "bargain_metrics.json"), {})
# ↓ 默认人类人格的贴现因子：没有历史数据时按“普通耐心”处理。
HUMAN_DISCOUNT = 0.90


# ------------------------------ 通用工具 ------------------------------

def _money(value) -> float:
    """把任意输入转为两位小数的金额，非数字返回 0。"""
    # ↓ try 包裹，防止前端传字符串或 None 导致异常。
    try:
        # ↓ 转浮点并保留两位。
        return round(float(value), 2)
    except (TypeError, ValueError):
        # ↓ 非法输入返回 0。
        return 0.0


def _persona_public(key: str) -> dict:
    """把人格记录转为前端可展示的结构；找不到时返回一个中性人格。"""
    # ↓ 查找人格。
    persona = PERSONA_MAP.get(key)
    # ↓ 缺失时构造兜底人格，保证接口永远有字段。
    if not persona:
        return {
            "key": key or "unknown",
            "side": "unknown",
            "name_en": "Unknown",
            "name_zh": "未知",
            "tagline_en": "",
            "tagline_zh": "",
            "discount": HUMAN_DISCOUNT,
            "toughness": 0.5,
            "concession": 0.15,
            "style": "friendly",
        }
    # ↓ 只返回白名单字段，避免把内部备注全部暴露。
    return {
        "key": persona.get("key"),
        "side": persona.get("side"),
        "name_en": persona.get("name_en"),
        "name_zh": persona.get("name_zh"),
        "tagline_en": persona.get("tagline_en"),
        "tagline_zh": persona.get("tagline_zh"),
        "discount": persona.get("discount"),
        "toughness": persona.get("toughness"),
        "concession": persona.get("concession"),
        "style": persona.get("style"),
        "note_en": persona.get("note_en", ""),
        "note_zh": persona.get("note_zh", ""),
    }


def _item_public(item: dict) -> dict:
    """把商品记录转为前端需要的结构，并附带计算好的价格锚点。"""
    # ↓ 计算标价、底价、买家上限与成本。
    prices = gt.item_prices(item)
    # ↓ 计算默认 ZOPA。
    zone = gt.zopa(prices["floor"], prices["ceiling"])
    # ↓ 返回白名单字段。
    return {
        "id": item.get("id"),
        "emoji": item.get("emoji", ""),
        "category": item.get("category", ""),
        "name_en": item.get("name_en"),
        "name_zh": item.get("name_zh"),
        "desc_en": item.get("desc_en", ""),
        "desc_zh": item.get("desc_zh", ""),
        "tags": item.get("tags", []),
        "condition": item.get("condition", {}),
        "cost": prices["cost"],
        "ask": prices["ask"],
        "floor": prices["floor"],
        "ceiling": prices["ceiling"],
        "zopa": zone,
        "seller_persona": _persona_public(item.get("seller_persona", "")),
        "buyer_persona": _persona_public(item.get("buyer_persona", "")),
        "default_budget_buyer": round(prices["ceiling"], 2),
        "default_budget_seller": round(prices["floor"], 2),
    }


def _snapshot(item: dict) -> dict:
    """保存商品快照：历史记录即使商品数据升级也能完整回放。"""
    # ↓ 直接深拷贝原始记录（JSON 序列化会切断引用）。
    return json.loads(json.dumps(item, ensure_ascii=False))


def _phrase(category: str, index: int = 0, en: dict | None = None, zh: dict | None = None) -> dict:
    """从双语句式库取一条模板并填充变量，返回 {en, zh}。

    参数 en/zh 分别是英文与中文模板的变量字典，因为商品名在两种语言中不同。
    """
    # ↓ 取出该类别下的模板列表。
    entries = (PHRASES.get("categories") or {}).get(category) or []
    # ↓ 没有模板时返回空串，调用方仍能正常展示价格。
    if not entries:
        return {"en": "", "zh": ""}
    # ↓ 用下标取模保证稳定循环，避免随机导致测试不可复现。
    entry = entries[int(index) % len(entries)]
    # ↓ 英文变量。
    en_vars = en or {}
    # ↓ 中文变量。
    zh_vars = zh or {}
    # ↓ 填充英文。
    try:
        text_en = str(entry.get("en", "")).format(**en_vars)
    except Exception:
        # ↓ 变量缺失时保留原文，不让格式化异常中断谈判。
        text_en = str(entry.get("en", ""))
    # ↓ 填充中文。
    try:
        text_zh = str(entry.get("zh", "")).format(**zh_vars)
    except Exception:
        # ↓ 同上。
        text_zh = str(entry.get("zh", ""))
    # ↓ 返回双语文本。
    return {"en": text_en, "zh": text_zh}


def _mask_pair(pair: dict) -> dict:
    """对双语文本分别做隐私脱敏，并合并命中统计。

    如果传入的双语对已经带有 hits（例如用户备注先用 _text_pair 脱敏过），
    这里会先继承那部分统计，避免二次脱敏时丢失“已隐藏 N 处”的计数。
    """
    # ↓ 英文脱敏。
    en = gt.mask_privacy(pair.get("en", ""))
    # ↓ 中文脱敏。
    zh = gt.mask_privacy(pair.get("zh", ""))
    # ↓ 合并命中次数；先继承已有统计。
    hits = dict(pair.get("hits") or {})
    # ↓ 遍历英文命中。
    for key, value in en["hits"].items():
        # ↓ 累加。
        hits[key] = hits.get(key, 0) + value
    # ↓ 遍历中文命中。
    for key, value in zh["hits"].items():
        # ↓ 累加。
        hits[key] = hits.get(key, 0) + value
    # ↓ 返回脱敏文本与统计。
    return {"en": en["text"], "zh": zh["text"], "hits": hits, "total": sum(hits.values())}


def _text_pair(raw: str, locale: str) -> dict:
    """把用户输入的一段文本包装成双语对（两种语言都放原文，展示时按语言取）。"""
    # ↓ 先脱敏。
    masked = gt.mask_privacy(raw or "")
    # ↓ 返回结构。
    return {"en": masked["text"], "zh": masked["text"], "hits": masked["hits"], "total": masked["total"]}


def _reservations(item: dict, role: str, budget: float) -> dict:
    """根据人类角色确定双方保留价。

    - 人类是买家：人类预算 = 买家上限，商品底价 = 卖家保留价；
    - 人类是卖家：人类预算 = 卖家底价，商品买家参考上限 = 买家保留价。
    """
    # ↓ 商品价格。
    prices = gt.item_prices(item)
    # ↓ 卖家保留价。
    seller_res = prices["floor"] if role == "buyer" else _money(budget)
    # ↓ 买家保留价。
    buyer_res = _money(budget) if role == "buyer" else prices["ceiling"]
    # ↓ 计算 ZOPA。
    zone = gt.zopa(seller_res, buyer_res)
    # ↓ 返回。
    return {"prices": prices, "seller_res": seller_res, "buyer_res": buyer_res, "zopa": zone}


def _deltas(role: str, persona: dict) -> dict:
    """确定 Rubinstein 分析使用的双方贴现因子。

    人类一方没有历史数据，使用默认 0.90；AI 一方使用人格的 patience。
    """
    # ↓ AI 人格贴现因子。
    ai_delta = float(persona.get("discount") or HUMAN_DISCOUNT)
    # ↓ 人类是买家时，AI 是卖家。
    if role == "buyer":
        return {"delta_buyer": HUMAN_DISCOUNT, "delta_seller": ai_delta}
    # ↓ 人类是卖家时，AI 是买家。
    return {"delta_buyer": ai_delta, "delta_seller": HUMAN_DISCOUNT}


def _recommendation(role: str, item: dict, budget: float, round_no: int,
                    human_offer: float | None, ai_offer: float | None,
                    rub: dict | None, nash: dict | None, status: str) -> dict:
    """给出“接受 / 继续还价 / 走开”的建议及目标价。

    逻辑围绕保留价与公平价：
    - 若 AI 报价已经优于公平价且在自己保留价内 → 建议接受；
    - 若还能谈但时间不多 → 给出具体目标价继续还价；
    - 若区间不存在或对方报价始终越过保留价 → 建议走开。
    """
    # ↓ 已成交或已走开时直接给出对应状态，避免误导。
    if status == "deal":
        return {"decision": "deal", "target_price": None,
                "reason_en": "A deal is already closed.", "reason_zh": "本场已经成交。"}
    # ↓ 已走开。
    if status == "walked":
        return {"decision": "walk", "target_price": None,
                "reason_en": "This negotiation has ended without a deal.", "reason_zh": "本场谈判已结束，没有成交。"}
    # ↓ 双方保留价与区间。
    res = _reservations(item, role, budget)
    # ↓ 区间。
    zone = res["zopa"]
    # ↓ 保留价。
    seller_res = res["seller_res"]
    # ↓ 保留价。
    buyer_res = res["buyer_res"]
    # ↓ 没有 ZOPA 时理性选择是走开。
    if not zone["exists"]:
        return {"decision": "walk", "target_price": None,
                "reason_en": "The buyer ceiling is below the seller floor, so no price can satisfy both sides.",
                "reason_zh": "买家上限低于卖家底价，不存在双方都能接受的价格。"}
    # ↓ 公平参考价：优先 Rubinstein，其次纳什中点。
    fair_price = float((rub or {}).get("price") or (nash or {}).get("price") or ((seller_res + buyer_res) / 2.0))
    # ↓ 当前 AI 报价缺失时给出默认建议。
    if ai_offer is None:
        # ↓ 给出参考目标价。
        return {"decision": "counter", "target_price": round(fair_price, 2),
                "reason_en": "No AI offer yet; open near the fair reference price.",
                "reason_zh": "AI 还没有报价；可以围绕公平参考价开场。"}
    # ↓ 人类是买家。
    if role == "buyer":
        # ↓ AI 报价超出预算：只能压价，压不动就走。
        if float(ai_offer) > buyer_res:
            # ↓ 最后一轮仍超预算则走开。
            if round_no >= gt.MAX_ROUNDS:
                return {"decision": "walk", "target_price": None,
                        "reason_en": "The AI ask stays above your budget and time is up.",
                        "reason_zh": "AI 报价始终高于你的预算，时间也到了。"}
            # ↓ 否则继续压价到预算内。
            return {"decision": "counter", "target_price": round(min(buyer_res, fair_price), 2),
                    "reason_en": "The AI ask is above your budget; counter at or below your ceiling.",
                    "reason_zh": "AI 报价高于你的预算；在当前上限以内继续还价。"}
        # ↓ 报价不高于预算，继续判断是否优于公平价。
        if float(ai_offer) <= fair_price * 1.02:
            return {"decision": "accept", "target_price": round(float(ai_offer), 2),
                    "reason_en": "The AI ask is at or below the fair reference price and within your budget.",
                    "reason_zh": "AI 报价不高于公平参考价，也在你的预算内。"}
        # ↓ 最后一轮：报价仍在预算内，接受比空手而归更划算。
        if round_no >= gt.MAX_ROUNDS:
            return {"decision": "accept", "target_price": round(float(ai_offer), 2),
                    "reason_en": "This is the final round and the ask is still within your budget.",
                    "reason_zh": "已是最后一轮，报价仍在你的预算内。"}
        # ↓ 中间轮次：向公平价压价。
        target = max(seller_res, min(float(ai_offer) - 1.0, fair_price))
        return {"decision": "counter", "target_price": round(target, 2),
                "reason_en": "The ask is above the fair price; counter toward the fair reference.",
                "reason_zh": "报价高于公平价；向公平参考价继续还价。"}
    # ↓ 人类是卖家。
    if float(ai_offer) < seller_res:
        # ↓ 最后一轮仍低于底价则走开。
        if round_no >= gt.MAX_ROUNDS:
            return {"decision": "walk", "target_price": None,
                    "reason_en": "The AI bid stays below your floor price and time is up.",
                    "reason_zh": "AI 出价始终低于你的底价，时间也到了。"}
        # ↓ 否则继续抬价到底价以上。
        return {"decision": "counter", "target_price": round(max(seller_res, fair_price), 2),
                "reason_en": "The AI bid is below your floor; counter at or above your reservation.",
                "reason_zh": "AI 出价低于你的底价；在保留价以上继续还价。"}
    # ↓ 出价高于底价时判断是否达到公平价。
    if float(ai_offer) >= fair_price * 0.98:
        return {"decision": "accept", "target_price": round(float(ai_offer), 2),
                "reason_en": "The AI bid is at or above the fair reference price and above your floor.",
                "reason_zh": "AI 出价不低于公平参考价，也高于你的底价。"}
    # ↓ 最后一轮接受。
    if round_no >= gt.MAX_ROUNDS:
        return {"decision": "accept", "target_price": round(float(ai_offer), 2),
                "reason_en": "This is the final round and the bid is above your floor.",
                "reason_zh": "已是最后一轮，出价高于你的底价。"}
    # ↓ 中间轮次：抬价到公平价附近。
    target = min(buyer_res, max(float(ai_offer) + 1.0, fair_price))
    return {"decision": "counter", "target_price": round(target, 2),
            "reason_en": "The bid is below the fair price; counter toward the fair reference.",
            "reason_zh": "出价低于公平价；向公平参考价继续还价。"}


def _curve(offers: list[dict]) -> list[dict]:
    """把报价记录整理成让步曲线数据点。"""
    # ↓ 结果列表。
    points = []
    # ↓ 只保留有价格的记录。
    for offer in offers:
        # ↓ 价格为空时跳过（例如走开事件）。
        if offer.get("price") is None:
            continue
        # ↓ 追加一个点。
        points.append({
            "round": offer.get("round_no"),
            "actor": offer.get("actor"),
            "action": offer.get("action"),
            "price": round(float(offer.get("price") or 0.0), 2),
        })
    # ↓ 返回。
    return points


def _summary(row: dict, offers: list[dict], deal_price: float) -> dict:
    """构造最终成交摘要：价格、双方剩余、公平度与参考价对比。"""
    # ↓ 商品快照。
    item = json.loads(row["item_json"])
    # ↓ 保留价。
    res = _reservations(item, row["role"], float(row["budget"]))
    # ↓ 价格锚点。
    prices = res["prices"]
    # ↓ 卖家剩余。
    seller_surplus = max(0.0, float(deal_price) - res["seller_res"])
    # ↓ 买家剩余。
    buyer_surplus = max(0.0, res["buyer_res"] - float(deal_price))
    # ↓ 总剩余。
    total = seller_surplus + buyer_surplus
    # ↓ 买家份额。
    buyer_share = (buyer_surplus / total) if total > 0 else 0.5
    # ↓ 公平度。
    fairness = gt.fairness_score(buyer_share)
    # ↓ 贴现因子。
    deltas = _deltas(row["role"], _persona_public(row["persona_key"]))
    # ↓ Rubinstein 参考价。
    rub = gt.rubinstein_price(res["seller_res"], res["buyer_res"],
                              deltas["delta_buyer"], deltas["delta_seller"],
                              "seller" if row["role"] == "buyer" else "buyer")
    # ↓ 纳什参考价。
    nash = gt.nash_price(res["seller_res"], res["buyer_res"])
    # ↓ 轮次。
    rounds = max([o.get("round_no") or 0 for o in offers] or [0])
    # ↓ 生成双语摘要。
    pair = _phrase("final_deal", rounds,
                   en={"item": item.get("name_en"), "price": round(float(deal_price), 2),
                       "round": rounds, "fairness": fairness,
                       "saved": round(max(0.0, prices["ask"] - float(deal_price)), 2)},
                   zh={"item": item.get("name_zh"), "price": round(float(deal_price), 2),
                       "round": rounds, "fairness": fairness,
                       "saved": round(max(0.0, prices["ask"] - float(deal_price)), 2)})
    # ↓ 对摘要文本脱敏。
    masked = _mask_pair(pair)
    # ↓ 返回完整摘要。
    return {
        "deal_price": round(float(deal_price), 2),
        "rounds": rounds,
        "seller_reservation": round(res["seller_res"], 2),
        "buyer_reservation": round(res["buyer_res"], 2),
        "seller_surplus": round(seller_surplus, 2),
        "buyer_surplus": round(buyer_surplus, 2),
        "total_surplus": round(total, 2),
        "buyer_share": round(buyer_share, 4),
        "seller_share": round(1.0 - buyer_share, 4),
        "fairness": fairness,
        "savings_vs_ask": round(max(0.0, prices["ask"] - float(deal_price)), 2),
        "rubinstein_price": (rub or {}).get("price"),
        "nash_price": (nash or {}).get("price"),
        "text": {"en": masked["en"], "zh": masked["zh"]},
        "privacy_hits": masked["hits"],
    }


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 谈判主表：一场人机谈判对应一行。
         CREATE TABLE IF NOT EXISTS bargain_negotiations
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
             item_id
             TEXT
             NOT
             NULL,          -- 商品 id
             item_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 商品快照
             role
             TEXT
             NOT
             NULL
             DEFAULT
             'buyer',       -- 人类角色：buyer / seller
             budget
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 人类保留价（预算或底价）
             persona_key
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- AI 人格
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'active',      -- active / deal / walked
             round
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 下一轮的轮次编号
             last_human_offer
             REAL,          -- 人类最近报价
             last_ai_offer
             REAL,          -- AI 最近报价
             deal_price
             REAL,          -- 成交价
             fairness
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 公平度 0-100
             summary_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 成交摘要
             meta_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 价格与 ZOPA 快照
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 更新时间
         );
-- ↓ 报价流水表：每条消息一行，文本已脱敏。
         CREATE TABLE IF NOT EXISTS bargain_offers
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             negotiation_id
             INTEGER
             NOT
             NULL,          -- 所属谈判
             round_no
             INTEGER
             NOT
             NULL,          -- 轮次
             actor
             TEXT
             NOT
             NULL,          -- human / ai / system
             action
             TEXT
             NOT
             NULL,          -- offer / accept / walk / deal
             price
             REAL,          -- 报价（可为空）
             text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 当前语言文本（已脱敏）
             state_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 双语文案、隐私统计与模型细节
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             negotiation_id
         ) REFERENCES bargain_negotiations
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_bargain_neg_user ON bargain_negotiations(user_id, id DESC);
-- ↓ 按谈判查询报价流水。
         CREATE INDEX IF NOT EXISTS idx_bargain_offers_neg ON bargain_offers(negotiation_id, id); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表（IF NOT EXISTS 保证幂等）。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建表并写入一条演示成交记录（仅当表为空）。

    为什么只写一条：历史页需要内容，但太多假数据会干扰统计；
    一条完整的成交记录既能展示聊天回放，也能让公平度/统计图表有数据。
    """
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有数据则直接返回，避免重复插入。
    count = conn.execute("SELECT COUNT(*) FROM bargain_negotiations").fetchone()[0]
    # ↓ 非空返回。
    if count:
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户则不插入。
    if not demo:
        return
    # ↓ 使用 iPad 作为示例商品。
    item = ITEMS.get("ipad9")
    # ↓ 商品不存在（数据文件缺失）则不插入。
    if not item:
        return
    # ↓ 买家预算按商品上限。
    budget = round(gt.item_prices(item)["ceiling"], 2)
    # ↓ AI 卖家人格。
    persona_key = item.get("seller_persona", "")
    # ↓ 价格与区间快照。
    res = _reservations(item, "buyer", budget)
    # ↓ 创建时间。
    now = db.now_iso()
    # ↓ 插入谈判主记录（先留空摘要，稍后回填）。
    cur = conn.execute(
        "INSERT INTO bargain_negotiations(user_id, item_id, item_json, role, budget, persona_key, status, round, last_human_offer, last_ai_offer, deal_price, fairness, summary_json, meta_json, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (demo[0], item["id"], json.dumps(_snapshot(item), ensure_ascii=False), "buyer", budget, persona_key,
         "deal", 9, 1370.0, 1370.0, 1370.0, 0.0, "{}",
         json.dumps({"prices": res["prices"], "zopa": res["zopa"]}, ensure_ascii=False), now, now),
    )
    # ↓ 谈判 id。
    neg_id = cur.lastrowid
    # ↓ 示例报价序列：(轮次, 角色, 动作, 价格, 句式类别, 句式下标)。
    sequence = [
        (1, "ai", "offer", 1680.0, "opening_seller", 0),
        (2, "human", "offer", 1180.0, "counter_small", 0),
        (3, "ai", "offer", 1580.0, "counter_small", 0),
        (4, "human", "offer", 1280.0, "counter_large", 0),
        (5, "ai", "offer", 1480.0, "counter_small", 1),
        (6, "human", "offer", 1340.0, "counter_small", 1),
        (7, "ai", "offer", 1420.0, "counter_large", 0),
        (8, "human", "offer", 1370.0, "counter_small", 2),
        (9, "ai", "accept", 1370.0, "accept", 0),
    ]
    # ↓ 见证人：AI 是卖家，人类是买家。
    for round_no, actor, action, price, category, index in sequence:
        # ↓ 生成双语文本。
        if actor == "human":
            # ↓ 人类消息不依赖句式库，直接写一句可读文本。
            pair = {"en": "I can offer " + str(price) + " for the " + item["name_en"] + ".",
                    "zh": "这个" + item["name_zh"] + "我可以出 " + str(price) + "。"}
        else:
            # ↓ AI 消息使用句式模板。
            pair = _phrase(category, index,
                           en={"item": item["name_en"], "price": price, "floor": res["seller_res"],
                               "cost": res["prices"]["cost"], "round": round_no, "pct": 12},
                           zh={"item": item["name_zh"], "price": price, "floor": res["seller_res"],
                               "cost": res["prices"]["cost"], "round": round_no, "pct": 12})
        # ↓ 脱敏。
        masked = _mask_pair(pair)
        # ↓ 当前语言文本（示例默认英文）。
        text = masked["en"]
        # ↓ 元数据。
        state = {"text": {"en": masked["en"], "zh": masked["zh"]},
                 "privacy": masked["hits"], "meta": {"seed": True}}
        # ↓ 插入流水。
        conn.execute(
            "INSERT INTO bargain_offers(negotiation_id, round_no, actor, action, price, text, state_json, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (neg_id, round_no, actor, action, price, text, json.dumps(state, ensure_ascii=False), now),
        )
    # ↓ 重新读取主记录并生成摘要。
    row = dict(conn.execute("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,)).fetchone())
    # ↓ 报价列表（用于摘要轮次）。
    offers = [{"round_no": r[0], "price": r[1]} for r in conn.execute(
        "SELECT round_no, price FROM bargain_offers WHERE negotiation_id=? ORDER BY id", (neg_id,)).fetchall()]
    # ↓ 摘要。
    summary = _summary(row, offers, 1370.0)
    # ↓ 回填成交价、公平度与摘要。
    conn.execute("UPDATE bargain_negotiations SET deal_price=?, fairness=?, summary_json=?, updated_at=? WHERE id=?",
                 (1370.0, summary["fairness"], json.dumps(summary, ensure_ascii=False), now, neg_id))


# ------------------------------ 读写辅助 ------------------------------

def _owned(neg_id: int) -> dict | None:
    """读取谈判并校验归属：普通用户只能访问自己的，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM bargain_negotiations WHERE id = ?", (neg_id,), one=True)
    # ↓ 不存在返回 None。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属不符视为不存在，避免泄露“记录存在”的信息。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _offer_rows(neg_id: int) -> list[dict]:
    """读取一场谈判的全部报价流水，按时间正序。"""
    # ↓ 参数化查询。
    return db.query("SELECT * FROM bargain_offers WHERE negotiation_id = ? ORDER BY id", (neg_id,))


def _parse_state(row: dict) -> dict:
    """解析报价行的 state_json，失败时返回空结构。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        return json.loads(row.get("state_json") or "{}")
    except Exception:
        # ↓ 失败返回空。
        return {}


def _offer_payload(row: dict, locale: str = "en") -> dict:
    """把报价行转为前端结构：按语言取文本并再次脱敏。"""
    # ↓ 解析状态。
    state = _parse_state(row)
    # ↓ 双语文案。
    pair = state.get("text") or {"en": row.get("text", ""), "zh": row.get("text", "")}
    # ↓ 两种语言都在展示前再脱敏一次（纵深防御）。
    text_en = gt.mask_privacy(pair.get("en") or pair.get("zh") or "")["text"]
    # ↓ 中文。
    text_zh = gt.mask_privacy(pair.get("zh") or pair.get("en") or "")["text"]
    # ↓ 取当前语言；缺失时回退英文。
    text = text_zh if locale == "zh" else text_en
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "round": row.get("round_no"),
        "actor": row.get("actor"),
        "action": row.get("action"),
        "price": None if row.get("price") is None else round(float(row.get("price")), 2),
        "text": text,
        "texts": {"en": text_en, "zh": text_zh},
        "privacy_hits": state.get("privacy") or {},
        "meta": (state.get("meta") or {}),
        "created_at": row.get("created_at"),
    }


def _state_for(row: dict, offers: list[dict], locale: str = "en") -> dict:
    """计算当前谈判状态：区间、公平度、成交概率、建议与模型细节。"""
    # ↓ 商品快照。
    item = json.loads(row["item_json"])
    # ↓ 保留价与区间。
    res = _reservations(item, row["role"], float(row["budget"]))
    # ↓ 价格锚点。
    prices = res["prices"]
    # ↓ 区间宽度。
    width = res["zopa"]["width"]
    # ↓ AI 人格。
    persona = _persona_public(row["persona_key"])
    # ↓ 贴现因子。
    deltas = _deltas(row["role"], persona)
    # ↓ Rubinstein 参考价。
    rub = gt.rubinstein_price(res["seller_res"], res["buyer_res"],
                              deltas["delta_buyer"], deltas["delta_seller"],
                              "seller" if row["role"] == "buyer" else "buyer")
    # ↓ 纳什参考价。
    nash = gt.nash_price(res["seller_res"], res["buyer_res"])
    # ↓ 最近的人类报价。
    human_offer = None if row.get("last_human_offer") is None else round(float(row["last_human_offer"]), 2)
    # ↓ 最近的 AI 报价。
    ai_offer = None if row.get("last_ai_offer") is None else round(float(row["last_ai_offer"]), 2)
    # ↓ 成交价。
    deal_price = None if row.get("deal_price") is None else round(float(row["deal_price"]), 2)
    # ↓ 成交概率：已成交记 1，已走开记 0，否则用逻辑函数估计。
    if row["status"] == "deal":
        probability = 1.0
    elif row["status"] == "walked":
        probability = 0.0
    else:
        # ↓ 用双方最近报价估计；缺少一方时用公平价代替。
        fair = float((rub or {}).get("price") or (nash or {}).get("price") or prices["ask"])
        offer_a = human_offer if human_offer is not None else fair
        offer_b = ai_offer if ai_offer is not None else fair
        probability = gt.deal_probability(int(row["round"]), offer_a, offer_b, width,
                                          float(persona.get("discount") or HUMAN_DISCOUNT))
        # ↓ 人类还没有正式出价时，模型缺一侧信息，概率不应过于乐观。
        if human_offer is None:
            probability = min(float(probability), 0.35)
    # ↓ 预期成交价：已成交用成交价，否则取双方报价中点并夹在区间内。
    if deal_price is not None:
        projected = deal_price
    else:
        fair = float((rub or {}).get("price") or (nash or {}).get("price") or prices["ask"])
        a = human_offer if human_offer is not None else fair
        b = ai_offer if ai_offer is not None else fair
        projected = gt.clamp((float(a) + float(b)) / 2.0, res["seller_res"], res["buyer_res"]) if width > 0 else fair
    # ↓ 买家份额与公平度。
    if width > 0:
        buyer_share = gt.clamp((res["buyer_res"] - float(projected)) / width, 0.0, 1.0)
    else:
        buyer_share = 0.5
    # ↓ 公平度。
    fairness = gt.fairness_score(buyer_share) if width > 0 else 0.0
    # ↓ 建议。
    recommendation = _recommendation(row["role"], item, float(row["budget"]), int(row["round"]),
                                     human_offer, ai_offer, rub, nash, row["status"])
    # ↓ 当前 Q 状态键：轮次、差距、人格。
    ai_side = "seller" if row["role"] == "buyer" else "buyer"
    own_res = res["seller_res"] if ai_side == "seller" else res["buyer_res"]
    opponent = human_offer if human_offer is not None else prices["ask"]
    gap_ratio = abs(float(opponent) - float(own_res)) / max(1.0, width)
    state_key = gt.encode_state(int(row["round"]), gap_ratio, PERSONA_INDEX.get(row["persona_key"], 0))
    # ↓ Q 值。
    q_values = QAGENT.values(state_key)
    # ↓ 隐私统计。
    privacy_total = 0
    # ↓ 累加每条流水的命中数。
    for offer in offers:
        # ↓ 解析状态。
        state = _parse_state(offer)
        # ↓ 隐私统计字典。
        hits = state.get("privacy") or {}
        # ↓ 累加。
        privacy_total += sum(int(v) for v in hits.values()) if isinstance(hits, dict) else 0
    # ↓ 摘要。
    try:
        summary = json.loads(row.get("summary_json") or "{}")
    except Exception:
        summary = {}
    # ↓ 摘要文本按语言取值并再次脱敏。
    if summary.get("text"):
        # ↓ 摘要保存的是双语对。
        pair = summary["text"]
        # ↓ 两种语言都脱敏。
        text_en = gt.mask_privacy(pair.get("en") or pair.get("zh") or "")["text"]
        # ↓ 中文。
        text_zh = gt.mask_privacy(pair.get("zh") or pair.get("en") or "")["text"]
        # ↓ 供前端切换语言使用。
        summary["texts"] = {"en": text_en, "zh": text_zh}
        # ↓ 当前语言文本。
        summary["text"] = text_zh if locale == "zh" else text_en
    # ↓ 返回完整状态。
    return {
        "round": int(row["round"]),
        "max_rounds": gt.MAX_ROUNDS,
        "status": row["status"],
        "role": row["role"],
        "budget": round(float(row["budget"]), 2),
        "item": _item_public(item),
        "ai_persona": persona,
        "human_persona": {"key": "you", "discount": HUMAN_DISCOUNT, "name_en": "You", "name_zh": "你"},
        "seller_reservation": round(res["seller_res"], 2),
        "buyer_reservation": round(res["buyer_res"], 2),
        "zopa": res["zopa"],
        "rubinstein": rub,
        "nash": nash,
        "deltas": deltas,
        "last_human_offer": human_offer,
        "last_ai_offer": ai_offer,
        "deal_price": deal_price,
        "deal_probability": probability,
        "fairness": {"score": fairness, "buyer_share": round(buyer_share, 4), "projected_price": round(projected, 2)},
        "walk_away": recommendation,
        "curve": _curve(offers),
        "agent": {
            "state_key": state_key,
            "q_values": [round(float(v), 4) for v in q_values],
            "source": "qtable" if QAGENT.has_signal(state_key) else "heuristic",
        },
        "privacy": {
            "masked_total": privacy_total,
            "notice": _phrase("privacy", 0,
                              en={}, zh={}),
        },
        "summary": summary,
    }


def _negotiation_payload(row: dict, locale: str = "en") -> dict:
    """把谈判主记录与流水组装成前端可直接渲染的结构。"""
    # ↓ 报价流水。
    offers = _offer_rows(row["id"])
    # ↓ 商品快照。
    item = json.loads(row["item_json"])
    # ↓ 状态。
    state = _state_for(row, offers, locale)
    # ↓ 返回。
    return {
        "id": row["id"],
        "item": _item_public(item),
        "role": row["role"],
        "budget": round(float(row["budget"]), 2),
        "persona_key": row["persona_key"],
        "persona": _persona_public(row["persona_key"]),
        "status": row["status"],
        "round": row["round"],
        "deal_price": state["deal_price"],
        "fairness": row["fairness"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "offers": [_offer_payload(o, locale) for o in offers],
        "messages": [_offer_payload(o, locale) for o in offers],
        "state": state,
        "summary": state["summary"],
    }


def _insert_offer(neg_id: int, round_no: int, actor: str, action: str,
                  price: float | None, pair: dict, meta: dict | None = None,
                  locale: str = "en") -> int:
    """插入一条报价流水，统一做脱敏并保存双语文案。"""
    # ↓ 脱敏双语文本。
    masked = _mask_pair(pair)
    # ↓ 当前语言文本。
    text = masked.get(locale) or masked.get("en") or ""
    # ↓ 状态 JSON。
    state = {
        "text": {"en": masked["en"], "zh": masked["zh"]},
        "privacy": masked["hits"],
        "meta": meta or {},
    }
    # ↓ 写入数据库。
    return db.execute(
        "INSERT INTO bargain_offers(negotiation_id, round_no, actor, action, price, text, state_json, created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (neg_id, round_no, actor, action, None if price is None else round(float(price), 2),
         text, json.dumps(state, ensure_ascii=False), db.now_iso()),
    )


def _locale() -> str:
    """读取请求中的语言参数，只允许 en / zh。"""
    # ↓ 优先级：JSON 体 -> 查询参数 -> 默认英文。
    body = request.get_json(silent=True) or {}
    # ↓ 取语言。
    value = body.get("locale") or request.args.get("locale") or "en"
    # ↓ 规范化。
    return "zh" if str(value).lower().startswith("zh") else "en"


def _mark_deal(row: dict, deal_price: float, offers: list[dict]) -> dict:
    """把谈判标记为成交，计算并保存摘要。"""
    # ↓ 摘要。
    summary = _summary(row, offers, deal_price)
    # ↓ 更新主记录。
    db.execute(
        "UPDATE bargain_negotiations SET status='deal', deal_price=?, fairness=?, summary_json=?, updated_at=? WHERE id=?",
        (round(float(deal_price), 2), summary["fairness"], json.dumps(summary, ensure_ascii=False), db.now_iso(),
         row["id"]),
    )
    # ↓ 返回摘要。
    return summary


def _mark_walked(row: dict) -> None:
    """把谈判标记为无成交结束。"""
    # ↓ 更新状态。
    db.execute("UPDATE bargain_negotiations SET status='walked', updated_at=? WHERE id=?",
               (db.now_iso(), row["id"]))


# ------------------------------ 路由：商品与开始 ------------------------------

@bp.get("/items")
@login_required
def list_items():
    """返回全部二手商品与默认人格，供谈判页和模拟器使用。"""
    # ↓ 逐个转成前端结构。
    items = [_item_public(item) for item in ITEMS.values()]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "personas": [_persona_public(p["key"]) for p in PERSONAS]})


@bp.post("/start")
@login_required
def start_negotiation():
    """创建一场人机谈判，并让 AI 先给出锚定报价。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 商品 id。
    item_id = str(data.get("item_id", "")).strip()
    # ↓ 校验商品。
    item = ITEMS.get(item_id)
    # ↓ 不存在返回 404。
    if not item:
        return jsonify({"ok": False, "error": "item_not_found", "message": "Unknown item."}), 404
    # ↓ 角色，只允许 buyer / seller。
    role = "seller" if str(data.get("role", "")).lower() == "seller" else "buyer"
    # ↓ 价格参数。
    prices = gt.item_prices(item)
    # ↓ 默认预算：买家取商品上限，卖家取商品底价。
    default_budget = prices["ceiling"] if role == "buyer" else prices["floor"]
    # ↓ 读取预算并夹在合理区间。
    budget = gt.clamp(_money(data.get("budget") or default_budget), 1.0, 10_000_000.0)
    # ↓ AI 人格：人类买 -> AI 卖；人类卖 -> AI 买。
    persona_key = item.get("seller_persona", "") if role == "buyer" else item.get("buyer_persona", "")
    # ↓ 人格记录。
    persona = PERSONA_MAP.get(persona_key) or _persona_public(persona_key)
    # ↓ 保留价与区间。
    res = _reservations(item, role, budget)
    # ↓ 当前语言。
    locale = _locale()
    # ↓ AI 开场价：卖家按标价锚定，买家按低比例开局。
    if role == "buyer":
        # ↓ AI 卖家锚定标价（可略高于标价）。
        opening = round(min(prices["ask"] * float(persona.get("opening_ratio") or 1.0), prices["ask"] * 1.1), 2)
        # ↓ 不能低于卖家底价。
        opening = max(opening, res["seller_res"])
        # ↓ 开场句式。
        pair = _phrase("opening_seller", 0,
                       en={"item": item["name_en"], "price": opening},
                       zh={"item": item["name_zh"], "price": opening})
    else:
        # ↓ AI 买家低价开局。
        opening = round(prices["ask"] * float(persona.get("opening_ratio") or 0.55), 2)
        # ↓ 不能高于买家上限。
        opening = min(opening, res["buyer_res"])
        # ↓ 开场句式。
        pair = _phrase("opening_buyer", 0,
                       en={"item": item["name_en"], "price": opening},
                       zh={"item": item["name_zh"], "price": opening})
    # ↓ 创建时间。
    now = db.now_iso()
    # ↓ 插入主记录：next round = 2（第 1 轮已被 AI 开场占用）。
    neg_id = db.execute(
        "INSERT INTO bargain_negotiations(user_id, item_id, item_json, role, budget, persona_key, status, round, last_human_offer, last_ai_offer, deal_price, fairness, summary_json, meta_json, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,'active',2,NULL,?,NULL,0,'{}',?,?,?)",
        (g.user["id"], item_id, json.dumps(_snapshot(item), ensure_ascii=False), role, budget, persona_key,
         opening, json.dumps({"prices": prices, "zopa": res["zopa"]}, ensure_ascii=False), now, now),
    )
    # ↓ 插入 AI 开场报价。
    _insert_offer(neg_id, 1, "ai", "offer", opening, pair, {"opening": True}, locale)
    # ↓ 审计。
    db.write_audit("bargain.start", "neg=" + str(neg_id) + " item=" + item_id + " role=" + role)
    # ↓ 读取主记录并返回完整状态。
    row = db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "negotiation_id": neg_id, "negotiation": _negotiation_payload(row, locale)})


# ------------------------------ 路由：人机出价 ------------------------------

@bp.post("/offer")
@login_required
def make_offer():
    """处理人类报价 / 接受 / 走开，并生成 AI 的下一步回应。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 谈判 id。
    neg_id = int(data.get("negotiation_id") or 0)
    # ↓ 读取并校验归属。
    row = _owned(neg_id)
    # ↓ 不存在返回 404。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Negotiation not found."}), 404
    # ↓ 已结束的谈判不能继续。
    if row["status"] != "active":
        return jsonify({"ok": False, "error": "finished", "message": "This negotiation has already ended.",
                        "negotiation": _negotiation_payload(row, _locale())}), 400
    # ↓ 当前语言。
    locale = _locale()
    # ↓ 人类动作，默认报价。
    action = str(data.get("action") or "offer").lower()
    # ↓ 商品快照。
    item = json.loads(row["item_json"])
    # ↓ 保留价。
    res = _reservations(item, row["role"], float(row["budget"]))
    # ↓ 人类角色对应的 AI 角色。
    ai_side = "seller" if row["role"] == "buyer" else "buyer"
    # ↓ 当前轮次。
    round_no = int(row["round"])
    # -------------------- 人类接受 --------------------
    if action == "accept":
        # ↓ 没有 AI 报价时无法接受。
        if row["last_ai_offer"] is None:
            return jsonify({"ok": False, "error": "no_offer", "message": "There is no AI offer to accept."}), 400
        # ↓ 成交价 = AI 最近报价。
        deal_price = round(float(row["last_ai_offer"]), 2)
        # ↓ 人类接受消息。
        pair = _phrase("accept", 0,
                       en={"item": item["name_en"], "price": deal_price},
                       zh={"item": item["name_zh"], "price": deal_price})
        # ↓ 插入流水。
        _insert_offer(neg_id, round_no, "human", "accept", deal_price, pair, {}, locale)
        # ↓ 标记成交。
        summary = _mark_deal(row, deal_price, _offer_rows(neg_id))
        # ↓ 审计。
        db.write_audit("bargain.deal", "neg=" + str(neg_id) + " price=" + str(deal_price))
        # ↓ 重新读取并返回。
        row = db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True)
        # ↓ 返回。
        return jsonify({"ok": True, "deal": True, "summary": summary,
                        "negotiation": _negotiation_payload(row, locale)})
    # -------------------- 人类走开 --------------------
    if action == "walk":
        # ↓ 走开消息。
        pair = _phrase("walk", 0,
                       en={"item": item["name_en"]},
                       zh={"item": item["name_zh"]})
        # ↓ 插入流水。
        _insert_offer(neg_id, round_no, "human", "walk", None, pair, {}, locale)
        # ↓ 标记结束。
        _mark_walked(row)
        # ↓ 审计。
        db.write_audit("bargain.walk", "neg=" + str(neg_id))
        # ↓ 重新读取。
        row = db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True)
        # ↓ 返回。
        return jsonify({"ok": True, "deal": False, "walked": True,
                        "negotiation": _negotiation_payload(row, locale)})
    # -------------------- 人类报价 --------------------
    # ↓ 报价。
    price = _money(data.get("price"))
    # ↓ 必须为正数。
    if price <= 0:
        return jsonify({"ok": False, "error": "bad_price", "message": "Please enter a positive price."}), 400
    # ↓ 金额上限，防止误输入超大数。
    if price > 10_000_000:
        return jsonify({"ok": False, "error": "bad_price", "message": "Price is too large."}), 400
    # ↓ 备注（可选）。
    note = str(data.get("note", "")).strip()[:500]
    # ↓ 人类消息：优先使用备注，否则自动生成一句。
    if note:
        pair = _text_pair(note, locale)
    else:
        pair = {"en": "I offer " + str(round(price, 2)) + " for the " + item["name_en"] + ".",
                "zh": "这个" + item["name_zh"] + "我可以出 " + str(round(price, 2)) + "。"}
    # ↓ 插入人类报价（轮次 = 当前轮）。
    _insert_offer(neg_id, round_no, "human", "offer", price, pair, {}, locale)
    # ↓ 更新主记录的人类最近报价与下一轮。
    db.execute("UPDATE bargain_negotiations SET last_human_offer=?, round=?, updated_at=? WHERE id=?",
               (price, round_no + 1, db.now_iso(), neg_id))
    # ↓ 重新读取人类报价后的状态。
    row = db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True)
    # -------------------- AI 判断 --------------------
    # ↓ 人类报价对 AI 是否可接受。
    acceptable = (price >= res["seller_res"]) if ai_side == "seller" else (price <= res["buyer_res"])
    # ↓ 轮次耗尽：如果不可接受则走开，可接受则成交。
    if round_no >= gt.MAX_ROUNDS:
        if acceptable:
            # ↓ AI 接受。
            pair = _phrase("accept", 1,
                           en={"item": item["name_en"], "price": price},
                           zh={"item": item["name_zh"], "price": price})
            # ↓ 插入。
            _insert_offer(neg_id, round_no + 1, "ai", "accept", price, pair, {"reason": "deadline"}, locale)
            # ↓ 成交。
            summary = _mark_deal(row, price, _offer_rows(neg_id))
            # ↓ 审计。
            db.write_audit("bargain.deal", "neg=" + str(neg_id) + " price=" + str(price))
            # ↓ 返回。
            return jsonify({"ok": True, "deal": True, "summary": summary,
                            "negotiation": _negotiation_payload(
                                db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True),
                                locale)})
        # ↓ 不可接受且没有时间，AI 走开。
        pair = _phrase("walk", 1,
                       en={"item": item["name_en"]},
                       zh={"item": item["name_zh"]})
        # ↓ 插入。
        _insert_offer(neg_id, round_no + 1, "ai", "walk", None, pair, {"reason": "deadline"}, locale)
        # ↓ 标记结束。
        _mark_walked(row)
        # ↓ 审计。
        db.write_audit("bargain.ai_walk", "neg=" + str(neg_id) + " price=" + str(price))
        # ↓ 返回。
        return jsonify({"ok": True, "deal": False, "walked": True,
                        "negotiation": _negotiation_payload(
                            db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True), locale)})
    # ↓ 计算 Q 状态：AI 视角的轮次、差距与人格。
    own_res = res["seller_res"] if ai_side == "seller" else res["buyer_res"]
    width = max(1.0, res["zopa"]["width"])
    gap_ratio = abs(price - own_res) / width
    state_key = gt.encode_state(round_no + 1, gap_ratio, PERSONA_INDEX.get(row["persona_key"], 0))
    # ↓ 合法动作掩码。
    valid = [bool(acceptable), True, True, True]
    # ↓ 查 Q 表。
    action_index = QAGENT.best_action(state_key, valid)
    # ↓ 没有训练信号时用启发式。
    source = "qtable"
    if not QAGENT.has_signal(state_key):
        action_index = gt.heuristic_action(ai_side, round_no + 1, price, own_res, width,
                                           _persona_public(row["persona_key"]))
        # ↓ 启发式可能返回接受，但不可接受时必须还价。
        if action_index == gt.ACTION_INDEX["accept"] and not acceptable:
            action_index = gt.ACTION_INDEX["counter_small"]
        # ↓ 标记来源。
        source = "heuristic"
    # ↓ 直接接受：人类报价已满足 AI 保留价，且策略选择接受。
    if action_index == gt.ACTION_INDEX["accept"] and acceptable:
        # ↓ 接受句式。
        pair = _phrase("accept", 2,
                       en={"item": item["name_en"], "price": price},
                       zh={"item": item["name_zh"], "price": price})
        # ↓ 插入。
        _insert_offer(neg_id, round_no + 1, "ai", "accept", price, pair, {"source": source}, locale)
        # ↓ 成交。
        summary = _mark_deal(row, price, _offer_rows(neg_id))
        # ↓ 审计。
        db.write_audit("bargain.deal", "neg=" + str(neg_id) + " price=" + str(price))
        # ↓ 返回。
        return jsonify({"ok": True, "deal": True, "summary": summary,
                        "negotiation": _negotiation_payload(
                            db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True), locale)})
    # ↓ 走开。
    if action_index == gt.ACTION_INDEX["walk"]:
        # ↓ 句式。
        pair = _phrase("walk", 2,
                       en={"item": item["name_en"]},
                       zh={"item": item["name_zh"]})
        # ↓ 插入。
        _insert_offer(neg_id, round_no + 1, "ai", "walk", None, pair, {"source": source}, locale)
        # ↓ 标记结束。
        _mark_walked(row)
        # ↓ 审计。
        db.write_audit("bargain.ai_walk", "neg=" + str(neg_id))
        # ↓ 返回。
        return jsonify({"ok": True, "deal": False, "walked": True,
                        "negotiation": _negotiation_payload(
                            db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True), locale)})
    # ↓ 计算还价动作名。
    counter_action = gt.INDEX_ACTION[action_index]
    # ↓ 极小极大规划：评估对手强硬时的最坏结果。
    plan = gt.minimax_plan(ai_side, price, own_res,
                           res["buyer_res"] if ai_side == "seller" else res["seller_res"],
                           width, round_no + 1, float(row["last_ai_offer"] or row["budget"]),
                           float(_persona_public(row["persona_key"]).get("discount") or HUMAN_DISCOUNT))
    # ↓ 安全护栏：Q 想在早期大幅让步，但极小极大显示小让步最坏情况更好时，改为小让步。
    if counter_action == "counter_large" and plan["best_action"] == "counter_small" and round_no <= 6:
        # ↓ 找出两种还价的最坏情况差值。
        values = {row2["action"]: row2.get("worst_case", -9) for row2 in plan["evaluations"]}
        # ↓ 差值明显时降级。
        if values.get("counter_small", -9) - values.get("counter_large", -9) > 0.15:
            counter_action = "counter_small"
            source = source + "+minimax"
    # ↓ 基于 AI 最近报价计算新报价。
    current = float(row["last_ai_offer"] if row["last_ai_offer"] is not None else row["budget"])
    new_price = gt.counter_price(ai_side, current, own_res, counter_action, width)
    # ↓ 防止交叉：AI 卖家的新报价若低于人类报价，就直接接受人类报价。
    if ai_side == "seller" and new_price <= price:
        new_price = price
    # ↓ AI 买家的新报价若高于人类报价，也直接接受人类报价。
    if ai_side == "buyer" and new_price >= price:
        new_price = price
    # ↓ 选择还价句式：小幅/大幅。
    category = "counter_small" if counter_action == "counter_small" else "counter_large"
    # ↓ 计算让步比例用于文案。
    concession_pct = 15 if counter_action == "counter_small" else 45
    # ↓ 生成句式。
    pair = _phrase(category, round_no,
                   en={"item": item["name_en"], "price": round(new_price, 2),
                       "floor": round(own_res, 2), "cost": res["prices"]["cost"], "pct": concession_pct},
                   zh={"item": item["name_zh"], "price": round(new_price, 2),
                       "floor": round(own_res, 2), "cost": res["prices"]["cost"], "pct": concession_pct})
    # ↓ 插入 AI 报价。
    _insert_offer(neg_id, round_no + 1, "ai", "offer", new_price, pair,
                  {"source": source, "q_values": [round(v, 4) for v in QAGENT.values(state_key)],
                   "minimax": plan}, locale)
    # ↓ 更新主记录的 AI 最近报价与下一轮。
    db.execute("UPDATE bargain_negotiations SET last_ai_offer=?, round=?, updated_at=? WHERE id=?",
               (new_price, round_no + 2, db.now_iso(), neg_id))
    # ↓ 检查双方报价是否交叉：交叉即成交。
    human_offer = float(row["last_human_offer"] or price)
    # ↓ 买家报价 >= 卖家报价说明双方都能接受。
    if (ai_side == "seller" and human_offer >= new_price) or (ai_side == "buyer" and human_offer <= new_price):
        # ↓ 成交价取对人类更有利的一侧（卖家报低价时用卖家价）。
        deal_price = new_price if ai_side == "seller" else human_offer
        # ↓ 摘要。
        summary = _mark_deal(row, deal_price, _offer_rows(neg_id))
        # ↓ 审计。
        db.write_audit("bargain.deal", "neg=" + str(neg_id) + " price=" + str(deal_price))
        # ↓ 返回。
        return jsonify({"ok": True, "deal": True, "summary": summary,
                        "negotiation": _negotiation_payload(
                            db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True), locale)})
    # ↓ 审计。
    db.write_audit("bargain.offer", "neg=" + str(neg_id) + " human=" + str(price) + " ai=" + str(new_price))
    # ↓ 返回最新状态。
    row = db.query("SELECT * FROM bargain_negotiations WHERE id=?", (neg_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "deal": False, "negotiation": _negotiation_payload(row, locale)})


# ------------------------------ 路由：AI 对 AI 模拟 ------------------------------

@bp.post("/auto")
@login_required
def auto_negotiate():
    """让两个 Q-Learning 智能体自动谈判一场，返回完整时间线与结果。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 商品。
    item = ITEMS.get(str(data.get("item_id", "")).strip())
    # ↓ 不存在。
    if not item:
        return jsonify({"ok": False, "error": "item_not_found", "message": "Unknown item."}), 404
    # ↓ 卖家人格：允许前端指定，默认商品配置。
    seller_key = str(data.get("seller_persona") or item.get("seller_persona", ""))
    # ↓ 买家人格。
    buyer_key = str(data.get("buyer_persona") or item.get("buyer_persona", ""))
    # ↓ 校验人格存在。
    seller_persona = PERSONA_MAP.get(seller_key) or PERSONA_MAP.get(item.get("seller_persona", "")) or PERSONAS[0]
    # ↓ 校验买家。
    buyer_persona = PERSONA_MAP.get(buyer_key) or PERSONA_MAP.get(item.get("buyer_persona", "")) or PERSONAS[-1]
    # ↓ 轮数上限。
    max_rounds = int(gt.clamp(int(data.get("max_rounds") or gt.MAX_ROUNDS), 4, gt.MAX_ROUNDS))
    # ↓ 随机种子。
    seed = int(data.get("seed") or random.randint(1, 999999))
    # ↓ 当前语言。
    locale = _locale()
    # ↓ 调用核心模拟。
    result = gt.simulate_duel(item, seller_persona, buyer_persona, QAGENT, PERSONAS,
                              max_rounds=max_rounds, seed=seed)
    # ↓ 商品价格。
    prices = gt.item_prices(item)
    # ↓ 区间。
    zone = gt.zopa(prices["floor"], prices["ceiling"])
    # ↓ 双语文案时间线。
    transcript = []
    # ↓ 上一条同角色报价，用于判断让步幅度。
    last_offer = {"seller": None, "buyer": None}
    # ↓ 遍历事件。
    for event in result["events"]:
        # ↓ 动作。
        action = event["action"]
        # ↓ 角色。
        actor = event["actor"]
        # ↓ 价格。
        price = event.get("price")
        # ↓ 默认文本。
        pair = {"en": "", "zh": ""}
        # ↓ 开场报价。
        if action == "offer" and actor == "seller" and event["round"] == 1:
            pair = _phrase("opening_seller", 1,
                           en={"item": item["name_en"], "price": price},
                           zh={"item": item["name_zh"], "price": price})
        elif action == "offer" and actor == "buyer" and last_offer["buyer"] is None:
            pair = _phrase("opening_buyer", 1,
                           en={"item": item["name_en"], "price": price},
                           zh={"item": item["name_zh"], "price": price})
        elif action == "offer":
            # ↓ 根据让步比例选择小/大让步句式。
            previous = last_offer.get(actor)
            # ↓ 默认小让步。
            category = "counter_small"
            # ↓ 计算让步占剩余空间比例。
            if previous is not None and zone["width"] > 0:
                # ↓ 变化量。
                change = abs(float(price) - float(previous))
                # ↓ 超过区间 20% 视为大步。
                if change / zone["width"] > 0.2:
                    category = "counter_large"
            # ↓ 生成句式。
            pair = _phrase(category, event["round"],
                           en={"item": item["name_en"], "price": price, "floor": prices["floor"],
                               "cost": prices["cost"], "pct": 30},
                           zh={"item": item["name_zh"], "price": price, "floor": prices["floor"],
                               "cost": prices["cost"], "pct": 30})
        elif action == "accept":
            pair = _phrase("accept", event["round"],
                           en={"item": item["name_en"], "price": price},
                           zh={"item": item["name_zh"], "price": price})
        elif action == "walk":
            pair = _phrase("walk", event["round"],
                           en={"item": item["name_en"]},
                           zh={"item": item["name_zh"]})
        elif action == "deal":
            pair = _phrase("final_deal", event["round"],
                           en={"item": item["name_en"], "price": price, "round": event["round"],
                               "fairness": result["fairness"],
                               "saved": round(max(0.0, prices["ask"] - float(price)), 2)},
                           zh={"item": item["name_zh"], "price": price, "round": event["round"],
                               "fairness": result["fairness"],
                               "saved": round(max(0.0, prices["ask"] - float(price)), 2)})
        # ↓ 记录同角色最近报价。
        if action == "offer" and price is not None:
            last_offer[actor] = price
        # ↓ 脱敏。
        masked = _mask_pair(pair)
        # ↓ 追加时间线。
        transcript.append({
            "round": event["round"],
            "actor": actor,
            "action": action,
            "price": price,
            "utility": event.get("utility"),
            "text": {"en": masked["en"], "zh": masked["zh"]},
            "privacy_hits": masked["hits"],
        })
    # ↓ 计算 Rubinstein 与纳什参考价。
    rub = gt.rubinstein_price(prices["floor"], prices["ceiling"],
                              float(buyer_persona.get("discount") or 0.9),
                              float(seller_persona.get("discount") or 0.9), "seller")
    # ↓ 纳什。
    nash = gt.nash_price(prices["floor"], prices["ceiling"])
    # ↓ 审计。
    db.write_audit("bargain.auto", "item=" + item["id"] + " seed=" + str(seed))
    # ↓ 返回完整结果。
    return jsonify({
        "ok": True,
        "item": _item_public(item),
        "seller_persona": _persona_public(seller_persona.get("key", "")),
        "buyer_persona": _persona_public(buyer_persona.get("key", "")),
        "seed": seed,
        "max_rounds": max_rounds,
        "transcript": transcript,
        "result": {
            "deal": result["deal"],
            "deal_price": result["deal_price"],
            "rounds": result["rounds"],
            "ask": result["ask"],
            "floor": result["floor"],
            "ceiling": result["ceiling"],
            "zopa": result["zopa"],
            "buyer_share": result["buyer_share"],
            "seller_share": result["seller_share"],
            "fairness": result["fairness"],
            "rubinstein_price": (rub or {}).get("price"),
            "nash_price": (nash or {}).get("price"),
        },
        "privacy": {"notice": _phrase("privacy", 0)},
    })


# ------------------------------ 路由：策略实验室 ------------------------------

@bp.post("/analyze")
@login_required
def analyze_strategy():
    """计算 Rubinstein / 纳什公平价、ZOPA、公平度与谈判建议。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 商品。
    item = ITEMS.get(str(data.get("item_id", "")).strip())
    # ↓ 不存在。
    if not item:
        return jsonify({"ok": False, "error": "item_not_found", "message": "Unknown item."}), 404
    # ↓ 角色。
    role = "seller" if str(data.get("role", "")).lower() == "seller" else "buyer"
    # ↓ 价格参数。
    prices = gt.item_prices(item)
    # ↓ 默认预算。
    default_budget = prices["ceiling"] if role == "buyer" else prices["floor"]
    # ↓ 预算。
    budget = gt.clamp(_money(data.get("budget") or default_budget), 1.0, 10_000_000.0)
    # ↓ AI 人格。
    persona_key = item.get("seller_persona", "") if role == "buyer" else item.get("buyer_persona", "")
    # ↓ 人格。
    persona = _persona_public(persona_key)
    # ↓ 保留价。
    res = _reservations(item, role, budget)
    # ↓ 贴现因子：允许前端覆盖，便于课堂演示“耐心改变价格”。
    delta_buyer = gt.clamp(float(
        data.get("delta_buyer") or (HUMAN_DISCOUNT if role == "buyer" else persona.get("discount") or HUMAN_DISCOUNT)),
        0.05, 0.99)
    # ↓ 卖家贴现因子。
    delta_seller = gt.clamp(
        float(data.get("delta_seller") or (persona.get("discount") if role == "buyer" else HUMAN_DISCOUNT)), 0.05, 0.99)
    # ↓ 先手：AI 先报价。
    first = "seller" if role == "buyer" else "buyer"
    # ↓ Rubinstein 解。
    rub = gt.rubinstein_price(res["seller_res"], res["buyer_res"], delta_buyer, delta_seller, first)
    # ↓ 纳什解。
    nash = gt.nash_price(res["seller_res"], res["buyer_res"])
    # ↓ 没有 ZOPA 时的提示。
    if not res["zopa"]["exists"]:
        return jsonify({
            "ok": True,
            "analysis": {
                "item": _item_public(item), "role": role, "budget": budget,
                "seller_reservation": res["seller_res"], "buyer_reservation": res["buyer_res"],
                "zopa": res["zopa"], "rubinstein": None, "nash": None,
                "feasible": False,
                "explanation": ["No ZOPA: the buyer ceiling is below the seller floor.",
                                "没有 ZOPA：买家上限低于卖家底价。"],
            },
        })
    # ↓ 公平参考价。
    fair_price = float((rub or {}).get("price") or (nash or {}).get("price"))
    # ↓ 推荐开场价：卖家先报到区间上沿附近，买家先压到区间下沿附近。
    if role == "buyer":
        # ↓ 买家视角：目标是公平价，开场略低。
        opening = round(max(res["seller_res"], res["seller_res"] + 0.20 * res["zopa"]["width"]), 2)
        # ↓ 目标价。
        target = fair_price
    else:
        # ↓ 卖家视角：开场略高。
        opening = round(min(res["buyer_res"], res["seller_res"] + 0.80 * res["zopa"]["width"]), 2)
        # ↓ 目标价。
        target = fair_price
    # ↓ 公平度：以 Rubstein 的买家份额衡量。
    fairness = gt.fairness_score((rub or {}).get("buyer_share", 0.5))
    # ↓ 成交概率：用双方推荐价估算。
    probability = gt.deal_probability(3, opening, target, res["zopa"]["width"],
                                      float(persona.get("discount") or HUMAN_DISCOUNT))
    # ↓ 检索离线语料，生成可解释要点。
    query = "Rubinstein Nash bargaining fairness ZOPA concession anchoring " + item.get("name_en", "")
    # ↓ 检索结果。
    answer = BRAIN.answer(query, style="brief")
    # ↓ 英文解释。
    explanation_en = [
        "ZOPA is " + str(res["zopa"]["low"]) + " to " + str(res["zopa"]["high"]) + " with width " + str(
            res["zopa"]["width"]) + ".",
        "Rubinstein equilibrium price: " + str((rub or {}).get("price")) + " (buyer share " + str(
            (rub or {}).get("buyer_share")) + ").",
        "Nash fair price: " + str((nash or {}).get("price")) + " (even split of the surplus).",
        "Fairness score of the Rubinstein split: " + str(fairness) + " / 100.",
        answer.get("answer", ""),
    ]
    # ↓ 中文解释。
    explanation_zh = [
        "ZOPA 区间为 " + str(res["zopa"]["low"]) + " 到 " + str(res["zopa"]["high"]) + "，宽度 " + str(
            res["zopa"]["width"]) + "。",
        "Rubinstein 均衡价：" + str((rub or {}).get("price")) + "（买家份额 " + str(
            (rub or {}).get("buyer_share")) + "）。",
        "纳什公平价：" + str((nash or {}).get("price")) + "（剩余平均分配）。",
        "Rubinstein 分配的公平度：" + str(fairness) + " / 100。",
        "耐心越强（贴现因子越接近 1），先手优势越小，成交价越接近中点。",
    ]
    # ↓ 敏感性表：固定卖家贴现因子，扫描买家贴现因子。
    sensitivity = []
    # ↓ 从 0.70 到 0.98。
    for step in range(70, 99, 4):
        # ↓ 买家贴现因子。
        db_val = step / 100.0
        # ↓ 对应价格。
        price = gt.rubinstein_price(res["seller_res"], res["buyer_res"], db_val, delta_seller, first)
        # ↓ 追加。
        sensitivity.append({"delta_buyer": db_val, "price": (price or {}).get("price"),
                            "buyer_share": (price or {}).get("buyer_share")})
    # ↓ 示例组合：对比不同耐心组合。
    examples = []
    # ↓ 组合列表。
    for db_val, ds_val in ((0.80, 0.95), (0.90, 0.90), (0.95, 0.80), (0.99, 0.99)):
        # ↓ 计算。
        price = gt.rubinstein_price(res["seller_res"], res["buyer_res"], db_val, ds_val, first)
        # ↓ 追加。
        examples.append({
            "delta_buyer": db_val, "delta_seller": ds_val,
            "price": (price or {}).get("price"),
            "buyer_share": (price or {}).get("buyer_share"),
            "fairness": gt.fairness_score((price or {}).get("buyer_share", 0.5)),
        })
    # ↓ 返回分析结果。
    return jsonify({
        "ok": True,
        "analysis": {
            "item": _item_public(item),
            "role": role,
            "budget": budget,
            "seller_reservation": res["seller_res"],
            "buyer_reservation": res["buyer_res"],
            "zopa": res["zopa"],
            "rubinstein": rub,
            "nash": nash,
            "deltas": {"buyer": delta_buyer, "seller": delta_seller, "first": first},
            "fairness": {"score": fairness, "buyer_share": (rub or {}).get("buyer_share", 0.5)},
            "deal_probability": probability,
            "recommended_opening": opening,
            "recommended_target": target,
            "feasible": True,
            "sensitivity": sensitivity,
            "examples": examples,
            "explanation_en": explanation_en,
            "explanation_zh": explanation_zh,
            "evidence": answer.get("evidence", []),
            "confidence": answer.get("confidence", 0.5),
        },
    })


# ------------------------------ 路由：历史与统计 ------------------------------

@bp.get("/history")
@login_required
def history():
    """列出当前用户的谈判历史；管理员可用 all=1 查看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query(
            "SELECT n.*, u.username FROM bargain_negotiations n JOIN users u ON u.id=n.user_id ORDER BY n.id DESC LIMIT 100")
    else:
        rows = db.query(
            "SELECT n.*, u.username FROM bargain_negotiations n JOIN users u ON u.id=n.user_id WHERE n.user_id=? ORDER BY n.id DESC LIMIT 100",
            (g.user["id"],))
    # ↓ 组装轻量列表。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 商品快照。
        item = json.loads(row["item_json"])
        # ↓ 摘要。
        try:
            summary = json.loads(row["summary_json"] or "{}")
        except Exception:
            summary = {}
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "username": row.get("username", ""),
            "item_id": row["item_id"],
            "name_en": item.get("name_en"),
            "name_zh": item.get("name_zh"),
            "emoji": item.get("emoji", ""),
            "role": row["role"],
            "persona_key": row["persona_key"],
            "status": row["status"],
            "round": row["round"],
            "deal_price": None if row["deal_price"] is None else round(float(row["deal_price"]), 2),
            "fairness": row["fairness"],
            "buyer_surplus": summary.get("buyer_surplus"),
            "seller_surplus": summary.get("seller_surplus"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:neg_id>")
@login_required
def history_detail(neg_id: int):
    """返回单场谈判的完整内容（文本再次脱敏）。"""
    # ↓ 校验归属。
    row = _owned(neg_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Negotiation not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "negotiation": _negotiation_payload(row, _locale())})


@bp.delete("/history/<int:neg_id>")
@login_required
def delete_history(neg_id: int):
    """删除一场谈判及其全部报价。"""
    # ↓ 校验归属。
    row = _owned(neg_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Negotiation not found."}), 404
    # ↓ 删除报价。
    db.execute("DELETE FROM bargain_offers WHERE negotiation_id=?", (neg_id,))
    # ↓ 删除主记录。
    db.execute("DELETE FROM bargain_negotiations WHERE id=?", (neg_id,))
    # ↓ 审计。
    db.write_audit("bargain.delete", "neg=" + str(neg_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的议价统计：成交率、平均公平度、隐私掩码次数等。"""
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM bargain_negotiations WHERE user_id=?", (g.user["id"],), one=True)["c"]
    # ↓ 成交数。
    deals = \
        db.query("SELECT COUNT(*) AS c FROM bargain_negotiations WHERE user_id=? AND status='deal'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 走开数。
    walked = \
        db.query("SELECT COUNT(*) AS c FROM bargain_negotiations WHERE user_id=? AND status='walked'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 进行中。
    active = \
        db.query("SELECT COUNT(*) AS c FROM bargain_negotiations WHERE user_id=? AND status='active'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 平均公平度。
    avg_fair = \
        db.query("SELECT AVG(fairness) AS v FROM bargain_negotiations WHERE user_id=? AND status='deal'",
                 (g.user["id"],),
                 one=True)["v"] or 0.0
    # ↓ 平均成交价。
    avg_price = \
        db.query("SELECT AVG(deal_price) AS v FROM bargain_negotiations WHERE user_id=? AND status='deal'",
                 (g.user["id"],),
                 one=True)["v"] or 0.0
    # ↓ 按角色统计。
    by_role = db.query(
        "SELECT role, COUNT(*) AS c, SUM(CASE WHEN status='deal' THEN 1 ELSE 0 END) AS deals FROM bargain_negotiations WHERE user_id=? GROUP BY role",
        (g.user["id"],))
    # ↓ 按商品统计。
    by_item = db.query(
        "SELECT item_id, COUNT(*) AS c, AVG(CASE WHEN status='deal' THEN fairness ELSE NULL END) AS fairness FROM bargain_negotiations WHERE user_id=? GROUP BY item_id ORDER BY c DESC LIMIT 8",
        (g.user["id"],))
    # ↓ 隐私掩码总数：遍历本人谈判的报价状态。
    privacy_total = 0
    # ↓ 查询本人所有报价。
    offer_rows = db.query(
        "SELECT o.state_json FROM bargain_offers o JOIN bargain_negotiations n ON n.id=o.negotiation_id WHERE n.user_id=?",
        (g.user["id"],))
    # ↓ 遍历解析。
    for row in offer_rows:
        # ↓ 解析状态。
        try:
            state = json.loads(row.get("state_json") or "{}")
        except Exception:
            state = {}
        # ↓ 命中统计。
        hits = state.get("privacy") or {}
        # ↓ 累加。
        privacy_total += sum(int(v) for v in hits.values()) if isinstance(hits, dict) else 0
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "deals": deals,
        "walked": walked,
        "active": active,
        "deal_rate": round(deals / total, 3) if total else 0.0,
        "avg_fairness": round(float(avg_fair), 1),
        "avg_deal_price": round(float(avg_price), 2) if deals else 0.0,
        "privacy_masked": privacy_total,
        "by_role": [{"role": r["role"], "count": r["c"], "deals": r["deals"] or 0} for r in by_role],
        "by_item": [{"item_id": r["item_id"], "count": r["c"], "fairness": round(float(r["fairness"] or 0), 1)} for r in
                    by_item],
        "model": {
            "states": QAGENT.size(),
            "episodes": (METRICS.get("training") or {}).get("episodes", 0),
            "success_rate": ((METRICS.get("evaluation") or {}).get("q_agent") or {}).get("overall", {}).get(
                "success_rate", 0),
            "avg_surplus": ((METRICS.get("evaluation") or {}).get("q_agent") or {}).get("overall", {}).get(
                "avg_ai_surplus", 0),
            "avg_fairness": ((METRICS.get("evaluation") or {}).get("q_agent") or {}).get("overall", {}).get(
                "avg_fairness", 0),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回 Q 表模型卡片与训练评估指标。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "model": {
            "name": (QMODEL_RAW.get("meta") or {}).get("name", "tabular Q-learning bargaining agent"),
            "actions": gt.ACTIONS,
            "states": QAGENT.size(),
            "state_space": (QMODEL_RAW.get("meta") or {}).get("state_space", ""),
            "meta": QMODEL_RAW.get("meta", {}),
            "metrics": METRICS,
            "privacy_rules": len(gt._PRIVACY_RULES),
        },
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的谈判量、成交率、公平度与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden"}), 403
    # ↓ 总谈判数。
    total = db.query("SELECT COUNT(*) AS c FROM bargain_negotiations", one=True)["c"]
    # ↓ 成交数。
    deals = db.query("SELECT COUNT(*) AS c FROM bargain_negotiations WHERE status='deal'", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM bargain_negotiations", one=True)["c"]
    # ↓ 平均公平度。
    avg_fair = db.query("SELECT AVG(fairness) AS v FROM bargain_negotiations WHERE status='deal'", one=True)["v"] or 0.0
    # ↓ 按状态统计。
    by_status = db.query("SELECT status, COUNT(*) AS c FROM bargain_negotiations GROUP BY status")
    # ↓ 按角色统计。
    by_role = db.query("SELECT role, COUNT(*) AS c FROM bargain_negotiations GROUP BY role")
    # ↓ 最近记录。
    recent = db.query(
        "SELECT n.id, n.item_id, n.role, n.status, n.deal_price, n.fairness, n.created_at, u.username FROM bargain_negotiations n JOIN users u ON u.id=n.user_id ORDER BY n.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "deals": deals,
        "deal_rate": round(deals / total, 3) if total else 0.0,
        "active_users": users,
        "avg_fairness": round(float(avg_fair), 1),
        "by_status": [{"status": r["status"], "count": r["c"]} for r in by_status],
        "by_role": [{"role": r["role"], "count": r["c"]} for r in by_role],
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
