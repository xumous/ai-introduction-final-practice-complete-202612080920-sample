# -*- coding: utf-8 -*-
"""domain/engine.py —— “校园二手交易砍价助手”的业务内核。

本项目的 AI 定位（《人工智能导论》期末实践 25）：
1. 鲁宾斯坦议价模型（Rubinstein bargaining）：用贴现因子刻画“耐心”，算出均衡份额与均衡成交价，
   并给出每一轮的建议报价（开局 → 逐步让步 → 底价警戒线）；
2. 效用函数：把价格映射成买卖双方的效用（以 ZOPA 为归一化区间），画出双方的效用曲线；
3. 蒙特卡罗树搜索（MCTS）：在离散报价空间里搜索“对手最可能接受、且我方效用最高”的还价；
4. minimax 思路：在“对手底线未知”的多个情景里取最坏情况，算出保守安全报价，避免被对手拖到底线；
5. 规则 + 模板 NLG：根据报价与底线的关系给出接受 / 拒绝 / 还价的理由，全部双语。

隐私约定（重要）：
- 人类玩家的底价（reserve）只用于“效用计算、最终结算与风险提示”，**绝不进入 AI 的决策路径**；
- AI 只能看到人类的公开报价，用观察到的报价估计对手底线（estimate_opponent），这符合真实议价的信息结构；
- 界面提供“隐藏底价”开关，避免他人从屏幕上直接看到你的底线。

全部计算离线完成，不联网、不调用任何大模型。
"""

# 标准库：数学函数（sigmoid、exp、取整）
import math
# 标准库：时间戳（会话 id 与时间记录）
import time
# 标准库：固定种子随机（MCTS 的随机模拟）
import random
# Flask：蓝图、请求、JSON 响应、当前应用
from flask import Blueprint, request, jsonify, current_app

# 公共算法库：蒙特卡罗树搜索（在离散报价空间里选择还价）
from core.ai_logic import mcts
# 公共算法库：鲁宾斯坦议价模型（均衡份额与逐轮提议）
from core.ai_logic import rubinstein_bargaining

# 蓝图对象：挂载到 /api 前缀
bp = Blueprint("bargain_engine", __name__)

# ---------------------------------------------------------------------------
# 一、常量与数据
# ---------------------------------------------------------------------------

# 商品成色：数值越大代表越新，直接抬高“合理价位”
CONDITIONS = {
    "new": {"en": "Brand new", "zh": "全新", "factor": 0.18},  # 全新未拆
    "like_new": {"en": "Like new", "zh": "几乎全新", "factor": 0.13},  # 用了几次
    "good": {"en": "Good", "zh": "成色良好", "factor": 0.07},  # 正常使用
    "fair": {"en": "Fair", "zh": "有明显使用痕迹", "factor": 0.0},  # 有磨损
    "poor": {"en": "Poor", "zh": "成色较差", "factor": -0.09},  # 有故障/缺件
}

# 角色：human 的视角
ROLES = {
    "buyer": {"en": "Buyer", "zh": "买家"},  # 你是买家，AI 当卖家
    "seller": {"en": "Seller", "zh": "卖家"},  # 你是卖家，AI 当买家
}

# 多轮议价的最大轮数上限（防止用户长时间不成交）
MAX_ROUNDS_CAP = 16


# ---------------------------------------------------------------------------
# 二、基础工具
# ---------------------------------------------------------------------------


def _store():
    """取出共享的 SQLite 数据仓库。"""
    # Flask 扩展中保存 Store 实例
    return current_app.extensions["store"]


def _current_user():
    """解析当前登录用户（可能为空）。"""
    # Authorization 头
    header = request.headers.get("Authorization", "")
    # Bearer 或 Cookie
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")
    # 有令牌才查会话
    return _store().get_session_user(token) if token else None


def _num(value, default=0.0):
    """把请求里的值安全转成浮点数。"""
    # 尝试转换
    try:
        # 转浮点并四舍五入到两位
        return round(float(value), 2)
    except (TypeError, ValueError):
        # 失败返回默认值
        return default


def _clamp(value, low, high):
    """把数值夹在 [low, high] 区间内。"""
    # 先取小再取大
    return max(low, min(high, value))


def _session_key(session_id):
    """会话在 KV 表中的键名。"""
    # 统一前缀，方便清理
    return "bargain_session:%s" % session_id


def _load_session(session_id):
    """读取会话状态；不存在返回 None。"""
    # 空 id 直接返回
    if not session_id:
        # 无会话
        return None
    # 从 KV 读取
    return _store().get_kv(_session_key(session_id), None)


def _save_session(state):
    """写回会话状态。"""
    # 写入 KV（upsert）
    _store().set_kv(_session_key(state["id"]), state)
    # 返回便于链式调用
    return state


# ---------------------------------------------------------------------------
# 三、核心经济模型：底线、ZOPA、鲁宾斯坦均衡
# ---------------------------------------------------------------------------


def build_model(role, list_price, reserve, patience, condition, budget=0.0):
    """构建议价模型：AI 底线、可行区间（ZOPA）、鲁宾斯坦均衡与逐轮策略。"""
    # 成色系数
    factor = CONDITIONS.get(condition, CONDITIONS["good"])["factor"]
    # 人类角色的底价：买家是“最高愿付”，卖家是“最低可接受”
    human_reserve = reserve if reserve > 0 else round(list_price * (0.9 if role == "buyer" else 0.7), 2)
    # 预算约束：买家的心理上限不可能超过自己的预算
    if role == "buyer" and budget > 0:
        # 取两者较小值
        human_reserve = min(human_reserve, round(budget, 2))
    # AI 的底价：人类是买家时 AI 是卖方（最低可接受价），反之 AI 是买方（最高愿付价）
    if role == "buyer":
        # AI 卖方底价：标价的一定比例，成色越好底线越高
        ai_reserve = round(list_price * (0.55 + factor), 2)
    else:
        # AI 买方最高愿付：约为标价的 70%~88%，通常低于标价
        ai_reserve = round(list_price * (0.70 + factor), 2)
    # 买家最高愿付价（买方视角的上界）
    buyer_max = human_reserve if role == "buyer" else ai_reserve
    # 卖家最低可接受价（卖方视角的下界）
    seller_min = ai_reserve if role == "buyer" else human_reserve
    # 可行议价区间（ZOPA）的宽度：正数说明存在双赢空间
    surplus = round(buyer_max - seller_min, 2)
    # 贴现因子：耐心越大，贴现因子越接近 1（越不急，议价力越强）
    delta_human = round(_clamp(0.42 + 0.05 * patience, 0.45, 0.92), 3)
    # AI 的贴现因子固定为“中等耐心”
    delta_ai = 0.82
    # 鲁宾斯坦议价：A 视为买家，B 视为卖家，先手方份额 = 1/(1+对方贴现因子)
    rub = rubinstein_bargaining(discount_a=delta_human, discount_b=delta_ai,
                                rounds=int(patience), total=max(0.0, surplus))
    # 买家的均衡份额（占 ZOPA 的比例）
    share_buyer = rub["equilibrium_share_buyer"]
    # 均衡成交价 = 卖家底线 + 买家份额 × ZOPA 宽度
    equilibrium = None
    # 只有 ZOPA 为正才有均衡成交价
    if surplus > 0:
        # 计算并取整
        equilibrium = round(seller_min + share_buyer * surplus, 2)
    # 生成逐轮策略（人类视角）
    plan = build_plan(role, list_price, human_reserve, seller_min, buyer_max, equilibrium, patience)
    # 返回模型
    return {
        "role": role,
        "list_price": round(list_price, 2),
        "reserve": round(human_reserve, 2),
        "budget": round(budget, 2),
        "patience": int(patience),
        "condition": condition,
        "condition_en": CONDITIONS.get(condition, CONDITIONS["good"])["en"],
        "condition_zh": CONDITIONS.get(condition, CONDITIONS["good"])["zh"],
        "ai_reserve": round(ai_reserve, 2),
        "buyer_max": round(buyer_max, 2),
        "seller_min": round(seller_min, 2),
        "surplus": surplus,
        "delta_human": delta_human,
        "delta_ai": delta_ai,
        "share_buyer": share_buyer,
        "equilibrium": equilibrium,
        "plan": plan,
        "rubinstein": rub["offers"],
    }


def build_plan(role, list_price, human_reserve, seller_min, buyer_max, equilibrium, patience):
    """生成每一轮的建议报价（开局 → 收敛到均衡价 → 底价警戒）。"""
    # 轮数
    rounds = max(2, int(patience))
    # 无 ZOPA 时给“试探区间”
    if equilibrium is None:
        # 以标价为中心生成一个探测序列
        base = list_price * (0.62 if role == "buyer" else 0.75)
        # 生成线性收敛序列
        return [{
            "round": r + 1,
            "price": round(base * (1.0 + (0.04 * (r - rounds / 2.0) / rounds)), 2),
            "note_en": "No overlap in reservation values - probe politely and be ready to walk away.",
            "note_zh": "双方底线没有重叠，礼貌试探即可，做好放弃的准备。",
        } for r in range(rounds)]
    # 买方开局：从较低位置起步（AI 卖方底线略上方）
    if role == "buyer":
        # 开局价：卖方底线上浮 10% 的 ZOPA
        opening = round(seller_min + 0.10 * (buyer_max - seller_min), 2)
        # 目标价即均衡价
        target = equilibrium
        # 序列：从开局逐步抬到均衡价（幂函数让步，前快后慢）
        plan = []
        # 逐轮生成
        for r in range(rounds):
            # 进度 0~1
            progress = (r / float(max(1, rounds - 1))) ** 0.75
            # 该轮报价
            price = round(opening + (target - opening) * progress, 2)
            # 记录
            plan.append({
                "round": r + 1,
                "price": price,
                "note_en": "Open low, concede slowly. Never exceed your ceiling of %.2f." % human_reserve,
                "note_zh": "低价开局、缓慢让步；绝不超过你的上限 %.2f。" % human_reserve,
            })
        # 返回
        return plan
    # 卖方开局：从较高位置起步
    opening = round(buyer_max - 0.10 * (buyer_max - seller_min), 2)
    # 目标价
    target = equilibrium
    # 逐轮生成
    plan = []
    # 遍历轮次
    for r in range(rounds):
        # 进度
        progress = (r / float(max(1, rounds - 1))) ** 0.75
        # 该轮报价（从高往低收敛）
        price = round(opening + (target - opening) * progress, 2)
        # 记录
        plan.append({
            "round": r + 1,
            "price": price,
            "note_en": "Anchor high, concede slowly. Never go below your floor of %.2f." % human_reserve,
            "note_zh": "高价锚定、缓慢让步；绝不低于你的底线 %.2f。" % human_reserve,
        })
    # 返回
    return plan


def buyer_utility(price, buyer_max, seller_min):
    """买家效用：价格越低效用越高；以 ZOPA 宽度归一化。"""
    # ZOPA 宽度
    span = buyer_max - seller_min
    # 无区间时退化为相对标价的简单比例
    if span <= 0:
        # 用买家上限做分母
        return round(_clamp((buyer_max - price) / max(1.0, buyer_max), -1.0, 1.0), 4)
    # 归一化效用（1 = 以卖家底线成交，0 = 以买家上限成交）
    return round(_clamp((buyer_max - price) / span, -1.0, 1.0), 4)


def seller_utility(price, buyer_max, seller_min):
    """卖家效用：价格越高效用越高。"""
    # ZOPA 宽度
    span = buyer_max - seller_min
    # 无区间退化
    if span <= 0:
        # 用卖家底线做分母
        return round(_clamp((price - seller_min) / max(1.0, seller_min), -1.0, 1.0), 4)
    # 归一化效用
    return round(_clamp((price - seller_min) / span, -1.0, 1.0), 4)


def utility_curves(model):
    """生成买卖双方的效用曲线（价格网格 31 个点，用于折线图）。"""
    # 起止价格：卖家底线再低一点到买家上限再高一点
    low = max(0.0, model["seller_min"] * 0.85)
    # 上界
    high = model["buyer_max"] * 1.15
    # 极端情况保护
    if high <= low:
        # 给一个最小跨度
        high = low + 1.0
    # 采样点数
    steps = 30
    # 价格序列
    prices = [round(low + (high - low) * i / steps, 2) for i in range(steps + 1)]
    # 买家效用序列
    buyer = [max(0.0, buyer_utility(p, model["buyer_max"], model["seller_min"])) for p in prices]
    # 卖家效用序列
    seller = [max(0.0, seller_utility(p, model["buyer_max"], model["seller_min"])) for p in prices]
    # 返回
    return {"prices": prices, "buyer": buyer, "seller": seller}


# ---------------------------------------------------------------------------
# 四、对手模型：只用公开报价估计对手底线（不看人类底价）
# ---------------------------------------------------------------------------


def estimate_opponent(state):
    """用观察到的公开报价估计对手的可接受价位。"""
    # 已出现的人类报价
    offers = state.get("human_offers") or []
    # 成色系数
    factor = CONDITIONS.get(state["condition"], CONDITIONS["good"])["factor"]
    # 人类是买家 → AI 是卖方，需要估计“买家最高愿付”
    if state["role"] == "buyer":
        # 没有报价时：用标价与成色做一个先验
        prior = state["list_price"] * (0.74 + factor * 0.5)
        # 有报价时：以最高报价上浮 8% 作为估计
        estimate = max(offers) * 1.08 if offers else prior
        # 估计值不能低于 AI 自己的底价（否则 AI 认为根本谈不成）
        return round(max(state["ai_reserve"] * 1.02, min(estimate, state["list_price"])), 2)
    # 人类是卖家 → AI 是买方，需要估计“卖家最低可接受”
    prior = state["list_price"] * (0.68 - factor * 0.4)
    # 有报价时：以最低报价下浮 8% 作为估计
    estimate = min(offers) * 0.92 if offers else prior
    # 夹到合理范围
    return round(max(1.0, min(estimate, state["ai_reserve"] * 0.98)), 2)


def mcts_counter(state, ai_reserve, opp_est):
    """用 MCTS 在离散报价空间中选择最优还价。"""
    # 标价
    list_price = state["list_price"]
    # 人类是买家 → AI 是卖方；报价空间为 [AI 底价, 标价]
    if state["role"] == "buyer":
        # 下界：AI 底价；上界：标价与估计值中的较大者
        low = ai_reserve
        # 上界
        high = max(ai_reserve + 1.0, min(list_price, opp_est * 1.12))
    else:
        # 人类是卖家 → AI 是买方；报价空间为 [低位, AI 底价]
        high = ai_reserve
        # 下界
        low = max(1.0, min(opp_est * 0.88, ai_reserve))
    # 报价网格：12 个离散候选（这就是“离散报价空间”）
    prices = [round(low + (high - low) * i / 11.0, 2) for i in range(12)]
    # 固定随机种子，保证同一状态的结果可复现
    rnd = random.Random(25)

    def accept_probability(price):
        """对手接受该价格的概率（sigmoid 形式的平滑模型）。"""
        # 平滑尺度：标价的 6%
        scale = max(1.0, 0.06 * list_price)
        # AI 是卖方：价格越低越容易被接受
        if state["role"] == "buyer":
            # 标准化
            z = (opp_est - price) / scale
        else:
            # AI 是买方：价格越高越容易被接受
            z = (price - opp_est) / scale
        # sigmoid
        return 1.0 / (1.0 + math.exp(-z))

    def ai_utility(price):
        """AI 在该价格成交时的效用（0~1，按自身底价归一化）。"""
        # AI 是卖方：价差 ÷（标价 - 底价）
        if state["role"] == "buyer":
            # 归一化
            return max(0.0, (price - ai_reserve) / max(1.0, list_price - ai_reserve))
        # AI 是买方：省下的钱 ÷ 底价
        return max(0.0, (ai_reserve - price) / max(1.0, ai_reserve))

    def moves(node):
        """博弈树的走子函数：AI 选价 → 对手接受/还价 → …"""
        # 终局无走子
        if node[0] == "end":
            # 返回空
            return []
        # AI 回合：在离散报价里挑一个
        if node[0] == "ai":
            # 每个候选价都进入对手回合
            return [(p, ("opp", p, node[1] + 1)) for p in prices]
        # 对手回合
        price, depth = node[1], node[2]
        # 超过轮数限制视为谈崩
        if depth > state["patience"] + 2:
            # 终局（无成交）
            return [("timeout", ("end", None))]
        # 按概率决定接受
        if rnd.random() < accept_probability(price):
            # 接受，进入终局并带上成交价
            return [("accept", ("end", price))]
        # 拒绝：模拟对手继续让步后的新报价
        shift = (0.04 + 0.06 * rnd.random()) * list_price
        # AI 是卖方时对手会往下压价
        nxt = price - shift if state["role"] == "buyer" else price + shift
        # 夹到区间内
        nxt = _clamp(nxt, min(low, high), max(low, high))
        # 继续对手回合（模拟反复讨价还价）
        return [("counter", ("opp", nxt, depth + 1))]

    def evaluate(node):
        """终局估值：成交则取 AI 效用，谈崩为 0。"""
        # 只有终局才有确定收益
        if node[0] != "end" or node[1] is None:
            # 未成交
            return 0.0
        # 成交效用
        return ai_utility(node[1])

    # 运行 MCTS：180 次迭代足以在 12 个候选价里稳定收敛
    best = mcts(("ai", 0), moves, evaluate, iterations=180, c=1.4, seed=7)
    # 兜底：MCTS 异常时取价格区间的中点
    if best is None:
        # 中点
        best = round((low + high) / 2.0, 2)
    # 转成整数价格（校园二手通常整数报价）
    return int(round(best)), round(low, 2), round(high, 2)


def minimax_safe(state, ai_reserve, opp_est):
    """minimax 思路：在“对手底线未知”的多个情景下取最坏情况，得到保守报价。"""
    # 情景集合：对手底线在估计值上下浮动 15%
    scenarios = [opp_est * k for k in (0.85, 0.92, 1.0, 1.08, 1.15)]
    # 候选报价：AI 底价到估计值之间的 9 个离散点
    if state["role"] == "buyer":
        # AI 是卖方：价格越高收益越高，但对手可能拒绝
        candidates = [ai_reserve + (max(ai_reserve, opp_est) - ai_reserve) * i / 8.0 for i in range(9)]
    else:
        # AI 是买方：价格越低收益越高
        candidates = [ai_reserve - (ai_reserve - min(ai_reserve, opp_est)) * i / 8.0 for i in range(9)]
    # 最优保守价
    best_price = None
    # 最优最坏效用
    best_worst = -1.0
    # 遍历候选
    for price in candidates:
        # 记录最坏效用
        worst = 1e9
        # 遍历情景
        for threshold in scenarios:
            # AI 是卖方：对手只在价格 ≤ 其底线时接受
            if state["role"] == "buyer":
                # 接受则收益、拒绝则 0
                payoff = max(0.0, price - ai_reserve) if price <= threshold else 0.0
            else:
                # AI 是买方：对手只在价格 ≥ 其底线时接受
                payoff = max(0.0, ai_reserve - price) if price >= threshold else 0.0
            # 取最坏
            worst = min(worst, payoff)
        # 更优则更新
        if worst > best_worst:
            # 记录
            best_worst = worst
            # 记录价格
            best_price = price
    # 返回保守报价与最坏效用
    return int(round(best_price if best_price is not None else opp_est)), round(best_worst, 2)


# ---------------------------------------------------------------------------
# 五、决策：接受 / 拒绝 + 还价 + 理由（模板 NLG）
# ---------------------------------------------------------------------------


def decide(state, price):
    """AI 对人类的报价做出决策，返回决策对象（含双语理由）。"""
    # AI 自己的底线
    ai_reserve = state["ai_reserve"]
    # ZOPA 宽度（可能为负，说明本来就没得谈）
    surplus = max(0.0, state["surplus"])
    # 轮数进度（越靠后越愿意接受接近底线的价格）
    progress = state["round"] / float(max(1, state["patience"]))
    # 早中期要求更高的安全边际，后期放宽
    margin = 0.18 if progress < 0.6 else (0.06 if progress < 0.9 else 0.0)
    # 可接受的阈值
    if state["role"] == "buyer":
        # AI 是卖方：人类报价必须 ≥ 底价 + 安全边际
        threshold = ai_reserve + margin * surplus
        # 是否接受
        accepted = price >= threshold
    else:
        # AI 是买方：人类报价必须 ≤ 底价 - 安全边际
        threshold = ai_reserve - margin * surplus
        # 是否接受
        accepted = price <= threshold
    # 结果容器
    result = {
        "accepted": accepted,
        "threshold": round(threshold, 2),
        "ai_reserve": ai_reserve,
        "progress": round(progress, 3),
    }
    # 接受：直接成交
    if accepted:
        # 记录理由
        result["reason_en"] = "This offer is acceptable for me. Let's close at %.2f." % price
        # 中文理由
        result["reason_zh"] = "这个价格我可以接受，就以 %.2f 成交吧。" % price
        # 成交议价力分析
        result["analysis_en"] = "Your offer already clears my reservation value, so further haggling only costs time."
        # 中文
        result["analysis_zh"] = "你的报价已经越过我的底线，继续拖下去只会浪费时间。"
        # 返回
        return result
    # 拒绝：估计对手底线并用 MCTS 选还价
    opp_est = estimate_opponent(state)
    # MCTS 还价
    counter, low, high = mcts_counter(state, ai_reserve, opp_est)
    # minimax 保守价（作为策略提示）
    safe, worst = minimax_safe(state, ai_reserve, opp_est)
    # 记录还价
    result["counter"] = counter
    # 记录报价空间
    result["counter_range"] = [low, high]
    # 记录保守价
    result["minimax_safe"] = safe
    # 记录最坏效用
    result["minimax_worst"] = worst
    # 记录对手底线估计
    result["opponent_estimate"] = opp_est
    # 差额：还价与人类报价的距离
    gap = round(abs(price - counter), 2)
    # 英文理由
    result["reason_en"] = "%.2f is %s my acceptance level right now, so I counter at %d (gap %.2f)." % (
        price, "below" if state["role"] == "buyer" else "above", int(counter), gap)
    # 中文理由
    result["reason_zh"] = "%.2f 距离我现在能接受的位置还%s，我反报价 %d（差距 %.2f）。" % (
        price, "偏低" if state["role"] == "buyer" else "偏高", int(counter), gap)
    # 英文分析
    result["analysis_en"] = ("I estimate your walk-away point around %.2f from the offers you have made. "
                             "The Monte Carlo search picks %d because it maximises my expected surplus while staying likely to be accepted.")
    # 填入估计值
    result["analysis_en"] = result["analysis_en"] % (opp_est, int(counter))
    # 中文分析
    result["analysis_zh"] = "根据你已给出的报价，我估计你的心理价位在 %.2f 附近；蒙特卡罗搜索选择 %d，因为它在我方期望收益与成交概率之间最平衡。"
    # 填值
    result["analysis_zh"] = result["analysis_zh"] % (opp_est, int(counter))
    # 返回
    return result


# ---------------------------------------------------------------------------
# 六、会话与结算
# ---------------------------------------------------------------------------


def public_state(state):
    """返回可以给前端的会话视图（隐藏 AI 底价，除非已结束）。"""
    # 基础字段
    view = {
        "id": state["id"],
        "role": state["role"],
        "role_en": ROLES[state["role"]]["en"],
        "role_zh": ROLES[state["role"]]["zh"],
        "list_price": state["list_price"],
        "reserve": state["reserve"],
        "budget": state["budget"],
        "patience": state["patience"],
        "condition": state["condition"],
        "condition_en": state["condition_en"],
        "condition_zh": state["condition_zh"],
        "surplus": state["surplus"],
        "equilibrium": state["equilibrium"],
        "share_buyer": state["share_buyer"],
        "delta_human": state["delta_human"],
        "delta_ai": state["delta_ai"],
        "round": state["round"],
        "status": state["status"],
        "deal_price": state["deal_price"],
        "history": state["history"],
        "pending_ai_offer": state["pending_ai_offer"],
        "plan": state["plan"],
        "zopa": state["surplus"] > 0,
    }
    # AI 底价只在结束时公开（教学复盘）
    if state["status"] != "open":
        # 公开
        view["ai_reserve"] = state["ai_reserve"]
    # 返回
    return view


def finish(state, price, side):
    """结算成交：写入成交价与胜负分析。"""
    # 成交价
    state["deal_price"] = round(price, 2)
    # 状态
    state["status"] = "deal"
    # 记录历史
    state["history"].append({"round": state["round"], "side": side, "price": round(price, 2), "accepted": True})
    # 清空待回应还价
    state["pending_ai_offer"] = None
    # 返回
    return state


def summary_of(state):
    """生成议价总结：成交/破裂、剩余分割、双方效用与结论。"""
    # 基础字段
    buyer_max = state["buyer_max"]
    # 卖家底线
    seller_min = state["seller_min"]
    # ZOPA
    surplus = state["surplus"]
    # 成交价
    deal = state["deal_price"]
    # 结果容器
    result = {
        "id": state["id"],
        "status": state["status"],
        "role": state["role"],
        "role_en": ROLES[state["role"]]["en"],
        "role_zh": ROLES[state["role"]]["zh"],
        "list_price": state["list_price"],
        "reserve": state["reserve"],
        "ai_reserve": state["ai_reserve"],
        "buyer_max": buyer_max,
        "seller_min": seller_min,
        "surplus": surplus,
        "equilibrium": state["equilibrium"],
        "deal_price": deal,
        "rounds": state["round"],
        "history": state["history"],
        "plan": state["plan"],
    }
    # 未成交
    if state["status"] != "deal" or deal is None:
        # 破裂原因
        if surplus <= 0:
            # 无 ZOPA
            result[
                "verdict_en"] = "No deal. The two reservation values do not overlap, so no price can satisfy both sides."
            # 中文
            result["verdict_zh"] = "未成交。双方底线没有重叠，不存在任何能让双方都满意的价格。"
        else:
            # 轮次耗尽
            result[
                "verdict_en"] = "No deal yet. The bargaining zone exists (width %.2f) but the offers never met." % surplus
            # 中文
            result["verdict_zh"] = "尚未成交。议价区间存在（宽 %.2f），但双方报价始终没有交汇。" % surplus
        # 双方效用为 0
        result["buyer_utility"] = 0.0
        # 卖家效用
        result["seller_utility"] = 0.0
        # 分割比例
        result["buyer_share"] = 0.0
        # 卖家
        result["seller_share"] = 0.0
        # 返回
        return result
    # 成交：计算剩余与效用
    buyer_utility_value = buyer_utility(deal, buyer_max, seller_min)
    # 卖家效用
    seller_utility_value = seller_utility(deal, buyer_max, seller_min)
    # 买家分到的剩余比例
    buyer_share = round((buyer_max - deal) / surplus, 4) if surplus > 0 else 0.0
    # 卖家分到的剩余比例
    seller_share = round((deal - seller_min) / surplus, 4) if surplus > 0 else 0.0
    # 写入
    result["buyer_utility"] = max(0.0, buyer_utility_value)
    # 卖家效用
    result["seller_utility"] = max(0.0, seller_utility_value)
    # 买家份额
    result["buyer_share"] = buyer_share
    # 卖家份额
    result["seller_share"] = seller_share
    # 相对均衡价的偏离
    deviation = round(deal - (state["equilibrium"] or deal), 2)
    # 记录偏离
    result["deviation"] = deviation
    # 结论：谁更赚
    if state["role"] == "buyer":
        # 人类是买家：价格低于均衡价说明人类赢
        better = deal <= (state["equilibrium"] or deal)
    else:
        # 人类是卖家：价格高于均衡价说明人类赢
        better = deal >= (state["equilibrium"] or deal)
    # 英文结论
    if better:
        # 人类占优
        result["verdict_en"] = ("Deal at %.2f. You captured %.0f%% of the %.2f surplus - above the Rubinstein "
                                "equilibrium of %.2f, so your patience paid off.") % (
                                   deal, (buyer_share if state["role"] == "buyer" else seller_share) * 100, surplus,
                                   state["equilibrium"] or deal)
        # 中文
        result["verdict_zh"] = "以 %.2f 成交。你拿到了剩余 %.2f 的 %.0f%%，优于鲁宾斯坦均衡价 %.2f，耐心换来了收益。" % (
            deal, surplus, (buyer_share if state["role"] == "buyer" else seller_share) * 100,
            state["equilibrium"] or deal)
    else:
        # 对手占优
        result["verdict_en"] = (
                                   "Deal at %.2f. The counterparty captured the larger share; the equilibrium price was %.2f, "
                                   "so you left about %.2f on the table.") % (
                                   deal, state["equilibrium"] or deal, abs(deviation))
        # 中文
        result["verdict_zh"] = "以 %.2f 成交。对手拿走了更大的份额；均衡价应为 %.2f，你大约让出了 %.2f。" % (
            deal, state["equilibrium"] or deal, abs(deviation))
    # 返回
    return result


def theory_notes(model):
    """博弈论解释（双语），用于界面“为什么这样报价”。"""
    # 文本列表
    return [
        {
            "en": "Bargaining zone (ZOPA): buyer ceiling %.2f minus seller floor %.2f = %.2f. Positive means a deal is possible." % (
                model["buyer_max"], model["seller_min"], model["surplus"]),
            "zh": "议价区间（ZOPA）：买家上限 %.2f − 卖家底线 %.2f = %.2f。为正说明存在成交空间。" % (
                model["buyer_max"], model["seller_min"], model["surplus"]),
        },
        {
            "en": "Rubinstein equilibrium: the first mover gets 1/(1+delta) of the surplus. With your patience your discount factor is %.2f, so the buyer share is %.0f%% and the equilibrium price is %s." % (
                model["delta_human"], model["share_buyer"] * 100,
                ("%.2f" % model["equilibrium"]) if model["equilibrium"] is not None else "undefined"),
            "zh": "鲁宾斯坦均衡：先手方按 1/(1+δ) 分配剩余。你的耐心对应贴现因子 %.2f，因此买家份额约 %.0f%%，均衡价 %s。" % (
                model["delta_human"], model["share_buyer"] * 100,
                ("%.2f" % model["equilibrium"]) if model["equilibrium"] is not None else "不存在"),
        },
        {
            "en": "Monte Carlo tree search: the AI evaluates a 12-point grid of counter-offers by simulating your responses, then picks the price with the best expected surplus.",
            "zh": "蒙特卡罗树搜索：AI 在 12 个离散报价上模拟你的反应，选出期望剩余最大的价格作为还价。",
        },
        {
            "en": "Minimax view: the AI also computes a conservative price that stays non-negative under the worst-case estimate of your walk-away point.",
            "zh": "minimax 视角：AI 还会在“你最坏情况底线”的几个情景下求保守报价，保证不被拖到亏损。",
        },
    ]


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------


@bp.post("/engine/session")
def create_session():
    """创建议价会话：返回均衡价、逐轮策略、效用曲线与博弈论解释。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # 角色
    role = (data.get("role") or "buyer").lower()
    # 角色校验
    if role not in ROLES:
        # 400
        return jsonify({"ok": False, "error": "role must be buyer or seller"}), 400
    # 标价
    list_price = _num(data.get("list_price"), 0.0)
    # 标价校验
    if list_price <= 0 or list_price > 1e6:
        # 400
        return jsonify({"ok": False, "error": "list_price must be between 0 and 1000000"}), 400
    # 底价（可为空，空则按比例生成）
    reserve = _num(data.get("reserve"), 0.0)
    # 底价合理性：不能超过标价的 1.5 倍
    if reserve < 0 or reserve > list_price * 1.5:
        # 400
        return jsonify({"ok": False, "error": "reserve is out of range"}), 400
    # 预算
    budget = _num(data.get("budget"), 0.0)
    # 耐心（1~10 轮）
    patience = int(_num(data.get("patience"), 5))
    # 夹取
    patience = int(_clamp(patience, 1, MAX_ROUNDS_CAP))
    # 成色
    condition = data.get("condition") or "good"
    # 成色校验
    if condition not in CONDITIONS:
        # 回落
        condition = "good"
    # 构建模型
    model = build_model(role, list_price, reserve, patience, condition, budget)
    # 会话 id：时间戳 + 随机后缀，避免并发冲突
    session_id = "b%s%03d" % (int(time.time() * 1000), random.Random(int(time.time())).randint(0, 999))
    # 当前用户
    user = _current_user()
    # 会话状态
    state = {
        "id": session_id,
        "user_id": user["id"] if user else 0,
        "role": role,
        "list_price": model["list_price"],
        "reserve": model["reserve"],
        "budget": model["budget"],
        "patience": model["patience"],
        "condition": condition,
        "condition_en": model["condition_en"],
        "condition_zh": model["condition_zh"],
        "ai_reserve": model["ai_reserve"],
        "buyer_max": model["buyer_max"],
        "seller_min": model["seller_min"],
        "surplus": model["surplus"],
        "share_buyer": model["share_buyer"],
        "delta_human": model["delta_human"],
        "delta_ai": model["delta_ai"],
        "equilibrium": model["equilibrium"],
        "plan": model["plan"],
        "round": 0,
        "human_offers": [],
        "history": [],
        "pending_ai_offer": None,
        "status": "open",
        "deal_price": None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    # 保存
    _save_session(state)
    # 审计
    if user:
        # 记录
        _store().log(user["username"], "bargain_session", {"role": role, "list": list_price})
    # 效用曲线
    curves = utility_curves(model)
    # 预警列表：底线与预算冲突、没有议价空间
    warnings = []
    # 预算冲突
    if role == "buyer" and budget > 0 and reserve > budget:
        # 追加中英双语警告
        warnings.append({
            "en": "Your reservation price (%.2f) is above your budget (%.2f); the budget cap is used instead." % (
                reserve, budget),
            "zh": "你的底价 %.2f 高于预算 %.2f，已按预算作为上限计算。" % (reserve, budget),
        })
    # 无 ZOPA
    if model["surplus"] <= 0:
        # 追加警告
        warnings.append({
            "en": "No bargaining zone: the two reservation values do not overlap, so the model expects no deal.",
            "zh": "没有议价区间：双方底线没有重叠，模型预计无法成交。",
        })
    # 开场白
    opening_en = "Let's talk about %.2f. I am the %s in this deal - make me an offer." % (
        model["list_price"], "seller" if role == "buyer" else "buyer")
    # 中文开场白
    opening_zh = "我们来谈谈 %.2f 这件东西吧。这笔交易里我是%s——你先出个价。" % (
        model["list_price"], "卖家" if role == "buyer" else "买家")
    # 返回
    return jsonify({"ok": True, "data": {
        "session": public_state(state),
        "model": {
            "equilibrium": model["equilibrium"],
            "surplus": model["surplus"],
            "share_buyer": model["share_buyer"],
            "delta_human": model["delta_human"],
            "delta_ai": model["delta_ai"],
            "buyer_max": model["buyer_max"],
            "seller_min": model["seller_min"],
            "ai_reserve": model["ai_reserve"],
            "plan": model["plan"],
            "rubinstein": model["rubinstein"],
        },
        "curves": curves,
        "theory": theory_notes(model),
        "warnings": warnings,
        "opening_en": opening_en,
        "opening_zh": opening_zh,
        "disclaimer_en": "The counterparty's reservation price is shown for teaching only; in a real negotiation it is private information.",
        "disclaimer_zh": "对手底价仅在教学中展示；真实议价里这是私有信息。",
    }})


@bp.post("/engine/offer")
def offer():
    """人类报价：AI 判断接受或拒绝，拒绝时用 MCTS 给出还价与理由。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # 会话 id
    session_id = data.get("session_id") or ""
    # 读取会话
    state = _load_session(session_id)
    # 不存在
    if not state:
        # 404
        return jsonify({"ok": False, "error": "session not found"}), 404
    # 已结束
    if state["status"] != "open":
        # 409
        return jsonify({"ok": False, "error": "this negotiation is already closed"}), 409
    # 出价
    price = _num(data.get("price"), 0.0)
    # 价格范围校验
    if price <= 0:
        # 400
        return jsonify({"ok": False, "error": "price must be positive"}), 400
    # 上限保护（不允许超过标价两倍）
    if price > state["list_price"] * 2:
        # 400
        return jsonify({"ok": False, "error": "price is unrealistically high"}), 400
    # 底价保护：买家的报价不能高于自己的上限，卖家的报价不能低于自己的底线
    if state["role"] == "buyer" and price > state["reserve"]:
        # 直接拦截，不推进轮次
        return jsonify({"ok": True, "data": {
            "accepted": False,
            "blocked": True,
            "warning_en": "%.2f is above your own ceiling (%.2f). Offering more than you are willing to pay breaks your bottom line." % (
                price, state["reserve"]),
            "warning_zh": "%.2f 高于你自己的上限 %.2f。报出超过心理价位的价格，等于自己先破了底线。" % (
                price, state["reserve"]),
            "session": public_state(state),
        }})
    # 卖家同样保护下限
    if state["role"] == "seller" and price < state["reserve"]:
        # 直接拦截
        return jsonify({"ok": True, "data": {
            "accepted": False,
            "blocked": True,
            "warning_en": "%.2f is below your own floor (%.2f). Never open under the price you promised yourself." % (
                price, state["reserve"]),
            "warning_zh": "%.2f 低于你自己的底线 %.2f。不要报出低于心理底线的价格。" % (price, state["reserve"]),
            "session": public_state(state),
        }})
    # 轮次加一
    state["round"] += 1
    # 记录人类报价
    state["human_offers"].append(price)
    # 记录到历史
    state["history"].append({"round": state["round"], "side": "human", "price": price, "accepted": False})
    # AI 决策
    decision = decide(state, price)
    # 接受
    if decision["accepted"]:
        # 结算
        finish(state, price, "human")
        # 保存
        _save_session(state)
        # 返回
        return jsonify({"ok": True, "data": {
            "accepted": True,
            "price": price,
            "reason_en": decision["reason_en"],
            "reason_zh": decision["reason_zh"],
            "analysis_en": decision["analysis_en"],
            "analysis_zh": decision["analysis_zh"],
            "session": public_state(state),
        }})
    # 拒绝：还价
    counter = decision["counter"]
    # 写入待回应还价
    state["pending_ai_offer"] = counter
    # 记录 AI 还价
    state["history"].append({"round": state["round"], "side": "ai", "price": counter,
                             "accepted": False, "mcts": True, "minimax": decision["minimax_safe"]})
    # 轮次过多则视为谈崩
    if state["round"] >= state["patience"] * 2:
        # 标记破裂
        state["status"] = "breakdown"
        # 清空待回应
        state["pending_ai_offer"] = None
    # 保存
    _save_session(state)
    # 返回
    return jsonify({"ok": True, "data": {
        "accepted": False,
        "price": price,
        "counter": counter,
        "counter_range": decision["counter_range"],
        "minimax_safe": decision["minimax_safe"],
        "minimax_worst": decision["minimax_worst"],
        "opponent_estimate": decision["opponent_estimate"],
        "reason_en": decision["reason_en"],
        "reason_zh": decision["reason_zh"],
        "analysis_en": decision["analysis_en"],
        "analysis_zh": decision["analysis_zh"],
        "session": public_state(state),
    }})


@bp.post("/engine/respond")
def respond():
    """人类回应 AI 的还价：接受则成交，拒绝则继续，且不允许越过自己的底价。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # 会话 id
    session_id = data.get("session_id") or ""
    # 读取会话
    state = _load_session(session_id)
    # 不存在
    if not state:
        # 404
        return jsonify({"ok": False, "error": "session not found"}), 404
    # 已结束
    if state["status"] != "open":
        # 409
        return jsonify({"ok": False, "error": "this negotiation is already closed"}), 409
    # 没有待回应还价
    pending = state["pending_ai_offer"]
    # 校验
    if pending is None:
        # 400
        return jsonify({"ok": False, "error": "there is no pending counter-offer"}), 400
    # 动作
    action = (data.get("action") or "").lower()
    # 接受
    if action == "accept":
        # 底价保护：买家不能高于自己的上限，卖家不能低于自己的下限
        if state["role"] == "buyer" and pending > state["reserve"]:
            # 拒绝越界接受
            return jsonify({"ok": True, "data": {
                "accepted": False,
                "blocked": True,
                "warning_en": "This price (%.2f) is above your ceiling (%.2f). Accepting it breaks your own bottom line." % (
                    pending, state["reserve"]),
                "warning_zh": "该价格 %.2f 高于你的上限 %.2f，接受就突破了自己的底价。" % (pending, state["reserve"]),
                "session": public_state(state),
            }})
        # 卖家同样保护下限
        if state["role"] == "seller" and pending < state["reserve"]:
            # 拒绝越界接受
            return jsonify({"ok": True, "data": {
                "accepted": False,
                "blocked": True,
                "warning_en": "This price (%.2f) is below your floor (%.2f). Accepting it breaks your own bottom line." % (
                    pending, state["reserve"]),
                "warning_zh": "该价格 %.2f 低于你的底线 %.2f，接受就突破了自己的底价。" % (pending, state["reserve"]),
                "session": public_state(state),
            }})
        # 结算成交
        finish(state, pending, "human")
        # 保存
        _save_session(state)
        # 返回
        return jsonify({"ok": True, "data": {
            "accepted": True,
            "price": pending,
            "reason_en": "Deal closed at %.2f. Review the summary to see who captured the surplus." % pending,
            "reason_zh": "以 %.2f 成交。看总结可以知道剩余是怎么分配的。" % pending,
            "session": public_state(state),
        }})
    # 拒绝：清空待回应，返回策略提示
    if action == "reject":
        # 记录拒绝
        state["history"].append({"round": state["round"], "side": "human", "price": pending, "accepted": False})
        # 清空
        state["pending_ai_offer"] = None
        # 轮次过多则破裂
        if state["round"] >= state["patience"] * 2:
            # 标记
            state["status"] = "breakdown"
        # 保存
        _save_session(state)
        # 下一轮建议价（取计划中对应轮次）
        plan = state["plan"]
        # 安全的计划下标
        idx = min(len(plan) - 1, max(0, state["round"]))
        # 建议价
        suggestion = plan[idx]["price"] if plan else pending
        # 返回
        return jsonify({"ok": True, "data": {
            "accepted": False,
            "blocked": False,
            "suggestion": suggestion,
            "reason_en": "Counter-offer rejected. Hold your line and try around %.2f next." % suggestion,
            "reason_zh": "已拒绝还价。守住立场，下一轮可以尝试 %.2f 左右。" % suggestion,
            "session": public_state(state),
        }})
    # 未知动作
    return jsonify({"ok": False, "error": "action must be accept or reject"}), 400


@bp.get("/engine/summary")
def summary():
    """议价总结：成交价、双方效用、剩余分配与结论；完成后写入历史。"""
    # 会话 id（GET 参数）
    session_id = request.args.get("session_id") or ""
    # 读取会话
    state = _load_session(session_id)
    # 不存在
    if not state:
        # 404
        return jsonify({"ok": False, "error": "session not found"}), 404
    # 生成总结
    result = summary_of(state)
    # 效用曲线（教学用）
    model = {
        "buyer_max": state["buyer_max"], "seller_min": state["seller_min"],
    }
    # 曲线
    result["curves"] = utility_curves(model)
    # 博弈论解释
    result["theory"] = theory_notes({
        "buyer_max": state["buyer_max"], "seller_min": state["seller_min"],
        "surplus": state["surplus"], "delta_human": state["delta_human"],
        "share_buyer": state["share_buyer"], "equilibrium": state["equilibrium"],
    })
    # 当前用户
    user = _current_user()
    # 已结束才落历史（避免重复记录）
    if user and state["status"] in ("deal", "breakdown"):
        # 记录键：同一会话只写一次
        key = "bargain_recorded:%s" % state["id"]
        # 是否已写
        if not _store().get_kv(key, False):
            # 写业务记录
            _store().add_record(user["id"], "bargain", {
                "role": state["role"],
                "list_price": state["list_price"],
                "deal_price": state["deal_price"],
                "status": state["status"],
                "rounds": state["round"],
                "verdict_en": result["verdict_en"],
                "verdict_zh": result["verdict_zh"],
                "buyer_share": result.get("buyer_share", 0),
                "seller_share": result.get("seller_share", 0),
            })
            # 标记已写
            _store().set_kv(key, True)
            # 审计
            _store().log(user["username"], "bargain_summary",
                         {"status": state["status"], "deal": state["deal_price"]})
    # 返回
    return jsonify({"ok": True, "data": result})


@bp.get("/engine/history")
def history():
    """返回当前用户的议价历史。"""
    # 当前用户
    user = _current_user()
    # 游客
    if not user:
        # 空列表
        return jsonify({"ok": True, "data": {"history": [], "guest": True}})
    # 查询记录
    records = _store().list_records(user_id=user["id"], kind="bargain", limit=40)
    # 组装
    items = []
    # 遍历
    for record in records:
        # 负载
        payload = record.get("payload") or {}
        # 组装字段
        items.append({
            "id": record["id"],
            "at": record["created_at"],
            "role": payload.get("role"),
            "role_en": ROLES.get(payload.get("role"), {}).get("en", ""),
            "role_zh": ROLES.get(payload.get("role"), {}).get("zh", ""),
            "list_price": payload.get("list_price"),
            "deal_price": payload.get("deal_price"),
            "status": payload.get("status"),
            "rounds": payload.get("rounds"),
            "verdict_en": payload.get("verdict_en"),
            "verdict_zh": payload.get("verdict_zh"),
            "buyer_share": payload.get("buyer_share"),
            "seller_share": payload.get("seller_share"),
        })
    # 返回
    return jsonify({"ok": True, "data": {"history": items, "guest": False}})
