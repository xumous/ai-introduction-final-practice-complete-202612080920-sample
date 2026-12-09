# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须用 UTF-8 保存，避免 Windows 默认编码把中文读成乱码。
"""
grid_dispatch.py —— 网格派件环境、动态拥堵、Q-Learning 训练循环与 A* 基线。

为什么需要这个新文件：
1. 平台自带的 `app/core/rl.py` 只提供单终点 GridWorld，而本题需要“按顺序访问多个目标”的
   多目标派件任务，状态里还必须包含目标序号与局部拥堵特征；
2. 训练脚本与业务后端必须使用完全相同的环境、奖励函数与评估口径，否则界面上的对比数字
   与 `models/metrics.json` 会对不上；
3. 把环境与算法集中在一个纯 Python 模块里，既可以被 `ml/train_rl.py` 离线调用，也可以被
   `app/domain.py` 在线调用，不依赖 Flask 或数据库。

知识点：
- 马尔可夫决策过程（MDP）：状态 S、动作 A、转移 P、奖励 R、折扣 γ；
- 表格型 Q-Learning：用贝尔曼方程迭代 Q(s,a)，ε-贪婪平衡探索与利用；
- A*：f(n)=g(n)+h(n)，曼哈顿距离在四连通网格上可采纳（不高估），因此保证最优；
- 动态拥堵：拥堵只增加通行代价、不封路，因此不需要额外检查连通性。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销并避免循环引用。

import math  # ↑ 计算无穷大与四舍五入；A* 的无穷代价需要 math.inf。
import random  # ↑ 采样拥堵、打破 Q 值平局、复现实验随机性。
import time  # ↑ 训练循环统计真实耗时，并支持“时间预算”提前停止。
from collections import deque  # ↑ BFS 检查路径是否可达（仅障碍会影响连通性）。

from . import search  # ↑ 复用平台已实现的通用 A*，避免重复造轮子。
from .rl import QLearning  # ↑ 复用平台已实现的表格型 Q-Learning 更新与保存逻辑。

# ------------------------------ 常量与动作 ------------------------------

# ↓ 四个动作的位移：0 上、1 下、2 左、3 右。顺序必须固定，Q 表的列下标依赖它。
ACTIONS = [(-1, 0), (1, 0), (0, -1), (0, 1)]
# ↓ 动作英文名：写入 info 与前端提示，便于调试时读懂智能体做了什么。
ACTION_NAMES = ["up", "down", "left", "right"]
# ↓ 动作中文名：方法页与回放说明使用，保持双语一致。
ACTION_NAMES_ZH = ["上", "下", "左", "右"]
# ↓ 每走一步的固定惩罚：负数鼓励更短路线，避免智能体原地绕圈。
STEP_COST = -1.0
# ↓ 撞墙或越界的额外惩罚：让“无效动作”明显劣于正常移动。
COLLISION_COST = -3.0
# ↓ 每完成一个中间派送目标的奖励：形成“先去下一个目标”的正向信号。
WAYPOINT_REWARD = 60.0
# ↓ 完成最后一个目标的额外奖励：比中间目标更大，强调“全部送完”才是成功。
FINISH_REWARD = 100.0
# ↓ 拥堵严重度每 1 级的额外惩罚：严重度 1/2/3 分别扣 4/8/12，鼓励绕行。
CONGESTION_UNIT = -4.0
# ↓ A* 评估时拥堵每 1 级折算的通行代价：与训练奖励保持同方向，方便比较。
CONGESTION_COST_UNIT = 2.0


def _as_cell(value) -> tuple[int, int]:
    """把 [r, c] 或 (r, c) 统一成整数元组，并拒绝非法形状。"""
    # ↓ 先判断长度，避免对整数或字符串做下标访问时抛出难以理解的异常。
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        # ↓ 抛出明确错误，调用方（接口层）会把它转换成 400 响应。
        raise ValueError("cell must be a pair [row, col]")
    # ↓ 转成 int 并返回元组；int() 同时接受 3 与 "3"，但非法字符串会抛 ValueError。
    return int(value[0]), int(value[1])


class DispatchMap:
    """一张派件地图：尺寸、起点、按顺序访问的目标、障碍与拥堵配置。"""

    def __init__(self, key: str, name: dict | str, rows: int, cols: int, start, targets,
                 obstacles=None, congestion: dict | None = None):
        # ↓ 地图标识：前端、数据库与模型文件名都用它，因此只保留短字符串。
        self.key = str(key)[:40]
        # ↓ 双语名称：允许传入字符串（训练脚本简化）或 {en, zh} 字典。
        self.name = name if isinstance(name, dict) else {"en": str(name), "zh": str(name)}
        # ↓ 行数与列数：至少 4，避免出现无法移动的退化地图。
        self.rows = max(4, int(rows))
        # ↓ 列数同上。
        self.cols = max(4, int(cols))
        # ↓ 起点：统一转成整数元组。
        self.start = _as_cell(start)
        # ↓ 目标序列：去重但保留顺序；最多 6 个，避免回合过长。
        self.targets = self._clean_targets(targets)
        # ↓ 障碍集合：去重后过滤越界与与起点/目标重叠的格子。
        self.obstacles = self._clean_obstacles(obstacles or [])
        # ↓ 拥堵课程配置：密度起止值、触发概率、最大严重度、中途重采样间隔。
        self.congestion_config = dict(congestion or {})

    def _clean_targets(self, targets) -> list[tuple[int, int]]:
        """清理目标序列：保留顺序、去重、检查边界，并保证至少一个目标。"""
        # ↓ 结果列表。
        out: list[tuple[int, int]] = []
        # ↓ 遍历原始目标。
        for item in list(targets or []):
            # ↓ 转成元组；非法形状会抛 ValueError。
            cell = _as_cell(item)
            # ↓ 越界目标直接忽略，避免训练时永远无法成功。
            if not (0 <= cell[0] < self.rows and 0 <= cell[1] < self.cols):
                continue
            # ↓ 重复目标只保留第一次出现的位置，保持派送顺序语义。
            if cell in out:
                continue
            # ↓ 追加。
            out.append(cell)
            # ↓ 最多 6 个目标。
            if len(out) >= 6:
                break
        # ↓ 如果没有合法目标，就取右下角作为兜底，保证环境仍可运行。
        if not out:
            out = [(self.rows - 1, self.cols - 1)]
        # ↓ 返回清理后的序列。
        return out

    def _clean_obstacles(self, obstacles) -> set[tuple[int, int]]:
        """清理障碍：去重、越界过滤，并禁止覆盖起点与任何目标。"""
        # ↓ 受保护格子：起点与目标必须可通行。
        protected = {self.start, *self.targets}
        # ↓ 结果集合。
        out: set[tuple[int, int]] = set()
        # ↓ 遍历原始障碍。
        for item in obstacles:
            # ↓ 转元组；非法项抛出 ValueError，让接口层返回明确提示。
            cell = _as_cell(item)
            # ↓ 越界过滤。
            if not (0 <= cell[0] < self.rows and 0 <= cell[1] < self.cols):
                continue
            # ↓ 保护起点与目标。
            if cell in protected:
                continue
            # ↓ 加入集合自动去重。
            out.add(cell)
        # ↓ 返回。
        return out

    def inside(self, r: int, c: int) -> bool:
        """判断坐标是否在地图内部。"""
        # ↓ 四个边界同时满足才算内部。
        return 0 <= r < self.rows and 0 <= c < self.cols

    def walkable(self, r: int, c: int) -> bool:
        """判断格子是否可通行：在界内且不是障碍。"""
        # ↓ 先判断边界，再判断障碍；短路求值避免对越界坐标查集合。
        return self.inside(r, c) and (r, c) not in self.obstacles

    def free_cells(self) -> list[tuple[int, int]]:
        """返回所有可通行格子，供拥堵采样使用。"""
        # ↓ 列表推导式：逐行逐列扫描，规模最大 12×12，开销可以忽略。
        return [(r, c) for r in range(self.rows) for c in range(self.cols) if (r, c) not in self.obstacles]

    def to_dict(self, include_grid: bool = False) -> dict:
        """把地图转成 JSON 友好的字典，供接口与前端渲染。"""
        # ↓ 基础字段。
        payload = {
            "key": self.key,
            "name": self.name,
            "rows": self.rows,
            "cols": self.cols,
            "start": list(self.start),
            "targets": [list(t) for t in self.targets],
            "obstacles": [list(o) for o in sorted(self.obstacles)],
            "congestion": self.congestion_config,
        }
        # ↓ 可选地附带字符网格，便于调试或第三方调用直接看地图。
        if include_grid:
            # ↓ 生成字符矩阵。
            grid = []
            # ↓ 逐行构造。
            for r in range(self.rows):
                # ↓ 当前行。
                row = []
                # ↓ 逐列判断优先级：障碍 > 起点 > 目标 > 空格。
                for c in range(self.cols):
                    # ↓ 障碍。
                    if (r, c) in self.obstacles:
                        row.append("#")
                    # ↓ 起点。
                    elif (r, c) == self.start:
                        row.append("S")
                    # ↓ 目标。
                    elif (r, c) in self.targets:
                        row.append("G")
                    # ↓ 普通可通行格。
                    else:
                        row.append(".")
                # ↓ 追加行。
                grid.append(row)
            # ↓ 写入结果。
            payload["grid"] = grid
        # ↓ 返回。
        return payload


class DispatchEnv:
    """多目标派件环境：支持课程式拥堵、中途重采样与局部拥堵观测。"""

    def __init__(self, game_map: DispatchMap, density: float = 0.05, rate: float = 0.7,
                 max_severity: int = 3, max_steps: int = 170, switch_every: int = 0,
                 seed: int = 42, congestion: dict | None = None):
        # ↓ 地图对象。
        self.map = game_map
        # ↓ 拥堵密度：可通行格中约有 density 比例被标记为拥堵。
        self.density = max(0.0, min(0.5, float(density)))
        # ↓ 每回合触发拥堵的概率：1.0 表示每回合都有拥堵（评估用）。
        self.rate = max(0.0, min(1.0, float(rate)))
        # ↓ 拥堵严重度上限：1..3。
        self.max_severity = max(1, min(5, int(max_severity)))
        # ↓ 回合步数上限：超过即判定失败，防止智能体无限绕圈。
        self.max_steps = max(10, int(max_steps))
        # ↓ 中途重采样间隔：0 表示整个回合使用同一张拥堵图。
        self.switch_every = max(0, int(switch_every))
        # ↓ 随机数生成器：固定种子保证训练与评估可复现。
        self.rng = random.Random(seed)
        # ↓ 固定拥堵（模拟接口传入时使用）：None 表示每回合随机采样。
        self.fixed_congestion = None if congestion is None else self._sanitize_congestion(congestion)
        # ↓ 当前拥堵图：格子 -> 严重度。
        self.congestion: dict[tuple[int, int], int] = {}
        # ↓ 当前位置。
        self.pos = self.map.start
        # ↓ 下一个要访问的目标下标。
        self.goal_index = 0
        # ↓ 已走步数。
        self.steps = 0
        # ↓ 累计奖励。
        self.total_reward = 0.0
        # ↓ 轨迹：回放、评分与调试都使用它。
        self.path: list[tuple[int, int]] = [self.map.start]
        # ↓ 本回合每个格子被访问的次数：执行策略用它抑制来回震荡。
        self.visit_counts: dict[tuple[int, int], int] = {self.map.start: 1}
        # ↓ 已按顺序完成的目标坐标。
        self.visited_targets: list[tuple[int, int]] = []
        # ↓ 是否结束。
        self.done = False
        # ↓ 是否成功：只有按顺序访问完全部目标才为 True。
        self.success = False
        # ↓ 最近一次 step 是否撞墙，用于可视化提示。
        self.last_blocked = False
        # ↓ 静态地形引导距离：每个目标一张 BFS 距离表，用于打破 Q 值平局与低训练量兜底。
        self.guides = [bfs_distances(self.map, target) for target in self.map.targets]

    def _sanitize_congestion(self, congestion: dict) -> dict[tuple[int, int], int]:
        """把外部传入的拥堵字典清洗成“合法格 -> 1..5 严重度”。"""
        # ↓ 结果。
        out: dict[tuple[int, int], int] = {}
        # ↓ 遍历键值。
        for key, value in dict(congestion or {}).items():
            # ↓ 支持 (r,c)、[r,c] 两种键形式。
            cell = _as_cell(key)
            # ↓ 忽略障碍与越界格：拥堵只能出现在可通行格。
            if not self.map.walkable(cell[0], cell[1]):
                continue
            # ↓ 严重度夹在 1..max_severity 之间。
            severity = max(1, min(self.max_severity, int(value)))
            # ↓ 写入。
            out[cell] = severity
        # ↓ 返回。
        return out

    def sample_congestion(self, density: float | None = None, exclude=None) -> dict[tuple[int, int], int]:
        """随机采样一张拥堵图；exclude 中的格子保证不被标记。"""
        # ↓ 受保护集合：起点、全部目标与调用方额外排除的格子。
        protected = {self.map.start, *self.map.targets, *_as_cells(exclude or [])}
        # ↓ 候选格：可通行且不在保护集合中。
        candidates = [cell for cell in self.map.free_cells() if cell not in protected]
        # ↓ 没有候选格时返回空拥堵，避免空列表 sample 抛异常。
        if not candidates:
            return {}
        # ↓ 实际密度：允许调用方临时覆盖（评估时使用更高密度）。
        mass = self.density if density is None else max(0.0, min(0.5, float(density)))
        # ↓ 拥堵数量：四舍五入，至少 0 个，至多全部候选格。
        count = max(0, min(len(candidates), int(round(mass * len(candidates)))))
        # ↓ 随机抽取不重复的格子。
        chosen = self.rng.sample(candidates, count)
        # ↓ 结果字典。
        out: dict[tuple[int, int], int] = {}
        # ↓ 为每个格子随机分配严重度。
        for cell in chosen:
            # ↓ randint 含两端；严重度 1 表示轻度，3 表示严重。
            out[cell] = self.rng.randint(1, self.max_severity)
        # ↓ 返回。
        return out

    def reset(self, congestion: dict | None = None, density: float | None = None) -> str:
        """重置到起点并决定本回合的拥堵图；返回初始状态键。"""
        # ↓ 显式传入拥堵时优先使用（模拟接口需要精确复现某张图）。
        if congestion is not None:
            # ↓ 清洗后写入。
            self.congestion = self._sanitize_congestion(congestion)
        # ↓ 否则如果构造时固定了拥堵，则每回合都复用同一张图。
        elif self.fixed_congestion is not None:
            # ↓ 复制一份，避免外部修改影响环境。
            self.congestion = dict(self.fixed_congestion)
        # ↓ 否则按 rate 概率决定本回合是否有拥堵。
        elif self.rng.random() < self.rate:
            # ↓ 采样新拥堵图。
            self.congestion = self.sample_congestion(density=density)
        # ↓ 未触发拥堵：空图，训练智能体学会“无拥堵时走最短”。
        else:
            # ↓ 空字典。
            self.congestion = {}
        # ↓ 重置位置。
        self.pos = self.map.start
        # ↓ 重置目标下标。
        self.goal_index = 0
        # ↓ 重置步数。
        self.steps = 0
        # ↓ 重置累计奖励。
        self.total_reward = 0.0
        # ↓ 重置轨迹。
        self.path = [self.map.start]
        # ↓ 重置访问计数。
        self.visit_counts = {self.map.start: 1}
        # ↓ 重置已访问目标。
        self.visited_targets = []
        # ↓ 重置结束标记。
        self.done = False
        # ↓ 重置成功标记。
        self.success = False
        # ↓ 重置撞墙标记。
        self.last_blocked = False
        # ↓ 返回初始状态键。
        return self.observe()

    def _local_mask(self) -> int:
        """保留局部拥堵掩码的计算，仅用于诊断展示，不再放入 Q 状态。

        为什么最终不把拥堵掩码放进状态：
        局部掩码会让同一个 Q 状态对应多种全局拥堵格局（状态别名），
        在静态拥堵回合中训练出的 Q 值会互相冲突，贪心执行容易出现来回震荡。
        本项目改为“纯位置状态 + 执行时一步拥堵前瞻”，既保持表格 Q-Learning 稳定收敛，
        又能在回放时对当前拥堵做出反应。
        """
        # ↓ 当前坐标。
        r, c = self.pos
        # ↓ 掩码初值。
        mask = 0
        # ↓ 第 0 位：当前格是否拥堵。
        if (r, c) in self.congestion:
            # ↓ 置位。
            mask |= 1
        # ↓ 第 1..4 位分别对应上、下、左、右。
        for index, (dr, dc) in enumerate(ACTIONS):
            # ↓ 邻居坐标。
            nr, nc = r + dr, c + dc
            # ↓ 邻居拥堵则置位。
            if (nr, nc) in self.congestion:
                # ↓ 位移 index+1。
                mask |= 1 << (index + 1)
        # ↓ 返回 0..31 的整数。
        return mask

    def observe(self) -> str:
        """返回 Q 表使用的状态键：行、列、下一个目标序号。

        拥堵不进入状态键，原因见 `_local_mask` 的说明；
        执行策略通过 `congestion_greedy_action` 对即时拥堵做一步前瞻。
        """
        # ↓ 使用字符串键可以跳过 QLearning 内部昂贵的 JSON 序列化。
        return f"{self.pos[0]},{self.pos[1]},{self.goal_index}"

    def step(self, action: int):
        """执行一个动作，返回 (next_state_key, reward, done, info)。"""
        # ↓ 非法动作按“原地等待”处理，避免抛异常中断训练。
        dr, dc = ACTIONS[action] if 0 <= action < len(ACTIONS) else (0, 0)
        # ↓ 当前坐标。
        r, c = self.pos
        # ↓ 目标坐标。
        nr, nc = r + dr, c + dc
        # ↓ 基础步进惩罚。
        reward = STEP_COST
        # ↓ 默认没有进入拥堵格。
        hit = 0
        # ↓ 默认没有撞墙。
        blocked = False
        # ↓ 越界或障碍：留在原地并追加碰撞惩罚。
        if not self.map.walkable(nr, nc):
            # ↓ 原地不动。
            nr, nc = r, c
            # ↓ 追加惩罚。
            reward += COLLISION_COST
            # ↓ 标记撞墙。
            blocked = True
        # ↓ 正常移动：检查目标格拥堵严重度。
        else:
            # ↓ get 默认 0，表示不拥堵。
            hit = int(self.congestion.get((nr, nc), 0))
            # ↓ 拥堵惩罚与严重度成正比。
            if hit:
                # ↓ 例如严重度 2 扣 8 分。
                reward += CONGESTION_UNIT * hit
        # ↓ 更新位置。
        self.pos = (nr, nc)
        # ↓ 步数加一。
        self.steps += 1
        # ↓ 记录轨迹（撞墙时追加的是原地坐标，回放时能看到停留）。
        self.path.append((nr, nc))
        # ↓ 记录访问次数：执行策略用它对重复访问做惩罚。
        self.visit_counts[(nr, nc)] = self.visit_counts.get((nr, nc), 0) + 1
        # ↓ 累计奖励。
        self.total_reward += reward
        # ↓ 撞墙标记供 info 使用。
        self.last_blocked = blocked
        # ↓ 到达当前目标：只有按顺序走到目标才触发奖励。
        if (not blocked) and self.pos == self.map.targets[self.goal_index]:
            # ↓ 如果这是最后一个目标：完成全部派送。
            if self.goal_index == len(self.map.targets) - 1:
                # ↓ 追加完成奖励。
                reward += FINISH_REWARD
                # ↓ 累计奖励同步补上。
                self.total_reward += FINISH_REWARD
                # ↓ 记录访问。
                self.visited_targets.append(self.pos)
                # ↓ 标记成功。
                self.success = True
                # ↓ 回合结束。
                self.done = True
            # ↓ 否则只是中间目标。
            else:
                # ↓ 追加中间奖励。
                reward += WAYPOINT_REWARD
                # ↓ 累计奖励同步补上。
                self.total_reward += WAYPOINT_REWARD
                # ↓ 记录访问。
                self.visited_targets.append(self.pos)
                # ↓ 目标下标前进。
                self.goal_index += 1
        # ↓ 中途动态拥堵：每 switch_every 步重采样一次，模拟“突发拥堵”。
        if self.switch_every and not self.done and self.steps % self.switch_every == 0:
            # ↓ 保留当前位置与尚未访问的目标不被标记，避免“脚下突然拥堵”。
            remaining = list(self.map.targets[self.goal_index:])
            # ↓ 重采样拥堵图。
            self.congestion = self.sample_congestion(exclude={self.pos, *remaining})
        # ↓ 超时判定：步数达到上限仍未完成则失败结束。
        if not self.done and self.steps >= self.max_steps:
            # ↓ 结束回合。
            self.done = True
            # ↓ 成功标记仍为 False（只有到达最后一个目标才置 True）。
            self.success = False
        # ↓ info 提供前端与训练日志需要的细节。
        info = {
            "success": self.success,
            "steps": self.steps,
            "action": ACTION_NAMES[action] if 0 <= action < len(ACTIONS) else "wait",
            "blocked": blocked,
            "congestion": hit,
            "waypoint": self.goal_index,
            "last_target": self.goal_index >= len(self.map.targets),
        }
        # ↓ 返回下一个状态键、奖励、结束标记与信息。
        return self.observe(), reward, self.done, info


def _as_cells(values) -> list[tuple[int, int]]:
    """把多个 [r,c] 统一转换成元组列表，供排除集合使用。"""
    # ↓ 结果。
    out: list[tuple[int, int]] = []
    # ↓ 遍历。
    for value in values or []:
        # ↓ 支持 {"r":..,"c":..} 字典与 [r,c] 列表两种输入。
        if isinstance(value, dict):
            # ↓ 取出并转换。
            out.append((int(value.get("r", 0)), int(value.get("c", 0))))
        # ↓ 其它形式交给 _as_cell 校验。
        else:
            # ↓ 追加。
            out.append(_as_cell(value))
    # ↓ 返回。
    return out


def congestion_to_list(congestion: dict) -> list[dict]:
    """把拥堵字典转成前端易渲染的列表，并按行列排序。"""
    # ↓ 排序后逐个转换，保证界面显示稳定。
    return [{"r": int(cell[0]), "c": int(cell[1]), "severity": int(sev)}
            for cell, sev in sorted(dict(congestion or {}).items(), key=lambda item: (item[0][0], item[0][1]))]


def build_agent(alpha: float = 0.2, gamma: float = 0.95, epsilon: float = 0.3,
                decay: float = 0.995, seed: int = 42) -> QLearning:
    """构造表格型 Q-Learning 智能体，参数统一在这里夹取到合理范围。"""
    # ↓ 学习率：太小收敛慢，太大震荡；限制在 0.01..0.9。
    alpha = max(0.01, min(0.9, float(alpha)))
    # ↓ 折扣因子：必须小于 1，否则长期回报可能不收敛。
    gamma = max(0.5, min(0.99, float(gamma)))
    # ↓ 初始探索率。
    epsilon = max(0.0, min(1.0, float(epsilon)))
    # ↓ 每回合衰减系数：限制在 0.9..1.0，避免探索率瞬间归零。
    decay = max(0.9, min(1.0, float(decay)))
    # ↓ 动作数为 4；最小探索率固定 0.01，保留少量随机性。
    return QLearning(n_actions=len(ACTIONS), alpha=alpha, gamma=gamma, epsilon=epsilon,
                     epsilon_decay=decay, min_epsilon=0.01, seed=seed)


def bfs_distances(game_map: DispatchMap, target: tuple[int, int]) -> dict[tuple[int, int], int]:
    """在静态障碍地图上做 BFS，返回每个可通行格到目标的真实最短步数。"""
    # ↓ 距离表：目标自身距离为 0。
    dist: dict[tuple[int, int], int] = {target: 0}
    # ↓ 队列。
    queue = deque([target])
    # ↓ 标准 BFS：从目标反向扩散，得到的是“任意格到目标”的无向距离。
    while queue:
        # ↓ 出队。
        r, c = queue.popleft()
        # ↓ 四邻。
        for dr, dc in ACTIONS:
            # ↓ 邻居。
            nr, nc = r + dr, c + dc
            # ↓ 必须可通行且未访问。
            if game_map.walkable(nr, nc) and (nr, nc) not in dist:
                # ↓ 距离加一。
                dist[(nr, nc)] = dist[(r, c)] + 1
                # ↓ 入队。
                queue.append((nr, nc))
    # ↓ 返回距离表；不可达的格子不会出现在字典中。
    return dist


def initialize_heuristic(agent: QLearning, game_map: DispatchMap) -> int:
    """用“静态障碍下的 BFS 最短距离”初始化 Q 表，避免未访问状态随机游走。

    为什么需要：
    - 纯零初始化的表格 Q-Learning 在 12×12×3 目标的状态空间里，训练几百回合只能覆盖
      一部分状态；贪心执行一旦进入未访问状态，所有动作 Q 值都是 0，只能随机打破平局，
      表现为来回震荡、成功率很低；
    - 用可采纳的 BFS 距离做非零初始化，相当于给每个状态一个“沿最短通道朝目标走”的先验，
      未知状态也能得到合理动作；训练仍然会按贝尔曼方程覆盖这些先验值，不改变算法本质。

    返回值：写入的 Q 表状态数量，便于日志统计。
    """
    # ↓ 为每个目标预计算 BFS 距离表。
    guides = [bfs_distances(game_map, target) for target in game_map.targets]
    # ↓ 写入计数。
    written = 0
    # ↓ 遍历所有可通行格。
    for r, c in game_map.free_cells():
        # ↓ 遍历每一个“下一个目标”。
        for goal_index, _target in enumerate(game_map.targets):
            # ↓ 状态键必须与环境 observe() 的格式完全一致。
            key = f"{r},{c},{goal_index}"
            # ↓ 当前目标的距离表。
            guide = guides[goal_index]
            # ↓ 四个动作的初始价值。
            values: list[float] = []
            # ↓ 遍历动作。
            for dr, dc in ACTIONS:
                # ↓ 动作到达的格子。
                nr, nc = r + dr, c + dc
                # ↓ 越界或撞墙：给很大的负值，先验上绝不选它。
                if not game_map.walkable(nr, nc):
                    # ↓ 追加碰撞先验。
                    values.append(-500.0)
                    # ↓ 继续下一个动作。
                    continue
                # ↓ BFS 距离：不可达时用 1000 表示“几乎不可能”。
                distance = guide.get((nr, nc), 1000)
                # ↓ 价值 = -最短剩余步数；距离越小价值越高，贪心自然沿通道前进。
                values.append(-float(distance))
            # ↓ 写入 Q 表。
            agent.q[key] = values
            # ↓ 计数加一。
            written += 1
    # ↓ 返回写入数量。
    return written


def congestion_greedy_action(agent: QLearning, env: DispatchEnv) -> int:
    """执行时的风险感知贪心：Q 值 + 进入下一格的即时拥堵奖励。

    这样做的原因：
    - Q 表只按位置学习长期价值，运行时再叠加“下一格拥堵”的即时惩罚，
      等价于在决策时做一步前瞻；既不破坏表格 Q-Learning 的收敛，又能避开眼前拥堵；
    - 当两个动作的分数相同时，用静态 BFS 距离打破平局，避免在开阔区域来回震荡。
    """
    # ↓ 当前状态键。
    state = env.observe()
    # ↓ 当前 Q 值副本。
    values = agent.action_values(state)
    # ↓ 当前坐标。
    r, c = env.pos
    # ↓ 当前目标引导距离表。
    guide = env.guides[env.goal_index] if env.goal_index < len(env.guides) else {}
    # ↓ 最优动作与分数。
    best_action = 0
    best_score = -1e18
    # ↓ 最优动作对应的引导距离（用于平局打破）。
    best_guide = 1e18
    # ↓ 遍历动作。
    for action, (dr, dc) in enumerate(ACTIONS):
        # ↓ 下一格。
        nr, nc = r + dr, c + dc
        # ↓ 撞墙动作直接跳过；QLearning 的碰撞先验已经足够负。
        if not env.map.walkable(nr, nc):
            # ↓ 跳过。
            continue
        # ↓ 即时拥堵奖励：进入拥堵格会扣分。
        immediate = CONGESTION_UNIT * int(env.congestion.get((nr, nc), 0))
        # ↓ 重复访问惩罚：同一回合多次进入同一格说明可能在绕圈，逐步加大惩罚。
        visits = env.visit_counts.get((nr, nc), 0)
        # ↓ 每次重复访问扣 2.5 分；首次访问不扣。
        revisit_penalty = 2.5 * max(0, visits)
        # ↓ 立即回头的额外惩罚：除非是唯一出路，否则不要刚走过来就退回去。
        backtrack = 4.0 if len(env.path) >= 2 and (nr, nc) == env.path[-2] else 0.0
        # ↓ 分数 = 长期 Q 值 + 即时拥堵奖励 - 防抖惩罚。
        score = float(values[action]) + immediate - revisit_penalty - backtrack
        # ↓ 引导距离。
        distance = guide.get((nr, nc), 1000)
        # ↓ 分数更高则替换；分数相同则优先距离目标更近的动作。
        if score > best_score + 1e-12 or (abs(score - best_score) <= 1e-12 and distance < best_guide):
            # ↓ 更新最优。
            best_score = score
            best_action = action
            best_guide = distance
    # ↓ 返回动作。
    return best_action


def build_map(payload: dict) -> DispatchMap:
    """把接口或 JSON 中的地图描述转换成 DispatchMap。"""
    # ↓ 名称允许缺省，用 key 兜底。
    name = payload.get("name") or payload.get("key") or "map"
    # ↓ 构造地图对象；非法坐标会抛 ValueError，由接口层转成 400。
    return DispatchMap(
        key=str(payload.get("key", "map")),
        name=name,
        rows=int(payload.get("rows", 12)),
        cols=int(payload.get("cols", 12)),
        start=payload.get("start", [0, 0]),
        targets=payload.get("targets", []),
        obstacles=payload.get("obstacles", []),
        congestion=payload.get("congestion", {}),
    )


def build_graph(game_map: DispatchMap, congestion: dict) -> dict:
    """为 A* 构造带拥堵代价的邻接表。"""
    # ↓ 邻接表：格子 -> [(邻居, 通行代价), ...]。
    graph: dict[tuple[int, int], list[tuple[tuple[int, int], float]]] = {}
    # ↓ 逐行逐列扫描全部可通行格。
    for r in range(game_map.rows):
        # ↓ 逐列。
        for c in range(game_map.cols):
            # ↓ 障碍不作为图节点。
            if (r, c) in game_map.obstacles:
                # ↓ 跳过。
                continue
            # ↓ 当前格的四条边。
            edges: list[tuple[tuple[int, int], float]] = []
            # ↓ 四方向。
            for dr, dc in ACTIONS:
                # ↓ 邻居坐标。
                nr, nc = r + dr, c + dc
                # ↓ 越界或障碍则没有边。
                if not game_map.walkable(nr, nc):
                    # ↓ 跳过。
                    continue
                # ↓ 进入邻居的拥堵代价：1 + 2×严重度。
                weight = 1.0 + CONGESTION_COST_UNIT * int(congestion.get((nr, nc), 0))
                # ↓ 追加边。
                edges.append(((nr, nc), weight))
            # ↓ 写入邻接表。
            graph[(r, c)] = edges
    # ↓ 返回。
    return graph


def astar_route(game_map: DispatchMap, congestion: dict | None = None) -> dict:
    """按派送顺序逐段运行 A*，返回拼接后的路径、总代价与分段信息。"""
    # ↓ 拥堵字典容错。
    congestion = dict(congestion or {})
    # ↓ 邻接表只需构造一次，三段 A* 共用。
    graph = build_graph(game_map, congestion)
    # ↓ 完整路径初始为空。
    full: list[tuple[int, int]] = []
    # ↓ 分段详情。
    legs: list[dict] = []
    # ↓ 总代价。
    total_cost = 0.0
    # ↓ 总扩展节点数。
    total_visited = 0
    # ↓ 当前段起点。
    current = game_map.start
    # ↓ 按顺序遍历目标。
    for index, target in enumerate(game_map.targets):
        # ↓ 曼哈顿距离启发函数：默认参数把当前目标固定住，避免闭包延迟绑定。
        heuristic = lambda node, goal=target: float(abs(node[0] - goal[0]) + abs(node[1] - goal[1]))
        # ↓ 调用平台 A*。
        result = search.astar(graph, current, target, heuristic=heuristic)
        # ↓ 不可达：返回失败结构，前端可以给出明确提示。
        if not result.get("path"):
            # ↓ 失败结果。
            return {
                "success": False,
                "path": [],
                "cost": math.inf,
                "steps": 0,
                "visited": total_visited,
                "legs": legs,
                "error": f"no path for leg {index + 1}",
            }
        # ↓ 取出本段路径。
        leg_path: list[tuple[int, int]] = list(result["path"])
        # ↓ 如果不是第一段，去掉与上一段重复的连接点。
        if full:
            # ↓ 切片跳过首元素。
            leg_path = leg_path[1:]
        # ↓ 追加到完整路径。
        full.extend(leg_path)
        # ↓ 累计代价。
        total_cost += float(result["cost"])
        # ↓ 累计扩展数。
        total_visited += int(result.get("visited", 0))
        # ↓ 记录分段信息。
        legs.append({
            "leg": index + 1,
            "from": list(current),
            "to": list(target),
            "steps": len(result["path"]) - 1,
            "cost": round(float(result["cost"]), 3),
            "visited": int(result.get("visited", 0)),
            "path": [list(cell) for cell in result["path"]],
        })
        # ↓ 下一段从当前目标出发。
        current = target
    # ↓ 返回完整结果。
    return {
        "success": bool(full),
        "path": [list(cell) for cell in full],
        "cost": round(total_cost, 4),
        "steps": max(0, len(full) - 1),
        "visited": total_visited,
        "legs": legs,
    }


def score_path(game_map: DispatchMap, path, congestion: dict | None = None,
               start_goal_index: int = 0) -> dict:
    """用与训练完全相同的奖励函数给任意路径打分（Q 策略与 A* 共用）。"""
    # ↓ 拥堵字典容错。
    congestion = dict(congestion or {})
    # ↓ 路径转元组列表；空路径直接失败。
    cells = [tuple(cell) for cell in list(path or [])]
    # ↓ 空路径。
    if not cells:
        # ↓ 返回失败结果。
        return {"success": False, "completed": False, "reward": 0.0, "steps": 0,
                "visits": [], "blocked": 0, "congestion_hits": 0}
    # ↓ 当前坐标从路径第一个点开始。
    pos = cells[0]
    # ↓ 目标下标：整条路径从 0 开始，分段评分时由调用方传入该段对应的目标序号。
    goal_index = max(0, int(start_goal_index))
    # ↓ 记录本段起始目标下标，用于判断本段是否完成。
    begin_index = goal_index
    # ↓ 累计奖励。
    reward = 0.0
    # ↓ 实际移动步数（包含撞墙停留）。
    steps = 0
    # ↓ 撞墙次数。
    blocked = 0
    # ↓ 进入拥堵格次数。
    hits = 0
    # ↓ 已完成目标。
    visits: list[list[int]] = []
    # ↓ 遍历后续格子。
    for nxt in cells[1:]:
        # ↓ 每一步先计步数。
        steps += 1
        # ↓ 越界、障碍或原地不动都视为撞墙。
        if not game_map.walkable(nxt[0], nxt[1]) or nxt == pos:
            # ↓ 固定惩罚。
            reward += STEP_COST + COLLISION_COST
            # ↓ 计数。
            blocked += 1
            # ↓ 位置不变。
            continue
        # ↓ 正常移动：步进惩罚。
        reward += STEP_COST
        # ↓ 拥堵惩罚。
        severity = int(congestion.get(nxt, 0))
        # ↓ 严重度大于 0 时扣分。
        if severity:
            # ↓ 按严重度线性扣分。
            reward += CONGESTION_UNIT * severity
            # ↓ 计数。
            hits += 1
        # ↓ 更新位置。
        pos = nxt
        # ↓ 到达当前目标。
        if goal_index < len(game_map.targets) and pos == game_map.targets[goal_index]:
            # ↓ 最后一个目标：完成奖励并停止计分。
            if goal_index == len(game_map.targets) - 1:
                # ↓ 完成奖励。
                reward += FINISH_REWARD
                # ↓ 记录目标。
                visits.append(list(pos))
                # ↓ 目标全部完成。
                goal_index = len(game_map.targets)
                # ↓ 后续格子不再计分（正常路径应在目标处结束）。
                break
            # ↓ 中间目标：中间奖励并前进。
            reward += WAYPOINT_REWARD
            # ↓ 记录。
            visits.append(list(pos))
            # ↓ 目标下标前进。
            goal_index += 1
    # ↓ 成功条件：全部目标按顺序访问。
    success = goal_index >= len(game_map.targets)
    # ↓ 本段是否至少完成了调用方指定的那一个目标（用于分段表格）。
    completed = goal_index > begin_index
    # ↓ 返回。
    return {
        "success": success,
        "completed": completed,
        "reward": round(reward, 3),
        "steps": steps,
        "visits": visits,
        "blocked": blocked,
        "congestion_hits": hits,
    }


def rollout(agent: QLearning, env: DispatchEnv, reset: bool = True, max_steps: int | None = None) -> dict:
    """用当前 Q 策略贪心走一条完整路径（不更新 Q 值）。"""
    # ↓ 需要时先重置环境；评估同一张拥堵图时传 reset=False。
    if reset:
        # ↓ 重置。
        env.reset()
    # ↓ 轨迹以起点开始。
    path: list[list[int]] = [list(env.pos)]
    # ↓ 动作记录，便于调试。
    actions: list[str] = []
    # ↓ 默认步数上限。
    limit = env.max_steps if max_steps is None else max(1, int(max_steps))
    # ↓ 循环直到结束或超限。
    for _ in range(limit):
        # ↓ 风险感知贪心：Q 值提供长期偏好，即时拥堵惩罚提供一步前瞻。
        action = congestion_greedy_action(agent, env)
        # ↓ 与环境交互。
        _next_state, _reward, done, info = env.step(action)
        # ↓ 记录动作名。
        actions.append(ACTION_NAMES[action] if 0 <= action < len(ACTIONS) else "wait")
        # ↓ 记录位置。
        path.append(list(env.pos))
        # ↓ 结束则退出。
        if done:
            # ↓ 跳出。
            break
    # ↓ 返回结果；奖励与成功由 score_path 统一计算，避免两套口径。
    return {
        "path": path,
        "actions": actions,
        "steps": env.steps,
        "success": bool(env.success),
        "waypoints": len(env.visited_targets),
        "goal_index": env.goal_index,
    }


def moving_average(values, window: int = 20) -> list[float]:
    """计算滑动平均，用于把 0/1 成功率曲线平滑成百分比。"""
    # ↓ 结果。
    out: list[float] = []
    # ↓ 累加窗口和。
    total = 0.0
    # ↓ 逐点。
    for index, value in enumerate(values):
        # ↓ 加入当前值。
        total += float(value)
        # ↓ 超出窗口时减去最旧值。
        if index >= window:
            # ↓ 减去。
            total -= float(values[index - window])
        # ↓ 实际窗口长度。
        size = min(index + 1, window)
        # ↓ 百分比保留两位小数。
        out.append(round(100.0 * total / size, 2))
    # ↓ 返回。
    return out


def train_agent(agent: QLearning, env: DispatchEnv, episodes: int = 400, max_steps: int | None = None,
                success_window: int = 20, time_budget: float | None = None,
                density_start: float | None = None, density_end: float | None = None) -> dict:
    """在环境上训练 Q-Learning，返回奖励、成功率、步数、ε 与拥堵密度曲线。

    动态拥堵课程：如果传入 density_start / density_end，则每回合线性提高拥堵密度，
    先让智能体在较空的地图上学会走通，再逐步适应更密集的拥堵；每个回合内部仍可能
    按 switch_every 中途重采样，形成“同一回合内拥堵突然变化”的压力测试。
    """
    # ↓ 实际回合数：至少 1。
    episodes = max(1, int(episodes))
    # ↓ 每回合步数上限。
    limit = env.max_steps if max_steps is None else max(1, int(max_steps))
    # ↓ 开始时间：用于时间预算与最终统计。
    started = time.perf_counter()
    # ↓ 每回合总奖励。
    rewards: list[float] = []
    # ↓ 每回合是否成功（0/1）。
    successes: list[int] = []
    # ↓ 每回合步数。
    steps_curve: list[int] = []
    # ↓ 每回合结束后的探索率。
    eps_curve: list[float] = []
    # ↓ 每回合拥堵格数量。
    congestion_curve: list[int] = []
    # ↓ 每回合实际使用的拥堵密度（课程曲线）。
    density_curve: list[float] = []
    # ↓ 实际完成的回合数。
    completed = 0
    # ↓ 被真正访问过的状态集合：用于区分“先验填充的表大小”与“学习覆盖的状态数”。
    seen_states: set[str] = set()
    # ↓ 逐回合训练。
    for episode in range(episodes):
        # ↓ 课程式密度：从 density_start 线性提高到 density_end。
        if density_start is not None and density_end is not None:
            # ↓ 避免除以 0：单回合训练直接用终点密度。
            ratio = episode / float(max(1, episodes - 1))
            # ↓ 写入环境，reset 时会按该密度采样。
            env.density = float(density_start) + (float(density_end) - float(density_start)) * ratio
        # ↓ 记录本回合密度。
        density_curve.append(round(env.density, 4))
        # ↓ 重置环境；训练环境未固定拥堵，因此每回合按 rate 重新采样。
        state = env.reset()
        # ↓ 记录初始状态。
        seen_states.add(state)
        # ↓ 本回合累计奖励。
        total = 0.0
        # ↓ 本回合是否成功。
        success = False
        # ↓ 逐步交互。
        for _ in range(limit):
            # ↓ ε-贪婪选择动作。
            action = int(agent.choose(state))
            # ↓ 与环境交互。
            next_state, reward, done, info = env.step(action)
            # ↓ 贝尔曼更新。
            agent.update(state, action, reward, next_state, done)
            # ↓ 前进。
            state = next_state
            # ↓ 记录访问过的状态。
            seen_states.add(state)
            # ↓ 累计奖励。
            total += reward
            # ↓ 结束处理。
            if done:
                # ↓ 读取成功标记。
                success = bool(info.get("success"))
                # ↓ 跳出内层循环。
                break
        # ↓ 回合结束后衰减探索率。
        agent.decay()
        # ↓ 记录曲线。
        rewards.append(round(total, 3))
        successes.append(1 if success else 0)
        steps_curve.append(env.steps)
        eps_curve.append(round(agent.epsilon, 4))
        congestion_curve.append(len(env.congestion))
        # ↓ 完成回合数加一。
        completed += 1
        # ↓ 时间预算：每 20 回合检查一次，避免单个回合被中断导致 Q 值半更新。
        if time_budget is not None and completed % 20 == 0 and (time.perf_counter() - started) > time_budget:
            # ↓ 达到预算，提前停止。
            break
    # ↓ 训练耗时。
    elapsed = round(time.perf_counter() - started, 3)
    # ↓ 最近窗口的平均奖励。
    tail = rewards[-success_window:] if len(rewards) >= success_window else rewards
    # ↓ 最近窗口的成功率。
    tail_success = successes[-success_window:] if len(successes) >= success_window else successes
    # ↓ 返回结构化训练结果。
    return {
        "episodes": completed,
        "requested_episodes": episodes,
        "seconds": elapsed,
        "rewards": rewards,
        "success": successes,
        "success_curve": moving_average(successes, success_window),
        "steps": steps_curve,
        "epsilon": eps_curve,
        "congestion": congestion_curve,
        "density": density_curve,
        "window": success_window,
        "avg_reward_last": round(sum(tail) / max(1, len(tail)), 4),
        "success_rate_last": round(sum(tail_success) / max(1, len(tail_success)), 4),
        "q_states": len(seen_states),
        "q_table": len(agent.q),
    }


def evaluate_policy(agent: QLearning, game_map: DispatchMap, episodes: int = 30,
                    density: float = 0.05, max_steps: int = 170, max_severity: int = 3,
                    seed: int = 123, cost_unit: float = CONGESTION_COST_UNIT) -> dict:
    """在同一批随机拥堵图上评估 Q 策略与 A*，保证两者面对完全相同的环境。"""
    # ↓ 评估回合数至少 1。
    episodes = max(1, int(episodes))
    # ↓ 评估环境：rate=1.0 表示每回合都有拥堵；固定种子保证可复现。
    env = DispatchEnv(game_map, density=density, rate=1.0, max_severity=max_severity,
                      max_steps=max_steps, switch_every=0, seed=seed)
    # ↓ Q 策略统计。
    q_success = 0
    q_steps = 0.0
    q_reward = 0.0
    # ↓ A* 统计。
    a_success = 0
    a_steps = 0.0
    a_reward = 0.0
    # ↓ 平均拥堵格数量。
    congestion_total = 0
    # ↓ 第一张拥堵图与两条路径：前端可以直接预览“同一场景下的两种走法”。
    sample = None
    # ↓ 逐回合。
    for episode in range(episodes):
        # ↓ 采样本回合拥堵图并重置环境。
        env.reset()
        # ↓ 复制拥堵图，A* 与评分都使用同一份。
        congestion = dict(env.congestion)
        # ↓ 平均拥堵规模。
        congestion_total += len(congestion)
        # ↓ Q 策略贪心走一条路径（不再次 reset，保证同一张拥堵图）。
        q_roll = rollout(agent, env, reset=False)
        # ↓ 用统一奖励函数给 Q 路径打分。
        q_score = score_path(game_map, q_roll["path"], congestion)
        # ↓ 累计 Q 指标。
        q_success += 1 if q_score["success"] else 0
        q_steps += q_score["steps"]
        q_reward += q_score["reward"]
        # ↓ A* 规划。
        a_route = astar_route(game_map, congestion)
        # ↓ 给 A* 路径打同样的分。
        a_score = score_path(game_map, a_route["path"], congestion) if a_route["success"] else \
            {"success": False, "reward": 0.0, "steps": 0}
        # ↓ 累计 A* 指标。
        a_success += 1 if a_score["success"] else 0
        a_steps += a_score["steps"]
        a_reward += a_score["reward"]
        # ↓ 保存第一回合作为展示样本。
        if sample is None:
            # ↓ 样本结构。
            sample = {
                "congestion": congestion_to_list(congestion),
                "q_path": q_roll["path"],
                "q_reward": q_score["reward"],
                "q_steps": q_score["steps"],
                "q_success": q_score["success"],
                "astar_path": a_route["path"],
                "astar_reward": a_score["reward"],
                "astar_steps": a_score["steps"],
                "astar_success": a_score["success"],
                "astar_cost": a_route["cost"],
            }
    # ↓ 返回汇总。
    return {
        "episodes": episodes,
        "density": round(float(density), 4),
        "avg_congestion": round(congestion_total / episodes, 2),
        "q": {
            "success_rate": round(q_success / episodes, 4),
            "avg_steps": round(q_steps / episodes, 3),
            "avg_reward": round(q_reward / episodes, 4),
        },
        "astar": {
            "success_rate": round(a_success / episodes, 4),
            "avg_steps": round(a_steps / episodes, 3),
            "avg_reward": round(a_reward / episodes, 4),
        },
        "gap": {
            "success_rate": round((q_success - a_success) / episodes, 4),
            "steps": round((q_steps - a_steps) / episodes, 3),
            "reward": round((q_reward - a_reward) / episodes, 4),
        },
        "sample": sample,
    }


def dispatch_legs(agent: QLearning, game_map: DispatchMap, congestion: dict | None = None,
                  max_steps: int = 170) -> dict:
    """多目标派件：分别给出 Q 策略与 A* 的分段结果，并比较总奖励与总长度。"""
    # ↓ 拥堵字典容错。
    congestion = dict(congestion or {})
    # ↓ 用固定拥堵构造环境，保证 rollout 使用调用方指定的场景。
    env = DispatchEnv(game_map, density=0.0, rate=0.0, max_steps=max_steps,
                      switch_every=0, congestion=congestion)
    # ↓ Q 策略完整路径。
    q_roll = rollout(agent, env, reset=True)
    # ↓ 统一评分。
    q_score = score_path(game_map, q_roll["path"], congestion)
    # ↓ A* 完整路线。
    a_route = astar_route(game_map, congestion)
    # ↓ A* 评分。
    a_score = score_path(game_map, a_route["path"], congestion) if a_route["success"] else \
        {"success": False, "reward": 0.0, "steps": 0, "visits": []}
    # ↓ 将 Q 路径按“到达目标”切段，方便逐段对比。
    leg_rows: list[dict] = []
    # ↓ 当前段起点下标。
    start_index = 0
    # ↓ 当前目标下标。
    goal_index = 0
    # ↓ 遍历 Q 路径中的每个坐标。
    for index, cell in enumerate(q_roll["path"]):
        # ↓ 到达当前目标：生成一段。
        if goal_index < len(game_map.targets) and tuple(cell) == game_map.targets[goal_index]:
            # ↓ 分段路径。
            segment = q_roll["path"][start_index:index + 1]
            # ↓ 用统一奖励函数给本段打分；start_goal_index 保证奖励与整条路线一致。
            seg_score = score_path(game_map, segment, congestion, start_goal_index=goal_index)
            # ↓ 对应的 A* 段。
            a_leg = a_route["legs"][goal_index] if goal_index < len(a_route["legs"]) else {}
            # ↓ A* 段奖励同样从该段目标序号开始计分。
            a_leg_score = score_path(game_map, a_leg.get("path", []), congestion,
                                     start_goal_index=goal_index) if a_leg else {"reward": 0.0}
            # ↓ 记录对比行。
            leg_rows.append({
                "leg": goal_index + 1,
                "to": list(game_map.targets[goal_index]),
                "q_steps": seg_score["steps"],
                "q_reward": seg_score["reward"],
                "q_success": seg_score["completed"],
                "astar_steps": a_leg.get("steps", 0),
                "astar_reward": a_leg_score["reward"],
                "astar_cost": a_leg.get("cost", 0.0),
            })
            # ↓ 下一段从当前目标点开始（包含该点，保证边界移动只计一次）。
            start_index = index
            # ↓ 目标前进。
            goal_index += 1
    # ↓ 返回整体与分段结果。
    return {
        "order": [list(t) for t in game_map.targets],
        "q": {
            "path": q_roll["path"],
            "success": q_score["success"],
            "steps": q_score["steps"],
            "reward": q_score["reward"],
            "waypoints": len(q_score["visits"]),
        },
        "astar": {
            "path": a_route["path"],
            "success": a_route["success"],
            "steps": a_route["steps"],
            "reward": a_score["reward"],
            "cost": a_route["cost"],
            "legs": a_route["legs"],
        },
        "legs": leg_rows,
        "totals": {
            "q_steps": q_score["steps"],
            "q_reward": q_score["reward"],
            "astar_steps": a_route["steps"],
            "astar_reward": a_score["reward"],
            "length_gap": q_score["steps"] - a_route["steps"],
            "reward_gap": round(q_score["reward"] - a_score["reward"], 3),
        },
        "congestion": congestion_to_list(congestion),
    }


def route_exists(game_map: DispatchMap, congestion: dict | None = None) -> bool:
    """检查从起点按顺序到全部目标是否存在一条只绕障碍的路径。"""
    # ↓ 拥堵不影响通行，所以这里只需要看障碍；保留参数是为了语义清晰。
    _ = congestion
    # ↓ 当前位置。
    current = game_map.start
    # ↓ 逐个目标做 BFS。
    for target in game_map.targets:
        # ↓ 队列。
        queue = deque([current])
        # ↓ 访问集合。
        seen = {current}
        # ↓ 是否到达。
        reached = False
        # ↓ 标准 BFS。
        while queue:
            # ↓ 出队。
            r, c = queue.popleft()
            # ↓ 到达目标。
            if (r, c) == target:
                # ↓ 标记。
                reached = True
                # ↓ 跳出。
                break
            # ↓ 扩展四邻。
            for dr, dc in ACTIONS:
                # ↓ 邻居。
                nr, nc = r + dr, c + dc
                # ↓ 必须可通行且未访问。
                if game_map.walkable(nr, nc) and (nr, nc) not in seen:
                    # ↓ 标记并入队。
                    seen.add((nr, nc))
                    queue.append((nr, nc))
        # ↓ 某一段不可达则整体失败。
        if not reached:
            # ↓ 返回。
            return False
        # ↓ 下一段从目标出发。
        current = target
    # ↓ 全部可达。
    return True
