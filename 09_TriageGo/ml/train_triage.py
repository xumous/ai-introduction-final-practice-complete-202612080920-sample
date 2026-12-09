# -*- coding: utf-8 -*-
# ↑ 编码声明：训练脚本中的中文注释与模板必须使用 UTF-8。
"""
train_triage.py —— 智能分诊导诊系统的离线训练脚本。

本脚本完成四件事：
1. 读取 data_seed/departments.json 中的科室与典型症状，按模板合成“带标签的症状主诉”；
2. 用 TF-IDF 把主诉转成文本向量，并拼接年龄组 / 严重度 / 病程三个结构化特征；
3. 训练多层感知机（MLP）主模型，同时训练逻辑回归作为基线，输出准确率、宏平均 F1、
   每类精确率/召回率与混淆矩阵；
4. 用指数分布模拟到达间隔与服务时长，用最大似然（样本均值的倒数）拟合每个科室的
   到达率 λ 与服务率 μ，保存为 M/M/c 排队参数。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_triage.py

产物（models/）：
    triage_mlp.npz         MLP 权重、标准化均值/方差、类别顺序
    triage_logreg.npz      逻辑回归基线权重（模型缺失时作为降级方案）
    triage_vectorizer.json TF-IDF 词表与 IDF，以及结构化特征的顺序定义
    triage_metrics.json    训练/测试指标、超参数、数据规模、耗时
    queue_params.json      每个科室拟合出的 λ 与 μ、服务时长统计

设计原则：
- 固定随机种子，结果可复现；
- 只使用标准库 + NumPy 与项目自带的 app/core（不联网、不依赖 sklearn）；
- 训练集与测试集按科室分层切分，TF-IDF 只在训练集上拟合，避免测试集信息泄漏。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读写科室数据与模型元数据。
import os  # ↑ 拼接路径、创建 models 目录。
import random  # ↑ 模板随机组合与样本打乱。
import re  # ↑ 否定从句清理与正向习语归一化。
import sys  # ↑ 修改模块搜索路径，保证能导入 app 包。
import time  # ↑ 统计训练耗时。

import numpy as np  # ↑ 数值计算：矩阵、标准化、指数分布采样。

# ↓ 项目根目录：本文件位于 <项目根>/ml/，向上一级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入模块搜索路径，否则直接运行 ml/train_triage.py 时找不到 app 包。
if ROOT not in sys.path:
    # ↓ 插入到最前面，优先使用本项目代码。
    sys.path.insert(0, ROOT)

from app.core import ml, nlp  # ↑ 复用平台提供的 NumPy 版 MLP、逻辑回归、TF-IDF 与分词器。

# ↓ 固定随机种子：Python 的 random 与 NumPy 的 default_rng 都使用它，保证每次训练结果一致。
SEED = 42
# ↓ 每个科室合成的样本数：中英文各占一半，保证默认英文界面也有足够训练信号。
PER_DEPARTMENT = 160
# ↓ 训练集比例：80% 训练、20% 测试，按类别分层切分。
TRAIN_RATIO = 0.8
# ↓ TF-IDF 最小文档频率：过滤只出现一次的词，减少模板噪声。
MIN_DF = 2
# ↓ TF-IDF 最大词表规模：控制输入维度，避免 MLP 参数过多。
MAX_FEATURES = 1500
# ↓ 结构化特征缩放系数：年龄/严重度/病程只有 10 维，而文本有近千维；
#   实测 2.0 能让模型真正利用儿童/老年等先验，同时保持合成测试集准确率（见 metrics）。
#   运行时 app/domain.py 的 STRUCTURED_SCALE 必须与这里相同。
STRUCTURED_SCALE = 2.0

# ↓ 结构化特征的顺序必须与运行时 app/domain.py 完全一致，否则模型输入会错位。
AGE_ORDER = ["child", "teen", "adult", "senior"]  # ↑ 年龄组：儿童 / 青少年 / 成人 / 老年。
SEVERITY_ORDER = ["mild", "moderate", "severe"]  # ↑ 严重度：轻 / 中 / 重。
DURATION_BUCKETS = ["acute", "subacute", "chronic"]  # ↑ 病程：≤2 天 / 3-14 天 / >14 天。

# ↓ 中文年龄短语：用于让合成主诉更自然，同时让年龄结构化特征与文本互相印证。
AGE_PHRASES_ZH = {
    "child": ["我家宝宝两岁", "我家孩子五岁", "我儿子七岁", "我女儿三岁", "小孩今年六岁"],
    "teen": ["我今年十五岁", "我十六岁", "我是中学生", "我今年十七岁"],
    "adult": ["我今年三十岁", "我二十八岁", "我三十五岁", "我"],
    "senior": ["我今年六十八岁", "我七十岁", "我六十五岁", "我年纪大了"],
}

# ↓ 英文年龄短语：与中文一一对应，让模型同时适应两种界面语言。
AGE_PHRASES_EN = {
    "child": ["my two-year-old", "my three-year-old", "my toddler", "my baby", "my preschooler",
              "my son is 6 years old", "my daughter is 4 years old"],
    "teen": ["I am 15 years old", "I am 16 years old", "I am a high-school student"],
    "adult": ["I am 30 years old", "I am 28 years old", "I am 35 years old", "I"],
    "senior": ["I am 68 years old", "I am 72 years old", "I am 65 years old"],
}

# ↓ 中文病程短语：覆盖小时、天、周、月，训练模型对时间表达不敏感。
DURATION_PHRASES_ZH = ["半天", "一天", "两天", "三天", "一周", "十天", "两周", "一个月", "两个月"]
# ↓ 英文病程短语。
DURATION_PHRASES_EN = ["half a day", "one day", "two days", "three days", "a week", "ten days", "two weeks", "a month"]
# ↓ 中文严重度短语：与结构化严重度独立随机组合，避免模型把“严重”误当成某个科室的特征。
SEVERITY_PHRASES_ZH = ["轻微", "不太严重", "中等程度", "比较明显", "很严重", "影响睡觉"]
# ↓ 英文严重度短语。
SEVERITY_PHRASES_EN = ["mild", "not too bad", "moderate", "quite noticeable", "severe", "it wakes me up at night"]

# ↓ 共享干扰症状：偶尔混入其它科室的常见词，模拟真实主诉中的噪声，防止模型只靠单个词分类。
#   刻意不放“头痛/睡不好/焦虑”：这些词与神经内科强相关，作为干扰会制造标签矛盾。
DISTRACTORS_ZH = ["发热", "乏力", "恶心", "食欲差", "口干"]
# ↓ 英文干扰症状。
DISTRACTORS_EN = ["fever", "fatigue", "nausea", "poor appetite", "dry mouth"]

# ↓ 中文否定后缀：生成“没有呕吐”这类句子，使模型见过否定表达，也方便运行时做否定词过滤。
NEGATIVES_ZH = ["呕吐", "腹泻", "外伤", "发热", "胸痛", "呼吸困难"]
# ↓ 英文否定后缀。
NEGATIVES_EN = ["vomiting", "diarrhea", "injury", "fever", "chest pain", "breathing difficulty"]

# ↓ 中文主诉模板：{age} 年龄短语、{duration} 病程、{symptoms} 症状串、{severity} 严重度、{negative} 否定句。
TEMPLATES_ZH = [
    "{age}，{duration}以来{symptoms}，{severity}。",
    "{age}。最近{duration}一直{symptoms}，{severity}，想问挂哪个科。",
    "医生您好，{age}，{symptoms}已经{duration}了，{severity}。",
    "主要症状是{symptoms}，持续{duration}，{severity}。{age}。{negative}",
    "{duration}前开始{symptoms}，{severity}，{age}。{negative}",
    "我想咨询一下，{age}，{duration}出现{symptoms}，{severity}，需要看什么科？",
    "{symptoms}，{duration}，{severity}。{age}，{negative}",
    "最近{duration}{symptoms}，{severity}，{age}，以前没有这样。",
]

# ↓ 英文主诉模板：结构与中文模板对应，保证两种语言的样本分布接近。
TEMPLATES_EN = [
    "{age} and I have had {symptoms} for {duration}. It feels {severity}.",
    "{age}. For {duration} I have had {symptoms}; it feels {severity}. Which department should I see?",
    "Hello doctor, {age}. My main problem is {symptoms} for {duration}, {severity}. {negative}",
    "The main symptoms are {symptoms}, lasting {duration}. {severity}. {age}. {negative}",
    "{symptoms} started {duration} ago. {severity}. {age}. {negative}",
    "{age}, with {symptoms} for {duration}. {severity}. What kind of clinic do I need?",
]

# ↓ 儿童专用英文模板：年龄短语是“my two-year-old”这类名词短语，用 has 而不是 I have，
#   避免生成“my two-year-old and I have fever”这种不自然句子，也让 toddler/two-year-old 进入词表。
CHILD_TEMPLATES_EN = [
    "{age} has had {symptoms} for {duration}. It feels {severity}.",
    "{age} has {symptoms}, lasting {duration}. {severity}. {negative}",
    "My child has had {symptoms} for {duration}; {severity}. {negative}",
    "The child has {symptoms} for {duration}. {severity}. {age}.",
]

# ↓ 正向习语映射：这些短语虽然含“没/not”，表达的却是“有症状”，必须先归一化，
#   否则否定句清理会把“没有力气”误删，丢掉重要的乏力信息。
POSITIVE_MAP_ZH = [
    ("没有力气", "乏力"), ("没力气", "乏力"), ("没有精神", "乏力"), ("没精神", "乏力"),
    ("没有胃口", "食欲差"), ("没胃口", "食欲差"), ("没有食欲", "食欲差"), ("没食欲", "食欲差"),
    ("不想吃饭", "食欲差"), ("吃不下", "食欲差"), ("不爱吃饭", "食欲差"),
    ("不舒服", "不适"),
]
# ↓ 英文正向习语映射。
POSITIVE_MAP_EN = [
    ("no energy", "fatigue"), ("no appetite", "poor appetite"),
    ("does not want to eat", "poor appetite"), ("not eating", "poor appetite"),
    ("refusing to eat", "poor appetite"), ("cannot sleep", "poor sleep"),
    ("not feeling well", "unwell"), ("feel unwell", "unwell"),
]

# ↓ 中文否定从句：否定词 + 最多 12 个非标点字符，直到标点或句末。
#   刻意不使用单独的“无”，因为“无力”是正向症状；也不使用单独的“不”，避免误删“不适”。
NEG_CLAUSE_ZH = re.compile(r"(没有|没|否认|不伴|未见|不曾)[^，。；、,;.]{0,12}(?=[，。；、,;.]|$)")
# ↓ 英文否定从句：no / without / not / denies + 最多 30 个非标点字符。
NEG_CLAUSE_EN = re.compile(r"\b(no|without|not|denies|denied)\b[^,;.]{0,30}(?=[,;.]|$)", re.IGNORECASE)


def canonicalize(text: str) -> str:
    """把否定从句从模型输入中移除，并把正向习语归一化。

    为什么需要：TF-IDF 是词袋模型，不理解否定。“没有发热”里的“发热”会被当成阳性证据，
    导致“没有发热，只是头痛”被判成内科而不是神经内科。标准做法是在特征提取前做否定检测，
    移除被否定的症状片段。关键词解释层仍然使用原文并逐词判断否定，两者互不影响。
    """
    # ↓ 先归一化中文正向习语，避免它们被后面的否定规则误删。
    for source, target in POSITIVE_MAP_ZH:
        # ↓ 字符串替换。
        text = text.replace(source, target)
    # ↓ 归一化英文正向习语。
    for source, target in POSITIVE_MAP_EN:
        # ↓ 英文替换不区分大小写。
        text = re.sub(re.escape(source), target, text, flags=re.IGNORECASE)
    # ↓ 删除中文否定从句。
    text = NEG_CLAUSE_ZH.sub("", text)
    # ↓ 删除英文否定从句。
    text = NEG_CLAUSE_EN.sub("", text)
    # ↓ 清理替换后可能出现的连续标点。
    text = re.sub(r"[，,]{2,}", "，", text)
    # ↓ 清理连续句号。
    text = re.sub(r"[。.]{2,}", "。", text)
    # ↓ 去掉首尾空白。
    return text.strip()


def load_departments() -> list[dict]:
    """读取科室知识库，返回科室列表。

    为什么从 data_seed 读取而不是在脚本里硬编码：
    训练数据、运行时知识库、前端展示共用同一份 JSON，修改症状词后无需改两处，
    也保证“模型学到的词”和“界面解释的词”始终一致。
    """
    # ↓ 拼接种子数据路径。
    path = os.path.join(ROOT, "data_seed", "departments.json")
    # ↓ 以 UTF-8 读取，保留中文。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析 JSON。
        data = json.load(fh)
    # ↓ 取出科室数组；兼容直接是数组的旧格式。
    departments = data.get("departments", data) if isinstance(data, dict) else data
    # ↓ 基本校验：至少要有 id、中英文名与症状列表。
    for dept in departments:
        # ↓ 缺少 id 视为数据错误，立即报错而不是训练出错误标签。
        if not dept.get("id"):
            # ↓ 抛出异常并指出文件位置。
            raise ValueError("departments.json contains a department without id")
    # ↓ 返回列表。
    return departments


def pick_age_group(dept_id: str, rng: random.Random) -> str:
    """按科室特点采样年龄组。

    - 儿科：绝大多数是儿童，少量青少年；
    - 急诊：成人/老年为主，也会有儿童急症；
    - 其它科室：成人为主，老年次之。
    这样结构化年龄特征有真实含义，但不会“看到儿童就一定是儿科”。
    """
    # ↓ 生成 0-1 随机数。
    roll = rng.random()
    # ↓ 儿科分支。
    if dept_id == "pediatrics":
        # ↓ 85% 儿童。
        if roll < 0.85:
            # ↓ 返回儿童。
            return "child"
        # ↓ 10% 青少年，5% 成人（青春期患者）。
        return "teen" if roll < 0.95 else "adult"
    # ↓ 急诊分支。
    if dept_id == "emergency":
        # ↓ 15% 儿童、20% 老年、其余成人。
        if roll < 0.15:
            # ↓ 儿童急症。
            return "child"
        # ↓ 老年急症。
        if roll < 0.35:
            # ↓ 老年。
            return "senior"
        # ↓ 成人。
        return "adult"
    # ↓ 其它科室：15% 儿童（亚专科也会接诊儿童）、10% 青少年、55% 成人、20% 老年。
    if roll < 0.15:
        # ↓ 儿童。
        return "child"
    # ↓ 青少年。
    if roll < 0.25:
        # ↓ 青少年。
        return "teen"
    # ↓ 老年。
    if roll < 0.45:
        # ↓ 老年。
        return "senior"
    # ↓ 成人。
    return "adult"


def duration_to_days(phrase: str, zh: bool) -> float:
    """把病程短语映射成天数，供结构化特征使用。

    这里用查表而不是自然语言解析，因为模板有限且固定，查表最稳、最容易解释。
    """
    # ↓ 中文查表。
    if zh:
        # ↓ 短语到天数的映射。
        table = {"半天": 0.5, "一天": 1.0, "两天": 2.0, "三天": 3.0, "一周": 7.0, "十天": 10.0, "两周": 14.0,
                 "一个月": 30.0, "两个月": 60.0}
        # ↓ 返回对应天数，找不到按 3 天处理。
        return table.get(phrase, 3.0)
    # ↓ 英文查表。
    table_en = {"half a day": 0.5, "one day": 1.0, "two days": 2.0, "three days": 3.0, "a week": 7.0, "ten days": 10.0,
                "two weeks": 14.0, "a month": 30.0}
    # ↓ 返回天数。
    return table_en.get(phrase, 3.0)


def make_sample(dept: dict, rng: random.Random, zh: bool) -> dict:
    """为某个科室合成一条带标签的主诉。

    参数：
    - dept：科室字典（含 symptoms_zh / symptoms_en / keywords_*）；
    - rng：独立的随机数生成器，保证可复现；
    - zh：True 生成中文样本，False 生成英文样本。

    返回值是一行训练数据：text、label、age_group、severity、duration_days。
    """
    # ↓ 选择语言对应的症状池。
    symptoms_pool = dept["symptoms_zh"] if zh else dept["symptoms_en"]
    # ↓ 采样年龄组。
    age_group = pick_age_group(dept["id"], rng)
    # ↓ 选择模板：中文用中文模板；英文儿童用专用模板，其它用通用英文模板。
    if zh:
        # ↓ 中文模板。
        templates = TEMPLATES_ZH
    else:
        # ↓ 英文儿童模板或通用模板。
        templates = CHILD_TEMPLATES_EN if age_group == "child" else TEMPLATES_EN
    # ↓ 选择年龄短语。
    age_phrase = rng.choice(AGE_PHRASES_ZH[age_group] if zh else AGE_PHRASES_EN[age_group])
    # ↓ 选择病程短语。
    duration_phrase = rng.choice(DURATION_PHRASES_ZH if zh else DURATION_PHRASES_EN)
    # ↓ 把病程换算成天数，写入结构化特征。
    duration_days = duration_to_days(duration_phrase, zh)
    # ↓ 严重度在三个等级中随机，与科室无关；它的作用是让文本更像真实主诉。
    severity = rng.choice(SEVERITY_ORDER)
    # ↓ 严重度短语随机选一个，制造“同一等级不同说法”的多样性。
    severity_phrase = rng.choice(SEVERITY_PHRASES_ZH if zh else SEVERITY_PHRASES_EN)
    # ↓ 症状数量：1 个占 45%，2 个占 40%，3 个占 15%，模拟不同详细程度。
    roll = rng.random()
    # ↓ 计算症状个数。
    count = 1 if roll < 0.45 else (2 if roll < 0.85 else 3)
    # ↓ 从本科室症状池无放回抽取，避免重复。
    chosen = rng.sample(symptoms_pool, min(count, len(symptoms_pool)))
    # ↓ 25% 概率混入一个干扰症状，增加难度但保持标签不变。
    if rng.random() < 0.25:
        # ↓ 取干扰池。
        distractors = DISTRACTORS_ZH if zh else DISTRACTORS_EN
        # ↓ 选一个不在已选列表中的干扰词。
        extra = rng.choice([d for d in distractors if d not in chosen])
        # ↓ 加入症状列表。
        chosen.append(extra)
    # ↓ 用顿号/逗号连接症状；中文用“、”，英文用“ and ”。
    symptoms_text = "、".join(chosen) if zh else " and ".join(chosen)
    # ↓ 8% 概率生成否定句，让模型与规则层都见到“没有 X”的表达。
    negative = ""
    # ↓ 掷骰子。
    if rng.random() < 0.08:
        # ↓ 选一个否定症状。
        neg = rng.choice(NEGATIVES_ZH if zh else NEGATIVES_EN)
        # ↓ 中文否定句。
        negative = ("没有" + neg + "。") if zh else ("No " + neg + ".")
    # ↓ 随机选模板。
    template = rng.choice(templates)
    # ↓ 填充模板；negative 可能为空，空串不会影响句子结构。
    text = template.format(age=age_phrase, duration=duration_phrase, symptoms=symptoms_text, severity=severity_phrase,
                           negative=negative)
    # ↓ 去掉可能出现的双空格（英文模板拼接空串时）。
    text = " ".join(text.split())
    # ↓ 返回训练行。
    return {
        "text": text,
        "label": dept["id"],
        "age_group": age_group,
        "severity": severity,
        "duration_days": duration_days,
    }


def build_dataset(departments: list[dict], rng: random.Random) -> list[dict]:
    """为所有科室合成平衡数据集。

    每个科室生成 PER_DEPARTMENT 条，中英文各占一半；
    这样模型在两种界面语言下都能工作，且中英文标签一一对应。
    """
    # ↓ 结果列表。
    rows: list[dict] = []
    # ↓ 逐个科室。
    for dept in departments:
        # ↓ 逐条生成。
        for i in range(PER_DEPARTMENT):
            # ↓ 前 50% 中文，后 50% 英文，比例固定便于复现。
            zh = i < int(PER_DEPARTMENT * 0.5)
            # ↓ 生成样本并写入。
            rows.append(make_sample(dept, rng, zh))
    # ↓ 打乱全局顺序，避免训练时同类样本连续出现影响小批量梯度。
    rng.shuffle(rows)
    # ↓ 返回。
    return rows


def build_structured(duration_days: float, severity: str, age_group: str) -> np.ndarray:
    """把年龄组、严重度、病程转成 10 维 one-hot 特征。

    顺序：年龄 4 维 + 严重度 3 维 + 病程 3 维。
    运行时 app/domain.py 的 build_features 使用完全相同的函数逻辑，必须同步修改。
    """
    # ↓ 初始化全零向量。
    vec = np.zeros(len(AGE_ORDER) + len(SEVERITY_ORDER) + len(DURATION_BUCKETS), dtype=np.float64)
    # ↓ 年龄 one-hot：找不到时落在 adult（索引 2），避免非法值导致全零。
    vec[max(0, AGE_ORDER.index(age_group) if age_group in AGE_ORDER else 2)] = 1.0
    # ↓ 严重度偏移量。
    sev_offset = len(AGE_ORDER)
    # ↓ 严重度 one-hot：非法值按 moderate 处理。
    vec[sev_offset + (SEVERITY_ORDER.index(severity) if severity in SEVERITY_ORDER else 1)] = 1.0
    # ↓ 病程偏移量。
    dur_offset = len(AGE_ORDER) + len(SEVERITY_ORDER)
    # ↓ 病程分桶：≤2 天急性、3-14 天亚急性、>14 天慢性。
    bucket = 0 if duration_days <= 2 else (1 if duration_days <= 14 else 2)
    # ↓ 写入对应位置。
    vec[dur_offset + bucket] = 1.0
    # ↓ 返回。
    return vec


def stratified_split(rows: list[dict], ratio: float, rng: random.Random) -> tuple[list[dict], list[dict]]:
    """按标签分层切分训练集/测试集。

    为什么分层：每个科室样本数固定，普通随机切分偶尔会让某个科室测试样本过少，
    指标波动大；分层后每个科室都有相同比例的测试样本。
    """
    # ↓ 按标签分组。
    groups: dict[str, list[dict]] = {}
    # ↓ 遍历所有行。
    for row in rows:
        # ↓ 分组追加。
        groups.setdefault(row["label"], []).append(row)
    # ↓ 训练集。
    train: list[dict] = []
    # ↓ 测试集。
    test: list[dict] = []
    # ↓ 逐组切分。
    for label, items in groups.items():
        # ↓ 复制一份并打乱，避免原始生成顺序的影响。
        shuffled = list(items)
        # ↓ 打乱。
        rng.shuffle(shuffled)
        # ↓ 训练数量。
        n_train = int(len(shuffled) * ratio)
        # ↓ 前 n_train 进训练集。
        train.extend(shuffled[:n_train])
        # ↓ 其余进测试集。
        test.extend(shuffled[n_train:])
    # ↓ 再次打乱整体顺序。
    rng.shuffle(train)
    # ↓ 打乱测试集。
    rng.shuffle(test)
    # ↓ 返回。
    return train, test


def fit_vectorizer(train_texts: list[str]) -> nlp.TFIDF:
    """在训练文本上拟合 TF-IDF。

    min_df=2 过滤模板噪声词；max_features 控制维度。
    IDF 使用平滑公式 ln((1+N)/(1+df))+1，避免除零并降低高频词权重。
    """
    # ↓ 创建向量化器。
    vectorizer = nlp.TFIDF(min_df=MIN_DF, max_features=MAX_FEATURES)
    # ↓ 拟合。
    vectorizer.fit(train_texts)
    # ↓ 返回。
    return vectorizer


def transform(rows: list[dict], vectorizer: nlp.TFIDF) -> np.ndarray:
    """把训练行转成“TF-IDF + 结构化特征”的拼接矩阵。

    注意：这里刻意不做逐列标准化。TF-IDF 的稀有词列标准差极小，
    逐列标准化会把 z 分数放大到几十甚至上百，MLP 的 ReLU 大量死亡，
    实测准确率会退化到随机水平。TF-IDF 行本身已 L2 归一化（取值 0~1），
    因此只需把结构化 one-hot 乘以 STRUCTURED_SCALE，让年龄/病程信号不被近千维文本淹没。
    """
    # ↓ 文本向量矩阵 (n, vocab)；先做否定从句清理，保证训练与推理的文本分布一致。
    text_matrix = vectorizer.transform([canonicalize(row["text"]) for row in rows])
    # ↓ 结构化特征列表。
    structured = [build_structured(row["duration_days"], row["severity"], row["age_group"]) for row in rows]
    # ↓ 转成矩阵并联。
    structured_matrix = np.vstack(structured) if structured else np.zeros((0, 10))
    # ↓ 结构化特征放大，避免被数百维文本特征淹没。
    structured_matrix = structured_matrix * STRUCTURED_SCALE
    # ↓ 水平拼接：文本在前、结构化在后，顺序必须与运行时一致。
    return np.hstack([text_matrix, structured_matrix])


def macro_f1(report: dict) -> float:
    """从 classification_report 中计算宏平均 F1。

    宏平均先求每个类别的 F1，再取算术平均，对类别不平衡更敏感，
    比总体准确率更能反映“每个科室是否都被识别出来”。
    """
    # ↓ 收集所有类别的 F1（排除 accuracy 汇总键）。
    values = [v["f1"] for k, v in report.items() if k != "accuracy"]
    # ↓ 没有类别时返回 0。
    return round(float(np.mean(values)), 4) if values else 0.0


def fit_queue_parameters(departments: list[dict], rng: np.random.Generator) -> dict:
    """用模拟数据拟合每个科室的 M/M/c 参数。

    真实医院里 λ（到达率）与 μ（单医生服务率）需要从挂号与问诊日志估计。
    本项目没有真实日志，因此：
    1. 以 departments.json 的配置值作为“真实生成过程”；
    2. 按指数分布采样到达间隔与服务时长（M/M/c 的标准假设）；
    3. 用最大似然估计 λ_hat = n / Σ间隔，μ_hat = n / Σ服务时长。

    指数分布的 MLE 就是样本均值的倒数，这一步是真实计算，不是把配置值原样抄回。
    """
    # ↓ 每个科室模拟的样本数：500 条足够让估计误差小于 5%。
    n = 500
    # ↓ 结果容器。
    fitted = {}
    # ↓ 逐科室。
    for dept in departments:
        # ↓ 配置到达率（人/小时）。
        lam = max(0.1, float(dept.get("arrival_rate", 6.0)))
        # ↓ 配置服务率（人/医生/小时）。
        mu = max(0.1, float(dept.get("service_rate", 4.0)))
        # ↓ 采样到达间隔（小时）：指数分布 scale = 1/λ。
        inter_arrivals = rng.exponential(1.0 / lam, size=n)
        # ↓ 采样服务时长（小时）：指数分布 scale = 1/μ。
        service_times = rng.exponential(1.0 / mu, size=n)
        # ↓ 到达率 MLE：样本数 / 总观察时长。
        lam_hat = n / float(np.sum(inter_arrivals))
        # ↓ 服务率 MLE。
        mu_hat = n / float(np.sum(service_times))
        # ↓ 服务时长均值（分钟）。
        service_mean_min = float(np.mean(service_times) * 60.0)
        # ↓ 服务时长标准差（分钟）。
        service_std_min = float(np.std(service_times) * 60.0)
        # ↓ 写入结果；同时保留配置值，便于报告展示估计误差。
        fitted[dept["id"]] = {
            "lambda_per_hour": round(float(lam_hat), 4),
            "mu_per_doctor_hour": round(float(mu_hat), 4),
            "configured_lambda": lam,
            "configured_mu": mu,
            "lambda_relative_error": round(abs(lam_hat - lam) / lam, 4),
            "mu_relative_error": round(abs(mu_hat - mu) / mu, 4),
            "service_minutes_mean": round(service_mean_min, 2),
            "service_minutes_std": round(service_std_min, 2),
            "samples": n,
        }
    # ↓ 返回整体结构。
    return {
        "method": "Maximum likelihood on simulated exponential inter-arrival and service times",
        "seed": SEED,
        "samples_per_department": n,
        "departments": fitted,
        "note": "lambda_hat = n / sum(inter-arrival hours); mu_hat = n / sum(service hours).",
    }


def main() -> int:
    """训练入口：数据合成 → 特征 → 训练 → 评估 → 保存。"""
    # ↓ 记录开始时间。
    started = time.time()
    # ↓ 创建 Python 随机数生成器。
    rng = random.Random(SEED)
    # ↓ 创建 NumPy 随机数生成器（用于指数分布采样）。
    np_rng = np.random.default_rng(SEED)
    # ↓ 读取科室。
    departments = load_departments()
    # ↓ 科室 id 列表，同时也是标签顺序。
    labels = [d["id"] for d in departments]
    # ↓ 合成数据。
    rows = build_dataset(departments, rng)
    # ↓ 分层切分。
    train_rows, test_rows = stratified_split(rows, TRAIN_RATIO, rng)
    # ↓ 打印数据规模。
    print(
        "[data] departments=%d samples=%d train=%d test=%d" % (len(labels), len(rows), len(train_rows), len(test_rows)))
    # ↓ 拟合 TF-IDF（只用训练集）。
    vectorizer = fit_vectorizer([row["text"] for row in train_rows])
    # ↓ 打印词表大小。
    print("[tfidf] vocab=%d min_df=%d max_features=%d" % (len(vectorizer.vocab), MIN_DF, MAX_FEATURES))
    # ↓ 转换训练集（已包含 L2 归一化与结构化缩放，不再做逐列标准化）。
    X_train = transform(train_rows, vectorizer)
    # ↓ 转换测试集。
    X_test = transform(test_rows, vectorizer)
    # ↓ 保存可逆的“伪标准化”参数：均值 0、标准差 1。
    #   运行时统一执行 (x - mean) / std，这样即使将来改回标准化也不必改推理代码。
    mean = np.zeros(X_train.shape[1], dtype=np.float64)
    # ↓ 标准差为 1。
    std = np.ones(X_train.shape[1], dtype=np.float64)
    # ↓ 训练标签。
    y_train = [row["label"] for row in train_rows]
    # ↓ 测试标签。
    y_test = [row["label"] for row in test_rows]
    # ↓ 输入维度。
    input_dim = int(X_train.shape[1])
    # ↓ 隐藏层结构：64 → 32，两层足以拟合 TF-IDF 的稀疏特征。
    hidden = (64, 32)

    # ------------------------------ MLP 主模型 ------------------------------
    # ↓ 打印开始训练。
    print("[mlp] training hidden=%s epochs=180" % (hidden,))
    # ↓ 创建 MLP：学习率 0.08、L2 1e-4、批量 32、固定种子。
    net = ml.MLP(hidden=hidden, epochs=180, lr=0.08, l2=1e-4, seed=SEED, batch_size=32)
    # ↓ 训练。
    net.fit(X_train, y_train)
    # ↓ 训练集概率。
    train_proba = net.predict_proba(X_train)
    # ↓ 训练集预测。
    train_pred = [net.classes[int(i)] for i in np.argmax(train_proba, axis=1)]
    # ↓ 测试集概率。
    test_proba = net.predict_proba(X_test)
    # ↓ 测试集预测。
    test_pred = [net.classes[int(i)] for i in np.argmax(test_proba, axis=1)]
    # ↓ 测试集准确率。
    test_acc = ml.accuracy(y_test, test_pred)
    # ↓ 训练集准确率。
    train_acc = ml.accuracy(y_train, train_pred)
    # ↓ 每类指标报告。
    report = ml.classification_report(y_test, test_pred, labels)
    # ↓ 宏平均 F1。
    f1 = macro_f1(report)
    # ↓ 打印结果。
    print("[mlp] train_acc=%.4f test_acc=%.4f macro_f1=%.4f loss=%.4f" % (
        train_acc, test_acc, f1, net.loss_history[-1] if net.loss_history else 0.0))

    # ------------------------------ 逻辑回归基线 ------------------------------
    # ↓ 训练一个线性基线，用于说明 MLP 的非线性收益（或差距）。
    print("[logreg] training baseline")
    # ↓ 创建逻辑回归：学习率 0.5、600 轮、L2 1e-3。
    logreg = ml.LogisticRegression(lr=0.5, epochs=600, l2=1e-3, seed=SEED)
    # ↓ 训练。
    logreg.fit(X_train, y_train)
    # ↓ 预测测试集。
    logreg_pred = [logreg.classes[int(i)] for i in np.argmax(logreg.predict_proba(X_test), axis=1)]
    # ↓ 基线准确率。
    logreg_acc = ml.accuracy(y_test, logreg_pred)
    # ↓ 打印。
    print("[logreg] test_acc=%.4f" % logreg_acc)

    # ------------------------------ 真实风格示例集评估 ------------------------------
    # ↓ 合成测试集与手写示例的风格不同：手写句子更长、更口语化，还包含否定句。
    #   单独评估这 7 条示例，可以暴露模型在“模板外文本”上的泛化能力，
    #   指标会原样写入 triage_metrics.json，避免只报告漂亮的合成测试集数字。
    sample_path = os.path.join(ROOT, "data_seed", "sample_cases.json")
    # ↓ 读取示例病例；失败时用空列表。
    try:
        # ↓ 打开文件。
        with open(sample_path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            sample_cases = json.load(fh).get("cases", [])
    except Exception:
        # ↓ 失败降级。
        sample_cases = []
    # ↓ 命中数与明细。
    realistic_hits = 0
    # ↓ 明细列表。
    realistic_details = []
    # ↓ 逐条评估。
    for case in sample_cases:
        # ↓ 拼接该条的特征：文本 TF-IDF + 结构化特征；同样先清理否定从句。
        case_text = vectorizer.transform([canonicalize(case.get("symptoms_zh", ""))])
        # ↓ 结构化特征并按训练时的比例缩放。
        case_struct = build_structured(float(case.get("duration_days", 1.0)), case.get("severity", "moderate"),
                                       case.get("age_group", "adult")).reshape(1, -1) * STRUCTURED_SCALE
        # ↓ 水平拼接。
        case_x = np.hstack([case_text, case_struct])
        # ↓ 模型概率。
        case_probs = net.predict_proba(case_x)[0]
        # ↓ 预测类别。
        case_pred = str(net.classes[int(np.argmax(case_probs))])
        # ↓ 期望类别。
        expected = case.get("expected_department", "")
        # ↓ 是否命中。
        hit = bool(expected and case_pred == expected)
        # ↓ 累计。
        realistic_hits += 1 if hit else 0
        # ↓ 记录明细，便于报告解释错误。
        realistic_details.append({
            "key": case.get("key", ""),
            "expected": expected,
            "predicted": case_pred,
            "hit": hit,
            "top_probability": round(float(np.max(case_probs)), 4),
        })
    # ↓ 计算示例集准确率。
    realistic_acc = round(realistic_hits / max(1, len(sample_cases)), 4)
    # ↓ 打印，训练时立即看到泛化情况。
    print("[samples] realistic_sample_accuracy=%.4f (%d/%d)" % (realistic_acc, realistic_hits, len(sample_cases)))

    # ↓ 英文示例单独评估：界面默认英文，必须确认英文主诉也能得到正确科室。
    realistic_hits_en = 0
    # ↓ 英文明细。
    realistic_details_en = []
    # ↓ 逐条评估英文文本。
    for case in sample_cases:
        # ↓ 英文文本转 TF-IDF。
        case_text = vectorizer.transform([canonicalize(case.get("symptoms_en", ""))])
        # ↓ 结构化特征。
        case_struct = build_structured(float(case.get("duration_days", 1.0)), case.get("severity", "moderate"),
                                       case.get("age_group", "adult")).reshape(1, -1) * STRUCTURED_SCALE
        # ↓ 拼接。
        case_x = np.hstack([case_text, case_struct])
        # ↓ 概率。
        case_probs = net.predict_proba(case_x)[0]
        # ↓ 预测。
        case_pred = str(net.classes[int(np.argmax(case_probs))])
        # ↓ 期望。
        expected = case.get("expected_department", "")
        # ↓ 命中。
        hit = bool(expected and case_pred == expected)
        # ↓ 累计。
        realistic_hits_en += 1 if hit else 0
        # ↓ 明细。
        realistic_details_en.append({
            "key": case.get("key", ""),
            "expected": expected,
            "predicted": case_pred,
            "hit": hit,
            "top_probability": round(float(np.max(case_probs)), 4),
        })
    # ↓ 英文准确率。
    realistic_acc_en = round(realistic_hits_en / max(1, len(sample_cases)), 4)
    # ↓ 打印。
    print("[samples-en] realistic_sample_accuracy=%.4f (%d/%d)" % (
        realistic_acc_en, realistic_hits_en, len(sample_cases)))

    # ------------------------------ 排队参数拟合 ------------------------------
    # ↓ 模拟并拟合 λ/μ。
    queue_params = fit_queue_parameters(departments, np_rng)
    # ↓ 打印一个示例。
    sample_dept = departments[0]["id"]
    print("[queue] %s lambda=%.3f mu=%.3f" % (sample_dept, queue_params["departments"][sample_dept]["lambda_per_hour"],
                                              queue_params["departments"][sample_dept]["mu_per_doctor_hour"]))

    # ------------------------------ 保存模型 ------------------------------
    # ↓ 模型目录。
    model_dir = os.path.join(ROOT, "models")
    # ↓ 确保目录存在。
    os.makedirs(model_dir, exist_ok=True)
    # ↓ MLP 权重字典：每个全连接层一个 w/b。
    arrays = {
        "classes": np.asarray(net.classes, dtype=str),
        "mean": mean,
        "std": std,
        "input_dim": np.asarray([input_dim], dtype=np.int64),
    }
    # ↓ 逐层写入权重与偏置。
    for i, (w, b) in enumerate(zip(net.weights, net.biases)):
        # ↓ 第 i 层权重。
        arrays["w" + str(i)] = w
        # ↓ 第 i 层偏置。
        arrays["b" + str(i)] = b
    # ↓ 保存压缩 npz；allow_pickle=False 更安全，字符串数组用 Unicode dtype。
    np.savez_compressed(os.path.join(model_dir, "triage_mlp.npz"), **arrays)
    # ↓ 保存逻辑回归基线。
    np.savez_compressed(
        os.path.join(model_dir, "triage_logreg.npz"),
        W=logreg.W,
        b=logreg.b,
        classes=np.asarray(logreg.classes, dtype=str),
        mean=mean,
        std=std,
    )
    # ↓ 保存 TF-IDF 词表与 IDF。
    vectorizer_payload = {
        "vocab": vectorizer.vocab,
        "idf": [float(v) for v in vectorizer.idf],
        "terms": [term for term, _ in sorted(vectorizer.vocab.items(), key=lambda kv: kv[1])],
        "min_df": MIN_DF,
        "max_features": MAX_FEATURES,
        "structured": {
            "age_order": AGE_ORDER,
            "severity_order": SEVERITY_ORDER,
            "duration_buckets": DURATION_BUCKETS,
        },
    }
    # ↓ 写入 JSON。
    with open(os.path.join(model_dir, "triage_vectorizer.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文词表。
        json.dump(vectorizer_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 保存排队参数。
    with open(os.path.join(model_dir, "queue_params.json"), "w", encoding="utf-8") as fh:
        # ↓ 缩进便于人工检查。
        json.dump(queue_params, fh, ensure_ascii=False, indent=2)
    # ↓ 计算总耗时。
    elapsed = round(time.time() - started, 2)
    # ↓ 汇总指标。
    metrics = {
        "name": "triage-mlp",
        "model_type": "MLP (2 hidden layers, ReLU, softmax)",
        "algorithm": "TF-IDF text features + structured age/severity/duration features -> MLP",
        "preprocessing": "TF-IDF rows are L2-normalized; structured one-hot features are scaled by 2.0; no per-column standardization (sparse columns would explode z-scores).",
        "hidden": list(hidden),
        "epochs": 180,
        "learning_rate": 0.08,
        "l2": 1e-4,
        "batch_size": 32,
        "seed": SEED,
        "labels": labels,
        "label_names_zh": {d["id"]: d["name_zh"] for d in departments},
        "label_names_en": {d["id"]: d["name_en"] for d in departments},
        "vocab_size": len(vectorizer.vocab),
        "structured_features": len(AGE_ORDER) + len(SEVERITY_ORDER) + len(DURATION_BUCKETS),
        "input_dim": input_dim,
        "samples": len(rows),
        "train_samples": len(train_rows),
        "test_samples": len(test_rows),
        "train_accuracy": round(float(train_acc), 4),
        "test_accuracy": round(float(test_acc), 4),
        "macro_f1": f1,
        "logreg_test_accuracy": round(float(logreg_acc), 4),
        "realistic_sample_accuracy": realistic_acc,
        "realistic_samples": realistic_details,
        "realistic_sample_accuracy_en": realistic_acc_en,
        "realistic_samples_en": realistic_details_en,
        "per_class": {k: v for k, v in report.items() if k != "accuracy"},
        "confusion_matrix": ml.confusion_matrix(y_test, test_pred, labels).tolist(),
        "confusion_labels": labels,
        "final_loss": round(float(net.loss_history[-1]) if net.loss_history else 0.0, 4),
        "training_seconds": elapsed,
        "dataset": "synthetic bilingual symptom utterances generated from department symptom templates",
        "disclaimer": "Teaching prototype; metrics are measured on synthetic held-out data, not on real patients.",
    }
    # ↓ 写入指标文件。
    with open(os.path.join(model_dir, "triage_metrics.json"), "w", encoding="utf-8") as fh:
        # ↓ 保存。
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    # ↓ 打印产物位置。
    print("[save] models/triage_mlp.npz, triage_vectorizer.json, triage_metrics.json, queue_params.json")
    # ↓ 打印总耗时。
    print("[done] %.2f s" % elapsed)
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 只有直接运行脚本时才执行训练，被其它模块 import 时不会产生副作用。
if __name__ == "__main__":
    # ↓ 以返回值作为进程退出码，便于构建脚本判断成功与否。
    sys.exit(main())
