# -*- coding: utf-8 -*-
"""
train_access.py —— 无障碍导航项目的模型训练脚本。

本脚本完成三件事：
1. 用 Pillow 程序化绘制 6 类街景小图（畅通 / 台阶 / 施工 / 滑板车 / 路面不平 / 人群），
   不依赖任何联网下载，保证离线可复现；
2. 用 app/core/cnn.py 里纯 NumPy 的 SmallCNN 训练 48×48 RGB 分类器，
   保存权重 obstacle_cnn.npz 与评估指标 obstacle_meta.json；
3. 预计算“无障碍代价权重”：按轮椅 / 低视力两套画像生成合成样本，
   用线性回归拟合各类惩罚项的系数，并落盘 access_cost.json 供路由规划使用。

运行方式：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_access.py
"""
from __future__ import annotations  # ↑ 延迟类型注解，保持脚本在旧解释器上也能导入。

import json  # ↑ 读写 JSON（标签、指标、代价权重）。
import math  # ↑ 计算夹角与统计量。
import os  # ↑ 路径拼接与目录创建。
import sys  # ↑ 修改模块搜索路径，导入 app.core。
import time  # ↑ 记录训练耗时，写入模型卡片。

import numpy as np  # ↑ 合成图像噪声、数组运算与指标统计。
from PIL import Image, ImageDraw, ImageFilter  # ↑ 程序化绘制街景与轻度模糊。

# ↓ 项目根目录：本文件位于 <根>/ml/train_access.py，向上一级即根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录加入 sys.path，脚本直接运行时才能 import app.core。
sys.path.insert(0, ROOT)

# ↓ 导入平台自带的卷积网络实现（im2col + 动量 SGD）。
from app.core.cnn import SmallCNN  # noqa: E402  ↑ noqa 表示导入位置靠后是有意为之。
# ↓ 导入经典机器学习工具：PCA 主成份、KNN 基线、线性回归与评估函数。
from app.core import ml  # noqa: E402

# ↓ 图像边长：48×48 在细节与训练速度之间折中，符合课程建议的 32 或 48。
SIZE = 48
# ↓ 随机种子：固定后每次生成的数据与训练结果可复现。
SEED = 42
# ↓ 每个类别的样本数：6 类 × 110 张 = 660 张，训练在两分钟内完成。
PER_CLASS = 110
# ↓ 训练轮数：小数据量下 8 轮足以收敛，再多人容易过拟合。
EPOCHS = 8
# ↓ 批大小：16 兼顾梯度稳定性与 NumPy 矩阵效率。
BATCH = 16
# ↓ 学习率：动量 SGD 的常用起点。
LR = 0.01

# ↓ 数据与模型输出目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型目录。
MODEL_DIR = os.path.join(ROOT, "models")


def _rng(seed: int) -> np.random.Generator:
    """返回 NumPy 随机数生成器：统一使用 Generator 接口，避免旧式全局随机状态。"""
    # ↓ default_rng 支持可复现的 PCG64 算法。
    return np.random.default_rng(seed)


def _pick(rng: np.random.Generator, items):
    """从序列中随机取一个元素：把“随机选择”集中封装，方便统一维护。"""
    # ↓ 随机整数下标。
    return items[int(rng.integers(0, len(items)))]


def _draw_background(draw: ImageDraw.ImageDraw, rng: np.random.Generator) -> int:
    """绘制天空、建筑、马路与人行道，返回地平线纵坐标。

    所有类别共享同一套背景，分类器必须依赖“障碍物形状与颜色”而不是背景差异，
    这样训练出的模型才具有迁移意义。
    """
    # ↓ 地平线位置在 16-22 之间浮动，制造视角差异。
    horizon = int(rng.integers(16, 23))
    # ↓ 天空颜色：晴天蓝、阴天灰、黄昏橙三种。
    sky = _pick(rng, [(176, 205, 232), (198, 205, 214), (226, 196, 170)])
    # ↓ 填充天空矩形。
    draw.rectangle([0, 0, SIZE, horizon], fill=sky)
    # ↓ 建筑轮廓：3-5 栋，宽度随机。
    x = -2
    # ↓ 逐个建筑。
    while x < SIZE:
        # ↓ 建筑宽度。
        w = int(rng.integers(6, 13))
        # ↓ 建筑高度。
        h = int(rng.integers(5, 13))
        # ↓ 建筑颜色：灰蓝、米色、砖色。
        col = _pick(rng, [(120, 128, 138), (168, 158, 146), (150, 120, 110)])
        # ↓ 建筑矩形（从地平线向上）。
        draw.rectangle([x, horizon - h, x + w, horizon], fill=col)
        # ↓ 窗户：两列小方块，增加纹理。
        for wx in range(x + 2, x + w - 1, 4):
            # ↓ 窗户纵坐标。
            for wy in range(horizon - h + 2, horizon - 1, 4):
                # ↓ 亮窗概率 60%。
                if rng.random() < 0.6:
                    # ↓ 画窗。
                    draw.rectangle([wx, wy, wx + 1, wy + 1], fill=(240, 226, 170))
        # ↓ 下一栋。
        x += w + int(rng.integers(1, 4))
    # ↓ 马路：地平线以下整体铺沥青灰。
    draw.rectangle([0, horizon, SIZE, SIZE], fill=(86, 88, 92))
    # ↓ 路面随机颗粒：模拟沥青纹理。
    for _ in range(220):
        # ↓ 随机点。
        px, py = int(rng.integers(0, SIZE)), int(rng.integers(horizon, SIZE))
        # ↓ 灰度扰动。
        v = int(rng.integers(70, 105))
        # ↓ 单像素点。
        draw.point((px, py), fill=(v, v, v))
    # ↓ 人行道梯形：远处窄、近处宽，形成透视。
    draw.polygon([(int(SIZE * 0.28), horizon), (int(SIZE * 0.72), horizon), (SIZE, SIZE), (0, SIZE)],
                 fill=(176, 174, 168))
    # ↓ 路缘石：在梯形左右各画一条浅色线。
    draw.line([(int(SIZE * 0.28), horizon), (0, SIZE)], fill=(214, 212, 206), width=2)
    # ↓ 右侧路缘。
    draw.line([(int(SIZE * 0.72), horizon), (SIZE, SIZE)], fill=(214, 212, 206), width=2)
    # ↓ 人行道砖缝：若干水平短线。
    for i in range(6):
        # ↓ 纵坐标按透视递增。
        y = horizon + int((SIZE - horizon) * (i + 1) / 7)
        # ↓ 横线。
        draw.line([(0, y), (SIZE, y)], fill=(162, 160, 154), width=1)
    # ↓ 返回地平线，供前景绘制参考。
    return horizon


def _draw_person(draw: ImageDraw.ImageDraw, cx: int, base: int, scale: float, color):
    """画一个简化的人形剪影：圆头 + 肩部梯形 + 躯干。

    参数 scale 控制近大远小；颜色随机，模拟不同衣着。
    """
    # ↓ 头部半径。
    head = max(2, int(3 * scale))
    # ↓ 肩膀宽度。
    shoulder = max(3, int(5 * scale))
    # ↓ 身体高度。
    body = max(4, int(9 * scale))
    # ↓ 头部（圆形）。
    draw.ellipse([cx - head, base - body - head * 2, cx + head, base - body], fill=color)
    # ↓ 肩部与躯干（梯形）。
    draw.polygon([(cx - shoulder, base), (cx + shoulder, base), (cx + head, base - body), (cx - head, base - body)],
                 fill=color)
    # ↓ 返回绘制完成。
    return


def _draw_scooter_icon(draw: ImageDraw.ImageDraw, cx: int, base: int, scale: float, color):
    """画一辆停放的电动滑板车：踏板、立杆、车把与两个轮子。"""
    # ↓ 轮子半径。
    wheel = max(1, int(2 * scale))
    # ↓ 踏板长度。
    deck = max(5, int(9 * scale))
    # ↓ 踏板矩形。
    draw.rounded_rectangle([cx - deck // 2, base - wheel, cx + deck // 2, base], radius=2, fill=color)
    # ↓ 立杆：从左前方斜向右上。
    draw.line([(cx + deck // 2 - 1, base - wheel), (cx + deck // 2 + int(3 * scale), base - int(14 * scale))],
              fill=color, width=max(2, int(1.6 * scale)))
    # ↓ 车把横线。
    hx = cx + deck // 2 + int(3 * scale)
    # ↓ 车把纵坐标。
    hy = base - int(14 * scale)
    # ↓ 画车把。
    draw.line([(hx - int(3 * scale), hy), (hx + int(3 * scale), hy)], fill=color, width=2)
    # ↓ 前轮。
    draw.ellipse([cx + deck // 2 - wheel, base - wheel * 2, cx + deck // 2 + wheel, base], outline=(30, 30, 30),
                 width=1)
    # ↓ 后轮。
    draw.ellipse([cx - deck // 2 - wheel, base - wheel * 2, cx - deck // 2 + wheel, base], outline=(30, 30, 30),
                 width=1)
    # ↓ 返回。
    return


def _draw_cone(draw: ImageDraw.ImageDraw, cx: int, base: int, scale: float):
    """画一个橙色施工锥：三角形锥体 + 深色底座 + 白色反光带。"""
    # ↓ 锥体底宽。
    half = max(3, int(4 * scale))
    # ↓ 锥体高。
    height = max(6, int(9 * scale))
    # ↓ 底座矩形。
    draw.rectangle([cx - half - 1, base - 2, cx + half + 1, base], fill=(60, 55, 50))
    # ↓ 锥体三角形。
    draw.polygon([(cx - half, base - 2), (cx + half, base - 2), (cx, base - height)], fill=(232, 112, 32))
    # ↓ 白色反光带：在锥体中部画一条横线。
    band = base - int(height * 0.62)
    # ↓ 用梯形近似反光带。
    draw.polygon([(cx - int(half * 0.55), band), (cx + int(half * 0.55), band), (cx + int(half * 0.45), band + 2),
                  (cx - int(half * 0.45), band + 2)], fill=(245, 244, 238))
    # ↓ 返回。
    return


def _draw_clear(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """畅通类：只画盲道与路边设施，不放任何阻碍物。"""
    # ↓ 盲道从画面底部延伸到地平线附近，宽度随透视变化。
    for i in range(9):
        # ↓ 按透视插值。
        t = i / 8.0
        # ↓ 纵坐标。
        y = int(SIZE - 1 - t * (SIZE - horizon - 4))
        # ↓ 半宽。
        half = int(7 - 4 * t)
        # ↓ 中心。
        cx = SIZE // 2
        # ↓ 黄色导盲砖。
        draw.rectangle([cx - half, y - 2, cx + half, y], fill=(214, 178, 64))
    # ↓ 左侧路灯杆。
    draw.line([(3, SIZE), (5, horizon + 2)], fill=(70, 70, 74), width=2)
    # ↓ 灯头。
    draw.ellipse([2, horizon, 8, horizon + 4], fill=(88, 88, 92))
    # ↓ 右侧垃圾桶，远离主通道。
    draw.rectangle([SIZE - 5, SIZE - 9, SIZE - 2, SIZE - 1], fill=(58, 94, 74))
    # ↓ 返回。
    return


def _draw_stairs(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """台阶类：用交替的明暗横带表现踏步与踢面，并加扶手。"""
    # ↓ 台阶从地平线下方 6 像素处开始。
    top = horizon + 5
    # ↓ 共 5 级。
    for i in range(5):
        # ↓ 每级高度递增，形成近大远小。
        y0 = top + i * 4
        # ↓ 踏步表面（亮）。
        draw.rectangle([5, y0, SIZE - 5, y0 + 3], fill=(198, 194, 186))
        # ↓ 踢面阴影（暗）。
        draw.rectangle([5, y0 + 3, SIZE - 5, y0 + 5], fill=(112, 108, 102))
        # ↓ 台阶边缘高光线。
        draw.line([(5, y0 + 3), (SIZE - 5, y0 + 3)], fill=(226, 222, 214), width=1)
    # ↓ 左侧扶手：一条斜线 + 两根立柱。
    draw.line([(7, top - 2), (11, SIZE - 2)], fill=(64, 66, 72), width=2)
    # ↓ 右侧扶手。
    draw.line([(SIZE - 7, top - 2), (SIZE - 11, SIZE - 2)], fill=(64, 66, 72), width=2)
    # ↓ 返回。
    return


def _draw_construction(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """施工类：橙色围挡 + 白色斜纹 + 2-3 个施工锥。"""
    # ↓ 围挡高度。
    height = int(rng.integers(9, 14))
    # ↓ 围挡上边。
    top = horizon + 8
    # ↓ 围挡主体：橙色横条。
    draw.rectangle([3, top, SIZE - 3, top + height], fill=(226, 118, 36))
    # ↓ 白色斜纹：用平行四边形近似。
    for x in range(0, SIZE, 8):
        # ↓ 斜纹四点。
        draw.polygon([(x, top + height), (x + 4, top + height), (x + 10, top), (x + 6, top)], fill=(246, 242, 232))
    # ↓ 围挡底座。
    draw.rectangle([3, top + height, SIZE - 3, top + height + 2], fill=(88, 82, 74))
    # ↓ 两个或三个施工锥。
    for i in range(int(rng.integers(2, 4))):
        # ↓ 横向位置。
        cx = int(rng.integers(8, SIZE - 8))
        # ↓ 锥体位置略低于围挡。
        _draw_cone(draw, cx, SIZE - 2 - i * 3, 1.1 + 0.2 * rng.random())
    # ↓ 返回。
    return


def _draw_scooter(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """滑板车类：在通道中央或偏侧画 1-2 辆停放滑板车。"""
    # ↓ 第一辆。
    _draw_scooter_icon(draw, int(rng.integers(14, 24)), SIZE - 3, 1.3, (18, 122, 116))
    # ↓ 70% 概率画第二辆，制造“并排占道”的视觉。
    if rng.random() < 0.7:
        # ↓ 第二辆颜色偏深。
        _draw_scooter_icon(draw, int(rng.integers(28, 38)), SIZE - 6, 1.0, (34, 72, 96))
    # ↓ 返回。
    return


def _draw_uneven(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """路面不平类：补丁多边形 + 裂缝折线 + 坑洞。"""
    # ↓ 3-5 块深浅不一的补丁。
    for _ in range(int(rng.integers(3, 6))):
        # ↓ 中心点。
        cx = int(rng.integers(4, SIZE - 4))
        cy = int(rng.integers(horizon + 4, SIZE - 2))
        # ↓ 半径。
        rx = int(rng.integers(3, 9))
        ry = int(rng.integers(2, 6))
        # ↓ 补丁颜色。
        col = _pick(rng, [(140, 136, 128), (122, 118, 110), (154, 150, 142)])
        # ↓ 画椭圆补丁。
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=col, outline=(104, 100, 94))
    # ↓ 2-3 条裂缝：折线由多个随机点组成。
    for _ in range(int(rng.integers(2, 4))):
        # ↓ 起点。
        x = int(rng.integers(2, SIZE - 2))
        y = int(rng.integers(horizon + 2, SIZE - 2))
        # ↓ 逐段延伸。
        for _step in range(4):
            # ↓ 下一段偏移。
            nx = max(0, min(SIZE - 1, x + int(rng.integers(-3, 4))))
            ny = max(0, min(SIZE - 1, y + int(rng.integers(1, 4))))
            # ↓ 画线。
            draw.line([(x, y), (nx, ny)], fill=(52, 50, 48), width=1)
            # ↓ 前进。
            x, y = nx, ny
    # ↓ 一个深色坑洞。
    px = int(rng.integers(6, SIZE - 6))
    # ↓ 坑洞纵向位置。
    py = int(rng.integers(horizon + 6, SIZE - 3))
    # ↓ 椭圆坑洞。
    draw.ellipse([px - 3, py - 2, px + 3, py + 2], fill=(52, 50, 48))
    # ↓ 返回。
    return


def _draw_crowd(draw: ImageDraw.ImageDraw, rng: np.random.Generator, horizon: int) -> None:
    """人群类：3-6 个人形剪影，近处大、远处小。"""
    # ↓ 人数。
    count = int(rng.integers(3, 7))
    # ↓ 逐个绘制。
    for i in range(count):
        # ↓ 横向位置分散。
        cx = int(rng.integers(5, SIZE - 5))
        # ↓ 越靠后（i 小）越小。
        scale = 0.8 + 0.25 * (i % 3) + 0.3 * rng.random()
        # ↓ 基线位置。
        base = SIZE - 1 - int(rng.integers(0, 8))
        # ↓ 颜色：深色外套为主。
        col = _pick(rng, [(38, 42, 52), (62, 48, 44), (44, 58, 60), (70, 64, 58)])
        # ↓ 画人。
        _draw_person(draw, cx, base, scale, col)
    # ↓ 返回。
    return


# ↓ 类别键与绘制函数的映射：新增类别时只需在这里登记。
DRAWERS = {
    "clear": _draw_clear,
    "stairs": _draw_stairs,
    "construction": _draw_construction,
    "scooter": _draw_scooter,
    "uneven": _draw_uneven,
    "crowd": _draw_crowd,
}


def synthesize(key: str, rng: np.random.Generator) -> Image.Image:
    """合成一张 48×48 街景图：背景 + 类别前景 + 噪声与轻微模糊。"""
    # ↓ 创建 RGB 画布。
    img = Image.new("RGB", (SIZE, SIZE), (120, 120, 120))
    # ↓ 画笔。
    draw = ImageDraw.Draw(img)
    # ↓ 画共享背景并拿到地平线。
    horizon = _draw_background(draw, rng)
    # ↓ 按类别调用对应前景绘制函数。
    DRAWERS[key](draw, rng, horizon)
    # ↓ 轻微模糊：让边缘更接近相机成像，防止模型只记住锐利像素。
    img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
    # ↓ 转数组并叠加高斯噪声。
    arr = np.asarray(img, dtype=np.float64)
    # ↑ 噪声标准差随机，模拟不同光照与传感器。
    arr += rng.normal(0, 6.0, arr.shape)
    # ↓ 亮度随机缩放，扩大光照变化。
    arr *= float(rng.uniform(0.88, 1.12))
    # ↓ 截断到合法像素范围并转回图像。
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    # ↓ 返回。
    return img


def build_dataset(classes: list[str]) -> tuple[np.ndarray, np.ndarray, list[Image.Image]]:
    """生成全部样本，返回 (X, y, 预览图列表)。X 形状 (N,3,48,48)。"""
    # ↓ 随机数。
    rng = _rng(SEED)
    # ↓ 样本列表。
    images: list[Image.Image] = []
    # ↓ 标签列表。
    labels: list[int] = []
    # ↓ 每类生成 PER_CLASS 张。
    for index, key in enumerate(classes):
        # ↓ 独立子种子：某一类改动不会影响其它类的随机序列。
        sub = _rng(SEED + 1000 + index)
        # ↓ 逐张生成。
        for _ in range(PER_CLASS):
            # ↓ 合成。
            img = synthesize(key, sub)
            # ↓ 保存。
            images.append(img)
            # ↓ 标签为类别下标。
            labels.append(index)
    # ↓ 转成 CNN 需要的 (N,C,H,W) 张量；这里用 float64 0-255，fit 内部会自动归一化。
    X = np.stack([np.asarray(im, dtype=np.float64).transpose(2, 0, 1) for im in images])
    # ↓ 标签数组。
    y = np.asarray(labels, dtype=int)
    # ↓ 返回。
    return X, y, images


def pca_baseline(images: list[Image.Image], y: np.ndarray) -> dict:
    """PCA + KNN 基线：先降维再分类，用来证明 CNN 的收益与 PCA 的压缩效果。

    为什么用 16×16 灰度：3072 维 RGB 直接做 PCA 需要 3072×3072 协方差矩阵，
    在普通笔记本上过慢；缩到 256 维既保留结构，又让特征值分解只需毫秒级。
    """
    # ↓ 缩放到 16×16 并转灰度，展平成 256 维。
    feats = np.stack([np.asarray(im.convert("L").resize((16, 16)), dtype=np.float64).reshape(-1) for im in images])
    # ↓ 标准化，消除亮度整体差异。
    Xs, mean, std = ml.standardize(feats)
    # ↑ 保存均值与标准差仅用于说明，训练脚本内不参与预测。
    # ↓ 划分训练/测试集，test_size=0.2 与 CNN 评估保持一致。
    X_tr, X_te, y_tr, y_te = ml.train_test_split(Xs, y, test_size=0.2, seed=SEED)
    # ↓ 12 个主成份：足够覆盖大部分方差，又远小于 256 维。
    pca = ml.PCA(n_components=12)
    # ↓ 在训练集上拟合并投影。
    Z_tr = pca.fit_transform(X_tr)
    # ↓ 测试集只投影。
    Z_te = pca.transform(X_te)
    # ↓ KNN 分类器。
    knn = ml.KNN(k=5).fit(Z_tr, y_tr)
    # ↓ 预测。
    pred = knn.predict(Z_te)
    # ↓ 返回准确率与解释方差。
    return {
        "accuracy": round(float(ml.accuracy(y_te, pred)), 4),
        "components": 12,
        "explained_variance": round(float(pca.explained_variance_ratio.sum()), 4),
        "feature_dim": 256,
    }


def build_cost_weights(classes: list[str]) -> dict:
    """生成无障碍代价权重表与线性回归校准结果。

    代价模型（每条路段）：
        cost = distance × surface × slope_factor × width_factor
               + steps × step_penalty + crossing_penalty + crowd_penalty - tactile_discount
    其中“禁行”由 max_slope / max_steps / min_width 三个硬约束先判断。
    为了让权重不是凭空写死，本函数在网格上采样并拟合线性回归，报告 R²。
    """
    # ↓ 两套画像的硬约束与软权重。
    profiles = {
        "wheelchair": {
            "max_slope": 8.0,  # 最大可通行坡度（度）。
            "max_steps": 0,  # 任何台阶都不可通行。
            "min_width": 0.9,  # 最小净宽（米）。
            "slope_free": 2.0,  # 2 度以内不额外惩罚。
            "slope_weight": 0.18,  # 每超 1 度的乘法惩罚。
            "width_penalty": 1.45,  # 窄于 min_width 时的乘法惩罚。
            "step_penalty": 999.0,  # 台阶惩罚（等价于禁行）。
            "crossing_penalty": 1.05,  # 过街的乘数。
            "crowd_penalty": 1.15,  # 人群路段的乘数。
            "tactile_discount": 0.95,  # 盲道路段的乘数（轮椅影响较小）。
            "surface": {"asphalt": 1.0, "concrete": 1.0, "paved": 1.02, "brick": 1.12,
                        "stone": 1.25, "cobble": 1.45, "gravel": 1.6, "lift": 0.15},
            "speed": 65.0,  # 米/分钟。
        },
        "low_vision": {
            "max_slope": 14.0,
            "max_steps": 40,
            "min_width": 0.7,
            "slope_free": 3.0,
            "slope_weight": 0.06,
            "width_penalty": 1.12,
            "step_penalty": 6.0,
            "crossing_penalty": 1.25,
            "crowd_penalty": 1.10,
            "tactile_discount": 0.85,
            "surface": {"asphalt": 1.0, "concrete": 1.0, "paved": 1.0, "brick": 1.08,
                        "stone": 1.15, "cobble": 1.25, "gravel": 1.35, "lift": 0.2},
            "speed": 55.0,
        },
    }
    # ↓ 特征名：与线性回归的输入列一一对应；后两列是交互项，用来捕捉“又陡又窄”的叠加效应。
    feature_names = ["slope_excess", "width_deficit", "steps", "surface_excess", "crossing", "crowd", "tactile",
                     "slope_x_width", "slope_x_surface"]
    # ↓ 拟合结果容器。
    fits = {}
    # ↓ 网格采样：每个画像 500 条随机路段。
    grid_rng = _rng(SEED + 77)
    # ↓ 逐画像拟合。
    for profile, spec in profiles.items():
        # ↓ 特征矩阵。
        rows = []
        # ↓ 目标值（相对距离的代价倍数）。
        targets = []
        # ↓ 采样。
        for _ in range(600):
            # ↓ 坡度在画像允许范围内均匀取值：轮椅 0-8 度，低视力 0-14 度。
            slope = float(grid_rng.uniform(0, spec["max_slope"]))
            # ↓ 宽度从最小净宽到 4 米：保证样本都满足硬约束。
            width = float(grid_rng.uniform(spec["min_width"], 4.0))
            # ↓ 台阶数：轮椅恒为 0，低视力取 0-20 级。
            steps = 0 if spec["max_steps"] == 0 else int(grid_rng.integers(0, 21))
            # ↓ 随机路面类型。
            surface = _pick(grid_rng, ["asphalt", "paved", "brick", "stone", "cobble", "gravel"])
            # ↓ 过街、人群、盲道三个布尔量。
            crossing = float(grid_rng.random() < 0.25)
            # ↓ 人群。
            crowd = float(grid_rng.random() < 0.25)
            # ↓ 盲道。
            tactile = float(grid_rng.random() < 0.35)
            # ↓ 计算特征。
            rows.append([
                max(0.0, slope - spec["slope_free"]),
                max(0.0, 1.2 - width),
                float(steps),
                float(spec["surface"][surface] - 1.0),
                crossing,
                crowd,
                tactile,
                max(0.0, slope - spec["slope_free"]) * max(0.0, 1.2 - width),
                max(0.0, slope - spec["slope_free"]) * float(spec["surface"][surface] - 1.0),
            ])
            # ↓ 计算规则目标：与路由使用的公式保持一致。
            multiplier = 1.0
            # ↓ 坡度因子。
            multiplier *= 1.0 + spec["slope_weight"] * max(0.0, slope - spec["slope_free"])
            # ↓ 宽度因子。
            if width < 1.2:
                # ↓ 按缺口线性放大。
                multiplier *= 1.0 + 0.4 * (1.2 - width)
            # ↓ 路面因子。
            multiplier *= spec["surface"][surface]
            # ↓ 过街与人群。
            multiplier *= spec["crossing_penalty"] if crossing else 1.0
            # ↓ 人群。
            multiplier *= spec["crowd_penalty"] if crowd else 1.0
            # ↓ 盲道折扣。
            multiplier *= spec["tactile_discount"] if tactile else 1.0
            # ↓ 台阶按距离比例折算（每级固定米数）。
            multiplier += (steps * spec["step_penalty"]) / 60.0
            # ↓ 记录目标。
            targets.append(multiplier)
        # ↓ 转数组。
        X = np.asarray(rows, dtype=np.float64)
        # ↓ 标签。
        y = np.asarray(targets, dtype=np.float64)
        # ↓ 线性回归（拟合截距，交互项让乘法结构可以被近似表达）。
        reg = ml.LinearRegression(fit_intercept=True).fit(X, y)
        # ↓ R² 越接近 1，说明“各惩罚项可加”的假设越合理。
        r2 = float(reg.score(X, y))
        # ↓ 保存系数。
        fits[profile] = {
            "r2": round(r2, 4),
            "coef": [round(float(c), 4) for c in reg.coef],
            "samples": int(len(X)),
        }
    # ↓ 生成可读的查表：坡度、宽度、台阶三个维度。
    table = {}
    # ↓ 逐画像。
    for profile, spec in profiles.items():
        # ↓ 坡度桶。
        slope_buckets = {}
        # ↓ 0-15 步长 1。
        for slope in range(0, 16):
            # ↓ 倍数（仅坡度项）。
            slope_buckets[str(slope)] = round(1.0 + spec["slope_weight"] * max(0.0, slope - spec["slope_free"]), 3)
        # ↓ 宽度桶。
        width_buckets = {}
        # ↓ 0.7-2.0 步长 0.1。
        for w in [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6, 2.0]:
            # ↓ 倍数。
            width_buckets[str(w)] = round(1.0 + 0.4 * max(0.0, 1.2 - w), 3)
        # ↓ 台阶桶。
        step_buckets = {}
        # ↓ 常见台阶数。
        for s in [0, 1, 3, 5, 8, 12, 20]:
            # ↓ 每级折算米数。
            step_buckets[str(s)] = round(s * spec["step_penalty"], 1)
        # ↓ 汇总。
        table[profile] = {"slope": slope_buckets, "width": width_buckets, "steps": step_buckets}
    # ↓ 返回完整权重文件内容。
    return {
        "profiles": profiles,
        "feature_names": feature_names,
        "fits": fits,
        "table": table,
        "classes": classes,
        "formula": "cost = distance * surface * slope_factor * width_factor + steps * step_penalty + crossing + crowd - tactile_discount",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main() -> int:
    """训练入口：生成数据 → 训练 CNN → 评估 → 保存模型与权重。"""
    # ↓ 确保输出目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 读取标签文件，保证类别顺序与前端一致。
    with open(os.path.join(SEED_DIR, "obstacle_labels.json"), "r", encoding="utf-8") as fh:
        # ↓ 解析。
        label_data = json.load(fh)
    # ↓ 类别键列表。
    classes = [item["key"] for item in label_data["classes"]]
    # ↓ 打印进度。
    print("[1/4] Synthesising street images ...")
    # ↓ 计时。
    t0 = time.time()
    # ↓ 生成数据。
    X, y, images = build_dataset(classes)
    # ↓ 打印规模与耗时。
    print("      %d images, %d classes, %.1fs" % (len(X), len(classes), time.time() - t0))
    # ↓ 划分训练/测试集（固定种子保证可复现）。
    X_tr, X_te, y_tr, y_te = ml.train_test_split(X, y, test_size=0.2, seed=SEED)
    # ↓ 打印划分。
    print("      train=%d test=%d" % (len(X_tr), len(X_te)))
    # ↓ 打印开始训练。
    print("[2/4] Training SmallCNN (48x48 RGB) ...")
    # ↓ 记录训练开始。
    t1 = time.time()
    # ↓ 构建网络：3 通道、48×48、6 类；通道数 8/16 已足够。
    net = SmallCNN(in_shape=(3, SIZE, SIZE), n_classes=len(classes), conv1=8, conv2=16, hidden=64, seed=SEED)
    # ↓ 训练。
    net.fit(X_tr, y_tr, epochs=EPOCHS, batch_size=BATCH, lr=LR, seed=SEED)
    # ↓ 训练耗时。
    train_seconds = time.time() - t1
    # ↓ 打印。
    print("      done in %.1fs, final loss %.4f" % (train_seconds, net.loss_history[-1] if net.loss_history else 0.0))
    # ↓ 在测试集上预测。
    proba = net.predict_proba(X_te)
    # ↓ 取最大概率类别。
    pred = np.argmax(proba, axis=1)
    # ↓ 准确率。
    acc = float(ml.accuracy(y_te, pred))
    # ↓ 混淆矩阵（行=真实，列=预测）。
    cm = ml.confusion_matrix(y_te, pred, labels=list(range(len(classes))))
    # ↓ 分类报告（精确率/召回率/F1）。
    report = ml.classification_report(y_te, pred, labels=list(range(len(classes))))
    # ↓ 打印准确率。
    print("[3/4] Test accuracy: %.4f" % acc)
    # ↓ 保存权重。
    net.save(os.path.join(MODEL_DIR, "obstacle_cnn.npz"))
    # ↓ 保存一张示例图（施工类），供前端“试用示例”与报告使用。
    sample_index = classes.index("construction") * PER_CLASS
    # ↓ 保存第一张施工图。
    images[sample_index].save(os.path.join(MODEL_DIR, "sample_street.png"))
    # ↓ PCA 基线。
    print("[4/4] PCA + KNN baseline ...")
    # ↓ 计算基线结果。
    baseline = pca_baseline(images, y)
    # ↓ 打印。
    print("      PCA(12)+KNN accuracy=%.4f, explained variance=%.4f" % (
        baseline["accuracy"], baseline["explained_variance"]))
    # ↓ 生成代价权重。
    cost = build_cost_weights(classes)
    # ↓ 写入文件。
    with open(os.path.join(MODEL_DIR, "access_cost.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；indent 便于人工检查。
        json.dump(cost, fh, ensure_ascii=False, indent=2)
    # ↓ 组装模型卡片（指标 + 训练配置）。
    meta = {
        "name": "Obstacle SmallCNN",
        "task": "6-class street obstacle classification",
        "classes": classes,
        "image_size": SIZE,
        "channels": 3,
        "architecture": "Conv(8,3x3)-ReLU-MaxPool-Conv(16,3x3)-ReLU-MaxPool-Dense(64)-Softmax",
        "parameters": int(
            net.conv1.W.size + net.conv1.b.size + net.conv2.W.size + net.conv2.b.size + net.fc.W.size + net.fc.b.size),
        "samples": int(len(X)),
        "train_samples": int(len(X_tr)),
        "test_samples": int(len(X_te)),
        "epochs": EPOCHS,
        "batch_size": BATCH,
        "learning_rate": LR,
        "optimizer": "momentum SGD (0.9)",
        "accuracy": round(acc, 4),
        "confusion_matrix": cm.tolist(),
        "report": report,
        "loss_history": [round(float(v), 4) for v in net.loss_history],
        "training_seconds": round(train_seconds, 2),
        "pca_baseline": baseline,
        "seed": SEED,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    # ↓ 写入模型卡片。
    with open(os.path.join(MODEL_DIR, "obstacle_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    # ↓ 输出文件清单与大小，方便核对。
    print("Saved models/obstacle_cnn.npz (%d KB)" % (
            os.path.getsize(os.path.join(MODEL_DIR, "obstacle_cnn.npz")) // 1024))
    # ↓ 打印完成。
    print("Saved models/obstacle_meta.json, models/access_cost.json, models/sample_street.png")
    # ↓ 返回成功。
    return 0


# ↓ 直接运行脚本时执行 main；被 import 时不训练，避免副作用。
if __name__ == "__main__":
    # ↓ sys.exit 让退出码传递给 shell。
    sys.exit(main())
