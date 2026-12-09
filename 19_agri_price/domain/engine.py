# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 19「农产品价格波动预测」的业务算法与 HTTP 路由。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 多元线性回归：用滞后价格（lag1/lag2/lag3）、移动平均（MA3/MA7）、天气（温度/降雨/湿度）
   与星期周期特征预测下一天价格；
2. 自回归递推：把预测值写回滞后窗口，逐日滚动预测未来 7 天（one-step → multi-step）；
3. 移动平均：用 MA3 / MA7 平滑价格，既作为特征，也用于趋势描述；
4. 区间估计：用训练残差标准差构造 95% 置信区间，并随预测步长略微放宽；
5. 回测：用前 50 天训练、后 10 天滚动预测，计算 R²、MAE、MAPE、RMSE，避免“只看拟合不看泛化”；
6. 波动率：日收益率标准差，年化 = 日波动 × √252，用于判断价格风险。

数据全部内置：5 种作物 × 3 个市场 × 60 天历史 + 天气，由固定随机种子生成，运行期不联网。
"""

# 标准库：math 用于开方与常数；random 用于可复现的数据生成；datetime 用于日期序列。
import math  # 数学函数
import random  # 固定种子随机数
from datetime import date, timedelta  # 日期运算
# Flask：蓝图与请求对象。
from flask import Blueprint, request, jsonify, current_app  # Flask 核心对象

# 复用公共算法库：线性回归、R²、均值、标准差。
from core.mini_ai import linear_regression_fit, linear_regression_predict, r2_score, mean, std  # 回归与统计

# 蓝图对象：注册到 /api 前缀下，真实路径为 /api/engine/...
bp = Blueprint("agri_price_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、作物与市场
# ---------------------------------------------------------------------------

# 5 种作物：基准价（元/公斤）、日波动、季节振幅、天气敏感度、趋势。
CROPS = [  # 作物列表
    {"id": "greens", "en": "Leafy greens", "zh": "青菜", "base": 4.2, "vol": 0.055, "season": 0.10, "rain": 0.08,
     "trend": 0.08, "perishable": True},  # 青菜
    {"id": "tomato", "en": "Tomato", "zh": "番茄", "base": 6.4, "vol": 0.048, "season": 0.12, "rain": 0.05,
     "trend": 0.05, "perishable": True},  # 番茄
    {"id": "hickory", "en": "Lin'an hickory", "zh": "临安山核桃", "base": 68.0, "vol": 0.025, "season": 0.07,
     "rain": 0.01, "trend": 0.10, "perishable": False},  # 山核桃
    {"id": "citrus", "en": "Citrus", "zh": "柑橘", "base": 5.2, "vol": 0.042, "season": 0.14, "rain": 0.03,
     "trend": 0.06, "perishable": True},  # 柑橘
    {"id": "tea", "en": "Tea leaves", "zh": "茶叶", "base": 118.0, "vol": 0.030, "season": 0.09, "rain": 0.02,
     "trend": 0.07, "perishable": False},  # 茶叶
]  # 作物列表结束

# 3 个市场：价格系数与描述。
MARKETS = [  # 市场列表
    {"id": "hz", "en": "Hangzhou wholesale", "zh": "杭州勾庄批发市场", "mult": 1.00},  # 杭州批发
    {"id": "yh", "en": "Yuhang farmers market", "zh": "余杭农贸市场", "mult": 0.96},  # 余杭零售
    {"id": "la", "en": "Lin'an origin market", "zh": "临安产地市场", "mult": 1.04},  # 临安产地
]  # 市场列表结束

# id -> 字典，便于查询。
CROP_MAP = {c["id"]: c for c in CROPS}  # 作物索引
MARKET_MAP = {m["id"]: m for m in MARKETS}  # 市场索引

# 历史数据截止日期（固定，保证离线可复现）。
END_DATE = date(2026, 12, 7)  # 60 天历史最后一天
HISTORY_DAYS = 60  # 历史天数
FORECAST_DAYS = 7  # 预测天数


# ---------------------------------------------------------------------------
# 二、确定性数据生成：天气 + 价格
# ---------------------------------------------------------------------------


def _seed(crop_index, market_index):  # 生成固定种子
    """每个作物 × 市场组合都有独立但固定的随机种子。"""
    return 1900 + crop_index * 17 + market_index * 7  # 简单线性组合


def _weather_series(seed, total_days):  # 生成天气序列
    """返回 total_days 天的温度、降雨、湿度列表（最后 7 天作为天气预报）。"""
    rnd = random.Random(seed)  # 固定随机
    rows = []  # 结果
    for i in range(total_days):  # 逐日生成
        temp = 9.0 + 3.5 * math.sin(i / 9.0) + rnd.gauss(0.0, 0.8)  # 冬季温度 5~13℃
        rain = max(0.0, 1.6 * math.sin(i / 5.0) + rnd.gauss(0.4, 1.1))  # 降雨 0~4mm
        humidity = max(35.0, min(98.0, 62.0 + 1.8 * rain + rnd.gauss(0.0, 3.0)))  # 湿度 35~98%
        rows.append({"temp": round(temp, 1), "rain": round(rain, 1), "humidity": round(humidity, 1)})  # 记录
    return rows  # 返回


def _price_series(crop, market, weather):  # 生成价格序列
    """按“季节 × 趋势 × 天气 × 平滑 + 噪声”生成 67 天价格。"""
    rnd = random.Random(_seed(CROPS.index(crop), MARKETS.index(market)) + 31)  # 固定随机
    base = crop["base"] * market["mult"]  # 基准价
    prices = []  # 价格列表
    prev = base  # 上一日价格
    for i, w in enumerate(weather):  # 逐日生成
        seasonal = 1.0 + crop["season"] * math.sin((i + 6) * 2 * math.pi / 30.0)  # 30 天季节周期
        trend = 1.0 + crop["trend"] * (i / float(len(weather)))  # 缓慢趋势
        weather_effect = 1.0 + crop["rain"] * (w["rain"] / 4.0) + 0.004 * (w["temp"] - 12.0)  # 天气影响
        target = base * seasonal * trend * weather_effect  # 当日目标价
        price = 0.65 * prev + 0.35 * target + rnd.gauss(0.0, base * 0.012)  # 平滑 + 噪声
        price = max(base * 0.45, price)  # 防止价格过低
        prices.append(round(price, 2))  # 记录
        prev = price  # 更新
    return prices  # 返回


def _date_text(offset):  # 日期文本
    """返回相对 END_DATE 偏移 offset 天的 ISO 日期。"""
    return (END_DATE + timedelta(days=offset)).isoformat()  # 转字符串


def build_dataset(crop, market):  # 组装一个数据集
    """返回历史 60 天 + 未来 7 天的价格与天气（全部确定性）。"""
    weather = _weather_series(_seed(CROPS.index(crop), MARKETS.index(market)), HISTORY_DAYS + FORECAST_DAYS)  # 67 天天气
    prices = _price_series(crop, market, weather)  # 67 天价格
    history = []  # 历史记录
    for i in range(HISTORY_DAYS):  # 前 60 天
        offset = i - (HISTORY_DAYS - 1)  # 相对最后一天
        history.append({  # 组装
            "date": _date_text(offset),  # 日期
            "price": prices[i],  # 价格
            "temp": weather[i]["temp"],  # 温度
            "rain": weather[i]["rain"],  # 降雨
            "humidity": weather[i]["humidity"],  # 湿度
        })  # 结束
    future_weather = []  # 未来天气
    for i in range(HISTORY_DAYS, HISTORY_DAYS + FORECAST_DAYS):  # 后 7 天
        future_weather.append({  # 组装
            "date": _date_text(i - (HISTORY_DAYS - 1)),  # 日期
            "temp": weather[i]["temp"],  # 温度
            "rain": weather[i]["rain"],  # 降雨
            "humidity": weather[i]["humidity"],  # 湿度
        })  # 结束
    return {"history": history, "future_weather": future_weather, "prices": prices, "weather": weather}  # 返回


# ---------------------------------------------------------------------------
# 三、特征工程与预测模型
# ---------------------------------------------------------------------------


def _dow_features(date_text):  # 星期周期特征
    """把星期几编码成 sin / cos 两个连续特征（避免 0/6 的跳变）。"""
    d = date.fromisoformat(date_text)  # 解析日期
    angle = 2.0 * math.pi * d.weekday() / 7.0  # 角度
    return [math.sin(angle), math.cos(angle)]  # 两个特征


def build_features(prices, weather, index):  # 构造第 index 天的特征
    """特征 = [lag1, lag2, lag3, MA3, MA7, 温度, 降雨, 湿度, dow_sin, dow_cos]。"""
    lag1 = prices[index - 1]  # 昨日价格
    lag2 = prices[index - 2]  # 前日价格
    lag3 = prices[index - 3]  # 三日前价格
    ma3 = mean(prices[index - 3:index])  # 三日移动平均
    ma7 = mean(prices[index - 7:index])  # 七日移动平均
    w = weather[index]  # 当日天气
    dow = _dow_features(weather[index]["date"])  # 星期编码
    return [lag1, lag2, lag3, ma3, ma7, w["temp"], w["rain"], w["humidity"], dow[0], dow[1]]  # 返回 10 维


def _weather_rows(weather):  # 给天气补上日期
    """历史与未来天气都需要 date 字段，便于星期编码。"""
    return weather  # 已经是带日期的字典列表


def train_model(prices, weather, train_days):  # 训练线性回归模型
    """用前 train_days 天训练；返回模型、训练残差与拟合指标。"""
    x_rows, y = [], []  # 训练集
    for i in range(7, train_days):  # 从第 8 天开始（需要 MA7）
        x_rows.append(build_features(prices, weather, i))  # 特征
        y.append(prices[i])  # 目标
    model = linear_regression_fit(x_rows, y, ridge=0.5)  # 岭回归，抑制共线
    fitted = [linear_regression_predict(model, row) for row in x_rows]  # 拟合值
    residuals = [a - b for a, b in zip(y, fitted)]  # 残差
    res_std = math.sqrt(sum(r * r for r in residuals) / max(1, len(residuals)))  # 残差标准差
    return {  # 返回
        "model": model,  # 模型
        "residual_std": res_std,  # 残差标准差
        "r2": r2_score(y, fitted),  # 训练 R²
        "mae": mean([abs(r) for r in residuals]) if residuals else 0.0,  # 训练 MAE
        "rows": len(x_rows),  # 样本数
    }  # 结束


def forecast_next(prices, weather, model, start_day, steps):  # 递推预测
    """把预测值写回价格序列，逐日滚动预测 steps 天。"""
    work = list(prices)  # 复制价格序列
    out = []  # 结果
    for step in range(steps):  # 逐日
        index = start_day + step  # 当前下标
        features = build_features(work, weather, index)  # 构造特征（包含刚预测的值）
        value = linear_regression_predict(model, features)  # 预测
        value = max(0.3 * prices[0], value)  # 价格下限，防止模型发散
        work.append(value)  # 写回序列
        out.append(round(value, 2))  # 记录
    return out  # 返回 7 个预测值


def backtest(prices, weather, train_days=50, test_days=10):  # 滚动回测
    """用前 train_days 天训练、后 test_days 天做一步预测，返回指标与对比序列。"""
    trained = train_model(prices, weather, train_days)  # 训练
    model = trained["model"]  # 模型
    actual, predicted = [], []  # 真值与预测
    for i in range(train_days, min(train_days + test_days, len(prices))):  # 测试区间
        features = build_features(prices, weather, i)  # 用真实历史构造特征
        predicted.append(round(linear_regression_predict(model, features), 2))  # 预测
        actual.append(prices[i])  # 真值
    abs_err = [abs(a - b) for a, b in zip(actual, predicted)]  # 绝对误差
    pct_err = [abs(a - b) / a for a, b in zip(actual, predicted) if a > 0]  # 百分比误差
    rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(actual, predicted)) / max(1, len(actual)))  # RMSE
    return {  # 返回
        "r2": round(r2_score(actual, predicted), 4),  # 回测 R²
        "mae": round(mean(abs_err) if abs_err else 0.0, 3),  # 平均绝对误差
        "mape": round(mean(pct_err) * 100 if pct_err else 0.0, 2),  # 平均百分比误差
        "rmse": round(rmse, 3),  # 均方根误差
        "train_size": train_days,  # 训练天数
        "test_size": len(actual),  # 测试天数
        "actual": actual,  # 真值序列
        "predicted": predicted,  # 预测序列
    }  # 结束


# ---------------------------------------------------------------------------
# 四、波动率、置信区间与建议
# ---------------------------------------------------------------------------


def daily_volatility(prices):  # 日波动率
    """用日收益率的总体标准差衡量波动。"""
    returns = []  # 收益率
    for i in range(1, len(prices)):  # 从第二天开始
        if prices[i - 1] > 0:  # 防除零
            returns.append((prices[i] - prices[i - 1]) / prices[i - 1])  # 简单收益率
    return std(returns) if returns else 0.0  # 返回标准差


def interval(value, residual_std, step):  # 95% 区间
    """按残差标准差构造区间，并随预测步长 sqrt(1+h/7) 略微放宽。"""
    widen = math.sqrt(1.0 + step / 7.0)  # 步长放大因子
    half = 1.96 * residual_std * widen  # 半宽
    return round(max(0.0, value - half), 2), round(value + half, 2)  # 下界、上界


def build_recommendation(crop, market, history, forecast_rows, volume):  # 生成决策建议
    """根据预测价格、体积与作物是否易腐，给出最佳出售 / 采摘日与预期收入。"""
    today_price = history[-1]["price"]  # 今天价格
    best = max(forecast_rows, key=lambda r: r["price"])  # 预测最高价那天
    best_index = forecast_rows.index(best)  # 序号
    sell_date = best["date"]  # 最佳出售日
    if crop["perishable"]:  # 易腐作物需要提前采摘
        harvest_index = max(0, best_index - 1)  # 提前一天
        harvest_date = forecast_rows[harvest_index]["date"]  # 采摘日
        harvest_en = "Harvest on %s so the produce is fresh on the best selling day." % harvest_date  # 英文
        harvest_zh = "建议 %s 采摘，保证在最佳出售日仍然新鲜。" % harvest_date  # 中文
    else:  # 耐储存作物
        harvest_date = sell_date  # 当天采卖
        harvest_en = "This crop stores well; harvest and sell on %s." % sell_date  # 英文
        harvest_zh = "该作物耐储存，可在 %s 当天采卖。" % sell_date  # 中文
    gain_pct = (best["price"] - today_price) / today_price if today_price > 0 else 0.0  # 相对今天的涨幅
    revenue_best = round(best["price"] * volume, 2)  # 最佳日收入
    revenue_today = round(today_price * volume, 2)  # 今天出售收入
    advice_en = ("Sell on %s at about %.2f CNY/kg (95%% range %.2f–%.2f). That is %+.1f%% versus today. "
                 "For %.0f kg the expected revenue is %.0f CNY, about %.0f CNY more than selling today."
                 % (sell_date, best["price"], best["lower"], best["upper"], gain_pct * 100,
                    volume, revenue_best, revenue_best - revenue_today))  # 英文建议
    advice_zh = ("建议在 %s 出售，预测价约 %.2f 元/公斤（95%% 区间 %.2f–%.2f），相对今天 %+.1f%%。"
                 "按 %.0f 公斤计算，预期收入约 %.0f 元，比今天出售多约 %.0f 元。"
                 % (sell_date, best["price"], best["lower"], best["upper"], gain_pct * 100,
                    volume, revenue_best, revenue_best - revenue_today))  # 中文建议
    return {  # 返回
        "today_price": today_price,  # 今天价格
        "best_sell": {"date": sell_date, "price": best["price"], "lower": best["lower"], "upper": best["upper"],
                      "gain_pct": round(gain_pct, 4)},  # 最佳出售
        "best_harvest": {"date": harvest_date, "advice_en": harvest_en, "advice_zh": harvest_zh},  # 采摘建议
        "volume": volume,  # 数量
        "revenue_today": revenue_today,  # 今天收入
        "revenue_best": revenue_best,  # 最佳日收入
        "delta": round(revenue_best - revenue_today, 2),  # 增收
        "advice_en": advice_en,  # 英文建议
        "advice_zh": advice_zh,  # 中文建议
    }  # 结束


# ---------------------------------------------------------------------------
# 五、路由
# ---------------------------------------------------------------------------


def _store():  # 取共享数据仓库
    """从 Flask app 扩展中取出 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户（可为 None）
    """游客可以预测，但历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读取 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _pick(payload):  # 解析作物与市场
    """校验 crop / market，返回 (作物字典, 市场字典)；非法时回退第一项。"""
    crop = CROP_MAP.get((payload.get("crop") or "").strip(), CROPS[0])  # 作物
    market = MARKET_MAP.get((payload.get("market") or "").strip(), MARKETS[0])  # 市场
    return crop, market  # 返回


def _volume(payload):  # 解析数量
    """把 volume 夹取到 1~1,000,000 公斤。"""
    try:  # 容错
        value = float(payload.get("volume", 500))  # 默认 500 公斤
    except (TypeError, ValueError):  # 非数字
        value = 500.0  # 默认
    if not math.isfinite(value):  # NaN / inf
        value = 500.0  # 默认
    return max(1.0, min(1000000.0, value))  # 夹取


@bp.get("/engine/crops")  # 作物与市场列表
def crops():  # 视图函数
    """返回作物、市场与 15 个组合的最新价格 / 7 日涨跌 / 波动率。"""
    combos = []  # 组合行情
    for crop in CROPS:  # 遍历作物
        for market in MARKETS:  # 遍历市场
            data = build_dataset(crop, market)  # 生成数据
            prices = [row["price"] for row in data["history"]]  # 历史价格
            latest = prices[-1]  # 最新价
            week_ago = prices[-8] if len(prices) >= 8 else prices[0]  # 7 天前
            combos.append({  # 记录
                "crop": crop["id"],  # 作物
                "market": market["id"],  # 市场
                "latest": latest,  # 最新价
                "change_7d": round((latest - week_ago) / week_ago, 4) if week_ago else 0.0,  # 7 日涨跌
                "volatility": round(daily_volatility(prices), 4),  # 日波动率
            })  # 结束
    return jsonify({"ok": True, "data": {"crops": CROPS, "markets": MARKETS, "combos": combos,
                                         "history_days": HISTORY_DAYS, "forecast_days": FORECAST_DAYS}})  # 返回


@bp.post("/engine/forecast")  # 预测未来 7 天
def forecast():  # 视图函数
    """POST {crop, market, volume} -> 历史、预测、区间、建议、指标。"""
    payload = request.get_json(silent=True) or {}  # 解析请求体
    crop, market = _pick(payload)  # 作物与市场
    volume = _volume(payload)  # 数量
    data = build_dataset(crop, market)  # 生成数据
    history = data["history"]  # 历史
    prices = [row["price"] for row in history]  # 历史价格
    weather = _weather_rows(data["weather"])  # 天气（含未来 7 天）
    # 给天气补上日期：前 60 天用历史日期，后 7 天用未来日期。
    for i in range(HISTORY_DAYS):  # 历史天气
        weather[i]["date"] = history[i]["date"]  # 对齐日期
    for i in range(HISTORY_DAYS, HISTORY_DAYS + FORECAST_DAYS):  # 未来天气
        weather[i]["date"] = data["future_weather"][i - HISTORY_DAYS]["date"]  # 对齐日期
    trained = train_model(prices, weather, HISTORY_DAYS)  # 训练最终模型
    predicted = forecast_next(prices, weather, trained["model"], HISTORY_DAYS, FORECAST_DAYS)  # 递推预测
    forecast_rows = []  # 预测明细
    for step, value in enumerate(predicted):  # 组装每一天
        row = data["future_weather"][step]  # 对应天气
        lower, upper = interval(value, trained["residual_std"], step + 1)  # 95% 区间
        prev = prices[-1] if step == 0 else predicted[step - 1]  # 前一日价格
        forecast_rows.append({  # 记录
            "date": row["date"],  # 日期
            "day": step + 1,  # 第几天
            "price": round(value, 2),  # 预测价
            "lower": lower,  # 下界
            "upper": upper,  # 上界
            "temp": row["temp"],  # 温度
            "rain": row["rain"],  # 降雨
            "humidity": row["humidity"],  # 湿度
            "change_pct": round((value - prev) / prev, 4) if prev else 0.0,  # 日环比
        })  # 结束
    volatility = daily_volatility(prices)  # 日波动率
    back = backtest(prices, weather)  # 回测（用于展示泛化能力）
    recommendation = build_recommendation(crop, market, history, forecast_rows, volume)  # 建议
    r2_value = round(trained["r2"], 4)  # 训练 R²
    summary_en = ("%s at %s closed at %.2f CNY/kg. The model expects %.2f CNY/kg in 7 days "
                  "(95%% range %.2f–%.2f); annualised volatility is %.1f%%."
                  % (crop["en"], market["en"], prices[-1], forecast_rows[-1]["price"],
                     forecast_rows[-1]["lower"], forecast_rows[-1]["upper"], volatility * math.sqrt(252) * 100))  # 英文摘要
    summary_zh = ("%s在%s最新价为 %.2f 元/公斤。模型预计 7 天后为 %.2f 元/公斤"
                  "（95%% 区间 %.2f–%.2f），年化波动率约 %.1f%%。"
                  % (crop["zh"], market["zh"], prices[-1], forecast_rows[-1]["price"],
                     forecast_rows[-1]["lower"], forecast_rows[-1]["upper"], volatility * math.sqrt(252) * 100))  # 中文摘要
    result = {  # 组装完整结果
        "crop": crop,  # 作物
        "market": market,  # 市场
        "history": history,  # 历史 60 天
        "forecast": forecast_rows,  # 预测 7 天
        "metrics": {  # 指标
            "r2": r2_value,  # 训练 R²
            "mae": round(trained["mae"], 3),  # 训练 MAE
            "residual_std": round(trained["residual_std"], 3),  # 残差标准差
            "volatility_daily": round(volatility, 4),  # 日波动
            "volatility_annual": round(volatility * math.sqrt(252), 4),  # 年化波动
            "backtest": {"r2": back["r2"], "mae": back["mae"], "mape": back["mape"], "rmse": back["rmse"],
                         "train_size": back["train_size"], "test_size": back["test_size"]},  # 回测摘要
            "coef": [round(w, 4) for w in trained["model"]["w"]],  # 回归系数
            "intercept": round(trained["model"]["b"], 4),  # 截距
        },  # 指标结束
        "recommendation": recommendation,  # 建议
        "summary_en": summary_en,  # 英文摘要
        "summary_zh": summary_zh,  # 中文摘要
        "disclaimer_en": "Deterministic simulation for coursework only; not a trading or planting instruction.",  # 免责声明
        "disclaimer_zh": "仅用于课程演示的确定性模拟，不构成交易或种植决策依据。",  # 中文免责
    }  # 结果结束
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "agri_forecast", {  # 写记录
            "crop_id": crop["id"],  # 作物
            "crop_en": crop["en"],  # 英文名
            "crop_zh": crop["zh"],  # 中文名
            "market_id": market["id"],  # 市场
            "market_en": market["en"],  # 市场英文
            "market_zh": market["zh"],  # 市场中文
            "volume": volume,  # 数量
            "latest": prices[-1],  # 最新价
            "day7": forecast_rows[-1]["price"],  # 7 天后价格
            "best_date": recommendation["best_sell"]["date"],  # 最佳日
            "best_price": recommendation["best_sell"]["price"],  # 最佳价
            "summary_en": summary_en,  # 摘要
            "summary_zh": summary_zh,  # 中文摘要
            "r2": r2_value,  # R²
            "backtest_mae": back["mae"],  # 回测 MAE
        })  # 结束
        _store().log(user["username"], "agri_forecast",
                     {"crop": crop["id"], "market": market["id"], "r2": r2_value})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/backtest")  # 回测
def backtest_view():  # 视图函数
    """POST {crop, market} -> 前 50 天训练、后 10 天一步预测的指标与对比序列。"""
    payload = request.get_json(silent=True) or {}  # 解析
    crop, market = _pick(payload)  # 作物与市场
    data = build_dataset(crop, market)  # 数据
    history = data["history"]  # 历史
    prices = [row["price"] for row in history]  # 价格
    weather = _weather_rows(data["weather"])  # 天气
    for i in range(HISTORY_DAYS):  # 补日期
        weather[i]["date"] = history[i]["date"]  # 对齐
    back = backtest(prices, weather)  # 回测
    series = []  # 对比序列
    for i in range(len(back["actual"])):  # 组装
        series.append({  # 记录
            "date": history[back["train_size"] + i]["date"],  # 日期
            "actual": back["actual"][i],  # 真值
            "predicted": back["predicted"][i],  # 预测
        })  # 结束
    return jsonify({"ok": True, "data": {  # 返回
        "crop": crop, "market": market,  # 作物 / 市场
        "metrics": {"r2": back["r2"], "mae": back["mae"], "mape": back["mape"], "rmse": back["rmse"],
                    "train_size": back["train_size"], "test_size": back["test_size"]},  # 指标
        "series": series,  # 对比序列
        "note_en": "Train on days 1–50, then predict days 51–60 with the true lags (one-step-ahead).",  # 说明
        "note_zh": "前 50 天训练，再用真实滞后值对第 51–60 天做一步预测。",  # 中文说明
    }})  # 结束


@bp.get("/engine/history")  # 预测历史
def history():  # 视图函数
    """返回当前用户的预测记录；游客返回空列表。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="agri_forecast", limit=30)  # 查询
    items = []  # 结果
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 数据
        items.append({  # 组装
            "id": r["id"],  # 记录 id
            "created_at": r["created_at"],  # 时间
            "crop_id": payload.get("crop_id"),  # 作物
            "crop_en": payload.get("crop_en", ""),  # 英文名
            "crop_zh": payload.get("crop_zh", ""),  # 中文名
            "market_en": payload.get("market_en", ""),  # 市场英文
            "market_zh": payload.get("market_zh", ""),  # 市场中文
            "volume": payload.get("volume"),  # 数量
            "latest": payload.get("latest"),  # 最新价
            "day7": payload.get("day7"),  # 7 天后
            "best_date": payload.get("best_date"),  # 最佳日
            "best_price": payload.get("best_price"),  # 最佳价
            "summary_en": payload.get("summary_en", ""),  # 英文摘要
            "summary_zh": payload.get("summary_zh", ""),  # 中文摘要
            "r2": payload.get("r2"),  # R²
            "backtest_mae": payload.get("backtest_mae"),  # 回测 MAE
        })  # 结束
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
