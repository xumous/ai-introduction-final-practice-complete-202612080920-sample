# -*- coding: utf-8 -*-
# ↑ 声明 UTF-8 编码：脚本包含大量中文注释与中文路名，必须在任意 Windows 环境下正确读取。
"""
train_traffic.py —— 交通拥堵预测模型的训练与数据生成脚本。

本脚本做三件事：
1. 依据 data_seed/network.json 的路网参数，生成 7 天 × 24 小时的合成拥堵历史
   （data_seed/history.json），包含工作日双峰、周末平峰、降雨与四起事件；
2. 构造“AR(3) + 时间周期 + 天气/事件 + 路段静态属性”的监督学习样本；
3. 用闭式解训练全局岭回归（Ridge Regression），保存权重与 MAE/RMSE/R² 等指标，
   并输出持久化基线（直接重复上一时刻）作为对照，证明模型确实学到了东西。

为什么把数据生成也放在训练脚本里：
- 保证 history.json 可以被完全复现（固定随机种子），老师换一台机器也能得到同一份数据；
- 生成逻辑与特征工程放在一起，便于检查“训练时看到的特征”和“上线推理时构造的特征”一致。

用法：
    C:\\Users\\Happy\\py312\\python.exe ml/train_traffic.py --regen   # 重新生成数据并训练
    C:\\Users\\Happy\\py312\\python.exe ml/train_traffic.py           # 仅训练（要求 history.json 已存在）
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import argparse  # ↑ 解析 --regen 开关。
import json  # ↑ 读写 JSON 数据与模型文件。
import math  # ↑ 三角函数与指数函数。
import os  # ↑ 路径拼接。
import random  # ↑ 固定种子的可复现噪声。
import time  # ↑ 记录训练耗时。
from datetime import datetime, timedelta  # ↑ 生成逐小时时间戳。
from typing import Any  # ↑ 类型提示。

import numpy as np  # ↑ 数值计算：最小二乘、标准化、指标。

# ↓ 项目根目录：本文件位于 <root>/ml/，因此向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 种子数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 路网文件。
NETWORK_PATH = os.path.join(SEED_DIR, "network.json")
# ↓ 历史数据文件。
HISTORY_PATH = os.path.join(SEED_DIR, "history.json")
# ↓ 事件目录文件。
INCIDENTS_PATH = os.path.join(SEED_DIR, "incidents.json")
# ↓ 模型输出文件。
MODEL_PATH = os.path.join(MODEL_DIR, "traffic_ridge.json")

# ↓ 固定随机种子：保证每次生成的历史数据与训练结果完全一致，便于复核。
SEED = 20261208
# ↓ 历史窗口起点：2026-12-01 09:00（+08:00），共 168 小时，终点为 2026-12-08 08:00。
START = datetime(2026, 12, 1, 9, 0, 0)
# ↓ 小时数：7 天 × 24 小时。
HOURS = 168
# ↓ 岭回归正则强度：9000 条样本、12 个特征，0.8 足以稳定权重又不过度收缩。
ALPHA = 0.8
# ↓ 测试集：每条路段最后 24 小时，模拟“用过去预测未来”的真实部署方式。
TEST_HOURS = 24

# ↓ 特征名顺序：训练、保存、推理三处必须完全一致，否则权重会错位。
FEATURES = [
    "hour_sin",  # ↑ 小时的周期正弦，刻画早晚高峰的平滑位置。
    "hour_cos",  # ↑ 小时的周期余弦，与正弦共同构成 24 小时环。
    "dow_sin",  # ↑ 星期的周期正弦，区分工作日与周末的不同形状。
    "dow_cos",  # ↑ 星期的周期余弦。
    "is_weekend",  # ↑ 周末标记：通勤需求下降，但景区/商圈需求上升。
    "lag1",  # ↑ 上一小时拥堵：AR(1) 项，捕捉短期惯性。
    "lag2",  # ↑ 前两小时拥堵：AR(2) 项。
    "lag3",  # ↑ 前三小时拥堵：AR(3) 项。
    "rain",  # ↑ 是否降雨：0/1，降雨会整体抬高拥堵。
    "incident",  # ↑ 事件严重度：0 表示无事件，>0 表示事故/施工/活动的强度。
    "edge_base",  # ↑ 路段基础负荷：让同一模型能区分主干道与支路。
    "edge_amp",  # ↑ 路段峰谷振幅：刻画该路段对高峰的敏感程度。
]

# ↓ 降雨时段表：起点字符串 + 持续小时数；时段之间可以重叠，重叠只记一次。
RAIN_EPISODES = [
    ("2026-12-03T18:00:00", 5),  # ↑ 周四傍晚一场短时降雨。
    ("2026-12-05T07:00:00", 6),  # ↑ 周六早晨持续降雨，压低周末出行。
    ("2026-12-06T16:00:00", 3),  # ↑ 周日下午阵雨。
    ("2026-12-07T23:00:00", 9),  # ↑ 周一深夜到周二清晨降雨，08:00 已停，便于演示“当前无雨”。
]


def load_json(path: str) -> Any:
    """读取 JSON 文件；调用方保证文件存在，因此这里不做兜底。"""
    # ↓ 显式 UTF-8，避免中文路名在 GBK 默认环境下乱码。
    with open(path, "r", encoding="utf-8") as fh:
        # ↑ 返回解析后的 Python 对象。
        return json.load(fh)


def parse_local(text: str) -> datetime:
    """把 "2026-12-03T18:00:00" 解析为不带时区的本地时间，避免夏令时/时区换算干扰。"""
    # ↓ fromisoformat 支持标准的连字符日期与冒号时间与 +08:00 偏移。
    dt = datetime.fromisoformat(text)
    # ↓ 统一去掉时区信息：数据全部是 +08:00 本地时间，去掉后与 START 同构，便于做差。
    return dt.replace(tzinfo=None)


def hour_index(dt: datetime) -> int:
    """把绝对时间换算为历史窗口内的小时下标；超出窗口返回 -1。"""
    # ↓ 与起点相减得到时间差。
    delta = dt - START
    # ↓ 换算成小时。
    idx = int(delta.total_seconds() // 3600)
    # ↓ 只接受窗口内的下标。
    return idx if 0 <= idx < HOURS else -1


def build_hour_table() -> list[dict]:
    """生成 168 行逐小时元数据：时间戳、星期、小时、降雨标记。"""
    # ↓ 先构造降雨集合：把每个降雨时段展开为小时下标。
    rain_idx: set[int] = set()
    # ↓ 逐个时段处理。
    for start_text, length in RAIN_EPISODES:
        # ↓ 起点时间。
        begin = parse_local(start_text)
        # ↓ 展开每一小时。
        for offset in range(length):
            # ↓ 对应下标。
            idx = hour_index(begin + timedelta(hours=offset))
            # ↓ 窗口内才记录。
            if idx >= 0:
                rain_idx.add(idx)
    # ↓ 结果列表。
    rows: list[dict] = []
    # ↓ 逐小时生成。
    for i in range(HOURS):
        # ↓ 当前时间。
        dt = START + timedelta(hours=i)
        # ↓ 组装一行。
        rows.append({
            "t": dt.strftime("%Y-%m-%dT%H:%M:%S+08:00"),  # ↑ 带时区偏移的本地时间戳。
            "dow": dt.weekday(),  # ↑ 周一=0，周日=6。
            "hour": dt.hour,  # ↑ 0-23。
            "rain": 1 if i in rain_idx else 0,  # ↑ 降雨标记。
        })
    # ↓ 返回。
    return rows


def incident_lookup(incidents: list[dict]) -> dict[tuple[str, int], float]:
    """把事件目录展开为 (edge_id, 小时下标) -> 严重度 的查表结构。"""
    # ↓ 结果字典。
    table: dict[tuple[str, int], float] = {}
    # ↓ 逐个事件。
    for item in incidents:
        # ↓ 起始下标。
        start = hour_index(parse_local(item["start"]))
        # ↓ 越界跳过。
        if start < 0:
            continue
        # ↓ 持续小时数。
        for offset in range(int(item.get("hours", 1))):
            # ↓ 目标下标。
            idx = start + offset
            # ↓ 窗口内记录；同一小时多起事件取较大严重度。
            if 0 <= idx < HOURS:
                # ↓ 键。
                key = (item["edge_id"], idx)
                # ↓ 取最大值。
                table[key] = max(table.get(key, 0.0), float(item.get("severity", 0.0)))
    # ↓ 返回。
    return table


def edge_curve(edge: dict, edge_index: int, hours: list[dict], incidents: dict[tuple[str, int], float]) -> list[float]:
    """为一条路段生成 168 小时的拥堵指数序列。

    公式由三部分叠加：
    1. 时间基线：夜间低、白天中等、早晚高峰高；
    2. 路段属性：base 决定整体繁忙程度，每条路段有轻微相位偏移；
    3. 外部冲击：降雨、事件与可复现的小噪声。
    """
    # ↓ 每条路段独立随机数生成器：由全局种子和路段序号派生，保证可复现。
    rng = random.Random(SEED + edge_index * 97)
    # ↑ random.Random 而不是全局 random，避免路段顺序变化影响其它路段。
    base = float(edge.get("base", 0.45))
    # ↑ 基础负荷。
    morning_shift = rng.uniform(-0.55, 0.55)
    # ↑ 早高峰相位偏移：有的路段更早堵。
    evening_shift = rng.uniform(-0.70, 0.70)
    # ↑ 晚高峰相位偏移。
    sensitivity = rng.uniform(0.92, 1.08)
    # ↑ 路段对高峰的敏感度。
    series: list[float] = []
    # ↑ 结果序列。
    for i, meta in enumerate(hours):
        # ↓ 当前小时与星期。
        h = meta["hour"]
        dow = meta["dow"]
        # ↓ 白天驼峰：中午 13 点最高，夜晚接近 0。
        day = math.exp(-((h - 13.0) ** 2) / (2 * 3.2 ** 2))
        # ↓ 早高峰高斯峰。
        morning = math.exp(-((h - (8.1 + morning_shift)) ** 2) / (2 * 1.35 ** 2))
        # ↓ 晚高峰高斯峰，略宽。
        evening = math.exp(-((h - (18.0 + evening_shift)) ** 2) / (2 * 1.55 ** 2))
        # ↓ 判断周末。
        weekend = dow >= 5
        # ↓ 周末：午间休闲出行更强，晚高峰更弱。
        if weekend:
            # ↓ 休闲峰。
            leisure = math.exp(-((h - 11.5) ** 2) / (2 * 2.2 ** 2))
            # ↓ 周末曲线：白天休闲出行占主导，晚高峰弱于工作日。
            level = 0.08 + base * 0.98 * (day * 0.70 + leisure * 0.55 + evening * 0.65)
        else:
            # ↓ 工作日曲线：双峰明显，系数经过标定使主干道早高峰约为 0.78、平峰约为 0.28。
            level = 0.08 + base * 1.06 * (day * 0.30 + morning * 0.95 + evening * 0.88)
        # ↓ 乘以敏感度，让路段之间略有差异。
        level *= sensitivity
        # ↓ 降雨：路面湿滑、车距增大，整体抬高，且主干道抬得更多。
        if meta["rain"]:
            # ↓ 基础抬升 + 与负荷相关的抬升。
            level += 0.10 + 0.08 * base
        # ↓ 事件：直接叠加严重度，事件期间持续存在。
        level += incidents.get((edge["id"], i), 0.0)
        # ↓ 每小时的小幅波动：两个不同频率的正弦 + 随机噪声，模拟真实抖动。
        level += 0.015 * math.sin(i * 0.7 + edge_index) + 0.008 * math.sin(i * 2.3 + edge_index * 0.5)
        # ↓ 高斯噪声，标准差 0.012，避免曲线过于光滑。
        level += rng.gauss(0.0, 0.012)
        # ↓ 偶发短时拥堵尖峰：约 3% 的小时出现轻微额外负荷。
        if rng.random() < 0.03:
            # ↓ 尖峰幅度 0.03-0.09。
            level += rng.uniform(0.03, 0.09)
        # ↓ 夹在合理范围：最低 0.03（完全空旷不真实），最高 0.99。
        level = max(0.03, min(0.99, level))
        # ↓ 保留三位小数，减小 JSON 体积。
        series.append(round(level, 3))
    # ↓ 返回序列。
    return series


def generate_history() -> dict:
    """生成 data_seed/history.json 并返回内存对象。"""
    # ↓ 读取路网。
    network = load_json(NETWORK_PATH)
    # ↓ 读取事件目录。
    incident_doc = load_json(INCIDENTS_PATH)
    # ↓ 小时表。
    hours = build_hour_table()
    # ↓ 事件查表。
    incidents = incident_lookup(incident_doc.get("history", []))
    # ↓ 序列字典。
    series: dict[str, list[float]] = {}
    # ↓ 逐条路段生成。
    for idx, edge in enumerate(network["edges"]):
        # ↓ 写入序列。
        series[edge["id"]] = edge_curve(edge, idx, hours, incidents)
    # ↓ 组装完整文档。
    payload = {
        "meta": {
            "timezone": "Asia/Shanghai",
            "start": hours[0]["t"],  # ↑ 窗口起点。
            "end": hours[-1]["t"],  # ↑ 窗口终点（当前小时）。
            "hours": HOURS,  # ↑ 小时数。
            "edges": len(series),  # ↑ 路段数。
            "seed": SEED,  # ↑ 随机种子。
            "generator": "ml/train_traffic.py --regen",  # ↑ 生成命令，保证可复现。
            "note": "Rolling 168-hour window ending at the simulated 'now'. Values are congestion indices in 0..1.",
            "note_zh": "滚动 168 小时窗口，截止到模拟的“当前时刻”；取值是 0..1 的拥堵指数。",
        },
        "hours": hours,
        "series": series,
        "incidents": incident_doc.get("history", []),
    }
    # ↓ 确保目录存在。
    os.makedirs(SEED_DIR, exist_ok=True)
    # ↓ 写文件，缩进 2 便于人工检查，ensure_ascii=False 保留中文。
    with open(HISTORY_PATH, "w", encoding="utf-8") as fh:
        # ↑ 序列化。
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 返回。
    return payload


def load_history() -> dict:
    """读取历史数据；不存在时自动生成，避免训练脚本因缺文件而失败。"""
    # ↓ 文件存在则读取。
    if os.path.exists(HISTORY_PATH):
        # ↑ 返回已存在的数据。
        return load_json(HISTORY_PATH)
    # ↓ 否则重新生成。
    return generate_history()


def _cycle(values: list[float]) -> tuple[float, float]:
    """把周期值转换为 sin/cos 两个特征，保证 23 点与 0 点在特征空间相邻。"""
    # ↓ 2π 周期。
    angle = 2.0 * math.pi * values[0] / values[1]
    # ↑ values = [当前值, 周期长度]。
    return math.sin(angle), math.cos(angle)


def feature_row(edge_id: str, lags: list[float], hour: int, dow: int, rain: float,
                incident: float, edge_stat: dict) -> list[float]:
    """构造一行 12 维特征；训练与推理共用，杜绝特征错位。"""
    # ↓ 小时 sin/cos。
    hour_sin, hour_cos = _cycle([float(hour), 24.0])
    # ↓ 星期 sin/cos。
    dow_sin, dow_cos = _cycle([float(dow), 7.0])
    # ↓ 返回固定顺序的列表。
    return [
        hour_sin,  # ↑ 小时正弦。
        hour_cos,  # ↑ 小时余弦。
        dow_sin,  # ↑ 星期正弦。
        dow_cos,  # ↑ 星期余弦。
        1.0 if dow >= 5 else 0.0,  # ↑ 周末标记。
        float(lags[0]),  # ↑ lag1。
        float(lags[1]),  # ↑ lag2。
        float(lags[2]),  # ↑ lag3。
        float(rain),  # ↑ 降雨。
        float(incident),  # ↑ 事件严重度。
        float(edge_stat["base"]),  # ↑ 路段基础负荷。
        float(edge_stat["amp"]),  # ↑ 路段峰谷振幅。
    ]


def build_dataset(history: dict, network: dict) -> tuple[np.ndarray, np.ndarray, list[dict], list[float], list[float]]:
    """把历史序列展开为监督学习样本。

    对每个 (路段, 时刻 t) 生成：
        特征 = t 时刻的时间/天气/事件 + t-1, t-2, t-3 的拥堵；
        标签 = t 时刻的真实拥堵。
    """
    # ↓ 路段字典。
    edges = {edge["id"]: edge for edge in network["edges"]}
    # ↓ 小时表。
    hours = history["hours"]
    # ↓ 事件查表：训练时事件特征使用真实严重度。
    incidents = incident_lookup(history.get("incidents", []))
    # ↓ 训练部分截止下标：最后 24 小时留作测试。
    train_end = HOURS - TEST_HOURS
    # ↓ 先计算每条路段的静态统计（只用训练段，避免测试集信息泄漏）。
    edge_stats: dict[str, dict] = {}
    # ↓ 逐条路段。
    for edge_id, values in history["series"].items():
        # ↓ 训练段切片。
        train_values = np.asarray(values[:train_end], dtype=float)
        # ↓ 基础负荷 = 训练段均值。
        base = float(np.mean(train_values))
        # ↓ 振幅 = 90 分位 - 10 分位。
        amp = float(np.percentile(train_values, 90) - np.percentile(train_values, 10))
        # ↓ 保存。
        edge_stats[edge_id] = {"base": base, "amp": amp}
    # ↓ 特征列表。
    rows: list[list[float]] = []
    # ↓ 标签列表。
    targets: list[float] = []
    # ↓ 元数据：便于按路段拆分指标。
    meta: list[dict] = []
    # ↓ 遍历路段与时刻。
    for edge_id, values in history["series"].items():
        # ↓ 至少需要 3 个滞后值。
        for t in range(3, HOURS):
            # ↓ 当前小时元数据。
            meta_t = hours[t]
            # ↓ 事件严重度：该路段该小时是否发生事件。
            incident = incidents.get((edge_id, t), 0.0)
            # ↓ 构造特征。
            row = feature_row(edge_id, [values[t - 1], values[t - 2], values[t - 3]],
                              meta_t["hour"], meta_t["dow"], meta_t["rain"], incident,
                              edge_stats[edge_id])
            # ↓ 收集。
            rows.append(row)
            # ↓ 标签。
            targets.append(float(values[t]))
            # ↓ 元数据。
            meta.append({"edge_id": edge_id, "t": t, "split": "test" if t >= train_end else "train"})
    # ↓ 转 numpy。
    X = np.asarray(rows, dtype=float)
    # ↓ 标签转 numpy。
    y = np.asarray(targets, dtype=float)
    # ↓ 返回。
    return X, y, meta, [edge["id"] for edge in network["edges"]], list(edge_stats.values())


def r2_score(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """计算决定系数 R²：1 - SSE/SST，越接近 1 越好。"""
    # ↓ 总平方和。
    sst = float(np.sum((y_true - np.mean(y_true)) ** 2))
    # ↓ 残差平方和。
    sse = float(np.sum((y_true - y_pred) ** 2))
    # ↓ 防御除零：标签全相同则返回 0。
    if sst <= 1e-12:
        # ↑ 无法解释方差。
        return 0.0
    # ↓ 返回。
    return 1.0 - sse / sst


def train() -> dict:
    """训练全局岭回归并保存模型与指标。"""
    # ↓ 开始计时。
    started = time.time()
    # ↓ 路网。
    network = load_json(NETWORK_PATH)
    # ↓ 历史。
    history = load_history()
    # ↓ 构造样本。
    X, y, meta, edge_ids, _ = build_dataset(history, network)
    # ↓ 拆训练/测试掩码。
    train_mask = np.asarray([item["split"] == "train" for item in meta])
    # ↓ 测试掩码。
    test_mask = ~train_mask
    # ↓ 训练特征。
    X_train = X[train_mask]
    # ↓ 训练标签。
    y_train = y[train_mask]
    # ↓ 测试特征。
    X_test = X[test_mask]
    # ↓ 测试标签。
    y_test = y[test_mask]
    # ↓ 特征均值（仅训练集）。
    mean = X_train.mean(axis=0)
    # ↓ 特征标准差；加 1e-8 防止常量列除零。
    std = X_train.std(axis=0) + 1e-8
    # ↓ 标准化训练特征。
    Z_train = (X_train - mean) / std
    # ↓ 标准化测试特征。
    Z_test = (X_test - mean) / std
    # ↓ 标签均值：岭回归的截距通过中心化标签得到。
    y_mean = float(y_train.mean())
    # ↓ 中心化标签。
    y_centered = y_train - y_mean
    # ↓ 岭回归闭式解：(ZᵀZ + αI) w = Zᵀ(y - ȳ)。I 不含截距，因为截距已单独处理。
    gram = Z_train.T @ Z_train + ALPHA * np.eye(Z_train.shape[1])
    # ↓ 右端项。
    rhs = Z_train.T @ y_centered
    # ↓ 解线性方程组。
    weights = np.linalg.solve(gram, rhs)
    # ↓ 预测测试集。
    pred = Z_test @ weights + y_mean
    # ↓ 对预测值做与数据一致的夹取：拥堵指数不会小于 0.03 或大于 0.99。
    pred = np.clip(pred, 0.03, 0.99)
    # ↓ 测试 MAE。
    mae = float(np.mean(np.abs(pred - y_test)))
    # ↓ 测试 RMSE。
    rmse = float(np.sqrt(np.mean((pred - y_test) ** 2)))
    # ↓ 测试 R²。
    r2 = r2_score(y_test, pred)
    # ↓ 持久化基线：直接重复上一时刻（lag1 列下标 5）。
    persistence = np.clip(X_test[:, FEATURES.index("lag1")], 0.03, 0.99)
    # ↓ 基线 MAE。
    persistence_mae = float(np.mean(np.abs(persistence - y_test)))
    # ↓ 季节性基线：24 小时前的值；需要从历史里回查，因此按元数据逐条构造。
    seasonal = []
    # ↓ 历史序列。
    series = history["series"]
    # ↓ 逐条测试样本。
    for item in [m for m in meta if m["split"] == "test"]:
        # ↓ 24 小时前的下标。
        back = item["t"] - 24
        # ↓ 回查。
        seasonal.append(series[item["edge_id"]][back])
    # ↓ 转数组。
    seasonal = np.asarray(seasonal, dtype=float)
    # ↓ 季节性基线 MAE。
    seasonal_mae = float(np.mean(np.abs(seasonal - y_test)))
    # ↓ 逐路段 MAE：用测试样本的下标对齐。
    test_meta = [m for m in meta if m["split"] == "test"]
    # ↓ 误差容器。
    per_edge: dict[str, list[float]] = {}
    # ↓ 逐条累加。
    for item, truth, guess in zip(test_meta, y_test, pred):
        # ↓ 追加绝对误差。
        per_edge.setdefault(item["edge_id"], []).append(float(abs(truth - guess)))
    # ↓ 路段名称映射。
    edge_map = {edge["id"]: edge for edge in network["edges"]}
    # ↓ 汇总列表。
    per_edge_rows: list[dict] = []
    # ↓ 逐条路段。
    for edge_id, errors in per_edge.items():
        # ↓ 名称。
        edge = edge_map[edge_id]
        # ↓ 组装。
        per_edge_rows.append({
            "edge_id": edge_id,
            "name_en": edge["name_en"],
            "name_zh": edge["name_zh"],
            "mae": round(float(np.mean(errors)), 4),
            "rmse": round(float(np.sqrt(np.mean(np.square(errors)))), 4),
            "samples": len(errors),
        })
    # ↓ 按 MAE 降序：最差的路段排前面，方便 UI 展示“模型误差跟踪”。
    per_edge_rows.sort(key=lambda row: row["mae"], reverse=True)
    # ↓ 重新计算每条路段的静态统计（与 build_dataset 内一致，只用于上线推理）。
    train_end = HOURS - TEST_HOURS
    # ↓ 统计容器。
    edge_stats: dict[str, dict] = {}
    # ↓ 逐条路段。
    for edge_id, values in series.items():
        # ↓ 训练段。
        arr = np.asarray(values[:train_end], dtype=float)
        # ↓ 基础负荷。
        base = float(np.mean(arr))
        # ↓ 振幅。
        amp = float(np.percentile(arr, 90) - np.percentile(arr, 10))
        # ↓ 保存。
        edge_stats[edge_id] = {"base": round(base, 4), "amp": round(amp, 4)}
    # ↓ 耗时。
    elapsed = round(time.time() - started, 2)
    # ↓ 模型文档：包含推理所需的全部信息。
    model = {
        "name": "traffic_ridge_ar3",
        "version": "1.0.0",
        "trained_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "algorithm": "Ridge Regression (closed form) with AR(3) temporal lags",
        "alpha": ALPHA,
        "seed": SEED,
        "features": FEATURES,
        "weights": [round(float(w), 6) for w in weights],
        "intercept": round(y_mean, 6),
        "mean": [round(float(v), 6) for v in mean],
        "std": [round(float(v), 6) for v in std],
        "samples": {
            "train": int(train_mask.sum()),
            "test": int(test_mask.sum()),
            "edges": len(edge_ids),
            "hours": HOURS,
        },
        "test_window": "last 24 hours of each edge",
        "metrics": {
            "mae": round(mae, 4),
            "rmse": round(rmse, 4),
            "r2": round(r2, 4),
            "persistence_mae": round(persistence_mae, 4),
            "seasonal_mae": round(seasonal_mae, 4),
            "improvement_vs_persistence": round((persistence_mae - mae) / persistence_mae * 100, 2),
        },
        "per_edge": per_edge_rows,
        "edge_stats": edge_stats,
        "training_seconds": elapsed,
        "data": {
            "start": history["meta"]["start"],
            "end": history["meta"]["end"],
            "hours": history["meta"]["hours"],
        },
    }
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 写模型文件。
    with open(MODEL_PATH, "w", encoding="utf-8") as fh:
        # ↑ 序列化，保留中文路段名。
        json.dump(model, fh, ensure_ascii=False, indent=2)
    # ↓ 打印训练摘要，便于在报告里直接引用。
    print("=" * 66)
    # ↓ 数据规模。
    print("Traffic Ridge/AR(3) forecaster")
    # ↓ 分隔线。
    print("-" * 66)
    # ↓ 样本。
    print(f"Samples        : train={int(train_mask.sum())}  test={int(test_mask.sum())}")
    # ↓ 路段。
    print(f"Edges / hours  : {len(edge_ids)} / {HOURS}")
    # ↓ 特征数。
    print(f"Features       : {len(FEATURES)}")
    # ↓ 指标。
    print(f"Test MAE       : {mae:.4f}  ({mae * 100:.2f} congestion points)")
    # ↓ RMSE。
    print(f"Test RMSE      : {rmse:.4f}")
    # ↓ R²。
    print(f"Test R2        : {r2:.4f}")
    # ↓ 基线。
    print(f"Persistence MAE: {persistence_mae:.4f}  (repeat last hour)")
    # ↓ 季节基线。
    print(f"Seasonal MAE   : {seasonal_mae:.4f}  (value 24h ago)")
    # ↓ 提升。
    print(f"Improvement    : {model['metrics']['improvement_vs_persistence']:.2f}% vs persistence")
    # ↓ 训练耗时。
    print(f"Training time  : {elapsed:.2f}s")
    # ↓ 最差五条路段。
    print("-" * 66)
    print("Worst segments by test MAE:")
    # ↓ 逐条打印。
    for row in per_edge_rows[:5]:
        # ↑ 名称 + MAE。
        print(f"  {row['edge_id']} {row['name_en'][:38]:40s} MAE={row['mae']:.4f}")
    # ↓ 结尾。
    print("=" * 66)
    # ↓ 返回模型。
    return model


def main() -> None:
    """命令行入口：可选重新生成数据，然后训练。"""
    # ↓ 解析参数。
    parser = argparse.ArgumentParser(description="Train the TrafficOracle Ridge/AR forecaster.")
    # ↓ --regen 开关。
    parser.add_argument("--regen", action="store_true", help="Regenerate data_seed/history.json before training.")
    # ↓ 解析。
    args = parser.parse_args()
    # ↓ 需要重新生成则执行。
    if args.regen:
        # ↓ 生成并提示。
        payload = generate_history()
        # ↓ 输出规模。
        print(f"Generated {HISTORY_PATH} ({payload['meta']['edges']} edges x {payload['meta']['hours']} hours)")
    # ↓ 训练。
    train()


# ↓ 直接运行脚本时进入 main；被 import 时不会自动训练。
if __name__ == "__main__":
    # ↑ 入口。
    main()
