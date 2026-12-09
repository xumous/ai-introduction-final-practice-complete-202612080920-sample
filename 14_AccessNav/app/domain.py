# -*- coding: utf-8 -*-
"""
domain.py —— 无障碍出行导航助手的业务后端。

整体流程：
1. 启动时加载地图、设施、障碍标签、CNN 权重与无障碍代价权重；
2. 用户上传街景照片 → CNN 分类 6 类障碍 → 生成风险提示与离线知识库依据；
3. 用户选择起点/终点/画像 → 按画像构建“带无障碍代价”的图 → A* 求最省力路线；
4. 把路线拆成逐段指引（英文 + 中文，含距离、坡度、台阶、盲道等风险说明）；
5. 提供设施检索、历史记录、障碍/紧急分享、统计、模型卡片与管理端总览。

所有接口位于 /api/domain 下，除健康检查类公共接口外都要求登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，避免导入期开销。

import json  # ↑ 解析种子 JSON 与数据库中的步骤 JSON。
import math  # ↑ 计算欧氏距离、方位角与弧度转换。
import os  # ↑ 拼接上传文件与模型路径。

import numpy as np  # ↑ 图像张量、概率与求和运算。

from flask import Blueprint, g, jsonify, request, send_file  # ↑ Flask 路由、请求与文件响应。

from . import config, db, llm  # ↑ 路径配置、数据层、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import search  # ↑ 平台内置 A* 实现。

# ↓ 业务蓝图：统一前缀 /api/domain，避免与平台接口冲突。
bp = Blueprint("access_nav", __name__, url_prefix="/api/domain")


# ------------------------------ 基础工具 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或格式错误时返回默认值，保证应用仍能启动。"""
    # ↓ 用 try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取，保证中文地名正常。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认值，由调用方降级。
        return default


def _now() -> str:
    """返回 UTC ISO 时间：统一时区，前端负责本地化显示。"""
    # ↓ 复用平台时间函数。
    return db.now_iso()


# ------------------------------ 种子数据加载 ------------------------------

# ↓ 城市地图：节点带坐标与无障碍标签，边带坡度、宽度、台阶与路面。
MAP_DATA = _load_json(os.path.join(config.SEED_DIR, "map.json"), {"nodes": [], "edges": []})
# ↓ 设施清单：坡道、电梯、无障碍卫生间、盲道、休息区、停车位、无台阶入口。
FACILITY_DATA = _load_json(os.path.join(config.SEED_DIR, "facilities.json"), {"types": [], "items": []})
# ↓ 障碍标签：类别、双语名称、风险等级与建议。
LABEL_DATA = _load_json(os.path.join(config.SEED_DIR, "obstacle_labels.json"), {"classes": []})
# ↓ 示例路线：老师可一键体验。
SAMPLE_ROUTES = _load_json(os.path.join(config.SEED_DIR, "sample_routes.json"), [])
# ↓ 模型卡片：CNN 指标、PCA 基线、类别顺序。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "obstacle_meta.json"), {})
# ↓ 代价权重：两套画像的硬约束、软权重、查表与回归校准。
COST_DATA = _load_json(os.path.join(config.MODEL_DIR, "access_cost.json"), {})

# ↓ 节点字典：id -> 节点，便于 O(1) 查询。
NODES = {node["id"]: node for node in MAP_DATA.get("nodes", [])}
# ↑ 字典推导式比每次遍历列表更清晰。
# ↓ 边列表：补全 from/to 的排序键，便于无向查边。
EDGES = MAP_DATA.get("edges", [])
# ↑ 边的原始顺序保留，用于展示。
# ↓ 无向边索引：(min,max) -> 边对象。
EDGE_INDEX = {}
# ↓ 逐条登记。
for _edge in EDGES:
    # ↓ 排序键保证 (a,b) 与 (b,a) 都能命中同一条边。
    _key = tuple(sorted([_edge["from"], _edge["to"]]))
    # ↓ 写入。
    EDGE_INDEX[_key] = _edge
# ↓ 类别键顺序（训练时的顺序）。
CLASSES = list(MODEL_META.get("classes") or [item["key"] for item in LABEL_DATA.get("classes", [])])
# ↓ 类别信息字典。
LABEL_MAP = {item["key"]: item for item in LABEL_DATA.get("classes", [])}
# ↓ 设施类型字典。
FACILITY_TYPES = {item["key"]: item for item in FACILITY_DATA.get("types", [])}
# ↓ 设施按节点分组。
FACILITY_BY_NODE = {}
# ↓ 逐条分组。
for _fac in FACILITY_DATA.get("items", []):
    # ↓ setdefault 避免先判断键是否存在。
    FACILITY_BY_NODE.setdefault(_fac["node_id"], []).append(_fac)
# ↓ 坐标比例：一个坐标单位约等于多少米（用于直线距离估算）。
SCALE_M = float(MAP_DATA.get("scale_m_per_unit", 9.0))
# ↓ 合成坐标原点：仅用于把网格位置换算成可分享的近似经纬度。
ORIGIN_LAT = float(MAP_DATA.get("origin_lat", 31.2304))
# ↓ 经度原点。
ORIGIN_LNG = float(MAP_DATA.get("origin_lng", 121.4737))

# ↓ 默认画像权重：当 access_cost.json 缺失时仍能路由，保证降级可用。
DEFAULT_PROFILES = {
    "wheelchair": {
        "max_slope": 8.0, "max_steps": 0, "min_width": 0.9,
        "slope_free": 2.0, "slope_weight": 0.18, "width_penalty": 1.45,
        "step_penalty": 999.0, "crossing_penalty": 1.05, "crowd_penalty": 1.15,
        "tactile_discount": 0.95, "speed": 65.0,
        "surface": {"asphalt": 1.0, "concrete": 1.0, "paved": 1.02, "brick": 1.12,
                    "stone": 1.25, "cobble": 1.45, "gravel": 1.6, "lift": 0.15},
    },
    "low_vision": {
        "max_slope": 14.0, "max_steps": 40, "min_width": 0.7,
        "slope_free": 3.0, "slope_weight": 0.06, "width_penalty": 1.12,
        "step_penalty": 6.0, "crossing_penalty": 1.25, "crowd_penalty": 1.10,
        "tactile_discount": 0.85, "speed": 55.0,
        "surface": {"asphalt": 1.0, "concrete": 1.0, "paved": 1.0, "brick": 1.08,
                    "stone": 1.15, "cobble": 1.25, "gravel": 1.35, "lift": 0.2},
    },
}
# ↓ 实际画像表：优先使用训练脚本生成的权重。
PROFILES = COST_DATA.get("profiles") or DEFAULT_PROFILES
# ↓ 画像名称双语。
PROFILE_LABELS = {
    "wheelchair": {"en": "Wheelchair", "zh": "轮椅"},
    "low_vision": {"en": "Low vision", "zh": "低视力"},
}
# ↓ 路面名称双语：用于指引文案。
SURFACE_LABELS = {
    "asphalt": {"en": "asphalt", "zh": "沥青"},
    "concrete": {"en": "concrete", "zh": "混凝土"},
    "paved": {"en": "paved tiles", "zh": "铺装砖"},
    "brick": {"en": "brick", "zh": "砖面"},
    "stone": {"en": "stone", "zh": "石板"},
    "cobble": {"en": "cobblestone", "zh": "鹅卵石"},
    "gravel": {"en": "gravel", "zh": "碎石"},
    "lift": {"en": "lift", "zh": "电梯"},
}

# ------------------------------ CNN 模型加载 ------------------------------

# ↓ 全局模型句柄：只在导入时加载一次，避免每次请求都读盘。
CNN = None
# ↓ 模型是否可用：用于前端提示“已降级为规则分类”。
MODEL_READY = False


def _load_cnn() -> None:
    """加载训练好的 SmallCNN；失败时保持 None，检测接口自动降级。"""
    # ↓ 声明全局变量，函数内赋值必须显式声明。
    global CNN, MODEL_READY
    # ↓ 权重路径。
    path = os.path.join(config.MODEL_DIR, "obstacle_cnn.npz")
    # ↓ 文件不存在直接返回，避免无谓异常。
    if not os.path.isfile(path):
        # ↓ 记录日志（平台已配置 logging）。
        import logging
        # ↓ 提示缺失。
        logging.getLogger("access_nav").warning("obstacle_cnn.npz not found; using rule fallback")
        # ↓ 结束。
        return
    # ↓ 用 try 包裹：权重损坏时不影响其它接口。
    try:
        # ↓ 延迟导入，避免不需要时加载 NumPy 卷积代码。
        from .core.cnn import SmallCNN
        # ↓ 读取图像尺寸（训练时写入 48）。
        size = int(MODEL_META.get("image_size", 48))
        # ↓ 构建同结构网络。
        net = SmallCNN(in_shape=(3, size, size), n_classes=max(1, len(CLASSES)), conv1=8, conv2=16, hidden=64, seed=42)
        # ↓ 载入权重。
        net.load(path)
        # ↓ 保存句柄。
        CNN = net
        # ↓ 标记可用。
        MODEL_READY = True
    except Exception:
        # ↓ 失败时记录堆栈，但不阻止应用启动。
        import logging
        # ↓ 写日志。
        logging.getLogger("access_nav").exception("Failed to load obstacle CNN; using rule fallback")


# ↓ 模块导入即尝试加载。
_load_cnn()

# ↓ 离线检索模型：语料用于检测结果的安全建议引用。
BRAIN = llm.get_engine("access_nav", ["corpus.json"])


def _tensor_from_image(img) -> np.ndarray:
    """把 PIL 图像转成 CNN 输入张量 (1,3,H,W)，取值 0-255。"""
    # ↓ 读取训练尺寸。
    size = int(MODEL_META.get("image_size", 48))
    # ↓ 统一转 RGB 并缩放；LANCZOS 比最近邻更能保留细节。
    resized = img.convert("RGB").resize((size, size))
    # ↓ 转数组并调整维度顺序 (C,H,W)。
    arr = np.asarray(resized, dtype=np.float64).transpose(2, 0, 1)
    # ↓ 增加 batch 维。
    return arr[None, ...]


def _rule_classify(img) -> tuple[str, dict]:
    """规则降级分类：模型缺失时用颜色比例与纹理统计给出粗略判断。

    规则不是“假模型”，而是可解释的兜底：橙色 → 施工，青绿 → 滑板车，
    强水平条纹 → 台阶，大量暗像素 → 人群，高方差 → 路面不平，否则畅通。
    """
    # ↓ 转 48×48 RGB 数组。
    arr = np.asarray(img.convert("RGB").resize((48, 48)), dtype=np.float64)
    # ↓ 分离三通道。
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    # ↓ 橙色像素比例。
    orange = float(((r > 150) & (g > 55) & (g < 170) & (b < 95)).mean())
    # ↓ 青绿色像素比例。
    teal = float(((b > 70) & (g > 80) & (r < 95)).mean())
    # ↓ 灰度图。
    gray = arr.mean(axis=2)
    # ↓ 相邻行差分的均值：台阶会产生强烈的水平条纹。
    row_diff = float(np.abs(np.diff(gray, axis=0)).mean())
    # ↓ 暗像素比例：人群剪影会显著抬高。
    dark = float((gray < 55).mean())
    # ↓ 灰度方差：裂缝与补丁会抬高。
    variance = float(gray.std())
    # ↓ 按优先级判断。
    if orange > 0.035:
        # ↓ 施工。
        key = "construction"
    elif teal > 0.06:
        # ↓ 滑板车。
        key = "scooter"
    elif row_diff > 13.0:
        # ↓ 台阶。
        key = "stairs"
    elif dark > 0.22:
        # ↓ 人群。
        key = "crowd"
    elif variance > 46.0:
        # ↓ 路面不平。
        key = "uneven"
    else:
        # ↓ 畅通。
        key = "clear"
    # ↓ 构造与 CNN 一致的分布：主类 0.55，其余均分。
    rest = 0.45 / max(1, len(CLASSES) - 1)
    # ↓ 概率字典。
    probs = {c: (0.55 if c == key else rest) for c in CLASSES}
    # ↓ 返回。
    return key, probs


def _predict(img) -> tuple[str, dict]:
    """统一推理入口：优先 CNN，失败或缺失时用规则。返回 (类别, 概率字典)。"""
    # ↓ 模型可用。
    if MODEL_READY and CNN is not None:
        # ↓ 张量。
        tensor = _tensor_from_image(img)
        # ↓ 概率矩阵 (1,n)。
        proba = CNN.predict_proba(tensor)[0]
        # ↓ 转字典。
        probs = {CLASSES[i]: float(proba[i]) for i in range(min(len(CLASSES), len(proba)))}
        # ↓ 取最大。
        label = max(probs, key=probs.get)
        # ↓ 返回。
        return label, probs
    # ↓ 降级。
    return _rule_classify(img)


# ------------------------------ 路由代价模型 ------------------------------

def _profile_spec(profile: str) -> dict:
    """返回画像权重，未知画像回退到轮椅（最严格）。"""
    # ↓ 优先精确匹配。
    if profile in PROFILES:
        # ↓ 返回。
        return PROFILES[profile]
    # ↓ 回退。
    return PROFILES.get("wheelchair", DEFAULT_PROFILES["wheelchair"])


def _edge_cost(edge: dict, profile: str) -> dict:
    """计算一条无向边在指定画像下的代价与风险。

    返回：
      cost     —— 综合代价（米为量纲，但包含无障碍惩罚）；
      blocked  —— 是否不可通行；
      hazards  —— 风险说明列表；
      reasons  —— 不可通行的原因（用于路线解释）。
    """
    # ↓ 画像权重。
    spec = _profile_spec(profile)
    # ↓ 风险列表。
    hazards = []
    # ↓ 不可通行原因。
    reasons = []
    # ↓ 台阶数。
    steps = int(edge.get("steps", 0) or 0)
    # ↓ 坡度绝对值。
    slope = abs(float(edge.get("slope", 0.0) or 0.0))
    # ↓ 净宽。
    width = float(edge.get("width", 2.0) or 2.0)
    # ↓ 路面类型。
    surface = str(edge.get("surface", "paved"))
    # ↓ 是否为电梯。
    is_lift = bool(edge.get("lift"))
    # ↓ 是否过街。
    crossing = bool(edge.get("crossing"))
    # ↓ 是否人群密集。
    crowd = bool(edge.get("crowd"))
    # ↓ 是否盲道。
    tactile = bool(edge.get("tactile"))
    # ↓ 硬约束一：台阶超过画像上限。
    if steps > int(spec.get("max_steps", 0)):
        # ↓ 记录原因。
        reasons.append({"key": "stairs", "value": steps,
                        "en": "%d steps (profile limit %d)" % (steps, int(spec.get("max_steps", 0))),
                        "zh": "%d 级台阶（画像上限 %d）" % (steps, int(spec.get("max_steps", 0)))})
    # ↓ 硬约束二：坡度超过上限。
    if slope > float(spec.get("max_slope", 8.0)):
        # ↓ 记录原因。
        reasons.append({"key": "slope", "value": slope,
                        "en": "%.1f degree slope (limit %.0f)" % (slope, float(spec.get("max_slope", 8.0))),
                        "zh": "%.1f 度坡度（上限 %.0f 度）" % (slope, float(spec.get("max_slope", 8.0)))})
    # ↓ 硬约束三：宽度不足。
    if width < float(spec.get("min_width", 0.9)):
        # ↓ 记录原因。
        reasons.append({"key": "width", "value": width,
                        "en": "%.1f m wide (minimum %.1f m)" % (width, float(spec.get("min_width", 0.9))),
                        "zh": "净宽 %.1f 米（最低 %.1f 米）" % (width, float(spec.get("min_width", 0.9)))})
    # ↓ 不可通行标记。
    blocked = len(reasons) > 0
    # ↓ 基础代价：距离 × 路面系数。
    surface_factor = float(spec.get("surface", {}).get(surface, 1.0))
    # ↓ 起步代价。
    base = float(edge.get("distance", 0.0) or 0.0) * surface_factor
    # ↓ 电梯需要等待时间，折算成额外米数，避免“电梯零代价”导致绕路。
    if is_lift:
        # ↓ 固定等待 15 米当量。
        base += 15.0
    # ↓ 坡度因子：超过“舒适坡度”后线性放大。
    slope_factor = 1.0 + float(spec.get("slope_weight", 0.1)) * max(0.0, slope - float(spec.get("slope_free", 2.0)))
    # ↓ 宽度因子：窄于 1.2 米开始惩罚（轮椅更敏感）。
    width_factor = 1.0 + 0.4 * max(0.0, 1.2 - width)
    # ↓ 组合。
    cost = base * slope_factor * width_factor
    # ↓ 过街惩罚。
    if crossing:
        # ↓ 乘以画像系数。
        cost *= float(spec.get("crossing_penalty", 1.0))
    # ↓ 人群惩罚。
    if crowd:
        # ↓ 乘以画像系数。
        cost *= float(spec.get("crowd_penalty", 1.0))
    # ↓ 盲道折扣（低视力画像收益最大）。
    if tactile:
        # ↓ 乘以折扣。
        cost *= float(spec.get("tactile_discount", 1.0))
    # ↓ 台阶按级数折算成代价（轮椅步长为 999，等价禁行）。
    if steps:
        # ↓ 累加。
        cost += steps * float(spec.get("step_penalty", 0.0))
    # ↓ 风险说明：台阶。
    if steps:
        # ↓ 追加双语风险。
        hazards.append({"key": "stairs", "level": "high",
                        "en": "%d steps" % steps, "zh": "%d 级台阶" % steps})
    # ↓ 风险说明：陡坡。
    if slope > 6.0:
        # ↓ 追加。
        hazards.append({"key": "steep", "level": "high" if slope > 9 else "medium",
                        "en": "steep %.1f degree slope" % slope, "zh": "%.1f 度陡坡" % slope})
    # ↓ 风险说明：狭窄。
    if width < 1.2:
        # ↓ 追加。
        hazards.append({"key": "narrow", "level": "medium",
                        "en": "narrow path %.1f m" % width, "zh": "通道较窄 %.1f 米" % width})
    # ↓ 风险说明：不平整路面。
    if surface in ("cobble", "gravel"):
        # ↓ 追加。
        hazards.append({"key": "uneven", "level": "medium",
                        "en": "%s surface" % SURFACE_LABELS.get(surface, {}).get("en", surface),
                        "zh": "%s路面" % SURFACE_LABELS.get(surface, {}).get("zh", surface)})
    # ↓ 风险说明：过街。
    if crossing:
        # ↓ 追加。
        hazards.append({"key": "crossing", "level": "low",
                        "en": "signalised road crossing", "zh": "信号灯过街"})
    # ↓ 风险说明：人群。
    if crowd:
        # ↓ 追加。
        hazards.append({"key": "crowd", "level": "low",
                        "en": "crowded pavement", "zh": "人流密集路段"})
    # ↓ 正向提示：电梯。
    if is_lift:
        # ↓ 追加。
        hazards.append({"key": "lift", "level": "info",
                        "en": "public lift with voice announcement", "zh": "公共电梯（含语音报层）"})
    # ↓ 正向提示：盲道。
    if tactile:
        # ↓ 追加。
        hazards.append({"key": "tactile", "level": "info",
                        "en": "tactile guidance strip", "zh": "盲道引导"})
    # ↓ 返回。
    return {"cost": round(cost, 3), "blocked": blocked, "hazards": hazards, "reasons": reasons,
            "surface_factor": round(surface_factor, 3), "slope_factor": round(slope_factor, 3),
            "width_factor": round(width_factor, 3)}


def _build_graph(profile: str) -> tuple[dict, list]:
    """按画像构建邻接表，并收集被排除的路段。

    邻接表格式与 app/core/search.py 的 astar 约定一致：{节点: [(邻居, 代价), ...]}。
    """
    # ↓ 初始化所有节点，保证孤立节点也能查到。
    graph = {node_id: [] for node_id in NODES}
    # ↓ 被排除的路段。
    blocked_edges = []
    # ↓ 逐条边判断。
    for edge in EDGES:
        # ↓ 计算代价。
        info = _edge_cost(edge, profile)
        # ↓ 不可通行：记录原因，不加入图。
        if info["blocked"]:
            # ↓ 记录。
            blocked_edges.append({
                "id": edge["id"],
                "from": edge["from"],
                "to": edge["to"],
                "name_en": edge.get("name_en", ""),
                "name_zh": edge.get("name_zh", ""),
                "reasons": info["reasons"],
            })
            # ↓ 跳过。
            continue
        # ↓ 双向加入，因为地图是无向图。
        graph[edge["from"]].append((edge["to"], info["cost"]))
        # ↓ 反向。
        graph[edge["to"]].append((edge["from"], info["cost"]))
    # ↓ 返回。
    return graph, blocked_edges


def _heuristic_scale(profile: str) -> float:
    """计算 A* 启发函数的距离比例，保证不高估剩余代价（可采纳性）。

    真实代价包含坡度、宽度等乘数，因此“每坐标单位的最小代价”一定不超过实际代价。
    取所有可通行边的最小 cost/欧氏距离，再乘 0.99 留出浮点余量。
    """
    # ↓ 候选比例。
    ratios = []
    # ↓ 遍历边。
    for edge in EDGES:
        # ↓ 代价。
        info = _edge_cost(edge, profile)
        # ↓ 跳过不可通行边。
        if info["blocked"]:
            # ↓ 继续。
            continue
        # ↓ 欧氏距离（坐标单位）。
        a, b = NODES.get(edge["from"]), NODES.get(edge["to"])
        # ↓ 节点缺失时跳过，避免 KeyError。
        if not a or not b:
            # ↓ 继续。
            continue
        # ↓ 距离。
        dist = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
        # ↓ 防止除零。
        if dist <= 1e-9:
            # ↓ 继续。
            continue
        # ↓ 比例。
        ratios.append(info["cost"] / dist)
    # ↓ 没有可用边时退化为 0，A* 变成 Dijkstra，仍然正确。
    if not ratios:
        # ↓ 返回 0。
        return 0.0
    # ↓ 取最小并留余量。
    return min(ratios) * 0.99


def _node_payload(node_id: str) -> dict:
    """把节点转成前端需要的结构；未知节点返回空字典。"""
    # ↓ 查询。
    node = NODES.get(node_id) or {}
    # ↓ 组装。
    return {
        "id": node_id,
        "name_en": node.get("name_en", node_id),
        "name_zh": node.get("name_zh", node_id),
        "x": node.get("x", 0),
        "y": node.get("y", 0),
        "kind": node.get("kind", "point"),
        "tags": node.get("tags", []),
        "note_en": node.get("note_en", ""),
        "note_zh": node.get("note_zh", ""),
    }


def _bearing(a: dict, b: dict) -> float:
    """计算从 a 到 b 的方位角（0=北，90=东）。"""
    # ↓ 屏幕坐标 y 向下，因此“北”对应 y 减小。
    dx = float(b["x"]) - float(a["x"])
    # ↓ dy 取反后传给 atan2，得到数学上的方位角。
    dy = float(a["y"]) - float(b["y"])
    # ↓ 转角度并归一到 0-360。
    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


# ↓ 八方位名称：索引 = round(bearing/45) % 8。
COMPASS = [
    {"en": "north", "zh": "北"},
    {"en": "north-east", "zh": "东北"},
    {"en": "east", "zh": "东"},
    {"en": "south-east", "zh": "东南"},
    {"en": "south", "zh": "南"},
    {"en": "south-west", "zh": "西南"},
    {"en": "west", "zh": "西"},
    {"en": "north-west", "zh": "西北"},
]


def _compass(bearing: float) -> dict:
    """把连续方位角转成八方位名称。"""
    # ↓ 每 45 度一个扇区，四舍五入后取模。
    return COMPASS[int(round(bearing / 45.0)) % 8]


def _turn_word(delta: float) -> tuple[str, str]:
    """把转角差转成转向词：直行、微转、转弯、掉头。"""
    # ↓ 绝对值。
    magnitude = abs(delta)
    # ↓ 小于 20 度视为直行。
    if magnitude < 20:
        # ↓ 返回英文与中文。
        return "Continue straight", "直行"
    # ↓ 小于 55 度：微转。
    if magnitude < 55:
        # ↓ 判断左右。
        return ("Slight right" if delta > 0 else "Slight left"), ("稍向右" if delta > 0 else "稍向左")
    # ↓ 小于 135 度：正常转弯。
    if magnitude < 135:
        # ↓ 判断左右。
        return ("Turn right" if delta > 0 else "Turn left"), ("右转" if delta > 0 else "左转")
    # ↓ 超过 135 度：掉头。
    return "Make a U-turn", "掉头"


def _edge_label(edge: dict) -> dict:
    """返回路段的双语名称与路面说明。"""
    # ↓ 中英文名。
    return {
        "name_en": edge.get("name_en") or (
                NODES.get(edge["from"], {}).get("name_en", "") + " to " + NODES.get(edge["to"], {}).get("name_en",
                                                                                                        "")),
        "name_zh": edge.get("name_zh") or (
                NODES.get(edge["from"], {}).get("name_zh", "") + "至" + NODES.get(edge["to"], {}).get("name_zh",
                                                                                                      "")),
        "surface_en": SURFACE_LABELS.get(edge.get("surface", ""), {}).get("en", edge.get("surface", "")),
        "surface_zh": SURFACE_LABELS.get(edge.get("surface", ""), {}).get("zh", edge.get("surface", "")),
    }


def plan_route(start: str, goal: str, profile: str) -> dict:
    """核心规划函数：构建带权图 → A* → 生成逐段指引与风险汇总。"""
    # ↓ 校验节点。
    if start not in NODES or goal not in NODES:
        # ↓ 返回错误结构。
        return {"ok": False, "error": "bad_node", "message": "Unknown start or goal node."}
    # ↓ 起点等于终点：直接返回到达提示。
    if start == goal:
        # ↓ 节点信息。
        info = _node_payload(start)
        # ↓ 返回零距离结果。
        return {"ok": True, "path": [start], "nodes": [info], "segments": [],
                "steps": [{"index": 1, "type": "arrive", "turn": "arrive",
                           "instruction_en": "You are already at %s." % info["name_en"],
                           "instruction_zh": "你已经在%s。" % info["name_zh"],
                           "distance": 0, "minutes": 0, "hazards": []}],
                "distance": 0.0, "minutes": 0.0, "cost": 0.0, "visited": 0,
                "hazards": [], "constraints": [], "profile": profile,
                "profile_label": PROFILE_LABELS.get(profile, PROFILE_LABELS["wheelchair"]),
                "start": info, "goal": info, "facilities_at_goal": FACILITY_BY_NODE.get(goal, []),
                "summary_en": "You are already at the destination.",
                "summary_zh": "你已经到达目的地。"}
    # ↓ 构建图与被排除路段。
    graph, blocked_edges = _build_graph(profile)
    # ↓ 启发函数比例。
    scale = _heuristic_scale(profile)
    # ↓ 目标坐标。
    goal_node = NODES[goal]

    # ↓ 启发函数：直线距离 × 比例，保证不高估。
    def heuristic(node_id: str) -> float:
        """A* 启发值 h(n)：到终点的可采纳下界。"""
        # ↓ 当前节点。
        node = NODES.get(node_id) or goal_node
        # ↓ 欧氏距离 × 比例。
        return math.hypot(float(node["x"]) - float(goal_node["x"]), float(node["y"]) - float(goal_node["y"])) * scale

    # ↓ 调用平台 A*。
    result = search.astar(graph, start, goal, heuristic)
    # ↓ 路径。
    path = result.get("path") or []
    # ↓ 无路可走：给出清晰原因（例如轮椅无法过陡桥）。
    if not path:
        # ↓ 统计硬约束类型。
        kinds = {}
        # ↓ 遍历排除路段。
        for item in blocked_edges:
            # ↓ 逐条原因。
            for reason in item["reasons"]:
                # ↓ 计数。
                kinds[reason["key"]] = kinds.get(reason["key"], 0) + 1
        # ↓ 返回。
        return {
            "ok": False,
            "error": "no_route",
            "message": "No barrier-free route exists for this profile.",
            "blocked_edges": blocked_edges[:8],
            "blocked_summary": kinds,
            "profile": profile,
            "profile_label": PROFILE_LABELS.get(profile, PROFILE_LABELS["wheelchair"]),
        }
    # ↓ 逐段计算。
    segments = []
    # ↓ 总距离。
    total_distance = 0.0
    # ↓ 总代价。
    total_cost = 0.0
    # ↓ 预计分钟。
    total_minutes = 0.0
    # ↓ 风险汇总（去重）。
    hazards_all = []
    # ↓ 上一个方位角，用于判断转向。
    prev_bearing = None
    # ↓ 逐段。
    for index in range(len(path) - 1):
        # ↓ 起止节点。
        a_id, b_id = path[index], path[index + 1]
        # ↓ 边对象。
        edge = EDGE_INDEX.get(tuple(sorted([a_id, b_id])))
        # ↓ 理论上有边；缺失时跳过，避免崩溃。
        if not edge:
            # ↓ 继续。
            continue
        # ↓ 代价与风险。
        info = _edge_cost(edge, profile)
        # ↓ 起止节点。
        a_node, b_node = NODES[a_id], NODES[b_id]
        # ↓ 方位角。
        bearing = _bearing(a_node, b_node)
        # ↓ 转角差（第一段为空）。
        delta = 0.0
        # ↓ 非第一段时计算相对转角。
        if prev_bearing is not None:
            # ↓ 归一到 -180..180。
            delta = ((bearing - prev_bearing + 540.0) % 360.0) - 180.0
        # ↓ 转向词。
        turn_en, turn_zh = ("Head " + _compass(bearing)["en"],
                            "朝" + _compass(bearing)["zh"] + "出发") if prev_bearing is None else _turn_word(delta)
        # ↓ 路段名称。
        names = _edge_label(edge)
        # ↓ 本段距离。
        distance = float(edge.get("distance", 0) or 0)
        # ↓ 本段基础时间：距离 / 速度。
        speed = float(_profile_spec(profile).get("speed", 60.0))
        # ↓ 分钟。
        minutes = distance / max(speed, 1.0)
        # ↓ 台阶额外时间（低视力需要逐级上下）。
        minutes += int(edge.get("steps", 0) or 0) * 0.15
        # ↓ 电梯等待。
        minutes += 0.8 if edge.get("lift") else 0.0
        # ↓ 过街等待。
        minutes += 0.6 if edge.get("crossing") else 0.0
        # ↓ 风险短语。
        hazard_en = "; ".join([h["en"] for h in info["hazards"] if h["level"] != "info"])
        # ↓ 中文风险短语。
        hazard_zh = "；".join([h["zh"] for h in info["hazards"] if h["level"] != "info"])
        # ↓ 无障碍正向信息（电梯/盲道）。
        positive_en = "; ".join([h["en"] for h in info["hazards"] if h["level"] == "info"])
        # ↓ 中文。
        positive_zh = "；".join([h["zh"] for h in info["hazards"] if h["level"] == "info"])
        # ↓ 类型：电梯 / 坡道 / 过街 / 步行。
        seg_type = "lift" if edge.get("lift") else (
            "ramp" if edge.get("ramp") else ("crossing" if edge.get("crossing") else "walk"))
        # ↓ 英文指引。
        instruction_en = "%s along %s for %d m (about %.1f min)." % (
            turn_en, names["name_en"], int(round(distance)), minutes)
        # ↓ 中文指引。
        instruction_zh = "%s，沿%s前行 %d 米（约 %.1f 分钟）。" % (turn_zh, names["name_zh"], int(round(distance)), minutes)
        # ↓ 追加风险。
        if hazard_en:
            # ↓ 英文。
            instruction_en += " Watch out for " + hazard_en + "."
            # ↓ 中文。
            instruction_zh += " 注意" + hazard_zh + "。"
        # ↓ 追加正向信息。
        if positive_en:
            # ↓ 英文。
            instruction_en += " This segment has " + positive_en + "."
            # ↓ 中文。
            instruction_zh += " 本段设有" + positive_zh + "。"
        # ↓ 电梯段特殊表述，避免“沿电梯前行”这种别扭说法。
        if edge.get("lift"):
            # ↓ 英文。
            instruction_en = "Take the public lift to %s (about 1 min)." % b_node.get("name_en", "")
            # ↓ 中文。
            instruction_zh = "乘坐公共电梯前往%s（约 1 分钟）。" % b_node.get("name_zh", "")
        # ↓ 记录本段。
        segments.append({
            "index": index + 1,
            "from": _node_payload(a_id),
            "to": _node_payload(b_id),
            "edge_id": edge["id"],
            "street_en": names["name_en"],
            "street_zh": names["name_zh"],
            "type": seg_type,
            "distance": round(distance, 1),
            "minutes": round(minutes, 2),
            "cost": info["cost"],
            "slope": edge.get("slope", 0),
            "width": edge.get("width", 0),
            "steps": edge.get("steps", 0),
            "surface": edge.get("surface", ""),
            "surface_en": names["surface_en"],
            "surface_zh": names["surface_zh"],
            "tactile": bool(edge.get("tactile")),
            "ramp": bool(edge.get("ramp")),
            "lift": bool(edge.get("lift")),
            "crossing": bool(edge.get("crossing")),
            "crowd": bool(edge.get("crowd")),
            "turn": "start" if index == 0 else ("left" if delta > 20 else ("right" if delta < -20 else "straight")),
            "bearing": round(bearing, 1),
            "instruction_en": instruction_en,
            "instruction_zh": instruction_zh,
            "hazards": info["hazards"],
            "hazard_en": hazard_en,
            "hazard_zh": hazard_zh,
        })
        # ↓ 累加。
        total_distance += distance
        # ↓ 代价。
        total_cost += info["cost"]
        # ↓ 时间。
        total_minutes += minutes
        # ↓ 风险去重。
        for hazard in info["hazards"]:
            # ↓ 用 key+en 作为唯一标识。
            if not any(h["key"] == hazard["key"] and h["en"] == hazard["en"] for h in hazards_all):
                # ↓ 追加。
                hazards_all.append(hazard)
        # ↓ 更新方位角。
        prev_bearing = bearing
    # ↓ 终点设施。
    goal_facilities = FACILITY_BY_NODE.get(goal, [])
    # ↓ 目的地设施名称（最多 3 个）。
    facility_en = ", ".join([item["name_en"] for item in goal_facilities[:3]])
    # ↓ 中文。
    facility_zh = "、".join([item["name_zh"] for item in goal_facilities[:3]])
    # ↓ 终点节点。
    goal_payload = _node_payload(goal)
    # ↓ 到达指引。
    arrive_en = "You have arrived at %s." % goal_payload["name_en"]
    # ↓ 中文。
    arrive_zh = "你已到达%s。" % goal_payload["name_zh"]
    # ↓ 设施补充。
    if facility_en:
        # ↓ 英文。
        arrive_en += " Facilities nearby: " + facility_en + "."
        # ↓ 中文。
        arrive_zh += " 附近设施：" + facility_zh + "。"
    # ↓ 生成步骤列表：把段落转成步骤，并追加到达步骤。
    steps = []
    # ↓ 逐段转步骤。
    for seg in segments:
        # ↓ 追加。
        steps.append({
            "index": len(steps) + 1,
            "type": seg["type"],
            "turn": seg["turn"],
            "street_en": seg["street_en"],
            "street_zh": seg["street_zh"],
            "distance": seg["distance"],
            "minutes": seg["minutes"],
            "instruction_en": seg["instruction_en"],
            "instruction_zh": seg["instruction_zh"],
            "hazards": seg["hazards"],
            "tactile": seg["tactile"],
            "lift": seg["lift"],
        })
    # ↓ 到达步骤。
    steps.append({
        "index": len(steps) + 1,
        "type": "arrive",
        "turn": "arrive",
        "street_en": "",
        "street_zh": "",
        "distance": 0,
        "minutes": 0,
        "instruction_en": arrive_en,
        "instruction_zh": arrive_zh,
        "hazards": [],
        "tactile": False,
        "lift": False,
    })
    # ↓ 硬约束说明：只保留与本次路线相关的类型计数。
    constraints = []
    # ↓ 统计被排除路段。
    if blocked_edges:
        # ↓ 计数。
        kinds = {}
        # ↓ 遍历。
        for item in blocked_edges:
            # ↓ 原因。
            for reason in item["reasons"]:
                # ↓ 累加。
                kinds[reason["key"]] = kinds.get(reason["key"], 0) + 1
        # ↓ 逐类生成说明。
        if kinds.get("stairs"):
            # ↓ 台阶。
            constraints.append({"key": "stairs", "count": kinds["stairs"],
                                "en": "%d stair segment(s) excluded for this profile" % kinds["stairs"],
                                "zh": "已为该画像排除 %d 段台阶" % kinds["stairs"]})
        # ↓ 坡度。
        if kinds.get("slope"):
            # ↓ 坡道。
            constraints.append({"key": "slope", "count": kinds["slope"],
                                "en": "%d steep segment(s) excluded" % kinds["slope"],
                                "zh": "已排除 %d 段陡坡" % kinds["slope"]})
        # ↓ 宽度。
        if kinds.get("width"):
            # ↓ 狭窄。
            constraints.append({"key": "width", "count": kinds["width"],
                                "en": "%d narrow segment(s) excluded" % kinds["width"],
                                "zh": "已排除 %d 段过窄通道" % kinds["width"]})
    # ↓ 汇总文案。
    summary_en = "%s route: %d m, about %.0f min, %d step(s) of guidance." % (
        PROFILE_LABELS.get(profile, {}).get("en", profile), int(round(total_distance)), total_minutes, len(steps))
    # ↓ 中文。
    summary_zh = "%s路线：%d 米，约 %.0f 分钟，共 %d 步指引。" % (
        PROFILE_LABELS.get(profile, {}).get("zh", profile), int(round(total_distance)), total_minutes, len(steps))
    # ↓ 风险数量。
    hazard_count = len([h for h in hazards_all if h["level"] != "info"])
    # ↓ 追加风险说明。
    if hazard_count:
        # ↓ 英文。
        summary_en += " %d hazard note(s) along the way." % hazard_count
        # ↓ 中文。
        summary_zh += " 沿途有 %d 处需要注意。" % hazard_count
    # ↓ 返回完整结果。
    return {
        "ok": True,
        "profile": profile,
        "profile_label": PROFILE_LABELS.get(profile, PROFILE_LABELS["wheelchair"]),
        "start": _node_payload(start),
        "goal": goal_payload,
        "path": path,
        "nodes": [_node_payload(node_id) for node_id in path],
        "segments": segments,
        "steps": steps,
        "distance": round(total_distance, 1),
        "minutes": round(total_minutes, 1),
        "cost": round(total_cost, 2),
        "visited": int(result.get("visited", 0)),
        "hazards": hazards_all,
        "constraints": constraints,
        "facilities_at_goal": goal_facilities,
        "summary_en": summary_en,
        "summary_zh": summary_zh,
    }


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表：路线与告警/分享。
SCHEMA = """
         -- ↓ 路线表：保存每次规划，支持历史查看与删除。
         CREATE TABLE IF NOT EXISTS nav_routes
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
             start_node
             TEXT
             NOT
             NULL,          -- 起点节点 id
             goal_node
             TEXT
             NOT
             NULL,          -- 终点节点 id
             profile
             TEXT
             NOT
             NULL,          -- 画像：wheelchair / low_vision
             distance
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 总距离（米）
             minutes
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 预计时间（分钟）
             cost
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- A* 综合代价
             visited
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- A* 扩展节点数
             detail_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整步骤与风险
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 告警表：障碍照片上报与紧急位置分享共用。
         CREATE TABLE IF NOT EXISTS nav_alerts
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
             kind
             TEXT
             NOT
             NULL
             DEFAULT
             'obstacle',    -- obstacle / emergency
             label
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 障碍类别或分享说明
             node_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最近节点
             note
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 备注/置信度
             lat
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 近似纬度
             lng
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 近似经度
             active
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 是否仍有效
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 按用户与时间查询路线。
         CREATE INDEX IF NOT EXISTS idx_nav_routes_user ON nav_routes(user_id, created_at DESC);
-- ↓ 按用户与时间查询告警。
         CREATE INDEX IF NOT EXISTS idx_nav_alerts_user ON nav_alerts(user_id, created_at DESC); \
         """


def seed(conn) -> None:
    """创建业务表并写入演示数据；必须幂等，重复启动不重复插入。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 已存在数据则直接返回。
    if conn.execute("SELECT COUNT(*) FROM nav_routes").fetchone()[0]:
        # ↓ 结束。
        return
    # ↓ 查找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username = 'demo'").fetchone()
    # ↓ 找不到则不插入演示数据。
    if not demo:
        # ↓ 结束。
        return
    # ↓ 计算一条演示路线（正门 → 门诊，轮椅）。
    demo_route = plan_route("main_gate", "clinic_door", "wheelchair")
    # ↓ 只有在规划成功时才插入。
    if demo_route.get("ok"):
        # ↓ 插入路线。
        conn.execute(
            "INSERT INTO nav_routes(user_id, start_node, goal_node, profile, distance, minutes, cost, visited, detail_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (demo[0], "main_gate", "clinic_door", "wheelchair", demo_route["distance"], demo_route["minutes"],
             demo_route["cost"], demo_route["visited"], json.dumps(demo_route, ensure_ascii=False), db.now_iso()),
        )
    # ↓ 插入一条障碍告警，演示统计与历史。
    lat = ORIGIN_LAT + (50 - 32) * 0.0001
    # ↓ 经度按 x 偏移。
    lng = ORIGIN_LNG + (44 - 40) * 0.0001
    # ↓ 插入。
    conn.execute(
        "INSERT INTO nav_alerts(user_id, kind, label, node_id, note, lat, lng, active, created_at) VALUES(?,?,?,?,?,?,?,1,?)",
        (demo[0], "obstacle", "construction", "crossing_main",
         "Demo photo detection: construction barrier on the pavement.", lat, lng, db.now_iso()),
    )


# ------------------------------ 权限与序列化 ------------------------------

def _owned_route(route_id: int) -> dict | None:
    """读取路线并校验归属：普通用户只能访问自己的数据，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM nav_routes WHERE id = ?", (route_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 无权。
        return None
    # ↓ 返回。
    return row


def _owned_alert(alert_id: int) -> dict | None:
    """读取告警并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM nav_alerts WHERE id = ?", (alert_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 返回。
        return None
    # ↓ 返回。
    return row


def _route_row_payload(row: dict) -> dict:
    """把路线行转成列表用轻量结构（不返回完整步骤，减小响应）。"""
    # ↓ 起点与终点名称。
    start = NODES.get(row["start_node"], {})
    # ↓ 终点。
    goal = NODES.get(row["goal_node"], {})
    # ↓ 解析详情以取风险数量。
    try:
        # ↓ 解析。
        detail = json.loads(row["detail_json"] or "{}")
    except Exception:
        # ↓ 失败用空对象。
        detail = {}
    # ↓ 风险数量。
    hazard_count = len([h for h in detail.get("hazards", []) if h.get("level") != "info"])
    # ↓ 返回。
    return {
        "id": row["id"],
        "start": row["start_node"],
        "goal": row["goal_node"],
        "start_name_en": start.get("name_en", row["start_node"]),
        "start_name_zh": start.get("name_zh", row["start_node"]),
        "goal_name_en": goal.get("name_en", row["goal_node"]),
        "goal_name_zh": goal.get("name_zh", row["goal_node"]),
        "profile": row["profile"],
        "profile_label": PROFILE_LABELS.get(row["profile"], {"en": row["profile"], "zh": row["profile"]}),
        "distance": row["distance"],
        "minutes": row["minutes"],
        "cost": row["cost"],
        "visited": row["visited"],
        "hazard_count": hazard_count,
        "created_at": row["created_at"],
    }


def _alert_payload(row: dict) -> dict:
    """把告警行转成前端结构。"""
    # ↓ 节点信息。
    node = NODES.get(row["node_id"], {})
    # ↓ 返回。
    return {
        "id": row["id"],
        "kind": row["kind"],
        "label": row["label"],
        "label_info": LABEL_MAP.get(row["label"], {}),
        "node_id": row["node_id"],
        "node_name_en": node.get("name_en", row["node_id"] or ""),
        "node_name_zh": node.get("name_zh", row["node_id"] or ""),
        "note": row["note"],
        "lat": row["lat"],
        "lng": row["lng"],
        "active": bool(row["active"]),
        "created_at": row["created_at"],
    }


# ------------------------------ 接口：地图 / 设施 / 示例 ------------------------------

@bp.get("/map")
@login_required
def get_map():
    """返回城市图：节点、边、设施统计与障碍类别。"""
    # ↓ 节点列表：附带该节点的设施。
    nodes = []
    # ↓ 逐个节点。
    for node in MAP_DATA.get("nodes", []):
        # ↓ 复制基础字段。
        item = dict(node)
        # ↓ 设施数。
        item["facility_count"] = len(FACILITY_BY_NODE.get(node["id"], []))
        # ↓ 追加。
        nodes.append(item)
    # ↓ 边列表：附带代价预估（以轮椅画像展示，前端不必计算）。
    edges = []
    # ↓ 逐条。
    for edge in EDGES:
        # ↓ 复制。
        item = dict(edge)
        # ↓ 轮椅代价（仅作展示；真实路由按画像重算）。
        item["wheelchair_cost"] = _edge_cost(edge, "wheelchair")["cost"]
        # ↓ 低视力代价。
        item["low_vision_cost"] = _edge_cost(edge, "low_vision")["cost"]
        # ↓ 轮椅是否可通行。
        item["wheelchair_open"] = not _edge_cost(edge, "wheelchair")["blocked"]
        # ↓ 追加。
        edges.append(item)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "city_en": MAP_DATA.get("city_en", "City"),
        "city_zh": MAP_DATA.get("city_zh", "城市"),
        "scale_m": SCALE_M,
        "origin": {"lat": ORIGIN_LAT, "lng": ORIGIN_LNG},
        "nodes": nodes,
        "edges": edges,
        "facility_types": FACILITY_DATA.get("types", []),
        "obstacle_classes": LABEL_DATA.get("classes", []),
        "profiles": [{"key": key, "label": PROFILE_LABELS[key]} for key in PROFILE_LABELS],
        "model_ready": MODEL_READY,
    })


@bp.get("/facilities")
@login_required
def get_facilities():
    """查询无障碍设施：支持类型过滤、关键词搜索与“离某节点最近”排序。"""
    # ↓ 类型过滤。
    ftype = str(request.args.get("type", "")).strip()
    # ↓ 关键词。
    keyword = str(request.args.get("q", "")).strip().lower()
    # ↓ 参考节点。
    near = str(request.args.get("near", "")).strip()
    # ↓ 参考节点坐标。
    base = NODES.get(near)
    # ↓ 结果。
    items = []
    # ↓ 遍历设施。
    for item in FACILITY_DATA.get("items", []):
        # ↓ 类型过滤。
        if ftype and ftype != "all" and item.get("type") != ftype:
            # ↓ 跳过。
            continue
        # ↓ 节点信息。
        node = NODES.get(item.get("node_id"), {})
        # ↓ 搜索文本：名称、详情、节点名。
        haystack = " ".join([
            item.get("name_en", ""), item.get("name_zh", ""),
            item.get("detail_en", ""), item.get("detail_zh", ""),
            node.get("name_en", ""), node.get("name_zh", ""),
        ]).lower()
        # ↓ 关键词不匹配则跳过。
        if keyword and keyword not in haystack:
            # ↓ 跳过。
            continue
        # ↓ 复制设施。
        payload = dict(item)
        # ↓ 类型双语。
        payload["type_label"] = FACILITY_TYPES.get(item.get("type"), {"en": item.get("type"), "zh": item.get("type")})
        # ↓ 节点名称与坐标。
        payload["node_name_en"] = node.get("name_en", item.get("node_id", ""))
        # ↓ 中文。
        payload["node_name_zh"] = node.get("name_zh", item.get("node_id", ""))
        # ↓ 坐标。
        payload["x"] = node.get("x", 0)
        # ↓ 纵向。
        payload["y"] = node.get("y", 0)
        # ↓ 距离参考节点的直线距离。
        if base and node:
            # ↓ 欧氏距离 × 比例。
            payload["distance_m"] = round(math.hypot(node["x"] - base["x"], node["y"] - base["y"]) * SCALE_M)
        else:
            # ↓ 没有参考节点则为 None。
            payload["distance_m"] = None
        # ↓ 追加。
        items.append(payload)
    # ↓ 有参考节点时按距离排序。
    if base:
        # ↓ None 视为无穷远。
        items.sort(key=lambda row: (row["distance_m"] is None, row["distance_m"] or 0))
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "count": len(items), "types": FACILITY_DATA.get("types", [])})


@bp.get("/samples")
@login_required
def get_samples():
    """返回示例路线与全部节点，方便一键体验。"""
    # ↓ 节点选项。
    nodes = [_node_payload(node_id) for node_id in NODES]
    # ↓ 返回。
    return jsonify({"ok": True, "routes": SAMPLE_ROUTES, "nodes": nodes, "profiles": PROFILE_LABELS})


@bp.get("/sample-photo")
@login_required
def sample_photo():
    """返回训练脚本生成的示例街景照片，供前端“试用示例”按钮上传检测。"""
    # ↓ 示例路径。
    path = os.path.join(config.MODEL_DIR, "sample_street.png")
    # ↓ 不存在返回 404。
    if not os.path.isfile(path):
        # ↓ 返回。
        return jsonify({"ok": False, "error": "missing", "message": "Sample photo is not bundled."}), 404
    # ↓ 以图片附件返回。
    return send_file(path, mimetype="image/png")


# ------------------------------ 接口：障碍检测 ------------------------------

@bp.post("/detect")
@login_required
def detect_obstacle():
    """检测上传照片中的障碍类别，返回概率、风险等级、建议与知识库依据。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 存储名。
    stored = str(data.get("stored_name", "")).strip()
    # ↓ 安全检查：只允许纯文件名，拒绝路径分隔符与隐藏文件。
    if not stored or stored != os.path.basename(stored) or stored.startswith(".") or "/" in stored or "\\" in stored:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "bad_name", "message": "Invalid stored file name."}), 400
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, stored)
    # ↓ 文件不存在。
    if not os.path.isfile(path):
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Uploaded image was not found."}), 404
    # ↓ 延迟导入 Pillow，避免无图像请求时加载。
    from PIL import Image
    # ↓ 打开图像；verify 后再重新打开，因为 verify 会消耗文件句柄。
    try:
        # ↓ 第一次打开用于校验。
        with Image.open(path) as probe:
            # ↓ 校验文件完整性。
            probe.verify()
        # ↓ 重新打开用于推理。
        img = Image.open(path)
        # ↓ 统一转 RGB，兼容 PNG 透明通道与灰度图。
        img = img.convert("RGB")
    except Exception:
        # ↓ 非法图片。
        return jsonify({"ok": False, "error": "bad_image", "message": "The file is not a readable image."}), 400
    # ↓ 推理。
    label, probs = _predict(img)
    # ↓ 置信度。
    confidence = float(probs.get(label, 0.0))
    # ↓ 类别信息。
    info = LABEL_MAP.get(label, {"key": label, "label_en": label, "label_zh": label,
                                 "severity": "unknown", "severity_score": 0,
                                 "advice_en": "", "advice_zh": "", "color": "#64748b"})
    # ↓ 概率列表（降序）。
    prob_list = [{
        "key": key,
        "label_en": LABEL_MAP.get(key, {}).get("label_en", key),
        "label_zh": LABEL_MAP.get(key, {}).get("label_zh", key),
        "prob": round(float(probs.get(key, 0.0)), 4),
    } for key in sorted(probs, key=probs.get, reverse=True)]
    # ↓ 离线知识库检索：用类别与“accessibility”召回安全建议。
    hits = BRAIN.retrieve(label + " accessibility safety", k=2) if BRAIN.ready else []
    # ↓ 知识依据。
    evidence = [{"text": hit["text"][:400], "score": hit["score"]} for hit in hits]
    # ↓ 是否为风险类别。
    hazard = int(info.get("severity_score", 0)) >= 1
    # ↓ 告警 ID 占位。
    alert_id = 0
    # ↓ 有风险时写入告警表，供统计与历史查看。
    if hazard:
        # ↓ 近似坐标：检测照片没有定位信息，使用地图中心。
        lat = ORIGIN_LAT + (50 - 35) * 0.0001
        # ↓ 经度。
        lng = ORIGIN_LNG + (35 - 40) * 0.0001
        # ↓ 插入。
        alert_id = db.execute(
            "INSERT INTO nav_alerts(user_id, kind, label, node_id, note, lat, lng, active, created_at) VALUES(?,?,?,?,?,?,?,1,?)",
            (g.user["id"], "obstacle", label, "", "Photo detection confidence %.2f" % confidence, lat, lng,
             db.now_iso()),
        )
    # ↓ 审计。
    db.write_audit("access_nav.detect", "label=%s confidence=%.3f hazard=%s" % (label, confidence, hazard))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "stored_name": stored,
        "label": label,
        "label_info": info,
        "confidence": round(confidence, 4),
        "probabilities": prob_list,
        "hazard": hazard,
        "advice_en": info.get("advice_en", ""),
        "advice_zh": info.get("advice_zh", ""),
        "evidence": evidence,
        "alert_id": alert_id,
        "model_ready": MODEL_READY,
        "image_url": "/api/files/" + stored,
    })


# ------------------------------ 接口：路线规划 ------------------------------

@bp.post("/route")
@login_required
def create_route():
    """规划无障碍路线并保存历史记录。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 起点。
    start = str(data.get("start", "")).strip()
    # ↓ 终点。
    goal = str(data.get("goal", "")).strip()
    # ↓ 画像。
    profile = str(data.get("profile", "wheelchair")).strip()
    # ↓ 未知画像回退。
    if profile not in PROFILES:
        # ↓ 回退。
        profile = "wheelchair"
    # ↓ 必填校验。
    if not start or not goal:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Start and goal are required."}), 400
    # ↓ 规划。
    result = plan_route(start, goal, profile)
    # ↓ 规划失败。
    if not result.get("ok"):
        # ↓ 节点错误返回 400，无路可走返回 409。
        status = 400 if result.get("error") == "bad_node" else 409
        # ↓ 返回。
        return jsonify(result), status
    # ↓ 保存路线。
    route_id = db.execute(
        "INSERT INTO nav_routes(user_id, start_node, goal_node, profile, distance, minutes, cost, visited, detail_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], start, goal, profile, result["distance"], result["minutes"], result["cost"], result["visited"],
         json.dumps(result, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 把 ID 写回结果。
    result["route_id"] = route_id
    # ↓ 审计。
    db.write_audit("access_nav.route",
                   "route=%d %s->%s profile=%s distance=%.1f" % (route_id, start, goal, profile, result["distance"]))
    # ↓ 返回。
    return jsonify(result)


@bp.get("/routes")
@login_required
def list_routes():
    """列出当前用户的路线历史；管理员可用 all=1 查看全部。"""
    # ↓ 管理员开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部。
        rows = db.query("SELECT * FROM nav_routes ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 仅本人。
        rows = db.query("SELECT * FROM nav_routes WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 序列化。
    return jsonify({"ok": True, "items": [_route_row_payload(row) for row in rows]})


@bp.get("/routes/<int:route_id>")
@login_required
def get_route(route_id: int):
    """返回单条路线的完整步骤、风险与地图路径。"""
    # ↓ 读取并校验归属。
    row = _owned_route(route_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Route not found."}), 404
    # ↓ 解析详情。
    try:
        # ↓ JSON。
        detail = json.loads(row["detail_json"] or "{}")
    except Exception:
        # ↓ 失败用空对象。
        detail = {}
    # ↓ 返回。
    return jsonify({"ok": True, "route": _route_row_payload(row), "detail": detail})


@bp.delete("/routes/<int:route_id>")
@login_required
def delete_route(route_id: int):
    """删除自己的路线记录。"""
    # ↓ 校验归属。
    row = _owned_route(route_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Route not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM nav_routes WHERE id = ?", (route_id,))
    # ↓ 审计。
    db.write_audit("access_nav.route_delete", "route=%d" % route_id)
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 接口：紧急分享 / 告警 ------------------------------

@bp.post("/alerts")
@login_required
def create_alert():
    """分享紧急位置：记录节点、备注并生成中英文可朗读的分享文本。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 类型：emergency 或 obstacle。
    kind = "emergency" if data.get("kind") == "emergency" else "obstacle"
    # ↓ 节点。
    node_id = str(data.get("node_id", "")).strip()
    # ↓ 备注。
    note = str(data.get("note", "")).strip()[:400]
    # ↓ 障碍类别（可选）。
    label = str(data.get("label", "")).strip()[:40]
    # ↓ 紧急分享必须有有效节点。
    if kind == "emergency" and node_id not in NODES:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_node", "message": "Choose a valid landmark node."}), 400
    # ↓ 节点信息。
    node = NODES.get(node_id, {})
    # ↓ 近似纬度：y 向下，因此用 50 - y 表示向北。
    lat = ORIGIN_LAT + (50.0 - float(node.get("y", 35))) * 0.0001 if node else 0.0
    # ↓ 近似经度。
    lng = ORIGIN_LNG + (float(node.get("x", 40)) - 40.0) * 0.0001 if node else 0.0
    # ↓ 最近设施（仅为紧急分享提供有用信息）。
    nearest = None
    # ↓ 有节点时计算。
    if node:
        # ↓ 候选。
        best = None
        # ↓ 遍历设施。
        for item in FACILITY_DATA.get("items", []):
            # ↓ 设施节点。
            other = NODES.get(item.get("node_id"), {})
            # ↓ 缺失跳过。
            if not other:
                # ↓ 继续。
                continue
            # ↓ 距离。
            dist = math.hypot(other["x"] - node["x"], other["y"] - node["y"])
            # ↓ 更近则替换。
            if best is None or dist < best[0]:
                # ↓ 记录。
                best = (dist, item)
        # ↓ 保存最近设施。
        nearest = best[1] if best else None
    # ↓ 插入告警。
    alert_id = db.execute(
        "INSERT INTO nav_alerts(user_id, kind, label, node_id, note, lat, lng, active, created_at) VALUES(?,?,?,?,?,?,?,1,?)",
        (g.user["id"], kind, label, node_id, note, lat, lng, db.now_iso()),
    )
    # ↓ 时间戳。
    stamp = db.now_iso()
    # ↓ 分享文案（英文）。
    share_en = "Emergency location share from AccessNav. Landmark: %s. Grid: %s-%s. Nearest facility: %s. Time: %s. Note: %s" % (
        node.get("name_en", "unknown"), int(node.get("x", 0)), int(node.get("y", 0)),
        nearest["name_en"] if nearest else "none nearby", stamp, note or "none")
    # ↓ 分享文案（中文）。
    share_zh = "来自 AccessNav 的紧急位置分享。地标：%s。网格：%s-%s。最近设施：%s。时间：%s。备注：%s" % (
        node.get("name_zh", "未知"), int(node.get("x", 0)), int(node.get("y", 0)),
        nearest["name_zh"] if nearest else "附近无", stamp, note or "无")
    # ↓ 审计。
    db.write_audit("access_nav.alert", "kind=%s node=%s" % (kind, node_id))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "alert": {
            "id": alert_id,
            "kind": kind,
            "label": label,
            "node_id": node_id,
            "node_name_en": node.get("name_en", ""),
            "node_name_zh": node.get("name_zh", ""),
            "note": note,
            "lat": round(lat, 5),
            "lng": round(lng, 5),
            "created_at": stamp,
        },
        "nearest_facility": nearest,
        "share_en": share_en,
        "share_zh": share_zh,
    })


@bp.get("/alerts")
@login_required
def list_alerts():
    """列出障碍上报与紧急分享记录。"""
    # ↓ 管理员开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部。
        rows = db.query("SELECT * FROM nav_alerts ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 本人。
        rows = db.query("SELECT * FROM nav_alerts WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 序列化。
    return jsonify({"ok": True, "items": [_alert_payload(row) for row in rows]})


@bp.delete("/alerts/<int:alert_id>")
@login_required
def delete_alert(alert_id: int):
    """删除自己的告警/分享记录。"""
    # ↓ 校验归属。
    row = _owned_alert(alert_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Alert not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM nav_alerts WHERE id = ?", (alert_id,))
    # ↓ 审计。
    db.write_audit("access_nav.alert_delete", "alert=%d" % alert_id)
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 接口：统计 / 模型 / 管理 ------------------------------

@bp.get("/stats")
@login_required
def get_stats():
    """个人统计：路线数量、总距离、画像分布、障碍分布与模型指标。"""
    # ↓ 路线总数。
    total_routes = db.query("SELECT COUNT(*) AS c FROM nav_routes WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 总距离与总时间。
    totals = db.query(
        "SELECT COALESCE(SUM(distance),0) AS d, COALESCE(SUM(minutes),0) AS m FROM nav_routes WHERE user_id = ?",
        (g.user["id"],), one=True)
    # ↓ 画像分布。
    by_profile = db.query(
        "SELECT profile, COUNT(*) AS c FROM nav_routes WHERE user_id = ? GROUP BY profile ORDER BY c DESC",
        (g.user["id"],))
    # ↓ 障碍分布（仅统计障碍类告警）。
    by_obstacle = db.query(
        "SELECT label, COUNT(*) AS c FROM nav_alerts WHERE user_id = ? AND kind = 'obstacle' GROUP BY label ORDER BY c DESC",
        (g.user["id"],))
    # ↓ 紧急分享次数。
    emergencies = \
        db.query("SELECT COUNT(*) AS c FROM nav_alerts WHERE user_id = ? AND kind = 'emergency'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 最近路线。
    latest = db.query("SELECT * FROM nav_routes WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],), one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "routes": int(total_routes),
        "distance_m": round(float(totals["d"] or 0), 1),
        "minutes": round(float(totals["m"] or 0), 1),
        "emergencies": int(emergencies),
        "by_profile": [{"profile": row["profile"],
                        "label": PROFILE_LABELS.get(row["profile"], {"en": row["profile"], "zh": row["profile"]}),
                        "count": row["c"]} for row in by_profile],
        "by_obstacle": [{"label": row["label"], "label_info": LABEL_MAP.get(row["label"], {}), "count": row["c"]} for
                        row in by_obstacle],
        "latest": _route_row_payload(latest) if latest else None,
        "model": {
            "ready": MODEL_READY,
            "accuracy": float(MODEL_META.get("accuracy", 0.0)),
            "classes": len(CLASSES),
            "samples": int(MODEL_META.get("samples", 0)),
        },
    })


@bp.get("/model")
@login_required
def get_model():
    """模型卡片：CNN 结构、指标、混淆矩阵、PCA 基线与代价权重。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "model": MODEL_META,
        "ready": MODEL_READY,
        "classes": LABEL_DATA.get("classes", []),
        "cost": {
            "profiles": PROFILES,
            "fits": COST_DATA.get("fits", {}),
            "feature_names": COST_DATA.get("feature_names", []),
            "table": COST_DATA.get("table", {}),
            "formula": COST_DATA.get("formula", ""),
        },
        "corpus": {"documents": len(BRAIN.corpus) if BRAIN else 0},
        "map": {"nodes": len(NODES), "edges": len(EDGES), "facilities": len(FACILITY_DATA.get("items", []))},
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的路线、障碍与紧急分享概况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 返回 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 路线总数。
    total_routes = db.query("SELECT COUNT(*) AS c FROM nav_routes", one=True)["c"]
    # ↓ 告警总数。
    total_alerts = db.query("SELECT COUNT(*) AS c FROM nav_alerts", one=True)["c"]
    # ↓ 活跃用户数。
    active_users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM nav_routes", one=True)["c"]
    # ↓ 用户排行。
    by_user = db.query(
        "SELECT u.username, COUNT(r.id) AS routes, COALESCE(SUM(r.distance),0) AS distance "
        "FROM users u LEFT JOIN nav_routes r ON r.user_id = u.id GROUP BY u.id ORDER BY routes DESC LIMIT 20"
    )
    # ↓ 障碍分布。
    by_obstacle = db.query(
        "SELECT label, COUNT(*) AS c FROM nav_alerts WHERE kind='obstacle' GROUP BY label ORDER BY c DESC")
    # ↓ 最近路线。
    recent = db.query(
        "SELECT r.id, r.start_node, r.goal_node, r.profile, r.distance, r.minutes, r.created_at, u.username "
        "FROM nav_routes r JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 20"
    )
    # ↓ 最近告警。
    recent_alerts = db.query("SELECT * FROM nav_alerts ORDER BY id DESC LIMIT 10")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total_routes": int(total_routes),
        "total_alerts": int(total_alerts),
        "active_users": int(active_users),
        "by_user": by_user,
        "by_obstacle": [{"label": row["label"], "label_info": LABEL_MAP.get(row["label"], {}), "count": row["c"]} for
                        row in by_obstacle],
        "recent_routes": [dict(row, start_name_en=NODES.get(row["start_node"], {}).get("name_en", ""),
                               start_name_zh=NODES.get(row["start_node"], {}).get("name_zh", ""),
                               goal_name_en=NODES.get(row["goal_node"], {}).get("name_en", ""),
                               goal_name_zh=NODES.get(row["goal_node"], {}).get("name_zh", "")) for row in recent],
        "recent_alerts": [_alert_payload(row) for row in recent_alerts],
    })


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
