# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中英文文案，必须使用 UTF-8。
"""
domain.py —— 智能分诊导诊系统（TriageGo）的业务后端。

核心流程（一次分诊）：
1. 接收自由文本症状 + 病程 / 严重度 / 年龄组；
2. 先用专家规则扫描“红旗症状”（胸痛伴冷汗、中风征象、大出血等），命中最严重级别时
   把急诊置顶，避免统计模型压过安全规则；
3. 用训练好的 TF-IDF + MLP 计算 12 个科室的后验概率，再与知识库关键词覆盖率做
   加权融合，得到可解释的科室排序；
4. 每个科室用 M/M/c 排队模型估算当前负载下的候诊时间（含 Erlang C 等待概率、
   稳态队长、现有积压清理时间与 P90 等待）；
5. 从离线语料库检索相关健康提示，作为“知识库依据”返回；
6. 保存分诊记录，支持历史列表 / 详情 / 删除、个人统计、模型卡片与管理端总览。

所有接口位于 /api/domain 下，除健康检查外都需要登录；管理员可额外查看全站数据。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读取种子数据、序列化分诊结果。
import logging  # ↑ 记录模型加载与降级信息。
import math  # ↑ Erlang C 公式需要阶乘、指数与对数。
import os  # ↑ 拼接模型与种子文件路径。
import re  # ↑ 否定词检测、输入合法性校验。
from collections import Counter  # ↑ 统计红旗出现次数与科室分布。
from datetime import datetime, timedelta, timezone  # ↑ 生成时间戳与“北京时间”模拟负载。

import numpy as np  # ↑ 模型推理与特征拼接。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径配置、数据层、离线检索模型。
from .auth import login_required  # ↑ 所有业务接口默认要求登录。
from .core import ml, nlp  # ↑ NumPy 版 MLP、softmax、TF-IDF 与分词器。

# ↓ 业务蓝图：统一前缀 /api/domain，避免与平台接口冲突。
bp = Blueprint("triage_go", __name__, url_prefix="/api/domain")

# ↓ 模块级日志器：模型缺失时记录告警，方便排查打包后“模型没带上”的问题。
logger = logging.getLogger("domain.triage")

# ------------------------------ 基础常量 ------------------------------

# ↓ 年龄组白名单：与训练脚本 AGE_ORDER 完全一致。
AGE_GROUPS = ["child", "teen", "adult", "senior"]
# ↓ 严重度白名单：与训练脚本 SEVERITY_ORDER 完全一致。
SEVERITIES = ["mild", "moderate", "severe"]
# ↓ 病程分桶：与训练脚本 DURATION_BUCKETS 完全一致。
DURATION_BUCKETS = ["acute", "subacute", "chronic"]

# ↓ 年龄组的中英文显示名，同时用于统计汇总。
AGE_LABELS = {
    "child": {"en": "Child (0-12)", "zh": "儿童（0-12 岁）"},
    "teen": {"en": "Teen (13-17)", "zh": "青少年（13-17 岁）"},
    "adult": {"en": "Adult (18-59)", "zh": "成人（18-59 岁）"},
    "senior": {"en": "Senior (60+)", "zh": "老年（60 岁以上）"},
}

# ↓ 严重度的中英文显示名。
SEVERITY_LABELS = {
    "mild": {"en": "Mild", "zh": "轻微"},
    "moderate": {"en": "Moderate", "zh": "中等"},
    "severe": {"en": "Severe", "zh": "严重"},
}

# ↓ 结构化特征缩放系数：必须与 ml/train_triage.py 的 STRUCTURED_SCALE 完全一致。
#   年龄/严重度/病程只有 10 维，而 TF-IDF 有近千维；放大到 2.0 才能让儿童/老年先验真正影响网络。
STRUCTURED_SCALE = 2.0


def _load_json(path: str, default):
    """安全读取 JSON 文件：缺失或损坏时返回默认值。

    为什么要这样写：单文件 EXE 可能因为杀毒软件、磁盘错误或旧版本升级导致
    个别资源缺失；一个文件读不到不应该让整个应用无法启动，而应降级运行。
    """
    # ↓ 用 try 包裹所有 IO 与解析异常。
    try:
        # ↓ 以 UTF-8 打开。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 记录告警（不抛异常），返回调用方给的默认值。
        logger.warning("Could not load JSON resource: %s", path)
        # ↓ 返回默认。
        return default


# ↓ 科室知识库：包含 departments 数组、就诊清单与排队假设。
DEPARTMENT_DATA = _load_json(os.path.join(config.SEED_DIR, "departments.json"), {})
# ↓ 科室列表；兼容直接是数组的格式。
DEPARTMENTS = DEPARTMENT_DATA.get("departments", []) if isinstance(DEPARTMENT_DATA, dict) else []
# ↓ 科室 id → 科室字典，便于 O(1) 查找。
DEPARTMENT_MAP = {str(d.get("id")): d for d in DEPARTMENTS if d.get("id")}
# ↓ 就诊清单：前端“就诊指南”页逐项勾选。
CHECKLIST = DEPARTMENT_DATA.get("checklist", []) if isinstance(DEPARTMENT_DATA, dict) else []
# ↓ 排队模型假设（中英文），随接口返回，前端如实展示。
QUEUE_ASSUMPTIONS = DEPARTMENT_DATA.get("queue_assumptions", {"en": "", "zh": ""}) if isinstance(DEPARTMENT_DATA,
                                                                                                 dict) else {"en": "",
                                                                                                             "zh": ""}

# ↓ 红旗规则文件。
RED_FLAG_DATA = _load_json(os.path.join(config.SEED_DIR, "red_flags.json"), {})
# ↓ 规则列表。
RED_FLAGS = RED_FLAG_DATA.get("red_flags", []) if isinstance(RED_FLAG_DATA, dict) else []
# ↓ 红旗免责声明。
RED_FLAG_DISCLAIMER = RED_FLAG_DATA.get("disclaimer", {"en": "", "zh": ""}) if isinstance(RED_FLAG_DATA, dict) else {
    "en": "", "zh": ""}

# ↓ 示例病例：前端“一键载入示例”使用，方便老师快速体验。
SAMPLE_DATA = _load_json(os.path.join(config.SEED_DIR, "sample_cases.json"), {})
# ↓ 病例数组。
SAMPLE_CASES = SAMPLE_DATA.get("cases", []) if isinstance(SAMPLE_DATA, dict) else []

# ↓ 离线检索模型：语料包含科室说明、红旗提示、排队解释与就诊准备知识。
CORPUS = llm.get_engine("triage_go", ["corpus.json"])

# ------------------------------ 模型加载 ------------------------------

# ↓ 模型指标文件（准确率、宏 F1、混淆矩阵等）。
METRICS = _load_json(os.path.join(config.MODEL_DIR, "triage_metrics.json"), {})
# ↓ 队列拟合参数文件。
QUEUE_PARAMS = _load_json(os.path.join(config.MODEL_DIR, "queue_params.json"), {})
# ↓ TF-IDF 词表与 IDF 文件。
VECTORIZER_DATA = _load_json(os.path.join(config.MODEL_DIR, "triage_vectorizer.json"), {})

# ↓ 运行时 TF-IDF 对象；None 表示模型文件缺失，将降级为关键词规则。
TFIDF = None
# ↓ 词表规模，供模型卡片展示。
VOCAB_SIZE = 0
# ↓ 只有词表与 IDF 长度一致时才可用，否则视为损坏。
if isinstance(VECTORIZER_DATA, dict) and VECTORIZER_DATA.get("vocab") and VECTORIZER_DATA.get("idf"):
    # ↓ 用 try 包裹，避免坏文件让应用起不来。
    try:
        # ↓ 创建与训练时同类型的向量化器。
        _tfidf = nlp.TFIDF(min_df=int(VECTORIZER_DATA.get("min_df", 1)),
                           max_features=int(VECTORIZER_DATA.get("max_features", 4000)))
        # ↓ 直接注入已训练的词表。
        _tfidf.vocab = {str(k): int(v) for k, v in VECTORIZER_DATA["vocab"].items()}
        # ↓ 注入 IDF 向量。
        _tfidf.idf = np.asarray(VECTORIZER_DATA["idf"], dtype=np.float64)
        # ↓ 校验：IDF 长度必须覆盖词表最大下标。
        if len(_tfidf.idf) >= (max(_tfidf.vocab.values()) + 1):
            # ↓ 校验通过，启用。
            TFIDF = _tfidf
            # ↓ 记录规模。
            VOCAB_SIZE = len(_tfidf.vocab)
    except Exception:
        # ↓ 记录异常并保持 TFIDF=None。
        logger.exception("Failed to restore TF-IDF vectorizer")
        # ↓ 显式置空，防止半初始化状态。
        TFIDF = None


def _load_mlp():
    """加载 MLP 权重，返回 (网络, 均值, 标准差)；失败返回 (None, None, None)。

    为什么不用 pickle：npz 里只存数值与 Unicode 字符串，allow_pickle=False 更安全，
    避免加载模型时执行任意代码（医疗/教育场景都应遵循最小权限原则）。
    """
    # ↓ 模型路径。
    path = os.path.join(config.MODEL_DIR, "triage_mlp.npz")
    # ↓ 文件不存在直接返回。
    if not os.path.isfile(path):
        # ↓ 记录告警。
        logger.warning("MLP model file is missing: %s", path)
        # ↓ 返回空。
        return None, None, None
    # ↓ 读取与反序列化都可能失败。
    try:
        # ↓ 使用上下文管理器确保文件句柄关闭。
        with np.load(path, allow_pickle=False) as data:
            # ↓ 类别顺序：与训练时 np.unique 的字典序一致。
            classes = [str(item) for item in data["classes"]]
            # ↓ 统计全连接层数量（键名 w0、w1 …）。
            layers = len([key for key in data.files if key.startswith("w")])
            # ↓ 逐层取出权重。
            weights = [np.asarray(data["w" + str(i)], dtype=np.float64) for i in range(layers)]
            # ↓ 逐层取出偏置。
            biases = [np.asarray(data["b" + str(i)], dtype=np.float64) for i in range(layers)]
            # ↓ 取出标准化参数（当前为 0/1，保留接口以便将来升级）。
            mean = np.asarray(data["mean"], dtype=np.float64)
            # ↓ 标准差。
            std = np.asarray(data["std"], dtype=np.float64)
        # ↓ 隐藏层维度：除最后一层外，每个权重矩阵的输出维度。
        hidden = tuple(int(w.shape[1]) for w in weights[:-1])
        # ↓ 创建同结构的网络对象（不重新初始化权重，下面直接覆盖）。
        net = ml.MLP(hidden=hidden)
        # ↓ 覆盖权重。
        net.weights = weights
        # ↓ 覆盖偏置。
        net.biases = biases
        # ↓ 覆盖类别数组。
        net.classes = np.asarray(classes)
        # ↓ 返回。
        return net, mean, std
    except Exception:
        # ↓ 记录完整堆栈，便于排查模型版本不一致。
        logger.exception("Failed to load MLP weights")
        # ↓ 返回空。
        return None, None, None


# ↓ 加载 MLP。
PREDICTOR, MODEL_MEAN, MODEL_STD = _load_mlp()

# ↓ 逻辑回归基线（MLP 缺失时的降级方案）。
LOGREG_MODEL = None
# ↓ 只有 MLP 缺失时才尝试加载逻辑回归，正常路径不浪费内存。
if PREDICTOR is None and os.path.isfile(os.path.join(config.MODEL_DIR, "triage_logreg.npz")):
    # ↓ 用 try 包裹。
    try:
        # ↓ 读取。
        with np.load(os.path.join(config.MODEL_DIR, "triage_logreg.npz"), allow_pickle=False) as _data:
            # ↓ 权重与偏置。
            LOGREG_MODEL = {
                "W": np.asarray(_data["W"], dtype=np.float64),
                "b": np.asarray(_data["b"], dtype=np.float64),
                "classes": [str(item) for item in _data["classes"]],
                "mean": np.asarray(_data["mean"], dtype=np.float64),
                "std": np.asarray(_data["std"], dtype=np.float64),
            }
    except Exception:
        # ↓ 失败保持 None。
        logger.exception("Failed to load logistic-regression fallback")
        # ↓ 显式置空。
        LOGREG_MODEL = None

# ↓ 当前实际使用的推理方式，供 /model 接口与前端展示。
MODEL_KIND = "mlp" if PREDICTOR is not None else ("logreg" if LOGREG_MODEL is not None else "rules")
# ↓ 启动时打印一次模型状态，写入日志。
logger.info("Triage model ready: kind=%s vocab=%d labels=%d", MODEL_KIND, VOCAB_SIZE, len(METRICS.get("labels", [])))


def _canonicalize(text: str) -> str:
    """把否定从句从模型输入中移除，并归一化正向习语。

    必须与 ml/train_triage.py 的 canonicalize 完全一致：训练时对合成文本做同样处理，
    推理时才能保持特征分布一致。关键词解释与红旗规则仍使用原文（逐词判断否定），
    因此“没有发热”仍然不会作为阳性证据出现在解释里。
    """
    # ↓ 中文正向习语映射：“没有力气”表达的是乏力，不能被当成否定删除。
    positive_zh = [
        ("没有力气", "乏力"), ("没力气", "乏力"), ("没有精神", "乏力"), ("没精神", "乏力"),
        ("没有胃口", "食欲差"), ("没胃口", "食欲差"), ("没有食欲", "食欲差"), ("没食欲", "食欲差"),
        ("不想吃饭", "食欲差"), ("吃不下", "食欲差"), ("不爱吃饭", "食欲差"),
        ("不舒服", "不适"),
    ]
    # ↓ 英文正向习语映射。
    positive_en = [
        ("no energy", "fatigue"), ("no appetite", "poor appetite"),
        ("does not want to eat", "poor appetite"), ("not eating", "poor appetite"),
        ("refusing to eat", "poor appetite"), ("cannot sleep", "poor sleep"),
        ("not feeling well", "unwell"), ("feel unwell", "unwell"),
    ]
    # ↓ 先替换中文习语。
    for source, target in positive_zh:
        # ↓ 字符串替换。
        text = text.replace(source, target)
    # ↓ 再替换英文习语（大小写不敏感）。
    for source, target in positive_en:
        # ↓ 正则转义后替换，避免特殊字符。
        text = re.sub(re.escape(source), target, text, flags=re.IGNORECASE)
    # ↓ 删除中文否定从句；不使用单独的“无/不”，避免误删“无力/不适”。
    text = re.sub(r"(没有|没|否认|不伴|未见|不曾)[^，。；、,;.]{0,12}(?=[，。；、,;.]|$)", "", text)
    # ↓ 删除英文否定从句。
    text = re.sub(r"\b(no|without|not|denies|denied)\b[^,;.]{0,30}(?=[,;.]|$)", "", text, flags=re.IGNORECASE)
    # ↓ 合并连续逗号。
    text = re.sub(r"[，,]{2,}", "，", text)
    # ↓ 合并连续句号。
    text = re.sub(r"[。.]{2,}", "。", text)
    # ↓ 返回清理后的文本。
    return text.strip()


def _build_structured(duration_days: float, severity: str, age_group: str) -> np.ndarray:
    """把年龄组、严重度、病程转成 10 维 one-hot 特征。

    重要：本函数必须与 ml/train_triage.py 的 build_structured 完全一致。
    训练与推理特征顺序不一致会导致模型输入错位，准确率会跌到随机水平。
    """
    # ↓ 初始化全零向量：年龄 4 + 严重度 3 + 病程 3。
    vec = np.zeros(len(AGE_GROUPS) + len(SEVERITIES) + len(DURATION_BUCKETS), dtype=np.float64)
    # ↓ 年龄 one-hot：非法值按 adult（索引 2）处理，避免全零向量。
    vec[AGE_GROUPS.index(age_group) if age_group in AGE_GROUPS else 2] = 1.0
    # ↓ 严重度起始下标。
    sev_offset = len(AGE_GROUPS)
    # ↓ 严重度 one-hot：非法值按 moderate 处理。
    vec[sev_offset + (SEVERITIES.index(severity) if severity in SEVERITIES else 1)] = 1.0
    # ↓ 病程起始下标。
    dur_offset = len(AGE_GROUPS) + len(SEVERITIES)
    # ↓ 病程分桶：≤2 天急性、3-14 天亚急性、>14 天慢性。
    bucket = 0 if duration_days <= 2 else (1 if duration_days <= 14 else 2)
    # ↓ 写入。
    vec[dur_offset + bucket] = 1.0
    # ↓ 返回。
    return vec


def build_features(text: str, duration_days: float, severity: str, age_group: str):
    """把一次分诊输入转成模型特征；TF-IDF 缺失时返回 None。

    与训练脚本 transform 的差异：单条输入只需要一维切片，但拼接顺序与缩放完全一致：
    [TF-IDF 向量 (L2 归一化)] + [结构化 one-hot × STRUCTURED_SCALE(2.0)]。
    """
    # ↓ 没有向量化器就无法构造文本特征。
    if TFIDF is None:
        # ↓ 返回 None，让调用方走规则降级。
        return None
    # ↓ 文本向量：先清理否定从句，再交给 TF-IDF；与训练脚本的 canonicalize 对齐。
    text_vec = TFIDF.transform([_canonicalize(text)])[0]
    # ↓ 结构化特征，缩放系数与训练保持一致。
    structured = _build_structured(duration_days, severity, age_group) * STRUCTURED_SCALE
    # ↓ 拼接。
    vec = np.concatenate([text_vec, structured])
    # ↓ 维度校验：与保存的均值长度不一致说明模型与词表版本不匹配。
    if MODEL_MEAN is not None and len(vec) != len(MODEL_MEAN):
        # ↓ 记录错误。
        logger.error("Feature dimension mismatch: got %d expected %d", len(vec), len(MODEL_MEAN))
        # ↓ 返回 None 触发降级。
        return None
    # ↓ 防御：均值未加载时直接返回原始向量。
    if MODEL_MEAN is None or MODEL_STD is None:
        # ↓ 返回。
        return vec
    # ↓ 按保存的参数做（当前为恒等）变换。
    return (vec - MODEL_MEAN) / np.where(MODEL_STD < 1e-8, 1.0, MODEL_STD)


def _model_probabilities(text: str, duration_days: float, severity: str, age_group: str) -> tuple[dict, str]:
    """返回每个科室的模型概率与使用的模型类型。

    优先 MLP；MLP 不可用则逻辑回归；两者都不可用则返回空字典，
    由上层用关键词覆盖率构造“规则概率”，保证系统永远有可用输出。
    """
    # ↓ 构造特征。
    vec = build_features(text, duration_days, severity, age_group)
    # ↓ MLP 路径。
    if PREDICTOR is not None and vec is not None:
        # ↓ 增加 batch 维度后前向传播。
        probs = PREDICTOR.predict_proba(vec.reshape(1, -1))[0]
        # ↓ 类别与概率一一对应。
        return {str(label): float(p) for label, p in zip(PREDICTOR.classes, probs)}, "mlp"
    # ↓ 逻辑回归路径。
    if LOGREG_MODEL is not None and vec is not None:
        # ↓ 线性得分。
        logits = vec @ LOGREG_MODEL["W"] + LOGREG_MODEL["b"]
        # ↓ softmax 需要二维输入，因此先 reshape。
        probs = ml.softmax(logits.reshape(1, -1))[0]
        # ↓ 组装字典。
        return {str(label): float(p) for label, p in zip(LOGREG_MODEL["classes"], probs)}, "logreg"
    # ↓ 完全降级：空概率。
    return {}, "rules"


# ------------------------------ 文本匹配 ------------------------------

def _negated(text: str, start: int) -> bool:
    """判断位置 start 之前的短语是否构成否定（“没有头痛”“no fever”）。

    为什么需要：关键词是子串匹配，“没有发热”里也包含“发热”。
    如果不处理否定，系统会把患者明确否认的症状当成阳性，红旗规则也会误报。
    这里要求否定词出现在症状前 0-3 个字符内（中文）或 0-25 个字符内（英文），
    避免“不舒服，头痛”中的“不”被误判为否定“头痛”。
    """
    # ↓ 取症状前最多 6 个字符作为上下文（中文否定词通常很短）。
    prefix_zh = text[max(0, start - 6):start]
    # ↓ 中文否定：否定词后允许最多 3 个修饰字（如“没有明显”）。
    if re.search(r"(没有|没|无|否认|不伴|未见|不曾)[^，。；、,;.]{0,3}$", prefix_zh):
        # ↓ 命中否定。
        return True
    # ↓ 英文上下文取前 30 个字符。
    prefix_en = text[max(0, start - 30):start]
    # ↓ 英文否定：no / without / not / denies + 最多 4 个单词。
    if re.search(r"\b(no|without|not|denies|denied)\b[^,;.]{0,25}$", prefix_en, re.IGNORECASE):
        # ↓ 命中否定。
        return True
    # ↓ 没有否定。
    return False


def _term_present(text: str, term: str) -> bool:
    """判断某个词是否以“非否定”的形式出现在文本中。

    支持一个词出现多次：只要有一次未被否定即视为阳性；
    全部出现都被否定则视为阴性。
    """
    # ↓ 空词直接返回 False，避免死循环。
    if not term:
        # ↓ 返回。
        return False
    # ↓ 统一小写：英文大小写不敏感；中文不受影响。
    haystack = text.lower()
    # ↓ 待查词也小写。
    needle = term.lower()
    # ↓ 从位置 0 开始搜索。
    start = 0
    # ↓ 循环查找所有出现位置。
    while True:
        # ↓ 查找。
        idx = haystack.find(needle, start)
        # ↓ 找不到即结束。
        if idx < 0:
            # ↓ 返回 False。
            return False
        # ↓ 找到一次，检查前面是否否定。
        if not _negated(text, idx):
            # ↓ 未被否定，视为阳性。
            return True
        # ↓ 被否定则跳过本次，继续找下一次。
        start = idx + len(needle)
    # ↓ 语法上不会到达这里。
    return False


def _department_terms(dept: dict) -> list[str]:
    """汇总一个科室的可匹配词：典型症状 + 同义关键词（中英文）。

    去重后返回，顺序保持“症状优先、关键词补充”，让界面展示更直观。
    """
    # ↓ 结果列表。
    terms: list[str] = []
    # ↓ 逐个字段取值。
    for key in ("symptoms_zh", "symptoms_en", "keywords_zh", "keywords_en"):
        # ↓ 取列表并转为字符串。
        for item in dept.get(key, []) or []:
            # ↓ 转字符串并去空白。
            term = str(item).strip()
            # ↓ 空词跳过。
            if not term:
                # ↓ 继续下一个。
                continue
            # ↓ 英文词要求至少 3 个字符，避免 “no” 之类误匹配。
            if re.search(r"[A-Za-z]", term) and not re.search(r"[\u4e00-\u9fa5]", term) and len(term) < 3:
                # ↓ 跳过过短英文词。
                continue
            # ↓ 去重。
            if term not in terms:
                # ↓ 加入。
                terms.append(term)
    # ↓ 返回。
    return terms


def match_terms(text: str, dept: dict) -> list[str]:
    """返回输入文本中命中的科室词（已排除否定），最多 8 个。

    知识点：这是“知识库解释”的基础——前端把命中词显示为标签，
    用户能看到“为什么系统认为这是呼吸科”（例如命中了“咳嗽、黄痰、气喘”）。
    """
    # ↓ 收集命中。
    matched: list[str] = []
    # ↓ 遍历科室词表。
    for term in _department_terms(dept):
        # ↓ 未命中或已被否定则跳过。
        if not _term_present(text, term):
            # ↓ 继续。
            continue
        # ↓ 去重后加入。
        if term not in matched:
            # ↓ 追加。
            matched.append(term)
        # ↓ 最多 8 个，避免卡片过长。
        if len(matched) >= 8:
            # ↓ 提前结束。
            break
    # ↓ 长词优先展示（“呼吸困难”比“呼吸”更有信息量）。
    matched.sort(key=lambda item: len(item), reverse=True)
    # ↓ 返回。
    return matched


# ------------------------------ 红旗规则 ------------------------------

def detect_red_flags(text: str, severity: str) -> list[dict]:
    """用专家规则检测红旗症状，返回命中的规则列表（critical 在前）。

    规则判断顺序刻意放在模型之前：统计模型可能因为训练数据偏差而低估急症，
    但“胸痛 + 冷汗”“口角歪斜”“大出血”等硬约束不允许被概率覆盖。
    """
    # ↓ 命中结果。
    hits: list[dict] = []
    # ↓ 遍历规则。
    for rule in RED_FLAGS:
        # ↓ 收集本规则命中的词。
        matched: list[str] = []
        # ↓ 单条件组：任意一个词命中即可。
        for term in rule.get("any", []) or []:
            # ↓ 非否定命中。
            if _term_present(text, str(term)):
                # ↓ 记录。
                matched.append(str(term))
        # ↓ 多条件组：每个子列表至少命中一个词（逻辑与）。
        groups = rule.get("all", []) or []
        # ↓ 只有所有子组都命中，才把命中词并入 matched；否则本条规则不成立。
        if groups:
            # ↓ 收集每个子组的命中词。
            group_hits: list[list[str]] = []
            # ↓ 逐组检查。
            for group in groups:
                # ↓ 组内命中词。
                group_hit = [str(t) for t in group if _term_present(text, str(t))]
                # ↓ 记录该组命中词（可能为空）。
                group_hits.append(group_hit)
            # ↓ all(...) 为真表示每个子组都至少命中一个词。
            if all(group_hits):
                # ↓ 合并所有子组命中词。
                for group_hit in group_hits:
                    # ↓ 加入。
                    matched.extend(group_hit)
            # ↓ 任一子组为空时，不要保留前面可能已经收集的 any 命中词。
            #   例如“胸痛”单独出现但缺少“出汗/气短”时，不应触发“胸痛伴冷汗”危重规则。
            elif not any(rule.get("any", []) or []):
                # ↓ 清空，确保本条规则不成立。
                matched = []
        # ↓ 没有任何命中（且规则不是纯多条件失败）则跳过。
        if not matched:
            # ↓ 继续下一条规则。
            continue
        # ↓ 去重命中词。
        unique = []
        # ↓ 遍历。
        for term in matched:
            # ↓ 去重。
            if term not in unique:
                # ↓ 追加。
                unique.append(term)
        # ↓ 组装命中项。
        hits.append({
            "id": rule.get("id", ""),
            "severity": rule.get("severity", "urgent"),
            "label_en": rule.get("label_en", ""),
            "label_zh": rule.get("label_zh", ""),
            "advice_en": rule.get("advice_en", ""),
            "advice_zh": rule.get("advice_zh", ""),
            "department": rule.get("department", "emergency"),
            "matched_terms": unique,
        })
    # ↓ 排序：critical 优先，其次 urgent。
    hits.sort(key=lambda item: 0 if item["severity"] == "critical" else 1)
    # ↓ 返回。
    return hits


# ------------------------------ M/M/c 排队模型 ------------------------------

def _beijing_now() -> datetime:
    """返回北京时间（UTC+8）。

    项目部署在中国，科室负载按本地门诊时间波动；服务器时钟可能是 UTC，
    因此统一在代码里加 8 小时，避免不同机器时区导致看板数据不一致。
    """
    # ↓ UTC 当前时间加 8 小时。
    return datetime.now(timezone.utc) + timedelta(hours=8)


def _current_load(dept: dict, index: int) -> int:
    """返回某科室当前候诊人数（模拟值）。

    为什么要有波动：如果负载是固定常量，前端“刷新”按钮永远看到同一个数字，
    演示效果差。这里用 12 小时周期的正弦波叠加科室相位，模拟上午/下午高峰；
    幅度只有 ±3 人，不会改变科室之间的相对忙闲。所有值都是模拟数据，
    接口会明确标记 simulated=true，避免被误认为真实医院数据。
    """
    # ↓ 基础负载来自知识库配置。
    base = float(dept.get("load", 0))
    # ↓ 当前北京时间。
    now = _beijing_now()
    # ↓ 一天中的分钟数。
    minutes = now.hour * 60 + now.minute
    # ↓ 正弦波：周期 12 小时（2π/12 = π/6），相位随科室下标错开。
    wave = 2.5 * math.sin((minutes / 60.0) * (math.pi / 6.0) + index * 0.9)
    # ↓ 叠加并四舍五入，且不能为负。
    return max(0, int(round(base + wave)))


def mmc_queue(arrival_rate: float, service_rate: float, doctors: int, load: int) -> dict:
    """M/M/c 排队模型：返回等待时间、队长、利用率与稳定性。

    参数：
    - arrival_rate：λ，患者到达率（人/小时），泊松过程；
    - service_rate：μ，单个医生服务率（人/小时），指数分布服务时间；
    - doctors：c，并行接诊的医生数；
    - load：当前已经排队的人数（来自模拟负载快照）。

    公式（ρ < 1 时）：
        a = λ / μ                       （提供的负载，单位 Erlang）
        ρ = a / c                       （系统利用率）
        P0 = [Σ_{k=0}^{c-1} a^k/k! + (a^c/c!)/(1-ρ)]^{-1}
        P_wait = (a^c/c!) * (1/(1-ρ)) * P0        （Erlang C：到达后需要等待的概率）
        Lq = P_wait * ρ / (1-ρ)                   （稳态平均排队长度）
        Wq = Lq / λ                               （稳态平均排队时间，小时）

    当前积压：已经等待的 load 人按 c·μ 的速率消化，
        backlog = load / (c μ) 小时。
    新患者总等待 ≈ Wq + backlog。

    ρ ≥ 1 时系统不稳定，稳态公式发散；此时给出“保守估计”：
        积压清理时间 + 30 分钟基础延迟 + 超载惩罚，并返回 stable=false。
    这是工程上的有限估计，不是精确解析解，前端会显示“saturated”提示。
    """
    # ↓ 医生数至少 1。
    c = max(1, int(doctors or 1))
    # ↓ 到达率下限：避免除零；0.01 人/小时近似“几乎没人”。
    lam = max(0.01, float(arrival_rate or 0.01))
    # ↓ 服务率下限。
    mu = max(0.01, float(service_rate or 0.01))
    # ↓ 当前积压人数不得为负。
    backlog_people = max(0, int(load or 0))
    # ↓ 提供负载 a。
    offered = lam / mu
    # ↓ 利用率 ρ。
    rho = offered / c
    # ↓ 单个患者平均服务时间（分钟）：指数分布均值 1/μ。
    service_minutes = 60.0 / mu
    # ↓ 现有积压的清理时间（分钟）：load 人 ÷ (c μ 人/小时)。
    backlog_minutes = backlog_people / (c * mu) * 60.0
    # ↓ 不稳定分支：利用率 ≥ 100%。
    if rho >= 0.999:
        # ↓ 超载惩罚：利用率越高，等待增长越快（线性近似，封顶）。
        overload = min(120.0, (rho - 1.0) * 120.0)
        # ↓ 总等待 = 清理积压 + 30 分钟基础延迟 + 超载惩罚。
        wait = backlog_minutes + 30.0 + overload
        # ↓ 等待概率视为 1（系统一直有队列）。
        p_wait = 1.0
        # ↓ 稳态队长公式失效，用“当前积压 + 每小时净增”近似。
        lq = backlog_people + max(0.0, lam - c * mu)
        # ↓ P90 在饱和时没有稳定分布，用 1.6 倍均值作保守上界。
        p90 = wait * 1.6
        # ↓ 状态。
        status = "saturated"
        # ↓ 是否稳定。
        stable = False
    # ↓ 稳定分支：标准 Erlang C。
    else:
        # ↓ 求和项 Σ a^k/k!，k 从 0 到 c-1。
        series = sum((offered ** k) / math.factorial(k) for k in range(c))
        # ↓ 尾部项 (a^c/c!) * 1/(1-ρ)。
        tail = (offered ** c) / math.factorial(c) * (1.0 / (1.0 - rho))
        # ↓ 空系统概率 P0。
        p0 = 1.0 / (series + tail)
        # ↓ Erlang C：新到达需要等待的概率。
        p_wait = tail * p0
        # ↓ 稳态平均排队长度 Lq。
        lq = p_wait * rho / (1.0 - rho)
        # ↓ 稳态平均等待 Wq（小时）。
        wq_hours = lq / lam
        # ↓ 总等待（分钟）= 稳态等待 + 现有积压清理时间。
        wait = wq_hours * 60.0 + backlog_minutes
        # ↓ 计算 P90：P(Wq > t) = P_wait * exp(-(cμ-λ)t)。
        #   当 P_wait ≤ 0.1 时，90% 的患者无需等待，P90 等待就是积压清理时间。
        if p_wait > 0.1:
            # ↓ 解 0.1 = p_wait * exp(-(cμ-λ)t) 得到 t。
            t90_hours = -math.log(0.1 / p_wait) / max(1e-9, c * mu - lam)
            # ↓ 转分钟并加上积压。
            p90 = t90_hours * 60.0 + backlog_minutes
        else:
            # ↓ 大多数患者直接就诊。
            p90 = backlog_minutes
        # ↓ 状态阈值：60% 以下舒适、85% 以下尚可、100% 以下繁忙。
        if rho < 0.6:
            # ↓ 低负载。
            status = "low"
        elif rho < 0.85:
            # ↓ 中等负载。
            status = "moderate"
        else:
            # ↓ 高负载。
            status = "high"
        # ↓ 稳定。
        stable = True
    # ↓ 等待时间封顶 360 分钟，避免极端参数给出无意义的巨大数字。
    wait_capped = min(wait, 360.0)
    # ↓ P90 封顶 480 分钟。
    p90_capped = min(p90, 480.0)
    # ↓ 返回结构化结果；所有数值转 Python float/int，保证 jsonify 可序列化。
    return {
        "wait_minutes": round(float(wait_capped), 1),
        "wait_p90_minutes": round(float(p90_capped), 1),
        "waiting": int(backlog_people),
        "queue_length": round(float(lq + backlog_people), 1),
        "stable_length": round(float(lq), 1),
        "utilization": round(float(rho), 3),
        "offered_load": round(float(offered), 2),
        "p_wait": round(float(p_wait), 3),
        "arrival_per_hour": round(float(lam), 2),
        "service_per_doctor_hour": round(float(mu), 2),
        "service_minutes": round(float(service_minutes), 1),
        "doctors": c,
        "status": status,
        "stable": bool(stable),
    }


def _department_queue(dept: dict, index: int) -> dict:
    """计算某科室的排队信息：优先使用训练脚本拟合出的 λ 与 μ。

    拟合参数来自 models/queue_params.json；缺失时回退到 departments.json 的配置值。
    当前候诊人数由 _current_load 生成模拟快照。
    """
    # ↓ 科室 id。
    dept_id = str(dept.get("id"))
    # ↓ 拟合参数。
    fitted = QUEUE_PARAMS.get("departments", {}).get(dept_id, {}) if isinstance(QUEUE_PARAMS, dict) else {}
    # ↓ 到达率：拟合值优先。
    lam = fitted.get("lambda_per_hour", dept.get("arrival_rate", 6.0))
    # ↓ 服务率：拟合值优先。
    mu = fitted.get("mu_per_doctor_hour", dept.get("service_rate", 4.0))
    # ↓ 医生数来自知识库（人员配置，不是统计量）。
    doctors = int(dept.get("doctors", 1))
    # ↓ 当前积压。
    load = _current_load(dept, index)
    # ↓ 调用 M/M/c。
    return mmc_queue(lam, mu, doctors, load)


# ------------------------------ 分诊主流程 ------------------------------

def _fallback_probabilities(text: str) -> dict:
    """模型不可用时的规则概率：用关键词命中数构造相对分数。

    这不是“假装有模型”，而是明确的降级路径：每个科室至少 0.1 的基础分，
    再按命中词占比分配剩余 0.9。前端会显示 model=“rules”，用户能看出差异。
    """
    # ↓ 每个科室的命中词数。
    counts = {}
    # ↓ 逐科室统计。
    for dept in DEPARTMENTS:
        # ↓ 命中词数量。
        counts[str(dept["id"])] = len(match_terms(text, dept))
    # ↓ 总命中数。
    total = sum(counts.values()) or 1
    # ↓ 组装概率。
    return {dept_id: round(0.1 + 0.9 * (count / total), 4) for dept_id, count in counts.items()}


def _rank_departments(text: str, probabilities: dict, duration_days: float, severity: str, age_group: str) -> list[
    dict]:
    """生成带解释、置信度与排队估计的科室排序。

    排序分数 = 0.78 × MLP 概率 + 0.22 × 关键词覆盖率。
    为什么不是纯概率：MLP 在合成数据上很强，但对“宝宝高烧”这类词，
    知识库命中能提供更直观的证据；22% 的权重足以在概率接近时改善顺序，
    又不会推翻模型的主要判断。前端同时展示原始概率与命中词，保持透明。
    """
    # ↓ 结果列表。
    items: list[dict] = []
    # ↓ 逐科室。
    for index, dept in enumerate(DEPARTMENTS):
        # ↓ 科室 id。
        dept_id = str(dept.get("id"))
        # ↓ 模型概率。
        prob = float(probabilities.get(dept_id, 0.0))
        # ↓ 命中词。
        matched = match_terms(text, dept)
        # ↓ 关键词覆盖率：4 个词即视为满分。
        keyword_score = min(1.0, len(matched) / 4.0)
        # ↓ 融合分数。
        score = 0.78 * prob + 0.22 * keyword_score
        # ↓ 排队估计。
        queue = _department_queue(dept, index)
        # ↓ 解释文案（英文）：优先说命中词，没有命中就说明是分类器判断。
        if matched:
            # ↓ 有命中。
            reason_en = "Matched terms: " + ", ".join(matched[:5]) + ". Classifier posterior " + str(
                round(prob * 100, 1)) + "%."
        else:
            # ↓ 无命中。
            reason_en = "No direct keyword match; ranked by the classifier (posterior " + str(
                round(prob * 100, 1)) + "%)."
        # ↓ 解释文案（中文）。
        if matched:
            # ↓ 有命中。
            reason_zh = "命中词：" + "、".join(matched[:5]) + "。分类器后验 " + str(round(prob * 100, 1)) + "%。"
        else:
            # ↓ 无命中。
            reason_zh = "没有直接命中知识库关键词，排序来自分类器（后验 " + str(round(prob * 100, 1)) + "%）。"
        # ↓ 追加科室项。
        items.append({
            "department": dept_id,
            "name_en": dept.get("name_en", dept_id),
            "name_zh": dept.get("name_zh", dept_id),
            "description_en": dept.get("description_en", ""),
            "description_zh": dept.get("description_zh", ""),
            "floor_en": dept.get("floor_en", ""),
            "floor_zh": dept.get("floor_zh", ""),
            "hours": dept.get("hours", ""),
            "probability": round(prob, 4),
            "keyword_score": round(keyword_score, 4),
            "score": round(score, 4),
            "matched_terms": matched,
            "override": "",
            "explanation_en": reason_en,
            "explanation_zh": reason_zh,
            "queue": queue,
        })
    # ↓ 按融合分数降序。
    items.sort(key=lambda item: item["score"], reverse=True)
    # ↓ 返回。
    return items


def _apply_emergency_override(ranked: list[dict], flags: list[dict]) -> list[dict]:
    """若有 critical 红旗，把急诊移到第一位并标记 override。

    只移动位置，不改写模型概率：前端会显示“红旗规则置顶”，
    这样既不掩盖模型输出，也确保急症永远排在普通科室之前。
    """
    # ↓ 是否存在 critical 规则。
    has_critical = any(flag.get("severity") == "critical" for flag in flags)
    # ↓ 没有则原样返回。
    if not has_critical:
        # ↓ 返回。
        return ranked
    # ↓ 找到急诊项。
    emergency_item = next((item for item in ranked if item["department"] == "emergency"), None)
    # ↓ 找不到急诊配置就原样返回（数据异常时的防御）。
    if emergency_item is None:
        # ↓ 返回。
        return ranked
    # ↓ 深拷贝一份，避免修改调用方数据。
    boosted = dict(emergency_item)
    # ↓ 标记来源。
    boosted["override"] = "red_flag"
    # ↓ 解释文案改为规则置顶。
    boosted[
        "explanation_en"] = "A critical red-flag rule fired, so the emergency department is placed first regardless of the classifier score."
    # ↓ 中文解释。
    boosted["explanation_zh"] = "命中危重红旗规则，急诊被强制置顶，不受分类器分数影响。"
    # ↓ 组装新列表：急诊在前，其余保持原顺序。
    return [boosted] + [item for item in ranked if item["department"] != "emergency"]


def _run_triage(symptoms: str, duration_days: float, severity: str, age_group: str) -> dict:
    """执行完整分诊流程，返回可序列化的结果字典。

    该函数不依赖 Flask 请求上下文，因此也能在 seed() 中为演示账号生成历史记录。
    """
    # ↓ 计算模型概率。
    probabilities, model_kind = _model_probabilities(symptoms, duration_days, severity, age_group)
    # ↓ 模型不可用时使用规则概率。
    if not probabilities:
        # ↓ 规则概率。
        probabilities = _fallback_probabilities(symptoms)
    # ↓ 红旗检测。
    flags = detect_red_flags(symptoms, severity)
    # ↓ 科室排序。
    ranked = _rank_departments(symptoms, probabilities, duration_days, severity, age_group)
    # ↓ 急诊置顶。
    ranked = _apply_emergency_override(ranked, flags)
    # ↓ 统计各严重级别的规则数。
    critical_count = len([f for f in flags if f.get("severity") == "critical"])
    # ↓ urgent 数量。
    urgent_count = len([f for f in flags if f.get("severity") == "urgent"])
    # ↓ 是否触发急症路径。
    active = critical_count > 0
    # ↓ 检索知识库依据：用症状原文查询，返回最相关的 3 段。
    evidence = CORPUS.retrieve(symptoms, k=3) if CORPUS.ready else []
    # ↓ 组装结果。
    return {
        "input": {
            "symptoms": symptoms,
            "duration_days": duration_days,
            "severity": severity,
            "age_group": age_group,
        },
        "ranked": ranked,
        "recommended": ranked[0] if ranked else None,
        "red_flags": flags,
        "emergency": {
            "active": bool(active),
            "critical_count": critical_count,
            "urgent_count": urgent_count,
            "message_en": ("Critical red flags detected. Go to the emergency department or call emergency services now."
                           if active else
                           ("Urgent symptoms detected. Seek same-day medical review." if urgent_count else "")),
            "message_zh": ("检测到危重红旗症状，请立即前往急诊或拨打急救电话。"
                           if active else
                           ("检测到需要尽快处理的症状，请当天就医评估。" if urgent_count else "")),
        },
        "evidence": [{"text": hit["text"][:400], "score": hit["score"]} for hit in evidence],
        "model": {
            "kind": model_kind,
            "name": METRICS.get("name", "triage-mlp"),
            "accuracy": METRICS.get("test_accuracy", 0.0),
            "macro_f1": METRICS.get("macro_f1", 0.0),
            "vocab_size": VOCAB_SIZE,
            "samples": METRICS.get("samples", 0),
        },
        "assumptions": QUEUE_ASSUMPTIONS,
        "disclaimer": RED_FLAG_DISCLAIMER,
    }


def _safe_float(value, default: float) -> float:
    """把任意输入安全转为浮点数；非法值返回默认值。

    前端可能提交空字符串、None 或中文数字；这里统一兜底，避免 500 错误。
    """
    # ↓ 尝试转换。
    try:
        # ↓ 转 float。
        result = float(value)
    except (TypeError, ValueError):
        # ↓ 失败返回默认。
        return default
    # ↓ 非有限值（NaN/Inf）也返回默认。
    if not math.isfinite(result):
        # ↓ 返回默认。
        return default
    # ↓ 返回。
    return result


def _normalize_input(data: dict) -> tuple[str, float, str, str, dict]:
    """校验并规范化分诊输入，返回 (症状, 病程天数, 严重度, 年龄组, 错误信息)。

    错误信息为空字典表示校验通过；否则包含 error/message，路由直接返回 400。
    """
    # ↓ 症状文本。
    symptoms = str(data.get("symptoms", "")).strip()
    # ↓ 必须包含至少一个文字字符（中英文/数字），纯标点或空格无效。
    if not symptoms or not re.search(r"[A-Za-z0-9\u4e00-\u9fa5]", symptoms):
        # ↓ 返回错误。
        return "", 0.0, "", "", {"error": "empty_symptoms", "message": "Please describe your symptoms."}
    # ↓ 截断超长文本，防止恶意输入拖慢推理。
    symptoms = symptoms[:2000]
    # ↓ 病程天数：默认 1 天。
    duration_days = _safe_float(data.get("duration_days", 1.0), 1.0)
    # ↓ 限制在 0-3650 天（10 年），避免负数和离谱值。
    duration_days = max(0.0, min(3650.0, duration_days))
    # ↓ 严重度白名单。
    severity = str(data.get("severity", "moderate")).lower()
    # ↓ 不在白名单则按 moderate。
    severity = severity if severity in SEVERITIES else "moderate"
    # ↓ 年龄组白名单。
    age_group = str(data.get("age_group", "adult")).lower()
    # ↓ 不在白名单则按 adult。
    age_group = age_group if age_group in AGE_GROUPS else "adult"
    # ↓ 校验通过。
    return symptoms, duration_days, severity, age_group, {}


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表：一次分诊一条记录，完整结果以 JSON 保存，便于历史详情原样回放。
SCHEMA = """
         -- ↓ 分诊记录表。
         CREATE TABLE IF NOT EXISTS triage_records
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户，用于归属校验
             symptoms
             TEXT
             NOT
             NULL,          -- 用户输入的症状原文
             duration_days
             REAL
             NOT
             NULL
             DEFAULT
             1,             -- 病程天数
             severity
             TEXT
             NOT
             NULL
             DEFAULT
             'moderate',    -- 严重度
             age_group
             TEXT
             NOT
             NULL
             DEFAULT
             'adult',       -- 年龄组
             top_department
             TEXT
             NOT
             NULL,          -- 推荐科室 id
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 推荐科室的模型概率
             emergency
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否触发危重红旗
             results_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分诊结果（排序、红旗、排队）
             created_at
             TEXT
             NOT
             NULL           -- 创建时间（UTC ISO）
         );
-- ↓ 用户历史按时间倒序查询。
         CREATE INDEX IF NOT EXISTS idx_triage_user ON triage_records(user_id, created_at DESC);
-- ↓ 科室分布统计。
         CREATE INDEX IF NOT EXISTS idx_triage_dept ON triage_records(top_department); \
         """


def _ensure_schema(conn) -> None:
    """创建业务表与索引；IF NOT EXISTS 保证重复启动安全。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建表并为演示账号写入两条示例记录（仅当表为空）。

    为什么演示数据也要走真实流水线：这样历史详情里的排序、红旗与排队数据
    与用户自己提交的结果完全同构，不会出现“演示数据字段缺失”的尴尬。
    """
    # ↓ 先建表。
    _ensure_schema(conn)
    # ↓ 查询已有记录数。
    count = conn.execute("SELECT COUNT(*) FROM triage_records").fetchone()[0]
    # ↓ 表里已有数据则直接返回，保证幂等。
    if count:
        # ↓ 结束。
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到账号就无法挂载记录。
    if not demo:
        # ↓ 结束。
        return
    # ↓ 从示例病例中选两条：一条普通、一条急症。
    cases = {case.get("key"): case for case in SAMPLE_CASES}
    # ↓ 普通病例。
    normal = cases.get("cough_fever")
    # ↓ 急症病例。
    urgent = cases.get("chest_pain_emergency")
    # ↓ 收集要插入的记录。
    inserts = []
    # ↓ 普通病例存在则生成结果。
    if normal:
        # ↓ 走真实流水线。
        result = _run_triage(normal["symptoms_zh"], float(normal.get("duration_days", 3)),
                             normal.get("severity", "moderate"), normal.get("age_group", "adult"))
        # ↓ 加入插入参数；时间设为 26 小时前，让历史看起来更自然。
        inserts.append((demo[0], normal["symptoms_zh"], float(normal.get("duration_days", 3)),
                        normal.get("severity", "moderate"), normal.get("age_group", "adult"),
                        result["recommended"]["department"], result["recommended"]["probability"], 0,
                        json.dumps(result, ensure_ascii=False),
                        (datetime.now(timezone.utc) - timedelta(hours=26)).strftime("%Y-%m-%dT%H:%M:%SZ")))
    # ↓ 急症病例存在则生成结果。
    if urgent:
        # ↓ 走真实流水线。
        result = _run_triage(urgent["symptoms_zh"], float(urgent.get("duration_days", 0.5)),
                             urgent.get("severity", "severe"), urgent.get("age_group", "senior"))
        # ↓ 加入插入参数；时间设为 2 小时前。
        inserts.append((demo[0], urgent["symptoms_zh"], float(urgent.get("duration_days", 0.5)),
                        urgent.get("severity", "severe"), urgent.get("age_group", "senior"),
                        result["recommended"]["department"], result["recommended"]["probability"],
                        1 if result["emergency"]["active"] else 0, json.dumps(result, ensure_ascii=False),
                        (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")))
    # ↓ 逐条插入。
    for row in inserts:
        # ↓ 参数化插入，避免 SQL 注入。
        conn.execute(
            "INSERT INTO triage_records(user_id, symptoms, duration_days, severity, age_group, top_department, confidence, emergency, results_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            row,
        )
    # ↓ 提交由 main.py 统一完成，这里不 commit，保持 seed 协议一致。


# ------------------------------ 辅助函数 ------------------------------

def _owned_record(record_id: int):
    """读取记录并校验归属：普通用户只能看自己的，管理员可以看全部。

    返回记录字典或 None；None 同时覆盖“不存在”和“无权访问”，
    避免向攻击者泄露“某条记录是否存在”。
    """
    # ↓ 查询。
    row = db.query("SELECT * FROM triage_records WHERE id = ?", (record_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 None。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 无权。
        return None
    # ↓ 返回。
    return row


def _parse_results(row: dict) -> dict:
    """把数据库行的 results_json 解析成字典；损坏时返回空字典。"""
    # ↓ 用 try 包裹。
    try:
        # ↓ 解析。
        return json.loads(row.get("results_json") or "{}")
    except Exception:
        # ↓ 损坏时返回空。
        return {}


def _department_names(dept_id: str) -> dict:
    """返回科室的中英文名；未知 id 用 id 兜底。"""
    # ↓ 查找。
    dept = DEPARTMENT_MAP.get(dept_id, {})
    # ↓ 返回。
    return {
        "en": dept.get("name_en", dept_id),
        "zh": dept.get("name_zh", dept_id),
    }


def _record_summary(row: dict) -> dict:
    """把数据库行转成历史列表需要的轻量结构。"""
    # ↓ 解析结果，拿红旗数量。
    results = _parse_results(row)
    # ↓ 红旗列表。
    flags = results.get("red_flags", []) or []
    # ↓ 科室名。
    names = _department_names(row.get("top_department", ""))
    # ↓ 返回。
    return {
        "id": row["id"],
        "top_department": row["top_department"],
        "name_en": names["en"],
        "name_zh": names["zh"],
        "confidence": round(float(row.get("confidence", 0)), 4),
        "emergency": bool(row.get("emergency")),
        "red_flag_count": len(flags),
        "symptoms": (row.get("symptoms") or "")[:180],
        "duration_days": row.get("duration_days", 0),
        "severity": row.get("severity", "moderate"),
        "age_group": row.get("age_group", "adult"),
        "created_at": row.get("created_at", ""),
    }


def _record_detail(row: dict) -> dict:
    """把数据库行转成历史详情需要的完整结构。"""
    # ↓ 解析结果。
    results = _parse_results(row)
    # ↓ 科室名。
    names = _department_names(row.get("top_department", ""))
    # ↓ 返回。
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "symptoms": row.get("symptoms", ""),
        "duration_days": row.get("duration_days", 0),
        "severity": row.get("severity", "moderate"),
        "age_group": row.get("age_group", "adult"),
        "top_department": row.get("top_department", ""),
        "name_en": names["en"],
        "name_zh": names["zh"],
        "confidence": round(float(row.get("confidence", 0)), 4),
        "emergency": bool(row.get("emergency")),
        "created_at": row.get("created_at", ""),
        "results": results,
    }


# ------------------------------ 路由：分诊 ------------------------------

@bp.post("/triage")
@login_required
def triage():
    """执行一次分诊并保存记录。"""
    # ↓ 解析请求体；非法 JSON 返回 None，用空字典兜底。
    data = request.get_json(silent=True) or {}
    # ↓ 校验输入。
    symptoms, duration_days, severity, age_group, error = _normalize_input(data)
    # ↓ 校验失败返回 400。
    if error:
        # ↓ 返回结构化错误，前端可以直接 toast。
        return jsonify({"ok": False, **error}), 400
    # ↓ 运行完整流水线。
    results = _run_triage(symptoms, duration_days, severity, age_group)
    # ↓ 推荐科室。
    recommended = results["recommended"] or {}
    # ↓ 推荐科室 id。
    top_department = str(recommended.get("department", "internal"))
    # ↓ 推荐科室概率。
    confidence = float(recommended.get("probability", 0.0))
    # ↓ 是否危重。
    emergency = 1 if results["emergency"]["active"] else 0
    # ↓ 写入数据库。
    record_id = db.execute(
        "INSERT INTO triage_records(user_id, symptoms, duration_days, severity, age_group, top_department, confidence, emergency, results_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], symptoms, duration_days, severity, age_group, top_department, confidence, emergency,
         json.dumps(results, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 审计：只记录摘要，不写完整症状，避免敏感信息进入日志表。
    db.write_audit("triage.run",
                   "record=" + str(record_id) + " dept=" + top_department + " emergency=" + str(emergency))
    # ↓ 返回完整结果。
    return jsonify({
        "ok": True,
        "record_id": record_id,
        "created_at": db.now_iso(),
        "input": results["input"],
        "recommended": recommended,
        "ranked": results["ranked"],
        "red_flags": results["red_flags"],
        "emergency": results["emergency"],
        "evidence": results["evidence"],
        "model": results["model"],
        "assumptions": results["assumptions"],
        "disclaimer": results["disclaimer"],
    })


# ------------------------------ 路由：科室看板 ------------------------------

@bp.get("/departments")
@login_required
def department_board():
    """返回所有科室的实时（模拟）负载、利用率与候诊时间。"""
    # ↓ 科室条目。
    items: list[dict] = []
    # ↓ 逐科室计算。
    for index, dept in enumerate(DEPARTMENTS):
        # ↓ 排队信息。
        queue = _department_queue(dept, index)
        # ↓ 当前候诊人数（排队结果里已包含）。
        load = queue["waiting"]
        # ↓ 追加。
        items.append({
            "id": dept.get("id"),
            "name_en": dept.get("name_en", ""),
            "name_zh": dept.get("name_zh", ""),
            "description_en": dept.get("description_en", ""),
            "description_zh": dept.get("description_zh", ""),
            "floor_en": dept.get("floor_en", ""),
            "floor_zh": dept.get("floor_zh", ""),
            "hours": dept.get("hours", ""),
            "base_load": dept.get("load", 0),
            "load": load,
            "doctors": queue["doctors"],
            "queue": queue,
        })
    # ↓ 按等待时间降序，最忙的排在前面。
    items.sort(key=lambda item: item["queue"]["wait_minutes"], reverse=True)
    # ↓ 总候诊人数。
    total_waiting = sum(item["load"] for item in items)
    # ↓ 平均等待（所有科室简单平均）。
    avg_wait = round(sum(item["queue"]["wait_minutes"] for item in items) / max(1, len(items)), 1)
    # ↓ 最长等待。
    max_wait = max((item["queue"]["wait_minutes"] for item in items), default=0)
    # ↓ 最忙科室。
    busiest = items[0] if items else None
    # ↓ 汇总。
    summary = {
        "total_waiting": total_waiting,
        "avg_wait_minutes": avg_wait,
        "max_wait_minutes": max_wait,
        "busiest_id": busiest.get("id") if busiest else "",
        "busiest_name_en": busiest.get("name_en") if busiest else "",
        "busiest_name_zh": busiest.get("name_zh") if busiest else "",
        "department_count": len(items),
    }
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "updated_at": db.now_iso(),
        "simulated": True,
        "assumptions": QUEUE_ASSUMPTIONS,
        "summary": summary,
        "items": items,
    })


# ------------------------------ 路由：红旗 / 示例 / 指南 ------------------------------

@bp.get("/red-flags")
@login_required
def red_flags():
    """返回红旗规则清单（隐藏内部匹配模式，只展示含义与建议）。"""
    # ↓ 精简字段。
    items = [{
        "id": rule.get("id", ""),
        "severity": rule.get("severity", "urgent"),
        "label_en": rule.get("label_en", ""),
        "label_zh": rule.get("label_zh", ""),
        "advice_en": rule.get("advice_en", ""),
        "advice_zh": rule.get("advice_zh", ""),
        "department": rule.get("department", "emergency"),
    } for rule in RED_FLAGS]
    # ↓ critical 优先。
    items.sort(key=lambda item: 0 if item["severity"] == "critical" else 1)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "disclaimer": RED_FLAG_DISCLAIMER})


@bp.get("/samples")
@login_required
def samples():
    """返回内置示例病例，供前端一键填充。"""
    # ↓ 直接返回数据文件内容。
    return jsonify({"ok": True, "items": SAMPLE_CASES})


@bp.get("/guide")
@login_required
def guide():
    """返回就诊清单、科室说明与排队假设。"""
    # ↓ 科室简介（只保留指南需要的字段）。
    departments = [{
        "id": dept.get("id"),
        "name_en": dept.get("name_en", ""),
        "name_zh": dept.get("name_zh", ""),
        "description_en": dept.get("description_en", ""),
        "description_zh": dept.get("description_zh", ""),
        "floor_en": dept.get("floor_en", ""),
        "floor_zh": dept.get("floor_zh", ""),
        "hours": dept.get("hours", ""),
        "prep_en": dept.get("prep_en", []),
        "prep_zh": dept.get("prep_zh", []),
        "symptoms_en": dept.get("symptoms_en", []),
        "symptoms_zh": dept.get("symptoms_zh", []),
    } for dept in DEPARTMENTS]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "checklist": CHECKLIST,
        "departments": departments,
        "assumptions": QUEUE_ASSUMPTIONS,
        "disclaimer": RED_FLAG_DISCLAIMER,
    })


# ------------------------------ 路由：历史 ------------------------------

@bp.get("/history")
@login_required
def history():
    """列出当前用户的历史分诊（管理员可用 all=1 查看全部）。"""
    # ↓ 是否管理员查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全站最近 200 条。
        rows = db.query("SELECT * FROM triage_records ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 个人最近 100 条。
        rows = db.query("SELECT * FROM triage_records WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 转轻量结构。
    return jsonify({"ok": True, "items": [_record_summary(row) for row in rows]})


@bp.get("/history/<int:record_id>")
@login_required
def history_detail(record_id: int):
    """返回单条分诊记录的完整结果。"""
    # ↓ 读取并校验归属。
    row = _owned_record(record_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 统一 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Record not found."}), 404
    # ↓ 返回详情。
    return jsonify({"ok": True, "record": _record_detail(row)})


@bp.delete("/history/<int:record_id>")
@login_required
def history_delete(record_id: int):
    """删除一条分诊记录（仅本人或管理员）。"""
    # ↓ 校验归属。
    row = _owned_record(record_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Record not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM triage_records WHERE id = ?", (record_id,))
    # ↓ 审计。
    db.write_audit("triage.delete", "record=" + str(record_id))
    # ↓ 返回。
    return jsonify({"ok": True})


# ------------------------------ 路由：统计 / 模型 / 管理端 ------------------------------

@bp.get("/stats")
@login_required
def stats():
    """当前用户的分诊统计：总数、急症数、科室分布与近 14 天趋势。"""
    # ↓ 基础计数。
    base = db.query(
        "SELECT COUNT(*) AS total, COALESCE(SUM(emergency),0) AS emergencies, COALESCE(AVG(confidence),0) AS avg_conf FROM triage_records WHERE user_id = ?",
        (g.user["id"],), one=True,
    )
    # ↓ 科室分布。
    by_department = db.query(
        "SELECT top_department AS department, COUNT(*) AS count FROM triage_records WHERE user_id = ? GROUP BY top_department ORDER BY count DESC",
        (g.user["id"],),
    )
    # ↓ 补充中英文名。
    for row in by_department:
        # ↓ 查名称。
        names = _department_names(row["department"])
        # ↓ 写入。
        row["name_en"] = names["en"]
        row["name_zh"] = names["zh"]
    # ↓ 近 14 天趋势：按日期分组后倒序取 14 条，再反转成时间正序。
    daily = db.query(
        "SELECT substr(created_at,1,10) AS date, COUNT(*) AS count FROM triage_records WHERE user_id = ? GROUP BY date ORDER BY date DESC LIMIT 14",
        (g.user["id"],),
    )
    # ↓ 反转。
    daily.reverse()
    # ↓ 模型摘要。
    model = {
        "kind": MODEL_KIND,
        "name": METRICS.get("name", "triage-mlp"),
        "accuracy": METRICS.get("test_accuracy", 0.0),
        "macro_f1": METRICS.get("macro_f1", 0.0),
        "labels": len(METRICS.get("labels", [])),
        "vocab_size": VOCAB_SIZE,
    }
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(base["total"]),
        "emergencies": int(base["emergencies"]),
        "avg_confidence": round(float(base["avg_conf"]), 4),
        "by_department": by_department,
        "daily": daily,
        "model": model,
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：超参数、指标、混淆矩阵、队列拟合参数与加载状态。"""
    # ↓ 返回完整指标文件，并补充运行状态。
    return jsonify({
        "ok": True,
        "loaded": {
            "mlp": PREDICTOR is not None,
            "logreg": LOGREG_MODEL is not None,
            "tfidf": TFIDF is not None,
            "queue_params": bool(QUEUE_PARAMS),
        },
        "active": MODEL_KIND,
        "name": METRICS.get("name", "triage-mlp"),
        "type": METRICS.get("model_type", "MLP"),
        "algorithm": METRICS.get("algorithm", ""),
        "preprocessing": METRICS.get("preprocessing", ""),
        "accuracy": METRICS.get("test_accuracy", 0.0),
        "train_accuracy": METRICS.get("train_accuracy", 0.0),
        "macro_f1": METRICS.get("macro_f1", 0.0),
        "logreg_accuracy": METRICS.get("logreg_test_accuracy", 0.0),
        "samples": METRICS.get("samples", 0),
        "train_samples": METRICS.get("train_samples", 0),
        "test_samples": METRICS.get("test_samples", 0),
        "vocab_size": METRICS.get("vocab_size", VOCAB_SIZE),
        "input_dim": METRICS.get("input_dim", 0),
        "structured_features": METRICS.get("structured_features", 0),
        "hidden": METRICS.get("hidden", []),
        "labels": METRICS.get("labels", []),
        "label_names_en": METRICS.get("label_names_en", {}),
        "label_names_zh": METRICS.get("label_names_zh", {}),
        "per_class": METRICS.get("per_class", {}),
        "confusion_matrix": METRICS.get("confusion_matrix", []),
        "confusion_labels": METRICS.get("confusion_labels", []),
        "final_loss": METRICS.get("final_loss", 0.0),
        "training_seconds": METRICS.get("training_seconds", 0.0),
        "dataset": METRICS.get("dataset", ""),
        "disclaimer": METRICS.get("disclaimer", ""),
        "queue": QUEUE_PARAMS,
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全站分诊量、用户数、科室/年龄/严重度分布与红旗排行。"""
    # ↓ 非管理员直接拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 总量与急症数。
    base = db.query(
        "SELECT COUNT(*) AS total, COALESCE(SUM(emergency),0) AS emergencies, COALESCE(AVG(confidence),0) AS avg_conf, COUNT(DISTINCT user_id) AS users FROM triage_records",
        one=True,
    )
    # ↓ 科室分布。
    by_department = db.query(
        "SELECT top_department AS department, COUNT(*) AS count, COALESCE(SUM(emergency),0) AS emergencies FROM triage_records GROUP BY top_department ORDER BY count DESC"
    )
    # ↓ 补充名称。
    for row in by_department:
        # ↓ 名称。
        names = _department_names(row["department"])
        # ↓ 写入。
        row["name_en"] = names["en"]
        row["name_zh"] = names["zh"]
    # ↓ 年龄组分布。
    by_age = db.query(
        "SELECT age_group AS age_group, COUNT(*) AS count FROM triage_records GROUP BY age_group ORDER BY count DESC")
    # ↓ 严重度分布。
    by_severity = db.query(
        "SELECT severity AS severity, COUNT(*) AS count FROM triage_records GROUP BY severity ORDER BY count DESC")
    # ↓ 最近记录（联表取用户名）。
    recent = db.query(
        "SELECT t.id, t.symptoms, t.top_department, t.confidence, t.emergency, t.created_at, u.username FROM triage_records t JOIN users u ON u.id = t.user_id ORDER BY t.id DESC LIMIT 20"
    )
    # ↓ 补充名称。
    for row in recent:
        # ↓ 名称。
        names = _department_names(row["top_department"])
        # ↓ 写入。
        row["name_en"] = names["en"]
        # ↓ 写入。
        row["name_zh"] = names["zh"]
        # ↓ 症状截断，避免总览接口过大。
        row["symptoms"] = (row.get("symptoms") or "")[:120]
    # ↓ 红旗命中排行：解析最近 1000 条结果。
    flag_counter = Counter()
    # ↓ 查询结果 JSON。
    rows = db.query("SELECT results_json FROM triage_records ORDER BY id DESC LIMIT 1000")
    # ↓ 逐条解析。
    for row in rows:
        # ↓ 解析。
        results = _parse_results(row)
        # ↓ 遍历红旗。
        for flag in results.get("red_flags", []) or []:
            # ↓ 计数。
            flag_counter[flag.get("id", "unknown")] += 1
    # ↓ 转列表。
    top_red_flags = [{"id": flag_id, "count": count} for flag_id, count in flag_counter.most_common(10)]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(base["total"]),
        "emergencies": int(base["emergencies"]),
        "users": int(base["users"]),
        "avg_confidence": round(float(base["avg_conf"]), 4),
        "by_department": by_department,
        "by_age_group": by_age,
        "by_severity": by_severity,
        "top_red_flags": top_red_flags,
        "recent": recent,
        "model": {
            "kind": MODEL_KIND,
            "accuracy": METRICS.get("test_accuracy", 0.0),
            "macro_f1": METRICS.get("macro_f1", 0.0),
        },
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载到 Flask 应用。
    app.register_blueprint(bp)
