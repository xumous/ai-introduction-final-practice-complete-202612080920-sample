# -*- coding: utf-8 -*-
"""domain/engine.py —— “无障碍出行导航助手”的业务大脑。

本项目要解决的真实问题：
    同一条街道对轮椅使用者、视障者、老年人来说并不是“同一条路”。
    台阶对轮椅是墙、盲道对视障者是路标、长距离无休息点对老人是负担。
    所以导航不能只求“最短”，必须在“可通行约束”下求“对这个人最优”。

用到的 AI / 算法（课程知识点映射）：
1. A* 启发式搜索：在带权栅格上找最优路径，启发函数用曼哈顿距离乘最小步长代价，
   保证可采纳（admissible），因此第一次弹出终点时一定是最优解；
2. 约束满足（CSP）：把“每种身份允许走哪些地形”编码成变量域，路径必须落在域内；
   再用全局约束（无台阶、必须经电梯、盲道覆盖率、休息点间距）验收结果；
3. 朴素贝叶斯文本分类：市民上报的障碍描述（“路面塌陷/积水/共享单车乱停”）自动归类，
   让养护部门知道该派谁去；
4. 规则引擎 + 启发式：紧急程度评分、语音指令分段、地标提示都由确定性规则生成。

工程约定（与 30 项目规范一致）：
- 离线运行，不联网、不调用任何外部地图 API；
- 所有返回字段同时给英文与中文（*_en / *_zh），前端按语言切换；
- 结构统一为 {"ok": True, "data": ...}。
"""

# ---------------------------------------------------------------- 标准库与共享库
import threading  # 障碍物表会被多线程请求同时读写，用锁保护
import random  # 随机生成“传感器上报的临时障碍”，固定种子保证可复现
import time  # 记录障碍上报时间戳
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求/响应对象

from core.mini_ai import naive_bayes_fit, naive_bayes_predict, mean  # 朴素贝叶斯分类器与均值工具
from core.ai_logic import astar_grid, tokenize  # 基线 A*（可通行 0/1）与中英混合分词

# 蓝图对象：core/server.py 会把它挂到 /api 下，所以真实路径是 /api/engine/...
bp = Blueprint("access_nav_engine", __name__)  # 蓝图名必须全局唯一

# ---------------------------------------------------------------------------
# 一、地图与地形定义
# ---------------------------------------------------------------------------
# 地图用 12 行 × 12 列的字符画描述，改造街道时只改字符串，算法完全不用动。
# 字符含义见 TERRAIN；'A' 是入口（起点），'G' 是目的地。
MAP_ROWS = [  # 12 行字符画
    "A..#...T....",  # 第 0 行：入口、平整路、北广场无障碍卫生间
    "#.#.#.##..B.",  # 第 1 行：盲道段（B）
    "#...#BBBB#..",  # 第 2 行：中央走廊（中段铺盲道）
    "#.T.#.##...B",  # 第 3 行：西翼卫生间 + 盲道
    "..#....#.#..",  # 第 4 行：靠近电梯厅的通道
    "######S###E#",  # 第 5 行：隔离带，唯一缺口是楼梯(S)与电梯(E)
    "..#...BBR...",  # 第 6 行：庭院前的盲道引导带 + 休息区(R)
    "#.##.##.##B.",  # 第 7 行：南侧步行街
    "#....#...#..",  # 第 8 行：绿化带旁通道
    "#.##.#.T.#.B",  # 第 9 行：南展厅卫生间
    "#..#...#...#",  # 第 10 行：靠近出口的最后一段
    "#..#...#..G.",  # 第 11 行：目的地 G
]  # 地图结束

START = (0, 0)  # 入口坐标（行, 列）
GOAL = (11, 10)  # 目的地坐标

# 地形元数据：id 用于算法判断，en/zh 用于界面，walk 表示“基础可走”（不含动态障碍）
TERRAIN = {  # 字符 -> 地形定义
    "A": {"id": "road", "icon": "▲", "en": "Entrance plaza", "zh": "入口广场", "walk": True},
    "G": {"id": "road", "icon": "◎", "en": "Destination", "zh": "目的地", "walk": True},
    ".": {"id": "road", "icon": "", "en": "Paved walkway", "zh": "平整人行道", "walk": True},
    "B": {"id": "tactile", "icon": "⠿", "en": "Tactile paving", "zh": "盲道", "walk": True},
    "S": {"id": "stairs", "icon": "⇕", "en": "Stairs", "zh": "台阶", "walk": True},
    "E": {"id": "elevator", "icon": "⇗", "en": "Elevator", "zh": "电梯", "walk": True},
    "T": {"id": "toilet", "icon": "WC", "en": "Accessible restroom", "zh": "无障碍卫生间", "walk": True},
    "R": {"id": "rest", "icon": "▤", "en": "Rest area", "zh": "休息区", "walk": True},
    "#": {"id": "wall", "icon": "", "en": "Building / wall", "zh": "建筑 / 围墙", "walk": False},
    "X": {"id": "obstacle", "icon": "✕", "en": "Reported obstacle", "zh": "上报障碍", "walk": False},
}  # 地形表结束

# 三种身份（建模为不同的“代价函数 + 约束集”，这是本项目最核心的设计）
PROFILES = {  # 身份定义
    "wheelchair": {  # 轮椅使用者
        "en": "Wheelchair user",  # 英文名
        "zh": "轮椅使用者",  # 中文名
        "icon": "♿",  # 界面图标
        "desc_en": "Stairs are hard constraints: never allowed. Elevators are the only level change.",  # 英文说明
        "desc_zh": "台阶是硬约束：绝不通行；垂直移动只能依赖电梯。",  # 中文说明
    },
    "visually_impaired": {  # 视障者
        "en": "Visually impaired",  # 英文名
        "zh": "视障出行者",  # 中文名
        "icon": "🦯",  # 图标
        "desc_en": "Tactile paving is strongly preferred; stairs allowed but discouraged.",  # 说明
        "desc_zh": "强烈优先盲道；台阶允许但代价高。",  # 中文说明
    },
    "elderly": {  # 老年人
        "en": "Older adult",  # 英文名
        "zh": "老年出行者",  # 中文名
        "icon": "🧓",  # 图标
        "desc_en": "Avoid stairs and long stretches without rest areas; prefers benches.",  # 说明
        "desc_zh": "尽量避开台阶与长时间无休息点路段，优先靠近座椅。",  # 中文说明
    },
}  # 身份表结束

# 地形代价矩阵：None 表示该身份完全不能进入（硬约束），数值越大越不情愿（软约束）
COSTS = {  # 身份 -> 地形 -> 代价
    "wheelchair": {"road": 1.0, "tactile": 1.25, "elevator": 1.6, "stairs": None,
                   "toilet": 1.0, "rest": 1.0, "wall": None, "obstacle": None},
    "visually_impaired": {"road": 1.0, "tactile": 0.62, "elevator": 2.0, "stairs": 1.8,
                          "toilet": 1.0, "rest": 1.0, "wall": None, "obstacle": None},
    "elderly": {"road": 1.0, "tactile": 0.9, "elevator": 2.6, "stairs": 4.0,
                "toilet": 1.0, "rest": 0.8, "wall": None, "obstacle": None},
}  # 代价表结束

MIN_STEP_COST = min(v for table in COSTS.values() for v in table.values() if v)  # 全局最小代价 0.62，用于放缩启发函数
CELL_METERS = 6  # 每格代表 6 米，用于把“格子数”换成“米”，语音播报才自然

# 无障碍设施静态数据（坐标必须与地图上的 T / E / B / R 对上）
FACILITIES = [  # 设施清单
    {"id": "f1", "type": "toilet", "cell": [0, 7], "name_en": "Accessible restroom · North Plaza",
     "name_zh": "无障碍卫生间 · 北广场", "floor": 1, "hours": "07:00-22:00",
     "detail_en": "Grab bars both sides, 90 cm door, emergency pull cord, baby care table.",
     "detail_zh": "两侧扶手、90 厘米门宽、紧急拉绳、婴儿护理台。"},
    {"id": "f2", "type": "toilet", "cell": [3, 2], "name_en": "Accessible restroom · West Wing",
     "name_zh": "无障碍卫生间 · 西翼", "floor": 1, "hours": "07:00-21:30",
     "detail_en": "Wheelchair turning circle 1.5 m, lowered sink, non-slip floor.",
     "detail_zh": "1.5 米轮椅回转空间、低位洗手台、防滑地面。"},
    {"id": "f3", "type": "toilet", "cell": [9, 7], "name_en": "Accessible restroom · South Gallery",
     "name_zh": "无障碍卫生间 · 南展厅", "floor": 2, "hours": "09:00-20:00",
     "detail_en": "Inside the gallery; ask staff for the key card after 20:00.",
     "detail_zh": "位于展厅内部；20:00 后需向工作人员索取钥匙卡。"},
    {"id": "f4", "type": "elevator", "cell": [5, 10], "name_en": "Elevator · East Gate",
     "name_zh": "电梯 · 东门", "floor": 1, "hours": "24 hours",
     "detail_en": "Only step-free vertical link between north and south districts; braille buttons, voice floor announcement.",
     "detail_zh": "南北区之间唯一的无台阶垂直通道；盲文按钮 + 语音报层。"},
    {"id": "f5", "type": "tactile", "cell": [7, 10], "name_en": "Tactile guide path · South Walk",
     "name_zh": "盲道引导带 · 南步行街", "floor": 1, "hours": "24 hours",
     "detail_en": "Continuous tactile strip with warning dots before every crossing.",
     "detail_zh": "连续盲道，每个路口前设提示点。"},
    {"id": "f6", "type": "rest", "cell": [6, 8], "name_en": "Rest area · Central Court",
     "name_zh": "休息区 · 中央庭院", "floor": 1, "hours": "06:00-22:00",
     "detail_en": "Benches with armrests, shade, drinking fountain at wheelchair height.",
     "detail_zh": "带扶手长椅、遮阴、轮椅高度直饮水。"},
]  # 设施清单结束

# 动态障碍表：运行期由“传感器/市民上报”写入，进程内共享；用锁保证线程安全
OBSTACLES = []  # 每项 {id, cell, category, severity, description, at}
_OBSTACLE_LOCK = threading.Lock()  # 操作障碍表时必须持锁
_OBSTACLE_SEQ = [0]  # 用单元素列表模拟自增主键（避免 global 声明过多）


# ---------------------------------------------------------------------------
# 二、地图工具函数
# ---------------------------------------------------------------------------

def _grid_types():  # 生成“地形 id”二维表
    """把字符画翻译成算法可用的地形 id 矩阵，并叠加动态障碍。"""
    table = []  # 结果矩阵
    for row_text in MAP_ROWS:  # 逐行扫描
        row = []  # 当前行
        for ch in row_text:  # 逐列扫描
            row.append(TERRAIN[ch]["id"])  # 字符 -> 地形 id
        table.append(row)  # 加入矩阵
    with _OBSTACLE_LOCK:  # 读取障碍需要加锁
        for item in OBSTACLES:  # 遍历已上报障碍
            r, c = item["cell"]  # 障碍坐标
            if (r, c) not in (START, GOAL):  # 起点终点不允许被堵死
                table[r][c] = "obstacle"  # 覆盖为障碍地形
    return table  # 返回矩阵


def _passable_matrix(profile):  # 生成 0/1 可通行矩阵
    """0 可走、1 不可走；用于基线 A*（不考虑软约束）与连通性判断。"""
    costs = COSTS[profile]  # 当前身份的代价表
    matrix = []  # 结果矩阵
    for row in _grid_types():  # 遍历地形矩阵
        matrix.append([1 if costs.get(cell) is None else 0 for cell in row])  # 代价为 None 即不可走
    return matrix  # 返回


def _astar_weighted(types, start, goal, profile):  # 带约束的加权 A*
    """在“地形 id 矩阵”上跑 A*，返回路径、代价、访问节点数与访问轨迹。

    启发函数 h = 曼哈顿距离 × 全局最小代价：因为每走一步的真实代价都 ≥ 最小代价，
    所以 h 永远不会高估剩余代价（可采纳），A* 找到的路径就是最优的。
    """
    import heapq  # 局部导入更直观：这就是优先队列（小顶堆）
    costs = COSTS[profile]  # 当前身份的代价表
    rows, cols = len(types), len(types[0])  # 地图尺寸
    limit = costs.get(types[start[0]][start[1]])  # 起点是否允许该身份进入
    if limit is None:  # 起点本身不可走
        return {"path": [], "cost": None, "explored": [], "expanded": 0}  # 直接失败
    goal_h = lambda pos: MIN_STEP_COST * (abs(pos[0] - goal[0]) + abs(pos[1] - goal[1]))  # 可采纳启发函数
    heap = [(goal_h(start), 0.0, start)]  # (f, g, 坐标)
    best = {start: 0.0}  # 已知最优 g 值表
    parent = {}  # 父节点表，用于回溯路径
    explored = []  # 访问顺序（前端可画“搜索过的格子”）
    closed = set()  # 已确定最优的节点
    while heap:  # 队列非空
        f, g, cur = heapq.heappop(heap)  # 弹出 f 最小的节点
        if cur in closed:  # 已经处理过
            continue  # 跳过重复项
        closed.add(cur)  # 标记已处理
        explored.append([cur[0], cur[1]])  # 记录访问轨迹
        if cur == goal:  # 到达终点即可回退
            path = [cur]  # 路径从终点开始
            while cur in parent:  # 沿着父指针回走
                cur = parent[cur]  # 上一步
                path.append(cur)  # 加入路径
            path.reverse()  # 反转成起点 -> 终点
            return {"path": path, "cost": round(g, 4), "explored": explored, "expanded": len(closed)}  # 返回结果
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):  # 四邻域扩展（不穿斜角，轮椅更真实）
            nr, nc = cur[0] + dr, cur[1] + dc  # 邻居坐标
            if not (0 <= nr < rows and 0 <= nc < cols):  # 越界
                continue  # 丢弃
            step_cost = costs.get(types[nr][nc])  # 该地形的代价
            if step_cost is None:  # 该身份不能进入（硬约束）
                continue  # 丢弃
            ng = g + step_cost  # 新累计代价
            nxt = (nr, nc)  # 邻居元组
            if ng < best.get(nxt, 1e18):  # 发现更优路径
                best[nxt] = ng  # 更新最优 g
                parent[nxt] = cur  # 记录父节点
                heapq.heappush(heap, (ng + goal_h(nxt), ng, nxt))  # 入堆等待扩展
    return {"path": [], "cost": None, "explored": explored, "expanded": len(closed)}  # 队列空 = 不可达


def _summarize_steps(path, profile):  # 把栅格路径翻译成人类/语音指令
    """按方向合并连续格子，输出“向北 24 米，右转”这类可朗读的分段指令。"""
    if len(path) < 2:  # 路径太短无需分段
        return []  # 空列表
    dirs = {(-1, 0): "N", (1, 0): "S", (0, 1): "E", (0, -1): "W"}  # 位移 -> 方向
    dir_en = {"N": "north", "S": "south", "E": "east", "W": "west"}  # 英文方向
    dir_zh = {"N": "向北", "S": "向南", "E": "向东", "W": "向西"}  # 中文方向
    # 右转/左转的映射：站在当前朝向上，新方向在右手边还是左手边
    right_of = {"N": "E", "E": "S", "S": "W", "W": "N"}  # 右转后的朝向
    turn_en = {("N", "N"): "continue straight", ("S", "S"): "continue straight",
               ("E", "E"): "continue straight", ("W", "W"): "continue straight",
               ("N", "E"): "turn right", ("E", "S"): "turn right", ("S", "W"): "turn right", ("W", "N"): "turn right",
               ("N", "W"): "turn left", ("W", "S"): "turn left", ("S", "E"): "turn left", ("E", "N"): "turn left",
               ("N", "S"): "turn around", ("S", "N"): "turn around", ("E", "W"): "turn around",
               ("W", "E"): "turn around"}  # 英文转向短语
    turn_zh = {("N", "N"): "保持直行", ("S", "S"): "保持直行", ("E", "E"): "保持直行", ("W", "W"): "保持直行",
               ("N", "E"): "右转", ("E", "S"): "右转", ("S", "W"): "右转", ("W", "N"): "右转",
               ("N", "W"): "左转", ("W", "S"): "左转", ("S", "E"): "左转", ("E", "N"): "左转",
               ("N", "S"): "掉头", ("S", "N"): "掉头", ("E", "W"): "掉头", ("W", "E"): "掉头"}  # 中文转向短语
    segments = []  # 分段容器
    prev_dir = None  # 还没走过任何一段
    for i in range(1, len(path)):  # 逐段扫描路径
        delta = (path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1])  # 位移向量
        current = dirs.get(delta)  # 方向字母
        if current is None:  # 异常位移（理论上不会出现）
            continue  # 跳过
        if segments and prev_dir == current:  # 与上一段同向
            segments[-1]["cells"] += 1  # 只累加长度
            segments[-1]["to"] = [path[i][0], path[i][1]]  # 更新终点
        else:  # 新方向 = 新段
            segments.append({"dir": current, "cells": 1,
                             "from": [path[i - 1][0], path[i - 1][1]],
                             "to": [path[i][0], path[i][1]]})  # 创建一段
        prev_dir = current  # 记住当前朝向
    types = _grid_types()  # 取出地形矩阵，用于标注路面
    steps = []  # 指令结果
    last_dir = None  # 上一段的朝向
    for index, seg in enumerate(segments):  # 遍历每一段
        turn_key = (last_dir or seg["dir"], seg["dir"])  # (原朝向, 新朝向)
        surface = types[seg["to"][0]][seg["to"][1]]  # 段落末端的地形
        landmark = _nearest_facility(seg["to"])  # 找 2 格内最近的设施当地标
        distance = seg["cells"] * CELL_METERS  # 格子数换算成米
        surface_en = {"tactile": "on tactile paving", "elevator": "via the elevator",
                      "stairs": "via stairs", "toilet": "past the accessible restroom",
                      "rest": "past the rest area"}.get(surface, "on paved walkway")  # 英文路况说明
        surface_zh = {"tactile": "沿盲道", "elevator": "经电梯", "stairs": "经台阶",
                      "toilet": "经过无障碍卫生间", "rest": "经过休息区"}.get(surface, "沿平整人行道")  # 中文路况
        voice_en = "%s %d metres %s%s." % (turn_en[turn_key], distance, surface_en,
                                           (", landmark: " + landmark["name_en"]) if landmark else "")  # 英文语音
        voice_zh = "%s %d 米，%s%s。" % (turn_zh[turn_key], distance, surface_zh,
                                       ("，地标：" + landmark["name_zh"]) if landmark else "")  # 中文语音
        steps.append({  # 单条指令
            "n": index + 1,  # 序号
            "dir": seg["dir"],  # 方向字母
            "dir_en": dir_en[seg["dir"]],  # 英文方向
            "dir_zh": dir_zh[seg["dir"]],  # 中文方向
            "turn_en": turn_en[turn_key],  # 英文转向
            "turn_zh": turn_zh[turn_key],  # 中文转向
            "distance_m": distance,  # 距离（米）
            "from": seg["from"], "to": seg["to"],  # 起止坐标
            "surface_en": surface_en, "surface_zh": surface_zh,  # 路面说明
            "landmark_en": landmark["name_en"] if landmark else "",  # 地标英文
            "landmark_zh": landmark["name_zh"] if landmark else "",  # 地标中文
            "voice_en": voice_en, "voice_zh": voice_zh,  # 可直接朗读的整句
        })  # 指令结束
        last_dir = seg["dir"]  # 更新朝向
    return steps  # 返回全部指令


def _nearest_facility(cell, radius=2):  # 找附近的无障碍设施
    """返回半径 radius 内最近设施（曼哈顿距离），没有则 None。"""
    best = None  # 目前最优
    best_dist = radius + 1  # 初始距离上界
    for fac in FACILITIES:  # 遍历设施
        dist = abs(fac["cell"][0] - cell[0]) + abs(fac["cell"][1] - cell[1])  # 曼哈顿距离
        if dist <= radius and dist < best_dist:  # 更近
            best, best_dist = fac, dist  # 更新
    return best  # 返回最近设施


def nearest_facility_distance(path):  # 路线上最近的设施距离
    """返回路径上任意格子到任意设施的最小曼哈顿距离（格）。"""
    if not path:  # 空路径
        return 99  # 返回一个大数
    best = 99  # 初始上界
    for r, c in path:  # 遍历路径格子
        for fac in FACILITIES:  # 遍历设施
            dist = abs(fac["cell"][0] - r) + abs(fac["cell"][1] - c)  # 曼哈顿距离
            if dist < best:  # 更近
                best = dist  # 更新
    return best  # 返回最小值


def _constraint_report(path, profile):  # CSP 验收：路径是否满足该身份的约束
    """返回约束列表（每条含是否满足与证据），前端直接渲染成检查清单。"""
    types = _grid_types()  # 地形矩阵
    path_types = [types[r][c] for r, c in path]  # 路径上每一格的地形
    stairs = path_types.count("stairs")  # 台阶格数
    tactile = path_types.count("tactile")  # 盲道格数
    elevator = path_types.count("elevator")  # 电梯格数
    toilet = path_types.count("toilet") + path_types.count("rest")  # 卫生间/休息点格数
    total = max(1, len(path))  # 防除零
    share = round(tactile / float(total), 3)  # 盲道覆盖率
    crosses_barrier = path and min(r for r, _ in path) <= 5 <= max(r for r, _ in path)  # 是否跨过第 5 行隔离带
    # 计算最长“无休息点”连续格数：老人最在意这个
    gap = 0  # 当前连续长度
    longest_gap = 0  # 历史最长
    for t in path_types:  # 遍历路径地形
        if t in ("toilet", "rest"):  # 遇到休息点就清零
            gap = 0  # 重新计数
        else:  # 普通路面
            gap += 1  # 累加
            longest_gap = max(longest_gap, gap)  # 更新最长
    checks = []  # 约束结果
    if profile == "wheelchair":  # 轮椅的硬约束
        checks.append({"id": "no_stairs", "ok": stairs == 0,
                       "en": "Route contains no stairs", "zh": "路线不含台阶",
                       "evidence_en": "stairs on route: %d" % stairs, "evidence_zh": "路线上的台阶格数：%d" % stairs})
        checks.append({"id": "elevator_link", "ok": (elevator >= 1) if crosses_barrier else True,
                       "en": "Vertical change uses the elevator", "zh": "垂直通行使用电梯",
                       "evidence_en": "elevator cells on route: %d" % elevator,
                       "evidence_zh": "路线上的电梯格数：%d" % elevator})
        checks.append({"id": "facility_nearby", "ok": nearest_facility_distance(path) <= 2,
                       "en": "An accessible facility within two cells of the route", "zh": "路线两格内有可用无障碍设施",
                       "evidence_en": "closest facility: %d cells away" % nearest_facility_distance(path),
                       "evidence_zh": "最近的设施距离：%d 格" % nearest_facility_distance(path)})
    elif profile == "visually_impaired":  # 视障者的软约束
        checks.append({"id": "tactile_share", "ok": share >= 0.05,
                       "en": "Tactile paving covers at least 5% of the route", "zh": "盲道覆盖至少 5% 的路线",
                       "evidence_en": "tactile share: %d%%" % round(share * 100),
                       "evidence_zh": "盲道占比：%d%%" % round(share * 100)})
        checks.append({"id": "stairs_limited", "ok": stairs <= 2,
                       "en": "Stairs kept to a minimum", "zh": "台阶数量最少化",
                       "evidence_en": "stairs cells: %d" % stairs, "evidence_zh": "台阶格数：%d" % stairs})
        checks.append({"id": "landmark_rich", "ok": toilet >= 1,
                       "en": "Recognisable landmark available", "zh": "沿途有可识别地标",
                       "evidence_en": "landmark cells: %d" % toilet, "evidence_zh": "地标格数：%d" % toilet})
    else:  # 老年人的软约束
        checks.append({"id": "stairs_limited", "ok": stairs <= 1,
                       "en": "At most one flight of stairs", "zh": "最多经过一段台阶",
                       "evidence_en": "stairs cells: %d" % stairs, "evidence_zh": "台阶格数：%d" % stairs})
        checks.append({"id": "rest_gap", "ok": longest_gap * CELL_METERS <= 120,
                       "en": "No more than 120 m without a rest point", "zh": "连续无休息点不超过 120 米",
                       "evidence_en": "longest gap: %d m" % (longest_gap * CELL_METERS),
                       "evidence_zh": "最长连续距离：%d 米" % (longest_gap * CELL_METERS)})
        checks.append({"id": "bench_on_route", "ok": toilet >= 1,
                       "en": "Bench or restroom on the route", "zh": "沿途有长椅或卫生间",
                       "evidence_en": "rest points: %d" % toilet, "evidence_zh": "休息点数量：%d" % toilet})
    return checks  # 返回检查清单


def _blocked_reason(path, profile):  # 解释“为什么走不通”
    """用可通行矩阵做一次全局检查，给出人话原因，而不是干巴巴的空数组。"""
    if path:  # 有路就不用解释
        return None  # 返回空
    if profile == "wheelchair":  # 轮椅最常见的原因是电梯被堵
        return {"en": "No step-free route: the elevator link or every level crossing is blocked.",
                "zh": "没有无台阶路线：电梯通道或所有水平通道均被阻断。"}
    return {"en": "No route under the current obstacles. Remove an obstacle and try again.",
            "zh": "当前障碍物下无可行路线，请移除障碍后重试。"}


# ---------------------------------------------------------------------------
# 三、障碍上报的朴素贝叶斯分类器
# ---------------------------------------------------------------------------
# 训练语料：每条是“上报描述”，标签是养护部门要派的人。文本同时包含中英文关键词，
# 因为 demo 用户可能用任意语言输入；tokenize 会把中文拆成单字，所以两语都能匹配。
OBSTACLE_CORPUS = [  # (描述, 类别)
    ("construction barrier roadwork closed fence 施工 围挡 封闭 挖路", "construction"),
    ("temporary fence works detour 临时 施工 改道", "construction"),
    ("wet slippery ice spill water rain 湿滑 积水 结冰 洒水", "slippery"),
    ("mud leaves slippery slope 落叶 泥泞 打滑", "slippery"),
    ("broken pavement hole crack uneven tile 破损 坑洞 地砖 翘起", "damaged"),
    ("lift out of service broken elevator 电梯 故障 停运", "damaged"),
    ("tactile paving blocked damaged 盲道 破碎 占用", "damaged"),
    ("bike parked scooter blocking 单车 停放 占道", "parked"),
    ("car parked on ramp 机动车 占用 坡道", "parked"),
    ("crowd queue market stalls 人流 拥堵 摊位", "crowd"),
    ("too many people crowded narrow 拥挤 人多 狭窄", "crowd"),
]  # 语料结束

CATEGORY_META = {  # 类别 -> 展示信息与责任部门
    "construction": {"en": "Construction works", "zh": "施工围挡", "team_en": "Works contractor", "team_zh": "施工方",
                     "action_en": "Publish a detour and check the barrier lighting at night.",
                     "action_zh": "发布绕行方案，并检查夜间围挡照明。"},
    "slippery": {"en": "Slippery surface", "zh": "路面湿滑", "team_en": "Cleaning crew", "team_zh": "保洁班组",
                 "action_en": "Spread anti-slip grit and add a warning sign within 2 hours.",
                 "action_zh": "2 小时内撒防滑砂并加设警示牌。"},
    "damaged": {"en": "Damaged facility", "zh": "设施破损", "team_en": "Maintenance", "team_zh": "设施维修",
                "action_en": "Temporary plate now, permanent repair within 48 hours.",
                "action_zh": "先铺临时钢板，48 小时内永久修复。"},
    "parked": {"en": "Illegal parking", "zh": "违规占道", "team_en": "Patrol", "team_zh": "巡查队",
               "action_en": "Clear the lane and leave an accessible-route notice.",
               "action_zh": "清理通道并张贴无障碍通道告知单。"},
    "crowd": {"en": "Crowding", "zh": "人流拥挤", "team_en": "Venue staff", "team_zh": "场馆运营",
              "action_en": "Open the side gate and route wheelchair users around the queue.",
              "action_zh": "开启侧门，引导轮椅使用者绕开排队区。"},
}  # 类别表结束

NB_MODEL = naive_bayes_fit([tokenize(text) for text, _ in OBSTACLE_CORPUS],  # 用固定语料训练一次
                           [label for _, label in OBSTACLE_CORPUS])  # 标签与文档一一对应

# 严重度规则：出现这些词说明“会直接造成伤害”，优先级必须提高（规则引擎部分）
SEVERITY_KEYWORDS = {  # 关键词 -> 额外严重度
    "hole": 2, "坑洞": 2, "electric": 2, "电线": 2, "glass": 2, "玻璃": 2,
    "ice": 1, "结冰": 1, "water": 1, "积水": 1, "lift": 1, "电梯": 1,
}  # 规则表结束


def classify_obstacle(description, severity_hint=2):  # 障碍分类主函数
    """返回类别、置信度、责任部门与处理建议（双语）。"""
    tokens = tokenize(description or "")  # 分词（中英混合都支持）
    label, scores = naive_bayes_predict(NB_MODEL, tokens)  # 贝叶斯预测
    label = label or "damaged"  # 兜底类别
    # 把对数得分转成概率：先减最大值再取指数，避免数值下溢（softmax 的标准写法）
    top = max(scores.values()) if scores else 0.0  # 最大的对数得分
    exps = {k: pow(2.718281828, v - top) for k, v in scores.items()}  # 相对概率
    total = sum(exps.values()) or 1.0  # 归一化分母
    confidence = round(exps.get(label, 0.0) / total, 3)  # 置信度 0~1
    text = (description or "").lower()  # 规则匹配用的小写文本
    boost = 0  # 关键词带来的严重度加成
    hits = []  # 命中的关键词
    for word, extra in SEVERITY_KEYWORDS.items():  # 遍历关键词
        if word in text:  # 命中
            boost += extra  # 累加
            hits.append(word)  # 记录
    severity = max(1, min(5, int(severity_hint) + boost))  # 严重度夹在 1~5
    meta = CATEGORY_META[label]  # 取类别元信息
    return {  # 返回分类结果
        "category": label,  # 类别 id
        "category_en": meta["en"], "category_zh": meta["zh"],  # 类别名称
        "confidence": confidence,  # 置信度
        "severity": severity,  # 严重度 1~5
        "priority": "high" if severity >= 4 else ("medium" if severity == 3 else "low"),  # 优先级
        "team_en": meta["team_en"], "team_zh": meta["team_zh"],  # 责任部门
        "action_en": meta["action_en"], "action_zh": meta["action_zh"],  # 处理建议
        "keywords": hits,  # 命中的风险关键词
        "scores": {k: round(v, 3) for k, v in scores.items()},  # 各类对数得分（可解释性）
    }  # 结束


# ---------------------------------------------------------------------------
# 四、认证与存储辅助
# ---------------------------------------------------------------------------

def _store():  # 取共享数据仓库
    """Store 实例由 app.py 放进 app.extensions。"""
    return current_app.extensions["store"]  # 返回实例


def _current_user():  # 解析当前登录用户
    """允许游客体验导航，但历史与审计只对登录用户生效。"""
    header = request.headers.get("Authorization", "")  # 读取请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话表


def _route_payload(profile, start, goal):  # 计算完整路线（供多个接口复用）
    """跑 A* + 基线 + 指令 + 约束，组装成前端可直接渲染的结构。"""
    types = _grid_types()  # 当前地形矩阵（含障碍）
    result = _astar_weighted(types, start, goal, profile)  # 带约束 A*
    steps = _summarize_steps(result["path"], profile)  # 生成语音指令
    checks = _constraint_report(result["path"], profile) if result["path"] else []  # CSP 验收
    baseline = astar_grid(_passable_matrix("elderly"), start, goal)  # 基线：只避开墙与障碍（允许台阶）
    baseline_len = len(baseline["path"]) - 1 if baseline["path"] else 0  # 基线步数
    mine_len = len(result["path"]) - 1 if result["path"] else 0  # 本方案步数
    summary_en = ("%s route: %d cells (%.0f m), cost %.2f, %d nodes expanded. Baseline shortest path is %d cells."
                  % (PROFILES[profile]["en"], mine_len, mine_len * CELL_METERS, result["cost"] or 0,
                     result["expanded"], baseline_len)) if result["path"] else _blocked_reason([], profile)[
        "en"]  # 英文摘要
    summary_zh = ("%s路线：%d 个格子（约 %.0f 米），代价 %.2f，扩展 %d 个节点；无条件最短路为 %d 格。"
                  % (PROFILES[profile]["zh"], mine_len, mine_len * CELL_METERS, result["cost"] or 0,
                     result["expanded"], baseline_len)) if result["path"] else _blocked_reason([], profile)[
        "zh"]  # 中文摘要
    return {  # 组装返回
        "profile": profile,  # 身份
        "profile_en": PROFILES[profile]["en"], "profile_zh": PROFILES[profile]["zh"],  # 身份名称
        "start": list(start), "goal": list(goal),  # 起终点
        "path": [[r, c] for r, c in result["path"]],  # 路径坐标
        "cost": result["cost"],  # 总代价
        "expanded": result["expanded"],  # 扩展节点数（搜索效率）
        "explored": result["explored"][:400],  # 访问轨迹（截断，避免响应过大）
        "steps": steps,  # 语音/文字指令
        "constraints": checks,  # 约束验收
        "baseline_cells": baseline_len,  # 基线步数
        "distance_m": mine_len * CELL_METERS,  # 总距离（米）
        "summary_en": summary_en, "summary_zh": summary_zh,  # 摘要
        "ok_route": bool(result["path"]),  # 是否找到路线
        "reason_en": _blocked_reason(result["path"], profile)["en"] if not result["path"] else "",  # 失败原因
        "reason_zh": _blocked_reason(result["path"], profile)["zh"] if not result["path"] else "",  # 失败原因中文
        "cells": len(types) * len(types[0]),  # 地图格子总数
    }  # 返回结束


# ---------------------------------------------------------------------------
# 五、路由
# ---------------------------------------------------------------------------

@bp.get("/engine/map")  # 地图与元数据
def get_map():  # 视图函数
    """返回 12×12 地图、地形图例、身份清单、设施与当前障碍。"""
    types = _grid_types()  # 含障碍的地形矩阵
    cells = []  # 扁平化的格子列表，前端直接 v-for
    for r, row in enumerate(types):  # 遍历行
        for c, terrain in enumerate(row):  # 遍历列
            meta = TERRAIN[{"road": ".", "tactile": "B", "stairs": "S", "elevator": "E",
                            "toilet": "T", "rest": "R", "wall": "#", "obstacle": "X"}[terrain]]  # 反查展示信息
            fac = next((f for f in FACILITIES if f["cell"] == [r, c]), None)  # 该格是否有设施
            cells.append({"r": r, "c": c, "type": terrain, "icon": meta["icon"],
                          "label_en": meta["en"], "label_zh": meta["zh"],
                          "walk": meta["walk"], "facility_id": fac["id"] if fac else ""})  # 单格数据
    with _OBSTACLE_LOCK:  # 加锁复制障碍表
        obstacles = [dict(item) for item in OBSTACLES]  # 浅拷贝
    return jsonify({"ok": True, "data": {  # 统一响应
        "rows": len(types), "cols": len(types[0]),  # 尺寸
        "cells": cells,  # 全部格子
        "start": list(START), "goal": list(GOAL),  # 起终点
        "profiles": [{"id": k, "en": v["en"], "zh": v["zh"], "icon": v["icon"],
                      "desc_en": v["desc_en"], "desc_zh": v["desc_zh"]} for k, v in PROFILES.items()],  # 身份清单
        "terrain": [{"type": k, "en": v["en"], "zh": v["zh"], "icon": v["icon"], "walk": v["walk"]}
                    for k, v in [("road", TERRAIN["."]), ("tactile", TERRAIN["B"]), ("stairs", TERRAIN["S"]),
                                 ("elevator", TERRAIN["E"]), ("toilet", TERRAIN["T"]), ("rest", TERRAIN["R"]),
                                 ("wall", TERRAIN["#"]), ("obstacle", TERRAIN["X"])]],  # 图例
        "facilities": FACILITIES,  # 设施
        "obstacles": obstacles,  # 当前障碍
        "cell_meters": CELL_METERS,  # 每格米数
    }})  # 响应结束


@bp.post("/engine/route")  # 规划路线
def plan_route():  # 视图函数
    """接收身份与起终点，返回带约束的最优路径与逐步指令。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    profile = data.get("profile") or "wheelchair"  # 默认轮椅（最严格）
    if profile not in PROFILES:  # 非法身份
        return jsonify({"ok": False, "error": "unknown profile"}), 400  # 返回 400
    start = data.get("start") or list(START)  # 起点
    goal = data.get("goal") or list(GOAL)  # 终点
    try:  # 坐标必须合法
        start = (int(start[0]), int(start[1]))  # 转元组
        goal = (int(goal[0]), int(goal[1]))  # 转元组
    except (TypeError, ValueError, IndexError):  # 格式错误
        return jsonify({"ok": False, "error": "invalid coordinates"}), 400  # 返回 400
    rows, cols = len(MAP_ROWS), len(MAP_ROWS[0])  # 地图尺寸
    if not (0 <= start[0] < rows and 0 <= start[1] < cols and 0 <= goal[0] < rows and 0 <= goal[1] < cols):  # 越界检查
        return jsonify({"ok": False, "error": "coordinates out of the map"}), 400  # 返回 400
    payload = _route_payload(profile, start, goal)  # 计算路线
    user = _current_user()  # 当前用户
    if user:  # 登录用户才存历史
        _store().add_record(user["id"], "access_route", {  # 写入历史
            "profile": profile, "start": list(start), "goal": list(goal),  # 起终点
            "distance_m": payload["distance_m"], "cost": payload["cost"],  # 关键指标
            "ok_route": payload["ok_route"],  # 是否成功
            "summary_en": payload["summary_en"], "summary_zh": payload["summary_zh"],  # 摘要
        })  # 记录结束
        _store().log(user["username"], "access_route",
                     {"profile": profile, "cells": payload["distance_m"] // CELL_METERS})  # 审计
    return jsonify({"ok": True, "data": payload})  # 返回结果


@bp.post("/engine/obstacle")  # 上报 / 模拟障碍
def add_obstacle():  # 视图函数
    """记录一个障碍（分类 + 严重度），并按当前身份重新规划路线。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    cell = data.get("cell") or []  # 障碍坐标
    try:  # 坐标校验
        r, c = int(cell[0]), int(cell[1])  # 转整数
    except (TypeError, ValueError, IndexError):  # 格式错误
        return jsonify({"ok": False, "error": "cell [row, col] required"}), 400  # 返回 400
    rows, cols = len(MAP_ROWS), len(MAP_ROWS[0])  # 地图尺寸
    if not (0 <= r < rows and 0 <= c < cols):  # 越界
        return jsonify({"ok": False, "error": "cell out of the map"}), 400  # 返回 400
    if (r, c) in (START, GOAL):  # 不允许堵住起终点
        return jsonify({"ok": False, "error": "cannot block the entrance or the destination"}), 400  # 返回 400
    if TERRAIN[MAP_ROWS[r][c]]["id"] == "wall":  # 墙本来就不通
        return jsonify({"ok": False, "error": "that cell is a building, not a walkway"}), 400  # 返回 400
    description = (data.get("description") or "obstacle reported by sensor").strip()[:400]  # 描述文本
    classified = classify_obstacle(description, data.get("severity") or 2)  # 朴素贝叶斯分类
    with _OBSTACLE_LOCK:  # 写障碍表需要加锁
        _OBSTACLE_SEQ[0] += 1  # 自增 id
        obstacle = {"id": _OBSTACLE_SEQ[0], "cell": [r, c], "description": description,  # 组装记录
                    "category": classified["category"], "severity": classified["severity"],  # 分类与严重度
                    "priority": classified["priority"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}  # 时间
        OBSTACLES.append(obstacle)  # 加入全局表
    profile = data.get("profile") or "wheelchair"  # 当前身份
    if profile not in PROFILES:  # 兜底
        profile = "wheelchair"  # 默认轮椅
    start = data.get("start") or list(START)  # 起点
    goal = data.get("goal") or list(GOAL)  # 终点
    reroute = _route_payload(profile, (int(start[0]), int(start[1])), (int(goal[0]), int(goal[1])))  # 重新规划
    user = _current_user()  # 当前用户
    if user:  # 记录历史
        _store().add_record(user["id"], "access_obstacle", {  # 写入记录
            "cell": [r, c], "description": description,  # 坐标与描述
            "category": classified["category"], "severity": classified["severity"],  # 分类结果
            "priority": classified["priority"], "team_en": classified["team_en"],  # 责任部门
            "team_zh": classified["team_zh"], "action_en": classified["action_en"],  # 处理建议
            "action_zh": classified["action_zh"], "confidence": classified["confidence"],  # 置信度
            "rerouted": reroute["ok_route"],  # 是否仍可达
            "detour_cells": reroute["distance_m"] // CELL_METERS,  # 绕行长度
            "summary_en": classified["category_en"] + " at (%d,%d)" % (r, c),  # 英文摘要
            "summary_zh": "(%d,%d) 上报：%s" % (r, c, classified["category_zh"]),  # 中文摘要
        })  # 记录结束
        _store().log(user["username"], "access_obstacle", {"cell": [r, c], "category": classified["category"]})  # 审计
    return jsonify({"ok": True, "data": {"obstacle": obstacle, "classification": classified, "route": reroute}})  # 返回


@bp.post("/engine/obstacle/random")  # 随机传感器障碍
def random_obstacle():  # 视图函数
    """从可走的普通格子中随机挑一个放障碍，模拟实时传感器推送。"""
    data = request.get_json(silent=True) or {}  # 请求体
    seed = data.get("seed")  # 允许指定种子便于复现
    rnd = random.Random(seed if seed is not None else time.time())  # 随机源
    candidates = []  # 候选格子
    for r, row in enumerate(MAP_ROWS):  # 遍历地图
        for c, ch in enumerate(row):  # 遍历列
            if TERRAIN[ch]["id"] in ("road", "tactile") and (r, c) not in (START, GOAL):  # 只挑普通路面
                if not any(item["cell"] == [r, c] for item in OBSTACLES):  # 未被占用
                    candidates.append([r, c])  # 加入候选
    if not candidates:  # 全被堵住
        return jsonify({"ok": False, "error": "no free cell left for a sensor obstacle"}), 400  # 返回 400
    cell = rnd.choice(candidates)  # 随机选一格
    texts = [("sensor: uneven tile crack 地砖 翘起 坑洞", "damaged"),  # 预置描述 1
             ("sensor: water spill slippery 积水 湿滑", "slippery"),  # 预置描述 2
             ("sensor: scooter parked blocking 单车 占道", "parked")]  # 预置描述 3
    text = texts[rnd.randrange(len(texts))][0]  # 随机挑一条
    payload = dict(data)  # 复制请求体
    payload.update({"cell": cell, "description": text, "severity": rnd.choice([2, 3, 4])})  # 覆盖坐标与描述
    return _apply_obstacle(payload)  # 复用统一写入逻辑


def _apply_obstacle(payload):  # 把随机障碍落到地图并重规划
    """与 add_obstacle 相同的核心逻辑，抽出以便复用，避免两处代码漂移。"""
    r, c = payload["cell"]  # 坐标
    description = payload.get("description") or "sensor obstacle"  # 描述
    classified = classify_obstacle(description, payload.get("severity") or 3)  # 分类
    with _OBSTACLE_LOCK:  # 加锁
        _OBSTACLE_SEQ[0] += 1  # 自增
        obstacle = {"id": _OBSTACLE_SEQ[0], "cell": [r, c], "description": description,
                    "category": classified["category"], "severity": classified["severity"],
                    "priority": classified["priority"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}  # 记录
        OBSTACLES.append(obstacle)  # 加入表
    profile = payload.get("profile") or "wheelchair"  # 身份
    if profile not in PROFILES:  # 兜底
        profile = "wheelchair"  # 默认
    start = payload.get("start") or list(START)  # 起点
    goal = payload.get("goal") or list(GOAL)  # 终点
    reroute = _route_payload(profile, (int(start[0]), int(start[1])), (int(goal[0]), int(goal[1])))  # 重规划
    user = _current_user()  # 用户
    if user:  # 存历史
        _store().add_record(user["id"], "access_obstacle", {
            "cell": [r, c], "description": description,
            "category": classified["category"], "severity": classified["severity"],
            "priority": classified["priority"], "team_en": classified["team_en"],
            "team_zh": classified["team_zh"], "action_en": classified["action_en"],
            "action_zh": classified["action_zh"], "confidence": classified["confidence"],
            "rerouted": reroute["ok_route"], "detour_cells": reroute["distance_m"] // CELL_METERS,
            "summary_en": classified["category_en"] + " at (%d,%d)" % (r, c),
            "summary_zh": "(%d,%d) 传感器上报：%s" % (r, c, classified["category_zh"]),
        })  # 记录结束
        _store().log(user["username"], "access_obstacle_random", {"cell": [r, c]})  # 审计
    return jsonify({"ok": True, "data": {"obstacle": obstacle, "classification": classified, "route": reroute}})  # 响应


@bp.post("/engine/obstacle/clear")  # 清空障碍
def clear_obstacles():  # 视图函数
    """清空全部动态障碍，回到初始地图（用于反复演示）。"""
    with _OBSTACLE_LOCK:  # 加锁清空
        count = len(OBSTACLES)  # 记录清掉多少个
        OBSTACLES.clear()  # 清空列表
    user = _current_user()  # 当前用户
    if user:  # 审计
        _store().log(user["username"], "access_obstacle_clear", {"count": count})  # 写日志
    payload = _route_payload("wheelchair", START, GOAL)  # 重新给一条默认路线
    return jsonify({"ok": True, "data": {"cleared": count, "route": payload}})  # 返回


@bp.get("/engine/facilities")  # 设施列表
def list_facilities():  # 视图函数
    """返回设施详情 + 从入口出发的曼哈顿距离，供列表与详情页使用。"""
    items = []  # 结果
    for fac in FACILITIES:  # 遍历设施
        item = dict(fac)  # 复制
        item["distance_m"] = (abs(fac["cell"][0] - START[0]) + abs(fac["cell"][1] - START[1])) * CELL_METERS  # 距离
        item["terrain"] = TERRAIN[MAP_ROWS[fac["cell"][0]][fac["cell"][1]]]["id"]  # 所属地形
        item["accessible_en"] = "Step-free access" if fac["type"] in (
            "toilet", "elevator", "rest") else "Guide path"  # 可达性
        item["accessible_zh"] = "无台阶可达" if fac["type"] in ("toilet", "elevator", "rest") else "引导路径"  # 可达性中文
        items.append(item)  # 加入列表
    items.sort(key=lambda it: it["distance_m"])  # 由近到远排序
    return jsonify({"ok": True, "data": {"facilities": items, "count": len(items)}})  # 返回


@bp.get("/engine/history")  # 历史记录
def history():  # 视图函数
    """返回当前用户的路线与障碍记录，新的在前。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"routes": [], "obstacles": [], "guest": True}})  # 空结果
    routes = _store().list_records(user_id=user["id"], kind="access_route", limit=30)  # 路线记录
    obstacles = _store().list_records(user_id=user["id"], kind="access_obstacle", limit=30)  # 障碍记录
    return jsonify({"ok": True, "data": {  # 组装
        "routes": [{"id": r["id"], "at": r["created_at"], "payload": r["payload"]} for r in routes],  # 路线
        "obstacles": [{"id": o["id"], "at": o["created_at"], "payload": o["payload"]} for o in obstacles],  # 障碍
        "guest": False,  # 非游客
    }})  # 结束


@bp.get("/engine/summary")  # 概览指标
def summary():  # 视图函数
    """给首页统计卡提供数据：各类地形数量、障碍数、平均代价等。"""
    types = _grid_types()  # 地形矩阵
    flat = [cell for row in types for cell in row]  # 拉平
    counts = {}  # 计数器
    for cell in flat:  # 遍历
        counts[cell] = counts.get(cell, 0) + 1  # 累加
    route = _route_payload("wheelchair", START, GOAL)  # 默认轮椅路线
    with _OBSTACLE_LOCK:  # 读障碍数
        obstacle_count = len(OBSTACLES)  # 数量
    return jsonify({"ok": True, "data": {  # 返回
        "counts": counts,  # 地形统计
        "obstacles": obstacle_count,  # 障碍数
        "wheelchair_ok": route["ok_route"],  # 轮椅是否可直达
        "distance_m": route["distance_m"],  # 距离
        "constraints_passed": sum(1 for c in route["constraints"] if c["ok"]),  # 通过的约束数
        "constraints_total": len(route["constraints"]),  # 约束总数
        "facility_count": len(FACILITIES),  # 设施数
        "cell_meters": CELL_METERS,  # 每格米数
    }})  # 结束
