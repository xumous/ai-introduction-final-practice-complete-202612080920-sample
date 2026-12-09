# -*- coding: utf-8 -*-
# ↑ 编码声明。
"""
search.py —— 启发式搜索、对抗搜索与蒙特卡洛树搜索。

覆盖课程要求：
- 启发式搜索：A*（带启发函数的最优路径）、BFS/DFS；
- 对抗搜索：极小极大 + α-β 剪枝（用于辩论攻防、砍价博弈）；
- 蒙特卡洛搜索：UCT/MCTS（用于不完全信息下的策略规划）；
- 组合优化：2-opt 路径改进、模拟退火。

设计成通用接口，业务模块只需提供“状态/动作/评估”函数，不必重复算法代码。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import heapq  # ↑ 优先队列，A* 的核心数据结构。
import math  # ↑ log、sqrt。
import random  # ↑ 模拟退火与 MCTS 的随机采样。
from typing import Any, Callable, Hashable  # ↑ 类型提示。


def astar(graph: dict[Hashable, list[tuple[Hashable, float]]], start: Hashable, goal: Hashable,
          heuristic: Callable[[Hashable], float] | None = None) -> dict:
    """A* 最短路搜索。

    参数：
    - graph：邻接表 {节点: [(邻居, 边权), ...]}；
    - start / goal：起点与终点；
    - heuristic：启发函数 h(n)，必须满足“不高估真实距离”才保证最优（可采纳性）。

    返回：{"path": [...], "cost": 数值, "visited": 扩展节点数}

    为什么 A* 优于 Dijkstra：Dijkstra 按 g(n) 扩展，A* 按 f=g+h 扩展，
    有方向性引导时可以少扩展大量无关节点，同时仍保证最优。
    """
    # ↓ 默认启发函数为 0，此时退化为 Dijkstra，仍然正确。
    if heuristic is None:
        # ↓ lambda 返回 0。
        heuristic = lambda _n: 0.0
    # ↓ 优先队列元素：(f 值, 计数, 节点)，计数用于打破 f 相同时的比较问题。
    open_heap: list[tuple[float, int, Hashable]] = []
    # ↓ 计数器。
    counter = 0
    # ↓ 起点入堆：g=0，f=h(start)。
    heapq.heappush(open_heap, (heuristic(start), counter, start))
    # ↓ 记录每个节点当前最小 g 值。
    g_score: dict[Hashable, float] = {start: 0.0}
    # ↓ 父节点，用于回溯路径。
    parent: dict[Hashable, Hashable | None] = {start: None}
    # ↓ 已扩展集合。
    closed: set = set()
    # ↓ 扩展计数。
    visited = 0
    # ↓ 主循环。
    while open_heap:
        # ↓ 取出 f 最小的节点。
        _, _, node = heapq.heappop(open_heap)
        # ↓ 已扩展过则跳过（可能存在重复入堆）。
        if node in closed:
            continue
        # ↓ 标记扩展。
        closed.add(node)
        # ↓ 计数。
        visited += 1
        # ↓ 到达目标：回溯路径。
        if node == goal:
            # ↓ 路径列表。
            path = []
            # ↓ 从目标往回走。
            cur: Hashable | None = node
            # ↓ 直到起点。
            while cur is not None:
                # ↓ 头插。
                path.append(cur)
                # ↓ 取父节点。
                cur = parent[cur]
            # ↓ 反转得到起点到终点。
            path.reverse()
            # ↓ 返回结果。
            return {"path": path, "cost": round(g_score[node], 4), "visited": visited}
        # ↓ 遍历邻居。
        for neighbor, weight in graph.get(node, []):
            # ↓ 已扩展的邻居跳过。
            if neighbor in closed:
                continue
            # ↓ 新的 g 值。
            tentative = g_score[node] + weight
            # ↓ 如果更优则更新。
            if tentative < g_score.get(neighbor, float("inf")):
                # ↓ 更新 g。
                g_score[neighbor] = tentative
                # ↓ 更新父节点。
                parent[neighbor] = node
                # ↓ f = g + h。
                f = tentative + heuristic(neighbor)
                # ↓ 入堆。
                counter += 1
                heapq.heappush(open_heap, (f, counter, neighbor))
    # ↓ 没有路径。
    return {"path": [], "cost": float("inf"), "visited": visited}


def grid_astar(grid: list[list[int]], start: tuple[int, int], goal: tuple[int, int],
               allow_diagonal: bool = True) -> dict:
    """网格地图上的 A*：0 表示可通行，1 表示障碍。

    这是“杭州文旅规划/无障碍导航/交通诱导”等项目的基础算法；
    启发函数使用八方向或四方向的欧氏/曼哈顿距离。
    """
    # ↓ 行数。
    rows = len(grid)
    # ↓ 列数。
    cols = len(grid[0]) if rows else 0
    # ↓ 方向：八方向含对角；四方向只上下左右。
    moves = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    # ↓ 增加对角方向。
    if allow_diagonal:
        moves += [(-1, -1), (-1, 1), (1, -1), (1, 1)]

    def neighbors(node):
        """生成可通行邻居与代价；对角移动代价为 √2。"""
        # ↓ 解包。
        r, c = node
        # ↓ 结果。
        out = []
        # ↓ 遍历方向。
        for dr, dc in moves:
            # ↓ 新坐标。
            nr, nc = r + dr, c + dc
            # ↓ 越界检查。
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            # ↓ 障碍检查。
            if grid[nr][nc] == 1:
                continue
            # ↓ 对角代价。
            cost = math.sqrt(2) if dr and dc else 1.0
            # ↓ 追加。
            out.append(((nr, nc), cost))
        # ↓ 返回。
        return out

    # ↓ 构造邻接表（只构造起点可达的部分，避免大网格内存爆炸）。
    graph: dict = {}
    # ↓ BFS 遍历可达格。
    queue = [start]
    # ↓ 已访问。
    seen = {start}
    # ↓ 循环。
    while queue:
        # ↓ 取出。
        node = queue.pop()
        # ↓ 邻居。
        nbrs = neighbors(node)
        # ↓ 记录。
        graph[node] = nbrs
        # ↓ 继续扩散。
        for nb, _ in nbrs:
            # ↓ 未访问则加入。
            if nb not in seen:
                seen.add(nb)
                queue.append(nb)

    # ↓ 启发函数：欧氏距离；对角允许时更接近真实代价。
    def h(node):
        # ↓ 解包。
        r, c = node
        # ↓ 距离。
        return math.hypot(r - goal[0], c - goal[1])

    # ↓ 调用通用 A*。
    return astar(graph, start, goal, h)


def bfs(graph: dict[Hashable, list], start: Hashable, goal: Hashable) -> list:
    """广度优先搜索：无权图最短路；返回节点序列，找不到返回空列表。"""
    # ↓ 队列。
    queue = [start]
    # ↓ 父节点。
    parent = {start: None}
    # ↓ 循环。
    while queue:
        # ↓ 从头部取（列表 pop(0) 在演示规模下可接受）。
        node = queue.pop(0)
        # ↓ 找到目标。
        if node == goal:
            # ↓ 回溯。
            path = []
            # ↓ 反向。
            cur = node
            # ↓ 直到起点。
            while cur is not None:
                # ↓ 头插。
                path.append(cur)
                # ↓ 父节点。
                cur = parent[cur]
            # ↓ 反转。
            path.reverse()
            # ↓ 返回。
            return path
        # ↓ 邻居。
        for nb in graph.get(node, []):
            # ↓ 邻接表元素可能是 (邻居, 权重) 元组。
            neighbor = nb[0] if isinstance(nb, tuple) else nb
            # ↓ 未访问。
            if neighbor not in parent:
                # ↓ 记录父节点。
                parent[neighbor] = node
                # ↓ 入队。
                queue.append(neighbor)
    # ↓ 未找到。
    return []


def dfs(graph: dict[Hashable, list], start: Hashable, goal: Hashable) -> list:
    """深度优先搜索：用于演示回溯与路径存在性判断。"""
    # ↓ 栈。
    stack = [(start, [start])]
    # ↓ 已访问。
    seen = set()
    # ↓ 循环。
    while stack:
        # ↓ 取栈顶。
        node, path = stack.pop()
        # ↓ 目标。
        if node == goal:
            # ↓ 返回路径。
            return path
        # ↓ 跳过重复。
        if node in seen:
            continue
        # ↓ 标记。
        seen.add(node)
        # ↓ 邻居逆序入栈，保证按原顺序访问。
        for nb in reversed(graph.get(node, [])):
            # ↓ 元素可能是元组。
            neighbor = nb[0] if isinstance(nb, tuple) else nb
            # ↓ 未访问。
            if neighbor not in seen:
                # ↓ 入栈并携带路径。
                stack.append((neighbor, path + [neighbor]))
    # ↓ 未找到。
    return []


def minimax(game, state: Any, depth: int = 4, player: int = 1, alpha: float = -math.inf,
            beta: float = math.inf) -> dict:
    """极小极大搜索 + α-β 剪枝。

    参数 game 需要实现：
    - game.moves(state, player) -> [动作, ...]
    - game.apply(state, action, player) -> 新状态
    - game.is_terminal(state) -> bool
    - game.evaluate(state, player) -> 从 player 视角的分数

    返回 {"score": 分数, "move": 最佳动作}。

    α-β 剪枝原理：若某分支已经确定比当前最优差，就不必继续搜索，
    在理想排序下可把复杂度从 O(b^d) 降到 O(b^(d/2))。
    """
    # ↓ 终止状态直接评估。
    if depth <= 0 or game.is_terminal(state):
        # ↓ 返回评估值，无动作。
        return {"score": game.evaluate(state, player), "move": None}
    # ↓ 当前玩家最大化。
    maximizing = player == 1
    # ↓ 初始化最优值。
    best_score = -math.inf if maximizing else math.inf
    # ↓ 最优动作。
    best_move = None
    # ↓ 遍历动作。
    for action in game.moves(state, player):
        # ↓ 应用动作得到新状态。
        new_state = game.apply(state, action, player)
        # ↓ 对手视角做递归；depth-1。
        result = minimax(game, new_state, depth - 1, -player, alpha, beta)
        # ↓ 分数。
        score = result["score"]
        # ↓ 最大化。
        if maximizing:
            # ↓ 更优则更新。
            if score > best_score:
                best_score = score
                best_move = action
            # ↓ α 更新。
            alpha = max(alpha, best_score)
        else:
            # ↓ 最小化。
            if score < best_score:
                best_score = score
                best_move = action
            # ↓ β 更新。
            beta = min(beta, best_score)
        # ↓ 剪枝条件。
        if beta <= alpha:
            break
    # ↓ 返回。
    return {"score": best_score, "move": best_move}


class MCTSNode:
    """蒙特卡洛树搜索节点：记录访问次数、累计收益、父节点与子节点。"""

    def __init__(self, state: Any, parent: "MCTSNode | None" = None, action: Any = None, player: int = 1):
        # ↓ 状态。
        self.state = state
        # ↓ 父节点。
        self.parent = parent
        # ↓ 从父节点到达此节点的动作。
        self.action = action
        # ↓ 轮到谁行动。
        self.player = player
        # ↓ 访问次数。
        self.visits = 0
        # ↓ 累计收益（从根玩家视角）。
        self.value = 0.0
        # ↓ 子节点。
        self.children: list["MCTSNode"] = []
        # ↓ 是否已展开。
        self.expanded = False
        # ↓ 未尝试动作。
        self.untried: list = []

    def ucb(self, c: float = 1.414) -> float:
        """UCB1 公式：平均收益 + 探索项；c 控制探索/利用平衡。"""
        # ↓ 未访问过的节点优先。
        if self.visits == 0:
            return float("inf")
        # ↓ 平均收益。
        exploit = self.value / self.visits
        # ↓ 探索项。
        explore = c * math.sqrt(math.log(max(1, self.parent.visits)) / self.visits) if self.parent else 0.0
        # ↓ 返回。
        return exploit + explore


def mcts(root_state: Any, game, iterations: int = 400, c: float = 1.414, seed: int = 42) -> dict:
    """蒙特卡洛树搜索主循环：选择 → 扩展 → 模拟 → 回传。

    参数 game 需要实现：
    - game.moves(state, player)
    - game.apply(state, action, player)
    - game.is_terminal(state)
    - game.current_player(state)
    - game.simulate(state, player, rng) -> 收益（从 player 视角）
    """
    # ↓ 随机数。
    rng = random.Random(seed)
    # ↓ 根节点。
    root = MCTSNode(root_state, None, None, game.current_player(root_state))
    # ↓ 迭代。
    for _ in range(max(1, int(iterations))):
        # ↓ ---------- 1. 选择 ----------
        node = root
        # ↓ 当节点完全展开且非终止时，选择 UCB 最大的子节点。
        while node.untried == [] and node.children and not game.is_terminal(node.state):
            # ↓ 选 UCB 最大。
            node = max(node.children, key=lambda ch: ch.ucb(c))
        # ↓ ---------- 2. 扩展 ----------
        # ↓ 还有未尝试动作且非终止则扩展一个。
        if not game.is_terminal(node.state):
            # ↓ 首次访问时填充动作列表。
            if not node.expanded:
                # ↓ 获取动作。
                node.untried = list(game.moves(node.state, node.player))
                # ↓ 标记。
                node.expanded = True
            # ↓ 有动作则随机选一个扩展。
            if node.untried:
                # ↓ 弹出动作。
                action = node.untried.pop(rng.randrange(len(node.untried)))
                # ↓ 新状态。
                new_state = game.apply(node.state, action, node.player)
                # ↓ 子节点。
                child = MCTSNode(new_state, node, action, -node.player)
                # ↓ 挂载。
                node.children.append(child)
                # ↓ 进入子节点。
                node = child
        # ↓ ---------- 3. 模拟 ----------
        # ↓ 从当前节点随机对弈到终局（或达到深度上限）。
        reward = game.simulate(node.state, root.player, rng)
        # ↓ ---------- 4. 回传 ----------
        # ↓ 沿路径更新。
        while node is not None:
            # ↓ 访问数 +1。
            node.visits += 1
            # ↓ 收益按视角转换：根玩家视角的收益直接累加。
            node.value += reward if node.player == root.player else -reward
            # ↓ 上移。
            node = node.parent
    # ↓ 选择访问次数最多的子节点动作。
    if not root.children:
        # ↓ 没有可用动作。
        return {"action": None, "visits": 0, "value": 0.0}
    # ↓ 最佳子节点。
    best = max(root.children, key=lambda ch: (ch.visits, ch.value))
    # ↓ 返回。
    return {"action": best.action, "visits": best.visits, "value": best.value / max(1, best.visits)}


def two_opt(order: list[int], dist: list[list[float]], max_pass: int = 20) -> dict:
    """2-opt 局部搜索：反复翻转路径中的一段，消除交叉边，改进 TSP 路线。

    时间复杂度 O(n^2 * pass)，景点数量通常 < 30，完全够用。
    """
    # ↓ 复制，避免修改调用方数据。
    best = order[:]

    # ↓ 当前长度。
    def length(seq):
        # ↓ 累加相邻距离（含回到起点）。
        return sum(dist[seq[i]][seq[(i + 1) % len(seq)]] for i in range(len(seq)))

    # ↓ 当前长度。
    best_len = length(best)
    # ↓ 多轮改进。
    for _ in range(max_pass):
        # ↓ 本轮是否改进。
        improved = False
        # ↓ 枚举 i<j。
        for i in range(len(best) - 1):
            # ↓ j 从 i+2 开始，避免无意义交换。
            for j in range(i + 2, len(best)):
                # ↓ 翻转 i+1..j 段。
                candidate = best[:i + 1] + best[i + 1:j + 1][::-1] + best[j + 1:]
                # ↓ 新长度。
                cand_len = length(candidate)
                # ↓ 更短则接受。
                if cand_len < best_len - 1e-9:
                    # ↓ 更新。
                    best, best_len = candidate, cand_len
                    # ↓ 标记改进。
                    improved = True
        # ↓ 没有改进则提前结束。
        if not improved:
            break
    # ↓ 返回。
    return {"order": best, "length": round(best_len, 4)}


def simulated_annealing(objective: Callable[[Any], float], initial: Any,
                        neighbor: Callable[[Any], Any], iterations: int = 2000,
                        temperature: float = 1.0, cooling: float = 0.995, seed: int = 42) -> dict:
    """模拟退火：以一定概率接受更差的解，避免陷入局部最优。

    参数：
    - objective：越小越好的目标函数；
    - neighbor：由当前解生成邻居解；
    - temperature/cooling：初始温度与降温系数。
    """
    # ↓ 随机数。
    rng = random.Random(seed)
    # ↓ 当前解。
    current = initial
    # ↓ 当前目标值。
    current_score = objective(current)
    # ↓ 最优解。
    best = current
    # ↓ 最优值。
    best_score = current_score
    # ↓ 温度。
    temp = temperature
    # ↓ 迭代。
    for _ in range(iterations):
        # ↓ 邻居。
        candidate = neighbor(current)
        # ↓ 目标值。
        score = objective(candidate)
        # ↓ 差值。
        delta = score - current_score
        # ↓ Metropolis 准则：更优直接接受；更差按 exp(-delta/T) 概率接受。
        if delta < 0 or rng.random() < math.exp(-max(0.0, delta) / max(temp, 1e-9)):
            # ↓ 接受。
            current, current_score = candidate, score
            # ↓ 更新全局最优。
            if score < best_score:
                best, best_score = candidate, score
        # ↓ 降温。
        temp *= cooling
    # ↓ 返回。
    return {"solution": best, "score": best_score}
