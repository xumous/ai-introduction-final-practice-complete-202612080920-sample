# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本包含中文注释与中文指标说明，统一使用 UTF-8。
"""
train_rag.py —— DocRAG 的离线索引构建与检索评估脚本。

运行方式（在项目根目录执行）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_rag.py

脚本完成四件事：
1. 读取 data_seed/handbook.json，把 47 个章节切成带重叠的句子块；
2. 用与运行时完全相同的 app/rag.py 构建 TF-IDF + BM25 + LSA 索引；
3. 在 data_seed/qa_seed.json 的 20 道题上评估 Recall@1/3/5、MRR 与答案术语命中率；
4. 用 6 个“知识库外”的问题验证拒答（幻觉防护）是否生效。

产物（全部放在 models/）：
- rag_index.json   —— 块元数据、词表、IDF、切分与融合参数（可读、可复现实验）；
- rag_vectors.npz  —— TF-IDF 矩阵、LSA 投影矩阵、SVD 分量（运行时可直接加载）；
- rag_meta.json    —— 评估指标、知识库统计、逐题结果与训练时间（前端“方法”页展示）。

为什么训练与运行时共用 app/rag.py：
如果两边各写一套切分或打分逻辑，离线指标就无法代表线上效果；
共用同一份实现，保证“报告里的数字”与“界面上看到的结果”一致。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写 JSON 数据与模型文件。
import os  # ↑ 拼接项目路径。
import sys  # ↑ 把项目根目录加入模块搜索路径。
from datetime import datetime, timezone  # ↑ 生成训练时间戳。

import numpy as np  # ↑ 保存矩阵、统计均值与评估指标。

# ↓ 项目根目录：本脚本位于 <root>/ml/，向上一级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↑ 例如 C:\...\projects\29_DocRAG。
# ↓ 把根目录插入搜索路径首位，保证 `from app import ...` 能找到包。
sys.path.insert(0, ROOT)

from app import config  # ↑ 复用平台的路径常量（SEED_DIR / MODEL_DIR）。
from app import rag  # ↑ 复用业务算法：切分、索引、抽取答案。
from app.core import nlp  # ↑ 分词工具，用于统计块长度与答案命中。


def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值。"""
    # ↓ try 包裹，任何异常都退化为默认值。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认。
        return default


def _now_iso() -> str:
    """返回 UTC ISO 时间字符串，写入模型元数据。"""
    # ↓ 统一使用 UTC，避免不同时区训练结果的时间字段不一致。
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_handbook_chunks() -> tuple[dict, list[dict]]:
    """读取手册并为每个章节切块，返回 (手册元信息, 块列表)。"""
    # ↓ 读取手册。
    handbook = _load_json(os.path.join(config.SEED_DIR, "handbook.json"), {})
    # ↓ 章节列表。
    sections = handbook.get("sections") or []
    # ↓ 文档标题。
    document_title = handbook.get("title_en") or "Networking Protocol Handbook"
    # ↓ 块列表。
    chunks: list[dict] = []
    # ↓ 逐章节切分。
    for index, section in enumerate(sections, 1):
        # ↓ 复用运行时切分函数，保证块边界完全一致。
        section_chunks = rag.chunks_for_section(0, index, section)
        # ↓ 补上文档标题，引用中需要展示“来自哪本手册”。
        for chunk in section_chunks:
            chunk["document_title"] = document_title
        # ↓ 合并。
        chunks.extend(section_chunks)
    # ↓ 返回。
    return handbook, chunks


def evaluate_retrieval(index: rag.RagIndex, qa_items: list[dict]) -> dict:
    """评估检索与答案质量：Recall@k、MRR、术语命中率。"""
    # ↓ 每题结果。
    per_question: list[dict] = []
    # ↓ 指标累加器。
    recall_1 = 0.0
    recall_3 = 0.0
    recall_5 = 0.0
    reciprocal_rank = 0.0
    term_hits = 0
    term_total = 0
    answered = 0
    # ↓ 逐题。
    for item in qa_items:
        # ↓ 问题。
        question = str(item.get("question") or "")
        # ↓ 期望章节。
        expected = str(item.get("expected_section") or "")
        # ↓ 检索前 6 个块，足够判断 Recall@5。
        hits = index.retrieve(question, k=6)
        # ↓ 找到期望章节第一次出现的位置。
        rank = 0
        for position, hit in enumerate(hits, 1):
            if hit.get("section_key") == expected:
                rank = position
                break
        # ↓ 累加 recall。
        recall_1 += 1.0 if rank == 1 else 0.0
        recall_3 += 1.0 if 1 <= rank <= 3 else 0.0
        recall_5 += 1.0 if 1 <= rank <= 5 else 0.0
        # ↓ 倒数排名：未召回时为 0。
        reciprocal_rank += (1.0 / rank) if rank else 0.0
        # ↓ 生成答案。
        answer = index.answer(question)
        # ↓ 是否回答（未拒答）。
        if not answer.get("refused"):
            answered += 1
        # ↓ 答案文本：英文与中文都参与命中判断。
        answer_text = (str(answer.get("answer_en") or "") + " " + str(answer.get("answer_zh") or "")).lower()
        # ↓ 期望术语命中。
        expected_terms = [str(term).lower() for term in (item.get("expected_terms") or [])]
        # ↓ 命中的术语列表。
        found_terms = [term for term in expected_terms if term and term in answer_text]
        # ↓ 累加。
        term_hits += len(found_terms)
        term_total += len(expected_terms)
        # ↓ 记录单题结果。
        per_question.append({
            "id": item.get("id", ""),
            "question": question,
            "expected_section": expected,
            "recall_rank": rank,
            "recall_at_1": rank == 1,
            "recall_at_3": 1 <= rank <= 3,
            "recall_at_5": 1 <= rank <= 5,
            "refused": bool(answer.get("refused")),
            "confidence": answer.get("confidence", 0),
            "coverage": answer.get("coverage", 0),
            "best_score": answer.get("best_score", 0),
            "expected_terms": expected_terms,
            "found_terms": found_terms,
            "answer_term_rate": round(len(found_terms) / float(len(expected_terms) or 1), 4),
            "citations": len(answer.get("citations") or []),
            "top_section": hits[0].get("section_key") if hits else "",
        })
    # ↓ 题目数量。
    total = max(1, len(qa_items))
    # ↓ 返回汇总。
    return {
        "questions": len(qa_items),
        "answered": answered,
        "refused": len(qa_items) - answered,
        "recall_at_1": round(recall_1 / total, 4),
        "recall_at_3": round(recall_3 / total, 4),
        "recall_at_5": round(recall_5 / total, 4),
        "mrr": round(reciprocal_rank / total, 4),
        "answer_term_hit_rate": round(term_hits / float(term_total or 1), 4),
        "per_question": per_question,
    }


def evaluate_refusal(index: rag.RagIndex) -> dict:
    """用知识库外的问题验证拒答：全部应被拒绝，否则算幻觉风险。"""
    # ↓ 故意选择手册不可能覆盖的问题（烹饪、体育、地理、生物、医疗、价格）。
    probes = [
        "How do I bake sourdough bread with rye flour?",
        "Who won the 2018 FIFA World Cup final?",
        "What is the capital city of France?",
        "Explain how photosynthesis works in plant leaves.",
        "How do I treat a broken toe at home?",
        "What is the current price of a Tesla Model 3?",
    ]
    # ↓ 逐题结果。
    items: list[dict] = []
    # ↓ 拒答计数。
    refused = 0
    # ↓ 遍历。
    for question in probes:
        # ↓ 运行完整问答。
        answer = index.answer(question)
        # ↓ 统计。
        if answer.get("refused"):
            refused += 1
        # ↓ 记录。
        items.append({
            "question": question,
            "refused": bool(answer.get("refused")),
            "reason": answer.get("refusal_reason", ""),
            "confidence": answer.get("confidence", 0),
            "best_score": answer.get("best_score", 0),
        })
    # ↓ 返回。
    return {
        "probes": len(probes),
        "refused": refused,
        "refusal_accuracy": round(refused / float(len(probes) or 1), 4),
        "items": items,
    }


def save_artifacts(index: rag.RagIndex, handbook: dict, chunks: list[dict], metrics: dict, refusal: dict) -> dict:
    """把索引、向量与指标写入 models/，返回写出的文件路径。"""
    # ↓ 确保 models 目录存在。
    os.makedirs(config.MODEL_DIR, exist_ok=True)
    # ↓ 块长度统计。
    token_counts = [int(chunk.get("tokens") or len(nlp.tokenize(chunk.get("text") or ""))) for chunk in chunks]
    # ↓ 知识库统计。
    stats = {
        "documents": 1,
        "sections": len(handbook.get("sections") or []),
        "chunks": len(chunks),
        "vocabulary": len(index.vocab),
        "avg_tokens_per_chunk": round(float(np.mean(token_counts)) if token_counts else 0.0, 2),
        "min_tokens": int(min(token_counts)) if token_counts else 0,
        "max_tokens": int(max(token_counts)) if token_counts else 0,
        "avg_chunks_per_section": round(len(chunks) / float(max(1, len(handbook.get("sections") or []))), 2),
        "lsa_components": int(index.lsa.n_components) if index.lsa is not None else 0,
        "chunk_size": rag.CHUNK_SIZE,
        "chunk_overlap": rag.CHUNK_OVERLAP,
    }
    # ↓ 如果有 LSA，补充解释方差比例：奇异值平方 / 总方差。
    if index.lsa is not None:
        # ↓ 去中心化矩阵。
        centered = index.matrix - index.lsa.mean
        # ↓ 总平方和。
        total_variance = float(np.sum(centered ** 2)) or 1.0
        # ↓ 解释方差比例之和。
        stats["lsa_explained"] = round(float(np.sum(np.asarray(index.lsa.singular_values) ** 2) / total_variance), 4)
    # ↓ 参数卡片：前端“方法”页原样展示。
    config_payload = {
        "chunk_size": rag.CHUNK_SIZE,
        "chunk_overlap": rag.CHUNK_OVERLAP,
        "tfidf_weight": rag.TFIDF_WEIGHT,
        "bm25_weight": rag.BM25_WEIGHT,
        "hybrid_weight": rag.HYBRID_WEIGHT,
        "lsa_weight": rag.LSA_WEIGHT,
        "candidate_k": rag.CANDIDATE_K,
        "evidence_k": rag.EVIDENCE_K,
        "min_answer_score": rag.MIN_ANSWER_SCORE,
        "min_answer_coverage": rag.MIN_ANSWER_COVERAGE,
        "tfidf": {"min_df": 1, "max_features": 6000, "norm": "l2"},
        "bm25": {"k1": 1.5, "b": 0.75},
    }
    # ↓ 索引 JSON：块元数据 + 词表 + IDF + 文档信息。
    index_payload = {
        "version": 1,
        "kind": "hybrid_bm25_tfidf_lsa",
        "trained_at": _now_iso(),
        "config": config_payload,
        "documents": [{
            "id": 0,
            "title": handbook.get("title_en") or "Networking Protocol Handbook",
            "title_zh": handbook.get("title_zh") or "",
            "source": "handbook.json",
        }],
        "chunks": chunks,
        "vocab": list(index.vocab.keys()),
        "idf": [round(float(value), 6) for value in index.idf],
    }
    # ↓ 写索引。
    index_path = os.path.join(config.MODEL_DIR, "rag_index.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；不缩进以减小文件体积（块很多）。
        json.dump(index_payload, fh, ensure_ascii=False)
    # ↓ 向量文件：TF-IDF 矩阵、LSA 投影矩阵、均值与分量。
    vectors: dict = {
        "tfidf": np.asarray(index.matrix, dtype=np.float32),
    }
    # ↓ LSA 存在时保存投影与分量。
    if index.lsa is not None:
        vectors["lsa_matrix"] = np.asarray(index.lsa_matrix, dtype=np.float32)
        vectors["lsa_mean"] = np.asarray(index.lsa.mean, dtype=np.float32)
        vectors["lsa_components"] = np.asarray(index.lsa.components, dtype=np.float32)
        vectors["lsa_singular_values"] = np.asarray(index.lsa.singular_values, dtype=np.float32)
    # ↓ 写 npz（压缩，减小 EXE 体积）。
    vectors_path = os.path.join(config.MODEL_DIR, "rag_vectors.npz")
    np.savez_compressed(vectors_path, **vectors)
    # ↓ 元数据：指标 + 统计 + 逐题结果 + 拒答测试。
    meta_payload = {
        "app": "DocRAG",
        "method": "BM25 + TF-IDF hybrid recall, LSA semantic re-ranking, extractive QA with citations",
        "trained_at": _now_iso(),
        "config": config_payload,
        "stats": stats,
        "metrics": metrics,
        "refusal": refusal,
        "seed": 42,
        "notes": "Recall@k and MRR are measured by whether the expected handbook section appears in the top-k retrieved chunks. Answer term hit rate is the fraction of seeded expected terms present in the extractive answer.",
    }
    # ↓ 写指标。
    meta_path = os.path.join(config.MODEL_DIR, "rag_meta.json")
    with open(meta_path, "w", encoding="utf-8") as fh:
        # ↓ 缩进 2 便于老师直接阅读。
        json.dump(meta_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 返回路径。
    return {"index": index_path, "vectors": vectors_path, "meta": meta_path, "stats": stats}


def main() -> None:
    """执行切分、建索引、评估并写出全部产物。"""
    # ↓ 构建块。
    handbook, chunks = build_handbook_chunks()
    # ↓ 构建索引。
    index = rag.RagIndex(chunks)
    # ↓ 读取问题集。
    qa_payload = _load_json(os.path.join(config.SEED_DIR, "qa_seed.json"), {})
    # ↓ 问题列表。
    qa_items = qa_payload.get("items") or []
    # ↓ 评估检索与答案。
    metrics = evaluate_retrieval(index, qa_items)
    # ↓ 评估拒答。
    refusal = evaluate_refusal(index)
    # ↓ 保存产物。
    paths = save_artifacts(index, handbook, chunks, metrics, refusal)
    # ↓ 打印摘要，便于终端确认。
    print("[DocRAG] training complete")
    print("  sections        :", paths["stats"]["sections"])
    print("  chunks          :", paths["stats"]["chunks"])
    print("  vocabulary      :", paths["stats"]["vocabulary"])
    print("  avg tokens/chunk:", paths["stats"]["avg_tokens_per_chunk"])
    print("  LSA components  :", paths["stats"]["lsa_components"])
    print("  Recall@1        :", metrics["recall_at_1"])
    print("  Recall@3        :", metrics["recall_at_3"])
    print("  Recall@5        :", metrics["recall_at_5"])
    print("  MRR             :", metrics["mrr"])
    print("  answer term hit :", metrics["answer_term_hit_rate"])
    print("  refusal accuracy:", refusal["refusal_accuracy"])
    print("  models          :", config.MODEL_DIR)
    # ↓ 列出产物路径。
    for key, path in paths.items():
        # ↓ stats 不是路径，跳过。
        if key == "stats":
            continue
        # ↓ 打印。
        print("  wrote           :", path)


# ↓ 只有直接运行脚本时才执行训练。
if __name__ == "__main__":
    # ↓ 调用主函数。
    main()
