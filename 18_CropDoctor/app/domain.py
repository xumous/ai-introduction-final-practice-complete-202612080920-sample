# -*- coding: utf-8 -*-
# ↑ 编码声明：本模块包含中文字段、中文审计详情与中文提示，必须使用 UTF-8。
"""
domain.py —— 农业病虫害识别与防治（Crop Doctor）的业务后端。

核心流程：
1. 前端上传叶片照片，平台把文件保存到 data/uploads 并返回 stored_name；
2. 本模块读取图片，居中裁成正方形并缩放到 48×48 RGB，输入预训练的 SmallCNN；
3. 网络输出 8 个类别（稻瘟病、白叶枯病、小麦锈病、玉米大斑病、番茄早疫病、
   葡萄霜霉病、马铃薯晚疫病、健康）的概率分布；
4. 若用户补充了文字症状，则用关键词先验与图像概率做“多模态融合”，
   融合权重在响应中公开，便于追溯；
5. 根据融合结果、置信度差距、病害基础风险与“严重”类关键词计算严重度建议；
6. 从 diseases.json 读取双语症状、病因、有机防治、生物防治、化学安全与防治日历；
7. 用离线 TF-IDF/BM25 检索 corpus.json，返回可核对的知识证据；
8. 写入诊断历史（按用户隔离），并提供知识库、示例图、历史、统计、模型与管理端接口。

所有接口位于 /api/domain 下，除特别说明外都需要登录；
普通用户只能访问自己的上传与历史，管理员可以查看管理端总览。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 解析知识库、关键词、模型元数据与历史 JSON。
import logging  # ↑ 模型缺失或图片损坏时写警告，便于排查。
import math  # ↑ 指数函数用于把颜色距离转成概率。
import os  # ↑ 拼接模型、上传文件与示例图路径。

import numpy as np  # ↑ 图像数组、概率排序与 K-Means 特征矩阵。
from flask import Blueprint, g, jsonify, request, send_from_directory  # ↑ Flask 路由、请求与文件响应。
from PIL import Image  # ↑ 读取上传图片并缩放到网络输入尺寸。

from . import config, db, llm  # ↑ 路径、数据层与离线检索模型。
from .auth import admin_required, login_required  # ↑ 登录与管理员校验装饰器。
from .core.cnn import SmallCNN  # ↑ 平台提供的纯 NumPy 卷积网络。
from .core.ml import KMeans  # ↑ 用于按症状特征对病害做无监督分组。

# ↓ 业务蓝图：前缀固定为 /api/domain，避免与平台 /api/auth、/api/admin 冲突。
bp = Blueprint("crop_doctor", __name__, url_prefix="/api/domain")

# ↓ 模块日志器：模型加载失败时记录原因，而不是让整个应用启动失败。
LOGGER = logging.getLogger("domain.crop_doctor")

# ↓ 网络输入尺寸：必须与 ml/train_crop.py 中的 INPUT_SIZE 完全一致。
INPUT_SIZE = 48
# ↑ 训练与推理尺寸不一致会让卷积特征错位，准确率断崖式下降。

# ↓ 融合权重：图像证据占 72%，文字症状占 28%。
IMAGE_WEIGHT = 0.72
# ↑ 图像是主证据，文字用于纠正“同色不同病”的混淆；固定权重便于在界面解释。
TEXT_WEIGHT = 0.28
# ↑ 两者相加为 1，保证融合后仍是概率分布。

# ↓ 症状特征维度顺序：与 diseases.json 中每个类别的 traits 字典保持一致。
TRAIT_KEYS = ["spot", "streak", "rust", "ring", "mildew", "wilt", "yellow", "dark"]
# ↑ K-Means 的输入向量按此顺序排列，否则分组结果没有意义。

# ↓ 每个主特征对应的“症状组”名称；当 K-Means 质心在某个维度最大时使用。
GROUP_NAMES = {
    "spot": {"en": "Spot and lesion group", "zh": "斑点与病斑型"},
    "streak": {"en": "Streak and blight group", "zh": "条斑与枯萎型"},
    "rust": {"en": "Rust and pustule group", "zh": "锈斑与疱斑型"},
    "ring": {"en": "Concentric ring group", "zh": "同心轮纹型"},
    "mildew": {"en": "Mold and mildew group", "zh": "霉层与霜霉型"},
    "wilt": {"en": "Wilt and collapse group", "zh": "萎蔫与塌陷型"},
    "yellow": {"en": "Yellowing group", "zh": "黄化型"},
    "dark": {"en": "Dark necrosis group", "zh": "暗色坏死型"},
}
# ↑ 这些名称会展示在知识库筛选与病害详情中，属于可解释的无监督聚类结果。

# ↓ 严重度等级名称：0=低、1=观察、2=尽快处理、3=紧急。
SEVERITY_LABELS = {
    0: {"en": "Low risk", "zh": "低风险"},
    1: {"en": "Watch closely", "zh": "需要观察"},
    2: {"en": "Act soon", "zh": "尽快处理"},
    3: {"en": "Urgent", "zh": "紧急处理"},
}
# ↑ 前端用不同颜色徽标展示这些等级。

# ↓ 文字中出现这些词时，说明农户观察到的情况较重，严重度加一。
SEVERE_TERMS = [
    "severe", "rapid", "spreading fast", "whole field", "entire field", "wilting",
    "collapse", "dying", "heavy", "outbreak", "大面积", "迅速", "快速蔓延", "严重",
    "整片", "全田", "枯萎", "枯死", "暴发", "流行",
]


# ↑ 中英文都覆盖，避免只支持一种语言。


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取，保证中文名称正确。
        with open(path, "r", encoding="utf-8") as handle:
            # ↓ 解析并返回。
            return json.load(handle)
    except Exception:
        # ↓ 任何失败都返回默认值，由调用方决定降级行为。
        return default


# ------------------------------ 知识库与模型元数据 ------------------------------

# ↓ 读取 8 个病害的双语知识库。
_DISEASE_SEED = _load_json(os.path.join(config.SEED_DIR, "diseases.json"), {"diseases": []})
# ↓ 以 key 为索引，便于 O(1) 查找。
DISEASES = {item["key"]: item for item in _DISEASE_SEED.get("diseases", [])}
# ↑ 字典保持插入顺序，因此 DISEASES.keys() 的顺序与 JSON 中一致。

# ↓ 读取关键词先验配置。
_KEYWORD_SEED = _load_json(os.path.join(config.SEED_DIR, "symptom_keywords.json"), {"groups": []})
# ↓ 关键词组列表。
KEYWORD_GROUPS = [row for row in _KEYWORD_SEED.get("groups", []) if
                  isinstance(row, dict) and row.get("class") in DISEASES]
# ↑ 过滤掉知识库中不存在的类别，避免模型输出下标越界。

# ↓ 读取模型元数据。
_MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "crop_meta.json"), {})
# ↓ 类别顺序：优先使用训练元数据，保证输出下标与训练时一致。
LABELS = list(_MODEL_META.get("labels") or list(DISEASES.keys()))
# ↑ 模型缺失时退回知识库顺序，仍然可以给出规则结果。
LABELS = [key for key in LABELS if key in DISEASES]
# ↑ 只保留知识库中真实存在的类别，防止元数据与知识库不同步。

# ↓ 离线检索模型：加载 corpus.json 中的双语段落，用于返回知识证据。
BRAIN = llm.get_engine("crop_doctor", ["corpus.json"])


# ------------------------------ 模型加载 ------------------------------

def _load_model():
    """加载 SmallCNN 权重；失败时返回 None，让业务降级到颜色规则。"""
    # ↓ 权重文件路径。
    npz_path = os.path.join(config.MODEL_DIR, "crop_cnn.npz")
    # ↓ 文件不存在或类别为空则不加载。
    if not os.path.isfile(npz_path) or not LABELS:
        # ↓ 记录警告，说明会使用规则降级。
        LOGGER.warning("Crop model weights missing at %s; using colour heuristic.", npz_path)
        # ↓ 返回空模型。
        return None
    # ↓ try 包裹加载过程：损坏的 npz、版本不匹配都不应阻止应用启动。
    try:
        # ↓ 实例化与训练时完全一致的结构。
        model = SmallCNN(in_shape=(3, INPUT_SIZE, INPUT_SIZE), n_classes=len(LABELS),
                         conv1=int(_MODEL_META.get("conv1", 8)), conv2=int(_MODEL_META.get("conv2", 16)),
                         hidden=int(_MODEL_META.get("hidden", 64)), seed=42)
        # ↓ 加载权重。
        model.load(npz_path)
        # ↓ 记录成功日志。
        LOGGER.info("Crop SmallCNN loaded: classes=%s accuracy=%s", len(LABELS), _MODEL_META.get("accuracy"))
        # ↓ 返回模型。
        return model
    except Exception:
        # ↓ 记录完整异常，便于判断是文件损坏还是结构不匹配。
        LOGGER.exception("Failed to load crop model; falling back to colour heuristic.")
        # ↓ 返回空模型。
        return None


# ↓ 模块级模型实例；None 表示使用规则降级。
MODEL = _load_model()


# ↑ 在模块导入时加载一次，后续请求复用，避免每次识别都读磁盘。


# ------------------------------ 无监督症状分组 ------------------------------

def _build_symptom_groups() -> tuple[list[dict], dict]:
    """用 K-Means 按症状特征向量把病害分成 3 组，并返回分组与映射。

    为什么用 K-Means：不同病害在“斑点、条斑、锈斑、轮纹、霉层、萎蔫、黄化、暗斑”
    八个维度上有不同的强度分布，K-Means 能自动找出相似的病害，
    比人工写死分组更客观，也把课程中的聚类算法真正用到了业务上。
    """
    # ↓ 只对有完整 traits 的“病害”类别做聚类；健康类别单独成组。
    keys = [key for key in LABELS if key != "healthy" and isinstance(DISEASES[key].get("traits"), dict)]
    # ↓ 类别不足 3 个时无法聚成 3 组，直接返回单组。
    if len(keys) < 3:
        # ↓ 单组兜底。
        groups = [{"index": 0, "label_en": "All diseases", "label_zh": "全部病害", "members": list(DISEASES.keys())}]
        # ↓ 映射。
        mapping = {key: 0 for key in DISEASES}
        # ↓ 返回。
        return groups, mapping
    # ↓ 构造特征矩阵：每行一个病害，每列一个症状维度。
    features = np.asarray(
        [[float(DISEASES[key].get("traits", {}).get(trait, 0.0)) for trait in TRAIT_KEYS] for key in keys],
        dtype=np.float64)
    # ↓ 训练 K-Means；固定随机种子保证每次启动分组一致。
    model = KMeans(n_clusters=3, n_init=6, max_iter=100, seed=42).fit(features)
    # ↓ 每个类别的簇编号。
    cluster_ids = [int(v) for v in model.labels_]
    # ↓ 计算每个簇的质心，用于给簇起可读名字。
    centroids = model.cluster_centers
    # ↓ 结果列表。
    groups = []
    # ↓ 已使用的名称，防止两个簇得到同名标签。
    used_names: dict[str, int] = {}
    # ↓ 逐簇。
    for cluster_index in range(3):
        # ↓ 该簇成员。
        members = [key for key, cid in zip(keys, cluster_ids) if cid == cluster_index]
        # ↓ 空簇跳过（极端情况下可能出现）。
        if not members:
            continue
        # ↓ 质心。
        centroid = centroids[cluster_index]
        # ↓ 最大维度下标。
        dominant_index = int(np.argmax(centroid))
        # ↓ 最大维度对应的特征名。
        dominant = TRAIT_KEYS[dominant_index]
        # ↓ 取对应名称。
        label = dict(GROUP_NAMES.get(dominant, GROUP_NAMES["spot"]))
        # ↓ 如果名称重复，追加序号以区分。
        if label["en"] in used_names:
            # ↓ 计数加一。
            used_names[label["en"]] += 1
            # ↓ 取出当前计数，避免修改名称后再次查表导致键不存在。
            repeat = used_names[label["en"]]
            # ↓ 名称追加序号。
            label["en"] = label["en"] + " " + str(repeat)
            # ↓ 中文也追加序号。
            label["zh"] = label["zh"] + " " + str(repeat)
        else:
            # ↓ 首次使用。
            used_names[label["en"]] = 1
        # ↓ 组装分组。
        groups.append({
            "index": len(groups),
            "label_en": label["en"],
            "label_zh": label["zh"],
            "dominant": dominant,
            "members": members,
        })
    # ↓ 健康类别不属于任何病斑组，单独作为“健康基线”组。
    if "healthy" in DISEASES:
        # ↓ 追加到分组列表，索引顺延。
        groups.append({
            "index": len(groups),
            "label_en": "Healthy baseline",
            "label_zh": "健康基线",
            "dominant": "green",
            "members": ["healthy"],
        })
    # ↓ 建立类别到组号的映射。
    mapping = {}
    # ↓ 逐组记录。
    for group in groups:
        # ↓ 逐成员。
        for key in group["members"]:
            # ↓ 写入映射。
            mapping[key] = group["index"]
    # ↓ 返回。
    return groups, mapping


# ↓ 症状分组与映射在模块导入时计算一次。
SYMPTOM_GROUPS, SYMPTOM_GROUP_OF = _build_symptom_groups()


# ------------------------------ 示例图清单 ------------------------------

def _load_samples() -> list[dict]:
    """读取示例清单，只保留磁盘上真实存在的图片。"""
    # ↓ 清单文件。
    manifest = _load_json(os.path.join(config.SEED_DIR, "sample_manifest.json"), {"items": []})
    # ↓ 结果列表。
    items = []
    # ↓ 逐条。
    for row in manifest.get("items", []):
        # ↓ key 必须合法。
        key = str(row.get("key", "")).strip()
        # ↓ 未知类别跳过。
        if key not in DISEASES:
            continue
        # ↓ 相对路径。
        relative = str(row.get("file", "models/samples/" + key + ".png"))
        # ↓ 绝对路径以资源根目录为基准。
        path = os.path.join(config.RESOURCE_DIR, relative.replace("/", os.sep))
        # ↓ 模型缺失时也可能存在示例图；只要文件存在就展示。
        if not os.path.isfile(path):
            continue
        # ↓ 补充知识库中的作物名。
        item = DISEASES[key]
        # ↓ 追加。
        items.append({
            "key": key,
            "name_en": row.get("name_en") or item["name_en"],
            "name_zh": row.get("name_zh") or item["name_zh"],
            "crop_en": item["crop_en"],
            "crop_zh": item["crop_zh"],
            "true_class": key,
        })
    # ↓ 返回。
    return items


# ↓ 可用示例列表。
SAMPLES = _load_samples()


# ------------------------------ 通用工具 ------------------------------

def _group_payload(key: str) -> dict:
    """返回类别所属的症状组信息。"""
    # ↓ 组号。
    index = SYMPTOM_GROUP_OF.get(key)
    # ↓ 找不到时返回空结构。
    if index is None:
        return {"index": -1, "label_en": "Ungrouped", "label_zh": "未分组"}
    # ↓ 查找组对象。
    for group in SYMPTOM_GROUPS:
        # ↓ 命中。
        if group["index"] == index:
            # ↓ 返回精简字段。
            return {"index": group["index"], "label_en": group["label_en"], "label_zh": group["label_zh"]}
    # ↓ 兜底。
    return {"index": -1, "label_en": "Ungrouped", "label_zh": "未分组"}


def _summary(item: dict) -> dict:
    """把病害数据裁剪为列表卡片需要的轻量字段。"""
    # ↓ 显式列字段，避免把整段治疗文本塞进列表响应。
    return {
        "key": item["key"],
        "crop_en": item["crop_en"],
        "crop_zh": item["crop_zh"],
        "name_en": item["name_en"],
        "name_zh": item["name_zh"],
        "pathogen_en": item["pathogen_en"],
        "pathogen_zh": item["pathogen_zh"],
        "type_en": item["type_en"],
        "type_zh": item["type_zh"],
        "description_en": item["description_en"],
        "description_zh": item["description_zh"],
        "severity_base": int(item.get("severity_base", 1)),
        "spread_risk": item.get("spread_risk", "moderate"),
        "tags_en": item.get("tags_en", []),
        "tags_zh": item.get("tags_zh", []),
        "symptom_group": _group_payload(item["key"]),
    }


def _detail(item: dict) -> dict:
    """返回详情页与诊断结果需要的完整双语内容。"""
    # ↓ 在摘要基础上追加详细字段。
    payload = _summary(item)
    # ↓ 症状列表。
    payload["symptoms_en"] = item.get("symptoms_en", [])
    # ↓ 中文症状。
    payload["symptoms_zh"] = item.get("symptoms_zh", [])
    # ↓ 病因。
    payload["causes_en"] = item.get("causes_en", [])
    # ↓ 中文病因。
    payload["causes_zh"] = item.get("causes_zh", [])
    # ↓ 有机防治。
    payload["organic_en"] = item.get("organic_en", [])
    # ↓ 中文有机防治。
    payload["organic_zh"] = item.get("organic_zh", [])
    # ↓ 生物防治。
    payload["biocontrol_en"] = item.get("biocontrol_en", [])
    # ↓ 中文生物防治。
    payload["biocontrol_zh"] = item.get("biocontrol_zh", [])
    # ↓ 化学安全参考。
    payload["chemical_safety_en"] = item.get("chemical_safety_en", [])
    # ↓ 中文化学安全参考。
    payload["chemical_safety_zh"] = item.get("chemical_safety_zh", [])
    # ↓ 防治日历。
    payload["prevention"] = item.get("prevention", [])
    # ↓ 紧急度提示。
    payload["urgency_en"] = item.get("urgency_en", "")
    # ↓ 中文紧急度。
    payload["urgency_zh"] = item.get("urgency_zh", "")
    # ↓ 返回完整对象。
    return payload


def _prepare_image(path: str) -> np.ndarray:
    """读取图片、居中裁成正方形、缩放到 48×48，并转成 (1,3,48,48) 数组。"""
    # ↓ with 保证文件句柄及时关闭。
    with Image.open(path) as image:
        # ↓ 统一转 RGB：PNG 可能带透明通道，灰度图也要补成三通道。
        rgb = image.convert("RGB")
        # ↓ 原始宽高。
        width, height = rgb.size
        # ↓ 取短边作为正方形边长，避免拉伸变形。
        side = min(width, height)
        # ↓ 居中裁剪的左上角。
        left = (width - side) // 2
        # ↓ 上边界。
        top = (height - side) // 2
        # ↓ 裁剪正方形。
        square = rgb.crop((left, top, left + side, top + side))
        # ↓ 缩放到网络输入尺寸；LANCZOS 与训练时的降采样方式一致，能保留小病斑。
        resized = square.resize((INPUT_SIZE, INPUT_SIZE), Image.LANCZOS)
        # ↓ 转 float64 数组，保持 0-255 量纲；网络内部会自动除以 255。
        array = np.asarray(resized, dtype=np.float64)
    # ↓ PIL 输出 (H,W,C)，转置为 (C,H,W) 并补 batch 维。
    return array.transpose(2, 0, 1)[None, :, :, :]


def _colour_fractions(batch: np.ndarray) -> dict:
    """统计图像中绿、黄、褐、白、橙、暗六类像素的比例，供规则降级使用。"""
    # ↓ 取出 H×W×3 并展平，便于向量化判断。
    pixels = batch[0].transpose(1, 2, 0).reshape(-1, 3)
    # ↓ 红色通道。
    r = pixels[:, 0]
    # ↓ 绿色通道。
    g = pixels[:, 1]
    # ↓ 蓝色通道。
    b = pixels[:, 2]
    # ↓ 最大通道值。
    mx = pixels.max(axis=1)
    # ↓ 最小通道值。
    mn = pixels.min(axis=1)
    # ↓ 初始化计数。
    counts = {"green": 0, "yellow": 0, "brown": 0, "white": 0, "orange": 0, "dark": 0}
    # ↓ 逐像素分类：先判断最特征化的颜色，避免类别重叠。
    for i in range(len(pixels)):
        # ↓ 暗像素优先：阴影与黑斑。
        if mx[i] < 70:
            counts["dark"] += 1
        # ↓ 白色/灰色：霉层、水渍、反光。
        elif mn[i] > 150 and (mx[i] - mn[i]) < 45:
            counts["white"] += 1
        # ↓ 橙色：锈病孢子堆。
        elif r[i] > 140 and 55 < g[i] < 145 and b[i] < 85 and r[i] > g[i] * 1.25:
            counts["orange"] += 1
        # ↓ 黄色：黄化、细菌条斑、油渍斑。
        elif r[i] > 110 and g[i] > 100 and b[i] < 95 and r[i] > b[i] + 35:
            counts["yellow"] += 1
        # ↓ 褐色：坏死病斑与土壤。
        elif r[i] > g[i] > b[i] and r[i] < 190 and b[i] < 105:
            counts["brown"] += 1
        # ↓ 绿色：健康叶片。
        elif g[i] > r[i] * 1.05 and g[i] > b[i] * 1.05:
            counts["green"] += 1
    # ↓ 分母。
    total = max(1, len(pixels))
    # ↓ 转成比例。
    return {key: counts[key] / total for key in counts}


def _heuristic_proba(batch: np.ndarray) -> dict:
    """模型缺失时的颜色规则降级：按颜色比例与各类别视觉画像的距离给出概率。"""
    # ↓ 当前图像的颜色比例。
    fractions = _colour_fractions(batch)
    # ↓ 临时分数。
    scores = {}
    # ↓ 遍历每个类别。
    for key, item in DISEASES.items():
        # ↓ 该类的视觉画像。
        profile = item.get("visual", {})
        # ↓ 计算六维欧氏距离。
        distance = math.sqrt(
            sum((fractions.get(channel, 0.0) - float(profile.get(channel, 0.0))) ** 2 for channel in fractions))
        # ↓ 指数核把距离转成亲和度；0.30 是经验尺度。
        scores[key] = math.exp(-distance / 0.30)
    # ↓ 归一化。
    total = sum(scores.values()) or 1.0
    # ↓ 返回概率字典。
    return {key: value / total for key, value in scores.items()}


def _predict(batch: np.ndarray) -> tuple[dict, str]:
    """执行推理，返回 {类别 key: 概率} 与使用的算法标识。"""
    # ↓ 模型可用时走卷积网络。
    if MODEL is not None:
        # ↓ predict_proba 返回 (1, n_classes)。
        probabilities = MODEL.predict_proba(batch)[0]
        # ↓ 组装成 key -> 概率。
        result = {LABELS[index]: float(probabilities[index]) for index in range(min(len(LABELS), len(probabilities)))}
        # ↓ 对知识库中未出现在模型里的类别补 0，保证融合时键集合一致。
        for key in DISEASES:
            # ↓ 缺失补零。
            result.setdefault(key, 0.0)
        # ↓ 返回结果与算法名。
        return result, "cnn"
    # ↓ 模型缺失时走颜色规则。
    return _heuristic_proba(batch), "rules"


def _match_symptoms(text: str) -> tuple[dict, list[dict], bool]:
    """把文字症状匹配到关键词组，返回文本先验、命中列表与是否存在命中。

    先验构造：每个类别先给一个很小的平滑底数，命中一个关键词组就累加该组权重；
    最后归一化为概率分布。这样“没有命中”时先验接近均匀，不会误导融合。
    """
    # ↓ 空文本直接返回均匀先验。
    if not text or not text.strip():
        # ↓ 均匀分布。
        uniform = {key: 1.0 / max(1, len(DISEASES)) for key in DISEASES}
        # ↓ 返回。
        return uniform, [], False
    # ↓ 统一小写，英文关键词按子串匹配。
    low = text.lower()
    # ↓ 每个类别的累计证据分。
    scores = {key: 0.0 for key in DISEASES}
    # ↓ 命中记录。
    matches = []
    # ↓ 逐关键词组。
    for group in KEYWORD_GROUPS:
        # ↓ 目标类别。
        class_key = group.get("class")
        # ↓ 该组的中英文关键词。
        terms = list(group.get("terms_en", [])) + list(group.get("terms_zh", []))
        # ↓ 该组命中的词。
        hit_terms = []
        # ↓ 逐词检查。
        for term in terms:
            # ↓ 空词跳过。
            if not term:
                continue
            # ↓ 英文词转小写；中文保持原样。
            needle = str(term).lower()
            # ↓ 子串命中即记录。
            if needle in low:
                # ↓ 同一组内同一个词只记录一次。
                if term not in hit_terms:
                    hit_terms.append(term)
        # ↓ 没有命中则继续。
        if not hit_terms:
            continue
        # ↓ 组权重。
        weight = float(group.get("weight", 1.0))
        # ↓ 每组只累加一次权重，避免同一组多个近义词重复加权。
        scores[class_key] += weight
        # ↓ 记录命中，供前端展示“症状证据”。
        matches.append({
            "class": class_key,
            "name_en": DISEASES[class_key]["name_en"],
            "name_zh": DISEASES[class_key]["name_zh"],
            "label_en": group.get("label_en", ""),
            "label_zh": group.get("label_zh", ""),
            "terms": hit_terms[:6],
            "weight": round(weight, 3),
        })
    # ↓ 是否至少命中一组。
    matched = bool(matches)
    # ↓ 平滑底数。
    base = 0.02
    # ↓ 原始分数。
    raw = {key: scores[key] + base for key in DISEASES}
    # ↓ 总和。
    total = sum(raw.values()) or 1.0
    # ↓ 归一化先验。
    prior = {key: raw[key] / total for key in raw}
    # ↓ 返回。
    return prior, matches, matched


def _fuse(image_probs: dict, text_prior: dict, matched: bool) -> tuple[dict, dict]:
    """把图像概率与文本先验加权融合，并返回融合说明。"""
    # ↓ 文本未命中关键词时，图像权重为 1，文本不参与。
    if not matched:
        # ↓ 融合结果等于图像概率。
        fused = dict(image_probs)
        # ↓ 说明结构。
        info = {
            "image_weight": 1.0,
            "text_weight": 0.0,
            "text_used": False,
            "note_en": "No symptom keyword matched; the result relies on the image only.",
            "note_zh": "未匹配到症状关键词，结果仅依据图像。",
        }
        # ↓ 返回。
        return fused, info
    # ↓ 正常融合：逐类别加权求和。
    fused = {key: IMAGE_WEIGHT * float(image_probs.get(key, 0.0)) + TEXT_WEIGHT * float(text_prior.get(key, 0.0)) for
             key in DISEASES}
    # ↓ 归一化，消除浮点误差。
    total = sum(fused.values()) or 1.0
    # ↓ 归一化。
    fused = {key: value / total for key, value in fused.items()}
    # ↓ 说明结构。
    info = {
        "image_weight": IMAGE_WEIGHT,
        "text_weight": TEXT_WEIGHT,
        "text_used": True,
        "note_en": "Fused probability = 0.72 x CNN probability + 0.28 x symptom keyword prior.",
        "note_zh": "融合概率 = 0.72 × CNN 概率 + 0.28 × 症状关键词先验。",
    }
    # ↓ 返回。
    return fused, info


def _ranked_classes(fused: dict, image_probs: dict, text_prior: dict) -> list[dict]:
    """把融合概率按降序排列，并为每个类别补充图像/文本分项概率。"""
    # ↓ 按融合概率降序。
    ordered = sorted(fused.items(), key=lambda pair: pair[1], reverse=True)
    # ↓ 结果列表。
    items = []
    # ↓ 逐项组装。
    for key, probability in ordered:
        # ↓ 病害对象必须存在。
        item = DISEASES.get(key)
        # ↓ 不存在跳过。
        if not item:
            continue
        # ↓ 追加。
        items.append({
            "key": key,
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "crop_en": item["crop_en"],
            "crop_zh": item["crop_zh"],
            "probability": round(float(probability), 5),
            "percent": round(float(probability) * 100, 2),
            "image_probability": round(float(image_probs.get(key, 0.0)), 5),
            "text_probability": round(float(text_prior.get(key, 0.0)), 5),
        })
    # ↓ 返回。
    return items


def _severity(top_key: str, confidence: float, margin: float, matches: list[dict], text: str) -> dict:
    """计算严重度等级、扩散风险与行动建议。

    评分逻辑完全可解释：
    - 基础分来自病害本身的危险程度（diseases.json 的 severity_base）；
    - 融合置信度高且与第二名差距大，说明证据明确，加一分；
    - 文字中出现“严重/迅速/全田”等词，加一分；
    - 置信度很低时减一分，提醒用户补拍照片而不是盲目喷药。
    """
    # ↓ 基础分。
    level = int(DISEASES[top_key].get("severity_base", 1))
    # ↓ 证据明确：高置信度且与第二名拉开差距。
    if confidence >= 0.78 and margin >= 0.25:
        # ↓ 加一分。
        level += 1
    # ↓ 文字提示严重。
    low = (text or "").lower()
    # ↓ 是否存在严重类关键词。
    severe_hits = [term for term in SEVERE_TERMS if term.lower() in low]
    # ↓ 有则加一分。
    if severe_hits:
        # ↓ 加一分。
        level += 1
    # ↓ 置信度低时降级，提示补拍。
    if confidence < 0.45:
        # ↓ 减一分。
        level -= 1
    # ↓ 健康类别永远是最低风险，不因为置信度高而升级。
    if top_key == "healthy":
        # ↓ 归零。
        level = 0
    # ↓ 限制在 0-3。
    level = max(0, min(3, level))
    # ↓ 扩散风险：高风险病害至少为 moderate，等级 3 直接 high。
    spread = DISEASES[top_key].get("spread_risk", "moderate")
    # ↓ 等级 3 一律视为高风险。
    if level >= 3:
        # ↓ 覆盖。
        spread = "high"
    # ↓ 等级 0 且原风险为 high 时保持 high（不能因为不确定就忽视）。
    if level == 0 and DISEASES[top_key].get("spread_risk") == "high":
        # ↓ 保持。
        spread = "high"
    # ↓ 行动窗口。
    windows = {
        0: {"en": "No urgent action; keep weekly monitoring.", "zh": "无需紧急处理，保持每周监测。"},
        1: {"en": "Monitor every 2-3 days and remove visible lesions.", "zh": "每 2-3 天复查一次，并摘除可见病斑。"},
        2: {"en": "Act within 24-48 hours; isolate the affected block.", "zh": "24-48 小时内处理，隔离发病区块。"},
        3: {"en": "Act today; remove heavily infected plants and protect neighbours.",
            "zh": "今天就处理；清除重病株并保护周边田块。"},
    }
    # ↓ 建议列表（英文）。
    advice_en = []
    # ↓ 建议列表（中文）。
    advice_zh = []
    # ↓ 低等级：监测为主。
    if level == 0:
        # ↓ 追加。
        advice_en = ["Keep balanced nutrition and weekly scouting.",
                     "No chemical treatment is needed for healthy or uncertain tissue."]
        # ↓ 中文。
        advice_zh = ["保持营养平衡并每周巡田。", "健康或不确定的组织不需要化学防治。"]
    # ↓ 观察级。
    elif level == 1:
        # ↓ 英文。
        advice_en = ["Remove leaves with visible lesions and dispose away from the field.",
                     "Improve airflow by pruning or widening spacing.", "Recheck the same plants after 48 hours."]
        # ↓ 中文。
        advice_zh = ["摘除有可见病斑的叶片并带离田块处理。", "通过整枝或放宽行距改善通风。", "48 小时后复查同一批植株。"]
    # ↓ 尽快处理级。
    elif level == 2:
        # ↓ 英文。
        advice_en = ["Remove and compost infected leaves now.",
                     "Apply the recommended biocontrol agent to the affected block.",
                     "Avoid overhead irrigation and working in wet foliage.",
                     "Photograph and record the block for next season."]
        # ↓ 中文。
        advice_zh = ["立即摘除病叶并堆沤处理。", "对发病区块施用推荐的生物防治制剂。", "避免喷灌，也不要在叶面潮湿时下田。",
                     "拍照并记录地块，供下一季参考。"]
    # ↓ 紧急级。
    else:
        # ↓ 英文。
        advice_en = ["Act today: remove and destroy severely infected plants.",
                     "Isolate the block and disinfect tools and boots.",
                     "Apply an approved protectant if the crop value justifies it, following label safety.",
                     "Alert neighbouring plots and review the prevention calendar."]
        # ↓ 中文。
        advice_zh = ["今天就处理：清除并销毁重病株。", "隔离发病区块，消毒农具与雨靴。",
                     "若经济损失风险高，可按标签安全使用允许的保护剂。", "通知周边田块，并核对防治日历。"]
    # ↓ 返回结构化严重度。
    return {
        "level": level,
        "label_en": SEVERITY_LABELS[level]["en"],
        "label_zh": SEVERITY_LABELS[level]["zh"],
        "score": round(min(1.0, 0.25 + level * 0.25), 2),
        "spread_risk": spread,
        "window_en": windows[level]["en"],
        "window_zh": windows[level]["zh"],
        "advice_en": advice_en,
        "advice_zh": advice_zh,
        "severe_terms": severe_hits[:6],
        "urgency_en": DISEASES[top_key].get("urgency_en", ""),
        "urgency_zh": DISEASES[top_key].get("urgency_zh", ""),
    }


def _confidence_label(confidence: float, margin: float) -> dict:
    """把置信度与领先差距转成可读标签，避免用户只看一个百分数。"""
    # ↓ 高：置信度高且差距大。
    if confidence >= 0.75 and margin >= 0.2:
        # ↓ 返回。
        return {"level": "high", "en": "High confidence", "zh": "高置信度"}
    # ↓ 中。
    if confidence >= 0.5:
        # ↓ 返回。
        return {"level": "medium", "en": "Medium confidence", "zh": "中等置信度"}
    # ↓ 低。
    return {"level": "low", "en": "Low confidence - retake the photo", "zh": "低置信度，建议重拍"}


def _evidence(query: str, k: int = 3) -> list[dict]:
    """用离线 TF-IDF + BM25 检索与该病害/症状相关的知识段落。"""
    # ↓ 语料未就绪时返回空，前端会隐藏证据区。
    if not getattr(BRAIN, "ready", False):
        return []
    # ↓ 检索。
    results = BRAIN.retrieve(query, k=k)
    # ↓ 只保留文本与分数，去掉内部下标。
    return [{"text": row["text"], "score": round(float(row["score"]), 4)} for row in results]


def _owned_upload(stored_name: str) -> dict | None:
    """按存储名读取上传记录并校验归属。"""
    # ↓ 参数化查询。
    row = db.query("SELECT * FROM uploads WHERE stored_name = ?", (stored_name,), one=True)
    # ↓ 不存在返回 None。
    if not row:
        return None
    # ↓ 管理员可访问全部上传。
    if g.user["role"] == "admin":
        return row
    # ↓ 普通用户只能访问自己的上传。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回记录。
    return row


def _owned_diagnosis(diagnosis_id: int) -> dict | None:
    """读取诊断历史并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM crop_diagnoses WHERE id = ?", (diagnosis_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表结构：诊断历史按 user_id 隔离。
SCHEMA = """
         -- ↓ 诊断历史表：每次识别写一条，保存关键结果与完整结果快照。
         CREATE TABLE IF NOT EXISTS crop_diagnoses
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             crop
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 作物名称（用户填写或自动）
             field_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 地块/田块名称
             disease_key
             TEXT
             NOT
             NULL,          -- 识别出的病害 key
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 融合置信度
             severity
             TEXT
             NOT
             NULL
             DEFAULT
             'watch',       -- 严重度等级标签
             method
             TEXT
             NOT
             NULL
             DEFAULT
             'cnn',         -- cnn / rules
             stored_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 上传文件的安全存储名
             symptoms
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 用户输入的文字症状
             top_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- top-3 备选（JSON）
             fusion_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 融合权重与命中词（JSON）
             result_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 严重度与建议快照（JSON）
             created_at
             TEXT
             NOT
             NULL           -- 诊断时间（UTC ISO）
         );

-- ↓ 历史按用户与时间查询的索引。
         CREATE INDEX IF NOT EXISTS idx_crop_diagnoses_user ON crop_diagnoses(user_id, created_at DESC);
-- ↓ 按病害统计的索引。
         CREATE INDEX IF NOT EXISTS idx_crop_diagnoses_disease ON crop_diagnoses(disease_key); \
         """


def seed(conn) -> None:
    """创建业务表并写入演示数据；重复启动不会重复插入。"""
    # ↓ 执行建表脚本；IF NOT EXISTS 保证幂等。
    conn.executescript(SCHEMA)
    # ↓ 检查历史表是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM crop_diagnoses").fetchone()[0]
    # ↓ 有数据直接返回。
    if count:
        return
    # ↓ 找到 demo 用户；没有则只建表。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到 demo 直接返回。
    if not demo:
        return
    # ↓ 示例病害必须是知识库中存在的类别。
    key = "rice_blast" if "rice_blast" in DISEASES else next(iter(DISEASES))
    # ↓ 示例 top-3。
    top = [
        {"key": key, "name_en": DISEASES[key]["name_en"], "name_zh": DISEASES[key]["name_zh"],
         "crop_en": DISEASES[key]["crop_en"], "crop_zh": DISEASES[key]["crop_zh"],
         "probability": 0.842, "percent": 84.2, "image_probability": 0.902, "text_probability": 0.688},
        {"key": "healthy", "name_en": "Healthy leaf", "name_zh": "健康叶片",
         "crop_en": "Mixed crops", "crop_zh": "多种作物",
         "probability": 0.101, "percent": 10.1, "image_probability": 0.064, "text_probability": 0.196},
    ]
    # ↓ 示例融合说明。
    fusion = {
        "image_weight": IMAGE_WEIGHT,
        "text_weight": TEXT_WEIGHT,
        "text_used": True,
        "note_en": "Demo record generated at seed time.",
        "note_zh": "示例记录在初始化时写入。",
        "matched_terms": [],
    }
    # ↓ 示例严重度。
    severity = {
        "level": 2,
        "label_en": "Act soon",
        "label_zh": "尽快处理",
        "spread_risk": "high",
        "advice_en": ["Remove infected leaves and improve airflow."],
        "advice_zh": ["摘除病叶并改善通风。"],
    }
    # ↓ 写入历史。
    conn.execute(
        "INSERT INTO crop_diagnoses(user_id, crop, field_name, disease_key, confidence, severity, method, stored_name, symptoms, top_json, fusion_json, result_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (demo[0], DISEASES[key]["crop_en"], "Demo plot A", key, 0.842, "act_soon", "cnn", "",
         "Spindle-shaped gray lesions with brown margins on rice leaves.",
         json.dumps(top, ensure_ascii=False), json.dumps(fusion, ensure_ascii=False),
         json.dumps(severity, ensure_ascii=False), db.now_iso()),
    )


# ------------------------------ 诊断接口 ------------------------------

@bp.post("/diagnose")
@login_required
def diagnose():
    """诊断一张叶片照片，可选结合文字症状，返回完整防治方案并写入历史。"""
    # ↓ 解析 JSON 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 读取安全存储名。
    stored_name = str(data.get("stored_name", "")).strip()
    # ↓ 基本安全校验：禁止路径分隔符与隐藏文件。
    if not stored_name or "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        return jsonify({"ok": False, "error": "bad_file", "message": "A valid stored_name is required."}), 400
    # ↓ 文字症状，限制长度防止超长文本拖慢匹配。
    symptoms = str(data.get("symptoms", "")).strip()[:2000]
    # ↓ 作物与地块为可选项，便于田间历史管理。
    crop = str(data.get("crop", "")).strip()[:80]
    # ↓ 地块名称。
    field_name = str(data.get("field_name", "")).strip()[:80]
    # ↓ 校验上传记录归属。
    upload = _owned_upload(stored_name)
    # ↓ 记录不存在或无权访问。
    if not upload:
        return jsonify({"ok": False, "error": "not_found", "message": "Uploaded file not found for this account."}), 404
    # ↓ 拼接磁盘路径。
    path = os.path.join(config.UPLOAD_DIR, stored_name)
    # ↓ 文件可能已被清理。
    if not os.path.isfile(path):
        return jsonify({"ok": False, "error": "missing", "message": "The uploaded file is no longer on disk."}), 404
    # ↓ 读图与预处理；损坏图片会抛异常。
    try:
        # ↓ 转张量。
        batch = _prepare_image(path)
    except Exception:
        # ↓ 记录日志，便于判断是格式问题还是文件损坏。
        LOGGER.exception("Cannot read uploaded image %s", stored_name)
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_image", "message": "The file is not a readable image."}), 400
    # ↓ 图像推理。
    image_probs, method = _predict(batch)
    # ↓ 空概率说明配置错误。
    if not image_probs:
        return jsonify({"ok": False, "error": "no_model", "message": "No disease classes are configured."}), 500
    # ↓ 文字症状匹配。
    text_prior, matches, matched = _match_symptoms(symptoms)
    # ↓ 融合。
    fused, fusion = _fuse(image_probs, text_prior, matched)
    # ↓ 排序后的类别列表。
    ranked = _ranked_classes(fused, image_probs, text_prior)
    # ↓ top-1 必须存在。
    if not ranked:
        return jsonify({"ok": False, "error": "no_model", "message": "Diagnosis produced no class."}), 500
    # ↓ 最佳结果。
    best = ranked[0]
    # ↓ 病害对象。
    item = DISEASES[best["key"]]
    # ↓ 置信度。
    confidence = float(best["probability"])
    # ↓ 与第二名的差距；只有一个类别时记为 1。
    margin = float(ranked[0]["probability"] - ranked[1]["probability"]) if len(ranked) > 1 else 1.0
    # ↓ 严重度。
    severity = _severity(best["key"], confidence, margin, matches, symptoms)
    # ↓ 知识证据：用病害名与症状一起检索。
    evidence = _evidence(" ".join([item["name_en"], item["name_zh"], symptoms, "organic prevention symptoms"]))
    # ↓ 补充融合说明中的命中词。
    fusion["matched_terms"] = matches
    # ↓ 如果没有指定作物，则用知识库中的作物名填充历史。
    if not crop:
        # ↓ 英文界面用英文作物名，中文界面用中文作物名。
        crop = item["crop_en"]
    # ↓ top-3。
    top3 = ranked[:3]
    # ↓ 组装结果快照（历史详情直接使用，避免重复推理）。
    snapshot = {
        "disease_key": best["key"],
        "confidence": round(confidence, 5),
        "severity": severity,
        "fusion": fusion,
        "top3": top3,
        "evidence": evidence,
        "margin": round(margin, 5),
        "confidence_label": _confidence_label(confidence, margin),
        "crop": crop,
        "field_name": field_name,
        "method": method,
    }
    # ↓ 写历史。
    diagnosis_id = db.execute(
        "INSERT INTO crop_diagnoses(user_id, crop, field_name, disease_key, confidence, severity, method, stored_name, symptoms, top_json, fusion_json, result_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], crop, field_name, best["key"], confidence,
         "level_" + str(severity["level"]), method, stored_name, symptoms,
         json.dumps(top3, ensure_ascii=False), json.dumps(fusion, ensure_ascii=False),
         json.dumps(snapshot, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 审计：只记录关键信息，不记录图片内容。
    db.write_audit("crop.diagnose", f"id={diagnosis_id} disease={best['key']} conf={confidence:.3f} method={method}")
    # ↓ 返回完整结果。
    return jsonify({
        "ok": True,
        "diagnosis_id": diagnosis_id,
        "method": method,
        "model": {
            "name": _MODEL_META.get("name", "Crop leaf SmallCNN"),
            "accuracy": _MODEL_META.get("accuracy", 0.0),
            "ready": MODEL is not None,
        },
        "disease": _detail(item),
        "confidence": round(confidence, 4),
        "confidence_label": snapshot["confidence_label"],
        "margin": round(margin, 4),
        "top3": top3,
        "fusion": fusion,
        "severity": severity,
        "evidence": evidence,
        "crop": crop,
        "field_name": field_name,
        "symptoms": symptoms,
        "created_at": db.now_iso(),
        "notice": "" if MODEL is not None else "Model file missing; diagnosis used the colour rule fallback.",
    })


# ------------------------------ 知识库接口 ------------------------------

@bp.get("/diseases")
@login_required
def list_diseases():
    """返回病害知识库列表；支持 q 关键词搜索与 crop 作物筛选。"""
    # ↓ 搜索关键词。
    query = str(request.args.get("q", "")).strip().lower()
    # ↓ 作物筛选。
    crop = str(request.args.get("crop", "")).strip().lower()
    # ↓ 结果。
    items = []
    # ↓ 按知识库顺序遍历。
    for item in DISEASES.values():
        # ↓ 作物筛选：中英文都匹配。
        if crop and crop not in item["crop_en"].lower() and crop not in item["crop_zh"]:
            continue
        # ↓ 搜索命中判断：名称、病原、类型、描述、标签、症状都参与。
        if query:
            # ↓ 拼接可搜索文本。
            haystack = " ".join([
                item["name_en"], item["name_zh"], item["crop_en"], item["crop_zh"],
                item["pathogen_en"], item["pathogen_zh"], item["type_en"], item["type_zh"],
                item["description_en"], item["description_zh"],
                " ".join(item.get("tags_en", [])), " ".join(item.get("tags_zh", [])),
                " ".join(item.get("symptoms_en", [])), " ".join(item.get("symptoms_zh", [])),
            ]).lower()
            # ↓ 不包含关键词则跳过。
            if query not in haystack:
                continue
        # ↓ 追加摘要。
        items.append(_summary(item))
    # ↓ 返回列表与分组，前端用分组做筛选。
    return jsonify({
        "ok": True,
        "items": items,
        "total": len(items),
        "groups": [{"index": group["index"], "label_en": group["label_en"], "label_zh": group["label_zh"],
                    "members": group["members"]} for group in SYMPTOM_GROUPS],
    })


@bp.get("/diseases/<key>")
@login_required
def disease_detail(key: str):
    """返回单个病害的完整双语资料、知识证据与同组病害。"""
    # ↓ 查找病害。
    item = DISEASES.get(key)
    # ↓ 不存在返回 404。
    if not item:
        return jsonify({"ok": False, "error": "not_found", "message": "Disease not found."}), 404
    # ↓ 同组病害：用于“容易混淆”的对照。
    related = []
    # ↓ 当前组号。
    group_index = SYMPTOM_GROUP_OF.get(key)
    # ↓ 遍历知识库。
    for other_key, other in DISEASES.items():
        # ↓ 跳过自己。
        if other_key == key:
            continue
        # ↓ 同组才加入。
        if SYMPTOM_GROUP_OF.get(other_key) == group_index:
            # ↓ 摘要。
            related.append(_summary(other))
    # ↓ 知识证据。
    evidence = _evidence(" ".join([item["name_en"], item["name_zh"], "organic treatment prevention symptoms"]), k=4)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "disease": _detail(item),
        "related": related,
        "evidence": evidence,
    })


# ------------------------------ 示例图接口 ------------------------------

@bp.get("/samples")
@login_required
def list_samples():
    """列出内置示例叶片图，供前端“一键体验”。"""
    # ↓ 直接返回清单。
    return jsonify({"ok": True, "items": SAMPLES, "total": len(SAMPLES)})


@bp.get("/samples/<key>")
@login_required
def sample_image(key: str):
    """返回训练时保存的示例图；只允许预定义的 key。"""
    # ↓ 只允许清单中的 key，杜绝路径穿越。
    if key not in {row["key"] for row in SAMPLES}:
        return jsonify({"ok": False, "error": "not_found", "message": "Sample not found."}), 404
    # ↓ send_from_directory 会再次校验路径并设置正确的 Content-Type。
    return send_from_directory(os.path.join(config.MODEL_DIR, "samples"), key + ".png")


# ------------------------------ 历史接口 ------------------------------

@bp.get("/history")
@login_required
def list_history():
    """列出当前用户的诊断历史（管理员加 all=1 可查看全部）。"""
    # ↓ 管理员全量开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query("SELECT * FROM crop_diagnoses ORDER BY id DESC LIMIT 200")
    else:
        rows = db.query("SELECT * FROM crop_diagnoses WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 组装。
    items = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 病害对象。
        item = DISEASES.get(row["disease_key"])
        # ↓ 跳过知识库中已删除的类别。
        if not item:
            continue
        # ↓ 解析严重度快照。
        try:
            snapshot = json.loads(row["result_json"] or "{}")
        except Exception:
            snapshot = {}
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "disease_key": row["disease_key"],
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "crop": row["crop"],
            "field_name": row["field_name"],
            "confidence": row["confidence"],
            "severity": snapshot.get("severity", {}),
            "method": row["method"],
            "stored_name": row["stored_name"],
            "symptoms": row["symptoms"],
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/history/<int:diagnosis_id>")
@login_required
def history_detail(diagnosis_id: int):
    """返回一条诊断历史的完整内容，并补充当前知识库中的防治方案。"""
    # ↓ 校验归属。
    row = _owned_diagnosis(diagnosis_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Diagnosis record not found."}), 404
    # ↓ 病害对象。
    item = DISEASES.get(row["disease_key"])
    # ↓ 解析快照。
    try:
        snapshot = json.loads(row["result_json"] or "{}")
    except Exception:
        snapshot = {}
    # ↓ 解析 top-3。
    try:
        top3 = json.loads(row["top_json"] or "[]")
    except Exception:
        top3 = []
    # ↓ 解析融合信息。
    try:
        fusion = json.loads(row["fusion_json"] or "{}")
    except Exception:
        fusion = {}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "record": {
            "id": row["id"],
            "disease_key": row["disease_key"],
            "crop": row["crop"],
            "field_name": row["field_name"],
            "confidence": row["confidence"],
            "method": row["method"],
            "stored_name": row["stored_name"],
            "symptoms": row["symptoms"],
            "created_at": row["created_at"],
            "top3": top3,
            "fusion": fusion,
            "severity": snapshot.get("severity", {}),
            "evidence": snapshot.get("evidence", []),
            "confidence_label": snapshot.get("confidence_label", {}),
        },
        "disease": _detail(item) if item else None,
    })


@bp.delete("/history/<int:diagnosis_id>")
@login_required
def delete_history(diagnosis_id: int):
    """删除一条诊断历史；普通用户只能删除自己的记录。"""
    # ↓ 校验归属。
    row = _owned_diagnosis(diagnosis_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Diagnosis record not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM crop_diagnoses WHERE id = ?", (diagnosis_id,))
    # ↓ 审计。
    db.write_audit("crop.history_delete", f"id={diagnosis_id} disease={row['disease_key']}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 统计与模型 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的诊断统计，供历史页顶部的数据卡使用。"""
    # ↓ 总诊断次数。
    total = db.query("SELECT COUNT(*) AS c FROM crop_diagnoses WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 去重病害数。
    unique = db.query("SELECT COUNT(DISTINCT disease_key) AS c FROM crop_diagnoses WHERE user_id = ?", (g.user["id"],),
                      one=True)["c"]
    # ↓ 平均置信度。
    avg_row = db.query("SELECT AVG(confidence) AS a FROM crop_diagnoses WHERE user_id = ?", (g.user["id"],), one=True)
    # ↓ 平均置信度数值。
    avg_confidence = round(float(avg_row["a"] or 0), 3)
    # ↓ 按病害统计。
    rows = db.query(
        "SELECT disease_key, COUNT(*) AS c, AVG(confidence) AS conf FROM crop_diagnoses WHERE user_id = ? GROUP BY disease_key ORDER BY c DESC",
        (g.user["id"],),
    )
    # ↓ 补充名称。
    by_disease = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 病害对象。
        item = DISEASES.get(row["disease_key"])
        # ↓ 追加。
        by_disease.append({
            "key": row["disease_key"],
            "name_en": item["name_en"] if item else row["disease_key"],
            "name_zh": item["name_zh"] if item else row["disease_key"],
            "count": row["c"],
            "avg_confidence": round(float(row["conf"] or 0), 3),
        })
    # ↓ 最近一次诊断。
    last_row = db.query("SELECT * FROM crop_diagnoses WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],),
                        one=True)
    # ↓ 组装最近诊断。
    last_item = None
    # ↓ 存在则补充名称。
    if last_row and last_row["disease_key"] in DISEASES:
        # ↓ 病害对象。
        item = DISEASES[last_row["disease_key"]]
        # ↓ 结构。
        last_item = {
            "id": last_row["id"],
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "confidence": last_row["confidence"],
            "created_at": last_row["created_at"],
        }
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "unique_diseases": unique,
        "avg_confidence": avg_confidence,
        "by_disease": by_disease,
        "last": last_item,
        "available_diseases": len(DISEASES),
        "model": {
            "ready": MODEL is not None,
            "accuracy": _MODEL_META.get("accuracy", 0.0),
            "name": _MODEL_META.get("name", "Crop leaf SmallCNN"),
        },
        "fusion": {"image_weight": IMAGE_WEIGHT, "text_weight": TEXT_WEIGHT},
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型结构、训练指标、混淆矩阵、融合权重与可解释说明。"""
    # ↓ 直接返回训练元数据；前端 Method 页据此绘制图表。
    return jsonify({
        "ok": True,
        "ready": MODEL is not None,
        "meta": _MODEL_META,
        "labels": LABELS,
        "samples": SAMPLES,
        "fusion": {
            "image_weight": IMAGE_WEIGHT,
            "text_weight": TEXT_WEIGHT,
            "formula_en": "p_final = 0.72 x p_cnn + 0.28 x p_keywords",
            "formula_zh": "p_final = 0.72 × p_cnn + 0.28 × p_keywords",
        },
        "symptom_groups": SYMPTOM_GROUPS,
        "limitations_en": [
            "The model is trained on procedurally drawn leaves, not a large field dataset.",
            "Blurred photos, mixed infections and very early symptoms can reduce accuracy.",
            "Chemical suggestions are safety references only; follow local regulations and labels.",
        ],
        "limitations_zh": [
            "模型使用程序化生成的叶片图像训练，而非大规模田间数据集。",
            "模糊照片、混合感染与极早期症状可能降低准确率。",
            "化学防治内容仅为安全参考，请遵守当地法规与产品标签。",
        ],
    })


# ------------------------------ 管理端总览 ------------------------------

@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理端总览：全体用户的诊断量、病害分布与最近记录。"""
    # ↓ 总诊断次数。
    total = db.query("SELECT COUNT(*) AS c FROM crop_diagnoses", one=True)["c"]
    # ↓ 有诊断行为的用户数。
    active_users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM crop_diagnoses", one=True)["c"]
    # ↓ 平均置信度。
    avg_row = db.query("SELECT AVG(confidence) AS a FROM crop_diagnoses", one=True)
    # ↓ 按病害统计。
    rows = db.query(
        "SELECT disease_key, COUNT(*) AS c, AVG(confidence) AS conf FROM crop_diagnoses GROUP BY disease_key ORDER BY c DESC")
    # ↓ 组装。
    by_disease = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 病害对象。
        item = DISEASES.get(row["disease_key"])
        # ↓ 追加。
        by_disease.append({
            "key": row["disease_key"],
            "name_en": item["name_en"] if item else row["disease_key"],
            "name_zh": item["name_zh"] if item else row["disease_key"],
            "count": row["c"],
            "avg_confidence": round(float(row["conf"] or 0), 3),
        })
    # ↓ 最近 20 条记录，联表带用户名。
    recent = db.query(
        "SELECT d.id, d.disease_key, d.crop, d.confidence, d.method, d.created_at, u.username "
        "FROM crop_diagnoses d JOIN users u ON u.id = d.user_id ORDER BY d.id DESC LIMIT 20"
    )
    # ↓ 给最近记录补充病害名。
    for row in recent:
        # ↓ 病害对象。
        item = DISEASES.get(row["disease_key"])
        # ↓ 英文名。
        row["name_en"] = item["name_en"] if item else row["disease_key"]
        # ↓ 中文名。
        row["name_zh"] = item["name_zh"] if item else row["disease_key"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": active_users,
        "avg_confidence": round(float(avg_row["a"] or 0), 3),
        "by_disease": by_disease,
        "recent": recent,
        "model": {
            "ready": MODEL is not None,
            "accuracy": _MODEL_META.get("accuracy", 0.0),
            "classes": len(LABELS),
        },
    })


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载蓝图；server.py 会调用该函数。
    app.register_blueprint(bp)
