# -*- coding: utf-8 -*-
# ↑ 编码声明：训练脚本包含大量中文说明与中文输出，必须使用 UTF-8。
"""
train_fraud.py —— FraudGuard 的五路欺诈检测模型训练脚本。

训练内容：
1. AdaBoost：若干“决策树桩”按错误率加权投票，学习规则之间的非线性组合；
2. LDA：线性判别分析，估计“欺诈 / 正常”的共享协方差与类均值，得到可解释的线性投影；
3. K-Means：把交易行为聚成若干簇，统计每簇的欺诈率与距离分布，运行时用最近簇评估风险；
4. Autoencoder：只用正常样本训练的小型自编码器，重构误差越大越异常（无监督）；
5. 概率校准：用验证集上的融合分做 Platt 校准（一维逻辑回归），让风险分接近真实欺诈率。

数据：
- 演示数据只有 221 条、10 条欺诈，直接训练会严重过拟合；
- 因此本脚本按账户画像合成 4,800 条带标签的交易，欺诈比例约 5.5%，
  再按 70% / 15% / 15% 做分层切分（训练 / 校准 / 测试）。
  合成过程与运行时特征提取使用同一套字段与公式，保证训练—推理一致。

输出：
- models/fraud_model.json：所有可解释参数（AdaBoost 树桩、LDA 权重、KMeans 中心、
  校准参数、融合权重、阈值、全部评估指标）；
- models/fraud_autoencoder.npz：自编码器权重与标准化参数。

运行：C:\\Users\\Happy\\py312\\python.exe ml\\train_fraud.py
"""

from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读写账户、规则与模型 JSON。
import math  # ↑ 三角函数、对数、指数与距离计算。
import os  # ↑ 路径拼接。
import sys  # ↑ 修改模块搜索路径，保证能从项目根导入 app 包。
from datetime import datetime, timedelta, timezone  # ↑ 生成合成交易时间戳。

import numpy as np  # ↑ 所有矩阵运算与随机数生成。

# ↓ 项目根目录：本文件位于 <root>/ml/train_fraud.py，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入搜索路径，才能 import app.core.ml 与 app.core.autoencoder。
if ROOT not in sys.path:
    # ↑ 插入到最前面，避免同名包遮蔽。
    sys.path.insert(0, ROOT)

from app.core import autoencoder as ae_core  # ↑ 新增的 NumPy 自编码器。
from app.core import ml  # ↑ 平台自带的 AdaBoost、LDA、KMeans 与评估工具。

# ↓ 随机种子：固定后数据合成、切分、模型初始化都可复现。
SEED = 16
# ↓ 合成样本数量：4,800 条足以让 AdaBoost 学到稳定边界，又能在 2 分钟内训练完。
N_SAMPLES = 4800

# ↓ 特征顺序：训练、保存、推理三个环节必须完全一致，否则模型会“看似正常但全错”。
FEATURES = [
    "amount_log",  # 金额的对数：压缩长尾，避免大额样本主导距离。
    "amount_ratio",  # 金额 / 账户典型金额：把“对这个人来说算不算大额”表达出来。
    "hour_sin",  # 小时的周期编码（sin）：23 点与 0 点在数值上接近。
    "hour_cos",  # 小时的周期编码（cos）：与 sin 一起唯一确定一天中的时刻。
    "is_night",  # 是否落在夜间窗口：直接对应“深夜大额”规则。
    "is_foreign",  # 是否境外：与账户常住国家比较。
    "geo_log",  # 与常住地大圆距离的 log1p：压缩几千公里的量级。
    "velocity",  # 滑动窗口内同账户交易笔数：对应“短时间连续交易”规则。
    "account_age_log",  # 账户年龄的 log1p：新账户与老账户的差异。
    "device_new",  # 是否首次出现的设备。
    "channel_risk",  # 渠道风险分（POS/线上/ATM/转账/电汇）。
    "merchant_risk",  # 商户类别风险分（加密/礼品卡/赌博/汇款等）。
]

# ↓ 特征的中英文展示名，前端雷达图/条形图与模型卡片直接使用。
FEATURE_LABELS = {
    "amount_log": {"en": "Log amount", "zh": "金额对数"},
    "amount_ratio": {"en": "Amount vs. profile", "zh": "金额/画像典型值"},
    "hour_sin": {"en": "Hour (sin)", "zh": "小时周期(sin)"},
    "hour_cos": {"en": "Hour (cos)", "zh": "小时周期(cos)"},
    "is_night": {"en": "Night window", "zh": "夜间窗口"},
    "is_foreign": {"en": "Foreign location", "zh": "境外地点"},
    "geo_log": {"en": "Distance from home", "zh": "离常住地距离"},
    "velocity": {"en": "Transactions in window", "zh": "窗口内交易笔数"},
    "account_age_log": {"en": "Account age", "zh": "账户年龄"},
    "device_new": {"en": "New device", "zh": "新设备"},
    "channel_risk": {"en": "Channel risk", "zh": "渠道风险"},
    "merchant_risk": {"en": "Merchant risk", "zh": "商户风险"},
}


# ----------------------------------------------------------------------
# 一、加载账户、规则与商户目录
# ----------------------------------------------------------------------

def load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，避免训练脚本直接崩溃。"""
    # ↓ try 包裹所有 IO/解析异常。
    try:
        # ↑ UTF-8 读取，保留中文。
        with open(path, "r", encoding="utf-8") as fh:
            # ↑ 解析。
            return json.load(fh)
    except Exception as exc:
        # ↓ 打印警告，便于发现路径错误。
        print("[warn] cannot load", path, exc)
        # ↑ 返回兜底。
        return default


# ↓ 账户与地点。
ACCOUNT_DOC = load_json(os.path.join(ROOT, "data_seed", "accounts.json"), {})
# ↓ 规则配置。
RULES = load_json(os.path.join(ROOT, "data_seed", "rules.json"), {})
# ↓ 账户列表。
ACCOUNTS = ACCOUNT_DOC.get("accounts", [])
# ↓ 城市坐标索引。
LOCATIONS = {row["city"]: row for row in ACCOUNT_DOC.get("locations", [])}
# ↓ 商户目录：按类别列出可选的商户名。
MERCHANTS = ACCOUNT_DOC.get("merchants", {})
# ↓ 默认阈值：训练时用于计算规则分，保存到模型后运行时继续使用。
THRESHOLDS = RULES.get("thresholds", {})
# ↓ 渠道风险。
CHANNEL_RISK = RULES.get("channel_risk", {})
# ↓ 商户风险。
MERCHANT_RISK = RULES.get("merchant_risk", {})
# ↓ 高风险商户类别集合。
RISKY_MERCHANTS = set(RULES.get("risky_merchants", []))
# ↓ 融合权重：先在训练时用于评估，运行时从模型文件读取。
FUSION_WEIGHTS = RULES.get("fusion_weights", {
    "rules": 0.34, "adaboost": 0.24, "lda": 0.1, "autoencoder": 0.2, "cluster": 0.12,
})
# ↓ 风险等级阈值。
BANDS = RULES.get("bands", {"medium": 45, "high": 70})

# ↓ 正常交易常见类别及抽样权重。
LOW_CATEGORIES = [
    ("grocery", 16), ("restaurant", 18), ("transport", 14), ("retail", 12),
    ("utilities", 6), ("pharmacy", 5), ("subscription", 8), ("entertainment", 7),
    ("travel", 4), ("electronics", 4),
]
# ↓ 正常渠道分布。
CHANNELS = [("pos", 46), ("online", 34), ("transfer", 12), ("atm", 5), ("wire", 3)]
# ↓ 非惯用设备候选：用于制造“新设备”信号。
ALT_DEVICES = ["iPad Air", "Pixel 8", "Windows Desktop", "Unknown Device", "Chrome on Linux"]
# ↓ 欺诈常用设备：刻意与账户常用设备不同。
FRAUD_DEVICES = ["Unknown Android", "Unknown iPhone", "Windows VM", "Chrome on Linux", "iPhone 15 Pro"]
# ↓ 随机数生成器：固定种子保证重复运行得到同一份数据。
rng = np.random.default_rng(SEED)


# ----------------------------------------------------------------------
# 二、地理与抽样工具
# ----------------------------------------------------------------------

def pick(weighted: list[tuple[str, int]]) -> str:
    """按整数权重抽样一个字符串；使用累计概率，避免依赖第三方库。"""
    # ↓ 权重总和。
    total = sum(weight for _, weight in weighted)
    # ↓ 在 [0, total) 上取随机点。
    point = float(rng.uniform(0.0, total))
    # ↓ 累计。
    upto = 0.0
    # ↓ 遍历候选。
    for value, weight in weighted:
        # ↑ 累加。
        upto += weight
        # ↑ 命中区间。
        if point <= upto:
            # ↑ 返回。
            return value
    # ↓ 兜底返回最后一个。
    return weighted[-1][0]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """球面大圆距离（公里）：用于地理跳跃与“不可能位移”判断。"""
    # ↓ 地球平均半径，单位公里。
    radius = 6371.0
    # ↓ 纬度差转弧度。
    dlat = math.radians(lat2 - lat1)
    # ↓ 经度差转弧度。
    dlon = math.radians(lon2 - lon1)
    # ↓ Haversine 公式的核心项。
    a = math.sin(dlat / 2.0) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(
        dlon / 2.0) ** 2
    # ↓ 防浮点误差越界。
    a = min(1.0, max(0.0, a))
    # ↓ 返回公里距离。
    return 2.0 * radius * math.asin(math.sqrt(a))


# ----------------------------------------------------------------------
# 三、合成交易与特征
# ----------------------------------------------------------------------

def build_sample(acc: dict, dt: datetime, amount: float, category: str, channel: str,
                 city: str, device: str, velocity: int, impossible: bool,
                 account_age_days: int, label: int) -> dict:
    """把一条合成交易转换成“原始字段 + 12 维特征”的样本字典。"""
    # ↓ 城市坐标；未知城市回退到账户常住城市。
    loc = LOCATIONS.get(city) or LOCATIONS[acc["home_city"]]
    # ↓ 常住城市坐标。
    home = LOCATIONS[acc["home_city"]]
    # ↓ 大圆距离。
    geo_km = haversine_km(home["lat"], home["lon"], loc["lat"], loc["lon"])
    # ↓ 小时。
    hour = dt.hour
    # ↓ 是否夜间：训练固定用 0-5 点，与默认阈值一致。
    is_night = 1.0 if 0 <= hour <= 5 else 0.0
    # ↓ 是否境外。
    is_foreign = 1.0 if loc["country"] != acc["home_country"] else 0.0
    # ↓ 是否新设备。
    device_new = 0.0 if device in acc.get("usual_devices", []) else 1.0
    # ↓ 金额对数。
    amount_log = math.log1p(max(0.0, amount))
    # ↓ 金额相对账户画像的倍数。
    amount_ratio = amount / max(50.0, float(acc.get("typical_amount", 100)))
    # ↓ 小时的正弦编码。
    hour_sin = math.sin(2.0 * math.pi * hour / 24.0)
    # ↓ 小时的余弦编码。
    hour_cos = math.cos(2.0 * math.pi * hour / 24.0)
    # ↓ 距离对数。
    geo_log = math.log1p(geo_km)
    # ↓ 账户年龄对数。
    age_log = math.log1p(max(0, account_age_days))
    # ↓ 渠道风险分。
    channel_risk = float(CHANNEL_RISK.get(channel, 0.3))
    # ↓ 商户风险分。
    merchant_risk = float(MERCHANT_RISK.get(category, 0.3))
    # ↓ 按 FEATURES 的顺序组装特征向量。
    vector = [amount_log, amount_ratio, hour_sin, hour_cos, is_night, is_foreign,
              geo_log, float(velocity), age_log, device_new, channel_risk, merchant_risk]
    # ↓ 返回样本；保留原始字段用于规则计算与聚类画像。
    return {
        "x": vector,
        "y": int(label),
        "amount": float(amount),
        "hour": int(hour),
        "category": category,
        "channel": channel,
        "city": city,
        "country": loc["country"],
        "device": device,
        "device_new": device_new,
        "is_foreign": is_foreign,
        "is_night": is_night,
        "geo_km": geo_km,
        "velocity": int(velocity),
        "account_age_days": int(account_age_days),
        "impossible": bool(impossible),
        "label": int(label),
    }


def make_normal(acc: dict, day_offset: int) -> dict:
    """生成一条正常交易：金额贴近账户画像，时间以白天为主，地点以常住地为主。"""
    # ↓ 随机小时：均值 14.5、标准差 3.6 的正态分布，夹到 0-23。
    hour = int(min(23, max(0, round(float(rng.normal(14.5, 3.6))))))
    # ↓ 日期：落在 10 天窗口内。
    dt = datetime(2026, 11, 28, tzinfo=timezone.utc) + timedelta(days=day_offset, hours=hour,
                                                                 minutes=int(rng.integers(0, 60)))
    # ↓ 金额：对数正态，围绕典型金额波动。
    amount = float(acc.get("typical_amount", 100)) * math.exp(float(rng.normal(0.0, 0.55)))
    # ↓ 限制在正常区间，避免误触“大额”规则。
    amount = max(3.0, min(2400.0, amount))
    # ↓ 类别。
    category = pick(LOW_CATEGORIES)
    # ↓ 渠道。
    channel = pick(CHANNELS)
    # ↓ 城市：88% 常住地，12% 其它城市（模拟出差/旅行）。
    city = acc["home_city"] if rng.random() < 0.88 else str(rng.choice(list(LOCATIONS.keys())))
    # ↓ 设备：92% 常用设备，8% 其它设备。
    device = str(rng.choice(acc.get("usual_devices", ["Device"]))) if rng.random() < 0.92 else str(
        rng.choice(ALT_DEVICES))
    # ↓ 正常交易的窗口内笔数：多数为 0，少量为 1。
    velocity = 0 if rng.random() < 0.85 else 1
    # ↓ 10% 的“困难正常样本”：真实用户也会出差、换设备、买较贵的东西。
    #   加入这些样本可以避免模型在过于干净的数据上得到 100% 的虚假完美指标，
    #   同时让“异地 + 新设备”这类规则产生合理的误报，贴近真实运营。
    if rng.random() < 0.10:
        # ↑ 出差到境外城市。
        city = str(rng.choice(list(LOCATIONS.keys())))
        # ↑ 使用不常见设备。
        device = str(rng.choice(ALT_DEVICES))
        # ↑ 金额放宽到 4,000，仍低于大额阈值。
        amount = float(rng.uniform(800, 4000))
        # ↑ 选择电子/旅行等中等风险类别。
        category = str(rng.choice(["electronics", "travel", "entertainment", "retail"]))
    # ↓ 返回样本。
    return build_sample(acc, dt, amount, category, channel, city, device, velocity, False,
                        int(acc.get("account_age_days", 365)), 0)


def make_fraud(acc: dict, pattern: int, day_offset: int) -> dict:
    """按五种典型欺诈剧本生成一条欺诈交易，覆盖不同规则与模型信号。"""
    # ↓ 少量新账户样本：把账户年龄压到 1-6 天，模拟钱骡账户。
    account_age = int(acc.get("account_age_days", 365))
    # ↓ 夜间大额电汇/加密：经典账户盗用。
    if pattern == 0:
        # ↑ 时间集中在 0-5 点。
        hour = int(rng.integers(0, 6))
        # ↑ 金额 6,000-45,000。
        amount = float(rng.uniform(6000, 45000))
        # ↑ 高风险类别。
        category = str(rng.choice(["crypto", "wire_transfer", "gambling"]))
        # ↑ 电汇或转账渠道。
        channel = str(rng.choice(["wire", "transfer"]))
        # ↑ 境外城市。
        city = str(rng.choice(["Singapore", "Dubai", "Hong Kong", "New York", "London"]))
        # ↑ 新设备。
        device = str(rng.choice(FRAUD_DEVICES))
        # ↑ 窗口内笔数较低。
        velocity = int(rng.integers(0, 2))
    # ↓ 礼品卡连续测试：对应“短时间多笔”规则。
    elif pattern == 1:
        # ↑ 夜间。
        hour = int(rng.integers(0, 7))
        # ↑ 金额 3,000-12,000。
        amount = float(rng.uniform(3000, 12000))
        # ↑ 礼品卡类别。
        category = "gift_cards"
        # ↑ 线上或转账。
        channel = str(rng.choice(["online", "transfer"]))
        # ↑ 境外城市。
        city = str(rng.choice(["Hong Kong", "Singapore", "Tokyo"]))
        # ↑ 新设备。
        device = str(rng.choice(FRAUD_DEVICES))
        # ↑ 高交易笔数。
        velocity = int(rng.integers(3, 7))
    # ↓ 不可能位移：短时间内出现在很远的地方。
    elif pattern == 2:
        # ↑ 任意小时。
        hour = int(rng.integers(0, 24))
        # ↑ 金额 4,000-20,000。
        amount = float(rng.uniform(4000, 20000))
        # ↑ 电子或汇款。
        category = str(rng.choice(["electronics", "wire_transfer", "crypto"]))
        # ↑ 转账/电汇。
        channel = str(rng.choice(["transfer", "wire"]))
        # ↑ 很远城市。
        city = str(rng.choice(["New York", "London", "Dubai", "Sao Paulo", "Sydney"]))
        # ↑ 新设备。
        device = str(rng.choice(FRAUD_DEVICES))
        # ↑ 笔数 1-2。
        velocity = int(rng.integers(1, 3))
    # ↓ 新账户高额：对应“新开账户”规则。
    elif pattern == 3:
        # ↑ 夜间。
        hour = int(rng.integers(1, 6))
        # ↑ 金额 4,000-15,000。
        amount = float(rng.uniform(4000, 15000))
        # ↑ 加密/汇款。
        category = str(rng.choice(["crypto", "wire_transfer"]))
        # ↑ 电汇。
        channel = "wire"
        # ↑ 境外。
        city = str(rng.choice(["Seoul", "Singapore", "Dubai", "Hong Kong"]))
        # ↑ 新设备。
        device = str(rng.choice(FRAUD_DEVICES))
        # ↑ 中等笔数。
        velocity = int(rng.integers(0, 3))
        # ↑ 账户年龄压到 1-6 天。
        account_age = int(rng.integers(1, 7))
    # ↓ 规整金额拆分：对应 structuring 规则。
    else:
        # ↑ 白天，降低夜间信号，让模型必须依赖其它特征。
        hour = int(rng.integers(8, 21))
        # ↑ 接近 10,000 的规整数。
        amount = float(rng.choice([9500, 9800, 9900, 9950, 9000]))
        # ↑ 汇款类别。
        category = "wire_transfer"
        # ↑ 转账渠道。
        channel = str(rng.choice(["transfer", "wire"]))
        # ↑ 常住地或邻近城市。
        city = acc["home_city"] if rng.random() < 0.6 else str(rng.choice(list(LOCATIONS.keys())))
        # ↑ 常用或新设备。
        device = str(rng.choice(acc.get("usual_devices", ["Device"]))) if rng.random() < 0.5 else str(
            rng.choice(FRAUD_DEVICES))
        # ↑ 2-4 笔。
        velocity = int(rng.integers(2, 5))
    # ↓ 18% 的“隐蔽欺诈”：白天、本地、常用设备、普通商户，只靠金额与组合信号识别。
    #   这类样本让任务更接近真实反欺诈：不是所有欺诈都会触发所有规则。
    stealth = rng.random() < 0.18
    # ↓ 隐蔽分支覆盖前面的剧本。
    if stealth:
        # ↑ 白天时段。
        hour = int(rng.integers(9, 20))
        # ↑ 金额中等偏高。
        amount = float(rng.uniform(2500, 6500))
        # ↑ 常用设备。
        device = str(rng.choice(acc.get("usual_devices", ["Device"])))
        # ↑ 常住城市。
        city = acc["home_city"]
        # ↑ 普通但可套现的类别。
        category = str(rng.choice(["electronics", "retail", "travel"]))
        # ↑ 线上渠道。
        channel = "online"
        # ↑ 低交易速率。
        velocity = int(rng.integers(1, 3))
        # ↑ 不使用“不可能位移”标记。
        impossible = False
    else:
        # ↑ 其它样本保持剧本设定。
        impossible = pattern == 2
    # ↓ 构造时间。
    dt = datetime(2026, 11, 28, tzinfo=timezone.utc) + timedelta(days=day_offset, hours=hour,
                                                                 minutes=int(rng.integers(0, 60)))
    # ↓ 返回样本。
    return build_sample(acc, dt, amount, category, channel, city, device, velocity, impossible,
                        account_age, 1)


# ↓ 样本列表。
SAMPLES: list[dict] = []
# ↓ 每个账户的基础样本量：4800 / 12 = 400。
PER_ACCOUNT = max(1, N_SAMPLES // max(1, len(ACCOUNTS)))
# ↓ 逐账户生成。
for acc in ACCOUNTS:
    # ↓ 该账户的样本。
    account_samples: list[dict] = []
    # ↓ 先生成正常样本。
    for i in range(PER_ACCOUNT):
        # ↑ 日期偏移 0-29 天。
        account_samples.append(make_normal(acc, int(rng.integers(0, 30))))
    # ↓ 每个账户约 22 条欺诈（12×22=264，约占 5.5%）。
    for i in range(22):
        # ↑ 轮换五种剧本。
        account_samples.append(make_fraud(acc, i % 5, int(rng.integers(0, 30))))
    # ↓ 合并到总样本。
    SAMPLES.extend(account_samples)

# ↓ 特征矩阵。
X = np.asarray([row["x"] for row in SAMPLES], dtype=np.float64)
# ↓ 标签向量。
y = np.asarray([row["y"] for row in SAMPLES], dtype=int)
# ↓ 打印数据概况。
print("=" * 68)
print("FraudGuard training")
print("samples:", len(SAMPLES), "| frauds:", int(y.sum()), "| fraud rate:", round(float(y.mean()), 4))


# ----------------------------------------------------------------------
# 四、分层切分（训练 / 校准 / 测试）
# ----------------------------------------------------------------------

def stratified_split(y: np.ndarray, test_ratio: float, calib_ratio: float, seed: int) -> tuple:
    """按类别分层切分，保证欺诈样本在三份数据中都出现。返回三组索引。"""
    # ↓ 随机数生成器。
    local_rng = np.random.default_rng(seed)
    # ↓ 正常/欺诈两个类别的索引。
    idx0 = np.where(y == 0)[0]
    # ↓ 欺诈索引。
    idx1 = np.where(y == 1)[0]
    # ↓ 打乱正常索引。
    local_rng.shuffle(idx0)
    # ↓ 打乱欺诈索引。
    local_rng.shuffle(idx1)
    # ↓ 计算测试集数量。
    test0, test1 = int(len(idx0) * test_ratio), int(len(idx1) * test_ratio)
    # ↓ 计算校准集数量。
    calib0, calib1 = int(len(idx0) * calib_ratio), int(len(idx1) * calib_ratio)
    # ↓ 测试索引。
    test_idx = np.concatenate([idx0[:test0], idx1[:test1]])
    # ↓ 校准索引。
    calib_idx = np.concatenate([idx0[test0:test0 + calib0], idx1[test1:test1 + calib1]])
    # ↓ 训练索引：剩余全部。
    train_idx = np.concatenate([idx0[test0 + calib0:], idx1[test1 + calib1:]])
    # ↓ 再次打乱，避免同一类别连续出现影响小批量训练。
    local_rng.shuffle(test_idx)
    # ↑ 打乱校准集。
    local_rng.shuffle(calib_idx)
    # ↑ 打乱训练集。
    local_rng.shuffle(train_idx)
    # ↓ 返回三组索引。
    return train_idx, calib_idx, test_idx


# ↓ 执行切分：70% 训练、15% 校准、15% 测试。
TRAIN_IDX, CALIB_IDX, TEST_IDX = stratified_split(y, 0.15, 0.15, SEED)
# ↓ 训练集特征。
X_train_raw = X[TRAIN_IDX]
# ↓ 校准集特征。
X_calib_raw = X[CALIB_IDX]
# ↓ 测试集特征。
X_test_raw = X[TEST_IDX]
# ↓ 训练标签。
y_train = y[TRAIN_IDX]
# ↓ 校准标签。
y_calib = y[CALIB_IDX]
# ↓ 测试标签。
y_test = y[TEST_IDX]
# ↓ 打印切分规模。
print("train:", len(TRAIN_IDX), "| calib:", len(CALIB_IDX), "| test:", len(TEST_IDX))

# ----------------------------------------------------------------------
# 五、标准化与 AdaBoost / LDA
# ----------------------------------------------------------------------

# ↓ 只用训练集估计均值/标准差，避免数据泄漏。
X_train, MEAN, STD = ml.standardize(X_train_raw)
# ↓ 校准集用训练集参数标准化。
X_calib = (X_calib_raw - MEAN) / STD
# ↓ 测试集同样处理。
X_test = (X_test_raw - MEAN) / STD


def sigmoid(z):
    """数值稳定的 sigmoid：先对输入做裁剪，防止 exp 溢出。"""
    # ↓ 把 z 限制在 [-60, 60]。
    z = np.clip(np.asarray(z, dtype=np.float64), -60.0, 60.0)
    # ↓ 1/(1+e^-z)。
    return 1.0 / (1.0 + np.exp(-z))


# ↓ 训练 AdaBoost：35 个决策树桩；数量过多会过拟合且变慢。
print("training AdaBoost ...")
ADA = ml.AdaBoost(n_estimators=35)
# ↓ 拟合。
ADA.fit(X_train, y_train)
# ↓ 决策得分：正数表示更可能欺诈。
ada_calib_score = ADA.decision_function(X_calib)
# ↑ 测试得分。
ada_test_score = ADA.decision_function(X_test)
# ↓ 概率（sigmoid 校准前）。
ada_calib_prob = sigmoid(ada_calib_score)
# ↑ 测试概率。
ada_test_prob = sigmoid(ada_test_score)
# ↓ 打印树桩数量。
print("  stumps:", len(ADA.stumps))

# ↓ 训练 LDA。
print("training LDA ...")
LDA = ml.LDA()
# ↓ 拟合两个类别（0=正常，1=欺诈）。
LDA.fit(X_train, y_train)
# ↓ 找到欺诈类的下标（LDA 内部按 np.unique 排序，通常 0/1）。
pos_index = int(np.where(LDA.classes == 1)[0][0])
# ↓ 负类下标。
neg_index = int(np.where(LDA.classes == 0)[0][0])
# ↓ 投影方向：共享协方差逆矩阵乘以两类均值差。
lda_w = LDA.inv_cov @ (LDA.means[pos_index] - LDA.means[neg_index])
# ↓ 偏置：使判别边界位于两类中点，并加入先验比。
lda_b = float(-0.5 * (LDA.means[pos_index] + LDA.means[neg_index]) @ lda_w + math.log(
    max(LDA.priors[pos_index], 1e-9) / max(LDA.priors[neg_index], 1e-9)))
# ↓ 校准集投影分。
lda_calib_score = X_calib @ lda_w + lda_b
# ↑ 测试投影分。
lda_test_score = X_test @ lda_w + lda_b
# ↓ 投影概率。
lda_calib_prob = sigmoid(lda_calib_score)
# ↑ 测试概率。
lda_test_prob = sigmoid(lda_test_score)
# ↓ 打印 LDA 权重的前三个绝对值最大的特征，便于确认方向合理。
top_lda = np.argsort(np.abs(lda_w))[::-1][:3]
print("  LDA top features:", ", ".join(FEATURES[i] + "=" + str(round(float(lda_w[i]), 3)) for i in top_lda))

# ----------------------------------------------------------------------
# 六、K-Means 行为聚类
# ----------------------------------------------------------------------

print("training K-Means ...")
# ↓ 5 个行为簇：低额日常、高额消费、夜间转账、跨境、异常混合。
KMEANS = ml.KMeans(n_clusters=5, n_init=8, max_iter=100, seed=SEED)
# ↓ 用训练集标准化特征聚类。
KMEANS.fit(X_train)
# ↓ 训练样本的簇标签。
cluster_labels = KMEANS.predict(X_train)
# ↓ 每个簇的统计信息。
CLUSTER_STATS = []
# ↓ 训练样本的原始字段（用于计算簇画像）。
train_rows = [SAMPLES[i] for i in TRAIN_IDX]
# ↓ 逐簇统计。
for k in range(KMEANS.n_clusters):
    # ↓ 该簇样本下标。
    members = np.where(cluster_labels == k)[0]
    # ↓ 空簇兜底。
    if len(members) == 0:
        # ↑ 写入空统计，运行时仍可匹配但风险为中性。
        CLUSTER_STATS.append({"size": 0, "fraud_rate": 0.0, "mean_amount": 0.0, "mean_hour": 12.0,
                              "label_en": "Empty cluster", "label_zh": "空簇"})
        # ↑ 跳过后续计算。
        continue
    # ↓ 该簇欺诈率。
    fraud_rate = float(np.mean([train_rows[i]["label"] for i in members]))
    # ↓ 平均金额。
    mean_amount = float(np.mean([train_rows[i]["amount"] for i in members]))
    # ↓ 平均小时。
    mean_hour = float(np.mean([train_rows[i]["hour"] for i in members]))
    # ↓ 平均距离（公里）。
    mean_geo = float(np.mean([train_rows[i]["geo_km"] for i in members]))
    # ↓ 根据画像给簇起一个可读名字，便于前端解释。
    if fraud_rate >= 0.2:
        # ↑ 高风险混合簇。
        label_en, label_zh = "Elevated-risk behaviour", "高风险行为簇"
    elif mean_hour <= 6.5:
        # ↑ 深夜簇。
        label_en, label_zh = "Late-night transfers", "深夜转账簇"
    elif mean_geo >= 1500:
        # ↑ 跨境簇。
        label_en, label_zh = "Cross-border activity", "跨境交易簇"
    elif mean_amount >= 3000:
        # ↑ 高额簇。
        label_en, label_zh = "High-value spenders", "高额消费簇"
    else:
        # ↑ 日常簇。
        label_en, label_zh = "Routine daily spending", "日常消费簇"
    # ↓ 追加统计。
    CLUSTER_STATS.append({
        "size": int(len(members)), "fraud_rate": round(fraud_rate, 4),
        "mean_amount": round(mean_amount, 2), "mean_hour": round(mean_hour, 2),
        "mean_geo_km": round(mean_geo, 1), "label_en": label_en, "label_zh": label_zh,
    })
# ↓ 计算训练样本到最近中心的距离，供“簇新颖度”映射使用。
center_dist = np.min(np.stack([((X_train - c) ** 2).sum(axis=1) for c in KMEANS.cluster_centers], axis=1), axis=1)
# ↓ 距离分位数。
KMEANS_DIST = {
    "p50": round(float(np.quantile(center_dist, 0.5)), 4),
    "p90": round(float(np.quantile(center_dist, 0.9)), 4),
    "p99": round(float(np.quantile(center_dist, 0.99)), 4),
}
# ↓ 打印簇画像。
for i, stat in enumerate(CLUSTER_STATS):
    print(
        f"  cluster {i}: size={stat['size']} fraud={stat['fraud_rate']} amount={stat['mean_amount']} hour={stat['mean_hour']}")

# ----------------------------------------------------------------------
# 七、自编码器（只用正常训练样本）
# ----------------------------------------------------------------------

print("training autoencoder ...")
# ↓ 只用正常样本：自编码器学习“正常行为的流形”。
normal_train = X_train_raw[y_train == 0]
# ↓ 小网络：12 → 8 → 3 → 8 → 12。
AE = ae_core.Autoencoder(input_dim=len(FEATURES), hidden=8, latent=3, lr=0.05, epochs=100, batch_size=64, seed=SEED)
# ↓ 训练。
AE.fit(normal_train)
# ↓ 训练误差统计。
AE_STATS = AE.error_stats()
# ↓ 校准集误差。
ae_calib_err = AE.score(X_calib_raw)
# ↑ 测试集误差。
ae_test_err = AE.score(X_test_raw)
# ↓ 误差映射尺度：用训练误差的第 50 与 99 分位差，避免极端值把尺度拉爆。
AE_SCALE = max(1e-4, 0.25 * (AE_STATS.get("p99", 1.0) - AE_STATS.get("p50", 0.0) + 1e-6))
# ↓ 校准集异常分：以 p95 为中心，误差越大越接近 1。
ae_calib_prob = sigmoid((ae_calib_err - AE_STATS.get("p95", 1.0)) / AE_SCALE)
# ↑ 测试异常分。
ae_test_prob = sigmoid((ae_test_err - AE_STATS.get("p95", 1.0)) / AE_SCALE)
# ↓ 打印误差统计与参数量。
print("  error stats:", AE_STATS, "| params:", AE.info()["parameters"])


# ----------------------------------------------------------------------
# 八、规则分与五路融合
# ----------------------------------------------------------------------

def rule_score(row: dict, thresholds: dict) -> tuple[float, list[str]]:
    """按 rules.json 计算一条样本的规则分（0-100）与触发的规则代码。"""
    # ↓ 当前阈值。
    large = float(thresholds.get("large_amount", 5000))
    # ↑ 夜间开始小时。
    night_start = int(thresholds.get("night_start", 0))
    # ↑ 夜间结束小时。
    night_end = int(thresholds.get("night_end", 5))
    # ↑ 速率阈值。
    velocity_count = int(thresholds.get("velocity_count", 3))
    # ↑ 地理跳跃阈值。
    geo_jump = float(thresholds.get("geo_jump_km", 500))
    # ↑ 新账户天数。
    new_days = int(thresholds.get("new_account_days", 7))
    # ↓ 规则分值表：与 rules.json 的 points 保持一致。
    points_map = {rule["code"]: int(rule["points"]) for rule in RULES.get("rules", [])}
    # ↓ 累计分。
    total = 0
    # ↓ 触发代码。
    codes = []
    # ↓ R1：深夜大额。
    if row["amount"] >= large and night_start <= row["hour"] <= night_end:
        # ↑ 累计。
        total += points_map.get("LARGE_LATE_NIGHT", 26)
        # ↑ 记录。
        codes.append("LARGE_LATE_NIGHT")
    # ↓ R2：短时间连续交易。
    if row["velocity"] >= velocity_count:
        # ↑ 累计。
        total += points_map.get("VELOCITY", 22)
        # ↑ 记录。
        codes.append("VELOCITY")
    # ↓ R3：地理跳跃。
    if row["geo_km"] >= geo_jump:
        # ↑ 累计。
        total += points_map.get("GEO_JUMP", 20)
        # ↑ 记录。
        codes.append("GEO_JUMP")
    # ↓ R4：不可能位移（训练样本由剧本标记）。
    if row["impossible"]:
        # ↑ 累计。
        total += points_map.get("IMPOSSIBLE_TRAVEL", 18)
        # ↑ 记录。
        codes.append("IMPOSSIBLE_TRAVEL")
    # ↓ R5：新账户高额。
    if row["account_age_days"] < new_days and row["amount"] >= large * 0.5:
        # ↑ 累计。
        total += points_map.get("NEW_ACCOUNT", 14)
        # ↑ 记录。
        codes.append("NEW_ACCOUNT")
    # ↓ R6：高风险商户。
    if row["category"] in RISKY_MERCHANTS and row["amount"] >= 1000:
        # ↑ 累计。
        total += points_map.get("RISKY_MERCHANT", 14)
        # ↑ 记录。
        codes.append("RISKY_MERCHANT")
    # ↓ R7：新设备 + 境外。
    if row["device_new"] >= 1 and row["is_foreign"] >= 1:
        # ↑ 累计。
        total += points_map.get("NEW_DEVICE_FOREIGN", 12)
        # ↑ 记录。
        codes.append("NEW_DEVICE_FOREIGN")
    # ↓ R8：规整金额拆分。
    nearest = round(row["amount"] / 1000.0) * 1000.0
    # ↑ 判断金额是否接近整千且金额足够大、使用转账渠道。
    if row["amount"] >= 8000 and abs(row["amount"] - nearest) <= max(25.0, row["amount"] * 0.01) and row["channel"] in (
            "transfer", "wire"):
        # ↑ 累计。
        total += points_map.get("STRUCTURING", 10)
        # ↑ 记录。
        codes.append("STRUCTURING")
    # ↓ 归一化到 0-100。
    return min(100.0, float(total)), codes


def rule_scores(rows: list[dict], thresholds: dict) -> tuple[np.ndarray, list[list[str]]]:
    """批量计算规则分，返回分数数组与每条样本的触发代码。"""
    # ↓ 分数列表。
    scores = []
    # ↓ 代码列表。
    codes_all = []
    # ↓ 逐条。
    for row in rows:
        # ↑ 计算。
        score, codes = rule_score(row, thresholds)
        # ↑ 保存。
        scores.append(score)
        # ↑ 保存。
        codes_all.append(codes)
    # ↓ 返回 numpy 数组。
    return np.asarray(scores, dtype=np.float64), codes_all


def cluster_features(Xs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """返回每条样本的最近簇编号与到中心的距离。"""
    # ↓ 每个样本到每个中心的平方距离。
    dist = np.stack([((Xs - c) ** 2).sum(axis=1) for c in KMEANS.cluster_centers], axis=1)
    # ↓ 最近簇。
    nearest = np.argmin(dist, axis=1)
    # ↓ 最近距离。
    min_dist = np.sqrt(dist[np.arange(len(Xs)), nearest])
    # ↓ 返回。
    return nearest, min_dist


def cluster_prob(nearest: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """把“簇历史欺诈率”和“离簇中心多远”合成 0-1 的聚类风险。"""
    # ↓ 每个样本所属簇的欺诈率。
    rates = np.asarray([CLUSTER_STATS[int(k)]["fraud_rate"] for k in nearest], dtype=np.float64)
    # ↓ 新颖度：距离超过训练 90 分位后逐步升高。
    scale = max(1e-4, 0.5 * (KMEANS_DIST["p99"] - KMEANS_DIST["p50"] + 1e-6))
    # ↑ 用 sigmoid 平滑映射。
    novelty = sigmoid((dist - KMEANS_DIST["p90"]) / scale)
    # ↓ 0.65 权重给历史欺诈率，0.35 给新颖度。
    return 0.65 * rates + 0.35 * novelty


def fuse(rule_part: np.ndarray, ada_part: np.ndarray, lda_part: np.ndarray,
         ae_part: np.ndarray, cluster_part: np.ndarray) -> np.ndarray:
    """按 fusion_weights 加权融合五路信号，输出 0-1 的基础风险分。"""
    # ↓ 权重。
    w = FUSION_WEIGHTS
    # ↓ 权重总和：防止配置文件里的权重不归一。
    denom = sum(float(w.get(key, 0.0)) for key in ("rules", "adaboost", "lda", "autoencoder", "cluster"))
    # ↑ 兜底。
    denom = denom if denom > 1e-9 else 1.0
    # ↓ 加权和。
    return (float(w.get("rules", 0.34)) * rule_part
            + float(w.get("adaboost", 0.24)) * ada_part
            + float(w.get("lda", 0.1)) * lda_part
            + float(w.get("autoencoder", 0.2)) * ae_part
            + float(w.get("cluster", 0.12)) * cluster_part) / denom


# ↓ 校准集规则分。
rule_calib, codes_calib = rule_scores([SAMPLES[i] for i in CALIB_IDX], THRESHOLDS)
# ↑ 测试集规则分。
rule_test, codes_test = rule_scores([SAMPLES[i] for i in TEST_IDX], THRESHOLDS)
# ↓ 校准集最近簇。
nearest_calib, dist_calib = cluster_features(X_calib)
# ↑ 测试集最近簇。
nearest_test, dist_test = cluster_features(X_test)
# ↓ 校准集聚类风险。
cluster_calib = cluster_prob(nearest_calib, dist_calib)
# ↑ 测试集聚类风险。
cluster_test = cluster_prob(nearest_test, dist_test)
# ↓ 校准集基础融合分。
base_calib = fuse(rule_calib / 100.0, ada_calib_prob, lda_calib_prob, ae_calib_prob, cluster_calib)
# ↑ 测试集基础融合分。
base_test = fuse(rule_test / 100.0, ada_test_prob, lda_test_prob, ae_test_prob, cluster_test)


# ----------------------------------------------------------------------
# 九、Platt 概率校准
# ----------------------------------------------------------------------

def fit_platt(scores: np.ndarray, labels: np.ndarray, epochs: int = 800, lr: float = 0.08) -> tuple[float, float]:
    """在验证集上拟合一维逻辑回归 p = sigmoid(a*score+b)，把融合分校准为概率。"""
    # ↓ 参数初值：a=4 让分数差异更明显，b=-2 给一个保守起点。
    a, b = 4.0, -2.0
    # ↓ 转浮点。
    s = np.asarray(scores, dtype=np.float64)
    # ↑ 标签。
    t = np.asarray(labels, dtype=np.float64)
    # ↓ 样本数。
    n = max(1, len(s))
    # ↓ 梯度下降。
    for _ in range(epochs):
        # ↑ 当前概率。
        p = sigmoid(a * s + b)
        # ↑ 误差。
        diff = p - t
        # ↑ 对 a 的梯度，加一点 L2 防止 a 过大。
        grad_a = float(np.dot(diff, s) / n + 1e-4 * a)
        # ↑ 对 b 的梯度。
        grad_b = float(diff.mean())
        # ↑ 更新。
        a -= lr * grad_a
        # ↑ 更新。
        b -= lr * grad_b
    # ↓ 返回。
    return float(a), float(b)


# ↓ 校准参数。
CAL_A, CAL_B = fit_platt(base_calib, y_calib)
# ↓ 校准后的测试概率。
p_test = sigmoid(CAL_A * base_test + CAL_B)
# ↑ 校准后的校准集概率（用于选择阈值）。
p_calib = sigmoid(CAL_A * base_calib + CAL_B)
# ↓ 打印参数。
print("calibration: a=", round(CAL_A, 4), "b=", round(CAL_B, 4))


# ----------------------------------------------------------------------
# 十、阈值选择与评估
# ----------------------------------------------------------------------

def best_threshold(probs: np.ndarray, labels: np.ndarray) -> tuple[float, float]:
    """在 0.20-0.85 的网格上选择 F1 最大的阈值，返回 (阈值, 最佳F1)。"""
    # ↓ 最佳阈值与 F1。
    best_t, best_f1 = 0.5, 0.0
    # ↓ 网格：从 0.05 到 0.90，步长 0.01；低阈值用于召回隐蔽欺诈。
    for t in np.arange(0.05, 0.91, 0.01):
        # ↑ 预测。
        pred = (probs >= t).astype(int)
        # ↑ 真阳性。
        tp = int(((pred == 1) & (labels == 1)).sum())
        # ↑ 假阳性。
        fp = int(((pred == 1) & (labels == 0)).sum())
        # ↑ 假阴性。
        fn = int(((pred == 0) & (labels == 1)).sum())
        # ↑ 精确率。
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        # ↑ 召回率。
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        # ↑ F1。
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        # ↑ 更新最优。
        if f1 > best_f1:
            # ↑ 记录。
            best_t, best_f1 = float(t), float(f1)
    # ↓ 返回。
    return best_t, best_f1


def metrics_at(probs: np.ndarray, labels: np.ndarray, threshold: float) -> dict:
    """计算指定阈值下的精确率、召回率、F1、准确率与混淆矩阵。"""
    # ↓ 预测。
    pred = (np.asarray(probs) >= threshold).astype(int)
    # ↑ 真阳性。
    tp = int(((pred == 1) & (labels == 1)).sum())
    # ↑ 假阳性。
    fp = int(((pred == 1) & (labels == 0)).sum())
    # ↑ 假阴性。
    fn = int(((pred == 0) & (labels == 1)).sum())
    # ↑ 真阴性。
    tn = int(((pred == 0) & (labels == 0)).sum())
    # ↑ 精确率。
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    # ↑ 召回率。
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    # ↑ F1。
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    # ↑ 准确率。
    accuracy = (tp + tn) / max(1, len(labels))
    # ↓ 返回。
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "accuracy": round(accuracy, 4),
        "confusion": [[tn, fp], [fn, tp]],
        "support": int((np.asarray(labels) == 1).sum()),
    }


def auc_rank(probs: np.ndarray, labels: np.ndarray) -> float:
    """用秩和公式计算 ROC-AUC：随机取一正一负，正样本得分更高的概率。"""
    # ↓ 转浮点。
    p = np.asarray(probs, dtype=np.float64)
    # ↑ 标签。
    t = np.asarray(labels, dtype=int)
    # ↓ 正负数量。
    n_pos = int((t == 1).sum())
    # ↑ 负样本数量。
    n_neg = int((t == 0).sum())
    # ↓ 任一类为空时 AUC 无定义，返回 0.5。
    if n_pos == 0 or n_neg == 0:
        # ↑ 中性值。
        return 0.5
    # ↓ 排序并计算平均秩（处理并列）。
    order = np.argsort(p)
    # ↑ 秩数组。
    ranks = np.empty(len(p), dtype=np.float64)
    # ↑ 赋秩。
    ranks[order] = np.arange(1, len(p) + 1)
    # ↓ 正样本秩和。
    pos_rank_sum = float(ranks[t == 1].sum())
    # ↓ AUC 公式。
    return (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def choose_operating_prob(probs: np.ndarray, labels: np.ndarray) -> tuple[float, dict]:
    """在“精确率不低于 0.95”的约束下选择召回率最高的概率阈值。"""
    # ↓ 初始候选。
    best_t, best_recall, best_metrics = 0.5, -1.0, {}
    # ↓ 从 0.02 扫到 0.60：概率校准后欺诈概率通常不高，低区间才有区分度。
    for t in np.arange(0.02, 0.61, 0.01):
        # ↑ 计算指标。
        m = metrics_at(probs, labels, float(t))
        # ↑ 精确率达标且召回更高时更新。
        if m["precision"] >= 0.95 and m["recall"] > best_recall:
            # ↑ 记录。
            best_t, best_recall, best_metrics = float(t), m["recall"], m
    # ↓ 如果没有候选（极端数据），退回 0.15。
    if not best_metrics:
        # ↑ 使用经验值。
        best_t = 0.15
        # ↑ 计算指标。
        best_metrics = metrics_at(probs, labels, best_t)
    # ↓ 返回阈值与对应指标。
    return best_t, best_metrics


# ↓ 选择运营概率阈值：精确率 >= 0.95 时召回最高。
P_STAR, P_STAR_METRICS = choose_operating_prob(p_calib, y_calib)
# ↓ 打印。
print("operating probability threshold:", round(P_STAR, 3), P_STAR_METRICS)


def risk_from_prob(prob, p_star: float = 0.15, slope: float = 0.6, risk_at_star: float = 55.0):
    """把校准概率映射为 0-100 的运营风险分。

    为什么需要第二次映射：
    1. 欺诈样本只占约 5%，校准概率天然偏低；直接用概率显示会让“高风险”看起来只有 20 分；
    2. 业务上需要一个稳定的 0-100 分与可调阈值。这里用 logit 平移做单调变换，
       保持排序不变（AUC 不变），并让“验证集上精确率 95% 的运营点”正好落在 55 分；
    3. 原始校准概率仍单独返回，报告里同时给出概率与风险分，避免把分数误解为真实概率。
    """
    # ↓ 防止概率为 0 或 1 导致 logit 无穷。
    p = np.clip(np.asarray(prob, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    # ↑ 参考点的 logit。
    star = math.log(p_star / (1.0 - p_star))
    # ↑ 目标中心：55 分对应 logit(0.55)。
    center = math.log(risk_at_star / (100.0 - risk_at_star))
    # ↑ 单调变换后乘 100。
    return 100.0 * sigmoid(slope * (np.log(p / (1.0 - p)) - star) + center)


# ↓ 校准集风险分。
risk_calib = risk_from_prob(p_calib, P_STAR)
# ↑ 测试集风险分。
risk_test = risk_from_prob(p_test, P_STAR)
# ↓ 打印风险分分位，便于检查阈值 55 是否合理。
print("risk percentiles (test):", {
    "p50": round(float(np.percentile(risk_test, 50)), 1),
    "p90": round(float(np.percentile(risk_test, 90)), 1),
    "p99": round(float(np.percentile(risk_test, 99)), 1),
})

# ↓ 融合模型的运营阈值：风险分 55（由运营概率阈值 P_STAR 映射而来）。
FUSION_T = 55.0
# ↓ 融合模型在校准集上的 F1，用于报告稳定性。
FUSION_VAL_F1 = metrics_at(risk_calib, y_calib, FUSION_T)["f1"]
# ↓ 融合模型在测试集上的指标。
FUSION_METRICS = metrics_at(risk_test, y_test, FUSION_T)
# ↑ 融合 AUC：风险分与概率单调等价，所以用概率计算。
FUSION_AUC = auc_rank(p_test, y_test)
# ↑ Brier 分数：校准概率的均方误差，越小越校准。
FUSION_BRIER = float(np.mean((p_test - y_test) ** 2))
# ↓ AdaBoost 单独评估。
ADA_T, ADA_VAL_F1 = best_threshold(ada_calib_prob, y_calib)
# ↑ Ada 指标。
ADA_METRICS = metrics_at(ada_test_prob, y_test, ADA_T)
# ↑ Ada AUC。
ADA_AUC = auc_rank(ada_test_prob, y_test)
# ↓ LDA 单独评估。
LDA_T, LDA_VAL_F1 = best_threshold(lda_calib_prob, y_calib)
# ↑ LDA 指标。
LDA_METRICS = metrics_at(lda_test_prob, y_test, LDA_T)
# ↑ LDA AUC。
LDA_AUC = auc_rank(lda_test_prob, y_test)
# ↓ 自编码器单独评估：以训练误差 p95 作为阈值对应的异常分 0.5。
AE_T = 0.5
# ↑ AE 指标。
AE_METRICS = metrics_at(ae_test_prob, y_test, AE_T)
# ↑ AE AUC。
AE_AUC = auc_rank(ae_test_prob, y_test)
# ↓ 规则分单独评估：规则分 / 100 作为概率，在验证集上选阈值。
RULE_T, RULE_VAL_F1 = best_threshold(rule_calib / 100.0, y_calib)
# ↑ 规则指标。
RULE_METRICS = metrics_at(rule_test / 100.0, y_test, RULE_T)
# ↑ 规则 AUC。
RULE_AUC = auc_rank(rule_test / 100.0, y_test)

# ↓ 汇总指标。
METRICS = {
    "fusion": {**FUSION_METRICS, "auc": round(FUSION_AUC, 4), "brier": round(FUSION_BRIER, 4),
               "validation_f1": round(FUSION_VAL_F1, 4)},
    "adaboost": {**ADA_METRICS, "auc": round(ADA_AUC, 4), "validation_f1": round(ADA_VAL_F1, 4)},
    "lda": {**LDA_METRICS, "auc": round(LDA_AUC, 4), "validation_f1": round(LDA_VAL_F1, 4)},
    "autoencoder": {**AE_METRICS, "auc": round(AE_AUC, 4)},
    "rules": {**RULE_METRICS, "auc": round(RULE_AUC, 4), "validation_f1": round(RULE_VAL_F1, 4)},
    "kmeans": {"clusters": len(CLUSTER_STATS), "distance_quantiles": KMEANS_DIST},
}

# ↓ 运营阈值扫描：风险分 30-80，帮助分析员理解“阈值换召回”的代价。
OPERATING_SWEEP = {}
# ↑ 遍历候选风险阈值。
for _t in (30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80):
    # ↑ 计算指标。
    OPERATING_SWEEP[str(_t)] = metrics_at(risk_test, y_test, float(_t))
# ↓ 写入模型。
METRICS["operating_sweep"] = OPERATING_SWEEP
# ↓ 记录校准概率分布，报告里用于解释“概率低不等于分数低”。
METRICS["probability_distribution"] = {
    "fraud_mean": round(float(p_test[y_test == 1].mean()), 4) if int(y_test.sum()) else 0.0,
    "normal_mean": round(float(p_test[y_test == 0].mean()), 4) if int((y_test == 0).sum()) else 0.0,
    "p_star": round(float(P_STAR), 4),
}

# ↓ 打印结果。
print("=" * 68)
for name in ("fusion", "adaboost", "lda", "autoencoder", "rules"):
    row = METRICS[name]
    print(f"{name:12s} precision={row['precision']:.3f} recall={row['recall']:.3f} f1={row['f1']:.3f} "
          f"auc={row.get('auc', 0):.3f} threshold={row['threshold']}")
print(
    f"fusion@55  precision={FUSION_METRICS['precision']:.3f} recall={FUSION_METRICS['recall']:.3f} f1={FUSION_METRICS['f1']:.3f}")

# ----------------------------------------------------------------------
# 十一、保存模型
# ----------------------------------------------------------------------

# ↓ 模型目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 确保存在。
os.makedirs(MODEL_DIR, exist_ok=True)
# ↓ 自编码器文件路径。
AE_PATH = os.path.join(MODEL_DIR, "fraud_autoencoder.npz")
# ↓ 保存自编码器。
AE.save(AE_PATH)

# ↓ AdaBoost 树桩转成纯 JSON：feature 用下标，阈值、左右标签与 alpha 全部保留。
STUMPS = []
# ↓ 逐个树桩。
for stump, alpha in zip(ADA.stumps, ADA.alphas):
    # ↑ 追加。
    STUMPS.append({
        "feature": int(stump.feature),
        "threshold": float(stump.threshold),
        "left": int(stump.left_label),
        "right": int(stump.right_label),
        "alpha": float(alpha),
    })

# ↓ 完整模型对象。
MODEL = {
    "version": "1.0",
    "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "features": FEATURES,
    "feature_labels": FEATURE_LABELS,
    "scaler": {"mean": [float(v) for v in MEAN], "std": [float(v) for v in STD]},
    "adaboost": {"n_estimators": len(STUMPS), "stumps": STUMPS},
    "lda": {
        "weights": [float(v) for v in lda_w],
        "bias": float(lda_b),
        "means": [[float(v) for v in row] for row in LDA.means],
        "priors": [float(v) for v in LDA.priors],
    },
    "kmeans": {
        "centers": [[float(v) for v in row] for row in KMEANS.cluster_centers],
        "stats": CLUSTER_STATS,
        "distance_quantiles": KMEANS_DIST,
    },
    "autoencoder": {
        "file": "fraud_autoencoder.npz",
        "error_stats": AE_STATS,
        "scale": round(float(AE_SCALE), 6),
        "info": AE.info(),
    },
    "fusion_weights": FUSION_WEIGHTS,
    "calibration": {"a": round(CAL_A, 6), "b": round(CAL_B, 6)},
    "risk_map": {"p_star": round(float(P_STAR), 4), "slope": 0.6, "risk_at_star": 55.0},
    "bands": BANDS,
    "thresholds": THRESHOLDS,
    "metrics": METRICS,
    "samples": {
        "total": int(len(SAMPLES)), "frauds": int(y.sum()),
        "train": int(len(TRAIN_IDX)), "calibrate": int(len(CALIB_IDX)), "test": int(len(TEST_IDX)),
        "fraud_rate": round(float(y.mean()), 4),
    },
}

# ↓ 模型文件路径。
MODEL_PATH = os.path.join(MODEL_DIR, "fraud_model.json")
# ↑ 写出，保留中文并缩进。
with open(MODEL_PATH, "w", encoding="utf-8") as fh:
    # ↑ json.dump。
    json.dump(MODEL, fh, ensure_ascii=False, indent=1)
# ↓ 单独保存一份指标，便于快速查看。
with open(os.path.join(MODEL_DIR, "fraud_metrics.json"), "w", encoding="utf-8") as fh:
    # ↑ 写入指标。
    json.dump(METRICS, fh, ensure_ascii=False, indent=1)

# ↓ 打印保存结果。
print("=" * 68)
print("model saved:", MODEL_PATH)
print("autoencoder saved:", AE_PATH)
print("training finished.")
