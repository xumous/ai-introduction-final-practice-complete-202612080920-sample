# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须使用 UTF-8。
"""
domain.py —— 智能家居中央控制大脑的业务后端。

核心链路：
1. 自然语言指令 → 意图分类（逻辑回归）→ 槽位填充（房间/设备/数值）→ 动作列表；
2. 动作列表经过设备知识图谱与规则引擎扩展（电视联动音箱、主灯调暗、热水器联动排风）；
3. 冲突检测读取真实传感器状态（开窗 + 空调、开窗 + 净化器、峰时功率超限、烟雾报警）；
4. 动作写入 SQLite 设备状态表并记录场景运行、活动日志与审计；
5. 能源页读取 energy_profile，对比基线曲线、当前状态估算与 Q-Learning 策略曲线。

所有接口位于 /api/domain/home 下，除 /health 外都需要登录。
自定义场景严格按 user_id 做归属校验；内置场景只读。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 设备状态、场景动作、冲突列表都以 JSON 存库。
import os  # ↑ 读取 data_seed 与 models 下的文件。
from datetime import datetime  # ↑ 取本地小时，用于峰时电价冲突检测。

import numpy as np  # ↑ 逻辑回归推理：一次矩阵乘法 + softmax。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径、数据层、离线语言模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import homebrain  # ↑ 意图/槽位/规则/能源算法（与训练脚本共用）。
from .core import ml  # ↑ 复用 softmax 的数值稳定实现。


# ============================================================================
# 一、只读资源加载（模块导入时执行一次）
# ============================================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回默认值（模型缺失会降级为规则）。
        return default


# ↓ 设备与房间知识库。
DEVICES_DATA = _load_json(os.path.join(config.SEED_DIR, "devices.json"),
                          {"rooms": [], "devices": [], "dependencies": []})
# ↓ 内置场景与规则说明。
SCENES_DATA = _load_json(os.path.join(config.SEED_DIR, "scenes.json"), {"scenes": [], "rules": []})
# ↓ 意图定义与槽位同义词表。
INTENTS_DATA = _load_json(os.path.join(config.SEED_DIR, "intents.json"), {"intents": [], "slots": {}})
# ↓ 能源画像（电价、温度、占用、基线曲线、设备日耗电）。
ENERGY_PROFILE = _load_json(os.path.join(config.SEED_DIR, "energy_profile.json"), {})
# ↓ 训练好的意图模型。
INTENT_MODEL = _load_json(os.path.join(config.MODEL_DIR, "intent_home.json"), {})
# ↓ 训练好的 Q 策略。
Q_MODEL = _load_json(os.path.join(config.MODEL_DIR, "q_policy.json"), {})
# ↓ 训练汇总元数据（可选，用于方法页展示）。
HOME_META = _load_json(os.path.join(config.MODEL_DIR, "home_meta.json"), {})

# ↓ 设备 id → 设备定义。
DEVICE_MAP = {d["id"]: d for d in DEVICES_DATA.get("devices", [])}
# ↓ 房间 id → 房间定义。
ROOM_MAP = {r["id"]: r for r in DEVICES_DATA.get("rooms", [])}
# ↓ 意图 id → 意图定义。
INTENT_MAP = {i["id"]: i for i in INTENTS_DATA.get("intents", [])}
# ↓ 场景 id → 场景定义。
SCENE_MAP = {s["id"]: s for s in SCENES_DATA.get("scenes", [])}
# ↓ 规则 id → 规则说明。
RULE_MAP = {r["id"]: r for r in SCENES_DATA.get("rules", [])}
# ↓ 槽位同义词。
SLOT_LEXICON = INTENTS_DATA.get("slots", {})
# ↓ 知识图谱与可视化数据。
KG, GRAPH = homebrain.build_graph(DEVICES_DATA)
# ↓ 离线语料库：未知指令时给出可解释的提示，而不是沉默。
BRAIN = llm.get_engine("smart_home", ["corpus.json"])
# ↓ 业务蓝图。
bp = Blueprint("smart_home", __name__, url_prefix="/api/domain/home")

# ↓ 意图中文/英文标签：优先使用模型文件，退化为 intents.json。
INTENT_LABELS = INTENT_MODEL.get("labels") or {
    i["id"]: {"en": i.get("label_en", i["id"]), "zh": i.get("label_zh", i["id"])} for i in
    INTENTS_DATA.get("intents", [])}
# ↓ 未知意图标签。
UNKNOWN_LABEL = {"en": "Unknown command", "zh": "未识别指令"}


# ============================================================================
# 二、意图分类器（运行时推理）
# ============================================================================

class IntentPredictor:
    """逻辑回归推理器：词表 → 0/1 特征 → 权重矩阵 → softmax。

    为什么不用加载训练类：模型文件是纯 JSON，推理只需要 NumPy，
    EXE 启动时不必反序列化 Python 对象，也不会因为 NumPy 版本差异失败。
    """

    def __init__(self, payload: dict):
        # ↓ 词表顺序必须与训练时完全一致。
        self.vocabulary = list(payload.get("vocabulary", []))
        # ↓ 类别顺序。
        self.classes = list(payload.get("classes", []))
        # ↓ 权重矩阵：形状 (n_features, n_classes)。
        weights = payload.get("weights") or []
        # ↓ 转 NumPy；空模型时保持 None。
        self.weights = np.asarray(weights, dtype=np.float64) if weights else None
        # ↓ 偏置向量。
        bias = payload.get("bias") or []
        # ↓ 转 NumPy。
        self.bias = np.asarray(bias, dtype=np.float64) if bias else None
        # ↓ 训练准确率，供管理端/方法页展示。
        self.accuracy = float(payload.get("accuracy", 0.0))
        # ↓ 宏观 F1。
        self.macro_f1 = float(payload.get("macro_f1", 0.0))
        # ↓ MLP 对比准确率。
        self.mlp_accuracy = float(payload.get("mlp_accuracy", 0.0))
        # ↓ 训练样本数。
        self.samples = int(payload.get("samples", 0))

    @property
    def ready(self) -> bool:
        """模型是否可用（文件存在且维度一致）。"""
        # ↓ 三个条件都满足才算就绪。
        return bool(self.vocabulary and self.classes and self.weights is not None and self.bias is not None)

    def predict_proba(self, text: str) -> dict[str, float]:
        """返回每个意图的概率；模型缺失时返回空字典。"""
        # ↓ 模型缺失直接返回。
        if not self.ready:
            # ↓ 空结果。
            return {}
        # ↓ 特征向量（1 × n_features）。
        x = np.asarray([homebrain.featurize(text, self.vocabulary)], dtype=np.float64)
        # ↓ 线性得分（1 × n_classes）。
        z = x @ self.weights + self.bias
        # ↓ softmax 得到概率。
        probs = ml.softmax(z)[0]
        # ↓ 类别与概率配对。
        return {label: float(probs[i]) for i, label in enumerate(self.classes)}

    def predict(self, text: str) -> tuple[str | None, float]:
        """返回概率最大的意图与置信度。"""
        # ↓ 概率。
        probs = self.predict_proba(text)
        # ↓ 空模型。
        if not probs:
            # ↓ 无结果。
            return None, 0.0
        # ↓ 最大概率意图。
        label = max(probs, key=probs.get)
        # ↓ 返回。
        return label, float(probs[label])


# ↓ 模块级推理器。
PREDICTOR = IntentPredictor(INTENT_MODEL)


def _top_probabilities(probs: dict[str, float], limit: int = 5) -> list[dict]:
    """把概率字典转成前端可展示的 Top-N 列表。"""
    # ↓ 排序取前 N。
    ordered = sorted(probs.items(), key=lambda pair: pair[1], reverse=True)[:limit]
    # ↓ 组装。
    return [{
        "intent": label,
        "label": INTENT_LABELS.get(label, {"en": label, "zh": label}),
        "probability": round(float(prob), 4),
    } for label, prob in ordered]


def parse_command(text: str) -> dict:
    """完整解析一句指令：意图 + 置信度 + 槽位 + 语言。

    模型置信度低时用关键词规则兜底；两者都没有命中则返回 unknown。
    这样即使模型文件被删除，系统仍然能执行“开灯/关空调/看电影”等常见指令。
    """
    # ↓ 标准化文本。
    low = homebrain.normalize(text)
    # ↓ 槽位。
    slots = homebrain.extract_slots(text, SLOT_LEXICON)
    # ↓ 模型概率。
    probs = PREDICTOR.predict_proba(text)
    # ↓ 模型预测。
    if probs:
        # ↓ 最大概率。
        intent_id = max(probs, key=probs.get)
        # ↓ 置信度。
        confidence = float(probs[intent_id])
        # ↓ 来源。
        source = "model"
    # ↓ 模型缺失。
    else:
        # ↓ 空意图。
        intent_id = None
        # ↓ 零置信度。
        confidence = 0.0
        # ↓ 来源。
        source = "rule"
    # ↓ 关键词规则。
    rule_id, rule_score = homebrain.rule_intent(text, INTENTS_DATA)
    # ↓ 模型置信度不足时采用规则结果；规则分更高也允许覆盖。
    if rule_id and (not probs or confidence < max(0.55, rule_score) or rule_score > confidence + 0.20):
        # ↓ 规则与模型一致：只提升置信度，不改变意图。
        if rule_id == intent_id:
            # ↓ 用规则分补齐低置信度（例如“关灯”只有 0.27）。
            confidence = max(confidence, rule_score)
            # ↓ 有模型参与时标记为融合。
            if probs:
                # ↓ 来源。
                source = "model+rule"
        # ↓ 规则与模型不同：采用规则意图。
        else:
            # ↓ 采用规则意图。
            intent_id = rule_id
            # ↓ 置信度取较高值。
            confidence = max(confidence, rule_score)
            # ↓ 来源。
            source = "rule" if not probs else "model+rule"
    # ↓ 仍然没有意图或置信度过低。
    if not intent_id or confidence < 0.35:
        # ↓ 未知。
        intent_id = "unknown"
        # ↓ 置信度。
        confidence = max(confidence, 0.30)
        # ↓ 来源。
        source = "fallback"
    # ↓ 语言判断。
    language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en"
    # ↓ 返回解析结果。
    return {
        "intent": intent_id,
        "label": INTENT_LABELS.get(intent_id, UNKNOWN_LABEL),
        "confidence": round(confidence, 4),
        "probabilities": _top_probabilities(probs, 5),
        "slots": slots,
        "source": source,
        "language": language,
    }


# ============================================================================
# 三、数据库表结构、种子数据与状态辅助函数
# ============================================================================

SCHEMA = """
         -- ↓ 设备状态表：按用户隔离，每个用户拥有自己的“家”。
         CREATE TABLE IF NOT EXISTS sh_device_state
         (
             user_id
             INTEGER
             NOT
             NULL, -- 所属用户
             device_id
             TEXT
             NOT
             NULL, -- 设备 id（来自 devices.json）
             state_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}', -- 设备状态 JSON
             online
             INTEGER
             NOT
             NULL
             DEFAULT
             1,    -- 是否在线
             updated_at
             TEXT
             NOT
             NULL, -- 最后更新时间
             PRIMARY
             KEY
         (
             user_id,
             device_id
         ) -- 复合主键，天然幂等
             );
-- ↓ 场景/指令运行记录：既记录场景，也记录单设备指令（scene_id 以 intent: 开头）。
         CREATE TABLE IF NOT EXISTS sh_scene_runs
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL,          -- 执行者
             scene_id
             TEXT
             NOT
             NULL,          -- 场景 id 或 intent:<意图>
             scene_name_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文名称
             scene_name_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文名称
             trigger
             TEXT
             NOT
             NULL
             DEFAULT
             'manual',      -- manual / command
             command
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原始指令
             actions_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 实际动作
             conflicts_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 冲突列表
             action_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 动作数量（统计用）
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'applied',     -- applied / blocked / noop
             created_at
             TEXT
             NOT
             NULL           -- 时间
         );
-- ↓ 活动日志：控制中心右侧的实时反馈流。
         CREATE TABLE IF NOT EXISTS sh_activity
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             kind
             TEXT
             NOT
             NULL,          -- command / scene / device / conflict / system
             message_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文消息
             message_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文消息
             detail
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 附加细节
             created_at
             TEXT
             NOT
             NULL           -- 时间
         );
-- ↓ 自定义场景：内置场景只读，这里是用户创建的。
         CREATE TABLE IF NOT EXISTS sh_custom_scenes
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL,          -- 拥有者（归属校验）
             name_en
             TEXT
             NOT
             NULL,          -- 英文名
             name_zh
             TEXT
             NOT
             NULL,          -- 中文名
             icon
             TEXT
             NOT
             NULL
             DEFAULT
             'spark',       -- 图标
             actions_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 动作列表
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 更新时间
         );
-- ↓ 运行记录按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_sh_runs_user ON sh_scene_runs(user_id, id DESC);
-- ↓ 活动日志按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_sh_activity_user ON sh_activity(user_id, id DESC);
-- ↓ 自定义场景按用户查询。
         CREATE INDEX IF NOT EXISTS idx_sh_scenes_user ON sh_custom_scenes(user_id, id DESC); \
         """


def seed(conn) -> None:
    """创建业务表、初始化设备状态、写入演示活动与一条示例自定义场景（幂等）。"""
    # ↓ 建表与索引。
    conn.executescript(SCHEMA)
    # ↓ 把所有用户的所有设备初始化为 devices.json 中的默认状态。
    users = [dict(row) for row in conn.execute("SELECT id, username FROM users").fetchall()]
    # ↓ 遍历用户。
    for user in users:
        # ↓ 遍历设备。
        for device in DEVICES_DATA.get("devices", []):
            # ↓ INSERT OR IGNORE：已存在的状态绝不覆盖。
            conn.execute(
                "INSERT OR IGNORE INTO sh_device_state(user_id, device_id, state_json, online, updated_at) VALUES(?,?,?,1,?)",
                (user["id"], device["id"], json.dumps(device.get("state", {}), ensure_ascii=False), db.now_iso()),
            )
    # ↓ 活动日志为空时写入演示记录。
    if conn.execute("SELECT COUNT(*) FROM sh_activity").fetchone()[0] == 0:
        # ↓ 找到 demo 用户。
        demo = next((u for u in users if u["username"] == "demo"), None)
        # ↓ 存在才写。
        if demo:
            # ↓ 演示活动列表。
            rows = [
                ("system", "Smart Home Brain is ready. Try “I want to watch a movie”.",
                 "智能家居大脑已就绪，试试输入“我要看电影了”。", "boot"),
                ("scene", "Movie night was applied: lights dimmed, curtain closed, TV and speaker on.",
                 "观影模式已执行：灯光调暗、窗帘关闭、电视与音箱打开。", "scene=movie"),
                ("device", "Air purifier turned on in the living room.", "客厅空气净化器已开启。", "device=lr_purifier"),
            ]
            # ↓ 逐条插入。
            for kind, en, zh, detail in rows:
                # ↓ 插入。
                conn.execute(
                    "INSERT INTO sh_activity(user_id, kind, message_en, message_zh, detail, created_at) VALUES(?,?,?,?,?,?)",
                    (demo["id"], kind, en, zh, detail, db.now_iso()),
                )
    # ↓ 自定义场景为空时给 demo 用户创建一条示例。
    if conn.execute("SELECT COUNT(*) FROM sh_custom_scenes").fetchone()[0] == 0:
        # ↓ demo 用户。
        demo = next((u for u in users if u["username"] == "demo"), None)
        # ↓ 存在才写。
        if demo:
            # ↓ 示例动作：书房阅读氛围。
            actions = [
                {"device": "st_light_main", "set": {"power": "on", "brightness": 70, "color_temp": 4000}},
                {"device": "st_desk_lamp", "set": {"power": "on", "brightness": 65, "color_temp": 4500}},
                {"device": "st_curtain", "set": {"position": 100}},
                {"device": "lr_speaker", "set": {"power": "on", "volume": 22}},
                {"device": "st_ac", "set": {"power": "on", "temperature": 25, "mode": "cool", "fan": "low"}},
            ]
            # ↓ 插入示例场景。
            conn.execute(
                "INSERT INTO sh_custom_scenes(user_id, name_en, name_zh, icon, actions_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                (demo["id"], "Reading time", "阅读时光", "book", json.dumps(actions, ensure_ascii=False), db.now_iso(),
                 db.now_iso()),
            )


def _ensure_states(user_id: int) -> None:
    """确保当前用户拥有全部设备的状态行（新用户第一次访问时自动补齐）。"""
    # ↓ 已存在的设备 id。
    existing = {row["device_id"] for row in
                db.query("SELECT device_id FROM sh_device_state WHERE user_id = ?", (user_id,))}
    # ↓ 逐个设备补齐。
    for device in DEVICES_DATA.get("devices", []):
        # ↓ 已存在则跳过。
        if device["id"] in existing:
            # ↓ 继续。
            continue
        # ↓ 插入默认状态。
        db.execute(
            "INSERT OR IGNORE INTO sh_device_state(user_id, device_id, state_json, online, updated_at) VALUES(?,?,?,1,?)",
            (user_id, device["id"], json.dumps(device.get("state", {}), ensure_ascii=False), db.now_iso()),
        )


def _load_states(user_id: int) -> dict[str, dict]:
    """读取用户全部设备状态，返回 {device_id: state}。"""
    # ↓ 查询。
    rows = db.query("SELECT device_id, state_json, online, updated_at FROM sh_device_state WHERE user_id = ?",
                    (user_id,))
    # ↓ 结果。
    states: dict[str, dict] = {}
    # ↓ 逐行解析。
    for row in rows:
        # ↓ 解析 JSON。
        try:
            # ↓ 状态。
            state = json.loads(row["state_json"] or "{}")
        except Exception:
            # ↓ 损坏时用空字典。
            state = {}
        # ↓ 附带在线标记，前端可以显示离线状态。
        state["_online"] = bool(row["online"])
        # ↓ 附带更新时间。
        state["_updated_at"] = row["updated_at"]
        # ↓ 写入。
        states[row["device_id"]] = state
    # ↓ 返回。
    return states


def _log_activity(user_id: int, kind: str, message_en: str, message_zh: str, detail: str = "") -> int:
    """写入活动日志，返回新行 id。"""
    # ↓ 插入。
    return db.execute(
        "INSERT INTO sh_activity(user_id, kind, message_en, message_zh, detail, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, kind, message_en[:400], message_zh[:400], detail[:500], db.now_iso()),
    )


def _record_run(user_id: int, scene_id: str, name_en: str, name_zh: str, trigger: str, command: str, actions: list,
                conflicts: list, status: str) -> int:
    """写入一条场景/指令运行记录。"""
    # ↓ 插入。
    return db.execute(
        "INSERT INTO sh_scene_runs(user_id, scene_id, scene_name_en, scene_name_zh, trigger, command, actions_json, conflicts_json, action_count, status, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            scene_id[:120],
            name_en[:120],
            name_zh[:120],
            trigger,
            command[:500],
            json.dumps(actions, ensure_ascii=False),
            json.dumps(conflicts, ensure_ascii=False),
            len(actions),
            status,
            db.now_iso(),
        ),
    )


def _is_active(device: dict, state: dict) -> bool:
    """判断设备是否处于“活跃”状态（用于卡片高亮、能耗统计与状态摘要）。"""
    # ↓ 类型。
    dtype = device.get("type", "")
    # ↓ 灯/空调/电视/音箱/净化器/热水器/风扇/油烟机：看 power。
    if dtype in ("light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge"):
        # ↓ 返回。
        return state.get("power") == "on"
    # ↓ 窗帘：拉开视为活跃。
    if dtype == "curtain":
        # ↓ 位置大于 0。
        return float(state.get("position", 0)) > 0
    # ↓ 门锁：上锁视为安全活跃。
    if dtype == "door_lock":
        # ↓ 返回。
        return bool(state.get("locked", True))
    # ↓ 传感器始终在线。
    return True


def _device_watts(device: dict, state: dict) -> float:
    """估算设备当前功率（瓦），用于状态摘要与能耗卡片。"""
    # ↓ 类型。
    dtype = device.get("type", "")
    # ↓ 功率型设备。
    if dtype in ("light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge"):
        # ↓ 开启用额定功率，关闭用待机功率。
        return float(device.get("power_watt", 0)) if state.get("power") == "on" else float(
            device.get("standby_watt", 0))
    # ↓ 其它设备按待机功率。
    return float(device.get("standby_watt", 0))


def _is_power_active(device: dict, state: dict) -> bool:
    """判断设备是否正在耗电（用于“活跃设备数”与能耗统计，传感器不计入）。"""
    # ↓ 只有功率型设备才可能“正在耗电”。
    return device.get("type") in (
        "light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge") and state.get(
        "power") == "on"


def _device_payload(device: dict, state: dict) -> dict:
    """把设备定义与当前状态合并为前端卡片需要的结构。"""
    # ↓ 房间。
    room = ROOM_MAP.get(device.get("room", ""), {})
    # ↓ 活跃。
    active = _is_active(device, state)
    # ↓ 返回。
    return {
        "id": device["id"],
        "room": device.get("room", ""),
        "room_name_en": room.get("name_en", device.get("room", "")),
        "room_name_zh": room.get("name_zh", device.get("room", "")),
        "type": device.get("type", ""),
        "name_en": device.get("name_en", device["id"]),
        "name_zh": device.get("name_zh", device["id"]),
        "icon": device.get("icon", "power"),
        "capabilities": device.get("capabilities", []),
        "sensor_kind": device.get("sensor_kind", ""),
        "read_only": bool(device.get("read_only", False)),
        "simulate": bool(device.get("simulate", False)),
        "state": {k: v for k, v in state.items() if not k.startswith("_")},
        "online": bool(state.get("_online", True)),
        "active": active,
        "watts": round(_device_watts(device, state), 1),
        "updated_at": state.get("_updated_at", ""),
        "power_watt": device.get("power_watt", 0),
        "daily_kwh": device.get("daily_kwh", 0),
    }


def _status_summary(states: dict[str, dict]) -> dict:
    """生成“现在什么开着”的双语摘要。"""
    # ↓ 活跃设备对象列表。
    active: list[dict] = []
    # ↓ 总功率。
    watts = 0.0
    # ↓ 遍历设备。
    for device in DEVICES_DATA.get("devices", []):
        # ↓ 状态。
        state = states.get(device["id"], device.get("state", {}))
        # ↓ 计算功率。
        watts += _device_watts(device, state)
        # ↓ 跳过传感器。
        if device.get("type") == "sensor":
            # ↓ 继续。
            continue
        # ↓ 活跃才记录。
        if _is_active(device, state):
            # ↓ 记录设备对象，稍后按语言取名。
            active.append(device)
    # ↓ 英文名称列表（截断 8 个，避免摘要过长）。
    names_en = ", ".join(d.get("name_en", d["id"]) for d in active[:8])
    # ↓ 中文名称列表。
    names_zh = "、".join(d.get("name_zh", d["id"]) for d in active[:8])
    # ↓ 返回双语摘要。
    return {
        "en": f"{len(active)} devices are active: {names_en}. Estimated live draw is about {round(watts)} W.",
        "zh": f"当前有 {len(active)} 台设备在工作：{names_zh}。估算实时功率约 {round(watts)} W。",
        "active": len(active),
        "watts": round(watts),
    }


# ============================================================================
# 四、意图 → 动作
# ============================================================================

def _devices_of_type(dtype: str, room: str | None = None) -> list[dict]:
    """返回某类型设备；room 为 None 时不限房间。"""
    # ↓ 过滤。
    return [d for d in DEVICES_DATA.get("devices", []) if
            d.get("type") == dtype and (room is None or d.get("room") == room)]


def _target_devices(intent: dict, slots: dict) -> list[dict]:
    """根据意图目标类型与槽位房间，选出需要操作的设备列表。"""
    # ↓ 目标类型。
    dtype = intent.get("target_type")
    # ↓ 没有目标类型（场景/查询）返回空。
    if not dtype:
        # ↓ 空。
        return []
    # ↓ 门锁：全屋门锁。
    if dtype == "door_lock":
        # ↓ 返回全部门锁。
        return _devices_of_type("door_lock")
    # ↓ 房间：槽位优先，其次意图默认房间。
    room = slots.get("room") or intent.get("default_room")
    # ↓ 先按房间找。
    devices = _devices_of_type(dtype, room)
    # ↓ 房间没找到且用户没指定房间时，退化为全屋。
    if not devices and not slots.get("room"):
        # ↓ 全屋。
        devices = _devices_of_type(dtype)
    # ↓ 返回。
    return devices


def _temperature_value(slots: dict, default: int) -> int:
    """从槽位取温度，非法则用默认值。"""
    # ↓ 值。
    value = slots.get("value")
    # ↓ 单位必须是温度且在空调范围内。
    if slots.get("unit") == "temperature" and value is not None and 16 <= float(value) <= 30:
        # ↓ 四舍五入。
        return int(round(float(value)))
    # ↓ 默认。
    return int(default)


def _percent_value(slots: dict, default: int) -> int:
    """从槽位取百分比，非法则用默认值。"""
    # ↓ 值。
    value = slots.get("value")
    # ↓ 单位是百分比且在 0-100。
    if slots.get("unit") == "percent" and value is not None:
        # ↓ 裁剪。
        return int(round(max(0.0, min(100.0, float(value)))))
    # ↓ 默认。
    return int(default)


def _room_name(room_id: str, locale: str) -> str:
    """返回房间名称。"""
    # ↓ 房间。
    room = ROOM_MAP.get(room_id, {})
    # ↓ 按语言。
    return room.get("name_zh" if locale == "zh" else "name_en", room_id)


def build_actions(parsed: dict) -> dict:
    """把解析结果转换成基础动作，并生成双语反馈消息。

    返回：
        {"actions": [...], "scene": 场景 payload 或 None, "message": {en, zh},
         "not_found": bool}
    """
    # ↓ 意图 id。
    intent_id = parsed["intent"]
    # ↓ 槽位。
    slots = parsed["slots"]
    # ↓ 意图定义。
    intent = INTENT_MAP.get(intent_id, {})
    # ↓ 场景意图：直接展开场景动作。
    scene_id = intent.get("scene")
    # ↓ 是场景。
    if scene_id and scene_id in SCENE_MAP:
        # ↓ 场景定义。
        scene = SCENE_MAP[scene_id]
        # ↓ 深拷贝动作，避免规则引擎修改全局数据。
        actions = [{"device": a["device"], "set": dict(a.get("set", {})), "rule": "scene"} for a in
                   scene.get("actions", [])]
        # ↓ 场景名称。
        name_en = scene.get("name_en", scene_id)
        # ↓ 中文名。
        name_zh = scene.get("name_zh", scene_id)
        # ↓ 返回。
        return {
            "actions": actions,
            "scene": {"id": scene_id, "name_en": name_en, "name_zh": name_zh},
            "message": {"en": name_en + " is ready. " + str(len(actions)) + " device actions queued.",
                        "zh": name_zh + "已就绪，共执行 " + str(len(actions)) + " 个设备动作。"},
            "not_found": False,
        }
    # ↓ 查询/问候/未知：不产生动作。
    if intent_id in ("status_query", "greeting", "unknown"):
        # ↓ 状态摘要。
        summary = _status_summary(_load_states(g.user["id"]))
        # ↓ 问候。
        if intent_id == "greeting":
            # ↓ 返回问候语。
            return {
                "actions": [],
                "scene": None,
                "message": {
                    "en": "Hello! I can run scenes, adjust lights, AC, curtains and the TV, and explain the energy policy.",
                    "zh": "你好！我可以执行场景、调节灯光/空调/窗帘/电视，还能解释节能策略。",
                },
                "not_found": False,
            }
        # ↓ 状态查询。
        if intent_id == "status_query":
            # ↓ 返回摘要。
            return {"actions": [], "scene": None, "message": {"en": summary["en"], "zh": summary["zh"]},
                    "not_found": False}
        # ↓ 未知：用离线语料给出帮助。
        answer = BRAIN.answer(parsed.get("_text", ""), style="brief")
        # ↓ 返回。
        return {
            "actions": [],
            "scene": None,
            "message": {
                "en": "I did not catch that. " + str(answer.get("answer", ""))[
                                                 :220] + " Try: “I am cold”, “Dim the lights”, “I am leaving”.",
                "zh": "我没有理解这条指令。可以试试“我有点冷”“把灯调暗”“我出门了”。",
            },
            "not_found": True,
        }
    # ↓ 需要操作的设备。
    devices = _target_devices(intent, slots)
    # ↓ 没找到设备。
    if not devices:
        # ↓ 目标类型。
        dtype = intent.get("target_type", "device")
        # ↓ 房间名。
        room = _room_name(slots.get("room") or intent.get("default_room", ""), parsed["language"])
        # ↓ 返回提示。
        if parsed["language"] == "zh":
            # ↓ 中文。
            message = {"en": "No " + dtype + " found in the " + room + ".",
                       "zh": room + "没有找到对应的" + dtype + "设备。"}
        else:
            # ↓ 英文。
            message = {"en": "No " + dtype + " found in the " + room + ".",
                       "zh": room + "没有找到对应的" + dtype + "设备。"}
        # ↓ 返回。
        return {"actions": [], "scene": None, "message": message, "not_found": True}
    # ↓ 动作列表。
    actions: list[dict] = []
    # ↓ 逐设备生成动作。
    for device in devices:
        # ↓ 变化字段。
        change: dict = {}
        # ↓ 灯光。
        if intent_id == "light_on":
            # ↓ 打开。
            change = {"power": "on"}
        # ↓ 关灯。
        elif intent_id == "light_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 调暗。
        elif intent_id == "light_dim":
            # ↓ 打开并降亮度。
            change = {"power": "on", "brightness": _percent_value(slots, 20)}
        # ↓ 调亮。
        elif intent_id == "light_bright":
            # ↓ 打开并升亮度。
            change = {"power": "on", "brightness": _percent_value(slots, 90)}
        # ↓ 窗帘打开。
        elif intent_id == "curtain_open":
            # ↓ 位置 100。
            change = {"position": 100}
        # ↓ 窗帘关闭。
        elif intent_id == "curtain_close":
            # ↓ 位置 0。
            change = {"position": 0}
        # ↓ 电视。
        elif intent_id == "tv_on":
            # ↓ 打开。
            change = {"power": "on"}
        # ↓ 关电视。
        elif intent_id == "tv_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 音乐。
        elif intent_id == "music_on":
            # ↓ 打开音箱。
            change = {"power": "on", "volume": int(slots.get("value") or 40) if slots.get("unit") == "volume" else 40}
        # ↓ 停止音乐。
        elif intent_id == "music_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 净化器。
        elif intent_id == "purifier_on":
            # ↓ 打开。
            change = {"power": "on", "fan": "auto"}
        # ↓ 关净化器。
        elif intent_id == "purifier_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 热水器。
        elif intent_id == "water_heater_on":
            # ↓ 打开并设 55 度。
            change = {"power": "on", "temperature": 55}
        # ↓ 关热水器。
        elif intent_id == "water_heater_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 门锁。
        elif intent_id == "door_lock":
            # ↓ 上锁。
            change = {"locked": True}
        # ↓ 开门。
        elif intent_id == "door_unlock":
            # ↓ 解锁。
            change = {"locked": False}
        # ↓ 制冷。
        elif intent_id == "climate_cool":
            # ↓ 打开空调，温度取槽位或 24。
            change = {"power": "on", "temperature": _temperature_value(slots, 24), "mode": "cool", "fan": "auto"}
        # ↓ 制热。
        elif intent_id == "climate_warm":
            # ↓ 打开空调，温度取槽位或 26。
            change = {"power": "on", "temperature": _temperature_value(slots, 26), "mode": "heat", "fan": "auto"}
        # ↓ 关空调。
        elif intent_id == "climate_off":
            # ↓ 关闭。
            change = {"power": "off"}
        # ↓ 未知意图不产生动作。
        else:
            # ↓ 空变化。
            change = {}
        # ↓ 有变化才加入。
        if change:
            # ↓ 追加动作。
            actions.append({"device": device["id"], "set": change, "rule": "intent"})
    # ↓ 房间名。
    room_id = slots.get("room") or intent.get("default_room", "")
    # ↓ 房间显示名。
    room_en = _room_name(room_id, "en")
    # ↓ 中文房间名。
    room_zh = _room_name(room_id, "zh")
    # ↓ 消息模板。
    templates = {
        "light_on": ("Lights on in the " + room_en + ".", "已打开" + room_zh + "的灯光。"),
        "light_off": ("Lights off in the " + room_en + ".", "已关闭" + room_zh + "的灯光。"),
        "light_dim": ("Dimmed the lights in the " + room_en + ".", "已调暗" + room_zh + "的灯光。"),
        "light_bright": ("Brightened the lights in the " + room_en + ".", "已调亮" + room_zh + "的灯光。"),
        "curtain_open": ("Opened the curtain in the " + room_en + ".", "已打开" + room_zh + "窗帘。"),
        "curtain_close": ("Closed the curtain in the " + room_en + ".", "已关闭" + room_zh + "窗帘。"),
        "tv_on": ("TV is on in the " + room_en + ".", room_zh + "电视已打开。"),
        "tv_off": ("TV is off in the " + room_en + ".", room_zh + "电视已关闭。"),
        "music_on": ("Music is playing in the " + room_en + ".", room_zh + "开始播放音乐。"),
        "music_off": ("Music stopped in the " + room_en + ".", room_zh + "音乐已停止。"),
        "purifier_on": ("Purifier is on in the " + room_en + ".", room_zh + "净化器已开启。"),
        "purifier_off": ("Purifier is off in the " + room_en + ".", room_zh + "净化器已关闭。"),
        "water_heater_on": ("Water heater is on; hot water is being prepared.", "热水器已开启，正在准备热水。"),
        "water_heater_off": ("Water heater is off.", "热水器已关闭。"),
        "door_lock": ("The front door is locked.", "大门已上锁。"),
        "door_unlock": ("The front door is unlocked.", "大门已解锁。"),
        "climate_cool": ("Cooling the " + room_en + " to " + str(_temperature_value(slots, 24)) + "°C.",
                         "已把" + room_zh + "空调设为制冷 " + str(_temperature_value(slots, 24)) + "°C。"),
        "climate_warm": ("Heating the " + room_en + " to " + str(_temperature_value(slots, 26)) + "°C.",
                         "已把" + room_zh + "空调设为制热 " + str(_temperature_value(slots, 26)) + "°C。"),
        "climate_off": ("AC is off in the " + room_en + ".", room_zh + "空调已关闭。"),
    }
    # ↓ 取消息。
    en, zh = templates.get(intent_id, ("Command applied.", "指令已执行。"))
    # ↓ 返回。
    return {"actions": actions, "scene": None, "message": {"en": en, "zh": zh}, "not_found": False}


# ============================================================================
# 五、动作写入与冲突处理
# ============================================================================

def _apply_actions(user_id: int, actions: list[dict], states: dict[str, dict]) -> list[dict]:
    """校验并写入动作，返回每台设备的变化详情。

    写入使用 UPSERT；校验失败的单个动作会被跳过，不会让整条指令失败。
    """
    # ↓ 结果。
    results: list[dict] = []
    # ↓ 逐个动作。
    for action in actions:
        # ↓ 设备定义。
        device = DEVICE_MAP.get(action.get("device", ""))
        # ↓ 未知设备跳过。
        if not device:
            # ↓ 继续。
            continue
        # ↓ 当前状态。
        current = dict(states.get(device["id"], device.get("state", {})))
        # ↓ 清除内部字段，避免写回数据库。
        current.pop("_online", None)
        # ↓ 清除内部字段。
        current.pop("_updated_at", None)
        # ↓ 校验补丁。
        try:
            # ↓ 校验。
            patch = homebrain.validate_patch(device, action.get("set", {}))
        except ValueError as exc:
            # ↓ 记录失败详情，方便前端提示。
            results.append(
                {"device": device["id"], "name_en": device.get("name_en", ""), "name_zh": device.get("name_zh", ""),
                 "error": str(exc), "state": current})
            # ↓ 继续下一个动作。
            continue
        # ↓ 合并状态。
        merged = dict(current)
        # ↓ 应用补丁。
        merged.update(patch)
        # ↓ 写库（复合主键，已存在则替换）。
        db.execute(
            "INSERT OR REPLACE INTO sh_device_state(user_id, device_id, state_json, online, updated_at) VALUES(?,?,?,1,?)",
            (user_id, device["id"], json.dumps(merged, ensure_ascii=False), db.now_iso()),
        )
        # ↓ 更新内存状态，后续规则/摘要能看到最新值。
        states[device["id"]] = dict(merged)
        # ↓ 追加结果。
        results.append({
            "device": device["id"],
            "name_en": device.get("name_en", ""),
            "name_zh": device.get("name_zh", ""),
            "room": device.get("room", ""),
            "changes": patch,
            "state": merged,
            "rule": action.get("rule", "explicit"),
        })
    # ↓ 返回。
    return results


def _run_command(user_id: int, text: str, trigger: str = "command") -> dict:
    """执行一条自然语言指令：解析 → 规则 → 冲突 → 写库 → 记录。"""
    # ↓ 确保状态行存在。
    _ensure_states(user_id)
    # ↓ 当前状态。
    states = _load_states(user_id)
    # ↓ 解析。
    parsed = parse_command(text)
    # ↓ 把原文挂到解析结果，未知指令生成帮助时使用。
    parsed["_text"] = text
    # ↓ 生成基础动作。
    plan = build_actions(parsed)
    # ↓ 基础动作。
    actions = plan["actions"]
    # ↓ 场景 id。
    scene_id = plan["scene"]["id"] if plan["scene"] else None
    # ↓ 规则引擎：扩展依赖并检测冲突。
    expanded, conflicts, notes = homebrain.apply_rules(actions, DEVICES_DATA, states, scene_id=scene_id,
                                                       hour=datetime.now().hour)
    # ↓ 场景遇到烟雾报警：停止执行。
    blocked = bool(scene_id and any(item["id"] == "smoke_alarm" for item in conflicts))
    # ↓ 执行结果。
    results: list[dict] = []
    # ↓ 未阻断且有动作才写库。
    if expanded and not blocked:
        # ↓ 写库。
        results = _apply_actions(user_id, expanded, states)
    # ↓ 状态。
    status = "blocked" if blocked else ("applied" if expanded else "noop")
    # ↓ 运行记录 id。
    run_id = 0
    # ↓ 有动作或冲突才记录运行（问候/查询只写活动）。
    if expanded or conflicts:
        # ↓ 场景名称。
        name_en = plan["scene"]["name_en"] if plan["scene"] else parsed["label"].get("en", parsed["intent"])
        # ↓ 中文名。
        name_zh = plan["scene"]["name_zh"] if plan["scene"] else parsed["label"].get("zh", parsed["intent"])
        # ↓ 记录。
        run_id = _record_run(
            user_id,
            scene_id if scene_id else "intent:" + parsed["intent"],
            name_en,
            name_zh,
            trigger,
            text,
            expanded,
            conflicts,
            status,
        )
    # ↓ 活动消息：优先使用计划消息。
    message = plan["message"]
    # ↓ 如果被阻断，覆盖消息。
    if blocked:
        # ↓ 阻断提示。
        message = {"en": "Scene stopped: smoke detected. Ventilation has priority.",
                   "zh": "场景已停止：检测到烟雾，优先通风并检查现场。"}
    # ↓ 写活动。
    _log_activity(user_id, "scene" if scene_id else "command", message["en"], message["zh"],
                  "intent=" + parsed["intent"])
    # ↓ 冲突单独写一条活动，方便活动流展示。
    if conflicts:
        # ↓ 第一条冲突作为标题。
        first = conflicts[0]
        # ↓ 写活动。
        _log_activity(user_id, "conflict", first["message_en"], first["message_zh"], "conflicts=" + str(len(conflicts)))
    # ↓ 审计。
    db.write_audit("home.command",
                   f"intent={parsed['intent']} actions={len(expanded)} conflicts={len(conflicts)} status={status}")
    # ↓ 返回。
    return {
        "ok": True,
        "input": text,
        "parsed": {
            "intent": parsed["intent"],
            "label": parsed["label"],
            "confidence": parsed["confidence"],
            "probabilities": parsed["probabilities"],
            "slots": parsed["slots"],
            "source": parsed["source"],
            "language": parsed["language"],
        },
        "scene": plan["scene"],
        "actions": results,
        "planned_actions": expanded if blocked else [],
        "conflicts": conflicts,
        "notes": notes,
        "message": message,
        "not_found": plan["not_found"],
        "status": status,
        "run_id": run_id,
        "created_at": db.now_iso(),
    }


# ============================================================================
# 六、场景与自定义场景
# ============================================================================

def _custom_scene_payload(row: dict) -> dict:
    """把自定义场景数据库行转成前端结构。"""
    # ↓ 解析动作。
    try:
        # ↓ 动作列表。
        actions = json.loads(row["actions_json"] or "[]")
    except Exception:
        # ↓ 损坏时为空。
        actions = []
    # ↓ 返回。
    return {
        "key": "custom:" + str(row["id"]),
        "id": row["id"],
        "builtin": False,
        "name_en": row["name_en"],
        "name_zh": row["name_zh"],
        "icon": row["icon"],
        "description_en": "Custom scene with " + str(len(actions)) + " device actions.",
        "description_zh": "自定义场景，共 " + str(len(actions)) + " 个设备动作。",
        "actions": actions,
        "action_count": len(actions),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _builtin_scene_payload(scene: dict) -> dict:
    """把内置场景转成前端结构。"""
    # ↓ 返回。
    return {
        "key": scene["id"],
        "id": scene["id"],
        "builtin": True,
        "name_en": scene.get("name_en", scene["id"]),
        "name_zh": scene.get("name_zh", scene["id"]),
        "icon": scene.get("icon", "spark"),
        "description_en": scene.get("description_en", ""),
        "description_zh": scene.get("description_zh", ""),
        "actions": scene.get("actions", []),
        "action_count": len(scene.get("actions", [])),
        "triggers_en": scene.get("triggers_en", []),
        "triggers_zh": scene.get("triggers_zh", []),
    }


def _user_scenes(user_id: int) -> list[dict]:
    """返回内置场景 + 当前用户的自定义场景。"""
    # ↓ 内置。
    items = [_builtin_scene_payload(scene) for scene in SCENES_DATA.get("scenes", [])]
    # ↓ 自定义。
    rows = db.query("SELECT * FROM sh_custom_scenes WHERE user_id = ? ORDER BY id DESC", (user_id,))
    # ↓ 追加。
    items.extend(_custom_scene_payload(row) for row in rows)
    # ↓ 返回。
    return items


def _find_scene(user_id: int, scene_key: str) -> dict | None:
    """按 key 查找场景：内置场景或当前用户的自定义场景。"""
    # ↓ 自定义前缀。
    if scene_key.startswith("custom:"):
        # ↓ 解析 id。
        try:
            # ↓ 整数 id。
            scene_id = int(scene_key.split(":", 1)[1])
        except (ValueError, IndexError):
            # ↓ 非法。
            return None
        # ↓ 查询并校验归属：只能访问自己的场景。
        row = db.query("SELECT * FROM sh_custom_scenes WHERE id = ? AND user_id = ?", (scene_id, user_id), one=True)
        # ↓ 不存在。
        if not row:
            # ↓ 无。
            return None
        # ↓ 返回。
        return _custom_scene_payload(row)
    # ↓ 内置。
    scene = SCENE_MAP.get(scene_key)
    # ↓ 返回。
    return _builtin_scene_payload(scene) if scene else None


def _clean_scene_actions(raw) -> list[dict]:
    """校验自定义场景的动作列表，返回清洗后的动作；非法时抛 ValueError。"""
    # ↓ 必须是列表。
    if not isinstance(raw, list) or not raw:
        # ↓ 拒绝。
        raise ValueError("A scene needs at least one action.")
    # ↓ 最多 40 条，防止超长场景拖慢执行。
    if len(raw) > 40:
        # ↓ 拒绝。
        raise ValueError("A scene can contain at most 40 actions.")
    # ↓ 清洗结果。
    cleaned: list[dict] = []
    # ↓ 逐条处理。
    for item in raw:
        # ↓ 必须是对象。
        if not isinstance(item, dict):
            # ↓ 拒绝。
            raise ValueError("Each action must be an object.")
        # ↓ 设备。
        device_id = str(item.get("device", "")).strip()
        # ↓ 设备存在性。
        if device_id not in DEVICE_MAP:
            # ↓ 拒绝。
            raise ValueError("Unknown device: " + device_id)
        # ↓ 变化字段。
        patch = item.get("set")
        # ↓ 必须是对象且非空。
        if not isinstance(patch, dict) or not patch:
            # ↓ 拒绝。
            raise ValueError("Action for " + device_id + " has no changes.")
        # ↓ 校验取值。
        clean = homebrain.validate_patch(DEVICE_MAP[device_id], patch)
        # ↓ 追加。
        cleaned.append({"device": device_id, "set": clean})
    # ↓ 返回。
    return cleaned


# ============================================================================
# 七、能源计算
# ============================================================================

def _energy_payload(user_id: int, states: dict[str, dict]) -> dict:
    """计算能源页需要的三条曲线、设备分解与费用。

    三条曲线：
    - baseline：典型日基线（来自 energy_profile.baseline_kwh）；
    - current：按当前设备状态缩放的实时估算；
    - policy：Q-Learning 贪心策略模拟出的一天。
    """
    # ↓ 电价表。
    tariff = ENERGY_PROFILE.get("tariff", {})
    # ↓ 逐小时电价。
    prices = [homebrain.price_at(ENERGY_PROFILE, hour) for hour in range(24)]
    # ↓ 基线曲线。
    baseline = [float(x) for x in ENERGY_PROFILE.get("baseline_kwh", [0] * 24)]
    # ↓ 设备分解。
    breakdown: list[dict] = []
    # ↓ 当前估算总电量。
    current_total = 0.0
    # ↓ 典型日总电量（用于比例缩放）。
    typical_total = 0.0
    # ↓ 遍历能源画像中的设备。
    for item in ENERGY_PROFILE.get("devices", []):
        # ↓ 设备定义。
        device = DEVICE_MAP.get(item["id"])
        # ↓ 不存在则跳过。
        if not device:
            # ↓ 继续。
            continue
        # ↓ 当前状态。
        state = states.get(item["id"], device.get("state", {}))
        # ↓ 当前系数。
        factor = homebrain.state_energy_factor(device, state)
        # ↓ 典型系数。
        typical = float(item.get("typical", 0.6))
        # ↓ 当前日耗电。
        kwh = float(item.get("daily_kwh", 0.0)) * factor
        # ↓ 累计。
        current_total += kwh
        # ↓ 典型累计。
        typical_total += float(item.get("daily_kwh", 0.0)) * typical
        # ↓ 房间。
        room = ROOM_MAP.get(device.get("room", ""), {})
        # ↓ 追加分解。
        breakdown.append({
            "device": device["id"],
            "name_en": device.get("name_en", ""),
            "name_zh": device.get("name_zh", ""),
            "room": device.get("room", ""),
            "room_name_en": room.get("name_en", ""),
            "room_name_zh": room.get("name_zh", ""),
            "type": device.get("type", ""),
            "kwh": round(kwh, 3),
            "typical_kwh": round(float(item.get("daily_kwh", 0.0)) * typical, 3),
            "active": _is_active(device, state),
            "watts": _active_watts(device, state),
        })
    # ↓ 比例：当前/典型，裁剪在 0.35-1.35，避免极端状态让曲线失真。
    ratio = (current_total / typical_total) if typical_total else 1.0
    # ↓ 裁剪。
    ratio = max(0.35, min(1.35, ratio))
    # ↓ 当前曲线。
    current = [round(x * ratio, 3) for x in baseline]
    # ↓ 当前总电量。
    current_total = round(sum(current), 3)
    # ↓ 基线总电量。
    baseline_total = round(sum(baseline), 3)
    # ↓ Q 策略：优先使用训练好的 Q 表，缺失时用启发式。
    q = Q_MODEL.get("q", {})
    # ↓ Q 表可用。
    if q and Q_MODEL.get("n_actions"):
        # ↓ 贪心日程。
        schedule = homebrain.greedy_schedule(q, ENERGY_PROFILE)
        # ↓ 来源。
        policy_source = "q_learning"
    # ↓ 缺失。
    else:
        # ↓ 启发式：峰时节能、谷时舒适、其它均衡。
        schedule = [0 if hour in tariff.get("peak_hours", []) else (2 if hour in tariff.get("offpeak_hours", []) else 1)
                    for hour in range(24)]
        # ↓ 来源。
        policy_source = "heuristic"
    # ↓ 模拟一天。
    day = homebrain.simulate_day(ENERGY_PROFILE, schedule)
    # ↓ 策略曲线。
    policy = [item["energy"] for item in day["hours"]]
    # ↓ 当前电费。
    current_cost = round(sum(current[hour] * prices[hour] for hour in range(24)), 3)
    # ↓ 基线电费。
    baseline_cost = round(sum(baseline[hour] * prices[hour] for hour in range(24)), 3)
    # ↓ 分解排序。
    breakdown.sort(key=lambda item: item["kwh"], reverse=True)
    # ↓ 当前总电量用于份额。
    share_total = sum(item["kwh"] for item in breakdown) or 1.0
    # ↓ 计算份额。
    for item in breakdown:
        # ↓ 百分比。
        item["share"] = round(item["kwh"] / share_total * 100.0, 1)
    # ↓ 活跃设备数（只统计正在耗电的设备）。
    active_devices = sum(1 for device in DEVICES_DATA.get("devices", []) if
                         _is_power_active(device, states.get(device["id"], device.get("state", {}))))
    # ↓ 返回。
    return {
        "hours": list(range(24)),
        "baseline": baseline,
        "current": current,
        "policy": policy,
        "prices": prices,
        "actions": [{"hour": item["hour"], "action": homebrain.ACTIONS[item["action"]]["id"],
                     "label_en": homebrain.ACTIONS[item["action"]]["label_en"],
                     "label_zh": homebrain.ACTIONS[item["action"]]["label_zh"],
                     "target": homebrain.ACTIONS[item["action"]]["target"], "energy": item["energy"],
                     "occupied": item["occupied"]} for item in day["hours"]],
        "totals": {
            "baseline_kwh": baseline_total,
            "current_kwh": current_total,
            "policy_kwh": day["total_energy"],
            "baseline_cost": baseline_cost,
            "current_cost": current_cost,
            "policy_cost": day["total_cost"],
            "savings_pct": round((1.0 - day["total_energy"] / baseline_total) * 100.0, 1) if baseline_total else 0.0,
            "current_savings_pct": round((1.0 - current_total / baseline_total) * 100.0, 1) if baseline_total else 0.0,
            "avg_comfort": day["avg_comfort"],
            "currency": ENERGY_PROFILE.get("currency_label_en", "CNY"),
            "currency_zh": ENERGY_PROFILE.get("currency_label_zh", "元"),
        },
        "breakdown": breakdown,
        "active_devices": active_devices,
        "policy_source": policy_source,
        "schedule": schedule,
        "tariff": tariff,
    }


def _active_watts(device: dict, state: dict) -> float:
    """当前功率（用于能耗分解展示）。"""
    # ↓ 调用统一实现。
    return _device_watts(device, state)


def _policy_payload() -> dict:
    """返回 Q 策略建议：逐小时动作、提示与汇总指标。"""
    # ↓ 电价。
    tariff = ENERGY_PROFILE.get("tariff", {})
    # ↓ Q 表。
    q = Q_MODEL.get("q", {})
    # ↓ 策略来源。
    if q and Q_MODEL.get("n_actions"):
        # ↓ 贪心日程。
        schedule = homebrain.greedy_schedule(q, ENERGY_PROFILE)
        # ↓ 来源。
        source = "q_learning"
    # ↓ 缺失。
    else:
        # ↓ 启发式。
        schedule = [0 if hour in tariff.get("peak_hours", []) else (2 if hour in tariff.get("offpeak_hours", []) else 1)
                    for hour in range(24)]
        # ↓ 来源。
        source = "heuristic"
    # ↓ 模拟。
    day = homebrain.simulate_day(ENERGY_PROFILE, schedule)
    # ↓ 逐小时建议。
    actions: list[dict] = []
    # ↓ 重点提示。
    highlights: list[dict] = []
    # ↓ 峰时集合。
    peak_hours = set(tariff.get("peak_hours", []))
    # ↓ 谷时集合。
    offpeak_hours = set(tariff.get("offpeak_hours", []))
    # ↓ 遍历。
    for item in day["hours"]:
        # ↓ 动作定义。
        act = homebrain.ACTIONS[item["action"]]
        # ↓ 提示文案。
        if not item["occupied"]:
            # ↓ 无人。
            tip_en = "Nobody is home; devices stay in standby, so any action gives the same low energy."
            # ↓ 中文。
            tip_zh = "家中无人，设备保持待机，任何档位的能耗都相同。"
        # ↓ 峰时节能。
        elif item["hour"] in peak_hours and act["id"] == "eco":
            # ↓ 英文。
            tip_en = "Peak tariff: the eco target of 27°C avoids expensive cooling while staying acceptable."
            # ↓ 中文。
            tip_zh = "峰时电价：节能档把目标设为 27°C，在不明显牺牲舒适度的情况下避开高电价。"
        # ↓ 峰时非节能。
        elif item["hour"] in peak_hours:
            # ↓ 英文。
            tip_en = "Peak tariff: a softer target would save more, but the learner keeps comfort here."
            # ↓ 中文。
            tip_zh = "峰时电价：更保守的目标还能省电，但学习器在这里优先保证舒适度。"
        # ↓ 谷时舒适。
        elif item["hour"] in offpeak_hours and act["id"] == "comfort":
            # ↓ 英文。
            tip_en = "Off-peak tariff: cooling to 23°C is cheap, so comfort is affordable."
            # ↓ 中文。
            tip_zh = "谷时电价：制冷到 23°C 很便宜，此时优先舒适度是划算的。"
        # ↓ 其它。
        else:
            # ↓ 英文。
            tip_en = "Balanced setting: 25°C and moderate lighting keep comfort and cost in check."
            # ↓ 中文。
            tip_zh = "均衡档：25°C 与适中亮度在舒适度和电费之间取得平衡。"
        # ↓ 追加逐小时。
        actions.append({
            "hour": item["hour"],
            "action": act["id"],
            "label_en": act["label_en"],
            "label_zh": act["label_zh"],
            "target": act["target"],
            "light": act["light"],
            "energy": item["energy"],
            "cost": item["cost"],
            "price": item["price"],
            "comfort": item["comfort"],
            "indoor": item["indoor"],
            "occupied": item["occupied"],
            "tip_en": tip_en,
            "tip_zh": tip_zh,
        })
        # ↓ 重点小时：峰时全部 + 谷时舒适的第一个。
        if item["hour"] in peak_hours or (
                item["hour"] in offpeak_hours and act["id"] == "comfort" and len(highlights) < 6):
            # ↓ 追加。
            highlights.append(actions[-1])
    # ↓ 指标：优先使用模型文件里的训练指标，补充当前模拟值。
    metrics = dict(Q_MODEL.get("metrics", {}))
    # ↓ 更新模拟值。
    metrics.update({
        "daily_energy_kwh": day["total_energy"],
        "baseline_energy_kwh": day["baseline_energy"],
        "daily_cost": day["total_cost"],
        "baseline_cost": day["baseline_cost"],
        "savings_pct": day["savings_pct"],
        "avg_comfort": day["avg_comfort"],
        "total_reward": day["total_reward"],
    })
    # ↓ 返回。
    return {
        "source": source,
        "algorithm": Q_MODEL.get("algorithm", "Tabular Q-Learning"),
        "actions": actions,
        "highlights": highlights[:8],
        "totals": {
            "policy_kwh": day["total_energy"],
            "baseline_kwh": day["baseline_energy"],
            "policy_cost": day["total_cost"],
            "baseline_cost": day["baseline_cost"],
            "savings_pct": day["savings_pct"],
            "avg_comfort": day["avg_comfort"],
            "currency": ENERGY_PROFILE.get("currency_label_en", "CNY"),
            "currency_zh": ENERGY_PROFILE.get("currency_label_zh", "元"),
        },
        "metrics": metrics,
        "actions_def": homebrain.ACTIONS,
        "states": int(Q_MODEL.get("states_visited", 0)),
        "episodes": int(Q_MODEL.get("episodes", 0)),
        "alpha": Q_MODEL.get("alpha", 0.0),
        "gamma": Q_MODEL.get("gamma", 0.0),
        "tariff": tariff,
    }


# ============================================================================
# 八、路由：设备
# ============================================================================

@bp.get("/devices")
@login_required
def list_devices():
    """返回房间、设备卡片与知识图谱。"""
    # ↓ 确保状态行存在。
    _ensure_states(g.user["id"])
    # ↓ 状态。
    states = _load_states(g.user["id"])
    # ↓ 房间分组。
    rooms = []
    # ↓ 遍历房间。
    for room in sorted(DEVICES_DATA.get("rooms", []), key=lambda r: r.get("order", 0)):
        # ↓ 房间设备。
        devices = [_device_payload(d, states.get(d["id"], d.get("state", {}))) for d in DEVICES_DATA.get("devices", [])
                   if d.get("room") == room["id"]]
        # ↓ 追加。
        rooms.append({
            "id": room["id"],
            "name_en": room.get("name_en", room["id"]),
            "name_zh": room.get("name_zh", room["id"]),
            "icon": room.get("icon", "home"),
            "device_count": len(devices),
            "active_count": sum(1 for d in devices if d["active"] and d["type"] in (
                "light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge")),
            "devices": devices,
        })
    # ↓ 扁平设备列表。
    flat = [device for room in rooms for device in room["devices"]]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "rooms": rooms,
        "devices": flat,
        "graph": GRAPH,
        "counts": {
            "devices": len(flat),
            "active": sum(1 for d in flat if d["active"] and d["type"] in (
                "light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge")),
            "online": sum(1 for d in flat if d["online"]),
            "rooms": len(rooms),
        },
        "updated_at": db.now_iso(),
    })


@bp.patch("/devices/<device_id>")
@login_required
def update_device(device_id: str):
    """手动控制单台设备（开关、滑块、传感器模拟）。"""
    # ↓ 设备定义。
    device = DEVICE_MAP.get(device_id)
    # ↓ 不存在。
    if not device:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Device not found."}), 404
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 支持 {set: {...}} 与直接字段两种写法。
    patch = body.get("set") if isinstance(body.get("set"), dict) else body
    # ↓ 校验。
    try:
        # ↓ 清洗。
        clean = homebrain.validate_patch(device, patch)
    except ValueError as exc:
        # ↓ 400。
        return jsonify({"ok": False, "error": "invalid", "message": str(exc)}), 400
    # ↓ 空补丁。
    if not clean:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "No valid fields to update."}), 400
    # ↓ 确保状态行。
    _ensure_states(g.user["id"])
    # ↓ 状态。
    states = _load_states(g.user["id"])
    # ↓ 当前。
    current = dict(states.get(device_id, device.get("state", {})))
    # ↓ 清内部字段。
    current.pop("_online", None)
    # ↓ 清内部字段。
    current.pop("_updated_at", None)
    # ↓ 合并。
    merged = dict(current)
    # ↓ 应用。
    merged.update(clean)
    # ↓ 写库。
    db.execute(
        "INSERT OR REPLACE INTO sh_device_state(user_id, device_id, state_json, online, updated_at) VALUES(?,?,?,1,?)",
        (g.user["id"], device_id, json.dumps(merged, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 活动日志。
    label_en = device.get("name_en", device_id)
    # ↓ 中文名。
    label_zh = device.get("name_zh", device_id)
    # ↓ 写活动。
    _log_activity(g.user["id"], "device", label_en + " updated.", label_zh + "已更新。",
                  json.dumps(clean, ensure_ascii=False))
    # ↓ 审计。
    db.write_audit("home.device", device_id + " " + json.dumps(clean, ensure_ascii=False))
    # ↓ 返回最新卡片。
    return jsonify(
        {"ok": True, "device": _device_payload(device, {**merged, "_online": True, "_updated_at": db.now_iso()})})


# ============================================================================
# 九、路由：指令 / 建议 / 场景
# ============================================================================

@bp.post("/command")
@login_required
def command():
    """自然语言指令入口：解析、执行、冲突提示。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 文本。
    text = str(body.get("text", "")).strip()
    # ↓ 空文本。
    if not text:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please type a command first."}), 400
    # ↓ 长度限制。
    text = text[:300]
    # ↓ 执行。
    result = _run_command(g.user["id"], text)
    # ↓ 返回。
    return jsonify(result)


@bp.get("/suggestions")
@login_required
def suggestions():
    """返回命令栏的示例指令。"""
    # ↓ 固定示例：覆盖场景、气候、灯光、窗帘、音乐、查询。
    items = [
        {"text_en": "I want to watch a movie", "text_zh": "我要看电影了", "intent": "scene_movie"},
        {"text_en": "I am home", "text_zh": "我回来了", "intent": "scene_home"},
        {"text_en": "Good night", "text_zh": "晚安", "intent": "scene_sleep"},
        {"text_en": "I am leaving", "text_zh": "我出门了", "intent": "scene_away"},
        {"text_en": "I am cold", "text_zh": "我有点冷", "intent": "climate_warm"},
        {"text_en": "Cool the bedroom to 24 degrees", "text_zh": "把卧室空调调到 24 度", "intent": "climate_cool"},
        {"text_en": "Dim the lights", "text_zh": "把灯调暗", "intent": "light_dim"},
        {"text_en": "Close the curtains", "text_zh": "拉上窗帘", "intent": "curtain_close"},
        {"text_en": "Play some music", "text_zh": "放点音乐", "intent": "music_on"},
        {"text_en": "What is on right now", "text_zh": "现在什么开着", "intent": "status_query"},
    ]
    # ↓ 补充标签。
    for item in items:
        # ↓ 标签。
        item["label"] = INTENT_LABELS.get(item["intent"], {"en": item["intent"], "zh": item["intent"]})
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/scenes")
@login_required
def list_scenes():
    """列出内置与自定义场景。"""
    # ↓ 返回。
    return jsonify({"ok": True, "items": _user_scenes(g.user["id"]), "rules": SCENES_DATA.get("rules", [])})


@bp.post("/scenes")
@login_required
def create_scene():
    """创建自定义场景。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 名称。
    name_en = str(body.get("name_en", "")).strip()[:60]
    # ↓ 中文名。
    name_zh = str(body.get("name_zh", "")).strip()[:60]
    # ↓ 图标。
    icon = str(body.get("icon", "spark")).strip()[:30] or "spark"
    # ↓ 名称必填。
    if not name_en or not name_zh:
        # ↓ 400。
        return jsonify(
            {"ok": False, "error": "invalid", "message": "Both English and Chinese names are required."}), 400
    # ↓ 校验动作。
    try:
        # ↓ 清洗。
        actions = _clean_scene_actions(body.get("actions"))
    except ValueError as exc:
        # ↓ 400。
        return jsonify({"ok": False, "error": "invalid", "message": str(exc)}), 400
    # ↓ 插入。
    new_id = db.execute(
        "INSERT INTO sh_custom_scenes(user_id, name_en, name_zh, icon, actions_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
        (g.user["id"], name_en, name_zh, icon, json.dumps(actions, ensure_ascii=False), db.now_iso(), db.now_iso()),
    )
    # ↓ 活动。
    _log_activity(g.user["id"], "system", "Custom scene created: " + name_en, "已创建自定义场景：" + name_zh,
                  "custom:" + str(new_id))
    # ↓ 审计。
    db.write_audit("home.scene_create", name_en)
    # ↓ 返回。
    row = db.query("SELECT * FROM sh_custom_scenes WHERE id = ?", (new_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "scene": _custom_scene_payload(row)}), 201


@bp.patch("/scenes/<scene_key>")
@login_required
def update_scene(scene_key: str):
    """更新自定义场景；内置场景只读。"""
    # ↓ 非自定义前缀拒绝。
    if not scene_key.startswith("custom:"):
        # ↓ 403。
        return jsonify({"ok": False, "error": "read_only", "message": "Built-in scenes are read-only."}), 403
    # ↓ 解析 id。
    try:
        # ↓ 整数。
        scene_id = int(scene_key.split(":", 1)[1])
    except (ValueError, IndexError):
        # ↓ 400。
        return jsonify({"ok": False, "error": "invalid", "message": "Invalid scene id."}), 400
    # ↓ 查询并校验归属。
    row = db.query("SELECT * FROM sh_custom_scenes WHERE id = ? AND user_id = ?", (scene_id, g.user["id"]), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Scene not found."}), 404
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 名称回退。
    name_en = str(body.get("name_en", row["name_en"])).strip()[:60]
    # ↓ 中文名。
    name_zh = str(body.get("name_zh", row["name_zh"])).strip()[:60]
    # ↓ 图标。
    icon = str(body.get("icon", row["icon"])).strip()[:30] or row["icon"]
    # ↓ 名称必填。
    if not name_en or not name_zh:
        # ↓ 400。
        return jsonify({"ok": False, "error": "invalid", "message": "Both names are required."}), 400
    # ↓ 动作：未提供则保留原动作。
    if "actions" in body:
        # ↓ 校验。
        try:
            # ↓ 清洗。
            actions = _clean_scene_actions(body.get("actions"))
        except ValueError as exc:
            # ↓ 400。
            return jsonify({"ok": False, "error": "invalid", "message": str(exc)}), 400
    # ↓ 未提供。
    else:
        # ↓ 解析原动作。
        try:
            # ↓ 动作。
            actions = json.loads(row["actions_json"] or "[]")
        except Exception:
            # ↓ 空。
            actions = []
    # ↓ 更新。
    db.execute(
        "UPDATE sh_custom_scenes SET name_en = ?, name_zh = ?, icon = ?, actions_json = ?, updated_at = ? WHERE id = ? AND user_id = ?",
        (name_en, name_zh, icon, json.dumps(actions, ensure_ascii=False), db.now_iso(), scene_id, g.user["id"]),
    )
    # ↓ 活动。
    _log_activity(g.user["id"], "system", "Custom scene updated: " + name_en, "已更新自定义场景：" + name_zh,
                  "custom:" + str(scene_id))
    # ↓ 审计。
    db.write_audit("home.scene_update", name_en)
    # ↓ 返回。
    row = db.query("SELECT * FROM sh_custom_scenes WHERE id = ?", (scene_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "scene": _custom_scene_payload(row)})


@bp.delete("/scenes/<scene_key>")
@login_required
def delete_scene(scene_key: str):
    """删除自定义场景；内置场景不可删除。"""
    # ↓ 非自定义拒绝。
    if not scene_key.startswith("custom:"):
        # ↓ 403。
        return jsonify({"ok": False, "error": "read_only", "message": "Built-in scenes cannot be deleted."}), 403
    # ↓ 解析 id。
    try:
        # ↓ 整数。
        scene_id = int(scene_key.split(":", 1)[1])
    except (ValueError, IndexError):
        # ↓ 400。
        return jsonify({"ok": False, "error": "invalid", "message": "Invalid scene id."}), 400
    # ↓ 查询。
    row = db.query("SELECT * FROM sh_custom_scenes WHERE id = ? AND user_id = ?", (scene_id, g.user["id"]), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Scene not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM sh_custom_scenes WHERE id = ? AND user_id = ?", (scene_id, g.user["id"]))
    # ↓ 活动。
    _log_activity(g.user["id"], "system", "Custom scene deleted: " + row["name_en"],
                  "已删除自定义场景：" + row["name_zh"], "custom:" + str(scene_id))
    # ↓ 审计。
    db.write_audit("home.scene_delete", row["name_en"])
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.post("/scenes/<scene_key>/apply")
@login_required
def apply_scene(scene_key: str):
    """手动执行一个场景（内置或自己的自定义场景）。"""
    # ↓ 查找场景。
    scene = _find_scene(g.user["id"], scene_key)
    # ↓ 不存在。
    if not scene:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Scene not found."}), 404
    # ↓ 确保状态。
    _ensure_states(g.user["id"])
    # ↓ 状态。
    states = _load_states(g.user["id"])
    # ↓ 基础动作。
    actions = [{"device": a["device"], "set": dict(a.get("set", {})), "rule": "scene"} for a in
               scene.get("actions", [])]
    # ↓ 规则引擎。
    expanded, conflicts, notes = homebrain.apply_rules(actions, DEVICES_DATA, states,
                                                       scene_id=scene["id"] if scene["builtin"] else None,
                                                       hour=datetime.now().hour)
    # ↓ 烟雾阻断。
    blocked = any(item["id"] == "smoke_alarm" for item in conflicts)
    # ↓ 执行。
    results = [] if blocked else _apply_actions(g.user["id"], expanded, states)
    # ↓ 状态。
    status = "blocked" if blocked else ("applied" if expanded else "noop")
    # ↓ 记录运行。
    run_id = _record_run(g.user["id"], scene["key"], scene["name_en"], scene["name_zh"], "manual",
                         "scene:" + scene["key"], expanded, conflicts, status)
    # ↓ 消息。
    if blocked:
        # ↓ 阻断。
        message = {"en": "Scene stopped: smoke detected.", "zh": "场景已停止：检测到烟雾。"}
    else:
        # ↓ 正常。
        message = {"en": scene["name_en"] + " applied with " + str(len(results)) + " device actions.",
                   "zh": scene["name_zh"] + "已执行，共 " + str(len(results)) + " 个设备动作。"}
    # ↓ 活动。
    _log_activity(g.user["id"], "scene", message["en"], message["zh"], "scene=" + scene["key"])
    # ↓ 冲突活动。
    if conflicts:
        # ↓ 写第一条。
        _log_activity(g.user["id"], "conflict", conflicts[0]["message_en"], conflicts[0]["message_zh"],
                      "conflicts=" + str(len(conflicts)))
    # ↓ 审计。
    db.write_audit("home.scene_apply", scene["key"] + " actions=" + str(len(expanded)))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "scene": {"key": scene["key"], "name_en": scene["name_en"], "name_zh": scene["name_zh"],
                  "builtin": scene["builtin"]},
        "actions": results,
        "planned_actions": expanded if blocked else [],
        "conflicts": conflicts,
        "notes": notes,
        "message": message,
        "status": status,
        "run_id": run_id,
        "created_at": db.now_iso(),
    })


# ============================================================================
# 十、路由：能源 / 活动 / 历史 / 统计 / 模型 / 图谱
# ============================================================================

@bp.get("/energy")
@login_required
def energy():
    """能源仪表盘：24 小时曲线、设备分解、费用与节省比例。"""
    # ↓ 确保状态。
    _ensure_states(g.user["id"])
    # ↓ 状态。
    states = _load_states(g.user["id"])
    # ↓ 计算并返回。
    payload = _energy_payload(g.user["id"], states)
    # ↓ 合并。
    return jsonify({"ok": True, **payload})


@bp.get("/energy/policy")
@login_required
def energy_policy():
    """Q-Learning 节能策略建议。"""
    # ↓ 返回。
    return jsonify({"ok": True, **_policy_payload()})


@bp.get("/activity")
@login_required
def activity():
    """活动日志（最近 N 条）。"""
    # ↓ 数量参数。
    try:
        # ↓ 限制 1-100。
        limit = min(100, max(1, int(request.args.get("limit", "40"))))
    except ValueError:
        # ↓ 默认。
        limit = 40
    # ↓ 查询。
    rows = db.query("SELECT * FROM sh_activity WHERE user_id = ? ORDER BY id DESC LIMIT ?", (g.user["id"], limit))
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows})


@bp.get("/history")
@login_required
def history():
    """场景/指令运行历史。"""
    # ↓ 数量参数。
    try:
        # ↓ 限制 1-100。
        limit = min(100, max(1, int(request.args.get("limit", "30"))))
    except ValueError:
        # ↓ 默认。
        limit = 30
    # ↓ 查询。
    rows = db.query("SELECT * FROM sh_scene_runs WHERE user_id = ? ORDER BY id DESC LIMIT ?", (g.user["id"], limit))
    # ↓ 解析 JSON 字段。
    items = []
    # ↓ 逐行。
    for row in rows:
        # ↓ 解析动作。
        try:
            # ↓ 动作。
            actions = json.loads(row["actions_json"] or "[]")
        except Exception:
            # ↓ 空。
            actions = []
        # ↓ 解析冲突。
        try:
            # ↓ 冲突。
            conflicts = json.loads(row["conflicts_json"] or "[]")
        except Exception:
            # ↓ 空。
            conflicts = []
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "scene_id": row["scene_id"],
            "name_en": row["scene_name_en"],
            "name_zh": row["scene_name_zh"],
            "trigger": row["trigger"],
            "command": row["command"],
            "actions": actions,
            "conflicts": conflicts,
            "action_count": row["action_count"],
            "status": row["status"],
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/stats")
@login_required
def stats():
    """控制中心与能源页需要的个人统计。"""
    # ↓ 用户 id。
    uid = g.user["id"]
    # ↓ 总运行数。
    total_runs = db.query("SELECT COUNT(*) AS c FROM sh_scene_runs WHERE user_id = ?", (uid,), one=True)["c"]
    # ↓ 指令数。
    commands = \
        db.query("SELECT COUNT(*) AS c FROM sh_scene_runs WHERE user_id = ? AND scene_id LIKE 'intent:%'", (uid,),
                 one=True)["c"]
    # ↓ 冲突次数。
    conflicts = \
        db.query("SELECT COUNT(*) AS c FROM sh_scene_runs WHERE user_id = ? AND conflicts_json != '[]'", (uid,),
                 one=True)[
            "c"]
    # ↓ 动作总数。
    actions = \
        db.query("SELECT COALESCE(SUM(action_count), 0) AS c FROM sh_scene_runs WHERE user_id = ?", (uid,), one=True)[
            "c"]
    # ↓ Top 场景/意图。
    top = db.query(
        "SELECT scene_id, COUNT(*) AS c FROM sh_scene_runs WHERE user_id = ? GROUP BY scene_id ORDER BY c DESC LIMIT 6",
        (uid,))
    # ↓ 确保状态。
    _ensure_states(uid)
    # ↓ 状态。
    states = _load_states(uid)
    # ↓ 活跃设备（只统计正在耗电的设备）。
    active = sum(1 for device in DEVICES_DATA.get("devices", []) if
                 _is_power_active(device, states.get(device["id"], device.get("state", {}))))
    # ↓ 能源。
    energy_data = _energy_payload(uid, states)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "commands": commands,
        "scene_runs": total_runs - commands,
        "runs": total_runs,
        "conflicts": conflicts,
        "actions": actions,
        "devices": len(DEVICES_DATA.get("devices", [])),
        "active_devices": active,
        "custom_scenes": db.query("SELECT COUNT(*) AS c FROM sh_custom_scenes WHERE user_id = ?", (uid,), one=True)[
            "c"],
        "top": [{"scene_id": row["scene_id"], "count": row["c"]} for row in top],
        "energy": {
            "baseline_kwh": energy_data["totals"]["baseline_kwh"],
            "current_kwh": energy_data["totals"]["current_kwh"],
            "policy_kwh": energy_data["totals"]["policy_kwh"],
            "savings_pct": energy_data["totals"]["savings_pct"],
        },
        "model": {
            "intent_accuracy": PREDICTOR.accuracy,
            "mlp_accuracy": PREDICTOR.mlp_accuracy,
            "macro_f1": PREDICTOR.macro_f1,
            "classes": len(PREDICTOR.classes),
            "features": len(PREDICTOR.vocabulary),
            "samples": PREDICTOR.samples,
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：意图分类、槽位、知识图谱、规则与 Q-Learning 指标。"""
    # ↓ 分类报告。
    report = INTENT_MODEL.get("report", {})
    # ↓ 类别明细。
    classes = []
    # ↓ 遍历模型类别。
    for label in INTENT_MODEL.get("classes", []):
        # ↓ 报告项。
        item = report.get(label, {})
        # ↓ 追加。
        classes.append({
            "id": label,
            "label": INTENT_LABELS.get(label, {"en": label, "zh": label}),
            "support": item.get("support", 0),
            "f1": item.get("f1", 0.0),
            "precision": item.get("precision", 0.0),
            "recall": item.get("recall", 0.0),
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "intent": {
            "algorithm": INTENT_MODEL.get("algorithm", "LogisticRegression"),
            "accuracy": float(INTENT_MODEL.get("accuracy", 0.0)),
            "train_accuracy": float(INTENT_MODEL.get("train_accuracy", 0.0)),
            "macro_f1": float(INTENT_MODEL.get("macro_f1", 0.0)),
            "mlp_accuracy": float(INTENT_MODEL.get("mlp_accuracy", 0.0)),
            "mlp_hidden": INTENT_MODEL.get("mlp_hidden", []),
            "samples": int(INTENT_MODEL.get("samples", 0)),
            "train_samples": int(INTENT_MODEL.get("train_samples", 0)),
            "test_samples": int(INTENT_MODEL.get("test_samples", 0)),
            "features": int(INTENT_MODEL.get("features", 0)),
            "classes": classes,
            "confusion": INTENT_MODEL.get("confusion", []),
        },
        "slots": {
            "algorithm": "Regex + longest-match bilingual lexicon",
            "metrics": INTENT_MODEL.get("slots", {}),
            "rooms": len(SLOT_LEXICON.get("rooms", {})),
            "device_types": len(SLOT_LEXICON.get("device_types", {})),
            "synonyms": sum(len(v) for group in SLOT_LEXICON.values() for v in group.values()),
        },
        "q": {
            "algorithm": Q_MODEL.get("algorithm", "Tabular Q-Learning"),
            "metrics": Q_MODEL.get("metrics", {}),
            "metrics_live": _policy_payload()["metrics"],
            "actions": homebrain.ACTIONS,
            "states": int(Q_MODEL.get("states_visited", 0)),
            "episodes": int(Q_MODEL.get("episodes", 0)),
            "alpha": Q_MODEL.get("alpha", 0.0),
            "gamma": Q_MODEL.get("gamma", 0.0),
            "epsilon_final": Q_MODEL.get("epsilon_final", 0.0),
            "policy": Q_MODEL.get("policy", []),
        },
        "kg": {
            "nodes": len(GRAPH.get("nodes", [])),
            "edges": len(GRAPH.get("edges", [])),
            "rooms": len(DEVICES_DATA.get("rooms", [])),
            "devices": len(DEVICES_DATA.get("devices", [])),
            "dependencies": len(DEVICES_DATA.get("dependencies", [])),
        },
        "rules": SCENES_DATA.get("rules", []),
        "meta": HOME_META,
    })


@bp.get("/graph")
@login_required
def graph():
    """返回设备知识图谱（方法页可视化）。"""
    # ↓ 返回。
    return jsonify({"ok": True, **GRAPH})


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理员总览：所有用户的指令、场景、冲突与自定义场景。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 用户数（有运行记录的）。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM sh_scene_runs", one=True)["c"]
    # ↓ 总运行数。
    runs = db.query("SELECT COUNT(*) AS c FROM sh_scene_runs", one=True)["c"]
    # ↓ 指令数。
    commands = db.query("SELECT COUNT(*) AS c FROM sh_scene_runs WHERE scene_id LIKE 'intent:%'", one=True)["c"]
    # ↓ 冲突次数。
    conflicts = db.query("SELECT COUNT(*) AS c FROM sh_scene_runs WHERE conflicts_json != '[]'", one=True)["c"]
    # ↓ 自定义场景数。
    custom = db.query("SELECT COUNT(*) AS c FROM sh_custom_scenes", one=True)["c"]
    # ↓ 状态行数。
    state_rows = db.query("SELECT COUNT(*) AS c FROM sh_device_state", one=True)["c"]
    # ↓ 最近运行。
    recent = db.query(
        "SELECT r.id, r.scene_id, r.scene_name_en, r.scene_name_zh, r.status, r.action_count, r.created_at, u.username FROM sh_scene_runs r JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 25")
    # ↓ 按场景分组。
    by_scene = db.query("SELECT scene_id, COUNT(*) AS c FROM sh_scene_runs GROUP BY scene_id ORDER BY c DESC LIMIT 10")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "users": users,
        "runs": runs,
        "commands": commands,
        "scene_runs": runs - commands,
        "conflicts": conflicts,
        "custom_scenes": custom,
        "state_rows": state_rows,
        "recent": recent,
        "by_scene": [{"scene_id": row["scene_id"], "count": row["c"]} for row in by_scene],
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
