# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码，保证中文注释与提示文案不乱码。
"""
domain.py —— 农产品价格波动预测（AgriPrice）的业务后端。

功能总览（全部位于 /api/domain/agri 下，除特别说明外都需要登录）：
- GET  /products         产品目录（内置 6 个 + 当前用户导入的序列）
- GET  /history          单个产品的历史价格与气象序列
- POST /forecast         未来 7 天预测：点预测 + 置信区间 + 模型对比 + 采摘建议
- POST /import           导入 CSV（支持已上传文件 stored_name 或直接粘贴文本）
- GET  /imports          导入历史列表（管理员可看全部）
- GET  /imports/<id>     导入详情（含错误行与预览）
- DELETE /imports/<id>   删除导入产品及其价格点
- GET  /stats            个人统计与近期产品行情
- GET  /model            模型卡片、指标、公式与知识库（Method 页使用）
- GET  /explorer         多产品对比与季节曲线（Explorer 页使用）
- GET  /admin/overview   管理端总览（仅管理员）

算法真实实现位于 app/core/agri.py：季节项、滞后特征、岭回归、回归神经网络、
残差分位数区间、递归多步预测；这里只负责数据存取、权限、参数校验与结果组装。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import csv  # ↑ 解析导入的 CSV 文本。
import io  # ↑ 把字符串包装成带 read 接口的流，供 csv.reader 使用。
import json  # ↑ 读写模型文件与导入详情。
import os  # ↑ 读取上传文件与模型路径。
import re  # ↑ 从价格单元格中提取数字。
import time  # ↑ 生成唯一的产品编码。
from datetime import date, timedelta  # ↑ 日期运算与年份序号。

import numpy as np  # ↑ 与算法核心一致，用于加载权重与矩阵运算。
from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图与请求对象。

from . import config, db  # ↑ 路径配置与数据访问层。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import agri  # ↑ 共享的特征工程、MLP、季节分解与递归预测。

# ↓ 业务蓝图：统一挂在 /api/domain/agri 下。
bp = Blueprint("agri_price", __name__, url_prefix="/api/domain/agri")

# ↓ 导入 CSV 的最大数据行数：防止超大文件拖慢服务。
MAX_IMPORT_ROWS = 5000
# ↓ 导入文本的最大字节数：2 MB 足够容纳数万行日价格。
MAX_IMPORT_BYTES = 2 * 1024 * 1024
# ↓ 预测所需的最小历史点数：14 个滞后 + 至少 14 个可训练样本（共 28 天）。
MIN_SERIES_POINTS = agri.WARMUP + 14
# ↓ 一次最多对比的产品数量：控制图表可读性与响应大小。
MAX_COMPARE = 4


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用始终能启动。"""
    # ↓ 尝试读取。
    try:
        # ↓ UTF-8 打开。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 任何异常都降级为默认值，并让上层通过 available 字段提示。
        return default


# ↓ 训练好的模型元数据（岭回归系数、指标、区间、季节曲线、气象气候态）。
MODELS = _load_json(os.path.join(config.MODEL_DIR, "price_models.json"), {})
# ↓ 神经网络权重：code -> 层参数。
MLP_PAYLOAD = _load_json(os.path.join(config.MODEL_DIR, "price_mlp.json"), {})
# ↓ 产品目录：种子阶段写库，同时用于补充展示字段。
CATALOGUE = _load_json(os.path.join(config.SEED_DIR, "products.json"), {})
# ↓ 方法页知识库。
CORPUS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {})
# ↓ 神经网络实例缓存：避免每次请求都从 JSON 重建矩阵。
_MLP_CACHE: dict[str, agri.MLPRegressor | None] = {}


def _trained_product(code: str) -> dict | None:
    """返回某个产品的训练元数据；未训练过则返回 None。"""
    # ↓ products 可能不存在，使用空字典兜底。
    return (MODELS.get("products") or {}).get(code)


def _mlp_for(code: str) -> agri.MLPRegressor | None:
    """按需构建并缓存神经网络；权重缺失或损坏时返回 None。"""
    # ↓ 已缓存则直接返回（包括缓存的 None）。
    if code in _MLP_CACHE:
        # ↓ 命中缓存。
        return _MLP_CACHE[code]
    # ↓ 取出该产品的权重。
    payload = (MLP_PAYLOAD.get("products") or {}).get(code)
    # ↓ 没有权重视为不可用。
    if not payload:
        # ↓ 缓存 None，避免重复查找。
        _MLP_CACHE[code] = None
        # ↓ 返回。
        return None
    # ↓ 尝试重建网络。
    try:
        # ↓ 构造实例。
        model = agri.MLPRegressor.from_dict(payload)
    except Exception:
        # ↓ 权重损坏时降级为“无神经网络”，预测仍可用岭回归。
        model = None
    # ↓ 写入缓存。
    _MLP_CACHE[code] = model
    # ↓ 返回。
    return model


def _climatology() -> dict:
    """返回气象气候态；模型文件缺失时返回空字典，由 clim_value 使用安全默认值。"""
    # ↓ 直接取模型文件中的气候态。
    return MODELS.get("climatology") or {}


def _fail(message: str, status: int = 400, error: str = "bad_request"):
    """统一的失败响应：前端只需读取 message 即可展示。"""
    # ↓ 返回 JSON 与状态码。
    return jsonify({"ok": False, "error": error, "message": message}), status


def _accessible(product: dict | None) -> bool:
    """判断当前用户是否有权访问某个产品。

    规则：内置产品所有人可见；导入产品仅所有者与管理员可见。
    """
    # ↓ 产品不存在直接拒绝。
    if not product:
        # ↓ 无权。
        return False
    # ↓ 内置产品（owner=0）所有人可见。
    if not int(product.get("is_imported", 0)):
        # ↓ 允许。
        return True
    # ↓ 管理员可以查看全部。
    if g.user["role"] == "admin":
        # ↓ 允许。
        return True
    # ↓ 其余情况必须是所有者。
    return int(product.get("owner_user_id", 0)) == int(g.user["id"])


def _get_product(code: str) -> dict | None:
    """按编码读取产品行。"""
    # ↓ 参数化查询，避免 SQL 注入。
    return db.query("SELECT * FROM agri_products WHERE code = ?", (code,), one=True)


def _points(code: str) -> list[dict]:
    """按日期升序读取某个产品的全部价格点。"""
    # ↓ 升序对时间序列至关重要：特征工程假设下标越大日期越新。
    return db.query(
        "SELECT date, price, temperature, rainfall, sunlight FROM agri_points WHERE code = ? ORDER BY date ASC",
        (code,))


def _product_view(row: dict, latest: dict | None = None) -> dict:
    """把数据库产品行转换为前端结构，并附带模型可用性。"""
    # ↓ 训练元数据可能不存在（导入产品）。
    trained = _trained_product(row["code"])
    # ↓ 返回结构。
    return {
        "code": row["code"],
        "name_en": row["name_en"],
        "name_zh": row["name_zh"],
        "category": row["category"],
        "unit": row["unit"],
        "season_start": int(row["season_start"]),
        "season_end": int(row["season_end"]),
        "description_en": row.get("description_en", ""),
        "description_zh": row.get("description_zh", ""),
        "is_imported": bool(row["is_imported"]),
        "is_owned": (not int(row["is_imported"])) or g.user["role"] == "admin" or int(row["owner_user_id"]) == int(
            g.user["id"]),
        "has_model": trained is not None,
        "has_mlp": _mlp_for(row["code"]) is not None,
        "shelf_life_days": int(row.get("shelf_life_days") or (trained or {}).get("shelf_life_days") or 7),
        "latest": latest,
        "metrics": (trained or {}).get("metrics"),
        "season_strength": ((trained or {}).get("seasonal") or {}).get("season_strength"),
    }


def _latest_point(code: str) -> dict | None:
    """读取某产品最新一条价格点。"""
    # ↓ 按日期倒序取一条。
    return db.query("SELECT date, price FROM agri_points WHERE code = ? ORDER BY date DESC LIMIT 1", (code,), one=True)


def _price_stats(points: list[dict], days: int = 30) -> dict:
    """计算最近 N 天的最低价、最高价、均价与涨跌幅。"""
    # ↓ 取最后 days 个点。
    window = points[-days:]
    # ↓ 没有数据返回空结构。
    if not window:
        # ↓ 全 0。
        return {"avg": 0.0, "min": 0.0, "max": 0.0, "change_pct": 0.0, "days": 0, "last": 0.0, "last_date": ""}
    # ↓ 价格数组。
    values = np.asarray([float(p["price"]) for p in window], dtype=np.float64)
    # ↓ 首尾涨跌幅，分母做保护。
    change = (values[-1] / values[0] - 1.0) * 100.0 if abs(values[0]) > 1e-9 else 0.0
    # ↓ 返回统计。
    return {
        "avg": round(float(values.mean()), 2),
        "min": round(float(values.min()), 2),
        "max": round(float(values.max()), 2),
        "change_pct": round(float(change), 2),
        "days": len(window),
        "last": round(float(values[-1]), 2),
        "last_date": window[-1]["date"],
    }


def _season_in(month: int, start: int, end: int) -> bool:
    """判断月份是否落在采收季内；跨年（如 12-4 月）需要特殊处理。"""
    # ↓ 起始月份小于等于结束月份表示不跨年。
    if start <= end:
        # ↓ 普通区间判断。
        return start <= month <= end
    # ↓ 跨年：月份大于等于起点或小于等于终点。
    return month >= start or month <= end


def _harvest_advice(product: dict, forecasts: list[dict], last_price: float, last_date: date) -> dict:
    """根据预测路径、采收季与保质期生成采摘/销售建议。

    决策逻辑（可解释）：
    1. 若当前月份不在采收季：建议错季销售/仓储，并提示保质期约束；
    2. 若预测峰值比现价高 2% 以上，且等待天数不超过保质期：建议等待采收；
    3. 若预测整体下跌 1% 以上：建议尽快出售；
    4. 其余情况：建议继续观察，不急于动作。
    """
    # ↓ 预测价格列表。
    prices = [float(item["price"]) for item in forecasts]
    # ↓ 至少需要一个预测点。
    if not prices or abs(last_price) < 1e-9:
        # ↓ 兜底建议。
        return {
            "action": "monitor",
            "title_en": "Not enough data",
            "title_zh": "数据不足",
            "detail_en": "Import more history to receive a harvest recommendation.",
            "detail_zh": "请导入更多历史数据后再获取采摘建议。",
            "confidence": 0.3,
        }
    # ↓ 峰值与对应下标。
    best_index = int(np.argmax(prices))
    # ↓ 峰值价格。
    best_price = prices[best_index]
    # ↓ 峰值相对现价的涨幅。
    peak_gain = (best_price / last_price - 1.0) * 100.0
    # ↓ 7 天平均涨幅。
    avg_gain = (float(np.mean(prices)) / last_price - 1.0) * 100.0
    # ↓ 到峰值的天数（从明天算起）。
    days_to_peak = best_index + 1
    # ↓ 采收季判断。
    in_season = _season_in(last_date.month, int(product["season_start"]), int(product["season_end"]))
    # ↓ 保质期。
    shelf = int(product.get("shelf_life_days") or 7)
    # ↓ 区间平均半宽占价格的比例，用于衡量不确定性。
    band_ratio = float(np.mean(
        [(float(item["upper"]) - float(item["lower"])) / max(1e-6, float(item["price"])) for item in forecasts]))
    # ↓ 置信度：区间越窄越可信，夹在 [0.3, 0.95]。
    confidence = round(float(np.clip(0.96 - 1.6 * band_ratio, 0.3, 0.95)), 2)
    # ↓ 决定动作。
    if not in_season:
        # ↓ 错季：仓储与运输成本更高。
        action = "store"
        # ↓ 英文标题。
        title_en = "Off-season: store or sell gradually"
        # ↓ 中文标题。
        title_zh = "错季：建议仓储或分批销售"
        # ↓ 英文说明。
        detail_en = (
            f"{product['name_en']} is outside its harvest window ({product['season_start']}-{product['season_end']} month). "
            f"Cold storage can carry the crop, but a forecast gain below 2% will not cover storage cost. "
            f"Shelf life is about {shelf} days."
        )
        # ↓ 中文说明。
        detail_zh = (
            f"{product['name_zh']} 当前不在采收季（{product['season_start']}-{product['season_end']} 月）。"
            f"冷藏可以延长销售期，但低于 2% 的预测涨幅无法覆盖仓储成本；保质期约 {shelf} 天。"
        )
    elif peak_gain >= 2.0 and days_to_peak <= shelf:
        # ↓ 等待有利可图且保质期允许。
        action = "wait"
        # ↓ 标题。
        title_en = f"Harvest in about {days_to_peak} day(s)"
        # ↓ 中文。
        title_zh = f"约 {days_to_peak} 天后采收更有利"
        # ↓ 说明。
        detail_en = (
            f"The forecast peaks at {best_price:.2f} {product['unit']} on {forecasts[best_index]['date']}, "
            f"about {peak_gain:.1f}% above today. Shelf life ({shelf} days) allows waiting."
        )
        # ↓ 中文。
        detail_zh = (
            f"预测在 {forecasts[best_index]['date']} 达到峰值 {best_price:.2f} {product['unit']}，"
            f"比现价高约 {peak_gain:.1f}%；保质期 {shelf} 天，允许等待到该时点。"
        )
    elif avg_gain <= -1.0 or peak_gain < 0.0:
        # ↓ 价格下行：尽快出售。
        action = "sell_now"
        # ↓ 标题。
        title_en = "Sell or harvest now"
        # ↓ 中文。
        title_zh = "建议立即采收/出售"
        # ↓ 说明。
        detail_en = (
            f"The next week averages {avg_gain:.1f}% versus today and no positive peak is expected. "
            f"Waiting is likely to lose money, especially with a {shelf}-day shelf life."
        )
        # ↓ 中文。
        detail_zh = (
            f"未来一周均价相对现价 {avg_gain:.1f}%，且未出现正峰值；继续等待大概率亏损，"
            f"尤其保质期只有 {shelf} 天时更应尽快出手。"
        )
    else:
        # ↓ 波动不大：继续观察。
        action = "monitor"
        # ↓ 标题。
        title_en = "Monitor: no strong signal"
        # ↓ 中文。
        title_zh = "继续观察：信号不强"
        # ↓ 说明。
        detail_en = (
            f"The expected move is only {avg_gain:.1f}% over the next week, below the storage break-even. "
            f"Re-check in a few days or after new weather data arrives."
        )
        # ↓ 中文。
        detail_zh = (
            f"未来一周预期变动仅 {avg_gain:.1f}%，低于仓储盈亏平衡点；"
            f"建议几天后再看，或等新的气象数据更新后重新预测。"
        )
    # ↓ 返回结构化建议。
    return {
        "action": action,
        "title_en": title_en,
        "title_zh": title_zh,
        "detail_en": detail_en,
        "detail_zh": detail_zh,
        "confidence": confidence,
        "in_season": bool(in_season),
        "best_date": forecasts[best_index]["date"],
        "best_price": round(best_price, 2),
        "days_to_peak": days_to_peak,
        "peak_gain_pct": round(float(peak_gain), 2),
        "avg_gain_pct": round(float(avg_gain), 2),
        "shelf_life_days": shelf,
        "band_ratio": round(float(band_ratio), 4),
        "as_of": last_date.isoformat(),
    }


def _build_forecast(product: dict, points: list[dict], horizon: int, history_days: int) -> dict:
    """核心预测流程：加载/在线训练模型 → 递归预测 → 组装区间、指标与建议。"""
    # ↓ 日期序列。
    dates = [agri.parse_date(p["date"]) for p in points]
    # ↓ 价格序列。
    prices = np.asarray([float(p["price"]) for p in points], dtype=np.float64)
    # ↓ 气象数组。
    weather = {
        "temperature": np.asarray([float(p.get("temperature") or 18.0) for p in points], dtype=np.float64),
        "rainfall": np.asarray([float(p.get("rainfall") or 0.0) for p in points], dtype=np.float64),
        "sunlight": np.asarray([float(p.get("sunlight") or 5.0) for p in points], dtype=np.float64),
    }
    # ↓ 训练元数据。
    trained = _trained_product(product["code"])
    # ↓ 是否使用在线拟合（导入产品）。
    in_sample = trained is None
    # ↓ 模型来源。
    source = "online" if in_sample else "trained"
    # ↓ 融合权重默认全部信任岭回归。
    blend_weight = 1.0
    # ↓ 区间默认值。
    interval = {"q05": 0.0, "q50": 0.0, "q95": 0.0, "sigma": 0.0}
    # ↓ 指标默认值。
    metrics: dict = {}
    # ↓ 季节曲线默认值。
    seasonal = agri.decompose(prices, dates)
    # ↓ alpha 默认值。
    alpha = 1.0
    # ↓ 样本数。
    samples = 0
    # ↓ 神经网络实例。
    mlp_model: agri.MLPRegressor | None = None
    # ↓ 若存在训练模型，使用保存的标准化参数与权重。
    if trained:
        # ↓ 标准化均值。
        mean = np.asarray(trained["ridge"]["mean"], dtype=np.float64)
        # ↓ 标准化标准差。
        std = np.asarray(trained["ridge"]["std"], dtype=np.float64)
        # ↓ 岭回归系数。
        coef = np.asarray(trained["ridge"]["coef"], dtype=np.float64)
        # ↓ 截距。
        intercept = float(trained["ridge"]["intercept"])

        def predict_ridge(row):
            """用保存的岭回归参数预测单个特征行。"""
            # ↓ 先标准化，再做点积。
            return float(agri.apply_standardizer(np.asarray(row, dtype=np.float64), mean, std) @ coef + intercept)

        # ↓ 尝试加载神经网络。
        mlp_model = _mlp_for(product["code"])

        def predict_mlp(row):
            """用加载的神经网络预测单个特征行。"""
            # ↓ reshape 成 (1, n_features)。
            return float(mlp_model.predict(np.asarray(row, dtype=np.float64).reshape(1, -1))[0])

        # ↓ 融合权重来自训练阶段的验证集选择。
        blend_weight = float(trained.get("blend_weight", 0.5))
        # ↓ 残差区间。
        interval = trained.get("interval") or interval
        # ↓ 测试集指标。
        metrics = trained.get("metrics") or {}
        # ↓ 季节曲线。
        seasonal = trained.get("seasonal") or seasonal
        # ↓ 选中的 alpha。
        alpha = float(trained.get("alpha", 1.0))
        # ↓ 训练样本数。
        samples = int(trained.get("samples", 0))
    else:
        # ↓ 导入产品：用当前序列在线拟合岭回归，保证预测仍然真实。
        X, y, _ = agri.build_dataset(prices, weather, dates)
        # ↓ 标准化。
        mean, std = agri.fit_standardizer(X)
        # ↓ 标准化矩阵。
        Xs = agri.apply_standardizer(X, mean, std)
        # ↓ 拟合岭回归。
        ridge = agri.Ridge(alpha=1.0).fit(Xs, y)
        # ↓ 保存系数。
        coef = np.asarray(ridge.coef, dtype=np.float64)
        # ↓ 截距。
        intercept = float(ridge.intercept)

        def predict_ridge(row):
            """在线模型的岭回归预测。"""
            # ↓ 标准化后点积。
            return float(agri.apply_standardizer(np.asarray(row, dtype=np.float64), mean, std) @ coef + intercept)

        # ↓ 在线模型不训练神经网络，避免导入大文件时阻塞请求。
        mlp_model = None
        # ↓ 占位，后续按 None 处理。
        predict_mlp = None
        # ↓ 全部信任岭回归。
        blend_weight = 1.0
        # ↓ 样本内残差。
        residual = y - ridge.predict(Xs)
        # ↓ 分位数区间。
        interval = agri.residual_quantiles(residual)
        # ↓ 样本内指标（明确标注 in_sample）。
        ridge_metrics = agri.regression_metrics(y, ridge.predict(Xs))
        # ↓ 指标结构。
        metrics = {"ridge": ridge_metrics, "mlp": None, "ensemble": ridge_metrics, "baseline": None}
        # ↓ 样本数。
        samples = int(len(y))
        # ↓ alpha。
        alpha = 1.0
    # ↓ 递归多步预测。
    paths = agri.recursive_forecast(
        prices,
        weather,
        dates[-1],
        horizon,
        _climatology(),
        predict_ridge,
        predict_mlp if not in_sample and mlp_model is not None else None,
        blend_weight,
    )
    # ↓ 区间半宽的基础值：取 5%/95% 分位数的较大绝对值。
    base_half = max(abs(float(interval.get("q05", 0.0))), abs(float(interval.get("q95", 0.0))))
    # ↓ 预测列表。
    forecasts: list[dict] = []
    # ↓ 逐天组装。
    for i in range(horizon):
        # ↓ 融合预测。
        price = float(paths["ensemble"][i])
        # ↓ 岭回归路径。
        ridge_value = float(paths["ridge"][i])
        # ↓ 神经网络路径（没有时为 None）。
        mlp_value = float(paths["mlp"][i]) if mlp_model is not None and not in_sample else None
        # ↓ 模型分歧：分歧越大区间越宽。
        spread = abs(ridge_value - (mlp_value if mlp_value is not None else ridge_value))
        # ↓ 半宽：残差分位数、模型分歧、价格 0.6% 三者的最大值，再随步长增宽 12%。
        half = max(base_half, spread, price * 0.006) * (1.0 + 0.12 * i)
        # ↓ 价格下限 0.01，避免负区间。
        lower = max(0.01, price - half)
        # ↓ 上界。
        upper = price + half
        # ↓ 追加一条预测。
        forecasts.append({
            "date": paths["dates"][i],
            "price": round(price, 2),
            "ridge": round(ridge_value, 2),
            "mlp": round(mlp_value, 2) if mlp_value is not None else None,
            "lower": round(lower, 2),
            "upper": round(upper, 2),
            "half_width": round(half, 2),
            "weather": paths["weather"][i],
        })
    # ↓ 历史窗口：表格与图表只返回最近 N 天，避免响应过大。
    tail = points[-max(10, min(history_days, 240)):]
    # ↓ 组装历史。
    history = {
        "dates": [p["date"] for p in tail],
        "prices": [round(float(p["price"]), 2) for p in tail],
        "weather": [
            {
                "date": p["date"],
                "temperature": round(float(p.get("temperature") or 0.0), 2),
                "rainfall": round(float(p.get("rainfall") or 0.0), 2),
                "sunlight": round(float(p.get("sunlight") or 0.0), 2),
            }
            for p in tail
        ],
    }
    # ↓ 模型对比列表：只包含可用的模型。
    comparison = []
    # ↓ 岭回归。
    if metrics.get("ridge"):
        # ↓ 追加。
        comparison.append({"key": "ridge", "label": {"en": "Ridge regression", "zh": "岭回归"}, "available": True,
                           **metrics["ridge"]})
    # ↓ 神经网络。
    if metrics.get("mlp"):
        # ↓ 追加。
        comparison.append(
            {"key": "mlp", "label": {"en": "Neural network (32,16)", "zh": "神经网络 (32,16)"}, "available": True,
             **metrics["mlp"]})
    else:
        # ↓ 不可用时仍展示一行，前端标注“在线导入序列不训练 MLP”。
        comparison.append(
            {"key": "mlp", "label": {"en": "Neural network (32,16)", "zh": "神经网络 (32,16)"}, "available": False,
             "mae": None, "rmse": None, "r2": None, "mape": None})
    # ↓ 融合模型。
    if metrics.get("ensemble"):
        # ↓ 追加。
        comparison.append({"key": "ensemble", "label": {"en": "Ensemble", "zh": "融合模型"}, "available": True,
                           **metrics["ensemble"]})
    # ↓ 季节朴素基线（仅展示，不参与预测）。
    if metrics.get("baseline"):
        # ↓ 追加。
        comparison.append(
            {"key": "baseline", "label": {"en": "Seasonal naive (t-7)", "zh": "季节朴素基线 (t-7)"}, "available": True,
             **metrics["baseline"]})
    # ↓ 未来气象汇总。
    future_weather = paths["weather"]
    # ↓ 平均气温。
    avg_temp = float(np.mean([w["temperature"] for w in future_weather])) if future_weather else 0.0
    # ↓ 累计降雨。
    total_rain = float(np.sum([w["rainfall"] for w in future_weather])) if future_weather else 0.0
    # ↓ 平均日照。
    avg_sun = float(np.mean([w["sunlight"] for w in future_weather])) if future_weather else 0.0
    # ↓ 历史气象（最近 14 天）。
    weather_history = history["weather"][-14:]
    # ↓ 采摘建议。
    advice = _harvest_advice(product, forecasts, float(prices[-1]), dates[-1])
    # ↓ 返回完整预测结构。
    return {
        "product": {
            "code": product["code"],
            "name_en": product["name_en"],
            "name_zh": product["name_zh"],
            "unit": product["unit"],
            "category": product["category"],
            "is_imported": bool(product["is_imported"]),
            "season_start": int(product["season_start"]),
            "season_end": int(product["season_end"]),
            "shelf_life_days": int(product.get("shelf_life_days") or 7),
        },
        "horizon": horizon,
        "last_date": dates[-1].isoformat(),
        "last_price": round(float(prices[-1]), 2),
        "history": history,
        "forecast": forecasts,
        "comparison": comparison,
        "metrics": metrics,
        "model": {
            "source": source,
            "in_sample": bool(in_sample),
            "alpha": round(float(alpha), 4),
            "blend_weight": round(float(blend_weight), 3),
            "features": len(agri.FEATURE_NAMES),
            "feature_names": agri.FEATURE_NAMES,
            "hidden": [32, 16],
            "samples": samples,
            "has_mlp": mlp_model is not None and not in_sample,
            "trained_through": (trained or {}).get("last_date"),
        },
        "interval": {
            "q05": float(interval.get("q05", 0.0)),
            "q95": float(interval.get("q95", 0.0)),
            "sigma": float(interval.get("sigma", 0.0)),
            "method": "residual_quantile",
        },
        "seasonal": seasonal,
        "harvest": advice,
        "weather_outlook": {
            "history": weather_history,
            "future": future_weather,
            "avg_temperature": round(avg_temp, 2),
            "total_rainfall": round(total_rain, 2),
            "avg_sunlight": round(avg_sun, 2),
        },
        "generated_at": db.now_iso(),
    }


def _to_float(text: str) -> float | None:
    """从单元格中提取数字（容忍货币符号、千分位与百分号）。"""
    # ↓ 空值。
    if text is None:
        # ↓ 无法解析。
        return None
    # ↓ 去掉空白与千分位。
    cleaned = str(text).strip().replace(",", "")
    # ↓ 只保留数字、负号与小数点。
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    # ↓ 空串无法转换。
    if cleaned in ("", "-", ".", "-."):
        # ↓ 返回 None。
        return None
    # ↓ 尝试转换。
    try:
        # ↓ 返回浮点。
        return float(cleaned)
    except ValueError:
        # ↓ 失败返回 None。
        return None


def _csv_parse(raw: str, climatology: dict) -> tuple[list[dict], list[str], list[str]]:
    """解析 CSV 文本，返回 (价格点列表, 错误列表, 警告列表)。

    支持的列名（大小写不敏感，中英文均可）：
    date/日期、price/价格、temperature/气温、rainfall/降雨、sunlight/日照。
    没有表头时按“日期, 价格[, 气温, 降雨, 日照]”的列顺序解析。
    缺失的气象列用对应日期的气候态填充，保证预测特征完整。
    """
    # ↓ 统一换行并去掉 BOM。
    text = (raw or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    # ↓ 去掉完全空白的行。
    lines = [line for line in text.split("\n") if line.strip()]
    # ↓ 少于两行无法构成数据。
    if len(lines) < 2:
        # ↓ 返回明确错误。
        return [], ["CSV needs a header and at least one data row."], []
    # ↓ 候选分隔符。
    candidates = [",", ";", "\t"]
    # ↓ 在第一行中选择出现次数最多的分隔符。
    delimiter = max(candidates, key=lambda ch: lines[0].count(ch))
    # ↓ 用 csv.reader 解析，正确处理引号。
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    # ↓ 读取所有行。
    rows = list(reader)
    # ↓ 空表。
    if not rows:
        # ↓ 返回错误。
        return [], ["CSV is empty."], []
    # ↓ 列名别名表。
    aliases = {
        "date": {"date", "day", "日期", "时间"},
        "price": {"price", "value", "价格", "单价", "均价"},
        "temperature": {"temperature", "temp", "气温", "温度"},
        "rainfall": {"rainfall", "rain", "precip", "降雨", "降水量", "降雨量"},
        "sunlight": {"sunlight", "sun", "sunshine", "日照", "日照时数"},
    }
    # ↓ 第一行规范化。
    first = [cell.strip().lower() for cell in rows[0]]
    # ↓ 判断是否存在表头：第一行出现任意已知列名即视为表头。
    has_header = any(any(name in aliases[key] for name in first) for key in aliases)
    # ↓ 列下标映射。
    columns = {"date": 0, "price": 1, "temperature": 2, "rainfall": 3, "sunlight": 4}
    # ↓ 有表头时按别名定位。
    if has_header:
        # ↓ 清空默认映射，未出现的列保持 None。
        columns = {"date": None, "price": None, "temperature": None, "rainfall": None, "sunlight": None}
        # ↓ 遍历第一行的每个单元格。
        for index, name in enumerate(first):
            # ↓ 与别名表匹配。
            for key, names in aliases.items():
                # ↓ 命中且该列尚未占用时记录。
                if name in names and columns[key] is None:
                    # ↓ 记录下标。
                    columns[key] = index
        # ↓ 日期与价格是必需列。
        if columns["date"] is None or columns["price"] is None:
            # ↓ 返回错误。
            return [], ["Header must contain a date column and a price column."], []
    # ↓ 数据起始行。
    start = 1 if has_header else 0
    # ↓ 解析结果：以日期为键去重，后出现的行覆盖先出现的行。
    parsed: dict[str, dict] = {}
    # ↓ 错误列表。
    errors: list[str] = []
    # ↓ 警告列表。
    warnings: list[str] = []
    # ↓ 跳过计数。
    skipped = 0
    # ↓ 必需列的最大下标：日期与价格；气象列是可选的，不能用来要求列数。
    required_max = max(int(columns["date"] or 0), int(columns["price"] or 0))
    # ↓ 逐行解析。
    for offset, row in enumerate(rows[start:], start=start + 1):
        # ↓ 行太短，连日期与价格都不全。
        if len(row) <= required_max:
            # ↓ 记录错误。
            skipped += 1
            # ↓ 最多保留 20 条错误，避免响应过大。
            if len(errors) < 20:
                # ↓ 行号从 1 开始。
                errors.append(f"Line {offset}: not enough columns.")
            # ↓ 继续下一行。
            continue
        # ↓ 日期单元格。
        date_text = row[columns["date"]] if columns["date"] is not None and columns["date"] < len(row) else ""
        # ↓ 解析日期。
        day = agri.parse_date(date_text)
        # ↓ 价格单元格。
        price = _to_float(row[columns["price"]] if columns["price"] is not None and columns["price"] < len(row) else "")
        # ↓ 日期或价格非法。
        if day is None or price is None or price <= 0:
            # ↓ 跳过计数。
            skipped += 1
            # ↓ 记录错误。
            if len(errors) < 20:
                # ↓ 描述具体原因。
                errors.append(
                    f"Line {offset}: invalid date or price ('{date_text}', '{row[columns['price']] if columns['price'] is not None and columns['price'] < len(row) else ''}').")
            # ↓ 继续。
            continue
        # ↓ 价格上限保护，防止明显异常值。
        if price > 1e7:
            # ↓ 跳过。
            skipped += 1
            # ↓ 记录。
            if len(errors) < 20:
                # ↓ 说明原因。
                errors.append(f"Line {offset}: price {price} is unreasonably large.")
            # ↓ 继续。
            continue
        # ↓ 日期序号。
        doy = agri.doy_of(day)
        # ↓ 气温：有值则用，否则用气候态。
        temperature = _to_float(row[columns["temperature"]]) if columns["temperature"] is not None and columns[
            "temperature"] < len(row) else None
        # ↓ 降雨。
        rainfall = _to_float(row[columns["rainfall"]]) if columns["rainfall"] is not None and columns["rainfall"] < len(
            row) else None
        # ↓ 日照。
        sunlight = _to_float(row[columns["sunlight"]]) if columns["sunlight"] is not None and columns["sunlight"] < len(
            row) else None
        # ↓ 缺失气象用气候态补齐。
        temperature = agri.clim_value(climatology, "temperature", doy) if temperature is None else temperature
        # ↓ 降雨补齐。
        rainfall = agri.clim_value(climatology, "rainfall", doy) if rainfall is None else max(0.0, rainfall)
        # ↓ 日照补齐。
        sunlight = agri.clim_value(climatology, "sunlight", doy) if sunlight is None else max(0.0, sunlight)
        # ↓ 写入字典，同一天后出现的行覆盖之前的行。
        parsed[day.isoformat()] = {
            "date": day.isoformat(),
            "price": round(float(price), 2),
            "temperature": round(float(temperature), 2),
            "rainfall": round(float(rainfall), 2),
            "sunlight": round(float(sunlight), 2),
        }
        # ↓ 超过最大行数时停止解析。
        if len(parsed) >= MAX_IMPORT_ROWS:
            # ↓ 添加警告。
            warnings.append(f"Only the first {MAX_IMPORT_ROWS} valid rows were kept.")
            # ↓ 退出循环。
            break
    # ↓ 按日期排序。
    points = [parsed[key] for key in sorted(parsed.keys())]
    # ↓ 跳过行数提示。
    if skipped:
        # ↓ 添加到警告。
        warnings.append(f"{skipped} row(s) were skipped.")
    # ↓ 返回。
    return points, errors, warnings


def _decode_bytes(payload: bytes) -> str:
    """把上传文件字节解码为文本：优先 UTF-8（含 BOM），失败后退回 GBK。"""
    # ↓ 先尝试 UTF-8。
    try:
        # ↓ utf-8-sig 会顺带去掉 BOM。
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        # ↓ 中文 Windows 常用 GBK。
        return payload.decode("gbk", errors="replace")


def _read_stored(stored_name: str) -> bytes:
    """读取已上传文件；拒绝路径穿越，防止读取任意文件。"""
    # ↓ 只允许纯文件名。
    name = os.path.basename(stored_name)
    # ↓ 名称不一致说明包含目录分隔符。
    if name != stored_name or name.startswith("."):
        # ↓ 抛出可捕获的异常，由接口转换为 400。
        raise ValueError("Invalid stored file name.")
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, name)
    # ↓ 文件必须存在。
    if not os.path.isfile(path):
        # ↓ 提示不存在。
        raise ValueError("Uploaded file not found.")
    # ↓ 读取字节。
    with open(path, "rb") as fh:
        # ↓ 返回内容。
        return fh.read()


def _record_import(user_id: int, username: str, code: str, product_name: str, filename: str, unit: str,
                   rows_count: int, skipped: int, status: str, message: str, detail: dict) -> int:
    """写入一条导入记录并返回主键，供成功与失败两条路径复用。"""
    # ↓ 参数化插入。
    return db.execute(
        "INSERT INTO agri_imports(user_id, username, code, product_name, filename, unit, rows_count, skipped, status, message, detail_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, username, code, product_name[:80], filename[:200], unit[:20], int(rows_count), int(skipped), status,
         message[:300], json.dumps(detail, ensure_ascii=False), db.now_iso()),
    )


# ------------------------------ 数据库结构 ------------------------------

SCHEMA = """
         -- ↓ 产品表：内置产品 owner=0，导入产品记录所有者。
         CREATE TABLE IF NOT EXISTS agri_products
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             code
             TEXT
             NOT
             NULL
             UNIQUE,        -- 稳定编码，作为价格点的外键
             name_en
             TEXT
             NOT
             NULL,          -- 英文名
             name_zh
             TEXT
             NOT
             NULL,          -- 中文名
             category
             TEXT
             NOT
             NULL
             DEFAULT
             'vegetable',   -- 类别：fruit/vegetable/tea/nut
             unit
             TEXT
             NOT
             NULL
             DEFAULT
             'CNY/kg',      -- 计价单位
             season_start
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 采收季开始月份
             season_end
             INTEGER
             NOT
             NULL
             DEFAULT
             12,            -- 采收季结束月份
             shelf_life_days
             INTEGER
             NOT
             NULL
             DEFAULT
             7,             -- 保质期（天）
             description_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文简介
             description_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文简介
             is_imported
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 1 表示用户导入
             owner_user_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 导入者 ID；内置产品为 0
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );

-- ↓ 价格点表：每个产品每天一行，气象与价格对齐。
         CREATE TABLE IF NOT EXISTS agri_points
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             code
             TEXT
             NOT
             NULL,          -- 产品编码
             date
             TEXT
             NOT
             NULL,          -- 日期 YYYY-MM-DD
             price
             REAL
             NOT
             NULL,          -- 价格
             temperature
             REAL
             NOT
             NULL
             DEFAULT
             18,            -- 气温
             rainfall
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 降雨
             sunlight
             REAL
             NOT
             NULL
             DEFAULT
             5,             -- 日照
             UNIQUE
         (
             code,
             date
         ) -- 同一产品同一天只保留一条
             );

-- ↓ 预测记录表：用于统计与管理端总览。
         CREATE TABLE IF NOT EXISTS agri_forecasts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 发起用户
             code
             TEXT
             NOT
             NULL,          -- 产品编码
             horizon
             INTEGER
             NOT
             NULL,          -- 预测天数
             summary_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 预测摘要（首日价格、建议等）
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );

-- ↓ 导入记录表：保存成功与被拒绝的导入，便于追溯。
         CREATE TABLE IF NOT EXISTS agri_imports
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 导入者
             username
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 冗余用户名
             code
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 生成的产品编码
             product_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 用户填写的产品名
             filename
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原始文件名或 paste
             unit
             TEXT
             NOT
             NULL
             DEFAULT
             'CNY/kg',      -- 单位
             rows_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 有效行数
             skipped
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 跳过行数
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'success',     -- success / rejected
             message
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 结果说明
             detail_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 错误、警告与预览
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );

-- ↓ 价格点按产品+日期查询的索引（历史与预测都依赖它）。
         CREATE INDEX IF NOT EXISTS idx_agri_points_code_date ON agri_points(code, date);
-- ↓ 导入记录按用户查询的索引。
         CREATE INDEX IF NOT EXISTS idx_agri_imports_user ON agri_imports(user_id, id DESC);
-- ↓ 预测记录按用户查询的索引。
         CREATE INDEX IF NOT EXISTS idx_agri_forecasts_user ON agri_forecasts(user_id, id DESC); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表（IF NOT EXISTS，可重复执行）。"""
    # ↓ executescript 支持一次执行多条语句。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建表并导入内置产品与历史数据；幂等，重复启动不会重复插入。"""
    # ↓ 先建表。
    _ensure_schema(conn)
    # ↓ 读取产品目录。
    products = (CATALOGUE or {}).get("products") or []
    # ↓ 读取价格数据。
    prices_file = _load_json(os.path.join(config.SEED_DIR, "prices.json"), {})
    # ↓ 读取气象数据。
    weather_file = _load_json(os.path.join(config.SEED_DIR, "weather.json"), {})
    # ↓ 建立日期到气象的映射，便于逐产品对齐。
    weather_map = {row["date"]: row for row in (weather_file.get("days") or [])}
    # ↓ 当前时间。
    created_at = db.now_iso()
    # ↓ 逐产品处理。
    for index, product in enumerate(products):
        # ↓ 先插入产品（若已存在则忽略）。
        conn.execute(
            "INSERT OR IGNORE INTO agri_products(code, name_en, name_zh, category, unit, season_start, season_end, shelf_life_days, description_en, description_zh, is_imported, owner_user_id, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,0,0,?)",
            (
                product["code"],
                product["name_en"],
                product["name_zh"],
                product.get("category", "vegetable"),
                product.get("unit", "CNY/kg"),
                int(product.get("season_start", 1)),
                int(product.get("season_end", 12)),
                int(product.get("shelf_life_days", 7)),
                product.get("description_en", ""),
                product.get("description_zh", ""),
                created_at,
            ),
        )
        # ↓ 检查该产品是否已有价格点。
        count_row = conn.execute("SELECT COUNT(*) FROM agri_points WHERE code = ?", (product["code"],)).fetchone()
        # ↓ 已有数据则跳过写入。
        if count_row and int(count_row[0]) > 0:
            # ↓ 继续下一个产品。
            continue
        # ↓ 取出该产品的价格序列。
        series = ((prices_file.get("products") or {}).get(product["code"]) or {}).get("prices") or []
        # ↓ 日期序列。
        dates = []
        # ↓ 价格文件没有逐产品日期时，用统一的 start_date + 下标生成。
        start_text = prices_file.get("start_date")
        # ↓ 解析起始日期。
        start_day = agri.parse_date(start_text) if start_text else None
        # ↓ 生成价格点。
        rows = []
        # ↓ 遍历价格。
        for i, price in enumerate(series):
            # ↓ 日期：优先使用气象文件第 i 天，保证价格与气象严格对齐。
            if i < len(weather_file.get("days") or []):
                # ↓ 取日期。
                day_text = weather_file["days"][i]["date"]
            elif start_day:
                # ↓ 退化：用起始日期加下标。
                day_text = (start_day + timedelta(days=i)).isoformat()
            else:
                # ↓ 没有日期信息则停止。
                break
            # ↓ 气象行。
            weather_row = weather_map.get(day_text, {})
            # ↓ 组装一行。
            rows.append((
                product["code"],
                day_text,
                float(price),
                float(weather_row.get("temperature", 18.0)),
                float(weather_row.get("rainfall", 0.0)),
                float(weather_row.get("sunlight", 5.0)),
            ))
        # ↓ 批量插入，减少事务开销。
        if rows:
            # ↓ executemany 比逐行 execute 快。
            conn.executemany(
                "INSERT OR IGNORE INTO agri_points(code, date, price, temperature, rainfall, sunlight) VALUES(?,?,?,?,?,?)",
                rows)
    # ↓ 提交由 main.py 负责，这里只需保证语句已执行。
    conn.commit()


# ------------------------------ 产品与历史 ------------------------------

@bp.get("/products")
@login_required
def products():
    """返回当前用户可见的产品目录，并附带最新价格与模型可用性。"""
    # ↓ 读取全部产品（数据量很小，Python 过滤比动态 SQL 更清晰）。
    rows = db.query("SELECT * FROM agri_products ORDER BY is_imported ASC, id ASC")
    # ↓ 过滤可见性。
    items = [row for row in rows if _accessible(row)]
    # ↓ 逐个补充最新价格。
    result = [_product_view(row, _latest_point(row["code"])) for row in items]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": result,
        "count": len(result),
        "trained_products": sum(1 for item in result if item["has_model"]),
        "model_available": bool(MODELS.get("products")),
    })


@bp.get("/history")
@login_required
def history():
    """返回指定产品的历史价格与气象序列。"""
    # ↓ 产品编码。
    code = str(request.args.get("code", "")).strip()
    # ↓ 天数，默认 120，夹在 [20, 420]。
    days = max(20, min(420, int(request.args.get("days", "120") or 120)))
    # ↓ 产品行。
    product = _get_product(code)
    # ↓ 权限校验。
    if not _accessible(product):
        # ↓ 返回 404，避免泄露产品是否存在。
        return _fail("Product not found or not accessible.", 404, "not_found")
    # ↓ 全部价格点。
    points = _points(code)
    # ↓ 没有数据。
    if not points:
        # ↓ 返回空序列，前端展示空状态。
        return jsonify(
            {"ok": True, "product": _product_view(product), "series": {"dates": [], "prices": [], "weather": []},
             "stats": _price_stats([])})
    # ↓ 截取最近 days 天。
    tail = points[-days:]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "product": _product_view(product, _latest_point(code)),
        "series": {
            "dates": [p["date"] for p in tail],
            "prices": [round(float(p["price"]), 2) for p in tail],
            "weather": [
                {
                    "date": p["date"],
                    "temperature": round(float(p.get("temperature") or 0.0), 2),
                    "rainfall": round(float(p.get("rainfall") or 0.0), 2),
                    "sunlight": round(float(p.get("sunlight") or 0.0), 2),
                }
                for p in tail
            ],
        },
        "stats": _price_stats(points),
        "total_points": len(points),
    })


# ------------------------------ 预测 ------------------------------

@bp.post("/forecast")
@login_required
def forecast():
    """未来 N 天预测：点预测、区间、模型对比、采摘建议与气象上下文。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 产品编码。
    code = str(data.get("code", "")).strip()
    # ↓ 预测天数：默认 7，夹在 [3, 14]。
    horizon = max(3, min(14, int(data.get("horizon", 7) or 7)))
    # ↓ 历史展示天数。
    history_days = max(20, min(240, int(data.get("history_days", 90) or 90)))
    # ↓ 产品行。
    product = _get_product(code)
    # ↓ 权限。
    if not _accessible(product):
        # ↓ 返回 404。
        return _fail("Product not found or not accessible.", 404, "not_found")
    # ↓ 读取全部价格点。
    points = _points(code)
    # ↓ 数据不足时给出可操作的提示。
    if len(points) < MIN_SERIES_POINTS:
        # ↓ 返回 400。
        return _fail(
            f"Not enough history: {len(points)} points, at least {MIN_SERIES_POINTS} are required. Import a longer CSV.",
            400,
            "not_enough_data",
        )
    # ↓ 调用核心预测流程。
    payload = _build_forecast(product, points, horizon, history_days)
    # ↓ 写入预测记录，供统计。
    db.execute(
        "INSERT INTO agri_forecasts(user_id, code, horizon, summary_json, created_at) VALUES(?,?,?,?,?)",
        (
            g.user["id"],
            code,
            horizon,
            json.dumps({
                "last_price": payload["last_price"],
                "first_forecast": payload["forecast"][0]["price"] if payload["forecast"] else None,
                "action": payload["harvest"].get("action"),
                "source": payload["model"]["source"],
            }, ensure_ascii=False),
            db.now_iso(),
        ),
    )
    # ↓ 审计。
    db.write_audit("agri.forecast", f"code={code} horizon={horizon} source={payload['model']['source']}")
    # ↓ 补充 ok 字段并返回。
    return jsonify({"ok": True, **payload})


# ------------------------------ CSV 导入 ------------------------------

@bp.post("/import")
@login_required
def import_series():
    """导入一条新的价格序列（CSV 文件或粘贴文本），并立即用于预测。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 已上传文件名（前端先调用 /api/upload）。
    stored_name = str(data.get("stored_name", "")).strip()
    # ↓ 直接粘贴的文本。
    raw_text = data.get("text")
    # ↓ 产品名（必填）。
    name_zh = str(data.get("name_zh") or data.get("name") or "").strip()[:60]
    # ↓ 英文名，缺省与中文名一致。
    name_en = str(data.get("name_en") or name_zh).strip()[:60]
    # ↓ 单位。
    unit = str(data.get("unit", "CNY/kg")).strip()[:20] or "CNY/kg"
    # ↓ 类别。
    category = str(data.get("category", "vegetable")).strip().lower()
    # ↓ 类别白名单。
    if category not in ("fruit", "vegetable", "tea", "nut", "other"):
        # ↓ 非法值回退。
        category = "other"
    # ↓ 数据来源（文件名用于展示）。
    filename = "paste"
    # ↓ 读取文本。
    if stored_name:
        # ↓ 尝试读取上传文件。
        try:
            # ↓ 读取字节。
            payload = _read_stored(stored_name)
        except ValueError as exc:
            # ↓ 转换成 400。
            return _fail(str(exc), 400, "bad_file")
        # ↓ 体积限制。
        if len(payload) > MAX_IMPORT_BYTES:
            # ↓ 拒绝过大文件。
            return _fail("CSV file is larger than 2 MB.", 413, "too_large")
        # ↓ 解码。
        raw_text = _decode_bytes(payload)
        # ↓ 展示文件名。
        filename = stored_name
    # ↓ 没有文本内容。
    if not raw_text or not str(raw_text).strip():
        # ↓ 返回错误。
        return _fail("Provide a CSV file or paste CSV text.", 400, "empty")
    # ↓ 文本体积限制。
    if len(str(raw_text).encode("utf-8")) > MAX_IMPORT_BYTES:
        # ↓ 拒绝。
        return _fail("CSV text is larger than 2 MB.", 413, "too_large")
    # ↓ 产品名必填。
    if not name_zh:
        # ↓ 返回错误。
        return _fail("Product name is required.", 400, "missing_name")
    # ↓ 解析 CSV。
    points, errors, warnings = _csv_parse(str(raw_text), _climatology())
    # ↓ 有效行数不足：记录一条被拒绝的导入，方便用户回看错误。
    if len(points) < MIN_SERIES_POINTS:
        # ↓ 失败详情。
        detail = {"errors": errors, "warnings": warnings, "preview": points[:10],
                  "date_from": points[0]["date"] if points else "", "date_to": points[-1]["date"] if points else ""}
        # ↓ 写记录（被拒绝的导入也会保留，方便用户回看错误行）。
        record_id = _record_import(g.user["id"], g.user["username"], "", name_zh, filename, unit, len(points),
                                   len(errors), "rejected",
                                   f"Only {len(points)} valid rows; at least {MIN_SERIES_POINTS} required.", detail)
        # ↓ 审计。
        db.write_audit("agri.import_reject", f"name={name_zh} rows={len(points)} record={record_id}")
        # ↓ 返回 400，并把错误一起返回。
        return jsonify({
            "ok": False,
            "error": "not_enough_rows",
            "message": f"Only {len(points)} valid rows were found; at least {MIN_SERIES_POINTS} are required for a 7-day forecast.",
            "import_id": record_id,
            "errors": errors,
            "warnings": warnings,
            "rows": len(points),
        }), 400
    # ↓ 生成唯一产品编码：时间戳 + 随机十六进制，避免并发冲突。
    code = "imp_" + str(int(time.time())) + "_" + os.urandom(3).hex()
    # ↓ 极端情况下重复则重新生成（几乎不会发生）。
    while _get_product(code):
        # ↓ 重新生成。
        code = "imp_" + str(int(time.time())) + "_" + os.urandom(3).hex()
    # ↓ 插入产品。
    db.execute(
        "INSERT INTO agri_products(code, name_en, name_zh, category, unit, season_start, season_end, shelf_life_days, description_en, description_zh, is_imported, owner_user_id, created_at) VALUES(?,?,?,?,?,1,12,7,?,?,1,?,?)",
        (
            code,
            name_en,
            name_zh,
            category,
            unit,
            f"Imported series for {name_en}.",
            f"{name_zh} 的导入价格序列。",
            g.user["id"],
            db.now_iso(),
        ),
    )
    # ↓ 批量写入价格点。
    db.executemany(
        "INSERT OR REPLACE INTO agri_points(code, date, price, temperature, rainfall, sunlight) VALUES(?,?,?,?,?,?)",
        [(code, p["date"], p["price"], p["temperature"], p["rainfall"], p["sunlight"]) for p in points],
    )
    # ↓ 结果说明。
    message = f"Imported {len(points)} rows from {points[0]['date']} to {points[-1]['date']}."
    # ↓ 导出详情。
    detail = {
        "errors": errors,
        "warnings": warnings,
        "preview": points[:10],
        "date_from": points[0]["date"],
        "date_to": points[-1]["date"],
        "filled_weather": True,
    }
    # ↓ 写导入记录。
    record_id = _record_import(g.user["id"], g.user["username"], code, name_zh, filename, unit, len(points),
                               len(errors), "success", message, detail)
    # ↓ 审计。
    db.write_audit("agri.import", f"code={code} rows={len(points)} name={name_zh}")
    # ↓ 数据不足 30 天时提示预测稳定性。
    if len(points) < 30:
        # ↓ 追加警告。
        warnings.append("Fewer than 30 days of history: forecast bands may be wide.")
    # ↓ 返回导入结果。
    return jsonify({
        "ok": True,
        "import_id": record_id,
        "product": _product_view(_get_product(code), _latest_point(code)),
        "rows": len(points),
        "skipped": len(errors),
        "errors": errors,
        "warnings": warnings,
        "date_from": points[0]["date"],
        "date_to": points[-1]["date"],
        "message": message,
    })


@bp.get("/imports")
@login_required
def list_imports():
    """导入历史列表：普通用户只看自己的，管理员可用 all=1 查看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部记录。
        rows = db.query("SELECT * FROM agri_imports ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 仅本人。
        rows = db.query("SELECT * FROM agri_imports WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 轻量列表，不返回完整详情。
    items = [
        {
            "id": row["id"],
            "code": row["code"],
            "product_name": row["product_name"],
            "filename": row["filename"],
            "unit": row["unit"],
            "rows_count": row["rows_count"],
            "skipped": row["skipped"],
            "status": row["status"],
            "message": row["message"],
            "created_at": row["created_at"],
            "username": row["username"],
        }
        for row in rows
    ]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "count": len(items)})


@bp.get("/imports/<int:import_id>")
@login_required
def import_detail(import_id: int):
    """Import 详情：错误行、警告与数据预览。"""
    # ↓ 查询记录。
    row = db.query("SELECT * FROM agri_imports WHERE id = ?", (import_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return _fail("Import record not found.", 404, "not_found")
    # ↓ 权限：本人或管理员。
    if int(row["user_id"]) != int(g.user["id"]) and g.user["role"] != "admin":
        # ↓ 404 避免泄露。
        return _fail("Import record not found.", 404, "not_found")
    # ↓ 解析详情。
    try:
        # ↓ JSON 反序列化。
        detail = json.loads(row["detail_json"] or "{}")
    except Exception:
        # ↓ 损坏时返回空字典。
        detail = {}
    # ↓ 如果产品仍存在，附带价格预览。
    preview = detail.get("preview") or []
    # ↓ 查询真实价格点前 20 条（比保存的预览更可靠）。
    if row["code"]:
        # ↓ 读取前 20 条。
        preview = db.query("SELECT date, price FROM agri_points WHERE code = ? ORDER BY date ASC LIMIT 20",
                           (row["code"],))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "record": {k: row[k] for k in (
            "id", "code", "product_name", "filename", "unit", "rows_count", "skipped", "status", "message",
            "created_at",
            "username")},
        "detail": detail,
        "preview": preview,
    })


@bp.delete("/imports/<int:import_id>")
@login_required
def delete_import(import_id: int):
    """删除导入记录、产品与全部价格点。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM agri_imports WHERE id = ?", (import_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return _fail("Import record not found.", 404, "not_found")
    # ↓ 权限。
    if int(row["user_id"]) != int(g.user["id"]) and g.user["role"] != "admin":
        # ↓ 404。
        return _fail("Import record not found.", 404, "not_found")
    # ↓ 产品编码。
    code = row["code"]
    # ↓ 如果是导入产品，删除其价格点与产品行。
    if code:
        # ↓ 删除价格点。
        db.execute("DELETE FROM agri_points WHERE code = ?", (code,))
        # ↓ 只删除导入产品，内置产品不允许删除。
        db.execute("DELETE FROM agri_products WHERE code = ? AND is_imported = 1", (code,))
    # ↓ 删除记录。
    db.execute("DELETE FROM agri_imports WHERE id = ?", (import_id,))
    # ↓ 审计。
    db.write_audit("agri.import_delete", f"record={import_id} code={code}")
    # ↓ 返回。
    return jsonify({"ok": True, "deleted": import_id})


# ------------------------------ 统计与模型 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """个人统计：产品数、数据点、导入次数、预测次数与近期行情。"""
    # ↓ 可见产品。
    all_products = [row for row in db.query("SELECT * FROM agri_products ORDER BY is_imported ASC, id ASC") if
                    _accessible(row)]
    # ↓ 数据点总数（仅统计可见产品）。
    codes = [row["code"] for row in all_products]
    # ↓ 动态占位符。
    placeholders = ",".join("?" for _ in codes) or "''"
    # ↓ 数据点计数。
    points_total = db.query(f"SELECT COUNT(*) AS c FROM agri_points WHERE code IN ({placeholders})", codes, one=True)[
        "c"] if codes else 0
    # ↓ 导入记录数。
    imports_count = db.query("SELECT COUNT(*) AS c FROM agri_imports WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 预测次数。
    forecasts_count = db.query("SELECT COUNT(*) AS c FROM agri_forecasts WHERE user_id = ?", (g.user["id"],), one=True)[
        "c"]
    # ↓ 每个产品的近 30 天统计。
    per_product = []
    # ↓ 逐个产品计算。
    for row in all_products:
        # ↓ 价格点。
        points = _points(row["code"])
        # ↓ 统计。
        info = _price_stats(points)
        # ↓ 追加。
        per_product.append({
            "code": row["code"],
            "name_en": row["name_en"],
            "name_zh": row["name_zh"],
            "unit": row["unit"],
            "category": row["category"],
            "is_imported": bool(row["is_imported"]),
            **info,
        })
    # ↓ 最近导入。
    recent_imports = db.query(
        "SELECT id, product_name, status, rows_count, created_at FROM agri_imports WHERE user_id = ? ORDER BY id DESC LIMIT 5",
        (g.user["id"],))
    # ↓ 最近预测。
    recent_forecasts = db.query(
        "SELECT id, code, horizon, summary_json, created_at FROM agri_forecasts WHERE user_id = ? ORDER BY id DESC LIMIT 5",
        (g.user["id"],))
    # ↓ 解析预测摘要。
    for item in recent_forecasts:
        # ↓ 尝试解析。
        try:
            # ↓ JSON。
            item["summary"] = json.loads(item.pop("summary_json") or "{}")
        except Exception:
            # ↓ 失败置空。
            item["summary"] = {}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "products": len(all_products),
            "imported_products": sum(1 for row in all_products if int(row["is_imported"])),
            "points": int(points_total),
            "imports": int(imports_count),
            "forecasts": int(forecasts_count),
        },
        "per_product": per_product,
        "recent_imports": recent_imports,
        "recent_forecasts": recent_forecasts,
        "model": {
            "available": bool(MODELS.get("products")),
            "aggregate": MODELS.get("aggregate") or {},
            "products": len(MODELS.get("products") or {}),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：结构、指标、公式、特征与知识库，供 Method/About 页展示。"""
    # ↓ 产品指标列表。
    products = []
    # ↓ 遍历训练元数据。
    for code, item in (MODELS.get("products") or {}).items():
        # ↓ 只返回当前用户可见的产品（内置产品默认可见）。
        product_row = _get_product(code)
        # ↓ 无权则跳过。
        if not _accessible(product_row):
            # ↓ 继续。
            continue
        # ↓ 追加摘要。
        products.append({
            "code": code,
            "name_en": item.get("name_en"),
            "name_zh": item.get("name_zh"),
            "unit": item.get("unit"),
            "samples": item.get("samples"),
            "train_samples": item.get("train_samples"),
            "val_samples": item.get("val_samples"),
            "test_samples": item.get("test_samples"),
            "alpha": item.get("alpha"),
            "blend_weight": item.get("blend_weight"),
            "metrics": item.get("metrics"),
            "interval": item.get("interval"),
            "season_strength": (item.get("seasonal") or {}).get("season_strength"),
            "trained_through": item.get("last_date"),
        })
    # ↓ 公式说明（中英文），前端原样展示。
    formulas = [
        {
            "key": "season",
            "title_en": "Seasonal terms",
            "title_zh": "季节项",
            "formula": "sin(2π·d/365), cos(2π·d/365), sin(4π·d/365), cos(4π·d/365)",
            "note_en": "d is the day-of-year. The first harmonic captures the annual cycle, the second a weaker mid-year bump.",
            "note_zh": "d 为一年中的第几天。一阶谐波刻画年度周期，二阶谐波刻画年中较弱的次高峰。",
        },
        {
            "key": "ridge",
            "title_en": "Ridge regression",
            "title_zh": "岭回归",
            "formula": "β = (ZᵀZ + αI)⁻¹ Zᵀy,  ŷ = z·β + b",
            "note_en": "Z is the standardised design matrix. The L2 penalty α is chosen on a chronological validation window.",
            "note_zh": "Z 为标准化后的设计矩阵；L2 惩罚 α 在按时间切分的验证窗口上选择。",
        },
        {
            "key": "mlp",
            "title_en": "Regression MLP",
            "title_zh": "回归神经网络",
            "formula": "h₁ = ReLU(W₁z + b₁),  h₂ = ReLU(W₂h₁ + b₂),  ŷ = W₃h₂ + b₃",
            "note_en": "Hidden sizes are 32 and 16, trained with Adam on mean squared error after standardising the target.",
            "note_zh": "隐藏层维度 32 与 16，目标标准化后用 Adam 最小化均方误差训练。",
        },
        {
            "key": "decompose",
            "title_en": "Seasonal decomposition",
            "title_zh": "季节分解",
            "formula": "Tₜ = MA₇(y),  Sₘ = mean(y − T | month=m),  R = y − T − S",
            "note_en": "A centred 7-day moving average estimates the trend; monthly means of the detrended series form the seasonal index.",
            "note_zh": "7 天中心移动平均估计趋势；去趋势序列按月求均值得到季节指数，剩余部分为残差。",
        },
        {
            "key": "interval",
            "title_en": "Confidence band",
            "title_zh": "置信区间",
            "formula": "half(h) = max(|q₀.₀₅|, |q₀.₉₅|, |ridge − mlp|) × (1 + 0.12h)",
            "note_en": "q are validation residual quantiles. The band widens with the horizon and with model disagreement.",
            "note_zh": "q 为验证残差分位数；区间随预测步长与模型分歧增宽，并设价格 0.6% 的最小半宽。",
        },
        {
            "key": "ensemble",
            "title_en": "Ensemble",
            "title_zh": "融合",
            "formula": "ŷ = w·ŷ_ridge + (1 − w)·ŷ_mlp",
            "note_en": "The weight w is selected on the validation window to minimise MAE and is constrained to [0.5, 1]; Ridge at least half weight keeps extrapolation stable.",
            "note_zh": "权重 w 在验证窗口上以最小化 MAE 选择，并约束在 [0.5, 1]；岭回归至少占一半权重，以保证外推稳定。",
        },
    ]
    # ↓ 知识库文档（Method 页的“为什么这样做”）。
    knowledge = (CORPUS or {}).get("documents") or []
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "available": bool(MODELS.get("products")),
        "generated_at": MODELS.get("generated_at"),
        "features": agri.FEATURE_NAMES,
        "hidden": MODELS.get("hidden", [32, 16]),
        "warmup": MODELS.get("warmup", agri.WARMUP),
        "alpha_grid": MODELS.get("ridge_alpha_grid", []),
        "aggregate": MODELS.get("aggregate") or {},
        "products": products,
        "formulas": formulas,
        "knowledge": knowledge,
        "notes_en": MODELS.get("notes_en", ""),
        "notes_zh": MODELS.get("notes_zh", ""),
    })


@bp.get("/explorer")
@login_required
def explorer():
    """多产品对比：归一化走势 + 月度季节指数 + 概要统计。"""
    # ↓ 请求的产品编码（逗号分隔）。
    raw_codes = str(request.args.get("codes", "")).strip()
    # ↓ 天数。
    days = max(30, min(420, int(request.args.get("days", "180") or 180)))
    # ↓ 可见产品。
    visible = [row for row in db.query("SELECT * FROM agri_products ORDER BY is_imported ASC, id ASC") if
               _accessible(row)]
    # ↓ 编码集合。
    by_code = {row["code"]: row for row in visible}
    # ↓ 解析请求编码。
    codes = [part.strip() for part in raw_codes.split(",") if part.strip()]
    # ↓ 过滤无权编码。
    codes = [code for code in codes if code in by_code]
    # ↓ 没有指定时默认取前 3 个内置产品。
    if not codes:
        # ↓ 默认编码。
        codes = [row["code"] for row in visible if not int(row["is_imported"])][:3]
    # ↓ 限制数量。
    codes = codes[:MAX_COMPARE]
    # ↓ 结果。
    items = []
    # ↓ 逐产品组装。
    for code in codes:
        # ↓ 产品行。
        row = by_code[code]
        # ↓ 价格点。
        points = _points(code)
        # ↓ 空数据跳过。
        if not points:
            # ↓ 继续。
            continue
        # ↓ 截取窗口。
        tail = points[-days:]
        # ↓ 价格。
        prices = [float(p["price"]) for p in tail]
        # ↓ 归一化：首日 = 100，便于不同量级产品同图比较。
        base = prices[0] if abs(prices[0]) > 1e-9 else 1.0
        # ↓ 指数序列。
        normalized = [round(value / base * 100.0, 2) for value in prices]
        # ↓ 训练元数据中的季节曲线；导入产品则现场分解。
        trained = _trained_product(code)
        # ↓ 季节结构。
        seasonal = (trained or {}).get("seasonal") or agri.decompose(prices, [agri.parse_date(p["date"]) for p in tail])
        # ↓ 波动率：标准差 / 均值 × 100%。
        mean_price = float(np.mean(prices)) if prices else 0.0
        # ↓ 波动率。
        volatility = float(np.std(prices) / mean_price * 100.0) if mean_price > 1e-9 else 0.0
        # ↓ 近 30 天涨跌幅。
        stats30 = _price_stats(points, 30)
        # ↓ 追加结果。
        items.append({
            "code": code,
            "name_en": row["name_en"],
            "name_zh": row["name_zh"],
            "unit": row["unit"],
            "category": row["category"],
            "is_imported": bool(row["is_imported"]),
            "dates": [p["date"] for p in tail],
            "prices": [round(value, 2) for value in prices],
            "normalized": normalized,
            "monthly_index": (seasonal or {}).get("monthly_index") or [1.0] * 12,
            "season_strength": (seasonal or {}).get("season_strength", 0.0),
            "volatility_pct": round(volatility, 2),
            "avg_price": round(mean_price, 2),
            "change_30d_pct": stats30["change_pct"],
            "min": stats30["min"],
            "max": stats30["max"],
            "last": stats30["last"],
            "last_date": stats30["last_date"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "days": days, "available": [
        {"code": row["code"], "name_en": row["name_en"], "name_zh": row["name_zh"],
         "is_imported": bool(row["is_imported"])} for row in visible]})


# ------------------------------ 管理端 ------------------------------

@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全局使用情况、导入与预测活动、模型指标。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return _fail("Administrator role required.", 403, "forbidden")
    # ↓ 产品统计。
    products_total = db.query("SELECT COUNT(*) AS c FROM agri_products", one=True)["c"]
    # ↓ 导入产品数。
    imported_total = db.query("SELECT COUNT(*) AS c FROM agri_products WHERE is_imported = 1", one=True)["c"]
    # ↓ 价格点总数。
    points_total = db.query("SELECT COUNT(*) AS c FROM agri_points", one=True)["c"]
    # ↓ 导入记录数。
    imports_total = db.query("SELECT COUNT(*) AS c FROM agri_imports", one=True)["c"]
    # ↓ 预测次数。
    forecasts_total = db.query("SELECT COUNT(*) AS c FROM agri_forecasts", one=True)["c"]
    # ↓ 活跃用户数（有导入或预测行为）。
    active_users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM agri_forecasts", one=True)["c"]
    # ↓ 最近导入。
    recent_imports = db.query(
        "SELECT id, username, product_name, status, rows_count, created_at FROM agri_imports ORDER BY id DESC LIMIT 10")
    # ↓ 最近预测。
    recent_forecasts = db.query(
        "SELECT f.id, f.code, f.horizon, f.created_at, u.username FROM agri_forecasts f LEFT JOIN users u ON u.id = f.user_id ORDER BY f.id DESC LIMIT 10")
    # ↓ 每个产品的指标摘要。
    product_metrics = []
    # ↓ 遍历。
    for code, item in (MODELS.get("products") or {}).items():
        # ↓ 追加。
        product_metrics.append({
            "code": code,
            "name_en": item.get("name_en"),
            "name_zh": item.get("name_zh"),
            "mae": ((item.get("metrics") or {}).get("ensemble") or {}).get("mae"),
            "r2": ((item.get("metrics") or {}).get("ensemble") or {}).get("r2"),
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "products": products_total,
            "imported_products": imported_total,
            "points": points_total,
            "imports": imports_total,
            "forecasts": forecasts_total,
            "active_users": active_users,
        },
        "recent_imports": recent_imports,
        "recent_forecasts": recent_forecasts,
        "product_metrics": product_metrics,
        "aggregate": MODELS.get("aggregate") or {},
    })


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
