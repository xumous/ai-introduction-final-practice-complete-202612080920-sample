# -*- coding: utf-8 -*-
"""launcher.py —— 桌面版 + 网页版共用的启动器（单实例、后台线程、无控制台）。

设计目标（对应用户要求）：
1. 双击 EXE 即同时启动前端与后端：后端在后台线程跑 Flask，前端用 Edge/Chrome 的 --app
   模式打开一个“无地址栏”的桌面窗口；
2. 关闭前端窗口后后端不退出：主线程只等待一个 Event，窗口进程退出不会影响 Python 进程；
3. 网页版监听 0.0.0.0 且端口不常见（每个项目不同），但默认不打开浏览器；
4. 单文件 EXE 第二次双击时不再启动第二个后端，只把窗口重新打开，避免端口冲突；
5. 打包为 --noconsole，没有控制台；所有日志写入数据目录的 logs/app.log。

知识点（难度中等偏上）：
- `werkzeug.serving.make_server(..., threaded=True)`：比 app.run 更可控，可在子线程 serve_forever；
- Edge/Chrome 的 `--app=URL`：Chromium 的“应用窗口”模式，没有标签页和地址栏，效果接近原生桌面应用；
- `subprocess.DETACHED_PROCESS`：让浏览器进程与 Python 进程解耦，窗口关闭不会给 Python 发信号；
- 端口探测：先 HTTP GET /api/health，比对 app_id，判断“是本应用的旧实例”还是“别的程序占用”。
"""

# 标准库导入区：全部内置，保证零外部依赖。
import os  # 路径、目录创建、环境变量
import sys  # 打包环境判断、标准流兜底
import time  # 等待服务器就绪、超时控制
import json  # 解析健康检查返回的 JSON
import socket  # 端口探测（TCP 连接）
import threading  # 后台线程运行 HTTP 服务器
import subprocess  # 启动 Edge/Chrome 应用窗口
import webbrowser  # 找不到 Chromium 时的兜底方案
import logging  # 文件日志
from logging.handlers import RotatingFileHandler  # 日志轮转，防止日志无限增长
from urllib.request import urlopen  # 标准库 HTTP 客户端，用于健康检查
from urllib.error import URLError  # 网络错误类型

# werkzeug 随 Flask 一起安装，这里只用到它的 WSGI 服务器。
from werkzeug.serving import make_server  # 可编程启动的 WSGI 服务器


def ensure_std_streams():  # PyInstaller --noconsole 下 sys.stdout/stderr 为 None
    """把缺失的标准流指向 devnull，避免任何 print / 日志 handler 抛 AttributeError。"""
    if sys.stdout is None:  # 无控制台时 stdout 为 None
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # 指向空设备
    if sys.stderr is None:  # 同理处理 stderr
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # 指向空设备


def app_base_dir():  # 返回“程序所在目录”
    """打包后是 EXE 所在目录，源码运行时是项目根目录。"""
    if getattr(sys, "frozen", False):  # 单文件 EXE
        return os.path.dirname(os.path.abspath(sys.executable))  # EXE 所在目录
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # core/ 的上一级


def data_dir(app_id):  # 返回可写数据目录
    """优先使用 EXE 旁的 data 目录（便携），不可写时退回 %LOCALAPPDATA%。

    为什么这样做：把数据库、日志、浏览器配置放在 EXE 旁边，用户拷贝整个文件夹即可迁移；
    但若 EXE 放在 Program Files 等只读位置，就必须退回用户目录，否则程序无法启动。
    """
    portable = os.path.join(app_base_dir(), "data")  # 便携模式目录
    try:  # 尝试创建并写入测试文件
        os.makedirs(portable, exist_ok=True)  # 创建目录
        probe = os.path.join(portable, ".write_test")  # 测试文件路径
        with open(probe, "w", encoding="utf-8") as fh:  # 打开写入
            fh.write("ok")  # 写一个字节
        os.remove(probe)  # 删除测试文件
        return portable  # 可写，使用便携目录
    except Exception:  # 只读或无权限
        fallback = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AI101FinalPractice",
                                app_id)  # 用户目录
        os.makedirs(fallback, exist_ok=True)  # 创建
        return fallback  # 返回兜底目录


def setup_logging(directory):  # 配置文件日志
    """写入 logs/app.log，单文件 2MB，保留 3 份。"""
    log_dir = os.path.join(directory, "logs")  # 日志目录
    os.makedirs(log_dir, exist_ok=True)  # 创建
    logger = logging.getLogger("app")  # 具名 logger，避免污染根 logger
    logger.setLevel(logging.INFO)  # 记录 INFO 及以上
    if not logger.handlers:  # 防止重复添加 handler（单实例重启场景）
        handler = RotatingFileHandler(os.path.join(log_dir, "app.log"), maxBytes=2 * 1024 * 1024, backupCount=3,
                                      encoding="utf-8")  # 轮转文件
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))  # 时间 + 级别 + 内容
        logger.addHandler(handler)  # 挂载
    return logger  # 返回 logger


def port_open(port, host="127.0.0.1", timeout=0.35):  # 判断端口是否有进程监听
    """尝试 TCP 连接；成功返回 True。"""
    try:  # socket 可能抛异常
        with socket.create_connection((host, port), timeout=timeout) as sock:  # 建立短连接
            sock.settimeout(timeout)  # 设置读超时
            return True  # 连上了
    except OSError:  # 拒绝连接 / 超时
        return False  # 没有监听


def is_our_instance(port, app_id):  # 判断端口上跑的是不是本应用
    """GET /api/health，比对 app_id，避免误判其它程序。"""
    try:  # 网络请求可能失败
        with urlopen("http://127.0.0.1:%d/api/health" % port, timeout=1.2) as resp:  # 请求健康检查
            data = json.loads(resp.read().decode("utf-8"))  # 解析 JSON
        return bool(data.get("ok")) and data.get("app_id") == app_id  # 标记与 id 都匹配才算
    except (URLError, OSError, ValueError):  # 连接失败或返回非 JSON
        return False  # 不是本应用


def find_browser():  # 查找可用的 Chromium 浏览器
    """按 Edge → Chrome 顺序返回可执行文件路径，找不到返回 None。"""
    candidates = [  # 常见安装位置（64 位与 32 位）
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Microsoft\Edge\Application\msedge.exe"),  # Edge 32 位目录
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Microsoft\Edge\Application\msedge.exe"),
        # Edge 64 位目录
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
        # Chrome 64 位
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Google\Chrome\Application\chrome.exe"),  # Chrome 32 位
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),  # 用户级 Chrome
    ]  # 候选列表结束
    for path in candidates:  # 依次检查
        if path and os.path.isfile(path):  # 文件存在
            return path  # 返回第一个可用浏览器
    return None  # 都没有


def open_app_window(url, title, profile_dir, logger):  # 打开桌面窗口
    """用 Chromium 应用窗口打开 url；失败时退回默认浏览器。"""
    browser = find_browser()  # 查找浏览器
    if browser:  # 找到 Chromium
        os.makedirs(profile_dir, exist_ok=True)  # 独立的用户数据目录，避免复用已有浏览器会话
        args = [  # 命令行参数
            browser,  # 可执行文件
            "--app=" + url,  # 应用窗口模式（无地址栏）
            "--window-size=1500,950",  # 初始窗口尺寸
            "--user-data-dir=" + profile_dir,  # 独立配置目录
            "--no-first-run",  # 跳过首次运行引导
            "--no-default-browser-check",  # 跳过默认浏览器检查
            "--disable-features=Translate,MediaRouter",  # 关闭翻译气泡与投屏，界面更干净
            "--app-auto-launched",  # 标记为应用启动（部分版本支持）
        ]  # 参数结束
        try:  # 启动可能失败
            creation = 0x00000008 if os.name == "nt" else 0  # Windows 的 DETACHED_PROCESS，彻底解耦
            subprocess.Popen(args, creationflags=creation, close_fds=True)  # 启动浏览器，不等待
            logger.info("desktop window launched: %s", browser)  # 记录
            return True  # 成功
        except Exception as exc:  # 启动异常
            logger.warning("failed to launch browser: %s", exc)  # 记录原因
    try:  # 兜底方案
        webbrowser.open(url, new=1)  # 用系统默认浏览器打开
        logger.info("fallback to default browser")  # 记录
        return True  # 视为成功
    except Exception as exc:  # 连默认浏览器都失败
        logger.error("cannot open any browser: %s", exc)  # 记录
        return False  # 失败


def show_error(message):  # 无控制台时用系统弹窗提示致命错误
    """Windows 下调用 MessageBoxW；其它平台退化为 stderr。"""
    try:  # 导入可能失败（非 Windows）
        import ctypes  # 标准库 ctypes
        ctypes.windll.user32.MessageBoxW(None, str(message), "Application Error", 0x10)  # 错误图标弹窗
    except Exception:  # 非 Windows 或调用失败
        print(message, file=sys.stderr)  # 退化为标准错误输出


def pick_port(preferred, app_id, logger):  # 选择监听端口
    """若首选端口被本应用占用 => 返回 (preferred, True)；被其它程序占用则顺延。"""
    if not port_open(preferred):  # 端口空闲
        return preferred, False  # 直接使用
    if is_our_instance(preferred, app_id):  # 是本应用的旧实例
        return preferred, True  # 复用旧实例
    for candidate in range(preferred + 1, preferred + 30):  # 顺延最多 29 个端口
        if not port_open(candidate):  # 找到空闲端口
            logger.warning("port %s busy, switched to %s", preferred, candidate)  # 记录
            return candidate, False  # 返回新端口
    raise RuntimeError("no free port available")  # 极端情况：全部占用


def lan_ip():  # 获取局域网 IP（仅用于日志/README 提示）
    """通过 UDP connect 技巧获取出口网卡地址，不真正发包。"""
    try:  # 可能失败（无网络）
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)  # UDP 套接字
        sock.connect(("8.8.8.8", 80))  # 连接到公网地址（不会发包）
        ip = sock.getsockname()[0]  # 取本端地址
        sock.close()  # 关闭
        return ip  # 返回
    except Exception:  # 无网络
        return "127.0.0.1"  # 退化为本地地址


class ServerThread(threading.Thread):  # 后台 HTTP 服务器线程
    """在守护线程里运行 werkzeug 服务器，主线程继续负责窗口与生命周期。"""

    def __init__(self, app, host, port, logger):  # 构造函数
        super().__init__(daemon=True, name="http-server")  # 守护线程：主线程退出时不阻塞
        self.server = make_server(host, port, app, threaded=True)  # 创建 WSGI 服务器，多线程处理请求
        self.logger = logger  # 保存日志器

    def run(self):  # 线程入口
        self.logger.info("http server serving on %s:%s", *self.server.server_address[:2])  # 记录监听地址
        self.server.serve_forever()  # 阻塞循环处理请求

    def stop(self):  # 优雅停止
        self.server.shutdown()  # 通知 serve_forever 退出


def run(meta, app, open_window=True):  # 统一启动入口
    """启动日志→单实例检查→后台服务器→桌面窗口→主线程常驻。

    meta: 项目元信息（app_id/port/name_en 等）
    app: create_app 返回的 Flask 实例
    open_window: False 时只跑网页版（不打开任何窗口）
    """
    ensure_std_streams()  # 先修好标准流，后面任何日志都安全
    directory = data_dir(meta["app_id"])  # 数据目录
    logger = setup_logging(directory)  # 初始化日志
    logger.info("starting %s v%s", meta.get("name_en"), meta.get("version"))  # 启动日志
    port, reuse = pick_port(int(meta["port"]), meta["app_id"], logger)  # 选端口
    url = "http://127.0.0.1:%d/" % port  # 桌面窗口访问地址
    if reuse:  # 已有旧实例
        logger.info("existing instance detected on port %d", port)  # 记录
        if open_window:  # 需要打开窗口
            open_app_window(url, meta.get("name_en", ""), os.path.join(directory, "browser_profile"), logger)  # 只开窗口
        return  # 新进程退出，旧后端继续服务
    server_thread = ServerThread(app, "0.0.0.0", port, logger)  # 创建服务器线程（监听 0.0.0.0 满足网页版要求）
    server_thread.start()  # 启动
    for _ in range(80):  # 最多等待 8 秒
        if is_our_instance(port, meta["app_id"]):  # 健康检查通过
            break  # 就绪
        time.sleep(0.1)  # 每 100ms 重试
    else:  # 超时仍未就绪
        logger.error("server failed to become ready")  # 记录
        show_error("The local service failed to start. See logs in:\n" + directory)  # 弹窗提示
        return  # 退出
    logger.info("ready at %s (LAN: http://%s:%d/)", url, lan_ip(), port)  # 打印局域网地址
    if open_window:  # 默认桌面版
        open_app_window(url, meta.get("name_en", ""), os.path.join(directory, "browser_profile"), logger)  # 打开应用窗口
    try:  # 主线程常驻，保证“关闭前端窗口后端不停”
        while True:  # 无限等待
            time.sleep(3600)  # 每小时醒一次，几乎不耗 CPU
    except KeyboardInterrupt:  # 控制台 Ctrl+C（网页版调试时可用）
        logger.info("interrupted, shutting down")  # 记录
        server_thread.stop()  # 优雅关闭
