# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码：中文注释与中文字段需要正确存储。
"""
domain.py —— 杭州文旅规划师的业务后端。

整体流程（一次 /plan 请求）：
1. 校验用户约束（人群画像、天数、每日时长、兴趣、预算、行动能力、节奏、出发日期）；
2. 依据兴趣、人气、行动能力与距离半径对 28 个杭州景点打分，选出候选；
3. 以龙翔桥换乘枢纽为起终点，用最近邻构造初始路线，再用 2-opt 消除交叉边；
4. 对相邻景点逐段运行 A*（h 为直线距离换算的时间下界，保证最优且可采纳）；
5. 用训练好的 Ridge 回归预测逐小时拥挤度，把每个景点安排到当天最不拥挤且可行的时段；
6. 计算门票、餐饮、市内交通预算，汇总距离、时长与质量分，检索离线语料作为依据；
7. 生成带地图坐标、时间轴、贴士、证据的行程单，保存到数据库并提供历史、统计与模型接口。

所有接口位于 /api/domain/planner 下，除健康类接口外均要求登录；
普通用户只能访问自己的行程，管理员可以查看全部。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读写景点、模型、行程 JSON。
import math  # ↑ 三角函数、球面距离与取整。
import os  # ↑ 拼接资源路径。
import re  # ↑ 校验出发时间格式。
from datetime import datetime, date, timedelta  # ↑ 计算行程日期与周末/节假日。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径、数据库、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import search  # ↑ 平台内置 A* 与 2-opt 实现。

# ↓ 业务蓝图：所有规划接口统一前缀，便于与平台接口区分。
bp = Blueprint("planner", __name__, url_prefix="/api/domain/planner")


# ------------------------------ 资源加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹，避免单个坏文件导致启动失败。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认值。
        return default


# ↓ 景点种子：28 个杭州文旅景点（含西湖十景）。
ATTRACTIONS = _load_json(os.path.join(config.SEED_DIR, "attractions.json"), [])
# ↓ 以 id 建索引，规划与详情查询都走 O(1)。
ATTRACTIONS_BY_ID = {item["id"]: item for item in ATTRACTIONS}
# ↓ 贴士库：按人群、行动能力、景点类型组织。
TIPS_LIB = _load_json(os.path.join(config.SEED_DIR, "tips.json"), {})
# ↓ 训练好的拥挤度岭回归模型。
CROWD_MODEL = _load_json(os.path.join(config.MODEL_DIR, "crowd_ridge.json"), {})
# ↓ 预计算的距离矩阵与坐标。
GEO = _load_json(os.path.join(config.MODEL_DIR, "geo.json"), {})
# ↓ 景点类型顺序：必须与训练脚本一致，否则独热编码会错位。
CATEGORIES = CROWD_MODEL.get("categories") or sorted({a["category"] for a in ATTRACTIONS})
# ↓ 特征名（展示与调试用）。
FEATURES = CROWD_MODEL.get("features", [])
# ↓ 模型系数与截距。
COEF = CROWD_MODEL.get("coef", [])
INTERCEPT = float(CROWD_MODEL.get("intercept", 0.0))
# ↓ 天气等级映射。
WEATHER_LEVELS = CROWD_MODEL.get("weather_levels", {"clear": 0.0, "cloudy": 0.33, "light_rain": 0.66, "rain": 1.0})
# ↓ 模型评估指标。
MODEL_METRICS = CROWD_MODEL.get("metrics", {})
# ↓ 离线检索模型：加载杭州文旅语料，用于给出“依据”。
BRAIN = llm.get_engine("hangzhou_planner", ["corpus.json"])

# ↓ 换乘枢纽（每天行程的起点与终点），坐标与训练脚本保持一致。
HUB = GEO.get("hub") or {"id": "hub_longxiangqiao", "name_en": "Longxiangqiao Hub",
                         "name_zh": "龙翔桥枢纽", "lat": 30.251, "lng": 120.164}

# ↓ 人群画像对应的默认出行人数（用于票价与餐饮估算）。
PROFILE_PARTY = {"with_elderly": 3, "with_children": 3, "couple": 2, "solo": 1}
# ↓ 人群画像的中英文名称与说明，供前端表单和标题使用。
PROFILE_LABELS = {
    "with_elderly": {"en": "With elderly", "zh": "带老人"},
    "with_children": {"en": "With children", "zh": "亲子"},
    "couple": {"en": "Couple", "zh": "情侣"},
    "solo": {"en": "Solo traveller", "zh": "独行"},
}
# ↓ 行动能力对应的平均移动速度（公里/小时），轮椅与婴儿车更慢。
MOBILITY_SPEED = {"standard": 20.0, "elderly": 14.0, "wheelchair": 11.0, "stroller": 13.0}
# ↓ 行动能力的中英文名称。
MOBILITY_LABELS = {
    "standard": {"en": "Standard", "zh": "行动自如"},
    "elderly": {"en": "Elderly-friendly", "zh": "老人友好"},
    "wheelchair": {"en": "Wheelchair", "zh": "轮椅出行"},
    "stroller": {"en": "Stroller", "zh": "婴儿车"},
}
# ↓ 节奏对应的“每天目标景点数”。
PACE_TARGET = {"relaxed": 4.6, "balanced": 4.8, "packed": 5.4}
# ↓ 节奏对应的“每人每天餐饮预算”。
PACE_MEAL = {"relaxed": 85, "balanced": 100, "packed": 115}
# ↓ 节奏的中英文名称。
PACE_LABELS = {
    "relaxed": {"en": "Relaxed", "zh": "轻松"},
    "balanced": {"en": "Balanced", "zh": "均衡"},
    "packed": {"en": "Packed", "zh": "紧凑"},
}
# ↓ 兴趣关键词到景点标签/类型的映射，用于打分。
INTEREST_MAP = {
    "scenery": {"tags": {"scenic", "photo", "nature"}, "categories": {"west_lake", "lake", "river", "nature"}},
    "culture": {"tags": {"culture", "history", "museum", "temple"},
                "categories": {"museum", "temple", "pagoda", "historic"}},
    "history": {"tags": {"history", "culture"}, "categories": {"historic", "temple", "pagoda", "canal", "street"}},
    "family": {"tags": {"children", "family", "show"}, "categories": {"theme_park", "wetland", "museum"}},
    "nature": {"tags": {"nature"}, "categories": {"nature", "wetland", "lake", "river"}},
    "food": {"tags": {"food", "shopping"}, "categories": {"street"}},
    "photo": {"tags": {"photo", "scenic", "night"}, "categories": {"west_lake", "pagoda", "lake"}},
    "tea": {"tags": {"tea"}, "categories": {"tea"}},
    "night": {"tags": {"night", "show"}, "categories": {"street", "river", "theme_park"}},
    "shopping": {"tags": {"shopping", "food"}, "categories": {"street"}},
}
# ↓ 允许的兴趣键，用于校验前端输入。
INTEREST_KEYS = list(INTEREST_MAP.keys())
# ↓ 兴趣的中英文名称。
INTEREST_LABELS = {
    "scenery": {"en": "Scenery", "zh": "湖光山色"},
    "culture": {"en": "Culture", "zh": "人文"},
    "history": {"en": "History", "zh": "历史"},
    "family": {"en": "Family fun", "zh": "亲子玩法"},
    "nature": {"en": "Nature", "zh": "自然"},
    "food": {"en": "Food", "zh": "美食"},
    "photo": {"en": "Photography", "zh": "摄影"},
    "tea": {"en": "Tea", "zh": "茶文化"},
    "night": {"en": "Night views", "zh": "夜景"},
    "shopping": {"en": "Shopping", "zh": "购物"},
}


# ------------------------------ 通用工具 ------------------------------

def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """球面距离（公里）：与训练脚本完全相同的 Haversine 公式。"""
    # ↓ 地球平均半径（公里）。
    radius = 6371.0088
    # ↓ 转弧度。
    p1, p2 = math.radians(lat1), math.radians(lat2)
    # ↓ 纬度差。
    dp = math.radians(lat2 - lat1)
    # ↓ 经度差。
    dl = math.radians(lng2 - lng1)
    # ↓ Haversine 核心。
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    # ↓ 返回距离。
    return 2 * radius * math.asin(math.sqrt(a))


# ↓ 全局 id 到距离矩阵下标的映射：一次构建，后续查表。
GEO_INDEX = {node_id: idx for idx, node_id in enumerate(GEO.get("ids", []))}


def _distance_km(a_id: str, b_id: str) -> float:
    """查询两点距离：优先用预计算矩阵，缺失时回退球面公式。"""
    # ↓ 下标。
    i, j = GEO_INDEX.get(a_id), GEO_INDEX.get(b_id)
    # ↓ 命中矩阵。
    if i is not None and j is not None and GEO.get("km"):
        # ↓ 返回矩阵值。
        return float(GEO["km"][i][j])
    # ↓ 回退：取坐标手工计算。
    a = ATTRACTIONS_BY_ID.get(a_id) or HUB
    # ↓ 第二点。
    b = ATTRACTIONS_BY_ID.get(b_id) or HUB
    # ↓ 返回。
    return _haversine_km(a["lat"], a["lng"], b["lat"], b["lng"])


def _travel_minutes(a_id: str, b_id: str, mobility: str) -> float:
    """把距离换算为市内通行时间（分钟）。

    公式 = 距离 / 速度 × 60 × 1.12 + 4：
    - 1.12 是道路绕行系数（直线距离通常短于实际道路）；
    - 4 分钟是上下车/等车固定开销，避免出现“0 分钟移动”的不真实时间轴。
    """
    # ↓ 速度。
    speed = MOBILITY_SPEED.get(mobility, 20.0)
    # ↓ 距离。
    km = _distance_km(a_id, b_id)
    # ↓ 返回分钟。
    return round(km / speed * 60.0 * 1.12 + 4.0, 1)


def _fmt_time(minutes: float) -> str:
    """把“从零点开始的分钟数”格式化为 HH:MM。"""
    # ↓ 取整并做 24 小时回绕。
    total = int(round(minutes)) % (24 * 60)
    # ↓ 小时。
    hour = total // 60
    # ↓ 分钟。
    minute = total % 60
    # ↓ 字符串。
    return f"{hour:02d}:{minute:02d}"


def _parse_time(text: str, default: float) -> float:
    """把 HH:MM 解析为分钟；非法输入回退默认值。"""
    # ↓ 正则匹配。
    match = re.match(r"^(\d{1,2}):(\d{2})$", (text or "").strip())
    # ↓ 不匹配直接回退。
    if not match:
        return default
    # ↓ 小时与分钟。
    hour, minute = int(match.group(1)), int(match.group(2))
    # ↓ 合法性检查。
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return default
    # ↓ 返回分钟。
    return hour * 60.0 + minute


def _is_holiday(day: date) -> bool:
    """粗略的法定节假日判断：元旦、劳动节、国庆，用于拥挤度特征。"""
    # ↓ 月日字符串。
    key = day.strftime("%m-%d")
    # ↓ 固定节假日集合。
    return key in {"01-01", "05-01", "05-02", "05-03", "10-01", "10-02", "10-03", "10-04", "10-05", "10-06", "10-07"}


# ------------------------------ 拥挤度模型 ------------------------------

def _crowd_features(attraction: dict, hour: float, weekend: int, holiday: int, weather_key: str) -> list[float]:
    """构造与训练脚本完全一致的 21 维特征向量。"""
    # ↓ 一阶角频率（24 小时周期）。
    a1 = 2.0 * math.pi * hour / 24.0
    # ↓ 二阶角频率（12 小时周期）。
    a2 = 2.0 * math.pi * hour / 12.0
    # ↓ 前四项：小时的 sin/cos 两阶。
    parts = [math.sin(a1), math.cos(a1), math.sin(a2), math.cos(a2)]
    # ↓ 周末、节假日、天气、基准人气。
    parts += [float(weekend), float(holiday), float(WEATHER_LEVELS.get(weather_key, 0.0)),
              float(attraction.get("crowd_base", 0.5))]
    # ↓ 类型独热编码。
    for category in CATEGORIES:
        # ↓ 当前景点是否属于该类型。
        parts.append(1.0 if attraction.get("category") == category else 0.0)
    # ↓ 返回。
    return parts


def _predict_crowd(attraction: dict, hour: float, weekend: int, holiday: int, weather_key: str = "clear") -> float:
    """用 Ridge 系数预测拥挤指数（0~1）；模型缺失时用规则公式降级。"""
    # ↓ 特征。
    features = _crowd_features(attraction, hour, weekend, holiday, weather_key)
    # ↓ 模型可用且维度一致。
    if COEF and len(COEF) == len(features):
        # ↓ 线性组合。
        value = INTERCEPT + sum(c * x for c, x in zip(COEF, features))
        # ↓ 截断到合理区间。
        return round(max(0.02, min(0.98, value)), 4)
    # ↓ 降级规则：上午/下午双峰 + 日类型 + 天气。
    morning = 0.45 * math.exp(-((hour - 10.5) ** 2) / (2 * 1.9 ** 2))
    # ↓ 下午峰。
    afternoon = 0.35 * math.exp(-((hour - 15.0) ** 2) / (2 * 2.1 ** 2))
    # ↓ 日类型系数。
    day_mult = 1.5 if holiday else (1.32 if weekend else 1.0)
    # ↓ 天气系数。
    weather_mult = {0.0: 1.0, 0.33: 0.92, 0.66: 0.74, 1.0: 0.58}.get(WEATHER_LEVELS.get(weather_key, 0.0), 1.0)
    # ↓ 组合。
    value = attraction.get("crowd_base", 0.5) * 0.28 + (morning + afternoon) * day_mult * weather_mult
    # ↓ 截断。
    return round(max(0.02, min(0.96, value)), 4)


def _crowd_level(value: float) -> str:
    """把拥挤指数转成离散等级，便于前端着色。"""
    # ↓ 分级阈值。
    if value < 0.35:
        return "low"
    # ↓ 中等。
    if value < 0.6:
        return "moderate"
    # ↓ 偏高。
    if value < 0.78:
        return "high"
    # ↓ 极高。
    return "very_high"


def _crowd_curve(attraction: dict, weekend: int, holiday: int) -> list[dict]:
    """生成 8:00-20:00 的整点拥挤曲线，供景点详情与前端图表展示。"""
    # ↓ 结果。
    rows = []
    # ↓ 逐小时。
    for hour in range(8, 21):
        # ↓ 预测并用整数小时。
        value = _predict_crowd(attraction, float(hour), weekend, holiday)
        # ↓ 追加。
        rows.append({"hour": hour, "crowd": value, "level": _crowd_level(value)})
    # ↓ 返回。
    return rows


def _slot_crowd(attraction: dict, start_min: float, duration: int, weekend: int, holiday: int) -> float:
    """计算某个停留时段内的平均拥挤度：每 30 分钟采样一次。"""
    # ↓ 累计。
    total = 0.0
    # ↓ 采样数。
    count = 0
    # ↓ 从开始时间遍历到结束。
    t = start_min
    # ↓ 循环。
    while t < start_min + duration:
        # ↓ 累加预测。
        total += _predict_crowd(attraction, t / 60.0, weekend, holiday)
        # ↓ 采样数加一。
        count += 1
        # ↓ 前进 30 分钟。
        t += 30
    # ↓ 返回均值（至少采样一次）。
    return round(total / max(1, count), 4)


# ------------------------------ 候选打分与筛选 ------------------------------

def _interest_hits(attraction: dict, interests: list[str]) -> float:
    """统计景点命中的兴趣权重：类型命中权重 2.5，标签命中权重 1.0。

    为什么类型权重大于标签：类型是景点的本质属性（例如“西湖十景”就是 west_lake），
    而标签较宽泛（很多街道也带 photo），权重更高才能让“湖光山色”真的选到西湖。
    """
    # ↓ 命中权重。
    hits = 0.0
    # ↓ 标签集合。
    tags = set(attraction.get("tags", []))
    # ↓ 遍历兴趣。
    for key in interests:
        # ↓ 对应映射。
        mapping = INTEREST_MAP.get(key)
        # ↓ 未知兴趣跳过。
        if not mapping:
            continue
        # ↓ 类型命中优先且权重更高。
        if attraction.get("category") in mapping["categories"]:
            hits += 2.5
        # ↓ 标签命中次之。
        elif tags & mapping["tags"]:
            hits += 1.0
    # ↓ 返回。
    return hits


def _profile_bonus(attraction: dict, profile: str) -> float:
    """人群画像带来的额外偏好分。"""
    # ↓ 初始 0。
    bonus = 0.0
    # ↓ 带老人：低强度、有座椅、可无障碍。
    if profile == "with_elderly":
        # ↓ 低强度加分。
        bonus += 1.1 if attraction.get("intensity") == "low" else (
            -0.9 if attraction.get("intensity") == "high" else 0.0)
        # ↓ 老人友好加分。
        bonus += 0.5 if attraction.get("elderly") else 0.0
    # ↓ 亲子：互动、演出、室内。
    elif profile == "with_children":
        # ↓ 儿童友好加分。
        bonus += 1.0 if attraction.get("children") else -0.6
        # ↓ 主题乐园比普通湿地/博物馆更适合“亲子游宋城”这类需求。
        bonus += 1.5 if attraction.get("category") == "theme_park" else (
            0.5 if attraction.get("category") in {"wetland", "museum"} else 0.0)
    # ↓ 情侣：摄影、夜景、安静。
    elif profile == "couple":
        # ↓ 标签命中加分。
        bonus += 0.7 if ({"photo", "night", "quiet"} & set(attraction.get("tags", []))) else 0.0
    # ↓ 独行：文化、博物馆、茶馆。
    else:
        # ↓ 独行偏好。
        bonus += 0.6 if attraction.get("category") in {"museum", "tea", "historic", "nature"} else 0.0
    # ↓ 返回。
    return bonus


def _mobility_ok(attraction: dict, mobility: str) -> bool:
    """行动能力硬约束：不满足时直接排除，避免生成不可执行的行程。"""
    # ↓ 轮椅：必须有明确无障碍通道。
    if mobility == "wheelchair":
        return bool(attraction.get("wheelchair"))
    # ↓ 老人：排除高强度且标注非老人友好的景点。
    if mobility == "elderly":
        return attraction.get("intensity") != "high" and (
                bool(attraction.get("elderly")) or attraction.get("intensity") == "low")
    # ↓ 婴儿车：排除高强度，且需要儿童友好。
    if mobility == "stroller":
        return attraction.get("intensity") != "high" and bool(attraction.get("children"))
    # ↓ 标准：全部可行。
    return True


def _candidate_score(attraction: dict, constraints: dict) -> float:
    """综合打分：兴趣匹配为主，人气、人群偏好、可达性、拥挤基准为辅。"""
    # ↓ 兴趣命中数。
    hits = _interest_hits(attraction, constraints["interests"])
    # ↓ 基础分。
    score = hits * 2.2
    # ↓ 没有选兴趣时给一个中性分，避免全为 0。
    if not constraints["interests"]:
        score += 0.9
    # ↓ 人气分。
    score += float(attraction.get("popularity", 0.5)) * 1.5
    # ↓ 人群偏好。
    score += _profile_bonus(attraction, constraints["profile"])
    # ↓ 行动能力加分：轮椅/老人友好。
    if constraints["mobility"] in {"wheelchair", "elderly"} and attraction.get("wheelchair"):
        score += 0.5
    # ↓ 拥挤基准惩罚：越挤越靠后。
    score -= float(attraction.get("crowd_base", 0.5)) * 0.6
    # ↓ 预算惩罚：门票占预算比例过高时降权。
    if constraints["budget"]:
        # ↓ 人均门票。
        per_person = float(attraction.get("price", 0)) * PROFILE_PARTY[constraints["profile"]]
        # ↓ 超过预算 25% 的景点显著降权。
        if per_person > constraints["budget"] * 0.25:
            score -= 1.4
    # ↓ 返回。
    return round(score, 4)


def _select_attractions(constraints: dict) -> tuple[list[dict], list[dict]]:
    """按约束筛选并选择景点，返回 (入选列表, 备选列表)。"""
    # ↓ 每天容量（分钟），留 18% 余量给临时停留与排队。
    day_capacity = constraints["hours_per_day"] * 60.0 * 0.82
    # ↓ 允许的最大单程半径：短途游限制在市区，三天以上放开到千岛湖。
    radius_km = 45.0 if constraints["days"] <= 2 else 160.0
    # ↓ 候选池。
    pool = []
    # ↓ 遍历全部景点。
    for attraction in ATTRACTIONS:
        # ↓ 行动能力硬过滤。
        if not _mobility_ok(attraction, constraints["mobility"]):
            continue
        # ↓ 距离枢纽太远则排除（例如一日游去千岛湖不现实）。
        if _distance_km(HUB["id"], attraction["id"]) > radius_km:
            continue
        # ↓ 营业时长必须至少覆盖计划停留时长的 80%。
        open_min = float(attraction.get("open", 8)) * 60.0
        # ↓ 闭馆分钟。
        close_min = float(attraction.get("close", 18)) * 60.0
        # ↓ 覆盖检查。
        if close_min - open_min < attraction.get("duration_min", 60) * 0.8:
            continue
        # ↓ 记录打分。
        pool.append({"attraction": attraction, "score": _candidate_score(attraction, constraints)})
    # ↓ 按分数降序。
    pool.sort(key=lambda item: item["score"], reverse=True)
    # ↓ 目标景点数：节奏目标 × 天数，再受天数上限限制。
    target = int(round(constraints["days"] * PACE_TARGET[constraints["pace"]]))
    # ↓ 至少 3 个（一日游只放 2 个景点会显得空洞），至多每天 6 个。
    target = max(3, min(target, constraints["days"] * 6, len(pool)))
    # ↓ 入选列表。
    chosen: list[dict] = []
    # ↓ 已选数量计数（保留结构，便于解释为何按分数贪心）。
    category_count: dict[str, int] = {}
    # ↓ 贪心选择：始终取当前分数最高的景点。
    while len(chosen) < target and pool:
        # ↓ 最佳下标。
        best_index = 0
        # ↓ 最佳分数。
        best_value = -1e9
        # ↓ 遍历剩余候选。
        for idx, item in enumerate(pool):
            # ↓ 当前分数（西湖十景属于同一类型，不再做类型惩罚，保证环湖线路连贯）。
            value = item["score"]
            # ↓ 更新最佳。
            if value > best_value:
                best_value = value
                best_index = idx
        # ↓ 取出。
        picked = pool.pop(best_index)["attraction"]
        # ↓ 加入。
        chosen.append(picked)
        # ↓ 类型计数加一（仅用于统计）。
        category_count[picked["category"]] = category_count.get(picked["category"], 0) + 1
    # ↓ 预算约束：若门票总额超过预算 80%，从低分开始移除最贵的景点。
    if constraints["budget"]:
        # ↓ 门票上限（留 20% 给餐饮与交通）。
        ticket_cap = constraints["budget"] * 0.80
        # ↓ 反复检查。
        while chosen and sum(a["price"] for a in chosen) * PROFILE_PARTY[constraints["profile"]] > ticket_cap:
            # ↓ 找到“分数最低”的景点（用打分函数重新计算）。
            worst = min(chosen, key=lambda a: _candidate_score(a, constraints))
            # ↓ 移除。
            chosen.remove(worst)
    # ↓ 总时长约束：超过总容量时移除低分景点。
    total_capacity = day_capacity * constraints["days"] * 0.98
    # ↓ 估算总需求：停留时长 + 平均 15 分钟接驳（西湖环湖景点之间通常更短）。
    while len(chosen) > 2 and sum(a["duration_min"] + 15 for a in chosen) > total_capacity:
        # ↓ 移除最低分。
        worst = min(chosen, key=lambda a: _candidate_score(a, constraints))
        # ↓ 移除。
        chosen.remove(worst)
    # ↓ 备选：池中剩余的前 4 个。
    alternatives = [item["attraction"] for item in pool[:4]]
    # ↓ 返回。
    return chosen, alternatives


# ------------------------------ 路线优化（2-opt + A*） ------------------------------

def _route_matrix(node_ids: list[str], mobility: str) -> list[list[float]]:
    """构造出行时间矩阵（分钟），供最近邻与 2-opt 使用。"""
    # ↓ 逐行构造。
    return [[_travel_minutes(a, b, mobility) for b in node_ids] for a in node_ids]


def _cycle_length(order: list[int], dist: list[list[float]]) -> float:
    """计算回路总时长（含回到起点）。"""
    # ↓ 相邻累加 + 首尾闭合。
    return sum(dist[order[i]][order[(i + 1) % len(order)]] for i in range(len(order)))


def _optimize_order(selected: list[dict], mobility: str, seed: int) -> dict:
    """用最近邻 + 2-opt 优化景点顺序，返回顺序、改进幅度与距离矩阵。"""
    # ↓ 节点顺序：枢纽在 0 号位。
    node_ids = [HUB["id"]] + [a["id"] for a in selected]
    # ↓ 时间矩阵。
    dist = _route_matrix(node_ids, mobility)
    # ↓ 初始顺序：按“兴趣打分”排出的顺序（与地理无关，因此 2-opt 有明显改进空间）。
    initial = list(range(len(node_ids)))
    # ↓ 初始回路长度。
    initial_len = _cycle_length(initial, dist)
    # ↓ 2-opt 改进；最多 20 轮，景点规模下毫秒级完成。
    improved = search.two_opt(initial, dist, max_pass=20)
    # ↓ 改进后的顺序。
    order = list(improved["order"])
    # ↓ 把枢纽旋转到首位，保证每天从枢纽出发。
    hub_pos = order.index(0)
    # ↓ 旋转。
    order = order[hub_pos:] + order[:hub_pos]
    # ↓ 改进后长度。
    final_len = float(improved["length"])
    # ↓ 改进百分比。
    gain = 0.0 if initial_len <= 0 else round((initial_len - final_len) / initial_len * 100.0, 2)
    # ↓ 景点顺序（去掉枢纽）。
    ordered_ids = [node_ids[i] for i in order if i != 0]
    # ↓ 返回。
    return {
        "order": ordered_ids,
        "node_ids": node_ids,
        "dist": dist,
        "initial_km": round(initial_len, 2),
        "optimized_km": round(final_len, 2),
        "gain_pct": gain,
        "seed": seed,
    }


def _build_astar_graph(mobility: str) -> tuple[dict, dict]:
    """构造景点完全图并返回坐标表；边权为通行分钟数。"""
    # ↓ 节点 id。
    node_ids = GEO.get("ids", [])
    # ↓ 邻接表。
    graph: dict = {}
    # ↓ 坐标表。
    coords: dict = {}
    # ↓ 逐节点。
    for i, node_id in enumerate(node_ids):
        # ↓ 保存坐标（纬度、经度）。
        lat, lng = GEO["coords"][i]
        # ↓ 记录。
        coords[node_id] = (lat, lng)
        # ↓ 邻接边。
        edges = []
        # ↓ 与其它节点相连。
        for j, other in enumerate(node_ids):
            # ↓ 跳过自身。
            if i == j:
                continue
            # ↓ 距离。
            km = float(GEO["km"][i][j])
            # ↓ 换算分钟。
            edges.append((other, round(km / MOBILITY_SPEED.get(mobility, 20.0) * 60.0 * 1.12 + 4.0, 1)))
        # ↓ 挂到图中。
        graph[node_id] = edges
    # ↓ 返回。
    return graph, coords


def _astar_legs(sequence: list[str], graph: dict, coords: dict, mobility: str) -> dict:
    """对序列中每一段运行 A*，累计扩展节点数并返回分段路径。"""
    # ↓ 总扩展数。
    expansions = 0
    # ↓ 分段结果。
    legs = []
    # ↓ 速度。
    speed = MOBILITY_SPEED.get(mobility, 20.0)

    def make_heuristic(goal_id: str):
        """生成可采纳启发函数：直线距离换算的分钟数，必然不大于实际通行时间。"""
        # ↓ 目标坐标。
        glat, glng = coords[goal_id]

        # ↓ 内部函数。
        def heuristic(node_id: str) -> float:
            # ↓ 当前坐标。
            lat, lng = coords[node_id]
            # ↓ 直线距离。
            km = _haversine_km(lat, lng, glat, glng)
            # ↓ 换算分钟（不含绕行与固定开销，因此可采纳）。
            return km / speed * 60.0

        # ↓ 返回。
        return heuristic

    # ↓ 逐段。
    for index in range(len(sequence) - 1):
        # ↓ 起点与终点。
        start_id, goal_id = sequence[index], sequence[index + 1]
        # ↓ 运行 A*。
        result = search.astar(graph, start_id, goal_id, make_heuristic(goal_id))
        # ↓ 累计扩展。
        expansions += int(result.get("visited", 0))
        # ↓ 记录。
        legs.append({
            "from": start_id,
            "to": goal_id,
            "path": result.get("path", []),
            "minutes": round(float(result.get("cost", 0.0)), 1),
            "km": round(_distance_km(start_id, goal_id), 2),
            "expanded": int(result.get("visited", 0)),
        })
    # ↓ 返回。
    return {"legs": legs, "expansions": expansions}


# ------------------------------ 行程编排 ------------------------------

def _chunk_minutes(chunk: list[str], mobility: str) -> float:
    """估算一天的实际占用：枢纽出发 + 各景点停留与接驳 + 返回枢纽。"""
    # ↓ 空组。
    if not chunk:
        return 0.0
    # ↓ 从枢纽到第一个景点。
    total = _travel_minutes(HUB["id"], chunk[0], mobility) + ATTRACTIONS_BY_ID[chunk[0]]["duration_min"]
    # ↓ 相邻景点。
    for index in range(1, len(chunk)):
        total += _travel_minutes(chunk[index - 1], chunk[index], mobility) + ATTRACTIONS_BY_ID[chunk[index]][
            "duration_min"]
    # ↓ 回到枢纽。
    total += _travel_minutes(chunk[-1], HUB["id"], mobility)
    # ↓ 返回。
    return total


def _split_days(order_ids: list[str], constraints: dict) -> list[list[str]]:
    """把优化后的景点序列按“数量均衡 + 容量约束”切分为每天一组。"""
    # ↓ 景点总数。
    total = len(order_ids)
    # ↓ 天数（不超过景点数）。
    days = max(1, min(constraints["days"], total))
    # ↓ 每天容量（分钟）。
    capacity = constraints["hours_per_day"] * 60.0 * 0.92
    # ↓ 基础数量与余数：例如 8 个景点 2 天 → 4+4；7 个 → 4+3。
    base = total // days
    # ↓ 余数。
    extra = total % days
    # ↓ 每组目标数量。
    sizes = [base + (1 if i < extra else 0) for i in range(days)]
    # ↓ 按目标数量切分（保持优化后的相对顺序）。
    chunks: list[list[str]] = []
    # ↓ 游标。
    cursor = 0
    # ↓ 逐天切分。
    for size in sizes:
        chunks.append(order_ids[cursor:cursor + size])
        cursor += size
    # ↓ 容量修复：若某天超时，把最后一个景点移给相邻较空的一天。
    for _ in range(40):
        # ↓ 各天用时。
        times = [_chunk_minutes(chunk, constraints["mobility"]) for chunk in chunks]
        # ↓ 找最超时的一天。
        worst = max(range(len(chunks)), key=lambda i: times[i])
        # ↓ 未超时则结束。
        if times[worst] <= capacity:
            break
        # ↓ 只剩一个景点无法再移。
        if len(chunks[worst]) <= 1:
            break
        # ↓ 优先移给后一天，末尾则移给前一天。
        target = worst + 1 if worst + 1 < len(chunks) else worst - 1
        # ↓ 防御非法下标。
        if target < 0 or target >= len(chunks) or target == worst:
            break
        # ↓ 取出最后一个景点。
        moved = chunks[worst].pop()
        # ↓ 后一天插到开头，前一天追加到末尾，保持地理顺序。
        if target > worst:
            chunks[target].insert(0, moved)
        else:
            chunks[target].append(moved)
    # ↓ 去掉可能出现的空组。
    chunks = [chunk for chunk in chunks if chunk]
    # ↓ 返回。
    return chunks


def _schedule_day(day_number: int, stop_ids: list[str], constraints: dict,
                  day_date: date, weather_key: str) -> dict:
    """为一个自然日编排时间轴：A* 分段 + 拥挤度避峰 + 成本与距离汇总。"""
    # ↓ 当天开始分钟。
    start_min = constraints["start_minute"]
    # ↓ 当天最晚结束分钟（允许 30 分钟弹性）。
    hard_end = start_min + constraints["hours_per_day"] * 60.0 + 30.0
    # ↓ 周末与节假日特征。
    weekend = 1 if day_date.weekday() >= 5 else 0
    # ↓ 节假日特征。
    holiday = 1 if _is_holiday(day_date) else 0
    # ↓ 把傍晚才开放的景点（夜市等）排到当天最后，避免上午空等。
    stop_ids = [i for i in stop_ids if float(ATTRACTIONS_BY_ID[i].get("open", 8)) < 15] + \
               [i for i in stop_ids if float(ATTRACTIONS_BY_ID[i].get("open", 8)) >= 15]
    # ↓ 当前时间（从枢纽出发）。
    current = start_min
    # ↓ 上一个节点 id。
    prev = HUB["id"]
    # ↓ 已编排的景点。
    timeline = []
    # ↓ 因时间不足被跳过的景点。
    skipped = []
    # ↓ 当天距离。
    distance_km = 0.0
    # ↓ 当天通行分钟。
    travel_min = 0.0
    # ↓ 当天游览分钟。
    visit_min = 0
    # ↓ 地图折线（经度、纬度）。
    polyline = [[HUB["lng"], HUB["lat"]]]
    # ↓ 分段详情。
    legs = []
    # ↓ 逐景点。
    for attraction_id in stop_ids:
        # ↓ 景点数据。
        attraction = ATTRACTIONS_BY_ID[attraction_id]
        # ↓ 从上一处到这里的通行时间。
        leg_min = _travel_minutes(prev, attraction_id, constraints["mobility"])
        # ↓ 通行距离。
        leg_km = _distance_km(prev, attraction_id)
        # ↓ 到达时间。
        arrival = current + leg_min
        # ↓ 开放分钟。
        open_min = float(attraction.get("open", 8)) * 60.0
        # ↓ 闭馆分钟。
        close_min = float(attraction.get("close", 18)) * 60.0
        # ↓ 最早可开始。
        earliest = max(arrival, open_min)
        # ↓ 如果离开放还有超过四小时，直接跳过，避免把一整天耗在等待上。
        if earliest - arrival > 240:
            skipped.append({"id": attraction_id, "reason": "opens_late"})
            continue
        # ↓ 最晚可开始：既要闭馆前结束，也要当天结束前结束。
        latest = min(close_min - attraction["duration_min"], hard_end - attraction["duration_min"])
        # ↓ 无法安排则记录跳过原因。
        if latest < earliest:
            skipped.append({"id": attraction_id, "reason": "time_window"})
            continue
        # ↓ 最佳候选。
        best = None
        # ↓ 允许的最大推迟量：120 分钟，既避开高峰又不会出现半天空等。
        shift_cap = earliest + 120.0
        # ↓ 最晚可开始时间同时受闭馆、当天结束与推迟上限约束。
        latest_capped = min(latest, shift_cap)
        # ↓ 从最早到最晚，以 30 分钟为步长寻找最舒适的时段。
        candidate = earliest
        # ↓ 循环。
        while candidate <= latest_capped + 1e-6:
            # ↓ 时段拥挤度。
            crowd = _slot_crowd(attraction, candidate, attraction["duration_min"], weekend, holiday)
            # ↓ 等待成本：每等待 1 分钟折算 0.0012，避免无意义地推迟行程。
            wait_penalty = max(0.0, candidate - arrival) * 0.0012
            # ↓ 综合目标：拥挤度 + 等待惩罚。
            objective = crowd + wait_penalty
            # ↓ 更新最优。
            if best is None or objective < best["objective"] - 1e-9:
                best = {"start": candidate, "crowd": crowd, "objective": objective}
            # ↓ 前进 30 分钟。
            candidate += 30
        # ↓ 理论上 best 一定存在。
        if best is None:
            skipped.append({"id": attraction_id, "reason": "no_slot"})
            continue
        # ↓ 开始与结束分钟。
        start_at = best["start"]
        # ↓ 结束。
        end_at = start_at + attraction["duration_min"]
        # ↓ 实际拥挤度。
        crowd = best["crowd"]
        # ↓ 最早到达时的拥挤度，用于说明是否真的避开了高峰。
        baseline = _slot_crowd(attraction, max(arrival, open_min), attraction["duration_min"], weekend, holiday)
        # ↓ 是否通过推迟时段降低了拥挤。
        shifted = bool(start_at - max(arrival, open_min) >= 30 and crowd < baseline - 0.03)
        # ↓ 追加时间轴。
        timeline.append({
            "id": attraction_id,
            "name_en": attraction["name_en"],
            "name_zh": attraction["name_zh"],
            "category": attraction["category"],
            "arrive": _fmt_time(arrival),
            "start": _fmt_time(start_at),
            "end": _fmt_time(end_at),
            "duration_min": attraction["duration_min"],
            "price": attraction["price"],
            "crowd": crowd,
            "crowd_level": _crowd_level(crowd),
            "baseline_crowd": baseline,
            "peak_avoided": shifted,
            "shift_minutes": int(max(0, start_at - max(arrival, open_min))),
            "gap_minutes": int(max(0, start_at - arrival)),
            "travel_min": leg_min,
            "travel_km": leg_km,
            "tags": attraction.get("tags", []),
            "indoor": bool(attraction.get("indoor")),
            "intensity": attraction.get("intensity", "low"),
            "best_time": attraction.get("best_time", ""),
            "tips_en": attraction.get("tips_en", ""),
            "tips_zh": attraction.get("tips_zh", ""),
            "crowd_curve": _crowd_curve(attraction, weekend, holiday),
            "position": [attraction["lng"], attraction["lat"]],
        })
        # ↓ 累加距离。
        distance_km += leg_km
        # ↓ 累加通行时间。
        travel_min += leg_min
        # ↓ 累加游览时间。
        visit_min += attraction["duration_min"]
        # ↓ 记录分段。
        legs.append({"from": prev, "to": attraction_id, "km": round(leg_km, 2), "minutes": leg_min})
        # ↓ 折线加点。
        polyline.append([attraction["lng"], attraction["lat"]])
        # ↓ 推进时间。
        current = end_at
        # ↓ 更新上一节点。
        prev = attraction_id
    # ↓ 最后回到枢纽。
    if timeline:
        # ↓ 返程时间。
        back_min = _travel_minutes(prev, HUB["id"], constraints["mobility"])
        # ↓ 返程距离。
        back_km = _distance_km(prev, HUB["id"])
        # ↓ 累加。
        distance_km += back_km
        # ↓ 累加。
        travel_min += back_min
        # ↓ 折线回到枢纽。
        polyline.append([HUB["lng"], HUB["lat"]])
        # ↓ 记录返程分段。
        legs.append({"from": prev, "to": HUB["id"], "km": round(back_km, 2), "minutes": back_min})
        # ↓ 当天结束时间。
        end_min = current + back_min
    else:
        # ↓ 没有景点则当天不产生行程。
        end_min = start_min
    # ↓ 返回当天结构。
    return {
        "day": day_number,
        "date": day_date.isoformat(),
        "weekend": bool(weekend),
        "holiday": bool(holiday),
        "start": _fmt_time(start_min),
        "end": _fmt_time(end_min),
        "stops": timeline,
        "skipped": skipped,
        "distance_km": round(distance_km, 2),
        "travel_min": round(travel_min, 1),
        "visit_min": visit_min,
        "free_min": max(0, int(round(constraints["hours_per_day"] * 60.0 - (end_min - start_min)))),
        "polyline": polyline,
        "legs": legs,
    }


# ------------------------------ 贴士、证据与叙述 ------------------------------

def _paired_tips(bucket: dict) -> list[dict]:
    """把 {en:[...], zh:[...]} 成对转换为 [{en,zh}]，数量以较少者为准。"""
    # ↓ 英文与中文列表。
    en_list = list(bucket.get("en", []) or [])
    # ↓ 中文列表。
    zh_list = list(bucket.get("zh", []) or [])
    # ↓ 逐对。
    return [{"en": en_list[i], "zh": zh_list[i]} for i in range(min(len(en_list), len(zh_list)))]


def _gather_tips(constraints: dict, selected: list[dict], skipped: list[dict]) -> list[dict]:
    """汇总人群、行动能力、类型与景点贴士，去重后返回最多 9 条。"""
    # ↓ 结果。
    tips: list[dict] = []
    # ↓ 人群贴士。
    tips.extend(_paired_tips(TIPS_LIB.get("profiles", {}).get(constraints["profile"], {})))
    # ↓ 行动能力贴士。
    tips.extend(_paired_tips(TIPS_LIB.get("mobility", {}).get(constraints["mobility"], {})))
    # ↓ 类型贴士（只看入选景点的类型，最多 3 种）。
    seen_categories = []
    # ↓ 遍历入选景点。
    for attraction in selected:
        # ↓ 类型。
        category = attraction["category"]
        # ↓ 已处理则跳过。
        if category in seen_categories:
            continue
        # ↓ 记录。
        seen_categories.append(category)
        # ↓ 最多 3 种。
        if len(seen_categories) <= 3:
            tips.extend(_paired_tips(TIPS_LIB.get("categories", {}).get(category, {})))
    # ↓ 前三个景点的专属贴士。
    for attraction in selected[:3]:
        # ↓ 中英文都存在才加入。
        if attraction.get("tips_en") and attraction.get("tips_zh"):
            tips.append({"en": attraction["tips_en"], "zh": attraction["tips_zh"]})
    # ↓ 通用贴士。
    tips.extend(_paired_tips(TIPS_LIB.get("general", {})))
    # ↓ 如果有景点因时间被跳过，补一条提醒。
    if skipped:
        tips.append({
            "en": "Some stops were dropped because the day ran out of time; choose a faster pace or add a day.",
            "zh": "有景点因当天时间不足被舍弃；可以放慢节奏或增加一天。",
        })
    # ↓ 去重。
    unique = []
    # ↓ 已见英文文本。
    seen = set()
    # ↓ 遍历。
    for tip in tips:
        # ↓ 以英文文本去重。
        key = tip["en"].strip()
        # ↓ 新条目才加入。
        if key and key not in seen:
            seen.add(key)
            unique.append(tip)
    # ↓ 返回最多 9 条。
    return unique[:9]


def _retrieve_evidence(constraints: dict, selected: list[dict]) -> list[dict]:
    """用离线 TF-IDF + BM25 检索语料，返回规划依据。"""
    # ↓ 查询词：人群 + 兴趣 + 前三个景点名称。
    query = PROFILE_LABELS.get(constraints["profile"], {}).get("zh", "") + " " + \
            " ".join(constraints["interests"]) + " 避峰 路线 " + \
            " ".join(a["name_zh"] for a in selected[:3])
    # ↓ 检索前三条。
    hits = BRAIN.retrieve(query, k=3)
    # ↓ 整理为轻量结构。
    return [{"text": hit["text"][:420], "score": hit["score"]} for hit in hits]


def _make_summary(constraints: dict, days: list[dict], cost: dict, stats: dict) -> dict:
    """用模板生成中英文行程摘要（不依赖大模型，保证离线与可解释）。"""
    # ↓ 景点总数。
    stops = stats["stops"]
    # ↓ 天数。
    day_count = constraints["days"]
    # ↓ 距离。
    km = stats["distance_km"]
    # ↓ 总花费。
    total = cost["total"]
    # ↓ 质量分。
    score = stats["score"]
    # ↓ 英文摘要。
    en = (f"A {day_count}-day plan for {PROFILE_LABELS[constraints['profile']]['en'].lower()} travellers, "
          f"with {stops} stops, {km} km of local travel and an estimated cost of CNY {total:.0f}. "
          f"The A* + 2-opt route cut travel distance by {stats['route_gain_pct']}% and the crowd model "
          f"keeps the average crowd index at {stats['avg_crowd']:.2f}. Overall plan quality: {score}/100.")
    # ↓ 中文摘要。
    zh = (f"为{PROFILE_LABELS[constraints['profile']]['zh']}游客规划的 {day_count} 天行程，"
          f"共 {stops} 个景点，市内移动 {km} 公里，预计花费约 {total:.0f} 元。"
          f"A* + 2-opt 使路程缩短 {stats['route_gain_pct']}%，拥挤模型把平均拥挤指数控制在 "
          f"{stats['avg_crowd']:.2f}。综合质量分 {score}/100。")
    # ↓ 返回双语。
    return {"en": en, "zh": zh}


# ------------------------------ 规划主流程 ------------------------------

def _normalize_constraints(body: dict) -> dict:
    """读取并校验请求参数，返回内部使用的约束字典；非法值回退默认。"""
    # ↓ 人群画像。
    profile = str(body.get("profile", "with_elderly"))
    # ↓ 非法回退。
    if profile not in PROFILE_LABELS:
        profile = "with_elderly"
    # ↓ 天数，夹在 1~7。
    days = max(1, min(7, int(body.get("days", 1) or 1)))
    # ↓ 每日时长，夹在 4~14 小时。
    hours_per_day = max(4.0, min(14.0, float(body.get("hours_per_day", 8) or 8)))
    # ↓ 预算：0 表示不限制。
    try:
        budget = float(body.get("budget", 0) or 0)
    except (TypeError, ValueError):
        budget = 0.0
    # ↓ 负数按 0 处理。
    budget = max(0.0, budget)
    # ↓ 行动能力。
    mobility = str(body.get("mobility", "standard"))
    # ↓ 非法回退。
    if mobility not in MOBILITY_LABELS:
        mobility = "standard"
    # ↓ 节奏。
    pace = str(body.get("pace", "balanced"))
    # ↓ 非法回退。
    if pace not in PACE_LABELS:
        pace = "balanced"
    # ↓ 兴趣：去重并过滤未知键。
    raw_interests = body.get("interests", []) or []
    # ↓ 规范化。
    interests = []
    # ↓ 遍历。
    for item in raw_interests:
        # ↓ 转字符串。
        key = str(item)
        # ↓ 合法且未重复才加入。
        if key in INTEREST_KEYS and key not in interests:
            interests.append(key)
    # ↓ 出发日期：默认明天，非法回退。
    start_date_text = str(body.get("start_date", "") or "").strip()
    # ↓ 解析。
    try:
        start_date = datetime.strptime(start_date_text, "%Y-%m-%d").date() if start_date_text else (
                date.today() + timedelta(days=1))
    except ValueError:
        start_date = date.today() + timedelta(days=1)
    # ↓ 出发时间：默认 08:30。
    start_minute = _parse_time(str(body.get("start_time", "08:30")), 8.5 * 60.0)
    # ↓ 天气：默认晴。
    weather_key = str(body.get("weather", "clear"))
    # ↓ 非法回退。
    if weather_key not in WEATHER_LEVELS:
        weather_key = "clear"
    # ↓ 返回。
    return {
        "profile": profile,
        "days": days,
        "hours_per_day": hours_per_day,
        "budget": budget,
        "mobility": mobility,
        "pace": pace,
        "interests": interests,
        "start_date": start_date,
        "start_minute": start_minute,
        "weather": weather_key,
    }


def build_plan(body: dict) -> dict:
    """核心规划函数：纯计算，不写数据库，供 /plan 与种子数据共用。"""
    # ↓ 规范化约束。
    constraints = _normalize_constraints(body)
    # ↓ 选择景点与备选。
    selected, alternatives = _select_attractions(constraints)
    # ↓ 防御：没有可用景点。
    if not selected:
        return {
            "ok": False,
            "error": "no_attraction",
            "message": "No attraction matches the current mobility and distance constraints.",
            "constraints": _public_constraints(constraints),
        }
    # ↓ 路线优化（最近邻 + 2-opt）。
    route = _optimize_order(selected, constraints["mobility"], int(body.get("seed", 42) or 42))
    # ↓ 按优化后的顺序取景点对象。
    ordered = [ATTRACTIONS_BY_ID[i] for i in route["order"]]
    # ↓ 切分到每天。
    chunks = _split_days(route["order"], constraints)
    # ↓ 构造 A* 图与坐标（所有天共用）。
    graph, coords = _build_astar_graph(constraints["mobility"])
    # ↓ 逐天编排。
    days = []
    # ↓ A* 总扩展数与总段数。
    total_expansions = 0
    total_legs = 0
    # ↓ 遍历每天。
    for index, chunk in enumerate(chunks):
        # ↓ 当天日期。
        day_date = constraints["start_date"] + timedelta(days=index)
        # ↓ 编排。
        day_plan = _schedule_day(index + 1, chunk, constraints, day_date, constraints["weather"])
        # ↓ 对当天实际访问的景点顺序运行 A*：枢纽 → 各景点 → 枢纽。
        visited_ids = [stop["id"] for stop in day_plan["stops"]]
        # ↓ 只在有景点时运行。
        if visited_ids:
            # ↓ 运行 A* 并累计。
            astar = _astar_legs([HUB["id"]] + visited_ids + [HUB["id"]], graph, coords, constraints["mobility"])
            # ↓ 扩展数。
            total_expansions += astar["expansions"]
            # ↓ 段数。
            total_legs += len(astar["legs"])
            # ↓ 把 A* 的分钟数写回当天分段，便于前端展示。
            for leg, astar_leg in zip(day_plan["legs"], astar["legs"]):
                # ↓ 覆盖为 A* 计算值（与直线距离换算一致）。
                leg["astar_minutes"] = astar_leg["minutes"]
                leg["astar_expanded"] = astar_leg["expanded"]
        # ↓ 加入。
        days.append(day_plan)
    # ↓ 过滤掉没有景点的空白天（保留至少一天）。
    days = [d for d in days if d["stops"]] or days[:1]
    # ↓ 重新编号，保证连续。
    for index, day_plan in enumerate(days):
        day_plan["day"] = index + 1
    # ↓ 汇总距离与时长。
    total_km = round(sum(d["distance_km"] for d in days), 2)
    # ↓ 通行分钟。
    total_travel = round(sum(d["travel_min"] for d in days), 1)
    # ↓ 游览分钟。
    total_visit = int(sum(d["visit_min"] for d in days))
    # ↓ 所有时间轴。
    all_stops = [stop for d in days for stop in d["stops"]]
    # ↓ 被跳过的景点。
    all_skipped = [item for d in days for item in d["skipped"]]
    # ↓ 平均拥挤度。
    avg_crowd = round(sum(s["crowd"] for s in all_stops) / max(1, len(all_stops)), 3)
    # ↓ 人群人数。
    party = PROFILE_PARTY[constraints["profile"]]
    # ↓ 门票。
    tickets = float(sum(s["price"] for s in all_stops) * party)
    # ↓ 餐饮：每人每天预算，若总预算紧张则下调。
    meal_per_person = PACE_MEAL[constraints["pace"]]
    # ↓ 预算紧张时压低餐饮。
    if constraints["budget"]:
        meal_per_person = max(35.0, min(meal_per_person, constraints["budget"] * 0.35 / max(1, party * len(days))))
    # ↓ 餐饮总额。
    meals = round(meal_per_person * party * len(days), 1)
    # ↓ 交通：每段起步 8 元 + 每公里 2.4 元（A* 分段数已包含每天的返程）。
    transport = round(total_km * 2.4 + 8.0 * max(1, total_legs), 1)
    # ↓ 总花费。
    total_cost = round(tickets + meals + transport, 1)
    # ↓ 预算状态。
    if not constraints["budget"]:
        budget_status = "unlimited"
    elif total_cost <= constraints["budget"]:
        budget_status = "within"
    else:
        budget_status = "over"
    # ↓ 人均花费。
    per_person = round(total_cost / max(1, party), 1)
    # ↓ 兴趣满足度：入选景点的平均命中比例。
    interest_fit = 0.0
    # ↓ 有选兴趣时计算。
    if constraints["interests"]:
        interest_fit = sum(_interest_hits(a, constraints["interests"]) for a in ordered) / max(1, len(ordered))
        # ↓ 归一化到 0~1（命中上限取兴趣数量）。
        interest_fit = min(1.0, interest_fit / max(1, len(constraints["interests"])))
    else:
        # ↓ 没选兴趣给 0.7 的中性值。
        interest_fit = 0.7
    # ↓ 紧凑度：每天平均移动公里越少越高。
    compactness = max(0.0, 1.0 - total_km / max(1.0, len(days) * 22.0))
    # ↓ 拥挤舒适度。
    comfort = max(0.0, 1.0 - avg_crowd)
    # ↓ 行动能力达标率：入选景点全部满足硬约束，因而已过滤；额外奖励无障碍。
    access = 1.0 if all(_mobility_ok(a, constraints["mobility"]) for a in ordered) else 0.6
    # ↓ 综合质量分。
    score = int(round(100.0 * (0.4 * interest_fit + 0.3 * comfort + 0.2 * compactness + 0.1 * access)))
    # ↓ 统计。
    stats = {
        "stops": len(all_stops),
        "days": len(days),
        "visit_minutes": total_visit,
        "travel_minutes": total_travel,
        "distance_km": total_km,
        "avg_crowd": avg_crowd,
        "score": max(0, min(100, score)),
        "interest_fit": round(interest_fit, 3),
        "route_gain_pct": route["gain_pct"],
        "initial_route_minutes": route["initial_km"],
        "optimized_route_minutes": route["optimized_km"],
        "skipped": len(all_skipped),
    }
    # ↓ 成本明细。
    cost = {
        "tickets": round(tickets, 1),
        "meals": meals,
        "transport": transport,
        "total": total_cost,
        "per_person": per_person,
        "party": party,
        "budget": constraints["budget"],
        "remaining": round(constraints["budget"] - total_cost, 1) if constraints["budget"] else None,
        "status": budget_status,
    }
    # ↓ 地图数据：枢纽 + 每天的点与折线。
    map_payload = {
        "hub": {"id": HUB["id"], "name_en": HUB["name_en"], "name_zh": HUB["name_zh"],
                "lat": HUB["lat"], "lng": HUB["lng"]},
        "points": [{"id": s["id"], "name_en": s["name_en"], "name_zh": s["name_zh"],
                    "lat": ATTRACTIONS_BY_ID[s["id"]]["lat"], "lng": ATTRACTIONS_BY_ID[s["id"]]["lng"],
                    "day": d["day"], "order": pos + 1, "crowd": s["crowd"]}
                   for d in days for pos, s in enumerate(d["stops"])],
        "lines": [{"day": d["day"], "points": d["polyline"]} for d in days],
    }
    # ↓ 标题：人群 + 首个景点 + 天数。
    top_name = ordered[0]
    # ↓ 英文标题。
    title_en = f"{PROFILE_LABELS[constraints['profile']]['en']} · {top_name['name_en']} · {len(days)} day(s)"
    # ↓ 中文标题。
    title_zh = f"{PROFILE_LABELS[constraints['profile']]['zh']} · {top_name['name_zh']} · {len(days)} 天"
    # ↓ 备选景点的简要信息。
    alternatives_payload = [{
        "id": a["id"], "name_en": a["name_en"], "name_zh": a["name_zh"],
        "category": a["category"], "price": a["price"], "popularity": a["popularity"],
        "crowd_base": a["crowd_base"], "tags": a.get("tags", []),
    } for a in alternatives]
    # ↓ 组装结果。
    plan = {
        "ok": True,
        "title": {"en": title_en, "zh": title_zh},
        "constraints": _public_constraints(constraints),
        "stats": stats,
        "cost": cost,
        "days": days,
        "map": map_payload,
        "algorithm": {
            "method": "nearest-neighbour + 2-opt + A*",
            "initial_route_minutes": route["initial_km"],
            "optimized_route_minutes": route["optimized_km"],
            "gain_pct": route["gain_pct"],
            "astar_legs": total_legs,
            "astar_expansions": total_expansions,
            "order": route["order"],
        },
        "tips": _gather_tips(constraints, ordered, all_skipped),
        "evidence": _retrieve_evidence(constraints, ordered),
        "alternatives": alternatives_payload,
        "model": {
            "name": CROWD_MODEL.get("name", "crowd-ridge-v1"),
            "r2_test": MODEL_METRICS.get("r2_test"),
            "rmse": MODEL_METRICS.get("rmse"),
            "features": len(FEATURES),
        },
        "summary": _make_summary(constraints, days, cost, stats),
        "created_at": db.now_iso(),
    }
    # ↓ 返回。
    return plan


def _public_constraints(constraints: dict) -> dict:
    """把内部约束转换为可 JSON 序列化的结构。"""
    # ↓ 返回。
    return {
        "profile": constraints["profile"],
        "days": constraints["days"],
        "hours_per_day": constraints["hours_per_day"],
        "budget": constraints["budget"],
        "mobility": constraints["mobility"],
        "pace": constraints["pace"],
        "interests": constraints["interests"],
        "start_date": constraints["start_date"].isoformat(),
        "start_time": _fmt_time(constraints["start_minute"]),
        "weather": constraints["weather"],
    }


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 行程表：一次规划对应一条记录，plan_json 保存完整结果。
         CREATE TABLE IF NOT EXISTS planner_itineraries
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,  -- 主键
             user_id
             INTEGER
             NOT
             NULL,           -- 所属用户
             title_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',             -- 英文标题
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',             -- 中文标题
             profile
             TEXT
             NOT
             NULL
             DEFAULT
             'with_elderly', -- 人群画像
             days
             INTEGER
             NOT
             NULL
             DEFAULT
             1,              -- 天数
             hours_per_day
             REAL
             NOT
             NULL
             DEFAULT
             8,              -- 每日可玩时长
             mobility
             TEXT
             NOT
             NULL
             DEFAULT
             'standard',     -- 行动能力
             pace
             TEXT
             NOT
             NULL
             DEFAULT
             'balanced',     -- 节奏
             budget
             REAL
             NOT
             NULL
             DEFAULT
             0,              -- 预算（0=不限）
             interests
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',           -- 兴趣 JSON 数组
             start_date
             TEXT
             NOT
             NULL
             DEFAULT
             '',             -- 出发日期
             total_cost
             REAL
             NOT
             NULL
             DEFAULT
             0,              -- 总花费
             total_km
             REAL
             NOT
             NULL
             DEFAULT
             0,              -- 总距离
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,              -- 质量分
             plan_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',           -- 完整行程 JSON
             created_at
             TEXT
             NOT
             NULL            -- 创建时间
         );
-- ↓ 个人历史按时间倒序查询。
         CREATE INDEX IF NOT EXISTS idx_planner_user ON planner_itineraries(user_id, created_at DESC);
-- ↓ 管理端按时间查询。
         CREATE INDEX IF NOT EXISTS idx_planner_created ON planner_itineraries(created_at DESC); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表。"""
    # ↓ 执行建表脚本（IF NOT EXISTS 保证幂等）。
    conn.executescript(SCHEMA)


# ↓ 种子阶段一次性构造的演示行程（避免每次启动重复计算）。
_SEED_DEMO = {
    "profile": "with_elderly",
    "days": 1,
    "hours_per_day": 8,
    "interests": ["scenery"],
    "budget": 900,
    "mobility": "elderly",
    "pace": "relaxed",
    "start_time": "08:30",
}


def seed(conn) -> None:
    """创建业务表，并在表为空时为 demo 用户写入一条示例行程。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 检查是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM planner_itineraries").fetchone()[0]
    # ↓ 有数据则直接返回，保证幂等。
    if count:
        return
    # ↓ 查找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户则只建表。
    if not demo:
        return
    # ↓ 生成演示行程；计算异常时不阻止启动。
    try:
        plan = build_plan(_SEED_DEMO)
    except Exception:
        # ↓ 失败直接返回。
        return
    # ↓ 规划失败也返回。
    if not plan.get("ok"):
        return
    # ↓ 插入。
    conn.execute(
        "INSERT INTO planner_itineraries(user_id, title_en, title_zh, profile, days, hours_per_day, mobility, pace, budget, interests, start_date, total_cost, total_km, score, plan_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            demo[0], plan["title"]["en"], plan["title"]["zh"], plan["constraints"]["profile"],
            plan["constraints"]["days"], plan["constraints"]["hours_per_day"], plan["constraints"]["mobility"],
            plan["constraints"]["pace"], plan["constraints"]["budget"],
            json.dumps(plan["constraints"]["interests"], ensure_ascii=False),
            plan["constraints"]["start_date"], plan["cost"]["total"],
            plan["stats"]["distance_km"], plan["stats"]["score"], json.dumps(plan, ensure_ascii=False), db.now_iso(),
        ),
    )
    # ↓ 提交。
    conn.commit()


def _owned_itinerary(itinerary_id: int) -> dict | None:
    """读取行程并校验归属：普通用户只能访问自己的，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM planner_itineraries WHERE id = ?", (itinerary_id,), one=True)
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


def _row_to_plan(row: dict) -> dict:
    """把数据库行还原为前端可用的完整行程对象。"""
    # ↓ 解析 JSON。
    try:
        plan = json.loads(row["plan_json"] or "{}")
    except Exception:
        plan = {}
    # ↓ 补充数据库字段，保证历史详情与即时结果结构一致。
    plan["id"] = row["id"]
    # ↓ 创建时间以数据库为准。
    plan["created_at"] = row["created_at"]
    # ↓ 标题兜底。
    plan.setdefault("title", {"en": row["title_en"], "zh": row["title_zh"]})
    # ↓ 返回。
    return plan


# ------------------------------ 路由 ------------------------------

@bp.get("/attractions")
@login_required
def list_attractions():
    """景点列表：支持关键词、类型、兴趣、无障碍与价格过滤。"""
    # ↓ 关键词。
    query_text = str(request.args.get("q", "")).strip().lower()
    # ↓ 类型过滤。
    category = str(request.args.get("category", "")).strip()
    # ↓ 兴趣过滤。
    interest = str(request.args.get("interest", "")).strip()
    # ↓ 无障碍过滤。
    accessible = request.args.get("accessible") == "1"
    # ↓ 价格上限（0 表示不限）。
    try:
        max_price = float(request.args.get("max_price", 0) or 0)
    except ValueError:
        max_price = 0.0
    # ↓ 结果。
    items = []
    # ↓ 遍历全部景点。
    for attraction in ATTRACTIONS:
        # ↓ 关键词匹配中英文名、标签、地区。
        haystack = (attraction["name_en"] + " " + attraction["name_zh"] + " " +
                    " ".join(attraction.get("tags", [])) + " " + attraction.get("district", "")).lower()
        # ↓ 不匹配则跳过。
        if query_text and query_text not in haystack:
            continue
        # ↓ 类型不匹配。
        if category and attraction["category"] != category:
            continue
        # ↓ 兴趣不匹配。
        if interest and _interest_hits(attraction, [interest]) == 0:
            continue
        # ↓ 无障碍不满足。
        if accessible and not attraction.get("wheelchair"):
            continue
        # ↓ 价格超限。
        if max_price and float(attraction.get("price", 0)) > max_price:
            continue
        # ↓ 构造轻量项（含两类拥挤曲线）。
        item = dict(attraction)
        # ↓ 工作日曲线。
        item["crowd_weekday"] = _crowd_curve(attraction, 0, 0)
        # ↓ 周末曲线。
        item["crowd_weekend"] = _crowd_curve(attraction, 1, 0)
        # ↓ 加入结果。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/attractions/<attraction_id>")
@login_required
def get_attraction(attraction_id: str):
    """景点详情：含工作日、周末、节假日三条拥挤曲线。"""
    # ↓ 查找。
    attraction = ATTRACTIONS_BY_ID.get(attraction_id)
    # ↓ 不存在。
    if not attraction:
        return jsonify({"ok": False, "error": "not_found", "message": "Attraction not found."}), 404
    # ↓ 复制。
    item = dict(attraction)
    # ↓ 三条曲线。
    item["crowd_weekday"] = _crowd_curve(attraction, 0, 0)
    # ↓ 周末。
    item["crowd_weekend"] = _crowd_curve(attraction, 1, 0)
    # ↓ 节假日。
    item["crowd_holiday"] = _crowd_curve(attraction, 0, 1)
    # ↓ 返回。
    return jsonify({"ok": True, "item": item})


@bp.get("/meta")
@login_required
def meta_options():
    """返回前端表单需要的所有选项与计数。"""
    # ↓ 类型计数。
    category_counts: dict[str, int] = {}
    # ↓ 遍历。
    for attraction in ATTRACTIONS:
        # ↓ 累加。
        category_counts[attraction["category"]] = category_counts.get(attraction["category"], 0) + 1
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "profiles": [{"key": k, **v} for k, v in PROFILE_LABELS.items()],
        "mobilities": [{"key": k, **v} for k, v in MOBILITY_LABELS.items()],
        "paces": [{"key": k, **v} for k, v in PACE_LABELS.items()],
        "interests": [{"key": k, **v} for k, v in INTEREST_LABELS.items()],
        "categories": [{"key": k, "count": v} for k, v in sorted(category_counts.items())],
        "attractions": len(ATTRACTIONS),
        "max_days": 7,
    })


@bp.get("/samples")
@login_required
def samples():
    """内置示例：老师可一键体验“带老人游西湖”“亲子游宋城”等典型需求。"""
    # ↓ 示例列表。
    items = [
        {
            "key": "elderly_westlake",
            "label": {"en": "Elderly-friendly West Lake", "zh": "带老人游西湖"},
            "desc": {"en": "One easy day around the lake, low walking and plenty of rest.",
                     "zh": "环湖一日慢游，步行少、休息多。"},
            "constraints": {"profile": "with_elderly", "days": 1, "hours_per_day": 8, "interests": ["scenery"],
                            "budget": 900, "mobility": "elderly", "pace": "relaxed", "start_time": "08:30"},
        },
        {
            "key": "family_songcheng",
            "label": {"en": "Family day at Songcheng", "zh": "亲子游宋城"},
            "desc": {"en": "Interactive park, wetland boat and an indoor museum backup.",
                     "zh": "互动乐园、湿地游船，配一个室内备选。"},
            "constraints": {"profile": "with_children", "days": 1, "hours_per_day": 9,
                            "interests": ["family", "culture"],
                            "budget": 1400, "mobility": "stroller", "pace": "balanced", "start_time": "09:00"},
        },
        {
            "key": "couple_sunset",
            "label": {"en": "Couple sunset weekend", "zh": "情侣日落两日"},
            "desc": {"en": "Sunrise at Broken Bridge, sunset at Leifeng, canal at night.",
                     "zh": "断桥日出、雷峰塔日落、运河夜游。"},
            "constraints": {"profile": "couple", "days": 2, "hours_per_day": 7,
                            "interests": ["photo", "scenery", "night"],
                            "budget": 1800, "mobility": "standard", "pace": "relaxed", "start_time": "08:00"},
        },
        {
            "key": "solo_culture",
            "label": {"en": "Solo culture trail", "zh": "独行人文线"},
            "desc": {"en": "Museums, tea village and a compact route across two days.",
                     "zh": "博物馆、龙井茶村，两天紧凑人文路线。"},
            "constraints": {"profile": "solo", "days": 2, "hours_per_day": 9,
                            "interests": ["culture", "history", "tea"],
                            "budget": 900, "mobility": "standard", "pace": "packed", "start_time": "08:30"},
        },
    ]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.post("/plan")
@login_required
def create_plan():
    """核心接口：按约束生成行程并保存。"""
    # ↓ 解析请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 基本校验：天数与时长必须是数字。
    try:
        plan = build_plan(body)
    except Exception as exc:
        # ↓ 记录审计，便于排查。
        db.write_audit("planner.plan_failed", str(exc)[:200])
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "plan_failed",
                        "message": "The planner could not build a route for these constraints."}), 500
    # ↓ 无可用景点。
    if not plan.get("ok"):
        return jsonify(plan), 400
    # ↓ 保存到数据库。
    itinerary_id = db.execute(
        "INSERT INTO planner_itineraries(user_id, title_en, title_zh, profile, days, hours_per_day, mobility, pace, budget, interests, start_date, total_cost, total_km, score, plan_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            g.user["id"], plan["title"]["en"], plan["title"]["zh"], plan["constraints"]["profile"],
            plan["constraints"]["days"], plan["constraints"]["hours_per_day"], plan["constraints"]["mobility"],
            plan["constraints"]["pace"], plan["constraints"]["budget"],
            json.dumps(plan["constraints"]["interests"], ensure_ascii=False),
            plan["constraints"]["start_date"], plan["cost"]["total"], plan["stats"]["distance_km"],
            plan["stats"]["score"], json.dumps(plan, ensure_ascii=False), db.now_iso(),
        ),
    )
    # ↓ 补充 id。
    plan["id"] = itinerary_id
    # ↓ 写审计。
    db.write_audit("planner.plan", f"id={itinerary_id} stops={plan['stats']['stops']} cost={plan['cost']['total']}")
    # ↓ 返回。
    return jsonify({"ok": True, "plan": plan})


@bp.get("/history")
@login_required
def history():
    """行程历史：默认只看自己的，管理员可加 all=1 查看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query("SELECT * FROM planner_itineraries ORDER BY id DESC LIMIT 100")
    else:
        rows = db.query("SELECT * FROM planner_itineraries WHERE user_id = ? ORDER BY id DESC LIMIT 100",
                        (g.user["id"],))
    # ↓ 轻量列表，不返回完整 plan_json。
    items = [{
        "id": row["id"],
        "title_en": row["title_en"],
        "title_zh": row["title_zh"],
        "profile": row["profile"],
        "days": row["days"],
        "hours_per_day": row["hours_per_day"],
        "mobility": row["mobility"],
        "pace": row["pace"],
        "budget": row["budget"],
        "total_cost": row["total_cost"],
        "total_km": row["total_km"],
        "score": row["score"],
        "created_at": row["created_at"],
    } for row in rows]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:itinerary_id>")
@login_required
def history_detail(itinerary_id: int):
    """行程详情：返回保存时的完整规划结果。"""
    # ↓ 读取并校验归属。
    row = _owned_itinerary(itinerary_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Itinerary not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "plan": _row_to_plan(row)})


@bp.delete("/history/<int:itinerary_id>")
@login_required
def history_delete(itinerary_id: int):
    """删除自己的行程记录。"""
    # ↓ 校验归属。
    row = _owned_itinerary(itinerary_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Itinerary not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM planner_itineraries WHERE id = ?", (itinerary_id,))
    # ↓ 审计。
    db.write_audit("planner.delete", f"id={itinerary_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """个人统计：行程数、平均花费、平均分数、人群分布与最常去的景点。"""
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM planner_itineraries WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 平均值。
    agg = db.query(
        "SELECT AVG(total_cost) AS cost, AVG(total_km) AS km, AVG(score) AS score, AVG(days) AS days FROM planner_itineraries WHERE user_id = ?",
        (g.user["id"],), one=True)
    # ↓ 人群分布。
    profiles = db.query(
        "SELECT profile, COUNT(*) AS c FROM planner_itineraries WHERE user_id = ? GROUP BY profile ORDER BY c DESC",
        (g.user["id"],))
    # ↓ 最近 30 条完整行程，用于统计景点频次。
    rows = db.query("SELECT plan_json FROM planner_itineraries WHERE user_id = ? ORDER BY id DESC LIMIT 30",
                    (g.user["id"],))
    # ↓ 景点计数。
    counter: dict[str, int] = {}
    # ↓ 遍历。
    for row in rows:
        # ↓ 解析。
        try:
            plan = json.loads(row["plan_json"] or "{}")
        except Exception:
            continue
        # ↓ 遍历每天。
        for day_plan in plan.get("days", []):
            # ↓ 遍历景点。
            for stop in day_plan.get("stops", []):
                # ↓ 计数。
                counter[stop["id"]] = counter.get(stop["id"], 0) + 1
    # ↓ 排序取前五。
    top = sorted(counter.items(), key=lambda kv: kv[1], reverse=True)[:5]
    # ↓ 补充名称。
    top_items = []
    # ↓ 遍历。
    for attraction_id, count in top:
        # ↓ 景点。
        attraction = ATTRACTIONS_BY_ID.get(attraction_id, {})
        # ↓ 追加。
        top_items.append({"id": attraction_id, "name_en": attraction.get("name_en", attraction_id),
                          "name_zh": attraction.get("name_zh", attraction_id), "count": count})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "avg_cost": round(float(agg["cost"] or 0), 1),
        "avg_km": round(float(agg["km"] or 0), 1),
        "avg_score": round(float(agg["score"] or 0), 1),
        "avg_days": round(float(agg["days"] or 0), 2),
        "by_profile": [{"profile": r["profile"], "count": r["c"]} for r in profiles],
        "top_attractions": top_items,
        "model": {
            "name": CROWD_MODEL.get("name", "crowd-ridge-v1"),
            "r2_test": MODEL_METRICS.get("r2_test", 0),
            "rmse": MODEL_METRICS.get("rmse", 0),
            "samples": CROWD_MODEL.get("samples", 0),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：算法、特征、系数、评估指标与距离矩阵规模，供方法页展示。"""
    # ↓ 节点数。
    nodes = len(GEO.get("ids", []))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": CROWD_MODEL.get("name", "crowd-ridge-v1"),
        "algorithm": "Ridge Regression (L2 regularised least squares)",
        "features": FEATURES,
        "categories": CATEGORIES,
        "coef": COEF,
        "intercept": INTERCEPT,
        "alpha": CROWD_MODEL.get("alpha", 0),
        "samples": CROWD_MODEL.get("samples", 0),
        "metrics": MODEL_METRICS,
        "weather_levels": WEATHER_LEVELS,
        "geo": {"nodes": nodes, "pairs": nodes * (nodes - 1) // 2, "hub": HUB},
        "route": {
            "search": "A* with straight-line time heuristic",
            "local_search": "2-opt segment reversal",
            "max_pass": 20,
        },
        "attractions": len(ATTRACTIONS),
        "note": CROWD_MODEL.get("note", ""),
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全部用户的规划使用情况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 总行程数。
    total = db.query("SELECT COUNT(*) AS c FROM planner_itineraries", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM planner_itineraries", one=True)["c"]
    # ↓ 人群分布。
    profiles = db.query("SELECT profile, COUNT(*) AS c FROM planner_itineraries GROUP BY profile ORDER BY c DESC")
    # ↓ 最近行程。
    recent = db.query(
        "SELECT i.id, i.title_en, i.profile, i.days, i.total_cost, i.score, i.created_at, u.username "
        "FROM planner_itineraries i JOIN users u ON u.id = i.user_id ORDER BY i.id DESC LIMIT 20"
    )
    # ↓ 平均指标。
    agg = db.query("SELECT AVG(total_cost) AS cost, AVG(total_km) AS km, AVG(score) AS score FROM planner_itineraries",
                   one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "avg_cost": round(float(agg["cost"] or 0), 1),
        "avg_km": round(float(agg["km"] or 0), 1),
        "avg_score": round(float(agg["score"] or 0), 1),
        "by_profile": [{"profile": r["profile"], "count": r["c"]} for r in profiles],
        "recent": recent,
        "model": {"r2_test": MODEL_METRICS.get("r2_test", 0), "samples": CROWD_MODEL.get("samples", 0)},
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
