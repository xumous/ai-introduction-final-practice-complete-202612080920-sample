# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 22《智能家居中央控制大脑》的业务大脑。

项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 自然语言理解（NLU）：朴素贝叶斯做“意图识别”（开灯 / 关灯 / 调节 / 打开 / 关闭 / 场景 / 查询 / 延时），
   再用正则 + 词典做“槽位抽取”（设备 / 动作 / 数值 / 时间），两句合起来才是一条可执行的指令；
2. 有限状态机（FSM）：每个设备都是一个状态机（灯：off/on + 亮度；空调：off/on + 温度 + 模式；
   窗帘：0~100 开合度），只有合法转移才被允许，非法转移会给出可读的原因；
3. 规则引擎：自动化规则 = 触发条件（时间 / 温度 / 湿度 + 比较符 + 阈值）+ 动作，
   后端在每次读取设备或提交命令时评估，条件成立就执行动作；
4. 场景编排：观影 / 睡眠 / 回家 / 离家 四个场景把多个设备一次性推到目标状态；
5. 能耗统计：按设备额定功率与逐小时使用曲线计算 kWh，生成柱状图与分时曲线。

设计原则：
- 全部离线，不联网，不调用任何大模型；所有设备、语料、规则都内置；
- 指令解析结果必须“可解释”：给出意图概率、槽位、命中的设备与最终执行的状态转移；
- 结果同时返回 *_en 与 *_zh，前端按语言切换。
"""

# 标准库：正则用于数值、时间（半小时后 / 20:30 / 明天7点）抽取。
import re  # 正则表达式
# 标准库：时间用于延时指令与节能曲线。
from datetime import datetime, timedelta  # 时间运算
# 标准库：深拷贝用于把内置设备目录安全写入 kv。
import copy  # 深拷贝
# Flask：蓝图与请求上下文。
from flask import Blueprint, request, jsonify, current_app  # Flask 组件

# 公共算法库：朴素贝叶斯与分词。
from core.mini_ai import naive_bayes_fit, naive_bayes_predict  # 分类器
from core.ai_logic import tokenize  # 分词

# 蓝图：挂到 /api 下，实际路径 /api/engine/...
bp = Blueprint("smart_home_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、设备目录（9 台设备，分 3 个房间）
# 每台设备声明：类型（决定状态机）、额定功率（能耗）、可调属性、别名（NLU 词典）。
# ---------------------------------------------------------------------------

DEVICE_SPECS = [  # 设备清单
    {"id": "light_living", "type": "light", "room_en": "Living room", "room_zh": "客厅",  # 客厅主灯
     "name_en": "Living room light", "name_zh": "客厅主灯", "watt": 24,  # 名称与功率
     "aliases": ["客厅灯", "客厅主灯", "主灯", "大灯", "living light", "living room light", "main light"]},  # 别名
    {"id": "light_bed", "type": "light", "room_en": "Bedroom", "room_zh": "卧室",  # 卧室灯
     "name_en": "Bedroom light", "name_zh": "卧室灯", "watt": 18,  # 名称与功率
     "aliases": ["卧室灯", "房间灯", "床头灯", "bedroom light", "bed light"]},  # 别名
    {"id": "ac_living", "type": "ac", "room_en": "Living room", "room_zh": "客厅",  # 客厅空调
     "name_en": "Living room AC", "name_zh": "客厅空调", "watt": 1100,  # 名称与功率
     "aliases": ["客厅空调", "空调", "冷气", "ac", "air conditioner", "living ac"]},  # 别名
    {"id": "ac_bed", "type": "ac", "room_en": "Bedroom", "room_zh": "卧室",  # 卧室空调
     "name_en": "Bedroom AC", "name_zh": "卧室空调", "watt": 900,  # 名称与功率
     "aliases": ["卧室空调", "房间空调", "bedroom ac", "bed ac"]},  # 别名
    {"id": "curtain_living", "type": "curtain", "room_en": "Living room", "room_zh": "客厅",  # 客厅窗帘
     "name_en": "Living room curtain", "name_zh": "客厅窗帘", "watt": 40,  # 名称与功率
     "aliases": ["客厅窗帘", "窗帘", "纱帘", "curtain", "living curtain"]},  # 别名
    {"id": "curtain_bed", "type": "curtain", "room_en": "Bedroom", "room_zh": "卧室",  # 卧室窗帘
     "name_en": "Bedroom curtain", "name_zh": "卧室窗帘", "watt": 35,  # 名称与功率
     "aliases": ["卧室窗帘", "房间窗帘", "bedroom curtain"]},  # 别名
    {"id": "tv", "type": "tv", "room_en": "Living room", "room_zh": "客厅",  # 电视
     "name_en": "Television", "name_zh": "电视", "watt": 120,  # 名称与功率
     "aliases": ["电视", "电视机", "tv", "television"]},  # 别名
    {"id": "speaker", "type": "speaker", "room_en": "Living room", "room_zh": "客厅",  # 音箱
     "name_en": "Smart speaker", "name_zh": "音箱", "watt": 15,  # 名称与功率
     "aliases": ["音箱", "音响", "音乐", "speaker", "music"]},  # 别名
    {"id": "humidifier", "type": "humidifier", "room_en": "Bedroom", "room_zh": "卧室",  # 加湿器
     "name_en": "Humidifier", "name_zh": "加湿器", "watt": 45,  # 名称与功率
     "aliases": ["加湿器", "加湿", "humidifier"]},  # 别名
]  # 设备清单结束

# 设备类型的中英文名（前端分组标签用）。
TYPE_LABELS = {  # 类型 -> 双语名
    "light": ("Light", "灯"),  # 灯
    "ac": ("Air conditioner", "空调"),  # 空调
    "curtain": ("Curtain", "窗帘"),  # 窗帘
    "tv": ("Television", "电视"),  # 电视
    "speaker": ("Speaker", "音箱"),  # 音箱
    "humidifier": ("Humidifier", "加湿器"),  # 加湿器
}  # 结束

# 每个设备类型的初始状态（也是状态机的合法字段白名单）。
DEFAULT_STATE = {  # 类型 -> 默认状态
    "light": {"power": False, "brightness": 60},  # 灯：开关 + 亮度
    "ac": {"power": False, "temp": 26, "mode": "cool"},  # 空调：开关 + 温度 + 模式
    "curtain": {"position": 0},  # 窗帘：0 关 ~ 100 全开
    "tv": {"power": False, "volume": 30},  # 电视：开关 + 音量
    "speaker": {"power": False, "volume": 30},  # 音箱：开关 + 音量
    "humidifier": {"power": False, "level": 2},  # 加湿器：开关 + 档位
}  # 结束

# NLU 设备词典：别名 -> 设备 id（按词长倒序匹配，避免“客厅灯”被“灯”抢先）。
DEVICE_ALIASES = []  # [(别名, id)]
for _spec in DEVICE_SPECS:  # 遍历设备
    for _alias in _spec["aliases"]:  # 遍历别名
        DEVICE_ALIASES.append((_alias.lower(), _spec["id"]))  # 小写保存
DEVICE_ALIASES.sort(key=lambda x: len(x[0]), reverse=True)  # 长别名优先

# ---------------------------------------------------------------------------
# 二、意图识别（朴素贝叶斯，8 类）
# ---------------------------------------------------------------------------

INTENTS = {  # 意图元信息
    "power_on": {"en": "Switch on", "zh": "打开"},  # 开
    "power_off": {"en": "Switch off", "zh": "关闭"},  # 关
    "brighter": {"en": "Increase", "zh": "调高/调亮"},  # 上调
    "dimmer": {"en": "Decrease", "zh": "调低/调暗"},  # 下调
    "set_value": {"en": "Set a value", "zh": "设置数值"},  # 设定
    "scene": {"en": "Scene", "zh": "场景"},  # 场景
    "query": {"en": "Query", "zh": "查询"},  # 查询
    "delayed": {"en": "Delayed action", "zh": "延时执行"},  # 延时
}  # 结束

TRAINING = [  # 训练语料（中英混合）
    ("打开客厅灯", "power_on"), ("把卧室灯打开", "power_on"), ("开一下空调", "power_on"),  # 开
    ("turn on the living room light", "power_on"), ("switch the ac on", "power_on"),  # 开（英文）
    ("把电视打开", "power_on"), ("开加湿器", "power_on"), ("音箱开一下", "power_on"),  # 开
    ("关闭客厅灯", "power_off"), ("把空调关了", "power_off"), ("关灯", "power_off"),  # 关
    ("turn off the bedroom light", "power_off"), ("switch off the tv", "power_off"),  # 关（英文）
    ("把音箱关掉", "power_off"), ("窗帘关上", "power_off"), ("关掉加湿器", "power_off"),  # 关
    ("把客厅灯调暗", "dimmer"), ("灯太亮了暗一点", "dimmer"), ("温度调低两度", "dimmer"),  # 调低
    ("dim the living room light", "dimmer"), ("make it darker", "dimmer"),  # 调低（英文）
    ("空调冷一点", "dimmer"), ("音量小一点", "dimmer"),  # 调低
    ("把灯调亮", "brighter"), ("亮一点", "brighter"), ("温度调高一点", "brighter"),  # 调高
    ("brighten the bedroom light", "brighter"), ("make it warmer", "brighter"),  # 调高（英文）
    ("音量大一点", "brighter"), ("空调热一点", "brighter"),  # 调高
    ("把亮度调到三十", "set_value"), ("温度设定为二十六度", "set_value"),  # 设定
    ("set brightness to 30", "set_value"), ("set the ac to 24 degrees", "set_value"),  # 设定（英文）
    ("窗帘开到一半", "set_value"), ("音量调到五十", "set_value"),  # 设定
    ("我要看电影了", "scene"), ("准备睡觉", "scene"), ("我回家了", "scene"),  # 场景
    ("movie mode please", "scene"), ("going to sleep", "scene"), ("i am home", "scene"),  # 场景（英文）
    ("出门了", "scene"), ("开启离家场景", "scene"),  # 场景
    ("现在温度多少", "query"), ("空调开着吗", "query"), ("灯亮着没有", "query"),  # 查询
    ("what is the temperature", "query"), ("is the light on", "query"),  # 查询（英文）
    ("现在几度", "query"), ("湿度是多少", "query"),  # 查询
    ("半小时后关空调", "delayed"), ("十分钟后关灯", "delayed"),  # 延时
    ("turn off the ac in 30 minutes", "delayed"), ("in 20 minutes close the curtain", "delayed"),  # 延时（英文）
    ("一小时后关电视", "delayed"), ("二十分钟后关客厅灯", "delayed"),  # 延时
]  # 语料结束

NB_MODEL = naive_bayes_fit([tokenize(text) for text, _ in TRAINING],  # 训练
                           [label for _, label in TRAINING])  # 标签

# 场景词典：关键词 -> 场景 id。
SCENE_WORDS = [  # (关键词, 场景)
    ("看电影", "movie"), ("观影", "movie"), ("movie", "movie"), ("film", "movie"),  # 观影
    ("睡觉", "sleep"), ("睡了", "sleep"), ("晚安", "sleep"), ("sleep", "sleep"), ("bedtime", "sleep"),  # 睡眠
    ("回家", "home"), ("到家", "home"), ("我回来了", "home"), ("i am home", "home"), ("home", "home"),  # 回家
    ("离家", "away"), ("出门", "away"), ("外出", "away"), ("away", "away"), ("leave home", "away"),  # 离家
]  # 结束

# 查询类关键词：命中即判查询，用于回答“现在温度多少”。
QUERY_WORDS = ["多少", "几度", "开着吗", "开着没", "状态", "怎么样", "how much", "what is", "is the", "status",
               "temperature"]  # 查询词

# 中文数字（用于“半小时”“二十分钟”“两度”等表达）。
CN_NUMBERS = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,  # 基本数字
              "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 0.5}  # 十与半


def _cn_to_number(text):  # 中文数字转阿拉伯数字
    """支持 零~十 与“半”，其它返回 None。"""
    if not text:  # 空
        return None  # 无值
    if text.isdigit():  # 阿拉伯数字
        return float(text)  # 直接返回
    if text in CN_NUMBERS:  # 单个中文数字
        return float(CN_NUMBERS[text])  # 查表
    if len(text) == 2 and text[0] == "十" and text[1] in CN_NUMBERS:  # 十几
        return float(10 + CN_NUMBERS[text[1]])  # 计算
    if len(text) == 2 and text[0] in CN_NUMBERS and text[1] == "十":  # 几十
        return float(CN_NUMBERS[text[0]] * 10)  # 计算
    return None  # 不支持


def extract_slots(text):  # 槽位抽取
    """返回 {device, device_hint, value, minutes, at_time, scene, raw_numbers}。"""
    low = (text or "").lower()  # 小写文本
    result = {"device": None, "device_hint": None, "value": None, "minutes": None,  # 默认槽位
              "at_time": None, "scene": None, "numbers": []}  # 结束
    for alias, dev_id in DEVICE_ALIASES:  # 设备别名匹配（长词优先）
        if alias in low:  # 命中
            result["device"] = dev_id  # 设备 id
            result["device_hint"] = alias  # 命中的说法（用于解释）
            break  # 只取最具体的一个
    # “所有灯 / 全屋的灯”这类复数说法：命中后交给执行阶段批量处理。
    if result["device"] is None and ("灯" in low or "light" in low):  # 只提到灯
        result["device"] = "all_lights"  # 全部灯
        result["device_hint"] = "灯"  # 提示
    # 只说“有点冷 / 温度调到 26 度 / 亮一点”时，按语义推断默认设备（这是“槽位补全”）。
    if result["device"] is None:  # 还没有设备
        if any(k in low for k in ("温度", "冷", "热", "度", "temperature", "warm", "cool")):  # 温度语义
            result["device"] = "ac_living"  # 默认客厅空调
            result["device_hint"] = "温度"  # 提示
        elif any(k in low for k in ("亮度", "亮", "暗", "brightness", "brighter", "dimmer")):  # 亮度语义
            result["device"] = "light_living"  # 默认客厅灯
            result["device_hint"] = "亮度"  # 提示
        elif any(k in low for k in ("音量", "声音", "volume", "sound")):  # 音量语义
            result["device"] = "speaker"  # 默认音箱
            result["device_hint"] = "音量"  # 提示
    for kw, scene in SCENE_WORDS:  # 场景词匹配
        if kw in low:  # 命中
            result["scene"] = scene  # 记录场景
            break  # 一个即可
    # 时间槽位：优先“HH:MM”，其次“N 分钟/小时后”，最后“半小时/一刻钟”。
    m = re.search(r"(\d{1,2})\s*[:：]\s*(\d{2})", low)  # 20:30 形式
    if m:  # 命中
        result["at_time"] = "%02d:%s" % (int(m.group(1)) % 24, m.group(2))  # 规整
    m = re.search(r"(\d+|[一二两三四五六七八九十半])\s*(分钟|分|hours?|小时|h)\s*(后|之后|later|in)", low)  # N 分钟后
    if m:  # 命中
        num = _cn_to_number(m.group(1)) or 0  # 数字
        unit = m.group(2)  # 单位
        result["minutes"] = int(num * 60) if ("小时" in unit or unit.startswith("h")) else int(num)  # 折算分钟
    if result["minutes"] is None:  # 没命中“N 后”
        m = re.search(r"半小时|half an hour", low)  # 半小时
        if m:  # 命中
            result["minutes"] = 30  # 30 分钟
        m2 = re.search(r"一刻钟|quarter", low)  # 一刻钟
        if m2 and result["minutes"] is None:  # 命中
            result["minutes"] = 15  # 15 分钟
    # 英文 “in 20 minutes”
    m = re.search(r"in\s+(\d+)\s*(min|minutes?|hour|hours?)", low)  # 英文表达
    if m and result["minutes"] is None:  # 命中
        num = int(m.group(1))  # 数字
        result["minutes"] = num * 60 if m.group(2).startswith("hour") else num  # 折算
    # 数值槽位：优先“调到 N / 设为 N / N 度 / N%”，其次任何数字。
    m = re.search(r"(?:调到|设为|设置到|set to|to)\s*(\d{1,3})", low)  # 设定句式
    if m:  # 命中
        result["value"] = int(m.group(1))  # 数值
    if result["value"] is None:  # 没命中设定句式
        m = re.search(r"(\d{1,3})\s*(度|%|percent|degrees?)", low)  # N 度 / N%
        if m:  # 命中
            result["value"] = int(m.group(1))  # 数值
    if result["value"] is None:  # 仍然没有 → 试中文数字
        m = re.search(r"(?:调到|设为|设置到)\s*([一二两三四五六七八九十]{1,3})", text)  # 调到三十
        if m:  # 命中
            num = _cn_to_number(m.group(1))  # 转数字
            if num is not None:  # 转换成功
                result["value"] = int(num)  # 记录
    if result["value"] is None:  # 再试“二十六度”
        m = re.search(r"([一二两三四五六七八九十]{1,3})\s*度", text)  # 中文度数
        if m:  # 命中
            num = _cn_to_number(m.group(1))  # 转数字
            if num is not None:  # 成功
                result["value"] = int(num)  # 记录
    result["numbers"] = [int(n) for n in re.findall(r"\d{1,3}", low)]  # 全部数字（解释用）
    return result  # 返回槽位


def intent_probs(text):  # 意图概率
    """返回 (最佳意图, {意图: 概率})。"""
    label, logs = naive_bayes_predict(NB_MODEL, tokenize(text))  # 贝叶斯
    if not logs:  # 空模型
        return "query", {}  # 回退
    biggest = max(logs.values())  # 最大值
    exps = {k: pow(2.718281828, v - biggest) for k, v in logs.items()}  # softmax（减最大值）
    total = sum(exps.values()) or 1.0  # 分母
    return label, {k: round(v / total, 4) for k, v in exps.items()}  # 概率


def parse_command(text):  # 指令解析（NLU 总入口）
    """返回 {intent, probs, slots, rules, text}；规则用于纠正模型。"""
    text = (text or "").strip()  # 去空白
    slots = extract_slots(text)  # 槽位
    label, probs = intent_probs(text)  # 意图
    low = text.lower()  # 小写
    rules = []  # 命中规则
    intent = label  # 初始意图
    if slots["minutes"] or slots["at_time"]:  # 有时间槽位 → 延时
        if intent != "delayed":  # 模型没判延时
            rules.append(
                {"id": "time_slot", "en": "A time expression was found, so the command is treated as delayed.",  # 英文
                 "zh": "检测到时间表达，按延时指令处理。"})  # 中文
        intent = "delayed"  # 纠正
    if any(w in low for w in QUERY_WORDS) and intent not in ("delayed",):  # 查询词
        rules.append(
            {"id": "query_word", "en": "Query vocabulary found, the command is answered instead of executed.",  # 英文
             "zh": "检测到查询用词，改为回答而不是执行。"})  # 中文
        intent = "query"  # 纠正
    if intent in ("power_on", "power_off") and ("暗" in text or "低" in text):  # 语义冲突
        intent = "dimmer"  # 以“调暗/调低”为准
        rules.append({"id": "dimmer_override", "en": "'Darker / lower' overrides the on-off wording.",  # 英文
                      "zh": "“调暗 / 调低”优先于开关措辞。"})  # 中文
    if intent in ("power_on", "power_off") and (
            "亮" in text or "高" in text) and "打开" not in text and "开" not in text:  # 调亮
        intent = "brighter"  # 以“调亮”为准
    if intent in ("power_on", "power_off") and ("冷" in text or "热" in text):  # 有点冷/有点热
        intent = "dimmer" if "冷" in text else "brighter"  # 冷 → 降温；热 → 升温
        rules.append({"id": "feeling", "en": "A feeling word ('cold / hot') maps to a temperature change.",  # 英文
                      "zh": "“有点冷 / 有点热”映射为温度变化。"})  # 中文
    return {"text": text, "intent": intent, "model_intent": label, "probs": probs,  # 返回
            "slots": slots, "rules": rules}  # 结束


# ---------------------------------------------------------------------------
# 三、有限状态机：每类设备的合法状态与转移
# ---------------------------------------------------------------------------

def clamp(value, low, high):  # 数值夹取
    """把 value 限制在 [low, high]。"""
    return max(low, min(high, value))  # 返回区间内


def state_for(spec):  # 设备初始状态
    """按类型返回默认状态的副本。"""
    return copy.deepcopy(DEFAULT_STATE.get(spec["type"], {"power": False}))  # 深拷贝，避免共享


def describe_state(spec, st):  # 状态 -> 人类可读文本
    """返回 (英文, 中文) 描述。"""
    typ = spec["type"]  # 类型
    if typ == "light":  # 灯
        if not st.get("power"):  # 关
            return ("off", "关闭")  # 返回
        return ("on at %d%% brightness" % st.get("brightness", 0), "已开启，亮度 %d%%" % st.get("brightness", 0))  # 开
    if typ == "ac":  # 空调
        if not st.get("power"):  # 关
            return ("off", "关闭")  # 返回
        mode_en = "cooling" if st.get("mode") == "cool" else "heating"  # 模式英文
        mode_zh = "制冷" if st.get("mode") == "cool" else "制热"  # 模式中文
        return ("on, %s at %d°C" % (mode_en, st.get("temp", 26)), "%s %d°C" % (mode_zh, st.get("temp", 26)))  # 开
    if typ == "curtain":  # 窗帘
        pos = st.get("position", 0)  # 开合度
        if pos <= 0:  # 全关
            return ("closed", "已关闭")  # 返回
        if pos >= 100:  # 全开
            return ("fully open", "全部打开")  # 返回
        return ("open %d%%" % pos, "打开 %d%%" % pos)  # 半开
    if typ in ("tv", "speaker"):  # 电视 / 音箱
        if not st.get("power"):  # 关
            return ("off", "关闭")  # 返回
        return ("on, volume %d" % st.get("volume", 0), "已开启，音量 %d" % st.get("volume", 0))  # 开
    if typ == "humidifier":  # 加湿器
        if not st.get("power"):  # 关
            return ("off", "关闭")  # 返回
        return ("on, level %d" % st.get("level", 2), "已开启，档位 %d" % st.get("level", 2))  # 开
    return ("unknown", "未知")  # 兜底


def transition(spec, st, action, value=None):  # 状态机：执行一条动作
    """返回 (新状态, 是否成功, 英文说明, 中文说明)。非法转移返回原状态与原因。"""
    typ = spec["type"]  # 类型
    st = copy.deepcopy(st)  # 不就地修改，便于比对前后差异
    if action == "power_on":  # 打开
        if typ == "curtain":  # 窗帘没有“电源”
            st["position"] = 100  # 视为全开
            return st, True, "Curtain opened fully.", "窗帘已全部打开。"  # 返回
        if st.get("power"):  # 已经开着
            return st, True, "It is already on; nothing changed.", "本来就已经开着，状态未变。"  # 幂等
        st["power"] = True  # 置为开
        return st, True, "Switched on.", "已打开。"  # 返回
    if action == "power_off":  # 关闭
        if typ == "curtain":  # 窗帘
            st["position"] = 0  # 视为全关
            return st, True, "Curtain closed.", "窗帘已关闭。"  # 返回
        if not st.get("power"):  # 已经关着
            return st, True, "It is already off; nothing changed.", "本来就已经关着，状态未变。"  # 幂等
        st["power"] = False  # 置为关
        return st, True, "Switched off.", "已关闭。"  # 返回
    if action == "brighter":  # 调高 / 调亮
        if typ == "light":  # 灯：亮度 +20
            st["power"] = True  # 调亮必然开灯
            st["brightness"] = clamp(int(st.get("brightness", 60)) + 20, 1, 100)  # 亮度上限 100
            return st, True, "Brightness up.", "亮度已调高。"  # 返回
        if typ == "ac":  # 空调：温度 +1（制热更热）
            st["power"] = True  # 开机
            st["mode"] = "heat"  # 制热
            st["temp"] = clamp(int(st.get("temp", 26)) + 1, 16, 30)  # 温度上限 30
            return st, True, "Temperature raised.", "温度已调高。"  # 返回
        if typ in ("tv", "speaker"):  # 音量大
            st["power"] = True  # 开机
            st["volume"] = clamp(int(st.get("volume", 30)) + 10, 0, 100)  # 音量上限 100
            return st, True, "Volume up.", "音量已调大。"  # 返回
        if typ == "curtain":  # 窗帘开一点
            st["position"] = clamp(int(st.get("position", 0)) + 25, 0, 100)  # 开合度 +25
            return st, True, "Curtain opened a bit more.", "窗帘又打开了一些。"  # 返回
        if typ == "humidifier":  # 档位 +1
            st["power"] = True  # 开机
            st["level"] = clamp(int(st.get("level", 2)) + 1, 1, 3)  # 档位 1~3
            return st, True, "Humidity level up.", "加湿档位已调高。"  # 返回
    if action == "dimmer":  # 调低 / 调暗
        if typ == "light":  # 灯
            st["power"] = True  # 保持开
            st["brightness"] = clamp(int(st.get("brightness", 60)) - 20, 1, 100)  # 亮度 -20
            return st, True, "Brightness down.", "亮度已调低。"  # 返回
        if typ == "ac":  # 空调降温
            st["power"] = True  # 开机
            st["mode"] = "cool"  # 制冷
            st["temp"] = clamp(int(st.get("temp", 26)) - 1, 16, 30)  # 下限 16
            return st, True, "Temperature lowered.", "温度已调低。"  # 返回
        if typ in ("tv", "speaker"):  # 音量小
            st["power"] = True  # 开机
            st["volume"] = clamp(int(st.get("volume", 30)) - 10, 0, 100)  # 音量 -10
            return st, True, "Volume down.", "音量已调小。"  # 返回
        if typ == "curtain":  # 窗帘关一点
            st["position"] = clamp(int(st.get("position", 0)) - 25, 0, 100)  # 开合度 -25
            return st, True, "Curtain closed a bit.", "窗帘又关上了一些。"  # 返回
        if typ == "humidifier":  # 档位 -1
            st["level"] = clamp(int(st.get("level", 2)) - 1, 1, 3)  # 档位 1~3
            return st, True, "Humidity level down.", "加湿档位已调低。"  # 返回
    if action == "set":  # 设定具体数值
        if value is None:  # 缺数值
            return st, False, "No value was found in the command.", "指令里没有找到数值。"  # 失败
        if typ == "light":  # 亮度
            st["brightness"] = clamp(int(value), 1, 100)  # 夹取
            st["power"] = st["brightness"] > 0  # 亮度 >0 即开
            return st, True, "Brightness set to %d%%." % st["brightness"], "亮度已设为 %d%%。" % st["brightness"]  # 返回
        if typ == "ac":  # 温度
            st["temp"] = clamp(int(value), 16, 30)  # 16~30
            st["power"] = True  # 开机
            st["mode"] = "cool" if st["temp"] <= 26 else "heat"  # 低于 26 制冷，否则制热
            return st, True, "Temperature set to %d°C." % st["temp"], "温度已设为 %d°C。" % st["temp"]  # 返回
        if typ in ("tv", "speaker"):  # 音量
            st["volume"] = clamp(int(value), 0, 100)  # 0~100
            st["power"] = True  # 开机
            return st, True, "Volume set to %d." % st["volume"], "音量已设为 %d。" % st["volume"]  # 返回
        if typ == "curtain":  # 开合度
            st["position"] = clamp(int(value), 0, 100)  # 0~100
            return st, True, "Curtain set to %d%%." % st["position"], "窗帘开合度已设为 %d%%。" % st["position"]  # 返回
        if typ == "humidifier":  # 档位
            st["level"] = clamp(int(value), 1, 3)  # 1~3
            st["power"] = True  # 开机
            return st, True, "Humidity level set to %d." % st["level"], "加湿档位已设为 %d。" % st["level"]  # 返回
    # 其它组合：该设备不支持这个动作 → 状态机拒绝，并说明原因（可解释性）。
    return st, False, "%s does not support '%s'." % (spec["name_en"], action), "%s 不支持「%s」这个动作。" % (
        spec["name_zh"], action)  # 拒绝


# ---------------------------------------------------------------------------
# 四、场景编排（多设备一次性推到目标状态）
# ---------------------------------------------------------------------------

SCENES = {  # 场景定义
    "movie": {  # 观影
        "en": "Movie night", "zh": "观影模式",  # 名称
        "desc_en": "Dim the lights, close the curtains, turn the TV and speaker on.",  # 英文说明
        "desc_zh": "灯光调暗、关上窗帘、打开电视与音箱。",  # 中文说明
        "targets": {  # 目标状态
            "light_living": {"power": True, "brightness": 15},  # 主灯 15%
            "curtain_living": {"position": 0},  # 窗帘关闭
            "tv": {"power": True, "volume": 35},  # 电视开
            "speaker": {"power": True, "volume": 25},  # 音箱开
            "ac_living": {"power": True, "temp": 25, "mode": "cool"},  # 空调 25 度
        },  # 结束
    },  # 结束
    "sleep": {  # 睡眠
        "en": "Sleep", "zh": "睡眠模式",  # 名称
        "desc_en": "All lights off, curtains closed, bedroom AC on, humidifier on.",  # 英文
        "desc_zh": "全部关灯、窗帘拉上、卧室空调开启、加湿器开启。",  # 中文
        "targets": {  # 目标
            "light_living": {"power": False},  # 客厅灯关
            "light_bed": {"power": False},  # 卧室灯关
            "tv": {"power": False},  # 电视关
            "speaker": {"power": False},  # 音箱关
            "curtain_living": {"position": 0}, "curtain_bed": {"position": 0},  # 窗帘关闭
            "ac_bed": {"power": True, "temp": 26, "mode": "cool"},  # 卧室空调 26
            "humidifier": {"power": True, "level": 2},  # 加湿器
        },  # 结束
    },  # 结束
    "home": {  # 回家
        "en": "Coming home", "zh": "回家模式",  # 名称
        "desc_en": "Living room light on, curtains open, AC on, speaker ready.",  # 英文
        "desc_zh": "客厅灯亮、窗帘打开、空调开启、音箱待命。",  # 中文
        "targets": {  # 目标
            "light_living": {"power": True, "brightness": 80},  # 主灯 80%
            "curtain_living": {"position": 100},  # 窗帘全开
            "ac_living": {"power": True, "temp": 26, "mode": "cool"},  # 空调 26
            "speaker": {"power": True, "volume": 20},  # 音箱待命
            "humidifier": {"power": False},  # 加湿器关
        },  # 结束
    },  # 结束
    "away": {  # 离家
        "en": "Leaving home", "zh": "离家模式",  # 名称
        "desc_en": "Everything off, curtains closed, only the fridge keeps running.",  # 英文
        "desc_zh": "全部设备关闭、窗帘拉上，只保留冰箱等常电设备。",  # 中文
        "targets": {  # 目标
            "light_living": {"power": False}, "light_bed": {"power": False},  # 灯关
            "ac_living": {"power": False}, "ac_bed": {"power": False},  # 空调关
            "tv": {"power": False}, "speaker": {"power": False},  # 电视音箱关
            "curtain_living": {"position": 0}, "curtain_bed": {"position": 0},  # 窗帘关
            "humidifier": {"power": False},  # 加湿器关
        },  # 结束
    },  # 结束
}  # 场景结束


def apply_scene(state, scene_id):  # 执行场景
    """把场景目标状态写入设备，返回变化的设备列表。"""
    scene = SCENES.get(scene_id)  # 取场景
    if not scene:  # 不存在
        return []  # 返回空
    changes = []  # 变化列表
    for dev_id, target in scene["targets"].items():  # 遍历目标
        spec = next((s for s in _catalog() if s["id"] == dev_id), None)  # 找设备
        if not spec:  # 目录里没有
            continue  # 跳过
        before = copy.deepcopy(state["devices"].get(dev_id, state_for(spec)))  # 旧状态
        after = copy.deepcopy(before)  # 新状态
        after.update(target)  # 覆盖目标字段
        state["devices"][dev_id] = after  # 写回
        if before != after:  # 有变化才记录
            changes.append({"device_id": dev_id, "device_en": spec["name_en"],  # 记录变化
                            "device_zh": spec["name_zh"],  # 名称
                            "from_en": describe_state(spec, before)[0],  # 旧状态英文
                            "from_zh": describe_state(spec, before)[1],  # 旧状态中文
                            "to_en": describe_state(spec, after)[0],  # 新状态英文
                            "to_zh": describe_state(spec, after)[1]})  # 新状态中文
    return changes  # 返回


# ---------------------------------------------------------------------------
# 五、规则引擎：自动化（时间 / 温度 / 湿度触发 → 动作）
# ---------------------------------------------------------------------------

SEED_AUTOMATIONS = [  # 内置自动化规则
    {"id": 1, "enabled": True, "trigger": {"type": "temperature", "op": ">", "value": 28},  # 高温
     "action": {"device_id": "ac_living", "action": "set", "value": 25},  # 开空调 25 度
     "name_en": "Hot day: cool the living room", "name_zh": "天气太热：客厅开空调",  # 名称
     "desc_en": "When the indoor temperature goes above 28 degrees, set the living room AC to 25.",  # 说明
     "desc_zh": "室内温度高于 28 度时，把客厅空调设为 25 度制冷。"},  # 中文
    {"id": 2, "enabled": True, "trigger": {"type": "humidity", "op": "<", "value": 35},  # 干燥
     "action": {"device_id": "humidifier", "action": "set", "value": 3},  # 加湿器 3 档
     "name_en": "Dry air: boost the humidifier", "name_zh": "空气太干：加湿器加档",  # 名称
     "desc_en": "When humidity drops below 35 percent, set the humidifier to level 3.",  # 说明
     "desc_zh": "湿度低于 35% 时，把加湿器调到 3 档。"},  # 中文
    {"id": 3, "enabled": True, "trigger": {"type": "time", "op": ">=", "value": "23:00"},  # 深夜
     "action": {"device_id": "light_living", "action": "power_off", "value": None},  # 关客厅灯
     "name_en": "Late night: lights off", "name_zh": "深夜自动关灯",  # 名称
     "desc_en": "After 23:00 the living room light is switched off automatically.",  # 说明
     "desc_zh": "23:00 之后自动关闭客厅主灯。"},  # 中文
    {"id": 4, "enabled": True, "trigger": {"type": "time", "op": ">=", "value": "07:00"},  # 早晨
     "action": {"device_id": "curtain_living", "action": "set", "value": 100},  # 开窗帘
     "name_en": "Morning: open the curtains", "name_zh": "早晨自动开窗帘",  # 名称
     "desc_en": "From 07:00 the living room curtains open fully.",  # 说明
     "desc_zh": "07:00 起把客厅窗帘全部打开。"},  # 中文
]  # 结束


def _compare(left, op, right):  # 比较函数
    """支持 >、>=、<、<=、==；字符串按字典序（HH:MM 可直接比较）。"""
    if op == ">":  # 大于
        return left > right  # 返回
    if op == ">=":  # 大于等于
        return left >= right  # 返回
    if op == "<":  # 小于
        return left < right  # 返回
    if op == "<=":  # 小于等于
        return left <= right  # 返回
    if op == "==":  # 等于
        return left == right  # 返回
    return False  # 未知运算符


def evaluate_rules(state, rules, sensors):  # 规则评估 + 执行
    """返回 {triggered:[...], changes:[...], sensors}；条件成立就执行动作。"""
    fired = []  # 命中的规则
    changes = []  # 设备变化
    now_hhmm = sensors.get("time") or datetime.now().strftime("%H:%M")  # 当前时间
    for rule in rules:  # 遍历规则
        if not rule.get("enabled", True):  # 停用的跳过
            continue  # 继续
        trig = rule.get("trigger") or {}  # 触发条件
        typ = trig.get("type")  # 触发类型
        if typ == "temperature":  # 温度
            left = float(sensors.get("temperature", 0))  # 当前值
        elif typ == "humidity":  # 湿度
            left = float(sensors.get("humidity", 0))  # 当前值
        elif typ == "time":  # 时间
            left = now_hhmm  # 当前时刻
        else:  # 未知
            continue  # 跳过
        if not _compare(left, trig.get("op"), trig.get("value")):  # 条件不成立
            continue  # 跳过
        spec = next((s for s in _catalog() if s["id"] == (rule.get("action") or {}).get("device_id")), None)  # 目标设备
        if not spec:  # 设备不存在
            continue  # 跳过
        before = copy.deepcopy(state["devices"].get(spec["id"], state_for(spec)))  # 旧状态
        after, ok, msg_en, msg_zh = transition(spec, before, rule["action"].get("action"),
                                               rule["action"].get("value"))  # 执行
        state["devices"][spec["id"]] = after  # 写回
        fired.append({"id": rule.get("id"), "name_en": rule.get("name_en"),  # 命中记录
                      "name_zh": rule.get("name_zh"),  # 名称
                      "detail_en": "IF %s %s %s THEN %s %s" % (
                          typ, trig.get("op"), trig.get("value"), spec["name_en"], rule["action"].get("action")),
                      # 英文解释
                      "detail_zh": "如果 %s %s %s，则对「%s」执行 %s" % (
                          typ, trig.get("op"), trig.get("value"), spec["name_zh"], rule["action"].get("action")),  # 中文
                      "message_en": msg_en, "message_zh": msg_zh,  # 结果消息
                      "changed": before != after})  # 是否真的变化
        if before != after:  # 记录变化
            changes.append({"device_id": spec["id"], "device_en": spec["name_en"],  # 设备
                            "device_zh": spec["name_zh"],  # 名称
                            "from_en": describe_state(spec, before)[0], "to_en": describe_state(spec, after)[0],  # 英文
                            "from_zh": describe_state(spec, before)[1], "to_zh": describe_state(spec, after)[1]})  # 中文
    return {"triggered": fired, "changes": changes, "sensors": {"temperature": sensors.get("temperature"),  # 返回
                                                                "humidity": sensors.get("humidity"),
                                                                "time": now_hhmm}}  # 传感器


# ---------------------------------------------------------------------------
# 六、状态存储（每个用户一份设备状态 / 规则 / 延时任务；设备目录全局一份）
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    """共享 Store 由 create_app 注入。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户（可为 None）
    """从 Bearer 或 Cookie 解析会话。"""
    header = request.headers.get("Authorization", "")  # 鉴权头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 取令牌
    return _store().get_session_user(token) if token else None  # 查询


def _catalog():  # 设备目录（管理员可改）
    """首次调用把内置目录写入 kv，之后以 kv 为准。"""
    raw = _store().get_kv("home_devices", None)  # 读取 kv
    if isinstance(raw, list) and raw:  # 已有
        return raw  # 返回
    seed = copy.deepcopy(DEVICE_SPECS)  # 深拷贝种子
    _store().set_kv("home_devices", seed)  # 写入
    return seed  # 返回


def _save_catalog(items):  # 保存设备目录
    """写回 kv 表。"""
    _store().set_kv("home_devices", items)  # upsert
    return items  # 返回


def _state_key(user):  # 状态键
    """每个账号一份设备状态。"""
    return "home_state:%s" % (user["id"] if user else "guest")  # 返回


def _rules_key(user):  # 规则键
    """每个账号一份自动化规则。"""
    return "home_rules:%s" % (user["id"] if user else "guest")  # 返回


def _load_rules(user):  # 读取规则
    """首次调用写入内置规则。"""
    raw = _store().get_kv(_rules_key(user), None)  # 读取
    if isinstance(raw, list) and raw:  # 已有
        return raw  # 返回
    seed = copy.deepcopy(SEED_AUTOMATIONS)  # 深拷贝
    _store().set_kv(_rules_key(user), seed)  # 写入
    return seed  # 返回


def _save_rules(user, rules):  # 保存规则
    """写回 kv。"""
    _store().set_kv(_rules_key(user), rules)  # upsert
    return rules  # 返回


def _load_state(user):  # 读取设备状态
    """返回 {devices:{id:state}, pending:[...]}；缺省值按类型补齐。"""
    raw = _store().get_kv(_state_key(user), None)  # 读取
    state = {"devices": {}, "pending": []}  # 空结构
    if isinstance(raw, dict):  # 已有数据
        state["pending"] = raw.get("pending") or []  # 延时任务
        devices = raw.get("devices") or {}  # 设备状态
        for spec in _catalog():  # 遍历目录
            base = state_for(spec)  # 默认状态
            base.update(devices.get(spec["id"]) or {})  # 合并已保存状态
            state["devices"][spec["id"]] = base  # 写入
    else:  # 首次
        for spec in _catalog():  # 初始化
            state["devices"][spec["id"]] = state_for(spec)  # 默认
    return state  # 返回


def _save_state(user, state):  # 保存状态
    """写回 kv。"""
    _store().set_kv(_state_key(user), state)  # upsert
    return state  # 返回


def _apply_due(state):  # 执行到点的延时任务
    """把到期任务执行掉并返回已执行列表。"""
    now = datetime.now()  # 当前时间
    applied = []  # 已执行
    remain = []  # 未到期
    for task in state.get("pending", []):  # 遍历任务
        try:  # 解析时间
            at = datetime.strptime(task.get("at", ""), "%Y-%m-%d %H:%M")  # 目标时刻
        except Exception:  # 解析失败
            continue  # 丢弃
        if at <= now:  # 已到点
            spec = next((s for s in _catalog() if s["id"] == task.get("device_id")), None)  # 设备
            if spec:  # 存在
                before = copy.deepcopy(state["devices"].get(spec["id"], state_for(spec)))  # 旧状态
                after, ok, msg_en, msg_zh = transition(spec, before, task.get("action"), task.get("value"))  # 执行
                state["devices"][spec["id"]] = after  # 写回
                applied.append({"device_en": spec["name_en"], "device_zh": spec["name_zh"],  # 记录
                                "action": task.get("action"),  # 动作
                                "message_en": msg_en, "message_zh": msg_zh,  # 消息
                                "at": task.get("at")})  # 时间
        else:  # 未到点
            remain.append(task)  # 保留
    state["pending"] = remain  # 更新
    return applied  # 返回


# ---------------------------------------------------------------------------
# 七、能耗统计（按额定功率 + 逐小时使用曲线）
# ---------------------------------------------------------------------------

# 每类设备的 24 小时使用权重曲线（0 表示基本不用，1 表示满负荷）。
HOURLY_PROFILE = {  # 类型 -> 24 个权重
    "light": [0.0, 0.0, 0.0, 0.0, 0.0, 0.1, 0.4, 0.6, 0.2, 0.0, 0.0, 0.0,  # 0~11 点
              0.0, 0.0, 0.0, 0.0, 0.0, 0.4, 0.9, 1.0, 0.9, 0.7, 0.4, 0.1],  # 12~23 点
    "ac": [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.2, 0.3, 0.4, 0.4, 0.4, 0.5,  # 夜间低频
           0.7, 0.9, 1.0, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.2, 0.1],  # 午后高峰
    "curtain": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.2, 0.4, 0.1, 0.0, 0.0, 0.0,  # 早晚各一次
                0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.2, 0.4, 0.2, 0.0, 0.0, 0.0],  # 结束
    "tv": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.1, 0.2, 0.1, 0.0, 0.0,  # 早晨少量
           0.1, 0.2, 0.2, 0.2, 0.3, 0.5, 0.8, 1.0, 0.9, 0.6, 0.2, 0.0],  # 晚间高峰
    "speaker": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.1, 0.2, 0.2, 0.1, 0.0, 0.0,  # 早晨
                0.0, 0.0, 0.1, 0.1, 0.2, 0.3, 0.5, 0.6, 0.5, 0.3, 0.1, 0.0],  # 晚间
    "humidifier": [0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.1, 0.0, 0.0, 0.0, 0.0,  # 夜里常开
                   0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.2, 0.3, 0.4, 0.5, 0.4, 0.3],  # 晚间
}  # 结束
ELECTRICITY_PRICE = 0.58  # 电价（元/度，演示值）


def energy_report(state):  # 能耗报告
    """返回 {today_kwh, cost, by_device:[...], hourly:[24], week:[7], price}。"""
    by_device = []  # 设备能耗
    hourly = [0.0] * 24  # 分时能耗
    total = 0.0  # 总量
    for spec in _catalog():  # 遍历设备
        st = state["devices"].get(spec["id"], {})  # 当前状态
        typ = spec["type"]  # 类型
        # 设备当前是否“在用”：灯/空调/电视/音箱/加湿器看 power，窗帘看开合度是否在中间。
        active = bool(st.get("power")) if typ != "curtain" else (0 < int(st.get("position", 0)) < 100)  # 是否活跃
        factor = 1.0 if active else (0.12 if typ != "curtain" else 0.05)  # 活跃权重（关闭时只有待机）
        profile = HOURLY_PROFILE.get(typ, [0.3] * 24)  # 该类型曲线
        kwh = 0.0  # 单设备总能耗
        for hour in range(24):  # 逐小时
            value = spec["watt"] * profile[hour] * factor / 1000.0  # 千瓦时
            hourly[hour] += value  # 累加
            kwh += value  # 累加
        total += kwh  # 总量
        by_device.append({  # 记录
            "id": spec["id"], "name_en": spec["name_en"], "name_zh": spec["name_zh"],  # 名称
            "room_en": spec["room_en"], "room_zh": spec["room_zh"],  # 房间
            "type": typ, "watt": spec["watt"],  # 类型与功率
            "kwh": round(kwh, 2),  # 能耗
            "active": active,  # 是否活跃
            "share": 0.0,  # 占比（稍后填充）
        })
    for row in by_device:  # 计算占比
        row["share"] = round(row["kwh"] / total, 3) if total else 0.0  # 占比
    by_device.sort(key=lambda r: -r["kwh"])  # 能耗高的排前面
    # 近 7 天：用固定系数缩放，保证刷新结果稳定（演示数据）。
    week = []
    for day in range(7):  # 7 天
        factor = [0.82, 0.91, 1.0, 0.88, 0.95, 1.06, 0.98][day]  # 固定系数
        week.append({"day": day, "kwh": round(total * factor, 2)})  # 记录
    return {"today_kwh": round(total, 2),  # 今日总能耗
            "cost": round(total * ELECTRICITY_PRICE, 2),  # 今日电费
            "price": ELECTRICITY_PRICE,  # 电价
            "by_device": by_device,  # 设备明细
            "hourly": [round(v, 3) for v in hourly],  # 分时
            "week": week,  # 一周
            "note_en": "Estimated from rated wattage and a fixed hourly usage profile; demo data, not metered.",  # 说明
            "note_zh": "按额定功率与固定的小时使用曲线估算，属演示数据，非真实电表读数。"}  # 中文


def devices_payload(state):  # 设备列表 -> 分房间结构
    """返回 [{room_en,room_zh,devices:[...]}]，设备带描述与属性。"""
    rooms = {}  # 房间分组
    for spec in _catalog():  # 遍历目录
        st = state["devices"].get(spec["id"], state_for(spec))  # 状态
        desc_en, desc_zh = describe_state(spec, st)  # 描述
        item = {  # 设备
            "id": spec["id"], "type": spec["type"],  # id 与类型
            "type_en": TYPE_LABELS.get(spec["type"], ("Device", "设备"))[0],  # 类型英文
            "type_zh": TYPE_LABELS.get(spec["type"], ("Device", "设备"))[1],  # 类型中文
            "name_en": spec["name_en"], "name_zh": spec["name_zh"],  # 名称
            "watt": spec["watt"], "state": st,  # 功率与状态
            "desc_en": desc_en, "desc_zh": desc_zh,  # 描述
            "online": True,  # 在线（演示：全部在线）
        }  # 结束
        key = spec["room_en"]  # 房间键
        rooms.setdefault(key, {"room_en": spec["room_en"], "room_zh": spec["room_zh"], "devices": []})  # 初始化
        rooms[key]["devices"].append(item)  # 加入
    return list(rooms.values())  # 返回


# ---------------------------------------------------------------------------
# 八、执行指令（NLU → 状态机 → 结果）
# ---------------------------------------------------------------------------

def _resolve_operations(parsed, state):  # 把意图翻译成具体操作
    """返回 (操作列表, 说明英文, 说明中文, 场景 id 或 None)。"""
    intent = parsed["intent"]  # 意图
    slots = parsed["slots"]  # 槽位
    dev = slots.get("device")  # 设备
    if intent == "scene":  # 场景
        scene = slots.get("scene") or "home"  # 默认回家
        return [], "", "", scene  # 场景交给上层
    if intent == "query":  # 查询
        return [], "", "", None  # 由上层回答
    targets = []  # 目标设备
    if dev == "all_lights":  # 所有灯
        targets = [s["id"] for s in _catalog() if s["type"] == "light"]  # 全部灯
    elif dev:  # 单台设备
        targets = [dev]  # 只这一台
    else:  # 没提到设备
        return [], "I could not find a device in that sentence.", "这句话里没有识别到设备。", None  # 空操作
    ops = []  # 操作列表
    for tid in targets:  # 逐设备
        if intent == "power_on":  # 打开
            ops.append((tid, "power_on", None))  # 记录
        elif intent == "power_off":  # 关闭
            ops.append((tid, "power_off", None))  # 记录
        elif intent == "brighter":  # 调高
            ops.append((tid, "brighter", None))  # 记录
        elif intent == "dimmer":  # 调低
            ops.append((tid, "dimmer", None))  # 记录
        elif intent == "set_value":  # 设定
            ops.append((tid, "set", slots.get("value")))  # 记录
        elif intent == "delayed":  # 延时：拆成“动作”
            act = "power_off" if ("关" in parsed["text"] or "off" in parsed["text"].lower()) else "power_on"  # 推断动作
            ops.append((tid, act, None))  # 记录
        else:  # 其它
            ops.append((tid, "power_on", None))  # 默认打开
    return ops, "", "", None  # 返回


def _query_answer(state, parsed):  # 回答查询类指令
    """返回 (英文, 中文)。"""
    slots = parsed["slots"]  # 槽位
    text = parsed["text"]  # 原文
    dev = slots.get("device")  # 设备
    if dev and dev != "all_lights":  # 问某台设备
        spec = next((s for s in _catalog() if s["id"] == dev), None)  # 找设备
        if spec:  # 找到
            st = state["devices"].get(dev, state_for(spec))  # 状态
            d_en, d_zh = describe_state(spec, st)  # 描述
            return ("%s is currently %s." % (spec["name_en"], d_en), "%s 现在是：%s。" % (spec["name_zh"], d_zh))  # 返回
    if any(k in text for k in ("温度", "几度", "temperature")):  # 问温度
        ac = state["devices"].get("ac_living", {})  # 客厅空调
        if ac.get("power"):  # 开着
            return ("The living room AC is set to %d°C." % ac.get("temp", 26),
                    "客厅空调设定在 %d°C。" % ac.get("temp", 26))  # 返回
        return ("The AC is off right now, so the room follows the outdoor temperature.",
                "空调现在没开，室内温度随室外变化。")  # 关着
    if any(k in text for k in ("湿度", "humid", "dry")):  # 问湿度
        hum = state["devices"].get("humidifier", {})  # 加湿器
        return ("The humidifier is %s." % ("on" if hum.get("power") else "off"),
                "加湿器现在是%s。" % ("开启" if hum.get("power") else "关闭"))  # 返回
    on_count = sum(1 for v in state["devices"].values() if v.get("power"))  # 统计开机设备
    return ("%d devices are switched on." % on_count, "现在有 %d 台设备处于开启状态。" % on_count)  # 汇总回答


def run_command(text, user, state, sensors=None):  # 指令执行主流程
    """返回完整的解析 + 执行结果（供路由直接返回）。"""
    parsed = parse_command(text)  # NLU
    changes = []  # 状态变化
    messages_en = []  # 英文消息
    messages_zh = []  # 中文消息
    scheduled = None  # 延时任务
    scene_changes = None  # 场景变化
    if parsed["intent"] == "query":  # 查询
        ans_en, ans_zh = _query_answer(state, parsed)  # 回答
        messages_en.append(ans_en)  # 记录
        messages_zh.append(ans_zh)  # 记录
    elif parsed["intent"] == "scene":  # 场景
        scene_id = parsed["slots"].get("scene") or "home"  # 场景 id
        scene_changes = apply_scene(state, scene_id)  # 执行
        scene = SCENES.get(scene_id, {})  # 场景元信息
        messages_en.append("%s applied: %d device(s) changed." % (scene.get("en", scene_id), len(scene_changes)))  # 英文
        messages_zh.append("%s已执行，%d 台设备状态发生变化。" % (scene.get("zh", scene_id), len(scene_changes)))  # 中文
    else:  # 设备操作
        ops, err_en, err_zh, _ = _resolve_operations(parsed, state)  # 翻译操作
        if err_en:  # 无法翻译
            messages_en.append(err_en)  # 记录
            messages_zh.append(err_zh)  # 记录
        for dev_id, action, value in ops:  # 逐条执行
            spec = next((s for s in _catalog() if s["id"] == dev_id), None)  # 找设备
            if not spec:  # 不存在
                continue  # 跳过
            before = copy.deepcopy(state["devices"].get(dev_id, state_for(spec)))  # 旧状态
            if parsed["intent"] == "delayed":  # 延时
                minutes = parsed["slots"].get("minutes") or 0  # 分钟数
                target = (datetime.now() + timedelta(minutes=minutes)) if minutes else datetime.now()  # 目标时刻
                at_text = target.strftime("%Y-%m-%d %H:%M")  # 文本
                if parsed["slots"].get("at_time"):  # 指定了钟点
                    hh, mm = parsed["slots"]["at_time"].split(":")  # 拆开
                    at_text = datetime.now().strftime("%Y-%m-%d ") + "%s:%s" % (hh, mm)  # 今天该时刻
                task = {"id": int(datetime.now().timestamp() * 1000),  # 任务 id
                        "at": at_text, "device_id": dev_id,  # 目标设备
                        "action": action, "value": value,  # 动作
                        "label_en": "%s %s at %s" % (action, spec["name_en"], at_text),  # 英文标签
                        "label_zh": "%s %s（%s）" % (at_text, spec["name_zh"], action)}  # 中文标签
                state.setdefault("pending", []).append(task)  # 加入待执行
                scheduled = task  # 记录
                messages_en.append("Okay, I will %s at %s." % (action.replace("_", " "), at_text))  # 英文
                messages_zh.append("好的，我会在 %s %s。" % (at_text, "关闭" if action == "power_off" else "打开"))  # 中文
                continue  # 不做即时执行
            after, ok, msg_en, msg_zh = transition(spec, before, action, value)  # 状态机
            state["devices"][dev_id] = after  # 写回
            messages_en.append(msg_en)  # 记录
            messages_zh.append(msg_zh)  # 记录
            if before != after:  # 有变化
                changes.append({"device_id": dev_id, "device_en": spec["name_en"],  # 记录
                                "device_zh": spec["name_zh"],  # 名称
                                "from_en": describe_state(spec, before)[0], "to_en": describe_state(spec, after)[0],
                                # 英文
                                "from_zh": describe_state(spec, before)[1],
                                "to_zh": describe_state(spec, after)[1]})  # 中文
    applied = _apply_due(state)  # 顺便执行到点任务
    _save_state(user, state)  # 保存状态
    # 规则引擎：命令执行后再评估一次自动化，保证“命令 + 规则”最后状态一致。
    rule_result = evaluate_rules(state, _load_rules(user), sensors or {})  # 评估
    if rule_result["changes"]:  # 有规则触发
        _save_state(user, state)  # 重新保存
    if scheduled:  # 有延时任务
        messages_en.append("Scheduled tasks: %d." % len(state.get("pending", [])))  # 英文
        messages_zh.append("当前有待执行的定时任务 %d 个。" % len(state.get("pending", [])))  # 中文
    explain_en = "Intent '%s' (%.0f%%), slots: device=%s, value=%s, time=%s." % (  # 解释英文
        INTENTS[parsed["intent"]]["en"], 100 * parsed["probs"].get(parsed["intent"], 0),  # 意图与置信度
        parsed["slots"].get("device") or "-", parsed["slots"].get("value"),  # 设备与数值
        parsed["slots"].get("minutes") or parsed["slots"].get("at_time") or "-")  # 时间
    explain_zh = "意图「%s」（置信度 %.0f%%），槽位：设备=%s，数值=%s，时间=%s。" % (  # 解释中文
        INTENTS[parsed["intent"]]["zh"], 100 * parsed["probs"].get(parsed["intent"], 0),  # 意图与置信度
        parsed["slots"].get("device") or "未识别", parsed["slots"].get("value"),  # 设备与数值
        parsed["slots"].get("minutes") or parsed["slots"].get("at_time") or "无")  # 时间
    return {  # 返回
        "command": text,  # 原始指令
        "intent": {"id": parsed["intent"],  # 意图 id
                   "en": INTENTS[parsed["intent"]]["en"],  # 英文名
                   "zh": INTENTS[parsed["intent"]]["zh"],  # 中文名
                   "model_en": INTENTS[parsed["model_intent"]]["en"],  # 模型原始判断
                   "model_zh": INTENTS[parsed["model_intent"]]["zh"],  # 模型原始判断
                   "probs": parsed["probs"],  # 概率
                   "confidence": round(parsed["probs"].get(parsed["intent"], 0), 3)},  # 置信度
        "slots": {"device": parsed["slots"].get("device"),  # 设备槽
                  "device_hint": parsed["slots"].get("device_hint"),  # 命中的说法
                  "value": parsed["slots"].get("value"),  # 数值
                  "minutes": parsed["slots"].get("minutes"),  # 分钟
                  "at_time": parsed["slots"].get("at_time"),  # 钟点
                  "scene": parsed["slots"].get("scene")},  # 场景
        "rules_fired": parsed["rules"],  # NLU 规则
        "changes": changes,  # 设备变化
        "scene": parsed["slots"].get("scene"),  # 场景 id
        "scene_changes": scene_changes,  # 场景变化
        "scheduled": scheduled,  # 延时任务
        "pending": state.get("pending", []),  # 全部待执行
        "applied_now": applied,  # 本次到点执行
        "automation": {"triggered": rule_result["triggered"],  # 自动化触发
                       "changes": rule_result["changes"]},  # 自动化变化
        "message_en": " ".join(messages_en),  # 英文消息
        "message_zh": "".join(messages_zh),  # 中文消息
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解释
        "devices": devices_payload(state),  # 最新设备状态
    }  # 结束


# ---------------------------------------------------------------------------
# 九、路由
# ---------------------------------------------------------------------------

@bp.post("/engine/device")  # 直接控制单台设备
def control_device():  # 视图
    """面板上的开关 / 滑杆走这里：直接驱动状态机，不经过 NLU。"""
    data = request.get_json(silent=True) or {}  # 解析
    dev_id = data.get("device_id") or ""  # 设备 id
    action = data.get("action") or ""  # 动作
    if action not in ("power_on", "power_off", "brighter", "dimmer", "set"):  # 动作白名单
        return jsonify({"ok": False, "error": "unsupported action"}), 400  # 400
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    spec = next((s for s in _catalog() if s["id"] == dev_id), None)  # 查找设备
    if not spec:  # 不存在
        return jsonify({"ok": False, "error": "device not found"}), 404  # 404
    before = copy.deepcopy(state["devices"].get(dev_id, state_for(spec)))  # 旧状态
    after, ok, msg_en, msg_zh = transition(spec, before, action, data.get("value"))  # 状态机
    state["devices"][dev_id] = after  # 写回
    _save_state(user, state)  # 保存
    if user:  # 审计
        _store().log(user["username"], "home_device_control", {"id": dev_id, "action": action})  # 记录
    return jsonify({"ok": True, "data": {  # 返回
        "applied": ok, "message_en": msg_en, "message_zh": msg_zh,  # 结果
        "device": {"id": dev_id, "name_en": spec["name_en"], "name_zh": spec["name_zh"],  # 设备
                   "state": after,  # 新状态
                   "desc_en": describe_state(spec, after)[0],  # 英文描述
                   "desc_zh": describe_state(spec, after)[1]},  # 中文描述
        "changed": before != after,  # 是否变化
        "rooms": devices_payload(state),  # 最新全部设备
    }})  # 结束


@bp.get("/engine/devices")  # 设备列表
def devices():  # 视图
    """返回分房间的设备、延时任务与（可选）规则评估结果。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 读取状态
    applied = _apply_due(state)  # 执行到点任务
    if applied:  # 有执行
        _save_state(user, state)  # 保存
    sensors = {"temperature": _num(request.args.get("temperature"), 26.5),  # 模拟传感器：温度
               "humidity": _num(request.args.get("humidity"), 48),  # 湿度
               "time": request.args.get("time") or datetime.now().strftime("%H:%M")}  # 时间
    rules = _load_rules(user)  # 规则
    evaluation = evaluate_rules(state, rules, sensors)  # 评估
    if evaluation["changes"]:  # 有变化则保存
        _save_state(user, state)  # 保存
    return jsonify({"ok": True, "data": {  # 返回
        "rooms": devices_payload(state),  # 分房间设备
        "pending": state.get("pending", []),  # 延时任务
        "applied_now": applied,  # 本次到点
        "automation": evaluation,  # 规则评估
        "sensors": evaluation["sensors"],  # 传感器值
        "scenes": [{"id": k, "en": v["en"], "zh": v["zh"],  # 场景列表
                    "desc_en": v["desc_en"], "desc_zh": v["desc_zh"]}  # 说明
                   for k, v in SCENES.items()],  # 推导
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.post("/engine/command")  # 自然语言指令
def command():  # 视图
    """解析并执行一句自然语言指令，返回意图、槽位、状态变化与解释。"""
    data = request.get_json(silent=True) or {}  # 解析
    text = (data.get("text") or "").strip()  # 指令文本
    if not text:  # 空
        return jsonify({"ok": False, "error": "command text is required"}), 400  # 400
    if len(text) > 200:  # 过长
        return jsonify({"ok": False, "error": "command is too long"}), 413  # 413
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    sensors = {"temperature": _num(data.get("temperature"), 26.5),  # 传感器温度
               "humidity": _num(data.get("humidity"), 48),  # 传感器湿度
               "time": data.get("time") or datetime.now().strftime("%H:%M")}  # 时间
    result = run_command(text, user, state, sensors)  # 执行
    if user:  # 登录用户
        _store().add_record(user["id"], "home_command", {  # 历史记录
            "text": text,  # 指令
            "intent": result["intent"]["id"],  # 意图
            "slots": result["slots"],  # 槽位
            "changes": result["changes"],  # 变化
            "message_en": result["message_en"],  # 英文消息
            "message_zh": result["message_zh"],  # 中文消息
            "scheduled": bool(result["scheduled"]),  # 是否延时
        })  # 结束
        _store().log(user["username"], "home_command", {"intent": result["intent"]["id"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/scene")  # 一键场景
def scene():  # 视图
    """执行指定场景，返回变化的设备与最新状态。"""
    data = request.get_json(silent=True) or {}  # 解析
    scene_id = data.get("scene") or data.get("id") or ""  # 场景 id
    if scene_id not in SCENES:  # 不存在
        return jsonify({"ok": False, "error": "unknown scene"}), 400  # 400
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    changes = apply_scene(state, scene_id)  # 执行
    _save_state(user, state)  # 保存
    if user:  # 记录
        _store().log(user["username"], "home_scene", {"scene": scene_id, "changes": len(changes)})  # 审计
        _store().add_record(user["id"], "home_command", {  # 也写进指令历史
            "text": "scene:" + scene_id,  # 文本
            "intent": "scene",  # 意图
            "changes": changes,  # 变化
            "message_en": "%s applied." % SCENES[scene_id]["en"],  # 英文
            "message_zh": "%s已执行。" % SCENES[scene_id]["zh"],  # 中文
        })  # 结束
    return jsonify({"ok": True, "data": {  # 返回
        "scene": scene_id,  # 场景
        "scene_en": SCENES[scene_id]["en"], "scene_zh": SCENES[scene_id]["zh"],  # 名称
        "changes": changes,  # 变化
        "rooms": devices_payload(state),  # 最新设备
        "message_en": "%s applied: %d device(s) changed." % (SCENES[scene_id]["en"], len(changes)),  # 英文
        "message_zh": "%s已执行，%d 台设备发生变化。" % (SCENES[scene_id]["zh"], len(changes)),  # 中文
    }})  # 结束


@bp.get("/engine/automations")  # 自动化规则
def automations():  # 视图
    """返回规则列表，并用给定传感器值做一次“不执行”的评估。"""
    user = _current_user()  # 当前用户
    rules = _load_rules(user)  # 规则
    sensors = {"temperature": _num(request.args.get("temperature"), 26.5),  # 温度
               "humidity": _num(request.args.get("humidity"), 48),  # 湿度
               "time": request.args.get("time") or datetime.now().strftime("%H:%M")}  # 时间
    preview = []  # 预览（只看条件，不改状态）
    for rule in rules:  # 遍历
        trig = rule.get("trigger") or {}  # 条件
        typ = trig.get("type")  # 类型
        left = sensors.get("temperature") if typ == "temperature" else (
            sensors.get("humidity") if typ == "humidity" else sensors.get("time"))  # 当前值
        preview.append({"id": rule.get("id"), "matched": _compare(left, trig.get("op"), trig.get("value")),  # 是否满足
                        "current": left})  # 当前值
    return jsonify({"ok": True, "data": {  # 返回
        "automations": rules,  # 规则
        "preview": preview,  # 预览
        "sensors": sensors,  # 传感器
        "devices": [{"id": s["id"], "name_en": s["name_en"], "name_zh": s["name_zh"],  # 可被规则控制的设备
                     "type": s["type"]} for s in _catalog()],  # 列表
        "types": [{"id": k, "en": v[0], "zh": v[1]} for k, v in TYPE_LABELS.items()],  # 类型
    }})  # 结束


@bp.post("/engine/automations")  # 新建规则
def add_automation():  # 视图
    """新建一条自动化：触发条件 + 动作。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": False, "error": "please sign in to save automations"}), 401  # 401
    data = request.get_json(silent=True) or {}  # 解析
    trig = data.get("trigger") or {}  # 触发条件
    action = data.get("action") or {}  # 动作
    typ = trig.get("type")  # 类型
    if typ not in ("time", "temperature", "humidity"):  # 非法类型
        return jsonify({"ok": False, "error": "trigger type must be time, temperature or humidity"}), 400  # 400
    op = trig.get("op") or ">"  # 比较符
    if op not in (">", ">=", "<", "<=", "=="):  # 非法比较符
        return jsonify({"ok": False, "error": "unsupported operator"}), 400  # 400
    value = trig.get("value")  # 阈值
    if typ == "time":  # 时间触发
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", str(value or "")):  # HH:MM 校验
            return jsonify({"ok": False, "error": "time value must be HH:MM"}), 400  # 400
    else:  # 数值触发
        try:
            value = float(value)  # 转数字
        except (TypeError, ValueError):  # 非法
            return jsonify({"ok": False, "error": "threshold must be a number"}), 400  # 400
    dev_id = action.get("device_id")  # 目标设备
    spec = next((s for s in _catalog() if s["id"] == dev_id), None)  # 查找
    if not spec:  # 不存在
        return jsonify({"ok": False, "error": "unknown device"}), 400  # 400
    act = action.get("action") or "power_on"  # 动作
    if act not in ("power_on", "power_off", "brighter", "dimmer", "set"):  # 动作白名单
        return jsonify({"ok": False, "error": "unsupported action"}), 400  # 400
    rules = _load_rules(user)  # 现有规则
    new_id = max([int(r.get("id", 0)) for r in rules] + [0]) + 1  # 新 id
    rule = {"id": new_id, "enabled": True,  # 新规则
            "trigger": {"type": typ, "op": op, "value": value},  # 条件
            "action": {"device_id": dev_id, "action": act, "value": action.get("value")},  # 动作
            "name_en": (data.get("name_en") or "%s on %s" % (act.replace("_", " "), spec["name_en"]))[:80],  # 名称
            "name_zh": (data.get("name_zh") or "%s 时 %s" % (value, spec["name_zh"]))[:80],  # 名称中文
            "desc_en": "IF %s %s %s THEN %s %s" % (typ, op, value, spec["name_en"], act),  # 说明
            "desc_zh": "如果 %s %s %s，则对「%s」执行 %s" % (typ, op, value, spec["name_zh"], act)}  # 中文说明
    rules.append(rule)  # 追加
    _save_rules(user, rules)  # 保存
    _store().log(user["username"], "home_automation_add", {"id": new_id})  # 审计
    return jsonify({"ok": True, "data": {"automation": rule, "automations": rules}})  # 返回


@bp.delete("/engine/automations/<int:rid>")  # 删除规则
def delete_automation(rid):  # 视图
    """按 id 删除一条自动化规则。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": False, "error": "please sign in"}), 401  # 401
    rules = _load_rules(user)  # 现有
    kept = [r for r in rules if int(r.get("id", 0)) != rid]  # 过滤
    if len(kept) == len(rules):  # 没删到
        return jsonify({"ok": False, "error": "automation not found"}), 404  # 404
    _save_rules(user, kept)  # 保存
    _store().log(user["username"], "home_automation_delete", {"id": rid})  # 审计
    return jsonify({"ok": True, "data": {"automations": kept}})  # 返回


@bp.post("/engine/automations/evaluate")  # 评估并执行
def evaluate_automations():  # 视图
    """用给定传感器值评估全部规则；条件成立的会真正执行。"""
    data = request.get_json(silent=True) or {}  # 解析
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    sensors = {"temperature": _num(data.get("temperature"), 26.5),  # 温度
               "humidity": _num(data.get("humidity"), 48),  # 湿度
               "time": data.get("time") or datetime.now().strftime("%H:%M")}  # 时间
    result = evaluate_rules(state, _load_rules(user), sensors)  # 评估
    _save_state(user, state)  # 保存
    if user:  # 审计
        _store().log(user["username"], "home_automation_eval", {"triggered": len(result["triggered"])})  # 记录
    return jsonify({"ok": True, "data": {  # 返回
        "triggered": result["triggered"], "changes": result["changes"],  # 结果
        "sensors": result["sensors"], "rooms": devices_payload(state),  # 传感器与设备
        "message_en": "%d rule(s) fired, %d device(s) changed." % (len(result["triggered"]), len(result["changes"])),
        # 英文
        "message_zh": "命中 %d 条规则，%d 台设备发生变化。" % (len(result["triggered"]), len(result["changes"])),  # 中文
    }})  # 结束


@bp.get("/engine/energy")  # 能耗统计
def energy():  # 视图
    """返回今日能耗、分设备占比、分时曲线与一周趋势。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    report = energy_report(state)  # 计算
    return jsonify({"ok": True, "data": report})  # 返回


@bp.get("/engine/history")  # 指令历史
def history():  # 视图
    """返回当前账号最近的指令记录。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    rows = _store().list_records(user_id=user["id"], kind="home_command", limit=40)  # 查询
    items = []  # 结果
    for row in rows:  # 逐条
        payload = row.get("payload") or {}  # 业务数据
        intent = payload.get("intent") or ""  # 意图
        items.append({"id": row["id"], "created_at": row["created_at"],  # 基础
                      "text": payload.get("text"),  # 指令
                      "intent": intent,  # 意图 id
                      "intent_en": INTENTS.get(intent, {}).get("en", intent),  # 意图英文
                      "intent_zh": INTENTS.get(intent, {}).get("zh", intent),  # 意图中文
                      "changes": payload.get("changes") or [],  # 变化
                      "message_en": payload.get("message_en"),  # 英文消息
                      "message_zh": payload.get("message_zh"),  # 中文消息
                      "scheduled": payload.get("scheduled", False)})  # 是否延时
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回


@bp.patch("/engine/devices/<did>")  # 管理员：设备管理
def update_device(did):  # 视图
    """管理员修改设备名称与额定功率（影响能耗计算）。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 解析
    items = _catalog()  # 目录
    target = next((s for s in items if s["id"] == did), None)  # 查找
    if not target:  # 不存在
        return jsonify({"ok": False, "error": "device not found"}), 404  # 404
    if data.get("name_zh"):  # 改中文名
        target["name_zh"] = str(data["name_zh"]).strip()[:30]  # 写入
    if data.get("name_en"):  # 改英文名
        target["name_en"] = str(data["name_en"]).strip()[:40]  # 写入
    if data.get("watt") is not None:  # 改功率
        try:
            target["watt"] = max(1, min(5000, int(data["watt"])))  # 1~5000 W
        except (TypeError, ValueError):  # 非法
            return jsonify({"ok": False, "error": "watt must be a number"}), 400  # 400
    _save_catalog(items)  # 保存
    _store().log(user["username"], "home_device_update", {"id": did})  # 审计
    return jsonify({"ok": True, "data": {"devices": items}})  # 返回


def _num(value, default):  # 安全转数字
    """把请求参数转成 float，失败时返回默认值。"""
    try:
        return float(value)  # 转换
    except (TypeError, ValueError):  # 失败
        return default  # 默认
