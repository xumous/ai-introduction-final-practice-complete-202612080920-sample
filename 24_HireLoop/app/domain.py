# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件含大量中文注释，必须使用 UTF-8。
"""
domain.py —— HireLoop 的业务后端：简历解析、岗位匹配、技能差距、自适应技术面试与候选人对比。

整体流程：
1. 简历解析：用技能词表（中英别名）识别技能，用正则提取年限、学历与姓名，
   对上传的 PDF / DOCX 做尽力而为的文本抽取；
2. 岗位匹配：把简历文本与岗位描述（或 HR 粘贴的 JD）做 TF-IDF 余弦相似度，
   并计算技能覆盖率、年限、学历、技能广度、关键词命中、项目数共 8 维特征，
   输入 ml/train_hire.py 训练好的逻辑回归，输出匹配概率、可解释理由与技能差距；
3. 自适应面试：用 2PL IRT 模型描述每道题的区分度 a 与难度 b，
   决策树根据能力 / 上一题得分 / 进度 / 缺口选择难度档位，再按 Fisher 信息量选题；
   回答评分融合关键词覆盖与 TF-IDF + LSA 语义相似度，答完后用 EAP 更新能力估计；
4. 结束面试生成报告：总体分、等级、分主题表现、优势 / 短板、学习建议与录用建议；
5. 候选人列表、详情、删除、对比、统计、模型卡片与管理端总览。

所有接口位于 /api/domain/hire 下，除健康检查外都需要登录；普通用户只能访问自己的数据，
管理员可通过 all=1 查看全部；每次关键写操作都会写入审计日志。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入开销并避免循环引用。

import html  # ↑ DOCX 文本反转义（&amp; 等）。
import io  # ↑ 把上传文件的字节包装成内存流，供 zipfile 读取。
import json  # ↑ 读写种子数据、模型与数据库中的 JSON 字段。
import os  # ↑ 拼接上传目录路径、判断文件是否存在。
import re  # ↑ 简历解析与 PDF 文本抽取。
import zipfile  # ↑ DOCX 本质是 zip 包，需要读取 word/document.xml。
import zlib  # ↑ PDF 内容流通常是 FlateDecode 压缩，需要解压。

import numpy as np  # ↑ 向量点积、Sigmoid、能力网格计算。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径配置、数据访问层、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import ml, nlp  # ↑ 平台提供的逻辑回归、LSA 与分词 / TF-IDF 实现。

# ↓ 业务蓝图：前缀固定，避免与平台接口或其他项目冲突。
bp = Blueprint("hire", __name__, url_prefix="/api/domain/hire")


# ------------------------------ 基础工具 ------------------------------


def _load_json(path: str, default):
    """读取 JSON 文件；缺失或损坏时返回默认值，保证应用永远能启动。"""
    # ↓ try 包裹，文件不存在、权限不足、JSON 语法错误都不会让服务崩溃。
    try:
        # ↓ 以 UTF-8 读取，中文岗位描述与题库才能正确解析。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 返回解析后的对象。
            return json.load(fh)
    except Exception:
        # ↓ 任何异常都返回调用方给的默认值。
        return default


def _clip(value: float, low: float, high: float) -> float:
    """把数值夹在 [low, high] 区间内，避免异常输入产生越界概率。"""
    # ↓ max 保证不低于下界，min 保证不高于上界。
    return float(max(low, min(high, value)))


def _sigmoid(value: float) -> float:
    """数值稳定的 Sigmoid，把任意实数压到 (0, 1)。"""
    # ↓ 转浮点。
    value = float(value)
    # ↓ 正负分支避免 exp 溢出。
    if value >= 0:
        # ↓ 正数直接计算。
        return 1.0 / (1.0 + np.exp(-value))
    # ↓ 负数用等价变形。
    exp_value = float(np.exp(value))
    # ↓ 返回。
    return exp_value / (1.0 + exp_value)


def _logit(probability: float) -> float:
    """概率转对数几率；先裁剪到 (0.001, 0.999) 防止 log(0)。"""
    # ↓ 裁剪。
    p = _clip(probability, 0.001, 0.999)
    # ↓ log(p/(1-p))。
    return float(np.log(p / (1.0 - p)))


def _json_or(default, raw: str):
    """安全解析数据库中的 JSON 文本字段。"""
    # ↓ try 包裹，历史脏数据不应导致 500。
    try:
        # ↓ 解析并返回。
        return json.loads(raw or "")
    except Exception:
        # ↓ 失败时返回默认值。
        return default


# ------------------------------ 种子数据 ------------------------------

# ↓ 岗位、技能词表与学历等级；由 data_seed/job_profiles.json 提供。
PROFILES = _load_json(os.path.join(config.SEED_DIR, "job_profiles.json"),
                      {"roles": [], "skill_catalog": [], "education_levels": {}})
# ↓ 岗位列表。
ROLES = PROFILES.get("roles", []) or []
# ↓ 岗位 id → 岗位对象，便于按 id 查找。
ROLE_MAP = {role["id"]: role for role in ROLES}
# ↓ 技能词表（原始列表）。
SKILL_CATALOG = PROFILES.get("skill_catalog", []) or []
# ↓ 技能 id → 技能对象。
SKILL_MAP = {item["id"]: item for item in SKILL_CATALOG}
# ↓ 学历等级表。
EDU_LEVELS = PROFILES.get("education_levels", {}) or {}

# ↓ 题库 JSON。
QUESTION_BANK = _load_json(os.path.join(config.SEED_DIR, "question_bank.json"), {"questions": []})
# ↓ 题目列表。
QUESTIONS = QUESTION_BANK.get("questions", []) or []
# ↓ 题目 id → 题目对象。
QUESTION_MAP = {question["id"]: question for question in QUESTIONS}

# ↓ 示例简历。
RESUME_SEED = _load_json(os.path.join(config.SEED_DIR, "resumes.json"), {"resumes": []})
# ↓ 示例简历列表。
RESUME_SAMPLES = RESUME_SEED.get("resumes", []) or []

# ↓ 面试辅导语料（英文检索文本 + 中英双语展示文本）。
CORPUS_DOCS = _load_json(os.path.join(config.SEED_DIR, "corpus.json"), {"documents": []}).get("documents", []) or []

# ↓ 主题的中英双语标签：报告、差距分析与前端共用。
TOPIC_LABELS = {
    "python": {"en": "Python fundamentals", "zh": "Python 基础"},
    "backend": {"en": "Backend & APIs", "zh": "后端与接口"},
    "database": {"en": "Databases & SQL", "zh": "数据库与 SQL"},
    "devops": {"en": "Delivery & DevOps", "zh": "交付与运维"},
    "cs": {"en": "Computer science", "zh": "计算机基础"},
    "frontend": {"en": "Frontend engineering", "zh": "前端工程"},
    "data_ai": {"en": "Data & AI", "zh": "数据与 AI"},
}

# ↓ 匹配结论的中英双语标签。
VERDICT_LABELS = {
    "strong": {"en": "Strong match", "zh": "高度匹配"},
    "potential": {"en": "Potential match", "zh": "有潜力"},
    "weak": {"en": "Weak match", "zh": "匹配度不足"},
}

# ↓ 面试报告等级。
LEVEL_LABELS = {
    "strong_hire": {"en": "Strong hire", "zh": "强烈推荐录用"},
    "hire": {"en": "Hire", "zh": "推荐录用"},
    "maybe": {"en": "Borderline", "zh": "待定"},
    "no_hire": {"en": "Not yet", "zh": "暂不推荐"},
}


# ------------------------------ 模型加载 ------------------------------


def _restore_tfidf(payload: dict) -> nlp.TFIDF:
    """用保存的词表与 IDF 重建 TF-IDF 向量器，保证运行时与训练时完全一致。"""
    # ↓ 创建空向量器；min_df=1 不影响 transform，只影响 fit。
    vectoriser = nlp.TFIDF(min_df=1, max_features=2000)
    # ↓ 词表：JSON 的键是字符串，值转回整数下标。
    vectoriser.vocab = {str(token): int(index) for token, index in (payload.get("vocab") or {}).items()}
    # ↓ IDF 列表。
    idf = payload.get("idf") or []
    # ↓ 长度一致才使用，否则退化为全 1，避免维度错位导致崩溃。
    if len(idf) == len(vectoriser.vocab) and vectoriser.vocab:
        # ↓ 转 NumPy 数组。
        vectoriser.idf = np.asarray(idf, dtype=np.float64)
    else:
        # ↓ 兜底：所有词权重相同。
        vectoriser.idf = np.ones(len(vectoriser.vocab), dtype=np.float64)
    # ↓ 返回。
    return vectoriser


def _fallback_tfidf():
    """模型缺失时的降级方案：只用三份岗位描述训练 TF-IDF。"""
    # ↓ 岗位描述列表；若岗位为空则用一句占位文本，保证不崩溃。
    docs = [role["description_en"] for role in ROLES] or ["python backend frontend data analysis"]
    # ↓ 训练向量器。
    vectoriser = nlp.TFIDF(min_df=1, max_features=1500).fit(docs)
    # ↓ 计算每个岗位的单位向量。
    vectors = {}
    # ↓ 逐个岗位。
    for index, role in enumerate(ROLES):
        # ↓ 只对真实岗位计算；占位场景没有岗位。
        vectors[role["id"]] = vectoriser.transform([docs[index]])[0]
    # ↓ 返回向量器与向量。
    return vectoriser, vectors


# ↓ 匹配模型：由 ml/train_hire.py 训练生成。
FIT_MODEL = _load_json(os.path.join(config.MODEL_DIR, "fit_model.json"), {})
# ↓ 有模型就恢复 TF-IDF，否则使用降级向量器。
if FIT_MODEL.get("tfidf"):
    # ↓ 恢复。
    RUNTIME_TFIDF = _restore_tfidf(FIT_MODEL["tfidf"])
    # ↓ 恢复岗位向量；缺失时重新计算。
    ROLE_VECTORS = {rid: np.asarray(vec, dtype=np.float64) for rid, vec in
                    (FIT_MODEL.get("role_vectors") or {}).items()}
    # ↓ 如果岗位向量为空，用岗位描述现算。
    if not ROLE_VECTORS:
        # ↓ 现算。
        ROLE_VECTORS = {role["id"]: RUNTIME_TFIDF.transform([role["description_en"]])[0] for role in ROLES}
else:
    # ↓ 降级。
    RUNTIME_TFIDF, ROLE_VECTORS = _fallback_tfidf()
    # ↓ 标记模型缺失，供 /model 接口说明。
    FIT_MODEL = {}

# ↓ 标准化参数。
FIT_MEAN = np.asarray(FIT_MODEL.get("standardize", {}).get("mean") or [0.0] * 8, dtype=np.float64)
# ↓ 标准差。
FIT_STD = np.asarray(FIT_MODEL.get("standardize", {}).get("std") or [1.0] * 8, dtype=np.float64)
# ↓ 权重：形状 (8, 2)。
FIT_COEF = np.asarray(FIT_MODEL.get("coef") or [[0.0, 0.0]] * 8, dtype=np.float64)
# ↓ 偏置：长度 2。
FIT_INTERCEPT = np.asarray(FIT_MODEL.get("intercept") or [0.0, 0.0], dtype=np.float64)
# ↓ 是否具备可用的逻辑回归权重（行数必须等于特征数）。
FIT_READY = bool(FIT_MODEL) and FIT_COEF.shape[0] == 8 and FIT_COEF.shape[1] == 2

# ↓ IRT 模型：题目校准参数 + 能力网格。
IRT_MODEL = _load_json(os.path.join(config.MODEL_DIR, "irt_model.json"), {})
# ↓ 校准后的题目参数 id → {a,b,difficulty,topic}。
ITEM_PARAMS = IRT_MODEL.get("items", {}) or {}
# ↓ 能力网格：模型缺失时使用默认 -3..3 步长 0.1。
ABILITY_GRID = np.asarray(IRT_MODEL.get("grid") or np.linspace(-3, 3, 61), dtype=np.float64)
# ↓ 先验标准差。
PRIOR_SD = float(IRT_MODEL.get("prior_sd", 1.0) or 1.0)

# ↓ 难度路由决策树。
ROUTE_MODEL = _load_json(os.path.join(config.MODEL_DIR, "route_tree.json"), {})
# ↓ 树结构。
ROUTE_TREE = ROUTE_MODEL.get("tree") or {}

# ↓ 答案语义匹配：用全部参考答案训练 TF-IDF 与 LSA。
ANSWER_DOCS = [(question.get("reference_en", "") + " " + question.get("reference_zh", "")).strip() for question in
               QUESTIONS] or ["no reference"]
# ↓ 参考答案的 TF-IDF 向量器。
ANSWER_TFIDF = nlp.TFIDF(min_df=1, max_features=2500).fit(ANSWER_DOCS)
# ↓ 参考答案矩阵。
ANSWER_MATRIX = ANSWER_TFIDF.transform(ANSWER_DOCS)
# ↓ LSA 主题数：参考答案只有 36 条，取 12 个主题足够，且不会超过秩。
ANSWER_LSA = ml.LSA(n_components=min(12, max(2, len(ANSWER_DOCS) - 1))).fit(ANSWER_MATRIX)
# ↓ 参考答案的 LSA 语义向量。
ANSWER_LSA_MATRIX = ANSWER_LSA.transform(ANSWER_MATRIX)
# ↓ 题目 id → 参考答案下标。
ANSWER_INDEX = {question["id"]: index for index, question in enumerate(QUESTIONS)}

# ↓ 离线检索模型：用于给薄弱主题找一条辅导语料（RAG 式证据）。
BRAIN = llm.get_engine("hire_loop", ["corpus.json"])


# ------------------------------ 简历解析 ------------------------------


def _normalise(text: str) -> str:
    """统一小写、把全角空格与不间断空格换成普通空格，方便别名匹配。"""
    # ↓ 空值兜底。
    text = text or ""
    # ↓ 替换特殊空格。
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    # ↓ 转小写并压缩连续空白，减少匹配干扰。
    return re.sub(r"\s+", " ", text.lower()).strip()


def _alias_hit(text_low: str, alias: str) -> bool:
    """判断别名是否出现在文本中：英文按词边界，中文按子串。"""
    # ↓ 别名小写去空格。
    alias_low = (alias or "").lower().strip()
    # ↓ 空别名直接返回 False，避免空串匹配一切。
    if not alias_low:
        # ↓ 不命中。
        return False
    # ↓ 含中文字符时按子串匹配（中文没有空格分词）。
    if re.search(r"[\u4e00-\u9fa5]", alias_low):
        # ↓ 子串命中即可。
        return alias_low in text_low
    # ↓ 英文别名前面不能紧跟字母或数字，后面也不能紧跟字母或数字。
    pattern = r"(?<![a-z0-9])" + re.escape(alias_low) + r"(?![a-z0-9])"
    # ↓ 用 search 判断是否存在。
    return re.search(pattern, text_low) is not None


# ↓ 否定表达：简历里“没有做过 / 没有经验 / 不会”不能算掌握该技能。
NEGATION_PATTERNS = re.compile(
    r"(?:no experience|no professional experience|have not|has not|haven't|hasn't|"
    r"not worked|never|without|no hands-on|no production|未|没有|缺乏|不具备|尚未|不会)"
)
# ↓ 未来 / 学习计划： “想学 / 正在学 / 计划学”说明当前还不具备该技能。
FUTURE_PATTERNS = re.compile(
    r"(?:would like to learn|want to learn|hope to learn|plan to learn|planning to learn|"
    r"currently learning|learning .{0,20} on the job|start learning|计划学习|正在学习|希望学习|准备学习|想学)"
)


def _clause_window(text_low: str, position: int) -> str:
    """截取技能出现前的同一子句上下文，避免跨句误判否定。

    例如 “No experience with Docker. Python, Flask …” 中，Python 属于新句子，
    不能因为上一句出现 no experience 就被当成“不会 Python”。
    """
    # ↓ 最多回看 45 个字符，兼顾上下文长度与误伤范围。
    window = text_low[max(0, position - 45): position]
    # ↓ 按句号、分号、换行切分，只保留最后一个子句。
    return re.split(r"[.;。；\n]", window)[-1]


def _mention_position(text_low: str, alias: str) -> int:
    """返回别名的第一个“肯定且已掌握”的出现位置；没有则返回 -1。

    为什么要看上下文：真实简历经常写“没有使用过 Docker”“想学习 Vue”，
    如果只看关键词，就会把这些负面或未来表述误判为已掌握技能。
    """
    # ↓ 别名小写。
    alias_low = (alias or "").lower().strip()
    # ↓ 空别名。
    if not alias_low:
        # ↓ 没有位置。
        return -1
    # ↓ 中文按 find 循环查找。
    if re.search(r"[\u4e00-\u9fa5]", alias_low):
        # ↓ 起始搜索位置。
        start = 0
        # ↓ 循环找所有出现。
        while True:
            # ↓ 查找。
            position = text_low.find(alias_low, start)
            # ↓ 没有了就结束。
            if position < 0:
                # ↓ 未找到肯定表述。
                return -1
            # ↓ 同一子句的上下文。
            window = _clause_window(text_low, position)
            # ↓ 既非否定也非未来计划才算掌握。
            if not NEGATION_PATTERNS.search(window) and not FUTURE_PATTERNS.search(window):
                # ↓ 返回位置。
                return position
            # ↓ 继续找下一个。
            start = position + len(alias_low)
    # ↓ 英文按词边界逐个匹配。
    pattern = re.compile(r"(?<![a-z0-9])" + re.escape(alias_low) + r"(?![a-z0-9])")
    # ↓ 遍历所有匹配。
    for match in pattern.finditer(text_low):
        # ↓ 同一子句的上下文。
        window = _clause_window(text_low, match.start())
        # ↓ 非否定、非未来才接受。
        if not NEGATION_PATTERNS.search(window) and not FUTURE_PATTERNS.search(window):
            # ↓ 返回位置。
            return match.start()
    # ↓ 全部被否定或属于未来计划。
    return -1


def _positive_mention(text_low: str, alias: str) -> bool:
    """判断文本中是否存在一次肯定且非未来计划的技能提及。"""
    # ↓ 复用位置函数。
    return _mention_position(text_low, alias) >= 0


def _detect_skills(text: str) -> list[dict]:
    """按技能词表扫描文本，返回命中的技能（含证据片段）。"""
    # ↓ 统一小写。
    low = _normalise(text)
    # ↓ 结果。
    found = []
    # ↓ 逐条技能词表。
    for skill in SKILL_CATALOG:
        # ↓ 记录命中的别名与位置。
        hit_alias = ""
        # ↓ 证据位置。
        position = -1
        # ↓ 逐个别名尝试。
        for alias in skill.get("aliases", []):
            # ↓ 找到第一个肯定提及的位置。
            candidate = _mention_position(low, alias)
            # ↓ 找到了就记录并停止。
            if candidate >= 0:
                # ↓ 记录别名。
                hit_alias = alias
                # ↓ 记录位置。
                position = candidate
                # ↓ 一个别名足够。
                break
        # ↓ 没命中则跳过。
        if position < 0:
            # ↓ 继续下一个技能。
            continue
        # ↓ 截取技能名前后 70 个字符作为证据，便于 HR 核对。
        start = max(0, position - 70)
        # ↓ 结束位置。
        end = min(len(low), position + len(hit_alias) + 70)
        # ↓ 证据片段去掉首尾空白。
        snippet = low[start:end].strip()
        # ↓ 追加技能对象。
        found.append({
            "id": skill["id"],
            "en": skill.get("en", skill["id"]),
            "zh": skill.get("zh", skill.get("en", skill["id"])),
            "category": skill.get("category", "other"),
            "topic": skill.get("topic", "cs"),
            "alias": hit_alias,
            "snippet": snippet,
        })
    # ↓ 返回。
    return found


def _extract_years(text: str) -> float:
    """从简历文本中估计工作年限：显式年限、日期区间、since 年份三者取最大值。"""
    # ↓ 小写文本。
    low = _normalise(text)
    # ↓ 候选值列表。
    candidates = []
    # ↓ 英文显式年限，例如 "5 years of experience" / "3+ yrs experience"。
    for match in re.finditer(
            r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:professional\s+|relevant\s+|hands-on\s+)?(?:experience|exp)",
            low):
        # ↓ 加入候选。
        candidates.append(float(match.group(1)))
    # ↓ 中文显式年限，例如 "6 年 Python 后端开发经验"。
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*年(?:以上)?(?:的)?(?:工作|开发|相关|从业)?经验", low):
        # ↓ 加入候选。
        candidates.append(float(match.group(1)))
    # ↓ 日期区间：逐行扫描，跳过教育经历行，避免把“2015-2019 本科”算成工作年限。
    for line in (text or "").splitlines():
        # ↓ 小写行文本。
        line_low = _normalise(line)
        # ↓ 含学历关键词的行属于教育经历，不计入工作年限。
        if re.search(r"bachelor|master|phd|ph\.d|degree|university|college|本科|硕士|博士|大学|学院|大专|高中",
                     line_low):
            # ↓ 跳过该行。
            continue
        # ↓ 在该行中找日期区间。
        for match in re.finditer(
                r"(19\d{2}|20\d{2})\s*(?:-|–|—|~|to|至|到)\s*(19\d{2}|20\d{2}|present|now|current|至今)", line_low):
            # ↓ 起始年份。
            start = int(match.group(1))
            # ↓ 结束年份可能是文本。
            end_text = match.group(2)
            # ↓ "present/now/current/至今" 用当前年份（2026 作为课程演示年份固定值，避免测试随系统时间漂移）。
            if end_text in ("present", "now", "current", "至今"):
                # ↓ 当前年份。
                end = 2026
            else:
                # ↓ 转整数。
                end = int(end_text)
            # ↓ 只接受合理区间，避免把 "2020 - 2019" 等笔误算进来。
            if 1 <= end - start <= 8:
                # ↓ 加入候选。
                candidates.append(float(end - start))
    # ↓ since 2019：按到 2026 计算。
    for match in re.finditer(r"since\s+(19\d{2}|20\d{2})", low):
        # ↓ 年份。
        start = int(match.group(1))
        # ↓ 合理才计入。
        if 1990 <= start <= 2026:
            # ↓ 加入候选。
            candidates.append(float(2026 - start))
    # ↓ 没有候选返回 0。
    if not candidates:
        # ↓ 0 年经验。
        return 0.0
    # ↓ 取最大值并截断到 15 年，防止明显异常。
    return round(min(15.0, max(candidates)), 1)


def _extract_education(text: str) -> dict:
    """识别最高学历，返回等级键、双语标签、得分与证据。"""
    # ↓ 小写文本。
    low = _normalise(text)
    # ↓ 从高到低检查，先命中者优先（博士 > 硕士 > 本科 > 大专 > 高中）。
    order = ["phd", "master", "bachelor", "associate", "high_school"]
    # ↓ 每种学历的英文与中文关键词。
    keywords = {
        "phd": ["phd", "ph.d", "doctorate", "doctoral", "博士"],
        "master": ["master", "m.sc", "msc", "mba", "硕士", "研究生"],
        "bachelor": ["bachelor", "b.sc", "bsc", "本科", "学士"],
        "associate": ["associate degree", "associate of", "大专", "专科"],
        "high_school": ["high school", "diploma", "高中", "中专"],
    }
    # ↓ 逐个等级。
    for key in order:
        # ↓ 逐个关键词。
        for keyword in keywords[key]:
            # ↓ 命中判断。
            if _alias_hit(low, keyword):
                # ↓ 取等级配置。
                config_item = EDU_LEVELS.get(key, {"en": key, "zh": key, "score": 0.5})
                # ↓ 找证据位置。
                position = low.find(keyword.lower())
                # ↓ 截取证据。
                snippet = low[max(0, position - 50): position + len(keyword) + 50].strip() if position >= 0 else ""
                # ↓ 返回。
                return {
                    "key": key,
                    "en": config_item.get("en", key),
                    "zh": config_item.get("zh", key),
                    "score": float(config_item.get("score", 0.5)),
                    "snippet": snippet,
                    "matched": keyword,
                }
    # ↓ 没识别到学历：返回“未说明”，得分 0.35 作为保守先验。
    return {"key": "unknown", "en": "Not stated", "zh": "未说明", "score": 0.35, "snippet": "", "matched": ""}


def _guess_name(text: str) -> str:
    """从简历首行猜姓名；猜不到时返回空串，由前端或 HR 填写。"""
    # ↓ 逐行扫描前 6 行。
    for line in (text or "").splitlines()[:6]:
        # ↓ 去掉首尾空白与常见符号。
        candidate = line.strip().strip("#*- ").strip()
        # ↓ 太短或太长都不像姓名。
        if not (2 <= len(candidate) <= 40):
            # ↓ 继续下一行。
            continue
        # ↓ 含邮箱、电话、链接的行不是姓名。
        if "@" in candidate or re.search(r"https?:|www\.|\d{5,}", candidate, re.IGNORECASE):
            # ↓ 跳过。
            continue
        # ↓ 含简历/个人简介等标题词时跳过。
        if re.search(r"resume|curriculum|个人简历|简历|求职", candidate, re.IGNORECASE):
            # ↓ 跳过。
            continue
        # ↓ 全大写的英文名转为首字母大写，避免界面出现刺眼的 “ALICE CHEN”。
        if candidate.isupper() and re.fullmatch(r"[A-Za-z .'-]+", candidate):
            # ↓ 按空格逐词首字母大写。
            candidate = " ".join(word.capitalize() for word in candidate.split())
        # ↓ 返回候选姓名。
        return candidate
    # ↓ 没找到返回空串。
    return ""


def parse_resume_text(text: str) -> dict:
    """解析简历文本，提取技能、年限、学历、姓名与证据。"""
    # ↓ 原文长度。
    raw_length = len(text or "")
    # ↓ 识别技能。
    skills = _detect_skills(text)
    # ↓ 技能 id 列表。
    skill_ids = [item["id"] for item in skills]
    # ↓ 工作年限。
    years = _extract_years(text)
    # ↓ 学历。
    education = _extract_education(text)
    # ↓ 姓名。
    name = _guess_name(text)
    # ↓ 警告：告诉 HR 解析在哪些方面不确定。
    warnings = []
    # ↓ 没识别到技能。
    if not skills:
        # ↓ 追加英文 + 中文警告。
        warnings.append({"en": "No known skill was detected. Try adding a skills section.",
                         "zh": "没有识别到技能，建议补充技能列表。"})
    # ↓ 没识别到年限。
    if years <= 0:
        # ↓ 警告。
        warnings.append(
            {"en": "Work experience length is unclear; counted as 0 years.", "zh": "未能识别工作年限，暂按 0 年计算。"})
    # ↓ 没识别到学历。
    if education["key"] == "unknown":
        # ↓ 警告。
        warnings.append({"en": "Education level is not stated.", "zh": "简历未说明学历。"})
    # ↓ 返回解析结果（不包含全文，全文单独存储，避免重复占空间）。
    return {
        "name": name,
        "skill_ids": skill_ids,
        "skills": skills,
        "years": years,
        "education": education,
        "chars": raw_length,
        "warnings": warnings,
    }


def _pdf_text(raw: bytes) -> str:
    """尽力从 PDF 中抽取文本：解压 FlateDecode 流，再收集 Tj/TJ 里的字符串。

    说明：这是一个不依赖第三方库的轻量解析器，对“文字型 PDF”通常有效，
    对扫描件（只有图片）无能为力；此时会退回提示用户粘贴文本，而不是假装解析成功。
    """
    # ↓ 收集文本片段。
    pieces = []
    # ↓ 找出所有 stream ... endstream 内容。
    for chunk in re.findall(rb"stream\r?\n(.*?)endstream", raw, re.S):
        # ↓ 默认使用原始字节。
        data = chunk
        # ↓ 尝试 zlib 解压（PDF 常见 FlateDecode）。
        try:
            # ↓ 解压。
            data = zlib.decompress(chunk)
        except Exception:
            # ↓ 解压失败说明不是压缩流，直接用原字节。
            data = chunk
        # ↓ 用 latin-1 解码，保留所有字节（PDF 字符串多为单字节编码）。
        text = data.decode("latin-1", "ignore")
        # ↓ 收集括号字符串（PDF 文本对象中 (Hello) Tj 的形式）。
        for match in re.finditer(r"\((?:\\.|[^\\()])*\)", text):
            # ↓ 去掉外层括号。
            piece = match.group(0)[1:-1]
            # ↓ 处理常见转义。
            piece = piece.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            # ↓ 非空才保留。
            if piece.strip():
                # ↓ 追加。
                pieces.append(piece)
    # ↓ 拼接。
    joined = " ".join(pieces)
    # ↓ 如果可读文本太少，退回到“提取连续可打印字符”的兜底策略。
    if len(joined.strip()) < 40:
        # ↓ 只保留 6 个以上连续可打印字符。
        joined = " ".join(re.findall(r"[ -~]{6,}", raw.decode("latin-1", "ignore")))
    # ↓ 返回。
    return joined


def _docx_text(raw: bytes) -> str:
    """从 DOCX 抽取正文：读取 word/document.xml，把段落转成换行后去标签。"""
    # ↓ 用内存流打开 zip。
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        # ↓ 读取正文 XML；文件损坏时抛异常由调用方处理。
        xml = archive.read("word/document.xml").decode("utf-8", "ignore")
    # ↓ 段落结束标签转成换行，避免所有文字黏在一起。
    xml = re.sub(r"</w:p>", "\n", xml)
    # ↓ 制表符转空格。
    xml = xml.replace("</w:tab>", " ")
    # ↓ 去掉所有标签。
    text = re.sub(r"<[^>]+>", "", xml)
    # ↓ 反转义 HTML 实体。
    return html.unescape(text)


def extract_document_text(stored_name: str) -> str:
    """读取上传目录中的文件并抽取文本，供 parse / score 接口使用。"""
    # ↓ 只接受纯文件名，拒绝任何目录分隔符，防止路径穿越。
    safe_name = os.path.basename((stored_name or "").strip())
    # ↓ 空名字直接返回空串。
    if not safe_name:
        # ↓ 没有文件。
        return ""
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, safe_name)
    # ↓ 必须存在且是文件。
    if not os.path.isfile(path):
        # ↓ 返回空串，由路由给出 404。
        return ""
    # ↓ 读取二进制。
    with open(path, "rb") as fh:
        # ↓ 一次读入内存；上传接口已限制 20MB。
        raw = fh.read()
    # ↓ 扩展名。
    ext = os.path.splitext(safe_name)[1].lower()
    # ↓ PDF 分支。
    if ext == ".pdf":
        # ↓ 调用 PDF 抽取。
        return _pdf_text(raw)
    # ↓ DOCX 分支。
    if ext == ".docx":
        # ↓ 调用 DOCX 抽取。
        return _docx_text(raw)
    # ↓ 文本分支：优先 UTF-8，失败再试 GBK（中文 Windows 常见编码）。
    try:
        # ↓ UTF-8 解码。
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # ↓ 退回 GBK，并忽略无法解码的字节。
        return raw.decode("gbk", "ignore")


# ------------------------------ 匹配打分 ------------------------------


def _skill_payload(skill_id: str) -> dict:
    """把技能 id 转成前端需要的双语对象。"""
    # ↓ 查词表。
    skill = SKILL_MAP.get(skill_id)
    # ↓ 词表里没有时用 id 兜底，保证接口不出现 null。
    if not skill:
        # ↓ 兜底对象。
        return {"id": skill_id, "en": skill_id, "zh": skill_id, "category": "other", "topic": "cs"}
    # ↓ 返回精简字段。
    return {
        "id": skill["id"],
        "en": skill.get("en", skill_id),
        "zh": skill.get("zh", skill.get("en", skill_id)),
        "category": skill.get("category", "other"),
        "topic": skill.get("topic", "cs"),
    }


def role_payload(role: dict) -> dict:
    """把岗位对象转成前端结构：技能带标签，主题带权重与双语名称。"""
    # ↓ 必备技能。
    required = [_skill_payload(skill_id) for skill_id in role.get("required_skills", [])]
    # ↓ 加分技能。
    preferred = [_skill_payload(skill_id) for skill_id in role.get("preferred_skills", [])]
    # ↓ 主题权重列表。
    topics = [{
        "id": topic,
        "weight": round(float(weight), 2),
        "label": TOPIC_LABELS.get(topic, {"en": topic, "zh": topic}),
    } for topic, weight in (role.get("topics") or {}).items()]
    # ↓ 学历要求标签。
    education = EDU_LEVELS.get(role.get("education", "bachelor"),
                               {"en": role.get("education", ""), "zh": role.get("education", "")})
    # ↓ 返回。
    return {
        "id": role.get("id", ""),
        "title_en": role.get("title_en", ""),
        "title_zh": role.get("title_zh", ""),
        "summary_en": role.get("summary_en", ""),
        "summary_zh": role.get("summary_zh", ""),
        "description_en": role.get("description_en", ""),
        "description_zh": role.get("description_zh", ""),
        "required_skills": required,
        "preferred_skills": preferred,
        "min_years": float(role.get("min_years", 0)),
        "education": {"key": role.get("education", ""), "en": education.get("en", ""), "zh": education.get("zh", "")},
        "topics": topics,
        "keywords_en": role.get("keywords_en", []),
    }


def _project_count(text: str) -> int:
    """粗略统计项目数量：统计以 - / • / * 开头的条目行，最多 8 条。"""
    # ↓ 计数。
    count = 0
    # ↓ 逐行。
    for line in (text or "").splitlines():
        # ↓ 去掉空白后判断是否是项目符号。
        if re.match(r"^\s*[-•*]\s+\S", line):
            # ↓ 累加。
            count += 1
    # ↓ 截断，避免简历堆砌几十条影响特征尺度。
    return min(8, count)


def _merged_requirements(role: dict, jd_text: str) -> tuple[list[str], list[str]]:
    """合并岗位默认要求与 HR 粘贴的 JD 中识别出的技能。"""
    # ↓ 必备技能：岗位默认值。
    required = list(role.get("required_skills", []))
    # ↓ 如果 HR 提供了足够长的 JD，就把 JD 中的技能也视为必备（JD 是本次招聘的真实要求）。
    if len((jd_text or "").strip()) >= 40:
        # ↓ 识别 JD 中的技能。
        for skill in _detect_skills(jd_text):
            # ↓ 不在必备列表就加入。
            if skill["id"] not in required:
                # ↓ 追加。
                required.append(skill["id"])
    # ↓ 加分技能：岗位默认值，并去掉已经属于必备的。
    preferred = [skill_id for skill_id in role.get("preferred_skills", []) if skill_id not in required]
    # ↓ 返回。
    return required, preferred


def feature_vector(text: str, parsed: dict, role: dict, jd_text: str, required: list[str], preferred: list[str]) -> \
        list[float]:
    """计算 8 维匹配特征；顺序与 ml/train_hire.py 的 FEATURE_NAMES 完全一致。"""
    # ↓ 简历的 TF-IDF 单位向量。
    resume_vec = RUNTIME_TFIDF.transform([text])[0]
    # ↓ 相似度目标：HR 给了 JD 就用 JD，否则用岗位描述。
    target_text = jd_text.strip() if len((jd_text or "").strip()) >= 40 else role.get("description_en", "")
    # ↓ 目标向量。
    target_vec = RUNTIME_TFIDF.transform([target_text])[0]
    # ↓ 余弦相似度（两边都已 L2 归一化，点积即余弦）。
    similarity = float(np.dot(resume_vec, target_vec))
    # ↓ 技能集合。
    skill_ids = set(parsed.get("skill_ids", []))
    # ↓ 必备技能覆盖率。
    required_coverage = len(skill_ids & set(required)) / max(1, len(required))
    # ↓ 加分技能覆盖率。
    preferred_coverage = len(skill_ids & set(preferred)) / max(1, len(preferred))
    # ↓ 年限归一化。
    years_normalised = min(1.0, float(parsed.get("years", 0)) / 5.0)
    # ↓ 学历得分。
    education_score = float(parsed.get("education", {}).get("score", 0.35))
    # ↓ 技能广度。
    skill_breadth = min(1.0, len(skill_ids) / 12.0)
    # ↓ 岗位关键词命中数量：只统计肯定提及，忽略“没有经验 / 想学习”等表述。
    low = _normalise(text)
    keyword_hits = sum(1 for keyword in role.get("keywords_en", []) if _positive_mention(low, keyword))
    # ↓ 关键词命中比例。
    keyword_hit_ratio = keyword_hits / max(1, len(role.get("keywords_en", [])))
    # ↓ 项目数量归一化。
    project_norm = min(1.0, _project_count(text) / 3.0)
    # ↓ 返回固定顺序。
    return [similarity, required_coverage, preferred_coverage, years_normalised, education_score, skill_breadth,
            keyword_hit_ratio, project_norm]


def _predict_fit(features: list[float]) -> tuple[float, list[float]]:
    """用逻辑回归预测“推进面试”的概率，并返回每个特征的 log-odds 贡献。"""
    # ↓ 转数组。
    x = np.asarray(features, dtype=np.float64)
    # ↓ 模型可用时走训练好的权重。
    if FIT_READY:
        # ↓ 标准化，必须与训练时用同一组均值与标准差。
        x_std = (x - FIT_MEAN) / np.where(FIT_STD < 1e-9, 1.0, FIT_STD)
        # ↓ 两个类别的线性得分。
        logits = x_std @ FIT_COEF + FIT_INTERCEPT
        # ↓ 用 logit 差算类别 1 的概率，避免 softmax 的数值问题。
        probability = _sigmoid(float(logits[1] - logits[0]))
        # ↓ 每个特征对类别 1 的贡献。
        contributions = (x_std * FIT_COEF[:, 1]).tolist()
        # ↓ 返回概率与贡献。
        return probability, contributions
    # ↓ 模型缺失时的规则降级：手工权重，保证核心功能可用。
    weights = [0.55, 0.30, 0.20, 0.10, 0.08, 0.05, 0.10, 0.06]
    # ↓ 线性组合并平移，使典型候选人落在 0.5 附近。
    score = float(np.dot(np.asarray(weights), x)) - 0.15
    # ↓ 过 Sigmoid。
    probability = _sigmoid(score)
    # ↓ 贡献用权重近似。
    contributions = (np.asarray(weights) * x).tolist()
    # ↓ 返回。
    return probability, contributions


def _reason_text(index: int, value: float, parsed: dict, role: dict, required: list[str], preferred: list[str],
                 keyword_hits: int) -> dict:
    """把某个特征翻译成一句可读的中英文理由。"""
    # ↓ 技能集合。
    skill_ids = set(parsed.get("skill_ids", []))
    # ↓ 逐特征生成。
    if index == 0:
        # ↓ 文本相似度。
        return {"en": "Resume text similarity to the job description is " + str(round(value * 100)) + "%.",
                "zh": "简历文本与岗位描述的相似度为 " + str(round(value * 100)) + "%。"}
    # ↓ 必备技能覆盖。
    if index == 1:
        # ↓ 命中数量。
        hits = len(skill_ids & set(required))
        # ↓ 返回。
        return {"en": "Covers " + str(hits) + " of " + str(len(required)) + " required skills.",
                "zh": "覆盖了 " + str(hits) + "/" + str(len(required)) + " 项必备技能。"}
    # ↓ 加分技能覆盖。
    if index == 2:
        # ↓ 命中数量。
        hits = len(skill_ids & set(preferred))
        # ↓ 返回。
        return {"en": "Covers " + str(hits) + " of " + str(len(preferred)) + " preferred skills.",
                "zh": "覆盖了 " + str(hits) + "/" + str(len(preferred)) + " 项加分技能。"}
    # ↓ 年限。
    if index == 3:
        # ↓ 原文年限。
        years = parsed.get("years", 0)
        # ↓ 返回。
        return {"en": "Reports " + str(years) + " years of relevant experience.",
                "zh": "简历显示约 " + str(years) + " 年相关经验。"}
    # ↓ 学历。
    if index == 4:
        # ↓ 学历对象。
        education = parsed.get("education", {})
        # ↓ 返回。
        return {"en": "Highest education: " + str(education.get("en", "not stated")) + ".",
                "zh": "最高学历：" + str(education.get("zh", "未说明")) + "。"}
    # ↓ 技能广度。
    if index == 5:
        # ↓ 技能数。
        return {"en": "Lists " + str(len(skill_ids)) + " recognised technical skills.",
                "zh": "识别到 " + str(len(skill_ids)) + " 项技术技能。"}
    # ↓ 关键词。
    if index == 6:
        # ↓ 返回命中比例。
        return {"en": str(keyword_hits) + " of " + str(
            len(role.get("keywords_en", []))) + " job keywords appear in the resume.",
                "zh": "岗位关键词命中 " + str(keyword_hits) + "/" + str(len(role.get("keywords_en", []))) + " 个。"}
    # ↓ 项目数。
    return {"en": "The resume contains clear project or achievement entries.", "zh": "简历包含较清晰的项目或成果条目。"}


def _skill_gaps(parsed: dict, role: dict, required: list[str], preferred: list[str]) -> dict:
    """计算技能差距：缺失必备、缺失加分，以及按主题汇总的覆盖率。"""
    # ↓ 技能集合。
    skill_ids = set(parsed.get("skill_ids", []))
    # ↓ 缺失的必备技能。
    required_missing = [_skill_payload(skill_id) for skill_id in required if skill_id not in skill_ids]
    # ↓ 缺失的加分技能。
    preferred_missing = [_skill_payload(skill_id) for skill_id in preferred if skill_id not in skill_ids]
    # ↓ 按主题聚合：每个主题下必备技能总数与命中数。
    topic_rows = []
    # ↓ 逐主题。
    for topic, weight in (role.get("topics") or {}).items():
        # ↓ 该主题的必备技能。
        topic_skills = [skill_id for skill_id in required if SKILL_MAP.get(skill_id, {}).get("topic", "cs") == topic]
        # ↓ 没有必备技能的主题使用全部岗位技能做参考。
        if not topic_skills:
            # ↓ 空列表。
            topic_skills = []
        # ↓ 命中数量。
        hits = len([skill_id for skill_id in topic_skills if skill_id in skill_ids])
        # ↓ 覆盖率：没有必备技能的主题记为 1（不扣分）。
        coverage = (hits / len(topic_skills)) if topic_skills else 1.0
        # ↓ 缺口标签。
        label = TOPIC_LABELS.get(topic, {"en": topic, "zh": topic})
        # ↓ 追加。
        topic_rows.append({
            "topic": topic,
            "label": label,
            "weight": round(float(weight), 2),
            "required": len(topic_skills),
            "matched": hits,
            "coverage": round(float(coverage), 3),
            "level": "strong" if coverage >= 0.8 else ("partial" if coverage >= 0.4 else "gap"),
        })
    # ↓ 按覆盖率从低到高排序，最缺的排在前面。
    topic_rows.sort(key=lambda row: row["coverage"])
    # ↓ 返回。
    return {
        "required_missing": required_missing,
        "preferred_missing": preferred_missing,
        "topics": topic_rows,
        "missing_count": len(required_missing),
    }


def _evidence_list(parsed: dict, required: list[str], preferred: list[str]) -> list[dict]:
    """从解析结果中挑出与岗位相关的技能证据，供 HR 核对原文。"""
    # ↓ 相关技能 id。
    relevant = set(required) | set(preferred)
    # ↓ 结果。
    items = []
    # ↓ 逐条技能。
    for skill in parsed.get("skills", []):
        # ↓ 不相关就跳过。
        if skill["id"] not in relevant:
            # ↓ 继续。
            continue
        # ↓ 追加证据。
        items.append({
            "skill_id": skill["id"],
            "en": skill.get("en", skill["id"]),
            "zh": skill.get("zh", skill.get("en", skill["id"])),
            "snippet": skill.get("snippet", ""),
            "kind": "required" if skill["id"] in required else "preferred",
        })
    # ↓ 返回。
    return items


def score_resume(text: str, role_id: str, jd_text: str = "", name: str = "") -> dict:
    """对一份简历做完整匹配分析，返回解析、概率、理由、差距与证据。"""
    # ↓ 找岗位；非法 id 时退回第一个岗位。
    role = ROLE_MAP.get(role_id) or (
        ROLES[0] if ROLES else {"id": "generic", "title_en": "General role", "title_zh": "通用岗位"})
    # ↓ 合并要求。
    required, preferred = _merged_requirements(role, jd_text)
    # ↓ 解析简历。
    parsed = parse_resume_text(text)
    # ↓ HR 填写的姓名优先，其次用简历中猜到的。
    candidate_name = (name or "").strip() or parsed.get("name") or "Unnamed candidate"
    # ↓ 计算特征。
    features = feature_vector(text, parsed, role, jd_text, required, preferred)
    # ↓ 模型概率与贡献。
    probability, contributions = _predict_fit(features)
    # ↓ 结论阈值：70% 以上高度匹配，45% 以上有潜力，其余偏弱。
    if probability >= 0.70:
        # ↓ 高度匹配。
        verdict = "strong"
    elif probability >= 0.45:
        # ↓ 有潜力。
        verdict = "potential"
    else:
        # ↓ 匹配不足。
        verdict = "weak"
    # ↓ 技能差距。
    gaps = _skill_gaps(parsed, role, required, preferred)
    # ↓ 关键词命中数量（用于理由文本）；与特征计算保持一致，只统计肯定提及。
    low = _normalise(text)
    keyword_hits = sum(1 for keyword in role.get("keywords_en", []) if _positive_mention(low, keyword))
    # ↓ 每个特征的贡献与可读理由。
    feature_rows = []
    # ↓ 逐个特征。
    for index, value in enumerate(features):
        # ↓ 生成理由文本。
        reason = _reason_text(index, value, parsed, role, required, preferred, keyword_hits)
        # ↓ 追加。
        feature_rows.append({
            "name": (FIT_MODEL.get("features") or ["tfidf_similarity", "required_coverage", "preferred_coverage",
                                                   "years_normalised", "education_score", "skill_breadth",
                                                   "keyword_hit_ratio", "project_norm"])[index],
            "value": round(float(value), 4),
            "contribution": round(float(contributions[index]), 4),
            "impact": "positive" if contributions[index] >= 0 else "negative",
            "reason": reason,
        })
    # ↓ 按贡献绝对值排序，取前 4 条作为主要理由。
    top_rows = sorted(feature_rows, key=lambda row: abs(row["contribution"]), reverse=True)[:4]
    # ↓ 理由列表；先给一句结论，再给特征证据。
    reasons = []
    # ↓ 结论句。
    reasons.append({
        "impact": "positive" if probability >= 0.5 else "negative",
        "en": "Overall fit probability is " + str(round(probability * 100, 1)) + "% for " + role.get("title_en",
                                                                                                     "this role") + ".",
        "zh": "对「" + role.get("title_zh", "该岗位") + "」的整体匹配概率为 " + str(round(probability * 100, 1)) + "%。",
    })
    # ↓ 追加特征理由。
    for row in top_rows:
        # ↓ 追加。
        reasons.append({
            "impact": row["impact"],
            "en": row["reason"]["en"],
            "zh": row["reason"]["zh"],
        })
    # ↓ 如果缺失必备技能，追加一条高优先级差距理由。
    if gaps["required_missing"]:
        # ↓ 缺失技能名称。
        names_en = ", ".join(skill["en"] for skill in gaps["required_missing"][:6])
        # ↓ 中文名称。
        names_zh = "、".join(skill["zh"] for skill in gaps["required_missing"][:6])
        # ↓ 追加。
        reasons.append({
            "impact": "negative",
            "en": "Missing required skills: " + names_en + ".",
            "zh": "缺少必备技能：" + names_zh + "。",
        })
    # ↓ 返回完整结果。
    return {
        "candidate_name": candidate_name,
        "role": role_payload(role),
        "parsed": parsed,
        "fit": {
            "probability": round(float(probability), 4),
            "score": round(float(probability) * 100, 1),
            "verdict": verdict,
            "verdict_label": VERDICT_LABELS[verdict],
            "features": feature_rows,
            "reasons": reasons,
            "tfidf_similarity": round(float(features[0]), 4),
            "model_ready": bool(FIT_READY),
        },
        "gaps": gaps,
        "evidence": _evidence_list(parsed, required, preferred),
        "jd_used": bool(len((jd_text or "").strip()) >= 40),
        "required_skills": [_skill_payload(skill_id) for skill_id in required],
        "preferred_skills": [_skill_payload(skill_id) for skill_id in preferred],
    }


# ------------------------------ 回答评分 ------------------------------


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """余弦相似度；任一向量为零时返回 0。"""
    # ↓ 模长乘积。
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    # ↓ 防除零。
    if denominator < 1e-12:
        # ↓ 无相似度。
        return 0.0
    # ↓ 点积 / 模长。
    return float(np.dot(a, b) / denominator)


def _answer_keywords(question: dict) -> list[str]:
    """合并题目中英文关键词并去重，保持顺序。"""
    # ↓ 结果。
    merged = []
    # ↓ 先英文后中文。
    for keyword in list(question.get("keywords_en", [])) + list(question.get("keywords_zh", [])):
        # ↓ 去重。
        if keyword not in merged:
            # ↓ 追加。
            merged.append(keyword)
    # ↓ 返回。
    return merged


def _feedback_band(score: float) -> dict:
    """按得分给出档位与中英双语点评。"""
    # ↓ 优秀。
    if score >= 0.75:
        # ↓ 返回。
        return {"key": "excellent", "en": "Excellent answer: you covered the key ideas and used precise terminology.",
                "zh": "回答很好：覆盖了关键要点，术语使用准确。"}
    # ↓ 良好。
    if score >= 0.55:
        # ↓ 返回。
        return {"key": "good", "en": "Good answer: the core idea is right, but one or two key points are missing.",
                "zh": "回答不错：核心思路正确，但还缺少一两个关键点。"}
    # ↓ 部分正确。
    if score >= 0.35:
        # ↓ 返回。
        return {"key": "partial",
                "en": "Partially correct: you touched the topic, but the explanation needs more structure and evidence.",
                "zh": "部分正确：提到了主题，但解释需要更清晰的结构与依据。"}
    # ↓ 不足。
    return {"key": "weak",
            "en": "Not yet: the answer misses the main concept. Read the reference answer and try explaining it in your own words.",
            "zh": "还不够：回答没有抓住核心概念。请阅读参考答案，再用自己的话解释一遍。"}


def score_answer(question: dict, answer: str) -> dict:
    """给一条面试回答打分：关键词覆盖 + TF-IDF / LSA 语义相似度。"""
    # ↓ 原文去空白。
    text = (answer or "").strip()
    # ↓ 小写文本。
    low = _normalise(text)

    # ↓ 分别计算英文关键词、中文关键词与合并关键词的覆盖情况。
    def _coverage(keywords: list[str]) -> tuple[list[str], list[str], float]:
        """返回命中、缺失与覆盖率；没有关键词时覆盖率为 0。"""
        # ↓ 命中列表。
        hit = [keyword for keyword in keywords if _alias_hit(low, keyword)]
        # ↓ 缺失列表。
        miss = [keyword for keyword in keywords if keyword not in hit]
        # ↓ 覆盖率。
        cov = len(hit) / max(1, len(keywords))
        # ↓ 返回。
        return hit, miss, cov

    # ↓ 英文关键词覆盖：英文作答时使用。
    en_hit, en_miss, en_cov = _coverage(list(question.get("keywords_en", [])))
    # ↓ 中文关键词覆盖：中文作答时使用。
    zh_hit, zh_miss, zh_cov = _coverage(list(question.get("keywords_zh", [])))
    # ↓ 合并关键词覆盖：中英混合作答时使用。
    union_hit, union_miss, union_cov = _coverage(_answer_keywords(question))
    # ↓ 取三种口径中覆盖率最高的一种，避免英文答案因为没写中文关键词而被误判。
    best = max([(en_cov, en_hit, en_miss), (zh_cov, zh_hit, zh_miss), (union_cov, union_hit, union_miss)],
               key=lambda item: item[0])
    # ↓ 关键词得分。
    keyword_score = best[0]
    # ↓ 命中关键词。
    matched = best[1]
    # ↓ 缺失关键词。
    missing = best[2]
    # ↓ 参考答案下标。
    index = ANSWER_INDEX.get(question.get("id", ""), 0)
    # ↓ 回答的 TF-IDF 向量。
    answer_vec = ANSWER_TFIDF.transform([text])[0]
    # ↓ 与参考答案的 TF-IDF 余弦。
    tfidf_cos = float(np.dot(answer_vec, ANSWER_MATRIX[index]))
    # ↓ 映射到 LSA 语义空间。
    answer_lsa = ANSWER_LSA.transform(answer_vec.reshape(1, -1))[0]
    # ↓ 与参考答案的 LSA 余弦。
    lsa_cos = _cosine(answer_lsa, ANSWER_LSA_MATRIX[index])
    # ↓ 语义相似度：TF-IDF 更可靠，LSA 补充同义表达，负值截断为 0。
    semantic = max(0.0, 0.6 * tfidf_cos + 0.4 * max(0.0, lsa_cos))
    # ↓ 综合得分：关键词 60%，语义 40%。
    score = 0.6 * keyword_score + 0.4 * semantic
    # ↓ 分词数量。
    tokens = nlp.tokenize(text)
    # ↓ 回答过短时降权，避免“对”“不知道”之类的偶然关键词命中。
    if len(tokens) < 4:
        # ↓ 打 65 折。
        score *= 0.65
    # ↓ 裁剪到 [0,1]。
    score = _clip(score, 0.0, 1.0)
    # ↓ 是否正确：达到 0.45 视为答对，供 IRT 更新使用。
    correct = score >= 0.45
    # ↓ 点评档位。
    band = _feedback_band(score)
    # ↓ 缺失关键词只展示前 4 个，避免反馈过长。
    missing_short = missing[:4]
    # ↓ 命中关键词展示前 6 个。
    matched_short = matched[:6]
    # ↓ 英文反馈。
    feedback_en = band["en"]
    # ↓ 如果有缺失关键点，追加。
    if missing_short:
        # ↓ 追加缺失点。
        feedback_en += " Missing key points: " + ", ".join(missing_short) + "."
    # ↓ 附上参考答案。
    feedback_en += " Reference: " + question.get("reference_en", "")
    # ↓ 中文反馈。
    feedback_zh = band["zh"]
    # ↓ 中文缺失点。
    if missing_short:
        # ↓ 追加。
        feedback_zh += " 还缺少这些要点：" + "、".join(missing_short) + "。"
    # ↓ 中文参考答案。
    feedback_zh += " 参考答案：" + question.get("reference_zh", "")
    # ↓ 返回完整打分结果。
    return {
        "score": round(score, 4),
        "score_pct": round(score * 100, 1),
        "correct": bool(correct),
        "band": band["key"],
        "keyword_score": round(float(keyword_score), 4),
        "semantic_score": round(float(semantic), 4),
        "tfidf_cosine": round(float(tfidf_cos), 4),
        "lsa_cosine": round(float(lsa_cos), 4),
        "matched": matched_short,
        "missing": missing_short,
        "feedback_en": feedback_en,
        "feedback_zh": feedback_zh,
        "reference_en": question.get("reference_en", ""),
        "reference_zh": question.get("reference_zh", ""),
    }


# ------------------------------ IRT 能力估计 ------------------------------


def initial_ability(fit_prob: float) -> float:
    """把简历匹配概率映射为面试初始能力：0.6*logit(p)，裁剪到 [-1.8, 1.8]。

    为什么乘 0.6：逻辑回归概率通常非常自信（强候选人接近 1），
    直接取 logit 会得到 4 以上，与 IRT 的 N(0,1) 能力尺度不匹配；
    收缩后既保留“强简历起点更高”的信息，又不会让后验被极端先验锁死。
    """
    # ↓ 计算并裁剪。
    return round(_clip(0.6 * _logit(fit_prob), -1.8, 1.8), 4)


def ability_estimate(responses: list[tuple[float, float, int]], prior_mean: float = 0.0) -> tuple[float, float]:
    """EAP 能力估计：先验 × 2PL 似然，在网格上求后验均值与标准差。

    prior_mean 通常传入简历匹配得到的初始能力，形成“以简历为先验、以作答为证据”的贝叶斯更新。
    """
    # ↓ 先验：均值 prior_mean、标准差 PRIOR_SD 的正态分布（未归一化）。
    prior = np.exp(-((ABILITY_GRID - prior_mean) ** 2) / (2 * PRIOR_SD ** 2))
    # ↓ 似然从 1 开始。
    likelihood = np.ones_like(ABILITY_GRID, dtype=np.float64)
    # ↓ 逐条作答。
    for a, b, correct in responses:
        # ↓ 当前能力下的正确概率。
        p = np.asarray([_sigmoid(float(a) * (float(theta) - float(b))) for theta in ABILITY_GRID])
        # ↓ 答对乘 p，答错乘 1-p。
        likelihood = likelihood * (p if int(correct) else (1.0 - p))
    # ↓ 后验。
    posterior = prior * likelihood
    # ↓ 归一化常数。
    total = float(posterior.sum())
    # ↓ 数值退化时返回先验均值。
    if total < 1e-12:
        # ↓ 均值用先验，标准差为先验。
        return float(prior_mean), float(PRIOR_SD)
    # ↓ 归一化。
    posterior = posterior / total
    # ↓ 后验均值。
    mean = float(np.sum(ABILITY_GRID * posterior))
    # ↓ 后验标准差。
    std = float(np.sqrt(max(0.0, float(np.sum(((ABILITY_GRID - mean) ** 2) * posterior)))))
    # ↓ 返回。
    return round(mean, 4), round(std, 4)


def _item_params(question_id: str) -> tuple[float, float]:
    """取题目的校准参数；缺失时用题库原始值兜底。"""
    # ↓ 校准参数。
    calibrated = ITEM_PARAMS.get(question_id)
    # ↓ 有校准值就用。
    if calibrated:
        # ↓ 返回 a、b。
        return float(calibrated.get("a", 1.2)), float(calibrated.get("b", 0.0))
    # ↓ 题库原始值。
    question = QUESTION_MAP.get(question_id, {})
    # ↓ 返回。
    return float(question.get("a", 1.2)), float(question.get("b", (int(question.get("difficulty", 3)) - 3) * 0.9))


def _question_info(question_id: str, theta: float) -> float:
    """计算题目在能力 theta 处的 Fisher 信息量 a^2 p(1-p)。"""
    # ↓ 参数。
    a, b = _item_params(question_id)
    # ↓ 正确概率。
    p = _sigmoid(a * (theta - b))
    # ↓ 信息量。
    return float(a * a * p * (1.0 - p))


def _tree_band(features: list[float]) -> int:
    """沿导出的决策树下行，预测难度档位 1/2/3。"""
    # ↓ 从根开始。
    node = ROUTE_TREE
    # ↓ 空树直接返回中等。
    if not node:
        # ↓ 中等档。
        return 2
    # ↓ 最多下行 20 层，防御损坏的模型文件。
    for _ in range(20):
        # ↓ 叶节点：返回 value。
        if node.get("leaf"):
            # ↓ 转整数并裁剪。
            return int(_clip(int(float(node.get("value", 2))), 1, 3))
        # ↓ 分裂特征下标。
        index = int(node.get("feature", 0))
        # ↓ 阈值。
        threshold = float(node.get("threshold", 0.0))
        # ↓ 取值（越界用 0）。
        value = features[index] if index < len(features) else 0.0
        # ↓ 按阈值选择左右子树。
        node = node.get("left") if value <= threshold else node.get("right")
        # ↓ 损坏节点兜底。
        if not node:
            # ↓ 中等档。
            return 2
    # ↓ 循环超限返回中等档。
    return 2


def _gap_ratio(parsed: dict, role: dict) -> float:
    """计算必备技能缺口比例：0 表示全覆盖，1 表示完全缺失。"""
    # ↓ 必备技能。
    required = role.get("required_skills", [])
    # ↓ 技能集合。
    skill_ids = set(parsed.get("skill_ids", []))
    # ↓ 缺失比例。
    return 1.0 - len(skill_ids & set(required)) / max(1, len(required))


def _select_question(interview: dict, theta: float, candidate: dict | None) -> tuple[dict | None, dict]:
    """按能力选下一题：决策树定档位，Fisher 信息量在档位内选最优题。"""
    # ↓ 岗位 id。
    role_id = interview.get("role_id", "")
    # ↓ 已问题目。
    asked = _json_or([], interview.get("asked_json", "[]"))
    # ↓ 候选题池：岗位匹配且未问过。
    pool = [question for question in QUESTIONS if role_id in question.get("roles", []) and question["id"] not in asked]
    # ↓ 没有题目可问。
    if not pool:
        # ↓ 返回空。
        return None, {"reason": "pool_empty", "pool_size": 0, "band": 2}
    # ↓ 上一题得分：从 answers 表取最近一条。
    last = db.query("SELECT score FROM answers WHERE interview_id = ? ORDER BY id DESC LIMIT 1", (interview["id"],),
                    one=True)
    # ↓ 没有历史时用 0.5 作为中性先验。
    prev_score = float(last["score"]) if last else 0.5
    # ↓ 进度比例。
    round_ratio = (int(interview.get("rounds_done", 0)) + 1) / max(1, int(interview.get("rounds_planned", 6)))
    # ↓ 技能缺口比例。
    gap = 0.0
    # ↓ 有候选人时计算。
    if candidate:
        # ↓ 读取岗位。
        role = ROLE_MAP.get(role_id, {})
        # ↓ 读取解析结果。
        parsed = _json_or({}, candidate.get("parsed_json", "{}")).get("parsed", {})
        # ↓ 缺口。
        gap = _gap_ratio(parsed, role)
    # ↓ 决策树预测档位；模型缺失时用规则。
    if ROUTE_TREE:
        # ↓ 树预测。
        band = _tree_band([theta, prev_score, round_ratio, gap])
    else:
        # ↓ 规则降级。
        band = 2
        # ↓ 能力低 → 简单。
        if theta < -0.45:
            # ↓ 简单档。
            band = 1
        # ↓ 能力高 → 困难。
        elif theta > 0.65:
            # ↓ 困难档。
            band = 3
    # ↓ 档位到难度的映射。
    if band == 1:
        # ↓ 简单题：难度 1-2。
        subset = [question for question in pool if int(question.get("difficulty", 3)) <= 2]
    elif band == 3:
        # ↓ 困难题：难度 4-5。
        subset = [question for question in pool if int(question.get("difficulty", 3)) >= 4]
    else:
        # ↓ 中等题：难度 3。
        subset = [question for question in pool if int(question.get("difficulty", 3)) == 3]
    # ↓ 档位内没有题时放宽到全部候选，保证面试不会卡住。
    if not subset:
        # ↓ 放宽。
        subset = pool
    # ↓ 岗位主题权重。
    role = ROLE_MAP.get(role_id, {})
    # ↓ 主题权重表。
    topic_weights = role.get("topics", {}) or {}
    # ↓ 逐题计算信息量。
    ranked = []
    # ↓ 遍历候选。
    for question in subset:
        # ↓ 信息量。
        info = _question_info(question["id"], theta)
        # ↓ 主题权重只做极小的平局决胜，避免完全偏离岗位。
        weight = float(topic_weights.get(question.get("topic", "cs"), 0.05))
        # ↓ 综合排序分。
        rank = info + 0.03 * weight
        # ↓ 追加。
        ranked.append((rank, info, question))
    # ↓ 按排序分降序。
    ranked.sort(key=lambda row: row[0], reverse=True)
    # ↓ 最优题。
    best = ranked[0]
    # ↓ 选题解释。
    reason_en = "Ability theta=" + str(round(theta, 2)) + " routed to difficulty band " + str(
        band) + "; picked the highest-information question among " + str(
        len(subset)) + " candidates (Fisher information " + str(round(best[1], 3)) + ")."
    # ↓ 中文解释。
    reason_zh = "能力 theta=" + str(round(theta, 2)) + " 经决策树路由到难度档 " + str(band) + "；在 " + str(
        len(subset)) + " 道候选题中选择信息量最高的一题（Fisher 信息量 " + str(round(best[1], 3)) + "）。"
    # ↓ 返回题目与元数据。
    return best[2], {
        "theta": round(theta, 3),
        "band": band,
        "info": round(best[1], 4),
        "pool_size": len(subset),
        "prev_score": round(prev_score, 3),
        "gap_ratio": round(gap, 3),
        "reason_en": reason_en,
        "reason_zh": reason_zh,
    }


def _public_question(question: dict, include_answer: bool = False) -> dict:
    """把题目转成前端结构；未作答时不泄露参考答案与关键词。"""
    # ↓ 基础字段。
    payload = {
        "id": question.get("id", ""),
        "topic": question.get("topic", "cs"),
        "topic_label": TOPIC_LABELS.get(question.get("topic", "cs"),
                                        {"en": question.get("topic", ""), "zh": question.get("topic", "")}),
        "difficulty": int(question.get("difficulty", 3)),
        "text_en": question.get("text_en", ""),
        "text_zh": question.get("text_zh", ""),
        "a": round(float(_item_params(question.get("id", ""))[0]), 3),
        "b": round(float(_item_params(question.get("id", ""))[1]), 3),
    }
    # ↓ 只有已作答才附带答案与关键词。
    if include_answer:
        # ↓ 参考答案。
        payload["reference_en"] = question.get("reference_en", "")
        # ↓ 中文参考答案。
        payload["reference_zh"] = question.get("reference_zh", "")
        # ↓ 关键词。
        payload["keywords"] = _answer_keywords(question)
    # ↓ 返回。
    return payload


def _study_note(topic: str) -> dict:
    """为薄弱主题找一条辅导语料：先用离线检索，失败则按主题查表。"""
    # ↓ 检索查询词。
    hits = BRAIN.retrieve(topic + " improve practice junior interview", k=1)
    # ↓ 命中时把检索文本与原始语料对应起来，取到双语版本。
    if hits:
        # ↓ 检索到的文本。
        hit_text = hits[0].get("text", "")
        # ↓ 在语料中找同一条。
        for document in CORPUS_DOCS:
            # ↓ 文本一致。
            if document.get("text") == hit_text:
                # ↓ 返回双语语料。
                return {"en": document.get("en", hit_text), "zh": document.get("zh", hit_text), "source": "retrieval",
                        "topic": topic}
    # ↓ 检索失败时按主题查表。
    for document in CORPUS_DOCS:
        # ↓ 主题匹配。
        if document.get("topic") == topic:
            # ↓ 返回。
            return {"en": document.get("en", ""), "zh": document.get("zh", ""), "source": "topic", "topic": topic}
    # ↓ 都没有时给通用建议。
    return {
        "en": "Practice explaining this topic out loud with a concrete example, then list the trade-offs.",
        "zh": "请用一个具体例子把这个主题讲清楚，再列出它的取舍。",
        "source": "fallback",
        "topic": topic,
    }


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 候选人表：一次简历筛选产生一条记录，保存原文、解析结果与匹配结论。
         CREATE TABLE IF NOT EXISTS candidates
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属 HR 用户
             name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 候选人姓名
             role_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 目标岗位 id
             resume_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 简历原文
             parsed_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 解析结果 + 匹配结果
             fit_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 匹配分（0-100）
             fit_prob
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 匹配概率（0-1）
             verdict
             TEXT
             NOT
             NULL
             DEFAULT
             'weak',        -- strong / potential / weak
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 面试表：一场自适应面试。
         CREATE TABLE IF NOT EXISTS interviews
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属 HR 用户
             candidate_id
             INTEGER
             NOT
             NULL,          -- 候选人
             role_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 岗位
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'active',      -- active / finished
             rounds_planned
             INTEGER
             NOT
             NULL
             DEFAULT
             6,             -- 计划轮数
             rounds_done
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 已答题数
             ability
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 当前能力 theta
             ability_history_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 能力变化历史
             asked_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 已问题目 id 列表
             current_question_id
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 已发出但未回答的题
             fit_prob
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 简历匹配概率
             report_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 最终报告
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 更新时间
         );
-- ↓ 回答表：每一轮回答的得分、反馈与能力更新。
         CREATE TABLE IF NOT EXISTS answers
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             interview_id
             INTEGER
             NOT
             NULL,          -- 面试
             question_id
             TEXT
             NOT
             NULL,          -- 题目 id
             round_no
             INTEGER
             NOT
             NULL,          -- 轮次
             answer_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 候选人回答
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 综合得分（0-1）
             correct
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否视为答对
             matched_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 命中的关键词
             missing_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 缺失的关键词
             feedback_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文反馈
             feedback_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文反馈
             ability_after
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 答完后能力
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             interview_id
         ) REFERENCES interviews
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 候选人按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_candidates_user ON candidates(user_id, id DESC);
-- ↓ 面试按候选人查询。
         CREATE INDEX IF NOT EXISTS idx_interviews_candidate ON interviews(candidate_id, id DESC);
-- ↓ 面试按用户与状态查询。
         CREATE INDEX IF NOT EXISTS idx_interviews_user ON interviews(user_id, status, id DESC);
-- ↓ 回答按面试与轮次查询。
         CREATE INDEX IF NOT EXISTS idx_answers_interview ON answers(interview_id, round_no); \
         """


def _ensure_schema(conn) -> None:
    """执行建表脚本；IF NOT EXISTS 保证重复启动安全。"""
    # ↓ executescript 一次执行多条 SQL。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """写入演示候选人，并为其中一位生成一场已完成的面试（仅当表为空）。"""
    # ↓ 先建表。
    _ensure_schema(conn)
    # ↓ 已有数据则不再插入，避免重复。
    if conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]:
        # ↓ 直接返回。
        return
    # ↓ 找演示用户；没有就跳过。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到用户。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 演示用户 id。
    user_id = int(demo[0])
    # ↓ 演示候选人：强后端、强前端、强数据、弱后端，覆盖不同结论。
    picks = [
        ("res_alice", "python_backend"),
        ("res_chloe", "frontend"),
        ("res_emma", "data_ai"),
        ("res_brian", "python_backend"),
    ]
    # ↓ 简历 id → 简历对象。
    sample_map = {item["id"]: item for item in RESUME_SAMPLES}
    # ↓ 简历 id → 候选人 id。
    candidate_ids = {}
    # ↓ 逐个插入。
    for resume_id, role_id in picks:
        # ↓ 取简历。
        resume = sample_map.get(resume_id)
        # ↓ 缺失则跳过。
        if not resume:
            # ↓ 继续。
            continue
        # ↓ 打分。
        result = score_resume(resume["text"], role_id, "", resume.get("name_en", ""))
        # ↓ 存 parsed_json：解析 + 匹配 + 差距 + 证据。
        payload = {
            "parsed": result["parsed"],
            "fit": result["fit"],
            "gaps": result["gaps"],
            "evidence": result["evidence"],
            "required_skills": result["required_skills"],
            "preferred_skills": result["preferred_skills"],
        }
        # ↓ 插入候选人。
        cursor = conn.execute(
            "INSERT INTO candidates(user_id, name, role_id, resume_text, parsed_json, fit_score, fit_prob, verdict, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (user_id, result["candidate_name"], role_id, resume["text"], json.dumps(payload, ensure_ascii=False),
             result["fit"]["score"], result["fit"]["probability"], result["fit"]["verdict"], db.now_iso()),
        )
        # ↓ 记录 id。
        candidate_ids[resume_id] = int(cursor.lastrowid)
    # ↓ 为 Alice 生成一场已完成的面试，方便老师直接查看候选人对比与报告。
    alice_id = candidate_ids.get("res_alice")
    # ↓ 存在才生成。
    if alice_id:
        # ↓ 读取候选人行。
        candidate_row = conn.execute("SELECT * FROM candidates WHERE id=?", (alice_id,)).fetchone()
        # ↓ 转字典。
        candidate = dict(candidate_row)
        # ↓ 匹配概率。
        fit_prob = float(candidate["fit_prob"])
        # ↓ 初始能力：与 start 接口使用同一映射，保证种子数据与真实流程一致。
        theta = initial_ability(fit_prob)
        # ↓ 设计好的回答：前四题按参考答案作答，最后一题故意答得不完整，让报告既有优势也有短板。
        plan = [
            ("py_02", QUESTION_MAP.get("py_02", {}).get("reference_en", "")),
            ("be_01", QUESTION_MAP.get("be_01", {}).get("reference_en", "")),
            ("db_02", QUESTION_MAP.get("db_02", {}).get("reference_en", "")),
            ("cs_01", QUESTION_MAP.get("cs_01", {}).get("reference_en", "")),
            ("dv_01",
             "Rebasing rewrites commits, so it is risky on a shared branch because other people already pulled the old history."),
        ]
        # ↓ 逐条评分。
        scored = []
        # ↓ 遍历计划。
        for question_id, answer_text in plan:
            # ↓ 题目。
            question = QUESTION_MAP.get(question_id)
            # ↓ 跳过缺失题。
            if not question:
                # ↓ 继续。
                continue
            # ↓ 打分。
            result = score_answer(question, answer_text)
            # ↓ 追加。
            scored.append({"question": question, "answer": answer_text, "result": result})
        # ↓ 组装 IRT 作答记录。
        responses = []
        # ↓ 逐条。
        for item in scored:
            # ↓ 参数。
            a, b = _item_params(item["question"]["id"])
            # ↓ 追加。
            responses.append((a, b, 1 if item["result"]["correct"] else 0))
        # ↓ 更新能力：先验均值取简历匹配得到的初始能力。
        ability, ability_se = ability_estimate(responses, theta)
        # ↓ 能力历史。
        history = [{"round": 0, "theta": round(theta, 4), "se": 0.0}]
        # ↓ 逐轮记录。
        for index, item in enumerate(scored, 1):
            # ↓ 追加。
            history.append({"round": index, "theta": ability if index == len(scored) else round(
                theta + (ability - theta) * index / len(scored), 4), "se": ability_se})
        # ↓ 计划轮数。
        rounds_planned = 6
        # ↓ 问题 id 列表。
        asked = [item["question"]["id"] for item in scored]
        # ↓ 插入面试。
        cursor = conn.execute(
            "INSERT INTO interviews(user_id, candidate_id, role_id, status, rounds_planned, rounds_done, ability, ability_history_json, asked_json, current_question_id, fit_prob, report_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, alice_id, "python_backend", "active", rounds_planned, len(scored), ability,
             json.dumps(history, ensure_ascii=False), json.dumps(asked, ensure_ascii=False), "", fit_prob, "{}",
             db.now_iso(), db.now_iso()),
        )
        # ↓ 面试 id。
        interview_id = int(cursor.lastrowid)
        # ↓ 插入回答。
        for index, item in enumerate(scored, 1):
            # ↓ 结果。
            result = item["result"]
            # ↓ 写入。
            conn.execute(
                "INSERT INTO answers(interview_id, question_id, round_no, answer_text, score, correct, matched_json, missing_json, feedback_en, feedback_zh, ability_after, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (interview_id, item["question"]["id"], index, item["answer"], result["score"],
                 1 if result["correct"] else 0, json.dumps(result["matched"], ensure_ascii=False),
                 json.dumps(result["missing"], ensure_ascii=False), result["feedback_en"], result["feedback_zh"],
                 ability, db.now_iso()),
            )
        # ↓ 读取面试行。
        interview_row = dict(conn.execute("SELECT * FROM interviews WHERE id=?", (interview_id,)).fetchone())
        # ↓ 读取回答行。
        answer_rows = [dict(row) for row in conn.execute("SELECT * FROM answers WHERE interview_id=? ORDER BY round_no",
                                                         (interview_id,)).fetchall()]
        # ↓ 生成报告。
        report = compute_report(interview_row, candidate, answer_rows)
        # ↓ 标记完成并写入报告。
        conn.execute(
            "UPDATE interviews SET status='finished', report_json=?, ability=?, updated_at=? WHERE id=?",
            (json.dumps(report, ensure_ascii=False), ability, db.now_iso(), interview_id),
        )


# ------------------------------ 归属与查询辅助 ------------------------------


def _owned_candidate(candidate_id: int) -> dict | None:
    """读取候选人并校验归属：管理员可访问全部，普通用户只能访问自己的。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM candidates WHERE id = ?", (candidate_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 None。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属不符。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 返回 None。
        return None
    # ↓ 返回。
    return row


def _owned_interview(interview_id: int) -> dict | None:
    """读取面试并校验归属。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM interviews WHERE id = ?", (interview_id,), one=True)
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
        # ↓ 返回 None。
        return None
    # ↓ 返回。
    return row


def _candidate_payload(row: dict) -> dict:
    """把候选人行转成前端结构。"""
    # ↓ 解析 JSON。
    payload = _json_or({}, row.get("parsed_json", "{}"))
    # ↓ 解析结果。
    parsed = payload.get("parsed", {})
    # ↓ 匹配结果。
    fit = payload.get("fit", {})
    # ↓ 岗位。
    role = ROLE_MAP.get(row["role_id"], {})
    # ↓ 返回。
    return {
        "id": int(row["id"]),
        "name": row.get("name", ""),
        "role_id": row.get("role_id", ""),
        "role": {"id": row.get("role_id", ""), "title_en": role.get("title_en", row.get("role_id", "")),
                 "title_zh": role.get("title_zh", row.get("role_id", ""))},
        "fit_score": round(float(row.get("fit_score", 0)), 1),
        "fit_prob": round(float(row.get("fit_prob", 0)), 4),
        "verdict": row.get("verdict", "weak"),
        "verdict_label": VERDICT_LABELS.get(row.get("verdict", "weak"), VERDICT_LABELS["weak"]),
        "created_at": row.get("created_at", ""),
        "parsed": parsed,
        "fit": fit,
        "gaps": payload.get("gaps", {}),
        "evidence": payload.get("evidence", []),
        "required_skills": payload.get("required_skills", []),
        "preferred_skills": payload.get("preferred_skills", []),
    }


def compute_report(interview: dict, candidate: dict, answers: list[dict]) -> dict:
    """根据面试、候选人与回答生成最终评估报告（纯函数，便于种子数据复用）。"""
    # ↓ 回答数量。
    rounds = len(answers)
    # ↓ 平均得分。
    answer_avg = float(np.mean([float(row.get("score", 0)) for row in answers])) if rounds else 0.0
    # ↓ 正确率。
    correct_rate = float(np.mean([1.0 if int(row.get("correct", 0)) else 0.0 for row in answers])) if rounds else 0.0
    # ↓ 能力。
    ability = float(interview.get("ability", 0.0))
    # ↓ 能力映射到 0-1：Sigmoid 让 theta=0 对应 50%。
    ability_unit = _sigmoid(ability)
    # ↓ 简历匹配概率。
    fit_prob = float(interview.get("fit_prob", 0.0))
    # ↓ 最终总分：回答 55% + 能力 25% + 简历匹配 20%。
    final_score = round(100.0 * (0.55 * answer_avg + 0.25 * ability_unit + 0.20 * fit_prob), 1)
    # ↓ 等级阈值。
    if final_score >= 72:
        # ↓ 强烈推荐。
        level = "strong_hire"
    elif final_score >= 58:
        # ↓ 推荐。
        level = "hire"
    elif final_score >= 42:
        # ↓ 待定。
        level = "maybe"
    else:
        # ↓ 暂不推荐。
        level = "no_hire"
    # ↓ 分主题统计。
    topic_stats = {}
    # ↓ 逐条回答。
    for row in answers:
        # ↓ 题目。
        question = QUESTION_MAP.get(row.get("question_id", ""), {})
        # ↓ 主题。
        topic = question.get("topic", "cs")
        # ↓ 初始化。
        if topic not in topic_stats:
            # ↓ 结构。
            topic_stats[topic] = {"topic": topic, "label": TOPIC_LABELS.get(topic, {"en": topic, "zh": topic}),
                                  "asked": 0, "correct": 0, "score_sum": 0.0}
        # ↓ 累加。
        topic_stats[topic]["asked"] += 1
        # ↓ 正确数。
        topic_stats[topic]["correct"] += 1 if int(row.get("correct", 0)) else 0
        # ↓ 分数和。
        topic_stats[topic]["score_sum"] += float(row.get("score", 0))
    # ↓ 转列表并计算平均分。
    topic_rows = []
    # ↓ 遍历。
    for topic, item in topic_stats.items():
        # ↓ 平均分。
        avg = item["score_sum"] / max(1, item["asked"])
        # ↓ 追加。
        topic_rows.append({
            "topic": topic,
            "label": item["label"],
            "asked": item["asked"],
            "correct": item["correct"],
            "avg_score": round(avg, 3),
            "level": "strong" if avg >= 0.7 else ("partial" if avg >= 0.45 else "gap"),
        })
    # ↓ 按平均分降序。
    topic_rows.sort(key=lambda row: row["avg_score"], reverse=True)
    # ↓ 优势主题：平均分 >= 0.7（与 strong 标签一致），最多 2 个。
    strengths = [row for row in topic_rows if row["avg_score"] >= 0.7][:2]
    # ↓ 短板主题：平均分 < 0.6，按低到高，最多 2 个。
    gaps = sorted([row for row in topic_rows if row["avg_score"] < 0.6], key=lambda row: row["avg_score"])[:2]
    # ↓ 薄弱主题用于学习建议；没有短板时用最后一个主题。
    weakest_topic = gaps[0]["topic"] if gaps else (topic_rows[-1]["topic"] if topic_rows else "cs")
    # ↓ 学习建议。
    study_note = _study_note(weakest_topic)
    # ↓ 录用建议模板。
    recommendations = {
        "strong_hire": {
            "en": "Advance to a team interview. The candidate explains concepts clearly and handles harder questions with good structure.",
            "zh": "建议进入团队面试：候选人概念清晰，面对更难的题目也能有条理地作答。",
        },
        "hire": {
            "en": "Advance, with a focused follow-up on the weaker topics listed below.",
            "zh": "建议推进，并针对下方薄弱主题做一次有针对性的追问。",
        },
        "maybe": {
            "en": "Keep as a backup. A short pairing exercise on the weakest topic would settle the decision.",
            "zh": "可以保留为备选。围绕最薄弱主题做一次短时间结对练习即可定夺。",
        },
        "no_hire": {
            "en": "Do not advance yet. Share the study note below and invite the candidate to reapply after practice.",
            "zh": "暂不推进。可以把下面的学习建议发给候选人，练习后再来尝试。",
        },
    }
    # ↓ 选出建议。
    recommendation = recommendations[level]
    # ↓ 总结句。
    summary_en = "Completed " + str(rounds) + " round(s). Average answer score " + str(
        round(answer_avg * 100, 1)) + "%, estimated ability theta " + str(round(ability, 2)) + ", resume fit " + str(
        round(fit_prob * 100, 1)) + "%."
    # ↓ 中文总结。
    summary_zh = "共完成 " + str(rounds) + " 轮。平均回答得分 " + str(
        round(answer_avg * 100, 1)) + "%，能力估计 theta=" + str(round(ability, 2)) + "，简历匹配度 " + str(
        round(fit_prob * 100, 1)) + "%。"
    # ↓ 逐轮分数，供前端画图。
    answer_scores = []
    # ↓ 遍历回答。
    for row in answers:
        # ↓ 题目。
        question = QUESTION_MAP.get(row.get("question_id", ""), {})
        # ↓ 追加。
        answer_scores.append({
            "round": int(row.get("round_no", 0)),
            "question_id": row.get("question_id", ""),
            "topic": question.get("topic", "cs"),
            "score": round(float(row.get("score", 0)), 3),
            "correct": bool(int(row.get("correct", 0))),
            "ability_after": round(float(row.get("ability_after", 0)), 3),
        })
    # ↓ 匹配理由（取候选人解析中的前三条）。
    parsed_payload = _json_or({}, candidate.get("parsed_json", "{}"))
    # ↓ 匹配理由列表。
    fit_reasons = parsed_payload.get("fit", {}).get("reasons", [])[:3]
    # ↓ 返回完整报告。
    return {
        "score": final_score,
        "level": level,
        "level_label": LEVEL_LABELS[level],
        "ability": round(ability, 3),
        "ability_pct": round(_clip((ability + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1),
        "fit_prob": round(fit_prob, 4),
        "answer_avg": round(answer_avg, 4),
        "correct_rate": round(correct_rate, 4),
        "rounds": rounds,
        "rounds_planned": int(interview.get("rounds_planned", rounds)),
        "topics": topic_rows,
        "strengths": strengths,
        "gaps": gaps,
        "recommendation": recommendation,
        "summary": {"en": summary_en, "zh": summary_zh},
        "study_note": study_note,
        "fit_reasons": fit_reasons,
        "answer_scores": answer_scores,
        "generated_at": db.now_iso(),
    }


def _interview_payload(interview: dict) -> dict:
    """把面试行转成前端结构。"""
    # ↓ 报告。
    report = _json_or({}, interview.get("report_json", "{}"))
    # ↓ 岗位。
    role = ROLE_MAP.get(interview.get("role_id", ""), {})
    # ↓ 能力百分比（-3..3 映射到 0..100）。
    ability_pct = round(_clip((float(interview.get("ability", 0)) + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1)
    # ↓ 返回。
    return {
        "id": int(interview["id"]),
        "candidate_id": int(interview["candidate_id"]),
        "role_id": interview.get("role_id", ""),
        "role": {"id": interview.get("role_id", ""), "title_en": role.get("title_en", ""),
                 "title_zh": role.get("title_zh", "")},
        "status": interview.get("status", "active"),
        "rounds_planned": int(interview.get("rounds_planned", 6)),
        "rounds_done": int(interview.get("rounds_done", 0)),
        "ability": round(float(interview.get("ability", 0)), 4),
        "ability_pct": ability_pct,
        "ability_history": _json_or([], interview.get("ability_history_json", "[]")),
        "asked": _json_or([], interview.get("asked_json", "[]")),
        "current_question_id": interview.get("current_question_id", ""),
        "fit_prob": round(float(interview.get("fit_prob", 0)), 4),
        "report": report,
        "created_at": interview.get("created_at", ""),
        "updated_at": interview.get("updated_at", ""),
    }


# ------------------------------ 路由：岗位与样本 ------------------------------


@bp.get("/roles")
@login_required
def list_roles():
    """返回三个岗位画像与示例简历数量，供筛选页与面试页下拉使用。"""
    # ↓ 逐个岗位构造。
    items = [role_payload(role) for role in ROLES]
    # ↓ 统计每个岗位的示例简历数。
    for item in items:
        # ↓ 计数。
        item["sample_count"] = len([resume for resume in RESUME_SAMPLES if resume.get("role_id") == item["id"]])
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/samples")
@login_required
def list_samples():
    """返回内置示例简历全文，前端可一键填入文本框。"""
    # ↓ 组装列表。
    items = [{
        "id": resume.get("id", ""),
        "name_en": resume.get("name_en", ""),
        "name_zh": resume.get("name_zh", ""),
        "role_id": resume.get("role_id", ""),
        "strength": resume.get("strength", "moderate"),
        "label_en": resume.get("label_en", ""),
        "label_zh": resume.get("label_zh", ""),
        "text": resume.get("text", ""),
    } for resume in RESUME_SAMPLES]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


# ------------------------------ 路由：解析与打分 ------------------------------


def _text_from_request(data: dict) -> str:
    """从请求体里取简历文本：支持直接粘贴 text，或上传文件的 stored_name。"""
    # ↓ 直接文本优先。
    text = str(data.get("text", "") or "")
    # ↓ 没有文本时尝试读取上传文件。
    if not text.strip():
        # ↓ 存储名。
        stored_name = str(data.get("stored_name", "") or "").strip()
        # ↓ 有存储名才读取。
        if stored_name:
            # ↓ 抽取文本。
            text = extract_document_text(stored_name)
    # ↓ 截断到 30000 字，防止超长文本拖慢 TF-IDF。
    return text[:30000]


@bp.post("/parse-resume")
@login_required
def parse_resume():
    """解析简历文本或上传文件，返回技能、年限、学历、姓名与证据。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 取文本。
    text = _text_from_request(data)
    # ↓ 必须有内容。
    if len(text.strip()) < 20:
        # ↓ 返回错误，提示用户粘贴文本或上传可解析的文件。
        return jsonify({"ok": False, "error": "empty",
                        "message": "Please paste resume text or upload a readable PDF/DOCX/TXT file."}), 400
    # ↓ 解析。
    parsed = parse_resume_text(text)
    # ↓ 审计。
    db.write_audit("hire.parse_resume", "chars=" + str(len(text)))
    # ↓ 返回；同时回传完整文本，前端可继续编辑并用于后续评分。
    return jsonify({"ok": True, "parsed": parsed, "chars": len(text), "text": text, "text_preview": text[:200]})


@bp.post("/score")
@login_required
def score_candidate():
    """解析简历、计算岗位匹配并保存候选人记录。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 岗位 id。
    role_id = str(data.get("role_id", "") or "").strip()
    # ↓ 岗位必须存在。
    if role_id and role_id not in ROLE_MAP:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "bad_role", "message": "Unknown role id."}), 400
    # ↓ 未指定岗位时用第一个。
    role_id = role_id or (ROLES[0]["id"] if ROLES else "")
    # ↓ 简历文本。
    text = _text_from_request(data)
    # ↓ 内容校验。
    if len(text.strip()) < 20:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "empty", "message": "Please provide a resume first."}), 400
    # ↓ JD。
    jd_text = str(data.get("jd", "") or "")[:12000]
    # ↓ 姓名。
    name = str(data.get("name", "") or "").strip()[:80]
    # ↓ 打分。
    result = score_resume(text, role_id, jd_text, name)
    # ↓ 组装要持久化的 JSON。
    payload = {
        "parsed": result["parsed"],
        "fit": result["fit"],
        "gaps": result["gaps"],
        "evidence": result["evidence"],
        "required_skills": result["required_skills"],
        "preferred_skills": result["preferred_skills"],
    }
    # ↓ 写入候选人。
    candidate_id = db.execute(
        "INSERT INTO candidates(user_id, name, role_id, resume_text, parsed_json, fit_score, fit_prob, verdict, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (g.user["id"], result["candidate_name"], role_id, text, json.dumps(payload, ensure_ascii=False),
         result["fit"]["score"], result["fit"]["probability"], result["fit"]["verdict"], db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("hire.score",
                   "candidate=" + str(candidate_id) + " role=" + role_id + " verdict=" + result["fit"]["verdict"])
    # ↓ 返回结果与候选人 id。
    return jsonify({"ok": True, "candidate_id": candidate_id, "result": result, "created_at": db.now_iso()})


# ------------------------------ 路由：面试流程 ------------------------------


@bp.post("/interviews/start")
@login_required
def start_interview():
    """开始一场自适应面试：可复用已评分候选人，也可现场解析新简历。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 岗位 id。
    role_id = str(data.get("role_id", "") or "").strip()
    # ↓ 候选人 id。
    candidate_id = int(data.get("candidate_id", 0) or 0)
    # ↓ 计划轮数：4 到 8，默认 6。
    rounds = int(_clip(int(data.get("rounds", 6) or 6), 4, 8))
    # ↓ 候选人行。
    candidate = None
    # ↓ 有候选人 id 时校验归属。
    if candidate_id:
        # ↓ 读取。
        candidate = _owned_candidate(candidate_id)
        # ↓ 不存在。
        if not candidate:
            # ↓ 返回 404。
            return jsonify({"ok": False, "error": "not_found", "message": "Candidate not found."}), 404
        # ↓ 未指定岗位时沿用候选人的岗位。
        role_id = role_id or candidate["role_id"]
    # ↓ 没有候选人则要求提供简历，现场解析并保存。
    if not candidate:
        # ↓ 取文本。
        text = _text_from_request(data)
        # ↓ 校验。
        if len(text.strip()) < 20:
            # ↓ 返回错误。
            return jsonify({"ok": False, "error": "empty", "message": "Choose a candidate or provide a resume."}), 400
        # ↓ 未指定岗位时用第一个。
        role_id = role_id or (ROLES[0]["id"] if ROLES else "")
        # ↓ JD。
        jd_text = str(data.get("jd", "") or "")[:12000]
        # ↓ 姓名。
        name = str(data.get("name", "") or "").strip()[:80]
        # ↓ 打分。
        result = score_resume(text, role_id, jd_text, name)
        # ↓ 保存候选人。
        new_id = db.execute(
            "INSERT INTO candidates(user_id, name, role_id, resume_text, parsed_json, fit_score, fit_prob, verdict, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (g.user["id"], result["candidate_name"], role_id, text, json.dumps(
                {"parsed": result["parsed"], "fit": result["fit"], "gaps": result["gaps"],
                 "evidence": result["evidence"], "required_skills": result["required_skills"],
                 "preferred_skills": result["preferred_skills"]}, ensure_ascii=False), result["fit"]["score"],
             result["fit"]["probability"], result["fit"]["verdict"], db.now_iso()),
        )
        # ↓ 读取候选人行。
        candidate = db.query("SELECT * FROM candidates WHERE id = ?", (new_id,), one=True)
    # ↓ 岗位校验。
    if role_id not in ROLE_MAP:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "bad_role", "message": "Unknown role id."}), 400
    # ↓ 匹配概率。
    fit_prob = float(candidate.get("fit_prob", 0.5))
    # ↓ 初始能力：与种子数据、EAP 先验使用同一映射，保证前后一致。
    theta = initial_ability(fit_prob)
    # ↓ 能力历史第一项。
    history = [{"round": 0, "theta": round(theta, 4), "se": 0.0}]
    # ↓ 插入面试。
    interview_id = db.execute(
        "INSERT INTO interviews(user_id, candidate_id, role_id, status, rounds_planned, rounds_done, ability, ability_history_json, asked_json, current_question_id, fit_prob, report_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], int(candidate["id"]), role_id, "active", rounds, 0, theta,
         json.dumps(history, ensure_ascii=False), "[]", "", fit_prob, "{}", db.now_iso(), db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("hire.interview_start", "interview=" + str(interview_id) + " candidate=" + str(candidate["id"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "interview_id": interview_id,
        "candidate": _candidate_payload(candidate),
        "role": role_payload(ROLE_MAP[role_id]),
        "ability": round(theta, 4),
        "rounds_planned": rounds,
    })


@bp.get("/interviews/<int:interview_id>")
@login_required
def get_interview(interview_id: int):
    """返回面试状态、问答记录、当前待答题目与报告。"""
    # ↓ 校验归属。
    interview = _owned_interview(interview_id)
    # ↓ 不存在。
    if not interview:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Interview not found."}), 404
    # ↓ 候选人。
    candidate = db.query("SELECT * FROM candidates WHERE id = ?", (int(interview["candidate_id"]),), one=True)
    # ↓ 回答记录。
    answer_rows = db.query("SELECT * FROM answers WHERE interview_id = ? ORDER BY round_no", (interview_id,))
    # ↓ 组装问答：每轮包含题目、回答与反馈。
    rounds = []
    # ↓ 遍历回答。
    for row in answer_rows:
        # ↓ 题目。
        question = QUESTION_MAP.get(row["question_id"], {})
        # ↓ 追加。
        rounds.append({
            "round": int(row["round_no"]),
            "question": _public_question(question, include_answer=True),
            "answer": row["answer_text"],
            "score": round(float(row["score"]), 4),
            "score_pct": round(float(row["score"]) * 100, 1),
            "correct": bool(row["correct"]),
            "matched": _json_or([], row["matched_json"]),
            "missing": _json_or([], row["missing_json"]),
            "feedback_en": row["feedback_en"],
            "feedback_zh": row["feedback_zh"],
            "ability_after": round(float(row["ability_after"]), 4),
            "created_at": row["created_at"],
        })
    # ↓ 当前待答题目。
    current_question = None
    # ↓ 有 current_question_id 才返回，且不包含答案。
    if interview.get("current_question_id"):
        # ↓ 题目。
        question = QUESTION_MAP.get(interview["current_question_id"])
        # ↓ 存在才公开。
        if question:
            # ↓ 构造。
            current_question = _public_question(question)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "interview": _interview_payload(interview),
        "candidate": _candidate_payload(candidate) if candidate else None,
        "rounds": rounds,
        "current_question": current_question,
        "ability": round(float(interview["ability"]), 4),
        "ability_pct": round(_clip((float(interview["ability"]) + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1),
    })


@bp.post("/interviews/<int:interview_id>/next")
@login_required
def next_question(interview_id: int):
    """返回下一道自适应题目；如果上一题还没回答则原样重发。"""
    # ↓ 校验归属。
    interview = _owned_interview(interview_id)
    # ↓ 不存在。
    if not interview:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Interview not found."}), 404
    # ↓ 已结束。
    if interview.get("status") == "finished":
        # ↓ 返回报告。
        return jsonify({"ok": True, "done": True, "finished": True, "interview": _interview_payload(interview)})
    # ↓ 上一题未答：重发，避免刷新页面丢掉题目。
    if interview.get("current_question_id"):
        # ↓ 题目。
        question = QUESTION_MAP.get(interview["current_question_id"])
        # ↓ 存在则返回。
        if question:
            # ↓ 返回。
            return jsonify({
                "ok": True,
                "question": _public_question(question),
                "round": int(interview["rounds_done"]) + 1,
                "rounds_planned": int(interview["rounds_planned"]),
                "rounds_done": int(interview["rounds_done"]),
                "ability": round(float(interview["ability"]), 4),
                "ability_pct": round(_clip((float(interview["ability"]) + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1),
                "reused": True,
                "done": False,
            })
    # ↓ 已达计划轮数。
    if int(interview["rounds_done"]) >= int(interview["rounds_planned"]):
        # ↓ 返回完成标记。
        return jsonify({"ok": True, "done": True, "finished": False, "rounds_done": int(interview["rounds_done"]),
                        "rounds_planned": int(interview["rounds_planned"]),
                        "message": "All planned rounds are complete. Call finish to generate the report."})
    # ↓ 候选人。
    candidate = db.query("SELECT * FROM candidates WHERE id = ?", (int(interview["candidate_id"]),), one=True)
    # ↓ 能力。
    theta = float(interview["ability"])
    # ↓ 选题。
    question, meta = _select_question(interview, theta, candidate)
    # ↓ 没有题目：提前结束。
    if not question:
        # ↓ 返回完成标记。
        return jsonify(
            {"ok": True, "done": True, "finished": False, "message": "No more questions are available for this role."})
    # ↓ 已问列表。
    asked = _json_or([], interview["asked_json"])
    # ↓ 追加新题。
    asked.append(question["id"])
    # ↓ 写入当前题与已问列表。
    db.execute(
        "UPDATE interviews SET asked_json = ?, current_question_id = ?, updated_at = ? WHERE id = ?",
        (json.dumps(asked, ensure_ascii=False), question["id"], db.now_iso(), interview_id),
    )
    # ↓ 返回题目与选题解释。
    return jsonify({
        "ok": True,
        "question": _public_question(question),
        "round": int(interview["rounds_done"]) + 1,
        "rounds_planned": int(interview["rounds_planned"]),
        "rounds_done": int(interview["rounds_done"]),
        "ability": round(theta, 4),
        "ability_pct": round(_clip((theta + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1),
        "selection": meta,
        "done": False,
    })


@bp.post("/interviews/<int:interview_id>/answer")
@login_required
def submit_answer(interview_id: int):
    """提交一条回答：打分、给出反馈、更新 IRT 能力。"""
    # ↓ 校验归属。
    interview = _owned_interview(interview_id)
    # ↓ 不存在。
    if not interview:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Interview not found."}), 404
    # ↓ 已结束拒绝。
    if interview.get("status") == "finished":
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "finished", "message": "This interview is already finished."}), 400
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 回答文本。
    answer_text = str(data.get("answer", "") or "").strip()[:6000]
    # ↓ 题目 id。
    question_id = str(data.get("question_id", "") or "") or interview.get("current_question_id", "")
    # ↓ 必须是当前题，防止前端状态错乱重复计分。
    if not interview.get("current_question_id") or question_id != interview["current_question_id"]:
        # ↓ 返回冲突。
        return jsonify({"ok": False, "error": "not_current",
                        "message": "This is not the current question. Load the next question first."}), 409
    # ↓ 空回答拒绝。
    if not answer_text:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "empty", "message": "Please write an answer before submitting."}), 400
    # ↓ 题目。
    question = QUESTION_MAP.get(question_id)
    # ↓ 题目不存在。
    if not question:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "bad_question", "message": "Unknown question."}), 400
    # ↓ 打分。
    result = score_answer(question, answer_text)
    # ↓ 历史回答。
    history_rows = db.query("SELECT question_id, correct FROM answers WHERE interview_id = ? ORDER BY round_no",
                            (interview_id,))
    # ↓ 构造 IRT 作答记录。
    responses = []
    # ↓ 历史记录。
    for row in history_rows:
        # ↓ 参数。
        a, b = _item_params(row["question_id"])
        # ↓ 追加。
        responses.append((a, b, int(row["correct"])))
    # ↓ 加入本次回答。
    new_a, new_b = _item_params(question_id)
    # ↓ 追加。
    responses.append((new_a, new_b, 1 if result["correct"] else 0))
    # ↓ 能力更新：先验均值取本场面试的初始能力（由简历匹配得到）。
    ability, ability_se = ability_estimate(responses, initial_ability(float(interview.get("fit_prob", 0.5))))
    # ↓ 更新前的能力。
    previous_ability = float(interview["ability"])
    # ↓ 轮次。
    round_no = int(interview["rounds_done"]) + 1
    # ↓ 保存回答。
    db.execute(
        "INSERT INTO answers(interview_id, question_id, round_no, answer_text, score, correct, matched_json, missing_json, feedback_en, feedback_zh, ability_after, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (interview_id, question_id, round_no, answer_text, result["score"], 1 if result["correct"] else 0,
         json.dumps(result["matched"], ensure_ascii=False), json.dumps(result["missing"], ensure_ascii=False),
         result["feedback_en"], result["feedback_zh"], ability, db.now_iso()),
    )
    # ↓ 能力历史。
    history = _json_or([], interview["ability_history_json"])
    # ↓ 追加。
    history.append({"round": round_no, "theta": ability, "se": ability_se})
    # ↓ 更新面试：能力、进度、清空当前题。
    db.execute(
        "UPDATE interviews SET ability = ?, rounds_done = ?, ability_history_json = ?, current_question_id = '', updated_at = ? WHERE id = ?",
        (ability, round_no, json.dumps(history, ensure_ascii=False), db.now_iso(), interview_id),
    )
    # ↓ 审计。
    db.write_audit("hire.answer",
                   "interview=" + str(interview_id) + " q=" + question_id + " score=" + str(result["score"]))
    # ↓ 返回反馈与能力变化。
    return jsonify({
        "ok": True,
        "question": _public_question(question, include_answer=True),
        "round": round_no,
        "rounds_done": round_no,
        "rounds_planned": int(interview["rounds_planned"]),
        "score": result,
        "ability": {"previous": round(previous_ability, 4), "theta": round(ability, 4),
                    "delta": round(ability - previous_ability, 4), "se": round(ability_se, 4),
                    "pct": round(_clip((ability + 3.0) / 6.0 * 100.0, 0.0, 100.0), 1)},
        "done": round_no >= int(interview["rounds_planned"]),
    })


@bp.post("/interviews/<int:interview_id>/finish")
@login_required
def finish_interview(interview_id: int):
    """结束面试并生成最终评估报告（重复调用返回同一份报告）。"""
    # ↓ 校验归属。
    interview = _owned_interview(interview_id)
    # ↓ 不存在。
    if not interview:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Interview not found."}), 404
    # ↓ 已有报告直接返回。
    existing = _json_or({}, interview.get("report_json", "{}"))
    # ↓ 有内容则复用。
    if existing:
        # ↓ 返回。
        return jsonify({"ok": True, "report": existing, "interview": _interview_payload(interview)})
    # ↓ 回答记录。
    answer_rows = db.query("SELECT * FROM answers WHERE interview_id = ? ORDER BY round_no", (interview_id,))
    # ↓ 至少答一题才能生成报告。
    if not answer_rows:
        # ↓ 返回错误。
        return jsonify(
            {"ok": False, "error": "no_answers", "message": "Answer at least one question before finishing."}), 400
    # ↓ 候选人。
    candidate = db.query("SELECT * FROM candidates WHERE id = ?", (int(interview["candidate_id"]),), one=True)
    # ↓ 生成报告。
    report = compute_report(interview, candidate or {}, answer_rows)
    # ↓ 写库。
    db.execute(
        "UPDATE interviews SET status = 'finished', report_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(report, ensure_ascii=False), db.now_iso(), interview_id),
    )
    # ↓ 审计。
    db.write_audit("hire.interview_finish", "interview=" + str(interview_id) + " score=" + str(report["score"]))
    # ↓ 重新读取面试，返回最新状态。
    updated = _owned_interview(interview_id)
    # ↓ 返回。
    return jsonify({"ok": True, "report": report, "interview": _interview_payload(updated or interview)})


# ------------------------------ 路由：候选人管理 ------------------------------


@bp.get("/candidates")
@login_required
def list_candidates():
    """列出候选人；管理员可加 all=1 查看全部。"""
    # ↓ 管理员查看全部。
    if g.user["role"] == "admin" and request.args.get("all") == "1":
        # ↓ 查询全部。
        rows = db.query("SELECT * FROM candidates ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 查询自己的。
        rows = db.query("SELECT * FROM candidates WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 组装列表。
    items = []
    # ↓ 逐行。
    for row in rows:
        # ↓ 基础结构。
        item = _candidate_payload(row)
        # ↓ 最近一场已完成的面试。
        latest = db.query(
            "SELECT * FROM interviews WHERE candidate_id = ? AND status = 'finished' ORDER BY id DESC LIMIT 1",
            (int(row["id"]),), one=True)
        # ↓ 有报告时附上摘要。
        if latest:
            # ↓ 报告。
            report = _json_or({}, latest.get("report_json", "{}"))
            # ↓ 附加。
            item["interview"] = {
                "id": int(latest["id"]),
                "score": report.get("score", 0),
                "level": report.get("level", ""),
                "level_label": report.get("level_label", {}),
                "ability": report.get("ability", 0),
                "rounds": report.get("rounds", 0),
            }
        else:
            # ↓ 没有已完成面试。
            item["interview"] = None
        # ↓ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/candidates/<int:candidate_id>")
@login_required
def get_candidate(candidate_id: int):
    """返回候选人详情及其全部面试摘要。"""
    # ↓ 校验归属。
    row = _owned_candidate(candidate_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Candidate not found."}), 404
    # ↓ 基础结构。
    payload = _candidate_payload(row)
    # ↓ 面试列表。
    interviews = db.query("SELECT * FROM interviews WHERE candidate_id = ? ORDER BY id DESC", (candidate_id,))
    # ↓ 组装摘要。
    items = []
    # ↓ 逐场。
    for interview in interviews:
        # ↓ 报告。
        report = _json_or({}, interview.get("report_json", "{}"))
        # ↓ 追加。
        items.append({
            "id": int(interview["id"]),
            "status": interview["status"],
            "rounds_planned": int(interview["rounds_planned"]),
            "rounds_done": int(interview["rounds_done"]),
            "ability": round(float(interview["ability"]), 3),
            "score": report.get("score"),
            "level": report.get("level"),
            "level_label": report.get("level_label", {}),
            "created_at": interview["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "candidate": payload, "interviews": items, "resume_text": row.get("resume_text", "")})


@bp.delete("/candidates/<int:candidate_id>")
@login_required
def delete_candidate(candidate_id: int):
    """删除候选人及其所有面试与回答（管理员可删任意候选人）。"""
    # ↓ 校验归属。
    row = _owned_candidate(candidate_id)
    # ↓ 不存在。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Candidate not found."}), 404
    # ↓ 先取面试 id。
    interview_rows = db.query("SELECT id FROM interviews WHERE candidate_id = ?", (candidate_id,))
    # ↓ 逐个删除回答与面试。
    for interview in interview_rows:
        # ↓ 删除回答。
        db.execute("DELETE FROM answers WHERE interview_id = ?", (int(interview["id"]),))
        # ↓ 删除面试。
        db.execute("DELETE FROM interviews WHERE id = ?", (int(interview["id"]),))
    # ↓ 删除候选人。
    db.execute("DELETE FROM candidates WHERE id = ?", (candidate_id,))
    # ↓ 审计。
    db.write_audit("hire.candidate_delete", "candidate=" + str(candidate_id))
    # ↓ 返回。
    return jsonify({"ok": True, "deleted": candidate_id})


@bp.post("/compare")
@login_required
def compare_candidates():
    """按候选人 id 列表对比匹配分与面试表现。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ id 列表。
    ids = data.get("ids") or []
    # ↓ 至少两个。
    if not isinstance(ids, list) or len(ids) < 2:
        # ↓ 返回错误。
        return jsonify({"ok": False, "error": "need_two", "message": "Select at least two candidates to compare."}), 400
    # ↓ 最多 6 个，避免表格过宽。
    ids = [int(item) for item in ids[:6]]
    # ↓ 结果。
    items = []
    # ↓ 逐个读取。
    for candidate_id in ids:
        # ↓ 校验归属。
        row = _owned_candidate(candidate_id)
        # ↓ 跳过无权或不存在的。
        if not row:
            # ↓ 继续。
            continue
        # ↓ 基础结构。
        base = _candidate_payload(row)
        # ↓ 最近一场已完成面试。
        latest = db.query(
            "SELECT * FROM interviews WHERE candidate_id = ? AND status = 'finished' ORDER BY id DESC LIMIT 1",
            (candidate_id,), one=True)
        # ↓ 报告。
        report = _json_or({}, latest.get("report_json", "{}")) if latest else {}
        # ↓ 汇总指标。
        items.append({
            "candidate_id": candidate_id,
            "name": base["name"],
            "role": base["role"],
            "fit_score": base["fit_score"],
            "fit_prob": base["fit_prob"],
            "verdict": base["verdict"],
            "verdict_label": base["verdict_label"],
            "final_score": report.get("score"),
            "level": report.get("level", ""),
            "level_label": report.get("level_label", {}),
            "ability": report.get("ability"),
            "ability_pct": report.get("ability_pct"),
            "answer_avg": report.get("answer_avg"),
            "correct_rate": report.get("correct_rate"),
            "rounds": report.get("rounds", 0),
            "topics": report.get("topics", []),
            "gaps": base.get("gaps", {}).get("required_missing", []),
        })
    # ↓ 不足两个有效候选人。
    if len(items) < 2:
        # ↓ 返回错误。
        return jsonify(
            {"ok": False, "error": "need_two", "message": "At least two accessible candidates are required."}), 400
    # ↓ 找出最佳匹配、最佳面试、最佳能力。
    best_fit = max(items, key=lambda item: item["fit_score"])
    # ↓ 有最终分的才参与比较；没有面试记录记 -1。
    best_interview = max(items, key=lambda item: (item["final_score"] if item["final_score"] is not None else -1))
    # ↓ 最佳能力。
    best_ability = max(items, key=lambda item: (item["ability"] if item["ability"] is not None else -999))
    # ↓ 综合最佳：优先最终分，其次匹配分。
    best_overall = max(items,
                       key=lambda item: (item["final_score"] if item["final_score"] is not None else item["fit_score"]))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "items": items,
        "best": {
            "overall": best_overall["candidate_id"],
            "fit": best_fit["candidate_id"],
            "interview": best_interview["candidate_id"],
            "ability": best_ability["candidate_id"],
        },
    })


# ------------------------------ 路由：统计与模型 ------------------------------


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的筛选与面试统计，供筛选页顶部卡片与候选人页展示。"""
    # ↓ 管理员 all=1 时统计全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 条件。
    where = "" if show_all else " WHERE user_id = ?"
    # ↓ 参数。
    params = [] if show_all else [g.user["id"]]
    # ↓ 候选人数。
    total_candidates = db.query("SELECT COUNT(*) AS c FROM candidates" + where, params, one=True)["c"]
    # ↓ 面试场数。
    total_interviews = db.query("SELECT COUNT(*) AS c FROM interviews" + where, params, one=True)["c"]
    # ↓ 已完成场数。
    finished = db.query("SELECT COUNT(*) AS c FROM interviews" + (
        where + " AND status='finished'" if where else " WHERE status='finished'"), params, one=True)["c"]
    # ↓ 平均匹配分。
    avg_fit_row = db.query("SELECT AVG(fit_score) AS a FROM candidates" + where, params, one=True)
    # ↓ 平均匹配分转浮点。
    avg_fit = round(float(avg_fit_row["a"] or 0), 1)
    # ↓ 已完成报告。
    finished_rows = db.query("SELECT report_json, role_id FROM interviews" + (
        where + " AND status='finished'" if where else " WHERE status='finished'"), params)
    # ↓ 报告分数列表。
    scores = []
    # ↓ 按岗位统计。
    role_counts = {}
    # ↓ 逐份报告。
    for row in finished_rows:
        # ↓ 解析。
        report = _json_or({}, row.get("report_json", "{}"))
        # ↓ 有分数则收集。
        if report.get("score") is not None:
            # ↓ 追加。
            scores.append(float(report["score"]))
        # ↓ 岗位计数。
        role_counts[row.get("role_id", "")] = role_counts.get(row.get("role_id", ""), 0) + 1
    # ↓ 平均面试分。
    avg_report = round(float(np.mean(scores)), 1) if scores else 0.0
    # ↓ 结论分布。
    verdict_rows = db.query("SELECT verdict, COUNT(*) AS c FROM candidates" + where + " GROUP BY verdict", params)
    # ↓ 岗位分布。
    role_rows = db.query("SELECT role_id, COUNT(*) AS c FROM candidates" + where + " GROUP BY role_id", params)
    # ↓ 最近候选人。
    recent = db.query(
        "SELECT id, name, role_id, fit_score, verdict, created_at FROM candidates" + where + " ORDER BY id DESC LIMIT 5",
        params)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "candidates": int(total_candidates),
        "interviews": int(total_interviews),
        "finished_interviews": int(finished),
        "avg_fit": avg_fit,
        "avg_report": avg_report,
        "verdicts": [
            {"verdict": row["verdict"], "label": VERDICT_LABELS.get(row["verdict"], {}), "count": int(row["c"])} for row
            in verdict_rows],
        "roles": [{"role_id": row["role_id"], "count": int(row["c"])} for row in role_rows],
        "recent": [dict(row) for row in recent],
        "finished_by_role": role_counts,
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：匹配指标、IRT 校准误差、能力估计验证、路由树准确率与题库分布。"""
    # ↓ 主题分布。
    topic_counts = {}
    # ↓ 难度分布。
    difficulty_counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    # ↓ 逐题统计。
    for question in QUESTIONS:
        # ↓ 主题。
        topic = question.get("topic", "cs")
        # ↓ 累加。
        topic_counts[topic] = topic_counts.get(topic, 0) + 1
        # ↓ 难度。
        difficulty = int(question.get("difficulty", 3))
        # ↓ 累加。
        difficulty_counts[difficulty] = difficulty_counts.get(difficulty, 0) + 1
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "app": {"name": "HireLoop", "title_en": "Resume Screen & Interview", "title_zh": "简历筛选与面试模拟官"},
        "fit": {
            "algorithm": "TF-IDF cosine + logistic regression",
            "ready": bool(FIT_READY),
            "features": FIT_MODEL.get("features", []),
            "metrics": FIT_MODEL.get("metrics", {}),
            "samples": FIT_MODEL.get("samples", 0),
            "coefficients": FIT_COEF.tolist() if FIT_READY else [],
            "intercept": FIT_INTERCEPT.tolist() if FIT_READY else [],
            "tfidf_vocab": len(RUNTIME_TFIDF.vocab),
        },
        "irt": {
            "algorithm": "2PL logistic IRT + EAP ability estimation",
            "questions_calibrated": len(ITEM_PARAMS),
            "metrics": IRT_MODEL.get("metrics", {}),
            "grid_points": int(len(ABILITY_GRID)),
            "prior_sd": PRIOR_SD,
            "items": {qid: {"a": round(float(item.get("a", 1.2)), 3), "b": round(float(item.get("b", 0.0)), 3),
                            "difficulty": int(item.get("difficulty", 3))} for qid, item in ITEM_PARAMS.items()},
        },
        "routing": {
            "algorithm": "CART decision tree + Fisher information",
            "ready": bool(ROUTE_TREE),
            "accuracy": ROUTE_MODEL.get("accuracy", 0),
            "features": ROUTE_MODEL.get("features", []),
            "importance": ROUTE_MODEL.get("importance", []),
        },
        "answer_scoring": {
            "algorithm": "keyword coverage + TF-IDF / LSA cosine similarity",
            "lsa_components": int(ANSWER_LSA.n_components),
            "reference_documents": len(ANSWER_DOCS),
        },
        "questions": {
            "total": len(QUESTIONS),
            "by_topic": topic_counts,
            "by_difficulty": {str(key): value for key, value in difficulty_counts.items()},
        },
        "corpus_documents": len(CORPUS_DOCS),
        "trained_at": {"fit": FIT_MODEL.get("trained_at", ""), "irt": IRT_MODEL.get("trained_at", ""),
                       "routing": ROUTE_MODEL.get("trained_at", "")},
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全局候选人、面试与用户使用情况（仅管理员）。"""
    # ↓ 角色校验。
    if g.user["role"] != "admin":
        # ↓ 返回 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 用户数。
    users = db.query("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    # ↓ 候选人数。
    candidates = db.query("SELECT COUNT(*) AS c FROM candidates", one=True)["c"]
    # ↓ 面试场数。
    interviews = db.query("SELECT COUNT(*) AS c FROM interviews", one=True)["c"]
    # ↓ 完成场数。
    finished = db.query("SELECT COUNT(*) AS c FROM interviews WHERE status='finished'", one=True)["c"]
    # ↓ 平均匹配分。
    avg_fit = db.query("SELECT AVG(fit_score) AS a FROM candidates", one=True)["a"] or 0
    # ↓ 按岗位统计。
    role_rows = db.query(
        "SELECT role_id, COUNT(*) AS c, AVG(fit_score) AS avg_fit FROM candidates GROUP BY role_id ORDER BY c DESC")
    # ↓ 最近面试。
    recent = db.query(
        "SELECT i.id, i.status, i.rounds_done, i.rounds_planned, i.ability, i.created_at, c.name AS candidate_name, c.role_id, u.username FROM interviews i LEFT JOIN candidates c ON c.id = i.candidate_id LEFT JOIN users u ON u.id = i.user_id ORDER BY i.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "users": int(users),
        "candidates": int(candidates),
        "interviews": int(interviews),
        "finished": int(finished),
        "avg_fit": round(float(avg_fit), 1),
        "by_role": [{"role_id": row["role_id"], "count": int(row["c"]), "avg_fit": round(float(row["avg_fit"] or 0), 1)}
                    for row in role_rows],
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
