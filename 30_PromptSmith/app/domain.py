# -*- coding: utf-8 -*-
# ↑ 文件编码声明：本文件包含大量中文注释、双语模板与中文提示文案，必须使用 UTF-8。
"""
domain.py —— PromptSmith（提示词工程优化师）的业务后端。

核心流程：
1. 用户在“教练”页输入一句模糊需求（例如“帮我写个代码”）；
2. 系统用澄清决策树一次只问一个问题，并根据回答路由到分支问题
   （代码任务会追问交付形态，JSON 输出会追问结构，长度限制会追问具体区间）；
3. 用户回答完最后一个问题后，模板引擎把七段式结构（角色、任务、上下文、约束、
   输出格式、示例、验收）组装成一条高质量提示词；
4. Ridge 回归模型为模糊版与改进版分别打出总分与清晰度/具体性/约束/上下文四个子分，
   规则层再根据缺失维度生成可执行的改进建议；
5. 最终提示词可以交给平台内置的离线语言模型（TF-IDF/BM25 检索 + 字符 n-gram）做执行预览，
   界面必须明确标注“这不是云端大模型”。

所有接口挂在 /api/domain/coach 下，除健康检查外均要求登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写模型、会话中的 JSON 字段。
import math  # ↑ 对数、平方根：特征归一化与打分兜底。
import os  # ↑ 拼接 data_seed / models 路径。
import re  # ↑ 抽取数字、引号、结构化线索。
import time  # ↑ 统计离线执行耗时。

import numpy as np  # ↑ 回归模型推理使用矩阵乘法。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径、数据层、离线语言模型门面。
from .auth import login_required  # ↑ 所有业务接口都需要登录。
from .core import nlp  # ↑ TF-IDF：用于模式库检索。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("prompt_smith", __name__, url_prefix="/api/domain/coach")


# ============================================================
# 一、资源加载：模型与种子数据缺失时必须优雅降级
# ============================================================

def _load_json(path: str, default):
    """安全读取 UTF-8 JSON；文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ 用 try 包住 IO 与解析，任何一个环节失败都不应该让整个 EXE 起不来。
    try:
        # ↓ 以 UTF-8 打开；encoding 不写会受 Windows 默认 GBK 影响。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回调用方提供的默认值；日志由平台启动流程负责记录。
        return default


# ↓ 澄清决策树：包含问题、选项与每条选项的下一跳。
TREE = _load_json(os.path.join(config.SEED_DIR, "clarification_tree.json"), {})
# ↓ 提示词模式库。
PATTERN_DATA = _load_json(os.path.join(config.SEED_DIR, "patterns.json"), {})
# ↓ 八组模糊请求与改进版示例。
EXAMPLE_DATA = _load_json(os.path.join(config.SEED_DIR, "examples.json"), {})
# ↓ Ridge 回归权重与指标。
QUALITY = _load_json(os.path.join(config.MODEL_DIR, "prompt_quality.json"), {})
# ↓ CART 质量等级模型。
BAND_TREE = _load_json(os.path.join(config.MODEL_DIR, "prompt_tree.json"), {})
# ↓ 字符 n-gram 的统计信息（困惑度、词表大小、样例）。
NGRAM_STATS = _load_json(os.path.join(config.MODEL_DIR, "ngram_stats.json"), {})

# ↓ 模式列表；数据缺失时为空列表，后续用通用兜底模式。
PATTERNS = PATTERN_DATA.get("patterns", []) or []
# ↓ 示例列表。
EXAMPLES = EXAMPLE_DATA.get("items", []) or []
# ↓ 问题列表。
TREE_QUESTIONS = TREE.get("questions", []) or []

# ↓ 把问题按 key 建索引，路由时 O(1) 查找。
NODES = {q.get("key"): q for q in TREE_QUESTIONS if q.get("key")}
# ↓ 起始问题；数据缺失时回退到 goal。
START_NODE = TREE.get("start", "goal")
# ↓ 最大问题数：防止数据被误改成环时无限追问。
MAX_STEPS = int(TREE.get("max_steps", 10) or 10)

# ↓ 离线语言模型：从 corpus.json 构建 TF-IDF/BM25 检索与字符 3-gram。
BRAIN = llm.get_engine("prompt_smith", ["corpus.json"])

# ============================================================
# 二、特征工程（必须与 ml/train_prompt.py 完全一致）
# ============================================================

# ↓ 18 维特征名：顺序即模型输入顺序。
FEATURE_NAMES = [
    "length", "words", "sentences", "unique_ratio", "numbers", "quotes", "specific_terms",
    "constraints", "format", "examples", "role", "audience", "context", "success",
    "structure", "imperatives", "ambiguity", "filler",
]

# ↓ 名称到下标，便于规则层按语义读取特征。
IDX = {name: index for index, name in enumerate(FEATURE_NAMES)}

# ↓ 四个可解释子分。
SUBSCORE_NAMES = ["clarity", "specificity", "constraints", "context"]

# ↓ 具体术语表：命中即说明提示词提到了可检查对象。
SPECIFIC_TERMS = [
    "python", "javascript", "typescript", "java", "c++", "sql", "json", "yaml", "csv", "xml",
    "html", "css", "react", "vue", "flask", "django", "fastapi", "numpy", "pandas", "pytorch",
    "tensorflow", "docker", "kubernetes", "aws", "git", "linux", "api", "http", "rest", "webhook",
    "markdown", "pytest", "unittest", "excel", "spreadsheet", "database", "redis", "postgres",
    "机器学习", "深度学习", "提示词", "正则化", "回归", "分类", "数据集", "准确率", "召回率",
    "接口", "数据库", "表格", "公式", "算法", "测试", "报告", "合同", "简历", "发票",
]

# ↓ 约束线索：与训练脚本逐项一致，修改必须两边同步。
CONSTRAINT_CUES = [
    "must", "only", "at most", "at least", "no more", "no less", "do not", "don't", "without",
    "limit", "under", "within", "maximum", "minimum", "cannot", "avoid", "keep",
    "必须", "只能", "不要", "不得", "不超过", "至少", "禁止", "限制", "不能", "避免", "保留",
]

# ↓ 格式线索。
FORMAT_CUES = [
    "markdown", "json", "yaml", "csv", "xml", "table", "bullet", "bullets", "list", "code block",
    "sections", "heading", "paragraph", "format", "schema", "columns",
    "输出格式", "表格", "列表", "分点", "代码块", "章节", "小标题", "格式", "字段", "列",
]

# ↓ 示例线索。
EXAMPLE_CUES = [
    "for example", "e.g.", "example", "sample input", "sample output", "such as", "here is an example",
    "示例", "例如", "举个例子", "样例", "输入：", "输出：", "比如",
]

# ↓ 角色线索。
ROLE_CUES = [
    "you are", "you're a", "act as", "as a", "role", "pretend", "imagine you are",
    "你是一名", "你是一位", "你是一个", "扮演", "作为一位", "充当", "你的角色",
]

# ↓ 受众线索。
AUDIENCE_CUES = [
    "beginner", "expert", "audience", "reader", "customer", "student", "manager", "executive",
    "non-technical", "for a", "for my",
    "面向", "读者", "初学者", "非技术", "受众", "给学生", "客户", "管理者", "小白", "外行",
]

# ↓ 上下文线索。
CONTEXT_CUES = [
    "context", "background", "given", "here is", "below is", "we have", "currently", "our team",
    "the data", "the table", "the code", "scenario",
    "背景", "上下文", "已知", "目前", "如下", "我们", "团队", "数据是", "情况是", "场景",
]

# ↓ 验收线索。
SUCCESS_CUES = [
    "success", "acceptance", "should", "expect", "verify", "test", "tests", "criteria", "pass",
    "check", "assert", "runnable",
    "验收", "标准", "应该", "确保", "通过测试", "期望", "检查", "断言", "可运行", "合格",
]

# ↓ 任务动词。
IMPERATIVE_CUES = [
    "write", "create", "generate", "explain", "summarize", "summarise", "translate", "analyze",
    "analyse", "extract", "classify", "compare", "list", "fix", "debug", "design", "review",
    "rewrite", "convert", "transform", "evaluate", "teach", "brainstorm",
    "写", "生成", "解释", "总结", "翻译", "分析", "提取", "分类", "比较", "列出", "修复",
    "调试", "设计", "评审", "改写", "转换", "评估", "讲解", "头脑风暴", "优化",
]

# ↓ 模糊词：负向特征。
AMBIGUITY_CUES = [
    "something", "stuff", "etc", "some", "a few", "maybe", "whatever", "nice", "good", "better",
    "anything", "properly", "appropriately", "reasonable",
    "随便", "一些", "之类", "大概", "帮我", "一下", "搞", "弄", "点", "某个", "合适的",
    "好一点", "差不多", "优化下", "看着办", "你懂的",
]

# ↓ 填充/客套词：负向特征。
FILLER_CUES = [
    "please", "help me", "i want", "i need", "can you", "could you", "just", "kindly", "thanks",
    "thank you",
    "请", "帮忙", "我想要", "我需要", "能不能", "可以吗", "谢谢", "辛苦", "拜托",
]

# ↓ 中文检测：用于选择最终提示词的语言（跟随用户原始输入）。
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _hit_count(low: str, cues: list) -> int:
    """统计命中了多少个不同线索词。"""
    # ↓ 生成器表达式逐个做子串匹配；sum 统计 True 的个数。
    return sum(1 for cue in cues if cue in low)


def featurize(text: str) -> list:
    """把提示词转换为 18 维数值特征（与训练脚本逐行一致）。"""
    # ↓ 空值保护并去除首尾空白。
    raw = (text or "").strip()
    # ↓ 小写副本用于英文线索匹配。
    low = raw.lower()
    # ↓ 字符数。
    chars = len(raw)
    # ↓ 英文单词与中文单字都算 token。
    tokens = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", raw)
    # ↓ token 总数，至少 1。
    n_tokens = max(1, len(tokens))
    # ↓ 句子切分。
    sentences = [s for s in re.split(r"[.!?。！？\n]+", raw) if s.strip()]
    # ↓ 句子数至少 1。
    n_sentences = max(1, len(sentences))
    # ↓ 词汇丰富度。
    unique_ratio = len({t.lower() for t in tokens}) / n_tokens
    # ↓ 具体数字。
    digits = len(re.findall(r"\b\d+(?:\.\d+)?\b", raw))
    # ↓ 引号包裹的具体值。
    quoted = len(re.findall(r"`[^`\n]{1,80}`|\"[^\"\n]{1,80}\"|“[^”\n]{1,80}”", raw))
    # ↓ 具体术语命中数。
    terms = sum(1 for word in SPECIFIC_TERMS if word in low)
    # ↓ 行内代码数量（上限 4）。
    inline_code = min(4, len(re.findall(r"`[^`\n]+`", raw)))
    # ↓ 各类线索计数。
    constraints = _hit_count(low, CONSTRAINT_CUES)
    # ↓ 格式线索。
    formats = _hit_count(low, FORMAT_CUES)
    # ↓ 示例线索。
    examples = _hit_count(low, EXAMPLE_CUES)
    # ↓ 角色线索。
    role = _hit_count(low, ROLE_CUES)
    # ↓ 受众线索。
    audience = _hit_count(low, AUDIENCE_CUES)
    # ↓ 上下文线索。
    context = _hit_count(low, CONTEXT_CUES)
    # ↓ 验收线索。
    success = _hit_count(low, SUCCESS_CUES)
    # ↓ 任务动词。
    imperatives = _hit_count(low, IMPERATIVE_CUES)
    # ↓ 模糊词。
    ambiguity = _hit_count(low, AMBIGUITY_CUES)
    # ↓ 填充词。
    filler = _hit_count(low, FILLER_CUES)
    # ↓ 结构化排版行数：以 -、*、# 或 1. 开头。
    structure = len(re.findall(r"(?m)^\s*(?:[-*#]|\d+[.)])\s+", raw))
    # ↓ 归一化后返回，顺序与 FEATURE_NAMES 对应。
    return [
        min(1.0, math.log1p(chars) / 5.6),
        min(1.0, n_tokens / 90.0),
        min(1.0, n_sentences / 6.0),
        min(1.0, unique_ratio),
        min(1.0, digits / 4.0),
        min(1.0, quoted / 3.0),
        min(1.0, (terms + inline_code) / 5.0),
        min(1.0, constraints / 4.0),
        min(1.0, formats / 3.0),
        min(1.0, examples / 3.0),
        1.0 if role else 0.0,
        1.0 if audience else 0.0,
        1.0 if context else 0.0,
        1.0 if success else 0.0,
        min(1.0, structure / 4.0),
        min(1.0, imperatives / 3.0),
        min(1.0, ambiguity / 4.0),
        min(1.0, filler / 3.0),
    ]


# ============================================================
# 三、质量评分模型：Ridge 回归 + CART 等级 + 规则建议
# ============================================================

class QualityModel:
    """Ridge 回归推理器：读取训练脚本保存的标准化参数与系数。"""

    def __init__(self, payload: dict):
        # ↓ 训练时的特征名；用于长度校验，防止模型文件与代码版本错位。
        self.features = payload.get("features", [])
        # ↓ 均值与标准差。
        standardization = payload.get("standardization", {}) or {}
        # ↓ 转成 numpy 数组，推理时直接广播。
        self.mean = np.asarray(standardization.get("mean", []), dtype=np.float64)
        # ↓ 标准差。
        self.std = np.asarray(standardization.get("std", []), dtype=np.float64)
        # ↓ 每个目标的系数与截距。
        self.models = payload.get("models", {}) or {}
        # ↓ 文件里记录的指标，供模型卡片展示。
        self.metrics = payload.get("metrics", {}) or {}
        # ↓ 是否可用：特征数、均值、系数都要齐全。
        self.available = bool(self.models) and len(self.mean) == len(self.features) and len(self.std) == len(
            self.features)

    def predict(self, features: list) -> dict:
        """返回每个目标的预测分数；不可用时返回空字典。"""
        # ↓ 模型不可用直接返回空，调用方会走规则兜底。
        if not self.available:
            return {}
        # ↓ 转数组并做与训练一致的 Z-Score 标准化。
        vector = (np.asarray(features, dtype=np.float64) - self.mean) / self.std
        # ↓ 存放结果。
        result = {}
        # ↓ 逐个目标做线性组合。
        for name, model in self.models.items():
            # ↓ 系数。
            coef = np.asarray(model.get("coef", []), dtype=np.float64)
            # ↓ 维度不对则跳过，避免矩阵乘法崩溃。
            if len(coef) != len(vector):
                continue
            # ↓ 点积加截距；[] 取第 0 项转 Python 浮点。
            value = float((vector @ coef) + float(model.get("intercept", 0.0)))
            # ↓ 夹到 0-100，防止外推产生离谱分数。
            result[name] = max(0.0, min(100.0, value))
        # ↓ 返回。
        return result


class TreePredictor:
    """CART 等级推理器：直接遍历导出的 JSON 树，并返回判断路径。"""

    def __init__(self, payload: dict):
        # ↓ 树根。
        self.root = payload.get("tree", {}) or {}
        # ↓ 特征名。
        self.features = payload.get("features", [])
        # ↓ 四档标签。
        self.labels = payload.get("labels", [])
        # ↓ 测试准确率。
        self.accuracy = float(payload.get("accuracy", 0.0) or 0.0)

    def _leaf(self, row: list) -> dict:
        """沿树下行到叶节点。"""
        # ↓ 从根开始。
        node = self.root
        # ↓ 空树兜底。
        if not node:
            return {"leaf": True, "value": "1"}
        # ↓ 循环直到叶子。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            index = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 当前样本取值；越界时用 0。
            value = row[index] if index < len(row) else 0.0
            # ↓ 左支或右支。
            node = node.get("left") if value <= threshold else node.get("right")
            # ↓ 空节点兜底。
            if node is None:
                return {"leaf": True, "value": "1"}
        # ↓ 返回叶子。
        return node

    def predict_label(self, row: list) -> str:
        """返回质量等级标签。"""
        # ↓ 叶子。
        leaf = self._leaf(row)
        # ↓ 叶子里的 value 是字符串形式的类别下标。
        try:
            index = int(leaf.get("value", 1))
        except Exception:
            index = 1
        # ↓ 越界保护。
        if 0 <= index < len(self.labels):
            return self.labels[index]
        # ↓ 默认 fair。
        return "fair"

    def path(self, row: list) -> list:
        """返回判断路径：每个内部节点用了哪个特征、阈值多少、走向哪边。"""
        # ↓ 当前节点。
        node = self.root
        # ↓ 路径列表。
        steps = []
        # ↓ 空树返回空路径。
        if not node:
            return steps
        # ↓ 下行。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            index = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 取值。
            value = row[index] if index < len(row) else 0.0
            # ↓ 是否走左支。
            left = value <= threshold
            # ↓ 记录一步。
            steps.append({
                "feature": self.features[index] if index < len(self.features) else ("f" + str(index)),
                "value": round(float(value), 4),
                "threshold": round(float(threshold), 4),
                "direction": "left" if left else "right",
                "samples": int(node.get("samples", 0)),
            })
            # ↓ 前进。
            node = node.get("left") if left else node.get("right")
        # ↓ 返回。
        return steps


# ↓ 模型实例；文件缺失时为 None，评分会自动降级为规则公式。
QUALITY_MODEL = QualityModel(QUALITY) if QUALITY.get("models") else None
# ↓ 等级树实例。
BAND_MODEL = TreePredictor(BAND_TREE) if BAND_TREE.get("tree") else None

# ↓ 等级与分数的中英文文案。
BAND_LABELS = {
    "weak": {"en": "Weak", "zh": "较弱"},
    "fair": {"en": "Fair", "zh": "一般"},
    "good": {"en": "Good", "zh": "良好"},
    "excellent": {"en": "Excellent", "zh": "优秀"},
}

# ↓ 四个子分的中英文名称。
SUBSCORE_LABELS = {
    "clarity": {"en": "Clarity", "zh": "清晰度"},
    "specificity": {"en": "Specificity", "zh": "具体性"},
    "constraints": {"en": "Constraints", "zh": "约束"},
    "context": {"en": "Context", "zh": "上下文"},
}


def _rubric_scores(features: list) -> dict:
    """模型文件缺失时的规则兜底：公式与训练脚本的 rubric 完全一致（不含噪声）。"""
    # ↓ 映射为字典。
    d = dict(zip(FEATURE_NAMES, features))
    # ↓ 清晰度。
    clarity = 100.0 * (
            0.20 * d["sentences"] + 0.18 * d["unique_ratio"] + 0.16 * d["structure"]
            + 0.18 * (1.0 - d["ambiguity"]) + 0.12 * (1.0 - d["filler"]) + 0.16 * d["length"]
    )
    # ↓ 具体性。
    specificity = 100.0 * (
            0.30 * d["specific_terms"] + 0.22 * d["numbers"] + 0.16 * d["quotes"]
            + 0.16 * d["examples"] + 0.16 * d["imperatives"]
    )
    # ↓ 约束。
    constraints = 100.0 * (0.50 * d["constraints"] + 0.30 * d["format"] + 0.20 * d["success"])
    # ↓ 上下文。
    context = 100.0 * (0.40 * d["context"] + 0.25 * d["audience"] + 0.20 * d["role"] + 0.15 * d["length"])
    # ↓ 交互项：与训练脚本保持一致。
    specificity += 6.0 * d["numbers"] * d["examples"]
    # ↓ 交互项。
    clarity += 5.0 * d["structure"] * d["sentences"]
    # ↓ 交互项。
    context += 5.0 * d["role"] * d["audience"]
    # ↓ 总分。
    overall = 0.24 * clarity + 0.30 * specificity + 0.25 * constraints + 0.21 * context
    # ↓ 非线性奖励。
    overall += 8.0 * math.sqrt(max(0.0, specificity) * max(0.0, context)) / 100.0
    # ↓ 模糊词惩罚。
    overall -= 10.0 * d["ambiguity"]
    # ↓ 返回。
    return {"overall": overall, "clarity": clarity, "specificity": specificity, "constraints": constraints,
            "context": context}


def _grade_from_score(score: float) -> str:
    """按总分划分等级，与训练脚本的分档阈值一致。"""
    # ↓ 低于 40 较弱。
    if score < 40.0:
        return "weak"
    # ↓ 40-59 一般。
    if score < 60.0:
        return "fair"
    # ↓ 60-79 良好。
    if score < 80.0:
        return "good"
    # ↓ 80 以上优秀。
    return "excellent"


def _suggestions(features: list, subscores: dict) -> list:
    """根据特征缺口与子分生成改进建议（最多 6 条）。"""
    # ↓ 候选列表；每条包含维度、优先级与双语文案。
    candidates = []

    def add(dimension: str, priority: float, en: str, zh: str) -> None:
        """把一条建议加入候选。"""
        # ↓ 优先级越高越靠前；这里用“100 - 子分 + 额外权重”构造。
        candidates.append({
            "dimension": dimension,
            "priority": priority,
            "text": {"en": en, "zh": zh},
        })

    # ↓ 模糊词过多：这是最值得先修的问题。
    if features[IDX["ambiguity"]] > 0.15:
        # ↓ 加入清晰度建议。
        add("clarity", 120.0,
            "Replace vague words such as 'something', 'some' or 'better' with a number, a named item or a concrete example.",
            "把“一些”“之类”“好一点”等模糊词替换成数字、具体条目或例子。")
    # ↓ 客套话太多。
    if features[IDX["filler"]] > 0.2:
        # ↓ 加入清晰度建议。
        add("clarity", 95.0, "Remove greetings and filler. Spend those words on constraints and context instead.",
            "删掉客套与填充词，把这些篇幅留给约束和上下文。")
    # ↓ 没有分点或小标题。
    if features[IDX["structure"]] == 0.0:
        # ↓ 加入清晰度建议。
        add("clarity", 80.0, "Add short headings or bullet points so the model can follow your structure.",
            "加入小标题或分点，让模型能跟随你的结构。")
    # ↓ 清晰度子分偏低。
    if subscores["clarity"] < 62.0:
        # ↓ 加入清晰度建议。
        add("clarity", 70.0,
            "Split the request into shorter sentences: one sentence for the goal, one for the context, one for the check.",
            "把请求拆成更短的句子：一句写目标，一句写背景，一句写验收。")
    # ↓ 没有具体数字或引号。
    if features[IDX["numbers"]] < 0.25 and features[IDX["quotes"]] < 0.2:
        # ↓ 加入具体性建议。
        add("specificity", 110.0,
            "Add at least one concrete value: a number, a field name, a sample input or an expected output.",
            "至少加入一个具体值：数字、字段名、样例输入或期望输出。")
    # ↓ 没有点名具体技术或对象。
    if features[IDX["specific_terms"]] < 0.2:
        # ↓ 加入具体性建议。
        add("specificity", 85.0,
            "Name the language, tool, data source or artifact explicitly instead of saying 'this'.",
            "明确写出语言、工具、数据源或评审对象，不要只说“这个”。")
    # ↓ 没有示例。
    if features[IDX["examples"]] == 0.0:
        # ↓ 加入具体性建议。
        add("specificity", 75.0, "Add one short example: 'input X should produce output Y'.",
            "加入一个简短示例：“输入 X 应得到输出 Y”。")
    # ↓ 没有硬性约束。
    if features[IDX["constraints"]] < 0.25:
        # ↓ 加入约束建议。
        add("constraints", 105.0, "State hard limits: length, allowed libraries, forbidden claims or a deadline.",
            "写出硬性限制：长度、可用库、禁止编造的内容或截止时间。")
    # ↓ 没有输出格式。
    if features[IDX["format"]] == 0.0:
        # ↓ 加入约束建议。
        add("constraints", 100.0, "Specify the output shape: Markdown sections, JSON keys, a table or one code block.",
            "指定输出形状：Markdown 小标题、JSON 键、表格或单个代码块。")
    # ↓ 没有验收标准。
    if features[IDX["success"]] == 0.0:
        # ↓ 加入约束建议。
        add("constraints", 90.0, "Say how you will judge the answer: tests pass, format matches, reviewer approves.",
            "说明你会怎样判定答案：测试通过、格式匹配、评审通过。")
    # ↓ 没有背景。
    if features[IDX["context"]] == 0.0:
        # ↓ 加入上下文建议。
        add("context", 108.0,
            "Add one or two sentences of background: product, data, audience and the decision at stake.",
            "补充一两句背景：产品、数据、受众以及要做的决策。")
    # ↓ 没有角色。
    if features[IDX["role"]] == 0.0:
        # ↓ 加入上下文建议。
        add("context", 78.0,
            "Assign a role with real standards, for example 'a senior Python engineer who writes tests'.",
            "指定一个带真实标准的角色，例如“写测试的资深 Python 工程师”。")
    # ↓ 文本过短。
    if features[IDX["length"]] < 0.35:
        # ↓ 加入上下文建议。
        add("context", 65.0, "The prompt is very short. Add the missing context instead of hoping the model guesses.",
            "提示词太短，请补齐缺失的背景，不要指望模型猜。")
    # ↓ 按优先级从高到低排序。
    candidates.sort(key=lambda item: item["priority"], reverse=True)
    # ↓ 去掉 priority 字段，最多返回 6 条。
    return [{"dimension": item["dimension"], "text": item["text"]} for item in candidates[:6]]


def _strengths(features: list, subscores: dict) -> list:
    """列出已经做得好的维度，避免反馈只盯着缺点。"""
    # ↓ 结果列表。
    items = []
    # ↓ 约束明确。
    if subscores["constraints"] >= 65.0:
        # ↓ 加入优点。
        items.append({"en": "Constraints and output format are explicit.", "zh": "约束与输出格式已经明确。"})
    # ↓ 上下文完整。
    if subscores["context"] >= 65.0:
        # ↓ 加入优点。
        items.append({"en": "Background and audience are supplied.", "zh": "已经提供了背景与受众。"})
    # ↓ 具体性高。
    if subscores["specificity"] >= 65.0:
        # ↓ 加入优点。
        items.append({"en": "Concrete values, terms or examples make the task checkable.",
                      "zh": "具体值、术语或示例让任务可检查。"})
    # ↓ 清晰度高。
    if subscores["clarity"] >= 65.0:
        # ↓ 加入优点。
        items.append({"en": "The request is readable and well structured.", "zh": "请求可读且结构清楚。"})
    # ↓ 没有模糊词。
    if features[IDX["ambiguity"]] == 0.0:
        # ↓ 加入优点。
        items.append({"en": "No ambiguity markers were detected.", "zh": "没有检测到模糊词。"})
    # ↓ 有示例。
    if features[IDX["examples"]] > 0.0:
        # ↓ 加入优点。
        items.append({"en": "An example anchors the expected output.", "zh": "示例锚定了期望输出。"})
    # ↓ 最多 4 条。
    return items[:4]


def score_prompt(text: str) -> dict:
    """给任意提示词打分：总分、四个子分、等级、建议、强项与统计。"""
    # ↓ 提特征。
    features = featurize(text)
    # ↓ 优先用训练好的 Ridge 模型；used_model 记录本次是否真的用到了模型权重。
    predicted = QUALITY_MODEL.predict(features) if QUALITY_MODEL else {}
    # ↓ 记录模型是否可用（而不是是否走了兜底）。
    used_model = bool(predicted)
    # ↓ 模型不可用时走规则公式。
    if not predicted:
        # ↓ 规则兜底。
        predicted = _rubric_scores(features)
    # ↓ 四个子分保留一位小数并夹到 0-100。
    subscores = {name: round(max(0.0, min(100.0, float(predicted.get(name, 0.0)))), 1) for name in SUBSCORE_NAMES}
    # ↓ 总分。
    overall = round(max(0.0, min(100.0, float(predicted.get("overall", 0.0)))), 1)
    # ↓ 分数等级。
    grade = _grade_from_score(overall)
    # ↓ 决策树给出的等级（仅用于模型可解释性展示）。
    tree_band = BAND_MODEL.predict_label(features) if BAND_MODEL else grade
    # ↓ 判断路径。
    tree_path = BAND_MODEL.path(features) if BAND_MODEL else []
    # ↓ 统计信息。
    stats = {
        "chars": len((text or "").strip()),
        "words": len(re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", text or "")),
        "sentences": max(1, len([s for s in re.split(r"[.!?。！？\n]+", text or "") if s.strip()])),
    }
    # ↓ 返回完整评分对象。
    return {
        "overall": overall,
        "grade": grade,
        "grade_label": BAND_LABELS.get(grade, {"en": grade, "zh": grade}),
        "subscores": subscores,
        "subscore_labels": SUBSCORE_LABELS,
        "suggestions": _suggestions(features, subscores),
        "strengths": _strengths(features, subscores),
        "tree_band": tree_band,
        "tree_path": tree_path,
        "stats": stats,
        "features": {name: round(features[index], 3) for index, name in enumerate(FEATURE_NAMES)},
        "model_used": used_model,
    }


# ============================================================
# 四、模式库检索与目标识别
# ============================================================

# ↓ 目标到默认模式的映射：目标由用户选择，模式由目标决定，再用文本相似度兜底。
GOAL_PATTERN = {
    "code": "code_generation",
    "debug": "debugging",
    "summarize": "summarization",
    "translate": "translation",
    "analyze": "analysis",
    "roleplay": "role_play",
    "extract": "extraction",
    "classify": "classification",
    "brainstorm": "brainstorming",
    "teach": "teaching",
    "transform": "data_transformation",
    "evaluate": "evaluation",
    "write": "writing",
    "other": "writing",
}

# ↓ 从模糊需求中识别目标的线索词。元组第三项是权重：
#   调试/翻译/代码有更强的字面信号，给更高权重，避免“读取销售数据并写代码”
#   因为同时出现“数据”而被误判成纯分析任务。
GOAL_CUES = [
    ("debug", ["error", "bug", "traceback", "crash", "报错", "异常", "崩溃", "调试", "不生效", "结果不对"], 2.0),
    ("translate", ["translat", "翻译", "译文"], 2.0),
    ("code", ["code", "代码", "函数", "脚本", "程序", "接口"], 1.6),
    ("summarize", ["summar", "总结", "摘要", "概括", "提炼"], 1.4),
    ("classify", ["classif", "label", "标注", "分类", "打标签"], 1.0),
    ("extract", ["extract", "抽取", "提取", "字段"], 1.0),
    ("transform", ["convert", "transform", "转换", "csv", "json", "格式互转"], 1.0),
    ("evaluate", ["review", "evaluate", "评审", "评估", "打分", "检查一下"], 1.0),
    ("roleplay", ["role", "扮演", "面试", "模拟对话", "模拟面试"], 1.0),
    ("brainstorm", ["brainstorm", "idea", "点子", "想法", "头脑风暴"], 1.0),
    ("teach", ["teach", "explain", "讲解", "解释", "原理", "什么意思"], 1.0),
    ("analyze", ["analy", "分析", "数据", "趋势", "原因"], 1.0),
    ("write", ["write", "写", "文案", "公告", "文章", "邮件"], 1.0),
]

# ↓ 模式检索语料：标题 + 摘要 + 适用场景 + 标签。
PATTERN_DOCS = [
    (p.get("title", {}).get("en", "") + " " + p.get("summary", {}).get("en", "") + " "
     + p.get("when", {}).get("en", "") + " " + " ".join(p.get("tags", [])))
    for p in PATTERNS
]
# ↓ 训练一个极小的 TF-IDF 索引；13 篇文档，构建成本可以忽略。
PATTERN_INDEX = nlp.TFIDF(min_df=1, max_features=4000)
# ↓ 只有存在文档时才训练，避免空列表导致异常。
if PATTERN_DOCS:
    # ↓ 拟合。
    PATTERN_INDEX.fit(PATTERN_DOCS)


def _detect_goal(prompt: str) -> str:
    """用关键词线索猜测任务目标，用于预选模式和展示。"""
    # ↓ 小写。
    low = (prompt or "").lower()
    # ↓ 记录每个目标的命中数。
    best_goal = "other"
    # ↓ 最高分。
    best_score = 0
    # ↓ 按权重遍历。
    for goal, cues, weight in GOAL_CUES:
        # ↓ 命中数乘以权重，得到该目标的得分。
        score = _hit_count(low, cues) * float(weight)
        # ↓ 只有严格更高才替换，保证同分时前面的目标优先。
        if score > best_score:
            # ↓ 更新分数。
            best_score = score
            # ↓ 更新目标。
            best_goal = goal
    # ↓ 返回。
    return best_goal


def _pattern_by_id(pattern_id: str) -> dict | None:
    """按 id 查找模式。"""
    # ↓ 线性查找：13 条数据，无需额外索引。
    for pattern in PATTERNS:
        # ↓ 命中则返回。
        if pattern.get("id") == pattern_id:
            return pattern
    # ↓ 未找到。
    return None


def _generic_pattern() -> dict:
    """数据缺失时的通用模式，保证界面与组装流程仍可运行。"""
    # ↓ 返回一个最小的双语模式对象。
    return {
        "id": "generic",
        "goal": "other",
        "category": "general",
        "category_label": {"en": "General", "zh": "通用"},
        "title": {"en": "General prompt", "zh": "通用提示词"},
        "summary": {"en": "A seven-section prompt skeleton for any task.", "zh": "适用于任意任务的七段式骨架。"},
        "when": {"en": "Use when no specialised pattern fits.", "zh": "没有更专门的模式时使用。"},
        "structure": [],
        "example": {"en": "", "zh": ""},
        "tips": [],
        "tags": ["general"],
        "difficulty": "beginner",
    }


def _select_pattern(goal: str, prompt: str, override: str = "") -> tuple:
    """选择最终使用的模式，并返回 (模式, 选择依据)。"""
    # ↓ 用户从模式库显式选择的模式优先级最高。
    if override:
        # ↓ 查找。
        selected = _pattern_by_id(override)
        # ↓ 命中则返回“显式选择”。
        if selected:
            return selected, "explicit"
    # ↓ 目标映射。
    mapped = _pattern_by_id(GOAL_PATTERN.get(goal, "writing"))
    # ↓ 命中则返回“按目标映射”。
    if mapped:
        return mapped, "goal"
    # ↓ 目标映射失败时用 TF-IDF 在模式库中检索。
    if PATTERN_DOCS and prompt:
        # ↓ 相似度。
        scores = PATTERN_INDEX.similarity(prompt, PATTERN_DOCS)
        # ↓ 最大下标。
        index = int(np.argmax(scores))
        # ↓ 相似度足够高才采用。
        if float(scores[index]) > 0.02 and index < len(PATTERNS):
            return PATTERNS[index], "retrieval"
    # ↓ 最后兜底。
    return (_generic_pattern(), "fallback")


# ============================================================
# 五、决策树导航
# ============================================================

def _fallback_tree() -> dict:
    """数据文件缺失时的最小决策树：仍然能完成一次澄清并终止。"""
    # ↓ 三个问题足以演示“目标 → 受众 → 验收”的主干。
    return {
        "start": "goal",
        "max_steps": 3,
        "questions": [
            {"key": "goal", "phase": "goal",
             "question": {"en": "What should the assistant produce?", "zh": "你希望助手产出什么？"},
             "help": {"en": "Pick the closest task.", "zh": "选择最接近的任务。"},
             "options": [
                 {"id": "code", "label": {"en": "Code", "zh": "代码"},
                  "value": {"en": "working code", "zh": "可运行的代码"}, "next": "audience"},
                 {"id": "summarize", "label": {"en": "A summary", "zh": "摘要"},
                  "value": {"en": "a faithful summary", "zh": "忠实的摘要"}, "next": "audience"},
                 {"id": "other", "label": {"en": "Something else", "zh": "其他"},
                  "value": {"en": "a general deliverable", "zh": "通用交付物"}, "next": "audience"},
             ], "next": "audience"},
            {"key": "audience", "phase": "audience",
             "question": {"en": "Who will read it?", "zh": "谁会阅读？"},
             "help": {"en": "Audience controls vocabulary.", "zh": "受众决定用词。"},
             "options": [
                 {"id": "beginner", "label": {"en": "A beginner", "zh": "初学者"},
                  "value": {"en": "a beginner", "zh": "初学者"}, "next": "success"},
                 {"id": "developer", "label": {"en": "A developer", "zh": "开发者"},
                  "value": {"en": "a developer", "zh": "开发者"}, "next": "success"},
                 {"id": "executive", "label": {"en": "An executive", "zh": "管理者"},
                  "value": {"en": "an executive", "zh": "管理者"}, "next": "success"},
             ], "next": "success"},
            {"key": "success", "phase": "success",
             "question": {"en": "How will you check the answer?", "zh": "你会怎样检查答案？"},
             "help": {"en": "This is the final question.", "zh": "这是最后一个问题。"},
             "options": [
                 {"id": "runnable", "label": {"en": "It runs", "zh": "能运行"},
                  "value": {"en": "it runs without errors", "zh": "能运行且不报错"}, "next": "__done__"},
                 {"id": "format_ok", "label": {"en": "The format matches", "zh": "格式符合"},
                  "value": {"en": "the format matches", "zh": "格式符合要求"}, "next": "__done__"},
             ], "next": "__done__"},
        ],
    }


def _nodes_map() -> dict:
    """返回问题索引；正常数据为空时使用最小兜底树。"""
    # ↓ 正常数据优先。
    if NODES:
        return NODES
    # ↓ 兜底树。
    fallback = _fallback_tree()
    # ↓ 建索引返回。
    return {q["key"]: q for q in fallback["questions"]}


def _start_node() -> str:
    """返回起始问题 key；数据缺失时使用兜底树的起点。"""
    # ↓ 正常数据优先。
    return START_NODE if NODES else "goal"


def _max_steps() -> int:
    """返回最大问题数；数据缺失时使用兜底树的设置。"""
    # ↓ 正常数据优先。
    return MAX_STEPS if NODES else 3


def _question_payload(node: dict, step: int, estimate: int) -> dict:
    """把内部问题节点转换成前端可渲染的结构。"""
    # ↓ 只暴露必要字段，不泄露 value 与 next。
    options = [{"id": opt.get("id"), "label": opt.get("label", {})} for opt in node.get("options", [])]
    # ↓ 进度百分比：已回答步数 / 预估步数。
    percent = 0 if estimate <= 0 else min(95, int(round((step - 1) * 100.0 / estimate)))
    # ↓ 返回。
    return {
        "key": node.get("key"),
        "phase": node.get("phase", ""),
        "question": node.get("question", {}),
        "help": node.get("help", {}),
        "options": options,
        "step": step,
        "estimate": estimate,
        "percent": percent,
        "allow_custom": True,
    }


def _find_option(node: dict, option_id: str) -> dict | None:
    """在问题节点里按 id 查找选项。"""
    # ↓ 遍历。
    for option in node.get("options", []):
        # ↓ 命中。
        if option.get("id") == option_id:
            # ↓ 返回。
            return option
    # ↓ 未找到。
    return None


def _next_after(node: dict, option_id: str) -> str:
    """计算回答之后的下一个问题：选项路由优先，否则走节点默认路由。"""
    # ↓ 跳过或自定义回答不触发分支，直接走默认下一问。
    if option_id in ("skip", "custom"):
        # ↓ 默认路由。
        return node.get("next") or "__done__"
    # ↓ 查找选项。
    option = _find_option(node, option_id)
    # ↓ 选项自带路由优先。
    if option and option.get("next"):
        # ↓ 返回选项路由。
        return option["next"]
    # ↓ 节点默认路由。
    return node.get("next") or "__done__"


def _skip_answered(next_id: str, answers: dict) -> str:
    """如果下一问已经回答过（数据异常成环），沿默认路由继续，保证流程终止。"""
    # ↓ 当前目标。
    current = next_id
    # ↓ 防御计数，避免死循环。
    guard = 0
    # ↓ 节点索引。
    nodes = _nodes_map()
    # ↓ 只要还没结束且已经回答过，就继续前进。
    while current != "__done__" and current in answers and guard < 20:
        # ↓ 取节点。
        node = nodes.get(current)
        # ↓ 节点不存在则结束。
        if not node:
            return "__done__"
        # ↓ 前进。
        current = node.get("next") or "__done__"
        # ↓ 计数。
        guard += 1
    # ↓ 返回。
    return current


def _estimate_steps(node_id: str) -> int:
    """沿默认分支估算还需要多少问题，用于界面进度。"""
    # ↓ 计数。
    count = 0
    # ↓ 当前节点。
    current = node_id
    # ↓ 已访问集合，防止数据成环。
    seen = set()
    # ↓ 节点索引。
    nodes = _nodes_map()
    # ↓ 最多走到最大步数 + 5。
    while current and current != "__done__" and count < _max_steps() + 5:
        # ↓ 节点。
        node = nodes.get(current)
        # ↓ 不存在则停止。
        if not node:
            break
        # ↓ 计数。
        count += 1
        # ↓ 记录访问。
        seen.add(current)
        # ↓ 默认路径：选第一个带 next 的选项，否则用节点默认路由。
        nxt = None
        # ↓ 遍历选项。
        for option in node.get("options", []):
            # ↓ 找到第一个带分支的选项。
            if option.get("next"):
                # ↓ 记录。
                nxt = option["next"]
                # ↓ 停止。
                break
        # ↓ 没有分支则用默认路由。
        nxt = nxt or node.get("next") or "__done__"
        # ↓ 成环保护。
        if nxt in seen:
            break
        # ↓ 前进。
        current = nxt
    # ↓ 至少为 1。
    return max(1, count)


# ============================================================
# 六、最终提示词模板引擎
# ============================================================

# ↓ 每个目标的角色设定：角色必须携带真实专业标准，而不是“有用的助手”。
GOAL_ROLE = {
    "code": {"en": "You are a senior software engineer who writes production-ready, testable code.",
             "zh": "你是一名资深软件工程师，擅长编写可运行、可测试的生产级代码。"},
    "debug": {"en": "You are a debugging specialist who reasons from evidence before changing code.",
              "zh": "你是一名调试专家，先根据证据定位原因，再修改代码。"},
    "summarize": {"en": "You are an editor who compresses text without losing facts.",
                  "zh": "你是一名编辑，擅长在不丢失事实的前提下压缩文本。"},
    "translate": {"en": "You are a professional translator and a native speaker of the target language.",
                  "zh": "你是一名专业译者，且目标语言为母语。"},
    "analyze": {"en": "You are a data analyst who separates evidence from assumptions.",
                "zh": "你是一名数据分析师，严格区分证据与假设。"},
    "roleplay": {"en": "You are a convincing role-player who stays in character and follows the scene rules.",
                 "zh": "你是一名有说服力的角色扮演者，保持角色并遵守场景规则。"},
    "extract": {"en": "You are an information-extraction specialist who copies values exactly.",
                "zh": "你是一名信息抽取专家，严格照抄原文数值。"},
    "classify": {"en": "You are a meticulous annotator who follows a written rubric.",
                 "zh": "你是一名严谨的标注员，严格按书面规则工作。"},
    "brainstorm": {"en": "You are a creative facilitator who generates options and then filters them.",
                   "zh": "你是一名创意主持人，先发散再收敛。"},
    "teach": {"en": "You are a patient teacher who checks understanding.",
              "zh": "你是一名耐心的老师，会检查学生是否真正理解。"},
    "transform": {"en": "You are a data engineer who never silently drops rows.",
                  "zh": "你是一名数据工程师，绝不静默丢弃数据行。"},
    "evaluate": {"en": "You are a strict reviewer who uses a named rubric and quoted evidence.",
                 "zh": "你是一名严格评审者，使用明确评分表并引用原文证据。"},
    "write": {"en": "You are an experienced writer with a controlled voice.",
              "zh": "你是一名经验丰富的写作者，文风可控。"},
    "other": {"en": "You are a careful assistant who follows the specification exactly.",
              "zh": "你是一名严谨的助手，严格按规格执行。"},
}

# ↓ 每个目标的任务扩展句：把“做什么”写得更可执行。
GOAL_TASK = {
    "code": {"en": "Define the interface, validate inputs, handle edge cases, and include at least one runnable test.",
             "zh": "写清接口，校验输入，处理边界情况，并至少包含一个可运行的测试。"},
    "debug": {
        "en": "List the most likely causes with one verification step each, then apply the smallest confirmed fix and add a regression test.",
        "zh": "先列出最可能的原因并为每个原因给一步验证，再应用最小修改并补回归测试。"},
    "summarize": {
        "en": "Preserve decisions, numbers and owners; mark missing details as 'not stated' instead of guessing.",
        "zh": "保留决策、数字与责任人；缺失信息写“原文未说明”，不要猜测。"},
    "translate": {
        "en": "Preserve meaning, register and terminology; list ambiguous phrases instead of silently choosing a meaning.",
        "zh": "保留含义、语体与术语；遇到歧义短语要列出，而不是默默选择一种含义。"},
    "analyze": {"en": "State assumptions, separate evidence from inference, and end with a recommendation.",
                "zh": "写出假设，区分证据与推断，并以可执行建议收尾。"},
    "roleplay": {"en": "Stay in character, ask one question at a time, and debrief with quoted evidence at the end.",
                 "zh": "保持角色，一次只问一个问题，结束时引用原话复盘。"},
    "extract": {
        "en": "Use the schema exactly, copy values, and route unparseable items to a rejected list with reasons.",
        "zh": "严格按字段表输出，照抄数值，无法解析的条目放入拒绝列表并说明原因。"},
    "classify": {"en": "Apply the label definitions and the tie-breaking rule, and include evidence for every label.",
                 "zh": "按标签定义与冲突规则判断，并为每个标签给出证据。"},
    "brainstorm": {
        "en": "Group ideas into distinct directions, then score impact and effort before recommending the top three.",
        "zh": "把点子分成不同方向，再按影响力与成本打分，最后推荐前三名。"},
    "teach": {
        "en": "Use one analogy with its limits, explain in ordered steps, and finish with comprehension questions.",
        "zh": "使用一个类比并说明局限，按步骤讲解，最后用问题检查理解。"},
    "transform": {"en": "Map every field, define null handling, and report rows in, rows out and rows rejected.",
                  "zh": "为每个字段写映射，定义空值处理，并报告输入行数、输出行数与拒绝行数。"},
    "evaluate": {
        "en": "Score against the rubric, quote evidence for every issue, label severity, and end with a verdict.",
        "zh": "按评分表打分，每个问题引用证据，标注严重度，并以结论收尾。"},
    "write": {"en": "Anchor the voice, name the single action, respect the word limit, and avoid banned clichés.",
              "zh": "锚定文风，只指定一个行动，遵守字数上限，避免禁用陈词滥调。"},
    "other": {"en": "State assumptions, follow the format, and verify the result before replying.",
              "zh": "写出假设，遵守格式，并在回复前自检。"},
}

# ↓ 语气映射。
TONE_TEXT = {
    "neutral": {"en": "Use a neutral, professional tone.", "zh": "使用中性、专业的语气。"},
    "concise": {"en": "Be concise and direct.", "zh": "表达简洁直接。"},
    "friendly": {"en": "Use a friendly, encouraging tone.", "zh": "使用友好、鼓励的语气。"},
    "formal": {"en": "Use a formal, precise tone.", "zh": "使用正式、严谨的语气。"},
    "persuasive": {"en": "Be persuasive without exaggeration.", "zh": "有说服力但不夸大。"},
    "academic": {"en": "Use an academic tone with hedged claims.", "zh": "使用学术语气，措辞审慎。"},
}

# ↓ 分支问题的默认值：用户跳过分支时使用，保证模板完整。
BRANCH_DEFAULTS = {
    "code_detail": {"en": "the simplest working implementation", "zh": "最简单可用的实现"},
    "debug_detail": {"en": "the failure mode you describe", "zh": "你描述的故障现象"},
    "summarize_detail": {"en": "the supplied long text", "zh": "所提供的长文本"},
    "translate_target": {"en": "the target language you specified", "zh": "你指定的目标语言"},
    "analyze_detail": {"en": "the supplied data or situation", "zh": "所提供的数据或情况"},
    "extract_detail": {"en": "the supplied source text", "zh": "所提供的原始文本"},
    "classify_detail": {"en": "the supplied label set", "zh": "所提供的标签集"},
    "transform_detail": {"en": "the supplied source and target schemas", "zh": "所提供的源与目标结构"},
    "json_schema": {"en": "the simplest valid JSON shape", "zh": "最简单的合法 JSON 结构"},
    "length": {"en": "no fixed limit", "zh": "不设固定长度"},
}


# ↓ 示例骨架：根据目标与格式给出“形状示例”，而不是编造内容。
def _example_scaffold(goal: str, format_id: str, lang: str) -> str:
    """返回一段可直接放进提示词的示例骨架。"""
    # ↓ JSON 格式优先。
    if format_id == "json":
        # ↓ 返回英文或中文 JSON 示例。
        return '{"field_1": "value", "field_2": 0}' if lang == "en" else '{"字段1": "值", "字段2": 0}'
    # ↓ 表格格式。
    if format_id == "table":
        # ↓ 返回表头与一行示例。
        return "| item | value |\n| --- | --- |\n| example | 0 |" if lang == "en" else "| 项目 | 数值 |\n| --- | --- |\n| 示例 | 0 |"
    # ↓ 要点格式。
    if format_id == "bullets":
        # ↓ 返回三条要点。
        return "- Point one\n- Point two\n- Point three" if lang == "en" else "- 要点一\n- 要点二\n- 要点三"
    # ↓ 代码任务。
    if goal == "code":
        # ↓ 返回输入、输出与断言。
        return ("```python\n# input example\nresult = solve(input_value)\nassert result == expected_value\n```"
                if lang == "en" else "```python\n# 输入示例\nresult = solve(input_value)\nassert result == expected_value\n```")
    # ↓ 默认：输入输出对照。
    return "Input: ... -> Output: ..." if lang == "en" else "输入：…… → 输出：……"


# ↓ 七段式标题。
SECTION_TITLES = {
    "role": {"en": "Role", "zh": "角色"},
    "task": {"en": "Task", "zh": "任务"},
    "context": {"en": "Context", "zh": "上下文"},
    "constraints": {"en": "Constraints", "zh": "约束"},
    "format": {"en": "Output format", "zh": "输出格式"},
    "examples": {"en": "Examples", "zh": "示例"},
    "verification": {"en": "Verification", "zh": "验收"},
}


def _detect_lang(text: str) -> str:
    """根据汉字比例判断提示词语言：超过 15% 视为中文。"""
    # ↓ 文本为空默认英文。
    if not text:
        return "en"
    # ↓ 统计汉字数。
    cjk = len(CJK_RE.findall(text))
    # ↓ 非空白字符数。
    visible = len(re.sub(r"\s+", "", text))
    # ↓ 比例判断。
    return "zh" if visible and cjk / visible > 0.15 else "en"


def _answer_value(answers: dict, key: str, lang: str, default: dict | None = None) -> str:
    """从答案字典取指定语言的值；跳过或缺失时使用默认值。"""
    # ↓ 取答案记录。
    record = answers.get(key) or {}
    # ↓ 非跳过记录才有值。
    if record and not record.get("skipped"):
        # ↓ 取双语值。
        value = record.get("value", {}) or {}
        # ↓ 优先当前语言，再退回英文。
        text = value.get(lang) or value.get("en") or ""
        # ↓ 非空则返回。
        if text:
            return text
    # ↓ 默认值。
    if default:
        # ↓ 返回默认值对应语言。
        return default.get(lang) or default.get("en") or ""
    # ↓ 再查分支默认表。
    fallback = BRANCH_DEFAULTS.get(key)
    # ↓ 命中则返回。
    if fallback:
        # ↓ 取语言。
        return fallback.get(lang) or fallback.get("en") or ""
    # ↓ 最后返回空串。
    return ""


def _option_id(answers: dict, key: str, default: str = "") -> str:
    """取某个问题的选项 id；跳过或缺失时返回默认值。"""
    # ↓ 取记录。
    record = answers.get(key) or {}
    # ↓ 跳过视为缺失。
    if record.get("skipped"):
        return default
    # ↓ 返回选项 id。
    return record.get("option_id") or default


def assemble_prompt(vague: str, answers: dict, pattern: dict, lang: str) -> dict:
    """七段式模板引擎：返回 sections、最终提示词与关键上下文。"""
    # ↓ 目标 id；自定义回答时退回 other。
    goal = _option_id(answers, "goal", "other")
    # ↓ 目标不在模板表里时统一按 other 处理。
    if goal not in GOAL_ROLE:
        goal = "other"
    # ↓ 各段取值。
    audience = _answer_value(answers, "audience", lang, {"en": "a general professional reader", "zh": "一般专业读者"})
    # ↓ 分支细节：不同目标对应不同的分支 key。
    branch_key = {
        "code": "code_detail", "debug": "debug_detail", "summarize": "summarize_detail",
        "translate": "translate_target", "analyze": "analyze_detail", "extract": "extract_detail",
        "classify": "classify_detail", "transform": "transform_detail",
    }.get(goal, "")
    # ↓ 分支值。
    detail = _answer_value(answers, branch_key, lang) if branch_key else ""
    # ↓ 如果没有分支或用户跳过，用目标名补一个合理描述。
    if not detail:
        detail = {"en": "the requested deliverable", "zh": "所请求的交付物"}[lang]
    # ↓ 约束。
    constraint = _answer_value(answers, "constraints", lang,
                               {"en": "no special constraints beyond accuracy and honesty",
                                "zh": "除准确与诚实外没有特殊约束"})
    # ↓ 长度。
    length = _answer_value(answers, "length", lang, {"en": "no fixed limit", "zh": "不设固定长度"})
    # ↓ 语气。
    tone_id = _option_id(answers, "tone", "neutral")
    # ↓ 语气文案。
    tone = TONE_TEXT.get(tone_id, TONE_TEXT["neutral"]).get(lang, "")
    # ↓ 格式 id。
    format_id = _option_id(answers, "format", "markdown")
    # ↓ 格式值。
    format_text = _answer_value(answers, "format", lang,
                                {"en": "Markdown with short headings", "zh": "带简短小标题的 Markdown"})
    # ↓ JSON 结构。
    schema = _answer_value(answers, "json_schema", lang) if format_id == "json" else ""
    # ↓ 示例策略。
    example_policy = _answer_value(answers, "examples", lang,
                                   {"en": "no example; follow the written format", "zh": "不需要示例，按文字格式执行"})
    # ↓ 示例选项 id，用于决定是否放骨架。
    example_id = _option_id(answers, "examples", "none")
    # ↓ 验收标准。
    success = _answer_value(answers, "success", lang,
                            {"en": "the answer can be used without edits", "zh": "答案无需修改即可使用"})
    # ↓ 原始需求去掉多余空白。
    clean_vague = re.sub(r"\s+", " ", (vague or "").strip())
    # ↓ 角色正文：中文直接拼接，英文用空格分隔两句话。
    role_body = GOAL_ROLE[goal].get(lang, "") + (" " if lang == "en" else "") + tone
    # ↓ 任务段：明确动词 + 原始需求 + 目标扩展。
    task_head = "Write " if lang == "en" else "请生成"
    # ↓ 英文里选项值可能以大写开头（例如 “One function or module”），
    #   放进句子中间时把普通单词的首字母小写；全大写缩写（API、JSON）保持不变。
    detail_inline = detail
    # ↓ 仅英文、且第二个字符是小写时才降首字母，避免破坏缩写。
    if lang == "en" and len(detail) > 1 and detail[0].isupper() and detail[1].islower():
        # ↓ 降首字母。
        detail_inline = detail[0].lower() + detail[1:]
    # ↓ 任务正文：中文用句号且不加空格，英文用句点加空格。
    task_body = (
            task_head + detail_inline + ("." if lang == "en" else "。") + (" " if lang == "en" else "")
            + GOAL_TASK[goal].get(lang, "")
            + (" Original request: \"" + clean_vague + "\"." if lang == "en" else " 原始需求：“" + clean_vague + "”。")
    )
    # ↓ 上下文段。
    context_body = (
                       ("Audience: " + audience + ". Scope: " + detail + ". ")
                       if lang == "en" else
                       ("受众：" + audience + "。范围：" + detail + "。")
                   ) + (
                       "If a required detail is missing, state an explicit assumption instead of inventing facts."
                       if lang == "en" else
                       "如果缺少必要信息，请明确写出假设，不要编造事实。"
                   )
    # ↓ 约束段。
    constraints_body = (
        ("Hard constraints: " + constraint + ". Length: " + length + ".\n"
                                                                     "- Do not fabricate facts, numbers, names or sources.\n"
                                                                     "- If a detail is unknown, write \"not stated\" instead of guessing.")
        if lang == "en" else
        ("硬性约束：" + constraint + "。长度：" + length + "。\n"
                                                        "- 不得编造事实、数字、名称或来源。\n"
                                                        "- 不知道的细节写“原文未说明”，不要猜测。")
    )
    # ↓ 格式段。
    format_body = (
        ("Produce " + format_text + "."
         + ((" JSON shape: " + schema + ".") if schema else "")
         + " The output must be usable without reformatting.")
        if lang == "en" else
        ("输出" + format_text + "。"
         + ((" JSON 结构：" + schema + "。") if schema else "")
         + "结果应无需再次排版即可使用。")
    )
    # ↓ 示例段：用户选“不需要示例”时不放骨架。
    if example_id == "none":
        # ↓ 明确说明没有示例。
        examples_body = (
            "No example is supplied. Follow the output format exactly and keep the structure consistent."
            if lang == "en" else
            "不提供示例。请严格遵循输出格式，并保持结构一致。"
        )
    else:
        # ↓ 有示例时放入策略与形状骨架。
        examples_body = (
            ("Example policy: " + example_policy + ".\nShape example:\n" + _example_scaffold(goal, format_id, lang))
            if lang == "en" else
            ("示例策略：" + example_policy + "。\n形状示例：\n" + _example_scaffold(goal, format_id, lang))
        )
    # ↓ 验收段：包含三条自检要点，形成结构化排版。
    verification_body = (
        ("Acceptance: " + success + ".\nBefore replying, check:\n"
                                    "- every constraint above is respected;\n"
                                    "- the output matches the requested format;\n"
                                    "- missing facts are marked instead of invented.")
        if lang == "en" else
        ("验收标准：" + success + "。\n回复前请自检：\n"
                                 "- 是否遵守上述每条约束；\n"
                                 "- 是否符合要求的输出格式；\n"
                                 "- 缺失事实是否已标注而不是编造。")
    )
    # ↓ 组装七段。
    sections = [
        {"key": "role", "title": SECTION_TITLES["role"], "body": role_body},
        {"key": "task", "title": SECTION_TITLES["task"], "body": task_body},
        {"key": "context", "title": SECTION_TITLES["context"], "body": context_body},
        {"key": "constraints", "title": SECTION_TITLES["constraints"], "body": constraints_body},
        {"key": "format", "title": SECTION_TITLES["format"], "body": format_body},
        {"key": "examples", "title": SECTION_TITLES["examples"], "body": examples_body},
        {"key": "verification", "title": SECTION_TITLES["verification"], "body": verification_body},
    ]
    # ↓ 拼接为 Markdown：每段一个二级标题，段间空行。
    prompt = "\n\n".join("## " + sec["title"].get(lang, "") + "\n" + sec["body"] for sec in sections)
    # ↓ 返回。
    return {
        "prompt": prompt,
        "sections": sections,
        "goal": goal,
        "detail": detail,
        "audience": audience,
        "constraint": constraint,
        "length": length,
        "format_text": format_text,
        "example_policy": example_policy,
        "success": success,
        "pattern": pattern,
    }


def _clip_text(text: str, limit: int = 90) -> str:
    """截断文本用于对比表，避免过长。"""
    # ↓ 去掉换行并压缩空白。
    clean = re.sub(r"\s+", " ", (text or "").strip())
    # ↓ 超长时加省略号。
    return clean if len(clean) <= limit else clean[: max(0, limit - 1)] + "…"


def _comparison(assembled: dict, vague: str, lang: str) -> list:
    """构造前/后对比表：每个维度说明“原来缺什么，现在补了什么”。"""
    # ↓ 缺失文案。
    missing = {"en": "Missing", "zh": "缺失"}
    # ↓ 行列表。
    rows = [
        {"aspect": SECTION_TITLES["role"], "before": missing,
         "after": {"en": _clip_text(GOAL_ROLE[assembled["goal"]]["en"]),
                   "zh": _clip_text(GOAL_ROLE[assembled["goal"]]["zh"])}},
        {"aspect": SECTION_TITLES["task"], "before": {"en": _clip_text(vague, 70), "zh": _clip_text(vague, 70)},
         "after": {"en": "Concrete deliverable + original request + goal-specific rules",
                   "zh": "具体交付物 + 原始需求 + 目标专属规则"}},
        {"aspect": SECTION_TITLES["context"], "before": missing,
         "after": {"en": _clip_text(assembled["audience"]), "zh": _clip_text(assembled["audience"])}},
        {"aspect": SECTION_TITLES["constraints"], "before": missing,
         "after": {"en": _clip_text(assembled["constraint"] + "; length: " + assembled["length"]),
                   "zh": _clip_text(assembled["constraint"] + "；长度：" + assembled["length"])}},
        {"aspect": SECTION_TITLES["format"], "before": missing,
         "after": {"en": _clip_text(assembled["format_text"]), "zh": _clip_text(assembled["format_text"])}},
        {"aspect": SECTION_TITLES["examples"], "before": missing,
         "after": {"en": _clip_text(assembled["example_policy"]), "zh": _clip_text(assembled["example_policy"])}},
        {"aspect": SECTION_TITLES["verification"], "before": missing,
         "after": {"en": _clip_text(assembled["success"]), "zh": _clip_text(assembled["success"])}},
    ]
    # ↓ 返回。
    return rows


def _diff_tokens(text: str) -> list:
    """为 diff 切分 token：中文按字，英文按词，保留空白。"""
    # ↓ 统计汉字数。
    cjk = len(CJK_RE.findall(text or ""))
    # ↓ 非空白字符数。
    visible = len(re.sub(r"\s+", "", text or ""))
    # ↓ 中文比例高时按字符切分，避免整段中文被当成一个 token。
    if visible and cjk / visible > 0.25:
        # ↓ 逐字符返回。
        return list(text or "")
    # ↓ 英文按“非空白串 + 空白串”切分。
    return re.findall(r"\S+|\s+", text or "")


def word_diff(before: str, after: str) -> list:
    """计算行内差异：返回 same/add/remove 片段，供前端着色展示。"""
    # ↓ 切分两侧 token。
    a = _diff_tokens(before)
    # ↓ 切分改进版。
    b = _diff_tokens(after)
    # ↓ 规模保护：DP 表过大时退化为整段替换，避免阻塞请求。
    if len(a) * len(b) > 250000:
        # ↓ 返回整段删除与新增。
        return [{"op": "remove", "text": before}, {"op": "add", "text": after}]
    # ↓ 构建 (len(a)+1) x (len(b)+1) 的 LCS 长度表。
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    # ↓ 自底向上填表。
    for i in range(len(a) - 1, -1, -1):
        # ↓ 当前行。
        row = dp[i]
        # ↓ 下一行。
        next_row = dp[i + 1]
        # ↓ 遍历 b。
        for j in range(len(b) - 1, -1, -1):
            # ↓ 字符相同则长度 +1。
            if a[i] == b[j]:
                # ↓ 取右下角 +1。
                row[j] = next_row[j + 1] + 1
            else:
                # ↓ 否则取下方与右方的较大值。
                row[j] = next_row[j] if next_row[j] >= row[j + 1] else row[j + 1]
    # ↓ 回溯生成片段。
    ops = []
    # ↓ 双指针。
    i = j = 0

    # ↓ 辅助函数：追加片段并合并相邻同操作。
    def push(op: str, text: str) -> None:
        """把片段加入结果。"""
        # ↓ 空片段忽略。
        if not text:
            return
        # ↓ 相邻同操作则合并。
        if ops and ops[-1]["op"] == op:
            ops[-1]["text"] += text
        else:
            # ↓ 新片段。
            ops.append({"op": op, "text": text})

    # ↓ 回溯。
    while i < len(a) and j < len(b):
        # ↓ 相同字符。
        if a[i] == b[j]:
            # ↓ 记 same。
            push("same", a[i])
            # ↓ 双指针前进。
            i += 1
            j += 1
        # ↓ 走下方表示删除 a[i]。
        elif dp[i + 1][j] >= dp[i][j + 1]:
            # ↓ 记 remove。
            push("remove", a[i])
            # ↓ i 前进。
            i += 1
        else:
            # ↓ 记 add。
            push("add", b[j])
            # ↓ j 前进。
            j += 1
    # ↓ 处理剩余 a。
    while i < len(a):
        # ↓ 删除。
        push("remove", a[i])
        # ↓ 前进。
        i += 1
    # ↓ 处理剩余 b。
    while j < len(b):
        # ↓ 新增。
        push("add", b[j])
        # ↓ 前进。
        j += 1
    # ↓ 返回。
    return ops


def build_result(vague: str, answers: dict, pattern_override: str = "", locale: str = "en",
                 fallback_goal: str = "other") -> dict:
    """给定模糊需求与答案，生成最终提示词、评分、对比与解释。

    fallback_goal：会话创建时由关键词检测出的目标。当用户跳过 goal 问题，
    或选择了“其他”时，用这个目标兜底，避免模板退化成完全通用的写作模式。
    """
    # ↓ 语言跟随原始输入；locale 仅作为极端情况下的兜底。
    lang = _detect_lang(vague) if vague else ("zh" if locale == "zh" else "en")
    # ↓ 目标 id。
    goal = _option_id(answers, "goal", "other")
    # ↓ 用户跳过或选择“其他”时，用会话创建时检测到的目标兜底。
    if goal in ("other", "custom", "") and fallback_goal in GOAL_ROLE:
        # ↓ 使用检测目标。
        goal = fallback_goal
    # ↓ 目标不在模板表里时统一按 other 处理。
    if goal not in GOAL_ROLE:
        # ↓ 兜底。
        goal = "other"
    # ↓ 选择模式：显式选择 > 目标映射 > TF-IDF 检索 > 通用兜底。
    pattern, match_kind = _select_pattern(goal, vague, pattern_override)
    # ↓ 组装提示词。
    assembled = assemble_prompt(vague, answers, pattern, lang)
    # ↓ 模糊版评分。
    before = score_prompt(vague)
    # ↓ 改进版评分。
    after = score_prompt(assembled["prompt"])
    # ↓ 对比表。
    comparison = _comparison(assembled, vague, lang)
    # ↓ 行内 diff。
    diff = word_diff(vague, assembled["prompt"])
    # ↓ 选择依据文案。
    match_text = {
        "explicit": {"en": "You selected this pattern in the library.", "zh": "你在模式库中显式选择了该模式。"},
        "goal": {"en": "The pattern was matched to your task goal.", "zh": "该模式根据你的任务目标自动匹配。"},
        "retrieval": {"en": "The pattern was retrieved by TF-IDF similarity.", "zh": "该模式由 TF-IDF 相似度检索得到。"},
        "fallback": {"en": "No specialised pattern matched, so the generic skeleton was used.",
                     "zh": "没有匹配到专门模式，使用通用骨架。"},
    }.get(match_kind, {"en": "", "zh": ""})
    # ↓ 最大提升维度。
    deltas = {name: after["subscores"][name] - before["subscores"][name] for name in SUBSCORE_NAMES}
    # ↓ 找最大提升。
    best_dim = max(deltas, key=deltas.get) if deltas else "clarity"
    # ↓ 解释为什么这样组装。
    why = [
        {"en": "Task goal: " + goal + ". Pattern: " + pattern.get("title", {}).get("en", "") + ".",
         "zh": "任务目标：" + goal + "。使用模式：" + pattern.get("title", {}).get("zh", "") + "。"},
        match_text,
        {"en": "Each answer became a section of the prompt; skipped branches fell back to safe defaults.",
         "zh": "每个回答都变成了提示词的一个段落；跳过的分支使用了安全的默认值。"},
        {"en": "Ridge scoring moved the prompt from " + str(before["overall"]) + " to " + str(
            after["overall"]) + "; the largest gain is " + best_dim + ".",
         "zh": "Ridge 评分从 " + str(before["overall"]) + " 提升到 " + str(
             after["overall"]) + "；提升最大的是" + SUBSCORE_LABELS.get(best_dim, {}).get("zh", best_dim) + "。"},
        {"en": "The execution preview uses a local retrieval + character n-gram model, not a cloud LLM.",
         "zh": "执行预览使用本地检索 + 字符 n-gram 模型，不是云端大模型。"},
    ]
    # ↓ 回答数量。
    answered = len([1 for rec in answers.values() if not (rec or {}).get("skipped")])
    # ↓ 返回完整结果。
    return {
        "locale": lang,
        "goal": goal,
        "pattern": pattern,
        "pattern_match": match_kind,
        "final_prompt": assembled["prompt"],
        "sections": assembled["sections"],
        "score_before": before,
        "score_after": after,
        "comparison": comparison,
        "diff": diff,
        "explanation": {
            "why": why,
            "answered": answered,
            "defaults_used": [key for key, rec in answers.items() if (rec or {}).get("skipped")],
            "lang": lang,
        },
    }


# ============================================================
# 七、数据库表与种子数据
# ============================================================

SCHEMA = """
         -- ↓ 教练会话表：一次“模糊需求 → 澄清 → 最终提示词”的完整过程。
         CREATE TABLE IF NOT EXISTS coach_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 自增主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 会话标题（取自模糊需求）
             vague_prompt
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 用户最初输入
             goal
             TEXT
             NOT
             NULL
             DEFAULT
             'other',       -- 识别出的任务目标
             pattern_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 选用的提示词模式
             answers_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 澄清答案（JSON）
             current_node
             TEXT
             NOT
             NULL
             DEFAULT
             'goal',        -- 当前问题 key
             question_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 已回答问题数
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'in_progress',-- in_progress / done
             score_before
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 模糊版总分
             score_after
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 改进版总分
             final_prompt
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最终提示词
             explanation_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 组装解释与对比
             executed
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否做过离线执行预览
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 最后更新时间
         );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_coach_sessions_user ON coach_sessions(user_id, created_at DESC); \
         """


def _ensure_schema(conn) -> None:
    """创建业务表。"""
    # ↓ executescript 可以一次执行多条 SQL。
    conn.executescript(SCHEMA)


def _demo_answers() -> dict:
    """构造一组完整的示例答案，用于种子会话。"""

    # ↓ 辅助函数：用同一段文案填充 label 与 value。
    def rec(option_id: str, en: str, zh: str) -> dict:
        """返回一条答案记录。"""
        return {
            "option_id": option_id,
            "label": {"en": en, "zh": zh},
            "value": {"en": en, "zh": zh},
            "skipped": False,
            "custom": False,
        }

    # ↓ 返回一组代码生成任务的答案。
    return {
        "goal": rec("code", "Write or fix code", "编写或修复代码"),
        "code_detail": rec("function", "One function or module", "单个函数或模块"),
        "audience": rec("developer", "A developer or technical peer", "开发者或技术同行"),
        "format": rec("code_block", "A code block plus notes", "代码块加说明"),
        "constraints": rec("no_deps", "No external libraries / fully offline", "不用外部库或完全离线"),
        "tone": rec("neutral", "Neutral and professional", "中性、专业"),
        "examples": rec("strict", "Yes, follow my example exactly", "是，严格照我的示例"),
        "success": rec("runnable", "It runs without errors", "能运行且不报错"),
    }


def seed(conn) -> None:
    """创建表并在表为空时写入一条演示会话。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有数据则直接返回，保证幂等。
    if conn.execute("SELECT COUNT(*) FROM coach_sessions").fetchone()[0]:
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户则跳过。
    if not demo:
        return
    # ↓ 示例模糊需求。
    vague = "帮我写个代码，能读一个列表并返回最大的三个数"
    # ↓ 示例答案。
    answers = _demo_answers()
    # ↓ 用模板引擎生成最终结果。
    result = build_result(vague, answers, "", "zh")
    # ↓ 标题截断。
    title = _clip_text(vague, 60)
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 插入。
    conn.execute(
        "INSERT INTO coach_sessions(user_id, title, vague_prompt, goal, pattern_id, answers_json, current_node, question_count, status, score_before, score_after, final_prompt, explanation_json, executed, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)",
        (
            demo[0], title, vague, result["goal"], result["pattern"].get("id", ""),
            json.dumps(answers, ensure_ascii=False),
            "__done__", 8, "done", result["score_before"]["overall"], result["score_after"]["overall"],
            result["final_prompt"],
            json.dumps({"why": result["explanation"]["why"], "comparison": result["comparison"]}, ensure_ascii=False),
            now, now),
    )
    # ↓ 提交。
    conn.commit()


# ============================================================
# 八、会话读取、归属校验与序列化
# ============================================================

def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户只能访问自己的，管理员可以访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM coach_sessions WHERE id = ?", (session_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _parse_answers(row: dict) -> dict:
    """安全解析会话里的答案 JSON。"""
    # ↓ 用 try 防止历史数据损坏导致接口 500。
    try:
        # ↓ 解析。
        data = json.loads(row.get("answers_json") or "{}")
        # ↓ 只接受字典。
        return data if isinstance(data, dict) else {}
    except Exception:
        # ↓ 失败返回空字典。
        return {}


def _session_summary(row: dict) -> dict:
    """把数据库行转换成历史列表所需的轻量结构。"""
    # ↓ 返回。
    return {
        "id": row["id"],
        "title": row["title"],
        "goal": row["goal"],
        "pattern_id": row["pattern_id"],
        "status": row["status"],
        "question_count": row["question_count"],
        "score_before": round(float(row["score_before"] or 0), 1),
        "score_after": round(float(row["score_after"] or 0), 1),
        "gain": round(float(row["score_after"] or 0) - float(row["score_before"] or 0), 1),
        "executed": bool(row["executed"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _session_detail(row: dict) -> dict:
    """把数据库行转换成历史详情结构。"""
    # ↓ 解析答案。
    answers = _parse_answers(row)
    # ↓ 解析解释。
    explanation = {}
    # ↓ 用 try 防止损坏的 JSON。
    try:
        # ↓ 解析。
        explanation = json.loads(row.get("explanation_json") or "{}")
    except Exception:
        # ↓ 失败留空。
        explanation = {}
    # ↓ 答案转列表，便于前端按顺序展示。
    answer_items = []
    # ↓ 逐条。
    for key, record in answers.items():
        # ↓ 追加。
        answer_items.append({
            "key": key,
            "option_id": (record or {}).get("option_id", ""),
            "label": (record or {}).get("label", {}),
            "value": (record or {}).get("value", {}),
            "skipped": bool((record or {}).get("skipped")),
            "custom": bool((record or {}).get("custom")),
        })
    # ↓ 返回。
    return {
        **_session_summary(row),
        "vague_prompt": row["vague_prompt"],
        "final_prompt": row["final_prompt"],
        "answers": answer_items,
        "explanation": explanation,
    }


# ============================================================
# 九、接口：澄清流程
# ============================================================

@bp.post("/start")
@login_required
def start():
    """开始一次教练会话：模糊需求 → 第一个澄清问题。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 模糊需求。
    prompt = str(data.get("prompt", "")).strip()
    # ↓ 界面语言。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 可选：用户从模式库带入的模式。
    pattern_id = str(data.get("pattern_id", "")).strip()
    # ↓ 空输入拒绝。
    if not prompt:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please describe what you need first."}), 400
    # ↓ 长度限制，防止超长文本拖慢评分与 diff。
    prompt = prompt[:4000]
    # ↓ 识别目标。
    goal = _detect_goal(prompt)
    # ↓ 计算初始质量。
    initial = score_prompt(prompt)
    # ↓ 选择模式（用于展示，真正组装时仍会重新选择）。
    pattern, match_kind = _select_pattern(goal, prompt, pattern_id)
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 写会话：只有用户显式从模式库带入时才把 pattern_id 作为“覆盖值”保存，
    #   否则留空，让组装阶段根据最终目标重新匹配，避免目标改变后模式不匹配。
    explicit_pattern = pattern.get("id", "") if _pattern_by_id(pattern_id) else ""
    # ↓ 写会话。
    session_id = db.execute(
        "INSERT INTO coach_sessions(user_id, title, vague_prompt, goal, pattern_id, answers_json, current_node, question_count, status, score_before, score_after, final_prompt, explanation_json, executed, created_at, updated_at) "
        "VALUES(?,?,?,?,?,'{}',?,0,'in_progress',?,0,'','{}',0,?,?)",
        (g.user["id"], _clip_text(prompt, 60), prompt, goal, explicit_pattern, _start_node(), initial["overall"], now,
         now),
    )
    # ↓ 取起始问题。
    node = _nodes_map().get(_start_node())
    # ↓ 数据异常时返回清晰错误。
    if not node:
        # ↓ 500。
        return jsonify({"ok": False, "error": "tree_missing", "message": "Clarification tree is unavailable."}), 500
    # ↓ 预估步数。
    estimate = _estimate_steps(_start_node())
    # ↓ 审计。
    db.write_audit("coach.start", "session=" + str(session_id) + " goal=" + goal)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "question": _question_payload(node, 1, estimate),
        "progress": {"step": 1, "estimate": estimate, "percent": 0, "answered": 0},
        "score": initial,
        "detected_goal": goal,
        "pattern": {"id": pattern.get("id"), "title": pattern.get("title", {}), "match": match_kind},
    })


@bp.post("/answer")
@login_required
def answer():
    """提交一个澄清答案，返回下一问或最终结果。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 会话 id。
    session_id = int(data.get("session_id", 0) or 0)
    # ↓ 问题 key。
    question_id = str(data.get("question_id", "")).strip()
    # ↓ 选项 id。
    option_id = str(data.get("option_id", "")).strip()
    # ↓ 自定义回答文本。
    text = str(data.get("text", "")).strip()[:500]
    # ↓ 界面语言。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 读取并校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 已完成的会话不能再回答。
    if row["status"] == "done":
        # ↓ 409。
        return jsonify({"ok": False, "error": "already_done", "message": "This session is already complete."}), 409
    # ↓ 问题必须与当前节点一致，避免客户端乱序提交。
    if question_id != row["current_node"]:
        # ↓ 409。
        return jsonify({"ok": False, "error": "out_of_order", "message": "This question is no longer active.",
                        "current": row["current_node"]}), 409
    # ↓ 当前节点。
    node = _nodes_map().get(question_id)
    # ↓ 节点不存在。
    if not node:
        # ↓ 500。
        return jsonify({"ok": False, "error": "tree_missing", "message": "Clarification tree is unavailable."}), 500
    # ↓ 读取已有答案。
    answers = _parse_answers(row)
    # ↓ 构造答案记录。
    if option_id == "custom":
        # ↓ 自定义回答必须有文本。
        if not text:
            # ↓ 400。
            return jsonify({"ok": False, "error": "empty", "message": "Please type an answer first."}), 400
        # ↓ 记录自定义答案。
        record = {
            "option_id": "custom",
            "label": {"en": text, "zh": text},
            "value": {"en": text, "zh": text},
            "skipped": False,
            "custom": True,
        }
    elif option_id == "skip":
        # ↓ 跳过：记录 skipped，组装时使用默认值。
        record = {"option_id": "skip", "label": {"en": "Skipped", "zh": "已跳过"}, "value": {}, "skipped": True,
                  "custom": False}
    else:
        # ↓ 普通选项必须存在。
        option = _find_option(node, option_id)
        # ↓ 无效选项。
        if not option:
            # ↓ 400。
            return jsonify({"ok": False, "error": "bad_option", "message": "Unknown option."}), 400
        # ↓ 记录选项的标签与值。
        record = {
            "option_id": option_id,
            "label": option.get("label", {}),
            "value": option.get("value", {}),
            "skipped": False,
            "custom": False,
        }
    # ↓ 写入答案。
    answers[question_id] = record
    # ↓ 计算下一问。
    next_id = _next_after(node, option_id)
    # ↓ 跳过已经回答过的问题（数据异常保护）。
    next_id = _skip_answered(next_id, answers)
    # ↓ 已回答数量。
    answered = int(row["question_count"] or 0) + 1
    # ↓ 达到最大步数时强制结束，保证流程一定终止。
    if answered >= _max_steps() and next_id != "__done__":
        # ↓ 强制结束。
        next_id = "__done__"
    # ↓ 当前时间。
    now = db.now_iso()
    # ↓ 如果结束：组装最终提示词并落库。
    if next_id == "__done__":
        # ↓ 组装结果。
        result = build_result(row["vague_prompt"], answers, row["pattern_id"], locale, row["goal"])
        # ↓ 更新会话为完成。
        db.execute(
            "UPDATE coach_sessions SET answers_json=?, current_node='__done__', question_count=?, status='done', score_after=?, final_prompt=?, explanation_json=?, updated_at=? WHERE id=?",
            (
                json.dumps(answers, ensure_ascii=False), answered, result["score_after"]["overall"],
                result["final_prompt"],
                json.dumps({"why": result["explanation"]["why"], "comparison": result["comparison"]},
                           ensure_ascii=False),
                now, session_id),
        )
        # ↓ 审计：记录本次完成的会话与问题数，便于管理端追踪。
        db.write_audit("coach.build", "session=" + str(session_id) + " questions=" + str(answered))
        # ↓ 返回最终结果。
        return jsonify({
            "ok": True,
            "done": True,
            "session_id": session_id,
            "result": result,
            "progress": {"step": answered, "estimate": answered, "percent": 100, "answered": answered},
        })
    # ↓ 未结束：保存答案与当前节点。
    db.execute(
        "UPDATE coach_sessions SET answers_json=?, current_node=?, question_count=?, updated_at=? WHERE id=?",
        (json.dumps(answers, ensure_ascii=False), next_id, answered, now, session_id),
    )
    # ↓ 取下一问。
    next_node = _nodes_map().get(next_id)
    # ↓ 节点不存在则直接返回错误（正常数据不会发生）。
    if not next_node:
        # ↓ 500。
        return jsonify({"ok": False, "error": "tree_missing", "message": "Next question is unavailable."}), 500
    # ↓ 预估剩余步数：已答数 + 从下一问开始的默认路径长度。
    estimate = answered + _estimate_steps(next_id)
    # ↓ 返回下一问。
    return jsonify({
        "ok": True,
        "done": False,
        "session_id": session_id,
        "question": _question_payload(next_node, answered + 1, estimate),
        "progress": {"step": answered + 1, "estimate": estimate,
                     "percent": min(95, int(round(answered * 100.0 / max(1, estimate)))), "answered": answered},
        "answer": record,
    })


# ============================================================
# 十、接口：评分、组装、执行
# ============================================================

@bp.post("/score")
@login_required
def score():
    """给任意提示词打分并返回可解释建议。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 提示词。
    prompt = str(data.get("prompt", "")).strip()
    # ↓ 空输入拒绝。
    if not prompt:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please provide a prompt to score."}), 400
    # ↓ 长度限制。
    prompt = prompt[:8000]
    # ↓ 计算评分。
    result = score_prompt(prompt)
    # ↓ 审计：记录分数与长度，不记录全文，避免日志膨胀。
    db.write_audit("coach.score", "chars=" + str(len(prompt)) + " overall=" + str(result["overall"]))
    # ↓ 返回。
    return jsonify({"ok": True, "score": result})


@bp.post("/build")
@login_required
def build():
    """根据已保存的答案重新组装最终提示词；允许提前结束。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 会话 id。
    session_id = int(data.get("session_id", 0) or 0)
    # ↓ 可选的模式覆盖。
    pattern_id = str(data.get("pattern_id", "")).strip()
    # ↓ 界面语言。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 读取答案。
    answers = _parse_answers(row)
    # ↓ 组装。
    result = build_result(row["vague_prompt"], answers, pattern_id or row["pattern_id"], locale, row["goal"])
    # ↓ 保存最终结果。
    db.execute(
        "UPDATE coach_sessions SET status='done', current_node='__done__', pattern_id=?, score_after=?, final_prompt=?, explanation_json=?, updated_at=? WHERE id=?",
        (result["pattern"].get("id", ""), result["score_after"]["overall"], result["final_prompt"],
         json.dumps({"why": result["explanation"]["why"], "comparison": result["comparison"]}, ensure_ascii=False),
         db.now_iso(), session_id),
    )
    # ↓ 审计。
    db.write_audit("coach.build", "session=" + str(session_id) + " pattern=" + str(result["pattern"].get("id")))
    # ↓ 返回。
    return jsonify({"ok": True, "result": result})


@bp.post("/execute")
@login_required
def execute():
    """在本地离线模型上执行最终提示词，返回检索证据与 n-gram 续写。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 提示词。
    prompt = str(data.get("prompt", "")).strip()
    # ↓ 可选会话 id。
    session_id = int(data.get("session_id", 0) or 0)
    # ↓ 如果请求没有带提示词但有会话，使用会话里的最终提示词。
    if not prompt and session_id:
        # ↓ 读取会话。
        row = _owned_session(session_id)
        # ↓ 存在则取最终提示词。
        if row:
            prompt = row["final_prompt"]
    # ↓ 仍然为空则拒绝。
    if not prompt:
        # ↓ 400。
        return jsonify({"ok": False, "error": "empty", "message": "Nothing to execute yet."}), 400
    # ↓ 长度限制：n-gram 与检索都不需要超长输入。
    prompt = prompt[:8000]
    # ↓ 开始计时。
    started = time.perf_counter()
    # ↓ 混合检索最相关的语料片段。
    hits = BRAIN.retrieve(prompt, k=3)
    # ↓ 证据列表：截断到 600 字，避免响应过大。
    evidence = [{"text": hit["text"][:600], "score": hit["score"]} for hit in hits]
    # ↓ 从证据中抽取一句要点，作为“有依据的摘要”。
    grounded = []
    # ↓ 遍历证据。
    for hit in evidence[:3]:
        # ↓ TextRank 摘要一句。
        sentences = BRAIN.summarize(hit["text"], sentences=1)
        # ↓ 有结果则加入。
        if sentences:
            grounded.append(sentences[0][:240])
    # ↓ 续写种子：优先使用“任务”段，找不到则用整条提示词。
    seed_match = re.search(r"(?s)##\s*(?:Task|任务)\s*\n(.{20,600})", prompt)
    # ↓ 种子文本。
    seed_text = seed_match.group(1) if seed_match else prompt
    # ↓ 只取最后 4 个字符作为种子：CharNGram.generate 会把种子原样返回，
    #   传入整段任务文本会导致“生成结果”里重复大段提示词。
    seed_tail = seed_text.strip()[-4:]
    # ↓ 字符 n-gram 续写 140 字，温度 0.75 兼顾连贯与多样。
    generated = BRAIN.generate(seed_tail, max_chars=140, temperature=0.75)
    # ↓ 结束计时。
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
    # ↓ 如果提供了会话且归属正确，标记已执行。
    if session_id:
        # ↓ 读取并校验。
        row = _owned_session(session_id)
        # ↓ 存在则更新。
        if row:
            # ↓ 标记 executed。
            db.execute("UPDATE coach_sessions SET executed=1, updated_at=? WHERE id=?", (db.now_iso(), session_id))
            # ↓ 审计。
            db.write_audit("coach.execute", "session=" + str(session_id) + " latency_ms=" + str(elapsed_ms))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "generated": generated,
        "grounded": grounded,
        "evidence": evidence,
        "latency_ms": elapsed_ms,
        "model": {
            "kind": "offline retrieval + character n-gram",
            "documents": len(BRAIN.corpus),
            "ngram_order": BRAIN.ngram.n,
            "vocabulary": int(NGRAM_STATS.get("vocabulary", 0) or 0),
            "perplexity_heldout": NGRAM_STATS.get("perplexity_heldout"),
        },
        "note": {
            "en": "Offline preview only: this app ships a TF-IDF/BM25 retrieval index plus a character 3-gram model, not a cloud LLM. The continuation is a style sample; the cited snippets are the real grounding.",
            "zh": "仅离线预览：本应用内置 TF-IDF/BM25 检索与字符 3-gram 模型，不是云端大模型。续写只是风格样例，真正有依据的是下方引用片段。",
        },
    })


# ============================================================
# 十一、接口：模式库、示例、历史、统计、模型、管理端
# ============================================================

@bp.get("/patterns")
@login_required
def list_patterns():
    """模式列表：支持关键词搜索与分类过滤。"""
    # ↓ 查询词。
    query = str(request.args.get("q", "")).strip()
    # ↓ 分类过滤。
    category = str(request.args.get("category", "")).strip()
    # ↓ 结果列表。
    items = []
    # ↓ 如果有查询词，先用 TF-IDF 计算相似度排序。
    scores = None
    # ↓ 有查询词且索引可用。
    if query and PATTERN_DOCS:
        # ↓ 计算相似度。
        scores = PATTERN_INDEX.similarity(query, PATTERN_DOCS)
    # ↓ 遍历模式。
    for index, pattern in enumerate(PATTERNS):
        # ↓ 分类过滤。
        if category and pattern.get("category") != category:
            continue
        # ↓ 关键词过滤：标题、摘要、标签、适用场景任一命中即可。
        if query:
            # ↓ 拼接可搜索文本。
            haystack = (json.dumps(pattern.get("title", {}), ensure_ascii=False) + " "
                        + json.dumps(pattern.get("summary", {}), ensure_ascii=False) + " "
                        + " ".join(pattern.get("tags", [])) + " "
                        + json.dumps(pattern.get("when", {}), ensure_ascii=False)).lower()
            # ↓ 检索相似度太低且子串不命中则跳过。
            similarity = float(scores[index]) if scores is not None and index < len(scores) else 0.0
            # ↓ 过滤条件。
            if query.lower() not in haystack and similarity < 0.02:
                continue
        # ↓ 加入结果。
        items.append({
            "id": pattern.get("id"),
            "goal": pattern.get("goal"),
            "category": pattern.get("category"),
            "category_label": pattern.get("category_label", {}),
            "title": pattern.get("title", {}),
            "summary": pattern.get("summary", {}),
            "tags": pattern.get("tags", []),
            "difficulty": pattern.get("difficulty", "beginner"),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/patterns/<pattern_id>")
@login_required
def pattern_detail(pattern_id: str):
    """返回单个模式的完整内容。"""
    # ↓ 查找。
    pattern = _pattern_by_id(pattern_id)
    # ↓ 不存在。
    if not pattern:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Pattern not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "pattern": pattern})


@bp.get("/examples")
@login_required
def list_examples():
    """返回八组模糊请求与改进版，并附上模型评分用于前后对比。"""
    # ↓ 语言参数。
    locale = "zh" if request.args.get("locale") == "zh" else "en"
    # ↓ 结果。
    items = []
    # ↓ 遍历示例。
    for item in EXAMPLES:
        # ↓ 取对应语言的文本。
        vague = (item.get("vague", {}) or {}).get(locale) or (item.get("vague", {}) or {}).get("en", "")
        # ↓ 改进版文本。
        improved = (item.get("improved", {}) or {}).get(locale) or (item.get("improved", {}) or {}).get("en", "")
        # ↓ 分别评分。
        before = score_prompt(vague)
        # ↓ 改进版评分。
        after = score_prompt(improved)
        # ↓ 加入结果。
        items.append({
            "id": item.get("id"),
            "goal": item.get("goal"),
            "title": item.get("title", {}),
            "vague": vague,
            "improved": improved,
            "note": item.get("note", {}),
            "score_before": before["overall"],
            "score_after": after["overall"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history")
@login_required
def history():
    """历史会话列表；管理员可加 all=1 查看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 搜索词。
    query = str(request.args.get("q", "")).strip()
    # ↓ 状态过滤。
    status = str(request.args.get("status", "")).strip()
    # ↓ 基础 SQL。
    sql = "SELECT * FROM coach_sessions WHERE 1=1"
    # ↓ 参数列表。
    params = []
    # ↓ 普通用户只看自己的。
    if not show_all:
        # ↓ 加用户条件。
        sql += " AND user_id = ?"
        # ↓ 参数。
        params.append(g.user["id"])
    # ↓ 搜索标题或原始需求。
    if query:
        # ↓ LIKE 参数化，避免注入。
        sql += " AND (title LIKE ? OR vague_prompt LIKE ?)"
        # ↓ 两侧通配符。
        params.extend(["%" + query + "%", "%" + query + "%"])
    # ↓ 状态过滤。
    if status in ("in_progress", "done"):
        # ↓ 加条件。
        sql += " AND status = ?"
        # ↓ 参数。
        params.append(status)
    # ↓ 按最新排序。
    sql += " ORDER BY id DESC LIMIT 100"
    # ↓ 查询。
    rows = db.query(sql, tuple(params))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_session_summary(row) for row in rows]})


@bp.get("/history/<int:session_id>")
@login_required
def history_detail(session_id: int):
    """历史详情：答案、最终提示词、评分与解释。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "session": _session_detail(row)})


@bp.delete("/history/<int:session_id>")
@login_required
def delete_history(session_id: int):
    """删除历史会话。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM coach_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("coach.delete", "session=" + str(session_id))
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """个人教练统计：完成数、平均提升、按目标/模式分布与最近趋势。"""
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM coach_sessions WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 完成数。
    done = \
        db.query("SELECT COUNT(*) AS c FROM coach_sessions WHERE user_id = ? AND status='done'", (g.user["id"],),
                 one=True)[
            "c"]
    # ↓ 进行中。
    pending = \
        db.query("SELECT COUNT(*) AS c FROM coach_sessions WHERE user_id = ? AND status='in_progress'", (g.user["id"],),
                 one=True)["c"]
    # ↓ 平均前后分数。
    averages = db.query(
        "SELECT AVG(score_before) AS b, AVG(score_after) AS a FROM coach_sessions WHERE user_id = ? AND status='done'",
        (g.user["id"],), one=True,
    )
    # ↓ 兼容空表：None 转 0。
    avg_before = round(float((averages or {}).get("b") or 0), 1)
    # ↓ 平均改进后分数。
    avg_after = round(float((averages or {}).get("a") or 0), 1)
    # ↓ 按目标统计。
    by_goal = db.query(
        "SELECT goal, COUNT(*) AS c, AVG(score_after - score_before) AS gain FROM coach_sessions WHERE user_id = ? GROUP BY goal ORDER BY c DESC",
        (g.user["id"],),
    )
    # ↓ 按模式统计。
    by_pattern = db.query(
        "SELECT pattern_id, COUNT(*) AS c FROM coach_sessions WHERE user_id = ? GROUP BY pattern_id ORDER BY c DESC",
        (g.user["id"],),
    )
    # ↓ 最近完成的会话，用于折线图。
    recent = db.query(
        "SELECT id, title, score_before, score_after, created_at FROM coach_sessions WHERE user_id = ? AND status='done' ORDER BY id DESC LIMIT 10",
        (g.user["id"],),
    )
    # ↓ 按时间正序返回，折线图左到右。
    recent = list(reversed(recent))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "done": done,
        "pending": pending,
        "avg_before": avg_before,
        "avg_after": avg_after,
        "avg_gain": round(avg_after - avg_before, 1),
        "by_goal": [{"goal": row["goal"], "count": row["c"], "gain": round(float(row["gain"] or 0), 1)} for row in
                    by_goal],
        "by_pattern": [{"pattern_id": row["pattern_id"], "count": row["c"]} for row in by_pattern],
        "recent": recent,
        "model": {
            "overall_r2": (QUALITY.get("metrics", {}).get("overall", {}) or {}).get("r2", 0),
            "band_accuracy": BAND_TREE.get("accuracy", 0),
            "features": len(FEATURE_NAMES),
        },
    })


def _tree_stats(node: dict) -> dict:
    """递归统计决策树的节点数与深度。"""
    # ↓ 空节点。
    if not node:
        return {"nodes": 0, "depth": 0}
    # ↓ 叶子。
    if node.get("leaf"):
        return {"nodes": 1, "depth": 1}
    # ↓ 左右子树。
    left = _tree_stats(node.get("left") or {})
    # ↓ 右。
    right = _tree_stats(node.get("right") or {})
    # ↓ 合并。
    return {"nodes": 1 + left["nodes"] + right["nodes"], "depth": 1 + max(left["depth"], right["depth"])}


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：Ridge 指标、决策树指标、n-gram 统计与特征权重。"""
    # ↓ overall 的系数。
    overall_model = (QUALITY.get("models", {}) or {}).get("overall", {}) or {}
    # ↓ 权重列表。
    coef = overall_model.get("coef", [])
    # ↓ 配对特征名。
    weights = [{"feature": name, "weight": round(float(coef[index]), 4)} for index, name in enumerate(FEATURE_NAMES) if
               index < len(coef)]
    # ↓ 按绝对值排序。
    weights.sort(key=lambda item: abs(item["weight"]), reverse=True)
    # ↓ 树统计。
    tree_stats = _tree_stats((BAND_TREE.get("tree") or {}))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "ridge": {
            "kind": QUALITY.get("kind", "ridge-regression"),
            "alpha": QUALITY.get("alpha", 0),
            "samples": QUALITY.get("samples", 0),
            "train_samples": QUALITY.get("train_samples", 0),
            "test_samples": QUALITY.get("test_samples", 0),
            "metrics": QUALITY.get("metrics", {}),
            "targets": QUALITY.get("targets", ["overall"] + SUBSCORE_NAMES),
        },
        "tree": {
            "kind": BAND_TREE.get("kind", "cart-classifier"),
            "accuracy": BAND_TREE.get("accuracy", 0),
            "train_accuracy": BAND_TREE.get("train_accuracy", 0),
            "labels": BAND_TREE.get("labels", []),
            "confusion_matrix": BAND_TREE.get("confusion_matrix", []),
            "nodes": tree_stats["nodes"],
            "depth": tree_stats["depth"],
            "samples": BAND_TREE.get("samples", 0),
        },
        "ngram": NGRAM_STATS,
        "features": FEATURE_NAMES,
        "weights": weights[:12],
        "example_check": QUALITY.get("example_check", {}),
        "notes": {
            "en": "Scores are learned from synthetic prompts labelled by a transparent rubric. The band tree is a fast, explainable approximation of the same rubric.",
            "zh": "分数由一套透明的评分规则生成的合成数据训练而来；等级树是对同一规则的快速、可解释近似。",
        },
    })


@bp.get("/tree")
@login_required
def tree_info():
    """返回澄清决策树结构，供 Method/About 页展示。"""
    # ↓ 节点列表。
    nodes = []
    # ↓ 遍历问题。
    for question in TREE_QUESTIONS or _fallback_tree()["questions"]:
        # ↓ 选项列表。
        options = [{
            "id": opt.get("id"),
            "label": opt.get("label", {}),
            "next": opt.get("next") or question.get("next") or "__done__",
        } for opt in question.get("options", [])]
        # ↓ 加入节点。
        nodes.append({
            "key": question.get("key"),
            "phase": question.get("phase", ""),
            "question": question.get("question", {}),
            "help": question.get("help", {}),
            "options": options,
            "next": question.get("next") or "__done__",
        })
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "start": _start_node(),
        "max_steps": _max_steps(),
        "nodes": nodes,
        "count": len(nodes),
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的教练使用情况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator only."}), 403
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM coach_sessions", one=True)["c"]
    # ↓ 完成数。
    done = db.query("SELECT COUNT(*) AS c FROM coach_sessions WHERE status='done'", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM coach_sessions", one=True)["c"]
    # ↓ 平均提升。
    averages = db.query(
        "SELECT AVG(score_before) AS b, AVG(score_after) AS a FROM coach_sessions WHERE status='done'",
        one=True,
    )
    # ↓ 按目标。
    by_goal = db.query("SELECT goal, COUNT(*) AS c FROM coach_sessions GROUP BY goal ORDER BY c DESC")
    # ↓ 按模式。
    by_pattern = db.query("SELECT pattern_id, COUNT(*) AS c FROM coach_sessions GROUP BY pattern_id ORDER BY c DESC")
    # ↓ 最近会话。
    recent = db.query(
        "SELECT s.id, s.title, s.goal, s.status, s.score_before, s.score_after, s.created_at, u.username "
        "FROM coach_sessions s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 20"
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "done": done,
        "active_users": users,
        "avg_before": round(float((averages or {}).get("b") or 0), 1),
        "avg_after": round(float((averages or {}).get("a") or 0), 1),
        "by_goal": by_goal,
        "by_pattern": by_pattern,
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
