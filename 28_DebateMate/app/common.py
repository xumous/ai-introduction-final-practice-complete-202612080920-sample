# -*- coding: utf-8 -*-
# ↑ 编码声明：保证中文注释在任何 Windows 编辑器里正确显示。
"""
common.py —— 平台通用接口：健康检查、应用信息、公告、反馈、上传与文件读取。

为什么需要这些“公共接口”：
1. 30 个项目虽然业务不同，但都需要“检查服务是否活着”“查看公告”“提交反馈”“上传文件”；
2. 把这些能力放进平台层，业务模块（domain.py）就可以专注于算法与领域数据；
3. 统一接口也统一了安全策略（鉴权、白名单、大小限制），避免每个项目各写一套。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import os  # ↑ 路径拼接与文件大小判断。
import time  # ↑ 健康检查返回服务器时间。
from datetime import datetime, timezone  # ↑ 生成可读时间戳。

from flask import Blueprint, g, jsonify, request, send_from_directory  # ↑ Flask 路由、请求与文件响应。

from . import config, db, meta  # ↑ 配置、数据层、项目元信息。
from .auth import login_required  # ↑ 复用登录装饰器，保证只有登录用户才能上传/反馈。

# ↓ 公共蓝图：所有路由以 /api 开头（不额外加前缀，保持 URL 简洁）。
common_bp = Blueprint("common", __name__, url_prefix="/api")


@common_bp.get("/health")
def health():
    """健康检查：不需要鉴权，用于启动自检、单实例检测与运维探活。"""
    # ↓ 返回应用标识，便于区分端口被“另一个项目”占用的情况。
    return jsonify({
        "ok": True,
        "app": meta.APP_ID,
        "name": meta.APP_NAME,
        "version": meta.VERSION,
        "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "port": meta.PORT,
    })


@common_bp.get("/info")
def info():
    """公开的应用信息：登录页在未登录时也能展示标题、领域、端口与运行模式。"""
    # ↓ 返回静态信息；不包含任何用户数据。
    return jsonify({
        "ok": True,
        "app": {
            "id": meta.APP_ID,
            "name": meta.APP_NAME,
            "title_en": meta.TITLE_EN,
            "title_zh": meta.TITLE_ZH,
            "tagline_en": meta.TAGLINE_EN,
            "tagline_zh": meta.TAGLINE_ZH,
            "domain": meta.DOMAIN,
            "version": meta.VERSION,
            "accent": meta.ACCENT,
            "brand_mark": meta.BRAND_MARK,
            "default_view": meta.DEFAULT_VIEW,
            "default_locale": meta.DEFAULT_LOCALE,
        },
        "runtime": {
            "mode": config.RUNTIME_MODE,
            "port": meta.PORT,
            "host": config.BIND_HOST,
            "local_url": config.LOCAL_URL,
        },
    })


@common_bp.get("/announcements")
@login_required
def announcements():
    """当前用户可见的公告（仅 active=1），按时间倒序。"""
    # ↓ 最多返回 20 条，避免通知面板过长。
    rows = db.query(
        "SELECT id, title, body, level, created_at FROM announcements WHERE active=1 ORDER BY id DESC LIMIT 20")
    # ↓ 返回列表。
    return jsonify({"ok": True, "items": rows})


@common_bp.post("/feedback")
@login_required
def submit_feedback():
    """提交反馈：1-5 星评分 + 文字建议。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 评分转整数并夹在 1-5 之间。
    rating = max(1, min(5, int(data.get("rating", 5) or 5)))
    # ↓ 内容去空格并限制长度。
    content = str(data.get("content", "")).strip()[:2000]
    # ↓ 内容不能为空。
    if not content:
        return jsonify({"ok": False, "error": "empty", "message": "Please write some feedback first."}), 400
    # ↓ 写入反馈表。
    db.execute(
        "INSERT INTO feedback(user_id, username, rating, content, created_at) VALUES(?,?,?,?,?)",
        (g.user["id"], g.user["username"], rating, content, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("common.feedback", f"rating={rating}")
    # ↓ 返回成功。
    return jsonify({"ok": True, "message": "Thank you for your feedback."})


@common_bp.post("/upload")
@login_required
def upload():
    """接收文件上传：校验扩展名与大小，保存为安全文件名并登记数据库。

    前端使用 multipart/form-data，字段名为 file。
    """
    # ↓ 检查请求里是否包含文件字段。
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "no_file", "message": "No file was uploaded."}), 400
    # ↓ 取出文件对象。
    file = request.files["file"]
    # ↓ 空文件名通常表示用户没选择文件。
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "no_file", "message": "Please choose a file."}), 400
    # ↓ 取扩展名并转小写。
    ext = os.path.splitext(file.filename)[1].lower()
    # ↓ 白名单校验，拒绝可执行文件等危险类型。
    if ext not in meta.ALLOWED_UPLOADS:
        return jsonify({"ok": False, "error": "bad_type", "message": f"Unsupported file type: {ext or 'unknown'}"}), 400
    # ↓ 读取内容到内存以判断真实大小（Flask 的 MAX_CONTENT_LENGTH 已在应用层限制）。
    payload = file.read()
    # ↓ 空文件拒绝。
    if not payload:
        return jsonify({"ok": False, "error": "empty", "message": "The file is empty."}), 400
    # ↓ 再次校验大小，防止绕过应用层限制。
    if len(payload) > meta.MAX_UPLOAD_BYTES:
        return jsonify({"ok": False, "error": "too_large", "message": "File exceeds 20 MB."}), 413
    # ↓ 生成安全文件名（随机前缀 + 清洗后的原名）。
    stored = f"{int(time.time())}_{__import__('secrets').token_hex(4)}{ext}"
    # ↓ 完整保存路径。
    path = os.path.join(config.UPLOAD_DIR, stored)
    # ↓ 二进制写入；使用 with 保证文件句柄及时关闭。
    with open(path, "wb") as fh:
        fh.write(payload)
    # ↓ 登记到 uploads 表。
    upload_id = db.execute(
        "INSERT INTO uploads(user_id, original_name, stored_name, size, mime, created_at) VALUES(?,?,?,?,?,?)",
        (g.user["id"], file.filename[:200], stored, len(payload), file.mimetype or "", db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("common.upload", f"{file.filename[:80]} ({len(payload)} bytes)")
    # ↓ 返回文件元信息；业务模块可以拿 stored_name 继续处理。
    return jsonify({
        "ok": True,
        "id": upload_id,
        "stored_name": stored,
        "original_name": file.filename,
        "size": len(payload),
        "url": f"/api/files/{stored}",
    })


@common_bp.get("/files/<path:name>")
@login_required
def get_file(name: str):
    """按存储名读取上传文件（需要登录）；禁止路径穿越。"""
    # ↓ 只允许访问 uploads 目录下的纯文件名，拒绝任何目录分隔符。
    if "/" in name or "\\" in name or name.startswith("."):
        return jsonify({"ok": False, "error": "bad_path"}), 400
    # ↓ send_from_directory 会再次做安全校验，并自动设置 Content-Type。
    return send_from_directory(config.UPLOAD_DIR, name, as_attachment=False)


@common_bp.get("/files")
@login_required
def list_files():
    """列出当前用户上传过的文件（个人中心使用）。"""
    # ↓ 管理员可以看到全部，普通用户只看自己的。
    if g.user["role"] == "admin":
        rows = db.query("SELECT * FROM uploads ORDER BY id DESC LIMIT 200")
    else:
        rows = db.query("SELECT * FROM uploads WHERE user_id=? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows})


def register_common(app) -> None:
    """注册公共蓝图。"""
    # ↓ 把蓝图挂到应用。
    app.register_blueprint(common_bp)
    # ↓ 无返回值。
    return None
