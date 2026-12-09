# -*- coding: utf-8 -*-
"""domain/engine.py —— 智能交通拥堵预测与诱导：自回归预测 + Dijkstra 诱导 + 异常检测。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 自回归（AR）时间序列预测：用前 3 个 10 分钟速度点作特征训练线性回归，递推预测未来 6 个时段；
2. Dijkstra 最短路：把路段通行时间作为边权，分别用“当前速度”和“预测速度”求最快路线，
   两者的差值就是“诱导收益”；
3. Z-Score 异常检测：对每条路段的历史速度序列做标准化，|z| ≥ 2.5 的点判为异常（事故/施工）；
4. 移动平均：对速度序列做平滑，抑制单点噪声，让拥堵曲线与告警更稳定。

设计原则：
- 离线：12 节点 / 20 边的杭州路网与每条边 48 个历史速度点全部内置（固定种子确定性生成）；
- 可解释：每条预测都返回 R² 与残差标准差，每条路线都返回分段明细与总时长；
- 双语：所有文案成对输出 *_en / *_zh。
"""

# 标准库
import math  # 开方与四舍五入
import random  # 固定种子生成历史速度（确定性）
from datetime import datetime  # 审计时间

# Flask
from flask import Blueprint, request, jsonify, current_app  # 蓝图与请求

# 复用公共算法库（只读）
from core.ai_logic import ar_forecast, moving_average, zscore_anomalies, dijkstra  # AR 预测 / 移动平均 / 异常 / 最短路

# 蓝图：挂到 /api 下，真实路径 /api/engine/...
bp = Blueprint("traffic_forecast_engine", __name__)

# 历史序列参数：48 个点、间隔 10 分钟，从 07:00 开始，覆盖早高峰到午后。
INTERVAL_MIN = 10  # 每个点 10 分钟
SERIES_LEN = 48  # 48 个观测点（8 小时）
START_HOUR = 7  # 序列起点小时（07:00）
FORECAST_STEPS = 6  # 预测未来 6 个时段（1 小时）

# ---------------------------------------------------------------------------
# 一、12 节点路网（杭州主城 + 滨江 + 萧山 + 机场）
# ---------------------------------------------------------------------------
NODES = [
    {"id": "n1", "en": "West Lake", "zh": "西湖", "lat": 30.2400, "lon": 120.1400, "kind": "scenic"},
    {"id": "n2", "en": "Wulin Square", "zh": "武林广场", "lat": 30.2740, "lon": 120.1600, "kind": "cbd"},
    {"id": "n3", "en": "Gongshu", "zh": "拱墅", "lat": 30.3100, "lon": 120.1300, "kind": "district"},
    {"id": "n4", "en": "Chengbei", "zh": "城北", "lat": 30.3350, "lon": 120.1700, "kind": "district"},
    {"id": "n5", "en": "Xixi", "zh": "西溪", "lat": 30.2700, "lon": 120.0700, "kind": "scenic"},
    {"id": "n6", "en": "Qianjiang New City", "zh": "钱江新城", "lat": 30.2450, "lon": 120.2100, "kind": "cbd"},
    {"id": "n7", "en": "Binjiang", "zh": "滨江", "lat": 30.2050, "lon": 120.1900, "kind": "district"},
    {"id": "n8", "en": "Liuhe Pagoda", "zh": "六和塔", "lat": 30.2000, "lon": 120.1300, "kind": "scenic"},
    {"id": "n9", "en": "Zhijiang", "zh": "之江", "lat": 30.1650, "lon": 120.1100, "kind": "district"},
    {"id": "n10", "en": "Xiaoshan", "zh": "萧山", "lat": 30.1700, "lon": 120.2700, "kind": "district"},
    {"id": "n11", "en": "Jiubao", "zh": "九堡", "lat": 30.2900, "lon": 120.2800, "kind": "district"},
    {"id": "n12", "en": "Xiaoshan Airport", "zh": "萧山机场", "lat": 30.2300, "lon": 120.4300, "kind": "airport"},
]
NODE_INDEX = {n["id"]: n for n in NODES}  # id 索引

# 20 条边：id、起终点、中英名、里程 km、限速 km/h、车道数、早高峰拥堵系数（用于生成历史序列）
EDGES = [
    {"id": "E01", "from": "n2", "to": "n1", "en": "Huancheng West Road", "zh": "环城西路", "km": 2.4, "limit": 40,
     "lanes": 4, "peak": 0.62},
    {"id": "E02", "from": "n1", "to": "n8", "en": "Nanshan Road", "zh": "南山路", "km": 4.6, "limit": 40, "lanes": 4,
     "peak": 0.58},
    {"id": "E03", "from": "n8", "to": "n9", "en": "Zhijiang Road", "zh": "之江路", "km": 5.2, "limit": 50, "lanes": 4,
     "peak": 0.45},
    {"id": "E04", "from": "n2", "to": "n3", "en": "Zhonghe Elevated North", "zh": "中河高架北段", "km": 3.4,
     "limit": 60, "lanes": 6, "peak": 0.72},
    {"id": "E05", "from": "n3", "to": "n4", "en": "Shangtang Elevated", "zh": "上塘高架", "km": 4.2, "limit": 70,
     "lanes": 6, "peak": 0.66},
    {"id": "E06", "from": "n3", "to": "n5", "en": "Wenyi West Road", "zh": "文一西路", "km": 5.6, "limit": 60,
     "lanes": 6, "peak": 0.54},
    {"id": "E07", "from": "n5", "to": "n9", "en": "Zizhi Tunnel", "zh": "紫之隧道", "km": 7.8, "limit": 80, "lanes": 6,
     "peak": 0.38},
    {"id": "E08", "from": "n2", "to": "n6", "en": "Zhonghe Elevated South", "zh": "中河高架南段", "km": 6.1,
     "limit": 60, "lanes": 6, "peak": 0.74},
    {"id": "E09", "from": "n6", "to": "n7", "en": "Qingchun Tunnel", "zh": "庆春隧道", "km": 3.6, "limit": 60,
     "lanes": 4, "peak": 0.68},
    {"id": "E10", "from": "n7", "to": "n10", "en": "Jiangnan Avenue", "zh": "江南大道", "km": 8.2, "limit": 60,
     "lanes": 6, "peak": 0.52},
    {"id": "E11", "from": "n7", "to": "n8", "en": "Qianjiang First Bridge", "zh": "钱江一桥", "km": 4.4, "limit": 50,
     "lanes": 4, "peak": 0.6},
    {"id": "E12", "from": "n6", "to": "n11", "en": "Genshan East Road", "zh": "艮山东路", "km": 7.1, "limit": 60,
     "lanes": 6, "peak": 0.56},
    {"id": "E13", "from": "n4", "to": "n11", "en": "Desheng Expressway", "zh": "德胜快速路", "km": 6.6, "limit": 80,
     "lanes": 6, "peak": 0.48},
    {"id": "E14", "from": "n3", "to": "n6", "en": "Qiutao Road", "zh": "秋涛路", "km": 5.9, "limit": 50, "lanes": 4,
     "peak": 0.63},
    {"id": "E15", "from": "n9", "to": "n7", "en": "Zhijiang Bridge", "zh": "之江大桥", "km": 6.9, "limit": 80,
     "lanes": 6, "peak": 0.4},
    {"id": "E16", "from": "n10", "to": "n12", "en": "Airport Expressway", "zh": "机场高速", "km": 18.0, "limit": 100,
     "lanes": 6, "peak": 0.35},
    {"id": "E17", "from": "n11", "to": "n12", "en": "East Ring Road", "zh": "绕城东段", "km": 14.5, "limit": 100,
     "lanes": 6, "peak": 0.42},
    {"id": "E18", "from": "n1", "to": "n9", "en": "Hupao Road", "zh": "虎跑路", "km": 6.5, "limit": 40, "lanes": 2,
     "peak": 0.55},
    {"id": "E19", "from": "n2", "to": "n8", "en": "Shuguang Road", "zh": "曙光路", "km": 3.8, "limit": 40, "lanes": 4,
     "peak": 0.5},
    {"id": "E20", "from": "n11", "to": "n10", "en": "Tongcheng Avenue", "zh": "通城大道", "km": 7.5, "limit": 60,
     "lanes": 6, "peak": 0.47},
]
EDGE_INDEX = {e["id"]: e for e in EDGES}  # id 索引

# 每条路段午后高峰的相位偏移（小时）：不同道路的拥堵峰值并不同步，
# 这直接决定了自回归预测的“斜率”不同，从而让诱导路线可能优于当前路线。
PHASE = {
    "E01": 0.5, "E02": 0.3, "E03": -0.4, "E04": 0.6, "E05": 0.2,
    "E06": -0.2, "E07": -0.6, "E08": 0.7, "E09": 0.4, "E10": 0.1,
    "E11": -0.3, "E12": 0.0, "E13": -0.5, "E14": 0.5, "E15": -0.2,
    "E16": 0.3, "E17": -0.1, "E18": -0.5, "E19": 0.2, "E20": 0.0,
}
for _edge in EDGES:  # 写入相位
    _edge["phase"] = PHASE.get(_edge["id"], 0.0)  # 缺省 0


# ---------------------------------------------------------------------------
# 二、历史速度序列（每条边 48 个点，固定种子确定性生成）
# ---------------------------------------------------------------------------


def _build_series(edge):
    """为一条路段生成 48 个历史平均速度点。

    形状设计（贴近真实早高峰）：
      - 07:00 起速度较高，08:00~09:00 因通勤快速下降，10:00 后回升，午后平稳；
      - 叠加与路段相关的正弦波动与小幅噪声；
      - 用固定种子（由边 id 推导），因此任何机器、任何次运行结果一致。
    """
    rnd = random.Random(sum(ord(c) for c in edge["id"]) * 97 + edge["lanes"])  # 固定种子
    series = []  # 结果
    for index in range(SERIES_LEN):  # 48 个点
        hour = START_HOUR + index * INTERVAL_MIN / 60.0  # 该点的时刻（小时）
        morning = math.exp(-((hour - 8.4) ** 2) / (2 * 0.8 ** 2))  # 早高峰高斯核（窄、陡）
        afternoon = math.exp(-((hour - (15.4 + edge["phase"])) ** 2) / (2 * 1.6 ** 2))  # 午后高峰（按路段相位偏移）
        dip = edge["peak"] * min(1.25, morning + 0.95 * afternoon)  # 该路段的拥堵深度
        ratio = max(0.12, min(1.0, 1.0 - dip))  # 速度占限速的比例
        noise = rnd.uniform(-0.03, 0.03)  # 小幅噪声
        speed = edge["limit"] * max(0.12, min(1.02, ratio + noise))  # 实际速度
        series.append(round(speed, 1))  # 记录（保留 1 位小数）
    return series  # 返回 48 个点


for _edge in EDGES:  # 为每条边补充派生字段
    _edge["series"] = _build_series(_edge)  # 历史速度序列
    _edge["mean_speed"] = round(sum(_edge["series"]) / len(_edge["series"]), 1)  # 平均速度（用于表头）
    _edge["series_labels"] = ["%02d:%02d" % (START_HOUR + i * INTERVAL_MIN // 60, (i * INTERVAL_MIN) % 60) for i in
                              range(SERIES_LEN)]  # 时间标签
EDGE_BY_PAIR = {}  # 端点对 -> 边（无向图两条方向都要）
for _edge in EDGES:  # 遍历
    EDGE_BY_PAIR[(_edge["from"], _edge["to"])] = _edge["id"]  # 正向
    EDGE_BY_PAIR[(_edge["to"], _edge["from"])] = _edge["id"]  # 反向（道路双向通行）

# ---------------------------------------------------------------------------
# 三、状态：事故封锁与管理员可调参数（存 SQLite 的 kv 表）
# ---------------------------------------------------------------------------
STATE_KEY = "traffic_state"  # kv 键名


def load_state():
    """读取运行期状态（事故封锁 + 路网参数）；首次访问时初始化为空。"""
    store = current_app.extensions["store"]  # 仓库
    state = store.get_kv(STATE_KEY, None)  # 读取
    if not isinstance(state, dict):  # 不存在或损坏
        state = {"incidents": {}, "params": {}}  # 初始化结构
        store.set_kv(STATE_KEY, state)  # 写回
    state.setdefault("incidents", {})  # 兼容旧结构
    state.setdefault("params", {})  # 兼容旧结构
    return state  # 返回


def save_state(state):
    """把状态写回 kv 表（事故注入、参数调整都会调用）。"""
    current_app.extensions["store"].set_kv(STATE_KEY, state)  # upsert
    return state  # 返回


def edge_params(edge_id, state):
    """取路段的有效参数：管理员改过的限速/车道优先，否则用内置值。"""
    edge = EDGE_INDEX[edge_id]  # 边定义
    override = state.get("params", {}).get(edge_id) or {}  # 管理员覆盖
    limit = float(override.get("limit") or edge["limit"])  # 限速
    lanes = int(override.get("lanes") or edge["lanes"])  # 车道
    return {"limit": limit, "lanes": lanes, "km": edge["km"]}  # 返回


def edge_closed(edge_id, state):
    """该路段是否被事故封锁。"""
    incident = state.get("incidents", {}).get(edge_id)  # 查事故记录
    return bool(incident and incident.get("closed"))  # 是否封锁


# ---------------------------------------------------------------------------
# 四、预测：自回归 + 移动平均 + 拥堵指数
# ---------------------------------------------------------------------------


def congestion_index(speed, limit):
    """由速度与限速计算拥堵指数（0~100）：速度越低越拥堵。

    采用非线性映射：ratio = speed/limit，指数 = (1 - ratio)^1.15 × 118，
    指数 > 80 视为严重拥堵，视觉上比线性更符合“堵到一定程度就几乎不动”的体验。
    """
    if limit <= 0:  # 防止除零
        return 0  # 返回 0
    ratio = max(0.0, min(1.0, float(speed) / float(limit)))  # 速度比
    index = (1.0 - ratio) ** 1.15 * 118.0  # 非线性映射
    return int(max(0, min(100, round(index))))  # 夹到 0~100


def level_of(index):
    """拥堵指数 → 双语等级。"""
    if index >= 80:  # 严重
        return ("Severe", "严重拥堵")
    if index >= 60:  # 拥堵
        return ("Heavy", "拥堵")
    if index >= 35:  # 缓行
        return ("Slow", "缓行")
    return ("Smooth", "畅通")  # 畅通


def forecast_edge(edge_id, state):
    """对一条路段做 AR 预测，返回未来 6 个时段的速度、指数与模型指标。"""
    edge = EDGE_INDEX.get(edge_id)  # 边定义
    if edge is None:  # 不存在
        return None  # 返回空
    params = edge_params(edge_id, state)  # 有效参数
    series = list(edge["series"])  # 历史序列（拷贝）
    model = ar_forecast(series, lags=3, steps=FORECAST_STEPS)  # AR(3) 预测
    smooth = moving_average(series, window=3)  # 移动平均平滑
    forecast = [round(max(2.0, min(params["limit"] * 1.02, v)), 1) for v in model["forecast"]]  # 夹到合理区间
    current = series[-1]  # 当前（最后一个观测）
    predicted_avg = round(sum(forecast) / len(forecast), 1)  # 未来 1 小时平均速度
    anomalies = zscore_anomalies(series, threshold=2.5)  # 异常点检测
    labels = []  # 预测时间标签
    for i in range(FORECAST_STEPS):  # 生成未来 6 个时刻
        minute = (START_HOUR * 60 + (len(series) + i) * INTERVAL_MIN) % (24 * 60)  # 分钟数
        labels.append("%02d:%02d" % (minute // 60, minute % 60))  # 格式化
    index_now = congestion_index(current, params["limit"])  # 当前拥堵指数
    index_next = congestion_index(predicted_avg, params["limit"])  # 未来拥堵指数
    level_now = level_of(index_now)  # 当前等级
    level_next = level_of(index_next)  # 未来等级
    return {
        "id": edge_id,  # 路段 id
        "en": edge["en"], "zh": edge["zh"],  # 名称
        "from": edge["from"], "to": edge["to"],  # 端点
        "km": edge["km"], "limit": params["limit"], "lanes": params["lanes"],  # 参数
        "current": current,  # 当前速度
        "predicted": predicted_avg,  # 预测平均速度
        "forecast": forecast,  # 6 个预测点
        "labels": labels,  # 预测时间标签
        "index_now": index_now, "index_next": index_next,  # 拥堵指数
        "level_now_en": level_now[0], "level_now_zh": level_now[1],  # 当前等级
        "level_next_en": level_next[0], "level_next_zh": level_next[1],  # 预测等级
        "r2": model["r2"],  # AR 模型 R²
        "residual_std": model["residual_std"],  # 残差标准差
        "coef": model["coef"],  # 回归系数（3 个滞后）
        "smooth": smooth[-12:],  # 最近 12 个平滑点（画图用）
        "anomalies": [{"index": a[0], "value": a[1], "z": a[2]} for a in anomalies[-4:]],  # 最近异常点
        "closed": edge_closed(edge_id, state),  # 是否封锁
        "trend": round(predicted_avg - current, 1),  # 速度变化（正=变快）
    }


def forecast_all(state):
    """对所有路段做预测，按预测拥堵指数从高到低排序。"""
    items = [forecast_edge(e["id"], state) for e in EDGES]  # 逐条预测
    items.sort(key=lambda it: -it["index_next"])  # 拥堵优先
    return items  # 返回


def build_alerts(items, state):
    """由预测结果 + 事故 + 异常点生成推送式告警列表。"""
    alerts = []  # 结果
    for it in items:  # 遍历路段预测
        if it["closed"]:  # 事故封锁
            alerts.append({
                "kind": "incident", "severity": 3,  # 类型与严重度
                "edge": it["id"],  # 路段
                "en": "%s is closed by an incident — reroute now." % it["en"],  # 英文
                "zh": "%s 因事故封锁，请立即绕行。" % it["zh"],  # 中文
            })
        if it["index_next"] >= 72:  # 严重拥堵
            alerts.append({
                "kind": "congestion", "severity": 2,  # 类型
                "edge": it["id"],  # 路段
                "en": "%s will be severely congested in the next hour (index %d)." % (it["en"], it["index_next"]),  # 英文
                "zh": "%s 未来一小时将严重拥堵（指数 %d）。" % (it["zh"], it["index_next"]),  # 中文
            })
        elif it["index_next"] >= 55:  # 拥堵
            alerts.append({
                "kind": "congestion", "severity": 1,  # 类型
                "edge": it["id"],  # 路段
                "en": "%s is getting busy (index %d)." % (it["en"], it["index_next"]),  # 英文
                "zh": "%s 开始拥堵（指数 %d）。" % (it["zh"], it["index_next"]),  # 中文
            })
        if it["anomalies"]:  # 速度异常（事故/施工）
            last = it["anomalies"][-1]  # 取最近一个
            alerts.append({
                "kind": "anomaly", "severity": 2,  # 类型
                "edge": it["id"],  # 路段
                "en": "Speed anomaly on %s: z = %.2f (%.1f km/h)." % (it["en"], last["z"], last["value"]),  # 英文
                "zh": "%s 检测到速度异常：z = %.2f（%.1f km/h）。" % (it["zh"], last["z"], last["value"]),  # 中文
            })
    alerts.sort(key=lambda a: -a["severity"])  # 严重度高的在前
    return alerts[:14]  # 最多 14 条


# ---------------------------------------------------------------------------
# 五、路线诱导：Dijkstra（当前速度 vs 预测速度）
# ---------------------------------------------------------------------------


def _build_graph(speed_map, avoid):
    """按速度表构造邻接表：边权是通行时间（分钟），被封锁/避让的边直接剔除。"""
    graph = {n["id"]: [] for n in NODES}  # 初始化空邻接表
    for edge in EDGES:  # 遍历路段
        eid = edge["id"]  # 边 id
        if eid in avoid:  # 需要避让
            continue  # 跳过
        speed = speed_map.get(eid)  # 该边速度
        if speed is None or speed <= 0:  # 无速度（已封锁）
            continue  # 跳过
        minutes = edge["km"] / speed * 60.0  # 通行时间（分钟）
        graph[edge["from"]].append((edge["to"], minutes))  # 正向
        graph[edge["to"]].append((edge["from"], minutes))  # 反向（双向通行）
    return graph  # 返回邻接表


def _speed_maps(items, state):
    """从预测结果生成两张速度表：current（现在）与 predicted（未来一小时平均）。"""
    current, predicted, closed = {}, {}, set()  # 三个容器
    for it in items:  # 遍历预测
        if it["closed"]:  # 事故封锁
            closed.add(it["id"])  # 记录
            continue  # 不参与通行
        current[it["id"]] = it["current"]  # 当前速度
        predicted[it["id"]] = it["predicted"]  # 预测速度
    return current, predicted, closed  # 返回


def _path_minutes(path, speed_map):
    """计算一条路径的总时间、总里程与分段明细。"""
    legs = []  # 分段
    total_min = 0.0  # 总分钟
    total_km = 0.0  # 总公里
    for i in range(len(path) - 1):  # 相邻节点
        a, b = path[i], path[i + 1]  # 端点
        eid = EDGE_BY_PAIR.get((a, b))  # 找到对应的边
        if eid is None:  # 理论上不会发生
            continue  # 跳过
        edge = EDGE_INDEX[eid]  # 边定义
        speed = speed_map.get(eid) or edge["limit"]  # 速度（缺省用限速）
        minutes = edge["km"] / speed * 60.0  # 该段耗时
        total_min += minutes  # 累加
        total_km += edge["km"]  # 累加
        legs.append({
            "edge": eid,  # 路段 id
            "en": edge["en"], "zh": edge["zh"],  # 名称
            "from": a, "to": b,  # 端点
            "km": edge["km"],  # 里程
            "speed": round(speed, 1),  # 速度
            "minutes": round(minutes, 1),  # 耗时
            "index": congestion_index(speed, edge["limit"]),  # 拥堵指数
        })
    return {"legs": legs, "minutes": round(total_min, 1), "km": round(total_km, 1)}  # 返回


def route_between(source, target, speed_map, avoid):
    """用 Dijkstra 求 source → target 的最快路径，返回路径、时长与明细。"""
    graph = _build_graph(speed_map, avoid)  # 邻接表
    result = dijkstra(graph, source)  # 单源最短路
    if result["dist"].get(target, float("inf")) == float("inf"):  # 不可达
        return {"path": [], "minutes": None, "km": 0, "legs": [], "reachable": False}  # 返回不可达
    path = [target]  # 回溯路径
    while path[-1] != source:  # 直到起点
        previous = result["prev"].get(path[-1])  # 前驱
        if previous is None:  # 断链保护
            return {"path": [], "minutes": None, "km": 0, "legs": [], "reachable": False}  # 返回不可达
        path.append(previous)  # 加入
    path.reverse()  # 反转成起点→终点
    detail = _path_minutes(path, speed_map)  # 计算明细
    detail["path"] = path  # 附带路径
    detail["reachable"] = True  # 可达
    return detail  # 返回


def compare_routes(source, target, items, state, avoid=None):
    """对比“当前速度最快路线”与“预测速度最快路线”，给出诱导收益。"""
    current_map, predicted_map, closed = _speed_maps(items, state)  # 两张速度表
    avoid_set = set(avoid or []) | closed  # 避让集合 = 用户避让 + 事故封锁
    now = route_between(source, target, current_map, avoid_set)  # 当前最快
    future = route_between(source, target, predicted_map, avoid_set)  # 预测最快
    gain = None  # 诱导收益
    if now["minutes"] is not None and future["minutes"] is not None:  # 都可通行
        gain = round(now["minutes"] - future["minutes"], 1)  # 收益 = 现在用时 - 预测路线用时
    same = now["path"] == future["path"]  # 两条路线是否相同
    return {
        "now": now,  # 当前方案
        "future": future,  # 诱导方案
        "gain_minutes": gain,  # 收益（分钟）
        "same_route": same,  # 是否同一条
        "avoid": sorted(avoid_set),  # 实际避让的路段
        "reachable": bool(now["reachable"] and future["reachable"]),  # 是否都可达
    }  # 返回


# ---------------------------------------------------------------------------
# 六、主入口与路由
# ---------------------------------------------------------------------------


def _store():
    """取共享数据仓库。"""
    return current_app.extensions["store"]  # Store 实例


def _current_user():
    """解析当前用户（Bearer 或 Cookie）。"""
    header = request.headers.get("Authorization", "")  # 请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 令牌
    return _store().get_session_user(token) if token else None  # 查询会话


def _valid_node(node_id):
    """校验节点 id 是否合法。"""
    return node_id in NODE_INDEX  # 布尔


@bp.get("/engine/network")
def network():
    """返回路网（节点、边、参数、事故状态）与拥堵快照，供地图绘制。"""
    state = load_state()  # 状态
    items = forecast_all(state)  # 预测
    lookup = {it["id"]: it for it in items}  # id 索引
    edges = []  # 输出边
    for edge in EDGES:  # 遍历
        item = lookup[edge["id"]]  # 对应预测
        edges.append({
            "id": edge["id"], "from": edge["from"], "to": edge["to"],  # 拓扑
            "en": edge["en"], "zh": edge["zh"],  # 名称
            "km": edge["km"], "limit": item["limit"], "lanes": item["lanes"],  # 参数
            "series": edge["series"],  # 历史序列（48 点）
            "labels": edge["series_labels"],  # 时间标签
            "current": item["current"], "predicted": item["predicted"],  # 速度
            "index_now": item["index_now"], "index_next": item["index_next"],  # 指数
            "level_en": item["level_next_en"], "level_zh": item["level_next_zh"],  # 等级
            "closed": item["closed"],  # 是否封锁
            "anomalies": item["anomalies"],  # 异常点
            "r2": item["r2"],  # 模型 R²
        })
    return jsonify({"ok": True, "data": {  # 统一响应
        "nodes": NODES,  # 节点
        "edges": edges,  # 边
        "state": state,  # 事故与参数覆盖
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
        "interval_min": INTERVAL_MIN,  # 采样间隔
        "series_len": SERIES_LEN,  # 序列长度
    }})


@bp.post("/engine/forecast")
def forecast():
    """预测未来一小时：返回全部路段（或指定路段）的 AR 预测与告警。"""
    data = request.get_json(silent=True) or {}  # 请求体
    state = load_state()  # 状态
    edge_id = data.get("edge") or request.args.get("edge")  # 可选：单条边
    if edge_id:  # 单条
        item = forecast_edge(edge_id, state)  # 预测
        if item is None:  # 非法
            return jsonify({"ok": False, "error": "unknown edge"}), 404  # 404
        return jsonify(
            {"ok": True, "data": {"edge": item, "steps": FORECAST_STEPS, "interval_min": INTERVAL_MIN}})  # 返回
    items = forecast_all(state)  # 全部
    alerts = build_alerts(items, state)  # 告警
    return jsonify({"ok": True, "data": {  # 返回
        "edges": items,  # 预测结果
        "alerts": alerts,  # 告警流
        "steps": FORECAST_STEPS,  # 预测步数
        "interval_min": INTERVAL_MIN,  # 间隔
        "summary_en": "%d of %d links will exceed index 60 within the next hour." % (
            len([i for i in items if i["index_next"] >= 60]), len(items)),  # 英文摘要
        "summary_zh": "未来一小时有 %d / %d 条路段拥堵指数将超过 60。" % (
            len([i for i in items if i["index_next"] >= 60]), len(items)),  # 中文摘要
    }})


@bp.post("/engine/route")
def route():
    """计算当前最快路线与预测后的诱导路线，并保存历史。"""
    data = request.get_json(silent=True) or {}  # 请求体
    source = data.get("from") or "n1"  # 起点
    target = data.get("to") or "n12"  # 终点
    if not _valid_node(source) or not _valid_node(target):  # 校验
        return jsonify({"ok": False, "error": "unknown node id"}), 400  # 400
    if source == target:  # 起终点相同
        return jsonify({"ok": False, "error": "origin and destination must differ"}), 400  # 400
    avoid = [e for e in (data.get("avoid") or []) if e in EDGE_INDEX]  # 合法避让
    state = load_state()  # 状态
    items = forecast_all(state)  # 预测
    comparison = compare_routes(source, target, items, state, avoid)  # 对比
    if not comparison["reachable"]:  # 不可达
        return jsonify({"ok": False, "error": "no route available (all links closed)"}), 409  # 409
    now, future = comparison["now"], comparison["future"]  # 取两个方案
    summary_en = "Now %.1f min via %s; with the forecast %.1f min via %s." % (
        now["minutes"], EDGE_INDEX[now["legs"][0]["edge"]]["en"] if now["legs"] else "-",
        future["minutes"], EDGE_INDEX[future["legs"][0]["edge"]]["en"] if future["legs"] else "-")  # 英文摘要
    summary_zh = "当前 %.1f 分钟（%s 起步）；按预测诱导 %.1f 分钟（%s 起步）。" % (
        now["minutes"], now["legs"][0]["zh"] if now["legs"] else "-",
        future["minutes"], future["legs"][0]["zh"] if future["legs"] else "-")  # 中文摘要
    result = {
        "from": source, "to": target,  # 起终点
        "from_en": NODE_INDEX[source]["en"], "from_zh": NODE_INDEX[source]["zh"],  # 起点名
        "to_en": NODE_INDEX[target]["en"], "to_zh": NODE_INDEX[target]["zh"],  # 终点名
        "comparison": comparison,  # 对比结果
        "summary_en": summary_en, "summary_zh": summary_zh,  # 摘要
        "alerts": build_alerts(items, state)[:6],  # 相关告警
        "node_labels": {n["id"]: {"en": n["en"], "zh": n["zh"]} for n in NODES},  # 节点名（前端画路径）
    }
    user = _current_user()  # 当前用户
    if user:  # 登录用户记录
        _store().add_record(user["id"], "route_query", {
            "from": source, "to": target,  # 起终点
            "now_minutes": now["minutes"], "future_minutes": future["minutes"],  # 两个时长
            "gain": comparison["gain_minutes"],  # 收益
            "summary_en": summary_en, "summary_zh": summary_zh,  # 摘要
        })
        _store().log(user["username"], "traffic_route",
                     {"from": source, "to": target, "gain": comparison["gain_minutes"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/incident")
def incident():
    """注入 / 解除事故（封锁某条边），返回最新的路网影响与告警。"""
    data = request.get_json(silent=True) or {}  # 请求体
    edge_id = data.get("edge") or ""  # 路段
    action = (data.get("action") or "close").lower()  # 动作
    if edge_id not in EDGE_INDEX:  # 校验
        return jsonify({"ok": False, "error": "unknown edge"}), 404  # 404
    state = load_state()  # 状态
    incidents = state.setdefault("incidents", {})  # 事故表
    if action == "close":  # 注入
        incidents[edge_id] = {
            "closed": True,  # 封锁
            "severity": (data.get("severity") or "major"),  # 严重度
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 注入时间
        }
    else:  # 解除
        incidents.pop(edge_id, None)  # 删除记录
    save_state(state)  # 持久化
    items = forecast_all(state)  # 重新预测
    alerts = build_alerts(items, state)  # 重新生成告警
    node_name = NODE_INDEX[EDGE_INDEX[edge_id]["from"]]["en"]  # 用起点名做提示
    user = _current_user()  # 当前用户
    if user:  # 记录
        _store().add_record(user["id"], "incident",
                            {"edge": edge_id, "action": action, "severity": data.get("severity") or "major"})  # 历史
        _store().log(user["username"], "traffic_incident", {"edge": edge_id, "action": action})  # 审计
    return jsonify({"ok": True, "data": {  # 返回
        "edge": edge_id,  # 路段
        "action": action,  # 动作
        "closed": edge_id in incidents,  # 当前是否封锁
        "alerts": alerts,  # 最新告警
        "nodes_hint_en": "Incident near %s affects %d links." % (node_name, len(incidents)),  # 英文提示
        "nodes_hint_zh": "事故发生在 %s 附近，当前共 %d 条路段受影响。" % (
            NODE_INDEX[EDGE_INDEX[edge_id]["from"]]["zh"], len(incidents)),  # 中文提示
        "state": state,  # 最新状态
    }})


@bp.patch("/engine/params")
def update_params():
    """管理员调整路段参数（限速 / 车道）；普通用户返回 403。"""
    user = _current_user()  # 当前用户
    if user is None:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    if user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 请求体
    edge_id = data.get("edge") or ""  # 路段
    if edge_id not in EDGE_INDEX:  # 校验
        return jsonify({"ok": False, "error": "unknown edge"}), 404  # 404
    limit = data.get("limit")  # 新限速
    lanes = data.get("lanes")  # 新车道
    if limit is not None:  # 校验限速
        try:
            limit = float(limit)  # 转数字
        except (TypeError, ValueError):  # 非法
            return jsonify({"ok": False, "error": "limit must be a number"}), 400  # 400
        if limit < 10 or limit > 140:  # 范围
            return jsonify({"ok": False, "error": "limit must be 10-140 km/h"}), 400  # 400
    if lanes is not None:  # 校验车道
        try:
            lanes = int(lanes)  # 转整数
        except (TypeError, ValueError):  # 非法
            return jsonify({"ok": False, "error": "lanes must be an integer"}), 400  # 400
        if lanes < 1 or lanes > 10:  # 范围
            return jsonify({"ok": False, "error": "lanes must be 1-10"}), 400  # 400
    state = load_state()  # 状态
    params = state.setdefault("params", {})  # 参数表
    entry = params.setdefault(edge_id, {})  # 该路段条目
    if limit is not None:  # 写限速
        entry["limit"] = limit  # 写入
    if lanes is not None:  # 写车道
        entry["lanes"] = lanes  # 写入
    save_state(state)  # 持久化
    _store().log(user["username"], "traffic_params", {"edge": edge_id, "limit": limit, "lanes": lanes})  # 审计
    return jsonify({"ok": True, "data": {"edge": edge_id, "params": edge_params(edge_id, state), "state": state}})  # 返回


@bp.get("/engine/history")
def history():
    """返回当前用户的路线查询与事故注入历史。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"routes": [], "incidents": [], "guest": True}})  # 空
    routes = _store().list_records(user_id=user["id"], kind="route_query", limit=20)  # 路线
    incidents = _store().list_records(user_id=user["id"], kind="incident", limit=20)  # 事故
    return jsonify({"ok": True, "data": {  # 返回
        "routes": [{"id": r["id"], "at": r["created_at"], **(r.get("payload") or {})} for r in routes],  # 展开
        "incidents": [{"id": r["id"], "at": r["created_at"], **(r.get("payload") or {})} for r in incidents],  # 展开
        "guest": False,  # 非游客
    }})


@bp.get("/engine/options")
def options():
    """表单初始化数据：节点、边、参数（供前端下拉框与表格使用）。"""
    state = load_state()  # 状态
    return jsonify({"ok": True, "data": {  # 返回
        "nodes": [{"id": n["id"], "en": n["en"], "zh": n["zh"], "kind": n["kind"], "lat": n["lat"], "lon": n["lon"]} for
                  n in NODES],  # 节点
        "edges": [{"id": e["id"], "en": e["en"], "zh": e["zh"], "from": e["from"], "to": e["to"], "km": e["km"],
                   "limit": edge_params(e["id"], state)["limit"], "lanes": edge_params(e["id"], state)["lanes"],
                   "closed": edge_closed(e["id"], state)} for e in EDGES],  # 边
        "interval_min": INTERVAL_MIN,  # 采样间隔
        "steps": FORECAST_STEPS,  # 预测步数
    }})
