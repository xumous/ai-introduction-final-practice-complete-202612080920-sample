# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本内含中文说明与中文字符串。
"""
train_bargain.py —— 训练二手议价 Q-Learning 智能体，并生成博弈论示例与评估指标。

运行方式（在项目根目录执行，保证 import app.core.bargain 可用）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_bargain.py

训练内容：
1. 用 8 个二手商品、8 种买卖人格、5 种对手策略构造模拟谈判环境；
2. 智能体状态 = 轮次分桶 × 价格差距分桶 × 人格下标（与线上后端完全一致）；
3. 动作 = 接受 / 小幅还价 / 大幅还价 / 走开；
4. 奖励 = 己方分到的剩余 + 公平度奖励 − 时间成本（谈崩给负奖励）；
5. 用 ε-贪婪探索训练表格 Q-Learning，保存 Q 表与评估指标；
6. 额外计算每个商品的 Rubinstein 均衡价格与纳什公平价，写入指标文件，
   供“策略实验室”页面直接展示。

产出：
- models/qtable.json           Q 表 + 动作定义 + 训练元数据
- models/bargain_metrics.json  训练/评估指标、基准策略对比、Rubinstein/Nash 示例
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 读写数据与指标。
import os  # ↑ 路径拼接。
import random  # ↑ 训练采样与探索。
import sys  # ↑ 修改模块搜索路径。
import time  # ↑ 记录训练耗时。

# ↓ 计算项目根目录：本文件位于 <项目根>/ml/，向上一级即根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录加入 sys.path，这样 `import app.core.bargain` 才能找到包。
if ROOT not in sys.path:
    # ↓ 插到最前面，优先级最高。
    sys.path.insert(0, ROOT)

# ↓ 导入议价核心算法：训练与线上共用同一套状态编码与价格函数。
from app.core import bargain as bp  # noqa: E402  （导入顺序在修改 sys.path 之后是必要的）


# ------------------------------ 数据加载 ------------------------------

def load_json(name: str):
    """从 data_seed 读取 JSON 文件。"""
    # ↓ 拼接绝对路径。
    path = os.path.join(ROOT, "data_seed", name)
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 返回解析结果。
        return json.load(fh)


# ↓ 商品列表。
ITEMS = load_json("items.json")["items"]
# ↓ 人格列表。
PERSONAS = load_json("personas.json")["personas"]
# ↓ 卖家人格：训练时按侧筛选。
SELLERS = [p for p in PERSONAS if p.get("side") == "seller"]
# ↓ 买家人格。
BUYERS = [p for p in PERSONAS if p.get("side") == "buyer"]
# ↓ 人格键到完整人格的映射。
PERSONA_MAP = {p["key"]: p for p in PERSONAS}
# ↓ 人格键到全局下标的映射（状态编码使用全局下标，区分买卖双方）。
PERSONA_INDEX = {p["key"]: i for i, p in enumerate(PERSONAS)}


# ------------------------------ 对手策略 ------------------------------

def _gain(side: str, price: float, own_res: float, width: float) -> float:
    """计算某个报价给某一方的归一化收益（0 表示刚好保留价）。"""
    # ↓ 卖家价格越高越有利。
    if side == "seller":
        return (float(price) - float(own_res)) / max(1.0, width)
    # ↓ 买家价格越低越有利。
    return (float(own_res) - float(price)) / max(1.0, width)


def _step_toward(side: str, current: float, target: float, reservation: float,
                 fraction: float) -> float:
    """把报价向目标价移动一定比例，同时不越过自己的保留价。"""
    # ↓ 移动距离。
    delta = (float(target) - float(current)) * float(fraction)
    # ↓ 新价格。
    price = float(current) + delta
    # ↓ 卖家不能低于底价。
    if side == "seller":
        price = max(float(reservation), price)
    else:
        # ↓ 买家不能高于上限。
        price = min(float(reservation), price)
    # ↓ 保留两位小数。
    return round(price, 2)


def opponent_decision(strategy: str, side: str, round_no: int, opponent_offer: float,
                      own_res: float, opp_res: float, width: float, persona: dict,
                      own_current: float, rng: random.Random) -> dict:
    """基准对手的策略：返回 accept / offer / walk 与对应价格。

    五种基准覆盖了常见谈判风格：
    - random：随机让步，检验智能体在噪声环境下的稳健性；
    - hardball：极少让步，尽量拖到最后；
    - soft：急于成交，容易接受；
    - fair：以纳什中点为目标；
    - rubinstein：以 Rubinstein 均衡价为目标。
    """
    # ↓ 当前报价给对手的收益。
    gain = _gain(side, opponent_offer, own_res, width)
    # ↓ 对手是否已经可以接受。
    acceptable = gain >= 0.0
    # ↓ 随机策略：按收益大小设置接受概率。
    if strategy == "random":
        # ↓ 收益越高越可能接受。
        if acceptable and rng.random() < 0.40 + 0.35 * min(1.0, gain):
            # ↓ 接受。
            return {"action": "accept", "price": float(opponent_offer)}
        # ↓ 最后一轮仍差距很大则走开。
        if round_no >= bp.MAX_ROUNDS and gain < -0.05:
            return {"action": "walk", "price": None}
        # ↓ 随机让步幅度。
        fraction = rng.uniform(0.10, 0.38)
        # ↓ 向保留价方向移动。
        price = _step_toward(side, own_current, own_res, own_res, fraction)
        # ↓ 返回还价。
        return {"action": "offer", "price": price}
    # ↓ 强硬策略：只做极小让步，接近保留价才接受。
    if strategy == "hardball":
        # ↓ 收益很高或接近最后两轮才接受。
        if gain >= 0.55 or (gain >= 0.30 and round_no >= 9):
            return {"action": "accept", "price": float(opponent_offer)}
        # ↓ 最后一轮仍不接受则走开（强硬派宁可留着也不贱卖）。
        if round_no >= bp.MAX_ROUNDS:
            return {"action": "walk", "price": None}
        # ↓ 每次只让 5%。
        price = _step_toward(side, own_current, own_res, own_res, 0.05)
        # ↓ 返回。
        return {"action": "offer", "price": price}
    # ↓ 石头墙策略：几乎不让步，只有对手直接给到保留价才接受。
    if strategy == "stonewall":
        # ↓ 收益接近 1 才接受。
        if gain >= 0.98:
            return {"action": "accept", "price": float(opponent_offer)}
        # ↓ 最后一轮直接走开。
        if round_no >= bp.MAX_ROUNDS:
            return {"action": "walk", "price": None}
        # ↓ 每轮只让 1%。
        price = _step_toward(side, own_current, own_res, own_res, 0.01)
        # ↓ 返回。
        return {"action": "offer", "price": price}
    # ↓ 软弱策略：容易满意，让步幅度大。
    if strategy == "soft":
        # ↓ 收益达到 20% 就接受。
        if gain >= 0.20:
            return {"action": "accept", "price": float(opponent_offer)}
        # ↓ 最后一轮仍严重亏损才走开。
        if round_no >= bp.MAX_ROUNDS and gain < -0.15:
            return {"action": "walk", "price": None}
        # ↓ 每次让 30%。
        price = _step_toward(side, own_current, own_res, own_res, 0.30)
        # ↓ 返回。
        return {"action": "offer", "price": price}
    # ↓ 公平策略：以纳什中点为目标。
    if strategy == "fair":
        # ↓ 中点价格。
        midpoint = (float(own_res) + float(opp_res)) / 2.0
        # ↓ 只要报价不差于中点就接受。
        if gain >= 0.5:
            return {"action": "accept", "price": float(opponent_offer)}
        # ↓ 最后一轮仍达不到中点则走开。
        if round_no >= bp.MAX_ROUNDS:
            return {"action": "walk", "price": None}
        # ↓ 向中点移动 55%。
        price = _step_toward(side, own_current, midpoint, own_res, 0.55)
        # ↓ 返回。
        return {"action": "offer", "price": price}
    # ↓ Rubinstein 策略：以子博弈精炼均衡价为目标。
    delta_buyer = float(PERSONA_MAP["collector"]["discount"])
    delta_seller = float(PERSONA_MAP["frugal_senior"]["discount"])
    # ↓ 计算均衡价（卖家先出价）。
    rub = bp.rubinstein_price(float(own_res) if side == "seller" else float(opp_res),
                              float(opp_res) if side == "seller" else float(own_res),
                              delta_buyer, delta_seller, "seller")
    # ↓ 极端情况下无解则退回中点。
    target = float(rub["price"]) if rub else (float(own_res) + float(opp_res)) / 2.0
    # ↓ 报价不差于目标价就接受。
    if gain >= _gain(side, target, own_res, width):
        return {"action": "accept", "price": float(opponent_offer)}
    # ↓ 最后一轮仍达不到目标则走开。
    if round_no >= bp.MAX_ROUNDS:
        return {"action": "walk", "price": None}
    # ↓ 向目标价移动 50%。
    price = _step_toward(side, own_current, target, own_res, 0.50)
    # ↓ 返回。
    return {"action": "offer", "price": price}


# ------------------------------ 单场模拟 ------------------------------

def play_episode(item: dict, ai_side: str, ai_persona: dict, opp_persona: dict,
                 strategy: str, agent: bp.QAgent, rng: random.Random,
                 epsilon: float = 0.0, alpha: float = 0.22, gamma: float = 0.90,
                 training: bool = False, policy: str = "q") -> dict:
    """模拟一场 AI 与基准策略的谈判，返回结果并（可选）更新 Q 表。

    参数 policy：
    - "q"：使用 Q 表 + ε-贪婪；
    - "fixed"：使用固定启发式（作为对照基线）。
    """
    # ↓ 商品价格。
    prices = bp.item_prices(item)
    # ↓ 卖家保留价。
    seller_res = prices["floor"]
    # ↓ 买家保留价。
    buyer_res = prices["ceiling"]
    # ↓ 区间宽度。
    width = max(1.0, buyer_res - seller_res)
    # ↓ AI 人格下标（全局，区分买卖侧）。
    ai_index = PERSONA_INDEX.get(ai_persona.get("key", ""), 0)
    # ↓ 卖家开场比例。
    seller_open_ratio = float((ai_persona if ai_side == "seller" else opp_persona).get("opening_ratio") or 1.0)
    # ↓ 买家开场比例。
    buyer_open_ratio = float((ai_persona if ai_side == "buyer" else opp_persona).get("opening_ratio") or 0.55)
    # ↓ 卖家开场价。
    seller_offer = round(min(prices["ask"] * seller_open_ratio, prices["ask"] * 1.1), 2)
    # ↓ 买家开场心理价。
    buyer_offer = round(prices["ask"] * buyer_open_ratio, 2)
    # ↓ 防止买家初始报价高于卖家报价。
    if buyer_offer >= seller_offer:
        buyer_offer = round(max(seller_res, seller_offer - 1.0), 2)
    # ↓ 待更新的上一条 AI 转移 (state, action)。
    pending = None
    # ↓ 终止原因。
    terminal = "timeout"
    # ↓ 成交价。
    deal_price = None
    # ↓ 结束轮次。
    end_round = bp.MAX_ROUNDS
    # ↓ 逐轮推进，第 1 轮由卖家固定开场，所以从第 2 轮开始回应。
    for round_no in range(2, bp.MAX_ROUNDS + 1):
        # ↓ 偶数轮买家行动，奇数轮卖家行动。
        actor = "buyer" if round_no % 2 == 0 else "seller"
        # ↓ 对手刚刚的报价。
        opponent_offer = seller_offer if actor == "buyer" else buyer_offer
        # ↓ 己方保留价。
        own_res = buyer_res if actor == "buyer" else seller_res
        # ↓ 对手保留价。
        opp_res = seller_res if actor == "buyer" else buyer_res
        # ↓ 己方当前报价。
        own_current = buyer_offer if actor == "buyer" else seller_offer
        # ↓ 是否轮到 AI。
        if actor == ai_side:
            # ↓ 己方收益。
            gain = _gain(ai_side, opponent_offer, own_res, width)
            # ↓ 状态键：轮次、归一化差距、人格。
            state = bp.encode_state(round_no, abs(float(opponent_offer) - own_res) / width, ai_index)
            # ↓ 训练模式下，先把上一条转移用当前状态作为下一状态更新（非终止）。
            if training and pending is not None:
                agent.update(pending[0], pending[1], -0.005, state, False, alpha, gamma)
            # ↓ 合法动作：accept 只在报价可接受时合法。
            valid = [gain >= 0.0, True, True, True]
            # ↓ 固定策略只用启发式。
            if policy == "fixed":
                action_index = bp.heuristic_action(ai_side, round_no, opponent_offer, own_res, width, ai_persona)
                # ↓ 不可接受时不能接受。
                if action_index == bp.ACTION_INDEX["accept"] and gain < 0.0:
                    action_index = bp.ACTION_INDEX["counter_small"]
            else:
                # ↓ ε-贪婪：训练时以 epsilon 概率随机探索合法动作。
                if training and rng.random() < epsilon:
                    # ↓ 合法动作列表。
                    choices = [i for i, ok in enumerate(valid) if ok]
                    # ↓ 随机选一个。
                    action_index = rng.choice(choices)
                else:
                    # ↓ 利用：查 Q 表。
                    action_index = agent.best_action(state, valid)
                    # ↓ 未训练到的状态用启发式兜底。
                    if not agent.has_signal(state):
                        action_index = bp.heuristic_action(ai_side, round_no, opponent_offer, own_res, width,
                                                           ai_persona)
                        # ↓ 不可接受时强制还价。
                        if action_index == bp.ACTION_INDEX["accept"] and gain < 0.0:
                            action_index = bp.ACTION_INDEX["counter_small"]
            # ↓ 动作名。
            action = bp.INDEX_ACTION[action_index]
            # ↓ 记录待更新转移。
            pending = (state, action_index)
            # ↓ 接受分支。
            if action == "accept":
                # ↓ 报价可接受才成交。
                if gain >= 0.0:
                    deal_price = round(float(opponent_offer), 2)
                    terminal = "deal"
                    end_round = round_no
                    break
                # ↓ 不可接受却接受：视为错误决策，直接终止并给惩罚。
                terminal = "invalid_accept"
                end_round = round_no
                break
            # ↓ 走开分支。
            if action == "walk":
                terminal = "walk"
                end_round = round_no
                break
            # ↓ 还价：计算新报价。
            new_price = bp.counter_price(ai_side, own_current, own_res, action, width)
            # ↓ 更新己方报价，防止交叉。
            if ai_side == "buyer":
                buyer_offer = round(min(new_price, seller_offer), 2)
            else:
                seller_offer = round(max(new_price, buyer_offer), 2)
        else:
            # ↓ 对手决策。
            decision = opponent_decision(strategy, actor, round_no, opponent_offer, own_res, opp_res,
                                         width, opp_persona, own_current, rng)
            # ↓ 对手接受。
            if decision["action"] == "accept":
                deal_price = round(float(opponent_offer), 2)
                terminal = "deal"
                end_round = round_no
                break
            # ↓ 对手走开。
            if decision["action"] == "walk":
                terminal = "walk"
                end_round = round_no
                break
            # ↓ 对手还价。
            price = float(decision["price"] or own_current)
            # ↓ 交叉保护：买家不超过卖家报价，卖家不低于买家报价。
            if actor == "buyer":
                buyer_offer = round(min(price, seller_offer), 2)
            else:
                seller_offer = round(max(price, buyer_offer), 2)
        # ↓ 双方报价重合：立即按卖家报价成交（对双方都可接受）。
        if buyer_offer >= seller_offer:
            deal_price = round(float(seller_offer), 2)
            terminal = "deal"
            end_round = round_no
            break
    # ↓ 如果没有成交且轮次耗尽，终止原因记为 timeout。
    if deal_price is None and terminal == "deal":
        # ↓ 理论上不会发生，做防御。
        terminal = "timeout"
    # ↓ 计算 AI 收益。
    if deal_price is not None:
        # ↓ 卖家收益：成交价高于底价的部分。
        ai_utility = _gain(ai_side, deal_price, seller_res if ai_side == "seller" else buyer_res, width)
    else:
        # ↓ 未成交收益为 0。
        ai_utility = 0.0
    # ↓ 买家份额（用于公平度）。
    if deal_price is not None:
        # ↓ 买家占剩余比例。
        buyer_share = bp.clamp((buyer_res - float(deal_price)) / width, 0.0, 1.0)
    else:
        # ↓ 未成交记 0。
        buyer_share = 0.0
    # ↓ 公平度 0-100。
    fairness = bp.fairness_score(buyer_share) if deal_price is not None else 0.0
    # ↓ 终止奖励。
    if terminal == "deal":
        # ↓ 成交：收益 + 公平奖励 − 时间成本。
        reward = float(ai_utility) + 0.20 * (float(fairness) / 100.0) - 0.03 * (end_round / float(bp.MAX_ROUNDS))
    elif terminal == "invalid_accept":
        # ↓ 错误接受：明确惩罚，帮助智能体学会合法性。
        reward = -0.40
    else:
        # ↓ 谈崩：有 ZOPA 时说明浪费了机会，给负奖励；本来就没有区间则不罚。
        reward = -0.08 if width > 0 else 0.0
    # ↓ 训练模式下用终止奖励更新最后一条转移。
    if training and pending is not None:
        # ↓ 终止状态用固定字符串表示，方便区分。
        agent.update(pending[0], pending[1], reward, "terminal", True, alpha, gamma)
    # ↓ 返回本场统计。
    return {
        "deal": deal_price is not None,
        "deal_price": deal_price,
        "rounds": int(end_round),
        "terminal": terminal,
        "ai_side": ai_side,
        "ai_utility": round(float(ai_utility), 4),
        "buyer_share": round(float(buyer_share), 4),
        "fairness": round(float(fairness), 1),
        "reward": round(float(reward), 4),
    }


# ------------------------------ 训练主循环 ------------------------------

def train(episodes: int = 5000, seed: int = 42) -> dict:
    """执行 ε-贪婪 Q-Learning 训练，返回训练统计。"""
    # ↓ 固定随机种子。
    rng = random.Random(seed)
    # ↓ 空 Q 表智能体。
    agent = bp.QAgent({})
    # ↓ 起始探索率。
    epsilon = 1.0
    # ↓ 最低探索率。
    min_epsilon = 0.04
    # ↓ 每回合衰减系数：5000 回合后接近最低值。
    decay = (min_epsilon / epsilon) ** (1.0 / max(1, episodes))
    # ↓ 最近 200 回合的奖励与成交标记。
    recent_rewards = []
    # ↓ 成交标记。
    recent_deals = []
    # ↓ 开始时间。
    start = time.time()
    # ↓ 逐回合训练。
    for episode in range(episodes):
        # ↓ 随机商品。
        item = rng.choice(ITEMS)
        # ↓ 随机 AI 角色。
        ai_side = "seller" if rng.random() < 0.5 else "buyer"
        # ↓ AI 人格。
        ai_persona = rng.choice(SELLERS if ai_side == "seller" else BUYERS)
        # ↓ 对手人格（另一侧）。
        opp_persona = rng.choice(BUYERS if ai_side == "seller" else SELLERS)
        # ↓ 随机对手策略。
        strategy = rng.choice(["random", "hardball", "stonewall", "soft", "fair", "rubinstein"])
        # ↓ 运行一局并更新 Q 表。
        result = play_episode(item, ai_side, ai_persona, opp_persona, strategy, agent, rng,
                              epsilon=epsilon, training=True, policy="q")
        # ↓ 记录最近表现。
        recent_rewards.append(result["reward"])
        # ↓ 记录成交。
        recent_deals.append(1 if result["deal"] else 0)
        # ↓ 只保留最近 200 条。
        if len(recent_rewards) > 200:
            # ↓ 弹出最旧的一条。
            recent_rewards.pop(0)
        # ↓ 成交标记同样截断。
        if len(recent_deals) > 200:
            # ↓ 弹出。
            recent_deals.pop(0)
        # ↓ 探索率衰减。
        epsilon = max(min_epsilon, epsilon * decay)
        # ↓ 每 1000 回合打印一次进度，便于观察训练是否卡住。
        if (episode + 1) % 1000 == 0:
            # ↓ 计算最近成交率。
            rate = sum(recent_deals) / max(1, len(recent_deals))
            # ↓ 打印。
            print("episode " + str(episode + 1) + " | epsilon=" + format(epsilon, ".3f") +
                  " | deal_rate=" + format(rate, ".3f") + " | states=" + str(agent.size()))
    # ↓ 训练耗时。
    elapsed = time.time() - start
    # ↓ 最近 200 回合平均奖励。
    avg_reward = sum(recent_rewards) / max(1, len(recent_rewards))
    # ↓ 最近 200 回合成交率。
    deal_rate = sum(recent_deals) / max(1, len(recent_deals))
    # ↓ 返回训练统计。
    return {
        "agent": agent,
        "episodes": episodes,
        "epsilon_end": round(epsilon, 4),
        "avg_reward_last_200": round(avg_reward, 4),
        "deal_rate_last_200": round(deal_rate, 4),
        "states": agent.size(),
        "seconds": round(elapsed, 2),
    }


# ------------------------------ 评估 ------------------------------

def evaluate(agent: bp.QAgent, policy: str, strategy: str, episodes: int = 160,
             seed: int = 1000) -> dict:
    """让指定策略与某个基准对手对战若干局，汇总成功率、剩余与公平度。"""
    # ↓ 独立随机数，保证不同策略之间可比。
    rng = random.Random(seed)
    # ↓ 统计容器。
    deals = 0
    # ↓ AI 归一化剩余合计。
    utility_sum = 0.0
    # ↓ 公平度合计。
    fairness_sum = 0.0
    # ↓ 轮次合计。
    rounds_sum = 0
    # ↓ 成交总价合计。
    price_sum = 0.0
    # ↓ 逐局。
    for _ in range(episodes):
        # ↓ 随机商品。
        item = rng.choice(ITEMS)
        # ↓ 随机角色。
        ai_side = "seller" if rng.random() < 0.5 else "buyer"
        # ↓ AI 人格。
        ai_persona = rng.choice(SELLERS if ai_side == "seller" else BUYERS)
        # ↓ 对手人格。
        opp_persona = rng.choice(BUYERS if ai_side == "seller" else SELLERS)
        # ↓ 对战（不更新 Q 表）。
        result = play_episode(item, ai_side, ai_persona, opp_persona, strategy, agent, rng,
                              epsilon=0.0, training=False, policy=policy)
        # ↓ 累计成交。
        if result["deal"]:
            deals += 1
            # ↓ 累计成交价。
            price_sum += float(result["deal_price"] or 0.0)
        # ↓ 累计收益。
        utility_sum += float(result["ai_utility"])
        # ↓ 累计公平度。
        fairness_sum += float(result["fairness"])
        # ↓ 累计轮次。
        rounds_sum += int(result["rounds"])
    # ↓ 汇总。
    return {
        "episodes": episodes,
        "success_rate": round(deals / max(1, episodes), 4),
        "avg_ai_surplus": round(utility_sum / max(1, episodes), 4),
        "avg_fairness": round(fairness_sum / max(1, episodes), 1),
        "avg_rounds": round(rounds_sum / max(1, episodes), 2),
        "avg_deal_price": round(price_sum / max(1, deals), 2) if deals else None,
    }


def build_game_theory_examples() -> dict:
    """为每个商品计算 Rubinstein 与 Nash 示例，写入指标文件。"""
    # ↓ Rubinstein 示例列表。
    rubinstein_examples = []
    # ↓ Nash 示例列表。
    nash_examples = []
    # ↓ 两套贴现因子假设，展示“耐心如何改变价格”。
    delta_pairs = [(0.90, 0.90, "seller"), (0.95, 0.82, "buyer")]
    # ↓ 逐商品。
    for item in ITEMS:
        # ↓ 价格参数。
        prices = bp.item_prices(item)
        # ↓ ZOPA。
        zone = bp.zopa(prices["floor"], prices["ceiling"])
        # ↓ 纳什解。
        nash = bp.nash_price(prices["floor"], prices["ceiling"])
        # ↓ 写入 Nash 示例。
        nash_examples.append({
            "item_id": item["id"],
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "ask": prices["ask"],
            "floor": prices["floor"],
            "ceiling": prices["ceiling"],
            "zopa": zone,
            "price": nash["price"] if nash else None,
            "fairness": 100.0 if nash else 0.0,
        })
        # ↓ 逐套贴现假设。
        for delta_buyer, delta_seller, first in delta_pairs:
            # ↓ Rubinstein 价格。
            rub = bp.rubinstein_price(prices["floor"], prices["ceiling"], delta_buyer, delta_seller, first)
            # ↓ 无 ZOPA 时跳过。
            if not rub:
                continue
            # ↓ 写入示例。
            rubinstein_examples.append({
                "item_id": item["id"],
                "name_en": item["name_en"],
                "name_zh": item["name_zh"],
                "ask": prices["ask"],
                "floor": prices["floor"],
                "ceiling": prices["ceiling"],
                "delta_buyer": delta_buyer,
                "delta_seller": delta_seller,
                "first": first,
                "price": rub["price"],
                "buyer_share": rub["buyer_share"],
                "seller_share": rub["seller_share"],
                "fairness": bp.fairness_score(rub["buyer_share"]),
            })
    # ↓ 返回两组示例。
    return {"rubinstein": rubinstein_examples, "nash": nash_examples}


# ------------------------------ 主函数 ------------------------------

def main() -> int:
    """训练、评估、保存模型与指标，返回进程退出码。"""
    # ↓ 打印开始信息。
    print("BargainBot training | items=" + str(len(ITEMS)) + " personas=" + str(len(PERSONAS)))
    # ↓ 训练。15000 局可以让 Q 表覆盖更多“轮次 × 差距 × 人格”组合。
    training = train(episodes=15000, seed=42)
    # ↓ 取出智能体。
    agent = training["agent"]
    # ↓ 基准策略列表。
    strategies = ["random", "hardball", "stonewall", "soft", "fair", "rubinstein"]
    # ↓ Q 智能体在各基准上的评估结果。
    q_eval = {}
    # ↓ 固定启发式基线在各基准上的评估结果。
    fixed_eval = {}
    # ↓ 逐策略评估。
    for strategy in strategies:
        # ↓ Q 智能体。
        q_eval[strategy] = evaluate(agent, "q", strategy, episodes=160, seed=2000)
        # ↓ 固定规则基线。
        fixed_eval[strategy] = evaluate(agent, "fixed", strategy, episodes=160, seed=2000)
        # ↓ 打印一行对比，便于训练日志留痕。
        print("eval " + strategy + " | q_success=" + format(q_eval[strategy]["success_rate"], ".3f") +
              " q_surplus=" + format(q_eval[strategy]["avg_ai_surplus"], ".3f") +
              " fixed_success=" + format(fixed_eval[strategy]["success_rate"], ".3f") +
              " fixed_surplus=" + format(fixed_eval[strategy]["avg_ai_surplus"], ".3f"))

    # ↓ 汇总 Q 智能体整体指标。
    def aggregate(table: dict) -> dict:
        """对多个策略的评估结果取平均。"""
        # ↓ 数量。
        count = max(1, len(table))
        # ↓ 返回平均值。
        return {
            "success_rate": round(sum(v["success_rate"] for v in table.values()) / count, 4),
            "avg_ai_surplus": round(sum(v["avg_ai_surplus"] for v in table.values()) / count, 4),
            "avg_fairness": round(sum(v["avg_fairness"] for v in table.values()) / count, 1),
            "avg_rounds": round(sum(v["avg_rounds"] for v in table.values()) / count, 2),
        }

    # ↓ 博弈论示例。
    examples = build_game_theory_examples()
    # ↓ 模型元数据。
    meta = {
        "name": "tabular Q-learning bargaining agent",
        "episodes": training["episodes"],
        "states": training["states"],
        "actions": list(bp.ACTIONS),
        "state_space": "round bucket (5) × gap bucket (5) × persona (8)",
        "alpha": 0.22,
        "gamma": 0.90,
        "epsilon_end": training["epsilon_end"],
        "trained_seconds": training["seconds"],
    }
    # ↓ 保存 Q 表。
    model_path = os.path.join(ROOT, "models", "qtable.json")
    # ↓ 写入。
    agent.save(model_path, meta)
    # ↓ 组装完整指标文件。
    metrics = {
        "model": meta,
        "training": {
            "episodes": training["episodes"],
            "seconds": training["seconds"],
            "states": training["states"],
            "avg_reward_last_200": training["avg_reward_last_200"],
            "deal_rate_last_200": training["deal_rate_last_200"],
            "epsilon_end": training["epsilon_end"],
        },
        "evaluation": {
            "q_agent": {
                "overall": aggregate(q_eval),
                "by_strategy": [dict(strategy=s, **q_eval[s]) for s in strategies],
            },
            "fixed_concession_baseline": {
                "overall": aggregate(fixed_eval),
                "by_strategy": [dict(strategy=s, **fixed_eval[s]) for s in strategies],
            },
        },
        "baselines": strategies,
        "rubinstein_examples": examples["rubinstein"],
        "nash_examples": examples["nash"],
        "notes": [
            "Q-table states are shared by both roles; persona index distinguishes seller and buyer personas.",
            "Rewards combine captured surplus, fairness and time cost; invalid accepts are penalised.",
            "Evaluation uses greedy Q policy and 160 episodes per baseline with a fixed seed.",
        ],
    }
    # ↓ 指标文件路径。
    metrics_path = os.path.join(ROOT, "models", "bargain_metrics.json")
    # ↓ 写入 JSON。
    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=1)
    # ↓ 打印保存位置。
    print("saved " + model_path)
    # ↓ 打印指标位置。
    print("saved " + metrics_path)
    # ↓ 打印关键指标。
    print("q overall: " + json.dumps(metrics["evaluation"]["q_agent"]["overall"], ensure_ascii=False))
    # ↓ 正常退出。
    return 0


# ↓ 只有直接执行脚本时才训练；被其它模块 import 时不产生副作用。
if __name__ == "__main__":
    # ↓ 用 sys.exit 传递退出码。
    sys.exit(main())
