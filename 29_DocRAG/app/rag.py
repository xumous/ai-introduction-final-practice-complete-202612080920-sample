# -*- coding: utf-8 -*-
# ↑ 编码声明：文件包含中文字段、中文注释与中文摘要，必须用 UTF-8 保存。
"""
rag.py —— 检索增强问答（RAG）的离线算法核心。

为什么把算法单独放在业务文件里：
1. 训练脚本（ml/train_rag.py）与运行时（app/domain.py）必须使用完全相同的切分、
   打分与抽取规则，否则“离线评估指标”与“线上实际效果”会对不上；
2. 这些函数不依赖 Flask 与数据库，可以被训练脚本直接导入，方便复现实验；
3. 平台核心 app/core 是冻结文件，业务算法放在本文件既遵守约束，又能集中注释。

整条流水线：
    文档 → 按章节切分 → 句级滑窗切块（带重叠） → TF-IDF / BM25 / LSA 建索引
         → 问题分词 → 混合召回 → LSA 语义重排 → 句级打分 → 抽取答案
         → 拼装段落引用 → 证据不足则明确拒答（幻觉防护）。

所有分数都做了归一化，量纲在 0~1 之间，便于前端画进度条与置信度。
"""
from __future__ import annotations  # ↑ 延迟解析类型注解，减少导入期开销，也避免类型循环引用。

import math  # ↑ 计算对数、平方根与置信度。
import re  # ↑ 正则切句、标题识别与 slug 生成。
from collections import Counter  # ↑ 统计词频，构造 TF-IDF 查询向量。

import numpy as np  # ↑ 向量化、余弦相似度与数组排序。

from .core import ml, nlp  # ↑ 复用平台的 TF-IDF、BM25 与 LSA（截断 SVD）实现。

# ============================================================================
# 一、可调参数：前端“方法说明”页会原样展示这些数字，保证算法可解释
# ============================================================================

# ↓ 每个文本块的目标字符数：太大则引用过长，太小则语义被切碎。
CHUNK_SIZE = 420
# ↑ 420 字符约等于 2~4 个英文句子，正好覆盖一个定义或一条操作步骤。
# ↓ 相邻块之间的重叠字符数：防止答案恰好落在切分边界而丢失上下文。
CHUNK_OVERLAP = 80
# ↓ 混合召回中 TF-IDF 余弦的权重。
TFIDF_WEIGHT = 0.45
# ↓ 混合召回中 BM25 的权重：检索任务里 BM25 通常更稳，所以略高。
BM25_WEIGHT = 0.55
# ↓ 最终排序中“词面混合分”的权重。
HYBRID_WEIGHT = 0.62
# ↓ 最终排序中“LSA 语义相似度”的权重，用于把同义表达拉近。
LSA_WEIGHT = 0.38
# ↓ 召回候选数：先取 12 个，再用 LSA 重排出前 6 个进入答案抽取。
CANDIDATE_K = 12
# ↓ 进入答案抽取的证据块数量。
EVIDENCE_K = 6
# ↓ 回答所需的最低最终得分：低于它基本可以判定“知识库没有依据”。
MIN_ANSWER_SCORE = 0.12
# ↓ 问题关键词在候选证据中的最低覆盖率（英文问题）：低于它说明只是零星命中。
MIN_ANSWER_COVERAGE = 0.45
# ↓ LSA 主题数上限：手册只有几十个章节，32 维已经能覆盖主要语义方向。
LSA_COMPONENTS = 32
# ↓ 分数保留小数位，避免 JSON 里出现超长浮点数。
ROUND = 4

# ↓ 问题中的疑问词与泛化动词：它们不携带主题，参与覆盖率计算会误伤拒答判断。
QUESTION_WORDS = {
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did",
    "can", "could", "should", "would", "will", "shall", "may", "might", "must",
    "explain", "describe", "define", "tell", "give", "show", "list", "mean",
    "means", "meaning", "purpose", "main", "difference", "differences", "between",
    "used", "use", "uses", "work", "works", "working", "happen", "happens",
    "please", "about", "related", "kind", "kinds", "type", "types", "role",
}
# ↑ 上面这些词即使出现在问题里，也不会被当成“必须命中的证据关键词”。
# ↓ 额外过滤：单字中文虚词在 nlp 停用词表里已覆盖，这里补充少量英文缩写。
EXTRA_STOP = {"ip", "it", "its", "etc", "eg", "ie"}
# ↑ “ip”单独出现太宽泛，容易出现虚假覆盖；IPv4/IPv6 等具体词仍会保留。

# ↓ 协议缩写与全称的对应表：解决“问题问 ARP、正文首句写 Address Resolution Protocol”的匹配问题。
ACRONYMS = {
    "arp": "address resolution protocol",
    "bgp": "border gateway protocol",
    "nat": "network address translation",
    "ospf": "open shortest path first",
    "rip": "routing information protocol",
    "udp": "user datagram protocol",
    "vlan": "virtual lan",
}
# ↑ 只收录正文确实使用全称的协议；没有全称的缩写不做扩展，避免引入虚假匹配。

# ↓ 标题识别：支持 Markdown 井号标题，以及 Chapter 1 / Section 2 这类编号标题。
HEADING_PATTERN = re.compile(r"^\s*(#{1,4}\s+(?P<md>.+?)|(?:chapter|section)\s+\d+[.:]?\s+(?P<num>.+?))\s*$",
                             re.IGNORECASE)


# ↑ 两个命名分组分别捕获 Markdown 标题与编号标题，后面按“先 md 后 num”的顺序取值。


def _clean(text: str) -> str:
    """把连续空白压成单个空格，并去掉首尾空白，保证切分与分词稳定。"""
    # ↓ 字符串化并替换所有空白字符（空格、制表、换行）为单个空格。
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    # ↓ 返回清洗后的文本。
    return value


def normalize_text(text: str) -> str:
    """规范化协议版本写法，让 HTTP/2 与 HTTP/1.1 能被区分。

    为什么需要：默认分词会把 HTTP/2 切成 http 与 2，
    HTTP/1.1 也切成 http 与 1，导致不同版本在词表里无法区分。
    把版本号合并成 http2、http11、tls13、8021q 等单一词项后，
    检索就能精确匹配“HTTP/2 与 HTTP/1.1 的区别”这类问题。
    """
    # ↓ 字符串化。
    value = str(text or "")
    # ↓ 合并 HTTP/TLS 与版本号：HTTP/2 → http2，TLS 1.3 → tls13。
    value = re.sub(
        r"\b(HTTP|TLS)\s*[/ ]\s*(\d+(?:\.\d+)?)",
        lambda match: match.group(1).lower() + match.group(2).replace(".", ""),
        value,
        flags=re.IGNORECASE,
    )
    # ↓ 合并 802.1Q / 802.1p：802.1Q → 8021q。
    value = re.sub(
        r"\b802\.1([QA])\b",
        lambda match: "8021" + match.group(1).lower(),
        value,
        flags=re.IGNORECASE,
    )
    # ↓ 返回规范化文本。
    return value


def _tokens(text: str) -> list[str]:
    """先规范化协议版本，再调用平台分词，保证索引与查询使用同一套词项。"""
    # ↓ 复用 nlp.tokenize 的停用词过滤与中英文切分。
    return nlp.tokenize(normalize_text(text))


def split_sentences(text: str) -> list[str]:
    """把英文/中文混排文本切成句子。

    为什么不用 nlp.split_sentences：平台函数主要面向中文标点，
    英文句号后接空格才是句子边界；本函数补上这一规则，并保留标点。
    """
    # ↓ 统一换行，避免 \r\n 造成空片段。
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    # ↓ 空文本直接返回空列表。
    if not value:
        return []
    # ↓ 在句末标点后跟空白处切分，或在换行处切分；lookbehind 保留标点。
    parts = re.split(r"(?<=[.!?。！？；;])\s+|\n+", value)
    # ↑ 例如 "TCP is reliable. UDP is not." 会在 ". " 处切开，句号留在前一句。
    # ↓ 去掉空白片段并过滤空串。
    return [part.strip() for part in parts if part and part.strip()]


def slugify(text: str, fallback: str = "section") -> str:
    """把标题转成稳定的 section_key（小写、下划线、保留中英文）。"""
    # ↓ 转小写后把非字母数字与中文的字符替换为下划线。
    value = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fa5]+", "_", str(text or "").lower()).strip("_")
    # ↓ 截断到 48 字符，避免 key 过长。
    value = value[:48]
    # ↓ 空标题使用兜底值。
    return value or fallback


def content_terms(text: str) -> list[str]:
    """抽取“内容词”：去掉停用词、疑问词与过于宽泛的缩写，保持出现顺序去重。"""
    # ↓ 结果列表。
    terms: list[str] = []
    # ↓ 已加入集合，用于去重但保持顺序。
    seen = set()
    # ↓ 复用平台分词：英文按单词、中文按单字+二元组，且已过滤基础停用词。
    for token in _tokens(text):
        # ↓ 过滤疑问词、泛化动词与额外停用词。
        if token in QUESTION_WORDS or token in EXTRA_STOP:
            continue
        # ↓ 纯数字（例如年份）保留，但单字符英文没有检索价值，直接跳过。
        if len(token) == 1 and token.isascii():
            continue
        # ↓ 去重。
        if token in seen:
            continue
        # ↓ 记录。
        seen.add(token)
        terms.append(token)
    # ↓ 返回。
    return terms


# ============================================================================
# 二、切分：章节 → 句子窗口块（带重叠），并保留可引用的元数据
# ============================================================================

def _window_chunks(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """用“整句滑窗”把一段文字切成带重叠的块。

    为什么按句子而不是按字符硬切：引用需要完整句子，硬切会把定义截断；
    重叠则保证跨边界的答案至少完整出现在其中一个块里。
    """
    # ↓ 切句。
    sentences = split_sentences(text)
    # ↓ 没有句子就没有块。
    if not sentences:
        return []
    # ↓ 输出块。
    chunks: list[str] = []
    # ↓ 当前缓冲区（句子列表）。
    buffer: list[str] = []
    # ↓ 当前缓冲区的字符长度（含句间空格）。
    length = 0
    # ↓ 逐句扫描。
    for sentence in sentences:
        # ↓ 单句异常长：单独硬切，避免缓冲区永远无法收束。
        if len(sentence) > size * 2:
            # ↓ 先把已有缓冲输出。
            if buffer:
                chunks.append(" ".join(buffer).strip())
                buffer = []
                length = 0
            # ↓ 按窗口硬切长句。
            step = max(1, size - overlap)
            for start in range(0, len(sentence), step):
                piece = sentence[start:start + size].strip()
                # ↓ 非空才加入。
                if piece:
                    chunks.append(piece)
            # ↓ 继续处理下一句。
            continue
        # ↓ 加上这一句会超长且缓冲区非空：先输出当前块。
        if buffer and length + len(sentence) + 1 > size:
            chunks.append(" ".join(buffer).strip())
            # ↓ 保留尾部句子作为重叠区：不断弹出最早句子，直到长度不超过 overlap。
            while buffer and length > overlap:
                removed = buffer.pop(0)
                length -= len(removed) + 1
        # ↓ 把当前句加入缓冲区。
        buffer.append(sentence)
        length += len(sentence) + 1
    # ↓ 收尾：最后一个缓冲也要输出。
    if buffer:
        chunks.append(" ".join(buffer).strip())
    # ↓ 过滤空块并返回。
    return [item for item in chunks if item]


def chunks_for_section(document_id: int, section_index: int, section: dict) -> list[dict]:
    """把一个章节切成若干块，并写入引用所需的全部元数据。

    参数 section 来自 handbook.json，字段包括 id/title_en/title_zh/body_en/summary_zh。
    """
    # ↓ 正文：英文主体是主要证据来源。
    body = _clean(section.get("body_en") or section.get("body") or "")
    # ↓ 中文摘要：既参与检索（让中文问题也能命中），也作为中文回答的要点。
    summary = _clean(section.get("summary_zh") or "")
    # ↓ 英文标题。
    title_en = _clean(section.get("title_en") or section.get("title") or "")
    # ↓ 中文标题。
    title_zh = _clean(section.get("title_zh") or "")
    # ↓ 章节稳定键。
    section_key = str(section.get("id") or slugify(title_en, "section_" + str(section_index)))
    # ↓ 输出块。
    result: list[dict] = []
    # ↓ 如果正文为空但有摘要，仍然生成一个块，保证中文摘要可被检索。
    pieces = _window_chunks(body) if body else []
    # ↓ 正文为空时用摘要兜底。
    if not pieces and summary:
        pieces = [summary]
    # ↓ 逐块组装。
    for index, piece in enumerate(pieces, 1):
        # ↓ 检索文本：标题（中英）+ 正文 + 中文摘要，并规范化 HTTP/2 这类版本号。
        search_text = normalize_text(" ".join(item for item in (title_en, title_zh, piece, summary) if item))
        # ↓ 块字典。
        result.append({
            # ↓ 所属文档，运行时由数据库主键填充；训练时使用 0。
            "document_id": int(document_id),
            # ↓ 章节键：评估时用它判断“期望章节是否被召回”。
            "section_key": section_key,
            # ↓ 章节序号：用于显示“第 N 章”。
            "section_index": int(section_index),
            # ↓ 章节英文标题。
            "title_en": title_en,
            # ↓ 章节中文标题。
            "title_zh": title_zh,
            # ↓ 章节中文摘要：中文回答与“中文要点”使用。
            "summary_zh": summary,
            # ↓ 块在章节内的段号（从 1 开始），即引用中的 paragraph。
            "paragraph": index,
            # ↓ 供展示与抽取答案的英文正文。
            "text": piece,
            # ↓ 供 TF-IDF/BM25/LSA 使用的混合检索文本。
            "search_text": search_text,
            # ↓ 粗略词数，前端统计使用。
            "tokens": len(_tokens(piece)),
        })
    # ↓ 返回。
    return result


def split_sections(title: str, text: str) -> list[dict]:
    """把用户粘贴的文档按标题行切成章节；没有标题时整体作为一章。"""
    # ↓ 统一换行。
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    # ↓ 行列表。
    lines = raw.split("\n")
    # ↓ 章节列表。
    sections: list[dict] = []
    # ↓ 当前标题。
    current_title = _clean(title) or "Document"
    # ↓ 当前正文行。
    current_lines: list[str] = []

    # ↓ 内部收束函数：把当前标题与正文落成一个章节。
    def _flush() -> None:
        # ↓ 正文合并。
        body = "\n".join(current_lines).strip()
        # ↓ 空正文不生成章节。
        if body:
            sections.append({
                "id": slugify(current_title, "section_" + str(len(sections) + 1)),
                "title_en": current_title,
                "title_zh": current_title,
                "body_en": body,
                "summary_zh": "",
                "chapter": 0,
            })

    # ↓ 逐行扫描。
    for line in lines:
        # ↓ 标题匹配。
        match = HEADING_PATTERN.match(line)
        # ↓ 命中标题：先收束上一章，再切换标题。
        if match:
            # ↓ 收束上一章。
            _flush()
            # ↓ 取标题文本：Markdown 分组优先，其次编号标题。
            heading = match.group("md") or match.group("num") or ""
            # ↓ 更新当前标题。
            current_title = _clean(heading) or current_title
            # ↓ 清空正文。
            current_lines = []
            continue
        # ↓ 普通行加入正文。
        current_lines.append(line)
    # ↓ 收束最后一章。
    _flush()
    # ↓ 一个标题都没有时退化为单章节。
    if not sections:
        body = raw.strip()
        # ↓ 正文非空才生成。
        if body:
            sections.append({
                "id": slugify(title, "document"),
                "title_en": _clean(title) or "Document",
                "title_zh": _clean(title) or "文档",
                "body_en": body,
                "summary_zh": "",
                "chapter": 0,
            })
    # ↓ 返回。
    return sections


def chunks_for_document(document_id: int, title: str, text: str) -> list[dict]:
    """把任意用户文档切块：先识别章节，再逐章做句子滑窗。"""
    # ↓ 输出。
    result: list[dict] = []
    # ↓ 逐章节切分。
    for section_index, section in enumerate(split_sections(title, text), 1):
        # ↓ 章节块。
        result.extend(chunks_for_section(document_id, section_index, section))
    # ↓ 返回。
    return result


# ============================================================================
# 三、索引：TF-IDF + BM25 混合召回，LSA 语义重排
# ============================================================================

class RagIndex:
    """内存检索索引：一次构建，多次查询；构建后只读，天然线程安全。"""

    def __init__(self, chunks: list[dict]):
        """用块列表训练三套打分器。

        参数 chunks：每个元素至少包含 text 与 search_text；
        运行时会从数据库读出并补上 document_title 等展示字段。
        """
        # ↓ 只保留有文本的块，避免空块把平均文档长度拉低。
        self.chunks = [dict(item) for item in chunks if str(item.get("text") or "").strip()]
        # ↓ 检索文本：优先 search_text（标题+正文+摘要），否则退回正文。
        self.texts = [str(item.get("search_text") or item.get("text") or "") for item in self.chunks]
        # ↓ 块数量。
        self.n_chunks = len(self.texts)
        # ↓ 空索引：后续查询统一返回零分。
        if self.n_chunks == 0:
            # ↓ 标记未就绪。
            self.ready = False
            # ↓ 其余属性给安全默认值。
            self.matrix = np.zeros((0, 0), dtype=np.float64)
            self.lsa_matrix = np.zeros((0, 0), dtype=np.float64)
            self.vocab = {}
            self.idf = np.zeros(0, dtype=np.float64)
            self.lsa = None
            self.bm25 = None
            self.chunk_terms = []
            # ↓ 直接返回。
            return
        # ↓ 训练 TF-IDF：min_df=1 保留只出现一次的专业术语（协议名很多只出现一次）。
        self.tfidf = nlp.TFIDF(min_df=1, max_features=6000).fit(self.texts)
        # ↓ 文档矩阵：每行已做 L2 归一化，点积即余弦相似度。
        self.matrix = self.tfidf.transform(self.texts)
        # ↓ 词表与 IDF，查询向量化时复用。
        self.vocab = self.tfidf.vocab
        self.idf = np.asarray(self.tfidf.idf, dtype=np.float64)
        # ↓ 训练 BM25：考虑词频饱和与文档长度归一。
        self.bm25 = nlp.BM25(k1=1.5, b=0.75).fit(self.texts)
        # ↓ 每块的词集合：计算问题关键词覆盖率。
        self.chunk_terms = [set(_tokens(text)) for text in self.texts]
        # ↓ LSA 维度不能超过“块数-1”与词表大小，否则 SVD 没有意义。
        components = max(1, min(LSA_COMPONENTS, self.n_chunks - 1, self.matrix.shape[1]))
        # ↓ 至少需要 2 个块才能做语义投影。
        if components >= 2:
            # ↓ 训练 LSA（截断 SVD）。
            self.lsa = ml.LSA(n_components=components).fit(self.matrix)
            # ↓ 把块投影到语义空间。
            projected = self.lsa.transform(self.matrix)
            # ↓ 行归一化，使余弦相似度等价于点积。
            norms = np.linalg.norm(projected, axis=1, keepdims=True)
            norms[norms < 1e-12] = 1.0
            self.lsa_matrix = projected / norms
        else:
            # ↓ 块太少时关闭 LSA，最终排序只依赖词面分数。
            self.lsa = None
            self.lsa_matrix = np.zeros((self.n_chunks, 0), dtype=np.float64)
        # ↓ 标记就绪。
        self.ready = True

    def _expanded_query(self, query: str) -> str:
        """为 BM25 构造扩展查询：把查询词的 5 字符前缀同族词补进查询。

        为什么 BM25 也要扩展：BM25 只做精确词匹配，
        用户写 resolve、正文写 resolution 时，单靠原词无法召回目标段落。
        扩展只针对长度不小于 5 的纯字母词，且每个词最多补 2 个同族词。
        """
        # ↓ 原始分词。
        tokens = _tokens(query)
        # ↓ 额外同族词。
        extras: list[str] = []
        # ↓ 逐词检查。
        for token in tokens:
            # ↓ 太短或非纯字母的词不做前缀扩展。
            if len(token) < 5 or not token.isalpha():
                continue
            # ↓ 粗糙词干。
            prefix = token[:5]
            # ↓ 已补数量。
            added = 0
            # ↓ 在词表里找同前缀词。
            for candidate in self.vocab:
                # ↓ 跳过原词本身，只补同族词。
                if candidate == token or not candidate.startswith(prefix):
                    continue
                # ↓ 加入扩展词。
                extras.append(candidate)
                added += 1
                # ↓ 每个词最多两个候选。
                if added >= 2:
                    break
        # ↓ 没有扩展时原样返回。
        return (query + " " + " ".join(extras)).strip() if extras else query

    def vectorize(self, text: str, expand: bool = False) -> np.ndarray:
        """把任意文本转成与文档矩阵同维度的 TF-IDF 向量（L2 归一化）。

        这里的公式与 nlp.TFIDF.transform 完全一致：
        tf = 词频 / 该文本总词数，再乘 IDF，最后除以向量模长。

        参数 expand：仅对“问题”启用轻量词形扩展。
        为什么需要：用户问 resolve，而正文写的是 resolution，精确词表匹配会漏召回；
        用 5 字符前缀把 resolve 映射到 resolution/resolver，权重减半，避免噪声。
        """
        # ↓ 防御：空索引没有词表。
        if not self.vocab:
            return np.zeros(0, dtype=np.float64)
        # ↓ 分词。
        tokens = _tokens(text)
        # ↓ 初始化向量。
        vector = np.zeros(len(self.vocab), dtype=np.float64)
        # ↓ 空文本直接返回零向量。
        if not tokens:
            return vector
        # ↓ 词频统计。
        counts = Counter(tokens)
        # ↓ 文本长度。
        length = len(tokens)
        # ↓ 逐词填充。
        for token, count in counts.items():
            # ↓ 只保留词表内的词。
            index = self.vocab.get(token)
            # ↓ 命中词表：正常加入 TF × IDF。
            if index is not None:
                vector[index] += (count / length) * self.idf[index]
            # ↓ 问题向量额外做前缀扩展：把同词族的其他形式也计入，权重低于精确词。
            if not expand or len(token) < 5 or not token.isalpha():
                continue
            # ↓ 取前 5 个字符作为粗糙词干。
            prefix = token[:5]
            # ↓ 在词表中找同前缀的词，最多补 2 个，防止一次扩展引入过多噪声。
            added = 0
            for candidate, cand_index in self.vocab.items():
                # ↓ 跳过原词本身，只补同族词。
                if candidate == token or not candidate.startswith(prefix):
                    continue
                # ↓ 以 0.7 权加入：扩展只用于词形变化（resolve→resolution），
                #   权重低于精确匹配，避免把无关的相似前缀词抬得过高。
                vector[cand_index] += 0.7 * (count / length) * self.idf[cand_index]
                # ↓ 计数并限制数量。
                added += 1
                if added >= 2:
                    break
        # ↓ 缩写反向扩展：句子写全称、问题写缩写时，把缩写的权重补进向量。
        #   例：句子含 address/resolution/protocol，就为它增加 arp 分量，
        #   这样定义句与问题“What is ARP?”的余弦相似度不会为 0。
        if expand:
            # ↓ 句子/查询的词集合。
            token_set = set(tokens)
            # ↓ 逐条缩写规则。
            for acronym, expansion in ACRONYMS.items():
                # ↓ 缩写必须在词表中。
                index = self.vocab.get(acronym)
                if index is None:
                    continue
                # ↓ 全称的每个词都出现才算命中。
                words = expansion.split()
                if words and all(word in token_set for word in words):
                    vector[index] += 0.7 * self.idf[index] / max(1, length)
        # ↓ L2 归一化。
        norm = float(np.linalg.norm(vector))
        # ↓ 防止除零。
        if norm > 1e-12:
            vector = vector / norm
        # ↓ 返回。
        return vector

    def _lsa_similarity(self, query_vector: np.ndarray) -> np.ndarray:
        """把查询投影到 LSA 语义空间，返回它与每个块的余弦相似度。"""
        # ↓ 没有 LSA 或查询全零时返回零。
        if self.lsa is None or self.lsa_matrix.size == 0 or not query_vector.any():
            return np.zeros(self.n_chunks, dtype=np.float64)
        # ↓ 中心化后投影：与训练时的 transform 保持一致。
        projected = (query_vector - self.lsa.mean) @ self.lsa.components
        # ↓ 查询向量归一化。
        norm = float(np.linalg.norm(projected))
        # ↓ 全零保护。
        if norm < 1e-12:
            return np.zeros(self.n_chunks, dtype=np.float64)
        # ↓ 与已归一化的块向量做点积。
        return self.lsa_matrix @ (projected / norm)

    def score(self, query: str) -> dict:
        """计算问题对每个块的分数，返回分项与融合结果。

        返回字典包含：
        - tfidf / bm25 / hybrid / lsa / final：各阶段分数数组；
        - known_terms：问题中真正出现在词表里的内容词；
        - query_terms：全部内容词。
        """
        # ↓ 内容词。
        query_terms = content_terms(query)
        # ↓ 查询向量：问题允许启用前缀扩展，提升词形变化的召回。
        query_vector = self.vectorize(query, expand=True)
        # ↓ 已知词：既在内容词里，又在词表里。
        known_terms = [term for term in query_terms if term in self.vocab]
        # ↓ 空索引或没有已知词：直接返回全零，后面会触发拒答。
        if not self.ready or not known_terms:
            zeros = np.zeros(self.n_chunks, dtype=np.float64)
            return {
                "tfidf": zeros.copy(), "bm25": zeros.copy(), "hybrid": zeros.copy(),
                "lsa": zeros.copy(), "final": zeros.copy(),
                "query_terms": query_terms, "known_terms": known_terms,
            }
        # ↓ TF-IDF 余弦：矩阵已归一化，点积即可。
        tfidf_scores = self.matrix @ query_vector
        # ↓ BM25 原始分：使用扩展查询，弥补精确词形匹配的不足。
        bm25_scores = np.asarray(self.bm25.scores(self._expanded_query(query)), dtype=np.float64)
        # ↓ 归一化 TF-IDF：除以本次最大值，保留相对差异。
        tfidf_max = float(tfidf_scores.max()) if tfidf_scores.size else 0.0
        tfidf_norm = tfidf_scores / tfidf_max if tfidf_max > 1e-12 else tfidf_scores
        # ↓ 归一化 BM25：BM25 量纲与 TF-IDF 完全不同，必须归一到同一尺度。
        bm25_max = float(bm25_scores.max()) if bm25_scores.size else 0.0
        bm25_norm = bm25_scores / bm25_max if bm25_max > 1e-12 else bm25_scores
        # ↓ 混合召回分：词面两路互补。
        hybrid = TFIDF_WEIGHT * tfidf_norm + BM25_WEIGHT * bm25_norm
        # ↓ LSA 语义相似度：裁剪掉负值，负相关对回答没有帮助。
        lsa_scores = np.clip(self._lsa_similarity(query_vector), 0.0, 1.0)
        # ↓ 最终分：词面 + 语义重排。
        final = HYBRID_WEIGHT * hybrid + LSA_WEIGHT * lsa_scores
        # ↓ 返回全部分项，前端可以展示“为什么召回到这一段”。
        return {
            "tfidf": tfidf_scores, "bm25": bm25_scores, "hybrid": hybrid,
            "lsa": lsa_scores, "final": final,
            "query_terms": query_terms, "known_terms": known_terms,
        }

    def retrieve(self, query: str, k: int = CANDIDATE_K) -> list[dict]:
        """只做检索：返回 top-k 块与分项分数，不生成答案（供 /search 使用）。"""
        # ↓ 打分。
        scores = self.score(query)
        # ↓ 最终分。
        final = scores["final"]
        # ↓ 空索引。
        if final.size == 0:
            return []
        # ↓ 按最终分降序。
        order = np.argsort(final)[::-1][:max(1, int(k))]
        # ↓ 结果。
        hits: list[dict] = []
        # ↓ 逐个组装。
        for rank, index in enumerate(order, 1):
            # ↓ 分数为 0 的块不返回，避免“看似有结果其实无关”。
            if float(final[index]) <= 1e-9:
                continue
            # ↓ 复制块元数据。
            item = dict(self.chunks[int(index)])
            # ↓ 补充分数。
            item.update({
                "rank": rank,
                "score": round(float(final[index]), ROUND),
                "hybrid": round(float(scores["hybrid"][index]), ROUND),
                "tfidf": round(float(scores["tfidf"][index]), ROUND),
                "bm25": round(float(scores["bm25"][index]), ROUND),
                "lsa": round(float(scores["lsa"][index]), ROUND),
            })
            # ↑ 前端用这些数字解释“为什么这一段被召回”。
            # ↓ 加入结果。
            hits.append(item)
        # ↓ 返回。
        return hits

    def _sentence_candidates(self, chunk: dict, include_summary: bool = True) -> list[dict]:
        """把一个块的正文与中文摘要拆成候选句，保留句子在块内的位置。

        参数 include_summary：只有中文提问时才把中文摘要加入候选，
        否则英文问题会浪费一个答案槽位给摘要，而不是正文中的定义句。
        """
        # ↓ 候选句。
        candidates: list[dict] = []
        # ↓ 正文句子。
        for index, sentence in enumerate(split_sentences(chunk.get("text") or ""), 1):
            # ↓ 太短的片段（例如标题残片）不参与抽取。
            if len(sentence) < 15:
                continue
            # ↓ 记录。
            candidates.append({"text": sentence, "sentence_index": index, "lang": "en"})
        # ↓ 中文摘要作为额外候选：中文提问时它能给出可读的要点。
        summary = _clean(chunk.get("summary_zh") or "")
        # ↓ 只有需要时才加入摘要。
        if summary and include_summary:
            candidates.append({"text": summary, "sentence_index": 0, "lang": "zh"})
        # ↓ 返回。
        return candidates

    def answer(self, question: str, k: int = EVIDENCE_K) -> dict:
        """执行完整 RAG：召回 → 重排 → 句级抽取 → 引用 → 置信度 / 拒答。"""
        # ↓ 打分（只算一次，后面句级打分复用查询向量）。
        scores = self.score(question)
        # ↓ 内容词。
        query_terms = scores["query_terms"]
        # ↓ 已知词。
        known_terms = scores["known_terms"]
        # ↓ 最终分。
        final = scores["final"]
        # ↓ 空索引。
        if final.size == 0:
            return self._refusal(question, "empty_index", 0.0, query_terms)
        # ↓ top-k 下标。
        order = np.argsort(final)[::-1][:max(1, int(k))]
        # ↓ 最高分。
        best_score = float(final[order[0]]) if order.size else 0.0
        # ↓ 第三名分数（用于计算领先幅度）。
        third_score = float(final[order[2]]) if order.size > 2 else 0.0
        # ↓ 判断提问语言：中文问题需要把中文摘要纳入候选句，并使用不同的覆盖率口径。
        question_is_zh = bool(re.search(r"[\u4e00-\u9fa5]", question))
        # ↓ top3 块的词集合并集，用于计算问题关键词覆盖率。
        union_terms = set()
        for index in order[:3]:
            union_terms |= self.chunk_terms[int(index)]
        # ↓ 覆盖率分语言计算：
        #   英文问题用“全部内容词”作分母，防止 Tesla/FIFA 这类词只命中一个泛词就蒙混过关；
        #   中文问题分词会产生大量单字与二元组，未登录词并不代表问题跑题，
        #   因此用“已登录词”作分母，但要求至少有一个二元组锚点，避免“如何做面包”被单字误命中。
        if question_is_zh:
            # ↓ 中文锚点：长度至少 2 的已知词（中文二元组或英文协议名）。
            anchors = [term for term in known_terms if len(term) >= 2]
            # ↓ 中文覆盖率只统计锚点：分词产生的单字虚词不参与，避免“HTTP/2 与 HTTP/1.1”被误拒。
            coverage = (len(set(anchors) & union_terms) / float(len(anchors))) if anchors else 0.0
            # ↓ 覆盖率门槛。
            coverage_threshold = 0.50
        else:
            # ↓ 英文锚点直接使用已知词。
            anchors = known_terms
            # ↓ 英文覆盖率：分母是全部内容词。
            coverage = (len(set(query_terms) & union_terms) / float(len(query_terms))) if query_terms else 0.0
            # ↓ 覆盖率门槛：英文问题要求至少 45% 的内容词出现在证据中。
            coverage_threshold = MIN_ANSWER_COVERAGE
        # ↓ 没有任何已知词：问题完全超出领域，直接拒答。
        if not known_terms:
            return self._refusal(question, "no_domain_terms", best_score, query_terms)
        # ↓ 没有锚点：中文问题只命中了单字（例如“面”），不足以支撑回答。
        if not anchors:
            return self._refusal(question, "no_domain_terms", best_score, query_terms)
        # ↓ 最高分太低：即使有词面命中，也不足以支撑回答。
        if best_score < MIN_ANSWER_SCORE:
            return self._refusal(question, "low_retrieval_score", best_score, query_terms)
        # ↓ 覆盖率太低：说明问题的大部分内容词在手册里根本不存在，例如问“特斯拉多少钱”。
        #   这类问题即使某个泛词（model、final）碰巧命中，也不能当作答案依据。
        if coverage < coverage_threshold:
            return self._refusal(question, "low_term_coverage", best_score, query_terms)
        # ↓ 查询向量：句级余弦使用（句子侧不做扩展，只看真实词形）。
        query_vector = self.vectorize(question, expand=True)
        # ↓ 问题词集合。
        term_set = set(query_terms)
        # ↓ 选中的句子。
        selected: list[dict] = []
        # ↓ 每块最多取几句：首页块允许 3 句，其余块 2 句，保证答案有多条依据。
        per_chunk_limit = 3
        # ↓ 逐块打分。
        for rank, index in enumerate(order):
            # ↓ 块。
            chunk = self.chunks[int(index)]
            # ↓ 块分数归一化：把块的重要性传给句子。
            chunk_strength = float(final[index]) / max(best_score, 1e-9)
            # ↓ 候选句：英文问题只看正文，中文问题额外加入中文摘要。
            candidates = self._sentence_candidates(chunk, include_summary=question_is_zh)
            # ↓ 本块已选数量。
            picked = 0
            # ↓ 单句打分。
            scored: list[dict] = []
            for position, candidate in enumerate(candidates):
                # ↓ 句子文本。
                sentence = candidate["text"]
                # ↓ 句子词集合。
                sentence_terms = set(_tokens(sentence))
                # ↓ 与问题内容词的交集（容忍英文词形变化）。
                overlap = _term_overlap(term_set, sentence_terms)
                # ↓ 句级覆盖率。
                sentence_coverage = len(overlap) / float(len(term_set)) if term_set else 0.0
                # ↓ 句级 TF-IDF 余弦：句子侧也启用缩写/词形扩展，才能匹配“全称 vs 缩写”。
                cosine = float(
                    np.dot(query_vector, self.vectorize(sentence, expand=True))) if query_vector.size else 0.0
                # ↓ 位置奖励：段落第一句通常是定义，给较高奖励；第二句给少量奖励。
                position_bonus = 0.10 if position == 0 else (0.03 if position == 1 else 0.0)
                # ↓ 句级总分：语义相似 + 关键词覆盖 + 所属块强度 + 位置。
                sentence_score = 0.52 * cosine + 0.32 * sentence_coverage + 0.16 * chunk_strength + position_bonus
                # ↓ 记录。
                scored.append({
                    "text": sentence,
                    "sentence_index": candidate["sentence_index"],
                    "lang": candidate["lang"],
                    "score": sentence_score,
                    "coverage": sentence_coverage,
                    "cosine": cosine,
                })
            # ↓ 按句分降序。
            scored.sort(key=lambda item: -item["score"])
            # ↓ 逐个尝试加入。
            for item in scored:
                # ↓ 每块限额。
                if picked >= per_chunk_limit:
                    break
                # ↓ 句子必须与问题至少有一个实际词交集，避免只靠 LSA 幻觉式相似。
                if item["coverage"] <= 0.0:
                    continue
                # ↓ 句子分数门槛：过低视为噪声。
                if item["score"] < 0.16:
                    continue
                # ↓ 去重：与已选句子高度相似则跳过。
                if any(_similar_sentence(item["text"], other["text"]) for other in selected):
                    continue
                # ↓ 记录块下标与排名，后续排序引用使用。
                item["chunk_index"] = int(index)
                item["chunk_rank"] = rank + 1
                item["chunk"] = chunk
                # ↓ 加入。
                selected.append(item)
                picked += 1
        # ↓ 没有任何句子达标：拒答而不是拼凑。
        if not selected:
            return self._refusal(question, "no_supporting_sentence", best_score, query_terms)
        # ↓ 中文问题最多取 2 句：摘要句信息密度高，取太多会把不同章节混在一起；
        #   英文问题最多取 3 句：正文句子较短，需要多句才能覆盖一个完整定义。
        selected = selected[:2] if question_is_zh else selected[:3]
        # ↓ 先按“章节相关度”排序，再在章节内部按原文顺序排列。
        #   为什么不是纯原文顺序：跨章节时，文档靠前的弱相关章节会抢占答案开头；
        #   为什么不是纯块排名：同一章节被切成多块时，高排名块可能是后半段，先读会突兀。
        section_ranks: dict[tuple, int] = {}
        # ↓ 统计每个章节在已选句子中的最佳块排名。
        for item in selected:
            key = (int(item["chunk"].get("document_id") or 0), int(item["chunk"].get("section_index") or 0))
            section_ranks[key] = min(section_ranks.get(key, 99), int(item.get("chunk_rank") or 99))
        # ↓ 只保留最相关章节；第二个章节必须足够强（≥ 最佳分的 80%）才保留。
        #   这样 TLS 问题不会把 TCP 握手当成答案，而真正的对比问题仍能拿到第二章节。
        section_scores: dict[tuple, float] = {}
        for item in selected:
            key = (int(item["chunk"].get("document_id") or 0), int(item["chunk"].get("section_index") or 0))
            section_scores[key] = max(section_scores.get(key, 0.0), float(final[item["chunk_index"]]))
        ordered_keys = sorted(section_scores, key=lambda key: -section_scores[key])
        allowed_sections = {ordered_keys[0]} if ordered_keys else set()
        if len(ordered_keys) > 1 and section_scores[ordered_keys[1]] >= 0.80 * best_score:
            allowed_sections.add(ordered_keys[1])
        selected = [
            item for item in selected
            if (int(item["chunk"].get("document_id") or 0),
                int(item["chunk"].get("section_index") or 0)) in allowed_sections
        ]
        # ↓ 排序：章节相关度 → 文档 → 章节 → 段落 → 句子。
        selected.sort(key=lambda item: (
            section_ranks[(int(item["chunk"].get("document_id") or 0), int(item["chunk"].get("section_index") or 0))],
            int(item["chunk"].get("document_id") or 0),
            int(item["chunk"].get("section_index") or 0),
            int(item["chunk"].get("paragraph") or 0),
            item["sentence_index"] if item["sentence_index"] else 999,
        ))
        # ↓ 证据块：取 top-k 中含句子的块 + 前两块，至少有一个引用来源。
        evidence_indices: list[int] = []
        for index in order:
            # ↓ 只保留有正分的块。
            if float(final[index]) <= 1e-9:
                continue
            # ↓ 加入。
            evidence_indices.append(int(index))
            # ↓ 最多 k 块。
            if len(evidence_indices) >= max(2, int(k)):
                break
        # ↓ 选中句所在的块必须进入证据列表。
        for item in selected:
            if item["chunk_index"] not in evidence_indices:
                evidence_indices.append(item["chunk_index"])
        # ↓ 构造证据列表。
        evidence: list[dict] = []
        # ↓ 选中句按块分组，便于前端高亮。
        selected_by_chunk: dict[int, list[str]] = {}
        for item in selected:
            selected_by_chunk.setdefault(item["chunk_index"], []).append(item["text"])
        # ↓ 逐个证据块。
        for index in evidence_indices:
            # ↓ 块。
            chunk = self.chunks[index]
            # ↓ 句子列表。
            sentences: list[dict] = []
            # ↓ 正文句子。
            for sentence in split_sentences(chunk.get("text") or ""):
                # ↓ 标记是否被答案引用。
                chosen = sentence in selected_by_chunk.get(index, [])
                # ↓ 记录。
                sentences.append({"text": sentence, "selected": chosen, "lang": "en"})
            # ↓ 中文摘要作为独立高亮句。
            summary = _clean(chunk.get("summary_zh") or "")
            if summary:
                sentences.append({
                    "text": summary,
                    "selected": summary in selected_by_chunk.get(index, []),
                    "lang": "zh",
                })
            # ↓ 证据条目。
            evidence.append({
                "chunk_id": chunk.get("id"),
                "document_id": chunk.get("document_id"),
                "document_title": chunk.get("document_title") or "",
                "section_key": chunk.get("section_key") or "",
                "section_index": chunk.get("section_index") or 0,
                "title_en": chunk.get("title_en") or "",
                "title_zh": chunk.get("title_zh") or "",
                "paragraph": chunk.get("paragraph") or 0,
                "text": chunk.get("text") or "",
                "summary_zh": summary,
                "sentences": sentences,
                "score": round(float(final[index]), ROUND),
                "hybrid": round(float(scores["hybrid"][index]), ROUND),
                "tfidf": round(float(scores["tfidf"][index]), ROUND),
                "bm25": round(float(scores["bm25"][index]), ROUND),
                "lsa": round(float(scores["lsa"][index]), ROUND),
            })
        # ↓ 引用：每句一条，带段落号。
        citations: list[dict] = []
        for number, item in enumerate(selected, 1):
            chunk = item["chunk"]
            citations.append({
                "index": number,
                "chunk_id": chunk.get("id"),
                "document_id": chunk.get("document_id"),
                "document_title": chunk.get("document_title") or "",
                "section_key": chunk.get("section_key") or "",
                "section_index": chunk.get("section_index") or 0,
                "title_en": chunk.get("title_en") or "",
                "title_zh": chunk.get("title_zh") or "",
                "paragraph": chunk.get("paragraph") or 0,
                "sentence": item["text"],
                "sentence_index": item["sentence_index"],
                "lang": item["lang"],
                "score": round(float(item["score"]), ROUND),
            })
        # ↓ 英文答案：按阅读顺序拼接选中句。
        answer_en = " ".join(item["text"] for item in selected if item["lang"] == "en").strip()
        # ↓ 中文答案：优先使用中文选中句，其次使用所引章节的中文摘要。
        zh_parts = [item["text"] for item in selected if item["lang"] == "zh"]
        # ↓ 没有中文句时，用引用章节的摘要拼出“中文要点”。
        if not zh_parts:
            seen_sections = set()
            for item in selected:
                chunk = item["chunk"]
                key = chunk.get("section_key")
                summary = _clean(chunk.get("summary_zh") or "")
                # ↓ 每个章节只取一次摘要。
                if summary and key not in seen_sections:
                    seen_sections.add(key)
                    zh_parts.append(summary)
                # ↓ 最多两段摘要。
                if len(zh_parts) >= 2:
                    break
        # ↓ 组合中文要点。
        answer_zh = "；".join(part for part in zh_parts if part).strip()
        # ↓ 主答案选择：中文提问优先中文句，英文提问优先英文原文。
        primary = answer_zh if question_is_zh and answer_zh else (answer_en or answer_zh)
        # ↓ 顶部句分：置信度使用。
        top_sentence = max((item["score"] for item in selected), default=0.0)
        # ↓ 领先幅度：第一名与第三名的相对差距。
        margin = (best_score - third_score) / max(best_score, 1e-9)
        margin = max(0.0, min(1.0, margin))
        # ↓ 检索强度：0.55 左右已经是相当强的匹配。
        strength = max(0.0, min(1.0, best_score / 0.55))
        # ↓ 句级强度。
        sentence_strength = max(0.0, min(1.0, top_sentence / 0.60))
        # ↓ 置信度 = 检索强度 50% + 覆盖率 28% + 领先幅度 12% + 句级强度 10%。
        confidence = 0.50 * strength + 0.28 * min(1.0, coverage) + 0.12 * margin + 0.10 * sentence_strength
        # ↓ 实际回答时下限 0.30、上限 0.94，避免出现“100% 确定”的误导。
        confidence = max(0.30, min(0.94, confidence))
        # ↓ 返回完整结果。
        return {
            "ok": True,
            "refused": False,
            "refusal_reason": "",
            "answer": primary,
            "answer_en": answer_en or primary,
            "answer_zh": answer_zh,
            "confidence": round(float(confidence), 3),
            "coverage": round(float(coverage), 3),
            "best_score": round(float(best_score), ROUND),
            "query_terms": query_terms,
            "known_terms": known_terms,
            "citations": citations,
            "evidence": evidence,
            "retrieved": len(evidence),
        }

    def _refusal(self, question: str, reason: str, best_score: float, query_terms: list[str]) -> dict:
        """构造“证据不足”的拒答结果：明确说明没有依据，并给出可执行建议。"""
        # ↓ 不同原因的提示语，前端可据此展示更有针对性的建议。
        messages = {
            "empty_index": (
                "The knowledge base is empty. Add a document before asking questions.",
                "知识库为空，请先添加文档再提问。",
            ),
            "no_domain_terms": (
                "This question does not share any term with the networking handbook, so I cannot answer it from the knowledge base. Try asking about a protocol covered by the handbook.",
                "这个问题与网络协议手册没有任何共同术语，无法基于知识库回答。请尝试询问手册覆盖的协议。",
            ),
            "low_retrieval_score": (
                "The retrieved passages are too weak to support an answer. I would rather refuse than guess.",
                "召回段落的匹配度过低，不足以支撑回答。宁可拒答，也不猜测。",
            ),
            "low_term_coverage": (
                "Only a small part of the question appears in the handbook. Please add more specific protocol terms.",
                "问题中只有少部分术语出现在手册里。请补充更具体的协议名称或术语。",
            ),
            "no_supporting_sentence": (
                "Relevant passages were found, but no sentence actually answers the question. Please rephrase it.",
                "找到了相关段落，但没有句子能直接回答问题。请换一种问法或补充细节。",
            ),
        }
        # ↓ 取对应语言文案，缺失时使用通用兜底。
        text_en, text_zh = messages.get(reason, messages["low_retrieval_score"])
        # ↓ 返回。
        return {
            "ok": True,
            "refused": True,
            "refusal_reason": reason,
            "answer": text_en,
            "answer_en": text_en,
            "answer_zh": text_zh,
            "confidence": round(min(0.34, 0.05 + max(0.0, best_score)), 3),
            "coverage": 0.0,
            "best_score": round(float(best_score), ROUND),
            "query_terms": query_terms,
            "known_terms": [],
            "citations": [],
            "evidence": [],
            "retrieved": 0,
        }


def _term_overlap(question_terms: set, sentence_terms: set) -> set:
    """计算问题词与句子词的交集，并容忍英文词形变化。

    为什么需要：问题写 device/classes，正文可能写 devices/class；
    精确集合比较会把它们当成不匹配，导致明明召回了正确段落却抽不出句子。
    规则：长度不小于 4 的纯字母词，只要前 5 个字符相同就算同族词。
    """
    # ↓ 先取精确交集。
    matched = set(question_terms) & set(sentence_terms)
    # ↓ 再补充词形变化。
    for term in set(question_terms) - matched:
        # ↓ 缩写扩展：ARP → address resolution protocol。
        expansion = ACRONYMS.get(term)
        if expansion:
            # ↓ 全称的每个词都出现在句子里才算命中。
            words = expansion.split()
            if words and all(word in sentence_terms for word in words):
                matched.add(term)
                continue
        # ↓ 太短或非纯字母的词不做模糊匹配。
        if len(term) < 4 or not term.isalpha():
            continue
        # ↓ 前缀。
        prefix = term[:5]
        # ↓ 逐个句子词比较。
        for candidate in sentence_terms:
            # ↓ 双向前缀匹配：device↔devices、class↔classes。
            if candidate.startswith(prefix) or term.startswith(candidate[:5]):
                matched.add(term)
                break
    # ↓ 返回命中的问题词。
    return matched


def _similar_sentence(left: str, right: str) -> bool:
    """判断两句是否几乎重复：用词集合 Jaccard 相似度做快速去重。"""
    # ↓ 词集合。
    left_terms = set(_tokens(left))
    right_terms = set(_tokens(right))
    # ↓ 任一句为空则视为不重复。
    if not left_terms or not right_terms:
        return False
    # ↓ 交集与并集。
    intersection = len(left_terms & right_terms)
    union = len(left_terms | right_terms)
    # ↓ Jaccard 大于 0.8 视为重复。
    return union > 0 and (intersection / union) >= 0.8


def build_index(chunks: list[dict]) -> RagIndex:
    """便捷函数：用块列表构建索引。"""
    # ↓ 直接构造。
    return RagIndex(chunks)
