# -*- coding: utf-8 -*-
# ↑ UTF-8 编码声明，确保中文注释在所有环境下可读。
"""
db.py —— SQLite 数据访问层与平台级数据表定义。

为什么选择 SQLite：
1. Python 标准库自带 sqlite3，单文件 EXE 不需要额外安装数据库服务；
2. 数据落在 EXE 旁边的 data/app.db，拷走即可备份，符合“双击即用”的交付要求；
3. 通过 WAL 模式与超时设置，多个请求线程并发读写也不会轻易出现 "database is locked"。

设计原则：
- 每个 Flask 请求使用独立连接（存放在 flask.g），请求结束自动关闭，避免跨线程共享连接；
- 所有 SQL 都使用参数化占位符 ?，从源头杜绝 SQL 注入；
- 业务表由各项目的 seed.py 创建，平台表（用户/会话/审计/公告/反馈/上传）由本模块统一创建。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，避免不必要的导入期开销。

import sqlite3  # ↑ 标准库 SQLite 驱动：无需服务器、零配置、单文件。
from datetime import datetime, timezone, timedelta  # ↑ 处理时间戳与令牌过期时间。
from typing import Any, Iterable, Optional  # ↑ 类型提示：让 IDE 与阅读者知道参数/返回值的形状。

from flask import g, has_request_context, request  # ↑ g 用于请求级缓存；request 用于审计日志记录 IP 与路径。

from . import config, meta, security  # ↑ 路径、项目常量、密码/令牌工具。

# ↓ 平台级表结构：使用 IF NOT EXISTS 保证重复启动安全（用户可能反复双击 EXE）。
SCHEMA = """
         -- ↓ 用户表：账号、密码哈希、角色（admin/user）、启用状态与最后登录时间。
         CREATE TABLE IF NOT EXISTS users
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键，作为会话与业务数据的外键
             username
             TEXT
             NOT
             NULL
             UNIQUE,        -- 登录名，唯一索引防止重复注册
             password
             TEXT
             NOT
             NULL,          -- pbkdf2$... 哈希串，绝不存明文
             role
             TEXT
             NOT
             NULL
             DEFAULT
             'user',        -- 角色：admin 可进管理端，user 只能使用业务功能
             display_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 显示名，可中文
             email
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 邮箱，选填，用于个人中心展示
             active
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 1=启用，0=禁用；禁用后无法登录但数据保留
             created_at
             TEXT
             NOT
             NULL,          -- 注册时间（UTC ISO8601）
             last_login
             TEXT
             NOT
             NULL
             DEFAULT
             ''             -- 最后登录时间，管理端用于观察活跃度
         );

-- ↓ 会话表：只保存令牌的 SHA-256 摘要，数据库泄露也无法直接复用令牌。
         CREATE TABLE IF NOT EXISTS sessions
         (
             token
             TEXT
             PRIMARY
             KEY,  -- 令牌指纹（sha256 hex），不是明文 token
             user_id
             INTEGER
             NOT
             NULL, -- 所属用户
             created_at
             TEXT
             NOT
             NULL, -- 签发时间
             expires_at
             TEXT
             NOT
             NULL, -- 过期时间，默认 7 天
             FOREIGN
             KEY
         (
             user_id
         ) REFERENCES users
         (
             id
         ) ON DELETE CASCADE -- 删除用户时级联清理会话
             );

-- ↓ 审计日志：登录、管理操作、业务关键动作都会写入，满足课程“可追溯”的要求。
         CREATE TABLE IF NOT EXISTS audit
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 操作者 ID，0 表示未登录（例如登录失败）
             username
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 冗余用户名，用户被删除后日志仍可读
             action
             TEXT
             NOT
             NULL,          -- 动作代号，例如 auth.login / domain.analyze
             detail
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 详情（截断到 500 字，避免日志表膨胀）
             ip
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 来源 IP，便于排查异常访问
             created_at
             TEXT
             NOT
             NULL           -- 发生时间
         );

-- ↓ 公告表：管理员发布，普通用户在通知铃铛中看到。
         CREATE TABLE IF NOT EXISTS announcements
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             title
             TEXT
             NOT
             NULL,          -- 公告标题
             body
             TEXT
             NOT
             NULL,          -- 公告正文（纯文本，前端按段落渲染）
             level
             TEXT
             NOT
             NULL
             DEFAULT
             'info',        -- 级别：info/success/warning/danger，决定配色
             active
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 是否展示
             created_at
             TEXT
             NOT
             NULL           -- 发布时间
         );

-- ↓ 反馈表：用户对功能打分与留言，管理端可查看，形成闭环。
         CREATE TABLE IF NOT EXISTS feedback
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL,          -- 提交者
             username
             TEXT
             NOT
             NULL,          -- 冗余用户名
             rating
             INTEGER
             NOT
             NULL
             DEFAULT
             5,             -- 1-5 星
             content
             TEXT
             NOT
             NULL,          -- 反馈内容
             created_at
             TEXT
             NOT
             NULL           -- 提交时间
         );

-- ↓ 上传记录表：保存原始名、存储名、大小、类型，便于业务模块引用与清理。
         CREATE TABLE IF NOT EXISTS uploads
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增编号
             user_id
             INTEGER
             NOT
             NULL,          -- 上传者
             original_name
             TEXT
             NOT
             NULL,          -- 用户看到的原始文件名
             stored_name
             TEXT
             NOT
             NULL,          -- 服务器上的安全文件名
             size
             INTEGER
             NOT
             NULL,          -- 字节数
             mime
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 浏览器上报的 MIME，仅作参考
             created_at
             TEXT
             NOT
             NULL           -- 上传时间
         );

-- ↓ 键值设置表：保存“系统初始化完成”“界面默认语言”等轻量状态。
         CREATE TABLE IF NOT EXISTS settings
         (
             key
             TEXT
             PRIMARY
             KEY, -- 设置名
             value
             TEXT
             NOT
             NULL -- 设置值（字符串，复杂结构用 JSON 序列化）
         );

-- ↓ 会话按用户查询的索引：个人中心“退出所有设备”等操作会用到。
         CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
-- ↓ 审计按时间倒序查询的索引：管理端默认按最新在前分页。
         CREATE INDEX IF NOT EXISTS idx_audit_time ON audit(created_at DESC);
-- ↓ 上传统计按用户查询的索引。
         CREATE INDEX IF NOT EXISTS idx_uploads_user ON uploads(user_id); \
         """


def now_iso() -> str:
    """返回当前 UTC 时间的 ISO8601 字符串（带 Z 后缀）。

    为什么统一用 UTC：服务器可能被部署在不同时区，UTC 是唯一不会歧义的时间基准；
    前端负责按浏览器本地时区格式化显示。
    """
    # ↓ timezone.utc 保证不受操作系统时区设置影响；strftime 生成秒级精度，足够审计使用。
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def future_iso(days: int = 7) -> str:
    """返回 N 天后的 UTC 时间字符串，用于会话过期时间。

    知识点：timedelta 表示时间间隔，加在 datetime 上得到新时间；这是 Python 处理过期时间的标准方式。
    """
    # ↓ now(timezone.utc) + timedelta(days=days) 得到未来的时间点。
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    """创建一个新的 SQLite 连接并设置推荐的 PRAGMA。

    PRAGMA 解释：
    - journal_mode=WAL：写前日志模式，读写并发更好，适合多线程 Web 服务；
    - synchronous=NORMAL：在 WAL 下兼顾安全与速度；
    - foreign_keys=ON：SQLite 默认不启用外键约束，必须显式打开；
    - busy_timeout=30000：遇到锁时最多等待 30 秒，而不是立刻报错。
    """
    # ↓ check_same_thread=False：允许 Flask 的工作线程使用连接；本项目每个请求独立连接，实际不会跨线程复用。
    conn = sqlite3.connect(config.DB_PATH, timeout=30.0, check_same_thread=False)
    # ↓ 让查询结果支持按列名访问（row["username"]），比按下标更可读、更抗字段顺序变化。
    conn.row_factory = sqlite3.Row
    # ↓ 逐条执行 PRAGMA；execute 返回游标，这里不需要结果。
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    # ↓ 返回配置好的连接。
    return conn


def get_db() -> sqlite3.Connection:
    """获取当前请求的连接（惰性创建并缓存到 flask.g）。

    请求结束时由 close_db 统一关闭，避免连接泄漏；后台线程调用需要自己 connect()。
    """
    # ↓ has_request_context() 判断是否处于 Flask 请求中；不在请求中则不能使用 g。
    if has_request_context():
        # ↓ 如果本请求还没有连接，就创建一个放进 g。
        if "db" not in g:
            g.db = connect()
        # ↓ 返回请求级连接。
        return g.db
    # ↓ 非请求上下文（例如启动期 seed）返回一个全新连接，调用方负责关闭。
    return connect()


def close_db(_exc: Optional[BaseException] = None) -> None:
    """关闭请求级连接；注册到 Flask 的 teardown_appcontext 上自动调用。

    参数 _exc 由 Flask 传入（异常对象或 None），这里不需要处理，仅保持签名兼容。
    """
    # ↓ 取连接；使用 pop 同时从 g 中移除，防止重复关闭。
    conn = g.pop("db", None) if has_request_context() else None
    # ↓ 只有拿到连接才关闭。
    if conn is not None:
        conn.close()


def query(sql: str, args: Iterable[Any] = (), one: bool = False) -> Any:
    """执行 SELECT 并返回字典列表（或单条字典）。

    为什么返回 dict 而不是 sqlite3.Row：Flask 的 jsonify 不能直接序列化 Row，
    转成 dict 后前端拿到的就是标准 JSON。
    """
    # ↓ 获取连接并执行参数化查询；args 为空元组时表示无参数。
    cur = get_db().execute(sql, tuple(args))
    # ↓ fetchall 返回 Row 列表；[dict(r) for r in ...] 转换为普通字典列表。
    rows = [dict(r) for r in cur.fetchall()]
    # ↓ one=True 时返回第一条或 None，适合按主键查询。
    if one:
        return rows[0] if rows else None
    # ↓ 默认返回列表。
    return rows


def execute(sql: str, args: Iterable[Any] = ()) -> int:
    """执行 INSERT/UPDATE/DELETE 并提交，返回 lastrowid（INSERT 时为新行 ID）。

    注意：SQLite 的 lastrowid 对 UPDATE/DELETE 也可能是上一条插入的 ID，
    因此只有 INSERT 场景才应依赖返回值。
    """
    # ↓ 取连接。
    conn = get_db()
    # ↓ 执行参数化语句。
    cur = conn.execute(sql, tuple(args))
    # ↓ 提交事务；不提交的话程序退出后修改会丢失。
    conn.commit()
    # ↓ 返回最后插入行的 ID。
    return int(cur.lastrowid or 0)


def executemany(sql: str, rows: Iterable[Iterable[Any]]) -> None:
    """批量执行同一条 SQL，用于种子数据导入，减少事务开销。"""
    # ↓ 取连接。
    conn = get_db()
    # ↓ executemany 内部循环绑定参数，比 Python 循环 execute 快。
    conn.executemany(sql, [tuple(r) for r in rows])
    # ↓ 一次性提交。
    conn.commit()


def init_db() -> None:
    """创建平台表并写入默认账号（幂等，可重复调用）。

    为什么幂等很重要：用户可能把 EXE 放在新电脑上运行、也可能重复双击；
    每次启动都执行 CREATE TABLE IF NOT EXISTS 不会破坏已有数据，
    默认账号只在不存在时创建，避免覆盖用户改过的密码。
    """
    # ↓ 使用独立连接：启动阶段还没有请求上下文。
    conn = connect()
    # ↓ executescript 可以一次执行多条 SQL，适合建表脚本。
    conn.executescript(SCHEMA)
    # ↓ 提交建表结果。
    conn.commit()
    # ↓ 创建默认管理员与演示用户。
    _seed_user(conn, meta.DEMO_ADMIN, "admin")
    # ↓ 再创建普通用户。
    _seed_user(conn, meta.DEMO_USER, "user")
    # ↓ 写入一条初始化标记，便于管理端判断是否首次运行。
    conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('initialized_at', ?)", (now_iso(),))
    # ↓ 提交所有种子写入。
    conn.commit()
    # ↓ 关闭启动期连接。
    conn.close()


def _seed_user(conn: sqlite3.Connection, spec: dict, role: str) -> None:
    """内部函数：若默认账号不存在则创建。

    参数 spec 是 meta.py 中的 DEMO_ADMIN / DEMO_USER 字典，包含 username/password/display_name。
    """
    # ↓ 先按用户名查询；使用参数化查询防止特殊字符破坏 SQL。
    row = conn.execute("SELECT id FROM users WHERE username = ?", (spec["username"],)).fetchone()
    # ↓ 已存在则直接返回，绝不覆盖用户修改过的密码。
    if row is not None:
        return
    # ↓ 不存在则插入：密码经过 PBKDF2 哈希，角色由参数决定。
    conn.execute(
        "INSERT INTO users(username, password, role, display_name, email, active, created_at) VALUES(?,?,?,?,?,1,?)",
        (spec["username"], security.hash_password(spec["password"]), role, spec["display_name"], "", now_iso()),
    )


def write_audit(action: str, detail: str = "") -> None:
    """写入审计日志；自动从请求上下文获取用户与 IP。

    为什么把详情截断到 500 字：业务数据可能很大（例如整段代码），
    完整写入会让日志表迅速膨胀；审计只需要“谁在何时做了什么”的摘要。
    """
    # ↓ 尝试从 g 中取当前用户；登录失败等场景可能没有用户。
    user = getattr(g, "user", None) if has_request_context() else None
    # ↓ 用户 ID 与用户名，未登录时用 0 和空串。
    user_id = int(user["id"]) if user else 0
    # ↓ 用户名同样做兼容处理。
    username = str(user["username"]) if user else ""
    # ↓ 取客户端 IP：优先 X-Forwarded-For（如果将来放在代理后），否则 remote_addr。
    ip = ""
    # ↓ 只有处于请求上下文才可能拿到 request。
    if has_request_context():
        # ↓ X-Forwarded-For 可能包含多个地址，取第一个。
        ip = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "")[:64]
    # ↓ 写入审计表；参数化避免注入。
    execute(
        "INSERT INTO audit(user_id, username, action, detail, ip, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, username, action[:80], detail[:500], ip, now_iso()),
    )


def get_setting(key: str, default: str = "") -> str:
    """读取单个设置值，不存在时返回默认值。"""
    # ↓ 查询键值表；one=True 返回字典或 None。
    row = query("SELECT value FROM settings WHERE key = ?", (key,), one=True)
    # ↓ 有值则返回，否则返回默认值。
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    """写入或更新设置值（UPSERT 语义）。"""
    # ↓ INSERT OR REPLACE 是 SQLite 的简化 UPSERT：主键冲突时先删后插。
    execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (key, value))


def table_counts() -> list[dict]:
    """统计数据库里所有业务表的行数，供管理端“数据管理”页面展示。

    通过 sqlite_master 动态发现表，这样 30 个项目即使业务表各不相同也不需要改平台代码。
    """
    # ↓ 查询所有用户创建的表（排除 sqlite_ 内部表）。
    tables = query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    # ↓ 准备结果列表。
    result = []
    # ↓ 逐个表执行 COUNT(*)；表名来自 sqlite_master，不是用户输入，但仍做白名单式引号包裹。
    for item in tables:
        # ↓ 取出表名。
        name = item["name"]
        # ↓ 用双引号包裹表名，避免关键字冲突；表名本身不带双引号，防止注入。
        safe = '"' + name.replace('"', '""') + '"'
        # ↓ COUNT(*) 在 SQLite 中会走合适的索引或全表扫描，演示数据量下足够快。
        row = query(f"SELECT COUNT(*) AS c FROM {safe}", one=True)
        # ↓ 追加统计结果。
        result.append({"table": name, "count": int(row["c"]) if row else 0})
    # ↓ 返回列表，前端渲染为表格。
    return result
