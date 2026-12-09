# -*- coding: utf-8 -*-
"""domain/engine.py —— “金融欺诈检测与预警智能体”的业务大脑。

真实业务背景：
    支付机构每天要处理海量交易，人工逐笔看是不可能的。风控系统要做的不是“判断对错”，
    而是把有限的人工审核时间分配给最可疑的那一小部分交易，并且给出“为什么可疑”的证据，
    这样调查员才敢处置、监管才认可。

用到的 AI / 算法（课程知识点映射）：
1. 逻辑回归：用 7 个可解释特征训练二分类风险模型，输出 0~1 的风险概率，
   权重直接告诉调查员“哪个特征在推动风险”；
2. Z-Score 异常检测：对交易金额做标准化，超过 2 个标准差就标记为统计异常；
3. 规则引擎：深夜大额、异地、短时多次失败等业务规则，作为模型之外的第二道防线
   （模型会漂移，硬规则不会）；
4. K-Means 聚类：把交易按“金额-时段-距离-设备年龄”聚成 4 群，用客群解释“这笔交易像谁”，
   帮助调查员发现新型团伙作案模式。

工程约定：
- 数据由固定种子合成（120 笔、约 8% 欺诈），每次启动完全一致，便于课堂复现；
- 运行期不联网；
- 所有文案成对给出 *_en / *_zh；
- 统一响应 {"ok": True, "data": ...}。
"""

# ---------------------------------------------------------------- 标准库与共享库
import math  # 距离与 odds 计算
import random  # 固定种子合成交易数据
import threading  # 预警队列会被多线程请求读写
import time  # 记录检测耗时
from datetime import datetime, timedelta  # 生成交易时间戳
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

from core.mini_ai import (  # 复用公共机器学习实现
    logistic_regression_fit,  # 逻辑回归训练
    logistic_predict_proba,  # 逻辑回归预测
    accuracy, confusion_matrix, precision_recall_f1,  # 评估指标
    kmeans_fit, silhouette_score, mean, std,  # 聚类与统计
)
from core.ai_logic import zscore_anomalies  # Z-Score 异常检测

bp = Blueprint("fraud_engine", __name__)  # 蓝图（挂到 /api 下）

# ---------------------------------------------------------------------------
# 一、合成交易数据（固定种子，结果可复现）
# ---------------------------------------------------------------------------
CATEGORIES = [  # 商户类别与基础风险权重
    ("grocery", "超市生鲜", 0.05),  # 低风险
    ("restaurant", "餐饮", 0.08),  # 低风险
    ("fuel", "加油", 0.12),  # 低风险
    ("utility", "生活缴费", 0.06),  # 低风险
    ("apparel", "服饰百货", 0.18),  # 中风险
    ("electronics", "数码家电", 0.42),  # 中高风险
    ("travel", "机票酒店", 0.36),  # 中高风险
    ("gift_card", "礼品卡", 0.78),  # 高风险（易变现）
    ("digital_goods", "虚拟商品", 0.85),  # 高风险
    ("crypto", "加密货币", 0.92),  # 最高风险
]  # 类别表结束

CATEGORY_NAME = {code: {"en": code.replace("_", " ").title(), "zh": zh}
                 for code, zh, _ in CATEGORIES}  # 类别显示名
CATEGORY_RISK = {code: risk for code, _, risk in CATEGORIES}  # 类别风险分

FRAUD_COUNT = 10  # 欺诈样本数量（120 条中占 8.3%）
TOTAL_COUNT = 120  # 交易总数
BASE_TIME = datetime(2026, 12, 7, 0, 0, 0)  # 数据时间基准


def _synthesize_transactions():  # 合成 120 笔交易
    """返回按时间排序的交易列表；前 FRAUD_COUNT 笔用欺诈模板生成。"""
    rnd = random.Random(42)  # 固定种子，保证可复现
    fraud_indices = set(rnd.sample(range(TOTAL_COUNT), FRAUD_COUNT))  # 随机挑出欺诈样本位置
    rows = []  # 结果容器
    for index in range(TOTAL_COUNT):  # 逐笔生成
        if index in fraud_indices:  # 欺诈模板
            hour = rnd.choice([0, 1, 2, 3, 4, 5, 23])  # 深夜/凌晨集中
            amount = round(rnd.uniform(900, 6400), 2)  # 大额
            code = rnd.choice(["digital_goods", "crypto", "gift_card", "electronics"])  # 高风险类别
            distance = round(rnd.uniform(120, 2600), 1)  # 异地
            device_age = rnd.randint(0, 6)  # 新设备
            failed = rnd.randint(2, 6)  # 多次失败尝试
            label = 1  # 标记为欺诈
        else:  # 正常模板
            hour = rnd.choices([7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21],
                               weights=[2, 4, 5, 5, 5, 6, 5, 5, 5, 5, 6, 7, 7, 5, 3])[0]  # 白天为主
            amount = round(max(6.0, rnd.gauss(180, 240)), 2)  # 小额、长尾
            code = rnd.choices([c for c, _, risk in CATEGORIES if risk < 0.5],
                               weights=[10, 12, 8, 8, 6, 3, 3])[0]  # 低风险类别为主
            distance = round(abs(rnd.gauss(6, 10)), 1)  # 常驻地附近
            device_age = rnd.randint(20, 1400)  # 老设备
            failed = rnd.choices([0, 1, 2], weights=[80, 17, 3])[0]  # 很少失败
            label = 0  # 正常
        minutes = index * 83 % (24 * 60)  # 均匀铺开在一天内
        moment = BASE_TIME + timedelta(days=index % 7, minutes=minutes)  # 7 天窗口
        rows.append({  # 单笔交易
            "id": "TXN-%04d" % (index + 1),  # 交易号
            "ts": moment.strftime("%Y-%m-%d %H:%M"),  # 时间戳
            "hour": moment.hour,  # 小时（特征）
            "amount": amount,  # 金额
            "category": code,  # 商户类别
            "distance_km": distance,  # 与常用地距离
            "device_age_days": device_age,  # 设备使用天数
            "failed_attempts": failed,  # 近 10 分钟失败次数
            "is_fraud": label,  # 事后真值（仅用于评估）
        })  # 单笔结束
    rows.sort(key=lambda item: item["ts"])  # 按时间升序
    for position, row in enumerate(rows):  # 重排交易号
        row["id"] = "TXN-%04d" % (position + 1)  # 保持时间顺序可读
    # 让数据“不要那么干净”：真实风控里总有一批正常交易长得很可疑（出差、大件、
    # 换新手机），也总有一两笔欺诈藏在正常区间里。加入这种重叠后，指标才是可信的，
    # 而不是“100% 准确率”这种一眼就知道是数据泄漏的假结果。
    normal_idx = [i for i, row in enumerate(rows) if row["is_fraud"] == 0]  # 正常样本下标
    fraud_idx = [i for i, row in enumerate(rows) if row["is_fraud"] == 1]  # 欺诈样本下标
    for i in rnd.sample(normal_idx, 6):  # 六笔“看起来可疑”的正常交易
        rows[i]["amount"] = round(rnd.uniform(650, 1600), 2)  # 金额偏高（出差/买大件）
        rows[i]["distance_km"] = round(rnd.uniform(70, 190), 1)  # 轻度异地
        rows[i]["failed_attempts"] = rnd.choice([1, 2])  # 偶发失败
        rows[i]["device_age_days"] = rnd.randint(6, 25)  # 刚换设备
    for i in rnd.sample(fraud_idx, 2):  # 两笔“伪装成正常”的欺诈
        rows[i]["amount"] = round(rnd.uniform(220, 520), 2)  # 金额不高
        rows[i]["distance_km"] = round(rnd.uniform(15, 60), 1)  # 距离不远
        rows[i]["failed_attempts"] = rnd.choice([0, 1])  # 没有失败记录
        rows[i]["device_age_days"] = rnd.randint(30, 90)  # 设备不算新
    return rows  # 返回数据


TRANSACTIONS = _synthesize_transactions()  # 全局数据（只读）

# 特征定义：名称、取值函数、解释（用于权重展示与特征贡献）
FEATURES = [  # 7 个可解释特征
    {"key": "amount", "en": "Amount (scaled /5000)", "zh": "金额（/5000）",
     "how_en": "Larger payments move more money out of the account.",
     "how_zh": "金额越大，一旦欺诈损失越大。",
     "fn": lambda t: min(1.5, t["amount"] / 5000.0)},
    {"key": "night", "en": "Night window (23:00-06:00)", "zh": "深夜时段（23:00-06:00）",
     "how_en": "Card testing and account takeover concentrate at night.",
     "how_zh": "盗刷与撞卡集中在深夜，持卡人不易察觉。",
     "fn": lambda t: 1.0 if (t["hour"] <= 5 or t["hour"] >= 23) else 0.0},
    {"key": "distance", "en": "Distance from usual area (/3000 km)", "zh": "异地距离（/3000 公里）",
     "how_en": "Impossible travel is a strong fraud signal.",
     "how_zh": "短时间内异地消费往往意味着卡片已被复制。",
     "fn": lambda t: min(1.0, t["distance_km"] / 3000.0)},
    {"key": "new_device", "en": "New device (30-day freshness)", "zh": "新设备（30 天新鲜度）",
     "how_en": "Fraudsters use fresh devices to avoid device fingerprints.",
     "how_zh": "欺诈者倾向使用全新设备规避指纹识别。",
     "fn": lambda t: max(0.0, (30 - t["device_age_days"]) / 30.0)},
    {"key": "failed", "en": "Failed attempts (/6)", "zh": "失败次数（/6）",
     "how_en": "Repeated failures look like credential guessing.",
     "how_zh": "连续失败很像在试探密码或额度。",
     "fn": lambda t: min(1.0, t["failed_attempts"] / 6.0)},
    {"key": "category", "en": "Merchant category risk", "zh": "商户类别风险",
     "how_en": "Gift cards, virtual goods and crypto are easy to cash out.",
     "how_zh": "礼品卡、虚拟商品与加密货币容易变现。",
     "fn": lambda t: CATEGORY_RISK[t["category"]]},
    {"key": "hour_shift", "en": "Deviation from usual hour", "zh": "时段偏离度",
     "how_en": "A payment at an hour you never use is unusual.",
     "how_zh": "在你从不消费的时段发生交易，本身就是异常。",
     "fn": lambda t: min(1.0, abs(t["hour"] - 14) / 14.0)},
]  # 特征表结束

FEATURE_KEYS = [f["key"] for f in FEATURES]  # 特征键顺序


# ---------------------------------------------------------------------------
# 二、模型训练（模块加载时完成一次，毫秒级）
# ---------------------------------------------------------------------------

def _feature_vector(txn):  # 把一个交易变成特征向量
    """按 FEATURES 的顺序取值，保证训练与推理完全一致。"""
    return [float(f["fn"](txn)) for f in FEATURES]  # 返回 7 维向量


X_ALL = [_feature_vector(t) for t in TRANSACTIONS]  # 全量特征
Y_ALL = [t["is_fraud"] for t in TRANSACTIONS]  # 全量标签
MODEL = logistic_regression_fit(X_ALL, Y_ALL, lr=0.35, epochs=1200, l2=0.0015)  # 训练逻辑回归
WEIGHTS = [round(w, 4) for w in MODEL["w"]]  # 权重（可解释性）
BIAS = round(MODEL["b"], 4)  # 偏置
SCORES = [round(logistic_predict_proba(MODEL, x), 4) for x in X_ALL]  # 每笔的模型概率
PREDS = [1 if s >= 0.5 else 0 for s in SCORES]  # 阈值 0.5 的硬分类

# 评估指标：准确率、精确率、召回率、F1 与混淆矩阵（在训练集上，用于课堂讲解而非泛化声明）
ACCURACY = round(accuracy(Y_ALL, PREDS), 4)  # 准确率
PRF = precision_recall_f1(Y_ALL, PREDS, positive=1)  # 精确率/召回率/F1
CONFUSION = confusion_matrix(Y_ALL, PREDS, labels=[0, 1])  # 混淆矩阵

# Z-Score 异常检测：金额与异地距离两条序列各自标准化
AMOUNTS = [t["amount"] for t in TRANSACTIONS]  # 金额序列
AMOUNT_MEAN = round(mean(AMOUNTS), 2)  # 金额均值
AMOUNT_STD = round(std(AMOUNTS), 2)  # 金额标准差
AMOUNT_Z = [round((a - AMOUNT_MEAN) / (AMOUNT_STD or 1.0), 3) for a in AMOUNTS]  # 每笔的 z 分数
DIST_Z = [round((t["distance_km"] - mean([d["distance_km"] for d in TRANSACTIONS]))
                / (std([d["distance_km"] for d in TRANSACTIONS]) or 1.0), 3) for t in TRANSACTIONS]  # 距离 z 分数
Z_FLAGGED = {index for index, _, _ in zscore_anomalies(AMOUNTS, threshold=2.0)}  # 金额异常下标集合

# K-Means：按 4 个数值维度把交易分群（每维先缩放到 0~1，避免量纲主导距离）
CLUSTER_X = [[min(1.5, t["amount"] / 5000.0), t["hour"] / 24.0,
              min(1.0, t["distance_km"] / 3000.0), min(1.0, t["device_age_days"] / 1400.0)] for t in
             TRANSACTIONS]  # 聚类输入
CLUSTER_MODEL = kmeans_fit(CLUSTER_X, k=4, iterations=80, seed=7)  # 训练 K-Means
CLUSTER_LABELS = CLUSTER_MODEL["labels"]  # 每笔所属簇
SILHOUETTE = round(silhouette_score(CLUSTER_X, CLUSTER_LABELS), 4)  # 轮廓系数（聚类质量）

# ---------------------------------------------------------------------------
# 三、规则引擎与风险打分
# ---------------------------------------------------------------------------
RULES = [  # 业务规则（硬约束）
    {"id": "night_large", "weight": 0.34,
     "en": "High-value payment at night", "zh": "深夜大额交易",
     "test": lambda t: (t["hour"] <= 5 or t["hour"] >= 23) and t["amount"] >= 1000,
     "evidence_en": "Amount %.0f at %02d:00 — outside the customer's normal window.",
     "evidence_zh": "金额 %.0f 元发生在 %02d 点，超出该客户常用时段。"},
    {"id": "cross_region", "weight": 0.22,
     "en": "Payment far from the usual area", "zh": "异地消费",
     "test": lambda t: t["distance_km"] >= 200,
     "evidence_en": "%.0f km away from the usual location.",
     "evidence_zh": "与常用地相距 %.0f 公里。"},
    {"id": "failed_burst", "weight": 0.26,
     "en": "Repeated failed attempts in a short window", "zh": "短时多次失败",
     "test": lambda t: t["failed_attempts"] >= 3,
     "evidence_en": "%d failed attempts within 10 minutes.",
     "evidence_zh": "10 分钟内失败 %d 次。"},
    {"id": "fresh_device", "weight": 0.18,
     "en": "Brand-new device with a large amount", "zh": "新设备 + 大额",
     "test": lambda t: t["device_age_days"] <= 7 and t["amount"] >= 500,
     "evidence_en": "Device is only %d days old while paying %.0f.",
     "evidence_zh": "设备仅启用 %d 天，却支付了 %.0f 元。"},
    {"id": "cash_out_category", "weight": 0.16,
     "en": "Easy-to-cash-out merchant category", "zh": "易变现商户类别",
     "test": lambda t: CATEGORY_RISK[t["category"]] >= 0.78,
     "evidence_en": "Category risk %.2f — gift cards, virtual goods and crypto are cash-out channels.",
     "evidence_zh": "类别风险 %.2f：礼品卡、虚拟商品与加密货币是常见变现通道。"},
    {"id": "round_amount", "weight": 0.10,
     "en": "Suspiciously round amount", "zh": "整数金额",
     "test": lambda t: t["amount"] >= 2000 and abs(t["amount"] % 500) < 0.01,
     "evidence_en": "Round amount %.0f often indicates manual structuring.",
     "evidence_zh": "整数金额 %.0f 常见于人工拆分转账。"},
]  # 规则表结束

RISK_LEVELS = [  # 风险等级阈值
    {"id": "critical", "min": 0.80, "en": "Critical", "zh": "极高"},
    {"id": "high", "min": 0.60, "en": "High", "zh": "高"},
    {"id": "medium", "min": 0.35, "en": "Medium", "zh": "中"},
    {"id": "low", "min": 0.00, "en": "Low", "zh": "低"},
]  # 阈值表结束


def _level(score):  # 分数 -> 等级
    """返回等级对象（含双语名）。"""
    for level in RISK_LEVELS:  # 从高到低匹配
        if score >= level["min"]:  # 命中
            return level  # 返回
    return RISK_LEVELS[-1]  # 兜底


def _rules_for(txn, index):  # 命中规则列表
    """返回命中的规则（含证据文本），供详情页与报告使用。"""
    hits = []  # 结果
    for rule in RULES:  # 遍历规则
        if not rule["test"](txn):  # 未命中
            continue  # 跳过
        if rule["id"] in ("night_large", "fresh_device"):  # 需要金额参数
            evidence_en = rule["evidence_en"] % (txn["amount"], txn["hour"])  # 英文证据
            evidence_zh = rule["evidence_zh"] % (txn["amount"], txn["hour"])  # 中文证据
        elif rule["id"] == "cross_region":  # 需要距离
            evidence_en = rule["evidence_en"] % txn["distance_km"]  # 英文
            evidence_zh = rule["evidence_zh"] % txn["distance_km"]  # 中文
        elif rule["id"] == "failed_burst":  # 需要失败次数
            evidence_en = rule["evidence_en"] % txn["failed_attempts"]  # 英文
            evidence_zh = rule["evidence_zh"] % txn["failed_attempts"]  # 中文
        elif rule["id"] == "cash_out_category":  # 需要类别风险
            evidence_en = rule["evidence_en"] % CATEGORY_RISK[txn["category"]]  # 英文
            evidence_zh = rule["evidence_zh"] % CATEGORY_RISK[txn["category"]]  # 中文
        else:  # 整数金额
            evidence_en = rule["evidence_en"] % txn["amount"]  # 英文
            evidence_zh = rule["evidence_zh"] % txn["amount"]  # 中文
        hits.append({"id": rule["id"], "en": rule["en"], "zh": rule["zh"], "weight": rule["weight"],
                     "evidence_en": evidence_en, "evidence_zh": evidence_zh})  # 记录
    return hits  # 返回


def _cluster_profile(cluster_id):  # 簇画像
    """返回该簇的规模、金额/时段/距离/设备均值与双语标签。"""
    members = [t for i, t in enumerate(TRANSACTIONS) if CLUSTER_LABELS[i] == cluster_id]  # 成员
    if not members:  # 空簇
        return {"id": cluster_id, "size": 0, "label_en": "Empty cluster", "label_zh": "空簇",
                "avg_amount": 0, "night_share": 0, "avg_distance": 0, "fraud_share": 0}  # 兜底
    avg_amount = mean([t["amount"] for t in members])  # 平均金额
    night_share = mean([1.0 if (t["hour"] <= 5 or t["hour"] >= 23) else 0.0 for t in members])  # 夜间占比
    avg_distance = mean([t["distance_km"] for t in members])  # 平均距离
    avg_device = mean([t["device_age_days"] for t in members])  # 平均设备年龄
    fraud_share = mean([float(t["is_fraud"]) for t in members])  # 欺诈占比
    if night_share >= 0.5 and avg_amount >= 600:  # 夜间大额
        label_en, label_zh = "Night high-value cluster", "夜间大额集群"
    elif avg_distance >= 200:  # 异地
        label_en, label_zh = "Remote high-value cluster", "异地大额集群"
    elif avg_device <= 30:  # 新设备
        label_en, label_zh = "Fresh-device cluster", "新设备集群"
    elif avg_amount <= 250:  # 日常小额
        label_en, label_zh = "Everyday small payments", "日常小额消费"
    else:  # 其余
        label_en, label_zh = "Mixed mid-value cluster", "混合中额集群"
    return {"id": cluster_id, "size": len(members), "label_en": label_en, "label_zh": label_zh,
            "avg_amount": round(avg_amount, 2), "night_share": round(night_share, 3),
            "avg_distance": round(avg_distance, 1), "avg_device_age": round(avg_device, 1),
            "fraud_share": round(fraud_share, 3)}  # 返回画像


# 每笔交易的完整检测结果（启动时算好，接口直接取用，保证响应速度）
DETECTIONS = []  # 结果列表
for _index, _txn in enumerate(TRANSACTIONS):  # 遍历交易
    _rule_hits = _rules_for(_txn, _index)  # 命中规则
    _rule_score = min(1.0, sum(r["weight"] for r in _rule_hits))  # 规则分
    _z = AMOUNT_Z[_index]  # 金额 z 分数
    _z_score = min(1.0, max(0.0, (abs(_z) - 1.0) / 2.5))  # 归一化成 0~1
    _model = SCORES[_index]  # 模型概率
    _risk = round(min(1.0, 0.5 * _model + 0.2 * _z_score + 0.3 * _rule_score), 4)  # 融合风险分
    _level_obj = _level(_risk)  # 等级
    _contributions = []  # 特征贡献（logit 分解）
    for _position, _feature in enumerate(FEATURES):  # 遍历特征
        _value = float(_feature["fn"](_txn))  # 取值
        _contributions.append({"key": _feature["key"], "en": _feature["en"], "zh": _feature["zh"],
                               "value": round(_value, 4), "weight": WEIGHTS[_position],
                               "contribution": round(WEIGHTS[_position] * _value, 4)})  # 记录
    _contributions.sort(key=lambda item: item["contribution"], reverse=True)  # 贡献从大到小
    DETECTIONS.append({  # 保存
        "id": _txn["id"], "risk": _risk, "level": _level_obj["id"],
        "level_en": _level_obj["en"], "level_zh": _level_obj["zh"],
        "model_score": _model, "rule_score": round(_rule_score, 4), "z_score": round(_z, 3),
        "z_normalized": round(_z_score, 4), "cluster": CLUSTER_LABELS[_index],
        "rules": _rule_hits, "contributions": _contributions,
        "flagged_by_z": _index in Z_FLAGGED, "is_fraud": _txn["is_fraud"],
    })  # 单笔结束

# ---------------------------------------------------------------------------
# 四、预警队列（内存 + KV 持久化）
# ---------------------------------------------------------------------------
ALERTS = []  # 预警列表
ALERT_LOCK = threading.Lock()  # 线程锁
ALERT_STATE_KEY = "fraud_alert_state"  # KV 键名


def _build_default_alerts():  # 初始预警（来自高风险交易）
    alerts = []  # 结果
    risky = sorted(DETECTIONS, key=lambda d: d["risk"], reverse=True)  # 按风险排序
    for detection in risky:  # 遍历
        if detection["risk"] < 0.6:  # 只收高风险
            break  # 结束
        alerts.append({"id": "AL-%03d" % (len(alerts) + 1), "txn_id": detection["id"],
                       "risk": detection["risk"], "level": detection["level"],
                       "status": "open", "note": "", "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})  # 新建
        if len(alerts) >= 16:  # 队列上限，保证列表可读
            break  # 结束
    return alerts  # 返回


def _ensure_alerts(store):  # 初始化/合并预警状态
    """首次调用时建队列；之后把 KV 中保存的状态合并回来（状态由人工修改，需持久化）。"""
    global ALERTS  # 需要整体替换
    with ALERT_LOCK:  # 加锁
        if not ALERTS:  # 还没建
            ALERTS = _build_default_alerts()  # 建默认队列
        saved = store.get_kv(ALERT_STATE_KEY, {}) if store else {}  # 读取历史状态
        if isinstance(saved, dict):  # 格式正确
            for alert in ALERTS:  # 遍历队列
                state = saved.get(alert["id"])  # 对应状态
                if isinstance(state, dict):  # 有历史
                    alert["status"] = state.get("status", alert["status"])  # 恢复状态
                    alert["note"] = state.get("note", "")  # 恢复备注
                    alert["updated"] = state.get("updated", alert["updated"])  # 恢复时间
        _persist_alerts(store)  # 写回（补全缺失项）
    return ALERTS  # 返回


def _persist_alerts(store):  # 保存预警状态
    """只持久化 id/status/note/updated，交易与风险由模型实时计算，避免数据漂移。"""
    if not store:  # 没有仓库
        return  # 直接返回
    payload = {a["id"]: {"status": a["status"], "note": a["note"], "updated": a["updated"]} for a in ALERTS}  # 精简
    store.set_kv(ALERT_STATE_KEY, payload)  # 写入 KV


def _alert_for(txn_id):  # 查预警
    """返回该交易对应的预警（可能不存在）。"""
    return next((a for a in ALERTS if a["txn_id"] == txn_id), None)  # 查找


def _create_alert_for(detection):  # 为某笔交易建预警
    """若不存在则新建，存在则返回原对象（不重复建）。"""
    existing = _alert_for(detection["id"])  # 先查
    if existing:  # 已存在
        return existing  # 返回
    alert = {"id": "AL-%03d" % (len(ALERTS) + 1), "txn_id": detection["id"], "risk": detection["risk"],
             "level": detection["level"], "status": "open", "note": "",
             "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}  # 新对象
    ALERTS.append(alert)  # 加入队列
    return alert  # 返回


# ---------------------------------------------------------------------------
# 五、查询与报告
# ---------------------------------------------------------------------------

def _txn_by_id(txn_id):  # 按 id 取交易
    return next((t for t in TRANSACTIONS if t["id"] == txn_id), None)  # 线性查找（120 条足够快）


def _detection_by_id(txn_id):  # 按 id 取检测结果
    return next((d for d in DETECTIONS if d["id"] == txn_id), None)  # 查找


def _txn_view(txn, detection):  # 交易 + 检测的组合视图
    """给列表接口用：只保留界面需要的字段。"""
    return {
        "id": txn["id"], "ts": txn["ts"], "hour": txn["hour"], "amount": txn["amount"],
        "category": txn["category"],
        "category_en": CATEGORY_NAME[txn["category"]]["en"],
        "category_zh": CATEGORY_NAME[txn["category"]]["zh"],
        "category_risk": CATEGORY_RISK[txn["category"]],
        "distance_km": txn["distance_km"], "device_age_days": txn["device_age_days"],
        "failed_attempts": txn["failed_attempts"],
        "risk": detection["risk"], "level": detection["level"],
        "level_en": detection["level_en"], "level_zh": detection["level_zh"],
        "model_score": detection["model_score"], "z_score": detection["z_score"],
        "rule_count": len(detection["rules"]), "cluster": detection["cluster"],
        "is_fraud": txn["is_fraud"], "flagged_by_z": detection["flagged_by_z"],
    }  # 视图结束


def _report_text(txn, detection, cluster):  # 生成调查报告
    """按“结论 → 证据 → 客群 → 处置”的顺序写双语报告，调查员可以直接贴进工单。"""
    rules = detection["rules"]  # 命中规则
    evidence_en = "\n".join("  - %s: %s" % (r["en"], r["evidence_en"]) for r in rules) or "  - none"  # 英文证据
    evidence_zh = "\n".join("  - %s：%s" % (r["zh"], r["evidence_zh"]) for r in rules) or "  - 无"  # 中文证据
    top_en = ", ".join("%s (%.2f)" % (c["en"], c["contribution"]) for c in detection["contributions"][:3])  # 主要贡献
    top_zh = "、".join("%s（%.2f）" % (c["zh"], c["contribution"]) for c in detection["contributions"][:3])  # 主要贡献中文
    if detection["risk"] >= 0.8:  # 处置建议
        decision_en, decision_zh = "Block and call the cardholder immediately; file a suspicious transaction report.", \
            "立即拦截并电话联系持卡人，同时提交可疑交易报告。"
    elif detection["risk"] >= 0.6:  # 高风险
        decision_en, decision_zh = "Hold for manual review within 2 hours; request step-up authentication.", \
            "2 小时内人工复核，并要求二次身份验证。"
    elif detection["risk"] >= 0.35:  # 中风险
        decision_en, decision_zh = "Monitor for 24 hours; no customer friction needed yet.", \
            "24 小时内持续监控，暂不打扰客户。"
    else:  # 低风险
        decision_en, decision_zh = "Normal processing. Keep the record for model retraining.", \
            "正常放行，记录留档用于模型迭代。"
    created = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 生成时间
    report_en = (
                    "FRAUD INVESTIGATION REPORT\n"
                    "Generated: %s\n"
                    "Transaction: %s  |  Time: %s  |  Amount: %.2f  |  Category: %s\n"
                    "Risk score: %.2f (%s)   Model: %.2f   Rules: %.2f   Z-score: %.2f\n\n"
                    "1. Conclusion\n"
                    "The payment is classified as %s risk. %s\n\n"
                    "2. Evidence\n"
                    "Rules triggered:\n%s\n"
                    "Top model contributions: %s\n\n"
                    "3. Behavioural cluster\n"
                    "Cluster %d (%s, %d transactions): average amount %.2f, night share %.0f%%, "
                    "average distance %.0f km, historical fraud share %.0f%%.\n\n"
                    "4. Recommended action\n"
                    "%s\n\n"
                    "5. Data notes\n"
                    "Model weights are shown in the dashboard; this report is generated offline from "
                    "deterministic synthetic data and contains no personal information."
                ) % (created, txn["id"], txn["ts"], txn["amount"], CATEGORY_NAME[txn["category"]]["en"],
                     detection["risk"], detection["level_en"], detection["model_score"], detection["rule_score"],
                     detection["z_score"], detection["level_en"], decision_en, evidence_en, top_en,
                     cluster["id"], cluster["label_en"], cluster["size"], cluster["avg_amount"],
                     cluster["night_share"] * 100, cluster["avg_distance"], cluster["fraud_share"] * 100, decision_en)
    report_zh = (
                    "欺诈调查报告\n"
                    "生成时间：%s\n"
                    "交易号：%s  |  时间：%s  |  金额：%.2f  |  类别：%s\n"
                    "风险分：%.2f（%s）  模型：%.2f  规则：%.2f  Z 分数：%.2f\n\n"
                    "一、结论\n"
                    "该笔交易判定为%s风险。%s\n\n"
                    "二、证据\n"
                    "命中规则：\n%s\n"
                    "模型主要贡献特征：%s\n\n"
                    "三、行为分群\n"
                    "第 %d 簇（%s，共 %d 笔）：平均金额 %.2f 元，夜间占比 %.0f%%，"
                    "平均异地距离 %.0f 公里，该簇历史欺诈占比 %.0f%%。\n\n"
                    "四、处置建议\n"
                    "%s\n\n"
                    "五、数据说明\n"
                    "模型权重可在统计页查看；本报告由确定性合成数据离线生成，不含任何真实个人信息。"
                ) % (created, txn["id"], txn["ts"], txn["amount"], CATEGORY_NAME[txn["category"]]["zh"],
                     detection["risk"], detection["level_zh"], detection["model_score"], detection["rule_score"],
                     detection["z_score"], detection["level_zh"], decision_zh, evidence_zh, top_zh,
                     cluster["id"], cluster["label_zh"], cluster["size"], cluster["avg_amount"],
                     cluster["night_share"] * 100, cluster["avg_distance"], cluster["fraud_share"] * 100, decision_zh)
    return {"report_en": report_en, "report_zh": report_zh, "generated_at": created}  # 返回


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------

def _store():  # 共享仓库
    """Store 实例由 app.py 注入。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户
    """游客可看数据，历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/transactions")  # 交易列表
def transactions():  # 视图函数
    """支持关键词、风险等级、类别、最小风险分与条数限制。"""
    store = _store()  # 仓库
    _ensure_alerts(store)  # 保证预警已加载
    query = (request.args.get("q") or "").strip().lower()  # 关键词
    level = request.args.get("level") or ""  # 风险等级
    category = request.args.get("category") or ""  # 类别
    min_risk = request.args.get("min_risk")  # 最小风险
    limit = int(request.args.get("limit", "120"))  # 条数
    items = []  # 结果
    for txn, detection in zip(TRANSACTIONS, DETECTIONS):  # 遍历
        if level and detection["level"] != level:  # 等级过滤
            continue  # 跳过
        if category and txn["category"] != category:  # 类别过滤
            continue  # 跳过
        if min_risk:  # 最小风险过滤
            try:  # 参数可能非法
                if detection["risk"] < float(min_risk):  # 低于阈值
                    continue  # 跳过
            except ValueError:  # 非法参数
                pass  # 忽略该过滤
        if query:  # 关键词过滤
            haystack = " ".join([txn["id"], txn["category"], CATEGORY_NAME[txn["category"]]["en"],
                                 CATEGORY_NAME[txn["category"]]["zh"]]).lower()  # 搜索域
            if query not in haystack:  # 不匹配
                continue  # 跳过
        items.append(_txn_view(txn, detection))  # 加入
    items.sort(key=lambda item: item["risk"], reverse=True)  # 风险高的在前
    return jsonify({"ok": True, "data": {"items": items[:max(1, min(limit, 200))], "total": len(items),
                                         "limit": max(1, min(limit, 200))}})  # 返回


@bp.get("/engine/alerts")  # 预警队列
def alerts():  # 视图函数
    """返回预警队列、状态统计与关联交易摘要。"""
    store = _store()  # 仓库
    _ensure_alerts(store)  # 加载状态
    items = []  # 结果
    for alert in sorted(ALERTS, key=lambda a: a["risk"], reverse=True):  # 风险高的在前
        txn = _txn_by_id(alert["txn_id"])  # 关联交易
        detection = _detection_by_id(alert["txn_id"])  # 检测结果
        view = _txn_view(txn, detection) if txn else {}  # 交易视图
        view.update({"alert_id": alert["id"], "status": alert["status"], "note": alert["note"],
                     "updated": alert["updated"]})  # 叠加预警字段
        items.append(view)  # 加入
    counts = {"open": 0, "investigating": 0, "closed": 0}  # 状态计数
    for alert in ALERTS:  # 遍历
        counts[alert["status"]] = counts.get(alert["status"], 0) + 1  # 累加
    return jsonify({"ok": True, "data": {"items": items, "counts": counts, "total": len(items)}})  # 返回


@bp.patch("/engine/alerts/<alert_id>")  # 更新预警状态
def update_alert(alert_id):  # 视图函数
    """把预警状态改成 open / investigating / closed，并记录备注。"""
    store = _store()  # 仓库
    _ensure_alerts(store)  # 加载
    alert = next((a for a in ALERTS if a["id"] == alert_id), None)  # 查找
    if alert is None:  # 不存在
        return jsonify({"ok": False, "error": "alert not found"}), 404  # 404
    data = request.get_json(silent=True) or {}  # 请求体
    status = (data.get("status") or "").strip()  # 新状态
    if status and status not in ("open", "investigating", "closed"):  # 校验
        return jsonify({"ok": False, "error": "status must be open, investigating or closed"}), 400  # 400
    with ALERT_LOCK:  # 加锁修改
        if status:  # 更新状态
            alert["status"] = status  # 写入
        if "note" in data:  # 更新备注
            alert["note"] = str(data.get("note") or "")[:600]  # 截断
        alert["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 更新时间
        _persist_alerts(store)  # 持久化
    user = _current_user()  # 当前用户
    if user:  # 审计
        _store().log(user["username"], "fraud_alert_update", {"alert": alert_id, "status": alert["status"]})  # 写日志
        _store().add_record(user["id"], "fraud_alert_update", {"alert": alert_id, "status": alert["status"],
                                                               "txn": alert["txn_id"], "note": alert["note"]})  # 历史
    return jsonify({"ok": True, "data": alert})  # 返回


@bp.post("/engine/detect")  # 单笔检测
def detect():  # 视图函数
    """对一笔交易做完整检测：模型概率、规则证据、Z 分数、特征贡献、分群与预警。"""
    started = time.time()  # 计时
    data = request.get_json(silent=True) or {}  # 请求体
    txn_id = (data.get("transaction_id") or "").strip()  # 交易号
    txn = _txn_by_id(txn_id)  # 查交易
    if txn is None:  # 不存在
        return jsonify({"ok": False, "error": "transaction not found"}), 404  # 404
    detection = _detection_by_id(txn_id)  # 检测结果
    cluster = _cluster_profile(detection["cluster"])  # 簇画像
    store = _store()  # 仓库
    _ensure_alerts(store)  # 加载队列
    alert = None  # 预警对象
    if detection["risk"] >= 0.6:  # 高风险才入队
        with ALERT_LOCK:  # 加锁
            alert = _create_alert_for(detection)  # 新建或复用
            _persist_alerts(store)  # 持久化
    user = _current_user()  # 当前用户
    if user:  # 记录历史
        _store().add_record(user["id"], "fraud_detect", {"txn": txn_id, "risk": detection["risk"],
                                                         "level": detection["level"],
                                                         "summary_en": "Risk %.2f (%s) on %s" % (
                                                             detection["risk"], detection["level_en"], txn_id),
                                                         "summary_zh": "%s 风险分 %.2f（%s）" % (
                                                             txn_id, detection["risk"], detection["level_zh"])})  # 历史
        _store().log(user["username"], "fraud_detect", {"txn": txn_id, "risk": detection["risk"]})  # 审计
    return jsonify({"ok": True, "data": {  # 返回
        "transaction": _txn_view(txn, detection),  # 交易视图
        "detection": detection,  # 完整检测
        "cluster": cluster,  # 客群画像
        "alert": alert,  # 预警
        "weights": WEIGHTS, "bias": BIAS,  # 模型参数
        "latency_ms": int((time.time() - started) * 1000),  # 耗时
    }})  # 结束


@bp.post("/engine/report")  # 生成报告
def report():  # 视图函数
    """生成中英双语调查报告，并保存在历史里。"""
    data = request.get_json(silent=True) or {}  # 请求体
    txn_id = (data.get("transaction_id") or "").strip()  # 交易号
    txn = _txn_by_id(txn_id)  # 交易
    detection = _detection_by_id(txn_id)  # 检测
    if txn is None or detection is None:  # 不存在
        return jsonify({"ok": False, "error": "transaction not found"}), 404  # 404
    cluster = _cluster_profile(detection["cluster"])  # 客群
    payload = _report_text(txn, detection, cluster)  # 生成报告
    payload.update({"transaction_id": txn_id, "risk": detection["risk"], "level": detection["level"]})  # 附加字段
    user = _current_user()  # 当前用户
    if user:  # 保存
        _store().add_record(user["id"], "fraud_report", {"txn": txn_id, "risk": detection["risk"],
                                                         "level": detection["level"],
                                                         "generated_at": payload["generated_at"],
                                                         "summary_en": "Report for %s" % txn_id,
                                                         "summary_zh": "%s 的调查报告" % txn_id})  # 历史
        _store().log(user["username"], "fraud_report", {"txn": txn_id})  # 审计
    return jsonify({"ok": True, "data": payload})  # 返回


@bp.get("/engine/stats")  # 统计与图表数据
def stats():  # 视图函数
    """KPI、模型指标、权重、金额-时段散点、风险分布、分群画像与预警状态。"""
    store = _store()  # 仓库
    _ensure_alerts(store)  # 预警
    flagged = [d for d in DETECTIONS if d["risk"] >= 0.6]  # 高风险交易
    fraudulent = [t for t in TRANSACTIONS if t["is_fraud"]]  # 真实欺诈
    buckets = [0, 0, 0, 0, 0]  # 风险分布五档
    for detection in DETECTIONS:  # 遍历
        buckets[min(4, int(detection["risk"] * 5))] += 1  # 归入对应档
    scatter = []  # 散点（小时 vs 金额）
    for txn, detection in zip(TRANSACTIONS, DETECTIONS):  # 遍历
        scatter.append({"x": round(txn["hour"] + (int(txn["ts"][-2:]) / 60.0), 2), "y": txn["amount"],
                        "color": {"critical": "#ef5b6b", "high": "#f0b429", "medium": "#43a8ff",
                                  "low": "#2fbf71"}[detection["level"]],
                        "label": "%s · %s · %.2f" % (txn["id"], detection["level_en"], detection["risk"]),
                        "r": 4 if detection["risk"] < 0.6 else 6})  # 单点
    cluster_items = [_cluster_profile(i) for i in range(4)]  # 四个簇
    alert_counts = {"open": 0, "investigating": 0, "closed": 0}  # 预警统计
    for alert in ALERTS:  # 遍历
        alert_counts[alert["status"]] = alert_counts.get(alert["status"], 0) + 1  # 累加
    return jsonify({"ok": True, "data": {  # 返回
        "kpi": {
            "total": len(TRANSACTIONS),  # 交易总数
            "flagged": len(flagged),  # 高风险笔数
            "fraud_rate": round(len(fraudulent) / float(len(TRANSACTIONS)), 4),  # 真实欺诈率
            "amount_total": round(sum(AMOUNTS), 2),  # 总金额
            "avg_risk": round(mean([d["risk"] for d in DETECTIONS]), 4),  # 平均风险
            "z_flagged": len(Z_FLAGGED),  # Z 异常笔数
            "alerts_open": alert_counts.get("open", 0),  # 待处理预警
        },
        "model": {
            "type": "logistic_regression",  # 模型类型
            "weights": [{"key": FEATURES[i]["key"], "en": FEATURES[i]["en"], "zh": FEATURES[i]["zh"],
                         "weight": WEIGHTS[i]} for i in range(len(FEATURES))],  # 权重
            "bias": BIAS,  # 偏置
            "accuracy": ACCURACY, "precision": round(PRF["precision"], 4), "recall": round(PRF["recall"], 4),
            "f1": round(PRF["f1"], 4), "confusion": CONFUSION,  # 指标
            "amount_mean": AMOUNT_MEAN, "amount_std": AMOUNT_STD,  # Z 分数参数
            "silhouette": SILHOUETTE,  # 聚类质量
        },
        "scatter": scatter,  # 散点
        "risk_buckets": [{"label": "0-0.2", "value": buckets[0]}, {"label": "0.2-0.4", "value": buckets[1]},
                         {"label": "0.4-0.6", "value": buckets[2]}, {"label": "0.6-0.8", "value": buckets[3]},
                         {"label": "0.8-1.0", "value": buckets[4]}],  # 风险分布
        "clusters": cluster_items,  # 分群
        "alerts": alert_counts,  # 预警状态
        "categories": [{"code": code, "en": CATEGORY_NAME[code]["en"], "zh": CATEGORY_NAME[code]["zh"],
                        "count": sum(1 for t in TRANSACTIONS if t["category"] == code),
                        "risk": CATEGORY_RISK[code]} for code in CATEGORY_NAME],  # 类别统计
    }})  # 结束


@bp.get("/engine/history")  # 历史记录
def history():  # 视图函数
    """当前用户的检测与报告记录。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"detections": [], "reports": [], "guest": True}})  # 空
    detections = _store().list_records(user_id=user["id"], kind="fraud_detect", limit=30)  # 检测
    reports = _store().list_records(user_id=user["id"], kind="fraud_report", limit=30)  # 报告
    return jsonify({"ok": True, "data": {  # 返回
        "detections": [{"id": r["id"], "at": r["created_at"], "payload": r["payload"]} for r in detections],  # 列表
        "reports": [{"id": r["id"], "at": r["created_at"], "payload": r["payload"]} for r in reports],  # 列表
        "guest": False,  # 非游客
    }})  # 结束
