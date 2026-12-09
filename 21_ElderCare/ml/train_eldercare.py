# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本包含大量中文注释与中文语料，必须用 UTF-8 保存与读取。
"""
train_eldercare.py —— 智慧社区养老陪伴机器人的离线训练脚本。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_eldercare.py

本脚本一次训练两个模型：
1. 意图分类器：多项式朴素贝叶斯（Multinomial Naive Bayes）。
   - 训练数据由 data_seed/intents.json 中的普通话与方言式说法合成；
   - 合成时加入前缀、语气词与轻微错字，模拟老人说话含糊、语音识别出错的情况；
   - 特征为 app/core/nlp.tokenize 产生的中文单字 + 二元组 + 英文单词；
   - 输出每个类别的对数先验与对数似然，运行时用 log-sum-exp 转成置信度。
2. 提醒策略：表格型 Q-Learning。
   - 状态 = 老人的服药依从性（低 / 中 / 高）；
   - 动作 = 3 个提醒时段 × 2 个提醒渠道 = 6 个动作；
   - 环境模拟“在偏好时段、偏好渠道提醒更容易被确认”的规律；
   - 训练后输出每个状态的最优动作，供后端给家属建议最佳提醒方式。

训练结果写入 models/：
- intent_nb.json       朴素贝叶斯权重（词表、对数先验、对数似然、标签）
- intent_meta.json     分类评估指标（准确率、混淆矩阵、每类 P/R/F1、高权重词）
- reminder_q.json      Q 表、动作定义与训练指标
- reminder_q_meta.json Q-Learning 评估摘要（便于前端展示）

为什么在构建期训练：
课程要求运行时完全离线、启动要快；训练放在构建阶段，EXE 只需加载 JSON 权重，
既避免启动时等待，也保证老师可以在没有训练环境时直接运行。
"""
from __future__ import annotations  # ↑ 延迟类型注解，兼容旧版本 Python 的类型写法。

import json  # ↑ 读取 intents / dialect_map，写出模型 JSON。
import math  # ↑ 计算对数、指数与归一化。
import os  # ↑ 拼接路径。
import random  # ↑ 合成数据与模拟环境的随机数（固定种子保证可复现）。
import re  # ↑ 清洗文本中的标点。
import sys  # ↑ 把项目根目录加入导入路径。
from collections import Counter, defaultdict  # ↑ 统计词频与类别计数。

# ↓ 项目根目录 = 本文件所在 ml 目录的上一级。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录插入 sys.path，保证可以直接导入 app.core。
sys.path.insert(0, ROOT)

from app.core import nlp  # noqa: E402  ↑ 复用平台已经测试过的分词、编辑距离实现。

# ↓ 种子数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录；不存在时创建。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 确保目录存在。
os.makedirs(MODEL_DIR, exist_ok=True)

# ↓ 全局随机种子：保证每次运行得到完全相同的合成数据与 Q 表，方便复现实验。
RANDOM_SEED = 42


def load_json(name: str) -> dict:
    """从 data_seed 读取 JSON 文件。"""
    # ↓ 拼接完整路径。
    path = os.path.join(SEED_DIR, name)
    # ↓ 以 UTF-8 打开，确保中文不乱码。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析并返回。
        return json.load(fh)


def build_normalizer(dialect: dict):
    """根据 dialect_map.json 构造文本归一化函数。

    为什么需要归一化：
    老人可能说“侬好”“药喫过了”“啥辰光喫药”，这些词与普通话写法不同；
    先把方言变体替换成规范词，再分词，分类器与模糊匹配才能共享同一套特征空间。
    """
    # ↓ 取出“规范词 → 变体列表”的词典。
    lexicon = dialect.get("lexicon", {})
    # ↓ 构造“变体 → 规范词”的反向表；同一变体若冲突，以更长的变体优先（见排序）。
    reverse = {}
    # ↓ 遍历每个规范词。
    for canonical, variants in lexicon.items():
        # ↓ 变体必须是列表。
        for variant in variants or []:
            # ↓ 只有非空字符串才登记。
            if isinstance(variant, str) and variant:
                # ↓ 记录反向映射。
                reverse[variant] = canonical
    # ↓ 按变体长度降序排列，避免“吃药”被更短的“药”先替换而破坏语义。
    ordered_variants = sorted(reverse.keys(), key=lambda item: (-len(item), item))
    # ↓ 前导语气词：例如“那个”“小助手”，只删除句首，避免误删句子中间的实词。
    fillers = list(dialect.get("leading_fillers", []))
    # ↓ 末尾语气词：例如“呀”“伐”，统一去掉，减少特征噪声。
    particles = list(dialect.get("trailing_particles", []))

    def normalize(text: str) -> str:
        """把一句方言式口语转换为规范、干净的文本。"""
        # ↓ 空值防御。
        text = str(text or "")
        # ↓ 英文统一小写，便于英文样本匹配。
        text = text.lower()
        # ↓ 逐个替换方言变体；长变体优先保证“啥辰光”先于“啥”被替换。
        for variant in ordered_variants:
            # ↓ 命中则替换成规范词。
            if variant in text:
                # ↓ 用规范词覆盖方言写法。
                text = text.replace(variant, reverse[variant])
        # ↓ 去掉标点与多余空白，只保留中文字符、英文字母、数字与下划线。
        text = re.sub(r"[^\u4e00-\u9fa5a-z0-9_]+", " ", text)
        # ↓ 合并连续空格并去掉首尾空白。
        text = re.sub(r"\s+", " ", text).strip()
        # ↓ 反复删除句首语气词；用一个有限循环防止异常数据造成死循环。
        for _ in range(6):
            # ↓ 标记本轮是否删除过。
            removed = False
            # ↓ 逐个检查前导词。
            for filler in fillers:
                # ↓ 只有非空且确实位于开头才删除。
                if filler and text.startswith(filler):
                    # ↓ 截掉前缀。
                    text = text[len(filler):].strip()
                    # ↓ 标记已删除，需要再检查一次（可能连续出现两个语气词）。
                    removed = True
                    # ↓ 一次只处理一个前缀，回到外层重新判断。
                    break
            # ↓ 本轮没有删除则结束。
            if not removed:
                break
        # ↓ 去掉句末语气词：只删除最后一个字符，并且仅当它在语气词表中。
        for _ in range(4):
            # ↓ 空串直接结束。
            if not text:
                break
            # ↓ 句末字符。
            last = text[-1]
            # ↓ 命中语气词才删除。
            if last in particles:
                # ↓ 截掉最后一个字符。
                text = text[:-1].strip()
            else:
                # ↓ 不是语气词则结束。
                break
        # ↓ 返回规范化文本。
        return text

    # ↓ 把反向表一起返回，训练脚本要用它统计方言覆盖数量。
    return normalize, reverse


def tokenize_text(text: str) -> list[str]:
    """把规范化文本转成模型特征：复用平台分词器并关闭停用词过滤。

    为什么关闭停用词过滤：
    意图分类里“不”“没”等否定词对区分“心情好/心情差”“吃药了/该吃药”非常关键，
    去掉后反而会损失判别信息；数据量小，保留停用词更稳妥。
    """
    # ↓ nlp.tokenize 会产出中文单字 + 二元组 + 英文单词。
    tokens = nlp.tokenize(text, remove_stopwords=False)
    # ↓ 只保留非空 token，避免空串进入词表。
    return [token for token in tokens if token]


def synthesize_dataset(intents: list[dict], normalize, rng: random.Random) -> tuple[list[tuple[str, str]], dict]:
    """由意图变体合成带标签语料。

    合成策略（每一步都模拟真实口语场景）：
    1. 原始普通话 / 方言说法；
    2. 加句首称呼（如“小助手，”“老伴儿，”）；
    3. 加句末语气词（如“呀”“伐”）；
    4. 轻微错字：随机删除一个字符或交换相邻两个字符，模拟语音识别错误。
    这样分类器见到的不是“死记硬背的标准句”，而是有噪声的口语，线上更稳。
    """
    # ↓ 合成后的样本列表：元素为 (文本, 意图 id)。
    samples: list[tuple[str, str]] = []
    # ↓ 统计每个意图的原始变体数量，写进元数据供报告使用。
    variant_counts = {}
    # ↓ 句首称呼池。
    prefixes = ["", "", "那个 ", "小助手 ", "你好 ", "我想问一下 ", "老伴儿 ", "老师傅 "]
    # ↓ 句末语气词池。
    suffixes = ["", "", "呀", "啊", "哦", "呢", "嘛", "咯", "伐", "啦"]
    # ↓ 遍历每个意图。
    for intent in intents:
        # ↓ 意图 id 作为标签。
        label = intent["id"]
        # ↓ 合并普通话与方言变体。
        variants = list(intent.get("variants_mandarin", [])) + list(intent.get("variants_dialect", []))
        # ↓ 去重但保持顺序。
        variants = list(dict.fromkeys([v for v in variants if v]))
        # ↓ 记录变体数量。
        variant_counts[label] = len(variants)
        # ↓ 每个变体生成若干条样本。
        for variant in variants:
            # ↓ 先加入原始句子（一定要保留标准写法）。
            samples.append((variant, label))
            # ↓ 再生成 12 条加噪样本。
            for _ in range(12):
                # ↓ 从原始句子开始。
                text = variant
                # ↓ 随机加一个句首称呼。
                prefix = rng.choice(prefixes)
                # ↓ 非空才拼接。
                if prefix:
                    text = prefix + text
                # ↓ 随机加一个句末语气词。
                suffix = rng.choice(suffixes)
                # ↓ 非空才拼接。
                if suffix:
                    text = text + suffix
                # ↓ 以 35% 概率模拟错字。
                if rng.random() < 0.35 and len(text) >= 3:
                    # ↓ 选择一个操作：0=删除字符，1=交换相邻字符。
                    op = rng.randint(0, 1)
                    # ↓ 随机位置，避免索引越界。
                    pos = rng.randint(1, len(text) - 1)
                    # ↓ 删除一个字符。
                    if op == 0:
                        text = text[:pos] + text[pos + 1:]
                    # ↓ 交换相邻两个字符（模拟输入/识别顺序错误）。
                    else:
                        chars = list(text)
                        chars[pos - 1], chars[pos] = chars[pos], chars[pos - 1]
                        text = "".join(chars)
                # ↓ 去掉合成后可能出现的多余空格。
                text = text.strip()
                # ↓ 非空才加入。
                if text:
                    samples.append((text, label))
    # ↓ 返回样本与统计。
    return samples, variant_counts


class MultinomialNB:
    """从零实现的多项式朴素贝叶斯分类器。

    公式：
    P(c|d) ∝ P(c) × Π P(t|c)^n_t
    P(t|c) = (count(t,c) + α) / (Σ_t count(t,c) + α|V|)
    对数形式把连乘变连加，避免浮点下溢：
    log P(c|d) = log P(c) + Σ n_t × log P(t|c)
    这里 α=0.35 做拉普拉斯平滑，既处理未见词，又不过度削弱强特征。
    """

    def __init__(self, alpha: float = 0.35):
        # ↓ 平滑系数。
        self.alpha = alpha
        # ↓ 类别顺序（排序后固定，保证 JSON 与运行时一致）。
        self.classes: list[str] = []
        # ↓ 词表顺序（训练语料中出现过的 token）。
        self.vocab: list[str] = []
        # ↓ token → 下标，推理时快速定位。
        self.vocab_index: dict[str, int] = {}
        # ↓ 每个类别的对数先验。
        self.log_prior: list[float] = []
        # ↓ 每个类别的对数似然矩阵：类别 × 词表。
        self.log_likelihood: list[list[float]] = []

    def fit(self, docs: list[list[str]], labels: list[str]) -> "MultinomialNB":
        """在分词后的文档上训练。"""
        # ↓ 固定类别顺序，避免不同运行之间顺序漂移。
        self.classes = sorted(set(labels))
        # ↓ 统计词表：所有文档 token 的去重集合。
        vocab_set = set()
        # ↓ 逐文档收集 token。
        for tokens in docs:
            # ↓ 更新词表。
            vocab_set.update(tokens)
        # ↓ 排序后建立稳定索引。
        self.vocab = sorted(vocab_set)
        # ↓ token → 下标。
        self.vocab_index = {token: i for i, token in enumerate(self.vocab)}
        # ↓ 每个类别的 token 总计数。
        class_token_totals = [0] * len(self.classes)
        # ↓ 每个类别的文档数。
        class_doc_counts = [0] * len(self.classes)
        # ↓ 每个类别的 token 计数表。
        class_counts = [Counter() for _ in self.classes]
        # ↓ 遍历训练文档。
        for tokens, label in zip(docs, labels):
            # ↓ 类别下标。
            idx = self.classes.index(label)
            # ↓ 文档计数 +1。
            class_doc_counts[idx] += 1
            # ↓ 统计本文 token。
            counts = Counter(tokens)
            # ↓ 累加到类别计数表。
            class_counts[idx].update(counts)
            # ↓ 累加类别 token 总数。
            class_token_totals[idx] += sum(counts.values())
        # ↓ 训练文档总数。
        total_docs = sum(class_doc_counts)
        # ↓ 词表大小。
        vocab_size = max(1, len(self.vocab))
        # ↓ 计算对数先验。
        self.log_prior = [
            math.log((class_doc_counts[i] + 1.0) / (total_docs + len(self.classes)))
            for i in range(len(self.classes))
        ]
        # ↓ 计算每个类别的对数似然。
        self.log_likelihood = []
        # ↓ 逐类别。
        for i in range(len(self.classes)):
            # ↓ 分母：类别 token 总数 + α × 词表大小（平滑）。
            denominator = class_token_totals[i] + self.alpha * vocab_size
            # ↓ 当前类别的计数表。
            counts = class_counts[i]
            # ↓ 当前类别的似然向量。
            row = []
            # ↓ 逐词计算。
            for token in self.vocab:
                # ↓ 拉普拉斯平滑后的概率。
                probability = (counts.get(token, 0) + self.alpha) / denominator
                # ↓ 取对数。
                row.append(math.log(probability))
            # ↓ 追加到矩阵。
            self.log_likelihood.append(row)
        # ↓ 返回自身，便于链式调用。
        return self

    def predict_log_proba(self, tokens: list[str]) -> list[float]:
        """返回一条文档在每个类别上的未归一化对数分数。"""
        # ↓ 以对数先验作为初始分数。
        scores = list(self.log_prior)
        # ↓ 统计文档中出现的 token 次数（未登录词直接忽略）。
        counts = Counter(tokens)
        # ↓ 逐个 token 累加计数 × 对数似然。
        for token, count in counts.items():
            # ↓ 查词表下标。
            idx = self.vocab_index.get(token)
            # ↓ 未登录词跳过：它对所有类别贡献相同，不影响排序。
            if idx is None:
                continue
            # ↓ 逐类别累加。
            for class_index in range(len(self.classes)):
                # ↓ 多项式 NB 使用词频而非 0/1。
                scores[class_index] += count * self.log_likelihood[class_index][idx]
        # ↓ 返回分数。
        return scores

    def predict_proba(self, tokens: list[str]) -> list[float]:
        """用 log-sum-exp 把对数分数转成概率，避免数值下溢。"""
        # ↓ 原始对数分数。
        scores = self.predict_log_proba(tokens)
        # ↓ 减去最大值，保证 exp 不溢出。
        max_score = max(scores)
        # ↓ 计算指数。
        exps = [math.exp(score - max_score) for score in scores]
        # ↓ 归一化因子。
        total = sum(exps) or 1.0
        # ↓ 返回概率列表（与 classes 顺序一致）。
        return [value / total for value in exps]

    def predict(self, tokens: list[str]) -> str:
        """返回概率最大的类别。"""
        # ↓ 概率。
        probs = self.predict_proba(tokens)
        # ↓ 最大下标。
        best = max(range(len(probs)), key=lambda i: probs[i])
        # ↓ 返回类别名。
        return self.classes[best]


def evaluate(model: MultinomialNB, docs: list[list[str]], labels: list[str]) -> dict:
    """在测试集上计算准确率、混淆矩阵与每类 P/R/F1。"""
    # ↓ 类别列表。
    classes = model.classes
    # ↓ 混淆矩阵：行=真实类别，列=预测类别。
    matrix = [[0 for _ in classes] for _ in classes]
    # ↓ 逐测试样本预测。
    for tokens, truth in zip(docs, labels):
        # ↓ 预测类别。
        prediction = model.predict(tokens)
        # ↓ 真实下标。
        truth_index = classes.index(truth)
        # ↓ 预测下标。
        pred_index = classes.index(prediction)
        # ↓ 矩阵计数 +1。
        matrix[truth_index][pred_index] += 1
    # ↓ 正确数量。
    correct = sum(matrix[i][i] for i in range(len(classes)))
    # ↓ 总数量。
    total = sum(sum(row) for row in matrix)
    # ↓ 准确率。
    accuracy = correct / max(1, total)
    # ↓ 每类指标。
    per_class = {}
    # ↓ 逐类别计算。
    for i, name in enumerate(classes):
        # ↓ 真实为该类的总数。
        support = sum(matrix[i])
        # ↓ 预测为该类的总数。
        predicted_total = sum(matrix[r][i] for r in range(len(classes)))
        # ↓ 真正例。
        true_positive = matrix[i][i]
        # ↓ 精确率。
        precision = true_positive / predicted_total if predicted_total else 0.0
        # ↓ 召回率。
        recall = true_positive / support if support else 0.0
        # ↓ F1。
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        # ↓ 保存并保留四位小数。
        per_class[name] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }
    # ↓ 宏平均 F1。
    macro_f1 = sum(item["f1"] for item in per_class.values()) / max(1, len(per_class))
    # ↓ 返回评估结果。
    return {
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "confusion": matrix,
        "per_class": per_class,
        "total": total,
    }


def top_tokens(model: MultinomialNB, top_k: int = 8) -> dict:
    """为每个类别列出最具判别力的 token（对数似然减去各类平均）。

    这样前端可以展示“模型为什么认为是吃药意图：药、吃、提醒”等依据，
    满足课程对可解释性的要求。
    """
    # ↓ 结果字典。
    result = {}
    # ↓ 类别数量。
    class_count = len(model.classes)
    # ↓ 逐类别。
    for i, name in enumerate(model.classes):
        # ↓ 计算该类别相对其它类别的平均对数似然差。
        scored = []
        # ↓ 逐词。
        for j, token in enumerate(model.vocab):
            # ↓ 其它类别的平均对数似然。
            others = sum(model.log_likelihood[k][j] for k in range(class_count) if k != i) / max(1, class_count - 1)
            # ↓ 判别力 = 本类 - 其它类平均。
            scored.append((token, model.log_likelihood[i][j] - others))
        # ↓ 按判别力降序取前 k 个。
        scored.sort(key=lambda item: -item[1])
        # ↓ 只保留 token 与分数。
        result[name] = [{"token": token, "score": round(score, 3)} for token, score in scored[:top_k]]
    # ↓ 返回。
    return result


# ------------------------------ Q-Learning ------------------------------

# ↓ 动作定义：3 个时段 × 2 个渠道，顺序必须与运行时一致。
POLICY_ACTIONS = [
    {"slot": "08:00", "channel": "voice", "label_en": "Morning voice reminder", "label_zh": "早晨语音提醒"},
    {"slot": "12:30", "channel": "voice", "label_en": "Noon voice reminder", "label_zh": "中午语音提醒"},
    {"slot": "19:30", "channel": "voice", "label_en": "Evening voice reminder", "label_zh": "傍晚语音提醒"},
    {"slot": "08:00", "channel": "call", "label_en": "Morning family call", "label_zh": "早晨家属电话"},
    {"slot": "12:30", "channel": "call", "label_en": "Noon family call", "label_zh": "中午家属电话"},
    {"slot": "19:30", "channel": "call", "label_en": "Evening family call", "label_zh": "傍晚家属电话"},
]
# ↓ 状态定义：依从性从低到高。
POLICY_STATES = [
    {"key": "0", "label_en": "Low adherence", "label_zh": "依从性低"},
    {"key": "1", "label_en": "Medium adherence", "label_zh": "依从性中"},
    {"key": "2", "label_en": "High adherence", "label_zh": "依从性高"},
]


class ReminderEnv:
    """模拟老人对提醒反馈的环境（单步决策 + 依从性状态转移）。

    为什么这样建模：
    现实中没有真实老人的大量交互数据，因此用一个“可解释的模拟器”：
    - 每位虚拟老人有一个隐藏的偏好时段与偏好渠道；
    - 依从性越高，越容易确认提醒；
    - 在偏好时段、偏好渠道提醒，确认概率更高；
    - 用电话打扰休息中的老人会得到负奖励（模拟反感）。
    Q-Learning 在多次随机模拟中学习“哪种时段+渠道组合长期回报最高”。
    """

    def __init__(self, rng: random.Random, preferred_slot: int = 0, preferred_channel: str = "voice"):
        # ↓ 保存随机数生成器，保证可复现。
        self.rng = rng
        # ↓ 隐藏偏好时段：0=早晨，1=中午，2=傍晚；训练期间固定，代表“这一位老人”的长期习惯。
        self.preferred_slot = preferred_slot
        # ↓ 隐藏偏好渠道：voice 或 call；同样固定，Q 学习才能收敛到这位老人的偏好。
        self.preferred_channel = preferred_channel
        # ↓ 当前状态（依从性）。
        self.state = 1
        # ↓ 当前回合已走步数。
        self.steps = 0

    def reset(self) -> str:
        """重置一个回合：只重置依从性与步数，保留老人的长期偏好。

        为什么保留偏好：若每个回合都随机换偏好，Q 表只能学到“平均最优”，
        无法体现“学习这位老人喜欢什么时间、什么渠道”，学习曲线也看不出提升。
        """
        # ↓ 依从性从 1 开始（中等）。
        self.state = 1
        # ↓ 步数清零。
        self.steps = 0
        # ↓ 返回状态字符串（Q 表键）。
        return str(self.state)

    def step(self, action: int):
        """执行动作，返回 (next_state, reward, done, info)。

        模拟规律（可解释、可复现）：
        - 依从性越高，越容易确认提醒；
        - 在老人偏好的时段、偏好渠道提醒，确认概率更高；
        - 依从性低时，傍晚的一通家属电话更能把老人“唤醒”；
        - 依从性低时，早晨的语音提醒容易被忽略；
        - 午休时段打电话会打扰老人，概率与奖励都降低。
        """
        # ↓ 动作定义。
        spec = POLICY_ACTIONS[action]
        # ↓ 动作时段下标（0/1/2）。
        slot_index = ["08:00", "12:30", "19:30"].index(spec["slot"])
        # ↓ 确认概率的基础值随依从性提高。
        probability = 0.30 + 0.25 * self.state
        # ↓ 时段匹配加分；不匹配略有惩罚（老人不在状态）。
        probability += 0.30 if slot_index == self.preferred_slot else -0.08
        # ↓ 渠道匹配加分。
        probability += 0.18 if spec["channel"] == self.preferred_channel else 0.0
        # ↓ 依从性低时，傍晚家属电话更有效（模拟家人督促的作用）。
        if self.state == 0 and slot_index == 2 and spec["channel"] == "call":
            probability += 0.25
        # ↓ 依从性低时，早晨语音容易被忽略。
        if self.state == 0 and slot_index == 0 and spec["channel"] == "voice":
            probability -= 0.10
        # ↓ 午休时间打电话额外扣分（模拟反感）。
        if slot_index == 1 and spec["channel"] == "call":
            probability -= 0.20
        # ↓ 概率夹在合理区间，避免 0 或 1 导致无法学习。
        probability = max(0.05, min(0.97, probability))
        # ↓ 按概率采样是否确认。
        acknowledged = self.rng.random() < probability
        # ↓ 基础奖励：确认 +1，未确认 -0.35。
        reward = 1.0 if acknowledged else -0.35
        # ↓ 电话渠道打扰休息额外惩罚。
        if slot_index == 1 and spec["channel"] == "call":
            reward -= 0.15
        # ↓ 计算下一个依从性状态：成功更容易上升，失败可能下降。
        if acknowledged:
            # ↓ 60% 概率提升一级，最高为 2。
            next_state = min(2, self.state + (1 if self.rng.random() < 0.60 else 0))
        else:
            # ↓ 50% 概率下降一级，最低为 0。
            next_state = max(0, self.state - (1 if self.rng.random() < 0.50 else 0))
        # ↓ 步数 +1。
        self.steps += 1
        # ↓ 每回合 10 天，模拟一段时间的坚持。
        done = self.steps >= 10
        # ↓ 更新内部状态。
        self.state = next_state
        # ↓ 返回四元组，兼容平台的 QLearning.train 接口。
        return str(next_state), reward, done, {
            "success": acknowledged,
            "probability": round(probability, 3),
            "slot": spec["slot"],
            "channel": spec["channel"],
        }


class TabularQLearning:
    """与 app/core/rl.py 等价的轻量 Q-Learning，便于在训练脚本内直接记录策略指标。

    公式：Q(s,a) ← Q(s,a) + α [r + γ max_a' Q(s',a') - Q(s,a)]
    """

    def __init__(self, n_actions: int, alpha: float = 0.25, gamma: float = 0.90,
                 epsilon: float = 0.25, epsilon_decay: float = 0.995, min_epsilon: float = 0.03,
                 rng: random.Random | None = None):
        # ↓ 动作数量。
        self.n_actions = n_actions
        # ↓ 学习率。
        self.alpha = alpha
        # ↓ 折扣因子。
        self.gamma = gamma
        # ↓ 当前探索率。
        self.epsilon = epsilon
        # ↓ 每回合衰减。
        self.epsilon_decay = epsilon_decay
        # ↓ 最小探索率。
        self.min_epsilon = min_epsilon
        # ↓ 随机数。
        self.rng = rng or random.Random(RANDOM_SEED)
        # ↓ 稀疏 Q 表：状态键 → 动作价值列表。
        self.q: dict[str, list[float]] = defaultdict(lambda: [0.0] * n_actions)

    def choose(self, state: str, explore: bool = True) -> int:
        """ε-贪婪选择动作。"""
        # ↓ 探索：随机动作。
        if explore and self.rng.random() < self.epsilon:
            # ↓ 随机下标。
            return self.rng.randrange(self.n_actions)
        # ↓ 利用：取 Q 值最大的动作。
        values = self.q[state]
        # ↓ 最大值。
        best = max(values)
        # ↓ 平局随机打破，避免总是选第一个。
        best_actions = [i for i, value in enumerate(values) if abs(value - best) < 1e-12]
        # ↓ 随机选一个最优动作。
        return self.rng.choice(best_actions)

    def update(self, state: str, action: int, reward: float, next_state: str, done: bool) -> float:
        """执行一次 Q 更新，返回 TD 误差。"""
        # ↓ 当前值。
        current = self.q[state][action]
        # ↓ 目标值：终止状态没有未来收益。
        target = reward + (0.0 if done else self.gamma * max(self.q[next_state]))
        # ↓ TD 误差。
        td_error = target - current
        # ↓ 更新。
        self.q[state][action] = current + self.alpha * td_error
        # ↓ 返回误差。
        return td_error

    def decay(self) -> None:
        """衰减探索率。"""
        # ↓ 指数衰减并保底。
        self.epsilon = max(self.min_epsilon, self.epsilon * self.epsilon_decay)


def train_policy(episodes: int = 600) -> dict:
    """训练提醒策略并评估。"""
    # ↓ 使用独立随机数，避免与数据合成互相影响。
    rng = random.Random(RANDOM_SEED)
    # ↓ 环境。
    env = ReminderEnv(rng)
    # ↓ 学习器。
    agent = TabularQLearning(len(POLICY_ACTIONS), rng=rng)
    # ↓ 每回合总回报。
    episode_rewards = []
    # ↓ 每回合成功次数。
    episode_success = []
    # ↓ 训练回合。
    for _ in range(episodes):
        # ↓ 重置环境。
        state = env.reset()
        # ↓ 累计回报。
        total = 0.0
        # ↓ 成功计数。
        success = 0
        # ↓ 每回合 10 步。
        for _step in range(10):
            # ↓ 选动作。
            action = agent.choose(state)
            # ↓ 与环境交互。
            next_state, reward, done, info = env.step(action)
            # ↓ Q 更新。
            agent.update(state, action, reward, next_state, done)
            # ↓ 状态转移。
            state = next_state
            # ↓ 累计回报。
            total += reward
            # ↓ 成功计数。
            success += 1 if info["success"] else 0
            # ↓ 提前结束（理论上 10 步才结束）。
            if done:
                break
        # ↓ 记录。
        episode_rewards.append(total)
        episode_success.append(success / 10.0)
        # ↓ 衰减探索率。
        agent.decay()

    # ↓ 前 50 回合与后 50 回合的平均值，展示学习效果。
    first_reward = sum(episode_rewards[:50]) / 50
    last_reward = sum(episode_rewards[-50:]) / 50
    first_success = sum(episode_success[:50]) / 50
    last_success = sum(episode_success[-50:]) / 50

    # ↓ 用学到的贪心策略再模拟 200 天，与随机策略对比。
    def simulate(policy: str) -> tuple[float, float]:
        """模拟评估：policy=greedy 时使用 Q 表，random 时随机动作。"""
        # ↓ 使用新环境，避免偏好被训练过程影响。
        test_env = ReminderEnv(random.Random(RANDOM_SEED + 7))
        # ↓ 累计奖励与成功。
        total_reward = 0.0
        total_success = 0
        # ↓ 200 个回合。
        for _ in range(200):
            # ↓ 重置。
            current = test_env.reset()
            # ↓ 10 步。
            for _step in range(10):
                # ↓ 贪心或随机。
                if policy == "greedy":
                    action = agent.choose(current, explore=False)
                else:
                    action = test_env.rng.randrange(len(POLICY_ACTIONS))
                # ↓ 交互。
                current, reward, done, info = test_env.step(action)
                # ↓ 累计。
                total_reward += reward
                total_success += 1 if info["success"] else 0
                # ↓ 结束。
                if done:
                    break
        # ↓ 返回平均每回合奖励与成功率。
        return total_reward / 200, total_success / 2000

    # ↓ 评估两种策略。
    greedy_reward, greedy_success = simulate("greedy")
    random_reward, random_success = simulate("random")

    # ↓ 每个状态的最优动作。
    best_actions = {}
    # ↓ 逐状态。
    for state in POLICY_STATES:
        # ↓ 动作价值。
        values = agent.q[state["key"]]
        # ↓ 最优下标。
        best = max(range(len(values)), key=lambda i: values[i])
        # ↓ 记录。
        best_actions[state["key"]] = {
            "action": best,
            "slot": POLICY_ACTIONS[best]["slot"],
            "channel": POLICY_ACTIONS[best]["channel"],
            "value": round(values[best], 4),
            "label_en": POLICY_ACTIONS[best]["label_en"],
            "label_zh": POLICY_ACTIONS[best]["label_zh"],
        }

    # ↓ 构造 Q 表 JSON（键必须是字符串，便于持久化）。
    q_table = {
        state["key"]: [round(value, 4) for value in agent.q[state["key"]]]
        for state in POLICY_STATES
    }
    # ↓ 返回完整结果。
    return {
        "n_actions": len(POLICY_ACTIONS),
        "actions": POLICY_ACTIONS,
        "states": POLICY_STATES,
        "q": q_table,
        "metrics": {
            "episodes": episodes,
            "episode_length": 10,
            "first_50_avg_reward": round(first_reward, 4),
            "last_50_avg_reward": round(last_reward, 4),
            "first_50_success_rate": round(first_success, 4),
            "last_50_success_rate": round(last_success, 4),
            "greedy_eval_avg_reward": round(greedy_reward, 4),
            "greedy_eval_success_rate": round(greedy_success, 4),
            "random_eval_avg_reward": round(random_reward, 4),
            "random_eval_success_rate": round(random_success, 4),
            "final_epsilon": round(agent.epsilon, 4),
            "alpha": agent.alpha,
            "gamma": agent.gamma,
        },
        "best_actions": best_actions,
    }


def main() -> None:
    """训练入口：合成数据 → 训练 NB → 评估 → 训练 Q → 保存全部产物。"""
    # ↓ 固定随机种子，保证可复现。
    random.seed(RANDOM_SEED)
    # ↓ 创建独立随机数对象。
    rng = random.Random(RANDOM_SEED)
    # ↓ 读取意图库。
    intent_data = load_json("intents.json")
    # ↓ 读取方言映射。
    dialect_data = load_json("dialect_map.json")
    # ↓ 意图列表。
    intents = intent_data.get("intents", [])
    # ↓ 构造归一化函数。
    normalize, reverse_map = build_normalizer(dialect_data)
    # ↓ 合成带标签样本。
    raw_samples, variant_counts = synthesize_dataset(intents, normalize, rng)
    # ↓ 去重：同一 (文本, 标签) 只保留一次，避免评估泄漏。
    unique = {}
    # ↓ 遍历样本。
    for text, label in raw_samples:
        # ↓ 以 (文本, 标签) 为键去重。
        unique[(text, label)] = True
    # ↓ 转回列表。
    samples = list(unique.keys())
    # ↓ 打乱，避免同类样本连续排列影响分层切分前的顺序。
    rng.shuffle(samples)

    # ↓ 按类别分组，做分层切分，保证测试集覆盖所有意图。
    by_label = defaultdict(list)
    # ↓ 分组。
    for text, label in samples:
        by_label[label].append((text, label))
    # ↓ 训练与测试集合。
    train_samples = []
    test_samples = []
    # ↓ 逐类别切分。
    for label, items in by_label.items():
        # ↓ 该类别内打乱（使用同一个 rng 保证可复现）。
        rng.shuffle(items)
        # ↓ 75% 训练。
        cut = max(1, int(len(items) * 0.75))
        # ↓ 追加。
        train_samples.extend(items[:cut])
        # ↓ 剩余测试。
        test_samples.extend(items[cut:])
    # ↓ 再次打乱训练集。
    rng.shuffle(train_samples)

    # ↓ 训练文档分词（先归一化，再分词）。
    train_docs = [tokenize_text(normalize(text)) for text, _label in train_samples]
    # ↓ 训练标签。
    train_labels = [label for _text, label in train_samples]
    # ↓ 测试文档分词。
    test_docs = [tokenize_text(normalize(text)) for text, _label in test_samples]
    # ↓ 测试标签。
    test_labels = [label for _text, label in test_samples]

    # ↓ 训练朴素贝叶斯。
    model = MultinomialNB(alpha=0.35).fit(train_docs, train_labels)
    # ↓ 评估。
    metrics = evaluate(model, test_docs, test_labels)
    # ↓ 计算高权重词。
    informative = top_tokens(model, top_k=8)

    # ↓ 类别标签（中英文），供前端展示。
    labels = {
        intent["id"]: {
            "en": intent.get("label_en", intent["id"]),
            "zh": intent.get("label_zh", intent["id"]),
            "risk": bool(intent.get("risk", False)),
        }
        for intent in intents
    }
    # ↓ 保存 NB 模型。
    nb_payload = {
        "model": "multinomial_naive_bayes",
        "version": "1.0",
        "alpha": model.alpha,
        "tokenizer": "dialect_normalize + nlp.tokenize(remove_stopwords=False)",
        "classes": model.classes,
        "labels": labels,
        "vocab": model.vocab,
        "log_prior": [round(value, 6) for value in model.log_prior],
        "log_likelihood": [[round(value, 6) for value in row] for row in model.log_likelihood],
        "accuracy": metrics["accuracy"],
        "macro_f1": metrics["macro_f1"],
        "train_size": len(train_samples),
        "test_size": len(test_samples),
        "dataset_size": len(samples),
        "top_tokens": informative,
    }
    # ↓ 写出模型文件（UTF-8、不转义中文）。
    with open(os.path.join(MODEL_DIR, "intent_nb.json"), "w", encoding="utf-8") as fh:
        json.dump(nb_payload, fh, ensure_ascii=False, separators=(",", ":"))
    # ↓ 保存评估元数据。
    meta_payload = {
        "model": "multinomial_naive_bayes",
        "classes": model.classes,
        "labels": labels,
        "metrics": metrics,
        "train_size": len(train_samples),
        "test_size": len(test_samples),
        "dataset_size": len(samples),
        "variant_counts": variant_counts,
        "dialect_variants": len(reverse_map),
        "top_tokens": informative,
        "notes": "Synthetic utterances include prefixes, sentence-final particles and character noise to mimic dialect speech and ASR errors.",
    }
    # ↓ 写文件。
    with open(os.path.join(MODEL_DIR, "intent_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta_payload, fh, ensure_ascii=False, indent=2)

    # ↓ 训练提醒策略。
    policy = train_policy(episodes=600)
    # ↓ 保存 Q 表（字段兼容 app/core/rl.py 的 load 方法）。
    with open(os.path.join(MODEL_DIR, "reminder_q.json"), "w", encoding="utf-8") as fh:
        json.dump(policy, fh, ensure_ascii=False, indent=2)
    # ↓ 保存策略摘要。
    policy_meta = {
        "model": "tabular_q_learning",
        "states": policy["states"],
        "actions": policy["actions"],
        "metrics": policy["metrics"],
        "best_actions": policy["best_actions"],
        "notes": "Simulated environment: hidden preferred slot/channel, adherence state moves up after acknowledgement and down after misses.",
    }
    # ↓ 写文件。
    with open(os.path.join(MODEL_DIR, "reminder_q_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(policy_meta, fh, ensure_ascii=False, indent=2)

    # ↓ 在终端打印关键指标，便于老师或开发者快速核对。
    print("=" * 66)
    print("ElderCare training finished")
    print("intent samples:", len(samples), "| train:", len(train_samples), "| test:", len(test_samples))
    print("intent accuracy:", metrics["accuracy"], "| macro F1:", metrics["macro_f1"])
    print("classes:", ", ".join(model.classes))
    print("q-learning last-50 reward:", policy["metrics"]["last_50_avg_reward"], "| success:",
          policy["metrics"]["last_50_success_rate"])
    print("greedy eval reward:", policy["metrics"]["greedy_eval_avg_reward"], "| random eval:",
          policy["metrics"]["random_eval_avg_reward"])
    print("models written to:", MODEL_DIR)
    print("=" * 66)


# ↓ 只有直接运行脚本时才训练，被其它模块导入时不会产生副作用。
if __name__ == "__main__":
    # ↓ 调用入口。
    main()
