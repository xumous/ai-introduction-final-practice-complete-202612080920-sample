# -*- coding: utf-8 -*-
# ↑ 编码声明：中文注释需要 UTF-8。
"""
core 包 —— 纯 NumPy 实现的离线人工智能算法库。

为什么坚持“纯 NumPy + 标准库”：
1. 单文件 EXE 不能依赖联网安装，PyTorch/TensorFlow 体积巨大（数百 MB），不适合 30 个项目分别打包；
2. 用 NumPy 手写算法可以逐行注释，完全满足课程“解释每一行用到了什么知识”的要求；
3. 模型规模小、训练快，老师在任何普通 Windows 电脑上都能复现。

模块划分：
- ml.py      经典机器学习：KNN、决策树、随机森林、AdaBoost、逻辑回归、SVM、LDA、
             K-Means、PCA、LSA、GMM/EM、多层感知机（BP）、线性/岭回归；
- cnn.py     卷积神经网络与残差网络（图像任务）；
- nlp.py     分词、TF-IDF、BM25、TextRank、情感分析、N-gram 语言模型；
- search.py  A*、BFS/DFS、极小极大 + α-β 剪枝、蒙特卡洛树搜索、2-opt、模拟退火；
- logic.py   谓词逻辑（合一/归结/前向推理）、知识图谱、贝叶斯网络、因果模型；
- rl.py      Q-Learning、UCB 多臂老虎机、网格世界环境。

所有类都遵循 scikit-learn 风格的 fit/predict 接口，便于业务代码替换与测试。
"""
# ↑ 模块文档字符串：IDE 悬停时可以看到整个包的说明。
