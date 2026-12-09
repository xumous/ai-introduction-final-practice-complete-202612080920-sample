# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释、中文报告模板与中文提示，必须使用 UTF-8 保存。
"""
domain.py —— FraudGuard（金融欺诈检测与预警）的业务后端。

整体流水线：
1. 交易流：从 data_seed/transactions.json 读取 221 条演示交易（其中 10 条欺诈），
   按用户游标逐批送入，模拟准实时监控；也支持手工打分与 CSV 导入；
2. 规则引擎：深夜大额、短时间连续交易、地理跳跃、不可能位移、新账户、
   高风险商户、新设备境外、规整金额拆分共 8 条可解释规则；
3. 四类机器学习模型：
   - AdaBoost：35 个决策树桩按错误率加权投票（非线性规则组合）；
   - LDA：线性判别投影，权重可直接解释“哪个特征把风险推高”；
   - K-Means：5 个行为簇，用最近簇的历史欺诈率与到中心的距离衡量异常；
   - Autoencoder：只用正常样本训练，重构误差越大越异常；
4. 融合与校准：五路信号按配置权重融合，经 Platt 校准得到欺诈概率，
   再做一次单调 logit 映射得到 0-100 的运营风险分（默认告警阈值 55）；
5. 告警与复核：风险分达到阈值的交易进入告警队列，分析员可标记“误报/确认欺诈”
   并写入备注；每次复核都会留下审计记录，并影响统计；
6. 调查报告：按告警或汇总生成 Markdown，可在前端打印或下载；
7. 统计、模型卡片、规则阈值调节与管理端总览。

所有接口位于 /api/domain 下，除健康检查外都需要登录；告警与备注按用户归属校验，
管理员可以查看全部数据。所有关键动作写入平台审计日志。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import csv  # ↑ 解析 CSV 导入文件。
import io  # ↑ 把字符串包装成文件对象，交给 csv.DictReader。
import json  # ↑ 读写种子数据、模型分析与告警原因。
import logging  # ↑ 模型缺失或导入出错时写日志。
import math  # ↑ 三角函数、对数、指数、距离与 sigmoid。
import os  # ↑ 拼接资源路径。
import random  # ↑ 手工模拟交易时选择随机账户与字段。

from datetime import datetime, timedelta, timezone  # ↑ 时间解析、滑动窗口与报告时间戳。

import numpy as np  # ↑ 模型推理：标准化、矩阵乘法、距离计算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户、JSON 响应与请求对象。

from . import config, db  # ↑ 资源目录与数据访问层。
from .auth import login_required  # ↑ 业务接口统一要求登录。
from .core import autoencoder  # ↑ 新增的 NumPy 自编码器。

# ↓ 业务蓝图：前缀与平台约定一致，避免与认证/管理接口冲突。
bp = Blueprint("fraud_guard", __name__, url_prefix="/api/domain")

# ↓ 模块日志器：模型加载失败、CSV 行错误等写入日志文件，便于排查。
LOG = logging.getLogger("fraud_guard")


# ----------------------------------------------------------------------
# 一、静态资源加载
# ----------------------------------------------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失、损坏或权限不足时返回默认值。

    为什么必须容错：单文件 EXE 可能被拷贝到缺少 data_seed 的目录，或者模型尚未训练；
    此时应用应降级为规则模式并继续可用，而不是启动即 500。
    """
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↑ UTF-8 读取，保留中文。
        with open(path, "r", encoding="utf-8") as fh:
            # ↑ 解析并返回。
            return json.load(fh)
    except Exception as exc:
        # ↓ 记录警告与原因，便于定位资源路径问题。
        LOG.warning("failed to load %s: %s", path, exc)
        # ↑ 返回调用方给的兜底值。
        return default


# ↓ 账户与地点目录。
ACCOUNT_DOC = _load_json(os.path.join(config.SEED_DIR, "accounts.json"), {})
# ↓ 规则配置（阈值、规则分值、风险权重、融合权重、等级边界）。
RULES_DOC = _load_json(os.path.join(config.SEED_DIR, "rules.json"), {})
# ↓ 欺诈知识语料：用于调查报告里的“类型说明”。
CORPUS_DOC = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"documents": []})
# ↓ 演示交易流。
TX_DOC = _load_json(os.path.join(config.SEED_DIR, "transactions.json"), {"transactions": []})
# ↓ 训练好的模型参数。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "fraud_model.json"), {})

# ↓ 账户列表（保持文件顺序）。
ACCOUNT_LIST = ACCOUNT_DOC.get("accounts", [])
# ↓ 账户索引：按 ID 快速查询。
ACCOUNTS = {row["id"]: row for row in ACCOUNT_LIST}
# ↓ 城市坐标索引。
LOCATIONS = {row["city"]: row for row in ACCOUNT_DOC.get("locations", [])}
# ↓ 商户目录：按类别列出候选商户。
MERCHANTS = ACCOUNT_DOC.get("merchants", {})

# ↓ 默认阈值：来自 rules.json，可被 fg_settings 中的用户调节值覆盖。
DEFAULT_THRESHOLDS = dict(RULES_DOC.get("thresholds", {}))
# ↓ 阈值允许范围：后端也做校验，防止前端传入 0 或负数导致规则异常。
THRESHOLD_LIMITS = RULES_DOC.get("limits", {})
# ↓ 规则元数据索引：代码 → 分值、中英文名称与解释。
RULE_META = {rule.get("code"): rule for rule in RULES_DOC.get("rules", [])}
# ↓ 高风险商户集合。
RISKY_MERCHANTS = set(RULES_DOC.get("risky_merchants", []))
# ↓ 渠道风险分。
CHANNEL_RISK = RULES_DOC.get("channel_risk", {})
# ↓ 商户风险分。
MERCHANT_RISK = RULES_DOC.get("merchant_risk", {})
# ↓ 融合权重（模型文件优先，缺失时用规则文件）。
FUSION_WEIGHTS = MODEL.get("fusion_weights") or RULES_DOC.get("fusion_weights", {})
# ↓ 风险等级边界：默认 medium=45、high=70。
BANDS = MODEL.get("bands") or RULES_DOC.get("bands", {"medium": 45, "high": 70})

# ↓ 演示交易列表（按 JSON 顺序作为“流”的顺序）。
SEED_TRANSACTIONS = TX_DOC.get("transactions", [])
# ↓ 演示交易总数。
SEED_TOTAL = len(SEED_TRANSACTIONS)

# ↓ 特征顺序：必须与训练脚本完全一致。
FEATURES = MODEL.get("features", [
    "amount_log", "amount_ratio", "hour_sin", "hour_cos", "is_night", "is_foreign",
    "geo_log", "velocity", "account_age_log", "device_new", "channel_risk", "merchant_risk",
])
# ↓ 特征展示名：前端条形图与模型卡片使用。
FEATURE_LABELS = MODEL.get("feature_labels", {})

# ↓ 标准化均值。
MODEL_MEAN = np.asarray(MODEL.get("scaler", {}).get("mean", [0.0] * len(FEATURES)), dtype=np.float64)
# ↓ 标准化标准差；缺失时用 1 兜底。
MODEL_STD = np.asarray(MODEL.get("scaler", {}).get("std", [1.0] * len(FEATURES)), dtype=np.float64)
# ↓ 防止标准差为 0 导致除零。
MODEL_STD = np.where(np.abs(MODEL_STD) < 1e-9, 1.0, MODEL_STD)

# ↓ AdaBoost 树桩参数。
ADA_STUMPS = MODEL.get("adaboost", {}).get("stumps", [])
# ↓ LDA 投影方向。
LDA_WEIGHTS = np.asarray(MODEL.get("lda", {}).get("weights", [0.0] * len(FEATURES)), dtype=np.float64)
# ↓ LDA 偏置。
LDA_BIAS = float(MODEL.get("lda", {}).get("bias", 0.0))

# ↓ K-Means 中心（标准化空间）。
KMEANS_CENTERS = np.asarray(MODEL.get("kmeans", {}).get("centers", []), dtype=np.float64)
# ↓ 每个簇的统计画像（欺诈率、平均金额、平均小时、标签）。
KMEANS_STATS = MODEL.get("kmeans", {}).get("stats", [])
# ↓ 距离分位数：用于判断样本离所有簇中心有多远。
KMEANS_DIST = MODEL.get("kmeans", {}).get("distance_quantiles", {"p50": 1.0, "p90": 2.0, "p99": 3.0})

# ↓ 自编码器误差统计。
AE_STATS = MODEL.get("autoencoder", {}).get("error_stats", {})
# ↓ 自编码器误差映射尺度。
AE_SCALE = float(MODEL.get("autoencoder", {}).get("scale", 1.0) or 1.0)
# ↓ 校准参数：p = sigmoid(a * base + b)。
CAL_A = float(MODEL.get("calibration", {}).get("a", 1.0))
CAL_B = float(MODEL.get("calibration", {}).get("b", 0.0))
# ↓ 风险分映射参数：把运营概率阈值映射到 55 分。
RISK_MAP = MODEL.get("risk_map", {"p_star": 0.1, "slope": 0.6, "risk_at_star": 55.0})

# ↓ 自编码器实例：加载失败时保持 None，后续降级。
AE_MODEL = None
# ↓ 尝试加载权重。
try:
    # ↑ 权重文件路径来自模型 JSON；缺省时使用固定文件名。
    _ae_file = MODEL.get("autoencoder", {}).get("file", "fraud_autoencoder.npz")
    # ↑ 拼接模型目录。
    _ae_path = os.path.join(config.MODEL_DIR, _ae_file)
    # ↑ 只有文件存在才加载，避免无意义的异常堆栈。
    if os.path.isfile(_ae_path):
        # ↑ 加载模型。
        AE_MODEL = autoencoder.Autoencoder.load(_ae_path)
        # ↑ 记录成功日志。
        LOG.info("autoencoder loaded: %s", _ae_path)
    else:
        # ↑ 文件缺失时记录警告。
        LOG.warning("autoencoder file missing: %s", _ae_path)
except Exception as exc:
    # ↓ 任何异常都降级，不影响规则与其它模型。
    LOG.warning("autoencoder load failed: %s", exc)

# ↓ 模型是否可用：AdaBoost 与 LDA 参数为空时视为不可用。
MODEL_READY = bool(MODEL) and bool(ADA_STUMPS) and float(np.abs(LDA_WEIGHTS).sum()) > 0


# ----------------------------------------------------------------------
# 二、通用工具：时间、地理、数值与标签
# ----------------------------------------------------------------------

def _iso(dt: datetime) -> str:
    """把 datetime 统一格式化为 UTC ISO 字符串（秒精度、Z 后缀）。"""
    # ↓ 先转为 UTC，再格式化，保证不同输入时区最终一致。
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value) -> datetime:
    """解析 ISO 时间；解析失败时返回当前 UTC 时间，保证流水线不中断。"""
    # ↓ 转字符串并去空格。
    text = str(value or "").strip()
    # ↓ 空值直接返回当前时间。
    if not text:
        # ↑ UTC 当前时间。
        return datetime.now(timezone.utc)
    # ↓ 兼容 Z 后缀：fromisoformat 在 Python 3.11+ 支持，但替换更稳妥。
    normalized = text.replace("Z", "+00:00")
    # ↓ try 解析。
    try:
        # ↑ 解析为 datetime。
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        # ↓ 再尝试几种常见格式（CSV 里可能出现空格分隔）。
        parsed = None
        # ↑ 遍历格式。
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m/%d/%Y %H:%M", "%m/%d/%Y"):
            # ↑ 尝试。
            try:
                # ↑ 解析。
                parsed = datetime.strptime(text, fmt)
                # ↑ 成功即跳出。
                break
            except ValueError:
                # ↓ 继续下一种。
                continue
        # ↓ 全部失败时使用当前时间。
        if parsed is None:
            # ↑ 兜底。
            return datetime.now(timezone.utc)
    # ↓ 没有时区信息时按 UTC 处理。
    if parsed.tzinfo is None:
        # ↑ 附加 UTC。
        parsed = parsed.replace(tzinfo=timezone.utc)
    # ↓ 转 UTC。
    return parsed.astimezone(timezone.utc)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """计算两点间大圆距离（公里），用于地理跳跃与不可能位移。"""
    # ↓ 地球平均半径。
    radius = 6371.0
    # ↓ 纬度差弧度。
    dlat = math.radians(float(lat2) - float(lat1))
    # ↓ 经度差弧度。
    dlon = math.radians(float(lon2) - float(lon1))
    # ↓ Haversine 核心项。
    a = math.sin(dlat / 2.0) ** 2 + math.cos(math.radians(float(lat1))) * math.cos(
        math.radians(float(lat2))) * math.sin(dlon / 2.0) ** 2
    # ↓ 防浮点越界。
    a = min(1.0, max(0.0, a))
    # ↓ 返回距离。
    return 2.0 * radius * math.asin(math.sqrt(a))


def _sigmoid(value) -> float:
    """稳定的 sigmoid：先裁剪到 [-60, 60]，避免 exp 溢出。"""
    # ↓ 转浮点并裁剪。
    z = max(-60.0, min(60.0, float(value)))
    # ↓ 1/(1+e^-z)。
    return 1.0 / (1.0 + math.exp(-z))


def _thresholds() -> dict:
    """读取当前阈值：数据库中的调节值覆盖默认值；非法值自动回退。"""
    # ↓ 先复制默认阈值，避免修改模块级常量。
    merged = dict(DEFAULT_THRESHOLDS)
    # ↓ 尝试从设置表读取 JSON。
    try:
        # ↑ 平台设置表是键值结构，字符串里存 JSON。
        raw = db.get_setting("fg_thresholds", "")
        # ↑ 有值则解析。
        if raw:
            # ↑ 解析为字典。
            stored = json.loads(raw)
            # ↑ 只接受已知键，防止脏数据污染。
            for key in DEFAULT_THRESHOLDS:
                # ↑ 存在则覆盖。
                if key in stored:
                    # ↑ 转换类型。
                    merged[key] = stored[key]
    except Exception as exc:
        # ↓ 解析失败记录日志并使用默认值。
        LOG.warning("invalid stored thresholds: %s", exc)
    # ↓ 逐项做数值与范围校验。
    for key, value in list(merged.items()):
        # ↑ 转浮点；失败则回退默认。
        try:
            number = float(value)
        except (TypeError, ValueError):
            # ↑ 回退。
            merged[key] = DEFAULT_THRESHOLDS.get(key, 0)
            # ↑ 跳过范围检查。
            continue
        # ↑ 整数型阈值（小时、笔数、天数）取整。
        if key in ("night_start", "night_end", "velocity_count", "velocity_window_min", "new_account_days"):
            # ↑ 转整数。
            number = int(round(number))
        # ↑ 读取范围限制。
        limit = THRESHOLD_LIMITS.get(key, {})
        # ↑ 下限。
        low = float(limit.get("min", number))
        # ↑ 上限。
        high = float(limit.get("max", number))
        # ↑ 越界时夹取。
        number = max(low, min(high, number))
        # ↑ 写回。
        merged[key] = int(number) if isinstance(number, int) or key in (
            "night_start", "night_end", "velocity_count", "velocity_window_min", "new_account_days") else float(number)
    # ↓ 返回。
    return merged


def _band_meta(score: float) -> dict:
    """把 0-100 风险分映射为 low/medium/high 等级与颜色。"""
    # ↓ 高风险阈值。
    high = float(BANDS.get("high", 70))
    # ↓ 中风险阈值。
    medium = float(BANDS.get("medium", 45))
    # ↓ 顺序判断。
    if float(score) >= high:
        # ↑ 高。
        return {"key": "high", "en": "High", "zh": "高", "color": "#DC2626"}
    # ↓ 中。
    if float(score) >= medium:
        # ↑ 中。
        return {"key": "medium", "en": "Medium", "zh": "中", "color": "#D97706"}
    # ↓ 低。
    return {"key": "low", "en": "Low", "zh": "低", "color": "#16A34A"}


def _action_for(score: float, band: str, locale: str = "en") -> dict:
    """根据风险分给出处置建议。"""
    # ↓ 达到高风险：立即升级。
    if band == "high":
        # ↑ 返回双语建议。
        return {"en": "Escalate to the fraud operations team immediately and consider a temporary hold.",
                "zh": "立即升级至反欺诈运营团队，并考虑临时冻结交易。"}
    # ↓ 中风险：人工复核。
    if band == "medium":
        # ↑ 返回。
        return {"en": "Assign for manual review within one hour; verify the device and location with the customer.",
                "zh": "安排一小时内人工复核，与客户核实设备与交易地点。"}
    # ↓ 低风险：仅监控。
    return {"en": "Monitor only. No immediate action is required.", "zh": "仅保持监控，暂不需要立即处理。"}


# ----------------------------------------------------------------------
# 三、特征工程与模型打分
# ----------------------------------------------------------------------

def _account_for(account_id: str, city: str = "", country: str = "", age: int = 365) -> dict:
    """获取账户画像；未知账户构造一个保守的临时画像，保证导入数据也能打分。"""
    # ↓ 已知账户直接返回。
    if account_id in ACCOUNTS:
        # ↑ 返回。
        return ACCOUNTS[account_id]
    # ↓ 未知账户：用交易城市作为常住地，典型金额取中性值。
    location = LOCATIONS.get(city) or {}
    # ↓ 返回临时画像。
    return {
        "id": account_id or "UNKNOWN",
        "holder": account_id or "Unknown account",
        "home_city": city or "Hangzhou",
        "home_country": country or location.get("country", ""),
        "account_age_days": int(age or 365),
        "typical_amount": 300,
        "risk_tier": "unknown",
        "usual_devices": [],
        "usual_channels": [],
    }


def _recent_rows(account_id: str, before_iso: str, window_min: int = 90) -> list[dict]:
    """查询同账户在当前交易之前一段时间的交易，用于速率与不可能位移。"""
    # ↓ 交易时间。
    before = _parse_iso(before_iso)
    # ↓ 窗口起点。
    start = _iso(before - timedelta(minutes=max(1, int(window_min))))
    # ↓ 参数化查询：按时间正序返回。
    return db.query(
        "SELECT id, account_id, ts, amount, category, channel, city, country, lat, lon, device "
        "FROM fg_transactions WHERE account_id = ? AND ts >= ? AND ts <= ? ORDER BY ts",
        (account_id, start, before_iso),
    )


def _impossible_travel(tx_dt: datetime, lat: float, lon: float, prior_rows: list[dict]) -> tuple[bool, dict]:
    """判断 60 分钟内是否出现“物理上不可能”的两地交易。"""
    # ↓ 默认不触发。
    best = {"distance_km": 0.0, "minutes": 0.0, "speed_kmh": 0.0, "from_city": ""}
    # ↓ 遍历近期交易。
    for row in prior_rows:
        # ↑ 时间差（分钟）。
        gap = (tx_dt - _parse_iso(row["ts"])).total_seconds() / 60.0
        # ↑ 只考察 0-60 分钟。
        if gap < 0 or gap > 60:
            # ↑ 跳过。
            continue
        # ↑ 距离。
        distance = _haversine_km(float(row.get("lat", 0)), float(row.get("lon", 0)), lat, lon)
        # ↑ 距离太近不算位移。
        if distance < 200:
            # ↑ 跳过。
            continue
        # ↑ 折算速度：gap 为 0 时给一个很大值表示瞬移。
        speed = distance / max(gap / 60.0, 1e-3)
        # ↑ 超过 900 km/h 视为不可能。
        if speed > 900:
            # ↑ 记录证据。
            best = {"distance_km": round(distance, 1), "minutes": round(gap, 1), "speed_kmh": round(speed, 1),
                    "from_city": row.get("city", "")}
            # ↑ 找到一条即可。
            break
    # ↓ 返回是否触发与证据。
    return best["distance_km"] > 0, best


def _feature_vector(tx: dict, acc: dict, prior_rows: list[dict], thresholds: dict) -> tuple[np.ndarray, dict]:
    """把一条交易转换为 12 维特征，并返回解释所需的中间量。"""
    # ↓ 交易时间。
    tx_dt = _parse_iso(tx.get("ts"))
    # ↓ 小时。
    hour = tx_dt.hour
    # ↓ 金额。
    amount = max(0.0, float(tx.get("amount", 0) or 0))
    # ↓ 账户典型金额。
    typical = max(50.0, float(acc.get("typical_amount", 300) or 300))
    # ↓ 常住城市坐标。
    home = LOCATIONS.get(acc.get("home_city", ""), {})
    # ↓ 交易坐标：优先使用交易自带经纬度。
    lat = float(tx.get("lat", 0) or 0)
    # ↑ 经度。
    lon = float(tx.get("lon", 0) or 0)
    # ↓ 如果交易没有坐标但城市已知，用城市坐标补上。
    if (lat == 0 and lon == 0) and tx.get("city") in LOCATIONS:
        # ↑ 城市坐标。
        city_loc = LOCATIONS[tx["city"]]
        # ↑ 纬度。
        lat = float(city_loc["lat"])
        # ↑ 经度。
        lon = float(city_loc["lon"])
    # ↓ 与常住地距离。
    geo_km = _haversine_km(float(home.get("lat", lat)), float(home.get("lon", lon)), lat, lon) if home else 0.0
    # ↓ 是否境外。
    is_foreign = 1.0 if (tx.get("country") or "") and (acc.get("home_country") or "") and str(tx.get("country")) != str(
        acc.get("home_country")) else 0.0
    # ↓ 是否新设备：不在常用设备列表里就是新设备。
    device_new = 0.0 if str(tx.get("device", "")) in acc.get("usual_devices", []) else 1.0
    # ↓ 速率：速度窗口内同账户的历史交易笔数（不含当前这笔）。
    velocity = 0
    # ↑ 速度窗口。
    window_min = int(thresholds.get("velocity_window_min", 10))
    # ↑ 遍历近期交易。
    for row in prior_rows:
        # ↑ 时间差。
        gap = (tx_dt - _parse_iso(row["ts"])).total_seconds() / 60.0
        # ↑ 落在窗口内则计数。
        if 0 <= gap <= window_min:
            # ↑ 计数加一。
            velocity += 1
    # ↓ 不可能位移。
    impossible, impossible_meta = _impossible_travel(tx_dt, lat, lon, prior_rows)
    # ↓ 夜间特征固定用 0-5 点：与训练脚本一致，不随阈值调节漂移。
    is_night = 1.0 if 0 <= hour <= 5 else 0.0
    # ↓ 12 维特征。
    vector = np.asarray([
        math.log1p(amount),  # 金额对数
        amount / typical,  # 金额/画像
        math.sin(2.0 * math.pi * hour / 24.0),  # 小时 sin
        math.cos(2.0 * math.pi * hour / 24.0),  # 小时 cos
        is_night,  # 夜间
        is_foreign,  # 境外
        math.log1p(max(0.0, geo_km)),  # 距离对数
        float(velocity),  # 速率
        math.log1p(max(0, int(tx.get("account_age_days", acc.get("account_age_days", 0)) or 0))),  # 年龄对数
        device_new,  # 新设备
        float(CHANNEL_RISK.get(tx.get("channel", "pos"), 0.3)),  # 渠道风险
        float(MERCHANT_RISK.get(tx.get("category", "retail"), 0.3)),  # 商户风险
    ], dtype=np.float64)
    # ↓ 返回特征与解释元数据。
    return vector, {
        "hour": hour, "amount": amount, "geo_km": geo_km, "is_foreign": is_foreign,
        "device_new": device_new, "velocity": velocity, "impossible": impossible,
        "impossible_meta": impossible_meta, "typ_actual": typical,
    }


def _score_model(x_raw: np.ndarray, rule_score: float) -> dict:
    """运行四类机器学习模型并融合，返回概率、风险分与各模型得分。"""
    # ↓ 标准化。
    xs = (x_raw - MODEL_MEAN) / MODEL_STD
    # ↓ 模型缺失时降级：规则分直接作为风险分。
    if not MODEL_READY:
        # ↑ 返回降级结构。
        return {
            "ada_prob": 0.0, "lda_prob": 0.0, "ae_prob": 0.0, "ae_error": 0.0,
            "cluster_prob": 0.0, "cluster_index": -1, "cluster_distance": 0.0,
            "base": rule_score / 100.0, "probability": rule_score / 100.0,
            "risk_score": float(rule_score), "components": {
                "rules": float(rule_score), "adaboost": 0.0, "lda": 0.0, "autoencoder": 0.0, "cluster": 0.0,
            },
        }
    # ↓ AdaBoost：累加 alpha * ±1。
    margin = 0.0
    # ↑ 逐树桩。
    for stump in ADA_STUMPS:
        # ↑ 特征下标。
        index = int(stump.get("feature", 0))
        # ↑ 阈值。
        threshold = float(stump.get("threshold", 0.0))
        # ↑ 左标签。
        left = int(stump.get("left", 0))
        # ↑ 右标签。
        right = int(stump.get("right", 1))
        # ↑ 预测标签。
        pred = left if xs[index] <= threshold else right
        # ↑ 转 ±1 并乘 alpha。
        margin += float(stump.get("alpha", 0.0)) * (1.0 if pred == 1 else -1.0)
    # ↓ Ada 概率。
    ada_prob = _sigmoid(margin)
    # ↓ LDA 投影得分。
    lda_z = float(xs @ LDA_WEIGHTS + LDA_BIAS)
    # ↑ LDA 概率。
    lda_prob = _sigmoid(lda_z)
    # ↓ 自编码器重构误差。
    ae_error = 0.0
    # ↑ 自编码器存在才计算。
    if AE_MODEL is not None:
        # ↑ 单样本误差。
        ae_error = float(AE_MODEL.score(x_raw.reshape(1, -1))[0])
    # ↓ 误差映射为 0-1 异常分。
    p95 = float(AE_STATS.get("p95", 1.0) or 1.0)
    # ↑ 概率。
    ae_prob = _sigmoid((ae_error - p95) / max(1e-4, AE_SCALE))
    # ↓ K-Means 最近簇。
    cluster_index = -1
    # ↑ 最近距离。
    cluster_distance = 0.0
    # ↑ 聚类风险。
    cluster_prob = 0.0
    # ↓ 有中心才计算。
    if len(KMEANS_CENTERS):
        # ↑ 到每个中心的欧氏距离。
        distances = np.sqrt(((KMEANS_CENTERS - xs) ** 2).sum(axis=1))
        # ↑ 最近中心。
        cluster_index = int(np.argmin(distances))
        # ↑ 最近距离。
        cluster_distance = float(distances[cluster_index])
        # ↑ 该簇历史欺诈率。
        stat = KMEANS_STATS[cluster_index] if cluster_index < len(KMEANS_STATS) else {}
        # ↑ 欺诈率。
        rate = float(stat.get("fraud_rate", 0.0))
        # ↑ 距离尺度。
        scale = max(1e-4, 0.5 * (float(KMEANS_DIST.get("p99", 3.0)) - float(KMEANS_DIST.get("p50", 1.0)) + 1e-6))
        # ↑ 新颖度。
        novelty = _sigmoid((cluster_distance - float(KMEANS_DIST.get("p90", 2.0))) / scale)
        # ↑ 聚类风险 = 历史欺诈率 65% + 新颖度 35%。
        cluster_prob = 0.65 * rate + 0.35 * novelty
    # ↓ 规则分归一。
    rule_part = min(100.0, float(rule_score)) / 100.0
    # ↓ 权重。
    w_rules = float(FUSION_WEIGHTS.get("rules", 0.34))
    # ↑ Ada 权重。
    w_ada = float(FUSION_WEIGHTS.get("adaboost", 0.24))
    # ↑ LDA 权重。
    w_lda = float(FUSION_WEIGHTS.get("lda", 0.10))
    # ↑ AE 权重。
    w_ae = float(FUSION_WEIGHTS.get("autoencoder", 0.20))
    # ↑ 聚类权重。
    w_cluster = float(FUSION_WEIGHTS.get("cluster", 0.12))
    # ↑ 权重和。
    weight_sum = max(1e-9, w_rules + w_ada + w_lda + w_ae + w_cluster)
    # ↓ 基础融合分。
    base = (
                   w_rules * rule_part + w_ada * ada_prob + w_lda * lda_prob + w_ae * ae_prob + w_cluster * cluster_prob) / weight_sum
    # ↓ Platt 校准概率。
    probability = _sigmoid(CAL_A * base + CAL_B)
    # ↓ 风险分映射：单调 logit 平移，让运营点落在 55 分。
    p_star = float(RISK_MAP.get("p_star", 0.1) or 0.1)
    # ↑ 斜率。
    slope = float(RISK_MAP.get("slope", 0.6) or 0.6)
    # ↑ 目标分数。
    risk_at_star = float(RISK_MAP.get("risk_at_star", 55.0) or 55.0)
    # ↑ 防概率端点。
    clipped = min(1.0 - 1e-6, max(1e-6, probability))
    # ↑ 参考 logit。
    star = math.log(p_star / (1.0 - p_star))
    # ↑ 目标中心。
    center = math.log(risk_at_star / (100.0 - risk_at_star))
    # ↑ 风险分。
    risk_score = 100.0 * _sigmoid(slope * (math.log(clipped / (1.0 - clipped)) - star) + center)
    # ↓ 返回所有中间结果。
    return {
        "ada_prob": ada_prob, "lda_prob": lda_prob, "ae_prob": ae_prob, "ae_error": ae_error,
        "ada_margin": margin, "lda_z": lda_z,
        "cluster_prob": cluster_prob, "cluster_index": cluster_index, "cluster_distance": cluster_distance,
        "base": base, "probability": probability, "risk_score": risk_score,
        "components": {
            "rules": float(min(100.0, rule_score)),
            "adaboost": ada_prob * 100.0,
            "lda": lda_prob * 100.0,
            "autoencoder": ae_prob * 100.0,
            "cluster": cluster_prob * 100.0,
        },
    }


# ----------------------------------------------------------------------
# 四、规则引擎
# ----------------------------------------------------------------------

def _rule_reasons(tx: dict, acc: dict, meta: dict, thresholds: dict) -> tuple[list[dict], float]:
    """执行 8 条规则，返回触发原因列表与总分（0-100）。"""
    # ↓ 原因列表。
    reasons = []
    # ↓ 各规则分值。
    points = {code: int(rule.get("points", 0)) for code, rule in RULE_META.items()}
    # ↑ 金额。
    amount = float(tx.get("amount", 0) or 0)
    # ↑ 小时。
    hour = int(meta.get("hour", 0))
    # ↑ 夜间开始。
    night_start = int(thresholds.get("night_start", 0))
    # ↑ 夜间结束。
    night_end = int(thresholds.get("night_end", 5))
    # ↑ 大额阈值。
    large = float(thresholds.get("large_amount", 5000))
    # ↑ 速率阈值。
    velocity_count = int(thresholds.get("velocity_count", 3))
    # ↑ 地理跳跃阈值。
    geo_jump = float(thresholds.get("geo_jump_km", 500))
    # ↑ 新账户天数。
    new_days = int(thresholds.get("new_account_days", 7))

    def add(code: str, evidence_en: str, evidence_zh: str) -> None:
        """把一条规则触发追加到原因列表。"""
        # ↓ 规则元数据。
        rule = RULE_META.get(code, {})
        # ↑ 追加。
        reasons.append({
            "code": code,
            "points": int(points.get(code, 0)),
            "en": rule.get("en", code),
            "zh": rule.get("zh", code),
            "detail_en": rule.get("detail_en", ""),
            "detail_zh": rule.get("detail_zh", ""),
            "evidence_en": evidence_en,
            "evidence_zh": evidence_zh,
        })

    # ↓ R1：深夜大额；支持夜间窗口跨越 0 点。
    in_night = (night_start <= hour <= night_end) if night_start <= night_end else (
            hour >= night_start or hour <= night_end)
    # ↑ 判断。
    if amount >= large and in_night:
        # ↑ 记录。
        add("LARGE_LATE_NIGHT",
            f"{amount:,.2f} at {hour:02d}:00 is above the large-amount threshold {large:,.0f} inside the night window.",
            f"金额 {amount:,.2f} 超过大额阈值 {large:,.0f}，且发生在夜间窗口 {hour:02d} 点。")
    # ↓ R2：短时间连续交易。
    if int(meta.get("velocity", 0)) >= velocity_count:
        # ↑ 记录。
        add("VELOCITY",
            f"{int(meta.get('velocity', 0))} prior transactions in {int(thresholds.get('velocity_window_min', 10))} minutes (threshold {velocity_count}).",
            f"{int(thresholds.get('velocity_window_min', 10))} 分钟内已有 {int(meta.get('velocity', 0))} 笔交易（阈值 {velocity_count} 笔）。")
    # ↓ R3：地理跳跃。
    if float(meta.get("geo_km", 0.0)) >= geo_jump:
        # ↑ 记录。
        add("GEO_JUMP",
            f"The transaction is {float(meta.get('geo_km', 0)):,.0f} km from the account home city (threshold {geo_jump:,.0f} km).",
            f"交易地点距离账户常住城市 {float(meta.get('geo_km', 0)):,.0f} 公里（阈值 {geo_jump:,.0f} 公里）。")
    # ↓ R4：不可能位移。
    if meta.get("impossible"):
        # ↑ 证据。
        info = meta.get("impossible_meta", {})
        # ↑ 记录。
        add("IMPOSSIBLE_TRAVEL",
            f"{info.get('distance_km', 0):,.0f} km in {info.get('minutes', 0):.0f} minutes ({info.get('speed_kmh', 0):,.0f} km/h) from {info.get('from_city', 'another city')}.",
            f"在 {info.get('minutes', 0):.0f} 分钟内从 {info.get('from_city', '另一城市')} 移动 {info.get('distance_km', 0):,.0f} 公里（折合 {info.get('speed_kmh', 0):,.0f} 公里/小时）。")
    # ↓ R5：新账户高额。
    if int(tx.get("account_age_days", acc.get("account_age_days", 365)) or 0) < new_days and amount >= large * 0.5:
        # ↑ 记录。
        add("NEW_ACCOUNT",
            f"Account age {int(tx.get('account_age_days', 0))} days is below {new_days} days, yet the amount reaches {amount:,.2f}.",
            f"账户年龄仅 {int(tx.get('account_age_days', 0))} 天（阈值 {new_days} 天），却出现 {amount:,.2f} 的交易。")
    # ↓ R6：高风险商户。
    if str(tx.get("category", "")) in RISKY_MERCHANTS and amount >= 1000:
        # ↑ 记录。
        add("RISKY_MERCHANT",
            f"Merchant category '{tx.get('category')}' is on the high-risk list and the amount is {amount:,.2f}.",
            f"商户类别“{tx.get('category')}”属于高风险类别，且金额达到 {amount:,.2f}。")
    # ↓ R7：新设备 + 境外。
    if float(meta.get("device_new", 0)) >= 1 and float(meta.get("is_foreign", 0)) >= 1:
        # ↑ 记录。
        add("NEW_DEVICE_FOREIGN",
            f"Device '{tx.get('device')}' is new for this account and the transaction is from {tx.get('country')}.",
            f"设备“{tx.get('device')}”首次出现在该账户，且交易来自境外 {tx.get('country')}。")
    # ↓ R8：规整金额拆分。
    nearest = round(amount / 1000.0) * 1000.0
    # ↑ 判断。
    if amount >= 8000 and abs(amount - nearest) <= max(25.0, amount * 0.01) and str(tx.get("channel", "")) in (
            "transfer", "wire"):
        # ↑ 记录。
        add("STRUCTURING",
            f"{amount:,.2f} is close to the round value {nearest:,.0f} and uses a {tx.get('channel')} channel.",
            f"金额 {amount:,.2f} 接近规整数 {nearest:,.0f}，且使用 {tx.get('channel')} 转账渠道。")
    # ↓ 按分值从高到低排序，前端优先展示最强证据。
    reasons.sort(key=lambda item: item["points"], reverse=True)
    # ↓ 总分封顶 100。
    total = min(100.0, float(sum(item["points"] for item in reasons)))
    # ↓ 返回。
    return reasons, total


# ----------------------------------------------------------------------
# 五、完整分析
# ----------------------------------------------------------------------

# ↓ 五路模型的展示元数据。
COMPONENT_DEFS = {
    "rules": {"en": "Rule engine", "zh": "规则引擎"},
    "adaboost": {"en": "AdaBoost", "zh": "AdaBoost"},
    "lda": {"en": "LDA projection", "zh": "LDA 投影"},
    "autoencoder": {"en": "Autoencoder", "zh": "自编码器"},
    "cluster": {"en": "Behaviour cluster", "zh": "行为聚类"},
}


def _analyze_transaction(tx: dict, acc: dict, prior_rows: list[dict], thresholds: dict) -> dict:
    """对一条交易执行规则 + 四模型 + 融合校准，返回完整可解释分析。"""
    # ↓ 特征与解释元数据。
    x_raw, meta = _feature_vector(tx, acc, prior_rows, thresholds)
    # ↓ 规则原因与规则分。
    reasons, rule_score = _rule_reasons(tx, acc, meta, thresholds)
    # ↓ 模型打分。
    model = _score_model(x_raw, rule_score)
    # ↓ 风险分。
    risk_score = round(float(model["risk_score"]), 1)
    # ↓ 等级。
    band = _band_meta(risk_score)
    # ↓ 告警阈值。
    alert_threshold = float(thresholds.get("alert_threshold", 55))
    # ↓ 是否告警。
    is_alert = risk_score >= alert_threshold
    # ↓ 聚类画像。
    cluster_index = int(model.get("cluster_index", -1))
    # ↑ 簇统计。
    stat = KMEANS_STATS[cluster_index] if 0 <= cluster_index < len(KMEANS_STATS) else {}
    # ↓ 特征偏离：z 分数。
    z_values = (x_raw - MODEL_MEAN) / MODEL_STD
    # ↓ 组件列表。
    components = []
    # ↑ 逐组件。
    for key, label in COMPONENT_DEFS.items():
        # ↑ 追加。
        components.append({
            "key": key, "label": label,
            "score": round(float(model["components"].get(key, 0.0)), 1),
            "weight": round(float(FUSION_WEIGHTS.get(key, 0.0)), 3),
        })
    # ↓ 模型证据说明（双语）。
    notes = []
    # ↑ AdaBoost。
    notes.append({
        "key": "adaboost",
        "en": f"AdaBoost margin {float(model.get('ada_margin', 0.0)):+.2f}; weak-rule vote probability {float(model['ada_prob']) * 100:.1f}%.",
        "zh": f"AdaBoost 加权投票 margin {float(model.get('ada_margin', 0.0)):+.2f}，折算欺诈概率 {float(model['ada_prob']) * 100:.1f}%。",
    })
    # ↑ LDA。
    notes.append({
        "key": "lda",
        "en": f"LDA projection z={float(model.get('lda_z', 0.0)):+.2f}; sigmoid probability {float(model['lda_prob']) * 100:.1f}%.",
        "zh": f"LDA 线性判别投影 z={float(model.get('lda_z', 0.0)):+.2f}，sigmoid 概率 {float(model['lda_prob']) * 100:.1f}%。",
    })
    # ↑ 自编码器。
    notes.append({
        "key": "autoencoder",
        "en": f"Reconstruction error {float(model.get('ae_error', 0.0)):.4f} versus normal p95 {float(AE_STATS.get('p95', 0.0)):.4f}; anomaly score {float(model['ae_prob']) * 100:.1f}%.",
        "zh": f"重构误差 {float(model.get('ae_error', 0.0)):.4f}，正常样本 p95 为 {float(AE_STATS.get('p95', 0.0)):.4f}；异常分 {float(model['ae_prob']) * 100:.1f}%。",
    })
    # ↑ 聚类。
    notes.append({
        "key": "cluster",
        "en": f"Nearest cluster {cluster_index} ({stat.get('label_en', 'n/a')}), distance {float(model.get('cluster_distance', 0.0)):.2f}, historical fraud rate {float(stat.get('fraud_rate', 0.0)) * 100:.1f}%.",
        "zh": f"最近行为簇 {cluster_index}（{stat.get('label_zh', '无')}），距离 {float(model.get('cluster_distance', 0.0)):.2f}，该簇历史欺诈率 {float(stat.get('fraud_rate', 0.0)) * 100:.1f}%。",
    })
    # ↑ 校准链路。
    notes.append({
        "key": "calibration",
        "en": f"Fusion score {float(model['base']):.3f} → calibrated probability {float(model['probability']) * 100:.2f}% → operational risk {risk_score:.1f}/100.",
        "zh": f"融合分 {float(model['base']):.3f} → 校准概率 {float(model['probability']) * 100:.2f}% → 运营风险分 {risk_score:.1f}/100。",
    })
    # ↓ 特征明细：展示原值与 z 分数。
    feature_rows = []
    # ↑ 逐特征。
    for index, key in enumerate(FEATURES):
        # ↑ 标签。
        label = FEATURE_LABELS.get(key, {"en": key, "zh": key})
        # ↑ 原值。
        value = float(x_raw[index]) if index < len(x_raw) else 0.0
        # ↑ z 分数。
        z = float(z_values[index]) if index < len(z_values) else 0.0
        # ↑ 追加。
        feature_rows.append({"key": key, "label": label, "value": round(value, 3), "z": round(z, 3)})
    # ↓ 交易展示结构。
    tx_view = {
        "id": tx.get("id"), "ts": tx.get("ts"), "account_id": tx.get("account_id", acc.get("id")),
        "holder": acc.get("holder", ""), "amount": round(float(tx.get("amount", 0) or 0), 2),
        "currency": tx.get("currency", "USD"), "merchant": tx.get("merchant", ""),
        "category": tx.get("category", ""), "channel": tx.get("channel", ""),
        "city": tx.get("city", ""), "country": tx.get("country", ""),
        "device": tx.get("device", ""),
        "account_age_days": int(tx.get("account_age_days", acc.get("account_age_days", 0)) or 0),
        "source": tx.get("source", "stream"),
    }
    # ↓ 返回完整分析。
    return {
        "transaction": tx_view,
        "risk_score": risk_score,
        "probability": round(float(model["probability"]) * 100.0, 2),
        "band": band,
        "alert_threshold": round(alert_threshold, 1),
        "is_alert": bool(is_alert),
        "rule_score": round(rule_score, 1),
        "reasons": reasons,
        "components": components,
        "model_notes": notes,
        "features": feature_rows,
        "cluster": {
            "index": cluster_index,
            "label": {"en": stat.get("label_en", "n/a"), "zh": stat.get("label_zh", "无")},
            "fraud_rate": round(float(stat.get("fraud_rate", 0.0)), 4),
            "size": int(stat.get("size", 0)),
            "distance": round(float(model.get("cluster_distance", 0.0)), 3),
            "score": round(float(model["components"].get("cluster", 0.0)), 1),
        },
        "fusion": {
            "base": round(float(model["base"]), 4),
            "calibration": {"a": round(CAL_A, 4), "b": round(CAL_B, 4)},
            "weights": FUSION_WEIGHTS,
        },
        "action": _action_for(risk_score, band["key"]),
        "model_ready": MODEL_READY,
        "scored_at": db.now_iso(),
    }


# ----------------------------------------------------------------------
# 六、数据库表与种子
# ----------------------------------------------------------------------

SCHEMA = """
         -- ↓ 交易表：演示流、手工打分与 CSV 导入的交易都存这里。
         CREATE TABLE IF NOT EXISTS fg_transactions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             seed_key
             TEXT
             UNIQUE,
             account_id
             TEXT
             NOT
             NULL,
             ts
             TEXT
             NOT
             NULL,
             amount
             REAL
             NOT
             NULL,
             currency
             TEXT
             NOT
             NULL
             DEFAULT
             'USD',
             merchant
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             category
             TEXT
             NOT
             NULL
             DEFAULT
             'retail',
             channel
             TEXT
             NOT
             NULL
             DEFAULT
             'pos',
             city
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             country
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             lat
             REAL
             NOT
             NULL
             DEFAULT
             0,
             lon
             REAL
             NOT
             NULL
             DEFAULT
             0,
             device
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             account_age_days
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'stream',
             risk_score
             REAL
             NOT
             NULL
             DEFAULT
             0,
             risk_band
             TEXT
             NOT
             NULL
             DEFAULT
             'low',
             analysis_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',
             is_fraud
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             created_at
             TEXT
             NOT
             NULL
         );

-- ↓ 告警表：一条交易对一个用户最多一条告警（UNIQUE 去重）。
         CREATE TABLE IF NOT EXISTS fg_alerts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             transaction_id
             INTEGER
             NOT
             NULL,
             user_id
             INTEGER
             NOT
             NULL,
             risk_score
             REAL
             NOT
             NULL
             DEFAULT
             0,
             band
             TEXT
             NOT
             NULL
             DEFAULT
             'low',
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'open',
             reasons_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',
             created_at
             TEXT
             NOT
             NULL,
             updated_at
             TEXT
             NOT
             NULL,
             UNIQUE
         (
             transaction_id,
             user_id
         )
             );

-- ↓ 复核表：每次误报/确认都追加一条，保留完整历史。
         CREATE TABLE IF NOT EXISTS fg_reviews
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT,
             alert_id
             INTEGER
             NOT
             NULL,
             user_id
             INTEGER
             NOT
             NULL,
             verdict
             TEXT
             NOT
             NULL,
             note
             TEXT
             NOT
             NULL
             DEFAULT
             '',
             created_at
             TEXT
             NOT
             NULL
         );

-- ↓ 流游标表：每个用户独立记录看到第几条演示交易。
         CREATE TABLE IF NOT EXISTS fg_state
         (
             user_id
             INTEGER
             PRIMARY
             KEY,
             cursor
             INTEGER
             NOT
             NULL
             DEFAULT
             0,
             updated_at
             TEXT
             NOT
             NULL
         );

-- ↓ 业务设置表：保存被分析员调节过的阈值 JSON。
         CREATE TABLE IF NOT EXISTS fg_settings
         (
             key
             TEXT
             PRIMARY
             KEY,
             value
             TEXT
             NOT
             NULL
         );

-- ↓ 交易按时间倒序查询。
         CREATE INDEX IF NOT EXISTS idx_fg_tx_time ON fg_transactions(ts DESC);
-- ↓ 交易按账户查询：速率与不可能位移需要。
         CREATE INDEX IF NOT EXISTS idx_fg_tx_account ON fg_transactions(account_id, ts);
-- ↓ 告警按用户与状态查询。
         CREATE INDEX IF NOT EXISTS idx_fg_alerts_user ON fg_alerts(user_id, status, id DESC);
-- ↓ 复核按告警查询。
         CREATE INDEX IF NOT EXISTS idx_fg_reviews_alert ON fg_reviews(alert_id, id DESC); \
         """


def seed(conn) -> None:
    """创建业务表并写入默认阈值；幂等，可重复启动。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)
    # ↓ 查询阈值是否已经存在。
    row = conn.execute("SELECT value FROM fg_settings WHERE key = 'fg_thresholds'").fetchone()
    # ↓ 不存在才写入默认值，避免覆盖分析员调节后的配置。
    if row is None:
        # ↑ 写入 JSON。
        conn.execute("INSERT INTO fg_settings(key, value) VALUES('fg_thresholds', ?)",
                     (json.dumps(DEFAULT_THRESHOLDS, ensure_ascii=False),))
    # ↓ 提交。
    conn.commit()


# ----------------------------------------------------------------------
# 七、交易持久化与告警
# ----------------------------------------------------------------------

def _row_to_tx(row: dict) -> dict:
    """把数据库行转换成分析函数需要的交易字典。"""
    # ↓ 返回常见字段。
    return {
        "id": row.get("id"), "seed_key": row.get("seed_key"), "account_id": row.get("account_id"),
        "ts": row.get("ts"), "amount": float(row.get("amount", 0) or 0), "currency": row.get("currency", "USD"),
        "merchant": row.get("merchant", ""), "category": row.get("category", "retail"),
        "channel": row.get("channel", "pos"), "city": row.get("city", ""), "country": row.get("country", ""),
        "lat": float(row.get("lat", 0) or 0), "lon": float(row.get("lon", 0) or 0),
        "device": row.get("device", ""), "account_age_days": int(row.get("account_age_days", 0) or 0),
        "source": row.get("source", "stream"),
    }


def _insert_transaction(tx: dict) -> dict:
    """插入一条交易并返回数据库行；相同 seed_key 已存在时直接复用。"""
    # ↓ 演示流交易按 seed_key 去重，多用户/重复请求不会重复插入。
    seed_key = tx.get("seed_key")
    # ↑ 有 seed_key 时先查。
    if seed_key:
        # ↑ 查询已有行。
        existing = db.query("SELECT * FROM fg_transactions WHERE seed_key = ?", (seed_key,), one=True)
        # ↑ 已存在直接返回。
        if existing:
            # ↑ 返回。
            return existing
    # ↓ 插入。
    new_id = db.execute(
        "INSERT INTO fg_transactions(seed_key, account_id, ts, amount, currency, merchant, category, channel, city, country, lat, lon, device, account_age_days, source, risk_score, risk_band, analysis_json, is_fraud, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            seed_key, tx.get("account_id", ""), tx.get("ts", db.now_iso()), float(tx.get("amount", 0) or 0),
            tx.get("currency", "USD"), tx.get("merchant", ""), tx.get("category", "retail"),
            tx.get("channel", "pos"), tx.get("city", ""), tx.get("country", ""),
            float(tx.get("lat", 0) or 0), float(tx.get("lon", 0) or 0), tx.get("device", ""),
            int(tx.get("account_age_days", 0) or 0), tx.get("source", "stream"),
            0.0, "low", "{}", 1 if tx.get("fraud") else 0, db.now_iso(),
        ),
    )
    # ↓ 返回新行。
    return db.query("SELECT * FROM fg_transactions WHERE id = ?", (new_id,), one=True)


def _save_score(tx_id: int, analysis: dict) -> None:
    """把风险分、等级与完整分析写回交易行。"""
    # ↓ 更新。
    db.execute(
        "UPDATE fg_transactions SET risk_score = ?, risk_band = ?, analysis_json = ? WHERE id = ?",
        (float(analysis.get("risk_score", 0)), analysis.get("band", {}).get("key", "low"),
         json.dumps(analysis, ensure_ascii=False), int(tx_id)),
    )


def _cached_analysis(row: dict) -> dict | None:
    """读取已缓存的分析结果；空 JSON 或解析失败返回 None。"""
    # ↓ 原始字符串。
    raw = row.get("analysis_json") or ""
    # ↑ 空值表示尚未分析。
    if not raw or raw.strip() in ("", "{}"):
        # ↑ 返回 None。
        return None
    # ↓ 解析。
    try:
        # ↑ 返回。
        return json.loads(raw)
    except Exception:
        # ↑ 解析失败记录日志。
        LOG.warning("bad analysis json for transaction %s", row.get("id"))
        # ↑ 返回 None。
        return None


def _analysis_for_row(row: dict, thresholds: dict) -> dict:
    """获取分析：优先缓存；否则重新计算并写回。"""
    # ↓ 先尝试缓存。
    cached = _cached_analysis(row)
    # ↑ 有缓存直接返回。
    if cached:
        # ↑ 返回。
        return cached
    # ↓ 交易字典。
    tx = _row_to_tx(row)
    # ↓ 账户画像。
    acc = _account_for(tx["account_id"], tx.get("city", ""), tx.get("country", ""), tx.get("account_age_days", 365))
    # ↓ 近期交易（90 分钟，覆盖速率与不可能位移两个窗口）。
    prior = _recent_rows(tx["account_id"], tx["ts"], 90)
    # ↑ 分析。
    analysis = _analyze_transaction(tx, acc, prior, thresholds)
    # ↑ 写回。
    _save_score(tx["id"], analysis)
    # ↑ 返回。
    return analysis


def _ensure_alert(row: dict, analysis: dict) -> int | None:
    """风险达到阈值时创建告警（去重），返回告警 ID；未达阈值返回 None。"""
    # ↓ 阈值。
    threshold = float(analysis.get("alert_threshold", 55))
    # ↑ 未达阈值。
    if float(analysis.get("risk_score", 0)) < threshold:
        # ↑ 返回 None。
        return None
    # ↓ 原因摘要。
    reasons = analysis.get("reasons", [])
    # ↑ 插入；唯一约束保证不会重复。
    db.execute(
        "INSERT OR IGNORE INTO fg_alerts(transaction_id, user_id, risk_score, band, status, reasons_json, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (row["id"], g.user["id"], float(analysis.get("risk_score", 0)),
         analysis.get("band", {}).get("key", "low"), "open",
         json.dumps(reasons, ensure_ascii=False), db.now_iso(), db.now_iso()),
    )
    # ↓ 查询告警 ID。
    alert = db.query("SELECT id FROM fg_alerts WHERE transaction_id = ? AND user_id = ?", (row["id"], g.user["id"]),
                     one=True)
    # ↑ 返回。
    return int(alert["id"]) if alert else None


def _alert_status(alert_id) -> str:
    """读取告警状态；没有告警时返回空串。"""
    # ↓ 无 ID。
    if not alert_id:
        # ↑ 返回空。
        return ""
    # ↓ 查询。
    row = db.query("SELECT status FROM fg_alerts WHERE id = ?", (int(alert_id),), one=True)
    # ↑ 返回状态。
    return row["status"] if row else ""


def _item_from(row: dict, analysis: dict, alert_id) -> dict:
    """把交易行与分析结果压缩成监控表的一行。"""
    # ↓ 交易视图。
    tx = analysis.get("transaction", {})
    # ↑ 返回。
    return {
        "id": row["id"], "seed_key": row.get("seed_key"), "ts": tx.get("ts", row.get("ts")),
        "account_id": tx.get("account_id", row.get("account_id")), "holder": tx.get("holder", ""),
        "amount": tx.get("amount", row.get("amount")), "currency": tx.get("currency", "USD"),
        "merchant": tx.get("merchant", row.get("merchant")), "category": tx.get("category", row.get("category")),
        "channel": tx.get("channel", row.get("channel")), "city": tx.get("city", row.get("city")),
        "country": tx.get("country", row.get("country")), "device": tx.get("device", row.get("device")),
        "account_age_days": tx.get("account_age_days", row.get("account_age_days")),
        "source": row.get("source", "stream"),
        "risk_score": analysis.get("risk_score", 0), "band": analysis.get("band", _band_meta(0)),
        "is_alert": bool(alert_id), "alert_id": alert_id, "alert_status": _alert_status(alert_id),
        "top_reasons": analysis.get("reasons", [])[:3],
        "scored_at": analysis.get("scored_at", ""),
    }


def _cursor() -> int:
    """读取当前用户的流游标。"""
    # ↓ 查询。
    row = db.query("SELECT cursor FROM fg_state WHERE user_id = ?", (g.user["id"],), one=True)
    # ↑ 返回。
    return int(row["cursor"]) if row else 0


def _set_cursor(value: int) -> None:
    """写入当前用户的流游标。"""
    # ↓ UPSERT。
    db.execute(
        "INSERT INTO fg_state(user_id, cursor, updated_at) VALUES(?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET cursor = excluded.cursor, updated_at = excluded.updated_at",
        (g.user["id"], int(value), db.now_iso()),
    )


# ----------------------------------------------------------------------
# 八、手工/随机交易与 CSV 导入
# ----------------------------------------------------------------------

def _random_transaction() -> dict:
    """生成一条随机演示交易：约 35% 概率带可疑特征，便于体验分析流程。"""
    # ↓ 随机账户。
    acc = random.choice(ACCOUNT_LIST) if ACCOUNT_LIST else {"id": "ACC-0000", "home_city": "Hangzhou",
                                                            "home_country": "CN", "age": 365, "typical_amount": 300,
                                                            "usual_devices": []}
    # ↓ 是否可疑。
    suspicious = random.random() < 0.35
    # ↓ 时间：当前时间。
    now = datetime.now(timezone.utc)
    # ↓ 小时：可疑时偏夜间。
    hour = random.randint(0, 5) if suspicious else random.randint(8, 21)
    # ↑ 重设时间。
    ts = now.replace(hour=hour, minute=random.randint(0, 59), second=random.randint(0, 59))
    # ↓ 金额。
    amount = random.uniform(6000, 30000) if suspicious else round(random.uniform(20, 1200), 2)
    # ↓ 类别。
    category = random.choice(["crypto", "gift_cards", "gambling", "wire_transfer"]) if suspicious else random.choice(
        ["grocery", "restaurant", "retail", "transport", "utilities"])
    # ↑ 渠道。
    channel = random.choice(["wire", "transfer"]) if suspicious else random.choice(["pos", "online", "transfer"])
    # ↓ 城市：可疑时境外。
    city = random.choice(["Singapore", "Dubai", "Hong Kong", "London", "New York"]) if suspicious else acc.get(
        "home_city", "Hangzhou")
    # ↑ 城市坐标。
    loc = LOCATIONS.get(city, {})
    # ↓ 商户。
    merchant = random.choice(MERCHANTS.get(category, ["Demo Merchant"]))
    # ↓ 设备。
    device = random.choice(["Unknown Android", "Windows VM", "Unknown iPhone"]) if suspicious else random.choice(
        acc.get("usual_devices", ["Demo Device"]))
    # ↓ 返回交易字典。
    return {
        "account_id": acc.get("id", "ACC-0000"), "ts": _iso(ts), "amount": round(float(amount), 2),
        "currency": "USD", "merchant": merchant, "category": category, "channel": channel,
        "city": city, "country": loc.get("country", acc.get("home_country", "")),
        "lat": loc.get("lat", 0.0), "lon": loc.get("lon", 0.0), "device": device,
        "account_age_days": int(acc.get("account_age_days", 365)), "source": "manual",
    }


def _sanitize_transaction(body: dict) -> dict:
    """把前端/CSV 传入的字段清洗成安全的交易字典。"""
    # ↓ 账户 ID。
    account_id = str(body.get("account_id", "") or "").strip()[:40]
    # ↑ 城市。
    city = str(body.get("city", "") or "").strip()[:60]
    # ↑ 国家：未提供时从城市表补。
    country = str(body.get("country", "") or "").strip().upper()[:8] or LOCATIONS.get(city, {}).get("country", "")
    # ↑ 金额。
    try:
        amount = float(body.get("amount", 0) or 0)
    except (TypeError, ValueError):
        # ↑ 非法金额置 0，由路由报错。
        amount = 0.0
    # ↑ 类别。
    category = str(body.get("category", "retail") or "retail").strip()[:40]
    # ↑ 渠道。
    channel = str(body.get("channel", "pos") or "pos").strip().lower()[:20]
    # ↑ 商户。
    merchant = str(body.get("merchant", "") or "").strip()[:120]
    # ↑ 设备。
    device = str(body.get("device", "") or "").strip()[:80]
    # ↑ 账户年龄。
    try:
        age = int(float(body.get("account_age_days", 365) or 365))
    except (TypeError, ValueError):
        # ↑ 兜底。
        age = 365
    # ↑ 经纬度。
    try:
        lat = float(body.get("lat", 0) or 0)
    except (TypeError, ValueError):
        # ↑ 兜底。
        lat = 0.0
    # ↑ 经度。
    try:
        lon = float(body.get("lon", 0) or 0)
    except (TypeError, ValueError):
        # ↑ 兜底。
        lon = 0.0
    # ↑ 城市坐标补全。
    city_loc = LOCATIONS.get(city, {})
    # ↑ 若未提供坐标则使用城市坐标。
    if lat == 0 and lon == 0 and city_loc:
        # ↑ 纬度。
        lat = float(city_loc.get("lat", 0))
        # ↑ 经度。
        lon = float(city_loc.get("lon", 0))
    # ↑ 时间。
    ts = _iso(_parse_iso(body.get("ts")))
    # ↑ 币种。
    currency = str(body.get("currency", "USD") or "USD").strip().upper()[:8]
    # ↓ 返回。
    return {
        "account_id": account_id or "UNKNOWN", "ts": ts, "amount": round(max(0.0, amount), 2),
        "currency": currency, "merchant": merchant, "category": category, "channel": channel,
        "city": city, "country": country, "lat": lat, "lon": lon, "device": device,
        "account_age_days": max(0, age), "source": str(body.get("source", "manual") or "manual")[:12],
    }


def _csv_rows(text: str) -> tuple[list[dict], list[str]]:
    """解析 CSV 文本，返回清洗后的交易与错误列表。"""
    # ↓ 错误列表。
    errors = []
    # ↓ 读取器：自动识别逗号分隔与表头。
    reader = csv.DictReader(io.StringIO(text))
    # ↑ 结果。
    rows = []
    # ↑ 行号从 2 开始（第 1 行是表头）。
    for index, raw in enumerate(reader, start=2):
        # ↑ 空行跳过。
        if not raw or not any((value or "").strip() for value in raw.values()):
            # ↑ 继续。
            continue
        # ↑ 归一化键名：去空格、转小写。
        item = {(key or "").strip().lower(): value for key, value in raw.items()}
        # ↓ 金额字段。
        amount_text = item.get("amount") or item.get("value") or ""
        # ↑ 解析金额。
        try:
            amount = float(str(amount_text).replace(",", "").strip())
        except ValueError:
            # ↑ 记录错误。
            errors.append(f"row {index}: invalid amount '{amount_text}'")
            # ↑ 跳过。
            continue
        # ↑ 时间字段。
        ts = item.get("ts") or item.get("time") or item.get("timestamp") or item.get("date") or db.now_iso()
        # ↑ 账户 ID。
        account_id = item.get("account_id") or item.get("account") or "UNKNOWN"
        # ↑ 城市。
        city = item.get("city") or item.get("location") or ""
        # ↑ 国家：先从城市表补。
        country = item.get("country") or LOCATIONS.get(city, {}).get("country", "")
        # ↑ 类别。
        category = item.get("category") or item.get("merchant_category") or "retail"
        # ↑ 渠道。
        channel = item.get("channel") or item.get("payment_channel") or "pos"
        # ↑ 商户。
        merchant = item.get("merchant") or item.get("merchant_name") or ""
        # ↑ 设备。
        device = item.get("device") or item.get("device_id") or ""
        # ↑ 账户年龄。
        age_text = item.get("account_age_days") or item.get("account_age") or "365"
        # ↑ 解析年龄。
        try:
            age = int(float(age_text))
        except ValueError:
            # ↑ 兜底。
            age = 365
        # ↑ 经纬度。
        lat = item.get("lat") or 0
        # ↑ 经度。
        lon = item.get("lon") or 0
        # ↑ 清洗。
        tx = _sanitize_transaction({
            "account_id": account_id, "ts": ts, "amount": amount, "city": city, "country": country,
            "category": category, "channel": channel, "merchant": merchant, "device": device,
            "account_age_days": age, "lat": lat, "lon": lon, "source": "import",
        })
        # ↑ 记录。
        rows.append(tx)
        # ↑ 最多 2000 行，防止一次导入拖垮服务。
        if len(rows) >= 2000:
            # ↑ 提示截断。
            errors.append("import limited to the first 2000 rows")
            # ↑ 停止。
            break
    # ↓ 返回。
    return rows, errors


# ----------------------------------------------------------------------
# 九、API：健康、交易流与打分
# ----------------------------------------------------------------------

@bp.get("/ping")
@login_required
def ping():
    """连通性检查：返回模块名与模型状态。"""
    # ↓ 返回。
    return jsonify({"ok": True, "module": "fraud_guard", "user": g.user["username"], "model_ready": MODEL_READY})


@bp.post("/stream")
@login_required
def stream():
    """取下一批演示交易并逐条打分，创建告警；reset=1 时重置演示数据。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↑ 重置。
    if bool(body.get("reset")):
        # ↑ 清空复核、告警、交易与游标。
        db.execute("DELETE FROM fg_reviews")
        # ↑ 告警。
        db.execute("DELETE FROM fg_alerts")
        # ↑ 交易。
        db.execute("DELETE FROM fg_transactions")
        # ↑ 游标。
        db.execute("DELETE FROM fg_state")
        # ↑ 审计。
        db.write_audit("fraud.stream.reset", "demo data cleared")
    # ↑ 批量大小。
    try:
        batch = int(body.get("batch", 8) or 8)
    except (TypeError, ValueError):
        # ↑ 兜底。
        batch = 8
    # ↑ 限制 1-20。
    batch = max(1, min(20, batch))
    # ↑ 当前游标。
    cursor = _cursor()
    # ↑ 结束位置。
    end = min(SEED_TOTAL, cursor + batch)
    # ↑ 阈值只读一次，保证同一批交易使用同一套规则。
    thresholds = _thresholds()
    # ↑ 结果列表。
    items = []
    # ↑ 新增告警数。
    alerts_created = 0
    # ↓ 逐条处理。
    for index in range(cursor, end):
        # ↑ 种子交易。
        seed_tx = SEED_TRANSACTIONS[index]
        # ↑ 确保交易已入库（多用户共享同一条交易）。
        row = _insert_transaction(seed_tx)
        # ↑ 分析。
        analysis = _analysis_for_row(row, thresholds)
        # ↑ 创建当前用户的告警。
        alert_id = _ensure_alert(row, analysis)
        # ↑ 统计新增告警。
        if alert_id and analysis.get("is_alert"):
            # ↑ 只有真正创建时才计数（INSERT OR IGNORE 可能已存在）。
            alerts_created += 1
        # ↑ 追加展示项。
        items.append(_item_from(row, analysis, alert_id))
    # ↓ 更新游标。
    _set_cursor(end)
    # ↑ 审计。
    db.write_audit("fraud.stream", f"batch={len(items)} cursor={end}")
    # ↓ 返回。
    return jsonify({
        "ok": True, "items": items, "cursor": end, "total": SEED_TOTAL,
        "remaining": max(0, SEED_TOTAL - end), "alerts_created": alerts_created,
        "thresholds": thresholds, "exhausted": end >= SEED_TOTAL,
    })


@bp.get("/transactions")
@login_required
def list_transactions():
    """监控页刷新时读取已有交易，支持风险等级、类别、渠道与关键词过滤。"""
    # ↓ 参数。
    band = str(request.args.get("band", "") or "").lower()
    # ↑ 类别。
    category = str(request.args.get("category", "") or "").strip()
    # ↑ 渠道。
    channel = str(request.args.get("channel", "") or "").strip()
    # ↑ 关键词。
    query_text = str(request.args.get("q", "") or "").strip()
    # ↑ 数量。
    try:
        limit = int(request.args.get("limit", 100) or 100)
    except ValueError:
        # ↑ 兜底。
        limit = 100
    # ↑ 限制 1-300。
    limit = max(1, min(300, limit))
    # ↓ 条件与参数。
    where = []
    # ↑ 参数列表。
    args = []
    # ↑ 风险等级范围。
    if band == "high":
        # ↑ 高。
        where.append("t.risk_score >= ?")
        # ↑ 阈值。
        args.append(float(BANDS.get("high", 70)))
    elif band == "medium":
        # ↑ 中。
        where.append("t.risk_score >= ? AND t.risk_score < ?")
        # ↑ 参数。
        args.extend([float(BANDS.get("medium", 45)), float(BANDS.get("high", 70))])
    elif band == "low":
        # ↑ 低。
        where.append("t.risk_score < ?")
        # ↑ 阈值。
        args.append(float(BANDS.get("medium", 45)))
    # ↑ 类别。
    if category:
        # ↑ 条件。
        where.append("t.category = ?")
        # ↑ 参数。
        args.append(category)
    # ↑ 渠道。
    if channel:
        # ↑ 条件。
        where.append("t.channel = ?")
        # ↑ 参数。
        args.append(channel)
    # ↑ 关键词：商户、账户、城市、设备。
    if query_text:
        # ↑ 模糊条件。
        where.append("(t.merchant LIKE ? OR t.account_id LIKE ? OR t.city LIKE ? OR t.device LIKE ?)")
        # ↑ 参数。
        like = "%" + query_text + "%"
        # ↑ 四个位置。
        args.extend([like, like, like, like])
    # ↓ 拼接 WHERE。
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    # ↑ 查询：左连接当前用户的告警，拿到状态。
    args_query = [g.user["id"]] + args + [limit]
    # ↑ SQL 字符串（表名与字段均为常量，无注入风险）。
    rows = db.query(
        "SELECT t.*, a.id AS alert_id, a.status AS alert_status FROM fg_transactions t "
        "LEFT JOIN fg_alerts a ON a.transaction_id = t.id AND a.user_id = ? " + clause +
        " ORDER BY t.ts DESC, t.id DESC LIMIT ?",
        tuple(args_query),
    )
    # ↓ 阈值。
    thresholds = _thresholds()
    # ↑ 组装。
    items = []
    # ↑ 逐行。
    for row in rows:
        # ↑ 分析（缓存应该存在）。
        analysis = _analysis_for_row(row, thresholds)
        # ↑ 追加。
        items.append(_item_from(row, analysis, row.get("alert_id")))
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "thresholds": thresholds, "bands": BANDS})


@bp.get("/transactions/<int:tx_id>")
@login_required
def transaction_detail(tx_id: int):
    """读取单笔交易的完整分析，供监控页详情抽屉使用。"""
    # ↓ 查询交易。
    row = db.query("SELECT * FROM fg_transactions WHERE id = ?", (tx_id,), one=True)
    # ↑ 不存在。
    if not row:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Transaction not found."}), 404
    # ↑ 当前用户对该交易的告警（如果有）。
    alert = db.query("SELECT id, status FROM fg_alerts WHERE transaction_id = ? AND user_id = ?", (tx_id, g.user["id"]),
                     one=True)
    # ↑ 分析。
    analysis = _analysis_for_row(row, _thresholds())
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "transaction": _row_to_tx(row),
        "analysis": analysis,
        "alert": alert,
    })


@bp.post("/analyze")
@login_required
def analyze():
    """分析一条交易：body 为空或 random=true 时生成随机交易，否则使用传入字段。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↑ 随机模式。
    if bool(body.get("random")) or not body.get("amount"):
        # ↑ 生成。
        tx = _random_transaction()
    else:
        # ↑ 清洗。
        tx = _sanitize_transaction(body)
        # ↑ 金额必须大于 0。
        if tx["amount"] <= 0:
            # ↑ 返回 400。
            return jsonify(
                {"ok": False, "error": "invalid_amount", "message": "Amount must be greater than zero."}), 400
    # ↑ 入库。
    row = _insert_transaction(tx)
    # ↑ 账户画像。
    acc = _account_for(tx["account_id"], tx.get("city", ""), tx.get("country", ""), tx.get("account_age_days", 365))
    # ↑ 近期交易（分析前查询，排除自己）。
    prior = _recent_rows(tx["account_id"], tx["ts"], 90)
    # ↑ 分析。
    analysis = _analyze_transaction(tx, acc, prior, _thresholds())
    # ↑ 写回风险。
    _save_score(row["id"], analysis)
    # ↑ 创建告警。
    alert_id = _ensure_alert(row, analysis)
    # ↑ 审计。
    db.write_audit("fraud.analyze", f"tx={row['id']} risk={analysis['risk_score']} alert={alert_id}")
    # ↓ 返回。
    return jsonify({"ok": True, "transaction_id": row["id"], "alert_id": alert_id, "analysis": analysis})


@bp.post("/import")
@login_required
def import_csv():
    """导入 CSV 文本：逐行清洗、入库、打分，并创建告警。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↑ CSV 文本。
    text = str(body.get("csv", "") or "")
    # ↑ 空内容。
    if not text.strip():
        # ↑ 400。
        return jsonify({"ok": False, "error": "empty", "message": "CSV content is empty."}), 400
    # ↑ 体积上限 2MB，防止误传大文件。
    if len(text) > 2_000_000:
        # ↑ 413。
        return jsonify({"ok": False, "error": "too_large", "message": "CSV exceeds 2 MB."}), 413
    # ↑ 解析。
    rows, errors = _csv_rows(text)
    # ↑ 没有有效行。
    if not rows:
        # ↑ 返回错误。
        return jsonify({"ok": False, "error": "no_rows", "message": "No valid rows found.", "errors": errors[:20]}), 400
    # ↑ 阈值只读一次。
    thresholds = _thresholds()
    # ↑ 结果。
    results = []
    # ↑ 告警数。
    alerts = 0
    # ↓ 逐条。
    for tx in rows:
        # ↑ 入库。
        row = _insert_transaction(tx)
        # ↑ 分析。
        analysis = _analysis_for_row(row, thresholds)
        # ↑ 告警。
        alert_id = _ensure_alert(row, analysis)
        # ↑ 统计。
        if alert_id:
            # ↑ 计数。
            alerts += 1
        # ↑ 记录摘要。
        results.append({
            "transaction_id": row["id"], "account_id": tx["account_id"], "amount": tx["amount"],
            "risk_score": analysis["risk_score"], "band": analysis["band"], "alert_id": alert_id,
        })
    # ↑ 审计。
    db.write_audit("fraud.import", f"rows={len(rows)} alerts={alerts}")
    # ↓ 返回。
    return jsonify({"ok": True, "imported": len(rows), "alerts": alerts, "errors": errors[:50], "items": results[:50]})


# ----------------------------------------------------------------------
# 十、告警、复核与报告
# ----------------------------------------------------------------------

def _owned_alert(alert_id: int) -> dict | None:
    """读取告警并校验归属：普通用户只能访问自己的告警，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM fg_alerts WHERE id = ?", (alert_id,), one=True)
    # ↑ 不存在。
    if not row:
        # ↑ 返回 None。
        return None
    # ↑ 管理员放行。
    if g.user["role"] == "admin":
        # ↑ 返回。
        return row
    # ↑ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↑ 无权。
        return None
    # ↑ 返回。
    return row


def _top_reasons(raw: str) -> list[dict]:
    """解析告警原因 JSON，返回前三条；解析失败返回空列表。"""
    # ↓ 解析。
    try:
        # ↑ 结果。
        data = json.loads(raw or "[]")
        # ↑ 必须是列表。
        return data[:3] if isinstance(data, list) else []
    except Exception:
        # ↑ 失败返回空。
        return []


@bp.get("/alerts")
@login_required
def list_alerts():
    """告警队列：按状态过滤；管理员可用 all=1 查看全部用户。"""
    # ↓ 状态。
    status = str(request.args.get("status", "") or "").strip()
    # ↑ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↑ 数量。
    try:
        limit = int(request.args.get("limit", 100) or 100)
    except ValueError:
        # ↑ 兜底。
        limit = 100
    # ↑ 限制。
    limit = max(1, min(300, limit))
    # ↓ 条件。
    where = []
    # ↑ 参数。
    args = []
    # ↑ 非管理员只看自己的。
    if not show_all:
        # ↑ 条件。
        where.append("a.user_id = ?")
        # ↑ 参数。
        args.append(g.user["id"])
    # ↑ 状态过滤。
    if status in ("open", "false_positive", "confirmed"):
        # ↑ 条件。
        where.append("a.status = ?")
        # ↑ 参数。
        args.append(status)
    # ↓ 拼接。
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    # ↑ 查询。
    rows = db.query(
        "SELECT a.*, t.ts, t.amount, t.currency, t.merchant, t.category, t.channel, t.city, t.country, t.device, t.account_id "
        "FROM fg_alerts a JOIN fg_transactions t ON t.id = a.transaction_id " + clause +
        " ORDER BY a.id DESC LIMIT ?",
        tuple(args + [limit]),
    )
    # ↓ 结构。
    items = []
    # ↑ 逐条。
    for row in rows:
        # ↑ 追加。
        items.append({
            "id": row["id"], "transaction_id": row["transaction_id"], "risk_score": row["risk_score"],
            "band": _band_meta(row["risk_score"]), "status": row["status"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "ts": row["ts"], "amount": row["amount"], "currency": row["currency"],
            "merchant": row["merchant"], "category": row["category"], "channel": row["channel"],
            "city": row["city"], "country": row["country"], "device": row["device"], "account_id": row["account_id"],
            "top_reasons": _top_reasons(row["reasons_json"]),
        })
    # ↓ 状态计数（当前用户或全部）。
    count_where = "" if show_all else "WHERE user_id = " + str(int(g.user["id"]))
    # ↑ 原始计数。
    counts = db.query(
        "SELECT status, COUNT(*) AS c FROM fg_alerts " + count_where + " GROUP BY status"
    )
    # ↓ 汇总。
    summary = {"open": 0, "false_positive": 0, "confirmed": 0}
    # ↑ 填充。
    for item in counts:
        # ↑ 已知状态。
        if item["status"] in summary:
            # ↑ 赋值。
            summary[item["status"]] = int(item["c"])
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "summary": summary, "bands": BANDS})


@bp.get("/alerts/<int:alert_id>")
@login_required
def alert_detail(alert_id: int):
    """告警详情：交易、完整分析、复核历史。"""
    # ↓ 归属校验。
    alert = _owned_alert(alert_id)
    # ↑ 不存在或无权。
    if not alert:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
    # ↑ 交易。
    row = db.query("SELECT * FROM fg_transactions WHERE id = ?", (alert["transaction_id"],), one=True)
    # ↑ 分析。
    analysis = _analysis_for_row(row, _thresholds()) if row else {}
    # ↑ 复核记录。
    reviews = db.query(
        "SELECT id, user_id, verdict, note, created_at FROM fg_reviews WHERE alert_id = ? ORDER BY id DESC",
        (alert_id,))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "alert": {
            "id": alert["id"], "transaction_id": alert["transaction_id"], "risk_score": alert["risk_score"],
            "band": _band_meta(alert["risk_score"]), "status": alert["status"],
            "reasons": analysis.get("reasons", []),
            "created_at": alert["created_at"], "updated_at": alert["updated_at"],
        },
        "transaction": _row_to_tx(row) if row else {},
        "analysis": analysis,
        "reviews": reviews,
    })


@bp.post("/alerts/<int:alert_id>/review")
@login_required
def review_alert(alert_id: int):
    """复核告警：标记误报或确认欺诈，并保存分析员备注。"""
    # ↓ 归属校验。
    alert = _owned_alert(alert_id)
    # ↑ 不存在。
    if not alert:
        # ↑ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
    # ↑ 请求体。
    body = request.get_json(silent=True) or {}
    # ↑ 结论。
    verdict = str(body.get("verdict", "") or "").strip()
    # ↑ 只允许两种结论。
    if verdict not in ("false_positive", "confirmed"):
        # ↑ 400。
        return jsonify(
            {"ok": False, "error": "bad_verdict", "message": "Verdict must be false_positive or confirmed."}), 400
    # ↑ 备注。
    note = str(body.get("note", "") or "").strip()[:1000]
    # ↑ 更新告警。
    db.execute("UPDATE fg_alerts SET status = ?, updated_at = ? WHERE id = ?", (verdict, db.now_iso(), alert_id))
    # ↑ 插入复核记录。
    db.execute(
        "INSERT INTO fg_reviews(alert_id, user_id, verdict, note, created_at) VALUES(?,?,?,?,?)",
        (alert_id, g.user["id"], verdict, note, db.now_iso()),
    )
    # ↑ 审计。
    db.write_audit("fraud.review", f"alert={alert_id} verdict={verdict}")
    # ↑ 返回。
    return jsonify({"ok": True, "alert_id": alert_id, "status": verdict, "note": note, "updated_at": db.now_iso()})


# ↓ 规则代码到语料文档的映射：报告中的“类型说明”来自可检索知识库。
CODE_TO_DOC = {
    "LARGE_LATE_NIGHT": ("D01", "D02"), "NEW_DEVICE_FOREIGN": ("D01", "D02"),
    "VELOCITY": ("D03", "D04"), "GEO_JUMP": ("D05", "D06"), "IMPOSSIBLE_TRAVEL": ("D05", "D06"),
    "NEW_ACCOUNT": ("D07", "D08"), "STRUCTURING": ("D07", "D08"), "RISKY_MERCHANT": ("D09", "D10"),
}


def _typology_note(codes: list[str], locale: str) -> str:
    """按触发的规则代码检索语料，返回一段适合当前语言的类型说明。"""
    # ↓ 语料索引。
    docs = {doc.get("id"): doc for doc in CORPUS_DOC.get("documents", [])}
    # ↑ 选择文档 ID：中文用第二项，英文用第一项。
    doc_id = None
    # ↑ 单条规则优先用专属文档。
    if codes:
        # ↑ 取分值最高的代码对应的文档。
        pair = CODE_TO_DOC.get(codes[0])
        # ↑ 存在则选择。
        if pair:
            # ↑ 语言选择。
            doc_id = pair[1] if locale == "zh" else pair[0]
    # ↑ 多条规则或没有映射时使用融合说明。
    if not doc_id:
        # ↑ 选择。
        doc_id = "D12" if locale == "zh" else "D11"
    # ↑ 文档。
    doc = docs.get(doc_id, {})
    # ↑ 文本。
    return str(doc.get("text", ""))[:900]


def _status_label(status: str, locale: str) -> str:
    """告警状态的中英文名称。"""
    # ↓ 映射。
    table = {
        "open": {"en": "Open", "zh": "待复核"},
        "false_positive": {"en": "False positive", "zh": "误报"},
        "confirmed": {"en": "Confirmed fraud", "zh": "确认欺诈"},
    }
    # ↑ 返回。
    return table.get(status, {"en": status, "zh": status})[locale]


def _report_header(locale: str) -> list[str]:
    """报告头部通用信息。"""
    # ↓ 返回行。
    return [
        "# " + ("FraudGuard 调查报告" if locale == "zh" else "FraudGuard Investigation Report"),
        "",
        ("- **生成时间 / Generated:** " + db.now_iso()),
        ("- **分析员 / Analyst:** " + str(g.user.get("display_name") or g.user.get("username") or "")),
        "",
    ]


def _report_alert(alert: dict, row: dict, analysis: dict, locale: str) -> tuple[str, str]:
    """生成单条告警的 Markdown 报告，返回 (标题, 正文)。"""
    # ↓ 交易。
    tx = _row_to_tx(row)
    # ↑ 状态。
    status = alert["status"]
    # ↑ 风险等级。
    band = _band_meta(alert["risk_score"])
    # ↑ 报告标题。
    title = ("欺诈调查报告 · 告警 #" if locale == "zh" else "Fraud investigation report · Alert #") + str(alert["id"])
    # ↓ 最新复核。
    review = db.query("SELECT verdict, note, created_at FROM fg_reviews WHERE alert_id = ? ORDER BY id DESC LIMIT 1",
                      (alert["id"],), one=True)
    # ↑ 原因。
    reasons = analysis.get("reasons", [])
    # ↑ 代码。
    codes = [item.get("code") for item in reasons]
    # ↑ 类型说明。
    typology = _typology_note(codes, locale)
    # ↓ 行集合。
    lines = _report_header(locale)
    # ↑ 案件摘要。
    lines += [
        "## " + ("案件摘要" if locale == "zh" else "Case summary"),
        "",
        ("- " + ("交易" if locale == "zh" else "Transaction") + ": `" + str(tx.get("id")) + "`"),
        ("- " + ("账户" if locale == "zh" else "Account") + ": " + str(tx.get("account_id"))),
        ("- " + ("金额" if locale == "zh" else "Amount") + ": " + f"{float(tx.get('amount', 0)):,.2f} " + str(
            tx.get("currency", "USD"))),
        ("- " + ("商户" if locale == "zh" else "Merchant") + ": " + str(tx.get("merchant")) + " · " + str(
            tx.get("category"))),
        ("- " + ("渠道" if locale == "zh" else "Channel") + ": " + str(tx.get("channel"))),
        ("- " + ("地点" if locale == "zh" else "Location") + ": " + str(tx.get("city")) + ", " + str(
            tx.get("country"))),
        ("- " + ("设备" if locale == "zh" else "Device") + ": " + str(tx.get("device"))),
        ("- " + ("账户年龄" if locale == "zh" else "Account age") + ": " + str(tx.get("account_age_days")) + (
            " 天" if locale == "zh" else " days")),
        ("- " + ("交易时间" if locale == "zh" else "Transaction time") + ": " + str(tx.get("ts"))),
        "",
        "## " + ("风险评估" if locale == "zh" else "Risk assessment"),
        "",
        ("- " + (
            "风险分" if locale == "zh" else "Risk score") + ": **" + f"{float(alert['risk_score']):.1f}/100** (" + (
             band["zh"] if locale == "zh" else band["en"]) + ")"),
        ("- " + (
            "校准概率" if locale == "zh" else "Calibrated probability") + ": " + f"{float(analysis.get('probability', 0)):.2f}%"),
        ("- " + (
            "告警阈值" if locale == "zh" else "Alert threshold") + ": " + f"{float(analysis.get('alert_threshold', 0)):.1f}"),
        ("- " + ("当前状态" if locale == "zh" else "Current status") + ": **" + _status_label(status, locale) + "**"),
        "",
        "## " + ("触发原因" if locale == "zh" else "Triggered reasons"),
        "",
    ]
    # ↓ 无原因时的说明。
    if not reasons:
        # ↑ 追加。
        lines.append("- " + (
            "没有规则被触发，风险主要来自模型组合信号。" if locale == "zh" else "No rule fired; the risk comes from the model ensemble."))
    # ↑ 逐条原因。
    for item in reasons:
        # ↑ 名称。
        name = item.get("zh") if locale == "zh" else item.get("en")
        # ↑ 证据。
        evidence = item.get("evidence_zh") if locale == "zh" else item.get("evidence_en")
        # ↑ 追加。
        lines.append(f"- **{item.get('code')} · {name}** (+{item.get('points')}) — {evidence}")
    # ↑ 模型证据。
    lines += ["", "## " + ("模型证据" if locale == "zh" else "Model evidence"), "",
              "| " + ("模型" if locale == "zh" else "Model") + " | " + (
                  "得分" if locale == "zh" else "Score") + " | " + ("权重" if locale == "zh" else "Weight") + " |",
              "|---|---|---|"]
    # ↑ 逐组件。
    for comp in analysis.get("components", []):
        # ↑ 名称。
        label = comp.get("label", {}).get(locale, comp.get("key"))
        # ↑ 追加行。
        lines.append(f"| {label} | {float(comp.get('score', 0)):.1f} | {float(comp.get('weight', 0)):.2f} |")
    # ↑ 说明。
    lines += ["", "**" + ("模型说明" if locale == "zh" else "Model notes") + "**", ""]
    # ↑ 逐条。
    for note in analysis.get("model_notes", []):
        # ↑ 追加。
        lines.append("- " + str(note.get(locale, note.get("en", ""))))
    # ↑ 类型说明。
    lines += ["", "## " + ("欺诈类型说明" if locale == "zh" else "Fraud typology"), "", typology]
    # ↑ 分析员结论。
    lines += ["", "## " + ("分析员结论" if locale == "zh" else "Analyst decision"), ""]
    # ↑ 有复核。
    if review:
        # ↑ 结论。
        lines.append("- " + _status_label(review["verdict"], locale) + " (" + str(review["created_at"]) + ")")
        # ↑ 备注。
        lines.append("- " + ("备注" if locale == "zh" else "Note") + ": " + (
                review.get("note") or ("无" if locale == "zh" else "none")))
    else:
        # ↑ 未复核。
        lines.append("- " + ("尚未复核，等待分析员处理。" if locale == "zh" else "Not reviewed yet."))
    # ↑ 建议。
    action = analysis.get("action", {})
    lines += ["", "## " + ("处置建议" if locale == "zh" else "Recommended action"), "",
              "- " + str(action.get(locale, action.get("en", "")))]
    # ↑ 局限性。
    lines += [
        "", "## " + ("局限性" if locale == "zh" else "Limitations"), "",
        ("- " + ("本报告由离线模型生成，训练数据为合成数据，不能替代真实反欺诈调查。" if locale == "zh"
                 else "- This report is generated by an offline model trained on synthetic data and does not replace a real fraud investigation.")),
        ("- " + ("风险分是排序与运营工具，不是法律结论；请结合客户沟通与资金流向继续核实。" if locale == "zh"
                 else "- The risk score is a ranking and operational tool, not a legal conclusion. Verify with the customer and the money flow.")),
        "",
    ]
    # ↓ 返回。
    return title, "\n".join(lines)


def _report_summary(locale: str) -> tuple[str, str]:
    """生成告警组合汇总报告。"""
    # ↓ 当前用户的告警。
    alerts = db.query(
        "SELECT a.*, t.amount, t.merchant, t.category, t.account_id FROM fg_alerts a "
        "JOIN fg_transactions t ON t.id = a.transaction_id WHERE a.user_id = ? ORDER BY a.id DESC LIMIT 20",
        (g.user["id"],),
    )
    # ↑ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM fg_alerts WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↑ 高风险。
    high = db.query("SELECT COUNT(*) AS c FROM fg_alerts WHERE user_id = ? AND risk_score >= ?",
                    (g.user["id"], float(BANDS.get("high", 70))), one=True)["c"]
    # ↑ 状态统计。
    confirmed = \
        db.query("SELECT COUNT(*) AS c FROM fg_alerts WHERE user_id = ? AND status = 'confirmed'", (g.user["id"],),
                 one=True)["c"]
    # ↑ 误报。
    false_positive = \
        db.query("SELECT COUNT(*) AS c FROM fg_alerts WHERE user_id = ? AND status = 'false_positive'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 标题。
    title = "欺诈监控周报" if locale == "zh" else "Fraud monitoring summary"
    # ↓ 行。
    lines = _report_header(locale)
    # ↑ 概览。
    lines += [
        "## " + ("告警概览" if locale == "zh" else "Alert overview"),
        "",
        ("- " + ("告警总数" if locale == "zh" else "Total alerts") + ": " + str(total)),
        ("- " + ("高风险" if locale == "zh" else "High risk") + ": " + str(high)),
        ("- " + ("确认欺诈" if locale == "zh" else "Confirmed") + ": " + str(confirmed)),
        ("- " + ("误报" if locale == "zh" else "False positives") + ": " + str(false_positive)),
        "",
        "## " + ("最近告警" if locale == "zh" else "Recent alerts"),
        "",
        "| # | " + ("账户" if locale == "zh" else "Account") + " | " + (
            "金额" if locale == "zh" else "Amount") + " | " + ("风险" if locale == "zh" else "Risk") + " | " + (
            "状态" if locale == "zh" else "Status") + " |",
        "|---|---|---|---|---|",
    ]
    # ↑ 逐条。
    for alert in alerts:
        # ↑ 追加。
        lines.append(
            f"| {alert['id']} | {alert['account_id']} | {float(alert['amount']):,.2f} | {float(alert['risk_score']):.1f} | {_status_label(alert['status'], locale)} |")
    # ↑ 模型指标。
    metrics = MODEL.get("metrics", {}).get("fusion", {})
    # ↑ 追加。
    lines += [
        "", "## " + ("模型指标" if locale == "zh" else "Model metrics"), "",
        ("- " + (
            "精确率 / 召回率 / F1" if locale == "zh" else "Precision / recall / F1") + f": {metrics.get('precision', 0):.3f} / {metrics.get('recall', 0):.3f} / {metrics.get('f1', 0):.3f}"),
        ("- " + ("AUC" if locale == "zh" else "AUC") + f": {metrics.get('auc', 0):.3f}"),
        "",
    ]
    # ↑ 建议。
    lines += [
        "## " + ("建议" if locale == "zh" else "Recommendations"), "",
        ("- " + (
            "优先处理高风险且尚未复核的告警。" if locale == "zh" else "- Work the high-risk alerts that are still open first.")),
        ("- " + (
            "若误报集中在同一条规则，考虑提高该规则阈值。" if locale == "zh" else "- If false positives concentrate on one rule, raise that threshold.")),
        "",
    ]
    # ↓ 返回。
    return title, "\n".join(lines)


@bp.get("/report")
@login_required
def report():
    """生成调查报告：alert_id 生成单案报告，transaction_id 生成单笔报告，否则生成汇总。"""
    # ↓ 语言。
    locale = "zh" if request.args.get("locale") == "zh" else "en"
    # ↑ 告警 ID。
    alert_id = request.args.get("alert_id")
    # ↑ 交易 ID。
    transaction_id = request.args.get("transaction_id")
    # ↓ 单案报告。
    if alert_id:
        # ↑ 解析 ID。
        try:
            aid = int(alert_id)
        except ValueError:
            # ↑ 400。
            return jsonify({"ok": False, "error": "bad_id", "message": "Invalid alert id."}), 400
        # ↑ 归属校验。
        alert = _owned_alert(aid)
        # ↑ 不存在。
        if not alert:
            # ↑ 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
        # ↑ 交易。
        row = db.query("SELECT * FROM fg_transactions WHERE id = ?", (alert["transaction_id"],), one=True)
        # ↑ 分析。
        analysis = _analysis_for_row(row, _thresholds())
        # ↑ 生成。
        title, markdown = _report_alert(alert, row, analysis, locale)
    # ↓ 单笔交易报告。
    elif transaction_id:
        # ↑ 解析。
        try:
            tid = int(transaction_id)
        except ValueError:
            # ↑ 400。
            return jsonify({"ok": False, "error": "bad_id", "message": "Invalid transaction id."}), 400
        # ↑ 交易。
        row = db.query("SELECT * FROM fg_transactions WHERE id = ?", (tid,), one=True)
        # ↑ 不存在。
        if not row:
            # ↑ 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Transaction not found."}), 404
        # ↑ 分析。
        analysis = _analysis_for_row(row, _thresholds())
        # ↑ 构造一个临时告警结构，复用单案报告模板。
        pseudo = {"id": "TX-" + str(tid), "status": "open", "risk_score": analysis.get("risk_score", 0)}
        # ↑ 生成。
        title, markdown = _report_alert(pseudo, row, analysis, locale)
    # ↓ 汇总报告。
    else:
        # ↑ 生成。
        title, markdown = _report_summary(locale)
    # ↑ 审计。
    db.write_audit("fraud.report", f"alert={alert_id} tx={transaction_id} locale={locale}")
    # ↓ 返回。
    return jsonify({"ok": True, "title": title, "markdown": markdown, "generated_at": db.now_iso(), "locale": locale})


# ----------------------------------------------------------------------
# 十一、统计、模型、规则与管理端
# ----------------------------------------------------------------------

def _risk_bins(rows: list[dict]) -> list[dict]:
    """把交易风险分切进 0-20/20-40/.../80-100 五个区间。"""
    # ↓ 区间定义。
    bins = [("0-20", 0, 20), ("20-40", 20, 40), ("40-60", 40, 60), ("60-80", 60, 80), ("80-100", 80, 101)]
    # ↓ 结果。
    result = []
    # ↑ 逐区间统计。
    for label, low, high in bins:
        # ↑ 数量。
        count = sum(1 for row in rows if low <= float(row.get("risk_score", 0)) < high)
        # ↑ 追加。
        result.append({"label": label, "count": count})
    # ↓ 返回。
    return result


@bp.get("/stats")
@login_required
def stats():
    """监控统计：风险分布、类别/商户、小时×星期热力图、告警状态与模型指标。"""
    # ↓ 阈值。
    thresholds = _thresholds()
    # ↑ 全部交易。
    rows = db.query(
        "SELECT id, ts, amount, merchant, category, channel, risk_score, risk_band, is_fraud FROM fg_transactions")
    # ↑ 交易总数。
    total = len(rows)
    # ↑ 告警总数。
    alert_total = db.query("SELECT COUNT(*) AS c FROM fg_alerts WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↑ 高风险交易数。
    high = sum(1 for row in rows if float(row["risk_score"]) >= float(BANDS.get("high", 70)))
    # ↑ 平均风险。
    avg_risk = round(float(np.mean([float(row["risk_score"]) for row in rows])), 2) if rows else 0.0
    # ↓ 告警状态。
    status_rows = db.query("SELECT status, COUNT(*) AS c FROM fg_alerts WHERE user_id = ? GROUP BY status",
                           (g.user["id"],))
    # ↑ 状态字典。
    status_counts = {"open": 0, "false_positive": 0, "confirmed": 0}
    # ↑ 填充。
    for item in status_rows:
        # ↑ 已知状态。
        if item["status"] in status_counts:
            # ↑ 赋值。
            status_counts[item["status"]] = int(item["c"])
    # ↓ 类别聚合。
    category_map = {}
    # ↑ 渠道聚合。
    channel_map = {}
    # ↑ 商户聚合。
    merchant_map = {}
    # ↑ 热力图：24 小时 × 7 天。
    heat = [[0 for _ in range(24)] for _ in range(7)]
    # ↓ 逐行。
    for row in rows:
        # ↑ 类别。
        cat = row["category"] or "unknown"
        # ↑ 累计。
        entry = category_map.setdefault(cat, {"category": cat, "count": 0, "high": 0, "amount": 0.0, "risk": 0.0})
        # ↑ 计数。
        entry["count"] += 1
        # ↑ 金额。
        entry["amount"] += float(row["amount"])
        # ↑ 风险累计。
        entry["risk"] += float(row["risk_score"])
        # ↑ 高风险计数。
        if float(row["risk_score"]) >= float(BANDS.get("high", 70)):
            # ↑ 计数。
            entry["high"] += 1
        # ↑ 渠道。
        chan = row["channel"] or "unknown"
        # ↑ 累计。
        channel_map[chan] = channel_map.get(chan, 0) + 1
        # ↑ 商户。
        merchant = row["merchant"] or "unknown"
        # ↑ 商户累计。
        m_entry = merchant_map.setdefault(merchant, {"merchant": merchant, "count": 0, "risk": 0.0})
        # ↑ 计数。
        m_entry["count"] += 1
        # ↑ 风险。
        m_entry["risk"] += float(row["risk_score"])
        # ↓ 时间解析。
        dt = _parse_iso(row["ts"])
        # ↑ 热力图累加。
        heat[dt.weekday()][dt.hour] += 1
    # ↓ 类别结果。
    by_category = []
    # ↑ 逐项。
    for entry in category_map.values():
        # ↑ 追加。
        by_category.append({
            "category": entry["category"], "count": entry["count"], "high": entry["high"],
            "amount": round(entry["amount"], 2), "avg_risk": round(entry["risk"] / max(1, entry["count"]), 1),
        })
    # ↑ 按数量排序。
    by_category.sort(key=lambda item: item["count"], reverse=True)
    # ↓ 商户结果。
    merchants = []
    # ↑ 逐项。
    for entry in merchant_map.values():
        # ↑ 追加。
        merchants.append({"merchant": entry["merchant"], "count": entry["count"],
                          "avg_risk": round(entry["risk"] / max(1, entry["count"]), 1)})
    # ↑ 按数量排序。
    merchants.sort(key=lambda item: item["count"], reverse=True)
    # ↓ 热力图数据：ECharts 需要 [hour, weekday, value]。
    heat_data = []
    # ↑ 逐天。
    for day in range(7):
        # ↑ 逐小时。
        for hour in range(24):
            # ↑ 追加。
            heat_data.append([hour, day, heat[day][hour]])
    # ↓ 最近告警。
    recent = db.query(
        "SELECT a.id, a.risk_score, a.status, a.created_at, t.account_id, t.amount, t.merchant "
        "FROM fg_alerts a JOIN fg_transactions t ON t.id = a.transaction_id "
        "WHERE a.user_id = ? ORDER BY a.id DESC LIMIT 8",
        (g.user["id"],),
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "transactions": total, "alerts": alert_total, "high_risk": high,
            "avg_risk": avg_risk, "alert_rate": round(alert_total / max(1, total), 4),
            "seed_total": SEED_TOTAL,
        },
        "status": status_counts,
        "risk_distribution": _risk_bins(rows),
        "by_category": by_category,
        "by_channel": [{"channel": key, "count": value} for key, value in
                       sorted(channel_map.items(), key=lambda item: item[1], reverse=True)],
        "merchants": merchants[:12],
        "heatmap": {"hours": list(range(24)), "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                    "data": heat_data},
        "recent_alerts": recent,
        "model": MODEL.get("metrics", {}).get("fusion", {}),
        "bands": BANDS,
        "thresholds": thresholds,
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：指标、特征、权重、聚类画像与自编码器结构。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "ready": MODEL_READY,
        "name": "FraudGuard five-signal ensemble",
        "version": MODEL.get("version", "1.0"),
        "trained_at": MODEL.get("trained_at", ""),
        "samples": MODEL.get("samples", {}),
        "metrics": MODEL.get("metrics", {}),
        "features": [{"key": key, "label": FEATURE_LABELS.get(key, {"en": key, "zh": key})} for key in FEATURES],
        "fusion_weights": FUSION_WEIGHTS,
        "calibration": MODEL.get("calibration", {}),
        "risk_map": RISK_MAP,
        "bands": BANDS,
        "clusters": KMEANS_STATS,
        "autoencoder": MODEL.get("autoencoder", {}),
        "thresholds": _thresholds(),
    })


@bp.get("/rules")
@login_required
def rules_info():
    """读取规则配置与当前阈值。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "thresholds": _thresholds(),
        "defaults": DEFAULT_THRESHOLDS,
        "limits": THRESHOLD_LIMITS,
        "rules": RULES_DOC.get("rules", []),
        "fusion_weights": FUSION_WEIGHTS,
        "bands": BANDS,
    })


@bp.post("/rules")
@login_required
def update_rules():
    """更新阈值：按范围校验后保存到 fg_settings，影响后续分析。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↑ 传入的阈值。
    incoming = body.get("thresholds") or {}
    # ↑ 当前值。
    current = _thresholds()
    # ↑ 更新数量。
    changed = 0
    # ↓ 逐项。
    for key, value in incoming.items():
        # ↑ 只接受已知键。
        if key not in DEFAULT_THRESHOLDS:
            # ↑ 跳过。
            continue
        # ↑ 解析数值。
        try:
            number = float(value)
        except (TypeError, ValueError):
            # ↑ 跳过非法值。
            continue
        # ↑ 整数键。
        if key in ("night_start", "night_end", "velocity_count", "velocity_window_min", "new_account_days"):
            # ↑ 转整数。
            number = int(round(number))
        # ↑ 范围。
        limit = THRESHOLD_LIMITS.get(key, {})
        # ↑ 夹取。
        number = max(float(limit.get("min", number)), min(float(limit.get("max", number)), number))
        # ↑ 写回。
        current[key] = int(number) if key in (
            "night_start", "night_end", "velocity_count", "velocity_window_min", "new_account_days") else float(number)
        # ↑ 计数。
        changed += 1
    # ↓ 保存。
    db.execute(
        "INSERT INTO fg_settings(key, value) VALUES('fg_thresholds', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (json.dumps(current, ensure_ascii=False),))
    # ↑ 审计。
    db.write_audit("fraud.rules.update", f"changed={changed}")
    # ↓ 返回。
    return jsonify({"ok": True, "thresholds": current, "changed": changed})


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的告警、复核、交易与模型概况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↑ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 用户维度统计。
    per_user = db.query(
        "SELECT u.id, u.username, u.display_name, COUNT(a.id) AS total, "
        "SUM(CASE WHEN a.status='open' THEN 1 ELSE 0 END) AS open_count, "
        "SUM(CASE WHEN a.status='confirmed' THEN 1 ELSE 0 END) AS confirmed_count, "
        "SUM(CASE WHEN a.status='false_positive' THEN 1 ELSE 0 END) AS false_count "
        "FROM users u LEFT JOIN fg_alerts a ON a.user_id = u.id GROUP BY u.id ORDER BY total DESC"
    )
    # ↑ 全部告警。
    all_alerts = db.query(
        "SELECT a.id, a.risk_score, a.status, a.created_at, t.account_id, t.amount, t.merchant, u.username "
        "FROM fg_alerts a JOIN fg_transactions t ON t.id = a.transaction_id JOIN users u ON u.id = a.user_id "
        "ORDER BY a.id DESC LIMIT 30"
    )
    # ↑ 复核记录。
    recent_reviews = db.query(
        "SELECT r.id, r.verdict, r.note, r.created_at, u.username, r.alert_id FROM fg_reviews r "
        "JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 20"
    )
    # ↑ 交易总数。
    tx_count = db.query("SELECT COUNT(*) AS c FROM fg_transactions", one=True)["c"]
    # ↑ 告警总数。
    alert_count = db.query("SELECT COUNT(*) AS c FROM fg_alerts", one=True)["c"]
    # ↑ 用户数。
    user_count = db.query("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    # ↑ 复核总数。
    review_count = db.query("SELECT COUNT(*) AS c FROM fg_reviews", one=True)["c"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {"users": user_count, "transactions": tx_count, "alerts": alert_count, "reviews": review_count,
                   "seed_total": SEED_TOTAL},
        "per_user": per_user,
        "recent_alerts": all_alerts,
        "recent_reviews": recent_reviews,
        "model": MODEL.get("metrics", {}).get("fusion", {}),
    })


# ----------------------------------------------------------------------
# 十二、注册
# ----------------------------------------------------------------------

def register(app) -> None:
    """把业务蓝图挂到 Flask 应用。"""
    # ↓ 注册。
    app.register_blueprint(bp)
