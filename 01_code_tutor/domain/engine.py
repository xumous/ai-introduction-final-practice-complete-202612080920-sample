# -*- coding: utf-8 -*-
"""domain/engine.py —— “代码导师”智能体：错误诊断 + 苏格拉底式教学。

项目的 AI 定位（对应课程要求）：
- 谓词逻辑 / 专家系统：把“异常类型 + 代码特征”编码成产生式规则，推理出根因；
- 静态分析：用 Python 标准库 ast 解析语法树，计算复杂度、函数长度、命名等指标；
- 朴素贝叶斯：对错误日志做文本分类（语法 / 运行时 / 逻辑 / 环境），辅助规则引擎；
- 逻辑回归：用代码度量预测“本次提交的失败风险”，给出 0~1 的概率；
- 知识追踪：用指数滑动平均维护每个知识点的掌握度，驱动个性化提示与练习推荐；
- 教学策略：分层提示（nudge → concept → line），并显式拒绝直接给出完整答案。

设计原则：
1. 所有分析离线完成，不调用任何外部大模型 API；
2. 每条诊断都能给出“证据”（错误行 / 代码片段 / 规则名），避免幻觉；
3. 中英双语文案全部放进数据字典，前端根据语言切换。
"""

# 标准库
import ast  # Python 抽象语法树，静态分析的核心
import re  # 正则：解析 traceback、匹配代码模式
import json  # 进度数据序列化
import random  # 练习题参数随机化
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 复用公共算法库
from core.mini_ai import naive_bayes_fit, naive_bayes_predict, logistic_regression_fit, logistic_predict_proba, \
    mean  # 贝叶斯 / 逻辑回归 / 均值
from core.ai_logic import tokenize  # 文本分词（错误日志分类用）

# 蓝图对象：create_app 会把它挂到 /api 前缀下，因此实际路径是 /api/engine/...
bp = Blueprint("code_tutor_engine", __name__)

# ---------------------------------------------------------------------------
# 一、知识点知识库（双语）：诊断、提示、练习都围绕这些 id 组织
# ---------------------------------------------------------------------------

CONCEPTS = {  # 知识点字典：id -> 元信息
    "syntax": {  # 语法错误
        "en": "Syntax & indentation",  # 英文名
        "zh": "语法与缩进",  # 中文名
        "desc_en": "Python uses indentation to define blocks; a missing colon or inconsistent spaces breaks parsing before the program runs.",
        # 英文说明
        "desc_zh": "Python 用缩进表示代码块；缺少冒号或空格不一致会在运行前就解析失败。",  # 中文说明
        "hint_en": "Check the line above the reported line: does the block opener end with ':' and is the body indented consistently?",
        # 一级提示
        "hint_zh": "先看报错行的上一行：代码块开头是否以冒号结尾？块内缩进是否一致？",  # 一级提示中文
    },
    "names": {  # 变量与作用域
        "en": "Variables & scope",  # 英文名
        "zh": "变量与作用域",  # 中文名
        "desc_en": "A name must be bound before it is read; function-local names are invisible outside the function.",
        # 英文说明
        "desc_zh": "名字必须先绑定再读取；函数内部的局部变量在函数外不可见。",  # 中文说明
        "hint_en": "Trace where the name is assigned. Is the assignment inside another branch or function?",  # 提示
        "hint_zh": "追踪这个变量在哪里赋值：赋值是否在另一个分支或函数里？",  # 提示中文
    },
    "types": {  # 类型与运算
        "en": "Types & operators",  # 英文名
        "zh": "类型与运算",  # 中文名
        "desc_en": "Python is dynamically typed but not weakly typed: '1' + 1 fails, and None has no attributes.",  # 说明
        "desc_zh": "Python 是动态类型但不是弱类型：'1' + 1 会报错，None 也没有属性。",  # 说明中文
        "hint_en": "Print the type of each operand right before the failing expression.",  # 提示
        "hint_zh": "在出错表达式之前打印每个操作数的类型，确认是否混用了 str 与 int。",  # 提示中文
    },
    "indexing": {  # 下标与切片
        "en": "Indexing & slicing",  # 英文名
        "zh": "下标与切片",  # 中文名
        "desc_en": "Valid indices are 0..len-1; an empty sequence has no valid index.",  # 说明
        "desc_zh": "合法下标是 0..len-1；空序列没有任何合法下标。",  # 说明中文
        "hint_en": "Check len(seq) and whether the loop bound should be range(len(seq)) instead of range(len(seq)+1).",
        # 提示
        "hint_zh": "检查 len(seq)，以及循环边界是否写成了 range(len(seq)+1)。",  # 提示中文
    },
    "division": {  # 除零与数值
        "en": "Division & numeric edge cases",  # 英文名
        "zh": "除法与数值边界",  # 中文名
        "desc_en": "Division by zero raises an exception; guard the denominator before dividing.",  # 说明
        "desc_zh": "除数为 0 会抛异常；做除法前必须先判断分母。",  # 说明中文
        "hint_en": "Which value can become zero? Add a guard or handle the empty case explicitly.",  # 提示
        "hint_zh": "哪个值可能变成 0？在除法前加判断，或显式处理空输入。",  # 提示中文
    },
    "loops": {  # 循环与边界
        "en": "Loops & boundaries",  # 英文名
        "zh": "循环与边界",  # 中文名
        "desc_en": "Off-by-one errors come from mixing inclusive and exclusive bounds.",  # 说明
        "desc_zh": "差一错误通常来自“包含/不包含”边界混用。",  # 说明中文
        "hint_en": "Write down the first and last iteration values on paper; does the loop stop one step early or late?",
        # 提示
        "hint_zh": "把第一次和最后一次循环的取值写下来：循环是早停一步还是多跑一步？",  # 提示中文
    },
    "functions": {  # 函数与返回值
        "en": "Functions & return values",  # 英文名
        "zh": "函数与返回值",  # 中文名
        "desc_en": "A function without an explicit return yields None; every code path must return the expected type.",
        # 说明
        "desc_zh": "没有显式 return 的函数返回 None；每条代码路径都要返回期望的类型。",  # 说明中文
        "hint_en": "Check every branch of the function: does each one return a value?",  # 提示
        "hint_zh": "检查函数的每个分支：是否都 return 了值？",  # 提示中文
    },
    "recursion": {  # 递归
        "en": "Recursion & base cases",  # 英文名
        "zh": "递归与终止条件",  # 中文名
        "desc_en": "Every recursive call must move toward a base case, otherwise the stack overflows.",  # 说明
        "desc_zh": "每次递归都必须向终止条件靠近，否则会栈溢出。",  # 说明中文
        "hint_en": "What is the base case? Does the argument strictly shrink on every call?",  # 提示
        "hint_zh": "终止条件是什么？每次递归时参数是否严格变小？",  # 提示中文
    },
    "collections": {  # 字典与集合
        "en": "Dictionaries & sets",  # 英文名
        "zh": "字典与集合",  # 中文名
        "desc_en": "Accessing a missing key raises KeyError; use .get() or check membership first.",  # 说明
        "desc_zh": "访问不存在的键会抛 KeyError；先用 .get() 或 in 判断。",  # 说明中文
        "hint_en": "Print the keys actually present before accessing the missing one.",  # 提示
        "hint_zh": "在访问之前打印字典真实包含的键，确认键名是否拼错。",  # 提示中文
    },
    "complexity": {  # 复杂度
        "en": "Time & space complexity",  # 英文名
        "zh": "时间与空间复杂度",  # 中文名
        "desc_en": "Nested loops over the same n usually mean O(n^2); a hash map can often reduce it to O(n).",  # 说明
        "desc_zh": "对同一规模 n 的嵌套循环通常是 O(n²)；用哈希表常能降到 O(n)。",  # 说明中文
        "hint_en": "Count how many times the innermost statement runs as a function of the input size.",  # 提示
        "hint_zh": "把最内层语句的执行次数写成输入规模 n 的函数，看看增长多快。",  # 提示中文
    },
    "style": {  # 代码风格
        "en": "Readability & style",  # 英文名
        "zh": "可读性与风格",  # 中文名
        "desc_en": "Short functions, meaningful names and comments reduce the cost of future changes.",  # 说明
        "desc_zh": "短函数、有意义的名字和注释能显著降低后续修改成本。",  # 说明中文
        "hint_en": "Can this function be split into two smaller ones with clear names?",  # 提示
        "hint_zh": "这个函数能否拆成两个名字清晰的小函数？",  # 提示中文
    },
    "io": {  # 输入输出
        "en": "Input, output & encoding",  # 英文名
        "zh": "输入输出与编码",  # 中文名
        "desc_en": "input() always returns str; files need an explicit encoding on Windows.",  # 说明
        "desc_zh": "input() 永远返回字符串；Windows 下读写文件要显式指定 encoding。",  # 说明中文
        "hint_en": "Convert input with int()/float() and pass encoding='utf-8' when opening files.",  # 提示
        "hint_zh": "用 int()/float() 转换输入；open() 时传入 encoding='utf-8'。",  # 提示中文
    },
}  # 知识点结束

# 异常类型 -> 知识点映射：规则引擎的第一层（谓词逻辑中的“事实匹配”）。
EXCEPTION_CONCEPTS = {  # 字典：异常名 -> 知识点 id
    "SyntaxError": "syntax",  # 语法错误
    "IndentationError": "syntax",  # 缩进错误
    "TabError": "syntax",  # Tab/空格混用
    "NameError": "names",  # 未定义变量
    "UnboundLocalError": "names",  # 局部变量未绑定
    "TypeError": "types",  # 类型错误
    "ValueError": "types",  # 值错误
    "AttributeError": "types",  # 属性错误
    "IndexError": "indexing",  # 下标越界
    "KeyError": "collections",  # 键不存在
    "ZeroDivisionError": "division",  # 除零
    "RecursionError": "recursion",  # 递归过深
    "OverflowError": "division",  # 数值溢出
    "FileNotFoundError": "io",  # 文件不存在
    "UnicodeDecodeError": "io",  # 编码错误
}  # 映射结束

# 诊断规则库：每条规则包含匹配条件与双语解释。
# 这是典型的“产生式系统”：IF 异常类型/消息/代码特征 THEN 结论 + 教学建议。
DIAGNOSIS_RULES = [  # 规则列表，按优先级从上到下匹配
    {
        "id": "missing_colon",  # 规则 id
        "when": lambda exc, msg, code, tree: exc in ("SyntaxError", "IndentationError") and (
                "expected ':'" in msg or "invalid syntax" in msg),  # 条件
        "concept": "syntax",  # 对应知识点
        "severity": "high",  # 严重度
        "en": "The block opener is missing a colon, or the body is not indented. Python parses indentation as structure, so this must be fixed before anything runs.",
        # 解释
        "zh": "代码块开头缺少冒号，或块内缩进不正确。Python 把缩进当作语法结构，必须先修复才能运行。",  # 中文解释
    },
    {
        "id": "indent_mismatch",  # 缩进混用
        "when": lambda exc, msg, code, tree: exc in ("IndentationError", "TabError") or "unexpected indent" in msg,
        # 条件
        "concept": "syntax",  # 知识点
        "severity": "high",  # 严重
        "en": "Indentation is inconsistent (tabs vs spaces, or an unexpected extra indent). Use 4 spaces per level and let the editor auto-indent.",
        # 解释
        "zh": "缩进不一致（Tab 与空格混用，或多缩进了一层）。统一用 4 个空格，并让编辑器自动缩进。",  # 中文
    },
    {
        "id": "undefined_name",  # 未定义变量
        "when": lambda exc, msg, code, tree: exc in ("NameError", "UnboundLocalError"),  # 条件
        "concept": "names",  # 知识点
        "severity": "high",  # 严重
        "en": "A name is used before it is bound. Check spelling, definition order, and whether the assignment sits inside a branch that did not run.",
        # 解释
        "zh": "变量在赋值前就被使用了。检查拼写、定义顺序，以及赋值是否位于未执行的分支中。",  # 中文
    },
    {
        "id": "type_mismatch",  # 类型不匹配
        "when": lambda exc, msg, code, tree: exc == "TypeError" and (
                "can only concatenate" in msg or "unsupported operand" in msg or "not subscriptable" in msg),  # 条件
        "concept": "types",  # 知识点
        "severity": "high",  # 严重
        "en": "Two incompatible types meet at an operator. Convert explicitly (int/str/float) instead of relying on implicit coercion.",
        # 解释
        "zh": "运算符两侧的类型不兼容。应显式转换（int/str/float），不要依赖隐式转换。",  # 中文
    },
    {
        "id": "none_attribute",  # None 属性访问
        "when": lambda exc, msg, code, tree: exc == "AttributeError" and "NoneType" in msg,  # 条件
        "concept": "functions",  # 知识点
        "severity": "high",  # 严重
        "en": "A function returned None but the caller treats it as an object. Check the return statement on every path.",
        # 解释
        "zh": "函数返回了 None，但调用方把它当成对象使用。检查每条分支是否都 return 了正确的值。",  # 中文
    },
    {
        "id": "index_bounds",  # 下标越界
        "when": lambda exc, msg, code, tree: exc == "IndexError",  # 条件
        "concept": "indexing",  # 知识点
        "severity": "high",  # 严重
        "en": "The index is outside 0..len-1. Off-by-one loops are the usual cause: range(len(x)+1) or <= in a while condition.",
        # 解释
        "zh": "下标超出 0..len-1。最常见原因是差一错误：range(len(x)+1)，或 while 条件里用了 <=。",  # 中文
    },
    {
        "id": "key_missing",  # 键不存在
        "when": lambda exc, msg, code, tree: exc == "KeyError",  # 条件
        "concept": "collections",  # 知识点
        "severity": "medium",  # 中等
        "en": "The dictionary does not contain that key at this moment. Use .get(key, default) or check 'key in d' first.",
        # 解释
        "zh": "字典当前不包含该键。改用 .get(key, default)，或先判断 'key in d'。",  # 中文
    },
    {
        "id": "div_zero",  # 除零
        "when": lambda exc, msg, code, tree: exc == "ZeroDivisionError",  # 条件
        "concept": "division",  # 知识点
        "severity": "high",  # 严重
        "en": "The denominator became zero, often because the input is empty or the counter never increased.",  # 解释
        "zh": "分母变成了 0，常见原因是输入为空，或计数器从未增加。",  # 中文
    },
    {
        "id": "infinite_recursion",  # 递归过深
        "when": lambda exc, msg, code, tree: exc == "RecursionError",  # 条件
        "concept": "recursion",  # 知识点
        "severity": "high",  # 严重
        "en": "The base case is never reached. Verify that each recursive call strictly moves toward it.",  # 解释
        "zh": "永远到不了终止条件。确认每次递归都严格向终止条件靠近。",  # 中文
    },
    {
        "id": "unused_result",  # 逻辑：计算了但没用
        "when": lambda exc, msg, code, tree: "return" in code and _looks_like_missing_return(code),  # 条件
        "concept": "functions",  # 知识点
        "severity": "medium",  # 中等
        "en": "The function computes a value but may not return it on every path, so the caller receives None.",  # 解释
        "zh": "函数计算了结果，但可能并非所有路径都 return，调用方最终拿到 None。",  # 中文
    },
    {
        "id": "loop_off_by_one",  # 逻辑：循环边界
        "when": lambda exc, msg, code, tree: _has_off_by_one(code),  # 条件
        "concept": "loops",  # 知识点
        "severity": "medium",  # 中等
        "en": "The loop bound looks inclusive where Python expects exclusive. range(n) stops at n-1; use range(n+1) only when you really mean it.",
        # 解释
        "zh": "循环边界疑似把“包含”写成了“不包含”。range(n) 到 n-1 结束，只有确实需要时才写 range(n+1)。",  # 中文
    },
    {
        "id": "deep_nesting",  # 复杂度
        "when": lambda exc, msg, code, tree: _max_loop_depth(tree) >= 2,  # 条件
        "concept": "complexity",  # 知识点
        "severity": "low",  # 提示级
        "en": "Nested loops over the same collection usually mean quadratic time. Consider a set/dict lookup to reduce it to linear.",
        # 解释
        "zh": "对同一集合的嵌套循环通常是平方复杂度。可以考虑用 set/dict 把内层查找降为 O(1)。",  # 中文
    },
    {
        "id": "bare_except",  # 风格：裸 except
        "when": lambda exc, msg, code, tree: re.search(r"except\s*:", code) is not None,  # 条件
        "concept": "style",  # 知识点
        "severity": "low",  # 提示级
        "en": "A bare 'except:' hides real bugs, including KeyboardInterrupt. Catch the specific exception you expect.",
        # 解释
        "zh": "裸 except 会吞掉真实错误（包括 KeyboardInterrupt）。只捕获你预期的具体异常。",  # 中文
    },
    {
        "id": "mutable_default",  # 风格：可变默认参数
        "when": lambda exc, msg, code, tree: re.search(r"def\s+\w+\([^)]*=\s*(\[\]|\{\})", code) is not None,  # 条件
        "concept": "functions",  # 知识点
        "severity": "medium",  # 中等
        "en": "Mutable default arguments are shared across calls. Use None as the default and create the list/dict inside.",
        # 解释
        "zh": "可变默认参数会在多次调用间共享。应默认 None，并在函数内部创建 list/dict。",  # 中文
    },
    {
        "id": "compare_none",  # 风格：== None
        "when": lambda exc, msg, code, tree: re.search(r"==\s*None|!=\s*None", code) is not None,  # 条件
        "concept": "style",  # 知识点
        "severity": "low",  # 提示级
        "en": "Use 'is None' / 'is not None' for identity checks; '==' can be overridden by custom __eq__.",  # 解释
        "zh": "判断 None 应使用 'is None' / 'is not None'；'==' 可能被自定义 __eq__ 改写。",  # 中文
    },
]  # 规则列表结束


def _max_loop_depth(tree):  # 计算最大循环嵌套深度
    """递归遍历 AST，返回 for/while 的最大嵌套层数。"""
    if tree is None:  # 非 Python 或解析失败
        return 0  # 无法计算
    best = 0  # 最大深度
    for node in ast.walk(tree):  # 遍历所有节点
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):  # 是循环
            depth = 1  # 当前层数
            parent = getattr(node, "_parent", None)  # 父节点（需要手动标注）
            while parent is not None:  # 向上追溯
                if isinstance(parent, (ast.For, ast.While, ast.AsyncFor)):  # 父级也是循环
                    depth += 1  # 层数加一
                parent = getattr(parent, "_parent", None)  # 继续向上
            best = max(best, depth)  # 更新最大值
    return best  # 返回


def _annotate_parents(tree):  # 给 AST 节点标注父节点
    """ast 默认没有 parent 指针，这里补上，便于计算嵌套深度。"""
    if tree is None:  # 无树
        return  # 直接返回
    for parent in ast.walk(tree):  # 遍历所有父节点
        for child in ast.iter_child_nodes(parent):  # 遍历子节点
            child._parent = parent  # 标注父指针


def _has_off_by_one(code):  # 检测常见差一错误
    """用正则识别 range(len(x)+1) 与 <= len(x) 这类可疑写法。"""
    patterns = [  # 可疑模式列表
        r"range\s*\(\s*len\s*\([^)]*\)\s*\+\s*1\s*\)",  # range(len(x)+1)
        r"<=\s*len\s*\(",  # <= len(
        r"range\s*\(\s*1\s*,\s*len\s*\(",  # range(1, len(
    ]  # 列表结束
    return any(re.search(p, code) for p in patterns)  # 任一命中即返回 True


def _looks_like_missing_return(code):  # 粗略判断“可能漏 return”
    """函数体里有赋值但没有 return，或 return 只出现在部分分支。"""
    has_def = re.search(r"def\s+\w+\s*\(", code) is not None  # 是否有函数定义
    has_return = re.search(r"^\s*return\b", code, re.M) is not None  # 是否有 return
    return has_def and not has_return  # 有函数但完全没 return


# ---------------------------------------------------------------------------
# 二、错误日志解析
# ---------------------------------------------------------------------------

def parse_traceback(log):  # 解析 Python traceback
    """返回 {"type","message","line","frames"}；无法识别时 type 为 Unknown。"""
    text = (log or "").strip()  # 去首尾空白
    result = {"type": "Unknown", "message": "", "line": None, "frames": []}  # 默认结构
    if not text:  # 空日志
        return result  # 返回默认
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]  # 去掉空行
    # traceback 最后一行的形式：ValueError: invalid literal for int() ...
    for ln in reversed(lines[-6:]):  # 通常异常在最后几行
        match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_.]*Error|[A-Za-z_][A-Za-z0-9_.]*Exception|KeyboardInterrupt|SystemExit):\s*(.*)$",
            ln.strip())  # 匹配异常行
        if match:  # 命中
            result["type"] = match.group(1).split(".")[-1]  # 只保留类名
            result["message"] = match.group(2).strip()  # 异常消息
            break  # 找到即停
    # 提取 "File \"x.py\", line N" 中最后一个行号
    frame_pattern = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+)(?:,\s+in\s+(\S+))?')  # 帧正则
    for match in frame_pattern.finditer(text):  # 找出所有帧
        result["frames"].append({  # 记录帧
            "file": match.group(1),  # 文件名
            "line": int(match.group(2)),  # 行号
            "function": match.group(3) or "<module>",  # 函数名
        })  # 结束
    if result["frames"]:  # 有帧
        result["line"] = result["frames"][-1]["line"]  # 最后一个帧即出错位置
    if result["type"] == "Unknown":  # 没匹配到异常行
        # 兼容 PTA / LeetCode 风格： “Line 5: SyntaxError ...”
        match = re.search(r"line\s+(\d+)[^\n]*?([A-Za-z]+Error)", text, re.I)  # 宽松匹配
        if match:  # 命中
            result["line"] = int(match.group(1))  # 行号
            result["type"] = match.group(2)  # 异常类型
    return result  # 返回解析结果


# ---------------------------------------------------------------------------
# 三、静态分析：AST 指标 + 回退正则
# ---------------------------------------------------------------------------

def analyze_ast(code):  # Python 静态分析
    """返回 {"ok","error","metrics","functions","names"}；语法错误时 ok=False。"""
    result = {  # 结果骨架
        "ok": True,  # 是否解析成功
        "error": None,  # 语法错误信息
        "metrics": {  # 度量指标
            "lines": 0,  # 总行数
            "code_lines": 0,  # 有效代码行
            "comment_lines": 0,  # 注释行
            "blank_lines": 0,  # 空行
            "max_line_length": 0,  # 最长行
            "functions": 0,  # 函数数量
            "max_function_length": 0,  # 最长函数行数
            "branches": 0,  # 分支数量
            "loop_depth": 0,  # 循环嵌套
            "complexity": 1,  # 近似圈复杂度
            "comment_ratio": 0.0,  # 注释比例
        },
        "functions": [],  # 函数明细
        "names": [],  # 变量名列表
    }  # 骨架结束
    lines = code.splitlines()  # 按行切分
    result["metrics"]["lines"] = len(lines)  # 总行数
    for ln in lines:  # 逐行统计
        s = ln.strip()  # 去空白
        if not s:  # 空行
            result["metrics"]["blank_lines"] += 1  # 空行计数
        elif s.startswith("#"):  # 注释行
            result["metrics"]["comment_lines"] += 1  # 注释计数
        else:  # 代码行
            result["metrics"]["code_lines"] += 1  # 代码计数
        result["metrics"]["max_line_length"] = max(result["metrics"]["max_line_length"], len(ln))  # 最长行
    effective = result["metrics"]["code_lines"] or 1  # 有效行（防除零）
    result["metrics"]["comment_ratio"] = round(result["metrics"]["comment_lines"] / float(effective), 3)  # 注释比例
    try:  # 尝试解析
        tree = ast.parse(code)  # 构建语法树
    except SyntaxError as exc:  # 语法错误
        result["ok"] = False  # 标记失败
        result["error"] = {"message": exc.msg, "line": exc.lineno, "offset": exc.offset}  # 记录位置
        return result  # 提前返回（指标仍然可用）
    _annotate_parents(tree)  # 标注父指针
    complexity = 1  # 圈复杂度从 1 开始
    for node in ast.walk(tree):  # 遍历节点
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):  # 函数定义
            result["metrics"]["functions"] += 1  # 计数
            start = getattr(node, "lineno", 0)  # 起始行
            end = getattr(node, "end_lineno", start)  # 结束行
            length = max(0, end - start + 1)  # 行数
            result["functions"].append({  # 记录明细
                "name": node.name,  # 函数名
                "line": start,  # 起始行
                "length": length,  # 长度
                "args": len(node.args.args),  # 参数个数
                "has_docstring": ast.get_docstring(node) is not None,  # 是否有文档字符串
            })  # 结束
            result["metrics"]["max_function_length"] = max(result["metrics"]["max_function_length"], length)  # 最长函数
        if isinstance(node, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp)):  # 分支节点
            complexity += 1  # 复杂度加一
        if isinstance(node, ast.BoolOp):  # and / or 也算分支
            complexity += len(node.values) - 1  # 每个额外操作数加一
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):  # 循环
            result["metrics"]["branches"] += 1  # 分支计数
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):  # 变量赋值
            result["names"].append(node.id)  # 记录名字
    result["metrics"]["complexity"] = complexity  # 写入复杂度
    result["metrics"]["loop_depth"] = _max_loop_depth(tree)  # 写入循环嵌套
    result["names"] = sorted(set(result["names"]))  # 去重排序
    result["tree"] = tree  # 保留语法树，供规则引擎判断嵌套深度
    return result  # 返回


def style_score(metrics):  # 风格评分 0~100
    """基于注释比例、行长、函数长度、复杂度给出可解释的分数。"""
    score = 100.0  # 从满分开始扣
    if metrics.get("comment_ratio", 0) < 0.08:  # 注释太少
        score -= 12  # 扣 12
    if metrics.get("max_line_length", 0) > 100:  # 行太长
        score -= 10  # 扣 10
    if metrics.get("max_function_length", 0) > 40:  # 函数太长
        score -= 12  # 扣 12
    if metrics.get("loop_depth", 0) >= 3:  # 三层以上循环
        score -= 10  # 扣 10
    if metrics.get("complexity", 0) > 15:  # 复杂度过高
        score -= 10  # 扣 10
    return max(0, int(round(score)))  # 转成整数


def risk_model():  # 构建“失败风险”逻辑回归模型（离线小样本）
    """用教学经验构造的小样本训练，输出模型供预测；无需外部数据。"""
    # 特征：[代码行数/100, 复杂度/10, 注释比例, 最大函数长度/50, 是否有裸 except]
    x_rows = [  # 合成训练样本
        [0.2, 0.2, 0.30, 0.2, 0], [0.4, 0.3, 0.20, 0.3, 0],  # 低风险
        [0.9, 0.8, 0.03, 0.9, 1], [1.2, 1.1, 0.00, 1.2, 1],  # 高风险
        [0.5, 0.6, 0.05, 0.7, 0], [0.8, 0.4, 0.10, 0.5, 1],  # 中风险
        [0.3, 0.5, 0.15, 0.4, 0], [1.0, 1.3, 0.02, 1.4, 1],  # 中高
    ]  # 样本结束
    y = [0, 0, 1, 1, 0, 1, 0, 1]  # 标签：0 低风险 / 1 高风险
    return logistic_regression_fit(x_rows, y, lr=0.2, epochs=600)  # 训练并返回


RISK = risk_model()  # 模块加载时训练一次（毫秒级）

# 错误日志分类：朴素贝叶斯小语料（语法 / 运行时 / 逻辑 / 环境）。
LOG_TRAINING = [  # (日志文本, 类别)
    ("SyntaxError expected ':' invalid syntax", "syntax"),  # 语法
    ("IndentationError unexpected indent", "syntax"),  # 语法
    ("TabError inconsistent use of tabs", "syntax"),  # 语法
    ("NameError name is not defined", "runtime"),  # 运行时
    ("TypeError unsupported operand type", "runtime"),  # 运行时
    ("IndexError list index out of range", "runtime"),  # 运行时
    ("KeyError missing key in dictionary", "runtime"),  # 运行时
    ("ZeroDivisionError division by zero", "runtime"),  # 运行时
    ("RecursionError maximum recursion depth exceeded", "runtime"),  # 运行时
    ("wrong answer expected 5 got 3", "logic"),  # 逻辑
    ("output mismatch case 2 failed", "logic"),  # 逻辑
    ("time limit exceeded", "logic"),  # 逻辑
    ("No module named requests", "env"),  # 环境
    ("pip install failed permission denied", "env"),  # 环境
    ("cannot find file data.txt", "env"),  # 环境
]  # 语料结束

NB_MODEL = naive_bayes_fit([tokenize(text) for text, _ in LOG_TRAINING], [lab for _, lab in LOG_TRAINING])  # 训练分类器


def classify_log(log):  # 日志分类
    """返回 (类别, 各类对数得分)。"""
    label, scores = naive_bayes_predict(NB_MODEL, tokenize(log or ""))  # 贝叶斯预测
    return label or "unknown", scores  # 返回


# ---------------------------------------------------------------------------
# 四、主分析函数
# ---------------------------------------------------------------------------

def analyze_submission(code, log, language="python"):  # 综合分析入口
    """返回完整诊断报告（双语字段成对出现）。"""
    code = code or ""  # 容错
    log = log or ""  # 容错
    exc = parse_traceback(log)  # 解析异常
    static = analyze_ast(code) if language.lower() == "python" else {  # 非 Python 时退化为正则指标
        "ok": True, "error": None,
        "metrics": {
            "lines": len(code.splitlines()), "code_lines": len([l for l in code.splitlines() if l.strip()]),
            "comment_lines": 0, "blank_lines": 0, "max_line_length": max([len(l) for l in code.splitlines()] or [0]),
            "functions": len(re.findall(r"function\s+\w+|def\s+\w+", code)), "max_function_length": 0,
            "branches": len(re.findall(r"\b(if|for|while)\b", code)), "loop_depth": 0,
            "complexity": 1 + len(re.findall(r"\b(if|for|while|case|catch)\b", code)), "comment_ratio": 0.0,
        },
        "functions": [], "names": [],
    }  # 退化结构结束
    metrics = static["metrics"]  # 取出指标
    concept_id = EXCEPTION_CONCEPTS.get(exc["type"])  # 异常映射到知识点
    # 规则匹配：把异常类型、消息、代码、语法树一起交给每条规则
    diagnoses = []  # 诊断列表
    for rule in DIAGNOSIS_RULES:  # 遍历规则
        try:  # 规则函数可能抛异常
            if rule["when"](exc["type"], exc["message"], code, static.get("tree")):  # 条件成立（把语法树传给需要结构判断的规则）
                diagnoses.append({  # 记录诊断
                    "id": rule["id"],  # 规则 id
                    "concept": rule["concept"],  # 知识点
                    "severity": rule["severity"],  # 严重度
                    "title_en": CONCEPTS[rule["concept"]]["en"],  # 英文标题
                    "title_zh": CONCEPTS[rule["concept"]]["zh"],  # 中文标题
                    "detail_en": rule["en"],  # 英文解释
                    "detail_zh": rule["zh"],  # 中文解释
                })  # 结束
        except Exception:  # 忽略单条规则错误
            continue  # 继续下一条
    if not diagnoses and exc["type"] != "Unknown":  # 有异常但规则都没命中
        cid = concept_id or "types"  # 用异常映射兜底
        diagnoses.append({  # 生成通用诊断
            "id": "generic_" + exc["type"].lower(),  # 通用 id
            "concept": cid,  # 知识点
            "severity": "medium",  # 中等
            "title_en": CONCEPTS[cid]["en"],  # 标题
            "title_zh": CONCEPTS[cid]["zh"],  # 标题中文
            "detail_en": "The interpreter raised %s. Read the message literally and check the values involved on line %s." % (
                exc["type"], exc["line"]),  # 解释
            "detail_zh": "解释器抛出了 %s。逐字阅读错误消息，并检查第 %s 行涉及的变量取值。" % (exc["type"], exc["line"]),
            # 中文
        })  # 结束
    if not diagnoses and not static["ok"]:  # 语法错误兜底
        diagnoses.append({  # 语法诊断
            "id": "syntax_generic", "concept": "syntax", "severity": "high",  # 基本字段
            "title_en": CONCEPTS["syntax"]["en"], "title_zh": CONCEPTS["syntax"]["zh"],  # 标题
            "detail_en": static["error"]["message"] if static["error"] else "The file cannot be parsed.",  # 解释
            "detail_zh": ("无法解析文件：" + static["error"]["message"]) if static["error"] else "文件无法解析。",  # 中文
        })  # 结束
    if not diagnoses and not code.strip():  # 空代码
        diagnoses.append({  # 提示
            "id": "empty", "concept": "syntax", "severity": "low",  # 字段
            "title_en": "Nothing to analyze yet", "title_zh": "还没有可分析的代码",  # 标题
            "detail_en": "Paste your code and the error log, then run the analysis again.",  # 解释
            "detail_zh": "粘贴代码和错误日志后再次分析。",  # 中文
        })  # 结束
    hints = build_hints(diagnoses, exc, concept_id, code)  # 生成分层提示
    tests = suggest_tests(code, exc, diagnoses)  # 生成测试建议
    category, _ = classify_log(log)  # 日志分类
    features = [  # 风险模型特征
        metrics["lines"] / 100.0,  # 行数
        metrics["complexity"] / 10.0,  # 复杂度
        metrics["comment_ratio"],  # 注释比例
        metrics["max_function_length"] / 50.0,  # 最长函数
        1.0 if re.search(r"except\s*:", code) else 0.0,  # 裸 except
    ]  # 特征结束
    risk = round(logistic_predict_proba(RISK, features), 4)  # 失败风险
    score = style_score(metrics)  # 风格分
    score = max(0, min(100, score - (25 if exc["type"] != "Unknown" else 0)))  # 有异常时扣 25
    return {  # 组装返回
        "exception": exc,  # 异常解析
        "category": category,  # 日志分类
        "diagnoses": diagnoses[:6],  # 最多 6 条诊断
        "hints": hints,  # 分层提示
        "tests": tests,  # 测试建议
        "metrics": metrics,  # 度量
        "functions": static["functions"],  # 函数明细
        "names": static["names"][:24],  # 变量名
        "score": score,  # 综合分
        "risk": risk,  # 风险概率
        "concept": concept_id,  # 主知识点
        "summary_en": summary_text(exc, diagnoses, metrics, category),  # 英文摘要
        "summary_zh": summary_text_zh(exc, diagnoses, metrics, category),  # 中文摘要
    }  # 返回结束


def summary_text(exc, diagnoses, metrics, category):  # 英文摘要
    """按“现象 → 定位 → 方向”的顺序写一句总结。"""
    if exc["type"] == "Unknown":  # 没有异常
        if not diagnoses:  # 也没有规则命中
            return "No error detected. %d lines, complexity %d. Focus on edge cases and add tests." % (
                metrics["lines"], metrics["complexity"])  # 正常
        return "No exception text, but %d code-level issue(s) found. %s" % (
            len(diagnoses), diagnoses[0]["detail_en"])  # 代码问题
    return "%s on line %s (%s). %s" % (
        exc["type"], exc["line"] or "?", category, diagnoses[0]["detail_en"] if diagnoses else exc["message"])  # 异常摘要


def summary_text_zh(exc, diagnoses, metrics, category):  # 中文摘要
    """与英文摘要一一对应。"""
    if exc["type"] == "Unknown":  # 无异常
        if not diagnoses:  # 无问题
            return "未发现错误。共 %d 行，复杂度 %d。请重点检查边界情况并补充测试。" % (
                metrics["lines"], metrics["complexity"])  # 正常
        return "日志中没有异常，但发现 %d 个代码问题。%s" % (len(diagnoses), diagnoses[0]["detail_zh"])  # 代码问题
    return "第 %s 行出现 %s（%s）。%s" % (
        exc["line"] or "?", exc["type"], category, diagnoses[0]["detail_zh"] if diagnoses else exc["message"])  # 异常摘要


def build_hints(diagnoses, exc, concept_id, code):  # 构建三层提示
    """第一层只引导观察，第二层讲概念，第三层指向具体行。"""
    cid = concept_id or (diagnoses[0]["concept"] if diagnoses else "style")  # 确定知识点
    concept = CONCEPTS.get(cid, CONCEPTS["style"])  # 取知识点
    line = exc.get("line")  # 出错行
    code_line = ""  # 出错行内容
    if line and 0 < line <= len(code.splitlines()):  # 行号合法
        code_line = code.splitlines()[line - 1].strip()  # 取出该行
    return [  # 返回三层提示
        {
            "level": 1,  # 层级
            "en": concept["hint_en"],  # 英文
            "zh": concept["hint_zh"],  # 中文
        },
        {
            "level": 2,  # 第二层
            "en": concept["desc_en"],  # 概念说明
            "zh": concept["desc_zh"],  # 概念说明中文
        },
        {
            "level": 3,  # 第三层
            "en": ("Look at line %s: `%s`. Explain to yourself what each name holds at that moment." % (line,
                                                                                                        code_line)) if code_line else "Add a print() right before the failing statement and print every variable involved.",
            # 英文
            "zh": ("看第 %s 行：`%s`。试着说出此刻每个变量里装的是什么。" % (
                line, code_line)) if code_line else "在出错语句之前加一行 print()，打印所有相关变量。",  # 中文
        },
    ]  # 返回


def suggest_tests(code, exc, diagnoses):  # 生成测试建议
    """根据异常类型与代码结构给出 2~4 条具体测试用例。"""
    base = [  # 基础用例
        {"en": "Empty input", "zh": "空输入"},  # 空输入
        {"en": "Single element", "zh": "只有一个元素"},  # 单元素
        {"en": "All identical values", "zh": "所有值相同"},  # 相同值
    ]  # 结束
    extra = {  # 按知识点追加
        "indexing": [{"en": "Index 0 and len-1", "zh": "下标 0 与 len-1"},
                     {"en": "One past the end (expect error)", "zh": "越界一位（应报错）"}],  # 下标
        "division": [{"en": "Denominator = 0", "zh": "分母为 0"}, {"en": "Negative denominator", "zh": "分母为负"}],
        # 除法
        "loops": [{"en": "n = 0 and n = 1", "zh": "n = 0 与 n = 1"},
                  {"en": "Large n for performance", "zh": "较大 n 的性能"}],  # 循环
        "recursion": [{"en": "Base case input", "zh": "终止条件输入"}, {"en": "Deep recursion", "zh": "较深递归"}],
        # 递归
        "types": [{"en": "str vs int operands", "zh": "str 与 int 混用"}, {"en": "None input", "zh": "None 输入"}],
        # 类型
        "collections": [{"en": "Missing key", "zh": "不存在的键"}, {"en": "Empty dict", "zh": "空字典"}],  # 集合
    }  # 结束
    cid = diagnoses[0]["concept"] if diagnoses else "style"  # 主知识点
    return (extra.get(cid, []) + base)[:4]  # 合并并截断


# ---------------------------------------------------------------------------
# 五、教学对话（拒绝直接给答案）
# ---------------------------------------------------------------------------

def detect_intent(message):  # 识别学生意图
    """用关键词规则把问题分成 6 类，用于选择回答模板。"""
    text = (message or "").lower()  # 小写
    if re.search(r"\b(answer|solution|完整代码|答案|直接给)\b", text):  # 直接要答案
        return "answer"
    if re.search(r"\b(why|为什么|原因)\b", text):  # 问原因
        return "why"
    if re.search(r"\b(hint|提示|help|不会)\b", text):  # 要提示
        return "hint"
    if re.search(r"\b(example|例子|举例)\b", text):  # 要例子
        return "example"
    if re.search(r"\b(explain|解释|什么意思)\b", text):  # 要解释
        return "explain"
    if re.search(r"\b(hello|hi|你好|在吗)\b", text):  # 打招呼
        return "greeting"
    return "general"  # 其它


def tutor_reply(message, code, log, history, lang):  # 生成教学回复
    """返回 {"reply","followups","blocked","concept"}；永远不输出完整解答。"""
    intent = detect_intent(message)  # 识别意图
    report = analyze_submission(code, log)  # 现场重新分析，保证上下文最新
    cid = report["concept"] or (report["diagnoses"][0]["concept"] if report["diagnoses"] else "style")  # 知识点
    concept = CONCEPTS.get(cid, CONCEPTS["style"])  # 取知识点
    exc = report["exception"]  # 异常
    d0 = report["diagnoses"][0] if report["diagnoses"] else None  # 首要诊断
    blocked = intent == "answer"  # 要答案则拒绝
    if blocked:  # 拒绝模板
        reply_en = ("I won't hand you the full solution - that would skip the learning. "
                    "Let's narrow it down: on line %s, what do you expect each variable to hold right before it fails? "
                    "Tell me your guess and I'll confirm or correct it.") % (exc["line"] or "?")  # 英文
        reply_zh = ("我不会直接给出完整答案，那样会跳过学习过程。我们先缩小范围：第 %s 行执行前，"
                    "你认为每个变量的值应该是什么？说出你的猜测，我来确认或纠正。") % (exc["line"] or "?")  # 中文
        followups = ["Ask for a hint", "Explain the concept", "Show a similar example"]  # 后续建议
    elif intent == "greeting":  # 打招呼
        reply_en = "Hi! Paste your code and the error log, then ask me anything. I will guide you with questions instead of dumping an answer."  # 英文
        reply_zh = "你好！把代码和错误日志贴进来，然后随便问。我会用提问引导你，而不是直接倒出答案。"  # 中文
        followups = ["Analyze my code", "What is a SyntaxError?", "Give me a hint"]  # 建议
    elif intent == "example":  # 要例子
        reply_en = ("Here is a minimal pattern, not your answer: `total = 0` then `for x in items: total += x`. "
                    "Compare it with your loop: does your accumulator start at the right value and update inside the loop?")  # 英文
        reply_zh = ("给你一个最小模式，不是你的答案：`total = 0`，然后 `for x in items: total += x`。"
                    "把它和你的循环对比：累加器初值对吗？更新语句在循环体内吗？")  # 中文
        followups = ["Why is my loop different?", "Show the concept", "Give me a hint"]  # 建议
    elif intent == "why":  # 问原因
        reply_en = "%s The interpreter stops at the first invalid operation, so the reported line is where the symptom appears - the cause is often one line earlier." % (
            d0["detail_en"] if d0 else concept["desc_en"])  # 英文
        reply_zh = "%s 解释器会在第一个非法操作处停下，所以报错行只是“症状出现的地方”，根因常常在上一行。" % (
            d0["detail_zh"] if d0 else concept["desc_zh"])  # 中文
        followups = ["How do I verify that?", "Give me a hint", "Explain the concept"]  # 建议
    elif intent == "explain":  # 要解释
        reply_en = "%s (%s)\n\nKey idea: %s" % (concept["en"], cid, concept["desc_en"])  # 英文
        reply_zh = "%s（%s）\n\n核心思想：%s" % (concept["zh"], cid, concept["desc_zh"])  # 中文
        followups = ["Give me a hint", "Show a similar example", "Test my understanding"]  # 建议
    else:  # 提示 / 一般
        hint = report["hints"][0]  # 第一层提示
        reply_en = "%s\n\nCurrent signal: %s" % (hint["en"], report["summary_en"])  # 英文
        reply_zh = "%s\n\n当前信号：%s" % (hint["zh"], report["summary_zh"])  # 中文
        followups = ["I tried, still stuck", "Explain the concept", "Show a similar example"]  # 建议
    return {  # 返回
        "reply": reply_zh if lang == "zh" else reply_en,  # 按语言选择
        "reply_en": reply_en,  # 英文原文（前端可切换）
        "reply_zh": reply_zh,  # 中文原文
        "followups": followups,  # 后续问题
        "blocked": blocked,  # 是否触发“拒绝给答案”
        "concept": cid,  # 知识点
        "intent": intent,  # 意图
    }  # 结束


# ---------------------------------------------------------------------------
# 六、练习生成与知识追踪
# ---------------------------------------------------------------------------

EXERCISE_BANK = {  # 每个知识点的题目模板
    "syntax": [
        {"type": "mcq", "en": "Which line correctly starts an if block?", "zh": "哪一行正确开始一个 if 代码块？",
         "options": ["if x > 0", "if x > 0:", "if (x > 0)", "IF x > 0 then"], "answer": 1,
         "explain_en": "Python requires a colon and lowercase if.", "explain_zh": "Python 需要小写 if 并以冒号结尾。"},
        {"type": "fill", "en": "for i in range(3)___", "zh": "for i in range(3)___", "answer": ":",
         "explain_en": "Every compound statement header ends with a colon.",
         "explain_zh": "所有复合语句头部都以冒号结尾。"},
    ],
    "names": [
        {"type": "mcq", "en": "What happens when you read a variable before assigning it?",
         "zh": "在赋值前读取变量会发生什么？",
         "options": ["It returns None", "It returns 0", "NameError", "It creates the variable"], "answer": 2,
         "explain_en": "Python has no implicit declaration; reading an unbound name raises NameError.",
         "explain_zh": "Python 没有隐式声明，读取未绑定名字会抛 NameError。"},
    ],
    "types": [
        {"type": "mcq", "en": "What is '3' + 4?", "zh": "'3' + 4 的结果是什么？",
         "options": ["7", "'34'", "TypeError", "None"], "answer": 2,
         "explain_en": "str + int is invalid; convert one side explicitly.",
         "explain_zh": "str + int 非法，需要显式转换其中一侧。"},
    ],
    "indexing": [
        {"type": "mcq", "en": "For a list of length 5, which index is invalid?", "zh": "长度为 5 的列表，哪个下标非法？",
         "options": ["0", "4", "5", "-1"], "answer": 2,
         "explain_en": "Valid indices are 0..4; -1 is the last element.",
         "explain_zh": "合法下标是 0..4；-1 表示最后一个元素。"},
    ],
    "division": [
        {"type": "mcq", "en": "How do you safely compute a / b?", "zh": "怎样安全地计算 a / b？",
         "options": ["a / b", "a // b", "if b != 0: a / b", "int(a / b)"], "answer": 2,
         "explain_en": "Guard the denominator before dividing.", "explain_zh": "除法前先判断分母不为 0。"},
    ],
    "loops": [
        {"type": "mcq", "en": "How many times does range(3) iterate?", "zh": "range(3) 迭代几次？",
         "options": ["2", "3", "4", "Infinite"], "answer": 1,
         "explain_en": "range(n) yields 0..n-1, exactly n values.", "explain_zh": "range(n) 产生 0..n-1，共 n 个值。"},
    ],
    "functions": [
        {"type": "mcq", "en": "What does a function without return give back?", "zh": "没有 return 的函数返回什么？",
         "options": ["0", "None", "''", "Raises"], "answer": 1,
         "explain_en": "Python implicitly returns None.", "explain_zh": "Python 会隐式返回 None。"},
    ],
    "recursion": [
        {"type": "mcq", "en": "What must every recursive function have?", "zh": "每个递归函数必须具备什么？",
         "options": ["A loop", "A base case", "A global variable", "A print"], "answer": 1,
         "explain_en": "Without a base case the recursion never stops.",
         "explain_zh": "没有终止条件，递归永远不会停止。"},
    ],
    "collections": [
        {"type": "mcq", "en": "Which call avoids KeyError?", "zh": "哪个调用可以避免 KeyError？",
         "options": ["d['k']", "d.get('k')", "d.k", "d('k')"], "answer": 1,
         "explain_en": ".get returns None (or a default) for missing keys.",
         "explain_zh": ".get 在键缺失时返回 None 或默认值。"},
    ],
    "complexity": [
        {"type": "mcq", "en": "Two nested loops over n items are usually:", "zh": "对 n 个元素的两层嵌套循环通常是：",
         "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"], "answer": 3,
         "explain_en": "The inner loop runs n times for each of n outer iterations.",
         "explain_zh": "外层 n 次，每次内层也跑 n 次。"},
    ],
    "style": [
        {"type": "mcq", "en": "Which is the most readable function name?", "zh": "哪个函数名最易读？",
         "options": ["f", "calc", "calculate_average", "CA"], "answer": 2,
         "explain_en": "Descriptive snake_case names explain intent.", "explain_zh": "描述性的蛇形命名能表达意图。"},
    ],
    "io": [
        {"type": "mcq", "en": "What type does input() return?", "zh": "input() 返回什么类型？",
         "options": ["int", "float", "str", "bytes"], "answer": 2,
         "explain_en": "input always returns a string; convert it yourself.",
         "explain_zh": "input 永远返回字符串，需要自行转换。"},
    ],
}  # 题库结束


def generate_exercises(concept, difficulty="mixed", count=3):  # 生成练习题
    """返回题目列表；difficulty 影响题目顺序与附加编程题。"""
    pool = list(EXERCISE_BANK.get(concept if concept in EXERCISE_BANK else "syntax", []))  # 取题库
    rnd = random.Random(len(pool) + len(concept or ""))  # 固定种子，保证同参数可复现
    if not pool:  # 空题库兜底
        pool = list(EXERCISE_BANK["syntax"])  # 用语法题兜底
    picked = pool[:count]  # 取前 count 题
    if difficulty == "hard":  # 困难模式追加编程题
        picked.append({  # 编程题模板
            "type": "coding",  # 类型
            "en": "Write a function `solve(items)` for the concept '%s'. Handle empty input and explain your edge cases." % CONCEPTS.get(
                concept, {}).get("en", concept),  # 英文
            "zh": "围绕知识点“%s”编写函数 `solve(items)`，处理空输入，并说明你的边界情况。" % CONCEPTS.get(concept,
                                                                                                        {}).get("zh",
                                                                                                                concept),
            # 中文
            "answer": "",  # 无标准答案
            "explain_en": "The tutor will review your reasoning, not just the output.",  # 说明
            "explain_zh": "导师会检查你的思路，而不只是输出。",  # 说明中文
        })  # 结束
    return picked[:count + (1 if difficulty == "hard" else 0)]  # 返回


def mastery_update(current, correct, weight=0.25):  # 知识追踪（EMA）
    """正确则向 1 靠近，错误则向 0 靠近；保留两位小数。"""
    target = 1.0 if correct else 0.0  # 目标值
    return round(current + weight * (target - current), 3)  # 指数滑动平均


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    """从 Flask app 扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 从请求中解析当前用户（可为 None）
    """允许游客体验分析，但进度与历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读取头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _progress_key(user):  # 进度存储键
    """每个用户独立的进度；游客用 guest。"""
    return "tutor_progress:%s" % (user["id"] if user else "guest")  # 返回键名


def _load_progress(user):  # 读取进度
    """返回 {concept_id: mastery}，默认 0.3。"""
    raw = _store().get_kv(_progress_key(user), {})  # 从 kv 表读取
    data = {}  # 结果
    for cid in CONCEPTS:  # 遍历全部知识点
        data[cid] = float(raw.get(cid, 0.3)) if isinstance(raw, dict) else 0.3  # 默认 0.3
    return data  # 返回


def _save_progress(user, data):  # 保存进度
    """写入 kv 表。"""
    _store().set_kv(_progress_key(user), data)  # upsert
    return data  # 返回


@bp.get("/engine/concepts")  # 知识点列表
def concepts():  # 视图
    """返回知识点、掌握度与推荐顺序。"""
    user = _current_user()  # 当前用户
    progress = _load_progress(user)  # 进度
    items = []  # 结果
    for cid, meta in CONCEPTS.items():  # 遍历
        items.append({  # 组装
            "id": cid,  # id
            "en": meta["en"], "zh": meta["zh"],  # 名称
            "desc_en": meta["desc_en"], "desc_zh": meta["desc_zh"],  # 说明
            "mastery": progress[cid],  # 掌握度
        })  # 结束
    items.sort(key=lambda it: it["mastery"])  # 弱的排前面，方便推荐
    return jsonify({"ok": True, "data": {"concepts": items, "progress": progress}})  # 返回


@bp.post("/engine/analyze")  # 提交分析
def analyze():  # 视图
    """接收代码与日志，返回诊断报告，并为登录用户保存历史。"""
    data = request.get_json(silent=True) or {}  # 解析
    code = data.get("code") or ""  # 代码
    log = data.get("error_log") or ""  # 日志
    language = data.get("language") or "python"  # 语言
    if len(code) > 60000 or len(log) > 20000:  # 体积限制
        return jsonify({"ok": False, "error": "input too large"}), 413  # 拒绝
    report = analyze_submission(code, log, language)  # 分析
    user = _current_user()  # 当前用户
    progress = _load_progress(user)  # 进度
    cid = report["concept"]  # 主知识点
    if cid:  # 有知识点
        progress[cid] = round(min(1.0, progress[cid] + 0.04), 3)  # 看过诊断，掌握度略增
        _save_progress(user, progress)  # 保存
    if user:  # 登录用户
        _store().add_record(user["id"], "code_analysis", {  # 保存历史
            "code": code[:4000],  # 只存前 4000 字符
            "log": log[:2000],  # 日志截断
            "summary_en": report["summary_en"],  # 摘要
            "summary_zh": report["summary_zh"],  # 中文摘要
            "score": report["score"],  # 分数
            "concept": cid,  # 知识点
            "exception": report["exception"],  # 异常
        })  # 结束
        _store().log(user["username"], "code_analyze", {"concept": cid, "score": report["score"]})  # 审计
    return jsonify({"ok": True, "data": report})  # 返回


@bp.post("/engine/chat")  # 教学对话
def chat():  # 视图
    """接收学生消息与上下文，返回苏格拉底式回复。"""
    data = request.get_json(silent=True) or {}  # 解析
    message = (data.get("message") or "").strip()  # 消息
    if not message:  # 空消息
        return jsonify({"ok": False, "error": "message required"}), 400  # 400
    code = data.get("code") or ""  # 上下文代码
    log = data.get("error_log") or ""  # 上下文日志
    lang = data.get("lang") or "en"  # 语言
    history = data.get("history") or []  # 历史（本轮仅透传，不参与规则）
    reply = tutor_reply(message, code, log, history, lang)  # 生成回复
    user = _current_user()  # 当前用户
    if user:  # 登录用户记录审计
        _store().log(user["username"], "tutor_chat", {"intent": reply["intent"], "blocked": reply["blocked"]})  # 审计
    return jsonify({"ok": True, "data": reply})  # 返回


@bp.get("/engine/exercises")  # 获取练习
def exercises():  # 视图
    """根据知识点与难度生成题目。"""
    concept = request.args.get("concept") or "syntax"  # 知识点
    difficulty = request.args.get("difficulty") or "mixed"  # 难度
    count = int(request.args.get("count", "3"))  # 数量
    items = generate_exercises(concept, difficulty, max(1, min(count, 6)))  # 生成
    return jsonify({"ok": True, "data": {"exercises": items, "concept": concept}})  # 返回


@bp.post("/engine/exercises/check")  # 提交答案
def check_exercise():  # 视图
    """校验选择题 / 填空题，更新掌握度，返回解析。"""
    data = request.get_json(silent=True) or {}  # 解析
    concept = data.get("concept") or "syntax"  # 知识点
    exercise = data.get("exercise") or {}  # 题目
    answer = data.get("answer")  # 学生答案
    expected = exercise.get("answer")  # 标准答案
    typ = exercise.get("type")  # 题型
    if typ == "mcq":  # 选择题
        correct = int(answer) == int(expected) if str(answer).isdigit() and str(expected).isdigit() else False  # 比较下标
    else:  # 填空 / 编程
        correct = str(answer or "").strip() == str(expected or "").strip()  # 字符串比较
    user = _current_user()  # 当前用户
    progress = _load_progress(user)  # 进度
    before = progress.get(concept, 0.3)  # 旧掌握度
    progress[concept] = mastery_update(before, correct)  # 更新
    _save_progress(user, progress)  # 保存
    if user:  # 记录
        _store().add_record(user["id"], "exercise_attempt", {"concept": concept, "correct": correct, "type": typ})  # 历史
    return jsonify({"ok": True, "data": {  # 返回
        "correct": correct,  # 是否正确
        "expected": expected,  # 标准答案
        "explain_en": exercise.get("explain_en", ""),  # 解析
        "explain_zh": exercise.get("explain_zh", ""),  # 中文解析
        "mastery_before": before,  # 旧掌握度
        "mastery_after": progress[concept],  # 新掌握度
    }})  # 结束


@bp.get("/engine/progress")  # 学习进度
def progress():  # 视图
    """返回掌握度、历史与推荐下一个知识点。"""
    user = _current_user()  # 用户
    data = _load_progress(user)  # 进度
    weakest = min(data, key=data.get) if data else None  # 最弱知识点
    history = _store().list_records(user_id=user["id"], kind="exercise_attempt", limit=12) if user else []  # 最近练习
    analyses = _store().list_records(user_id=user["id"], kind="code_analysis", limit=8) if user else []  # 最近分析
    return jsonify({"ok": True, "data": {  # 返回
        "progress": data,  # 掌握度
        "recommended": weakest,  # 推荐
        "history": [
            {"correct": h["payload"].get("correct"), "concept": h["payload"].get("concept"), "at": h["created_at"]} for
            h in history],  # 练习历史
        "analyses": [{"summary_en": a["payload"].get("summary_en"), "summary_zh": a["payload"].get("summary_zh"),
                      "score": a["payload"].get("score"), "at": a["created_at"]} for a in analyses],  # 分析历史
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.post("/engine/progress/reset")  # 重置进度
def reset_progress():  # 视图
    """把当前用户所有知识点掌握度重置为 0.3。"""
    user = _current_user()  # 用户
    data = {cid: 0.3 for cid in CONCEPTS}  # 全部重置
    _save_progress(user, data)  # 保存
    if user:  # 审计
        _store().log(user["username"], "tutor_progress_reset")  # 记录
    return jsonify({"ok": True, "data": {"progress": data}})  # 返回
