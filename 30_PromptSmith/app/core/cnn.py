# -*- coding: utf-8 -*-
# ↑ 编码声明。
"""
cnn.py —— 纯 NumPy 的卷积神经网络与残差网络实现。

为什么手写卷积：
1. 课程明确要求“卷积神经网络、残差神经网络”必须真实应用，而不是调用黑盒 API；
2. 目标机器可能无法安装 PyTorch（体积与联网限制），纯 NumPy 实现可以在任何电脑上训练小模型；
3. 逐行注释可以讲清 im2col、反向传播、残差连接等关键知识点。

实现结构：
- im2col：把卷积变成矩阵乘法，是工业级 CNN 提速的核心技巧；
- Conv2D / ReLU / MaxPool2D / Flatten / Dense：基础层，均实现 forward/backward；
- SmallCNN：两层卷积 + 池化 + 全连接，适合 32×32 左右的小图像；
- SmallResNet：带残差连接的卷积网络，演示“跳跃连接缓解梯度消失”。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import numpy as np  # ↑ 数值计算。


def im2col(x: np.ndarray, kh: int, kw: int, stride: int = 1, pad: int = 0) -> np.ndarray:
    """把图像按卷积核窗口展开成列矩阵。

    输入 x 形状：(N, C, H, W)
    输出形状：(C*kh*kw, N*OH*OW)，其中 OH/OW 是输出高宽。
    为什么这样做：卷积的每个输出点都是“窗口与卷积核的点积”，
    把所有窗口堆成矩阵后，一次矩阵乘法即可算完整张图，避免 Python 双重循环。
    """
    # ↓ 取出维度，便于后续计算。
    n, c, h, w = x.shape
    # ↓ 先做零填充；pad>0 时在四周补 0，保持输出尺寸。
    if pad > 0:
        # ↓ np.pad 的第二个参数按维度给出 (前, 后) 填充量。
        x = np.pad(x, ((0, 0), (0, 0), (pad, pad), (pad, pad)), mode="constant")
        # ↓ 填充后高度。
        h = h + 2 * pad
        # ↓ 填充后宽度。
        w = w + 2 * pad
    # ↓ 输出高度：向下取整，保证窗口完整。
    oh = (h - kh) // stride + 1
    # ↓ 输出宽度。
    ow = (w - kw) // stride + 1
    # ↓ 预分配列矩阵，dtype 与输入一致（通常是 float64）。
    cols = np.zeros((c * kh * kw, n * oh * ow), dtype=x.dtype)
    # ↓ 列索引计数器。
    col = 0
    # ↓ 遍历通道。
    for ci in range(c):
        # ↓ 遍历卷积核行。
        for i in range(kh):
            # ↓ 遍历卷积核列。
            for j in range(kw):
                # ↓ 取该通道上所有滑动窗口的同一位置：
                #   行方向从 i 开始，每隔 stride 取 oh 个；列方向同理。
                patch = x[:, ci, i:i + (oh - 1) * stride + 1:stride, j:j + (ow - 1) * stride + 1:stride]
                # ↓ 展平成 (n*oh*ow,) 并写入对应行。
                cols[col] = patch.reshape(-1)
                # ↓ 下一行。
                col += 1
    # ↓ 返回列矩阵。
    return cols


def col2im(dcols: np.ndarray, x_shape: tuple, kh: int, kw: int, stride: int = 1, pad: int = 0) -> np.ndarray:
    """im2col 的逆操作：把列梯度累加回输入图像的梯度。

    注意：重叠窗口会多次贡献同一个像素，因此必须使用“累加”而不是赋值。
    """
    # ↓ 解包形状。
    n, c, h, w = x_shape
    # ↓ 填充后的尺寸。
    hp = h + 2 * pad
    # ↓ 宽度。
    wp = w + 2 * pad
    # ↓ 输出尺寸。
    oh = (hp - kh) // stride + 1
    # ↓ 宽度。
    ow = (wp - kw) // stride + 1
    # ↓ 初始化填充空间的梯度。
    dx_pad = np.zeros((n, c, hp, wp), dtype=dcols.dtype)
    # ↓ 列索引。
    col = 0
    # ↓ 遍历通道与卷积核位置。
    for ci in range(c):
        # ↓ 卷积核行。
        for i in range(kh):
            # ↓ 卷积核列。
            for j in range(kw):
                # ↓ 取出该行梯度并还原成窗口形状。
                grad = dcols[col].reshape(n, oh, ow)
                # ↓ 累加到对应滑动窗口位置。
                dx_pad[:, ci, i:i + (oh - 1) * stride + 1:stride, j:j + (ow - 1) * stride + 1:stride] += grad
                # ↓ 下一行。
                col += 1
    # ↓ 如果做了填充，去掉四周的 padding。
    if pad > 0:
        # ↓ 切片取出原始区域。
        return dx_pad[:, :, pad:pad + h, pad:pad + w]
    # ↓ 返回。
    return dx_pad


class Conv2D:
    """二维卷积层：实现前向与反向传播。"""

    def __init__(self, in_channels: int, out_channels: int, kernel: int = 3, stride: int = 1, pad: int = 1,
                 seed: int = 42):
        # ↓ 输入通道数。
        self.in_channels = in_channels
        # ↓ 输出通道数（卷积核数量）。
        self.out_channels = out_channels
        # ↓ 卷积核尺寸（正方形）。
        self.kernel = kernel
        # ↓ 步长。
        self.stride = stride
        # ↓ 填充。
        self.pad = pad
        # ↓ He 初始化：标准差 sqrt(2/(fan_in))，适合 ReLU。
        rng = np.random.default_rng(seed)
        # ↓ 权重形状：(out_c, in_c, kh, kw)。
        std = np.sqrt(2.0 / max(1, in_channels * kernel * kernel))
        # ↓ 初始化权重。
        self.W = rng.normal(0, std, size=(out_channels, in_channels, kernel, kernel))
        # ↓ 偏置初始化为 0。
        self.b = np.zeros(out_channels)
        # ↓ 前向缓存：输入、列矩阵、输出形状，反向传播时使用。
        self.cache: dict = {}
        # ↓ 参数梯度缓存。
        self.dW = np.zeros_like(self.W)
        # ↓ 偏置梯度。
        self.db = np.zeros_like(self.b)

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向：im2col → 矩阵乘法 → 加偏置 → reshape。"""
        # ↓ 保存输入形状，反向时还原梯度。
        n, c, h, w = x.shape
        # ↓ 展开成列矩阵。
        cols = im2col(x, self.kernel, self.kernel, self.stride, self.pad)
        # ↓ 计算输出高宽。
        oh = (h + 2 * self.pad - self.kernel) // self.stride + 1
        # ↓ 宽度。
        ow = (w + 2 * self.pad - self.kernel) // self.stride + 1
        # ↓ 权重展平为 (out_c, in_c*kh*kw)。
        Wf = self.W.reshape(self.out_channels, -1)
        # ↓ 矩阵乘法得到 (out_c, n*oh*ow)。
        out = Wf @ cols
        # ↓ 加上偏置（广播到每个位置）。
        out = out.reshape(self.out_channels, n, oh, ow) + self.b.reshape(-1, 1, 1, 1)
        # ↓ 调整为 (n, out_c, oh, ow)。
        out = out.transpose(1, 0, 2, 3)
        # ↓ 缓存反向所需数据。
        self.cache = {"x_shape": x.shape, "cols": cols, "oh": oh, "ow": ow}
        # ↓ 返回。
        return out

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向：根据输出梯度求输入梯度与参数梯度。"""
        # ↓ 取出缓存。
        x_shape = self.cache["x_shape"]
        cols = self.cache["cols"]
        oh = self.cache["oh"]
        ow = self.cache["ow"]
        # ↓ 样本数。
        n = x_shape[0]
        # ↓ 输出梯度调整为 (out_c, n*oh*ow)。
        dout2 = dout.transpose(1, 0, 2, 3).reshape(self.out_channels, -1)
        # ↓ 权重梯度 = dout @ cols^T。
        self.dW = (dout2 @ cols.T).reshape(self.W.shape)
        # ↓ 偏置梯度 = 所有位置求和。
        self.db = dout2.sum(axis=1)
        # ↓ 列梯度 = W^T @ dout。
        dcols = self.W.reshape(self.out_channels, -1).T @ dout2
        # ↓ 还原到输入空间。
        dx = col2im(dcols, x_shape, self.kernel, self.kernel, self.stride, self.pad)
        # ↓ 返回输入梯度。
        return dx


class ReLU:
    """ReLU 激活层：max(0, x)；反向时只把正数位置的梯度传回去。"""

    def __init__(self):
        # ↓ 缓存前向输入（用于判断哪些位置 > 0）。
        self.mask: np.ndarray | None = None

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向。"""
        # ↓ 记录正数掩码。
        self.mask = x > 0
        # ↓ 输出。
        return x * self.mask

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向：负数位置梯度置 0。"""
        # ↓ 防御：未前向就反向说明调用顺序错误。
        if self.mask is None:
            raise RuntimeError("ReLU.backward called before forward.")
        # ↓ 逐元素相乘。
        return dout * self.mask


class MaxPool2D:
    """2×2 最大池化：降低分辨率、扩大感受野；反向时把梯度传给最大值位置。"""

    def __init__(self, size: int = 2):
        # ↓ 池化窗口大小。
        self.size = size
        # ↓ 缓存输入与 argmax 索引。
        self.cache: dict = {}

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向：取每个 2×2 窗口的最大值。"""
        # ↓ 维度。
        n, c, h, w = x.shape
        # ↓ 池化后尺寸（向下取整）。
        s = self.size
        # ↓ 高度。
        oh = h // s
        # ↓ 宽度。
        ow = w // s
        # ↓ 截断多余边缘，保证整除。
        x_trim = x[:, :, :oh * s, :ow * s]
        # ↓ reshape 成 (n,c,oh,s,ow,s)。
        reshaped = x_trim.reshape(n, c, oh, s, ow, s)
        # ↓ 在窗口的两个维度上取最大值。
        out = reshaped.max(axis=(3, 5))
        # ↓ 保存输入形状与 reshape 结果，反向时用 argmax 定位最大值。
        self.cache = {"shape": x.shape, "reshaped": reshaped, "oh": oh, "ow": ow}
        # ↓ 返回。
        return out

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向：只把梯度传给窗口内最大值的位置。"""
        # ↓ 取出缓存。
        cache = self.cache
        # ↓ 原始形状。
        n, c, h, w = cache["shape"]
        # ↓ 输出尺寸。
        oh, ow = cache["oh"], cache["ow"]
        # ↓ reshape 后的输入。
        reshaped = cache["reshaped"]
        # ↓ 初始化填充梯度。
        dx = np.zeros((n, c, oh, ow, self.size, self.size), dtype=dout.dtype)
        # ↓ 计算每个窗口最大值在 2×2 内的位置。
        #   argmax 在展平后的窗口维度上求，得到 0..3。
        flat = reshaped.reshape(n, c, oh, ow, self.size * self.size)
        # ↓ 最大值索引。
        idx = flat.argmax(axis=4)
        # ↓ 把 dout 放到对应位置：使用 take_along_axis 后 reshape。
        dx_flat = np.zeros_like(flat)
        # ↓ 将梯度写入最大值位置。
        np.put_along_axis(dx_flat, idx[..., None], dout[..., None], axis=4)
        # ↓ 还原形状。
        dx = dx_flat.reshape(n, c, oh, ow, self.size, self.size)
        # ↓ 变回 (n,c,oh*s,ow*s)。
        dx = dx.transpose(0, 1, 2, 4, 3, 5).reshape(n, c, oh * self.size, ow * self.size)
        # ↓ 如果原始尺寸有剩余边缘，用零填充补齐。
        if dx.shape[2] < h or dx.shape[3] < w:
            # ↓ 创建完整尺寸的零矩阵。
            full = np.zeros((n, c, h, w), dtype=dx.dtype)
            # ↓ 把梯度放进左上角。
            full[:, :, :dx.shape[2], :dx.shape[3]] = dx
            # ↓ 替换。
            dx = full
        # ↓ 返回。
        return dx


class Flatten:
    """展平层：把 (N,C,H,W) 变为 (N, C*H*W)，供全连接层使用。"""

    def __init__(self):
        # ↓ 缓存输入形状。
        self.shape: tuple | None = None

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向。"""
        # ↓ 记录形状。
        self.shape = x.shape
        # ↓ 展平。
        return x.reshape(x.shape[0], -1)

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向：还原形状。"""
        # ↓ 防御。
        if self.shape is None:
            raise RuntimeError("Flatten.backward called before forward.")
        # ↓ reshape 回去。
        return dout.reshape(self.shape)


class Dense:
    """全连接层：y = xW + b。"""

    def __init__(self, in_features: int, out_features: int, seed: int = 42):
        # ↓ 随机初始化权重（Xavier）。
        rng = np.random.default_rng(seed)
        # ↓ Xavier 标准差。
        std = np.sqrt(1.0 / max(1, in_features))
        # ↓ 权重。
        self.W = rng.normal(0, std, size=(in_features, out_features))
        # ↓ 偏置。
        self.b = np.zeros(out_features)
        # ↓ 输入缓存。
        self.x: np.ndarray | None = None
        # ↓ 参数梯度。
        self.dW = np.zeros_like(self.W)
        # ↓ 偏置梯度。
        self.db = np.zeros_like(self.b)

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向。"""
        # ↓ 记录输入。
        self.x = x
        # ↓ 线性变换。
        return x @ self.W + self.b

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向。"""
        # ↓ 防御。
        if self.x is None:
            raise RuntimeError("Dense.backward called before forward.")
        # ↓ 权重梯度。
        self.dW = self.x.T @ dout
        # ↓ 偏置梯度。
        self.db = dout.sum(axis=0)
        # ↓ 输入梯度。
        return dout @ self.W.T


class SmallCNN:
    """小型卷积神经网络：Conv-ReLU-Pool-Conv-ReLU-Pool-Flatten-Dense-Softmax。

    适用场景：32×32 到 64×64 的灰度/彩色小图，例如叶片病斑、路障、景点剪影、报告版式。
    """

    def __init__(self, in_shape: tuple[int, int, int] = (1, 32, 32), n_classes: int = 3,
                 conv1: int = 8, conv2: int = 16, hidden: int = 64, seed: int = 42):
        # ↓ 输入形状 (C,H,W)。
        self.in_shape = in_shape
        # ↓ 类别数。
        self.n_classes = n_classes
        # ↓ 第一层卷积。
        self.conv1 = Conv2D(in_shape[0], conv1, kernel=3, stride=1, pad=1, seed=seed)
        # ↓ 激活。
        self.relu1 = ReLU()
        # ↓ 池化。
        self.pool1 = MaxPool2D(2)
        # ↓ 第二层卷积。
        self.conv2 = Conv2D(conv1, conv2, kernel=3, stride=1, pad=1, seed=seed + 1)
        # ↓ 激活。
        self.relu2 = ReLU()
        # ↓ 池化。
        self.pool2 = MaxPool2D(2)
        # ↓ 展平。
        self.flatten = Flatten()
        # ↓ 计算展平后的维度：两次 2×2 池化，高宽各除以 4。
        flat_dim = conv2 * (in_shape[1] // 4) * (in_shape[2] // 4)
        # ↓ 全连接层。
        self.fc = Dense(flat_dim, n_classes, seed=seed + 2)
        # ↓ 训练损失历史。
        self.loss_history: list[float] = []

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向传播，返回 logits。"""
        # ↓ 卷积 1。
        h = self.conv1.forward(x)
        # ↓ 激活。
        h = self.relu1.forward(h)
        # ↓ 池化。
        h = self.pool1.forward(h)
        # ↓ 卷积 2。
        h = self.conv2.forward(h)
        # ↓ 激活。
        h = self.relu2.forward(h)
        # ↓ 池化。
        h = self.pool2.forward(h)
        # ↓ 展平。
        h = self.flatten.forward(h)
        # ↓ 全连接。
        return self.fc.forward(h)

    def backward(self, dlogits: np.ndarray) -> None:
        """反向传播，把梯度写到每一层的 dW/db 中。"""
        # ↓ 全连接反向。
        d = self.fc.backward(dlogits)
        # ↓ 展平反向。
        d = self.flatten.backward(d)
        # ↓ 池化 2 反向。
        d = self.pool2.backward(d)
        # ↓ ReLU 2 反向。
        d = self.relu2.backward(d)
        # ↓ 卷积 2 反向。
        d = self.conv2.backward(d)
        # ↓ 池化 1 反向。
        d = self.pool1.backward(d)
        # ↓ ReLU 1 反向。
        d = self.relu1.backward(d)
        # ↓ 卷积 1 反向（输入梯度不需要继续传）。
        self.conv1.backward(d)

    def _params(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """返回 (参数, 梯度) 对，供优化器统一更新。"""
        # ↓ 卷积 1。
        return [(self.conv1.W, self.conv1.dW), (self.conv1.b, self.conv1.db),
                (self.conv2.W, self.conv2.dW), (self.conv2.b, self.conv2.db),
                (self.fc.W, self.fc.dW), (self.fc.b, self.fc.db)]

    def fit(self, X: np.ndarray, y: Sequence | np.ndarray, epochs: int = 8, batch_size: int = 16, lr: float = 0.01,
            seed: int = 42) -> "SmallCNN":
        """训练 CNN：交叉熵 + 动量 SGD。

        输入 X 形状：(N,C,H,W)，取值 0-255 或 0-1；本方法会自动归一化到 0-1。
        """
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y, dtype=int)
        # ↓ 如果像素值大于 1，则认为是 0-255，自动除以 255。
        if X.max() > 1.0001:
            # ↓ 归一化。
            X = X / 255.0
        # ↓ 随机数。
        rng = np.random.default_rng(seed)
        # ↓ 动量缓存。
        velocities = [(np.zeros_like(p), np.zeros_like(g)) for p, g in self._params()]
        # ↓ 清空历史。
        self.loss_history = []
        # ↓ 训练轮。
        for _ in range(epochs):
            # ↓ 打乱。
            order = rng.permutation(len(X))
            # ↓ 轮损失。
            epoch_loss = 0.0
            # ↓ 小批量。
            for start in range(0, len(X), batch_size):
                # ↓ 批索引。
                batch = order[start:start + batch_size]
                # ↓ 批输入。
                Xb = X[batch]
                # ↓ 批标签。
                yb = y[batch]
                # ↓ 前向。
                logits = self.forward(Xb)
                # ↓ softmax。
                probs = np.exp(logits - logits.max(axis=1, keepdims=True))
                # ↓ 归一化。
                probs = probs / np.maximum(probs.sum(axis=1, keepdims=True), 1e-12)
                # ↓ 损失。
                loss = -np.mean(np.log(np.maximum(probs[np.arange(len(yb)), yb], 1e-12)))
                # ↓ 累加。
                epoch_loss += loss * len(batch)
                # ↓ 输出梯度。
                dlogits = probs.copy()
                # ↓ 正确类减 1。
                dlogits[np.arange(len(yb)), yb] -= 1.0
                # ↓ 平均。
                dlogits /= len(batch)
                # ↓ 反向。
                self.backward(dlogits)
                # ↓ 更新参数。
                for i, (param, grad) in enumerate(self._params()):
                    # ↓ 动量。
                    vp, vg = velocities[i]
                    # ↓ 速度更新。
                    vp *= 0.9
                    vp -= lr * grad
                    # ↓ 参数更新。
                    param += vp
                    # ↓ 保存（数组原地修改，引用仍然有效）。
                    velocities[i] = (vp, vg)
            # ↓ 记录平均损失。
            self.loss_history.append(float(epoch_loss / len(X)))
        # ↓ 返回。
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """返回类别概率。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 自动归一化。
        if X.max() > 1.0001:
            X = X / 255.0
        # ↓ 前向。
        logits = self.forward(X)
        # ↓ softmax。
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        # ↓ 归一化。
        return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """返回预测类别下标。"""
        # ↓ 概率最大者。
        return np.argmax(self.predict_proba(X), axis=1)

    def save(self, path: str) -> None:
        """把权重保存成 npz 文件，打包进 EXE 的 models 目录。"""
        # ↓ 用关键字参数保存每层参数。
        np.savez_compressed(
            path,
            conv1_W=self.conv1.W, conv1_b=self.conv1.b,
            conv2_W=self.conv2.W, conv2_b=self.conv2.b,
            fc_W=self.fc.W, fc_b=self.fc.b,
            in_shape=np.array(self.in_shape), n_classes=np.array(self.n_classes),
        )

    def load(self, path: str) -> "SmallCNN":
        """从 npz 加载权重。"""
        # ↓ 读取文件。
        data = np.load(path)
        # ↓ 逐层恢复。
        self.conv1.W = data["conv1_W"].copy()
        # ↓ 偏置。
        self.conv1.b = data["conv1_b"].copy()
        # ↓ 第二层权重。
        self.conv2.W = data["conv2_W"].copy()
        # ↓ 偏置。
        self.conv2.b = data["conv2_b"].copy()
        # ↓ 全连接权重。
        self.fc.W = data["fc_W"].copy()
        # ↓ 偏置。
        self.fc.b = data["fc_b"].copy()
        # ↓ 返回。
        return self


class ResidualConvBlock:
    """残差卷积块：out = ReLU(Conv(ReLU(Conv(x))) + x)。

    知识点：跳跃连接让梯度可以直接回传，缓解深层网络的梯度消失，
    是 ResNet 的核心思想；要求输入输出通道数一致才能逐元素相加。
    """

    def __init__(self, channels: int, seed: int = 42):
        # ↓ 第一个 3×3 卷积，保持尺寸（pad=1）。
        self.conv1 = Conv2D(channels, channels, kernel=3, stride=1, pad=1, seed=seed)
        # ↓ 第二个 3×3 卷积。
        self.conv2 = Conv2D(channels, channels, kernel=3, stride=1, pad=1, seed=seed + 1)
        # ↓ 激活函数。
        self.relu1 = ReLU()
        # ↓ 激活函数。
        self.relu2 = ReLU()
        # ↓ 缓存，反向时使用。
        self.cache: dict = {}

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向：两段卷积后与输入相加，再过 ReLU。"""
        # ↓ 第一段。
        h = self.conv1.forward(x)
        # ↓ 激活。
        h = self.relu1.forward(h)
        # ↓ 第二段。
        h = self.conv2.forward(h)
        # ↓ 残差相加。
        h = h + x
        # ↓ 缓存相加后的结果（ReLU 反向需要）。
        self.cache["sum"] = h
        # ↓ 最终激活。
        return np.maximum(h, 0.0)

    def backward(self, dout: np.ndarray) -> np.ndarray:
        """反向：ReLU → 分流到 conv2 与跳跃连接。"""
        # ↓ ReLU 导数。
        dsum = dout * (self.cache["sum"] > 0)
        # ↓ conv2 反向。
        d = self.conv2.backward(dsum)
        # ↓ ReLU 反向。
        d = self.relu1.backward(d)
        # ↓ conv1 反向。
        dx = self.conv1.backward(d)
        # ↓ 跳跃连接梯度 + 卷积分支梯度。
        return dx + dsum


class SmallResNet:
    """小型残差网络：Stem 卷积 → 残差块 × N → 全局池化 → 全连接。

    用于演示“残差神经网络”在图像分类中的实际训练与推理。
    """

    def __init__(self, in_shape: tuple[int, int, int] = (1, 32, 32), n_classes: int = 3,
                 channels: int = 8, blocks: int = 2, seed: int = 42):
        # ↓ 输入形状。
        self.in_shape = in_shape
        # ↓ 类别数。
        self.n_classes = n_classes
        # ↓ 通道数。
        self.channels = channels
        # ↓ Stem：把输入映射到 channels 维。
        self.stem = Conv2D(in_shape[0], channels, kernel=3, stride=1, pad=1, seed=seed)
        # ↓ Stem 激活。
        self.relu = ReLU()
        # ↓ 残差块列表。
        self.blocks = [ResidualConvBlock(channels, seed=seed + 10 * i) for i in range(blocks)]
        # ↓ 全局平均池化不需要参数；展平后接分类头。
        self.fc = Dense(channels, n_classes, seed=seed + 99)
        # ↓ 损失历史。
        self.loss_history: list[float] = []

    def forward(self, x: np.ndarray) -> np.ndarray:
        """前向。"""
        # ↓ Stem。
        h = self.stem.forward(x)
        # ↓ 激活。
        h = self.relu.forward(h)
        # ↓ 依次通过残差块。
        for block in self.blocks:
            # ↓ 残差块内部已包含激活。
            h = block.forward(h)
        # ↓ 全局平均池化：对每个通道求均值，得到 (N, C)。
        pooled = h.mean(axis=(2, 3))
        # ↓ 分类头。
        return self.fc.forward(pooled)

    def _params(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """收集所有参数与梯度。"""
        # ↓ 列表。
        params = [(self.stem.W, self.stem.dW), (self.stem.b, self.stem.db), (self.fc.W, self.fc.dW),
                  (self.fc.b, self.fc.db)]
        # ↓ 残差块参数。
        for block in self.blocks:
            # ↓ conv1。
            params.extend([(block.conv1.W, block.conv1.dW), (block.conv1.b, block.conv1.db)])
            # ↓ conv2。
            params.extend([(block.conv2.W, block.conv2.dW), (block.conv2.b, block.conv2.db)])
        # ↓ 返回。
        return params

    def fit(self, X: np.ndarray, y: Sequence, epochs: int = 6, batch_size: int = 16, lr: float = 0.005,
            seed: int = 42) -> "SmallResNet":
        """训练残差网络（实现完整反向图，包括全局平均池化）。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(y, dtype=int)
        # ↓ 自动归一化。
        if X.max() > 1.0001:
            X = X / 255.0
        # ↓ 随机数。
        rng = np.random.default_rng(seed)
        # ↓ 动量。
        velocities = [np.zeros_like(p) for p, _ in self._params()]
        # ↓ 清空。
        self.loss_history = []
        # ↓ 轮次。
        for _ in range(epochs):
            # ↓ 打乱。
            order = rng.permutation(len(X))
            # ↓ 轮损失。
            epoch_loss = 0.0
            # ↓ 批。
            for start in range(0, len(X), batch_size):
                # ↓ 批索引。
                batch = order[start:start + batch_size]
                # ↓ 输入。
                Xb = X[batch]
                # ↓ 标签。
                yb = y[batch]
                # ↓ ---------- 前向并缓存中间结果 ----------
                # ↓ Stem。
                s = self.stem.forward(Xb)
                # ↓ 激活。
                s_act = self.relu.forward(s)
                # ↓ 残差块前向，记录每个块的输出。
                block_outputs = []
                # ↓ 当前张量。
                h = s_act
                # ↓ 逐块。
                for block in self.blocks:
                    # ↓ 前向。
                    h = block.forward(h)
                    # ↓ 记录。
                    block_outputs.append(h)
                # ↓ 全局平均池化。
                pooled = h.mean(axis=(2, 3))
                # ↓ 分类头。
                logits = self.fc.forward(pooled)
                # ↓ softmax。
                probs = np.exp(logits - logits.max(axis=1, keepdims=True))
                # ↓ 归一化。
                probs = probs / np.maximum(probs.sum(axis=1, keepdims=True), 1e-12)
                # ↓ 损失。
                loss = -np.mean(np.log(np.maximum(probs[np.arange(len(yb)), yb], 1e-12)))
                # ↓ 累加。
                epoch_loss += loss * len(batch)
                # ↓ ---------- 反向 ----------
                # ↓ 输出梯度。
                dlogits = probs.copy()
                # ↓ 正确类减 1。
                dlogits[np.arange(len(yb)), yb] -= 1.0
                # ↓ 平均。
                dlogits /= len(batch)
                # ↓ 分类头反向。
                dpooled = self.fc.backward(dlogits)
                # ↓ 全局平均池化反向：把梯度均分到 H×W 个位置。
                _, c, hh, ww = h.shape
                # ↓ 扩展维度。
                dh = np.repeat(dpooled[:, :, None, None], hh, axis=2)
                # ↓ 复制宽度。
                dh = np.repeat(dh, ww, axis=3)
                # ↓ 除以元素个数。
                dh /= (hh * ww)
                # ↓ 逐块反向（逆序）。
                for block in reversed(self.blocks):
                    # ↓ 反向。
                    dh = block.backward(dh)
                # ↓ ReLU 反向。
                ds = self.relu.backward(dh)
                # ↓ Stem 反向。
                self.stem.backward(ds)
                # ↓ 更新参数。
                for i, (param, grad) in enumerate(self._params()):
                    # ↓ 动量更新。
                    velocities[i] = 0.9 * velocities[i] - lr * grad
                    # ↓ 应用。
                    param += velocities[i]
            # ↓ 记录。
            self.loss_history.append(float(epoch_loss / len(X)))
        # ↓ 返回。
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """推理：返回概率。"""
        # ↓ 转数组。
        X = np.asarray(X, dtype=np.float64)
        # ↓ 归一化。
        if X.max() > 1.0001:
            X = X / 255.0
        # ↓ 前向。
        logits = self.forward(X)
        # ↓ softmax。
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        # ↓ 归一化。
        return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """返回类别下标。"""
        # ↓ 概率最大。
        return np.argmax(self.predict_proba(X), axis=1)

    def save(self, path: str) -> None:
        """保存权重。"""
        # ↓ 收集字典。
        payload = {"stem_W": self.stem.W, "stem_b": self.stem.b, "fc_W": self.fc.W, "fc_b": self.fc.b}
        # ↓ 逐块保存。
        for i, block in enumerate(self.blocks):
            # ↓ conv1。
            payload[f"b{i}_c1W"] = block.conv1.W
            # ↓ 偏置。
            payload[f"b{i}_c1b"] = block.conv1.b
            # ↓ conv2。
            payload[f"b{i}_c2W"] = block.conv2.W
            # ↓ 偏置。
            payload[f"b{i}_c2b"] = block.conv2.b
        # ↓ 写文件。
        np.savez_compressed(path, **payload)

    def load(self, path: str) -> "SmallResNet":
        """加载权重。"""
        # ↓ 读取。
        data = np.load(path)
        # ↓ Stem。
        self.stem.W = data["stem_W"].copy()
        # ↓ 偏置。
        self.stem.b = data["stem_b"].copy()
        # ↓ 分类头。
        self.fc.W = data["fc_W"].copy()
        # ↓ 偏置。
        self.fc.b = data["fc_b"].copy()
        # ↓ 逐块。
        for i, block in enumerate(self.blocks):
            # ↓ conv1。
            block.conv1.W = data[f"b{i}_c1W"].copy()
            # ↓ 偏置。
            block.conv1.b = data[f"b{i}_c1b"].copy()
            # ↓ conv2。
            block.conv2.W = data[f"b{i}_c2W"].copy()
            # ↓ 偏置。
            block.conv2.b = data[f"b{i}_c2b"].copy()
        # ↓ 返回。
        return self


def to_tensor(images: Sequence[np.ndarray], size: tuple[int, int] = (32, 32), channels: int = 1) -> np.ndarray:
    """把一组 PIL/NumPy 图像统一转换为 CNN 输入张量 (N,C,H,W)。

    依赖 Pillow；如果传入的已经是数组，则直接 resize（最近邻演示足够）。
    """
    # ↓ 延迟导入 Pillow，避免不涉及图像的项目加载它。
    from PIL import Image  # noqa: F401
    # ↓ 结果列表。
    out = []
    # ↓ 逐张处理。
    for item in images:
        # ↓ 如果是路径字符串，先打开。
        if isinstance(item, str):
            # ↓ 打开。
            img = Image.open(item)
        # ↓ 如果已经是 PIL 图像。
        elif hasattr(item, "convert"):
            # ↓ 直接使用。
            img = item
        else:
            # ↓ NumPy 数组转 PIL。
            img = Image.fromarray(np.asarray(item))
        # ↓ 转灰度或 RGB。
        img = img.convert("L" if channels == 1 else "RGB")
        # ↓ 缩放到目标尺寸。
        img = img.resize(size)
        # ↓ 转数组。
        arr = np.asarray(img, dtype=np.float64)
        # ↓ 灰度图补通道维。
        if channels == 1:
            arr = arr[None, :, :]
        # ↓ 否则转置为 (C,H,W)。
        else:
            arr = arr.transpose(2, 0, 1)
        # ↓ 追加。
        out.append(arr)
    # ↓ 堆叠。
    return np.stack(out)
