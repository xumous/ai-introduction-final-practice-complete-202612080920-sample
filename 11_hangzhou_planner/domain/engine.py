# -*- coding: utf-8 -*-
"""domain/engine.py —— 个性化杭州文旅规划师：路线优化 + 人流预测 + 预算编排。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. A* 启发式搜索：把杭州城区离散成栅格，西湖水面作为障碍，求两个地点之间的最短通行路径，
   启发函数取“栅格直线距离 × 最小单位代价”，保证可采纳性（admissible），因此结果最优；
2. TSP 组合优化：用最近邻构造一条覆盖当天景点的回路，再用 2-opt 做局部改进，消除交叉边；
3. 多元线性回归（谐波基）：用 sin/cos 基函数拟合 24 小时人流曲线，得到可外推的每小时人流预测；
4. 启发式时间窗调度：在开放时间、用餐、体力、避高峰等约束下，尝试多组出发时刻与访问顺序，
   以“迟到处罚 + 拥挤暴露 + 交通负担”为目标函数挑选最优日程。

设计原则：
- 全部离线：景点/酒店/人流曲线都内置或确定性生成，运行期不访问任何外部 API；
- 每条结论都能解释：路线给出 A* 展开节点数、TSP 改进率、回归 R²；
- 所有文案成对输出 *_en / *_zh，前端按语言选择。
"""

# 标准库：数学计算、堆（A* 的优先队列）、日期（历史记录时间戳）
import math  # 三角函数、指数、开方
import heapq  # 优先队列，A* 与 TSP 都依赖
from datetime import datetime  # 审计与历史记录的时间

# Flask：蓝图 + 请求 + 统一 JSON 响应
from flask import Blueprint, request, jsonify, current_app  # 业务路由所需对象

# 复用公共算法库（只读调用，不修改 _shared）
from core.ai_logic import haversine, tsp_nearest_neighbor, tsp_two_opt  # 球面距离 / TSP 最近邻 / 2-opt
from core.mini_ai import linear_regression_fit, linear_regression_predict, r2_score  # 线性回归与 R²

# 蓝图名称唯一即可；create_app 会把它挂到 /api 前缀，所以真实路径是 /api/engine/...
bp = Blueprint("hangzhou_planner_engine", __name__)

# ---------------------------------------------------------------------------
# 一、基础常量：栅格、地形、节奏、兴趣标签
# ---------------------------------------------------------------------------

# 栅格地理边界：覆盖杭州主城区（西湖、灵隐、滨江、萧山北部），是 A* 的搜索空间。
GRID = {
    "lat_min": 30.13,  # 南界（含中国美院象山校区、湘湖）
    "lat_max": 30.42,  # 北界（含良渚古城遗址）
    "lon_min": 119.98,  # 西界（含西溪湿地、龙井村）
    "lon_max": 120.25,  # 东界（含湘湖东岸）
    "rows": 30,  # 行数：南北方向切成 30 格
    "cols": 28,  # 列数：东西方向切成 28 格
}
GRID["dlat"] = (GRID["lat_max"] - GRID["lat_min"]) / GRID["rows"]  # 每格纬度跨度（约 1.07 km）
GRID["dlon"] = (GRID["lon_max"] - GRID["lon_min"]) / GRID["cols"]  # 每格经度跨度（约 0.93 km）
GRID["km_y"] = GRID["dlat"] * 111.0  # 每格南北向实际公里数
GRID["km_x"] = GRID["dlon"] * 111.0 * math.cos(math.radians(30.27))  # 每格东西向实际公里数（按纬度收缩）

# 西湖水面（近似椭圆）：作为栅格中的障碍，A* 必须绕湖而行，路径才真实。
LAKE = {"lat": 30.2415, "lon": 120.1420, "r_lat": 0.0155, "r_lon": 0.0230}  # 圆心与半轴

# 节奏档位：影响每天景点数量、单点停留时长系数、当日最晚结束时刻、餐标。
PACES = {
    "relaxed": {"en": "Relaxed", "zh": "轻松", "stops": 3, "visit": 1.15, "end": 19.0, "meal": 90,
                "label_en": "3 stops · long breaks", "label_zh": "3 个景点 · 充足休息"},
    "standard": {"en": "Standard", "zh": "标准", "stops": 4, "visit": 1.00, "end": 20.0, "meal": 70,
                 "label_en": "4 stops · balanced", "label_zh": "4 个景点 · 松紧适中"},
    "packed": {"en": "Packed", "zh": "紧凑", "stops": 5, "visit": 0.85, "end": 21.0, "meal": 50,
               "label_en": "5 stops · maximise coverage", "label_zh": "5 个景点 · 尽量多看"},
}

# 同行人类型：用于景点打分与体力约束（老人少走路、亲子要互动、情侣重氛围）。
COMPANIONS = {
    "elder": {"en": "Seniors", "zh": "老人", "walk_limit": 2, "travel_weight": 1.7, "meal": 20},
    "kids": {"en": "Children", "zh": "亲子", "walk_limit": 2, "travel_weight": 1.4, "meal": 10},
    "couple": {"en": "Couple", "zh": "情侣", "walk_limit": 3, "travel_weight": 1.0, "meal": 20},
    "solo": {"en": "Solo", "zh": "独自", "walk_limit": 3, "travel_weight": 1.0, "meal": 0},
}

# 兴趣标签词典：中文名用于展示，英文名用于无语言歧义的匹配键。
INTERESTS = [
    {"id": "lake", "en": "Lake views", "zh": "湖景"},
    {"id": "nature", "en": "Nature", "zh": "自然"},
    {"id": "culture", "en": "Culture", "zh": "人文"},
    {"id": "history", "en": "History", "zh": "历史"},
    {"id": "food", "en": "Food streets", "zh": "美食"},
    {"id": "art", "en": "Art & museums", "zh": "艺术展馆"},
    {"id": "family", "en": "Family fun", "zh": "亲子娱乐"},
    {"id": "night", "en": "Night walk", "zh": "夜景"},
    {"id": "modern", "en": "Modern city", "zh": "现代都市"},
]

# 起点酒店：所有行程都以酒店为起终点，闭环回路让 TSP 建模自然成立。
HOTELS = [
    {"id": "h1", "en": "Longxiangqiao Hub Hotel", "zh": "龙翔桥枢纽酒店", "lat": 30.2465, "lon": 120.1660,
     "price": 420},
    {"id": "h2", "en": "Wulin Square Business Hotel", "zh": "武林广场商务酒店", "lat": 30.2740, "lon": 120.1600,
     "price": 380},
    {"id": "h3", "en": "Xixi Wetland Guesthouse", "zh": "西溪湿地民宿", "lat": 30.2680, "lon": 120.0740, "price": 300},
    {"id": "h4", "en": "Binjiang Riverside Hotel", "zh": "滨江江景酒店", "lat": 30.2050, "lon": 120.2100, "price": 460},
]

# ---------------------------------------------------------------------------
# 二、18 个杭州景点（内置数据；人流量曲线在模块加载时确定性生成）
# ---------------------------------------------------------------------------
# 每条字段含义：
#   id       英文键（接口与前端使用）
#   en/zh    展示名
#   lat/lon  经纬度（A*、TSP、地图投影都要用）
#   dur      建议停留分钟数（标准节奏）
#   open/close 开放时间（小时，小数）
#   ticket   门票（元/人）
#   tags     兴趣标签
#   audience 适合人群（老人/亲子/情侣）
#   walk     步行强度 1 低 / 2 中 / 3 高
#   indoor   是否室内（下雨或高温时的备选依据）
#   rating   口碑分（用于打分）
#   peak/amp/sigma/base  人流曲线的峰值时刻、振幅、宽度、基线，用于生成 24 小时曲线
ATTRACTION_SPECS = [
    {"id": "west_lake", "en": "West Lake", "zh": "西湖", "lat": 30.2431, "lon": 120.1500, "dur": 150, "open": 6.0,
     "close": 22.0, "ticket": 0, "tags": ["lake", "nature", "culture"], "audience": ["elder", "kids", "couple"],
     "walk": 2, "indoor": False, "rating": 4.9, "peak": 15.5, "amp": 62, "sigma": 3.4, "base": 22},
    {"id": "lingyin", "en": "Lingyin Temple", "zh": "灵隐寺", "lat": 30.2408, "lon": 120.1010, "dur": 120, "open": 7.0,
     "close": 17.5, "ticket": 45, "tags": ["culture", "history", "nature"], "audience": ["elder", "couple"], "walk": 3,
     "indoor": False, "rating": 4.8, "peak": 10.5, "amp": 72, "sigma": 2.4, "base": 8},
    {"id": "leifeng", "en": "Leifeng Pagoda", "zh": "雷峰塔", "lat": 30.2318, "lon": 120.1489, "dur": 60, "open": 8.0,
     "close": 20.0, "ticket": 40, "tags": ["culture", "history", "lake"], "audience": ["elder", "kids", "couple"],
     "walk": 2, "indoor": False, "rating": 4.6, "peak": 16.0, "amp": 66, "sigma": 3.0, "base": 14},
    {"id": "songcheng", "en": "Songcheng Park", "zh": "宋城", "lat": 30.1898, "lon": 120.0808, "dur": 210, "open": 10.0,
     "close": 21.0, "ticket": 320, "tags": ["family", "culture", "night"], "audience": ["kids", "couple"], "walk": 2,
     "indoor": True, "rating": 4.7, "peak": 14.0, "amp": 78, "sigma": 2.8, "base": 10},
    {"id": "hefang", "en": "Hefang Street", "zh": "河坊街", "lat": 30.2402, "lon": 120.1690, "dur": 90, "open": 9.0,
     "close": 22.0, "ticket": 0, "tags": ["food", "culture", "night"], "audience": ["elder", "kids", "couple"],
     "walk": 1, "indoor": False, "rating": 4.5, "peak": 19.5, "amp": 68, "sigma": 2.9, "base": 18},
    {"id": "xixi", "en": "Xixi Wetland", "zh": "西溪湿地", "lat": 30.2705, "lon": 120.0677, "dur": 150, "open": 8.0,
     "close": 17.5, "ticket": 80, "tags": ["nature", "family"], "audience": ["kids", "couple"], "walk": 3,
     "indoor": False, "rating": 4.6, "peak": 10.0, "amp": 58, "sigma": 3.0, "base": 8},
    {"id": "liangzhu", "en": "Liangzhu Ancient City", "zh": "良渚古城遗址", "lat": 30.3990, "lon": 120.0230, "dur": 120,
     "open": 9.0, "close": 17.0, "ticket": 60, "tags": ["history", "culture", "art"], "audience": ["elder", "kids"],
     "walk": 2, "indoor": False, "rating": 4.7, "peak": 11.0, "amp": 50, "sigma": 2.6, "base": 6},
    {"id": "canal", "en": "Grand Canal & Gongchen Bridge", "zh": "京杭大运河·拱宸桥", "lat": 30.3200, "lon": 120.1420,
     "dur": 90, "open": 8.0, "close": 21.0, "ticket": 0, "tags": ["history", "night", "culture"],
     "audience": ["elder", "couple", "kids"], "walk": 1, "indoor": False, "rating": 4.5, "peak": 19.0, "amp": 54,
     "sigma": 3.0, "base": 12},
    {"id": "longjing", "en": "Longjing Tea Village", "zh": "龙井村", "lat": 30.2270, "lon": 120.1070, "dur": 90,
     "open": 8.0, "close": 17.0, "ticket": 0, "tags": ["nature", "food", "culture"], "audience": ["elder", "couple"],
     "walk": 2, "indoor": False, "rating": 4.6, "peak": 11.5, "amp": 48, "sigma": 2.6, "base": 6},
    {"id": "jiuxi", "en": "Jiuxi Streams", "zh": "九溪烟树", "lat": 30.2050, "lon": 120.1100, "dur": 120, "open": 8.0,
     "close": 17.0, "ticket": 0, "tags": ["nature", "lake"], "audience": ["couple", "kids"], "walk": 3, "indoor": False,
     "rating": 4.5, "peak": 10.5, "amp": 44, "sigma": 2.8, "base": 5},
    {"id": "zjmuseum", "en": "Zhejiang Provincial Museum", "zh": "浙江省博物馆", "lat": 30.2470, "lon": 120.1470,
     "dur": 90, "open": 9.0, "close": 17.0, "ticket": 0, "tags": ["art", "history", "culture"],
     "audience": ["elder", "kids"], "walk": 1, "indoor": True, "rating": 4.6, "peak": 13.0, "amp": 46, "sigma": 2.4,
     "base": 8},
    {"id": "caa", "en": "China Academy of Art (Xiangshan)", "zh": "中国美院象山校区", "lat": 30.1530, "lon": 120.0900,
     "dur": 60, "open": 9.0, "close": 17.0, "ticket": 20, "tags": ["art", "modern"], "audience": ["couple", "kids"],
     "walk": 1, "indoor": True, "rating": 4.4, "peak": 12.0, "amp": 34, "sigma": 2.5, "base": 5},
    {"id": "xianghu", "en": "Xianghu Lake", "zh": "湘湖", "lat": 30.1500, "lon": 120.2280, "dur": 120, "open": 8.0,
     "close": 18.0, "ticket": 0, "tags": ["lake", "nature", "family"], "audience": ["kids", "elder", "couple"],
     "walk": 2, "indoor": False, "rating": 4.4, "peak": 14.5, "amp": 50, "sigma": 3.2, "base": 8},
    {"id": "qiandaohu", "en": "Qiandao Lake (day trip)", "zh": "千岛湖（一日游）", "lat": 29.6050, "lon": 119.0200,
     "dur": 300, "open": 8.0, "close": 16.5, "ticket": 130, "tags": ["lake", "nature"], "audience": ["couple", "kids"],
     "walk": 3, "indoor": False, "rating": 4.8, "peak": 11.0, "amp": 64, "sigma": 2.6, "base": 6},
    {"id": "liuhe", "en": "Liuhe Pagoda", "zh": "六和塔", "lat": 30.2000, "lon": 120.1320, "dur": 45, "open": 8.0,
     "close": 17.5, "ticket": 20, "tags": ["history", "culture"], "audience": ["elder", "couple"], "walk": 2,
     "indoor": False, "rating": 4.4, "peak": 10.0, "amp": 40, "sigma": 2.6, "base": 5},
    {"id": "yuewang", "en": "Yuewang Temple", "zh": "岳王庙", "lat": 30.2470, "lon": 120.1350, "dur": 60, "open": 8.0,
     "close": 17.5, "ticket": 25, "tags": ["history", "culture"], "audience": ["elder", "kids"], "walk": 2,
     "indoor": False, "rating": 4.5, "peak": 11.0, "amp": 42, "sigma": 2.4, "base": 6},
    {"id": "nansong", "en": "Southern Song Imperial Street", "zh": "南宋御街", "lat": 30.2420, "lon": 120.1700,
     "dur": 75, "open": 9.0, "close": 22.0, "ticket": 0, "tags": ["food", "history", "night"],
     "audience": ["elder", "kids", "couple"], "walk": 1, "indoor": False, "rating": 4.4, "peak": 19.0, "amp": 60,
     "sigma": 3.0, "base": 15},
    {"id": "chenghuang", "en": "Chenghuang Pavilion", "zh": "城隍阁", "lat": 30.2380, "lon": 120.1620, "dur": 60,
     "open": 8.0, "close": 21.0, "ticket": 30, "tags": ["culture", "night", "lake"], "audience": ["couple", "elder"],
     "walk": 2, "indoor": False, "rating": 4.3, "peak": 18.0, "amp": 48, "sigma": 2.8, "base": 8},
]


def _crowd_curve(spec):
    """用“高斯钟形 + 基线”生成 24 小时人流指数（0~100），确定性、可复现。

    为什么用钟形而不是随机数：真实景区人流随时间呈单峰形状（午后人最多），
    用公式生成既能保证合理，又能让后面的线性回归有可学习的结构。
    """
    curve = []  # 结果容器
    for hour in range(24):  # 遍历 0~23 点
        gauss = math.exp(-((hour - spec["peak"]) ** 2) / (2.0 * spec["sigma"] ** 2))  # 高斯核：离峰值越远越小
        value = spec["base"] + spec["amp"] * gauss  # 基线 + 峰值贡献
        if hour < spec["open"] or hour > spec["close"]:  # 闭园时段人流视为极低
            value = value * 0.25  # 只保留少量过路人群
        curve.append(int(max(0, min(100, round(value)))))  # 夹到 0~100 并取整
    return curve  # 返回 24 个值


# 组合出完整的景点字典列表，并建立 id 索引方便 O(1) 查询。
ATTRACTIONS = []  # 景点列表
for _spec in ATTRACTION_SPECS:  # 逐个补充派生字段
    _item = dict(_spec)  # 浅拷贝，避免污染原始规格
    _item["crowd"] = _crowd_curve(_spec)  # 24 小时人流曲线
    _item["peak_hour"] = _spec["peak"]  # 峰值时刻（小时）
    ATTRACTIONS.append(_item)  # 加入列表
ATTRACTION_INDEX = {a["id"]: a for a in ATTRACTIONS}  # id -> 景点
HOTEL_INDEX = {h["id"]: h for h in HOTELS}  # id -> 酒店

# 统一节点表（景点 + 酒店），A* 与地图都要用。
NODES = {}  # 节点字典
for _a in ATTRACTIONS:  # 景点
    NODES[_a["id"]] = {"lat": _a["lat"], "lon": _a["lon"], "en": _a["en"], "zh": _a["zh"], "kind": "attraction"}
for _h in HOTELS:  # 酒店
    NODES[_h["id"]] = {"lat": _h["lat"], "lon": _h["lon"], "en": _h["en"], "zh": _h["zh"], "kind": "hotel"}


# ---------------------------------------------------------------------------
# 三、栅格与 A* 搜索
# ---------------------------------------------------------------------------


def _cell_of(lat, lon):
    """把经纬度映射为栅格坐标 (row, col)；超出边界返回 None（例如千岛湖）。"""
    if lat < GRID["lat_min"] or lat > GRID["lat_max"]:  # 纬度越界
        return None  # 不在栅格内
    if lon < GRID["lon_min"] or lon > GRID["lon_max"]:  # 经度越界
        return None  # 不在栅格内
    row = int((GRID["lat_max"] - lat) / GRID["dlat"])  # 纬度越大行号越小（屏幕坐标向下）
    col = int((lon - GRID["lon_min"]) / GRID["dlon"])  # 经度越大列号越大
    row = max(0, min(GRID["rows"] - 1, row))  # 夹到合法范围，避免浮点误差越界
    col = max(0, min(GRID["cols"] - 1, col))  # 同上
    return (row, col)  # 返回栅格坐标


def _is_water(cell):
    """判断栅格是否落在西湖水面内：水面不可通行，逼迫 A* 绕湖。"""
    row, col = cell  # 解包
    lat = GRID["lat_max"] - (row + 0.5) * GRID["dlat"]  # 该格中心纬度
    lon = GRID["lon_min"] + (col + 0.5) * GRID["dlon"]  # 该格中心经度
    nx = (lon - LAKE["lon"]) / LAKE["r_lon"]  # 归一化到椭圆坐标系 x
    ny = (lat - LAKE["lat"]) / LAKE["r_lat"]  # 归一化到椭圆坐标系 y
    return nx * nx + ny * ny <= 1.0  # 椭圆内部即水面


def _cell_latlon(cell):
    """栅格坐标 → 格中心经纬度，用于把 A* 路径转成地图折线。"""
    row, col = cell  # 解包
    lat = GRID["lat_max"] - (row + 0.5) * GRID["dlat"]  # 行 → 纬度
    lon = GRID["lon_min"] + (col + 0.5) * GRID["dlon"]  # 列 → 经度
    return (round(lat, 5), round(lon, 5))  # 保留 5 位小数（约 1 米精度）


def _snap(cell):
    """若目标格是水面，就在附近找一个可通行格，保证起终点一定可达。"""
    if cell is None:  # 不在栅格内
        return None  # 无法吸附
    if not _is_water(cell):  # 已经可通行
        return cell  # 直接返回
    row, col = cell  # 解包
    for radius in range(1, 5):  # 逐圈向外找
        for dr in range(-radius, radius + 1):  # 行偏移
            for dc in range(-radius, radius + 1):  # 列偏移
                r, c = row + dr, col + dc  # 候选格
                if 0 <= r < GRID["rows"] and 0 <= c < GRID["cols"] and not _is_water((r, c)):  # 合法且非水面
                    return (r, c)  # 找到即返回
    return cell  # 兜底（极端情况仍返回原格）


# 八方向移动：直线 4 个 + 对角 4 个；A* 允许斜走，路径更贴近道路。
MOVES = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def astar_grid_path(start_cell, goal_cell):
    """A*：在栅格上求 start → goal 的最短路径，返回 (路径格列表, 公里数, 展开节点数)。

    f(n) = g(n) + h(n)，g 是已走的真实公里数，h 是到终点的欧氏距离（以最小格宽估计），
    由于 h 永不大于真实剩余代价，因此启发函数可采纳，A* 找到的路径一定最优。
    """
    start_cell = _snap(start_cell)  # 起点吸附到可通行格
    goal_cell = _snap(goal_cell)  # 终点吸附
    if start_cell is None or goal_cell is None:  # 任一不在栅格内
        return [], None, 0  # 无法用栅格搜索
    if start_cell == goal_cell:  # 同格
        return [start_cell], 0.0, 1  # 直接返回
    unit = min(GRID["km_x"], GRID["km_y"])  # 最小单位代价，用于启发函数

    def heuristic(cell):  # 启发函数
        dr = abs(cell[0] - goal_cell[0])  # 行差
        dc = abs(cell[1] - goal_cell[1])  # 列差
        return math.hypot(dr * GRID["km_y"], dc * GRID["km_x"]) * 0.98  # 欧氏距离并略缩，保证 h ≤ 真实代价

    open_heap = [(heuristic(start_cell), 0.0, start_cell)]  # 优先队列：(f, g, 格)
    came = {start_cell: None}  # 父指针表
    best = {start_cell: 0.0}  # 已知最小 g
    expanded = 0  # 展开节点计数（用于解释搜索规模）
    closed = set()  # 已确定最优的节点
    while open_heap:  # 队列不空
        _f, cost, current = heapq.heappop(open_heap)  # 弹出 f 最小的格
        if current in closed:  # 已经处理过
            continue  # 跳过，避免重复展开
        closed.add(current)  # 标记已处理
        expanded += 1  # 计数
        if current == goal_cell:  # 到达终点
            path = []  # 回溯容器
            node = current  # 从终点往回走
            while node is not None:  # 直到父指针为空
                path.append(node)  # 加入路径
                node = came[node]  # 移动到父节点
            path.reverse()  # 反转成起点→终点
            return path, round(cost, 3), expanded  # 返回路径、公里数、展开数
        for dr, dc in MOVES:  # 遍历 8 个方向
            nr, nc = current[0] + dr, current[1] + dc  # 邻居格
            if not (0 <= nr < GRID["rows"] and 0 <= nc < GRID["cols"]):  # 越界
                continue  # 跳过
            neighbor = (nr, nc)  # 邻居坐标
            if _is_water(neighbor):  # 水面不可通行
                continue  # 跳过
            step = math.hypot(dr * GRID["km_y"], dc * GRID["km_x"])  # 这一格的真实公里数
            tentative = cost + step  # 新的 g 值
            if tentative < best.get(neighbor, 1e18):  # 找到更短路径
                best[neighbor] = tentative  # 更新 g
                came[neighbor] = current  # 记录父节点
                heapq.heappush(open_heap, (tentative + heuristic(neighbor), tentative, neighbor))  # 入队
    return [], None, expanded  # 不可达（理论上不会发生）


# 交通方式：按距离选择步行 / 打车 / 地铁，并给出对应的分钟数与单价。
def _mode_for(km):
    """根据距离与城市交通常识选择方式，返回 (键, 分钟, 元/公里, 固定等待, 双语名)。"""
    if km <= 1.6:  # 1.6 公里内步行最省事
        return "walk", km * 12.5, 0.0, 0.0, {"en": "Walk", "zh": "步行"}  # 步行约 4.8 km/h
    if km <= 9.0:  # 城区内打车
        return "taxi", 3.0 + km * 2.2, 2.8, 2.0, {"en": "Taxi", "zh": "打车"}  # 约 27 km/h + 3 分钟等车
    return "metro", 9.0 + km * 2.0, 0.6, 2.0, {"en": "Metro", "zh": "地铁"}  # 地铁含进站候车 9 分钟


# 行程缓存：同一对地点的 A* 结果只算一次，多日规划时避免重复搜索。
_TRAVEL_CACHE = {}


def travel_between(a_id, b_id):
    """计算两个节点之间的交通方案（含 A* 折线），带缓存。

    返回 {minutes, km, mode_en, mode_zh, price, polyline:[[lat,lon]...], expanded, grid}
    """
    key = a_id + "|" + b_id  # 缓存键（有向）
    if key in _TRAVEL_CACHE:  # 命中缓存
        return _TRAVEL_CACHE[key]  # 直接返回
    a = NODES.get(a_id)  # 起点节点
    b = NODES.get(b_id)  # 终点节点
    if a is None or b is None:  # 非法 id
        return {"minutes": 0, "km": 0, "mode_en": "Walk", "mode_zh": "步行", "price": 0, "polyline": [], "expanded": 0,
                "grid": False}
    direct = haversine(a["lat"], a["lon"], b["lat"], b["lon"])  # 球面直线距离（公里）
    path, km, expanded = astar_grid_path(_cell_of(a["lat"], a["lon"]), _cell_of(b["lat"], b["lon"]))  # A* 栅格路径
    used_grid = bool(path)  # 是否用上了栅格搜索
    if not used_grid:  # 千岛湖等栅格外地点
        km = direct * 1.25  # 用直线距离乘 1.25 估计公路里程
        path = []  # 无栅格折线
    mode, minutes, price_km, fixed, label = _mode_for(km)  # 选择交通方式
    if not used_grid:  # 长途景点（一日游）
        mode, minutes, price_km, fixed = "coach", 25.0 + km * 1.15, 0.9, 10.0  # 按旅游大巴估算
        label = {"en": "Coach", "zh": "大巴"}  # 双语名称
    polyline = [_cell_latlon(c) for c in path[::max(1, len(path) // 8)]] if path else []  # 抽稀成 8 个点的折线
    result = {
        "minutes": int(round(minutes)),  # 交通分钟数
        "km": round(km, 2),  # 里程
        "mode_en": label["en"],  # 英文方式
        "mode_zh": label["zh"],  # 中文方式
        "price": round(fixed + km * price_km, 1),  # 单人票价 / 车费估算
        "polyline": polyline,  # 地图折线（经纬度）
        "expanded": expanded,  # A* 展开节点数
        "grid": used_grid,  # 是否走栅格
    }
    _TRAVEL_CACHE[key] = result  # 写入缓存
    reverse = dict(result)  # 反向也需要（对称近似）
    reverse["polyline"] = list(reversed(polyline))  # 折线反向
    _TRAVEL_CACHE[b_id + "|" + a_id] = reverse  # 缓存反向
    return result  # 返回


# ---------------------------------------------------------------------------
# 四、人流预测：谐波基线性回归
# ---------------------------------------------------------------------------


def _harmonic_features(hour):
    """把小时编码成线性回归可用的特征：一阶与二阶谐波 + 趋势项。

    钟形人流曲线是周期信号，直接用 hour 做线性回归拟合很差；
    用 sin/cos 基函数（傅里叶特征）后，模型仍然是“线性回归”，但能表达单峰/双峰形状，
    这就是工程上常用的“线性模型 + 特征工程”。
    """
    rad = 2.0 * math.pi * hour / 24.0  # 换算成角度（24 小时一个周期）
    return [  # 返回特征向量
        math.sin(rad),  # 一阶正弦
        math.cos(rad),  # 一阶余弦
        math.sin(2 * rad),  # 二阶正弦（刻画双峰）
        math.cos(2 * rad),  # 二阶余弦
        hour / 24.0,  # 趋势项（刻画整体抬升）
    ]


# 为每个景点训练一个回归模型，模块加载时完成（24 个样本，耗时可忽略）。
CROWD_MODELS = {}  # 缓存：景点 id -> 模型与指标


def crowd_model(attraction_id):
    """返回某景点的人流回归模型（系数、R²、残差标准差），带缓存。"""
    if attraction_id in CROWD_MODELS:  # 已训练
        return CROWD_MODELS[attraction_id]  # 直接返回
    item = ATTRACTION_INDEX.get(attraction_id)  # 查询景点
    if item is None:  # 不存在
        return None  # 返回空
    rows = [_harmonic_features(h) for h in range(24)]  # 24 个训练样本
    y = [float(v) for v in item["crowd"]]  # 目标值：人流指数
    model = linear_regression_fit(rows, y, ridge=1e-4)  # 岭回归（极小正则，防奇异）
    preds = [linear_regression_predict(model, r) for r in rows]  # 训练集拟合值
    residuals = [a - b for a, b in zip(y, preds)]  # 残差
    info = {
        "coef": [round(w, 4) for w in model["w"]],  # 回归系数（可解释）
        "intercept": round(model["b"], 4),  # 截距
        "r2": round(r2_score(y, preds), 4),  # 拟合优度
        "residual_std": round(math.sqrt(sum(r * r for r in residuals) / 24.0), 3),  # 残差标准差
        "model": model,  # 原始模型（供预测使用）
    }
    CROWD_MODELS[attraction_id] = info  # 缓存
    return info  # 返回


def predict_crowd(attraction_id, hour):
    """预测某景点在某一小时的人流指数（0~100）与拥挤等级。"""
    info = crowd_model(attraction_id)  # 取模型
    if info is None:  # 无模型
        return {"index": 0, "level_en": "Unknown", "level_zh": "未知"}  # 兜底
    raw = linear_regression_predict(info["model"], _harmonic_features(hour))  # 回归预测
    index = int(max(0, min(100, round(raw))))  # 夹到 0~100
    if index >= 75:  # 三档拥挤等级
        level = ("Very crowded", "非常拥挤")  # 高档
    elif index >= 50:  # 中档
        level = ("Busy", "较拥挤")  # 中档文案
    elif index >= 30:  # 一般
        level = ("Moderate", "一般")  # 一般文案
    else:  # 低位
        level = ("Quiet", "清静")  # 清静文案
    return {"index": index, "level_en": level[0], "level_zh": level[1]}  # 返回预测


def best_window(attraction_id):
    """在开放时间内找出人流最低的 2 小时窗口，作为“避高峰”建议。"""
    item = ATTRACTION_INDEX[attraction_id]  # 景点
    hours = [h for h in range(int(math.ceil(item["open"])), int(item["close"])) if
             h + 2 <= item["close"] + 0.5]  # 只考虑能完整游览两小时的开放时段
    if not hours:  # 异常数据保护
        hours = [9, 10]  # 兜底
    scored = [(predict_crowd(attraction_id, h)["index"], h) for h in hours]  # 计算每个小时的人流
    scored.sort()  # 人流从低到高
    low = scored[0]  # 最低点
    close_hour = int(item["close"])  # 闭园时刻（向下取整，不越过闭园）
    end = min(low[1] + 2, close_hour)  # 两小时窗口不越过闭园
    return {"start": low[1], "end": max(low[1] + 1, end), "index": low[0]}  # 返回窗口（至少一小时）


# ---------------------------------------------------------------------------
# 五、景点打分与选取
# ---------------------------------------------------------------------------


def _prefs(payload):
    """把请求体规范化成内部使用的偏好字典（带合法性校验与默认值）。"""
    days = int(payload.get("days") or 2)  # 天数
    days = max(1, min(5, days))  # 限制 1~5 天，避免无限规划
    pace = payload.get("pace") or "standard"  # 节奏
    if pace not in PACES:  # 非法值
        pace = "standard"  # 回退标准
    companions = [c for c in (payload.get("companions") or []) if c in COMPANIONS]  # 过滤非法同行人
    if not companions:  # 未选择
        companions = ["solo"]  # 默认独自出行
    interests = [i["id"] for i in INTERESTS if i["id"] in (payload.get("interests") or [])]  # 过滤兴趣
    budget = float(payload.get("budget") or 1800)  # 人均总预算
    budget = max(200.0, min(60000.0, budget))  # 限制合理区间
    hotel = payload.get("hotel") or "h1"  # 起点酒店
    if hotel not in HOTEL_INDEX:  # 非法酒店
        hotel = "h1"  # 回退默认
    start_hour = float(payload.get("start_hour") or 8.5)  # 每天出发时刻
    start_hour = max(7.0, min(11.0, start_hour))  # 限制 7:00~11:00
    nonce = int(payload.get("nonce") or 0)  # 重新生成用的扰动序号
    return {
        "days": days, "pace": pace, "companions": companions, "interests": interests,
        "budget": budget, "hotel": hotel, "start_hour": start_hour, "nonce": max(0, nonce),
    }  # 返回规范化结果


def score_attraction(item, prefs):
    """给单个景点打分（越高越该去），并把“为什么加分/减分”记录下来。

    打分是启发式评价函数：兴趣匹配、人群适配、体力约束、口碑、门票性价比共同决定，
    这样选出来的候选集合既符合用户偏好，也不会让老人爬断腿。
    """
    score = item["rating"] * 4.0  # 口碑分作为基础分
    reasons = []  # 加分理由（用于前端解释）
    hits = [t for t in item["tags"] if t in prefs["interests"]]  # 兴趣命中
    if hits:  # 有命中
        score += 9.0 * len(hits)  # 每个命中加 9 分
        reasons.append(("matches your interests", "符合你的兴趣"))  # 记录理由
    for comp in prefs["companions"]:  # 逐个同行人判断
        conf = COMPANIONS[comp]  # 该人群配置
        if comp == "elder":  # 老人
            if item["walk"] >= 3:  # 步行强度高
                score -= 14.0  # 重罚，避免长距离步行
                reasons.append(("too much walking for seniors", "对老人步行强度偏大"))
            else:  # 步行可接受
                score += 6.0  # 加分
        elif comp == "kids":  # 亲子
            if "family" in item["tags"] or "kids" in item["audience"]:  # 有亲子属性
                score += 10.0  # 加分
                reasons.append(("child-friendly", "适合带孩子"))
            else:  # 无亲子属性
                score -= 5.0  # 略减
        elif comp == "couple":  # 情侣
            if item["audience"].count("couple"):  # 适合情侣
                score += 7.0  # 加分
                reasons.append(("romantic setting", "氛围适合情侣"))
        else:  # 独自
            score += 2.0  # 独自出行门槛低，普遍加一点
    if item["indoor"]:  # 室内景点
        score += 2.5  # 天气不好时的稳定性加成
        reasons.append(("indoor backup for bad weather", "室内，可作为雨天备选"))
    if item["ticket"] == 0:  # 免费景点
        score += 3.0  # 预算友好
    score -= item["ticket"] / 90.0  # 门票越贵越扣（弱惩罚）
    peak = predict_crowd(item["id"], item["peak_hour"])["index"]  # 峰值人流
    score -= max(0, peak - 65) * 0.25  # 太挤的景点适当降权
    return {"score": round(score, 2), "reasons": reasons, "peak": peak}  # 返回打分结果


def pick_day_pool(prefs, used, count):
    """为某一天挑选景点：先取打分最高者，再优先选离它近的（鼓励同区域游览）。"""
    candidates = []  # 候选列表
    for item in ATTRACTIONS:  # 遍历所有景点
        if item["id"] in used:  # 已安排过
            continue  # 跳过，保证不重复
        scored = score_attraction(item, prefs)  # 打分
        candidates.append({"item": item, "score": scored["score"], "reasons": scored["reasons"]})  # 记录
    if not candidates:  # 没有可选景点
        return []  # 返回空
    if prefs.get("nonce"):  # 用户点击了“重新生成”
        for index, cand in enumerate(candidates):  # 遍历候选
            cand["score"] += ((index * 53 + prefs["nonce"] * 97) % 17) - 8  # 加确定性扰动（-8~+8），产生不同方案
    candidates.sort(key=lambda c: -c["score"])  # 按分数从高到低
    seed_index = prefs.get("nonce", 0) % min(4, len(candidates))  # 换一个“种子景点”作为当天起点
    chosen = [candidates[seed_index]]  # 种子景点入选
    remaining = [c for i, c in enumerate(candidates) if i != seed_index]  # 其余进入候选池
    while len(chosen) < count and remaining:  # 继续挑到目标数量
        last = chosen[-1]["item"]  # 上一个已选景点

        def close_bonus(cand):  # 距离惩罚函数（越近越优）
            km = haversine(last["lat"], last["lon"], cand["item"]["lat"], cand["item"]["lon"])  # 直线距离
            return cand["score"] - km * 1.6  # 分数减去距离惩罚

        remaining.sort(key=lambda c: -close_bonus(c))  # 按“分数-距离”排序
        chosen.append(remaining.pop(0))  # 取最优的一个
    return [c["item"]["id"] for c in chosen]  # 返回景点 id 列表


def _day_points(attraction_ids, hotel_id):
    """把酒店与当日景点拼成 TSP 的点序列，每个点带上经纬度。"""
    points = [NODES[hotel_id]]  # 第 0 个点是酒店
    for aid in attraction_ids:  # 依次加入景点
        points.append(NODES[aid])  # 节点字典含 lat/lon
    return points  # 返回点序列


# ---------------------------------------------------------------------------
# 六、TSP 路线优化（最近邻 + 2-opt）
# ---------------------------------------------------------------------------


def optimize_order(attraction_ids, hotel_id):
    """对一天的点位做 TSP：最近邻构造回路 → 2-opt 改进 → 返回顺序与代价信息。"""
    ids = [hotel_id] + list(attraction_ids)  # 第 0 位是酒店（TSP 起点）
    points = _day_points(attraction_ids, hotel_id)  # 点序列（与 ids 一一对应）
    pos = {id(p): i for i, p in enumerate(points)}  # 用对象身份建索引，避免字典相等带来的歧义

    def dist(p, q):  # 距离函数：真实通行分钟
        a_id = ids[pos[id(p)]]  # 通过对象身份反查 id
        b_id = ids[pos[id(q)]]  # 同上
        return float(travel_between(a_id, b_id)["minutes"])  # 分钟数作为 TSP 代价

    nn_order, nn_cost = tsp_nearest_neighbor(points, 0, dist)  # 最近邻构造
    two_order, two_cost = tsp_two_opt(nn_order, points, dist)  # 2-opt 改进
    order_ids = [ids[i] for i in two_order]  # 转回 id 序列
    improvement = 0.0  # 改进率
    if nn_cost > 0:  # 防止除零
        improvement = round((nn_cost - two_cost) / nn_cost * 100.0, 1)  # 百分比
    legs = []  # 每一段的明细
    for i in range(len(order_ids) - 1):  # 相邻两点
        leg = travel_between(order_ids[i], order_ids[i + 1])  # 计算交通
        legs.append({"from": order_ids[i], "to": order_ids[i + 1], "minutes": leg["minutes"], "km": leg["km"]})  # 记录
    return {
        "order": order_ids[1:],  # 去掉酒店，只留景点顺序
        "stops": order_ids,  # 含酒店的完整顺序
        "nn_minutes": int(round(nn_cost)),  # 最近邻总时长
        "opt_minutes": int(round(two_cost)),  # 2-opt 总时长
        "improvement": improvement,  # 改进百分比
        "legs": legs,  # 分段明细
    }  # 返回


# ---------------------------------------------------------------------------
# 七、时间窗调度（启发式）
# ---------------------------------------------------------------------------


def _fmt(hour):
    """把小数小时格式化成 HH:MM 字符串（供时间线展示）。"""
    hour = max(0.0, min(23.99, hour))  # 夹到一天之内
    h = int(hour)  # 小时部分
    m = int(round((hour - h) * 60))  # 分钟部分
    if m == 60:  # 四舍五入到 60
        h += 1  # 进位
        m = 0  # 分钟归零
    return "%02d:%02d" % (min(h, 23), m)  # 返回字符串


def simulate_day(order, prefs, day_no):
    """按给定顺序模拟一天：插入交通、用餐、避峰等待，并计算目标函数值。

    目标函数（越小越好）：
      late_penalty   因闭园被迫压缩/超时的分钟数 × 2
      crowd_excess   高峰时段游览的拥挤暴露量（人流 - 70）累加
      travel_weight  交通公里数 × 同行人交通权重（老人/孩子更怕折腾）
    这就是“启发式时间窗调度”：用可解释的评分挑选更好的出发时刻与顺序。
    """
    pace = PACES[prefs["pace"]]  # 节奏配置
    clock = prefs["start_hour"]  # 当天出发时刻
    events = []  # 时间线事件
    warnings = []  # 拥挤 / 闭园提示
    total_km = 0.0  # 总里程
    travel_minutes = 0  # 总交通分钟
    crowd_exposure = 0  # 拥挤暴露
    crowd_sum = 0.0  # 人流均值统计
    crowd_n = 0  # 统计点数量
    late_penalty = 0.0  # 迟到惩罚
    had_meal = False  # 是否已用餐
    prev = prefs["hotel"]  # 出发点：酒店
    expanded_sum = 0  # A* 展开节点累计
    for index, aid in enumerate(order):  # 逐个景点
        item = ATTRACTION_INDEX[aid]  # 景点数据
        leg = travel_between(prev, aid)  # 交通方案
        depart = clock  # 出发时刻
        arrive = depart + leg["minutes"] / 60.0  # 到达时刻
        total_km += leg["km"]  # 累计里程
        travel_minutes += leg["minutes"]  # 累计交通时间
        expanded_sum += leg["expanded"]  # 累计 A* 展开数
        events.append({
            "type": "travel",  # 事件类型
            "start": _fmt(depart), "end": _fmt(arrive),  # 起止时间
            "minutes": leg["minutes"],  # 耗时
            "mode_en": leg["mode_en"], "mode_zh": leg["mode_zh"],  # 交通方式
            "from_en": NODES[prev]["en"], "from_zh": NODES[prev]["zh"],  # 从哪来
            "to_en": item["en"], "to_zh": item["zh"],  # 到哪去
            "km": leg["km"],  # 里程
            "tip_en": "A* grid route, %d nodes expanded." % leg["expanded"],  # 英文贴士（体现算法）
            "tip_zh": "A* 栅格寻路，展开 %d 个节点。" % leg["expanded"],  # 中文贴士
        })
        if arrive < item["open"]:  # 到得太早
            wait_to = item["open"]  # 等到开门
            events.append({
                "type": "wait",  # 等待事件
                "start": _fmt(arrive), "end": _fmt(wait_to),  # 时间段
                "minutes": int(round((wait_to - arrive) * 60)),  # 分钟数
                "mode_en": "Wait for opening", "mode_zh": "等待开门",  # 名称
                "to_en": item["en"], "to_zh": item["zh"],  # 关联景点
                "tip_en": "Opens at %s, grab a coffee nearby." % _fmt(item["open"]),  # 英文提示
                "tip_zh": "开门时间 %s，可以在附近喝杯咖啡。" % _fmt(item["open"]),  # 中文提示
            })
            arrive = wait_to  # 更新到达时刻
        if not had_meal and arrive >= 11.6 and arrive <= 14.5:  # 到了饭点
            meal_len = pace["meal"]  # 用餐时长
            events.append({
                "type": "meal",  # 用餐事件
                "start": _fmt(arrive), "end": _fmt(arrive + meal_len / 60.0),  # 时间段
                "minutes": meal_len,  # 时长
                "mode_en": "Lunch near the scenic area", "mode_zh": "景区附近午餐",  # 名称
                "to_en": item["en"], "to_zh": item["zh"],  # 关联景点
                "cost": 55 if prefs["pace"] == "relaxed" else (45 if prefs["pace"] == "standard" else 35),  # 餐标
                "tip_en": "Local Hangzhou cuisine, 1 km around the gate.",  # 英文提示
                "tip_zh": "尝尝杭帮菜，景区门口 1 公里内选择很多。",  # 中文提示
            })
            arrive += meal_len / 60.0  # 时间前移
            had_meal = True  # 标记已用餐
        duration = item["dur"] * pace["visit"]  # 按节奏缩放停留时间
        crowd_now = predict_crowd(aid, arrive)  # 到达时的人流预测
        if crowd_now["index"] >= 78 and arrive + duration / 60.0 + 1.0 <= item["close"]:  # 太挤且来得及推迟
            shift = 0.75  # 推迟 45 分钟
            events.append({
                "type": "rest",  # 避峰休息
                "start": _fmt(arrive), "end": _fmt(arrive + shift),  # 时间段
                "minutes": int(shift * 60),  # 分钟
                "mode_en": "Crowd-avoidance break", "mode_zh": "避峰休息",  # 名称
                "to_en": item["en"], "to_zh": item["zh"],  # 关联景点
                "tip_en": "Peak crowd %d/100 — wait for the tour groups to pass." % crowd_now["index"],  # 英文
                "tip_zh": "人流指数 %d/100，等旅行团过去再进去。" % crowd_now["index"],  # 中文
            })
            arrive += shift  # 推迟入场
            crowd_now = predict_crowd(aid, arrive)  # 重新预测
        visit_start = arrive  # 开始游览
        visit_end = visit_start + duration / 60.0  # 结束游览
        if visit_end > item["close"]:  # 超出闭园时间
            late_penalty += (visit_end - item["close"]) * 120  # 惩罚（分钟 × 2）
            warnings.append({
                "kind": "close",  # 提示类型
                "en": "%s closes at %s — the visit is compressed." % (item["en"], _fmt(item["close"])),  # 英文
                "zh": "%s 于 %s 闭园，游览时间被压缩。" % (item["zh"], _fmt(item["close"])),  # 中文
            })
            visit_end = max(item["close"], visit_start + 0.5)  # 至少保证半小时
        crowd_exposure += max(0, crowd_now["index"] - 70)  # 拥挤暴露累加
        crowd_sum += crowd_now["index"]  # 人流累加
        crowd_n += 1  # 计数
        tip_pool = [
            ("Best photo spot is on the east bank at sunset.", "日落时分东岸拍照最好。"),
            ("Tickets are cheaper if bought online one day ahead.", "提前一天线上购票更便宜。"),
            ("Try the local snack street right outside the gate.", "门口的本地小吃街值得一逛。"),
            ("Arrive 20 minutes early to avoid the queue.", "提前 20 分钟到可以少排队。"),
            ("Restrooms are on the left after the main gate.", "检票后左手边有洗手间。"),
        ]  # 双语贴士池
        tip = tip_pool[index % len(tip_pool)]  # 按顺序取一条，保证稳定可复现
        events.append({
            "type": "visit",  # 游览事件
            "start": _fmt(visit_start), "end": _fmt(visit_end),  # 时间段
            "minutes": int(round(duration)),  # 停留分钟
            "attraction_id": aid,  # 景点 id
            "to_en": item["en"], "to_zh": item["zh"],  # 名称
            "ticket": item["ticket"],  # 门票
            "crowd": crowd_now["index"],  # 预测人流
            "crowd_en": crowd_now["level_en"], "crowd_zh": crowd_now["level_zh"],  # 拥挤等级
            "mode_en": "Visit", "mode_zh": "游览",  # 事件名
            "tip_en": tip[0], "tip_zh": tip[1],  # 贴士
            "peak": item["peak_hour"],  # 峰值时刻（供图表标注）
        })
        if crowd_now["index"] >= 75:  # 高峰告警
            warnings.append({
                "kind": "crowd",  # 类型
                "en": "%s is very crowded around %s (%d/100)." % (item["en"], _fmt(visit_start), crowd_now["index"]),
                # 英文
                "zh": "%s 在 %s 前后非常拥挤（%d/100）。" % (item["zh"], _fmt(visit_start), crowd_now["index"]),  # 中文
            })
        clock = visit_end  # 时间推进
        prev = aid  # 当前位置更新
    if order:  # 有行程才需要回酒店
        back = travel_between(prev, prefs["hotel"])  # 回程
        total_km += back["km"]  # 累计里程
        travel_minutes += back["minutes"]  # 累计时间
        events.append({
            "type": "travel",  # 回程事件
            "start": _fmt(clock), "end": _fmt(clock + back["minutes"] / 60.0),  # 时间段
            "minutes": back["minutes"],  # 分钟
            "mode_en": back["mode_en"], "mode_zh": back["mode_zh"],  # 方式
            "from_en": NODES[prev]["en"], "from_zh": NODES[prev]["zh"],  # 起点
            "to_en": HOTEL_INDEX[prefs["hotel"]]["en"], "to_zh": HOTEL_INDEX[prefs["hotel"]]["zh"],  # 终点
            "km": back["km"],  # 里程
            "tip_en": "Back to the hotel to rest.", "tip_zh": "返回酒店休息。",  # 贴士
        })
        clock += back["minutes"] / 60.0  # 推进时间
    weight = sum(COMPANIONS[c]["travel_weight"] for c in prefs["companions"]) / max(1, len(prefs["companions"]))  # 交通权重
    objective = late_penalty + crowd_exposure * 0.6 + total_km * 1.2 * weight  # 目标函数
    return {
        "events": events,  # 事件列表
        "warnings": warnings,  # 告警
        "end_hour": round(clock, 2),  # 结束时刻
        "travel_minutes": travel_minutes,  # 交通总时长
        "travel_km": round(total_km, 1),  # 总里程
        "crowd_avg": int(round(crowd_sum / crowd_n)) if crowd_n else 0,  # 平均人流
        "objective": round(objective, 1),  # 目标值
        "expanded": expanded_sum,  # A* 展开累计
        "over_late": round(late_penalty, 1),  # 超时处罚
    }  # 返回


def schedule_day(attraction_ids, prefs, day_no):
    """启发式调度：尝试不同出发时刻与顺序变体，挑目标值最小的一天。

    候选包括：TSP 顺序、TSP 逆序、以及把首站挪到末尾的循环移位；
    出发时刻在用户设定值与 ±60 分钟之间枚举。这样既保留 TSP 的全局优化，
    又给“避高峰”留出时间维度上的自由度。
    """
    best = None  # 最优结果
    tried = 0  # 尝试次数
    tsp = optimize_order(attraction_ids, prefs["hotel"])  # TSP 顺序（以酒店为起点）
    base = list(tsp["order"])  # 基准顺序
    variants = [base]  # 候选顺序列表
    if len(base) > 2:  # 多于两个景点才有意义
        variants.append(list(reversed(base)))  # 逆序
        variants.append(base[1:] + [base[0]])  # 首站挪到末尾
    for shift_hours in (-0.75, -0.5, -0.25, 0.0, 0.5, 1.0):  # 枚举出发时刻
        for variant in variants:  # 枚举顺序
            trial_prefs = dict(prefs)  # 复制偏好
            trial_prefs["start_hour"] = max(7.0, min(11.0, prefs["start_hour"] + shift_hours + 0.15 * (
                    prefs.get("nonce", 0) % 3)))  # 新出发时刻（含扰动）
            sim = simulate_day(variant, trial_prefs, day_no)  # 模拟
            tried += 1  # 计数
            if sim["end_hour"] > PACES[prefs["pace"]]["end"]:  # 超过当日最晚结束时刻
                sim["objective"] += 400  # 重罚，让方案不超时
            if best is None or sim["objective"] < best["sim"]["objective"]:  # 更优
                best = {"sim": sim, "order": variant, "start": trial_prefs["start_hour"]}  # 记录
    return {
        "order": best["order"],  # 选中的顺序
        "start": best["start"],  # 选中的出发时刻
        "sim": best["sim"],  # 模拟结果
        "tsp": tsp,  # TSP 指标
        "tried": tried,  # 尝试次数
    }  # 返回


# ---------------------------------------------------------------------------
# 八、预算
# ---------------------------------------------------------------------------


def build_budget(days, prefs):
    """汇总门票、餐饮、交通与 8% 弹性，输出明细与是否超预算。"""
    tickets = 0.0  # 门票合计
    transport = 0.0  # 交通合计
    meals = 0.0  # 餐饮合计
    for day in days:  # 遍历每天
        for ev in day["events"]:  # 遍历事件
            if ev["type"] == "visit":  # 门票
                tickets += ev.get("ticket", 0)  # 累加
            elif ev["type"] == "travel":  # 交通
                transport += ev.get("km", 0) * 2.1 + 2.0  # 按约 2.1 元/公里 + 起步价估算
            elif ev["type"] == "meal":  # 餐饮
                meals += ev.get("cost", 45)  # 累加餐标
    buffer = (tickets + transport + meals) * 0.08  # 弹性预算（纪念品/临时打车）
    total = round(tickets + transport + meals + buffer, 1)  # 合计
    remaining = round(prefs["budget"] - total, 1)  # 剩余
    items = [
        {"key_en": "Tickets", "key_zh": "门票", "amount": round(tickets, 1)},
        {"key_en": "Local transport", "key_zh": "市内交通", "amount": round(transport, 1)},
        {"key_en": "Meals", "key_zh": "餐饮", "amount": round(meals, 1)},
        {"key_en": "Buffer (8%)", "key_zh": "弹性 8%", "amount": round(buffer, 1)},
    ]
    return {
        "total": total,  # 总花费
        "budget": prefs["budget"],  # 用户预算
        "remaining": remaining,  # 剩余
        "over": remaining < 0,  # 是否超支
        "items": items,  # 明细
        "per_day": round(total / max(1, len(days)), 1),  # 日均
    }  # 返回


# ---------------------------------------------------------------------------
# 九、地图投影
# ---------------------------------------------------------------------------


def build_map(days):
    """把经纬度投影到 0~100 的 SVG 坐标系，输出节点、A* 折线与湖面。"""
    lat_min, lat_max = GRID["lat_min"], GRID["lat_max"]  # 纬度范围
    lon_min, lon_max = GRID["lon_min"], GRID["lon_max"]  # 经度范围

    def project(lat, lon):  # 投影函数
        x = (lon - lon_min) / (lon_max - lon_min) * 100.0  # 经度 → x
        y = (lat_max - lat) / (lat_max - lat_min) * 100.0  # 纬度 → y（北在上）
        return [round(x, 2), round(y, 2)]  # 保留两位小数

    node_map = {}  # id -> 显示节点
    legs = []  # 每天的折线
    for day in days:  # 遍历每天
        points = []  # 当天折线点
        order = 0  # 当天顺序号
        for ev in day["events"]:  # 遍历事件
            if ev["type"] == "visit":  # 景点事件
                item = ATTRACTION_INDEX[ev["attraction_id"]]  # 取景点
                xy = project(item["lat"], item["lon"])  # 投影
                order += 1  # 序号
                node_map[item["id"]] = {
                    "id": item["id"], "x": xy[0], "y": xy[1],  # 坐标
                    "en": item["en"], "zh": item["zh"],  # 名称
                    "day": day["day"], "order": order, "crowd": ev.get("crowd", 0),  # 归属与拥挤度
                }
                points.append(xy)  # 加入折线
            elif ev["type"] == "travel" and ev.get("km"):  # 交通事件
                leg = travel_between(_node_id_by_name(ev["from_en"]), _node_id_by_name(ev["to_en"]))  # 取 A* 折线
                for latlon in leg["polyline"]:  # 遍历折线点
                    points.append(project(latlon[0], latlon[1]))  # 投影
        legs.append({"day": day["day"], "points": points})  # 记录当天折线
    lake_xy = project(LAKE["lat"], LAKE["lon"])  # 湖心投影
    rx = LAKE["r_lon"] / (lon_max - lon_min) * 100.0  # 湖面横向半径（百分比）
    ry = LAKE["r_lat"] / (lat_max - lat_min) * 100.0  # 湖面纵向半径
    return {
        "nodes": list(node_map.values()),  # 全部节点
        "legs": legs,  # 每天折线
        "lake": {"cx": lake_xy[0], "cy": lake_xy[1], "rx": round(rx, 2), "ry": round(ry, 2)},  # 湖面椭圆
        "grid": {"rows": GRID["rows"], "cols": GRID["cols"]},  # 栅格规模（说明 A* 搜索空间）
    }  # 返回


_NODE_BY_NAME = {}  # 英文名 → id 的反查表（地图折线需要）
for _nid, _node in NODES.items():  # 构建反查
    _NODE_BY_NAME[_node["en"]] = _nid  # 记录英文名


def _node_id_by_name(name):
    """英文名反查节点 id；找不到时回退到酒店，保证不会抛异常。"""
    return _NODE_BY_NAME.get(name, "h1")  # 默认回退


# ---------------------------------------------------------------------------
# 十、主规划函数
# ---------------------------------------------------------------------------


def plan_trip(payload):
    """完整规划流程：偏好 → 选点 → TSP → 调度 → 预算 → 地图 → 解释文案。"""
    prefs = _prefs(payload)  # 规范化输入
    pace = PACES[prefs["pace"]]  # 节奏
    used = set()  # 已安排景点
    days = []  # 逐日结果
    total_expanded = 0  # A* 展开累计
    improvement_total = 0.0  # TSP 改进累计
    tried_total = 0  # 调度尝试次数
    for day_no in range(1, prefs["days"] + 1):  # 逐天规划
        picked = pick_day_pool(prefs, used, pace["stops"])  # 选点
        if not picked:  # 没有更多景点
            break  # 结束
        scheduled = schedule_day(picked, prefs, day_no)  # 调度
        order = scheduled["order"]  # 最优顺序
        sim = scheduled["sim"]  # 模拟结果
        # 若结束过晚，逐步去掉最远的一个景点重新排（启发式剪枝）
        guard = 0  # 保护计数器
        while sim["end_hour"] > pace["end"] and len(order) > 2 and guard < 6:  # 超时且还可再减
            worst = None  # 最远的一段
            worst_key = -1  # 记录键
            prev = prefs["hotel"]  # 从酒店开始
            for aid in order:  # 遍历顺序
                leg = travel_between(prev, aid)  # 交通
                if leg["minutes"] > worst_key:  # 更远
                    worst_key = leg["minutes"]  # 更新
                    worst = aid  # 记录景点
                prev = aid  # 前进
            if worst is None:  # 没找到
                break  # 退出
            order = [a for a in order if a != worst]  # 去掉最远景点
            sim = simulate_day(order, prefs, day_no)  # 重新模拟
            guard += 1  # 计数
        for aid in order:  # 记录已用景点
            used.add(aid)  # 集合去重
        total_expanded += sim["expanded"] + len(scheduled["tsp"]["legs"])  # 累计 A* 工作量（交通段 + TSP 段）
        improvement_total += scheduled["tsp"]["improvement"]  # 累计改进率
        tried_total += scheduled["tried"]  # 累计尝试
        visits = [ev for ev in sim["events"] if ev["type"] == "visit"]  # 当天景点事件
        title_en = "Day %d · %s" % (day_no, ", ".join([v["to_en"] for v in visits[:3]]))  # 英文标题
        title_zh = "第 %d 天 · %s" % (day_no, "、".join([v["to_zh"] for v in visits[:3]]))  # 中文标题
        days.append({
            "day": day_no,  # 天数
            "title_en": title_en, "title_zh": title_zh,  # 标题
            "events": sim["events"],  # 时间线
            "warnings": sim["warnings"],  # 告警
            "start": _fmt(scheduled["start"]),  # 出发时刻
            "end": _fmt(sim["end_hour"]),  # 结束时刻
            "travel_minutes": sim["travel_minutes"],  # 交通时长
            "travel_km": sim["travel_km"],  # 交通里程
            "crowd_avg": sim["crowd_avg"],  # 平均人流
            "stops": len(visits),  # 景点数量
            "tsp_nn": scheduled["tsp"]["nn_minutes"],  # 最近邻时长
            "tsp_opt": scheduled["tsp"]["opt_minutes"],  # 2-opt 时长
            "tsp_improvement": scheduled["tsp"]["improvement"],  # 改进率
            "order": order,  # 顺序
        })
    budget = build_budget(days, prefs)  # 预算
    map_data = build_map(days)  # 地图
    crowd_alerts = []  # 拥挤提示集合
    for day in days:  # 收集告警
        for w in day["warnings"]:  # 遍历
            crowd_alerts.append({"day": day["day"], "en": w["en"], "zh": w["zh"], "kind": w["kind"]})  # 加入
    visits_total = sum(d["stops"] for d in days)  # 总景点数
    summary_en = ("%d day(s), %d stops, %d km of local transport, busy index %d/100. "
                  "TSP 2-opt cut %d minutes of travel; the scheduler tried %d variants.") % (
                     len(days), visits_total, sum(d["travel_km"] for d in days),
                     int(sum(d["crowd_avg"] for d in days) / max(1, len(days))),
                     sum(d["tsp_nn"] - d["tsp_opt"] for d in days), tried_total)  # 英文摘要
    summary_zh = ("共 %d 天、%d 个景点，市内交通 %d 公里，平均人流 %d/100。"
                  "TSP 2-opt 减少 %d 分钟车程；调度器比较了 %d 个方案。") % (
                     len(days), visits_total, sum(d["travel_km"] for d in days),
                     int(sum(d["crowd_avg"] for d in days) / max(1, len(days))),
                     sum(d["tsp_nn"] - d["tsp_opt"] for d in days), tried_total)  # 中文摘要
    tips_en = [
        "Start before 8:30 — West Lake is calm and the light is best.",
        "Buy Lingyin + Leifeng tickets together to skip one queue.",
        "Metro Line 1 connects the canal, Wulin Square and Hefang Street.",
        "Book Songcheng tickets online the day before; the evening show sells out.",
    ]  # 英文贴士
    tips_zh = [
        "8:30 前出发：西湖人少、光线也最好。",
        "灵隐寺与雷峰塔联票可以少排一次队。",
        "地铁 1 号线串起运河、武林广场与河坊街。",
        "宋城演出常满座，提前一天线上购票。",
    ]  # 中文贴士
    return {
        "days": days,  # 逐日行程
        "summary_en": summary_en, "summary_zh": summary_zh,  # 摘要
        "budget": budget,  # 预算
        "map": map_data,  # 地图
        "alerts": crowd_alerts[:10],  # 告警（最多 10 条）
        "tips_en": tips_en, "tips_zh": tips_zh,  # 通用贴士
        "algo": {  # 算法可解释信息
            "astar_expanded": total_expanded,  # A* 展开节点
            "astar_nodes": GRID["rows"] * GRID["cols"],  # 栅格总格数
            "tsp_improvement": round(improvement_total / max(1, len(days)), 1),  # 平均改进率
            "schedule_variants": tried_total,  # 调度尝试次数
            "regression_r2": {k: crowd_model(k)["r2"] for k in list(ATTRACTION_INDEX)[:6]},  # 回归 R² 抽样
        },
        "prefs": {  # 回显偏好
            "days": prefs["days"], "pace": prefs["pace"], "companions": prefs["companions"],
            "interests": prefs["interests"], "budget": prefs["budget"], "hotel": prefs["hotel"],
            "start_hour": prefs["start_hour"], "pace_en": pace["en"], "pace_zh": pace["zh"],
        },
    }  # 返回


# ---------------------------------------------------------------------------
# 十一、路由
# ---------------------------------------------------------------------------


def _store():
    """从 Flask 扩展中取出共享数据仓库实例。"""
    return current_app.extensions["store"]  # Store 实例


def _current_user():
    """解析当前用户（Authorization 头优先，其次 Cookie）；游客返回 None。"""
    header = request.headers.get("Authorization", "")  # 读取请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/attractions")
def list_attractions():
    """返回 18 个景点（含人流曲线）、酒店、兴趣标签与节奏档位。"""
    items = []  # 结果容器
    for a in ATTRACTIONS:  # 遍历景点
        model = crowd_model(a["id"])  # 取回归模型
        items.append({
            "id": a["id"], "en": a["en"], "zh": a["zh"],  # 名称
            "lat": a["lat"], "lon": a["lon"],  # 坐标
            "dur": a["dur"], "open": a["open"], "close": a["close"],  # 时长与开放时间
            "open_text": _fmt(a["open"]), "close_text": _fmt(a["close"]),  # 可读时间
            "ticket": a["ticket"], "tags": a["tags"], "audience": a["audience"],  # 门票与标签
            "walk": a["walk"], "indoor": a["indoor"], "rating": a["rating"],  # 强度与口碑
            "crowd": a["crowd"], "peak_hour": a["peak_hour"],  # 人流曲线
            "r2": model["r2"] if model else 0,  # 回归拟合优度
            "best": best_window(a["id"]),  # 最佳时段
        })
    return jsonify({"ok": True, "data": {  # 统一响应
        "attractions": items,  # 景点
        "hotels": HOTELS,  # 酒店
        "interests": INTERESTS,  # 兴趣标签
        "paces": [{"id": k, "en": v["en"], "zh": v["zh"], "label_en": v["label_en"], "label_zh": v["label_zh"],
                   "stops": v["stops"]} for k, v in PACES.items()],  # 节奏
        "companions": [{"id": k, "en": v["en"], "zh": v["zh"]} for k, v in COMPANIONS.items()],  # 同行人
    }})


@bp.get("/engine/crowd")
def crowd():
    """预测指定景点在某小时的人流；不传参数时返回该景点全天曲线与回归指标。"""
    aid = request.args.get("attraction") or "west_lake"  # 景点
    if aid not in ATTRACTION_INDEX:  # 非法 id
        return jsonify({"ok": False, "error": "unknown attraction"}), 404  # 返回 404
    hour_text = request.args.get("hour")  # 小时参数
    item = ATTRACTION_INDEX[aid]  # 景点数据
    model = crowd_model(aid)  # 回归模型
    series = []  # 全天序列
    for h in range(24):  # 逐个整点
        pred = predict_crowd(aid, h)  # 预测
        series.append({
            "hour": h, "label": "%02d:00" % h,  # 时刻
            "raw": item["crowd"][h],  # 历史观测
            "pred": pred["index"],  # 回归预测
            "level_en": pred["level_en"], "level_zh": pred["level_zh"],  # 等级
        })
    if hour_text is None:  # 未指定小时
        return jsonify({"ok": True, "data": {  # 返回全天
            "attraction": aid, "en": item["en"], "zh": item["zh"],  # 景点名
            "series": series, "model": {"coef": model["coef"], "intercept": model["intercept"], "r2": model["r2"],
                                        "residual_std": model["residual_std"]},  # 模型
            "best": best_window(aid),  # 最佳窗口
            "peak_hour": item["peak_hour"],  # 峰值
        }})
    try:  # 解析小时
        hour = float(hour_text)  # 允许小数（如 14.5）
    except ValueError:  # 非法
        return jsonify({"ok": False, "error": "hour must be a number"}), 400  # 400
    hour = max(0.0, min(23.0, hour))  # 夹到 0~23
    pred = predict_crowd(aid, hour)  # 预测
    return jsonify({"ok": True, "data": {  # 返回单点
        "attraction": aid, "en": item["en"], "zh": item["zh"], "hour": hour,  # 基本信息
        "index": pred["index"], "level_en": pred["level_en"], "level_zh": pred["level_zh"],  # 预测结果
        "history": item["crowd"][int(hour)],  # 该整点历史值
        "best": best_window(aid),  # 最佳窗口
        "peak_hour": item["peak_hour"],  # 峰值时刻
        "series": series,  # 便于前端画图
        "model": {"r2": model["r2"], "coef": model["coef"]},  # 模型指标
    }})


@bp.post("/engine/plan")
def plan():
    """执行一次完整规划，并为登录用户保存历史。"""
    data = request.get_json(silent=True) or {}  # 解析请求
    try:  # 计算可能抛异常
        result = plan_trip(data)  # 规划
    except Exception as exc:  # 兜底
        return jsonify({"ok": False, "error": "planning failed: %s" % str(exc)[:120]}), 400  # 返回可读错误
    user = _current_user()  # 当前用户
    if user:  # 登录用户存历史
        _store().add_record(user["id"], "trip_plan", {  # 写记录
            "days": result["prefs"]["days"],  # 天数
            "pace": result["prefs"]["pace"],  # 节奏
            "budget": result["budget"]["total"],  # 花费
            "summary_en": result["summary_en"],  # 英文摘要
            "summary_zh": result["summary_zh"],  # 中文摘要
            "payload": data,  # 原始输入，便于复现
        })
        _store().log(user["username"], "trip_plan",
                     {"days": result["prefs"]["days"], "total": result["budget"]["total"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回结果


@bp.get("/engine/history")
def history():
    """返回当前用户的规划历史（最新在前）。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空历史
    records = _store().list_records(user_id=user["id"], kind="trip_plan", limit=20)  # 查询
    items = []  # 结果容器
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 载荷
        items.append({
            "id": r["id"],  # 记录 id
            "at": r["created_at"],  # 时间
            "days": payload.get("days"),  # 天数
            "pace": payload.get("pace"),  # 节奏
            "budget": payload.get("budget"),  # 花费
            "summary_en": payload.get("summary_en"),  # 英文摘要
            "summary_zh": payload.get("summary_zh"),  # 中文摘要
            "input": payload.get("payload"),  # 原始输入
        })
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回


@bp.get("/engine/options")
def options():
    """表单初始化数据：酒店、兴趣、节奏、同行人（供前端下拉框使用）。"""
    return jsonify({"ok": True, "data": {  # 统一响应
        "hotels": HOTELS,  # 酒店
        "interests": INTERESTS,  # 兴趣
        "paces": [{"id": k, "en": v["en"], "zh": v["zh"]} for k, v in PACES.items()],  # 节奏
        "companions": [{"id": k, "en": v["en"], "zh": v["zh"]} for k, v in COMPANIONS.items()],  # 同行人
        "attractions": [{"id": a["id"], "en": a["en"], "zh": a["zh"], "lat": a["lat"], "lon": a["lon"]} for a in
                        ATTRACTIONS],  # 简要景点表
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
    }})
