# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中英文文案，必须用 UTF-8 保存。
"""
domain.py —— 智能投顾（Robo-Advisor Studio）的业务后端。

完整流程：
1. 问卷：六个问题（年龄、期限、收入稳定性、亏损容忍度、经验、目标），
   每个选项预先归一化到 0..1，数值越大代表风险承受能力越强；
2. 画像：把六个答案与加权风险分数送入预训练的逻辑回归与决策树，
   两模型概率按 0.6/0.4 软投票，得到 conservative / balanced / growth / aggressive；
3. 配置：用 Markowitz 均值-方差效用最大化求解权重，
   约束为“权重和为 1 + 每个资产有上下限”，并向战略配置（glidepath）做正则化；
4. 模拟：用相关多元正态年度收益做蒙特卡洛，输出 5/25/50/75/95 分位带；
5. 解读：离线语料检索 + 模板生成中英文理由，并从离线宏观新闻语料生成摘要；
6. 治理：建议会话写入数据库，支持历史、详情、删除、统计、模型卡片与管理端总览。

重要声明：所有数字都是教学假设与模拟结果，不构成投资建议。

所有接口位于 /api/domain/advisor 下，除健康检查由平台提供外都需要登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写种子 JSON、模型 JSON 与会话 payload。
import os  # ↑ 拼接资源路径。
from datetime import datetime  # ↑ 解析新闻日期，用于摘要排序。

import numpy as np  # ↑ 组合优化、协方差、蒙特卡洛全部使用 NumPy。
from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、当前用户与请求体。

from . import config, db, llm  # ↑ 资源路径、数据库、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。

# ↓ 业务蓝图：所有接口统一挂在 /api/domain/advisor 下，避免与平台接口冲突。
bp = Blueprint("wealth_advisor", __name__, url_prefix="/api/domain/advisor")

# ------------------------------ 常量 ------------------------------

# ↓ 四个风险画像，顺序用于界面与统计展示。
LABELS = ["conservative", "balanced", "growth", "aggressive"]
# ↑ 训练脚本、模型文件与前端必须使用同一顺序，否则概率列会错位。

# ↓ 画像分数分界：保守 <0.38，稳健 <0.58，成长 <0.78，其余进取。
SCORE_CUTS = [0.38, 0.58, 0.78]
# ↑ 与 ml/train_advisor.py 保持一致，作为模型缺失时的规则降级依据。

# ↓ 默认投资期限（年）与默认初始金额（元），用于问卷未填写时的兜底。
DEFAULT_HORIZON = 10
# ↑ 十年是长期配置演示的常用期限。
DEFAULT_AMOUNT = 100000.0
# ↑ 十万元人民币便于把百分比换算成直观金额。

# ↓ 优化器的迭代次数、步长与锚定强度。
OPT_ITERS = 600
# ↑ 600 次投影梯度足以在 6 维问题上收敛，耗时不到几毫秒。
OPT_STEP = 0.08
# ↑ 步长过大可能震荡，过小收敛慢；0.08 经测试稳定。
ANCHOR_KAPPA = 0.45
# ↑ 向战略配置锚定的正则强度，避免权重在边界上剧烈跳动。

# ↓ 蒙特卡洛路径数与最长期限。
MC_PATHS = 2000
# ↑ 2000 条路径足以稳定估计 5% 与 95% 分位，同时保持请求快速。
MC_MAX_HORIZON = 30
# ↑ 超过 30 年的外推没有教学意义，接口会裁剪。
MC_SEED = 20261208
# ↑ 固定基准种子；实际种子还会混入分数与期限，保证同输入同输出。

# ↓ 全局免责声明：前端每个相关页面都会展示。
DISCLAIMER = {
    "en": "Simulation only. This robo-advisor is a teaching prototype: assumptions are illustrative, models are not investment advice, and past or simulated performance does not predict future results.",
    "zh": "仅用于模拟演示。本智能投顾是教学原型：假设仅为示意，模型输出不构成投资建议，历史或模拟表现不代表未来收益。",
}


# ------------------------------ 资源加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ 以 UTF-8 打开，兼容中文内容。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 任何失败都返回调用方给的默认值。
        return default


# ↓ 问卷定义（题目、选项值、权重）。
QUESTIONNAIRE = _load_json(os.path.join(config.SEED_DIR, "questionnaire.json"), {})
# ↓ 资产假设（期望收益、波动率、相关系数、上下限）。
ASSET_DOC = _load_json(os.path.join(config.SEED_DIR, "assets.json"), {})
# ↓ 战略配置（四个画像的锚定权重与风险厌恶系数）。
GLIDE_DOC = _load_json(os.path.join(config.SEED_DIR, "glidepaths.json"), {})
# ↓ 离线宏观新闻语料。
NEWS_DOC = _load_json(os.path.join(config.SEED_DIR, "macro_news.json"), {})
# ↓ 逻辑回归模型。
LOGREG_MODEL = _load_json(os.path.join(config.MODEL_DIR, "advisor_logreg.json"), {})
# ↓ 决策树模型。
TREE_MODEL = _load_json(os.path.join(config.MODEL_DIR, "advisor_tree.json"), {})
# ↓ 训练元数据（指标、混淆矩阵、数据说明）。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "advisor_meta.json"), {})
# ↓ 组合模型（μ、Σ、相关系数、画像、蒙特卡洛参数）。
PORTFOLIO_MODEL = _load_json(os.path.join(config.MODEL_DIR, "portfolio_model.json"), {})

# ↓ 题目列表。
QUESTIONS = QUESTIONNAIRE.get("questions", []) or []
# ↓ 特征顺序：六个问题的 id。
FEATURE_ORDER = QUESTIONNAIRE.get("feature_order", [q.get("id") for q in QUESTIONS]) or []
# ↓ 评分权重：每个特征对加权风险分数的贡献。
SCORE_WEIGHTS = QUESTIONNAIRE.get("feature_weights", {}) or {}


def _build_covariance(assets: list, corr: list) -> np.ndarray:
    """由波动率与相关系数构造协方差矩阵：Σ_ij = σ_i σ_j ρ_ij。"""
    # ↓ 波动率向量。
    vols = np.asarray([float(a["volatility"]) for a in assets], dtype=np.float64)
    # ↓ 相关系数矩阵。
    rho = np.asarray(corr, dtype=np.float64)
    # ↓ 外积得到 σ_i σ_j，再逐元素乘相关系数。
    cov = np.outer(vols, vols) * rho
    # ↓ 强制对称，消除浮点误差。
    return (cov + cov.T) / 2.0


# ↓ 种子资产列表。
ASSETS = ASSET_DOC.get("assets", []) or []
# ↓ 资产 id 顺序：所有权重向量都按这个顺序排列。
ASSET_IDS = [a.get("id") for a in ASSETS]
# ↓ 资产数量。
N_ASSETS = len(ASSET_IDS)

# ↓ 如果组合模型存在且资产数量一致，优先使用预计算参数。
if PORTFOLIO_MODEL and len(PORTFOLIO_MODEL.get("asset_ids", [])) == N_ASSETS:
    # ↓ 期望收益 μ。
    MU = np.asarray(PORTFOLIO_MODEL.get("mu", []), dtype=np.float64)
    # ↓ 协方差矩阵 Σ。
    COV = np.asarray(PORTFOLIO_MODEL.get("covariance", []), dtype=np.float64)
    # ↓ 风险厌恶与战略配置。
    PROFILE_DOC = PORTFOLIO_MODEL.get("profiles", []) or GLIDE_DOC.get("profiles", [])
    # ↓ 无风险利率。
    RISK_FREE = float(PORTFOLIO_MODEL.get("risk_free_rate", ASSET_DOC.get("risk_free_rate", 0.02)))
    # ↓ 蒙特卡洛参数。
    MC_CONFIG = PORTFOLIO_MODEL.get("monte_carlo", {}) or {}
else:
    # ↓ 模型文件缺失：从种子资产即时重建，保证应用仍可运行。
    MU = np.asarray([float(a.get("expected_return", 0.0)) for a in ASSETS], dtype=np.float64)
    # ↓ 协方差矩阵。
    COV = _build_covariance(ASSETS, ASSET_DOC.get("correlation_matrix", [])) if N_ASSETS else np.zeros((0, 0))
    # ↓ 战略配置。
    PROFILE_DOC = GLIDE_DOC.get("profiles", []) or []
    # ↓ 无风险利率。
    RISK_FREE = float(ASSET_DOC.get("risk_free_rate", 0.02))
    # ↓ 空配置。
    MC_CONFIG = {}

# ↓ 画像字典：id -> 画像定义。
PROFILES = {p.get("id"): p for p in PROFILE_DOC}
# ↓ 画像顺序。
PROFILE_ORDER = [p.get("id") for p in PROFILE_DOC]
# ↓ 权重下限。
LO = np.asarray([float(a.get("min_weight", 0.0)) for a in ASSETS], dtype=np.float64)
# ↓ 权重上限。
HI = np.asarray([float(a.get("max_weight", 1.0)) for a in ASSETS], dtype=np.float64)

# ↓ 各画像的锚定权重矩阵；缺失时退化为等权。
GLIDE = {}
# ↓ 逐画像构造。
for _pid in PROFILE_ORDER:
    # ↓ 取该画像的 glidepath 字典。
    _weights = (PROFILES.get(_pid) or {}).get("glidepath", {}) or {}
    # ↓ 按资产顺序取值。
    _vec = np.asarray([float(_weights.get(aid, 0.0)) for aid in ASSET_IDS], dtype=np.float64)
    # ↓ 归一化，防止种子文件笔误导致和不为 1。
    _vec = _vec / _vec.sum() if _vec.sum() > 0 else np.full(N_ASSETS, 1.0 / max(1, N_ASSETS))
    # ↓ 保存。
    GLIDE[_pid] = _vec

# ↓ 净权益类资产：中国权益 + 全球权益 + REIT，用于解释文案。
EQUITY_IDS = {"cn_equity", "global_equity", "reit"}
# ↓ 防御类资产：现金 + 债券 + 黄金。
DEFENSIVE_IDS = {"cash", "bonds", "gold"}

# ↓ 离线检索模型：加载金融知识语料，用于给理由提供引用证据。
BRAIN = llm.get_engine("wealth_advisor", ["corpus.json"])


# ------------------------------ 模型推理 ------------------------------

class TreePredictor:
    """决策树推理器：遍历导出的 JSON 树，输出类别概率与判断路径。

    为什么不用训练类：模型以 JSON 分发，体积小、可审计；
    叶节点保存类别分布，配合拉普拉斯平滑即可输出置信度。
    """

    def __init__(self, payload: dict):
        # ↓ 树根。
        self.root = payload.get("tree", {}) or {}
        # ↓ 特征名。
        self.features = payload.get("features", []) or []
        # ↓ 类别标签。
        self.labels = payload.get("labels", LABELS) or LABELS
        # ↓ 特征的中英文名称。
        self.feature_labels = payload.get("feature_labels", {}) or {}

    def _leaf(self, row: list[float]) -> dict:
        """沿树下行到叶节点。"""
        # ↓ 从根开始。
        node = self.root
        # ↓ 防御：空树。
        if not node:
            return {}
        # ↓ 只要不是叶子就继续。
        while node and not node.get("leaf"):
            # ↓ 当前分裂特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 当前样本的取值；越界时用 0 兜底。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 左子或右子。
            node = node.get("left") if value <= threshold else node.get("right")
            # ↓ 防御：异常结构。
            if node is None:
                return {}
        # ↓ 返回叶子（可能是空）。
        return node or {}

    def predict_proba(self, row: list[float]) -> dict:
        """输出每个类别的平滑概率。"""
        # ↓ 叶子。
        leaf = self._leaf(row)
        # ↓ 类别分布，键是字符串标签。
        dist = leaf.get("distribution", {}) or {}
        # ↓ 拉普拉斯平滑：分母加上类别数。
        total = sum(int(v) for v in dist.values()) + max(1, len(self.labels))
        # ↓ 结果。
        probs = {}
        # ↓ 逐类别。
        for label in self.labels:
            # ↓ 该类别在叶子中的计数。
            count = int(dist.get(label, 0))
            # ↓ 平滑概率。
            probs[label] = (count + 1) / total
        # ↓ 归一化，消除浮点误差。
        s = sum(probs.values()) or 1.0
        # ↓ 返回。
        return {k: float(v / s) for k, v in probs.items()}

    def path(self, row: list[float]) -> list[dict]:
        """返回判断路径：每一步用了哪个特征、阈值多少、走向哪边。"""
        # ↓ 当前节点。
        node = self.root
        # ↓ 路径。
        steps = []
        # ↓ 空树直接返回。
        if not node:
            return steps
        # ↓ 下行。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 取值。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 方向：小于等于阈值走左。
            go_left = value <= threshold
            # ↓ 特征名。
            name = self.features[idx] if idx < len(self.features) else ("f" + str(idx))
            # ↓ 中英文名称。
            labels = self.feature_labels.get(name, {"en": name, "zh": name})
            # ↓ 记录一步。
            steps.append({
                "feature": name,
                "label": labels,
                "value": round(float(value), 4),
                "threshold": round(float(threshold), 4),
                "direction": "left" if go_left else "right",
                "samples": int(node.get("samples", 0)),
            })
            # ↓ 前进。
            node = node.get("left") if go_left else node.get("right")
        # ↓ 返回路径。
        return steps


# ↓ 实例化决策树；模型缺失时为 None，走规则降级。
TREE = TreePredictor(TREE_MODEL) if TREE_MODEL.get("tree") else None
# ↓ 逻辑回归参数：标准化均值。
LR_MEAN = np.asarray(LOGREG_MODEL.get("mean", []), dtype=np.float64)
# ↓ 标准化标准差。
LR_STD = np.asarray(LOGREG_MODEL.get("std", []), dtype=np.float64)
# ↓ 权重矩阵，形状 (n_features, n_classes)。
LR_W = np.asarray(LOGREG_MODEL.get("W", []), dtype=np.float64)
# ↓ 偏置向量。
LR_B = np.asarray(LOGREG_MODEL.get("b", []), dtype=np.float64)
# ↓ 模型的类别顺序（按字母序，与概率列一一对应）。
LR_CLASSES = [str(c) for c in LOGREG_MODEL.get("classes", [])]
# ↓ 模型特征顺序（六个答案 + risk_score）。
MODEL_FEATURES = LOGREG_MODEL.get("features", []) or (FEATURE_ORDER + ["risk_score"])
# ↓ 逻辑回归是否可用。
HAS_LOGREG = bool(LR_W.size and LR_MEAN.size and LR_STD.size and LR_B.size and LR_CLASSES)


def _logreg_proba(row: list[float]) -> dict:
    """用存储的权重做 softmax 推理，返回 标签 -> 概率。"""
    # ↓ 模型缺失返回空。
    if not HAS_LOGREG:
        return {}
    # ↓ 标准化：必须使用训练集的均值与标准差。
    x = (np.asarray(row, dtype=np.float64) - LR_MEAN) / LR_STD
    # ↓ 线性得分。
    z = x @ LR_W + LR_B
    # ↓ 数值稳定：减去最大值。
    z = z - float(np.max(z))
    # ↓ 指数。
    exp = np.exp(z)
    # ↓ 归一化。
    p = exp / max(float(exp.sum()), 1e-12)
    # ↓ 映射回类别标签。
    return {LR_CLASSES[i]: float(p[i]) for i in range(min(len(LR_CLASSES), len(p)))}


def _safe_float(value, default: float = 0.0) -> float:
    """把任意输入转成有限浮点数，避免 NaN/Inf 污染 JSON。"""
    # ↓ try 包裹类型错误。
    try:
        # ↓ 转浮点。
        num = float(value)
    except Exception:
        # ↓ 失败返回默认值。
        return default
    # ↓ 非有限值返回默认。
    return num if np.isfinite(num) else default


def _validate_answers(raw: dict) -> dict:
    """校验六个问卷答案，返回按特征顺序排列的 0..1 字典。

    前端直接提交每个选项的 value；后端再次校验，防止构造请求越界。
    """
    # ↓ 必须是字典。
    if not isinstance(raw, dict):
        # ↓ 抛出可读错误，路由会转换为 400。
        raise ValueError("answers must be an object")
    # ↓ 结果。
    out = {}
    # ↓ 逐个问题校验。
    for question in QUESTIONS:
        # ↓ 题目 id。
        qid = question.get("id")
        # ↓ 原始值。
        value = raw.get(qid)
        # ↓ 缺失即报错，并带上题目 id。
        if value is None:
            raise ValueError("missing answer: " + str(qid))
        # ↓ 转浮点。
        num = _safe_float(value, None)  # type: ignore[arg-type]
        # ↓ 非法数字。
        if num is None:
            raise ValueError("invalid number for: " + str(qid))
        # ↓ 越界检查。
        if num < -1e-9 or num > 1.0 + 1e-9:
            raise ValueError("answer out of range: " + str(qid))
        # ↓ 裁剪并保留 4 位小数。
        out[qid] = round(min(1.0, max(0.0, num)), 4)
    # ↓ 返回。
    return out


def _risk_score(answers: dict) -> float:
    """按问卷权重计算 0..1 的加权风险分数。"""
    # ↓ 累加。
    total = 0.0
    # ↓ 逐特征。
    for feature in FEATURE_ORDER:
        # ↓ 权重。
        weight = float(SCORE_WEIGHTS.get(feature, 1.0 / max(1, len(FEATURE_ORDER))))
        # ↓ 答案值。
        total += weight * float(answers.get(feature, 0.0))
    # ↓ 裁剪到合法区间。
    return float(min(1.0, max(0.0, total)))


def _band(score: float) -> str:
    """规则降级：按分数区间给出画像。"""
    # ↓ 保守。
    if score < SCORE_CUTS[0]:
        return "conservative"
    # ↓ 稳健。
    if score < SCORE_CUTS[1]:
        return "balanced"
    # ↓ 成长。
    if score < SCORE_CUTS[2]:
        return "growth"
    # ↓ 其余为进取。
    return "aggressive"


def _fallback_probs(score: float) -> dict:
    """模型不可用时的概率：主类别 0.7，相邻类别按距离分配。"""
    # ↓ 主类别。
    primary = _band(score)
    # ↓ 主类别下标。
    index = LABELS.index(primary)
    # ↓ 均匀初值。
    probs = {label: 0.05 for label in LABELS}
    # ↓ 主类别概率。
    probs[primary] = 0.70
    # ↓ 左邻。
    if index - 1 >= 0:
        probs[LABELS[index - 1]] = 0.15
    # ↓ 右邻。
    if index + 1 < len(LABELS):
        probs[LABELS[index + 1]] = 0.15
    # ↓ 归一化。
    s = sum(probs.values())
    # ↓ 返回。
    return {k: v / s for k, v in probs.items()}


def classify(answers: dict) -> dict:
    """把问卷答案映射为风险画像，并给出完整可解释信息。"""
    # ↓ 加权风险分数。
    score = _risk_score(answers)
    # ↓ 六个答案。
    values = [float(answers.get(f, 0.0)) for f in FEATURE_ORDER]
    # ↓ 模型输入：六个答案 + 分数（与训练脚本完全一致）。
    row = values + [score]
    # ↓ 逻辑回归概率。
    lr_probs = _logreg_proba(row)
    # ↓ 决策树概率。
    tree_probs = TREE.predict_proba(row) if TREE else {}
    # ↓ 如果两者都可用，做 0.6/0.4 软投票。
    if lr_probs and tree_probs:
        # ↓ 逐类别加权。
        merged = {label: 0.6 * tree_probs.get(label, 0.0) + 0.4 * lr_probs.get(label, 0.0) for label in LABELS}
    # ↓ 只有树。
    elif tree_probs:
        # ↓ 直接用树概率。
        merged = {label: tree_probs.get(label, 0.0) for label in LABELS}
    # ↓ 只有逻辑回归。
    elif lr_probs:
        # ↓ 直接用逻辑回归概率。
        merged = {label: lr_probs.get(label, 0.0) for label in LABELS}
    # ↓ 都没有：规则降级。
    else:
        # ↓ 规则概率。
        merged = _fallback_probs(score)
    # ↓ 归一化。
    s = sum(merged.values()) or 1.0
    # ↓ 最终概率。
    probs = {k: float(v / s) for k, v in merged.items()}
    # ↓ 最终画像。
    profile = max(probs, key=probs.get)
    # ↓ 置信度。
    confidence = float(probs[profile])
    # ↓ 各模型的单独投票，便于界面展示“两个模型是否一致”。
    lr_vote = max(lr_probs, key=lr_probs.get) if lr_probs else None
    # ↓ 树的投票。
    tree_vote = max(tree_probs, key=tree_probs.get) if tree_probs else None
    # ↓ 树的判断路径。
    tree_path = TREE.path(row) if TREE else []
    # ↓ 特征贡献：权重 × 答案值，总和等于风险分数。
    drivers = []
    # ↓ 逐特征。
    for feature in FEATURE_ORDER:
        # ↓ 权重。
        weight = float(SCORE_WEIGHTS.get(feature, 0.0))
        # ↓ 答案值。
        value = float(answers.get(feature, 0.0))
        # ↓ 找到题目里的双语名称，用于解释“哪个因素贡献最大”。
        question = next((q for q in QUESTIONS if q.get("id") == feature), {})
        # ↓ 追加贡献。
        drivers.append({
            "feature": feature,
            "label": {
                "en": question.get("name_en", question.get("title_en", feature)),
                "zh": question.get("name_zh", question.get("title_zh", feature)),
            },
            "value": round(value, 4),
            "weight": round(weight, 4),
            "contribution": round(weight * value, 4),
        })
    # ↓ 按贡献从大到小排序，取前三名作为主要驱动。
    drivers.sort(key=lambda item: item["contribution"], reverse=True)
    # ↓ 是否使用了规则降级。
    fallback = not (lr_probs and tree_probs)
    # ↓ 返回完整分类结果。
    return {
        "profile": profile,
        "score": round(score, 4),
        "confidence": round(confidence, 4),
        "probabilities": {k: round(v, 4) for k, v in probs.items()},
        "logreg": {k: round(v, 4) for k, v in lr_probs.items()} if lr_probs else {},
        "tree": {k: round(v, 4) for k, v in tree_probs.items()} if tree_probs else {},
        "votes": {"logreg": lr_vote, "tree": tree_vote, "ensemble": profile},
        "agreement": bool(lr_vote and tree_vote and lr_vote == tree_vote),
        "tree_path": tree_path,
        "drivers": drivers[:3],
        "fallback": fallback,
    }


# ------------------------------ 组合优化 ------------------------------

def _project(v: np.ndarray) -> np.ndarray:
    """把向量投影到 {Σw=1, LO≤w≤HI} 的可行域。

    做法：寻找公共平移量 τ，使 w_i = clip(v_i - τ, LO_i, HI_i) 的和为 1。
    因为“和”随 τ 单调递减，二分法可以稳定求解。
    """
    # ↓ 可行域为空时退化为上限归一化（正常种子数据不会发生）。
    if float(LO.sum()) > 1.0 + 1e-9 or float(HI.sum()) < 1.0 - 1e-9:
        return HI / max(float(HI.sum()), 1e-12)
    # ↓ 二分下界：保证所有元素都取上限时和小于 1。
    a = float(np.min(v) - np.max(HI) - 1.0)
    # ↓ 二分上界：保证所有元素都取下限时和大于 1。
    b = float(np.max(v) - np.min(LO) + 1.0)
    # ↓ 80 次二分足以达到 1e-12 的精度。
    for _ in range(80):
        # ↓ 中点。
        mid = (a + b) / 2.0
        # ↓ 平移后裁剪求和。
        total = float(np.clip(v - mid, LO, HI).sum())
        # ↓ 和大于 1 说明 τ 太小，需要增大。
        if total > 1.0:
            a = mid
        # ↓ 否则减小。
        else:
            b = mid
    # ↓ 返回投影结果。
    return np.clip(v - (a + b) / 2.0, LO, HI)


def _finalize(w: np.ndarray) -> np.ndarray:
    """把权重裁剪到上下限并精确修正到和为 1。"""
    # ↓ 先裁剪。
    w = np.clip(np.asarray(w, dtype=np.float64), LO, HI)
    # ↓ 四舍五入到 8 位，既避免浮点噪声，又保持足够精度。
    w = np.round(w, 8)
    # ↓ 与 1 的差额。
    diff = 1.0 - float(w.sum())
    # ↓ 差额很小则直接返回。
    if abs(diff) < 1e-12:
        return w
    # ↓ 差额为正：加到还有上限空间的资产上。
    if diff > 0:
        # ↓ 逐个资产补足。
        for i in range(len(w)):
            # ↓ 可用空间。
            room = HI[i] - w[i]
            # ↓ 有空间才加。
            if room > 1e-12:
                # ↓ 增加量取差额与空间的较小者。
                add = min(diff, room)
                # ↓ 累加。
                w[i] += add
                # ↓ 更新差额。
                diff -= add
            # ↓ 补完即退出。
            if diff < 1e-12:
                break
    # ↓ 差额为负：从高于下限的资产上减去。
    else:
        # ↓ 逐个资产扣减。
        for i in range(len(w)):
            # ↓ 可扣减空间。
            room = w[i] - LO[i]
            # ↓ 有空间才扣。
            if room > 1e-12:
                # ↓ 扣减量取差额绝对值与空间的较小者。
                sub = min(-diff, room)
                # ↓ 扣减。
                w[i] -= sub
                # ↓ 更新差额。
                diff += sub
            # ↓ 补完即退出。
            if diff > -1e-12:
                break
    # ↓ 再次裁剪并四舍五入。
    w = np.round(np.clip(w, LO, HI), 8)
    # ↓ 返回。
    return w


def _optimize(profile_id: str, risk_aversion: float | None = None, lambdas: float | None = None,
              kappa: float | None = None) -> np.ndarray:
    """求解 Markowitz 均值-方差效用最大化。

    目标：max_w  w·μ - (λ/2) w·Σw - (κ/2)||w - anchor||²
    约束：Σw = 1，LO ≤ w ≤ HI。
    使用投影梯度上升；锚定项把权重拉向战略配置，降低极端解。
    """
    # ↓ 锚定权重：该画像的战略配置。
    anchor = GLIDE.get(profile_id)
    # ↓ 如果画像缺失，退化为等权。
    if anchor is None:
        anchor = np.full(N_ASSETS, 1.0 / max(1, N_ASSETS))
    # ↓ 风险厌恶：显式传入优先，否则取画像定义。
    lam = float(lambdas if lambdas is not None else (
        risk_aversion if risk_aversion is not None else (PROFILES.get(profile_id) or {}).get("risk_aversion", 5.0)))
    # ↓ 锚定强度：前沿扫描时调低，避免曲线被锚定权重压缩。
    k = float(kappa if kappa is not None else ANCHOR_KAPPA)
    # ↓ 从锚定权重出发，收敛更快且解更稳定。
    w = anchor.copy()
    # ↓ 投影梯度上升。
    for _ in range(OPT_ITERS):
        # ↓ 梯度 = μ - λΣw - κ(w - anchor)。
        grad = MU - lam * (COV @ w) - k * (w - anchor)
        # ↓ 走一步后投影回可行域。
        w = _project(w + OPT_STEP * grad)
    # ↓ 精确修正和与边界。
    return _finalize(w)


def _portfolio_metrics(w: np.ndarray) -> dict:
    """给定权重，计算年化期望收益、波动率、夏普与风险贡献。"""
    # ↓ 期望收益。
    ret = float(w @ MU)
    # ↓ 方差。
    var = float(w @ COV @ w)
    # ↓ 波动率。
    vol = float(np.sqrt(max(var, 0.0)))
    # ↓ 夏普：超额收益除以波动率。
    sharpe = float((ret - RISK_FREE) / vol) if vol > 1e-12 else 0.0
    # ↓ 边际风险贡献。
    mrc = COV @ w
    # ↓ 风险贡献占比。
    contrib = (w * mrc / var) if var > 1e-12 else np.zeros_like(w)
    # ↓ 返回。
    return {
        "expected_return": round(ret, 6),
        "volatility": round(vol, 6),
        "sharpe": round(sharpe, 4),
        "risk_contributions": {ASSET_IDS[i]: round(float(contrib[i]), 4) for i in range(N_ASSETS)},
    }


def _monte_carlo(w: np.ndarray, years: int, initial: float, seed: int) -> dict:
    """相关多元正态收益的蒙特卡洛模拟，输出分位带与终值统计。"""
    # ↓ 期限裁剪到 1..MC_MAX_HORIZON。
    years = int(max(1, min(MC_MAX_HORIZON, years)))
    # ↓ 路径数。
    n_paths = int(MC_CONFIG.get("n_paths", MC_PATHS) or MC_PATHS)
    # ↓ 随机数生成器：同输入同种子，保证结果可复现。
    rng = np.random.default_rng(int(seed) % (2 ** 32))
    # ↓ 协方差加极小对角项，保证 Cholesky 数值稳定。
    cov = COV + np.eye(N_ASSETS) * 1e-10
    # ↓ Cholesky 分解：L Lᵀ = Σ。
    chol = np.linalg.cholesky(cov)
    # ↓ 标准正态样本，形状 (路径, 年, 资产)。
    z = rng.standard_normal((n_paths, years, N_ASSETS))
    # ↓ 相关化：z @ Lᵀ，得到协方差为 Σ 的年度收益冲击。
    shocks = z @ chol.T
    # ↓ 年度算术收益 = μ + 冲击。
    asset_returns = MU + shocks
    # ↓ 组合年度收益：每年再平衡，因此是 w·r。
    port_returns = asset_returns @ w
    # ↓ 年度亏损下限保护：单年亏损不超过 95%。
    port_returns = np.clip(port_returns, -0.95, None)
    # ↓ 净值路径：从初始金额开始逐年复利。
    values = initial * np.cumprod(1.0 + port_returns, axis=1)
    # ↓ 在年初补上初始金额，使曲线从第 0 年开始。
    values = np.concatenate([np.full((n_paths, 1), float(initial)), values], axis=1)
    # ↓ 5/25/50/75/95 分位。
    percentiles = np.percentile(values, [5, 25, 50, 75, 95], axis=0)
    # ↓ 年份轴。
    years_axis = list(range(years + 1))
    # ↓ 终值。
    terminal = values[:, -1]
    # ↓ 终值年化收益率。
    annualized = np.power(np.maximum(terminal, 1e-9) / max(initial, 1e-9), 1.0 / years) - 1.0
    # ↓ 年化分位。
    ann_p = np.percentile(annualized, [5, 25, 50, 75, 95])
    # ↓ 亏损概率：终值低于初始金额的路径占比。
    prob_loss = float(np.mean(terminal < initial))
    # ↓ 返回结构化结果。
    return {
        "n_paths": n_paths,
        "years": years_axis,
        "p5": [round(float(v), 2) for v in percentiles[0]],
        "p25": [round(float(v), 2) for v in percentiles[1]],
        "p50": [round(float(v), 2) for v in percentiles[2]],
        "p75": [round(float(v), 2) for v in percentiles[3]],
        "p95": [round(float(v), 2) for v in percentiles[4]],
        "terminal": {
            "p5": round(float(np.percentile(terminal, 5)), 2),
            "p25": round(float(np.percentile(terminal, 25)), 2),
            "p50": round(float(np.percentile(terminal, 50)), 2),
            "p75": round(float(np.percentile(terminal, 75)), 2),
            "p95": round(float(np.percentile(terminal, 95)), 2),
            "mean": round(float(terminal.mean()), 2),
        },
        "annualized": {
            "p5": round(float(ann_p[0]), 4),
            "p25": round(float(ann_p[1]), 4),
            "p50": round(float(ann_p[2]), 4),
            "p75": round(float(ann_p[3]), 4),
            "p95": round(float(ann_p[4]), 4),
        },
        "prob_loss": round(prob_loss, 4),
        "seed": int(seed),
    }


def _frontier(profile_id: str) -> dict:
    """扫描风险厌恶系数，生成有效前沿散点与当前组合位置。"""
    # ↓ 当前画像的最优权重。
    current = _optimize(profile_id)
    # ↓ 当前指标。
    current_metrics = _portfolio_metrics(current)
    # ↓ 战略配置点。
    anchor = GLIDE.get(profile_id, np.full(N_ASSETS, 1.0 / max(1, N_ASSETS)))
    # ↓ 战略配置指标。
    anchor_metrics = _portfolio_metrics(anchor)
    # ↓ 风险厌恶从 0.6 到 18，对数间隔，覆盖高低风险区间。
    grid = np.geomspace(0.6, 18.0, 16)
    # ↓ 散点。
    points = []
    # ↓ 逐个 λ 求解；前沿扫描把锚定强度调低，让曲线覆盖更宽的风险区间。
    for lam in grid:
        # ↓ 权重。
        w = _optimize(profile_id, lambdas=float(lam), kappa=0.05)
        # ↓ 指标。
        m = _portfolio_metrics(w)
        # ↓ 只保留波动率大于 0 的点。
        if m["volatility"] > 0:
            points.append({
                "volatility": m["volatility"],
                "expected_return": m["expected_return"],
                "lambda": round(float(lam), 3),
            })
    # ↓ 按波动率排序，便于前端连线。
    points.sort(key=lambda p: p["volatility"])
    # ↓ 返回。
    return {
        "points": points,
        "current": {"volatility": current_metrics["volatility"], "expected_return": current_metrics["expected_return"]},
        "glidepath": {"volatility": anchor_metrics["volatility"], "expected_return": anchor_metrics["expected_return"]},
    }


# ------------------------------ 宏观摘要 ------------------------------

# ↓ 画像与新闻标签的匹配表：把宏观主题映射到该画像最关心的资产。
PROFILE_TAGS = {
    "conservative": {"rates", "bonds", "cash", "inflation", "credit", "flows"},
    "balanced": {"rates", "bonds", "cn_equity", "gold", "flows", "policy"},
    "growth": {"cn_equity", "global_equity", "earnings", "growth", "technology", "capex"},
    "aggressive": {"cn_equity", "global_equity", "growth", "technology", "earnings", "capex"},
}


def _news_date(value: str) -> datetime:
    """把 YYYY-MM-DD 转成日期对象，失败时退到很早的日期。"""
    # ↓ try 包裹格式错误。
    try:
        # ↓ 只取前 10 位。
        return datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except Exception:
        # ↓ 失败返回 1970 年，排序时自然靠后。
        return datetime(1970, 1, 1)


def macro_digest(profile_id: str) -> dict:
    """从离线宏观新闻语料生成与画像相关的摘要。"""
    # ↓ 新闻列表。
    items = NEWS_DOC.get("items", []) or []
    # ↓ 目标标签。
    wanted = PROFILE_TAGS.get(profile_id, set())
    # ↓ 基准日期：语料中最新的日期，用于计算新近度。
    base_date = max((_news_date(item.get("date", "")) for item in items), default=datetime(1970, 1, 1))
    # ↓ 打分结果。
    scored = []
    # ↓ 逐条新闻。
    for item in items:
        # ↓ 标签集合。
        tags = set(item.get("tags", []) or [])
        # ↓ 交集数量。
        overlap = len(tags & wanted)
        # ↓ 新近度：一年内线性衰减到 0，避免旧闻占优。
        age_days = max(0, (base_date - _news_date(item.get("date", ""))).days)
        # ↓ 归一化到 0..1。
        recency = max(0.0, 1.0 - age_days / 365.0)
        # ↓ 基础分 + 标签匹配分 + 新近度。
        score = 0.2 + 0.7 * (overlap / max(1, len(wanted))) + 0.1 * recency
        # ↓ 保存。
        scored.append((score, item))
    # ↓ 按分数降序，取前三条。
    scored.sort(key=lambda pair: pair[0], reverse=True)
    # ↓ 选中的新闻。
    chosen = scored[:3]
    # ↓ 摘要条目。
    digest_items = []
    # ↓ 逐条转换。
    for score, item in chosen:
        # ↓ 追加双语字段。
        digest_items.append({
            "id": item.get("id"),
            "date": item.get("date"),
            "source": item.get("source"),
            "tags": item.get("tags", []),
            "tone": item.get("tone", "neutral"),
            "sentiment": item.get("sentiment", 0.0),
            "relevance": round(float(score), 3),
            "title": {"en": item.get("title_en", ""), "zh": item.get("title_zh", "")},
            "summary": {"en": item.get("summary_en", ""), "zh": item.get("summary_zh", "")},
        })
    # ↓ 平均情绪。
    avg_sentiment = float(np.mean([it.get("sentiment", 0.0) for _, it in chosen])) if chosen else 0.0
    # ↓ 情绪标签。
    if avg_sentiment > 0.2:
        # ↓ 偏正面。
        tone = "constructive"
    # ↓ 偏负面。
    elif avg_sentiment < -0.2:
        # ↓ 谨慎。
        tone = "cautious"
    # ↓ 其余。
    else:
        # ↓ 中性。
        tone = "mixed"
    # ↓ 标签汇总，用于摘要句。
    tag_counts = {}
    # ↓ 统计。
    for _, item in chosen:
        # ↓ 逐标签。
        for tag in item.get("tags", []) or []:
            # ↓ 累加。
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    # ↓ 取出现最多的三个标签。
    top_tags = [tag for tag, _ in sorted(tag_counts.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    # ↓ 画像英文名。
    label_en = (PROFILES.get(profile_id) or {}).get("label_en", profile_id)
    # ↓ 画像中文名。
    label_zh = (PROFILES.get(profile_id) or {}).get("label_zh", profile_id)
    # ↓ 返回摘要。
    return {
        "as_of": NEWS_DOC.get("as_of", ""),
        "tone": tone,
        "avg_sentiment": round(avg_sentiment, 3),
        "top_tags": top_tags,
        "items": digest_items,
        "summary_en": ("Three offline headlines matched to the " + label_en + " profile. Overall tone is "
                       + tone + "; recurring themes are " + ", ".join(top_tags or ["macro"]) + ". "),
        "summary_zh": ("与" + label_zh + "画像匹配的三条离线宏观标题。整体语气为" + tone
                       + "；反复出现的主题是" + "、".join(top_tags or ["宏观"]) + "。"),
        "note": "Offline teaching corpus; not real-time news.",
    }


# ------------------------------ 理由生成 ------------------------------

def _pct(value: float) -> str:
    """把小数转成百分比字符串，保留一位小数。"""
    # ↓ 乘 100 并格式化。
    return f"{value * 100:.1f}%"


def _money(value: float) -> str:
    """把金额格式化为千分位整数，便于中文阅读。"""
    # ↓ 四舍五入到整数并加千分位。
    return f"{round(float(value)):,}"


def build_rationale(profile_id: str, classification: dict, weights: np.ndarray, metrics: dict, mc: dict,
                    macro: dict) -> dict:
    """生成中英文配置理由，并附上离线语料检索证据。"""
    # ↓ 画像定义。
    profile = PROFILES.get(profile_id) or {}
    # ↓ 风险厌恶。
    lam = float(profile.get("risk_aversion", 5.0))
    # ↓ 权益仓位。
    equity = float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in EQUITY_IDS))
    # ↓ 防御仓位。
    defensive = float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in DEFENSIVE_IDS))
    # ↓ 主要驱动名称（英文）。
    driver_en = ", ".join([d["label"]["en"].lower() for d in classification.get("drivers", [])[:2]]) or "loss tolerance"
    # ↓ 主要驱动名称（中文）。
    driver_zh = "、".join([d["label"]["zh"] for d in classification.get("drivers", [])[:2]]) or "亏损容忍度"
    # ↓ 检索查询：把画像、分散化、蒙特卡洛组合成关键词。
    query = "portfolio " + profile_id + " diversification markowitz monte carlo risk"
    # ↓ 检索证据。
    hits = BRAIN.retrieve(query, k=2) if getattr(BRAIN, "ready", False) else []
    # ↓ 证据列表。
    evidence = [{"text": h["text"][:500], "score": h["score"]} for h in hits]
    # ↓ 中文理由。
    zh = ("问卷加权风险分数为 " + f"{classification['score']:.2f}" + "，集成模型将其判定为"
          + profile.get("label_zh", profile_id) + "，置信度 " + _pct(classification["confidence"])
          + "。贡献最大的因素是" + driver_zh + "。Markowitz 优化在权重和为 1、各资产上下限的约束下，"
          + "最大化 w·μ − (" + f"{lam:.1f}" + "/2)·w·Σw，并向战略配置锚定，得到约 "
          + _pct(equity) + " 的权益类资产与 " + _pct(defensive) + " 的防御类资产。"
          + "在 " + str(mc["years"][-1]) + " 年、" + str(mc["n_paths"]) + " 条路径的模拟中，"
          + "终值中位数为 " + _money(mc["terminal"]["p50"]) + " 元，5%–95% 区间为 "
          + _money(mc["terminal"]["p5"]) + "–" + _money(mc["terminal"]["p95"]) + " 元，"
          + "终值低于本金的概率约 " + _pct(mc["prob_loss"]) + "。"
          + "离线宏观摘要的整体语气为 " + str(macro.get("tone", "mixed")) + "，主题包括 "
          + "、".join(macro.get("top_tags", []) or ["宏观"]) + "。以上均为模拟，不构成投资建议。")
    # ↓ 英文理由。
    en = ("Your weighted risk score is " + f"{classification['score']:.2f}" + ", which the ensemble maps to the "
          + profile.get("label_en", profile_id) + " profile with " + _pct(classification["confidence"])
          + " confidence. The largest contributions come from " + driver_en + ". "
          + "Under a sum-to-one constraint with per-asset bounds, the Markowitz optimiser maximises "
          + "w·μ − (" + f"{lam:.1f}" + "/2)·w·Σw and is anchored to the strategic glidepath, producing about "
          + _pct(equity) + " growth assets and " + _pct(defensive) + " defensive assets. "
          + "Across " + str(mc["n_paths"]) + " simulated paths over " + str(
                mc["years"][-1]) + " years, the median terminal value is "
          + _money(mc["terminal"]["p50"]) + " with a 5–95% range of " + _money(mc["terminal"]["p5"]) + "–"
          + _money(mc["terminal"]["p95"]) + "; the probability of ending below the initial amount is about "
          + _pct(mc["prob_loss"]) + ". Simulation only — not investment advice. "
          + "The offline macro digest is " + str(macro.get("tone", "mixed")) + " with themes "
          + ", ".join(macro.get("top_tags", []) or ["macro"]) + ".")
    # ↓ 返回。
    return {
        "en": en,
        "zh": zh,
        "evidence": evidence,
        "query": query,
        "drivers": classification.get("drivers", []),
        "formula": "max_w  w·μ − (λ/2)·w·Σw − (κ/2)·||w − anchor||²  s.t. Σw = 1, LO ≤ w ≤ HI",
    }


# ------------------------------ 建议组装 ------------------------------

def _allocation(weights: np.ndarray) -> list:
    """把权重向量转成前端可直接渲染的资产列表。"""
    # ↓ 结果。
    items = []
    # ↓ 逐个资产。
    for i, asset in enumerate(ASSETS):
        # ↓ 追加。
        items.append({
            "id": asset.get("id"),
            "name": {"en": asset.get("name_en", asset.get("id")), "zh": asset.get("name_zh", asset.get("id"))},
            "weight": round(float(weights[i]), 6),
            "expected_return": float(asset.get("expected_return", 0.0)),
            "volatility": float(asset.get("volatility", 0.0)),
            "color": asset.get("color", "#15803D"),
            "description": {"en": asset.get("description_en", ""), "zh": asset.get("description_zh", "")},
        })
    # ↓ 返回。
    return items


def _profile_public(profile_id: str) -> dict:
    """返回画像的公开字段（不含内部锚定向量）。"""
    # ↓ 画像定义。
    p = PROFILES.get(profile_id) or {}
    # ↓ 返回。
    return {
        "id": profile_id,
        "label": {"en": p.get("label_en", profile_id), "zh": p.get("label_zh", profile_id)},
        "description": {"en": p.get("description_en", ""), "zh": p.get("description_zh", "")},
        "risk_aversion": float(p.get("risk_aversion", 5.0)),
        "color": p.get("color", "#15803D"),
        "glidepath": {aid: round(float(GLIDE.get(profile_id, np.zeros(N_ASSETS))[i]), 4) for i, aid in
                      enumerate(ASSET_IDS)},
    }


def build_advice(answers: dict, horizon_years: int, initial_amount: float, locale: str = "en") -> dict:
    """核心流程：分类 → 优化 → 模拟 → 宏观摘要 → 理由，返回完整建议。"""
    # ↓ 分类。
    classification = classify(answers)
    # ↓ 画像 id。
    profile_id = classification["profile"]
    # ↓ 用该画像的风险厌恶求解权重。
    weights = _optimize(profile_id)
    # ↓ 组合指标。
    metrics = _portfolio_metrics(weights)
    # ↓ 蒙特卡洛种子：分数与期限共同决定，保证同输入同输出。
    seed = MC_SEED + int(round(classification["score"] * 10000)) * 31 + int(horizon_years) * 17
    # ↓ 蒙特卡洛。
    mc = _monte_carlo(weights, horizon_years, initial_amount, seed)
    # ↓ 有效前沿。
    frontier = _frontier(profile_id)
    # ↓ 宏观摘要。
    macro = macro_digest(profile_id)
    # ↓ 理由。
    rationale = build_rationale(profile_id, classification, weights, metrics, mc, macro)
    # ↓ 组装返回。
    return {
        "answers": answers,
        "profile": {
            **_profile_public(profile_id),
            "score": classification["score"],
            "confidence": classification["confidence"],
            "probabilities": classification["probabilities"],
            "logreg": classification["logreg"],
            "tree": classification["tree"],
            "votes": classification["votes"],
            "agreement": classification["agreement"],
            "tree_path": classification["tree_path"],
            "fallback": classification["fallback"],
        },
        "allocation": _allocation(weights),
        "weights": {aid: round(float(weights[i]), 8) for i, aid in enumerate(ASSET_IDS)},
        "metrics": {
            **metrics,
            "horizon_years": int(horizon_years),
            "initial_amount": round(float(initial_amount), 2),
            "equity_share": round(float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in EQUITY_IDS)), 4),
            "defensive_share": round(float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in DEFENSIVE_IDS)),
                                     4),
        },
        "monte_carlo": mc,
        "frontier": frontier,
        "macro": macro,
        "rationale": rationale,
        "model": {
            "features": MODEL_FEATURES,
            "logreg_accuracy": float((MODEL_META.get("logreg") or {}).get("test_accuracy", 0.0)),
            "tree_accuracy": float((MODEL_META.get("tree") or {}).get("test_accuracy", 0.0)),
            "ensemble_accuracy": float((MODEL_META.get("ensemble") or {}).get("test_accuracy", 0.0)),
            "agreement": float(MODEL_META.get("agreement", 0.0)),
        },
        "assumptions": {
            "risk_free_rate": RISK_FREE,
            "as_of": ASSET_DOC.get("as_of", ""),
            "currency": ASSET_DOC.get("currency", "CNY"),
        },
        "disclaimer": DISCLAIMER,
        "locale": locale,
    }


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表：每次生成建议保存一行，payload 保存完整结果，便于历史回放。
SCHEMA = """
         -- ↓ 建议会话表。
         CREATE TABLE IF NOT EXISTS advice_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             answers_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 六个问卷答案
             profile
             TEXT
             NOT
             NULL
             DEFAULT
             'balanced',    -- 风险画像
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 加权风险分数
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 集成置信度
             expected_return
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 年化期望收益
             volatility
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 年化波动率
             sharpe
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 夏普比率
             horizon_years
             INTEGER
             NOT
             NULL
             DEFAULT
             10,            -- 投资期限
             initial_amount
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 初始金额
             payload_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整建议结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 按用户与时间查询的索引。
         CREATE INDEX IF NOT EXISTS idx_advice_user ON advice_sessions(user_id, created_at DESC);
-- ↓ 按画像统计的索引。
         CREATE INDEX IF NOT EXISTS idx_advice_profile ON advice_sessions(profile); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建业务表。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建业务表，并在表为空时为 demo 用户写入一条示例建议。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有数据则直接返回，保持幂等。
    count = conn.execute("SELECT COUNT(*) FROM advice_sessions").fetchone()[0]
    # ↓ 有数据。
    if count:
        return
    # ↓ 查找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到就不插入。
    if not demo:
        return
    # ↓ 示例答案：稳健偏成长。
    answers = {
        "age": 0.8,
        "horizon": 0.85,
        "income_stability": 0.7,
        "loss_tolerance": 0.6,
        "experience": 0.4,
        "goal": 0.6,
    }
    # ↓ try 包裹：模型文件异常不应阻止应用启动。
    try:
        # ↓ 生成完整建议。
        payload = build_advice(answers, 10, 100000.0, "en")
    except Exception:
        # ↓ 失败则跳过示例。
        return
    # ↓ 画像。
    profile = payload["profile"]["id"]
    # ↓ 插入。
    conn.execute(
        "INSERT INTO advice_sessions(user_id, answers_json, profile, score, confidence, expected_return, volatility, sharpe, horizon_years, initial_amount, payload_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            int(demo[0]),
            json.dumps(answers, ensure_ascii=False),
            profile,
            float(payload["profile"]["score"]),
            float(payload["profile"]["confidence"]),
            float(payload["metrics"]["expected_return"]),
            float(payload["metrics"]["volatility"]),
            float(payload["metrics"]["sharpe"]),
            10,
            100000.0,
            json.dumps(payload, ensure_ascii=False),
            db.now_iso(),
        ),
    )


# ------------------------------ 辅助函数 ------------------------------

def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户只能访问自己的，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM advice_sessions WHERE id = ?", (session_id,), one=True)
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


def _parse_payload(row: dict) -> dict:
    """把数据库行中的 payload_json 解析为字典。"""
    # ↓ try 包裹损坏数据。
    try:
        # ↓ 解析。
        return json.loads(row.get("payload_json") or "{}")
    except Exception:
        # ↓ 失败返回空字典。
        return {}


def _history_item(row: dict) -> dict:
    """把数据库行转成历史列表项。"""
    # ↓ 画像定义。
    p = PROFILES.get(row.get("profile")) or {}
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "profile": row.get("profile"),
        "label": {"en": p.get("label_en", row.get("profile")), "zh": p.get("label_zh", row.get("profile"))},
        "score": round(float(row.get("score", 0.0)), 4),
        "confidence": round(float(row.get("confidence", 0.0)), 4),
        "expected_return": round(float(row.get("expected_return", 0.0)), 6),
        "volatility": round(float(row.get("volatility", 0.0)), 6),
        "sharpe": round(float(row.get("sharpe", 0.0)), 4),
        "horizon_years": int(row.get("horizon_years", 0)),
        "initial_amount": round(float(row.get("initial_amount", 0.0)), 2),
        "created_at": row.get("created_at"),
    }


# ------------------------------ 路由 ------------------------------

@bp.get("/questionnaire")
@login_required
def questionnaire():
    """返回问卷、画像、资产假设、协方差与默认参数。"""
    # ↓ 资产列表（前端再平衡实验室需要上下限与颜色）。
    assets = []
    # ↓ 逐个资产。
    for asset in ASSETS:
        # ↓ 追加公开字段。
        assets.append({
            "id": asset.get("id"),
            "name": {"en": asset.get("name_en", asset.get("id")), "zh": asset.get("name_zh", asset.get("id"))},
            "expected_return": float(asset.get("expected_return", 0.0)),
            "volatility": float(asset.get("volatility", 0.0)),
            "min_weight": float(asset.get("min_weight", 0.0)),
            "max_weight": float(asset.get("max_weight", 1.0)),
            "color": asset.get("color", "#15803D"),
            "description": {"en": asset.get("description_en", ""), "zh": asset.get("description_zh", "")},
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "questions": QUESTIONS,
        "feature_order": FEATURE_ORDER,
        "feature_weights": SCORE_WEIGHTS,
        "score_cuts": SCORE_CUTS,
        "profiles": [_profile_public(pid) for pid in PROFILE_ORDER],
        "assets": assets,
        "covariance": COV.tolist(),
        "risk_free_rate": RISK_FREE,
        "defaults": {"horizon_years": DEFAULT_HORIZON, "initial_amount": DEFAULT_AMOUNT,
                     "max_horizon_years": MC_MAX_HORIZON},
        "model": {
            "logreg_accuracy": float((MODEL_META.get("logreg") or {}).get("test_accuracy", 0.0)),
            "tree_accuracy": float((MODEL_META.get("tree") or {}).get("test_accuracy", 0.0)),
            "ensemble_accuracy": float((MODEL_META.get("ensemble") or {}).get("test_accuracy", 0.0)),
        },
        "disclaimer": DISCLAIMER,
    })


@bp.post("/advise")
@login_required
def advise():
    """接收问卷答案，生成风险画像、配置权重、模拟区间与解读，并保存会话。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 校验答案。
    try:
        # ↓ 规范化。
        answers = _validate_answers(body.get("answers") or {})
    except ValueError as exc:
        # ↓ 参数错误返回 400。
        return jsonify({"ok": False, "error": "invalid_answers", "message": str(exc)}), 400
    # ↓ 期限：裁剪到 1..30。
    horizon = int(max(1, min(MC_MAX_HORIZON, _safe_float(body.get("horizon_years"), DEFAULT_HORIZON))))
    # ↓ 金额：必须为正，限制在 1 万到 1 亿之间，防止异常值。
    amount = _safe_float(body.get("initial_amount"), DEFAULT_AMOUNT)
    # ↓ 金额下限。
    if amount < 10000:
        amount = 10000.0
    # ↓ 金额上限。
    if amount > 100000000:
        amount = 100000000.0
    # ↓ 界面语言。
    locale = "zh" if body.get("locale") == "zh" else "en"
    # ↓ 生成建议。
    payload = build_advice(answers, horizon, amount, locale)
    # ↓ 写入数据库。
    session_id = db.execute(
        "INSERT INTO advice_sessions(user_id, answers_json, profile, score, confidence, expected_return, volatility, sharpe, horizon_years, initial_amount, payload_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            int(g.user["id"]),
            json.dumps(answers, ensure_ascii=False),
            payload["profile"]["id"],
            float(payload["profile"]["score"]),
            float(payload["profile"]["confidence"]),
            float(payload["metrics"]["expected_return"]),
            float(payload["metrics"]["volatility"]),
            float(payload["metrics"]["sharpe"]),
            horizon,
            amount,
            json.dumps(payload, ensure_ascii=False),
            db.now_iso(),
        ),
    )
    # ↓ 写审计日志。
    db.write_audit("advisor.advise",
                   "session=" + str(session_id) + " profile=" + payload["profile"]["id"] + " score=" + str(
                       payload["profile"]["score"]))
    # ↓ 返回。
    return jsonify({"ok": True, "session_id": session_id, "created_at": db.now_iso(), **payload})


@bp.post("/rebalance")
@login_required
def rebalance():
    """自定义权重 → 指标与模拟；权重会被裁剪到上下限并归一化。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 原始权重字典。
    raw = body.get("weights") or {}
    # ↓ 必须是字典。
    if not isinstance(raw, dict):
        return jsonify({"ok": False, "error": "invalid_weights", "message": "weights must be an object"}), 400
    # ↓ 请求权重向量。
    requested = np.zeros(N_ASSETS, dtype=np.float64)
    # ↓ 逐资产读取。
    for i, aid in enumerate(ASSET_IDS):
        # ↓ 取浮点值。
        requested[i] = max(0.0, _safe_float(raw.get(aid), 0.0))
    # ↓ 总和为零无法归一化。
    if requested.sum() <= 1e-9:
        return jsonify({"ok": False, "error": "empty_weights", "message": "At least one weight must be positive."}), 400
    # ↓ 先按比例归一化。
    normalized = requested / requested.sum()
    # ↓ 再投影到上下限与和为 1 的可行域（保证约束）。
    weights = _finalize(_project(normalized))
    # ↓ 是否发生裁剪或再分配。
    adjusted = bool(np.max(np.abs(weights - requested)) > 1e-6 or abs(float(requested.sum()) - 1.0) > 1e-6)
    # ↓ 期限。
    horizon = int(max(1, min(MC_MAX_HORIZON, _safe_float(body.get("horizon_years"), DEFAULT_HORIZON))))
    # ↓ 金额。
    amount = _safe_float(body.get("initial_amount"), DEFAULT_AMOUNT)
    # ↓ 金额约束。
    amount = max(10000.0, min(100000000.0, amount))
    # ↓ 指标。
    metrics = _portfolio_metrics(weights)
    # ↓ 蒙特卡洛：用权重与期限生成稳定种子，同输入同输出。
    seed = MC_SEED + int(round(float(np.dot(weights, np.arange(1, N_ASSETS + 1))) * 10000)) + horizon * 17
    # ↓ 模拟。
    mc = _monte_carlo(weights, horizon, amount, seed)
    # ↓ 审计。
    db.write_audit("advisor.rebalance", "vol=" + str(metrics["volatility"]) + " ret=" + str(metrics["expected_return"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "weights": {aid: round(float(weights[i]), 8) for i, aid in enumerate(ASSET_IDS)},
        "requested": {aid: round(float(requested[i]), 6) for i, aid in enumerate(ASSET_IDS)},
        "adjusted": adjusted,
        "allocation": _allocation(weights),
        "metrics": {
            **metrics,
            "horizon_years": horizon,
            "initial_amount": round(float(amount), 2),
            "equity_share": round(float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in EQUITY_IDS)), 4),
            "defensive_share": round(float(sum(weights[i] for i, aid in enumerate(ASSET_IDS) if aid in DEFENSIVE_IDS)),
                                     4),
        },
        "monte_carlo": mc,
        "disclaimer": DISCLAIMER,
    })


@bp.get("/history")
@login_required
def history():
    """返回当前用户的建议历史；管理员可用 all=1 查看全部。"""
    # ↓ 管理员且请求全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部会话。
        rows = db.query("SELECT * FROM advice_sessions ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 自己的会话。
        rows = db.query("SELECT * FROM advice_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 转换为列表项。
    items = [_history_item(row) for row in rows]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:session_id>")
@login_required
def history_detail(session_id: int):
    """返回单条建议的完整 payload。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 解析 payload。
    payload = _parse_payload(row)
    # ↓ 返回。
    return jsonify({"ok": True, "session_id": session_id, "created_at": row.get("created_at"), **payload})


@bp.delete("/history/<int:session_id>")
@login_required
def history_delete(session_id: int):
    """删除一条建议会话。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM advice_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("advisor.delete", "session=" + str(session_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的使用统计与模型摘要。"""
    # ↓ 总会话数。
    total = db.query("SELECT COUNT(*) AS c FROM advice_sessions WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 按画像统计。
    rows = db.query(
        "SELECT profile, COUNT(*) AS c FROM advice_sessions WHERE user_id = ? GROUP BY profile ORDER BY c DESC",
        (g.user["id"],))
    # ↓ 平均值：没有数据时返回 0。
    avg = db.query(
        "SELECT AVG(expected_return) AS r, AVG(volatility) AS v, AVG(confidence) AS c FROM advice_sessions WHERE user_id = ?",
        (g.user["id"],), one=True)
    # ↓ 最近一条。
    latest = db.query("SELECT * FROM advice_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],),
                      one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total or 0),
        "by_profile": [{
            "profile": r["profile"],
            "label": {"en": (PROFILES.get(r["profile"]) or {}).get("label_en", r["profile"]),
                      "zh": (PROFILES.get(r["profile"]) or {}).get("label_zh", r["profile"])},
            "count": int(r["c"]),
        } for r in rows],
        "averages": {
            "expected_return": round(float((avg or {}).get("r") or 0.0), 6),
            "volatility": round(float((avg or {}).get("v") or 0.0), 6),
            "confidence": round(float((avg or {}).get("c") or 0.0), 4),
        },
        "latest": _history_item(latest) if latest else None,
        "model": {
            "logreg_accuracy": float((MODEL_META.get("logreg") or {}).get("test_accuracy", 0.0)),
            "tree_accuracy": float((MODEL_META.get("tree") or {}).get("test_accuracy", 0.0)),
            "ensemble_accuracy": float((MODEL_META.get("ensemble") or {}).get("test_accuracy", 0.0)),
            "samples": int((MODEL_META.get("dataset") or {}).get("samples", 0)),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：算法、指标、特征、资产假设与公式。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "labels": LABELS,
        "features": MODEL_FEATURES,
        "feature_order": FEATURE_ORDER,
        "feature_weights": SCORE_WEIGHTS,
        "score_cuts": SCORE_CUTS,
        "dataset": MODEL_META.get("dataset", {}),
        "logreg": {
            "algorithm": "multinomial logistic regression (softmax)",
            **(MODEL_META.get("logreg") or {}),
            "hyperparameters": LOGREG_MODEL.get("hyperparameters", {}),
        },
        "tree": {
            "algorithm": "CART decision tree (Gini impurity)",
            **(MODEL_META.get("tree") or {}),
            "hyperparameters": TREE_MODEL.get("hyperparameters", {}),
        },
        "ensemble": MODEL_META.get("ensemble", {}),
        "agreement": MODEL_META.get("agreement", 0.0),
        "profiles": [_profile_public(pid) for pid in PROFILE_ORDER],
        "assets": [
            {
                "id": a.get("id"),
                "name": {"en": a.get("name_en", a.get("id")), "zh": a.get("name_zh", a.get("id"))},
                "expected_return": float(a.get("expected_return", 0.0)),
                "volatility": float(a.get("volatility", 0.0)),
                "min_weight": float(a.get("min_weight", 0.0)),
                "max_weight": float(a.get("max_weight", 1.0)),
                "color": a.get("color", "#15803D"),
            } for a in ASSETS
        ],
        "covariance": COV.tolist(),
        "correlation": (PORTFOLIO_MODEL.get("correlation") or ASSET_DOC.get("correlation_matrix", [])),
        "risk_free_rate": RISK_FREE,
        "monte_carlo": {
            "n_paths": int(MC_CONFIG.get("n_paths", MC_PATHS)),
            "max_horizon_years": MC_CONFIG.get("max_horizon_years", MC_MAX_HORIZON),
            "model": MC_CONFIG.get("model", "correlated multivariate normal annual returns"),
        },
        "formulas": {
            "logreg": "P(y=k|x) = exp(W_k·x + b_k) / Σ_j exp(W_j·x + b_j)",
            "tree": "Gini(t) = 1 − Σ_k p_k²; split chosen to minimise weighted child Gini",
            "markowitz": "max_w w·μ − (λ/2)·w·Σw − (κ/2)·||w − anchor||², s.t. Σw=1, LO≤w≤HI",
            "covariance": "Σ_ij = σ_i σ_j ρ_ij",
            "monte_carlo": "r_t ~ N(μ, Σ); V_T = V_0 · Π_t (1 + w·r_t)",
            "sharpe": "(E[r_p] − r_f) / σ_p",
        },
        "disclaimer": DISCLAIMER,
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全站建议数量、活跃用户、画像分布与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM advice_sessions", one=True)["c"]
    # ↓ 活跃用户。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM advice_sessions", one=True)["c"]
    # ↓ 画像分布。
    rows = db.query(
        "SELECT profile, COUNT(*) AS c, AVG(expected_return) AS r, AVG(volatility) AS v FROM advice_sessions GROUP BY profile ORDER BY c DESC")
    # ↓ 最近记录。
    recent = db.query(
        "SELECT s.id, s.profile, s.score, s.confidence, s.expected_return, s.volatility, s.horizon_years, s.created_at, u.username FROM advice_sessions s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 20"
    )
    # ↓ 平均指标。
    avg = db.query("SELECT AVG(expected_return) AS r, AVG(volatility) AS v FROM advice_sessions", one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total or 0),
        "active_users": int(users or 0),
        "averages": {
            "expected_return": round(float((avg or {}).get("r") or 0.0), 6),
            "volatility": round(float((avg or {}).get("v") or 0.0), 6),
        },
        "by_profile": [{
            "profile": r["profile"],
            "label": {"en": (PROFILES.get(r["profile"]) or {}).get("label_en", r["profile"]),
                      "zh": (PROFILES.get(r["profile"]) or {}).get("label_zh", r["profile"])},
            "count": int(r["c"]),
            "avg_return": round(float(r["r"] or 0.0), 6),
            "avg_volatility": round(float(r["v"] or 0.0), 6),
        } for r in rows],
        "recent": [{
            "id": r["id"],
            "username": r["username"],
            "profile": r["profile"],
            "score": round(float(r["score"] or 0.0), 4),
            "confidence": round(float(r["confidence"] or 0.0), 4),
            "expected_return": round(float(r["expected_return"] or 0.0), 6),
            "volatility": round(float(r["volatility"] or 0.0), 6),
            "horizon_years": int(r["horizon_years"] or 0),
            "created_at": r["created_at"],
        } for r in recent],
        "model": {
            "logreg_accuracy": float((MODEL_META.get("logreg") or {}).get("test_accuracy", 0.0)),
            "tree_accuracy": float((MODEL_META.get("tree") or {}).get("test_accuracy", 0.0)),
            "ensemble_accuracy": float((MODEL_META.get("ensemble") or {}).get("test_accuracy", 0.0)),
        },
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
