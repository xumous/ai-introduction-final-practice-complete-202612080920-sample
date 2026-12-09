# -*- coding: utf-8 -*-
"""domain/engine.py —— “智能实验报告批改系统”的业务核心。

项目定位（对应《人工智能导论》课程要求）：
1. AST 静态分析：用标准库 ast 解析学生提交的 Python 代码，统计函数、圈复杂度、循环、
   注释率，并识别裸 except、eval、空实现等异常模式；
2. 规则评分 + 证据抽取：按五维量规（正确性 / 方法 / 分析 / 规范性 / 诚信）逐条给分，
   每个扣分点都能落到“哪一段、哪一句、哪一行代码”，避免“黑箱打分”；
3. TF-IDF 余弦相似度：与内置 20 份已评分样本比对，给出相似度最高者作为诚信参考；
4. 线性回归校准：用 20 份样本的“人工五维得分 → 人工总分”训练线性模型，
   把规则分映射到教师口径，并输出 R² 说明拟合质量；
5. 决策树分级：用“校准总分 + 章节覆盖率 + 代码质量”训练 ID3 决策树，输出 A~F 等级，
   同时把树导出为可读规则，界面可以看到“为什么是 B”。

工程约定：
- 完全离线，不调用任何大模型 API；
- 所有文案成对出现 *_en / *_zh，前端按当前语言选择；
- 蓝图对象必须叫 bp，由 core/server.py 挂载到 /api 前缀。
"""

# 标准库导入：正则、语法树、数学、排序辅助
import ast  # Python 抽象语法树，静态分析的核心
import math  # 数学函数（平方根、对数等）
import re  # 正则：识别章节标题、数字、句式特征
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 复用公共算法库：回归、决策树、文本相似度
from core.mini_ai import (  # 从共享算法库导入所需函数
    linear_regression_fit,  # 线性回归训练（校准用）
    linear_regression_predict,  # 线性回归预测
    r2_score,  # 决定系数 R²
    decision_tree_fit,  # ID3 决策树训练
    decision_tree_predict,  # 决策树预测
    tree_to_rules,  # 决策树导出为可读规则
)  # 导入结束
from core.ai_logic import tfidf_fit, tfidf_vector, cosine, split_sentences, tokenize  # TF-IDF / 余弦 / 分句 / 分词

# 蓝图对象：create_app 会把它挂到 /api 下，因此真实路径是 /api/engine/...
bp = Blueprint("report_grader_engine", __name__)

# ---------------------------------------------------------------------------
# 一、量规定义（五维）与默认权重
# ---------------------------------------------------------------------------

# 维度顺序固定，前端、后端、回归特征都依赖这个顺序，避免错位。
DIMENSION_ORDER = ["correctness", "method", "analysis", "norm", "integrity"]  # 五个维度 id

# 维度元信息：名称、说明、扣分导向的解释都放这里，便于双语输出。
DIMENSIONS = {  # 字典：id -> 元信息
    "correctness": {  # 正确性：结论与数据是否成立
        "en": "Correctness",  # 英文名
        "zh": "正确性",  # 中文名
        "desc_en": "Are the purpose, data and conclusion consistent and scientifically valid?",  # 英文说明
        "desc_zh": "目的、数据与结论是否一致，科学上是否站得住脚？",  # 中文说明
    },
    "method": {  # 方法与过程
        "en": "Method & procedure",  # 英文名
        "zh": "方法与过程",  # 中文名
        "desc_en": "Is the procedure reproducible: equipment, parameters, control variables and steps?",  # 英文说明
        "desc_zh": "实验过程是否可复现：器材、参数、控制变量与操作步骤是否写清？",  # 中文说明
    },
    "analysis": {  # 结果分析
        "en": "Analysis & discussion",  # 英文名
        "zh": "结果分析",  # 中文名
        "desc_en": "Does the discussion explain causes, compare with theory and admit error sources?",  # 英文说明
        "desc_zh": "讨论是否解释成因、与理论对比，并说明误差来源？",  # 中文说明
    },
    "norm": {  # 规范性
        "en": "Academic norm",  # 英文名
        "zh": "规范性",  # 中文名
        "desc_en": "Sections, units, significant figures, code style and readability.",  # 英文说明
        "desc_zh": "章节结构、单位、有效数字、代码风格与可读性是否规范？",  # 中文说明
    },
    "integrity": {  # 学术诚信
        "en": "Academic integrity",  # 英文名
        "zh": "学术诚信",  # 中文名
        "desc_en": "Original writing, data provenance and no copy-paste from reference reports.",  # 英文说明
        "desc_zh": "文字是否原创、数据来源是否交代、是否与参考报告高度雷同？",  # 中文说明
    },
}  # 维度字典结束

# 默认量规权重：总和为 1，管理员可在界面里调整并保存到 kv 表。
DEFAULT_RUBRIC = {  # 默认权重字典
    "correctness": 0.30,  # 正确性 30%
    "method": 0.20,  # 方法 20%
    "analysis": 0.25,  # 分析 25%
    "norm": 0.15,  # 规范 15%
    "integrity": 0.10,  # 诚信 10%
}  # 默认权重结束

# 等级阈值：从高到低匹配，保证唯一。
GRADE_THRESHOLDS = [("A", 90), ("B", 80), ("C", 70), ("D", 60), ("F", 0)]  # 等级与最低分

# 等级从好到差的顺序：用于“决策树与阈值取更保守的一档”这一护栏。
GRADE_ORDER = ["A", "B", "C", "D", "F"]  # 索引越大越差

# 等级的中英双语描述：界面直接展示，避免前端硬编码。
GRADE_LABELS = {  # 等级 -> 文案
    "A": {"en": "Excellent — publishable lab write-up", "zh": "优秀——可直接作为范例的完整实验报告"},  # A
    "B": {"en": "Good — solid work with minor gaps", "zh": "良好——整体扎实，存在少量缺口"},  # B
    "C": {"en": "Fair — meets the minimum, needs revision", "zh": "中等——刚达要求，需要修改"},  # C
    "D": {"en": "Weak — significant parts are missing", "zh": "及格边缘——关键部分明显缺失"},  # D
    "F": {"en": "Insufficient — restructure and resubmit", "zh": "不及格——需要重写后再提交"},  # F
}  # 等级描述结束

# 章节识别表：同一章节在中英文中有多种写法，全部列出以提高召回率。
SECTION_DEFS = [  # 顺序即报告推荐顺序
    ("purpose", ["目的", "实验目的", "实验目标", "purpose", "objective", "aim", "introduction"]),  # 目的
    ("method",
     ["方法", "实验方法", "材料与方法", "实验步骤", "步骤", "method", "methods", "procedure", "materials and methods"]),
    # 方法
    ("results", ["结果", "实验结果", "数据", "result", "results", "findings", "observation"]),  # 结果
    ("discussion", ["讨论", "分析", "讨论与分析", "误差分析", "discussion", "analysis", "error analysis"]),  # 讨论
    ("conclusion", ["结论", "小结", "总结", "conclusion", "conclusions", "summary"]),  # 结论
]  # 章节表结束

# 章节中文名，用于证据定位（“在第 3 段‘结果’”）。
SECTION_NAMES = {  # 章节 -> 双语名
    "purpose": {"en": "Purpose", "zh": "目的"},  # 目的
    "method": {"en": "Method", "zh": "方法"},  # 方法
    "results": {"en": "Results", "zh": "结果"},  # 结果
    "discussion": {"en": "Discussion", "zh": "讨论"},  # 讨论
    "conclusion": {"en": "Conclusion", "zh": "结论"},  # 结论
    "preamble": {"en": "Opening", "zh": "开篇"},  # 开篇
}  # 章节名结束


# ---------------------------------------------------------------------------
# 二、报告结构解析：标题识别 + 分句 + 统计
# ---------------------------------------------------------------------------

def _normalize_heading(line):  # 把标题行标准化，便于匹配
    """去掉序号、冒号、Markdown 井号与多余空白，返回小写纯标题。"""
    text = (line or "").strip()  # 去首尾空白
    text = re.sub(r"^#+\s*", "", text)  # 去掉 Markdown 标题井号
    text = re.sub(r"^[0-9一二三四五六七八九十]+[\.、)．:：]\s*", "", text)  # 去掉“1.”“一、”等序号
    text = re.sub(r"[:：]\s*$", "", text)  # 去掉行尾冒号
    return text.strip().lower()  # 统一小写便于比较


def _match_section(line):  # 判断一行是否是章节标题
    """返回章节 id 或 None；标题行必须足够短，避免把正文误判为标题。"""
    raw = (line or "").strip()  # 原始行
    if not raw or len(raw) > 40:  # 空行或过长（正文）直接排除
        return None  # 不是标题
    norm = _normalize_heading(raw)  # 标准化
    if not norm:  # 标准化后为空
        return None  # 不是标题
    for key, aliases in SECTION_DEFS:  # 遍历章节别名表
        for alias in aliases:  # 遍历该章节的所有写法
            if norm == alias or norm.startswith(alias + " ") or norm.endswith(" " + alias):  # 完全匹配或带修饰词
                return key  # 命中返回章节 id
    return None  # 未命中


def parse_report(report):  # 解析报告结构
    """把报告正文切分成章节、句子并统计覆盖率，返回结构化字典。"""
    text = (report or "").replace("\r\n", "\n").replace("\r", "\n")  # 统一换行符
    lines = text.split("\n")  # 按行切分
    sections = {}  # 章节容器
    for key, _ in SECTION_DEFS:  # 初始化五个章节
        sections[key] = {"text": "", "lines": [], "sentences": [], "chars": 0, "found": False,
                         "heading_line": None}  # 空结构
    sections["preamble"] = {"text": "", "lines": [], "sentences": [], "chars": 0, "found": False,
                            "heading_line": None}  # 开篇
    current = "preamble"  # 默认当前章节是开篇
    for index, line in enumerate(lines):  # 逐行扫描
        key = _match_section(line)  # 判断是否标题
        if key is not None:  # 是标题
            current = key  # 切换当前章节
            sections[key]["found"] = True  # 标记章节存在
            sections[key]["heading_line"] = index + 1  # 记录标题所在行号（1 起）
            remainder = re.sub(r"^[^:：]*[:：]", "", line).strip()  # 标题行内联正文（如“目的：测量 g”）
            if remainder and remainder != line.strip():  # 确实有内联正文
                sections[key]["lines"].append(remainder)  # 追加到章节内容
            continue  # 标题行本身不计入正文
        if line.strip():  # 非空行
            sections[current]["lines"].append(line.strip())  # 归入当前章节
    total_chars = 0  # 全文字符数
    for key, item in sections.items():  # 逐章节整理
        item["text"] = "\n".join(item["lines"]).strip()  # 合并正文
        item["chars"] = len(item["text"])  # 字符数
        item["sentences"] = split_sentences(item["text"])  # 中文/英文分句
        total_chars += item["chars"]  # 累计
    found_count = sum(1 for key, _ in SECTION_DEFS if sections[key]["found"])  # 五个核心章节命中数
    coverage = round(found_count / float(len(SECTION_DEFS)), 3)  # 覆盖率 0~1
    return {  # 返回结构
        "sections": sections,  # 章节明细
        "coverage": coverage,  # 章节覆盖率
        "total_chars": total_chars,  # 总字符数
        "sentence_count": sum(len(sections[k]["sentences"]) for k in sections),  # 句子总数
        "missing": [k for k, _ in SECTION_DEFS if not sections[k]["found"]],  # 缺失章节
    }  # 返回结束


# ---------------------------------------------------------------------------
# 三、代码静态分析（AST）
# ---------------------------------------------------------------------------

def _annotate_parents(tree):  # 给语法树节点补父指针
    """ast 默认没有 parent，这里补上，便于计算循环嵌套。"""
    for parent in ast.walk(tree):  # 遍历所有父节点
        for child in ast.iter_child_nodes(parent):  # 遍历子节点
            child._parent = parent  # 记录父指针
    return tree  # 返回树本身


def _loop_depth(tree):  # 计算最大循环嵌套层数
    """返回 for/while 的最大嵌套层数，用来提示复杂度问题。"""
    best = 0  # 最大深度
    for node in ast.walk(tree):  # 遍历节点
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):  # 是循环
            depth, parent = 1, getattr(node, "_parent", None)  # 初始层数 1
            while parent is not None:  # 向上追溯
                if isinstance(parent, (ast.For, ast.While, ast.AsyncFor)):  # 父级也是循环
                    depth += 1  # 层数加一
                parent = getattr(parent, "_parent", None)  # 继续向上
            best = max(best, depth)  # 更新最大值
    return best  # 返回


def analyze_code(code):  # 代码静态分析入口
    """返回 AST 指标、函数明细与问题清单；语法错误时仍给出正则退化的指标。"""
    code = (code or "")  # 容错
    lines = code.splitlines()  # 按行切分
    metrics = {  # 指标骨架
        "lines": len(lines),  # 总行数
        "code_lines": 0,  # 有效代码行
        "comment_lines": 0,  # 注释行
        "blank_lines": 0,  # 空行
        "max_line_length": 0,  # 最长行
        "functions": 0,  # 函数数量
        "max_function_length": 0,  # 最长函数行数
        "complexity": 1,  # 近似圈复杂度
        "loop_depth": 0,  # 循环嵌套
        "comment_ratio": 0.0,  # 注释比例
        "docstrings": 0,  # 带文档字符串的函数数
        "parsed": False,  # 是否成功解析
        "error": None,  # 语法错误信息
    }  # 指标骨架结束
    for line in lines:  # 逐行统计
        stripped = line.strip()  # 去空白
        if not stripped:  # 空行
            metrics["blank_lines"] += 1  # 计数
        elif stripped.startswith("#"):  # 注释行
            metrics["comment_lines"] += 1  # 计数
        else:  # 代码行
            metrics["code_lines"] += 1  # 计数
        metrics["max_line_length"] = max(metrics["max_line_length"], len(line))  # 更新最长行
    effective = metrics["code_lines"] or 1  # 有效行（防除零）
    metrics["comment_ratio"] = round(metrics["comment_lines"] / float(effective), 3)  # 注释比例
    issues = []  # 问题清单
    functions = []  # 函数明细
    try:  # 尝试解析语法树
        tree = ast.parse(code)  # 构建 AST
    except SyntaxError as exc:  # 语法错误
        metrics["error"] = {"message": exc.msg, "line": exc.lineno}  # 记录错误位置
        issues.append(_issue("syntax_error", "high", exc.lineno,  # 生成问题项
                             "The file cannot be parsed; fix syntax before grading code quality.",  # 英文
                             "文件无法解析，先修语法再评估代码质量。"))  # 中文
        return {"metrics": metrics, "functions": functions, "issues": issues}  # 提前返回
    _annotate_parents(tree)  # 补父指针
    complexity = 1  # 圈复杂度从 1 开始
    for node in ast.walk(tree):  # 遍历节点
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):  # 函数定义
            metrics["functions"] += 1  # 计数
            start = getattr(node, "lineno", 0)  # 起始行
            end = getattr(node, "end_lineno", start)  # 结束行
            length = max(0, end - start + 1)  # 函数长度
            doc = ast.get_docstring(node) is not None  # 是否有 docstring
            if doc:  # 有文档字符串
                metrics["docstrings"] += 1  # 计数
            functions.append({"name": node.name, "line": start, "length": length,  # 函数明细
                              "args": len(node.args.args), "docstring": doc})  # 参数与文档
            metrics["max_function_length"] = max(metrics["max_function_length"], length)  # 最长函数
            if length > 45:  # 函数过长
                issues.append(_issue("long_function", "low", start,  # 记录问题
                                     "Function `%s` is %d lines; split it into smaller steps." % (node.name, length),
                                     # 英文
                                     "函数 `%s` 有 %d 行，建议拆成更小的步骤。" % (node.name, length)))  # 中文
        if isinstance(node, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp)):  # 分支语句
            complexity += 1  # 复杂度加一
        if isinstance(node, ast.BoolOp):  # and / or 也等价于一个分支
            complexity += len(node.values) - 1  # 每个额外操作数加一
    metrics["complexity"] = complexity  # 写入复杂度
    metrics["loop_depth"] = _loop_depth(tree)  # 写入循环嵌套
    metrics["parsed"] = True  # 标记解析成功
    for node in ast.walk(tree):  # 第二轮：风格与风险模式
        if isinstance(node, ast.ExceptHandler) and node.type is None:  # 裸 except
            issues.append(_issue("bare_except", "medium", getattr(node, "lineno", 0),  # 记录
                                 "A bare `except:` swallows every error; catch the specific exception.",  # 英文
                                 "裸 `except:` 会吞掉所有异常，应捕获具体异常类型。"))  # 中文
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):  # 危险调用
            issues.append(_issue("unsafe_eval", "high", getattr(node, "lineno", 0),  # 记录
                                 "`eval`/`exec` executes arbitrary text; avoid it in submitted analysis code.",  # 英文
                                 "`eval`/`exec` 会执行任意文本，分析代码中应避免使用。"))  # 中文
        if isinstance(node, ast.Pass) and not isinstance(getattr(node, "_parent", None),
                                                         (ast.FunctionDef, ast.ClassDef)):  # 空实现
            issues.append(_issue("empty_block", "medium", getattr(node, "lineno", 0),  # 记录
                                 "A `pass` block means the logic is not implemented yet.",  # 英文
                                 "`pass` 代码块说明逻辑还没实现。"))  # 中文
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not ast.get_docstring(node):  # 缺文档
            issues.append(_issue("no_docstring", "low", getattr(node, "lineno", 0),  # 记录
                                 "Add a docstring to `%s` so the reader knows its contract." % node.name,  # 英文
                                 "给 `%s` 补一段文档字符串，说明输入输出。" % node.name))  # 中文
    if metrics["max_line_length"] > 120:  # 行太长
        issues.append(_issue("long_line", "low", 0,  # 记录
                             "Some lines exceed 120 characters; wrap them for review.",  # 英文
                             "有代码行超过 120 字符，建议换行便于评阅。"))  # 中文
    if metrics["comment_ratio"] < 0.05 and metrics["code_lines"] > 8:  # 注释太少
        issues.append(_issue("low_comments", "medium", 0,  # 记录
                             "Comment ratio is below 5%; explain each experimental step.",  # 英文
                             "注释率低于 5%，请为每个实验步骤补充说明。"))  # 中文
    return {"metrics": metrics, "functions": functions, "issues": issues}  # 返回分析结果


def _issue(code, severity, line, text_en, text_zh):  # 构造统一的问题结构
    """问题项：id、严重度、行号与双语说明，前端可直接渲染。"""
    return {"code": code, "severity": severity, "line": line,  # 基本字段
            "text_en": text_en, "text_zh": text_zh}  # 双语说明


# ---------------------------------------------------------------------------
# 四、内置 20 份“已评分样本”——同时充当 TF-IDF 语料与监督学习训练集
# ---------------------------------------------------------------------------

# 五个实验主题：每个主题提供中英文标题、五段原文与一段学生代码。
ARCHETYPES = [  # 主题列表
    {
        "key": "pendulum",  # 主题 id
        "title_en": "Measuring g with a simple pendulum",  # 英文标题
        "title_zh": "单摆测量重力加速度",  # 中文标题
        "purpose": "The purpose of this experiment is to determine the gravitational acceleration g from the period T of a simple pendulum and to test the relation T = 2*pi*sqrt(L/g).",
        # 目的
        "method": "We used a 1.20 m string, a 50.0 g steel bob and a photogate. Six lengths from 0.30 m to 1.20 m were tested. For each length the bob was released from 5 degrees and the time of 20 oscillations was recorded three times, then averaged.",
        # 方法
        "results": "The measured period increased from 1.10 s at 0.30 m to 2.20 s at 1.20 m. A linear fit of T^2 against L gave a slope of 4.03 s^2/m, therefore g = 9.79 m/s^2 with a relative error of 0.2% compared with 9.81 m/s^2.",
        # 结果
        "discussion": "The linear relation between T^2 and L confirms the theoretical model because the fitted line passes near the origin. The remaining deviation of 0.2% is probably caused by the finite amplitude of 5 degrees and by air resistance, which slightly lengthens the period.",
        # 讨论
        "conclusion": "The experiment verified the pendulum formula and produced g = 9.79 m/s^2. Repeating the timing ten times and using a smaller release angle would reduce the random error further.",
        # 结论
        "code": "# Fit the pendulum model\ndef gravity(lengths, periods):\n    \"\"\"Estimate g from lengths (m) and periods (s).\"\"\"\n    squares = [t * t for t in periods]\n    slope = 4 * 3.14159 ** 2 / (squares[-1] / lengths[-1])\n    return slope\n",
        # 代码
    },
    {
        "key": "titration",  # 主题 id
        "title_en": "Acid-base titration of acetic acid",  # 英文标题
        "title_zh": "酸碱滴定测定醋酸浓度",  # 中文标题
        "purpose": "This experiment aims to determine the concentration of an unknown acetic acid solution by titrating it with 0.100 mol/L sodium hydroxide and locating the equivalence point.",
        # 目的
        "method": "A 25.00 mL aliquot of the acid was pipetted into an Erlenmeyer flask, 2 drops of phenolphthalein were added, and NaOH was delivered from a burette in 0.5 mL increments near the endpoint. The titration was repeated three times and the volumes were averaged.",
        # 方法
        "results": "The average volume of NaOH was 22.40 mL. Using c1*V1 = c2*V2 the acid concentration is 0.0896 mol/L, with a standard deviation of 0.0004 mol/L over the three runs.",
        # 结果
        "discussion": "The three runs agree within 0.5%, which shows the endpoint detection was consistent. The slight overestimate is likely because one extra drop was added after the colour change, so the measured volume is a little high.",
        # 讨论
        "conclusion": "The acetic acid concentration is 0.0896 mol/L. Using a magnetic stirrer and a pH meter would make the endpoint sharper and reduce the systematic error.",
        # 结论
        "code": "# Average titre and concentration\ndef concentration(v_naoh, c_naoh, v_acid):\n    \"\"\"Return acid concentration from titration volumes.\"\"\"\n    moles = c_naoh * v_naoh / 1000.0\n    return moles / (v_acid / 1000.0)\n",
        # 代码
    },
    {
        "key": "ohm",  # 主题 id
        "title_en": "Ohm's law and resistor networks",  # 英文标题
        "title_zh": "欧姆定律与电阻网络",  # 中文标题
        "purpose": "The goal is to verify Ohm's law for a carbon resistor and to compare series and parallel equivalent resistances with theory.",
        # 目的
        "method": "A 100 ohm resistor was connected to a DC supply. Voltage was increased from 1.0 V to 6.0 V in 1.0 V steps and current was read with a digital multimeter. The series and parallel combinations of two resistors were measured with the same setup.",
        # 方法
        "results": "The V-I plot is linear with a slope of 101.5 ohm. The series combination measured 219 ohm against a predicted 220 ohm, and the parallel combination measured 48.6 ohm against a predicted 48.9 ohm.",
        # 结果
        "discussion": "The linearity supports Ohm's law within the meter accuracy. The small excess in resistance comes from the multimeter leads, which add about 0.3 ohm, and from the 1% tolerance of the resistors.",
        # 讨论
        "conclusion": "Ohm's law holds for the tested resistor and the network formulas are confirmed within 1%. Four-wire measurement would remove the lead resistance.",
        # 结论
        "code": "# Least squares slope for V-I data\ndef resistance(volts, amps):\n    \"\"\"Estimate R as the mean of V/I samples.\"\"\"\n    ratios = [v / i for v, i in zip(volts, amps) if i]\n    return sum(ratios) / len(ratios)\n",
        # 代码
    },
    {
        "key": "enzyme",  # 主题 id
        "title_en": "Enzyme kinetics of catalase",  # 英文标题
        "title_zh": "过氧化氢酶的酶动力学",  # 中文标题
        "purpose": "This work measures the initial reaction rate of catalase at different substrate concentrations in order to estimate Vmax and Km with a Lineweaver-Burk plot.",
        # 目的
        "method": "Catalase extract of 0.5 mL was added to 10 mL of hydrogen peroxide at concentrations from 0.02 to 0.20 mol/L at 25 Celsius. The oxygen volume was recorded every 10 s for 2 minutes, and the initial slope was taken from the first 30 s.",
        # 方法
        "results": "The initial rate rose from 0.42 to 2.35 mL/s and then levelled off. The double reciprocal plot gave Vmax = 2.70 mL/s and Km = 0.031 mol/L with R^2 = 0.994.",
        # 结果
        "discussion": "The saturation curve has the shape predicted by Michaelis-Menten kinetics because the active sites become fully occupied at high substrate concentration. The deviation at 0.20 mol/L may come from substrate inhibition and from temperature drift during the assay.",
        # 讨论
        "conclusion": "Vmax and Km were obtained and agree with literature values within 12%. Keeping the water bath at a fixed temperature would improve reproducibility.",
        # 结论
        "code": "# Lineweaver-Burk estimate\ndef km_vmax(substrate, rate):\n    \"\"\"Return (Km, Vmax) from substrate and initial rate lists.\"\"\"\n    xs = [1.0 / s for s in substrate]\n    ys = [1.0 / r for r in rate]\n    n = len(xs)\n    sx, sy = sum(xs), sum(ys)\n    sxx = sum(x * x for x in xs)\n    sxy = sum(x * y for x, y in zip(xs, ys))\n    slope = (n * sxy - sx * sy) / (n * sxx - sx * sx)\n    intercept = (sy - slope * sx) / n\n    return slope / intercept, 1.0 / intercept\n",
        # 代码
    },
    {
        "key": "photosynthesis",  # 主题 id
        "title_en": "Light intensity and photosynthesis rate",  # 英文标题
        "title_zh": "光照强度对光合作用速率的影响",  # 中文标题
        "purpose": "The experiment investigates how light intensity affects the rate of oxygen production by Elodea, and expects saturation at high intensity.",
        # 目的
        "method": "An Elodea sprig was placed in 150 mL of 1% sodium bicarbonate solution at 22 Celsius. A lamp was positioned at 10, 20, 30, 40 and 50 cm and bubbles were counted for 3 minutes after a 5 minute acclimation period.",
        # 方法
        "results": "Bubble counts increased from 14 per minute at 50 cm to 46 per minute at 20 cm and stayed near 47 per minute at 10 cm. The relationship is approximately linear up to 20 cm.",
        # 结果
        "discussion": "The plateau indicates that another factor, most likely carbon dioxide concentration or temperature, becomes limiting because the light reactions can no longer increase the overall rate. The linear part matches the expectation that photon flux limits the rate.",
        # 讨论
        "conclusion": "Photosynthesis rate rises with light intensity until saturation near 20 cm. Controlling temperature and CO2 concentration would make the curve more reliable.",
        # 结论
        "code": "# Bubble rate per minute\ndef rate(counts, minutes):\n    \"\"\"Convert bubble counts to bubbles per minute.\"\"\"\n    return [c / float(minutes) for c in counts]\n",
        # 代码
    },
]  # 主题列表结束

# 四档质量画像：人工五维得分与报告完整度，用于生成 20 份样本。
QUALITY_PROFILES = [  # 四个档位
    {"key": "excellent", "offset": 0, "scores": [92, 90, 91, 94, 96],
     "keep": ["purpose", "method", "results", "discussion", "conclusion"], "extra": True},  # 优秀
    {"key": "good", "offset": 1, "scores": [84, 80, 82, 85, 90],
     "keep": ["purpose", "method", "results", "discussion", "conclusion"], "extra": False},  # 良好
    {"key": "fair", "offset": 2, "scores": [73, 70, 71, 74, 82], "keep": ["purpose", "method", "results", "discussion"],
     "extra": False},  # 中等
    {"key": "weak", "offset": 3, "scores": [58, 55, 57, 60, 70], "keep": ["purpose", "method", "results"],
     "extra": False},  # 较弱
]  # 档位结束


def _build_samples():  # 构造 20 份已评分样本
    """用固定模板生成样本，保证每次启动数据一致（不依赖随机数）。"""
    samples = []  # 结果容器
    sid = 1  # 样本编号
    for arch in ARCHETYPES:  # 遍历五个主题
        for profile in QUALITY_PROFILES:  # 遍历四个档位
            kept = profile["keep"]  # 该档位保留的章节
            parts = []  # 报告段落
            for key in ("purpose", "method", "results", "discussion", "conclusion"):  # 按标准顺序拼接
                if key not in kept:  # 缺失章节直接跳过
                    continue  # 继续下一个
                heading = SECTION_NAMES[key]["en"]  # 章节英文标题
                body = arch[key]  # 原文
                if profile["key"] == "weak" and key == "method":  # 较弱样本的方法段更含糊
                    body = "The equipment was set up and the measurement was done several times. Some parameters were not recorded."  # 含糊描述
                if profile["key"] == "weak" and key == "results":  # 较弱样本的结果缺少单位对比
                    body = "The values changed as expected. The numbers are listed in the raw data table."  # 含糊结果
                parts.append("%s\n%s" % (heading, body))  # 拼接章节
            if profile["extra"]:  # 优秀样本补充参考文献
                parts.append(
                    "References\n[1] Halliday, Fundamentals of Physics, 10th ed.\n[2] Laboratory manual, chapter 3.")  # 参考文献
            report = "\n\n".join(parts)  # 合并整篇报告
            scores = dict(zip(DIMENSION_ORDER, profile["scores"]))  # 五维得分
            jitter = (sid % 3)  # 确定性微扰，避免 20 条样本完全重复
            scores = {k: max(0, min(100, v + (jitter - 1))) for k, v in scores.items()}  # 应用微扰
            total = round(sum(scores[k] * DEFAULT_RUBRIC[k] for k in DIMENSION_ORDER), 1)  # 加权总分
            code = arch["code"] if profile["key"] in ("excellent", "good") else _degrade_code(arch["code"],
                                                                                              profile["key"])  # 代码质量分档
            samples.append({  # 组装样本
                "id": "S%02d" % sid,  # 编号
                "title_en": arch["title_en"],  # 英文标题
                "title_zh": arch["title_zh"],  # 中文标题
                "quality": profile["key"],  # 质量档位
                "report": report,  # 报告全文
                "code": code,  # 学生代码
                "human_scores": scores,  # 人工五维得分
                "human_total": total,  # 人工总分
            })  # 样本结束
            sid += 1  # 编号递增
    return samples  # 返回 20 份


def _degrade_code(code, level):  # 降低代码质量，模拟真实学生作业
    """去掉注释与文档字符串，并在较弱档位加入裸 except，用于诚信/规范评分演示。"""
    text = code  # 复制
    text = re.sub(r"#.*", "", text)  # 去掉行注释
    text = re.sub(r'"""[^"]*"""', "", text)  # 去掉三引号文档字符串
    text = re.sub(r"\n\s*\n", "\n", text)  # 压缩空行
    if level == "weak":  # 最弱档位
        text += "\ntry:\n    result = eval(input('value'))\nexcept:\n    pass\n"  # 加入裸 except 与 eval
    return text.strip() + "\n"  # 返回


SAMPLE_CORPUS = _build_samples()  # 模块加载时构建一次（毫秒级）

# ---------------------------------------------------------------------------
# 五、监督模型：TF-IDF 语料、线性回归校准、决策树分级
# ---------------------------------------------------------------------------

# 用样本报告训练 TF-IDF，用于与提交报告做余弦相似度比对。
TFIDF_MODEL = tfidf_fit([s["report"] for s in SAMPLE_CORPUS])  # 语料只含 20 份样本


def _quality_features(calibrated, coverage, code_score):  # 决策树特征构造
    """三个特征：校准后总分、章节覆盖率、代码质量（0~100）。"""
    return [round(calibrated, 2), round(coverage * 100, 1), round(code_score, 1)]  # 返回特征列表


def _grade_of(total):  # 分数转等级
    """按阈值表把百分制总分映射到 A~F。"""
    for label, threshold in GRADE_THRESHOLDS:  # 从高到低匹配
        if total >= threshold:  # 达到阈值
            return label  # 返回等级
    return "F"  # 兜底


# ---------------------------------------------------------------------------
# 六、五维规则评分（每条规则都产出证据）
# ---------------------------------------------------------------------------

def _evidence(section_key, quote, line=None, kind="report"):  # 构造证据对象
    """证据 = 位置 + 原文引用；前端以引用块形式展示，便于教师复核。"""
    where = SECTION_NAMES.get(section_key, SECTION_NAMES["preamble"])  # 取章节双语名
    return {  # 返回证据
        "kind": kind,  # report 或 code
        "where_en": where["en"],  # 英文位置
        "where_zh": where["zh"],  # 中文位置
        "quote": (quote or "").strip()[:280],  # 原文引用（截断，防止超长）
        "line": line,  # 代码行号（报告证据为 None）
    }  # 返回结束


def _first_sentence(section, pattern=None):  # 从章节里取第一句（可带筛选）
    """带 pattern 时只返回命中的句子（未命中返回空串）；不带 pattern 时返回首句。"""
    sentences = section.get("sentences") or []  # 句子列表
    if not sentences:  # 空章节
        return ""  # 返回空
    if pattern:  # 需要筛选
        for sentence in sentences:  # 遍历
            if re.search(pattern, sentence, re.I):  # 命中
                return sentence  # 返回命中句
        return ""  # 一个都没命中时明确返回空，避免误当证据
    return sentences[0]  # 默认首句


def _score_correctness(parsed, code_info):  # 正确性评分
    """检查“目的—数据—结论”闭环与代码可运行性，逐条累加得分。"""
    sections = parsed["sections"]  # 章节
    score = 40.0  # 基础分（结构完整但证据不足）
    evidence = []  # 证据列表
    if sections["purpose"]["found"]:  # 有目的
        score += 6  # 加分
        evidence.append(_evidence("purpose", _first_sentence(sections["purpose"])))  # 记录证据
    if sections["results"]["found"]:  # 有结果
        score += 8  # 加分
        numeric = _first_sentence(sections["results"], r"\d")  # 找含数字的句子
        if numeric:  # 有量化数据
            score += 18  # 再加分
            evidence.append(_evidence("results", numeric))  # 记录证据
        else:  # 无数据
            score -= 8  # 扣分：只有定性描述
            evidence.append(_evidence("results", "No numeric measurement was found in the results."))  # 证据
    if sections["conclusion"]["found"]:  # 有结论
        score += 10  # 加分
        evidence.append(_evidence("conclusion", _first_sentence(sections["conclusion"])))  # 记录
    metrics = code_info["metrics"]  # 代码指标
    if metrics["parsed"]:  # 代码可解析
        score += 6  # 加分
    if metrics["functions"] > 0:  # 有函数封装
        score += 5  # 加分
    if re.search(r"\b(m/s\^?2|mol/L|ohm|%|mL|s)\b", sections["results"]["text"]):  # 结果带单位
        score += 7  # 加分
        evidence.append(_evidence("results", _first_sentence(sections["results"], r"\b(m/s|mol/L|ohm|%|mL|s)\b")))  # 证据
    return min(100.0, round(score, 1)), evidence  # 返回分数与证据


def _score_method(parsed, code_info):  # 方法评分
    """可复现性：器材、参数、步骤、控制变量；代码中的过程化实现也算方法证据。"""
    sections = parsed["sections"]  # 章节
    method = sections["method"]  # 方法章节
    score = 38.0  # 基础分
    evidence = []  # 证据
    if method["found"]:  # 有方法章节
        score += 14  # 加分
        evidence.append(_evidence("method", _first_sentence(method)))  # 证据
    if method["chars"] >= 120:  # 有足够细节
        score += 10  # 加分
    if re.search(r"\d", method["text"]):  # 含参数数字
        score += 10  # 加分
        evidence.append(_evidence("method", _first_sentence(method, r"\d")))  # 证据
    if re.search(r"\b(first|then|next|finally|step|repeat|each|controlled)\b|首先|然后|接着|重复", method["text"],
                 re.I):  # 步骤词
        score += 8  # 加分
    metrics = code_info["metrics"]  # 代码指标
    if metrics["functions"] >= 1:  # 有函数
        score += 8  # 加分
    if metrics["comment_ratio"] >= 0.08:  # 有注释
        score += 6  # 加分
    if metrics["parsed"] and metrics["functions"] == 0:  # 全部写成脚本
        evidence.append(
            _evidence("method", "No function is defined; the analysis is a flat script.", kind="code"))  # 提示
    return min(100.0, round(score, 1)), evidence  # 返回


def _score_analysis(parsed, code_info):  # 分析评分
    """讨论深度：因果解释、理论对比、误差来源、改进建议。"""
    discussion = parsed["sections"]["discussion"]  # 讨论章节
    score = 38.0  # 基础分
    evidence = []  # 证据
    if discussion["found"]:  # 有讨论
        score += 16  # 加分
        evidence.append(_evidence("discussion", _first_sentence(discussion)))  # 证据
    if discussion["chars"] >= 150:  # 足够长
        score += 10  # 加分
    if re.search(r"\b(because|therefore|due to|as a result|which shows|explains?)\b|因为|所以|说明|导致|由此可见",
                 discussion["text"], re.I):  # 因果词
        score += 10  # 加分
        evidence.append(
            _evidence("discussion", _first_sentence(discussion, r"because|therefore|due to|说明|因为")))  # 证据
    if re.search(r"\b(deviation|error|uncertainty|tolerance|accuracy)\b|误差|偏差|不确定度", discussion["text"],
                 re.I):  # 误差讨论
        score += 10  # 加分
        evidence.append(_evidence("discussion", _first_sentence(discussion, r"deviation|error|误差|偏差")))  # 证据
    if re.search(r"\b(improve|limitation|next time|would reduce|source of)\b|改进|不足|下次", discussion["text"],
                 re.I):  # 改进建议
        score += 8  # 加分
    if not discussion["found"]:  # 缺讨论
        evidence.append(
            _evidence("results", "No discussion section was found; the report only lists numbers.", kind="code"))  # 提示
    return min(100.0, round(score, 1)), evidence  # 返回


def _score_norm(parsed, code_info):  # 规范性评分
    """结构完整、单位、句子长度、代码注释与文档字符串、行宽。"""
    sections = parsed["sections"]  # 章节
    score = 48.0  # 基础分
    evidence = []  # 证据
    if parsed["coverage"] >= 0.999:  # 五章节齐全
        score += 12  # 加分
    else:  # 缺章节
        missing = parsed["missing"]  # 缺失列表
        evidence.append(_evidence("preamble", "Missing sections: " + ", ".join(missing)))  # 证据
    sentences = [s for s in sections["results"]["sentences"] + sections["discussion"]["sentences"] if s]  # 取样句
    if sentences:  # 有句子
        avg_len = sum(len(s) for s in sentences) / float(len(sentences))  # 平均句长
        if 20 <= avg_len <= 160:  # 长度合理
            score += 6  # 加分
    metrics = code_info["metrics"]  # 代码指标
    if metrics["parsed"]:  # 可解析
        score += 6  # 加分
    if metrics["comment_ratio"] >= 0.08:  # 注释达标
        score += 8  # 加分
    else:  # 注释不足
        evidence.append(
            _evidence("method", "Comment ratio %.1f%%, below the 8%% guideline." % (metrics["comment_ratio"] * 100),
                      kind="code"))  # 证据
    if metrics["max_line_length"] <= 110:  # 行宽合规
        score += 6  # 加分
    else:  # 行太长
        evidence.append(
            _evidence("method", "Longest code line is %d characters." % metrics["max_line_length"], kind="code"))  # 证据
    if metrics["functions"] and metrics["docstrings"] == metrics["functions"]:  # 每个函数都有 docstring
        score += 6  # 加分
    if re.search(r"\b(Table|Figure|Fig\.)\b|表\s*\d|图\s*\d", parsed["sections"]["results"]["text"]):  # 有图表引用
        score += 6  # 加分
    return min(100.0, round(score, 1)), evidence  # 返回


def _similarity(report):  # 与样本库比对
    """返回最高相似度、对应样本编号与前三名，用于诚信提示。"""
    vector = tfidf_vector(TFIDF_MODEL, report or "")  # 提交文本向量
    ranked = []  # 排名
    for index, sample_vec in enumerate(TFIDF_MODEL["vectors"]):  # 遍历样本
        score = cosine(vector, sample_vec)  # 余弦相似度
        ranked.append((round(score, 4), SAMPLE_CORPUS[index]["id"], SAMPLE_CORPUS[index]["title_en"]))  # 记录
    ranked.sort(key=lambda item: item[0], reverse=True)  # 降序
    return {"max": ranked[0][0] if ranked else 0.0,  # 最高相似度
            "match_id": ranked[0][1] if ranked else None,  # 最像的样本
            "match_title": ranked[0][2] if ranked else "",  # 标题
            "top": [{"id": r[1], "title": r[2], "similarity": r[0]} for r in ranked[:3]]}  # 前三名


def _score_integrity(parsed, code_info, sim):  # 诚信评分
    """原创性：与样本库相似度、是否交代数据来源、句子重复率。"""
    score = 100.0  # 从满分开始扣
    evidence = []  # 证据
    if sim["max"] >= 0.90:  # 高度相似
        score -= 35  # 大幅扣分
        evidence.append(_evidence("preamble", "Similarity %.0f%% with graded sample %s." % (
            sim["max"] * 100, sim["match_id"])))  # 证据
    elif sim["max"] >= 0.75:  # 中等相似
        score -= 15  # 扣分
        evidence.append(_evidence("preamble", "Similarity %.0f%% with graded sample %s." % (
            sim["max"] * 100, sim["match_id"])))  # 证据
    text = parsed["sections"]["discussion"]["text"] + parsed["sections"]["results"]["text"]  # 正文
    if not re.search(r"\b(raw data|recorded|measured by|collected|reference|manual)\b|原始数据|记录|参考|手册", text,
                     re.I):  # 未交代数据来源
        score -= 8  # 扣分
        evidence.append(_evidence("results", "No statement about how the raw data were recorded or referenced."))  # 证据
    sentences = []  # 所有句子
    for key, _ in SECTION_DEFS:  # 遍历章节
        sentences.extend(parsed["sections"][key]["sentences"])  # 收集句子
    if sentences:  # 有句子
        unique = len(set(s.strip().lower() for s in sentences))  # 去重后的数量
        repetition = 1.0 - unique / float(len(sentences))  # 重复率
        if repetition > 0.25:  # 重复太多
            score -= 10  # 扣分
            evidence.append(
                _evidence("preamble", "%.0f%% of the sentences are repeated verbatim." % (repetition * 100)))  # 证据
    return max(0.0, round(score, 1)), evidence  # 返回


# ---------------------------------------------------------------------------
# 六点五、用 20 份已评分样本训练“校准回归 + 分级决策树”
# ---------------------------------------------------------------------------

def _score_dimensions(report, code, weights):  # 一次性算出五维规则分
    """供训练与批改共用，避免重复实现评分逻辑。"""
    parsed = parse_report(report)  # 结构解析
    code_info = analyze_code(code)  # 代码分析
    sim = _similarity(report)  # 相似度
    dim_scores = {  # 维度得分
        "correctness": _score_correctness(parsed, code_info)[0],  # 正确性
        "method": _score_method(parsed, code_info)[0],  # 方法
        "analysis": _score_analysis(parsed, code_info)[0],  # 分析
        "norm": _score_norm(parsed, code_info)[0],  # 规范
        "integrity": _score_integrity(parsed, code_info, sim)[0],  # 诚信
    }  # 结束
    return dim_scores, parsed, code_info, sim  # 返回中间结果


def _train_models():  # 训练校准回归与决策树
    """在模块加载时执行一次：把加权规则分校准到教师总分，并学习等级边界。"""
    features = []  # 回归特征（加权规则分，一维）
    targets = []  # 回归目标（人工总分）
    dim_rows = []  # 保存每条样本的五维分，便于构造树特征
    for sample in SAMPLE_CORPUS:  # 遍历 20 份样本
        dim_scores, parsed, code_info, _sim = _score_dimensions(  # 计算该样本的规则分
            sample["report"], sample["code"], DEFAULT_RUBRIC)  # 使用默认权重
        raw = sum(dim_scores[k] * DEFAULT_RUBRIC[k] for k in DIMENSION_ORDER)  # 加权规则总分
        features.append([round(raw, 2)])  # 一维特征避免共线
        targets.append(sample["human_total"])  # 教师总分作为标签
        dim_rows.append((raw, parsed["coverage"], _code_quality_score(code_info)))  # 覆盖率与代码质量
    model = linear_regression_fit(features, targets, ridge=0.001)  # 最小二乘校准
    preds = [linear_regression_predict(model, row) for row in features]  # 训练集预测
    tree_x = []  # 决策树特征
    tree_y = []  # 决策树标签
    for index, (raw, coverage, code_score) in enumerate(dim_rows):  # 遍历样本
        calibrated = max(0.0, min(100.0, preds[index]))  # 截断到百分制
        tree_x.append(_quality_features(calibrated, coverage, code_score))  # 三特征
        tree_y.append(_grade_of(targets[index]))  # 教师总分对应等级
    tree = decision_tree_fit(tree_x, tree_y,  # 训练决策树
                             feature_names=["calibrated_score", "section_coverage", "code_quality"],  # 特征名
                             max_depth=4, min_samples=2)  # 控制深度便于解释
    return model, round(r2_score(targets, preds), 4), tree, features, targets  # 返回模型与指标


# 模块级常量在文件末尾赋值（此时所有评分函数都已定义），见文件最后一行。

# ---------------------------------------------------------------------------
# 七、主评分流程
# ---------------------------------------------------------------------------

def grade_report(report, code, rubric=None, title=""):  # 单份批改入口
    """返回完整批改报告；rubric 为管理员调整后的权重（可选）。"""
    weights = _valid_weights(rubric or _load_rubric())  # 载入并校验权重
    parsed = parse_report(report)  # 解析结构
    code_info = analyze_code(code)  # 静态分析
    sim = _similarity(report)  # 相似度
    scorers = {  # 维度 -> 评分函数
        "correctness": lambda: _score_correctness(parsed, code_info),  # 正确性
        "method": lambda: _score_method(parsed, code_info),  # 方法
        "analysis": lambda: _score_analysis(parsed, code_info),  # 分析
        "norm": lambda: _score_norm(parsed, code_info),  # 规范
        "integrity": lambda: _score_integrity(parsed, code_info, sim),  # 诚信
    }  # 映射结束
    dimensions = []  # 维度结果
    dim_scores = {}  # 便于回归取特征
    for key in DIMENSION_ORDER:  # 按固定顺序评分
        value, evidence = scorers[key]()  # 执行评分
        dim_scores[key] = value  # 记录
        weighted = round(value * weights[key], 1)  # 加权贡献
        dimensions.append({  # 组装维度
            "key": key,  # id
            "name_en": DIMENSIONS[key]["en"],  # 英文名
            "name_zh": DIMENSIONS[key]["zh"],  # 中文名
            "desc_en": DIMENSIONS[key]["desc_en"],  # 英文说明
            "desc_zh": DIMENSIONS[key]["desc_zh"],  # 中文说明
            "score": value,  # 0~100 分
            "weight": weights[key],  # 权重
            "weighted": weighted,  # 加权分
            "evidence": evidence[:4],  # 证据（最多 4 条）
            "comment_en": _dimension_comment(key, value, lang="en"),  # 英文评语
            "comment_zh": _dimension_comment(key, value, lang="zh"),  # 中文评语
        })  # 维度结束
    raw_total = round(sum(dim_scores[k] * weights[k] for k in DIMENSION_ORDER), 1)  # 加权原始总分
    calibrated = linear_regression_predict(CALIBRATION_MODEL, [raw_total])  # 线性回归校准到教师口径
    calibrated = round(max(0.0, min(100.0, calibrated)), 1)  # 截断到 0~100
    code_score = _code_quality_score(code_info)  # 代码质量分
    features = _quality_features(calibrated, parsed["coverage"], code_score)  # 决策树特征
    tree_grade = decision_tree_predict(GRADE_TREE, features) or _grade_of(calibrated)  # 决策树给等级
    threshold_grade = _grade_of(calibrated)  # 阈值给等级
    # 护栏：决策树与阈值取“更保守”（更差）的一档，避免出现“84 分却判 A”这类不一致。
    grade = tree_grade if GRADE_ORDER.index(tree_grade) >= GRADE_ORDER.index(threshold_grade) else threshold_grade
    suggestions = _suggestions(parsed, code_info, dim_scores, sim, weights)  # 改进建议
    return {  # 返回完整结果
        "title": title or "Untitled submission",  # 标题
        "score_raw": raw_total,  # 规则加权分
        "score": calibrated,  # 校准后总分
        "grade": grade,  # 最终等级（保守护栏后）
        "tree_grade": tree_grade,  # 决策树原始判断
        "threshold_grade": threshold_grade,  # 阈值判断
        "grade_en": GRADE_LABELS.get(grade, GRADE_LABELS["F"])["en"],  # 等级英文说明
        "grade_zh": GRADE_LABELS.get(grade, GRADE_LABELS["F"])["zh"],  # 等级中文说明
        "dimensions": dimensions,  # 五维明细
        "weights": weights,  # 本次使用的权重
        "sections": {k: {"found": v["found"], "chars": v["chars"], "sentences": len(v["sentences"]),  # 章节统计
                         "heading_line": v["heading_line"]} for k, v in parsed["sections"].items()},  # 每章
        "coverage": parsed["coverage"],  # 覆盖率
        "missing": parsed["missing"],  # 缺失章节
        "code": code_info,  # 代码分析
        "code_score": code_score,  # 代码质量分
        "similarity": sim,  # 相似度
        "calibration": {"r2": CALIBRATION_R2, "samples": len(SAMPLE_CORPUS),  # 校准信息
                        "intercept": round(CALIBRATION_MODEL["b"], 3),  # 截距
                        "coefficients": [round(w, 3) for w in CALIBRATION_MODEL["w"]]},  # 系数
        "tree_features": features,  # 决策树输入
        "tree_rules": tree_to_rules(GRADE_TREE)[:10],  # 决策树规则（前 10 条）
        "suggestions": suggestions,  # 改进建议
        "summary_en": _summary(calibrated, grade, dim_scores, parsed, lang="en"),  # 英文摘要
        "summary_zh": _summary(calibrated, grade, dim_scores, parsed, lang="zh"),  # 中文摘要
        "word_count": parsed["total_chars"],  # 字符数
    }  # 返回结束


def _code_quality_score(code_info):  # 代码质量综合分
    """把 AST 指标压成一个 0~100 的分数，供决策树与界面使用。"""
    metrics = code_info["metrics"]  # 指标
    if not metrics["code_lines"]:  # 没有代码
        return 0.0  # 0 分
    score = 55.0  # 基础分
    if metrics["parsed"]:  # 能解析
        score += 10  # 加分
    score += min(15, metrics["functions"] * 5)  # 函数封装
    score += min(10, metrics["comment_ratio"] * 100)  # 注释
    score += min(6, metrics["docstrings"] * 3)  # 文档字符串
    penalty = {"high": 12, "medium": 6, "low": 2}  # 严重度扣分表
    for issue in code_info["issues"]:  # 遍历问题
        score -= penalty.get(issue["severity"], 2)  # 扣分
    return max(0.0, min(100.0, round(score, 1)))  # 截断


def _dimension_comment(key, value, lang):  # 维度评语
    """按分数段给一句人话评语，英文与中文一一对应。"""
    if value >= 85:  # 优秀
        return {"en": "Strong and complete; only polish is needed.", "zh": "扎实完整，只需打磨细节。"}[lang]  # 返回
    if value >= 70:  # 良好
        return {"en": "Acceptable, but one or two required elements are thin.", "zh": "基本合格，但有一两处要素偏薄。"}[
            lang]  # 返回
    if value >= 55:  # 中等
        return {"en": "Below the expected level; revise this dimension before resubmission.",
                "zh": "低于预期，建议修改该维度后再提交。"}[lang]  # 返回
    return {"en": "Critical gap: this dimension carries a large share of the rubric.",
            "zh": "关键缺口：该维度在量规中占比很重。"}[lang]  # 返回


def _summary(total, grade, dim_scores, parsed, lang):  # 生成摘要句
    """摘要遵循“总分 → 最强项 → 最弱项 → 下一步”的顺序。"""
    strongest = max(dim_scores, key=dim_scores.get)  # 最强维度
    weakest = min(dim_scores, key=dim_scores.get)  # 最弱维度
    if lang == "zh":  # 中文
        return "总分 %.1f（等级 %s）。最强项为%s，最弱项为%s；%s 建议优先补齐：%s。" % (  # 模板
            total, grade, DIMENSIONS[strongest]["zh"], DIMENSIONS[weakest]["zh"],  # 参数
            ("缺失章节：" + "、".join(parsed["missing"]) + "。") if parsed["missing"] else "章节齐全。",  # 缺失提示
            DIMENSIONS[weakest]["desc_zh"])  # 建议
    return "Total %.1f (grade %s). Strongest dimension: %s; weakest: %s. %s Next step: %s." % (  # 英文模板
        total, grade, DIMENSIONS[strongest]["en"], DIMENSIONS[weakest]["en"],  # 参数
        ("Missing sections: " + ", ".join(parsed["missing"]) + ". ") if parsed["missing"] else "All sections present. ",
        # 缺失提示
        DIMENSIONS[weakest]["desc_en"])  # 建议


def _suggestions(parsed, code_info, dim_scores, sim, weights):  # 生成个性化改进建议
    """每个建议都带“去哪里改”，并按权重 × 失分排序，优先展示影响最大的。"""
    items = []  # 建议容器
    for key in DIMENSION_ORDER:  # 遍历维度
        deficit = (100.0 - dim_scores[key]) * weights[key]  # 影响分 = 失分 × 权重
        if dim_scores[key] >= 82:  # 已达良好
            continue  # 不再提示
        where = {"correctness": "results", "method": "method",  # 维度到章节的映射
                 "analysis": "discussion", "norm": "preamble", "integrity": "preamble"}[key]  # 取章节
        items.append({  # 组装建议
            "dimension": key,  # 维度
            "impact": round(deficit, 1),  # 影响分
            "severity": "high" if deficit >= 12 else ("medium" if deficit >= 6 else "low"),  # 严重度
            "where_en": SECTION_NAMES[where]["en"],  # 英文位置
            "where_zh": SECTION_NAMES[where]["zh"],  # 中文位置
            "text_en": _suggestion_text(key, "en"),  # 英文建议
            "text_zh": _suggestion_text(key, "zh"),  # 中文建议
        })  # 结束
    if parsed["sections"]["discussion"]["found"]:  # 有讨论章节
        sentence = _first_sentence(parsed["sections"]["discussion"])  # 取首句
        if sentence and len(sentence) < 60:  # 太短
            items.append({"dimension": "analysis", "impact": 4.0, "severity": "medium",  # 建议
                          "where_en": "Discussion", "where_zh": "讨论",  # 位置
                          "text_en": "Expand the discussion; currently the first argument is only: \"%s\"" % sentence[
                                                                                                             :80],  # 英文
                          "text_zh": "讨论需要展开；目前第一句论据只有：\"%s\"" % sentence[:80]})  # 中文
    for issue in code_info["issues"][:4]:  # 代码问题转建议
        items.append({"dimension": "norm", "impact": 3.0 if issue["severity"] == "low" else 6.0,  # 影响
                      "severity": issue["severity"],  # 严重度
                      "where_en": "Code line %s" % (issue["line"] or "-"),  # 英文位置
                      "where_zh": "代码第 %s 行" % (issue["line"] or "-"),  # 中文位置
                      "text_en": issue["text_en"], "text_zh": issue["text_zh"]})  # 文案
    if sim["max"] >= 0.9:  # 高度雷同
        items.append({"dimension": "integrity", "impact": 15.0, "severity": "high",  # 建议
                      "where_en": "Whole report", "where_zh": "全文",  # 位置
                      "text_en": "Rewrite the report in your own words; similarity with sample %s is %.0f%%." % (
                          sim["match_id"], sim["max"] * 100),  # 英文
                      "text_zh": "请用自己的语言重写；与样本 %s 的相似度为 %.0f%%。" % (
                          sim["match_id"], sim["max"] * 100)})  # 中文
    items.sort(key=lambda item: item["impact"], reverse=True)  # 影响大的排前面
    return items[:8]  # 最多 8 条


def _suggestion_text(key, lang):  # 维度到建议文案
    """固定模板 + 双语，保证建议具体、可执行。"""
    table = {  # 建议表
        "correctness": {
            "en": "State the measured value with units and compare it with the accepted value and relative error.",
            # 正确性
            "zh": "写出带单位的测量值，并与公认值、相对误差做对比。"},  # 中文
        "method": {"en": "Add equipment models, parameter values, control variables and the number of repetitions.",
                   # 方法
                   "zh": "补充器材型号、参数取值、控制变量与重复次数。"},  # 中文
        "analysis": {"en": "Explain why the data look like this, cite theory, and name at least one error source.",
                     # 分析
                     "zh": "解释数据为何如此，引用理论，并至少指出一个误差来源。"},  # 中文
        "norm": {"en": "Complete all five sections, add units to every table column and comment non-obvious code.",
                 # 规范
                 "zh": "补齐五个章节，为每个表格列加单位，并给不直观的代码加注释。"},  # 中文
        "integrity": {"en": "Describe how the raw data were recorded and avoid copying sentences from other reports.",
                      # 诚信
                      "zh": "说明原始数据的记录方式，避免照抄其它报告句子。"},  # 中文
    }  # 表结束
    return table[key][lang]  # 返回对应语言


# ---------------------------------------------------------------------------
# 八、量规读写（管理员可调）
# ---------------------------------------------------------------------------

def _store():  # 取共享数据仓库
    """从 Flask 扩展里取 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """Bearer 优先，其次 Cookie；游客返回 None。"""
    header = request.headers.get("Authorization", "")  # 读取头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 提取令牌
    return _store().get_session_user(token) if token else None  # 查询会话


def _valid_weights(raw):  # 校验并归一化权重
    """保证五个维度齐全、非负、总和为 1；异常时回退默认值。"""
    weights = {}  # 结果
    if not isinstance(raw, dict):  # 非字典
        return dict(DEFAULT_RUBRIC)  # 回退默认
    total = 0.0  # 总和
    for key in DIMENSION_ORDER:  # 遍历维度
        try:  # 容错转换
            value = float(raw.get(key, DEFAULT_RUBRIC[key]))  # 取权重
        except (TypeError, ValueError):  # 非法值
            value = DEFAULT_RUBRIC[key]  # 回退
        value = max(0.0, min(1.0, value))  # 截断
        weights[key] = value  # 记录
        total += value  # 累加
    if total <= 0:  # 全为 0
        return dict(DEFAULT_RUBRIC)  # 回退
    return {key: round(weights[key] / total, 4) for key in DIMENSION_ORDER}  # 归一化


def _load_rubric():  # 读取已保存量规
    """从 kv 表读取；没有则返回默认权重。"""
    try:  # 允许在请求上下文之外调用（自测 / 批量脚本）
        raw = _store().get_kv("report_grader_rubric", None)  # 查询
    except Exception:  # 无应用上下文或数据库异常
        raw = None  # 视为未保存
    return _valid_weights(raw) if raw else dict(DEFAULT_RUBRIC)  # 校验后返回


# ---------------------------------------------------------------------------
# 九、HTTP 路由
# ---------------------------------------------------------------------------

@bp.post("/engine/grade")  # 单份批改
def grade():  # 视图
    """接收报告正文与代码，返回分数、等级、证据与建议，并为登录用户保存历史。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    report = data.get("report") or ""  # 报告正文
    code = data.get("code") or ""  # 学生代码
    title = (data.get("title") or "").strip()[:120]  # 标题
    if not report.strip():  # 空报告
        return jsonify({"ok": False, "error": "report text is required"}), 400  # 返回 400
    if len(report) > 40000 or len(code) > 40000:  # 体积限制
        return jsonify({"ok": False, "error": "input too large"}), 413  # 返回 413
    rubric = data.get("rubric") if isinstance(data.get("rubric"), dict) else None  # 可选权重
    result = grade_report(report, code, rubric=rubric, title=title)  # 执行批改
    result["guest"] = _current_user() is None  # 是否游客
    user = _current_user()  # 当前用户
    if user:  # 登录用户
        _store().add_record(user["id"], "report_grade", {  # 保存历史
            "title": title or "Untitled submission",  # 标题
            "score": result["score"],  # 总分
            "grade": result["grade"],  # 等级
            "summary_en": result["summary_en"],  # 英文摘要
            "summary_zh": result["summary_zh"],  # 中文摘要
            "coverage": result["coverage"],  # 覆盖率
            "suggestions": len(result["suggestions"]),  # 建议数
            "at": _now(),  # 时间
        })  # 记录结束
        _store().log(user["username"], "report_grade", {"score": result["score"], "grade": result["grade"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/batch")  # 批量批改
def batch():  # 视图
    """接收多条 {title, report, code}，返回逐条结果与统计，并保存一次汇总记录。"""
    data = request.get_json(silent=True) or {}  # 解析
    items = data.get("items")  # 条目
    if not isinstance(items, list) or not items:  # 校验
        return jsonify({"ok": False, "error": "items must be a non-empty array"}), 400  # 400
    if len(items) > 30:  # 限制条数
        return jsonify({"ok": False, "error": "at most 30 reports per batch"}), 400  # 400
    rubric = data.get("rubric") if isinstance(data.get("rubric"), dict) else None  # 权重
    results = []  # 结果
    for index, item in enumerate(items):  # 逐条批改
        if not isinstance(item, dict):  # 非法条目
            continue  # 跳过
        report = (item.get("report") or "")[:40000]  # 报告
        code = (item.get("code") or "")[:40000]  # 代码
        title = (item.get("title") or ("Submission %d" % (index + 1))).strip()[:120]  # 标题
        if not report.strip():  # 空报告
            results.append({"title": title, "error": "empty report", "score": 0,  # 占位结果
                            "grade": "-", "dimensions": [], "suggestions": []})  # 空结构
            continue  # 下一条
        results.append(grade_report(report, code, rubric=rubric, title=title))  # 批改
    valid = [r for r in results if r.get("score") is not None and r.get("grade") != "-"]  # 有效结果
    distribution = {}  # 等级分布
    for r in valid:  # 遍历
        distribution[r["grade"]] = distribution.get(r["grade"], 0) + 1  # 计数
    average = round(sum(r["score"] for r in valid) / float(len(valid)), 1) if valid else 0.0  # 平均分
    user = _current_user()  # 当前用户
    if user:  # 保存汇总
        _store().add_record(user["id"], "report_batch", {  # 记录
            "count": len(results), "average": average, "distribution": distribution,  # 统计
            "at": _now(),  # 时间
        })  # 结束
        _store().log(user["username"], "report_batch", {"count": len(results), "average": average})  # 审计
    return jsonify({"ok": True, "data": {  # 返回
        "items": results,  # 逐条结果
        "stats": {"count": len(results), "average": average,  # 统计
                  "distribution": distribution,  # 分布
                  "highest": max([r["score"] for r in valid], default=0),  # 最高分
                  "lowest": min([r["score"] for r in valid], default=0)},  # 最低分
    }})  # 结束


@bp.get("/engine/rubric")  # 读取量规
def get_rubric():  # 视图
    """返回当前权重、维度定义与样本统计，供量规编辑器与图表使用。"""
    weights = _load_rubric()  # 当前权重
    totals = [s["human_total"] for s in SAMPLE_CORPUS]  # 样本总分
    return jsonify({"ok": True, "data": {  # 返回
        "weights": weights,  # 权重
        "default": DEFAULT_RUBRIC,  # 默认值（用于重置）
        "dimensions": [{"key": k, "en": DIMENSIONS[k]["en"], "zh": DIMENSIONS[k]["zh"],  # 维度定义
                        "desc_en": DIMENSIONS[k]["desc_en"], "desc_zh": DIMENSIONS[k]["desc_zh"]}  # 说明
                       for k in DIMENSION_ORDER],  # 列表
        "samples": len(SAMPLE_CORPUS),  # 样本数
        "sample_average": round(sum(totals) / float(len(totals)), 1),  # 样本平均分
        "calibration_r2": CALIBRATION_R2,  # 校准 R²
        "can_edit": bool(_current_user() and _current_user()["role"] == "admin"),  # 是否可编辑
    }})  # 结束


@bp.post("/engine/rubric")  # 保存量规
def save_rubric():  # 视图
    """仅管理员可调权重；保存到 kv 表并写审计。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    if user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 解析
    raw = data.get("weights")  # 权重
    if not isinstance(raw, dict):  # 校验
        return jsonify({"ok": False, "error": "weights object required"}), 400  # 400
    weights = _valid_weights(raw)  # 归一化
    _store().set_kv("report_grader_rubric", weights)  # 保存
    _store().log(user["username"], "rubric_update", weights)  # 审计
    return jsonify({"ok": True, "data": {"weights": weights}})  # 返回


@bp.get("/engine/samples")  # 样本列表
def samples():  # 视图
    """返回 20 份已评分样本（可只取摘要），用于界面参考与演示。"""
    full = request.args.get("full") == "1"  # 是否返回全文
    items = []  # 结果
    for s in SAMPLE_CORPUS:  # 遍历
        item = {"id": s["id"], "title_en": s["title_en"], "title_zh": s["title_zh"],  # 基本信息
                "quality": s["quality"], "human_total": s["human_total"],  # 质量与总分
                "human_scores": s["human_scores"]}  # 五维得分
        if full:  # 需要全文
            item["report"] = s["report"]  # 报告
            item["code"] = s["code"]  # 代码
        items.append(item)  # 加入
    return jsonify({"ok": True, "data": {"samples": items,  # 返回
                                         "calibration_r2": CALIBRATION_R2}})  # 附带 R²


def _now():  # 当前时间字符串
    """统一时间格式（前端直接显示，避免时区解析差异）。"""
    from datetime import datetime  # 延迟导入，减少模块加载开销
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 格式化


# 训练一次，之后所有请求复用（毫秒级开销，不需要缓存到磁盘）。
CALIBRATION_MODEL, CALIBRATION_R2, GRADE_TREE, CALIBRATION_X, CALIBRATION_Y = _train_models()
