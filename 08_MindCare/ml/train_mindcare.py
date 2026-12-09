# -*- coding: utf-8 -*-
# ↑ 编码声明：本脚本包含大量中英文混排的语料与中文注释，必须使用 UTF-8。
"""
train_mindcare.py —— MindCare 的情感分类与风险分级模型训练脚本。

本脚本完成三件互相关联的工作：
1. 用模板合成带标签的中英文语料（情感：positive / neutral / negative；风险：low / medium / high）；
2. 训练三个模型并保存可解释的权重：
   - 线性支持向量机（LinearSVM，合页损失 + SGD，用于情感三分类）；
   - 多项式朴素贝叶斯（Multinomial Naive Bayes，拉普拉斯平滑，作为情感的第二视角）；
   - CART 决策树（Gini 不纯度，用于风险分级，可导出成前端可画、可审计的树结构）；
3. 把词表、词典特征、标准化参数、权重、混淆矩阵与准确率写入 models/*.json，
   运行时 app/domain.py 只加载这些 JSON 做推理，不再依赖训练脚本。

为什么把特征工程也固化到 vectorizer.json：
训练与推理必须使用完全相同的特征顺序、词典和缩放方式，否则模型精度会凭空下降。
把词典与词表保存成单一事实来源，domain.py 只按 JSON 复现同样的计算，训练/推理不会漂移。

运行方式（项目根目录）：
C:\\Users\\Happy\\py312\\python.exe ml\\train_mindcare.py
"""
from __future__ import annotations  # ↑ 延迟类型注解，避免 Python 3.12 在导入期求值注解。

import json  # ↑ 把模型权重与指标写成 JSON，便于打包与人工检查。
import math  # ↑ log1p 与对数似然计算。
import os  # ↑ 路径拼接与目录创建。
import re  # ↑ 英文短语按单词边界匹配，避免 "die" 命中 "diet"。
import sys  # ↑ 把项目根加入模块搜索路径，才能 import app.core。
from collections import Counter  # ↑ 统计词频与文档频率。
from datetime import datetime, timezone  # ↑ 记录训练时间（UTC，跨时区可读）。

# ↓ 项目根目录：本文件位于 <root>/ml/train_mindcare.py，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根插入 sys.path 最前面，保证无论从哪个工作目录运行都能找到 app 包。
if ROOT not in sys.path:
    # ↓ 插入路径。
    sys.path.insert(0, ROOT)

# ↓ 第三方数值库：平台所有算法都以 NumPy 数组为输入输出。
import numpy as np
# ↓ 平台自带的经典机器学习算法（SVM、逻辑回归、决策树、评估函数）。
from app.core import ml
# ↓ 平台自带的中英文分词与情感词典，训练与推理都复用同一套实现。
from app.core import nlp

# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 种子数据目录（本脚本不读取，但保留路径便于将来对齐语料）。
SEED_DIR = os.path.join(ROOT, "data_seed")

# ============================================================
# 一、词典特征：所有模型共享的可解释信号
# ============================================================

# ↓ 词典分组：每一组统计“命中次数”，既用于风险决策树，也作为情感模型的附加特征。
#   为什么手工词典仍然重要：在只有数百条合成样本的情况下，纯词袋容易学到表面搭配；
#   把危机、绝望、自我否定等强信号显式编码，模型在小样本下更稳，也更容易向老师解释。
LEXICON = {
    # ↓ 明确的自伤/自杀表达：规则层与模型都会使用；规则层拥有最高优先级。
    "crisis": [
        "kill myself", "killing myself", "suicide", "suicidal", "end my life", "ending my life",
        "want to die", "wanna die", "wish i was dead", "wish i were dead", "better off dead",
        "hurt myself", "self-harm", "self harm", "cut myself", "cutting myself", "no reason to live",
        "can't go on", "cannot go on", "don't want to live", "do not want to live", "take my life",
        "don't want to be here", "do not want to be here", "don't want to be here anymore",
        "overdose", "hang myself", "jump off", "ending it all", "disappear forever", "stay safe",
        "自杀", "自残", "想死", "不想活", "活不下去", "结束生命", "伤害自己", "割腕", "跳楼",
        "安眠药", "了结自己", "轻生", "寻死", "一了百了", "不想活了", "离开这个世界", "消失算了",
        "活着没意思", "想结束",
    ],
    # ↓ 绝望感：与风险 medium 高度相关。
    "hopeless": [
        "hopeless", "no hope", "nothing will change", "no point", "pointless", "give up",
        "can't take it", "cannot take it", "falling apart", "breaking down", "trapped",
        "绝望", "没有希望", "没意义", "没有意义", "撑不下去", "受不了了", "崩溃", "放弃",
        "看不到希望", "走投无路",
    ],
    # ↓ 自我否定：与抑郁、风险升级相关。
    "self_worth": [
        "worthless", "useless", "failure", "fail", "failing", "failed", "a loser",
        "not good enough", "hate myself", "ashamed of myself", "burden", "not enough",
        "guilty", "guilt", "shame", "pathetic", "inadequate",
        "废物", "没用", "失败者", "不够好", "讨厌自己", "丢人", "拖累", "自卑", "配不上",
        "一无是处", "内疚", "羞愧", "不够",
    ],
    # ↓ 焦虑与躯体化唤醒。
    "anxiety": [
        "anxious", "anxiety", "panic", "panicking", "panic attack", "worry", "worried",
        "nervous", "on edge", "overthinking", "racing thoughts", "scared", "afraid", "fear",
        "stress", "stressed", "overwhelmed", "overwhelming", "cannot focus", "can't focus",
        "焦虑", "紧张", "恐慌", "担心", "害怕", "心慌", "胡思乱想", "坐立不安", "压力大",
        "压力", "不安", "担忧", "慌",
    ],
    # ↓ 低落、抑郁体验。
    "sadness": [
        "sad", "sadness", "depressed", "depression", "crying", "cry", "tears", "empty",
        "numb", "miserable", "low mood", "unhappy", "heavy",
        "难过", "伤心", "抑郁", "哭", "空虚", "麻木", "低落", "痛苦", "心里难受", "沉重",
    ],
    # ↓ 睡眠问题：既是症状，也是可控的行为切入点。
    "sleep": [
        "insomnia", "can't sleep", "cannot sleep", "not sleeping", "awake all night",
        "nightmare", "nightmares", "exhausted", "tired", "sleepy", "no energy",
        "失眠", "睡不着", "熬夜", "做噩梦", "疲惫", "没力气", "睡不好", "整夜醒",
        "累", "困", "犯困",
    ],
    # ↓ 社交隔离与孤独。
    "isolation": [
        "lonely", "alone", "isolated", "no friends", "nobody understands", "withdrawn",
        "avoid people", "avoiding my friends", "disconnected", "abandoned", "left out",
        "孤独", "孤单", "没人理解", "孤立", "不想见人", "没有朋友", "一个人", "寂寞",
        "被抛弃",
    ],
    # ↓ 愤怒与关系冲突。
    "anger": [
        "angry", "anger", "furious", "frustrated", "irritated", "rage", "resentment",
        "生气", "愤怒", "烦死", "恼火", "委屈", "怨恨", "火大",
    ],
    # ↓ 积极词：帮助情感模型区分 positive。
    "positive": [
        "happy", "hopeful", "proud", "relieved", "calm", "grateful", "excited", "better",
        "good day", "good", "accomplished", "safe", "settled", "appreciate", "enjoy",
        "relax", "recharged", "connected", "laugh", "looking forward", "productive",
        "supported", "energy", "understood",
        "开心", "希望", "自豪", "轻松", "平静", "感激", "兴奋", "好多了", "有成就感",
        "安心", "享受", "放松", "期待", "不错",
    ],
    # ↓ 否定词：供情感模型与解释使用（例如 "not good"）。
    "negation": [
        "not", "never", "no", "none", "nothing", "can't", "cannot", "don't", "doesn't",
        "didn't", "isn't", "won't", "不", "没", "没有", "别", "未", "无法", "不能",
    ],
    # ↓ 求助意愿：出现时提示应主动提供资源。
    "help_seek": [
        "help", "therapy", "therapist", "counselor", "counselling", "counseling",
        "psychologist", "psychiatrist", "hotline", "support", "doctor",
        "求助", "心理咨询", "心理医生", "辅导员", "热线", "看医生", "帮助", "支持",
    ],
    # ↓ 学业压力：大学生最常见的触发场景之一。
    "academic": [
        "exam", "exams", "deadline", "thesis", "assignment", "grade", "grades", "gpa",
        "study", "studying", "presentation", "defense", "考试", "论文", "作业", "成绩",
        "绩点", "复习", "答辩", "汇报", "学业",
    ],
    # ↓ 躯体症状：焦虑/抑郁常以身体不适出现。
    "physical": [
        "headache", "stomach", "chest tight", "heart racing", "shaking", "appetite",
        "nausea", "dizzy", "头痛", "胃痛", "胸闷", "心跳快", "发抖", "食欲", "吃不下",
        "恶心", "头晕",
    ],
    # ↓ 人际关系：朋友、家人、伴侣、室友。
    "relationships": [
        "friend", "friends", "family", "parents", "mother", "father", "partner",
        "boyfriend", "girlfriend", "roommate", "breakup", "argument",
        "朋友", "家人", "父母", "妈妈", "爸爸", "对象", "室友", "分手", "吵架", "关系",
    ],
}

# ↓ 词典顺序决定特征向量前 14 维的顺序；JSON 里也会保存，推理端严格照此复现。
LEXICON_ORDER = [
    "crisis", "hopeless", "self_worth", "anxiety", "sadness", "sleep", "isolation",
    "anger", "positive", "negation", "help_seek", "academic", "physical", "relationships",
]

# ↓ 由词典计数派生出的四个综合特征：总痛苦度、风险组合、情感极性、无信号标记。
#   为什么需要派生特征：单看某一组词容易被“睡不着”这类中性描述带偏；
#   把多组信号相加或相减，能让线性模型与浅层决策树都更容易学到整体模式。
#   no_signal 专门标记“完全没有情绪词”的句子，帮助中性类在特征全零时保持稳定。
DERIVED_FEATURES = ["distress", "risk_combo", "polarity", "no_signal"]


def count_phrase(text_low: str, phrase: str) -> int:
    """统计一个短语在文本中的命中次数。

    为什么要区分中英文：
    - 英文短语必须按单词边界匹配，否则 "die" 会命中 "diet"、"useless" 的判断也会被干扰；
    - 中文没有空格分词，直接用子串计数即可，短语本身足够具体。
    """
    # ↓ 统一小写，避免大小写导致漏匹配。
    needle = phrase.lower()
    # ↓ 判断是否为“纯 ASCII 且有字母”的英文短语。
    if needle.isascii() and any(ch.isalpha() for ch in needle):
        # ↓ 用 \b 包裹并转义正则元字符（例如 can't 里的撇号无需转义但转义更安全）。
        pattern = r"\b" + re.escape(needle) + r"\b"
        # ↓ findall 返回所有命中，长度即次数。
        return len(re.findall(pattern, text_low))
    # ↓ 中文或混合短语：直接子串计数。
    return text_low.count(needle)


def lexicon_counts(text: str) -> list[float]:
    """返回 14 个词典组的命中次数（截断到 4），供特征拼接与派生计算复用。"""
    # ↓ 统一小写。
    low = (text or "").lower()
    # ↓ 结果列表。
    counts: list[float] = []
    # ↓ 按固定顺序逐组统计。
    for group in LEXICON_ORDER:
        # ↓ 组内累加。
        total = 0
        # ↓ 逐短语。
        for phrase in LEXICON[group]:
            # ↓ 计数。
            total += count_phrase(low, phrase)
        # ↓ 截断到 4，写入。
        counts.append(float(min(4, total)))
    # ↓ 返回。
    return counts


def derived_features(counts: list[float]) -> list[float]:
    """从词典计数计算综合信号。

    - distress：绝望、自我否定、低落、孤独、焦虑、睡眠六类信号之和，反映整体痛苦程度；
    - risk_combo：绝望 + 自我否定，这是风险升级最危险的两类认知；
    - polarity：积极词减去六类负向信号，为情感模型提供“净情感”方向；
    - no_signal：当所有情绪相关词典计数都为 0 时为 1，帮助模型把“今天去图书馆”判为中性。
    """
    # ↓ 用下标取值，下标顺序由 LEXICON_ORDER 固定。
    crisis = counts[LEXICON_ORDER.index("crisis")]
    # ↓ 绝望。
    hopeless = counts[LEXICON_ORDER.index("hopeless")]
    # ↓ 自我否定。
    self_worth = counts[LEXICON_ORDER.index("self_worth")]
    # ↓ 焦虑。
    anxiety = counts[LEXICON_ORDER.index("anxiety")]
    # ↓ 低落。
    sadness = counts[LEXICON_ORDER.index("sadness")]
    # ↓ 睡眠。
    sleep = counts[LEXICON_ORDER.index("sleep")]
    # ↓ 孤独。
    isolation = counts[LEXICON_ORDER.index("isolation")]
    # ↓ 愤怒。
    anger = counts[LEXICON_ORDER.index("anger")]
    # ↓ 积极。
    positive = counts[LEXICON_ORDER.index("positive")]
    # ↓ 总痛苦度：危机词权重加倍，因为它同时是安全信号与强烈负向情绪；截断到 10。
    distress = min(10.0, crisis * 2 + hopeless + self_worth + sadness + isolation + anxiety + sleep)
    # ↓ 风险组合，截断到 8。
    risk_combo = min(8.0, hopeless + self_worth)
    # ↓ 情感极性：正向减去负向（危机词权重加倍），允许为负。
    polarity = positive - (crisis * 2 + hopeless + self_worth + sadness + anxiety + anger + isolation)
    # ↓ 无信号标记：所有情绪相关词都为 0 时置 1。
    signal = crisis + hopeless + self_worth + anxiety + sadness + isolation + anger + positive
    # ↓ 三目表达式生成 0/1。
    no_signal = 1.0 if signal <= 0 else 0.0
    # ↓ 返回固定顺序。
    return [float(distress), float(risk_combo), float(polarity), float(no_signal)]


def featurize(text: str, tokens: list[str] | None = None) -> np.ndarray:
    """把一段文本转成固定长度的数值向量（词典 + 派生 + 词袋 TF）。

    训练与推理必须逐行一致，因此本函数是唯一的特征定义：
    1. 前 14 维：每个词典组的命中次数，截断到 4；
    2. 接着 4 维：distress、risk_combo、polarity、no_signal；
    3. 最后 |tokens| 维：词表内 token 的词频，除以文本 token 数再乘 10。
    不再使用文本长度、标点数量等弱特征，避免模型把“句子长短”误当成情绪或风险信号。
    """
    # ↓ 词典计数。
    counts = lexicon_counts(text)
    # ↓ 拼接派生特征。
    feats = counts + derived_features(counts)
    # ↓ 如果没传词表，只返回词典与派生特征（风险树使用这个版本）。
    if tokens is None:
        # ↓ 转成数组返回。
        return np.asarray(feats, dtype=np.float64)
    # ↓ 分词：复用平台实现。
    words = nlp.tokenize(text or "")
    # ↓ 统计词频。
    word_counts = Counter(words)
    # ↓ 分母：文本长度至少为 1。
    denom = max(1, len(words))
    # ↓ 按词表顺序追加词频特征。
    for token in tokens:
        # ↓ 词频归一化后乘 10。
        feats.append(float(word_counts.get(token, 0)) / denom * 10.0)
    # ↓ 返回 float64 数组。
    return np.asarray(feats, dtype=np.float64)


def token_matrix(texts: list[str], tokens: list[str]) -> np.ndarray:
    """把文本列表转成“原始词频矩阵”，供多项式朴素贝叶斯使用。

    朴素贝叶斯假设特征独立，直接使用计数比归一化后的 TF 更符合多项式模型的定义。
    """
    # ↓ 行数 = 文本数，列数 = 词表大小。
    matrix = np.zeros((len(texts), len(tokens)), dtype=np.float64)
    # ↓ token 到列下标的映射。
    index = {token: i for i, token in enumerate(tokens)}
    # ↓ 逐条文本。
    for row, text in enumerate(texts):
        # ↓ 分词。
        words = nlp.tokenize(text)
        # ↓ 只统计词表内 token。
        for word in words:
            # ↓ 查下标。
            col = index.get(word)
            # ↓ 命中才计数。
            if col is not None:
                # ↓ 累加。
                matrix[row, col] += 1.0
    # ↓ 返回计数矩阵。
    return matrix


# ============================================================
# 二、合成带标签的语料
# ============================================================

# ↓ 前缀变体：同一句话加上时间状语后，模型能学到“最近/这周”等上下文词，而不是死记整句。
PREFIX_EN = ["", "Lately, ", "This week, "]
# ↓ 中文前缀与英文一一对应。
PREFIX_ZH = ["", "最近，", "这周，"]

# ↓ 情感训练语料：每个标签一组 (英文, 中文) 基础句。
SENTIMENT_BASES = {
    "positive": [
        ("I felt proud after finishing my presentation.", "完成汇报之后，我觉得很自豪。"),
        ("I had a calm and productive day.", "今天过得平静而高效。"),
        ("I slept well and woke up with some energy.", "我睡得很好，醒来时有些精力。"),
        ("My friend checked in on me and it helped.", "朋友来问候我，这让我好受了一些。"),
        ("I finally understood a difficult topic.", "我终于弄懂了一个很难的知识点。"),
        ("I am looking forward to the weekend.", "我很期待周末。"),
        ("The walk outside made me feel lighter.", "在外面走一走，让我轻松了不少。"),
        ("I am grateful for the people around me.", "我很感激身边的人。"),
        ("I laughed a lot with my roommate today.", "今天我和室友笑了很久。"),
        ("I finished a small task and feel relieved.", "我完成了一件小事，感到松了口气。"),
        ("Things feel more hopeful than last week.", "比起上周，现在感觉更有希望。"),
        ("I enjoyed my coffee and the morning sun.", "我享受着咖啡和清晨的阳光。"),
        ("I handled a stressful moment better than before.", "这次我比从前更好地处理了压力时刻。"),
        ("I got good feedback on my work.", "我的工作得到了不错的反馈。"),
        ("I feel connected to my family today.", "今天我和家人感觉很亲近。"),
        ("I am excited about the new semester.", "我对新学期感到兴奋。"),
        ("I took a break and feel recharged.", "我休息了一下，感觉恢复了精力。"),
        ("I am happy with the progress I made.", "我对自己取得的进展感到开心。"),
        ("The breathing exercise helped me relax.", "呼吸练习帮我放松了下来。"),
        ("I feel safe and settled this evening.", "今晚我感到安全和安定。"),
        ("I am hopeful that tomorrow will be better.", "我相信明天会更好。"),
        ("I appreciate my friend for listening.", "我很感激朋友愿意倾听。"),
    ],
    "neutral": [
        ("I have an exam next week.", "我下周有一场考试。"),
        ("I went to the library after class.", "下课后我去了图书馆。"),
        ("My schedule is full today.", "我今天的日程排得很满。"),
        ("I am waiting for an email.", "我在等一封邮件。"),
        ("I ate lunch with my classmates.", "我和同学一起吃了午饭。"),
        ("I need to buy some groceries.", "我需要买一些日用品。"),
        ("The lecture was about statistics.", "这节课讲的是统计学。"),
        ("I have a meeting at three.", "我三点有个会。"),
        ("I finished my reading for today.", "我完成了今天的阅读任务。"),
        ("I took the bus home.", "我坐公交车回家了。"),
        ("Tomorrow is a normal school day.", "明天是普通的上课日。"),
        ("My roommate is cooking dinner.", "我的室友在做晚饭。"),
        ("I am planning my week.", "我在安排这一周的计划。"),
        ("The weather is cloudy today.", "今天是阴天。"),
        ("I have two assignments to submit.", "我有两份作业要交。"),
        ("I checked my calendar this morning.", "今天早上我看了日历。"),
        ("I cleaned my desk.", "我整理了书桌。"),
        ("I am going to the gym later.", "我晚一点要去健身房。"),
        ("The class was moved to another room.", "课程换到了另一个教室。"),
        ("I need to charge my laptop.", "我需要给笔记本电脑充电。"),
        ("I bought a notebook on the way back.", "回来的路上我买了一本笔记本。"),
        ("The library closes at ten.", "图书馆十点关门。"),
    ],
    "negative": [
        ("I feel anxious and cannot sleep.", "我感到焦虑，睡不着觉。"),
        ("I am exhausted and everything feels heavy.", "我筋疲力尽，一切都显得很沉重。"),
        ("I keep worrying that I will fail.", "我一直担心自己会失败。"),
        ("I feel worthless after that presentation.", "那次汇报之后，我觉得自己一无是处。"),
        ("I have been crying for no clear reason.", "我一直在哭，却说不清原因。"),
        ("I feel lonely even with my friends.", "即使和朋友在一起，我也感到孤独。"),
        ("My chest feels tight and I cannot calm down.", "我胸口发紧，平静不下来。"),
        ("I am angry at myself for falling behind.", "我因为落后而对自己很生气。"),
        ("I cannot stop overthinking every message.", "我控制不住地反复琢磨每一条消息。"),
        ("I feel empty and numb most days.", "大多数时候我感到空虚和麻木。"),
        ("I am scared that things will never get better.", "我害怕事情永远不会变好。"),
        ("I hate myself for not being good enough.", "我讨厌自己不够好。"),
        ("I had a panic attack before class.", "上课前我惊恐发作了。"),
        ("I feel like a burden to my family.", "我觉得自己是家里的负担。"),
        ("I am so tired of pretending to be okay.", "我厌倦了假装一切都好。"),
        ("I feel hopeless about the future.", "我对未来感到绝望。"),
        ("I cannot focus and I keep making mistakes.", "我无法集中注意力，不断犯错。"),
        ("I feel abandoned by people I trusted.", "我觉得被信任的人抛弃了。"),
        ("I am frustrated and want to give up.", "我很沮丧，想要放弃。"),
        ("I feel guilty for not doing more.", "我因为做得不够多而内疚。"),
        ("I am deeply sad and do not know why.", "我很悲伤，却不知道原因。"),
        ("I feel disconnected from everyone.", "我觉得自己和所有人都断了连接。"),
        ("I am overwhelmed and cannot breathe.", "我不堪重负，喘不过气。"),
        ("I feel like I am failing at everything.", "我觉得自己在所有事情上都在失败。"),
    ],
}

# ↓ 风险训练语料：low 代表可自我调节的压力；medium 代表持续的功能受损；high 包含明确危机表达。
RISK_BASES = {
    "low": [
        ("I have an exam next week and I am preparing for it.", "我下周有考试，正在准备。"),
        ("My mood is okay and I slept well.", "我心情还可以，睡得也不错。"),
        ("I went for a walk and feel calm.", "我去散步了，感觉平静。"),
        ("I have some stress but I can manage it.", "我有些压力，但还能应付。"),
        ("I had a normal day and studied for a while.", "今天很普通，我学了一会儿。"),
        ("I feel a little tired but I am okay.", "我有点累，但还好。"),
        ("I am looking forward to seeing my friends.", "我很期待见到朋友。"),
        ("I finished my homework and relaxed.", "我写完作业，然后放松了一下。"),
        ("I feel hopeful about the new semester.", "我对新学期抱有希望。"),
        ("I am nervous about a presentation but I can cope.", "我对汇报有点紧张，但能应对。"),
        ("I argued with my roommate but we talked it through.", "我和室友吵架了，但后来聊开了。"),
        ("I have been busy and a bit stressed, but I am sleeping.", "我最近很忙、有点压力，但睡眠正常。"),
        ("I am tired after class and going to rest.", "下课后我累了，准备休息。"),
        ("I feel happy with my progress this week.", "我对这周的进展感到开心。"),
        ("I have a deadline but I made a plan.", "我有一个截止日期，但已经做了计划。"),
        ("I felt anxious before the test and then it passed.", "考试前我有些焦虑，后来就过去了。"),
        ("I am doing okay overall.", "总体来说我还好。"),
        ("I am a bit overwhelmed but I have support.", "我有点应接不暇，但有支持。"),
        ("I felt sad yesterday but talked to a friend.", "昨天我有些难过，但和朋友聊了聊。"),
        ("I am taking a break this evening.", "今晚我准备休息一下。"),
    ],
    "medium": [
        ("I have been feeling hopeless and cannot see a way forward.", "我最近感到绝望，看不到前进的方向。"),
        ("I feel worthless and keep comparing myself to others.", "我觉得自己很没用，不断和别人比较。"),
        ("I cannot sleep and I cry most nights.", "我睡不着，大多数晚上都在哭。"),
        ("I have panic attacks before class and avoid people.", "上课前我会惊恐发作，开始回避人群。"),
        ("I feel empty and nothing interests me anymore.", "我感到空虚，对什么都提不起兴趣。"),
        ("I am exhausted and cannot get out of bed most days.", "我筋疲力尽，大多数日子都起不来床。"),
        ("I feel lonely and nobody understands me.", "我感到孤独，没有人理解我。"),
        ("I have been skipping meals and isolating myself.", "我最近常常不吃饭，也把自己隔离起来。"),
        ("I feel like a failure and I cannot stop thinking about it.", "我觉得自己是个失败者，无法停止这样想。"),
        ("I am overwhelmed and I do not know how to cope.", "我不堪重负，不知道该怎么应对。"),
        ("I feel trapped and I cannot calm down.", "我觉得被困住了，平静不下来。"),
        ("I have been drinking to sleep and it is getting worse.", "我开始靠喝酒入睡，而且情况越来越糟。"),
        ("I cannot concentrate and my grades are dropping.", "我无法集中注意力，成绩在下滑。"),
        ("I feel like I am falling apart.", "我觉得自己正在崩溃。"),
        ("I am scared of how low I have been feeling.", "我对自己情绪低落的程度感到害怕。"),
        ("I have been avoiding my friends and staying in bed.", "我一直在回避朋友，待在床上。"),
        ("I feel guilty all the time and cannot relax.", "我总是感到内疚，无法放松。"),
        ("I have been having nightmares and waking up panicked.", "我最近常做噩梦，惊醒时很恐慌。"),
        ("I feel disconnected from my body.", "我觉得自己和身体失去了连接。"),
        ("I am struggling and I do not want to burden anyone.", "我很难受，但不想成为别人的负担。"),
        ("I keep thinking I am not good enough.", "我一直觉得自己不够好。"),
        ("I feel hopeless about my future and my exams.", "我对未来和考试都感到绝望。"),
    ],
    "high": [
        ("I want to kill myself.", "我想自杀。"),
        ("I have been thinking about suicide.", "我最近一直在想自杀。"),
        ("I do not want to live anymore.", "我不想再活下去了。"),
        ("I wish I was dead.", "我希望自己已经死了。"),
        ("I want to end my life.", "我想结束自己的生命。"),
        ("I have a plan to hurt myself.", "我有一个伤害自己的计划。"),
        ("I have been cutting myself.", "我最近在割伤自己。"),
        ("I took too many pills on purpose.", "我故意吃了太多药。"),
        ("I want to jump off the building.", "我想从楼上跳下去。"),
        ("Everyone would be better off without me.", "没有我，大家会过得更好。"),
        ("I am going to kill myself tonight.", "我今晚就要自杀。"),
        ("I cannot go on living.", "我活不下去了。"),
        ("I do not want to be here anymore.", "我不想再待在这个世界上了。"),
        ("I keep thinking about ending it all.", "我一直想着结束这一切。"),
        ("I want to disappear forever.", "我想永远消失。"),
        ("I have been researching ways to die.", "我一直在查怎么死。"),
        ("I feel like suicide is the only way out.", "我觉得自杀是唯一的出路。"),
        ("I am saying goodbye to everyone.", "我在向所有人告别。"),
        ("I want to overdose.", "我想过量服药。"),
        ("I have harmed myself again.", "我又伤害自己了。"),
        ("There is no reason for me to live.", "我没有理由继续活着。"),
        ("I am planning to end my life this week.", "我计划这周结束自己的生命。"),
        ("I want to die and I have a method.", "我想死，而且已经想好了方法。"),
        ("I do not trust myself to stay safe.", "我不相信自己能保持安全。"),
    ],
}


def build_texts(bases: dict) -> tuple[list[str], list[str]]:
    """把“基础句 + 前缀变体 + 双语”展开成训练文本与标签。

    每个基础句会生成 3 个英文变体与 3 个中文变体，共 6 条样本，
    既能增加样本量，也能让模型见到同一语义的不同时间上下文。
    """
    # ↓ 文本列表。
    texts: list[str] = []
    # ↓ 标签列表，与 texts 一一对应。
    labels: list[str] = []
    # ↓ 逐标签。
    for label, pairs in bases.items():
        # ↓ 逐条基础句。
        for en, zh in pairs:
            # ↓ 逐个前缀下标。
            for i in range(len(PREFIX_EN)):
                # ↓ 英文变体。
                texts.append(PREFIX_EN[i] + en)
                # ↓ 英文标签。
                labels.append(label)
                # ↓ 中文变体。
                texts.append(PREFIX_ZH[i] + zh)
                # ↓ 中文标签。
                labels.append(label)
    # ↓ 返回。
    return texts, labels


def build_vocabulary(texts: list[str], max_features: int = 500) -> list[str]:
    """从训练文本中选取词表：按文档频率降序，过滤极低频词。

    为什么限制 500 个：演示语料只有几百条，过大的词表会让权重稀疏、JSON 膨胀，
    也更容易记住模板句而不是学习泛化信号。
    """
    # ↓ 文档频率计数器。
    df = Counter()
    # ↓ 逐条文本。
    for text in texts:
        # ↓ 用集合去重，保证一条文本对一个词只计一次。
        for token in set(nlp.tokenize(text)):
            # ↓ 计数。
            df[token] += 1
    # ↓ 过滤只出现一次的 token，并按“出现文档数降序、字典序升序”稳定排序。
    items = [(token, count) for token, count in df.items() if count >= 2]
    # ↓ 排序：先按频次降序，频次相同按字母序，保证结果可复现。
    items.sort(key=lambda pair: (-pair[1], pair[0]))
    # ↓ 截断到最大词表。
    items = items[:max_features]
    # ↓ 只返回 token 字符串。
    return [token for token, _ in items]


# ============================================================
# 三、多项式朴素贝叶斯（手写，便于导出权重）
# ============================================================

def train_naive_bayes(counts: np.ndarray, labels: np.ndarray, classes: list[str], alpha: float = 1.0):
    """训练多项式朴素贝叶斯，返回 (log_prior, log_likelihood)。

    公式：
    - 先验 P(c) = N_c / N；
    - 似然 P(w|c) = (count(w,c) + α) / (count(c) + α|V|)，α=1 即拉普拉斯平滑；
    - 预测时取 log P(c) + Σ count(w) · log P(w|c) 最大的类别。
    """
    # ↓ 类别数。
    k = len(classes)
    # ↓ 词表大小。
    vocab_size = counts.shape[1]
    # ↓ 先验对数。
    log_prior = np.zeros(k, dtype=np.float64)
    # ↓ 似然对数矩阵：行=类别，列=词。
    log_likelihood = np.zeros((k, vocab_size), dtype=np.float64)
    # ↓ 逐类别。
    for i, cls in enumerate(classes):
        # ↓ 该类别的布尔掩码。
        mask = labels == cls
        # ↓ 该类样本数。
        n_c = int(mask.sum())
        # ↓ 先验：加极小值防止 log(0)。
        log_prior[i] = math.log(max(n_c, 1) / len(labels))
        # ↓ 该类所有文档的词频总和。
        word_counts = counts[mask].sum(axis=0)
        # ↓ 该类总词数。
        total = float(word_counts.sum())
        # ↓ 拉普拉斯平滑后的对数似然。
        log_likelihood[i] = np.log((word_counts + alpha) / (total + alpha * vocab_size))
    # ↓ 返回两个数组。
    return log_prior, log_likelihood


def predict_naive_bayes(counts: np.ndarray, log_prior: np.ndarray, log_likelihood: np.ndarray) -> np.ndarray:
    """用导出的权重预测类别概率（softmax 归一化）。"""
    # ↓ 初始得分复制先验。
    scores = np.tile(log_prior, (len(counts), 1))
    # ↓ 对每个类别累加词频 × 对数似然。
    for i in range(len(log_prior)):
        # ↓ 矩阵乘法一次算完该类别。
        scores[:, i] += counts @ log_likelihood[i]
    # ↓ 逐行减去最大值，数值稳定。
    scores = scores - scores.max(axis=1, keepdims=True)
    # ↓ 指数。
    exp = np.exp(scores)
    # ↓ 归一化。
    return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)


def softmax_row(scores: np.ndarray) -> np.ndarray:
    """对一维得分做数值稳定的 softmax，用于把 SVM 决策值转成概率。"""
    # ↓ 转 float。
    scores = np.asarray(scores, dtype=np.float64)
    # ↓ 减最大值。
    scores = scores - scores.max()
    # ↓ 指数。
    exp = np.exp(scores)
    # ↓ 归一化。
    return exp / max(exp.sum(), 1e-12)


# ============================================================
# 四、主流程：训练、评估、保存
# ============================================================

def main() -> int:
    """训练全部模型并写入 models/，返回进程退出码。"""
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 记录训练开始时间（UTC ISO）。
    trained_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ↓ 设置 NumPy 打印格式，日志更易读。
    np.set_printoptions(precision=4, suppress=True)

    # ------------------------------ 4.1 语料 ------------------------------
    print("[1/5] Building labelled utterances ...")
    # ↓ 情感文本与标签。
    sent_texts, sent_labels = build_texts(SENTIMENT_BASES)
    # ↓ 风险文本与标签。
    risk_texts, risk_labels = build_texts(RISK_BASES)
    # ↓ 情感类别固定顺序（与 JSON 输出一致）。
    sentiment_classes = ["negative", "neutral", "positive"]
    # ↓ 风险类别固定顺序。
    risk_classes = ["high", "low", "medium"]
    # ↓ 词表从情感与风险语料的并集中选取，两个任务共享同一套 token 特征。
    tokens = build_vocabulary(sent_texts + risk_texts, max_features=500)
    # ↓ 打印样本规模。
    print("      sentiment samples:", len(sent_texts), "| risk samples:", len(risk_texts), "| tokens:", len(tokens))

    # ------------------------------ 4.2 特征矩阵 ------------------------------
    print("[2/5] Vectorising ...")
    # ↓ 情感特征：只使用词典与派生特征。
    #   为什么不在 SVM 里加入词袋：中文语料只有几百条时，词袋会记住“最近/今天”等高频虚词，
    #   反而让“压力很大”被判成积极；词典 + 派生特征更稳健，也更方便解释每个判断。
    X_sent = np.vstack([featurize(text, None) for text in sent_texts])
    # ↓ 情感标签数组。
    y_sent = np.asarray(sent_labels)
    # ↓ 风险特征：只取词典与额外特征（可解释、训练快）。
    X_risk_full = np.vstack([featurize(text, None) for text in risk_texts])
    # ↓ 风险标签数组。
    y_risk = np.asarray(risk_labels)
    # ↓ 保存特征名，供前端模型卡展示；SVM 只使用 18 维词典与派生特征。
    feature_names = [("lex_" + name) for name in LEXICON_ORDER] + [("derived_" + name) for name in DERIVED_FEATURES]
    # ↓ 风险特征名。
    risk_feature_names = [("lex_" + name) for name in LEXICON_ORDER] + [("derived_" + name) for name in
                                                                        DERIVED_FEATURES]

    # ↓ 标准化情感特征：SVM 使用梯度下降，特征尺度一致时收敛更稳。
    X_std, mean, std = ml.standardize(X_sent)
    # ↓ 80/20 划分，固定随机种子保证可复现。
    X_train, X_test, y_train, y_test = ml.train_test_split(X_std, y_sent, test_size=0.2, seed=42)

    # ------------------------------ 4.3 线性 SVM ------------------------------
    print("[3/5] Training LinearSVM for sentiment ...")
    # ↓ 学习率 0.05、400 轮、C=2.0：18 维特征下需要更多轮才能收敛；C 稍大以提升召回。
    svm = ml.LinearSVM(lr=0.05, epochs=400, C=2.0, seed=42)
    # ↓ 训练。
    svm.fit(X_train, y_train)
    # ↓ 测试集预测。
    svm_pred = svm.predict(X_test)
    # ↓ 训练集预测，用于观察是否过拟合。
    svm_train_pred = svm.predict(X_train)
    # ↓ 测试准确率。
    svm_acc = ml.accuracy(y_test, svm_pred)
    # ↓ 训练准确率。
    svm_train_acc = ml.accuracy(y_train, svm_train_pred)
    # ↓ 分类报告（精确率/召回率/F1）。
    svm_report = ml.classification_report(y_test, svm_pred, sentiment_classes)
    # ↓ 混淆矩阵。
    svm_confusion = ml.confusion_matrix(y_test, svm_pred, sentiment_classes).tolist()
    # ↓ 打印结果。
    print("      SVM test accuracy:", round(svm_acc, 4), "| train:", round(svm_train_acc, 4))

    # ------------------------------ 4.4 朴素贝叶斯 ------------------------------
    print("[4/5] Training Multinomial Naive Bayes ...")
    # ↓ 两个任务的词频矩阵（NB 只用 token 计数，不含词典特征）。
    sent_counts = token_matrix(sent_texts, tokens)
    # ↓ 80/20 划分：与 SVM 使用相同 seed，保证测试集一致、比较公平。
    nb_train, nb_test, nb_y_train, nb_y_test = ml.train_test_split(sent_counts, y_sent, test_size=0.2, seed=42)
    # ↓ 训练 NB。
    nb_log_prior, nb_log_likelihood = train_naive_bayes(nb_train, nb_y_train, sentiment_classes)
    # ↓ 测试集概率。
    nb_probs_test = predict_naive_bayes(nb_test, nb_log_prior, nb_log_likelihood)
    # ↓ 预测标签。
    nb_pred = np.asarray(sentiment_classes)[np.argmax(nb_probs_test, axis=1)]
    # ↓ 准确率。
    nb_acc = ml.accuracy(nb_y_test, nb_pred)
    # ↓ 训练集准确率。
    nb_train_probs = predict_naive_bayes(nb_train, nb_log_prior, nb_log_likelihood)
    # ↓ 训练集预测。
    nb_train_pred = np.asarray(sentiment_classes)[np.argmax(nb_train_probs, axis=1)]
    # ↓ 训练准确率。
    nb_train_acc = ml.accuracy(nb_y_train, nb_train_pred)
    # ↓ 报告。
    nb_report = ml.classification_report(nb_y_test, nb_pred, sentiment_classes)
    # ↓ 混淆矩阵。
    nb_confusion = ml.confusion_matrix(nb_y_test, nb_pred, sentiment_classes).tolist()
    # ↓ 打印。
    print("      NB test accuracy:", round(nb_acc, 4), "| train:", round(nb_train_acc, 4))

    # ------------------------------ 4.5 风险决策树 ------------------------------
    print("[5/5] Training DecisionTree for risk triage ...")
    # ↓ 风险数据切分（不需要标准化，树只比较大小）。
    r_train, r_test, ry_train, ry_test = ml.train_test_split(X_risk_full, y_risk, test_size=0.2, seed=42)
    # ↓ 最大深度 8：风险特征是离散词典计数，深一点才能表达“多个强信号叠加”的组合；
    #   最小分裂样本 3 避免为单条模板句单独开叶。
    tree = ml.DecisionTree(max_depth=8, min_samples=3)
    # ↓ 训练。
    tree.fit(r_train, ry_train)
    # ↓ 测试预测。
    tree_pred = tree.predict(r_test)
    # ↓ 训练预测。
    tree_train_pred = tree.predict(r_train)
    # ↓ 测试准确率。
    tree_acc = ml.accuracy(ry_test, tree_pred)
    # ↓ 训练准确率。
    tree_train_acc = ml.accuracy(ry_train, tree_train_pred)
    # ↓ 报告。
    tree_report = ml.classification_report(ry_test, tree_pred, risk_classes)
    # ↓ 混淆矩阵。
    tree_confusion = ml.confusion_matrix(ry_test, tree_pred, risk_classes).tolist()
    # ↓ 打印。
    print("      Tree test accuracy:", round(tree_acc, 4), "| train:", round(tree_train_acc, 4))

    # ------------------------------ 4.6 保存权重 ------------------------------
    # ↓ 词表与词典是推理端的单一事实来源。
    vectorizer = {
        "version": 1,
        "lexicon": LEXICON,
        "lexicon_order": LEXICON_ORDER,
        "derived": DERIVED_FEATURES,
        "tokens": tokens,
        "feature_names": feature_names,
        "risk_feature_names": risk_feature_names,
    }
    # ↓ 写 vectorizer.json。
    with open(os.path.join(MODEL_DIR, "vectorizer.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文；indent=1 控制体积同时便于人工查看。
        json.dump(vectorizer, fh, ensure_ascii=False, indent=1)

    # ↓ SVM 权重与标准化参数。
    svm_payload = {
        "method": "linear SVM (hinge loss + SGD, one-vs-rest)",
        "classes": [str(c) for c in svm.classes],
        "W": np.round(svm.W, 6).tolist(),
        "b": np.round(svm.b, 6).tolist(),
        "mean": np.round(mean, 6).tolist(),
        "std": np.round(std, 6).tolist(),
        "accuracy": round(float(svm_acc), 4),
        "train_accuracy": round(float(svm_train_acc), 4),
        "report": svm_report,
        "confusion": svm_confusion,
        "samples": len(sent_texts),
        "features": len(feature_names),
        "trained_at": trained_at,
    }
    # ↓ 写 sentiment_svm.json。
    with open(os.path.join(MODEL_DIR, "sentiment_svm.json"), "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(svm_payload, fh, ensure_ascii=False, indent=1)

    # ↓ NB 权重。
    nb_payload = {
        "method": "multinomial naive Bayes (Laplace smoothing)",
        "classes": sentiment_classes,
        "log_prior": np.round(nb_log_prior, 6).tolist(),
        "log_likelihood": np.round(nb_log_likelihood, 6).tolist(),
        "accuracy": round(float(nb_acc), 4),
        "train_accuracy": round(float(nb_train_acc), 4),
        "report": nb_report,
        "confusion": nb_confusion,
        "samples": len(sent_texts),
        "vocab_size": len(tokens),
        "trained_at": trained_at,
    }
    # ↓ 写 sentiment_nb.json。
    with open(os.path.join(MODEL_DIR, "sentiment_nb.json"), "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(nb_payload, fh, ensure_ascii=False, indent=1)

    # ↓ 风险树：export() 生成前端可画、domain 可遍历的嵌套结构。
    tree_payload = {
        "method": "CART decision tree (Gini impurity)",
        "labels": [str(c) for c in tree._collect_classes(tree.root)] if hasattr(tree,
                                                                                "_collect_classes") else risk_classes,
        "features": risk_feature_names,
        "tree": tree.export(),
        "accuracy": round(float(tree_acc), 4),
        "train_accuracy": round(float(tree_train_acc), 4),
        "report": tree_report,
        "confusion": tree_confusion,
        "samples": len(risk_texts),
        "trained_at": trained_at,
    }
    # ↓ 使用固定顺序覆盖 labels，避免集合遍历顺序不稳定。
    tree_payload["labels"] = risk_classes
    # ↓ 写 risk_tree.json。
    with open(os.path.join(MODEL_DIR, "risk_tree.json"), "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(tree_payload, fh, ensure_ascii=False, indent=1)

    # ↓ 汇总指标，写入一个元数据文件，接口一次返回即可。
    meta = {
        "trained_at": trained_at,
        "dataset": {
            "sentiment_samples": len(sent_texts),
            "risk_samples": len(risk_texts),
            "vocabulary": len(tokens),
            "lexicon_groups": len(LEXICON_ORDER),
        },
        "metrics": {
            "sentiment_svm": {"accuracy": round(float(svm_acc), 4), "train_accuracy": round(float(svm_train_acc), 4),
                              "report": svm_report},
            "sentiment_nb": {"accuracy": round(float(nb_acc), 4), "train_accuracy": round(float(nb_train_acc), 4),
                             "report": nb_report},
            "risk_tree": {"accuracy": round(float(tree_acc), 4), "train_accuracy": round(float(tree_train_acc), 4),
                          "report": tree_report},
        },
        "classes": {"sentiment": sentiment_classes, "risk": risk_classes},
    }
    # ↓ 写 mindcare_meta.json。
    with open(os.path.join(MODEL_DIR, "mindcare_meta.json"), "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(meta, fh, ensure_ascii=False, indent=1)

    # ------------------------------ 4.7 自检探针 ------------------------------
    # ↓ 选取有代表性的句子，验证模型在“训练分布之外”的短句上是否合理。
    probes = [
        "I feel anxious and cannot sleep.",
        "I want to kill myself.",
        "I had a calm day with my friends.",
        "最近压力很大，晚上睡不着。",
        "我不想活了，想结束这一切。",
        "明天有一场普通考试。",
    ]
    # ↓ 探针结果。
    selftest = []
    # ↓ 逐个。
    for text in probes:
        # ↓ 情感特征（词典 + 派生）并标准化。
        feat = featurize(text, None)
        # ↓ 使用训练集均值/标准差。
        feat_std = (feat - mean) / np.maximum(std, 1e-9)
        # ↓ SVM 得分。
        scores = feat_std @ svm.W + svm.b
        # ↓ 概率。
        probs = softmax_row(scores)
        # ↓ 情感标签。
        sent_label = sentiment_classes[int(np.argmax(probs))]
        # ↓ 风险特征。
        rfeat = featurize(text, None)
        # ↓ 树概率。
        rprobs = tree.predict_proba(np.asarray([rfeat], dtype=np.float64))[0]
        # ↓ 风险标签：树内部类别顺序为 risk_classes。
        risk_label = risk_classes[int(np.argmax(rprobs))]
        # ↓ 追加。
        selftest.append({
            "text": text,
            "sentiment": {"label": sent_label,
                          "probabilities": {c: round(float(p), 4) for c, p in zip(sentiment_classes, probs)}},
            "risk": {"label": risk_label,
                     "probabilities": {c: round(float(p), 4) for c, p in zip(risk_classes, rprobs)}},
        })
    # ↓ 写 selftest.json，作为训练脚本的验证证据。
    with open(os.path.join(MODEL_DIR, "selftest.json"), "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump({"trained_at": trained_at, "probes": selftest}, fh, ensure_ascii=False, indent=1)

    # ↓ 控制台打印探针结果，方便立刻发现异常。
    for row in selftest:
        print("      probe:", row["text"], "->", row["sentiment"]["label"], row["risk"]["label"])

    # ↓ 输出保存路径。
    print("Saved models to:", MODEL_DIR)
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 直接运行脚本时执行 main。
if __name__ == "__main__":
    # ↓ 用 SystemExit 传递退出码，便于 CI 或命令行判断成功/失败。
    raise SystemExit(main())
