# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码：脚本包含中文注释与中文路径，必须显式声明。
"""
train_paper_reader.py —— 论文阅读助手的离线模型训练 / 预计算脚本。

运行方式（在项目根目录执行）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_paper_reader.py

脚本做四件事：
1. 读取 data_seed/sample_papers.json 与 data_seed/corpus.json，构造“章节 + 背景段落”语料；
2. 在语料上训练 TF-IDF 向量器，并做截断 SVD（LSA），保存词表、IDF、均值、投影矩阵与主题词；
3. 用字符级 N-gram 语言模型在留出段落上计算困惑度，作为语言模型指标；
4. 用内置示例论文的“期望关键词”评估关键词抽取与贡献抽取的命中率，写入 models/model_meta.json。

产物：
- models/paper_lsa.json  —— 全局 LSA 模型与主题词（运行时用于模型卡片与主题先验）
- models/model_meta.json —— 评估指标（文档数、词表、解释方差、困惑度、关键词命中率等）

说明：单篇论文的主题分解会在分析时对该论文的章节重新做一次 TF-IDF + SVD，
这样任意粘贴的新论文也能得到主题；本脚本保存的是领域语料级的全局模型与可复现指标。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入开销。

import json  # ↑ 保存模型与指标 JSON。
import os  # ↑ 拼接项目路径。
import sys  # ↑ 把项目根加入模块搜索路径。
from datetime import datetime, timezone  # ↑ 生成训练时间戳。

import numpy as np  # ↑ SVD、方差与均值计算。

# ↓ 项目根目录：本脚本位于 <root>/ml/，向上一级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录插入搜索路径首位，保证 `from app import ...` 能找到包。
sys.path.insert(0, ROOT)

from app import config, domain  # ↑ 复用业务层的数据清洗、分节与完整分析管线。
from app.core import ml, nlp  # ↑ 复用平台的 LSA 与字符级 N-gram 实现。


def _load(path: str, default):
    """安全读取 JSON；失败时返回默认值。"""
    # ↓ try 包裹。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认。
        return default


# ↓ 读取示例论文。
SAMPLES = _load(os.path.join(config.SEED_DIR, "sample_papers.json"), [])
# ↓ 读取背景知识语料。
CORPUS = _load(os.path.join(config.SEED_DIR, "corpus.json"), [])
# ↓ 输出目录：models/ 可能尚不存在，先创建。
os.makedirs(config.MODEL_DIR, exist_ok=True)


def build_training_documents() -> tuple[list[str], list[dict]]:
    """构造训练语料：示例论文的非参考文献章节 + 背景知识段落。"""
    # ↓ 文档列表。
    documents = []
    # ↓ 每篇论文的统计，用于报告。
    paper_stats = []
    # ↓ 遍历示例论文。
    for sample in SAMPLES:
        # ↓ 清洗正文。
        text = domain._clean_text(sample.get("text", ""))
        # ↓ 分节。
        sections = domain._segment_sections(text)
        # ↓ 统计有效章节。
        usable = 0
        # ↓ 遍历章节。
        for section in sections:
            # ↓ 排除参考文献与过短章节。
            if section["role"] == "references" or section["words"] < 8:
                continue
            # ↓ 加入语料。
            documents.append(section["text"])
            # ↓ 计数。
            usable += 1
        # ↓ 记录统计。
        paper_stats.append({
            "key": sample.get("key", ""),
            "title": sample.get("title", ""),
            "sections": len(sections),
            "usable_sections": usable,
            "words": domain._word_count(text),
        })
    # ↓ 加入背景段落。
    for item in CORPUS:
        # ↓ 兼容字符串与字典两种结构。
        text = item if isinstance(item, str) else (item.get("text") or item.get("content") or "")
        # ↓ 非空才加入。
        if text and len(text) >= 40:
            documents.append(str(text))
    # ↓ 返回。
    return documents, paper_stats


def train_global_lsa(documents: list[str]) -> dict:
    """在全部语料上训练 TF-IDF + LSA，并返回可 JSON 序列化的模型。"""
    # ↓ 训练 TF-IDF。
    vectorizer = nlp.TFIDF(min_df=1, max_features=3000)
    # ↓ 矩阵。
    matrix = vectorizer.fit_transform(documents)
    # ↓ 反向词表。
    reverse = {index: term for term, index in vectorizer.vocab.items()}
    # ↓ 主题数：10 个，但不能超过特征数与文档数减一。
    k = max(2, min(10, matrix.shape[1], len(documents) - 1))
    # ↓ 训练 LSA。
    lsa = ml.LSA(n_components=k)
    # ↓ 投影。
    projection = lsa.fit_transform(matrix)
    # ↓ 中心化矩阵。
    centered = matrix - matrix.mean(axis=0)
    # ↓ 总方差。
    total_variance = float(np.sum(centered ** 2)) or 1.0
    # ↓ 各主题解释方差比例。
    ratios = (np.asarray(lsa.singular_values, dtype=np.float64) ** 2) / total_variance
    # ↓ 主题词。
    theme_terms = []
    # ↓ 逐成分。
    for component_index in range(lsa.components.shape[1]):
        # ↓ 载荷。
        loadings = lsa.components[:, component_index]
        # ↓ 取绝对值前 20。
        order = np.argsort(np.abs(loadings))[::-1][:20]
        # ↓ 词列表。
        terms = []
        # ↓ 遍历。
        for col in order:
            # ↓ 词。
            term = reverse.get(int(col), "")
            # ↓ 过滤噪声。
            if not domain._valid_term(term):
                continue
            # ↓ 去重。
            if term in terms:
                continue
            # ↓ 追加。
            terms.append(term)
            # ↓ 最多 5 个。
            if len(terms) >= 5:
                break
        # ↓ 保存。
        theme_terms.append(terms)
    # ↓ 组装模型。
    model = {
        "kind": "tfidf_lsa",
        "documents": len(documents),
        "vocabulary": len(vectorizer.vocab),
        "components": int(k),
        "explained": round(float(np.sum(ratios)), 6),
        "component_ratios": [round(float(value), 6) for value in ratios],
        "singular_values": [round(float(value), 6) for value in np.asarray(lsa.singular_values, dtype=np.float64)],
        "theme_terms": theme_terms,
        "vocab": {term: int(index) for term, index in vectorizer.vocab.items()},
        "idf": [round(float(value), 6) for value in np.asarray(vectorizer.idf, dtype=np.float64)],
        "mean": [round(float(value), 6) for value in np.asarray(lsa.mean, dtype=np.float64)],
        "components_matrix": [[round(float(value), 6) for value in row] for row in
                              np.asarray(lsa.components, dtype=np.float64)],
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": 42,
        "note": "Global corpus-level LSA. Per-paper themes are re-fitted from the paper's own sections at analysis time.",
    }
    # ↓ 返回。
    return model


def _stem(word: str) -> str:
    """极简词干化：去掉常见英文后缀，让 trajectories/trajectory 等变体可以匹配。"""
    # ↓ 统一小写。
    word = word.lower().strip()
    # ↓ 按长度从长到短尝试后缀。
    for suffix in (
            "ization", "isation", "ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "es", "ed", "s",
            "ly", "al"):
        # ↓ 去掉后至少保留 4 个字符才安全。
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            # ↓ 返回词干。
            return word[: -len(suffix)]
    # ↓ 没有后缀变化。
    return word


def _term_matches(expected: str, extracted: str) -> bool:
    """判断预期术语与抽取术语是否等价：子串、词干或前缀相近都算命中。"""
    # ↓ 小写。
    expected = expected.lower().strip()
    # ↓ 小写。
    extracted = extracted.lower().strip()
    # ↓ 双向子串直接命中。
    if expected in extracted or extracted in expected:
        return True
    # ↓ 词干相同也命中。
    if _stem(expected) == _stem(extracted):
        return True
    # ↓ 多词术语逐词比较：只要核心词干相同即可。
    for left in expected.replace("-", " ").split():
        # ↓ 词干。
        left_stem = _stem(left)
        # ↓ 太短的核心词不参与模糊匹配。
        if len(left_stem) < 5:
            continue
        # ↓ 遍历抽取术语的词。
        for right in extracted.replace("-", " ").split():
            # ↓ 前缀相同且长度接近，视为同一词族。
            if _stem(right).startswith(left_stem) or left_stem.startswith(_stem(right)):
                return True
    # ↓ 都不匹配。
    return False


def evaluate(samples: list[dict]) -> dict:
    """用示例论文的期望关键词评估关键词与贡献抽取质量。"""
    # ↓ 每篇论文的结果。
    per_paper = []
    # ↓ 关键词命中率列表。
    keyword_rates = []
    # ↓ 贡献覆盖列表。
    contribution_rates = []
    # ↓ 遍历示例。
    for sample in samples:
        # ↓ 标题与正文。
        title = sample.get("title", "Untitled")
        authors = sample.get("authors", "")
        venue = sample.get("venue", "")
        text = sample.get("text", "")
        # ↓ 运行完整分析。
        analysis = domain.analyze_document(title, authors, text, venue)
        # ↓ 预期关键词。
        expected = [str(item).lower() for item in sample.get("expected_keywords", [])]
        # ↓ 抽取到的关键词（前 12）。
        extracted = [item["term"].lower() for item in analysis.get("keywords", [])]
        # ↓ 命中计数。
        hit_terms = []
        # ↓ 逐个预期词。
        for expected_term in expected:
            # ↓ 词干/子串双向匹配：允许短语与单词互相包含。
            matched = any(_term_matches(expected_term, term) for term in extracted)
            # ↓ 命中记录。
            if matched:
                hit_terms.append(expected_term)
        # ↓ 关键词召回率。
        keyword_rate = len(hit_terms) / float(len(expected) or 1)
        # ↓ 贡献文本。
        contribution_text = " ".join(item.get("text", "") for item in analysis.get("contributions", [])).lower()
        # ↓ 贡献覆盖：预期关键词有多少出现在贡献句里。
        covered = [term for term in expected if term in contribution_text]
        # ↓ 覆盖率。
        contribution_rate = len(covered) / float(len(expected) or 1)
        # ↓ 记录单篇结果。
        per_paper.append({
            "key": sample.get("key", ""),
            "title": title,
            "sections": analysis.get("stats", {}).get("sections", 0),
            "words": analysis.get("stats", {}).get("words", 0),
            "expected_keywords": expected,
            "extracted_keywords": extracted,
            "keyword_hits": hit_terms,
            "keyword_hit_rate": round(keyword_rate, 4),
            "contribution_hit_rate": round(contribution_rate, 4),
            "confidence": analysis.get("confidence", 0),
            "contributions": len(analysis.get("contributions", [])),
            "method_steps": analysis.get("method", {}).get("step_count", 0),
        })
        # ↓ 收集。
        keyword_rates.append(keyword_rate)
        contribution_rates.append(contribution_rate)
    # ↓ 返回汇总。
    return {
        "samples": per_paper,
        "keyword_hit_rate": round(float(np.mean(keyword_rates)) if keyword_rates else 0.0, 4),
        "contribution_hit_rate": round(float(np.mean(contribution_rates)) if contribution_rates else 0.0, 4),
    }


def ngram_metric() -> dict:
    """用留出段落评估字符级 N-gram 语言模型（训练前 80%，测试后 20%）。"""
    # ↓ 段落列表。
    paragraphs = []
    # ↓ 遍历语料。
    for item in CORPUS:
        # ↓ 兼容结构。
        text = item if isinstance(item, str) else (item.get("text") or "")
        # ↓ 非空加入。
        if text:
            paragraphs.append(text)
    # ↓ 少于 5 段时全部用于训练与评估。
    split = max(1, int(len(paragraphs) * 0.8))
    # ↓ 训练文本。
    train_text = "\n".join(paragraphs[:split])
    # ↓ 测试文本。
    test_text = "\n".join(paragraphs[split:]) or train_text
    # ↓ 训练字符 3-gram。
    model = nlp.CharNGram(n=3).train(train_text)
    # ↓ 困惑度：只取测试文本前 3000 字符控制耗时。
    perplexity = model.perplexity(test_text[:3000])
    # ↓ 返回。
    return {
        "ngram_order": 3,
        "train_docs": split,
        "test_docs": max(0, len(paragraphs) - split),
        "ngram_perplexity": round(float(perplexity), 3),
        "charset": len(model.charset),
    }


def main() -> None:
    """执行训练、评估并写出模型文件。"""
    # ↓ 构造语料。
    documents, paper_stats = build_training_documents()
    # ↓ 训练全局 LSA。
    model = train_global_lsa(documents)
    # ↓ 评估抽取质量。
    evaluation = evaluate(SAMPLES)
    # ↓ 评估语言模型。
    lm = ngram_metric()
    # ↓ 组装元数据。
    meta_payload = {
        "app": "PaperReader",
        "method": "TF-IDF + LSA(SVD) + TextRank + char n-gram + retrieval",
        "corpus_documents": model["documents"],
        "vocabulary": model["vocabulary"],
        "lsa_components": model["components"],
        "lsa_explained": model["explained"],
        "ngram_order": lm["ngram_order"],
        "ngram_perplexity": lm["ngram_perplexity"],
        "ngram_charset": lm["charset"],
        "ngram_train_docs": lm["train_docs"],
        "ngram_test_docs": lm["test_docs"],
        "keyword_hit_rate": evaluation["keyword_hit_rate"],
        "contribution_hit_rate": evaluation["contribution_hit_rate"],
        "samples_evaluated": len(evaluation["samples"]),
        "papers": paper_stats,
        "evaluation": evaluation["samples"],
        "trained_at": model["trained_at"],
        "seed": 42,
        "notes": "Keyword hit rate = fraction of seeded expected terms found in the top-12 extracted keywords. Contribution hit rate = fraction of expected terms that appear in the top-3 contribution quotes.",
    }
    # ↓ 写模型文件。
    with open(os.path.join(config.MODEL_DIR, "paper_lsa.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；indent 便于人工检查。
        json.dump(model, fh, ensure_ascii=False, indent=2)
    # ↓ 写指标文件。
    with open(os.path.join(config.MODEL_DIR, "model_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ 写入。
        json.dump(meta_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 打印摘要，便于在终端确认。
    print("[PaperReader] training complete")
    print("  documents        :", meta_payload["corpus_documents"])
    print("  vocabulary       :", meta_payload["vocabulary"])
    print("  LSA components   :", meta_payload["lsa_components"])
    print("  explained variance:", meta_payload["lsa_explained"])
    print("  keyword hit rate :", meta_payload["keyword_hit_rate"])
    print("  contribution hit :", meta_payload["contribution_hit_rate"])
    print("  n-gram perplexity:", meta_payload["ngram_perplexity"])
    print("  models           :", config.MODEL_DIR)


# ↓ 只有直接运行脚本时才执行训练。
if __name__ == "__main__":
    # ↓ 调用主函数。
    main()
