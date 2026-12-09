# -*- coding: utf-8 -*-
"""app.py —— 项目 01《代码导师智能体》的启动入口。

职责非常薄：
1. 定义项目元信息（名称、端口、主题色、AI 方法清单）；
2. 首次运行时创建数据库与演示账号；
3. 组装 Flask 应用并交给 launcher 启动（桌面窗口 + 网页服务同时可用）。

这样设计的好处：30 个项目共用完全相同的启动流程，只有 domain/engine.py 与 web/ 不同，
便于批量维护与统一升级。
"""

# 标准库
import os  # 路径拼接
import sys  # 命令行参数与模块搜索路径

# 把项目根目录加入 sys.path：源码直接 `python app.py` 时也能 import core / domain。
BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # 当前文件所在目录
if BASE_DIR not in sys.path:  # 避免重复插入
    sys.path.insert(0, BASE_DIR)  # 插入到最前面

# 项目内部模块
from core.store import Store, StoreError, now_text  # 数据仓库与时间工具
from core.server import create_app  # Flask 应用工厂
from core.launcher import data_dir, run, setup_logging  # 启动器
from domain.engine import bp  # 项目业务蓝图

# 本项目元信息：前端会通过 /api/meta 拉取并展示。
META = {  # 字典开始
    "app_id": "ai101_01_code_tutor",  # 应用唯一 id（用于数据目录与单实例识别）
    "name_en": "Code Tutor Agent",  # 英文名
    "name_zh": "代码导师智能体",  # 中文名
    "tagline_en": "Diagnose the error, teach the concept, never leak the answer.",  # 英文标语
    "tagline_zh": "诊断错误、讲清概念，但绝不直接给出答案。",  # 中文标语
    "accent": "#4f7cff",  # 主强调色（蓝）
    "accent2": "#22d3a6",  # 辅助色（青绿）
    "port": 17831,  # 网页版监听端口（不常见且各项目不同）
    "version": "1.0.0",  # 版本号
    "methods": [  # 使用的 AI 方法清单（中英双语）
        {"en": "Predicate logic & production rules", "zh": "谓词逻辑与产生式规则"},  # 专家系统
        {"en": "AST-based static analysis", "zh": "基于抽象语法树的静态分析"},  # 静态分析
        {"en": "Naive Bayes log classification", "zh": "朴素贝叶斯日志分类"},  # 文本分类
        {"en": "Logistic regression risk model", "zh": "逻辑回归失败风险模型"},  # 回归
        {"en": "Knowledge tracing (EMA)", "zh": "知识追踪（指数滑动平均）"},  # 知识追踪
        {"en": "Socratic hint planning", "zh": "苏格拉底式分层提示规划"},  # 教学策略
    ],  # 方法列表结束
}  # 元信息结束


def ensure_seed_users(store, logger):  # 创建演示账号
    """首次运行时创建 admin / student 两个账号，已存在则跳过。"""
    seeds = [  # 账号定义
        ("admin", "Admin@2026", "admin", "Administrator"),  # 管理员
        ("student", "Student@2026", "user", "Demo Student"),  # 普通用户
    ]  # 列表结束
    for username, password, role, display in seeds:  # 逐个检查
        try:  # 捕获重复错误
            store.create_user(username, password, role=role, display_name=display)  # 创建
            logger.info("seeded account: %s (%s)", username, role)  # 记录
        except StoreError:  # 已存在
            pass  # 跳过
    if store.get_kv("seeded", False) is not True:  # 首次标记
        store.set_kv("seeded", True)  # 写入标记
        store.log("system", "seed_accounts", {"at": now_text()})  # 审计


def main():  # 程序入口
    """组装并启动应用。"""
    directory = data_dir(META["app_id"])  # 取得可写数据目录
    logger = setup_logging(directory)  # 初始化日志
    store = Store(os.path.join(directory, "app.db"))  # 打开 SQLite
    ensure_seed_users(store, logger)  # 准备演示账号
    app = create_app(META, store, bp)  # 创建 Flask 应用
    open_window = "--web" not in sys.argv  # 默认打开桌面窗口；--web 仅跑网页版
    logger.info("launching %s on port %d (window=%s)", META["name_en"], META["port"], open_window)  # 记录
    run(META, app, open_window=open_window)  # 交给启动器（阻塞）


if __name__ == "__main__":  # 直接运行
    main()  # 调用入口
