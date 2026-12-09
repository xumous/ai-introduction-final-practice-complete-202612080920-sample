# -*- coding: utf-8 -*-
"""store.py —— 所有项目共用的 SQLite 数据仓库（用户 / 会话 / 审计 / 业务记录 / 键值配置）。

为什么单独抽出一个模块：
1. 30 个实践项目都需要“管理员端 + 用户端”的账号体系，重复实现既容易出错也不一致；
2. 这里只用 Python 标准库 sqlite3，不引入任何外部数据库，保证单文件 EXE 在“什么都没有的
   Windows”上也能直接跑起来（sqlite3 是 CPython 自带模块，打包后天然可用）；
3. 所有 SQL 都集中在本文件，业务层（domain/engine.py）只调用方法，不直接拼 SQL，
   从而避免 SQL 注入并保证“每行都可读、可解释”。

知识点说明（难度中等）：
- sqlite3 的 `check_same_thread=False`：Flask 是多线程处理请求的，默认不允许跨线程使用连接，
  这里显式关闭该检查，再用一把 `threading.RLock` 串行化所有数据库访问，既安全又简单；
- PBKDF2-HMAC-SHA256：口令不明文存储，而是加随机盐做 12 万次哈希，暴力破解成本高；
- 会话令牌使用 `secrets.token_hex`：密码学安全的随机数，不可预测。
"""

# 标准库导入区：全部为 CPython 自带模块，打包后无需额外依赖 —— 这是“零依赖 EXE”的前提。
import os  # 用于拼接数据库文件路径、判断目录是否存在
import json  # 用于把业务记录的 payload 序列化成 TEXT 存入 SQLite
import time  # 用于生成时间戳与过期时间（epoch 秒）
import sqlite3  # 标准库内置的轻量数据库，单文件存储，非常适合桌面应用
import hashlib  # 提供 PBKDF2 口令哈希算法
import secrets  # 提供密码学安全随机数，用于生成盐和会话令牌
import threading  # 提供可重入锁，保证多线程下数据库访问串行化
from datetime import datetime, timedelta  # 用于人类可读时间与过期时间计算

# 会话默认有效期：7 天。写成常量便于测试与统一调整。
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 天折算成秒
# PBKDF2 迭代次数：12 万次在现代 CPU 上约几十毫秒，安全性与登录速度的折中。
PBKDF2_ITERATIONS = 120000  # 迭代次数常量
# 口令哈希使用的摘要算法：SHA-256，输出 32 字节，十六进制后 64 个字符。
HASH_ALGORITHM = "sha256"  # 摘要算法名称


def now_text():  # 工具函数：返回“YYYY-MM-DD HH:MM:SS”格式的本地时间字符串
    """返回当前本地时间的可读字符串，写入数据库时统一用它，便于审计阅读。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 按固定格式格式化，保证字符串可直接排序


def now_epoch():  # 工具函数：返回当前 epoch 秒数（整数）
    """返回当前 Unix 时间戳，用于计算会话过期时间。"""
    return int(time.time())  # time.time() 返回浮点秒，取整避免小数存储


class StoreError(Exception):  # 自定义异常：把“用户名已存在”等业务错误与系统错误区分开
    """业务层可预期的错误（如用户名重复、用户不存在），路由层会把它转成 400。"""


class Store:  # 数据仓库主类：一个实例对应一个 SQLite 文件
    """封装 SQLite 的建表、用户、会话、审计、记录与键值配置操作。"""

    def __init__(self, db_path):  # 构造函数：接收数据库文件绝对路径
        """打开（或创建）数据库文件并初始化表结构。

        参数 db_path: 数据库文件的绝对路径；调用方负责保证父目录存在。
        """
        self.db_path = db_path  # 记住路径，便于日志与调试
        self.lock = threading.RLock()  # 可重入锁：同一线程可重复进入，避免嵌套调用死锁
        parent = os.path.dirname(db_path)  # 取出父目录，准备按需创建
        if parent and not os.path.isdir(parent):  # 如果父目录不存在（首次运行很常见）
            os.makedirs(parent, exist_ok=True)  # 递归创建目录，exist_ok 防止并发竞态报错
        self.conn = sqlite3.connect(db_path, check_same_thread=False)  # 建立连接；关闭线程检查，由 self.lock 保证安全
        self.conn.row_factory = sqlite3.Row  # 让查询结果支持按列名访问，代码更可读
        self.conn.execute("PRAGMA journal_mode=WAL")  # WAL 日志模式：读写并发更好，桌面场景更稳
        self.conn.execute("PRAGMA foreign_keys=ON")  # 打开外键约束，保证数据一致性
        self.init_schema()  # 建表（IF NOT EXISTS，可重复执行）

    # ------------------------------------------------------------------ 建表
    def init_schema(self):  # 初始化所有表结构
        """创建用户、会话、审计、业务记录、键值配置五张表（幂等）。"""
        with self.lock:  # 加锁，避免多线程同时建表
            cur = self.conn.cursor()  # 创建游标执行多条 DDL
            cur.execute("""                                                     -- 用户表：保存账号、口令哈希、角色与启用状态
            CREATE TABLE IF NOT EXISTS users
            (                  -- 表名 users
                id
                INTEGER
                PRIMARY
                KEY
                AUTOINCREMENT, -- 自增主键，作为其他表的外键
                username
                TEXT
                NOT
                NULL
                UNIQUE,        -- 登录名，唯一约束防止重复注册
                display_name
                TEXT
                NOT
                NULL
                DEFAULT
                '',            -- 显示名（界面展示用，允许中文）
                password_hash
                TEXT
                NOT
                NULL,          -- PBKDF2 结果（十六进制）
                salt
                TEXT
                NOT
                NULL,          -- 每个用户独立的随机盐（十六进制）
                role
                TEXT
                NOT
                NULL
                DEFAULT
                'user',        -- 角色：admin 或 user
                active
                INTEGER
                NOT
                NULL
                DEFAULT
                1,             -- 是否启用：1 启用 / 0 停用
                created_at
                TEXT
                NOT
                NULL           -- 注册时间（可读字符串）
            )
                        """)  # 执行建表语句
            cur.execute("""                                                     -- 会话表：令牌 -> 用户，用于无状态 HTTP 鉴权
            CREATE TABLE IF NOT EXISTS sessions
            (         -- 表名 sessions
                token
                TEXT
                PRIMARY
                KEY,  -- 会话令牌（随机 48 位十六进制）
                user_id
                INTEGER
                NOT
                NULL, -- 所属用户
                created_at
                INTEGER
                NOT
                NULL, -- 创建时间（epoch 秒）
                expires_at
                INTEGER
                NOT
                NULL, -- 过期时间（epoch 秒）
                FOREIGN
                KEY
            (
                user_id
            ) REFERENCES users
            (
                id
            ) ON DELETE CASCADE-- 用户删除后会话自动清理
                )
                        """)  # 执行建表语句
            cur.execute("""                                                     -- 审计表：记录登录、管理操作等关键事件
            CREATE TABLE IF NOT EXISTS audit
            (                  -- 表名 audit
                id
                INTEGER
                PRIMARY
                KEY
                AUTOINCREMENT, -- 自增主键
                ts
                TEXT
                NOT
                NULL,          -- 事件时间（可读字符串）
                username
                TEXT
                NOT
                NULL,          -- 操作者用户名（删除用户后仍保留）
                action
                TEXT
                NOT
                NULL,          -- 动作标识，如 login / create_user
                detail
                TEXT
                NOT
                NULL
                DEFAULT
                ''             -- 细节描述（JSON 或纯文本）
            )
                        """)  # 执行建表语句
            cur.execute("""                                                     -- 业务记录表：各项目把自己的分析结果存这里
            CREATE TABLE IF NOT EXISTS records
            (                  -- 表名 records
                id
                INTEGER
                PRIMARY
                KEY
                AUTOINCREMENT, -- 自增主键
                user_id
                INTEGER
                NOT
                NULL,          -- 记录归属用户
                kind
                TEXT
                NOT
                NULL,          -- 记录类型（如 analysis / session）
                payload
                TEXT
                NOT
                NULL,          -- JSON 文本，保存完整业务数据
                created_at
                TEXT
                NOT
                NULL,          -- 创建时间（可读字符串）
                FOREIGN
                KEY
            (
                user_id
            ) REFERENCES users
            (
                id
            ) ON DELETE CASCADE-- 用户删除后其记录一并清理
                )
                        """)  # 执行建表语句
            cur.execute("""                                                     -- 键值表：保存应用级配置（如开关、统计缓存）
            CREATE TABLE IF NOT EXISTS kv
            (        -- 表名 kv
                key
                TEXT
                PRIMARY
                KEY, -- 配置键
                value
                TEXT
                NOT
                NULL -- 配置值（通常为 JSON）
            )
                        """)  # 执行建表语句
            cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)")  # 加速按用户查会话
            cur.execute("CREATE INDEX IF NOT EXISTS idx_records_user ON records(user_id, kind)")  # 加速按用户+类型查记录
            self.conn.commit()  # 提交事务，DDL 生效
            cur.close()  # 释放游标

    # ------------------------------------------------------------- 口令与用户
    @staticmethod
    def _hash_password(password, salt=None):  # 内部静态方法：计算口令哈希
        """返回 (hash_hex, salt_hex)。salt 为空时自动生成 16 字节随机盐。"""
        if salt is None:  # 首次设置口令时没有盐
            salt = secrets.token_hex(16)  # 生成 16 字节（32 位十六进制）随机盐
        digest = hashlib.pbkdf2_hmac(HASH_ALGORITHM, password.encode("utf-8"), bytes.fromhex(salt),
                                     PBKDF2_ITERATIONS)  # 执行 PBKDF2
        return digest.hex(), salt  # 返回哈希与盐的十六进制表示

    def create_user(self, username, password, role="user", display_name="", active=1):  # 创建用户
        """创建用户；用户名重复或参数非法时抛出 StoreError。"""
        username = (username or "").strip()  # 去掉首尾空白，避免“看不见的重复用户名”
        if not username:  # 用户名为空直接拒绝
            raise StoreError("username is required")  # 抛出可读错误
        if len(username) > 32:  # 限制长度，防止异常输入撑爆界面
            raise StoreError("username is too long")  # 抛出可读错误
        if len(password or "") < 6:  # 口令最短 6 位，兼顾演示与安全
            raise StoreError("password must be at least 6 characters")  # 抛出可读错误
        if role not in ("admin", "user"):  # 角色白名单校验，防止越权角色写入
            raise StoreError("invalid role")  # 抛出可读错误
        pwd_hash, salt = self._hash_password(password)  # 计算哈希与盐
        with self.lock:  # 加锁，保证“查重 + 插入”原子
            try:  # 依赖数据库唯一约束兜底
                self.conn.execute(  # 执行插入
                    "INSERT INTO users(username, display_name, password_hash, salt, role, active, created_at) VALUES(?,?,?,?,?,?,?)",
                    # 参数化 SQL
                    (username, display_name or username, pwd_hash, salt, role, int(active), now_text()),  # 绑定参数，杜绝注入
                )  # 结束 execute
            except sqlite3.IntegrityError:  # 唯一约束冲突即用户名已存在
                raise StoreError("username already exists")  # 转成业务异常
            self.conn.commit()  # 提交事务
            row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()  # 回读完整记录
            return self._public_user(row)  # 只返回脱敏字段（不含哈希与盐）

    @staticmethod
    def _public_user(row):  # 把数据库行转成可安全返回给前端的字典
        """脱敏用户字典：绝不包含 password_hash / salt。"""
        if row is None:  # 防御性判断：行不存在
            return None  # 返回 None 让调用方处理
        return {  # 组装公开字段
            "id": row["id"],  # 用户主键
            "username": row["username"],  # 登录名
            "display_name": row["display_name"],  # 显示名
            "role": row["role"],  # 角色
            "active": bool(row["active"]),  # 布尔化，前端好判断
            "created_at": row["created_at"],  # 注册时间
        }

    def authenticate(self, username, password):  # 校验账号口令
        """用户名 + 口令正确且账号启用时返回用户字典，否则返回 None。"""
        with self.lock:  # 加锁读取
            row = self.conn.execute("SELECT * FROM users WHERE username=?",
                                    ((username or "").strip(),)).fetchone()  # 按名查询
        if row is None:  # 用户不存在
            return None  # 统一返回 None，避免泄露“用户是否存在”
        if not row["active"]:  # 账号被停用
            return None  # 同样返回 None
        candidate, _ = self._hash_password(password or "", row["salt"])  # 用数据库中的盐重算哈希
        if not secrets.compare_digest(candidate, row["password_hash"]):  # 常量时间比较，防时序攻击
            return None  # 口令错误
        return self._public_user(row)  # 校验通过，返回脱敏用户

    def get_user(self, user_id):  # 按主键取用户
        """返回脱敏用户字典或 None。"""
        with self.lock:  # 加锁读取
            row = self.conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()  # 查询
        return self._public_user(row)  # 脱敏返回

    def get_user_by_name(self, username):  # 按用户名取用户
        """返回脱敏用户字典或 None。"""
        with self.lock:  # 加锁读取
            row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()  # 查询
        return self._public_user(row)  # 脱敏返回

    def list_users(self):  # 管理员：列出全部用户
        """按 id 升序返回所有脱敏用户。"""
        with self.lock:  # 加锁读取
            rows = self.conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()  # 查询全部
        return [self._public_user(r) for r in rows]  # 逐行脱敏

    def set_user_active(self, user_id, active):  # 管理员：启用 / 停用账号
        """更新账号状态；用户不存在时抛出 StoreError。"""
        with self.lock:  # 加锁写入
            cur = self.conn.execute("UPDATE users SET active=? WHERE id=?", (1 if active else 0, user_id))  # 执行更新
            self.conn.commit()  # 提交事务
        if cur.rowcount == 0:  # 没有行受影响说明用户不存在
            raise StoreError("user not found")  # 抛出业务异常
        return True  # 返回成功

    def reset_password(self, user_id, new_password):  # 管理员：重置口令
        """重置指定用户口令；长度不足或用户不存在时抛出 StoreError。"""
        if len(new_password or "") < 6:  # 与创建时一致的最短长度
            raise StoreError("password must be at least 6 characters")  # 抛出可读错误
        pwd_hash, salt = self._hash_password(new_password)  # 重新生成哈希与盐
        with self.lock:  # 加锁写入
            cur = self.conn.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?",
                                    (pwd_hash, salt, user_id))  # 更新
            self.conn.commit()  # 提交事务
        if cur.rowcount == 0:  # 用户不存在
            raise StoreError("user not found")  # 抛出业务异常
        return True  # 返回成功

    def delete_user(self, user_id):  # 管理员：删除用户
        """删除用户；会话与业务记录由外键级联清理。"""
        with self.lock:  # 加锁写入
            cur = self.conn.execute("DELETE FROM users WHERE id=?", (user_id,))  # 执行删除
            self.conn.commit()  # 提交事务
        if cur.rowcount == 0:  # 用户不存在
            raise StoreError("user not found")  # 抛出业务异常
        return True  # 返回成功

    def count_admins(self):  # 统计管理员数量，防止把最后一个管理员删掉
        """返回角色为 admin 且启用的用户数量。"""
        with self.lock:  # 加锁读取
            row = self.conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role='admin' AND active=1").fetchone()  # 聚合查询
        return int(row["c"])  # 转成整数返回

    # ------------------------------------------------------------------ 会话
    def create_session(self, user_id, ttl=SESSION_TTL_SECONDS):  # 登录成功后创建会话
        """生成随机令牌并写入会话表，返回令牌字符串。"""
        token = secrets.token_hex(24)  # 48 位十六进制随机令牌，碰撞概率可忽略
        created = now_epoch()  # 当前时间
        expires = created + int(ttl)  # 过期时间
        with self.lock:  # 加锁写入
            self.conn.execute("DELETE FROM sessions WHERE expires_at < ?", (created,))  # 顺手清理过期会话，防止表无限增长
            self.conn.execute("INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES(?,?,?,?)",
                              (token, user_id, created, expires))  # 插入新会话
            self.conn.commit()  # 提交事务
        return token  # 返回令牌给前端保存

    def get_session_user(self, token):  # 根据令牌取用户
        """令牌有效则返回脱敏用户，否则返回 None。"""
        if not token:  # 空令牌直接失败
            return None  # 返回 None
        with self.lock:  # 加锁读取
            row = self.conn.execute(  # 联表查询会话与用户
                "SELECT u.*, s.expires_at AS s_expires FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
                # SQL
                (token,),  # 参数
            ).fetchone()  # 取一行
        if row is None:  # 会话不存在
            return None  # 返回 None
        if int(row["s_expires"]) < now_epoch():  # 会话已过期
            self.delete_session(token)  # 立即清理
            return None  # 返回 None
        if not row["active"]:  # 账号被停用后旧令牌立即失效
            return None  # 返回 None
        return self._public_user(row)  # 返回脱敏用户

    def delete_session(self, token):  # 退出登录
        """删除指定会话令牌。"""
        with self.lock:  # 加锁写入
            self.conn.execute("DELETE FROM sessions WHERE token=?", (token,))  # 删除
            self.conn.commit()  # 提交事务
        return True  # 返回成功

    def delete_user_sessions(self, user_id):  # 停用 / 重置口令后强制下线
        """删除某用户的全部会话。"""
        with self.lock:  # 加锁写入
            self.conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))  # 删除
            self.conn.commit()  # 提交事务
        return True  # 返回成功

    # ------------------------------------------------------------------ 审计
    def log(self, username, action, detail=""):  # 写审计日志
        """记录一条审计事件；detail 可为字符串或可 JSON 序列化对象。"""
        if not isinstance(detail, str):  # 如果传入的是字典 / 列表
            detail = json.dumps(detail, ensure_ascii=False)  # 序列化成 JSON 文本，保留中文
        with self.lock:  # 加锁写入
            self.conn.execute("INSERT INTO audit(ts, username, action, detail) VALUES(?,?,?,?)",
                              (now_text(), username or "system", action, detail[:2000]))  # 截断超长细节
            self.conn.commit()  # 提交事务

    def list_audit(self, limit=200, username=None):  # 管理员：查看审计
        """按时间倒序返回审计记录，可按用户名过滤。"""
        limit = max(1, min(int(limit), 1000))  # 限制返回条数，防止一次拉爆
        with self.lock:  # 加锁读取
            if username:  # 指定了用户名
                rows = self.conn.execute("SELECT * FROM audit WHERE username=? ORDER BY id DESC LIMIT ?",
                                         (username, limit)).fetchall()  # 过滤查询
            else:  # 未指定用户名
                rows = self.conn.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()  # 全量查询
        return [dict(r) for r in rows]  # 转成普通字典列表

    def audit_stats(self):  # 管理员仪表盘：最近 7 天动作统计
        """返回 {总事件数, 今日事件数, 各动作计数}。"""
        today = datetime.now().strftime("%Y-%m-%d")  # 今日日期前缀
        with self.lock:  # 加锁读取
            total = self.conn.execute("SELECT COUNT(*) AS c FROM audit").fetchone()["c"]  # 总数
            today_count = \
                self.conn.execute("SELECT COUNT(*) AS c FROM audit WHERE ts LIKE ?", (today + "%",)).fetchone()[
                    "c"]  # 今日数
            rows = self.conn.execute(
                "SELECT action, COUNT(*) AS c FROM audit GROUP BY action ORDER BY c DESC LIMIT 12").fetchall()  # 动作分布
        return {"total": int(total), "today": int(today_count), "actions": [dict(r) for r in rows]}  # 组装结果

    # -------------------------------------------------------------- 业务记录
    def add_record(self, user_id, kind, payload):  # 保存一条业务记录
        """把 payload 序列化为 JSON 存入 records，返回新记录 id。"""
        text = json.dumps(payload, ensure_ascii=False)  # 保留中文，便于管理员直接查看
        with self.lock:  # 加锁写入
            cur = self.conn.execute("INSERT INTO records(user_id, kind, payload, created_at) VALUES(?,?,?,?)",
                                    (user_id, kind, text, now_text()))  # 插入
            self.conn.commit()  # 提交事务
            return cur.lastrowid  # 返回自增 id

    def list_records(self, user_id=None, kind=None, limit=100):  # 查询业务记录
        """按用户与类型过滤，返回带 record_id 的字典列表（payload 已解析）。"""
        limit = max(1, min(int(limit), 500))  # 限制条数
        sql = "SELECT * FROM records WHERE 1=1"  # 动态拼 SQL 的起点
        args = []  # 参数列表
        if user_id is not None:  # 需要按用户过滤
            sql += " AND user_id=?"  # 追加条件
            args.append(user_id)  # 追加参数
        if kind:  # 需要按类型过滤
            sql += " AND kind=?"  # 追加条件
            args.append(kind)  # 追加参数
        sql += " ORDER BY id DESC LIMIT ?"  # 统一倒序与限量
        args.append(limit)  # 追加限量参数
        with self.lock:  # 加锁读取
            rows = self.conn.execute(sql, tuple(args)).fetchall()  # 执行查询
        result = []  # 结果容器
        for r in rows:  # 逐行处理
            item = dict(r)  # 复制成普通字典
            try:  # JSON 可能损坏（人工改库等极端情况）
                item["payload"] = json.loads(item["payload"])  # 解析成对象
            except Exception:  # 解析失败
                item["payload"] = {}  # 退化为空对象，保证接口稳定
            result.append(item)  # 加入结果
        return result  # 返回列表

    def delete_record(self, record_id, user_id=None):  # 删除业务记录
        """删除记录；传入 user_id 时只允许删除自己的记录。"""
        with self.lock:  # 加锁写入
            if user_id is None:  # 管理员路径
                cur = self.conn.execute("DELETE FROM records WHERE id=?", (record_id,))  # 直接删除
            else:  # 普通用户路径
                cur = self.conn.execute("DELETE FROM records WHERE id=? AND user_id=?", (record_id, user_id))  # 归属校验
            self.conn.commit()  # 提交事务
        return cur.rowcount > 0  # 返回是否真的删除了

    # -------------------------------------------------------------------- KV
    def get_kv(self, key, default=None):  # 读取应用配置
        """读取 JSON 配置；不存在时返回 default。"""
        with self.lock:  # 加锁读取
            row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()  # 查询
        if row is None:  # 不存在
            return default  # 返回默认值
        try:  # 配置值应为 JSON
            return json.loads(row["value"])  # 解析返回
        except Exception:  # 损坏时
            return default  # 返回默认值

    def set_kv(self, key, value):  # 写入应用配置
        """把 value 序列化为 JSON 并以 upsert 方式写入。"""
        text = json.dumps(value, ensure_ascii=False)  # 序列化
        with self.lock:  # 加锁写入
            self.conn.execute(
                "INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, text))  # SQLite upsert 语法
            self.conn.commit()  # 提交事务
        return True  # 返回成功

    # ------------------------------------------------------------------ 统计
    def user_stats(self):  # 管理员仪表盘：用户统计
        """返回 {总用户, 管理员数, 启用数, 今日新增, 记录总数}。"""
        today = datetime.now().strftime("%Y-%m-%d")  # 今日日期前缀
        with self.lock:  # 加锁读取
            total = self.conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]  # 用户总数
            admins = self.conn.execute("SELECT COUNT(*) AS c FROM users WHERE role='admin'").fetchone()["c"]  # 管理员数
            active = self.conn.execute("SELECT COUNT(*) AS c FROM users WHERE active=1").fetchone()["c"]  # 启用数
            today_new = \
                self.conn.execute("SELECT COUNT(*) AS c FROM users WHERE created_at LIKE ?", (today + "%",)).fetchone()[
                    "c"]  # 今日新增
            records = self.conn.execute("SELECT COUNT(*) AS c FROM records").fetchone()["c"]  # 记录总数
        return {"total": int(total), "admins": int(admins), "active": int(active), "today_new": int(today_new),
                "records": int(records)}  # 组装

    def close(self):  # 关闭数据库连接（进程退出前调用）
        """关闭 SQLite 连接，确保 WAL 落盘。"""
        with self.lock:  # 加锁
            try:  # 关闭可能重复调用
                self.conn.close()  # 关闭连接
            except Exception:  # 忽略重复关闭错误
                pass  # 静默
