# -*- coding: utf-8 -*-
"""app.py —— Legal Aid Assistant 的启动入口。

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
    "app_id": "ai101_23_legal_aid",  # 应用唯一 id
    "name_en": "Legal Aid Assistant",  # 英文名
    "name_zh": "法律援助与咨询助手",  # 中文名
    "tagline_en": "Statutes, steps and evidence for the case you actually have.",  # 英文标语
    "tagline_zh": "把法律条文变成可执行的维权步骤。",  # 中文标语
    "accent": "#92400e",  # 主强调色
    "accent2": "#0ea5e9",  # 辅助色
    "port": 17853,  # 网页版端口
    "version": "1.0.0",  # 版本
    "methods": [  # AI 方法清单（真实使用，见 domain/engine.py）
        {"en": "Naive Bayes cause-of-action classifier", "zh": "朴素贝叶斯案由分类"},  # 案由判定
        {"en": "BM25 statute retrieval", "zh": "BM25 法条检索"},  # 条文召回
        {"en": "Rule-based legal reasoning", "zh": "规则推理（产生式系统）"},  # 事实 -> 法条 / 步骤
        {"en": "Template NLG for documents", "zh": "模板化文书生成（NLG）"},  # 催告函 / 投诉书 / 申请书
        {"en": "Keyword extraction & softmax posterior", "zh": "关键词抽取与 softmax 后验"},  # 解释与置信度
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
