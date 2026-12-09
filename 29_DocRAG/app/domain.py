# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含中文注释与中文文案，必须使用 UTF-8。
"""
domain.py —— 智能文档问答系统（RAG）的业务后端。

核心流程：
1. 启动时把 data_seed/handbook.json 的 47 个章节切块写入数据库，形成默认知识库；
2. 用户可粘贴或上传新文档，系统按“章节 + 句子滑窗”切块并加入同一索引；
3. 提问时用 BM25 + TF-IDF 混合召回，再用 LSA 语义相似度重排；
4. 在候选段落中做句级打分，抽取 2~3 句组成答案，并为每句标注文档、章节与段落号；
5. 证据不足时明确拒答，避免把“看起来相关”的段落拼成幻觉答案；
6. 提供知识库统计、检索接口、历史记录、模型指标与管理端总览。

所有接口都在 /api/domain 下，除说明外均需登录；
文档删除与历史详情都做归属校验：普通用户只能操作自己的记录，管理员可以查看全部。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 解析请求体、读写模型指标与引用 JSON。
import os  # ↑ 拼接种子、模型与上传目录路径。
import re  # ↑ 提取文档标题与判断中文。
import threading  # ↑ 索引构建需要加锁，避免并发请求重复训练。
import time  # ↑ 统计问答耗时，写入历史记录。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、当前用户与请求对象。

from . import config, db, rag  # ↑ 路径、数据库访问与 RAG 算法核心。
from .auth import login_required  # ↑ 业务接口默认要求登录。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("doc_rag", __name__, url_prefix="/api/domain")


# ============================================================================
# 一、只读资源与全局索引缓存
# ============================================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或格式错误时返回默认值，保证应用总能启动。"""
    # ↓ try 包裹整个读取过程。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析 JSON。
            return json.load(fh)
    except Exception:
        # ↓ 任何异常都退化为默认值。
        return default


# ↓ 手册原文：种子阶段写库，也是“一键载入示例”的标题来源。
HANDBOOK = _load_json(os.path.join(config.SEED_DIR, "handbook.json"), {})
# ↓ 示例问题：前端“示例问题”按钮与训练评估共用。
QA_SEED = _load_json(os.path.join(config.SEED_DIR, "qa_seed.json"), {})
# ↓ 章节索引：id → 章节字典，用于把示例问题映射到可读标题。
SECTION_BY_ID = {str(item.get("id")): item for item in (HANDBOOK.get("sections") or []) if isinstance(item, dict)}
# ↓ 模型指标：由 ml/train_rag.py 生成，缺失时接口仍可返回空指标。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "rag_meta.json"), {})
# ↓ 索引缓存：避免每个请求都重新训练 TF-IDF / BM25 / LSA。
_INDEX_CACHE = None
# ↑ 初始为 None，第一次提问或检索时构建。
_INDEX_SIGNATURE = None
# ↑ 缓存对应的数据版本（文档数、块数、最大块 ID），数据变化时自动失效。
_INDEX_LOCK = threading.Lock()


# ↑ 构建索引时加锁，防止多个线程同时做 SVD 导致 CPU 抖动。


def _db_index_signature() -> tuple:
    """读取知识库的“版本号”，用于判断缓存是否仍然有效。"""
    # ↓ 统计文档数、块数与最大块 ID。
    row = db.query(
        "SELECT (SELECT COUNT(*) FROM rag_documents) AS docs, "
        "(SELECT COUNT(*) FROM rag_chunks) AS chunks, "
        "(SELECT COALESCE(MAX(id), 0) FROM rag_chunks) AS max_id",
        one=True,
    )
    # ↓ 返回元组。
    return (int(row["docs"]), int(row["chunks"]), int(row["max_id"]))


def _load_chunks_from_db() -> list[dict]:
    """从数据库读取全部块并组装成 rag.RagIndex 需要的结构。"""
    # ↓ 联表读取文档标题，引用中要显示“来自哪份文档”。
    rows = db.query(
        "SELECT c.*, d.title AS document_title, d.title_zh AS document_title_zh, d.is_seed AS is_seed "
        "FROM rag_chunks c JOIN rag_documents d ON d.id = c.document_id "
        "ORDER BY c.document_id, c.ordinal"
    )
    # ↓ 结果列表。
    chunks: list[dict] = []
    # ↓ 逐行转换。
    for row in rows:
        # ↓ 追加块；字段名与 rag.RagIndex 约定一致。
        chunks.append({
            "id": int(row["id"]),
            "document_id": int(row["document_id"]),
            "document_title": row["document_title"] or "",
            "document_title_zh": row["document_title_zh"] or "",
            "section_key": row["section_key"] or "",
            "section_index": int(row["section_index"] or 0),
            "title_en": row["title_en"] or "",
            "title_zh": row["title_zh"] or "",
            "summary_zh": row["summary_zh"] or "",
            "paragraph": int(row["paragraph"] or 0),
            "text": row["text"] or "",
            "search_text": row["search_text"] or "",
            "tokens": int(row["token_count"] or 0),
        })
    # ↓ 返回。
    return chunks


def get_index(force: bool = False):
    """获取全局索引；数据变化或 force=True 时重新构建。"""
    # ↓ 声明要修改的全局变量。
    global _INDEX_CACHE, _INDEX_SIGNATURE
    # ↓ 加锁：同一时刻只允许一个线程构建索引。
    with _INDEX_LOCK:
        # ↓ 读取当前数据版本。
        try:
            signature = _db_index_signature()
        except Exception:
            # ↓ 表尚未创建时返回空版本，避免启动早期访问报错。
            signature = (0, 0, 0)
        # ↓ 缓存命中且版本一致，直接返回。
        if _INDEX_CACHE is not None and _INDEX_SIGNATURE == signature and not force:
            return _INDEX_CACHE
        # ↓ 读取全部块。
        chunks = _load_chunks_from_db()
        # ↓ 构建索引（TF-IDF + BM25 + LSA）。
        _INDEX_CACHE = rag.RagIndex(chunks)
        # ↓ 记录版本。
        _INDEX_SIGNATURE = signature
        # ↓ 返回。
        return _INDEX_CACHE


def invalidate_index() -> None:
    """文档新增或删除后让缓存失效，下一次请求会自动重建。"""
    # ↓ 声明全局变量。
    global _INDEX_CACHE, _INDEX_SIGNATURE
    # ↓ 清空缓存与版本号。
    _INDEX_CACHE = None
    _INDEX_SIGNATURE = None


# ============================================================================
# 二、数据库表结构与种子数据
# ============================================================================

# ↓ 业务表：文档、块、问答历史。
SCHEMA = """
         -- ↓ 文档表：一份文档对应一本手册或一次粘贴/上传。
         CREATE TABLE IF NOT EXISTS rag_documents
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 0 表示系统种子文档，其余为上传者
             title
             TEXT
             NOT
             NULL,          -- 文档标题
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文标题（可为空）
             source_type
             TEXT
             NOT
             NULL
             DEFAULT
             'paste',       -- seed / paste / upload
             source_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原始文件名
             content
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原文（用于重新切块与预览）
             char_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 字符数
             chunk_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 块数
             is_seed
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 1 表示内置手册，禁止删除
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );

-- ↓ 块表：RAG 检索的最小单位，保存展示文本与检索文本。
         CREATE TABLE IF NOT EXISTS rag_chunks
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             document_id
             INTEGER
             NOT
             NULL,          -- 所属文档
             ordinal
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 文档内顺序
             paragraph
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 章节内段号（引用展示）
             section_key
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 章节稳定键
             section_index
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 章节序号
             title_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 章节英文标题
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 章节中文标题
             summary_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 章节中文摘要
             text
             TEXT
             NOT
             NULL,          -- 展示与答案抽取使用的正文
             search_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 加入标题与摘要后的检索文本
             token_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 词数
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             document_id
         ) REFERENCES rag_documents
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ 问答历史：保存问题、答案、引用与置信度，支持回顾与统计。
         CREATE TABLE IF NOT EXISTS rag_queries
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 提问用户
             question
             TEXT
             NOT
             NULL,          -- 问题
             answer
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 主答案
             answer_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文要点
             refused
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 1 表示证据不足拒答
             refusal_reason
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 拒答原因代码
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 置信度
             top_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 最高检索分
             citations_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 引用 JSON
             evidence_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 证据块 JSON
             latency_ms
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 耗时（毫秒）
             created_at
             TEXT
             NOT
             NULL           -- 提问时间
         );

-- ↓ 文档列表按时间排序的索引。
         CREATE INDEX IF NOT EXISTS idx_rag_documents_time ON rag_documents(created_at DESC);
-- ↓ 块按文档顺序查询的索引。
         CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc ON rag_chunks(document_id, ordinal);
-- ↓ 历史按用户与时间查询的索引。
         CREATE INDEX IF NOT EXISTS idx_rag_queries_user ON rag_queries(user_id, created_at DESC); \
         """


def seed(conn) -> None:
    """创建表并写入内置手册；只在文档表为空时执行，保证幂等。"""
    # ↓ 建表。
    conn.executescript(SCHEMA)
    # ↓ 已有文档则直接返回，避免重复插入。
    if conn.execute("SELECT COUNT(*) FROM rag_documents").fetchone()[0]:
        return
    # ↓ 章节列表。
    sections = HANDBOOK.get("sections") or []
    # ↓ 没有手册数据时保持空库，接口会返回空提示而不是崩溃。
    if not sections:
        return
    # ↓ 文档标题。
    title = HANDBOOK.get("title_en") or "Networking Protocol Handbook"
    # ↓ 中文标题。
    title_zh = HANDBOOK.get("title_zh") or "计算机网络协议手册"
    # ↓ 原文：把标题与正文拼起来，便于详情页预览。
    content = "\n\n".join(
        "# " + str(section.get("title_en") or "") + "\n" + str(section.get("body_en") or "")
        for section in sections
    )
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 插入文档，user_id=0 表示系统内置。
    cursor = conn.execute(
        "INSERT INTO rag_documents(user_id, title, title_zh, source_type, source_name, content, char_count, chunk_count, is_seed, created_at) "
        "VALUES(0, ?, ?, 'seed', 'handbook.json', ?, ?, 0, 1, ?)",
        (title, title_zh, content, len(content), now),
    )
    # ↓ 文档 ID。
    document_id = int(cursor.lastrowid)
    # ↓ 收集块，供种子历史生成答案。
    chunks: list[dict] = []
    # ↓ 逐章节切块。
    for section_index, section in enumerate(sections, 1):
        # ↓ 切块。
        for chunk in rag.chunks_for_section(document_id, section_index, section):
            # ↓ 补文档标题。
            chunk["document_title"] = title
            # ↓ 插入。
            chunk_cursor = conn.execute(
                "INSERT INTO rag_chunks(document_id, ordinal, paragraph, section_key, section_index, title_en, title_zh, summary_zh, text, search_text, token_count, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    document_id,
                    len(chunks) + 1,
                    chunk["paragraph"],
                    chunk["section_key"],
                    chunk["section_index"],
                    chunk["title_en"],
                    chunk["title_zh"],
                    chunk["summary_zh"],
                    chunk["text"],
                    chunk["search_text"],
                    chunk["tokens"],
                    now,
                ),
            )
            # ↓ 记录数据库 ID，引用中需要它。
            chunk["id"] = int(chunk_cursor.lastrowid)
            # ↓ 加入列表。
            chunks.append(chunk)
    # ↓ 更新块数。
    conn.execute("UPDATE rag_documents SET chunk_count = ? WHERE id = ?", (len(chunks), document_id))
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 只有存在 demo 且没有历史时才写入示例历史。
    if demo and not conn.execute("SELECT COUNT(*) FROM rag_queries").fetchone()[0] and chunks:
        # ↓ 取第一道示例问题。
        items = QA_SEED.get("items") or []
        # ↓ 问题文本。
        question = str((items[0] if items else {}).get("question") or "What is the difference between TCP and UDP?")
        # ↓ 用当前块构建临时索引并生成真实答案，保证示例与线上逻辑一致。
        try:
            # ↓ 构建索引。
            index = rag.RagIndex(chunks)
            # ↓ 计时。
            started = time.perf_counter()
            # ↓ 生成答案。
            result = index.answer(question)
            # ↓ 耗时。
            latency = int((time.perf_counter() - started) * 1000)
            # ↓ 写入历史。
            conn.execute(
                "INSERT INTO rag_queries(user_id, question, answer, answer_zh, refused, refusal_reason, confidence, top_score, citations_json, evidence_json, latency_ms, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    demo[0], question, result["answer"], result["answer_zh"], 1 if result["refused"] else 0,
                    result["refusal_reason"], float(result["confidence"]), float(result["best_score"]),
                    json.dumps(result["citations"], ensure_ascii=False),
                    json.dumps(result["evidence"], ensure_ascii=False),
                    latency, now,
                ),
            )
        except Exception:
            # ↓ 示例历史失败不影响知识库导入，启动时应继续。
            pass
    # ↓ 提交种子数据。
    conn.commit()


# ============================================================================
# 三、通用转换与安全读取
# ============================================================================

def _document_payload(row: dict, username: str = "") -> dict:
    """把文档数据库行转成前端结构。"""
    # ↓ 当前用户 ID。
    user_id = int(g.user["id"]) if g.user else 0
    # ↓ 是否管理员。
    is_admin = bool(g.user and g.user["role"] == "admin")
    # ↓ 返回。
    return {
        "id": int(row["id"]),
        "user_id": int(row["user_id"]),
        "owner": username or ("system" if int(row["user_id"]) == 0 else "user-" + str(row["user_id"])),
        "title": row["title"],
        "title_zh": row["title_zh"],
        "source_type": row["source_type"],
        "source_name": row["source_name"],
        "char_count": int(row["char_count"]),
        "chunk_count": int(row["chunk_count"]),
        "is_seed": bool(row["is_seed"]),
        "is_mine": int(row["user_id"]) == user_id,
        "can_delete": (not bool(row["is_seed"])) and (int(row["user_id"]) == user_id or is_admin),
        "created_at": row["created_at"],
    }


def _chunk_payload(row: dict) -> dict:
    """把块数据库行转成前端结构（含引用所需的章节与段落信息）。"""
    # ↓ 返回。
    return {
        "id": int(row["id"]),
        "document_id": int(row["document_id"]),
        "document_title": row.get("document_title") or "",
        "ordinal": int(row["ordinal"]),
        "paragraph": int(row["paragraph"]),
        "section_key": row["section_key"],
        "section_index": int(row["section_index"]),
        "title_en": row["title_en"],
        "title_zh": row["title_zh"],
        "summary_zh": row["summary_zh"],
        "text": row["text"],
        "token_count": int(row["token_count"]),
        "created_at": row["created_at"],
    }


def _owned_document(document_id: int) -> dict | None:
    """读取文档并校验删除权限：内置文档不可删，普通用户只能删自己的。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM rag_documents WHERE id = ?", (document_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 内置文档保护：删除后无法自动恢复，因此一律拒绝。
    if int(row["is_seed"]):
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _owned_query(query_id: int) -> dict | None:
    """读取问答历史并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM rag_queries WHERE id = ?", (query_id,), one=True)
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


def _read_uploaded_text(stored_name: str) -> tuple[str, str]:
    """安全读取平台上传目录中的纯文本文件，返回 (文本, 安全文件名)。"""
    # ↓ 只允许纯文件名，禁止路径穿越。
    name = os.path.basename(str(stored_name or ""))
    # ↓ 与原值不一致说明包含目录分隔符。
    if not name or name != str(stored_name) or name.startswith("."):
        raise ValueError("Invalid stored file name.")
    # ↓ 扩展名。
    ext = os.path.splitext(name)[1].lower()
    # ↓ 只支持可直接解码的纯文本格式；PDF/DOCX 需要额外依赖，诚实拒绝。
    if ext not in (".txt", ".md", ".markdown", ".log", ".csv", ".json"):
        raise ValueError("Only .txt, .md, .log, .csv and .json files are supported. Please paste the text instead.")
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, name)
    # ↓ 文件必须存在。
    if not os.path.isfile(path):
        raise FileNotFoundError("The uploaded file was not found on disk.")
    # ↓ 读取二进制，最多 400KB，避免超大文件拖慢切块。
    with open(path, "rb") as fh:
        raw = fh.read(400 * 1024)
    # ↓ 依次尝试常见编码。
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        # ↓ 尝试解码。
        try:
            # ↓ 成功返回。
            return raw.decode(encoding), name
        except UnicodeDecodeError:
            # ↓ 失败继续尝试。
            continue
    # ↓ 全部失败时忽略坏字符，保证仍可导入。
    return raw.decode("utf-8", errors="ignore"), name


def _safe_json_list(text: str) -> list:
    """把数据库里的 JSON 字符串解析成列表，损坏时返回空列表。"""
    # ↓ try 包裹。
    try:
        # ↓ 解析。
        value = json.loads(text or "[]")
        # ↓ 必须是列表。
        return value if isinstance(value, list) else []
    except Exception:
        # ↓ 损坏返回空。
        return []


# ============================================================================
# 四、HTTP 路由：知识库与文档
# ============================================================================

@bp.get("/ping")
@login_required
def ping():
    """连通性自检：返回模块名、用户与索引状态。"""
    # ↓ 统计块数。
    row = db.query("SELECT COUNT(*) AS c FROM rag_chunks", one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "module": "doc_rag", "user": g.user["username"], "chunks": int(row["c"])})


@bp.get("/samples")
@login_required
def samples():
    """返回内置示例问题，前端一键填入输入框。"""
    # ↓ 结果。
    items: list[dict] = []
    # ↓ 遍历种子问题。
    for item in QA_SEED.get("items") or []:
        # ↓ 期望章节。
        section = SECTION_BY_ID.get(str(item.get("expected_section"))) or {}
        # ↓ 追加。
        items.append({
            "id": item.get("id"),
            "question": item.get("question"),
            "question_zh": item.get("question_zh"),
            "expected_section": item.get("expected_section"),
            "section_title_en": section.get("title_en", ""),
            "section_title_zh": section.get("title_zh", ""),
            "difficulty": item.get("difficulty", "medium"),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/documents")
@login_required
def list_documents():
    """列出知识库中的全部文档（知识库是共享的，所有登录用户都能检索）。"""
    # ↓ 联表取上传者用户名。
    rows = db.query(
        "SELECT d.*, u.username AS owner_name FROM rag_documents d "
        "LEFT JOIN users u ON u.id = d.user_id "
        "ORDER BY d.is_seed DESC, d.id DESC"
    )
    # ↓ 转换。
    items = [_document_payload(row, row.get("owner_name") or "") for row in rows]
    # ↓ 汇总。
    total_chunks = sum(item["chunk_count"] for item in items)
    total_chars = sum(item["char_count"] for item in items)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": items,
        "totals": {"documents": len(items), "chunks": total_chunks, "chars": total_chars},
    })


@bp.post("/documents")
@login_required
def add_document():
    """新增文档：支持直接粘贴正文，也支持先上传再按 stored_name 读取。"""
    # ↓ 解析 JSON。
    data = request.get_json(silent=True) or {}
    # ↓ 标题。
    title = str(data.get("title") or "").strip()[:160]
    # ↓ 正文。
    content = str(data.get("content") or "").strip()
    # ↓ 上传文件名。
    stored_name = str(data.get("stored_name") or "").strip()
    # ↓ 来源类型。
    source_type = str(data.get("source_type") or ("upload" if stored_name else "paste")).strip()[:20]
    # ↓ 原始文件名。
    source_name = str(data.get("source_name") or "").strip()[:200]
    # ↓ 没有正文但有上传文件：从上传目录读取。
    if not content and stored_name:
        try:
            # ↓ 读取文本。
            content, safe_name = _read_uploaded_text(stored_name)
            # ↓ 补来源名。
            source_name = source_name or safe_name
            # ↓ 标记为上传。
            source_type = "upload"
        except (ValueError, FileNotFoundError) as exc:
            # ↓ 读取失败返回 400。
            return jsonify({"ok": False, "error": "bad_file", "message": str(exc)}), 400
    # ↓ 正文长度下限：太短的文本切不出有意义的块。
    if len(content) < 120:
        return jsonify(
            {"ok": False, "error": "too_short", "message": "Please provide at least 120 characters of text."}), 400
    # ↓ 长度上限：防止超长文本拖慢索引重建。
    content = content[:200000]
    # ↓ 标题兜底：文件名 → 第一行 → 默认值。
    if not title:
        first_line = content.splitlines()[0].strip() if content.splitlines() else ""
        title = (source_name or first_line or "Untitled document")[:160]
    # ↓ 中文标题：标题本身是中文时直接复用。
    title_zh = title if re.search(r"[\u4e00-\u9fa5]", title) else ""
    # ↓ 先切块（document_id 先填 0，插入后再回填）。
    chunks = rag.chunks_for_document(0, title, content)
    # ↓ 空块拒绝。
    if not chunks:
        return jsonify(
            {"ok": False, "error": "no_chunks", "message": "The document could not be split into chunks."}), 400
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 插入文档。
    document_id = db.execute(
        "INSERT INTO rag_documents(user_id, title, title_zh, source_type, source_name, content, char_count, chunk_count, is_seed, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,0,?)",
        (g.user["id"], title, title_zh, source_type, source_name, content, len(content), len(chunks), now),
    )
    # ↓ 逐块插入。
    for ordinal, chunk in enumerate(chunks, 1):
        # ↓ 写入数据库。
        db.execute(
            "INSERT INTO rag_chunks(document_id, ordinal, paragraph, section_key, section_index, title_en, title_zh, summary_zh, text, search_text, token_count, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                document_id, ordinal, chunk["paragraph"], chunk["section_key"], chunk["section_index"],
                chunk["title_en"], chunk["title_zh"], chunk["summary_zh"], chunk["text"],
                chunk["search_text"], chunk["tokens"], now,
            ),
        )
    # ↓ 让缓存失效。
    invalidate_index()
    # ↓ 审计。
    db.write_audit("rag.document_add", f"doc={document_id} chunks={len(chunks)} title={title[:60]}")
    # ↓ 读取刚插入的行。
    row = db.query("SELECT * FROM rag_documents WHERE id = ?", (document_id,), one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "document": _document_payload(row, g.user["username"]),
        "chunks": len(chunks),
        "message": "Document added to the knowledge base.",
    })


@bp.get("/documents/<int:document_id>")
@login_required
def document_detail(document_id: int):
    """返回单个文档的元信息与全部块（用于预览）。"""
    # ↓ 文档。
    row = db.query(
        "SELECT d.*, u.username AS owner_name FROM rag_documents d LEFT JOIN users u ON u.id=d.user_id WHERE d.id = ?",
        (document_id,), one=True,
    )
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Document not found."}), 404
    # ↓ 块列表。
    chunks = db.query(
        "SELECT c.*, d.title AS document_title FROM rag_chunks c JOIN rag_documents d ON d.id=c.document_id "
        "WHERE c.document_id = ? ORDER BY c.ordinal",
        (document_id,),
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "document": _document_payload(row, row.get("owner_name") or ""),
        "chunks": [_chunk_payload(chunk) for chunk in chunks],
    })


@bp.delete("/documents/<int:document_id>")
@login_required
def delete_document(document_id: int):
    """删除文档及其全部块；内置手册受保护。"""
    # ↓ 读取并校验。
    row = _owned_document(document_id)
    # ↓ 不存在、无权限或内置文档。
    if not row:
        # ↓ 区分内置文档，给出明确提示。
        seed = db.query("SELECT is_seed FROM rag_documents WHERE id = ?", (document_id,), one=True)
        if seed and int(seed["is_seed"]):
            return jsonify(
                {"ok": False, "error": "seed_protected", "message": "The seeded handbook cannot be deleted."}), 400
        return jsonify({"ok": False, "error": "not_found", "message": "Document not found or not owned by you."}), 404
    # ↓ 删除块。
    db.execute("DELETE FROM rag_chunks WHERE document_id = ?", (document_id,))
    # ↓ 删除文档。
    db.execute("DELETE FROM rag_documents WHERE id = ?", (document_id,))
    # ↓ 缓存失效。
    invalidate_index()
    # ↓ 审计。
    db.write_audit("rag.document_delete", f"doc={document_id} title={str(row['title'])[:60]}")
    # ↓ 返回。
    return jsonify({"ok": True, "message": "Document deleted."})


@bp.get("/chunks/<int:chunk_id>")
@login_required
def chunk_detail(chunk_id: int):
    """返回单个块及其所属文档信息，便于从引用跳转查看原文。"""
    # ↓ 联表查询。
    row = db.query(
        "SELECT c.*, d.title AS document_title, d.title_zh AS document_title_zh "
        "FROM rag_chunks c JOIN rag_documents d ON d.id=c.document_id WHERE c.id = ?",
        (chunk_id,), one=True,
    )
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Chunk not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "chunk": _chunk_payload(row)})


# ============================================================================
# 五、HTTP 路由：问答与检索
# ============================================================================

@bp.post("/ask")
@login_required
def ask():
    """RAG 问答：检索 → 重排 → 抽取答案 → 引用 → 置信度 / 拒答。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 问题。
    question = str(data.get("question") or "").strip()
    # ↓ 长度校验。
    if len(question) < 2:
        return jsonify({"ok": False, "error": "empty", "message": "Please type a question."}), 400
    # ↓ 截断，避免超长输入。
    question = question[:500]
    # ↓ 证据块数量，允许前端调整。
    try:
        k = max(2, min(10, int(data.get("k") or rag.EVIDENCE_K)))
    except (TypeError, ValueError):
        k = rag.EVIDENCE_K
    # ↓ 获取索引（首次会构建，后续走缓存）。
    index = get_index()
    # ↓ 计时开始。
    started = time.perf_counter()
    # ↓ 生成答案。
    result = index.answer(question, k=k)
    # ↓ 耗时（毫秒）。
    latency_ms = int((time.perf_counter() - started) * 1000)
    # ↓ 保存历史。
    query_id = db.execute(
        "INSERT INTO rag_queries(user_id, question, answer, answer_zh, refused, refusal_reason, confidence, top_score, citations_json, evidence_json, latency_ms, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            g.user["id"], question, result["answer"], result["answer_zh"],
            1 if result["refused"] else 0, result["refusal_reason"],
            float(result["confidence"]), float(result["best_score"]),
            json.dumps(result["citations"], ensure_ascii=False),
            json.dumps(result["evidence"], ensure_ascii=False),
            latency_ms, db.now_iso(),
        ),
    )
    # ↓ 审计：记录是否拒答与置信度，便于管理端观察。
    db.write_audit("rag.ask", f"q={query_id} refused={int(result['refused'])} conf={result['confidence']}")
    # ↓ 补充数据库 ID 与耗时。
    result["query_id"] = query_id
    result["latency_ms"] = latency_ms
    # ↓ 返回。
    return jsonify(result)


@bp.post("/search")
@login_required
def search():
    """只检索不回答：返回 top-k 块与分项分数，供调试与“检索预览”使用。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 查询词。
    query = str(data.get("query") or data.get("q") or "").strip()
    # ↓ 空查询拒绝。
    if not query:
        return jsonify({"ok": False, "error": "empty", "message": "Please provide a search query."}), 400
    # ↓ 截断。
    query = query[:300]
    # ↓ 返回数量。
    try:
        k = max(1, min(20, int(data.get("k") or 8)))
    except (TypeError, ValueError):
        k = 8
    # ↓ 检索。
    hits = get_index().retrieve(query, k=k)
    # ↓ 去掉内部检索文本，减小响应体积。
    for hit in hits:
        hit.pop("search_text", None)
    # ↓ 返回。
    return jsonify({"ok": True, "query": query, "items": hits, "count": len(hits)})


# ============================================================================
# 六、HTTP 路由：历史记录
# ============================================================================

@bp.get("/history")
@login_required
def list_history():
    """列出当前用户的问答历史；管理员可加 all=1 查看全部。"""
    # ↓ 管理员且请求 all。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query(
            "SELECT q.*, u.username FROM rag_queries q LEFT JOIN users u ON u.id=q.user_id ORDER BY q.id DESC LIMIT 100"
        )
    else:
        rows = db.query("SELECT * FROM rag_queries WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 轻量列表。
    items: list[dict] = []
    # ↓ 逐行。
    for row in rows:
        # ↓ 引用数量。
        citations = _safe_json_list(row["citations_json"])
        # ↓ 追加。
        items.append({
            "id": int(row["id"]),
            "username": row.get("username") or "",
            "question": row["question"],
            "answer": (row["answer"] or "")[:240],
            "refused": bool(row["refused"]),
            "refusal_reason": row["refusal_reason"],
            "confidence": float(row["confidence"]),
            "top_score": float(row["top_score"]),
            "latency_ms": int(row["latency_ms"]),
            "citations": len(citations),
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:query_id>")
@login_required
def history_detail(query_id: int):
    """返回单条历史的完整答案、引用与证据。"""
    # ↓ 读取并校验。
    row = _owned_query(query_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "History record not found."}), 404
    # ↓ 引用。
    citations = _safe_json_list(row["citations_json"])
    # ↓ 证据。
    evidence = _safe_json_list(row["evidence_json"])
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "item": {
            "id": int(row["id"]),
            "question": row["question"],
            "answer": row["answer"],
            "answer_zh": row["answer_zh"],
            "refused": bool(row["refused"]),
            "refusal_reason": row["refusal_reason"],
            "confidence": float(row["confidence"]),
            "top_score": float(row["top_score"]),
            "latency_ms": int(row["latency_ms"]),
            "citations": citations,
            "evidence": evidence,
            "created_at": row["created_at"],
        },
    })


@bp.delete("/history/<int:query_id>")
@login_required
def delete_history(query_id: int):
    """删除一条问答历史。"""
    # ↓ 校验。
    row = _owned_query(query_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "History record not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM rag_queries WHERE id = ?", (query_id,))
    # ↓ 审计。
    db.write_audit("rag.history_delete", f"q={query_id}")
    # ↓ 返回。
    return jsonify({"ok": True, "message": "History record deleted."})


# ============================================================================
# 七、HTTP 路由：统计、模型与管理端
# ============================================================================

@bp.get("/stats")
@login_required
def stats():
    """知识库统计 + 使用统计 + 模型指标。"""
    # ↓ 文档汇总。
    docs = db.query(
        "SELECT COUNT(*) AS documents, COALESCE(SUM(chunk_count),0) AS chunks, "
        "COALESCE(SUM(char_count),0) AS chars, COALESCE(SUM(is_seed),0) AS seed_docs "
        "FROM rag_documents", one=True,
    )
    # ↓ 块汇总。
    chunks = db.query(
        "SELECT COUNT(*) AS chunks, COALESCE(SUM(token_count),0) AS tokens, "
        "COALESCE(AVG(LENGTH(text)),0) AS avg_chars FROM rag_chunks", one=True,
    )
    # ↓ 章节数：同一文档内 section_key 去重。
    sections = db.query("SELECT COUNT(*) AS c FROM (SELECT DISTINCT document_id, section_key FROM rag_chunks)",
                        one=True)
    # ↓ 使用统计。
    usage = db.query(
        "SELECT COUNT(*) AS total, COALESCE(SUM(refused),0) AS refused, "
        "COALESCE(AVG(confidence),0) AS avg_confidence, COALESCE(AVG(latency_ms),0) AS avg_latency "
        "FROM rag_queries", one=True,
    )
    # ↓ 拒答原因分布。
    reasons = db.query(
        "SELECT refusal_reason, COUNT(*) AS c FROM rag_queries WHERE refused = 1 GROUP BY refusal_reason ORDER BY c DESC"
    )
    # ↓ 每个文档的块数。
    per_document = db.query(
        "SELECT id, title, chunk_count, char_count, is_seed FROM rag_documents ORDER BY is_seed DESC, id DESC"
    )
    # ↓ 最近的问答。
    recent = db.query(
        "SELECT id, question, refused, confidence, latency_ms, created_at FROM rag_queries ORDER BY id DESC LIMIT 5"
    )
    # ↓ 模型统计：优先使用训练产物，缺失时用数据库实时统计兜底。
    model_stats = dict((MODEL_META or {}).get("stats") or {})
    # ↓ 补上训练产物的核心指标。
    model_metrics = dict((MODEL_META or {}).get("metrics") or {})
    # ↓ 修正模型统计中的块数/文档数，使其反映“当前知识库”而不只是训练时的手册。
    model_stats.update({
        "documents": int(docs["documents"]),
        "chunks": int(chunks["chunks"]),
        "sections": int(sections["c"]),
        "chars": int(docs["chars"]),
        "tokens": int(chunks["tokens"]),
        "avg_chars_per_chunk": round(float(chunks["avg_chars"]), 1),
        "seed_documents": int(docs["seed_docs"]),
        "user_documents": int(docs["documents"]) - int(docs["seed_docs"]),
    })
    # ↓ 计算弃答率。
    total_queries = int(usage["total"])
    refused_queries = int(usage["refused"])
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "kb": model_stats,
        "usage": {
            "queries": total_queries,
            "refused": refused_queries,
            "refusal_rate": round(refused_queries / float(total_queries), 4) if total_queries else 0.0,
            "avg_confidence": round(float(usage["avg_confidence"]), 3),
            "avg_latency_ms": round(float(usage["avg_latency"]), 1),
            "by_reason": [{"reason": row["refusal_reason"], "count": int(row["c"])} for row in reasons],
        },
        "metrics": {
            "recall_at_1": model_metrics.get("recall_at_1", 0),
            "recall_at_3": model_metrics.get("recall_at_3", 0),
            "recall_at_5": model_metrics.get("recall_at_5", 0),
            "mrr": model_metrics.get("mrr", 0),
            "answer_term_hit_rate": model_metrics.get("answer_term_hit_rate", 0),
            "refusal_accuracy": ((MODEL_META or {}).get("refusal") or {}).get("refusal_accuracy", 0),
            "questions": model_metrics.get("questions", 0),
        },
        "documents": per_document,
        "recent": recent,
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：算法、参数、训练指标与限制说明所需的数据。"""
    # ↓ 模型元数据。
    meta = MODEL_META or {}
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "ready": bool(meta),
        "name": "Hybrid BM25 + TF-IDF retrieval with LSA re-ranking",
        "kind": meta.get("kind", "hybrid_bm25_tfidf_lsa"),
        "trained_at": meta.get("trained_at", ""),
        "method": meta.get("method", ""),
        "config": meta.get("config", {}),
        "stats": meta.get("stats", {}),
        "metrics": meta.get("metrics", {}),
        "refusal": meta.get("refusal", {}),
        "pipeline": [
            {"key": "chunk", "title_en": "Chunking", "title_zh": "文档切分"},
            {"key": "recall", "title_en": "Hybrid recall", "title_zh": "混合召回"},
            {"key": "rerank", "title_en": "LSA re-ranking", "title_zh": "LSA 重排"},
            {"key": "extract", "title_en": "Extractive answer", "title_zh": "抽取式回答"},
            {"key": "guard", "title_en": "Hallucination guard", "title_zh": "幻觉防护"},
        ],
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全局知识库与使用情况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 文档/块/问答总数。
    totals = db.query(
        "SELECT (SELECT COUNT(*) FROM rag_documents) AS documents, "
        "(SELECT COUNT(*) FROM rag_chunks) AS chunks, "
        "(SELECT COUNT(*) FROM rag_queries) AS queries, "
        "(SELECT COUNT(DISTINCT user_id) FROM rag_queries) AS active_users",
        one=True,
    )
    # ↓ 按用户统计。
    by_user = db.query(
        "SELECT q.user_id, COALESCE(u.username, 'unknown') AS username, COUNT(*) AS c, "
        "COALESCE(SUM(q.refused),0) AS refused FROM rag_queries q "
        "LEFT JOIN users u ON u.id=q.user_id GROUP BY q.user_id ORDER BY c DESC LIMIT 20"
    )
    # ↓ 最近问答。
    recent = db.query(
        "SELECT q.id, q.question, q.refused, q.confidence, q.created_at, COALESCE(u.username,'unknown') AS username "
        "FROM rag_queries q LEFT JOIN users u ON u.id=q.user_id ORDER BY q.id DESC LIMIT 20"
    )
    # ↓ 按文档统计。
    documents = db.query(
        "SELECT id, title, chunk_count, char_count, is_seed, created_at FROM rag_documents ORDER BY id DESC"
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "totals": {
            "documents": int(totals["documents"]),
            "chunks": int(totals["chunks"]),
            "queries": int(totals["queries"]),
            "active_users": int(totals["active_users"]),
        },
        "by_user": by_user,
        "recent": recent,
        "documents": documents,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载到 Flask 应用。
    app.register_blueprint(bp)
