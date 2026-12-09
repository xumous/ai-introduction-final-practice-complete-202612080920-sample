# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 17「智能投顾理财助手」的业务算法与 HTTP 路由。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 风险测评：8 道单选题把年龄、投资期限、经验、亏损承受度、目标等主观信息量化成 0~100 的风险分数，
   再映射成保守 / 平衡 / 激进三种投资者画像与风险厌恶系数 λ；
2. Markowitz 均值-方差组合优化：在 5 类资产上求解
   max μᵀw - λ/2·wᵀΣw（约束 Σw=1、w≥0，用投影梯度上升实现），得到随风险厌恶变化的权重；
3. 协方差矩阵 + PCA：用 Jacobi 特征分解对 5×5 协方差矩阵做主成分分析，解释资产收益的共同风险因子；
4. 情感分析：内置 8 条宏观资讯标题，用词典 + 否定词 + 程度副词计算情感分，微调各资产的预期收益；
5. 线性回归投影：把 10 年定投的确定性复利序列做最小二乘拟合，给出趋势线、R² 与期末终值。

设计原则：
- 运行期完全离线：所有行情、资讯、协方差都是内置常量或固定种子生成；
- 每个数字都能解释：权重附带理由，情感附带命中词，投影附带 R²；
- 双语：所有文案成对给出 *_en / *_zh，前端按语言选择；
- 不构成投资建议：返回值里固定附带免责声明。
"""

# 标准库：math 用于开方 / 幂运算 / 相关系数换算。
import math  # 数学函数
# Flask：Blueprint 用于把路由挂到 /api 下；request / jsonify 处理请求与响应。
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 复用公共算法库：Jacobi 特征分解（PCA）、线性回归、R²、均值、标准差、点积。
from core.mini_ai import jacobi_eigen, linear_regression_fit, linear_regression_predict, r2_score, mean, std, \
    dot  # 数值算法
# 复用公共文本算法库：情感分析（正向 / 负向词典 + 否定词 + 程度副词）。
from core.ai_logic import sentiment_analyze  # 情感分析

# 蓝图对象：create_app 会把它注册到 /api 前缀下，因此真实路径是 /api/engine/...
bp = Blueprint("robo_advisor_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、资产宇宙：5 类资产（1 类现金 + 4 类风险资产）
# ---------------------------------------------------------------------------

# 每项资产都带：id（前后端主键）、双语名、年化预期收益 mu、年化波动率 sigma、颜色（图表用）、角色说明。
ASSETS = [  # 资产列表，顺序固定，前后端共用
    {
        "id": "cash",  # 资产 id
        "en": "Money market fund",  # 英文名
        "zh": "货币基金",  # 中文名
        "mu": 0.018,  # 年化预期收益 1.8%
        "sigma": 0.006,  # 年化波动率 0.6%
        "color": "#94a3b8",  # 图表颜色（中性灰蓝）
        "role_en": "Liquidity buffer and the funding leg of the portfolio",  # 英文角色
        "role_zh": "流动性缓冲，也是组合的资金池",  # 中文角色
    },
    {
        "id": "bond",  # 债券
        "en": "Bonds (rates + credit)",  # 英文名
        "zh": "债券（利率债 + 信用债）",  # 中文名
        "mu": 0.034,  # 年化预期收益 3.4%
        "sigma": 0.045,  # 年化波动率 4.5%
        "color": "#3b82f6",  # 蓝色
        "role_en": "Defensive sleeve: low correlation with equity, steady coupon",  # 英文角色
        "role_zh": "防御仓位：与股票相关性低，票息稳定",  # 中文角色
    },
    {
        "id": "csi300",  # 沪深300
        "en": "CSI 300 A-shares",  # 英文名
        "zh": "沪深300",  # 中文名
        "mu": 0.086,  # 年化预期收益 8.6%
        "sigma": 0.215,  # 年化波动率 21.5%
        "color": "#059669",  # 绿色（项目主色）
        "role_en": "Growth engine: domestic equity beta and dividend yield",  # 英文角色
        "role_zh": "增长引擎：国内股票贝塔与股息收益",  # 中文角色
    },
    {
        "id": "global",  # 海外股票
        "en": "Global equity",  # 英文名
        "zh": "海外股票",  # 中文名
        "mu": 0.078,  # 年化预期收益 7.8%
        "sigma": 0.175,  # 年化波动率 17.5%
        "color": "#8b5cf6",  # 紫色
        "role_en": "Diversifier: different currency and business cycle",  # 英文角色
        "role_zh": "分散器：不同的货币与商业周期",  # 中文角色
    },
    {
        "id": "gold",  # 黄金
        "en": "Gold",  # 英文名
        "zh": "黄金",  # 中文名
        "mu": 0.052,  # 年化预期收益 5.2%
        "sigma": 0.145,  # 年化波动率 14.5%
        "color": "#f59e0b",  # 金色
        "role_en": "Inflation and geopolitics hedge",  # 英文角色
        "role_zh": "对冲通胀与地缘政治风险",  # 中文角色
    },
]  # 资产列表结束

# 资产 id -> 资产字典，便于按 id 取值。
ASSET_MAP = {item["id"]: item for item in ASSETS}  # 建索引

# 相关系数矩阵（上三角），数值来自长期资产配置经验，固定写死保证离线可复现。
CORRELATIONS = {  # 字典：(i,j) -> 相关系数
    ("cash", "bond"): 0.25,  # 现金与债券弱正相关
    ("cash", "csi300"): 0.02,  # 现金与股票几乎无关
    ("cash", "global"): 0.00,  # 现金与海外股票无关
    ("cash", "gold"): 0.05,  # 现金与黄金弱正相关
    ("bond", "csi300"): -0.08,  # 债券与股票轻微负相关（避险）
    ("bond", "global"): 0.10,  # 债券与海外股票弱正相关
    ("bond", "gold"): 0.16,  # 债券与黄金弱正相关
    ("csi300", "global"): 0.55,  # 两国股票共享全球风险因子
    ("csi300", "gold"): 0.04,  # 股票与黄金几乎无关
    ("global", "gold"): 0.10,  # 海外股票与黄金弱正相关
}  # 相关系数结束


def _corr(a, b):  # 查询相关系数（对称）
    """返回两个资产 id 的相关系数；同资产返回 1，未定义返回 0。"""
    if a == b:  # 同一资产
        return 1.0  # 自相关为 1
    return CORRELATIONS.get((a, b), CORRELATIONS.get((b, a), 0.0))  # 上三角查两次，兜底 0


def covariance_matrix():  # 构造 5×5 协方差矩阵
    """返回协方差矩阵 Σ，其中 Σij = ρij·σi·σj；这是 Markowitz 模型的核心输入。"""
    n = len(ASSETS)  # 资产数量
    matrix = [[0.0] * n for _ in range(n)]  # 初始化为零矩阵
    for i in range(n):  # 遍历行
        for j in range(n):  # 遍历列
            si = ASSETS[i]["sigma"]  # 第 i 个资产的波动率
            sj = ASSETS[j]["sigma"]  # 第 j 个资产的波动率
            matrix[i][j] = _corr(ASSETS[i]["id"], ASSETS[j]["id"]) * si * sj  # 相关系数 × 两个标准差
    return matrix  # 返回协方差矩阵


COV = covariance_matrix()  # 模块加载时计算一次（常量）


def _mu_vector(adjustments=None):  # 组装预期收益向量
    """返回 5 个资产的年化预期收益；adjustments 为 id -> 收益增量（情感微调）。"""
    adjusts = adjustments or {}  # 允许不传
    return [ASSET_MAP[a["id"]]["mu"] + float(adjusts.get(a["id"], 0.0)) for a in ASSETS]  # 逐资产相加


# ---------------------------------------------------------------------------
# 二、风险测评：8 道题 -> 风险分数 -> 画像 -> 风险厌恶系数
# ---------------------------------------------------------------------------

# 每道题包含双语题干、4 个双语选项，以及每个选项的“风险分”（1 = 最保守，4 = 最激进）。
QUESTIONS = [  # 题库
    {
        "id": "age",  # 题目 id
        "en": "Which age band are you in?",  # 英文题干
        "zh": "你处于哪个年龄段？",  # 中文题干
        "options": [  # 选项列表
            {"en": "Under 30", "zh": "30 岁以下", "value": 4},  # 越年轻，可承受风险越高
            {"en": "30 – 45", "zh": "30 – 45 岁", "value": 3},  # 次高
            {"en": "45 – 55", "zh": "45 – 55 岁", "value": 2},  # 偏低
            {"en": "Over 55", "zh": "55 岁以上", "value": 1},  # 最低
        ],
    },
    {
        "id": "horizon",  # 投资期限
        "en": "How long can you leave this money invested?",  # 题干
        "zh": "这笔资金可以投资多久？",  # 中文题干
        "options": [
            {"en": "Less than 1 year", "zh": "不到 1 年", "value": 1},  # 短期资金不能承担波动
            {"en": "1 – 3 years", "zh": "1 – 3 年", "value": 2},  # 中期
            {"en": "3 – 5 years", "zh": "3 – 5 年", "value": 3},  # 长期
            {"en": "More than 5 years", "zh": "5 年以上", "value": 4},  # 超长期，可承担更多波动
        ],
    },
    {
        "id": "experience",  # 投资经验
        "en": "What is your investing experience?",  # 题干
        "zh": "你的投资经验如何？",  # 中文题干
        "options": [
            {"en": "None, mostly savings deposits", "zh": "几乎没有，只存过定期", "value": 1},  # 无经验
            {"en": "Funds or wealth products", "zh": "买过基金 / 理财", "value": 2},  # 初级
            {"en": "Stocks and ETFs", "zh": "做过股票 / ETF", "value": 3},  # 中级
            {"en": "Derivatives or margin trading", "zh": "做过期货 / 融资融券", "value": 4},  # 高级
        ],
    },
    {
        "id": "drawdown",  # 亏损承受
        "en": "What is the largest temporary loss you could tolerate?",  # 题干
        "zh": "你能承受的最大账面亏损是多少？",  # 中文题干
        "options": [
            {"en": "About 5%", "zh": "约 5%", "value": 1},  # 极低
            {"en": "About 10%", "zh": "约 10%", "value": 2},  # 低
            {"en": "About 20%", "zh": "约 20%", "value": 3},  # 中
            {"en": "30% or more", "zh": "30% 以上", "value": 4},  # 高
        ],
    },
    {
        "id": "goal",  # 投资目标
        "en": "What is your primary goal?",  # 题干
        "zh": "你的首要投资目标是什么？",  # 中文题干
        "options": [
            {"en": "Preserve capital", "zh": "保住本金", "value": 1},  # 保本
            {"en": "Beat inflation steadily", "zh": "稳健跑赢通胀", "value": 2},  # 稳健
            {"en": "Balanced growth", "zh": "平衡增长", "value": 3},  # 平衡
            {"en": "Maximise long-term growth", "zh": "追求长期高增长", "value": 4},  # 进取
        ],
    },
    {
        "id": "income",  # 收入稳定性
        "en": "How stable is your income?",  # 题干
        "zh": "你的收入稳定性如何？",  # 中文题干
        "options": [
            {"en": "Irregular / freelance", "zh": "不稳定 / 自由职业", "value": 1},  # 不稳定
            {"en": "Somewhat stable", "zh": "比较稳定", "value": 2},  # 一般
            {"en": "Stable salary", "zh": "稳定工资", "value": 3},  # 稳定
            {"en": "Stable salary plus assets", "zh": "稳定工资 + 资产性收入", "value": 4},  # 很稳定
        ],
    },
    {
        "id": "reaction",  # 下跌反应
        "en": "Your portfolio drops 15% in a month. What do you do?",  # 题干
        "zh": "组合一个月下跌 15%，你会怎么做？",  # 中文题干
        "options": [
            {"en": "Sell everything", "zh": "全部卖出", "value": 1},  # 恐慌
            {"en": "Sell part of it", "zh": "卖出一部分", "value": 2},  # 减仓
            {"en": "Hold and wait", "zh": "持有等待", "value": 3},  # 持有
            {"en": "Buy more", "zh": "继续加仓", "value": 4},  # 逆势加仓
        ],
    },
    {
        "id": "liquidity",  # 流动性需求
        "en": "How much of this money might you need within 2 years?",  # 题干
        "zh": "两年内你可能需要用掉这笔钱的多少？",  # 中文题干
        "options": [
            {"en": "More than 50%", "zh": "超过 50%", "value": 1},  # 需要保留大量现金
            {"en": "25% – 50%", "zh": "25% – 50%", "value": 2},  # 中等
            {"en": "10% – 25%", "zh": "10% – 25%", "value": 3},  # 较少
            {"en": "Less than 10%", "zh": "不到 10%", "value": 4},  # 几乎不需要
        ],
    },
]  # 题库结束


def compute_profile(answers):  # 计算风险画像
    """输入 8 个选项下标（0~3），返回风险分数、画像、λ 与目标波动率。

    分数公式：raw = Σvalue（8~32），score = (raw-8)/(32-8)×100，线性映射到 0~100。
    这样每道题的权重相同，且结果对用户可解释。
    """
    values = []  # 每个选项的风险分
    for i, question in enumerate(QUESTIONS):  # 遍历 8 道题
        index = answers[i] if i < len(answers) else 1  # 取用户选择，缺省选第 2 项
        index = max(0, min(len(question["options"]) - 1, int(index)))  # 夹取到合法范围
        values.append(question["options"][index]["value"])  # 记录风险分
    raw = sum(values)  # 原始总分 8~32
    score = round((raw - 8) / 24.0 * 100.0, 1)  # 线性映射到 0~100
    if score < 34:  # 低风险
        key, profile_en, profile_zh = "conservative", "Conservative", "保守型"  # 画像
        target_vol = 0.06  # 风险预算：年化波动约 6%
    elif score < 67:  # 中等风险
        key, profile_en, profile_zh = "balanced", "Balanced", "平衡型"  # 画像
        target_vol = 0.085  # 风险预算：年化波动约 8.5%
    else:  # 高风险
        key, profile_en, profile_zh = "aggressive", "Aggressive", "激进型"  # 画像
        target_vol = 0.115  # 风险预算：年化波动约 11.5%
    # λ 与风险分数反向：分数越高越能承担风险，λ 越小，越愿意买风险资产。
    lam = round(9.0 - score / 100.0 * 7.5, 2)  # 9.0（保守）→ 1.5（激进）
    traits = build_traits(answers, values)  # 生成 3 条画像特征
    explain_en = ("Your risk score is %.1f/100, which maps to a %s profile with risk aversion λ=%.2f. "
                  "The optimiser aims at a risk budget of about %.1f%% annualised volatility."
                  % (score, profile_en.lower(), lam, target_vol * 100))  # 英文解释
    explain_zh = ("你的风险分数是 %.1f/100，对应%s画像，风险厌恶系数 λ=%.2f。"
                  "优化器把你的风险预算控制在年化波动约 %.1f%%。" % (score, profile_zh, lam, target_vol * 100))  # 中文解释
    return {  # 返回画像字典
        "score": score,  # 风险分数
        "raw": raw,  # 原始总分
        "profile": key,  # 画像标识
        "profile_en": profile_en,  # 英文画像名
        "profile_zh": profile_zh,  # 中文画像名
        "risk_aversion": lam,  # λ
        "target_volatility": target_vol,  # 目标波动率
        "answers": [int(a) if isinstance(a, int) else 1 for a in answers][:8],  # 回显答案
        "values": values,  # 每题风险分
        "traits": traits,  # 画像特征
        "explain_en": explain_en,  # 英文解释
        "explain_zh": explain_zh,  # 中文解释
    }  # 返回结束


def build_traits(answers, values):  # 生成画像特征
    """把关键答案翻译成 3 条人类可读的双语特征，用于结果页展示。"""
    a = list(answers) + [1] * 8  # 补足 8 位，避免越界
    traits = []  # 结果列表
    horizon = ["less than 1 year", "1–3 years", "3–5 years", "more than 5 years"][max(0, min(3, int(a[1])))]  # 期限英文
    horizon_zh = ["不到 1 年", "1–3 年", "3–5 年", "5 年以上"][max(0, min(3, int(a[1])))]  # 期限中文
    traits.append({"en": "Investment horizon: " + horizon, "zh": "投资期限：" + horizon_zh})  # 第一条
    drawdown = ["5%", "10%", "20%", "30%+"][max(0, min(3, int(a[3])))]  # 亏损承受
    traits.append({"en": "Drawdown tolerance: about " + drawdown, "zh": "亏损承受：约 " + drawdown})  # 第二条
    if values[2] <= 1:  # 经验不足
        traits.append({"en": "Experience is thin, so the plan stays simple and diversified.",
                       "zh": "经验较少，方案保持简单分散。"})  # 提示
    elif values[2] >= 3:  # 经验丰富
        traits.append({"en": "You have traded before, so a wider equity sleeve is acceptable.",
                       "zh": "你有交易经验，可以接受更高的权益仓位。"})  # 提示
    else:  # 中等
        traits.append({"en": "Moderate experience: the plan avoids leverage and concentrated bets.",
                       "zh": "经验中等：方案不使用杠杆、不押注单一资产。"})  # 提示
    return traits  # 返回


# ---------------------------------------------------------------------------
# 三、宏观资讯与情感分析：对预期收益做微调
# ---------------------------------------------------------------------------

# 每条资讯带双语标题、日期、命中的资产与影响系数（情感分 × 系数 = 该资产的收益调整）。
HEADLINES = [  # 内置资讯（固定，不联网）
    {
        "id": "h1",  # 资讯 id
        "date": "2026-11-03",  # 日期
        "en": "Central bank cuts the reserve requirement ratio by 50bp to support credit growth",  # 英文标题
        "zh": "央行降准 50 个基点，支持信贷增长",  # 中文标题
        "impact": {"csi300": 0.004, "bond": 0.002, "global": 0.001},  # 利好股票与债券
    },
    {
        "id": "h2",  # 资讯 id
        "date": "2026-11-08",  # 日期
        "en": "Global equity selloff deepens as volatility spikes across markets",  # 英文标题
        "zh": "全球股市抛售加剧，市场波动率飙升",  # 中文标题
        "impact": {"global": -0.006, "csi300": -0.003},  # 利空股票
    },
    {
        "id": "h3",  # 资讯 id
        "date": "2026-11-12",  # 日期
        "en": "Gold hits a record high on strong safe-haven demand",  # 英文标题
        "zh": "避险需求强劲，黄金创历史新高",  # 中文标题
        "impact": {"gold": 0.005},  # 利好黄金
    },
    {
        "id": "h4",  # 资讯 id
        "date": "2026-11-16",  # 日期
        "en": "Inflation surprise forces regulators to keep interest rates higher for longer",  # 英文标题
        "zh": "通胀超预期，监管层不得不更久维持高利率",  # 中文标题
        "impact": {"bond": -0.004, "csi300": -0.002, "gold": 0.001},  # 利空债券
    },
    {
        "id": "h5",  # 资讯 id
        "date": "2026-11-20",  # 日期
        "en": "Chip export controls tighten and technology shares slide",  # 英文标题
        "zh": "芯片出口管制收紧，科技股下滑",  # 中文标题
        "impact": {"global": -0.004, "csi300": -0.002},  # 利空科技
    },
    {
        "id": "h6",  # 资讯 id
        "date": "2026-11-24",  # 日期
        "en": "Domestic consumption rebounds strongly in the third quarter",  # 英文标题
        "zh": "三季度国内消费强劲反弹",  # 中文标题
        "impact": {"csi300": 0.005},  # 利好消费
    },
    {
        "id": "h7",  # 资讯 id
        "date": "2026-11-28",  # 日期
        "en": "Default risk rises among small bond issuers, credit spreads widen",  # 英文标题
        "zh": "中小发债主体违约风险上升，信用利差走阔",  # 中文标题
        "impact": {"bond": -0.003},  # 利空信用债
    },
    {
        "id": "h8",  # 资讯 id
        "date": "2026-12-02",  # 日期
        "en": "A weaker dollar sends fresh inflows into emerging markets",  # 英文标题
        "zh": "美元走弱，新兴市场迎来资金流入",  # 中文标题
        "impact": {"csi300": 0.003, "global": 0.002, "gold": 0.001},  # 利好风险资产
    },
]  # 资讯列表结束


def analyse_headlines():  # 对全部资讯做情感分析
    """返回资讯情感列表与“资产 -> 预期收益调整”字典。"""
    items = []  # 结果列表
    adjustments = {a["id"]: 0.0 for a in ASSETS}  # 每个资产的收益调整初值 0
    for news in HEADLINES:  # 遍历资讯
        senti = sentiment_analyze(news["en"] + " " + news["zh"])  # 中英一起分析，提高词典命中率
        hits = [h["word"] for h in senti["hits"]]  # 命中的情感词
        contribution = {}  # 本条资讯对各资产的影响
        for asset_id, coef in news["impact"].items():  # 遍历影响系数
            delta = senti["score"] * coef  # 情感分 × 系数
            adjustments[asset_id] += delta  # 累加到该资产
            contribution[asset_id] = round(delta, 4)  # 记录单条贡献
        items.append({  # 组装一条资讯
            "id": news["id"],  # id
            "date": news["date"],  # 日期
            "title_en": news["en"],  # 英文标题
            "title_zh": news["zh"],  # 中文标题
            "score": senti["score"],  # 情感分 -1~1
            "label": senti["label"],  # positive / neutral / negative
            "hits": hits[:6],  # 命中的情感词（最多 6 个）
            "impact": contribution,  # 影响的资产与幅度
        })  # 结束
    # 总调整做了上限保护：情感只是“微调”，不能取代长期预期收益。
    capped = {k: round(max(-0.012, min(0.012, v)), 5) for k, v in adjustments.items()}  # 夹取到 ±1.2%
    return items, capped  # 返回资讯与调整


HEADLINE_ITEMS, HEADLINE_ADJUST = analyse_headlines()  # 模块加载时计算一次

# ---------------------------------------------------------------------------
# 四、Markowitz 优化 + 两基金分离
# ---------------------------------------------------------------------------

# 风险资产在 ASSETS 中的下标（现金是资金池，不参与均值-方差求解）。
RISKY_IDS = ["bond", "csi300", "global", "gold"]  # 4 类风险资产
RISKY_INDEX = [i for i, a in enumerate(ASSETS) if a["id"] in RISKY_IDS]  # 在全局矩阵中的下标


def _sub_cov(indices):  # 抽取子协方差矩阵
    """从 5×5 协方差矩阵中取出指定下标的子矩阵。"""
    return [[COV[i][j] for j in indices] for i in indices]  # 双重列表推导


def _project_budget(vec):  # 投影到“权重和为 1 且非负”的可行域
    """把任意向量投影成合法权重：负数截断为 0，再归一化到总和 1。"""
    clipped = [max(0.0, v) for v in vec]  # 不允许做空
    total = sum(clipped)  # 求和
    if total <= 1e-12:  # 全为 0（极端情况）
        return [1.0 / len(vec)] * len(vec)  # 退化为等权
    return [v / total for v in clipped]  # 归一化


def _portfolio_stats(weights, mu, cov):  # 计算组合收益 / 方差
    """返回 (预期收益, 方差, 波动率)。"""
    ret = sum(weights[i] * mu[i] for i in range(len(mu)))  # μᵀw
    var = sum(weights[i] * weights[j] * cov[i][j]  # wᵀΣw
              for i in range(len(mu)) for j in range(len(mu)))  # 双重求和
    return ret, var, math.sqrt(max(var, 1e-12))  # 返回


def solve_mean_variance(mu, cov, lam, steps=900):  # 求解带预算约束的 Markowitz 模型
    """用投影梯度上升求解 max μᵀw - λ/2·wᵀΣw，约束 Σw=1、w≥0。

    为什么不用解析解：加入“不做空 + 权重和为 1”的约束后没有闭式解，
    投影梯度法（每一步沿梯度方向走一小步，再投影回可行域）实现简单且结果稳定，
    每次迭代都能对应教材里的公式 μ - λΣw。
    """
    n = len(mu)  # 资产数量
    w = [1.0 / n] * n  # 从等权开始
    max_diag = max(cov[i][i] for i in range(n))  # 协方差矩阵最大对角元
    lr = 1.0 / (lam * max_diag + 1e-6)  # 步长按 λ 与风险尺度自适应，保证不发散
    best_w = list(w)  # 记录历史最优
    best_obj = _objective(w, mu, cov, lam)  # 初始目标值
    for _ in range(steps):  # 迭代
        grad = [mu[i] - lam * sum(cov[i][j] * w[j] for j in range(n)) for i in range(n)]  # 目标函数梯度 μ - λΣw
        w = _project_budget([w[i] + lr * grad[i] for i in range(n)])  # 梯度上升一步后投影
        obj = _objective(w, mu, cov, lam)  # 计算新目标值
        if obj > best_obj:  # 更优则记住
            best_obj = obj  # 更新最优目标
            best_w = list(w)  # 更新最优权重
    return best_w, best_obj  # 返回权重与目标值


def _objective(weights, mu, cov, lam):  # 均值-方差目标函数
    """返回 μᵀw - λ/2·wᵀΣw（越大越好）。"""
    ret, var, _ = _portfolio_stats(weights, mu, cov)  # 收益与方差
    return ret - 0.5 * lam * var  # 目标值


def optimize_weights(profile, use_sentiment=True):  # 求解最优权重
    """返回 5 个资产的权重、组合指标与中间量。

    步骤：
    1. 若开启情感微调，把资讯情感加到各资产预期收益上；
    2. 在 5 类资产上（含货币基金）解带预算约束的 Markowitz 模型，
       高 λ（保守）会自动偏向低波动资产，低 λ（激进）会自动偏向高收益资产；
    3. 用完整协方差矩阵计算组合收益、波动、夏普与 VaR。
    """
    adjustments = HEADLINE_ADJUST if use_sentiment else {}  # 是否使用情感微调
    mu5 = _mu_vector(adjustments)  # 5 维预期收益
    lam = float(profile["risk_aversion"])  # 风险厌恶系数 λ
    weights_vec, _obj = solve_mean_variance(mu5, COV, lam)  # 求解最优权重
    weights = {a["id"]: round(weights_vec[i], 4) for i, a in enumerate(ASSETS)}  # 转成 id -> 权重
    # 四舍五入可能让总和偏离 1，做一次误差修正（把差额塞进货币基金）。
    diff = round(1.0 - sum(weights.values()), 4)  # 计算误差
    weights["cash"] = round(weights["cash"] + diff, 4)  # 修正现金权重
    ret, var, vol = _portfolio_stats(weights_vec, mu5, COV)  # 组合收益 / 方差 / 波动
    sharpe = (ret - 0.02) / vol if vol > 0 else 0.0  # 夏普比率（无风险 2%）
    var95 = 1.645 * vol  # 95% 单年 VaR（正态近似）
    risky_share = 1.0 - weights["cash"]  # 风险仓位比例
    risky_vec = [weights_vec[i] for i in RISKY_INDEX]  # 风险资产内部权重
    risky_sum = sum(risky_vec) or 1.0  # 归一化因子
    risky_vol = math.sqrt(max(sum((risky_vec[i] / risky_sum) * (risky_vec[j] / risky_sum) * _sub_cov(RISKY_INDEX)[i][j]
                                  for i in range(4) for j in range(4)), 1e-12))  # 风险资产自身的波动率
    return {  # 返回中间结果
        "weights": weights,  # 5 个权重
        "mu5": mu5,  # 调整后的预期收益
        "ret": ret,  # 组合收益
        "vol": vol,  # 组合波动
        "sharpe": sharpe,  # 夏普
        "var95": var95,  # 风险价值
        "risky_share": risky_share,  # 风险仓位比例
        "risky_vol": risky_vol,  # 风险资产内部波动
        "w_risky": risky_vec,  # 风险资产权重
    }  # 返回结束


def efficient_frontier(points=32):  # 扫描 λ 生成有效前沿
    """扫描 λ∈[0.4, 20]，返回 (风险, 收益) 散点。

    每个 λ 对应一个带预算约束的均值-方差最优组合；把所有点连起来就是有效前沿。
    λ 越大越保守（低风险低收益），λ 越小越激进（高风险高收益）。
    """
    grid = []  # 结果
    mu5 = _mu_vector({})  # 用基础预期收益
    for k in range(points):  # 遍历点数
        # 用等比间隔，让低 λ（高收益端）与高 λ（低风险端）都有足够采样。
        lam = 0.4 * (20.0 / 0.4) ** (k / float(max(1, points - 1)))  # 从 0.4 到 20 的等比数列
        w, _obj = solve_mean_variance(mu5, COV, lam, steps=700)  # 求解该 λ 下的最优组合
        ret, _var, vol = _portfolio_stats(w, mu5, COV)  # 组合收益与波动
        grid.append({  # 记录一个点
            "lambda": round(lam, 2),  # λ
            "risk": round(vol, 4),  # 风险（年化波动）
            "return": round(ret, 4),  # 收益
        })  # 结束
    grid.sort(key=lambda p: p["risk"])  # 按风险升序，方便连线
    return grid  # 返回


def pca_factors():  # 协方差矩阵 PCA
    """对 5×5 协方差矩阵做特征分解，返回前两个主成分的解释方差与载荷。"""
    values, vectors = jacobi_eigen(COV)  # Jacobi 旋转求特征值 / 特征向量
    total = sum(max(0.0, v) for v in values) or 1.0  # 特征值总和（解释方差分母）
    ratios = [round(max(0.0, v) / total, 4) for v in values]  # 每个主成分的解释比例
    loadings = []  # 载荷表
    for i, asset in enumerate(ASSETS):  # 遍历资产
        loadings.append({  # 组装载荷
            "id": asset["id"],  # 资产 id
            "en": asset["en"],  # 英文名
            "zh": asset["zh"],  # 中文名
            "pc1": round(vectors[0][i], 3),  # 第一主成分载荷
            "pc2": round(vectors[1][i], 3),  # 第二主成分载荷
        })  # 结束
    return {  # 返回
        "explained_ratio": ratios[:3],  # 前三个主成分的解释比例
        "eigenvalues": [round(v, 5) for v in values[:5]],  # 特征值
        "loadings": loadings,  # 载荷
        "pc1_en": "Market beta factor",  # 第一主成分的业务解释
        "pc1_zh": "市场贝塔因子",  # 中文解释
        "pc2_en": "Rates versus commodity factor",  # 第二主成分
        "pc2_zh": "利率与商品的相对因子",  # 中文解释
    }  # 返回结束


# ---------------------------------------------------------------------------
# 五、10 年定投投影（确定性复利 + 线性回归趋势）
# ---------------------------------------------------------------------------

def build_projection(expected_return, monthly, years, volatility=0.0):  # 构造定投投影
    """返回逐年的投入 / 市值 / 回归趋势，以及期末终值与回归 R²。

    这里的“投影”是确定性复利：value_t = value_{t-1}×(1+r_m) + monthly，
    再用最小二乘对 (月, 市值) 做线性回归，给出趋势线与 R²，用于说明增长是否近似线性。
    """
    months = int(max(5, min(20, years))) * 12  # 总月数（5~20 年）
    rm = (1.0 + expected_return) ** (1.0 / 12.0) - 1.0  # 由年化收益换算月收益
    value = 0.0  # 当前市值
    invested = 0.0  # 累计投入
    series = []  # 年度采样点
    xs, ys = [], []  # 回归用的 (月, 市值)
    for m in range(0, months + 1):  # 逐月迭代
        if m > 0:  # 第一个月还没投入
            value = value * (1.0 + rm) + monthly  # 复利 + 当月定投
            invested += monthly  # 累计投入
        xs.append([float(m)])  # 回归自变量：月份
        ys.append(value)  # 回归因变量：市值
        if m % 12 == 0:  # 每年采样一次
            series.append({  # 记录年度点
                "year": m // 12,  # 年序号
                "invested": round(invested, 2),  # 累计投入
                "value": round(value, 2),  # 市值
            })  # 结束
    model = linear_regression_fit(xs, ys)  # 最小二乘拟合市值趋势
    fitted = [linear_regression_predict(model, x) for x in xs]  # 训练集拟合值
    r2 = r2_score(ys, fitted)  # 拟合优度
    trend = [round(linear_regression_predict(model, [float(y * 12)]), 2) for y in range(len(series))]  # 每年的趋势值
    for point, trend_value in zip(series, trend):  # 把趋势写回年度点
        point["trend"] = trend_value  # 趋势值
    end_value = series[-1]["value"] if series else 0.0  # 期末市值
    total_invested = series[-1]["invested"] if series else 0.0  # 累计投入
    gain = end_value - total_invested  # 累计收益
    cagr = ((end_value / total_invested) ** (1.0 / years) - 1.0) if total_invested > 0 and years > 0 else 0.0  # 投入资金的年化
    return {  # 返回
        "series": series,  # 年度序列
        "metrics": {  # 指标
            "end_value": round(end_value, 2),  # 期末市值
            "invested": round(total_invested, 2),  # 累计投入
            "gain": round(gain, 2),  # 收益
            "cagr": round(cagr, 4),  # 年化收益
            "regression_r2": round(r2, 4),  # 线性回归 R²
            "slope": round(model["w"][0], 2) if model["w"] else 0.0,  # 每月增长斜率
            "volatility": round(volatility, 4),  # 组合波动率（用于提示风险）
        },  # 指标结束
    }  # 返回结束


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------

def _store():  # 取共享数据仓库
    """从 Flask app 扩展中取出 Store 实例。"""
    return current_app.extensions["store"]  # 返回仓库


def _current_user():  # 解析当前用户（可为 None）
    """游客也能体验测评，但历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读取 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _parse_answers(payload, default=None):  # 解析并校验答案
    """把请求里的 answers 转成 8 个 0~3 的整数；非法时用默认值。"""
    base = default or [1, 2, 2, 2, 2, 2, 2, 2]  # 默认“中等风险”答案
    raw = payload.get("answers") if isinstance(payload, dict) else None  # 取字段
    if not isinstance(raw, list) or not raw:  # 不是列表
        return list(base)  # 返回默认
    out = []  # 结果
    for i in range(8):  # 固定 8 题
        try:  # 容错转换
            value = int(raw[i]) if i < len(raw) else base[i]  # 取第 i 个答案
        except (TypeError, ValueError):  # 非数字
            value = base[i]  # 用默认值
        out.append(max(0, min(3, value)))  # 夹取到 0~3
    return out  # 返回


@bp.get("/engine/questions")  # 风险测评题库
def questions():  # 视图函数
    """返回 8 道双语题目，供前端测评向导渲染。"""
    return jsonify({"ok": True, "data": {"questions": QUESTIONS, "count": len(QUESTIONS)}})  # 直接返回题库


@bp.post("/engine/profile")  # 计算风险画像
def profile():  # 视图函数
    """POST {answers:[...]} -> 风险分数、画像、λ、目标波动率。"""
    payload = request.get_json(silent=True) or {}  # 宽容解析 JSON
    answers = _parse_answers(payload)  # 校验答案
    result = compute_profile(answers)  # 计算画像
    user = _current_user()  # 当前用户
    if user:  # 登录用户写审计
        _store().log(user["username"], "robo_assess", {"score": result["score"], "profile": result["profile"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/optimize")  # 生成配置方案
def optimize():  # 视图函数
    """POST {answers, monthly, years, sentiment} -> 权重、理由、前沿点、投影、PCA。"""
    payload = request.get_json(silent=True) or {}  # 解析请求体
    answers = _parse_answers(payload)  # 答案
    profile_data = compute_profile(answers)  # 画像
    try:  # 金额与年限容错
        monthly = float(payload.get("monthly", 2000))  # 每月定投金额
    except (TypeError, ValueError):  # 非数字
        monthly = 2000.0  # 默认 2000
    monthly = max(0.0, min(100000.0, monthly))  # 夹取 0~10 万
    try:  # 年限容错
        years = int(payload.get("years", 10))  # 投资年限
    except (TypeError, ValueError):  # 非数字
        years = 10  # 默认 10 年
    years = max(5, min(20, years))  # 夹取 5~20 年
    use_sentiment = bool(payload.get("sentiment", True))  # 是否启用资讯情感微调
    solved = optimize_weights(profile_data, use_sentiment)  # 求最优权重
    projection = build_projection(solved["ret"], monthly, years, solved["vol"])  # 定投投影
    assets = []  # 资产明细
    total_monthly = monthly  # 每月总投入
    for i, asset in enumerate(ASSETS):  # 遍历资产
        weight = solved["weights"][asset["id"]]  # 该资产权重
        delta = solved["mu5"][i] - asset["mu"] if use_sentiment else 0.0  # 情感带来的收益调整
        assets.append({  # 组装一行
            "id": asset["id"],  # id
            "en": asset["en"],  # 英文名
            "zh": asset["zh"],  # 中文名
            "color": asset["color"],  # 颜色
            "weight": round(weight, 4),  # 权重
            "amount": round(total_monthly * weight, 2),  # 每月投入金额
            "mu": asset["mu"],  # 基础预期收益
            "mu_adjusted": round(solved["mu5"][i], 4),  # 调整后收益
            "sigma": asset["sigma"],  # 波动率
            "sentiment_delta": round(delta, 5),  # 情感增量
            "reason_en": asset_reason(asset, weight, delta, profile_data),  # 英文理由
            "reason_zh": asset_reason_zh(asset, weight, delta, profile_data),  # 中文理由
        })  # 结束
    pca = pca_factors()  # PCA 因子
    portfolio = {  # 组合指标
        "expected_return": round(solved["ret"], 4),  # 预期年化收益
        "volatility": round(solved["vol"], 4),  # 年化波动
        "sharpe": round(solved["sharpe"], 3),  # 夏普比率
        "var95": round(solved["var95"], 4),  # 95% VaR
        "risky_share": round(solved["risky_share"], 4),  # 风险仓位
        "cash_share": round(solved["weights"]["cash"], 4),  # 现金仓位
        "risky_vol": round(solved["risky_vol"], 4),  # 风险资产内部波动
    }  # 结束
    summary_en = ("A %s portfolio with %.1f%% expected return and %.1f%% volatility. "
                  "Risky assets take %.0f%% of the money; the rest stays in the money-market fund."
                  % (profile_data["profile_en"], solved["ret"] * 100, solved["vol"] * 100,
                     solved["risky_share"] * 100))  # 英文摘要
    summary_zh = ("%s组合：预期年化收益 %.1f%%，年化波动 %.1f%%。风险资产占 %.0f%%，其余留在货币基金。"
                  % (profile_data["profile_zh"], solved["ret"] * 100, solved["vol"] * 100,
                     solved["risky_share"] * 100))  # 中文摘要
    result = {  # 组装完整结果
        "profile": profile_data,  # 画像
        "inputs": {"monthly": monthly, "years": years, "sentiment": use_sentiment},  # 输入回显
        "assets": assets,  # 资产明细
        "portfolio": portfolio,  # 组合指标
        "frontier_point": {"risk": round(solved["vol"], 4), "return": round(solved["ret"], 4)},  # 当前点在“风险-收益”图上的坐标
        "projection": projection,  # 投影
        "pca": pca,  # PCA
        "headlines": HEADLINE_ITEMS if use_sentiment else [],  # 资讯情感
        "summary_en": summary_en,  # 英文摘要
        "summary_zh": summary_zh,  # 中文摘要
        "disclaimer_en": "Simulation for coursework only. Past or simulated returns do not predict future results. This is not investment advice.",
        # 英文免责声明
        "disclaimer_zh": "本项目仅用于课程演示与模拟计算，历史或模拟收益不代表未来表现，不构成任何投资建议。",  # 中文免责声明
    }  # 结果结束
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "robo_plan", {  # 写业务记录
            "score": profile_data["score"],  # 风险分数
            "profile": profile_data["profile"],  # 画像
            "summary_en": summary_en,  # 摘要
            "summary_zh": summary_zh,  # 中文摘要
            "weights": {a["id"]: a["weight"] for a in assets},  # 权重快照
            "expected_return": portfolio["expected_return"],  # 预期收益
            "volatility": portfolio["volatility"],  # 波动率
            "monthly": monthly,  # 定投金额
            "years": years,  # 年限
        })  # 记录结束
        _store().log(user["username"], "robo_optimize",
                     {"profile": profile_data["profile"], "ret": portfolio["expected_return"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


def asset_reason(asset, weight, delta, profile_data):  # 生成英文配置理由
    """根据资产角色、权重与情感增量写一句可解释的理由。"""
    if weight <= 0.0005:  # 权重几乎为 0
        return "Cut by the optimiser: at λ=%.2f its risk-adjusted contribution is below the alternatives." % \
            profile_data["risk_aversion"]  # 英文
    head = "%s is %.1f%% of the plan. %s." % (asset["en"], weight * 100, asset["role_en"])  # 角色说明
    tail = ""  # 情感说明
    if abs(delta) >= 0.0005:  # 情感影响显著
        tail = " News sentiment shifts its expected return by %+.2f percentage points." % (delta * 100)  # 英文
    return head + tail  # 拼接


def asset_reason_zh(asset, weight, delta, profile_data):  # 生成中文配置理由
    """与英文版一一对应。"""
    if weight <= 0.0005:  # 权重几乎为 0
        return "优化器将其调为 0：在 λ=%.2f 下它的风险调整后贡献低于其它资产。" % profile_data["risk_aversion"]  # 中文
    head = "%s 占组合 %.1f%%。%s。" % (asset["zh"], weight * 100, asset["role_zh"])  # 角色说明
    tail = ""  # 情感说明
    if abs(delta) >= 0.0005:  # 情感影响显著
        tail = "资讯情感使其预期收益变化 %+.2f 个百分点。" % (delta * 100)  # 中文
    return head + tail  # 拼接


@bp.get("/engine/frontier")  # 有效前沿
def frontier():  # 视图函数
    """GET ?risk_aversion=4.5 -> 前沿散点 + 当前组合点。"""
    try:  # 解析 λ
        lam = float(request.args.get("risk_aversion", "4.5"))  # 默认 4.5
    except (TypeError, ValueError):  # 非法值
        lam = 4.5  # 兜底
    lam = max(0.5, min(18.0, lam))  # 夹取
    profile_data = {"risk_aversion": lam, "target_volatility": 0.12}  # 构造临时画像
    solved = optimize_weights(profile_data, True)  # 重新求解当前点
    return jsonify({"ok": True, "data": {  # 返回
        "points": efficient_frontier(),  # 前沿点
        "current": {"risk": round(solved["vol"], 4), "return": round(solved["ret"], 4), "lambda": lam},  # 当前点
    }})  # 结束


@bp.get("/engine/headlines")  # 资讯情感列表
def headlines():  # 视图函数
    """返回 8 条内置宏观资讯的情绪分、命中词与资产影响。"""
    return jsonify({"ok": True, "data": {"items": HEADLINE_ITEMS, "adjustments": HEADLINE_ADJUST}})  # 返回


@bp.get("/engine/history")  # 配置历史
def history():  # 视图函数
    """返回当前用户的方案历史；游客返回空列表。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空列表
    records = _store().list_records(user_id=user["id"], kind="robo_plan", limit=30)  # 查询记录
    items = []  # 结果
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 业务数据
        items.append({  # 组装
            "id": r["id"],  # 记录 id
            "created_at": r["created_at"],  # 创建时间
            "score": payload.get("score"),  # 风险分数
            "profile": payload.get("profile"),  # 画像
            "summary_en": payload.get("summary_en", ""),  # 英文摘要
            "summary_zh": payload.get("summary_zh", ""),  # 中文摘要
            "weights": payload.get("weights", {}),  # 权重
            "expected_return": payload.get("expected_return"),  # 预期收益
            "volatility": payload.get("volatility"),  # 波动率
            "monthly": payload.get("monthly"),  # 定投金额
            "years": payload.get("years"),  # 年限
        })  # 结束
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
