# -*- coding: utf-8 -*-
# ↑ 编码声明：本项目包含大量中文药名、证候与安全提示，必须使用 UTF-8。
"""
domain.py —— 中医药方推荐与禁忌核查的业务后端。

核心流程：
1. 从 data_seed 读取症状、药材、方剂、规则与语料，构建内存知识库；
2. 加载 ml/train_tcm.py 训练出的朴素贝叶斯模型（models/tcm_nb.json）；
3. 用户选择症状/舌象/脉象后，模型给出症状→方剂的后验概率，
   再叠加症状覆盖率与舌脉匹配规则奖励，得到可解释的候选排序；
4. 对每个候选方剂，用 app/core/logic.forward_chain 做谓词逻辑前向推理：
   把“方剂包含某药”“患者妊娠”“某药超量”等写成原子事实，
   把十八反、十九畏、妊娠禁忌、超量规则写成 Horn 子句，
   推导出 Incompatible / Antagonism / PregnancyRisk / Overdose 事实；
5. 有违规事实的方剂被标记为 blocked，并给出逐条可读原因；
   没有违规事实的方剂组成安全方案；
6. 提供知识图谱、方剂/药材详情、历史会诊、统计与管理端总览接口。

所有接口位于 /api/domain 下，除健康检查外均要求登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期计算。

import json  # ↑ 读写种子数据、模型与会诊结果 JSON。
import math  # ↑ 计算对数后验与 softmax 概率。
import os  # ↑ 拼接模型与种子文件路径。
import re  # ↑ 清洗自由文本、匹配关键词。
from collections import Counter, deque  # ↑ 统计症状频次、图遍历队列。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db  # ↑ 路径配置、数据库访问层。
from .auth import admin_required, login_required  # ↑ 登录与管理员权限装饰器。
from .core import logic  # ↑ 谓词逻辑、前向推理与知识图谱基础类。

# ↓ 业务蓝图：所有路由统一挂在 /api/domain 下，避免与平台接口冲突。
bp = Blueprint("tcm_herb", __name__, url_prefix="/api/domain")


# ============================================================
# 一、数据加载与基础工具
# ============================================================

def _load_json(filename: str, default):
    """安全读取 data_seed 或 models 下的 JSON，文件缺失/损坏时返回默认值。"""
    # ↓ 先尝试 data_seed 目录。
    path = os.path.join(config.SEED_DIR, filename)
    # ↓ 如果 data_seed 下不存在，再尝试 models 目录（模型文件）。
    if not os.path.isfile(path):
        # ↓ 模型目录路径。
        path = os.path.join(config.MODEL_DIR, filename)
    # ↓ 使用 try 包裹，保证坏文件不会导致应用无法启动。
    try:
        # ↓ UTF-8 打开。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 任何异常都返回默认值，由调用方决定降级策略。
        return default


# ↓ 方剂原始数据：至少 12 首经典方，实际种子文件提供 20 首。
_FORMULAS_DOC = _load_json("formulas.json", {"formulas": []})
# ↓ 药材原始数据：至少 30 味，实际种子文件提供 88 味。
_HERBS_DOC = _load_json("herbs.json", {"herbs": []})
# ↓ 症状、舌象、脉象目录。
_SYMPTOMS_DOC = _load_json("symptoms.json", {"symptoms": [], "tongues": [], "pulses": [], "categories": []})
# ↓ 配伍禁忌、妊娠与剂量规则。
_RULES_DOC = _load_json("rules.json", {})
# ↓ 离线语料：用于解释生成与模型卡片展示。
_CORPUS_DOC = _load_json("corpus.json", [])
# ↓ 训练好的朴素贝叶斯模型；缺失时后端会降级为症状覆盖率排序。
MODEL = _load_json("tcm_nb.json", {})

# ↓ 以 ID 为键的方剂表，便于 O(1) 查询。
FORMULAS = {item["id"]: item for item in _FORMULAS_DOC.get("formulas", [])}
# ↓ 以 ID 为键的药材表。
HERBS = {item["id"]: item for item in _HERBS_DOC.get("herbs", [])}
# ↓ 以 ID 为键的症状表。
SYMPTOMS = {item["id"]: item for item in _SYMPTOMS_DOC.get("symptoms", [])}
# ↓ 以 ID 为键的舌象表。
TONGUES = {item["id"]: item for item in _SYMPTOMS_DOC.get("tongues", [])}
# ↓ 以 ID 为键的脉象表。
PULSES = {item["id"]: item for item in _SYMPTOMS_DOC.get("pulses", [])}
# ↓ 症状分类表。
SYMPTOM_CATEGORIES = {item["id"]: item for item in _SYMPTOMS_DOC.get("categories", [])}

# ↓ 规则集合的快捷引用。
INCOMPATIBILITIES = _RULES_DOC.get("incompatibilities", [])
# ↓ 十九畏。
ANTAGONISMS = _RULES_DOC.get("antagonisms", [])
# ↓ 妊娠禁忌。
PREGNANCY_CAUTIONS = _RULES_DOC.get("pregnancy_cautions", [])
# ↓ 超量规则：与药材表 max_dose_g 保持一致，但单独存一份便于展示依据。
OVERDOSE_LIMITS = _RULES_DOC.get("overdose_limits", [])
# ↓ 打分权重：从规则文件读取，若缺失则使用默认值。
_SCORING_RULES = _RULES_DOC.get("scoring_rules", [])
# ↓ 权重字典：把规则列表转成容易查询的结构。
SCORING_WEIGHTS = {item["id"]: float(item.get("weight", 0.0)) for item in _SCORING_RULES if "weight" in item}
# ↓ 权重兜底：确保三个分量权重之和为 1。
NB_WEIGHT = SCORING_WEIGHTS.get("score_nb", 0.60)
# ↓ 覆盖率权重。
COVERAGE_WEIGHT = SCORING_WEIGHTS.get("score_coverage", 0.25)
# ↓ 舌脉权重（拆成舌、脉各一半）。
PATTERN_WEIGHT = SCORING_WEIGHTS.get("score_pattern", 0.15)

# ↓ 超量上限字典：规则文件优先，药材表兜底。
OVERDOSE_LIMIT_MAP = {item["herb"]: float(item["max_dose_g"]) for item in OVERDOSE_LIMITS if "herb" in item}
# ↓ 妊娠规则字典：药材 ID -> 规则条目。
PREGNANCY_MAP = {item["herb"]: item for item in PREGNANCY_CAUTIONS if "herb" in item}

# ↓ 诚实声明：所有推荐与核查结果都必须附带这段提示。
DISCLAIMER = {
    "en": "This is an offline teaching prototype. Formula suggestions and safety checks are for demonstration only, not medical advice. Consult a licensed TCM practitioner before using any formula.",
    "zh": "本系统是离线教学原型。方剂推荐与安全核查仅用于演示，不能替代医生诊断与处方；使用任何方剂前请咨询具备资质的中医师。",
}
# ↓ 模型缺失时的降级说明。
FALLBACK_NOTE = {
    "en": "The trained model file is missing; ranking falls back to symptom coverage only.",
    "zh": "训练模型文件缺失，当前仅按症状覆盖率排序。",
}


def _herb_brief(herb_id: str) -> dict:
    """返回药材的轻量结构，用于列表、图谱详情与结果卡片。"""
    # ↓ 取原始药材，找不到时返回空字典。
    herb = HERBS.get(herb_id, {})
    # ↓ 组装前端需要的字段。
    return {
        "id": herb_id,
        "name_en": herb.get("name_en", herb_id),
        "name_zh": herb.get("name_zh", herb_id),
        "pinyin": herb.get("pinyin", ""),
        "nature": herb.get("nature", ""),
        "flavor": herb.get("flavor", []),
        "meridians": herb.get("meridians", []),
        "group": herb.get("group", ""),
        "max_dose_g": herb.get("max_dose_g", 0),
        "pregnancy": herb.get("pregnancy", "safe"),
        "toxicity": herb.get("toxicity", "none"),
    }


def _symptom_brief(symptom_id: str) -> dict:
    """返回症状的轻量结构。"""
    # ↓ 取原始症状。
    item = SYMPTOMS.get(symptom_id, {})
    # ↓ 返回双语名称与分类。
    return {
        "id": symptom_id,
        "name_en": item.get("name_en", symptom_id),
        "name_zh": item.get("name_zh", symptom_id),
        "category": item.get("category", ""),
    }


def _pattern_brief(pattern_id: str, kind: str) -> dict | None:
    """返回舌象或脉象的轻量结构；为空时返回 None。"""
    # ↓ 空值直接返回 None，方便前端 v-if 判断。
    if not pattern_id:
        # ↓ 无舌象/脉象。
        return None
    # ↓ 按类型取表。
    source = TONGUES if kind == "tongue" else PULSES
    # ↓ 取条目。
    item = source.get(pattern_id, {})
    # ↓ 组装。
    return {
        "id": pattern_id,
        "kind": kind,
        "name_en": item.get("name_en", pattern_id),
        "name_zh": item.get("name_zh", pattern_id),
    }


def _formula_summary(formula: dict) -> dict:
    """把方剂压缩成列表/卡片需要的摘要。"""
    # ↓ 返回双语摘要。
    return {
        "id": formula.get("id", ""),
        "name_en": formula.get("name_en", ""),
        "name_zh": formula.get("name_zh", ""),
        "pinyin": formula.get("pinyin", ""),
        "category": formula.get("category", ""),
        "category_en": formula.get("category_en", ""),
        "source": formula.get("source", ""),
        "source_en": formula.get("source_en", ""),
        "indications_en": formula.get("indications_en", ""),
        "indications_zh": formula.get("indications_zh", ""),
        "symptom_count": len(formula.get("symptoms", [])),
        "ingredient_count": len(formula.get("ingredients", [])),
        "keywords": formula.get("keywords", []),
    }


def _formula_doses(formula: dict) -> dict:
    """汇总方剂中每味药的剂量；同一味药出现多次时相加。"""
    # ↓ 结果字典。
    doses: dict[str, float] = {}
    # ↓ 遍历饮片。
    for ingredient in formula.get("ingredients", []):
        # ↓ 药材 ID。
        herb_id = ingredient.get("herb_id", "")
        # ↓ 跳过未知药材，避免脏数据进入规则引擎。
        if herb_id not in HERBS:
            # ↓ 继续下一味。
            continue
        # ↓ 剂量转浮点，非法值按 0 处理。
        try:
            # ↓ 读取剂量。
            dose = float(ingredient.get("dose_g", 0) or 0)
        except (TypeError, ValueError):
            # ↓ 非法剂量置零。
            dose = 0.0
        # ↓ 累加。
        doses[herb_id] = doses.get(herb_id, 0.0) + dose
    # ↓ 返回。
    return doses


def _match_free_text(text: str) -> dict:
    """把自由文本映射为症状、舌象、脉象 ID。

    做法：每个条目在 symptoms.json 中带有中英文关键词；遍历关键词做包含匹配。
    这不是大模型，而是可解释的词典召回，适合离线教学演示。
    """
    # ↓ 空文本返回空匹配。
    if not text:
        # ↓ 结构保持一致。
        return {"symptoms": [], "tongues": [], "pulses": []}
    # ↓ 统一小写，英文关键词大小写不敏感。
    low = str(text).lower()
    # ↓ 症状命中。
    symptom_hits = []
    # ↓ 遍历症状。
    for symptom_id, item in SYMPTOMS.items():
        # ↓ 合并中英文关键词。
        keywords = list(item.get("keywords_en", [])) + list(item.get("keywords_zh", []))
        # ↓ 任意关键词命中即算出现。
        if any(kw and kw.lower() in low for kw in keywords):
            # ↓ 记录症状 ID。
            symptom_hits.append(symptom_id)
    # ↓ 舌象命中。
    tongue_hits = []
    # ↓ 遍历舌象。
    for tongue_id, item in TONGUES.items():
        # ↓ 关键词。
        keywords = list(item.get("keywords_en", [])) + list(item.get("keywords_zh", []))
        # ↓ 命中判断。
        if any(kw and kw.lower() in low for kw in keywords):
            # ↓ 记录。
            tongue_hits.append(tongue_id)
    # ↓ 脉象命中。
    pulse_hits = []
    # ↓ 遍历脉象。
    for pulse_id, item in PULSES.items():
        # ↓ 关键词。
        keywords = list(item.get("keywords_en", [])) + list(item.get("keywords_zh", []))
        # ↓ 命中判断。
        if any(kw and kw.lower() in low for kw in keywords):
            # ↓ 记录。
            pulse_hits.append(pulse_id)
    # ↓ 去重并保持顺序。
    return {
        "symptoms": list(dict.fromkeys(symptom_hits)),
        "tongues": list(dict.fromkeys(tongue_hits)),
        "pulses": list(dict.fromkeys(pulse_hits)),
    }


# ============================================================
# 二、朴素贝叶斯打分
# ============================================================

def _nb_probabilities(feature_set: set[str]) -> dict[str, float] | None:
    """根据特征集合计算每个方剂的后验概率。

    模型导出的是 log_prior 与 log_likelihood；这里先累加对数后验，
    再用 softmax 转成总和为 1 的概率。模型缺失时返回 None，调用方降级。
    """
    # ↓ 模型缺失或没有类别时返回 None。
    if not MODEL or not MODEL.get("labels") or not MODEL.get("log_prior"):
        # ↓ 触发降级。
        return None
    # ↓ 对数分数。
    log_scores: dict[str, float] = {}
    # ↓ 遍历模型中的方剂类别。
    for label in MODEL.get("labels", []):
        # ↓ 从对数先验开始。
        score = float(MODEL.get("log_prior", {}).get(label, -1e9))
        # ↓ 当前类别的似然表。
        table = MODEL.get("log_likelihood", {}).get(label, {})
        # ↓ 累加每个特征的似然；未知特征给一个很小的默认概率。
        for feature in feature_set:
            # ↓ 读取并累加。
            score += float(table.get(feature, -9.0))
        # ↓ 保存。
        log_scores[label] = score
    # ↓ 取最大对数分数，做数值稳定的 softmax。
    max_log = max(log_scores.values()) if log_scores else 0.0
    # ↓ 指数化。
    exps = {label: math.exp(value - max_log) for label, value in log_scores.items()}
    # ↓ 归一化分母。
    total = sum(exps.values()) or 1.0
    # ↓ 返回概率。
    return {label: value / total for label, value in exps.items()}


def _score_breakdown(formula: dict, probs: dict[str, float] | None, max_prob: float,
                     effective_symptoms: list[str], tongue: str, pulse: str) -> dict:
    """计算单个方剂的分数构成：贝叶斯相对概率、症状覆盖率与舌脉规则奖励。"""
    # ↓ 方剂 ID。
    formula_id = formula.get("id", "")
    # ↓ 贝叶斯概率；模型缺失时用 0。
    nb_probability = float(probs.get(formula_id, 0.0)) if probs else 0.0
    # ↓ 相对概率：把最高分归一化到 1，便于不同查询之间比较。
    nb_relative = (nb_probability / max_prob) if max_prob > 0 else 0.0
    # ↓ 当前方剂的主治症状集合。
    formula_symptoms = set(formula.get("symptoms", []))
    # ↓ 命中的症状。
    overlap = [symptom for symptom in effective_symptoms if symptom in formula_symptoms]
    # ↓ 覆盖率：命中症状数 / 方剂主治症状数。
    coverage = (len(overlap) / max(1, len(formula_symptoms)))
    # ↓ 舌象是否命中。
    tongue_match = bool(tongue and tongue == formula.get("tongue"))
    # ↓ 脉象是否命中。
    pulse_match = bool(pulse and pulse == formula.get("pulse"))
    # ↓ 舌脉规则奖励：权重的一半给舌象，一半给脉象。
    rule_bonus = (PATTERN_WEIGHT / 2.0 if tongue_match else 0.0) + (PATTERN_WEIGHT / 2.0 if pulse_match else 0.0)
    # ↓ 综合分数，限制在 0-100。
    score = 100.0 * (NB_WEIGHT * nb_relative + COVERAGE_WEIGHT * coverage + rule_bonus)
    # ↓ 限制上界。
    score = max(0.0, min(100.0, score))
    # ↓ 返回可解释的拆解。
    return {
        "score": round(score, 1),
        "nb_probability": round(nb_probability, 4),
        "nb_relative": round(nb_relative, 4),
        "coverage": round(coverage, 4),
        "matched_symptom_ids": overlap,
        "matched_symptom_count": len(overlap),
        "tongue_match": tongue_match,
        "pulse_match": pulse_match,
        "rule_bonus": round(rule_bonus, 4),
        "weights": {
            "naive_bayes": NB_WEIGHT,
            "coverage": COVERAGE_WEIGHT,
            "pattern": PATTERN_WEIGHT,
        },
    }


def _model_summary() -> dict:
    """返回模型卡片摘要，供推荐结果、统计页与模型接口复用。"""
    # ↓ 模型缺失时的降级摘要。
    if not MODEL:
        # ↓ 返回明确标注 fallback。
        return {
            "name": "rule fallback",
            "available": False,
            "algorithm": "symptom coverage",
            "accuracy": 0.0,
            "top3_accuracy": 0.0,
            "features": 0,
            "labels": len(FORMULAS),
            "training_samples": 0,
            "note": FALLBACK_NOTE,
        }
    # ↓ 指标。
    metrics = MODEL.get("metrics", {})
    # ↓ 训练信息。
    training = MODEL.get("training", {})
    # ↓ 返回摘要。
    return {
        "name": MODEL.get("name", "tcm_symptom_naive_bayes"),
        "available": True,
        "algorithm": MODEL.get("algorithm", "Naive Bayes"),
        "accuracy": metrics.get("accuracy", 0.0),
        "top3_accuracy": metrics.get("top3_accuracy", 0.0),
        "macro_f1": metrics.get("macro_f1", 0.0),
        "features": MODEL.get("feature_count", len(MODEL.get("features", []))),
        "labels": MODEL.get("label_count", len(MODEL.get("labels", []))),
        "training_samples": training.get("total_samples", 0),
        "created_at": MODEL.get("created_at", ""),
        "note": None,
    }


# ============================================================
# 三、谓词逻辑前向推理规则引擎
# ============================================================

def _dose_limit(herb_id: str) -> float:
    """返回药材的参考最大剂量：规则文件优先，药材表兜底。"""
    # ↓ 先查规则文件。
    if herb_id in OVERDOSE_LIMIT_MAP:
        # ↓ 返回规则值。
        return OVERDOSE_LIMIT_MAP[herb_id]
    # ↓ 再查药材表。
    try:
        # ↓ 读取。
        return float(HERBS.get(herb_id, {}).get("max_dose_g", 0) or 0)
    except (TypeError, ValueError):
        # ↓ 非法值按 0 处理，表示不限制。
        return 0.0


def _build_rule_program() -> tuple[list, list[dict]]:
    """把 JSON 规则编译成前向推理需要的 Horn 子句与元数据。

    返回 (rules, metadata)：
    - rules 的元素是 (前提原子列表, 结论原子)；
    - metadata 与 rules 一一对应，保存规则 ID、类型、双语说明，便于解释。
    """
    # ↓ 规则列表。
    rules = []
    # ↓ 元数据列表。
    metadata = []
    # ↓ 十八反：A 与 B 同时出现时，推导 Incompatible(f, A, B)。
    for item in INCOMPATIBILITIES:
        # ↓ 两味药。
        first = item.get("a", "")
        # ↓ 第二味药。
        second = item.get("b", "")
        # ↓ 前提：当前候选方剂 f、包含 A、包含 B。
        premises = [
            logic.Atom("Candidate", (logic.Var("f"),)),
            logic.Atom("Has", (first,)),
            logic.Atom("Has", (second,)),
        ]
        # ↓ 结论。
        conclusion = logic.Atom("Incompatible", (logic.Var("f"), first, second))
        # ↓ 收集。
        rules.append((premises, conclusion))
        # ↓ 元数据。
        metadata.append({
            "rule_id": item.get("id", ""),
            "type": "incompatibility",
            "severity": "critical",
            "herbs": [first, second],
            "title_en": item.get("canonical_en", "Eighteen incompatibilities"),
            "title_zh": item.get("canonical_zh", "十八反"),
            "detail_en": item.get("note_en", ""),
            "detail_zh": item.get("note_zh", ""),
        })
    # ↓ 十九畏：A 与 B 同时出现时，推导 Antagonism(f, A, B)。
    for item in ANTAGONISMS:
        # ↓ 两味药。
        first = item.get("a", "")
        # ↓ 第二味药。
        second = item.get("b", "")
        # ↓ 前提。
        premises = [
            logic.Atom("Candidate", (logic.Var("f"),)),
            logic.Atom("Has", (first,)),
            logic.Atom("Has", (second,)),
        ]
        # ↓ 结论。
        conclusion = logic.Atom("Antagonism", (logic.Var("f"), first, second))
        # ↓ 收集。
        rules.append((premises, conclusion))
        # ↓ 元数据。
        metadata.append({
            "rule_id": item.get("id", ""),
            "type": "antagonism",
            "severity": "critical",
            "herbs": [first, second],
            "title_en": item.get("canonical_en", "Nineteen antagonisms"),
            "title_zh": item.get("canonical_zh", "十九畏"),
            "detail_en": item.get("note_en", ""),
            "detail_zh": item.get("note_zh", ""),
        })
    # ↓ 妊娠禁忌：方剂包含 H 且患者妊娠时，推导 PregnancyRisk(f, H)。
    for item in PREGNANCY_CAUTIONS:
        # ↓ 药材。
        herb_id = item.get("herb", "")
        # ↓ 前提。
        premises = [
            logic.Atom("Candidate", (logic.Var("f"),)),
            logic.Atom("Has", (herb_id,)),
            logic.Atom("Pregnant", ("yes",)),
        ]
        # ↓ 结论。
        conclusion = logic.Atom("PregnancyRisk", (logic.Var("f"), herb_id))
        # ↓ 收集。
        rules.append((premises, conclusion))
        # ↓ 元数据。
        metadata.append({
            "rule_id": item.get("id", ""),
            "type": "pregnancy",
            "severity": "critical" if item.get("severity") == "forbidden" else "high",
            "herbs": [herb_id],
            "title_en": "Pregnancy caution: " + HERBS.get(herb_id, {}).get("name_en", herb_id),
            "title_zh": "妊娠禁忌：" + HERBS.get(herb_id, {}).get("name_zh", herb_id),
            "detail_en": item.get("note_en", ""),
            "detail_zh": item.get("note_zh", ""),
            "pregnancy_severity": item.get("severity", "caution"),
        })
    # ↓ 超量：方剂包含 H 且 DoseOver(H) 时，推导 Overdose(f, H)。
    for item in OVERDOSE_LIMITS:
        # ↓ 药材。
        herb_id = item.get("herb", "")
        # ↓ 前提。
        premises = [
            logic.Atom("Candidate", (logic.Var("f"),)),
            logic.Atom("Has", (herb_id,)),
            logic.Atom("DoseOver", (herb_id,)),
        ]
        # ↓ 结论。
        conclusion = logic.Atom("Overdose", (logic.Var("f"), herb_id))
        # ↓ 收集。
        rules.append((premises, conclusion))
        # ↓ 元数据。
        metadata.append({
            "rule_id": item.get("id", ""),
            "type": "overdose",
            "severity": "high",
            "herbs": [herb_id],
            "title_en": "Dose exceeds reference maximum: " + HERBS.get(herb_id, {}).get("name_en", herb_id),
            "title_zh": "剂量超过参考上限：" + HERBS.get(herb_id, {}).get("name_zh", herb_id),
            "detail_en": item.get("note_en", ""),
            "detail_zh": item.get("note_zh", ""),
            "limit_g": float(item.get("max_dose_g", 0) or 0),
        })
    # ↓ 返回程序。
    return rules, metadata


# ↓ 模块加载时编译一次规则，避免每次请求重复构造。
RULE_PROGRAM, RULE_METADATA = _build_rule_program()


def _check_combination(herb_ids: list[str], doses: dict | None, pregnant: bool, candidate_id: str = "manual") -> dict:
    """对一组药材执行前向推理，返回安全结论、逐条原因与推理轨迹。

    参数：
    - herb_ids：参与的药材 ID 列表；
    - doses：{药材 ID: 剂量克数}，可为空；
    - pregnant：是否妊娠；
    - candidate_id：候选方剂 ID 或 "manual"。
    """
    # ↓ 清洗药材：去重、去掉知识库中不存在的 ID。
    unique_herbs = []
    # ↓ 遍历输入。
    for herb_id in herb_ids:
        # ↓ 只保留合法且未出现过的药材。
        if herb_id in HERBS and herb_id not in unique_herbs:
            # ↓ 追加。
            unique_herbs.append(herb_id)
    # ↓ 清洗剂量：非法值按 0 处理。
    clean_doses: dict[str, float] = {}
    # ↓ 遍历剂量。
    for herb_id, value in (doses or {}).items():
        # ↓ 只处理合法药材。
        if herb_id not in HERBS:
            # ↓ 跳过。
            continue
        # ↓ 尝试转浮点。
        try:
            # ↓ 读取。
            clean_doses[herb_id] = max(0.0, float(value))
        except (TypeError, ValueError):
            # ↓ 非法值置零。
            clean_doses[herb_id] = 0.0
    # ↓ 找出超量药材。
    over_herbs = []
    # ↓ 遍历参与药材。
    for herb_id in unique_herbs:
        # ↓ 剂量。
        dose = clean_doses.get(herb_id, 0.0)
        # ↓ 参考上限。
        limit = _dose_limit(herb_id)
        # ↓ 有上限且剂量超过上限时记录。
        if limit > 0 and dose > limit:
            # ↓ 记录。
            over_herbs.append(herb_id)
    # ↓ 构造事实集合。
    facts = [logic.Atom("Candidate", (candidate_id,))]
    # ↓ 每味药一条 Has 事实。
    facts.extend(logic.Atom("Has", (herb_id,)) for herb_id in unique_herbs)
    # ↓ 妊娠事实。
    if pregnant:
        # ↓ 只有妊娠时才加入 Pregnant 事实，避免无关推理。
        facts.append(logic.Atom("Pregnant", ("yes",)))
    # ↓ 超量事实。
    facts.extend(logic.Atom("DoseOver", (herb_id,)) for herb_id in over_herbs)
    # ↓ 执行前向推理。
    result = logic.forward_chain(RULE_PROGRAM, facts, max_iter=40)
    # ↓ 逐条解释。
    violations = []
    # ↓ 已见规则集合，避免同一规则重复记录。
    seen = set()
    # ↓ 遍历推理步骤。
    for step in result.get("steps", []):
        # ↓ 规则下标。
        index = int(step.get("rule", -1))
        # ↓ 防御越界。
        if index < 0 or index >= len(RULE_METADATA):
            # ↓ 跳过。
            continue
        # ↓ 元数据。
        meta = RULE_METADATA[index]
        # ↓ 去重键：规则 ID + 推导事实。
        key = (meta.get("rule_id", ""), step.get("derived", ""))
        # ↓ 已记录则跳过。
        if key in seen:
            # ↓ 继续。
            continue
        # ↓ 记录。
        seen.add(key)
        # ↓ 复制元数据，避免修改全局对象。
        reason = dict(meta)
        # ↓ 补充药材名称，前端无需再查表。
        reason["herb_names_en"] = [HERBS.get(h, {}).get("name_en", h) for h in meta.get("herbs", [])]
        # ↓ 中文名称。
        reason["herb_names_zh"] = [HERBS.get(h, {}).get("name_zh", h) for h in meta.get("herbs", [])]
        # ↓ 超量规则补充实际剂量与上限。
        if meta.get("type") == "overdose":
            # ↓ 药材 ID。
            herb_id = meta.get("herbs", [""])[0]
            # ↓ 实际剂量。
            reason["dose_g"] = round(clean_doses.get(herb_id, 0.0), 2)
            # ↓ 上限。
            reason["limit_g"] = round(float(meta.get("limit_g", 0.0)), 2)
        # ↓ 保存原因。
        violations.append(reason)
    # ↓ 是否被阻断。
    blocked = len(violations) > 0
    # ↓ 构造返回。
    return {
        "safe": not blocked,
        "blocked": blocked,
        "violation_count": len(violations),
        "violations": violations,
        "checked_herbs": [_herb_brief(herb_id) for herb_id in unique_herbs],
        "overdose_herbs": over_herbs,
        "pregnant": bool(pregnant),
        "trace": {
            "rule_count": len(RULE_PROGRAM),
            "fact_count": len(result.get("facts", [])),
            "derived_count": len(result.get("steps", [])),
            "steps": result.get("steps", [])[:15],
            "facts": result.get("facts", [])[:40],
        },
    }


def _compact_safety(check: dict) -> dict:
    """压缩安全核查结果，去掉大段推理轨迹，用于推荐列表。"""
    # ↓ 只保留前端结果卡片需要的字段。
    return {
        "safe": check.get("safe", False),
        "blocked": check.get("blocked", False),
        "violation_count": check.get("violation_count", 0),
        "violations": check.get("violations", []),
        "checked_herb_count": len(check.get("checked_herbs", [])),
        "overdose_herbs": check.get("overdose_herbs", []),
    }


# ============================================================
# 四、方剂详情与推荐主流程
# ============================================================

def _formula_detail(formula_id: str, pregnant: bool = False) -> dict | None:
    """返回方剂完整详情：饮片、剂量、煎服法、注意事项与安全核查。"""
    # ↓ 取方剂。
    formula = FORMULAS.get(formula_id)
    # ↓ 不存在返回 None。
    if not formula:
        # ↓ 由路由返回 404。
        return None
    # ↓ 汇总剂量。
    doses = _formula_doses(formula)
    # ↓ 执行规则引擎。
    safety = _check_combination(list(doses.keys()), doses, pregnant, formula_id)
    # ↓ 饮片详情：在原始剂量信息上附加药材属性。
    ingredients = []
    # ↓ 遍历饮片。
    for ingredient in formula.get("ingredients", []):
        # ↓ 复制原始结构。
        entry = dict(ingredient)
        # ↓ 附加药材属性。
        entry["herb"] = _herb_brief(ingredient.get("herb_id", ""))
        # ↓ 判断该药是否超量。
        limit = _dose_limit(ingredient.get("herb_id", ""))
        # ↓ 剂量。
        try:
            # ↓ 读取。
            dose = float(ingredient.get("dose_g", 0) or 0)
        except (TypeError, ValueError):
            # ↓ 非法值置零。
            dose = 0.0
        # ↓ 是否超量。
        entry["over_limit"] = bool(limit > 0 and dose > limit)
        # ↓ 参考上限。
        entry["reference_max_g"] = limit
        # ↓ 保存。
        ingredients.append(entry)
    # ↓ 主治症状。
    symptoms = [_symptom_brief(symptom_id) for symptom_id in formula.get("symptoms", [])]
    # ↓ 舌象。
    tongue = _pattern_brief(formula.get("tongue", ""), "tongue")
    # ↓ 脉象。
    pulse = _pattern_brief(formula.get("pulse", ""), "pulse")
    # ↓ 相关方剂：共享至少一味药的其他方剂，最多 5 首。
    related = []
    # ↓ 当前方剂的药材集合。
    herb_set = set(doses.keys())
    # ↓ 遍历其他方剂。
    for other_id, other in FORMULAS.items():
        # ↓ 跳过自己。
        if other_id == formula_id:
            # ↓ 继续。
            continue
        # ↓ 共享药材。
        shared = herb_set & set(_formula_doses(other).keys())
        # ↓ 至少共享一味才相关。
        if shared:
            # ↓ 摘要。
            summary = _formula_summary(other)
            # ↓ 共享药材数量。
            summary["shared_herb_count"] = len(shared)
            # ↓ 追加。
            related.append(summary)
    # ↓ 按共享药材数量降序，最多 5 首。
    related.sort(key=lambda item: item.get("shared_herb_count", 0), reverse=True)
    # ↓ 截断。
    related = related[:5]
    # ↓ 返回完整详情。
    return {
        **_formula_summary(formula),
        "ingredients": ingredients,
        "symptoms": symptoms,
        "tongue": tongue,
        "pulse": pulse,
        "decoction_en": formula.get("decoction_en", ""),
        "decoction_zh": formula.get("decoction_zh", ""),
        "course_en": formula.get("course_en", ""),
        "course_zh": formula.get("course_zh", ""),
        "cautions_en": formula.get("cautions_en", ""),
        "cautions_zh": formula.get("cautions_zh", ""),
        "safety": safety,
        "related": related,
    }


def _recommend_payload(symptom_ids: list[str], free_text: str, tongue: str, pulse: str, pregnant: bool) -> dict | None:
    """执行一次完整推荐：症状召回、贝叶斯排序、规则核查、安全方案生成。

    返回 None 表示用户没有提供任何有效输入。
    """
    # ↓ 自由文本召回。
    matched = _match_free_text(free_text)
    # ↓ 只保留合法症状。
    selected = [symptom_id for symptom_id in symptom_ids if symptom_id in SYMPTOMS]
    # ↓ 合并文本命中的症状，去重且保持顺序。
    effective_symptoms = list(dict.fromkeys(selected + matched.get("symptoms", [])))
    # ↓ 舌象：显式选择优先，否则用文本命中的第一个。
    effective_tongue = tongue if tongue in TONGUES else (
        matched.get("tongues", [])[0] if matched.get("tongues") else "")
    # ↓ 脉象：同理。
    effective_pulse = pulse if pulse in PULSES else (matched.get("pulses", [])[0] if matched.get("pulses") else "")
    # ↓ 特征集合：症状 + 舌象 + 脉象。
    feature_set = set(effective_symptoms)
    # ↓ 舌象特征。
    if effective_tongue:
        # ↓ 加前缀。
        feature_set.add("tongue:" + effective_tongue)
    # ↓ 脉象特征。
    if effective_pulse:
        # ↓ 加前缀。
        feature_set.add("pulse:" + effective_pulse)
    # ↓ 没有任何有效特征时返回 None。
    if not feature_set:
        # ↓ 路由提示用户至少提供一项。
        return None
    # ↓ 贝叶斯后验。
    probs = _nb_probabilities(feature_set)
    # ↓ 最大概率，用于相对归一化。
    max_prob = max(probs.values()) if probs else 0.0
    # ↓ 候选结果。
    candidates = []
    # ↓ 遍历全部方剂。
    for formula_id, formula in FORMULAS.items():
        # ↓ 分数拆解。
        breakdown = _score_breakdown(formula, probs, max_prob, effective_symptoms, effective_tongue, effective_pulse)
        # ↓ 方剂剂量。
        doses = _formula_doses(formula)
        # ↓ 规则核查。
        safety = _check_combination(list(doses.keys()), doses, pregnant, formula_id)
        # ↓ 摘要。
        summary = _formula_summary(formula)
        # ↓ 结果条目。
        item = {
            **summary,
            "score": breakdown["score"],
            "breakdown": breakdown,
            "status": "blocked" if safety.get("blocked") else "safe",
            "safety": _compact_safety(safety),
            "decoction_preview_en": (formula.get("decoction_en", "") or "")[:140],
            "decoction_preview_zh": (formula.get("decoction_zh", "") or "")[:140],
        }
        # ↓ 加入候选列表。
        candidates.append(item)
    # ↓ 安全候选：按分数降序。
    safe = sorted([item for item in candidates if item.get("status") == "safe"], key=lambda item: item.get("score", 0),
                  reverse=True)
    # ↓ 阻断候选：按分数降序，便于解释“本来可能推荐但被拦下”。
    blocked = sorted([item for item in candidates if item.get("status") == "blocked"],
                     key=lambda item: item.get("score", 0), reverse=True)
    # ↓ 给安全候选编号。
    for index, item in enumerate(safe, start=1):
        # ↓ 序号。
        item["rank"] = index
    # ↓ 给阻断候选编号。
    for index, item in enumerate(blocked, start=1):
        # ↓ 序号。
        item["rank"] = index
    # ↓ 安全方案：最高分且未被阻断的方剂，返回完整详情。
    safe_plan = None
    # ↓ 存在安全候选时生成。
    if safe:
        # ↓ 取第一名。
        top = safe[0]
        # ↓ 完整详情。
        safe_plan = _formula_detail(top.get("id", ""), pregnant)
        # ↓ 把分数信息合并进方案。
        if safe_plan:
            # ↓ 分数。
            safe_plan["score"] = top.get("score", 0)
            # ↓ 拆解。
            safe_plan["breakdown"] = top.get("breakdown", {})
            # ↓ 状态。
            safe_plan["status"] = "safe"
            # ↓ 序号。
            safe_plan["rank"] = 1
    # ↓ 返回完整推荐结果。
    return {
        "query": {
            "symptoms": [_symptom_brief(symptom_id) for symptom_id in selected],
            "effective_symptoms": [_symptom_brief(symptom_id) for symptom_id in effective_symptoms],
            "free_text": free_text,
            "matched_free_text": matched,
            "tongue": _pattern_brief(effective_tongue, "tongue"),
            "pulse": _pattern_brief(effective_pulse, "pulse"),
            "pregnant": bool(pregnant),
            "feature_count": len(feature_set),
        },
        "safe": safe[:8],
        "safe_total": len(safe),
        "blocked": blocked,
        "blocked_total": len(blocked),
        "safe_plan": safe_plan,
        "candidate_total": len(candidates),
        "model": _model_summary(),
        "disclaimer": DISCLAIMER,
    }


# ============================================================
# 五、知识图谱
# ============================================================

# ↓ 图谱节点分类：ECharts 用 category 下标着色。
GRAPH_CATEGORIES = [
    {"id": "formula", "name_en": "Formula", "name_zh": "方剂"},
    {"id": "herb", "name_en": "Herb", "name_zh": "药材"},
    {"id": "symptom", "name_en": "Symptom", "name_zh": "症状"},
    {"id": "pattern", "name_en": "Tongue / pulse", "name_zh": "舌象脉象"},
]
# ↓ 节点前缀 -> 分类下标。
GRAPH_CATEGORY_INDEX = {"formula": 0, "herb": 1, "symptom": 2, "pattern": 3}


def _build_graph_data() -> tuple[list[dict], list[dict]]:
    """构造全量知识图谱节点与边。

    节点：方剂、药材、症状、舌象/脉象；
    边：方剂包含药材、方剂主治症状、方剂提示舌脉、药材之间十八反/十九畏。
    """
    # ↓ 节点列表。
    nodes = []
    # ↓ 边列表。
    edges = []
    # ↓ 方剂节点与关系。
    for formula_id, formula in FORMULAS.items():
        # ↓ 节点 ID 加前缀，避免与药材/症状重名。
        node_id = "f:" + formula_id
        # ↓ 添加节点。
        nodes.append({
            "id": node_id,
            "raw_id": formula_id,
            "type": "formula",
            "category": GRAPH_CATEGORY_INDEX["formula"],
            "name_en": formula.get("name_en", formula_id),
            "name_zh": formula.get("name_zh", formula_id),
            "pinyin": formula.get("pinyin", ""),
            "symbol_size": 34,
            "meta": {
                "category": formula.get("category", ""),
                "source": formula.get("source", ""),
                "indications_en": formula.get("indications_en", ""),
                "indications_zh": formula.get("indications_zh", ""),
                "ingredient_count": len(formula.get("ingredients", [])),
                "symptom_count": len(formula.get("symptoms", [])),
            },
        })
        # ↓ 包含关系。
        for ingredient in formula.get("ingredients", []):
            # ↓ 药材 ID。
            herb_id = ingredient.get("herb_id", "")
            # ↓ 只连接知识库中存在的药材。
            if herb_id in HERBS:
                # ↓ 加边。
                edges.append({
                    "source": node_id,
                    "target": "h:" + herb_id,
                    "relation": "contains",
                    "label_en": "contains",
                    "label_zh": "包含",
                    "severity": "normal",
                })
        # ↓ 主治关系。
        for symptom_id in formula.get("symptoms", []):
            # ↓ 只连接合法症状。
            if symptom_id in SYMPTOMS:
                # ↓ 加边。
                edges.append({
                    "source": node_id,
                    "target": "s:" + symptom_id,
                    "relation": "treats",
                    "label_en": "treats",
                    "label_zh": "主治",
                    "severity": "normal",
                })
        # ↓ 舌象关系。
        if formula.get("tongue") in TONGUES:
            # ↓ 加边。
            edges.append({
                "source": node_id,
                "target": "t:" + formula["tongue"],
                "relation": "indicates",
                "label_en": "indicates",
                "label_zh": "提示",
                "severity": "normal",
            })
        # ↓ 脉象关系。
        if formula.get("pulse") in PULSES:
            # ↓ 加边。
            edges.append({
                "source": node_id,
                "target": "p:" + formula["pulse"],
                "relation": "indicates",
                "label_en": "indicates",
                "label_zh": "提示",
                "severity": "normal",
            })
    # ↓ 药材节点。
    for herb_id, herb in HERBS.items():
        # ↓ 节点。
        nodes.append({
            "id": "h:" + herb_id,
            "raw_id": herb_id,
            "type": "herb",
            "category": GRAPH_CATEGORY_INDEX["herb"],
            "name_en": herb.get("name_en", herb_id),
            "name_zh": herb.get("name_zh", herb_id),
            "pinyin": herb.get("pinyin", ""),
            "symbol_size": 20,
            "meta": {
                "nature": herb.get("nature", ""),
                "flavor": herb.get("flavor", []),
                "meridians": herb.get("meridians", []),
                "group": herb.get("group", ""),
                "functions_en": herb.get("functions_en", ""),
                "functions_zh": herb.get("functions_zh", ""),
                "max_dose_g": herb.get("max_dose_g", 0),
                "pregnancy": herb.get("pregnancy", "safe"),
                "toxicity": herb.get("toxicity", "none"),
            },
        })
    # ↓ 症状节点。
    for symptom_id, symptom in SYMPTOMS.items():
        # ↓ 节点。
        nodes.append({
            "id": "s:" + symptom_id,
            "raw_id": symptom_id,
            "type": "symptom",
            "category": GRAPH_CATEGORY_INDEX["symptom"],
            "name_en": symptom.get("name_en", symptom_id),
            "name_zh": symptom.get("name_zh", symptom_id),
            "symbol_size": 14,
            "meta": {
                "category": symptom.get("category", ""),
                "category_en": SYMPTOM_CATEGORIES.get(symptom.get("category", ""), {}).get("name_en", ""),
                "category_zh": SYMPTOM_CATEGORIES.get(symptom.get("category", ""), {}).get("name_zh", ""),
            },
        })
    # ↓ 舌象节点。
    for tongue_id, tongue in TONGUES.items():
        # ↓ 节点。
        nodes.append({
            "id": "t:" + tongue_id,
            "raw_id": tongue_id,
            "type": "pattern",
            "category": GRAPH_CATEGORY_INDEX["pattern"],
            "name_en": tongue.get("name_en", tongue_id),
            "name_zh": tongue.get("name_zh", tongue_id),
            "symbol_size": 12,
            "meta": {"kind": "tongue"},
        })
    # ↓ 脉象节点。
    for pulse_id, pulse in PULSES.items():
        # ↓ 节点。
        nodes.append({
            "id": "p:" + pulse_id,
            "raw_id": pulse_id,
            "type": "pattern",
            "category": GRAPH_CATEGORY_INDEX["pattern"],
            "name_en": pulse.get("name_en", pulse_id),
            "name_zh": pulse.get("name_zh", pulse_id),
            "symbol_size": 12,
            "meta": {"kind": "pulse"},
        })
    # ↓ 十八反禁忌边。
    for item in INCOMPATIBILITIES:
        # ↓ 两味药都必须在知识库中。
        if item.get("a") in HERBS and item.get("b") in HERBS:
            # ↓ 加边。
            edges.append({
                "source": "h:" + item["a"],
                "target": "h:" + item["b"],
                "relation": "incompatibility",
                "label_en": "eighteen incompatibilities",
                "label_zh": "十八反",
                "severity": "critical",
            })
    # ↓ 十九畏禁忌边。
    for item in ANTAGONISMS:
        # ↓ 两味药都必须在知识库中。
        if item.get("a") in HERBS and item.get("b") in HERBS:
            # ↓ 加边。
            edges.append({
                "source": "h:" + item["a"],
                "target": "h:" + item["b"],
                "relation": "antagonism",
                "label_en": "nineteen antagonisms",
                "label_zh": "十九畏",
                "severity": "critical",
            })
    # ↓ 返回。
    return nodes, edges


# ↓ 模块加载时构建一次图谱。
GRAPH_NODES, GRAPH_EDGES = _build_graph_data()
# ↓ 节点索引：node_id -> 节点。
GRAPH_INDEX = {node["id"]: node for node in GRAPH_NODES}
# ↓ 邻接表：node_id -> 邻居 node_id 集合。
GRAPH_ADJ: dict[str, set[str]] = {}
# ↓ 初始化所有节点的邻接集合。
for node in GRAPH_NODES:
    # ↓ 空集合。
    GRAPH_ADJ.setdefault(node["id"], set())
# ↓ 遍历边，建立双向邻接。
for edge in GRAPH_EDGES:
    # ↓ 起点。
    source = edge["source"]
    # ↓ 终点。
    target = edge["target"]
    # ↓ 双向邻接，便于任意节点出发做子图。
    GRAPH_ADJ.setdefault(source, set()).add(target)
    # ↓ 反向。
    GRAPH_ADJ.setdefault(target, set()).add(source)


def _resolve_focus(focus: str) -> str:
    """把用户传入的 focus 解析成带前缀的节点 ID；找不到返回空串。"""
    # ↓ 空值。
    if not focus:
        # ↓ 返回空。
        return ""
    # ↓ 已经是完整 ID。
    if focus in GRAPH_INDEX:
        # ↓ 直接返回。
        return focus
    # ↓ 依次尝试前缀。
    for prefix in ("f:", "h:", "s:", "t:", "p:"):
        # ↓ 候选。
        candidate = prefix + focus
        # ↓ 存在则返回。
        if candidate in GRAPH_INDEX:
            # ↓ 返回。
            return candidate
    # ↓ 找不到。
    return ""


def _subgraph(focus_id: str, depth: int) -> tuple[list[dict], list[dict]]:
    """从焦点节点出发做 BFS，返回 depth 跳以内的节点与两端都在子图内的边。"""
    # ↓ 已访问节点。
    visited = {focus_id}
    # ↓ 队列。
    queue = deque([(focus_id, 0)])
    # ↓ BFS。
    while queue:
        # ↓ 弹出。
        node_id, level = queue.popleft()
        # ↓ 达到深度上限则不再扩展。
        if level >= depth:
            # ↓ 继续下一个。
            continue
        # ↓ 遍历邻居。
        for neighbor in GRAPH_ADJ.get(node_id, set()):
            # ↓ 新节点。
            if neighbor not in visited:
                # ↓ 记录。
                visited.add(neighbor)
                # ↓ 入队。
                queue.append((neighbor, level + 1))
    # ↓ 子图节点。
    nodes = [GRAPH_INDEX[node_id] for node_id in GRAPH_INDEX if node_id in visited]
    # ↓ 子图边：两端都在 visited 中。
    edges = [edge for edge in GRAPH_EDGES if edge["source"] in visited and edge["target"] in visited]
    # ↓ 返回。
    return nodes, edges


def _scope_graph(scope: str) -> tuple[list[dict], list[dict]]:
    """按前端选择的视角过滤图谱，避免全图过密。"""
    # ↓ 默认返回全图。
    if scope in ("", "full", "all"):
        # ↓ 全量。
        return GRAPH_NODES, GRAPH_EDGES
    # ↓ 方剂视角：方剂 + 药材 + 症状 + 舌脉，只保留结构性关系。
    if scope == "formulas":
        # ↓ 允许的节点类型。
        allowed = {"formula", "herb", "symptom", "pattern"}
        # ↓ 允许的关系。
        relations = {"contains", "treats", "indicates"}
    # ↓ 药材视角：药材 + 方剂，保留包含关系与禁忌关系。
    elif scope == "herbs":
        # ↓ 允许的节点类型。
        allowed = {"herb", "formula"}
        # ↓ 允许的关系。
        relations = {"contains", "incompatibility", "antagonism"}
    # ↓ 症状视角：症状 + 方剂，保留主治关系。
    elif scope == "symptoms":
        # ↓ 允许的节点类型。
        allowed = {"symptom", "formula"}
        # ↓ 允许的关系。
        relations = {"treats"}
    # ↓ 未知视角回退全图。
    else:
        # ↓ 全量。
        return GRAPH_NODES, GRAPH_EDGES
    # ↓ 过滤节点。
    nodes = [node for node in GRAPH_NODES if node["type"] in allowed]
    # ↓ 保留节点集合。
    node_ids = {node["id"] for node in nodes}
    # ↓ 过滤边。
    edges = [edge for edge in GRAPH_EDGES if
             edge["relation"] in relations and edge["source"] in node_ids and edge["target"] in node_ids]
    # ↓ 返回。
    return nodes, edges


def _graph_response(nodes: list[dict], edges: list[dict], scope: str, focus: str, depth: int) -> dict:
    """组装图谱接口响应：节点、边、分类、统计与焦点信息。"""
    # ↓ 类型计数。
    counts = Counter(node["type"] for node in nodes)
    # ↓ 返回。
    return {
        "nodes": nodes,
        "edges": edges,
        "categories": GRAPH_CATEGORIES,
        "scope": scope,
        "focus": focus,
        "depth": depth,
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "formulas": counts.get("formula", 0),
            "herbs": counts.get("herb", 0),
            "symptoms": counts.get("symptom", 0),
            "patterns": counts.get("pattern", 0),
        },
    }


# ============================================================
# 六、数据库与种子数据
# ============================================================

# ↓ 业务表：保存每次推荐会诊，便于历史回顾与统计。
SCHEMA = """
         -- ↓ 会诊表：一次推荐请求一行。
         CREATE TABLE IF NOT EXISTS tcm_consultations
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
             symptom_ids
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 用户选择的症状 ID JSON
             free_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 自由文本描述
             tongue
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 舌象 ID
             pulse
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 脉象 ID
             pregnant
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否妊娠
             top_formula
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最高分且安全的方剂
             top_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 最高分
             safe_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 安全候选数
             blocked_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 被阻断候选数
             results_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整推荐结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 用户按时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_tcm_consult_user ON tcm_consultations(user_id, created_at DESC);
-- ↓ 管理端按方剂统计。
         CREATE INDEX IF NOT EXISTS idx_tcm_consult_formula ON tcm_consultations(top_formula); \
         """


def seed(conn) -> None:
    """创建业务表并写入一条演示会诊；必须幂等。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 检查是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM tcm_consultations").fetchone()[0]
    # ↓ 有数据则只建表，不重复插入。
    if count:
        # ↓ 返回。
        return
    # ↓ 查找演示用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有演示用户则跳过。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 用内置演示症状生成一次真实推荐，保证历史页有内容。
    payload = _recommend_payload(
        ["chills", "fever", "no_sweat", "headache", "body_ache", "cough", "wheezing", "nasal_congestion"],
        "",
        "tongue_pale_white",
        "pulse_floating_tight",
        False,
    )
    # ↓ 生成失败则跳过。
    if not payload:
        # ↓ 返回。
        return
    # ↓ 取安全方案。
    plan = payload.get("safe_plan") or {}
    # ↓ 最高分方剂。
    top_formula = plan.get("id", "")
    # ↓ 最高分。
    top_score = float(plan.get("score", 0) or 0)
    # ↓ 写入演示会诊。
    conn.execute(
        "INSERT INTO tcm_consultations(user_id, symptom_ids, free_text, tongue, pulse, pregnant, top_formula, top_score, safe_count, blocked_count, results_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            demo[0],
            json.dumps([item["id"] for item in payload["query"]["symptoms"]], ensure_ascii=False),
            "",
            payload["query"].get("tongue", {}).get("id", "") if payload["query"].get("tongue") else "",
            payload["query"].get("pulse", {}).get("id", "") if payload["query"].get("pulse") else "",
            0,
            top_formula,
            top_score,
            int(payload.get("safe_total", 0)),
            int(payload.get("blocked_total", 0)),
            json.dumps(payload, ensure_ascii=False),
            db.now_iso(),
        ),
    )


# ============================================================
# 七、会诊记录与统计辅助
# ============================================================

def _owned_consultation(consultation_id: int) -> dict | None:
    """读取会诊记录并校验归属：普通用户只能访问自己的，管理员可以访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM tcm_consultations WHERE id = ?", (consultation_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 None。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 普通用户校验 user_id。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 无权访问。
        return None
    # ↓ 返回。
    return row


def _consultation_payload(row: dict, with_results: bool = True) -> dict:
    """把会诊数据库行转换为前端结构。"""
    # ↓ 解析症状 ID。
    try:
        # ↓ JSON 解析。
        symptom_ids = json.loads(row.get("symptom_ids") or "[]")
    except Exception:
        # ↓ 解析失败时为空。
        symptom_ids = []
    # ↓ 解析完整结果。
    results = {}
    # ↓ 只在需要时解析，列表页可以省掉大对象。
    if with_results:
        # ↓ try 包裹。
        try:
            # ↓ 解析。
            results = json.loads(row.get("results_json") or "{}")
        except Exception:
            # ↓ 失败时为空对象。
            results = {}
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "created_at": row.get("created_at"),
        "top_formula": row.get("top_formula", ""),
        "top_formula_name_en": FORMULAS.get(row.get("top_formula", ""), {}).get("name_en", ""),
        "top_formula_name_zh": FORMULAS.get(row.get("top_formula", ""), {}).get("name_zh", ""),
        "top_score": row.get("top_score", 0),
        "safe_count": row.get("safe_count", 0),
        "blocked_count": row.get("blocked_count", 0),
        "pregnant": bool(row.get("pregnant", 0)),
        "query": {
            "symptoms": [_symptom_brief(symptom_id) for symptom_id in symptom_ids if symptom_id in SYMPTOMS],
            "free_text": row.get("free_text", ""),
            "tongue": _pattern_brief(row.get("tongue", ""), "tongue"),
            "pulse": _pattern_brief(row.get("pulse", ""), "pulse"),
        },
        "results": results,
    }


def _personal_stats(user_id: int) -> dict:
    """计算个人使用统计与模型信息。"""
    # ↓ 总会诊数。
    total = db.query("SELECT COUNT(*) AS c FROM tcm_consultations WHERE user_id = ?", (user_id,), one=True)["c"]
    # ↓ 安全方案总数（各次会诊安全候选数之和）。
    safe_sum = \
        db.query("SELECT COALESCE(SUM(safe_count),0) AS c FROM tcm_consultations WHERE user_id = ?", (user_id,),
                 one=True)[
            "c"]
    # ↓ 被阻断方案总数。
    blocked_sum = \
        db.query("SELECT COALESCE(SUM(blocked_count),0) AS c FROM tcm_consultations WHERE user_id = ?", (user_id,),
                 one=True)["c"]
    # ↓ 至少触发一次阻断的会诊数。
    blocked_consults = \
        db.query("SELECT COUNT(*) AS c FROM tcm_consultations WHERE user_id = ? AND blocked_count > 0", (user_id,),
                 one=True)["c"]
    # ↓ 平均最高分。
    avg_score = \
        db.query("SELECT COALESCE(AVG(top_score),0) AS s FROM tcm_consultations WHERE user_id = ?", (user_id,),
                 one=True)[
            "s"]
    # ↓ 按方剂统计。
    by_formula_rows = db.query(
        "SELECT top_formula AS formula_id, COUNT(*) AS c, AVG(top_score) AS s FROM tcm_consultations WHERE user_id = ? AND top_formula != '' GROUP BY top_formula ORDER BY c DESC LIMIT 8",
        (user_id,),
    )
    # ↓ 组装方剂统计。
    by_formula = []
    # ↓ 遍历。
    for row in by_formula_rows:
        # ↓ 方剂名称。
        formula = FORMULAS.get(row["formula_id"], {})
        # ↓ 追加。
        by_formula.append({
            "formula_id": row["formula_id"],
            "name_en": formula.get("name_en", row["formula_id"]),
            "name_zh": formula.get("name_zh", row["formula_id"]),
            "count": row["c"],
            "average_score": round(float(row["s"] or 0), 1),
        })
    # ↓ 取最近 200 条用于症状频次统计。
    recent = db.query("SELECT symptom_ids FROM tcm_consultations WHERE user_id = ? ORDER BY id DESC LIMIT 200",
                      (user_id,))
    # ↓ 症状计数器。
    counter = Counter()
    # ↓ 遍历。
    for row in recent:
        # ↓ try 解析。
        try:
            # ↓ 解析 JSON。
            ids = json.loads(row.get("symptom_ids") or "[]")
        except Exception:
            # ↓ 失败跳过。
            continue
        # ↓ 累加。
        counter.update(ids)
    # ↓ Top 症状。
    top_symptoms = []
    # ↓ 取前 10。
    for symptom_id, count in counter.most_common(10):
        # ↓ 症状简要。
        brief = _symptom_brief(symptom_id)
        # ↓ 追加次数。
        brief["count"] = count
        # ↓ 保存。
        top_symptoms.append(brief)
    # ↓ 返回统计。
    return {
        "total_consultations": total,
        "safe_recommendations": int(safe_sum or 0),
        "blocked_recommendations": int(blocked_sum or 0),
        "blocked_consultations": blocked_consults,
        "average_top_score": round(float(avg_score or 0), 1),
        "by_formula": by_formula,
        "top_symptoms": top_symptoms,
        "model": _model_summary(),
        "knowledge_base": {
            "formulas": len(FORMULAS),
            "herbs": len(HERBS),
            "symptoms": len(SYMPTOMS),
            "tongues": len(TONGUES),
            "pulses": len(PULSES),
            "incompatibility_pairs": len(INCOMPATIBILITIES),
            "antagonism_pairs": len(ANTAGONISMS),
            "pregnancy_cautions": len(PREGNANCY_CAUTIONS),
            "overdose_limits": len(OVERDOSE_LIMITS),
        },
    }


# ============================================================
# 八、路由：症状、推荐、核查
# ============================================================

@bp.get("/symptoms")
@login_required
def list_symptoms():
    """返回症状目录、舌象、脉象与分类，供症状选择器使用。"""
    # ↓ 症状列表。
    symptoms = []
    # ↓ 遍历。
    for symptom_id, item in SYMPTOMS.items():
        # ↓ 简要结构。
        brief = _symptom_brief(symptom_id)
        # ↓ 分类名称。
        category = SYMPTOM_CATEGORIES.get(item.get("category", ""), {})
        # ↓ 追加分类双语名。
        brief["category_en"] = category.get("name_en", "")
        # ↓ 中文分类名。
        brief["category_zh"] = category.get("name_zh", "")
        # ↓ 保存。
        symptoms.append(brief)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "symptoms": symptoms,
        "tongues": [_pattern_brief(tongue_id, "tongue") for tongue_id in TONGUES],
        "pulses": [_pattern_brief(pulse_id, "pulse") for pulse_id in PULSES],
        "categories": _SYMPTOMS_DOC.get("categories", []),
        "counts": {
            "symptoms": len(SYMPTOMS),
            "tongues": len(TONGUES),
            "pulses": len(PULSES),
            "formulas": len(FORMULAS),
            "herbs": len(HERBS),
        },
        "disclaimer": DISCLAIMER,
    })


@bp.post("/recommend")
@login_required
def recommend():
    """根据症状、自由文本、舌象、脉象与妊娠状态生成安全方案。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 症状参数：支持列表或逗号分隔字符串。
    raw_symptoms = data.get("symptoms", [])
    # ↓ 字符串转列表。
    if isinstance(raw_symptoms, str):
        # ↓ 逗号切分。
        raw_symptoms = [part.strip() for part in raw_symptoms.split(",") if part.strip()]
    # ↓ 只保留合法症状 ID。
    symptom_ids = [str(item) for item in raw_symptoms if str(item) in SYMPTOMS]
    # ↓ 自由文本。
    free_text = str(data.get("free_text", "") or "").strip()[:2000]
    # ↓ 舌象。
    tongue = str(data.get("tongue", "") or "").strip()
    # ↓ 脉象。
    pulse = str(data.get("pulse", "") or "").strip()
    # ↓ 妊娠状态。
    pregnant = bool(data.get("pregnant", False))
    # ↓ 生成推荐。
    payload = _recommend_payload(symptom_ids, free_text, tongue, pulse, pregnant)
    # ↓ 没有任何有效输入。
    if payload is None:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty_query",
                        "message": "Please select at least one symptom, tongue, pulse or describe your symptoms."}), 400
    # ↓ 保存会诊记录。
    try:
        # ↓ 取安全方案。
        plan = payload.get("safe_plan") or {}
        # ↓ 最高分。
        top_score = float(plan.get("score", 0) or 0)
        # ↓ 写入数据库。
        consultation_id = db.execute(
            "INSERT INTO tcm_consultations(user_id, symptom_ids, free_text, tongue, pulse, pregnant, top_formula, top_score, safe_count, blocked_count, results_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                g.user["id"],
                json.dumps([item["id"] for item in payload["query"]["symptoms"]], ensure_ascii=False),
                free_text,
                payload["query"].get("tongue", {}).get("id", "") if payload["query"].get("tongue") else "",
                payload["query"].get("pulse", {}).get("id", "") if payload["query"].get("pulse") else "",
                1 if pregnant else 0,
                plan.get("id", ""),
                top_score,
                int(payload.get("safe_total", 0)),
                int(payload.get("blocked_total", 0)),
                json.dumps(payload, ensure_ascii=False),
                db.now_iso(),
            ),
        )
    except Exception:
        # ↓ 保存失败不阻断推荐，但把 ID 置零，前端仍能展示结果。
        consultation_id = 0
    # ↓ 审计。
    db.write_audit("tcm.recommend",
                   f"consultation={consultation_id} symptoms={len(symptom_ids)} pregnant={int(pregnant)}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "consultation_id": consultation_id,
        "created_at": db.now_iso(),
        **payload,
    })


@bp.post("/check")
@login_required
def check_combination():
    """手工药材组合安全核查：用于安全核查页与自定义配伍检查。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 药材参数：列表或逗号分隔字符串。
    raw_herbs = data.get("herbs", [])
    # ↓ 字符串转列表。
    if isinstance(raw_herbs, str):
        # ↓ 逗号切分。
        raw_herbs = [part.strip() for part in raw_herbs.split(",") if part.strip()]
    # ↓ 合法药材。
    herb_ids = [str(item) for item in raw_herbs if str(item) in HERBS]
    # ↓ 去重。
    herb_ids = list(dict.fromkeys(herb_ids))
    # ↓ 剂量对象。
    raw_doses = data.get("doses", {}) if isinstance(data.get("doses", {}), dict) else {}
    # ↓ 只保留合法药材的剂量。
    doses = {herb_id: raw_doses.get(herb_id, 0) for herb_id in herb_ids}
    # ↓ 妊娠状态。
    pregnant = bool(data.get("pregnant", False))
    # ↓ 至少选择一味药。
    if not herb_ids:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "no_herbs", "message": "Please choose at least one herb to check."}), 400
    # ↓ 执行规则引擎。
    safety = _check_combination(herb_ids, doses, pregnant, "manual")
    # ↓ 审计。
    db.write_audit("tcm.check",
                   f"herbs={','.join(herb_ids)[:120]} pregnant={int(pregnant)} violations={safety['violation_count']}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "pregnant": bool(pregnant),
        "herbs": safety["checked_herbs"],
        "doses": {herb_id: doses.get(herb_id, 0) for herb_id in herb_ids},
        "safe": safety["safe"],
        "blocked": safety["blocked"],
        "violation_count": safety["violation_count"],
        "violations": safety["violations"],
        "overdose_herbs": safety["overdose_herbs"],
        "trace": safety["trace"],
        "disclaimer": DISCLAIMER,
    })


# ============================================================
# 九、路由：方剂、药材与规则浏览
# ============================================================

@bp.get("/formulas")
@login_required
def list_formulas():
    """列出方剂库，支持关键词与分类过滤。"""
    # ↓ 搜索词。
    keyword = str(request.args.get("q", "") or "").strip().lower()
    # ↓ 分类过滤。
    category = str(request.args.get("category", "") or "").strip()
    # ↓ 结果。
    items = []
    # ↓ 遍历方剂。
    for formula in FORMULAS.values():
        # ↓ 分类过滤。
        if category and formula.get("category") != category:
            # ↓ 跳过。
            continue
        # ↓ 搜索匹配：中英文名、拼音、主治、关键词。
        haystack = " ".join([
            formula.get("name_en", ""),
            formula.get("name_zh", ""),
            formula.get("pinyin", ""),
            formula.get("indications_en", ""),
            formula.get("indications_zh", ""),
            " ".join(formula.get("keywords", [])),
        ]).lower()
        # ↓ 不匹配则跳过。
        if keyword and keyword not in haystack:
            # ↓ 跳过。
            continue
        # ↓ 摘要。
        items.append(_formula_summary(formula))
    # ↓ 按名称排序。
    items.sort(key=lambda item: item.get("name_en", ""))
    # ↓ 分类列表。
    categories = sorted({formula.get("category", "") for formula in FORMULAS.values() if formula.get("category")})
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items), "categories": categories})


@bp.get("/formulas/<formula_id>")
@login_required
def get_formula(formula_id: str):
    """返回单首方剂的完整详情与安全核查。"""
    # ↓ 妊娠参数。
    pregnant = request.args.get("pregnant") in ("1", "true", "yes")
    # ↓ 生成详情。
    detail = _formula_detail(formula_id, pregnant)
    # ↓ 不存在。
    if not detail:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Formula not found."}), 404
    # ↓ 审计（只记录方剂 ID，不记录用户隐私）。
    db.write_audit("tcm.formula_view", formula_id)
    # ↓ 返回。
    return jsonify({"ok": True, "formula": detail, "disclaimer": DISCLAIMER})


@bp.get("/herbs")
@login_required
def list_herbs():
    """列出药材库，支持关键词与功效分类过滤。"""
    # ↓ 搜索词。
    keyword = str(request.args.get("q", "") or "").strip().lower()
    # ↓ 分类过滤。
    group = str(request.args.get("group", "") or "").strip()
    # ↓ 结果。
    items = []
    # ↓ 遍历。
    for herb_id, herb in HERBS.items():
        # ↓ 分类过滤。
        if group and herb.get("group") != group:
            # ↓ 跳过。
            continue
        # ↓ 搜索匹配。
        haystack = " ".join([
            herb.get("name_en", ""),
            herb.get("name_zh", ""),
            herb.get("pinyin", ""),
            herb.get("functions_en", ""),
            herb.get("functions_zh", ""),
            " ".join(herb.get("aliases", [])),
        ]).lower()
        # ↓ 不匹配则跳过。
        if keyword and keyword not in haystack:
            # ↓ 跳过。
            continue
        # ↓ 简要。
        brief = _herb_brief(herb_id)
        # ↓ 附加功效描述与别名。
        brief["functions_en"] = herb.get("functions_en", "")
        # ↓ 中文功效。
        brief["functions_zh"] = herb.get("functions_zh", "")
        # ↓ 别名。
        brief["aliases"] = herb.get("aliases", [])
        # ↓ 保存。
        items.append(brief)
    # ↓ 按名称排序。
    items.sort(key=lambda item: item.get("name_en", ""))
    # ↓ 分类列表。
    groups = sorted({herb.get("group", "") for herb in HERBS.values() if herb.get("group")})
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items), "groups": groups})


@bp.get("/herbs/<herb_id>")
@login_required
def get_herb(herb_id: str):
    """返回单味药材的详情、含该药的方剂与相关禁忌。"""
    # ↓ 药材。
    herb = HERBS.get(herb_id)
    # ↓ 不存在。
    if not herb:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Herb not found."}), 404
    # ↓ 含该药的方剂。
    related_formulas = []
    # ↓ 遍历方剂。
    for formula in FORMULAS.values():
        # ↓ 药材 ID 集合。
        herb_ids = {ingredient.get("herb_id") for ingredient in formula.get("ingredients", [])}
        # ↓ 包含则加入。
        if herb_id in herb_ids:
            # ↓ 摘要。
            related_formulas.append(_formula_summary(formula))
    # ↓ 相关禁忌：十八反、十九畏中涉及该药的条目。
    conflicts = []
    # ↓ 十八反。
    for item in INCOMPATIBILITIES:
        # ↓ 涉及该药。
        if herb_id in (item.get("a"), item.get("b")):
            # ↓ 追加。
            conflicts.append({
                "type": "incompatibility",
                "rule_id": item.get("id", ""),
                "other_herb": item.get("b") if item.get("a") == herb_id else item.get("a"),
                "other_name_en": HERBS.get(item.get("b") if item.get("a") == herb_id else item.get("a"), {}).get(
                    "name_en", ""),
                "other_name_zh": HERBS.get(item.get("b") if item.get("a") == herb_id else item.get("a"), {}).get(
                    "name_zh", ""),
                "note_en": item.get("note_en", ""),
                "note_zh": item.get("note_zh", ""),
            })
    # ↓ 十九畏。
    for item in ANTAGONISMS:
        # ↓ 涉及该药。
        if herb_id in (item.get("a"), item.get("b")):
            # ↓ 追加。
            conflicts.append({
                "type": "antagonism",
                "rule_id": item.get("id", ""),
                "other_herb": item.get("b") if item.get("a") == herb_id else item.get("a"),
                "other_name_en": HERBS.get(item.get("b") if item.get("a") == herb_id else item.get("a"), {}).get(
                    "name_en", ""),
                "other_name_zh": HERBS.get(item.get("b") if item.get("a") == herb_id else item.get("a"), {}).get(
                    "name_zh", ""),
                "note_en": item.get("note_en", ""),
                "note_zh": item.get("note_zh", ""),
            })
    # ↓ 妊娠规则。
    pregnancy = PREGNANCY_MAP.get(herb_id)
    # ↓ 超量参考。
    limit = _dose_limit(herb_id)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "herb": {
            **_herb_brief(herb_id),
            "functions_en": herb.get("functions_en", ""),
            "functions_zh": herb.get("functions_zh", ""),
            "aliases": herb.get("aliases", []),
            "reference_max_g": limit,
            "pregnancy_rule": pregnancy,
        },
        "formulas": related_formulas,
        "conflicts": conflicts,
        "disclaimer": DISCLAIMER,
    })


@bp.get("/rules")
@login_required
def list_rules():
    """返回全部配伍禁忌、妊娠与剂量规则的展开形式，供安全核查页展示。"""
    # ↓ 十八反展开。
    incompatibilities = []
    # ↓ 遍历。
    for item in INCOMPATIBILITIES:
        # ↓ 追加双语名称。
        incompatibilities.append({
            **item,
            "a_name_en": HERBS.get(item.get("a"), {}).get("name_en", ""),
            "a_name_zh": HERBS.get(item.get("a"), {}).get("name_zh", ""),
            "b_name_en": HERBS.get(item.get("b"), {}).get("name_en", ""),
            "b_name_zh": HERBS.get(item.get("b"), {}).get("name_zh", ""),
        })
    # ↓ 十九畏展开。
    antagonisms = []
    # ↓ 遍历。
    for item in ANTAGONISMS:
        # ↓ 追加双语名称。
        antagonisms.append({
            **item,
            "a_name_en": HERBS.get(item.get("a"), {}).get("name_en", ""),
            "a_name_zh": HERBS.get(item.get("a"), {}).get("name_zh", ""),
            "b_name_en": HERBS.get(item.get("b"), {}).get("name_en", ""),
            "b_name_zh": HERBS.get(item.get("b"), {}).get("name_zh", ""),
        })
    # ↓ 妊娠规则展开。
    pregnancy = []
    # ↓ 遍历。
    for item in PREGNANCY_CAUTIONS:
        # ↓ 追加药材名称。
        pregnancy.append({
            **item,
            "herb_name_en": HERBS.get(item.get("herb"), {}).get("name_en", ""),
            "herb_name_zh": HERBS.get(item.get("herb"), {}).get("name_zh", ""),
        })
    # ↓ 剂量规则展开。
    overdose = []
    # ↓ 遍历。
    for item in OVERDOSE_LIMITS:
        # ↓ 追加药材名称。
        overdose.append({
            **item,
            "herb_name_en": HERBS.get(item.get("herb"), {}).get("name_en", ""),
            "herb_name_zh": HERBS.get(item.get("herb"), {}).get("name_zh", ""),
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "meta": _RULES_DOC.get("meta", {}),
        "incompatibilities": incompatibilities,
        "antagonisms": antagonisms,
        "pregnancy_cautions": pregnancy,
        "overdose_limits": overdose,
        "counts": {
            "incompatibilities": len(incompatibilities),
            "antagonisms": len(antagonisms),
            "pregnancy_cautions": len(pregnancy),
            "overdose_limits": len(overdose),
        },
    })


# ============================================================
# 十、路由：知识图谱
# ============================================================

@bp.get("/graph")
@login_required
def graph():
    """返回知识图谱：支持全图、视角过滤与焦点子图。"""
    # ↓ 焦点参数。
    focus = str(request.args.get("focus", "") or "").strip()
    # ↓ 深度参数：限制在 1-3，避免一次返回整张图。
    try:
        # ↓ 读取。
        depth = int(request.args.get("depth", "1") or 1)
    except ValueError:
        # ↓ 非法值用 1。
        depth = 1
    # ↓ 夹取范围。
    depth = max(1, min(3, depth))
    # ↓ 视角参数。
    scope = str(request.args.get("scope", "") or "").strip()
    # ↓ 解析焦点。
    focus_id = _resolve_focus(focus)
    # ↓ 有焦点则取子图。
    if focus_id:
        # ↓ 子图。
        nodes, edges = _subgraph(focus_id, depth)
        # ↓ 返回。
        return jsonify({"ok": True, **_graph_response(nodes, edges, "focus", focus_id, depth)})
    # ↓ 无焦点则按视角过滤。
    nodes, edges = _scope_graph(scope)
    # ↓ 返回。
    return jsonify({"ok": True, **_graph_response(nodes, edges, scope or "full", "", 0)})


# ============================================================
# 十一、路由：历史、统计、模型
# ============================================================

@bp.get("/history")
@login_required
def history():
    """列出当前用户的会诊历史；管理员可加 all=1 查看全部。"""
    # ↓ 管理员且请求全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部用户最近 100 条。
        rows = db.query("SELECT * FROM tcm_consultations ORDER BY id DESC LIMIT 100")
    else:
        # ↓ 当前用户最近 100 条。
        rows = db.query("SELECT * FROM tcm_consultations WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 列表不返回完整结果，减小响应。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 记录。
        item = {
            "id": row["id"],
            "created_at": row["created_at"],
            "top_formula": row["top_formula"],
            "top_formula_name_en": FORMULAS.get(row["top_formula"], {}).get("name_en", ""),
            "top_formula_name_zh": FORMULAS.get(row["top_formula"], {}).get("name_zh", ""),
            "top_score": row["top_score"],
            "safe_count": row["safe_count"],
            "blocked_count": row["blocked_count"],
            "pregnant": bool(row["pregnant"]),
        }
        # ↓ 保存。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/history/<int:consultation_id>")
@login_required
def history_detail(consultation_id: int):
    """返回单次会诊的完整推荐结果。"""
    # ↓ 校验归属。
    row = _owned_consultation(consultation_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Consultation not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "consultation": _consultation_payload(row, with_results=True)})


@bp.delete("/history/<int:consultation_id>")
@login_required
def delete_history(consultation_id: int):
    """删除单次会诊记录。"""
    # ↓ 校验归属。
    row = _owned_consultation(consultation_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Consultation not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM tcm_consultations WHERE id = ?", (consultation_id,))
    # ↓ 审计。
    db.write_audit("tcm.history_delete", f"consultation={consultation_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的使用统计、知识库规模与模型指标。"""
    # ↓ 计算。
    payload = _personal_stats(g.user["id"])
    # ↓ 返回。
    return jsonify({"ok": True, **payload})


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片与完整评估指标，便于报告与答辩展示。"""
    # ↓ 模型缺失。
    if not MODEL:
        # ↓ 返回降级信息。
        return jsonify(
            {"ok": True, "model": _model_summary(), "metrics": {}, "training": {}, "labels": list(FORMULAS.keys()),
             "features": []})
    # ↓ 返回完整模型信息。
    return jsonify({
        "ok": True,
        "model": _model_summary(),
        "metrics": MODEL.get("metrics", {}),
        "training": MODEL.get("training", {}),
        "labels": MODEL.get("labels", []),
        "label_names": {formula_id: FORMULAS.get(formula_id, {}).get("name_en", formula_id) for formula_id in
                        MODEL.get("labels", [])},
        "features": MODEL.get("features", []),
        "feature_count": MODEL.get("feature_count", len(MODEL.get("features", []))),
        "signature_features": MODEL.get("signature_features", {}),
        "rule_documentation": MODEL.get("rule_documentation", {}),
        "created_at": MODEL.get("created_at", ""),
    })


@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理端总览：全体用户使用情况、方剂库安全状态与最近会诊。"""
    # ↓ 总会诊数。
    total = db.query("SELECT COUNT(*) AS c FROM tcm_consultations", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM tcm_consultations", one=True)["c"]
    # ↓ 安全候选总数。
    safe_sum = db.query("SELECT COALESCE(SUM(safe_count),0) AS c FROM tcm_consultations", one=True)["c"]
    # ↓ 阻断候选总数。
    blocked_sum = db.query("SELECT COALESCE(SUM(blocked_count),0) AS c FROM tcm_consultations", one=True)["c"]
    # ↓ 按方剂统计。
    by_formula_rows = db.query(
        "SELECT top_formula, COUNT(*) AS c, AVG(top_score) AS s FROM tcm_consultations WHERE top_formula != '' GROUP BY top_formula ORDER BY c DESC LIMIT 10"
    )
    # ↓ 组装。
    by_formula = []
    # ↓ 遍历。
    for row in by_formula_rows:
        # ↓ 方剂。
        formula = FORMULAS.get(row["top_formula"], {})
        # ↓ 追加。
        by_formula.append({
            "formula_id": row["top_formula"],
            "name_en": formula.get("name_en", row["top_formula"]),
            "name_zh": formula.get("name_zh", row["top_formula"]),
            "count": row["c"],
            "average_score": round(float(row["s"] or 0), 1),
        })
    # ↓ 最近会诊。
    recent = db.query(
        "SELECT s.id, s.top_formula, s.top_score, s.safe_count, s.blocked_count, s.created_at, u.username FROM tcm_consultations s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 20"
    )
    # ↓ 方剂库安全状态。
    formula_library = []
    # ↓ 遍历方剂。
    for formula in FORMULAS.values():
        # ↓ 摘要。
        summary = _formula_summary(formula)
        # ↓ 非妊娠状态下的安全核查。
        doses = _formula_doses(formula)
        # ↓ 核查。
        safety = _check_combination(list(doses.keys()), doses, False, formula.get("id", ""))
        # ↓ 追加状态。
        summary["status"] = "blocked" if safety.get("blocked") else "safe"
        # ↓ 违规数。
        summary["violation_count"] = safety.get("violation_count", 0)
        # ↓ 保存。
        formula_library.append(summary)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total_consultations": total,
        "active_users": users,
        "safe_recommendations": int(safe_sum or 0),
        "blocked_recommendations": int(blocked_sum or 0),
        "by_formula": by_formula,
        "recent": recent,
        "formula_library": formula_library,
        "knowledge_base": {
            "formulas": len(FORMULAS),
            "herbs": len(HERBS),
            "symptoms": len(SYMPTOMS),
            "tongues": len(TONGUES),
            "pulses": len(PULSES),
            "incompatibility_pairs": len(INCOMPATIBILITIES),
            "antagonism_pairs": len(ANTAGONISMS),
            "pregnancy_cautions": len(PREGNANCY_CAUTIONS),
            "overdose_limits": len(OVERDOSE_LIMITS),
        },
        "model": _model_summary(),
    })


# ============================================================
# 十二、蓝图注册
# ============================================================

def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
