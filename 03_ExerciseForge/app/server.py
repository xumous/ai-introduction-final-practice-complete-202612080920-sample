# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释必须 UTF-8。
"""
server.py —— Flask 应用工厂：把平台接口、业务接口与前端静态资源组装成一个 Web 服务。

为什么使用“应用工厂”模式：
1. 测试时可以创建多个互不影响的应用实例；
2. 启动顺序清晰：先建库、再注册蓝图、最后启动 WSGI 服务器；
3. 业务模块通过 register_domain(app) 注入，平台代码不需要 import 具体业务，保持解耦。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import logging  # ↑ 记录访问日志与异常。
import os  # ↑ 路径拼接与文件存在性判断。
import time  # ↑ 计算请求耗时。
from datetime import datetime  # ↑ 日志时间戳。

from flask import Flask, g, jsonify, request, send_from_directory  # ↑ Flask 核心。
from werkzeug.exceptions import HTTPException  # ↑ 统一处理 404/413 等 HTTP 异常。

from . import config, meta  # ↑ 路径与项目元信息。
from .auth import register_auth  # ↑ 注册认证/管理接口。
from .common import register_common  # ↑ 注册公共接口。


def create_app(register_domain=None) -> Flask:
    """创建并配置 Flask 应用。

    参数 register_domain：可选的回调函数，签名为 register_domain(app)，
    由各项目的 domain.py 提供，用来注册自己的业务蓝图。
    """
    # ↓ static_folder=None：我们自己实现静态文件路由，以便精确控制缓存与回退逻辑。
    app = Flask(__name__, static_folder=None)
    # ↓ 限制请求体大小：20MB + 1MB 余量（multipart 边界与表单字段会占用少量空间）。
    app.config["MAX_CONTENT_LENGTH"] = meta.MAX_UPLOAD_BYTES + 1024 * 1024
    # ↓ 让 JSON 输出保留中文而不是 \uXXXX 转义，便于调试与阅读。
    app.config["JSON_AS_ASCII"] = False
    # ↓ 关闭 Flask 默认的排序键行为，保持字段插入顺序（Python 3.7+ dict 有序）。
    app.json.sort_keys = False
    # ↓ 每个请求最多缓存 1 小时静态资源？这里先不设强缓存，避免用户更新 EXE 后浏览器仍用旧 JS。
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    # ↓ 获取模块级日志器（config.setup_logging 已在 main 中配置）。
    logger = logging.getLogger("server")

    # ------------------------------ 蓝图注册 ------------------------------
    # ↓ 认证与管理接口。
    register_auth(app)
    # ↓ 公共接口（健康检查、公告、反馈、上传）。
    register_common(app)
    # ↓ 业务接口：如果传入了注册函数则调用。
    if register_domain is not None:
        # ↓ 由 domain.py 自行决定蓝图前缀与路由。
        register_domain(app)

    # ------------------------------ 请求钩子 ------------------------------
    @app.before_request
    def _start_timer():
        """记录请求开始时间，供 after_request 计算耗时。"""
        # ↓ perf_counter 是高精度单调时钟，适合测耗时。
        g._req_started = time.perf_counter()

    @app.after_request
    def _after(response):
        """统一添加安全响应头、CORS 与访问日志。"""
        # ↓ 禁止浏览器猜测 MIME，降低 XSS 风险。
        response.headers["X-Content-Type-Options"] = "nosniff"
        # ↓ 允许同源 iframe（桌面窗口内嵌页面需要），不允许第三方站点嵌入。
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        # ↓ 限制 Referer 泄露路径信息。
        response.headers["Referrer-Policy"] = "same-origin"
        # ↓ 允许局域网内其它设备访问 API（网页版要求监听 0.0.0.0）。
        response.headers["Access-Control-Allow-Origin"] = "*"
        # ↓ 允许的请求头。
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Auth-Token"
        # ↓ 允许的方法。
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        # ↓ 如果是 API 请求，禁止中间代理缓存动态数据。
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        # ↓ 计算耗时；getattr 兜底防止钩子未执行的极端情况。
        started = getattr(g, "_req_started", 0)
        # ↓ 只在 API 请求上记录日志，静态资源不刷屏。
        if request.path.startswith("/api/") and started:
            # ↓ 取请求编号（可选）用于串联日志。
            cost = (time.perf_counter() - started) * 1000
            # ↓ 记录方法、路径、状态码与毫秒耗时。
            logger.info("%s %s -> %s (%.1f ms)", request.method, request.path, response.status_code, cost)
        # ↓ 返回响应，Flask 会继续后续处理。
        return response

    # ------------------------------ 静态资源 ------------------------------
    @app.get("/")
    def index():
        """返回前端入口 HTML。"""
        # ↓ send_from_directory 会自动处理 Content-Type 与路径安全。
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.get("/assets/<path:filename>")
    def assets(filename: str):
        """返回 CSS/JS/字体等静态资源。"""
        # ↓ 交给 Flask 安全地读取 frontend/assets 下的文件。
        return send_from_directory(os.path.join(config.FRONTEND_DIR, "assets"), filename)

    @app.get("/pages/<path:filename>")
    def pages(filename: str):
        """返回各项目的页面脚本（pages.js）。"""
        # ↓ 页面脚本放在 frontend/pages 下，便于区分平台代码与业务代码。
        return send_from_directory(os.path.join(config.FRONTEND_DIR, "pages"), filename)

    @app.get("/favicon.ico")
    def favicon():
        """返回站点图标：优先使用打包进来的 App.ico。"""
        # ↓ 图标放在资源根目录，PyInstaller 会把它一起打包。
        icon_path = os.path.join(config.RESOURCE_DIR, "App.ico")
        # ↓ 如果文件存在则返回。
        if os.path.isfile(icon_path):
            # ↓ 直接返回文件，指定 image/x-icon。
            return send_from_directory(config.RESOURCE_DIR, "App.ico", mimetype="image/x-icon")
        # ↓ 不存在返回 204，避免控制台 404 报错。
        return ("", 204)

    @app.get("/<path:path>")
    def spa_fallback(path: str):
        """前端路由回退：非 API 路径统一返回 index.html（支持直接刷新子页面）。"""
        # ↓ API 路径不参与回退，交给 404 处理。
        if path.startswith("api/"):
            return jsonify({"ok": False, "error": "not_found", "message": "API endpoint not found."}), 404
        # ↓ 如果请求的是真实存在的静态文件（例如 robots.txt），直接返回。
        full = os.path.join(config.FRONTEND_DIR, path)
        # ↓ isfile 校验防止目录穿越（send_from_directory 也会再校验一次）。
        if os.path.isfile(full):
            # ↓ 返回真实文件。
            return send_from_directory(config.FRONTEND_DIR, path)
        # ↓ 其它路径回退到单页应用入口。
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    # ------------------------------ 异常处理 ------------------------------
    @app.errorhandler(HTTPException)
    def _http_error(err: HTTPException):
        """把 HTTP 异常转换为 JSON（API）或入口页（页面）。"""
        # ↓ API 返回结构化错误，前端可以统一提示。
        if request.path.startswith("/api/"):
            return jsonify(
                {"ok": False, "error": err.name.lower().replace(" ", "_"), "message": err.description}), err.code
        # ↓ 页面请求（例如直接访问不存在的静态文件）返回入口页，避免白屏。
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        """兜底异常处理：记录完整堆栈，返回 500 JSON，不把内部细节暴露给前端。"""
        # ↓ logger.exception 会自动附带 traceback，写入日志文件。
        logger.exception("Unhandled error on %s %s", request.method, request.path)
        # ↓ API 返回通用错误。
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "internal_error",
                            "message": "The server hit an unexpected error. See logs/app.log."}), 500
        # ↓ 页面请求也返回入口页，至少让用户还能操作。
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    # ------------------------------ 启动日志 ------------------------------
    # ↓ 打印应用标识、端口与资源路径，便于排查“打包后找不到前端”的问题。
    logger.info("Flask app created: %s v%s | port=%s | resources=%s", meta.APP_ID, meta.VERSION, meta.PORT,
                config.RESOURCE_DIR)
    # ↓ 返回配置完成的应用。
    return app
