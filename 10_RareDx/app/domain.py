# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释与中英文病历文本需要 UTF-8。
"""
domain.py —— RareDx 罕见病辅助鉴别诊断的业务后端。

整体流程（一次 /analyze 请求）：
1. 读取医生选择的 HPO 风格症状、年龄、性别与自由文本；
2. 用同义词表从自由文本中补充症状（可解释、可关闭）；
3. 在症状-疾病知识库上做朴素贝叶斯后验排序（对数空间，避免下溢）；
4. 用训练好的多项式逻辑回归排序器给出第二个概率，并按验证集选出的权重融合；
5. 对前几名候选建立小型贝叶斯网络，做精确枚举推理作为交叉验证；
6. 用 EM/GMM 表型聚类判断病例落在哪种表型模式，并给出同簇疾病；
7. 用 TF-IDF + LSA 语义空间检索最相似的合成病例；
8. 用谓词逻辑（Horn 规则 + 前向推理）生成支持/反对证据与红旗提示；
9. 保存会话、写审计日志、返回完整不确定性说明。

安全边界：所有输出都是“决策支持”，不是诊断；接口始终返回 disclaimer 字段。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期的类型求值开销。

import json  # ↑ 读取种子 JSON 与会话分析结果。
import math  # ↑ 对数概率、熵、高斯对数密度。
import os  # ↑ 拼接资源路径。
import re  # ↑ 文本清洗与姓名/症状匹配。
import logging  # ↑ 模型缺失时记录警告，而不是让应用崩溃。
from collections import Counter  # ↑ 统计自由文本词频，用于 LSA 向量化。

import numpy as np  # ↑ 概率、矩阵投影与聚类推理。

from flask import Blueprint, Response, g, jsonify, request  # ↑ Flask 路由、原始响应与请求对象。

from . import config, db, llm  # ↑ 资源路径、数据库、离线检索模型。
from .auth import login_required  # ↑ 业务接口统一要求登录。
from .core import logic, nlp  # ↑ 谓词逻辑/贝叶斯网络与分词工具。

# ↓ 业务蓝图：与平台接口隔离，前端统一调用 /api/domain/raredx/...
bp = Blueprint("rare_dx", __name__, url_prefix="/api/domain/raredx")

# ↓ 模块级日志器：模型缺失、语料为空等情况写入日志供排查。
logger = logging.getLogger("raredx")

# ↓ 统一的免责声明：所有响应都带上，避免前端遗漏。
DISCLAIMER = {
    "en": "RareDx is a teaching decision-support prototype. Ranked hypotheses are not a diagnosis and must never replace clinical judgement, confirmatory testing, or specialist consultation.",
    "zh": "RareDx 是教学用决策支持原型。排序假设不是诊断，绝不能替代临床判断、确诊试验或专科会诊。",
}


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或格式错误时返回默认值。"""
    # ↓ try 包裹整个读取与解析过程。
    try:
        # ↓ UTF-8 读取，保证中文疾病名不乱码。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            return json.load(fh)
    except Exception as exc:
        # ↓ 记录警告，便于发现“模型没打包进去”这类问题。
        logger.warning("Cannot load %s: %s", path, exc)
        # ↓ 返回默认值。
        return default


# ------------------------------ 知识库加载 ------------------------------

# ↓ 症状本体：114 个 HPO 风格术语，按类别组织。
SYMPTOM_DOC = _load_json(os.path.join(config.SEED_DIR, "symptoms.json"), {"categories": [], "symptoms": []})
# ↓ 疾病知识库：30 个罕见病，含基因、遗传方式、患病率与症状频率。
DISEASE_DOC = _load_json(os.path.join(config.SEED_DIR, "rare_diseases.json"), {"diseases": []})
# ↓ 合成病例：20 例，用于 LSA 相似病例检索。
CASE_DOC = _load_json(os.path.join(config.SEED_DIR, "cases.json"), {"cases": []})
# ↓ 谓词逻辑规则：42 条支持/冲突/红旗规则。
RULE_DOC = _load_json(os.path.join(config.SEED_DIR, "rules.json"), {"rules": []})

# ↓ 症状列表。
SYMPTOMS = SYMPTOM_DOC.get("symptoms", [])
# ↓ 症状类别（含中英文名）。
CATEGORIES = SYMPTOM_DOC.get("categories", [])
# ↓ id -> 症状对象。
SYMPTOM_BY_ID = {s["id"]: s for s in SYMPTOMS}
# ↓ key -> 症状对象：便于规则与病例使用稳定的语义键。
SYMPTOM_BY_KEY = {s["key"]: s for s in SYMPTOMS}
# ↓ 疾病列表。
DISEASES = DISEASE_DOC.get("diseases", [])
# ↓ id -> 疾病对象。
DISEASE_BY_ID = {d["id"]: d for d in DISEASES}
# ↓ 病例列表。
CASES = CASE_DOC.get("cases", [])
# ↓ id -> 病例对象。
CASE_BY_ID = {c["id"]: c for c in CASES}
# ↓ 规则列表。
RULES = RULE_DOC.get("rules", [])
# ↓ id -> 规则对象。
RULE_BY_ID = {r["id"]: r for r in RULES}

# ↓ 频率标签的中英文显示名。
FREQ_LABEL = {
    "very_common": {"en": "very common", "zh": "很常见"},
    "common": {"en": "common", "zh": "常见"},
    "occasional": {"en": "occasional", "zh": "偶见"},
    "rare": {"en": "rare", "zh": "罕见"},
}


def _fallback_model() -> dict:
    """当训练好的模型文件缺失时，直接用种子数据构造可用的贝叶斯表。

    这样 EXE 即使漏打包 models/ 也不会白屏，只是失去逻辑回归排序与聚类解释。
    """
    # ↓ 疾病先验权重。
    weights = {d["id"]: float(d.get("prior_weight", 1.0)) for d in DISEASES}
    # ↓ 归一化。
    total = sum(weights.values()) or 1.0
    # ↓ 先验。
    priors = {did: w / total for did, w in weights.items()}
    # ↓ CPT。
    cpt = {}
    # ↓ 逐疾病。
    for disease in DISEASES:
        # ↓ 该疾病的行。
        row = {}
        # ↓ 逐症状。
        for entry in disease["symptoms"]:
            # ↓ 显式概率优先。
            row[entry["id"]] = max(0.01, min(0.99, float(entry.get("p", 0.35))))
        # ↓ 保存。
        cpt[disease["id"]] = row
    # ↓ 背景概率。
    background = {}
    # ↓ 逐症状。
    for symptom in SYMPTOMS:
        # ↓ 先验加权平均。
        background[symptom["id"]] = max(0.02, sum(priors[did] * cpt[did].get(symptom["id"], 0.01) for did in cpt))
    # ↓ 返回最小可用模型。
    return {
        "symptoms": [{"id": s["id"], "key": s["key"], "name_en": s["name_en"], "name_zh": s["name_zh"],
                      "category": s["category"]} for s in SYMPTOMS],
        "diseases": [{"id": d["id"], "name_en": d["name_en"], "name_zh": d["name_zh"], "gene": d["gene"],
                      "inheritance": d["inheritance"], "prevalence": d["prevalence"], "onset": d["onset"],
                      "prior": priors[d["id"]], "cpt": cpt[d["id"]]} for d in DISEASES],
        "background": background,
        "clusters": {},
        "lsa": {},
        "ranker": {},
        "metrics": {},
        "knowledge_base": {"symptoms": len(SYMPTOMS), "diseases": len(DISEASES), "cases": len(CASES),
                           "rules": len(RULES), "corpus_documents": 0},
    }


# ↓ 训练产物：缺失时自动降级。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "raredx_model.json"), {})
# ↓ 如果没有模型文件，构造降级模型。
if not MODEL:
    # ↓ 记录警告。
    logger.warning("raredx_model.json missing; falling back to seed-derived Bayesian tables.")
    # ↓ 降级。
    MODEL = _fallback_model()

# ↓ 模型中的症状顺序：特征向量的列顺序必须与训练时完全一致。
MODEL_SYMPTOMS = MODEL.get("symptoms", [])
# ↓ 模型症状 id 顺序。
MODEL_SYMPTOM_IDS = [s["id"] for s in MODEL_SYMPTOMS]
# ↓ 模型症状 id -> 列下标。
MODEL_SYMPTOM_INDEX = {sid: i for i, sid in enumerate(MODEL_SYMPTOM_IDS)}
# ↓ 模型疾病列表。
MODEL_DISEASES = MODEL.get("diseases", [])
# ↓ 模型疾病 id 顺序。
MODEL_DISEASE_IDS = [d["id"] for d in MODEL_DISEASES]
# ↓ 模型疾病 id -> 下标。
MODEL_DISEASE_INDEX = {did: i for i, did in enumerate(MODEL_DISEASE_IDS)}
# ↓ 模型疾病 id -> 对象。
MODEL_DISEASE_BY_ID = {d["id"]: d for d in MODEL_DISEASES}
# ↓ 先验向量。
PRIORS = np.array([float(d.get("prior", 1.0 / max(1, len(MODEL_DISEASES)))) for d in MODEL_DISEASES], dtype=np.float64)
# ↓ 背景概率向量。
BACKGROUND = np.array([float(MODEL.get("background", {}).get(sid, 0.05)) for sid in MODEL_SYMPTOM_IDS],
                      dtype=np.float64)
# ↓ CPT 矩阵：行=疾病，列=症状，缺失组合用 0.01 兜底。
CPT = np.array([[float(d.get("cpt", {}).get(sid, 0.01)) for sid in MODEL_SYMPTOM_IDS] for d in MODEL_DISEASES],
               dtype=np.float64)
# ↓ 防止维度为空时全零。
if CPT.size == 0:
    # ↓ 极小矩阵，避免后续广播错误。
    CPT = np.full((1, max(1, len(MODEL_SYMPTOM_IDS))), 0.01)
# ↓ 数值下限。
CPT = np.clip(CPT, 1e-6, 1.0)
# ↓ 背景下限。
BACKGROUND = np.clip(BACKGROUND, 1e-4, 1.0)
# ↓ 先验归一化，防止模型文件被手改后不合法。
PRIORS = PRIORS / max(PRIORS.sum(), 1e-12)

# ↓ 表型聚类参数。
CLUSTER_INFO = MODEL.get("clusters", {}) or {}
# ↓ 聚类权重。
CLUSTER_WEIGHTS = np.array(CLUSTER_INFO.get("weights", []), dtype=np.float64)
# ↓ 聚类均值（PCA 空间）。
CLUSTER_MEANS = np.array(CLUSTER_INFO.get("means", []), dtype=np.float64)
# ↓ 聚类方差（PCA 空间）。
CLUSTER_VARS = np.array(CLUSTER_INFO.get("vars", []), dtype=np.float64)
# ↓ 聚类画像。
CLUSTER_PROFILES = CLUSTER_INFO.get("profiles", [])
# ↓ 疾病硬分配。
CLUSTER_ASSIGNMENT = CLUSTER_INFO.get("assignment", {})
# ↓ 疾病二维坐标。
CLUSTER_COORDS = CLUSTER_INFO.get("coords", {})
# ↓ 聚类用 PCA 均值。
CLUSTER_PCA_MEAN = np.array(CLUSTER_INFO.get("pca_mean", []), dtype=np.float64)
# ↓ 聚类用 PCA 投影矩阵。
CLUSTER_PCA_COMPONENTS = np.array(CLUSTER_INFO.get("pca_components", []), dtype=np.float64)

# ↓ LSA 参数。
LSA_INFO = MODEL.get("lsa", {}) or {}
# ↓ 词表。
LSA_VOCAB = LSA_INFO.get("vocab", {}) or {}
# ↓ IDF 向量。
LSA_IDF = np.array(LSA_INFO.get("idf", []), dtype=np.float64)
# ↓ LSA 均值。
LSA_MEAN = np.array(LSA_INFO.get("mean", []), dtype=np.float64)
# ↓ LSA 投影矩阵。
LSA_COMPONENTS = np.array(LSA_INFO.get("components", []), dtype=np.float64)
# ↓ 病例语义向量。
LSA_CASE_VECTORS = {cid: np.array(vec, dtype=np.float64) for cid, vec in
                    (LSA_INFO.get("case_vectors", {}) or {}).items()}

# ↓ 排序器参数。
RANKER_INFO = MODEL.get("ranker", {}) or {}
# ↓ 逻辑回归权重矩阵。
RANKER_W = np.array(RANKER_INFO.get("W", []), dtype=np.float64)
# ↓ 逻辑回归偏置。
RANKER_B = np.array(RANKER_INFO.get("b", []), dtype=np.float64)
# ↓ 排序器类别顺序。
RANKER_CLASSES = [str(c) for c in RANKER_INFO.get("classes", [])]
# ↓ 贝叶斯融合权重。
BLEND_BAYES = float(RANKER_INFO.get("blend_weight_bayes", 0.6))
# ↓ 排序器融合权重。
BLEND_RANKER = float(RANKER_INFO.get("blend_weight_ranker", 1.0 - BLEND_BAYES))

# ↓ 模型指标副本，供 /model 与 /stats 使用。
METRICS = MODEL.get("metrics", {}) or {}

# ↓ 离线检索模型：加载疾病语料，用于给最高假设补充知识片段。
BRAIN = llm.get_engine("rare_dx", ["corpus.json"])

# ↓ 预先解析规则的谓词逻辑结构，避免每次请求重复解析 JSON。
PARSED_RULES = []


def _parse_term(value):
    """把 JSON 中以 ? 开头的字符串转成逻辑变量，其余保持常量。"""
    # ↓ 字符串且以 ? 开头时构造 Var。
    if isinstance(value, str) and value.startswith("?"):
        return logic.Var(value)
    # ↓ 其它值原样返回。
    return value


# ↓ 逐规则。
for _rule in RULES:
    # ↓ 前提原子：参数需要转换成 Var，否则合一（unify）会把 ?p 当成常量。
    _premises = [logic.Atom(p["pred"], tuple(_parse_term(arg) for arg in p["args"])) for p in _rule.get("premises", [])]
    # ↓ 结论原子。
    _conclusion = logic.Atom(_rule["conclusion"]["pred"],
                             tuple(_parse_term(arg) for arg in _rule["conclusion"]["args"]))
    # ↓ 保存下标、规则对象、前提、结论。
    PARSED_RULES.append((_rule["id"], _rule, _premises, _conclusion))


# ------------------------------ 基础工具 ------------------------------

def _symptom_payload(symptom: dict) -> dict:
    """把症状对象转成前端需要的轻量结构。"""
    # ↓ 返回 id、键、名称、类别与同义词。
    return {
        "id": symptom["id"],
        "key": symptom["key"],
        "name_en": symptom["name_en"],
        "name_zh": symptom["name_zh"],
        "category": symptom["category"],
        "category_en": symptom.get("category_en", symptom["category"]),
        "category_zh": symptom.get("category_zh", symptom["category"]),
        "synonyms": symptom.get("synonyms", []),
    }


def _disease_payload(disease: dict) -> dict:
    """把疾病对象转成前端需要的轻量结构。"""
    # ↓ 返回核心字段。
    return {
        "id": disease["id"],
        "key": disease.get("key", ""),
        "name_en": disease["name_en"],
        "name_zh": disease["name_zh"],
        "gene": disease.get("gene", ""),
        "inheritance": disease.get("inheritance", ""),
        "prevalence": disease.get("prevalence", ""),
        "onset": disease.get("onset", ""),
        "symptom_count": len(disease.get("symptoms", [])),
    }


def _freq_key(p: float) -> str:
    """把条件概率映射回频率标签，供界面显示。"""
    # ↓ 很常见。
    if p >= 0.80:
        return "very_common"
    # ↓ 常见。
    if p >= 0.55:
        return "common"
    # ↓ 偶见。
    if p >= 0.30:
        return "occasional"
    # ↓ 罕见。
    return "rare"


def _extract_text_symptoms(text: str) -> list[str]:
    """从自由文本中匹配症状同义词，返回症状 id 列表。

    匹配规则：英文名/同义词长度 >=4 才做子串匹配，中文名直接匹配；
    这样可避免 "pain" 这类太短的词造成大量误报。
    """
    # ↓ 空文本直接返回。
    if not text:
        return []
    # ↓ 转小写，统一英文匹配。
    low = text.lower()
    # ↓ 命中列表。
    found = []
    # ↓ 逐症状。
    for symptom in SYMPTOMS:
        # ↓ 英文候选：病名 + 同义词。
        english = [symptom["name_en"]] + [s for s in symptom.get("synonyms", []) if re.search(r"[a-zA-Z]", s)]
        # ↓ 是否有英文命中。
        hit_en = any(len(c) >= 4 and c.lower() in low for c in english)
        # ↓ 是否有中文命中（中文名 + 中文同义词）。
        hit_zh = symptom["name_zh"] in text or any(
            (len(s) >= 2 and re.search(r"[\u4e00-\u9fa5]", s) and s in text) for s in symptom.get("synonyms", []))
        # ↓ 任一命中则记录。
        if hit_en or hit_zh:
            found.append(symptom["id"])
    # ↓ 去重并限制 8 个，避免自由文本把全部症状都召回。
    return list(dict.fromkeys(found))[:8]


def _feature_vector(selected_ids: list[str]) -> np.ndarray:
    """构造与训练时列顺序一致的二值症状向量。"""
    # ↓ 全零向量。
    vector = np.zeros(len(MODEL_SYMPTOM_IDS), dtype=np.float64)
    # ↓ 逐选中症状。
    for sid in selected_ids:
        # ↓ 查列下标。
        idx = MODEL_SYMPTOM_INDEX.get(sid)
        # ↓ 存在则置 1。
        if idx is not None:
            vector[idx] = 1.0
    # ↓ 返回。
    return vector


def _nb_posterior(selected_ids: list[str]) -> np.ndarray:
    """朴素贝叶斯后验：log P(d) + Σ log P(s|d)，再归一化。"""
    # ↓ 选中症状的列下标。
    cols = [MODEL_SYMPTOM_INDEX[sid] for sid in selected_ids if sid in MODEL_SYMPTOM_INDEX]
    # ↓ 对数先验。
    log_scores = np.log(np.clip(PRIORS, 1e-12, 1.0)).copy()
    # ↓ 若有选中症状，累加对数似然。
    if cols:
        # ↓ 取子矩阵并取对数。
        log_likelihood = np.log(CPT[:, cols])
        # ↓ 按行求和。
        log_scores += log_likelihood.sum(axis=1)
    # ↓ 减去最大值，数值稳定。
    log_scores -= log_scores.max()
    # ↓ 指数。
    exp_scores = np.exp(log_scores)
    # ↓ 归一化。
    return exp_scores / max(float(exp_scores.sum()), 1e-300)


def _ranker_posterior(selected_ids: list[str]) -> np.ndarray | None:
    """逻辑回归排序器概率；模型缺失时返回 None。"""
    # ↓ 参数不完整则跳过。
    if RANKER_W.size == 0 or RANKER_B.size == 0 or not RANKER_CLASSES:
        return None
    # ↓ 特征向量。
    vector = _feature_vector(selected_ids)
    # ↓ 线性得分。
    logits = vector @ RANKER_W + RANKER_B
    # ↓ 减去最大值。
    logits = logits - logits.max()
    # ↓ softmax。
    probs = np.exp(logits)
    # ↓ 归一化。
    probs = probs / max(float(probs.sum()), 1e-300)
    # ↓ 按模型疾病顺序重排（训练类顺序理论上一致，但显式映射更稳）。
    aligned = np.zeros(len(MODEL_DISEASE_IDS), dtype=np.float64)
    # ↓ 逐类别。
    for i, cls in enumerate(RANKER_CLASSES):
        # ↓ 找到疾病下标。
        idx = MODEL_DISEASE_INDEX.get(cls)
        # ↓ 写入。
        if idx is not None:
            aligned[idx] = probs[i]
    # ↓ 重新归一化。
    total = aligned.sum()
    # ↓ 防止全零。
    if total <= 1e-12:
        return None
    # ↓ 返回。
    return aligned / total


def _bayes_network_probability(disease_id: str, selected_ids: list[str]) -> float | None:
    """为单个疾病建立小型贝叶斯网络并做精确枚举推理。

    网络结构：Disease -> 每个已选症状；CPT 中 P(symptom|disease) 来自训练表，
    P(symptom|¬disease) 用背景概率近似。返回 P(Disease=True | 所有症状=True)。
    """
    # ↓ 找不到疾病则返回 None。
    if disease_id not in MODEL_DISEASE_INDEX:
        return None
    # ↓ 疾病下标。
    row = MODEL_DISEASE_INDEX[disease_id]
    # ↓ 先验。
    prior = float(np.clip(PRIORS[row], 1e-6, 1.0 - 1e-6))
    # ↓ 创建网络。
    bn = logic.BayesianNetwork()
    # ↓ 根节点。
    bn.add_node("Disease", [], {(): prior})
    # ↓ 证据字典。
    evidence = {}
    # ↓ 逐选中症状。
    for sid in selected_ids:
        # ↓ 症状下标。
        col = MODEL_SYMPTOM_INDEX.get(sid)
        # ↓ 不存在则跳过。
        if col is None:
            continue
        # ↓ P(s|d)。
        p_true = float(np.clip(CPT[row, col], 1e-4, 1.0 - 1e-4))
        # ↓ P(s|¬d) 的背景近似。
        p_bg = float(np.clip(BACKGROUND[col], 1e-4, 0.95))
        # ↓ 子节点名不能与根节点重名（症状 id 都是 HP:...，安全）。
        bn.add_node(sid, ["Disease"], {(True,): p_true, (False,): p_bg})
        # ↓ 证据：该症状存在。
        evidence[sid] = True
    # ↓ 精确推理。
    try:
        # ↓ 返回概率。
        return float(bn.probability("Disease", evidence))
    except Exception:
        # ↓ 极端维度或数值问题时不阻塞主流程。
        return None


def _run_rule_layer(age: int, sex: str, selected_ids: list[str]) -> dict:
    """谓词逻辑规则层：把病例转成事实，用前向推理触发规则。"""
    # ↓ 患者常量。
    patient = "patient"
    # ↓ 事实集合。
    facts = []
    # ↓ 选中集合。
    present = set(selected_ids)
    # ↓ 逐症状：存在与不存在都写成事实，便于规则判断“缺失”。
    for symptom in SYMPTOMS:
        # ↓ 谓词名。
        pred = "Symptom" if symptom["id"] in present else "Absent"
        # ↓ 追加原子。
        facts.append(logic.Atom(pred, (patient, symptom["id"])))
    # ↓ 年龄分档：儿童 <18，成人 18-59，老年 >=60。
    band = "child" if age < 18 else ("adult" if age < 60 else "older")
    # ↓ 年龄事实。
    facts.append(logic.Atom("AgeBand", (patient, band)))
    # ↓ 性别事实：M/F/O 映射为 male/female/other。
    sex_value = "male" if sex == "M" else ("female" if sex == "F" else "other")
    # ↓ 追加。
    facts.append(logic.Atom("Sex", (patient, sex_value)))
    # ↓ 构造 forward_chain 需要的规则列表。
    chain_rules = [(premises, conclusion) for (_rid, _rule, premises, conclusion) in PARSED_RULES]
    # ↓ 前向推理。
    result = logic.forward_chain(chain_rules, facts, max_iter=12)
    # ↓ 触发规则 id。
    fired_ids = []
    # ↓ 遍历推理步骤：规则下标对应 PARSED_RULES 的顺序。
    for step in result.get("steps", []):
        # ↓ 规则下标。
        idx = int(step.get("rule", -1))
        # ↓ 越界保护。
        if 0 <= idx < len(PARSED_RULES):
            # ↓ 规则 id。
            rid = PARSED_RULES[idx][0]
            # ↓ 去重。
            if rid not in fired_ids:
                fired_ids.append(rid)
    # ↓ 组装规则详情。
    fired = []
    # ↓ 逐 id。
    for rid in fired_ids:
        # ↓ 规则对象。
        rule = RULE_BY_ID.get(rid)
        # ↓ 存在则加入。
        if rule:
            fired.append({
                "id": rule["id"],
                "kind": rule["kind"],
                "disease_id": rule.get("disease_id"),
                "weight": rule.get("weight", 0.0),
                "name_en": rule.get("name_en", ""),
                "name_zh": rule.get("name_zh", ""),
                "text_en": rule.get("text_en", ""),
                "text_zh": rule.get("text_zh", ""),
            })
    # ↓ 返回。
    return {"fired": fired, "fact_count": len(facts), "band": band, "sex": sex_value}


def _rule_adjustment(base: np.ndarray, fired: list[dict]) -> np.ndarray:
    """把规则证据折算成乘性调整：支持提升、冲突降低，再归一化。"""
    # ↓ 调整量：按疾病累计。
    deltas = np.zeros(len(MODEL_DISEASE_IDS), dtype=np.float64)
    # ↓ 逐条触发规则。
    for rule in fired:
        # ↓ 红旗不改变概率，只提示临床急迫性。
        if rule["kind"] == "red_flag":
            continue
        # ↓ 疾病下标。
        idx = MODEL_DISEASE_INDEX.get(rule.get("disease_id") or "")
        # ↓ 与当前疾病无关则跳过。
        if idx is None:
            continue
        # ↓ 支持与冲突的方向。
        sign = 1.0 if rule["kind"] == "support" else -0.8
        # ↓ 累加权重。
        deltas[idx] += sign * float(rule.get("weight", 0.0))
    # ↓ 指数缩放：0.6 控制规则层的影响力度，避免压过贝叶斯证据。
    adjusted = base * np.exp(np.clip(deltas * 0.6, -2.5, 2.5))
    # ↓ 归一化。
    total = adjusted.sum()
    # ↓ 防御。
    if total <= 1e-12:
        return base
    # ↓ 返回。
    return adjusted / total


def _cluster_for_case(feature: np.ndarray) -> dict | None:
    """计算病例在 GMM 表型聚类中的责任度与二维坐标。"""
    # ↓ 没有聚类参数则返回 None。
    if CLUSTER_MEANS.size == 0 or CLUSTER_PCA_COMPONENTS.size == 0:
        return None
    # ↓ 投影到聚类 PCA 空间。
    projected = (feature - CLUSTER_PCA_MEAN) @ CLUSTER_PCA_COMPONENTS
    # ↓ 对数权重。
    log_weights = np.log(np.clip(CLUSTER_WEIGHTS, 1e-12, 1.0))
    # ↓ 各分量的对数密度。
    log_densities = []
    # ↓ 逐分量。
    for k in range(CLUSTER_MEANS.shape[0]):
        # ↓ 方差下限。
        var = np.clip(CLUSTER_VARS[k], 1e-6, None)
        # ↓ 维度。
        dim = projected.shape[0]
        # ↓ 对角高斯对数密度。
        logpdf = -0.5 * (dim * math.log(2 * math.pi) + float(np.log(var).sum()) + float(
            (((projected - CLUSTER_MEANS[k]) ** 2) / var).sum()))
        # ↓ 记录加权。
        log_densities.append(log_weights[k] + logpdf)
    # ↓ 转数组。
    log_densities = np.asarray(log_densities, dtype=np.float64)
    # ↓ 减去最大值后 softmax，得到责任度。
    exp_values = np.exp(log_densities - log_densities.max())
    # ↓ 归一化。
    responsibilities = exp_values / max(float(exp_values.sum()), 1e-300)
    # ↓ 最大分量。
    best = int(np.argmax(responsibilities))
    # ↓ 画像。
    profile = CLUSTER_PROFILES[best] if best < len(CLUSTER_PROFILES) else {}
    # ↓ 同簇疾病详情：把 id 映射为可读名称，前端无需再查表。
    disease_items = []
    # ↓ 逐成员 id。
    for did in profile.get("diseases", []):
        # ↓ 种子疾病对象。
        disease = DISEASE_BY_ID.get(did, {})
        # ↓ 追加。
        disease_items.append(
            {"id": did, "name_en": disease.get("name_en", did), "name_zh": disease.get("name_zh", did)})
    # ↓ 返回结构化结果。
    return {
        "id": profile.get("id", "CL-" + str(best + 1)),
        "label_en": profile.get("label_en", ""),
        "label_zh": profile.get("label_zh", ""),
        "weight": round(float(responsibilities[best]), 4),
        "top_symptoms": profile.get("top_symptoms", []),
        "diseases": profile.get("diseases", []),
        "disease_items": disease_items,
        "responsibilities": [round(float(v), 4) for v in responsibilities],
        "coords": [round(float(projected[0]), 4), round(float(projected[1]), 4)] if projected.size >= 2 else [0.0, 0.0],
    }


def _lsa_vector(text: str) -> np.ndarray | None:
    """按训练时的 TF-IDF 词表与 IDF 把文本投影到 LSA 语义空间。"""
    # ↓ 缺少参数则返回 None。
    if not LSA_VOCAB or LSA_IDF.size == 0 or LSA_COMPONENTS.size == 0:
        return None
    # ↓ 分词。
    tokens = nlp.tokenize(text)
    # ↓ 空文本。
    if not tokens:
        return None
    # ↓ 初始化 TF-IDF 向量。
    vector = np.zeros(len(LSA_VOCAB), dtype=np.float64)
    # ↓ 词频。
    counts = Counter(tokens)
    # ↓ 逐词。
    for token, count in counts.items():
        # ↓ 词表下标。
        idx = LSA_VOCAB.get(token)
        # ↓ 不在词表则跳过。
        if idx is None:
            continue
        # ↓ 与训练脚本完全一致的 TF-IDF 计算。
        vector[idx] = (count / len(tokens)) * LSA_IDF[idx]
    # ↓ L2 归一化。
    norm = float(np.linalg.norm(vector))
    # ↓ 防止除零。
    if norm < 1e-12:
        return None
    # ↓ 归一化。
    vector = vector / norm
    # ↓ 中心化后投影。
    projected = (vector - LSA_MEAN) @ LSA_COMPONENTS
    # ↓ 投影后再归一化，使余弦相似度等于点积。
    projected_norm = float(np.linalg.norm(projected))
    # ↓ 防止除零。
    if projected_norm < 1e-12:
        return None
    # ↓ 返回。
    return projected / projected_norm


def _similar_cases(selected_ids: list[str], free_text: str, limit: int = 5) -> list[dict]:
    """LSA 语义相似度 + 症状集合 Jaccard 的混合检索。"""
    # ↓ 查询文本：症状英文名 + 自由文本。
    names = [SYMPTOM_BY_ID[sid]["name_en"].lower() for sid in selected_ids if sid in SYMPTOM_BY_ID]
    # ↓ 拼接。
    query_text = " ".join(names) + " " + (free_text or "")
    # ↓ LSA 向量。
    query_vector = _lsa_vector(query_text)
    # ↓ 选中集合。
    selected = set(selected_ids)
    # ↓ 结果。
    results = []
    # ↓ 逐病例。
    for case in CASES:
        # ↓ 病例症状集合。
        case_set = set(case.get("symptoms", []))
        # ↓ 交集。
        shared = selected & case_set
        # ↓ 并集。
        union = selected | case_set
        # ↓ Jaccard。
        jaccard = len(shared) / max(1, len(union))
        # ↓ 语义相似度默认 0。
        cosine = 0.0
        # ↓ 病例向量。
        case_vector = LSA_CASE_VECTORS.get(case["id"])
        # ↓ 两者都存在才计算。
        if query_vector is not None and case_vector is not None and case_vector.size == query_vector.size:
            # ↓ 点积即余弦。
            cosine = max(0.0, float(np.dot(query_vector, case_vector)))
        # ↓ 混合相似度：语义为主，重叠为辅。
        similarity = 0.75 * cosine + 0.25 * jaccard
        # ↓ 疾病信息。
        disease = DISEASE_BY_ID.get(case.get("disease_id"), {})
        # ↓ 共享症状名称。
        shared_payload = [_symptom_payload(SYMPTOM_BY_ID[sid]) for sid in shared if sid in SYMPTOM_BY_ID]
        # ↓ 追加。
        results.append({
            "case_id": case["id"],
            "code": case.get("code", case["id"]),
            "age": case.get("age", 0),
            "sex": case.get("sex", ""),
            "disease_id": case.get("disease_id", ""),
            "disease_name_en": disease.get("name_en", ""),
            "disease_name_zh": disease.get("name_zh", ""),
            "summary_en": case.get("summary_en", ""),
            "summary_zh": case.get("summary_zh", ""),
            "similarity": round(float(similarity), 4),
            "semantic": round(float(cosine), 4),
            "overlap": round(float(jaccard), 4),
            "shared_symptoms": shared_payload,
        })
    # ↓ 按相似度降序。
    results.sort(key=lambda item: item["similarity"], reverse=True)
    # ↓ 返回前 limit 个。
    return results[:limit]


def _evidence_for(disease_id: str, selected_ids: list[str], fired: list[dict]) -> tuple[list[dict], list[dict]]:
    """生成某个假设的支持证据与反对证据。"""
    # ↓ 疾病行。
    row = MODEL_DISEASE_INDEX.get(disease_id)
    # ↓ 疾病对象。
    disease_model = MODEL_DISEASE_BY_ID.get(disease_id, {})
    # ↓ 疾病种子对象（含中英文名）。
    disease_seed = DISEASE_BY_ID.get(disease_id, {})
    # ↓ 支持列表。
    support = []
    # ↓ 选中集合。
    selected = set(selected_ids)
    # ↓ 逐个选中症状。
    for sid in selected_ids:
        # ↓ 下标。
        col = MODEL_SYMPTOM_INDEX.get(sid)
        # ↓ 无效跳过。
        if row is None or col is None:
            continue
        # ↓ P(s|d)。
        p = float(CPT[row, col])
        # ↓ 背景。
        bg = float(BACKGROUND[col])
        # ↓ 似然比。
        lr = p / max(bg, 1e-6)
        # ↓ 只有“常见于该病”或“明显高于背景”的症状才列为支持。
        if p < 0.45 and lr < 1.25:
            continue
        # ↓ 症状对象。
        symptom = SYMPTOM_BY_ID.get(sid, {})
        # ↓ 频率标签。
        freq = _freq_key(p)
        # ↓ 追加。
        support.append({
            "type": "symptom",
            "symptom_id": sid,
            "name_en": symptom.get("name_en", sid),
            "name_zh": symptom.get("name_zh", sid),
            "p": round(p, 3),
            "background": round(bg, 3),
            "likelihood_ratio": round(lr, 3),
            "frequency": freq,
            "frequency_en": FREQ_LABEL[freq]["en"],
            "frequency_zh": FREQ_LABEL[freq]["zh"],
            "text_en": "%s is %s in %s (P=%.2f, %0.2fx baseline)." % (
                symptom.get("name_en", sid), FREQ_LABEL[freq]["en"], disease_seed.get("name_en", disease_id), p, lr),
            "text_zh": "%s在%s中%s（P=%.2f，为基线的 %.2f 倍）。" % (
                symptom.get("name_zh", sid), disease_seed.get("name_zh", disease_id), FREQ_LABEL[freq]["zh"], p, lr),
        })
    # ↓ 支持证据按似然比降序。
    support.sort(key=lambda item: item["likelihood_ratio"], reverse=True)
    # ↓ 截断 6 条。
    support = support[:6]
    # ↓ 规则支持证据。
    for rule in fired:
        # ↓ 只保留与该疾病相关的支持规则。
        if rule["kind"] == "support" and rule.get("disease_id") == disease_id:
            # ↓ 追加。
            support.append({
                "type": "rule",
                "rule_id": rule["id"],
                "name_en": rule["name_en"],
                "name_zh": rule["name_zh"],
                "weight": rule["weight"],
                "text_en": rule["text_en"],
                "text_zh": rule["text_zh"],
            })
    # ↓ 反对列表。
    oppose = []
    # ↓ 该疾病的高频症状。
    for entry in disease_seed.get("symptoms", []):
        # ↓ 必填症状 id。
        sid = entry.get("id")
        # ↓ 已记录则跳过。
        if sid in selected:
            continue
        # ↓ 概率。
        p = float(entry.get("p", 0.35))
        # ↓ 只有很高的期望值才构成“缺失证据”。
        if p < 0.72:
            continue
        # ↓ 症状对象。
        symptom = SYMPTOM_BY_ID.get(sid, {})
        # ↓ 频率。
        freq = _freq_key(p)
        # ↓ 追加。
        oppose.append({
            "type": "missing",
            "symptom_id": sid,
            "name_en": symptom.get("name_en", sid),
            "name_zh": symptom.get("name_zh", sid),
            "p": round(p, 3),
            "frequency": freq,
            "frequency_en": FREQ_LABEL[freq]["en"],
            "frequency_zh": FREQ_LABEL[freq]["zh"],
            "text_en": "%s is usually %s in this hypothesis but was not recorded (P=%.2f)." % (
                symptom.get("name_en", sid), FREQ_LABEL[freq]["en"], p),
            "text_zh": "该假设通常应出现%s（%s），但本次未记录（P=%.2f）。" % (
                symptom.get("name_zh", sid), FREQ_LABEL[freq]["zh"], p),
        })
    # ↓ 按概率降序。
    oppose.sort(key=lambda item: item["p"], reverse=True)
    # ↓ 截断 4 条。
    oppose = oppose[:4]
    # ↓ 规则冲突证据。
    for rule in fired:
        # ↓ 只保留与该疾病相关的冲突规则。
        if rule["kind"] == "conflict" and rule.get("disease_id") == disease_id:
            # ↓ 追加。
            oppose.append({
                "type": "rule",
                "rule_id": rule["id"],
                "name_en": rule["name_en"],
                "name_zh": rule["name_zh"],
                "weight": rule["weight"],
                "text_en": rule["text_en"],
                "text_zh": rule["text_zh"],
            })
    # ↓ 返回支持与反对。
    return support, oppose


def _entropy(probabilities: np.ndarray) -> float:
    """计算归一化熵：0 表示完全确定，1 表示完全均匀。"""
    # ↓ 防止 log(0)。
    p = np.clip(probabilities, 1e-12, 1.0)
    # ↓ 香农熵。
    h = -float((p * np.log(p)).sum())
    # ↓ 最大熵。
    max_h = math.log(max(2, len(p)))
    # ↓ 归一化。
    return float(min(1.0, h / max_h)) if max_h > 0 else 0.0


def _confidence_band(probability: float, margin: float) -> str:
    """根据最高后验与领先差距给出“证据强度”标签（不是临床置信度）。"""
    # ↓ 最高概率高且领先明显。
    if probability >= 0.60 and margin >= 0.22:
        return "stronger"
    # ↓ 中等。
    if probability >= 0.35 or margin >= 0.12:
        return "moderate"
    # ↓ 弱。
    return "weak"


# ------------------------------ 分析核心 ------------------------------

def _analyze_core(age: int, sex: str, selected_ids: list[str], free_text: str) -> dict:
    """纯计算的分析核心：不访问数据库，便于种子数据与接口复用。"""
    # ↓ 去重并只保留合法症状。
    selected = [sid for sid in dict.fromkeys(selected_ids) if sid in SYMPTOM_BY_ID]
    # ↓ 自由文本推断的症状。
    inferred = [sid for sid in _extract_text_symptoms(free_text) if sid not in selected]
    # ↓ 合并。
    combined = selected + inferred
    # ↓ 特征向量。
    feature = _feature_vector(combined)
    # ↓ 贝叶斯后验。
    bayes = _nb_posterior(combined)
    # ↓ 排序器后验。
    ranker = _ranker_posterior(combined)
    # ↓ 融合。
    if ranker is not None:
        # ↓ 加权融合。
        blended = BLEND_BAYES * bayes + BLEND_RANKER * ranker
    else:
        # ↓ 降级为纯贝叶斯。
        blended = bayes.copy()
    # ↓ 归一化。
    blended = blended / max(float(blended.sum()), 1e-300)
    # ↓ 规则层。
    rule_result = _run_rule_layer(age, sex, combined)
    # ↓ 应用规则调整。
    final_scores = _rule_adjustment(blended, rule_result["fired"])
    # ↓ 前 8 名下标。
    order = np.argsort(final_scores)[::-1][:8]
    # ↓ 不确定性：熵基于全部 30 个假设。
    entropy = _entropy(final_scores)
    # ↓ 最高概率。
    top_probability = float(final_scores[order[0]]) if len(order) else 0.0
    # ↓ 第二名概率。
    second_probability = float(final_scores[order[1]]) if len(order) > 1 else 0.0
    # ↓ 领先差距。
    margin = max(0.0, top_probability - second_probability)
    # ↓ 证据强度标签。
    band = _confidence_band(top_probability, margin)
    # ↓ 假设列表。
    hypotheses = []
    # ↓ 逐排名。
    for rank, idx in enumerate(order, 1):
        # ↓ 疾病 id。
        did = MODEL_DISEASE_IDS[int(idx)]
        # ↓ 疾病模型对象。
        disease_model = MODEL_DISEASE_BY_ID.get(did, {})
        # ↓ 疾病种子对象。
        disease_seed = DISEASE_BY_ID.get(did, {})
        # ↓ 证据。
        support, oppose = _evidence_for(did, combined, rule_result["fired"])
        # ↓ 贝叶斯网络交叉验证：只对前 5 名做，控制计算量。
        bn_probability = _bayes_network_probability(did, combined) if rank <= 5 else None
        # ↓ 聚类分配。
        cluster_id = CLUSTER_ASSIGNMENT.get(did)
        # ↓ 追加。
        hypotheses.append({
            "rank": rank,
            "id": did,
            "name_en": disease_seed.get("name_en", disease_model.get("name_en", did)),
            "name_zh": disease_seed.get("name_zh", disease_model.get("name_zh", did)),
            "gene": disease_seed.get("gene", ""),
            "inheritance": disease_seed.get("inheritance", ""),
            "prevalence": disease_seed.get("prevalence", ""),
            "onset": disease_seed.get("onset", ""),
            "probability": round(float(final_scores[int(idx)]), 4),
            "probability_percent": round(float(final_scores[int(idx)]) * 100, 1),
            "bayes_posterior": round(float(bayes[int(idx)]), 4),
            "ranker_probability": round(float(ranker[int(idx)]), 4) if ranker is not None else None,
            "bayes_network_probability": round(float(bn_probability), 4) if bn_probability is not None else None,
            "prior": round(float(PRIORS[int(idx)]), 4),
            "cluster_id": "CL-" + str(int(cluster_id) + 1) if cluster_id is not None else None,
            "support": support,
            "oppose": oppose,
            "notes_en": disease_seed.get("notes_en", ""),
            "notes_zh": disease_seed.get("notes_zh", ""),
        })
    # ↓ 病例聚类。
    cluster = _cluster_for_case(feature)
    # ↓ 相似病例。
    similar = _similar_cases(combined, free_text, limit=5)
    # ↓ 红旗。
    red_flags = [rule for rule in rule_result["fired"] if rule["kind"] == "red_flag"]
    # ↓ 规则统计。
    rule_summary = {
        "fired": len(rule_result["fired"]),
        "support": len([r for r in rule_result["fired"] if r["kind"] == "support"]),
        "conflict": len([r for r in rule_result["fired"] if r["kind"] == "conflict"]),
        "red_flag": len(red_flags),
        "fact_count": rule_result["fact_count"],
    }
    # ↓ 知识片段：用最高假设与症状做检索查询。
    query = " ".join([h["name_en"] for h in hypotheses[:1]] + [SYMPTOM_BY_ID[sid]["name_en"] for sid in combined[:8] if
                                                               sid in SYMPTOM_BY_ID])
    # ↓ 检索。
    knowledge = [{"text": hit["text"][:700], "score": hit["score"]} for hit in
                 BRAIN.retrieve(query, k=2)] if BRAIN.ready else []
    # ↓ 选中症状详情。
    selected_payload = [_symptom_payload(SYMPTOM_BY_ID[sid]) for sid in selected]
    # ↓ 推断症状详情。
    inferred_payload = [_symptom_payload(SYMPTOM_BY_ID[sid]) for sid in inferred]
    # ↓ 返回完整结果。
    return {
        "disclaimer": DISCLAIMER,
        "patient": {"age": age, "sex": sex},
        "selected_symptoms": selected_payload,
        "inferred_symptoms": inferred_payload,
        "all_symptom_ids": combined,
        "hypotheses": hypotheses,
        "top": hypotheses[0] if hypotheses else None,
        "cluster": cluster,
        "similar_cases": similar,
        "red_flags": red_flags,
        "rules": rule_result["fired"],
        "rule_summary": rule_summary,
        "uncertainty": {
            "entropy": round(entropy, 4),
            "margin": round(margin, 4),
            "top_probability": round(top_probability, 4),
            "second_probability": round(second_probability, 4),
            "band": band,
            "explanation_en": "Posterior probabilities are normalized across the candidate list of this session and describe relative support, not disease prevalence or a diagnosis.",
            "explanation_zh": "后验概率在同一次会话的候选列表内归一化，只表示相对证据支持度，不代表人群患病率，更不是诊断。",
        },
        "method": {
            "bayes": "Naive Bayes posterior over symptom-disease CPT (log space)",
            "ranker": "Multinomial logistic regression trained on a synthetic cohort",
            "blend": {"bayes": BLEND_BAYES, "ranker": BLEND_RANKER},
            "network": "Exact enumeration in a per-hypothesis Bayesian network",
            "clustering": "EM / Gaussian mixture on PCA-compressed phenotype vectors",
            "similarity": "TF-IDF + LSA cosine with symptom-set Jaccard",
            "rules": "Horn clauses + forward chaining",
        },
        "knowledge": knowledge,
        "kb": MODEL.get("knowledge_base", {}),
        "generated_at": db.now_iso(),
    }


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 诊断会话表：一次分析对应一行，保存输入、最高假设与完整分析 JSON。
         CREATE TABLE IF NOT EXISTS dx_sessions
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
             age
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 患者年龄
             sex
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 患者性别 M/F/O
             free_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 医生自由文本
             symptoms_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 选中症状 id 列表
             inferred_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 自由文本推断出的症状
             top_disease
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最高假设疾病 id
             top_probability
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 最高后验概率
             uncertainty
             REAL
             NOT
             NULL
             DEFAULT
             1,             -- 归一化熵
             red_flag
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否触发红旗
             analysis_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间（UTC）
         );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_dx_sessions_user ON dx_sessions(user_id, created_at DESC); \
         """


def seed(conn) -> None:
    """创建业务表，并在为空时写入一条演示会话（幂等）。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 已有数据则不再插入。
    count = conn.execute("SELECT COUNT(*) FROM dx_sessions").fetchone()[0]
    # ↓ 非空返回。
    if count:
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户则跳过（平台首次初始化时会创建）。
    if not demo:
        return
    # ↓ 用第一例合成病例生成演示分析。
    case = CASES[0] if CASES else {"age": 34, "sex": "F", "symptoms": []}
    # ↓ 纯计算分析。
    analysis = _analyze_core(int(case.get("age", 34)), case.get("sex", "F"), list(case.get("symptoms", [])),
                             "Synthetic demo case for the history view.")
    # ↓ 最高假设。
    top = analysis.get("top") or {}
    # ↓ 插入。
    conn.execute(
        "INSERT INTO dx_sessions(user_id, age, sex, free_text, symptoms_json, inferred_json, top_disease, top_probability, uncertainty, red_flag, analysis_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (demo[0], int(case.get("age", 34)), case.get("sex", "F"), "Synthetic demo case for the history view.",
         json.dumps(case.get("symptoms", []), ensure_ascii=False),
         json.dumps([s["id"] for s in analysis.get("inferred_symptoms", [])], ensure_ascii=False),
         top.get("id", ""), float(top.get("probability", 0.0)),
         float(analysis.get("uncertainty", {}).get("entropy", 1.0)),
         1 if analysis.get("red_flags") else 0, json.dumps(analysis, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 提交由 main.py 统一完成，但这里显式 commit 便于独立调用。
    conn.commit()


# ------------------------------ 辅助函数 ------------------------------

def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户仅能访问自己的记录，管理员可访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM dx_sessions WHERE id = ?", (session_id,), one=True)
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


def _session_payload(row: dict, include_analysis: bool = False) -> dict:
    """把数据库行转成前端结构。"""
    # ↓ 解析完整分析。
    try:
        analysis = json.loads(row["analysis_json"] or "{}")
    except Exception:
        analysis = {}
    # ↓ 基础字段。
    item = {
        "id": row["id"],
        "age": row["age"],
        "sex": row["sex"],
        "free_text": row["free_text"],
        "symptoms": json.loads(row["symptoms_json"] or "[]"),
        "inferred": json.loads(row["inferred_json"] or "[]"),
        "top_disease": row["top_disease"],
        "top_probability": row["top_probability"],
        "uncertainty": row["uncertainty"],
        "red_flag": bool(row["red_flag"]),
        "created_at": row["created_at"],
    }
    # ↓ 最高疾病名称。
    disease = DISEASE_BY_ID.get(row["top_disease"], {})
    # ↓ 中英文名。
    item["top_disease_name_en"] = disease.get("name_en", row["top_disease"])
    item["top_disease_name_zh"] = disease.get("name_zh", row["top_disease"])
    # ↓ 症状数量。
    item["symptom_count"] = len(item["symptoms"]) + len(item["inferred"])
    # ↓ 需要完整分析时附加。
    if include_analysis:
        item["analysis"] = analysis
    # ↓ 返回。
    return item


def _export_note(session: dict, analysis: dict, locale: str) -> str:
    """生成医生笔记文本，供下载与粘贴到病历系统。"""
    # ↓ 中英文标题。
    title = "RareDx clinician note" if locale != "zh" else "RareDx 医生笔记"
    # ↓ 行列表。
    lines = [title, "=" * len(title), ""]
    # ↓ 生成时间。
    lines.append(("Generated: " if locale != "zh" else "生成时间：") + str(
        analysis.get("generated_at", session.get("created_at", ""))))
    # ↓ 患者信息。
    lines.append(("Patient: age %s, sex %s" if locale != "zh" else "患者：%s 岁，性别 %s") % (
        session.get("age"), session.get("sex")))
    # ↓ 症状。
    names = [s["name_zh"] if locale == "zh" else s["name_en"] for s in analysis.get("selected_symptoms", [])]
    # ↓ 推断症状。
    inferred = [s["name_zh"] if locale == "zh" else s["name_en"] for s in analysis.get("inferred_symptoms", [])]
    # ↓ 写入。
    lines.append(("Symptoms: " if locale != "zh" else "症状：") + ", ".join(names))
    # ↓ 推断症状非空才写。
    if inferred:
        lines.append(("Inferred from text: " if locale != "zh" else "文本推断：") + ", ".join(inferred))
    # ↓ 自由文本。
    lines.append(("Note: " if locale != "zh" else "备注：") + (session.get("free_text") or "-"))
    # ↓ 空行。
    lines.append("")
    # ↓ 假设标题。
    lines.append(("Ranked hypotheses (decision support only):" if locale != "zh" else "排序假设（仅决策支持）："))
    # ↓ 逐假设。
    for hypothesis in analysis.get("hypotheses", [])[:5]:
        # ↓ 名称。
        name = hypothesis["name_zh"] if locale == "zh" else hypothesis["name_en"]
        # ↓ 概率。
        lines.append("%d. %s — %.1f%%" % (hypothesis["rank"], name, hypothesis["probability_percent"]))
        # ↓ 支持证据前 3 条。
        for item in hypothesis.get("support", [])[:3]:
            lines.append("   + " + (item["text_zh"] if locale == "zh" else item["text_en"]))
        # ↓ 反对证据前 2 条。
        for item in hypothesis.get("oppose", [])[:2]:
            lines.append("   - " + (item["text_zh"] if locale == "zh" else item["text_en"]))
    # ↓ 空行。
    lines.append("")
    # ↓ 不确定性。
    uncertainty = analysis.get("uncertainty", {})
    # ↓ 写入。
    lines.append((
                     "Uncertainty: entropy %.2f, margin %.2f, band %s" if locale != "zh" else "不确定性：归一化熵 %.2f，领先差距 %.2f，证据强度 %s") % (
                     uncertainty.get("entropy", 0), uncertainty.get("margin", 0), uncertainty.get("band", "")))
    # ↓ 红旗。
    if analysis.get("red_flags"):
        # ↓ 标题。
        lines.append("Red flags:" if locale != "zh" else "红旗提示：")
        # ↓ 逐条。
        for rule in analysis["red_flags"]:
            lines.append("   ! " + (rule["text_zh"] if locale == "zh" else rule["text_en"]))
    # ↓ 空行。
    lines.append("")
    # ↓ 免责声明。
    lines.append(DISCLAIMER["zh"] if locale == "zh" else DISCLAIMER["en"])
    # ↓ 返回文本。
    return "\n".join(lines)


# ------------------------------ 路由：知识库 ------------------------------

@bp.get("/symptoms")
@login_required
def list_symptoms():
    """返回症状目录：类别、全部术语与每类数量。"""
    # ↓ 每类计数。
    counts = Counter(s["category"] for s in SYMPTOMS)
    # ↓ 类别列表附加数量。
    categories = [{"key": c["key"], "name_en": c["name_en"], "name_zh": c["name_zh"], "count": counts.get(c["key"], 0)}
                  for c in CATEGORIES]
    # ↓ 返回。
    return jsonify({"ok": True, "categories": categories, "items": [_symptom_payload(s) for s in SYMPTOMS],
                    "total": len(SYMPTOMS)})


@bp.get("/diseases")
@login_required
def list_diseases():
    """疾病库列表：支持 q 全文过滤。"""
    # ↓ 查询词。
    q = str(request.args.get("q", "")).strip().lower()
    # ↓ 结果。
    items = []
    # ↓ 逐疾病。
    for disease in DISEASES:
        # ↓ 构造轻量对象。
        item = _disease_payload(disease)
        # ↓ 顶部症状名，便于列表预览。
        item["top_symptoms"] = [_symptom_payload(SYMPTOM_BY_ID[e["id"]]) for e in disease.get("symptoms", [])[:4] if
                                e["id"] in SYMPTOM_BY_ID]
        # ↓ 无查询词直接加入。
        if not q:
            items.append(item)
            continue
        # ↓ 拼接可搜索文本。
        haystack = " ".join([disease.get("name_en", ""), disease.get("name_zh", ""), disease.get("gene", ""),
                             disease.get("inheritance", ""), disease.get("prevalence", ""), disease.get("notes_en", ""),
                             disease.get("notes_zh", "")]).lower()
        # ↓ 命中则加入。
        if q in haystack:
            items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items), "query": q})


@bp.get("/diseases/<disease_id>")
@login_required
def disease_detail(disease_id: str):
    """疾病详情：症状频率、说明、相似疾病与相关病例。"""
    # ↓ 查疾病。
    disease = DISEASE_BY_ID.get(disease_id)
    # ↓ 不存在。
    if not disease:
        return jsonify({"ok": False, "error": "not_found", "message": "Disease not found."}), 404
    # ↓ 基础字段。
    payload = _disease_payload(disease)
    # ↓ 说明。
    payload["notes_en"] = disease.get("notes_en", "")
    # ↓ 中文说明。
    payload["notes_zh"] = disease.get("notes_zh", "")
    # ↓ 症状明细。
    payload["symptoms"] = []
    # ↓ 逐症状。
    for entry in disease.get("symptoms", []):
        # ↓ 症状对象。
        symptom = SYMPTOM_BY_ID.get(entry["id"])
        # ↓ 无效跳过。
        if not symptom:
            continue
        # ↓ 频率标签。
        freq = entry.get("frequency", _freq_key(float(entry.get("p", 0.35))))
        # ↓ 追加。
        payload["symptoms"].append({
            "id": entry["id"],
            "name_en": symptom["name_en"],
            "name_zh": symptom["name_zh"],
            "category": symptom["category"],
            "frequency": freq,
            "frequency_en": FREQ_LABEL.get(freq, FREQ_LABEL["occasional"])["en"],
            "frequency_zh": FREQ_LABEL.get(freq, FREQ_LABEL["occasional"])["zh"],
            "p": round(float(entry.get("p", 0.35)), 3),
        })
    # ↓ 按概率降序。
    payload["symptoms"].sort(key=lambda item: item["p"], reverse=True)
    # ↓ 相似疾病：症状集合 Jaccard。
    own = set(s["id"] for s in disease.get("symptoms", []))
    # ↓ 候选。
    similar = []
    # ↓ 逐其它疾病。
    for other in DISEASES:
        # ↓ 不自比。
        if other["id"] == disease["id"]:
            continue
        # ↓ 其它集合。
        other_set = set(s["id"] for s in other.get("symptoms", []))
        # ↓ Jaccard。
        score = len(own & other_set) / max(1, len(own | other_set))
        # ↓ 追加。
        similar.append(
            {"id": other["id"], "name_en": other["name_en"], "name_zh": other["name_zh"], "score": round(score, 4)})
    # ↓ 排序取前 4。
    payload["similar_diseases"] = sorted(similar, key=lambda item: item["score"], reverse=True)[:4]
    # ↓ 相关病例：同病或症状重叠。
    related = []
    # ↓ 逐病例。
    for case in CASES:
        # ↓ 集合。
        case_set = set(case.get("symptoms", []))
        # ↓ 重叠。
        overlap = len(own & case_set) / max(1, len(own | case_set))
        # ↓ 同病加分，保证同病病例优先。
        score = overlap + (0.5 if case.get("disease_id") == disease["id"] else 0.0)
        # ↓ 追加。
        related.append(
            {"case_id": case["id"], "code": case.get("code", case["id"]), "summary_en": case.get("summary_en", ""),
             "summary_zh": case.get("summary_zh", ""), "score": round(score, 4)})
    # ↓ 取前 4。
    payload["related_cases"] = sorted(related, key=lambda item: item["score"], reverse=True)[:4]
    # ↓ 聚类信息。
    cluster_id = CLUSTER_ASSIGNMENT.get(disease["id"])
    # ↓ 存在则附加画像。
    if cluster_id is not None and cluster_id < len(CLUSTER_PROFILES):
        payload["cluster"] = CLUSTER_PROFILES[cluster_id]
    # ↓ 返回。
    return jsonify({"ok": True, "disease": payload})


# ------------------------------ 路由：分析与会话 ------------------------------

@bp.post("/analyze")
@login_required
def analyze():
    """执行一次鉴别分析并保存会话。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 年龄：限制 0-120。
    try:
        age = max(0, min(120, int(data.get("age", 30))))
    except (TypeError, ValueError):
        age = 30
    # ↓ 性别：只接受 M/F/O。
    sex = str(data.get("sex", "F")).upper()
    # ↓ 非法值归为 O。
    if sex not in ("M", "F", "O"):
        sex = "O"
    # ↓ 自由文本截断。
    free_text = str(data.get("free_text", ""))[:4000]
    # ↓ 症状 id 列表。
    raw_ids = data.get("symptom_ids", [])
    # ↓ 只接受列表。
    if not isinstance(raw_ids, list):
        raw_ids = []
    # ↓ 去重、校验、限制 30 个。
    selected = [str(sid) for sid in dict.fromkeys(raw_ids) if str(sid) in SYMPTOM_BY_ID][:30]
    # ↓ 推断症状。
    inferred = [sid for sid in _extract_text_symptoms(free_text) if sid not in selected]
    # ↓ 完全没有输入则报错。
    if not selected and not inferred:
        return jsonify({"ok": False, "error": "no_symptoms",
                        "message": "Select at least one symptom or describe one in the free text."}), 400
    # ↓ 执行分析。
    analysis = _analyze_core(age, sex, selected, free_text)
    # ↓ 最高假设。
    top = analysis.get("top") or {}
    # ↓ 写会话。
    session_id = db.execute(
        "INSERT INTO dx_sessions(user_id, age, sex, free_text, symptoms_json, inferred_json, top_disease, top_probability, uncertainty, red_flag, analysis_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], age, sex, free_text, json.dumps(selected, ensure_ascii=False),
         json.dumps(inferred, ensure_ascii=False),
         top.get("id", ""), float(top.get("probability", 0.0)),
         float(analysis.get("uncertainty", {}).get("entropy", 1.0)),
         1 if analysis.get("red_flags") else 0, json.dumps(analysis, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("raredx.analyze", "session=%s top=%s p=%.3f symptoms=%d" % (
        session_id, top.get("id", ""), float(top.get("probability", 0.0)), len(selected) + len(inferred)))
    # ↓ 返回。
    return jsonify({"ok": True, "session_id": session_id, "analysis": analysis, "created_at": db.now_iso()})


@bp.get("/sessions")
@login_required
def list_sessions():
    """列出当前用户的会话；管理员可用 all=1 查看全部。"""
    # ↓ 管理员全量开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query("SELECT * FROM dx_sessions ORDER BY id DESC LIMIT 120")
    else:
        rows = db.query("SELECT * FROM dx_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 120", (g.user["id"],))
    # ↓ 返回轻量列表。
    return jsonify({"ok": True, "items": [_session_payload(r, include_analysis=False) for r in rows]})


@bp.get("/sessions/<int:session_id>")
@login_required
def get_session(session_id: int):
    """返回单个会话的完整分析。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "session": _session_payload(row, include_analysis=True)})


@bp.delete("/sessions/<int:session_id>")
@login_required
def delete_session(session_id: int):
    """删除会话（仅本人或管理员）。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM dx_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("raredx.delete", "session=%s" % session_id)
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/sessions/<int:session_id>/export")
@login_required
def export_session(session_id: int):
    """导出医生笔记（纯文本）。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 语言。
    locale = "zh" if request.args.get("locale") == "zh" else "en"
    # ↓ 会话结构。
    session = _session_payload(row, include_analysis=True)
    # ↓ 生成文本。
    note = _export_note(session, session.get("analysis", {}), locale)
    # ↓ 审计。
    db.write_audit("raredx.export", "session=%s locale=%s" % (session_id, locale))
    # ↓ 文件名。
    filename = "raredx-note-%s.txt" % session_id
    # ↓ 返回纯文本。
    return Response(note, mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=" + filename})


@bp.get("/similar-cases")
@login_required
def similar_cases():
    """独立相似病例检索：symptoms=HP:...,HP:... & text=...。"""
    # ↓ 逗号分隔症状。
    raw = str(request.args.get("symptoms", ""))
    # ↓ 切分。
    ids = [part.strip() for part in raw.split(",") if part.strip()]
    # ↓ 校验。
    ids = [sid for sid in ids if sid in SYMPTOM_BY_ID][:30]
    # ↓ 自由文本。
    text = str(request.args.get("text", ""))[:2000]
    # ↓ 自动补充文本症状。
    inferred = [sid for sid in _extract_text_symptoms(text) if sid not in ids]
    # ↓ 空输入。
    if not ids and not inferred:
        return jsonify({"ok": True, "items": []})
    # ↓ 检索。
    items = _similar_cases(ids + inferred, text, limit=8)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


# ------------------------------ 路由：统计与模型 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """个人使用统计：会话数、红旗数、最高假设分布、症状频次。"""
    # ↓ 是否管理员全量。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 条件。
    where, args = ("", ()) if show_all else ("WHERE user_id = ?", (g.user["id"],))
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM dx_sessions " + where, args, one=True)["c"]
    # ↓ 红旗数。
    red = \
        db.query("SELECT COUNT(*) AS c FROM dx_sessions " + where + (" AND " if where else "WHERE ") + "red_flag = 1",
                 args,
                 one=True)["c"]
    # ↓ 平均概率。
    avg_row = db.query("SELECT AVG(top_probability) AS p, AVG(uncertainty) AS u FROM dx_sessions " + where, args,
                       one=True)
    # ↓ 疾病分布。
    by_disease = db.query(
        "SELECT top_disease, COUNT(*) AS c FROM dx_sessions " + where + " GROUP BY top_disease ORDER BY c DESC LIMIT 8",
        args)
    # ↓ 症状频次。
    symptom_counter = Counter()
    # ↓ 逐会话。
    for row in db.query("SELECT symptoms_json, inferred_json FROM dx_sessions " + where, args):
        # ↓ 解析。
        try:
            # ↓ 合并选中与推断。
            symptom_counter.update(json.loads(row["symptoms_json"] or "[]") + json.loads(row["inferred_json"] or "[]"))
        except Exception:
            # ↓ 忽略坏行。
            continue
    # ↓ 症状频次前 8。
    top_symptoms = []
    # ↓ 逐项。
    for sid, count in symptom_counter.most_common(8):
        # ↓ 症状对象。
        symptom = SYMPTOM_BY_ID.get(sid)
        # ↓ 存在才加入。
        if symptom:
            top_symptoms.append(
                {"id": sid, "name_en": symptom["name_en"], "name_zh": symptom["name_zh"], "count": count})
    # ↓ 疾病分布附加名称。
    disease_items = []
    # ↓ 逐行。
    for row in by_disease:
        # ↓ 疾病。
        disease = DISEASE_BY_ID.get(row["top_disease"], {})
        # ↓ 追加。
        disease_items.append({"id": row["top_disease"], "name_en": disease.get("name_en", row["top_disease"]),
                              "name_zh": disease.get("name_zh", row["top_disease"]), "count": row["c"]})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "red_flags": red,
        "average_probability": round(float(avg_row["p"] or 0.0), 4),
        "average_uncertainty": round(float(avg_row["u"] or 0.0), 4),
        "by_disease": disease_items,
        "top_symptoms": top_symptoms,
        "model": {
            "blend_top1": METRICS.get("blend_top1", 0),
            "blend_top3": METRICS.get("blend_top3", 0),
            "nb_top1": METRICS.get("nb_top1", 0),
            "cases": MODEL.get("knowledge_base", {}).get("cases", len(CASES)),
            "diseases": MODEL.get("knowledge_base", {}).get("diseases", len(DISEASES)),
        },
        "disclaimer": DISCLAIMER,
    })


@bp.get("/model")
@login_required
def model_info():
    """模型卡片：算法、指标、知识库规模与免责声明。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": "RareDx Bayesian differential diagnosis",
        "trained_at": MODEL.get("trained_at", ""),
        "metrics": METRICS,
        "knowledge_base": MODEL.get("knowledge_base", {}),
        "algorithms": [
            {"key": "bayes", "name_en": "Naive Bayes / Bayesian network inference",
             "name_zh": "朴素贝叶斯 / 贝叶斯网络推理",
             "detail_en": "Symptom-disease CPT with exact enumeration on a per-hypothesis network.",
             "detail_zh": "症状-疾病 CPT，并对每个假设建立小网络做精确枚举。"},
            {"key": "ranker", "name_en": "Multinomial logistic regression", "name_zh": "多项式逻辑回归排序器",
             "detail_en": "Trained on a synthetic cohort and blended with the Bayesian posterior.",
             "detail_zh": "在合成队列上训练，并与贝叶斯后验融合。"},
            {"key": "gmm", "name_en": "EM / Gaussian mixture phenotype clustering", "name_zh": "EM / 高斯混合表型聚类",
             "detail_en": "Soft clustering of disease phenotype vectors after PCA compression.",
             "detail_zh": "对 PCA 压缩后的疾病表型向量做软聚类。"},
            {"key": "lsa", "name_en": "LSA similar-case retrieval", "name_zh": "LSA 相似病例检索",
             "detail_en": "TF-IDF plus truncated SVD, blended with symptom-set Jaccard.",
             "detail_zh": "TF-IDF 加截断 SVD，并与症状集合 Jaccard 融合。"},
            {"key": "rules", "name_en": "Predicate logic rule layer", "name_zh": "谓词逻辑规则层",
             "detail_en": "Horn clauses and forward chaining produce supporting, conflicting and red-flag evidence.",
             "detail_zh": "Horn 子句与前向推理生成支持、冲突与红旗证据。"},
        ],
        "disclaimer": DISCLAIMER,
    })


@bp.get("/phenotype-map")
@login_required
def phenotype_map():
    """表型地图：聚类画像、疾病坐标与 PCA 解释方差。"""
    # ↓ 疾病点。
    points = []
    # ↓ 逐疾病。
    for disease in DISEASES:
        # ↓ 坐标。
        coord = CLUSTER_COORDS.get(disease["id"], [0.0, 0.0])
        # ↓ 聚类。
        cluster_id = CLUSTER_ASSIGNMENT.get(disease["id"])
        # ↓ 追加。
        points.append({
            "id": disease["id"],
            "name_en": disease["name_en"],
            "name_zh": disease["name_zh"],
            "gene": disease.get("gene", ""),
            "cluster_id": "CL-" + str(cluster_id + 1) if cluster_id is not None else "",
            "cluster_index": cluster_id,
            "x": coord[0],
            "y": coord[1],
            "prevalence": disease.get("prevalence", ""),
            "symptom_count": len(disease.get("symptoms", [])),
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "points": points,
        "clusters": CLUSTER_PROFILES,
        "metrics": {
            "components": CLUSTER_INFO.get("n_components", 0),
            "pca_explained": METRICS.get("pca_explained", []),
            "gmm_iterations": METRICS.get("gmm_iterations", 0),
            "gmm_final_loglik": METRICS.get("gmm_final_loglik", 0),
        },
    })


@bp.get("/samples")
@login_required
def samples():
    """返回三条教学病例，便于一键体验。"""
    # ↓ 取前三例。
    items = []
    # ↓ 逐例。
    for case in CASES[:3]:
        # ↓ 疾病。
        disease = DISEASE_BY_ID.get(case.get("disease_id"), {})
        # ↓ 追加。
        items.append({
            "case_id": case["id"],
            "label_en": disease.get("name_en", case["id"]),
            "label_zh": disease.get("name_zh", case["id"]),
            "age": case.get("age", 30),
            "sex": case.get("sex", "F"),
            "symptoms": case.get("symptoms", []),
            "summary_en": case.get("summary_en", ""),
            "summary_zh": case.get("summary_zh", ""),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全站会话、活跃用户、疾病分布与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Admin only."}), 403
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM dx_sessions", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM dx_sessions", one=True)["c"]
    # ↓ 红旗数。
    red = db.query("SELECT COUNT(*) AS c FROM dx_sessions WHERE red_flag = 1", one=True)["c"]
    # ↓ 疾病分布。
    by_disease = db.query(
        "SELECT top_disease, COUNT(*) AS c FROM dx_sessions GROUP BY top_disease ORDER BY c DESC LIMIT 10")
    # ↓ 附加名称。
    disease_items = []
    # ↓ 逐行。
    for row in by_disease:
        # ↓ 疾病。
        disease = DISEASE_BY_ID.get(row["top_disease"], {})
        # ↓ 追加。
        disease_items.append({"id": row["top_disease"], "name_en": disease.get("name_en", row["top_disease"]),
                              "name_zh": disease.get("name_zh", row["top_disease"]), "count": row["c"]})
    # ↓ 最近会话。
    recent = db.query(
        "SELECT s.id, s.age, s.sex, s.top_disease, s.top_probability, s.red_flag, s.created_at, u.username FROM dx_sessions s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 20")
    # ↓ 附加疾病名。
    for row in recent:
        # ↓ 疾病。
        disease = DISEASE_BY_ID.get(row["top_disease"], {})
        # ↓ 名称。
        row["top_disease_name_en"] = disease.get("name_en", row["top_disease"])
        # ↓ 中文名。
        row["top_disease_name_zh"] = disease.get("name_zh", row["top_disease"])
    # ↓ 平均概率。
    avg = db.query("SELECT AVG(top_probability) AS p FROM dx_sessions", one=True)["p"] or 0
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "red_flags": red,
        "average_probability": round(float(avg), 4),
        "by_disease": disease_items,
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
