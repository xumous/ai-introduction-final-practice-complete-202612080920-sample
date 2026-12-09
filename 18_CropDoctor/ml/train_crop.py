# -*- coding: utf-8 -*-
# ↑ 文件编码声明：脚本包含大量中文注释与打印信息，必须保证 UTF-8。
"""
train_crop.py —— 为“农业病虫害识别与防治”训练一个小型卷积神经网络（SmallCNN）。

设计思路（为什么这样做）：
1. 课程要求模型在构建期完成训练、运行期完全离线，因此不能依赖公开数据集的下载；
   本脚本用 Pillow 程序化绘制 8 类“叶片 + 病斑”图像，既能让人类一眼区分，
   也能让卷积网络学到真实的颜色、形状与纹理差异（梭形斑、条斑、锈疱、轮纹、霜霉等）。
2. 先把 128×128 的高分辨率画布画好，再缩放到 48×48，
   这相当于“超采样抗锯齿”，可避免斜线与小斑点出现锯齿而影响分类。
3. 数据增强包含随机旋转、缩放、平移、亮度/对比度扰动、通道色偏、水平翻转、
   轻微模糊与高斯噪声，用来模拟手机拍摄时的角度、光线与传感器差异。
4. 网络结构为 Conv-ReLU-Pool-Conv-ReLU-Pool-Flatten-Dense-Softmax，
   采用 im2col 把卷积变成矩阵乘法，纯 NumPy 也能在 2 核 CPU 上于数分钟内完成训练。
5. 训练完成后保存：
   - models/crop_cnn.npz     网络权重（运行时由 app/domain.py 加载）；
   - models/crop_meta.json   类别、准确率、混淆矩阵、每类指标、损失曲线等；
   - models/samples/*.png    每类一张示例图，供前端“示例图片”一键体验；
   - data_seed/sample_manifest.json 示例清单（key、中英文名、作物、文件路径）。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_crop.py
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 保存模型元数据与示例清单。
import math  # ↑ 三角函数用于画椭圆、旋转与叶片轮廓。
import os  # ↑ 目录创建与路径拼接。
import random  # ↑ 生成可复现的随机绘图参数。
import sys  # ↑ 修改模块搜索路径。
import time  # ↑ 统计数据生成与训练耗时。

# ↓ 项目根目录：本文件位于 <项目根>/ml/，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ 使用绝对路径，保证从任意工作目录运行脚本都能找到 app 包。
sys.path.insert(0, ROOT)
# ↑ 把项目根加入 sys.path，随后才能 import app.core.*。

import numpy as np  # noqa: E402  ↑ 数值计算、数组堆叠与像素扰动。

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402  ↑ 画布、遮罩、绘图、模糊。

from app.core.cnn import SmallCNN  # noqa: E402  ↑ 平台提供的纯 NumPy 卷积网络。
from app.core.ml import accuracy, classification_report, confusion_matrix  # noqa: E402  ↑ 评估工具。

# ↓ 绘图画布尺寸：先用 128×128 绘制，再缩放到 48×48，相当于超采样抗锯齿。
CANVAS = 128
# ↑ 画布过小会让小病斑糊成一团；128 在速度与细节之间较平衡。
INPUT_SIZE = 48
# ↑ 网络输入分辨率；任务要求 48×48 RGB，也是纯 NumPy 训练可接受的上限。
PER_CLASS = 120
# ↑ 每类生成的训练样本数；8 类共 960 张，80% 训练、20% 测试。
EPOCHS = 22
# ↑ 训练轮数；配合动量 SGD 足以让损失稳定下降，同时把训练控制在约两分钟内。
BATCH_SIZE = 24
# ↑ 小批量大小；24 在梯度稳定性与内存占用之间较平衡。
LEARNING_RATE = 0.004
# ↑ 学习率；纯 NumPy 动量 SGD 对过大学习率较敏感，0.004 收敛更稳。
CONV1 = 10
# ↑ 第一层卷积输出通道数；略多于 8，能同时捕捉颜色与边缘。
CONV2 = 20
# ↑ 第二层卷积输出通道数；增加容量以区分细小的梭形斑与轮纹。
SEED = 42
# ↑ 全局随机种子；数据生成、初始化与打乱顺序均可复现。

# ↓ 类别顺序：必须与 data_seed/diseases.json、app/domain.py 与前端保持一致。
LABELS = [
    "rice_blast",  # 稻瘟病
    "rice_bacterial_blight",  # 水稻白叶枯病
    "wheat_rust",  # 小麦锈病
    "corn_leaf_spot",  # 玉米大叶斑病
    "tomato_early_blight",  # 番茄早疫病
    "grape_downy_mildew",  # 葡萄霜霉病
    "potato_late_blight",  # 马铃薯晚疫病
    "healthy",  # 健康叶片
]
# ↑ 顺序本身决定模型输出下标的含义，训练与推理必须完全一致。

# ↓ 类别中英文名称：写入元数据，前端无需再查知识库也能显示。
LABEL_NAMES = {
    "rice_blast": {"en": "Rice blast", "zh": "稻瘟病"},
    "rice_bacterial_blight": {"en": "Rice bacterial blight", "zh": "水稻白叶枯病"},
    "wheat_rust": {"en": "Wheat rust", "zh": "小麦锈病"},
    "corn_leaf_spot": {"en": "Northern corn leaf blight", "zh": "玉米大斑病"},
    "tomato_early_blight": {"en": "Tomato early blight", "zh": "番茄早疫病"},
    "grape_downy_mildew": {"en": "Grape downy mildew", "zh": "葡萄霜霉病"},
    "potato_late_blight": {"en": "Potato late blight", "zh": "马铃薯晚疫病"},
    "healthy": {"en": "Healthy leaf", "zh": "健康叶片"},
}
# ↑ 该字典同时用于打印每类指标，方便人工核对。

# ↓ 每类作物的绿色基色（深色用于叶基，浅色用于叶尖），让不同作物有稳定的外观差异。
LEAF_COLORS = {
    "rice_blast": ("#2F5D24", "#6FA24B"),
    "rice_bacterial_blight": ("#2F5D24", "#6FA24B"),
    "wheat_rust": ("#3E6E2A", "#86BC58"),
    "corn_leaf_spot": ("#2E5C22", "#7CB64D"),
    "tomato_early_blight": ("#28551F", "#5F9C3F"),
    "grape_downy_mildew": ("#2C5A24", "#6FA84A"),
    "potato_late_blight": ("#2B5A25", "#68A347"),
    "healthy": ("#2F6228", "#69AB4A"),
}
# ↑ 颜色差异不能太夸张，否则模型会只记住颜色而不是病斑形状。

# ↓ 哪些类别使用“单子叶细长叶”，其余使用“阔叶”；这是叶片形态学的基本知识。
MONOCOT = {"rice_blast", "rice_bacterial_blight", "wheat_rust", "corn_leaf_spot"}
# ↑ 水稻、小麦、玉米都是禾本科平行脉，叶片细长；番茄、葡萄、马铃薯为阔叶。
SERRATED = {"tomato_early_blight", "grape_downy_mildew"}
# ↑ 番茄与葡萄叶缘有锯齿或波状，画出轻微锯齿能增加形态真实感。

# ↓ 每类叶片的形态参数：(最大半宽下限, 上限, 叶尖纵坐标下限, 上限)。
#   ↑ 水稻/小麦叶片很窄，玉米明显更宽，番茄/葡萄/马铃薯为阔叶；
#     把尺寸差异做大，可以让 CNN 同时利用“叶形 + 病斑”而不是只依赖颜色。
LEAF_SIZES = {
    "rice_blast": (10.0, 14.0, 6, 18),
    "rice_bacterial_blight": (10.0, 14.0, 6, 18),
    "wheat_rust": (10.0, 14.0, 6, 18),
    "corn_leaf_spot": (20.0, 28.0, 10, 24),
    "tomato_early_blight": (30.0, 40.0, 14, 28),
    "grape_downy_mildew": (32.0, 42.0, 12, 26),
    "potato_late_blight": (28.0, 38.0, 14, 28),
    "healthy": (26.0, 38.0, 12, 30),
}


# ↑ healthy 使用阔叶，避免模型把“窄叶”误当成有病。


def _hex(color: str) -> tuple[int, int, int]:
    """把 #RRGGBB 字符串转成 PIL 需要的 (R, G, B) 元组。"""
    # ↓ 去掉井号后按两位一组解析十六进制。
    return (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def _rgb(color: str | tuple[int, int, int]) -> tuple[int, int, int]:
    """统一颜色输入：既接受 #RRGGBB 字符串，也接受已解析的 RGB 元组。"""
    # ↓ 元组或列表直接转成整数三元组。
    if isinstance(color, (tuple, list)):
        return (int(color[0]), int(color[1]), int(color[2]))
    # ↓ 字符串走十六进制解析。
    return _hex(color)


def _mix(a: str | tuple[int, int, int], b: str | tuple[int, int, int], t: float) -> tuple[int, int, int]:
    """在两个颜色之间线性插值，用于渐变、阴影与光照。"""
    # ↓ 解析起点颜色。
    ca = _rgb(a)
    # ↓ 解析终点颜色。
    cb = _rgb(b)
    # ↓ 逐通道插值；t=0 返回 a，t=1 返回 b。
    return tuple(int(round(ca[i] + (cb[i] - ca[i]) * t)) for i in range(3))


def _jitter(color: str, rng: random.Random, amount: int = 10) -> tuple[int, int, int]:
    """给颜色加入随机抖动，让同类样本不会像素级完全相同。"""
    # ↓ 先解析原色。
    base = _hex(color)
    # ↓ 每个通道加一个 [-amount, amount] 的随机偏移，并夹在 0-255。
    return tuple(max(0, min(255, c + rng.randint(-amount, amount))) for c in base)


def _background(rng: random.Random) -> Image.Image:
    """生成有真实感的背景：土壤、草地、天空、水泥或暗背景，并加入颗粒噪点。"""
    # ↓ 预置背景配色：(顶部色, 底部色, 颗粒色)，覆盖常见拍摄环境。
    palettes = [
        ("#6B4F2A", "#3F2E18", "#8A6A3C"),  # 土壤
        ("#4E7A3A", "#27431E", "#6D9A52"),  # 草地
        ("#BFD4E8", "#7EA4C4", "#DCE9F4"),  # 阴天天空
        ("#9AA0A6", "#6B7076", "#C3C8CD"),  # 水泥地
        ("#2A2F23", "#12160F", "#454C36"),  # 暗背景（避免过拟合亮背景）
        ("#D8C9A6", "#A48D63", "#E8DCC0"),  # 干草
    ]
    # ↓ 随机选一组配色，扩大光照与场景多样性。
    top, bottom, grain = palettes[rng.randrange(len(palettes))]
    # ↓ 创建 RGBA 画布。
    img = Image.new("RGBA", (CANVAS, CANVAS))
    # ↓ 获得绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 逐行画水平线，形成竖直渐变。
    for y in range(CANVAS):
        # ↓ 当前行的插值比例。
        t = y / max(1, CANVAS - 1)
        # ↓ 画一条贯穿整行的线。
        draw.line([(0, y), (CANVAS, y)], fill=_mix(top, bottom, t), width=1)
    # ↓ 叠加颗粒：随机小点模拟土壤颗粒、草叶或传感器噪点。
    for _ in range(360):
        # ↓ 随机坐标。
        x = rng.randint(0, CANVAS - 1)
        # ↓ 随机纵坐标。
        y = rng.randint(0, CANVAS - 1)
        # ↓ 颗粒半径 0-2 像素。
        r = rng.choice((0, 0, 1, 1, 2))
        # ↓ 颗粒颜色在 grain 附近抖动。
        color = _jitter(grain, rng, 22)
        # ↓ 画椭圆（r=0 时等价于一个像素点）。
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color + (rng.randint(70, 150),))
    # ↓ 随机画几条模糊的暗纹，模拟叶片的投影或田垄。
    for _ in range(rng.randint(0, 3)):
        # ↓ 起点与终点。
        x0 = rng.randint(0, CANVAS)
        # ↓ 终点纵坐标。
        y0 = rng.randint(0, CANVAS)
        # ↓ 方向角。
        angle = rng.uniform(0, math.pi)
        # ↓ 长度。
        length = rng.randint(30, 100)
        # ↓ 画线。
        draw.line([(x0, y0), (x0 + int(length * math.cos(angle)), y0 + int(length * math.sin(angle)))],
                  fill=(0, 0, 0, rng.randint(8, 22)), width=rng.randint(2, 6))
    # ↓ 轻微高斯模糊让背景更接近失焦的实拍照片。
    return img.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 1.1)))


def _leaf_width(t: float, max_w: float, serrated: bool) -> float:
    """给定叶长方向比例 t∈[0,1]，返回该处叶片的半宽。

    知识：叶片宽度通常呈“基部窄—中部宽—叶尖收窄”的纺锤分布；
    用 sin(pi*t)^0.65 可以同时保证两端为 0、中部最宽，且曲线不过分尖锐。
    """
    # ↓ 先算基础宽度。
    w = max_w * (math.sin(math.pi * t) ** 0.65) * (1.0 - 0.35 * t)
    # ↓ 如果叶缘有锯齿，用高频正弦制造轻微波状边缘。
    if serrated:
        # ↓ 波幅约为宽度的 10%，只在中段生效，避免叶尖畸变。
        w *= 1.0 + 0.10 * math.sin(t * math.pi * 20.0)
    # ↓ 返回非负宽度。
    return max(0.0, w)


def _leaf_polygon(rng: random.Random, key: str, monocot: bool, serrated: bool) -> tuple[
    list[tuple[float, float]], dict]:
    """构造叶片轮廓多边形，并返回几何参数供病斑采样复用。"""
    # ↓ 取出该类的叶形参数。
    w_lo, w_hi, tip_lo, tip_hi = LEAF_SIZES[key]
    # ↓ 叶基与叶尖的纵坐标：画布下方为叶基，上方为叶尖。
    base_y = rng.uniform(112, 120)
    # ↓ 叶尖纵坐标；不同作物长度不同。
    tip_y = rng.uniform(tip_lo, tip_hi)
    # ↓ 叶片最大半宽。
    max_w = rng.uniform(w_lo, w_hi)
    # ↓ 中心线在画布中的横向位置。
    cx = rng.uniform(56, 72)
    # ↓ 中心线的轻微弯曲量，模拟叶片自然弯曲。
    curve = rng.uniform(-8, 8)
    # ↓ 轮廓采样点数；越多曲线越平滑，但绘制越慢。
    n = 40
    # ↓ 左半边轮廓点。
    left: list[tuple[float, float]] = []
    # ↓ 逐点生成左边缘。
    for i in range(n + 1):
        # ↓ 归一化长度位置。
        t = i / n
        # ↓ 纵坐标从叶基向叶尖线性推进。
        y = base_y + (tip_y - base_y) * t
        # ↓ 当前半宽。
        w = _leaf_width(t, max_w, serrated)
        # ↓ 中心线随 t 偏移，形成弧线。
        cxt = cx + curve * (t - 0.5) ** 2 * 2.0
        # ↓ 左边缘点。
        left.append((cxt - w, y))
    # ↓ 右半边轮廓点（从叶尖回到叶基，保证多边形闭合）。
    right: list[tuple[float, float]] = []
    # ↓ 反向遍历。
    for i in range(n, -1, -1):
        # ↓ 归一化位置。
        t = i / n
        # ↓ 纵坐标。
        y = base_y + (tip_y - base_y) * t
        # ↓ 当前半宽。
        w = _leaf_width(t, max_w, serrated)
        # ↓ 中心线偏移与左侧一致。
        cxt = cx + curve * (t - 0.5) ** 2 * 2.0
        # ↓ 右边缘点。
        right.append((cxt + w, y))
    # ↓ 合并为闭合轮廓。
    points = left + right
    # ↓ 返回轮廓与几何参数，供病斑采样与叶脉绘制使用。
    return points, {"cx": cx, "base_y": base_y, "tip_y": tip_y, "max_w": max_w, "curve": curve}


def _center_at(geom: dict, t: float) -> tuple[float, float]:
    """返回叶长比例 t 处中心线的坐标 (x, y)。"""
    # ↓ 纵坐标线性插值。
    y = geom["base_y"] + (geom["tip_y"] - geom["base_y"]) * t
    # ↓ 横向按抛物线偏移，与轮廓保持一致。
    x = geom["cx"] + geom["curve"] * (t - 0.5) ** 2 * 2.0
    # ↓ 返回坐标。
    return x, y


def _sample_point(rng: random.Random, geom: dict, margin: float = 0.82) -> tuple[float, float, float]:
    """在叶片内部随机采样一个点，返回 (x, y, t)。

    为什么用参数采样而不是“随机像素后判断是否在叶内”：
    参数采样直接落在叶片形状内，速度快且不会浪费随机数，适合批量生成数据。
    """
    # ↓ 沿叶长位置；避开叶基与叶尖的极端区域。
    t = rng.uniform(0.05, 0.95)
    # ↓ 该处中心点。
    cx, cy = _center_at(geom, t)
    # ↓ 该处半宽。
    w = _leaf_width(t, geom["max_w"], False)
    # ↓ 横向随机偏移，margin 控制离叶缘的距离，防止病斑溢出叶片。
    x = cx + rng.uniform(-margin, margin) * w
    # ↓ 返回点坐标与该点的叶长比例。
    return x, cy, t


def _make_leaf(rng: random.Random, key: str) -> tuple[Image.Image, dict]:
    """绘制一片带渐变、叶脉与斑驳纹理的叶片（透明背景）。"""
    # ↓ 是否单子叶。
    monocot = key in MONOCOT
    # ↓ 是否锯齿叶缘。
    serrated = key in SERRATED
    # ↓ 构造轮廓与几何参数。
    points, geom = _leaf_polygon(rng, key, monocot, serrated)
    # ↓ 创建透明画布。
    layer = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(layer)
    # ↓ 取该作物的深浅绿色。
    dark, light = LEAF_COLORS[key]
    # ↓ 先用基色填满叶片轮廓。
    draw.polygon(points, fill=_jitter(dark, rng, 8) + (255,))
    # ↓ 生成竖直渐变图层，模拟叶基深、叶尖浅的自然光照。
    gradient = Image.new("RGBA", (CANVAS, CANVAS))
    # ↓ 渐变绘图句柄。
    gdraw = ImageDraw.Draw(gradient)
    # ↓ 逐行插值。
    for y in range(CANVAS):
        # ↓ 位置比例。
        t = y / max(1, CANVAS - 1)
        # ↓ 从叶尖色过渡到叶基色；y 越小越靠近叶尖。
        gdraw.line([(0, y), (CANVAS, y)], fill=_mix(light, dark, t) + (255,), width=1)
    # ↓ 用叶片 alpha 作为遮罩，把渐变裁剪成叶形。
    gradient.putalpha(layer.getchannel("A"))
    # ↓ 把渐变叠加到基色上。
    layer = Image.alpha_composite(layer, gradient)
    # ↓ 重新获取绘图句柄（alpha_composite 返回新对象）。
    draw = ImageDraw.Draw(layer)
    # ↓ ---------------- 叶脉 ----------------
    # ↓ 单独创建叶脉图层，最后再按叶片 alpha 裁剪，避免叶脉画到背景上。
    veins = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    # ↓ 叶脉绘图句柄。
    vdraw = ImageDraw.Draw(veins)
    # ↓ 主脉颜色比叶片深 35%，保证清晰可见。
    mid_color = _mix(dark, "#000000", 0.35) + (170,)
    # ↓ 主脉折线点。
    mid_points = []
    # ↓ 采样 20 段，形成平滑曲线。
    for i in range(21):
        # ↓ 位置比例。
        t = i / 20
        # ↓ 中心点。
        x, y = _center_at(geom, t)
        # ↓ 追加。
        mid_points.append((x, y))
    # ↓ 画主脉。
    vdraw.line(mid_points, fill=mid_color, width=2)
    # ↓ 侧脉：沿主脉等距分支，左右交替。
    for i in range(1, 12):
        # ↓ 位置比例，避开叶基与叶尖。
        t = i / 13.0
        # ↓ 主脉上的起点。
        x, y = _center_at(geom, t)
        # ↓ 当前半宽。
        w = _leaf_width(t, geom["max_w"], False)
        # ↓ 侧脉长度约为半宽的 0.9 倍。
        length = w * 0.9
        # ↓ 斜向上方，角度约 35 度。
        dx = length * math.cos(math.radians(35))
        # ↓ 纵向分量。
        dy = -length * math.sin(math.radians(35))
        # ↓ 画左右两条侧脉。
        for sign in (-1, 1):
            # ↓ 终点。
            vdraw.line([(x, y), (x + sign * dx, y + dy)], fill=mid_color, width=1)
    # ↓ 用叶片 alpha 裁剪叶脉，保证不会超出叶缘。
    veins.putalpha(ImageChops.multiply(veins.getchannel("A"), layer.getchannel("A")))
    # ↓ 叠加叶脉。
    layer = Image.alpha_composite(layer, veins)
    # ↓ ---------------- 斑驳纹理 ----------------
    # ↓ 少量浅绿/深绿小点，模拟真实叶片的色素不均，防止模型只记住纯色。
    texture = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    # ↓ 纹理绘图句柄。
    tdraw = ImageDraw.Draw(texture)
    # ↓ 生成 60 个纹理点。
    for _ in range(60):
        # ↓ 叶内随机点。
        x, y, _t = _sample_point(rng, geom, 0.9)
        # ↓ 半径 1-3 像素。
        r = rng.uniform(1.0, 3.0)
        # ↓ 一半偏亮、一半偏暗。
        color = _mix(light, "#FFFFFF", 0.25) if rng.random() < 0.5 else _mix(dark, "#000000", 0.25)
        # ↓ 低透明度，避免像病斑。
        tdraw.ellipse([x - r, y - r, x + r, y + r], fill=color + (rng.randint(18, 45),))
    # ↓ 按叶片 alpha 裁剪。
    texture.putalpha(ImageChops.multiply(texture.getchannel("A"), layer.getchannel("A")))
    # ↓ 叠加纹理。
    layer = Image.alpha_composite(layer, texture)
    # ↓ 返回叶片与几何参数。
    return layer, geom


def _ellipse_points(cx: float, cy: float, rx: float, ry: float, angle: float, n: int = 26) -> list[tuple[float, float]]:
    """生成旋转椭圆的多边形顶点，用于画圆形/椭圆形病斑。"""
    # ↓ 角度转弧度。
    th = math.radians(angle)
    # ↓ 余弦与正弦。
    c, s = math.cos(th), math.sin(th)
    # ↓ 顶点列表。
    pts = []
    # ↓ 逐角度采样。
    for i in range(n):
        # ↓ 参数角。
        a = 2 * math.pi * i / n
        # ↓ 未旋转坐标。
        px, py = rx * math.cos(a), ry * math.sin(a)
        # ↓ 旋转后坐标并平移。
        pts.append((cx + px * c - py * s, cy + px * s + py * c))
    # ↓ 返回顶点。
    return pts


def _irregular_polygon(rng: random.Random, cx: float, cy: float, radius: float, n: int = 9) -> list[
    tuple[float, float]]:
    """生成不规则多边形，用于水渍状病斑与霜霉油渍斑。"""
    # ↓ 顶点列表。
    pts = []
    # ↓ 逐角度采样。
    for i in range(n):
        # ↓ 参数角。
        a = 2 * math.pi * i / n
        # ↓ 半径随机伸缩，形成自然的不规则边缘。
        r = radius * rng.uniform(0.62, 1.18)
        # ↓ 纵向略拉长，符合叶面病斑的扩散方向。
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a) * 1.25))
    # ↓ 返回。
    return pts


def _clip_to_leaf(layer: Image.Image, lesions: Image.Image) -> Image.Image:
    """把病斑图层裁剪到叶片范围内，再叠加到叶片上。"""
    # ↓ 病斑 alpha 与叶片 alpha 相乘，叶片外自动变透明。
    lesions.putalpha(ImageChops.multiply(lesions.getchannel("A"), layer.getchannel("A")))
    # ↓ 叠加并返回新图层。
    return Image.alpha_composite(layer, lesions)


def _draw_rice_blast(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """稻瘟病：密集的梭形/菱形小病斑，中央灰白、边缘褐色。"""
    # ↓ 病斑数量；稻瘟病往往“满叶星点”，与玉米的少数大斑形成明显区别。
    for _ in range(rng.randint(26, 40)):
        # ↓ 叶内随机位置。
        x, y, t = _sample_point(rng, geom, 0.80)
        # ↓ 病斑横向半径 1.6-3.2，整体较小。
        rx = rng.uniform(1.6, 3.2)
        # ↓ 纵向半径是横向的 2.0-2.7 倍，形成细长梭形。
        ry = rx * rng.uniform(2.0, 2.7)
        # ↓ 轻微旋转，避免全部竖直。
        angle = rng.uniform(-30, 30)
        # ↓ 外圈褐色病斑。
        ld.polygon(_ellipse_points(x, y, rx, ry, angle, 4), fill=_jitter("#6B3F1B", rng, 12) + (235,))
        # ↓ 内圈灰白坏死中心，占外圈的 55%-70%。
        ld.polygon(_ellipse_points(x, y, rx * 0.62, ry * 0.66, angle, 4),
                   fill=_jitter("#E4DFC6", rng, 8) + (245,))
        # ↓ 部分病斑中心再点一个更亮的白点，模拟灰白霉层。
        if rng.random() < 0.6:
            # ↓ 小圆点。
            ld.ellipse([x - rx * 0.24, y - ry * 0.22, x + rx * 0.24, y + ry * 0.22], fill=(246, 242, 226, 235))
    # ↓ 另外撒一些早期褐色小点，增加真实感。
    for _ in range(rng.randint(14, 24)):
        # ↓ 随机位置。
        x, y, _t = _sample_point(rng, geom, 0.88)
        # ↓ 半径 1-2 像素。
        r = rng.uniform(0.8, 1.8)
        # ↓ 深褐色。
        ld.ellipse([x - r, y - r, x + r, y + r], fill=_jitter("#7A4A1E", rng, 14) + (220,))


def _draw_rice_bacterial_blight(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """水稻白叶枯病：从叶缘出发的细长黄白色条斑，边缘呈波浪状。"""
    # ↓ 条斑数量 3-6 条，比稻瘟病稀疏很多，形成“少而长”的视觉特征。
    for _ in range(rng.randint(3, 6)):
        # ↓ 起点位置比例；条斑常从叶缘或叶尖附近开始。
        t0 = rng.uniform(0.10, 0.55)
        # ↓ 条斑长度（占叶长的比例）0.32-0.62，明显长于稻瘟病小斑。
        span = rng.uniform(0.32, 0.62)
        # ↓ 起点中心点。
        cx0, y0 = _center_at(geom, t0)
        # ↓ 起点半宽。
        w0 = _leaf_width(t0, geom["max_w"], False)
        # ↓ 从叶缘向内偏移一点，保证条斑贴着叶缘。
        side = rng.choice((-1, 1))
        # ↓ 贴边位置。
        x0 = cx0 + side * w0 * rng.uniform(0.78, 0.96)
        # ↓ 条斑宽度 1.8-3.4 像素，比玉米病斑细得多。
        width = rng.uniform(1.8, 3.4)
        # ↓ 用左右边缘点构造带波浪边的条带。
        left_pts = []
        # ↓ 右边缘点。
        right_pts = []
        # ↓ 沿条斑长度采样 16 段。
        steps = 16
        # ↓ 逐段。
        for i in range(steps + 1):
            # ↓ 段比例。
            u = i / steps
            # ↓ 当前纵向位置，沿叶片向上（y 递减）。
            y = y0 + (geom["tip_y"] - geom["base_y"]) * span * u
            # ↓ 波浪偏移，模拟细菌性条斑的波浪边缘。
            wave = math.sin(u * math.pi * 3.4 + rng.uniform(0, 0.4)) * 1.2
            # ↓ 左边缘。
            left_pts.append((x0 - width / 2 + wave, y))
            # ↓ 右边缘。
            right_pts.append((x0 + width / 2 + wave, y))
        # ↓ 组成闭合条带。
        band = left_pts + right_pts[::-1]
        # ↓ 先画较宽的浅黄色晕圈。
        ld.polygon(band, fill=(226, 208, 120, 165))
        # ↓ 再画更窄的白色坏死中心，用缩放近似。
        inner = [(x0 + (px - x0) * 0.5, y0 + (py - y0) * 0.97) for px, py in band]
        # ↓ 填充浅白。
        ld.polygon(inner, fill=(242, 238, 218, 235))
    # ↓ 零星黄色小点，模拟初期水渍状病斑。
    for _ in range(rng.randint(6, 12)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.9)
        # ↓ 半径。
        r = rng.uniform(1.0, 2.2)
        # ↓ 颜色。
        ld.ellipse([x - r, y - r, x + r, y + r], fill=(214, 196, 96, 170))


def _draw_wheat_rust(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """小麦锈病：大量橙褐色粉状疱斑，部分带黄色晕圈。"""
    # ↓ 疱斑数量 90-150 个；锈病最显著的特征就是密集的橙黄孢子堆。
    for _ in range(rng.randint(90, 150)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.88)
        # ↓ 半径 1-2.6 像素。
        r = rng.uniform(1.0, 2.6)
        # ↓ 一半疱斑先画黄色晕圈。
        if rng.random() < 0.55:
            # ↓ 晕圈半径更大。
            ld.ellipse([x - r * 1.8, y - r * 1.8, x + r * 1.8, y + r * 1.8], fill=(208, 180, 72, 130))
        # ↓ 橙色疱斑本体。
        ld.ellipse([x - r, y - r, x + r, y + r], fill=_jitter("#C25E12", rng, 24) + (240,))
        # ↓ 部分疱斑中心更亮，模拟破裂的孢子堆。
        if rng.random() < 0.4:
            # ↓ 小亮点。
            ld.ellipse([x - r * 0.4, y - r * 0.4, x + r * 0.4, y + r * 0.4], fill=(232, 160, 74, 230))
    # ↓ 少量细长的锈色条斑，模拟叶脉间的孢子堆连接。
    for _ in range(rng.randint(3, 7)):
        # ↓ 起点。
        x, y, _t = _sample_point(rng, geom, 0.8)
        # ↓ 长度。
        length = rng.uniform(8, 20)
        # ↓ 画线。
        ld.line([(x, y), (x + rng.uniform(-4, 4), y + length)], fill=(150, 78, 24, 210), width=rng.randint(1, 2))


def _draw_corn_leaf_spot(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """玉米大斑病：少量但很长的雪茄形病斑，中央黄褐、边缘深褐。"""
    # ↓ 病斑数量 2-4 个；与稻瘟病“密集小斑”形成强烈对比。
    for _ in range(rng.randint(2, 4)):
        # ↓ 中心位置。
        x, y, t = _sample_point(rng, geom, 0.35)
        # ↓ 半宽 5.5-8.0 像素，明显比稻瘟病宽。
        rx = rng.uniform(5.5, 8.0)
        # ↓ 半长 20-34 像素，形成长条状。
        ry = rng.uniform(20.0, 34.0)
        # ↓ 轻微倾斜。
        angle = rng.uniform(-10, 10)
        # ↓ 先画淡黄色晕圈，略大。
        ld.polygon(_ellipse_points(x, y, rx * 1.28, ry * 1.08, angle), fill=(204, 190, 108, 120))
        # ↓ 深褐色外缘。
        ld.polygon(_ellipse_points(x, y, rx, ry, angle), fill=_jitter("#5A3A16", rng, 10) + (245,))
        # ↓ 黄褐色中心，占 68%。
        ld.polygon(_ellipse_points(x, y, rx * 0.70, ry * 0.80, angle), fill=_jitter("#CBA86E", rng, 14) + (248,))
        # ↓ 中心再画一条浅色纹理，模拟病斑内部的干枯组织。
        ld.line([(x, y - ry * 0.55), (x + rng.uniform(-2, 2), y + ry * 0.55)], fill=(232, 214, 168, 170), width=1)
    # ↓ 少量边缘小斑，让画面不显得过于规则。
    for _ in range(rng.randint(2, 5)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.9)
        # ↓ 半径。
        r = rng.uniform(2.0, 4.0)
        # ↓ 褐色小斑。
        ld.ellipse([x - r, y - r * 1.6, x + r, y + r * 1.6], fill=(96, 64, 28, 220))


def _draw_tomato_early_blight(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """番茄早疫病：深褐色同心轮纹病斑，外有黄色晕圈。"""
    # ↓ 病斑数量 4-8 个。
    for _ in range(rng.randint(4, 8)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.62)
        # ↓ 半径 6-12 像素。
        r = rng.uniform(6.0, 12.0)
        # ↓ 黄色晕圈。
        ld.ellipse([x - r * 1.45, y - r * 1.45, x + r * 1.45, y + r * 1.45], fill=(214, 198, 92, 150))
        # ↓ 从外到内画同心圆，交替深浅，形成靶心轮纹。
        radii = [r, r * 0.76, r * 0.52, r * 0.28]
        # ↓ 交替使用三种颜色。
        colors = ["#6B3F1D", "#A9713C", "#4A2A12", "#2F1A0C"]
        # ↓ 逐个圆环。
        for index, rr in enumerate(radii):
            # ↓ 颜色抖动。
            color = _jitter(colors[index % len(colors)], rng, 10)
            # ↓ 画实心圆；后画的较小圆覆盖前一个，形成环状视觉。
            ld.ellipse([x - rr, y - rr, x + rr, y + rr], fill=color + (245,))
        # ↓ 中心点一个黑褐色小点。
        ld.ellipse([x - r * 0.12, y - r * 0.12, x + r * 0.12, y + r * 0.12], fill=(36, 20, 8, 250))


def _draw_grape_downy_mildew(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """葡萄霜霉病：叶正面大块黄色油渍斑 + 明显的白色霜状霉层。"""
    # ↓ 油渍斑数量 6-11 个。
    for _ in range(rng.randint(6, 11)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.62)
        # ↓ 斑块半径 8-16 像素，面积明显大于稻瘟病小点。
        radius = rng.uniform(8.0, 16.0)
        # ↓ 多边形状的黄色油渍斑。
        ld.polygon(_irregular_polygon(rng, x, y, radius), fill=(212, 200, 84, 175))
        # ↓ 部分病斑中心出现褐色坏死。
        if rng.random() < 0.5:
            # ↓ 较小的褐色多边形。
            ld.polygon(_irregular_polygon(rng, x, y, radius * 0.42), fill=(126, 88, 40, 195))
        # ↓ 在每个油渍斑周围再叠加一团白色霜霉，形成“黄斑 + 白霉”的组合特征。
        for _ in range(rng.randint(10, 22)):
            # ↓ 在斑块内部随机偏移。
            dx = rng.uniform(-radius, radius) * 0.9
            # ↓ 纵向偏移。
            dy = rng.uniform(-radius, radius) * 1.0
            # ↓ 白点半径。
            wr = rng.uniform(1.0, 2.4)
            # ↓ 高透明度白色。
            ld.ellipse([x + dx - wr, y + dy - wr, x + dx + wr, y + dy + wr],
                       fill=(250, 250, 242, rng.randint(110, 190)))
    # ↓ 全叶面再撒一层稀疏白色霉点，模拟叶背菌丝在正面的透出。
    for _ in range(rng.randint(120, 200)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.92)
        # ↓ 小点半径 0.7-1.8 像素。
        r = rng.uniform(0.7, 1.8)
        # ↓ 白色，透明度随机。
        ld.ellipse([x - r, y - r, x + r, y + r], fill=(250, 250, 242, rng.randint(60, 130)))


def _draw_potato_late_blight(ld: ImageDraw.ImageDraw, rng: random.Random, geom: dict) -> None:
    """马铃薯晚疫病：不规则水渍状暗斑，边缘有浅绿晕圈，潮湿时可见白霉。"""
    # ↓ 病斑数量 4-7 个。
    for _ in range(rng.randint(4, 7)):
        # ↓ 位置，偏向叶缘与叶尖（晚疫病常从边缘开始）。
        t = rng.uniform(0.15, 0.9)
        cx, cy = _center_at(geom, t)
        # ↓ 半宽。
        w = _leaf_width(t, geom["max_w"], False)
        # ↓ 横向偏移取较大值，靠近叶缘。
        x = cx + rng.uniform(-0.95, 0.95) * w
        # ↓ 斑块半径 7-16 像素。
        radius = rng.uniform(7.0, 16.0)
        # ↓ 先画浅绿/黄色晕圈。
        ld.polygon(_irregular_polygon(rng, x, cy, radius * 1.3), fill=(164, 184, 104, 130))
        # ↓ 再画暗绿色至黑褐色水渍状病斑。
        ld.polygon(_irregular_polygon(rng, x, cy, radius), fill=_jitter("#2F3A1B", rng, 12) + (245,))
        # ↓ 部分病斑中心更深，模拟组织坏死。
        if rng.random() < 0.6:
            # ↓ 内部不规则斑。
            ld.polygon(_irregular_polygon(rng, x, cy, radius * 0.55), fill=(26, 32, 16, 250))
    # ↓ 潮湿时叶背的白色霉层：在病斑附近撒白色小点。
    for _ in range(rng.randint(70, 130)):
        # ↓ 位置。
        x, y, _t = _sample_point(rng, geom, 0.9)
        # ↓ 半径。
        r = rng.uniform(0.5, 1.4)
        # ↓ 白色半透明。
        ld.ellipse([x - r, y - r, x + r, y + r], fill=(244, 244, 236, rng.randint(45, 120)))


# ↓ 类别到病斑绘制函数的映射；健康类不画病斑。
LESION_DRAWERS = {
    "rice_blast": _draw_rice_blast,
    "rice_bacterial_blight": _draw_rice_bacterial_blight,
    "wheat_rust": _draw_wheat_rust,
    "corn_leaf_spot": _draw_corn_leaf_spot,
    "tomato_early_blight": _draw_tomato_early_blight,
    "grape_downy_mildew": _draw_grape_downy_mildew,
    "potato_late_blight": _draw_potato_late_blight,
}


# ↑ 健康类不在此表中，绘制时直接跳过病斑图层。


def draw_sample(key: str, rng: random.Random, augment: bool = True) -> Image.Image:
    """绘制一张完整的“叶片 + 背景”图像，并可选执行数据增强。"""
    # ↓ 先画背景。
    img = _background(rng)
    # ↓ 再画叶片。
    leaf, geom = _make_leaf(rng, key)
    # ↓ 如果是病害类，创建病斑图层并调用对应绘制函数。
    if key in LESION_DRAWERS:
        # ↓ 透明病斑图层。
        lesions = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
        # ↓ 绘图句柄。
        ld = ImageDraw.Draw(lesions)
        # ↓ 调用该类的病斑函数。
        LESION_DRAWERS[key](ld, rng, geom)
        # ↓ 把病斑裁剪到叶片内并叠加。
        leaf = _clip_to_leaf(leaf, lesions)
    # ↓ 随机旋转叶片，模拟拍摄角度；背景保持水平。
    angle = rng.uniform(-26, 26)
    # ↓ 旋转叶片图层；expand=False 保持画布尺寸，边缘透明不影响背景。
    leaf = leaf.rotate(angle, resample=Image.BICUBIC, expand=False)
    # ↓ 随机平移，避免叶片永远在正中央。
    ox = int(rng.uniform(-10, 10))
    # ↓ 纵向偏移。
    oy = int(rng.uniform(-10, 10))
    # ↓ 把叶片叠加到背景上。
    img.alpha_composite(leaf, (ox, oy))
    # ↓ 如果启用增强，则做几何与光照扰动。
    if augment:
        # ↓ 几何与光照增强。
        img = _augment(img, rng)
    # ↓ 转 RGB，去掉 alpha 通道，得到最终三通道图像。
    return img.convert("RGB")


def _augment(img: Image.Image, rng: random.Random) -> Image.Image:
    """对整张图像执行缩放、旋转、亮度、对比度、色偏、模糊与噪声增强。"""
    # ↓ 原始尺寸。
    w, h = img.size
    # ↓ 随机缩放比例 0.92-1.08，模拟不同拍摄距离。
    scale = rng.uniform(0.92, 1.08)
    # ↓ 缩放后的尺寸。
    nw, nh = max(8, int(w * scale)), max(8, int(h * scale))
    # ↓ 缩放图像；BICUBIC 比最近邻更平滑。
    resized = img.resize((nw, nh), Image.BICUBIC)
    # ↓ 新画布，填充色取原图左上角，避免出现纯黑边。
    canvas = Image.new("RGBA", (w, h), img.getpixel((0, 0)))
    # ↓ 居中粘贴，超出部分自动裁掉。
    canvas.paste(resized, ((w - nw) // 2, (h - nh) // 2))
    # ↓ 随机旋转 -5 到 5 度，模拟手机轻微倾斜。
    canvas = canvas.rotate(rng.uniform(-5, 5), resample=Image.BICUBIC,
                           expand=False, fillcolor=img.getpixel((0, 0)))
    # ↓ 水平翻转：叶片病害左右对称，翻转不会改变类别，却能增加样本多样性。
    if rng.random() < 0.5:
        # ↓ 翻转。
        canvas = canvas.transpose(Image.FLIP_LEFT_RIGHT)
    # ↓ 转 NumPy 做像素级扰动。
    arr = np.asarray(canvas.convert("RGB"), dtype=np.float32)
    # ↓ 亮度系数 0.92-1.08。
    brightness = rng.uniform(0.92, 1.08)
    # ↓ 对比度系数 0.94-1.06。
    contrast = rng.uniform(0.94, 1.06)
    # ↓ 以 128 为中间灰计算对比度，避免整体变暗。
    arr = (arr - 128.0) * contrast + 128.0
    # ↓ 应用亮度。
    arr = arr * brightness
    # ↓ 逐通道色偏，模拟不同白平衡。
    gains = np.array([rng.uniform(0.97, 1.04), rng.uniform(0.98, 1.03), rng.uniform(0.97, 1.04)], dtype=np.float32)
    # ↓ 广播到三通道。
    arr = arr * gains.reshape(1, 1, 3)
    # ↓ 叠加高斯噪声，模拟传感器噪声。
    arr = arr + np.random.default_rng(rng.randint(0, 10 ** 6)).normal(0.0, rng.uniform(1.5, 5.0), size=arr.shape)
    # ↓ 裁剪到 0-255。
    arr = np.clip(arr, 0.0, 255.0)
    # ↓ 转回 PIL 图像。
    out = Image.fromarray(arr.astype(np.uint8), mode="RGB")
    # ↓ 10% 概率加轻微模糊，模拟对焦不准。
    if rng.random() < 0.10:
        # ↓ 高斯模糊。
        out = out.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.6)))
    # ↓ 返回增强后的图像。
    return out


def build_dataset(per_class: int = PER_CLASS, seed: int = SEED) -> tuple[np.ndarray, np.ndarray]:
    """生成完整数据集：每类 per_class 张 48×48×3 图像与整数标签。"""
    # ↓ 独立随机源，保证数据生成可复现。
    rng = random.Random(seed)
    # ↓ 图像列表。
    images: list[np.ndarray] = []
    # ↓ 标签列表。
    labels: list[int] = []
    # ↓ 逐类别生成。
    for index, key in enumerate(LABELS):
        # ↓ 生成 per_class 张。
        for _ in range(per_class):
            # ↓ 绘制并增强。
            image = draw_sample(key, rng, augment=True)
            # ↓ 缩放到网络输入尺寸；LANCZOS 在降采样时能更好保留小病斑细节。
            image = image.resize((INPUT_SIZE, INPUT_SIZE), Image.LANCZOS)
            # ↓ 转数组并调整为 (C,H,W)。
            arr = np.asarray(image, dtype=np.float64).transpose(2, 0, 1)
            # ↑ PIL 输出 (H,W,C)，SmallCNN 需要 (C,H,W)。
            # ↓ 追加图像。
            images.append(arr)
            # ↓ 追加标签。
            labels.append(index)
        # ↓ 打印进度。
        print(f"  generated {key:<22} {per_class} images")
    # ↓ 堆叠为 (N,3,48,48)。
    return np.stack(images), np.asarray(labels, dtype=int)


def stratified_split(y: np.ndarray, test_ratio: float = 0.2, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    """分层划分训练/测试集：每类按相同比例抽取，保证类别均衡。"""
    # ↓ 随机源。
    rng = np.random.default_rng(seed)
    # ↓ 训练索引。
    train_ids: list[int] = []
    # ↓ 测试索引。
    test_ids: list[int] = []
    # ↓ 逐类别处理。
    for label in np.unique(y):
        # ↓ 该类所有样本下标。
        ids = np.where(y == label)[0]
        # ↓ 打乱。
        rng.shuffle(ids)
        # ↓ 训练数量（至少 1）。
        cut = max(1, int(round(len(ids) * (1.0 - test_ratio))))
        # ↓ 前 cut 个进训练集。
        train_ids.extend(ids[:cut].tolist())
        # ↓ 其余进测试集。
        test_ids.extend(ids[cut:].tolist())
    # ↓ 打乱整体顺序，避免同类连续出现导致批次梯度偏置。
    rng.shuffle(train_ids)
    # ↓ 测试集同样打乱。
    rng.shuffle(test_ids)
    # ↓ 转数组返回。
    return np.asarray(train_ids, dtype=int), np.asarray(test_ids, dtype=int)


def count_parameters(model: SmallCNN) -> int:
    """统计模型可训练参数数量，用于在界面上展示模型规模。"""
    # ↓ 逐层累加权重与偏置元素个数。
    total = 0
    # ↓ 遍历参数表。
    for param, _grad in model._params():
        # ↓ 加上该参数的元素数。
        total += int(param.size)
    # ↓ 返回总数。
    return total


def main() -> int:
    """训练主流程：生成数据 → 训练 → 评估 → 保存权重、指标与示例图。"""
    # ↓ 开始计时。
    started = time.perf_counter()
    # ↓ 打印标题。
    print("=" * 70)
    print("Crop Doctor · SmallCNN training (48x48 RGB, 8 classes)")
    print("=" * 70)
    # ↓ 打印配置。
    print(f"classes={len(LABELS)} per_class={PER_CLASS} input={INPUT_SIZE}x{INPUT_SIZE}x3 "
          f"epochs={EPOCHS} batch={BATCH_SIZE} lr={LEARNING_RATE}")
    # ↓ 生成数据。
    print("[1/4] Generating synthetic leaf images with PIL ...")
    # ↓ 调用生成函数。
    X, y = build_dataset(PER_CLASS, SEED)
    # ↓ 打印数据形状。
    print(f"  dataset shape: {X.shape}, labels: {y.shape}")
    # ↓ 分层划分。
    train_ids, test_ids = stratified_split(y, 0.2, seed=7)
    # ↓ 训练集。
    X_train, y_train = X[train_ids], y[train_ids]
    # ↓ 测试集。
    X_test, y_test = X[test_ids], y[test_ids]
    # ↓ 打印划分结果。
    print(f"  train={len(X_train)}  test={len(X_test)}")
    # ↓ 构建模型。
    print("[2/4] Training convolutional network ...")
    # ↓ 8 类、3 通道 48×48；conv1=8、conv2=16 足以区分这些病斑模式。
    model = SmallCNN(in_shape=(3, INPUT_SIZE, INPUT_SIZE), n_classes=len(LABELS),
                     conv1=CONV1, conv2=CONV2, hidden=64, seed=SEED)
    # ↓ 训练。
    model.fit(X_train, y_train, epochs=EPOCHS, batch_size=BATCH_SIZE, lr=LEARNING_RATE, seed=SEED)
    # ↓ 打印每轮损失。
    for epoch, loss in enumerate(model.loss_history, 1):
        # ↓ 格式化输出。
        print(f"  epoch {epoch:02d}/{EPOCHS}  loss={loss:.4f}")
    # ↓ 评估。
    print("[3/4] Evaluating on held-out test split ...")
    # ↓ 预测概率。
    probs = model.predict_proba(X_test)
    # ↓ 预测类别。
    pred = np.argmax(probs, axis=1)
    # ↓ 准确率。
    acc = float(accuracy(y_test, pred))
    # ↓ 混淆矩阵。
    cm = confusion_matrix(y_test, pred, labels=list(range(len(LABELS))))
    # ↓ 每类报告。
    report = classification_report(y_test, pred, labels=list(range(len(LABELS))))
    # ↓ 打印总体准确率。
    print(f"  test accuracy = {acc * 100:.2f}%")
    # ↓ 打印每类指标。
    for index, key in enumerate(LABELS):
        # ↓ 取该类报告。
        row = report.get(str(index), {})
        # ↓ 打印。
        print(f"  {key:<22} precision={row.get('precision', 0):.3f} "
              f"recall={row.get('recall', 0):.3f} f1={row.get('f1', 0):.3f}")
    # ↓ 打印混淆矩阵。
    print("  confusion matrix (rows=true, cols=pred):")
    # ↓ 逐行。
    for row in cm:
        # ↓ 格式化。
        print("    " + " ".join(f"{int(v):3d}" for v in row))
    # ↓ 保存。
    print("[4/4] Saving weights, metrics and sample images ...")
    # ↓ 模型目录。
    model_dir = os.path.join(ROOT, "models")
    # ↓ 确保存在。
    os.makedirs(model_dir, exist_ok=True)
    # ↓ 示例图目录。
    sample_dir = os.path.join(model_dir, "samples")
    # ↓ 确保存在。
    os.makedirs(sample_dir, exist_ok=True)
    # ↓ 权重路径。
    npz_path = os.path.join(model_dir, "crop_cnn.npz")
    # ↓ 调用模型自带保存方法。
    model.save(npz_path)
    # ↓ 示例图使用独立随机源，保证每次训练生成的示例一致。
    sample_rng = random.Random(SEED + 2026)
    # ↓ 逐类生成示例图。
    for key in LABELS:
        # ↓ 绘制（关闭增强，让示例清晰展示病斑）。
        sample = draw_sample(key, sample_rng, augment=False)
        # ↓ 保存为 PNG。
        sample.save(os.path.join(sample_dir, key + ".png"))
    # ↓ 组装元数据。
    meta = {
        "name": "Crop leaf SmallCNN",
        "version": 1,
        "labels": LABELS,
        "classes": [
            {"key": key, "en": LABEL_NAMES[key]["en"], "zh": LABEL_NAMES[key]["zh"]}
            for key in LABELS
        ],
        "input_shape": [3, INPUT_SIZE, INPUT_SIZE],
        "conv1": CONV1,
        "conv2": CONV2,
        "hidden": 64,
        "epochs": EPOCHS,
        "batch_size": BATCH_SIZE,
        "learning_rate": LEARNING_RATE,
        "seed": SEED,
        "per_class": PER_CLASS,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "accuracy": round(acc, 4),
        "parameters": count_parameters(model),
        "loss_history": [round(float(v), 5) for v in model.loss_history],
        "confusion_matrix": [[int(v) for v in row] for row in cm],
        "per_class": [
            {
                "key": key,
                "en": LABEL_NAMES[key]["en"],
                "zh": LABEL_NAMES[key]["zh"],
                "precision": report.get(str(index), {}).get("precision", 0.0),
                "recall": report.get(str(index), {}).get("recall", 0.0),
                "f1": report.get(str(index), {}).get("f1", 0.0),
                "support": report.get(str(index), {}).get("support", 0),
            }
            for index, key in enumerate(LABELS)
        ],
        "augmentation": ["rotation", "scale", "translation", "flip", "brightness", "contrast", "channel gain",
                         "gaussian noise", "blur"],
        "architecture": "Conv3x3+ReLU+MaxPool -> Conv3x3+ReLU+MaxPool -> Flatten -> Dense -> Softmax",
        "training_seconds": round(time.perf_counter() - started, 2),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "Trained on procedurally generated leaf images; synthetic data cannot cover every real field condition.",
    }
    # ↓ 写元数据 JSON。
    with open(os.path.join(model_dir, "crop_meta.json"), "w", encoding="utf-8") as handle:
        # ↓ ensure_ascii=False 保留中文，indent=2 便于人工核对。
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    # ↓ 示例清单写入 data_seed，前端通过接口读取。
    manifest = {
        "version": 1,
        "generated_at": meta["generated_at"],
        "items": [
            {
                "key": key,
                "file": "models/samples/" + key + ".png",
                "name_en": LABEL_NAMES[key]["en"],
                "name_zh": LABEL_NAMES[key]["zh"],
                "true_class": key,
            }
            for key in LABELS
        ],
    }
    # ↓ 种子目录。
    seed_dir = os.path.join(ROOT, "data_seed")
    # ↓ 确保存在。
    os.makedirs(seed_dir, exist_ok=True)
    # ↓ 写清单。
    with open(os.path.join(seed_dir, "sample_manifest.json"), "w", encoding="utf-8") as handle:
        # ↓ 保留中文并缩进。
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    # ↓ 打印保存路径。
    print(f"  weights  -> {npz_path}")
    print(f"  metrics  -> {os.path.join(model_dir, 'crop_meta.json')}")
    print(f"  samples  -> {sample_dir}")
    print(f"  manifest -> {os.path.join(seed_dir, 'sample_manifest.json')}")
    # ↓ 打印总耗时与准确率。
    print(f"Done in {meta['training_seconds']}s. accuracy={acc * 100:.2f}% params={meta['parameters']}")
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 只有直接运行脚本时才训练，被 import 时不会执行训练。
if __name__ == "__main__":
    # ↓ 用 SystemExit 传递退出码，方便构建脚本判断。
    raise SystemExit(main())
