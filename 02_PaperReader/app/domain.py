# -*- coding: utf-8 -*-
# ↑ 统一 UTF-8 编码，保证中文注释、论文里的破折号与公式符号在所有 Windows 版本上都不乱码。
"""
domain.py —— 学术论文阅读助手的业务后端。

核心流程（与前端“阅读工作台”一一对应）：
1. 接收粘贴文本、上传的 txt/md 文件或内置示例论文；
2. 用规则 + 章节别名表把论文切成章节，并推断每章的角色（摘要/引言/方法/实验…）；
3. 用 TF-IDF 计算章节关键词，用 LSA（截断 SVD）把章节聚成潜在主题；
4. 用 TextRank（PageRank 思想）给句子排序，结合贡献线索词抽取“核心贡献”；
5. 用方法线索把这句子分到 数据/模型/训练/推理/评测 五个阶段，形成方法脉络；
6. 用检索 + 模板 + 字符级 N-gram 语言模型重排候选句，生成中英双语通俗摘要；
7. 把主题、关键词、证据组装成可交互思维导图；
8. 提供论文库的新增/列表/详情/重命名/删除/导出、统计与模型信息、管理端总览。

所有接口位于 /api/domain 下，除健康检查外都要求登录；每条论文记录都做归属校验，
普通用户只能访问自己的论文，管理员可以查看全部。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值：让 Python 3.12 导入本模块时更快，也避免类型循环引用。

import json  # ↑ 读写模型、分析结果与请求体中的 JSON 字段。
import logging  # ↑ 种子阶段写警告，便于排查“示例论文分析失败”。
import math  # ↑ 计算 IDF、困惑度和归一化分数。
import os  # ↑ 拼接 data_seed / models / uploads 路径。
import re  # ↑ 章节标题、贡献线索词、文件名清洗都依赖正则。
import unicodedata  # ↑ 统一全角/半角字符，避免“摘要”与“摘要 ”被当成不同标题。
from collections import Counter  # ↑ 统计章节内词频，用于 TF-IDF 与词频的混合打分。

import numpy as np  # ↑ LSA/SVD、TextRank 与分数归一化都使用 NumPy。

from flask import Blueprint, Response, g, jsonify, request  # ↑ Flask 路由、下载响应、当前用户与请求对象。

from . import config, db, llm, meta  # ↑ 路径、数据层、离线语言模型与项目常量。
from .auth import login_required  # ↑ 登录校验装饰器：业务接口默认要求有效令牌。
from .core import ml, nlp  # ↑ 平台自带算法库：LSA（SVD）、TF-IDF、TextRank、字符级 N-gram。

# ↓ 业务蓝图：所有领域接口以 /api/domain 开头，避免与平台接口冲突。
bp = Blueprint("paper_reader", __name__, url_prefix="/api/domain")

# ↓ 模块日志器：种子阶段分析失败时记录原因，而不是让整个应用无法启动。
LOGGER = logging.getLogger("paper_reader")


# ============================================================================
# 一、只读资源加载：章节别名、术语表、示例论文、离线模型
# ============================================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或格式错误时返回默认值，保证应用总能启动。"""
    # ↓ try 包裹整个读取过程，任何异常都退化为默认值。
    try:
        # ↓ 使用 UTF-8 读取，with 语法保证文件句柄自动关闭。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ json.load 把文本解析为 Python 对象。
            return json.load(fh)
    except Exception:
        # ↓ 失败时返回调用方给的默认值，避免启动期直接抛异常。
        return default


# ↓ 示例论文：包含标题、作者、摘要、正文与“期望关键词”（用于训练脚本评估抽取质量）。
SAMPLE_PAPERS = _load_json(os.path.join(config.SEED_DIR, "sample_papers.json"), [])
# ↓ 按 key 建立索引，前端传 sample_key 时可以 O(1) 找到论文。
SAMPLE_BY_KEY = {str(item.get("key")): item for item in SAMPLE_PAPERS if isinstance(item, dict)}
# ↓ 领域术语表：英文术语 → 中文译名、通俗解释、类别；用于双语思维导图与摘要。
GLOSSARY_RAW = _load_json(os.path.join(config.SEED_DIR, "glossary.json"), {})
# ↓ 章节结构配置：aliases 是标题别名，roles 是角色说明与权重。
SECTION_CONFIG = _load_json(os.path.join(config.SEED_DIR, "section_roles.json"), {})
# ↓ 标题别名表：例如 "related work" → "related"，用于判断章节角色。
SECTION_ALIASES = {str(k).lower(): str(v) for k, v in (SECTION_CONFIG.get("aliases") or {}).items()}
# ↓ 角色元信息：中文名、排序、权重、中英文说明。
ROLE_INFO = SECTION_CONFIG.get("roles") or {}
# ↓ 已经训练好的全局 LSA 模型（由 ml/train_paper_reader.py 生成，缺失时退化为在线拟合）。
GLOBAL_MODEL = _load_json(os.path.join(config.MODEL_DIR, "paper_lsa.json"), {})
# ↓ 模型评估元数据：语料规模、困惑度、关键词命中率等，展示在“方法地图”页。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "model_meta.json"), {})

# ↓ 把术语表的键统一成小写，查询时不区分大小写。
GLOSSARY = {str(k).lower(): v for k, v in GLOSSARY_RAW.items() if isinstance(v, dict)}
# ↓ 关键词黑名单：虚词、常见动词、论文套话；它们频率高但不携带主题信息。
KEYWORD_BLACKLIST = {
    "which", "when", "where", "while", "what", "who", "whom", "whose", "why", "how",
    "this", "that", "these", "those", "there", "their", "then", "than", "them", "they",
    "our", "your", "its", "has", "have", "had", "does", "did", "doing", "been", "being",
    "would", "could", "should", "may", "might", "must", "shall", "will", "can", "not",
    "yes", "if", "else", "for", "with", "from", "into", "over", "under", "about", "across",
    "after", "before", "between", "during", "through", "because", "although", "though",
    "however", "therefore", "thus", "hence", "also", "such", "same", "other", "another",
    "more", "most", "much", "many", "some", "any", "all", "each", "every", "both",
    "either", "neither", "one", "two", "three", "first", "second", "third", "new",
    "using", "used", "use", "uses", "based", "via", "per", "within", "without", "among",
    "against", "toward", "towards", "upon", "onto", "off", "out", "up", "down", "only",
    "just", "very", "well", "even", "still", "yet", "already", "often", "sometimes",
    "usually", "always", "never", "here", "now", "once", "twice", "again", "further",
    "less", "least", "own", "too", "ask", "asks", "asking", "come", "comes", "coming",
    "turn", "turns", "turning", "select", "selects", "selecting", "determine", "determines",
    "design", "designs", "designed", "control", "controls", "controlled", "provide",
    "provides", "provided", "require", "requires", "required", "allow", "allows",
    "enable", "enables", "enabling", "include", "includes", "including", "consider",
    "considers", "describe", "describes", "described", "refer", "refers", "call", "called",
    "make", "makes", "made", "take", "takes", "taken", "give", "gives", "given", "find",
    "finds", "found", "show", "shows", "shown", "report", "reports", "reported", "observe",
    "observes", "achieve", "achieves", "achieved", "improve", "improves", "improved",
    "increase", "increases", "increased", "reduce", "reduces", "reduced", "propose",
    "proposes", "proposed", "present", "presents", "presented", "introduce", "introduces",
    "introduced", "develop", "develops", "developed", "build", "builds", "built",
    "formulate", "formulates", "focus", "focuses", "focused", "test", "tests", "tested",
    "study", "studies", "studied", "examine", "examines", "examined", "discuss",
    "discusses", "discussed", "suggest", "suggests", "suggested", "remain", "remains",
    "seem", "seems", "appear", "appears", "need", "needs", "needed", "ensure", "ensures",
    "rely", "relies", "lead", "leads", "leading", "reader", "readers", "author", "authors",
    "section", "sections", "figure", "table", "paper", "papers", "result", "results",
    "small", "large", "good", "best", "better", "important", "different", "similar",
    "possible", "likely", "clear", "specific", "general", "main", "key", "real", "full",
    "high", "low", "long", "short", "early", "late", "current", "recent", "future",
    "state", "states", "recover", "recovers", "recovered", "produce", "produces",
    "produced", "emit", "emits", "read", "reads", "measure", "measures", "count",
    "counts", "contain", "contains", "span", "spans", "durable", "asking",
    "system", "systems", "level", "levels", "structure", "structures", "correct",
    "prior", "assumption", "assumptions", "contribution", "contributions", "verification",
    "verify", "verified", "score", "scores", "scoring", "map", "maps", "navigable",
    "practical", "way", "ways", "fraction", "adaptive", "length", "model", "models",
    "family", "candidate", "candidates", "filter", "filters", "filtering", "function",
    "functions", "applied", "advanced", "combine", "combines", "combined", "final",
    "feature", "features", "condition", "conditions", "add", "adds", "adding",
    "compare", "compares", "case", "cases", "distinct", "fall", "falls", "falling",
    "component", "components", "gracefully", "degrades", "degrade", "twelve", "forty",
    "cores", "cpu", "assume", "assumes", "assumed", "steps", "step",
    "excerpt", "compact", "critically", "default", "emphasize", "emphasizes", "family",
    "families", "fragility", "goal", "goals", "idea", "ideas", "interaction", "interactions",
    "whether", "sentence", "sentences", "calibrated", "captures", "consistency",
    "conventions", "greater", "reading", "structural", "structure", "structures",
    "neural", "networks", "network", "framework", "frameworks", "capability", "capabilities",
    "summary", "summaries", "perception", "pitfall", "pitfalls", "practice", "practices",
    "reference", "references", "review", "reviews", "scale", "survey", "surveys", "tool",
    "tools", "acceptable", "available", "brevity", "consistent", "cost", "costs", "factual",
    "finally", "generalize", "number", "success", "time", "times", "noisy", "law", "laws",
    "modeling", "invalid", "difference", "differences", "resulting", "achieves",
    "become", "becomes", "became", "common", "commonly", "credible", "modern", "recipe",
    "recipes", "scientific", "language", "decide", "decides", "decided", "highest",
    "original", "prefer", "prefers", "ranker", "pipeline", "bias",
    "claim", "claims", "student", "students", "rating", "shortest", "text", "texts",
    "heading", "headings", "heuristic", "heuristics", "error", "errors",
    "interpret", "interprets", "interpreted", "interpreting", "involve", "involves",
    "involved", "involving", "limit", "limits", "limited", "limiting", "form", "forms",
    "kind", "kinds", "sort", "sorts", "degree", "degrees", "quality", "qualities",
    "contained", "fact", "facts", "judge", "judged", "judges", "link", "links", "linking",
    "linked", "one", "ones", "rank", "ranks", "ranked", "rerank", "reranks", "reranked",
    "retrieve", "retrieves", "retrieved", "light", "lightweight", "attach", "attaches",
    "attached", "auditability", "audit", "central", "character", "characters", "compression",
    "compress", "corresponding", "correspond", "deliberate", "deliberately", "detect",
    "detects", "detected", "actual", "actually", "answer", "answers", "label", "labels",
    "labeled", "check", "checks", "checked", "coverage", "help", "helps", "helped",
    "short", "shorter", "automatic", "automatically", "local", "vary", "varies", "varied",
    "venue", "venues", "probability", "probabilities", "graduate", "five", "point", "points",
    "participant", "participants", "annotator", "annotators", "annotate", "annotated",
    "comprehension", "display", "displays", "displayed", "click", "clicks", "clicked",
    "create", "creates", "created", "cannot", "expert", "experts", "evaluate", "evaluates",
    "evaluated", "concept", "concepts",
}

# ↓ 按长度降序排列：匹配“symbolic regression”时优先于“regression”，实现最长匹配。
GLOSSARY_TERMS = sorted(GLOSSARY.keys(), key=len, reverse=True)
# ↓ 最高频的通用词：它们几乎出现在每篇论文里，不应进入关键词榜。
GENERIC_TERMS = {
    "paper", "section", "figure", "table", "author", "authors", "study", "work", "approach",
    "method", "methods", "result", "results", "experiment", "experiments", "propose", "proposed",
    "show", "shows", "shown", "using", "used", "based", "also", "however", "therefore", "thus",
    "introduction", "conclusion", "abstract", "background", "related", "dataset", "data",
}

# ↓ 离线引擎：用 data_seed/corpus.json 训练 TF-IDF/BM25 检索器与字符级 N-gram 语言模型。
BRAIN = llm.get_engine("paper_reader", ["corpus.json"])


# ============================================================================
# 二、通用小工具：清洗、分词、词数、术语翻译、分数归一化
# ============================================================================

def _clean_text(text: str) -> str:
    """把用户输入规整成便于分节的文本。"""
    # ↓ 先做 Unicode 规范化：把全角空格/全角括号转成半角，减少标题识别失败。
    text = unicodedata.normalize("NFKC", str(text or ""))
    # ↓ 统一换行符，Windows 的 \r\n 与旧 Mac 的 \r 都变成 \n。
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # ↓ 去掉零宽字符：从 PDF 复制的文本经常夹带它们，会破坏关键词匹配。
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", text)
    # ↓ 把三个以上连续空行压成两个，保留段落感又避免大量空白。
    text = re.sub(r"\n{3,}", "\n\n", text)
    # ↓ 去掉每行末尾的空白，避免标题行因空格被判成“正文”。
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    # ↓ 去掉首尾空白。
    return text.strip()


def _word_count(text: str) -> int:
    """统计词数：英文按单词，中文按字，二者相加近似“阅读量”。"""
    # ↓ 英文/数字单词：至少两个字符，允许下划线、连字符与撇号。
    english = re.findall(r"[A-Za-z0-9][A-Za-z0-9_'\-]*", text or "")
    # ↓ 中文字符逐字计数：中文没有空格，按字统计更接近阅读时长。
    chinese = re.findall(r"[\u4e00-\u9fa5]", text or "")
    # ↓ 返回总数。
    return len(english) + len(chinese)


def _slug(text: str, fallback: str = "node") -> str:
    """把任意文本转成稳定的节点 ID：只保留字母数字，避免 ECharts 重复或非法 ID。"""
    # ↓ 小写并替换所有非字母数字为连字符。
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    # ↓ 为空时使用兜底值，保证 ID 永远合法。
    return slug[:60] or fallback


def _round(value, digits: int = 3) -> float:
    """把 NumPy 标量安全转成 Python float 并保留小数位，避免 JSON 序列化失败。"""
    # ↓ 先转 float；NaN/Inf 统一变成 0，防止前端 ECharts 报错。
    number = float(value or 0.0)
    # ↓ 用 math.isfinite 判断有限值。
    if not math.isfinite(number):
        # ↓ 非有限值返回 0。
        return 0.0
    # ↓ round 后再转 float，保证输出类型稳定。
    return float(round(number, digits))


def _glossary_entry(term: str) -> dict:
    """查询术语表：先精确匹配，再用单复数/连字符变体匹配，最后返回空字典。"""
    # ↓ 统一小写并去掉首尾空白。
    key = str(term or "").lower().strip()
    # ↓ 精确命中直接返回。
    if key in GLOSSARY:
        return GLOSSARY[key]
    # ↓ 把连字符换成空格再试一次（tf-idf 与 tf idf 视为同一术语）。
    alt = key.replace("-", " ").replace("_", " ")
    # ↓ 命中返回。
    if alt in GLOSSARY:
        return GLOSSARY[alt]
    # ↓ 去掉末尾复数 s 再试一次。
    if key.endswith("s") and key[:-1] in GLOSSARY:
        return GLOSSARY[key[:-1]]
    # ↓ 都没命中返回空字典，调用方自行兜底。
    return {}


def _term_zh(term: str) -> str:
    """返回术语中文名；没有收录时返回空串，前端会退化为显示英文。"""
    # ↓ 查询术语表。
    entry = _glossary_entry(term)
    # ↓ 取 zh 字段并转字符串。
    return str(entry.get("zh", "") or "")


def _zh_list(terms) -> str:
    """把一组英文术语转成中文顿号列表；未收录的术语保留英文。"""
    # ↓ 结果列表。
    labels = []
    # ↓ 逐个术语。
    for term in terms:
        # ↓ 优先中文。
        label = _term_zh(term) or str(term)
        # ↓ 去重后追加。
        if label and label not in labels:
            labels.append(label)
    # ↓ 用中文顿号连接。
    return "、".join(labels)


def _normalize(mapping: dict) -> dict:
    """把 {key: score} 归一化到 0..1，便于跨章节比较与前端画进度条。"""
    # ↓ 空字典直接返回。
    if not mapping:
        return {}
    # ↓ 取最大分数。
    top = max(float(v) for v in mapping.values())
    # ↓ 最大值为 0 时全部返回 0，避免除零。
    if top <= 1e-12:
        return {k: 0.0 for k in mapping}
    # ↓ 逐个除以最大值。
    return {k: _round(float(v) / top, 4) for k, v in mapping.items()}


def _top_n(mapping: dict, n: int) -> list[tuple[str, float]]:
    """按分数降序取前 n 个 (key, score)。"""
    # ↓ sorted 返回列表，key 指定按分数降序。
    ordered = sorted(mapping.items(), key=lambda item: (-float(item[1]), str(item[0])))
    # ↓ 截断。
    return [(str(k), float(v)) for k, v in ordered[:max(1, int(n))]]


def _valid_term(term: str) -> bool:
    """判断一个 TF-IDF 词项是否适合作为关键词展示。"""
    # ↓ 转小写。
    term = str(term or "").lower().strip()
    # ↓ 太短、纯数字、泛化词、停用词都过滤。
    if len(term) < 3 or term.isdigit() or term in GENERIC_TERMS or term in KEYWORD_BLACKLIST:
        return False
    # ↓ 只接受字母/数字/连字符组成的词，过滤标点噪声。
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-_ ]*", term):
        return False
    # ↓ 全部字符都是数字或下划线时也过滤。
    if not re.search(r"[a-z]", term):
        return False
    # ↓ 通过全部检查。
    return True


def _contains_term(text: str, term: str) -> bool:
    """判断句子是否包含某个术语；短语用边界匹配，避免 "art" 命中 "start"。"""
    # ↓ 统一小写。
    low = str(text or "").lower()
    # ↓ 术语小写。
    key = str(term or "").lower().strip()
    # ↓ 空术语视为不包含。
    if not key:
        return False
    # ↓ 多词术语直接找子串，简单且足够准。
    if " " in key or "-" in key:
        return key.replace("-", " ") in low.replace("-", " ")
    # ↓ 单词用边界正则，避免误命中。
    return re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", low) is not None


def _truncate(text: str, limit: int = 320) -> str:
    """截断长句用于引用展示，尽量在空格处断开并补省略号。"""
    # ↓ 先压掉多余空白。
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    # ↓ 未超长直接返回。
    if len(clean) <= limit:
        return clean
    # ↓ 在限制范围内找最后一个空格。
    cut = clean.rfind(" ", 0, limit)
    # ↓ 找不到空格就硬截断。
    if cut < limit * 0.6:
        cut = limit
    # ↓ 补省略号，提示读者原文更长。
    return clean[:cut].rstrip() + "…"


# ============================================================================
# 三、章节切分：把论文变成带角色的结构化章节
# ============================================================================

def _strip_heading(title: str) -> str:
    """清理标题：去掉 Markdown #、编号、首尾标点，只保留人类可读的标题。"""
    # ↓ 去掉行首的 # 号与空格。
    clean = re.sub(r"^\s*#{1,6}\s*", "", str(title or ""))
    # ↓ 去掉编号，例如 "3.1"、"2."、"（4）"；编号可以带多级小数点。
    clean = re.sub(r"^\s*\(?\d{1,2}(?:\.\d{1,2}){0,2}\)?[\.\)、]?\s*", "", clean)
    # ↓ 去掉首尾的冒号、句点与空白。
    clean = clean.strip(" \t:：.。")
    # ↓ 连续空白压成一个空格。
    return re.sub(r"\s+", " ", clean).strip()


def _heading_level(raw: str, title: str) -> int:
    """估计标题层级：Markdown # 数量优先，其次看编号点号数量。"""
    # ↓ 统计行首 # 的数量。
    marks = len(re.match(r"^\s*(#{1,6})", raw).group(1)) if re.match(r"^\s*(#{1,6})", raw) else 0
    # ↓ Markdown 标题直接返回层级。
    if marks:
        return marks
    # ↓ 匹配编号，例如 3.1.2。
    match = re.match(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,2})", raw)
    # ↓ 编号存在时，点号数量 + 1 就是层级。
    if match:
        return match.group(1).count(".") + 1
    # ↓ 无编号的标题默认一级。
    return 1


def _section_role(title: str) -> str:
    """根据标题判断章节角色：先精确匹配别名，再按最长别名做包含匹配。"""
    # ↓ 小写并去掉编号与标点，得到纯标题。
    low = re.sub(r"[^a-z\u4e00-\u9fa5 ]+", " ", str(title or "").lower())
    # ↓ 压缩空白。
    low = re.sub(r"\s+", " ", low).strip()
    # ↓ 空标题归为 other。
    if not low:
        return "other"
    # ↓ 精确命中别名表。
    if low in SECTION_ALIASES:
        return SECTION_ALIASES[low]
    # ↓ 长别名优先，避免 "future work" 被 "work" 抢走。
    for alias in sorted(SECTION_ALIASES.keys(), key=len, reverse=True):
        # ↓ 太短的别名（如 "intro"）只在完全相等时使用，防止误判。
        if len(alias) < 4:
            continue
        # ↓ 用词边界匹配英文别名；中文别名直接子串匹配。
        pattern = re.escape(alias) if re.search(r"[\u4e00-\u9fa5]", alias) else r"(?<![a-z])" + re.escape(
            alias) + r"(?![a-z])"
        # ↓ 命中即返回对应角色。
        if re.search(pattern, low):
            return SECTION_ALIASES[alias]
    # ↓ 没有命中任何角色。
    return "other"


def _looks_like_heading(line: str) -> bool:
    """判断一行是否像章节标题；宁可漏判也不要把正文句子误切成标题。"""
    # ↓ 去空格。
    stripped = line.strip()
    # ↓ 空行不是标题。
    if not stripped:
        return False
    # ↓ 超长行（>90 字符）几乎一定是正文。
    if len(stripped) > 90:
        return False
    # ↓ Markdown 标题永远是标题。
    if re.match(r"^#{1,6}\s+\S", stripped):
        return True
    # ↓ 图表/算法说明不是章节标题。
    if re.match(r"^(figure|fig\.|table|algorithm|listing|equation)\s*\d+", stripped, re.IGNORECASE):
        return False
    # ↓ 以句号/问号/感叹号/分号/逗号结尾的行是正文。
    if stripped.endswith((".", "?", "!", ";", "，", "。")):
        return False
    # ↓ 冒号结尾且较长的行更像引导句，不当标题。
    if stripped.endswith(":") and len(stripped) > 40:
        return False
    # ↓ 精确命中章节别名（例如单独一行的 Abstract / Introduction）。
    low = re.sub(r"[^a-z\u4e00-\u9fa5 ]+", " ", stripped.lower())
    # ↓ 压缩空白。
    low = re.sub(r"\s+", " ", low).strip()
    # ↓ 命中别名。
    if low in SECTION_ALIASES:
        return True
    # ↓ 编号标题：1 xxx / 2.1 xxx / 3) xxx。
    if re.match(r"^\d{1,2}(?:\.\d{1,2}){0,2}[\.\)、]?\s+\S", stripped):
        return True
    # ↓ 全大写短行（至少 3 个字母）通常是标题，例如 INTRODUCTION。
    if stripped.isupper() and len(re.findall(r"[A-Z]", stripped)) >= 3:
        return True
    # ↓ 别名短语开头的短行，例如 "Related Work and Background"。
    for alias in SECTION_ALIASES.keys():
        # ↓ 短别名不参与前缀匹配。
        if len(alias) < 4:
            continue
        # ↓ 标题以别名开头且后面只跟少量补充词。
        if low.startswith(alias + " ") and len(low) <= len(alias) + 24:
            return True
    # ↓ 其余情况当作正文。
    return False


def _fallback_sections(text: str) -> list[dict]:
    """当规则分不出章节时，按段落把长文均衡切成 2~4 段，保证工作台仍有结构可导航。"""
    # ↓ 按空行切段落。
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) >= 40]
    # ↓ 只有一个段落时直接返回单节。
    if len(paragraphs) <= 1:
        # ↓ 返回单节，标题叫 Full text。
        return [{"title": "Full text", "level": 1, "text": text}]
    # ↓ 目标段数：最多 4 段，避免把短文切得太碎。
    groups = min(4, max(2, round(len(paragraphs) / 3)))
    # ↓ 每段大约包含的段落数。
    size = math.ceil(len(paragraphs) / groups)
    # ↓ 结果。
    result = []
    # ↓ 逐组拼接。
    for index in range(0, len(paragraphs), size):
        # ↓ 当前组。
        chunk = paragraphs[index:index + size]
        # ↓ 拼接为一个章节。
        result.append({"title": "Section " + str(len(result) + 1), "level": 1, "text": "\n\n".join(chunk)})
    # ↓ 返回。
    return result


def _segment_sections(text: str) -> list[dict]:
    """把论文按标题切成章节，并推断每节角色；返回带字符范围的结构化列表。"""
    # ↓ 按行处理，保留每行在原文中的顺序。
    lines = text.split("\n")
    # ↓ 原始章节块：{title, level, role, lines}。
    blocks = []
    # ↓ 当前块。
    current = None
    # ↓ 层级栈：用于让 3.1 子标题继承父章节“方法”的角色。
    stack = []
    # ↓ 记录是否已经跳过了开头的论文标题（Markdown 一级标题）。
    skipped_title = False
    # ↓ 逐行扫描。
    for line in lines:
        # ↓ 判断是否为标题。
        if _looks_like_heading(line):
            # ↓ 清理标题。
            title = _strip_heading(line)
            # ↓ 估计层级。
            level = _heading_level(line, title)
            # ↓ 第一个 Markdown 一级标题通常是论文题目，不当章节。
            if not skipped_title and re.match(r"^\s*#\s+\S", line) and len(blocks) == 0:
                # ↓ 标记已跳过。
                skipped_title = True
                # ↓ 若当前已有正文（标题前的作者信息），先落盘为开篇。
                if current is not None and any(item.strip() for item in current["lines"]):
                    # ↓ 结束当前块。
                    blocks.append(current)
                # ↓ 开新块：论文题目作为开篇信息，角色 preamble。
                current = {"title": title, "level": 1, "role": "preamble", "lines": []}
                # ↓ 同步层级栈。
                stack = [{"level": 1, "role": "preamble"}]
                # ↓ 继续下一行。
                continue
            # ↓ 正常标题：先把上一个块落盘。
            if current is not None:
                # ↓ 只有标题或只有空白也保留，前端会显示“本节内容较少”。
                blocks.append(current)
            # ↓ 计算角色。
            role = _section_role(title)
            # ↓ 层级栈：弹出比当前层级更深或同级的父节。
            while stack and stack[-1]["level"] >= level:
                # ↓ 弹出。
                stack.pop()
            # ↓ 子标题没有明确角色时继承父章节角色（例如 3.1 属于 Method）。
            if role == "other" and stack and stack[-1]["role"] not in ("preamble", "references", "other"):
                # ↓ 继承最近的父角色；开篇信息不是结构章节，不参与继承。
                role = stack[-1]["role"]
            # ↓ 开新块。
            current = {"title": title or "Untitled section", "level": level, "role": role, "lines": []}
            # ↓ 入栈。
            stack.append({"level": level, "role": role})
            # ↓ 继续下一行。
            continue
        # ↓ 正文行：追加到当前块。
        if current is None:
            # ↓ 第一个标题之前的内容建立开篇块。
            current = {"title": "Preamble", "level": 1, "role": "preamble", "lines": []}
        # ↓ 追加行。
        current["lines"].append(line)
    # ↓ 循环结束，落盘最后一个块。
    if current is not None:
        # ↓ 追加。
        blocks.append(current)

    # ↓ 组装最终章节。
    sections = []
    # ↓ 用于计算字符偏移。
    cursor = 0
    # ↓ 逐块处理。
    for block in blocks:
        # ↓ 正文内容。
        body = "\n".join(block["lines"]).strip()
        # ↓ 跳过只有标题没有正文的空块（例如目录残留或即将被下一级标题接管的父标题）。
        if not body:
            # ↓ 仍然计算偏移：标题 + 换行。
            cursor += len(block["title"]) + 1
            # ↓ 跳过。
            continue
        # ↓ 标题清理。
        title = block["title"].strip() or "Untitled section"
        # ↓ 角色兜底。
        role = block["role"] if block["role"] in ROLE_INFO else "other"
        # ↓ 章节 key：角色 + 序号，保证唯一且可读。
        key = "s" + str(len(sections) + 1) + "-" + _slug(title, "section")
        # ↓ 句子切分。
        sentences = nlp.split_sentences(body)
        # ↓ 保存章节。
        sections.append({
            "key": key,
            "title": title,
            "title_zh": _strip_heading(title),
            "role": role,
            "level": int(block["level"]),
            "text": body,
            "sentences": sentences,
            "words": _word_count(body),
            "char_start": cursor,
            "char_end": cursor + len(body),
        })
        # ↓ 更新偏移。
        cursor += len(body) + 1

    # ↓ 如果只切出 0~1 个章节，说明原文没有标题，退回段落切分。
    if len(sections) < 2:
        # ↓ 段落切分。
        fallback = _fallback_sections(text)
        # ↓ 重新组装。
        sections = []
        # ↓ 偏移。
        cursor = 0
        # ↓ 逐段。
        for item in fallback:
            # ↓ 内容。
            body = item["text"].strip()
            # ↓ 句子。
            sentences = nlp.split_sentences(body)
            # ↓ 角色：第一段当摘要，其余按 other。
            role = "abstract" if len(sections) == 0 else "other"
            # ↓ 保存。
            sections.append({
                "key": "s" + str(len(sections) + 1) + "-" + _slug(item["title"], "section"),
                "title": item["title"],
                "title_zh": item["title"],
                "role": role,
                "level": 1,
                "text": body,
                "sentences": sentences,
                "words": _word_count(body),
                "char_start": cursor,
                "char_end": cursor + len(body),
            })
            # ↓ 更新偏移。
            cursor += len(body) + 1

    # ↓ 为每节补充角色中文名、说明与权重。
    for section in sections:
        # ↓ 取角色信息，缺失时用 other。
        info = ROLE_INFO.get(section["role"]) or ROLE_INFO.get("other", {})
        # ↓ 中文名称。
        section["role_zh"] = str(info.get("zh", "其他章节"))
        # ↓ 角色说明（英文）。
        section["role_desc_en"] = str(info.get("desc_en", ""))
        # ↓ 角色说明（中文）。
        section["role_desc_zh"] = str(info.get("desc_zh", ""))
        # ↓ 角色权重：贡献抽取时摘要/引言/方法权重更高。
        section["role_weight"] = float(info.get("weight", 0.45))
        # ↓ 角色排序。
        section["role_order"] = int(info.get("order", 13))
        # ↓ 主题与关键词先占位，后续填充。
        section["theme"] = ""
        section["keywords"] = []
    # ↓ 返回。
    return sections


# ============================================================================
# 四、关键词与主题：TF-IDF + 术语最长匹配 + LSA（截断 SVD）
# ============================================================================

def _phrase_hits(text: str, docs: list[str]) -> dict:
    """统计术语表中的多词术语在文本中的出现次数，并按 IDF 加权。"""
    # ↓ 统一小写，便于匹配。
    low = text.lower()
    # ↓ 结果 {术语: 分数}。
    scores = {}
    # ↓ 逐个术语。
    for term in GLOSSARY_TERMS:
        # ↓ 只处理多词或带连字符的术语；单词交给 TF-IDF。
        if " " not in term and "-" not in term:
            continue
        # ↓ 用边界匹配统计出现次数。
        pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
        # ↓ 次数。
        count = len(re.findall(pattern, low))
        # ↓ 未出现跳过。
        if count <= 0:
            continue
        # ↓ 文档频率：有多少章节包含该术语。
        df = sum(1 for doc in docs if term in doc.lower())
        # ↓ 平滑 IDF。
        weight = math.log((1 + len(docs)) / (1 + df)) + 1.0
        # ↓ 分数：出现次数 × 术语长度奖励 × IDF；长度奖励让具体短语胜过泛词。
        scores[term] = count * (0.20 + 0.04 * len(term.split())) * weight
    # ↓ 返回。
    return scores


def _extract_section_keywords(sections: list[dict]) -> None:
    """为每个章节抽取 TF-IDF 关键词，并写入 section['keywords']。"""
    # ↓ 参与统计的章节：排除参考文献与过短章节。
    docs = []
    # ↓ 记录这些章节在原列表中的下标。
    indexes = []
    # ↓ 遍历。
    for index, section in enumerate(sections):
        # ↓ 参考文献不参与关键词统计，避免作者名与期刊名污染结果。
        if section["role"] == "references" or section["words"] < 4:
            continue
        # ↓ 收集。
        docs.append(section["text"])
        indexes.append(index)
    # ↓ 没有可用章节时直接返回。
    if not docs:
        return
    # ↓ 训练 TF-IDF：min_df=1 保证小论文也能得到词表。
    vectorizer = nlp.TFIDF(min_df=1, max_features=3000)
    # ↓ 得到归一化矩阵。
    matrix = vectorizer.fit_transform(docs)
    # ↓ 反向词表：下标 → 词。
    reverse = {index: term for term, index in vectorizer.vocab.items()}
    # ↓ 文档频率：统计每个词出现在多少个章节里，用于过滤“每节都有”的虚词。
    document_freq = {}
    # ↓ 遍历章节分词。
    for doc in docs:
        # ↓ 去重后统计。
        for term in set(nlp.tokenize(doc)):
            # ↓ 累加。
            document_freq[term] = document_freq.get(term, 0) + 1
    # ↓ 高频阈值：出现在 70% 以上章节的词视为通用词。
    freq_limit = max(2, int(len(docs) * 0.7))
    # ↓ 逐个章节计算关键词。
    for row, section_index in enumerate(indexes):
        # ↓ 当前章节。
        section = sections[section_index]
        # ↓ 词项分数。
        scores = {}
        # ↓ 当前章节的词频统计，用于和 TF-IDF 混合。
        token_counts = Counter(nlp.tokenize(section["text"]))
        # ↓ 最高词频，用于把词频缩放到 0..1。
        max_tf = max(token_counts.values()) if token_counts else 1
        # ↓ 当前章节 TF-IDF 的最大值，用于把不同长度章节放到同一尺度。
        row_max = float(matrix[row].max()) if matrix[row].size else 1.0
        # ↓ 防止除零。
        row_max = row_max or 1.0
        # ↓ 遍历该章节的 TF-IDF 向量。
        for col, value in enumerate(matrix[row]):
            # ↓ 只处理非零项。
            if value <= 0:
                continue
            # ↓ 词。
            term = reverse.get(col, "")
            # ↓ 过滤噪声词。
            if not _valid_term(term):
                continue
            # ↓ 过滤在大多数章节都出现的通用词；术语表收录的专业词保留。
            if document_freq.get(term, 0) > freq_limit and term not in GLOSSARY:
                continue
            # ↓ 混合打分：TF-IDF 捕捉“稀有性”，词频比例捕捉“本章节反复强调”。
            tf_ratio = token_counts.get(term, 0) / float(max_tf)
            # ↓ 保存：TF-IDF 为主，词频为辅，避免“高频虚词”靠重复次数冲榜。
            scores[term] = 0.85 * (float(value) / row_max) + 0.15 * tf_ratio
        # ↓ 叠加术语表中的多词术语分数。
        phrase_scores = _phrase_hits(section["text"], docs)
        # ↓ 短语最高分，用于缩放。
        phrase_max = max(phrase_scores.values()) if phrase_scores else 1.0
        # ↓ 遍历短语。
        for term, score in phrase_scores.items():
            # ↓ 缩放到 0..0.75：短语有优势，但不能永远压过具体名词。
            scaled = 0.75 * float(score) / phrase_max
            # ↓ 取较大值，避免同一术语重复累加。
            scores[term] = max(scores.get(term, 0.0), scaled)
        # ↓ 补充术语表中的单词：即使 TF-IDF 没排进前列，也应作为概念候选。
        low = section["text"].lower()
        # ↓ 逐个单词术语。
        for term in GLOSSARY_TERMS:
            # ↓ 跳过短语（上面已处理）。
            if " " in term or "-" in term:
                continue
            # ↓ 统计出现次数。
            count = len(re.findall(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", low))
            # ↓ 出现才补充。
            if count:
                # ↓ 给小而稳定的基础分，保证专业词不会被完全漏掉。
                scores[term] = max(scores.get(term, 0.0), 0.22 * count / float(max_tf))
        # ↓ 如果 TF-IDF 关键词太少，用词频法补足。
        if len(scores) < 4:
            # ↓ 平台工具的关键词抽取。
            for term in nlp.extract_keywords(section["text"], top_k=12):
                # ↓ 过滤噪声。
                if _valid_term(term):
                    # ↓ 补充分数。
                    scores.setdefault(term, 0.05 + 0.01 * len(term))
        # ↓ 归一化到 0..1。
        normalized = _normalize(scores)
        # ↓ 取前 12 个。
        selected = _top_n(normalized, 12)
        # ↓ 去重：长短语优先，若短语包含已选短词则保留短语，跳过短词。
        keywords = []
        # ↓ 逐个候选。
        for term, score in selected:
            # ↓ 已经选过跳过。
            if any(item["term"] == term for item in keywords):
                continue
            # ↓ 与已选术语高度重叠时跳过（例如 symbolic regression 与 regression）。
            if any(term in item["term"] and len(item["term"]) - len(term) >= 4 for item in keywords):
                continue
            # ↓ 追加。
            keywords.append({
                "term": term,
                "zh": _term_zh(term),
                "score": _round(score, 3),
            })
            # ↓ 最多 12 个。
            if len(keywords) >= 12:
                break
        # ↓ 写入章节。
        section["keywords"] = keywords


def _aggregate_keywords(sections: list[dict], title: str) -> list[dict]:
    """汇总全篇关键词：章节关键词按角色权重加权，标题中的词额外加权。"""
    # ↓ 汇总表。
    totals = {}
    # ↓ 章节覆盖次数：一个词在多节反复出现，说明它是全篇主线而不是某一节的偶然用词。
    coverage = {}
    # ↓ 标题小写。
    title_low = (title or "").lower()
    # ↓ 遍历章节。
    for section in sections:
        # ↓ 跳过参考文献。
        if section["role"] == "references":
            continue
        # ↓ 章节权重：摘要/引言/方法更高。
        weight = float(section.get("role_weight", 0.45)) + 0.15
        # ↓ 遍历章节关键词。
        for item in section.get("keywords", []):
            # ↓ 术语。
            term = item["term"]
            # ↓ 标题中出现的术语额外放大。
            boost = 1.20 if _contains_term(title_low, term) else 1.0
            # ↓ 累加。
            totals[term] = totals.get(term, 0.0) + float(item["score"]) * weight * boost
            # ↓ 覆盖计数。
            coverage[term] = coverage.get(term, 0) + 1
    # ↓ 如果一个关键词都没有（极短文本），从全文抽取。
    if not totals:
        # ↓ 全文。
        whole = "\n".join(section["text"] for section in sections)
        # ↓ 词频法。
        for term in nlp.extract_keywords(whole, top_k=10):
            # ↓ 过滤。
            if _valid_term(term):
                # ↓ 赋基础分。
                totals[term] = 0.5
                # ↓ 覆盖计数。
                coverage[term] = 1
    # ↓ 覆盖奖励：出现章节越多，分数越高；用对数压缩避免长文碾压短文。
    for term in list(totals.keys()):
        # ↓ 乘以 1 + 0.35 * ln(1 + 覆盖数)。
        totals[term] = float(totals[term]) * (1.0 + 0.35 * math.log(1.0 + coverage.get(term, 1)))
    # ↓ 归一化。
    normalized = _normalize(totals)
    # ↓ 组装并去重：若长短语已入选，就跳过被它包含的短词。
    result = []
    # ↓ 逐个候选。
    for term, score in _top_n(normalized, 20):
        # ↓ 与已选长词重叠时跳过（例如 inductive bias 与 bias）。
        if any(term in item["term"] and len(item["term"]) - len(term) >= 4 for item in result):
            continue
        # ↓ 追加。
        result.append({"term": term, "zh": _term_zh(term), "score": _round(score, 3)})
        # ↓ 最多 16 个。
        if len(result) >= 16:
            break
    # ↓ 返回。
    return result


def _fit_themes(sections: list[dict], keywords: list[dict]) -> list[dict]:
    """用 LSA（截断 SVD）把章节聚成潜在主题，并给每个主题生成可读标签。"""
    # ↓ 参与聚类的章节：排除参考文献、过短章节与开篇信息。
    docs = []
    # ↓ 对应章节下标。
    indexes = []
    # ↓ 遍历。
    for index, section in enumerate(sections):
        # ↓ 过滤。
        if section["role"] in ("references", "preamble") or section["words"] < 20:
            continue
        # ↓ 收集。
        docs.append(section["text"])
        indexes.append(index)
    # ↓ 章节太少时不值得做 SVD，直接返回一个“总览”主题。
    if len(docs) < 3:
        # ↓ 主题包含的章节 key。
        keys = [sections[i]["key"] for i in indexes] or [section["key"] for section in sections]
        # ↓ 标签用前两个关键词。
        label_terms = [item["term"] for item in keywords[:2]] or ["overview"]
        # ↓ 返回单主题。
        return [{
            "id": "T1",
            "label_en": " · ".join(label_terms),
            "label_zh": _zh_list(label_terms) or " · ".join(label_terms),
            "explained": 1.0,
            "terms": label_terms,
            "sections": keys,
            "summary_en": "The paper is short, so all sections are treated as one theme.",
            "summary_zh": "论文较短，全部章节被视为同一个主题。",
        }]
    # ↓ 训练章节级 TF-IDF。
    vectorizer = nlp.TFIDF(min_df=1, max_features=2500)
    # ↓ 矩阵。
    matrix = vectorizer.fit_transform(docs)
    # ↓ 反向词表。
    reverse = {index: term for term, index in vectorizer.vocab.items()}
    # ↓ 主题数：最多 4 个，且不能超过章节数与特征数。
    k = min(4, len(docs) - 1, matrix.shape[1])
    # ↓ 至少 2 个主题才有“聚类”意义。
    if k < 2:
        # ↓ 单主题兜底。
        return [{
            "id": "T1",
            "label_en": " · ".join([item["term"] for item in keywords[:2]]) or "overview",
            "label_zh": _zh_list([item["term"] for item in keywords[:2]]) or "总览",
            "explained": 1.0,
            "terms": [item["term"] for item in keywords[:2]],
            "sections": [sections[i]["key"] for i in indexes],
            "summary_en": "Not enough distinct sections for latent topic analysis.",
            "summary_zh": "章节差异不足，未做潜在主题分解。",
        }]
    # ↓ 训练 LSA：n_components=k。
    lsa = ml.LSA(n_components=k)
    # ↓ 投影到低维语义空间。
    projection = lsa.fit_transform(matrix)
    # ↓ 总方差：用于计算解释方差比例。
    centered = matrix - matrix.mean(axis=0)
    # ↓ 平方和。
    total_variance = float(np.sum(centered ** 2)) or 1.0
    # ↓ 奇异值平方占比。
    ratios = (np.asarray(lsa.singular_values, dtype=np.float64) ** 2) / total_variance
    # ↓ 逐主题组装。
    themes = []
    # ↓ 遍历每个成分。
    for component_index in range(k):
        # ↓ 该成分在词表上的载荷。
        loadings = lsa.components[:, component_index]
        # ↓ 按绝对值排序，取前 20 个候选。
        order = np.argsort(np.abs(loadings))[::-1][:20]
        # ↓ 主题词。
        terms = []
        # ↓ 遍历候选。
        for col in order:
            # ↓ 词。
            term = reverse.get(int(col), "")
            # ↓ 过滤。
            if not _valid_term(term):
                continue
            # ↓ 去重。
            if term in terms:
                continue
            # ↓ 追加。
            terms.append(term)
            # ↓ 最多 4 个。
            if len(terms) >= 4:
                break
        # ↓ 该成分下投影最强的章节。
        assigned = [indexes[row] for row in range(len(indexes)) if
                    int(np.argmax(np.abs(projection[row]))) == component_index]
        # ↓ 没有章节归属时跳过该主题。
        if not assigned:
            continue
        # ↓ 用归属章节的真实关键词给主题命名：比直接读 SVD 载荷更可读、更少虚词。
        label_scores = {}
        # ↓ 全篇关键词集合：主题标签优先从全篇主线词里选，保证三个主题的命名口径一致。
        paper_terms = {item["term"] for item in keywords}
        # ↓ 遍历归属章节。
        for section_index in assigned:
            # ↓ 遍历该章节关键词。
            for item in sections[section_index].get("keywords", []):
                # ↓ 只保留全篇关键词或术语表词，避免局部噪声成为主题名。
                if item["term"] not in paper_terms and item["term"] not in GLOSSARY:
                    continue
                # ↓ 累加分数。
                label_scores[item["term"]] = label_scores.get(item["term"], 0.0) + float(item["score"])
        # ↓ 过滤后为空时退回全部章节关键词，保证标签永远有内容。
        if not label_scores:
            # ↓ 遍历归属章节。
            for section_index in assigned:
                # ↓ 遍历关键词。
                for item in sections[section_index].get("keywords", []):
                    # ↓ 累加。
                    label_scores[item["term"]] = label_scores.get(item["term"], 0.0) + float(item["score"])
        # ↓ 取前 3 个作为标签；没有关键词时退回 SVD 载荷词。
        label_terms = [term for term, _score in _top_n(label_scores, 3)] if label_scores else terms[:3]
        # ↓ 仍为空时用全篇关键词兜底。
        label_terms = label_terms or [item["term"] for item in keywords[:2]]
        # ↓ 主题中文标签。
        label_zh = _zh_list(label_terms)
        # ↓ 解释方差比例。
        explained = float(ratios[component_index]) if component_index < len(ratios) else 0.0
        # ↓ 组装。
        themes.append({
            "id": "T" + str(len(themes) + 1),
            "label_en": " · ".join(label_terms) or "Theme " + str(component_index + 1),
            "label_zh": label_zh or ("主题 " + str(component_index + 1)),
            "explained": _round(explained, 4),
            "terms": terms,
            "sections": [sections[i]["key"] for i in assigned],
            "summary_en": "A latent theme built from " + str(len(assigned)) + " sections; top terms: " + ", ".join(
                terms[:3]) + ".",
            "summary_zh": "由 " + str(len(assigned)) + " 个章节聚类得到的潜在主题，代表词：" + _zh_list(terms[:3]) + "。",
        })
    # ↓ 没有主题时兜底。
    if not themes:
        # ↓ 单主题。
        label_terms = [item["term"] for item in keywords[:3]]
        # ↓ 返回。
        themes = [{
            "id": "T1",
            "label_en": " · ".join(label_terms) or "Overview",
            "label_zh": _zh_list(label_terms) or "总览",
            "explained": 0.0,
            "terms": label_terms,
            "sections": [sections[i]["key"] for i in indexes],
            "summary_en": "The latent decomposition could not separate the sections.",
            "summary_zh": "潜在语义分解未能把章节明显区分开。",
        }]
    # ↓ 给每个章节写上主题 ID 与中文主题名。
    theme_by_section = {}
    # ↓ 遍历主题。
    for theme in themes:
        # ↓ 遍历归属章节。
        for key in theme["sections"]:
            # ↓ 记录。
            theme_by_section[key] = theme
    # ↓ 回写。
    for section in sections:
        # ↓ 命中主题。
        if section["key"] in theme_by_section:
            # ↓ 主题 ID。
            section["theme"] = theme_by_section[section["key"]]["id"]
            # ↓ 主题中文名。
            section["theme_zh"] = theme_by_section[section["key"]]["label_zh"]
        else:
            # ↓ 未命中给空值。
            section["theme"] = ""
            section["theme_zh"] = ""
    # ↓ 按解释方差降序排列。
    themes.sort(key=lambda item: -float(item["explained"]))
    # ↓ 重新编号，保证 T1 最重要。
    for index, theme in enumerate(themes, 1):
        # ↓ 更新 ID。
        theme["id"] = "T" + str(index)
    # ↓ 回写章节里的主题 ID（排序后 ID 可能变化）。
    theme_by_id = {theme["id"]: theme for theme in themes}
    # ↓ 重新建立“章节 → 主题”映射。
    for section in sections:
        # ↓ 找到包含它的主题。
        for theme in themes:
            # ↓ 命中。
            if section["key"] in theme["sections"]:
                # ↓ 写 ID 与中文名。
                section["theme"] = theme["id"]
                section["theme_zh"] = theme["label_zh"]
                # ↓ 结束内层循环。
                break
    # ↓ 返回。
    return themes


# ============================================================================
# 五、句子中心性（TextRank）与贡献/方法抽取
# ============================================================================

def _sentence_centrality(sentences: list[str]) -> list[float]:
    """在章节内部运行 TextRank，返回每个句子的归一化中心性分数。"""
    # ↓ 句子数量。
    count = len(sentences)
    # ↓ 0/1 句时直接返回。
    if count <= 1:
        return [1.0] * count
    # ↓ 每句的词语集合。
    token_sets = [set(nlp.tokenize(sentence)) for sentence in sentences]
    # ↓ 相似度矩阵。
    sim = np.zeros((count, count), dtype=np.float64)
    # ↓ 两两计算 Jaccard 相似度。
    for i in range(count):
        # ↓ 只算上三角，利用对称性。
        for j in range(i + 1, count):
            # ↓ 交集。
            inter = len(token_sets[i] & token_sets[j])
            # ↓ 并集，避免除零。
            union = len(token_sets[i] | token_sets[j]) or 1
            # ↓ 写入对称位置。
            sim[i, j] = sim[j, i] = inter / union
    # ↓ 行归一化得到转移矩阵。
    row_sum = sim.sum(axis=1, keepdims=True)
    # ↓ 防止孤立句。
    row_sum[row_sum < 1e-12] = 1.0
    # ↓ 转移矩阵。
    trans = sim / row_sum
    # ↓ 初始分数均匀。
    score = np.full(count, 1.0 / count)
    # ↓ 阻尼系数 0.85 是 PageRank 经典取值。
    damping = 0.85
    # ↓ 迭代 25 次足以收敛。
    for _ in range(25):
        # ↓ PageRank 更新。
        score = (1 - damping) / count + damping * (trans.T @ score)
    # ↓ 最大值。
    top = float(score.max()) or 1.0
    # ↓ 归一化并转列表。
    return [float(value / top) for value in score]


# ↓ 贡献线索词：命中越多、权重越高，句子越可能是“作者在说自己的贡献”。
CONTRIBUTION_CUES = [
    (re.compile(r"\bwe\s+(?:propose|present|introduce|develop|design|build|formulate)\b", re.IGNORECASE), 1.0,
     "propose"),
    (re.compile(r"\b(?:this paper|our work|our approach|our method|our framework)\b", re.IGNORECASE), 0.55, "focus"),
    (re.compile(r"\b(?:main|key|primary)\s+contributions?\b", re.IGNORECASE), 1.0, "contribution"),
    (
        re.compile(r"\bwe\s+(?:demonstrate|show|find|observe|report|achieve|outperform)\b", re.IGNORECASE), 0.72,
        "result"),
    (re.compile(r"\b(?:state[- ]of[- ]the[- ]art|outperforms?|improves?|improved|achieves?|achieved)\b", re.IGNORECASE),
     0.58, "result"),
    (re.compile(r"\b(?:novel|new)\b", re.IGNORECASE), 0.32, "novelty"),
    (re.compile(r"\b(?:release|open[- ]source|publicly available)\b", re.IGNORECASE), 0.36, "release"),
    (re.compile(r"(提出|本文|贡献|创新|证明|验证|表明|实现|构建|发布)"), 0.72, "propose"),
]


def _cue_score(sentence: str) -> tuple[float, str]:
    """计算句子命中的最强线索词权重，并返回线索标签。"""
    # ↓ 最高权重。
    best = 0.0
    # ↓ 对应标签。
    label = "statement"
    # ↓ 命中次数。
    hits = 0
    # ↓ 遍历线索。
    for pattern, weight, name in CONTRIBUTION_CUES:
        # ↓ 命中。
        if pattern.search(sentence):
            # ↓ 计数。
            hits += 1
            # ↓ 更新最高权重。
            if weight > best:
                # ↓ 记录权重与标签。
                best, label = weight, name
    # ↓ 多线索句子额外加分，但不超过 1。
    return min(1.0, best + 0.12 * max(0, hits - 1)), label


def _jaccard(a: str, b: str) -> float:
    """两个句子的 Jaccard 相似度，用于去重。"""
    # ↓ 分词集合。
    sa, sb = set(nlp.tokenize(a)), set(nlp.tokenize(b))
    # ↓ 空集时返回 0。
    if not sa or not sb:
        return 0.0
    # ↓ 交集 / 并集。
    return len(sa & sb) / float(len(sa | sb) or 1)


def _extract_contributions(sections: list[dict], keywords: list[dict]) -> list[dict]:
    """抽取核心贡献句：线索词 + 关键词覆盖 + 句子中心性 + 章节角色权重。"""
    # ↓ 参与贡献抽取的角色：结论也算，因为结论会重述贡献。
    allowed = {"abstract", "introduction", "method", "results", "discussion", "conclusion", "limitations"}
    # ↓ 全篇关键词集合（前 8 个）。
    key_terms = [item["term"] for item in keywords[:8]]
    # ↓ 候选列表。
    candidates = []
    # ↓ 遍历章节。
    for s_index, section in enumerate(sections):
        # ↓ 跳过不允许的角色与参考文献。
        if section["role"] not in allowed:
            continue
        # ↓ 句子中心性。
        centrality = _sentence_centrality(section["sentences"])
        # ↓ 逐句。
        for index, sentence in enumerate(section["sentences"]):
            # ↓ 词数。
            words = _word_count(sentence)
            # ↓ 太短或太长的句子不适合做贡献陈述。
            if words < 6 or words > 80:
                continue
            # ↓ 线索分。
            cue, label = _cue_score(sentence)
            # ↓ 关键词覆盖比例。
            covered = sum(1 for term in key_terms if _contains_term(sentence, term))
            # ↓ 归一化覆盖。
            coverage = covered / float(max(1, len(key_terms)))
            # ↓ 章节权重。
            role_weight = float(section.get("role_weight", 0.45))
            # ↓ 句子位置奖励：摘要/引言靠前更重要。
            position = 1.0 - min(1.0, index / max(1.0, len(section["sentences"])))
            # ↓ 总分：线索词是主信号，关键词与中心性提供语义支持。
            score = 0.42 * cue + 0.22 * coverage + 0.21 * centrality[index] + 0.10 * role_weight + 0.05 * position
            # ↓ 没有任何线索且覆盖很低时不进入候选。
            if cue < 0.3 and coverage < 0.12:
                continue
            # ↓ 追加候选。
            candidates.append({
                "text": _truncate(sentence, 360),
                "full": sentence,
                "section_key": section["key"],
                "section_title": section["title"],
                "section_index": s_index,
                "sentence_index": index,
                "cue": label,
                "score": score,
            })
    # ↓ 按分数降序。
    candidates.sort(key=lambda item: -item["score"])
    # ↓ 最终贡献。
    selected = []
    # ↓ 去重后挑选。
    for candidate in candidates:
        # ↓ 与已选句子高度相似则跳过。
        if any(_jaccard(candidate["full"], item["full"]) > 0.55 for item in selected):
            continue
        # ↓ 追加。
        selected.append(candidate)
        # ↓ 最多 5 条。
        if len(selected) >= 5:
            break
    # ↓ 最高分。
    top_score = max([candidate["score"] for candidate in selected] or [1.0])
    # ↓ 组装输出。
    result = []
    # ↓ 逐条。
    for index, item in enumerate(selected, 1):
        # ↓ 置信度：最高分 0.95，最低不低于 0.55。
        confidence = 0.55 + 0.40 * (item["score"] / top_score if top_score else 0)
        # ↓ 追加。
        result.append({
            "id": "C" + str(index),
            "text": item["text"],
            "section_key": item["section_key"],
            "section_title": item["section_title"],
            "cue": item["cue"],
            "confidence": _round(min(0.96, confidence), 3),
        })
    # ↓ 返回。
    return result


# ↓ 方法阶段：顺序与中英文名称。
STAGE_ORDER = ["data", "model", "training", "inference", "evaluation", "overview"]
# ↓ 阶段展示信息。
STAGE_LABELS = {
    "data": {"en": "Data & benchmark", "zh": "数据与基准"},
    "model": {"en": "Model & representation", "zh": "模型与表示"},
    "training": {"en": "Training objective", "zh": "训练目标"},
    "inference": {"en": "Inference & ranking", "zh": "推理与排序"},
    "evaluation": {"en": "Evaluation & analysis", "zh": "评测与分析"},
    "overview": {"en": "Overall pipeline", "zh": "整体流程"},
}
# ↓ 阶段线索词：命中越多越可能属于该阶段。
STAGE_CUES = {
    "data": ["dataset", "data", "corpus", "benchmark", "simulat", "collect", "annotat", "split", "preprocess", "sample",
             "数据", "样本", "基准"],
    "model": ["architecture", "encoder", "decoder", "network", "transformer", "attention", "module", "layer",
              "representation", "latent", "模型", "架构", "编码器", "解码器"],
    "training": ["train", "loss", "objective", "optimiz", "gradient", "learning rate", "epoch", "regulariz", "penalty",
                 "训练", "损失", "优化"],
    "inference": ["inference", "decode", "beam search", "predict", "rank", "generate", "推理", "解码", "预测", "排序"],
    "evaluation": ["evaluate", "metric", "accuracy", "precision", "recall", "ablation", "baseline", "result", "score",
                   "评测", "指标", "消融", "结果"],
}


def _stage_of(sentence: str) -> tuple[str, int]:
    """判断句子属于哪个方法阶段，并返回命中次数。"""
    # ↓ 小写。
    low = sentence.lower()
    # ↓ 最佳阶段。
    best = "overview"
    # ↓ 最佳命中次数。
    best_hits = 0
    # ↓ 遍历阶段。
    for stage in STAGE_ORDER:
        # ↓ 线索词列表。
        cues = STAGE_CUES.get(stage, [])
        # ↓ 统计命中。
        hits = sum(low.count(cue) for cue in cues)
        # ↓ 更新最佳。
        if hits > best_hits:
            # ↓ 记录。
            best, best_hits = stage, hits
    # ↓ 返回。
    return best, best_hits


def _extract_method(sections: list[dict], keywords: list[dict]) -> dict:
    """抽取方法步骤：识别阶段、排序、去重，并生成中英文方法脉络。"""
    # ↓ 候选章节角色顺序：方法优先，其次摘要、实验、结果、结论。
    role_priority = {"method": 0, "abstract": 1, "experiment": 2, "results": 3, "conclusion": 4}
    # ↓ 关键词集合。
    key_terms = [item["term"] for item in keywords[:10]]
    # ↓ 候选步骤。
    candidates = []
    # ↓ 遍历章节。
    for s_index, section in enumerate(sections):
        # ↓ 只处理方法相关角色。
        if section["role"] not in role_priority:
            continue
        # ↓ 句子中心性。
        centrality = _sentence_centrality(section["sentences"])
        # ↓ 逐句。
        for index, sentence in enumerate(section["sentences"]):
            # ↓ 词数。
            words = _word_count(sentence)
            # ↓ 过滤过长过短。
            if words < 6 or words > 90:
                continue
            # ↓ 阶段与命中次数。
            stage, hits = _stage_of(sentence)
            # ↓ 方法章节里没有阶段线索的句子，默认归入“模型与表示”，避免出现空洞的“整体流程”。
            if hits == 0 and section["role"] == "method":
                # ↓ 改为模型阶段。
                stage = "model"
                # ↓ 给一个基础命中，让它在打分时不被过度压低。
                hits = 1
            # ↓ 非方法章节里没有阶段线索的句子跳过。
            if hits == 0 and section["role"] != "method":
                continue
            # ↓ 关键词覆盖。
            coverage = sum(1 for term in key_terms if _contains_term(sentence, term)) / float(max(1, len(key_terms)))
            # ↓ 角色优先级分。
            priority = 1.0 - 0.16 * role_priority.get(section["role"], 4)
            # ↓ 总分。
            score = 0.40 * min(1.0, hits / 2.0) + 0.24 * centrality[index] + 0.20 * coverage + 0.16 * priority
            # ↓ 追加。
            candidates.append({
                "text": _truncate(sentence, 360),
                "full": sentence,
                "section_key": section["key"],
                "section_title": section["title"],
                "section_index": s_index,
                "sentence_index": index,
                "stage": stage,
                "hits": hits,
                "score": score,
            })
    # ↓ 按章节顺序 + 句子顺序排列，保证“方法流程”符合原文。
    candidates.sort(key=lambda item: (item["section_index"], item["sentence_index"]))
    # ↓ 去重并限制数量。
    steps = []
    # ↓ 遍历候选。
    for candidate in candidates:
        # ↓ 相似句子跳过。
        if any(_jaccard(candidate["full"], item["full"]) > 0.6 for item in steps):
            continue
        # ↓ 追加。
        steps.append(candidate)
        # ↓ 最多 14 步，避免前端过长。
        if len(steps) >= 14:
            break
    # ↓ 分数归一化用于置信度。
    scores = [item["score"] for item in steps]
    # ↓ 最高分。
    top_score = max(scores or [1.0])
    # ↓ 按阶段分组。
    grouped = {stage: [] for stage in STAGE_ORDER}
    # ↓ 逐步骤。
    for item in steps:
        # ↓ 置信度。
        confidence = 0.52 + 0.38 * (item["score"] / top_score if top_score else 0)
        # ↓ 放入对应阶段。
        grouped[item["stage"]].append({
            "text": item["text"],
            "section_key": item["section_key"],
            "section_title": item["section_title"],
            "confidence": _round(min(0.94, confidence), 3),
            "keywords": [term for term in key_terms if _contains_term(item["full"], term)][:3],
        })
    # ↓ 输出阶段列表。
    stages = []
    # ↓ 按固定顺序。
    for stage in STAGE_ORDER:
        # ↓ 该阶段没有步骤则跳过。
        if not grouped[stage]:
            continue
        # ↓ 追加。
        stages.append({
            "key": stage,
            "label_en": STAGE_LABELS[stage]["en"],
            "label_zh": STAGE_LABELS[stage]["zh"],
            "steps": grouped[stage],
        })
    # ↓ 如果完全没有步骤，用 TextRank 从方法章节抽 3 句兜底。
    if not stages:
        # ↓ 方法章节文本。
        method_text = "\n".join(section["text"] for section in sections if section["role"] == "method")
        # ↓ 没有方法章节就用全文。
        method_text = method_text or "\n".join(
            section["text"] for section in sections if section["role"] != "references")
        # ↓ 摘要句子。
        fallback = nlp.textrank_summary(method_text, top_k=3)
        # ↓ 组装“整体流程”阶段。
        stages = [{
            "key": "overview",
            "label_en": STAGE_LABELS["overview"]["en"],
            "label_zh": STAGE_LABELS["overview"]["zh"],
            "steps": [{
                "text": _truncate(sentence, 360),
                "section_key": sections[0]["key"] if sections else "",
                "section_title": sections[0]["title"] if sections else "",
                "confidence": 0.55,
                "keywords": [],
            } for sentence in fallback],
        }]
    # ↓ 方法章节文本，用于生成摘要。
    method_text = "\n".join(section["text"] for section in sections if section["role"] in ("method", "abstract"))
    # ↓ TextRank 摘要。
    summary = nlp.textrank_summary(method_text, top_k=3)
    # ↓ 英文摘要。
    summary_en = " ".join(summary)[:900] or "The paper does not provide an explicit method section."
    # ↓ 中文方法脉络：用阶段中文名 + 代表关键词。
    stage_bits = []
    # ↓ 遍历阶段。
    for stage in stages:
        # ↓ 该阶段关键词：从步骤里汇总。
        step_terms = []
        # ↓ 遍历步骤。
        for step in stage["steps"][:2]:
            # ↓ 取关键词。
            step_terms.extend(step.get("keywords", []))
        # ↓ 去重。
        step_terms = list(dict.fromkeys(step_terms))[:2]
        # ↓ 中文或英文兜底。
        stage_bits.append(stage["label_zh"] + ("（" + _zh_list(step_terms) + "）" if step_terms else ""))
    # ↓ 中文摘要模板。
    summary_zh = "方法脉络：" + " → ".join(stage_bits) + "。每个步骤都可以在下方引用中找到原文出处。"
    # ↓ 返回。
    return {
        "stages": stages,
        "summary_en": summary_en,
        "summary_zh": summary_zh,
        "step_count": sum(len(stage["steps"]) for stage in stages),
    }


# ============================================================================
# 六、思维导图、证据与双语摘要
# ============================================================================

def _build_mindmap(title: str, themes: list[dict], sections: list[dict], keywords: list[dict]) -> dict:
    """构建“论文 → 主题 → 概念”的三层思维导图，节点带原文引用。"""
    # ↓ 章节索引：key → section。
    section_map = {section["key"]: section for section in sections}
    # ↓ 全篇关键词集合：概念节点优先从全篇主线词中选，避免局部噪声进入导图。
    global_terms = {item["term"] for item in keywords}
    # ↓ 节点列表。
    nodes = [{
        "id": "root",
        "label_en": _truncate(title, 60),
        "label_zh": _truncate(title, 60),
        "kind": "paper",
        "size": 46,
        "desc_en": "The paper you are reading. Every branch is derived from its text.",
        "desc_zh": "你正在阅读的论文；每个分支都来自原文。",
        "section_key": "",
        "quote": "",
    }]
    # ↓ 连边。
    edges = []
    # ↓ 已经使用的概念 ID，避免重复节点。
    used_concepts = {}
    # ↓ 遍历主题。
    for theme in themes:
        # ↓ 主题节点 ID。
        theme_id = "theme-" + theme["id"].lower()
        # ↓ 主题节点。
        nodes.append({
            "id": theme_id,
            "label_en": theme["label_en"],
            "label_zh": theme["label_zh"],
            "kind": "theme",
            "size": int(34 + 24 * min(1.0, float(theme.get("explained", 0)) * 3)),
            "desc_en": theme.get("summary_en", ""),
            "desc_zh": theme.get("summary_zh", ""),
            "section_key": "",
            "quote": "",
        })
        # ↓ 根 → 主题。
        edges.append({"source": "root", "target": theme_id, "relation": "contains"})
        # ↓ 汇总该主题下章节的关键词。
        concept_scores = {}
        # ↓ 遍历归属章节。
        for key in theme.get("sections", []):
            # ↓ 章节。
            section = section_map.get(key)
            # ↓ 不存在跳过。
            if not section:
                continue
            # ↓ 遍历章节关键词。
            for item in section.get("keywords", []):
                # ↓ 只保留全篇关键词或术语表词，避免某个章节的偶然词变成概念节点。
                if item["term"] not in global_terms and item["term"] not in GLOSSARY:
                    continue
                # ↓ 累加分数。
                concept_scores[item["term"]] = concept_scores.get(item["term"], 0.0) + float(item["score"])
        # ↓ 取前 3 个概念。
        for term, score in _top_n(concept_scores, 3):
            # ↓ 概念 ID。
            concept_id = "concept-" + _slug(term, "term")
            # ↓ 概念已存在时不重复建节点，只加边。
            if concept_id not in used_concepts:
                # ↓ 术语表解释。
                entry = _glossary_entry(term)
                # ↓ 找一个包含该术语的章节与句子作为引用。
                quote = ""
                # ↓ 引用所属章节。
                quote_section = ""
                # ↓ 遍历主题章节。
                for key in theme.get("sections", []):
                    # ↓ 章节。
                    section = section_map.get(key)
                    # ↓ 不存在跳过。
                    if not section:
                        continue
                    # ↓ 在该章节找句子。
                    for sentence in section.get("sentences", []):
                        # ↓ 命中术语。
                        if _contains_term(sentence, term):
                            # ↓ 记录引用。
                            quote = _truncate(sentence, 220)
                            # ↓ 记录章节。
                            quote_section = key
                            # ↓ 结束双层循环。
                            break
                    # ↓ 已找到引用就停止。
                    if quote:
                        break
                # ↓ 创建概念节点。
                nodes.append({
                    "id": concept_id,
                    "label_en": term,
                    "label_zh": str(entry.get("zh", "") or term),
                    "kind": "concept",
                    "size": int(20 + 16 * min(1.0, score)),
                    "desc_en": str(
                        entry.get("plain_en", "") or ("A key term extracted by TF-IDF from the linked sections.")),
                    "desc_zh": str(entry.get("plain_zh", "") or ("由 TF-IDF 从相关章节抽取的关键术语。")),
                    "section_key": quote_section,
                    "quote": quote,
                })
                # ↓ 记录已使用。
                used_concepts[concept_id] = term
            # ↓ 主题 → 概念。
            edges.append({"source": theme_id, "target": concept_id, "relation": "mentions"})
    # ↓ 如果概念节点太少，用全篇关键词补充一个“关键术语”主题。
    if len(used_concepts) < 3:
        # ↓ 补充主题 ID。
        extra_id = "theme-keyterms"
        # ↓ 主题节点。
        nodes.append({
            "id": extra_id,
            "label_en": "Key terms",
            "label_zh": "关键术语",
            "kind": "theme",
            "size": 34,
            "desc_en": "Terms that appear frequently across the paper.",
            "desc_zh": "在全文中反复出现的关键术语。",
            "section_key": "",
            "quote": "",
        })
        # ↓ 连边。
        edges.append({"source": "root", "target": extra_id, "relation": "contains"})
        # ↓ 取前 3 个关键词。
        for item in keywords[:3]:
            # ↓ 概念 ID。
            concept_id = "concept-" + _slug(item["term"], "term")
            # ↓ 已存在则只加边。
            if concept_id in used_concepts:
                # ↓ 加边。
                edges.append({"source": extra_id, "target": concept_id, "relation": "mentions"})
                # ↓ 继续。
                continue
            # ↓ 创建节点。
            entry = _glossary_entry(item["term"])
            # ↓ 创建。
            nodes.append({
                "id": concept_id,
                "label_en": item["term"],
                "label_zh": item.get("zh") or item["term"],
                "kind": "concept",
                "size": 24,
                "desc_en": str(entry.get("plain_en", "") or "A frequent term in the paper."),
                "desc_zh": str(entry.get("plain_zh", "") or "论文中频繁出现的术语。"),
                "section_key": "",
                "quote": "",
            })
            # ↓ 记录。
            used_concepts[concept_id] = item["term"]
            # ↓ 加边。
            edges.append({"source": extra_id, "target": concept_id, "relation": "mentions"})
    # ↓ 返回图结构。
    return {"nodes": nodes, "edges": edges}


def _build_evidence(contributions: list[dict], method: dict, digest: dict) -> list[dict]:
    """汇总所有可点击的证据引用，并去重。"""
    # ↓ 结果。
    evidence = []
    # ↓ 已使用的文本指纹。
    seen = set()

    # ↓ 内部追加函数。
    def add(text: str, section_key: str, section_title: str, kind: str, confidence: float):
        # ↓ 指纹：去掉空白与标点后取前 80 字符。
        fingerprint = re.sub(r"\W+", "", str(text).lower())[:80]
        # ↓ 重复或空文本跳过。
        if not fingerprint or fingerprint in seen:
            # ↓ 返回。
            return
        # ↓ 记录指纹。
        seen.add(fingerprint)
        # ↓ 追加。
        evidence.append({
            "id": "E" + str(len(evidence) + 1),
            "text": _truncate(text, 420),
            "section_key": section_key,
            "section_title": section_title,
            "kind": kind,
            "confidence": _round(confidence, 3),
        })

    # ↓ 贡献引用。
    for item in contributions:
        # ↓ 追加。
        add(item["text"], item["section_key"], item["section_title"], "contribution", item["confidence"])
    # ↓ 方法步骤引用。
    for stage in method.get("stages", []):
        # ↓ 遍历步骤。
        for step in stage.get("steps", []):
            # ↓ 追加。
            add(step["text"], step["section_key"], step["section_title"], "method", step["confidence"])
    # ↓ 摘要引用。
    for item in digest.get("sections", []):
        # ↓ 追加。
        add(item.get("evidence", ""), item.get("section_key", ""), item.get("section_title", ""), "digest",
            item.get("confidence", 0.6))
    # ↓ 返回前 24 条。
    return evidence[:24]


# ↓ 各角色的“通俗解读”模板；{kw} 会被替换成关键词。
ROLE_TEMPLATES = {
    "abstract": {
        "en": "In plain terms: this section states the problem and the headline result. Key terms: {kw}.",
        "zh": "通俗解读：本节交代研究问题与主要结论，关键词是{kw}。",
    },
    "introduction": {
        "en": "In plain terms: the authors motivate the problem, compare it with prior work, and list what they add. Key terms: {kw}.",
        "zh": "通俗解读：作者说明研究动机、与已有工作的差异，并列出本文贡献；关键词是{kw}。",
    },
    "method": {
        "en": "In plain terms: this section explains how the method works, from inputs to training and inference. Key terms: {kw}.",
        "zh": "通俗解读：本节解释方法如何运作，从输入到训练与推理；关键词是{kw}。",
    },
    "experiment": {
        "en": "In plain terms: this section defines the data, baselines, and metrics used to test the claim. Key terms: {kw}.",
        "zh": "通俗解读：本节说明用来检验结论的数据、基线与评价指标；关键词是{kw}。",
    },
    "results": {
        "en": "In plain terms: this section reports what happened, including where the method succeeds and where it fails. Key terms: {kw}.",
        "zh": "通俗解读：本节报告实际结果，包括方法成功与失败的地方；关键词是{kw}。",
    },
    "conclusion": {
        "en": "In plain terms: this section restates the contribution and the evidence that supports it. Key terms: {kw}.",
        "zh": "通俗解读：本节重申贡献以及支撑它的证据；关键词是{kw}。",
    },
    "limitations": {
        "en": "In plain terms: this section says when the claim may not hold and what remains to be done. Key terms: {kw}.",
        "zh": "通俗解读：本节说明结论可能失效的条件，以及仍需完成的工作；关键词是{kw}。",
    },
}


def _build_digest(sections: list[dict], contributions: list[dict], method: dict, keywords: list[dict]) -> dict:
    """生成中英双语通俗摘要：抽取式英文 + 模板化中文 + N-gram 语言模型重排。"""
    # ↓ 章节级摘要。
    digest_sections = []
    # ↓ 每种角色只取第一节，避免重复。
    used_roles = set()
    # ↓ 角色顺序。
    role_order = ["abstract", "introduction", "method", "experiment", "results", "conclusion", "limitations"]
    # ↓ 遍历角色。
    for role in role_order:
        # ↓ 找第一个该角色章节。
        section = next((item for item in sections if item["role"] == role and item["words"] >= 20), None)
        # ↓ 找不到跳过。
        if not section or role in used_roles:
            continue
        # ↓ 标记已用。
        used_roles.add(role)
        # ↓ TextRank 摘要两句。
        summary = nlp.textrank_summary(section["text"], top_k=2)
        # ↓ 英文摘要。
        summary_en = " ".join(summary)[:700] or _truncate(section["text"], 300)
        # ↓ 关键词（中文优先）。
        kw_terms = [item["term"] for item in section.get("keywords", [])[:3]]
        # ↓ 中英文关键词串。
        kw_en = ", ".join(kw_terms) or "the section topic"
        # ↓ 中文关键词串。
        kw_zh = _zh_list(kw_terms) or "本节主题"
        # ↓ 模板。
        template = ROLE_TEMPLATES.get(role, ROLE_TEMPLATES["introduction"])
        # ↓ 置信度：角色权重 + 关键词数量。
        confidence = min(0.95, 0.45 + 0.35 * float(section.get("role_weight", 0.5)) + 0.02 * len(kw_terms))
        # ↓ 追加。
        digest_sections.append({
            "section_key": section["key"],
            "section_title": section["title"],
            "section_title_zh": section["role_zh"],
            "role": role,
            "summary_en": summary_en,
            "plain_en": template["en"].format(kw=kw_en),
            "plain_zh": template["zh"].format(kw=kw_zh),
            "keywords": kw_terms,
            "evidence": _truncate(summary[0] if summary else section["text"], 320),
            "confidence": _round(confidence, 3),
        })
    # ↓ 英文 TL;DR：取前三条贡献句，并截断到适合阅读的长度。
    tldr_en = [_truncate(item["text"], 260) for item in contributions[:3]]
    # ↓ 不够三条时用章节摘要补齐。
    if len(tldr_en) < 3:
        # ↓ 遍历摘要。
        for item in digest_sections:
            # ↓ 已够则停止。
            if len(tldr_en) >= 3:
                break
            # ↓ 补充。
            if item["summary_en"] and item["summary_en"] not in tldr_en:
                tldr_en.append(_truncate(item["summary_en"], 240))
    # ↓ 中文 TL;DR：主题、贡献、方法三条模板化意译。
    top_kw_zh = _zh_list([item["term"] for item in keywords[:3]]) or "论文主题"
    # ↓ 第一条贡献的中文动作。
    action_zh = "提出"
    # ↓ 如果存在贡献句，按其线索词映射动作。
    if contributions:
        # ↓ 线索映射。
        cue_map = {"propose": "提出", "contribution": "强调", "result": "报告", "novelty": "引入", "release": "发布",
                   "focus": "聚焦于", "statement": "说明"}
        # ↓ 取动作。
        action_zh = cue_map.get(contributions[0].get("cue", "propose"), "提出")
        # ↓ 尝试从贡献句中取中文关键词。
        contrib_terms = [item["term"] for item in keywords[:8] if
                         _contains_term(contributions[0]["text"], item["term"])][:2]
    else:
        # ↓ 没有贡献句时用全篇关键词。
        contrib_terms = [item["term"] for item in keywords[:2]]
    # ↓ 贡献中文关键词。
    contrib_kw = _zh_list(contrib_terms) or top_kw_zh
    # ↓ 方法阶段中文串。
    stage_names = " → ".join(stage["label_zh"] for stage in method.get("stages", [])) or "整体流程"
    # ↓ 中文三条。
    tldr_zh = [
        "研究主题：围绕" + top_kw_zh + "展开。",
        "主要贡献：作者" + action_zh + "与" + contrib_kw + "相关的方法或发现。",
        "方法脉络：" + stage_names + "；具体证据见下方引用。",
    ]
    # ↓ 英文通俗开头候选：措辞中性，避免编造事实。
    candidates = []
    # ↓ 关键词英文。
    kw_en_terms = [item["term"] for item in keywords[:3]] or ["the paper topic"]
    # ↓ 候选 1。
    candidates.append("In plain words, the paper focuses on " + kw_en_terms[0] + " and " + (
        kw_en_terms[1] if len(kw_en_terms) > 1 else "its applications") + ". It presents a method built around " + (
                          kw_en_terms[2] if len(
                              kw_en_terms) > 2 else "the reported approach") + " and evaluates it in the reported setup.")
    # ↓ 候选 2。
    candidates.append("In short, the work connects " + kw_en_terms[0] + " with " + (kw_en_terms[1] if len(
        kw_en_terms) > 1 else "an applied problem") + ", then reports experiments that test this connection.")
    # ↓ 候选 3。
    candidates.append("The central idea is " + kw_en_terms[0] + ": the authors describe a method related to " + (
        kw_en_terms[1] if len(
            kw_en_terms) > 1 else "their research question") + " and provide evidence from their experiments.")
    # ↓ 用字符级 N-gram 语言模型给候选打分：困惑度越低越流畅。
    scored = []
    # ↓ 遍历候选。
    for candidate in candidates:
        # ↓ 困惑度；模型未就绪时返回 inf。
        perplexity = BRAIN.ngram.perplexity(candidate) if BRAIN.ready else float("inf")
        # ↓ 记录。
        scored.append((perplexity, candidate))
    # ↓ 按困惑度升序，选最流畅的一条；inf 也能正常比较。
    scored.sort(key=lambda item: item[0])
    # ↓ 最佳候选。
    plain_en = scored[0][1] if scored else candidates[0]
    # ↓ 语言模型分数；inf 显示为 0。
    lm_score = _round(scored[0][0], 2) if scored and math.isfinite(scored[0][0]) else 0.0
    # ↓ 中文整体通俗开头。
    plain_zh = "通俗地说，这篇论文围绕" + top_kw_zh + "展开，核心方法涉及" + (
        contrib_kw if contrib_kw else "其研究问题") + "，并用实验检验其有效性。中文为模板化意译，逐句证据请以下方英文引用为准。"
    # ↓ 返回。
    return {
        "tldr_en": tldr_en[:3],
        "tldr_zh": tldr_zh,
        "plain_en": plain_en,
        "plain_zh": plain_zh,
        "sections": digest_sections,
        "lm_score": lm_score,
        "lm_variant": candidates.index(plain_en) + 1 if plain_en in candidates else 1,
        "note": "English bullets are extractive quotes; Chinese bullets are template-based paraphrases. Always check the evidence quotes.",
        "note_zh": "英文要点为原文抽取，中文要点为模板化意译；请始终对照下方英文证据引用。",
    }


def _build_definitions(keywords: list[dict]) -> list[dict]:
    """为前几个关键词附上术语表解释或检索到的背景段落。"""
    # ↓ 结果。
    definitions = []
    # ↓ 已用术语。
    used = set()
    # ↓ 先查术语表。
    for item in keywords[:8]:
        # ↓ 查表。
        entry = _glossary_entry(item["term"])
        # ↓ 命中且有解释。
        if entry and entry.get("plain_en"):
            # ↓ 去重。
            if item["term"] in used:
                continue
            # ↓ 标记。
            used.add(item["term"])
            # ↓ 追加。
            definitions.append({
                "term": item["term"],
                "term_zh": str(entry.get("zh", "")),
                "plain_en": str(entry.get("plain_en", "")),
                "plain_zh": str(entry.get("plain_zh", "")),
                "source": "glossary",
                "score": 0.9,
            })
        # ↓ 最多 4 条术语表解释，给检索背景留出位置。
        if len(definitions) >= 4:
            break
    # ↓ 始终做一次离线检索：即使术语表有解释，也补 1~2 条背景段落，体现 RAG 的召回环节。
    if BRAIN.ready:
        # ↓ 查询词。
        query = " ".join(item["term"] for item in keywords[:6]) or "paper reading"
        # ↓ 检索。
        hits = BRAIN.retrieve(query, k=3)
        # ↓ 逐条。
        for hit in hits:
            # ↓ 文本指纹。
            text = _truncate(hit["text"], 360)
            # ↓ 重复跳过。
            if not text or text in {item["plain_en"] for item in definitions}:
                continue
            # ↓ 追加。
            definitions.append({
                "term": "background",
                "term_zh": "背景知识",
                "plain_en": text,
                "plain_zh": "来自离线知识库的背景说明，用于解释论文中的术语。",
                "source": "corpus",
                "score": _round(hit["score"], 3),
            })
            # ↓ 最多 5 条。
            if len(definitions) >= 5:
                break
    # ↓ 返回。
    return definitions


# ============================================================================
# 七、分析主流程
# ============================================================================

def analyze_document(title: str, authors: str, text: str, venue: str = "") -> dict:
    """把一篇论文从纯文本转成完整分析结果（不依赖数据库与请求上下文）。

    该函数是纯函数：同样的输入总是得到同样的输出，便于训练脚本复用来评估抽取质量。
    """
    # ↓ 清洗文本。
    clean = _clean_text(text)
    # ↓ 章节切分。
    sections = _segment_sections(clean)
    # ↓ 章节关键词。
    _extract_section_keywords(sections)
    # ↓ 全篇关键词。
    keywords = _aggregate_keywords(sections, title)
    # ↓ LSA 主题。
    themes = _fit_themes(sections, keywords)
    # ↓ 贡献抽取。
    contributions = _extract_contributions(sections, keywords)
    # ↓ 方法抽取。
    method = _extract_method(sections, keywords)
    # ↓ 双语摘要。
    digest = _build_digest(sections, contributions, method, keywords)
    # ↓ 思维导图。
    mindmap = _build_mindmap(title, themes, sections, keywords)
    # ↓ 证据。
    evidence = _build_evidence(contributions, method, digest)
    # ↓ 术语解释。
    definitions = _build_definitions(keywords)
    # ↓ 统计口径。
    words = _word_count(clean)
    # ↓ 句子总数。
    sentence_count = sum(len(item["sentences"]) for item in sections)
    # ↓ 贡献平均置信度。
    contribution_mean = float(np.mean([item["confidence"] for item in contributions])) if contributions else 0.5
    # ↓ 方法平均置信度。
    method_steps = [step for stage in method["stages"] for step in stage["steps"]]
    method_mean = float(np.mean([step["confidence"] for step in method_steps])) if method_steps else 0.5
    # ↓ 章节覆盖率：6 个以上章节视为完整。
    coverage = min(1.0, len(sections) / 6.0)
    # ↓ 总置信度。
    confidence = 0.45 * contribution_mean + 0.30 * method_mean + 0.25 * coverage
    # ↓ 论文困惑度：只取前 4000 字符，控制耗时。
    paper_perplexity = BRAIN.ngram.perplexity(clean[:4000]) if BRAIN.ready and len(clean) > 20 else 0.0
    # ↓ 主题解释方差总和。
    explained_total = sum(float(theme.get("explained", 0)) for theme in themes)
    # ↓ 章节输出：去掉内部使用的句子数组，减小响应体积。
    section_payload = []
    # ↓ 遍历章节。
    for section in sections:
        # ↓ 追加。
        section_payload.append({
            "key": section["key"],
            "title": section["title"],
            "title_zh": section["title_zh"],
            "role": section["role"],
            "role_zh": section["role_zh"],
            "role_desc_en": section["role_desc_en"],
            "role_desc_zh": section["role_desc_zh"],
            "level": section["level"],
            "words": section["words"],
            "text": section["text"],
            "keywords": section["keywords"],
            "theme": section["theme"],
            "theme_zh": section.get("theme_zh", ""),
            "sentence_count": len(section["sentences"]),
        })
    # ↓ 组装返回。
    return {
        "title": title,
        "authors": authors,
        "venue": venue,
        "language": "zh" if len(re.findall(r"[\u4e00-\u9fa5]", clean)) > len(clean) * 0.15 else "en",
        "stats": {
            "words": words,
            "sections": len(sections),
            "sentences": sentence_count,
            "reading_minutes": max(1, int(math.ceil(words / 220.0))),
        },
        "sections": section_payload,
        "keywords": keywords,
        "themes": [
            {
                "id": theme["id"],
                "label_en": theme["label_en"],
                "label_zh": theme["label_zh"],
                "explained": theme["explained"],
                "terms": theme["terms"],
                "sections": theme["sections"],
                "summary_en": theme["summary_en"],
                "summary_zh": theme["summary_zh"],
            } for theme in themes
        ],
        "contributions": contributions,
        "method": method,
        "digest": digest,
        "mindmap": mindmap,
        "evidence": evidence,
        "definitions": definitions,
        "confidence": _round(confidence, 3),
        "model": {
            "keyword_method": "TF-IDF (L2-normalized)",
            "theme_method": "LSA / truncated SVD",
            "sentence_method": "TextRank (PageRank)",
            "digest_method": "TextRank + retrieval + character n-gram reranking",
            "lsa_components": len(themes),
            "lsa_explained": _round(explained_total, 4),
            "ngram_perplexity": _round(paper_perplexity, 2),
            "lm_rerank_score": digest.get("lm_score", 0),
            "global": {
                "documents": int(MODEL_META.get("corpus_documents", 0) or 0),
                "vocabulary": int(MODEL_META.get("vocabulary", 0) or 0),
                "keyword_hit_rate": _round(MODEL_META.get("keyword_hit_rate", 0), 3),
                "ngram_perplexity": _round(MODEL_META.get("ngram_perplexity", 0), 2),
            },
        },
    }


def _summary_of(analysis: dict) -> dict:
    """从完整分析中抽取列表页需要的轻量字段。"""
    # ↓ 返回。
    return {
        "word_count": int(analysis.get("stats", {}).get("words", 0)),
        "section_count": int(analysis.get("stats", {}).get("sections", 0)),
        "confidence": _round(analysis.get("confidence", 0), 3),
        "top_keywords": [item["term"] for item in analysis.get("keywords", [])[:8]],
    }


# ============================================================================
# 八、数据库表与种子数据
# ============================================================================

# ↓ 业务表：一条记录就是论文库里的一篇论文。
SCHEMA = """
         -- ↓ 论文表：正文、元信息、分析结果都保存在这里，便于离线检索与回顾。
         CREATE TABLE IF NOT EXISTS papers
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键，自增
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户；普通用户只能访问自己的记录
             title
             TEXT
             NOT
             NULL,          -- 论文标题
             authors
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 作者
             venue
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 期刊/会议/来源
             source_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 上传文件名（如果来自上传）
             text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 论文正文
             notes
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 用户笔记（可编辑）
             word_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 词数
             section_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 章节数
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 整体置信度
             top_keywords
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 前 8 个关键词（JSON 字符串）
             analysis_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果（JSON 字符串）
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间（UTC ISO）
             updated_at
             TEXT
             NOT
             NULL           -- 最后修改时间
         );
-- ↓ 按用户与时间查询的索引：资料库列表默认按最新在前。
         CREATE INDEX IF NOT EXISTS idx_papers_user_time ON papers(user_id, created_at DESC); \
         """


def _ensure_schema(conn) -> None:
    """执行建表脚本（幂等）。"""
    # ↓ executescript 可以一次执行多条 SQL。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建业务表，并在首次启动时为 demo 用户导入并分析内置示例论文。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 已有数据则直接返回，保证重复启动不重复插入。
    count = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
    # ↓ 非空返回。
    if count:
        return
    # ↓ 找到 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到就不插入，避免外键悬空。
    if not demo:
        return
    # ↓ 逐个示例论文。
    for sample in SAMPLE_PAPERS:
        # ↓ 基本字段。
        title = str(sample.get("title", "Untitled paper"))
        authors = str(sample.get("authors", ""))
        venue = str(sample.get("venue", ""))
        text = _clean_text(sample.get("text", ""))
        # ↓ 分析失败不应阻止启动，但要记录日志。
        try:
            # ↓ 运行完整分析。
            analysis = analyze_document(title, authors, text, venue)
            # ↓ 摘要字段。
            summary = _summary_of(analysis)
            # ↓ 当前时间。
            now = db.now_iso()
            # ↓ 插入。
            conn.execute(
                "INSERT INTO papers(user_id, title, authors, venue, source_name, text, notes, word_count, section_count, confidence, top_keywords, analysis_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    demo[0], title, authors, venue, "", text, "",
                    summary["word_count"], summary["section_count"], summary["confidence"],
                    json.dumps(summary["top_keywords"], ensure_ascii=False),
                    json.dumps(analysis, ensure_ascii=False), now, now,
                ),
            )
        except Exception:
            # ↓ 记录完整堆栈；继续处理下一篇。
            LOGGER.exception("Failed to analyze seeded paper: %s", title)
    # ↓ 提交。
    conn.commit()


# ============================================================================
# 九、数据库行与响应结构
# ============================================================================

def _owned_paper(paper_id: int) -> dict | None:
    """读取论文并校验归属：管理员可访问全部，普通用户只能访问自己的。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM papers WHERE id = ?", (paper_id,), one=True)
    # ↓ 不存在。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属不符返回 None（对外表现为 404，避免泄露记录是否存在）。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _paper_summary(row: dict) -> dict:
    """把数据库行转成资料库列表项。"""
    # ↓ 解析关键词。
    try:
        keywords = json.loads(row.get("top_keywords") or "[]")
    except Exception:
        # ↓ 损坏时返回空列表。
        keywords = []
    # ↓ 返回。
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "authors": row["authors"],
        "venue": row["venue"],
        "source_name": row["source_name"],
        "notes": row["notes"],
        "word_count": int(row["word_count"]),
        "section_count": int(row["section_count"]),
        "confidence": _round(row["confidence"], 3),
        "top_keywords": keywords,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "is_mine": bool(row.get("user_id")),
    }


def _paper_analysis(row: dict) -> dict:
    """解析并补全论文的完整分析结果。"""
    # ↓ 解析 JSON。
    try:
        analysis = json.loads(row.get("analysis_json") or "{}")
    except Exception:
        # ↓ 损坏时给空结构。
        analysis = {}
    # ↓ 补上数据库元信息，前端只处理一个对象。
    analysis["id"] = int(row["id"])
    analysis["title"] = row["title"]
    analysis["authors"] = row["authors"]
    analysis["venue"] = row["venue"]
    analysis["notes"] = row["notes"]
    analysis["source_name"] = row["source_name"]
    analysis["created_at"] = row["created_at"]
    analysis["updated_at"] = row["updated_at"]
    # ↓ 返回。
    return analysis


def _read_uploaded_text(stored_name: str) -> tuple[str, str]:
    """安全读取用户上传的文本文件，返回 (文本, 文件名)。"""
    # ↓ 只取纯文件名，禁止目录穿越。
    name = os.path.basename(str(stored_name or ""))
    # ↓ 与原值不一致说明包含路径分隔符。
    if not name or name != str(stored_name) or name.startswith("."):
        raise ValueError("Invalid stored file name.")
    # ↓ 扩展名。
    ext = os.path.splitext(name)[1].lower()
    # ↓ 只接受纯文本格式；PDF/DOCX 需要额外解析库，本项目诚实拒绝。
    if ext not in (".txt", ".md", ".markdown", ".log"):
        raise ValueError("Only .txt, .md and .log files are supported. Please paste the text instead.")
    # ↓ 完整路径。
    path = os.path.join(config.UPLOAD_DIR, name)
    # ↓ 文件必须存在。
    if not os.path.isfile(path):
        raise FileNotFoundError("The uploaded file was not found on disk.")
    # ↓ 读取二进制。
    with open(path, "rb") as fh:
        # ↓ 最多读取 400KB，避免超大文件拖慢分析。
        raw = fh.read(400 * 1024)
    # ↓ 依次尝试常见编码。
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        # ↓ 尝试解码。
        try:
            # ↓ 成功返回。
            return raw.decode(encoding), name
        except UnicodeDecodeError:
            # ↓ 失败继续尝试下一种编码。
            continue
    # ↓ 全部失败时忽略错误字符，保证仍可分析。
    return raw.decode("utf-8", errors="ignore"), name


# ============================================================================
# 十、HTTP 路由
# ============================================================================

@bp.get("/ping")
@login_required
def ping():
    """连通性自检：返回当前用户、模块名与模型状态。"""
    # ↓ 返回。
    return jsonify({"ok": True, "module": "paper_reader", "user": g.user["username"], "model_ready": bool(MODEL_META)})


@bp.get("/samples")
@login_required
def samples():
    """返回内置示例论文的元信息与摘要，前端用于“一键载入示例”。"""
    # ↓ 结果。
    items = []
    # ↓ 遍历示例。
    for sample in SAMPLE_PAPERS:
        # ↓ 追加轻量字段。
        items.append({
            "key": sample.get("key", ""),
            "title": sample.get("title", ""),
            "authors": sample.get("authors", ""),
            "venue": sample.get("venue", ""),
            "year": sample.get("year", 0),
            "tags": sample.get("tags", []),
            "abstract": sample.get("abstract", ""),
            "words": _word_count(sample.get("text", "")),
            "sections_hint": str(sample.get("text", "")).count("\n## "),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.post("/papers")
@login_required
def create_paper():
    """分析并保存一篇论文：支持粘贴文本、上传文件与服务端示例。"""
    # ↓ 解析 JSON。
    data = request.get_json(silent=True) or {}
    # ↓ 标题、作者、来源。
    title = str(data.get("title", "")).strip()[:200]
    # ↓ 作者。
    authors = str(data.get("authors", "")).strip()[:200]
    # ↓ 来源。
    venue = str(data.get("venue", "")).strip()[:160]
    # ↓ 正文。
    text = str(data.get("text", "")).strip()
    # ↓ 上传文件名。
    stored_name = str(data.get("stored_name", "")).strip()
    # ↓ 示例 key。
    sample_key = str(data.get("sample_key", "")).strip()
    # ↓ 原始文件名。
    source_name = ""
    # ↓ 示例优先：用内置正文覆盖。
    if sample_key:
        # ↓ 查找示例。
        sample = SAMPLE_BY_KEY.get(sample_key)
        # ↓ 找不到返回 404。
        if not sample:
            return jsonify(
                {"ok": False, "error": "sample_not_found", "message": "This sample paper does not exist."}), 404
        # ↓ 填充字段。
        title = title or str(sample.get("title", ""))
        # ↓ 作者。
        authors = authors or str(sample.get("authors", ""))
        # ↓ 来源。
        venue = venue or str(sample.get("venue", ""))
        # ↓ 正文。
        text = str(sample.get("text", ""))
    # ↓ 没有正文但提供了上传文件：从磁盘读取。
    elif not text and stored_name:
        # ↓ 读取失败给出明确提示。
        try:
            # ↓ 读取。
            text, source_name = _read_uploaded_text(stored_name)
        except (ValueError, FileNotFoundError) as exc:
            # ↓ 返回 400。
            return jsonify({"ok": False, "error": "upload_read_failed", "message": str(exc)}), 400
        # ↓ 从上传登记表取回用户看到的原始文件名，避免标题变成“时间戳_随机串”。
        upload_row = db.query(
            "SELECT original_name FROM uploads WHERE stored_name = ? AND user_id = ? ORDER BY id DESC",
            (stored_name, g.user["id"]), one=True,
        )
        # ↓ 有原始名就覆盖。
        if upload_row and upload_row.get("original_name"):
            # ↓ 使用原始名。
            source_name = str(upload_row["original_name"])
        # ↓ 标题缺省用文件名（去掉可能的平台前缀与扩展名）。
        if not title:
            # ↓ 去前缀。
            base = re.sub(r"^\d{9,}_[0-9a-fA-F]{6,}_?", "", os.path.splitext(source_name)[0])
            # ↓ 赋值。
            title = base.replace("_", " ").replace("-", " ").strip()[:200] or "Uploaded paper"
    # ↓ 清洗正文。
    text = _clean_text(text)
    # ↓ 正文过短时拒绝，避免分析出空结果。
    if _word_count(text) < 40:
        return jsonify({"ok": False, "error": "too_short",
                        "message": "Please provide at least about 40 words of paper text."}), 400
    # ↓ 限制正文长度，防止一次请求拖慢服务器。
    text = text[:120000]
    # ↓ 标题缺省：用第一行非空文本。
    if not title:
        # ↓ 第一行。
        first = next((line.strip() for line in text.split("\n") if line.strip()), "Untitled paper")
        # ↓ 去掉 Markdown 井号。
        title = _strip_heading(first)[:200] or "Untitled paper"
    # ↓ 运行分析。
    analysis = analyze_document(title, authors, text, venue)
    # ↓ 统计摘要。
    summary = _summary_of(analysis)
    # ↓ 时间。
    now = db.now_iso()
    # ↓ 写入数据库。
    paper_id = db.execute(
        "INSERT INTO papers(user_id, title, authors, venue, source_name, text, notes, word_count, section_count, confidence, top_keywords, analysis_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            g.user["id"], title, authors, venue, source_name, text, "",
            summary["word_count"], summary["section_count"], summary["confidence"],
            json.dumps(summary["top_keywords"], ensure_ascii=False),
            json.dumps(analysis, ensure_ascii=False), now, now,
        ),
    )
    # ↓ 写审计。
    db.write_audit("paper.analyze", "paper=" + str(paper_id) + " words=" + str(summary["word_count"]))
    # ↓ 给分析结果补上 id 与时间，前端可直接展示。
    analysis["id"] = paper_id
    analysis["created_at"] = now
    analysis["updated_at"] = now
    # ↓ 返回。
    return jsonify({"ok": True, "paper": {"id": paper_id, **summary, "title": title, "authors": authors, "venue": venue,
                                          "source_name": source_name, "notes": "", "created_at": now,
                                          "updated_at": now}, "analysis": analysis})


@bp.get("/papers")
@login_required
def list_papers():
    """列出当前用户的论文库；管理员可用 ?all=1 查看全部。"""
    # ↓ 管理员且请求全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        # ↓ 全部记录。
        rows = db.query("SELECT * FROM papers ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 只看自己的。
        rows = db.query("SELECT * FROM papers WHERE user_id = ? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    # ↓ 返回。
    return jsonify({"ok": True, "items": [_paper_summary(row) for row in rows], "scope": "all" if show_all else "mine"})


@bp.get("/papers/<int:paper_id>")
@login_required
def get_paper(paper_id: int):
    """返回单篇论文的完整分析结果。"""
    # ↓ 读取并校验归属。
    row = _owned_paper(paper_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Paper not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "paper": _paper_summary(row), "analysis": _paper_analysis(row)})


@bp.patch("/papers/<int:paper_id>")
@login_required
def update_paper(paper_id: int):
    """更新论文标题、作者、来源或笔记（资料库的重命名/编辑操作）。"""
    # ↓ 校验归属。
    row = _owned_paper(paper_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Paper not found."}), 404
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 逐字段取新值，缺省保留旧值。
    title = str(data.get("title", row["title"])).strip()[:200] or row["title"]
    # ↓ 作者。
    authors = str(data.get("authors", row["authors"])).strip()[:200]
    # ↓ 来源。
    venue = str(data.get("venue", row["venue"])).strip()[:160]
    # ↓ 笔记。
    notes = str(data.get("notes", row["notes"])).strip()[:4000]
    # ↓ 更新时间。
    now = db.now_iso()
    # ↓ 更新。
    db.execute(
        "UPDATE papers SET title=?, authors=?, venue=?, notes=?, updated_at=? WHERE id=?",
        (title, authors, venue, notes, now, paper_id),
    )
    # ↓ 同步分析结果里的标题字段，避免详情页显示旧标题。
    try:
        # ↓ 解析。
        analysis = json.loads(row["analysis_json"] or "{}")
        # ↓ 更新。
        analysis["title"] = title
        analysis["authors"] = authors
        analysis["venue"] = venue
        analysis["notes"] = notes
        # ↓ 写回。
        db.execute("UPDATE papers SET analysis_json=? WHERE id=?", (json.dumps(analysis, ensure_ascii=False), paper_id))
    except Exception:
        # ↓ 解析失败时只更新主表，不影响用户操作。
        pass
    # ↓ 审计。
    db.write_audit("paper.update", "paper=" + str(paper_id))
    # ↓ 读取最新行。
    updated = db.query("SELECT * FROM papers WHERE id = ?", (paper_id,), one=True)
    # ↓ 返回。
    return jsonify({"ok": True, "paper": _paper_summary(updated)})


@bp.delete("/papers/<int:paper_id>")
@login_required
def delete_paper(paper_id: int):
    """删除一篇论文。"""
    # ↓ 校验归属。
    row = _owned_paper(paper_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Paper not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
    # ↓ 审计。
    db.write_audit("paper.delete", "paper=" + str(paper_id))
    # ↓ 返回。
    return jsonify({"ok": True})


def _export_markdown(row: dict, analysis: dict) -> str:
    """把分析结果转成 Markdown 报告，供用户下载与二次编辑。"""
    # ↓ 收集行。
    lines = []
    # ↓ 标题。
    lines.append("# " + row["title"])
    # ↓ 元信息。
    lines.append("")
    lines.append("- Authors: " + (row["authors"] or "—"))
    lines.append("- Venue: " + (row["venue"] or "—"))
    lines.append("- Words: " + str(row["word_count"]) + " · Sections: " + str(row["section_count"]))
    lines.append("- Generated: " + db.now_iso() + " by Academic Paper Reader (offline)")
    lines.append("")
    # ↓ 英文 TL;DR。
    lines.append("## TL;DR (English, extractive)")
    # ↓ 逐条。
    for item in analysis.get("digest", {}).get("tldr_en", []):
        # ↓ 列表项。
        lines.append("- " + item)
    # ↓ 中文摘要。
    lines.append("")
    lines.append("## 通俗摘要（中文，模板化意译）")
    # ↓ 逐条。
    for item in analysis.get("digest", {}).get("tldr_zh", []):
        # ↓ 列表项。
        lines.append("- " + item)
    # ↓ 贡献。
    lines.append("")
    lines.append("## Core contributions")
    # ↓ 逐条。
    for item in analysis.get("contributions", []):
        # ↓ 带置信度与章节。
        lines.append(
            "- [" + str(int(float(item.get("confidence", 0)) * 100)) + "%] " + item.get("text", "") + " (" + item.get(
                "section_title", "") + ")")
    # ↓ 方法。
    lines.append("")
    lines.append("## Method pipeline")
    # ↓ 逐阶段。
    for stage in analysis.get("method", {}).get("stages", []):
        # ↓ 阶段标题。
        lines.append("### " + stage.get("label_en", "") + " / " + stage.get("label_zh", ""))
        # ↓ 步骤。
        for step in stage.get("steps", []):
            # ↓ 列表项。
            lines.append("- " + step.get("text", ""))
    # ↓ 主题。
    lines.append("")
    lines.append("## Latent themes (LSA)")
    # ↓ 逐主题。
    for theme in analysis.get("themes", []):
        # ↓ 主题行。
        lines.append(
            "- **" + theme.get("label_en", "") + "** / " + theme.get("label_zh", "") + " — explained variance " + str(
                theme.get("explained", 0)))
    # ↓ 章节。
    lines.append("")
    lines.append("## Section digest")
    # ↓ 逐节。
    for section in analysis.get("sections", []):
        # ↓ 标题。
        lines.append("### " + section.get("title", "") + " (" + section.get("role_zh", "") + ", " + str(
            section.get("words", 0)) + " words)")
        # ↓ 关键词。
        lines.append("- Keywords: " + ", ".join(item.get("term", "") for item in section.get("keywords", [])))
        # ↓ 正文前 600 字符。
        lines.append("")
        lines.append(_truncate(section.get("text", ""), 600))
        # ↓ 空行。
        lines.append("")
    # ↓ 证据。
    lines.append("## Evidence quotes")
    # ↓ 逐条。
    for item in analysis.get("evidence", []):
        # ↓ 引用格式。
        lines.append("> " + item.get("text", "") + "  — *" + item.get("section_title", "") + "* (" + str(
            int(float(item.get("confidence", 0)) * 100)) + "%)")
        # ↓ 空行。
        lines.append("")
    # ↓ 模型说明。
    lines.append("## Model card")
    # ↓ 方法。
    model = analysis.get("model", {})
    # ↓ 逐项。
    lines.append("- Keywords: " + str(model.get("keyword_method", "")))
    lines.append("- Themes: " + str(model.get("theme_method", "")))
    lines.append("- Sentences: " + str(model.get("sentence_method", "")))
    lines.append("- Digest: " + str(model.get("digest_method", "")))
    # ↓ 免责声明。
    lines.append("")
    lines.append(
        "_Offline analysis. English quotes are extractive; Chinese text is a template-based paraphrase. Check the quotes before citing._")
    # ↓ 拼接。
    return "\n".join(lines)


@bp.get("/papers/<int:paper_id>/export")
@login_required
def export_paper(paper_id: int):
    """导出单篇论文的 Markdown 分析报告。"""
    # ↓ 校验归属。
    row = _owned_paper(paper_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Paper not found."}), 404
    # ↓ 解析分析结果。
    analysis = _paper_analysis(row)
    # ↓ 生成 Markdown。
    content = _export_markdown(row, analysis)
    # ↓ 安全文件名：只保留字母数字与连字符。
    safe = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5]+", "-", row["title"]).strip("-")[:60] or "paper"
    # ↓ 返回附件；同时提供 ASCII 兜底文件名。
    return Response(
        content,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=\"paper-analysis.md\"; filename*=UTF-8''" + safe + ".md"},
    )


@bp.get("/glossary")
@login_required
def glossary():
    """返回术语表，支持 q 搜索与 category 过滤，供“方法地图/关于”页使用。"""
    # ↓ 查询词。
    query = str(request.args.get("q", "")).strip().lower()
    # ↓ 类别。
    category = str(request.args.get("category", "")).strip().lower()
    # ↓ 结果。
    items = []
    # ↓ 遍历术语表（按英文名排序）。
    for key in sorted(GLOSSARY.keys()):
        # ↓ 条目。
        entry = GLOSSARY[key]
        # ↓ 类别过滤。
        if category and str(entry.get("category", "")).lower() != category:
            continue
        # ↓ 搜索过滤。
        if query and query not in key and query not in str(entry.get("zh", "")).lower() and query not in str(
                entry.get("plain_en", "")).lower():
            continue
        # ↓ 追加。
        items.append({
            "term": key,
            "en": str(entry.get("en", key)),
            "zh": str(entry.get("zh", "")),
            "category": str(entry.get("category", "concept")),
            "plain_en": str(entry.get("plain_en", "")),
            "plain_zh": str(entry.get("plain_zh", "")),
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "total": len(items)})


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户的论文库统计与全局模型指标。"""
    # ↓ 基础统计。
    row = db.query(
        "SELECT COUNT(*) AS total, COALESCE(SUM(word_count),0) AS words, COALESCE(AVG(confidence),0) AS confidence, COALESCE(SUM(section_count),0) AS sections FROM papers WHERE user_id = ?",
        (g.user["id"],), one=True,
    )
    # ↓ 最近论文。
    recent_rows = db.query("SELECT * FROM papers WHERE user_id = ? ORDER BY id DESC LIMIT 5", (g.user["id"],))
    # ↓ 关键词计数。
    keyword_counts = {}
    # ↓ 遍历该用户全部论文。
    for paper in db.query("SELECT top_keywords FROM papers WHERE user_id = ?", (g.user["id"],)):
        # ↓ 解析。
        try:
            terms = json.loads(paper["top_keywords"] or "[]")
        except Exception:
            # ↓ 损坏跳过。
            terms = []
        # ↓ 累加。
        for term in terms[:8]:
            # ↓ 计数。
            keyword_counts[term] = keyword_counts.get(term, 0) + 1
    # ↓ 排序取前 10。
    top_keywords = [{"term": term, "count": count, "zh": _term_zh(term)} for term, count in
                    sorted(keyword_counts.items(), key=lambda item: (-item[1], item[0]))[:10]]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(row["total"] or 0),
        "words": int(row["words"] or 0),
        "sections": int(row["sections"] or 0),
        "avg_confidence": _round(row["confidence"], 3),
        "top_keywords": top_keywords,
        "recent": [_paper_summary(item) for item in recent_rows],
        "model": {
            "documents": int(MODEL_META.get("corpus_documents", 0) or 0),
            "vocabulary": int(MODEL_META.get("vocabulary", 0) or 0),
            "components": int(MODEL_META.get("lsa_components", 0) or 0),
            "explained": _round(MODEL_META.get("lsa_explained", 0), 4),
            "ngram_perplexity": _round(MODEL_META.get("ngram_perplexity", 0), 2),
            "keyword_hit_rate": _round(MODEL_META.get("keyword_hit_rate", 0), 3),
        },
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：算法、训练语料规模、评估指标与产物路径。"""
    # ↓ 引擎自描述。
    engine = BRAIN.info()
    # ↓ 全局模型主题词。
    theme_terms = GLOBAL_MODEL.get("theme_terms", []) if isinstance(GLOBAL_MODEL, dict) else []
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "meta": MODEL_META,
        "engine": engine,
        "global_model": {
            "documents": int(GLOBAL_MODEL.get("documents", 0) or 0),
            "vocabulary": int(GLOBAL_MODEL.get("vocabulary", 0) or 0),
            "components": int(GLOBAL_MODEL.get("components", 0) or 0),
            "explained": _round(GLOBAL_MODEL.get("explained", 0), 4),
            "theme_terms": theme_terms,
            "trained_at": GLOBAL_MODEL.get("trained_at", ""),
        },
        "algorithms": [
            {"key": "tfidf", "en": "TF-IDF keywords", "zh": "TF-IDF 关键词",
             "how_en": "Term frequency times inverse document frequency, L2-normalized, with longest-match glossary terms.",
             "how_zh": "词频乘以逆文档频率并做 L2 归一化，再叠加术语表最长匹配。"},
            {"key": "lsa", "en": "LSA / truncated SVD themes", "zh": "LSA / 截断 SVD 主题",
             "how_en": "SVD of the section TF-IDF matrix keeps the strongest latent directions and reports explained variance.",
             "how_zh": "对章节 TF-IDF 矩阵做 SVD，保留最强潜在方向并给出解释方差。"},
            {"key": "textrank", "en": "TextRank sentence ranking", "zh": "TextRank 句子排序",
             "how_en": "Sentence similarity graph plus PageRank iteration selects central sentences.",
             "how_zh": "构建句子相似度图并用 PageRank 迭代选出中心句。"},
            {"key": "ngram", "en": "Character n-gram language model", "zh": "字符级 N-gram 语言模型",
             "how_en": "Character trigram with back-off; perplexity reranks digest candidates.",
             "how_zh": "字符三元组加回退，用困惑度对摘要候选句重排。"},
            {"key": "retrieval", "en": "TF-IDF + BM25 retrieval", "zh": "TF-IDF + BM25 检索",
             "how_en": "Hybrid retrieval grounds glossary explanations in the offline corpus.",
             "how_zh": "混合检索从离线语料中取出术语解释与背景知识。"},
        ],
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端领域总览：所有用户的论文、活跃度与热门关键词。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 总量。
    total = db.query(
        "SELECT COUNT(*) AS c, COALESCE(SUM(word_count),0) AS words, COALESCE(AVG(confidence),0) AS conf FROM papers",
        one=True)
    # ↓ 用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM papers", one=True)
    # ↓ 最近论文（带用户名）。
    recent = db.query(
        "SELECT p.id, p.title, p.word_count, p.section_count, p.confidence, p.created_at, u.username FROM papers p JOIN users u ON u.id=p.user_id ORDER BY p.id DESC LIMIT 20")
    # ↓ 关键词计数。
    keyword_counts = {}
    # ↓ 遍历全部记录。
    for paper in db.query("SELECT top_keywords FROM papers"):
        # ↓ 解析。
        try:
            terms = json.loads(paper["top_keywords"] or "[]")
        except Exception:
            # ↓ 跳过损坏。
            terms = []
        # ↓ 累加。
        for term in terms[:8]:
            # ↓ 计数。
            keyword_counts[term] = keyword_counts.get(term, 0) + 1
    # ↓ 前 10。
    top_keywords = [{"term": term, "count": count, "zh": _term_zh(term)} for term, count in
                    sorted(keyword_counts.items(), key=lambda item: (-item[1], item[0]))[:10]]
    # ↓ 近 14 天每日新增。
    daily = db.query(
        "SELECT substr(created_at,1,10) AS day, COUNT(*) AS count FROM papers GROUP BY day ORDER BY day DESC LIMIT 14")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total["c"] or 0),
        "words": int(total["words"] or 0),
        "avg_confidence": _round(total["conf"], 3),
        "active_users": int(users["c"] or 0),
        "recent": recent,
        "top_keywords": top_keywords,
        "daily": daily,
    })


def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
