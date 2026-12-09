# -*- coding: utf-8 -*-
"""
rl.py —— 强化学习：Q-Learning、UCB 多臂老虎机与网格世界环境。

覆盖课程要求：
- 强化学习：智能体通过与环境交互、获得奖励来学习策略；
- Q-Learning：用表格记录 Q(s,a)，按贝尔曼方程迭代更新；
- ε-贪婪：以一定概率探索新动作，避免陷入局部最优；
- UCB：用“置信上界”平衡探索与利用（直播互动策略、推荐位选择）。

这些算法用于“快递派件路径优化”“智能家居节能”“砍价博弈”“养老提醒策略”等题目。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ Q 表持久化为 JSON，打包进模型目录。
import math  # ↑ UCB 公式中的对数与平方根。
import random  # ↑ 随机探索。
from collections import defaultdict  # ↑ 稀疏 Q 表：只保存访问过的状态。


class QLearning:
    """表格型 Q-Learning。

    Q(s,a) ← Q(s,a) + α [r + γ max_a' Q(s',a') - Q(s,a)]
    - α：学习率，越大更新越快但越不稳定；
    - γ：折扣因子，越接近 1 越重视长期收益；
    - ε：探索率，随训练衰减。
    """

    def __init__(self, n_actions: int, alpha: float = 0.2, gamma: float = 0.95,
                 epsilon: float = 0.2, epsilon_decay: float = 0.995, min_epsilon: float = 0.02, seed: int = 42):
        # ↓ 动作数量。
        self.n_actions = n_actions
        # ↓ 学习率。
        self.alpha = alpha
        # ↓ 折扣因子。
        self.gamma = gamma
        # ↓ 当前探索率。
        self.epsilon = epsilon
        # ↓ 每回合衰减系数。
        self.epsilon_decay = epsilon_decay
        # ↓ 最小探索率。
        self.min_epsilon = min_epsilon
        # ↓ 随机数。
        self.rng = random.Random(seed)
        # ↓ Q 表：state -> np 风格列表（这里用 Python list 便于 JSON 序列化）。
        self.q: dict[str, list[float]] = defaultdict(lambda: [0.0] * n_actions)

    @staticmethod
    def _key(state) -> str:
        """把状态转成稳定字符串键（JSON 只能存字符串键）。"""
        # ↓ 元组/列表统一 JSON 序列化。
        return json.dumps(state, ensure_ascii=False, sort_keys=True) if not isinstance(state, str) else state

    def action_values(self, state) -> list[float]:
        """读取某状态的所有动作价值。"""
        # ↓ 返回副本，避免外部误改。
        return list(self.q[self._key(state)])

    def choose(self, state, explore: bool = True) -> int:
        """ε-贪婪选择动作。"""
        # ↓ 探索：随机动作。
        if explore and self.rng.random() < self.epsilon:
            # ↓ 随机下标。
            return self.rng.randrange(self.n_actions)
        # ↓ 利用：取 Q 值最大的动作；相同值随机打破平局。
        values = self.q[self._key(state)]
        # ↓ 最大值。
        best = max(values)
        # ↓ 所有最优动作。
        best_actions = [i for i, v in enumerate(values) if abs(v - best) < 1e-12]
        # ↓ 随机选一个。
        return self.rng.choice(best_actions)

    def update(self, state, action: int, reward: float, next_state, done: bool) -> float:
        """执行一次 Q-Learning 更新，返回 TD 误差（可用于诊断）。"""
        # ↓ 当前键。
        key = self._key(state)
        # ↓ 下一个键。
        next_key = self._key(next_state)
        # ↓ 当前 Q 值。
        current = self.q[key][action]
        # ↓ 目标：终止状态没有未来收益。
        target = reward + (0.0 if done else self.gamma * max(self.q[next_key]))
        # ↓ TD 误差。
        td = target - current
        # ↓ 更新。
        self.q[key][action] = current + self.alpha * td
        # ↓ 返回。
        return td

    def decay(self) -> None:
        """回合结束后衰减探索率。"""
        # ↓ 指数衰减。
        self.epsilon = max(self.min_epsilon, self.epsilon * self.epsilon_decay)

    def train(self, env, episodes: int = 400, max_steps: int = 200) -> dict:
        """在环境上训练并返回统计（每回合回报、成功次数、路径长度）。"""
        # ↓ 回报历史。
        rewards = []
        # ↓ 成功历史。
        successes = []
        # ↓ 回合。
        for _ in range(episodes):
            # ↓ 重置环境。
            state = env.reset()
            # ↓ 累计回报。
            total = 0.0
            # ↓ 是否成功。
            success = False
            # ↓ 步数。
            for _step in range(max_steps):
                # ↓ 选动作。
                action = self.choose(state)
                # ↓ 与环境交互。
                next_state, reward, done, info = env.step(action)
                # ↓ 更新 Q。
                self.update(state, action, reward, next_state, done)
                # ↓ 状态转移。
                state = next_state
                # ↓ 累计。
                total += reward
                # ↓ 终止判断。
                if done:
                    # ↓ 成功标记。
                    success = bool(info.get("success", False))
                    break
            # ↓ 记录。
            rewards.append(total)
            successes.append(1 if success else 0)
            # ↓ 衰减探索率。
            self.decay()
        # ↓ 返回统计。
        return {
            "episodes": episodes,
            "avg_reward_last_50": round(sum(rewards[-50:]) / max(1, len(rewards[-50:])), 4),
            "success_rate_last_50": round(sum(successes[-50:]) / max(1, len(successes[-50:])), 4),
            "rewards": [round(r, 4) for r in rewards],
            "epsilons": round(self.epsilon, 4),
        }

    def save(self, path: str) -> None:
        """保存 Q 表到 JSON。"""
        # ↓ 只保存非空状态。
        payload = {"n_actions": self.n_actions,
                   "q": {k: v for k, v in self.q.items() if any(abs(x) > 1e-12 for x in v)}}
        # ↓ 写文件。
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        # ↓ 关闭文件。
        return None

    def load(self, path: str) -> "QLearning":
        """从 JSON 恢复 Q 表。"""
        # ↓ 读取。
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        # ↓ 恢复动作数。
        self.n_actions = int(payload.get("n_actions", self.n_actions))
        # ↓ 清空。
        self.q = defaultdict(lambda: [0.0] * self.n_actions)
        # ↓ 填表。
        for key, values in payload.get("q", {}).items():
            self.q[key] = [float(v) for v in values]
        # ↓ 返回。
        return self

    def greedy_path(self, env, max_steps: int = 200) -> list:
        """用当前策略在环境中走一条贪心路径（用于可视化最优路线）。"""
        # ↓ 重置。
        state = env.reset()
        # ↓ 路径。
        path = [state]
        # ↓ 逐步骤。
        for _ in range(max_steps):
            # ↓ 只利用不探索。
            action = self.choose(state, explore=False)
            # ↓ 交互。
            state, _reward, done, _info = env.step(action)
            # ↓ 记录。
            path.append(state)
            # ↓ 终止。
            if done:
                break
        # ↓ 返回。
        return path


class BanditUCB:
    """UCB1 多臂老虎机：无需知道奖励分布，动态选择收益最高的“手臂”。

    公式：UCB_i = 平均收益_i + sqrt(2 ln N / n_i)
    用于直播互动策略、推荐位、A/B 测试等“边学边用”的场景。
    """

    def __init__(self, n_arms: int):
        # ↓ 手臂数量。
        self.n_arms = n_arms
        # ↓ 每个手臂被选择的次数。
        self.counts = [0] * n_arms
        # ↓ 每个手臂的累计收益。
        self.values = [0.0] * n_arms
        # ↓ 总尝试次数。
        self.total = 0

    def select(self) -> int:
        """选择 UCB 最大的手臂；未尝试过的优先。"""
        # ↓ 先尝试所有手臂各一次。
        for i in range(self.n_arms):
            # ↓ 未尝试。
            if self.counts[i] == 0:
                return i
        # ↓ 计算 UCB。
        best_arm = 0
        # ↓ 最大 UCB。
        best_score = -float("inf")
        # ↓ 遍历。
        for i in range(self.n_arms):
            # ↓ 平均收益。
            mean = self.values[i] / self.counts[i]
            # ↓ 探索项。
            bonus = math.sqrt(2 * math.log(self.total + 1) / self.counts[i])
            # ↓ 总分。
            score = mean + bonus
            # ↓ 更新最优。
            if score > best_score:
                best_score, best_arm = score, i
        # ↓ 返回。
        return best_arm

    def update(self, arm: int, reward: float) -> None:
        """记录一次选择结果。"""
        # ↓ 计数。
        self.counts[arm] += 1
        # ↓ 累计。
        self.values[arm] += reward
        # ↓ 总数。
        self.total += 1

    def stats(self) -> list[dict]:
        """返回每个手臂的统计，前端可画柱状图。"""
        # ↓ 组装。
        return [{"arm": i, "count": self.counts[i],
                 "average": round(self.values[i] / self.counts[i], 4) if self.counts[i] else 0.0} for i in
                range(self.n_arms)]


class GridWorld:
    """网格世界环境：起点、终点、障碍与动态拥堵。

    动作：0 上、1 下、2 左、3 右、4 等待。
    - 进入障碍：停留在原地并扣分；
    - 到达终点：+10 并结束；
    - 每走一步：-0.05（鼓励最短路径）；
    - 拥堵格：额外扣分（模拟突发拥堵）。
    """

    # ↓ 动作名称与位移。
    MOVES = {
        0: ("up", (-1, 0)),
        1: ("down", (1, 0)),
        2: ("left", (0, -1)),
        3: ("right", (0, 1)),
        4: ("wait", (0, 0)),
    }

    def __init__(self, rows: int, cols: int, start: tuple[int, int], goal: tuple[int, int],
                 obstacles: set[tuple[int, int]] | None = None, congestion: dict[tuple[int, int], float] | None = None):
        # ↓ 行数。
        self.rows = rows
        # ↓ 列数。
        self.cols = cols
        # ↓ 起点。
        self.start = tuple(start)
        # ↓ 终点。
        self.goal = tuple(goal)
        # ↓ 障碍集合。
        self.obstacles = set(obstacles or set())
        # ↓ 拥堵表：格子 -> 额外代价。
        self.congestion = dict(congestion or {})
        # ↓ 当前状态。
        self.state = self.start
        # ↓ 步数。
        self.steps = 0
        # ↓ 轨迹，用于前端回放。
        self.trajectory: list[tuple[int, int]] = [self.start]

    def reset(self) -> tuple[int, int]:
        """重置到起点。"""
        # ↓ 状态。
        self.state = self.start
        # ↓ 步数。
        self.steps = 0
        # ↓ 轨迹。
        self.trajectory = [self.start]
        # ↓ 返回。
        return self.state

    def set_congestion(self, cell: tuple[int, int], cost: float) -> None:
        """动态设置拥堵（模拟“突然出现的拥堵”）。"""
        # ↓ 写入。
        self.congestion[tuple(cell)] = float(cost)

    def step(self, action: int):
        """执行动作，返回 (next_state, reward, done, info)。"""
        # ↓ 动作名与位移。
        name, (dr, dc) = self.MOVES.get(action, ("wait", (0, 0)))
        # ↓ 当前坐标。
        r, c = self.state
        # ↓ 目标坐标。
        nr, nc = r + dr, c + dc
        # ↓ 默认奖励：每步小惩罚。
        reward = -0.05
        # ↓ 越界或撞障碍：停留并额外惩罚。
        if not (0 <= nr < self.rows and 0 <= nc < self.cols) or (nr, nc) in self.obstacles:
            # ↓ 停留。
            nr, nc = r, c
            # ↓ 惩罚。
            reward -= 0.5
        # ↓ 拥堵惩罚。
        if (nr, nc) in self.congestion:
            # ↓ 减去拥堵代价。
            reward -= float(self.congestion[(nr, nc)])
        # ↓ 更新状态。
        self.state = (nr, nc)
        # ↓ 步数。
        self.steps += 1
        # ↓ 记录轨迹。
        self.trajectory.append(self.state)
        # ↓ 是否到达终点。
        done = self.state == self.goal
        # ↓ 成功奖励。
        if done:
            reward += 10.0
        # ↓ 步数上限保护。
        if self.steps >= 300:
            done = True
        # ↓ 返回。
        return self.state, reward, done, {"success": self.state == self.goal, "action": name, "steps": self.steps}

    def render(self) -> list[list[str]]:
        """把环境渲染为字符网格，前端可画热力图。"""
        # ↓ 初始化。
        grid = [["." for _ in range(self.cols)] for _ in range(self.rows)]
        # ↓ 障碍。
        for (r, c) in self.obstacles:
            # ↓ 边界保护。
            if 0 <= r < self.rows and 0 <= c < self.cols:
                grid[r][c] = "#"
        # ↓ 拥堵。
        for (r, c), cost in self.congestion.items():
            # ↓ 边界保护。
            if 0 <= r < self.rows and 0 <= c < self.cols:
                grid[r][c] = "!"
        # ↓ 起点。
        grid[self.start[0]][self.start[1]] = "S"
        # ↓ 终点。
        grid[self.goal[0]][self.goal[1]] = "G"
        # ↓ 当前。
        grid[self.state[0]][self.state[1]] = "A"
        # ↓ 返回。
        return grid
