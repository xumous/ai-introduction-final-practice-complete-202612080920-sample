# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释与异常提示需要 UTF-8。
"""
main.py —— 单文件 EXE 的统一入口。

职责：
1. 解析命令行参数：默认启动桌面窗口；--web 只启动服务不打开浏览器；--no-tray 关闭托盘。
2. 初始化目录、日志、数据库、业务种子数据。
3. 用 Waitress（生产级 WSGI 服务器）在 0.0.0.0:<唯一端口> 启动前后端一体的服务。
4. 桌面模式：创建系统托盘图标 + 原生 WebView 窗口；关闭窗口后进程与后端继续运行（符合需求）。
5. 单实例保护：同一端口已有本应用运行时，直接打开已有界面，避免重复启动导致端口冲突。
6. 出错时写日志并弹 Windows 消息框（打包为 --noconsole 后没有控制台，必须给用户可见反馈）。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入开销。

import argparse  # ↑ 解析 --web/--port 等命令行参数。
import ctypes  # ↑ 调用 Windows API：DPI、消息框、内存统计。
import logging  # ↑ 日志对象。
import os  # ↑ 路径与文件夹操作。
import socket  # ↑ 端口探测与单实例检测。
import subprocess  # ↑ 启动 Edge 应用窗口作为 WebView 兜底。
import sys  # ↑ 获取可执行文件路径、退出码。
import threading  # ↑ 后台线程：WSGI 服务、托盘、延迟退出。
import time  # ↑ 启动等待与重试。
import urllib.request  # ↑ 通过 HTTP 探测已有实例。
import webbrowser  # ↑ 兜底用默认浏览器打开界面。

from app import config, db, meta  # ↑ 路径、数据层、项目元信息。


def _message_box(title: str, text: str, error: bool = False) -> None:
    """在 Windows 上弹出消息框；其它平台退化为标准输出。

    为什么需要：PyInstaller 使用 --noconsole 打包后，sys.stderr 为 None，
    异常如果只 print 用户什么都看不到；MessageBoxW 是系统自带 API，无需额外依赖。
    """
    # ↓ 只有 Windows 才有 user32.MessageBoxW。
    if os.name == "nt":
        # ↓ MB_ICONERROR=0x10，MB_ICONINFORMATION=0x40；组合 MB_OK=0。
        flags = 0x10 if error else 0x40
        # ↓ 调用 API：参数依次为父窗口、内容、标题、图标标志。
        ctypes.windll.user32.MessageBoxW(0, str(text), str(title), flags)
        # ↓ 消息框弹出后返回。
        return
    # ↓ 非 Windows 平台直接打印到标准输出，方便开发调试。
    print(f"[{title}] {text}", file=sys.stderr)


def _set_dpi_aware() -> None:
    """声明进程 DPI 感知，避免高分屏下窗口与字体模糊。

    知识点：Windows 默认对未声明 DPI 感知的程序做位图拉伸，界面会发虚；
    SetProcessDpiAwareness(2) 表示“每显示器 DPI 感知”，是现代桌面程序推荐值。
    """
    # ↓ 只在 Windows 上调用。
    if os.name != "nt":
        return
    # ↓ 用 try 包裹：部分老系统没有 Shcore.dll。
    try:
        # ↓ 2 = PROCESS_PER_MONITOR_DPI_AWARE。
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        # ↓ 退化为系统级 DPI 感知（Vista+ 可用）。
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            # ↓ 都失败也不影响主流程，只是显示可能略糊。
            pass


def _port_in_use(port: int) -> bool:
    """检测端口是否已被监听。"""
    # ↓ 创建 TCP socket。
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # ↓ 连接超时设为 0.3 秒，避免启动卡顿。
    sock.settimeout(0.3)
    # ↓ connect_ex 返回 0 表示连接成功（端口被占用）。
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        # ↓ 无论结果如何都要关闭 socket，释放资源。
        sock.close()


def _existing_instance(port: int) -> bool:
    """判断占用端口的是否是本应用（通过 /api/health 的 app 字段）。"""
    # ↓ 构造健康检查地址。
    url = f"http://127.0.0.1:{port}/api/health"
    # ↓ 设置 1.5 秒超时，避免卡死。
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            # ↓ 读取 JSON 并解析。
            import json
            # ↓ 解析响应体。
            data = json.loads(resp.read().decode("utf-8"))
        # ↓ 对比应用标识。
        return data.get("app") == meta.APP_ID
    except Exception:
        # ↓ 任何异常都视为“不是本应用”或“尚未就绪”。
        return False


def _wait_ready(port: int, timeout: float = 25.0) -> bool:
    """等待服务真正可用：轮询健康检查直到成功或超时。"""
    # ↓ 记录开始时间。
    start = time.time()
    # ↓ 循环直到超时。
    while time.time() - start < timeout:
        # ↓ 依次尝试连接并请求健康检查。
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.8) as resp:
                # ↓ 状态码 200 即认为就绪。
                if resp.status == 200:
                    return True
        except Exception:
            # ↓ 未就绪则短暂休眠，避免忙等占满 CPU。
            time.sleep(0.25)
    # ↓ 超时返回 False。
    return False


def _find_edge() -> str | None:
    """查找 Microsoft Edge 可执行文件路径，用于“应用模式”窗口兜底。"""
    # ↓ 常见安装路径（64 位与 32 位）。
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
    ]
    # ↓ 逐个检查文件是否存在。
    for path in candidates:
        # ↓ 存在即返回。
        if path and os.path.isfile(path):
            return path
    # ↓ 都没找到返回 None。
    return None


def _open_app_window(url: str) -> None:
    """打开一个无地址栏的桌面式窗口：优先 Edge --app，其次默认浏览器。"""
    # ↓ 查找 Edge。
    edge = _find_edge()
    # ↓ 找到则用应用模式启动，窗口更接近原生桌面程序。
    if edge:
        try:
            # ↓ --app 去掉地址栏与工具栏；--window-size 设定初始尺寸。
            subprocess.Popen([edge, f"--app={url}", "--window-size=1440,920"], close_fds=True)
            # ↓ 启动成功直接返回。
            return
        except Exception:
            # ↓ 启动失败则继续走浏览器兜底。
            pass
    # ↓ 兜底：默认浏览器打开。
    webbrowser.open(url, new=1)


def _make_tray(url: str, on_quit=None):
    """创建系统托盘图标；失败返回 None（不影响后端运行）。

    托盘菜单：
    - Open interface：打开桌面窗口/浏览器；
    - Copy address：复制监听地址；
    - Open data folder：打开数据目录；
    - Quit：彻底退出后端。
    """
    # ↓ 依赖 pystray 与 Pillow；缺失时直接返回 None。
    try:
        import pystray
        from PIL import Image
    except Exception:
        # ↓ 没有依赖就跳过托盘，程序仍可运行。
        return None
    # ↓ 托盘图标优先使用打包资源中的 App.ico。
    icon_path = os.path.join(config.RESOURCE_DIR, "App.ico")
    # ↓ 读取图标；失败则生成一个 64x64 的纯色方块作为占位。
    try:
        image = Image.open(icon_path)
        # ↓ 统一转为 RGBA，托盘对透明通道支持更好。
        image = image.convert("RGBA")
    except Exception:
        # ↓ 占位图标：主题色方块 + 白色边框。
        image = Image.new("RGBA", (64, 64), (30, 30, 40, 255))
        # ↓ 画一个居中的强调色矩形（不依赖字体，避免中文渲染问题）。
        for x in range(12, 52):
            for y in range(12, 52):
                image.putpixel((x, y), (79, 70, 229, 255))

    # ↓ 定义“打开界面”回调。
    def _open(_icon=None, _item=None):
        # ↓ 打开应用窗口。
        _open_app_window(url)

    # ↓ 定义“复制地址”回调。
    def _copy(_icon=None, _item=None):
        # ↓ 用 tkinter 访问剪贴板（标准库，无需额外依赖）；失败则忽略。
        try:
            import tkinter
            # ↓ 创建隐藏根窗口。
            root = tkinter.Tk()
            # ↓ 隐藏窗口。
            root.withdraw()
            # ↓ 清空并写入剪贴板。
            root.clipboard_clear()
            root.clipboard_append(url)
            # ↓ 更新剪贴板（Windows 需要 update 才真正写入）。
            root.update()
            # ↓ 销毁隐藏窗口。
            root.destroy()
        except Exception:
            # ↓ 剪贴板失败不影响其它功能。
            pass

    # ↓ 定义“打开数据目录”回调。
    def _data(_icon=None, _item=None):
        # ↓ os.startfile 是 Windows 打开资源管理器的标准方式。
        try:
            os.startfile(config.DATA_DIR)
        except Exception:
            pass

    # ↓ 定义“退出”回调。
    def _quit(icon=None, _item=None):
        # ↓ 停止托盘图标。
        try:
            icon.stop()
        except Exception:
            pass
        # ↓ 如果调用方提供了清理函数则调用。
        if on_quit:
            on_quit()
        # ↓ 强制退出进程；后端线程随之结束。
        os._exit(0)

    # ↓ 构建菜单项。
    menu = pystray.Menu(
        # ↓ default=True 表示双击托盘图标执行该项。
        pystray.MenuItem("Open interface", _open, default=True),
        # ↓ 复制地址。
        pystray.MenuItem("Copy address", _copy),
        # ↓ 打开数据目录。
        pystray.MenuItem("Open data folder", _data),
        # ↓ 分隔线。
        pystray.Menu.SEPARATOR,
        # ↓ 退出。
        pystray.MenuItem("Quit", _quit),
    )
    # ↓ 创建托盘对象；title 是鼠标悬停提示。
    icon = pystray.Icon(meta.APP_ID, image, f"{meta.TITLE_EN} · {url}", menu)
    # ↓ run_detached 在独立线程运行消息循环，不阻塞主线程。
    icon.run_detached()
    # ↓ 返回图标对象，便于后续 stop。
    return icon


def _screen_size() -> tuple[int, int]:
    """读取主显示器的“逻辑分辨率”（已按 DPI 缩放换算），避免窗口超出屏幕。

    背景：Windows 在高 DPI 下会有两组坐标。DPI 感知进程拿到物理像素（例如 1920×1080），
    而 CSS/窗口布局使用逻辑像素（125% 缩放时为 1536×864）。pywebview 的窗口尺寸按逻辑像素处理，
    因此必须用 GetDpiForSystem 把物理像素换算成逻辑像素，否则窗口会比屏幕大，右侧内容被裁掉。
    """
    # ↓ 非 Windows 返回常见默认值。
    if os.name != "nt":
        # ↓ 默认。
        return (1440, 900)
    # ↓ try 包裹：极少数环境下 API 不可用。
    try:
        # ↓ 读取系统 DPI（96 为 100% 缩放）。
        dpi = int(ctypes.windll.user32.GetDpiForSystem())
        # ↓ 计算缩放系数，至少为 1，避免异常值把尺寸放大。
        scale = max(1.0, dpi / 96.0)
        # ↓ 物理宽度。
        width = int(ctypes.windll.user32.GetSystemMetrics(0) / scale)
        # ↓ 物理高度。
        height = int(ctypes.windll.user32.GetSystemMetrics(1) / scale)
        # ↓ 合法值检查。
        if width > 320 and height > 240:
            # ↓ 返回逻辑尺寸。
            return (width, height)
    except Exception:
        # ↓ 忽略错误。
        pass
    # ↓ 回退。
    return (1440, 900)


def _run_desktop(port: int, enable_tray: bool = True) -> None:
    """启动桌面窗口，并在窗口关闭后保持后端存活。"""
    # ↓ 构造本机访问地址。
    url = f"http://127.0.0.1:{port}"
    # ↓ 启动托盘（可选）。
    tray = _make_tray(url) if enable_tray else None
    # ↓ 读取屏幕尺寸（逻辑像素）。
    screen_w, screen_h = _screen_size()
    # ↓ 计算窗口尺寸：最多 1200×800，同时为任务栏与标题栏留出边距。
    win_w = max(760, min(1200, screen_w - 120))
    # ↓ 高度。
    win_h = max(520, min(800, screen_h - 100))
    # ↓ 居中位置：避免默认偏移导致窗口右侧超出屏幕。
    win_x = max(0, (screen_w - win_w) // 2)
    # ↓ 垂直居中。
    win_y = max(0, (screen_h - win_h) // 2)
    # ↓ 最小尺寸不能超过实际窗口尺寸，否则部分系统会拒绝创建。
    min_w = min(820, win_w)
    # ↓ 最小高度。
    min_h = min(480, win_h)
    # ↓ 记录窗口是否成功创建。
    window_opened = False
    # ↓ 尝试 pywebview 原生窗口。
    try:
        import webview  # ↑ 延迟导入：--web 模式无需加载 WebView 依赖，启动更快。
        # ↓ 保存窗口对象，启动后调用 resize，确保在任何 DPI 缩放下都不会超出屏幕。
        window = webview.create_window(
            title=f"{meta.TITLE_EN}  ·  {meta.TITLE_ZH}",
            url=url,
            width=win_w,
            height=win_h,
            x=win_x,
            y=win_y,
            minimized=False,
            min_size=(min_w, min_h),
            text_select=True,
            confirm_close=False,
        )
        # ↓ 标记已创建。
        window_opened = True

        # ↓ 定义一个在 GUI 循环启动后执行的回调：把窗口调整到屏幕内的安全尺寸。
        def _maximize_window(win):
            # ↓ try 包裹：不同后端对 resize/maximize 的支持略有差异，失败不影响使用。
            try:
                # ↓ 在低分辨率或高 DPI 环境下强制设置尺寸，确保右侧内容不会被裁掉。
                win.resize(win_w, win_h)
                # ↓ 移动到居中位置。
                win.move(win_x, win_y)
                # ↓ 记录实际尺寸，便于排查不同后端的差异。
                logging.getLogger("main").info("Window resized to requested %sx%s at (%s,%s)", win_w, win_h, win_x,
                                               win_y)
            except Exception:
                # ↓ 忽略。
                pass

        # ↓ 阻塞运行窗口消息循环；关闭窗口后函数返回。
        webview.start(_maximize_window, window)
    except Exception:
        # ↓ WebView 依赖缺失或初始化失败：记录日志并用 Edge/浏览器兜底。
        logging.getLogger("main").exception("pywebview failed; falling back to Edge app window")
        # ↓ 兜底打开窗口。
        _open_app_window(url)
        # ↓ 标记兜底已打开。
        window_opened = True
    # ↓ 窗口关闭后不退出：按需求“关闭前端窗口后端不停”，继续运行直到托盘退出。
    logging.getLogger("main").info("Desktop window closed; backend keeps running. Tray=%s", bool(tray))
    # ↓ 如果没有托盘，用户没有可见入口，但仍保持后端运行（任务管理器可结束）。
    # ↓ 使用事件循环等待，避免主线程忙等。
    while True:
        # ↓ 每秒检查一次；休眠期间不消耗 CPU。
        time.sleep(1.0)


def main() -> int:
    """程序主入口：返回退出码。"""
    # ↓ 高分屏 DPI 感知要在创建任何窗口前设置。
    _set_dpi_aware()
    # ↓ 解析命令行参数。
    parser = argparse.ArgumentParser(description=f"{meta.TITLE_EN} / {meta.TITLE_ZH}")
    # ↓ --web：只启动服务，不打开桌面窗口或浏览器（网页版形态）。
    parser.add_argument("--web", action="store_true", help="Run web mode only; do not open a desktop window.")
    # ↓ --no-tray：不创建托盘图标。
    parser.add_argument("--no-tray", action="store_true", help="Disable the system tray icon.")
    # ↓ --port：临时覆盖端口（默认使用分配给本项目的唯一端口）。
    parser.add_argument("--port", type=int, default=meta.PORT, help="Override listening port.")
    # ↓ --debug：开发模式（目前仅打印更多日志）。
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    # ↓ 解析参数。
    args = parser.parse_args()
    # ↓ 确定实际端口并写回 meta，保证 /api/info 与前端展示一致。
    effective_port = int(args.port)
    # ↓ 同步修改模块级常量（单进程内有效）。
    meta.PORT = effective_port
    # ↓ 同步本机地址。
    config.LOCAL_URL = f"http://127.0.0.1:{effective_port}"
    # ↓ 记录运行模式，前端“系统信息”会显示。
    config.RUNTIME_MODE = "web" if args.web else "desktop"
    # ↓ 创建目录（数据、日志、上传、导出）。
    config.ensure_dirs()
    # ↓ 配置日志。
    logger = config.setup_logging()
    # ↓ 调试模式提升日志级别。
    if args.debug:
        # ↓ 设置根日志器级别。
        logging.getLogger().setLevel(logging.DEBUG)
    # ↓ 打印启动横幅（写入日志文件）。
    logger.info("=" * 68)
    logger.info("%s (%s) starting | mode=%s | port=%s", meta.APP_NAME, meta.TITLE_EN, config.RUNTIME_MODE,
                effective_port)
    logger.info("environment: %s", config.describe_environment())

    # ------------------------------ 单实例检测 ------------------------------
    # ↓ 如果端口已被监听，进一步判断是否为本应用。
    if _port_in_use(effective_port):
        # ↓ 是本应用：打开已有界面后退出，避免端口冲突。
        if _existing_instance(effective_port):
            # ↓ 记录日志。
            logger.info("Existing instance detected; opening its interface.")
            # ↓ 网页模式无需打开窗口，直接退出即可。
            if not args.web:
                # ↓ 打开已有实例界面。
                _open_app_window(config.LOCAL_URL)
            # ↓ 正常退出。
            return 0
        # ↓ 被其它程序占用：弹窗提示并退出。
        message = f"Port {effective_port} is already used by another program.\nPlease close it and try again."
        # ↓ 写日志。
        logger.error(message)
        # ↓ 弹窗。
        _message_box(meta.TITLE_EN, message, error=True)
        # ↓ 返回错误码。
        return 2

    # ------------------------------ 初始化数据 ------------------------------
    # ↓ 创建平台表与默认账号（幂等）。
    db.init_db()
    # ↓ 导入业务模块：放在建库之后，避免模块导入时误用数据库。
    from app import domain as domain_module
    # ↓ 如果业务模块提供了 seed 函数，则执行种子数据导入。
    if hasattr(domain_module, "seed"):
        # ↓ 使用独立连接执行种子逻辑；种子函数内部自行 commit。
        conn = db.connect()
        # ↓ 用 try/finally 保证连接关闭。
        try:
            # ↓ 调用业务种子函数；传入连接以便批量插入。
            domain_module.seed(conn)
            # ↓ 提交业务数据。
            conn.commit()
        except Exception:
            # ↓ 种子失败不阻止启动，但要记录完整堆栈（用户可清空数据后重试）。
            logger.exception("Domain seeding failed; continuing with existing data.")
        finally:
            # ↓ 关闭连接。
            conn.close()

    # ------------------------------ 启动服务 ------------------------------
    # ↓ 延迟导入 server，确保 Flask/waitress 相关依赖在初始化后才加载。
    from app.server import create_app
    # ↓ 延迟导入 waitress（生产级 WSGI 服务器，纯 Python，打包稳定）。
    from waitress import serve
    # ↓ 创建应用并注册业务蓝图。
    app = create_app(register_domain=getattr(domain_module, "register", None))

    # ↓ 定义后台服务函数。
    def _serve():
        # ↓ 记录日志。
        logger.info("Serving on http://%s:%s", config.BIND_HOST, effective_port)
        # ↓ threads=24：足够同时服务多用户与浏览器并发请求；channel_timeout 防止长连接占用。
        serve(app, host=config.BIND_HOST, port=effective_port, threads=24, channel_timeout=180)

    # ↓ 以守护线程启动，主线程留给窗口消息循环。
    server_thread = threading.Thread(target=_serve, name="waitress", daemon=True)
    # ↓ 启动线程。
    server_thread.start()
    # ↓ 等待服务就绪。
    if not _wait_ready(effective_port):
        # ↓ 启动失败提示。
        message = f"The backend failed to start on port {effective_port}. Please check data/logs/app.log."
        # ↓ 写日志。
        logger.error(message)
        # ↓ 弹窗。
        _message_box(meta.TITLE_EN, message, error=True)
        # ↓ 返回错误码。
        return 3
    # ↓ 记录本机与局域网地址（前端管理端也会显示）。
    logger.info("Local URL: http://127.0.0.1:%s", effective_port)
    logger.info("LAN URL:   http://<this-machine-ip>:%s", effective_port)

    # ------------------------------ 运行形态 ------------------------------
    # ↓ 网页模式：不打开任何窗口，阻塞等待服务运行。
    if args.web:
        # ↓ 打印提示（开发时可见）。
        print(f"[web mode] Listening on 0.0.0.0:{effective_port}. Open http://127.0.0.1:{effective_port} manually.")
        # ↓ 使用事件等待，直到进程被结束。
        try:
            while True:
                # ↓ 每小时输出一次心跳，便于确认进程存活。
                time.sleep(3600)
                logger.info("heartbeat: web mode still running")
        except KeyboardInterrupt:
            # ↓ Ctrl+C 正常退出。
            logger.info("KeyboardInterrupt received; shutting down.")
            return 0
    # ↓ 桌面模式：打开窗口 + 托盘。
    _run_desktop(effective_port, enable_tray=not args.no_tray)
    # ↓ 理论上不会到达这里（_run_desktop 内死循环）。
    return 0


# ↓ 只有直接运行 main.py 时才执行，被作为模块导入时不会启动服务。
if __name__ == "__main__":
    # ↓ 用 try 包裹，确保打包后无控制台时也能看到错误。
    try:
        # ↓ 调用主函数并以其返回值作为退出码。
        sys.exit(main())
    except SystemExit:
        # ↓ argparse 的正常退出（--help 等）直接透传。
        raise
    except Exception as exc:
        # ↓ 打印完整堆栈到日志（若日志尚未初始化则退化为标准错误）。
        try:
            logging.getLogger("main").exception("Fatal startup error")
        except Exception:
            # ↓ 日志系统不可用时至少写入临时文件。
            pass
        # ↓ 弹窗告知用户。
        _message_box("Fatal error", f"{exc}\n\nPlease check data/logs/app.log for details.", error=True)
        # ↓ 以非零码退出。
        sys.exit(1)
