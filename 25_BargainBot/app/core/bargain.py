# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中文字符串，必须使用 UTF-8 保存。
"""
bargain.py —— 二手议价的核心算法库（博弈论 + 强化学习 + 极小极大 + 隐私脱敏）。

为什么新增这个核心文件（平台原本没有议价算法）：
1. Rubinstein 轮流出价均衡、纳什议价解、ZOPA 区间判断是本题的核心数学，
   放在 core/ 里可以被训练脚本与业务后端同时复用，避免两份实现逐渐走样；
2. Q-Learning 的状态编码方式必须与训练脚本完全一致，否则线上查表会全部落空，
   因此把 encode_state、动作定义、降温/让价幅度集中在这里；
3. 极小极大（minimax）最坏情况规划与隐私实体脱敏（privacy entity masking）
   同样是题目要求的人工智能方法，平台原有 core 中没有实现，这里一并补齐；
4. 所有函数只依赖标准库，打包进单文件 EXE 不会增加体积与启动负担。

知识提示（本文件涉及的课程知识点）：
- 博弈论：保留价、ZOPA、Rubinstein 子博弈精炼均衡、纳什议价解、公平度；
- 强化学习：状态离散化、动作空间、Q(s,a) 表格、时序差分更新；
- 对抗搜索：极小极大思想、最坏情况评估；
- 自然语言处理：正则表达式实体识别与脱敏；
- 软件工程：训练与推理共用同一套编码，保证可复现。
"""
from __future__ import annotations  # ↑ 延迟求值类型注解，避免导入期做多余工作。

import json  # ↑ Q 表与模型元数据都用 JSON 序列化，方便打包与人工检查。
import math  # ↑ 计算 sigmoid 时需要 exp。
import os  # ↑ 判断模型文件是否存在。
import random  # ↑ 模拟对局与并列动作的随机打破。
import re  # ↑ 隐私过滤器使用正则表达式识别个人信息。

# ↓ 单场谈判的最大轮数：双方各出价一次算一轮；10 轮足够展示让步曲线又不会拖太长。
MAX_ROUNDS = 10

# ↓ 动作名元组：顺序必须与 Q 表的列下标严格一致，训练与推理都引用这个常量。
ACTIONS = ("accept", "counter_small", "counter_large", "walk")

# ↓ 动作名到下标：accept=0、小让步=1、大让步=2、走开=3。
ACTION_INDEX = {"accept": 0, "counter_small": 1, "counter_large": 2, "walk": 3}

# ↓ 下标到动作名的反查表：策略执行时把整数动作翻译回可读名称。
INDEX_ACTION = list(ACTIONS)


def clamp(value: float, low: float, high: float) -> float:
    """把数值夹在 [low, high] 区间内，防止价格出现负数或超过预算。"""
    # ↓ max 先保证不低于下界，min 再保证不高于上界。
    return max(low, min(high, value))


def item_prices(item: dict) -> dict:
    """根据商品记录计算标价、卖家底价、买家参考上限与原始成本。

    字段含义：
    - ask：卖家挂出的初始标价（expected_price）；
    - floor：卖家保留价，低于它宁可不卖，由标价乘以 floor_ratio 得到；
    - ceiling：买家参考保留价，高于它就不买，由标价乘以 ceiling_ratio 得到；
    - cost：卖家最初入手价，用于解释“已经亏了多少”。
    """
    # ↓ 标价转成浮点数；记录缺失时用 0 兜底，避免导入期崩溃。
    ask = float(item.get("expected_price") or 0.0)
    # ↓ 底价按比例计算并保留两位小数，金额展示更自然。
    floor = round(ask * float(item.get("floor_ratio") or 0.65), 2)
    # ↓ 买家上限同样按比例计算。
    ceiling = round(ask * float(item.get("ceiling_ratio") or 0.92), 2)
    # ↓ 原始成本只用于文案，不影响博弈计算。
    cost = float(item.get("cost") or ask)
    # ↓ 返回结构化字典，调用方无需重复解析 JSON。
    return {"ask": ask, "floor": floor, "ceiling": ceiling, "cost": cost}


def zopa(seller_floor: float, buyer_ceiling: float) -> dict:
    """计算可能达成协议区间（Zone Of Possible Agreement）。

    当买家上限高于卖家底价时区间存在；否则双方没有共同可接受的价格，
    任何成交都意味着一方受损，理性谈判应当直接走开。
    """
    # ↓ 区间宽度取两者差值，最小为 0，避免负数进入后续除法。
    width = max(0.0, float(buyer_ceiling) - float(seller_floor))
    # ↓ 返回区间上下界、宽度与是否存在。
    return {
        "low": round(float(seller_floor), 2),
        "high": round(float(buyer_ceiling), 2),
        "width": round(width, 2),
        "exists": width > 0.0,
    }


def rubinstein_shares(delta_first: float, delta_second: float) -> dict:
    """Rubinstein 轮流出价模型的子博弈精炼均衡份额。

    公式（先出价方视角）：
        share_first = (1 - delta_second) / (1 - delta_first * delta_second)
    直觉：先出价方拥有“先手优势”，双方越有耐心（δ 越接近 1），
    先手优势越小，份额越接近一半。
    """
    # ↓ 贴现因子必须落在 (0,1) 区间，否则公式失去经济含义。
    d1 = clamp(float(delta_first), 0.01, 0.99)
    # ↓ 第二个玩家的贴现因子同样夹紧。
    d2 = clamp(float(delta_second), 0.01, 0.99)
    # ↓ 分母 1 - d1*d2 可能非常接近 0，加一个极小值防止除零。
    denom = max(1e-6, 1.0 - d1 * d2)
    # ↓ 先出价方份额。
    first_share = (1.0 - d2) / denom
    # ↓ 份额必须落在 [0,1]，浮点误差可能略微越界。
    first_share = clamp(first_share, 0.0, 1.0)
    # ↓ 后出价方得到剩余部分。
    second_share = 1.0 - first_share
    # ↓ 返回份额、公式说明与输入参数，前端可直接展示。
    return {
        "first_share": round(first_share, 4),
        "second_share": round(second_share, 4),
        "formula": "(1 - delta_second) / (1 - delta_first * delta_second)",
        "delta_first": d1,
        "delta_second": d2,
    }


def rubinstein_price(seller_floor: float, buyer_ceiling: float,
                     delta_buyer: float = 0.90, delta_seller: float = 0.90,
                     first: str = "seller") -> dict | None:
    """把 Rubinstein 份额换算成具体成交价。

    价格 = 卖家底价 + 买家份额 × 剩余空间（ZOPA 宽度）。
    如果区间不存在（买家上限低于卖家底价），返回 None。
    """
    # ↓ 先判断 ZOPA；不存在就没有“公平价”可言。
    rng = zopa(seller_floor, buyer_ceiling)
    # ↓ 区间不存在直接返回 None。
    if not rng["exists"]:
        return None
    # ↓ 买家先出价时，买家的份额就是先手份额。
    if first == "buyer":
        # ↓ 调用公式，第一位参数是买家贴现因子。
        shares = rubinstein_shares(delta_buyer, delta_seller)
        # ↓ 直接使用先手份额。
        buyer_share = shares["first_share"]
    else:
        # ↓ 卖家先出价时，先手是卖家，买家得到剩余份额。
        shares = rubinstein_shares(delta_seller, delta_buyer)
        # ↓ 买家份额等于 1 减去卖家份额。
        buyer_share = 1.0 - shares["first_share"]
    # ↓ 用线性插值把份额映射到价格。
    price = float(seller_floor) + buyer_share * (float(buyer_ceiling) - float(seller_floor))
    # ↓ 返回价格、份额与公式细节。
    return {
        "price": round(price, 2),
        "buyer_share": round(buyer_share, 4),
        "seller_share": round(1.0 - buyer_share, 4),
        "first": first,
        "zopa": rng,
        "shares": shares,
    }


def nash_price(seller_floor: float, buyer_ceiling: float) -> dict | None:
    """纳什议价解：在对称议价力下把剩余平均分配。

    目标函数是 (u_buyer - d_buyer) * (u_seller - d_seller)，
    在线性效用、双方破裂点等于保留价时，最优解就是区间中点。
    """
    # ↓ 计算 ZOPA。
    rng = zopa(seller_floor, buyer_ceiling)
    # ↓ 没有区间则无解。
    if not rng["exists"]:
        return None
    # ↓ 中点价格。
    price = (float(seller_floor) + float(buyer_ceiling)) / 2.0
    # ↓ 返回结果与解释。
    return {
        "price": round(price, 2),
        "buyer_share": 0.5,
        "seller_share": 0.5,
        "logic": "maximize (buyer gain) x (seller gain) -> even split of the surplus",
        "zopa": rng,
    }


def fairness_score(buyer_share: float) -> float:
    """把“买家占剩余的比例”转换为 0-100 的公平度。

    公式：100 × (1 - 2 × |买家份额 - 0.5|)。
    50/50 得 100 分；一方独占全部剩余得 0 分。
    """
    # ↓ 份额先夹在 0..1。
    share = clamp(float(buyer_share), 0.0, 1.0)
    # ↓ 计算偏离均分的程度。
    deviation = abs(share - 0.5)
    # ↓ 线性映射到 0-100。
    return round(100.0 * (1.0 - 2.0 * deviation), 1)


def deal_probability(round_no: int, offer_a: float, offer_b: float,
                     width: float, patience: float = 0.9) -> float:
    """用逻辑函数估计“本轮或近期达成交易”的概率。

    三个直觉因素：
    1. 双方报价越接近（proximity 越大），越可能成交；
    2. 剩余轮数越多，越有时间磨合；
    3. 对手越有耐心，越不容易被时间压力逼成交。
    这些因素线性组合后过 sigmoid，输出天然落在 0-1。
    """
    # ↓ 没有 ZOPA 时几乎不可能成交，保留一个极小的非零值便于界面展示。
    if width <= 0:
        return 0.02
    # ↓ 报价差距。
    gap = abs(float(offer_a) - float(offer_b))
    # ↓ 接近度：差距为 0 时是 1，差距达到整个区间宽度时是 0。
    proximity = clamp(1.0 - gap / float(width), 0.0, 1.0)
    # ↓ 剩余时间比例：第 1 轮接近 1，最后一轮接近 0。
    time_left = clamp(1.0 - (float(round_no) - 1.0) / float(MAX_ROUNDS), 0.0, 1.0)
    # ↓ 线性打分：接近度权重最大，时间与耐心做修正。
    score = 3.2 * proximity + 1.1 * time_left - 1.25 - 0.35 * (1.0 - clamp(patience, 0.0, 1.0))
    # ↓ sigmoid 把任意实数压缩到 (0,1)。
    value = 1.0 / (1.0 + math.exp(-score))
    # ↓ 返回三位小数。
    return round(value, 3)


def round_bucket(round_no: int) -> int:
    """把轮次离散成 0-4 共 5 个桶，作为 Q 状态的一部分。

    为什么要离散化：表格型 Q-Learning 只能处理有限状态；
    把连续轮次分桶可以在“信息足够”和“状态不过多”之间取得平衡。
    """
    # ↓ 轮次从 1 开始，先减 1 再按比例缩放。
    ratio = (max(1, int(round_no)) - 1) / float(MAX_ROUNDS)
    # ↓ 乘以 5 向下取整，最大钳到 4。
    return min(4, int(ratio * 5))


def gap_bucket(opponent_offer: float, own_reservation: float, width: float) -> int:
    """把“对手报价与己方保留价的距离”离散成 0-4 的桶。

    距离用 ZOPA 宽度归一化，因此不同价位的商品可以共享同一张 Q 表。
    """
    # ↓ 宽度至少为 1，避免除以 0。
    span = max(1.0, float(width))
    # ↓ 归一化距离。
    ratio = abs(float(opponent_offer) - float(own_reservation)) / span
    # ↓ 比例乘以 4 分桶，并夹在 0-4。
    return min(4, max(0, int(ratio * 4)))


def encode_state(round_no: int, gap_ratio: float, persona_index: int) -> str:
    """把 (轮次, 价格差距, 人格) 编码成稳定的字符串状态键。

    训练脚本与线上后端必须调用同一个函数，否则 Q 表键不一致、策略失效。
    键格式示例：r2|g3|p5。
    """
    # ↓ 轮次分桶。
    rb = round_bucket(int(round_no))
    # ↓ 差距比例先夹紧，再分成 0-4 桶；4 表示差距达到或超过一个 ZOPA 宽度。
    gb = min(4, max(0, int(clamp(float(gap_ratio), 0.0, 1.25) * 4)))
    # ↓ 人格下标限制在 0-7（4 个卖家 + 4 个买家）。
    pi = min(7, max(0, int(persona_index)))
    # ↓ 拼接成简短稳定的键。
    return "r" + str(rb) + "|g" + str(gb) + "|p" + str(pi)


def counter_price(side: str, current: float, reservation: float,
                  action: str, width: float) -> float:
    """根据动作计算己方的新报价。

    - counter_small：只让出剩余空间的 15%，信号是“我有诚意但不急”；
    - counter_large：让出 45%，用于临近截止或低耐心人格；
    - 任何情况下都不越过自己的保留价（卖家不低于底价，买家不高于上限）。
    """
    # ↓ 小让步比例。
    small = 0.15
    # ↓ 大让步比例。
    large = 0.45
    # ↓ 根据动作选择让步比例；其它动作退回小让步。
    frac = small if action != "counter_large" else large
    # ↓ 卖家视角：报价从高往低走。
    if side == "seller":
        # ↓ 距离底价还有多少空间。
        room = max(0.0, float(current) - float(reservation))
        # ↓ 按比例让出，但至少让 1 元，保证曲线可见地移动。
        step = max(1.0, room * frac)
        # ↓ 新报价不能低于底价。
        new_price = max(float(reservation), float(current) - step)
    else:
        # ↓ 买家视角：报价从低往高走。
        room = max(0.0, float(reservation) - float(current))
        # ↓ 按比例加价，至少加 1 元。
        step = max(1.0, room * frac)
        # ↓ 新报价不能高于上限。
        new_price = min(float(reservation), float(current) + step)
    # ↓ 金额保留两位小数。
    return round(new_price, 2)


class QAgent:
    """表格型 Q-Learning 智能体：负责查表、选动作与保存/加载。

    这里不重新实现训练循环，训练脚本直接调用 update()，
    线上后端只调用 best_action()，职责清晰且模型文件格式统一。
    """

    def __init__(self, table: dict | None = None):
        """用可选的历史 Q 表初始化；没有表时从全零开始。"""
        # ↓ 深拷贝一份，避免调用方后续修改影响智能体。
        self.table = {str(k): [float(x) for x in v] for k, v in (table or {}).items()}

    def values(self, state: str) -> list[float]:
        """读取某状态下的 4 个动作价值；未访问过的状态返回全零。"""
        # ↓ 取行。
        row = self.table.get(state)
        # ↓ 缺失或长度不对时返回全零，保证调用方拿到固定长度列表。
        if not row or len(row) != len(ACTIONS):
            return [0.0] * len(ACTIONS)
        # ↓ 返回副本，防止外部修改内部表。
        return list(row)

    def best_action(self, state: str, valid: list[bool] | None = None) -> int:
        """选择 Q 值最大的合法动作；Q 值全零时由调用方决定是否使用启发式。"""
        # ↓ 默认所有动作合法。
        mask = valid if valid is not None else [True] * len(ACTIONS)
        # ↓ 当前状态价值。
        vals = self.values(state)
        # ↓ 记录最优。
        best_index = -1
        # ↓ 初始最优值设为极小。
        best_value = -1e18
        # ↓ 线性扫描 4 个动作，规模很小无需排序。
        for index, value in enumerate(vals):
            # ↓ 跳过不合法动作。
            if index >= len(mask) or not mask[index]:
                continue
            # ↓ 严格更优才替换，保证平局时保留较小下标（accept 优先）。
            if value > best_value + 1e-12:
                best_value = value
                best_index = index
        # ↓ 没有合法动作时退回“小让步”，避免抛异常。
        return best_index if best_index >= 0 else ACTION_INDEX["counter_small"]

    def has_signal(self, state: str) -> bool:
        """判断某状态是否在训练中被访问过（Q 值不全为零）。"""
        # ↓ 任一动作价值明显非零即认为有训练信号。
        return any(abs(v) > 1e-9 for v in self.values(state))

    def update(self, state: str, action: int, reward: float, next_state: str,
               done: bool, alpha: float = 0.25, gamma: float = 0.92) -> float:
        """执行一次 Q-Learning 时序差分更新，返回 TD 误差。

        公式：Q(s,a) ← Q(s,a) + α [ r + γ·max Q(s',a') − Q(s,a) ]
        """
        # ↓ 当前 Q 行副本。
        row = self.values(state)
        # ↓ 下一状态的最大 Q 值；终止状态没有未来收益。
        future = 0.0 if done else max(self.values(next_state))
        # ↓ 时序差分目标。
        target = float(reward) + float(gamma) * future
        # ↓ TD 误差。
        td_error = target - row[action]
        # ↓ 按学习率更新。
        row[action] = row[action] + float(alpha) * td_error
        # ↓ 写回并保留 6 位小数，控制 JSON 体积。
        self.table[state] = [round(v, 6) for v in row]
        # ↓ 返回误差供训练日志统计。
        return td_error

    @classmethod
    def load(cls, path: str) -> "QAgent":
        """从 JSON 文件加载 Q 表；文件缺失或损坏时返回空智能体（优雅降级）。"""
        # ↓ 文件不存在直接返回空表，业务层会改用启发式策略。
        if not path or not os.path.isfile(path):
            return cls({})
        # ↓ try 包裹：模型可能被手工改坏，不能因此让应用启动失败。
        try:
            # ↓ UTF-8 读取。
            with open(path, "r", encoding="utf-8") as fh:
                # ↓ 解析 JSON。
                payload = json.load(fh)
            # ↓ 模型文件使用 q 字段保存状态表。
            return cls(payload.get("q", {}))
        except Exception:
            # ↓ 解析失败返回空智能体。
            return cls({})

    def save(self, path: str, meta: dict | None = None) -> None:
        """把 Q 表与元数据写入 JSON，供打包与后端加载。"""
        # ↓ 确保目标目录存在。
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # ↓ 组装模型文件。
        payload = {
            "n_actions": len(ACTIONS),
            "actions": list(ACTIONS),
            "q": self.table,
            "meta": meta or {},
        }
        # ↓ 写入磁盘；ensure_ascii=False 便于人工查看状态键。
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        # ↓ 显式返回，强调没有其它副作用。
        return None

    def size(self) -> int:
        """返回已访问状态数量，展示在模型卡片中。"""
        # ↓ 字典长度即状态数。
        return len(self.table)


def heuristic_action(side: str, round_no: int, opponent_offer: float,
                     own_reservation: float, width: float, persona: dict) -> int:
    """当 Q 表没有覆盖当前状态时使用的规则策略。

    规则来源：
    - 对手报价已经优于保留价，并且轮次靠后或收益已经不错 → 接受；
    - 低耐心/临近截止 → 大让步；
    - 其它情况 → 小让步；
    - 最后一轮仍无法接受 → 走开。
    """
    # ↓ 读取人格参数，缺失时给默认值。
    patience = float(persona.get("discount") or 0.9)
    # ↓ 计算“接受后的己方收益比例”（卖家看价格高出底价多少，买家看低于上限多少）。
    if side == "seller":
        # ↓ 卖家收益比例。
        gain = (float(opponent_offer) - float(own_reservation)) / max(1.0, width)
    else:
        # ↓ 买家收益比例。
        gain = (float(own_reservation) - float(opponent_offer)) / max(1.0, width)
    # ↓ 对手报价是否已经可接受。
    acceptable = gain >= 0.0
    # ↓ 可接受且（收益过半且轮次靠后，或已到第 9 轮）→ 接受。
    if acceptable and ((gain >= 0.45 and round_no >= 5) or round_no >= 8):
        return ACTION_INDEX["accept"]
    # ↓ 最后一轮仍不可接受 → 走开。
    if round_no >= MAX_ROUNDS:
        return ACTION_INDEX["walk"]
    # ↓ 低耐心或时间紧迫 → 大让步；否则小让步。
    if patience < 0.84 or round_no >= 7:
        return ACTION_INDEX["counter_large"]
    # ↓ 默认小让步。
    return ACTION_INDEX["counter_small"]


def minimax_plan(side: str, opponent_offer: float, own_reservation: float,
                 opponent_reservation: float, width: float, round_no: int,
                 current_offer: float, patience: float = 0.9) -> dict:
    """用极小极大思想评估每个动作的“最坏情况收益”。

    对手的最坏回应模型（保守假设）：
    1. 如果我们的报价已经满足对手的保留价，对手会接受（否则显得不理性）；
    2. 否则对手会拒绝，并在下一轮把报价推到自己保留价的边界；
    3. 越晚成交，时间成本越高，因此最坏情况收益还要减去轮次惩罚。

    返回值只用于“安全护栏”：当 Q-Learning 想在早期大幅让步时，
    如果极小极大给出的最坏情况明显更好，就采用更稳的动作。
    """
    # ↓ 宽度至少为 1，防止除零。
    span = max(1.0, float(width))
    # ↓ 时间惩罚：每过一轮损失一点收益，越晚越不利。
    time_penalty = 0.03 * (float(round_no) / float(MAX_ROUNDS))

    # ↓ 计算某个成交价对己方的收益（0 表示刚好等于保留价，1 表示拿满剩余）。
    def utility(price: float) -> float:
        """把成交价映射为归一化收益。"""
        # ↓ 卖家：价格越高越有利。
        if side == "seller":
            return (float(price) - float(own_reservation)) / span
        # ↓ 买家：价格越低越有利。
        return (float(own_reservation) - float(price)) / span

    # ↓ 每个动作的最坏情况收益与解释。
    results = []
    # ↓ 1) 接受对手当前报价（只有可接受时才合法）。
    accept_gain = utility(opponent_offer)
    # ↓ 记录接受动作。
    results.append({
        "action": "accept",
        "valid": accept_gain >= 0.0,
        "worst_case": round(accept_gain - time_penalty, 4),
        "note": "close now at the opponent offer",
    })
    # ↓ 2) 两种还价动作：先算新报价，再评估对手接受/拒绝两种情况。
    for action in ("counter_small", "counter_large"):
        # ↓ 己方新报价。
        new_price = counter_price(side, current_offer, own_reservation, action, span)
        # ↓ 对手是否会接受：卖家报价 <= 对手买家上限；买家报价 >= 对手卖家底价。
        if side == "seller":
            # ↓ 卖家还价低于买家保留价时对手接受。
            accepted = new_price <= float(opponent_reservation)
            # ↓ 若被拒绝，对手下一轮最多给到自己的保留价（对卖家是最坏情况之一）。
            worst_price = float(opponent_reservation)
        else:
            # ↓ 买家还价高于卖家底价时对手接受。
            accepted = new_price >= float(opponent_reservation)
            # ↓ 若被拒绝，卖家下一轮最低只让到自己的底价。
            worst_price = float(opponent_reservation)
        # ↓ 接受分支的收益。
        accepted_gain = utility(new_price)
        # ↓ 拒绝分支的收益（按对手保留价成交）。
        rejected_gain = utility(worst_price)
        # ↓ 最坏情况取两者较小值。
        worst = min(accepted_gain, rejected_gain) - time_penalty
        # ↓ 记录动作。
        results.append({
            "action": action,
            "valid": True,
            "price": new_price,
            "accepted_by_opponent": bool(accepted),
            "worst_case": round(worst, 4),
            "note": "opponent may reject and anchor at their reservation",
        })
    # ↓ 3) 走开：收益定义为 0（没有成交，也没有损失），但保留时间机会成本。
    results.append({
        "action": "walk",
        "valid": True,
        "worst_case": round(0.0 - time_penalty, 4),
        "note": "no deal, no surplus",
    })
    # ↓ 在合法动作中选择最坏情况收益最大的动作。
    valid_rows = [r for r in results if r["valid"]]
    # ↓ 防御空列表。
    best = max(valid_rows, key=lambda r: r["worst_case"]) if valid_rows else results[0]
    # ↓ 返回完整评估，前端可以展示“对手强硬时的最坏结果”。
    return {
        "best_action": best["action"],
        "worst_case_utility": best["worst_case"],
        "evaluations": results,
        "assumption": "opponent accepts only at or beyond their reservation, otherwise counters at that boundary",
        "patience": round(float(patience), 3),
    }


# ------------------------------ 隐私脱敏 ------------------------------

# ↓ 中文常见姓氏：用于识别未加标签的姓名（“李明说……”）。
_SURNAMES = (
    "张|王|李|赵|刘|陈|杨|黄|周|吴|徐|孙|马|朱|胡|郭|何|高|林|罗|郑|梁|谢|宋|唐|许|韩|冯|"
    "邓|曹|彭|曾|肖|田|董|袁|潘|于|蒋|蔡|余|杜|叶|程|苏|魏|吕|丁|任|沈|姚|卢|姜|崔|钟|"
    "谭|陆|汪|范|金|石|廖|贾|夏|韦|付|方|白|邹|孟|熊|秦|邱|江|尹|薛|闫|段|雷|侯|龙|史|"
    "陶|黎|贺|顾|毛|郝|龚|邵|万|钱|严|覃|武|戴|莫|孔|向|汤"
)

# ↓ 不应被误判为姓名的常见词白名单。
_NAME_STOPWORDS = {
    "高兴", "高级", "高价", "高档", "高端", "黄金", "白天", "白玉", "石头", "金额",
    "金色", "马路", "陈述", "张开", "王国", "江湖", "段落", "毛病", "孙子", "于是",
    "程度", "苏醒", "叶子", "任何", "沈阳", "钟头", "陆地", "汪洋", "范围", "金融",
    "成都", "桂林", "苏州", "杭州", "西藏", "甘肃", "宁夏", "新疆", "青海", "澳门",
    "向您", "向好", "严重", "毛病", "万元", "武断", "角落", "余额", "余下",
    "任天堂", "任选", "任务", "任意", "任职",
}

# ↓ 隐私规则表：顺序很重要，先替换结构化强的（电话、学号、邮箱），再替换姓名。
_PRIVACY_RULES = [
    # ↓ 中国大陆手机号，可带 +86 前缀；前后不能紧邻数字，避免误伤更长编号。
    ("phone", re.compile(r"(?<!\d)(?:\+?86[\s-]?)?1[3-9]\d{9}(?!\d)")),
    # ↓ 固定电话：区号 3-4 位 + 7-8 位号码。
    ("phone", re.compile(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)")),
    # ↓ 18 位身份证号（末位可能是 X）。
    ("id_card", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    # ↓ 邮箱地址。
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    # ↓ 学号：带“学号 / student id”标签的 6-20 位字母数字。
    ("student_id", re.compile(r"(?:学号|student\s*(?:id|no\.?)|stu\s*id)\s*[:：]?\s*[A-Za-z0-9]{6,20}", re.IGNORECASE)),
    # ↓ 微信 / QQ 等账号。
    ("account", re.compile(r"(?:微信|wechat|weixin|qq|vx|v信)\s*[:：]?\s*[A-Za-z0-9_-]{4,20}", re.IGNORECASE)),
    # ↓ 中文地址：省市区 + 路街巷 + 门牌楼栋。
    ("address", re.compile(
        r"(?:[\u4e00-\u9fa5]{2,8}(?:省|市|区|县))?"
        r"[\u4e00-\u9fa5]{2,12}(?:路|街|道|巷)"
        r"[\u4e00-\u9fa5\d]{0,12}(?:号|弄)?"
        r"(?:[\u4e00-\u9fa5\d]{0,8}(?:栋|幢|楼|单元|室|层))?"
    )),
    # ↓ 带标签的姓名：我叫 / 姓名：/ 联系人 / my name is 等。
    ("name", re.compile(
        r"(?:我叫|姓名|名字|联系人|我是|call\s+me|my\s+name\s+is|i\s+am)\s*[:：]?\s*"
        r"([\u4e00-\u9fa5]{2,4}|[A-Za-z]{2,15}(?:\s+[A-Za-z]{2,15})?)",
        re.IGNORECASE,
    )),
    # ↓ 未加标签的中文姓名：常见姓氏 + 1-2 个汉字。
    ("name", re.compile(r"(?<![\u4e00-\u9fa5])(" + _SURNAMES + r")[\u4e00-\u9fa5]{1,2}(?![\u4e00-\u9fa5])")),
    # ↓ 兜底：8 位以上连续数字（可能是银行卡、宿舍号、长账号）。
    ("number", re.compile(r"(?<!\d)\d{8,}(?!\d)")),
]


def mask_privacy(text: str) -> dict:
    """对谈判文本做隐私脱敏，返回脱敏文本与命中统计。

    设计原则：
    1. 先识别结构化实体（电话、学号、邮箱、地址），再识别姓名；
    2. 每类实体替换成带类型的占位符，保留可读性但去掉真实信息；
    3. 在“入库前”和“展示前”各调用一次，形成纵深防御；
    4. 统计每类命中次数，前端可以显示“已隐藏 N 处个人信息”。
    """
    # ↓ 空文本直接返回，避免正则做无意义扫描。
    if not text:
        return {"text": "", "hits": {}, "total": 0}
    # ↓ 复制一份，逐条规则替换。
    masked = str(text)
    # ↓ 命中统计字典。
    hits = {}
    # ↓ 依次应用规则。
    for label, pattern in _PRIVACY_RULES:
        # ↓ 用替换函数便于过滤姓名白名单并计数。
        def _replace(match, label=label):
            """单个匹配的替换逻辑；用默认参数把 label 固定住。"""
            # ↓ 姓名规则需要额外检查白名单。
            if label == "name":
                # ↓ 取出完整匹配文本。
                whole = match.group(0)
                # ↓ 如果整段是白名单词，原样保留。
                if whole in _NAME_STOPWORDS:
                    return whole
            # ↓ 计数加一。
            hits[label] = hits.get(label, 0) + 1
            # ↓ 返回带类型的占位符。
            return "[" + label.upper() + "]"

        # ↓ 执行替换。
        masked = pattern.sub(_replace, masked)
    # ↓ 计算总命中数。
    total = sum(hits.values())
    # ↓ 返回结果。
    return {"text": masked, "hits": hits, "total": total}


# ------------------------------ AI 对 AI 模拟 ------------------------------

def _side_persona_index(personas: list[dict], key: str) -> int:
    """返回某人格在完整人格表中的下标；找不到时返回 0。"""
    # ↓ 线性查找，人格数量很小。
    for index, persona in enumerate(personas):
        # ↓ 命中即返回。
        if persona.get("key") == key:
            return index
    # ↓ 兜底。
    return 0


def _log_event(events: list[dict], round_no: int, actor: str, action: str,
               price: float | None, state: str = "", utility: float | None = None) -> None:
    """把一条谈判事件追加到时间线中，字段保持稳定便于前端渲染。"""
    # ↓ 组装事件。
    events.append({
        "round": int(round_no),
        "actor": actor,
        "action": action,
        "price": None if price is None else round(float(price), 2),
        "state": state,
        "utility": None if utility is None else round(float(utility), 4),
    })


def simulate_duel(item: dict, seller_persona: dict, buyer_persona: dict,
                  agent: QAgent, personas: list[dict], max_rounds: int = MAX_ROUNDS,
                  seed: int = 7) -> dict:
    """让两个 Q-Learning 智能体按照轮流出价规则自动谈判一场。

    流程：
    1. 卖家先用锚定价开场；
    2. 买家还价（或接受/走开），卖家再还价，如此交替；
    3. 每步都用 encode_state 得到状态，优先查 Q 表；
       未训练到的状态用 heuristic_action 规则兜底；
    4. 任意一方接受即成交；走开或超过轮数上限则无交易。
    """
    # ↓ 固定随机种子，让模拟结果可复现。
    rng = random.Random(int(seed))
    # ↓ 商品价格参数。
    prices = item_prices(item)
    # ↓ 卖家保留价。
    seller_res = prices["floor"]
    # ↓ 买家保留价。
    buyer_res = prices["ceiling"]
    # ↓ ZOPA 宽度（至少为 1 防止除零）。
    width = max(1.0, buyer_res - seller_res)
    # ↓ 人格下标。
    seller_index = _side_persona_index(personas, seller_persona.get("key", ""))
    # ↓ 买家下标。
    buyer_index = _side_persona_index(personas, buyer_persona.get("key", ""))
    # ↓ 卖家开场锚点：可以略高于标价（职业二手商），但不超过标价 10%。
    seller_offer = round(min(prices["ask"] * float(seller_persona.get("opening_ratio") or 1.0), prices["ask"] * 1.1), 2)
    # ↓ 买家初始心理价：以标价乘以开场比例，通常明显低于卖家报价。
    buyer_offer = round(prices["ask"] * float(buyer_persona.get("opening_ratio") or 0.55), 2)
    # ↓ 事件时间线。
    events = []
    # ↓ 第 1 轮卖家开场。
    _log_event(events, 1, "seller", "offer", seller_offer)
    # ↓ 成交价，None 表示尚未成交。
    deal_price = None
    # ↓ 成交轮次。
    deal_round = 0
    # ↓ 从第 2 轮开始交替回应，最多 max_rounds 轮。
    for round_no in range(2, int(max_rounds) + 1):
        # ↓ 偶数轮买家回应，奇数轮卖家回应。
        actor = "buyer" if round_no % 2 == 0 else "seller"
        # ↓ 对手刚刚给出的报价。
        opponent_offer = seller_offer if actor == "buyer" else buyer_offer
        # ↓ 己方保留价。
        own_res = buyer_res if actor == "buyer" else seller_res
        # ↓ 对手保留价。
        opp_res = seller_res if actor == "buyer" else buyer_res
        # ↓ 己方人格。
        persona = buyer_persona if actor == "buyer" else seller_persona
        # ↓ 人格下标。
        persona_index = buyer_index if actor == "buyer" else seller_index
        # ↓ 归一化差距。
        gap_ratio = abs(float(opponent_offer) - float(own_res)) / width
        # ↓ 状态编码。
        state = encode_state(round_no, gap_ratio, persona_index)
        # ↓ 对手报价是否已经可以接受。
        acceptable = (float(opponent_offer) >= seller_res) if actor == "seller" else (
                float(opponent_offer) <= buyer_res)
        # ↓ 合法动作掩码：accept 只在可接受时合法。
        valid = [bool(acceptable), True, True, True]
        # ↓ 优先查 Q 表。
        action_index = agent.best_action(state, valid)
        # ↓ 若该状态没有训练信号，使用启发式规则。
        if not agent.has_signal(state):
            action_index = heuristic_action(actor, round_no, opponent_offer, own_res, width, persona)
            # ↓ 启发式可能返回 accept，但当前报价不可接受时必须改成还价。
            if action_index == ACTION_INDEX["accept"] and not acceptable:
                action_index = ACTION_INDEX["counter_small"]
        # ↓ 动作名。
        action = INDEX_ACTION[action_index]
        # ↓ 接受：直接按对手报价成交。
        if action == "accept" and acceptable:
            deal_price = round(float(opponent_offer), 2)
            deal_round = round_no
            # ↓ 记录接受事件。
            _log_event(events, round_no, actor, "accept", deal_price, state,
                       (deal_price - seller_res) / width if actor == "buyer" else (buyer_res - deal_price) / width)
            # ↓ 结束循环。
            break
        # ↓ 走开：无交易结束。
        if action == "walk":
            _log_event(events, round_no, actor, "walk", None, state)
            # ↓ 结束循环。
            break
        # ↓ 还价：计算新报价。
        current = buyer_offer if actor == "buyer" else seller_offer
        new_price = counter_price(actor, current, own_res, action, width)
        # ↓ 防止“买家报价越过卖家报价”这种不合逻辑的交叉。
        if actor == "buyer":
            # ↓ 买家报价不能高于卖家当前报价，否则直接接受卖家报价即可。
            new_price = min(new_price, seller_offer)
            # ↓ 更新买家报价。
            buyer_offer = round(new_price, 2)
        else:
            # ↓ 卖家报价不能低于买家当前报价。
            new_price = max(new_price, buyer_offer)
            # ↓ 更新卖家报价。
            seller_offer = round(new_price, 2)
        # ↓ 记录还价事件。
        _log_event(events, round_no, actor, "offer", new_price, state)
        # ↓ 如果双方报价已经重合，下一轮对手必然接受；这里直接记为成交以简化展示。
        if buyer_offer >= seller_offer:
            # ↓ 成交价取卖家报价（卖家愿意卖的最低点）。
            deal_price = round(float(seller_offer), 2)
            # ↓ 成交轮次。
            deal_round = round_no
            # ↓ 记录成交事件。
            _log_event(events, round_no, "system", "deal", deal_price, state)
            # ↓ 结束循环。
            break
    # ↓ 计算买家份额与公平度。
    if deal_price is not None and width > 0:
        # ↓ 买家份额。
        buyer_share = clamp((float(buyer_res) - float(deal_price)) / width, 0.0, 1.0)
    else:
        # ↓ 无成交时份额记为 0，前端根据 deal 字段决定是否展示。
        buyer_share = 0.0
    # ↓ 返回完整结果。
    return {
        "deal": deal_price is not None,
        "deal_price": deal_price,
        "deal_round": deal_round,
        "rounds": deal_round if deal_price is not None else int(max_rounds),
        "events": events,
        "ask": prices["ask"],
        "floor": seller_res,
        "ceiling": buyer_res,
        "zopa": zopa(seller_res, buyer_res),
        "buyer_share": round(buyer_share, 4),
        "seller_share": round(1.0 - buyer_share, 4),
        "fairness": fairness_score(buyer_share) if deal_price is not None else 0.0,
        "seller_persona": seller_persona.get("key", ""),
        "buyer_persona": buyer_persona.get("key", ""),
    }
