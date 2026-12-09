# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释，必须用 UTF-8 保存。
"""
domain.py —— 强化学习资源调度模拟器（DispatchRL）业务后端。

功能概览：
1. 地图：从 data_seed/maps.json 读取三张 12×12 地图（开阔新城、老城窄巷、跨河配送）；
2. 训练：接收回合数、学习率、折扣因子、探索率等参数，在线训练表格型 Q-Learning，
   返回训练曲线、评估指标与策略路径；
3. 模拟：把学习策略与 A* 放在同一张拥堵图上比较，输出路径、步数、奖励与分段结果；
4. 拥堵：按用户保存“实时拥堵”场景，支持设置、追加、删除与清空；
5. Q 表：导出预训练或在线训练的 Q 表（JSON），供答辩展示与离线复现；
6. 历史：训练记录列表、详情与删除（严格校验归属，管理员可查看全部）；
7. 统计与管理端总览：个人训练统计、预训练模型卡片、管理员全局视图；
8. 所有关键操作写入平台审计日志。

算法全部来自 app/core/grid_dispatch.py 与 app/core/rl.py，本文件只负责参数校验、
数据持久化、权限与 JSON 组织，保持业务逻辑与算法实现分离。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写地图、指标、Q 表与请求体。
import math  # ↑ 分页与曲线抽稀时的向上取整。
import os  # ↑ 拼接模型、数据与 Q 表文件路径。
import threading  # ↑ 保护进程级缓存，Waitress 多线程下避免竞态。
import time  # ↑ 统计在线训练耗时与生成时间戳。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户、JSON 响应与请求对象。

from . import config, db  # ↑ 路径、数据库与时间工具。
from .auth import login_required  # ↑ 业务接口默认要求登录。
from .core import grid_dispatch as gd  # ↑ 本项目新增的网格派件环境、训练循环与 A*。

# ↓ 业务蓝图：前缀固定为 /api/domain/rl，避免与平台接口冲突。
bp = Blueprint("dispatch_rl", __name__, url_prefix="/api/domain/rl")


# ------------------------------ 资源加载 ------------------------------


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹文件读取与解析。
    try:
        # ↓ UTF-8 打开，保留中文。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    # ↓ 任何异常都退回默认值，避免一个坏文件导致整个应用 500。
    except Exception:
        # ↓ 返回默认。
        return default


# ↓ 读取地图定义；EXE 运行时从 PyInstaller 解压目录的 data_seed 读取。
MAP_DOC = _load_json(os.path.join(config.SEED_DIR, "maps.json"), {"maps": []})
# ↓ 读取训练预设。
PRESET_DOC = _load_json(os.path.join(config.SEED_DIR, "presets.json"), {"presets": [], "defaults": {}})
# ↓ 读取方法说明语料：Method/About 页面使用，离线可读。
CORPUS_DOC = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"documents": []})
# ↓ 读取预训练指标：训练脚本生成，缺失时页面仍可运行（只是没有基线数字）。
PRETRAINED = _load_json(os.path.join(config.MODEL_DIR, "metrics.json"), {})

# ↓ 地图模板字典：key -> 原始字典，保持 JSON 中的顺序。
MAP_TEMPLATES: dict[str, dict] = {str(item.get("key")): item for item in MAP_DOC.get("maps", [])}
# ↓ 如果没有读到地图（极端情况），使用内置兜底地图，保证服务可用。
if not MAP_TEMPLATES:
    # ↓ 兜底：10×10 开阔地图，起点左上、三个目标。
    MAP_TEMPLATES["open"] = {
        "key": "open",
        "name": {"en": "Open grid", "zh": "开阔新城"},
        "rows": 10,
        "cols": 10,
        "start": [0, 0],
        "targets": [[0, 9], [9, 0], [9, 9]],
        "obstacles": [[4, 4], [4, 5], [5, 4], [5, 5]],
        "congestion": {"density_start": 0.015, "density_end": 0.05, "rate": 0.7,
                       "max_severity": 3, "switch_every": 25},
    }

# ↓ 进程级缓存：run_id -> (agent, game_map, signature)，避免重复读 Q 表文件。
_AGENT_CACHE: dict[str, tuple] = {}
# ↓ 预训练智能体缓存：map_key -> (agent, game_map, signature)。
_PRETRAINED_CACHE: dict[str, tuple] = {}
# ↓ 用户拥堵场景："{user_id}:{map_key}" -> {(r,c): severity}。
_SCENARIOS: dict[str, dict] = {}
# ↓ 缓存锁：训练请求并发时保护上述字典。
_LOCK = threading.Lock()
# ↓ 在线训练 Q 表目录：放在可写数据目录，不能写进只读的 models/。
QTABLE_DIR = os.path.join(config.DATA_DIR, "qtables")


def _ensure_qtable_dir() -> None:
    """确保在线 Q 表目录存在。"""
    # ↓ exist_ok=True 保证重复调用安全。
    os.makedirs(QTABLE_DIR, exist_ok=True)


def _param_float(data: dict, key: str, default: float) -> float:
    """读取浮点参数；缺失或空串时使用默认值，保留用户显式传入的 0。"""
    # ↓ 取出原始值。
    value = data.get(key)
    # ↓ 缺失或空串才用默认值；0 是合法输入，不能被 `or` 吞掉。
    if value is None or value == "":
        # ↓ 默认值。
        return float(default)
    # ↓ 转换并返回。
    return float(value)


def _param_int(data: dict, key: str, default: int) -> int:
    """读取整数参数；缺失或空串时使用默认值。"""
    # ↓ 取出原始值。
    value = data.get(key)
    # ↓ 缺失或空串才用默认值。
    if value is None or value == "":
        # ↓ 默认值。
        return int(default)
    # ↓ 转换并返回。
    return int(value)


def _map_template(map_key: str) -> dict:
    """按 key 取地图模板；未知 key 回退到第一张地图。"""
    # ↓ 已知 key。
    if map_key in MAP_TEMPLATES:
        # ↓ 返回模板。
        return MAP_TEMPLATES[map_key]
    # ↓ 未知 key：返回第一张地图的 key。
    first_key = next(iter(MAP_TEMPLATES))
    # ↓ 返回。
    return MAP_TEMPLATES[first_key]


def _map_from_payload(data: dict) -> gd.DispatchMap:
    """从请求体构造地图：支持模板 + 障碍/起点/目标覆盖（前端编辑器使用）。

    请求格式（都可选）：
        {"map": "open", "layout": {"obstacles": [[r,c],...], "start": [r,c], "targets": [[r,c],...]}}
    或直接 {"map": "open", "obstacles": [...], "start": [...], "targets": [...]}。
    """
    # ↓ 地图 key：限制长度，避免异常输入撑爆数据库。
    map_key = str(data.get("map") or data.get("map_key") or "open")[:40]
    # ↓ 模板。
    template = _map_template(map_key)
    # ↓ 复制模板，避免修改全局字典。
    payload = dict(template)
    # ↓ 覆盖布局：优先 layout 子对象，其次顶层字段。
    layout = data.get("layout") if isinstance(data.get("layout"), dict) else data
    # ↓ 起点覆盖。
    if isinstance(layout, dict) and layout.get("start") is not None:
        # ↓ 写入。
        payload["start"] = layout.get("start")
    # ↓ 目标覆盖。
    if isinstance(layout, dict) and layout.get("targets") is not None:
        # ↓ 写入。
        payload["targets"] = layout.get("targets")
    # ↓ 障碍覆盖。
    if isinstance(layout, dict) and layout.get("obstacles") is not None:
        # ↓ 写入。
        payload["obstacles"] = layout.get("obstacles")
    # ↓ 保留模板的拥堵课程配置；请求不需要改它。
    payload["congestion"] = template.get("congestion", {})
    # ↓ 构造 DispatchMap；非法坐标会抛 ValueError，由调用方转成 400。
    game_map = gd.build_map(payload)
    # ↓ 起点必须可通行：如果用户把起点设在障碍或越界位置，回退模板起点。
    if not game_map.inside(*game_map.start) or game_map.start in game_map.obstacles:
        # ↓ 使用模板起点。
        fallback = gd.build_map(dict(template, obstacles=[]))
        # ↓ 覆盖。
        game_map.start = fallback.start
        # ↓ 重新清理障碍（避免起点被覆盖后仍留在障碍集合）。
        game_map.obstacles.discard(game_map.start)
    # ↓ 返回。
    return game_map


def _signature(game_map: gd.DispatchMap) -> str:
    """计算地图布局指纹：用于判断 Q 表是否与当前障碍/起点/目标匹配。"""
    # ↓ JSON 排序后序列化，保证同样布局得到同样字符串。
    return json.dumps({
        "rows": game_map.rows,
        "cols": game_map.cols,
        "start": list(game_map.start),
        "targets": [list(t) for t in game_map.targets],
        "obstacles": [list(o) for o in sorted(game_map.obstacles)],
    }, sort_keys=True, ensure_ascii=False)


def _scenario_key(map_key: str) -> str:
    """生成用户级拥堵场景键。"""
    # ↓ 用冒号分隔，避免不同用户或地图互相覆盖。
    return str(g.user["id"]) + ":" + str(map_key)


def _get_scenario(map_key: str) -> dict:
    """读取当前用户在某张地图上的拥堵场景（副本）。"""
    # ↓ 加锁读取。
    with _LOCK:
        # ↓ 取副本，避免调用方修改缓存。
        return dict(_SCENARIOS.get(_scenario_key(map_key), {}))


def _set_scenario(map_key: str, congestion: dict) -> dict:
    """写入当前用户的拥堵场景并返回副本。"""
    # ↓ 加锁写入。
    with _LOCK:
        # ↓ 保存。
        _SCENARIOS[_scenario_key(map_key)] = dict(congestion)
        # ↓ 返回副本。
        return dict(_SCENARIOS[_scenario_key(map_key)])


def _sanitize_cells(cells, game_map: gd.DispatchMap) -> dict:
    """把前端传来的拥堵列表清洗成“合法格 -> 严重度”。"""
    # ↓ 结果。
    out: dict[tuple[int, int], int] = {}
    # ↓ 必须是列表。
    if not isinstance(cells, list):
        # ↓ 非法输入返回空。
        return out
    # ↓ 遍历每个格子。
    for item in cells:
        # ↓ 支持 {"r":..,"c":..,"severity":..} 与 [r,c] / [r,c,severity]。
        if isinstance(item, dict):
            # ↓ 坐标。
            r, c = int(item.get("r", -1)), int(item.get("c", -1))
            # ↓ 严重度默认 1。
            severity = int(item.get("severity", 1) or 1)
        # ↓ 列表形式。
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            # ↓ 坐标。
            r, c = int(item[0]), int(item[1])
            # ↓ 第三个元素可选表示严重度。
            severity = int(item[2]) if len(item) >= 3 else 1
        # ↓ 其它形状忽略。
        else:
            # ↓ 跳过。
            continue
        # ↓ 越界或障碍格不能拥堵。
        if not game_map.walkable(r, c):
            # ↓ 跳过。
            continue
        # ↓ 严重度夹在 1..5，前端只用 1..3。
        out[(r, c)] = max(1, min(5, severity))
    # ↓ 返回。
    return out


def _resolve_congestion(game_map: gd.DispatchMap, data: dict, density: float = 0.05,
                        max_steps: int = 170) -> dict:
    """决定本次请求使用的拥堵图：显式 > 用户场景 > 确定性采样。"""
    # ↓ 显式传入优先。
    if isinstance(data.get("congestion"), list):
        # ↓ 清洗后返回。
        return _sanitize_cells(data.get("congestion"), game_map)
    # ↓ 用户当前场景。
    scenario = _get_scenario(game_map.key)
    # ↓ 非空则使用。
    if scenario:
        # ↓ 返回。
        return scenario
    # ↓ 都没有：用固定种子采样一张图，保证同一地图每次显示一致。
    env = gd.DispatchEnv(game_map, density=density, rate=1.0, max_steps=max_steps, seed=5)
    # ↓ 重置即采样。
    env.reset()
    # ↓ 返回采样结果。
    return dict(env.congestion)


def _congestion_json(congestion: dict) -> list[dict]:
    """把拥堵字典转成前端列表。"""
    # ↓ 复用核心模块的排序逻辑。
    return gd.congestion_to_list(congestion)


def _map_public(game_map: gd.DispatchMap, congestion: dict | None = None) -> dict:
    """返回给前端的地图 JSON：布局 + 当前拥堵 + 目标数量。"""
    # ↓ 基础字段。
    payload = game_map.to_dict()
    # ↓ 活跃拥堵。
    payload["active_congestion"] = _congestion_json(congestion or {})
    # ↓ 目标数量。
    payload["target_count"] = len(game_map.targets)
    # ↓ 双语描述：地图库与运营页展示。
    payload["description"] = _map_template(game_map.key).get("description", {"en": "", "zh": ""})
    # ↓ 返回。
    return payload


# ------------------------------ Q 表加载 ------------------------------


def _agent_from_row(row: dict):
    """从数据库历史行恢复 Q 表智能体与地图；失败返回 (None, None)。"""
    # ↓ 缓存键。
    cache_key = "run:" + str(row["id"])
    # ↓ 先查缓存。
    with _LOCK:
        # ↓ 命中直接返回。
        if cache_key in _AGENT_CACHE:
            # ↓ 返回缓存。
            return _AGENT_CACHE[cache_key][0], _AGENT_CACHE[cache_key][1]
    # ↓ Q 表文件路径。
    path = os.path.join(QTABLE_DIR, "run_" + str(row["id"]) + ".json")
    # ↓ 文件不存在则无法恢复策略。
    if not os.path.isfile(path):
        # ↓ 返回空。
        return None, None
    # ↓ 从 layout_json 恢复地图。
    try:
        # ↓ 解析布局。
        layout = json.loads(row.get("layout_json") or "{}")
        # ↓ 构造地图。
        game_map = gd.build_map(layout)
    # ↓ 布局损坏时退回模板。
    except Exception:
        # ↓ 使用模板。
        game_map = gd.build_map(_map_template(row.get("map_key", "open")))
    # ↓ 构造智能体并加载 Q 表；学习参数不影响推理，只有动作数需要一致。
    agent = gd.build_agent(alpha=row.get("alpha", 0.2), gamma=row.get("gamma", 0.95),
                           epsilon=row.get("epsilon", 0.3), decay=0.995, seed=26)
    # ↓ 加载。
    agent.load(path)
    # ↓ 写缓存。
    with _LOCK:
        # ↓ 保存。
        _AGENT_CACHE[cache_key] = (agent, game_map, _signature(game_map))
    # ↓ 返回。
    return agent, game_map


def _pretrained_agent(map_key: str):
    """加载 models/ 下的预训练 Q 表；缺失时返回启发式初始化的空表。"""
    # ↓ 缓存键。
    cache_key = str(map_key)
    # ↓ 查缓存。
    with _LOCK:
        # ↓ 命中。
        if cache_key in _PRETRAINED_CACHE:
            # ↓ 返回。
            return _PRETRAINED_CACHE[cache_key][0], _PRETRAINED_CACHE[cache_key][1]
    # ↓ 地图。
    game_map = gd.build_map(_map_template(map_key))
    # ↓ Q 表路径。
    path = os.path.join(config.MODEL_DIR, "qtable_" + game_map.key + ".json")
    # ↓ 构造智能体。
    agent = gd.build_agent(seed=26)
    # ↓ 有预训练文件则加载。
    if os.path.isfile(path):
        # ↓ 加载。
        agent.load(path)
    # ↓ 否则用 BFS 启发式初始化，仍能得到合理路径（但训练指标会显示为空）。
    else:
        # ↓ 初始化。
        gd.initialize_heuristic(agent, game_map)
    # ↓ 写缓存。
    with _LOCK:
        # ↓ 保存。
        _PRETRAINED_CACHE[cache_key] = (agent, game_map, _signature(game_map))
    # ↓ 返回。
    return agent, game_map


def _auto_train(game_map: gd.DispatchMap, data: dict, density: float, max_steps: int) -> gd.QLearning:
    """在自定义布局上快速训练一个小模型，用于“改完障碍直接模拟”的场景。"""
    # ↓ 学习参数：优先使用请求参数，否则用默认值。
    alpha = _param_float(data, "alpha", 0.2)
    # ↓ 折扣因子。
    gamma = _param_float(data, "gamma", 0.95)
    # ↓ 初始探索率。
    epsilon = _param_float(data, "epsilon", 0.3)
    # ↓ 构造智能体。
    agent = gd.build_agent(alpha=alpha, gamma=gamma, epsilon=epsilon, decay=0.995, seed=29)
    # ↓ 启发式初始化。
    gd.initialize_heuristic(agent, game_map)
    # ↓ 构造训练环境：短训练，控制在 2 秒内。
    env = gd.DispatchEnv(game_map, density=density, rate=0.7, max_steps=max_steps,
                         switch_every=25, seed=31)
    # ↓ 训练 160 回合；对 12×12 地图通常不到 0.1 秒。
    gd.train_agent(agent, env, episodes=160, max_steps=max_steps, time_budget=2.0,
                   density_start=float(game_map.congestion_config.get("density_start", density)),
                   density_end=density)
    # ↓ 返回。
    return agent


def _resolve_agent(game_map: gd.DispatchMap, data: dict, density: float, max_steps: int):
    """为模拟请求选择策略：指定历史 > 最新历史 > 预训练 > 现场快速训练。"""
    # ↓ 请求指定的 run_id。
    run_id = int(data.get("run_id") or 0)
    # ↓ 说明来源，前端会显示徽标。
    source = "pretrained"
    # ↓ 命中的历史行。
    run_row = None
    # ↓ 指定历史：必须属于当前用户（管理员例外）。
    if run_id:
        # ↓ 查询并校验归属。
        run_row = _owned_run(run_id)
        # ↓ 不存在或无权。
        if not run_row:
            # ↓ 返回错误标记。
            return None, None, "forbidden", None
        # ↓ 恢复智能体。
        agent, run_map = _agent_from_row(run_row)
        # ↓ 布局必须一致，否则策略会在新障碍上撞墙。
        if agent is not None and _signature(run_map) == _signature(game_map):
            # ↓ 返回。
            return agent, game_map, "run", run_row
        # ↓ 布局不一致：继续尝试预训练或现场训练。
        source = "auto_layout"
    # ↓ 未指定历史：尝试该用户在该地图上的最新训练。
    if not run_id:
        # ↓ 最新一条。
        latest = db.query("SELECT * FROM rl_runs WHERE user_id = ? AND map_key = ? ORDER BY id DESC LIMIT 1",
                          (g.user["id"], game_map.key), one=True)
        # ↓ 存在则尝试复用。
        if latest:
            # ↓ 恢复。
            agent, run_map = _agent_from_row(latest)
            # ↓ 布局一致才可用。
            if agent is not None and _signature(run_map) == _signature(game_map):
                # ↓ 返回。
                return agent, game_map, "latest", latest
    # ↓ 预训练模型：只对模板布局有效。
    agent, pre_map = _pretrained_agent(game_map.key)
    # ↓ 布局一致且文件存在则使用。
    pre_path = os.path.join(config.MODEL_DIR, "qtable_" + game_map.key + ".json")
    if os.path.isfile(pre_path) and _signature(pre_map) == _signature(game_map):
        # ↓ 返回。
        return agent, game_map, "pretrained", None
    # ↓ 最后兜底：现场快速训练。
    agent = _auto_train(game_map, data, density, max_steps)
    # ↓ 返回。
    return agent, game_map, source if source != "pretrained" else "auto", run_row


def _owned_run(run_id: int) -> dict | None:
    """读取训练记录并校验归属：普通用户只能访问自己的，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM rl_runs WHERE id = ?", (run_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回空。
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


# ------------------------------ 数据结构 ------------------------------

SCHEMA = """
         -- ↓ 训练记录表：一次训练对应一条记录，保存参数、指标、曲线、布局与策略路径。
         CREATE TABLE IF NOT EXISTS rl_runs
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
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'live',        -- 来源：live=在线训练，pretrained=预训练基线
             map_key
             TEXT
             NOT
             NULL,          -- 地图标识
             map_name
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 双语地图名（JSON）
             episodes
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 实际训练回合
             alpha
             REAL
             NOT
             NULL
             DEFAULT
             0.2,           -- 学习率
             gamma
             REAL
             NOT
             NULL
             DEFAULT
             0.95,          -- 折扣因子
             epsilon
             REAL
             NOT
             NULL
             DEFAULT
             0.3,           -- 初始探索率
             max_steps
             INTEGER
             NOT
             NULL
             DEFAULT
             170,           -- 每回合步数上限
             density
             REAL
             NOT
             NULL
             DEFAULT
             0.05,          -- 拥堵密度
             success_rate
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 评估成功率（Q 策略）
             avg_reward
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 评估平均奖励（Q 策略）
             avg_steps
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 评估平均步数（Q 策略）
             q_states
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 学习覆盖状态数
             astar_success
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- A* 成功率
             astar_reward
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- A* 平均奖励
             astar_steps
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- A* 平均步数
             train_seconds
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 训练耗时
             layout_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 地图布局（JSON）
             metrics_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 评估与训练指标（JSON）
             curves_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 训练曲线（JSON）
             path_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 策略路径与拥堵场景（JSON）
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 个人历史按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_rl_runs_user ON rl_runs(user_id, created_at DESC);
-- ↓ 地图维度统计。
         CREATE INDEX IF NOT EXISTS idx_rl_runs_map ON rl_runs(map_key, created_at DESC); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def _run_payload(row: dict, detail: bool = False) -> dict:
    """把数据库行转成前端结构；detail=True 时附带完整指标与曲线。"""
    # ↓ 解析地图名。
    try:
        # ↓ 存储时是 JSON 字符串。
        map_name = json.loads(row.get("map_name") or "{}")
    # ↓ 解析失败时用 key 兜底。
    except Exception:
        # ↓ 兜底。
        map_name = {"en": row.get("map_key", ""), "zh": row.get("map_key", "")}
    # ↓ 基础结构。
    payload = {
        "id": row["id"],
        "source": row.get("source", "live"),
        "map_key": row["map_key"],
        "map_name": map_name,
        "episodes": row.get("episodes", 0),
        "alpha": row.get("alpha", 0.2),
        "gamma": row.get("gamma", 0.95),
        "epsilon": row.get("epsilon", 0.3),
        "max_steps": row.get("max_steps", 170),
        "density": row.get("density", 0.05),
        "success_rate": row.get("success_rate", 0),
        "avg_reward": row.get("avg_reward", 0),
        "avg_steps": row.get("avg_steps", 0),
        "q_states": row.get("q_states", 0),
        "astar": {
            "success_rate": row.get("astar_success", 0),
            "avg_reward": row.get("astar_reward", 0),
            "avg_steps": row.get("astar_steps", 0),
        },
        "train_seconds": row.get("train_seconds", 0),
        "created_at": row.get("created_at", ""),
    }
    # ↓ 详情模式追加 JSON 字段。
    if detail:
        # ↓ 安全解析辅助。
        def _json_field(name: str, default):
            # ↓ try 包裹。
            try:
                # ↓ 解析。
                return json.loads(row.get(name) or json.dumps(default))
            # ↓ 失败返回默认。
            except Exception:
                # ↓ 默认。
                return default

        # ↓ 指标。
        payload["metrics"] = _json_field("metrics_json", {})
        # ↓ 曲线。
        payload["curves"] = _json_field("curves_json", {})
        # ↓ 策略路径。
        payload["policy"] = _json_field("path_json", {})
        # ↓ 布局。
        payload["layout"] = _json_field("layout_json", {})
    # ↓ 返回。
    return payload


def _compact_curves(curves: dict, limit: int = 400) -> dict:
    """把训练曲线抽稀到 limit 个点，避免历史表无限膨胀。"""
    # ↓ 结果。
    out = {}
    # ↓ 遍历每个序列。
    for key, values in (curves or {}).items():
        # ↓ 非列表直接保留（例如 window 是整数）。
        if not isinstance(values, list):
            # ↓ 保留。
            out[key] = values
            # ↓ 下一个。
            continue
        # ↓ 长度未超限则原样返回。
        if len(values) <= limit:
            # ↓ 保留。
            out[key] = values
            # ↓ 下一个。
            continue
        # ↓ 计算步长。
        step = int(math.ceil(len(values) / float(limit)))
        # ↓ 抽稀并保证最后一个点被保留。
        sampled = values[::step]
        # ↓ 补上最后一个点。
        if values and sampled[-1] != values[-1]:
            # ↓ 追加。
            sampled.append(values[-1])
        # ↓ 写入。
        out[key] = sampled
    # ↓ 返回。
    return out


def _policy_payload(agent: gd.QLearning, game_map: gd.DispatchMap, congestion: dict,
                    max_steps: int) -> dict:
    """生成“Q 策略 vs A*”的路径与分段结果。"""
    # ↓ 调用核心模块：内部会做 Q 路径、A* 路径、评分与分段。
    return gd.dispatch_legs(agent, game_map, congestion, max_steps=max_steps)


def _train_response(game_map: gd.DispatchMap, agent: gd.QLearning, train_stats: dict,
                    eval_stats: dict, policy: dict, params: dict, seconds: float,
                    run_id: int, congestion: dict) -> dict:
    """组织训练接口的响应体。"""
    # ↓ 返回。
    return {
        "ok": True,
        "run_id": run_id,
        "map": _map_public(game_map, congestion),
        "params": params,
        "stats": {
            "episodes": train_stats["episodes"],
            "requested_episodes": train_stats["requested_episodes"],
            "seconds": train_stats["seconds"],
            "success_rate_last": train_stats["success_rate_last"],
            "avg_reward_last": train_stats["avg_reward_last"],
            "q_states": train_stats["q_states"],
            "q_table": train_stats["q_table"],
            "initial_states": params.get("initial_states", 0),
        },
        "curves": {
            "rewards": train_stats["rewards"],
            "success": train_stats["success"],
            "success_curve": train_stats["success_curve"],
            "steps": train_stats["steps"],
            "epsilon": train_stats["epsilon"],
            "congestion": train_stats["congestion"],
            "density": train_stats["density"],
            "window": train_stats["window"],
        },
        "eval": eval_stats,
        "policy": policy,
        "congestion": _congestion_json(congestion),
        "seconds": seconds,
    }


# ------------------------------ 接口：地图 ------------------------------


@bp.get("/maps")
@login_required
def maps():
    """返回全部地图、预设、预训练基线与当前用户的拥堵场景。"""
    # ↓ 逐张地图组装。
    items = []
    # ↓ 遍历模板顺序。
    for key in MAP_TEMPLATES:
        # ↓ 构造地图。
        game_map = gd.build_map(_map_template(key))
        # ↓ 当前用户场景。
        scenario = _get_scenario(key)
        # ↓ 地图 JSON。
        payload = _map_public(game_map, scenario)
        # ↓ 预训练指标摘要。
        pre = (PRETRAINED.get("maps") or {}).get(key, {})
        # ↓ 评估摘要。
        payload["pretrained"] = pre.get("eval", {})
        # ↓ 训练摘要。
        payload["pretrained_train"] = pre.get("train", {})
        # ↓ 追加。
        items.append(payload)
    # ↓ 用户最新训练记录：每张地图一条。
    latest = []
    # ↓ 遍历地图查询。
    for key in MAP_TEMPLATES:
        # ↓ 查询最新。
        row = db.query("SELECT id, map_key, success_rate, avg_reward, avg_steps, episodes, created_at, source "
                       "FROM rl_runs WHERE user_id = ? AND map_key = ? ORDER BY id DESC LIMIT 1",
                       (g.user["id"], key), one=True)
        # ↓ 有记录则追加。
        if row:
            # ↓ 追加。
            latest.append(row)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "maps": items,
        "presets": PRESET_DOC.get("presets", []),
        "defaults": PRESET_DOC.get("defaults", {}),
        "latest_runs": latest,
        "pretrained": PRETRAINED.get("summary", {}),
        "grid": {"rows": items[0]["rows"] if items else 12, "cols": items[0]["cols"] if items else 12},
    })


@bp.get("/congestion")
@login_required
def get_congestion():
    """返回当前用户在某张地图上的拥堵场景。"""
    # ↓ 地图 key。
    map_key = str(request.args.get("map", "open"))[:40]
    # ↓ 场景。
    scenario = _get_scenario(map_key)
    # ↓ 返回。
    return jsonify({"ok": True, "map": map_key, "congestion": _congestion_json(scenario),
                    "count": len(scenario)})


@bp.post("/congestion")
@login_required
def set_congestion():
    """设置/追加/删除拥堵格，模拟“实时注入拥堵”。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 构造地图（用于边界与障碍校验）。
    try:
        # ↓ 地图。
        game_map = _map_from_payload(data)
    # ↓ 非法布局。
    except ValueError as exc:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_layout", "message": str(exc)}), 400
    # ↓ 操作模式：set 覆盖、add 追加、remove 删除。
    mode = str(data.get("mode", "set")).lower()
    # ↓ 清洗输入格子。
    cells = _sanitize_cells(data.get("cells", []), game_map)
    # ↓ 当前场景。
    scenario = _get_scenario(game_map.key)
    # ↓ 覆盖。
    if mode == "set":
        # ↓ 替换。
        scenario = cells
    # ↓ 追加。
    elif mode == "add":
        # ↓ 更新。
        scenario.update(cells)
    # ↓ 删除。
    elif mode == "remove":
        # ↓ 逐个删除。
        for cell in cells:
            # ↓ pop 不存在也不报错。
            scenario.pop(cell, None)
    # ↓ 未知模式。
    else:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_mode", "message": "mode must be set, add or remove."}), 400
    # ↓ 写回。
    stored = _set_scenario(game_map.key, scenario)
    # ↓ 审计。
    db.write_audit("rl.congestion_set", "map=%s mode=%s count=%d" % (game_map.key, mode, len(stored)))
    # ↓ 返回。
    return jsonify({"ok": True, "map": game_map.key, "mode": mode,
                    "congestion": _congestion_json(stored), "count": len(stored)})


@bp.delete("/congestion")
@login_required
def clear_congestion():
    """清空当前用户在某张地图上的拥堵场景。"""
    # ↓ map 可能来自查询串或 JSON。
    data = request.get_json(silent=True) or {}
    # ↓ 取 key。
    map_key = str(request.args.get("map") or data.get("map") or "open")[:40]
    # ↓ 清空。
    _set_scenario(map_key, {})
    # ↓ 审计。
    db.write_audit("rl.congestion_clear", "map=" + map_key)
    # ↓ 返回。
    return jsonify({"ok": True, "map": map_key, "congestion": [], "count": 0})


# ------------------------------ 接口：训练 ------------------------------


@bp.post("/train")
@login_required
def train():
    """在线训练 Q-Learning 并保存记录、Q 表、曲线与策略路径。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 构造地图。
    try:
        # ↓ 地图。
        game_map = _map_from_payload(data)
    # ↓ 非法布局。
    except ValueError as exc:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "bad_layout", "message": str(exc)}), 400
    # ↓ 读取并夹取参数：回合数限制在 20..1500，保证极端输入也能在合理时间内完成。
    episodes = max(20, min(1500, _param_int(data, "episodes", 400)))
    # ↓ 学习率。
    alpha = max(0.01, min(0.9, _param_float(data, "alpha", 0.2)))
    # ↓ 折扣因子。
    gamma = max(0.5, min(0.99, _param_float(data, "gamma", 0.95)))
    # ↓ 初始探索率。
    epsilon = max(0.0, min(1.0, _param_float(data, "epsilon", 0.3)))
    # ↓ 探索率衰减。
    decay = max(0.9, min(1.0, _param_float(data, "epsilon_decay", 0.995)))
    # ↓ 每回合步数上限。
    max_steps = max(30, min(400, _param_int(data, "max_steps", 170)))
    # ↓ 训练拥堵密度。
    density = max(0.0, min(0.12, _param_float(data, "density", 0.05)))
    # ↓ 每回合触发拥堵的概率。
    rate = max(0.0, min(1.0, _param_float(data, "rate", 0.7)))
    # ↓ 评估回合数。
    eval_episodes = max(5, min(80, _param_int(data, "eval_episodes", 30)))
    # ↓ 中途重采样间隔：默认取地图课程配置。
    switch_every = int(data.get("switch_every", game_map.congestion_config.get("switch_every", 25)) or 0)
    # ↓ 间隔夹取。
    switch_every = max(0, min(120, switch_every))
    # ↓ 随机种子。
    seed = int(data.get("seed", 26) or 26)
    # ↓ 参数快照，写入指标与数据库。
    params = {
        "episodes": episodes, "alpha": alpha, "gamma": gamma, "epsilon": epsilon,
        "epsilon_decay": decay, "max_steps": max_steps, "density": density,
        "rate": rate, "eval_episodes": eval_episodes, "switch_every": switch_every, "seed": seed,
    }
    # ↓ 构造智能体。
    agent = gd.build_agent(alpha=alpha, gamma=gamma, epsilon=epsilon, decay=decay, seed=seed)
    # ↓ 启发式初始化。
    initial_states = gd.initialize_heuristic(agent, game_map)
    # ↓ 记录初始化状态数。
    params["initial_states"] = initial_states
    # ↓ 训练环境。
    env = gd.DispatchEnv(game_map, density=density, rate=rate,
                         max_severity=int(game_map.congestion_config.get("max_severity", 3)),
                         max_steps=max_steps, switch_every=switch_every, seed=seed + 1)
    # ↓ 开始计时。
    started = time.perf_counter()
    # ↓ 训练：时间预算 9 秒，确保默认参数远低于 10 秒要求；密度从课程起点逐步升到用户设定值。
    train_stats = gd.train_agent(
        agent, env, episodes=episodes, max_steps=max_steps, time_budget=9.0,
        density_start=float(game_map.congestion_config.get("density_start", density)),
        density_end=density,
    )
    # ↓ 评估：在固定密度下与 A* 对比。
    eval_stats = gd.evaluate_policy(agent, game_map, episodes=eval_episodes,
                                    density=max(density, 0.03), max_steps=max_steps,
                                    max_severity=int(game_map.congestion_config.get("max_severity", 3)),
                                    seed=seed + 2)
    # ↓ 总耗时。
    seconds = round(time.perf_counter() - started, 3)
    # ↓ 当前场景或采样拥堵。
    congestion = _resolve_congestion(game_map, data, density=density, max_steps=max_steps)
    # ↓ 策略路径。
    policy = _policy_payload(agent, game_map, congestion, max_steps=max_steps)
    # ↓ 指标 JSON。
    metrics = {
        "eval": eval_stats,
        "train": {
            "episodes_run": train_stats["episodes"],
            "seconds": train_stats["seconds"],
            "success_rate_last": train_stats["success_rate_last"],
            "avg_reward_last": train_stats["avg_reward_last"],
            "q_states": train_stats["q_states"],
            "q_table": train_stats["q_table"],
            "initial_states": initial_states,
            "final_epsilon": train_stats["epsilon"][-1] if train_stats["epsilon"] else epsilon,
        },
        "config": params,
        "reward_model": {
            "step": gd.STEP_COST, "collision": gd.COLLISION_COST,
            "waypoint": gd.WAYPOINT_REWARD, "finish": gd.FINISH_REWARD,
            "congestion": gd.CONGESTION_UNIT,
        },
        "timing": {"total_seconds": seconds},
    }
    # ↓ 曲线 JSON：数据库里抽稀，响应里返回完整曲线。
    curves = {
        "rewards": train_stats["rewards"],
        "success": train_stats["success"],
        "success_curve": train_stats["success_curve"],
        "steps": train_stats["steps"],
        "epsilon": train_stats["epsilon"],
        "congestion": train_stats["congestion"],
        "density": train_stats["density"],
        "window": train_stats["window"],
    }
    # ↓ 路径 JSON。
    path_payload = {"policy": policy, "congestion": _congestion_json(congestion),
                    "signature": _signature(game_map)}
    # ↓ 写入数据库。
    run_id = db.execute(
        "INSERT INTO rl_runs(user_id, source, map_key, map_name, episodes, alpha, gamma, epsilon, max_steps, "
        "density, success_rate, avg_reward, avg_steps, q_states, astar_success, astar_reward, astar_steps, "
        "train_seconds, layout_json, metrics_json, curves_json, path_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], "live", game_map.key, json.dumps(game_map.name, ensure_ascii=False),
         train_stats["episodes"], alpha, gamma, epsilon, max_steps, density,
         eval_stats["q"]["success_rate"], eval_stats["q"]["avg_reward"], eval_stats["q"]["avg_steps"],
         train_stats["q_states"], eval_stats["astar"]["success_rate"], eval_stats["astar"]["avg_reward"],
         eval_stats["astar"]["avg_steps"], seconds, json.dumps(game_map.to_dict(), ensure_ascii=False),
         json.dumps(metrics, ensure_ascii=False), json.dumps(_compact_curves(curves), ensure_ascii=False),
         json.dumps(path_payload, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 保存 Q 表：文件名为 run_<id>.json，历史详情与模拟都能恢复。
    _ensure_qtable_dir()
    qtable_path = os.path.join(QTABLE_DIR, "run_" + str(run_id) + ".json")
    # ↓ 保存。
    agent.save(qtable_path)
    # ↓ 写缓存。
    with _LOCK:
        # ↓ 保存。
        _AGENT_CACHE["run:" + str(run_id)] = (agent, game_map, _signature(game_map))
    # ↓ 审计。
    db.write_audit("rl.train", "run=%d map=%s episodes=%d seconds=%.2f success=%.2f"
                   % (run_id, game_map.key, train_stats["episodes"], seconds, eval_stats["q"]["success_rate"]))
    # ↓ 返回。
    return jsonify(_train_response(game_map, agent, train_stats, eval_stats, policy, params,
                                   seconds, run_id, congestion))


# ------------------------------ 接口：模拟与多目标派送 ------------------------------


def _simulate_payload(data: dict) -> tuple[dict | None, tuple | None]:
    """模拟公共逻辑：返回 (响应字典, 错误元组)。"""
    # ↓ 构造地图。
    try:
        # ↓ 地图。
        game_map = _map_from_payload(data)
    # ↓ 非法布局。
    except ValueError as exc:
        # ↓ 返回错误。
        return None, ({"ok": False, "error": "bad_layout", "message": str(exc)}, 400)
    # ↓ 步数上限。
    max_steps = max(30, min(400, _param_int(data, "max_steps", 170)))
    # ↓ 拥堵密度：用于没有场景时的确定性采样。
    density = max(0.0, min(0.12, _param_float(data, "density", 0.05)))
    # ↓ 选择策略。
    agent, game_map, source, run_row = _resolve_agent(game_map, data, density, max_steps)
    # ↓ 指定历史无权访问。
    if agent is None and source == "forbidden":
        # ↓ 返回 403。
        return None, ({"ok": False, "error": "forbidden", "message": "This training run is not yours."}, 403)
    # ↓ 拥堵图。
    congestion = _resolve_congestion(game_map, data, density=density, max_steps=max_steps)
    # ↓ 策略与 A* 对比。
    policy = _policy_payload(agent, game_map, congestion, max_steps=max_steps)
    # ↓ 小规模评估：用随机拥堵回合给出成功率/平均步数/平均奖励，避免只看单条路径的偶然性。
    eval_stats = gd.evaluate_policy(
        agent, game_map,
        episodes=max(5, min(20, int(data.get("eval_episodes", 10) or 10))),
        density=max(density, 0.03), max_steps=max_steps,
        max_severity=int(game_map.congestion_config.get("max_severity", 3)),
        seed=41,
    )
    # ↓ 来源说明。
    source_label = source
    # ↓ 历史记录 id。
    run_id = int(run_row["id"]) if run_row else 0
    # ↓ 返回。
    return {
        "ok": True,
        "map": _map_public(game_map, congestion),
        "congestion": _congestion_json(congestion),
        "policy": policy,
        "eval": eval_stats,
        "source": source_label,
        "run_id": run_id,
        "layout_match": True,
    }, None


@bp.post("/simulate")
@login_required
def simulate():
    """用学习策略与 A* 在同一张拥堵图上模拟，返回路径与指标。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 公共逻辑。
    payload, error = _simulate_payload(data)
    # ↓ 错误。
    if error:
        # ↓ 返回错误元组。
        return jsonify(error[0]), error[1]
    # ↓ 审计。
    db.write_audit("rl.simulate", "map=%s source=%s success=%s"
                   % (payload["map"]["key"], payload["source"], payload["policy"]["q"]["success"]))
    # ↓ 返回。
    return jsonify(payload)


@bp.post("/dispatch")
@login_required
def dispatch():
    """多目标派件场景：按指定顺序访问多个目标，并逐段比较 Q 策略与 A*。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 公共逻辑：policy 中已经包含分段结果与总长度/总奖励。
    payload, error = _simulate_payload(data)
    # ↓ 错误。
    if error:
        # ↓ 返回错误元组。
        return jsonify(error[0]), error[1]
    # ↓ 补充派送场景信息。
    payload["dispatch"] = {
        "order": payload["policy"].get("order", []),
        "legs": payload["policy"].get("legs", []),
        "totals": payload["policy"].get("totals", {}),
    }
    # ↓ 同时提供顶层快捷字段，前端 Ops 表格直接使用。
    payload["order"] = payload["dispatch"]["order"]
    payload["legs"] = payload["dispatch"]["legs"]
    payload["totals"] = payload["dispatch"]["totals"]
    # ↓ 审计。
    db.write_audit("rl.dispatch", "map=%s legs=%d" % (payload["map"]["key"], len(payload["dispatch"]["legs"])))
    # ↓ 返回。
    return jsonify(payload)


# ------------------------------ 接口：Q 表与历史 ------------------------------


@bp.get("/qtable")
@login_required
def qtable():
    """返回 Q 表摘要；full=1 时返回完整表，供前端导出 JSON。"""
    # ↓ 参数。
    run_id = int(request.args.get("run_id", 0) or 0)
    # ↓ 地图 key。
    map_key = str(request.args.get("map", "open"))[:40]
    # ↓ 是否返回完整表。
    full = request.args.get("full") == "1"
    # ↓ 最多返回多少条摘要。
    limit = max(5, min(200, int(request.args.get("limit", 40) or 40)))
    # ↓ 智能体与来源。
    agent = None
    # ↓ 会话 id。
    run_row = None
    # ↓ 来源。
    source = "pretrained"
    # ↓ 指定历史。
    if run_id:
        # ↓ 校验归属。
        run_row = _owned_run(run_id)
        # ↓ 不存在或无权。
        if not run_row:
            # ↓ 返回 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Training run not found."}), 404
        # ↓ 恢复。
        agent, _game_map = _agent_from_row(run_row)
        # ↓ 来源。
        source = "run"
        # ↓ 地图 key 以历史为准。
        map_key = run_row["map_key"]
    # ↓ 未指定：取该用户最新记录。
    if agent is None:
        # ↓ 最新记录。
        latest = db.query("SELECT * FROM rl_runs WHERE user_id = ? AND map_key = ? ORDER BY id DESC LIMIT 1",
                          (g.user["id"], map_key), one=True)
        # ↓ 有记录且 Q 表存在。
        if latest:
            # ↓ 恢复。
            agent, _game_map = _agent_from_row(latest)
            # ↓ 成功则记录来源。
            if agent is not None:
                # ↓ 来源。
                source = "latest"
                # ↓ 会话。
                run_row = latest
    # ↓ 仍未加载：预训练。
    if agent is None:
        # ↓ 预训练。
        agent, _game_map = _pretrained_agent(map_key)
        # ↓ 预训练文件是否存在。
        if not os.path.isfile(os.path.join(config.MODEL_DIR, "qtable_" + map_key + ".json")):
            # ↓ 没有模型。
            return jsonify({"ok": False, "error": "no_model",
                            "message": "No Q-table for this map yet. Train first."}), 404
    # ↓ Q 表字典。
    table = dict(agent.q)
    # ↓ 状态数。
    states = len(table)
    # ↓ 按最大绝对 Q 值排序，取前 limit 条。
    ranked = sorted(table.items(), key=lambda item: max(abs(v) for v in item[1]), reverse=True)[:limit]
    # ↓ 摘要条目。
    sample = []
    # ↓ 遍历。
    for state, values in ranked:
        # ↓ 最优动作。
        best_action = max(range(len(values)), key=lambda i: values[i])
        # ↓ 追加。
        sample.append({
            "state": state,
            "values": [round(float(v), 4) for v in values],
            "best_action": best_action,
            "best_action_name": gd.ACTION_NAMES[best_action] if best_action < len(gd.ACTION_NAMES) else "wait",
            "best_value": round(float(values[best_action]), 4),
        })
    # ↓ 基础响应。
    payload = {
        "ok": True,
        "source": source,
        "run_id": int(run_row["id"]) if run_row else 0,
        "map": map_key,
        "n_actions": agent.n_actions,
        "actions": gd.ACTION_NAMES,
        "states": states,
        "sample": sample,
        "full": full,
    }
    # ↓ 完整表只在导出时返回。
    if full:
        # ↓ 写入。
        payload["q"] = table
    # ↓ 审计导出。
    if full:
        # ↓ 记录。
        db.write_audit("rl.qtable_export", "map=%s states=%d run=%s" % (map_key, states, run_id))
    # ↓ 返回。
    return jsonify(payload)


@bp.get("/history")
@login_required
def history():
    """列出训练历史；管理员可用 all=1 查看全部用户。"""
    # ↓ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部记录。
        rows = db.query("SELECT * FROM rl_runs ORDER BY id DESC LIMIT 200")
    # ↓ 普通用户只看自己。
    else:
        # ↓ 自己。
        rows = db.query("SELECT * FROM rl_runs WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 组装轻量列表。
    items = [_run_payload(row, detail=False) for row in rows]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:run_id>")
@login_required
def history_detail(run_id: int):
    """返回单条训练记录的完整指标、曲线与策略。"""
    # ↓ 校验归属。
    row = _owned_run(run_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Training run not found."}), 404
    # ↓ 返回详情。
    return jsonify({"ok": True, "run": _run_payload(row, detail=True)})


@bp.delete("/history/<int:run_id>")
@login_required
def history_delete(run_id: int):
    """删除训练记录与对应 Q 表文件。"""
    # ↓ 校验归属。
    row = _owned_run(run_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Training run not found."}), 404
    # ↓ 删除数据库记录。
    db.execute("DELETE FROM rl_runs WHERE id = ?", (run_id,))
    # ↓ 删除 Q 表文件；失败不影响接口结果。
    try:
        # ↓ 路径。
        path = os.path.join(QTABLE_DIR, "run_" + str(run_id) + ".json")
        # ↓ 存在则删除。
        if os.path.isfile(path):
            # ↓ 删除。
            os.remove(path)
    # ↓ 忽略文件删除异常（例如被其它进程短暂占用）。
    except OSError:
        # ↓ 忽略。
        pass
    # ↓ 清缓存。
    with _LOCK:
        # ↓ pop 不存在也不报错。
        _AGENT_CACHE.pop("run:" + str(run_id), None)
    # ↓ 审计。
    db.write_audit("rl.run_delete", "run=%d map=%s" % (run_id, row["map_key"]))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的训练统计与预训练模型摘要。"""
    # ↓ 总记录数。
    total = db.query("SELECT COUNT(*) AS c, COALESCE(SUM(episodes), 0) AS e, "
                     "COALESCE(MAX(success_rate), 0) AS best, COALESCE(AVG(success_rate), 0) AS avg_success, "
                     "COALESCE(AVG(avg_reward), 0) AS avg_reward, COALESCE(AVG(avg_steps), 0) AS avg_steps "
                     "FROM rl_runs WHERE user_id = ?", (g.user["id"],), one=True)
    # ↓ 按地图聚合。
    by_map = db.query(
        "SELECT map_key, map_name, COUNT(*) AS runs, MAX(success_rate) AS best, AVG(success_rate) AS avg_success, "
        "AVG(avg_reward) AS avg_reward, AVG(avg_steps) AS avg_steps, SUM(episodes) AS episodes, MAX(created_at) AS last_at "
        "FROM rl_runs WHERE user_id = ? GROUP BY map_key ORDER BY runs DESC", (g.user["id"],))
    # ↓ 解析地图名并整理。
    map_rows = []
    # ↓ 遍历。
    for row in by_map:
        # ↓ 解析名称。
        try:
            # ↓ JSON。
            name = json.loads(row.get("map_name") or "{}")
        # ↓ 兜底。
        except Exception:
            # ↓ 用 key。
            name = {"en": row["map_key"], "zh": row["map_key"]}
        # ↓ 追加。
        map_rows.append({
            "map_key": row["map_key"], "map_name": name, "runs": row["runs"],
            "best": row["best"], "avg_success": row["avg_success"], "avg_reward": row["avg_reward"],
            "avg_steps": row["avg_steps"], "episodes": row["episodes"], "last_at": row["last_at"],
        })
    # ↓ 最近一条记录。
    recent = db.query("SELECT * FROM rl_runs WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                      (g.user["id"],), one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total_runs": total["c"],
        "total_episodes": total["e"],
        "best_success": total["best"],
        "avg_success": total["avg_success"],
        "avg_reward": total["avg_reward"],
        "avg_steps": total["avg_steps"],
        "by_map": map_rows,
        "recent": _run_payload(recent, detail=False) if recent else None,
        "pretrained": PRETRAINED.get("summary", {}),
    })


@bp.get("/model")
@login_required
def model_info():
    """返回预训练模型卡片、地图评估与方法参数。"""
    # ↓ 指标。
    metrics = PRETRAINED or {}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": "tabular Q-Learning dispatch agent",
        "algorithm": metrics.get("algorithm", "tabular Q-Learning + A* baseline"),
        "generated_at": metrics.get("generated_at", ""),
        "training": metrics.get("training", {}),
        "reward_model": metrics.get("reward_model", {}),
        "action_space": metrics.get("action_space", gd.ACTION_NAMES),
        "summary": metrics.get("summary", {}),
        "maps": metrics.get("maps", {}),
        "presets": PRESET_DOC.get("presets", []),
        "defaults": PRESET_DOC.get("defaults", {}),
    })


@bp.get("/about")
@login_required
def about():
    """返回方法页需要的离线语料、公式说明与预设。"""
    # ↓ 语料文档。
    documents = CORPUS_DOC.get("documents", [])
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "corpus": documents,
        "presets": PRESET_DOC.get("presets", []),
        "defaults": PRESET_DOC.get("defaults", {}),
        "reward_model": PRETRAINED.get("reward_model", {
            "step": gd.STEP_COST, "collision": gd.COLLISION_COST,
            "waypoint": gd.WAYPOINT_REWARD, "finish": gd.FINISH_REWARD,
            "congestion_per_severity": gd.CONGESTION_UNIT,
        }),
        "formulas": {
            "q_update": "Q(s,a) <- Q(s,a) + alpha [r + gamma * max_a' Q(s',a') - Q(s,a)]",
            "epsilon_greedy": "with probability epsilon choose random action, else argmax_a Q(s,a)",
            "astar": "f(n) = g(n) + h(n), h = Manhattan distance to the current waypoint",
            "congestion_cost": "A* traversal cost = 1 + 2 * severity",
            "reward": "step -1, collision -3, waypoint +60, finish +100, congestion -4 per severity",
        },
        "summary": PRETRAINED.get("summary", {}),
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的训练量、成功率与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 总会话与用户数。
    totals = db.query("SELECT COUNT(*) AS runs, COUNT(DISTINCT user_id) AS users, "
                      "COALESCE(SUM(episodes), 0) AS episodes, COALESCE(AVG(success_rate), 0) AS avg_success "
                      "FROM rl_runs", one=True)
    # ↓ 按地图聚合。
    by_map = db.query("SELECT map_key, COUNT(*) AS runs, AVG(success_rate) AS avg_success, "
                      "AVG(avg_reward) AS avg_reward FROM rl_runs GROUP BY map_key ORDER BY runs DESC")
    # ↓ 按用户聚合。
    by_user = db.query("SELECT u.username, COUNT(*) AS runs, MAX(r.success_rate) AS best, "
                       "AVG(r.success_rate) AS avg_success FROM rl_runs r JOIN users u ON u.id = r.user_id "
                       "GROUP BY r.user_id ORDER BY runs DESC LIMIT 10")
    # ↓ 最近记录。
    recent = db.query("SELECT r.id, r.map_key, r.episodes, r.success_rate, r.avg_reward, r.created_at, u.username "
                      "FROM rl_runs r JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": totals,
        "by_map": by_map,
        "by_user": by_user,
        "recent": recent,
        "pretrained": PRETRAINED.get("summary", {}),
    })


# ------------------------------ 种子数据 ------------------------------


def seed(conn) -> None:
    """创建业务表，并在首次启动时写入预训练基线记录（幂等）。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有记录则不再插入。
    count = conn.execute("SELECT COUNT(*) FROM rl_runs").fetchone()[0]
    # ↓ 非空直接返回。
    if count:
        # ↓ 结束。
        return
    # ↓ demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到用户则无法写入历史。
    if not demo:
        # ↓ 结束。
        return
    # ↓ 预训练指标不存在时无法生成演示记录。
    maps_metrics = (PRETRAINED or {}).get("maps", {})
    # ↓ 逐张地图插入一条基线记录。
    for index, (key, item) in enumerate(maps_metrics.items()):
        # ↓ 评估指标。
        eval_stats = item.get("eval", {})
        # ↓ Q 指标。
        q_eval = eval_stats.get("q", {})
        # ↓ A* 指标。
        a_eval = eval_stats.get("astar", {})
        # ↓ 训练摘要。
        train_stats = item.get("train", {})
        # ↓ 指标 JSON。
        metrics = {
            "eval": eval_stats,
            "train": train_stats,
            "config": item.get("config", {}),
            "source": "pretrained",
        }
        # ↓ 路径 JSON：预训练样本。
        path_payload = {
            "policy": {
                "q": {"path": (eval_stats.get("sample") or {}).get("q_path", []), "success": True},
                "astar": {"path": (eval_stats.get("sample") or {}).get("astar_path", []), "success": True},
                "legs": [],
                "totals": {},
            },
            "congestion": (eval_stats.get("sample") or {}).get("congestion", []),
            "signature": "",
        }
        # ↓ 布局 JSON。
        layout = {
            "key": key,
            "name": item.get("name", {"en": key, "zh": key}),
            "rows": item.get("rows", 12),
            "cols": item.get("cols", 12),
            "start": item.get("start", [0, 0]),
            "targets": item.get("targets", []),
            "obstacles": item.get("obstacles", []),
            "congestion": {},
        }
        # ↓ 插入。
        conn.execute(
            "INSERT INTO rl_runs(user_id, source, map_key, map_name, episodes, alpha, gamma, epsilon, max_steps, "
            "density, success_rate, avg_reward, avg_steps, q_states, astar_success, astar_reward, astar_steps, "
            "train_seconds, layout_json, metrics_json, curves_json, path_json, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (demo[0], "pretrained", key, json.dumps(item.get("name", {}), ensure_ascii=False),
             int(train_stats.get("episodes_run", item.get("config", {}).get("episodes", 0))),
             float(item.get("config", {}).get("alpha", 0.2)),
             float(item.get("config", {}).get("gamma", 0.95)),
             float(item.get("config", {}).get("epsilon", 0.3)),
             int(item.get("config", {}).get("max_steps", 170)),
             float(item.get("config", {}).get("train_density", 0.05)),
             float(q_eval.get("success_rate", 0)), float(q_eval.get("avg_reward", 0)),
             float(q_eval.get("avg_steps", 0)), int(train_stats.get("q_states", 0)),
             float(a_eval.get("success_rate", 0)), float(a_eval.get("avg_reward", 0)),
             float(a_eval.get("avg_steps", 0)), float(train_stats.get("seconds", 0)),
             json.dumps(layout, ensure_ascii=False), json.dumps(metrics, ensure_ascii=False),
             json.dumps({}), json.dumps(path_payload, ensure_ascii=False), db.now_iso()),
        )
    # ↓ 提交由 main.py 的调用方统一处理，但这里再执行一次也无害。
    conn.commit()


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
