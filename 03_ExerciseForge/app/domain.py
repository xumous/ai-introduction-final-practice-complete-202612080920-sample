# -*- coding: utf-8 -*-
# ↑ 编码声明：本模块包含大量中文注释与中文文案，必须使用 UTF-8。
"""
domain.py —— 个性化习题生成器（ExerciseForge）的业务后端。

核心流程：
1. 用训练好的小型 MLP 根据练习行为估计掌握度等级（4 档）；
2. 用 IRT 风格的逻辑回归预测“某学生在某难度题目上的成功率”，据此挑选预计成功率约 72% 的题目；
3. 用决策树把掌握度、薄弱主题、近期正确率路由到 1/2/3 级难度，保证可解释；
4. 用 K-Means 给学生分配“需帮扶 / 稳步提升 / 拔高”三类画像；
5. 用模板 + 字符级 N-gram 困惑度选择变体题干，并打乱选项，使重复练习不完全相同；
6. 判分覆盖选择题、填空题（归一化 + 编辑距离）与编程题（评分要点关键词）；
7. 维护练习历史、错题本、掌握度曲线与统计，管理员可查看并新增题库题目。

所有接口位于 /api/domain/exercise 下，除注明外都需要登录；每次关键操作都写审计日志。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 题库载荷、模型文件与选项顺序都使用 JSON。
import os  # ↑ 读取 models/ 与 data_seed/ 下的文件。
import random  # ↑ 变体种子与选项洗牌。
import re  # ↑ 文本归一化与 ID 清洗。
import time  # ↑ 生成变体种子与管理员题目 ID。
from datetime import datetime, timedelta, timezone  # ↑ 生成演示数据的相对时间。

import numpy as np  # ↑ 模型推理（向量化前向传播）。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径、数据访问层、离线检索/N-gram 门面。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import nlp  # ↑ 字符级 N-gram 与编辑距离。

# ↓ 业务蓝图：所有路由统一挂在 /api/domain/exercise 下，避免与平台接口冲突。
bp = Blueprint("exercise_forge", __name__, url_prefix="/api/domain/exercise")

# ------------------------------ 常量与文案 ------------------------------

# ↓ 六个主题的固定顺序：训练、出题、统计都必须使用同一顺序。
TOPICS = ["cnn", "rnn", "attention", "loss", "optimization", "regularization"]

# ↓ 主题的双语名称，前端直接展示，避免前后端各写一份翻译。
TOPIC_LABELS = {
    "cnn": {"en": "Convolutional networks", "zh": "卷积网络"},
    "rnn": {"en": "Recurrent networks", "zh": "循环网络"},
    "attention": {"en": "Attention & Transformers", "zh": "注意力与 Transformer"},
    "loss": {"en": "Loss functions", "zh": "损失函数"},
    "optimization": {"en": "Optimization", "zh": "优化算法"},
    "regularization": {"en": "Regularization", "zh": "正则化"},
}

# ↓ 三种题型的双语名称。
TYPE_LABELS = {
    "mcq": {"en": "Multiple choice", "zh": "选择题"},
    "fill": {"en": "Fill in the blank", "zh": "填空题"},
    "code": {"en": "Coding task", "zh": "编程题"},
}

# ↓ 掌握度四档的显示文案，下标与 MLP 的类别编号一致。
BAND_LABELS = [
    {"en": "Beginner", "zh": "入门"},
    {"en": "Developing", "zh": "发展中"},
    {"en": "Proficient", "zh": "熟练"},
    {"en": "Advanced", "zh": "拔高"},
]

# ↓ 三级难度的显示文案。
LEVEL_LABELS = {
    1: {"en": "Foundation", "zh": "基础"},
    2: {"en": "Intermediate", "zh": "进阶"},
    3: {"en": "Challenge", "zh": "挑战"},
}

# ↓ 三类学习者画像的显示文案。
CLUSTER_LABELS = {
    "support": {"en": "Needs support", "zh": "需帮扶"},
    "steady": {"en": "Steady progress", "zh": "稳步提升"},
    "advanced": {"en": "Stretch learner", "zh": "拔高型"},
}


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ 用 try 包裹，任何 IO/解析错误都不应阻止应用启动。
    try:
        # ↓ 以 UTF-8 打开，题库中含有中文。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回调用方给的默认值。
        return default


# ↓ 掌握度 MLP 模型（由 ml/train_exercise.py 生成）。
MASTERY_MODEL = _load_json(os.path.join(config.MODEL_DIR, "mastery_mlp.json"), {})
# ↓ IRT 逻辑回归模型。
IRT_MODEL = _load_json(os.path.join(config.MODEL_DIR, "irt_logistic.json"), {})
# ↓ 难度路由决策树。
TREE_MODEL = _load_json(os.path.join(config.MODEL_DIR, "difficulty_tree.json"), {})
# ↓ 学生聚类模型。
CLUSTER_MODEL = _load_json(os.path.join(config.MODEL_DIR, "student_kmeans.json"), {})
# ↓ 训练指标汇总，用于“进度”页与管理端展示。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "exercise_meta.json"), {})

# ↓ 模型缺失时降级为规则层，界面仍可工作，只是精度下降。
HAS_MASTERY = bool(MASTERY_MODEL.get("weights"))
# ↓ IRT 模型是否可用。
HAS_IRT = bool(IRT_MODEL.get("weights"))
# ↓ 决策树是否可用。
HAS_TREE = bool(TREE_MODEL.get("tree"))
# ↓ 聚类模型是否可用。
HAS_CLUSTER = bool(CLUSTER_MODEL.get("centers"))

# ↓ 难度路由的备选前缀：模板 NLG 的候选集合。
VARIANT_PREFIXES = [
    {"en": "", "zh": ""},
    {"en": "Quick check — ", "zh": "快速检验——"},
    {"en": "Recall drill — ", "zh": "回忆练习——"},
    {"en": "Apply it — ", "zh": "应用一下——"},
    {"en": "Spaced review — ", "zh": "间隔复习——"},
]

# ↓ 读取离线语料（用于 N-gram 困惑度与检索证据）。
CORPUS = _load_json(os.path.join(config.SEED_DIR, "dl_corpus.json"), [])

# ↓ 字符级 3-gram 语言模型：用“模板 + 题干”的困惑度挑选更通顺的变体前缀。
NGram = nlp.CharNGram(n=3)
# ↓ 语料非空时才训练，避免空模型导致除零。
if CORPUS:
    # ↓ 把所有段落拼成一段长文本训练字符转移表。
    NGram.train("\n".join(str(item) for item in CORPUS))

# ↓ 复用平台的离线检索引擎：提交答案后补充 1-2 条知识库证据。
BRAIN = llm.get_engine("exercise_forge", ["dl_corpus.json"])


# ------------------------------ 模型推理 ------------------------------

def _mlp_proba(features: list[float]) -> dict:
    """用保存的 MLP 权重做一次前向传播，返回四个掌握度等级的概率。

    知识点：前向传播就是逐层做“线性变换 + ReLU”，最后一层再 softmax。
    这里不依赖训练类，只读取 JSON 权重，因此运行时启动快、包体小。
    """
    # ↓ 模型不可用时返回均匀分布，避免抛异常。
    if not HAS_MASTERY:
        # ↓ 四个等级各 0.25。
        return {0: 0.25, 1: 0.25, 2: 0.25, 3: 0.25}
    # ↓ 取出权重与偏置。
    weights = [np.asarray(w, dtype=np.float64) for w in MASTERY_MODEL["weights"]]
    # ↓ 偏置同样转数组。
    biases = [np.asarray(b, dtype=np.float64) for b in MASTERY_MODEL["biases"]]
    # ↓ 均值与标准差来自训练集，必须一致，否则特征尺度错位。
    mean = np.asarray(MASTERY_MODEL.get("mean", [0.0] * len(features)), dtype=np.float64)
    # ↓ 标准差。
    std = np.asarray(MASTERY_MODEL.get("std", [1.0] * len(features)), dtype=np.float64)
    # ↓ 防止除零。
    std = np.where(std < 1e-9, 1.0, std)
    # ↓ 标准化输入。
    h = (np.asarray(features, dtype=np.float64) - mean) / std
    # ↓ 隐藏层逐层前向，最后一层留到后面单独处理。
    for i in range(len(weights) - 1):
        # ↓ 线性变换 + ReLU。
        h = np.maximum(h @ weights[i] + biases[i], 0.0)
    # ↓ 输出层线性变换。
    logits = h @ weights[-1] + biases[-1]
    # ↓ 减去最大值，保证 exp 不溢出。
    logits = logits - logits.max()
    # ↓ 指数。
    exp = np.exp(logits)
    # ↓ 归一化为概率。
    probs = exp / np.sum(exp)
    # ↓ 类别编号来自模型文件（排序后的 0..3）。
    classes = [int(c) for c in MASTERY_MODEL.get("classes", [0, 1, 2, 3])]
    # ↓ 组装为“等级 -> 概率”的字典。
    return {cls: float(p) for cls, p in zip(classes, probs)}


def _irt_success(theta: float, b: float) -> float:
    """预测能力为 theta 的学生答对难度为 b 的题目的概率。

    训练时使用特征 [theta, b, theta*b]，标准化后过逻辑回归的 softmax；
    交互项让模型能表达“高能力 + 高难度”与“低能力 + 低难度”的不同斜率。
    """
    # ↓ 降级方案：标准 1PL IRT 公式，区分度取 1.15。
    if not HAS_IRT:
        # ↓ sigmoid(1.15 * (theta - b))。
        return float(1.0 / (1.0 + np.exp(-1.15 * (theta - b))))
    # ↓ 构造三维特征。
    x = np.asarray([theta, b, theta * b], dtype=np.float64)
    # ↓ 标准化参数。
    mean = np.asarray(IRT_MODEL.get("mean", [0.0, 0.0, 0.0]), dtype=np.float64)
    # ↓ 标准差。
    std = np.asarray(IRT_MODEL.get("std", [1.0, 1.0, 1.0]), dtype=np.float64)
    # ↓ 防止除零。
    std = np.where(std < 1e-9, 1.0, std)
    # ↓ 标准化。
    z = (x - mean) / std
    # ↓ 权重矩阵形状 (3, 2)。
    W = np.asarray(IRT_MODEL["weights"], dtype=np.float64)
    # ↓ 偏置向量。
    bias = np.asarray(IRT_MODEL["bias"], dtype=np.float64)
    # ↓ 线性得分。
    logits = z @ W + bias
    # ↓ 数值稳定 softmax。
    logits = logits - logits.max()
    # ↓ 指数。
    exp = np.exp(logits)
    # ↓ 概率。
    probs = exp / np.sum(exp)
    # ↓ 类别 [0,1] 中 1 表示答对。
    return float(probs[1])


def _route_level(band: int, weak_index: int, recent_acc: float, streak_norm: float, avg_difficulty: float) -> int:
    """用决策树把行为特征映射到 1/2/3 级难度；模型缺失时退回规则。"""
    # ↓ 无模型时用“掌握度 + 近期表现”的规则。
    if not HAS_TREE:
        # ↓ 基础等级。
        level = band + 1
        # ↓ 近期表现好则加一档。
        if recent_acc > 0.75 and streak_norm >= 0.3:
            # ↓ 提高难度。
            level += 1
        # ↓ 近期表现差则降一档。
        if recent_acc < 0.4:
            # ↓ 降低难度。
            level -= 1
        # ↓ 裁剪到合法区间。
        return int(max(1, min(3, level)))
    # ↓ 组装与训练一致的 5 维特征。
    row = [float(band), float(weak_index), float(recent_acc), float(streak_norm), float(avg_difficulty)]
    # ↓ 从根节点开始。
    node = TREE_MODEL.get("tree") or {}
    # ↓ 防御空树。
    if not node:
        # ↓ 默认进阶难度。
        return 2
    # ↓ 循环下行直到叶节点。
    while node and not node.get("leaf"):
        # ↓ 分裂特征下标。
        idx = int(node.get("feature", 0))
        # ↓ 阈值。
        threshold = float(node.get("threshold", 0.0))
        # ↓ 当前特征值。
        value = row[idx] if idx < len(row) else 0.0
        # ↓ 左子树表示“小于等于阈值”。
        node = node.get("left") if value <= threshold else node.get("right")
        # ↓ 防御空节点。
        if node is None:
            # ↓ 默认进阶。
            return 2
    # ↓ 叶节点保存类别字符串。
    try:
        # ↓ 转整数。
        level = int(node.get("value"))
    except Exception:
        # ↓ 解析失败时默认进阶。
        level = 2
    # ↓ 保证返回值在 1..3。
    return int(max(1, min(3, level)))


def _cluster_of(theta: float, accuracy: float, avg_difficulty: float) -> dict:
    """把学生分配到最近的学生聚类中心，返回聚类编号与语义标签。"""
    # ↓ 无模型时根据 theta 粗略分档。
    if not HAS_CLUSTER:
        # ↓ 低能力归为需帮扶。
        label = "support" if theta < -0.5 else ("advanced" if theta > 0.6 else "steady")
        # ↓ 返回。
        return {"id": 0, "label": label, "label_text": CLUSTER_LABELS[label]}
    # ↓ 聚类中心。
    centers = np.asarray(CLUSTER_MODEL["centers"], dtype=np.float64)
    # ↓ 当前样本。
    x = np.asarray([theta, accuracy, avg_difficulty], dtype=np.float64)
    # ↓ 欧氏距离平方。
    dist = ((centers - x) ** 2).sum(axis=1)
    # ↓ 最近中心的编号。
    cluster_id = int(np.argmin(dist))
    # ↓ 编号到语义标签的映射。
    mapping = CLUSTER_MODEL.get("cluster_label_map", {})
    # ↓ 取出标签。
    label = mapping.get(str(cluster_id), "steady")
    # ↓ 返回结构。
    return {"id": cluster_id, "label": label, "label_text": CLUSTER_LABELS.get(label, CLUSTER_LABELS["steady"])}


def _attempt_features(attempts: list[dict]) -> list[float]:
    """从最近练习记录提取 6 维特征（与训练脚本逐行一致，保证训练/推理同分布）。"""
    # ↓ 只使用最近 40 次。
    recent = attempts[-40:]
    # ↓ 冷启动先验：没有记录时按中性值处理。
    if not recent:
        # ↓ 顺序对应 MASTERY_FEATURES。
        return [0.5, 0.5, 0.5, 0.5, 0.0, 0.0]
    # ↓ 整体正确率。
    acc = float(np.mean([1.0 if a["is_correct"] else 0.0 for a in recent]))
    # ↓ 最近 6 题正确率。
    tail = recent[-6:]
    # ↓ 计算。
    recent_acc = float(np.mean([1.0 if a["is_correct"] else 0.0 for a in tail]))
    # ↓ 已答对题目的难度。
    solved = [float(a["difficulty_b"]) for a in recent if a["is_correct"]]
    # ↓ 平均难度，没有答对时为 0。
    avg_b = float(np.mean(solved)) if solved else 0.0
    # ↓ 映射到 0..1。
    avg_difficulty = float(np.clip((avg_b + 1.5) / 3.0, 0.0, 1.0))
    # ↓ 高难度题正确率（b > 0.4）。
    hard = [1.0 if a["is_correct"] else 0.0 for a in recent if float(a["difficulty_b"]) > 0.4]
    # ↓ 没有高难度记录时用 0.5。
    hard_acc = float(np.mean(hard)) if hard else 0.5
    # ↓ 连对次数。
    streak = 0
    # ↓ 从后往前数。
    for item in reversed(recent):
        # ↓ 遇到错误停止。
        if not item["is_correct"]:
            # ↓ 跳出。
            break
        # ↓ 累加。
        streak += 1
    # ↓ 归一化，最多按 10 次计。
    streak_norm = min(streak, 10) / 10.0
    # ↓ 主题覆盖率。
    coverage = len({a["topic"] for a in recent}) / float(len(TOPICS))
    # ↓ 返回固定顺序。
    return [acc, recent_acc, avg_difficulty, hard_acc, streak_norm, coverage]


def _mastery_snapshot(attempts: list[dict], theta: float) -> dict:
    """计算掌握度快照：特征、四档概率、等级、0..1 分数与学习者画像。"""
    # ↓ 提取特征。
    features = _attempt_features(attempts)
    # ↓ 冷启动：没有任何练习记录时，直接给出入门档，避免模型在没有证据时过度猜测。
    if not attempts:
        # ↓ 返回入门档。
        return {
            "features": features,
            "probs": {"0": 1.0, "1": 0.0, "2": 0.0, "3": 0.0},
            "band": 0,
            "band_label": BAND_LABELS[0],
            "score": 0.0,
            "cluster": _cluster_of(theta, 0.5, features[2]),
        }
    # ↓ MLP 概率。
    probs = _mlp_proba(features)
    # ↓ 证据门控：练习次数越少，允许的最高等级越低，防止“做对一题就判为拔高”。
    #   0..2 次只能入门，3..5 次最高发展中，6..11 次最高熟练，12 次以上才允许拔高。
    sample_count = len(attempts)
    # ↓ 计算当前证据允许的最高等级。
    max_band = 0 if sample_count < 3 else (1 if sample_count < 6 else (2 if sample_count < 12 else 3))
    # ↓ 需要限制时，把超出上限的类别概率清零并重新归一化。
    if max_band < 3:
        # ↓ 只保留允许的等级（直接丢弃超限键，避免它们参与后续期望计算）。
        probs = {k: float(v) for k, v in probs.items() if int(k) <= max_band}
        # ↓ 归一化因子。
        total_prob = sum(probs.values())
        # ↓ 正常归一化；极端情况下退化为“允许等级”上的均匀分布。
        if total_prob > 1e-9:
            # ↓ 按比例归一化。
            probs = {k: v / total_prob for k, v in probs.items()}
        else:
            # ↓ 允许的每个等级均分概率。
            probs = {k: 1.0 / (max_band + 1) for k in range(max_band + 1)}
    # ↓ 取概率最大的等级。
    band = int(max(probs, key=probs.get))
    # ↓ 期望等级 = Σ 概率 × 等级，再除以 3 得到 0..1 的连续分数（比硬分类更平滑）。
    score = float(sum(float(p) * int(k) for k, p in probs.items()) / 3.0)
    # ↓ 聚类画像。
    cluster = _cluster_of(theta, features[0], features[2])
    # ↓ 返回。
    return {
        "features": [round(float(v), 4) for v in features],
        "probs": {str(k): round(float(v), 4) for k, v in probs.items()},
        "band": band,
        "band_label": BAND_LABELS[max(0, min(3, band))],
        "score": round(score, 4),
        "cluster": cluster,
    }


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表结构：题库、练习记录、掌握度画像、错题本。
SCHEMA = """
         -- ↓ 题库表：把 JSON 题目持久化，管理员新增的题目也写在这里。
         CREATE TABLE IF NOT EXISTS exercise_questions
         (
             id
             TEXT
             PRIMARY
             KEY,    -- 题目唯一标识（种子题与管理员题共用命名空间）
             type
             TEXT
             NOT
             NULL,   -- 题型：mcq / fill / code
             topic
             TEXT
             NOT
             NULL,   -- 主题：cnn / rnn / attention / loss / optimization / regularization
             level
             INTEGER
             NOT
             NULL,   -- 难度等级 1/2/3，供筛选与路由使用
             difficulty_b
             REAL
             NOT
             NULL,   -- IRT 难度参数 b，越大越难
             discrimination
             REAL
             NOT
             NULL
             DEFAULT
             1.2,    -- IRT 区分度参数 a
             stem_en
             TEXT
             NOT
             NULL,   -- 英文题干（列表与搜索使用）
             stem_zh
             TEXT
             NOT
             NULL,   -- 中文题干
             payload_json
             TEXT
             NOT
             NULL,   -- 完整题目（选项、答案、解析、评分要点）
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'seed', -- 来源：seed 或 admin
             active
             INTEGER
             NOT
             NULL
             DEFAULT
             1,      -- 是否参与出题
             created_at
             TEXT
             NOT
             NULL    -- 创建时间
         );

-- ↓ 练习记录：每次提交一行，是掌握度估计与历史/统计的唯一事实来源。
         CREATE TABLE IF NOT EXISTS exercise_attempts
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属学生
             question_id
             TEXT
             NOT
             NULL,          -- 题目 ID
             question_type
             TEXT
             NOT
             NULL,          -- 题型快照
             topic
             TEXT
             NOT
             NULL,          -- 主题快照
             level
             INTEGER
             NOT
             NULL,          -- 难度快照
             difficulty_b
             REAL
             NOT
             NULL,          -- 难点参数快照
             predicted
             REAL
             NOT
             NULL
             DEFAULT
             0.5,           -- 出题时预测的成功率（用于计算学习增益）
             answer
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 学生答案（选择题存选项文本）
             correct_answer
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 正确答案（选择题存选项文本）
             correct_answer_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 正确答案中文文本（选择题选项有中英两份）
             is_correct
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否判定为正确
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 得分 0..1（编程题可为部分分）
             time_spent
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 作答耗时（秒）
             theta_after
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 本次作答后的能力估计
             mastery_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 本次作答后的掌握度分数 0..1
             stem_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 题干快照，方便历史列表展示
             stem_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文题干快照
             created_at
             TEXT
             NOT
             NULL           -- 提交时间
         );
-- ↓ 个人历史按用户与时间倒序查询。
         CREATE INDEX IF NOT EXISTS idx_ex_attempts_user ON exercise_attempts(user_id, id DESC);

-- ↓ 掌握度画像：每个学生一行，保存聚合指标与在线更新的能力值 theta。
         CREATE TABLE IF NOT EXISTS exercise_profiles
         (
             user_id
             INTEGER
             PRIMARY
             KEY, -- 学生 ID
             attempts
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- 总练习次数
             correct
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- 总正确数
             accuracy
             REAL
             NOT
             NULL
             DEFAULT
             0,   -- 总正确率
             avg_difficulty
             REAL
             NOT
             NULL
             DEFAULT
             0,   -- 已答对题目的平均难度（0..1）
             theta
             REAL
             NOT
             NULL
             DEFAULT
             0,   -- IRT 能力估计
             band
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- 最近一次 MLP 掌握度等级
             cluster
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- K-Means 画像编号
             streak
             INTEGER
             NOT
             NULL
             DEFAULT
             0,   -- 当前连续答对次数
             last_attempt_at
             TEXT
             NOT
             NULL
             DEFAULT
             '',  -- 最近一次练习时间
             updated_at
             TEXT
             NOT
             NULL
             DEFAULT
             ''   -- 画像更新时间
         );

-- ↓ 错题本：同一学生同一题只保留一行，答错累加次数，答对可自动标记已解决。
         CREATE TABLE IF NOT EXISTS exercise_errors
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属学生
             question_id
             TEXT
             NOT
             NULL,          -- 题目 ID
             topic
             TEXT
             NOT
             NULL,          -- 主题快照
             level
             INTEGER
             NOT
             NULL,          -- 难度快照
             stem_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文题干快照
             stem_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文题干快照
             correct_answer
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 正确答案展示文本
             correct_answer_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 正确答案中文展示文本
             last_answer
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最近一次错误答案
             times_wrong
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 累计答错次数
             resolved
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否已解决
             last_seen_at
             TEXT
             NOT
             NULL,          -- 最近一次答错时间
             UNIQUE
         (
             user_id,
             question_id
         ) -- 同一学生同一题唯一
             );
-- ↓ 错题本按用户与解决状态查询。
         CREATE INDEX IF NOT EXISTS idx_ex_errors_user ON exercise_errors(user_id, resolved, last_seen_at DESC); \
         """


def _iso_minutes_ago(minutes: int) -> str:
    """生成 N 分钟前的 UTC ISO 时间字符串，用于演示历史。"""
    # ↓ 当前 UTC 时间减去时间差，格式与 db.now_iso 保持一致。
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seed_questions(conn) -> None:
    """把 data_seed/questions.json 导入题库（仅当题库为空）。"""
    # ↓ 统计现有题目数。
    count = conn.execute("SELECT COUNT(*) FROM exercise_questions").fetchone()[0]
    # ↓ 已有数据则直接返回，保证幂等。
    if count:
        # ↓ 结束。
        return
    # ↓ 读取题库 JSON。
    items = _load_json(os.path.join(config.SEED_DIR, "questions.json"), [])
    # ↓ 逐个写入。
    for item in items:
        # ↓ 必填字段缺失则跳过，避免坏数据导致启动失败。
        if not item.get("id") or not item.get("type") or not item.get("topic"):
            # ↓ 跳过。
            continue
        # ↓ 插入一行；difficulty_b 来自题目的 b 字段。
        conn.execute(
            "INSERT OR REPLACE INTO exercise_questions(id, type, topic, level, difficulty_b, discrimination, stem_en, stem_zh, payload_json, source, active, created_at) VALUES(?,?,?,?,?,?,?,?,?,'seed',1,?)",
            (
                str(item["id"]),
                str(item["type"]),
                str(item["topic"]),
                int(item.get("level", 2)),
                float(item.get("b", 0.0)),
                float(item.get("a", 1.2)),
                str(item.get("stem_en", "")),
                str(item.get("stem_zh", "")),
                json.dumps(item, ensure_ascii=False),
                db.now_iso(),
            ),
        )


def _seed_demo(conn) -> None:
    """为 demo 用户写入 8 条演示练习、错题与画像（仅当练习表为空）。"""
    # ↓ 已有练习记录则说明不是首次启动，直接返回。
    if conn.execute("SELECT COUNT(*) FROM exercise_attempts").fetchone()[0]:
        # ↓ 结束。
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户则跳过（例如管理员删除了演示账号）。
    if not demo:
        # ↓ 结束。
        return
    # ↓ 取得 student_id。
    user_id = int(demo[0])
    # ↓ 演示记录：题目 ID、是否正确、学生答案、耗时秒数、几分钟前、掌握度分数。
    demo_rows = [
        ("cnn_pool_01", 1, "Max-pooling layer", 42, 60 * 24 * 6, 0.34),
        ("loss_ce_06", 1, "Softmax", 55, 60 * 24 * 5, 0.41),
        ("opt_adam_07", 0, "Dropout and batch normalization", 88, 60 * 24 * 4, 0.40),
        ("attn_scale_05", 0, "To reduce the number of parameters", 74, 60 * 24 * 3, 0.43),
        ("cnn_params_fill", 1, "896", 96, 60 * 24 * 2, 0.52),
        ("reg_dropout_08", 0, "The same random mask is reused", 61, 60 * 24 * 2, 0.55),
        ("rnn_hidden_fill", 1, "hidden", 38, 60 * 23, 0.61),
        ("attn_softmax_fill", 1, "softmax", 44, 60 * 5, 0.66),
    ]
    # ↓ 记录插入结果，用于后面构造错题本与画像。
    inserted = []
    # ↓ 逐条写入。
    for qid, correct, answer, seconds, minutes, mastery in demo_rows:
        # ↓ 查询题目行。
        qrow = conn.execute("SELECT * FROM exercise_questions WHERE id = ?", (qid,)).fetchone()
        # ↓ 题目不存在则跳过（题库被清空时不会报错）。
        if not qrow:
            # ↓ 继续下一条。
            continue
        # ↓ 解析题目，取出正确答案展示文本。
        payload = _load_json_from_text(qrow["payload_json"])
        # ↓ 英文正确答案文本。
        correct_text = _display_answer(payload, "en")
        # ↓ 中文正确答案文本。
        correct_text_zh = _display_answer(payload, "zh")
        # ↓ 写入练习记录；theta 与 mastery 使用演示值。
        conn.execute(
            "INSERT INTO exercise_attempts(user_id, question_id, question_type, topic, level, difficulty_b, predicted, answer, correct_answer, correct_answer_zh, is_correct, score, time_spent, theta_after, mastery_score, stem_en, stem_zh, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                user_id,
                qid,
                qrow["type"],
                qrow["topic"],
                int(qrow["level"]),
                float(qrow["difficulty_b"]),
                0.7,
                str(answer),
                correct_text,
                correct_text_zh,
                1 if correct else 0,
                1.0 if correct else 0.0,
                int(seconds),
                round(-0.45 + mastery, 4),
                float(mastery),
                qrow["stem_en"],
                qrow["stem_zh"],
                _iso_minutes_ago(minutes),
            ),
        )
        # ↓ 记录到列表。
        inserted.append((qrow, bool(correct), str(answer), correct_text, correct_text_zh, minutes))
    # ↓ 没有任何记录插入则结束。
    if not inserted:
        # ↓ 返回。
        return
    # ↓ 构造错题本：答错的题写入，答对的题不写。
    for qrow, correct, answer, correct_text, correct_text_zh, minutes in inserted:
        # ↓ 只处理错题。
        if correct:
            # ↓ 跳过。
            continue
        # ↓ 插入错题行（UNIQUE 冲突时不存在，因为演示表刚刚为空）。
        conn.execute(
            "INSERT INTO exercise_errors(user_id, question_id, topic, level, stem_en, stem_zh, correct_answer, correct_answer_zh, last_answer, times_wrong, resolved, last_seen_at) VALUES(?,?,?,?,?,?,?,?,?,1,0,?)",
            (user_id, qrow["id"], qrow["topic"], int(qrow["level"]), qrow["stem_en"], qrow["stem_zh"], correct_text,
             correct_text_zh, answer, _iso_minutes_ago(minutes)),
        )
    # ↓ 计算画像聚合值。
    total = len(inserted)
    # ↓ 正确数。
    correct_count = sum(1 for item in inserted if item[1])
    # ↓ 正确率。
    accuracy = correct_count / total
    # ↓ 答对题目的平均难度（映射到 0..1）。
    solved = [float(item[0]["difficulty_b"]) for item in inserted if item[1]]
    # ↓ 平均难度映射。
    avg_difficulty = round(float(np.clip((np.mean(solved) + 1.5) / 3.0, 0.0, 1.0)), 4) if solved else 0.5
    # ↓ 演示 theta 设为 0.15，处于“发展中”偏上。
    theta = 0.15
    # ↓ 用 MLP 计算等级（特征由演示记录构造，字段名与运行时特征提取保持一致）。
    features = _attempt_features([
        {"is_correct": item[1], "difficulty_b": float(item[0]["difficulty_b"]), "topic": item[0]["topic"]}
        for item in inserted
    ])
    # ↓ 概率。
    probs = _mlp_proba(features)
    # ↓ 等级。
    band = int(max(probs, key=probs.get))
    # ↓ 画像编号。
    cluster = _cluster_of(theta, accuracy, avg_difficulty)
    # ↓ 演示连对数为最近两次（最后两条都是答对）。
    streak = 2
    # ↓ 写入画像。
    conn.execute(
        "INSERT OR REPLACE INTO exercise_profiles(user_id, attempts, correct, accuracy, avg_difficulty, theta, band, cluster, streak, last_attempt_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, total, correct_count, round(accuracy, 4), avg_difficulty, theta, band, cluster["id"], streak,
         _iso_minutes_ago(60 * 5), db.now_iso()),
    )


def _load_json_from_text(text: str) -> dict:
    """把数据库中的 payload_json 解析为字典；损坏时返回空字典。"""
    # ↓ try 包裹，避免一条坏数据让整个请求 500。
    try:
        # ↓ 解析。
        return json.loads(text or "{}")
    except Exception:
        # ↓ 失败返回空字典。
        return {}


def seed(conn) -> None:
    """创建业务表并导入题库与演示数据；必须幂等（重复启动不重复插入）。"""
    # ↓ 先建表。
    conn.executescript(SCHEMA)
    # ↓ 再导题库。
    _seed_questions(conn)
    # ↓ 最后导演示记录。
    _seed_demo(conn)


# ------------------------------ 通用查询 ------------------------------

def _profile_row(user_id: int) -> dict:
    """读取学生画像；不存在时创建默认行并返回。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM exercise_profiles WHERE user_id = ?", (user_id,), one=True)
    # ↓ 已存在直接返回。
    if row:
        # ↓ 返回。
        return row
    # ↓ 创建默认画像：能力 0、入门档、无练习。
    db.execute(
        "INSERT OR IGNORE INTO exercise_profiles(user_id, attempts, correct, accuracy, avg_difficulty, theta, band, cluster, streak, last_attempt_at, updated_at) VALUES(?,0,0,0,0,0,0,0,0,'','')",
        (user_id,),
    )
    # ↓ 再查一次并返回。
    return db.query("SELECT * FROM exercise_profiles WHERE user_id = ?", (user_id,), one=True)


def _recent_attempts(user_id: int, limit: int = 40) -> list[dict]:
    """按时间升序返回最近 N 条练习（子查询先倒序取，再正序排，便于特征提取）。"""
    # ↓ 子查询：先按 id 倒序取最近 N 条。
    rows = db.query(
        "SELECT * FROM (SELECT * FROM exercise_attempts WHERE user_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
        (user_id, limit),
    )
    # ↓ 已经是字典列表，直接返回。
    return rows


def _question_row(question_id: str) -> dict | None:
    """按 ID 读取题目（含解析后的 payload）。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM exercise_questions WHERE id = ? AND active = 1", (question_id,), one=True)
    # ↓ 不存在返回 None。
    if not row:
        # ↓ 返回。
        return None
    # ↓ 解析完整题目并挂到 _payload 键上。
    row["_payload"] = _load_json_from_text(row["payload_json"])
    # ↓ 返回。
    return row


def _weakest_topic(user_id: int) -> dict:
    """找出学生最薄弱的主题；没有足够记录时返回练习最少的主题。"""
    # ↓ 按主题聚合。
    rows = db.query(
        "SELECT topic, COUNT(*) AS c, SUM(is_correct) AS s FROM exercise_attempts WHERE user_id = ? GROUP BY topic",
        (user_id,),
    )
    # ↓ 做成字典。
    stats = {r["topic"]: {"total": int(r["c"]), "correct": int(r["s"] or 0)} for r in rows}
    # ↓ 最差主题。
    worst = None
    # ↓ 最差正确率初始值。
    worst_rate = 2.0
    # ↓ 遍历已练过的主题。
    for topic, state in stats.items():
        # ↓ 练习不足 2 次时参考价值低。
        if state["total"] < 2:
            # ↓ 跳过。
            continue
        # ↓ 正确率。
        rate = state["correct"] / state["total"]
        # ↓ 更低则更新。
        if rate < worst_rate:
            # ↓ 更新。
            worst_rate = rate
            # ↓ 更新主题。
            worst = topic
    # ↓ 有明确薄弱主题则返回。
    if worst:
        # ↓ 返回主题与下标。
        return {"topic": worst, "index": TOPICS.index(worst), "rate": round(worst_rate, 4)}
    # ↓ 否则优先推荐练习最少的主题，鼓励均衡覆盖。
    untouched = [t for t in TOPICS if t not in stats]
    # ↓ 有未练过的主题就取第一个。
    topic = untouched[0] if untouched else (min(stats, key=lambda t: stats[t]["total"]) if stats else TOPICS[0])
    # ↓ 返回。
    return {"topic": topic, "index": TOPICS.index(topic), "rate": 0.5}


def _variant_seed(user_id: int) -> int:
    """生成一个足够随机的变体种子，使同一题在不同时间呈现不同选项顺序。"""
    # ↓ 当前毫秒 + 用户 ID + 随机扰动，取模控制在 24 位内（便于前端传输）。
    return int((int(time.time() * 1000) + user_id * 7919 + random.randint(0, 999)) % 16777216)


def _pick_prefix(stem_en: str) -> dict:
    """用字符级 N-gram 困惑度从候选前缀中挑选最通顺的一个。

    知识点：困惑度越低，说明该字符串在语料语言模型下越“自然”。
    这样变体不是纯随机拼接，而是受语料统计约束的模板生成。
    """
    # ↓ 语料模型不可用时返回空前缀。
    if not CORPUS or not NGram.charset:
        # ↓ 空前缀。
        return VARIANT_PREFIXES[0]
    # ↓ 随机抽两个候选（含空前缀的集合）。
    candidates = random.sample(VARIANT_PREFIXES, k=2)
    # ↓ 记录最优。
    best = candidates[0]
    # ↓ 记录最低困惑度。
    best_score = float("inf")
    # ↓ 逐个评估英文版本。
    for item in candidates:
        # ↓ 拼接英文前缀与题干。
        text = item["en"] + stem_en
        # ↓ 计算困惑度。
        score = NGram.perplexity(text)
        # ↓ 更低则更新。
        if score < best_score:
            # ↓ 更新。
            best_score = score
            # ↓ 更新最优前缀。
            best = item
    # ↓ 返回。
    return best


def _variant_question(row: dict, seed: int) -> dict:
    """根据题目与种子生成变体：前缀、选项顺序、正确答案位置。

    返回值不包含正确答案，避免前端在提交前就能看到答案。
    """
    # ↓ 解析题目。
    payload = row["_payload"]
    # ↓ 固定随机种子，保证同样的 seed 得到同样的选项顺序（提交时用于还原）。
    rng = random.Random(seed)
    # ↓ 选择模板前缀。
    prefix = _pick_prefix(str(payload.get("stem_en", "")))
    # ↓ 题干（双语都加前缀）。
    stem_en = prefix["en"] + str(payload.get("stem_en", ""))
    # ↓ 中文题干。
    stem_zh = prefix["zh"] + str(payload.get("stem_zh", ""))
    # ↓ 选项列表占位。
    options = None
    # ↓ 选择题需要打乱选项。
    if row["type"] == "mcq":
        # ↓ 英文选项。
        opts_en = list(payload.get("options_en", []))
        # ↓ 中文选项。
        opts_zh = list(payload.get("options_zh", []))
        # ↓ 原始下标列表。
        order = list(range(len(opts_en)))
        # ↓ 洗牌。
        rng.shuffle(order)
        # ↓ 按新顺序组装，key 使用 A/B/C/D。
        options = [
            {"key": chr(65 + pos), "text_en": opts_en[idx],
             "text_zh": opts_zh[idx] if idx < len(opts_zh) else opts_en[idx]}
            for pos, idx in enumerate(order)
        ]
    # ↓ 返回对前端安全的题目结构。
    return {
        "id": row["id"],
        "type": row["type"],
        "topic": row["topic"],
        "topic_label": TOPIC_LABELS.get(row["topic"], {"en": row["topic"], "zh": row["topic"]}),
        "level": int(row["level"]),
        "level_label": LEVEL_LABELS.get(int(row["level"]), LEVEL_LABELS[2]),
        "b": round(float(row["difficulty_b"]), 3),
        "stem": {"en": stem_en, "zh": stem_zh},
        "hint": {"en": str(payload.get("hint_en", "")), "zh": str(payload.get("hint_zh", ""))},
        "placeholder": {
            "en": str(payload.get("placeholder_en", "Type your answer")),
            "zh": str(payload.get("placeholder_zh", "请输入答案")),
        },
        "options": options,
        "variant_seed": int(seed),
        "variant_prefix": prefix,
        "points": 1.0,
    }


def _normalize_text(text: str) -> str:
    """把答案文本归一化：小写、去标点、压缩空白，便于宽松比较。"""
    # ↓ 转字符串并小写。
    low = str(text or "").lower().strip()
    # ↓ 把非字母数字与中文的字符替换为空格。
    low = re.sub(r"[^0-9a-z\u4e00-\u9fa5]+", " ", low)
    # ↓ 压缩连续空白。
    return re.sub(r"\s+", " ", low).strip()


def _display_answer(payload: dict, lang: str = "en") -> str:
    """把题目正确答案转换成可展示文本（选择题按语言返回对应选项，填空题返回首选项）。"""
    # ↓ 题型。
    qtype = payload.get("type")
    # ↓ 选择题。
    if qtype == "mcq":
        # ↓ 答案字母。
        letter = str(payload.get("answer", "A")).upper()
        # ↓ 下标。
        idx = max(0, ord(letter[0]) - 65) if letter else 0
        # ↓ 按语言取选项数组。
        opts = list(payload.get("options_zh" if lang == "zh" else "options_en", []))
        # ↓ 返回对应文本；越界时返回字母。
        return opts[idx] if idx < len(opts) else letter
    # ↓ 填空题。
    if qtype == "fill":
        # ↓ 首选答案。
        answers = list(payload.get("answers", []))
        # ↓ 返回第一个。
        return str(answers[0]) if answers else ""
    # ↓ 编程题：返回参考答案的开头，避免列表里塞入整段代码。
    code = str(payload.get("answer", ""))
    # ↓ 截断。
    return code[:120]


def _score_mcq(row: dict, payload: dict, answer, variant_seed: int) -> dict:
    """选择题判分：根据同样的种子还原选项顺序，取学生选中的原始选项与正确答案比较。"""
    # ↓ 选项数组。
    opts_en = list(payload.get("options_en", []))
    # ↓ 正确答案字母。
    letter = str(payload.get("answer", "A")).upper()
    # ↓ 正确选项的原始下标。
    correct_index = max(0, ord(letter[0]) - 65) if letter else 0
    # ↓ 中文选项，用于中文界面的正确答案展示。
    opts_zh = list(payload.get("options_zh", []))
    # ↓ 还原洗牌顺序。
    rng = random.Random(int(variant_seed))
    # ↓ 原始下标。
    order = list(range(len(opts_en)))
    # ↓ 洗牌。
    rng.shuffle(order)
    # ↓ 学生答案应为展示下标；非法值按 -1 处理。
    try:
        # ↓ 转整数。
        chosen = int(answer)
    except Exception:
        # ↓ 非法。
        chosen = -1
    # ↓ 越界。
    if chosen < 0 or chosen >= len(order):
        # ↓ 返回错误结果。
        return {
            "is_correct": False,
            "score": 0.0,
            "your_answer": "",
            "correct_answer": opts_en[correct_index] if correct_index < len(opts_en) else letter,
            "correct_answer_zh": opts_zh[correct_index] if correct_index < len(opts_zh) else letter,
            "correct_index": order.index(correct_index) if correct_index in order else 0,
        }
    # ↓ 学生选中的原始下标。
    original = order[chosen]
    # ↓ 是否正确。
    is_correct = original == correct_index
    # ↓ 返回。
    return {
        "is_correct": bool(is_correct),
        "score": 1.0 if is_correct else 0.0,
        "your_answer": opts_en[original] if original < len(opts_en) else "",
        "correct_answer": opts_en[correct_index] if correct_index < len(opts_en) else letter,
        "correct_answer_zh": opts_zh[correct_index] if correct_index < len(opts_zh) else letter,
        "correct_index": order.index(correct_index) if correct_index in order else 0,
    }


def _score_fill(payload: dict, answer) -> dict:
    """填空题判分：归一化后精确匹配；较长答案允许 1 个编辑距离的拼写误差。"""
    # ↓ 学生输入。
    raw = str(answer or "").strip()
    # ↓ 归一化。
    user_norm = _normalize_text(raw)
    # ↓ 可接受答案列表。
    accepted = [str(a) for a in payload.get("answers", [])]
    # ↓ 是否存在可接受答案。
    matched = None
    # ↓ 逐个比较。
    for candidate in accepted:
        # ↓ 归一化候选。
        cand_norm = _normalize_text(candidate)
        # ↓ 完全一致。
        if user_norm and user_norm == cand_norm:
            # ↓ 记录命中。
            matched = candidate
            # ↓ 结束。
            break
        # ↓ 较长答案允许一个编辑距离（例如少写一个字母）。
        if user_norm and len(cand_norm) >= 5 and nlp.levenshtein(user_norm, cand_norm) <= 1:
            # ↓ 记录命中。
            matched = candidate
            # ↓ 结束。
            break
    # ↓ 是否命中。
    is_correct = matched is not None
    # ↓ 部分分：拼写近似但未完全匹配时给 0.75。
    score = 1.0 if (is_correct and matched and _normalize_text(matched) == user_norm) else (0.75 if is_correct else 0.0)
    # ↓ 返回。
    return {
        "is_correct": bool(is_correct),
        "score": float(score),
        "your_answer": raw,
        "correct_answer": " / ".join(accepted[:3]),
        "correct_answer_zh": " / ".join(accepted[:3]),
        "correct_index": None,
    }


def _score_code(payload: dict, answer) -> dict:
    """编程题判分：按评分要点的关键词命中比例给分，达到 60% 视为通过。"""
    # ↓ 学生代码。
    code = str(answer or "")
    # ↓ 小写版本，便于不区分大小写匹配。
    low = code.lower()
    # ↓ 评分要点关键词。
    keywords = [str(k) for k in payload.get("rubric_keywords", [])]
    # ↓ 逐项判断是否命中，并保留双语说明。
    rubric_en = list(payload.get("rubric_en", []))
    # ↓ 中文说明。
    rubric_zh = list(payload.get("rubric_zh", []))
    # ↓ 结果列表。
    checks = []
    # ↓ 命中数。
    hits = 0
    # ↓ 遍历关键词。
    for i, kw in enumerate(keywords):
        # ↓ 是否出现在代码中。
        ok = bool(kw) and kw.lower() in low
        # ↓ 命中则累加。
        hits += 1 if ok else 0
        # ↓ 记录检查项。
        checks.append({
            "en": rubric_en[i] if i < len(rubric_en) else kw,
            "zh": rubric_zh[i] if i < len(rubric_zh) else kw,
            "keyword": kw,
            "matched": bool(ok),
        })
    # ↓ 得分比例。
    score = (hits / len(keywords)) if keywords else 0.0
    # ↓ 60% 以上视为通过。
    is_correct = score >= 0.6 and bool(code.strip())
    # ↓ 返回。
    return {
        "is_correct": bool(is_correct),
        "score": round(float(score), 4),
        "your_answer": code[:2000],
        "correct_answer": str(payload.get("answer", ""))[:4000],
        "correct_answer_zh": str(payload.get("answer", ""))[:4000],
        "correct_index": None,
        "rubric": checks,
    }


def _score_answer(row: dict, answer, variant_seed: int) -> dict:
    """按题型分派判分逻辑，统一返回 is_correct/score/正确答案等字段。"""
    # ↓ 解析题目。
    payload = row["_payload"]
    # ↓ 选择题。
    if row["type"] == "mcq":
        # ↓ 调用选择题判分。
        result = _score_mcq(row, payload, answer, variant_seed)
    # ↓ 填空题。
    elif row["type"] == "fill":
        # ↓ 调用填空题判分。
        result = _score_fill(payload, answer)
    # ↓ 编程题。
    else:
        # ↓ 调用编程题判分。
        result = _score_code(payload, answer)
    # ↓ 附加题型，方便前端渲染。
    result["type"] = row["type"]
    # ↓ 返回。
    return result


def _profile_payload(profile: dict, mastery: dict) -> dict:
    """把画像行与掌握度快照合并成前端需要的结构。"""
    # ↓ 聚类标签。
    cluster_label = mastery.get("cluster", {}).get("label", "steady")
    # ↓ 返回。
    return {
        "attempts": int(profile.get("attempts", 0)),
        "correct": int(profile.get("correct", 0)),
        "accuracy": round(float(profile.get("accuracy", 0.0)), 4),
        "avg_difficulty": round(float(profile.get("avg_difficulty", 0.0)), 4),
        "theta": round(float(profile.get("theta", 0.0)), 4),
        "band": int(mastery.get("band", 0)),
        "band_label": mastery.get("band_label", BAND_LABELS[0]),
        "mastery_score": round(float(mastery.get("score", 0.0)), 4),
        "streak": int(profile.get("streak", 0)),
        "last_attempt_at": profile.get("last_attempt_at", ""),
        "cluster": cluster_label,
        "cluster_label": CLUSTER_LABELS.get(cluster_label, CLUSTER_LABELS["steady"]),
        "probs": mastery.get("probs", {}),
        "features": mastery.get("features", []),
    }


# ------------------------------ 路由：练习 ------------------------------

@bp.get("/next")
@login_required
def next_question():
    """生成下一道最合适的题目（自适应难度 + 变体 + 不泄露答案）。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 主题过滤参数。
    topic = str(request.args.get("topic", "")).strip().lower()
    # ↓ 非法的主题忽略，回退为自适应。
    if topic not in TOPICS:
        # ↓ 置空。
        topic = ""
    # ↓ 读取画像。
    profile = _profile_row(user_id)
    # ↓ 最近练习（升序）。
    attempts = _recent_attempts(user_id, 40)
    # ↓ 能力值。
    theta = float(profile.get("theta", 0.0))
    # ↓ 掌握度快照。
    mastery = _mastery_snapshot(attempts, theta)
    # ↓ 薄弱主题。
    weak = _weakest_topic(user_id)
    # ↓ 难度路由：掌握度 + 薄弱主题下标 + 近期正确率 + 连对 + 平均难度。
    features = mastery["features"]
    # ↓ 计算目标难度。
    level = _route_level(mastery["band"], weak["index"], features[1], features[4], features[2])
    # ↓ 读取题库全部可用题目。
    rows = db.query("SELECT * FROM exercise_questions WHERE active = 1")
    # ↓ 解析 payload。
    candidates = []
    # ↓ 逐题解析。
    for row in rows:
        # ↓ 解析并挂载。
        row["_payload"] = _load_json_from_text(row["payload_json"])
        # ↓ 加入候选。
        candidates.append(row)
    # ↓ 主题过滤。
    if topic:
        # ↓ 只保留该主题。
        candidates = [c for c in candidates if c["topic"] == topic]
    # ↓ 没有候选题直接返回 404。
    if not candidates:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "no_questions",
                        "message": "The question bank is empty. Ask an administrator to add questions."}), 404
    # ↓ 最近做过的题目，避免短时间内重复。
    recent_ids = {a["question_id"] for a in attempts[-5:]}
    # ↓ 每道题的历史答错次数（用于适度提高错题复现率）。
    wrong_rows = db.query("SELECT question_id, times_wrong FROM exercise_errors WHERE user_id = ? AND resolved = 0",
                          (user_id,))
    # ↓ 做成字典。
    wrong_map = {r["question_id"]: int(r["times_wrong"]) for r in wrong_rows}
    # ↓ 最优题目占位。
    best = None
    # ↓ 最优分数初始为无穷大。
    best_score = float("inf")
    # ↓ 期望成功率按掌握度分档：越强越接受更低成功率（更有挑战），越弱越需要正反馈。
    targets = {0: 0.78, 1: 0.74, 2: 0.70, 3: 0.66}
    # ↓ 取当前掌握度对应的目标成功率。
    target = targets.get(int(mastery["band"]), 0.72)
    # ↓ 遍历全部候选：IRT 负责“选难度”，决策树只作为轻微先验。
    for row in candidates:
        # ↓ 该题难度。
        b = float(row["difficulty_b"])
        # ↓ IRT 预测成功率。
        success = _irt_success(theta, b)
        # ↓ 与目标成功率的差距是主成本。
        cost = abs(success - target)
        # ↓ 决策树路由结果作为先验：偏离一级加 0.10，避免完全无视可解释规则。
        cost += 0.10 * abs(int(row["level"]) - int(level))
        # ↓ 最近做过的题加惩罚，保证变体新鲜感。
        if row["id"] in recent_ids:
            # ↓ 惩罚 0.35。
            cost += 0.35
        # ↓ 未解决错题加轻微偏好（0.05/次，最多 0.15）。
        cost += min(wrong_map.get(row["id"], 0) * 0.05, 0.15)
        # ↓ 更优则更新。
        if cost < best_score:
            # ↓ 更新分数。
            best_score = cost
            # ↓ 更新题目。
            best = row
    # ↓ 理论上 candidates 非空，best 一定有值；防御性处理。
    if best is None:
        # ↓ 取第一个。
        best = candidates[0]
    # ↓ 生成变体种子。
    seed_value = _variant_seed(user_id)
    # ↓ 生成变体题目。
    question = _variant_question(best, seed_value)
    # ↓ 预测成功率。
    predicted = _irt_success(theta, float(best["difficulty_b"]))
    # ↓ 审计：记录出题决策，便于回溯。
    db.write_audit("exercise.next",
                   f"question={best['id']} level={level} theta={round(theta, 3)} p={round(predicted, 3)}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "question": question,
        "predicted_success": round(float(predicted), 4),
        "target_success": round(float(target), 3),
        "target_level": int(level),
        "target_level_label": LEVEL_LABELS.get(int(level), LEVEL_LABELS[2]),
        "weak_topic": {"topic": weak["topic"], "label": TOPIC_LABELS.get(weak["topic"], {}), "rate": weak["rate"]},
        "mastery": _profile_payload(profile, mastery),
        "model": {
            "mlp": HAS_MASTERY,
            "irt": HAS_IRT,
            "tree": HAS_TREE,
            "kmeans": HAS_CLUSTER,
            "mastery_accuracy": MODEL_META.get("mastery", {}).get("accuracy", 0),
            "irt_brier": MODEL_META.get("irt", {}).get("brier", 0),
            "routing_accuracy": MODEL_META.get("routing", {}).get("accuracy", 0),
        },
    })


@bp.post("/submit")
@login_required
def submit_answer():
    """提交答案：判分、更新掌握度与错题本、返回标准解析。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 题目 ID。
    question_id = str(data.get("question_id", "")).strip()
    # ↓ 变体种子（选择题需要用它还原选项顺序）。
    try:
        # ↓ 转整数。
        variant_seed = int(data.get("variant_seed", 0))
    except Exception:
        # ↓ 非法则置 0。
        variant_seed = 0
    # ↓ 耗时（秒），限制在合理范围。
    try:
        # ↓ 转整数。
        time_spent = int(data.get("time_spent", 0))
    except Exception:
        # ↓ 非法则置 0。
        time_spent = 0
    # ↓ 夹在 0..3600 秒之间。
    time_spent = max(0, min(3600, time_spent))
    # ↓ 缺少题目 ID 直接拒绝。
    if not question_id:
        # ↓ 400。
        return jsonify({"ok": False, "error": "missing_question", "message": "question_id is required."}), 400
    # ↓ 读取题目。
    row = _question_row(question_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Question not found."}), 404
    # ↓ 学生答案：选择题是展示下标，填空题/编程题是文本。
    answer = data.get("answer", "")
    # ↓ 文本答案长度限制，防止超长内容拖慢数据库。
    if isinstance(answer, str):
        # ↓ 截断到 4000 字符。
        answer = answer[:4000]
    # ↓ 读取画像。
    profile = _profile_row(user_id)
    # ↓ 提交前的能力值。
    theta = float(profile.get("theta", 0.0))
    # ↓ 出题时预测的成功率（用于更新 theta 与展示）。
    predicted = _irt_success(theta, float(row["difficulty_b"]))
    # ↓ 判分。
    result = _score_answer(row, answer, variant_seed)
    # ↓ 题干快照。
    payload = row["_payload"]
    # ↓ 写入练习记录（theta 与 mastery 先填占位，随后更新）。
    attempt_id = db.execute(
        "INSERT INTO exercise_attempts(user_id, question_id, question_type, topic, level, difficulty_b, predicted, answer, correct_answer, correct_answer_zh, is_correct, score, time_spent, theta_after, mastery_score, stem_en, stem_zh, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            row["id"],
            row["type"],
            row["topic"],
            int(row["level"]),
            float(row["difficulty_b"]),
            round(float(predicted), 4),
            str(result["your_answer"]),
            str(result["correct_answer"]),
            str(result.get("correct_answer_zh", result["correct_answer"])),
            1 if result["is_correct"] else 0,
            float(result["score"]),
            time_spent,
            round(theta, 4),
            0.0,
            str(payload.get("stem_en", ""))[:400],
            str(payload.get("stem_zh", ""))[:400],
            db.now_iso(),
        ),
    )
    # ↓ 在线更新能力值：答对则上升，答错则下降，步长与“意外程度”(1 - p) 成正比。
    delta = (1.0 if result["is_correct"] else 0.0) - float(predicted)
    # ↓ 新能力值，裁剪到 -2.2..2.2，避免极端值。
    theta_new = float(np.clip(theta + 0.45 * delta, -2.2, 2.2))
    # ↓ 回写本次记录的能力值。
    db.execute("UPDATE exercise_attempts SET theta_after = ? WHERE id = ?", (round(theta_new, 4), attempt_id))
    # ↓ 重新读取最近练习（包含刚插入的一条）。
    attempts = _recent_attempts(user_id, 40)
    # ↓ 掌握度快照：此时特征已包含本次作答，反映“练完之后”的状态。
    mastery = _mastery_snapshot(attempts, theta_new)
    # ↓ 回写本次记录的掌握度分数，供掌握度曲线直接读取。
    db.execute("UPDATE exercise_attempts SET mastery_score = ? WHERE id = ?",
               (round(float(mastery["score"]), 4), attempt_id))
    # ↓ 聚合总练习数。
    total = db.query("SELECT COUNT(*) AS c FROM exercise_attempts WHERE user_id = ?", (user_id,), one=True)["c"]
    # ↓ 聚合总正确数。
    correct = \
        db.query("SELECT COALESCE(SUM(is_correct),0) AS c FROM exercise_attempts WHERE user_id = ?", (user_id,),
                 one=True)[
            "c"]
    # ↓ 总正确率。
    accuracy = (float(correct) / float(total)) if total else 0.0
    # ↓ 已答对题目的平均难度（映射到 0..1）。
    solved_rows = db.query("SELECT difficulty_b FROM exercise_attempts WHERE user_id = ? AND is_correct = 1",
                           (user_id,))
    # ↓ 有记录则求平均。
    avg_difficulty = round(
        float(np.clip((np.mean([float(r["difficulty_b"]) for r in solved_rows]) + 1.5) / 3.0, 0.0, 1.0)),
        4) if solved_rows else 0.5
    # ↓ 连续答对次数：从最后一条往前数。
    streak = 0
    # ↓ 遍历倒序记录。
    for item in reversed(attempts):
        # ↓ 遇到错误停止。
        if not item["is_correct"]:
            # ↓ 跳出。
            break
        # ↓ 累加。
        streak += 1
    # ↓ 写入/更新画像。
    db.execute(
        "INSERT INTO exercise_profiles(user_id, attempts, correct, accuracy, avg_difficulty, theta, band, cluster, streak, last_attempt_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET attempts=excluded.attempts, correct=excluded.correct, accuracy=excluded.accuracy, avg_difficulty=excluded.avg_difficulty, theta=excluded.theta, band=excluded.band, cluster=excluded.cluster, streak=excluded.streak, last_attempt_at=excluded.last_attempt_at, updated_at=excluded.updated_at",
        (
            user_id,
            int(total),
            int(correct),
            round(accuracy, 4),
            avg_difficulty,
            round(theta_new, 4),
            int(mastery["band"]),
            int(mastery["cluster"]["id"]),
            int(streak),
            db.now_iso(),
            db.now_iso(),
        ),
    )
    # ↓ 错题本处理：答错则累加，答对则自动标记已解决。
    if result["is_correct"]:
        # ↓ 若该题在错题本中存在，则标记为已解决。
        db.execute(
            "UPDATE exercise_errors SET resolved = 1, last_seen_at = ? WHERE user_id = ? AND question_id = ?",
            (db.now_iso(), user_id, row["id"]),
        )
    else:
        # ↓ 答错：插入或累加次数，并重置为未解决。
        db.execute(
            "INSERT INTO exercise_errors(user_id, question_id, topic, level, stem_en, stem_zh, correct_answer, correct_answer_zh, last_answer, times_wrong, resolved, last_seen_at) VALUES(?,?,?,?,?,?,?,?,?,1,0,?) ON CONFLICT(user_id, question_id) DO UPDATE SET times_wrong = exercise_errors.times_wrong + 1, last_answer = excluded.last_answer, correct_answer = excluded.correct_answer, correct_answer_zh = excluded.correct_answer_zh, resolved = 0, last_seen_at = excluded.last_seen_at",
            (
                user_id,
                row["id"],
                row["topic"],
                int(row["level"]),
                str(payload.get("stem_en", ""))[:400],
                str(payload.get("stem_zh", ""))[:400],
                str(result["correct_answer"]),
                str(result.get("correct_answer_zh", result["correct_answer"])),
                str(result["your_answer"])[:1000],
                db.now_iso(),
            ),
        )
    # ↓ 检索知识库，补充与本题相关的 1-2 条证据（离线 RAG 的召回阶段）。
    knowledge = []
    # ↓ 只有语料就绪时才检索。
    if BRAIN.ready:
        # ↓ 用英文题干 + 主题作为查询。
        hits = BRAIN.retrieve(str(payload.get("stem_en", "")) + " " + str(row["topic"]), k=2)
        # ↓ 提取文本，截断到 260 字符。
        knowledge = [h["text"][:260] for h in hits]
    # ↓ 更新后的画像行。
    profile_new = _profile_row(user_id)
    # ↓ 审计。
    db.write_audit("exercise.submit",
                   f"question={row['id']} correct={bool(result['is_correct'])} score={round(float(result['score']), 3)}")
    # ↓ 返回判分结果与解析。
    return jsonify({
        "ok": True,
        "attempt_id": int(attempt_id),
        "correct": bool(result["is_correct"]),
        "score": round(float(result["score"]), 4),
        "your_answer": result["your_answer"],
        "correct_answer": result["correct_answer"],
        "correct_answer_zh": result.get("correct_answer_zh", result["correct_answer"]),
        "correct_index": result["correct_index"],
        "explanation": {
            "en": str(payload.get("explanation_en", "")),
            "zh": str(payload.get("explanation_zh", "")),
        },
        "reference_code": str(payload.get("answer", "")) if row["type"] == "code" else "",
        "rubric": result.get("rubric"),
        "knowledge": knowledge,
        "predicted_success": round(float(predicted), 4),
        "theta_before": round(theta, 4),
        "theta_after": round(theta_new, 4),
        "mastery": _profile_payload(profile_new, mastery),
        "level": int(row["level"]),
        "level_label": LEVEL_LABELS.get(int(row["level"]), LEVEL_LABELS[2]),
        "topic": row["topic"],
        "topic_label": TOPIC_LABELS.get(row["topic"], {"en": row["topic"], "zh": row["topic"]}),
        "type": row["type"],
    })


@bp.get("/history")
@login_required
def history():
    """返回当前用户的练习历史（最新在前）。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 数量参数，默认 30，最多 100。
    try:
        # ↓ 转整数。
        limit = int(request.args.get("limit", "30"))
    except Exception:
        # ↓ 非法则用默认值。
        limit = 30
    # ↓ 夹紧范围。
    limit = max(1, min(100, limit))
    # ↓ 查询。
    rows = db.query(
        "SELECT id, question_id, question_type, topic, level, difficulty_b, is_correct, score, time_spent, theta_after, mastery_score, stem_en, stem_zh, created_at FROM exercise_attempts WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )
    # ↓ 组装返回项。
    items = []
    # ↓ 逐条转换。
    for row in rows:
        # ↓ 追加。
        items.append({
            "id": int(row["id"]),
            "question_id": row["question_id"],
            "type": row["question_type"],
            "topic": row["topic"],
            "topic_label": TOPIC_LABELS.get(row["topic"], {"en": row["topic"], "zh": row["topic"]}),
            "level": int(row["level"]),
            "level_label": LEVEL_LABELS.get(int(row["level"]), LEVEL_LABELS[2]),
            "correct": bool(row["is_correct"]),
            "score": round(float(row["score"]), 4),
            "time_spent": int(row["time_spent"]),
            "theta_after": round(float(row["theta_after"]), 4),
            "mastery": round(float(row["mastery_score"]), 4),
            "stem_en": row["stem_en"],
            "stem_zh": row["stem_zh"],
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/errors")
@login_required
def error_book():
    """返回当前用户的错题本，可按 all/open/resolved 过滤。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 状态参数。
    status = str(request.args.get("status", "open")).lower()
    # ↓ 构造条件。
    where = "WHERE user_id = ?"
    # ↓ 参数。
    params = [user_id]
    # ↓ 只看未解决。
    if status == "open":
        # ↓ 追加条件。
        where += " AND resolved = 0"
    # ↓ 只看已解决。
    elif status == "resolved":
        # ↓ 追加条件。
        where += " AND resolved = 1"
    # ↓ 查询。
    rows = db.query(
        f"SELECT * FROM exercise_errors {where} ORDER BY resolved ASC, last_seen_at DESC, id DESC LIMIT 200", params)
    # ↓ 组装。
    items = []
    # ↓ 逐条。
    for row in rows:
        # ↓ 追加。
        items.append({
            "id": int(row["id"]),
            "question_id": row["question_id"],
            "topic": row["topic"],
            "topic_label": TOPIC_LABELS.get(row["topic"], {"en": row["topic"], "zh": row["topic"]}),
            "level": int(row["level"]),
            "level_label": LEVEL_LABELS.get(int(row["level"]), LEVEL_LABELS[2]),
            "stem_en": row["stem_en"],
            "stem_zh": row["stem_zh"],
            "correct_answer": row["correct_answer"],
            "correct_answer_zh": row["correct_answer_zh"] or row["correct_answer"],
            "last_answer": row["last_answer"],
            "times_wrong": int(row["times_wrong"]),
            "resolved": bool(row["resolved"]),
            "last_seen_at": row["last_seen_at"],
        })
    # ↓ 统计各状态数量，用于页签徽标。
    counts = {"open": 0, "resolved": 0}
    # ↓ 聚合查询。
    count_rows = db.query("SELECT resolved, COUNT(*) AS c FROM exercise_errors WHERE user_id = ? GROUP BY resolved",
                          (user_id,))
    # ↓ 填充。
    for row in count_rows:
        # ↓ 已解决。
        if int(row["resolved"]):
            # ↓ 记录。
            counts["resolved"] = int(row["c"])
        else:
            # ↓ 记录。
            counts["open"] = int(row["c"])
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "counts": counts, "status": status})


@bp.post("/errors/<int:error_id>/resolve")
@login_required
def resolve_error(error_id: int):
    """手动标记错题已解决/重新打开；严格校验归属。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 查询错题。
    row = db.query("SELECT * FROM exercise_errors WHERE id = ?", (error_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Error entry not found."}), 404
    # ↓ 归属校验：只能操作自己的错题（管理员也遵守，保护隐私）。
    if int(row["user_id"]) != user_id:
        # ↓ 404 而不是 403，避免泄露他人数据是否存在。
        return jsonify({"ok": False, "error": "not_found", "message": "Error entry not found."}), 404
    # ↓ 目标状态，默认标记为已解决。
    body = request.get_json(silent=True) or {}
    # ↓ 转布尔。
    resolved = bool(body.get("resolved", True))
    # ↓ 更新。
    db.execute("UPDATE exercise_errors SET resolved = ? WHERE id = ?", (1 if resolved else 0, error_id))
    # ↓ 审计。
    db.write_audit("exercise.error_resolve", f"error={error_id} resolved={resolved}")
    # ↓ 返回。
    return jsonify({"ok": True, "resolved": resolved})


@bp.get("/stats")
@login_required
def stats():
    """返回学习统计：总量、分主题/难度/题型、掌握度曲线与模型指标。"""
    # ↓ 当前用户。
    user_id = int(g.user["id"])
    # ↓ 画像。
    profile = _profile_row(user_id)
    # ↓ 最近练习。
    attempts = _recent_attempts(user_id, 40)
    # ↓ 掌握度快照。
    mastery = _mastery_snapshot(attempts, float(profile.get("theta", 0.0)))
    # ↓ 总练习数。
    total = int(profile.get("attempts", 0))
    # ↓ 总正确数。
    correct = int(profile.get("correct", 0))
    # ↓ 总耗时。
    time_row = db.query("SELECT COALESCE(SUM(time_spent),0) AS t FROM exercise_attempts WHERE user_id = ?", (user_id,),
                        one=True)
    # ↓ 分主题统计。
    topic_rows = db.query(
        "SELECT topic, COUNT(*) AS c, SUM(is_correct) AS s FROM exercise_attempts WHERE user_id = ? GROUP BY topic",
        (user_id,))
    # ↓ 分难度统计。
    level_rows = db.query(
        "SELECT level, COUNT(*) AS c, SUM(is_correct) AS s FROM exercise_attempts WHERE user_id = ? GROUP BY level",
        (user_id,))
    # ↓ 分题型统计。
    type_rows = db.query(
        "SELECT question_type AS type, COUNT(*) AS c, SUM(is_correct) AS s FROM exercise_attempts WHERE user_id = ? GROUP BY question_type",
        (user_id,))
    # ↓ 趋势：最近 30 条（升序），保留掌握度、正确率与难度。
    trend_rows = db.query(
        "SELECT * FROM (SELECT id, is_correct, score, level, difficulty_b, mastery_score, theta_after, created_at FROM exercise_attempts WHERE user_id = ? ORDER BY id DESC LIMIT 30) ORDER BY id ASC",
        (user_id,),
    )
    # ↓ 组装趋势。
    trend = [{
        "id": int(r["id"]),
        "correct": bool(r["is_correct"]),
        "score": round(float(r["score"]), 4),
        "level": int(r["level"]),
        "mastery": round(float(r["mastery_score"]), 4),
        "theta": round(float(r["theta_after"]), 4),
        "created_at": r["created_at"],
    } for r in trend_rows]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "attempts": total,
            "correct": correct,
            "accuracy": round(float(profile.get("accuracy", 0.0)), 4),
            "time_spent": int(time_row["t"] if time_row else 0),
            "streak": int(profile.get("streak", 0)),
        },
        "by_topic": [{
            "topic": r["topic"],
            "label": TOPIC_LABELS.get(r["topic"], {"en": r["topic"], "zh": r["topic"]}),
            "attempts": int(r["c"]),
            "correct": int(r["s"] or 0),
            "accuracy": round(float(r["s"] or 0) / float(r["c"]), 4) if r["c"] else 0.0,
        } for r in topic_rows],
        "by_level": [{
            "level": int(r["level"]),
            "label": LEVEL_LABELS.get(int(r["level"]), LEVEL_LABELS[2]),
            "attempts": int(r["c"]),
            "correct": int(r["s"] or 0),
            "accuracy": round(float(r["s"] or 0) / float(r["c"]), 4) if r["c"] else 0.0,
        } for r in level_rows],
        "by_type": [{
            "type": r["type"],
            "label": TYPE_LABELS.get(r["type"], {"en": r["type"], "zh": r["type"]}),
            "attempts": int(r["c"]),
            "correct": int(r["s"] or 0),
            "accuracy": round(float(r["s"] or 0) / float(r["c"]), 4) if r["c"] else 0.0,
        } for r in type_rows],
        "trend": trend,
        "mastery": _profile_payload(profile, mastery),
        "model": MODEL_META,
    })


@bp.get("/model")
@login_required
def model_card():
    """返回模型卡片：算法、特征、样本量与评估指标（用于报告与答辩）。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "meta": MODEL_META,
        "loaded": {"mlp": HAS_MASTERY, "irt": HAS_IRT, "tree": HAS_TREE, "kmeans": HAS_CLUSTER},
        "mastery_features": MASTERY_MODEL.get("features", []),
        "mastery_hidden": MASTERY_MODEL.get("hidden", []),
        "irt_features": IRT_MODEL.get("features", []),
        "routing_features": TREE_MODEL.get("features", []),
        "cluster_features": CLUSTER_MODEL.get("features", []),
        "topics": [{"value": t, "label": TOPIC_LABELS[t]} for t in TOPICS],
    })


# ------------------------------ 路由：管理员题库 ------------------------------

def _bank_stats() -> dict:
    """统计题库规模：总数、按题型/主题/难度分布与使用情况。"""
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM exercise_questions WHERE active = 1", one=True)["c"]
    # ↓ 按题型。
    by_type = db.query("SELECT type, COUNT(*) AS c FROM exercise_questions WHERE active = 1 GROUP BY type")
    # ↓ 按主题。
    by_topic = db.query("SELECT topic, COUNT(*) AS c FROM exercise_questions WHERE active = 1 GROUP BY topic")
    # ↓ 按难度。
    by_level = db.query("SELECT level, COUNT(*) AS c FROM exercise_questions WHERE active = 1 GROUP BY level")
    # ↓ 使用次数（所有学生的作答总数）。
    usage = db.query("SELECT COUNT(*) AS c FROM exercise_attempts", one=True)["c"]
    # ↓ 返回。
    return {
        "total": int(total),
        "by_type": {r["type"]: int(r["c"]) for r in by_type},
        "by_topic": {r["topic"]: int(r["c"]) for r in by_topic},
        "by_level": {str(r["level"]): int(r["c"]) for r in by_level},
        "attempts": int(usage),
    }


@bp.get("/bank")
@login_required
def bank_overview():
    """管理端题库总览：搜索、筛选、使用情况与模型指标（仅管理员）。"""
    # ↓ 非管理员直接拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 搜索关键词。
    keyword = str(request.args.get("q", "")).strip().lower()
    # ↓ 题型过滤。
    qtype = str(request.args.get("type", "")).strip().lower()
    # ↓ 主题过滤。
    topic = str(request.args.get("topic", "")).strip().lower()
    # ↓ 条件。
    where = "WHERE active = 1"
    # ↓ 参数。
    params = []
    # ↓ 关键词匹配中英文题干。
    if keyword:
        # ↓ 追加条件。
        where += " AND (LOWER(stem_en) LIKE ? OR stem_zh LIKE ?)"
        # ↓ 参数。
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    # ↓ 题型过滤。
    if qtype in TYPE_LABELS:
        # ↓ 追加条件。
        where += " AND type = ?"
        # ↓ 参数。
        params.append(qtype)
    # ↓ 主题过滤。
    if topic in TOPICS:
        # ↓ 追加条件。
        where += " AND topic = ?"
        # ↓ 参数。
        params.append(topic)
    # ↓ 查询题目。
    rows = db.query(f"SELECT * FROM exercise_questions {where} ORDER BY topic, level, id", params)
    # ↓ 使用统计：每道题的作答数与正确数。
    usage_rows = db.query(
        "SELECT question_id, COUNT(*) AS c, SUM(is_correct) AS s FROM exercise_attempts GROUP BY question_id")
    # ↓ 做成字典。
    usage = {r["question_id"]: {"attempts": int(r["c"]), "correct": int(r["s"] or 0)} for r in usage_rows}
    # ↓ 组装条目。
    items = []
    # ↓ 遍历题目。
    for row in rows:
        # ↓ 解析题目。
        payload = _load_json_from_text(row["payload_json"])
        # ↓ 使用情况。
        use = usage.get(row["id"], {"attempts": 0, "correct": 0})
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "type": row["type"],
            "type_label": TYPE_LABELS.get(row["type"], {"en": row["type"], "zh": row["type"]}),
            "topic": row["topic"],
            "topic_label": TOPIC_LABELS.get(row["topic"], {"en": row["topic"], "zh": row["topic"]}),
            "level": int(row["level"]),
            "level_label": LEVEL_LABELS.get(int(row["level"]), LEVEL_LABELS[2]),
            "b": round(float(row["difficulty_b"]), 3),
            "stem_en": row["stem_en"],
            "stem_zh": row["stem_zh"],
            "answer": _display_answer(payload),
            "answer_zh": _display_answer(payload, "zh"),
            "options_count": len(payload.get("options_en", [])) if row["type"] == "mcq" else 0,
            "source": row["source"],
            "attempts": int(use["attempts"]),
            "accuracy": round(float(use["correct"]) / float(use["attempts"]), 4) if use["attempts"] else 0.0,
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": items,
        "summary": _bank_stats(),
        "model": MODEL_META,
    })


def _split_list(value) -> list[str]:
    """把前端提交的字符串或数组统一转成去空的字符串列表。"""
    # ↓ 已经是列表。
    if isinstance(value, list):
        # ↓ 逐项转字符串并去空格。
        return [str(v).strip() for v in value if str(v).strip()]
    # ↓ 字符串按竖线分隔（管理端表单用竖线分隔多个答案/要点）。
    return [part.strip() for part in str(value or "").split("|") if part.strip()]


def _split_lines(value) -> list[str]:
    """把选项统一转成列表：支持数组、换行分隔与竖线分隔三种写法。"""
    # ↓ 已经是列表：逐项转字符串并去空格。
    if isinstance(value, list):
        # ↓ 返回去空结果。
        return [str(v).strip() for v in value if str(v).strip()]
    # ↓ 字符串：换行或竖线都视为分隔符，方便 API 与表单复用。
    parts = re.split(r"[\n|]+", str(value or ""))
    # ↓ 去空并返回。
    return [part.strip() for part in parts if part.strip()]


@bp.post("/bank")
@login_required
def bank_add():
    """管理员新增题目：校验字段后写入题库，立即参与出题。"""
    # ↓ 权限检查。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 题型。
    qtype = str(data.get("type", "")).strip().lower()
    # ↓ 主题。
    topic = str(data.get("topic", "")).strip().lower()
    # ↓ 难度。
    try:
        # ↓ 转整数。
        level = int(data.get("level", 2))
    except Exception:
        # ↓ 非法则默认进阶。
        level = 2
    # ↓ 题干（英文必填、中文可回退英文）。
    stem_en = str(data.get("stem_en", "")).strip()
    # ↓ 中文题干。
    stem_zh = str(data.get("stem_zh", "")).strip() or stem_en
    # ↓ 英文解析。
    explanation_en = str(data.get("explanation_en", "")).strip()
    # ↓ 中文解析。
    explanation_zh = str(data.get("explanation_zh", "")).strip() or explanation_en
    # ↓ 提示。
    hint_en = str(data.get("hint_en", "")).strip()
    # ↓ 中文提示。
    hint_zh = str(data.get("hint_zh", "")).strip() or hint_en
    # ↓ 题型校验。
    if qtype not in TYPE_LABELS:
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_type", "message": "type must be mcq, fill or code."}), 400
    # ↓ 主题校验。
    if topic not in TOPICS:
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_topic", "message": "Unknown topic."}), 400
    # ↓ 难度校验。
    if level not in (1, 2, 3):
        # ↓ 400。
        return jsonify({"ok": False, "error": "bad_level", "message": "level must be 1, 2 or 3."}), 400
    # ↓ 题干与解析必填，保证“标准解析”这一要求。
    if not stem_en or not explanation_en:
        # ↓ 400。
        return jsonify(
            {"ok": False, "error": "missing_fields", "message": "English stem and explanation are required."}), 400
    # ↓ 组装题目载荷。
    payload = {
        "id": "",
        "type": qtype,
        "topic": topic,
        "level": level,
        "b": float({1: -1.0, 2: 0.0, 3: 1.0}[level]),
        "a": 1.2,
        "stem_en": stem_en[:600],
        "stem_zh": stem_zh[:600],
        "explanation_en": explanation_en[:2000],
        "explanation_zh": explanation_zh[:2000],
        "hint_en": hint_en[:400],
        "hint_zh": hint_zh[:400],
    }
    # ↓ 选择题：需要选项与正确答案字母。
    if qtype == "mcq":
        # ↓ 英文选项：先截断到 6 项，保证答案字母校验与实际存储一致。
        options_en = _split_lines(data.get("options_en"))[:6]
        # ↓ 中文选项：同样截断到 6 项。
        options_zh = (_split_lines(data.get("options_zh")) or list(options_en))[:6]
        # ↓ 至少两个选项。
        if len(options_en) < 2 or len(options_zh) < 2:
            # ↓ 400。
            return jsonify({"ok": False, "error": "bad_options",
                            "message": "A multiple-choice question needs at least two options."}), 400
        # ↓ 正确答案字母。
        letter = str(data.get("answer", "")).strip().upper()
        # ↓ 校验范围（必须在 A..当前选项数 之间）。
        if len(letter) != 1 or not ("A" <= letter <= chr(64 + len(options_en))):
            # ↓ 400。
            return jsonify({"ok": False, "error": "bad_answer",
                            "message": "answer must be a letter inside the option range."}), 400
        # ↓ 写入载荷。
        payload["options_en"] = [o[:300] for o in options_en]
        # ↓ 中文选项对齐英文长度。
        payload["options_zh"] = [o[:300] for o in options_zh]
        # ↓ 补齐中文选项，避免越界。
        while len(payload["options_zh"]) < len(payload["options_en"]):
            # ↓ 用英文选项补位。
            payload["options_zh"].append(payload["options_en"][len(payload["options_zh"])])
        # ↓ 正确答案。
        payload["answer"] = letter
    # ↓ 填空题：接受多个等价答案。
    elif qtype == "fill":
        # ↓ 答案列表。
        answers = _split_list(data.get("answer"))
        # ↓ 至少一个。
        if not answers:
            # ↓ 400。
            return jsonify(
                {"ok": False, "error": "bad_answer", "message": "Provide at least one accepted answer."}), 400
        # ↓ 写入。
        payload["answers"] = [a[:200] for a in answers[:8]]
        # ↓ 占位提示。
        payload["placeholder_en"] = str(data.get("placeholder_en", "Type your answer"))[:120]
        # ↓ 中文占位。
        payload["placeholder_zh"] = str(data.get("placeholder_zh", "请输入答案"))[:120]
    # ↓ 编程题：参考答案 + 评分关键词。
    else:
        # ↓ 参考答案。
        reference = str(data.get("reference_code", "")).strip()
        # ↓ 评分关键词。
        keywords = _split_list(data.get("rubric_keywords"))
        # ↓ 至少一个关键词与参考答案。
        if not reference or not keywords:
            # ↓ 400。
            return jsonify({"ok": False, "error": "bad_rubric",
                            "message": "Coding tasks need a reference answer and rubric keywords."}), 400
        # ↓ 写入。
        payload["answer"] = reference[:4000]
        # ↓ 关键词最多 8 个。
        payload["rubric_keywords"] = [k[:60] for k in keywords[:8]]
        # ↓ 英文评分要点（按竖线分隔），不足时用关键词补齐。
        rubric_en = _split_list(data.get("rubric_en")) or list(payload["rubric_keywords"])
        # ↓ 中文要点。
        rubric_zh = _split_list(data.get("rubric_zh")) or list(rubric_en)
        # ↓ 写入。
        payload["rubric_en"] = [r[:240] for r in rubric_en[:8]]
        # ↓ 中文。
        payload["rubric_zh"] = [r[:240] for r in rubric_zh[:8]]
        # ↓ 补齐中文。
        while len(payload["rubric_zh"]) < len(payload["rubric_en"]):
            # ↓ 补位。
            payload["rubric_zh"].append(payload["rubric_en"][len(payload["rubric_zh"])])
        # ↓ 占位提示。
        payload["placeholder_en"] = str(data.get("placeholder_en", "Write your code here"))[:160]
        # ↓ 中文占位。
        payload["placeholder_zh"] = str(data.get("placeholder_zh", "在这里编写代码"))[:160]
    # ↓ 生成题目 ID：admin_ 前缀 + 毫秒时间戳 + 随机数，避免与种子题冲突。
    question_id = "admin_" + str(int(time.time() * 1000)) + "_" + str(random.randint(100, 999))
    # ↓ 写回载荷。
    payload["id"] = question_id
    # ↓ 插入数据库。
    db.execute(
        "INSERT INTO exercise_questions(id, type, topic, level, difficulty_b, discrimination, stem_en, stem_zh, payload_json, source, active, created_at) VALUES(?,?,?,?,?,?,?,?,?,'admin',1,?)",
        (question_id, qtype, topic, level, payload["b"], 1.2, payload["stem_en"], payload["stem_zh"],
         json.dumps(payload, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("exercise.bank_add", f"question={question_id} type={qtype} topic={topic} level={level}")
    # ↓ 返回新题信息。
    return jsonify({"ok": True, "id": question_id, "question": payload})


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载蓝图。
    app.register_blueprint(bp)
