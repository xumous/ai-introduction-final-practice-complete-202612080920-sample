# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释、法条文本与法律术语都需要 UTF-8。
"""
domain.py —— 法律援助与咨询助手的业务后端。

整体流程（与页面上的四个视图一一对应）：
1. 引导式案情录入：前端提交争议类型、议题、勾选事实、证据、日期与金额；
2. 法条检索：用训练好的 TF-IDF 词向量 + LSA 语义向量做余弦检索，取得候选法条；
3. 谓词规则推理：把“争议类型 + 事实”转成逻辑原子，用 app/core/logic.forward_chain
   推导 applies(法条id)，从而判断条文是否真正适用，并保留推导前提；
4. 规则优先级模型：用决策树把事实映射到最可能的议题，为对应法条加权；
5. 输出：精确引用、适用性理由、维权步骤、证据清单、时间轴与催告函草稿；
6. 咨询记录持久化：列表、详情、删除均做归属校验，关键动作写入审计日志。

免责声明：本模块的所有输出都只是教学演示，不构成法律意见。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期求值。

import json  # ↑ 解析模型、种子数据与咨询结果。
import os  # ↑ 拼接模型与种子文件路径。
import re  # ↑ 判断文本语言（中文/英文）与金额格式化。
from datetime import date, datetime, timedelta  # ↑ 日期解析与时间轴推算。

import numpy as np  # ↑ 向量检索与数组运算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、当前用户与请求对象。

from . import config, db, llm  # ↑ 路径、数据层、离线检索/摘要引擎。
from .auth import login_required  # ↑ 所有业务接口默认要求登录。
from .core import logic, nlp  # ↑ 前向推理、知识图谱、分词与关键词。

# ↓ 业务蓝图：所有接口统一以 /api/domain 开头，与平台接口隔离。
bp = Blueprint("legal_aid", __name__, url_prefix="/api/domain")


# ============================================================
# 一、只读资源加载
# ============================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用至少能启动。"""
    # ↓ try 包裹，避免打包后资源缺失导致整个服务崩溃。
    try:
        # ↓ 显式 UTF-8：Windows 默认编码可能是 GBK。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回调用方给定的默认值。
        return default


# ↓ 法条库：包含 meta（免责声明）与 statutes（法条数组）。
STATUTE_PAYLOAD = _load_json(os.path.join(config.SEED_DIR, "statutes.json"), {"meta": {}, "statutes": []})
# ↓ 法条数组。
STATUTES = STATUTE_PAYLOAD.get("statutes", [])
# ↓ id → 法条，便于 O(1) 查找。
STATUTE_MAP = {s["id"]: s for s in STATUTES}

# ↓ 程序、案件类型、事实与证据定义。
PROCEDURE_PAYLOAD = _load_json(os.path.join(config.SEED_DIR, "procedures.json"),
                               {"case_types": [], "procedures": [], "escalation": {}})
# ↓ 案件类型列表（labor / rental）。
CASE_TYPES = PROCEDURE_PAYLOAD.get("case_types", [])
# ↓ 维权程序列表。
PROCEDURES = PROCEDURE_PAYLOAD.get("procedures", [])
# ↓ 升级到人工帮助的提示。
ESCALATION = PROCEDURE_PAYLOAD.get("escalation", {})

# ↓ 案件类型 id → 定义。
CASE_TYPE_MAP = {ct["key"]: ct for ct in CASE_TYPES}
# ↓ 议题 id → 议题定义（附加所属争议类型）。
ISSUE_MAP = {}
# ↓ 争议类型 → {事实 key: 事实定义}。
FACT_MAPS = {}
# ↓ 争议类型 → {证据 key: 证据定义}。
EVIDENCE_MAPS = {}
# ↓ 逐个案件类型建立索引。
for _ct in CASE_TYPES:
    # ↓ 事实表。
    FACT_MAPS[_ct["key"]] = {f["key"]: f for f in _ct.get("facts", [])}
    # ↓ 证据表。
    EVIDENCE_MAPS[_ct["key"]] = {e["key"]: e for e in _ct.get("evidence", [])}
    # ↓ 议题表。
    for _issue in _ct.get("issues", []):
        # ↓ 复制一份并补上争议类型，避免污染原数据。
        ISSUE_MAP[_issue["key"]] = {**_issue, "dispute_type": _ct["key"]}

# ↓ 催告函模板。
TEMPLATE_PAYLOAD = _load_json(os.path.join(config.SEED_DIR, "templates.json"), {})
# ↓ 催告函主体。
LETTER_TEMPLATE = TEMPLATE_PAYLOAD.get("demand_letter", {})

# ↓ 示例案情：既用于前端一键演示，也用于训练脚本评估。
SAMPLES = _load_json(os.path.join(config.SEED_DIR, "sample_cases.json"), {"cases": []}).get("cases", [])

# ↓ 免责声明：优先读取法条库 meta，缺失时使用兜底文案。
DISCLAIMER = {
    "en": STATUTE_PAYLOAD.get("meta", {}).get("disclaimer_en") or "Educational demo only. This is not legal advice.",
    "zh": STATUTE_PAYLOAD.get("meta", {}).get("disclaimer_zh") or "仅用于教学演示，不构成法律意见。",
}

# ↓ 离线语言模型：用于案情摘要、关键词与实务要点检索。
BRAIN = llm.get_engine("legal_aid", ["corpus.json"])


# ============================================================
# 二、知识图谱
# ============================================================

def _load_graph() -> logic.KnowledgeGraph:
    """从 knowledge_graph.json 构建图对象；文件缺失时返回空图并降级。"""
    # ↓ 读取节点与边。
    data = _load_json(os.path.join(config.SEED_DIR, "knowledge_graph.json"), {"nodes": [], "edges": []})
    # ↓ 创建图。
    kg = logic.KnowledgeGraph()
    # ↓ 逐个节点写入属性。
    for node in data.get("nodes", []):
        # ↓ 以 id 为键，其余字段作为属性。
        attrs = {k: v for k, v in node.items() if k != "id"}
        # ↓ 添加节点。
        kg.add_node(node["id"], **attrs)
    # ↓ 逐条边写入关系与权重。
    for edge in data.get("edges", []):
        # ↓ 添加边；图类自动去重。
        kg.add_edge(edge["source"], edge["target"], edge.get("relation", "related"), float(edge.get("weight", 1.0)))
    # ↓ 返回图。
    return kg


# ↓ 模块级知识图谱。
KG = _load_graph()


def _subgraph_payload(node_id: str, depth: int = 1, limit: int = 24) -> dict:
    """返回以某个法条/概念为中心的子图，供前端 ECharts 渲染。"""
    # ↓ 中心节点不存在时返回空结构。
    if node_id not in KG.nodes:
        return {"focus": node_id, "nodes": [], "edges": []}
    # ↓ 取子图。
    sub = KG.subgraph(node_id, depth=depth)
    # ↓ 节点数可能较多，按优先级与类型截断，保证图表可读。
    nodes = []
    # ↓ 遍历子图节点；subgraph 返回的是带 id 的字典列表。
    for node in sub["nodes"]:
        # ↓ 节点 id。
        nid = node["id"]
        # ↓ 节点属性就是字典本身。
        attrs = node
        # ↓ 组装前端需要的字段。
        nodes.append({
            "id": nid,
            "label_zh": attrs.get("label_zh", nid),
            "label_en": attrs.get("label_en", nid),
            "type": attrs.get("type", "concept"),
            "group": attrs.get("group", ""),
            "priority": attrs.get("priority", 0),
        })
    # ↓ 法条节点优先展示，其次概念与证据。
    nodes.sort(key=lambda n: (
        0 if n["id"] == node_id else 1, 0 if n["type"] == "statute" else 1, -int(n.get("priority") or 0)))
    # ↓ 截断。
    nodes = nodes[:limit]
    # ↓ 保留两端都在截断集合中的边。
    keep = {n["id"] for n in nodes}
    # ↓ 过滤边。
    edges = [e for e in sub["edges"] if e["source"] in keep and e["target"] in keep]
    # ↓ 返回。
    return {"focus": node_id, "nodes": nodes, "edges": edges}


def _related_statutes(statute_id: str, limit: int = 5) -> list[dict]:
    """从知识图谱中找相关法条：优先跨法条引用，其次共享概念。"""
    # ↓ 结果 id。
    ids = []
    # ↓ 直接邻居。
    for nb, relation, _w in KG.neighbors(statute_id, direction="out"):
        # ↓ 只收法条节点，跨引用优先。
        if nb in STATUTE_MAP and nb not in ids:
            ids.append(nb)
    # ↓ 如果不够，再通过共享概念二跳扩展。
    if len(ids) < limit:
        # ↓ 逐个邻居（往往是概念）。
        for nb, _relation, _w in KG.neighbors(statute_id, direction="out"):
            # ↓ 跳过法条邻居。
            if nb in STATUTE_MAP:
                continue
            # ↓ 找指向该概念的其他法条。
            for src, _rel, _wt in KG.neighbors(nb, direction="in"):
                # ↓ 收法条且不重复。
                if src in STATUTE_MAP and src != statute_id and src not in ids:
                    ids.append(src)
                # ↓ 达到上限就停止。
                if len(ids) >= limit:
                    break
            # ↓ 达到上限就停止外层。
            if len(ids) >= limit:
                break
    # ↓ 组装引用信息。
    return [{"id": sid, "citation": _citation(sid)} for sid in ids[:limit]]


# ============================================================
# 三、检索索引
# ============================================================

def _statute_text(statute: dict) -> str:
    """把法条拼成检索文档；必须与 ml/train_legal.py 完全一致。"""
    # ↓ 基础文本。
    parts = [
        statute.get("heading_zh", ""),
        statute.get("text_zh", ""),
        statute.get("heading_en", ""),
        statute.get("text_en", ""),
        " ".join(statute.get("tags", [])),
        " ".join(statute.get("issue_tags", [])),
    ]
    # ↓ 证据名称也参与检索。
    for item in statute.get("evidence", []):
        parts.append(item.get("zh", ""))
        parts.append(item.get("en", ""))
    # ↓ 连接。
    return " ".join(parts)


def _build_fallback_index() -> dict:
    """模型文件缺失时的兜底索引：现训练一个轻量 TF-IDF，不依赖 LSA。"""
    # ↓ 文档。
    docs = [_statute_text(s) for s in STATUTES]
    # ↓ 训练。
    tfidf = nlp.TFIDF(min_df=1, max_features=4000)
    # ↓ 文档矩阵。
    matrix = tfidf.fit_transform(docs)
    # ↓ 返回与正式索引同构的字典。
    return {
        "meta": {"method": "TF-IDF fallback", "documents": len(docs), "vocabulary": len(tfidf.vocab), "n_components": 0,
                 "eval": {}},
        "doc_ids": [s["id"] for s in STATUTES],
        "vocab": tfidf.vocab,
        "idf": tfidf.idf,
        "mean": None,
        "components": None,
        "docs_tfidf": matrix,
        "docs_lsa": None,
    }


def _load_index() -> dict | None:
    """加载训练好的 npz 与 JSON；任何一步失败都返回 None 交给兜底。"""
    # ↓ 读取元数据。
    meta = _load_json(os.path.join(config.MODEL_DIR, "legal_index.json"), None)
    # ↓ 元数据缺失。
    if not meta:
        return None
    # ↓ 读取数组。
    try:
        # ↓ 只读加载，不占用文件句柄。
        with np.load(os.path.join(config.MODEL_DIR, "legal_index.npz")) as data:
            # ↓ 逐个取出。
            payload = {
                "meta": meta,
                "doc_ids": meta.get("doc_ids", []),
                "vocab": meta.get("vocab", {}),
                "idf": data["idf"],
                "mean": data["mean"],
                "components": data["components"],
                "docs_tfidf": data["docs_tfidf"],
                "docs_lsa": data["docs_lsa"],
            }
    except Exception:
        # ↓ 模型损坏时降级。
        return None
    # ↓ 校验维度：文档数与词表数必须一致。
    if len(payload["doc_ids"]) != len(STATUTES) or len(payload["vocab"]) != len(payload["idf"]):
        return None
    # ↓ 返回。
    return payload


# ↓ 索引实例；缺失时使用兜底。
INDEX = _load_index() or _build_fallback_index()
# ↓ 法条 id → 矩阵行号。
INDEX_OF = {sid: i for i, sid in enumerate(INDEX["doc_ids"])}


def _query_vectors(text: str) -> tuple[np.ndarray, np.ndarray | None]:
    """把查询文本转成 TF-IDF 向量与 LSA 向量（均已 L2 归一化）。"""
    # ↓ 词表。
    vocab = INDEX["vocab"]
    # ↓ 词频统计。
    counts = {}
    # ↓ 分词。
    tokens = nlp.tokenize(text)
    # ↓ 逐词计数。
    for token in tokens:
        # ↓ 只保留词表内的词。
        if token in vocab:
            # ↓ 累加。
            counts[token] = counts.get(token, 0) + 1
    # ↓ 初始化向量。
    vec = np.zeros(len(vocab), dtype=np.float64)
    # ↓ 文档长度。
    length = max(1, len(tokens))
    # ↓ 填充 TF-IDF。
    for token, count in counts.items():
        # ↓ 下标。
        idx = vocab[token]
        # ↓ 公式与 nlp.TFIDF.transform 一致。
        vec[idx] = (count / length) * float(INDEX["idf"][idx])
    # ↓ L2 归一化。
    norm = float(np.linalg.norm(vec))
    # ↓ 零向量保护。
    if norm > 1e-12:
        vec = vec / norm
    # ↓ LSA 向量：只有正式索引才有。
    lsa_vec = None
    # ↓ 判断是否可用。
    if INDEX.get("components") is not None and INDEX.get("mean") is not None and INDEX.get("docs_lsa") is not None:
        # ↓ 中心化后投影。
        lsa_vec = (vec - INDEX["mean"]) @ INDEX["components"]
        # ↓ 归一化。
        n2 = float(np.linalg.norm(lsa_vec))
        # ↓ 零向量保护。
        if n2 > 1e-12:
            lsa_vec = lsa_vec / n2
        # ↓ 否则置空，避免除零。
        else:
            lsa_vec = None
    # ↓ 返回。
    return vec, lsa_vec


def _base_scores(text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """返回每条法条的 TF-IDF 分数、LSA 分数与融合分数（均与 STATUTES 顺序一致）。"""
    # ↓ 查询向量。
    q_tfidf, q_lsa = _query_vectors(text)
    # ↓ 词面向量。
    tf_scores = INDEX["docs_tfidf"] @ q_tfidf
    # ↓ 语义向量；没有 LSA 时全零。
    if q_lsa is not None and INDEX.get("docs_lsa") is not None:
        # ↓ 点积即余弦。
        lsa_scores = INDEX["docs_lsa"] @ q_lsa
    else:
        # ↓ 零向量。
        lsa_scores = np.zeros_like(tf_scores)
    # ↓ 融合：词面 0.65，语义 0.35。
    fused = 0.65 * tf_scores + 0.35 * lsa_scores
    # ↓ 返回。
    return tf_scores, lsa_scores, fused


# ============================================================
# 四、谓词规则与前向推理
# ============================================================

# ↓ 规则列表：[(前提原子列表, 结论原子)]。
RULES = []
# ↓ 法条 id → 可读的推导前提，用于向用户解释“为什么适用”。
RULE_INFO = {}


def _build_rules() -> None:
    """把每条法条的适用条件编译成谓词规则。

    facts_any 是“或”关系，因此为每个候选事实生成一条独立规则；
    facts_all 是“与”关系，直接放进同一条规则的前提里。
    """
    # ↓ 清空，支持重复调用。
    RULES.clear()
    RULE_INFO.clear()
    # ↓ 逐条法条。
    for statute in STATUTES:
        # ↓ 条件。
        cond = statute.get("conditions", {})
        # ↓ 争议类型列表。
        dispute_types = cond.get("dispute_types") or []
        # ↓ 必须有争议类型，否则规则无法落地。
        if not dispute_types:
            continue
        # ↓ 必须同时满足的事实。
        all_facts = cond.get("facts_all") or []
        # ↓ “任一满足”的事实；为空表示无此条件。
        any_facts = cond.get("facts_any") or []
        # ↓ 每个争议类型单独生成规则。
        for dispute_type in dispute_types:
            # ↓ “或”条件逐个展开。
            for any_fact in (any_facts if any_facts else [None]):
                # ↓ 前提从争议类型开始。
                premises = [logic.Atom("dispute", (dispute_type,))]
                # ↓ 追加“与”事实。
                for fact in all_facts:
                    premises.append(logic.Atom("fact", (fact,)))
                # ↓ 追加“或”事实。
                if any_fact:
                    premises.append(logic.Atom("fact", (any_fact,)))
                # ↓ 结论。
                conclusion = logic.Atom("applies", (statute["id"],))
                # ↓ 加入规则库。
                RULES.append((premises, conclusion))
                # ↓ 可读前提文本。
                text = " ∧ ".join(str(p) for p in premises) + " → " + str(conclusion)
                # ↓ 记录。
                RULE_INFO.setdefault(statute["id"], []).append(text)


# ↓ 导入时编译一次。
_build_rules()


def _forward_applicable(dispute_type: str, facts: set[str]) -> dict:
    """执行前向推理，返回适用法条集合与推导步骤。"""
    # ↓ 初始事实：争议类型与用户勾选的事实。
    fact_atoms = [logic.Atom("dispute", (dispute_type,))]
    # ↓ 逐个事实。
    for fact in facts:
        fact_atoms.append(logic.Atom("fact", (fact,)))
    # ↓ 前向推理，最多 10 轮（本图很浅，通常两轮内收敛）。
    result = logic.forward_chain(RULES, fact_atoms, max_iter=10)
    # ↓ 从字符串事实中解析 applies(id)。
    applied = set()
    # ↓ 遍历全部事实。
    for item in result["facts"]:
        # ↓ 匹配前缀。
        if item.startswith("applies(") and item.endswith(")"):
            # ↓ 取出 id。
            applied.add(item[len("applies("):-1])
    # ↓ 返回。
    return {"applied": applied, "steps": result["steps"], "facts": result["facts"]}


def _condition_reasoning(statute: dict, dispute_type: str, facts: set[str]) -> dict:
    """逐条评估法条条件，生成可读的适用性理由。"""
    # ↓ 结果。
    reasons = []
    # ↓ 是否全部满足。
    ok = True
    # ↓ 条件。
    cond = statute.get("conditions", {})
    # ↓ 争议类型条件。
    types = cond.get("dispute_types") or []
    # ↓ 有要求时评估。
    if types:
        # ↓ 是否命中。
        hit = dispute_type in types
        # ↓ 不命中则整体不适用。
        ok = ok and hit
        # ↓ 当前类型的显示名。
        current_label = CASE_TYPE_MAP.get(dispute_type, {}).get("label", {"zh": dispute_type, "en": dispute_type})
        # ↓ 适用类型的显示名。
        type_labels = [CASE_TYPE_MAP.get(t, {}).get("label", {"zh": t, "en": t}) for t in types]
        # ↓ 记录理由。
        reasons.append({
            "kind": "dispute_type",
            "ok": hit,
            "en": ("Dispute type is " + current_label["en"] + ".") if hit else (
                    "This article applies to " + ", ".join(t["en"] for t in type_labels) + " disputes."),
            "zh": ("争议类型为" + current_label["zh"] + "。") if hit else (
                    "本条适用于" + "、".join(t["zh"] for t in type_labels) + "争议。"),
        })
    # ↓ 必须同时满足的事实。
    for fact in cond.get("facts_all") or []:
        # ↓ 是否出现。
        hit = fact in facts
        # ↓ 累积。
        ok = ok and hit
        # ↓ 事实名称。
        label = _fact_label(fact, dispute_type)
        # ↓ 记录。
        reasons.append({
            "kind": "fact_required",
            "ok": hit,
            "en": ("Fact present: " if hit else "Fact missing: ") + label["en"],
            "zh": ("已具备事实：" if hit else "缺少事实：") + label["zh"],
        })
    # ↓ “任一满足”的事实。
    any_facts = cond.get("facts_any") or []
    # ↓ 有要求时评估。
    if any_facts:
        # ↓ 命中列表。
        hits = [f for f in any_facts if f in facts]
        # ↓ 至少一个。
        hit = bool(hits)
        # ↓ 累积。
        ok = ok and hit
        # ↓ 名称。
        names = " / ".join(_fact_label(f, dispute_type)["en"] for f in any_facts)
        # ↓ 中文名称。
        names_zh = " / ".join(_fact_label(f, dispute_type)["zh"] for f in any_facts)
        # ↓ 记录。
        reasons.append({
            "kind": "fact_any",
            "ok": hit,
            "en": (
                      "At least one triggering fact is present: " if hit else "None of the triggering facts is present: ") + names,
            "zh": ("至少具备一项触发事实：" if hit else "下列触发事实均未勾选：") + names_zh,
        })
    # ↓ 数值门槛（当前法条库未使用，保留扩展能力）。
    for key, threshold in (cond.get("min") or {}).items():
        # ↓ 记录占位理由；实际数值由调用方补充。
        reasons.append({
            "kind": "threshold",
            "ok": True,
            "en": "Numeric threshold " + key + " ≥ " + str(threshold) + " (checked separately).",
            "zh": "数值门槛 " + key + " ≥ " + str(threshold) + "（另行核对）。",
        })
    # ↓ 返回。
    return {"applicable": ok, "reasons": reasons}


def _fact_label(key: str, dispute_type: str) -> dict:
    """读取事实的中英文名称；未知 key 原样返回。"""
    # ↓ 查表。
    item = FACT_MAPS.get(dispute_type, {}).get(key)
    # ↓ 命中则返回标签。
    if item:
        return item["label"]
    # ↓ 兜底。
    return {"en": key, "zh": key}


# ============================================================
# 五、规则优先级模型（决策树）
# ============================================================

# ↓ 规则模型 JSON。
RULE_MODEL = _load_json(os.path.join(config.MODEL_DIR, "legal_rule_model.json"), {})
# ↓ 模型准确率。
RULE_ACCURACY = float(RULE_MODEL.get("accuracy", 0.0))


def _feature_keys() -> list[str]:
    """返回特征名列表；规则模型缺失时按案件类型定义重建，保持顺序一致。"""
    # ↓ 优先使用训练时保存的顺序。
    if RULE_MODEL.get("features"):
        return list(RULE_MODEL["features"])
    # ↓ 兜底：领域指示 + 劳动事实 + 租赁事实。
    keys = ["is_rental"]
    # ↓ 依次追加。
    if CASE_TYPES:
        keys += [f["key"] for f in CASE_TYPES[0].get("facts", [])]
    if len(CASE_TYPES) > 1:
        keys += [f["key"] for f in CASE_TYPES[1].get("facts", [])]
    # ↓ 返回。
    return keys


# ↓ 特征顺序。
FEATURES = _feature_keys()


def _feature_row(dispute_type: str, facts: set[str]) -> list[float]:
    """把事实转成模型输入；与 ml/train_legal.py 的 vectorize_facts 完全一致。"""
    # ↓ 第一维：租赁=1。
    row = [1.0 if dispute_type == "rental" else 0.0]
    # ↓ 其余维。
    for key in FEATURES[1:]:
        row.append(1.0 if key in facts else 0.0)
    # ↓ 返回。
    return row


class TreePredictor:
    """决策树推理器：遍历导出的 JSON 树，返回概率、类别与判断路径。

    直接遍历导出的树而不依赖训练类，好处是模型文件可以独立加载，
    并且可以把每一步特征与阈值返回给前端，满足可解释性要求。
    """

    def __init__(self, payload: dict):
        # ↓ 树根。
        self.root = payload.get("tree", {})
        # ↓ 特征名。
        self.features = payload.get("features", [])
        # ↓ 类别。
        self.labels = payload.get("labels", [])

    def _leaf(self, row: list[float]) -> dict:
        """沿树下行到叶节点。"""
        # ↓ 当前节点。
        node = self.root
        # ↓ 空树保护。
        if not node:
            return {}
        # ↓ 循环直到叶子。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 当前取值；越界按 0 处理。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 左子树或右子树。
            node = node.get("left") if value <= threshold else node.get("right")
            # ↓ 防御空节点。
            if node is None:
                return {}
        # ↓ 返回叶子。
        return node

    def predict_proba(self, row: list[float]) -> dict:
        """返回每个类别的平滑概率。"""
        # ↓ 叶子分布。
        leaf = self._leaf(row)
        # ↓ 分布字典：键为类别字符串。
        dist = leaf.get("distribution", {}) if leaf else {}
        # ↓ 拉普拉斯平滑后的总数。
        total = sum(int(v) for v in dist.values()) + max(1, len(self.labels))
        # ↓ 结果。
        probs = {}
        # ↓ 逐类别。
        for label in self.labels:
            # ↓ 计数。
            count = int(dist.get(str(label), 0))
            # ↓ 平滑概率。
            probs[label] = (count + 1) / total
        # ↓ 归一化。
        s = sum(probs.values()) or 1.0
        # ↓ 返回。
        return {k: round(v / s, 4) for k, v in probs.items()}

    def predict(self, row: list[float]) -> tuple[str, float]:
        """返回最可能的类别与置信度。"""
        # ↓ 概率。
        probs = self.predict_proba(row)
        # ↓ 空标签保护。
        if not probs:
            return "", 0.0
        # ↓ 取最大。
        label = max(probs, key=probs.get)
        # ↓ 返回。
        return label, float(probs[label])


# ↓ 模型实例；文件缺失时为 None。
PREDICTOR = TreePredictor(RULE_MODEL) if RULE_MODEL.get("tree") else None


# ============================================================
# 六、通用工具
# ============================================================

def _citation(statute_id: str) -> dict:
    """返回法条引用的中英文形式。"""
    # ↓ 查表。
    s = STATUTE_MAP.get(statute_id)
    # ↓ 不存在时返回 id。
    if not s:
        return {"zh": statute_id, "en": statute_id}
    # ↓ 组装。
    return {
        "zh": "《" + s["law"] + "》" + s["article"],
        "en": s["law_en"] + ", " + s["article"],
    }


def _citation_text(statute_id: str, locale: str = "zh") -> str:
    """返回单语引用字符串。"""
    # ↓ 取引用。
    c = _citation(statute_id)
    # ↓ 按语言。
    return c["zh"] if locale == "zh" else c["en"]


def _parse_date(value) -> date | None:
    """把 YYYY-MM-DD 字符串解析为日期；失败返回 None。"""
    # ↓ 空值。
    if not value:
        return None
    # ↓ 只取前 10 位，兼容带时间的输入。
    text = str(value).strip()[:10]
    # ↓ 尝试解析。
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    # ↓ 失败。
    except ValueError:
        return None


def _iso(value: date | None) -> str:
    """日期转 ISO 字符串；None 返回空串。"""
    # ↓ 返回。
    return value.strftime("%Y-%m-%d") if value else ""


def _today() -> date:
    """返回本地日期；单独封装便于测试。"""
    # ↓ 返回。
    return date.today()


def _amount(value) -> float:
    """把输入金额转成非负浮点数；非法值返回 0。"""
    # ↓ try 包裹。
    try:
        # ↓ 转 float。
        num = float(value or 0)
    # ↓ 失败。
    except (TypeError, ValueError):
        # ↓ 返回 0。
        return 0.0
    # ↓ 负数归零。
    return max(0.0, num)


def _money(value: float) -> str:
    """金额格式化：人民币符号 + 千分位 + 整数。"""
    # ↓ 四舍五入到整数。
    return "¥" + format(int(round(value)), ",")


def _has_cjk(text: str) -> bool:
    """判断文本是否含中文，用于按界面语言筛选实务要点。"""
    # ↓ 正则匹配 CJK 区间。
    return bool(re.search(r"[\u4e00-\u9fa5]", text or ""))


def _clean_str(value, limit: int = 4000) -> str:
    """清洗用户输入：转字符串、去首尾空白、截断，防止超长请求拖慢分析。"""
    # ↓ 统一处理。
    return str(value or "").strip()[:limit]


def _clean_list(value, allowed: set[str]) -> list[str]:
    """清洗多选列表：只保留白名单内的 key，并去重。"""
    # ↓ 非列表返回空。
    if not isinstance(value, list):
        return []
    # ↓ 结果。
    result = []
    # ↓ 逐个。
    for item in value:
        # ↓ 转字符串。
        key = str(item).strip()
        # ↓ 白名单且未重复。
        if key in allowed and key not in result:
            # ↓ 加入。
            result.append(key)
    # ↓ 返回。
    return result


def _issue_keys(dispute_type: str) -> list[str]:
    """返回某个争议类型下的议题 key 列表。"""
    # ↓ 逐个议题。
    return [i["key"] for i in CASE_TYPE_MAP.get(dispute_type, {}).get("issues", [])]


def _facts_set(dispute_type: str, payload: dict) -> set[str]:
    """把用户勾选事实与自由文本中的关键词合并为事实集合。

    自由文本不做复杂的语义理解，而是用事实定义里的中英文关键词做包含匹配，
    这样即使前端漏勾，只要描述里出现“没签合同”“押金不退”等短语也能触发规则。
    """
    # ↓ 白名单。
    allowed = set(FACT_MAPS.get(dispute_type, {}).keys())
    # ↓ 勾选项。
    facts = set(_clean_list(payload.get("facts"), allowed))
    # ↓ 自由文本：中英文都转小写。
    text = (_clean_str(payload.get("description"), 6000)).lower()
    # ↓ 逐个事实定义。
    for key, item in FACT_MAPS.get(dispute_type, {}).items():
        # ↓ 已经勾选则跳过。
        if key in facts:
            continue
        # ↓ 关键词。
        terms = item.get("terms", {})
        # ↓ 中文关键词直接匹配。
        for term in str(terms.get("zh", "")).split():
            # ↓ 长度太短容易误伤，只匹配两个字符以上。
            if len(term) >= 2 and term in text:
                # ↓ 命中。
                facts.add(key)
                # ↓ 跳出内层。
                break
        # ↓ 已命中则继续下一个事实。
        if key in facts:
            continue
        # ↓ 英文关键词匹配。
        for term in str(terms.get("en", "")).lower().split():
            # ↓ 英文词至少 3 个字符。
            if len(term) >= 3 and term in text:
                # ↓ 命中。
                facts.add(key)
                # ↓ 跳出。
                break
    # ↓ 返回。
    return facts


def _numbers(payload: dict) -> dict:
    """计算用于时间轴与金额展示的派生数值。"""
    # ↓ 日期字段。
    dates = payload.get("dates") or {}
    # ↓ 开始日期。
    start = _parse_date(dates.get("start_date"))
    # ↓ 结束日期。
    end = _parse_date(dates.get("end_date"))
    # ↓ 事件日期。
    incident = _parse_date(dates.get("incident_date"))
    # ↓ 今天。
    today = _today()
    # ↓ 工作天数。
    worked_days = (end or today) - start if start else 0
    # ↓ 转整数天数，负数归零。
    worked_days = max(0, worked_days.days) if start else 0
    # ↓ 距离事件的天数。
    days_since_incident = max(0, (today - incident).days) if incident else 0
    # ↓ 金额字段。
    amounts = payload.get("amounts") or {}
    # ↓ 返回。
    return {
        "start": start,
        "end": end,
        "incident": incident,
        "worked_days": worked_days,
        "days_since_incident": days_since_incident,
        "claim_amount": _amount(amounts.get("claim_amount")),
        "monthly_wage": _amount(amounts.get("monthly_wage")),
        "deposit_amount": _amount(amounts.get("deposit_amount")),
        "rent_amount": _amount(amounts.get("rent_amount")),
        "today": today,
    }


# ============================================================
# 七、案情分析主流程
# ============================================================

def _case_summary(description: str, facts: set[str], dispute_type: str, locale: str) -> list[str]:
    """生成案情摘要：优先 TextRank，文本太短时退回事实列表。"""
    # ↓ 原文。
    text = (description or "").strip()
    # ↓ 足够长时做抽取式摘要。
    if len(text) >= 40:
        # ↓ 摘要两句。
        summary = nlp.textrank_summary(text, top_k=2)
        # ↓ 有结果则返回。
        if summary:
            return summary
    # ↓ 退化：用勾选事实拼一句。
    labels = [_fact_label(f, dispute_type)[locale if locale in ("en", "zh") else "en"] for f in sorted(facts)]
    # ↓ 有事实。
    if labels:
        # ↓ 按语言拼句。
        if locale == "zh":
            return ["用户勾选的主要事实：" + "、".join(labels) + "。"]
        # ↓ 英文。
        return ["Key facts selected by the user: " + ", ".join(labels) + "."]
    # ↓ 都为空。
    return []


def _match_statutes(dispute_type: str, facts: set[str], description: str, issue: dict | None, model_label: str,
                    model_conf: float, applied: set[str], top_k: int = 8) -> list[dict]:
    """检索法条并计算最终得分、适用性与理由。"""
    # ↓ 构造查询：用户描述 + 议题关键词 + 事实关键词。
    parts = [description]
    # ↓ 议题关键词：中英文都加入，兼顾两种界面语言。
    if issue:
        # ↓ 中文。
        parts.append(issue.get("query", {}).get("zh", ""))
        # ↓ 英文。
        parts.append(issue.get("query", {}).get("en", ""))
    # ↓ 事实关键词。
    for fact in facts:
        # ↓ 定义。
        item = FACT_MAPS.get(dispute_type, {}).get(fact)
        # ↓ 存在则加入中英文。
        if item:
            # ↓ 中文。
            parts.append(item.get("terms", {}).get("zh", ""))
            # ↓ 英文。
            parts.append(item.get("terms", {}).get("en", ""))
    # ↓ 拼接查询。
    query = " ".join([p for p in parts if p])
    # ↓ 基础分数。
    tf_scores, lsa_scores, fused = _base_scores(query)
    # ↓ 候选列表。
    candidates = []
    # ↓ 逐条法条。
    for statute in STATUTES:
        # ↓ 只考虑适用于当前争议类型的法条，避免“押金”等共同词把劳动法条带进租赁分析。
        if dispute_type not in (statute.get("conditions", {}).get("dispute_types") or []):
            continue
        # ↓ 行号。
        index = INDEX_OF.get(statute["id"])
        # ↓ 不存在则跳过（理论上不会）。
        if index is None:
            continue
        # ↓ 基础融合分。
        base = float(fused[index])
        # ↓ 条件评估。
        reasoning = _condition_reasoning(statute, dispute_type, facts)
        # ↓ 是否被谓词规则推导为适用。
        applicable = statute["id"] in applied
        # ↓ 议题匹配：用户选择的议题或模型预测的议题。
        issue_tags = statute.get("issue_tags", [])
        # ↓ 命中标记。
        issue_hit = bool(issue and issue["key"] in issue_tags) or bool(model_label and model_label in issue_tags)
        # ↓ 最终分数：基础分 + 适用性 + 议题 + 先验优先级。
        score = base
        # ↓ 适用性加分。
        score += 0.10 if applicable else 0.0
        # ↑ 谓词规则推导出的适用条文更可信。
        score += 0.14 if issue_hit else 0.0
        # ↑ 与当前议题直接相关的条文优先展示。
        score += 0.04 * (float(statute.get("priority", 0)) / 10.0)
        # ↑ 高优先级条文（如二倍工资、违法解除）略微靠前。
        score += 0.06 * model_conf if (model_label and model_label in issue_tags) else 0.0
        # ↑ 模型置信度越高，对应法条加权越明显。
        # ↓ 记录候选。
        candidates.append({
            "statute": statute,
            "index": index,
            "base": base,
            "tfidf": float(tf_scores[index]),
            "lsa": float(lsa_scores[index]),
            "score": score,
            "applicable": applicable,
            "reasoning": reasoning["reasons"],
            "conditions_met": reasoning["applicable"],
            "issue_hit": issue_hit,
        })
    # ↓ 按最终分排序。
    candidates.sort(key=lambda c: c["score"], reverse=True)
    # ↓ 取前 k。
    candidates = candidates[:top_k]
    # ↓ 归一化显示分数：除以最高分，保证落在 0-1。
    max_score = max([c["score"] for c in candidates] or [1.0]) or 1.0
    # ↓ 组装输出。
    matches = []
    # ↓ 逐条。
    for c in candidates:
        # ↓ 法条。
        s = c["statute"]
        # ↓ 证据名称。
        evidence = [item for item in s.get("evidence", [])]
        # ↓ 引用。
        citation = _citation(s["id"])
        # ↓ 组装。
        matches.append({
            "id": s["id"],
            "law": s["law_short"],
            "law_full": s["law"],
            "law_en": s["law_en"],
            "article": s["article"],
            "article_no": s["article_no"],
            "heading": {"zh": s["heading_zh"], "en": s["heading_en"]},
            "text": {"zh": s["text_zh"], "en": s["text_en"]},
            "citation": citation,
            "tags": s.get("tags", []),
            "issue_tags": s.get("issue_tags", []),
            "priority": s.get("priority", 0),
            "score": round(c["score"] / max_score, 4),
            "base_score": round(c["base"], 4),
            "tfidf": round(c["tfidf"], 4),
            "lsa": round(c["lsa"], 4),
            "applicable": c["applicable"],
            "conditions_met": c["conditions_met"],
            "reasoning": c["reasoning"],
            "derivation": (RULE_INFO.get(s["id"]) or [None])[0],
            "issue_match": c["issue_hit"],
            "evidence": evidence,
            "remedies": s.get("remedies", []),
            "related": _related_statutes(s["id"], 4),
        })
    # ↓ 返回。
    return matches


def _action_plan(dispute_type: str, numbers: dict) -> tuple[list[dict], list[dict]]:
    """根据争议类型生成行动方案与时间轴。"""
    # ↓ 结果步骤。
    plan = []
    # ↓ 时间轴。
    timeline = []
    # ↓ 行动步骤从今天起算：用户是现在开始行动，而不是从事件发生日开始。
    action_base = numbers["today"]
    # ↓ 如果用户填写了事件发生日，把它作为时间轴起点，便于核对“已经过去多久”。
    if numbers.get("incident"):
        # ↓ 事件日与今天的差值。
        incident_left = (numbers["incident"] - numbers["today"]).days
        # ↓ 加入时间轴。
        timeline.append({
            "kind": "incident",
            "date": _iso(numbers["incident"]),
            "offset_days": 0,
            "title": {"en": "Incident date", "zh": "事件发生日"},
            "desc": {"en": "The date the dispute arose, as entered by the user.", "zh": "用户填写的争议发生日期。"},
            "status": "today" if incident_left == 0 else ("upcoming" if incident_left > 0 else "past"),
            "days_left": incident_left,
            "procedure": {},
            "articles": [],
        })
    # ↓ 逐个程序。
    for proc in PROCEDURES:
        # ↓ 是否适用于当前争议类型。
        if dispute_type not in proc.get("applies_to", []):
            continue
        # ↓ 程序名称。
        proc_label = proc.get("label", {})
        # ↓ 先加入时效截止日。
        limitation = proc.get("limitation", {})
        # ↓ 天数。
        limit_days = int(limitation.get("days") or 0)
        # ↓ 只有第一个程序加入时效项，避免重复。
        if limit_days and not any(item.get("kind") == "limitation" for item in timeline):
            # ↓ 起算日：事件日优先，否则今天。
            limit_start = numbers.get("incident") or numbers.get("today")
            # ↓ 截止日。
            limit_date = limit_start + timedelta(days=limit_days)
            # ↓ 剩余天数。
            remain = (limit_date - numbers["today"]).days
            # ↓ 加入时间轴。
            timeline.append({
                "kind": "limitation",
                "date": _iso(limit_date),
                "offset_days": limit_days,
                "title": {"en": "Limitation deadline", "zh": "时效截止日"},
                "desc": limitation.get("text", {}),
                "status": "overdue" if remain < 0 else ("urgent" if remain <= 30 else "upcoming"),
                "days_left": remain,
                "procedure": proc_label,
                "articles": [_citation(limitation.get("statute"))] if limitation.get("statute") in STATUTE_MAP else [],
            })
        # ↓ 逐个步骤。
        for step in proc.get("steps", []):
            # ↓ 偏移天数。
            offset = int(step.get("offset_days") or 0)
            # ↓ 推算日期：从今天开始安排行动。
            when = action_base + timedelta(days=offset)
            # ↓ 剩余天数。
            remain = (when - numbers["today"]).days
            # ↓ 关联法条引用。
            articles = [_citation(aid) for aid in step.get("article_ids", []) if aid in STATUTE_MAP]
            # ↓ 行动方案条目。
            plan.append({
                "procedure": proc.get("key"),
                "procedure_label": proc_label,
                "order": len(plan) + 1,
                "title": step.get("title", {}),
                "desc": step.get("desc", {}),
                "offset_days": offset,
                "date": _iso(when),
                "days_left": remain,
                "status": "past" if remain < 0 else ("urgent" if remain <= 14 else "upcoming"),
                "articles": articles,
                "documents": step.get("documents", []),
            })
            # ↓ 时间轴条目：行动方案与时间轴共享同一批步骤。
            timeline.append({
                "kind": "step",
                "date": _iso(when),
                "offset_days": offset,
                "title": step.get("title", {}),
                "desc": step.get("desc", {}),
                "status": "past" if remain < 0 else ("urgent" if remain <= 14 else "upcoming"),
                "days_left": remain,
                "procedure": proc_label,
                "articles": articles,
            })
    # ↓ 时间轴按偏移排序。
    timeline.sort(key=lambda item: item["offset_days"])
    # ↓ 返回。
    return plan, timeline


def _evidence_checklist(issue: dict | None, matches: list[dict], have: set[str], dispute_type: str) -> list[dict]:
    """合并议题证据与命中法条证据，生成带“是否已有”标记的清单。"""
    # ↓ 结果。
    items = []
    # ↓ 已出现的 key。
    seen = set()
    # ↓ 先加入议题推荐证据。
    for key in (issue or {}).get("evidence_keys", []):
        # ↓ 已存在则跳过。
        if key in seen:
            continue
        # ↓ 定义。
        item = EVIDENCE_MAPS.get(dispute_type, {}).get(key)
        # ↓ 存在才加入。
        if item:
            # ↓ 标记。
            seen.add(key)
            # ↓ 追加。
            items.append({
                "key": key,
                "label": item["label"],
                "have": key in have,
                "source": {"zh": "议题推荐", "en": "Issue checklist"},
            })
    # ↓ 再加入命中法条要求的证据。
    for match in matches:
        # ↓ 逐项。
        for ev in match.get("evidence", []):
            # ↓ key。
            key = ev.get("key")
            # ↓ 无 key 或重复则跳过。
            if not key or key in seen:
                continue
            # ↓ 标记。
            seen.add(key)
            # ↓ 追加。
            items.append({
                "key": key,
                "label": {"zh": ev.get("zh", key), "en": ev.get("en", key)},
                "have": key in have,
                "source": match["citation"],
            })
    # ↓ 返回，最多 18 项。
    return items[:18]


def _fill(text: str, mapping: dict) -> str:
    """替换模板占位符 {key}；缺失值保持空串，避免把 None 写进函件。"""
    # ↓ 逐个替换。
    for key, value in mapping.items():
        # ↓ 只替换字符串。
        text = text.replace("{" + key + "}", str(value if value is not None else ""))
    # ↓ 返回。
    return text


def _letter(issue: dict | None, matches: list[dict], facts: set[str], description: str, payload: dict, numbers: dict,
            dispute_type: str) -> dict:
    """按模板生成中英文催告函草稿。"""
    # ↓ 当事人名称。
    claimant = _clean_str(payload.get("claimant"), 60) or ("劳动者" if dispute_type == "labor" else "承租人")
    # ↓ 对方名称。
    respondent = _clean_str(payload.get("respondent"), 80) or ("用人单位" if dispute_type == "labor" else "出租人")
    # ↓ 议题名称。
    dispute_label = (issue or {}).get("label", {"zh": "争议", "en": "dispute"})
    # ↓ 事实摘要：优先用户描述摘要，否则事实列表。
    fact_summary_zh = "".join(_case_summary(description, facts, dispute_type, "zh")).strip() or "详见随附证据。"
    # ↓ 英文摘要。
    fact_summary_en = " ".join(
        _case_summary(description, facts, dispute_type, "en")).strip() or "See the attached evidence."
    # ↓ 引用：取适用条文优先，最多 6 条。
    applicable = [m for m in matches if m["applicable"]] or matches
    # ↓ 中文引用。
    citations_zh = "、".join(m["citation"]["zh"] for m in applicable[:6])
    # ↓ 英文引用。
    citations_en = "; ".join(m["citation"]["en"] for m in applicable[:6])
    # ↓ 请求事项：带金额占位。
    amount_text = _money(numbers.get("claim_amount") or 0)
    # ↓ 逐条生成。
    demands_zh = []
    # ↓ 英文。
    demands_en = []
    # ↓ 取议题请求。
    for demand in (issue or {}).get("demands", []):
        # ↓ 中文替换。
        demands_zh.append(_fill(demand.get("zh", ""), {"claim_amount": amount_text}))
        # ↓ 英文替换。
        demands_en.append(_fill(demand.get("en", ""), {"claim_amount": amount_text}))
    # ↓ 兜底请求。
    if not demands_zh:
        # ↓ 中文。
        demands_zh.append("依法处理本次争议并书面答复。")
        # ↓ 英文。
        demands_en.append("Resolve the dispute according to law and reply in writing.")
    # ↓ 把请求拼成编号列表。
    demands_zh_text = " ".join(str(i + 1) + ". " + d for i, d in enumerate(demands_zh))
    # ↓ 英文。
    demands_en_text = " ".join(str(i + 1) + ". " + d for i, d in enumerate(demands_en))
    # ↓ 模板。
    tpl = LETTER_TEMPLATE
    # ↓ 公共替换表。
    base_map = {"claimant": claimant, "respondent": respondent, "date": _iso(numbers["today"]), "contact": "（请填写）",
                "deadline": "7"}
    # ↓ 中文映射。
    mapping_zh = {**base_map, "dispute": dispute_label.get("zh", "争议"), "facts": fact_summary_zh,
                  "citations": citations_zh, "demands": demands_zh_text}
    # ↓ 英文映射。
    mapping_en = {**base_map, "contact": "(please fill in)", "dispute": dispute_label.get("en", "dispute"),
                  "facts": fact_summary_en, "citations": citations_en, "demands": demands_en_text}

    # ↓ 逐语言生成。
    def render(locale: str, mapping: dict) -> str:
        """渲染一种语言的完整函件。"""
        # ↓ 标题。
        lines = [_fill(tpl.get("title", {}).get(locale, ""), mapping)]
        # ↓ 事由。
        lines.append(_fill(tpl.get("subject", {}).get(locale, ""), mapping))
        # ↓ 收件人。
        lines.append(_fill(tpl.get("salutation", {}).get(locale, ""), mapping))
        # ↓ 正文段落。
        for para in tpl.get("paragraphs", []):
            # ↓ 替换并追加。
            lines.append(_fill(para.get(locale, ""), mapping))
        # ↓ 结尾。
        lines.append(tpl.get("closing", {}).get(locale, ""))
        # ↓ 签名。
        lines.append(_fill(tpl.get("signature", {}).get(locale, ""), mapping))
        # ↓ 页脚免责声明。
        lines.append(tpl.get("footer", {}).get(locale, ""))
        # ↓ 用双换行连接，形成正式函件版式。
        return "\n\n".join([line for line in lines if line])

    # ↓ 返回两种语言。
    return {
        "title": tpl.get("title", {}),
        "subject": {
            "zh": _fill(tpl.get("subject", {}).get("zh", ""), mapping_zh),
            "en": _fill(tpl.get("subject", {}).get("en", ""), mapping_en),
        },
        "zh": render("zh", mapping_zh),
        "en": render("en", mapping_en),
    }


def _guidance_notes(query: str, locale: str) -> list[dict]:
    """从离线语料中检索与当前争议相关的实务要点。"""
    # ↓ 检索 20 条候选，再按语言筛选；候选太少时英文段落可能排不进来。
    hits = BRAIN.retrieve(query, k=20)
    # ↓ 结果。
    notes = []
    # ↓ 逐个。
    for hit in hits:
        # ↓ 文本。
        text = hit.get("text", "")
        # ↓ 中文界面优先中文段落，英文界面优先英文段落。
        if locale == "zh" and not _has_cjk(text):
            continue
        # ↓ 英文界面跳过中文段落。
        if locale != "zh" and _has_cjk(text):
            continue
        # ↓ 追加。
        notes.append({"text": text, "score": hit.get("score", 0)})
        # ↓ 最多两条。
        if len(notes) >= 2:
            break
    # ↓ 返回；如果同语言段落一条都没有，就返回空列表，而不是把另一种语言硬塞给用户。
    return notes


def _public_issue(issue: dict) -> dict:
    """把议题定义裁剪成前端需要的结构。"""
    # ↓ 返回。
    return {
        "key": issue["key"],
        "label": issue["label"],
        "model_label": issue.get("model_label", ""),
        "fact_keys": issue.get("fact_keys", []),
        "evidence_keys": issue.get("evidence_keys", []),
        "demands": issue.get("demands", []),
    }


def run_analysis(body: dict) -> dict:
    """执行一次完整分析，返回可直接 JSON 序列化的结果（不写数据库）。"""
    # ↓ 争议类型。
    dispute_type = str(body.get("dispute_type") or "labor").strip()
    # ↓ 非法类型回退到 labor。
    if dispute_type not in CASE_TYPE_MAP:
        dispute_type = "labor"
    # ↓ 案件类型定义。
    case_type = CASE_TYPE_MAP[dispute_type]
    # ↓ 议题 key。
    issue_key = str(body.get("issue") or "").strip()
    # ↓ 非法议题回退到该类型的“其他”议题。
    if issue_key not in _issue_keys(dispute_type):
        issue_key = "labor_general" if dispute_type == "labor" else "rental_general"
    # ↓ 议题定义。
    issue = ISSUE_MAP.get(issue_key)
    # ↓ 自由描述。
    description = _clean_str(body.get("description"), 6000)
    # ↓ 界面语言。
    locale = "zh" if body.get("locale") == "zh" else "en"
    # ↓ 事实集合：勾选 + 文本关键词。
    facts = _facts_set(dispute_type, body)
    # ↓ 已持有证据。
    evidence_allowed = set(EVIDENCE_MAPS.get(dispute_type, {}).keys())
    # ↓ 证据集合。
    evidence_have = set(_clean_list(body.get("evidence"), evidence_allowed))
    # ↓ 数值。
    numbers = _numbers(body)
    # ↓ 谓词推理。
    inference = _forward_applicable(dispute_type, facts)
    # ↓ 模型预测。
    model_source = "tree"
    # ↓ 有模型时使用决策树。
    if PREDICTOR:
        # ↓ 特征。
        row = _feature_row(dispute_type, facts)
        # ↓ 预测。
        model_label, model_conf = PREDICTOR.predict(row)
    else:
        # ↓ 降级：用用户选择的议题。
        model_label, model_conf = (issue or {}).get("model_label", ""), 0.0
        # ↓ 标记来源。
        model_source = "issue"
    # ↓ 树在事实组合复杂时置信度会明显下降；低于阈值时回退到用户选择的议题，
    #   避免界面出现与用户选择明显冲突的预测。0.5 是经过示例核对的经验阈值。
    if model_conf < 0.5 and issue:
        # ↓ 回退。
        model_label = issue.get("model_label", "")
        # ↓ 标记来源。
        model_source = "issue"
    # ↓ 法条匹配。
    matches = _match_statutes(dispute_type, facts, description, issue, model_label, model_conf, inference["applied"])
    # ↓ 行动方案与时间轴。
    plan, timeline = _action_plan(dispute_type, numbers)
    # ↓ 证据清单。
    checklist = _evidence_checklist(issue, matches, evidence_have, dispute_type)
    # ↓ 催告函。
    letter = _letter(issue, matches, facts, description, body, numbers, dispute_type)
    # ↓ 案情摘要。
    summary = _case_summary(description, facts, dispute_type, locale)
    # ↓ 关键词。
    keywords = nlp.extract_keywords((description + " " + " ".join(_fact_label(f, dispute_type)["zh"] for f in facts)),
                                    top_k=8)
    # ↓ 检索查询：复用匹配阶段的构造方式。
    query_parts = [description, (issue or {}).get("query", {}).get("zh", ""),
                   (issue or {}).get("query", {}).get("en", "")]
    # ↓ 事实关键词。
    for fact in facts:
        # ↓ 定义。
        item = FACT_MAPS.get(dispute_type, {}).get(fact)
        # ↓ 加入。
        if item:
            query_parts.append(item.get("terms", {}).get("zh", ""))
    # ↓ 实务要点。
    notes = _guidance_notes(" ".join([p for p in query_parts if p]), locale)
    # ↓ 适用法条数量。
    applicable_count = sum(1 for m in matches if m["applicable"])
    # ↓ 最高分。
    top_score = matches[0]["score"] if matches else 0.0
    # ↓ 置信度：检索质量 + 适用条文数 + 模型置信度。
    confidence = min(0.95, 0.30 + 0.42 * top_score + 0.06 * min(applicable_count, 3) + 0.12 * model_conf)
    # ↓ 事实展示项。
    fact_items = [
        {"key": key, "label": _fact_label(key, dispute_type), "present": key in facts}
        for key in FACT_MAPS.get(dispute_type, {})
    ]
    # ↓ 证据展示项。
    evidence_items = [
        {"key": key, "label": item["label"], "have": key in evidence_have}
        for key, item in EVIDENCE_MAPS.get(dispute_type, {}).items()
    ]
    # ↓ 图子图中心：最高分法条。
    focus = matches[0]["id"] if matches else ""
    # ↓ 组装结果。
    result = {
        "disclaimer": DISCLAIMER,
        "case": {
            "dispute_type": dispute_type,
            "dispute_label": case_type["label"],
            "issue": issue_key,
            "issue_label": (issue or {}).get("label", {"zh": issue_key, "en": issue_key}),
            "facts": fact_items,
            "evidence": evidence_items,
            "dates": {
                "start_date": _iso(numbers["start"]),
                "end_date": _iso(numbers["end"]),
                "incident_date": _iso(numbers["incident"]),
                "worked_days": numbers["worked_days"],
                "days_since_incident": numbers["days_since_incident"],
            },
            "amounts": {
                "claim_amount": numbers["claim_amount"],
                "monthly_wage": numbers["monthly_wage"],
                "deposit_amount": numbers["deposit_amount"],
                "rent_amount": numbers["rent_amount"],
            },
            "description": description,
            "summary": summary,
            "keywords": keywords,
        },
        "matches": matches,
        "applicable_count": applicable_count,
        "action_plan": plan,
        "timeline": timeline,
        "evidence_checklist": checklist,
        "letter": letter,
        "notes": notes,
        "confidence": round(float(confidence), 4),
        "model": {
            "issue_prediction": model_label,
            "confidence": round(float(model_conf), 4),
            "accuracy": RULE_ACCURACY,
            "source": model_source,
        },
        "inference": {
            "applied": sorted(inference["applied"]),
            "steps": inference["steps"][:12],
            "facts": len(facts),
        },
        "graph": _subgraph_payload(focus, 1) if focus else {"focus": "", "nodes": [], "edges": []},
        "escalation": ESCALATION,
        "generated_at": db.now_iso(),
    }
    # ↓ 返回。
    return result


# ============================================================
# 八、数据库
# ============================================================

# ↓ 业务表：一次分析一条记录；result_json 保存完整结果，列表查询不需要重算。
SCHEMA = """
         -- ↓ 咨询记录表。
         CREATE TABLE IF NOT EXISTS legal_consultations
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
             dispute_type
             TEXT
             NOT
             NULL
             DEFAULT
             'labor',       -- labor / rental
             issue
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 议题 key
             description
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 用户描述
             facts_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 勾选事实
             evidence_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 已有证据
             dates_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 日期
             amounts_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 金额
             top_statute
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最高分法条 id
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 综合置信度
             result_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_legal_consult_user ON legal_consultations(user_id, created_at DESC);
-- ↓ 按争议类型统计。
         CREATE INDEX IF NOT EXISTS idx_legal_consult_type ON legal_consultations(dispute_type); \
         """


def seed(conn) -> None:
    """创建业务表，并在表为空时为 demo 用户写入一条示例咨询（幂等）。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 已有数据则直接返回。
    count = conn.execute("SELECT COUNT(*) FROM legal_consultations").fetchone()[0]
    # ↓ 非空。
    if count:
        return
    # ↓ 找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到就返回。
    if not demo:
        return
    # ↓ 用内置示例生成真实分析结果，保证演示数据与线上逻辑一致。
    sample = next((c for c in SAMPLES if c.get("key") == "labor_double_wage"), (SAMPLES[0] if SAMPLES else None))
    # ↓ 没有示例则返回。
    if not sample:
        return
    # ↓ 构造分析请求体。
    body = {
        "dispute_type": sample["dispute_type"],
        "issue": sample["issue"],
        "facts": sample["facts"],
        "evidence": sample["evidence"],
        "description": sample["description_zh"],
        "dates": sample["dates"],
        "amounts": sample["amounts"],
        "claimant": "Demo Worker",
        "respondent": "Demo Company",
        "locale": "zh",
    }
    # ↓ 执行分析。
    result = run_analysis(body)
    # ↓ 最高分法条。
    top = result["matches"][0]["id"] if result["matches"] else ""
    # ↓ 插入记录。
    conn.execute(
        "INSERT INTO legal_consultations(user_id, dispute_type, issue, description, facts_json, evidence_json, dates_json, amounts_json, top_statute, confidence, result_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            demo[0],
            sample["dispute_type"],
            sample["issue"],
            sample["description_zh"],
            json.dumps(sample["facts"], ensure_ascii=False),
            json.dumps(sample["evidence"], ensure_ascii=False),
            json.dumps(sample["dates"], ensure_ascii=False),
            json.dumps(sample["amounts"], ensure_ascii=False),
            top,
            float(result["confidence"]),
            json.dumps(result, ensure_ascii=False),
            db.now_iso(),
        ),
    )


def _owned_consultation(consultation_id: int) -> dict | None:
    """读取咨询记录并校验归属；管理员可以查看全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM legal_consultations WHERE id = ?", (consultation_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 普通用户只能访问自己的记录。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _parse_result(row: dict) -> dict:
    """把 result_json 解析为字典；损坏时返回空字典。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        return json.loads(row.get("result_json") or "{}")
    # ↓ 失败。
    except Exception:
        # ↓ 返回空。
        return {}


def _history_item(row: dict) -> dict:
    """把数据库行转成历史列表项。"""
    # ↓ 议题标签。
    issue = ISSUE_MAP.get(row.get("issue"), {})
    # ↓ 最高分法条。
    top = STATUTE_MAP.get(row.get("top_statute"))
    # ↓ 返回。
    return {
        "id": row["id"],
        "dispute_type": row["dispute_type"],
        "dispute_label": CASE_TYPE_MAP.get(row["dispute_type"], {}).get("label", {}),
        "issue": row["issue"],
        "issue_label": issue.get("label", {"zh": row["issue"], "en": row["issue"]}),
        "top_statute": row["top_statute"],
        "top_citation": _citation(row["top_statute"]) if top else {"zh": "", "en": ""},
        "confidence": row["confidence"],
        "created_at": row["created_at"],
    }


# ============================================================
# 九、路由
# ============================================================

@bp.get("/case-types")
@login_required
def case_types():
    """返回引导式表单所需的争议类型、议题、事实与证据定义。"""
    # ↓ 逐类型组装。
    items = []
    # ↓ 遍历。
    for ct in CASE_TYPES:
        # ↓ 议题裁剪。
        issues = [_public_issue(i) for i in ct.get("issues", [])]
        # ↓ 追加。
        items.append({
            "key": ct["key"],
            "label": ct["label"],
            "icon": ct.get("icon", "file"),
            "intro": ct.get("intro", {}),
            "issues": issues,
            "facts": [{"key": f["key"], "label": f["label"], "amount_key": f.get("amount_key", "")} for f in
                      ct.get("facts", [])],
            "evidence": [{"key": e["key"], "label": e["label"]} for e in ct.get("evidence", [])],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "disclaimer": DISCLAIMER, "escalation": ESCALATION})


@bp.post("/analyze")
@login_required
def analyze():
    """执行分析，保存咨询记录并返回完整结果。"""
    # ↓ 请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 争议类型校验。
    dispute_type = str(body.get("dispute_type") or "").strip()
    # ↓ 非法类型。
    if dispute_type not in CASE_TYPE_MAP:
        return jsonify({"ok": False, "error": "invalid_type", "message": "Please choose a valid dispute type."}), 400
    # ↓ 描述与勾选至少有一个。
    has_input = bool(_clean_str(body.get("description"))) or bool(body.get("facts"))
    # ↓ 空输入。
    if not has_input:
        return jsonify(
            {"ok": False, "error": "empty", "message": "Please describe the case or tick at least one fact."}), 400
    # ↓ 执行分析。
    result = run_analysis(body)
    # ↓ 最高分法条。
    top = result["matches"][0]["id"] if result["matches"] else ""
    # ↓ 落库。
    consultation_id = db.execute(
        "INSERT INTO legal_consultations(user_id, dispute_type, issue, description, facts_json, evidence_json, dates_json, amounts_json, top_statute, confidence, result_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            g.user["id"],
            result["case"]["dispute_type"],
            result["case"]["issue"],
            result["case"]["description"],
            json.dumps(result["case"]["facts"], ensure_ascii=False),
            json.dumps(body.get("evidence") or [], ensure_ascii=False),
            json.dumps(body.get("dates") or {}, ensure_ascii=False),
            json.dumps(body.get("amounts") or {}, ensure_ascii=False),
            top,
            float(result["confidence"]),
            json.dumps(result, ensure_ascii=False),
            db.now_iso(),
        ),
    )
    # ↓ 审计。
    db.write_audit("legal.analyze",
                   "consultation=" + str(consultation_id) + " type=" + result["case"]["dispute_type"] + " issue=" +
                   result["case"]["issue"])
    # ↓ 返回。
    return jsonify({"ok": True, "consultation_id": consultation_id, "result": result, "created_at": db.now_iso()})


@bp.get("/statutes")
@login_required
def statutes_search():
    """法条检索：支持关键词、法律名称与标签过滤。"""
    # ↓ 关键词。
    query = _clean_str(request.args.get("q"), 200)
    # ↓ 法律过滤。
    law = _clean_str(request.args.get("law"), 40)
    # ↓ 标签过滤。
    tag = _clean_str(request.args.get("tag"), 40)
    # ↓ 候选：先按静态条件过滤。
    candidates = []
    # ↓ 遍历。
    for s in STATUTES:
        # ↓ 法律名称。
        if law and s["law_short"] != law and s["law"] != law:
            continue
        # ↓ 标签。
        if tag and tag not in s.get("tags", []) and tag not in s.get("issue_tags", []):
            continue
        # ↓ 加入。
        candidates.append(s)
    # ↓ 有查询词时按检索分排序。
    scores = {}
    # ↓ 计算基础分。
    if query:
        # ↓ 只取融合分。
        _tf, _lsa, fused = _base_scores(query)
        # ↓ 逐个候选记录分数。
        for s in candidates:
            # ↓ 行号。
            idx = INDEX_OF.get(s["id"])
            # ↓ 记录。
            scores[s["id"]] = float(fused[idx]) if idx is not None else 0.0
        # ↓ 排序。
        candidates.sort(key=lambda s: scores.get(s["id"], 0.0), reverse=True)
        # ↓ 过滤掉零分结果，避免返回无关条文。
        candidates = [s for s in candidates if scores.get(s["id"], 0.0) > 0.005]
    # ↓ 没有查询词时按法律与条号排序。
    else:
        # ↓ 固定法律顺序。
        law_order = {"劳动合同法": 0, "劳动法": 1, "劳动争议调解仲裁法": 2, "民法典": 3}
        # ↓ 排序。
        candidates.sort(key=lambda s: (law_order.get(s["law_short"], 9), s["article_no"]))
    # ↓ 结果。
    items = []
    # ↓ 逐个。
    for s in candidates[:60]:
        # ↓ 摘要：正文前 120 字。
        snippet = s["text_zh"][:120] + ("…" if len(s["text_zh"]) > 120 else "")
        # ↓ 组装。
        items.append({
            "id": s["id"],
            "law": s["law_short"],
            "law_full": s["law"],
            "law_en": s["law_en"],
            "article": s["article"],
            "heading": {"zh": s["heading_zh"], "en": s["heading_en"]},
            "snippet": snippet,
            "tags": s.get("tags", []),
            "issue_tags": s.get("issue_tags", []),
            "score": round(scores.get(s["id"], 0.0), 4) if query else None,
            "priority": s.get("priority", 0),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items), "laws": sorted({s["law_short"] for s in STATUTES}),
                    "disclaimer": DISCLAIMER})


@bp.get("/statutes/<statute_id>")
@login_required
def statute_detail(statute_id: str):
    """返回单条法条详情、示例适用条件与相关知识图谱。"""
    # ↓ 查表。
    s = STATUTE_MAP.get(statute_id)
    # ↓ 不存在。
    if not s:
        return jsonify({"ok": False, "error": "not_found", "message": "Statute not found."}), 404
    # ↓ 证据名称。
    evidence = s.get("evidence", [])
    # ↓ 组装。
    pattern = {
        "dispute_types": s.get("conditions", {}).get("dispute_types", []),
        "facts_all": [{"key": f, "label": _fact_label(f, s["conditions"]["dispute_types"][0])} for f in
                      s.get("conditions", {}).get("facts_all", [])],
        "facts_any": [{"key": f, "label": _fact_label(f, s["conditions"]["dispute_types"][0])} for f in
                      s.get("conditions", {}).get("facts_any", [])],
    }
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "statute": {
            "id": s["id"],
            "law": s["law_short"],
            "law_full": s["law"],
            "law_en": s["law_en"],
            "article": s["article"],
            "article_no": s["article_no"],
            "heading": {"zh": s["heading_zh"], "en": s["heading_en"]},
            "text": {"zh": s["text_zh"], "en": s["text_en"]},
            "citation": _citation(s["id"]),
            "tags": s.get("tags", []),
            "issue_tags": s.get("issue_tags", []),
            "priority": s.get("priority", 0),
            "evidence": evidence,
            "remedies": s.get("remedies", []),
            "pattern": pattern,
            "derivation": RULE_INFO.get(s["id"], []),
        },
        "related": _related_statutes(s["id"], 8),
        "graph": _subgraph_payload(s["id"], 1),
        "disclaimer": DISCLAIMER,
    })


@bp.get("/procedures")
@login_required
def procedures():
    """返回劳动仲裁、劳动诉讼、租赁协商与租赁诉讼的步骤、期限与升级提示。"""
    # ↓ 直接返回只读数据，避免前端硬编码。
    return jsonify({"ok": True, "procedures": PROCEDURES, "escalation": ESCALATION, "disclaimer": DISCLAIMER})


@bp.get("/graph")
@login_required
def graph():
    """返回知识图谱；可用 focus 与 depth 取子图。"""
    # ↓ 中心节点。
    focus = _clean_str(request.args.get("focus"), 80)
    # ↓ 深度：限制在 1-2，避免返回过大。
    try:
        depth = max(1, min(2, int(request.args.get("depth", "1"))))
    # ↓ 非法值回退。
    except ValueError:
        depth = 1
    # ↓ 有中心则取子图。
    if focus:
        # ↓ 子图。
        return jsonify({"ok": True, **_subgraph_payload(focus, depth), "disclaimer": DISCLAIMER})
    # ↓ 全图节点。
    nodes = [
        {
            "id": nid,
            "label_zh": attrs.get("label_zh", nid),
            "label_en": attrs.get("label_en", nid),
            "type": attrs.get("type", "concept"),
            "group": attrs.get("group", ""),
            "priority": attrs.get("priority", 0),
        }
        for nid, attrs in KG.nodes.items()
    ]
    # ↓ 全图边。
    edges = [
        {"source": src, "target": dst, "relation": rel, "weight": w}
        for src, lst in KG.edges.items()
        for dst, rel, w in lst
    ]
    # ↓ 返回。
    return jsonify({"ok": True, "focus": "", "nodes": nodes, "edges": edges, "disclaimer": DISCLAIMER})


@bp.get("/samples")
@login_required
def samples():
    """返回内置示例案情，便于课堂演示。"""
    # ↓ 直接返回。
    return jsonify({"ok": True, "items": SAMPLES, "disclaimer": DISCLAIMER})


@bp.get("/history")
@login_required
def history():
    """列出当前用户的咨询记录；管理员可用 all=1 查看全部。"""
    # ↓ 管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部记录。
        rows = db.query("SELECT * FROM legal_consultations ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 个人记录。
        rows = db.query("SELECT * FROM legal_consultations WHERE user_id = ? ORDER BY id DESC LIMIT 200",
                        (g.user["id"],))
    # ↓ 组装。
    return jsonify({"ok": True, "items": [_history_item(r) for r in rows], "disclaimer": DISCLAIMER})


@bp.get("/history/<int:consultation_id>")
@login_required
def history_detail(consultation_id: int):
    """返回单条咨询的完整结果（含免责声明）。"""
    # ↓ 归属校验。
    row = _owned_consultation(consultation_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Consultation not found."}), 404
    # ↓ 解析结果。
    result = _parse_result(row)
    # ↓ 返回。
    return jsonify({"ok": True, "item": _history_item(row), "result": result, "disclaimer": DISCLAIMER})


@bp.delete("/history/<int:consultation_id>")
@login_required
def history_delete(consultation_id: int):
    """删除一条咨询记录。"""
    # ↓ 归属校验。
    row = _owned_consultation(consultation_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Consultation not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM legal_consultations WHERE id = ?", (consultation_id,))
    # ↓ 审计。
    db.write_audit("legal.delete", "consultation=" + str(consultation_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的使用统计与模型卡片摘要。"""
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM legal_consultations WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 按争议类型。
    by_type = db.query(
        "SELECT dispute_type, COUNT(*) AS c FROM legal_consultations WHERE user_id = ? GROUP BY dispute_type ORDER BY c DESC",
        (g.user["id"],))
    # ↓ 按议题。
    by_issue = db.query(
        "SELECT issue, COUNT(*) AS c FROM legal_consultations WHERE user_id = ? GROUP BY issue ORDER BY c DESC LIMIT 8",
        (g.user["id"],))
    # ↓ 最高频法条。
    top = db.query(
        "SELECT top_statute, COUNT(*) AS c FROM legal_consultations WHERE user_id = ? AND top_statute <> '' GROUP BY top_statute ORDER BY c DESC LIMIT 6",
        (g.user["id"],))
    # ↓ 平均置信度。
    avg = db.query("SELECT AVG(confidence) AS a FROM legal_consultations WHERE user_id = ?", (g.user["id"],), one=True)[
              "a"] or 0
    # ↓ 最近七条。
    recent = db.query("SELECT * FROM legal_consultations WHERE user_id = ? ORDER BY id DESC LIMIT 7", (g.user["id"],))

    # ↓ 议题名称映射。
    def issue_label(key: str) -> dict:
        """返回议题的显示名。"""
        # ↓ 查表。
        item = ISSUE_MAP.get(key, {})
        # ↓ 返回标签或 key。
        return item.get("label", {"zh": key, "en": key})

    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total),
        "avg_confidence": round(float(avg), 4),
        "by_type": [{"key": r["dispute_type"], "label": CASE_TYPE_MAP.get(r["dispute_type"], {}).get("label", {}),
                     "count": int(r["c"])} for r in by_type],
        "by_issue": [{"key": r["issue"], "label": issue_label(r["issue"]), "count": int(r["c"])} for r in by_issue],
        "top_statutes": [{"id": r["top_statute"], "citation": _citation(r["top_statute"]), "count": int(r["c"])} for r
                         in top],
        "recent": [_history_item(r) for r in recent],
        "model": {
            "retrieval": INDEX["meta"].get("method", ""),
            "documents": len(STATUTES),
            "vocabulary": INDEX["meta"].get("vocabulary", len(INDEX["vocab"])),
            "components": INDEX["meta"].get("n_components", 0),
            "explained_energy": INDEX["meta"].get("explained_energy", 0),
            "retrieval_eval": INDEX["meta"].get("eval", {}),
            "rule_accuracy": RULE_ACCURACY,
            "rule_samples": RULE_MODEL.get("samples", 0),
            "rule_labels": len(RULE_MODEL.get("labels", [])),
        },
        "disclaimer": DISCLAIMER,
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：检索索引指标、规则树指标与免责声明。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "retrieval": {
            "method": INDEX["meta"].get("method", ""),
            "documents": len(STATUTES),
            "vocabulary": INDEX["meta"].get("vocabulary", len(INDEX["vocab"])),
            "components": INDEX["meta"].get("n_components", 0),
            "explained_energy": INDEX["meta"].get("explained_energy", 0),
            "eval": INDEX["meta"].get("eval", {}),
            "eval_cases": INDEX["meta"].get("eval_cases", 0),
            "top_terms": INDEX["meta"].get("top_terms", []),
        },
        "rule_model": {
            "method": RULE_MODEL.get("method", ""),
            "accuracy": RULE_ACCURACY,
            "samples": RULE_MODEL.get("samples", 0),
            "labels": RULE_MODEL.get("labels", []),
            "features": RULE_MODEL.get("features", []),
            "class_distribution": RULE_MODEL.get("class_distribution", {}),
            "per_class": RULE_MODEL.get("per_class", {}),
        },
        "graph": {"nodes": len(KG.nodes), "edges": sum(len(v) for v in KG.edges.values())},
        "disclaimer": DISCLAIMER,
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的使用情况与高频法条。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 总咨询数。
    total = db.query("SELECT COUNT(*) AS c FROM legal_consultations", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM legal_consultations", one=True)["c"]
    # ↓ 按类型。
    by_type = db.query(
        "SELECT dispute_type, COUNT(*) AS c FROM legal_consultations GROUP BY dispute_type ORDER BY c DESC")
    # ↓ 按议题。
    by_issue = db.query("SELECT issue, COUNT(*) AS c FROM legal_consultations GROUP BY issue ORDER BY c DESC LIMIT 10")
    # ↓ 高频法条。
    top = db.query(
        "SELECT top_statute, COUNT(*) AS c FROM legal_consultations WHERE top_statute <> '' GROUP BY top_statute ORDER BY c DESC LIMIT 8")
    # ↓ 最近记录。
    recent = db.query(
        "SELECT s.id, s.dispute_type, s.issue, s.top_statute, s.confidence, s.created_at, u.username FROM legal_consultations s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total),
        "active_users": int(users),
        "by_type": [{"key": r["dispute_type"], "count": int(r["c"])} for r in by_type],
        "by_issue": [{"key": r["issue"], "count": int(r["c"])} for r in by_issue],
        "top_statutes": [{"id": r["top_statute"], "citation": _citation(r["top_statute"]), "count": int(r["c"])} for r
                         in top],
        "recent": [
            {"id": r["id"], "dispute_type": r["dispute_type"], "issue": r["issue"], "top_statute": r["top_statute"],
             "confidence": r["confidence"], "created_at": r["created_at"], "username": r["username"]} for r in recent],
        "disclaimer": DISCLAIMER,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
