# -*- coding: utf-8 -*-
"""domain/engine.py —— “个性化习题生成器”的业务核心（算法 + 路由）。

项目的 AI 定位（对应《人工智能导论》课程要求）：
- 项目反应理论（IRT，2PL 模型）：每道题有区分度 a 与难度 b，
  P(答对 | θ) = 1 / (1 + exp(-a(θ - b)))，用学生的能力 θ 描述水平；
- 计算机自适应测验（CAT）：按 Fisher 信息量 I(θ) = a²P(1-P) 选题，答对 θ 上升、答错 θ 下降，
  下一题自动变难或变易，实现“在恰好合适的难度上出题”；
- 知识追踪（EMA）：按知识点维护掌握度，答对向 1 靠近、答错向 0 靠近；
- SM-2 间隔重复：根据作答质量更新间隔 interval、易度因子 ease、重复次数 reps，算出下次复习日期；
- 模板参数化题目生成：题目由模板 + 随机参数生成（数值题随机取数），保证同一知识点有大量变体；
- 决策规则：题型轮转 + 信息量最大 + 目标正确率惩罚，构成可解释的选题策略。

设计原则：
1. 全离线：题目、判分、解析都在本机完成，不调用外部服务；
2. 可解释：每个结果都给出 θ 变化、P 值、信息量与掌握度，界面能看到“为什么出这道题”；
3. 中英双语：题干、选项、解析、提示都成对给出 *_en / *_zh。

文件结构：
一、章节与知识点 → 二、题目模板（30 个）→ 三、IRT / 知识追踪 / SM-2 算法
→ 四、会话与选题 → 五、路由。
"""

# ---------------------------------------------------------------------------
# 标准库与公共库导入
# ---------------------------------------------------------------------------
import math  # 指数、对数：IRT 逻辑函数与信息量
import random  # 固定种子生成题目参数，保证可复现
import re  # 正则：判分时归一化文本与匹配等价写法
import threading  # 会话表需要加锁，Flask 是多线程处理请求的
import uuid  # 生成会话 id
from datetime import datetime, timedelta  # SM-2 需要计算“下次复习日期”
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求/响应

from core.mini_ai import mean  # 复用均值（统计章节平均水平）

# 蓝图对象：core/server.py 挂在 /api 前缀下 → 真实路径 /api/engine/...
bp = Blueprint("exercise_generator_engine", __name__)

# ---------------------------------------------------------------------------
# 一、章节与知识点
# ---------------------------------------------------------------------------
CHAPTERS = {  # 章节字典：id → 元信息
    "nn_basics": {  # 神经网络基础
        "en": "Neural network basics", "zh": "神经网络基础",  # 名称
        "desc_en": "Activations, layers, loss functions and the bias-variance trade-off.",  # 英文说明
        "desc_zh": "激活函数、层与参数、损失函数，以及偏差-方差权衡。",  # 中文说明
        "topics": [  # 知识点
            {"id": "activation", "en": "Activation functions", "zh": "激活函数"},  # 激活
            {"id": "layers", "en": "Layer shapes & parameters", "zh": "层的形状与参数量"},  # 层
            {"id": "training", "en": "Training & overfitting", "zh": "训练与过拟合"},  # 训练
        ],
    },
    "cnn": {  # 卷积网络
        "en": "Convolutional networks", "zh": "卷积神经网络",
        "desc_en": "Convolution, pooling, receptive fields and parameter sharing.",
        "desc_zh": "卷积、池化、感受野与参数共享。",
        "topics": [
            {"id": "conv", "en": "Convolution mechanics", "zh": "卷积计算"},
            {"id": "pooling", "en": "Pooling & downsampling", "zh": "池化与降采样"},
            {"id": "shapes", "en": "Feature-map shapes", "zh": "特征图尺寸"},
        ],
    },
    "rnn": {  # 循环网络
        "en": "Recurrent networks", "zh": "循环神经网络",
        "desc_en": "Hidden states, backpropagation through time and gated cells.",
        "desc_zh": "隐藏状态、时间反向传播与门控单元。",
        "topics": [
            {"id": "state", "en": "Hidden state", "zh": "隐藏状态"},
            {"id": "gradient", "en": "Vanishing gradients", "zh": "梯度消失"},
            {"id": "gates", "en": "LSTM / GRU gates", "zh": "LSTM / GRU 门控"},
        ],
    },
    "transformer": {  # Transformer
        "en": "Transformers", "zh": "Transformer",
        "desc_en": "Self-attention, scaling, multi-head projection and positional encoding.",
        "desc_zh": "自注意力、缩放、多头投影与位置编码。",
        "topics": [
            {"id": "attention", "en": "Scaled dot-product attention", "zh": "缩放点积注意力"},
            {"id": "heads", "en": "Multi-head attention", "zh": "多头注意力"},
            {"id": "position", "en": "Positional encoding", "zh": "位置编码"},
        ],
    },
    "rl": {  # 强化学习
        "en": "Reinforcement learning", "zh": "强化学习",
        "desc_en": "Returns, discounting, Q-learning and exploration strategies.",
        "desc_zh": "回报、折扣、Q 学习与探索策略。",
        "topics": [
            {"id": "return", "en": "Return & discount", "zh": "回报与折扣"},
            {"id": "qlearning", "en": "Q-learning update", "zh": "Q 学习更新"},
            {"id": "explore", "en": "Exploration vs exploitation", "zh": "探索与利用"},
        ],
    },
}  # 章节结束

# 题型：三种，值为 (英文名, 中文名, 满分, 区分度基准)。
QUESTION_TYPES = {  # 题型字典
    "mcq": ("Multiple choice", "选择题", 1, 1.15),  # 选择题：区分度中等
    "fill": ("Fill in the blank", "填空题", 1, 1.45),  # 填空题：需要计算，区分度略高
    "coding": ("Coding", "编程题", 2, 1.85),  # 编程题：最难，区分度最高
}  # 结束


# ---------------------------------------------------------------------------
# 二、题目模板
# 每个模板是一个函数：输入 random.Random，输出题干、选项、答案与解析（双语）。
# 这样同一个知识点可以生成大量参数不同的变体，而不是背固定的几道题。
# ---------------------------------------------------------------------------
def _mcq(stem_en, stem_zh, opts_en, opts_zh, answer, explain_en, explain_zh):  # 组装选择题
    """把四元组拼成统一的题目字典；answer 是正确选项下标。"""
    return {  # 返回题目
        "stem_en": stem_en, "stem_zh": stem_zh,  # 题干
        "options_en": opts_en, "options_zh": opts_zh,  # 选项（英/中）
        "answer": answer,  # 正确下标
        "kind": "index",  # 判分方式：下标比较
        "expected_en": opts_en[answer], "expected_zh": opts_zh[answer],  # 正确答案展示
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解析
    }  # 结束


def _numeric(stem_en, stem_zh, value, explain_en, explain_zh, unit=""):  # 组装数值填空
    """数值题：判分时允许 1e-6 的相对误差，避免浮点误差误判。"""
    return {  # 返回题目
        "stem_en": stem_en, "stem_zh": stem_zh,  # 题干
        "answer": float(value),  # 标准答案（浮点）
        "kind": "number",  # 判分方式：数值比较
        "unit": unit,  # 单位（展示用）
        "expected_en": ("%g" % value) + ((" " + unit) if unit else ""),  # 答案展示
        "expected_zh": ("%g" % value) + ((" " + unit) if unit else ""),  # 答案展示
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解析
    }  # 结束


def _code(stem_en, stem_zh, sample, patterns, explain_en, explain_zh):  # 组装编程题
    """编程题：用正则匹配若干种等价写法，判分宽松但可解释。"""
    return {  # 返回题目
        "stem_en": stem_en, "stem_zh": stem_zh,  # 题干
        "answer": sample,  # 参考答案
        "kind": "text",  # 判分方式：文本匹配
        "patterns": patterns,  # 等价写法正则
        "expected_en": sample, "expected_zh": sample,  # 答案展示
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解析
    }  # 结束


# ---------------------------------- 神经网络基础
def _gen_activation_range(rnd):  # 激活函数取值范围
    """随机挑一个激活函数，问它的输出范围；选项固定，正确答案随函数变化。"""
    name = rnd.choice(["sigmoid", "tanh", "ReLU"])  # 随机激活函数
    ranges = {  # 函数 → 正确范围下标
        "sigmoid": 1, "tanh": 2, "ReLU": 3,  # 对应下面的选项顺序
    }
    opts_en = ["(-inf, +inf)", "(0, 1)", "[-1, 1]", "[0, +inf)"]  # 四个选项（英）
    opts_zh = ["(-∞, +∞)", "(0, 1)", "[-1, 1]", "[0, +∞)"]  # 四个选项（中）
    return _mcq(  # 组装选择题
        "What is the output range of the %s activation?" % name,  # 英文题干
        "%s 激活函数的输出范围是什么？" % name,  # 中文题干
        opts_en, opts_zh, ranges[name],  # 选项与答案
        "sigmoid squashes to (0,1), tanh to [-1,1], ReLU keeps non-negative values.",  # 英文解析
        "sigmoid 压缩到 (0,1)，tanh 压缩到 [-1,1]，ReLU 保留非负部分。")  # 中文解析


def _gen_why_nonlinear(rnd):  # 为什么需要非线性
    """考察“线性层堆叠仍是线性”这一核心事实。"""
    opts_en = ["To speed up the forward pass", "To keep the loss convex",  # 选项（英）
               "So that stacked layers can represent non-linear functions", "To reduce the parameter count"]
    opts_zh = ["为了加快前向计算", "为了让损失保持凸性",  # 选项（中）
               "为了让多层堆叠能表达非线性函数", "为了减少参数量"]
    return _mcq("Why does a deep network need non-linear activation functions?",  # 英文题干
                "深度网络为什么需要非线性激活函数？", opts_en, opts_zh, 2,  # 中文题干与答案
                "Without non-linearity, any stack of linear layers collapses into a single linear map.",  # 英文解析
                "没有非线性，任意多层线性变换都等价于一个线性变换。")  # 中文解析


def _gen_overfit(rnd):  # 过拟合的典型表现
    """考察训练集与验证集指标的分离。"""
    opts_en = ["Training loss and validation loss both fall",  # 选项（英）
               "Training loss falls while validation loss rises",  # 正确项
               "Both losses stay flat", "The learning rate becomes zero"]
    opts_zh = ["训练损失与验证损失同时下降", "训练损失下降而验证损失上升",  # 选项（中）
               "两者都不再变化", "学习率自动变成 0"]
    return _mcq("Which pattern is the clearest sign of overfitting?",  # 英文题干
                "哪种现象最明确地说明发生了过拟合？", opts_en, opts_zh, 1,  # 中文题干与答案
                "Memorising the training set lowers training loss while held-out loss grows.",  # 英文解析
                "模型在“背”训练集：训练损失降低，但留出集损失上升。")  # 中文解析


def _gen_dense_params(rnd):  # 全连接层参数量
    """随机取输入/输出维度，计算 weights + bias 的总参数量。"""
    n_in = rnd.choice([16, 32, 64, 128, 256])  # 输入维度
    n_out = rnd.choice([8, 16, 32, 64])  # 输出维度
    total = n_in * n_out + n_out  # 参数量（含偏置）
    return _numeric(
        "A fully connected layer maps %d inputs to %d outputs and uses a bias. How many trainable parameters does it have?" % (
            n_in, n_out),  # 英文题干
        "一个全连接层把 %d 维输入映射到 %d 维输出，并带偏置项。它有多少个可训练参数？" % (n_in, n_out),  # 中文题干
        total,  # 答案
        "%d x %d weights plus %d bias terms = %d." % (n_in, n_out, n_out, total),  # 英文解析
        "%d×%d 个权重加上 %d 个偏置 = %d。" % (n_in, n_out, n_out, total))  # 中文解析


def _gen_mlp_params(rnd):  # 两层 MLP 参数量
    """两个全连接层串联：参数量 = n0·n1+n1 + n1·n2+n2。"""
    n0 = rnd.choice([8, 16, 32])  # 输入
    n1 = rnd.choice([16, 32, 64])  # 隐藏层
    n2 = rnd.choice([1, 4, 10])  # 输出
    total = n0 * n1 + n1 + n1 * n2 + n2  # 总参数
    return _numeric(
        "A two-layer MLP has input size %d, hidden size %d and output size %d, all layers with bias. Total parameters?" % (
            n0, n1, n2),  # 英文
        "两层 MLP 输入 %d 维、隐藏层 %d 维、输出 %d 维，每层都带偏置。总参数量是多少？" % (n0, n1, n2),  # 中文
        total,  # 答案
        "(%d*%d+%d) + (%d*%d+%d) = %d." % (n0, n1, n1, n1, n2, n2, total),  # 英文解析
        "(%d×%d+%d) + (%d×%d+%d) = %d。" % (n0, n1, n1, n1, n2, n2, total))  # 中文解析


def _gen_relu_code(rnd):  # 编程：实现 ReLU
    """检查学生是否会用 max(0, x) 或条件判断实现 ReLU。"""
    return _code("Write a Python expression (not a whole function) that returns the ReLU of a variable `x`.",
                 "用一条 Python 表达式（不是完整函数）返回变量 `x` 的 ReLU 值。",
                 "max(0, x)",
                 [r"max\(\s*0\s*,\s*x\s*\)", r"0\s+if\s+x\s*<\s*0\s+else\s+x", r"x\s+if\s+x\s*>\s*0\s+else\s+0"],
                 "ReLU(x) = max(0, x), so a single max() call is enough.",
                 "ReLU(x) = max(0, x)，一个 max() 调用即可。")


def _gen_neuron_params(rnd):  # 单个神经元的参数量（简单题）
    """y = w·x + b：n 个输入对应 n 个权重 + 1 个偏置。"""
    n = rnd.choice([3, 8, 16, 32])  # 输入个数
    return _numeric("A single neuron computes y = w·x + b over %d inputs. How many parameters does it have?" % n,
                    "单个神经元计算 y = w·x + b，输入有 %d 个。它有多少个参数？" % n,
                    n + 1,
                    "%d weights plus 1 bias = %d." % (n, n + 1),
                    "%d 个权重加 1 个偏置 = %d。" % (n, n + 1))


def _gen_neuron_code(rnd):  # 编程：线性神经元
    """检查 dot(w, x) + b 这一最基础的表达式。"""
    return _code(
        "Given a weight list `w`, an input list `x` and a bias `b`, write the Python expression for one linear neuron using the helper `dot(a, b)`.",
        "给定权重列表 `w`、输入列表 `x` 与偏置 `b`，用辅助函数 `dot(a, b)` 写出一条线性神经元的表达式。",
        "dot(w, x) + b",
        [r"dot\(\s*w\s*,\s*x\s*\)\s*\+\s*b", r"b\s*\+\s*dot\(\s*w\s*,\s*x\s*\)"],
        "A linear neuron is the dot product of weights and inputs plus the bias.",
        "线性神经元就是权重与输入的点积再加上偏置。")


# ---------------------------------- 卷积网络
def _gen_conv_purpose(rnd):  # 卷积的核心优势
    """考察局部连接 + 参数共享。"""
    opts_en = ["It makes the network deeper", "It shares weights across positions and uses local receptive fields",
               # 选项（英）
               "It removes the need for activations", "It guarantees convex loss"]
    opts_zh = ["它让网络更深", "它在不同位置共享权重并使用局部感受野",  # 选项（中）
               "它不再需要激活函数", "它保证损失是凸的"]
    return _mcq("What is the main inductive bias introduced by a convolution layer?",  # 英文题干
                "卷积层引入的主要归纳偏置是什么？", opts_en, opts_zh, 1,  # 中文题干与答案
                "A kernel reuses the same weights at every position, which encodes translation equivariance.",  # 英文解析
                "同一个卷积核在每个位置复用权重，从而编码平移等变性。")  # 中文解析


def _gen_pooling(rnd):  # 池化的作用
    """考察下采样与平移鲁棒性。"""
    opts_en = ["It increases the number of channels", "It reduces spatial size and adds small-shift robustness",
               # 选项（英）
               "It increases the parameter count", "It replaces the loss function"]
    opts_zh = ["它增加通道数", "它缩小空间尺寸并带来一定平移鲁棒性",  # 选项（中）
               "它增加参数量", "它替代了损失函数"]
    return _mcq("What does a 2x2 max-pooling layer do to a feature map?",  # 英文题干
                "2×2 最大池化层对特征图做了什么？", opts_en, opts_zh, 1,  # 中文题干与答案
                "Pooling halves both spatial dimensions and keeps the strongest response in each window.",
                "池化把空间尺寸减半，并保留每个窗口内最强的响应。")


def _gen_conv_shape(rnd):  # 卷积输出尺寸（概念题）
    """考察 (H-K+2P)/S+1 这一公式的定性理解。"""
    opts_en = ["It stays the same for any kernel", "It shrinks when the kernel grows with stride 1",  # 选项（英）
               "It always doubles", "It depends only on the batch size"]
    opts_zh = ["无论卷积核多大都不变", "步长为 1 时，卷积核越大输出越小",  # 选项（中）
               "总是翻倍", "只取决于 batch 大小"]
    return _mcq("With stride 1 and no padding, what happens to the output size as the kernel size grows?",
                "步长为 1、无填充时，卷积核变大后输出尺寸如何变化？", opts_en, opts_zh, 1,
                "Output = floor((H - K)/S) + 1, so a larger K means a smaller output.",
                "输出 = floor((H - K)/S) + 1，K 越大输出越小。")


def _gen_conv_kernel_weights(rnd):  # 单个卷积核的权重数（简单题）
    """K×K×Cin：一个卷积核在所有输入通道上的权重数（不含偏置）。"""
    k = rnd.choice([3, 5])  # 卷积核边长
    cin = rnd.choice([1, 3, 8, 16])  # 输入通道
    return _numeric(
        "A %dx%d convolution kernel covers all %d input channels. How many weights does one kernel have (no bias)?" % (
            k, k, cin),
        "%d×%d 的卷积核覆盖 %d 个输入通道，单个卷积核有多少个权重（不含偏置）？" % (k, k, cin),
        k * k * cin,
        "%d*%d*%d = %d weights per kernel." % (k, k, cin, k * k * cin),
        "%d×%d×%d = %d 个权重。" % (k, k, cin, k * k * cin))


def _gen_conv_out_num(rnd):  # 卷积输出尺寸（计算题）
    """随机取 H/W/K/S/P，计算输出边长。"""
    h = rnd.choice([28, 32, 64, 96])  # 输入边长
    k = rnd.choice([3, 5, 7])  # 卷积核
    s = rnd.choice([1, 2])  # 步长
    p = (k - 1) // 2 if rnd.random() < 0.5 else 0  # 一半概率使用 same 填充
    out = (h - k + 2 * p) // s + 1  # 输出边长
    return _numeric(
        "A %dx%d input passes through a %dx%d convolution with stride %d and padding %d. What is the output side length?" % (
            h, h, k, k, s, p),
        "%d×%d 的输入经过 %d×%d 卷积，步长 %d、填充 %d，输出边长为多少？" % (h, h, k, k, s, p),
        out,
        "floor((%d - %d + 2*%d)/%d) + 1 = %d." % (h, k, p, s, out),
        "floor((%d - %d + 2×%d)/%d) + 1 = %d。" % (h, k, p, s, out))


def _gen_conv_params(rnd):  # 卷积层参数量
    """参数量 = K·K·Cin·Cout + Cout（含偏置）。"""
    k = rnd.choice([3, 5])  # 卷积核
    cin = rnd.choice([1, 3, 16, 32])  # 输入通道
    cout = rnd.choice([16, 32, 64])  # 输出通道
    total = k * k * cin * cout + cout  # 总参数
    return _numeric(
        "How many parameters does a %dx%d convolution with %d input and %d output channels have (bias included)?" % (
            k, k, cin, cout),
        "%d×%d 卷积，输入 %d 通道、输出 %d 通道，含偏置时参数量是多少？" % (k, k, cin, cout),
        total,
        "%d*%d*%d*%d + %d = %d." % (k, k, cin, cout, cout, total),
        "%d×%d×%d×%d + %d = %d。" % (k, k, cin, cout, cout, total))


def _gen_pool_code(rnd):  # 编程：2×2 最大池化
    """要求学生用列表推导写出一行池化，检查对窗口取最大的理解。"""
    return _code("Given a 2x2 nested list `m`, write a Python expression that returns the maximum of the four values.",
                 "给定 2×2 的嵌套列表 `m`，用一条 Python 表达式返回四个元素中的最大值。",
                 "max(m[0][0], m[0][1], m[1][0], m[1][1])",
                 [r"max\(\s*m\[0\]\[0\]\s*,\s*m\[0\]\[1\]\s*,\s*m\[1\]\[0\]\s*,\s*m\[1\]\[1\]\s*\)",
                  r"max\(\s*\[\s*m\[i\]\[j\].*for", r"max\(\s*max\(\s*m\[0\]\s*\)\s*,\s*max\(\s*m\[1\]\s*\)\s*\)"],
                 "Max pooling keeps the largest activation inside each window.",
                 "最大池化保留窗口内最大的激活值。")


# ---------------------------------- 循环网络
def _gen_rnn_vanishing(rnd):  # 梯度消失原因
    """考察连乘导致的梯度衰减。"""
    opts_en = ["Because the loss is not differentiable",
               "Because gradients are multiplied by the same recurrent matrix many times",  # 选项
               "Because the learning rate is too small", "Because the input is one-hot"]
    opts_zh = ["因为损失不可导", "因为梯度要反复乘以同一个循环权重矩阵", "因为学习率太小", "因为输入是 one-hot"]
    return _mcq("What is the main cause of vanishing gradients in a vanilla RNN?",
                "朴素 RNN 中梯度消失的主要原因是？", opts_en, opts_zh, 1,
                "Backpropagation through time multiplies the recurrent Jacobian at every step; its norm shrinks or explodes.",
                "沿时间反向传播时每一步都乘同一个循环雅可比矩阵，其范数会衰减或爆炸。")


def _gen_lstm_gate(rnd):  # LSTM 门控
    """考察遗忘门/输入门/输出门的分工。"""
    opts_en = ["Forget gate decides what to erase from the cell state", "Forget gate computes the loss",  # 选项
               "Forget gate resets the weights", "Forget gate performs pooling"]
    opts_zh = ["遗忘门决定从细胞状态中丢弃什么", "遗忘门负责计算损失", "遗忘门重置权重", "遗忘门执行池化"]
    return _mcq("What does the forget gate of an LSTM control?",
                "LSTM 的遗忘门控制什么？", opts_en, opts_zh, 0,
                "The forget gate outputs a value in (0,1) per cell and multiplies the previous cell state.",
                "遗忘门对每个细胞输出 (0,1) 的系数，并与上一时刻的细胞状态相乘。")


def _gen_rnn_state(rnd):  # 隐藏状态的含义
    """考察 h_t 是对历史的压缩表示。"""
    opts_en = ["It stores the raw input sequence", "It is a learned summary of the past used to predict the next step",
               # 选项
               "It is the loss value", "It is a copy of the output"]
    opts_zh = ["它保存原始输入序列", "它是对历史的可学习摘要，用于预测下一步", "它是损失值", "它是输出的副本"]
    return _mcq("What does the hidden state h_t of an RNN represent?",
                "RNN 的隐藏状态 h_t 表示什么？", opts_en, opts_zh, 1,
                "h_t is updated from h_{t-1} and x_t, so it compresses everything seen so far.",
                "h_t 由 h_{t-1} 与 x_t 更新而来，压缩了到当前为止的全部历史。")


def _gen_rnn_params(rnd):  # RNN 单元参数量    """参数量 = h·x + h·h + h（含偏置）。"""
    x = rnd.choice([8, 16, 32, 64])  # 输入维度
    h = rnd.choice([8, 16, 32, 64])  # 隐藏维度
    total = h * x + h * h + h  # 总参数
    return _numeric(
        "A vanilla RNN cell has input size %d and hidden size %d, with bias. How many parameters does one cell have?" % (
            x, h),
        "一个朴素 RNN 单元输入维度 %d、隐藏维度 %d，带偏置。它有多少参数？" % (x, h),
        total,
        "h*x + h*h + h = %d*%d + %d*%d + %d = %d." % (h, x, h, h, h, total),
        "h×x + h×h + h = %d×%d + %d×%d + %d = %d。" % (h, x, h, h, h, total))


def _gen_bptt_memory(rnd):  # BPTT 计算图规模
    """unrolled graph 的节点数 ≈ 时间步 × 每步节点数，考察长序列的显存代价。"""
    steps = rnd.choice([50, 100, 200])  # 时间步
    per_step = rnd.choice([4, 6, 8])  # 每步节点
    total = steps * per_step  # 节点总数
    return _numeric(
        "Backpropagation through time unrolls an RNN over %d steps with %d nodes per step. How many nodes are in the unrolled graph?" % (
            steps, per_step),
        "时间反向传播把 RNN 展开 %d 步，每步 %d 个节点，展开后的计算图共有多少节点？" % (steps, per_step),
        total,
        "%d * %d = %d nodes, which is why long sequences need much more memory." % (steps, per_step, total),
        "%d×%d = %d 个节点，这正是长序列显存开销大的原因。" % (steps, per_step, total))


def _gen_rnn_step_code(rnd):  # 编程：一个 RNN 步
    """检查 tanh(Wx + Uh + b) 这一基本更新式。"""
    return _code(
        "Write the Python expression that evaluates one RNN step, given matrices `W`, `U`, `x`, `h` and bias `b` using a helper `dot(A, v)`.",
        "给定矩阵 `W`、`U`、向量 `x`、`h` 与偏置 `b`，用辅助函数 `dot(A, v)` 写出一条计算 RNN 单步的表达式。",
        "tanh(dot(W, x) + dot(U, h) + b)",
        [r"tanh\(\s*dot\(\s*W\s*,\s*x\s*\)\s*\+\s*dot\(\s*U\s*,\s*h\s*\)\s*\+\s*b\s*\)",
         r"tanh\(\s*dot\(\s*U\s*,\s*h\s*\)\s*\+\s*dot\(\s*W\s*,\s*x\s*\)\s*\+\s*b\s*\)"],
        "The new state is tanh of the input projection plus the recurrent projection plus bias.",
        "新状态等于输入投影 + 循环投影 + 偏置后取 tanh。")


# ---------------------------------- Transformer
def _gen_scale_factor(rnd):  # 缩放因子
    """考察 1/sqrt(d_k) 的作用。"""
    opts_en = ["To keep the dot products from growing with d_k", "To normalise the input tokens",  # 选项
               "To add non-linearity", "To reduce the number of heads"]
    opts_zh = ["避免点积随 d_k 增大而过大", "为了归一化输入词元", "为了增加非线性", "为了减少头数"]
    return _mcq("Why is the dot-product attention divided by sqrt(d_k)?",
                "点积注意力为什么要除以 sqrt(d_k)？", opts_en, opts_zh, 0,
                "Dot products of independent zero-mean vectors have variance d_k, so scaling keeps logits in a stable range.",
                "独立零均值向量的点积方差为 d_k，缩放后 logits 保持在稳定范围，softmax 不会饱和。")


def _gen_multihead(rnd):  # 多头注意力的作用
    """考察不同子空间。"""
    opts_en = ["It lets each head attend to a different representation subspace",
               "It removes the need for positional encoding",  # 选项
               "It reduces parameters", "It makes attention non-differentiable"]
    opts_zh = ["让每个头关注不同的表示子空间", "它不再需要位置编码", "它减少参数量", "它让注意力不可导"]
    return _mcq("What is the benefit of multi-head attention over a single head?",
                "多头注意力相对单头注意力的好处是什么？", opts_en, opts_zh, 0,
                "Each head has its own projection, so the model can attend to several relations in parallel.",
                "每个头有独立的投影，模型可以并行关注多种关系。")


def _gen_positional(rnd):  # 位置编码的必要性
    """考察自注意力对顺序不敏感。"""
    opts_en = ["Because attention has no notion of order by itself", "Because the vocabulary is too large",  # 选项
               "Because softmax is not normalised", "Because the model is too deep"]
    opts_zh = ["因为注意力本身没有顺序概念", "因为词表太大", "因为 softmax 没有归一化", "因为模型太深"]
    return _mcq("Why does a Transformer need positional encodings?",
                "Transformer 为什么需要位置编码？", opts_en, opts_zh, 0,
                "Self-attention is permutation equivariant, so order information must be injected explicitly.",
                "自注意力对排列等变，必须显式注入顺序信息。")


def _gen_attention_matrix(rnd):  # 注意力矩阵规模
    """n 个词元 → n×n 注意力矩阵。"""
    n = rnd.choice([8, 16, 32, 64, 128])  # 词元数
    return _numeric(
        "A sequence of %d tokens is processed by one attention head. How many entries does its attention score matrix have (excluding batch and heads)?" % n,
        "一个长度为 %d 的词元序列经过单个注意力头，其注意力分数矩阵（不计 batch 与头数）有多少个元素？" % n,
        n * n,
        "%d x %d = %d scores; this quadratic cost is why long context is expensive." % (n, n, n * n),
        "%d×%d = %d 个分数，这解释了长上下文的平方级开销。" % (n, n, n * n))


def _gen_qkv_params(rnd):  # QKV 投影参数量
    """三个 d×d 投影矩阵（不含偏置）→ 3·d·d。"""
    d = rnd.choice([64, 128, 256, 512])  # 隐藏维度
    total = 3 * d * d  # 参数量
    return _numeric(
        "A single attention head projects to Q, K and V with three %dx%d matrices (no bias). How many parameters is that?" % (
            d, d),
        "单个注意力头用三个 %d×%d 矩阵生成 Q、K、V（不计偏置），参数量是多少？" % (d, d),
        total,
        "3 * %d * %d = %d." % (d, d, total),
        "3×%d×%d = %d。" % (d, d, total))


def _gen_heads_count(rnd):  # 头数计算（简单题）
    """d_model / d_k = 头数。"""
    heads = rnd.choice([2, 4, 8, 16])  # 头数
    dk = rnd.choice([32, 64, 128])  # 每头维度
    dmodel = heads * dk  # 模型维度
    return _numeric(
        "A Transformer has model dimension %d and each attention head uses dimension %d. How many heads does it have?" % (
            dmodel, dk),
        "Transformer 的模型维度为 %d，每个注意力头的维度为 %d，共有多少个头？" % (dmodel, dk),
        heads,
        "%d / %d = %d heads." % (dmodel, dk, heads),
        "%d ÷ %d = %d 个头。" % (dmodel, dk, heads))


def _gen_attention_code(rnd):  # 编程：缩放点积
    """检查 dot(Q,K)/sqrt(d) 的写法。"""
    return _code(
        "Given lists `q` and `k` of equal length and a helper `dot(a, b)`, write the Python expression for the scaled score with scale `math.sqrt(len(q))`.",
        "给定等长列表 `q`、`k` 与辅助函数 `dot(a, b)`，写出使用 `math.sqrt(len(q))` 缩放的注意力分数表达式。",
        "dot(q, k) / math.sqrt(len(q))",
        [r"dot\(\s*q\s*,\s*k\s*\)\s*/\s*math\.sqrt\(\s*len\(\s*q\s*\)\s*\)",
         r"dot\(\s*q\s*,\s*k\s*\)\s*/\s*\(\s*len\(\s*q\s*\)\s*\*\*\s*0\.5\s*\)"],
        "Scaled dot-product attention divides by sqrt(d_k) to keep the logits well conditioned.",
        "缩放点积注意力除以 sqrt(d_k)，让 logits 数值条件更好。")


# ---------------------------------- 强化学习
def _gen_explore(rnd):  # 探索与利用
    """考察 epsilon-greedy 的含义。"""
    opts_en = ["Always pick the greedy action", "With probability epsilon pick a random action, otherwise the best one",
               # 选项
               "Always pick a random action", "Update the reward function"]
    opts_zh = ["总是选当前最优动作", "以 epsilon 的概率随机探索，否则选最优动作", "总是随机动作", "更新奖励函数"]
    return _mcq("What does an epsilon-greedy policy do?",
                "epsilon-greedy 策略的行为是什么？", opts_en, opts_zh, 1,
                "With probability epsilon it explores uniformly; with 1-epsilon it exploits the current estimate.",
                "以 epsilon 的概率均匀探索，以 1-epsilon 的概率利用当前估计。")


def _gen_qlearning(rnd):  # Q 学习的目标
    """考察自举目标 r + γ·max Q(s',·)。"""
    opts_en = ["r + gamma * max_a' Q(s', a')", "r + gamma * min_a' Q(s', a')", "r - gamma * Q(s, a)", "gamma * r"]  # 选项
    opts_zh = ["r + γ × max_a' Q(s', a')", "r + γ × min_a' Q(s', a')", "r − γ × Q(s, a)", "γ × r"]
    return _mcq("Which target does tabular Q-learning regress towards?",
                "表格型 Q 学习回归的目标是什么？", opts_en, opts_zh, 0,
                "The bootstrap target uses the best next-state value because the update is off-policy.",
                "自举目标取下一状态的最大价值，因为该更新是离策略的。")


def _gen_discount(rnd):  # 折扣因子的作用
    """考察 γ 控制视野。"""
    opts_en = ["It controls how far into the future the agent cares", "It sets the learning rate",  # 选项
               "It normalises rewards", "It selects actions"]
    opts_zh = ["它控制智能体关注多远的未来", "它设置学习率", "它归一化奖励", "它选择动作"]
    return _mcq("What does the discount factor gamma control?",
                "折扣因子 γ 控制什么？", opts_en, opts_zh, 0,
                "gamma close to 1 means long-horizon credit assignment; close to 0 means myopic behaviour.",
                "γ 接近 1 表示长视野信用分配，接近 0 则行为短视。")


def _gen_return_num(rnd):  # 计算折扣回报
    """三项奖励 + 折扣 → 回报。"""
    r = [rnd.randint(1, 9) for _ in range(3)]  # 三个奖励
    gamma = rnd.choice([0.5, 0.9, 0.95])  # 折扣因子
    g = r[0] + gamma * r[1] + gamma * gamma * r[2]  # 回报
    return _numeric("Rewards are %d, %d, %d and the discount factor is %g. What is the discounted return G_0?" % (
        r[0], r[1], r[2], gamma),
                    "奖励依次为 %d、%d、%d，折扣因子为 %g。折扣回报 G_0 是多少？" % (r[0], r[1], r[2], gamma),
                    round(g, 4),
                    "%d + %g*%d + %g^2*%d = %.4f." % (r[0], gamma, r[1], gamma, r[2], g),
                    "%d + %g×%d + %g²×%d = %.4f。" % (r[0], gamma, r[1], gamma, r[2], g))


def _gen_epsilon_prob(rnd):  # epsilon-greedy 探索概率
    """n 个动作时，随机探索命中某个非最优动作的概率 = eps/(n-1)? 这里问“选择随机动作的概率”。"""
    eps = rnd.choice([0.05, 0.1, 0.2, 0.3])  # epsilon
    return _numeric(
        "An epsilon-greedy agent uses epsilon = %g. What is the probability that it picks a random action on a given step (as a percentage, e.g. 10 for 10%%) ?" % eps,
        "epsilon-greedy 智能体的 epsilon = %g。它在某一步选择随机动作的概率是多少（用百分数，如 10 表示 10%%）？" % eps,
        round(eps * 100, 4), "percent",
        "The exploration branch is taken with probability epsilon = %g = %g%%." % (eps, eps * 100),
        "探索分支的概率就是 epsilon = %g = %g%%。" % (eps, eps * 100))


def _gen_gamma_power(rnd):  # 折扣幂（简单题）
    """gamma 的 k 次方：越远的奖励权重越小。"""
    gamma = rnd.choice([0.5, 0.9, 0.95])  # 折扣因子
    k = rnd.choice([2, 3, 4])  # 步数
    return _numeric(
        "With discount factor gamma = %g, what weight does a reward received %d steps later have (gamma^%d)?" % (
            gamma, k, k),
        "折扣因子 gamma = %g 时，%d 步之后收到的奖励权重（gamma^%d）是多少？" % (gamma, k, k),
        round(gamma ** k, 5),
        "%g^%d = %.5f, so distant rewards matter less." % (gamma, k, gamma ** k),
        "%g 的 %d 次方 = %.5f，说明越远的奖励权重越小。" % (gamma, k, gamma ** k))


def _gen_epsilon_code(rnd):  # 编程：epsilon-greedy 选择
    """检查条件表达式写法。"""
    return _code(
        "Given `q` (list of action values), `eps` and a helper `random.random()` returning a float, write a Python expression that returns a random index with probability eps and otherwise the index of the maximum (use `random.randrange(len(q))` and `max(range(len(q)), key=lambda i: q[i])`).",
        "给定动作价值列表 `q`、`eps` 与返回浮点数的 `random.random()`，写出一条表达式：以 eps 的概率返回随机下标，否则返回最大价值下标（可用 `random.randrange(len(q))` 与 `max(range(len(q)), key=lambda i: q[i])`）。",
        "random.randrange(len(q)) if random.random() < eps else max(range(len(q)), key=lambda i: q[i])",
        [r"random\.randrange\(\s*len\(\s*q\s*\)\s*\)\s+if\s+random\.random\(\s*\)\s*<\s*eps\s+else\s+max\(",
         r"max\(.*\)\s+if\s+random\.random\(\s*\)\s*>=\s*eps\s+else\s+random\.randrange"],
        "Epsilon-greedy selects a random action with probability eps, otherwise the greedy action.",
        "epsilon-greedy 以 eps 的概率随机探索，否则选择贪心动作。")


# 模板清单：每条记录"题号、章节、题型、知识点、基准难度 b、区分度 a、生成函数"。
TEMPLATES = [  # 列表开始
    {"tid": "nn_mcq_range", "chapter": "nn_basics", "type": "mcq", "topic": "activation", "b": -0.9, "a": 1.2,
     "gen": _gen_activation_range},
    {"tid": "nn_mcq_nonlinear", "chapter": "nn_basics", "type": "mcq", "topic": "activation", "b": -0.5, "a": 1.3,
     "gen": _gen_why_nonlinear},
    {"tid": "nn_mcq_overfit", "chapter": "nn_basics", "type": "mcq", "topic": "training", "b": 0.1, "a": 1.4,
     "gen": _gen_overfit},
    {"tid": "nn_fill_dense", "chapter": "nn_basics", "type": "fill", "topic": "layers", "b": -0.2, "a": 1.3,
     "gen": _gen_dense_params},
    {"tid": "nn_fill_neuron", "chapter": "nn_basics", "type": "fill", "topic": "layers", "b": -1.0, "a": 1.2,
     "gen": _gen_neuron_params},
    {"tid": "nn_fill_mlp", "chapter": "nn_basics", "type": "fill", "topic": "layers", "b": 0.5, "a": 1.5,
     "gen": _gen_mlp_params},
    {"tid": "nn_code_relu", "chapter": "nn_basics", "type": "coding", "topic": "activation", "b": 0.3, "a": 1.8,
     "gen": _gen_relu_code},
    {"tid": "nn_code_neuron", "chapter": "nn_basics", "type": "coding", "topic": "layers", "b": -0.6, "a": 1.6,
     "gen": _gen_neuron_code},
    {"tid": "cnn_mcq_conv", "chapter": "cnn", "type": "mcq", "topic": "conv", "b": -0.6, "a": 1.25,
     "gen": _gen_conv_purpose},
    {"tid": "cnn_mcq_pool", "chapter": "cnn", "type": "mcq", "topic": "pooling", "b": -0.8, "a": 1.2,
     "gen": _gen_pooling},
    {"tid": "cnn_mcq_shape", "chapter": "cnn", "type": "mcq", "topic": "shapes", "b": 0.2, "a": 1.35,
     "gen": _gen_conv_shape},
    {"tid": "cnn_fill_out", "chapter": "cnn", "type": "fill", "topic": "shapes", "b": 0.45, "a": 1.55,
     "gen": _gen_conv_out_num},
    {"tid": "cnn_fill_kernel", "chapter": "cnn", "type": "fill", "topic": "conv", "b": -1.0, "a": 1.25,
     "gen": _gen_conv_kernel_weights},
    {"tid": "cnn_fill_params", "chapter": "cnn", "type": "fill", "topic": "conv", "b": 0.75, "a": 1.6,
     "gen": _gen_conv_params},
    {"tid": "cnn_code_pool", "chapter": "cnn", "type": "coding", "topic": "pooling", "b": 0.35, "a": 1.75,
     "gen": _gen_pool_code},
    {"tid": "rnn_mcq_vanish", "chapter": "rnn", "type": "mcq", "topic": "gradient", "b": 0.0, "a": 1.3,
     "gen": _gen_rnn_vanishing},
    {"tid": "rnn_mcq_lstm", "chapter": "rnn", "type": "mcq", "topic": "gates", "b": -0.4, "a": 1.25,
     "gen": _gen_lstm_gate},
    {"tid": "rnn_mcq_state", "chapter": "rnn", "type": "mcq", "topic": "state", "b": -0.7, "a": 1.2,
     "gen": _gen_rnn_state},
    {"tid": "rnn_fill_params", "chapter": "rnn", "type": "fill", "topic": "state", "b": 0.55, "a": 1.5,
     "gen": _gen_rnn_params},
    {"tid": "rnn_fill_bptt", "chapter": "rnn", "type": "fill", "topic": "gradient", "b": 0.3, "a": 1.4,
     "gen": _gen_bptt_memory},
    {"tid": "rnn_code_step", "chapter": "rnn", "type": "coding", "topic": "state", "b": 0.6, "a": 1.8,
     "gen": _gen_rnn_step_code},
    {"tid": "tr_mcq_scale", "chapter": "transformer", "type": "mcq", "topic": "attention", "b": 0.0, "a": 1.35,
     "gen": _gen_scale_factor},
    {"tid": "tr_mcq_multihead", "chapter": "transformer", "type": "mcq", "topic": "heads", "b": -0.3, "a": 1.3,
     "gen": _gen_multihead},
    {"tid": "tr_mcq_position", "chapter": "transformer", "type": "mcq", "topic": "position", "b": -0.6, "a": 1.25,
     "gen": _gen_positional},
    {"tid": "tr_fill_matrix", "chapter": "transformer", "type": "fill", "topic": "attention", "b": 0.2, "a": 1.45,
     "gen": _gen_attention_matrix},
    {"tid": "tr_fill_heads", "chapter": "transformer", "type": "fill", "topic": "heads", "b": -0.9, "a": 1.25,
     "gen": _gen_heads_count},
    {"tid": "tr_fill_params", "chapter": "transformer", "type": "fill", "topic": "heads", "b": 0.7, "a": 1.6,
     "gen": _gen_qkv_params},
    {"tid": "tr_code_scale", "chapter": "transformer", "type": "coding", "topic": "attention", "b": 0.55, "a": 1.8,
     "gen": _gen_attention_code},
    {"tid": "rl_mcq_explore", "chapter": "rl", "type": "mcq", "topic": "explore", "b": -0.8, "a": 1.2,
     "gen": _gen_explore},
    {"tid": "rl_mcq_qlearn", "chapter": "rl", "type": "mcq", "topic": "qlearning", "b": 0.1, "a": 1.35,
     "gen": _gen_qlearning},
    {"tid": "rl_mcq_discount", "chapter": "rl", "type": "mcq", "topic": "return", "b": -0.4, "a": 1.25,
     "gen": _gen_discount},
    {"tid": "rl_fill_return", "chapter": "rl", "type": "fill", "topic": "return", "b": 0.0, "a": 1.4,
     "gen": _gen_return_num},
    {"tid": "rl_fill_eps", "chapter": "rl", "type": "fill", "topic": "explore", "b": -0.2, "a": 1.3,
     "gen": _gen_epsilon_prob},
    {"tid": "rl_fill_gamma", "chapter": "rl", "type": "fill", "topic": "return", "b": -1.0, "a": 1.2,
     "gen": _gen_gamma_power},
    {"tid": "rl_code_eps", "chapter": "rl", "type": "coding", "topic": "explore", "b": 0.65, "a": 1.85,
     "gen": _gen_epsilon_code},
]  # 模板清单结束

TEMPLATE_BY_ID = {t["tid"]: t for t in TEMPLATES}  # 便于按 id 查找


# ---------------------------------------------------------------------------
# 三、IRT / 知识追踪 / SM-2
# ---------------------------------------------------------------------------
def irt_probability(theta, b, a):  # 2PL 正确概率
    """P(答对) = 1 / (1 + exp(-a(θ - b)))，即 a 缩放的逻辑函数。"""
    return 1.0 / (1.0 + math.exp(-a * (theta - b)))  # 数值稳定的一步写法


def irt_information(theta, b, a):  # Fisher 信息量
    """I(θ) = a²·P·(1-P)：P=0.5 附近信息量最大，也就是“难度最匹配”的题信息量最高。"""
    p = irt_probability(theta, b, a)  # 先算概率
    return a * a * p * (1.0 - p)  # 信息量公式


def update_theta(theta, correct, a, b, rate=0.65):  # 在线更新能力 θ
    """用“观测 − 预测”的梯度方向更新 θ，再做区间裁剪。

    这是最大似然估计的一步随机梯度近似：答对（观测 1）时若预测概率低，
    梯度大、θ 上升明显；答错时同理下降。比直接 ±0.3 更能体现 IRT 的非线性。
    """
    p = irt_probability(theta, b, a)  # 当前预测
    target = 1.0 if correct else 0.0  # 观测值
    new_theta = theta + rate * a * (target - p)  # 梯度步（乘以 a 与 IRT 一致）
    return max(-3.0, min(3.0, round(new_theta, 3)))  # 裁剪到 [-3, 3] 并保留三位


def mastery_update(current, correct, weight=0.28):  # 知识追踪（EMA）
    """答对向 1 靠近、答错向 0 靠近，保留三位小数。"""
    target = 1.0 if correct else 0.0  # 目标值
    return round(max(0.0, min(1.0, current + weight * (target - current))), 3)  # 指数滑动平均


def sm2_update(card, correct, today=None):  # SM-2 间隔重复
    """按 SM-2 规则更新一张复习卡，返回新卡。

    SM-2 要点：
    - quality >= 3 视为“记住”：reps+1；第 1 次间隔 1 天，第 2 次 6 天，之后 interval × ease；
    - 否则视为“忘记”：reps 归零，间隔回到 1 天，但保留 ease（不无限惩罚）；
    - ease 按 quality 修正：EF' = EF + (0.1 - (5-q)(0.08 + (5-q)·0.02))，夹在 1.3~2.8。
    """
    today = today or datetime.now()  # 允许注入日期，便于测试
    quality = 4 if correct else 2  # 答对给 4，答错给 2（SM-2 常用取值）
    ease = float(card.get("ease", 2.5))  # 易度因子默认 2.5
    reps = int(card.get("reps", 0))  # 连续记住次数
    interval = int(card.get("interval", 0))  # 当前间隔（天）
    if quality >= 3:  # 记住
        reps += 1  # 次数加一
        if reps == 1:  # 第一次
            interval = 1  # 明天再见
        elif reps == 2:  # 第二次
            interval = 6  # 六天后
        else:  # 之后
            interval = int(round(max(1, interval) * ease))  # 按易度因子放大
    else:  # 忘记
        reps = 0  # 连续次数归零
        interval = 1  # 明天重新复习
    ease = ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))  # 易度修正
    ease = round(max(1.3, min(2.8, ease)), 2)  # 夹到合理区间
    due = (today + timedelta(days=interval)).strftime("%Y-%m-%d")  # 下次复习日期
    return {"ease": ease, "reps": reps, "interval": interval, "due": due,  # 返回新卡
            "last": today.strftime("%Y-%m-%d"), "quality": quality}


# ---------------------------------------------------------------------------
# 四、会话、选题与判分
# ---------------------------------------------------------------------------
_SESSIONS = {}  # 内存会话表：sid → 会话状态
_SESSION_LOCK = threading.Lock()  # 会话表互斥锁（Flask 多线程）
_MAX_SESSIONS = 120  # 最多保留的会话数，防止内存无限增长


def _store():  # 取数据仓库
    """从 Flask 应用扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回 Store


def _current_user():  # 解析当前用户（可为 None）
    """游客也能做题，但进度、复习计划与历史只对登录用户持久化。"""
    header = request.headers.get("Authorization", "")  # 读 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _kv_key(name, user):  # 生成用户级 KV 键
    """每个用户独立的进度；游客统一用 guest，避免互相覆盖时抛出异常。"""
    return "exercise_%s:%s" % (name, user["id"] if user else "guest")  # 返回键名


def _load_state(user):  # 读取用户学习状态
    """返回 {theta, mastery, history, sm2}，缺省值保证首次使用也能工作。"""
    raw = _store().get_kv(_kv_key("state", user), {}) or {}  # 从 KV 表读取
    theta = raw.get("theta") if isinstance(raw, dict) else {}  # 抽出 θ
    mastery = raw.get("mastery") if isinstance(raw, dict) else {}  # 抽出掌握度
    state = {  # 组装默认状态
        "theta": {cid: float((theta or {}).get(cid, 0.0)) for cid in CHAPTERS},  # 每章一个 θ
        "mastery": {cid: float((mastery or {}).get(cid, 0.3)) for cid in CHAPTERS},  # 每章一个掌握度
        "history": (raw.get("history") or [])[-60:] if isinstance(raw, dict) else [],  # 最近 60 次作答
        "sm2": (raw.get("sm2") or {}) if isinstance(raw, dict) else {},  # 复习卡
    }  # 结束
    return state  # 返回


def _save_state(user, state):  # 保存用户学习状态
    """直接写 KV 表（JSON 序列化由 Store 负责）。"""
    _store().set_kv(_kv_key("state", user), state)  # upsert
    return state  # 便于链式使用


def _chapter_card_state(state):  # 汇总每章掌握度
    """返回章节列表，附带 θ、掌握度与作答次数，供界面显示。"""
    items = []  # 结果
    for cid, meta in CHAPTERS.items():  # 遍历章节
        attempts = [h for h in state["history"] if h.get("chapter") == cid]  # 该章作答
        items.append({  # 组装
            "id": cid, "en": meta["en"], "zh": meta["zh"],  # 名称
            "desc_en": meta["desc_en"], "desc_zh": meta["desc_zh"],  # 说明
            "theta": round(state["theta"].get(cid, 0.0), 3),  # 能力估计
            "mastery": round(state["mastery"].get(cid, 0.3), 3),  # 掌握度
            "attempts": len(attempts),  # 作答次数
            "correct": sum(1 for h in attempts if h.get("correct")),  # 正确次数
            "topics": meta["topics"],  # 知识点
        })  # 结束
    return items  # 返回


def build_question(tpl, rnd, theta, qid):  # 由模板生成一道具体题目
    """把模板函数的结果加上元信息，得到可下发的题目对象（不含答案）。"""
    body = tpl["gen"](rnd)  # 生成题干与答案
    b = round(tpl["b"] + rnd.uniform(-0.18, 0.18), 3)  # 难度在基准附近抖动
    a = round(max(0.8, tpl["a"] + rnd.uniform(-0.12, 0.12)), 3)  # 区分度轻微抖动
    p = irt_probability(theta, b, a)  # 预测正确概率
    item = {  # 组装题目
        "qid": qid,  # 题目实例 id
        "tid": tpl["tid"],  # 模板 id（统计用）
        "chapter": tpl["chapter"],  # 章节
        "topic": tpl["topic"],  # 知识点
        "type": tpl["type"],  # 题型
        "b": b, "a": a,  # IRT 参数
        "points": QUESTION_TYPES[tpl["type"]][2],  # 满分
        "predicted": round(p, 4),  # 预测正确概率（界面展示）
        "information": round(irt_information(theta, b, a), 4),  # 信息量（解释选题）
        "stem_en": body["stem_en"], "stem_zh": body["stem_zh"],  # 题干
        "unit": body.get("unit", ""),  # 单位
    }  # 结束
    if tpl["type"] == "mcq":  # 选择题附带选项
        item["options_en"] = body["options_en"]  # 英文选项
        item["options_zh"] = body["options_zh"]  # 中文选项
    item["_body"] = body  # 内部保存答案与解析（下发前删除）
    return item  # 返回


def public_item(item):  # 去掉答案，生成可下发对象
    """复制一份并移除 _body 与 answer，避免前端拿到标准答案。"""
    out = {k: v for k, v in item.items() if k != "_body"}  # 过滤内部字段
    return out  # 返回


def grade_item(item, answer):  # 判分
    """返回 (是否正确, 备注)；备注解释判分依据，便于学生理解。"""
    body = item["_body"]  # 取出答案体
    kind = body["kind"]  # 判分方式
    if kind == "index":  # 选择题：下标比较
        try:
            chosen = int(answer)  # 转整数
        except (TypeError, ValueError):  # 非法输入
            return False, "no option selected"  # 判错
        return chosen == int(body["answer"]), "selected option %s" % chosen  # 比较
    if kind == "number":  # 数值题
        text = str(answer or "").strip().replace(",", "")  # 去空白与千分位
        text = text.replace("%", "")  # 允许百分号
        try:
            value = float(text)  # 转浮点
        except ValueError:  # 非数字
            return False, "not a number"  # 判错
        expected = float(body["answer"])  # 标准答案
        tol = max(1e-6, abs(expected) * 1e-6)  # 相对容差
        return abs(value - expected) <= tol, "value %.6g vs expected %.6g" % (value, expected)  # 比较
    text = re.sub(r"\s+", " ", str(answer or "").strip())  # 文本：压缩空白
    expected = re.sub(r"\s+", " ", str(body["answer"]).strip())  # 参考答案同样压缩
    if text == expected:  # 完全一致
        return True, "exact match"  # 判对
    for pattern in body.get("patterns", []):  # 遍历等价写法
        if re.search(pattern, text):  # 命中正则
            return True, "equivalent form"  # 判对
    return False, "no equivalent form matched"  # 判错


def select_type(session, index):  # 本题应该出什么题型
    """按用户勾选的题型轮转，保证一组题里题型分布均匀。"""
    types = session["types"] or list(QUESTION_TYPES.keys())  # 用户选择
    return types[index % len(types)]  # 轮转


def select_template(session, qtype, theta, target, used_topics):  # 在题型内选题
    """先筛章节/题型，再按“信息量 − 目标正确率偏差”打分取最高。

    打分 = I(θ) − 2.0·max(0, |P(θ) − target| − 0.12)
    第一项保证题目难度匹配（IRT 信息量最大），第二项把预测正确率拉向目标值
    （easy 0.85 / mixed 0.70 / hard 0.55），这才真正实现“答对变难、答错变易”。

    对于能力极低（或极高）的学习者，本章同题型的题目可能全部过难（或过易）。
    此时把候选池扩展到全部章节，保证仍然能找到难度匹配的题，答案是“自适应”而不是“碰运气”。
    已用过的模板只轻微扣分，避免出现“为了不重复而被迫出过难题”的反效果。
    """
    chapter = session["chapter"]  # 章节
    pool = [t for t in TEMPLATES if t["chapter"] in (chapter, "all") and t["type"] == qtype]  # 章节 + 题型
    if not pool:  # 兜底：该题型在全库中挑
        pool = [t for t in TEMPLATES if t["type"] == qtype]  # 全部章节
    best, best_score, best_p = None, -1e9, 0.0  # 最佳模板、分数、预测正确率
    for tpl in pool:  # 遍历候选
        b = tpl["b"]  # 基准难度
        p = irt_probability(theta, b, tpl["a"])  # 预测正确率
        info = irt_information(theta, b, tpl["a"])  # 信息量
        penalty = 2.0 * max(0.0, abs(p - target) - 0.12)  # 偏离目标的惩罚
        topic_penalty = 0.25 if tpl["topic"] in used_topics else 0.0  # 同知识点轻微去重
        reuse_penalty = 0.12 if tpl["tid"] in session["used_tids"] else 0.0  # 复用模板轻微扣分
        score = info - penalty - topic_penalty - reuse_penalty  # 综合得分
        if score > best_score:  # 更优
            best, best_score, best_p = tpl, score, p  # 更新
    if best is not None and best_p < 0.22:  # 本章题目都太难（能力很低）
        wider = [t for t in TEMPLATES if t["type"] == qtype]  # 扩大到全库同题型
        for tpl in wider:  # 重新打分
            p = irt_probability(theta, tpl["b"], tpl["a"])  # 预测正确率
            info = irt_information(theta, tpl["b"], tpl["a"])  # 信息量
            penalty = 2.0 * max(0.0, abs(p - target) - 0.12)  # 目标偏差
            score = info - penalty - (0.12 if tpl["tid"] in session["used_tids"] else 0.0)  # 跨章节轻微扣分
            if score > best_score:  # 更优
                best, best_score = tpl, score  # 更新
    return best  # 返回模板


def next_question(session):  # 生成会话的下一题
    """更新序号，选题、生成题目并写入会话。返回题目对象或 None（已满）。

    目标正确率采用“阶梯规则”：上一题答对则把目标正确率下调 0.15（下一题更难），
    答错则上调 0.15（下一题更易）。这是自适应测验里常见的 one-up / one-down 阶梯，
    与 IRT 的信息量选题结合后，难度会随能力变化而同向移动，而不是随机跳动。
    """
    if session["index"] >= session["count"]:  # 已经出满
        return None  # 结束
    theta = session["theta"]  # 当前能力
    target = session["target"]  # 基准目标正确率
    if session["answers"]:  # 已有作答
        last_correct = session["answers"][-1]["correct"]  # 上一题对错
        target = target - 0.15 if last_correct else target + 0.15  # 答对更难、答错更易
        target = max(0.45, min(0.92, target))  # 夹在合理区间
    qtype = select_type(session, session["index"])  # 本轮题型
    used_topics = [it["topic"] for it in session["items"]]  # 已考知识点
    tpl = select_template(session, qtype, theta, target, used_topics)  # 选模板
    rnd = random.Random(hash((session["sid"], session["index"], tpl["tid"])) & 0xFFFFFFFF)  # 固定种子
    qid = "%s-%02d" % (session["sid"][:8], session["index"] + 1)  # 题目实例 id
    item = build_question(tpl, rnd, theta, qid)  # 生成题目
    item["index"] = session["index"] + 1  # 题号（从 1 开始）
    item["theta_at_serving"] = round(theta, 3)  # 出题时的 θ
    item["target_at_serving"] = round(target, 3)  # 出题时的目标正确率
    session["items"].append(item)  # 写入会话
    session["used_tids"].append(tpl["tid"])  # 记录已用模板
    session["index"] += 1  # 序号前进
    return item  # 返回题目


def session_summary(session):  # 会话总结
    """返回 θ 曲线、正确数、每章变化，供结果页展示。"""
    answers = session["answers"]  # 作答记录
    curve = [round(session["start_theta"], 3)] + [a["theta_after"] for a in answers]  # θ 曲线（含起点）
    correct = sum(1 for a in answers if a["correct"])  # 正确数
    return {  # 返回
        "total": session["count"],  # 总题数
        "answered": len(answers),  # 已答数
        "correct": correct,  # 正确数
        "accuracy": round(correct / len(answers), 3) if answers else 0.0,  # 正确率
        "theta_start": round(session["start_theta"], 3),  # 起始 θ
        "theta_end": round(session["theta"], 3),  # 结束 θ
        "theta_curve": curve,  # θ 曲线
        "difficulty_curve": [a["b"] for a in answers],  # 难度曲线
        "items": [{"index": a["index"], "type": a["type"], "b": a["b"], "correct": a["correct"],  # 逐题结果
                   "theta_after": a["theta_after"], "predicted": a["predicted"]} for a in answers],  # 结束
    }  # 结束


# ---------------------------------------------------------------------------
# 五、路由
# ---------------------------------------------------------------------------
@bp.get("/engine/chapters")  # 章节列表
def chapters():  # 视图函数
    """返回章节、知识点、各题型题目数量与当前用户的 θ / 掌握度。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 学习状态
    counts = {}  # 题型计数
    for t in TEMPLATES:  # 遍历模板
        counts.setdefault(t["chapter"], {}).setdefault(t["type"], 0)  # 初始化
        counts[t["chapter"]][t["type"]] += 1  # 累加
    items = _chapter_card_state(state)  # 章节状态
    for it in items:  # 补题型计数
        it["bank"] = counts.get(it["id"], {})  # 题库分布
    return jsonify({"ok": True, "data": {  # 统一响应
        "chapters": items,  # 章节列表
        "types": [{"id": k, "en": v[0], "zh": v[1], "points": v[2]} for k, v in QUESTION_TYPES.items()],  # 题型
        "total_items": len(TEMPLATES),  # 模板总数
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.post("/engine/generate")  # 开始一组练习
def generate():  # 视图函数
    """创建自适应会话，返回第一题与选题解释。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    chapter = data.get("chapter") or "nn_basics"  # 章节
    if chapter not in CHAPTERS and chapter != "all":  # 非法章节
        return jsonify({"ok": False, "error": "unknown chapter"}), 400  # 400
    types = data.get("types") or ["mcq", "fill", "coding"]  # 题型集合
    types = [t for t in types if t in QUESTION_TYPES] or ["mcq"]  # 过滤非法值
    count = int(data.get("count", 5) or 5)  # 题目数量
    count = max(1, min(10, count))  # 限制 1~10
    difficulty = (data.get("difficulty") or "mixed").lower()  # 难度
    if difficulty not in ("easy", "mixed", "hard"):  # 非法难度
        difficulty = "mixed"  # 回退
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 学习状态
    start_theta = state["theta"].get(chapter, 0.0) if chapter in CHAPTERS else 0.0  # 从该章已有 θ 出发
    offset = {"easy": -0.9, "mixed": 0.0, "hard": 0.9}[difficulty]  # 难度偏移
    target = {"easy": 0.85, "mixed": 0.70, "hard": 0.55}[difficulty]  # 目标正确率
    session = {  # 会话对象
        "sid": uuid.uuid4().hex,  # 会话 id
        "user_id": user["id"] if user else None,  # 用户
        "chapter": chapter,  # 章节
        "types": types,  # 题型
        "count": count,  # 题量
        "index": 0,  # 已生成题号
        "theta": round(max(-3.0, min(3.0, start_theta + offset)), 3),  # 起始能力（含难度偏移）
        "start_theta": round(max(-3.0, min(3.0, start_theta + offset)), 3),  # 记录起点
        "target": target,  # 目标正确率
        "difficulty": difficulty,  # 难度档
        "items": [],  # 题目
        "answers": [],  # 作答
        "used_tids": [],  # 已用模板
    }  # 结束
    with _SESSION_LOCK:  # 加锁写会话表
        if len(_SESSIONS) >= _MAX_SESSIONS:  # 表满了
            for key in list(_SESSIONS.keys())[:20]:  # 丢掉最早的 20 个
                _SESSIONS.pop(key, None)  # 删除
        _SESSIONS[session["sid"]] = session  # 保存
    item = next_question(session)  # 生成第一题
    if item is None:  # 题库不足
        return jsonify({"ok": False, "error": "no question available for this selection"}), 400  # 400
    explanation_en = ("Question 1 targets success probability %.0f%% for ability theta=%.2f: "
                      "the item maximises Fisher information while staying near the target rate." % (
                          item["predicted"] * 100, session["theta"]))  # 英文选题解释
    explanation_zh = ("第 1 题按 θ=%.2f 选题：在预测正确率 %.0f%% 附近挑 Fisher 信息量最大的题目，"
                      "所以难度刚好落在最近发展区。" % (session["theta"], item["predicted"] * 100))  # 中文选题解释
    if user:  # 登录用户写审计
        _store().log(user["username"], "exercise_generate", {"chapter": chapter, "types": types, "count": count})  # 审计
    return jsonify({"ok": True, "data": {  # 返回
        "session_id": session["sid"],  # 会话 id
        "chapter": chapter,  # 章节
        "chapter_en": CHAPTERS.get(chapter, {}).get("en", "All chapters"),  # 章节英文名
        "chapter_zh": CHAPTERS.get(chapter, {}).get("zh", "全部章节"),  # 章节中文名
        "difficulty": difficulty,  # 难度档
        "target": target,  # 目标正确率
        "theta": session["theta"],  # 当前 θ
        "total": count,  # 题量
        "question": public_item(item),  # 第一题
        "progress": {"index": item["index"], "total": count},  # 进度
        "explain_en": explanation_en, "explain_zh": explanation_zh,  # 选题解释
    }})  # 结束


@bp.post("/engine/check")  # 提交答案
def check():  # 视图函数
    """判分、更新 θ 与掌握度、更新 SM-2 卡片，并返回下一题或总结。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    sid = (data.get("session_id") or "").strip()  # 会话 id
    qid = (data.get("qid") or "").strip()  # 题目 id
    answer = data.get("answer")  # 学生答案
    with _SESSION_LOCK:  # 加锁读会话
        session = _SESSIONS.get(sid)  # 查找
    if session is None:  # 会话不存在
        return jsonify({"ok": False, "error": "session not found, please generate a new set"}), 404  # 404
    item = None  # 目标题目
    for it in session["items"]:  # 遍历已生成题目
        if it["qid"] == qid:  # 匹配
            item = it  # 记录
            break  # 结束
    if item is None:  # 题目不属于该会话
        return jsonify({"ok": False, "error": "unknown question"}), 400  # 400
    if any(a["qid"] == qid for a in session["answers"]):  # 已经答过
        return jsonify({"ok": False, "error": "this question was already answered"}), 400  # 400
    correct, note = grade_item(item, answer)  # 判分
    theta_before = session["theta"]  # 记录旧 θ
    theta_after = update_theta(theta_before, correct, item["a"], item["b"])  # IRT 更新 θ
    session["theta"] = theta_after  # 写回会话
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 读取状态
    chapter = session["chapter"] if session["chapter"] in CHAPTERS else item["chapter"]  # 归属章节
    mastery_before = state["mastery"].get(chapter, 0.3)  # 旧掌握度
    mastery_after = mastery_update(mastery_before, correct)  # EMA 更新
    state["mastery"][chapter] = mastery_after  # 写回
    state["theta"][chapter] = theta_after  # 该章 θ 同步
    touched_topics = [t["id"] for t in CHAPTERS.get(chapter, {}).get("topics", [])]  # 该章知识点
    topic = item["topic"] if item["topic"] in touched_topics else (
        touched_topics[0] if touched_topics else "general")  # 选题知识点
    card_key = "%s:%s" % (chapter, topic)  # 复习卡键
    state["sm2"][card_key] = sm2_update(state["sm2"].get(card_key, {}), correct)  # SM-2 更新
    session["answers"].append({  # 记录作答
        "qid": qid, "index": item["index"], "type": item["type"], "tid": item["tid"],  # 基本信息
        "b": item["b"], "a": item["a"], "predicted": item["predicted"],  # IRT 参数
        "correct": correct, "theta_before": theta_before, "theta_after": theta_after,  # 结果
        "topic": topic, "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 时间
    })  # 结束
    state["history"].append({  # 写入历史（用于正确率曲线）
        "chapter": chapter, "type": item["type"], "correct": correct, "b": item["b"],  # 基本字段
        "theta": theta_after, "mastery": mastery_after, "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 结果
    })  # 结束
    state["history"] = state["history"][-60:]  # 只保留最近 60 条
    _save_state(user, state)  # 保存
    if user:  # 登录用户写记录与审计
        _store().add_record(user["id"], "exercise_attempt", {  # 业务记录（管理端统计用）
            "chapter": chapter, "tid": item["tid"], "type": item["type"], "b": item["b"],  # 基本字段
            "correct": correct, "theta_after": theta_after, "topic": topic,  # 结果
        })  # 结束
        _store().log(user["username"], "exercise_answer",
                     {"chapter": chapter, "correct": correct, "tid": item["tid"]})  # 审计
    next_item = next_question(session) if session["index"] < session["count"] else None  # 生成下一题
    finished = next_item is None  # 是否结束
    body = {  # 组装响应
        "correct": correct,  # 是否正确
        "note": note,  # 判分备注
        "expected": item["_body"]["expected_en"],  # 标准答案
        "expected_zh": item["_body"]["expected_zh"],  # 标准答案（中文）
        "answer_index": item["_body"].get("answer") if item["_body"]["kind"] == "index" else None,  # 选择题正确下标（用于高亮）
        "explain_en": item["_body"]["explain_en"],  # 英文解析
        "explain_zh": item["_body"]["explain_zh"],  # 中文解析
        "theta_before": theta_before,  # 旧 θ
        "theta_after": theta_after,  # 新 θ
        "predicted": item["predicted"],  # 本题预测正确率
        "information": round(irt_information(theta_before, item["b"], item["a"]), 4),  # 信息量
        "mastery_before": round(mastery_before, 3),  # 旧掌握度
        "mastery_after": round(mastery_after, 3),  # 新掌握度
        "chapter": chapter,  # 章节
        "topic": topic,  # 知识点
        "review": state["sm2"][card_key],  # 该知识点的复习卡
        "finished": finished,  # 是否结束
        "next": public_item(next_item) if next_item else None,  # 下一题
        "progress": {"index": len(session["answers"]), "total": session["count"]},  # 进度
        "summary": session_summary(session),  # 会话总结（实时）
    }  # 结束
    if next_item:  # 有下一题时解释原因
        delta = next_item["b"] - item["b"]  # 难度变化（IRT 的 b 之差）
        trend_en = "harder" if delta > 0.05 else ("easier" if delta < -0.05 else "at a similar level")  # 英文趋势
        trend_zh = "更难" if delta > 0.05 else ("更易" if delta < -0.05 else "基本相当")  # 中文趋势
        reason_en = ("theta %s to %.2f. The next item (%s) has IRT difficulty %.2f versus %.2f before, so it is %s; "
                     "its predicted success is %.0f%%. Different question types have different pools, so b can also move "
                     "because the type rotates." % ("rose" if correct else "fell", theta_after, next_item["type"],
                                                    next_item["b"], item["b"], trend_en,
                                                    next_item["predicted"] * 100))  # 英文解释
        reason_zh = ("θ 由 %.2f %s %.2f。下一题（%s）的 IRT 难度 b=%.2f，本题为 %.2f，因此%s；"
                     "预测正确率 %.0f%%。由于题型轮转，不同题型的题库难度不同，b 也可能因换题型而变化。" % (
                         theta_before, "上升至" if correct else "下降至", theta_after, next_item["type"],
                         next_item["b"], item["b"], trend_zh, next_item["predicted"] * 100))  # 中文解释
        body["reason_en"] = reason_en  # 写入
        body["reason_zh"] = reason_zh  # 写入
    return jsonify({"ok": True, "data": body})  # 返回


@bp.get("/engine/progress")  # 学习进度
def progress():  # 视图函数
    """返回每章 θ / 掌握度、正确率曲线与推荐章节。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    chapters_data = _chapter_card_state(state)  # 章节状态
    history = state["history"]  # 历史
    curve = []  # 正确率曲线（累计）
    hit, total = 0, 0  # 累计变量
    for i, h in enumerate(history[-20:]):  # 最近 20 次
        total += 1  # 计数
        hit += 1 if h.get("correct") else 0  # 命中
        curve.append({"i": i + 1, "value": round(hit / total * 100, 1), "correct": bool(h.get("correct"))})  # 累计正确率
    weakest = min(chapters_data, key=lambda c: c["mastery"]) if chapters_data else None  # 最弱章节
    recent = [{"chapter": h.get("chapter"), "type": h.get("type"), "correct": h.get("correct"),  # 最近作答
               "theta": h.get("theta"), "at": h.get("at")} for h in history[-8:]][::-1]  # 倒序
    return jsonify({"ok": True, "data": {  # 返回
        "chapters": chapters_data,  # 章节
        "accuracy_curve": curve,  # 正确率曲线
        "recent": recent,  # 最近记录
        "recommended": weakest["id"] if weakest else "nn_basics",  # 推荐章节
        "recommended_en": weakest["en"] if weakest else "Neural network basics",  # 推荐章节英文
        "recommended_zh": weakest["zh"] if weakest else "神经网络基础",  # 推荐章节中文
        "overall": {  # 总体
            "attempts": len(history),  # 作答次数
            "correct": sum(1 for h in history if h.get("correct")),  # 正确数
            "accuracy": round(sum(1 for h in history if h.get("correct")) / len(history), 3) if history else 0.0,  # 正确率
            "theta": round(mean([c["theta"] for c in chapters_data]) if chapters_data else 0.0, 3),  # 平均 θ
            "mastery": round(mean([c["mastery"] for c in chapters_data]) if chapters_data else 0.3, 3),  # 平均掌握度
        },  # 结束
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.get("/engine/review")  # 间隔复习计划
def review():  # 视图函数
    """按 SM-2 卡片返回复习计划：间隔、易度因子、下次日期与是否到期。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    today = datetime.now()  # 今天
    cards = []  # 结果
    names = {}  # 知识点名称表
    for cid, meta in CHAPTERS.items():  # 遍历章节
        for topic in meta["topics"]:  # 遍历知识点
            names["%s:%s" % (cid, topic["id"])] = (meta, topic)  # 记录
    for key, card in state["sm2"].items():  # 遍历已有卡片
        meta, topic = names.get(key, (None, None))  # 查名称
        if not meta:  # 未知键
            continue  # 跳过
        due = card.get("due") or today.strftime("%Y-%m-%d")  # 到期日
        try:
            due_date = datetime.strptime(due, "%Y-%m-%d")  # 解析
        except ValueError:  # 异常格式
            due_date = today  # 视为今天
        diff = (due_date.date() - today.date()).days  # 剩余天数
        cards.append({  # 组装
            "key": key,  # 键
            "chapter": meta["en"], "chapter_zh": meta["zh"],  # 章节
            "topic": topic["en"], "topic_zh": topic["zh"],  # 知识点
            "interval": card.get("interval", 1),  # 间隔
            "ease": card.get("ease", 2.5),  # 易度
            "reps": card.get("reps", 0),  # 连续记住次数
            "due": due,  # 到期日
            "days_left": diff,  # 剩余天数
            "status": "due" if diff <= 0 else "scheduled",  # 状态
            "quality": card.get("quality", 0),  # 上次质量
        })  # 结束
    cards.sort(key=lambda c: (c["days_left"], c["ease"]))  # 先排最紧急
    due_today = [c for c in cards if c["status"] == "due"]  # 今天到期
    return jsonify({"ok": True, "data": {  # 返回
        "cards": cards,  # 全部卡片
        "due_today": len(due_today),  # 到期数量
        "today": today.strftime("%Y-%m-%d"),  # 今天
        "explain_en": "SM-2: interval grows 1 → 6 → interval×ease when recalled; a miss resets it to 1 day.",  # 英文说明
        "explain_zh": "SM-2：记住时间隔按 1 → 6 → 间隔×易度因子 增长；答错则重置为 1 天。",  # 中文说明
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.get("/engine/bank")  # 题库统计（管理端）
def bank():  # 视图函数
    """返回模板清单与基于真实作答记录的经验难度（p 值），仅管理员可看。"""
    user = _current_user()  # 当前用户
    if user is None or user.get("role") != "admin":  # 权限检查
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    records = _store().list_records(kind="exercise_attempt", limit=1000)  # 全部作答记录
    stats = {}  # tid → [次数, 正确数]
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 负载
        tid = payload.get("tid")  # 模板 id
        if not tid:  # 旧记录可能没有
            continue  # 跳过
        entry = stats.setdefault(tid, [0, 0])  # 初始化
        entry[0] += 1  # 次数
        entry[1] += 1 if payload.get("correct") else 0  # 正确数
    rows = []  # 结果
    for tpl in TEMPLATES:  # 遍历模板
        used, correct = stats.get(tpl["tid"], [0, 0])  # 该题统计
        p_value = round(correct / used, 3) if used else None  # 经验难度（p 值）
        rows.append({  # 组装
            "tid": tpl["tid"],  # id
            "chapter": tpl["chapter"], "type": tpl["type"], "topic": tpl["topic"],  # 分类
            "b": tpl["b"], "a": tpl["a"],  # 理论参数
            "attempts": used, "correct": correct, "p_value": p_value,  # 经验统计
            "empirical_b": round(math.log((1 - p_value) / p_value), 2) if p_value not in (None, 0, 1) else None,
            # 由 p 值反推 b
        })  # 结束
    by_chapter = []  # 章节分布
    for cid, meta in CHAPTERS.items():  # 遍历章节
        subset = [r for r in rows if r["chapter"] == cid]  # 该章模板
        by_chapter.append({"id": cid, "en": meta["en"], "zh": meta["zh"], "templates": len(subset),  # 组装
                           "attempts": sum(r["attempts"] for r in subset)})  # 统计
    by_type = []  # 题型分布
    for tid, meta in QUESTION_TYPES.items():  # 遍历题型
        subset = [r for r in rows if r["type"] == tid]  # 该题型
        by_type.append({"id": tid, "en": meta[0], "zh": meta[1], "templates": len(subset),  # 组装
                        "attempts": sum(r["attempts"] for r in subset)})  # 统计
    hist = [{"label": lab, "value": sum(1 for r in rows if lo <= r["b"] < hi)}  # 难度直方图
            for lab, lo, hi in
            [("<-0.5", -9, -0.5), ("-0.5~0", -0.5, 0), ("0~0.5", 0, 0.5), ("0.5~1", 0.5, 1), (">=1", 1, 9)]]  # 分箱
    return jsonify({"ok": True, "data": {  # 返回
        "templates": rows,  # 模板明细
        "by_chapter": by_chapter,  # 章节分布
        "by_type": by_type,  # 题型分布
        "difficulty_hist": hist,  # 难度直方图
        "attempts": sum(r["attempts"] for r in rows),  # 总作答
        "total_templates": len(TEMPLATES),  # 模板总数
    }})  # 结束
