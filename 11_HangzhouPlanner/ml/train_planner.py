# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码，保证中文注释与中文数据在 Windows 上不乱码。
"""
train_planner.py —— 杭州文旅规划师的“拥挤度回归模型”训练脚本。

运行方式（在项目根目录执行一次即可，EXE 只加载训练好的权重）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_planner.py

脚本做三件事：
1. 如果 data_seed/crowd_history.json 不存在，就用景点基准人气合成一份“逐小时客流历史”，
   写入 data_seed（可复现、可审计，避免运行时联网）；
2. 用历史数据训练岭回归（Ridge Regression），特征包括小时的 sin/cos、周末、节假日、
   天气、景点类型与基准人气，保存系数与评估指标到 models/crowd_ridge.json；
3. 用球面距离公式预计算景点两两距离矩阵，保存到 models/geo.json，供 A* 与 2-opt 运行时直接查表。

为什么在构建期训练：
- 课程要求模型预先训练、运行时只做推理，启动快且完全离线；
- 岭回归的闭式解体积很小（几十个浮点数），适合单文件 EXE；
- 训练与预测共用同一套特征定义，保证线上离线一致。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读写景点、历史、模型 JSON。
import math  # ↑ 三角函数、高斯函数与球面距离。
import os  # ↑ 路径拼接与目录创建。
import random  # ↑ 生成带噪声的合成客流数据。
import sys  # ↑ 修改模块导入路径。

# ↓ 项目根目录：本文件位于 <项目根>/ml/，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ 用于定位 data_seed 与 models。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算与线性代数求解。

from app.core.ml import Ridge, train_test_split  # noqa: E402  ↑ 平台内置岭回归与数据划分工具。

# ↓ 景点类型（之一）：与 attractions.json 中的 category 字段保持一致。
CATEGORIES = [
    "west_lake", "temple", "pagoda", "theme_park", "wetland", "street",
    "tea", "canal", "historic", "lake", "nature", "museum", "river",
]

# ↓ 天气等级：0=晴、1=多云、2=小雨、3=雨；数值越大客流越低。
WEATHER_LEVELS = {"clear": 0.0, "cloudy": 0.33, "light_rain": 0.66, "rain": 1.0}

# ↓ 不同景点类型的“峰值放大系数”：主题乐园与寺庙的午间峰值最明显，自然类较平缓。
CATEGORY_PEAK = {
    "west_lake": 0.95, "temple": 1.05, "pagoda": 0.95, "theme_park": 1.15,
    "wetland": 0.75, "street": 1.0, "tea": 0.65, "canal": 0.7,
    "historic": 0.7, "lake": 0.7, "nature": 0.7, "museum": 0.8, "river": 0.65,
}

# ↓ 特征名：顺序必须与运行时 app/domain.py 中构造特征向量的顺序完全一致。
FEATURE_NAMES = [
                    "hour_sin", "hour_cos", "hour_sin2", "hour_cos2",
                    "weekend", "holiday", "weather", "crowd_base",
                ] + ["cat_" + c for c in CATEGORIES]


def load_attractions() -> list[dict]:
    """读取景点种子数据；缺失时给出清晰错误而不是静默失败。"""
    # ↓ 组装路径。
    path = os.path.join(ROOT, "data_seed", "attractions.json")
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析 JSON。
        data = json.load(fh)
    # ↓ 返回列表。
    return data


def hour_features(hour: float) -> list[float]:
    """把小时映射为两对正余弦特征。

    为什么用两对：杭州景区通常有“上午十点”和“下午三点”两个峰，
    一阶傅里叶项只能表示单峰，加上二阶项（周期 12 小时）才能同时刻画双峰。
    """
    # ↓ 一阶角频率（周期 24 小时）。
    a1 = 2.0 * math.pi * hour / 24.0
    # ↓ 二阶角频率（周期 12 小时）。
    a2 = 2.0 * math.pi * hour / 12.0
    # ↓ 返回四个特征。
    return [math.sin(a1), math.cos(a1), math.sin(a2), math.cos(a2)]


def synthesize_crowd(attraction: dict, hour: int, weekend: int, holiday: int,
                     weather_key: str, rng: random.Random) -> float:
    """按“双峰 + 类型 + 日类型 + 天气 + 噪声”生成一条拥挤度观测。

    输出为 0~1 的拥挤指数，0 表示空旷、1 表示寸步难行。
    """
    # ↓ 上午峰值：以 10:30 为中心的高斯峰。
    morning = 0.45 * math.exp(-((hour - 10.5) ** 2) / (2 * 1.9 ** 2))
    # ↓ 下午峰值：以 15:00 为中心的高斯峰。
    afternoon = 0.35 * math.exp(-((hour - 15.0) ** 2) / (2 * 2.1 ** 2))
    # ↓ 夜间仍有少量人流（夜市、夜景）。
    night = 0.15 if hour >= 19 else 0.0
    # ↓ 类型放大系数。
    type_mult = CATEGORY_PEAK.get(attraction["category"], 0.8)
    # ↓ 日类型系数：节假日最挤，周末次之。
    day_mult = 1.5 if holiday else (1.32 if weekend else 1.0)
    # ↓ 天气系数：下雨显著降低客流。
    weather_mult = {0.0: 1.0, 0.33: 0.92, 0.66: 0.74, 1.0: 0.58}[WEATHER_LEVELS[weather_key]]
    # ↓ 基准人气：热门景点始终更挤。
    base = float(attraction.get("crowd_base", 0.5))
    # ↓ 组合公式：基准人气占三成，时段峰型占七成，使工作日均值落在 0.5 左右。
    value = base * 0.28 + (morning + afternoon + night) * type_mult * day_mult * weather_mult
    # ↓ 叠加观测噪声，模拟统计波动。
    value += rng.gauss(0.0, 0.03)
    # ↓ 截断到合理区间。
    return round(max(0.02, min(0.96, value)), 4)


def build_or_load_history(attractions: list[dict]) -> list[dict]:
    """若历史文件不存在则合成并保存；存在则直接读取，保证可复现。"""
    # ↓ 历史文件路径。
    path = os.path.join(ROOT, "data_seed", "crowd_history.json")
    # ↓ 已存在则读取。
    if os.path.isfile(path):
        # ↓ 打开文件。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    # ↓ 固定随机种子，保证任何机器生成同一份数据。
    rng = random.Random(20261208)
    # ↓ 结果列表。
    rows: list[dict] = []
    # ↓ 遍历景点。
    for attraction in attractions:
        # ↓ 三种日类型：工作日、周末、节假日。
        for weekend, holiday, day_name in [(0, 0, "weekday"), (1, 0, "weekend"), (0, 1, "holiday")]:
            # ↓ 营业时间取整，至少覆盖 7:00-21:00。
            start = max(7, int(math.floor(attraction.get("open", 8))))
            # ↓ 结束小时。
            end = min(21, int(math.ceil(attraction.get("close", 18))))
            # ↓ 逐小时采样。
            for hour in range(start, end + 1):
                # ↓ 每个小时采样两种天气，避免数据过度平滑。
                for weather_key in ("clear", "cloudy", "light_rain"):
                    # ↓ 计算拥挤度。
                    crowd = synthesize_crowd(attraction, hour, weekend, holiday, weather_key, rng)
                    # ↓ 追加一条观测。
                    rows.append({
                        "attraction_id": attraction["id"],
                        "category": attraction["category"],
                        "day_type": day_name,
                        "weekend": weekend,
                        "holiday": holiday,
                        "hour": hour,
                        "weather": weather_key,
                        "crowd_base": attraction.get("crowd_base", 0.5),
                        "crowd": crowd,
                    })
    # ↓ 写回 data_seed，作为可审计的训练数据。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 缩进 1 空格，控制文件体积同时保持可读。
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    # ↓ 返回。
    return rows


def row_to_features(row: dict) -> list[float]:
    """把一条历史观测转换为模型输入向量。"""
    # ↓ 小时特征。
    parts = hour_features(float(row["hour"]))
    # ↓ 周末、节假日、天气、基准人气。
    parts += [float(row["weekend"]), float(row["holiday"]),
              float(WEATHER_LEVELS.get(row["weather"], 0.0)), float(row.get("crowd_base", 0.5))]
    # ↓ 类型独热编码。
    for category in CATEGORIES:
        # ↓ 是否属于该类型。
        parts.append(1.0 if row.get("category") == category else 0.0)
    # ↓ 返回。
    return parts


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """球面距离（公里）：Haversine 公式，适合城市尺度。"""
    # ↓ 地球平均半径。
    radius = 6371.0088
    # ↓ 转弧度。
    p1, p2 = math.radians(lat1), math.radians(lat2)
    # ↓ 纬度差。
    dp = math.radians(lat2 - lat1)
    # ↓ 经度差。
    dl = math.radians(lng2 - lng1)
    # ↓ Haversine 核心。
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    # ↓ 返回距离。
    return 2 * radius * math.asin(math.sqrt(a))


def build_geo(attractions: list[dict]) -> dict:
    """预计算景点两两距离矩阵（含市中心换乘枢纽），保存为 JSON。"""
    # ↓ 枢纽：龙翔桥地铁站，作为每天行程的起点与终点。
    hub = {"id": "hub_longxiangqiao", "name_en": "Longxiangqiao Hub", "name_zh": "龙翔桥枢纽",
           "lat": 30.251, "lng": 120.164}
    # ↓ 节点顺序：枢纽在前，其余按 id 排序，保证运行时索引稳定。
    nodes = [hub] + sorted(attractions, key=lambda a: a["id"])
    # ↓ 距离矩阵。
    km = []
    # ↓ 逐行。
    for a in nodes:
        # ↓ 逐列。
        km.append([round(haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]), 3) for b in nodes])
    # ↓ 返回结构。
    return {
        "hub": hub,
        "ids": [n["id"] for n in nodes],
        "names_en": [n.get("name_en", n["id"]) for n in nodes],
        "names_zh": [n.get("name_zh", n["id"]) for n in nodes],
        "coords": [[n["lat"], n["lng"]] for n in nodes],
        "km": km,
    }


def main() -> int:
    """训练并保存模型、距离矩阵，打印评估指标。"""
    # ↓ 读取景点。
    attractions = load_attractions()
    # ↓ 读取或生成客流历史。
    history = build_or_load_history(attractions)
    # ↓ 构造特征矩阵。
    X = np.asarray([row_to_features(r) for r in history], dtype=np.float64)
    # ↓ 目标向量。
    y = np.asarray([float(r["crowd"]) for r in history], dtype=np.float64)
    # ↓ 80% 训练、20% 测试，固定种子保证可复现。
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, seed=42)
    # ↓ 岭回归：alpha 取 0.8，轻微正则化即可稳定双峰特征之间的共线性。
    model = Ridge(alpha=0.8, fit_intercept=True)
    # ↓ 拟合。
    model.fit(X_train, y_train)
    # ↓ 训练集预测。
    pred_train = model.predict(X_train)
    # ↓ 测试集预测。
    pred_test = model.predict(X_test)
    # ↓ 训练 R²。
    r2_train = model.score(X_train, y_train)
    # ↓ 测试 R²。
    r2_test = model.score(X_test, y_test)
    # ↓ 测试集均方根误差。
    rmse = float(np.sqrt(np.mean((pred_test - y_test) ** 2)))
    # ↓ 测试集平均绝对误差。
    mae = float(np.mean(np.abs(pred_test - y_test)))
    # ↓ 输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保存在。
    os.makedirs(out_dir, exist_ok=True)
    # ↓ 模型载荷：运行时只需系数、截距与特征顺序。
    payload = {
        "name": "crowd-ridge-v1",
        "features": FEATURE_NAMES,
        "categories": CATEGORIES,
        "weather_levels": WEATHER_LEVELS,
        "coef": [round(float(v), 6) for v in model.coef.tolist()],
        "intercept": round(float(model.intercept), 6),
        "alpha": 0.8,
        "samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "metrics": {
            "r2_train": round(float(r2_train), 4),
            "r2_test": round(float(r2_test), 4),
            "rmse": round(rmse, 4),
            "mae": round(mae, 4),
            "target_mean": round(float(y.mean()), 4),
        },
        "note": "Synthetic hourly crowd observations; deterministic seed 20261208.",
    }
    # ↓ 写模型文件。
    with open(os.path.join(out_dir, "crowd_ridge.json"), "w", encoding="utf-8") as fh:
        # ↓ 缩进 2 空格，便于老师查看系数。
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 预计算距离矩阵。
    geo = build_geo(attractions)
    # ↓ 写距离矩阵。
    with open(os.path.join(out_dir, "geo.json"), "w", encoding="utf-8") as fh:
        # ↓ 不缩进，矩阵体积更小。
        json.dump(geo, fh, ensure_ascii=False)
    # ↓ 控制台输出训练摘要。
    print("attractions:", len(attractions), "| history rows:", len(history))
    print("Ridge alpha=0.8 | R2 train:", round(float(r2_train), 4),
          "| R2 test:", round(float(r2_test), 4),
          "| RMSE:", round(rmse, 4), "| MAE:", round(mae, 4))
    print("saved:", os.path.join(out_dir, "crowd_ridge.json"))
    print("saved:", os.path.join(out_dir, "geo.json"), "| nodes:", len(geo["ids"]))
    # ↓ 成功退出。
    return 0


# ↓ 只有直接运行时才执行训练。
if __name__ == "__main__":
    # ↓ 以返回码作为退出码。
    sys.exit(main())
