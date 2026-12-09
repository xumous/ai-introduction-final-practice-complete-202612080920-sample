# -*- coding: utf-8 -*-
# ↑ 文件编码声明：脚本包含大量中文注释与打印信息，必须保证 UTF-8。
"""
train_ar.py —— 为“历史景点 AR 讲解员”训练小型残差网络（SmallResNet）。

为什么这样设计：
1. 课程要求模型在构建期训练完成，运行期只做推理；因此数据集必须完全离线可生成。
2. 没有公开的“杭州景点简笔画”数据集，所以用 Pillow 程序化绘制 8 类风格化景点：
   每类拥有不同的轮廓、配色与图案（塔、寺院、拱桥、湖中石塔、街市、玉琮等），
   既能让人类一眼认出，也能让卷积网络学到颜色与形状特征。
3. 数据增强使用随机平移、缩放、轻微旋转、亮度扰动与高斯噪声，
   模拟手机拍摄时的构图变化与传感器噪声，提高模型对真实照片的容忍度。
4. 模型结构为 Stem 卷积 + 两个残差块 + 全局平均池化 + 全连接，
   残差跳跃连接缓解梯度消失，是课程中“残差神经网络”知识点的真实落地。
5. 训练完成后保存：
   - models/ar_resnet.npz：网络权重（运行时由 app/domain.py 加载）；
   - models/ar_meta.json：类别顺序、准确率、混淆矩阵、每类指标、损失曲线、PCA 可视化坐标；
   - models/samples/<key>.png：每类一张未增强示例图，供前端“示例图片”快速体验。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_ar.py
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 保存训练指标与类别信息。
import math  # ↑ 计算旋转角度的弧度值。
import os  # ↑ 目录创建与路径拼接。
import random  # ↑ 生成可复现的随机绘图参数。
import sys  # ↑ 修改模块搜索路径。
import time  # ↑ 统计训练耗时。

# ↓ 项目根目录：本文件位于 <项目根>/ml/，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ 用绝对路径，保证从任意工作目录运行脚本都能找到 app 包。
sys.path.insert(0, ROOT)
# ↑ 把项目根加入 sys.path，之后才能 import app.core.*。

import numpy as np  # noqa: E402  ↑ 数值计算与数组操作。

from PIL import Image, ImageDraw  # noqa: E402  ↑ 程序化绘图：Image 画布，ImageDraw 图元。

from app.core.cnn import SmallResNet  # noqa: E402  ↑ 平台提供的纯 NumPy 残差网络。
from app.core.ml import PCA, accuracy, classification_report, confusion_matrix  # noqa: E402  ↑ 评估与降维工具。

# ↓ 绘图画布尺寸：先用 96×96 高分辨率绘制，再缩放到 32×32，相当于超采样抗锯齿。
CANVAS = 96
# ↑ 若直接用 32×32 绘制，斜线与圆弧会出现明显锯齿，影响分类稳定性。
INPUT_SIZE = 32
# ↑ 网络输入分辨率；32×32 在纯 NumPy 实现下训练速度与精度较平衡。
PER_CLASS = 100
# ↑ 每类生成的训练样本数；8 类共 800 张，80% 训练、20% 测试。
CHANNELS = 12
# ↑ 残差块通道数；12 维特征足以区分 8 类颜色/轮廓差异明显的景点。
BLOCKS = 2
# ↑ 残差块数量；两个块即可演示“跳跃连接”，继续加深会显著增加纯 NumPy 训练时间。
EPOCHS = 16
# ↑ 训练轮数；配合较低学习率，给模型足够时间收敛，同时避免纯 NumPy 训练过久。
BATCH_SIZE = 32
# ↑ 小批量大小；32 在内存与梯度稳定性之间较平衡。
LEARNING_RATE = 0.003
# ↑ 学习率；纯 NumPy 动量 SGD 对较大学习率较敏感，0.003 更稳定。
SEED = 42
# ↑ 全局随机种子；保证数据生成、初始化与打乱顺序完全可复现。

# ↓ 类别顺序：必须与 app/domain.py、前端示例顺序保持一致。
LABELS = [
    "leifengta",  # 雷峰塔
    "lingyinsi",  # 灵隐寺
    "duanqiao",  # 断桥残雪
    "santanyinyue",  # 三潭印月
    "liuheta",  # 六和塔
    "yuewangmiao",  # 岳王庙
    "hefangjie",  # 河坊街
    "liangzhu",  # 良渚古城
]
# ↑ 顺序本身也是模型输出的下标含义，训练与推理必须完全一致。

# ↓ 类别中英文名称：写入模型元数据，前端无需再查景点库也能显示。
LABEL_NAMES = {
    "leifengta": {"en": "Leifeng Pagoda", "zh": "雷峰塔"},
    "lingyinsi": {"en": "Lingyin Temple", "zh": "灵隐寺"},
    "duanqiao": {"en": "Broken Bridge", "zh": "断桥残雪"},
    "santanyinyue": {"en": "Three Pools Mirroring the Moon", "zh": "三潭印月"},
    "liuheta": {"en": "Six Harmonies Pagoda", "zh": "六和塔"},
    "yuewangmiao": {"en": "Yue Fei Temple", "zh": "岳王庙"},
    "hefangjie": {"en": "Hefang Street", "zh": "河坊街"},
    "liangzhu": {"en": "Liangzhu Ancient City", "zh": "良渚古城"},
}


# ↑ 该字典同时用于打印每类指标，方便人工核对。


def _hex(color: str) -> tuple[int, int, int]:
    """把 #RRGGBB 字符串转成 PIL 需要的 (R,G,B) 元组。"""
    # ↓ 去掉井号后按两位一组解析十六进制。
    return (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def _rgb(color: str | tuple[int, int, int]) -> tuple[int, int, int]:
    """统一颜色输入：既接受 #RRGGBB 字符串，也接受已解析的 RGB 元组。"""
    # ↓ 元组/列表直接转成整数三元组，避免再次按十六进制解析。
    if isinstance(color, (tuple, list)):
        return (int(color[0]), int(color[1]), int(color[2]))
    # ↓ 字符串走十六进制解析。
    return _hex(color)


def _mix(a: str | tuple[int, int, int], b: str | tuple[int, int, int], t: float) -> tuple[int, int, int]:
    """在两个十六进制颜色之间线性插值，用于渐变与光影。"""
    # ↓ 解析起点颜色。
    ca = _rgb(a)
    # ↓ 解析终点颜色。
    cb = _rgb(b)
    # ↓ 逐通道插值；t 为 0 时返回 a，为 1 时返回 b。
    return tuple(int(round(ca[i] + (cb[i] - ca[i]) * t)) for i in range(3))


def _jitter(color: str, rng: random.Random, amount: int = 12) -> tuple[int, int, int]:
    """给颜色加入随机抖动，让同类样本不会像素级完全相同。"""
    # ↓ 先解析原色。
    base = _hex(color)
    # ↓ 每个通道加一个 [-amount, amount] 的随机偏移。
    return tuple(max(0, min(255, c + rng.randint(-amount, amount))) for c in base)


def _gradient(top: str, bottom: str) -> Image.Image:
    """生成竖直渐变背景，模拟天空、水面或夜色。"""
    # ↓ 创建 RGB 画布。
    img = Image.new("RGB", (CANVAS, CANVAS))
    # ↓ 取得绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 逐行画水平线，颜色从顶到底插值。
    for y in range(CANVAS):
        # ↓ 计算当前行的插值比例。
        t = y / max(1, CANVAS - 1)
        # ↓ 画一条贯穿整行的线，宽度 1。
        draw.line([(0, y), (CANVAS, y)], fill=_mix(top, bottom, t), width=1)
    # ↓ 返回渐变画布。
    return img


def _add_hills(draw: ImageDraw.ImageDraw, base_y: int, color: str, rng: random.Random) -> None:
    """画一层起伏的远山轮廓，增加空间层次。"""
    # ↓ 起点固定在左边界底部。
    points = [(0, base_y)]
    # ↓ 从左到右布置若干山峰。
    x = 0
    # ↓ 逐个生成山峰顶点。
    while x < CANVAS:
        # ↓ 山峰宽度随机。
        step = rng.randint(14, 26)
        # ↓ 峰顶高度随机抬升。
        lift = rng.randint(8, 20)
        # ↓ 峰顶坐标。
        points.append((x + step // 2, base_y - lift))
        # ↓ 山谷坐标。
        points.append((x + step, base_y + rng.randint(0, 4)))
        # ↓ 前进。
        x += step
    # ↓ 右下角与左下角收口，形成闭合多边形。
    points.append((CANVAS, CANVAS))
    points.append((0, CANVAS))
    # ↓ 填充山体。
    draw.polygon(points, fill=_hex(color))


def _add_sun(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, color: str) -> None:
    """画太阳或月亮：先画外圈柔光，再画实心圆。"""
    # ↓ 外层柔光：半径放大 1.8 倍，颜色更浅（与背景混合）。
    draw.ellipse([cx - radius * 2, cy - radius * 2, cx + radius * 2, cy + radius * 2],
                 fill=_mix(color, "#FFFFFF", 0.55))
    # ↓ 内层像盘。
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=_hex(color))


def _curved_roof(draw: ImageDraw.ImageDraw, x0: int, x1: int, y: int, height: int, color: str) -> None:
    """画中式飞檐屋顶：中间高、两角上翘的四边形屋顶。"""
    # ↓ 屋顶轮廓：左翘角、左上脊、屋脊中点、右上脊、右翘角。
    points = [
        (x0 - 6, y),  # 左檐角上翘
        (x0 + 3, y - 3),  # 左檐口
        ((x0 + x1) // 2, y - height),  # 屋脊最高点
        (x1 - 3, y - 3),  # 右檐口
        (x1 + 6, y),  # 右檐角上翘
    ]
    # ↓ 填充屋顶。
    draw.polygon(points, fill=_rgb(color))
    # ↓ 檐口阴影线，让屋顶更立体。
    draw.line([(x0 + 3, y - 1), (x1 - 3, y - 1)], fill=_mix(color, "#000000", 0.25), width=1)


def _pagoda_tier(draw: ImageDraw.ImageDraw, cx: int, base_y: int, width: int, height: int,
                 body: str, roof: str, window: str) -> None:
    """画一层塔身：矩形墙体 + 飞檐 + 小窗。"""
    # ↓ 塔身左边界。
    left = cx - width // 2
    # ↓ 塔身右边界。
    right = cx + width // 2
    # ↓ 墙体矩形。
    draw.rectangle([left, base_y - height, right, base_y], fill=_rgb(body))
    # ↓ 墙体左侧高光，模拟受光面。
    draw.line([(left + 1, base_y - height + 1), (left + 1, base_y - 1)], fill=_mix(body, "#FFFFFF", 0.22), width=1)
    # ↓ 墙体右侧阴影。
    draw.line([(right - 1, base_y - height + 1), (right - 1, base_y - 1)], fill=_mix(body, "#000000", 0.28), width=1)
    # ↓ 屋顶画在墙体上方，宽度略大于塔身。
    _curved_roof(draw, left - 2, right + 2, base_y - height, 5, roof)
    # ↓ 每层开三扇小窗，窗色偏暖，强化“塔”的意象。
    for offset in (-width // 3, 0, width // 3):
        # ↓ 窗户矩形。
        draw.rectangle([cx + offset - 2, base_y - height + 3, cx + offset + 2, base_y - 3], fill=_hex(window))


def draw_tiered_pagoda(rng: random.Random) -> Image.Image:
    """雷峰塔：夕照天空 + 五层八角塔 + 金色塔刹。"""
    # ↓ 夕阳渐变背景。
    img = _gradient("#FDE68A", "#F59E0B")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 落日。
    _add_sun(draw, 72, 22, 11, "#FFF7ED")
    # ↓ 远山。
    _add_hills(draw, 74, "#B45309", rng)
    # ↓ 地面。
    draw.rectangle([0, 82, CANVAS, CANVAS], fill=_hex("#78350F"))
    # ↓ 塔中心线。
    cx = 48
    # ↓ 塔基底部 y。
    base = 82
    # ↓ 自下而上绘制 5 层，每层逐渐变窄。
    for level in range(5):
        # ↓ 当前层宽度。
        width = 44 - level * 6
        # ↓ 当前层底部 y。
        y = base - level * 11
        # ↓ 画塔身与屋檐。
        _pagoda_tier(draw, cx, y, width, 9, _jitter("#B45309", rng, 8), _jitter("#7C2D12", rng, 6), "#FDE68A")
    # ↓ 塔刹立杆。
    draw.line([(cx, base - 55), (cx, base - 72)], fill=_hex("#F59E0B"), width=2)
    # ↓ 塔刹宝珠。
    draw.ellipse([cx - 3, base - 77, cx + 3, base - 71], fill=_hex("#FDE68A"))
    # ↓ 塔基台阶。
    draw.rectangle([cx - 26, base, cx + 26, base + 5], fill=_hex("#92400E"))
    # ↓ 返回绘制结果。
    return img


def draw_temple_hall(rng: random.Random) -> Image.Image:
    """灵隐寺：森林黄墙 + 重檐大殿 + 红灯笼。"""
    # ↓ 林间绿色渐变。
    img = _gradient("#DCFCE7", "#86EFAC")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 远景山林。
    _add_hills(draw, 58, "#166534", rng)
    # ↓ 地面。
    draw.rectangle([0, 80, CANVAS, CANVAS], fill=_hex("#4D7C0F"))
    # ↓ 左右两侧的树干。
    for tx in (8, 86):
        # ↓ 树干。
        draw.rectangle([tx - 2, 36, tx + 2, 82], fill=_hex("#78350F"))
        # ↓ 树冠：三个绿色圆叠在一起。
        draw.ellipse([tx - 14, 18, tx + 12, 44], fill=_hex("#166534"))
        draw.ellipse([tx - 10, 8, tx + 8, 32], fill=_hex("#15803D"))
    # ↓ 黄墙主体。
    draw.rectangle([22, 50, 74, 84], fill=_hex("#FDE68A"))
    # ↓ 墙体下部石基。
    draw.rectangle([22, 80, 74, 84], fill=_hex("#D97706"))
    # ↓ 三根朱红立柱。
    for cx in (28, 48, 68):
        # ↓ 立柱矩形。
        draw.rectangle([cx - 2, 54, cx + 2, 80], fill=_hex("#991B1B"))
    # ↓ 主殿大屋顶：深绿灰色，宽度超过墙体。
    _curved_roof(draw, 16, 80, 52, 13, _jitter("#365314", rng, 8))
    # ↓ 下层抱厦屋顶。
    _curved_roof(draw, 30, 66, 68, 7, _jitter("#365314", rng, 8))
    # ↓ 大门。
    draw.rectangle([43, 68, 53, 80], fill=_hex("#7F1D1D"))
    # ↓ 门楣匾额。
    draw.rectangle([40, 61, 56, 66], fill=_hex("#EAB308"))
    # ↓ 匾额上的抽象字迹。
    draw.line([(43, 63), (53, 63)], fill=_hex("#78350F"), width=1)
    # ↓ 屋檐下的红灯笼。
    for lx in (24, 72):
        # ↓ 灯线。
        draw.line([(lx, 52), (lx, 57)], fill=_hex("#7F1D1D"), width=1)
        # ↓ 灯身。
        draw.ellipse([lx - 3, 57, lx + 3, 63], fill=_hex("#DC2626"))
    # ↓ 台阶。
    draw.rectangle([40, 84, 56, 88], fill=_hex("#A16207"))
    # ↓ 返回。
    return img


def draw_arch_bridge(rng: random.Random) -> Image.Image:
    """断桥残雪：淡蓝雪天 + 单孔石拱桥 + 白色雪线。"""
    # ↓ 冬日天空。
    img = _gradient("#E0F2FE", "#BAE6FD")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 远山（覆雪）。
    _add_hills(draw, 56, "#CBD5E1", rng)
    # ↓ 水面。
    draw.rectangle([0, 62, CANVAS, CANVAS], fill=_hex("#60A5FA"))
    # ↓ 水面横向波纹。
    for y in range(66, CANVAS, 7):
        draw.line([(0, y), (CANVAS, y)], fill=_hex("#93C5FD"), width=1)
    # ↓ 左侧雪岸。
    draw.polygon([(0, 62), (26, 62), (20, 70), (0, 74)], fill=_hex("#F8FAFC"))
    # ↓ 右侧雪岸。
    draw.polygon([(70, 62), (96, 62), (96, 74), (76, 70)], fill=_hex("#F8FAFC"))
    # ↓ 桥体：水平石梁。
    draw.rectangle([16, 48, 80, 62], fill=_hex("#E2E8F0"))
    # ↓ 桥洞：用背景水色挖出半圆，形成单孔拱。
    draw.pieslice([34, 54, 62, 86], 180, 360, fill=_hex("#60A5FA"))
    # ↓ 桥洞石圈。
    draw.arc([34, 54, 62, 86], 180, 360, fill=_hex("#94A3B8"), width=2)
    # ↓ 桥面雪线：略高于桥体，带一点弧度。
    draw.polygon([(12, 49), (48, 44), (84, 49), (84, 52), (48, 47), (12, 52)], fill=_hex("#F8FAFC"))
    # ↓ 石栏杆立柱。
    for x in range(20, 82, 10):
        draw.line([(x, 42), (x, 48)], fill=_hex("#94A3B8"), width=2)
    # ↓ 栏杆横线。
    draw.line([(18, 44), (78, 44)], fill=_hex("#94A3B8"), width=1)
    # ↓ 零星的雪花。
    for _ in range(24):
        # ↓ 随机位置。
        sx = rng.randint(0, CANVAS - 1)
        sy = rng.randint(0, CANVAS - 1)
        # ↓ 白色小点。
        draw.ellipse([sx, sy, sx + 1, sy + 1], fill=_hex("#FFFFFF"))
    # ↓ 返回。
    return img


def draw_three_pools(rng: random.Random) -> Image.Image:
    """三潭印月：夜色湖面 + 明月 + 三座石灯塔。"""
    # ↓ 夜空渐变。
    img = _gradient("#0F172A", "#164E63")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 星星。
    for _ in range(28):
        # ↓ 随机坐标。
        sx = rng.randint(2, CANVAS - 2)
        sy = rng.randint(2, 52)
        # ↓ 星点。
        draw.point((sx, sy), fill=_hex("#E2E8F0"))
    # ↓ 月亮（外圈柔光 + 圆盘）。
    _add_sun(draw, 72, 20, 10, "#F8FAFC")
    # ↓ 湖面。
    draw.rectangle([0, 64, CANVAS, CANVAS], fill=_hex("#0E7490"))
    # ↓ 月光倒影。
    draw.ellipse([60, 78, 84, 88], fill=_hex("#67E8F9"))
    # ↓ 水波。
    for y in range(68, CANVAS, 8):
        draw.line([(0, y), (CANVAS, y)], fill=_hex("#155E75"), width=1)
    # ↓ 三座石灯塔的 x 坐标。
    for lx in (26, 48, 70):
        # ↓ 塔基（梯形台座）。
        draw.polygon([(lx - 8, 72), (lx + 8, 72), (lx + 6, 66), (lx - 6, 66)], fill=_hex("#94A3B8"))
        # ↓ 塔身球体。
        draw.ellipse([lx - 6, 52, lx + 6, 68], fill=_hex("#CBD5E1"))
        # ↓ 塔身腰线。
        draw.line([(lx - 6, 60), (lx + 6, 60)], fill=_hex("#64748B"), width=1)
        # ↓ 五个透光圆孔。
        for ox, oy in ((-3, 56), (3, 56), (-4, 61), (4, 61), (0, 58)):
            draw.ellipse([lx + ox - 1, oy - 1, lx + ox + 1, oy + 1], fill=_hex("#FDE68A"))
        # ↓ 塔顶。
        draw.polygon([(lx - 6, 52), (lx, 45), (lx + 6, 52)], fill=_hex("#64748B"))
        # ↓ 塔尖。
        draw.line([(lx, 45), (lx, 41)], fill=_hex("#CBD5E1"), width=1)
        # ↓ 水面倒影。
        draw.line([(lx, 74), (lx, 82)], fill=_hex("#67E8F9"), width=1)
    # ↓ 远处小岛岸线。
    draw.line([(0, 64), (22, 63), (44, 64), (66, 63), (96, 64)], fill=_hex("#115E59"), width=2)
    # ↓ 返回。
    return img


def draw_slender_pagoda(rng: random.Random) -> Image.Image:
    """六和塔：江畔夕照 + 高瘦多檐砖塔 + 江水与大桥。"""
    # ↓ 暖色黄昏天空。
    img = _gradient("#FDE68A", "#FDBA74")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 太阳。
    _add_sun(draw, 76, 20, 9, "#FFF7ED")
    # ↓ 远山。
    _add_hills(draw, 62, "#4D7C0F", rng)
    # ↓ 江面。
    draw.rectangle([0, 76, CANVAS, CANVAS], fill=_hex("#0EA5E9"))
    # ↓ 江面波纹。
    for y in range(80, CANVAS, 6):
        draw.line([(0, y), (CANVAS, y)], fill=_hex("#BAE6FD"), width=1)
    # ↓ 远处钱塘江大桥。
    draw.line([(58, 74), (96, 74)], fill=_hex("#57534E"), width=2)
    # ↓ 桥墩。
    for bx in (64, 76, 88):
        draw.line([(bx, 74), (bx, 84)], fill=_hex("#57534E"), width=2)
    # ↓ 塔中心线。
    cx = 40
    # ↓ 塔基底部。
    base = 78
    # ↓ 自下而上绘制 7 层，宽度逐层收窄，形成高瘦比例。
    for level in range(7):
        # ↓ 当前层宽度。
        width = 24 - level * 2
        # ↓ 当前层底部。
        y = base - level * 8
        # ↓ 塔身。
        _pagoda_tier(draw, cx, y, width, 6, _jitter("#9A3412", rng, 8), _jitter("#57534E", rng, 6), "#FDE68A")
    # ↓ 塔刹。
    draw.line([(cx, base - 56), (cx, base - 68)], fill=_hex("#78350F"), width=2)
    # ↓ 塔刹圆环。
    draw.ellipse([cx - 2, base - 70, cx + 2, base - 66], fill=_hex("#EAB308"))
    # ↓ 塔基座落在小山丘上。
    draw.polygon([(cx - 18, 82), (cx, 76), (cx + 18, 82)], fill=_hex("#78350F"))
    # ↓ 返回。
    return img


def draw_memorial_gate(rng: random.Random) -> Image.Image:
    """岳王庙：红墙绿瓦门楼 + 金色匾额 + 石狮。"""
    # ↓ 庄重的浅红天空。
    img = _gradient("#FEE2E2", "#FCA5A5")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 远处树影。
    _add_hills(draw, 56, "#166534", rng)
    # ↓ 地面。
    draw.rectangle([0, 84, CANVAS, CANVAS], fill=_hex("#7F1D1D"))
    # ↓ 门楼主体红墙。
    draw.rectangle([16, 52, 80, 86], fill=_hex("#991B1B"))
    # ↓ 红墙高光。
    draw.rectangle([16, 52, 22, 86], fill=_hex("#B91C1C"))
    # ↓ 主屋顶（绿色琉璃瓦）。
    _curved_roof(draw, 10, 86, 54, 14, _jitter("#365314", rng, 8))
    # ↓ 门楼中央小顶。
    _curved_roof(draw, 34, 62, 62, 8, _jitter("#365314", rng, 8))
    # ↓ 三扇门：中间大、两边小。
    draw.rectangle([42, 68, 54, 86], fill=_hex("#450A0A"))
    draw.rectangle([24, 72, 34, 86], fill=_hex("#450A0A"))
    draw.rectangle([62, 72, 72, 86], fill=_hex("#450A0A"))
    # ↓ 朱红立柱。
    for cx in (20, 38, 58, 76):
        draw.rectangle([cx - 1, 58, cx + 1, 86], fill=_hex("#7F1D1D"))
    # ↓ 金色匾额。
    draw.rectangle([40, 63, 56, 68], fill=_hex("#EAB308"))
    # ↓ 匾额边框。
    draw.rectangle([40, 63, 56, 68], outline=_hex("#78350F"), width=1)
    # ↓ 匾额上的抽象字。
    draw.line([(43, 65), (53, 65)], fill=_hex("#78350F"), width=1)
    # ↓ 一对石狮（灰色圆与方块组合）。
    for sx in (12, 84):
        # ↓ 底座。
        draw.rectangle([sx - 5, 84, sx + 5, 88], fill=_hex("#A8A29E"))
        # ↓ 身体。
        draw.ellipse([sx - 4, 78, sx + 4, 86], fill=_hex("#D6D3D1"))
        # ↓ 头部。
        draw.ellipse([sx - 2, 76, sx + 2, 80], fill=_hex("#D6D3D1"))
    # ↓ 返回。
    return img


def draw_shophouse_street(rng: random.Random) -> Image.Image:
    """河坊街：暖色街市 + 三间两层商铺 + 红灯笼 + 石板路。"""
    # ↓ 暖色黄昏天空。
    img = _gradient("#FEF3C7", "#FDBA74")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 石板路（透视梯形）。
    draw.polygon([(0, 96), (96, 96), (70, 66), (26, 66)], fill=_hex("#D6D3D1"))
    # ↓ 横向石板缝。
    for y in range(70, 96, 6):
        draw.line([(0, y), (96, y)], fill=_hex("#A8A29E"), width=1)
    # ↓ 三间商铺的横向范围。
    shops = [(4, 34), (33, 63), (62, 92)]
    # ↓ 逐间绘制。
    for index, (x0, x1) in enumerate(shops):
        # ↓ 店铺高度略有差异。
        top = 40 + (index % 2) * 4
        # ↓ 墙体。
        draw.rectangle([x0, top + 8, x1, 78], fill=_jitter("#FEF3C7", rng, 6))
        # ↓ 灰色瓦顶。
        _curved_roof(draw, x0 - 1, x1 + 1, top + 9, 6, _jitter("#57534E", rng, 6))
        # ↓ 二层木格窗。
        draw.rectangle([x0 + 4, top + 14, x1 - 4, top + 28], fill=_hex("#78350F"))
        # ↓ 窗格：横竖木条。
        for wx in range(x0 + 8, x1 - 3, 5):
            draw.line([(wx, top + 15), (wx, top + 27)], fill=_hex("#FDE68A"), width=1)
        draw.line([(x0 + 5, top + 21), (x1 - 5, top + 21)], fill=_hex("#FDE68A"), width=1)
        # ↓ 一层店面。
        draw.rectangle([x0 + 4, 62, x1 - 4, 77], fill=_hex("#92400E"))
        # ↓ 店门。
        draw.rectangle([x0 + 8, 66, x1 - 8, 77], fill=_hex("#451A03"))
        # ↓ 屋檐下的红灯笼。
        for lx in (x0 + 6, x1 - 6):
            draw.line([(lx, top + 10), (lx, top + 14)], fill=_hex("#7F1D1D"), width=1)
            draw.ellipse([lx - 3, top + 14, lx + 3, top + 21], fill=_hex("#DC2626"))
            draw.line([(lx, top + 21), (lx, top + 23)], fill=_hex("#EAB308"), width=1)
        # ↓ 招牌：竖排小木牌。
        draw.rectangle([x1 - 7, top + 32, x1 - 3, top + 50], fill=_hex("#B45309"))
    # ↓ 街心点缀几个行人剪影（小圆 + 线条），强化“街市”语义。
    for px in (30, 48, 64):
        draw.ellipse([px - 1, 82, px + 1, 84], fill=_hex("#44403C"))
        draw.line([(px, 84), (px, 90)], fill=_hex("#44403C"), width=1)
    # ↓ 返回。
    return img


def draw_jade_cong(rng: random.Random) -> Image.Image:
    """良渚古城：浅绿展陈背景 + 夯土台地 + 玉琮 + 玉璧，突出玉石文明。"""
    # ↓ 浅绿色展陈背景：与岳王庙的红色门楼形成强烈色相对比。
    img = _gradient("#ECFDF5", "#99F6E4")
    # ↓ 绘图句柄。
    draw = ImageDraw.Draw(img)
    # ↓ 三层夯土台地（保持良渚“土城”语义，但面积控制在画面下部）。
    draw.polygon([(0, 62), (96, 58), (96, 78), (0, 82)], fill=_hex("#A16207"))
    draw.polygon([(0, 72), (96, 68), (96, 86), (0, 90)], fill=_hex("#92400E"))
    draw.polygon([(0, 82), (96, 78), (96, 96), (0, 96)], fill=_hex("#78350F"))
    # ↓ 台地上的草纹。
    for _ in range(18):
        gx = rng.randint(0, CANVAS - 1)
        gy = rng.randint(58, 74)
        draw.line([(gx, gy), (gx, gy - 3)], fill=_hex("#4D7C0F"), width=1)
    # ↓ 玉璧（左上）：外圆 + 内孔，尺寸放大以强化“玉器”特征。
    draw.ellipse([6, 10, 42, 46], fill=_hex("#65A30D"))
    draw.ellipse([16, 20, 32, 36], fill=_hex("#ECFCCB"))
    # ↓ 玉璧刻纹。
    draw.arc([9, 13, 39, 43], 0, 360, fill=_hex("#3F6212"), width=1)
    # ↓ 玉琮主体：外方，面积更大、颜色更亮，成为画面绝对主体。
    draw.rectangle([34, 28, 68, 78], fill=_hex("#4D7C0F"))
    # ↓ 玉琮内孔：内圆。
    draw.ellipse([44, 44, 58, 64], fill=_hex("#ECFCCB"))
    # ↓ 玉琮边缘高光。
    draw.line([(35, 29), (35, 77)], fill=_hex("#A3E635"), width=3)
    # ↓ 玉琮分节横线。
    for y in (38, 48, 58, 68):
        draw.line([(35, y), (67, y)], fill=_hex("#3F6212"), width=1)
    # ↓ 神人兽面纹：用简单圆点与短线表示。
    for cx, cy in ((40, 42), (62, 42), (40, 64), (62, 64)):
        draw.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=_hex("#A3E635"))
    # ↓ 玉琮投影。
    draw.polygon([(34, 78), (68, 78), (74, 84), (28, 84)], fill=_hex("#78350F"))
    # ↓ 返回。
    return img


# ↓ 类别到绘图函数的映射：训练与示例图生成共用，避免重复 if/else。
DRAWERS = {
    "leifengta": draw_tiered_pagoda,
    "lingyinsi": draw_temple_hall,
    "duanqiao": draw_arch_bridge,
    "santanyinyue": draw_three_pools,
    "liuheta": draw_slender_pagoda,
    "yuewangmiao": draw_memorial_gate,
    "hefangjie": draw_shophouse_street,
    "liangzhu": draw_jade_cong,
}


def augment_image(img: Image.Image, rng: random.Random) -> Image.Image:
    """数据增强：随机缩放、旋转、平移、亮度扰动与高斯噪声。"""
    # ↓ 画布中心坐标。
    cx = CANVAS / 2.0
    # ↓ 中心 y。
    cy = CANVAS / 2.0
    # ↓ 随机缩放比例：0.86~1.12。
    scale = rng.uniform(0.86, 1.12)
    # ↑ 小于 1 缩小（四周露出背景填充），大于 1 放大（裁掉边缘），模拟不同拍摄距离。
    # ↓ 随机旋转角度：-5~5 度。
    angle = math.radians(rng.uniform(-5.0, 5.0))
    # ↑ 轻微旋转可以模拟手机略微倾斜；角度过大会让塔身歪斜失真。
    # ↓ 余弦值。
    cos_v = math.cos(angle)
    # ↓ 正弦值。
    sin_v = math.sin(angle)
    # ↓ 缩放后的余弦系数。
    a = cos_v / scale
    # ↓ 仿射矩阵的剪切项。
    b = -sin_v / scale
    # ↓ 平移量 x。
    dx = rng.uniform(-6.0, 6.0)
    # ↓ 平移量 y。
    dy = rng.uniform(-6.0, 6.0)
    # ↓ 计算常量项 c，使变换围绕画布中心进行。
    c = cx - a * cx - b * cy + dx
    # ↓ 仿射矩阵第二行第一项。
    d = sin_v / scale
    # ↓ 第二行第二项。
    e = cos_v / scale
    # ↓ 第二行常量项。
    f = cy - d * cx - e * cy + dy
    # ↓ 取左上角像素作为填充色，缩放时边缘不会出现纯黑。
    fill = img.getpixel((1, 1))
    # ↑ 背景是渐变，用左上角颜色填充会有轻微色差，但比黑边自然得多。
    # ↓ 执行仿射变换。
    out = img.transform((CANVAS, CANVAS), Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR, fillcolor=fill)
    # ↓ 转 NumPy 做像素级扰动。
    arr = np.asarray(out, dtype=np.float32)
    # ↓ 叠加高斯噪声（标准差 7）。
    arr = arr + rng.gauss(0.0, 7.0)
    # ↑ 用同一个标量噪声近似“传感器整体噪声”，计算更快；如需更真实可改成逐像素。
    # ↓ 随机亮度系数。
    arr = arr * rng.uniform(0.9, 1.1)
    # ↑ 亮度变化模拟室内外光线差异，防止模型只记住固定色值。
    # ↓ 裁剪到合法范围。
    arr = np.clip(arr, 0.0, 255.0)
    # ↓ 转回 PIL 图像。
    return Image.fromarray(arr.astype(np.uint8))


def build_dataset(per_class: int = PER_CLASS, seed: int = SEED) -> tuple[np.ndarray, np.ndarray]:
    """生成完整数据集：每类 per_class 张 32×32×3 图像与整数标签。"""
    # ↓ 独立随机源，保证数据生成与模型初始化互不影响。
    rng = random.Random(seed)
    # ↓ 图像列表。
    images: list[np.ndarray] = []
    # ↓ 标签列表。
    labels: list[int] = []
    # ↓ 逐类别生成。
    for index, key in enumerate(LABELS):
        # ↓ 取对应绘图函数。
        drawer = DRAWERS[key]
        # ↓ 生成 per_class 张。
        for _ in range(per_class):
            # ↓ 先画 96×96。
            image = drawer(rng)
            # ↓ 数据增强。
            image = augment_image(image, rng)
            # ↓ 缩放到网络输入尺寸；BILINEAR 比 NEAREST 更平滑。
            image = image.resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
            # ↓ 转数组并调整为 (C,H,W)。
            arr = np.asarray(image, dtype=np.float64).transpose(2, 0, 1)
            # ↑ PIL 输出 (H,W,C)，SmallResNet 需要 (C,H,W)，所以转置。
            # ↓ 记录。
            images.append(arr)
            # ↓ 记录标签。
            labels.append(index)
        # ↓ 打印进度，方便确认每类都生成了。
        print(f"  generated {key:<12} {per_class} images")
    # ↓ 堆叠成 (N,3,32,32)。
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
        # ↓ 前 cut 个训练。
        train_ids.extend(ids[:cut].tolist())
        # ↓ 其余测试。
        test_ids.extend(ids[cut:].tolist())
    # ↓ 打乱整体顺序，避免同类连续出现导致批次梯度偏置。
    rng.shuffle(train_ids)
    # ↓ 测试集同样打乱。
    rng.shuffle(test_ids)
    # ↓ 转数组返回。
    return np.asarray(train_ids, dtype=int), np.asarray(test_ids, dtype=int)


def penultimate_features(model: SmallResNet, X: np.ndarray) -> np.ndarray:
    """提取残差网络全局池化后的特征向量，用于 PCA 可视化。"""
    # ↓ 复制输入，避免修改原数组。
    batch = np.asarray(X, dtype=np.float64).copy()
    # ↓ 与 predict_proba 保持一致：像素大于 1 时归一化到 0~1。
    if batch.max() > 1.0001:
        batch = batch / 255.0
    # ↓ Stem 卷积。
    h = model.stem.forward(batch)
    # ↓ Stem 激活。
    h = model.relu.forward(h)
    # ↓ 依次通过残差块。
    for block in model.blocks:
        h = block.forward(h)
    # ↓ 全局平均池化：对每个通道在空间维度求均值。
    return h.mean(axis=(2, 3))


def build_pca_payload(model: SmallResNet, X_test: np.ndarray, y_test: np.ndarray,
                      per_class: int = 12) -> dict:
    """用测试样本计算二维 PCA 投影，供前端散点图展示特征可分性。"""
    # ↓ 收集每类最多 per_class 个样本下标。
    chosen: list[int] = []
    # ↓ 逐类别。
    for label in range(len(LABELS)):
        # ↓ 该类测试下标。
        ids = np.where(y_test == label)[0][:per_class]
        # ↓ 追加。
        chosen.extend(ids.tolist())
    # ↓ 提取特征。
    features = penultimate_features(model, X_test[chosen])
    # ↓ PCA 降到两维。
    pca = PCA(n_components=2)
    # ↓ 拟合并投影。
    coords = pca.fit_transform(features)
    # ↓ 组装散点。
    points = []
    # ↓ 逐样本。
    for row, label_index in zip(coords, y_test[chosen]):
        # ↓ 追加坐标、类别下标与类别 key。
        points.append({
            "x": round(float(row[0]), 3),
            "y": round(float(row[1]), 3),
            "label": int(label_index),
            "key": LABELS[int(label_index)],
        })
    # ↓ 返回 PCA 结果；explained 可能为 None，先判断再转列表。
    ratios = pca.explained_variance_ratio if pca.explained_variance_ratio is not None else []
    # ↓ 组装返回值。
    return {
        "points": points,
        "explained": [round(float(v), 4) for v in ratios],
    }


def main() -> int:
    """训练主流程：生成数据 → 训练 → 评估 → 保存。"""
    # ↓ 开始计时。
    started = time.perf_counter()
    # ↓ 打印标题。
    print("=" * 68)
    print("AR Heritage Guide · SmallResNet training")
    print("=" * 68)
    # ↓ 打印配置。
    print(f"classes={len(LABELS)} per_class={PER_CLASS} input={INPUT_SIZE}x{INPUT_SIZE}x3 "
          f"channels={CHANNELS} blocks={BLOCKS} epochs={EPOCHS}")
    # ↓ 生成数据。
    print("[1/4] Generating stylised landmark images with PIL ...")
    # ↓ 调用生成函数。
    X, y = build_dataset(PER_CLASS, SEED)
    # ↓ 打印形状。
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
    print("[2/4] Training residual CNN ...")
    # ↓ 实例化 SmallResNet；输入 3 通道彩色图。
    model = SmallResNet(in_shape=(3, INPUT_SIZE, INPUT_SIZE), n_classes=len(LABELS),
                        channels=CHANNELS, blocks=BLOCKS, seed=SEED)
    # ↓ 训练。
    model.fit(X_train, y_train, epochs=EPOCHS, batch_size=BATCH_SIZE, lr=LEARNING_RATE, seed=SEED)
    # ↓ 打印每轮损失。
    for epoch, loss in enumerate(model.loss_history, 1):
        print(f"  epoch {epoch:02d}/{EPOCHS}  loss={loss:.4f}")
    # ↓ 预测测试集。
    print("[3/4] Evaluating ...")
    # ↓ 概率。
    probs = model.predict_proba(X_test)
    # ↓ 预测类别。
    pred = np.argmax(probs, axis=1)
    # ↓ 准确率。
    acc = float(accuracy(y_test, pred))
    # ↓ 混淆矩阵。
    cm = confusion_matrix(y_test, pred, labels=list(range(len(LABELS))))
    # ↓ 每类报告。
    report = classification_report(y_test, pred, labels=list(range(len(LABELS))))
    # ↓ PCA 可视化。
    pca_payload = build_pca_payload(model, X_test, y_test)
    # ↓ 打印总体准确率。
    print(f"  test accuracy = {acc * 100:.2f}%")
    # ↓ 打印每类 F1。
    for label in LABELS:
        # ↓ 取报告。
        row = report.get(str(LABELS.index(label)), {})
        # ↓ 打印。
        print(f"  {label:<12} precision={row.get('precision', 0):.3f} "
              f"recall={row.get('recall', 0):.3f} f1={row.get('f1', 0):.3f}")
    # ↓ 打印混淆矩阵。
    print("  confusion matrix (rows=true, cols=pred):")
    # ↓ 逐行。
    for row in cm:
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
    # ↓ 保存 npz 权重。
    npz_path = os.path.join(model_dir, "ar_resnet.npz")
    # ↓ 调用模型自带保存方法。
    model.save(npz_path)
    # ↓ 保存每类一张未增强示例图（供前端“示例图片”）。
    sample_rng = random.Random(SEED + 99)
    # ↓ 逐类。
    for key in LABELS:
        # ↓ 绘制。
        sample = DRAWERS[key](sample_rng)
        # ↓ 保存为 PNG。
        sample.save(os.path.join(sample_dir, key + ".png"))
    # ↓ 组装元数据。
    meta = {
        "name": "AR landmark SmallResNet",
        "version": 1,
        "labels": LABELS,
        "classes": [{"key": key, "en": LABEL_NAMES[key]["en"], "zh": LABEL_NAMES[key]["zh"]} for key in LABELS],
        "input_shape": [3, INPUT_SIZE, INPUT_SIZE],
        "channels": CHANNELS,
        "blocks": BLOCKS,
        "epochs": EPOCHS,
        "batch_size": BATCH_SIZE,
        "learning_rate": LEARNING_RATE,
        "seed": SEED,
        "per_class": PER_CLASS,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "accuracy": round(acc, 4),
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
        "pca": pca_payload,
        "augmentation": ["shift", "scale", "rotation", "brightness", "gaussian noise"],
        "architecture": "Stem Conv3x3 -> ResidualBlock x2 -> GlobalAvgPool -> Dense -> Softmax",
        "training_seconds": round(time.perf_counter() - started, 2),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "Trained on procedurally drawn stylised landmark images; see Method page for limitations.",
    }
    # ↓ 写 JSON。
    with open(os.path.join(model_dir, "ar_meta.json"), "w", encoding="utf-8") as handle:
        # ↓ ensure_ascii=False 保留中文，indent=2 便于人工核对。
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    # ↓ 打印保存路径。
    print(f"  weights -> {npz_path}")
    print(f"  metrics -> {os.path.join(model_dir, 'ar_meta.json')}")
    print(f"  samples -> {sample_dir}")
    # ↓ 总耗时。
    print(f"Done in {meta['training_seconds']}s. accuracy={acc * 100:.2f}%")
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 只有直接运行脚本时才训练，被 import 时不会执行训练。
if __name__ == "__main__":
    # ↓ 用 SystemExit 传递退出码，方便构建脚本判断。
    raise SystemExit(main())
