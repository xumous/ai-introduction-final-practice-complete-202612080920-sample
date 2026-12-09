# -*- coding: utf-8 -*-
# ↑ 文件编码声明：保证中文注释在任意编辑器/终端中都能正确显示。
"""
config.py —— 路径、运行模式与全局配置的解析中心。

为什么需要这个模块：
1. PyInstaller 的 --onefile 单文件模式会把资源解压到一个临时目录（sys._MEIPASS），
   而用户数据必须写到 EXE 旁边（或用户目录），否则程序退出后数据就消失了。
   所以“资源目录”和“数据目录”必须分开计算，本模块负责这件事。
2. 所有其它模块都从这里取路径，避免在 30 个项目里各写一遍 os.path 逻辑导致行为不一致。
3. 启动时的关键决策（是否冻结、是否可写、日志目录在哪）集中在此，便于排查“换了台电脑就打不开”的问题。
"""
from __future__ import annotations  # ↑ 延迟解析类型注解，让 Python 3.12 在导入时不必求值类型，启动更快且避免循环引用。

import os  # ↑ 标准库：拼接路径、创建目录、判断文件是否存在，是所有本地资源操作的基础。
import sys  # ↑ 标准库：读取 sys.frozen / sys._MEIPASS / sys.executable，用来判断是否处于 PyInstaller 打包环境。
import logging  # ↑ 标准库：统一日志入口；出错时写文件而不是弹控制台，符合“后端不跳控制台”的要求。
from logging.handlers import RotatingFileHandler  # ↑ 轮转日志处理器：日志超过 2MB 自动切分，避免长期运行撑满磁盘。

from . import meta  # ↑ 导入项目身份常量（名称、端口、主题色等），路径命名会用到 APP_ID。


def _is_frozen() -> bool:
    """判断当前是否运行在 PyInstaller 打包出的 EXE 中。

    知识点：PyInstaller 在启动时会向 sys 模块注入 `frozen=True` 以及 `_MEIPASS` 属性；
    难度：低；但漏判会导致开发时资源路径错位，因此单独封装成函数并在启动日志中打印。
    """
    # ↓ getattr 的第三个参数是默认值：开发环境没有 frozen 属性时返回 False，而不是抛异常。
    return bool(getattr(sys, "frozen", False))


def _resource_dir() -> str:
    """返回“只读资源”的根目录（前端静态文件、模型权重、种子数据）。

    - 打包后：sys._MEIPASS 指向 onefile 解压出的临时目录，PyInstaller 把 --add-data 的内容放在这里。
    - 开发时：本文件位于 <项目根>/app/config.py，因此向上一级就是项目根目录。
    为什么必须区分：如果把只读资源路径写成 EXE 所在目录，打包后就会找不到文件。
    """
    # ↓ 三元表达式：冻结环境优先使用 _MEIPASS，否则用当前文件的父目录的父目录（项目根）。
    base = getattr(sys, "_MEIPASS", None) if _is_frozen() else os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    # ↓ 极端情况下 _MEIPASS 可能不存在，兜底到可执行文件目录，保证程序不因路径为空而崩溃。
    return base or os.path.dirname(os.path.abspath(sys.executable))


def _app_home() -> str:
    """返回“用户数据”的根目录，优先放在 EXE 旁边，失败时退到 LOCALAPPDATA。

    为什么优先 EXE 旁边：课程要求单文件 EXE 可以双击即用，数据（账号、历史记录）放在旁边最直观，
    拷走整个文件夹就能带走数据。但如果 EXE 放在 Program Files 等只读目录，写入会失败，
    此时自动退到 %LOCALAPPDATA%\\<APP_ID>，保证任何 Windows 机器都能运行。
    """
    # ↓ 冻结时用可执行文件所在目录；开发时用项目根目录（本文件上两级）。
    candidate = os.path.dirname(os.path.abspath(sys.executable)) if _is_frozen() else os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    # ↓ 通过“实际创建一次目录并写入探针文件”来验证可写性，比 os.access 更可靠（Windows 的 ACL 行为复杂）。
    try:
        # ↓ 数据目录命名为 data，和源码/资源分开，便于用户备份或清空。
        target = os.path.join(candidate, "data")
        # ↓ exist_ok=True 表示目录已存在也不报错；makedirs 会同时创建多级父目录。
        os.makedirs(target, exist_ok=True)
        # ↓ 写入一个极小的探针文件，验证当前用户确实有写权限。
        probe = os.path.join(target, ".write_probe")
        # ↓ 以追加模式打开：即使文件已存在也不会截断；编码用 utf-8 保证跨区域设置一致。
        with open(probe, "a", encoding="utf-8") as fh:
            # ↓ 写入一个字符即可证明可写；真正的文件内容不重要。
            fh.write("ok")
        # ↓ 验证成功后删除探针，保持目录整洁（删除失败也不影响主流程，下面用 try 包裹）。
        try:
            # ↓ remove 只删除文件，不递归，避免误删。
            os.remove(probe)
        except OSError:
            # ↓ 如果杀毒软件短暂锁定文件，删除失败可以忽略；not pass 而是写注释说明原因。
            pass
        # ↓ 返回验证通过的数据目录。
        return target
    except OSError:
        # ↓ 回退路径：Windows 用户目录下的 LocalAppData，普通用户一定有写权限。
        fallback = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AI_Practice", meta.APP_ID)
        # ↓ 同样确保目录存在；如果这里也失败，就让异常向上抛，由 main.py 弹窗提示。
        os.makedirs(fallback, exist_ok=True)
        # ↓ 返回回退目录。
        return fallback


# ↓ 只读资源根目录：前端文件、模型、种子数据都从这里读取。
RESOURCE_DIR = _resource_dir()
# ↑ 该常量在模块导入时计算一次，后续所有资源访问复用它，避免重复 IO。

# ↓ 可写数据根目录：数据库、上传文件、日志、导出文件都放在这里。
DATA_DIR = _app_home()

# ↓ 前端静态目录：Flask 用它来提供 index.html、CSS、JS 与字体。
FRONTEND_DIR = os.path.join(RESOURCE_DIR, "frontend")

# ↓ 模型权重目录：各项目训练好的 .npz/.json 权重放在这里，运行时只读加载。
MODEL_DIR = os.path.join(RESOURCE_DIR, "models")

# ↓ 种子数据目录：演示数据、知识库、语料等只读 JSON，首次启动时导入数据库。
SEED_DIR = os.path.join(RESOURCE_DIR, "data_seed")

# ↓ SQLite 数据库文件路径：所有账号、会话、审计与业务数据都存这里，单文件便于备份。
DB_PATH = os.path.join(DATA_DIR, "app.db")

# ↓ 上传文件目录：用户上传的图片/音频/报告保存在这里，文件名经过安全处理。
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")

# ↓ 日志目录：无控制台运行时，所有异常与访问记录写入这里。
LOG_DIR = os.path.join(DATA_DIR, "logs")

# ↓ 导出目录：管理员导出数据时生成的 JSON/CSV 放在这里。
EXPORT_DIR = os.path.join(DATA_DIR, "exports")

# ↓ 服务监听地址：课程要求网页版必须监听 0.0.0.0，这样同一局域网内的手机/另一台电脑也能访问。
BIND_HOST = "0.0.0.0"

# ↓ 本机访问地址：桌面窗口与健康检查使用 127.0.0.1，避免经过网卡带来的额外延迟。
LOCAL_URL = f"http://127.0.0.1:{meta.PORT}"

# ↓ 运行模式：由 main.py 根据命令行参数写入（desktop 或 web），仅用于页面展示与日志。
RUNTIME_MODE = "desktop"


def ensure_dirs() -> None:
    """创建所有必要的可写目录。

    为什么单独提供函数而不是在导入时创建：导入副作用会让单元测试和打包分析阶段也去写磁盘，
    把创建动作放在 main.py 启动时显式调用，流程更可控。
    """
    # ↓ 遍历所有需要存在的目录，逐个创建；exist_ok=True 保证重复调用安全。
    for path in (DATA_DIR, UPLOAD_DIR, LOG_DIR, EXPORT_DIR):
        # ↓ makedirs 支持多级目录；如果父目录存在也不会报错。
        os.makedirs(path, exist_ok=True)


def setup_logging() -> logging.Logger:
    """配置全局日志：同时写轮转文件与标准错误流。

    设计理由：
    1. 打包为 --noconsole 后没有控制台，必须落盘才能排错；
    2. 开发时仍希望终端能看到实时日志，所以同时挂一个 StreamHandler；
    3. 日志格式包含时间、级别、模块名与行号，定位问题时不需要猜。
    """
    # ↓ 根日志器是全局单例；getLogger() 不传名字即根日志器。
    logger = logging.getLogger()
    # ↓ 避免 main.py 被重复调用时重复添加处理器（否则每条日志会出现多遍）。
    if logger.handlers:
        # ↓ 已经有处理器就直接返回，保持幂等。
        return logger
    # ↓ INFO 级别：既能看到启动流程，又不会被调试信息淹没。
    logger.setLevel(logging.INFO)
    # ↓ 统一的格式：时间 | 级别 | 模块:行号 | 消息，方便 grep。
    formatter = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s:%(lineno)d | %(message)s")
    # ↓ 文件处理器：单文件最大 2MB，保留 3 个历史文件，最多占用约 8MB。
    file_handler = RotatingFileHandler(os.path.join(LOG_DIR, "app.log"), maxBytes=2 * 1024 * 1024, backupCount=3,
                                       encoding="utf-8")
    # ↑ 指定 encoding="utf-8" 很关键：Windows 默认 GBK 会把中文日志写成乱码。
    file_handler.setFormatter(formatter)
    # ↓ 文件日志记录 INFO 及以上。
    file_handler.setLevel(logging.INFO)
    # ↓ 把文件处理器挂到根日志器。
    logger.addHandler(file_handler)
    # ↓ 控制台处理器：开发时可见；打包为 noconsole 时 stderr 为 None，写入会被自动忽略，不会报错。
    stream_handler = logging.StreamHandler()
    # ↓ 控制台使用同样的格式，保持一致性。
    stream_handler.setFormatter(formatter)
    # ↓ 控制台日志级别同样为 INFO。
    stream_handler.setLevel(logging.INFO)
    # ↓ 挂载控制台处理器。
    logger.addHandler(stream_handler)
    # ↓ 返回配置好的日志器，调用方可以直接使用。
    return logger


def describe_environment() -> dict:
    """收集启动环境信息，写入日志并展示在管理端“系统信息”页面。

    返回字典而不是字符串，是因为前端需要结构化展示；同时避免在函数里做格式化决策。
    """
    # ↓ 字典的键名使用英文，前端 i18n 负责翻译，后端不承担文案职责。
    return {
        # ↓ 是否处于打包环境。
        "frozen": _is_frozen(),
        # ↓ Python 版本：排查“某台电脑 Python 版本不一致”时非常有用。
        "python": sys.version.split()[0],
        # ↓ 可执行文件路径（开发时为 python.exe）。
        "executable": sys.executable,
        # ↓ 资源根目录：确认前端/模型是否被正确打包。
        "resource_dir": RESOURCE_DIR,
        # ↓ 数据根目录：确认数据写到了哪里。
        "data_dir": DATA_DIR,
        # ↓ 当前监听端口。
        "port": meta.PORT,
        # ↓ 应用标识与版本。
        "app_id": meta.APP_ID,
        "version": meta.VERSION,
    }
