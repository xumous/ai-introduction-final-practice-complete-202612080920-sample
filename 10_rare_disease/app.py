# -*- coding: utf-8 -*-
"""app.py —— Rare Disease Assistant 的启动入口。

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
    "app_id": "ai101_10_rare_disease",  # 应用唯一 id
    "name_en": "Rare Disease Assistant",  # 英文名
    "name_zh": "罕见病辅助诊断记录分析",  # 中文名
    "tagline_en": "Bayesian differential diagnosis for atypical presentations.",  # 英文标语
    "tagline_zh": "面向非典型症状的贝叶斯鉴别诊断。",  # 中文标语
    "accent": "#7c3aed",  # 主强调色
    "accent2": "#ec4899",  # 辅助色
    "port": 17840,  # 网页版端口
    "version": "1.0.0",  # 版本
    "methods": [  # AI 方法清单（与本项目 engine.py 一一对应）
        {"en": "Bayesian inference (prevalence priors)", "zh": "贝叶斯推理（患病率先验）"},  # 鉴别诊断
        {"en": "Knowledge graph", "zh": "知识图谱"},  # 疾病-表型-检查
        {"en": "Cosine similarity", "zh": "余弦相似度"},  # 证据强度
        {"en": "Rule-based reasoning", "zh": "规则推理"},  # 红旗组合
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
