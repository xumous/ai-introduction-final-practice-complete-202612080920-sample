# -*- coding: utf-8 -*-
"""app.py —— Accessible Navigation 的启动入口。

职责：定义元信息 → 首次运行创建演示账号 → 组装 Flask → 交给 launcher 启动。
"""

import os  # 路径拼接
import sys  # 命令行参数与模块路径

BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # 项目根目录
if BASE_DIR not in sys.path:  # 保证源码运行时可导入 core
    sys.path.insert(0, BASE_DIR)  # 插入搜索路径

from core.store import Store, StoreError  # 数据仓库
from core.server import create_app  # Flask 工厂
from core.launcher import data_dir, run, setup_logging  # 启动器
from domain.engine import bp  # 业务蓝图

META = {  # 项目元信息
    "app_id": "ai101_14_access_nav",  # 应用唯一 id
    "name_en": "Accessible Navigation",  # 英文名
    "name_zh": "无障碍出行导航助手",  # 中文名
    "tagline_en": "Step-free routes, spoken guidance, accessible facilities.",  # 英文标语
    "tagline_zh": "无台阶路线、语音导航与无障碍设施查询。",  # 中文标语
    "accent": "#16a34a",  # 主强调色
    "accent2": "#2563eb",  # 辅助色
    "port": 17844,  # 网页版端口
    "version": "1.0.0",  # 版本
    "methods": [  # AI 方法清单
        {"en": "A* heuristic search with persona costs", "zh": "A* 启发式搜索（按身份加权）"},  # 核心寻路
        {"en": "Constraint satisfaction (CSP) filtering", "zh": "约束满足（CSP）路线过滤"},  # 硬/软约束
        {"en": "Naive Bayes obstacle classifier", "zh": "朴素贝叶斯障碍分类"},  # 障碍上报
        {"en": "Rule-based hazard scoring", "zh": "规则引擎风险分级"},  # 严重度
        {"en": "Admissible Manhattan heuristic", "zh": "可采纳曼哈顿启发函数"},  # 算法正确性
    ],
}


def ensure_seed_users(store, logger):  # 创建演示账号
    """首次运行创建 admin / student，已存在则跳过。"""
    seeds = [  # 账号列表
        ("admin", "Admin@2026", "admin", "Administrator"),  # 管理员
        ("student", "Student@2026", "user", "Demo Student"),  # 普通用户
    ]
    for username, password, role, display in seeds:  # 逐个创建
        try:  # 捕获重复
            store.create_user(username, password, role=role, display_name=display)  # 创建
            logger.info("seeded account: %s", username)  # 记录
        except StoreError:  # 已存在
            pass  # 跳过


def main():  # 入口
    """组装并启动。"""
    directory = data_dir(META["app_id"])  # 数据目录
    logger = setup_logging(directory)  # 日志
    store = Store(os.path.join(directory, "app.db"))  # 数据库
    ensure_seed_users(store, logger)  # 演示账号
    app = create_app(META, store, bp)  # Flask
    open_window = "--web" not in sys.argv  # 默认桌面窗口
    logger.info("launching %s on %d", META["name_en"], META["port"])  # 日志
    run(META, app, open_window=open_window)  # 启动


if __name__ == "__main__":  # 直接运行
    main()  # 调用
