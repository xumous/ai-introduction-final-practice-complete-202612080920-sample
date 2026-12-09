# -*- coding: utf-8 -*-
"""domain/engine.py —— “基于强化学习的资源调度模拟器”（项目 26）的业务核心。

项目要解决的问题（对应《人工智能导论》课程中的“搜索 + 强化学习”章节）：
1. 城市被抽象成 10×10 的网格，格子里可能有建筑（障碍），也可能靠近快递站点（hub）；
2. 不同时段道路拥堵程度不同（早高峰 / 午间 / 晚高峰），因此“每一步的代价”是动态的；
3. 让 Q-Learning 智能体从零开始试错，学会从起点走到终点，并尽量少付拥堵代价；
4. 用 Dijkstra 作为“上帝视角”的最优基线，衡量强化学习到底学到了多好；
5. 支持“突发拥堵注入”（某几个格子临时封路 / 代价飙升），观察双方如何重新规划。

算法清单（全部为真实实现，不是 if-else 假模拟）：
- 表格型 Q-Learning：时序差分更新 Q(s,a) ← Q(s,a) + α[r + γ·maxQ(s') − Q(s,a)]；
- ε-贪婪策略：以概率 ε 随机探索，否则选择当前最优动作；
- Dijkstra 最短路：在带权图上给出精确最优代价，作为基线；
- 线性回归：用 [早高峰强度, 晚高峰强度, 路网中心度] 三个特征拟合“拥堵倍率”，
  这样任意小时、任意格子的代价都能由模型预测出来，而不是写死一张表。

设计原则：
- 所有随机数都来自固定种子的 random.Random，同样参数必然得到同样结果（可复现、可教学）；
- 运行期完全不联网，数据全部由代码生成；
- 所有面向用户的文字都同时提供英文与中文（*_en / *_zh），前端按语言选择。
"""

# 标准库
import math  # 指数函数用于构造“早晚高峰”的钟形曲线
import random  # 固定种子随机数，保证训练可复现

# Flask：蓝图、请求对象、JSON 响应、当前应用（用于取共享 Store）
from flask import Blueprint, request, jsonify, current_app

# 公共算法库：最小二乘线性回归 + 预测 + 决定系数
from core.mini_ai import linear_regression_fit, linear_regression_predict, r2_score
# 公共算法库：Dijkstra 单源最短路（返回距离表与前驱表）
from core.ai_logic import dijkstra

# 蓝图对象：core.server 会把它挂到 /api 前缀，因此真实路径是 /api/engine/...
bp = Blueprint("rl_scheduler_engine", __name__)

# ---------------------------------------------------------------------------
# 一、城市地图的静态定义（固定，保证每次打开看到的是同一座城市）
# ---------------------------------------------------------------------------

ROWS = 10  # 网格行数
COLS = 10  # 网格列数
START = (0, 0)  # 快递员出发点（左上角配送站）
GOAL = (9, 9)  # 目标点（右下角收件人位置）

# 障碍（建筑 / 不可通行区域）：手工布置成两条“墙”，中间留出通道，逼迫智能体绕行。
OBSTACLES = [  # 障碍坐标列表
    (2, 2), (2, 3), (2, 4), (3, 4), (4, 4), (4, 3), (4, 2),  # 左上方的一段曲折建筑
    (6, 7), (7, 7), (8, 7), (8, 6), (8, 5),  # 右下方的一段建筑
    (1, 7), (2, 7),  # 右上角的两个小障碍
    (8, 2), (7, 2),  # 左下角的两个小障碍
]  # 障碍列表结束

# 快递站点（hub）：越靠近 hub 的路段，包裹多、车辆多，拥堵更严重。
HUBS = [(1, 1), (1, 8), (5, 5), (8, 1), (8, 8)]  # 五个站点坐标

# 四个动作的坐标增量：0 上、1 下、2 左、3 右（与动作编号一一对应）
ACTIONS = [(-1, 0), (1, 0), (0, -1), (0, 1)]
ACTION_NAMES = ["up", "down", "left", "right"]  # 动作的英文名，前端箭头与策略展示用
ACTION_NAMES_ZH = ["上", "下", "左", "右"]  # 动作的中文名

# 把障碍列表转成集合：成员判断 O(1)，训练时每个回合要判断成千上万次。
OBSTACLE_SET = set(OBSTACLES)

# 格子自身的基础代价：普通道路 1.0，站点周边 1.3（装卸货占用道路）
BASE_COST = {}  # 字典：坐标 -> 基础代价
for _r in range(ROWS):  # 遍历每一行
    for _c in range(COLS):  # 遍历每一列
        if (_r, _c) in OBSTACLE_SET:  # 障碍格子不参与通行
            continue  # 跳过
        _near_hub = min(abs(_r - hr) + abs(_c - hc) for hr, hc in HUBS)  # 到最近站点的曼哈顿距离
        BASE_COST[(_r, _c)] = 1.0 if _near_hub > 1 else 1.3  # 紧邻站点的基础代价更高

FREE_CELLS = sorted(BASE_COST.keys())  # 所有可通行格子（排序保证遍历顺序稳定）


def _centrality(cell):  # 计算格子的“路网中心度”
    """中心度 = exp(-到最近站点的距离/2)，越靠近站点越接近 1，越偏远越接近 0。

    这个量既用于生成训练数据，也作为线性回归的第三个特征，
    它表达了一个常识：拥堵主要发生在站点、商圈附近，而不是城市边缘。
    """
    dist = min(abs(cell[0] - hr) + abs(cell[1] - hc) for hr, hc in HUBS)  # 到最近站点的曼哈顿距离
    return round(math.exp(-dist / 2.0), 4)  # 指数衰减到 (0,1]


def _peak_am(hour):  # 早高峰强度函数
    """以 8 点为中心的钟形曲线：8 点最强，凌晨几乎为 0。"""
    return round(math.exp(-((hour - 8) ** 2) / 6.0), 4)  # 高斯钟形，宽度由分母 6 控制


def _peak_pm(hour):  # 晚高峰强度函数
    """以 18 点为中心的钟形曲线，与早高峰形状相同、位置不同。"""
    return round(math.exp(-((hour - 18) ** 2) / 6.0), 4)  # 高斯钟形


def _congestion_samples():  # 构造“拥堵观测”训练集
    """生成 24 小时 × 全部格子的观测样本，供线性回归拟合。

    真实世界里这些数据来自浮动车 GPS；教学项目里我们用下面这个可解释的公式生成：
        observed = 1 + 0.75 * 早高峰 * 中心度 + 0.95 * 晚高峰 * 中心度 + 噪声
    然后用最小二乘把系数学回来，既演示了“数据驱动”，又保证结果稳定。
    """
    rnd = random.Random(20260426)  # 固定种子：同样代码永远同样数据
    rows, targets, observed = [], [], []  # 特征矩阵、目标值、带噪观测
    for hour in range(24):  # 遍历每个小时
        am, pm = _peak_am(hour), _peak_pm(hour)  # 该时刻两个高峰强度
        for cell in FREE_CELLS:  # 遍历每个可通行格子
            ctr = _centrality(cell)  # 中心度特征
            noise = rnd.uniform(-0.04, 0.04)  # 小幅噪声，模拟测量误差
            y = 0.75 * am * ctr + 0.95 * pm * ctr + noise  # 真实拥堵增量（不含基础 1.0）
            rows.append([am, pm, ctr])  # 三特征一行
            targets.append(y)  # 记录无噪目标
            observed.append(max(0.0, y))  # 观测值不允许为负
    return rows, targets, observed  # 返回三个列表


def _fit_congestion_model():  # 训练拥堵回归模型
    """返回模型、R² 与系数解释，模块加载时执行一次（毫秒级）。"""
    rows, targets, observed = _congestion_samples()  # 取样本
    model = linear_regression_fit(rows, observed)  # 最小二乘拟合（含截距 b）
    pred = [linear_regression_predict(model, x) for x in rows]  # 在训练集上预测
    r2 = round(r2_score(observed, pred), 4)  # 决定系数，衡量拟合优度
    return {"model": model, "r2": r2, "samples": len(rows)}  # 打包返回


CONGESTION = _fit_congestion_model()  # 模块级只训练一次，所有请求共享


def congestion_factor(cell, hour):  # 预测某格某时刻的拥堵倍率
    """返回 >= 1.0 的倍率：1.0 表示畅通，2.0 表示代价翻倍。"""
    feats = [_peak_am(hour), _peak_pm(hour), _centrality(cell)]  # 组装特征，顺序必须与训练一致
    extra = linear_regression_predict(CONGESTION["model"], feats)  # 线性回归预测“额外拥堵”
    return round(1.0 + max(0.0, extra), 4)  # 额外拥堵不能为负，因此倍率 >= 1


def build_grid(hour=8, injections=None):  # 生成前端要画的整张地图快照
    """injections 是 {"blocked": [[r,c],...], "slow": [[r,c],...]}，模拟突发事件。"""
    injections = injections or {}  # 允许不传
    blocked = set(tuple(x) for x in injections.get("blocked", []))  # 被封路的格子
    slow = set(tuple(x) for x in injections.get("slow", []))  # 突发拥堵（代价 ×2.6）的格子
    costs, blocked_grid = [], []  # 代价矩阵与封路矩阵
    for r in range(ROWS):  # 逐行
        cost_row, block_row = [], []  # 当前行的两个数组
        for c in range(COLS):  # 逐列
            cell = (r, c)  # 当前坐标
            if cell in OBSTACLE_SET or cell in blocked:  # 建筑或临时封路
                cost_row.append(None)  # None 表示不可通行
                block_row.append(True)  # 画图时涂黑
                continue  # 处理下一个格子
            value = BASE_COST.get(cell, 1.0) * congestion_factor(cell, hour)  # 基础代价 × 拥堵倍率
            if cell in slow:  # 突发拥堵
                value *= 2.6  # 代价放大 2.6 倍
            cost_row.append(round(value, 3))  # 保留三位小数，前端显示更干净
            block_row.append(False)  # 不是封路
        costs.append(cost_row)  # 追加一行
        blocked_grid.append(block_row)  # 追加一行
    return {  # 返回快照
        "rows": ROWS, "cols": COLS,  # 尺寸
        "start": list(START), "goal": list(GOAL),  # 起终点
        "obstacles": [list(x) for x in OBSTACLES],  # 建筑列表
        "hubs": [list(x) for x in HUBS],  # 站点列表
        "blocked": [list(x) for x in blocked],  # 临时封路
        "slow": [list(x) for x in slow],  # 突发拥堵
        "costs": costs,  # 代价矩阵（None = 不可走）
        "blocked_grid": blocked_grid,  # 布尔矩阵
        "hour": hour,  # 当前模拟时刻
    }  # 快照结束


def cell_cost(cell, hour, slow=None):  # 查询单格代价
    """被建筑或封路挡住返回 None；否则返回带拥堵的代价。"""
    if cell in OBSTACLE_SET:  # 建筑
        return None  # 不可通行
    value = BASE_COST.get(cell, 1.0) * congestion_factor(cell, hour)  # 基础 × 拥堵
    if slow and cell in slow:  # 突发拥堵
        value *= 2.6  # 放大
    return value  # 返回


def build_graph(hour, injections=None):  # 把网格转成 Dijkstra 需要的带权图
    """节点是 (r,c)；边权是“进入目标格子的代价”，这样路径总代价 = 各步代价之和。"""
    injections = injections or {}  # 容错
    blocked = set(tuple(x) for x in injections.get("blocked", []))  # 封路集合
    slow = set(tuple(x) for x in injections.get("slow", []))  # 拥堵集合
    graph = {}  # 邻接表
    for r in range(ROWS):  # 逐行
        for c in range(COLS):  # 逐列
            cell = (r, c)  # 当前格子
            if cell in OBSTACLE_SET or cell in blocked:  # 不可通行
                continue  # 不建节点
            edges = []  # 出边列表
            for dr, dc in ACTIONS:  # 四个方向
                nxt = (r + dr, c + dc)  # 邻居坐标
                if not (0 <= nxt[0] < ROWS and 0 <= nxt[1] < COLS):  # 越界
                    continue  # 跳过
                weight = cell_cost(nxt, hour, slow)  # 进入邻居的代价
                if weight is None:  # 邻居不可走
                    continue  # 跳过
                edges.append((nxt, weight))  # 加入出边
            graph[cell] = edges  # 写入邻接表
    return graph  # 返回图


def dijkstra_plan(hour=8, injections=None):  # Dijkstra 基线规划
    """返回最优路径、总代价、步数以及“访问过的节点数”（衡量搜索工作量）。"""
    graph = build_graph(hour, injections)  # 建图
    if START not in graph or GOAL not in graph:  # 起终点被封
        return {"path": [], "cost": None, "steps": 0, "visited": 0}  # 无解
    result = dijkstra(graph, START)  # 单源最短路
    if result["dist"].get(GOAL, float("inf")) == float("inf"):  # 不可达
        return {"path": [], "cost": None, "steps": 0, "visited": 0}  # 无解
    path = [GOAL]  # 从终点回溯
    while path[-1] != START:  # 直到起点
        path.append(result["prev"][path[-1]])  # 沿前驱走
    path.reverse()  # 反转成 起点→终点
    visited = sum(1 for v in result["dist"].values() if v < float("inf"))  # 被更新过距离的节点数
    return {  # 返回
        "path": [list(x) for x in path],  # 路径
        "cost": round(result["dist"][GOAL], 3),  # 总代价
        "steps": len(path) - 1,  # 步数 = 边数
        "visited": visited,  # 搜索访问量
    }  # 结束


# ---------------------------------------------------------------------------
# 二、强化学习环境：与 core.ai_logic.GridWorld 同构，但代价随时间与拥堵变化
# ---------------------------------------------------------------------------

class CityEnv:  # 城市配送环境
    """状态 = 当前格子；动作 = 上下左右；奖励 = −进入格子的代价（到达终点额外 +60）。

    为什么不用 GridWorld：GridWorld 的 step_reward 是常数，
    而本项目要演示“动态拥堵”，所以每一步的代价必须由 cell_cost() 实时算出。
    """

    def __init__(self, hour=8, injections=None, max_steps=80):  # 构造函数
        self.hour = hour  # 时刻
        self.blocked = set(tuple(x) for x in (injections or {}).get("blocked", []))  # 封路
        self.slow = set(tuple(x) for x in (injections or {}).get("slow", []))  # 突发拥堵
        self.max_steps = max_steps  # 单回合步数上限
        self.state = START  # 当前状态
        self.steps = 0  # 已走步数
        self.cost = 0.0  # 累计代价
        self.trace = [START]  # 轨迹（用于回放）

    def reset(self):  # 重置环境
        """回到起点，清空统计。"""
        self.state = START  # 复位位置
        self.steps = 0  # 步数归零
        self.cost = 0.0  # 代价归零
        self.trace = [START]  # 轨迹只剩起点
        return self.state  # 返回初始状态

    def moves(self):  # 可行动作
        """总是返回四个动作；撞墙 / 撞建筑的惩罚由 step() 处理。"""
        return [0, 1, 2, 3]  # 四个编号

    def step(self, action):  # 执行动作
        """返回 (新状态, 奖励, 是否结束)。"""
        dr, dc = ACTIONS[action]  # 取出增量
        nxt = (self.state[0] + dr, self.state[1] + dc)  # 计算候选位置
        inside = 0 <= nxt[0] < ROWS and 0 <= nxt[1] < COLS  # 是否在界内
        if (not inside) or nxt in OBSTACLE_SET or nxt in self.blocked:  # 撞墙 / 撞楼 / 封路
            self.steps += 1  # 撞墙也算一步（避免智能体靠撞墙拖时间）
            self.trace.append(self.state)  # 轨迹记录“原地不动”
            return self.state, -3.0, self.steps >= self.max_steps  # 小惩罚并返回
        weight = cell_cost(nxt, self.hour, self.slow)  # 进入该格子的代价
        self.state = nxt  # 更新位置
        self.steps += 1  # 步数加一
        self.cost += weight  # 累计代价
        self.trace.append(nxt)  # 记录轨迹
        if nxt == GOAL:  # 到达终点
            return nxt, 60.0 - weight, True  # 大额奖励（扣掉最后一步代价）
        return nxt, -weight, self.steps >= self.max_steps  # 普通一步：负代价作为奖励


def _greedy_action(Q, state, rnd):  # ε=0 时的纯贪心动作
    """在四个动作里选 Q 值最大的；平局时随机打破，避免总是往上走。"""
    values = [Q.get((state, a), 0.0) for a in range(4)]  # 四个动作的价值
    best = max(values)  # 最大值
    candidates = [a for a, v in enumerate(values) if v == best]  # 所有并列最优
    return rnd.choice(candidates)  # 随机打破平局


def train_q_learning(episodes=300, alpha=0.15, gamma=0.92, epsilon=0.15,
                     hour=8, injections=None, seed=26, max_steps=80, init_q=None):  # Q-Learning 训练主函数
    """返回 Q 表、每回合回报、成功率、平均步数与成功回合的步数序列。

    更新公式（本项目最核心的一行代码）：
        Q(s,a) ← Q(s,a) + α · [ r + γ · max_a' Q(s',a') − Q(s,a) ]
    其中 α 是学习率、γ 是折扣因子、r 是即时奖励。

    init_q 用于“热启动”：突发拥堵后，把封路前的 Q 表作为初值继续训练，
    相当于迁移学习，能显著加快新环境下的收敛（否则智能体会把旧路线重新学一遍）。
    """
    episodes = max(10, min(int(episodes), 800))  # 回合数限制在 10~800，防止前端传怪值
    alpha = max(0.01, min(float(alpha), 0.9))  # 学习率夹到 (0.01, 0.9)
    gamma = max(0.5, min(float(gamma), 0.999))  # 折扣因子夹到 (0.5, 0.999)
    epsilon = max(0.0, min(float(epsilon), 0.9))  # 探索率夹到 [0, 0.9]
    rnd = random.Random(seed)  # 固定随机源，保证可复现
    env = CityEnv(hour=hour, injections=injections, max_steps=max_steps)  # 创建环境
    Q = dict(init_q) if init_q else {}  # Q 表：热启动时继承旧表
    rewards = []  # 每回合累计回报
    step_counts = []  # 每回合实际步数
    successes = 0  # 成功回合数
    epsilon_schedule = []  # 探索率衰减记录（教学展示用）
    for episode in range(episodes):  # 回合循环
        # 探索率线性衰减到初始值的 20%：前期多探索，后期多利用。
        eps_now = epsilon * (1.0 - 0.8 * episode / float(max(1, episodes - 1)))  # 当前回合的 ε
        epsilon_schedule.append(round(eps_now, 4))  # 记录
        state = env.reset()  # 重置环境
        total = 0.0  # 本回合回报
        done = False  # 是否结束
        while not done:  # 单回合循环
            if rnd.random() < eps_now:  # ε-贪婪：随机探索
                action = rnd.choice(env.moves())  # 随机动作
            else:  # 利用
                action = _greedy_action(Q, state, rnd)  # 贪心动作
            nxt, reward, done = env.step(action)  # 与环境交互
            best_next = max(Q.get((nxt, a), 0.0) for a in range(4))  # max_a' Q(s',a')
            old = Q.get((state, action), 0.0)  # 旧的 Q(s,a)
            Q[(state, action)] = old + alpha * (reward + gamma * best_next - old)  # 时序差分更新（核心公式）
            state = nxt  # 前进到新状态
            total += reward  # 累加回报
        rewards.append(round(total, 3))  # 记录本回合回报
        step_counts.append(env.steps)  # 记录步数
        if env.state == GOAL:  # 到达终点
            successes += 1  # 成功计数
    success_rate = round(successes / float(episodes), 4)  # 成功率
    success_steps = [s for s, ok in zip(step_counts, rewards) if s < max_steps]  # 未撞上限的回合步数
    avg_steps = round(sum(success_steps) / float(len(success_steps)), 2) if success_steps else 0.0  # 平均步数
    return {  # 返回训练结果
        "Q": Q,  # Q 表
        "rewards": rewards,  # 回报曲线
        "success_rate": success_rate,  # 成功率
        "avg_steps": avg_steps,  # 平均步数
        "epsilon_schedule": epsilon_schedule,  # ε 衰减曲线
        "successes": successes,  # 成功回合数
        "episodes": episodes,  # 实际回合数
    }  # 结束


def rollout(Q, hour=8, injections=None, max_steps=80, seed=26):  # 用训练好的 Q 表走一遍
    """返回贪心策略下的路径、总代价、步数；卡住或绕圈时提前结束。"""
    rnd = random.Random(seed)  # 固定随机源（平局打破）
    env = CityEnv(hour=hour, injections=injections, max_steps=max_steps)  # 新建干净环境
    state = env.reset()  # 从起点开始
    visited = {state}  # 记录访问过的格子，检测绕圈
    for _ in range(max_steps):  # 最多 max_steps 步
        action = _greedy_action(Q, state, rnd)  # 贪心动作
        nxt, _, done = env.step(action)  # 前进一步
        if nxt in visited and nxt != GOAL:  # 原地打转
            break  # 提前结束
        visited.add(nxt)  # 记录访问
        state = nxt  # 更新
        if done:  # 到达终点或步数用尽
            break  # 结束
    path = [list(x) for x in env.trace]  # 轨迹转列表
    return {  # 返回
        "path": path,  # 路径
        "cost": round(env.cost, 3),  # 总代价
        "steps": max(0, len(path) - 1),  # 步数
        "success": env.state == GOAL,  # 是否到达终点
    }  # 结束


def train_policy(episodes, alpha, gamma, epsilon, hour, inject, seed=26):  # 带突发事件的训练封装
    """无突发事件直接训练；有突发事件则“先学原地图，再热启动学新地图”。

    这样做的好处：绕行策略不是从零试错，而是站在原有 Q 表上微调，
    用同样的回合数就能得到稳定可用的新路线，也更贴近真实的在线重规划。
    """
    if inject.get("blocked") or inject.get("slow"):  # 确实有突发事件
        base = train_q_learning(episodes, alpha, gamma, epsilon, hour, {}, seed)  # 先在原地图训练
        return train_q_learning(max(episodes, 300), alpha, gamma, epsilon, hour, inject,  # 再在新地图上继续训练
                                seed + 1, init_q=base["Q"])  # 热启动
    return train_q_learning(episodes, alpha, gamma, epsilon, hour, inject, seed)  # 普通训练


def policy_snapshot(Q):  # 把 Q 表转成前端可画的热力图
    """返回每个格子的状态价值（max Q）与最优动作方向。"""
    values = [[0.0 for _ in range(COLS)] for _ in range(ROWS)]  # 价值矩阵
    arrows = [["" for _ in range(COLS)] for _ in range(ROWS)]  # 箭头矩阵
    raw = []  # 一维记录，便于归一化
    for (state, action), value in Q.items():  # 遍历 Q 表
        r, c = state  # 解包状态
        if not (0 <= r < ROWS and 0 <= c < COLS):  # 防御性检查
            continue  # 跳过
        if value > values[r][c]:  # 只保留最大 Q
            values[r][c] = round(value, 3)  # 写入价值
            arrows[r][c] = ACTION_NAMES[action]  # 写入方向
        raw.append(value)  # 收集
    lo = min(raw) if raw else 0.0  # 最小值
    hi = max(raw) if raw else 1.0  # 最大值
    span = (hi - lo) or 1.0  # 跨度（防除零）
    norm = [[round((values[r][c] - lo) / span, 3) for c in range(COLS)] for r in range(ROWS)]  # 归一化到 0~1
    return {"values": values, "norm": norm, "arrows": arrows}  # 返回


def _downsample(values, target=60):  # 把长序列压到 ~60 个点
    """前端画 800 个点会很挤，这里按等距采样，同时保留最后一个点。"""
    n = len(values)  # 长度
    if n <= target:  # 本来就不长
        return values  # 直接返回
    step = n / float(target)  # 采样步长
    picked = [values[int(i * step)] for i in range(target)]  # 等距取点
    picked[-1] = values[-1]  # 保证最后一个点是真实末值
    return [round(v, 3) for v in picked]  # 返回


def _moving_average(values, window=12):  # 滑动平均，让曲线更顺滑
    """窗口内求均值；窗口随序列长度自适应，短序列不处理。"""
    if len(values) < window * 2:  # 太短
        return [round(v, 3) for v in values]  # 原样返回
    out = []  # 结果
    for i in range(len(values)):  # 逐点
        lo = max(0, i - window + 1)  # 窗口左端
        chunk = values[lo:i + 1]  # 窗口切片
        out.append(round(sum(chunk) / float(len(chunk)), 3))  # 均值
    return out  # 返回


# ---------------------------------------------------------------------------
# 三、路由辅助：当前用户与 Store
# ---------------------------------------------------------------------------

def _store():  # 取共享数据仓库
    """从 Flask 应用扩展里拿 Store 实例（登录、审计、历史都靠它）。"""
    return current_app.extensions["store"]  # 返回实例


def _current_user():  # 解析当前登录用户
    """允许游客体验模拟，但历史记录只写给登录用户。"""
    header = request.headers.get("Authorization", "")  # 读取 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 优先
    return _store().get_session_user(token) if token else None  # token 换用户


def _injections(payload):  # 从请求里解析“突发事件”
    """兼容 [[r,c],...]（全部视为封路）与 {"blocked":[],"slow":[]} 两种写法。"""
    raw = payload.get("injections")  # 取出字段
    if not raw:  # 没传
        return {}  # 空
    if isinstance(raw, list):  # 列表形式
        return {"blocked": [list(x) for x in raw]}  # 全部当封路
    blocked = [list(x) for x in raw.get("blocked", [])]  # 封路
    slow = [list(x) for x in raw.get("slow", [])]  # 突发拥堵
    return {"blocked": blocked, "slow": slow}  # 返回


def _clean_cells(raw):  # 校验并清洗坐标列表
    """只保留界内的整数坐标，最多 12 个，防止前端传垃圾数据。"""
    out = []  # 结果
    for item in (raw or [])[:12]:  # 最多 12 个
        if isinstance(item, (list, tuple)) and len(item) == 2:  # 必须是二元组
            r, c = int(item[0]), int(item[1])  # 转整数
            if 0 <= r < ROWS and 0 <= c < COLS:  # 界内
                out.append([r, c])  # 收录
    return out  # 返回


def _params(payload):  # 统一解析训练超参数
    """返回 (episodes, alpha, gamma, epsilon, hour)，全部做过范围裁剪。"""
    return (  # 元组返回
        max(50, min(int(payload.get("episodes") or 300), 800)),  # 回合数（课程要求 50~800）
        max(0.01, min(float(payload.get("alpha") or 0.15), 0.9)),  # 学习率
        max(0.5, min(float(payload.get("gamma") or 0.92), 0.999)),  # 折扣因子
        max(0.0, min(float(payload.get("epsilon") or 0.15), 0.9)),  # 探索率
        max(0, min(int(payload.get("hour") if payload.get("hour") is not None else 8), 23)),  # 时刻
    )  # 元组结束


# ---------------------------------------------------------------------------
# 四、接口一：POST /api/engine/train —— 完整训练
# ---------------------------------------------------------------------------

@bp.post("/engine/train")  # 训练接口
def train():  # 视图函数
    """训练 Q-Learning，返回回报曲线、策略热力图、回放路径与 Dijkstra 基线。"""
    payload = request.get_json(silent=True) or {}  # 解析请求体
    episodes, alpha, gamma, epsilon, hour = _params(payload)  # 超参数
    inject = _injections(payload)  # 突发事件
    inject["blocked"] = _clean_cells(inject.get("blocked"))  # 清洗封路
    inject["slow"] = _clean_cells(inject.get("slow"))  # 清洗拥堵
    result = train_policy(episodes, alpha, gamma, epsilon, hour, inject)  # 训练（有突发事件时热启动）
    path = rollout(result["Q"], hour, inject)  # 贪心回放
    baseline = dijkstra_plan(hour, inject)  # 基线
    policy = policy_snapshot(result["Q"])  # 策略快照
    curve = _moving_average(result["rewards"], 12)  # 平滑回报
    # 横轴刻度：把“第几回合”压成 40 个点，前端直接当 labels 使用。
    step_curve = _downsample([float(i + 1) for i in range(result["episodes"])], 40)  # x 轴刻度
    data = {  # 组装返回
        "params": {"episodes": episodes, "alpha": alpha, "gamma": gamma,  # 超参数回显
                   "epsilon": epsilon, "hour": hour},  # 超参数回显
        "rewards": _downsample(result["rewards"], 80),  # 回报（压缩）
        "reward_curve": _downsample(curve, 80),  # 平滑回报
        "episode_axis": step_curve,  # 横轴刻度
        "success_rate": result["success_rate"],  # 成功率
        "avg_steps": result["avg_steps"],  # 平均步数
        "successes": result["successes"],  # 成功回合
        "episodes": result["episodes"],  # 回合数
        "epsilon_curve": _downsample(result["epsilon_schedule"], 40),  # ε 衰减
        "policy": policy,  # 策略热力图
        "path": path,  # 回放路径
        "baseline": baseline,  # Dijkstra 基线
        "grid": build_grid(hour, inject),  # 地图快照
        "congestion": {  # 拥堵模型信息
            "r2": CONGESTION["r2"],  # 拟合优度
            "samples": CONGESTION["samples"],  # 样本数
            "coef_am": round(CONGESTION["model"]["w"][0], 4),  # 早高峰权重
            "coef_pm": round(CONGESTION["model"]["w"][1], 4),  # 晚高峰权重
            "coef_centrality": round(CONGESTION["model"]["w"][2], 4),  # 中心度权重
            "intercept": round(CONGESTION["model"]["b"], 4),  # 截距
            "am": _peak_am(hour), "pm": _peak_pm(hour),  # 当前时刻的高峰强度
            "mean_factor": round(sum(congestion_factor(c, hour) for c in FREE_CELLS) / len(FREE_CELLS), 3),  # 全城平均拥堵
        },
        "summary_en": "",  # 先占位，下面统一生成
        "summary_zh": "",  # 先占位
    }
    gap = None  # 与基线的代价差
    if path["success"] and baseline["cost"]:  # 双方都有解才能比较
        gap = round(path["cost"] - baseline["cost"], 3)  # 正数表示 RL 更贵
    data["cost_gap"] = gap  # 写入差距
    data["summary_en"] = ("After %d episodes, Q-learning reaches the goal in %d steps with total cost %.2f; "
                          "Dijkstra needs %d steps / cost %.2f%s." % (  # 英文摘要
                              episodes, path["steps"], path["cost"], baseline["steps"], baseline["cost"],
                              "" if gap is None else (" (gap %+.2f)" % gap)))
    data["summary_zh"] = ("训练 %d 回合后，Q-Learning 用 %d 步到达终点，累计代价 %.2f；"
                          "Dijkstra 为 %d 步 / 代价 %.2f%s。" % (  # 中文摘要
                              episodes, path["steps"], path["cost"], baseline["steps"], baseline["cost"],
                              "" if gap is None else ("（差距 %+.2f）" % gap)))
    user = _current_user()  # 当前用户
    if user:  # 登录用户才保存
        _store().add_record(user["id"], "rl_training", {  # 写历史
            "episodes": episodes, "alpha": alpha, "gamma": gamma,  # 参数
            "epsilon": epsilon, "hour": hour,  # 参数
            "success_rate": result["success_rate"],  # 成功率
            "rl_cost": path["cost"], "base_cost": baseline["cost"],  # 代价对比
            "summary_en": data["summary_en"], "summary_zh": data["summary_zh"],  # 摘要
        })
        _store().log(user["username"], "rl_train", {"episodes": episodes, "hour": hour})  # 审计
    return jsonify({"ok": True, "data": data})  # 统一返回结构


# ---------------------------------------------------------------------------
# 五、接口二：POST /api/engine/simulate —— 逐步回放 + 突发拥堵后重新规划
# ---------------------------------------------------------------------------

@bp.post("/engine/simulate")  # 模拟接口
def simulate():  # 视图函数
    """执行一次贪心配送，返回逐帧动画数据；若注入突发事件，再给出重新规划结果。"""
    payload = request.get_json(silent=True) or {}  # 解析请求
    episodes, alpha, gamma, epsilon, hour = _params(payload)  # 超参数
    inject = _injections(payload)  # 突发事件
    inject["blocked"] = _clean_cells(inject.get("blocked"))  # 清洗
    inject["slow"] = _clean_cells(inject.get("slow"))  # 清洗
    # 先按“没有突发事件”的原地图训练，这样才能回放封路之前的既定路线。
    base_result = train_q_learning(episodes, alpha, gamma, epsilon, hour, {}, 26)  # 原地图训练
    path = rollout(base_result["Q"], hour, {})  # 原路线回放
    # 逐帧展开：每一帧给出格子坐标、该格代价与累计代价，前端按 320ms 播放。
    frames = []  # 帧列表
    total = 0.0  # 累计代价
    for i, cell in enumerate(path["path"]):  # 遍历路径
        cell_tuple = tuple(cell)  # 转元组便于查询
        weight = cell_cost(cell_tuple, hour) or 0.0  # 原地图上的该格代价
        if i > 0:  # 起点不计代价
            total += weight  # 累加
        frames.append({  # 追加一帧
            "step": i,  # 帧号
            "cell": cell,  # 位置
            "cost": round(weight, 3),  # 单步代价
            "total": round(total, 3),  # 累计代价
            "arrived": cell_tuple == GOAL,  # 是否到达
            "note_en": ("Start at the depot" if i == 0 else (
                "Arrived at the customer" if cell_tuple == GOAL else "Move to (%d,%d)" % (cell[0], cell[1]))),  # 英文说明
            "note_zh": ("从配送站出发" if i == 0 else (
                "抵达收件人位置" if cell_tuple == GOAL else "移动到 (%d,%d)" % (cell[0], cell[1]))),  # 中文说明
        })
    replan = None  # 重新规划结果
    if inject.get("blocked") or inject.get("slow"):  # 有突发事件才重新规划
        # 关键：以封路前的 Q 表为初值继续训练（迁移学习），新环境下很快收敛。
        new_result = train_q_learning(max(episodes, 300), alpha, gamma, epsilon,
                                      hour, inject, 27, init_q=base_result["Q"])  # 热启动训练
        new_path = rollout(new_result["Q"], hour, inject)  # 新策略回放
        base = dijkstra_plan(hour, inject)  # 新环境下的最优基线
        replan = {  # 组装
            "blocked": inject.get("blocked", []),  # 封路列表
            "slow": inject.get("slow", []),  # 拥堵列表
            "rl_path": new_path["path"],  # 新 RL 路径
            "rl_cost": new_path["cost"],  # 新代价
            "rl_success": new_path["success"],  # 是否成功
            "dijkstra_path": base["path"],  # 新基线路径
            "dijkstra_cost": base["cost"],  # 新基线代价
            "extra_cost": (
                round(new_path["cost"] - path["cost"], 3) if new_path["success"] and path["success"] else None),  # 增量代价
            "note_en": "Congestion injected: the agent warm-starts from the old Q table and picks a detour around the blocked cells.",
            # 英文说明
            "note_zh": "已注入突发拥堵：智能体以旧 Q 表热启动继续训练，并选择绕开被封路段的新路线。",  # 中文说明
        }
    data = {  # 返回体
        "frames": frames,  # 动画帧
        "success": path["success"],  # 是否到达
        "steps": path["steps"],  # 步数
        "total_cost": path["cost"],  # 累计代价
        "replan": replan,  # 重新规划
        "grid": build_grid(hour, inject),  # 地图
        "params": {"episodes": episodes, "alpha": alpha, "gamma": gamma,  # 回显参数
                   "epsilon": epsilon, "hour": hour},  # 回显参数
    }
    user = _current_user()  # 当前用户
    if user:  # 登录用户
        _store().add_record(user["id"], "rl_simulation", {  # 写历史
            "steps": path["steps"], "cost": path["cost"], "success": path["success"],  # 指标
            "blocked": inject.get("blocked", []), "slow": inject.get("slow", []),  # 突发事件
            "routed": bool(replan),  # 是否重新规划
            "summary_en": "Delivery replay: %d steps, cost %.2f." % (path["steps"], path["cost"]),  # 英文摘要
            "summary_zh": "配送回放：%d 步，代价 %.2f。" % (path["steps"], path["cost"]),  # 中文摘要
        })
    return jsonify({"ok": True, "data": data})  # 返回


# ---------------------------------------------------------------------------
# 六、接口三：GET /api/engine/compare —— Q-Learning vs Dijkstra
# ---------------------------------------------------------------------------

@bp.get("/engine/compare")  # 对比接口
def compare():  # 视图函数
    """在同一时刻、同一地图上比较两种算法：代价、步数、搜索访问量。"""
    hour = max(0, min(int(request.args.get("hour", "8")), 23))  # 时刻
    episodes = max(50, min(int(request.args.get("episodes", "300")), 800))  # 训练回合（50~800）
    alpha = max(0.01, min(float(request.args.get("alpha", "0.15")), 0.9))  # 学习率
    gamma = max(0.5, min(float(request.args.get("gamma", "0.92")), 0.999))  # 折扣
    epsilon = max(0.0, min(float(request.args.get("epsilon", "0.15")), 0.9))  # 探索
    result = train_q_learning(episodes, alpha, gamma, epsilon, hour)  # 训练
    rl_path = rollout(result["Q"], hour)  # RL 回放
    base = dijkstra_plan(hour)  # 基线
    explored = len(result["Q"])  # RL 实际更新的 (状态,动作) 数量
    winner = "dijkstra" if (base["cost"] or 0) <= (rl_path["cost"] or 0) else "rl"  # 代价更小者胜
    data = {  # 返回
        "hour": hour,  # 时刻
        "episodes": episodes,  # 回合
        "rl": {"cost": rl_path["cost"], "steps": rl_path["steps"],  # RL 结果
               "success": rl_path["success"], "success_rate": result["success_rate"],  # RL 指标
               "states_learned": explored,  # 学到的状态动作对
               "path": rl_path["path"]},  # 路径
        "dijkstra": {"cost": base["cost"], "steps": base["steps"],  # 基线结果
                     "visited": base["visited"], "path": base["path"]},  # 路径
        "winner": winner,  # 谁更优
        "cost_gap": (round((rl_path["cost"] or 0) - (base["cost"] or 0), 3) if base["cost"] else None),  # 代价差
        "labels": {"rl": "Q-Learning", "dijkstra": "Dijkstra"},  # 图例
        "note_en": ("Dijkstra is exact but must scan the weighted graph; Q-learning needs training "
                    "yet runs a constant-time lookup per step once trained."),  # 英文说明
        "note_zh": ("Dijkstra 精确但需要扫描整张带权图；Q-Learning 需要训练，"
                    "但训练完成后每步只是查表，决策是常数时间。"),  # 中文说明
    }
    return jsonify({"ok": True, "data": data})  # 返回


# ---------------------------------------------------------------------------
# 七、接口四：GET /api/engine/history —— 当前用户的训练 / 回放历史
# ---------------------------------------------------------------------------

@bp.get("/engine/history")  # 历史接口
def history():  # 视图函数
    """返回最近的训练与模拟记录；未登录时返回空列表并提示登录。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 返回空
    trainings = _store().list_records(user_id=user["id"], kind="rl_training", limit=20)  # 训练记录
    sims = _store().list_records(user_id=user["id"], kind="rl_simulation", limit=20)  # 模拟记录
    items = []  # 合并列表
    for rec in trainings:  # 遍历训练
        payload = rec.get("payload") or {}  # 取内容
        items.append({  # 组装
            "id": rec["id"], "kind": "training", "at": rec["created_at"],  # 元信息
            "payload": payload,  # 原始内容
            "title_en": "Training · %d episodes @ %02d:00" % (payload.get("episodes", 0), payload.get("hour", 0)),
            # 英文标题
            "title_zh": "训练 · %d 回合 @ %02d:00" % (payload.get("episodes", 0), payload.get("hour", 0)),  # 中文标题
        })
    for rec in sims:  # 遍历模拟
        payload = rec.get("payload") or {}  # 取内容
        items.append({  # 组装
            "id": rec["id"], "kind": "simulation", "at": rec["created_at"],  # 元信息
            "payload": payload,  # 原始内容
            "title_en": "Delivery replay · %d steps" % payload.get("steps", 0),  # 英文标题
            "title_zh": "配送回放 · %d 步" % payload.get("steps", 0),  # 中文标题
        })
    items.sort(key=lambda x: x["id"], reverse=True)  # 新的在前
    mine = [it for it in items if it["kind"] == "training"]  # 训练子集
    return jsonify({"ok": True, "data": {  # 返回
        "items": items[:30],  # 最多 30 条
        "count": len(items),  # 总数
        "trainings": len(mine),  # 训练次数
        "guest": False,  # 已登录
    }})  # 结束


@bp.get("/engine/congestion")  # 附加接口：拥堵模型概览
def congestion_profile():  # 视图函数
    """返回 24 小时的拥堵曲线与回归模型信息，供设置页 / 图表使用。"""
    curve = []  # 每小时的平均拥堵
    for hour in range(24):  # 遍历 24 小时
        mean_factor = sum(congestion_factor(c, hour) for c in FREE_CELLS) / float(len(FREE_CELLS))  # 全城平均
        curve.append({"hour": hour, "factor": round(mean_factor, 3),  # 组装
                      "am": _peak_am(hour), "pm": _peak_pm(hour)})  # 高峰强度
    return jsonify({"ok": True, "data": {  # 返回
        "curve": curve,  # 曲线
        "r2": CONGESTION["r2"],  # 拟合优度
        "samples": CONGESTION["samples"],  # 样本数
        "coefficients": {  # 系数（可解释性）
            "am": round(CONGESTION["model"]["w"][0], 4),  # 早高峰
            "pm": round(CONGESTION["model"]["w"][1], 4),  # 晚高峰
            "centrality": round(CONGESTION["model"]["w"][2], 4),  # 中心度
            "intercept": round(CONGESTION["model"]["b"], 4),  # 截距
        },
    }})  # 结束
