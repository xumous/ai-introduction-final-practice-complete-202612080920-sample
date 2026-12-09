# -*- mode: python ; coding: utf-8 -*-
# ↑ PyInstaller 规范文件：声明如何把 Python 源码、前端资源、模型与图标打包成单文件 EXE。
"""
build.spec —— 单文件 EXE 的打包描述。

关键点：
1. datas 把 frontend / models / data_seed / App.ico 放进 EXE；运行时解压到 sys._MEIPASS；
2. hiddenimports 补齐 pywebview 的动态导入（它按平台在运行时 import 模块，静态分析发现不了）；
3. console=False 让后端不弹出黑色控制台窗口（符合“后端不跳控制台”）；
4. icon='App.ico' 设置 EXE 图标；
5. 只生成一个 EXE，不生成依赖目录（--onefile 语义）。
"""

import os  # ↑ 路径处理。
import sys  # ↑ 平台判断。

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules  # ↑ 自动收集依赖资源。

# ↓ 项目根目录（spec 文件所在目录）。
ROOT = os.path.abspath(os.getcwd())

# ↓ 收集 pywebview 的所有子模块：它会在运行时按平台动态导入 edgechromium/winforms 等模块。
hiddenimports = collect_submodules("webview")
# ↓ 托盘图标依赖 pystray 的 Windows 后端。
hiddenimports += ["pystray._win32"]
# ↓ Pillow 的 ImageDraw 在托盘图标生成时使用。
hiddenimports += ["PIL.Image", "PIL.ImageDraw"]
# ↓ pythonnet / clr 是 pywebview 在 Windows 上调用 WebView2 的桥梁。
hiddenimports += ["clr", "clr_loader", "pythonnet", "System", "System.Windows.Forms"]
# ↓ WebView2 的 .NET 封装库（若存在）。
hiddenimports += ["Microsoft.Web.WebView2.Core", "Microsoft.Web.WebView2.WinForms"]
# ↓ 业务模块通过字符串导入，显式声明避免被漏掉。
hiddenimports += ["app.domain"]
# ↓ Flask 与 Waitress 的部分子模块也是动态加载。
hiddenimports += ["flask", "waitress", "jinja2", "werkzeug"]

# ↓ 数据文件：源目录 → EXE 内目录。
datas = [
    (os.path.join(ROOT, "frontend"), "frontend"),      # 前端页面、CSS、JS、字体
    (os.path.join(ROOT, "models"), "models"),          # 训练好的模型权重
    (os.path.join(ROOT, "data_seed"), "data_seed"),    # 演示数据与语料
    (os.path.join(ROOT, "App.ico"), "."),              # 应用图标（托盘与 favicon 使用）
]
# ↓ 补充 pywebview 自带的数据文件（例如 JS 桥接脚本）。
datas += collect_data_files("webview")

# ↓ 动态库：pythonnet、clr_loader 等需要把 DLL 一起打包。
binaries = collect_dynamic_libs("webview")
# ↓ 收集 clr_loader 的本地库（不同版本可能为空，不会报错）。
binaries += collect_dynamic_libs("clr_loader")

# ↓ 分析入口脚本。
a = Analysis(
    ["main.py"],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter.test", "test", "unittest", "pydoc_data", "PyQt5", "PyQt6", "PySide2", "PySide6", "matplotlib", "scipy", "pandas"],
    noarchive=False,
)

# ↓ 生成 PYZ 归档（Python 字节码）。
pyz = PYZ(a.pure)

# ↓ 生成单文件 EXE。
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="HangzhouPlanner",   # ← 脚手架替换为项目可执行文件名
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,           # 不剥离符号，便于排查崩溃。
    upx=False,             # 不使用 UPX 压缩：降低被杀毒软件误报的概率。
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,         # 不显示控制台窗口。
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "App.ico"),  # EXE 图标。
)
