# -*- coding: utf-8 -*-
# ↑ 编码声明：文件包含大量中文注释，必须使用 UTF-8。
"""
domain.py —— 智能实验报告批改系统的业务后端。

整体流水线（一次 analyze 请求）：
1. 文本侧：按章节模式切分报告，统计方法术语、反思词、数字证据，并用 TF-IDF 计算
   与参考报告的语义相似度；
2. 代码侧：用 ast 解析提交的 Python 代码，检查语法、函数/循环/异常/主入口等必需结构，
   统计命名规范、注释密度与分支复杂度，并给出 lint 风格的问题列表；
3. 特征层：把上面两类信息压缩成 15 维数值特征（顺序与 ml/train_grader.py 完全一致）；
4. 评分层：Ridge 回归给出连续分数，决策树给出 A/B/C/D 等级路由，AdaBoost 给出及格概率，
   再与六维量规加权分融合，得到最终分数与置信度；
5. 反馈层：针对低于阈值的维度生成个性化建议，并从离线语料中检索一条参考提示作为依据；
6. 持久化：把原始提交、章节切分、维度得分分别写入 submissions / reports / grades 三张表，
   并写入审计日志，保证教师可以追溯。

所有接口都在 /api/domain 下，默认需要登录；管理端总览额外要求 admin 角色。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import ast  # ↑ Python 抽象语法树，用于静态检查。
import builtins  # ↑ 内置名字集合，避免把 print/len 误判为未定义变量。
import csv  # ↑ 批量导入时解析 CSV。
import io  # ↑ 把字符串包装成文件对象，交给 csv.reader。
import json  # ↑ 读写模型、量规与分析结果。
import math  # ↑ sigmoid 与几何平均等数学函数。
import os  # ↑ 拼接种子文件与模型文件路径。
import re  # ↑ 正则统计数字、标识符与章节标题。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 路径、数据层、离线检索模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import ml, nlp  # ↑ 复用平台已测试的机器学习与 NLP 算法。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("lab_grader", __name__, url_prefix="/api/domain")


# ============================================================
# 一、资源加载：量规、模型、参考报告、离线语料
# ============================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ 用 try 包裹，任何 IO/解析错误都不应让整个应用崩溃。
    try:
        # ↓ 显式 UTF-8，避免 Windows 默认编码把中文读成乱码。
        with open(path, "r", encoding="utf-8") as handle:
            # ↓ 解析并返回。
            return json.load(handle)
    except Exception:
        # ↓ 失败时返回调用方给出的默认结构。
        return default


def _load_text(path: str, default: str = "") -> str:
    """安全读取纯文本文件；缺失时返回默认字符串。"""
    # ↓ 同样的防御式读取。
    try:
        # ↓ UTF-8 打开。
        with open(path, "r", encoding="utf-8") as handle:
            # ↓ 读取全部内容。
            return handle.read()
    except Exception:
        # ↓ 失败返回默认值。
        return default


# ↓ 量规：评分维度、权重、章节模式、术语表、等级阈值都在这里定义。
RUBRIC = _load_json(os.path.join(config.SEED_DIR, "rubric.json"), {"criteria": [], "bands": []})
# ↓ 维度列表；每个元素包含 key/weight/en/zh/desc_en/desc_zh。
CRITERIA_DEF = RUBRIC.get("criteria", [])
# ↓ 等级定义：A/B/C/D 及最低分。
BANDS = RUBRIC.get("bands", [])
# ↓ 必需章节定义（含中英文模式，用于标题匹配）。
REQUIRED_SECTIONS = RUBRIC.get("required_sections", [])
# ↓ 方法术语表：覆盖越多，说明方法论述越充分。
METHOD_KEYWORDS = [str(item).lower() for item in RUBRIC.get("method_keywords", [])]
# ↓ 反思术语表：用于讨论与反思维度。
REFLECTION_KEYWORDS = [str(item).lower() for item in RUBRIC.get("reflection_keywords", [])]
# ↓ 复杂度阈值：单函数分支数上限。
MAX_BRANCHES = int((RUBRIC.get("complexity", {}) or {}).get("max_branches_per_function", 8))
# ↓ 建议阈值：低于该分数的维度会生成改进建议。
ADVICE_BELOW = float((RUBRIC.get("thresholds", {}) or {}).get("advice_below", 75))

# ↓ 训练好的模型；缺失时降级为“量规分即最终分”，保证服务可用。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "grader_model.json"), {})
# ↓ 模型指标，供 /model 接口与前端模型卡片展示。
MODEL_METRICS = MODEL.get("metrics", {}) if MODEL else {}
# ↓ 参考报告：相似度特征与“规范写法”的基准文本。
REFERENCE_REPORT = _load_text(os.path.join(config.SEED_DIR, "sample_report.md"), "")
# ↓ 批量演示用的合成班级提交。
SAMPLE_SUBMISSIONS = _load_json(os.path.join(config.SEED_DIR, "sample_submissions.json"), [])
# ↓ 离线检索模型：从 corpus.json 学习 TF-IDF/BM25，用于给建议补充参考依据。
BRAIN = llm.get_engine("lab_grader", ["corpus.json"])

# ↓ 特征顺序必须与训练脚本完全一致；一旦改变，模型系数会错位。
FEATURE_NAMES = [
    "has_syntax", "function_count", "loop_count", "exception_handling", "main_guard",
    "comment_ratio", "naming_score", "low_complexity", "report_structure", "report_depth",
    "method_coverage", "numeric_evidence", "similarity", "cleanliness", "results_section",
]

# ↓ 特征的中英文说明：前端“模型卡片”与教师解释都会用到。
FEATURE_INFO = {
    "has_syntax": {"en": "Code parses as valid Python", "zh": "代码可被 Python 解析"},
    "function_count": {"en": "Number of functions, capped at 4", "zh": "函数数量（最多按 4 个计）"},
    "loop_count": {"en": "Number of loops, capped at 3", "zh": "循环数量（最多按 3 个计）"},
    "exception_handling": {"en": "At least one try/except block", "zh": "是否包含 try/except"},
    "main_guard": {"en": "Has an if __name__ == '__main__' guard", "zh": "是否有主入口保护"},
    "comment_ratio": {"en": "Comment and docstring density, 30% counts as full marks",
                      "zh": "注释与文档字符串密度（30% 记满分）"},
    "naming_score": {"en": "Share of descriptive identifiers", "zh": "规范命名的标识符占比"},
    "low_complexity": {"en": "Inverse branch complexity per function", "zh": "函数分支复杂度的反向得分"},
    "report_structure": {"en": "Coverage of the five required sections", "zh": "五个必需章节的覆盖率"},
    "report_depth": {"en": "Report length, 2200 characters counts as full marks", "zh": "报告篇幅（2200 字符记满分）"},
    "method_coverage": {"en": "Share of method keywords present", "zh": "方法术语覆盖程度"},
    "numeric_evidence": {"en": "Density of numeric evidence", "zh": "数字与指标证据密度"},
    "similarity": {"en": "TF-IDF similarity to the reference report", "zh": "与参考报告的 TF-IDF 相似度"},
    "cleanliness": {"en": "Inverse severity of static findings", "zh": "静态问题严重度的反向得分"},
    "results_section": {"en": "A dedicated results section exists", "zh": "是否存在独立的结果章节"},
}


# ============================================================
# 二、文本分析：章节切分、术语覆盖、数字证据、语义相似度
# ============================================================

def detect_sections(report: str) -> dict:
    """按量规中的章节模式切分报告，返回 {key: {content, line, heading}}。

    为什么要两种匹配：
    - 有标题的 Markdown/Word 导出（## Results）优先按标题切；
    - 纯文本或没有标题的报告退化为“任意行包含关键词”，避免整篇被判为缺章节。
    """
    # ↓ 统一切行，保留原始顺序。
    lines = (report or "").splitlines()
    # ↓ 结果字典。
    found: dict = {}
    # ↓ 逐个必需章节匹配。
    for section in REQUIRED_SECTIONS:
        # ↓ 章节 key。
        key = section.get("key", "")
        # ↓ 匹配模式统一小写。
        patterns = [str(p).lower() for p in section.get("patterns", [])]
        # ↓ 记录命中的行号（从 0 开始）。
        hit = -1
        # ↓ 第一轮：只匹配标题行（以 # 开头），精度最高。
        for index, line in enumerate(lines):
            # ↓ 去空白并小写。
            low = line.strip().lower()
            # ↓ 空行或非标题直接跳过。
            if not low or not low.startswith("#"):
                continue
            # ↓ 标题里出现任一模式即命中。
            if any(pattern in low for pattern in patterns):
                # ↓ 记录。
                hit = index
                # ↓ 找到即停止。
                break
        # ↓ 第二轮：没有标题时退化为整行包含关键词。
        if hit < 0:
            for index, line in enumerate(lines):
                # ↓ 小写。
                low = line.strip().lower()
                # ↓ 太长的行更像正文而不是标题，仍然允许，但优先短行。
                if low and any(pattern in low for pattern in patterns):
                    # ↓ 记录。
                    hit = index
                    # ↓ 停止。
                    break
        # ↓ 仍未命中说明缺这个章节。
        if hit < 0:
            continue
        # ↓ 判断命中行是否为标题：决定正文从哪里开始。
        is_heading = lines[hit].strip().startswith("#")
        # ↓ 起始行：标题行从下一行开始，正文行从当前行开始。
        start = hit + 1 if is_heading else hit
        # ↓ 结束行默认到文末。
        end = len(lines)
        # ↓ 从起始行往后找下一个标题，作为章节边界。
        for index in range(start, len(lines)):
            # ↓ 下一个标题（且不是当前行）。
            if lines[index].strip().startswith("#") and index > hit:
                # ↓ 记录边界。
                end = index
                # ↓ 停止。
                break
        # ↓ 拼接章节正文，去掉首尾空白并限制长度，避免单章节过大。
        content = "\n".join(lines[start:end]).strip()[:1600]
        # ↓ 保存结果。
        found[key] = {
            "key": key,
            "en": section.get("en", key),
            "zh": section.get("zh", key),
            "line": hit + 1,
            "heading": lines[hit].strip()[:120],
            "content": content,
        }
    # ↓ 返回所有命中的章节。
    return found


def _similarity_to_reference(report: str) -> float:
    """用 TF-IDF 余弦相似度衡量报告与参考范本的语义接近程度。

    知识点：TF-IDF 把文本转成词项权重向量，余弦相似度衡量方向一致性；
    这里同时把参考报告与当前报告放进语料拟合 IDF，再计算当前报告对参考报告的相似度。
    """
    # ↓ 任一为空都无法计算。
    if not report.strip() or not REFERENCE_REPORT.strip():
        return 0.0
    # ↓ 训练一个轻量向量化器；文档数很少，计算成本极低。
    vectorizer = nlp.TFIDF(min_df=1, max_features=4000)
    # ↓ 语料 = 参考报告 + 当前报告。
    vectorizer.fit([REFERENCE_REPORT, report])
    # ↓ 计算当前报告与参考报告的余弦相似度，取第一个结果。
    return float(vectorizer.similarity(report, [REFERENCE_REPORT])[0])


def text_metrics(report: str, sections: dict) -> dict:
    """统计文本侧指标：章节、深度、术语、数字、反思词、相似度。"""
    # ↓ 全文小写，便于子串匹配。
    low = (report or "").lower()
    # ↓ 章节覆盖率 = 命中章节数 / 必需章节数。
    structure = len(sections) / max(1, len(REQUIRED_SECTIONS))
    # ↓ 篇幅深度：2200 字符记满分（与训练脚本的合成分布一致）。
    depth = min(len(report or "") / 2200.0, 1.0)
    # ↓ 方法术语命中数。
    method_hits = [word for word in METHOD_KEYWORDS if word in low]
    # ↓ 覆盖率用“命中 10 个词记满分”，避免长术语表导致分数被稀释。
    method_coverage = min(len(method_hits) / 10.0, 1.0)
    # ↓ 反思术语命中数。
    reflection_hits = [word for word in REFLECTION_KEYWORDS if word in low]
    # ↓ 命中 4 个反思词记满分。
    reflection_coverage = min(len(reflection_hits) / 4.0, 1.0)
    # ↓ 数字证据：匹配整数、小数与百分比。
    numbers = re.findall(r"\d+(?:\.\d+)?%?", report or "")
    # ↓ 12 个数字记满分。
    numeric = min(len(numbers) / 12.0, 1.0)
    # ↓ 与参考报告的语义相似度。
    similarity = _similarity_to_reference(report)
    # ↓ 返回全部指标。
    return {
        "structure": structure,
        "depth": depth,
        "method_hits": method_hits,
        "method_coverage": method_coverage,
        "reflection_hits": reflection_hits,
        "reflection_coverage": reflection_coverage,
        "numbers": numbers,
        "numeric": numeric,
        "similarity": similarity,
    }


# ============================================================
# 三、代码静态分析（AST）
# ============================================================

def _collect_defined(tree: ast.AST) -> set:
    """收集代码中定义过的名字：赋值、函数参数、导入、类、推导式变量等。"""
    # ↓ 集合去重。
    names: set = set()
    # ↓ 遍历所有节点。
    for node in ast.walk(tree):
        # ↓ 赋值/删除目标。
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            # ↓ 记录。
            names.add(node.id)
        # ↓ 函数定义：函数名与参数。
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # ↓ 函数名。
            names.add(node.name)
            # ↓ 普通参数、仅关键字参数、位置参数。
            for arg in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                # ↓ 记录参数名。
                names.add(arg.arg)
            # ↓ *args 与 **kwargs。
            if node.args.vararg:
                names.add(node.args.vararg.arg)
            # ↓ kwargs。
            if node.args.kwarg:
                names.add(node.args.kwarg.arg)
        # ↓ 类名。
        if isinstance(node, ast.ClassDef):
            names.add(node.name)
        # ↓ 匿名函数参数（例如排序 lambda 的 pair）也属于局部定义。
        if isinstance(node, ast.Lambda):
            # ↓ 普通参数。
            for arg in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                names.add(arg.arg)
            # ↓ 可变位置参数。
            if node.args.vararg:
                names.add(node.args.vararg.arg)
            # ↓ 可变关键字参数。
            if node.args.kwarg:
                names.add(node.args.kwarg.arg)
        # ↓ import 语句。
        if isinstance(node, ast.Import):
            for alias in node.names:
                # ↓ 使用 as 名或模块首段。
                names.add((alias.asname or alias.name).split(".")[0])
        # ↓ from import。
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                # ↓ 导入的名字。
                names.add(alias.asname or alias.name)
        # ↓ 推导式变量。
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            # ↓ 每个 for 子句都声明一个目标变量。
            for generator in node.generators:
                # ↓ 目标可能是元组，需要继续展开。
                for sub in ast.walk(generator.target):
                    # ↓ 只关心名字节点。
                    if isinstance(sub, ast.Name):
                        names.add(sub.id)
        # ↓ with ... as ...
        if isinstance(node, (ast.With, ast.AsyncWith)):
            # ↓ 逐个上下文管理器。
            for item in node.items:
                # ↓ 只有写了 as 才有绑定变量。
                if item.optional_vars is not None:
                    # ↓ 绑定目标可能是元组。
                    for sub in ast.walk(item.optional_vars):
                        # ↓ 只收集名字。
                        if isinstance(sub, ast.Name):
                            names.add(sub.id)
        # ↓ except ... as ...
        if isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    # ↓ 返回所有已定义名字。
    return names


def _has_main_guard(tree: ast.AST) -> bool:
    """判断是否存在 if __name__ == '__main__' 主入口保护。"""
    # ↓ 遍历所有 If 节点。
    for node in ast.walk(tree):
        # ↓ 必须是 if 且条件是比较表达式。
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            # ↓ 左侧必须是 __name__。
            if isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
                # ↓ 比较对象里出现 '__main__' 即命中。
                for comparator in node.test.comparators:
                    # ↓ 常量且值等于 '__main__'。
                    if isinstance(comparator, ast.Constant) and comparator.value == "__main__":
                        # ↓ 找到主入口保护。
                        return True
    # ↓ 未找到。
    return False


def _branch_count(node: ast.AST) -> int:
    """统计节点内部分支点数量：if/for/while/try/布尔运算/三元表达式。"""
    # ↓ 需要计数的节点类型。
    branch_types = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.IfExp, ast.BoolOp, ast.ExceptHandler)
    # ↓ 逐个统计。
    return sum(1 for sub in ast.walk(node) if isinstance(sub, branch_types))


def _naming_score(names: list) -> float:
    """计算标识符命名规范程度：长度、大小写/下划线风格、黑名单。"""
    # ↓ 过滤 self/cls 这类固定名字，以及以下划线开头的占位符。
    significant = [name for name in names if name not in ("self", "cls") and not name.startswith("_")]
    # ↓ 没有可评估的名字时给 0 分（空代码或纯表达式代码）。
    if not significant:
        return 0.0
    # ↓ 常见但缺乏描述性的名字。
    blacklist = {"tmp", "temp", "foo", "bar", "var", "val", "data1", "result1", "aaa", "bbb"}
    # ↓ 合格计数。
    good = 0
    # ↓ 逐个判断。
    for name in significant:
        # ↓ 太短的名字通常信息不足，i/j/k/n 这类循环下标在特征里已经单独容忍。
        if len(name) < 3:
            # ↓ 明确跳过。
            continue
        # ↓ 黑名单跳过。
        if name.lower() in blacklist:
            # ↓ 跳过。
            continue
        # ↓ 英文 snake_case 或 PascalCase 视为规范。
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            # ↓ 计数。
            good += 1
        # ↓ 中文标识符（Python 允许）也视为可读。
        elif not name.isascii() and len(name) >= 2:
            # ↓ 计数。
            good += 1
    # ↓ 返回比例。
    return good / len(significant)


def analyze_code(code: str) -> dict:
    """对 Python 代码做静态检查，返回结构统计与问题列表。

    设计原则：每个发现都带中英文说明与行号，前端可以直接展示；
    严重度只有 high/medium/low/info 四档，便于排序与配色。
    """
    # ↓ 统计结果先给默认值，保证空代码也能返回完整结构。
    stats = {
        "lines": len((code or "").splitlines()),
        "functions": 0,
        "loops": 0,
        "try_blocks": 0,
        "main_guard": False,
        "comment_chars": 0,
        "doc_chars": 0,
        "total_chars": len(code or ""),
        "branch_total": 0,
        "branch_by_function": [],
        "names": [],
        "syntax_ok": False,
    }
    # ↓ 问题列表。
    findings: list = []
    # ↓ 空代码：给出提示但不报高危，因为有些实验允许只交报告。
    if not (code or "").strip():
        # ↓ 记录一条 info。
        findings.append({
            "severity": "info", "rule": "no-code", "line": 0,
            "message_en": "No Python code was submitted, so the code criteria cannot earn points.",
            "message_zh": "没有提交 Python 代码，代码相关维度无法得分。",
        })
        # ↓ 直接返回。
        return {"stats": stats, "findings": findings}

    # ------------------------------ 语法解析 ------------------------------
    # ↓ 尝试解析。
    try:
        # ↓ ast.parse 会把源码变成语法树。
        tree = ast.parse(code)
        # ↓ 标记成功。
        stats["syntax_ok"] = True
    except SyntaxError as error:
        # ↓ 语法错误是最高优先级问题，后续 AST 分析无法继续。
        findings.append({
            "severity": "high", "rule": "syntax", "line": int(error.lineno or 0),
            "message_en": "Python cannot parse this line: " + str(error.msg),
            "message_zh": "Python 无法解析这一行：" + str(error.msg),
        })
        # ↓ 直接返回。
        return {"stats": stats, "findings": findings}

    # ------------------------------ 结构统计 ------------------------------
    # ↓ 统计注释字符数：逐行找到 # 之后的内容（近似处理，字符串内的 # 会被误计，但影响很小）。
    for line in code.splitlines():
        # ↓ 行内存在注释符号。
        if "#" in line:
            # ↓ 注释部分长度。
            stats["comment_chars"] += len(line) - len(line.split("#", 1)[0])
    # ↓ 文档字符串：模块、函数、类都可能带 docstring。
    for node in ast.walk(tree):
        # ↓ ast.get_docstring 返回去缩进后的文档；clean=False 保留原始排版。
        doc = ast.get_docstring(node, clean=False) if isinstance(node, (
            ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
        # ↓ 有文档就累加长度。
        if doc:
            stats["doc_chars"] += len(doc)
    # ↓ 主入口保护。
    stats["main_guard"] = _has_main_guard(tree)
    # ↓ 已定义名字（用于未定义变量检查）。
    defined = _collect_defined(tree)
    # ↓ 内置名字。
    builtin_names = set(dir(builtins))
    # ↓ 额外放行的名字。
    extras = {"self", "cls", "__name__", "__file__", "__doc__", "__builtins__"}
    # ↓ 用于命名评分的名字集合。
    naming_names: set = set()
    # ↓ 未定义读取集合。
    undefined: list = []
    # ↓ 遍历所有节点。
    for node in ast.walk(tree):
        # ↓ 函数定义：统计数量、参数、分支复杂度。
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # ↓ 函数数 +1。
            stats["functions"] += 1
            # ↓ 收集函数名与参数名。
            naming_names.add(node.name)
            for arg in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                naming_names.add(arg.arg)
            # ↓ 分支数。
            branches = _branch_count(node)
            # ↓ 记录每个函数的分支数。
            stats["branch_by_function"].append({"name": node.name, "branches": branches})
            # ↓ 分支过多：提示拆分。
            if branches > MAX_BRANCHES:
                findings.append({
                    "severity": "medium", "rule": "complex-function", "line": int(getattr(node, "lineno", 0)),
                    "message_en": "Function '%s' has %d branch points (limit %d). Split it into smaller helpers." % (
                        node.name, branches, MAX_BRANCHES),
                    "message_zh": "函数 '%s' 有 %d 个分支点（上限 %d），建议拆分为更小的辅助函数。" % (
                        node.name, branches, MAX_BRANCHES),
                })
        # ↓ lambda 参数也收集到命名集合，避免误判为未定义变量。
        if isinstance(node, ast.Lambda):
            for arg in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                naming_names.add(arg.arg)
        # ↓ 循环统计。
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            stats["loops"] += 1
        # ↓ try 统计。
        if isinstance(node, ast.Try):
            stats["try_blocks"] += 1
        # ↓ 赋值目标收集到命名集合。
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            naming_names.add(node.id)
        # ↓ 读取但不存在的名字。
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            # ↓ 过滤已定义、内置与额外放行。
            if node.id not in defined and node.id not in builtin_names and node.id not in extras:
                # ↓ 去重。
                if node.id not in undefined:
                    undefined.append(node.id)
        # ↓ 裸 except：吞掉所有异常，属于不良实践。
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append({
                "severity": "medium", "rule": "bare-except", "line": int(getattr(node, "lineno", 0)),
                "message_en": "A bare except hides every error, including unexpected ones. Catch a specific exception.",
                "message_zh": "裸 except 会吞掉所有异常，包括你没预料到的；请捕获具体异常类型。",
            })
        # ↓ 可变默认参数：列表/字典/集合会在多次调用间共享。
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    findings.append({
                        "severity": "low", "rule": "mutable-default", "line": int(getattr(node, "lineno", 0)),
                        "message_en": "A mutable default argument is shared across calls. Use None and create a new object inside.",
                        "message_zh": "可变默认参数会在多次调用间共享；建议用 None 并在函数内创建新对象。",
                    })
        # ↓ 经典越界：range(len(x) + n) 会多循环，若再用 i 索引就必然越界。
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Call):
            function = node.iter.func
            # ↓ 必须是 range(...)。
            if isinstance(function, ast.Name) and function.id == "range" and len(node.iter.args) == 1:
                argument = node.iter.args[0]
                # ↓ 形式为 len(...) + 常数。
                if isinstance(argument, ast.BinOp) and isinstance(argument.op, ast.Add) and isinstance(argument.right,
                                                                                                       ast.Constant):
                    if isinstance(argument.left, ast.Call) and isinstance(argument.left.func,
                                                                          ast.Name) and argument.left.func.id == "len":
                        findings.append({
                            "severity": "high", "rule": "off-by-one", "line": int(getattr(node, "lineno", 0)),
                            "message_en": "range(len(data) + n) runs extra iterations; indexing with i will go out of range.",
                            "message_zh": "range(len(data) + n) 会多循环若干次，用 i 索引必然越界。",
                        })
    # ↓ 分支总数。
    stats["branch_total"] = sum(item["branches"] for item in stats["branch_by_function"])
    # ↓ 命名集合转列表并保存。
    stats["names"] = sorted(naming_names)
    # ↓ 未定义名字：最多报两条，避免刷屏。
    for symbol in undefined[:2]:
        findings.append({
            "severity": "medium", "rule": "undefined-name", "line": 0,
            "message_en": "'%s' is read but never assigned in this file." % symbol,
            "message_zh": "这里读取了 '%s'，但文件中没有赋值。" % symbol,
        })
    # ------------------------------ 必需结构检查 ------------------------------
    # ↓ 没有函数：实验代码通常应至少有一个可复用函数。
    if stats["functions"] == 0:
        findings.append({
            "severity": "medium", "rule": "no-function", "line": 0,
            "message_en": "No function is defined. Wrap the experiment into at least one reusable function.",
            "message_zh": "没有定义任何函数；建议把实验封装成至少一个可复用函数。",
        })
    # ↓ 没有循环：数据处理类实验通常需要遍历样本。
    if stats["loops"] == 0:
        findings.append({
            "severity": "low", "rule": "no-loop", "line": 0,
            "message_en": "No loop found. Most experiments need to iterate over samples or epochs.",
            "message_zh": "没有发现循环；多数实验需要遍历样本或训练轮次。",
        })
    # ↓ 没有异常处理。
    if stats["try_blocks"] == 0:
        findings.append({
            "severity": "low", "rule": "no-exception", "line": 0,
            "message_en": "No try/except block. File or user input can fail and should be handled.",
            "message_zh": "没有 try/except；文件读取或用户输入可能失败，应当处理。",
        })
    # ↓ 没有主入口保护。
    if not stats["main_guard"]:
        findings.append({
            "severity": "low", "rule": "no-main-guard", "line": 0,
            "message_en": "Add if __name__ == '__main__': main() so the module can be imported safely.",
            "message_zh": "建议增加 if __name__ == '__main__': main()，让模块可以被安全导入。",
        })
    # ↓ 注释密度过低。
    density = (stats["comment_chars"] + stats["doc_chars"]) / max(1, stats["total_chars"])
    if density < 0.03:
        findings.append({
            "severity": "low", "rule": "low-comments", "line": 0,
            "message_en": "Comment density is only %.1f%%. Add a module docstring and short block comments." % (
                    density * 100),
            "message_zh": "注释密度只有 %.1f%%，建议补充模块文档字符串与关键代码块注释。" % (density * 100),
        })
    # ↓ 命名问题：最多提示两个短标识符（下划线占位符不算问题）。
    short_names = [name for name in stats["names"] if
                   len(name) <= 2 and name not in ("i", "j", "k", "n") and not name.startswith("_")]
    if short_names:
        findings.append({
            "severity": "low", "rule": "naming", "line": 0,
            "message_en": "Short identifiers found: " + ", ".join(short_names[:2]) + ". Use descriptive names.",
            "message_zh": "发现过短的标识符：" + "、".join(short_names[:2]) + "；建议使用有描述性的名字。",
        })
    # ↓ 返回结果。
    return {"stats": stats, "findings": findings}


# ============================================================
# 四、特征工程与模型推理
# ============================================================

def build_features(report: str, code_analysis: dict, text_info: dict, sections: dict) -> list:
    """把文本与代码分析结果压缩成 15 维特征（顺序与训练脚本一致）。"""
    # ↓ 代码统计。
    stats = code_analysis.get("stats", {})
    # ↓ 问题列表。
    findings = code_analysis.get("findings", [])
    # ↓ 高危数量。
    high = sum(1 for item in findings if item.get("severity") == "high")
    # ↓ 中危数量。
    medium = sum(1 for item in findings if item.get("severity") == "medium")
    # ↓ 注释密度（含文档字符串），30% 记满分。
    density = (stats.get("comment_chars", 0) + stats.get("doc_chars", 0)) / max(1, stats.get("total_chars", 0))
    # ↓ 平均分支数：优先按函数平均，没有函数时用模块级分支数。
    branches = stats.get("branch_by_function", [])
    average_branches = (sum(item["branches"] for item in branches) / len(branches)) if branches else stats.get(
        "branch_total", 0)
    # ↓ 返回与 FEATURE_NAMES 同序的列表。
    return [
        1.0 if stats.get("syntax_ok") else 0.0,
        min(stats.get("functions", 0) / 4.0, 1.0),
        min(stats.get("loops", 0) / 3.0, 1.0),
        1.0 if stats.get("try_blocks", 0) > 0 else 0.0,
        1.0 if stats.get("main_guard") else 0.0,
        min(density / 0.30, 1.0),
        _naming_score(stats.get("names", [])),
        1.0 - min(average_branches / max(1, MAX_BRANCHES), 1.0),
        text_info.get("structure", 0.0),
        text_info.get("depth", 0.0),
        text_info.get("method_coverage", 0.0),
        text_info.get("numeric", 0.0),
        text_info.get("similarity", 0.0),
        1.0 - min((high + 0.5 * medium) / 5.0, 1.0),
        1.0 if "results" in sections else 0.0,
    ]


def _ridge_predict(vector: list) -> float:
    """按保存的标准化参数与回归系数计算 Ridge 分数。"""
    # ↓ 模型不存在时返回 None，由调用方降级。
    if not MODEL:
        return -1.0
    # ↓ 取标准化参数。
    scaler = MODEL.get("scaler", {})
    mean = scaler.get("mean", [])
    std = scaler.get("std", [])
    ridge = MODEL.get("ridge", {})
    coef = ridge.get("coef", [])
    # ↓ 维度不匹配说明模型文件损坏，直接降级。
    if len(mean) != len(vector) or len(coef) != len(vector):
        return -1.0
    # ↓ 逐维标准化后与系数点乘。
    total = float(ridge.get("intercept", 0.0))
    for index, value in enumerate(vector):
        divisor = std[index] if std[index] not in (0, 0.0) else 1.0
        total += coef[index] * ((value - mean[index]) / divisor)
    # ↓ 截断到 0-100。
    return max(0.0, min(100.0, total))


def _tree_predict(vector: list) -> str:
    """遍历导出的决策树，返回预测等级（A/B/C/D）。"""
    # ↓ 模型或树缺失时返回空串。
    node = (MODEL.get("tree") or {}) if MODEL else {}
    if not node:
        return ""
    # ↓ 标准化后再喂给树，保持与训练一致。
    scaler = MODEL.get("scaler", {})
    mean = scaler.get("mean", [])
    std = scaler.get("std", [])
    # ↓ 构造标准化向量。
    scaled = []
    for index, value in enumerate(vector):
        divisor = std[index] if index < len(std) and std[index] not in (0, 0.0) else 1.0
        scaled.append((value - mean[index]) / divisor if index < len(mean) else value)
    # ↓ 从根节点下行。
    while node and not node.get("leaf"):
        # ↓ 特征下标。
        feature = int(node.get("feature", 0))
        # ↓ 阈值。
        threshold = float(node.get("threshold", 0.0))
        # ↓ 取当前特征值。
        value = scaled[feature] if feature < len(scaled) else 0.0
        # ↓ 左子树为 <= 阈值。
        node = node.get("left") if value <= threshold else node.get("right")
        # ↓ 防御空节点。
        if node is None:
            return ""
    # ↓ 叶子节点保存等级字符串。
    return str(node.get("value", "")) if node else ""


def _adaboost_probability(vector: list) -> float:
    """用保存的决策树桩复现 AdaBoost，返回“及格”概率。"""
    # ↓ 模型缺失时返回 -1 表示不可用。
    if not MODEL:
        return -1.0
    # ↓ 标准化。
    scaler = MODEL.get("scaler", {})
    mean = scaler.get("mean", [])
    std = scaler.get("std", [])
    scaled = []
    for index, value in enumerate(vector):
        divisor = std[index] if index < len(std) and std[index] not in (0, 0.0) else 1.0
        scaled.append((value - mean[index]) / divisor if index < len(mean) else value)
    # ↓ 读取弱分类器。
    boost = MODEL.get("adaboost", {})
    stumps = boost.get("stumps", [])
    pos = int(boost.get("pos_label", 1))
    # ↓ 得分累加。
    score = 0.0
    # ↓ 每个树桩按 alpha 投票。
    for stump in stumps:
        feature = int(stump.get("feature", 0))
        threshold = float(stump.get("threshold", 0.0))
        value = scaled[feature] if feature < len(scaled) else 0.0
        label = int(stump.get("left_label", 0)) if value <= threshold else int(stump.get("right_label", 0))
        signed = 1.0 if label == pos else -1.0
        score += float(stump.get("alpha", 0.0)) * signed
    # ↓ sigmoid 转概率；数值稳定的写法先分正负。
    if score >= 0:
        return 1.0 / (1.0 + math.exp(-score))
    exponent = math.exp(score)
    return exponent / (1.0 + exponent)


def _band_for(score: float) -> dict:
    """根据分数返回等级对象；BANDS 已按从高到低排序。"""
    # ↓ 逐个比较，命中即返回。
    for band in BANDS:
        if score >= float(band.get("min", 0)):
            return band
    # ↓ 兜底：返回最低等级或通用对象。
    return BANDS[-1] if BANDS else {"key": "D", "min": 0, "en": "Needs work", "zh": "待改进"}


# ============================================================
# 五、量规评分与个性化建议
# ============================================================

def _criterion_scores(features: dict, text_info: dict, sections: dict, findings: list, code_stats: dict) -> list:
    """按六维量规计算每个维度的 0-100 分，并附证据与评语。"""
    # ↓ 高危/中危数量，用于正确性扣分。
    high = sum(1 for item in findings if item.get("severity") == "high")
    medium = sum(1 for item in findings if item.get("severity") == "medium")
    # ↓ 维度分数字典。
    raw = {}
    # ↓ 报告结构：章节覆盖率 65% + 篇幅深度 35%。
    raw["report_structure"] = 100.0 * (0.65 * text_info["structure"] + 0.35 * text_info["depth"])
    # ↓ 方法论述：术语覆盖 65% + 与参考报告的相似度 35%。
    raw["methodology"] = 100.0 * (0.65 * text_info["method_coverage"] + 0.35 * text_info["similarity"])
    # ↓ 代码正确性：语法、函数、循环、异常、主入口加权后扣掉高危问题。
    raw["code_correctness"] = 100.0 * (
            0.40 * features["has_syntax"] + 0.20 * features["function_count"] + 0.15 * features["loop_count"]
            + 0.13 * features["exception_handling"] + 0.12 * features["main_guard"]
    ) - 10.0 * high - 4.0 * medium
    # ↓ 代码质量：注释、命名、复杂度。
    raw["code_quality"] = 100.0 * (
            0.40 * features["comment_ratio"] + 0.35 * features["naming_score"] + 0.25 * features["low_complexity"])
    # ↓ 结果与分析：数字证据 + 结果章节。
    raw["results_analysis"] = 100.0 * (0.65 * features["numeric_evidence"] + 0.35 * features["results_section"])
    # ↓ 讨论与反思：反思词覆盖 60% + 篇幅深度 40%。
    raw["discussion"] = 100.0 * (0.60 * text_info["reflection_coverage"] + 0.40 * features["report_depth"])
    # ↓ 结果列表。
    results = []
    # ↓ 逐个维度生成分数字段。
    for definition in CRITERIA_DEF:
        key = definition.get("key", "")
        # ↓ 截断到 0-100 并保留一位小数。
        score = round(max(0.0, min(100.0, raw.get(key, 0.0))), 1)
        # ↓ 权重。
        weight = float(definition.get("weight", 0.0))
        # ↓ 评语与证据按维度生成。
        comment_en, comment_zh, evidence = _criterion_comment(key, score, text_info, sections, features, code_stats)
        # ↓ 追加。
        results.append({
            "key": key,
            "en": definition.get("en", key),
            "zh": definition.get("zh", key),
            "weight": weight,
            "max": int(definition.get("max", 100)),
            "score": score,
            "weighted": round(score * weight, 2),
            "comment_en": comment_en,
            "comment_zh": comment_zh,
            "evidence": evidence,
        })
    # ↓ 返回。
    return results


def _criterion_comment(key: str, score: float, text_info: dict, sections: dict, features: dict, code_stats: dict):
    """根据维度分数生成双语评语与证据条目。"""
    # ↓ 证据列表：每条包含 en/zh。
    evidence = []
    # ------------------------------ 报告结构 ------------------------------
    if key == "report_structure":
        # ↓ 缺失章节。
        missing_en = [section.get("en", section.get("key")) for section in REQUIRED_SECTIONS if
                      section.get("key") not in sections]
        missing_zh = [section.get("zh", section.get("key")) for section in REQUIRED_SECTIONS if
                      section.get("key") not in sections]
        # ↓ 证据。
        evidence.append({
            "en": "Sections found: %d of %d" % (len(sections), len(REQUIRED_SECTIONS)),
            "zh": "检测到 %d/%d 个标准章节" % (len(sections), len(REQUIRED_SECTIONS)),
        })
        if missing_en:
            evidence.append({"en": "Missing: " + ", ".join(missing_en), "zh": "缺少：" + "、".join(missing_zh)})
        # ↓ 评语。
        if score >= 85:
            return (
                "All expected sections are present and the report has enough depth.",
                "标准章节齐全，篇幅也足够展开论述。",
                evidence)
        if score >= 70:
            return (
                "The structure is mostly complete; one section is thin or missing.",
                "结构基本完整，但有一个章节偏薄或缺失。",
                evidence)
        if score >= 55:
            return (
                "Several sections are missing, so the report is hard to follow.",
                "缺少多个章节，读者难以顺着逻辑理解实验。",
                evidence)
        return ("The report lacks a recognisable structure. Start from the five section headings.",
                "报告缺少清晰结构，建议先补齐五个标准章节标题。", evidence)
    # ------------------------------ 方法论述 ------------------------------
    if key == "methodology":
        # ↓ 命中的术语。
        hits = text_info.get("method_hits", [])
        # ↓ 证据。
        evidence.append({
            "en": "%d method terms matched (accuracy, dataset, preprocess, ...)" % len(hits),
            "zh": "匹配到 %d 个方法术语（准确率、数据集、预处理等）" % len(hits),
        })
        evidence.append({
            "en": "Similarity to the reference exemplar: %.0f%%" % (text_info.get("similarity", 0.0) * 100),
            "zh": "与参考范本的相似度：%.0f%%" % (text_info.get("similarity", 0.0) * 100),
        })
        if score >= 85:
            return (
                "The method is described with concrete steps and correct terminology.",
                "方法部分步骤具体、术语使用准确。",
                evidence)
        if score >= 70:
            return ("The method is understandable but some steps are implicit.", "方法可以理解，但部分步骤写得比较隐含。",
                    evidence)
        return ("Explain preprocessing, the algorithm and the evaluation protocol step by step.",
                "建议逐步说明预处理、算法与评估流程。", evidence)
    # ------------------------------ 代码正确性 ------------------------------
    if key == "code_correctness":
        # ↓ 证据：结构统计（使用真实数量，而不是从归一化特征反推）。
        evidence.append({
            "en": "Syntax OK: %s; functions: %d; loops: %d; try/except: %s; main guard: %s" % (
                "yes" if features["has_syntax"] else "no",
                int(code_stats.get("functions", 0)),
                int(code_stats.get("loops", 0)),
                "yes" if code_stats.get("try_blocks", 0) else "no",
                "yes" if code_stats.get("main_guard") else "no",
            ),
            "zh": "语法可解析：%s；函数：%d 个；循环：%d 个；try/except：%s；主入口：%s" % (
                "是" if features["has_syntax"] else "否",
                int(code_stats.get("functions", 0)),
                int(code_stats.get("loops", 0)),
                "有" if code_stats.get("try_blocks", 0) else "无",
                "有" if code_stats.get("main_guard") else "无",
            ),
        })
        if score >= 85:
            return ("The code parses, uses the required constructs and has no serious static issues.",
                    "代码可运行、必需结构齐全，也没有严重静态问题。", evidence)
        if score >= 70:
            return (
                "The code is broadly correct but one required construct is missing.",
                "代码整体正确，但缺少一项必需结构。",
                evidence)
        return ("Fix syntax and high-severity findings first, then add try/except and a main guard.",
                "建议先修语法与高危问题，再补 try/except 与主入口。", evidence)
    # ------------------------------ 代码质量 ------------------------------
    if key == "code_quality":
        # ↓ 注释密度。
        density = features["comment_ratio"] * 30.0
        # ↓ 证据。
        evidence.append({"en": "Comment density: %.1f%% (30%% counts as full)" % density,
                         "zh": "注释密度约 %.1f%%（30%% 记满分）" % density})
        evidence.append({"en": "Naming score: %.0f%%" % (features["naming_score"] * 100),
                         "zh": "命名规范得分：%.0f%%" % (features["naming_score"] * 100)})
        if score >= 85:
            return (
                "Names are descriptive and comments explain the non-obvious parts.", "命名清晰，注释也覆盖了关键逻辑。",
                evidence)
        if score >= 70:
            return (
                "Code quality is acceptable; comments or naming can still improve.",
                "代码质量尚可，注释或命名仍有提升空间。",
                evidence)
        return ("Add a docstring, comment each block, and rename short variables.",
                "建议补充文档字符串、给代码块加注释，并重命名过短的变量。", evidence)
    # ------------------------------ 结果与分析 ------------------------------
    if key == "results_analysis":
        # ↓ 数字数量。
        numbers = len(text_info.get("numbers", []))
        # ↓ 证据。
        evidence.append(
            {"en": "%d numeric values found in the report" % numbers, "zh": "报告中找到 %d 个数字/指标" % numbers})
        evidence.append({
            "en": "Dedicated results section: " + ("yes" if "results" in sections else "no"),
            "zh": "独立结果章节：" + ("有" if "results" in sections else "无"),
        })
        if score >= 85:
            return ("Results are quantified and clearly separated from the discussion.",
                    "结果有量化数据，并且与讨论部分区分清楚。", evidence)
        if score >= 70:
            return (
                "Some results are reported, but the evidence could be more concrete.",
                "报告了部分结果，但证据还可以更具体。",
                evidence)
        return ("Report accuracy, error rate or runtime, and compare at least two configurations.",
                "建议报告准确率、错误率或运行时间，并至少比较两组配置。", evidence)
    # ------------------------------ 讨论与反思 ------------------------------
    if key == "discussion":
        # ↓ 反思词。
        hits = text_info.get("reflection_hits", [])
        # ↓ 证据。
        evidence.append({"en": "%d reflection terms detected" % len(hits), "zh": "检测到 %d 个反思相关词" % len(hits)})
        evidence.append({"en": "Report length: %d characters" % len(text_info.get("raw_report", "")),
                         "zh": "报告长度：%d 字符" % len(text_info.get("raw_report", ""))})
        if score >= 85:
            return (
                "The conclusion states limitations and a concrete next step.", "结论写明了局限，并给出具体的下一步计划。",
                evidence)
        if score >= 70:
            return (
                "There is some reflection, but limitations are vague.", "已有一些反思，但局限写得比较笼统。", evidence)
        return ("Add a limitations paragraph and one concrete improvement you would try next.",
                "建议增加“局限”段落，并写出一个具体的改进方向。", evidence)
    # ↓ 未知维度兜底。
    return ("", "", evidence)


def _build_advice(criteria: list, text_info: dict, sections: dict) -> tuple:
    """为低分维度生成个性化建议，并附一条离线语料参考提示。"""
    # ↓ 建议列表。
    items = []
    # ↓ 缺失章节（英文/中文分开），用于报告结构建议。
    missing_en = [section.get("en", section.get("key")) for section in REQUIRED_SECTIONS if
                  section.get("key") not in sections]
    missing_zh = [section.get("zh", section.get("key")) for section in REQUIRED_SECTIONS if
                  section.get("key") not in sections]
    # ↓ 逐个维度检查。
    for criterion in criteria:
        # ↓ 达到阈值的不需要建议。
        if criterion["score"] >= ADVICE_BELOW:
            continue
        # ↓ 维度 key。
        key = criterion["key"]
        # ↓ 证据字符串（中英文各取前两条）。
        evidence_en = [item["en"] for item in criterion.get("evidence", [])[:2]]
        evidence_zh = [item["zh"] for item in criterion.get("evidence", [])[:2]]
        # ↓ 按维度生成针对性文案。
        if key == "report_structure":
            text_en = "Add the missing sections (%s) and expand each to at least three sentences; the report currently covers %d of %d sections." % (
                ", ".join(missing_en) or "none", len(sections), len(REQUIRED_SECTIONS))
            text_zh = "请补齐缺失章节（%s），并把每节展开到至少三句话；目前仅覆盖 %d/%d 个章节。" % (
                "、".join(missing_zh) or "无", len(sections), len(REQUIRED_SECTIONS))
        elif key == "methodology":
            text_en = "Describe preprocessing, the algorithm and the evaluation protocol step by step. Only %d method terms were matched." % len(
                text_info.get("method_hits", []))
            text_zh = "请逐步说明预处理、算法与评估流程；目前只匹配到 %d 个方法术语。" % len(
                text_info.get("method_hits", []))
        elif key == "code_correctness":
            text_en = "Fix syntax and high-severity findings first, then add try/except around file or input operations and a main guard."
            text_zh = "建议先修语法与高危问题，再在文件读写/输入处补 try/except，并增加主入口保护。"
        elif key == "code_quality":
            text_en = "Increase comments and docstrings, and rename identifiers shorter than three characters. " + (
                evidence_en[0] if evidence_en else "")
            text_zh = "请补充注释与文档字符串，并重命名过短的标识符。" + (evidence_zh[0] if evidence_zh else "")
        elif key == "results_analysis":
            text_en = "Report concrete numbers such as accuracy, error rate or runtime, and compare at least two configurations. " + (
                evidence_en[0] if evidence_en else "")
            text_zh = "请给出准确率、错误率或运行时间等具体数字，并至少比较两组配置。" + (
                evidence_zh[0] if evidence_zh else "")
        elif key == "discussion":
            text_en = "Add a limitations paragraph and one concrete improvement you would try next. " + (
                evidence_en[0] if evidence_en else "")
            text_zh = "请增加“局限”段落，并写出一个具体的改进方向。" + (evidence_zh[0] if evidence_zh else "")
        else:
            text_en = criterion.get("comment_en", "")
            text_zh = criterion.get("comment_zh", "")
        # ↓ 追加建议。
        items.append({
            "criterion": key,
            "title_en": criterion["en"],
            "title_zh": criterion["zh"],
            "text_en": text_en,
            "text_zh": text_zh,
            "evidence": [{"en": evidence_en[index], "zh": evidence_zh[index]} for index in
                         range(min(len(evidence_en), len(evidence_zh)))] if evidence_en else [],
        })
    # ↓ 全部达标时给出一条鼓励 + 进阶建议。
    if not items:
        # ↓ 找出最高分维度。
        best = max(criteria, key=lambda item: item["score"]) if criteria else None
        # ↓ 追加。
        items.append({
            "criterion": best["key"] if best else "overall",
            "title_en": "Overall",
            "title_zh": "总体",
            "text_en": "The submission is already strong. To reach the top band, add a comparison table, quantify at least two metrics and state one limitation.",
            "text_zh": "本次提交已经比较优秀。若想进入最高档，建议增加对比表格、量化至少两个指标，并明确写出一条局限。",
            "evidence": [],
        })
    # ↓ 检索一条参考提示：以最低分维度 + 报告开头作为查询，兼顾维度与内容。
    tip_en = ""
    # ↓ 取最低分维度。
    lowest = min(criteria, key=lambda item: item["score"]) if criteria else None
    # ↓ 检索模型可用且维度存在。
    if lowest and BRAIN and BRAIN.ready:
        # ↓ 检索两条，取第一条非空结果。
        hits = BRAIN.retrieve(lowest["en"] + " " + (text_info.get("raw_report", "") or "")[:200], k=2)
        # ↓ 取第一条。
        if hits:
            tip_en = hits[0]["text"]
    # ↓ 返回建议与参考提示。
    return items, tip_en


def analyze_submission(report: str, code: str) -> dict:
    """完整评分流水线：文本 + 代码 → 特征 → 集成预测 → 量规分解 → 建议。"""
    # ↓ 文本侧指标。
    sections = detect_sections(report)
    # ↓ 文本统计。
    text_info = text_metrics(report, sections)
    # ↓ 记录原始报告长度，供评语使用（不放进特征，避免训练/推理不一致）。
    text_info["raw_report"] = report
    # ↓ 代码分析。
    code_analysis = analyze_code(code)
    # ↓ 15 维特征。
    vector = build_features(report, code_analysis, text_info, sections)
    # ↓ 特征字典，便于按名字读取。
    feature_map = {name: vector[index] for index, name in enumerate(FEATURE_NAMES)}
    # ↓ 量规维度分（同时传入代码统计，保证证据展示真实数量）。
    criteria = _criterion_scores(feature_map, text_info, sections, code_analysis.get("findings", []),
                                 code_analysis.get("stats", {}))
    # ↓ 量规加权总分。
    rubric_total = round(sum(item["weighted"] for item in criteria), 1)
    # ↓ Ridge 预测分数；模型缺失时用 -1 表示降级。
    ridge_score = _ridge_predict(vector)
    # ↓ 模型可用性。
    has_model = ridge_score >= 0.0
    # ↓ 最终分：Ridge 占 65%，量规占 35%；没有模型时完全使用量规分。
    final_score = round(0.65 * ridge_score + 0.35 * rubric_total, 1) if has_model else rubric_total
    # ↓ 最终等级。
    band = _band_for(final_score)
    # ↓ 决策树路由等级。
    tree_band = _tree_predict(vector)
    # ↓ AdaBoost 及格概率。
    pass_probability = _adaboost_probability(vector)
    # ↓ 若概率不可用则用分数估计。
    if pass_probability < 0:
        pass_probability = 1.0 / (1.0 + math.exp(-(rubric_total - 60.0) / 8.0))
    # ↓ 数据完整度：报告与代码都有则 1，只有一项则 0.5。
    completeness = (1.0 if report.strip() else 0.0) * 0.5 + (1.0 if code.strip() else 0.0) * 0.5
    # ↓ 等级邻接关系，用于计算“模型与量规是否一致”。
    order = {"A": 0, "B": 1, "C": 2, "D": 3}
    # ↓ 最终等级与树等级的距离。
    distance = abs(order.get(tree_band, 2) - order.get(band.get("key", "C"), 2)) if tree_band else 1
    # ↓ 一致度：完全一致 1，相邻 0.65，跨两档 0.35。
    agreement = 1.0 if distance == 0 else (0.65 if distance == 1 else 0.35)
    # ↓ 及格概率的确定性：越接近 0 或 1 越确定。
    certainty = abs(pass_probability * 2.0 - 1.0)
    # ↓ 置信度 = 基础 0.45 + 完整度 0.25 + 一致度 0.20 + 确定性 0.10。
    confidence = round(max(0.35, min(0.96, 0.45 + 0.25 * completeness + 0.20 * agreement + 0.10 * certainty)), 3)
    # ↓ 生成建议与参考提示。
    advice_items, reference_tip = _build_advice(criteria, text_info, sections)
    # ↓ 章节列表：只返回摘要，正文限制长度，避免响应过大。
    section_list = [{
        "key": item["key"],
        "en": item["en"],
        "zh": item["zh"],
        "line": item["line"],
        "heading": item["heading"],
        "content": item["content"][:600],
        "chars": len(item["content"]),
    } for item in sections.values()]
    # ↓ 组装最终结果。
    return {
        "score": final_score,
        "band": {"key": band.get("key", "C"), "en": band.get("en", "Fair"), "zh": band.get("zh", "合格"),
                 "min": band.get("min", 0)},
        "confidence": confidence,
        "components": {
            "ridge": round(ridge_score, 1) if has_model else None,
            "rubric": rubric_total,
            "tree_band": tree_band,
            "pass_probability": round(pass_probability, 3),
        },
        "features": [{
            "key": name,
            "value": round(feature_map[name], 3),
            "en": FEATURE_INFO.get(name, {}).get("en", name),
            "zh": FEATURE_INFO.get(name, {}).get("zh", name),
        } for name in FEATURE_NAMES],
        "criteria": criteria,
        "findings": code_analysis.get("findings", []),
        "sections": section_list,
        "advice": advice_items,
        "reference_tip": {"en": reference_tip, "zh": reference_tip} if reference_tip else None,
        "meta": {
            "report_chars": len(report or ""),
            "code_lines": len((code or "").splitlines()),
            "sections_found": len(sections),
            "similarity": round(text_info.get("similarity", 0.0), 3),
            "method_hits": len(text_info.get("method_hits", [])),
            "reflection_hits": len(text_info.get("reflection_hits", [])),
            "numbers": len(text_info.get("numbers", [])),
            "high_findings": sum(1 for item in code_analysis.get("findings", []) if item.get("severity") == "high"),
        },
    }


# ============================================================
# 六、数据库：三张业务表与持久化
# ============================================================

SCHEMA = """
         -- ↓ 提交表：保存一次原始提交与最终分数摘要。
         CREATE TABLE IF NOT EXISTS submissions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 提交者（用于权限校验）
             student_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 学生姓名（教师批改时可填）
             report_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 报告原文
             code_text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 代码原文
             predicted_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 最终预测分数
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 置信度
             band
             TEXT
             NOT
             NULL
             DEFAULT
             'C',           -- 等级 A/B/C/D
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'single',      -- single / batch
             analysis_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );
-- ↓ 章节表：保存从报告中切分出的章节，体现“报告—章节”一对多关系。
         CREATE TABLE IF NOT EXISTS reports
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             submission_id
             INTEGER
             NOT
             NULL,          -- 所属提交
             section_key
             TEXT
             NOT
             NULL,          -- 章节 key
             title_en
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 英文标题
             title_zh
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 中文标题
             content
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 章节正文
             word_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 字符数
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             submission_id
         ) REFERENCES submissions
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 维度得分表：保存六个量规维度的分数，便于聚合统计。
         CREATE TABLE IF NOT EXISTS grades
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             submission_id
             INTEGER
             NOT
             NULL,          -- 所属提交
             criterion_key
             TEXT
             NOT
             NULL,          -- 维度 key
             score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 维度得分 0-100
             weight
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 权重
             weighted
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 加权分
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             submission_id
         ) REFERENCES submissions
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 按用户和时间查询提交。
         CREATE INDEX IF NOT EXISTS idx_submissions_user ON submissions(user_id, created_at DESC);
-- ↓ 按提交查询章节。
         CREATE INDEX IF NOT EXISTS idx_reports_submission ON reports(submission_id);
-- ↓ 按提交查询维度分。
         CREATE INDEX IF NOT EXISTS idx_grades_submission ON grades(submission_id); \
         """


def _insert(executor, sql: str, args) -> int:
    """在请求连接或种子连接上执行 INSERT，并返回新行 ID。

    为什么需要兼容两种执行器：
    - 请求上下文使用 db.execute，它提交事务并直接返回 lastrowid；
    - seed(conn) 使用 sqlite3.Connection，execute 返回 Cursor，需要读 cursor.lastrowid。
    """
    # ↓ 执行语句。
    result = executor.execute(sql, tuple(args))
    # ↓ sqlite3.Cursor 有 lastrowid 属性。
    if hasattr(result, "lastrowid"):
        # ↓ 转换为整数。
        return int(result.lastrowid or 0)
    # ↓ db.execute 已经返回整数 ID。
    return int(result or 0)


def _save_result(executor, user_id: int, student: str, report: str, code: str, result: dict, source: str) -> int:
    """把一次分析结果写入 submissions / reports / grades。"""
    # ↓ 写提交表。
    submission_id = _insert(
        executor,
        "INSERT INTO submissions(user_id, student_name, report_text, code_text, predicted_score, confidence, band, source, analysis_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            user_id, student[:80], report[:20000], code[:20000],
            float(result.get("score", 0)), float(result.get("confidence", 0)),
            str(result.get("band", {}).get("key", "C")), source,
            json.dumps(result, ensure_ascii=False), db.now_iso(),
        ),
    )
    # ↓ 写章节表。
    for section in result.get("sections", []):
        # ↓ 每个章节一行。
        _insert(
            executor,
            "INSERT INTO reports(submission_id, section_key, title_en, title_zh, content, word_count, created_at) VALUES(?,?,?,?,?,?,?)",
            (
                submission_id, section.get("key", ""), section.get("en", ""), section.get("zh", ""),
                section.get("content", ""), int(section.get("chars", 0)), db.now_iso(),
            ),
        )
    # ↓ 写维度分表。
    for criterion in result.get("criteria", []):
        # ↓ 每个维度一行。
        _insert(
            executor,
            "INSERT INTO grades(submission_id, criterion_key, score, weight, weighted, created_at) VALUES(?,?,?,?,?,?)",
            (
                submission_id, criterion.get("key", ""), float(criterion.get("score", 0)),
                float(criterion.get("weight", 0)), float(criterion.get("weighted", 0)), db.now_iso(),
            ),
        )
    # ↓ 返回提交 ID。
    return submission_id


def _owned_submission(submission_id: int) -> dict | None:
    """读取提交并校验归属：普通用户只能看自己的，管理员可以看全部。"""
    # ↓ 主键查询。
    row = db.query("SELECT * FROM submissions WHERE id = ?", (submission_id,), one=True)
    # ↓ 不存在返回 None。
    if not row:
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        return row
    # ↓ 归属不匹配视为不存在，避免泄露他人数据。
    if int(row["user_id"]) != int(g.user["id"]):
        return None
    # ↓ 返回。
    return row


def _parse_csv(text: str) -> list:
    """解析教师粘贴/上传的 CSV：支持 name/report/code 三列，也兼容中文表头。"""
    # ↓ 去掉 BOM，避免 Excel 导出的首列表头带不可见字符。
    clean = (text or "").lstrip("\ufeff")
    # ↓ 空文本直接返回。
    if not clean.strip():
        return []
    # ↓ csv.reader 需要文件对象，用 StringIO 包装字符串。
    rows = list(csv.reader(io.StringIO(clean)))
    # ↓ 无内容。
    if not rows:
        return []
    # ↓ 表头统一小写去空白。
    header = [cell.strip().lower() for cell in rows[0]]

    # ↓ 找列下标；找不到返回 None。
    def index_of(candidates):
        for candidate in candidates:
            if candidate in header:
                return header.index(candidate)
        return None

    # ↓ 姓名列别名。
    name_index = index_of(["name", "student", "student_name", "姓名", "学生"])
    # ↓ 报告列别名。
    report_index = index_of(["report", "text", "report_text", "报告", "正文"])
    # ↓ 代码列别名。
    code_index = index_of(["code", "python", "code_text", "代码"])
    # ↓ 是否识别到表头。
    has_header = name_index is not None or report_index is not None or code_index is not None
    # ↓ 没有表头时按固定顺序：姓名、报告、代码。
    if not has_header:
        name_index, report_index, code_index = 0, 1, 2
    # ↓ 数据起始行。
    start = 1 if has_header else 0
    # ↓ 结果列表。
    items = []
    # ↓ 逐行解析。
    for row in rows[start:]:
        # ↓ 跳过空行。
        if not row or not any(cell.strip() for cell in row):
            continue

        # ↓ 安全取列：越界返回空串。
        def cell(index):
            return row[index].strip() if index is not None and index < len(row) else ""

        # ↓ 姓名、报告、代码。
        name = cell(name_index) or ("Student " + str(len(items) + 1))
        report = cell(report_index)
        code = cell(code_index)
        # ↓ 报告与代码都空则忽略。
        if not report and not code:
            continue
        # ↓ 追加。
        items.append({"name": name[:80], "report": report[:20000], "code": code[:20000]})
        # ↓ 最多 60 条，避免一次请求过大。
        if len(items) >= 60:
            break
    # ↓ 返回。
    return items


def _distribution(scores: list) -> list:
    """把分数按固定区间统计，返回 [{bin, count}]，顺序从低到高。"""
    # ↓ 区间定义：起点、终点、标签。
    bins = [(0, 59, "0-59"), (60, 69, "60-69"), (70, 79, "70-79"), (80, 89, "80-89"), (90, 100, "90-100")]
    # ↓ 逐区间计数。
    result = []
    for low, high, label in bins:
        # ↓ 落在闭区间内的数量。
        count = sum(1 for score in scores if low <= score <= high)
        # ↓ 追加。
        result.append({"bin": label, "count": count})
    # ↓ 返回。
    return result


def _band_counts(rows: list) -> list:
    """统计每个等级的数量，顺序遵循量规 BANDS。"""
    # ↓ 统计字典。
    counts = {}
    for row in rows:
        # ↓ 等级 key。
        key = str(row.get("band", "C"))
        # ↓ 累加。
        counts[key] = counts.get(key, 0) + 1
    # ↓ 按量规顺序组装。
    return [{"key": band.get("key", ""), "en": band.get("en", ""), "zh": band.get("zh", ""),
             "count": counts.get(band.get("key", ""), 0)} for band in BANDS]


# ============================================================
# 七、路由
# ============================================================

@bp.post("/analyze")
@login_required
def analyze():
    """单份批改：接收报告与代码，返回分数、维度分解、发现、建议并入库。"""
    # ↓ 解析 JSON；silent=True 让非法 JSON 返回空字典而不是抛异常。
    payload = request.get_json(silent=True) or {}
    # ↓ 报告与代码去空白并限长。
    report = str(payload.get("report", "")).strip()[:20000]
    # ↓ 代码。
    code = str(payload.get("code", "")).strip()[:20000]
    # ↓ 学生姓名。
    student = str(payload.get("student_name", "")).strip()[:80] or "Anonymous"
    # ↓ 至少需要一项输入。
    if not report and not code:
        return jsonify({"ok": False, "error": "empty", "message": "Please provide a report or some code."}), 400
    # ↓ 执行评分流水线。
    result = analyze_submission(report, code)
    # ↓ 入库。
    submission_id = _save_result(db, g.user["id"], student, report, code, result, "single")
    # ↓ 审计：记录 id 与分数摘要，不记录全文。
    db.write_audit("grader.analyze",
                   "submission=%s score=%s band=%s" % (submission_id, result["score"], result["band"]["key"]))
    # ↓ 返回完整结果。
    return jsonify({"ok": True, "submission_id": submission_id, "student_name": student, "result": result})


@bp.post("/batch")
@login_required
def batch():
    """批量批改：接收 items 数组或 csv_text，逐份评分并汇总分布。"""
    # ↓ 解析请求。
    payload = request.get_json(silent=True) or {}
    # ↓ 直接传入的条目。
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    # ↓ CSV 文本。
    csv_text = str(payload.get("csv_text", "") or "")
    # ↓ 解析 CSV 并合并。
    if csv_text.strip():
        items = list(items) + _parse_csv(csv_text)
    # ↓ 清洗并限制数量。
    cleaned = []
    for item in items[:60]:
        # ↓ 跳过非字典元素。
        if not isinstance(item, dict):
            continue
        # ↓ 字段提取。
        name = str(item.get("name", "")).strip()[:80] or ("Student " + str(len(cleaned) + 1))
        report = str(item.get("report", "")).strip()[:20000]
        code = str(item.get("code", "")).strip()[:20000]
        # ↓ 至少一项非空。
        if not report and not code:
            continue
        # ↓ 追加。
        cleaned.append({"name": name, "report": report, "code": code})
    # ↓ 没有有效条目。
    if not cleaned:
        return jsonify({"ok": False, "error": "empty", "message": "No valid submissions were provided."}), 400
    # ↓ 逐份评分。
    results = []
    for item in cleaned:
        # ↓ 评分。
        result = analyze_submission(item["report"], item["code"])
        # ↓ 入库，source=batch。
        submission_id = _save_result(db, g.user["id"], item["name"], item["report"], item["code"], result, "batch")
        # ↓ 只返回摘要，避免响应过大。
        results.append({
            "id": submission_id,
            "name": item["name"],
            "score": result["score"],
            "band": result["band"],
            "confidence": result["confidence"],
            "summary": result["advice"][0]["title_en"] if result.get("advice") else "",
        })
    # ↓ 分数列表。
    scores = [item["score"] for item in results]
    # ↓ 平均分。
    average = round(sum(scores) / len(scores), 1)
    # ↓ 及格率（>=60）。
    pass_rate = round(sum(1 for score in scores if score >= 60) / len(scores), 3)
    # ↓ 审计。
    db.write_audit("grader.batch", "count=%d average=%s" % (len(results), average))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "count": len(results),
        "items": results,
        "average": average,
        "pass_rate": pass_rate,
        "distribution": _distribution(scores),
        "bands": _band_counts([{"band": item["band"]["key"]} for item in results]),
    })


@bp.get("/history")
@login_required
def history():
    """列出当前用户的批改历史；管理员可用 all=1 查看全部。"""
    # ↓ 是否查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询字段：不返回全文，减小响应。
    columns = "id, student_name, predicted_score, confidence, band, source, created_at"
    # ↓ 管理员查全部。
    if show_all:
        rows = db.query("SELECT " + columns + " FROM submissions ORDER BY id DESC LIMIT 200")
    else:
        rows = db.query("SELECT " + columns + " FROM submissions WHERE user_id = ? ORDER BY id DESC LIMIT 200",
                        (g.user["id"],))
    # ↓ 组装列表，补充等级中英文。
    items = []
    for row in rows:
        # ↓ 等级对象。
        band = _band_for(float(row["predicted_score"]))
        # ↓ 追加。
        items.append({
            "id": row["id"],
            "student_name": row["student_name"],
            "score": row["predicted_score"],
            "confidence": row["confidence"],
            "band": {"key": row["band"], "en": band.get("en", ""), "zh": band.get("zh", "")},
            "source": row["source"],
            "created_at": row["created_at"],
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/submissions/<int:submission_id>")
@login_required
def submission_detail(submission_id: int):
    """返回一次提交的完整分析、章节表与维度得分表。"""
    # ↓ 归属校验。
    row = _owned_submission(submission_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Submission not found."}), 404
    # ↓ 解析分析 JSON。
    try:
        result = json.loads(row["analysis_json"] or "{}")
    except Exception:
        result = {}
    # ↓ 章节表数据（体现 reports 表存在）。
    sections = db.query(
        "SELECT section_key, title_en, title_zh, content, word_count FROM reports WHERE submission_id = ? ORDER BY id",
        (submission_id,))
    # ↓ 维度分表数据（体现 grades 表存在）。
    grades = db.query("SELECT criterion_key, score, weight, weighted FROM grades WHERE submission_id = ? ORDER BY id",
                      (submission_id,))
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "submission": {
            "id": row["id"],
            "student_name": row["student_name"],
            "score": row["predicted_score"],
            "confidence": row["confidence"],
            "band": row["band"],
            "source": row["source"],
            "created_at": row["created_at"],
            "report_chars": len(row["report_text"] or ""),
            "code_lines": len((row["code_text"] or "").splitlines()),
        },
        "result": result,
        "sections": sections,
        "grades": grades,
    })


@bp.delete("/submissions/<int:submission_id>")
@login_required
def delete_submission(submission_id: int):
    """删除提交及其章节、维度得分（先校验归属）。"""
    # ↓ 归属校验。
    row = _owned_submission(submission_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Submission not found."}), 404
    # ↓ 删除子表。
    db.execute("DELETE FROM reports WHERE submission_id = ?", (submission_id,))
    # ↓ 删除维度分。
    db.execute("DELETE FROM grades WHERE submission_id = ?", (submission_id,))
    # ↓ 删除主表。
    db.execute("DELETE FROM submissions WHERE id = ?", (submission_id,))
    # ↓ 审计。
    db.write_audit("grader.delete", "submission=%s" % submission_id)
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/stats")
@login_required
def stats():
    """成绩分布仪表盘：数量、平均分、区间分布、等级分布、维度均分。"""
    # ↓ 管理员可查看全部。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 提交行。
    if show_all:
        rows = db.query("SELECT id, predicted_score, band, created_at FROM submissions ORDER BY id DESC")
    else:
        rows = db.query(
            "SELECT id, predicted_score, band, created_at FROM submissions WHERE user_id = ? ORDER BY id DESC",
            (g.user["id"],))
    # ↓ 分数列表。
    scores = [float(row["predicted_score"]) for row in rows]
    # ↓ 维度均分：按维度分组求平均。
    if show_all:
        averages = db.query("SELECT criterion_key, AVG(score) AS average FROM grades GROUP BY criterion_key")
    else:
        averages = db.query(
            "SELECT g.criterion_key AS criterion_key, AVG(g.score) AS average FROM grades g JOIN submissions s ON s.id = g.submission_id WHERE s.user_id = ? GROUP BY g.criterion_key",
            (g.user["id"],),
        )
    # ↓ 维度 key → 中英文。
    criterion_map = {item.get("key"): item for item in CRITERIA_DEF}
    # ↓ 组装维度均分。
    criterion_stats = []
    for item in averages:
        key = item["criterion_key"]
        definition = criterion_map.get(key, {})
        criterion_stats.append({
            "key": key,
            "en": definition.get("en", key),
            "zh": definition.get("zh", key),
            "average": round(float(item["average"] or 0), 1),
        })
    # ↓ 最近 10 条得分，前端可画趋势。
    recent = [{"score": float(row["predicted_score"]), "created_at": row["created_at"]} for row in rows[:10]]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": len(rows),
        "average": round(sum(scores) / len(scores), 1) if scores else 0,
        "highest": round(max(scores), 1) if scores else 0,
        "lowest": round(min(scores), 1) if scores else 0,
        "pass_rate": round(sum(1 for score in scores if score >= 60) / len(scores), 3) if scores else 0,
        "distribution": _distribution(scores),
        "bands": _band_counts(rows),
        "criteria": criterion_stats,
        "recent": recent,
        "model": {
            "mae": MODEL_METRICS.get("mae"),
            "r2": MODEL_METRICS.get("r2"),
            "band_accuracy": MODEL_METRICS.get("band_accuracy"),
            "pass_accuracy": MODEL_METRICS.get("pass_accuracy"),
            "samples": MODEL_METRICS.get("samples"),
        },
    })


@bp.get("/rubric")
@login_required
def rubric():
    """返回完整量规（维度、权重、章节模式、术语表、等级阈值）。"""
    # ↓ 直接把种子文件返回，前端“量规指南”页逐项展示。
    return jsonify({"ok": True, "rubric": RUBRIC})


@bp.get("/model")
@login_required
def model_info():
    """返回模型卡片：算法、训练指标与特征说明。"""
    # ↓ 特征列表。
    features = [{
        "key": name,
        "en": FEATURE_INFO.get(name, {}).get("en", name),
        "zh": FEATURE_INFO.get(name, {}).get("zh", name),
    } for name in FEATURE_NAMES]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": "Ridge + Decision Tree + AdaBoost ensemble",
        "version": MODEL.get("version", ""),
        "trained_at": MODEL.get("trained_at", ""),
        "metrics": MODEL_METRICS,
        "features": features,
        "tree": MODEL.get("tree", {}),
        "true_weights": MODEL.get("true_weights", []),
    })


@bp.get("/samples")
@login_required
def samples():
    """返回单份示例报告/代码与批量演示班级，便于一键体验。"""
    # ↓ 读取示例文件；模块导入时已经加载过批量数据。
    return jsonify({
        "ok": True,
        "report": REFERENCE_REPORT,
        "code": _load_text(os.path.join(config.SEED_DIR, "sample_code.py"), ""),
        "batch": SAMPLE_SUBMISSIONS,
    })


@bp.get("/batch/samples")
@login_required
def batch_samples():
    """单独返回批量演示数据，减少批量页面的响应体积。"""
    # ↓ 直接返回预加载的列表。
    return jsonify({"ok": True, "items": SAMPLE_SUBMISSIONS})


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全局提交量、用户数、平均分、等级分布与最近记录。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator role required."}), 403
    # ↓ 提交总数。
    total = db.query("SELECT COUNT(*) AS c FROM submissions", one=True)["c"]
    # ↓ 活跃用户数（有提交的用户）。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM submissions", one=True)["c"]
    # ↓ 平均分。
    avg = db.query("SELECT AVG(predicted_score) AS a FROM submissions", one=True)["a"]
    # ↓ 等级分布。
    band_rows = db.query("SELECT band, COUNT(*) AS c FROM submissions GROUP BY band")
    # ↓ 按量规顺序整理。
    counts = {row["band"]: row["c"] for row in band_rows}
    bands = [{"key": band.get("key", ""), "en": band.get("en", ""), "zh": band.get("zh", ""),
              "count": counts.get(band.get("key", ""), 0)} for band in BANDS]
    # ↓ 最近 20 条，联表取用户名。
    recent = db.query(
        "SELECT s.id, s.student_name, s.predicted_score, s.band, s.source, s.created_at, u.username FROM submissions s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 20"
    )
    # ↓ 每个用户的提交数与平均分。
    by_user = db.query(
        "SELECT u.username, COUNT(s.id) AS submissions, AVG(s.predicted_score) AS average FROM submissions s JOIN users u ON u.id = s.user_id GROUP BY u.username ORDER BY submissions DESC LIMIT 20"
    )
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "average": round(float(avg or 0), 1),
        "bands": bands,
        "recent": recent,
        "by_user": [{"username": row["username"], "submissions": row["submissions"],
                     "average": round(float(row["average"] or 0), 1)} for row in by_user],
    })


# ============================================================
# 八、注册与种子数据
# ============================================================

def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 挂载。
    app.register_blueprint(bp)


def seed(conn) -> None:
    """创建业务表并写入一条演示提交（仅当表为空时）。"""
    # ↓ 建表脚本可重复执行。
    conn.executescript(SCHEMA)
    # ↓ 检查是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
    # ↓ 有数据直接返回，保持幂等。
    if count:
        return
    # ↓ 找到 demo 用户；找不到则不插入。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 防御。
    if not demo:
        return
    # ↓ 读取示例报告与代码。
    report = _load_text(os.path.join(config.SEED_DIR, "sample_report.md"), "")
    # ↓ 读取示例代码。
    code = _load_text(os.path.join(config.SEED_DIR, "sample_code.py"), "")
    # ↓ 至少要有报告，否则不插入。
    if not report:
        return
    # ↓ 用与线上完全相同的流水线评分，保证演示数据与真实结果一致。
    result = analyze_submission(report, code)
    # ↓ 写入三张表。
    _save_result(conn, int(demo[0]), "Li Wei", report, code, result, "single")
    # ↓ 提交由 main.py 负责；这里不重复 commit，避免破坏调用方事务边界。
