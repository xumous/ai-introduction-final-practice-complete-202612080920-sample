# -*- coding: utf-8 -*-
"""
rebuild_all.py —— 把最新的平台文件同步到 30 个项目并重建单文件 EXE。

背景：最终修复了高 DPI 下的窗口尺寸与登录页布局，需要统一重建，保证每个 EXE 行为一致。
并行度 3：本机只有 2 个物理核心，3 个进程可以重叠 PyInstaller 的分析与磁盘 IO。
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "projects")
TEMPLATE = os.path.join(ROOT, "tools", "template")
PYTHON = r"C:\Users\Happy\py312\python.exe"
LOGS = os.path.join(ROOT, "tools", "build_logs")


def sync_platform(folder: str, info: dict) -> None:
    """把最新的 main.py 与 ui.css 复制到项目。"""
    # ↓ 项目路径。
    path = os.path.join(PROJECTS, folder)
    # ↓ 主入口。
    shutil.copyfile(os.path.join(TEMPLATE, "main.py"), os.path.join(path, "main.py"))
    # ↓ 设计系统样式。
    shutil.copyfile(os.path.join(TEMPLATE, "frontend", "assets", "ui.css"),
                    os.path.join(path, "frontend", "assets", "ui.css"))


def build_one(folder: str) -> dict:
    """构建一个项目，返回结果字典。"""
    # ↓ 路径。
    path = os.path.join(PROJECTS, folder)
    # ↓ 读取元数据。
    with open(os.path.join(path, "PROJECT_INFO.json"), "r", encoding="utf-8") as fh:
        info = json.load(fh)
    # ↓ 同步平台文件。
    sync_platform(folder, info)
    # ↓ 日志文件。
    log_path = os.path.join(LOGS, folder + ".log")
    # ↓ 开始时间。
    started = time.time()
    # ↓ 调用 PyInstaller。
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.run(
            [PYTHON, "-m", "PyInstaller", "--clean", "--noconfirm", "build.spec"],
            cwd=path,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    # ↓ 结果。
    ok = proc.returncode == 0
    # ↓ 产物路径。
    dist_exe = os.path.join(path, "dist", info["app_name"] + ".exe")
    root_exe = os.path.join(path, info["app_name"] + ".exe")
    # ↓ 成功则复制。
    if ok and os.path.isfile(dist_exe):
        # ↓ 等待可能的文件锁释放。
        time.sleep(0.5)
        shutil.copyfile(dist_exe, root_exe)
    else:
        ok = False
    # ↓ 清理中间目录。
    for name in ("build", "dist"):
        shutil.rmtree(os.path.join(path, name), ignore_errors=True)
    # ↓ 返回。
    return {
        "folder": folder,
        "ok": ok,
        "seconds": round(time.time() - started, 1),
        "size_mb": round(os.path.getsize(root_exe) / 1024 / 1024, 1) if os.path.isfile(root_exe) else 0,
        "log": log_path,
    }


def main() -> int:
    """并行构建所有项目。"""
    # ↓ 日志目录。
    os.makedirs(LOGS, exist_ok=True)
    # ↓ 项目列表。
    folders = sorted(d for d in os.listdir(PROJECTS) if os.path.isdir(os.path.join(PROJECTS, d)))
    # ↓ 结果。
    results = []
    # ↓ 并行执行。
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        # ↓ 提交任务。
        futures = {pool.submit(build_one, folder): folder for folder in folders}
        # ↓ 逐个收集。
        for future in concurrent.futures.as_completed(futures):
            # ↓ 项目名。
            folder = futures[future]
            # ↓ 捕获异常。
            try:
                result = future.result()
            except Exception as exc:
                result = {"folder": folder, "ok": False, "error": str(exc)}
            # ↓ 输出。
            print(("OK " if result.get("ok") else "FAIL ") + json.dumps(result, ensure_ascii=False), flush=True)
            results.append(result)
    # ↓ 汇总。
    summary = {"total": len(results), "passed": sum(1 for r in results if r.get("ok")),
               "failed": [r["folder"] for r in results if not r.get("ok")]}
    # ↓ 写报告。
    with open(os.path.join(ROOT, "build_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"summary": summary, "results": sorted(results, key=lambda x: x["folder"])}, fh, ensure_ascii=False,
                  indent=2)
    # ↓ 打印。
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    # ↓ 返回。
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
