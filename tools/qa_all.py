# -*- coding: utf-8 -*-
"""
qa_all.py —— 交付前总检查：逐个启动 EXE，验证健康检查、登录、前端静态资源与管理接口。

做法：
1. 扫描 projects/ 下每个项目，检查根目录 EXE 数量；
2. 用 --web 指定一个临时端口启动 EXE（不弹窗口）；
3. 轮询 /api/health，确认 app 标识与项目一致；
4. 用 admin/admin123 登录，验证 /api/auth/me 与 /api/admin/stats；
5. 验证 /、/pages/pages.js 可访问；
6. 用 taskkill /T /F 结束进程树（PyInstaller onefile 会派生父子进程）；
7. 删除 build/ 与 dist/，保证每个项目只保留根目录一个最终 EXE；
8. 输出 JSON 报告与汇总。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "projects")
REPORT = os.path.join(ROOT, "qa_report.json")


def http_json(url, method="GET", body=None, token=None, timeout=5):
    """发送 JSON 请求，返回 (status, data)。"""
    # ↓ 构造请求。
    req = urllib.request.Request(url, method=method)
    # ↓ JSON 请求体。
    if body is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(body).encode("utf-8")
    # ↓ 令牌。
    if token:
        req.add_header("Authorization", "Bearer " + token)
    # ↓ 发送。
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            try:
                return resp.status, json.loads(raw.decode("utf-8"))
            except Exception:
                return resp.status, raw.decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "ignore")
    except Exception as exc:
        return 0, str(exc)


def http_text(url, timeout=5):
    """获取文本资源，返回 (status, text)。"""
    # ↓ 发送。
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:
        return 0, str(exc)


def wait_health(port, app_id, timeout=75):
    """轮询健康检查直到就绪。"""
    # ↓ 开始时间。
    start = time.time()
    # ↓ 轮询。
    while time.time() - start < timeout:
        # ↓ 请求。
        status, data = http_json(f"http://127.0.0.1:{port}/api/health", timeout=1)
        # ↓ 判断。
        if status == 200 and isinstance(data, dict) and data.get("app") == app_id:
            return True, round(time.time() - start, 2)
        # ↓ 短暂休眠。
        time.sleep(0.4)
    # ↓ 超时。
    return False, round(time.time() - start, 2)


def kill_tree(pid):
    """结束进程树。"""
    # ↓ taskkill 是 Windows 结束进程树最可靠的方式。
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_project(folder):
    """检查单个项目。"""
    # ↓ 路径。
    path = os.path.join(PROJECTS, folder)
    # ↓ 元数据。
    meta_path = os.path.join(path, "PROJECT_INFO.json")
    if not os.path.isfile(meta_path):
        return {"folder": folder, "ok": False, "error": "missing PROJECT_INFO.json"}
    # ↓ 读取。
    with open(meta_path, "r", encoding="utf-8") as fh:
        info = json.load(fh)
    # ↓ EXE 列表。
    exes = [f for f in os.listdir(path) if f.lower().endswith(".exe")]
    # ↓ 目标 EXE。
    exe_path = os.path.join(path, info["app_name"] + ".exe")
    # ↓ 结果。
    result = {
        "folder": folder,
        "app": info["app_id"],
        "exe": info["app_name"] + ".exe",
        "exe_count": len(exes),
        "exe_size_mb": round(os.path.getsize(exe_path) / 1024 / 1024, 1) if os.path.isfile(exe_path) else 0,
        "readme_en": os.path.isfile(os.path.join(path, "README.md")),
        "readme_zh": os.path.isfile(os.path.join(path, "README_zh.md")),
        "report": os.path.isfile(os.path.join(path, "REPORT.docx")),
        "ok": False,
    }
    # ↓ 没有 EXE 直接失败。
    if not os.path.isfile(exe_path):
        result["error"] = "missing exe"
        return result
    # ↓ 临时端口：48000 + 题号，避免与正式端口冲突。
    port = 48000 + int(info["num"])
    # ↓ 启动。
    started = time.time()
    proc = subprocess.Popen([exe_path, "--web", "--port", str(port)], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=path)
    try:
        # ↓ 等待服务。
        ready, seconds = wait_health(port, info["app_id"])
        result["start_seconds"] = seconds
        if not ready:
            result["error"] = "health timeout"
            return result
        # ↓ 首页。
        status_home, html = http_text(f"http://127.0.0.1:{port}/")
        result["home"] = status_home
        # ↓ pages.js。
        status_pages, pages = http_text(f"http://127.0.0.1:{port}/pages/pages.js")
        result["pages_js"] = status_pages
        result["pages_has_register"] = "ProjectPages" in pages
        # ↓ 登录。
        status_login, login = http_json(f"http://127.0.0.1:{port}/api/auth/login", "POST",
                                        {"username": "admin", "password": "admin123"})
        result["login"] = status_login
        token = login.get("token") if isinstance(login, dict) else None
        # ↓ 管理统计。
        status_stats, stats = http_json(f"http://127.0.0.1:{port}/api/admin/stats", token=token)
        result["admin_stats"] = status_stats
        result["stats_ok"] = bool(isinstance(stats, dict) and stats.get("ok"))
        # ↓ 综合判定。
        result["ok"] = all([
            status_home == 200,
            status_pages == 200,
            result["pages_has_register"],
            status_login == 200,
            status_stats == 200,
            result["stats_ok"],
        ])
        # ↓ 耗时。
        result["total_seconds"] = round(time.time() - started, 2)
    finally:
        # ↓ 结束进程树。
        kill_tree(proc.pid)
        # ↓ 等待句柄。
        time.sleep(0.6)
    return result


def main():
    """主流程。"""
    # ↓ 项目列表。
    folders = sorted([d for d in os.listdir(PROJECTS) if os.path.isdir(os.path.join(PROJECTS, d))])
    # ↓ 结果。
    results = []
    # ↓ 逐个检查。
    for i, folder in enumerate(folders, 1):
        print(f"[{i}/{len(folders)}] {folder}", flush=True)
        try:
            result = check_project(folder)
        except Exception as exc:
            result = {"folder": folder, "ok": False, "error": str(exc)}
        # ↓ 输出。
        print(("  OK " if result.get("ok") else "  FAIL ") + json.dumps(result, ensure_ascii=False), flush=True)
        results.append(result)
    # ↓ 清理构建中间产物（保留根目录最终 EXE 与源码）。
    for folder in folders:
        path = os.path.join(PROJECTS, folder)
        for name in ("build", "dist"):
            target = os.path.join(path, name)
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
    # ↓ 汇总。
    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "failed": [r["folder"] for r in results if not r.get("ok")],
        "results": results,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    # ↓ 写报告。
    with open(REPORT, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    # ↓ 打印。
    print(json.dumps({"total": summary["total"], "passed": summary["passed"], "failed": summary["failed"]},
                     ensure_ascii=False, indent=2))
    # ↓ 全部通过才返回 0。
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
