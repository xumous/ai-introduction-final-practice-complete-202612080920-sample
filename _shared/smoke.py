# -*- coding: utf-8 -*-
"""smoke.py —— 通用接口冒烟测试（开发期使用，不参与打包）。

用法：python smoke.py <port> [project]
它会 登录 → 校验 meta/health → 检查管理员接口 → 调用项目专属接口（按 project 分支）。
任何断言失败都会以非零退出码结束，方便批量验证 30 个项目。
"""

import json  # 解析响应
import sys  # 读取命令行参数
import urllib.request  # 标准库 HTTP 客户端
import urllib.error  # 错误类型


def call(port, path, method="GET", body=None, token=None):  # 通用请求函数
    """返回 (状态码, 解析后的 JSON 或文本)。"""
    url = "http://127.0.0.1:%d%s" % (port, path)  # 拼接地址
    data = json.dumps(body).encode("utf-8") if body is not None else None  # 序列化请求体
    req = urllib.request.Request(url, data=data, method=method)  # 构造请求
    req.add_header("Content-Type", "application/json")  # JSON 头
    if token:  # 附带令牌
        req.add_header("Authorization", "Bearer " + token)  # Bearer
    try:  # 发送
        with urllib.request.urlopen(req, timeout=15) as resp:  # 打开
            raw = resp.read().decode("utf-8", "replace")  # 读取
            try:  # 尝试 JSON
                return resp.status, json.loads(raw)  # 返回
            except Exception:  # 非 JSON
                return resp.status, raw  # 原文
    except urllib.error.HTTPError as exc:  # HTTP 错误
        return exc.code, exc.read().decode("utf-8", "replace")  # 返回错误体
    except Exception as exc:  # 网络错误
        return 0, str(exc)  # 返回 0


def main():  # 测试入口
    """执行测试流程。"""
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 17831  # 端口
    project = sys.argv[2] if len(sys.argv) > 2 else ""  # 项目标识
    failures = []  # 失败列表
    code, health = call(port, "/api/health")  # 健康检查
    print("health", code, health)  # 输出
    if code != 200:  # 必须有响应
        failures.append("health")  # 记录失败
    code, meta = call(port, "/api/meta")  # 元信息
    print("meta", code, (meta.get("data") or {}).get("name_en") if isinstance(meta, dict) else meta)  # 输出
    if code != 200:  # 校验
        failures.append("meta")  # 记录
    code, login = call(port, "/api/auth/login", "POST", {"username": "admin", "password": "Admin@2026"})  # 登录
    token = (login.get("data") or {}).get("token") if isinstance(login, dict) else None  # 取令牌
    print("login", code, "token" if token else login)  # 输出
    if not token:  # 必须登录成功
        failures.append("login")  # 记录
        print("FAIL", failures)  # 汇总
        sys.exit(1)  # 退出
    code, users = call(port, "/api/admin/users", token=token)  # 用户列表
    print("admin users", code,
          len((users.get("data") or {}).get("users", [])) if isinstance(users, dict) else "-")  # 输出
    if code != 200:  # 校验
        failures.append("admin_users")  # 记录
    code, stats = call(port, "/api/admin/stats", token=token)  # 统计
    print("admin stats", code)
    if code != 200:  # 校验
        failures.append("admin_stats")  # 记录
    code, audit = call(port, "/api/admin/audit?limit=5", token=token)  # 审计
    print("admin audit", code)
    if code != 200:  # 校验
        failures.append("admin_audit")  # 记录

    if project in ("01", "code_tutor"):  # 项目 01 专属测试
        sample_code = "def f(xs):\n    for i in range(len(xs) + 1):\n        print(xs[i])\n"  # 有越界的代码
        sample_log = 'Traceback (most recent call last):\n  File "main.py", line 3, in <module>\nIndexError: list index out of range\n'  # 日志
        code, rep = call(port, "/api/engine/analyze", "POST", {"code": sample_code, "error_log": sample_log},
                         token)  # 分析
        data = (rep.get("data") or {}) if isinstance(rep, dict) else {}  # 取数据
        print("analyze", code, data.get("summary_en"), "hints", len(data.get("hints", [])))  # 输出
        if code != 200 or not data.get("diagnoses"):  # 校验
            failures.append("analyze")  # 记录
        code, chat = call(port, "/api/engine/chat", "POST",
                          {"message": "why does this fail?", "code": sample_code, "error_log": sample_log,
                           "lang": "en"}, token)  # 对话
        print("chat", code, ((chat.get("data") or {}).get("intent") if isinstance(chat, dict) else "-"))  # 输出
        if code != 200:  # 校验
            failures.append("chat")  # 记录
        code, ex = call(port, "/api/engine/exercises?concept=indexing&difficulty=mixed", token=token)  # 练习
        items = ((ex.get("data") or {}).get("exercises") or []) if isinstance(ex, dict) else []  # 取题目
        print("exercises", code, len(items))  # 输出
        if code != 200 or not items:  # 校验
            failures.append("exercises")  # 记录
        else:  # 判题
            answer = items[0].get("answer")  # 正确答案
            code, chk = call(port, "/api/engine/exercises/check", "POST",
                             {"concept": "indexing", "exercise": items[0], "answer": answer}, token)  # 提交
            print("check", code, ((chk.get("data") or {}).get("correct") if isinstance(chk, dict) else "-"))  # 输出
            if code != 200:  # 校验
                failures.append("exercise_check")  # 记录
        code, prog = call(port, "/api/engine/progress", token=token)  # 进度
        print("progress", code,
              len((prog.get("data") or {}).get("progress", {})) if isinstance(prog, dict) else "-")  # 输出
        if code != 200:  # 校验
            failures.append("progress")  # 记录

    code, page = call(port, "/")  # 首页
    print("index", code, (page[:60] if isinstance(page, str) else "json"))  # 输出
    if code != 200:  # 校验
        failures.append("index")  # 记录

    if failures:  # 有失败
        print("FAIL:", ", ".join(failures))  # 输出
        sys.exit(1)  # 非零退出
    print("ALL OK")  # 全通过


if __name__ == "__main__":  # 脚本入口
    main()  # 执行
