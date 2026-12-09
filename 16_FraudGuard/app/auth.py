# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释与提示词需要 UTF-8。
"""
auth.py —— 认证、会话、用户管理与管理员接口。

本模块提供的 API（全部返回 JSON）：
- POST /api/auth/register      注册普通用户
- POST /api/auth/login         登录并获取令牌
- POST /api/auth/logout        注销当前令牌
- GET  /api/auth/me            获取当前用户信息
- POST /api/auth/change-password  修改密码
- POST /api/auth/profile       修改显示名/邮箱
- GET/POST/PATCH/DELETE /api/admin/users...   用户管理
- GET  /api/admin/audit        审计日志
- GET/POST/PATCH/DELETE /api/admin/announcements...  公告管理
- GET  /api/admin/feedback     用户反馈
- GET  /api/admin/stats        系统与业务统计
- GET  /api/admin/export       导出数据
- POST /api/admin/data/clear   清空业务数据（需确认短语）
- POST /api/admin/shutdown     安全退出后端

为什么把认证单独成文件：
1. 安全逻辑集中，方便逐行审查；
2. 30 个项目复用同一套账号体系与管理员界面，减少重复与漏洞；
3. 装饰器（login_required/admin_required）让业务代码只关心业务。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值。

import json  # ↑ 导出数据时序列化 JSON。
import os  # ↑ 读取磁盘、CPU 等系统信息。
import shutil  # ↑ shutil.disk_usage 获取磁盘容量。
import threading  # ↑ 延迟退出线程，让 HTTP 响应先返回。
import time  # ↑ 运行时长统计与登录限流时间窗。

from flask import Blueprint, Response, g, jsonify, request, send_file  # ↑ Flask 核心对象。

from . import config, db, meta, security  # ↑ 配置、数据层、项目常量、安全工具。

# ↓ 认证蓝图：所有路由都以 /api/auth 开头。
auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
# ↓ 管理蓝图：所有路由都以 /api/admin 开头，统一挂管理员校验。
admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")

# ↓ 进程启动时间：用于计算运行时长（秒）。
_PROCESS_START = time.time()
# ↓ 登录失败记录：{ip: [时间戳, ...]}，用于简单的暴力破解防护。
_LOGIN_FAILS: dict[str, list[float]] = {}
# ↓ 登录限流窗口：60 秒。
_LOGIN_WINDOW = 60.0
# ↓ 窗口内最多失败次数：10 次。
_LOGIN_MAX_FAILS = 10


def public_user(row: dict) -> dict:
    """把数据库用户行转换为可以安全返回给前端的字典（过滤密码）。"""
    # ↓ 使用显式字段白名单，绝不整行返回，避免未来新增敏感字段被意外泄露。
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "role": row["role"],
        "display_name": row["display_name"] or row["username"],
        "email": row["email"] or "",
        "active": bool(row["active"]),
        "created_at": row["created_at"],
        "last_login": row["last_login"] or "",
    }


def _bearer_token() -> str:
    """从请求头提取令牌：支持 Authorization: Bearer xxx 与 X-Auth-Token。"""
    # ↓ 优先标准 Authorization 头。
    header = request.headers.get("Authorization", "")
    # ↓ 如果以 Bearer 开头（大小写不敏感），取出后面部分。
    if header.lower().startswith("bearer "):
        # ↓ strip 去除多余空格。
        return header[7:].strip()
    # ↓ 兼容某些客户端自定义头。
    token = request.headers.get("X-Auth-Token", "").strip()
    # ↓ 如果头里没有，再尝试查询参数 token。
    #   为什么允许查询参数：<img src> 无法携带自定义请求头，上传的图片预览需要把令牌放进 URL；
    #   这是本地离线应用的折中方案，令牌仍受 7 天过期与注销机制保护。
    if not token:
        # ↓ request.args 读取 URL 查询串。
        token = request.args.get("token", "").strip()
    # ↓ 返回最终令牌。
    return token


def _session_user() -> dict | None:
    """根据令牌查询有效用户；令牌无效/过期/用户被禁用时返回 None。

    为什么每次请求都查库：注销、禁用、改密码需要立即生效；
    在演示规模下 SQLite 索引查询成本极低，换来的是行为可预期。
    """
    # ↓ 取出明文令牌。
    token = _bearer_token()
    # ↓ 没有令牌直接返回 None。
    if not token:
        return None
    # ↓ 数据库存的是摘要，所以先计算指纹。
    fingerprint = security.token_fingerprint(token)
    # ↓ 联表查询会话与用户，一次拿到所需字段。
    row = db.query(
        "SELECT s.expires_at, u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
        (fingerprint,), one=True,
    )
    # ↓ 会话不存在则无效。
    if not row:
        return None
    # ↓ 字符串比较 ISO 时间即可判断过期（统一 UTC 格式，字典序等价于时间序）。
    if row["expires_at"] <= db.now_iso():
        # ↓ 顺手删除过期会话，避免会话表无限增长。
        db.execute("DELETE FROM sessions WHERE token = ?", (fingerprint,))
        # ↓ 过期即无效。
        return None
    # ↓ 被管理员禁用的账号立即失效。
    if not row["active"]:
        return None
    # ↓ 返回用户字典（含密码列，供内部使用，但不会直接返回前端）。
    return dict(row)


def login_required(func):
    """装饰器：要求请求携带有效令牌，并把用户放进 flask.g.user。

    知识点：装饰器本质是“接收函数、返回新函数”的高阶函数；
    functools.wraps 用于保留原函数名与文档，便于调试。
    """
    # ↓ 导入 wraps 放在函数上方更直观（下方 import 只为靠近使用处）。
    from functools import wraps

    # ↓ 包装器函数。
    @wraps(func)
    def wrapper(*args, **kwargs):
        # ↓ 解析当前用户。
        user = _session_user()
        # ↓ 无效则返回 401，前端统一跳转登录页。
        if user is None:
            return jsonify({"ok": False, "error": "unauthorized", "message": "Please sign in first."}), 401
        # ↓ 把用户放入请求上下文，后续函数与审计日志都能读取。
        g.user = user
        # ↓ 调用原函数。
        return func(*args, **kwargs)

    # ↓ 返回包装后的函数。
    return wrapper


def admin_required(func):
    """装饰器：在登录校验基础上要求 role=admin。"""
    # ↓ 复用 login_required 的导入方式，保持一致性。
    from functools import wraps

    # ↓ 包装器。
    @wraps(func)
    def wrapper(*args, **kwargs):
        # ↓ 先做登录校验逻辑（与 login_required 相同）。
        user = _session_user()
        # ↓ 未登录返回 401。
        if user is None:
            return jsonify({"ok": False, "error": "unauthorized", "message": "Please sign in first."}), 401
        # ↓ 已登录但不是管理员返回 403。
        if user["role"] != "admin":
            return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
        # ↓ 写入请求上下文。
        g.user = user
        # ↓ 调用原函数。
        return func(*args, **kwargs)

    # ↓ 返回包装器。
    return wrapper


def _client_ip() -> str:
    """获取客户端 IP（兼容反向代理头）。"""
    # ↓ 取 X-Forwarded-For 的第一段；没有则用 remote_addr。
    return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "unknown")[:64]


def _login_blocked(ip: str) -> bool:
    """判断某个 IP 是否因失败次数过多被临时阻断。"""
    # ↓ 当前时间。
    now = time.time()
    # ↓ 取出该 IP 的历史失败时间戳，没有则为空列表。
    history = _LOGIN_FAILS.get(ip, [])
    # ↓ 只保留窗口内的记录，过期的自动淘汰。
    history = [t for t in history if now - t < _LOGIN_WINDOW]
    # ↓ 写回字典，控制内存。
    _LOGIN_FAILS[ip] = history
    # ↓ 超过阈值即阻断。
    return len(history) >= _LOGIN_MAX_FAILS


def _record_login_fail(ip: str) -> None:
    """记录一次登录失败。"""
    # ↓ 追加当前时间戳。
    _LOGIN_FAILS.setdefault(ip, []).append(time.time())


def _clear_login_fail(ip: str) -> None:
    """登录成功后清空该 IP 的失败记录。"""
    # ↓ pop 不存在时返回 None，不会报错。
    _LOGIN_FAILS.pop(ip, None)


@auth_bp.post("/login")
def login():
    """登录接口：校验账号密码，签发 7 天有效期的令牌。"""
    # ↓ 解析 JSON；silent=True 让非法 JSON 返回 None 而不是抛 400 异常。
    data = request.get_json(silent=True) or {}
    # ↓ 取用户名与密码，strip 处理误输入空格。
    username = str(data.get("username", "")).strip()
    # ↓ 密码不做 strip：空格可能是密码的一部分。
    password = str(data.get("password", ""))
    # ↓ 取客户端 IP 用于限流与审计。
    ip = _client_ip()
    # ↓ 先判断是否被限流。
    if _login_blocked(ip):
        return jsonify(
            {"ok": False, "error": "rate_limited", "message": "Too many attempts. Try again in a minute."}), 429
    # ↓ 查询用户。
    row = db.query("SELECT * FROM users WHERE username = ?", (username,), one=True)
    # ↓ 用户不存在或密码错误：返回同一句提示，避免暴露“用户名是否存在”。
    if not row or not security.verify_password(password, row["password"]):
        # ↓ 记录失败次数。
        _record_login_fail(ip)
        # ↓ 审计日志记录失败事件（不记录密码）。
        db.execute(
            "INSERT INTO audit(user_id, username, action, detail, ip, created_at) VALUES(0,?,?,?,?,?)",
            (username[:80], "auth.login_failed", "Invalid credentials", ip, db.now_iso()),
        )
        return jsonify({"ok": False, "error": "bad_credentials", "message": "Invalid username or password."}), 401
    # ↓ 账号被禁用时给出明确提示。
    if not row["active"]:
        return jsonify({"ok": False, "error": "inactive", "message": "This account has been disabled."}), 403
    # ↓ 登录成功：清空失败记录。
    _clear_login_fail(ip)
    # ↓ 生成令牌明文并计算摘要。
    token = security.new_token()
    # ↓ 写会话表（只存摘要）。
    db.execute(
        "INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES(?,?,?,?)",
        (security.token_fingerprint(token), row["id"], db.now_iso(), db.future_iso(7)),
    )
    # ↓ 更新最后登录时间。
    db.execute("UPDATE users SET last_login = ? WHERE id = ?", (db.now_iso(), row["id"]))
    # ↓ 记录成功审计；此时请求上下文还没有 g.user，所以手工构造 user 字段。
    db.execute(
        "INSERT INTO audit(user_id, username, action, detail, ip, created_at) VALUES(?,?,?,?,?,?)",
        (row["id"], row["username"], "auth.login", "Signed in", ip, db.now_iso()),
    )
    # ↓ 返回令牌与用户信息；前端把令牌存入 localStorage。
    return jsonify({"ok": True, "token": token, "user": public_user(dict(row))})


@auth_bp.post("/register")
def register():
    """自助注册：默认角色 user，注册成功后直接登录。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 读取字段。
    username = str(data.get("username", "")).strip()
    # ↓ 密码保持原样。
    password = str(data.get("password", ""))
    # ↓ 显示名默认与用户名相同。
    display_name = str(data.get("display_name", "")).strip() or username
    # ↓ 邮箱选填。
    email = str(data.get("email", "")).strip()[:120]
    # ↓ 用户名格式校验。
    if not security.valid_username(username):
        return jsonify({"ok": False, "error": "bad_username",
                        "message": "Username must be 3-32 chars: letters, digits, underscore, hyphen or Chinese."}), 400
    # ↓ 密码强度校验。
    if not security.valid_password(password):
        return jsonify({"ok": False, "error": "weak_password",
                        "message": "Password must be 6+ chars and contain letters and digits."}), 400
    # ↓ 查重：用户名唯一。
    if db.query("SELECT id FROM users WHERE username = ?", (username,), one=True):
        return jsonify({"ok": False, "error": "exists", "message": "Username already exists."}), 409
    # ↓ 插入新用户；密码哈希后存储。
    user_id = db.execute(
        "INSERT INTO users(username, password, role, display_name, email, active, created_at, last_login) VALUES(?,?,?,?,?,1,?,'')",
        (username, security.hash_password(password), "user", display_name[:60], email, db.now_iso()),
    )
    # ↓ 注册即登录：签发令牌。
    token = security.new_token()
    # ↓ 写会话。
    db.execute(
        "INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES(?,?,?,?)",
        (security.token_fingerprint(token), user_id, db.now_iso(), db.future_iso(7)),
    )
    # ↓ 记录审计。
    db.execute(
        "INSERT INTO audit(user_id, username, action, detail, ip, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, username, "auth.register", "Created account", _client_ip(), db.now_iso()),
    )
    # ↓ 返回用户信息。
    row = db.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    return jsonify({"ok": True, "token": token, "user": public_user(row)})


@auth_bp.post("/logout")
@login_required
def logout():
    """注销当前令牌：从会话表删除后，旧令牌立即失效。"""
    # ↓ 计算指纹并删除。
    db.execute("DELETE FROM sessions WHERE token = ?", (security.token_fingerprint(_bearer_token()),))
    # ↓ 记录审计。
    db.write_audit("auth.logout", "Signed out")
    # ↓ 返回成功。
    return jsonify({"ok": True})


@auth_bp.get("/me")
@login_required
def me():
    """返回当前用户信息、未读公告与快捷统计。"""
    # ↓ 当前用户来自装饰器写入的 g。
    user = public_user(g.user)
    # ↓ 统计该用户的上传数量，个人中心可以展示。
    uploads = db.query("SELECT COUNT(*) AS c FROM uploads WHERE user_id = ?", (g.user["id"],), one=True)
    # ↓ 统计该用户提交的反馈数量。
    feedback = db.query("SELECT COUNT(*) AS c FROM feedback WHERE user_id = ?", (g.user["id"],), one=True)
    # ↓ 返回组合信息。
    return jsonify({"ok": True, "user": user, "stats": {"uploads": uploads["c"], "feedback": feedback["c"]}})


@auth_bp.post("/change-password")
@login_required
def change_password():
    """修改密码：必须验证旧密码，成功后注销其它会话。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 旧密码与新密码。
    old = str(data.get("old_password", ""))
    # ↓ 新密码。
    new = str(data.get("new_password", ""))
    # ↓ 验证旧密码。
    if not security.verify_password(old, g.user["password"]):
        return jsonify({"ok": False, "error": "bad_password", "message": "Current password is incorrect."}), 400
    # ↓ 校验新密码强度。
    if not security.valid_password(new):
        return jsonify({"ok": False, "error": "weak_password",
                        "message": "New password must be 6+ chars with letters and digits."}), 400
    # ↓ 更新哈希。
    db.execute("UPDATE users SET password = ? WHERE id = ?", (security.hash_password(new), g.user["id"]))
    # ↓ 删除该用户所有会话，强制重新登录（安全最佳实践）。
    db.execute("DELETE FROM sessions WHERE user_id = ?", (g.user["id"],))
    # ↓ 审计。
    db.write_audit("auth.change_password", "Password changed")
    # ↓ 返回成功。
    return jsonify({"ok": True, "message": "Password updated. Please sign in again."})


@auth_bp.post("/profile")
@login_required
def update_profile():
    """更新显示名与邮箱。"""
    # ↓ 解析并清洗字段。
    data = request.get_json(silent=True) or {}
    # ↓ 显示名限制 60 字符。
    display_name = str(data.get("display_name", "")).strip()[:60] or g.user["display_name"]
    # ↓ 邮箱限制 120 字符。
    email = str(data.get("email", "")).strip()[:120]
    # ↓ 写库。
    db.execute("UPDATE users SET display_name = ?, email = ? WHERE id = ?", (display_name, email, g.user["id"]))
    # ↓ 审计。
    db.write_audit("auth.profile", "Profile updated")
    # ↓ 返回最新用户。
    row = db.query("SELECT * FROM users WHERE id = ?", (g.user["id"],), one=True)
    return jsonify({"ok": True, "user": public_user(row)})


# ============================== 管理员：用户管理 ==============================

@admin_bp.get("/users")
@admin_required
def admin_users():
    """分页 + 搜索列出用户。"""
    # ↓ 读取查询参数：页码从 1 开始，每页最多 50。
    page = max(1, int(request.args.get("page", "1") or 1))
    # ↓ 每页数量。
    size = min(50, max(5, int(request.args.get("size", "10") or 10)))
    # ↓ 搜索关键词，模糊匹配用户名与显示名。
    keyword = str(request.args.get("q", "")).strip()
    # ↓ 构造 WHERE 条件；参数化占位符。
    where = ""
    # ↓ 参数列表。
    params: list = []
    # ↓ 有关键词时追加条件。
    if keyword:
        where = "WHERE username LIKE ? OR display_name LIKE ?"
        # ↓ 前后加 % 实现包含匹配。
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    # ↓ 总数查询。
    total_row = db.query(f"SELECT COUNT(*) AS c FROM users {where}", params, one=True)
    # ↓ 取当前页数据，按创建时间倒序。
    rows = db.query(f"SELECT * FROM users {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                    params + [size, (page - 1) * size])
    # ↓ 转换为安全字典。
    return jsonify(
        {"ok": True, "total": total_row["c"], "page": page, "size": size, "items": [public_user(r) for r in rows]})


@admin_bp.post("/users")
@admin_required
def admin_create_user():
    """管理员创建用户，可指定角色。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 字段清洗。
    username = str(data.get("username", "")).strip()
    # ↓ 密码。
    password = str(data.get("password", ""))
    # ↓ 角色只允许 admin/user 两个值。
    role = "admin" if data.get("role") == "admin" else "user"
    # ↓ 显示名。
    display_name = str(data.get("display_name", "")).strip() or username
    # ↓ 校验用户名。
    if not security.valid_username(username):
        return jsonify({"ok": False, "error": "bad_username", "message": "Invalid username format."}), 400
    # ↓ 校验密码。
    if not security.valid_password(password):
        return jsonify({"ok": False, "error": "weak_password", "message": "Password too weak."}), 400
    # ↓ 查重。
    if db.query("SELECT id FROM users WHERE username = ?", (username,), one=True):
        return jsonify({"ok": False, "error": "exists", "message": "Username already exists."}), 409
    # ↓ 插入。
    user_id = db.execute(
        "INSERT INTO users(username, password, role, display_name, email, active, created_at, last_login) VALUES(?,?,?,?,?,1,?,'')",
        (username, security.hash_password(password), role, display_name[:60], str(data.get("email", ""))[:120],
         db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("admin.user_create", f"Created {username} ({role})")
    # ↓ 返回新用户。
    row = db.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    return jsonify({"ok": True, "user": public_user(row)})


@admin_bp.patch("/users/<int:user_id>")
@admin_required
def admin_update_user(user_id: int):
    """更新用户：显示名、角色、启用状态。"""
    # ↓ 查用户。
    row = db.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    # ↓ 不存在返回 404。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "User not found."}), 404
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 逐个字段决定是否更新，保留未提供的字段。
    display_name = str(data.get("display_name", row["display_name"]))[:60]
    # ↓ 角色只接受合法值。
    role = data.get("role", row["role"])
    # ↓ 防止出现非法角色字符串。
    role = role if role in ("admin", "user") else row["role"]
    # ↓ 启用状态转为 0/1。
    active = 1 if bool(data.get("active", bool(row["active"]))) else 0
    # ↓ 不允许管理员把自己降级或禁用，避免把自己锁在系统外。
    if user_id == g.user["id"] and (role != "admin" or not active):
        return jsonify(
            {"ok": False, "error": "self_lock", "message": "You cannot demote or disable your own account."}), 400
    # ↓ 更新。
    db.execute("UPDATE users SET display_name = ?, role = ?, active = ? WHERE id = ?",
               (display_name, role, active, user_id))
    # ↓ 被禁用时立即清除其所有会话。
    if not active:
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    # ↓ 审计。
    db.write_audit("admin.user_update", f"Updated user #{user_id}")
    # ↓ 返回最新数据。
    row = db.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    return jsonify({"ok": True, "user": public_user(row)})


@admin_bp.post("/users/<int:user_id>/reset-password")
@admin_required
def admin_reset_password(user_id: int):
    """管理员重置用户密码。"""
    # ↓ 解析新密码。
    data = request.get_json(silent=True) or {}
    # ↓ 新密码。
    new = str(data.get("password", ""))
    # ↓ 校验强度。
    if not security.valid_password(new):
        return jsonify({"ok": False, "error": "weak_password", "message": "Password too weak."}), 400
    # ↓ 确认用户存在。
    if not db.query("SELECT id FROM users WHERE id = ?", (user_id,), one=True):
        return jsonify({"ok": False, "error": "not_found", "message": "User not found."}), 404
    # ↓ 更新哈希。
    db.execute("UPDATE users SET password = ? WHERE id = ?", (security.hash_password(new), user_id))
    # ↓ 清除该用户会话。
    db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    # ↓ 审计。
    db.write_audit("admin.user_reset_password", f"Reset password for #{user_id}")
    # ↓ 返回成功。
    return jsonify({"ok": True})


@admin_bp.delete("/users/<int:user_id>")
@admin_required
def admin_delete_user(user_id: int):
    """删除用户（不能删除自己，且必须至少保留一个管理员）。"""
    # ↓ 不能删除自己。
    if user_id == g.user["id"]:
        return jsonify({"ok": False, "error": "self_delete", "message": "You cannot delete your own account."}), 400
    # ↓ 查目标用户。
    row = db.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "User not found."}), 404
    # ↓ 如果目标是管理员，统计管理员数量，防止删到 0 个。
    if row["role"] == "admin":
        # ↓ 统计剩余管理员（排除目标）。
        count = db.query("SELECT COUNT(*) AS c FROM users WHERE role='admin' AND id != ?", (user_id,), one=True)
        # ↓ 没有其它管理员则拒绝。
        if count["c"] == 0:
            return jsonify(
                {"ok": False, "error": "last_admin", "message": "At least one administrator must remain."}), 400
    # ↓ 删除用户；外键级联会清理会话。
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    # ↓ 审计。
    db.write_audit("admin.user_delete", f"Deleted {row['username']}")
    # ↓ 返回成功。
    return jsonify({"ok": True})


# ============================== 管理员：审计 / 公告 / 反馈 ==============================

@admin_bp.get("/audit")
@admin_required
def admin_audit():
    """分页列出审计日志，可按动作过滤。"""
    # ↓ 分页参数。
    page = max(1, int(request.args.get("page", "1") or 1))
    # ↓ 每页数量。
    size = min(100, max(10, int(request.args.get("size", "20") or 20)))
    # ↓ 动作过滤关键词。
    action = str(request.args.get("action", "")).strip()
    # ↓ WHERE 条件。
    where = "WHERE action LIKE ?" if action else ""
    # ↓ 参数。
    params = [f"%{action}%"] if action else []
    # ↓ 总数。
    total = db.query(f"SELECT COUNT(*) AS c FROM audit {where}", params, one=True)["c"]
    # ↓ 数据。
    rows = db.query(f"SELECT * FROM audit {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                    params + [size, (page - 1) * size])
    # ↓ 返回。
    return jsonify({"ok": True, "total": total, "page": page, "size": size, "items": rows})


@admin_bp.delete("/audit")
@admin_required
def admin_clear_audit():
    """清空审计日志（保留本次操作记录）。"""
    # ↓ 删除全部。
    db.execute("DELETE FROM audit")
    # ↓ 写入本次清理动作。
    db.write_audit("admin.audit_clear", "Cleared audit log")
    # ↓ 返回成功。
    return jsonify({"ok": True})


@admin_bp.get("/announcements")
@admin_required
def admin_announcements():
    """列出全部公告（含未启用）。"""
    # ↓ 按时间倒序。
    rows = db.query("SELECT * FROM announcements ORDER BY id DESC")
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows})


@admin_bp.post("/announcements")
@admin_required
def admin_create_announcement():
    """创建公告。"""
    # ↓ 解析。
    data = request.get_json(silent=True) or {}
    # ↓ 标题必填。
    title = str(data.get("title", "")).strip()
    # ↓ 正文必填。
    body = str(data.get("body", "")).strip()
    # ↓ 级别白名单。
    level = data.get("level", "info")
    # ↓ 非白名单值回退为 info。
    level = level if level in ("info", "success", "warning", "danger") else "info"
    # ↓ 校验。
    if not title or not body:
        return jsonify({"ok": False, "error": "invalid", "message": "Title and body are required."}), 400
    # ↓ 插入。
    new_id = db.execute(
        "INSERT INTO announcements(title, body, level, active, created_at) VALUES(?,?,?,1,?)",
        (title[:120], body[:4000], level, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("admin.announcement_create", title[:80])
    # ↓ 返回。
    return jsonify({"ok": True, "id": new_id})


@admin_bp.patch("/announcements/<int:ann_id>")
@admin_required
def admin_update_announcement(ann_id: int):
    """更新公告的启用状态或内容。"""
    # ↓ 查公告。
    row = db.query("SELECT * FROM announcements WHERE id = ?", (ann_id,), one=True)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Announcement not found."}), 404
    # ↓ 解析。
    data = request.get_json(silent=True) or {}
    # ↓ 字段回退。
    title = str(data.get("title", row["title"]))[:120]
    # ↓ 正文。
    body = str(data.get("body", row["body"]))[:4000]
    # ↓ 级别。
    level = data.get("level", row["level"])
    # ↓ 白名单。
    level = level if level in ("info", "success", "warning", "danger") else row["level"]
    # ↓ 启用状态。
    active = 1 if bool(data.get("active", bool(row["active"]))) else 0
    # ↓ 更新。
    db.execute("UPDATE announcements SET title=?, body=?, level=?, active=? WHERE id=?",
               (title, body, level, active, ann_id))
    # ↓ 审计。
    db.write_audit("admin.announcement_update", f"#{ann_id}")
    # ↓ 返回成功。
    return jsonify({"ok": True})


@admin_bp.delete("/announcements/<int:ann_id>")
@admin_required
def admin_delete_announcement(ann_id: int):
    """删除公告。"""
    # ↓ 删除并审计。
    db.execute("DELETE FROM announcements WHERE id = ?", (ann_id,))
    db.write_audit("admin.announcement_delete", f"#{ann_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@admin_bp.get("/feedback")
@admin_required
def admin_feedback():
    """列出用户反馈。"""
    # ↓ 最新在前。
    rows = db.query("SELECT * FROM feedback ORDER BY id DESC LIMIT 200")
    # ↓ 平均分，前端展示满意度。
    avg = db.query("SELECT AVG(rating) AS a FROM feedback", one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "items": rows, "average": round(float(avg["a"] or 0), 2)})


# ============================== 管理员：统计 / 导出 / 清理 / 关机 ==============================

def _memory_info() -> dict:
    """通过 Windows API 获取物理内存信息；非 Windows 返回空。

    知识点：ctypes 可以调用系统 DLL；GlobalMemoryStatusEx 填充 MEMORYSTATUSEX 结构体。
    难度：中；用 try/except 包裹，保证跨平台/异常环境下统计页面不会崩。
    """
    # ↓ 默认结果。
    result = {"total_mb": 0, "used_mb": 0, "percent": 0}
    # ↓ 只在 Windows 上尝试。
    try:
        # ↓ 导入 ctypes 与 wintypes。
        import ctypes
        from ctypes import wintypes

        # ↓ 定义结构体字段与类型，必须与 Windows SDK 完全一致。
        class MEMORYSTATUSEX(ctypes.Structure):
            # ↓ _fields_ 描述内存布局；第一个字段 dwLength 必须先填结构体大小。
            _fields_ = [
                ("dwLength", wintypes.DWORD),
                ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        # ↓ 实例化结构体。
        stat = MEMORYSTATUSEX()
        # ↓ 必须设置结构体大小，否则 API 返回失败。
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        # ↓ 调用 kernel32 的 GlobalMemoryStatusEx；argtypes/restype 让调用约定明确。
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        # ↓ 成功则换算成 MB。
        if ok:
            # ↓ 总内存（字节 / 1024 / 1024）。
            total = int(stat.ullTotalPhys // (1024 * 1024))
            # ↓ 已用 = 总 - 可用。
            used = int((stat.ullTotalPhys - stat.ullAvailPhys) // (1024 * 1024))
            # ↓ 组装结果。
            result = {"total_mb": total, "used_mb": used, "percent": int(stat.dwMemoryLoad)}
    except Exception:
        # ↓ 任何异常都返回默认值，统计页面降级显示“不可用”。
        pass
    # ↓ 返回结果。
    return result


@admin_bp.get("/stats")
@admin_required
def admin_stats():
    """汇总系统与业务统计，供管理端仪表盘展示。"""
    # ↓ 用户总数。
    users_total = db.query("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    # ↓ 管理员数量。
    admins = db.query("SELECT COUNT(*) AS c FROM users WHERE role='admin'", one=True)["c"]
    # ↓ 活跃会话数。
    sessions = db.query("SELECT COUNT(*) AS c FROM sessions", one=True)["c"]
    # ↓ 审计条数。
    audit_count = db.query("SELECT COUNT(*) AS c FROM audit", one=True)["c"]
    # ↓ 上传数量。
    uploads = db.query("SELECT COUNT(*) AS c FROM uploads", one=True)["c"]
    # ↓ 磁盘信息：总容量、已用、可用（字节）。
    disk = shutil.disk_usage(config.DATA_DIR)
    # ↓ 业务表统计。
    tables = db.table_counts()
    # ↓ 业务数据总行数（扣除 6 张平台表的行数，仅作展示参考）。
    platform_tables = {"users", "sessions", "audit", "announcements", "feedback", "uploads", "settings"}
    # ↓ 累加非平台表。
    domain_rows = sum(t["count"] for t in tables if t["table"] not in platform_tables)
    # ↓ 返回全部统计。
    return jsonify({
        "ok": True,
        "users": {"total": users_total, "admins": admins},
        "sessions": sessions,
        "audit": audit_count,
        "uploads": uploads,
        "domain_rows": domain_rows,
        "tables": tables,
        "system": {
            "os": os.name,
            "cpu_count": os.cpu_count() or 1,
            "memory": _memory_info(),
            "disk": {"total_gb": round(disk.total / (1024 ** 3), 1), "free_gb": round(disk.free / (1024 ** 3), 1)},
            "uptime_seconds": int(time.time() - _PROCESS_START),
            "port": meta.PORT,
            "mode": config.RUNTIME_MODE,
            "python": __import__("sys").version.split()[0],
        },
        "app": {"id": meta.APP_ID, "name": meta.APP_NAME, "version": meta.VERSION, "title": meta.TITLE_EN},
    })


@admin_bp.get("/export")
@admin_required
def admin_export():
    """导出所有业务表为 JSON 文件下载（不含密码哈希与会话令牌）。"""
    # ↓ 发现所有表。
    tables = db.query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    # ↓ 准备导出内容。
    payload = {"exported_at": db.now_iso(), "app": meta.APP_ID, "tables": {}}
    # ↓ 逐表读取；users 过滤密码字段。
    for item in tables:
        # ↓ 表名。
        name = item["name"]
        # ↓ 平台敏感表跳过。
        if name == "sessions":
            continue
        # ↓ 读取最多 5000 行，避免导出文件过大。
        rows = db.query(f'SELECT * FROM "{name}" LIMIT 5000')
        # ↓ 用户表移除密码列。
        if name == "users":
            rows = [{k: v for k, v in r.items() if k != "password"} for r in rows]
        # ↓ 存入结果。
        payload["tables"][name] = rows
    # ↓ 写入导出目录。
    filename = f"{meta.APP_ID}_export_{time.strftime('%Y%m%d_%H%M%S')}.json"
    # ↓ 完整路径。
    path = os.path.join(config.EXPORT_DIR, filename)
    # ↓ 以 UTF-8 写入，ensure_ascii=False 保留中文。
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 审计。
    db.write_audit("admin.export", filename)
    # ↓ 以附件下载返回。
    return send_file(path, as_attachment=True, download_name=filename, mimetype="application/json")


@admin_bp.post("/data/clear")
@admin_required
def admin_clear_domain_data():
    """清空业务数据（保留账号/公告等平台数据），必须提交确认短语 CLEAR。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 二次确认，防止误点。
    if str(data.get("confirm", "")) != "CLEAR":
        return jsonify({"ok": False, "error": "confirm_required", "message": "Type CLEAR to confirm."}), 400
    # ↓ 平台表白名单（不能清空）。
    platform = {"users", "sessions", "audit", "announcements", "feedback", "uploads", "settings", "sqlite_sequence"}
    # ↓ 发现所有表。
    tables = db.query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    # ↓ 记录清空的表。
    cleared = []
    # ↓ 逐表删除；用 DELETE 而不是 DROP，保留表结构。
    for item in tables:
        # ↓ 表名。
        name = item["name"]
        # ↓ 跳过平台表。
        if name in platform:
            continue
        # ↓ 执行删除。
        db.execute(f'DELETE FROM "{name}"')
        # ↓ 记录。
        cleared.append(name)
    # ↓ 审计。
    db.write_audit("admin.data_clear", ",".join(cleared)[:400])
    # ↓ 返回。
    return jsonify({"ok": True, "cleared": cleared})


@admin_bp.post("/shutdown")
@admin_required
def admin_shutdown():
    """安全退出后端进程。

    实现细节：先返回响应，再由后台线程延迟 0.6 秒调用 os._exit(0)，
    避免连接被强制中断导致浏览器显示“网络错误”。
    """
    # ↓ 审计。
    db.write_audit("admin.shutdown", "Server shutdown requested")

    # ↓ 定义退出函数。
    def _exit_later():
        # ↓ 等待响应发送完成。
        time.sleep(0.6)
        # ↓ 直接退出进程；tray 与窗口线程会随进程结束。
        os._exit(0)

    # ↓ 启动守护线程执行退出。
    threading.Thread(target=_exit_later, daemon=True).start()
    # ↓ 立即返回。
    return jsonify({"ok": True, "message": "Server is shutting down."})


def register_auth(app) -> None:
    """把认证与管理蓝图注册到 Flask 应用。"""
    # ↓ register_blueprint 会挂载蓝图内定义的所有路由。
    app.register_blueprint(auth_bp)
    # ↓ 管理蓝图。
    app.register_blueprint(admin_bp)
    # ↓ 返回 None，调用方无需处理返回值。
    return None
