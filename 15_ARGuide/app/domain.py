# -*- coding: utf-8 -*-
# ↑ 编码声明：本模块包含中文字段与中文审计详情，必须使用 UTF-8。
"""
domain.py —— 历史景点 AR 讲解员的业务后端。

核心流程：
1. 前端上传一张景点照片，平台把文件保存到 data/uploads 并返回 stored_name；
2. 本模块读取该文件，缩放为 32×32 RGB，输入预训练的 SmallResNet（残差卷积网络）；
3. 网络输出 8 个景点的概率分布，取 top-1 作为识别结果、top-3 作为备选；
4. 从 data_seed/landmarks.json 读取该景点的历史、诗词、建筑要点、游览建议与坐标；
5. 用球面距离计算附近景点，用离线语料库检索知识证据；
6. 记录一次游览历史，返回前端可直接渲染的“AR 讲解卡”；
7. 另外提供景点列表/详情、收藏增删、历史删除、个人统计、模型指标与管理端总览。

所有接口位于 /api/domain 下，除特别说明外都需要登录；
普通用户只能访问自己的上传、收藏与历史，管理员可以查看管理端总览。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 解析景点库、模型元数据与 top-3 JSON。
import logging  # ↑ 模型缺失或图片损坏时写警告，便于排查。
import math  # ↑ 指数函数与球面距离计算。
import os  # ↑ 拼接模型、上传文件与示例图路径。

import numpy as np  # ↑ 图像数组与概率排序。

from flask import Blueprint, g, jsonify, request, send_from_directory  # ↑ Flask 路由、请求与文件响应。
from PIL import Image  # ↑ 读取上传图片并缩放到网络输入尺寸。

from . import config, db, llm  # ↑ 路径、数据层与离线检索模型。
from .auth import admin_required, login_required  # ↑ 登录与管理员校验装饰器。
from .core.cnn import SmallResNet  # ↑ 平台提供的纯 NumPy 残差网络。

# ↓ 业务蓝图：所有接口统一以 /api/domain 开头，避免与平台 /api/auth、/api/admin 冲突。
bp = Blueprint("ar_guide", __name__, url_prefix="/api/domain")

# ↓ 模块日志器：模型加载失败时记录原因，而不是让整个应用启动失败。
LOGGER = logging.getLogger("domain.ar_guide")

# ↓ 网络输入尺寸：必须与 ml/train_ar.py 中的 INPUT_SIZE 完全一致。
INPUT_SIZE = 32


# ↑ 如果训练与推理尺寸不同，卷积特征会错位，准确率会断崖式下降。


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取，保证中文景点名正确。
        with open(path, "r", encoding="utf-8") as handle:
            # ↓ 解析并返回。
            return json.load(handle)
    except Exception:
        # ↓ 任何失败都返回默认值，由调用方决定降级行为。
        return default


# ------------------------------ 景点知识库 ------------------------------

# ↓ 读取 8 个景点的双语知识库。
_SEED = _load_json(os.path.join(config.SEED_DIR, "landmarks.json"), {"landmarks": []})
# ↓ 以 key 为索引，便于 O(1) 查找。
LANDMARKS = {item["key"]: item for item in _SEED.get("landmarks", [])}
# ↑ 字典保持插入顺序，因此 LANDMARKS.keys() 的顺序与 JSON 中一致。
# ↓ 类别顺序：优先使用模型元数据中的 labels，保证输出下标能对应到类别。
_MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "ar_meta.json"), {})
# ↓ 标签列表。
LABELS = list(_MODEL_META.get("labels") or list(LANDMARKS.keys()))
# ↑ 模型文件存在时以训练时的标签顺序为准；模型缺失时退回景点库顺序。
# ↓ 只保留在景点库中真实存在的标签，防止模型元数据与知识库不同步。
LABELS = [key for key in LABELS if key in LANDMARKS]

# ↓ 离线检索模型：加载 corpus.json 中的景点段落，用于返回“知识证据”。
BRAIN = llm.get_engine("ar_guide", ["corpus.json"])


# ------------------------------ 模型加载 ------------------------------

def _load_model():
    """加载残差网络权重；失败时返回 None，让业务降级到颜色规则。"""
    # ↓ 权重文件路径。
    npz_path = os.path.join(config.MODEL_DIR, "ar_resnet.npz")
    # ↓ 文件不存在则不加载。
    if not os.path.isfile(npz_path) or not LABELS:
        # ↓ 记录一条警告，说明会使用规则降级。
        LOGGER.warning("AR model weights missing at %s; using colour heuristic.", npz_path)
        # ↓ 返回空模型。
        return None
    # ↓ try 包裹加载过程：损坏的 npz、版本不匹配都不应阻止应用启动。
    try:
        # ↓ 通道数与残差块数量来自训练元数据，必须与权重完全一致。
        channels = int(_MODEL_META.get("channels", 12))
        # ↓ 残差块数量。
        blocks = int(_MODEL_META.get("blocks", 2))
        # ↓ 实例化同结构网络。
        model = SmallResNet(in_shape=(3, INPUT_SIZE, INPUT_SIZE), n_classes=len(LABELS),
                            channels=channels, blocks=blocks, seed=42)
        # ↓ 加载权重。
        model.load(npz_path)
        # ↓ 记录成功日志。
        LOGGER.info("AR SmallResNet loaded: classes=%s channels=%s blocks=%s", len(LABELS), channels, blocks)
        # ↓ 返回模型。
        return model
    except Exception:
        # ↓ 记录完整异常，便于判断是文件损坏还是结构不匹配。
        LOGGER.exception("Failed to load AR model; falling back to colour heuristic.")
        # ↓ 返回空模型。
        return None


# ↓ 模块级模型实例；None 表示使用规则降级。
MODEL = _load_model()
# ↑ 在模块导入时加载一次，后续请求复用，避免每次识别都读磁盘。

# ↓ 可用示例图：只有磁盘上真实存在的文件才出现在前端列表中。
SAMPLE_KEYS = [key for key in LABELS if os.path.isfile(os.path.join(config.MODEL_DIR, "samples", key + ".png"))]


# ------------------------------ 通用工具 ------------------------------

def _clamp(value: float, low: float, high: float) -> float:
    """把数值夹在 [low, high] 区间内，防止异常输入导致越界。"""
    # ↓ 先取较大值再取较小值。
    return max(low, min(high, value))


def _hex_rgb(value: str) -> tuple[int, int, int]:
    """把 #RRGGBB 转为 (R,G,B)，用于规则降级时的颜色距离。"""
    # ↓ 去掉井号后按两位解析。
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def _summary(item: dict, collected: bool = False) -> dict:
    """把景点数据裁剪为列表卡片需要的轻量字段。"""
    # ↓ 显式列字段，避免把整段历史文本塞进列表响应。
    return {
        "key": item["key"],
        "name_en": item["name_en"],
        "name_zh": item["name_zh"],
        "subtitle_en": item["subtitle_en"],
        "subtitle_zh": item["subtitle_zh"],
        "era_en": item["era_en"],
        "era_zh": item["era_zh"],
        "category": item["category"],
        "category_en": item["category_en"],
        "category_zh": item["category_zh"],
        "coordinates": item["coordinates"],
        "palette": item["palette"],
        "tags_en": item.get("tags_en", []),
        "tags_zh": item.get("tags_zh", []),
        "collected": bool(collected),
    }


def _detail(item: dict, collected: bool = False) -> dict:
    """返回详情页/AR 卡片需要的完整双语内容。"""
    # ↓ 在摘要字段基础上追加故事内容。
    payload = _summary(item, collected)
    # ↓ 历史段落（双语数组）。
    payload["history_en"] = item.get("history_en", [])
    # ↓ 中文历史。
    payload["history_zh"] = item.get("history_zh", [])
    # ↓ 建筑要点。
    payload["architecture_en"] = item.get("architecture_en", [])
    # ↓ 中文建筑要点。
    payload["architecture_zh"] = item.get("architecture_zh", [])
    # ↓ 诗词对象（含标题、作者、朝代、原文与译文）。
    payload["poem"] = item.get("poem", {})
    # ↓ 游览建议。
    payload["tips_en"] = item.get("tips_en", [])
    # ↓ 中文建议。
    payload["tips_zh"] = item.get("tips_zh", [])
    # ↓ 返回完整对象。
    return payload


def _distance_km(a: dict, b: dict) -> float:
    """用 Haversine 公式计算两个经纬度点之间的球面距离（公里）。

    知识点：地球近似球体，Haversine 公式通过经度差、纬度差计算大圆距离，
    在几十公里范围内误差小于 0.5%，足够用于“附近景点”排序。
    """
    # ↓ 地球平均半径（公里）。
    radius = 6371.0088
    # ↓ 纬度转弧度。
    lat1 = math.radians(float(a["lat"]))
    # ↓ 第二点纬度。
    lat2 = math.radians(float(b["lat"]))
    # ↓ 纬度差。
    dlat = lat2 - lat1
    # ↓ 经度差。
    dlng = math.radians(float(b["lng"]) - float(a["lng"]))
    # ↓ Haversine 核心公式。
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    # ↓ 反三角函数得到圆心角，再乘半径。
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def _nearby_for(key: str, limit: int = 3) -> list[dict]:
    """返回距离指定景点最近的若干景点，并附带步行/驾车时间估算。"""
    # ↓ 起点必须存在。
    base = LANDMARKS.get(key)
    # ↓ 不存在返回空列表。
    if not base:
        return []
    # ↓ 临时列表。
    rows = []
    # ↓ 遍历其它景点。
    for other_key, other in LANDMARKS.items():
        # ↓ 跳过自己。
        if other_key == key:
            continue
        # ↓ 计算球面距离。
        distance = _distance_km(base["coordinates"], other["coordinates"])
        # ↓ 步行时间：按 4.5 km/h 估算，至少 1 分钟。
        walk_minutes = max(1, int(round(distance / 4.5 * 60)))
        # ↓ 驾车时间：按 25 km/h 估算（市区拥堵折减），至少 4 分钟。
        drive_minutes = max(4, int(round(distance / 25.0 * 60)))
        # ↓ 组装卡片。
        card = _summary(other, False)
        # ↓ 距离保留一位小数。
        card["distance_km"] = round(distance, 1)
        # ↓ 步行分钟。
        card["walk_minutes"] = walk_minutes
        # ↓ 驾车分钟。
        card["drive_minutes"] = drive_minutes
        # ↓ 是否在编辑推荐列表中（用于前端显示“编辑推荐”徽标）。
        card["curated"] = other_key in base.get("nearby", [])
        # ↓ 追加。
        rows.append(card)
    # ↓ 按距离升序。
    rows.sort(key=lambda item: item["distance_km"])
    # ↓ 取前 limit 个。
    return rows[:limit]


def _evidence(item: dict, k: int = 2) -> list[dict]:
    """用离线 TF-IDF + BM25 检索与该景点相关的知识段落。"""
    # ↓ 语料尚未就绪时返回空，前端会隐藏证据区。
    if not getattr(BRAIN, "ready", False):
        return []
    # ↓ 查询词同时包含中英文名称与主题词，兼顾两种语言的语料。
    query = " ".join([
        item.get("name_en", ""),
        item.get("name_zh", ""),
        "history architecture poem 历史 建筑 诗词",
    ])
    # ↓ 检索。
    results = BRAIN.retrieve(query, k=k)
    # ↓ 只保留文本与分数，去掉内部下标。
    return [{"text": row["text"], "score": row["score"]} for row in results]


# ------------------------------ 图像预处理与推理 ------------------------------

def _prepare_image(path: str) -> np.ndarray:
    """读取图片、居中裁成正方形、缩放到 32×32，并转成 (1,3,32,32) 数组。"""
    # ↓ with 保证文件句柄及时关闭。
    with Image.open(path) as image:
        # ↓ 统一转 RGB：上传的 PNG 可能带透明通道，灰度图也要补成三通道。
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
        # ↓ 缩放到网络输入尺寸；BILINEAR 与训练时的缩放方式一致。
        resized = square.resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
        # ↓ 转 float64 数组，保持 0~255 量纲；网络内部会自动除以 255。
        array = np.asarray(resized, dtype=np.float64)
    # ↓ PIL 输出 (H,W,C)，转置为 (C,H,W) 并补 batch 维。
    return array.transpose(2, 0, 1)[None, :, :, :]


def _heuristic_proba(batch: np.ndarray) -> dict:
    """模型缺失时的颜色规则降级：按平均颜色与景点主色的距离给出概率。"""
    # ↓ 取图像所有像素的平均 RGB。
    mean_rgb = batch[0].transpose(1, 2, 0).reshape(-1, 3).mean(axis=0)
    # ↓ 临时分数。
    scores = {}
    # ↓ 遍历每个景点。
    for key, item in LANDMARKS.items():
        # ↓ 把调色板中的颜色转成数组并求平均，作为该景点的“代表色”。
        palette = np.asarray([_hex_rgb(color) for color in item.get("palette", ["#888888"])], dtype=np.float64)
        # ↓ 代表色。
        center = palette.mean(axis=0)
        # ↓ 欧氏颜色距离。
        distance = float(np.linalg.norm(mean_rgb - center))
        # ↓ 指数核把距离转成 0~1 的亲和度；65 是经验尺度。
        scores[key] = math.exp(-distance / 65.0)
    # ↓ 归一化，使概率和为 1。
    total = sum(scores.values()) or 1.0
    # ↓ 返回概率字典。
    return {key: value / total for key, value in scores.items()}


def _predict(batch: np.ndarray) -> tuple[dict, str]:
    """执行推理，返回 {景点key: 概率} 与使用的算法标识。"""
    # ↓ 模型可用时走残差网络。
    if MODEL is not None:
        # ↓ predict_proba 返回 (1, n_classes)。
        probabilities = MODEL.predict_proba(batch)[0]
        # ↓ 组装成 key -> 概率。
        result = {LABELS[index]: float(probabilities[index]) for index in range(min(len(LABELS), len(probabilities)))}
        # ↓ 返回结果与算法名。
        return result, "resnet"
    # ↓ 模型缺失时走颜色规则。
    return _heuristic_proba(batch), "rules"


def _top_k(probabilities: dict, k: int = 3) -> list[dict]:
    """把概率字典排序并组装 top-k 卡片。"""
    # ↓ 按概率降序。
    ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
    # ↓ 结果列表。
    items = []
    # ↓ 取前 k 个。
    for key, probability in ordered[:k]:
        # ↓ 景点必须存在。
        item = LANDMARKS.get(key)
        # ↓ 不存在则跳过。
        if not item:
            continue
        # ↓ 组装。
        items.append({
            "key": key,
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "probability": round(float(probability), 4),
            "percent": round(float(probability) * 100, 1),
            "palette": item["palette"],
        })
    # ↓ 返回。
    return items


def _collected_keys() -> set:
    """返回当前用户已收藏的景点 key 集合，用于列表/详情显示收藏状态。"""
    # ↓ 查询当前用户收藏。
    rows = db.query("SELECT landmark_key FROM ar_collections WHERE user_id = ?", (g.user["id"],))
    # ↓ 转集合，便于 O(1) 判断。
    return {row["landmark_key"] for row in rows}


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


def _owned_visit(visit_id: int) -> dict | None:
    """读取游览历史并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM ar_visits WHERE id = ?", (visit_id,), one=True)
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


def _owned_collection(item_id: int) -> dict | None:
    """读取收藏记录并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM ar_collections WHERE id = ?", (item_id,), one=True)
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

# ↓ 业务表结构：历史与收藏都按 user_id 隔离。
SCHEMA = """
         -- ↓ 游览历史表：每次识别成功写一条，保存识别结果与上传文件名。
         CREATE TABLE IF NOT EXISTS ar_visits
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
             landmark_key
             TEXT
             NOT
             NULL,          -- 识别出的景点 key
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- top-1 置信度
             method
             TEXT
             NOT
             NULL
             DEFAULT
             'resnet',      -- resnet / rules
             stored_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 上传文件的安全存储名
             top_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- top-3 备选（JSON）
             created_at
             TEXT
             NOT
             NULL           -- 识别时间（UTC ISO）
         );

-- ↓ 收藏表：同一用户对同一景点只能收藏一次。
         CREATE TABLE IF NOT EXISTS ar_collections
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
             landmark_key
             TEXT
             NOT
             NULL,          -- 景点 key
             note
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 可选备注
             created_at
             TEXT
             NOT
             NULL,          -- 收藏时间
             UNIQUE
         (
             user_id,
             landmark_key
         ) -- 联合唯一约束，防止重复收藏
             );

-- ↓ 历史按用户与时间查询的索引。
         CREATE INDEX IF NOT EXISTS idx_ar_visits_user ON ar_visits(user_id, created_at DESC);
-- ↓ 收藏按用户查询的索引。
         CREATE INDEX IF NOT EXISTS idx_ar_collections_user ON ar_collections(user_id, created_at DESC); \
         """


def seed(conn) -> None:
    """创建业务表并写入演示数据；重复启动不会重复插入。"""
    # ↓ 执行建表脚本；IF NOT EXISTS 保证幂等。
    conn.executescript(SCHEMA)
    # ↓ 检查历史表是否已有数据。
    visit_count = conn.execute("SELECT COUNT(*) FROM ar_visits").fetchone()[0]
    # ↓ 检查收藏表是否已有数据。
    collection_count = conn.execute("SELECT COUNT(*) FROM ar_collections").fetchone()[0]
    # ↓ 找到 demo 用户；没有则只建表，不插入演示数据。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到 demo 直接返回。
    if not demo:
        return
    # ↓ 历史为空时插入一条雷峰塔示例。
    if visit_count == 0:
        # ↓ 示例 top-3。
        top = [
            {"key": "leifengta", "name_en": "Leifeng Pagoda", "name_zh": "雷峰塔", "probability": 0.962,
             "percent": 96.2},
            {"key": "liuheta", "name_en": "Six Harmonies Pagoda", "name_zh": "六和塔", "probability": 0.021,
             "percent": 2.1},
            {"key": "yuewangmiao", "name_en": "Yue Fei Temple", "name_zh": "岳王庙", "probability": 0.009,
             "percent": 0.9},
        ]
        # ↓ 插入历史；stored_name 留空，表示演示数据没有真实图片。
        conn.execute(
            "INSERT INTO ar_visits(user_id, landmark_key, confidence, method, stored_name, top_json, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (demo[0], "leifengta", 0.962, "resnet", "", json.dumps(top, ensure_ascii=False), db.now_iso()),
        )
    # ↓ 收藏为空时插入两条示例。
    if collection_count == 0:
        # ↓ 逐条插入。
        for key in ("lingyinsi", "duanqiao"):
            # ↓ 景点必须存在，避免知识库删改后外键悬空。
            if key in LANDMARKS:
                conn.execute(
                    "INSERT OR IGNORE INTO ar_collections(user_id, landmark_key, note, created_at) VALUES(?,?,?,?)",
                    (demo[0], key, "", db.now_iso()),
                )


# ------------------------------ 景点接口 ------------------------------

@bp.get("/landmarks")
@login_required
def landmarks():
    """返回全部景点摘要；附带当前用户的收藏状态。"""
    # ↓ 当前用户收藏集合。
    collected = _collected_keys()
    # ↓ 按知识库顺序组装。
    items = [_summary(item, item["key"] in collected) for item in LANDMARKS.values()]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/landmarks/<key>")
@login_required
def landmark_detail(key: str):
    """返回单个景点的完整故事卡、附近推荐与知识证据。"""
    # ↓ 查找景点。
    item = LANDMARKS.get(key)
    # ↓ 不存在返回 404。
    if not item:
        return jsonify({"ok": False, "error": "not_found", "message": "Landmark not found."}), 404
    # ↓ 当前用户是否收藏。
    collected = db.query(
        "SELECT id FROM ar_collections WHERE user_id = ? AND landmark_key = ?",
        (g.user["id"], key), one=True,
    ) is not None
    # ↓ 返回详情。
    return jsonify({
        "ok": True,
        "landmark": _detail(item, collected),
        "nearby": _nearby_for(key),
        "evidence": _evidence(item),
        "collected": collected,
    })


@bp.get("/nearby")
@login_required
def nearby():
    """按 key 查询附近景点；用于卡片下方的“顺路一游”区域。"""
    # ↓ 读取查询参数。
    key = str(request.args.get("key", "")).strip()
    # ↓ 校验。
    if key not in LANDMARKS:
        return jsonify({"ok": False, "error": "not_found", "message": "Unknown landmark key."}), 404
    # ↓ 返回列表。
    return jsonify({"ok": True, "items": _nearby_for(key)})


# ------------------------------ 识别接口 ------------------------------

@bp.post("/recognize")
@login_required
def recognize():
    """识别上传图片中的景点，返回 AR 讲解卡并写入游览历史。"""
    # ↓ 解析 JSON 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 读取安全存储名。
    stored_name = str(data.get("stored_name", "")).strip()
    # ↓ 基本安全校验：禁止路径分隔符与隐藏文件。
    if not stored_name or "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        return jsonify({"ok": False, "error": "bad_file", "message": "A valid stored_name is required."}), 400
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
        batch = _prepare_image(path)
    except Exception:
        # ↓ 记录日志，便于判断是格式问题还是文件损坏。
        LOGGER.exception("Cannot read uploaded image %s", stored_name)
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_image", "message": "The file is not a readable image."}), 400
    # ↓ 推理。
    probabilities, method = _predict(batch)
    # ↓ 空概率说明景点库为空，属于配置错误。
    if not probabilities:
        return jsonify({"ok": False, "error": "no_model", "message": "No landmark classes are configured."}), 500
    # ↓ top-3。
    top3 = _top_k(probabilities, 3)
    # ↓ top-1 必须存在。
    if not top3:
        return jsonify({"ok": False, "error": "no_model", "message": "Recognition produced no class."}), 500
    # ↓ 识别结果。
    best = top3[0]
    # ↓ 景点对象。
    item = LANDMARKS[best["key"]]
    # ↓ 置信度。
    confidence = float(best["probability"])
    # ↓ 附近推荐。
    nearby_items = _nearby_for(best["key"])
    # ↓ 知识证据。
    evidence = _evidence(item)
    # ↓ 是否已收藏。
    collected = db.query(
        "SELECT id FROM ar_collections WHERE user_id = ? AND landmark_key = ?",
        (g.user["id"], best["key"]), one=True,
    ) is not None
    # ↓ 写历史；保存 top-3 便于以后在历史页回看备选。
    visit_id = db.execute(
        "INSERT INTO ar_visits(user_id, landmark_key, confidence, method, stored_name, top_json, created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (g.user["id"], best["key"], confidence, method, stored_name,
         json.dumps(top3, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 审计：只记录关键信息，不记录图片内容。
    db.write_audit("ar.recognize", f"visit={visit_id} landmark={best['key']} conf={confidence:.3f} method={method}")
    # ↓ 返回完整 AR 卡片。
    return jsonify({
        "ok": True,
        "visit_id": visit_id,
        "method": method,
        "model": {
            "name": _MODEL_META.get("name", "AR landmark SmallResNet"),
            "accuracy": _MODEL_META.get("accuracy", 0.0),
            "ready": MODEL is not None,
        },
        "landmark": _detail(item, collected),
        "confidence": round(confidence, 4),
        "top3": top3,
        "nearby": nearby_items,
        "evidence": evidence,
        "collected": collected,
        "created_at": db.now_iso(),
        "notice": "" if MODEL is not None else "Model file missing; recognition used the colour rule fallback.",
    })


# ------------------------------ 收藏接口 ------------------------------

@bp.get("/collection")
@login_required
def list_collection():
    """列出当前用户的收藏，并附带景点摘要。"""
    # ↓ 查询收藏，最新在前。
    rows = db.query(
        "SELECT * FROM ar_collections WHERE user_id = ? ORDER BY id DESC",
        (g.user["id"],),
    )
    # ↓ 结果。
    items = []
    # ↓ 逐条补充景点信息。
    for row in rows:
        # ↓ 景点可能已被知识库删除。
        item = LANDMARKS.get(row["landmark_key"])
        # ↓ 跳过失效记录。
        if not item:
            continue
        # ↓ 组装。
        items.append({
            "id": row["id"],
            "note": row["note"],
            "created_at": row["created_at"],
            "landmark": _summary(item, True),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.post("/collection")
@login_required
def add_collection():
    """收藏一个景点；重复收藏直接返回已有记录（幂等）。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 景点 key。
    key = str(data.get("landmark_key", "")).strip()
    # ↓ 可选备注。
    note = str(data.get("note", "")).strip()[:200]
    # ↓ 校验景点存在。
    if key not in LANDMARKS:
        return jsonify({"ok": False, "error": "not_found", "message": "Unknown landmark key."}), 404
    # ↓ 先查是否已收藏。
    existing = db.query(
        "SELECT * FROM ar_collections WHERE user_id = ? AND landmark_key = ?",
        (g.user["id"], key), one=True,
    )
    # ↓ 已存在直接返回，保证前端重复点击不会报错。
    if existing:
        return jsonify({"ok": True, "id": existing["id"], "duplicate": True,
                        "landmark": _summary(LANDMARKS[key], True)})
    # ↓ 插入。
    item_id = db.execute(
        "INSERT INTO ar_collections(user_id, landmark_key, note, created_at) VALUES(?,?,?,?)",
        (g.user["id"], key, note, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("ar.collection_add", f"{key} id={item_id}")
    # ↓ 返回。
    return jsonify({"ok": True, "id": item_id, "duplicate": False,
                    "landmark": _summary(LANDMARKS[key], True)})


@bp.delete("/collection/<int:item_id>")
@login_required
def remove_collection(item_id: int):
    """删除一条收藏；普通用户只能删除自己的记录。"""
    # ↓ 校验归属。
    row = _owned_collection(item_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Collection item not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM ar_collections WHERE id = ?", (item_id,))
    # ↓ 审计。
    db.write_audit("ar.collection_remove", f"id={item_id} landmark={row['landmark_key']}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 历史接口 ------------------------------

@bp.get("/history")
@login_required
def list_history():
    """列出当前用户的识别历史（管理员加 all=1 可查看全部）。"""
    # ↓ 管理员全量开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query("SELECT * FROM ar_visits ORDER BY id DESC LIMIT 100")
    else:
        rows = db.query("SELECT * FROM ar_visits WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 组装。
    items = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 景点摘要。
        item = LANDMARKS.get(row["landmark_key"])
        # ↓ top-3 解析。
        try:
            top3 = json.loads(row["top_json"] or "[]")
        except Exception:
            top3 = []
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "landmark_key": row["landmark_key"],
            "landmark": _summary(item) if item else None,
            "confidence": row["confidence"],
            "method": row["method"],
            "stored_name": row["stored_name"],
            "top3": top3,
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.delete("/history/<int:visit_id>")
@login_required
def delete_history(visit_id: int):
    """删除一条识别历史。"""
    # ↓ 校验归属。
    row = _owned_visit(visit_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Visit record not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM ar_visits WHERE id = ?", (visit_id,))
    # ↓ 审计。
    db.write_audit("ar.history_delete", f"visit={visit_id} landmark={row['landmark_key']}")
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 统计与模型 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的游览统计，用于收藏页顶部的数据卡。"""
    # ↓ 总识别次数。
    total = db.query("SELECT COUNT(*) AS c FROM ar_visits WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 去重景点数。
    unique = \
        db.query("SELECT COUNT(DISTINCT landmark_key) AS c FROM ar_visits WHERE user_id = ?", (g.user["id"],),
                 one=True)[
            "c"]
    # ↓ 收藏数。
    collection = db.query("SELECT COUNT(*) AS c FROM ar_collections WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 最常识别的景点。
    top_row = db.query(
        "SELECT landmark_key, COUNT(*) AS c FROM ar_visits WHERE user_id = ? GROUP BY landmark_key ORDER BY c DESC LIMIT 1",
        (g.user["id"],), one=True,
    )
    # ↓ 最近一次识别。
    last_row = db.query(
        "SELECT * FROM ar_visits WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (g.user["id"],), one=True,
    )
    # ↓ 组装最常识别景点摘要。
    top_item = None
    # ↓ 存在则补充名称。
    if top_row and top_row["landmark_key"] in LANDMARKS:
        # ↓ 摘要。
        top_item = _summary(LANDMARKS[top_row["landmark_key"]])
        # ↓ 次数。
        top_item["count"] = top_row["c"]
    # ↓ 最近一次摘要。
    last_item = None
    # ↓ 存在则补充。
    if last_row and last_row["landmark_key"] in LANDMARKS:
        # ↓ 摘要。
        last_item = _summary(LANDMARKS[last_row["landmark_key"]])
        # ↓ 时间与置信度。
        last_item["created_at"] = last_row["created_at"]
        last_item["confidence"] = last_row["confidence"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total_visits": total,
        "unique_landmarks": unique,
        "collection_count": collection,
        "available_landmarks": len(LANDMARKS),
        "top_landmark": top_item,
        "last_visit": last_item,
        "model": {
            "ready": MODEL is not None,
            "accuracy": _MODEL_META.get("accuracy", 0.0),
            "name": _MODEL_META.get("name", "AR landmark SmallResNet"),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型结构、训练指标、混淆矩阵、PCA 坐标与可用示例图。"""
    # ↓ 从元数据建立 key -> 中英文名映射，避免多次 index 查找。
    class_map = {row.get("key"): row for row in _MODEL_META.get("classes", []) if isinstance(row, dict)}
    # ↓ 组装示例列表。
    sample_items = []
    # ↓ 逐个人工可用的示例 key。
    for key in SAMPLE_KEYS:
        # ↓ 景点对象。
        item = LANDMARKS.get(key)
        # ↓ 名称优先用景点库，其次用模型元数据。
        label = class_map.get(key, {})
        # ↓ 追加。
        sample_items.append({
            "key": key,
            "name_en": item["name_en"] if item else label.get("en", key),
            "name_zh": item["name_zh"] if item else label.get("zh", key),
        })
    # ↓ 直接返回训练元数据；前端 Method 页据此绘制图表。
    return jsonify({
        "ok": True,
        "ready": MODEL is not None,
        "meta": _MODEL_META,
        "labels": LABELS,
        "samples": sample_items,
    })


@bp.get("/samples")
@login_required
def samples():
    """列出可用于快速体验的示例图 key 与名称。"""
    # ↓ 组装列表。
    items = []
    # ↓ 遍历可用 key。
    for key in SAMPLE_KEYS:
        # ↓ 景点对象。
        item = LANDMARKS.get(key)
        # ↓ 不存在则跳过。
        if not item:
            continue
        # ↓ 追加极简信息。
        items.append({"key": key, "name_en": item["name_en"], "name_zh": item["name_zh"]})
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/samples/<key>")
@login_required
def sample_image(key: str):
    """返回训练时保存的示例图，供前端 <img> 与“一键体验”使用。"""
    # ↓ 只允许预定义的 key，杜绝路径穿越。
    if key not in SAMPLE_KEYS:
        return jsonify({"ok": False, "error": "not_found", "message": "Sample not found."}), 404
    # ↓ send_from_directory 会再次校验路径并设置正确的 Content-Type。
    return send_from_directory(os.path.join(config.MODEL_DIR, "samples"), key + ".png")


# ------------------------------ 管理端总览 ------------------------------

@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理端总览：全体用户的识别量、收藏量与最近记录。"""
    # ↓ 总识别次数。
    total_visits = db.query("SELECT COUNT(*) AS c FROM ar_visits", one=True)["c"]
    # ↓ 有识别行为的用户数。
    active_users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM ar_visits", one=True)["c"]
    # ↓ 总收藏数。
    total_collections = db.query("SELECT COUNT(*) AS c FROM ar_collections", one=True)["c"]
    # ↓ 按景点统计识别次数。
    rows = db.query(
        "SELECT landmark_key, COUNT(*) AS c, AVG(confidence) AS conf "
        "FROM ar_visits GROUP BY landmark_key ORDER BY c DESC"
    )
    # ↓ 补充中英文名。
    by_landmark = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 景点对象。
        item = LANDMARKS.get(row["landmark_key"])
        # ↓ 追加。
        by_landmark.append({
            "key": row["landmark_key"],
            "name_en": item["name_en"] if item else row["landmark_key"],
            "name_zh": item["name_zh"] if item else row["landmark_key"],
            "count": row["c"],
            "avg_confidence": round(float(row["conf"] or 0), 3),
        })
    # ↓ 最近 20 条记录，联表带用户名。
    recent = db.query(
        "SELECT v.id, v.landmark_key, v.confidence, v.method, v.created_at, u.username "
        "FROM ar_visits v JOIN users u ON u.id = v.user_id ORDER BY v.id DESC LIMIT 20"
    )
    # ↓ 给最近记录补充景点名。
    for row in recent:
        # ↓ 景点对象。
        item = LANDMARKS.get(row["landmark_key"])
        # ↓ 名称。
        row["name_en"] = item["name_en"] if item else row["landmark_key"]
        # ↓ 中文名。
        row["name_zh"] = item["name_zh"] if item else row["landmark_key"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total_visits": total_visits,
        "active_users": active_users,
        "total_collections": total_collections,
        "by_landmark": by_landmark,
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
