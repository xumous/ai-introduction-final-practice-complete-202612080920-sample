# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码，中文注释与模型说明需要。
"""
train_price.py —— 训练农产品价格预测模型（岭回归 + 回归神经网络）并保存权重。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_price.py
可选参数：
    --regen   强制重新生成 data_seed/weather.json 与 data_seed/prices.json
              （默认只在文件缺失时生成，保证已有数据不会被意外覆盖）

训练流程（与课程要求的“季节分解 + 滞后特征 + 岭回归 + 深度神经网络”一致）：
1. 读取 products.json 的产品目录与气象/价格数据；若缺失则用确定性随机种子生成；
2. 对每个产品构造监督数据集：年内正余弦、lag1/7/14、ma7/ma14、动量、周偏离、气象特征；
3. 按时间顺序切分 70% 训练 / 10% 验证 / 20% 测试（绝不随机打乱，避免未来信息泄露）；
4. 在验证集上网格搜索岭回归 alpha 与“岭回归/神经网络”融合权重；
5. 在测试集上报告 MAE / RMSE / R² / MAPE，并附“季节朴素基线”作对照；
6. 用验证残差的 5%/95% 分位数估计置信区间半宽；
7. 用全量数据重训最终模型并保存：
   - models/price_models.json  岭回归系数、标准化参数、指标、残差区间、季节曲线、气象气候态
   - models/price_mlp.json     每个产品的神经网络权重
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import argparse  # ↑ 解析 --regen 参数。
import json  # ↑ 读写 JSON 数据与模型。
import os  # ↑ 路径拼接。
import sys  # ↑ 修改导入路径与退出码。
from datetime import date, timedelta  # ↑ 生成日期序列。

# ↓ 把项目根目录加入 sys.path，保证能导入 app.core.agri。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 插入到搜索路径首位，避免同名模块干扰。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算。

from app.core import agri  # noqa: E402  ↑ 共享的特征工程、岭回归封装、MLP 与季节分解。
from app.core.ml import Ridge  # noqa: E402  ↑ 平台已验证的岭回归。

# ↓ 数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型目录。
MODEL_DIR = os.path.join(ROOT, "models")

# ↓ 数据结束日期：固定为 2026-12-07，保证演示数据与报告一致、可复现。
END_DATE = date(2026, 12, 7)
# ↓ 历史长度：420 天覆盖完整年度周期，满足“至少 180 天”的要求。
DAYS = 420
# ↓ 气象与价格生成的固定随机种子。
GEN_SEED = 20261207


def _load_json(path: str):
    """读取 JSON 文件；不存在时返回 None，让调用方决定是否生成。"""
    # ↓ 文件不存在直接返回 None。
    if not os.path.isfile(path):
        # ↓ 明确返回空。
        return None
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析并返回。
        return json.load(fh)


def _write_json(path: str, payload) -> None:
    """以 UTF-8、保留中文、缩进 2 空格写 JSON，便于人工检查与版本管理。"""
    # ↓ 确保目录存在。
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # ↓ 写文件。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；indent=2 便于阅读。
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def build_dates() -> list[date]:
    """生成从 END_DATE 往前推 DAYS 天的连续日期序列。"""
    # ↓ 起始日期 = 结束日期 - (DAYS-1) 天。
    start = END_DATE - timedelta(days=DAYS - 1)
    # ↓ 列表推导生成连续日期。
    return [start + timedelta(days=i) for i in range(DAYS)]


def generate_weather(dates: list[date], seed: int = GEN_SEED) -> dict:
    """生成具有真实季节规律的模拟气象数据（临安地区量级）。

    设计要点：
    - 气温：年均 17℃，7 月峰值，叠加 AR(1) 噪声，模拟连续冷暖过程；
    - 降雨：梅雨（6 月中）与台风季（8 月中）两个高斯峰，按“有雨/无雨”两段生成；
    - 日照：与降雨负相关，冬季偏少，叠加噪声。
    这样气象特征与价格之间才有可学习的真实关系，而不是纯随机数。
    """
    # ↓ 固定种子的随机数生成器，保证每次生成完全一致。
    rng = np.random.default_rng(seed)
    # ↓ 气温序列容器。
    temperature: list[float] = []
    # ↓ 上一日温度异常，用于 AR(1) 连续性。
    temp_anomaly = 0.0
    # ↓ 降雨容器。
    rainfall: list[float] = []
    # ↓ 日照容器。
    sunlight: list[float] = []
    # ↓ 逐日生成。
    for day in dates:
        # ↓ 年内序号。
        doy = agri.doy_of(day)
        # ↓ 季节基准气温：7 月中旬最高。
        base_temp = 17.0 + 11.0 * np.sin(2.0 * np.pi * (doy - 105) / 365.0)
        # ↓ AR(1) 噪声：0.65 的自相关 + 新扰动。
        temp_anomaly = 0.65 * temp_anomaly + rng.normal(0.0, 1.3)
        # ↓ 当日气温 = 季节基准 + 连续异常。
        temp = float(base_temp + temp_anomaly)
        # ↓ 梅雨概率峰：6 月中旬。
        plum = 0.30 * np.exp(-((doy - 170) / 38.0) ** 2)
        # ↓ 台风季概率峰：8 月中旬。
        typhoon = 0.22 * np.exp(-((doy - 228) / 45.0) ** 2)
        # ↓ 基础降雨概率，冬季略低。
        base_prob = 0.18 + 0.06 * np.sin(2.0 * np.pi * (doy - 60) / 365.0)
        # ↓ 当日下雨概率，夹在 [0.03, 0.75]。
        rain_prob = float(np.clip(base_prob + plum + typhoon, 0.03, 0.75))
        # ↓ 是否下雨。
        if rng.random() < rain_prob:
            # ↓ 雨量服从对数正态，偶发暴雨。
            rain = float(rng.lognormal(mean=1.35, sigma=0.85))
        else:
            # ↓ 无雨。
            rain = 0.0
        # ↓ 当日日照：与降雨负相关，夏季略长。
        sun = 6.1 - 0.20 * rain + 1.6 * np.sin(2.0 * np.pi * (doy - 80) / 365.0) + rng.normal(0.0, 0.75)
        # ↓ 日照夹在 [0.2, 11] 小时。
        sun = float(np.clip(sun, 0.2, 11.0))
        # ↓ 记录气温，保留 2 位小数。
        temperature.append(round(temp, 2))
        # ↓ 记录降雨。
        rainfall.append(round(rain, 2))
        # ↓ 记录日照。
        sunlight.append(round(sun, 2))
    # ↓ 返回与 dates 等长的气象数据。
    return {
        "region": "Lin'an, Hangzhou, Zhejiang",
        "region_zh": "浙江杭州临安",
        "unit": {"temperature": "degC", "rainfall": "mm", "sunlight": "hour"},
        "days": [
            {
                "date": dates[i].isoformat(),
                "temperature": temperature[i],
                "rainfall": rainfall[i],
                "sunlight": sunlight[i],
            }
            for i in range(len(dates))
        ],
        "note": "Synthetic but seasonally realistic weather (deterministic seed 20261207).",
        "note_zh": "季节性真实的合成气象数据（固定随机种子 20261207，可复现）。",
    }


def generate_prices(products: list[dict], dates: list[date], weather: dict) -> dict:
    """按 products.json 中的 profile 生成各产品价格。

    价格模型（乘法结构）：
    price = base
            × (1 + trend × 时间进度)              ← 长期趋势
            × (1 + annual_amp·cos(年周期) + semi_amp·cos(半年周期))  ← 季节
            × (1 + 气温敏感度·(T-18) + 降雨敏感度·R + 日照敏感度·(S-5.5)) ← 气象
            × (1 + weekend_amp·cos(2π·t/7))       ← 周内节律
            × (1 + 噪声) × 偶发冲击
    各系数来自产品目录，因此 data_seed 完全可复现。
    """
    # ↓ 价格容器：code -> 价格列表。
    result: dict[str, dict] = {}
    # ↓ 逐产品生成。
    for index, product in enumerate(products):
        # ↓ 取生成参数。
        profile = product["profile"]
        # ↓ 为每个产品使用独立随机流，增删产品不会影响其它产品的数据。
        rng = np.random.default_rng(GEN_SEED + 100 + index)
        # ↓ 价格列表。
        prices: list[float] = []
        # ↓ 价格随机游走残差，制造连续的小波动。
        ar = 0.0
        # ↓ 时间跨度，用于把 trend 摊到整个区间。
        span = max(1, len(dates) - 1)
        # ↓ 逐日生成。
        for t, day in enumerate(dates):
            # ↓ 年内序号。
            doy = agri.doy_of(day)
            # ↓ 长期趋势乘数。
            trend = 1.0 + float(profile.get("trend", 0.0)) * (t / span)
            # ↓ 年周期季节乘数。
            annual = 1.0 + float(profile.get("annual_amp", 0.0)) * np.cos(
                2.0 * np.pi * (doy - float(profile.get("peak_doy", 1))) / 365.0)
            # ↓ 半年周期季节乘数。
            semi = 1.0 + float(profile.get("semi_amp", 0.0)) * np.cos(
                4.0 * np.pi * (doy - float(profile.get("semi_peak_doy", 1))) / 365.0)
            # ↓ 当日气象。
            temp = float(weather["days"][t]["temperature"])
            # ↓ 当日降雨。
            rain = float(weather["days"][t]["rainfall"])
            # ↓ 当日日照。
            sun = float(weather["days"][t]["sunlight"])
            # ↓ 气象乘数：各敏感度是对价格的相对影响。
            weather_mult = 1.0 + float(profile.get("temp_sensitivity", 0.0)) * (temp - 18.0) + float(
                profile.get("rain_sensitivity", 0.0)) * rain + float(profile.get("sun_sensitivity", 0.0)) * (sun - 5.5)
            # ↓ 气象影响夹在 [0.72, 1.38]，防止极端天气把价格推到不合理区间。
            weather_mult = float(np.clip(weather_mult, 0.72, 1.38))
            # ↓ 周内节律：周末批发市场略有溢价。
            weekly = 1.0 + float(profile.get("weekend_amp", 0.0)) * np.cos(2.0 * np.pi * t / 7.0)
            # ↓ AR(1) 小波动，连续两天的行情相关。
            ar = 0.6 * ar + rng.normal(0.0, float(profile.get("noise", 0.02)))
            # ↓ 噪声乘数。
            noise = 1.0 + float(ar)
            # ↓ 偶发冲击：极端天气/集中上市造成跳价。
            shock = 1.0
            # ↓ 以一定概率触发。
            if rng.random() < float(profile.get("spike_prob", 0.0)):
                # ↓ 冲击幅度。
                shock = 1.0 + float(profile.get("spike_size", 0.0))
            # ↓ 合成价格。
            price = float(
                profile.get("base_price", 10.0)) * trend * annual * semi * weather_mult * weekly * noise * shock
            # ↓ 下限保护：不低于基准价的 45%，避免出现负价或荒唐低价。
            price = max(price, float(profile.get("base_price", 10.0)) * 0.45)
            # ↓ 保留 2 位小数，贴近真实报价。
            prices.append(round(price, 2))
        # ↓ 保存该产品信息。
        result[product["code"]] = {
            "name_en": product["name_en"],
            "name_zh": product["name_zh"],
            "unit": product["unit"],
            "prices": prices,
        }
    # ↓ 返回价格数据。
    return {
        "region": "Lin'an, Hangzhou, Zhejiang",
        "start_date": dates[0].isoformat(),
        "end_date": dates[-1].isoformat(),
        "days": len(dates),
        "products": result,
        "note": "Deterministic synthetic prices generated from products.json profiles + weather.json.",
        "note_zh": "由 products.json 的 profile 与 weather.json 确定性生成的合成价格，可完全复现。",
    }


def chronological_split(n: int) -> tuple[slice, slice, slice]:
    """按时间顺序返回训练/验证/测试切片的下标区间。

    70% 训练、10% 验证、20% 测试；验证集至少 12 个样本、测试集至少 20 个样本，
    数据量不足时自动调整，保证三部分都非空。
    """
    # ↓ 测试集大小。
    n_test = max(20, int(round(n * 0.20)))
    # ↓ 验证集大小。
    n_val = max(12, int(round(n * 0.10)))
    # ↓ 训练集至少保留 30 行，防止小样本把训练集挤没。
    while n - n_test - n_val < 30 and n_val > 3:
        # ↓ 逐步压缩验证集。
        n_val -= 1
    # ↓ 训练集结束位置。
    train_end = n - n_test - n_val
    # ↓ 返回三个切片。
    return slice(0, train_end), slice(train_end, train_end + n_val), slice(train_end + n_val, n)


def select_blend(y_true, pred_a, pred_b) -> tuple[float, float]:
    """在验证集上网格搜索融合权重 w：pred = w·A + (1-w)·B，最小化 MAE。

    返回 (最优权重, 对应 MAE)。权重越大越信任模型 A（岭回归）。
    设计约束：w 只在 [0.5, 1.0] 内搜索，即岭回归至少占一半权重。
    原因：价格序列存在长期趋势，测试窗口的取值可能超出训练区间，
    神经网络的 ReLU 结构无法像线性模型那样外推；把线性模型作为“锚”
    可以避免验证集偶然偏好网络时，把整段预测带偏。这是建模先验，不是调参作弊。
    """
    # ↓ 转数组。
    truth = np.asarray(y_true, dtype=np.float64)
    # ↓ 模型 A 预测。
    a = np.asarray(pred_a, dtype=np.float64)
    # ↓ 模型 B 预测。
    b = np.asarray(pred_b, dtype=np.float64)
    # ↓ 初始最优。
    best_w = 1.0
    # ↓ 初始最优误差。
    best_mae = float("inf")
    # ↓ 从 0.5 到 1.0，以 0.05 为步长搜索（第 10 步到第 20 步）。
    for step in range(10, 21):
        # ↓ 当前权重。
        w = step / 20.0
        # ↓ 融合预测。
        blended = w * a + (1.0 - w) * b
        # ↓ MAE。
        mae = float(np.mean(np.abs(truth - blended)))
        # ↓ 更优则更新。
        if mae < best_mae:
            # ↓ 记录权重。
            best_w = float(w)
            # ↓ 记录误差。
            best_mae = mae
    # ↓ 返回。
    return best_w, best_mae


def train_product(product: dict, dates: list[date], prices: list[float], weather: dict, climatology: dict) -> tuple[
    dict, dict]:
    """训练单个产品的岭回归与神经网络，返回 (模型元数据, MLP 权重)。

    注意：评估用的模型只用“训练+验证”数据拟合，测试集完全不参与训练与调参；
    最终部署权重再用全量数据重训，两者分开，保证指标诚实。
    """
    # ↓ 组装气象数组字典。
    weather_arrays = {
        "temperature": np.asarray([row["temperature"] for row in weather["days"]], dtype=np.float64),
        "rainfall": np.asarray([row["rainfall"] for row in weather["days"]], dtype=np.float64),
        "sunlight": np.asarray([row["sunlight"] for row in weather["days"]], dtype=np.float64),
    }
    # ↓ 构造监督数据集。
    X, y, used = agri.build_dataset(prices, weather_arrays, dates)
    # ↓ 样本太少时抛出异常，提示调用方检查数据。
    if len(y) < 40:
        # ↓ 明确错误信息。
        raise ValueError(f"Not enough samples for {product['code']}: {len(y)}")
    # ↓ 按时间切分。
    train_slice, val_slice, test_slice = chronological_split(len(y))
    # ↓ 训练集特征。
    X_train, y_train = X[train_slice], y[train_slice]
    # ↓ 验证集。
    X_val, y_val = X[val_slice], y[val_slice]
    # ↓ 测试集。
    X_test, y_test = X[test_slice], y[test_slice]
    # ↓ 用训练集统计量标准化，防止验证/测试信息泄露。
    mean, std = agri.fit_standardizer(X_train)
    # ↓ 标准化后的训练集。
    X_train_s = agri.apply_standardizer(X_train, mean, std)
    # ↓ 验证集。
    X_val_s = agri.apply_standardizer(X_val, mean, std)
    # ↓ 测试集。
    X_test_s = agri.apply_standardizer(X_test, mean, std)
    # ↓ 在训练集上网格搜索 alpha，以验证集 MAE 为准则。
    alpha, alpha_info = agri.choose_alpha(X_train_s, y_train, X_val_s, y_val)
    # ↓ 用选中的 alpha 拟合“训练+验证”模型（用于测试评估）。
    eval_ridge = Ridge(alpha=alpha).fit(np.vstack([X_train_s, X_val_s]), np.concatenate([y_train, y_val]))
    # ↓ 融合评估：先训练评估用神经网络。
    eval_mlp = agri.MLPRegressor(hidden=(32, 16), epochs=600, lr=0.01, l2=1e-4, seed=42, batch_size=32)
    # ↓ 用训练+验证数据训练。
    eval_mlp.fit(np.vstack([X_train_s, X_val_s]), np.concatenate([y_train, y_val]))
    # ↓ 验证集上的岭回归预测。
    val_ridge_pred = eval_ridge.predict(X_val_s)
    # ↓ 验证集上的网络预测。
    val_mlp_pred = eval_mlp.predict(X_val_s)
    # ↓ 选择融合权重。
    blend_weight, _ = select_blend(y_val, val_ridge_pred, val_mlp_pred)
    # ↓ 验证集融合预测。
    val_ensemble = blend_weight * val_ridge_pred + (1.0 - blend_weight) * val_mlp_pred
    # ↓ 验证残差，用于区间估计。
    val_residual = y_val - val_ensemble
    # ↓ 残差分位数。
    interval = agri.residual_quantiles(val_residual)
    # ↓ 测试集岭回归预测。
    test_ridge = eval_ridge.predict(X_test_s)
    # ↓ 测试集网络预测。
    test_mlp = eval_mlp.predict(X_test_s)
    # ↓ 测试集融合预测。
    test_ensemble = blend_weight * test_ridge + (1.0 - blend_weight) * test_mlp
    # ↓ 季节朴素基线：直接用 7 天前的价格预测（需要对应原下标 >= 7）。
    baseline_pred = np.asarray([prices[i - 7] for i in [used[j] for j in range(test_slice.start, test_slice.stop)]],
                               dtype=np.float64)
    # ↓ 各模型指标。
    metrics = {
        "ridge": agri.regression_metrics(y_test, test_ridge),
        "mlp": agri.regression_metrics(y_test, test_mlp),
        "ensemble": agri.regression_metrics(y_test, test_ensemble),
        "baseline": agri.regression_metrics(y_test, baseline_pred),
    }
    # ↓ 用全量数据重训最终部署权重：先重算标准化参数。
    full_mean, full_std = agri.fit_standardizer(X)
    # ↓ 全量标准化。
    X_full = agri.apply_standardizer(X, full_mean, full_std)
    # ↓ 最终岭回归。
    final_ridge = Ridge(alpha=alpha).fit(X_full, y)
    # ↓ 最终神经网络。
    final_mlp = agri.MLPRegressor(hidden=(32, 16), epochs=600, lr=0.01, l2=1e-4, seed=42, batch_size=32)
    # ↓ 全量训练。
    final_mlp.fit(X_full, y)
    # ↓ 季节分解：用全量价格与日期，供探索页与解释使用。
    seasonal = agri.decompose(prices, dates)
    # ↓ 产品元数据（不含权重，权重单独保存）。
    meta = {
        "code": product["code"],
        "name_en": product["name_en"],
        "name_zh": product["name_zh"],
        "unit": product["unit"],
        "category": product["category"],
        "season_start": product["season_start"],
        "season_end": product["season_end"],
        "shelf_life_days": product["shelf_life_days"],
        "samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "val_samples": int(len(y_val)),
        "test_samples": int(len(y_test)),
        "alpha": float(alpha),
        "alpha_search": alpha_info,
        "blend_weight": round(float(blend_weight), 3),
        "ridge": {
            "coef": [round(float(v), 6) for v in final_ridge.coef],
            "intercept": round(float(final_ridge.intercept), 6),
            "mean": [round(float(v), 6) for v in full_mean],
            "std": [round(float(v), 6) for v in full_std],
        },
        "metrics": metrics,
        "interval": interval,
        "seasonal": seasonal,
        "last_date": dates[-1].isoformat(),
        "last_price": round(float(prices[-1]), 2),
        "first_date": dates[0].isoformat(),
    }
    # ↓ 返回元数据与网络权重。
    return meta, final_mlp.to_dict()


def main() -> int:
    """主流程：准备数据 → 逐产品训练 → 保存模型 → 打印摘要。"""
    # ↓ 解析命令行。
    parser = argparse.ArgumentParser(description="Train AgriPrice forecasting models.")
    # ↓ --regen 强制重新生成数据。
    parser.add_argument("--regen", action="store_true", help="Regenerate weather.json and prices.json before training.")
    # ↓ 解析参数。
    args = parser.parse_args()
    # ↓ 产品目录路径。
    products_path = os.path.join(SEED_DIR, "products.json")
    # ↓ 读取产品目录。
    catalogue = _load_json(products_path)
    # ↓ 没有目录无法继续。
    if not catalogue or not catalogue.get("products"):
        # ↓ 打印错误并退出。
        print("Missing data_seed/products.json")
        # ↓ 返回错误码。
        return 1
    # ↓ 产品列表。
    products = catalogue["products"]
    # ↓ 日期序列。
    dates = build_dates()
    # ↓ 气象文件路径。
    weather_path = os.path.join(SEED_DIR, "weather.json")
    # ↓ 价格文件路径。
    prices_path = os.path.join(SEED_DIR, "prices.json")
    # ↓ 读取现有气象数据。
    weather = None if args.regen else _load_json(weather_path)
    # ↓ 读取现有价格数据。
    prices_data = None if args.regen else _load_json(prices_path)
    # ↓ 缺失或长度不一致时重新生成气象。
    if not weather or len(weather.get("days", [])) != len(dates) or weather["days"][0]["date"] != dates[0].isoformat():
        # ↓ 生成气象。
        weather = generate_weather(dates)
        # ↓ 写文件。
        _write_json(weather_path, weather)
        # ↓ 提示。
        print("generated:", weather_path)
    # ↓ 缺失价格时重新生成（需要气象已就绪）。
    if not prices_data or prices_data.get("days") != len(dates) or prices_data.get("start_date") != dates[
        0].isoformat():
        # ↓ 生成价格。
        prices_data = generate_prices(products, dates, weather)
        # ↓ 写文件。
        _write_json(prices_path, prices_data)
        # ↓ 提示。
        print("generated:", prices_path)
    # ↓ 气象数组字典，供气候态计算。
    weather_arrays = {
        "temperature": np.asarray([row["temperature"] for row in weather["days"]], dtype=np.float64),
        "rainfall": np.asarray([row["rainfall"] for row in weather["days"]], dtype=np.float64),
        "sunlight": np.asarray([row["sunlight"] for row in weather["days"]], dtype=np.float64),
    }
    # ↓ 计算全球气象气候态。
    climatology = agri.weather_climatology(weather_arrays, dates)
    # ↓ 汇总各产品元数据。
    models: dict[str, dict] = {}
    # ↓ 汇总各产品网络权重。
    mlp_payload: dict[str, dict] = {}
    # ↓ 逐产品训练。
    for product in products:
        # ↓ 价格序列。
        series = prices_data["products"][product["code"]]["prices"]
        # ↓ 训练并拿到元数据与权重。
        meta, mlp_dict = train_product(product, dates, series, weather, climatology)
        # ↓ 保存。
        models[product["code"]] = meta
        # ↓ 保存网络。
        mlp_payload[product["code"]] = mlp_dict
        # ↓ 控制台输出每个产品的关键指标。
        print(
            "trained", product["code"],
            "| alpha", meta["alpha"],
            "| blend", meta["blend_weight"],
            "| ridge MAE", meta["metrics"]["ridge"]["mae"],
            "| mlp MAE", meta["metrics"]["mlp"]["mae"],
            "| ens R2", meta["metrics"]["ensemble"]["r2"],
        )
    # ↓ 汇总指标：按测试样本数加权平均，避免小样本产品被高估。
    aggregate: dict[str, dict] = {}
    # ↓ 对三个模型分别汇总。
    for model_name in ("ridge", "mlp", "ensemble", "baseline"):
        # ↓ 加权累计。
        total_weight = 0
        # ↓ 各指标累计。
        acc = {"mae": 0.0, "rmse": 0.0, "r2": 0.0, "mape": 0.0}
        # ↓ 遍历产品。
        for meta in models.values():
            # ↓ 样本权重。
            weight = max(1, int(meta["test_samples"]))
            # ↓ 累计权重。
            total_weight += weight
            # ↓ 逐指标加权。
            for key in acc:
                # ↓ 累加。
                acc[key] += float(meta["metrics"][model_name][key]) * weight
        # ↓ 除以总权重。
        aggregate[model_name] = {key: round(value / max(1, total_weight), 4) for key, value in acc.items()}
    # ↓ 模型文件主结构。
    payload = {
        "generated_at": f"{END_DATE.isoformat()}T00:00:00Z",
        "seed": GEN_SEED,
        "target": "daily_price",
        "features": agri.FEATURE_NAMES,
        "warmup": agri.WARMUP,
        "hidden": [32, 16],
        "ridge_alpha_grid": [0.1, 0.3, 1.0, 3.0, 10.0],
        "climatology": climatology,
        "products": models,
        "aggregate": aggregate,
        "notes_en": "Chronological 70/10/20 split; ridge alpha and ensemble weight chosen on validation; the ensemble keeps at least 50% weight on Ridge so the linear model anchors extrapolation. Metrics are reported on the untouched test window.",
        "notes_zh": "按时间 70/10/20 切分；岭回归 alpha 与融合权重在验证集选择；融合中岭回归权重不低于 50%，由线性模型为外推提供锚点。指标在未参与训练的测试窗口上计算。",
    }
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 写模型元数据。
    _write_json(os.path.join(MODEL_DIR, "price_models.json"), payload)
    # ↓ 写网络权重。
    _write_json(os.path.join(MODEL_DIR, "price_mlp.json"), {"hidden": [32, 16], "products": mlp_payload})
    # ↓ 打印汇总。
    print("aggregate:", json.dumps(aggregate, ensure_ascii=False))
    # ↓ 打印保存位置。
    print("saved:", os.path.join(MODEL_DIR, "price_models.json"))
    # ↓ 成功退出。
    return 0


if __name__ == "__main__":
    # ↓ 执行主流程并以其返回值作为退出码。
    sys.exit(main())
