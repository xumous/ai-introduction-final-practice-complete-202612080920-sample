# -*- coding: utf-8 -*-
"""ai_logic.py —— 搜索、博弈、逻辑推理、知识图谱、因果推断、文本挖掘、时间序列、强化学习。

与 mini_ai.py 的分工：
- mini_ai.py 负责“从数据中学习参数”（回归 / 分类 / 聚类 / 神经网络）；
- 本文件负责“符号推理与决策”（A*、极小极大、MCTS、归结、知识图谱、因果、TF-IDF、Q-Learning）。

这些算法同样是纯 Python 实现，不依赖 numpy / networkx / jieba 等第三方库。
中文分词采用“单字 + 相邻双字”的 bigram 方案：不引入词典也能覆盖大部分检索需求，
而且对《人工智能导论》这种术语密集的文本效果稳定。
"""

# 标准库导入
import math  # 数学函数
import heapq  # 优先队列，A* / Dijkstra 的核心数据结构
import random  # 随机数（MCTS 模拟、Q-Learning 探索）
import re  # 正则表达式，用于分词与句子切分
import itertools  # 组合迭代（枚举策略）

# 复用 mini_ai 中的基础运算与模型
from .mini_ai import (  # 从同包的算法库导入
    mean, dot, normalize, linear_regression_fit, linear_regression_predict,  # 基础统计与线性回归
    logistic_regression_fit, logistic_predict_proba, solve_linear_system,  # 逻辑回归与线性方程
    pca_fit, softmax,  # PCA 与 Softmax
)

# ---------------------------------------------------------------------------
# 一、文本处理：分词、句子切分、TF-IDF、BM25、LSA、TextRank
# ---------------------------------------------------------------------------

# 英文停用词表：检索与关键词提取时过滤，避免 “the / of” 之类的噪声词占据权重。
STOPWORDS = {  # 集合查找 O(1)
    "the", "a", "an", "and", "or", "but", "if", "then", "of", "to", "in", "on",  # 常见虚词
    "for", "with", "as", "is", "are", "was", "were", "be", "been", "being",  # be 动词
    "it", "its", "this", "that", "these", "those", "by", "at", "from", "we",  # 代词与介词
    "you", "they", "he", "she", "i", "not", "no", "do", "does", "did", "can",  # 更多虚词
    "will", "would", "should", "could", "has", "have", "had", "our", "their",  # 助动词
}  # 停用词集合结束

# 中文停用词：单字为主，避免“的、了、是”影响检索。
ZH_STOPWORDS = set("的了是在和与及或也就都而及其这那有为对从把被一个我们你们他们它我你他")  # 逐字拆分


def tokenize(text):  # 通用分词：英文按词、中文按字 + 双字
    """把文本转成小写词列表；中文用 unigram + bigram，兼顾召回与精度。"""
    text = (text or "").lower()  # 统一小写，英文检索不区分大小写
    tokens = []  # 结果容器
    for chunk in re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text):  # 连续英文/数字 或 连续中文
        if re.match(r"^[a-z0-9_]+$", chunk):  # 英文 / 数字片段
            if chunk not in STOPWORDS and len(chunk) > 1:  # 过滤停用词与单字母
                tokens.append(chunk)  # 加入
        else:  # 中文片段
            chars = [c for c in chunk if c not in ZH_STOPWORDS]  # 过滤中文停用字
            tokens.extend(chars)  # 单字加入（保证召回）
            for i in range(len(chars) - 1):  # 相邻双字
                tokens.append(chars[i] + chars[i + 1])  # bigram 加入（保证精度）
    return tokens  # 返回词列表


def split_sentences(text):  # 句子切分
    """按中英文句末标点切分，返回非空句子列表。"""
    parts = re.split(r"(?<=[.!?。！？；;])\s*", (text or "").strip())  # 正向断言：保留标点在句尾
    return [p.strip() for p in parts if p and p.strip()]  # 去空、去空白


def term_frequency(tokens):  # 词频统计
    """返回 {词: 次数}。"""
    tf = {}  # 计数表
    for tok in tokens:  # 遍历
        tf[tok] = tf.get(tok, 0) + 1  # 累加
    return tf  # 返回


def tfidf_fit(documents):  # 训练 TF-IDF 模型
    """documents 为字符串列表；返回 {"vocab","idf","vectors"}，vectors 已 L2 归一化。"""
    token_docs = [tokenize(doc) for doc in documents]  # 逐篇分词
    vocab = sorted({tok for doc in token_docs for tok in doc})  # 全局词表
    n = len(documents)  # 文档数
    df = {w: 0 for w in vocab}  # 文档频率
    for doc in token_docs:  # 遍历文档
        for w in set(doc):  # 每篇去重
            df[w] += 1  # 文档频率加一
    idf = {w: math.log((n + 1.0) / (df[w] + 1.0)) + 1.0 for w in vocab}  # 平滑 IDF，避免除零与负值
    vectors = []  # 文档向量
    for doc in token_docs:  # 遍历文档
        tf = term_frequency(doc)  # 词频
        vec = [tf.get(w, 0) * idf[w] for w in vocab]  # TF × IDF
        vectors.append(normalize(vec))  # L2 归一化，便于余弦相似度
    return {"vocab": vocab, "idf": idf, "vectors": vectors, "token_docs": token_docs}  # 返回模型


def tfidf_vector(model, text):  # 把新文本转成 TF-IDF 向量
    """使用训练好的词表与 IDF，返回归一化向量。"""
    tf = term_frequency(tokenize(text))  # 新文本词频
    vec = [tf.get(w, 0) * model["idf"].get(w, 1.0) for w in model["vocab"]]  # 未登录词 IDF 记 1
    return normalize(vec)  # 归一化


def cosine(a, b):  # 余弦相似度
    """返回 [-1,1] 的相似度；任一为零向量时返回 0。"""
    na = math.sqrt(sum(v * v for v in a))  # 范数 a
    nb = math.sqrt(sum(v * v for v in b))  # 范数 b
    if na == 0 or nb == 0:  # 零向量
        return 0.0  # 无相似度
    return dot(a, b) / (na * nb)  # 点积除以范数乘积


def bm25_rank(query, documents, k1=1.5, b=0.75):  # BM25 检索
    """返回按 BM25 分数降序的 [(文档下标, 分数)]。"""
    q_tokens = tokenize(query)  # 查询分词
    token_docs = [tokenize(doc) for doc in documents]  # 文档分词
    n = len(token_docs)  # 文档数
    avg_len = mean([len(d) for d in token_docs]) or 1.0  # 平均文档长度
    scores = []  # 结果
    for idx, doc in enumerate(token_docs):  # 遍历文档
        tf = term_frequency(doc)  # 词频
        score = 0.0  # 文档得分
        for term in q_tokens:  # 遍历查询词
            if tf.get(term, 0) == 0:  # 文档不含该词
                continue  # 跳过
            df = sum(1 for d in token_docs if term in d)  # 文档频率
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))  # BM25 IDF
            denom = tf[term] + k1 * (1 - b + b * len(doc) / avg_len)  # 长度归一化分母
            score += idf * (tf[term] * (k1 + 1)) / denom  # BM25 主体
        scores.append((idx, score))  # 记录
    scores.sort(key=lambda t: t[1], reverse=True)  # 降序
    return scores  # 返回


def lsa_fit(documents, k=3):  # 潜在语义分析（LSA）
    """TF-IDF + PCA 降维，返回 {"model","svd","doc_vectors"}，用于语义检索与可视化。"""
    model = tfidf_fit(documents)  # 先算 TF-IDF
    matrix = model["vectors"]  # 文档向量矩阵
    if not matrix:  # 空语料
        return {"model": model, "svd": None, "doc_vectors": []}  # 返回空
    svd = pca_fit(matrix, n_components=min(k, len(matrix[0])))  # 用 PCA 近似 SVD
    return {"model": model, "svd": svd, "doc_vectors": svd["projected"]}  # 返回


def lsa_vector(lsa, text):  # 新文本映射到 LSA 空间
    """返回低维语义向量。"""
    vec = tfidf_vector(lsa["model"], text)  # 先转 TF-IDF
    if not lsa["svd"] or not lsa["svd"]["components"]:  # 无模型
        return []  # 返回空
    centered = [vec[i] - lsa["svd"]["mean"][i] for i in range(len(vec))]  # 中心化
    return [dot(centered, comp) for comp in lsa["svd"]["components"]]  # 投影


def textrank_summarize(text, top_n=3):  # TextRank 抽取式摘要
    """把句子当节点、相似度为边，迭代 PageRank，返回得分最高的句子（保持原文顺序）。"""
    sentences = split_sentences(text)  # 切句
    if len(sentences) <= top_n:  # 句子太少
        return sentences  # 全部返回
    sim = [[0.0] * len(sentences) for _ in sentences]  # 相似度矩阵
    for i in range(len(sentences)):  # 两两计算
        for j in range(i + 1, len(sentences)):  # 上三角
            s = _jaccard(sentences[i], sentences[j])  # 用 Jaccard 相似度，短句场景更稳定
            sim[i][j] = s  # 对称写入
            sim[j][i] = s  # 对称写入
    scores = [1.0] * len(sentences)  # 初始分数
    for _ in range(30):  # 迭代 30 次
        new_scores = []  # 新分数
        for i in range(len(sentences)):  # 每个句子
            total = 0.0  # 累加
            for j in range(len(sentences)):  # 遍历其它句子
                if i == j:  # 跳过自身
                    continue  # 继续
                out_sum = sum(sim[j]) or 1.0  # j 的出边权重和
                total += sim[j][i] / out_sum * scores[j]  # PageRank 贡献
            new_scores.append(0.15 + 0.85 * total)  # 阻尼系数 0.85
        scores = new_scores  # 更新
    ranked = sorted(range(len(sentences)), key=lambda i: scores[i], reverse=True)[:top_n]  # 取前 n
    ranked.sort()  # 恢复原文顺序
    return [sentences[i] for i in ranked]  # 返回摘要句


def _jaccard(a, b):  # Jaccard 相似度
    """两个句子的词集合交并比。"""
    sa, sb = set(tokenize(a)), set(tokenize(b))  # 词集合
    if not sa or not sb:  # 空集
        return 0.0  # 返回 0
    return len(sa & sb) / float(len(sa | sb))  # 交 / 并


def extract_keywords(text, top_n=8):  # 关键词提取
    """基于词频 × 逆文档频率近似（单文档用词频 × 长度惩罚），返回 [(词, 权重)]。"""
    tokens = tokenize(text)  # 分词
    tf = term_frequency(tokens)  # 词频
    scored = [(w, c * (1.0 + len(w) / 10.0)) for w, c in tf.items() if len(w) > 1]  # 长词略加权
    scored.sort(key=lambda t: t[1], reverse=True)  # 降序
    return scored[:top_n]  # 取前 n


# ---------------------------------------------------------------------------
# 二、情感分析（词典 + 否定 + 程度副词）
# ---------------------------------------------------------------------------

# 正向情感词典（中英混合），教学演示足够覆盖常见评论。
POSITIVE_WORDS = set("""good great excellent amazing awesome love like happy joy calm hopeful
confident grateful helpful kind safe effective improve better best success win strong
好 很好 优秀 喜欢 开心 快乐 平静 希望 感谢 有效 改善 提升 成功 棒 赞 温暖 安全 信任 满意 推荐
""".split())  # 去空白拆分

# 负向情感词典。
NEGATIVE_WORDS = set("""bad terrible awful hate sad angry anxious fear hopeless worse worst fail
pain hurt danger risky problem issue wrong broken afraid lonely tired stress worried panic
差 糟糕 讨厌 难过 焦虑 害怕 绝望 失败 痛苦 危险 风险 问题 错误 崩溃 孤独 疲惫 压力 担心 恐慌 失眠
""".split())  # 去空白拆分

# 否定词：出现后翻转情感极性。
NEGATIONS = set(
    ["not", "no", "never", "none", "cannot", "cant", "dont", "doesnt", "isnt", "不", "没", "无", "别", "未"])  # 否定词集合

# 程度副词：放大或缩小情感强度。
INTENSIFIERS = {"very": 1.6, "really": 1.4, "extremely": 2.0, "so": 1.3, "too": 1.3, "slightly": 0.6, "little": 0.6,
                "非常": 1.8, "特别": 1.6, "有点": 0.6, "稍微": 0.6}  # 程度映射


def sentiment_analyze(text):  # 情感分析
    """返回 {"score": -1~1, "label": positive/neutral/negative, "hits": [...]}。"""
    tokens = tokenize(text)  # 分词
    score = 0.0  # 总分
    hits = []  # 命中词记录，便于解释
    for i, tok in enumerate(tokens):  # 遍历词
        polarity = 1.0 if tok in POSITIVE_WORDS else (-1.0 if tok in NEGATIVE_WORDS else 0.0)  # 查词典
        if polarity == 0.0:  # 非情感词
            continue  # 跳过
        multiplier = 1.0  # 强度系数
        for back in range(1, 4):  # 回看前三个词
            if i - back < 0:  # 越界
                break  # 结束
            prev = tokens[i - back]  # 前一个词
            if prev in NEGATIONS:  # 否定词
                multiplier *= -1.0  # 翻转极性
            if prev in INTENSIFIERS:  # 程度副词
                multiplier *= INTENSIFIERS[prev]  # 放大 / 缩小
        score += polarity * multiplier  # 累加
        hits.append({"word": tok, "polarity": polarity, "weight": round(multiplier, 2)})  # 记录
    norm = max(1.0, math.sqrt(len(tokens)))  # 长度归一化，长文本不至于分数爆表
    score = max(-1.0, min(1.0, score / norm))  # 截断到 [-1,1]
    label = "positive" if score > 0.15 else ("negative" if score < -0.15 else "neutral")  # 三分类
    return {"score": round(score, 4), "label": label, "hits": hits[:12]}  # 返回


# ---------------------------------------------------------------------------
# 三、搜索：A*、Dijkstra、TSP 路径优化
# ---------------------------------------------------------------------------


def astar_grid(grid, start, goal, diagonal=False):  # 网格 A* 搜索
    """grid 中 0 可走、1 障碍；返回 {"path","cost","explored"}；无路时 path 为空。"""
    rows, cols = len(grid), len(grid[0]) if grid else 0  # 网格尺寸

    def h(pos):  # 启发函数：曼哈顿距离（对角模式用切比雪夫）
        if diagonal:  # 八方向
            return max(abs(pos[0] - goal[0]), abs(pos[1] - goal[1]))  # 切比雪夫距离
        return abs(pos[0] - goal[0]) + abs(pos[1] - goal[1])  # 曼哈顿距离

    moves = [(-1, 0), (1, 0), (0, -1), (0, 1)]  # 四方向
    if diagonal:  # 八方向
        moves += [(-1, -1), (-1, 1), (1, -1), (1, 1)]  # 加入对角
    open_heap = [(h(start), 0.0, start)]  # 优先队列：(f, g, 位置)
    came = {}  # 父节点表
    g_score = {start: 0.0}  # 起点代价
    explored = []  # 访问顺序，前端可视化
    while open_heap:  # 队列非空
        _, g, current = heapq.heappop(open_heap)  # 取 f 最小
        if current in explored:  # 已扩展
            continue  # 跳过
        explored.append(current)  # 记录
        if current == goal:  # 到达终点
            path = [current]  # 回溯路径
            while current in came:  # 沿父节点走
                current = came[current]  # 更新
                path.append(current)  # 加入
            path.reverse()  # 反转成起点→终点
            return {"path": path, "cost": g, "explored": explored}  # 返回
        for dr, dc in moves:  # 遍历邻居
            nr, nc = current[0] + dr, current[1] + dc  # 新坐标
            if 0 <= nr < rows and 0 <= nc < cols and grid[nr][nc] == 0:  # 界内且可走
                neighbor = (nr, nc)  # 邻居
                step = 1.0 if (dr == 0 or dc == 0) else 1.41421356  # 直线 1，对角 √2
                tentative = g + step  # 新代价
                if tentative < g_score.get(neighbor, 1e18):  # 更优
                    g_score[neighbor] = tentative  # 更新
                    came[neighbor] = current  # 记录父节点
                    heapq.heappush(open_heap, (tentative + h(neighbor), tentative, neighbor))  # 入队
    return {"path": [], "cost": None, "explored": explored}  # 无路可走


def dijkstra(graph, source):  # 单源最短路
    """graph 为 {节点: [(邻居, 权重)]}；返回 {"dist": {...}, "prev": {...}}。"""
    dist = {node: float("inf") for node in graph}  # 初始距离
    prev = {node: None for node in graph}  # 前驱表
    dist[source] = 0.0  # 起点距离 0
    heap = [(0.0, source)]  # 优先队列
    visited = set()  # 已确定最短路的节点
    while heap:  # 队列非空
        d, node = heapq.heappop(heap)  # 取最近
        if node in visited:  # 已处理
            continue  # 跳过
        visited.add(node)  # 标记
        for neighbor, weight in graph.get(node, []):  # 遍历出边
            nd = d + weight  # 新距离
            if nd < dist.get(neighbor, float("inf")):  # 更短
                dist[neighbor] = nd  # 更新
                prev[neighbor] = node  # 记录前驱
                heapq.heappush(heap, (nd, neighbor))  # 入队
    return {"dist": dist, "prev": prev}  # 返回


def shortest_path(graph, source, target):  # 取具体路径
    """返回源到目标的节点列表；不可达返回空列表。"""
    result = dijkstra(graph, source)  # 跑 Dijkstra
    if result["dist"].get(target, float("inf")) == float("inf"):  # 不可达
        return []  # 空
    path = [target]  # 从目标回溯
    while path[-1] != source:  # 直到源点
        path.append(result["prev"][path[-1]])  # 加入前驱
    path.reverse()  # 反转
    return path  # 返回


def haversine(lat1, lon1, lat2, lon2):  # 球面距离（公里）
    """用于旅游路线规划中的景点距离估算。"""
    r = 6371.0  # 地球半径（km）
    p1, p2 = math.radians(lat1), math.radians(lat2)  # 纬度转弧度
    dp = math.radians(lat2 - lat1)  # 纬度差
    dl = math.radians(lon2 - lon1)  # 经度差
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2  # Haversine 公式
    return 2 * r * math.asin(math.sqrt(a))  # 返回公里数


def tsp_nearest_neighbor(points, start=0, dist_fn=None):  # TSP 最近邻构造
    """points 为任意对象列表；返回访问顺序下标列表与总距离。"""
    n = len(points)  # 点数
    if n == 0:  # 无点
        return [], 0.0  # 返回空
    dist = dist_fn or (lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]))  # 默认欧氏距离
    unvisited = set(range(n))  # 未访问集合
    unvisited.discard(start)  # 去掉起点
    order = [start]  # 路径
    total = 0.0  # 总距离
    current = start  # 当前位置
    while unvisited:  # 还有未访问
        nxt = min(unvisited, key=lambda i: dist(points[current], points[i]))  # 最近的点
        total += dist(points[current], points[nxt])  # 累加距离
        order.append(nxt)  # 加入路径
        unvisited.discard(nxt)  # 标记已访问
        current = nxt  # 移动
    total += dist(points[current], points[start])  # 回到起点
    return order, total  # 返回


def tsp_two_opt(order, points, dist_fn=None):  # 2-opt 局部优化
    """对最近邻结果做 2-opt 改进，返回 (新顺序, 总距离)。"""
    dist = dist_fn or (lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]))  # 距离函数

    def tour_len(seq):  # 计算回路长度
        return sum(dist(points[seq[i]], points[seq[(i + 1) % len(seq)]]) for i in range(len(seq)))  # 环形求和

    seq = list(order)  # 复制，避免修改入参
    improved = True  # 是否还能改进
    while improved:  # 循环
        improved = False  # 先假设不能
        for i in range(len(seq) - 1):  # 枚举边 i
            for j in range(i + 2, len(seq)):  # 枚举边 j（跳过相邻）
                a, b = seq[i], seq[(i + 1) % len(seq)]  # 边 1
                c, d = seq[j], seq[(j + 1) % len(seq)]  # 边 2
                if dist(points[a], points[b]) + dist(points[c], points[d]) > dist(points[a], points[c]) + dist(
                        points[b], points[d]):  # 交叉更差
                    seq[i + 1:j + 1] = reversed(seq[i + 1:j + 1])  # 翻转中间段
                    improved = True  # 标记有改进
                    break  # 重新扫描
            if improved:  # 有改进就重来
                break  # 跳出外层
    return seq, tour_len(seq)  # 返回


# ---------------------------------------------------------------------------
# 四、博弈：极小极大、Alpha-Beta、MCTS、纳什均衡、鲁宾斯坦议价
# ---------------------------------------------------------------------------


def minimax(state, depth, moves_fn, eval_fn, terminal_fn, maximizing=True, alpha=-1e18,
            beta=1e18):  # 极小极大 + Alpha-Beta 剪枝
    """返回 (估值, 最佳动作)；moves_fn(state) -> [(动作, 新状态)]。"""
    if depth <= 0 or terminal_fn(state):  # 到达叶子或终局
        return eval_fn(state), None  # 返回静态估值
    best_move = None  # 最佳动作
    if maximizing:  # 极大层
        value = -1e18  # 初始极小
        for move, child in moves_fn(state):  # 遍历动作
            score, _ = minimax(child, depth - 1, moves_fn, eval_fn, terminal_fn, False, alpha, beta)  # 递归
            if score > value:  # 更优
                value, best_move = score, move  # 更新
            alpha = max(alpha, value)  # 更新 alpha
            if alpha >= beta:  # 剪枝
                break  # 结束
        return value, best_move  # 返回
    value = 1e18  # 极小层初始极大
    for move, child in moves_fn(state):  # 遍历动作
        score, _ = minimax(child, depth - 1, moves_fn, eval_fn, terminal_fn, True, alpha, beta)  # 递归
        if score < value:  # 更优
            value, best_move = score, move  # 更新
        beta = min(beta, value)  # 更新 beta
        if alpha >= beta:  # 剪枝
            break  # 结束
    return value, best_move  # 返回


def mcts(root_state, moves_fn, eval_fn, iterations=120, c=1.4, seed=5):  # 蒙特卡罗树搜索（UCT）
    """返回访问次数最多的动作；适合围棋式“难以静态估值”的博弈。"""
    rnd = random.Random(seed)  # 固定随机
    stats = {}  # 状态键 -> {"n": 次数, "w": 总价值}

    def key(state):  # 状态哈希
        return repr(state)  # 教学场景直接 repr

    def playout(state, depth=24):  # 随机模拟
        for _ in range(depth):  # 最多走 depth 步
            moves = moves_fn(state)  # 可行动作
            if not moves:  # 无路可走
                break  # 结束
            state = rnd.choice(moves)[1]  # 随机选一个
        return eval_fn(state)  # 终局估值

    root_moves = moves_fn(root_state)  # 根节点动作
    if not root_moves:  # 无动作
        return None  # 返回 None
    for _ in range(iterations):  # 迭代
        state = root_state  # 从根开始
        path = []  # 选择路径
        while True:  # 选择阶段
            moves = moves_fn(state)  # 动作
            if not moves:  # 叶子
                break  # 结束选择
            total_n = sum(stats.get((key(state), m), {"n": 0})["n"] for m, _ in moves) + 1  # 父节点访问数

            def ucb(item):  # UCB1 公式
                move, child = item  # 解包
                st = stats.get((key(state), move), {"n": 0, "w": 0.0})  # 子节点统计
                if st["n"] == 0:  # 未访问
                    return 1e9  # 优先探索
                return st["w"] / st["n"] + c * math.sqrt(math.log(total_n) / st["n"])  # 利用 + 探索

            move, child = max(moves, key=ucb)  # 选 UCB 最大的动作
            path.append((key(state), move))  # 记录
            state = child  # 前进
            if len(path) > 40:  # 防止死循环
                break  # 结束
        value = playout(state)  # 模拟
        for k in path:  # 反向传播
            st = stats.setdefault(k, {"n": 0, "w": 0.0})  # 取统计
            st["n"] += 1  # 次数加一
            st["w"] += value  # 价值累加
    best = max(root_moves, key=lambda item: stats.get((key(root_state), item[0]), {"n": 0})["n"])  # 访问最多
    return best[0]  # 返回动作


def nash_equilibrium_2x2(payoff_a, payoff_b):  # 2×2 混合策略纳什均衡
    """payoff_a/payoff_b 为 2×2 收益矩阵；返回 {"p","q","value_a","value_b"}。"""
    # 行玩家以概率 p 选第 1 行，列玩家以概率 q 选第 1 列。
    a11, a12 = payoff_a[0][0], payoff_a[0][1]  # A 的收益
    a21, a22 = payoff_a[1][0], payoff_a[1][1]  # A 的收益
    b11, b12 = payoff_b[0][0], payoff_b[0][1]  # B 的收益
    b21, b22 = payoff_b[1][0], payoff_b[1][1]  # B 的收益
    denom_q = (a11 - a12 - a21 + a22)  # A 无差异方程分母
    q = (a22 - a21) / denom_q if abs(denom_q) > 1e-12 else 0.5  # 列玩家混合概率
    denom_p = (b11 - b12 - b21 + b22)  # B 无差异方程分母
    p = (b22 - b12) / denom_p if abs(denom_p) > 1e-12 else 0.5  # 行玩家混合概率
    p = min(1.0, max(0.0, p))  # 截断到 [0,1]
    q = min(1.0, max(0.0, q))  # 截断到 [0,1]
    value_a = p * q * a11 + p * (1 - q) * a12 + (1 - p) * q * a21 + (1 - p) * (1 - q) * a22  # A 期望收益
    value_b = p * q * b11 + p * (1 - q) * b12 + (1 - p) * q * b21 + (1 - p) * (1 - q) * b22  # B 期望收益
    return {"p": round(p, 4), "q": round(q, 4), "value_a": round(value_a, 4), "value_b": round(value_b, 4)}  # 返回


def rubinstein_bargaining(discount_a=0.9, discount_b=0.9, rounds=8, total=100.0):  # 鲁宾斯坦议价
    """返回每轮提议列表，展示“耐心决定议价力”的博弈论结论。"""
    offers = []  # 提议记录
    # 子博弈精炼均衡：先手方获得 1/(1+δ)，后手方获得 δ/(1+δ)（δ 为贴现因子）
    share_a = 1.0 / (1.0 + discount_b) if (1.0 + discount_b) else 0.5  # 先手份额
    for r in range(rounds):  # 每轮
        if r % 2 == 0:  # A 提议
            amount_a = total * share_a  # A 要求的金额
            offers.append({"round": r + 1, "proposer": "buyer", "offer": round(amount_a, 2),
                           "accept": round(total - amount_a, 2)})  # 记录
        else:  # B 反提议
            amount_b = total * (1 - share_a)  # B 要求的金额
            offers.append({"round": r + 1, "proposer": "seller", "offer": round(amount_b, 2),
                           "accept": round(total - amount_b, 2)})  # 记录
    return {"offers": offers, "equilibrium_share_buyer": round(share_a, 4)}  # 返回


# ---------------------------------------------------------------------------
# 五、一阶逻辑：合一、归结、Horn 子句反向链
# ---------------------------------------------------------------------------


def is_var(term):  # 判断是否为逻辑变量
    """以 ? 开头视为变量，例如 ?x。"""
    return isinstance(term, str) and term.startswith("?")  # 简单约定


def deref(term, subst):  # 沿替换表解引用
    """反复替换直到不再是已绑定变量。"""
    while is_var(term) and term in subst:  # 还有绑定
        term = subst[term]  # 替换
    return term  # 返回


def unify_term(a, b, subst):  # 合一两个项
    """返回新的替换表；无法合一时返回 None。"""
    a, b = deref(a, subst), deref(b, subst)  # 先解引用
    if a == b:  # 相同
        return dict(subst)  # 无需新绑定
    if is_var(a):  # a 是变量
        new = dict(subst)  # 复制
        new[a] = b  # 绑定
        return new  # 返回
    if is_var(b):  # b 是变量
        new = dict(subst)  # 复制
        new[b] = a  # 绑定
        return new  # 返回
    return None  # 常量不同，无法合一


def unify_atom(atom_a, atom_b, subst):  # 合一两个谓词原子
    """原子是 (谓词, 参数1, 参数2, ...) 元组。"""
    if len(atom_a) != len(atom_b):  # 参数个数不同
        return None  # 失败
    if atom_a[0] != atom_b[0]:  # 谓词名不同
        return None  # 失败
    current = dict(subst)  # 当前替换
    for ta, tb in zip(atom_a[1:], atom_b[1:]):  # 逐个参数合一
        current = unify_term(ta, tb, current)  # 合一
        if current is None:  # 失败
            return None  # 传播失败
    return current  # 返回替换


def substitute_atom(atom, subst):  # 应用替换到原子
    """返回替换后的新原子元组。"""
    return tuple([atom[0]] + [deref(t, subst) for t in atom[1:]])  # 谓词名不变，参数解引用


def backward_chain(goal, facts, rules, max_depth=8, max_solutions=20):  # Horn 子句反向链推理
    """facts 为原子列表，rules 为 (head, [body...]) 列表；返回目标变量的所有具体绑定。

    这是 Prolog 的核心算法：从目标出发，寻找能匹配的规则头，再递归证明规则体。
    本项目用它实现中医配伍禁忌、法律条文适用等“规则推理”。
    例如 goal=("grandparent","alice","?who") 会返回 [{"who": "carol"}]。
    """
    solutions = []  # 原始替换表集合

    def solve(goals, subst, depth, used):  # 证明一个目标列表
        if len(solutions) >= max_solutions or depth > max_depth:  # 限制解数量与递归深度
            return  # 返回
        if not goals:  # 所有子目标都成立
            solutions.append(dict(subst))  # 记录一个完整解
            return  # 返回
        first, rest = goals[0], goals[1:]  # 取出第一个子目标与剩余
        for fact in facts:  # 情况一：匹配事实
            s2 = unify_atom(first, fact, subst)  # 合一
            if s2 is not None:  # 匹配成功
                solve(rest, s2, depth + 1, used)  # 继续证明剩余目标
        for idx, (head, body) in enumerate(rules):  # 情况二：匹配规则
            if idx in used:  # 同一条规则不使用两次，防止无限递归
                continue  # 跳过
            s2 = unify_atom(first, head, subst)  # 目标与规则头合一
            if s2 is None:  # 不匹配
                continue  # 下一条规则
            solve(list(body) + rest, s2, depth + 1, used | {idx})  # 先证规则体，再证剩余目标

    solve([goal], {}, 0, set())  # 从空替换开始求解
    grounded = []  # 具体解列表
    seen = set()  # 去重集合
    for sol in solutions:  # 遍历原始解
        binding = {}  # 只保留目标变量
        complete = True  # 是否所有目标变量都已绑定为常量
        for term in goal[1:]:  # 遍历目标参数
            if is_var(term):  # 是变量
                value = deref(term, sol)  # 解引用
                if is_var(value):  # 仍未绑定
                    complete = False  # 不完整
                    break  # 放弃该解
                binding[term[1:]] = value  # 去掉 ? 前缀作为键
        if not complete:  # 跳过不完整解
            continue  # 继续
        key = tuple(sorted(binding.items()))  # 去重键
        if key in seen:  # 已存在
            continue  # 跳过
        seen.add(key)  # 记录
        grounded.append(binding)  # 加入结果
    return grounded  # 返回具体绑定列表


def propositional_resolution(clauses, max_steps=50):  # 命题归结
    """clauses 为子句列表（每个子句是文字集合）；返回是否可满足（空子句出现即不可满足）。"""
    sos = [set(c) for c in clauses]  # 初始子句集
    for _ in range(max_steps):  # 限制步数
        new = []  # 新子句
        for i in range(len(sos)):  # 两两归结
            for j in range(i + 1, len(sos)):  # 组合
                ci, cj = sos[i], sos[j]  # 取子句
                for lit in ci:  # 找一个文字
                    if ("!" + lit) in cj or (lit.startswith("!") and lit[1:] in cj):  # 存在互补文字
                        resolvent = (ci - {lit}) | (cj - {("!" + lit) if not lit.startswith("!") else lit[1:]})  # 归结式
                        if not resolvent:  # 空子句
                            return {"unsatisfiable": True, "steps": i + j + 1, "empty": True}  # 不可满足
                        if resolvent not in sos and resolvent not in new:  # 新子句
                            new.append(resolvent)  # 加入
        if not new:  # 没有新子句
            break  # 结束
        sos.extend(new)  # 合并
    return {"unsatisfiable": False, "clauses": len(sos)}  # 可满足


# ---------------------------------------------------------------------------
# 六、知识图谱：存储、查询、路径、传递闭包
# ---------------------------------------------------------------------------


class KnowledgeGraph:  # 轻量知识图谱
    """三元组 (subject, predicate, object) 存储，支持查询、邻居、路径与传递闭包。"""

    def __init__(self):  # 构造函数
        self.nodes = {}  # 节点表 {id: {"label","type","props"}}
        self.edges = []  # 边列表 [{"s","p","o","w"}]

    def add_node(self, node_id, label=None, node_type="entity", **props):  # 添加节点
        """节点已存在时合并属性。"""
        item = self.nodes.setdefault(node_id,
                                     {"id": node_id, "label": label or node_id, "type": node_type, "props": {}})  # 取或建
        item["props"].update(props)  # 合并属性
        return item  # 返回节点

    def add_edge(self, s, p, o, weight=1.0):  # 添加边
        """自动补全两端节点。"""
        self.add_node(s)  # 确保起点存在
        self.add_node(o)  # 确保终点存在
        self.edges.append({"s": s, "p": p, "o": o, "w": weight})  # 记录三元组
        return self  # 支持链式调用

    def query(self, s=None, p=None, o=None):  # 三元组模式查询
        """任意位置可为 None（通配符），返回匹配的边列表。"""
        out = []  # 结果
        for e in self.edges:  # 遍历边
            if (s is None or e["s"] == s) and (p is None or e["p"] == p) and (o is None or e["o"] == o):  # 三位置匹配
                out.append(e)  # 加入
        return out  # 返回

    def neighbors(self, node, direction="out"):  # 邻居查询
        """direction 可取 out / in / both。"""
        result = []  # 结果
        for e in self.edges:  # 遍历边
            if e["s"] == node and direction in ("out", "both"):  # 出边
                result.append(e)  # 加入
            if e["o"] == node and direction in ("in", "both"):  # 入边
                result.append(e)  # 加入
        return result  # 返回

    def bfs_path(self, start, goal, max_depth=6):  # 最短关系路径
        """返回节点序列与边序列；不可达返回空。"""
        queue = [(start, [start], [])]  # 队列：(当前, 节点路径, 边路径)
        visited = {start}  # 已访问
        while queue:  # BFS
            node, npath, epath = queue.pop(0)  # 出队
            if node == goal:  # 到达
                return {"nodes": npath, "edges": epath}  # 返回
            if len(npath) > max_depth:  # 深度限制
                continue  # 跳过
            for e in self.neighbors(node, "out"):  # 出边
                nxt = e["o"]  # 下一个节点
                if nxt not in visited:  # 未访问
                    visited.add(nxt)  # 标记
                    queue.append((nxt, npath + [nxt], epath + [e["p"]]))  # 入队
        return {"nodes": [], "edges": []}  # 不可达

    def transitive_closure(self, max_iter=8):  # 传递闭包
        """对传递性谓词（如“位于”“包含”）自动补边，返回新增边数量。"""
        transitive = {"part_of", "located_in", "contains", "subclass_of", "implements"}  # 可传递谓词
        added = 0  # 新增计数
        edges = list(self.edges)  # 快照，遍历中不修改原列表
        for _ in range(max_iter):  # 迭代到稳定
            new_edges = []  # 本轮新边
            for e1 in edges:  # 边 1
                if e1["p"] not in transitive:  # 非传递谓词
                    continue  # 跳过
                for e2 in edges:  # 边 2
                    if e1["o"] == e2["s"] and e2["p"] == e1["p"]:  # 首尾相接且同谓词
                        candidate = (e1["s"], e1["p"], e2["o"])  # 候选新边
                        if not any((x["s"], x["p"], x["o"]) == candidate for x in edges + new_edges):  # 去重
                            new_edges.append({"s": e1["s"], "p": e1["p"], "o": e2["o"], "w": 1.0})  # 加入
            if not new_edges:  # 稳定
                break  # 结束
            edges.extend(new_edges)  # 合并
            self.edges.extend(new_edges)  # 写回
            added += len(new_edges)  # 计数
        return added  # 返回

    def to_dict(self):  # 序列化给前端
        """返回节点与边，前端可用 SVG / Canvas 画图。"""
        return {"nodes": list(self.nodes.values()), "edges": self.edges}  # 字典


# ---------------------------------------------------------------------------
# 七、因果推断：后门调整、倾向得分、ATE
# ---------------------------------------------------------------------------


def backdoor_adjustment(rows, treatment, outcome, confounders, treated_value=1, control_value=0):  # 后门调整
    """按混杂变量分层，计算加权平均处理效应（ATE）。

    公式：ATE = Σ_z P(z) × [E(Y|T=1,z) - E(Y|T=0,z)]，
    这就是“后门准则”的落地实现，可消除混杂偏差。
    """
    strata = {}  # 分层表
    for row in rows:  # 遍历样本
        key = tuple(row.get(c) for c in confounders)  # 混杂变量取值组合
        strata.setdefault(key, []).append(row)  # 分组
    total = float(len(rows)) if rows else 1.0  # 总样本
    ate = 0.0  # 处理效应
    detail = []  # 每层明细
    for key, group in strata.items():  # 遍历层
        treated = [r[outcome] for r in group if r.get(treatment) == treated_value]  # 处理组结果
        control = [r[outcome] for r in group if r.get(treatment) == control_value]  # 对照组结果
        if not treated or not control:  # 缺少一组
            continue  # 无法估计
        effect = mean(treated) - mean(control)  # 层内效应
        weight = len(group) / total  # 层权重 P(z)
        ate += weight * effect  # 加权累加
        detail.append(
            {"stratum": list(key), "n": len(group), "effect": round(effect, 4), "weight": round(weight, 4)})  # 明细
    return {"ate": round(ate, 4), "strata": detail, "confounders": confounders}  # 返回


def propensity_scores(rows, treatment, covariates):  # 倾向得分
    """用逻辑回归估计 P(T=1|X)，返回每条样本的得分。"""
    x_rows = [[float(r.get(c, 0) or 0) for c in covariates] for r in rows]  # 协变量矩阵
    y = [int(r.get(treatment, 0)) for r in rows]  # 处理指示
    model = logistic_regression_fit(x_rows, y, epochs=300)  # 训练
    return [round(logistic_predict_proba(model, x), 4) for x in x_rows]  # 返回得分


# ---------------------------------------------------------------------------
# 八、时间序列：自回归预测、移动平均、异常检测
# ---------------------------------------------------------------------------


def ar_forecast(series, lags=3, steps=3):  # 自回归预测
    """用前 lags 个点做特征训练线性回归，递推预测未来 steps 步。"""
    series = [float(v) for v in series]  # 转浮点
    if len(series) <= lags + 1:  # 数据太少
        return {"forecast": [series[-1] if series else 0.0] * steps, "r2": 0.0, "residual_std": 0.0, "coef": []}  # 退化
    x_rows, y = [], []  # 训练集
    for i in range(lags, len(series)):  # 构造滞后特征
        x_rows.append(series[i - lags:i])  # 前 lags 个值
        y.append(series[i])  # 当前值
    model = linear_regression_fit(x_rows, y, ridge=1e-3)  # 岭回归，防止共线
    preds = [linear_regression_predict(model, x) for x in x_rows]  # 训练集预测
    from .mini_ai import r2_score  # 延迟导入，避免循环依赖（此处仅在函数内使用）
    residuals = [a - b for a, b in zip(y, preds)]  # 残差
    window = list(series[-lags:])  # 递推窗口
    forecast = []  # 预测结果
    for _ in range(steps):  # 逐步预测
        nxt = linear_regression_predict(model, window)  # 预测下一步
        forecast.append(round(nxt, 4))  # 记录
        window = window[1:] + [nxt]  # 窗口滑动
    return {"forecast": forecast, "r2": round(r2_score(y, preds), 4),
            "residual_std": round(math.sqrt(sum(r * r for r in residuals) / max(1, len(residuals))), 4),
            "coef": [round(w, 4) for w in model["w"]]}  # 返回


def moving_average(series, window=3):  # 移动平均
    """返回与输入等长的平滑序列（前 window-1 个点用已有数据平均）。"""
    out = []  # 结果
    for i in range(len(series)):  # 遍历
        start = max(0, i - window + 1)  # 窗口起点
        out.append(round(mean(series[start:i + 1]), 4))  # 窗口均值
    return out  # 返回


def zscore_anomalies(values, threshold=2.5):  # Z-Score 异常检测
    """返回 [(下标, 数值, z 分数)]。"""
    m = mean(values)  # 均值
    s = math.sqrt(sum((v - m) ** 2 for v in values) / max(1, len(values)))  # 标准差
    if s == 0:  # 无波动
        return []  # 无异常
    return [(i, v, round((v - m) / s, 3)) for i, v in enumerate(values) if abs((v - m) / s) >= threshold]  # 筛选


# ---------------------------------------------------------------------------
# 九、强化学习：网格世界与 Q-Learning
# ---------------------------------------------------------------------------


class GridWorld:  # 网格世界环境
    """状态为 (r,c)，动作 0 上 / 1 下 / 2 左 / 3 右；撞墙或障碍原地不动。"""

    def __init__(self, rows=6, cols=6, obstacles=None, start=(0, 0), goal=(5, 5), step_reward=-1.0,
                 goal_reward=20.0):  # 构造函数
        self.rows = rows  # 行数
        self.cols = cols  # 列数
        self.obstacles = set(obstacles or [])  # 障碍集合
        self.start = start  # 起点
        self.goal = goal  # 终点
        self.state = start  # 当前状态
        self.step_reward = step_reward  # 每步惩罚
        self.goal_reward = goal_reward  # 到达奖励

    def reset(self):  # 重置
        """回到起点并返回状态。"""
        self.state = self.start  # 复位
        return self.state  # 返回

    def moves(self):  # 合法动作
        """返回 [0,1,2,3]。"""
        return [0, 1, 2, 3]  # 四个动作

    def step(self, action):  # 执行动作
        """返回 (新状态, 奖励, 是否结束)。"""
        dr, dc = [(-1, 0), (1, 0), (0, -1), (0, 1)][action]  # 动作增量
        nr, nc = self.state[0] + dr, self.state[1] + dc  # 新坐标
        if not (0 <= nr < self.rows and 0 <= nc < self.cols) or (nr, nc) in self.obstacles:  # 越界或撞障碍
            nr, nc = self.state  # 原地不动
        self.state = (nr, nc)  # 更新状态
        if (nr, nc) == self.goal:  # 到达终点
            return self.state, self.goal_reward, True  # 返回终止信号
        return self.state, self.step_reward, False  # 普通一步


def q_learning(env, episodes=400, alpha=0.15, gamma=0.92, epsilon=0.15, max_steps=80, seed=9):  # 表格型 Q-Learning
    """训练并返回 {"Q","policy","rewards","success_rate"}。"""
    rnd = random.Random(seed)  # 固定随机
    Q = {}  # Q 表：{(状态, 动作): 值}
    rewards = []  # 每回合回报
    successes = 0  # 成功次数
    for _ in range(episodes):  # 回合循环
        state = env.reset()  # 重置环境
        total = 0.0  # 本回合回报
        for _ in range(max_steps):  # 单回合步数限制
            qs = [Q.get((state, a), 0.0) for a in env.moves()]  # 当前状态各动作价值
            if rnd.random() < epsilon:  # ε-贪婪探索
                action = rnd.choice(env.moves())  # 随机动作
            else:  # 利用
                best_val = max(qs)  # 最大 Q
                best_actions = [a for a, v in zip(env.moves(), qs) if v == best_val]  # 所有最优动作
                action = rnd.choice(best_actions)  # 随机打破平局
            nxt, reward, done = env.step(action)  # 与环境交互
            best_next = max(Q.get((nxt, a), 0.0) for a in env.moves())  # 下一状态最大 Q
            old = Q.get((state, action), 0.0)  # 旧 Q
            Q[(state, action)] = old + alpha * (reward + gamma * best_next - old)  # 时序差分更新
            state = nxt  # 前进
            total += reward  # 累加回报
            if done:  # 到达终点
                successes += 1  # 记成功
                break  # 结束回合
        rewards.append(round(total, 2))  # 记录
    policy = {}  # 贪心策略
    for (state, action), value in Q.items():  # 遍历 Q 表
        if state not in policy or value > policy[state][1]:  # 更优
            policy[state] = (action, value)  # 记录
    return {"Q": {("%s|%s" % k): round(v, 3) for k, v in Q.items()},
            "policy": {str(k): v[0] for k, v in policy.items()}, "rewards": rewards,
            "success_rate": round(successes / float(episodes), 3)}  # 返回


# ---------------------------------------------------------------------------
# 十、金融：均值-方差资产配置、排队论（分诊等待时间）
# ---------------------------------------------------------------------------


def mean_variance_allocate(expected_returns, cov, risk_aversion=2.0):  # 马科维茨组合
    """求解 max μᵀw - λ/2 wᵀΣw，返回归一化权重。"""
    n = len(expected_returns)  # 资产数
    if n == 0:  # 无资产
        return []  # 返回空
    a = [[cov[i][j] * risk_aversion for j in range(n)] for i in range(n)]  # λΣ
    for i in range(n):  # 加一点正则，保证可逆
        a[i][i] += 1e-6  # 对角线扰动
    w = solve_linear_system(a, list(expected_returns))  # 解 λΣw = μ
    if w is None:  # 奇异
        w = [1.0 / n] * n  # 等权兜底
    w = [max(0.0, v) for v in w]  # 不允许做空（教学场景更直观）
    s = sum(w) or 1.0  # 归一化因子
    return [round(v / s, 4) for v in w]  # 返回权重


def mmc_queue(arrival_rate, service_rate, servers=1):  # M/M/c 排队模型
    """返回平均等待时间、队长、利用率等指标，用于智能分诊的排队时间估算。"""
    lam = max(1e-9, float(arrival_rate))  # 到达率 λ
    mu = max(1e-9, float(service_rate))  # 单服务台服务率 μ
    c = max(1, int(servers))  # 服务台数量
    rho = lam / (c * mu)  # 利用率
    if rho >= 1:  # 系统不稳定
        return {"stable": False, "utilization": round(rho, 3), "wait_minutes": None, "queue_length": None}  # 返回不稳定
    # 计算 Erlang-C 公式中的 P0
    sum_terms = sum((lam / mu) ** k / math.factorial(k) for k in range(c))  # 求和项
    last = (lam / mu) ** c / (math.factorial(c) * (1 - rho))  # 最后一项
    p0 = 1.0 / (sum_terms + last)  # 空闲概率
    p_wait = last * p0  # 需要等待的概率（Erlang C）
    wq = p_wait / (c * mu - lam)  # 平均排队时间（小时）
    lq = lam * wq  # 平均队长
    return {  # 返回指标
        "stable": True,  # 稳定
        "utilization": round(rho, 3),  # 利用率
        "wait_minutes": round(wq * 60.0, 2),  # 平均等待（分钟）
        "queue_length": round(lq, 2),  # 平均队长
        "p_wait": round(p_wait, 3),  # 需要等待的概率
    }  # 结束


def allocate_expected_returns(mu, cov, risk_aversion=2.0):  # 组合风险收益评估
    """返回组合期望收益、方差、夏普比率（无风险利率按 2% 计）。"""
    w = mean_variance_allocate(mu, cov, risk_aversion)  # 最优权重
    ret = sum(wi * mi for wi, mi in zip(w, mu))  # 组合收益
    var = sum(w[i] * w[j] * cov[i][j] for i in range(len(w)) for j in range(len(w)))  # 组合方差
    sharpe = (ret - 0.02) / math.sqrt(var) if var > 0 else 0.0  # 夏普比率
    return {"weights": w, "return": round(ret, 4), "volatility": round(math.sqrt(var), 4),
            "sharpe": round(sharpe, 3)}  # 返回
