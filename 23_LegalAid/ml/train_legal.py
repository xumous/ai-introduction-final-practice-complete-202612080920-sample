# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释与法条文本都需要 UTF-8。
"""
train_legal.py —— 法律援助助手的两类离线模型训练脚本。

本脚本完成三件事：
1. 用 TF-IDF 把 48 条法条转成词向量，再用 LSA（截断 SVD）压缩到低维语义空间，
   保存词表、IDF、SVD 投影矩阵与法条向量，运行时只做一次矩阵乘法即可检索；
2. 生成“案情事实 → 争议议题”的合成训练集，训练一棵 CART 决策树作为规则优先级模型，
   用它把用户勾选的事实映射到最可能的议题，从而给对应法条加权；
3. 用内置示例案情评估检索命中率（hit@1 / hit@3 / hit@5），把指标写进模型 JSON，
   前端“模型卡片”可以直接展示，报告也有可复现的数字。

运行方式：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_legal.py
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读取种子数据、写出模型 JSON。
import os  # ↑ 路径拼接。
import sys  # ↑ 修改模块搜索路径，保证能导入 app 包。

import numpy as np  # ↑ 矩阵运算与向量归一化。

# ↓ 项目根目录：本文件位于 <项目根>/ml/train_legal.py，因此上两级就是项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入 sys.path，否则直接运行脚本时找不到 app 包。
if ROOT not in sys.path:
    # ↓ 插入到最前面，优先级高于脚本所在目录。
    sys.path.insert(0, ROOT)

from app import config  # ↑ 复用平台路径常量。
from app.core import ml as ml_core  # ↑ 决策树、LSA、划分与评估工具。
from app.core import nlp  # ↑ 分词与 TF-IDF 向量化。


def load_json(name: str) -> dict:
    """从 data_seed 读取 JSON；失败时抛出异常，训练脚本必须尽早失败。"""
    # ↓ 拼接绝对路径，避免依赖当前工作目录。
    path = os.path.join(config.SEED_DIR, name)
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 返回解析结果。
        return json.load(fh)


def normalize(matrix: np.ndarray) -> np.ndarray:
    """按行做 L2 归一化，使余弦相似度等价于点积。"""
    # ↓ 复制一份，避免修改调用方数据。
    arr = np.asarray(matrix, dtype=np.float64).copy()
    # ↓ 计算每行模长，keepdims 保持二维形状便于广播。
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    # ↓ 零向量保护：模长小于 1e-12 时替换为 1，避免除零。
    norms[norms < 1e-12] = 1.0
    # ↓ 返回归一化结果。
    return arr / norms


def statute_document(statute: dict) -> str:
    """把一条法条拼成用于检索的文档：标题 + 中英文正文 + 标签 + 证据关键词。"""
    # ↓ 收集文本片段。
    parts = [
        statute.get("heading_zh", ""),  # 中文小标题。
        statute.get("text_zh", ""),  # 中文正文（主要检索依据）。
        statute.get("heading_en", ""),  # 英文小标题。
        statute.get("text_en", ""),  # 英文正文（支持英文提问）。
        " ".join(statute.get("tags", [])),  # 主题标签。
        " ".join(statute.get("issue_tags", [])),  # 议题标签。
    ]
    # ↓ 证据名称也拼进去，用户描述“工资条”“押金收据”时更容易命中。
    for item in statute.get("evidence", []):
        parts.append(item.get("zh", ""))
        parts.append(item.get("en", ""))
    # ↓ 用空格连接。
    return " ".join(parts)


def collect_statutes() -> list[dict]:
    """读取并校验法条库。"""
    # ↓ 读取种子文件。
    payload = load_json("statutes.json")
    # ↓ 取出列表。
    statutes = payload.get("statutes", [])
    # ↓ 至少 40 条，课程要求；不足时直接报错，避免训练出残缺模型。
    if len(statutes) < 40:
        raise RuntimeError("statutes.json must contain at least 40 articles.")
    # ↓ 返回。
    return statutes


def build_retrieval_index(statutes: list[dict], samples: list[dict]) -> dict:
    """训练 TF-IDF + LSA 索引，保存向量与评估指标，返回元数据。"""
    # ↓ 每条法条一个文档。
    docs = [statute_document(s) for s in statutes]
    # ↓ 词表上限 4000，本项目语料很小，实际词表远小于上限。
    tfidf = nlp.TFIDF(min_df=1, max_features=4000)
    # ↓ 训练并得到 L2 归一化的 TF-IDF 矩阵 (n_docs, vocab)。
    tfidf_matrix = tfidf.fit_transform(docs)
    # ↓ 主题数取 24，但不超过文档数减一，避免 SVD 维度不足。
    n_components = min(24, max(2, len(docs) - 1))
    # ↓ LSA 模型。
    lsa = ml_core.LSA(n_components=n_components)
    # ↓ 投影到语义空间。
    lsa_matrix = lsa.fit_transform(tfidf_matrix)
    # ↓ 语义向量归一化，便于余弦相似度。
    lsa_matrix = normalize(lsa_matrix)
    # ↓ 解释能量：前 k 个奇异值平方和 / 中心化矩阵的 Frobenius 范数平方。
    singular = np.asarray(lsa.singular_values, dtype=np.float64)
    # ↓ 中心化矩阵的总能量等于全部奇异值平方和，用 Frobenius 范数计算最直接。
    centered = tfidf_matrix - lsa.mean
    # ↓ 总能量；加一个极小数防止空矩阵除零。
    total_energy = float(np.sum(centered ** 2)) or 1.0
    # ↓ 前 k 个能量占比。
    explained = float(np.sum(singular ** 2) / total_energy)

    # ------------------------------ 检索评估 ------------------------------
    # ↓ 文档 id 顺序与 statutes 一致。
    doc_ids = [s["id"] for s in statutes]
    # ↓ 建立 id 到下标映射，评估时快速定位。
    id_to_index = {sid: i for i, sid in enumerate(doc_ids)}
    # ↓ 命中统计：[hit@1, hit@3, hit@5]。
    hits = [0, 0, 0]
    # ↓ 逐条示例评估。
    for case in samples:
        # ↓ 构造查询：中英文描述 + 议题关键词 + 事实关键词。
        query = " ".join([
            case.get("description_zh", ""),
            case.get("description_en", ""),
            case.get("issue", ""),
        ])
        # ↓ 事实关键词来自 procedures 里的 terms，见下方 enrich_query。
        query += " " + enrich_query(case)
        # ↓ TF-IDF 查询向量。
        q_tfidf = tfidf.transform([query])[0]
        # ↓ LSA 查询向量：中心化后投影再归一化。
        q_lsa = (q_tfidf - lsa.mean) @ lsa.components
        # ↓ 归一化语义向量。
        norm = float(np.linalg.norm(q_lsa))
        # ↓ 零向量保护。
        if norm > 1e-12:
            q_lsa = q_lsa / norm
        # ↓ 融合分数：词面 0.6 + 语义 0.4。
        scores = 0.6 * (tfidf_matrix @ q_tfidf) + 0.4 * (lsa_matrix @ q_lsa)
        # ↓ 按分数从高到低排序。
        order = np.argsort(scores)[::-1]
        # ↓ 排序后的法条 id。
        ranked = [doc_ids[int(i)] for i in order]
        # ↓ 期望命中的法条集合。
        expected = set(case.get("expected_ids", []))
        # ↓ 计算前 k 命中。
        for k in (1, 3, 5):
            # ↓ 只要前 k 中有任意一个期望法条即算命中。
            if expected & set(ranked[:k]):
                hits[(1, 3, 5).index(k)] += 1
    # ↓ 避免除零。
    n_cases = max(1, len(samples))
    # ↓ 命中率。
    hit_rates = {"hit_at_1": round(hits[0] / n_cases, 4), "hit_at_3": round(hits[1] / n_cases, 4),
                 "hit_at_5": round(hits[2] / n_cases, 4)}

    # ------------------------------ 保存索引 ------------------------------
    # ↓ 模型目录必须存在。
    os.makedirs(config.MODEL_DIR, exist_ok=True)
    # ↓ 稀疏矩阵用 npz 保存；docs_tfidf 与 docs_lsa 直接存稠密数组（48×几千，体积可接受）。
    np.savez_compressed(
        os.path.join(config.MODEL_DIR, "legal_index.npz"),
        idf=tfidf.idf.astype(np.float64),
        mean=lsa.mean.astype(np.float64),
        components=lsa.components.astype(np.float64),
        docs_tfidf=tfidf_matrix.astype(np.float64),
        docs_lsa=lsa_matrix.astype(np.float64),
    )
    # ↓ 元数据：词表、文档顺序、主题数、能量与评估。
    meta = {
        "method": "TF-IDF cosine + LSA semantic cosine (0.6 / 0.4)",
        "documents": len(docs),
        "vocabulary": len(tfidf.vocab),
        "n_components": n_components,
        "explained_energy": round(explained, 4),
        "doc_ids": doc_ids,
        "vocab": tfidf.vocab,
        "eval": hit_rates,
        "eval_cases": len(samples),
        "top_terms": top_terms(tfidf, 12),
    }
    # ↓ 写出 JSON。
    with open(os.path.join(config.MODEL_DIR, "legal_index.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    # ↓ 返回给训练汇总。
    return meta


def top_terms(tfidf: nlp.TFIDF, k: int) -> list[dict]:
    """返回 IDF 最高（区分度最强）的词，用于模型卡片展示。"""
    # ↓ 防御：模型未训练。
    if tfidf.idf is None:
        return []
    # ↓ 按 IDF 降序取前 k 个下标。
    order = np.argsort(tfidf.idf)[::-1][:k]
    # ↓ 反转词表：下标 → 词。
    inv = {v: k for k, v in tfidf.vocab.items()}
    # ↓ 组装。
    return [{"term": inv.get(int(i), ""), "idf": round(float(tfidf.idf[int(i)]), 3)} for i in order]


def enrich_query(case: dict) -> str:
    """把示例勾选的事实翻译成中文关键词，提升中文检索命中率。"""
    # ↓ 读取案件类型定义。
    payload = load_json("procedures.json")
    # ↓ 建立事实 key → 关键词文本。
    terms = {}
    for case_type in payload.get("case_types", []):
        for fact in case_type.get("facts", []):
            terms[fact["key"]] = fact["terms"]["zh"] + " " + fact["terms"]["en"]
    # ↓ 拼接示例勾选的事实关键词。
    return " ".join(terms.get(k, k) for k in case.get("facts", []))


# ------------------------------ 规则优先级模型 ------------------------------

# ↓ 领域指示特征：让同一棵树区分劳动与租赁。
DOMAIN_FEATURE = "is_rental"


def feature_keys(case_types: list[dict]) -> list[str]:
    """根据案件类型定义生成统一特征名列表。"""
    # ↓ 劳动关系特征。
    labor_keys = [f["key"] for f in case_types[0]["facts"]]
    # ↓ 租赁关系特征。
    rental_keys = [f["key"] for f in case_types[1]["facts"]]
    # ↓ 领域指示 + 两组事实；顺序固定，训练与推理必须一致。
    return [DOMAIN_FEATURE] + labor_keys + rental_keys


def vectorize_facts(keys: list[str], case_type: str, active: set[str]) -> list[float]:
    """把一组事实转换为 0/1 特征向量；训练与推理共用，避免训练-服务偏差。"""
    # ↓ 第一维：租赁=1，劳动=0。
    row = [1.0 if case_type == "rental" else 0.0]
    # ↓ 其余维：事实是否出现。
    for key in keys[1:]:
        row.append(1.0 if key in active else 0.0)
    # ↓ 返回。
    return row


def synth_dataset(case_types: list[dict], keys: list[str], seed: int = 2026) -> tuple[np.ndarray, list[str], list[str]]:
    """生成“事实组合 → 议题标签”的合成训练集。

    为什么用合成数据：真实法律咨询数据涉及隐私且无法随课程提交；
    议题判定规则本身是领域知识，用带噪声的规则生成样本可以让决策树学到
    “哪些事实组合最支持哪个议题”，同时保留可解释的树结构。
    """
    # ↓ 固定随机种子，保证可复现。
    rng = np.random.default_rng(seed)
    # ↓ 特征行。
    rows = []
    # ↓ 标签。
    labels = []
    # ↓ 每个议题生成 40 条。
    per_issue = 40
    # ↓ 逐个案件类型。
    for case_type in case_types:
        # ↓ 该类型的事实 key 集合，用于制造同域噪声。
        domain_facts = {f["key"] for f in case_type["facts"]}
        # ↓ 逐个议题。
        for issue in case_type["issues"]:
            # ↓ “其他/一般”议题没有稳定的事实组合，不参与优先级模型训练。
            if str(issue.get("model_label", "")).endswith("_general"):
                continue
            # ↓ 议题核心事实。
            core = set(issue["fact_keys"])
            # ↓ 生成样本。
            for _ in range(per_issue):
                # ↓ 激活事实集合，从核心事实开始。
                active = set()
                # ↓ 核心事实以 0.94 概率出现；排序后遍历，保证不同进程的哈希种子不会改变训练结果。
                for key in sorted(core):
                    if rng.random() < 0.94:
                        active.add(key)
                # ↓ 同域其它事实以 0.08 概率出现，模拟用户“多勾了几项”；同样排序保证可复现。
                for key in sorted(domain_facts - core):
                    if rng.random() < 0.08:
                        active.add(key)
                # ↓ 以 0.02 概率翻转一项核心事实，模拟误勾或漏勾。
                if core and rng.random() < 0.02:
                    flip = sorted(core)[int(rng.integers(0, len(core)))]
                    if flip in active:
                        active.discard(flip)
                    else:
                        active.add(flip)
                # ↓ 追加特征行与标签。
                rows.append(vectorize_facts(keys, case_type["key"], active))
                labels.append(issue["model_label"])
    # ↓ 返回矩阵与标签。
    return np.asarray(rows, dtype=np.float64), labels, keys


def train_rule_model(case_types: list[dict], keys: list[str]) -> dict:
    """训练决策树并导出为可解释 JSON。"""
    # ↓ 生成数据。
    X, y, _ = synth_dataset(case_types, keys)
    # ↓ 8:2 划分，固定种子。
    X_train, X_test, y_train, y_test = ml_core.train_test_split(X, np.asarray(y), test_size=0.2, seed=42)
    # ↓ 决策树：深度 9 足以表达规则，又不会过深。
    tree = ml_core.DecisionTree(max_depth=9, min_samples=2)
    # ↓ 训练。
    tree.fit(X_train, y_train)
    # ↓ 测试集预测。
    pred = tree.predict(X_test)
    # ↓ 准确率。
    acc = ml_core.accuracy(y_test, pred)
    # ↓ 各类别样本数，写入模型卡片。
    unique, counts = np.unique(y, return_counts=True)
    # ↓ 导出树结构。
    payload = {
        "name": "legal issue priority tree",
        "method": "CART decision tree over binary fact features",
        "features": keys,
        "labels": [str(v) for v in unique],
        "tree": tree.export(),
        "accuracy": round(float(acc), 4),
        "samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "class_distribution": {str(k): int(c) for k, c in zip(unique, counts)},
        "per_class": {},
        "seed": 42,
    }
    # ↓ 逐类计算召回率，便于报告分析。
    for label in unique:
        # ↓ 该类真实样本下标。
        mask = np.asarray(y_test) == label
        # ↓ 数量。
        total = int(mask.sum())
        # ↓ 正确数。
        correct = int((np.asarray(pred)[mask] == label).sum()) if total else 0
        # ↓ 写入召回率。
        payload["per_class"][str(label)] = {"support": total, "correct": correct,
                                            "recall": round(correct / total, 4) if total else 0.0}
    # ↓ 写出 JSON。
    with open(os.path.join(config.MODEL_DIR, "legal_rule_model.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 返回摘要。
    return payload


def main() -> None:
    """训练入口：依次构建索引与规则模型，并打印可核对的指标。"""
    # ↓ 读取法条。
    statutes = collect_statutes()
    # ↓ 读取程序定义（包含案件类型与议题）。
    procedures = load_json("procedures.json")
    # ↓ 案件类型。
    case_types = procedures["case_types"]
    # ↓ 示例案情，用于检索评估。
    samples = load_json("sample_cases.json")["cases"]
    # ↓ 打印开始信息。
    print(f"[1/2] Building TF-IDF + LSA index over {len(statutes)} statutes ...")
    # ↓ 训练索引。
    index_meta = build_retrieval_index(statutes, samples)
    # ↓ 打印索引指标。
    print(
        f"      vocabulary={index_meta['vocabulary']} components={index_meta['n_components']} energy={index_meta['explained_energy']}")
    print(f"      retrieval {index_meta['eval']} on {index_meta['eval_cases']} sample cases")
    # ↓ 打印第二阶段信息。
    print("[2/2] Training the legal issue priority tree ...")
    # ↓ 特征名。
    keys = feature_keys(case_types)
    # ↓ 训练规则模型。
    rule = train_rule_model(case_types, keys)
    # ↓ 打印准确率与样本数。
    print(f"      accuracy={rule['accuracy']} samples={rule['samples']} labels={len(rule['labels'])}")
    # ↓ 打印模型文件位置。
    print("Models written to:", config.MODEL_DIR)


# ↓ 直接运行脚本时执行训练；被导入时不执行。
if __name__ == "__main__":
    # ↓ 调用入口。
    main()
