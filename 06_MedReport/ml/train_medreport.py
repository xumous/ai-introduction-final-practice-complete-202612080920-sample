# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本内含大量中文注释与中文路径，必须使用 UTF-8。
"""
train_medreport.py —— 医疗报告解读助手的离线训练脚本。

本脚本完成两件互相独立、但共同支撑业务的事情：
1. 用 Pillow 程序化生成“CT 报告版式”合成图片（胸部、腹部、头颅、不可读四类），
   再用平台自带的 SmallCNN（纯 NumPy 卷积网络）训练一个版式分类器，保存为 models/report_cnn.npz；
2. 用规则打分生成合成指标数据，训练一个多分类逻辑回归，估计 low / moderate / high 风险等级，
   保存为 models/risk_logistic.json。

为什么用合成数据：
- 课程要求完全离线、可复现，且不能分发真实病人影像；
- 版式分类的目标是“看懂报告排版”，合成图片足以演示卷积、池化、权重共享等原理；
- 风险模型只需要指标与规则标签，用规则加噪声生成标签可以让模型学到接近专家的边界。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_medreport.py

脚本会把训练指标同时打印到终端并写入 models/*_meta.json，前端“模型”页会读取这些指标。
"""
from __future__ import annotations  # ↑ 延迟类型注解，避免导入期求值，提升启动速度。

import json  # ↑ 读写模型元数据 JSON。
import os  # ↑ 路径拼接、创建目录、读取文件大小。
import sys  # ↑ 修改模块搜索路径，保证能导入 app.core。
import time  # ↑ 统计训练耗时，写入模型卡片。
from datetime import datetime, timezone  # ↑ 生成 UTC 训练时间戳。

import numpy as np  # ↑ 数值计算：图像张量、逻辑回归特征与指标。
from PIL import Image, ImageDraw, ImageFilter  # ↑ 程序化绘制报告版式与图像增强。

# ↓ 项目根目录：本文件位于 <root>/ml/train_medreport.py，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录加入 sys.path：这样无论从哪个工作目录运行，都能 import app.core。
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ↓ 导入平台自带的卷积网络与机器学习工具；它们是纯 NumPy 实现，不依赖 PyTorch。
from app.core import cnn, ml  # noqa: E402  ↑ noqa 表示“导入位置晚于变量定义”是有意为之。

# ↓ 模型输出目录：与 config.MODEL_DIR 保持一致（运行时从这里读取权重）。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 图片边长：96×96 足够画出可辨认的版式，再缩到 32×32 送入 CNN。
CANVAS = 96
# ↓ CNN 输入边长：与 app/core/cnn.py 的默认值一致，训练与推理必须完全相同。
INPUT_SIZE = 32
# ↓ 四个版式类别：胸部 CT、腹部 CT、头颅 CT、不可读/低质量。
CLASSES = ["chest_ct", "abdominal_ct", "head_ct", "unreadable"]
# ↓ 类别到中英文名称的映射，写入元数据后前端直接展示。
CLASS_LABELS = {
    "chest_ct": {"en": "Chest CT layout", "zh": "胸部 CT 版式"},
    "abdominal_ct": {"en": "Abdominal CT layout", "zh": "腹部 CT 版式"},
    "head_ct": {"en": "Head CT layout", "zh": "头颅 CT 版式"},
    "unreadable": {"en": "Unreadable / poor quality", "zh": "不可读 / 图像质量差"},
}


def ensure_model_dir() -> None:
    """确保 models 目录存在：训练脚本可以独立运行，不能假设目录已由别处创建。"""
    # ↓ exist_ok=True 让重复运行不报错；makedirs 会创建多级父目录。
    os.makedirs(MODEL_DIR, exist_ok=True)


def _paper(rng: np.random.Generator) -> Image.Image:
    """生成一张带轻微底色噪声的“纸张”底图，模拟扫描件的明暗不均。"""
    # ↓ 纸张基准亮度在 236-250 之间随机，避免所有样本背景完全一致。
    base = int(rng.integers(236, 251))
    # ↓ 生成 96×96 的单通道噪声，标准差很小，只制造纸张纹理。
    noise = rng.normal(0.0, 2.0, size=(CANVAS, CANVAS))
    # ↓ 基准亮度 + 噪声，并裁剪到 0-255，防止溢出。
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    # ↓ 转成灰度 PIL 图像，后续统一以灰度训练，CNN 输入通道数为 1。
    return Image.fromarray(arr, mode="L")


def _draw_text_lines(draw: ImageDraw.ImageDraw, rng: np.random.Generator, top: int, bottom: int,
                     left: int = 8, right: int = 88) -> None:
    """在指定区域画若干条灰色横线，模拟报告中的文字行。

    为什么要模拟文字行：版式分类器需要区分“报告”与“非报告”的宏观结构；
    真实文字在 32×32 下会退化成横线纹理，用横线表示既真实又稳定。
    """
    # ↓ 当前纵坐标从区域顶部开始。
    y = top
    # ↓ 每隔 4-6 像素画一行，直到接近区域底部。
    while y < bottom:
        # ↓ 行高 1-2 像素，模拟不同字号。
        height = int(rng.integers(1, 3))
        # ↓ 计算当前栏的可用宽度，窄栏（例如腹部报告左右两侧）也能安全取随机数。
        available = max(2, right - left - 2)
        # ↓ 行宽在可用宽度的 55%-100% 之间随机，避免超出边界。
        width = int(rng.integers(max(2, int(available * 0.55)), available + 1))
        # ↓ 起点偶尔右移，模拟项目符号或缩进。
        x0 = left + int(rng.integers(0, 4))
        # ↓ 文字灰度在 55-135 之间，比背景明显更深。
        gray = int(rng.integers(55, 136))
        # ↓ 画一条矩形当作一行文字。
        draw.rectangle([x0, y, min(right, x0 + width), y + height], fill=gray)
        # ↓ 下一行的间距在 3-6 像素之间。
        y += int(rng.integers(3, 7))


def _draw_table(draw: ImageDraw.ImageDraw, rng: np.random.Generator, box: tuple[int, int, int, int]) -> None:
    """在指定矩形内画一个简单表格，模拟“指标 / 数值 / 参考范围”三列结构。"""
    # ↓ 解包左上角与右下角。
    x0, y0, x1, y1 = box
    # ↓ 表格线灰度比文字浅，避免盖过文字纹理。
    line = 150
    # ↓ 画外框。
    draw.rectangle([x0, y0, x1, y1], outline=line, width=1)
    # ↓ 画两条竖线，把表格分成三列。
    for ratio in (0.42, 0.72):
        # ↓ 计算竖线横坐标。
        x = int(x0 + (x1 - x0) * ratio)
        # ↓ 从上到下画线。
        draw.line([x, y0, x, y1], fill=line, width=1)
    # ↓ 画三条横线，把表格分成四行。
    for ratio in (0.25, 0.5, 0.75):
        # ↓ 计算横线纵坐标。
        y = int(y0 + (y1 - y0) * ratio)
        # ↓ 从左到右画线。
        draw.line([x0, y, x1, y], fill=line, width=1)


def _common_overlay(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """给任意版式叠加抬头横条、文字行、表格与轻微旋转，增加样本多样性。"""
    # ↓ 复制图像，避免修改调用方传入的对象。
    img = img.copy()
    # ↓ 创建画笔。
    draw = ImageDraw.Draw(img)
    # ↓ 顶部抬头：深色矩形，模拟医院名称/报告标题。
    draw.rectangle([8, 5, 88, 9], fill=int(rng.integers(35, 70)))
    # ↓ 抬头下方画两行短文字，模拟患者信息。
    _draw_text_lines(draw, rng, 12, 20, left=8, right=70)
    # ↓ 右下角画表格，多数 CT 报告会用表格列出指标。
    if rng.random() < 0.8:
        # ↓ 表格区域随机在右下或底部。
        x0 = int(rng.integers(46, 56))
        y0 = int(rng.integers(58, 66))
        _draw_table(draw, rng, (x0, y0, 90, 90))
    # ↓ 整体随机旋转 -6 到 +6 度，模拟扫描歪斜；fillcolor 用纸张色，避免黑边。
    angle = float(rng.uniform(-6.0, 6.0))
    # ↓ resample 用双三次插值，旋转后更平滑。
    img = img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=245)
    # ↓ 25% 的样本加轻度高斯模糊，模拟对焦不准或复印件。
    if rng.random() < 0.25:
        # ↓ 模糊半径 0.4-1.3 像素，刚好让细线变软但不至于不可读。
        img = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.4, 1.3))))
    # ↓ 15% 的样本加一条随机遮挡带，模拟扫描装订线或手指遮挡。
    if rng.random() < 0.15:
        # ↓ 遮挡带随机水平或垂直。
        if rng.random() < 0.5:
            # ↓ 水平遮挡带的纵坐标。
            y0 = int(rng.integers(10, 80))
            # ↓ 画水平带。
            ImageDraw.Draw(img).rectangle([0, y0, CANVAS, y0 + int(rng.integers(3, 10))], fill=60)
        else:
            # ↓ 垂直遮挡带的横坐标。
            x0 = int(rng.integers(10, 80))
            # ↓ 画垂直带。
            ImageDraw.Draw(img).rectangle([x0, 0, x0 + int(rng.integers(3, 10)), CANVAS], fill=60)
    # ↓ 20% 的样本降低对比度，模拟曝光不足。
    if rng.random() < 0.20:
        # ↓ 转数组做线性压缩。
        arr = np.asarray(img, dtype=np.float32)
        # ↓ 对比度压到 55%-75%。
        factor = float(rng.uniform(0.55, 0.75))
        # ↓ 以 128 为中心压缩。
        arr = 128 + (arr - 128) * factor
        # ↓ 转回图像。
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="L")
    # ↓ 返回增强后的图像。
    return img


def draw_chest(rng: np.random.Generator) -> Image.Image:
    """绘制胸部 CT 报告版式：上半部左右两个深色肺野，中间纵隔，下部文字。"""
    # ↓ 先生成纸张底图。
    img = _paper(rng)
    # ↓ 画笔。
    draw = ImageDraw.Draw(img)
    # ↓ 左右肺野：椭圆填充深灰（空气在 CT 肺窗上呈黑色）。
    for cx in (29, 67):
        # ↓ 椭圆半径随机浮动，避免完全对称。
        rx = int(rng.integers(15, 19))
        # ↓ 纵向半径略大，肺野呈长椭圆。
        ry = int(rng.integers(20, 25))
        # ↓ 肺野灰度 55-90，比文字更黑。
        gray = int(rng.integers(55, 91))
        # ↓ 绘制椭圆。
        draw.ellipse([cx - rx, 26 - ry // 2, cx + rx, 26 + ry], fill=gray)
    # ↓ 纵隔：中间浅色竖条，把两肺分开。
    draw.rectangle([45, 24, 51, 62], fill=150)
    # ↓ 心脏轮廓：左下肺野内一个浅灰椭圆，模拟心影。
    draw.ellipse([30, 44, 48, 62], fill=110)
    # ↓ 有时在肺野里画一个小亮点，模拟结节。
    if rng.random() < 0.75:
        # ↓ 随机选择左肺或右肺。
        cx = int(rng.choice([29, 67])) + int(rng.integers(-8, 9))
        # ↓ 结节纵坐标。
        cy = int(rng.integers(30, 52))
        # ↓ 半径 1-3 像素。
        r = int(rng.integers(1, 4))
        # ↓ 亮灰填充。
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=210)
    # ↓ 下部文字行：模拟影像所见。
    _draw_text_lines(draw, rng, 66, 92, left=8, right=88)
    # ↓ 叠加抬头、表格与旋转。
    return _common_overlay(img, rng)


def draw_abdomen(rng: np.random.Generator) -> Image.Image:
    """绘制腹部 CT 报告版式：中央大圆形人体横断面，内部器官，文字在四周。"""
    # ↓ 纸张底图。
    img = _paper(rng)
    # ↓ 画笔。
    draw = ImageDraw.Draw(img)
    # ↓ 腹壁：大椭圆轮廓。
    draw.ellipse([22, 22, 74, 74], fill=120, outline=70, width=2)
    # ↓ 肝脏：左上区域深灰椭圆。
    draw.ellipse([26, 28, 46, 46], fill=95)
    # ↓ 脾脏：右上小椭圆。
    draw.ellipse([56, 28, 68, 40], fill=105)
    # ↓ 双肾：左右两个小椭圆。
    draw.ellipse([30, 52, 38, 60], fill=80)
    draw.ellipse([58, 52, 66, 60], fill=80)
    # ↓ 脊柱：底部中央亮圆。
    draw.ellipse([45, 64, 51, 70], fill=215)
    # ↓ 肠管：若干小圆随机分布。
    for _ in range(int(rng.integers(4, 9))):
        # ↓ 圆心。
        cx = int(rng.integers(40, 60))
        # ↓ 圆心的纵坐标。
        cy = int(rng.integers(40, 62))
        # ↓ 半径 1-3。
        r = int(rng.integers(1, 4))
        # ↓ 填充灰度。
        g = int(rng.integers(70, 140))
        # ↓ 绘制。
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=g)
    # ↓ 左右两侧文字行，模拟报告左右分栏。
    _draw_text_lines(draw, rng, 20, 92, left=2, right=19)
    _draw_text_lines(draw, rng, 20, 92, left=78, right=94)
    # ↓ 叠加抬头、表格与旋转。
    return _common_overlay(img, rng)


def draw_head(rng: np.random.Generator) -> Image.Image:
    """绘制头颅 CT 报告版式：中央颅骨环、脑实质纹理，文字在下方。"""
    # ↓ 纸张底图。
    img = _paper(rng)
    # ↓ 画笔。
    draw = ImageDraw.Draw(img)
    # ↓ 颅骨外环：椭圆填充中灰，再用更亮的轮廓表示骨窗。
    draw.ellipse([22, 14, 74, 66], fill=130, outline=225, width=3)
    # ↓ 脑实质：内部稍暗的椭圆。
    draw.ellipse([27, 19, 69, 61], fill=105)
    # ↓ 脑室：中央两个深色小形状。
    draw.ellipse([42, 30, 48, 38], fill=65)
    draw.ellipse([50, 30, 56, 38], fill=65)
    # ↓ 中线：一条浅色竖线。
    draw.line([48, 20, 48, 60], fill=150, width=1)
    # ↓ 有时画一个高密度小点，模拟钙化。
    if rng.random() < 0.6:
        # ↓ 圆心。
        cx = int(rng.integers(32, 64))
        # ↓ 纵坐标。
        cy = int(rng.integers(24, 56))
        # ↓ 半径。
        r = int(rng.integers(1, 3))
        # ↓ 绘制。
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=235)
    # ↓ 下部文字。
    _draw_text_lines(draw, rng, 70, 92, left=8, right=88)
    # ↓ 叠加抬头、表格与旋转。
    return _common_overlay(img, rng)


def draw_unreadable(rng: np.random.Generator) -> Image.Image:
    """绘制“不可读/低质量”版式：低对比、模糊、重噪声、遮挡或严重倾斜。"""
    # ↓ 先画一个类似胸部的结构，保证它不是纯噪声，只是“看不清”。
    img = draw_chest(rng)
    # ↓ 转成 numpy 数组做像素级退化。
    arr = np.asarray(img, dtype=np.float32)
    # ↓ 把对比度压缩到原来的 20%-35%，模拟曝光不足或复印件。
    factor = float(rng.uniform(0.20, 0.35))
    # ↓ 以 128 为中心做线性压缩，让图像整体发灰。
    arr = 128 + (arr - 128) * factor
    # ↓ 加入较强的高斯噪声，模拟扫描颗粒。
    arr = arr + rng.normal(0.0, 22.0, size=arr.shape)
    # ↓ 裁剪到合法范围并转回 uint8。
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    # ↓ 转回 PIL。
    img = Image.fromarray(arr, mode="L")
    # ↓ 高斯模糊，让文字线条糊成一片。
    img = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(1.2, 2.6))))
    # ↓ 画笔用于添加遮挡。
    draw = ImageDraw.Draw(img)
    # ↓ 50% 概率画一条大黑带，模拟扫描遮挡。
    if rng.random() < 0.5:
        # ↓ 黑带的纵坐标起点。
        y0 = int(rng.integers(20, 60))
        # ↓ 黑带高度 12-30 像素。
        h = int(rng.integers(12, 31))
        # ↓ 填充深灰。
        draw.rectangle([0, y0, CANVAS, y0 + h], fill=40)
    # ↓ 大幅旋转，进一步破坏版式。
    img = img.rotate(float(rng.uniform(-22, 22)), resample=Image.Resampling.BILINEAR, fillcolor=90)
    # ↓ 返回不可读样本。
    return img


# ↓ 版式名称到绘制函数的映射：训练循环按类别均匀采样。
DRAWERS = {
    "chest_ct": draw_chest,
    "abdominal_ct": draw_abdomen,
    "head_ct": draw_head,
    "unreadable": draw_unreadable,
}


def build_image_dataset(per_class: int = 190, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """生成四类版式图片并转换为 CNN 输入张量。

    返回：
        X: (N, 1, 32, 32) 的 float64 数组，取值 0-255（SmallCNN.fit 会自动除以 255）；
        y: (N,) 的整数标签，顺序与 CLASSES 一致。
    """
    # ↓ 固定随机数生成器，保证每次训练得到同一份数据（可复现）。
    rng = np.random.default_rng(seed)
    # ↓ 输入列表。
    images: list[np.ndarray] = []
    # ↓ 标签列表。
    labels: list[int] = []
    # ↓ 按类别循环，保证类别均衡。
    for class_index, class_name in enumerate(CLASSES):
        # ↓ 取出该类的绘制函数。
        drawer = DRAWERS[class_name]
        # ↓ 生成指定数量。
        for _ in range(per_class):
            # ↓ 绘制 96×96 灰度图。
            img = drawer(rng)
            # ↓ 缩放到 32×32：双三次插值保留版式结构，同时满足 CNN 输入尺寸。
            img = img.resize((INPUT_SIZE, INPUT_SIZE), resample=Image.Resampling.BICUBIC)
            # ↓ 转成 numpy 数组并归一化到 0-255 的浮点。
            arr = np.asarray(img, dtype=np.float64)
            # ↓ 在通道维前补 1，得到 (1, H, W)，与 SmallCNN 的 (C,H,W) 约定一致。
            arr = arr[None, :, :]
            # ↓ 加入极轻微的亮度抖动，提升对曝光差异的鲁棒性。
            arr = np.clip(arr * float(rng.uniform(0.92, 1.08)) + float(rng.uniform(-4, 4)), 0, 255)
            # ↓ 保存图像。
            images.append(arr)
            # ↓ 保存标签。
            labels.append(class_index)
    # ↓ 堆叠为四维张量。
    X = np.stack(images)
    # ↓ 标签转数组。
    y = np.asarray(labels, dtype=int)
    # ↓ 打印数据集概况，便于确认类别均衡。
    print(f"[images] generated {len(X)} samples, shape={X.shape}, classes={len(CLASSES)}")
    # ↓ 返回。
    return X, y


def evaluate_cnn(model: cnn.SmallCNN, X: np.ndarray, y: np.ndarray) -> dict:
    """在给定数据上评估 CNN，返回准确率、混淆矩阵与每类指标。"""
    # ↓ 预测类别。
    pred = model.predict(X)
    # ↓ 准确率。
    acc = ml.accuracy(y, pred)
    # ↓ 混淆矩阵：行是真实类别，列是预测类别。
    matrix = ml.confusion_matrix(y, pred, labels=list(range(len(CLASSES))))
    # ↓ 每类 precision/recall/f1。
    report = ml.classification_report(y, pred, labels=list(range(len(CLASSES))))
    # ↓ 返回结构化结果；numpy 数组转 list 才能写 JSON。
    return {"accuracy": round(float(acc), 4), "confusion": matrix.tolist(), "report": report}


def train_cnn(per_class: int = 170, epochs: int = 8, batch_size: int = 16, lr: float = 0.012) -> dict:
    """训练版式分类 CNN 并保存权重与元数据，返回元数据字典。"""
    # ↓ 计时开始。
    started = time.time()
    # ↓ 构建数据集。
    X, y = build_image_dataset(per_class=per_class, seed=42)
    # ↓ 按 80/20 划分训练集与测试集；固定种子保证可复现。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, y, test_size=0.2, seed=42)
    # ↓ 打印划分结果。
    print(f"[cnn] train={len(X_train)} test={len(X_test)}")
    # ↓ 创建 SmallCNN：输入 1 通道 32×32，输出 4 类；卷积通道 6/12，全连接 48。
    model = cnn.SmallCNN((1, INPUT_SIZE, INPUT_SIZE), len(CLASSES), conv1=6, conv2=12, hidden=48, seed=42)
    # ↓ 训练：交叉熵 + 动量 SGD，SmallCNN.fit 内部自动把 0-255 归一化到 0-1。
    model.fit(X_train, y_train, epochs=epochs, batch_size=batch_size, lr=lr, seed=42)
    # ↓ 训练集评估。
    train_metrics = evaluate_cnn(model, X_train, y_train)
    # ↓ 测试集评估。
    test_metrics = evaluate_cnn(model, X_test, y_test)
    # ↓ 保存权重：np.savez_compressed 会生成单个 .npz 文件，便于打包进 EXE。
    weights_path = os.path.join(MODEL_DIR, "report_cnn.npz")
    # ↓ 调用平台 SmallCNN 的 save 方法。
    model.save(weights_path)
    # ↓ 统计训练耗时。
    seconds = round(time.time() - started, 1)
    # ↓ 组织元数据：前端“模型”页需要这些字段。
    meta = {
        "name": "medreport-report-cnn",
        "task": "report layout classification",
        "classes": CLASSES,
        "labels": CLASS_LABELS,
        "in_shape": [1, INPUT_SIZE, INPUT_SIZE],
        "samples": int(len(X)),
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "per_class": int(per_class),
        "epochs": int(epochs),
        "batch_size": int(batch_size),
        "learning_rate": float(lr),
        "accuracy": test_metrics["accuracy"],
        "train_accuracy": train_metrics["accuracy"],
        "confusion": test_metrics["confusion"],
        "report": test_metrics["report"],
        "loss_history": [round(float(v), 4) for v in model.loss_history],
        "training_seconds": seconds,
        "weights_bytes": int(os.path.getsize(weights_path)),
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "SmallCNN (im2col convolution, ReLU, max-pooling, softmax), PyTorch-free NumPy implementation",
    }
    # ↓ 写元数据文件。
    with open(os.path.join(MODEL_DIR, "report_cnn_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；indent=2 让文件可读。
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    # ↓ 打印关键指标，终端输出便于写入报告。
    print(f"[cnn] test accuracy = {test_metrics['accuracy']:.4f}")
    # ↓ 打印混淆矩阵。
    print("[cnn] confusion matrix (rows=true, cols=pred):")
    # ↓ 逐行打印，列宽对齐。
    for row in test_metrics["confusion"]:
        print("      " + " ".join(f"{v:4d}" for v in row))
    # ↓ 打印每类指标。
    for index, class_name in enumerate(CLASSES):
        # ↓ 取出该类报告；classification_report 的键是字符串下标。
        item = test_metrics["report"].get(str(index), {})
        # ↓ 打印 precision/recall/f1。
        print(
            f"      {class_name:14s} P={item.get('precision', 0):.3f} R={item.get('recall', 0):.3f} F1={item.get('f1', 0):.3f}")
    # ↓ 打印耗时与文件大小。
    print(f"[cnn] trained in {seconds}s, weights {meta['weights_bytes']} bytes")
    # ↓ 返回元数据。
    return meta


# ------------------------------ 风险模型 ------------------------------

# ↓ 风险模型的特征名：顺序必须与训练和推理完全一致。
FEATURE_NAMES = [
    "nodule_size_mm",  # 最大肺结节直径
    "nodule_count",  # 结节数量
    "effusion_mm",  # 胸腔积液深度
    "lymph_node_mm",  # 淋巴结短径
    "liver_lesion_mm",  # 肝脏病灶最大径
    "kidney_stone_mm",  # 肾结石最大径
    "appendix_mm",  # 阑尾直径
    "aortic_deviation_mm",  # 主动脉直径相对 32.5mm 的偏移
    "bone_t_deficit",  # 骨密度 T 值相对 -1.0 的亏欠
    "calcium_score",  # 冠脉钙化积分
    "crp_mg_l",  # C 反应蛋白
    "abnormal_count",  # 超出参考范围的指标个数
]

# ↓ 风险类别：与前端徽标颜色一一对应。
RISK_CLASSES = ["low", "moderate", "high"]

# ↓ 规则打分权重：这些系数是“专家规则”的可读表达，训练与推理共用同一份。
RULE_WEIGHTS = {
    "nodule": 2.2,  # 结节每超过 8mm 10mm 的分值
    "count": 0.35,  # 每多一个结节
    "effusion": 1.0,  # 积液每超过 5mm 10mm
    "lymph": 0.8,  # 淋巴结每超过 10mm 5mm
    "liver": 0.9,  # 肝病灶每超过 10mm 20mm
    "stone": 0.4,  # 结石每超过 4mm 5mm
    "appendix": 1.6,  # 阑尾每超过 6mm 4mm
    "aortic": 0.8,  # 主动脉偏移每超过 7.5mm 10mm
    "bone": 1.0,  # 骨密度 T 值每低于 -1.0 1.5
    "calcium": 1.2,  # 钙化积分每超过 100 300
    "crp": 1.4,  # CRP 每超过 10mg/L 40
    "abnormal": 0.35,  # 每多一个异常指标
}
# ↓ 规则分档阈值：低于 1.0 为低风险，1.0-2.8 为中风险，>=2.8 为高风险。
RULE_THRESHOLDS = {"moderate": 1.0, "high": 2.8}


def rule_score(features: list[float]) -> float:
    """按可解释的专家规则给一组特征打分。

    这个函数是“规则层”，它的作用不是替代模型，而是提供可审计的下限：
    即使逻辑回归判断偏低，只要规则发现危急红标，业务层仍会把风险等级抬高。
    """
    # ↓ 把特征列表解包成具名变量，避免下标写错。
    (nodule, count, effusion, lymph, liver, stone, appendix,
     aortic_dev, bone_deficit, calcium, crp, abnormal) = features
    # ↓ 初始化分数。
    score = 0.0
    # ↓ 结节：只有超过 8mm 才计分，按每 10mm 线性累加。
    score += max(0.0, nodule - 8.0) / 10.0 * RULE_WEIGHTS["nodule"]
    # ↓ 结节数量：超过 2 个开始计分。
    score += max(0.0, count - 2.0) * RULE_WEIGHTS["count"]
    # ↓ 胸腔积液：超过 5mm 开始计分。
    score += max(0.0, effusion - 5.0) / 10.0 * RULE_WEIGHTS["effusion"]
    # ↓ 淋巴结：超过 10mm 开始计分。
    score += max(0.0, lymph - 10.0) / 5.0 * RULE_WEIGHTS["lymph"]
    # ↓ 肝脏病灶：超过 10mm 开始计分。
    score += max(0.0, liver - 10.0) / 20.0 * RULE_WEIGHTS["liver"]
    # ↓ 肾结石：超过 4mm 开始计分。
    score += max(0.0, stone - 4.0) / 5.0 * RULE_WEIGHTS["stone"]
    # ↓ 阑尾：超过 6mm 开始计分。
    score += max(0.0, appendix - 6.0) / 4.0 * RULE_WEIGHTS["appendix"]
    # ↓ 主动脉：偏移超过 7.5mm 开始计分。
    score += max(0.0, aortic_dev - 7.5) / 10.0 * RULE_WEIGHTS["aortic"]
    # ↓ 骨密度：T 值低于 -1.0 的部分计分。
    score += max(0.0, bone_deficit) / 1.5 * RULE_WEIGHTS["bone"]
    # ↓ 钙化积分：超过 100 开始计分。
    score += max(0.0, calcium - 100.0) / 300.0 * RULE_WEIGHTS["calcium"]
    # ↓ CRP：超过 10mg/L 开始计分。
    score += max(0.0, crp - 10.0) / 40.0 * RULE_WEIGHTS["crp"]
    # ↓ 异常指标个数：每多一个加固定分。
    score += abnormal * RULE_WEIGHTS["abnormal"]
    # ↓ 返回分数。
    return float(score)


def band_from_score(score: float) -> str:
    """把规则分数映射成风险区间，供训练标签与推理下限共用。"""
    # ↓ 达到高风险阈值。
    if score >= RULE_THRESHOLDS["high"]:
        return "high"
    # ↓ 达到中风险阈值。
    if score >= RULE_THRESHOLDS["moderate"]:
        return "moderate"
    # ↓ 其余为低风险。
    return "low"


def _sample_value(rng: np.random.Generator, normal: tuple[float, float], mild: tuple[float, float],
                  severe: tuple[float, float], p_abnormal: float, p_critical: float) -> float:
    """按“正常 / 轻度异常 / 危急”三段分布采样一个指标值。

    为什么用三段分布而不是单一均匀分布：
    真实筛查数据里大多数人正常，少数人轻度异常，极少数出现危急值；
    直接用均匀分布会让中间档样本太多或太少，模型学不好中风险。
    """
    # ↓ 先抽一个 0-1 的随机数，决定落在一段。
    roll = float(rng.random())
    # ↓ 落入危急段：用更靠外的取值范围。
    if roll < p_critical:
        # ↓ 返回危急值。
        return float(rng.uniform(*severe))
    # ↓ 落入轻度异常段：叠加在危急概率之后。
    if roll < p_critical + p_abnormal:
        # ↓ 返回轻度异常值。
        return float(rng.uniform(*mild))
    # ↓ 其余落入正常段。
    return float(rng.uniform(*normal))


def build_risk_dataset(n: int = 2200, seed: int = 7) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """生成合成风险数据：按三段分布采样指标，再用规则打分并加噪声得到标签。"""
    # ↓ 固定随机数。
    rng = np.random.default_rng(seed)
    # ↓ 特征行列表。
    rows: list[list[float]] = []
    # ↓ 标签列表。
    labels: list[int] = []
    # ↓ 同时保留每行的可读记录，便于打印样例。
    records: list[dict] = []
    # ↓ 定义正常值字典，供异常计数复用。
    normal_ranges = {
        "nodule_size_mm": (0.0, 8.0),
        "nodule_count": (0.0, 2.0),
        "effusion_mm": (0.0, 5.0),
        "lymph_node_mm": (0.0, 10.0),
        "liver_lesion_mm": (0.0, 10.0),
        "kidney_stone_mm": (0.0, 4.0),
        "appendix_mm": (0.0, 6.0),
        "calcium_score": (0.0, 100.0),
        "crp_mg_l": (0.0, 10.0),
    }
    # ↓ 生成 n 条。
    for _ in range(n):
        # ↓ 潜在严重度：0=轻、1=中、2=重；概率偏轻，接近筛查人群。
        severity = int(rng.choice([0, 1, 2], p=[0.42, 0.36, 0.22]))
        # ↓ 根据严重度设置“某个指标异常”的概率与“出现危急值”的概率。
        if severity == 0:
            # ↓ 轻症：只有约 10% 的指标轻度异常，不出现危急值。
            p_abnormal, p_critical = 0.10, 0.0
        elif severity == 1:
            # ↓ 中症：约 38% 的指标异常，2% 出现危急值。
            p_abnormal, p_critical = 0.38, 0.02
        else:
            # ↓ 重症：约 62% 的指标异常，10% 出现危急值。
            p_abnormal, p_critical = 0.62, 0.10
        # ↓ 结节直径：正常 0-6，轻度 6-11，危急 11-26。
        nodule = _sample_value(rng, (0.0, 6.0), (6.0, 11.0), (11.0, 26.0), p_abnormal, p_critical)
        # ↓ 结节数量：异常时 3-6 个，否则 0-2 个。
        count = float(rng.integers(3, 7) if rng.random() < p_abnormal else rng.integers(0, 3))
        # ↓ 胸腔积液：正常 0-5，轻度 5-15，危急 15-34。
        effusion = _sample_value(rng, (0.0, 5.0), (5.0, 15.0), (15.0, 34.0), p_abnormal, p_critical)
        # ↓ 淋巴结短径：正常 4-10，轻度 10-14，危急 14-22。
        lymph = _sample_value(rng, (4.0, 10.0), (10.0, 14.0), (14.0, 22.0), p_abnormal, p_critical)
        # ↓ 肝脏病灶：正常 0-10，轻度 10-24，危急 24-48；危急概率略低。
        liver = _sample_value(rng, (0.0, 10.0), (10.0, 24.0), (24.0, 48.0), p_abnormal, p_critical * 0.7)
        # ↓ 肾结石：正常 0-4，轻度 4-8，危急 8-14；结石很常见，异常概率略高。
        stone = _sample_value(rng, (0.0, 4.0), (4.0, 8.0), (8.0, 14.0), p_abnormal * 0.8, p_critical * 0.5)
        # ↓ 阑尾直径：正常 4-6，轻度 6-8.5，危急 8.5-14；异常概率略低。
        appendix = _sample_value(rng, (4.0, 6.0), (6.0, 8.5), (8.5, 14.0), p_abnormal * 0.7, p_critical * 0.8)
        # ↓ 主动脉直径：正常 30-40，轻度 41-46，危急 46-56。
        aorta = _sample_value(rng, (30.0, 40.0), (41.0, 46.0), (46.0, 56.0), p_abnormal * 0.8, p_critical * 0.4)
        # ↓ 偏移量：以 32.5mm 为参考中心。
        aortic_dev = abs(aorta - 32.5)
        # ↓ 骨密度 T 值：正常 -1 到 1.5，轻度 -2.5 到 -1，危急 -3.6 到 -2.5。
        bone_t = _sample_value(rng, (-1.0, 1.5), (-2.5, -1.0), (-3.6, -2.5), p_abnormal * 0.7, p_critical * 0.5)
        # ↓ 亏欠量：T 值低于 -1.0 的部分。
        bone_deficit = max(0.0, -1.0 - bone_t)
        # ↓ 钙化积分：正常 0-100，轻度 100-280，危急 280-750。
        calcium = _sample_value(rng, (0.0, 100.0), (100.0, 280.0), (280.0, 750.0), p_abnormal * 0.6, p_critical * 0.5)
        # ↓ CRP：正常 0-10，轻度 10-25，危急 25-95。
        crp = _sample_value(rng, (0.0, 10.0), (10.0, 25.0), (25.0, 95.0), p_abnormal * 0.9, p_critical * 0.6)
        # ↓ 先把没有 abnormal_count 的 11 个特征组装成字典。
        base = {
            "nodule_size_mm": nodule,
            "nodule_count": count,
            "effusion_mm": effusion,
            "lymph_node_mm": lymph,
            "liver_lesion_mm": liver,
            "kidney_stone_mm": stone,
            "appendix_mm": appendix,
            "aortic_deviation_mm": aortic_dev,
            "bone_t_deficit": bone_deficit,
            "calcium_score": calcium,
            "crp_mg_l": crp,
        }
        # ↓ 统计异常指标个数：直接比较参考范围，保证与业务层的 abnormal_count 口径一致。
        abnormal = 0.0
        # ↓ 遍历 11 个特征。
        for name, value in base.items():
            # ↓ 主动脉偏移 > 7.5mm 视为异常（对应直径 <25 或 >40）。
            if name == "aortic_deviation_mm":
                abnormal += 1.0 if value > 7.5 else 0.0
            # ↓ 骨密度亏欠 > 0 表示 T 值低于 -1.0。
            elif name == "bone_t_deficit":
                abnormal += 1.0 if value > 0.0 else 0.0
            # ↓ 其余特征查表。
            elif name in normal_ranges:
                low, high = normal_ranges[name]
                abnormal += 1.0 if (value < low or value > high) else 0.0
        # ↓ 组装完整特征向量，顺序严格按 FEATURE_NAMES。
        row = [base[name] for name in FEATURE_NAMES[:-1]] + [abnormal]
        # ↓ 计算规则分数。
        score = rule_score(row)
        # ↓ 加入少量测量噪声，避免标签完全由规则决定，让模型学习更平滑的边界。
        noisy = score + float(rng.normal(0.0, 0.28))
        # ↓ 规则分档。
        label_name = band_from_score(noisy)
        # ↓ 3% 标签噪声：模拟专家之间对临界病例的分歧。
        if rng.random() < 0.03:
            # ↓ 在相邻档位之间翻转；高/低不会直接互翻。
            if label_name == "moderate":
                label_name = "low" if rng.random() < 0.5 else "high"
            elif label_name == "low":
                label_name = "moderate"
            else:
                label_name = "moderate"
        # ↓ 保存特征。
        rows.append(row)
        # ↓ 保存标签下标。
        labels.append(RISK_CLASSES.index(label_name))
        # ↓ 保存可读记录。
        records.append({"score": round(score, 3), "label": label_name, **{k: round(v, 2) for k, v in base.items()},
                        "abnormal_count": int(abnormal)})
    # ↓ 转数组。
    X = np.asarray(rows, dtype=np.float64)
    # ↓ 标签数组。
    y = np.asarray(labels, dtype=int)
    # ↓ 打印类别分布。
    print(
        f"[risk] generated {len(X)} samples, features={len(FEATURE_NAMES)}, label counts={np.bincount(y, minlength=3).tolist()}")
    # ↓ 返回。
    return X, y, records


def train_risk_model(n: int = 2200, epochs: int = 900, lr: float = 0.20, l2: float = 1e-3) -> dict:
    """训练多分类逻辑回归风险模型并保存权重，返回元数据。"""
    # ↓ 计时。
    started = time.time()
    # ↓ 生成数据。
    X, y, records = build_risk_dataset(n=n, seed=7)
    # ↓ 按 80/20 划分训练/测试。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, y, test_size=0.2, seed=42)
    # ↓ 标准化：只用训练集计算均值与标准差，避免信息泄漏。
    mean = X_train.mean(axis=0)
    # ↓ 标准差为 0 的特征（例如常数列）用 1 代替，防止除零。
    std = X_train.std(axis=0)
    # ↓ 逐列替换 0。
    std = np.where(std < 1e-9, 1.0, std)
    # ↓ 标准化训练集。
    X_train_s = (X_train - mean) / std
    # ↓ 标准化测试集，使用同一组均值/标准差。
    X_test_s = (X_test - mean) / std
    # ↓ 创建逻辑回归：多分类 softmax，全批量梯度下降。
    model = ml.LogisticRegression(lr=lr, epochs=epochs, l2=l2, seed=42)
    # ↓ 训练。
    model.fit(X_train_s, y_train)
    # ↓ 预测测试集。
    pred = model.predict(X_test_s)
    # ↓ 准确率。
    acc = ml.accuracy(y_test, pred)
    # ↓ 混淆矩阵。
    matrix = ml.confusion_matrix(y_test, pred, labels=[0, 1, 2])
    # ↓ 每类指标。
    report = ml.classification_report(y_test, pred, labels=[0, 1, 2])
    # ↓ 训练耗时。
    seconds = round(time.time() - started, 1)
    # ↓ 组织元数据：包含推理所需的全部参数。
    meta = {
        "name": "medreport-risk-logistic",
        "task": "three-band risk estimation",
        "features": FEATURE_NAMES,
        "classes": RISK_CLASSES,
        "mean": [round(float(v), 6) for v in mean],
        "std": [round(float(v), 6) for v in std],
        "W": [[round(float(v), 6) for v in row] for row in model.W],
        "b": [round(float(v), 6) for v in model.b],
        "rule_weights": RULE_WEIGHTS,
        "rule_thresholds": RULE_THRESHOLDS,
        "samples": int(len(X)),
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "epochs": int(epochs),
        "learning_rate": float(lr),
        "l2": float(l2),
        "accuracy": round(float(acc), 4),
        "confusion": matrix.tolist(),
        "report": report,
        "training_seconds": seconds,
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "multinomial logistic regression (softmax, full-batch gradient descent, L2)",
        "example": records[0],
    }
    # ↓ 写模型文件。
    with open(os.path.join(MODEL_DIR, "risk_logistic.json"), "w", encoding="utf-8") as fh:
        # ↓ indent=2 便于阅读；中文不转义。
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    # ↓ 打印准确率。
    print(f"[risk] test accuracy = {acc:.4f}")
    # ↓ 打印混淆矩阵。
    print("[risk] confusion matrix (rows=true, cols=pred, order=low/moderate/high):")
    # ↓ 逐行。
    for row in matrix.tolist():
        print("      " + " ".join(f"{v:5d}" for v in row))
    # ↓ 打印每类指标。
    for index, class_name in enumerate(RISK_CLASSES):
        # ↓ 取出该类指标。
        item = report.get(str(index), {})
        # ↓ 打印。
        print(
            f"      {class_name:8s} P={item.get('precision', 0):.3f} R={item.get('recall', 0):.3f} F1={item.get('f1', 0):.3f}")
    # ↓ 打印耗时。
    print(f"[risk] trained in {seconds}s")
    # ↓ 返回元数据。
    return meta


def main() -> int:
    """训练入口：依次训练 CNN 与风险模型，打印汇总并返回退出码。"""
    # ↓ 确保输出目录存在。
    ensure_model_dir()
    # ↓ 打印开始信息。
    print("=" * 72)
    # ↓ 项目名与时间。
    print("MedReport offline training | synthetic CT report images + synthetic indicator data")
    # ↓ 分隔线。
    print("=" * 72)
    # ↓ 训练 CNN。
    cnn_meta = train_cnn(per_class=170, epochs=8, batch_size=16, lr=0.012)
    # ↓ 打印分隔线。
    print("-" * 72)
    # ↓ 训练风险模型。
    risk_meta = train_risk_model(n=2200, epochs=900, lr=0.20, l2=1e-3)
    # ↓ 打印汇总。
    print("=" * 72)
    # ↓ CNN 准确率。
    print(f"SUMMARY  CNN accuracy={cnn_meta['accuracy']:.4f}  risk accuracy={risk_meta['accuracy']:.4f}")
    # ↓ 输出路径。
    print(f"Saved    {os.path.join(MODEL_DIR, 'report_cnn.npz')}")
    # ↓ 输出元数据路径。
    print(f"Saved    {os.path.join(MODEL_DIR, 'report_cnn_meta.json')}")
    # ↓ 输出风险模型路径。
    print(f"Saved    {os.path.join(MODEL_DIR, 'risk_logistic.json')}")
    # ↓ 成功退出。
    print("=" * 72)
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 只有直接运行脚本时才训练；被其它模块 import 时不会产生副作用。
if __name__ == "__main__":
    # ↓ 用 sys.exit 传递退出码，便于构建脚本判断训练是否成功。
    sys.exit(main())
