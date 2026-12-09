# -*- coding: utf-8 -*-
"""
scaffold.py —— 根据 project_specs.py 生成 30 个独立项目目录。

用法：
    C:\\Users\\Happy\\py312\\python.exe tools\\scaffold.py            # 生成全部（已存在则跳过）
    C:\\Users\\Happy\\py312\\python.exe tools\\scaffold.py --only 1   # 只生成第 1 个项目
    C:\\Users\\Happy\\py312\\python.exe tools\\scaffold.py --force    # 覆盖已存在目录（谨慎）

生成内容：
- 复制 tools/template 到 projects/<folder>
- 替换 meta.py、build.spec、build.ps1 中的占位符
- 复制根目录 App.ico
- 生成 README.md / README_zh.md / REPORT.docx
- 写入 PROJECT_INFO.json，方便后续智能体读取项目元数据
"""
from __future__ import annotations

import argparse  # ↑ 命令行参数。
import json  # ↑ 写 PROJECT_INFO.json。
import os  # ↑ 路径。
import shutil  # ↑ 目录复制。
import sys  # ↑ 退出码。

# ↓ 保证能 import 同目录的模块。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from project_specs import PROJECTS  # noqa: E402  ↑ 30 个项目元数据。
import docs  # noqa: E402  ↑ 文档生成器。

# ↓ 仓库根目录（tools 的上一级）。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 模板目录。
TEMPLATE = os.path.join(ROOT, "tools", "template")
# ↓ 项目输出目录。
OUTPUT = os.path.join(ROOT, "projects")


def darken(hex_color: str, factor: float = 0.82) -> str:
    """把十六进制颜色按比例压暗，得到 hover 颜色。"""
    # ↓ 去掉 #。
    h = hex_color.lstrip("#")
    # ↓ 解析三通道。
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    # ↓ 压暗并返回大写十六进制。
    return "#%02X%02X%02X" % (int(r * factor), int(g * factor), int(b * factor))


def replace_placeholders(path: str, mapping: dict) -> None:
    """读取文件、替换占位符、写回。"""
    # ↓ 读取 UTF-8。
    with open(path, "r", encoding="utf-8") as fh:
        content = fh.read()
    # ↓ 逐个替换。
    for key, value in mapping.items():
        content = content.replace(key, str(value))
    # ↓ 写回。
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def scaffold_one(p: dict, force: bool = False) -> bool:
    """生成单个项目；返回是否执行了生成。"""
    # ↓ 目标目录。
    dest = os.path.join(OUTPUT, p["folder"])
    # ↓ 已存在且不强制覆盖则跳过。
    if os.path.exists(dest) and not force:
        print(f"[skip] {p['folder']} already exists")
        return False
    # ↓ 强制覆盖时先删除旧目录。
    if os.path.exists(dest):
        shutil.rmtree(dest)
    # ↓ 复制模板。
    shutil.copytree(TEMPLATE, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "_npmtmp"))
    # ↓ 占位符映射。
    mapping = {
        "__APP_ID__": p["app_id"],
        "__APP_NAME__": p["app_name"],
        "__TITLE_EN__": p["title_en"],
        "__TITLE_ZH__": p["title_zh"],
        "__TAGLINE_EN__": p["tagline_en"],
        "__TAGLINE_ZH__": p["tagline_zh"],
        "__PORT__": p["port"],
        "__ACCENT__": p["accent"],
        "__ACCENT_DEEP__": darken(p["accent"]),
        "__BRAND_MARK__": p["brand"],
        "__DEFAULT_VIEW__": p["default_view"],
        "__DOMAIN__": p["domain"],
    }
    # ↓ 替换 meta.py。
    replace_placeholders(os.path.join(dest, "app", "meta.py"), mapping)
    # ↓ 替换打包文件。
    replace_placeholders(os.path.join(dest, "build.spec"), mapping)
    # ↓ 替换构建脚本。
    replace_placeholders(os.path.join(dest, "build.ps1"), mapping)
    # ↓ 复制图标。
    shutil.copyfile(os.path.join(ROOT, "App.ico"), os.path.join(dest, "App.ico"))
    # ↓ 确保模型与种子目录存在。
    for name in ("models", "data_seed"):
        os.makedirs(os.path.join(dest, name), exist_ok=True)
    # ↓ 写项目元数据，供智能体与后续脚本读取。
    with open(os.path.join(dest, "PROJECT_INFO.json"), "w", encoding="utf-8") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=2)
    # ↓ 生成文档。
    docs.write_readme(p, dest)
    # ↓ 生成报告。
    if not docs.write_report(p, dest):
        print("[warn] python-docx missing; REPORT.docx not generated")
    # ↓ 完成提示。
    print(f"[ok] {p['folder']} -> port {p['port']}")
    return True


def main() -> int:
    """命令行入口。"""
    # ↓ 参数解析。
    parser = argparse.ArgumentParser()
    # ↓ 只生成某一道题。
    parser.add_argument("--only", type=int, default=0, help="Only scaffold the given project number.")
    # ↓ 覆盖已有目录。
    parser.add_argument("--force", action="store_true", help="Overwrite existing project folders.")
    # ↓ 解析。
    args = parser.parse_args()
    # ↓ 确保输出目录存在。
    os.makedirs(OUTPUT, exist_ok=True)
    # ↓ 选择项目。
    items = [p for p in PROJECTS if (args.only == 0 or p["num"] == args.only)]
    # ↓ 空选择提示。
    if not items:
        print("No project matched.")
        return 1
    # ↓ 逐个生成。
    for p in items:
        scaffold_one(p, force=args.force)
    # ↓ 成功。
    return 0


if __name__ == "__main__":
    sys.exit(main())
