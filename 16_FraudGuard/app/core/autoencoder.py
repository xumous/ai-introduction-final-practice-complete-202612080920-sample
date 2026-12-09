# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须使用 UTF-8 保存，否则 Windows 默认编码会把注释读成乱码。
"""
autoencoder.py —— 纯 NumPy 实现的“小型自编码器（Autoencoder）”，用于欺诈检测中的异常打分。

为什么新增这个文件：
1. 共享的 app/core/ml.py 提供了 KNN、决策树、随机森林、AdaBoost、LDA、KMeans、PCA、MLP 等算法，
   但没有“自编码器”。而自编码器是本项目五路模型中的一路，也是课程要求里明确点名的深度学习模型，
   因此按照平台约定，在 app/core/ 下新增一个文件，并保持与 ml.py 相同的中文注释密度。
2. 自编码器的思想：只用“正常交易”训练一个“压缩再还原”的网络。正常样本能被较好地还原，
   重构误差小；欺诈样本偏离了正常行为的流形，压缩后会丢失关键信息，重构误差明显变大。
   因此重构误差本身就是一个无需标签的异常分数，特别适合欺诈这种“正负样本极不平衡”的场景。
3. 为了离线、可复现、可打包，网络不使用 PyTorch/TensorFlow，而是用 NumPy 手写前向传播与反向传播，
   权重保存为 .npz。这样单文件 EXE 不需要携带几百 MB 的深度学习运行时。

网络结构（默认 12 维输入）：
    输入 x (12) → 隐藏层 h1 (8, tanh) → 瓶颈层 z (3, tanh) → 隐藏层 h2 (8, tanh) → 输出 x̂ (12, 线性)
损失函数：均方误差 MSE = mean((x̂ - x)^2)。
训练方式：小批量随机梯度下降 + 动量（momentum），并对梯度做范数裁剪，保证数值稳定。
"""

from __future__ import annotations  # ↑ 延迟类型注解求值：Python 3.12 导入时无需立即解析注解，启动更快。

import json  # ↑ 保存/读取超参数与误差统计，方便模型卡片页展示。
import os  # ↑ 拼接模型文件路径。

import numpy as np  # ↑ 只依赖 NumPy：矩阵乘法、激活函数、随机数生成都在这里完成。


class Autoencoder:
    """小型全连接自编码器：学习正常样本的压缩表示，并用重构误差衡量异常程度。"""

    def __init__(self, input_dim: int = 12, hidden: int = 8, latent: int = 3,
                 lr: float = 0.05, epochs: int = 120, batch_size: int = 64,
                 l2: float = 1e-4, momentum: float = 0.9, seed: int = 16):
        # ↓ 输入维度：必须与训练/推理使用的特征数量完全一致。
        self.input_dim = max(1, int(input_dim))
        # ↓ 隐藏层宽度：太小欠拟合，太大会记住训练样本；8 维对 12 维输入足够。
        self.hidden = max(1, int(hidden))
        # ↓ 瓶颈层维度：压缩到 3 维，迫使网络只保留“正常行为”的主要结构。
        self.latent = max(1, int(latent))
        # ↓ 学习率：0.05 在标准化后的 12 维数据上收敛稳定。
        self.lr = float(lr)
        # ↓ 训练轮数：120 轮足以让重构误差下降，同时训练时间保持在秒级。
        self.epochs = max(1, int(epochs))
        # ↓ 小批量大小：64 条样本一次更新，兼顾稳定性与速度。
        self.batch_size = max(1, int(batch_size))
        # ↓ L2 正则系数：抑制权重过大，降低对训练样本的过拟合。
        self.l2 = float(l2)
        # ↓ 动量系数：0.9 可以平滑梯度方向，减少震荡。
        self.momentum = float(momentum)
        # ↓ 随机种子：固定后每次训练结果可复现，便于课程报告核对指标。
        self.seed = int(seed)

        # ↓ 标准化参数：训练时从正常样本估计，推理时复用，保证输入尺度一致。
        self.mean = None  # ↑ 每个特征的均值。
        self.std = None  # ↑ 每个特征的标准差。

        # ↓ 网络参数：W 为权重矩阵，b 为偏置向量，下标表示第几层。
        self.W1 = None  # ↑ 输入层 → 隐藏层 1，形状 (input_dim, hidden)。
        self.b1 = None  # ↑ 隐藏层 1 偏置，形状 (hidden,)。
        self.W2 = None  # ↑ 隐藏层 1 → 瓶颈层，形状 (hidden, latent)。
        self.b2 = None  # ↑ 瓶颈层偏置，形状 (latent,)。
        self.W3 = None  # ↑ 瓶颈层 → 隐藏层 2，形状 (latent, hidden)。
        self.b3 = None  # ↑ 隐藏层 2 偏置，形状 (hidden,)。
        self.W4 = None  # ↑ 隐藏层 2 → 输出层，形状 (hidden, input_dim)。
        self.b4 = None  # ↑ 输出层偏置，形状 (input_dim,)。

        # ↓ 训练完成后每条训练样本的重构误差，用于计算分位数阈值。
        self.train_errors = None  # ↑ 形状 (n_samples,)。
        # ↓ 是否已经训练/加载过参数；未就绪时 score 应报错而不是返回随机结果。
        self.fitted = False  # ↑ 布尔标记。

    # ------------------------------------------------------------------
    # 一、参数初始化
    # ------------------------------------------------------------------

    def _init_params(self) -> None:
        """按 Xavier/He 思路初始化权重：方差与输入/输出维度成反比，避免信号在深层消失或爆炸。"""
        # ↓ 固定随机数生成器：保证同一 seed 得到同一组初始权重。
        rng = np.random.default_rng(self.seed)
        # ↓ W1 的标准差：sqrt(2/(fan_in+fan_out)) 是 tanh 网络常用的 Xavier 初始化。
        scale1 = np.sqrt(2.0 / (self.input_dim + self.hidden))
        # ↓ 正态初始化 W1。
        self.W1 = rng.normal(0.0, scale1, size=(self.input_dim, self.hidden))
        # ↓ 偏置初始化为 0：对称性已由随机权重打破，偏置不需要随机。
        self.b1 = np.zeros(self.hidden)
        # ↓ W2 的标准差。
        scale2 = np.sqrt(2.0 / (self.hidden + self.latent))
        # ↓ 正态初始化 W2。
        self.W2 = rng.normal(0.0, scale2, size=(self.hidden, self.latent))
        # ↓ 瓶颈层偏置。
        self.b2 = np.zeros(self.latent)
        # ↓ W3 的标准差。
        scale3 = np.sqrt(2.0 / (self.latent + self.hidden))
        # ↓ 正态初始化 W3。
        self.W3 = rng.normal(0.0, scale3, size=(self.latent, self.hidden))
        # ↓ 隐藏层 2 偏置。
        self.b3 = np.zeros(self.hidden)
        # ↓ W4 的标准差：输出层是线性的，用较小方差即可。
        scale4 = np.sqrt(2.0 / (self.hidden + self.input_dim))
        # ↓ 正态初始化 W4。
        self.W4 = rng.normal(0.0, scale4, size=(self.hidden, self.input_dim))
        # ↓ 输出层偏置。
        self.b4 = np.zeros(self.input_dim)

    # ------------------------------------------------------------------
    # 二、标准化
    # ------------------------------------------------------------------

    def _standardize(self, X: np.ndarray) -> np.ndarray:
        """把原始特征按训练集均值/标准差缩放；标准差为 0 的特征用 1 兜底，避免除零。"""
        # ↓ 转成二维浮点数组：即使只传一条样本也保持 (n, d) 形状。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 一维输入视为单条样本，补一行。
        if X.ndim == 1:
            # ↑ 增加批次维度。
            X = X.reshape(1, -1)
        # ↓ 如果尚未估计标准化参数（例如直接调用 score），按当前数据估计一次。
        if self.mean is None or self.std is None:
            # ↑ 均值。
            self.mean = X.mean(axis=0)
            # ↑ 标准差，0 用 1 替代。
            self.std = np.where(X.std(axis=0) < 1e-9, 1.0, X.std(axis=0))
        # ↓ 执行标准化，返回与输入同形状的矩阵。
        return (X - self.mean) / self.std

    # ------------------------------------------------------------------
    # 三、前向传播与反向传播
    # ------------------------------------------------------------------

    @staticmethod
    def _tanh(z: np.ndarray) -> np.ndarray:
        """tanh 激活：输出范围 (-1, 1)，比 ReLU 更适合小规模自编码器，梯度也更平滑。"""
        # ↓ np.tanh 是逐元素双曲正切，数值稳定。
        return np.tanh(z)

    def _forward(self, Xs: np.ndarray) -> dict:
        """一次前向传播，返回输出与各层中间结果（供反向传播使用）。"""
        # ↓ 第一层线性变换 + tanh。
        z1 = Xs @ self.W1 + self.b1
        # ↑ 激活。
        a1 = self._tanh(z1)
        # ↓ 第二层：压缩到瓶颈。
        z2 = a1 @ self.W2 + self.b2
        # ↑ 激活。
        a2 = self._tanh(z2)
        # ↓ 第三层：从瓶颈恢复到隐藏维度。
        z3 = a2 @ self.W3 + self.b3
        # ↑ 激活。
        a3 = self._tanh(z3)
        # ↓ 输出层：线性变换，因为标准化后的特征可正可负，用 sigmoid 会把负值压掉。
        out = a3 @ self.W4 + self.b4
        # ↓ 返回所有需要缓存的值。
        return {"a1": a1, "a2": a2, "a3": a3, "out": out}

    def _backward(self, Xs: np.ndarray, cache: dict) -> tuple:
        """反向传播：链式法则求每层梯度；损失为 MSE，输出层梯度为 2*(out-X)/n。"""
        # ↓ 样本数量，用于对梯度取平均。
        n = max(1, len(Xs))
        # ↓ 输出与目标的差。
        diff = cache["out"] - Xs
        # ↓ 输出层梯度（MSE 对输出的导数）。
        grad_out = 2.0 * diff / n
        # ↓ W4 梯度：隐藏层激活的转置乘以输出梯度。
        gW4 = cache["a3"].T @ grad_out
        # ↓ b4 梯度：对批次求和。
        gb4 = grad_out.sum(axis=0)
        # ↓ 梯度传回隐藏层 2。
        da3 = grad_out @ self.W4.T
        # ↓ tanh 的导数：1 - a^2。
        dz3 = da3 * (1.0 - cache["a3"] ** 2)
        # ↓ W3 梯度。
        gW3 = cache["a2"].T @ dz3
        # ↓ b3 梯度。
        gb3 = dz3.sum(axis=0)
        # ↓ 梯度传回瓶颈层。
        da2 = dz3 @ self.W3.T
        # ↓ 瓶颈层 tanh 导数。
        dz2 = da2 * (1.0 - cache["a2"] ** 2)
        # ↓ W2 梯度。
        gW2 = cache["a1"].T @ dz2
        # ↓ b2 梯度。
        gb2 = dz2.sum(axis=0)
        # ↓ 梯度传回隐藏层 1。
        da1 = dz2 @ self.W2.T
        # ↓ 隐藏层 1 tanh 导数。
        dz1 = da1 * (1.0 - cache["a1"] ** 2)
        # ↓ W1 梯度。
        gW1 = Xs.T @ dz1
        # ↓ b1 梯度。
        gb1 = dz1.sum(axis=0)
        # ↓ 加 L2 正则：权重越大惩罚越大，偏置不正则。
        gW1 += self.l2 * self.W1
        # ↑ W2 正则。
        gW2 += self.l2 * self.W2
        # ↑ W3 正则。
        gW3 += self.l2 * self.W3
        # ↑ W4 正则。
        gW4 += self.l2 * self.W4
        # ↓ 返回所有梯度，顺序与参数一致。
        return gW1, gb1, gW2, gb2, gW3, gb3, gW4, gb4

    # ------------------------------------------------------------------
    # 四、训练
    # ------------------------------------------------------------------

    def fit(self, X: np.ndarray) -> "Autoencoder":
        """用“正常交易”样本训练自编码器；这是无监督学习，不需要标签 y。"""
        # ↓ 原始输入转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 一维输入补成二维。
        if X.ndim == 1:
            # ↑ reshape 为单样本。
            X = X.reshape(1, -1)
        # ↓ 特征维度必须与声明一致，否则说明训练与推理特征顺序错位。
        if X.shape[1] != self.input_dim:
            # ↑ 直接抛错，避免带着错误维度训练出一个看似正常的模型。
            raise ValueError(f"Autoencoder expects {self.input_dim} features, got {X.shape[1]}.")
        # ↓ 用训练集估计均值。
        self.mean = X.mean(axis=0)
        # ↓ 用训练集估计标准差，方差为 0 的特征用 1 替代。
        self.std = np.where(X.std(axis=0) < 1e-9, 1.0, X.std(axis=0))
        # ↓ 标准化后的训练矩阵。
        Xs = (X - self.mean) / self.std
        # ↓ 初始化网络参数。
        self._init_params()
        # ↓ 随机数生成器用于每轮打乱样本顺序。
        rng = np.random.default_rng(self.seed + 1)
        # ↓ 动量缓存：保存上一轮各参数梯度，初始为 0。
        velocity = {name: np.zeros_like(getattr(self, name)) for name in
                    ("W1", "b1", "W2", "b2", "W3", "b3", "W4", "b4")}
        # ↓ 样本数量。
        n = len(Xs)
        # ↓ 逐轮训练。
        for _epoch in range(self.epochs):
            # ↓ 打乱索引：让每个小批量包含不同组合，提升泛化。
            order = rng.permutation(n)
            # ↓ 按批量切分。
            for start in range(0, n, self.batch_size):
                # ↓ 当前批量的索引。
                batch_idx = order[start:start + self.batch_size]
                # ↓ 当前批量输入。
                batch = Xs[batch_idx]
                # ↓ 前向传播。
                cache = self._forward(batch)
                # ↓ 反向传播得到梯度。
                grads = self._backward(batch, cache)
                # ↓ 参数名顺序与梯度一一对应。
                names = ("W1", "b1", "W2", "b2", "W3", "b3", "W4", "b4")
                # ↓ 逐参数更新。
                for name, grad in zip(names, grads):
                    # ↓ 梯度范数裁剪：单步梯度过大时按比例缩小，防止数值爆炸。
                    norm = float(np.linalg.norm(grad))
                    # ↑ 裁剪阈值 5.0 对标准化数据足够宽松。
                    if norm > 5.0:
                        # ↑ 等比缩放。
                        grad = grad * (5.0 / (norm + 1e-12))
                    # ↓ 动量累积：v = momentum*v + grad。
                    velocity[name] = self.momentum * velocity[name] + grad
                    # ↓ 参数沿负梯度方向更新。
                    setattr(self, name, getattr(self, name) - self.lr * velocity[name])
        # ↓ 标记已训练：score 内部会检查该标记，因此必须先置位再计算训练误差。
        self.fitted = True
        # ↓ 训练结束后计算每条训练样本的重构误差，供阈值与校准使用。
        self.train_errors = self.score(X, already_scaled=False)
        # ↓ 返回自身，支持链式调用。
        return self

    # ------------------------------------------------------------------
    # 五、推理与误差
    # ------------------------------------------------------------------

    def reconstruct(self, X: np.ndarray) -> np.ndarray:
        """对原始特征做标准化、前向传播，再反标准化，返回可读的重构值。"""
        # ↓ 防御：未训练时不允许推理。
        if not self.fitted:
            # ↑ 明确报错，调用方可以选择降级策略。
            raise RuntimeError("Autoencoder has not been fitted.")
        # ↓ 标准化。
        Xs = self._standardize(X)
        # ↓ 前向传播。
        out = self._forward(Xs)["out"]
        # ↓ 反标准化回原始尺度，便于人工检查。
        return out * self.std + self.mean

    def score(self, X: np.ndarray, already_scaled: bool = False) -> np.ndarray:
        """返回每条样本的重构误差（MSE）；误差越大越异常。"""
        # ↓ 防御：未训练时不允许打分。
        if not self.fitted:
            # ↑ 明确报错。
            raise RuntimeError("Autoencoder has not been fitted.")
        # ↓ 根据调用方是否已标准化决定处理方式。
        Xs = np.asarray(X, dtype=np.float64) if already_scaled else self._standardize(X)
        # ↓ 一维输入补成二维。
        if Xs.ndim == 1:
            # ↑ 单样本。
            Xs = Xs.reshape(1, -1)
        # ↓ 前向传播。
        out = self._forward(Xs)["out"]
        # ↓ 逐样本均方误差：axis=1 表示对每个特征求平均。
        return np.mean((out - Xs) ** 2, axis=1)

    def error_stats(self) -> dict:
        """返回训练误差的分位数统计，供运行时把误差映射到 0-1 异常分。"""
        # ↓ 未训练时返回空统计。
        if self.train_errors is None:
            # ↑ 调用方会降级为无自编码器。
            return {}
        # ↓ 排序后按分位取点，比均值/标准差更抗异常值影响。
        errors = np.sort(np.asarray(self.train_errors, dtype=np.float64))

        # ↓ 分位函数。
        def q(p: float) -> float:
            # ↑ 空数组兜底。
            if len(errors) == 0:
                # ↑ 返回 0。
                return 0.0
            # ↑ 线性插值取分位。
            return float(np.quantile(errors, p))

        # ↓ 返回常用分位与均值。
        return {
            "mean": round(float(errors.mean()), 6),
            "p50": round(q(0.50), 6),
            "p90": round(q(0.90), 6),
            "p95": round(q(0.95), 6),
            "p99": round(q(0.99), 6),
            "max": round(float(errors.max()), 6),
            "samples": int(len(errors)),
        }

    # ------------------------------------------------------------------
    # 六、保存与加载
    # ------------------------------------------------------------------

    def save(self, path: str) -> str:
        """把权重、标准化参数与训练误差保存为压缩 npz；返回实际路径。"""
        # ↓ 确保父目录存在：models/ 可能尚未创建。
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        # ↓ 用 savez_compressed 减小体积；键名与属性名一一对应。
        np.savez_compressed(
            path,
            W1=self.W1, b1=self.b1, W2=self.W2, b2=self.b2,
            W3=self.W3, b3=self.b3, W4=self.W4, b4=self.b4,
            mean=self.mean, std=self.std,
            train_errors=np.asarray(self.train_errors if self.train_errors is not None else [], dtype=np.float64),
            config=np.array(json.dumps({
                "input_dim": self.input_dim, "hidden": self.hidden, "latent": self.latent,
                "lr": self.lr, "epochs": self.epochs, "batch_size": self.batch_size,
                "l2": self.l2, "momentum": self.momentum, "seed": self.seed,
            }, ensure_ascii=False)),
        )
        # ↓ 返回路径，训练脚本会打印出来。
        return path

    @classmethod
    def load(cls, path: str) -> "Autoencoder":
        """从 npz 恢复模型；文件缺失时由调用方捕获异常并降级。"""
        # ↓ 读入压缩包；allow_pickle=False 更安全，config 用字符串数组存储不需要 pickle。
        data = np.load(path, allow_pickle=False)
        # ↓ 从 config 字符串恢复超参数。
        config = json.loads(str(data["config"]))
        # ↓ 构造实例。
        model = cls(
            input_dim=int(config["input_dim"]), hidden=int(config["hidden"]), latent=int(config["latent"]),
            lr=float(config["lr"]), epochs=int(config["epochs"]), batch_size=int(config["batch_size"]),
            l2=float(config["l2"]), momentum=float(config["momentum"]), seed=int(config["seed"]),
        )
        # ↓ 恢复权重与偏置。
        model.W1 = data["W1"];
        model.b1 = data["b1"]
        model.W2 = data["W2"];
        model.b2 = data["b2"]
        model.W3 = data["W3"];
        model.b3 = data["b3"]
        model.W4 = data["W4"];
        model.b4 = data["b4"]
        # ↓ 恢复标准化参数。
        model.mean = data["mean"];
        model.std = data["std"]
        # ↓ 恢复训练误差。
        model.train_errors = np.asarray(data["train_errors"], dtype=np.float64)
        # ↓ 标记已就绪。
        model.fitted = True
        # ↓ 返回实例。
        return model

    def info(self) -> dict:
        """返回模型卡片信息，前端“方法/关于”与“模型”接口直接展示。"""
        # ↓ 统计参数量：权重矩阵元素 + 偏置。
        params = sum(int(getattr(self, name).size) for name in ("W1", "b1", "W2", "b2", "W3", "b3", "W4", "b4"))
        # ↓ 返回结构化描述。
        return {
            "architecture": [self.input_dim, self.hidden, self.latent, self.hidden, self.input_dim],
            "activation": "tanh (hidden), linear (output)",
            "loss": "mean squared error",
            "optimizer": "mini-batch SGD with momentum",
            "epochs": self.epochs,
            "batch_size": self.batch_size,
            "learning_rate": self.lr,
            "parameters": params,
            "error_stats": self.error_stats(),
        }
