# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本包含大量中文注释与中文语料，必须用 UTF-8 保存。
"""
train_civics.py —— 训练“课堂思政内容挖掘工具”的轻量主题相关度模型。

本脚本训练并保存三类可解释的统计量，而不是黑箱大模型：
1. TF-IDF 词表与 IDF 权重：从“思政教学语料 + 示例历史文档 + 主题描述 + 人物简介”中统计，
   用于运行时给关键词打分、以及把文档映射成向量；
2. 主题质心向量（centroid）：每个思政主题一段描述文本，向量化后作为该主题的“语义中心”，
   运行时用余弦相似度判断文档更接近哪个主题；
3. 主题关键词表：从质心向量里取出权重最高的词，供界面展示与人工核查。

评估方式：
- 用 5 篇示例文档及其人工标注的主题作为小测试集；
- 计算 Top-1 命中率、Top-2 召回率与 MRR（平均倒数排名）；
- 这些指标会写入模型 JSON，并在前端“模型卡片”中展示，保证结果可复核。

所有计算复用 `app/core/nlp.py` 中的分词与 TF-IDF 实现，保证训练与推理使用完全一致的逻辑。
"""
from __future__ import annotations  # ↑ 延迟类型注解：Python 3.12 启动更快。

import json  # ↑ 读写 JSON 种子与模型文件。
import os  # ↑ 拼接路径、创建 models 目录。
import sys  # ↑ 把项目根目录加入模块搜索路径，才能 import app.core。
import time  # ↑ 生成训练时间戳。
from collections import Counter  # ↑ 统计词频与词表规模。

import numpy as np  # ↑ 向量运算与余弦相似度。

# ↓ 项目根目录：本文件位于 <项目根>/ml/train_civics.py，向上两级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 如果根目录不在 sys.path 中，则插入到最前面，保证 `import app` 能找到项目内的包。
if ROOT not in sys.path:
    # ↓ 插入路径。
    sys.path.insert(0, ROOT)
# ↓ 复用平台自带的 NLP 工具箱，保证训练与业务端分词、TF-IDF 公式完全一致。
from app.core import nlp  # noqa: E402  ↑ E402 表示导入不在文件顶部，这是刻意安排（先改 sys.path）。

# ↓ 种子数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 确保模型目录存在；exist_ok=True 让重复训练不会报错。
os.makedirs(MODEL_DIR, exist_ok=True)


def load_json(filename: str, default):
    """读取 data_seed 下的 JSON；缺失或损坏时返回默认值，保证训练脚本可重复运行。"""
    # ↓ 完整路径。
    path = os.path.join(SEED_DIR, filename)
    # ↓ try 包裹：文件缺失、编码错误、JSON 语法错误都不应让脚本崩溃。
    try:
        # ↓ 以 UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析 JSON 并返回。
            return json.load(fh)
    except Exception as exc:
        # ↓ 打印警告，方便发现种子文件问题。
        print(f"[warn] cannot load {filename}: {exc}")
        # ↓ 返回默认值。
        return default


def collect_corpus(documents, themes, gazetteer, paragraphs):
    """把所有可训练文本汇总成一个列表：语料段落 + 文档正文 + 主题描述 + 人物简介。"""
    # ↓ 结果列表。
    texts = []
    # ↓ 1) 教学语料段落：提供主题词、人物事实与教学表达。
    texts.extend([str(p) for p in paragraphs if str(p).strip()])
    # ↓ 2) 示例文档正文：让 IDF 反映真实文档的用词分布。
    for doc in documents:
        # ↓ 取中文正文。
        text = str(doc.get("text", "")).strip()
        # ↓ 非空才加入。
        if text:
            # ↓ 追加。
            texts.append(text)
    # ↓ 3) 主题描述：为质心提供语义锚点。
    for theme in themes:
        # ↓ 拼接名称、口号、描述与关键词，中英文都加入（英文词会被分词器单独处理）。
        parts = [
            str(theme.get("name_zh", "")),
            str(theme.get("name_en", "")),
            str(theme.get("tagline_zh", "")),
            str(theme.get("description_zh", "")),
            " ".join(theme.get("keywords", [])),
        ]
        # ↓ 追加。
        texts.append(" ".join(parts))
    # ↓ 4) 人物/事件/机构简介：让质心包含实体语义，便于把文档向量拉向正确主题。
    for entity in gazetteer:
        # ↓ 拼接名称、角色与简介。
        parts = [
            str(entity.get("name", "")),
            str(entity.get("role_zh", "")),
            str(entity.get("summary_zh", "")),
        ]
        # ↓ 追加。
        texts.append(" ".join(parts))
    # ↓ 返回文本列表。
    return texts


def theme_documents(themes, gazetteer):
    """为每个主题构造一段“主题描述 + 关联实体简介”的文本，用作质心计算。"""
    # ↓ 结果字典：主题 id -> 文本。
    out = {}
    # ↓ 先建立主题到实体的倒排表。
    by_theme = {theme["id"]: [] for theme in themes}
    # ↓ 遍历实体。
    for entity in gazetteer:
        # ↓ 每个实体可能关联多个主题。
        for tid in entity.get("themes", []):
            # ↓ 只处理已知主题，避免脏数据导致 KeyError。
            if tid in by_theme:
                # ↓ 加入实体名与简介。
                by_theme[tid].append(str(entity.get("name", "")) + " " + str(entity.get("summary_zh", "")))
    # ↓ 逐个主题拼文本。
    for theme in themes:
        # ↓ 主题自身描述。
        parts = [
            str(theme.get("name_zh", "")),
            str(theme.get("name_en", "")),
            str(theme.get("tagline_zh", "")),
            str(theme.get("description_zh", "")),
            " ".join(theme.get("keywords", [])),
        ]
        # ↓ 追加关联实体简介。
        parts.extend(by_theme.get(theme["id"], []))
        # ↓ 合并为一段。
        out[theme["id"]] = " ".join(parts)
    # ↓ 返回。
    return out


def sparse_vector(vector, decimals: int = 5):
    """把稠密向量压成稀疏列表 [[下标, 权重], ...]，显著减小模型 JSON 体积。"""
    # ↓ 只保留大于阈值的分量，噪声权重对余弦相似度影响很小。
    return [[int(i), round(float(v), decimals)] for i, v in enumerate(vector) if float(v) > 1e-6]


def top_keywords_from_vector(vector, index_to_token, top_k: int = 12):
    """从 TF-IDF 向量中取出权重最高的词，过滤单字、纯数字与通用词，返回可读关键词。"""
    # ↓ 通用高频词：它们权重高但无法区分主题，展示时过滤掉。
    generic = {"中国", "成功", "研究", "一号", "学家", "工作", "进行", "可以", "已经", "没有", "这个", "他们", "我们",
               "自己", "一个", "不是", "就是", "以及", "通过", "对于", "因为", "所以", "但是", "而且", "如果", "同时",
               "这些", "那些", "什么", "怎么", "为什么", "如何", "需要", "应该", "能够", "可能", "主要", "重要", "相关",
               "方面", "问题", "时候", "起来", "出来", "进入", "成为", "不能", "不会", "一切", "当时", "后来", "其中",
               "为了"}
    # ↓ 按下标排序（权重从高到低）。
    order = np.argsort(vector)[::-1]
    # ↓ 结果。
    words = []
    # ↓ 遍历排序后的下标。
    for idx in order:
        # ↓ 权重太低时提前结束，避免把噪声词也列出来。
        if float(vector[int(idx)]) <= 1e-6:
            # ↓ 跳出。
            break
        # ↓ 还原成词。
        token = index_to_token.get(int(idx), "")
        # ↓ 过滤：太短、纯数字、通用词不适合展示。
        if len(token) < 2 or token.isdigit() or token in generic:
            # ↓ 跳过。
            continue
        # ↓ 去重后加入。
        if token not in words:
            # ↓ 追加。
            words.append(token)
        # ↓ 数量足够就停止。
        if len(words) >= top_k:
            # ↓ 跳出。
            break
    # ↓ 返回。
    return words


def main() -> int:
    """训练入口：读取种子、拟合 TF-IDF、计算质心、评估并保存模型。"""
    # ↓ 打印分隔线，方便在终端阅读训练日志。
    print("=" * 70)
    # ↓ 打印任务名称。
    print("CivicsMiner · training theme relevance model")
    # ↓ 打印时间。
    print("started:", time.strftime("%Y-%m-%d %H:%M:%S"))
    # ↓ 读取示例文档。
    documents = load_json("documents.json", {"documents": []}).get("documents", [])
    # ↓ 读取主题。
    themes = load_json("themes.json", {"themes": []}).get("themes", [])
    # ↓ 读取词表实体。
    gazetteer = load_json("gazetteer.json", {"entities": []}).get("entities", [])
    # ↓ 读取教学语料。
    paragraphs = load_json("corpus.json", [])
    # ↓ 参数校验：没有主题就无法训练，直接返回错误码。
    if not themes or not documents:
        # ↓ 打印错误。
        print("[error] themes.json or documents.json is empty.")
        # ↓ 返回非零退出码。
        return 1
    # ↓ 汇总训练文本。
    corpus_texts = collect_corpus(documents, themes, gazetteer, paragraphs)
    # ↓ 统计训练语料规模（段落数、字符数、分词数），写入模型卡片。
    total_chars = sum(len(t) for t in corpus_texts)
    # ↓ 分词总数：用于报告“训练规模”。
    total_tokens = sum(len(nlp.tokenize(t)) for t in corpus_texts)
    # ↓ 打印语料规模。
    print(f"[data] {len(corpus_texts)} texts · {total_chars} chars · {total_tokens} tokens")
    # ↓ 构造 TF-IDF 向量化器；min_df=1 表示保留所有出现过的词，max_features 控制词表上限。
    vectorizer = nlp.TFIDF(min_df=1, max_features=8000)
    # ↓ 在汇总语料上拟合词表与 IDF。
    vectorizer.fit(corpus_texts)
    # ↓ 词表大小。
    vocab_size = len(vectorizer.vocab)
    # ↓ 打印词表规模。
    print(f"[model] vocabulary size = {vocab_size}")
    # ↓ 建立“下标 -> 词”的反查表，导出关键词时使用。
    index_to_token = {idx: token for token, idx in vectorizer.vocab.items()}
    # ↓ 为每个主题构造描述文本。
    theme_texts = theme_documents(themes, gazetteer)
    # ↓ 用 TF-IDF 把主题描述转成向量；transform 已做 L2 归一化。
    theme_vectors = {tid: vectorizer.transform([text])[0] for tid, text in theme_texts.items()}
    # ↓ 计算每个主题的 Top 关键词。
    theme_keywords = {}
    # ↓ 逐个主题。
    for theme in themes:
        # ↓ 取主题 id。
        tid = theme["id"]
        # ↓ 取向量。
        vec = theme_vectors[tid]
        # ↓ 提取关键词。
        theme_keywords[tid] = top_keywords_from_vector(vec, index_to_token, top_k=12)
    # ↓ 评估：遍历示例文档。
    top1_hits = 0
    # ↓ Top-2 命中计数。
    top2_hits = 0
    # ↓ 倒数排名之和。
    reciprocal_sum = 0.0
    # ↓ 评估明细，便于在终端核对。
    detail = []
    # ↓ 逐个文档。
    for doc in documents:
        # ↓ 文档向量。
        doc_vec = vectorizer.transform([doc.get("text", "")])[0]
        # ↓ 主题得分：余弦相似度（两个向量都已归一化，点积即余弦）。
        scores = {tid: float(doc_vec @ theme_vectors[tid]) for tid in theme_vectors}
        # ↓ 按分数从高到低排序。
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        # ↓ 人工标注的主题集合。
        gold = set(doc.get("themes", []))
        # ↓ Top-1 是否命中。
        if ranked and ranked[0][0] in gold:
            # ↓ 累加。
            top1_hits += 1
        # ↓ Top-2 是否命中。
        if any(tid in gold for tid, _ in ranked[:2]):
            # ↓ 累加。
            top2_hits += 1
        # ↓ 计算最佳金标准主题的排名（从 1 开始）。
        best_rank = 0
        # ↓ 遍历排名。
        for rank, (tid, _score) in enumerate(ranked, 1):
            # ↓ 找到第一个属于 gold 的主题。
            if tid in gold:
                # ↓ 记录排名。
                best_rank = rank
                # ↓ 跳出。
                break
        # ↓ 若找到，累加倒数排名。
        if best_rank:
            # ↓ MRR 分量。
            reciprocal_sum += 1.0 / best_rank
        # ↓ 记录明细。
        detail.append({
            "document": doc.get("key", ""),
            "gold": list(gold),
            "predicted": [tid for tid, _ in ranked[:3]],
            "scores": {tid: round(score, 4) for tid, score in ranked},
            "best_rank": best_rank,
        })
        # ↓ 打印单篇结果。
        print(f"[eval] {doc.get('key', '?'):<18} gold={sorted(gold)} top3={[tid for tid, _ in ranked[:3]]}")
    # ↓ 文档数量。
    n_docs = max(1, len(documents))
    # ↓ Top-1 命中率。
    top1_accuracy = top1_hits / n_docs
    # ↓ Top-2 召回率。
    top2_recall = top2_hits / n_docs
    # ↓ MRR。
    mrr = reciprocal_sum / n_docs
    # ↓ 打印指标。
    print(f"[metrics] top1_accuracy={top1_accuracy:.3f} top2_recall={top2_recall:.3f} mrr={mrr:.3f}")
    # ↓ 统计每篇文档的 Top 关键词，作为“关键词统计”证据。
    keyword_stats = []
    # ↓ 逐篇。
    for doc in documents:
        # ↓ 文档向量。
        vec = vectorizer.transform([doc.get("text", "")])[0]
        # ↓ 取前 8 个关键词。
        words = top_keywords_from_vector(vec, index_to_token, top_k=8)
        # ↓ 记录。
        keyword_stats.append({"document": doc.get("key", ""), "keywords": words})
        # ↓ 打印。
        print(f"[keywords] {doc.get('key', '?'):<18} {words}")
    # ↓ 组装模型文件。
    model = {
        "name": "civics-theme-tfidf",
        "version": 1,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "description": (
            "TF-IDF vocabulary and IDF weights learned from the civics corpus; "
            "per-theme centroid vectors for cosine relevance; top keywords per theme."
        ),
        "corpus": {
            "texts": len(corpus_texts),
            "documents": len(documents),
            "paragraphs": len(paragraphs),
            "entities": len(gazetteer),
            "themes": len(themes),
            "chars": total_chars,
            "tokens": total_tokens,
        },
        "vocab_size": vocab_size,
        # ↓ 词表：词 -> 下标。
        "vocab": vectorizer.vocab,
        # ↓ IDF 保留 6 位小数，减小体积且对排序无影响。
        "idf": [round(float(x), 6) for x in vectorizer.idf],
        # ↓ 主题质心：压缩成稀疏列表。
        "theme_centroids": {tid: sparse_vector(vec) for tid, vec in theme_vectors.items()},
        # ↓ 主题关键词。
        "theme_keywords": theme_keywords,
        # ↓ 评估指标。
        "metrics": {
            "top1_accuracy": round(top1_accuracy, 4),
            "top2_recall": round(top2_recall, 4),
            "mrr": round(mrr, 4),
            "documents": len(documents),
            "vocab_size": vocab_size,
            "details": detail,
            "keyword_stats": keyword_stats,
        },
    }
    # ↓ 输出路径。
    path = os.path.join(MODEL_DIR, "civics_model.json")
    # ↓ 写入 JSON；ensure_ascii=False 保留中文关键词，indent=2 便于人工检查。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(model, fh, ensure_ascii=False, indent=2)
    # ↓ 打印模型大小，确认没有异常膨胀。
    size_kb = os.path.getsize(path) / 1024.0
    # ↓ 完成提示。
    print(f"[save] {path} ({size_kb:.1f} KB)")
    # ↓ 打印主题关键词，便于确认质心语义合理。
    for theme in themes:
        # ↓ 取 id。
        tid = theme["id"]
        # ↓ 打印中英文名与关键词。
        print(f"[theme] {tid:<20} {theme.get('name_zh', '')} -> {theme_keywords.get(tid, [])}")
    # ↓ 训练完成。
    print("done.")
    # ↓ 返回成功码。
    return 0


# ↓ 只有直接运行脚本时才执行训练；被 import 时不会产生副作用。
if __name__ == "__main__":
    # ↓ 用 sys.exit 传递退出码。
    sys.exit(main())
