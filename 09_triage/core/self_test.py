# -*- coding: utf-8 -*-
"""self_test.py —— 核心算法库的冒烟测试（开发期使用，不参与打包）。

运行方式：在 _shared 目录执行 `python -m core.self_test`。
它会依次调用每个算法，断言输出结构正确，任何异常都会直接抛出，
从而在把 core 复制到 30 个项目之前先确认“地基”是可靠的。
"""

# 导入被测模块
from core import mini_ai as m  # 机器学习算法
from core import ai_logic as a  # 搜索 / 逻辑 / 文本算法


def main():  # 测试入口
    """逐个调用算法并打印关键结果。"""
    x = [[1.0, 2.0], [2.0, 1.0], [3.0, 4.0], [4.0, 3.0], [5.0, 7.0], [6.0, 5.0]]  # 回归数据
    y = [3.0, 4.0, 8.0, 9.0, 14.0, 15.0]  # 目标
    lr = m.linear_regression_fit(x, y)  # 线性回归
    pred = [m.linear_regression_predict(lr, row) for row in x]  # 预测
    print("linear r2", round(m.r2_score(y, pred), 4), lr["w"], lr["b"])  # 输出

    labels = [0, 0, 1, 1, 2, 2]  # 分类标签
    mlp = m.mlp_fit(x, labels, hidden=6, epochs=200)  # 神经网络
    print("mlp", [m.mlp_predict(mlp, row)[0] for row in x], mlp["loss_history"][-1])  # 输出

    tree = m.decision_tree_fit(x, labels, ["a", "b"], max_depth=3)  # 决策树
    print("tree", [m.decision_tree_predict(tree, row) for row in x])  # 输出
    print("rules", m.tree_to_rules(tree)[:2])  # 规则

    km = m.kmeans_fit(x, 2)  # KMeans
    print("kmeans", km["labels"], round(km["inertia"], 3))  # 输出

    pca = m.pca_fit(x, 2)  # PCA
    print("pca", [round(v, 3) for v in pca["explained_ratio"]])  # 输出

    docs = ["deep learning uses neural networks", "neural networks learn features", "cooking recipes for dinner"]  # 文本
    model = m.naive_bayes_fit([a.tokenize(d) for d in docs], ["ai", "ai", "food"])  # 贝叶斯
    print("nb", m.naive_bayes_predict(model, a.tokenize("neural networks"))[0])  # 输出

    tf = a.tfidf_fit(docs)  # TF-IDF
    print("tfidf", round(a.cosine(tf["vectors"][0], tf["vectors"][1]), 3))  # 相似度
    print("summary",
          a.textrank_summarize("AI is useful. AI changes the world. Cooking is fun. Neural nets are AI.", 2))  # 摘要
    print("sentiment", a.sentiment_analyze("I am very happy and hopeful"))  # 情感

    grid = [[0] * 6 for _ in range(6)]  # 空网格
    grid[2][2] = grid[2][3] = 1  # 障碍
    print("astar", a.astar_grid(grid, (0, 0), (5, 5))["cost"])  # A*

    env = a.GridWorld(5, 5, obstacles=[(1, 1), (2, 2)], goal=(4, 4))  # 强化学习环境
    q = a.q_learning(env, episodes=150)  # Q-Learning
    print("qlearning success", q["success_rate"])  # 输出

    print("nash", a.nash_equilibrium_2x2([[3, 0], [5, 1]], [[3, 5], [0, 1]]))  # 纳什
    print("bargain", a.rubinstein_bargaining()["equilibrium_share_buyer"])  # 议价

    facts = [("parent", "alice", "bob"), ("parent", "bob", "carol")]  # 事实
    rules = [("grandparent", ["?x", "?z"]), ]  # 占位
    rules = [(("grandparent", "?x", "?z"), [("parent", "?x", "?y"), ("parent", "?y", "?z")])]  # 规则
    print("logic", a.backward_chain(("grandparent", "alice", "?who"), facts, rules))  # 推理

    kg = a.KnowledgeGraph()  # 知识图谱
    kg.add_edge("A", "part_of", "B").add_edge("B", "part_of", "C")  # 建边
    kg.transitive_closure()  # 传递闭包
    print("kg path", kg.bfs_path("A", "C"))  # 路径

    rows = [{"t": 1, "y": 10, "z": 0}, {"t": 0, "y": 5, "z": 0}, {"t": 1, "y": 20, "z": 1},
            {"t": 0, "y": 12, "z": 1}]  # 因果数据
    print("ate", a.backdoor_adjustment(rows, "t", "y", ["z"])["ate"])  # 因果

    series = [10, 12, 13, 15, 17, 19, 22, 24]  # 时间序列
    print("ar", a.ar_forecast(series, 2, 2)["forecast"])  # 预测

    print("portfolio", a.allocate_expected_returns([0.08, 0.12, 0.05], [[0.04, 0.01, 0.002], [0.01, 0.06, 0.003],
                                                                        [0.002, 0.003, 0.02]]))  # 组合
    print("queue", a.mmc_queue(8, 3, 3))  # 排队


if __name__ == "__main__":  # 脚本入口
    main()  # 执行
