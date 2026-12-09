# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码，保证中文注释与公式说明在 Windows 下不乱码。
"""
agri.py —— 农产品价格预测的共享算法核心（新增文件）。

为什么需要新增这个文件（按 AGENT_GUIDE 第 0 条要求在此声明）：
1. 平台自带的 app/core/ml.py 提供的是“分类版”MLP（softmax 输出），而本项目需要的是
   回归网络（线性输出 + 均方误差），直接复用会得到错误的语义；
2. 训练脚本 ml/train_price.py 与运行时 app/domain.py 必须使用“完全一致”的特征工程，
   否则训练/推理不一致（training-serving skew）会让预测失真；
3. 季节分解、气象气候态、递归多步预测、区间估计等时间序列工具平台没有提供。
因此把它们集中到本文件，训练与推理都从这里导入，保证一份实现、两处复用。

本文件不依赖 Flask，只依赖 NumPy 与平台已有的岭回归实现，便于单独测试。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

from datetime import date, timedelta  # ↑ 日期解析与“未来第 h 天”的推算。

import numpy as np  # ↑ 向量化数值计算，训练与推理都使用同一套数组运算。

from .ml import Ridge  # ↑ 复用平台已测试的岭回归闭式解，避免重复造轮子。

# ↓ 特征名列表：顺序必须与 feature_row() 的返回顺序完全一致，模型文件会保存它以便追溯。
FEATURE_NAMES = [
    "doy_sin",  # 一年周期正弦项：刻画平滑的季节波动。
    "doy_cos",  # 一年周期余弦项：与正弦项正交，共同确定季节相位。
    "semi_sin",  # 半年周期正弦项：捕捉年中第二次小高峰。
    "semi_cos",  # 半年周期余弦项：与 semi_sin 配对。
    "lag1",  # 昨日价格：日间惯性。
    "lag7",  # 7 天前价格：每周市场节律。
    "lag14",  # 14 天前价格：第二个周参照，判断趋势是否持续。
    "ma7",  # 最近 7 天均值：去噪后的短期水平。
    "ma14",  # 最近 14 天均值：中期水平。
    "momentum",  # 动量 = 昨日价 - 7 天前价：上涨/下跌速度。
    "weekly_ratio",  # 周偏离 = 昨日价 / 7 日均值 - 1：是否短期超涨超跌。
    "temperature",  # 当日气温（摄氏度）：影响生长速度与储运损耗。
    "rainfall",  # 当日降雨（毫米）：影响供给与采摘。
    "sunlight",  # 当日日照（小时）：影响品质与甜度。
    "rain3",  # 近 3 天累计降雨均值：土壤湿度与采摘受阻具有连续性。
]

# ↓ 预热长度：构造 lag14 至少需要 14 个历史点，因此从第 14 个下标开始才能生成样本。
WARMUP = 14

# ↓ 一年使用的天数：用 365.25 兼顾闰年，使相位在多年数据上不漂移。
YEAR_DAYS = 365.25


def parse_date(text: str) -> date | None:
    """解析 YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD 三种常见日期格式。

    为什么不用 date.fromisoformat 一把梭：用户导入 CSV 时经常用斜杠，
    这里做兼容并在失败时返回 None，由调用方决定“跳过该行”还是报错。
    """
    # ↓ 空值直接返回。
    if not text:
        # ↓ 无法解析。
        return None
    # ↓ 去掉两端空格并统一分隔符为短横线。
    cleaned = str(text).strip().replace("/", "-").replace(".", "-")
    # ↓ 尝试 ISO 解析；只取前 10 位，容忍“2026-12-07 08:00”这类带时间的写法。
    try:
        # ↓ 解析成功返回日期对象。
        return date.fromisoformat(cleaned[:10])
    except ValueError:
        # ↓ 解析失败返回 None，交给上层统计为“格式错误”。
        return None


def doy_of(day: date) -> int:
    """返回一年中的第几天（1-366），作为季节特征的自变量。"""
    # ↓ timetuple().tm_yday 是标准库最直接的实现。
    return int(day.timetuple().tm_yday)


def seasonal_terms(doy: int) -> list[float]:
    """把“一年中的第几天”映射为正余弦特征。

    知识点：傅里叶级数用正弦/余弦的线性组合逼近任意周期函数，
    这里取一阶（年周期）与二阶（半年周期）共 4 项，既表达光滑季节曲线，
    又避免自由度太高导致过拟合。
    """
    # ↓ 年周期角频率对应的弧度。
    annual = 2.0 * np.pi * doy / YEAR_DAYS
    # ↓ 半年周期是年周期的两倍频率。
    semi = 2.0 * annual
    # ↓ 返回 4 个特征，顺序与 FEATURE_NAMES 前四项一致。
    return [float(np.sin(annual)), float(np.cos(annual)), float(np.sin(semi)), float(np.cos(semi))]


def feature_row(prices, weather: dict, t: int, doy: int) -> np.ndarray:
    """构造“预测第 t 天价格”的特征向量。

    参数说明：
    - prices：价格序列，prices[t] 是待预测目标，特征只能使用 prices[t-1] 及更早（避免未来信息泄露）；
    - weather：包含 temperature / rainfall / sunlight 三个等长数组的字典；
    - t：目标日在该序列中的下标；
    - doy：目标日的年内序号，用于季节项。

    返回值顺序与 FEATURE_NAMES 完全一致，训练与推理共用本函数。
    """
    # ↓ 昨日价格：最直接的惯性特征。
    last1 = float(prices[t - 1])
    # ↓ 7 天前价格。
    last7 = float(prices[t - 7])
    # ↓ 14 天前价格。
    last14 = float(prices[t - 14])
    # ↓ 最近 7 天（不含目标日）均值。
    ma7 = float(np.mean(prices[t - 7:t]))
    # ↓ 最近 14 天（不含目标日）均值。
    ma14 = float(np.mean(prices[t - 14:t]))
    # ↓ 动量：正数表示最近一周在涨。
    momentum = last1 - last7
    # ↓ 周偏离：除以均值前做除零保护，避免价格为 0 时产生 inf。
    weekly_ratio = (last1 / ma7 - 1.0) if abs(ma7) > 1e-9 else 0.0
    # ↓ 近 3 天降雨均值：下标不能为负，所以用 max(0, t-2) 截断。
    rain3 = float(np.mean(weather["rainfall"][max(0, t - 2):t + 1]))
    # ↓ 当日气温。
    temperature = float(weather["temperature"][t])
    # ↓ 当日降雨。
    rainfall = float(weather["rainfall"][t])
    # ↓ 当日日照。
    sunlight = float(weather["sunlight"][t])
    # ↓ 组合为 float64 向量，供标准化与矩阵运算使用。
    return np.asarray(
        [
            *seasonal_terms(doy),  # 展开 4 个季节项。
            last1, last7, last14,  # 三个滞后价格。
            ma7, ma14,  # 两个移动平均。
            momentum, weekly_ratio,  # 动量与周偏离。
            temperature, rainfall, sunlight,  # 三个当日气象量。
            rain3,  # 近 3 天降雨均值。
        ],
        dtype=np.float64,
    )


def build_dataset(prices, weather: dict, dates) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """把一条价格序列转换为监督学习数据集 (X, y, used_index)。

    实现要点：从 WARMUP 开始逐日滑动，每天用“之前的全部历史”生成特征，
    标签是当天的真实价格。返回的 used_index 记录每个样本对应的原序列下标，
    训练脚本据此做“按时间切分”，绝不随机打乱。
    """
    # ↓ 统一转成 float64 数组。
    values = np.asarray(prices, dtype=np.float64)
    # ↓ 特征行收集。
    rows: list[np.ndarray] = []
    # ↓ 标签收集。
    targets: list[float] = []
    # ↓ 下标收集。
    indices: list[int] = []
    # ↓ 从预热长度开始逐日构造。
    for t in range(WARMUP, len(values)):
        # ↓ 目标日的年内序号。
        doy = doy_of(dates[t])
        # ↓ 生成特征行。
        rows.append(feature_row(values, weather, t, doy))
        # ↓ 记录真实价格作为标签。
        targets.append(float(values[t]))
        # ↓ 记录原下标。
        indices.append(t)
    # ↓ 没有任何样本时返回合法空结构，避免调用方处理 None。
    if not rows:
        # ↓ 空矩阵与空标签。
        return np.zeros((0, len(FEATURE_NAMES))), np.zeros(0), []
    # ↓ 堆叠成二维矩阵。
    return np.vstack(rows), np.asarray(targets, dtype=np.float64), indices


def fit_standardizer(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """计算按列均值与标准差（Z-Score 标准化的参数）。

    为什么必须保存：推理时新样本要用“训练集同样的均值/标准差”变换，
    否则特征尺度与训练时不一致，模型输出会严重偏移。
    """
    # ↓ 均值向量。
    mean = np.asarray(X, dtype=np.float64).mean(axis=0)
    # ↓ 标准差向量。
    std = np.asarray(X, dtype=np.float64).std(axis=0)
    # ↓ 常量列标准差为 0，替换为 1 防止除零。
    std = np.where(std < 1e-12, 1.0, std)
    # ↓ 返回两个参数。
    return mean, std


def apply_standardizer(X: np.ndarray, mean, std) -> np.ndarray:
    """用给定参数把特征标准化；支持单行向量与二维矩阵。"""
    # ↓ 转数组，保持调用方数据类型不变。
    arr = np.asarray(X, dtype=np.float64)
    # ↓ 广播减法与除法。
    return (arr - np.asarray(mean, dtype=np.float64)) / np.asarray(std, dtype=np.float64)


def regression_metrics(y_true, y_pred) -> dict:
    """计算回归评估指标：MAE、RMSE、R²、MAPE。

    公式：
    - MAE  = mean(|y - ŷ|)
    - RMSE = sqrt(mean((y - ŷ)²))
    - R²   = 1 - SS_res / SS_tot
    - MAPE = mean(|y - ŷ| / |y|) × 100%
    MAPE 在真实值接近 0 时会爆炸，因此分母加一个很小的下界。
    """
    # ↓ 真实值数组。
    truth = np.asarray(y_true, dtype=np.float64)
    # ↓ 预测值数组。
    pred = np.asarray(y_pred, dtype=np.float64)
    # ↓ 空输入返回 0，避免除零与 NaN 传播到前端。
    if len(truth) == 0:
        # ↓ 全部指标置零并标记样本数。
        return {"mae": 0.0, "rmse": 0.0, "r2": 0.0, "mape": 0.0, "samples": 0}
    # ↓ 残差 = 真实 - 预测。
    residual = truth - pred
    # ↓ 平均绝对误差。
    mae = float(np.mean(np.abs(residual)))
    # ↓ 均方根误差。
    rmse = float(np.sqrt(np.mean(residual ** 2)))
    # ↓ 残差平方和。
    ss_res = float(np.sum(residual ** 2))
    # ↓ 总平方和：以均值预测为基准。
    ss_tot = float(np.sum((truth - truth.mean()) ** 2))
    # ↓ R²，分母为 0 时退化为 0（常数序列无法被“解释”）。
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 0.0
    # ↓ 平均绝对百分比误差，分母加下界防止爆炸。
    mape = float(np.mean(np.abs(residual) / np.maximum(np.abs(truth), 1e-6)) * 100.0)
    # ↓ 所有数值四舍五入到 4 位，便于 JSON 阅读。
    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 4),
        "mape": round(mape, 4),
        "samples": int(len(truth)),
    }


def residual_quantiles(residual, quantiles=(0.05, 0.5, 0.95)) -> dict:
    """从残差样本中估计分位数，用于构造预测区间。

    为什么用分位数而不是正态假设：价格残差往往厚尾、偏态，
    经验分位数不依赖分布假设，更稳健。
    """
    # ↓ 转数组。
    arr = np.asarray(residual, dtype=np.float64)
    # ↓ 空残差返回全 0，调用方会用“价格的百分比”作为兜底带宽。
    if len(arr) == 0:
        # ↓ 默认结构。
        return {"q05": 0.0, "q50": 0.0, "q95": 0.0, "sigma": 0.0}
    # ↓ 逐分位数计算；np.quantile 使用线性插值。
    values = np.quantile(arr, quantiles)
    # ↓ 残差标准差，作为附加的波动度量。
    sigma = float(np.std(arr))
    # ↓ 返回字典。
    return {
        "q05": round(float(values[0]), 4),
        "q50": round(float(values[1]), 4),
        "q95": round(float(values[2]), 4),
        "sigma": round(sigma, 4),
    }


def choose_alpha(X_train, y_train, X_val, y_val, alphas=(0.1, 0.3, 1.0, 3.0, 10.0)) -> tuple[float, dict]:
    """在验证集上网格搜索岭回归的 L2 正则强度 alpha。

    为什么需要：alpha 太小会过拟合滞后价格之间的共线性，太大则欠拟合；
    用“验证集 MAE”选择比拍脑袋更客观。
    """
    # ↓ 记录最优 alpha 与对应的验证 MAE。
    best_alpha = float(alphas[0])
    # ↓ 初始最优误差设为正无穷。
    best_mae = float("inf")
    # ↓ 兼容只传一个 alpha 的情况：tuple 化。
    for alpha in tuple(alphas):
        # ↓ 训练一个岭回归。
        model = Ridge(alpha=float(alpha)).fit(X_train, y_train)
        # ↓ 在验证集上预测。
        pred = model.predict(X_val)
        # ↓ 计算 MAE。
        mae = float(np.mean(np.abs(np.asarray(y_val) - pred)))
        # ↓ 更优则更新。
        if mae < best_mae:
            # ↓ 记录误差。
            best_mae = mae
            # ↓ 记录 alpha。
            best_alpha = float(alpha)
    # ↓ 返回最优 alpha 与验证指标。
    return best_alpha, {"mae": round(best_mae, 4)}


class MLPRegressor:
    """小规模回归神经网络：两层 ReLU 隐藏层 + 线性输出，Adam 优化 MSE。

    网络结构（与题目要求一致）：输入 15 → 隐藏 32 → 隐藏 16 → 输出 1。
    - 隐藏层使用 ReLU，缓解梯度消失；
    - 输出层不加激活函数，因为价格是连续量；
    - 训练前对特征和目标都做标准化，推理时逆变换回价格单位；
    - 使用 Adam（一阶矩 + 二阶矩）比纯 SGD 更不依赖学习率。
    """

    def __init__(self, hidden=(32, 16), epochs: int = 600, lr: float = 0.01, l2: float = 1e-4, seed: int = 42,
                 batch_size: int = 32):
        # ↓ 隐藏层结构，默认 (32, 16)。
        self.hidden = tuple(int(h) for h in hidden)
        # ↓ 训练轮数。
        self.epochs = int(epochs)
        # ↓ 学习率。
        self.lr = float(lr)
        # ↓ L2 权重衰减系数。
        self.l2 = float(l2)
        # ↓ 随机种子：保证同一份数据训练结果可复现。
        self.seed = int(seed)
        # ↓ 批大小。
        self.batch_size = int(batch_size)
        # ↓ 权重矩阵列表，第 i 层形状 (in, out)。
        self.weights: list[np.ndarray] = []
        # ↓ 偏置向量列表。
        self.biases: list[np.ndarray] = []
        # ↓ 目标标准化均值，用于逆变换。
        self.y_mean = 0.0
        # ↓ 目标标准化标准差。
        self.y_std = 1.0
        # ↓ 每轮损失记录，便于分析是否收敛。
        self.loss_history: list[float] = []

    def _init_params(self, n_features: int, rng: np.random.Generator) -> None:
        """He 初始化：权重标准差 sqrt(2/fan_in)，适合 ReLU 网络。"""
        # ↓ 各层维度：输入 → 隐藏层… → 输出 1。
        dims = [n_features, *self.hidden, 1]
        # ↓ 清空旧参数。
        self.weights = []
        # ↓ 清空旧偏置。
        self.biases = []
        # ↓ 逐层构造。
        for i in range(len(dims) - 1):
            # ↓ 输入维度。
            fan_in = dims[i]
            # ↓ He 标准差。
            std = np.sqrt(2.0 / max(1, fan_in))
            # ↓ 权重矩阵。
            self.weights.append(rng.normal(0.0, std, size=(dims[i], dims[i + 1])))
            # ↓ 偏置初始化为 0。
            self.biases.append(np.zeros(dims[i + 1], dtype=np.float64))

    def _forward(self, X: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """前向传播：缓存每层激活与线性输出供反向传播使用。"""
        # ↓ 激活列表，第 0 项是输入。
        activations = [X]
        # ↓ 线性输出列表。
        zs: list[np.ndarray] = []
        # ↓ 当前层输入。
        h = X
        # ↓ 遍历所有隐藏层（最后一层单独处理）。
        for i in range(len(self.weights) - 1):
            # ↓ 线性变换。
            z = h @ self.weights[i] + self.biases[i]
            # ↓ 缓存线性输出。
            zs.append(z)
            # ↓ ReLU 激活。
            h = np.maximum(z, 0.0)
            # ↓ 缓存激活。
            activations.append(h)
        # ↓ 输出层线性变换，不做激活。
        z_out = h @ self.weights[-1] + self.biases[-1]
        # ↓ 缓存。
        zs.append(z_out)
        # ↓ 返回缓存。
        return activations, zs

    def fit(self, X, y) -> "MLPRegressor":
        """用 Adam 训练网络；输入 X 应已标准化，目标在内部标准化。"""
        # ↓ 特征矩阵。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 目标向量。
        y = np.asarray(y, dtype=np.float64)
        # ↓ 空数据直接返回，避免后续索引错误。
        if len(X) < 2:
            # ↓ 直接返回自身。
            return self
        # ↓ 目标均值。
        self.y_mean = float(y.mean())
        # ↓ 目标标准差，防止除零。
        self.y_std = float(y.std()) or 1.0
        # ↓ 标准化后的目标。
        y_scaled = (y - self.y_mean) / self.y_std
        # ↓ 随机数生成器。
        rng = np.random.default_rng(self.seed)
        # ↓ 参数初始化。
        self._init_params(X.shape[1], rng)
        # ↓ 一阶矩缓存（Adam 的 m）。
        mW = [np.zeros_like(w) for w in self.weights]
        # ↓ 二阶矩缓存（Adam 的 v）。
        vW = [np.zeros_like(w) for w in self.weights]
        # ↓ 偏置的一阶矩。
        mb = [np.zeros_like(b) for b in self.biases]
        # ↓ 偏置的二阶矩。
        vb = [np.zeros_like(b) for b in self.biases]
        # ↓ Adam 超参数：一阶矩衰减。
        beta1 = 0.9
        # ↓ 二阶矩衰减。
        beta2 = 0.999
        # ↓ 数值稳定项。
        eps = 1e-8
        # ↓ 全局步数，用于偏差修正。
        step = 0
        # ↓ 清空损失历史。
        self.loss_history = []
        # ↓ 逐轮训练。
        for _ in range(self.epochs):
            # ↓ 每轮打乱样本顺序，SGD 收敛更稳。
            order = rng.permutation(len(X))
            # ↓ 本轮累计损失。
            epoch_loss = 0.0
            # ↓ 小批量循环。
            for start in range(0, len(X), self.batch_size):
                # ↓ 当前批的索引。
                batch = order[start:start + self.batch_size]
                # ↓ 批输入。
                Xb = X[batch]
                # ↓ 批目标（已标准化），reshape 成列向量便于广播。
                yb = y_scaled[batch][:, None]
                # ↓ 前向传播。
                activations, zs = self._forward(Xb)
                # ↓ 预测值。
                pred = zs[-1]
                # ↓ 均方误差。
                loss = float(np.mean((pred - yb) ** 2))
                # ↓ 累计加权损失。
                epoch_loss += loss * len(batch)
                # ↓ 输出层误差：dL/dz = 2(pred - yb)/n。
                delta = 2.0 * (pred - yb) / len(batch)
                # ↓ 反向传播，从最后一层往前。
                for layer in range(len(self.weights) - 1, -1, -1):
                    # ↓ 该层输入激活。
                    a_prev = activations[layer]
                    # ↓ 权重梯度（加上 L2 衰减）。
                    grad_W = a_prev.T @ delta + self.l2 * self.weights[layer]
                    # ↓ 偏置梯度。
                    grad_b = delta.sum(axis=0)
                    # ↓ 非第一层需要把误差传给前一层。
                    if layer > 0:
                        # ↓ 对线性输出求导。
                        delta_prev = delta @ self.weights[layer].T
                        # ↓ ReLU 导数：线性输出大于 0 的位置梯度为 1。
                        delta_prev *= (zs[layer - 1] > 0)
                        # ↓ 更新误差。
                        delta = delta_prev
                    # ↓ 步数加一。
                    step += 1
                    # ↓ 更新权重的一阶矩。
                    mW[layer] = beta1 * mW[layer] + (1 - beta1) * grad_W
                    # ↓ 更新权重的二阶矩。
                    vW[layer] = beta2 * vW[layer] + (1 - beta2) * (grad_W ** 2)
                    # ↓ 偏差修正后更新权重。
                    self.weights[layer] -= self.lr * (mW[layer] / (1 - beta1 ** step)) / (
                            np.sqrt(vW[layer] / (1 - beta2 ** step)) + eps)
                    # ↓ 更新偏置的一阶矩。
                    mb[layer] = beta1 * mb[layer] + (1 - beta1) * grad_b
                    # ↓ 更新偏置的二阶矩。
                    vb[layer] = beta2 * vb[layer] + (1 - beta2) * (grad_b ** 2)
                    # ↓ 偏差修正后更新偏置。
                    self.biases[layer] -= self.lr * (mb[layer] / (1 - beta1 ** step)) / (
                            np.sqrt(vb[layer] / (1 - beta2 ** step)) + eps)
            # ↓ 记录本轮平均损失。
            self.loss_history.append(round(epoch_loss / len(X), 6))
        # ↓ 返回自身，支持链式调用。
        return self

    def predict(self, X) -> np.ndarray:
        """前向推理并逆标准化回价格单位。"""
        # ↓ 防御：未训练时报错，比返回随机值更容易发现问题。
        if not self.weights:
            # ↓ 抛出明确异常。
            raise RuntimeError("MLPRegressor has not been fitted.")
        # ↓ 转数组。
        arr = np.asarray(X, dtype=np.float64)
        # ↓ 前向传播。
        _, zs = self._forward(arr)
        # ↓ 逆标准化。
        return zs[-1].reshape(-1) * self.y_std + self.y_mean

    def to_dict(self) -> dict:
        """导出为纯 JSON 结构，便于保存到 models/price_mlp.json。"""
        # ↓ 逐层转列表。
        return {
            "hidden": list(self.hidden),
            "epochs": self.epochs,
            "lr": self.lr,
            "l2": self.l2,
            "seed": self.seed,
            "batch_size": self.batch_size,
            "weights": [w.tolist() for w in self.weights],
            "biases": [b.tolist() for b in self.biases],
            "y_mean": self.y_mean,
            "y_std": self.y_std,
            "loss_history": self.loss_history[-50:],  # 只保留最后 50 轮，控制文件体积。
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "MLPRegressor":
        """从 JSON 结构恢复网络，用于运行时加载。"""
        # ↓ 用保存的超参数构造实例。
        model = cls(
            hidden=payload.get("hidden", (32, 16)),
            epochs=int(payload.get("epochs", 600)),
            lr=float(payload.get("lr", 0.01)),
            l2=float(payload.get("l2", 1e-4)),
            seed=int(payload.get("seed", 42)),
            batch_size=int(payload.get("batch_size", 32)),
        )
        # ↓ 恢复权重矩阵。
        model.weights = [np.asarray(w, dtype=np.float64) for w in payload.get("weights", [])]
        # ↓ 恢复偏置。
        model.biases = [np.asarray(b, dtype=np.float64) for b in payload.get("biases", [])]
        # ↓ 恢复目标标准化参数。
        model.y_mean = float(payload.get("y_mean", 0.0))
        # ↓ 恢复标准差。
        model.y_std = float(payload.get("y_std", 1.0))
        # ↓ 恢复损失历史（可能为空，仅用于展示）。
        model.loss_history = list(payload.get("loss_history", []))
        # ↓ 返回实例。
        return model


def decompose(prices, dates) -> dict:
    """经典季节分解：中心移动平均求趋势 → 去趋势 → 按月求季节指数 → 残差。

    返回结构会直接保存到模型文件，供“探索”页面画季节曲线。
    """
    # ↓ 价格数组。
    values = np.asarray(prices, dtype=np.float64)
    # ↓ 样本太少时返回空结构，避免除零。
    if len(values) < 21:
        # ↓ 空结果。
        return {"monthly_index": [1.0] * 12, "weekly_index": [1.0] * 53, "trend_slope": 0.0, "trend_intercept": 0.0,
                "season_strength": 0.0, "residual_std": 0.0}
    # ↓ 趋势数组。
    trend = np.zeros_like(values)
    # ↓ 半年窗口半径。
    half = 3
    # ↓ 逐点计算 7 天中心移动平均。
    for i in range(len(values)):
        # ↓ 窗口边界。
        start = max(0, i - half)
        # ↓ 窗口右边界。
        end = min(len(values), i + half + 1)
        # ↓ 窗口均值作为趋势估计。
        trend[i] = float(values[start:end].mean())
    # ↓ 去趋势序列。
    detrended = values - trend
    # ↓ 12 个月的季节偏差累计。
    month_sums = np.zeros(12)
    # ↓ 每个月的样本数。
    month_counts = np.zeros(12)
    # ↓ 每周（按年内第几周分 53 桶）的季节偏差累计。
    week_sums = np.zeros(53)
    # ↓ 每周样本数。
    week_counts = np.zeros(53)
    # ↓ 遍历所有日期。
    for i, day in enumerate(dates):
        # ↓ 月份下标 0-11。
        month_index = day.month - 1
        # ↓ 累加去趋势值。
        month_sums[month_index] += detrended[i]
        # ↓ 计数。
        month_counts[month_index] += 1
        # ↓ 周桶：一年最多 53 个“七日桶”。
        week_index = min(52, (doy_of(day) - 1) // 7)
        # ↓ 累加。
        week_sums[week_index] += detrended[i]
        # ↓ 计数。
        week_counts[week_index] += 1
    # ↓ 总体均值，用作季节指数的分母基准。
    overall_mean = float(values.mean()) or 1.0
    # ↓ 月度季节指数：1 + 平均偏差 / 均值。
    monthly_index = []
    # ↓ 逐月计算。
    for m in range(12):
        # ↓ 无样本的月份用 1.0（无季节性），避免 NaN。
        deviation = (month_sums[m] / month_counts[m]) if month_counts[m] > 0 else 0.0
        # ↓ 转成相对指数。
        monthly_index.append(round(1.0 + float(deviation) / overall_mean, 4))
    # ↓ 周度季节指数。
    weekly_index = []
    # ↓ 逐桶计算。
    for w in range(53):
        # ↓ 无样本桶用 1.0。
        deviation = (week_sums[w] / week_counts[w]) if week_counts[w] > 0 else 0.0
        # ↓ 相对指数。
        weekly_index.append(round(1.0 + float(deviation) / overall_mean, 4))
    # ↓ 残差 = 去趋势 - 季节偏差（用月度指数还原）。
    residual = np.zeros_like(values)
    # ↓ 逐点计算。
    for i, day in enumerate(dates):
        # ↓ 该月的季节指数。
        idx = monthly_index[day.month - 1]
        # ↓ 季节偏差（价格单位）。
        seasonal_component = (idx - 1.0) * overall_mean
        # ↓ 残差。
        residual[i] = detrended[i] - seasonal_component
    # ↓ 季节强度：去趋势方差中被季节解释的比例，截断到 [0,1]。
    detrended_var = float(np.var(detrended))
    # ↓ 计算强度。
    season_strength = max(0.0, min(1.0, 1.0 - float(np.var(residual)) / detrended_var)) if detrended_var > 1e-9 else 0.0
    # ↓ 趋势线性拟合：用一次多项式得到整体斜率。
    t = np.arange(len(values), dtype=np.float64)
    # ↓ polyfit 返回斜率与截距。
    slope, intercept = np.polyfit(t, trend, 1)
    # ↓ 返回全部结果。
    return {
        "monthly_index": monthly_index,
        "weekly_index": weekly_index,
        "trend_slope": round(float(slope), 4),
        "trend_intercept": round(float(intercept), 4),
        "season_strength": round(float(season_strength), 4),
        "residual_std": round(float(np.std(residual)), 4),
        "mean_price": round(overall_mean, 4),
    }


def weather_climatology(weather: dict, dates) -> dict:
    """按“年内第几天”统计气象气候态，并做循环平滑。

    用途：未来 7 天的气象无法真实观测，用同日期的历史平均作为“气候预测值”，
    这比直接沿用最后一天更符合季节规律，也避免了随意的随机数。
    """
    # ↓ 366 个日序号的累计和（下标 0 表示第 1 天）。
    temp_sum = np.zeros(366)
    # ↓ 降雨累计。
    rain_sum = np.zeros(366)
    # ↓ 日照累计。
    sun_sum = np.zeros(366)
    # ↓ 每个日序号的样本数。
    counts = np.zeros(366)
    # ↓ 遍历所有日期。
    for i, day in enumerate(dates):
        # ↓ 日序号下标。
        index = doy_of(day) - 1
        # ↓ 累加气温。
        temp_sum[index] += float(weather["temperature"][i])
        # ↓ 累加降雨。
        rain_sum[index] += float(weather["rainfall"][i])
        # ↓ 累加日照。
        sun_sum[index] += float(weather["sunlight"][i])
        # ↓ 计数。
        counts[index] += 1
    # ↓ 计算均值；无样本的日序号先填 NaN。
    temp = np.where(counts > 0, temp_sum / np.maximum(counts, 1), np.nan)
    # ↓ 降雨均值。
    rain = np.where(counts > 0, rain_sum / np.maximum(counts, 1), np.nan)
    # ↓ 日照均值。
    sun = np.where(counts > 0, sun_sum / np.maximum(counts, 1), np.nan)
    # ↓ 用整体均值填补缺失日期。
    temp = np.where(np.isnan(temp), np.nanmean(temp), temp)
    # ↓ 降雨填补。
    rain = np.where(np.isnan(rain), np.nanmean(rain), rain)
    # ↓ 日照填补。
    sun = np.where(np.isnan(sun), np.nanmean(sun), sun)

    def _smooth(arr: np.ndarray, radius: int = 7) -> np.ndarray:
        """循环平滑：一年首尾相接，避免 12 月与 1 月出现断崖。"""
        # ↓ 窗口长度。
        width = radius * 2 + 1
        # ↓ 用卷积实现移动平均，mode='same' 保持长度。
        kernel = np.ones(width) / width
        # ↓ 首尾拼接后卷积，再裁掉两端，得到循环平滑。
        padded = np.concatenate([arr[-radius:], arr, arr[:radius]])
        # ↓ 有效卷积结果。
        smoothed = np.convolve(padded, kernel, mode="same")[radius:radius + len(arr)]
        # ↓ 返回。
        return smoothed

    # ↓ 对三条曲线分别平滑。
    temp_s = _smooth(temp)
    # ↓ 降雨平滑。
    rain_s = _smooth(rain)
    # ↓ 日照平滑。
    sun_s = _smooth(sun)
    # ↓ 返回可 JSON 序列化的结构。
    return {
        "temperature": [round(float(v), 3) for v in temp_s],
        "rainfall": [round(float(v), 3) for v in rain_s],
        "sunlight": [round(float(v), 3) for v in sun_s],
    }


def clim_value(climatology: dict, key: str, doy: int) -> float:
    """按日序号从气候态中取值；越界自动夹到合法范围。"""
    # ↓ 取对应数组。
    series = climatology.get(key) or []
    # ↓ 空数组返回安全默认值。
    if not series:
        # ↓ 温度、日照给常见值，降雨给 0。
        return {"temperature": 18.0, "rainfall": 1.0, "sunlight": 5.0}.get(key, 0.0)
    # ↓ 日序号转下标并夹到 [0, len-1]。
    index = min(len(series) - 1, max(0, int(doy) - 1))
    # ↓ 返回浮点值。
    return float(series[index])


def recursive_forecast(prices, weather: dict, last_date: date, horizon: int, climatology: dict,
                       predict_ridge, predict_mlp, blend_weight: float) -> dict:
    """递归多步预测：逐步预测、把预测值追加进历史，再预测下一天。

    为什么必须递归：lag1/ma7 等特征依赖“昨天的价格”，而未来没有真实值，
    只能把模型自己的预测当作历史继续滚动。这会让误差随步长累积，
    因此置信区间也必须随步长增宽（由调用方处理）。

    返回 ridge / mlp / ensemble 三条路径，便于前端做模型对比。
    """
    # ↓ 复制价格历史，避免修改调用方数据。
    history = [float(v) for v in prices]
    # ↓ 复制气象数组，未来几天会追加气候态值。
    temperature = [float(v) for v in weather["temperature"]]
    # ↓ 降雨数组。
    rainfall = [float(v) for v in weather["rainfall"]]
    # ↓ 日照数组。
    sunlight = [float(v) for v in weather["sunlight"]]
    # ↓ 三条路径的结果。
    out = {"dates": [], "ridge": [], "mlp": [], "ensemble": [], "weather": []}
    # ↓ 逐步预测。
    for h in range(1, horizon + 1):
        # ↓ 未来第 h 天的日期。
        day = last_date + timedelta(days=h)
        # ↓ 日序号。
        doy = doy_of(day)
        # ↓ 追加气候态气温。
        temperature.append(clim_value(climatology, "temperature", doy))
        # ↓ 追加气候态降雨。
        rainfall.append(clim_value(climatology, "rainfall", doy))
        # ↓ 追加气候态日照。
        sunlight.append(clim_value(climatology, "sunlight", doy))
        # ↓ 目标日下标正好是当前历史长度。
        t = len(history)
        # ↓ 用共享的特征工程构造特征。
        row = feature_row(history, {"temperature": temperature, "rainfall": rainfall, "sunlight": sunlight}, t, doy)
        # ↓ 岭回归预测。
        p_ridge = float(np.asarray(predict_ridge(row)).reshape(-1)[0])
        # ↓ MLP 预测；没有 MLP 时用岭回归替代，保证融合公式仍成立。
        p_mlp = float(np.asarray(predict_mlp(row)).reshape(-1)[0]) if predict_mlp is not None else p_ridge
        # ↓ 融合预测：权重越大越信任岭回归。
        p_ensemble = blend_weight * p_ridge + (1.0 - blend_weight) * p_mlp
        # ↓ 价格不能为负，做下限保护。
        p_ensemble = max(0.01, p_ensemble)
        # ↓ 把融合预测追加到历史，驱动下一轮特征。
        history.append(p_ensemble)
        # ↓ 记录日期。
        out["dates"].append(day.isoformat())
        # ↓ 记录岭回归路径。
        out["ridge"].append(round(p_ridge, 2))
        # ↓ 记录 MLP 路径。
        out["mlp"].append(round(p_mlp, 2))
        # ↓ 记录融合路径。
        out["ensemble"].append(round(p_ensemble, 2))
        # ↓ 记录对应日期的气象，供前端展示。
        out["weather"].append({
            "date": day.isoformat(),
            "temperature": round(temperature[-1], 2),
            "rainfall": round(rainfall[-1], 2),
            "sunlight": round(sunlight[-1], 2),
        })
    # ↓ 返回三条路径与气象上下文。
    return out
