# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须使用 UTF-8。
"""
homebrain.py —— 智能家居“大脑”的纯算法层（不依赖 Flask 与数据库）。

为什么单独放在 app/core 下：
1. 训练脚本 ml/train_home.py 与运行时 app/domain.py 必须使用完全一致的特征提取、
   槽位解析与节能环境；如果各写一份，训练与推理的细微差异会让准确率无法复现。
2. 这些算法本身与 Web 无关：混合分词、槽位填充、设备知识图谱、规则引擎、
   冲突检测与 Q-Learning 能源环境，都是可以单独测试的纯函数/类。
3. 平台没有内置“意图分类 + 槽位 + 家居规则”这一套算法，因此新增本文件；
   命名、注释密度与 app/core 其它模块保持一致，并在交付报告中说明。

对外提供的核心能力：
- tokenize_mixed / featurize / extract_slots：文本 → 特征 → 槽位；
- rule_intent：模型缺失时的关键词降级分类；
- build_graph：房间/设备/依赖关系 → 知识图谱；
- validate_patch：设备状态写入前的类型与范围校验；
- apply_rules：规则引擎扩展动作并检测冲突；
- EnergyEnv / step_hour / simulate_day / greedy_schedule：Q-Learning 节能环境。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 状态键序列化：Q 表用 JSON 字符串做键，必须与训练端完全一致。
import re  # ↑ 正则：中英文分词、温度/亮度/音量等槽位抽取。
from typing import Any, Iterable  # ↑ 类型提示，便于 IDE 与阅读者理解结构。

from . import logic  # ↑ 复用平台的知识图谱实现（节点、边、子图、最短路）。

# ============================================================================
# 一、意图与槽位：文本处理
# ============================================================================

# ↓ 英文与数字的分词正则：连续字母/数字视为一个词。
_EN_WORD = re.compile(r"[a-z0-9]+")
# ↓ 中文连续片段：用于生成二元字符组（中文没有空格，字符二元组最稳定）。
_ZH_RUN = re.compile(r"[\u4e00-\u9fff]+")
# ↓ 温度表达：24 度 / 24°C / 24 degrees / 24 degree。
_TEMP_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*(?:度|摄氏度|°c|°|degrees?|degree)")
# ↓ 百分比表达：50% / 50 percent / 50 百分比。
_PERCENT_RE = re.compile(r"(\d{1,3})\s*(?:%|percent|百分比)")
# ↓ 音量表达：音量 40 / volume 40 / volume to 40。
_VOLUME_RE = re.compile(r"(?:音量|volume)\s*(?:调到|设为|to)?\s*(\d{1,3})")
# ↓ 目标值兜底：调到 24 / 设为 24 / set to 24 / to 24。
_TARGET_RE = re.compile(r"(?:调到|设为|set to|to)\s*(\d{1,3})")
# ↓ 中文数字：支持“二十四度”“五十%”这类输入。
_CN_NUM_RE = re.compile(r"([零一二三四五六七八九十两]{1,3})\s*(?:度|摄氏度|%|percent|百分比)")
# ↓ 中文数字字符表。
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def normalize(text: str) -> str:
    """统一小写、压缩空白、把全角标点转成半角，减少特征与正则的意外差异。"""
    # ↓ 防御 None，保证后续 str 操作安全。
    low = str(text or "").lower()
    # ↓ 全角空格转半角空格。
    low = low.replace("\u3000", " ")
    # ↓ 全角逗号/句号转半角，便于关键词匹配。
    low = low.replace("，", ",").replace("。", ".").replace("！", "!").replace("？", "?")
    # ↓ 连续空白压缩为一个空格，避免同一句话产生不同特征。
    low = re.sub(r"\s+", " ", low)
    # ↓ 去掉首尾空白。
    return low.strip()


def contains_term(text: str, word: str) -> bool:
    """判断标准化文本是否包含某个词；英文按单词边界，中文按子串。

    为什么必须区分：英文短词 "ac" 是 "watch" 的子串，"fan" 是 "fantastic" 的子串，
    如果直接 in 判断，会把“看电影”误判成空调指令。因此 ASCII 词用前后非字母数字
    的边界正则，中文没有空格则继续用子串匹配。
    """
    # ↓ 先标准化待查词。
    w = normalize(word)
    # ↓ 空词直接失败。
    if not w:
        # ↓ 不包含。
        return False
    # ↓ 含 ASCII 字母/数字：使用单词边界。
    if re.search(r"[a-z0-9]", w):
        # ↓ (?<![a-z0-9]) 与 (?![a-z0-9]) 保证前后不是单词字符。
        return re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text) is not None
    # ↓ 中文子串匹配。
    return w in text


def tokenize_mixed(text: str) -> list[str]:
    """中英文混合分词：英文按单词，中文按字符二元组。

    为什么中文不用词典分词：
    1. 离线环境不想引入 jieba 等第三方依赖；
    2. 家居指令很短，字符二元组对“开灯”“空调”“窗帘”这类词足够稳定；
    3. 二元组不依赖分词边界，模型对未见过的组合也有一定泛化能力。
    """
    # ↓ 先标准化。
    low = normalize(text)
    # ↓ 英文/数字词。
    tokens = _EN_WORD.findall(low)
    # ↓ 中文连续片段逐个处理。
    for run in _ZH_RUN.findall(low):
        # ↓ 单字直接作为词。
        if len(run) == 1:
            # ↓ 追加。
            tokens.append(run)
            # ↓ 继续下一段。
            continue
        # ↓ 二元组：长度为 n 的中文段产生 n-1 个二元组。
        for i in range(len(run) - 1):
            # ↓ 取相邻两个字。
            tokens.append(run[i:i + 2])
    # ↓ 返回词列表。
    return tokens


def featurize(text: str, vocabulary: list[str]) -> list[float]:
    """把文本转成与训练时一致的 0/1 特征向量。

    使用“是否出现”而不是词频：家居指令通常很短，重复词没有额外信息，
    二值特征还能降低长度差异带来的尺度问题，逻辑回归也更容易解释。
    """
    # ↓ 建立当前文本的词集合（去重）。
    present = set(tokenize_mixed(text))
    # ↓ 按词表顺序生成特征；词表外的词直接忽略。
    return [1.0 if token in present else 0.0 for token in vocabulary]


def chinese_to_int(text: str) -> int | None:
    """把“二十四”“十五”这类中文数字转成整数；无法解析时返回 None。"""
    # ↓ 空串直接返回。
    if not text:
        # ↓ 无值。
        return None
    # ↓ 含“十”时按十位/个位拆分。
    if "十" in text:
        # ↓ 以“十”为界拆分。
        left, _, right = text.partition("十")
        # ↓ 十位：左边为空表示 1（十五 = 15）。
        tens = _CN_DIGITS.get(left, 1) if left else 1
        # ↓ 个位：右边为空表示 0（二十 = 20）。
        ones = _CN_DIGITS.get(right, 0) if right else 0
        # ↓ 组合。
        return tens * 10 + ones
    # ↓ 不含“十”：按位拼接（二四 → 24）。
    value = 0
    # ↓ 逐字处理。
    for ch in text:
        # ↓ 遇到不认识的字符就失败。
        if ch not in _CN_DIGITS:
            # ↓ 无法解析。
            return None
        # ↓ 左移一位再加当前数字。
        value = value * 10 + _CN_DIGITS[ch]
    # ↓ 返回结果。
    return value


def _longest_match(text: str, groups: dict[str, list[str]]) -> str | None:
    """在文本中寻找最长的同义词，返回其分组键（房间 id 或设备类型）。

    为什么用“最长匹配”：中文里“客厅”和“大厅”、“空气净化器”和“净化器”
    可能同时出现，最长匹配能避免把“空气净化器”误判成“净化器”之外的更短词。
    """
    # ↓ 记录当前最优（长度, 键）。
    best_len = 0
    # ↓ 记录当前最优键。
    best_key = None
    # ↓ 遍历分组。
    for key, synonyms in groups.items():
        # ↓ 遍历同义词。
        for word in synonyms:
            # ↓ 标准化同义词。
            w = normalize(word)
            # ↓ 空词跳过。
            if not w:
                # ↓ 继续。
                continue
            # ↓ 命中且更长则更新。
            if contains_term(text, w) and len(w) > best_len:
                # ↓ 记录长度。
                best_len = len(w)
                # ↓ 记录键。
                best_key = key
    # ↓ 返回最优键或 None。
    return best_key


def extract_slots(text: str, slot_lexicon: dict) -> dict:
    """槽位填充：从一句话里抽取房间、设备类型、数值与单位。

    返回结构：
        {"room": "living_room"|None, "device_type": "light"|None,
         "value": 24.0|None, "unit": "temperature"|"percent"|"volume"|None}
    解析顺序：先找最长的房间/设备同义词，再按单位优先级抽取数值，
    最后根据设备类型做一次兜底推断（例如空调默认温度、灯默认亮度）。
    """
    # ↓ 标准化文本。
    low = normalize(text)
    # ↓ 房间：最长匹配。
    room = _longest_match(low, slot_lexicon.get("rooms", {}))
    # ↓ 设备类型：最长匹配。
    device_type = _longest_match(low, slot_lexicon.get("device_types", {}))
    # ↓ 数值与单位初始化。
    value = None
    # ↓ 单位初始化。
    unit = None
    # ↓ 温度优先。
    m = _TEMP_RE.search(low)
    # ↓ 命中温度。
    if m:
        # ↓ 转浮点。
        value = float(m.group(1))
        # ↓ 单位。
        unit = "temperature"
    # ↓ 其次百分比。
    if value is None:
        # ↓ 匹配百分比。
        m = _PERCENT_RE.search(low)
        # ↓ 命中。
        if m:
            # ↓ 转整数。
            value = float(m.group(1))
            # ↓ 单位。
            unit = "percent"
    # ↓ 再次音量。
    if value is None:
        # ↓ 匹配音量。
        m = _VOLUME_RE.search(low)
        # ↓ 命中。
        if m:
            # ↓ 转整数。
            value = float(m.group(1))
            # ↓ 单位。
            unit = "volume"
    # ↓ 中文数字（仅在带单位时使用，避免把“一下”误读成数字）。
    if value is None:
        # ↓ 匹配中文数字 + 单位。
        m = _CN_NUM_RE.search(low)
        # ↓ 命中。
        if m:
            # ↓ 转换。
            parsed = chinese_to_int(m.group(1))
            # ↓ 成功才写入。
            if parsed is not None:
                # ↓ 数值。
                value = float(parsed)
                # ↓ 单位：出现百分比符号则为 percent，否则 temperature。
                unit = "percent" if (
                        "%" in m.group(0) or "percent" in m.group(0) or "百分比" in m.group(0)) else "temperature"
    # ↓ 兜底目标值（“调到 24”）。
    if value is None:
        # ↓ 匹配目标值。
        m = _TARGET_RE.search(low)
        # ↓ 命中。
        if m:
            # ↓ 数值。
            value = float(m.group(1))
            # ↓ 单位稍后按设备推断。
            unit = None
    # ↓ 单位推断：有数值但没单位时，根据设备类型给出最可能的单位。
    if value is not None and unit is None:
        # ↓ 空调默认温度。
        if device_type == "ac":
            # ↓ 温度。
            unit = "temperature"
        # ↓ 灯/窗帘默认百分比。
        elif device_type in ("light", "curtain"):
            # ↓ 百分比。
            unit = "percent"
        # ↓ 其它保持 None。
        else:
            # ↓ 未知单位。
            unit = "percent"
    # ↓ 返回结构化槽位。
    return {"room": room, "device_type": device_type, "value": value, "unit": unit}


def _has_any(text: str, words: Iterable[str]) -> bool:
    """判断文本是否包含任意一个词（英文按边界，中文按子串）。"""
    # ↓ 逐个检查。
    for word in words:
        # ↓ 命中即返回。
        if contains_term(text, word):
            # ↓ 真。
            return True
    # ↓ 全部未命中。
    return False


def _device_action_rule(text: str, intents_data: dict) -> tuple[str, float] | None:
    """组合规则：设备类型 + 动作词 → 意图。

    为什么需要它：模型对“开卧室的灯”“打开空调”这类“动作 + 房间 + 设备”的组合
    可能只给出很低的置信度，关键词又因为中间夹了房间名而无法直接匹配。
    这里先用槽位找出设备类型，再判断开/关/调暗/调亮等动作词，作为可解释的兜底。
    """
    # ↓ 标准化。
    low = normalize(text)
    # ↓ 槽位。
    slots = extract_slots(low, intents_data.get("slots", {}))
    # ↓ 设备类型。
    dtype = slots.get("device_type")
    # ↓ 没有设备类型则无法组合。
    if not dtype:
        # ↓ 无结果。
        return None
    # ↓ 关闭类动作词。
    off_words = ["关", "关闭", "关掉", "熄灭", "拉上", "拉下", "off", "turn off", "switch off", "close", "shut"]
    # ↓ 打开类动作词。
    on_words = ["打开", "开启", "开", "拉开", "on", "turn on", "switch on", "open"]
    # ↓ 是否关闭。
    is_off = _has_any(low, off_words)
    # ↓ 是否打开。
    is_on = _has_any(low, on_words)
    # ↓ 灯光。
    if dtype == "light":
        # ↓ 调暗。
        if _has_any(low, ["调暗", "暗一点", "降低亮度", "dim", "darker", "lower the brightness"]):
            # ↓ 返回。
            return "light_dim", 0.72
        # ↓ 调亮。
        if _has_any(low, ["调亮", "亮一点", "提高亮度", "bright", "brighter", "increase brightness"]):
            # ↓ 返回。
            return "light_bright", 0.72
        # ↓ 有百分比时按数值判断调暗/调亮。
        if slots.get("value") is not None and slots.get("unit") == "percent":
            # ↓ 低于 50% 视为调暗。
            return ("light_dim" if float(slots["value"]) <= 50 else "light_bright"), 0.7
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "light_off", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "light_on", 0.72
    # ↓ 窗帘。
    if dtype == "curtain":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "curtain_close", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "curtain_open", 0.72
    # ↓ 空调。
    if dtype == "ac":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "climate_off", 0.72
        # ↓ 制热词。
        if _has_any(low, ["制热", "取暖", "暖和", "heat", "warm"]):
            # ↓ 返回。
            return "climate_warm", 0.72
        # ↓ 制冷词。
        if _has_any(low, ["制冷", "降温", "凉快", "cool"]):
            # ↓ 返回。
            return "climate_cool", 0.72
        # ↓ 有温度值：26 度及以上视为制热，否则制冷。
        if slots.get("value") is not None and slots.get("unit") == "temperature":
            # ↓ 返回。
            return ("climate_warm" if float(slots["value"]) >= 26 else "climate_cool"), 0.7
        # ↓ 只说“开空调”时默认制冷。
        if is_on:
            # ↓ 返回。
            return "climate_cool", 0.7
    # ↓ 电视。
    if dtype == "tv":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "tv_off", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "tv_on", 0.72
    # ↓ 音箱。
    if dtype == "speaker":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "music_off", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "music_on", 0.72
    # ↓ 净化器。
    if dtype == "purifier":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "purifier_off", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "purifier_on", 0.72
    # ↓ 热水器。
    if dtype == "water_heater":
        # ↓ 关闭。
        if is_off:
            # ↓ 返回。
            return "water_heater_off", 0.72
        # ↓ 打开。
        if is_on:
            # ↓ 返回。
            return "water_heater_on", 0.72
    # ↓ 门锁。
    if dtype == "door_lock":
        # ↓ 解锁优先判断（“开锁”包含“开”）。
        if _has_any(low, ["解锁", "开锁", "unlock"]):
            # ↓ 返回。
            return "door_unlock", 0.72
        # ↓ 上锁。
        if _has_any(low, ["锁", "lock"]):
            # ↓ 返回。
            return "door_lock", 0.72
    # ↓ 其它设备类型不生成意图。
    return None


def rule_intent(text: str, intents_data: dict) -> tuple[str | None, float]:
    """关键词 + 组合规则降级分类：模型文件缺失或置信度过低时使用。

    返回 (意图 id, 置信度)；没有命中返回 (None, 0.0)。
    顺序很重要：场景词（电影/睡觉/回家）优先于设备词（开灯/关灯），
    否则“关灯睡觉”会被误判成关闭灯光而不是晚安场景。
    """
    # ↓ 标准化。
    low = normalize(text)
    # ↓ 候选列表：(关键词长度, 意图 id)，用于优先匹配更长的词。
    candidates: list[tuple[int, str]] = []
    # ↓ 遍历意图定义。
    for intent in intents_data.get("intents", []):
        # ↓ 意图 id。
        intent_id = intent.get("id", "")
        # ↓ 遍历关键词。
        for word in intent.get("keywords", []):
            # ↓ 标准化关键词。
            w = normalize(word)
            # ↓ 命中则加入候选。
            if w and contains_term(low, w):
                # ↓ 记录长度与意图。
                candidates.append((len(w), intent_id))
    # ↓ 组合规则（设备 + 动作）。
    composed = _device_action_rule(low, intents_data)
    # ↓ 有候选时取最长关键词。
    if candidates:
        # ↓ 最长关键词对应的意图。
        best_len, best_intent = max(candidates, key=lambda item: item[0])
        # ↓ 置信度。
        best_score = min(0.88, 0.55 + 0.05 * best_len)
        # ↓ 组合规则分更高时优先；但明确提到场景（电影/睡觉/回家）时不覆盖场景意图。
        if composed and composed[1] >= best_score and not best_intent.startswith("scene_"):
            # ↓ 返回组合结果。
            return composed
        # ↓ 返回关键词结果。
        return best_intent, round(best_score, 3)
    # ↓ 没有关键词时使用组合规则。
    if composed:
        # ↓ 返回。
        return composed
    # ↓ 都没有命中。
    return None, 0.0


# ============================================================================
# 二、设备知识图谱
# ============================================================================

def build_graph(devices_payload: dict) -> tuple[logic.KnowledgeGraph, dict]:
    """根据 devices.json 构建知识图谱，并返回前端可直接渲染的节点/边。

    节点：房间（kind=room）与设备（kind=device）；
    边：房间 contains 设备、设备之间的依赖（pairs_with / requires_closed / reads ...）。
    这样前端可以画出“哪个房间有哪些设备、设备之间如何联动”的图，
    规则引擎也可以沿着边找到需要一起变化的设备。
    """
    # ↓ 创建空图。
    kg = logic.KnowledgeGraph()
    # ↓ 房间 id 到名称的映射，供设备节点补充房间标签。
    room_names: dict[str, dict] = {}
    # ↓ 节点列表（前端用）。
    nodes: list[dict] = []
    # ↓ 遍历房间。
    for room in devices_payload.get("rooms", []):
        # ↓ 房间 id。
        rid = room["id"]
        # ↓ 记录名称。
        room_names[rid] = room
        # ↓ 加入图节点，属性保留英文/中文名与图标。
        kg.add_node(rid, kind="room", name_en=room.get("name_en", rid), name_zh=room.get("name_zh", rid),
                    icon=room.get("icon", "home"))
        # ↓ 加入前端节点列表。
        nodes.append({
            "id": rid,
            "kind": "room",
            "label_en": room.get("name_en", rid),
            "label_zh": room.get("name_zh", rid),
            "icon": room.get("icon", "home"),
        })
    # ↓ 遍历设备。
    for device in devices_payload.get("devices", []):
        # ↓ 设备 id。
        did = device["id"]
        # ↓ 房间 id。
        rid = device.get("room", "")
        # ↓ 加入图节点。
        kg.add_node(did, kind="device", device_type=device.get("type", ""), room=rid,
                    name_en=device.get("name_en", did), name_zh=device.get("name_zh", did))
        # ↓ 加入前端节点列表。
        nodes.append({
            "id": did,
            "kind": "device",
            "device_type": device.get("type", ""),
            "room": rid,
            "label_en": device.get("name_en", did),
            "label_zh": device.get("name_zh", did),
            "icon": device.get("icon", "power"),
        })
        # ↓ 房间包含设备：从房间指向设备。
        if rid:
            # ↓ 添加 contains 边。
            kg.add_edge(rid, did, "contains", 1.0)
    # ↓ 依赖边。
    edges: list[dict] = []
    # ↓ 先加入房间包含关系（前端需要完整边列表）。
    for device in devices_payload.get("devices", []):
        # ↓ 房间。
        rid = device.get("room", "")
        # ↓ 有房间才生成边。
        if rid:
            # ↓ 追加。
            edges.append({"source": rid, "target": device["id"], "relation": "contains", "weight": 1.0})
    # ↓ 再加入设备依赖。
    for dep in devices_payload.get("dependencies", []):
        # ↓ 起点、终点、关系、权重。
        src = dep.get("source", "")
        # ↓ 终点。
        dst = dep.get("target", "")
        # ↓ 关系。
        relation = dep.get("relation", "related")
        # ↓ 权重。
        weight = float(dep.get("weight", 1.0))
        # ↓ 两端都存在才加入。
        if src and dst:
            # ↓ 加入图。
            kg.add_edge(src, dst, relation, weight)
            # ↓ 加入前端边列表。
            edges.append({"source": src, "target": dst, "relation": relation, "weight": weight})
    # ↓ 返回图对象与可视化数据。
    return kg, {"nodes": nodes, "edges": edges}


# ============================================================================
# 三、设备状态校验与能耗估算
# ============================================================================

# ↓ 各设备类型允许写入的字段。
_ALLOWED_FIELDS = {
    "light": ("power", "brightness", "color_temp"),
    "ac": ("power", "temperature", "mode", "fan"),
    "curtain": ("position",),
    "tv": ("power", "volume", "input"),
    "speaker": ("power", "volume"),
    "purifier": ("power", "fan"),
    "water_heater": ("power", "temperature"),
    "fan": ("power", "speed"),
    "hood": ("power", "speed"),
    "fridge": ("power", "temperature"),
    "door_lock": ("locked",),
    "sensor": ("value",),
}

# ↓ 合法的枚举取值。
_ENUMS = {
    "power": ("on", "off"),
    "mode": ("cool", "heat", "fan", "auto"),
    "fan": ("auto", "low", "mid", "high"),
    "input": ("hdmi1", "hdmi2", "tv", "cast"),
}


def validate_patch(device: dict, patch: dict) -> dict:
    """校验并清洗一次设备状态写入，非法字段或取值抛出 ValueError。

    为什么把校验放在后端：前端滑块可以被绕过，后端必须保证状态合法，
    否则后续规则引擎会因为 power="ON"、brightness=150 之类的脏数据误判。
    """
    # ↓ 设备类型。
    dtype = device.get("type", "")
    # ↓ 只读设备（冰箱温度、大多数传感器）只允许模拟窗口/烟雾传感器的 value。
    if device.get("read_only") and not (dtype == "sensor" and device.get("simulate")):
        # ↓ 拒绝写入。
        raise ValueError("This device is read-only.")
    # ↓ 允许字段。
    allowed = _ALLOWED_FIELDS.get(dtype, ())
    # ↓ 清洗后的结果。
    clean: dict = {}
    # ↓ 遍历请求字段。
    for key, raw in (patch or {}).items():
        # ↓ 未知字段直接拒绝，避免把任意 JSON 写进状态。
        if key not in allowed:
            # ↓ 抛错。
            raise ValueError(f"Field '{key}' is not writable for {dtype}.")
        # ↓ 布尔字段。
        if key == "locked":
            # ↓ 转布尔。
            clean[key] = bool(raw)
            # ↓ 继续。
            continue
        # ↓ 传感器取值：必须在进入数值分支前处理，否则 open/closed 会被当成数字。
        if dtype == "sensor" and key == "value":
            # ↓ 转小写字符串。
            value = str(raw).lower()
            # ↓ 只允许四种取值。
            if value not in ("open", "closed", "alarm", "clear"):
                # ↓ 抛错。
                raise ValueError("Sensor value must be open, closed, alarm or clear.")
            # ↓ 写入。
            clean[key] = value
            # ↓ 继续。
            continue
        # ↓ 枚举字段。
        if key in _ENUMS:
            # ↓ 转小写字符串。
            value = str(raw).lower()
            # ↓ 必须在枚举内。
            if value not in _ENUMS[key]:
                # ↓ 抛错。
                raise ValueError(f"Invalid value for '{key}': {raw}")
            # ↓ 写入。
            clean[key] = value
            # ↓ 继续。
            continue
        # ↓ 数值字段。
        try:
            # ↓ 转浮点。
            number = float(raw)
        except (TypeError, ValueError):
            # ↓ 非数值直接拒绝。
            raise ValueError(f"'{key}' must be numeric.")
        # ↓ 按字段范围裁剪，防止越界值破坏界面与规则。
        if key == "brightness":
            # ↓ 亮度 0-100。
            number = max(0.0, min(100.0, number))
            # ↓ 存整数。
            clean[key] = int(round(number))
        elif key == "temperature":
            # ↓ 空调 16-30，热水器 35-75，冰箱 2-8。
            if dtype == "water_heater":
                # ↓ 热水器范围。
                number = max(35.0, min(75.0, number))
            elif dtype == "fridge":
                # ↓ 冰箱范围。
                number = max(2.0, min(8.0, number))
            else:
                # ↓ 空调范围。
                number = max(16.0, min(30.0, number))
            # ↓ 存整数摄氏度。
            clean[key] = int(round(number))
        elif key == "color_temp":
            # ↓ 色温 2000-6500K。
            clean[key] = int(round(max(2000.0, min(6500.0, number))))
        elif key == "position":
            # ↓ 窗帘开合 0-100。
            clean[key] = int(round(max(0.0, min(100.0, number))))
        elif key in ("volume", "speed"):
            # ↓ 音量 0-100，风速/档位 1-3。
            if key == "volume":
                # ↓ 音量范围。
                clean[key] = int(round(max(0.0, min(100.0, number))))
            else:
                # ↓ 档位范围。
                clean[key] = int(round(max(1.0, min(3.0, number))))
        else:
            # ↓ 其它数值原样保留。
            clean[key] = number
    # ↓ 返回清洗结果（传感器已在循环内处理）。
    return clean


def state_energy_factor(device: dict, state: dict) -> float:
    """把当前设备状态折算成“相对典型日耗电”的系数（0-1.2）。

    用途：设备状态是瞬时值，而能耗曲线是按天统计的；用系数把 daily_kwh
    按当前状态缩放，就能得到“如果保持现在的开关状态，今天大概用多少电”。
    """
    # ↓ 设备类型。
    dtype = device.get("type", "")
    # ↓ 状态兜底。
    st = state or {}
    # ↓ 灯：关闭保留 8% 待机，开启时按亮度线性放大。
    if dtype == "light":
        # ↓ 关闭。
        if st.get("power") != "on":
            # ↓ 待机系数。
            return 0.08
        # ↓ 开启：亮度 0% 也有 25% 的基础功耗（驱动/智能模块）。
        return 0.25 + 0.75 * float(st.get("brightness", 80)) / 100.0
    # ↓ 空调：关闭保留 6% 待机；开启时设定温度离 26 度越远越费电。
    if dtype == "ac":
        # ↓ 关闭。
        if st.get("power") != "on":
            # ↓ 待机。
            return 0.06
        # ↓ 温差的绝对值。
        delta = abs(float(st.get("temperature", 26)) - 26.0)
        # ↓ 基础 55% + 每度 15%。
        return min(1.2, 0.55 + 0.15 * delta)
    # ↓ 窗帘、冰箱、传感器、门锁：状态对日耗电影响很小。
    if dtype in ("curtain", "fridge", "sensor", "door_lock"):
        # ↓ 固定系数。
        return 1.0
    # ↓ 其它大功率设备：开启 100%，关闭 6% 待机。
    return 1.0 if st.get("power") == "on" else 0.06


# ============================================================================
# 四、规则引擎与冲突检测
# ============================================================================

def _device_index(devices: Iterable[dict]) -> dict[str, dict]:
    """把设备列表转成 id → 设备 的字典，方便规则引擎按 id 查找。"""
    # ↓ 字典推导式。
    return {d["id"]: d for d in devices}


def _find_type(devices: dict[str, dict], room: str, dtype: str) -> list[dict]:
    """找出某房间内某类型的所有设备。"""
    # ↓ 过滤。
    return [d for d in devices.values() if d.get("room") == room and d.get("type") == dtype]


def _explicit(actions: list[dict], device_id: str) -> bool:
    """判断动作列表里是否已经显式设置了某台设备。"""
    # ↓ 任意一条命中即可。
    return any(a.get("device") == device_id for a in actions)


def _add_action(actions: list[dict], device_id: str, changes: dict, rule: str) -> None:
    """向动作列表追加一条由规则推导出的动作。"""
    # ↓ 已存在则不重复追加（显式动作优先）。
    if _explicit(actions, device_id):
        # ↓ 直接返回。
        return
    # ↓ 追加。
    actions.append({"device": device_id, "set": dict(changes), "rule": rule})


def _conflict(conflicts: list[dict], rule_id: str, severity: str, message_en: str, message_zh: str,
              devices: list[str] | None = None) -> None:
    """追加一条冲突；按 (rule_id, devices) 去重，避免同一问题重复刷屏。"""
    # ↓ 设备列表。
    names = list(devices or [])
    # ↓ 检查是否已存在。
    for item in conflicts:
        # ↓ 规则与设备都相同视为重复。
        if item["id"] == rule_id and item.get("devices") == names:
            # ↓ 已存在。
            return
    # ↓ 追加。
    conflicts.append(
        {"id": rule_id, "severity": severity, "message_en": message_en, "message_zh": message_zh, "devices": names})


def apply_rules(actions: list[dict], devices_payload: dict, states: dict[str, dict], scene_id: str | None = None,
                hour: int | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """规则引擎：在基础动作上做依赖扩展，并检测硬冲突。

    参数：
        actions         基础动作 [{device, set}]，来自场景或单设备意图；
        devices_payload devices.json 的完整内容；
        states          {device_id: state} 当前设备状态；
        scene_id        场景 id（用于离家/烟雾等场景级规则）；
        hour            当前小时（用于峰时功率冲突），None 表示不检查。

    返回 (扩展后的动作, 冲突列表, 规则说明列表)。
    规则说明与冲突分开：说明是“系统做了什么联动”，冲突是“这样做有风险”。
    """
    # ↓ 复制动作，避免修改调用方列表。
    expanded = [{"device": a["device"], "set": dict(a.get("set", {})), "rule": a.get("rule", "explicit")} for a in
                actions]
    # ↓ 设备索引。
    devices = _device_index(devices_payload.get("devices", []))
    # ↓ 冲突列表。
    conflicts: list[dict] = []
    # ↓ 规则说明列表。
    notes: list[dict] = []
    # ↓ 先处理基础动作上的联动。
    for action in list(expanded):
        # ↓ 设备定义；未知设备跳过。
        device = devices.get(action.get("device", ""))
        # ↓ 设备不存在。
        if not device:
            # ↓ 继续。
            continue
        # ↓ 房间。
        room = device.get("room", "")
        # ↓ 变化字段。
        changes = action.get("set", {})
        # ↓ 电视打开：联动音箱与主灯。
        if device.get("type") == "tv" and changes.get("power") == "on":
            # ↓ 同房间音箱。
            for speaker in _find_type(devices, room, "speaker"):
                # ↓ 未显式设置才联动。
                if not _explicit(expanded, speaker["id"]):
                    # ↓ 打开音箱，音量 40%。
                    _add_action(expanded, speaker["id"], {"power": "on", "volume": 40}, "tv_pairs_speaker")
                    # ↓ 记录说明。
                    notes.append({"id": "tv_pairs_speaker", "severity": "info",
                                  "message_en": "The paired speaker turned on at 40% because the TV is on.",
                                  "message_zh": "电视已打开，配对音箱自动以 40% 音量开启。", "devices": [speaker["id"]]})
            # ↓ 同房间主灯。
            lights = _find_type(devices, room, "light")
            # ↓ 取日耗电最大的那盏作为主灯。
            if lights:
                # ↓ 排序取第一。
                main_light = max(lights, key=lambda d: float(d.get("daily_kwh", 0)))
                # ↓ 未显式设置才调暗。
                if not _explicit(expanded, main_light["id"]):
                    # ↓ 调到 30%。
                    _add_action(expanded, main_light["id"], {"power": "on", "brightness": 30}, "tv_dims_lights")
                    # ↓ 记录说明。
                    notes.append({"id": "tv_dims_lights", "severity": "info",
                                  "message_en": "The main light dimmed to 30% to reduce glare.",
                                  "message_zh": "主灯自动调到 30% 以减少电视反光。", "devices": [main_light["id"]]})
        # ↓ 热水器打开：联动浴室排风扇。
        if device.get("type") == "water_heater" and changes.get("power") == "on":
            # ↓ 同房间排风扇。
            for fan in _find_type(devices, room, "fan"):
                # ↓ 未显式设置才联动。
                if not _explicit(expanded, fan["id"]):
                    # ↓ 打开排风扇。
                    _add_action(expanded, fan["id"], {"power": "on", "speed": 2}, "heater_vent")
                    # ↓ 记录说明。
                    notes.append({"id": "heater_vent", "severity": "info",
                                  "message_en": "The exhaust fan started with the water heater.",
                                  "message_zh": "热水器开启，排风扇同步启动以排出湿气。", "devices": [fan["id"]]})
    # ↓ 离家场景：冰箱保护 + 门锁兜底。
    if scene_id == "away":
        # ↓ 遍历动作，找出试图关闭冰箱的动作。
        for action in list(expanded):
            # ↓ 冰箱。
            device = devices.get(action.get("device", ""))
            # ↓ 类型判断。
            if device and device.get("type") == "fridge" and action.get("set", {}).get("power") == "off":
                # ↓ 从动作列表移除。
                expanded.remove(action)
                # ↓ 记录说明。
                notes.append({"id": "fridge_protected", "severity": "info",
                              "message_en": "The refrigerator stays on; food safety comes first.",
                              "message_zh": "冰箱保持运行；食品安全优先于节能。", "devices": [device["id"]]})
        # ↓ 门锁兜底：离家场景必须锁门。
        locks = [d for d in devices.values() if d.get("type") == "door_lock"]
        # ↓ 遍历门锁。
        for lock in locks:
            # ↓ 未显式设置则补一条上锁动作。
            if not _explicit(expanded, lock["id"]):
                # ↓ 上锁。
                _add_action(expanded, lock["id"], {"locked": True}, "away_lock")
    # ↓ 冲突检查：空调 + 开窗。
    for action in expanded:
        # ↓ 设备。
        device = devices.get(action.get("device", ""))
        # ↓ 未知跳过。
        if not device:
            # ↓ 继续。
            continue
        # ↓ 房间。
        room = device.get("room", "")
        # ↓ 变化。
        changes = action.get("set", {})
        # ↓ 空调打开。
        if device.get("type") == "ac" and changes.get("power") == "on":
            # ↓ 遍历同房间窗户传感器。
            for sensor in _find_type(devices, room, "sensor"):
                # ↓ 只看窗户类型。
                if sensor.get("sensor_kind") != "window":
                    # ↓ 继续。
                    continue
                # ↓ 当前状态。
                st = states.get(sensor["id"], sensor.get("state", {}))
                # ↓ 窗户打开。
                if st.get("value") == "open":
                    # ↓ 记录冲突。
                    _conflict(conflicts, "window_open_ac", "warning", "The AC in the " + room.replace("_",
                                                                                                      " ") + " is on while its window is open. Close the window to save energy.",
                              "窗户打开时开启空调会浪费电能，请关窗或关闭空调。", [device["id"], sensor["id"]])
        # ↓ 净化器打开 + 开窗。
        if device.get("type") == "purifier" and changes.get("power") == "on":
            # ↓ 遍历同房间窗户传感器。
            for sensor in _find_type(devices, room, "sensor"):
                # ↓ 只看窗户类型。
                if sensor.get("sensor_kind") != "window":
                    # ↓ 继续。
                    continue
                # ↓ 当前状态。
                st = states.get(sensor["id"], sensor.get("state", {}))
                # ↓ 窗户打开。
                if st.get("value") == "open":
                    # ↓ 记录冲突。
                    _conflict(conflicts, "purifier_window", "warning",
                              "The purifier is running while the window is open, so cleaning is ineffective.",
                              "窗户打开时净化器难以有效净化空气，请先关窗。", [device["id"], sensor["id"]])
    # ↓ 峰时功率冲突：峰时同时开启热水器与空调。
    if hour is not None and 18 <= int(hour) <= 21:
        # ↓ 动作中开启的热水器。
        heaters = [a for a in expanded if
                   devices.get(a["device"], {}).get("type") == "water_heater" and a.get("set", {}).get("power") == "on"]
        # ↓ 动作中开启的空调（包含当前已开但动作未涉及的空调）。
        acs = [a for a in expanded if
               devices.get(a["device"], {}).get("type") == "ac" and a.get("set", {}).get("power") == "on"]
        # ↓ 当前已开空调补齐。
        for did, device in devices.items():
            # ↓ 只看空调。
            if device.get("type") != "ac":
                # ↓ 继续。
                continue
            # ↓ 当前状态。
            st = states.get(did, {})
            # ↓ 已开且未在动作中关闭。
            if st.get("power") == "on" and not any(
                    a.get("device") == did and a.get("set", {}).get("power") == "off" for a in expanded):
                # ↓ 视为开着的空调。
                acs.append({"device": did})
        # ↓ 两类都存在则报冲突。
        if heaters and acs:
            # ↓ 记录。
            _conflict(conflicts, "peak_load", "danger",
                      "Water heater plus AC during peak tariff may exceed the 3.5 kW household budget.",
                      "峰时电价期间热水器与空调同时运行，可能超过 3.5 kW 的家庭功率预算。",
                      [heaters[0]["device"], acs[0]["device"]])
    # ↓ 离家场景但门锁未锁。
    if scene_id == "away":
        # ↓ 遍历门锁。
        for did, device in devices.items():
            # ↓ 只看门锁。
            if device.get("type") != "door_lock":
                # ↓ 继续。
                continue
            # ↓ 动作中的期望值。
            expected = next((a.get("set", {}).get("locked") for a in expanded if a.get("device") == did), None)
            # ↓ 当前状态。
            current = states.get(did, device.get("state", {})).get("locked", True)
            # ↓ 任一为未锁则警告。
            if expected is False or (expected is None and not current):
                # ↓ 记录。
                _conflict(conflicts, "away_door_unlocked", "danger", "Away mode but the front door is unlocked.",
                          "离家模式已执行，但大门仍未上锁。", [did])
    # ↓ 烟雾报警优先于一切场景。
    for sensor in devices_payload.get("devices", []):
        # ↓ 只看烟雾传感器。
        if sensor.get("sensor_kind") != "smoke":
            # ↓ 继续。
            continue
        # ↓ 状态。
        st = states.get(sensor["id"], sensor.get("state", {}))
        # ↓ 报警。
        if st.get("value") == "alarm":
            # ↓ 记录。
            _conflict(conflicts, "smoke_alarm", "danger", "Smoke detected. Ventilation has priority over every scene.",
                      "检测到烟雾，通风优先于任何场景，请立即检查现场。", [sensor["id"]])
    # ↓ 低电量提醒。
    for device in devices_payload.get("devices", []):
        # ↓ 状态。
        st = states.get(device["id"], device.get("state", {}))
        # ↓ 电量低于 20%。
        if isinstance(st.get("battery"), (int, float)) and float(st["battery"]) < 20:
            # ↓ 记录。
            _conflict(conflicts, "battery_low", "warning", "A sensor battery is below 20%; replace it soon.",
                      "传感器电量低于 20%，请尽快更换电池。", [device["id"]])
    # ↓ 返回扩展动作、冲突与说明。
    return expanded, conflicts, notes


# ============================================================================
# 五、Q-Learning 节能环境（训练与推理共用）
# ============================================================================

# ↓ 三个可选策略档位：目标温度、灯光系数、标签。
ACTIONS = [
    {"id": "eco", "target": 27.0, "light": 0.45, "label_en": "Eco", "label_zh": "节能"},
    {"id": "balanced", "target": 25.0, "light": 0.75, "label_en": "Balanced", "label_zh": "均衡"},
    {"id": "comfort", "target": 23.0, "light": 1.0, "label_en": "Comfort", "label_zh": "舒适"},
]

# ↓ 奖励权重：舒适度、电费、相对基线的节能奖励、极端温度惩罚。
REWARD_COMFORT = 1.9
REWARD_COST = 5.0
REWARD_SAVING = 0.6
PENALTY_EXTREME = 0.4


def price_at(profile: dict, hour: int) -> float:
    """查询某小时的电价。"""
    # ↓ 电价表。
    tariff = profile.get("tariff", {})
    # ↓ 峰时。
    if int(hour) in tariff.get("peak_hours", []):
        # ↓ 返回峰时价格。
        return float(tariff.get("price_peak", 0.68))
    # ↓ 平时。
    if int(hour) in tariff.get("shoulder_hours", []):
        # ↓ 返回平时价格。
        return float(tariff.get("price_shoulder", 0.52))
    # ↓ 谷时。
    return float(tariff.get("price_offpeak", 0.31))


def step_hour(profile: dict, hour: int, indoor: float, action: int) -> dict:
    """模拟一小时：给定室内温度与动作，返回能耗、电费、舒适度与新的室内温度。

    物理模型刻意保持简单、可解释：
    - 室外温度把室内温度拉向室外（0.30 系数，模拟围护结构传热）；
    - 有人时空调把室内温度拉向目标温度（0.55 系数，模拟制冷能力）；
    - 空调能耗 = 基础 0.10 kWh + 每度温差 0.11 kWh；
    - 灯光能耗 = 0.18 kWh × 档位系数；
    - 基础能耗来自 energy_profile 的 base_kwh（冰箱、待机等）。
    """
    # ↓ 档位索引保护。
    idx = max(0, min(len(ACTIONS) - 1, int(action)))
    # ↓ 档位定义。
    act = ACTIONS[idx]
    # ↓ 室外温度。
    outdoor = float(profile["outdoor_temperature"][hour])
    # ↓ 是否有人。
    occupied = bool(profile["occupancy"][hour])
    # ↓ 基础能耗。
    base = float(profile["base_kwh"][hour])
    # ↓ 初始温度。
    temp = float(indoor)
    # ↓ 有人：空调与灯光工作。
    if occupied:
        # ↓ 空调能耗。
        ac = 0.10 + 0.11 * max(0.0, outdoor - act["target"])
        # ↓ 灯光能耗。
        light = 0.18 * act["light"]
        # ↓ 先向室外温度漂移。
        temp += 0.30 * (outdoor - temp)
        # ↓ 再被空调拉向目标温度。
        temp += 0.55 * (act["target"] - temp)
        # ↓ 舒适度：离 24 度越远越差，4 度以外为 0。
        comfort = max(0.0, 1.0 - abs(temp - float(profile.get("comfort_target", 24.0))) / 4.0)
    # ↓ 无人：设备基本关闭，只保留待机。
    else:
        # ↓ 空调待机。
        ac = 0.02
        # ↓ 灯光待机。
        light = 0.02
        # ↓ 只向室外温度漂移。
        temp += 0.25 * (outdoor - temp)
        # ↓ 无人时不存在舒适度损失。
        comfort = 1.0
    # ↓ 总能耗。
    energy = base + ac + light
    # ↓ 电价。
    price = price_at(profile, hour)
    # ↓ 电费。
    cost = energy * price
    # ↓ 基线能耗（默认舒适策略）用于计算节能奖励。
    baseline = float(profile["baseline_kwh"][hour])
    # ↓ 奖励：舒适 - 电费 + 相对基线的节能奖励。
    reward = REWARD_COMFORT * comfort - REWARD_COST * cost + REWARD_SAVING * (baseline - energy)
    # ↓ 有人且温度超出 21-27 度，再扣一点分。
    if occupied and not (21.0 <= temp <= 27.0):
        # ↓ 极端温度惩罚。
        reward -= PENALTY_EXTREME
    # ↓ 返回本小时的全部指标。
    return {
        "hour": int(hour),
        "action": idx,
        "indoor": round(temp, 2),
        "energy": round(energy, 4),
        "cost": round(cost, 4),
        "comfort": round(comfort, 4),
        "price": price,
        "baseline": baseline,
        "occupied": occupied,
        "reward": round(reward, 4),
    }


class EnergyEnv:
    """24 小时节能环境：状态 = [小时, 是否有人]，动作 = 3 个策略档位。

    为什么状态要包含“是否有人”：
    无人时舒适度没有意义，最优策略会自然偏向节能；把占用情况放进状态，
    Q 表就能区分“家里有人”和“家里没人”，而不是用同一套策略。
    """

    def __init__(self, profile: dict):
        # ↓ 保存能源画像。
        self.profile = profile
        # ↓ 初始化状态。
        self.reset()

    def reset(self):
        """重置到 0 点，室内温度回到初始值。"""
        # ↓ 当前小时。
        self.hour = 0
        # ↓ 室内温度。
        self.indoor = float(self.profile.get("initial_indoor", 26.0))
        # ↓ 累计奖励。
        self.total_reward = 0.0
        # ↓ 累计能耗。
        self.total_energy = 0.0
        # ↓ 累计电费。
        self.total_cost = 0.0
        # ↓ 累计舒适度。
        self.comfort_sum = 0.0
        # ↓ 本回合轨迹。
        self.trajectory: list[dict] = []
        # ↓ 返回初始状态。
        return [0, int(self.profile["occupancy"][0])]

    def step(self, action: int):
        """执行一小时，返回 (下一个状态, 奖励, 是否结束, 信息)。"""
        # ↓ 调用共享的一小时模拟。
        info = step_hour(self.profile, self.hour, self.indoor, action)
        # ↓ 更新室内温度。
        self.indoor = info["indoor"]
        # ↓ 累计。
        self.total_reward += info["reward"]
        # ↓ 能耗。
        self.total_energy += info["energy"]
        # ↓ 电费。
        self.total_cost += info["cost"]
        # ↓ 舒适度。
        self.comfort_sum += info["comfort"]
        # ↓ 记录轨迹。
        self.trajectory.append(info)
        # ↓ 前进一小时。
        self.hour += 1
        # ↓ 24 小时结束。
        done = self.hour >= 24
        # ↓ 下一状态：结束时仍停在第 23 小时，避免越界。
        next_hour = min(self.hour, 23)
        # ↓ 下一个状态。
        next_state = [next_hour, int(self.profile["occupancy"][next_hour])]
        # ↓ 返回。
        return next_state, info["reward"], done, info


def greedy_schedule(q: dict, profile: dict) -> list[int]:
    """用训练好的 Q 表生成一天 24 小时的贪心动作序列。"""
    # ↓ 动作数。
    n_actions = len(ACTIONS)
    # ↓ 结果。
    schedule: list[int] = []
    # ↓ 逐小时。
    for hour in range(24):
        # ↓ 状态键必须与 QLearning._key 完全一致（JSON、sort_keys）。
        key = json.dumps([hour, int(profile["occupancy"][hour])], ensure_ascii=False, sort_keys=True)
        # ↓ 读取 Q 值。
        values = q.get(key)
        # ↓ 未访问过的状态使用均衡档。
        if not values or len(values) < n_actions:
            # ↓ 追加默认动作。
            schedule.append(1)
            # ↓ 继续。
            continue
        # ↓ 取最大 Q 值对应的动作。
        best = max(range(n_actions), key=lambda i: float(values[i]))
        # ↓ 追加。
        schedule.append(int(best))
    # ↓ 返回。
    return schedule


def simulate_day(profile: dict, schedule: list[int]) -> dict:
    """按给定动作序列模拟一天，返回逐小时指标与汇总。

    该函数既用于训练后的策略评估，也用于前端“Q 策略建议”的能耗曲线，
    因此必须与训练环境使用同一套 step_hour，保证数字对得上。
    """
    # ↓ 初始温度。
    indoor = float(profile.get("initial_indoor", 26.0))
    # ↓ 逐小时结果。
    hours: list[dict] = []
    # ↓ 累计。
    total_energy = 0.0
    total_cost = 0.0
    comfort_sum = 0.0
    reward_sum = 0.0
    # ↓ 基线累计。
    baseline_energy = 0.0
    # ↓ 基线电费。
    baseline_cost = 0.0
    # ↓ 遍历 24 小时。
    for hour in range(24):
        # ↓ 取动作；缺失时用均衡档。
        action = schedule[hour] if hour < len(schedule) else 1
        # ↓ 模拟。
        info = step_hour(profile, hour, indoor, action)
        # ↓ 更新室内温度。
        indoor = info["indoor"]
        # ↓ 追加。
        hours.append(info)
        # ↓ 累计。
        total_energy += info["energy"]
        total_cost += info["cost"]
        comfort_sum += info["comfort"]
        reward_sum += info["reward"]
        baseline_energy += info["baseline"]
        baseline_cost += info["baseline"] * info["price"]
    # ↓ 返回汇总。
    return {
        "hours": hours,
        "total_energy": round(total_energy, 3),
        "total_cost": round(total_cost, 3),
        "baseline_energy": round(baseline_energy, 3),
        "baseline_cost": round(baseline_cost, 3),
        "avg_comfort": round(comfort_sum / 24.0, 3),
        "total_reward": round(reward_sum, 3),
        "savings_pct": round((1.0 - total_energy / baseline_energy) * 100.0, 1) if baseline_energy else 0.0,
    }
