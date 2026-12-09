# -*- coding: utf-8 -*-
"""server.py —— 所有项目共用的 Flask 应用工厂。

职责：
1. 提供统一的账号 / 会话 / 管理员 / 审计 / 记录 REST API；
2. 托管前端静态文件（Vue 3 单页应用），并对前端路由做 fallback；
3. 把各项目自己的 AI 路由（Blueprint）挂载到 /api 下，实现“共用骨架 + 独立业务”。

为什么用 Flask 而不是 FastAPI：
- FastAPI 依赖 pydantic / starlette / uvicorn 等第三方包，打包后体积大、启动慢；
- Flask 足够轻，且 `werkzeug.serving.make_server` 可以在后台线程跑，方便“桌面窗口关了后端还在”。

知识点（难度中等）：
- 装饰器 `@login_required`：从 Authorization 头或 Cookie 里取令牌 → 查会话 → 写入 flask.g；
- Blueprint：Flask 的模块化路由机制，每个项目的 domain/engine.py 只需暴露一个 bp 对象；
- SPA fallback：前端用 hash 路由，因此后端只要把未知路径交给 index.html 即可。
"""

# 标准库导入：全部内置，保证零外部依赖。
import os  # 路径拼接与文件存在性判断
import sys  # 判断是否处于 PyInstaller 打包环境（sys.frozen）
import time  # 用于登录失败节流的时间戳
import json  # 用于把字典转成 JSON 字符串（健康检查等场景）
import csv  # 管理员导出审计 CSV
import io  # 在内存中构造 CSV，避免落盘临时文件
from functools import wraps  # 保留被装饰函数的元信息
from datetime import datetime  # 生成导出文件名中的日期

# Flask 是唯一的第三方依赖（requirements.txt 中只有它），打包后随 EXE 一起分发。
from flask import Flask, request, jsonify, g, send_from_directory, Response, abort  # Flask 核心对象与辅助函数

# 从同目录的 store 模块导入数据仓库与业务异常。
from .store import Store, StoreError  # Store 负责持久化，StoreError 表示可预期错误


def resource_path(*parts):  # 兼容源码运行与 PyInstaller 单文件运行
    """返回资源绝对路径：打包后指向解包目录 _MEIPASS，源码运行时指向项目根目录。"""
    if getattr(sys, "frozen", False):  # PyInstaller 打包后该属性为 True
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))  # 单文件模式的临时解包目录
    else:  # 源码模式
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # core/ 的上一级即项目根目录
    return os.path.join(base, *parts)  # 拼接并返回


def json_ok(data=None, **extra):  # 统一成功响应格式
    """返回 {"ok": true, "data": ...}，可选附加字段。"""
    body = {"ok": True, "data": data}  # 基础结构
    body.update(extra)  # 合并附加字段
    return jsonify(body)  # Flask 自动序列化并设置 Content-Type


def json_err(message, status=400, code=None):  # 统一失败响应格式
    """返回 {"ok": false, "error": message, "code": ...}。"""
    return jsonify({"ok": False, "error": message, "code": code or status}), status  # 同时设置 HTTP 状态码


def create_app(meta, store, engine_bp=None):  # 应用工厂：组装 Flask 实例
    """创建并返回配置好的 Flask app。

    meta: 项目元信息字典（app_id/name_en/name_zh/accent/port/methods/version 等）
    store: Store 实例
    engine_bp: 项目自己的 Blueprint（可选），统一挂到 /api 前缀下
    """
    web_dir = resource_path("web")  # 前端静态目录（打包时通过 --add-data 带入）
    app = Flask(__name__, static_folder=None)  # 关闭默认 static，避免与 SPA 路由冲突
    app.config["JSON_AS_ASCII"] = False  # 允许 JSON 中直接出现中文
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 请求体上限 32MB，足够上传文本/图片
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # 开发期禁用静态缓存，避免改了前端看不到效果
    app.extensions["store"] = store  # 把仓库挂到 app 上，业务蓝图可通过 current_app 取用
    app.extensions["meta"] = meta  # 元信息同样挂载，便于蓝图读取项目名
    app.extensions["login_failures"] = {}  # 登录失败节流表：{ip: [时间戳...]}
    app.extensions["started_at"] = time.time()  # 记录启动时间，健康检查可返回运行时长

    # ---------------------------------------------------------------- 鉴权
    def _extract_token():  # 从请求中提取会话令牌
        """优先 Authorization: Bearer，其次 Cookie token，方便桌面窗口与网页共用。"""
        header = request.headers.get("Authorization", "")  # 读取请求头
        if header.lower().startswith("bearer "):  # 标准 Bearer 格式
            return header[7:].strip()  # 去掉前缀
        return request.cookies.get("token", "")  # 退化为 Cookie

    def login_required(fn):  # 装饰器：要求已登录
        """校验令牌并把用户放入 flask.g.user；失败返回 401。"""

        @wraps(fn)  # 保留原函数名与文档
        def wrapper(*args, **kwargs):  # 包装函数
            token = _extract_token()  # 提取令牌
            user = store.get_session_user(token) if token else None  # 查询会话
            if user is None:  # 未登录或已过期
                return json_err("authentication required", 401)  # 返回 401
            g.user = user  # 注入当前用户
            g.token = token  # 注入令牌，退出登录时用
            return fn(*args, **kwargs)  # 调用原视图

        return wrapper  # 返回包装后的函数

    def admin_required(fn):  # 装饰器：要求管理员
        """在 login_required 基础上校验 role=admin；失败返回 403。"""

        @wraps(fn)  # 保留元信息
        def wrapper(*args, **kwargs):  # 包装函数
            token = _extract_token()  # 提取令牌
            user = store.get_session_user(token) if token else None  # 查询会话
            if user is None:  # 未登录
                return json_err("authentication required", 401)  # 401
            if user["role"] != "admin":  # 角色不足
                return json_err("administrator privileges required", 403)  # 403
            g.user = user  # 注入用户
            g.token = token  # 注入令牌
            return fn(*args, **kwargs)  # 调用原视图

        return wrapper  # 返回包装

    def _client_ip():  # 获取客户端 IP（仅用于登录节流）
        """优先 X-Forwarded-For，其次 remote_addr；桌面场景通常都是 127.0.0.1。"""
        fwd = request.headers.get("X-Forwarded-For", "")  # 代理头
        if fwd:  # 存在代理头
            return fwd.split(",")[0].strip()  # 取第一个地址
        return request.remote_addr or "local"  # 退化为直连地址

    # ------------------------------------------------------------ 健康与元信息
    @app.get("/api/health")  # 单实例探测与存活检查
    def health():  # 视图函数
        """返回应用标识、运行时长与端口，供启动器判断“是否已有实例在跑”。"""
        return jsonify({  # 直接返回扁平 JSON
            "ok": True,  # 固定成功标记
            "app_id": meta.get("app_id"),  # 应用唯一标识
            "name": meta.get("name_en"),  # 英文名
            "uptime": int(time.time() - app.extensions["started_at"]),  # 已运行秒数
            "port": meta.get("port"),  # 监听端口
        })  # 结束

    @app.get("/api/meta")  # 前端启动时拉取项目元信息
    def get_meta():  # 视图函数
        """公开元信息：名称、标语、AI 方法清单、版本、默认语言等。"""
        return json_ok({  # 统一包装
            "app_id": meta.get("app_id"),  # 应用 id
            "name_en": meta.get("name_en"),  # 英文名
            "name_zh": meta.get("name_zh"),  # 中文名
            "tagline_en": meta.get("tagline_en", ""),  # 英文标语
            "tagline_zh": meta.get("tagline_zh", ""),  # 中文标语
            "accent": meta.get("accent", "#4f7cff"),  # 主题色
            "accent2": meta.get("accent2", "#22d3a6"),  # 辅助色
            "port": meta.get("port"),  # 端口（网页版说明用）
            "version": meta.get("version", "1.0.0"),  # 版本号
            "methods": meta.get("methods", []),  # 本项目用到的 AI 方法
            "course": "Introduction to Artificial Intelligence · Final Practice",  # 课程名
        })  # 结束

    # ---------------------------------------------------------------- 登录注册
    @app.post("/api/auth/login")  # 登录
    def login():  # 视图函数
        """校验账号口令，成功返回令牌与用户信息，并写审计。"""
        data = request.get_json(silent=True) or {}  # 宽容解析 JSON，避免 400 直接抛错
        username = (data.get("username") or "").strip()  # 取用户名
        password = data.get("password") or ""  # 取口令
        ip = _client_ip()  # 取客户端 IP
        failures = app.extensions["login_failures"].setdefault(ip, [])  # 该 IP 的失败时间列表
        cutoff = time.time() - 60  # 只统计最近 60 秒
        failures[:] = [t for t in failures if t > cutoff]  # 清理过旧记录
        if len(failures) >= 8:  # 60 秒内失败 8 次
            return json_err("too many attempts, please wait a minute", 429)  # 触发节流，防暴力破解
        user = store.authenticate(username, password)  # 校验账号
        if user is None:  # 校验失败
            failures.append(time.time())  # 记录失败时间
            store.log(username or "unknown", "login_failed", {"ip": ip})  # 写审计（不记录口令）
            return json_err("invalid username or password", 401)  # 统一错误提示
        token = store.create_session(user["id"])  # 创建会话
        store.log(user["username"], "login", {"ip": ip})  # 写成功审计
        resp = json_ok({"token": token, "user": user})  # 组装响应
        resp.set_cookie("token", token, httponly=True, samesite="Lax", max_age=7 * 24 * 3600)  # 同时写 Cookie，方便刷新页面
        return resp  # 返回

    @app.post("/api/auth/register")  # 自助注册（普通用户）
    def register():  # 视图函数
        """创建普通用户并直接登录，方便演示；管理员可在后台停用。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        username = (data.get("username") or "").strip()  # 用户名
        password = data.get("password") or ""  # 口令
        display = (data.get("display_name") or "").strip() or username  # 显示名，默认与用户名一致
        if not username or len(password) < 6:  # 基本校验
            return json_err("username required and password >= 6 chars", 400)  # 返回 400
        try:  # 捕获业务异常
            user = store.create_user(username, password, role="user", display_name=display)  # 创建用户
        except StoreError as exc:  # 用户名重复等
            return json_err(str(exc), 400)  # 返回可读错误
        token = store.create_session(user["id"])  # 注册即登录
        store.log(user["username"], "register", {"ip": _client_ip()})  # 审计
        resp = json_ok({"token": token, "user": user})  # 组装响应
        resp.set_cookie("token", token, httponly=True, samesite="Lax", max_age=7 * 24 * 3600)  # 写 Cookie
        return resp  # 返回

    @app.post("/api/auth/logout")  # 退出登录
    @login_required  # 必须已登录
    def logout():  # 视图函数
        """删除会话并清 Cookie。"""
        store.delete_session(g.token)  # 删除服务端会话
        store.log(g.user["username"], "logout")  # 审计
        resp = json_ok({"bye": True})  # 响应
        resp.delete_cookie("token")  # 清 Cookie
        return resp  # 返回

    @app.get("/api/auth/me")  # 获取当前用户
    @login_required  # 必须已登录
    def me():  # 视图函数
        """返回当前用户信息与个人统计。"""
        records = store.list_records(user_id=g.user["id"], limit=500)  # 取该用户全部记录（上限 500）
        return json_ok({  # 统一包装
            "user": g.user,  # 用户信息
            "record_count": len(records),  # 记录数
            "last_records": records[:5],  # 最近 5 条，供首页展示
        })  # 结束

    @app.post("/api/auth/password")  # 修改自己的口令
    @login_required  # 必须已登录
    def change_password():  # 视图函数
        """校验旧口令后设置新口令，并强制其他会话下线。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        old = data.get("old_password") or ""  # 旧口令
        new = data.get("new_password") or ""  # 新口令
        if store.authenticate(g.user["username"], old) is None:  # 校验旧口令
            return json_err("current password is incorrect", 400)  # 错误提示
        store.reset_password(g.user["id"], new)  # 更新口令
        store.delete_user_sessions(g.user["id"])  # 强制所有旧会话失效
        token = store.create_session(g.user["id"])  # 给当前窗口发新令牌
        store.log(g.user["username"], "change_password")  # 审计
        resp = json_ok({"token": token})  # 返回新令牌
        resp.set_cookie("token", token, httponly=True, samesite="Lax", max_age=7 * 24 * 3600)  # 同步 Cookie
        return resp  # 返回

    # ------------------------------------------------------------ 管理员：用户
    @app.get("/api/admin/users")  # 用户列表
    @admin_required  # 仅管理员
    def admin_users():  # 视图函数
        """返回全部用户与统计。"""
        return json_ok({"users": store.list_users(), "stats": store.user_stats()})  # 一次返回，减少请求数

    @app.post("/api/admin/users")  # 新建用户
    @admin_required  # 仅管理员
    def admin_create_user():  # 视图函数
        """管理员创建任意角色用户。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        try:  # 捕获业务异常
            user = store.create_user(  # 创建用户
                data.get("username", ""),  # 用户名
                data.get("password", ""),  # 口令
                role=(data.get("role") or "user"),  # 角色
                display_name=(data.get("display_name") or "").strip(),  # 显示名
            )  # 结束调用
        except StoreError as exc:  # 参数或重复错误
            return json_err(str(exc), 400)  # 返回可读错误
        store.log(g.user["username"], "admin_create_user", {"username": user["username"], "role": user["role"]})  # 审计
        return json_ok(user)  # 返回新用户

    @app.patch("/api/admin/users/<int:uid>")  # 修改用户状态
    @admin_required  # 仅管理员
    def admin_update_user(uid):  # 视图函数
        """启用 / 停用账号；禁止停用最后一个管理员。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        target = store.get_user(uid)  # 查询目标用户
        if target is None:  # 不存在
            return json_err("user not found", 404)  # 404
        if "active" in data:  # 需要改状态
            if target["role"] == "admin" and not data["active"] and store.count_admins() <= 1:  # 最后一个管理员
                return json_err("cannot disable the last administrator", 400)  # 拒绝
            store.set_user_active(uid, bool(data["active"]))  # 更新状态
            if not data["active"]:  # 被停用
                store.delete_user_sessions(uid)  # 立即踢下线
            store.log(g.user["username"], "admin_set_active", {"uid": uid, "active": bool(data["active"])})  # 审计
        return json_ok(store.get_user(uid))  # 返回最新用户

    @app.post("/api/admin/users/<int:uid>/reset")  # 重置口令
    @admin_required  # 仅管理员
    def admin_reset_password(uid):  # 视图函数
        """管理员重置任意用户口令，并踢下线。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        try:  # 捕获业务异常
            store.reset_password(uid, data.get("password", ""))  # 重置
        except StoreError as exc:  # 用户不存在或口令太短
            return json_err(str(exc), 400)  # 返回可读错误
        store.delete_user_sessions(uid)  # 踢下线
        store.log(g.user["username"], "admin_reset_password", {"uid": uid})  # 审计
        return json_ok({"reset": True})  # 返回成功

    @app.delete("/api/admin/users/<int:uid>")  # 删除用户
    @admin_required  # 仅管理员
    def admin_delete_user(uid):  # 视图函数
        """删除用户；禁止删除自己或最后一个管理员。"""
        target = store.get_user(uid)  # 查询目标
        if target is None:  # 不存在
            return json_err("user not found", 404)  # 404
        if uid == g.user["id"]:  # 删除自己
            return json_err("you cannot delete your own account", 400)  # 拒绝
        if target["role"] == "admin" and store.count_admins() <= 1:  # 最后一个管理员
            return json_err("cannot delete the last administrator", 400)  # 拒绝
        store.delete_user(uid)  # 删除
        store.log(g.user["username"], "admin_delete_user", {"uid": uid, "username": target["username"]})  # 审计
        return json_ok({"deleted": True})  # 返回成功

    # ------------------------------------------------------- 管理员：审计/统计
    @app.get("/api/admin/audit")  # 审计列表
    @admin_required  # 仅管理员
    def admin_audit():  # 视图函数
        """支持 ?limit= 与 ?username= 过滤。"""
        limit = request.args.get("limit", "200")  # 条数
        username = request.args.get("username") or None  # 用户名过滤
        return json_ok(store.list_audit(limit=int(limit), username=username))  # 返回列表

    @app.get("/api/admin/audit.csv")  # 导出审计 CSV
    @admin_required  # 仅管理员
    def admin_audit_csv():  # 视图函数
        """把审计记录导出为 UTF-8 BOM 的 CSV，Excel 打开不乱码。"""
        rows = store.list_audit(limit=1000)  # 最多导出 1000 条
        buf = io.StringIO()  # 内存文本缓冲
        writer = csv.writer(buf)  # CSV 写入器
        writer.writerow(["id", "time", "user", "action", "detail"])  # 表头
        for r in rows:  # 逐行写入
            writer.writerow([r["id"], r["ts"], r["username"], r["action"], r["detail"]])  # 五列
        data = "\ufeff" + buf.getvalue()  # 加 BOM，兼容 Excel
        filename = "audit_%s.csv" % datetime.now().strftime("%Y%m%d_%H%M%S")  # 带时间戳的文件名
        return Response(data, mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=" + filename})  # 触发下载

    @app.get("/api/admin/stats")  # 仪表盘统计
    @admin_required  # 仅管理员
    def admin_stats():  # 视图函数
        """返回用户统计、审计统计与业务记录统计。"""
        records = store.list_records(limit=500)  # 近期记录
        kinds = {}  # 记录类型计数
        for r in records:  # 遍历
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1  # 累加
        return json_ok({  # 组装
            "users": store.user_stats(),  # 用户统计
            "audit": store.audit_stats(),  # 审计统计
            "records": {"total": sum(kinds.values()), "kinds": kinds},  # 记录统计
            "uptime": int(time.time() - app.extensions["started_at"]),  # 运行时长
        })  # 结束

    # ------------------------------------------------------------- 业务记录 API
    @app.get("/api/records")  # 当前用户的记录
    @login_required  # 必须登录
    def list_my_records():  # 视图函数
        """按 ?kind= 过滤，返回当前用户记录。"""
        kind = request.args.get("kind") or None  # 类型过滤
        return json_ok(store.list_records(user_id=g.user["id"], kind=kind, limit=200))  # 返回

    @app.post("/api/records")  # 保存记录
    @login_required  # 必须登录
    def create_record():  # 视图函数
        """保存任意 JSON 业务记录，供历史列表 / 管理员查看。"""
        data = request.get_json(silent=True) or {}  # 解析请求体
        kind = (data.get("kind") or "general").strip()[:40]  # 类型，限制长度
        payload = data.get("payload")  # 业务数据
        if not isinstance(payload, (dict, list)):  # 必须是对象或数组
            return json_err("payload must be an object or array", 400)  # 返回 400
        rid = store.add_record(g.user["id"], kind, payload)  # 写库
        return json_ok({"id": rid})  # 返回 id

    @app.delete("/api/records/<int:rid>")  # 删除自己的记录
    @login_required  # 必须登录
    def delete_my_record(rid):  # 视图函数
        """只允许删除自己的记录；管理员可通过 /api/admin/records 删除任意记录。"""
        ok = store.delete_record(rid, user_id=g.user["id"])  # 带归属校验删除
        if not ok:  # 没删到
            return json_err("record not found", 404)  # 404
        return json_ok({"deleted": True})  # 返回成功

    @app.get("/api/admin/records")  # 管理员查看全部记录
    @admin_required  # 仅管理员
    def admin_records():  # 视图函数
        """支持 ?kind= 与 ?limit=。"""
        kind = request.args.get("kind") or None  # 类型
        limit = int(request.args.get("limit", "200"))  # 条数
        return json_ok(store.list_records(kind=kind, limit=limit))  # 返回

    # ------------------------------------------------------------------ 反馈
    @app.post("/api/feedback")  # 用户提交体验反馈
    @login_required  # 必须登录
    def submit_feedback():  # 视图函数
        """保存评分与建议，管理员端可查看。"""
        data = request.get_json(silent=True) or {}  # 解析
        rating = int(data.get("rating", 0) or 0)  # 评分 1-5
        if rating < 1 or rating > 5:  # 越界
            return json_err("rating must be between 1 and 5", 400)  # 返回 400
        comment = (data.get("comment") or "").strip()[:1000]  # 建议文本
        store.add_record(g.user["id"], "feedback",
                         {"rating": rating, "comment": comment, "user": g.user["username"]})  # 存为记录
        store.log(g.user["username"], "feedback", {"rating": rating})  # 审计
        return json_ok({"saved": True})  # 返回成功

    # ------------------------------------------------------------ 项目业务蓝图
    if engine_bp is not None:  # 如果传入了项目蓝图
        app.register_blueprint(engine_bp, url_prefix="/api")  # 统一挂在 /api 下

    # ------------------------------------------------------------ 静态资源托管
    @app.get("/")  # 首页
    def index():  # 视图函数
        """返回单页应用入口。"""
        return send_from_directory(web_dir, "index.html")  # 从 web 目录读取

    @app.get("/favicon.ico")  # 浏览器默认请求的图标
    def favicon():  # 视图函数
        """返回 App.ico；不存在时返回 204，避免控制台报错。"""
        icon = resource_path("App.ico")  # 图标随 EXE 打包
        if os.path.exists(icon):  # 存在
            return send_from_directory(os.path.dirname(icon), "App.ico")  # 返回图标
        return Response(status=204)  # 无内容

    @app.get("/static/<path:filename>")  # 前端静态文件
    def static_files(filename):  # 视图函数
        """托管 app.js / base.css / vue.global.prod.js 等。"""
        return send_from_directory(web_dir, filename)  # 防止路径穿越由 Flask 处理

    @app.get("/<path:path>")  # SPA 兜底
    def spa_fallback(path):  # 视图函数
        """未知路径交给前端；以 /api 开头的仍返回 JSON 404。"""
        if path.startswith("api/"):  # API 路径不应落到这里
            return json_err("endpoint not found", 404)  # 返回 JSON
        candidate = os.path.join(web_dir, path)  # 尝试当作真实文件
        if os.path.isfile(candidate):  # 是文件
            return send_from_directory(web_dir, path)  # 直接返回
        return send_from_directory(web_dir, "index.html")  # 否则回首页（hash 路由不需要，但更稳）

    # ------------------------------------------------------------ 统一错误处理
    @app.errorhandler(404)  # 未找到
    def handle_404(_exc):  # 处理函数
        """API 返回 JSON，其它返回首页。"""
        if request.path.startswith("/api/"):  # API 请求
            return json_err("not found", 404)  # JSON 404
        return send_from_directory(web_dir, "index.html")  # 页面请求回首页

    @app.errorhandler(500)  # 服务器内部错误
    def handle_500(exc):  # 处理函数
        """记录异常并返回 JSON，避免前端只看到 HTML 报错页。"""
        try:  # 审计可能失败，不能让错误处理再抛错
            store.log("system", "server_error", {"path": request.path, "error": str(exc)[:300]})  # 记录
        except Exception:  # 忽略审计失败
            pass  # 静默
        return json_err("internal server error", 500)  # 返回 500

    return app  # 返回组装好的应用
