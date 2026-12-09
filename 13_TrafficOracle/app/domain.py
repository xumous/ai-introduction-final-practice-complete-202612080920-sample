# -*- coding: utf-8 -*-
# ↑ 编码声明：文件包含大量中文注释、中文路名与中英文提示，必须使用 UTF-8。
"""
domain.py —— 智能交通拥堵预测与诱导（TrafficOracle）的业务后端。

整体流程：
1. 启动时读取路网 network.json、7 天历史 history.json、事件目录 incidents.json 与训练好的岭回归模型；
2. 用“上一小时真实值 + 前两小时滞后值 + 时间周期 + 降雨 + 事件 + 路段属性”预测未来 1 小时拥堵；
3. 用线性结构因果模型（SCM）把拥堵拆成降雨、事件、高峰三个可解释因素；
4. 用 A* 在“通行时间”权重图上重算路线，可强制避开某条变慢的路段；
5. 事件模拟（降雨/事故/施工/活动）会实时改变路段状态并写入告警；
6. 提供历史列表/详情/删除、统计、模型卡片与管理端总览，关键操作写入审计日志。

所有接口都位于 /api/domain/traffic 下，除健康检查外均要求登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写路网、历史、模型与路径 JSON。
import math  # ↑ 三角函数：构造小时的 sin/cos 周期特征。
import os  # ↑ 拼接资源文件路径。
from datetime import datetime, timedelta, timezone  # ↑ 处理时间戳、预测时刻与告警去重窗口。

import numpy as np  # ↑ K-Means 聚类需要把逐小时路况转成矩阵。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户、JSON 响应与请求体。

from . import config, db  # ↑ 资源目录与数据库访问层。
from .auth import login_required  # ↑ 统一登录校验装饰器。
from .core import logic, ml, search  # ↑ 结构因果模型、K-Means 与 A* 启发式搜索。

# ↓ 业务蓝图：前缀固定，避免与平台接口冲突。
bp = Blueprint("traffic_oracle", __name__, url_prefix="/api/domain/traffic")


# ------------------------------ 通用工具 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证 EXE 在资源异常时仍能启动。"""
    # ↓ try 包裹，任何异常都不应该阻止应用启动。
    try:
        # ↓ UTF-8 打开，保留中文。
        with open(path, "r", encoding="utf-8") as fh:
            # ↑ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 读取失败：返回调用方提供的兜底值。
        return default


def _clamp(value: float, low: float = 0.03, high: float = 0.99) -> float:
    """把拥堵指数夹到合理范围，防止线性模型外推出负数或超过 100%。"""
    # ↓ max/min 组合是最直观的夹取写法。
    return max(low, min(high, float(value)))


def _round(value: float, digits: int = 4) -> float:
    """统一四舍五入，保证 API 返回的小数位稳定、便于前端显示。"""
    # ↓ 内置 round 在 Python 3 使用银行家舍入，这里只用于展示，影响可忽略。
    return round(float(value), digits)


def _time_label(dt: datetime) -> str:
    """把时间格式化成界面友好的 "12-08 08:00" 形式。"""
    # ↓ 月-日 时:分。
    return dt.strftime("%m-%d %H:%M")


# ------------------------------ 静态资源加载 ------------------------------

# ↓ 路网：节点、路段与走廊定义。
NETWORK = _load_json(os.path.join(config.SEED_DIR, "network.json"), {"nodes": [], "edges": [], "corridors": []})
# ↓ 历史：168 小时 × 63 条路段的拥堵指数。
HISTORY = _load_json(os.path.join(config.SEED_DIR, "history.json"), {"hours": [], "series": {}})
# ↓ 事件目录：模拟场景预设 + 历史中注入的事件。
INCIDENT_DOC = _load_json(os.path.join(config.SEED_DIR, "incidents.json"), {"scenarios": [], "history": []})
# ↓ 知识库语料：用于“方法/关于”页展示方法说明。
CORPUS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"documents": []})
# ↓ 训练好的岭回归模型；缺失时降级为规则预测。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "traffic_ridge.json"), {})

# ↓ 节点 ID -> 节点对象。
NODES = {node["id"]: node for node in NETWORK.get("nodes", [])}
# ↓ 路段 ID -> 路段对象。
EDGES = {edge["id"]: edge for edge in NETWORK.get("edges", [])}
# ↓ 节点列表（保持 JSON 顺序，前端按此渲染）。
NODE_LIST = NETWORK.get("nodes", [])
# ↓ 路段列表。
EDGE_LIST = NETWORK.get("edges", [])
# ↓ 走廊分组：用于预测页的走廊图表。
CORRIDORS = NETWORK.get("corridors", [])
# ↓ 逐小时元数据。
HOURS = HISTORY.get("hours", [])
# ↓ 每条路段的历史序列。
SERIES = HISTORY.get("series", {})
# ↓ 当前时刻下标：历史窗口的最后一小时。
CURRENT_INDEX = max(0, len(HOURS) - 1)
# ↓ 当前时刻（带 +08:00 时区）。历史为空时用固定时间兜底，避免导入期崩溃。
CURRENT_DT = datetime.fromisoformat(HOURS[-1]["t"]) if HOURS else datetime(2026, 12, 8, 8, 0)
# ↓ 模型特征顺序：推理时必须与训练完全一致。
MODEL_FEATURES = MODEL.get("features", [])
# ↓ 模型权重。
MODEL_WEIGHTS = MODEL.get("weights", [])
# ↓ 模型截距。
MODEL_INTERCEPT = float(MODEL.get("intercept", 0.5))
# ↓ 特征均值。
MODEL_MEAN = MODEL.get("mean", [])
# ↓ 特征标准差。
MODEL_STD = MODEL.get("std", [])
# ↓ 每条路段的静态统计（基础负荷、峰谷振幅）；模型缺失时从历史现算。
EDGE_STATS = MODEL.get("edge_stats", {}) or {}
# ↓ 如果模型里没有统计值，就用历史均值/分位差补上。
if not EDGE_STATS:
    # ↓ 逐条路段计算。
    for _eid, _values in SERIES.items():
        # ↓ 转浮点列表。
        _vals = [float(v) for v in _values]
        # ↓ 均值与振幅。
        EDGE_STATS[_eid] = {
            "base": sum(_vals) / max(1, len(_vals)),
            "amp": (sorted(_vals)[int(len(_vals) * 0.9)] - sorted(_vals)[int(len(_vals) * 0.1)]) if _vals else 0.3,
        }

# ↓ 拥堵等级阈值（百分比）：与前端图例一一对应。
LEVELS = [
    {"key": "smooth", "min": 0, "max": 35, "en": "Smooth", "zh": "畅通", "color": "#16A34A"},
    {"key": "moderate", "min": 35, "max": 55, "en": "Moderate", "zh": "缓行", "color": "#EAB308"},
    {"key": "heavy", "min": 55, "max": 75, "en": "Heavy", "zh": "拥堵", "color": "#F97316"},
    {"key": "severe", "min": 75, "max": 101, "en": "Severe", "zh": "严重", "color": "#DC2626"},
]


def _level_key(value: float) -> str:
    """把 0..1 的拥堵指数映射为等级 key。"""
    # ↓ 转百分比，避免前端重复乘法。
    pct = value * 100.0
    # ↓ 顺序判断。
    for level in LEVELS:
        # ↓ 落在区间内即返回。
        if level["min"] <= pct < level["max"]:
            # ↑ 返回 key。
            return level["key"]
    # ↓ 兜底：超过 100% 视为严重。
    return "severe"


def _level_meta(value: float) -> dict:
    """返回等级的完整信息（key/颜色/中英文），便于前端直接渲染。"""
    # ↓ 先求 key。
    key = _level_key(value)
    # ↓ 找到对应条目。
    for level in LEVELS:
        # ↓ 命中。
        if level["key"] == key:
            # ↑ 返回副本，避免外部修改常量。
            return dict(level)
    # ↓ 理论上不会到这里。
    return dict(LEVELS[-1])


def _edge_stat(edge_id: str) -> dict:
    """读取路段静态统计；缺失时给出中性默认值，保证预测不中断。"""
    # ↓ 查表。
    stat = EDGE_STATS.get(edge_id)
    # ↓ 存在则返回。
    if stat:
        # ↑ 直接使用训练时保存的值。
        return stat
    # ↓ 兜底。
    edge = EDGES.get(edge_id, {})
    # ↑ 返回近似值。
    return {"base": float(edge.get("base", 0.45)), "amp": 0.35}


def _build_patterns() -> dict:
    """用 K-Means 把 168 个小时按全网平均拥堵聚成 4 个负荷等级。

    为什么只用一个维度：交通模式的核心问题是“这个小时整体有多忙”。
    加入最大值或标准差会让聚类按“均衡程度”分裂，出现夜间与白天混在同一簇、
    解释起来很别扭的情况；单维均值聚类得到的低负荷/中等/繁忙/高峰四档更直观。
    每簇同时报告平均峰值，帮助理解该负荷下是否存在局部瓶颈。
    """
    # ↓ 历史为空时返回空结构，避免启动崩溃。
    if not HOURS or not SERIES:
        # ↑ 空结果。
        return {"clusters": [], "current": None, "inertia": 0.0}
    # ↓ 每小时的平均拥堵。
    means = []
    # ↓ 每小时的最高路段拥堵，仅用于报告。
    peaks = []
    # ↓ 逐小时。
    for i in range(len(HOURS)):
        # ↓ 该小时所有路段值。
        values = [float(series[i]) for series in SERIES.values() if len(series) > i]
        # ↓ 空小时跳过。
        if not values:
            # ↑ 继续。
            continue
        # ↓ 平均与峰值。
        means.append(float(np.mean(values)))
        # ↑ 峰值。
        peaks.append(float(np.max(values)))
    # ↓ 聚类输入：均值列向量。
    matrix = np.asarray(means, dtype=float).reshape(-1, 1)
    # ↓ 聚类数：4 类足以覆盖低负荷到高峰。
    k = min(4, len(matrix))
    # ↓ 训练 K-Means；固定种子保证每次启动结果一致。
    model = ml.KMeans(n_clusters=k, n_init=8, seed=42).fit(matrix)
    # ↓ 标签。
    labels = model.labels_
    # ↓ 临时簇列表。
    raw = []
    # ↓ 逐簇统计。
    for cluster_id in range(k):
        # ↓ 成员下标。
        members = [i for i, label in enumerate(labels) if int(label) == cluster_id]
        # ↓ 空簇跳过。
        if not members:
            # ↑ 继续。
            continue
        # ↓ 平均拥堵。
        avg = float(np.mean([matrix[i][0] for i in members]))
        # ↓ 该簇的平均峰值。
        peak = float(np.mean([peaks[i] for i in members]))
        # ↓ 成员小时。
        hours = [HOURS[i]["hour"] for i in members]
        # ↓ 保存。
        raw.append({
            "cluster": cluster_id,
            "avg": avg,
            "peak": peak,
            "size": len(members),
            "hours": hours,
        })
    # ↓ 按平均拥堵升序，便于命名与配色。
    raw.sort(key=lambda row: row["avg"])
    # ↓ 四个负荷档位的名称与颜色。
    names = [
        {"en": "Low load", "zh": "低负荷", "color": "#16A34A"},
        {"en": "Moderate load", "zh": "中等负荷", "color": "#EAB308"},
        {"en": "Busy", "zh": "繁忙", "color": "#F97316"},
        {"en": "Peak load", "zh": "高峰负荷", "color": "#DC2626"},
    ]
    # ↓ 组装公开结果。
    clusters = []
    # ↓ 逐簇。
    for rank, row in enumerate(raw):
        # ↓ 名称与颜色。
        meta = names[min(rank, len(names) - 1)]
        # ↑ 追加。
        clusters.append({
            "rank": rank,
            "name_en": meta["en"],
            "name_zh": meta["zh"],
            "color": meta["color"],
            "avg": _round(row["avg"], 3),
            "peak": _round(row["peak"], 3),
            "size": row["size"],
            "hours_sample": sorted(set(row["hours"])),
        })
    # ↓ 当前小时所属簇。
    current_label = int(labels[CURRENT_INDEX]) if CURRENT_INDEX < len(labels) else -1
    # ↓ 找到当前簇的公开对象：raw 已按均值排序，rank 与 clusters 下标一致。
    current = next((clusters[index] for index, row in enumerate(raw) if row["cluster"] == current_label), None)
    # ↓ 返回。
    return {
        "clusters": clusters,
        "current": current,
        "inertia": _round(float(model.inertia), 4),
        "method": "K-Means (k=4) on hourly network mean congestion",
        "samples": int(len(matrix)),
    }


# ↓ 启动时计算一次；168×3 的矩阵很小，耗时可以忽略。
PATTERNS = _build_patterns()

# ------------------------------ 模拟状态 ------------------------------

# ↓ 模拟状态默认值：默认在“中河高架（中河—艮山）”放一起事故，方便打开即看到诱导效果。
DEFAULT_STATE = {
    "rain": 0,  # ↑ 0/1：是否额外降雨。
    "incident_edge": "e18",  # ↑ 事件所在路段；空串表示无事件。
    "incident_type": "accident",  # ↑ 事件类型：accident/construction/event。
    "incident_severity": 0.18,  # ↑ 事件严重度：叠加到拥堵指数上的增量。
}


def _state() -> dict:
    """读取当前模拟状态；表为空或读取失败时返回默认值。"""
    # ↓ 查询单行状态表。
    row = db.query("SELECT * FROM traffic_state WHERE id = 1", one=True)
    # ↓ 没有记录则用默认值，保证接口永远可用。
    if not row:
        # ↑ 返回副本。
        return dict(DEFAULT_STATE)
    # ↓ 组装成统一结构。
    return {
        "rain": int(row.get("rain", 0)),
        "incident_edge": row.get("incident_edge") or "",
        "incident_type": row.get("incident_type") or "",
        "incident_severity": float(row.get("incident_severity") or 0.0),
    }


def _state_public(state: dict) -> dict:
    """把内部状态转成前端需要的结构，并附带路段名称。"""
    # ↓ 事件路段。
    edge = EDGES.get(state.get("incident_edge") or "")
    # ↓ 返回。
    return {
        "rain": bool(state.get("rain")),
        "incident_edge": state.get("incident_edge") or "",
        "incident_type": state.get("incident_type") or "",
        "incident_severity": _round(state.get("incident_severity") or 0.0, 3),
        "incident_name_en": edge.get("name_en", "") if edge else "",
        "incident_name_zh": edge.get("name_zh", "") if edge else "",
    }


def _live_congestion(edge_id: str, state: dict) -> float:
    """计算某路段在当前模拟状态下的实时拥堵指数。

    历史最后一小时已经包含真实降雨与历史事件；模拟层只叠加“额外”的扰动：
    - 额外降雨：全网 +0.08，主干道再多一点；
    - 事件：只影响事件所在路段，直接加严重度。
    """
    # ↓ 历史当前值。
    base_value = float(SERIES.get(edge_id, [0.3])[-1])
    # ↓ 路段基础负荷。
    base_load = float(EDGES.get(edge_id, {}).get("base", 0.45))
    # ↓ 额外降雨：历史当小时没有雨时才叠加，避免重复计算。
    if int(state.get("rain") or 0) and not (HOURS and HOURS[-1].get("rain")):
        # ↑ 全网抬升 + 主干道额外抬升。
        base_value += 0.08 + 0.06 * base_load
    # ↓ 事件叠加。
    if state.get("incident_edge") == edge_id:
        # ↑ 直接加严重度。
        base_value += float(state.get("incident_severity") or 0.0)
    # ↓ 夹取并保留三位。
    return _round(_clamp(base_value), 3)


def _current_incident(edge_id: str, state: dict) -> float:
    """返回预测特征里的“事件严重度”：只考虑模拟状态，当前小时有效。"""
    # ↓ 事件正好在该路段。
    if state.get("incident_edge") == edge_id:
        # ↑ 返回严重度。
        return float(state.get("incident_severity") or 0.0)
    # ↓ 无事件。
    return 0.0


# ------------------------------ 预测模型 ------------------------------

def _period_pair(value: float, period: float) -> tuple[float, float]:
    """把一个周期值编码为 sin/cos，使首尾相邻（23 点与 0 点不会突变）。"""
    # ↓ 弧度。
    angle = 2.0 * math.pi * float(value) / float(period)
    # ↓ 返回。
    return math.sin(angle), math.cos(angle)


def _feature_vector(edge_id: str, lags: list[float], target: datetime, rain: float, incident: float) -> list[float]:
    """按训练脚本的特征顺序构造一行输入。

    参数 lags 是 [lag1, lag2, lag3]，分别对应目标时刻前一小时、前两小时、前三小时。
    这里通过字典按名称组装，再按 MODEL_FEATURES 的顺序取值，杜绝训练/推理错位。
    """
    # ↓ 小时周期。
    hour_sin, hour_cos = _period_pair(target.hour, 24.0)
    # ↓ 星期周期：周一=0。
    dow_sin, dow_cos = _period_pair(target.weekday(), 7.0)
    # ↓ 路段统计。
    stat = _edge_stat(edge_id)
    # ↓ 名称 -> 数值。
    values = {
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "dow_sin": dow_sin,
        "dow_cos": dow_cos,
        "is_weekend": 1.0 if target.weekday() >= 5 else 0.0,
        "lag1": float(lags[0]),
        "lag2": float(lags[1]),
        "lag3": float(lags[2]),
        "rain": float(rain),
        "incident": float(incident),
        "edge_base": float(stat["base"]),
        "edge_amp": float(stat["amp"]),
    }
    # ↓ 按模型特征顺序返回；模型缺失时用默认顺序兜底。
    features = MODEL_FEATURES or list(values.keys())
    # ↑ 返回列表。
    return [float(values.get(name, 0.0)) for name in features]


def _model_predict(row: list[float], edge_id: str, lags: list[float], rain: float, incident: float) -> float:
    """用岭回归权重预测下一小时拥堵；模型缺失时退化为 AR(3) 规则。"""
    # ↓ 模型完整才走线性预测。
    if MODEL_WEIGHTS and MODEL_MEAN and MODEL_STD and len(MODEL_WEIGHTS) == len(row):
        # ↓ 标准化：z = (x - mean) / std。
        z = []
        # ↓ 逐维。
        for i, value in enumerate(row):
            # ↑ 标准差加极小值防御除零。
            z.append((value - float(MODEL_MEAN[i])) / (float(MODEL_STD[i]) + 1e-9))
        # ↓ 线性组合。
        total = MODEL_INTERCEPT
        # ↓ 累加。
        for weight, value in zip(MODEL_WEIGHTS, z):
            # ↑ 加权。
            total += float(weight) * value
        # ↓ 夹取。
        return _clamp(total)
    # ↓ 降级：AR(3) 加权 + 路段基础 + 外部因素，保证没有模型也能工作。
    base = _edge_stat(edge_id)["base"]
    # ↑ 规则预测。
    guess = 0.52 * lags[0] + 0.24 * lags[1] + 0.10 * lags[2] + 0.14 * base + 0.18 * rain + 0.35 * incident
    # ↓ 夹取。
    return _clamp(guess)


def _forecast_edge(edge_id: str, state: dict, horizon: int = 1) -> dict:
    """对单条路段做 1..6 小时递推预测，返回逐小时轨迹。

    AR 递推：第一小时的 lag1 使用实时值，随后把预测值反馈为下一小时的 lag1，
    这正是“自回归”的含义；horizon=1 时就是需求要求的“未来 1 小时”。
    """
    # ↓ 当前实时值。
    live = _live_congestion(edge_id, state)
    # ↓ 历史序列。
    series = SERIES.get(edge_id, [])
    # ↓ 前两小时滞后值；序列太短时用实时值兜底。
    lag2 = float(series[-2]) if len(series) >= 2 else live
    # ↓ 前三小时。
    lag3 = float(series[-3]) if len(series) >= 3 else lag2
    # ↓ 初始滞后。
    lags = [live, lag2, lag3]
    # ↓ 未来是否下雨：模拟降雨优先，否则沿用当前天气（持续性假设）。
    rain = 1.0 if int(state.get("rain") or 0) else float(HOURS[-1].get("rain", 0) if HOURS else 0)
    # ↓ 事件严重度：假设事件在预测窗口内持续存在。
    incident = _current_incident(edge_id, state)
    # ↓ 轨迹容器。
    trajectory = []
    # ↓ 逐小时递推。
    for step in range(1, max(1, horizon) + 1):
        # ↓ 目标时刻。
        target = CURRENT_DT + timedelta(hours=step)
        # ↓ 构造特征。
        row = _feature_vector(edge_id, lags, target, rain, incident)
        # ↓ 预测。
        value = _model_predict(row, edge_id, lags, rain, incident)
        # ↓ 追加轨迹。
        trajectory.append({
            "step": step,
            "time": target.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "label": _time_label(target),
            "congestion": _round(value, 3),
            "level": _level_key(value),
        })
        # ↓ 反馈：新预测成为下一小时的 lag1。
        lags = [value, lags[0], lags[1]]
    # ↓ 返回单路段结果。
    return {
        "edge_id": edge_id,
        "name_en": EDGES.get(edge_id, {}).get("name_en", edge_id),
        "name_zh": EDGES.get(edge_id, {}).get("name_zh", edge_id),
        "corridor": EDGES.get(edge_id, {}).get("corridor", ""),
        "congestion_now": live,
        "level_now": _level_key(live),
        "predicted": trajectory[0]["congestion"],
        "level_pred": trajectory[0]["level"],
        "trajectory": trajectory,
        "rain": rain,
        "incident": incident,
    }


# ------------------------------ 因果归因 ------------------------------

def _causal_attribution(edge_id: str, state: dict, observed: float) -> dict:
    """用线性结构因果模型把当前拥堵拆成降雨、事件、高峰三个因素。

    SCM 结构（每个括号内是父节点与系数）：
        demand     <- rush_hour 0.55 + rain 0.10 + incident 0.08
        congestion <- demand 0.45 + capacity 0.20 + rain 0.15 + incident 0.20
    对每个因素做 do(因素=0)，减少量越大，说明该因素贡献越大。
    """
    # ↓ 路段基础负荷作为“容量”代理：base 越大越容易堵。
    capacity = float(EDGES.get(edge_id, {}).get("base", 0.45))
    # ↓ 当前是否降雨：模拟或历史当前小时。
    rain = 1.0 if (int(state.get("rain") or 0) or (HOURS and HOURS[-1].get("rain"))) else 0.0
    # ↓ 当前事件严重度。
    incident = _current_incident(edge_id, state)
    # ↓ 是否高峰：工作日 7-9 或 17-19。
    hour = CURRENT_DT.hour
    weekday = CURRENT_DT.weekday() < 5
    rush = 1.0 if (weekday and (7 <= hour <= 9 or 17 <= hour <= 19)) else 0.0
    # ↓ 构造 SCM。
    scm = logic.CausalModel()
    # ↓ 外生变量：降雨。
    scm.add_node("rain", bias=0.75 if rain else 0.10)
    # ↓ 外生变量：事件。
    scm.add_node("incident", bias=0.80 if incident else 0.05)
    # ↓ 外生变量：高峰。
    scm.add_node("rush_hour", bias=0.85 if rush else 0.25)
    # ↓ 外生变量：容量（路段基础负荷）。
    scm.add_node("capacity", bias=capacity)
    # ↓ 中间变量：需求。
    scm.add_node("demand", bias=0.05, parents=[("rush_hour", 0.55), ("rain", 0.10), ("incident", 0.08)])
    # ↓ 结果变量：拥堵。
    scm.add_node("congestion", bias=0.02,
                 parents=[("demand", 0.45), ("capacity", 0.20), ("rain", 0.15), ("incident", 0.20)])
    # ↓ 未干预时的基线。
    baseline = scm.do({})
    # ↓ 基线拥堵值。
    base_value = float(baseline.get("congestion", 0.0))
    # ↓ 因素定义：键、显示名、处理变量。
    factors = [
        ("rain", {"en": "Rain", "zh": "降雨"}, "rain"),
        ("incident", {"en": "Incident", "zh": "事件"}, "incident"),
        ("rush", {"en": "Rush hour", "zh": "高峰时段"}, "rush_hour"),
    ]
    # ↓ 结果列表。
    rows = []
    # ↓ 逐因素计算“移除它”造成的下降。
    for key, label, treatment in factors:
        # ↓ 干预结果：该因素设为 0。
        result = scm.effect(treatment, "congestion", 0.0, baseline=base_value)
        # ↓ 下降幅度取绝对值。
        impact = abs(float(result["delta"]))
        # ↓ 记录。
        rows.append({
            "key": key,
            "label_en": label["en"],
            "label_zh": label["zh"],
            "impact": _round(impact, 4),
            "prob": _round(max(0.0, min(1.0, result["after"])), 4),
        })
    # ↓ 总影响。
    total = sum(row["impact"] for row in rows) or 1.0
    # ↓ 归一化成百分比份额。
    for row in rows:
        # ↑ 转成 0..100 的份额，方便前端画条形图。
        row["share"] = _round(row["impact"] / total * 100, 1)
    # ↓ 按影响降序。
    rows.sort(key=lambda item: item["impact"], reverse=True)
    # ↓ 反事实：如果雨停。
    cf_rain = scm.counterfactual({"congestion": observed}, {"rain": 0.0}, ["congestion"])
    # ↓ 反事实：如果事件清除。
    cf_incident = scm.counterfactual({"congestion": observed}, {"incident": 0.0}, ["congestion"])
    # ↓ 返回。
    return {
        "observed": _round(observed, 3),
        "model_congestion": _round(base_value, 3),
        "factors": rows,
        "counterfactuals": {
            "rain_cleared": _round(cf_rain["counterfactual"].get("congestion", observed), 3),
            "incident_cleared": _round(cf_incident["counterfactual"].get("congestion", observed), 3),
        },
        "assumptions_en": "Linear SCM with hand-set coefficients for teaching; not estimated from loop detectors.",
        "assumptions_zh": "线性结构因果模型，系数为教学设定，并非从真实线圈数据估计。",
    }


# ------------------------------ 路径规划 ------------------------------

def _distance_km(a: str, b: str) -> float:
    """两个节点之间的直线距离（公里），用于 A* 启发函数。"""
    # ↓ 取节点。
    na = NODES.get(a)
    nb = NODES.get(b)
    # ↓ 缺失返回 0，保证搜索仍可运行。
    if not na or not nb:
        # ↑ 0 是可采纳（不会高估）的启发值。
        return 0.0
    # ↓ 网格距离。
    dx = float(na.get("x", 0)) - float(nb.get("x", 0))
    dy = float(na.get("y", 0)) - float(nb.get("y", 0))
    # ↓ 一格约 0.25 公里。
    unit = float(NETWORK.get("meta", {}).get("unit_km_per_grid", 0.25))
    # ↑ 返回。
    return math.hypot(dx, dy) * unit


def _travel_minutes(edge: dict, congestion: float) -> float:
    """路段通行时间（分钟）：自由流时间 × 拥堵延误系数。

    使用 t = t0 × (1 + 3.2 × c²)，c=0.6 时约 2.15 倍，c=0.9 时约 3.59 倍；
    二次项让严重拥堵的惩罚迅速上升，符合市中心高峰期“堵到走不动”的直观感受。
    """
    # ↓ 自由流时间：距离 / 速度 × 60。
    free = float(edge.get("length_km", 1.0)) / max(1.0, float(edge.get("free_speed", 40))) * 60.0
    # ↑ 乘以延误系数。
    return free * (1.0 + 3.2 * float(congestion) ** 2)


def _congestion_map(state: dict) -> dict:
    """一次性计算全网实时拥堵，避免在 A* 中重复查询。"""
    # ↓ 结果。
    return {edge_id: _live_congestion(edge_id, state) for edge_id in EDGES}


def _build_graph(congestion: dict, avoid_edge: str | None) -> dict:
    """构造无向加权邻接表；被避开的边权重设为无穷大。"""
    # ↓ 邻接表。
    graph: dict[str, list[tuple[str, float]]] = {node_id: [] for node_id in NODES}
    # ↓ 逐条路段。
    for edge_id, edge in EDGES.items():
        # ↓ 被避开：不加入图，等价于权重无穷大，但能避免 inf 参与比较。
        if avoid_edge and edge_id == avoid_edge:
            # ↑ 跳过。
            continue
        # ↓ 通行时间。
        weight = _travel_minutes(edge, congestion.get(edge_id, 0.3))
        # ↓ 双向添加。
        graph.setdefault(edge["source"], []).append((edge["target"], weight))
        # ↓ 反向。
        graph.setdefault(edge["target"], []).append((edge["source"], weight))
    # ↓ 返回。
    return graph


def _heuristic(goal: str):
    """生成 A* 启发函数 h(n)：直线距离 ÷ 全网最大速度，转换为分钟。

    为什么可采纳：任何一条实际路线的长度都不小于直线距离，
    且速度不可能超过 80 km/h，因此 h(n) 永远不会高估剩余代价。
    """

    # ↓ 闭包捕获目标节点。
    def h(node: str) -> float:
        # ↑ 公里。
        km = _distance_km(node, goal)
        # ↑ 以 80 km/h 行驶所需分钟。
        return km / 80.0 * 60.0

    # ↓ 返回函数。
    return h


def _path_edges(nodes: list[str], congestion: dict, avoid_edge: str | None) -> list[str]:
    """把节点序列还原为路段 ID 序列；平行边取当前通行时间最小的一条。"""
    # ↓ 结果。
    result = []
    # ↓ 逐段。
    for a, b in zip(nodes, nodes[1:]):
        # ↓ 候选路段。
        candidates = []
        # ↓ 遍历所有路段（63 条，线性扫描足够快）。
        for edge_id, edge in EDGES.items():
            # ↓ 避开的路段不选。
            if avoid_edge and edge_id == avoid_edge:
                # ↑ 跳过。
                continue
            # ↓ 无向匹配。
            if {edge["source"], edge["target"]} == {a, b}:
                # ↑ 记录（ID + 通行时间）。
                candidates.append((edge_id, _travel_minutes(edge, congestion.get(edge_id, 0.3))))
        # ↓ 有候选则取最快。
        if candidates:
            # ↑ 按时间升序。
            candidates.sort(key=lambda item: item[1])
            # ↑ 取第一条。
            result.append(candidates[0][0])
    # ↓ 返回。
    return result


def _astar_route(start: str, goal: str, congestion: dict, avoid_edge: str | None) -> dict:
    """执行 A* 并返回节点、路段、距离与时间。"""
    # ↓ 构图。
    graph = _build_graph(congestion, avoid_edge)
    # ↓ 搜索。
    result = search.astar(graph, start, goal, _heuristic(goal))
    # ↓ 节点路径。
    nodes = result.get("path", [])
    # ↓ 不可达。
    if not nodes:
        # ↑ 返回空结构。
        return {"found": False, "nodes": [], "edges": [], "minutes": 0.0, "km": 0.0,
                "visited": result.get("visited", 0)}
    # ↓ 路段。
    edges = _path_edges(nodes, congestion, avoid_edge)
    # ↓ 总时间与总距离。
    minutes = 0.0
    # ↓ 距离。
    km = 0.0
    # ↓ 累加。
    for edge_id in edges:
        # ↓ 路段。
        edge = EDGES[edge_id]
        # ↑ 时间。
        minutes += _travel_minutes(edge, congestion.get(edge_id, 0.3))
        # ↑ 距离。
        km += float(edge.get("length_km", 0.0))
    # ↓ 返回。
    return {
        "found": True,
        "nodes": nodes,
        "edges": edges,
        "minutes": _round(minutes, 2),
        "km": _round(km, 2),
        "visited": result.get("visited", 0),
    }


def _route_segments(edges: list[str], congestion: dict) -> list[dict]:
    """把路段 ID 序列扩展为前端可展示的明细。"""
    # ↓ 结果。
    segments = []
    # ↓ 逐条。
    for edge_id in edges:
        # ↓ 路段。
        edge = EDGES.get(edge_id, {})
        # ↓ 拥堵。
        value = congestion.get(edge_id, 0.3)
        # ↑ 明细。
        segments.append({
            "edge_id": edge_id,
            "name_en": edge.get("name_en", edge_id),
            "name_zh": edge.get("name_zh", edge_id),
            "congestion": _round(value, 3),
            "level": _level_key(value),
            "minutes": _round(_travel_minutes(edge, value), 2),
            "km": _round(edge.get("length_km", 0.0), 2),
        })
    # ↓ 返回。
    return segments


def _evaluate_route(route: dict, congestion: dict) -> dict:
    """用给定拥堵重新计算路线的总时间与总距离。

    用途：原路线是按“自由流最短”规划的，但真正出发时已经拥堵；
    必须在当前路况下重新计时，才能和绕行路线公平比较。
    """
    # ↓ 累计分钟。
    minutes = 0.0
    # ↓ 累计公里。
    km = 0.0
    # ↓ 逐条路段。
    for edge_id in route.get("edges", []):
        # ↓ 路段。
        edge = EDGES.get(edge_id, {})
        # ↑ 累计时间。
        minutes += _travel_minutes(edge, congestion.get(edge_id, 0.3))
        # ↑ 累计距离。
        km += float(edge.get("length_km", 0.0))
    # ↓ 写回。
    route["minutes"] = _round(minutes, 2)
    # ↓ 写回距离。
    route["km"] = _round(km, 2)
    # ↓ 返回同一对象，便于链式调用。
    return route


def _route_public(route: dict, congestion: dict) -> dict:
    """把内部路线结果转为前端结构，附上节点坐标与路段明细。"""
    # ↓ 节点。
    nodes = []
    # ↓ 逐节点。
    for node_id in route.get("nodes", []):
        # ↓ 原始节点。
        node = NODES.get(node_id, {})
        # ↑ 公开字段。
        nodes.append({
            "id": node_id,
            "name_en": node.get("name_en", node_id),
            "name_zh": node.get("name_zh", node_id),
            "x": node.get("x", 0),
            "y": node.get("y", 0),
        })
    # ↓ 返回。
    return {
        "found": bool(route.get("found")),
        "nodes": nodes,
        "edges": _route_segments(route.get("edges", []), congestion),
        "minutes": _round(route.get("minutes", 0.0), 2),
        "km": _round(route.get("km", 0.0), 2),
    }


def _slowest_edge(edges: list[str], congestion: dict) -> str:
    """在路径上找拥堵最严重的路段，作为自动绕行目标。"""
    # ↓ 没有路段。
    if not edges:
        # ↑ 返回空。
        return ""
    # ↓ 按拥堵降序。
    ranked = sorted(edges, key=lambda edge_id: congestion.get(edge_id, 0.0), reverse=True)
    # ↑ 取第一条。
    return ranked[0]


# ------------------------------ 告警 ------------------------------

def _add_alert(user_id: int, edge_id: str, congestion: float, kind: str,
               title_en: str, title_zh: str, body_en: str, body_zh: str) -> int:
    """写入一条告警，返回告警 ID。"""
    # ↓ 插入。
    return db.execute(
        "INSERT INTO traffic_alerts(user_id, edge_id, kind, level, title_en, title_zh, body_en, body_zh, congestion, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (user_id, edge_id, kind, _level_key(congestion), title_en, title_zh, body_en, body_zh, _round(congestion, 3),
         db.now_iso()),
    )


def _maybe_alert(user_id: int, item: dict) -> None:
    """预测达到“拥堵”以上时写告警；同一路段一小时内只写一次，避免刷屏。"""
    # ↓ 阈值：75% 以上才提醒。
    if float(item.get("predicted", 0.0)) < 0.75:
        # ↑ 未达阈值。
        return
    # ↓ 去重窗口：当前 UTC 时间减一小时。
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ↓ 查询同用户同路段最近告警。
    existing = db.query(
        "SELECT id FROM traffic_alerts WHERE user_id = ? AND edge_id = ? AND created_at >= ?",
        (user_id, item["edge_id"], since), one=True,
    )
    # ↓ 已存在则跳过。
    if existing:
        # ↑ 不重复写。
        return
    # ↓ 写入。
    _add_alert(
        user_id, item["edge_id"], float(item["predicted"]), "forecast",
        "Forecast alert: " + item["name_en"],
        "预测告警：" + item["name_zh"],
        item["name_en"] + " is predicted to reach " + str(
            int(round(item["predicted"] * 100))) + "% congestion within one hour.",
        item["name_zh"] + " 未来一小时拥堵指数预计达到 " + str(int(round(item["predicted"] * 100))) + "%，建议提前绕行。",
    )


def _alert_public(row: dict) -> dict:
    """把告警行转为前端结构，并补充路段名称。"""
    # ↓ 路段。
    edge = EDGES.get(row.get("edge_id") or "", {})
    # ↓ 返回。
    return {
        "id": row["id"],
        "edge_id": row.get("edge_id", ""),
        "edge_name_en": edge.get("name_en", row.get("edge_id", "")),
        "edge_name_zh": edge.get("name_zh", row.get("edge_id", "")),
        "kind": row.get("kind", ""),
        "level": row.get("level", "warning"),
        "title_en": row.get("title_en", ""),
        "title_zh": row.get("title_zh", ""),
        "body_en": row.get("body_en", ""),
        "body_zh": row.get("body_zh", ""),
        "congestion": row.get("congestion", 0.0),
        "created_at": row.get("created_at", ""),
    }


# ------------------------------ 数据库表与种子 ------------------------------

# ↓ 业务表：模拟状态、预测记录、绕行历史、告警。
SCHEMA = """
         -- ↓ 模拟状态表：永远只有 id=1 一行，保存当前降雨与事件。
         CREATE TABLE IF NOT EXISTS traffic_state
         (
             id
             INTEGER
             PRIMARY
             KEY, -- 固定为 1
             rain
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- 0/1 额外降雨
             incident_edge
             TEXT
             NOT
             NULL
             DEFAULT
             '',  -- 事件路段 ID
             incident_type
             TEXT
             NOT
             NULL
             DEFAULT
             '',  -- accident/construction/event
             incident_severity
             REAL
             NOT
             NULL
             DEFAULT
             0,   -- 叠加到拥堵指数的严重度
             updated_at
             TEXT
             NOT
             NULL
             DEFAULT
             ''   -- 最后修改时间（UTC）
         );
-- ↓ 预测记录：用户每次主动运行预测时留痕，便于统计与管理端观察。
         CREATE TABLE IF NOT EXISTS traffic_forecasts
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
             edge_id
             TEXT
             NOT
             NULL,          -- 路段
             horizon
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 预测步长
             base_value
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 当前实时拥堵
             predicted
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 未来 1 小时预测
             rain
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否降雨
             incident
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 事件严重度
             model_version
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 模型版本
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 绕行历史：一次 A* 计算一行，保存路径 JSON 与时间对比。
         CREATE TABLE IF NOT EXISTS traffic_reroutes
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
             start_node
             TEXT
             NOT
             NULL,          -- 起点节点
             goal_node
             TEXT
             NOT
             NULL,          -- 终点节点
             avoid_edge
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 被避开的路段
             path_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 节点与路段路径
             distance_km
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 绕行距离
             eta_before_min
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 原路线时间
             eta_after_min
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 绕行时间
             gain_min
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 节省分钟（可为负）
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 告警表：事件模拟与高拥堵预测都会写入。
         CREATE TABLE IF NOT EXISTS traffic_alerts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户（0 表示全局）
             edge_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 相关路段
             kind
             TEXT
             NOT
             NULL
             DEFAULT
             'incident',    -- incident/forecast
             level
             TEXT
             NOT
             NULL
             DEFAULT
             'warning',     -- 等级 key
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
             body_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文正文
             body_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文正文
             congestion
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 触发时拥堵指数
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 用户按时间查询绕行历史。
         CREATE INDEX IF NOT EXISTS idx_traffic_reroutes_user ON traffic_reroutes(user_id, id DESC);
-- ↓ 用户按时间查询告警。
         CREATE INDEX IF NOT EXISTS idx_traffic_alerts_user ON traffic_alerts(user_id, id DESC);
-- ↓ 预测记录按用户查询。
         CREATE INDEX IF NOT EXISTS idx_traffic_forecasts_user ON traffic_forecasts(user_id, id DESC); \
         """


def seed(conn) -> None:
    """创建业务表并写入演示状态、告警与一条绕行历史；幂等可重复启动。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 状态表是否为空。
    state_count = conn.execute("SELECT COUNT(*) FROM traffic_state").fetchone()[0]
    # ↓ 为空则写入默认状态。
    if state_count == 0:
        # ↓ 插入默认事故。
        conn.execute(
            "INSERT INTO traffic_state(id, rain, incident_edge, incident_type, incident_severity, updated_at) VALUES(1,?,?,?,?,?)",
            (0, "e18", "accident", 0.18, db.now_iso()),
        )
    # ↓ 告警是否为空。
    alert_count = conn.execute("SELECT COUNT(*) FROM traffic_alerts").fetchone()[0]
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户就无法写个人数据，直接返回。
    if not demo:
        # ↑ 平台初始化异常时跳过演示数据。
        return
    # ↓ 演示用户 ID。
    demo_id = int(demo[0])
    # ↓ 只在无告警时插入。
    if alert_count == 0:
        # ↓ 第一条：默认事故导致中河高架严重拥堵。
        conn.execute(
            "INSERT INTO traffic_alerts(user_id, edge_id, kind, level, title_en, title_zh, body_en, body_zh, congestion, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (demo_id, "e18", "incident", "severe",
             "Incident: rear-end crash on Zhonghe Elevated",
             "事件：中河高架两车追尾",
             "One lane is blocked near Genshan. The segment is running above 90% congestion; consider Wulin Road or Qiutao Road.",
             "艮山附近一条车道被占用，路段拥堵超过 90%，建议改走武林路或秋涛路。",
             0.93, db.now_iso()),
        )
        # ↓ 第二条：四季青市场进货高峰。
        conn.execute(
            "INSERT INTO traffic_alerts(user_id, edge_id, kind, level, title_en, title_zh, body_en, body_zh, congestion, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (demo_id, "e13", "forecast", "heavy",
             "Morning logistics peak near Sijiqing",
             "四季青早间进货高峰",
             "Qianjiang Road toward the CBD is forecast to stay heavy for the next hour because of wholesale market traffic.",
             "受服装市场进货车流影响，钱江路往钱江新城方向未来一小时仍将保持拥堵。",
             0.85, db.now_iso()),
        )
    # ↓ 绕行历史是否为空。
    reroute_count = conn.execute("SELECT COUNT(*) FROM traffic_reroutes").fetchone()[0]
    # ↓ 为空则计算并插入一条示例。
    if reroute_count == 0:
        # ↓ 用默认状态计算拥堵。
        congestion = _congestion_map(dict(DEFAULT_STATE))
        # ↓ 自由流权重：原路线按距离与限速规划。
        free_flow = {edge_id: 0.0 for edge_id in EDGES}
        # ↓ 原路线。
        baseline = _astar_route("daguan", "qianjiang", free_flow, None)
        # ↓ 用当前拥堵给原路线重新计时。
        _evaluate_route(baseline, congestion)
        # ↓ 原路线上最堵的路段。
        avoided_seed = _slowest_edge(baseline.get("edges", []), congestion)
        # ↓ 绕行路线：避开该路段。
        detour = _astar_route("daguan", "qianjiang", congestion, avoided_seed)
        # ↓ 两条都可达才写示例。
        if baseline.get("found") and detour.get("found"):
            # ↓ 路径 JSON。
            payload = {
                "baseline": {"nodes": baseline["nodes"], "edges": baseline["edges"], "minutes": baseline["minutes"],
                             "km": baseline["km"]},
                "detour": {"nodes": detour["nodes"], "edges": detour["edges"], "minutes": detour["minutes"],
                           "km": detour["km"]},
            }
            # ↓ 插入。
            conn.execute(
                "INSERT INTO traffic_reroutes(user_id, start_node, goal_node, avoid_edge, path_json, distance_km, eta_before_min, eta_after_min, gain_min, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (demo_id, "daguan", "qianjiang", avoided_seed, json.dumps(payload, ensure_ascii=False),
                 detour["km"], baseline["minutes"], detour["minutes"],
                 round(baseline["minutes"] - detour["minutes"], 2), db.now_iso()),
            )


# ------------------------------ 路由：路网与预测 ------------------------------

@bp.get("/network")
@login_required
def network():
    """返回路网、实时拥堵、1 小时预测、模拟状态与汇总指标。"""
    # ↓ 当前状态。
    state = _state()
    # ↓ 拥堵映射。
    congestion = _congestion_map(state)
    # ↓ 路段结果。
    items = []
    # ↓ 逐条路段。
    for edge in EDGE_LIST:
        # ↓ 实时值。
        value = congestion[edge["id"]]
        # ↓ 1 小时预测。
        forecast = _forecast_edge(edge["id"], state, 1)
        # ↑ 组装。
        items.append({
            "id": edge["id"],
            "source": edge["source"],
            "target": edge["target"],
            "name_en": edge["name_en"],
            "name_zh": edge["name_zh"],
            "length_km": edge["length_km"],
            "lanes": edge["lanes"],
            "free_speed": edge["free_speed"],
            "corridor": edge.get("corridor", ""),
            "congestion": _round(value, 3),
            "level": _level_key(value),
            "predicted": forecast["predicted"],
            "level_pred": forecast["level_pred"],
            "travel_min": _round(_travel_minutes(edge, value), 2),
        })
    # ↓ 实时均值。
    avg = sum(item["congestion"] for item in items) / max(1, len(items))
    # ↓ 预测均值。
    avg_pred = sum(item["predicted"] for item in items) / max(1, len(items))
    # ↓ 等级计数。
    counts = {"smooth": 0, "moderate": 0, "heavy": 0, "severe": 0}
    # ↓ 逐条累计。
    for item in items:
        # ↑ 计数。
        counts[item["level"]] += 1
    # ↓ 最拥堵的前五条：复制后排序，避免修改原列表。
    worst = sorted(items, key=lambda item: item["congestion"], reverse=True)[:5]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "current_time": HOURS[-1]["t"] if HOURS else "",
        "current_label": _time_label(CURRENT_DT),
        "state": _state_public(state),
        "nodes": NODE_LIST,
        "edges": items,
        "corridors": CORRIDORS,
        "levels": LEVELS,
        "summary": {
            "average": _round(avg, 3),
            "average_pred": _round(avg_pred, 3),
            "counts": counts,
            "worst": [{"edge_id": item["id"], "name_en": item["name_en"], "name_zh": item["name_zh"],
                       "congestion": item["congestion"]} for item in worst],
        },
        "model": {
            "name": MODEL.get("name", "rule-based fallback"),
            "mae": MODEL.get("metrics", {}).get("mae", None),
            "r2": MODEL.get("metrics", {}).get("r2", None),
            "trained_at": MODEL.get("trained_at", ""),
        },
    })


@bp.route("/forecast", methods=["GET", "POST"])
@login_required
def forecast():
    """预测未来 1..6 小时拥堵；传 edge_id 返回单路段轨迹与因果归因。"""
    # ↓ 合并查询参数与 JSON 请求体，GET/POST 都能用。
    body = request.get_json(silent=True) or {}
    # ↓ 路段 ID。
    edge_id = str(body.get("edge_id") or request.args.get("edge_id") or "").strip()
    # ↓ 预测步长：默认 1，最多 6。
    try:
        # ↑ 转整数。
        horizon = int(body.get("horizon") or request.args.get("horizon") or 1)
    except Exception:
        # ↑ 非法值回退为 1。
        horizon = 1
    # ↓ 夹取。
    horizon = max(1, min(6, horizon))
    # ↓ 状态。
    state = _state()
    # ↓ 单路段模式。
    if edge_id:
        # ↓ 路段必须存在。
        if edge_id not in EDGES:
            # ↑ 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Unknown edge."}), 404
        # ↓ 预测。
        item = _forecast_edge(edge_id, state, horizon)
        # ↓ 历史最近 12 小时（含当前）。
        history_values = SERIES.get(edge_id, [])[-12:]
        # ↓ 历史点。
        history_points = []
        # ↓ 逐个构造。
        for offset, value in enumerate(history_values):
            # ↓ 对应时间：当前往前推。
            dt = CURRENT_DT - timedelta(hours=len(history_values) - 1 - offset)
            # ↑ 追加。
            history_points.append(
                {"label": _time_label(dt), "congestion": _round(value, 3), "level": _level_key(value)})
        # ↓ 因果归因。
        causal = _causal_attribution(edge_id, state, item["congestion_now"])
        # ↓ 仅 POST 时写预测记录与告警，GET 保持无副作用。
        run_id = 0
        # ↓ 判断方法。
        if request.method == "POST":
            # ↓ 写记录。
            run_id = db.execute(
                "INSERT INTO traffic_forecasts(user_id, edge_id, horizon, base_value, predicted, rain, incident, model_version, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (g.user["id"], edge_id, horizon, item["congestion_now"], item["predicted"],
                 1 if item["rain"] else 0, item["incident"], MODEL.get("version", "rule"), db.now_iso()),
            )
            # ↓ 高拥堵写告警。
            _maybe_alert(g.user["id"], item)
            # ↓ 审计。
            db.write_audit("traffic.forecast", f"edge={edge_id} horizon={horizon} pred={item['predicted']}")
        # ↓ 返回。
        return jsonify({
            "ok": True,
            "run_id": run_id,
            "current_time": HOURS[-1]["t"] if HOURS else "",
            "state": _state_public(state),
            "item": item,
            "history": history_points,
            "causal": causal,
            "model": {
                "name": MODEL.get("name", "rule-based fallback"),
                "version": MODEL.get("version", "rule"),
                "metrics": MODEL.get("metrics", {}),
            },
        })
    # ↓ 全网模式：逐条预测。
    items = []
    # ↓ 逐条路段。
    for edge in EDGE_LIST:
        # ↑ 追加。
        items.append(_forecast_edge(edge["id"], state, horizon))
    # ↓ 按预测拥堵降序。
    ranked = sorted(items, key=lambda item: item["predicted"], reverse=True)
    # ↓ 平均预测。
    avg = sum(item["predicted"] for item in items) / max(1, len(items))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "current_time": HOURS[-1]["t"] if HOURS else "",
        "horizon": horizon,
        "state": _state_public(state),
        "items": items,
        "summary": {
            "average": _round(avg, 3),
            "severe": len([item for item in items if item["level_pred"] == "severe"]),
            "heavy": len([item for item in items if item["level_pred"] == "heavy"]),
            "top": [{"edge_id": item["edge_id"], "name_en": item["name_en"], "name_zh": item["name_zh"],
                     "predicted": item["predicted"], "level": item["level_pred"]} for item in ranked[:6]],
        },
        "model": {
            "name": MODEL.get("name", "rule-based fallback"),
            "version": MODEL.get("version", "rule"),
            "metrics": MODEL.get("metrics", {}),
        },
    })


@bp.get("/patterns")
@login_required
def patterns():
    """返回 K-Means 交通模式聚类结果，用于解释典型时段。"""
    # ↓ 直接返回启动时算好的结果；数据静态，无需每次重算。
    return jsonify({"ok": True, **PATTERNS})


@bp.get("/corridors")
@login_required
def corridors():
    """返回走廊内各路段的 1 小时预测，供预测页折线图使用。"""
    # ↓ 状态。
    state = _state()
    # ↓ 结果。
    result = []
    # ↓ 逐条走廊。
    for corridor in CORRIDORS:
        # ↓ 路段预测。
        edges = []
        # ↓ 逐条路段。
        for edge_id in corridor.get("edges", []):
            # ↓ 路段不存在则跳过。
            if edge_id not in EDGES:
                # ↑ 继续。
                continue
            # ↓ 预测。
            item = _forecast_edge(edge_id, state, 1)
            # ↑ 只保留图表需要的字段。
            edges.append({
                "edge_id": edge_id,
                "name_en": item["name_en"],
                "name_zh": item["name_zh"],
                "congestion_now": item["congestion_now"],
                "predicted": item["predicted"],
                "level": item["level_pred"],
            })
        # ↓ 追加走廊。
        result.append({
            "id": corridor.get("id", ""),
            "name_en": corridor.get("name_en", corridor.get("id", "")),
            "name_zh": corridor.get("name_zh", corridor.get("id", "")),
            "edges": edges,
        })
    # ↓ 返回。
    return jsonify({"ok": True, "corridors": result, "current_time": HOURS[-1]["t"] if HOURS else ""})


# ------------------------------ 路由：绕行 ------------------------------

@bp.post("/reroute")
@login_required
def reroute():
    """接收起点/终点/可选避开路段，返回原路线与 A* 绕行路线。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 起点与终点。
    start = str(data.get("start") or "").strip()
    # ↓ 终点。
    goal = str(data.get("goal") or "").strip()
    # ↓ 避开路段（可空，空则自动选路径上最堵的一条）。
    avoid = str(data.get("avoid_edge") or "").strip()
    # ↓ 节点校验。
    if start not in NODES or goal not in NODES:
        # ↑ 400。
        return jsonify({"ok": False, "error": "bad_node", "message": "Choose a valid start and destination."}), 400
    # ↓ 起终点不能相同。
    if start == goal:
        # ↑ 400。
        return jsonify({"ok": False, "error": "same_node", "message": "Start and destination must differ."}), 400
    # ↓ 避开路段必须存在。
    if avoid and avoid not in EDGES:
        # ↑ 400。
        return jsonify({"ok": False, "error": "bad_edge", "message": "Unknown edge to avoid."}), 400
    # ↓ 当前状态。
    state = _state()
    # ↓ 拥堵映射。
    congestion = _congestion_map(state)
    # ↓ 自由流权重：全为 0，等价于“按距离和限速规划的原路线”。
    free_flow = {edge_id: 0.0 for edge_id in EDGES}
    # ↓ 原路线：司机出发前按自由流选择的路径。
    baseline = _astar_route(start, goal, free_flow, None)
    # ↓ 不可达。
    if not baseline.get("found"):
        # ↑ 提示。
        return jsonify({"ok": False, "error": "no_route", "message": "No route found between these nodes."}), 400
    # ↓ 用当前拥堵给原路线重新计时，得到“不绕行要花多久”。
    _evaluate_route(baseline, congestion)
    # ↓ 自动选择要避开的变慢路段：原路线上最堵的一条。
    avoided = avoid or _slowest_edge(baseline.get("edges", []), congestion)
    # ↓ 绕行路线：按当前拥堵重新做 A*，并排除该路段。
    detour = _astar_route(start, goal, congestion, avoided) if avoided else baseline
    # ↓ 绕行不可达时退回原路线并提示。
    if not detour.get("found"):
        # ↑ 返回不可行结构，不写历史。
        return jsonify({
            "ok": True,
            "found": False,
            "message": "Avoiding this segment disconnects the network. Try another segment.",
            "avoided_edge": avoided,
            "baseline": _route_public(baseline, congestion),
            "detour": {"found": False, "nodes": [], "edges": [], "minutes": 0, "km": 0},
        })
    # ↓ 节省分钟。
    gain = _round(baseline["minutes"] - detour["minutes"], 2)
    # ↓ 路径 JSON。
    path_json = json.dumps({
        "baseline": {"nodes": baseline["nodes"], "edges": baseline["edges"], "minutes": baseline["minutes"],
                     "km": baseline["km"]},
        "detour": {"nodes": detour["nodes"], "edges": detour["edges"], "minutes": detour["minutes"],
                   "km": detour["km"]},
    }, ensure_ascii=False)
    # ↓ 写历史。
    record_id = db.execute(
        "INSERT INTO traffic_reroutes(user_id, start_node, goal_node, avoid_edge, path_json, distance_km, eta_before_min, eta_after_min, gain_min, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], start, goal, avoided, path_json, detour["km"], baseline["minutes"], detour["minutes"], gain,
         db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("traffic.reroute", f"start={start} goal={goal} avoid={avoided} gain={gain}")
    # ↓ 被避开路段信息。
    edge = EDGES.get(avoided, {})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "found": True,
        "record_id": record_id,
        "start": {"id": start, "name_en": NODES[start]["name_en"], "name_zh": NODES[start]["name_zh"]},
        "goal": {"id": goal, "name_en": NODES[goal]["name_en"], "name_zh": NODES[goal]["name_zh"]},
        "avoided_edge": {
            "id": avoided,
            "name_en": edge.get("name_en", avoided),
            "name_zh": edge.get("name_zh", avoided),
            "congestion": _round(congestion.get(avoided, 0.0), 3),
            "level": _level_key(congestion.get(avoided, 0.0)),
        },
        "baseline": _route_public(baseline, congestion),
        "detour": _route_public(detour, congestion),
        "gain_min": gain,
        "state": _state_public(state),
    })


# ------------------------------ 路由：事件模拟 ------------------------------

@bp.post("/incident")
@login_required
def set_incident():
    """设置事件/降雨模拟，并写入一条告警。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 路段。
    edge_id = str(data.get("edge_id") or "").strip()
    # ↓ 类型。
    kind = str(data.get("type") or "accident").strip().lower()
    # ↓ 严重度。
    try:
        # ↑ 转浮点。
        severity = float(data.get("severity", 0.2))
    except Exception:
        # ↑ 非法值回退。
        severity = 0.2
    # ↓ 夹取：0.05-0.45，避免一条路段被无限叠加。
    severity = max(0.05, min(0.45, severity))
    # ↓ 降雨开关。
    rain = 1 if data.get("rain") else 0
    # ↓ 路段校验。
    if edge_id not in EDGES:
        # ↑ 400。
        return jsonify({"ok": False, "error": "bad_edge", "message": "Choose a valid segment."}), 400
    # ↓ 类型白名单。
    if kind not in ("accident", "construction", "event"):
        # ↑ 400。
        return jsonify({"ok": False, "error": "bad_type", "message": "Unknown incident type."}), 400
    # ↓ 更新状态；REPLACE 简化“有则更新、无则插入”。
    db.execute(
        "INSERT INTO traffic_state(id, rain, incident_edge, incident_type, incident_severity, updated_at) VALUES(1,?,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET rain=excluded.rain, incident_edge=excluded.incident_edge, incident_type=excluded.incident_type, incident_severity=excluded.incident_severity, updated_at=excluded.updated_at",
        (rain, edge_id, kind, severity, db.now_iso()),
    )
    # ↓ 新状态。
    state = _state()
    # ↓ 实时拥堵。
    value = _live_congestion(edge_id, state)
    # ↓ 路段名称。
    edge = EDGES[edge_id]
    # ↓ 中文类型名。
    type_zh = {"accident": "交通事故", "construction": "道路施工", "event": "大型活动"}.get(kind, "事件")
    # ↓ 英文类型名。
    type_en = {"accident": "Accident", "construction": "Roadworks", "event": "Event"}.get(kind, "Incident")
    # ↓ 写告警。
    alert_id = _add_alert(
        g.user["id"], edge_id, value, "incident",
        type_en + ": " + edge["name_en"], type_zh + "：" + edge["name_zh"],
        edge["name_en"] + " is simulated at " + str(int(round(value * 100))) + "% congestion (severity +" + str(
            int(round(severity * 100))) + ").",
        edge["name_zh"] + " 模拟拥堵达到 " + str(int(round(value * 100))) + "%（严重度 +" + str(
            int(round(severity * 100))) + "）。",
    )
    # ↓ 审计。
    db.write_audit("traffic.incident", f"edge={edge_id} type={kind} severity={severity} rain={rain}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "alert_id": alert_id,
        "state": _state_public(state),
        "edge": {"id": edge_id, "name_en": edge["name_en"], "name_zh": edge["name_zh"], "congestion": _round(value, 3),
                 "level": _level_key(value)},
    })


@bp.delete("/incident")
@login_required
def clear_incident():
    """清除事件与额外降雨，恢复正常路况。"""
    # ↓ 重置状态。
    db.execute(
        "INSERT INTO traffic_state(id, rain, incident_edge, incident_type, incident_severity, updated_at) VALUES(1,0,'','',0,?) "
        "ON CONFLICT(id) DO UPDATE SET rain=0, incident_edge='', incident_type='', incident_severity=0, updated_at=excluded.updated_at",
        (db.now_iso(),),
    )
    # ↓ 审计。
    db.write_audit("traffic.incident.clear", "reset simulation state")
    # ↓ 返回。
    return jsonify({"ok": True, "state": _state_public(_state())})


@bp.get("/incidents")
@login_required
def incident_catalog():
    """返回事件场景预设，供前端下拉框快速填充。"""
    # ↓ 返回。
    return jsonify({"ok": True, "scenarios": INCIDENT_DOC.get("scenarios", []), "current": _state_public(_state())})


# ------------------------------ 路由：告警 ------------------------------

@bp.get("/alerts")
@login_required
def list_alerts():
    """列出当前用户的告警；管理员可加 all=1 查看全部。"""
    # ↓ 管理员全量。
    if g.user["role"] == "admin" and request.args.get("all") == "1":
        # ↑ 全量查询。
        rows = db.query("SELECT * FROM traffic_alerts ORDER BY id DESC LIMIT 100")
    else:
        # ↑ 个人查询。
        rows = db.query("SELECT * FROM traffic_alerts WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_alert_public(row) for row in rows]})


@bp.delete("/alerts/<int:alert_id>")
@login_required
def delete_alert(alert_id: int):
    """删除一条告警：所有者或管理员可删除。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM traffic_alerts WHERE id = ?", (alert_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
    # ↓ 权限：本人或管理员。
    if int(row["user_id"]) != int(g.user["id"]) and g.user["role"] != "admin":
        # ↑ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Not your alert."}), 403
    # ↓ 删除。
    db.execute("DELETE FROM traffic_alerts WHERE id = ?", (alert_id,))
    # ↓ 审计。
    db.write_audit("traffic.alert.delete", f"alert={alert_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 路由：历史 ------------------------------

def _reroute_row_public(row: dict) -> dict:
    """把绕行历史行转为列表项。"""
    # ↓ 起点与终点。
    start = NODES.get(row.get("start_node") or "", {})
    # ↓ 终点。
    goal = NODES.get(row.get("goal_node") or "", {})
    # ↓ 避开路段。
    edge = EDGES.get(row.get("avoid_edge") or "", {})
    # ↑ 返回。
    return {
        "id": row["id"],
        "start_node": row.get("start_node", ""),
        "goal_node": row.get("goal_node", ""),
        "start_name_en": start.get("name_en", row.get("start_node", "")),
        "start_name_zh": start.get("name_zh", row.get("start_node", "")),
        "goal_name_en": goal.get("name_en", row.get("goal_node", "")),
        "goal_name_zh": goal.get("name_zh", row.get("goal_node", "")),
        "avoid_edge": row.get("avoid_edge", ""),
        "avoid_name_en": edge.get("name_en", row.get("avoid_edge", "")),
        "avoid_name_zh": edge.get("name_zh", row.get("avoid_edge", "")),
        "distance_km": row.get("distance_km", 0),
        "eta_before_min": row.get("eta_before_min", 0),
        "eta_after_min": row.get("eta_after_min", 0),
        "gain_min": row.get("gain_min", 0),
        "created_at": row.get("created_at", ""),
    }


@bp.get("/history")
@login_required
def history():
    """列出当前用户的绕行历史；管理员可加 all=1 查看全部。"""
    # ↓ 管理员全量。
    if g.user["role"] == "admin" and request.args.get("all") == "1":
        # ↑ 查询全部，附带用户名。
        rows = db.query(
            "SELECT r.*, u.username FROM traffic_reroutes r LEFT JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 100"
        )
    else:
        # ↑ 个人。
        rows = db.query("SELECT * FROM traffic_reroutes WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 组装。
    items = []
    # ↓ 逐行。
    for row in rows:
        # ↓ 基础字段。
        item = _reroute_row_public(row)
        # ↓ 管理员视图补充用户名。
        if row.get("username"):
            # ↑ 附加。
            item["username"] = row["username"]
        # ↑ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:record_id>")
@login_required
def history_detail(record_id: int):
    """返回一次绕行的完整路径、路段明细与对照。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM traffic_reroutes WHERE id = ?", (record_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Record not found."}), 404
    # ↓ 权限。
    if int(row["user_id"]) != int(g.user["id"]) and g.user["role"] != "admin":
        # ↑ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Not your record."}), 403
    # ↓ 解析路径 JSON。
    try:
        # ↑ 解析。
        payload = json.loads(row.get("path_json") or "{}")
    except Exception:
        # ↑ 损坏则空。
        payload = {}
    # ↓ 当前拥堵（用于给历史路径着色，说明“当时”的数值已存入历史，但展示用当前更直观）。
    congestion = _congestion_map(_state())
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "record": _reroute_row_public(row),
        "baseline": {
            "nodes": payload.get("baseline", {}).get("nodes", []),
            "edges": payload.get("baseline", {}).get("edges", []),
            "minutes": payload.get("baseline", {}).get("minutes", row.get("eta_before_min", 0)),
            "km": payload.get("baseline", {}).get("km", 0),
            "segments": _route_segments(payload.get("baseline", {}).get("edges", []), congestion),
        },
        "detour": {
            "nodes": payload.get("detour", {}).get("nodes", []),
            "edges": payload.get("detour", {}).get("edges", []),
            "minutes": payload.get("detour", {}).get("minutes", row.get("eta_after_min", 0)),
            "km": payload.get("detour", {}).get("km", row.get("distance_km", 0)),
            "segments": _route_segments(payload.get("detour", {}).get("edges", []), congestion),
        },
    })


@bp.delete("/history/<int:record_id>")
@login_required
def delete_history(record_id: int):
    """删除一条绕行历史。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM traffic_reroutes WHERE id = ?", (record_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Record not found."}), 404
    # ↓ 权限。
    if int(row["user_id"]) != int(g.user["id"]) and g.user["role"] != "admin":
        # ↑ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Not your record."}), 403
    # ↓ 删除。
    db.execute("DELETE FROM traffic_reroutes WHERE id = ?", (record_id,))
    # ↓ 审计。
    db.write_audit("traffic.history.delete", f"record={record_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 路由：统计 / 模型 / 管理 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """个人统计：预测次数、绕行次数、告警数、平均预测与最堵路段。"""
    # ↓ 预测次数。
    forecast_count = \
        db.query("SELECT COUNT(*) AS c FROM traffic_forecasts WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 绕行次数。
    reroute_count = db.query("SELECT COUNT(*) AS c FROM traffic_reroutes WHERE user_id = ?", (g.user["id"],), one=True)[
        "c"]
    # ↓ 告警数。
    alert_count = db.query("SELECT COUNT(*) AS c FROM traffic_alerts WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 平均节省分钟。
    gain_row = db.query("SELECT AVG(gain_min) AS g, SUM(gain_min) AS s FROM traffic_reroutes WHERE user_id = ?",
                        (g.user["id"],), one=True)
    # ↓ 当前状态。
    state = _state()
    # ↓ 全网预测。
    items = [_forecast_edge(edge["id"], state, 1) for edge in EDGE_LIST]
    # ↓ 平均预测。
    avg_pred = sum(item["predicted"] for item in items) / max(1, len(items))
    # ↓ 最堵前五。
    top = sorted(items, key=lambda item: item["predicted"], reverse=True)[:5]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "forecasts": forecast_count,
        "reroutes": reroute_count,
        "alerts": alert_count,
        "avg_gain_min": _round(gain_row.get("g") or 0, 2),
        "total_gain_min": _round(gain_row.get("s") or 0, 2),
        "average_pred": _round(avg_pred, 3),
        "top": [{"edge_id": item["edge_id"], "name_en": item["name_en"], "name_zh": item["name_zh"],
                 "predicted": item["predicted"], "level": item["level_pred"]} for item in top],
        "state": _state_public(state),
        "model": MODEL.get("metrics", {}),
    })


@bp.get("/model")
@login_required
def model_info():
    """返回完整模型卡片：权重、特征、指标、逐路段误差与训练数据说明。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": MODEL.get("name", "rule-based fallback"),
        "version": MODEL.get("version", "rule"),
        "algorithm": MODEL.get("algorithm", "Ridge regression with AR(3) lags"),
        "trained_at": MODEL.get("trained_at", ""),
        "alpha": MODEL.get("alpha", None),
        "samples": MODEL.get("samples", {}),
        "features": MODEL_FEATURES,
        "weights": MODEL_WEIGHTS,
        "intercept": MODEL_INTERCEPT,
        "metrics": MODEL.get("metrics", {}),
        "per_edge": MODEL.get("per_edge", []),
        "training_seconds": MODEL.get("training_seconds", 0),
        "data": MODEL.get("data", {}),
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全体用户的使用量、最堵路段与最近绕行记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↑ 403。
        return jsonify({"ok": False, "error": "forbidden"}), 403
    # ↓ 用户数。
    users = db.query("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    # ↓ 预测总数。
    forecasts = db.query("SELECT COUNT(*) AS c FROM traffic_forecasts", one=True)["c"]
    # ↓ 绕行总数。
    reroutes = db.query("SELECT COUNT(*) AS c FROM traffic_reroutes", one=True)["c"]
    # ↓ 告警总数。
    alerts = db.query("SELECT COUNT(*) AS c FROM traffic_alerts", one=True)["c"]
    # ↓ 按用户统计。
    by_user = db.query(
        "SELECT u.username, COUNT(r.id) AS c, COALESCE(SUM(r.gain_min),0) AS gain FROM users u LEFT JOIN traffic_reroutes r ON r.user_id = u.id GROUP BY u.id ORDER BY c DESC LIMIT 10"
    )
    # ↓ 最近绕行。
    recent = db.query(
        "SELECT r.id, r.start_node, r.goal_node, r.avoid_edge, r.gain_min, r.created_at, u.username FROM traffic_reroutes r LEFT JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 15"
    )
    # ↓ 当前最堵路段。
    state = _state()
    # ↓ 全网。
    items = [_forecast_edge(edge["id"], state, 1) for edge in EDGE_LIST]
    # ↓ 排序。
    top = sorted(items, key=lambda item: item["predicted"], reverse=True)[:8]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "users": users,
        "forecasts": forecasts,
        "reroutes": reroutes,
        "alerts": alerts,
        "by_user": by_user,
        "recent": [{
            "id": row["id"],
            "start": NODES.get(row["start_node"], {}).get("name_en", row["start_node"]),
            "goal": NODES.get(row["goal_node"], {}).get("name_en", row["goal_node"]),
            "avoid": EDGES.get(row["avoid_edge"], {}).get("name_en", row["avoid_edge"]),
            "gain_min": row["gain_min"],
            "created_at": row["created_at"],
            "username": row.get("username", ""),
        } for row in recent],
        "top": [{"edge_id": item["edge_id"], "name_en": item["name_en"], "name_zh": item["name_zh"],
                 "predicted": item["predicted"], "level": item["level_pred"]} for item in top],
        "model": {"name": MODEL.get("name", "rule"), "metrics": MODEL.get("metrics", {})},
    })


@bp.get("/corpus")
@login_required
def corpus():
    """返回方法说明语料；可用 q 做大小写不敏感的关键词过滤。"""
    # ↓ 查询词。
    query = str(request.args.get("q") or "").strip().lower()
    # ↓ 文档。
    docs = CORPUS.get("documents", [])
    # ↓ 有关键词则过滤标题、正文与标签。
    if query:
        # ↑ 过滤。
        docs = [
            doc for doc in docs
            if query in (doc.get("title_en", "") + doc.get("title_zh", "") + doc.get("text_en", "") + doc.get("text_zh",
                                                                                                              "") + " ".join(
                doc.get("tags", []))).lower()
        ]
    # ↓ 返回。
    return jsonify({"ok": True, "items": docs})


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
