# -*- coding: utf-8 -*-
# ↑ 编码声明，保证中文注释与 docstring 不乱码。
"""
security.py —— 密码哈希、令牌生成与输入清洗。

为什么不用第三方加密库：
1. 课程要求单文件 EXE 在“什么都没有的 Windows”上运行，依赖越少越稳；
2. Python 标准库 hashlib 已提供 PBKDF2-HMAC-SHA256，这是被 NIST 推荐的密码存储方案；
3. 所有实现都能逐行注释，便于初学者理解“为什么密码不能明文存”“为什么要加盐”。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入开销。

import hashlib  # ↑ 提供 pbkdf2_hmac / sha256，用于密码派生与令牌摘要。
import hmac  # ↑ 提供常量时间比较 compare_digest，防止时序侧信道攻击。
import os  # ↑ 提供 os.urandom，用操作系统 CSPRNG 生成真随机盐。
import re  # ↑ 正则表达式，用于用户名/密码强度校验与危险字符过滤。
import secrets  # ↑ 生成 URL 安全的随机令牌（会话 token、上传文件名）。

# ↓ PBKDF2 迭代次数：12 万次在普通笔记本上约 0.05 秒，能显著抬高暴力破解成本，又不影响登录体验。
PBKDF2_ITERATIONS = 120_000


# ↑ 该值会写入数据库的哈希串中（格式 pbkdf2$iterations$salt$hash），将来提高迭代次数不会破坏旧密码。


def hash_password(password: str, salt: bytes | None = None) -> str:
    """把明文密码转换为可安全存储的哈希串。

    参数：
    - password：用户输入的明文密码（只在内存中存在，绝不写数据库）。
    - salt：可选的盐；注册时传 None 让函数生成新盐，校验时传入数据库里保存的盐。

    返回值格式：`pbkdf2$120000$<salt_hex>$<hash_hex>`，自描述格式便于未来升级算法。
    """
    # ↓ 如果没有传入盐，就生成 16 字节（128 位）的随机盐；os.urandom 使用系统 CSPRNG。
    salt_bytes = salt if salt is not None else os.urandom(16)
    # ↑ 注意：盐不是秘密，可以公开存储；它的作用是让相同密码产生不同哈希，挡住彩虹表。
    # ↓ 调用标准库的 PBKDF2-HMAC-SHA256：把密码与盐反复迭代，输出 32 字节派生密钥。
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS, dklen=32)
    # ↑ encode("utf-8")：Python 字符串是 Unicode，必须先转字节才能参与哈希。
    # ↓ 用 $ 分隔各字段并全部转十六进制；hex() 输出小写、无前缀，便于数据库存储。
    return f"pbkdf2${PBKDF2_ITERATIONS}${salt_bytes.hex()}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码是否与数据库中的哈希串匹配。

    知识点：必须使用 hmac.compare_digest 而不是 ==，因为 == 会在第一个不同字节处提前返回，
    攻击者可以通过响应时间差逐字节猜出哈希；compare_digest 始终比较完整长度，耗时恒定。
    难度：中；这是安全编码中最容易被忽视的细节之一。
    """
    # ↓ 用 try 包裹：数据库里可能存在旧格式或被手工损坏的值，解析失败时应返回 False 而不是 500。
    try:
        # ↓ 按 $ 切分，期望得到 4 段：算法名、迭代次数、盐、哈希。
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        # ↓ 只支持 pbkdf2 算法；其它值视为不合法。
        if algo != "pbkdf2":
            # ↓ 立即返回 False，避免用未知算法做危险操作。
            return False
        # ↓ 把十六进制盐还原成字节。
        salt_bytes = bytes.fromhex(salt_hex)
        # ↓ 用存储的迭代次数重新计算，保证旧密码在参数升级后仍能校验。
        derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, int(iterations), dklen=32)
        # ↓ 常量时间比较：即使长度不同也不会泄露信息（compare_digest 内部处理）。
        return hmac.compare_digest(derived.hex(), hash_hex)
    except (ValueError, TypeError):
        # ↓ 任何解析错误都视为校验失败，绝不把异常抛给上层暴露内部格式。
        return False


def new_token() -> str:
    """生成会话令牌：32 字节（256 位）URL 安全随机串。

    为什么不用 uuid4：uuid 只有 122 位随机性且格式固定，token_urlsafe 更适合放进 HTTP 头与 localStorage。
    """
    # ↓ secrets.token_urlsafe 使用 CSPRNG，输出只含 A-Z a-z 0-9 - _，不会破坏 HTTP 头。
    return secrets.token_urlsafe(32)


def token_fingerprint(token: str) -> str:
    """对令牌做 SHA-256 摘要，数据库只存摘要而不存明文令牌。

    理由：即使数据库泄露，攻击者也无法直接拿摘要当令牌使用；这是“纵深防御”的常见做法。
    知识点：SHA-256 不需要加盐，因为令牌本身已经是高熵随机值，彩虹表无从下手。
    """
    # ↓ encode 后哈希，hexdigest 返回 64 字符十六进制串。
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def valid_username(name: str) -> bool:
    """校验用户名：3-32 位，只允许字母、数字、下划线、连字符与中文。

    为什么限制字符集：用户名会出现在审计日志、导出文件名与前端模板中，
    过度宽松会带来注入与路径穿越风险；白名单比黑名单更安全。
    """
    # ↓ 先判断类型，防止前端传入 null 导致 re.fullmatch 抛异常。
    if not isinstance(name, str):
        return False
    # ↓ fullmatch 要求整个字符串都匹配；\u4e00-\u9fa5 覆盖常用汉字。
    return re.fullmatch(r"[A-Za-z0-9_\-\u4e00-\u9fa5]{3,32}", name) is not None


def valid_password(password: str) -> bool:
    """校验密码强度：至少 6 位，且必须同时包含字母与数字。

    课程演示项目不强制特殊符号，避免演示账号难以输入；但拒绝纯数字/纯字母的弱密码。
    """
    # ↓ 类型检查：防止 None 或数字进入后续正则。
    if not isinstance(password, str):
        return False
    # ↓ 长度下限 6、上限 64：上限用于防止超长输入造成哈希计算拒绝服务。
    if not (6 <= len(password) <= 64):
        return False
    # ↓ 至少一个字母（大小写均可）。
    has_alpha = re.search(r"[A-Za-z]", password) is not None
    # ↓ 至少一个数字。
    has_digit = re.search(r"\d", password) is not None
    # ↓ 两者必须同时满足。
    return has_alpha and has_digit


def safe_filename(name: str) -> str:
    """把用户上传的原始文件名清洗为安全文件名。

    处理内容：
    1. 去掉路径分隔符与 ..，防止路径穿越（../../windows/system32）；
    2. 只保留字母数字、点、下划线、连字符与中文；
    3. 限制长度，并追加随机前缀，避免同名覆盖与信息泄露。
    """
    # ↓ 只取最后一段，去掉客户端可能伪造的目录部分（Windows 与 POSIX 分隔符都处理）。
    base = os.path.basename(name.replace("\\", "/"))
    # ↓ 把不安全字符替换为下划线；中文保留，方便老师识别。
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fa5]", "_", base)
    # ↓ 去掉开头的点，避免生成隐藏文件或 . / .. 这类特殊名。
    cleaned = cleaned.lstrip(".") or "upload"
    # ↓ 限制长度 80，避免超过 Windows 路径长度限制。
    cleaned = cleaned[:80]
    # ↓ 生成 8 位随机前缀，既防重名又不暴露原始上传顺序。
    return f"{secrets.token_hex(4)}_{cleaned}"
