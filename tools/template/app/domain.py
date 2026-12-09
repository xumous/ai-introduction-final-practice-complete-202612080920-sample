# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释需要 UTF-8。
"""
domain.py —— 业务模块占位实现（脚手架生成新项目后会被具体业务替换）。

作用：
1. 向平台暴露 register(app) 与 seed(conn) 两个约定函数；
2. register 负责注册业务蓝图，所有接口统一以 /api/domain 开头；
3. seed 负责创建业务数据表并导入演示数据，必须幂等（重复启动不重复插入）。

这个占位版本只提供一个 /ping 接口，用于验证前后端与打包流程是否正常。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

from flask import Blueprint, g, jsonify  # ↑ Flask 蓝图与 JSON 响应。

from .auth import login_required  # ↑ 业务接口默认要求登录。

# ↓ 业务蓝图：前缀固定为 /api/domain，避免与平台接口冲突。
bp = Blueprint("domain", __name__, url_prefix="/api/domain")


@bp.get("/ping")
@login_required
def ping():
    """连通性测试：返回当前用户与模块名称，前端可用于自检。"""
    # ↓ 返回结构化结果；g.user 由 login_required 注入。
    return jsonify({"ok": True, "module": "template", "user": g.user["username"]})


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)


def seed(conn) -> None:
    """创建业务表并导入演示数据；占位版本不创建任何表。"""
    # ↓ 占位实现：仅执行一条无副作用查询，确保连接可用。
    conn.execute("SELECT 1")
