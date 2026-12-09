# -*- coding: utf-8 -*-
"""new_project.py —— 批量脚手架：为第 02~30 个项目生成统一骨架。

用法示例：
    python _shared/new_project.py --dir 02_paper_reader --id ai101_02_paper_reader ^
        --name-en "Paper Reading Assistant" --name-zh "学术论文阅读助手" ^
        --exe PaperReader --port 17832 --accent "#7c5cff" --accent2 "#ff7ab6" ^
        --tagline-en "..." --tagline-zh "..."

生成内容：
- 复制 core/（共用后端）、web/base.css、web/ui.js、web/vue.global.prod.js、App.ico；
- app.py（含 META 与演示账号初始化）；
- requirements.txt、build.ps1（已带正确的 EXE 名称与图标参数）；
- web/index.html、domain/__init__.py、web/style.css 占位。

业务文件 domain/engine.py 与 web/app.js 由各项目单独编写，避免模板限制功能设计。
"""

import argparse  # 命令行参数解析
import os  # 路径操作
import shutil  # 递归复制
import sys  # 退出码

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 仓库根目录（_shared 的上一级）
SHARED = os.path.join(ROOT, "_shared")  # 共享资源目录

APP_TEMPLATE = '''# -*- coding: utf-8 -*-
"""app.py —— {name_en} 的启动入口。

职责：定义元信息 → 首次运行创建演示账号 → 组装 Flask → 交给 launcher 启动。
"""

import os                                                                       # 路径拼接
import sys                                                                      # 命令行参数与模块路径

BASE_DIR = os.path.dirname(os.path.abspath(__file__))                            # 项目根目录
if BASE_DIR not in sys.path:                                                     # 保证源码运行时可导入 core
    sys.path.insert(0, BASE_DIR)                                                 # 插入搜索路径

from core.store import Store, StoreError                                         # 数据仓库
from core.server import create_app                                              # Flask 工厂
from core.launcher import data_dir, run, setup_logging                          # 启动器
from domain.engine import bp                                                    # 业务蓝图

META = {{                                                                         # 项目元信息
    "app_id": "{app_id}",                                                        # 应用唯一 id
    "name_en": "{name_en}",                                                      # 英文名
    "name_zh": "{name_zh}",                                                      # 中文名
    "tagline_en": "{tagline_en}",                                                # 英文标语
    "tagline_zh": "{tagline_zh}",                                                # 中文标语
    "accent": "{accent}",                                                        # 主强调色
    "accent2": "{accent2}",                                                      # 辅助色
    "port": {port},                                                              # 网页版端口
    "version": "1.0.0",                                                          # 版本
    "methods": [                                                                 # AI 方法清单（请按项目实际修改）
        {{"en": "Method one", "zh": "方法一"}},                                    # 示例
        {{"en": "Method two", "zh": "方法二"}},                                    # 示例
    ],
}}


def ensure_seed_users(store, logger):                                            # 创建演示账号
    """首次运行创建 admin / student，已存在则跳过。"""
    seeds = [                                                                    # 账号列表
        ("admin", "Admin@2026", "admin", "Administrator"),                       # 管理员
        ("student", "Student@2026", "user", "Demo Student"),                     # 普通用户
    ]
    for username, password, role, display in seeds:                              # 逐个创建
        try:                                                                     # 捕获重复
            store.create_user(username, password, role=role, display_name=display)  # 创建
            logger.info("seeded account: %s", username)                          # 记录
        except StoreError:                                                       # 已存在
            pass                                                                 # 跳过


def main():                                                                      # 入口
    """组装并启动。"""
    directory = data_dir(META["app_id"])                                         # 数据目录
    logger = setup_logging(directory)                                            # 日志
    store = Store(os.path.join(directory, "app.db"))                             # 数据库
    ensure_seed_users(store, logger)                                             # 演示账号
    app = create_app(META, store, bp)                                            # Flask
    open_window = "--web" not in sys.argv                                        # 默认桌面窗口
    logger.info("launching %s on %d", META["name_en"], META["port"])             # 日志
    run(META, app, open_window=open_window)                                      # 启动


if __name__ == "__main__":                                                       # 直接运行
    main()                                                                       # 调用
'''

BUILD_TEMPLATE = '''# build.ps1 —— 构建单文件 EXE（图标 App.ico，内嵌前端与 Python 运行时）。
# 用法：powershell -ExecutionPolicy Bypass -File .\\build.ps1

$ErrorActionPreference = "Continue"                                               # 原生程序 stderr 不视为终止错误
$root = Split-Path -Parent $MyInvocation.MyCommand.Path                           # 项目根
Set-Location $root                                                                # 切换目录

if (-not (Test-Path ".venv")) {{                                                  # 创建虚拟环境
    Write-Host "[1/4] creating virtual environment..."
    python -m venv .venv                                                          # 标准 venv
    if ($LASTEXITCODE -ne 0) {{ throw "venv creation failed" }}                   # 失败终止
}}

$python = Join-Path $root ".venv\\Scripts\\python.exe"                            # venv 解释器
Write-Host "[2/4] installing dependencies..."
& $python -m pip install --quiet --upgrade pip                                    # 升级 pip
& $python -m pip install --quiet -r requirements.txt "pyinstaller==6.19.0"        # 安装依赖
if ($LASTEXITCODE -ne 0) {{ throw "dependency installation failed" }}             # 失败终止

Write-Host "[3/4] cleaning previous build..."
if (Test-Path "build") {{ Remove-Item "build" -Recurse -Force }}                  # 清理中间产物
if (Test-Path "dist") {{ Remove-Item "dist" -Recurse -Force }}                    # 清理旧 EXE

Write-Host "[4/4] packaging single-file executable..."
# 单行传参，避免 Windows PowerShell 5.1 对多行参数的解析差异。
& $python -m PyInstaller --noconfirm --clean --onefile --noconsole --icon "App.ico" --name "{exe}" --add-data "web;web" --add-data "App.ico;." --distpath "dist" --workpath "build" "app.py"
if ($LASTEXITCODE -ne 0) {{ throw "PyInstaller failed with exit code $LASTEXITCODE" }}  # 打包失败

if (-not (Test-Path "dist\\{exe}.exe")) {{                                         # 产物校验
    throw "build failed: dist\\{exe}.exe not found"                               # 明确报错
}}
$size = [math]::Round((Get-Item "dist\\{exe}.exe").Length / 1MB, 1)                # 体积
Write-Host "Done: dist\\{exe}.exe ($size MB)"                                     # 输出
'''

INDEX_TEMPLATE = '''<!DOCTYPE html>
<!-- index.html —— {name_en} 单页应用入口。所有资源本地化，离线可用。 -->
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <!-- 移动端适配 -->
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <!-- 页面标题（app.js 会再次更新） -->
  <title>{name_en}</title>
  <!-- 站点图标 -->
  <link rel="icon" href="/favicon.ico" />
  <!-- 共用设计系统 -->
  <link rel="stylesheet" href="/static/base.css" />
  <!-- 项目专属样式 -->
  <link rel="stylesheet" href="/static/style.css" />
</head>
<body>
  <!-- Vue 挂载点 -->
  <div id="app">
    <!-- 首屏占位 -->
    <div style="min-height:100vh;display:grid;place-items:center;color:#8fa1ba;font-family:Segoe UI,sans-serif">Loading…</div>
  </div>
  <!-- Vue 3 生产版（本地） -->
  <script src="/static/vue.global.prod.js"></script>
  <!-- 共用工具库 -->
  <script src="/static/ui.js"></script>
  <!-- 项目逻辑 -->
  <script src="/static/app.js"></script>
</body>
</html>
'''


def copy_shared(target):  # 复制共享资源
    """复制 core、前端基础资源与图标，忽略 __pycache__。"""
    shutil.copytree(os.path.join(SHARED, "core"), os.path.join(target, "core"),  # 递归复制 core
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))  # 忽略字节码
    web = os.path.join(target, "web")  # 目标 web 目录
    for name in ("base.css", "ui.js", "vue.global.prod.js"):  # 三个共享前端文件
        shutil.copy2(os.path.join(SHARED, "web", name), os.path.join(web, name))  # 复制
    shutil.copy2(os.path.join(ROOT, "App.ico"), os.path.join(target, "App.ico"))  # 图标


def main():  # 生成入口
    """解析参数并生成项目骨架。"""
    parser = argparse.ArgumentParser()  # 参数解析器
    parser.add_argument("--dir", required=True)  # 项目目录名
    parser.add_argument("--id", required=True)  # 应用 id
    parser.add_argument("--name-en", required=True)  # 英文名
    parser.add_argument("--name-zh", required=True)  # 中文名
    parser.add_argument("--exe", required=True)  # EXE 名称
    parser.add_argument("--port", required=True, type=int)  # 端口
    parser.add_argument("--accent", default="#4f7cff")  # 主色
    parser.add_argument("--accent2", default="#22d3a6")  # 辅色
    parser.add_argument("--tagline-en", default="")  # 英文标语
    parser.add_argument("--tagline-zh", default="")  # 中文标语
    args = parser.parse_args()  # 解析

    target = os.path.join(ROOT, args.dir)  # 绝对路径
    if os.path.exists(target):  # 防止覆盖已有项目
        print("target already exists:", target)  # 提示
        sys.exit(2)  # 退出
    os.makedirs(os.path.join(target, "domain"))  # 创建业务目录
    os.makedirs(os.path.join(target, "web"))  # 创建前端目录
    os.makedirs(os.path.join(target, "dist"))  # 创建输出目录
    copy_shared(target)  # 复制共享资源

    with open(os.path.join(target, "app.py"), "w", encoding="utf-8") as fh:  # 写 app.py
        fh.write(APP_TEMPLATE.format(  # 填充模板
            app_id=args.id, name_en=args.name_en, name_zh=args.name_zh,  # 基本信息
            tagline_en=args.tagline_en, tagline_zh=args.tagline_zh,  # 标语
            accent=args.accent, accent2=args.accent2, port=args.port,  # 颜色与端口
        ))
    with open(os.path.join(target, "build.ps1"), "w",
              encoding="utf-8-sig") as fh:  # 写构建脚本（带 BOM，Windows PowerShell 5.1 才能正确解析中文注释）
        fh.write(BUILD_TEMPLATE.format(exe=args.exe))  # 填充 EXE 名称
    with open(os.path.join(target, "web", "index.html"), "w", encoding="utf-8") as fh:  # 写入口页
        fh.write(INDEX_TEMPLATE.format(name_en=args.name_en))  # 填充标题
    with open(os.path.join(target, "requirements.txt"), "w", encoding="utf-8") as fh:  # 依赖文件
        fh.write("# Runtime dependency; everything else is Python standard library.\nFlask==3.1.3\n")  # 仅 Flask
    with open(os.path.join(target, "domain", "__init__.py"), "w", encoding="utf-8") as fh:  # 包标记
        fh.write('# -*- coding: utf-8 -*-\n"""domain package: project-specific business logic."""\n')
    with open(os.path.join(target, "web", "style.css"), "w", encoding="utf-8") as fh:  # 样式占位
        fh.write("/* style.css — project-specific styles. Fill in during implementation. */\n")
    print("scaffolded:", target)  # 输出结果


if __name__ == "__main__":  # 脚本入口
    main()  # 执行
