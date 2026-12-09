# -*- coding: utf-8 -*-
"""
domain.py —— 代码导师智能体的业务后端。

核心流程：
1. 解析学生提交的代码与错误日志（traceback / 编译器输出）；
2. 用预训练的决策树判断错误类型，并输出可解释的判断路径；
3. 用 AST 静态分析找出可疑代码行（未定义变量、越界循环等）；
4. 从 Python 概念知识图谱召回相关概念；
5. 用离线检索 + 模板生成三级苏格拉底提示，始终不直接给出完整答案；
6. 提供会话历史、追问对话、已解决标记、学习统计与管理端总览。

所有接口位于 /api/domain/tutor 下，除特别说明外都需要登录。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import ast  # ↑ Python 抽象语法树，用于静态分析。
import builtins  # ↑ 内置名字集合，避免把 print/len 误判为未定义。
import json  # ↑ 读写模型与会话分析结果。
import os  # ↑ 读取资源文件。
import re  # ↑ 解析 traceback 与代码模式。
import time  # ↑ 生成会话标题与时间戳。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由与请求对象。

from . import config, db, llm  # ↑ 路径、数据库、离线语言模型。
from .auth import login_required  # ↑ 登录校验装饰器。
from .core import logic  # ↑ 知识图谱。

# ↓ 业务蓝图。
bp = Blueprint("code_tutor", __name__, url_prefix="/api/domain/tutor")


# ------------------------------ 模型加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用仍能启动。"""
    # ↓ try 包裹。
    try:
        # ↓ UTF-8 读取。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析。
            return json.load(fh)
    except Exception:
        # ↓ 失败返回默认。
        return default


# ↓ 加载决策树模型（由 ml/train_code_tutor.py 训练生成）。
MODEL = _load_json(os.path.join(config.MODEL_DIR, "error_tree.json"), {})
# ↓ 加载模型评估元数据。
MODEL_META = _load_json(os.path.join(config.MODEL_DIR, "error_meta.json"), {})
# ↓ 特征名与类别。
FEATURES = MODEL.get("features", [])
# ↓ 类别标签。
LABELS = MODEL.get("labels", [])
# ↓ 训练准确率。
MODEL_ACCURACY = float(MODEL.get("accuracy", 0.0))

# ↓ 中文/英文类别名称，用于界面展示。
CATEGORY_LABELS = {
    "syntax": {"en": "Syntax error", "zh": "语法错误"},
    "indentation": {"en": "Indentation error", "zh": "缩进错误"},
    "name": {"en": "Undefined name", "zh": "名字未定义"},
    "type": {"en": "Type mismatch", "zh": "类型不匹配"},
    "index": {"en": "Index out of range", "zh": "下标越界"},
    "key": {"en": "Missing dictionary key", "zh": "字典键缺失"},
    "attribute": {"en": "Missing attribute", "zh": "属性不存在"},
    "value": {"en": "Invalid value", "zh": "取值非法"},
    "import": {"en": "Import problem", "zh": "导入问题"},
    "zero_division": {"en": "Division by zero", "zh": "除以零"},
    "logic": {"en": "Logic error", "zh": "逻辑错误"},
}

# ↓ 类别到知识图谱概念的映射：用于解释与提示。
CATEGORY_CONCEPTS = {
    "syntax": ["syntax", "indentation", "conditionals"],
    "indentation": ["indentation", "syntax", "functions"],
    "name": ["variables", "functions", "debugging"],
    "type": ["types", "variables", "functions"],
    "index": ["lists", "loops", "debugging"],
    "key": ["dicts", "debugging"],
    "attribute": ["classes", "variables", "functions"],
    "value": ["types", "exceptions", "debugging"],
    "import": ["imports", "exceptions"],
    "zero_division": ["exceptions", "conditionals", "debugging"],
    "logic": ["debugging", "loops", "conditionals"],
}


class TreePredictor:
    """决策树推理器：直接遍历导出的 JSON 树，无需依赖训练类。

    这样做的原因：模型文件可以独立分发、体积小、前端也能拿树结构画图；
    同时概率来自叶节点的类别分布（带拉普拉斯平滑），可以给出置信度。
    """

    def __init__(self, payload: dict):
        # ↓ 树根。
        self.root = payload.get("tree", {})
        # ↓ 特征名。
        self.features = payload.get("features", [])
        # ↓ 类别。
        self.labels = payload.get("labels", [])

    def _leaf(self, row: list[float]) -> dict:
        """沿树下行到叶节点。"""
        # ↓ 从根开始。
        node = self.root
        # ↓ 防御：空树。
        if not node:
            return {"leaf": True, "distribution": {}}
        # ↓ 循环直到叶子。
        while node and not node.get("leaf"):
            # ↓ 特征下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 取值。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 左或右。
            node = node.get("left") if value <= threshold else node.get("right")
            # ↓ 防御空节点。
            if node is None:
                return {"leaf": True, "distribution": {}}
        # ↓ 返回叶子。
        return node

    def predict_proba(self, row: list[float]) -> dict:
        """返回每个类别的概率（拉普拉斯平滑）。"""
        # ↓ 叶子。
        leaf = self._leaf(row)
        # ↓ 分布。
        dist = leaf.get("distribution", {}) or {}
        # ↓ 总样本与类别数。
        total = sum(int(v) for v in dist.values()) + max(1, len(self.labels))
        # ↓ 结果。
        probs = {}
        # ↓ 逐类别。
        for label in self.labels:
            # ↓ 索引字符串（训练导出时键为字符串）。
            index = str(self.labels.index(label))
            # ↓ 计数。
            count = int(dist.get(index, 0))
            # ↓ 平滑概率。
            probs[label] = (count + 1) / total
        # ↓ 归一化，防止浮点误差。
        s = sum(probs.values()) or 1.0
        # ↓ 返回。
        return {k: round(v / s, 4) for k, v in probs.items()}

    def predict(self, row: list[float]) -> str:
        """返回概率最大的类别。"""
        # ↓ 概率。
        probs = self.predict_proba(row)
        # ↓ 防御空。
        if not probs:
            return "logic"
        # ↓ 最大。
        return max(probs, key=probs.get)

    def path(self, row: list[float]) -> list[dict]:
        """返回判断路径：每一步用了哪个特征、阈值多少、走向哪边。"""
        # ↓ 当前节点。
        node = self.root
        # ↓ 路径。
        steps = []
        # ↓ 防御。
        if not node:
            return steps
        # ↓ 下行。
        while node and not node.get("leaf"):
            # ↓ 下标。
            idx = int(node.get("feature", 0))
            # ↓ 阈值。
            threshold = float(node.get("threshold", 0.0))
            # ↓ 值。
            value = row[idx] if idx < len(row) else 0.0
            # ↓ 方向。
            go_left = value <= threshold
            # ↓ 记录。
            steps.append({
                "feature": self.features[idx] if idx < len(self.features) else ("f" + str(idx)),
                "value": round(value, 4),
                "threshold": round(threshold, 4),
                "direction": "left" if go_left else "right",
                "samples": int(node.get("samples", 0)),
            })
            # ↓ 前进。
            node = node.get("left") if go_left else node.get("right")
        # ↓ 返回。
        return steps


# ↓ 模型实例；缺失时降级为规则分类。
PREDICTOR = TreePredictor(MODEL) if MODEL else None


def features_from_text(text: str) -> list[float]:
    """把错误文本转为模型输入特征（与训练脚本保持完全一致）。"""
    # ↓ 小写。
    low = (text or "").lower()
    # ↓ 14 维特征。
    return [
        1.0 if "syntaxerror" in low or "invalid syntax" in low else 0.0,
        1.0 if "indentationerror" in low or "unexpected indent" in low or "taberror" in low else 0.0,
        1.0 if "nameerror" in low or "not defined" in low else 0.0,
        1.0 if "typeerror" in low or "unsupported operand" in low else 0.0,
        1.0 if "indexerror" in low or "out of range" in low else 0.0,
        1.0 if "keyerror" in low else 0.0,
        1.0 if "attributeerror" in low or "has no attribute" in low else 0.0,
        1.0 if "valueerror" in low or "invalid literal" in low else 0.0,
        1.0 if "importerror" in low or "modulenotfounderror" in low or "no module named" in low else 0.0,
        1.0 if "zerodivisionerror" in low or "division by zero" in low else 0.0,
        1.0 if "expected ':'" in low or "missing colon" in low else 0.0,
        1.0 if "unmatched" in low or "unclosed" in low or "(" in low else 0.0,
        1.0 if "unterminated string" in low or "quote" in low else 0.0,
        1.0 if "nonetype" in low else 0.0,
    ]


def rule_category(text: str) -> str:
    """规则降级分类：当模型文件缺失时仍能给出合理类别。"""
    # ↓ 小写。
    low = (text or "").lower()
    # ↓ 按优先级匹配。
    if "indentationerror" in low or "unexpected indent" in low:
        return "indentation"
    # ↓ 语法。
    if "syntaxerror" in low or "invalid syntax" in low:
        return "syntax"
    # ↓ 名字。
    if "nameerror" in low or "not defined" in low:
        return "name"
    # ↓ 类型。
    if "typeerror" in low:
        return "type"
    # ↓ 下标。
    if "indexerror" in low:
        return "index"
    # ↓ 键。
    if "keyerror" in low:
        return "key"
    # ↓ 属性。
    if "attributeerror" in low:
        return "attribute"
    # ↓ 值。
    if "valueerror" in low:
        return "value"
    # ↓ 导入。
    if "importerror" in low or "module" in low:
        return "import"
    # ↓ 除零。
    if "zerodivision" in low or "division by zero" in low:
        return "zero_division"
    # ↓ 默认逻辑错误。
    return "logic"


def parse_traceback(text: str) -> dict:
    """从错误日志中提取异常类型、消息、行号与代码行。

    兼容 Python traceback、简化编译错误与纯文本描述。
    """
    # ↓ 原文。
    raw = (text or "").strip()
    # ↓ 默认结果。
    result = {"exception": "", "message": "", "line_no": 0, "code_line": "", "raw": raw}
    # ↓ 空文本。
    if not raw:
        return result
    # ↓ 最后一条非空行通常是异常摘要。
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    # ↓ 取最后一行。
    last = lines[-1] if lines else ""
    # ↓ 匹配 "XxxError: message"。
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_.]*Error|Exception)\s*:\s*(.*)$", last)
    # ↓ 命中。
    if match:
        result["exception"] = match.group(1)
        result["message"] = match.group(2)
    else:
        # ↓ 兼容 "error: ..." 或纯消息。
        result["message"] = last
    # ↓ 找最后一个 File "...", line N。
    file_matches = re.findall(r'File\s+"[^"]*",\s*line\s+(\d+)', raw)
    # ↓ 取最后一个。
    if file_matches:
        result["line_no"] = int(file_matches[-1])
    else:
        # ↓ 兼容 "line N" / "第 N 行"。
        line_match = re.search(r"(?:line|第)\s*(\d+)", raw)
        # ↓ 命中。
        if line_match:
            result["line_no"] = int(line_match.group(1))
    # ↓ 从消息中再找一次行号（SyntaxError 常在消息里）。
    if not result["line_no"]:
        # ↓ 匹配。
        m2 = re.search(r"line\s+(\d+)", result["message"])
        # ↓ 命中。
        if m2:
            result["line_no"] = int(m2.group(1))
    # ↓ 返回。
    return result


def _defined_names(tree: ast.AST) -> set:
    """收集代码中定义过的名字：赋值、函数参数、导入、类名、推导式变量。"""
    # ↓ 集合。
    names = set()
    # ↓ 遍历所有节点。
    for node in ast.walk(tree):
        # ↓ 赋值目标。
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        # ↓ 函数/类定义。
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            # ↓ 函数参数。
            if hasattr(node, "args"):
                for arg in list(node.args.args) + list(node.args.kwonlyargs):
                    names.add(arg.arg)
        # ↓ 导入。
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
        # ↓ from import。
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        # ↓ 推导式变量。
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in node.generators:
                for sub in ast.walk(gen.target):
                    if isinstance(sub, ast.Name):
                        names.add(sub.id)
        # ↓ with as。
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    for sub in ast.walk(item.optional_vars):
                        if isinstance(sub, ast.Name):
                            names.add(sub.id)
        # ↓ except as。
        if isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    # ↓ 返回。
    return names


def analyze_code(code: str, language: str = "python") -> list[dict]:
    """静态分析代码，返回可疑点列表。

    仅对 Python 做 AST 分析；其它语言执行通用的括号/冒号/分号检查，
    这样即使用户提交 Java/C++，也能得到基本反馈而不是空白。
    """
    # ↓ 结果。
    findings = []
    # ↓ 空代码。
    if not code.strip():
        return findings
    # ↓ Python 分支。
    if language.lower() in ("python", "py"):
        # ↓ 语法解析。
        try:
            # ↓ 解析为 AST。
            tree = ast.parse(code)
        except SyntaxError as exc:
            # ↓ 语法错误本身就是一个高优先级发现。
            findings.append({
                "severity": "high",
                "line": exc.lineno or 0,
                "column": exc.offset or 0,
                "rule": "syntax",
                "message_en": f"Python cannot parse this line: {exc.msg}",
                "message_zh": f"Python 无法解析这一行：{exc.msg}",
            })
            # ↓ 语法错误时 AST 不完整，直接返回。
            return findings
        # ↓ 收集已定义名字。
        defined = _defined_names(tree)
        # ↓ 内置名字。
        builtin_names = set(dir(builtins))
        # ↓ 额外的常见名字。
        extra = {"self", "cls", "__name__", "__file__", "__doc__", "__builtins__"}
        # ↓ 遍历 Name 节点找未定义读取。
        for node in ast.walk(tree):
            # ↓ 只检查读取。
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                # ↓ 跳过已知。
                if node.id in defined or node.id in builtin_names or node.id in extra:
                    continue
                # ↓ 记录一次（同一名字只报一次）。
                if not any(f.get("symbol") == node.id for f in findings):
                    findings.append({
                        "severity": "medium",
                        "line": getattr(node, "lineno", 0),
                        "column": getattr(node, "col_offset", 0) + 1,
                        "rule": "undefined-name",
                        "symbol": node.id,
                        "message_en": f"'{node.id}' is read here but never assigned in this file. If it comes from outside, make that explicit.",
                        "message_zh": f"这里读取了 '{node.id}'，但文件中没有赋值。如果它来自外部，请显式传入。",
                    })
        # ↓ 检查 range(len(x)) 且访问 x[i+1] 的经典越界。
        for node in ast.walk(tree):
            # ↓ 只处理 for 循环。
            if not isinstance(node, ast.For):
                continue
            # ↓ 迭代器必须是 range(...)。
            if not (isinstance(node.iter, ast.Call) and isinstance(node.iter.func,
                                                                   ast.Name) and node.iter.func.id == "range"):
                continue
            # ↓ range 参数。
            args = node.iter.args
            # ↓ 只看单参数形式。
            if len(args) != 1:
                continue
            # ↓ 循环变量名。
            if not isinstance(node.target, ast.Name):
                continue
            # ↓ 变量。
            var = node.target.id
            # ↓ 识别 range(len(data) + k)：多循环一次必然越界。
            inner = args[0]
            # ↓ 是否为 len(...) 加常数。
            if isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.Add) and isinstance(inner.right, ast.Constant):
                # ↓ 检查左操作数是否为 len 调用。
                if isinstance(inner.left, ast.Call) and isinstance(inner.left.func,
                                                                   ast.Name) and inner.left.func.id == "len":
                    # ↓ 记录。
                    findings.append({
                        "severity": "high",
                        "line": getattr(node, "lineno", 0),
                        "column": getattr(node, "col_offset", 0) + 1,
                        "rule": "off-by-one",
                        "message_en": "range(len(data) + n) runs one or more extra iterations, so indexing with i will go out of range. Use range(len(data)).",
                        "message_zh": "range(len(data) + n) 会多循环若干次，用 i 索引必然越界；应改为 range(len(data))。",
                    })
            # ↓ range(len(x))。
            if not (isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) and inner.func.id == "len"):
                continue
            # ↓ 在循环体内找 x[var + 1] 或 x[var - 1]。
            for sub in ast.walk(node):
                # ↓ 下标访问。
                if isinstance(sub, ast.Subscript):
                    # ↓ 下标是 BinOp。
                    if isinstance(sub.slice, ast.BinOp) and isinstance(sub.slice.left,
                                                                       ast.Name) and sub.slice.left.id == var:
                        # ↓ 偏移量。
                        if isinstance(sub.slice.op, ast.Add):
                            # ↓ 记录（去重）。
                            if not any(f["rule"] == "off-by-one" for f in findings):
                                findings.append({
                                    "severity": "medium",
                                    "line": getattr(sub, "lineno", 0),
                                    "column": getattr(sub, "col_offset", 0) + 1,
                                    "rule": "off-by-one",
                                    "message_en": "You index with i + 1 inside range(len(data)). The last iteration will go out of range.",
                                    "message_zh": "在 range(len(data)) 里使用 i + 1 访问，最后一次迭代会越界。",
                                })
        # ↓ 检查裸 except。
        for node in ast.walk(tree):
            # ↓ ExceptHandler。
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                # ↓ 记录。
                findings.append({
                    "severity": "low",
                    "line": getattr(node, "lineno", 0),
                    "column": getattr(node, "col_offset", 0) + 1,
                    "rule": "bare-except",
                    "message_en": "A bare except hides every error, including ones you did not expect. Catch a specific exception.",
                    "message_zh": "裸 except 会吞掉所有异常，包括你没预料到的；请捕获具体异常类型。",
                })
        # ↓ 检查可变默认参数。
        for node in ast.walk(tree):
            # ↓ 函数。
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # ↓ 默认值。
                for default in node.args.defaults + node.args.kw_defaults:
                    # ↓ 列表/字典作为默认值。
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        # ↓ 记录。
                        findings.append({
                            "severity": "low",
                            "line": getattr(node, "lineno", 0),
                            "column": getattr(node, "col_offset", 0) + 1,
                            "rule": "mutable-default",
                            "message_en": "A mutable default argument is shared across calls. Use None and create a new object inside.",
                            "message_zh": "可变默认参数会在多次调用间共享；建议用 None 并在函数内创建新对象。",
                        })
    else:
        # ↓ 其它语言：通用检查。
        lines = code.splitlines()
        # ↓ 括号平衡。
        for ch_open, ch_close in (("(", ")"), ("{", "}"), ("[", "]")):
            # ↓ 计数。
            if code.count(ch_open) != code.count(ch_close):
                # ↓ 记录。
                findings.append({
                    "severity": "medium",
                    "line": 0,
                    "column": 0,
                    "rule": "unbalanced-brackets",
                    "message_en": f"Unbalanced {ch_open}{ch_close}: {code.count(ch_open)} opening vs {code.count(ch_close)} closing.",
                    "message_zh": f"括号不匹配：{ch_open}{ch_close} 开括号 {code.count(ch_open)} 个，闭括号 {code.count(ch_close)} 个。",
                })
        # ↓ 行尾分号提示（Java/C++）。
        for i, line in enumerate(lines, 1):
            # ↓ 跳过空行、注释、预处理、大括号行。
            stripped = line.strip()
            # ↓ 条件。
            if not stripped or stripped.startswith(("//", "#", "/*", "*")) or stripped.endswith(("{", "}", ";", ":")):
                continue
            # ↓ 记录一次，最多 3 条。
            if len([f for f in findings if f["rule"] == "missing-semicolon"]) < 3:
                findings.append({
                    "severity": "low",
                    "line": i,
                    "column": len(line),
                    "rule": "missing-semicolon",
                    "message_en": "This statement may be missing a semicolon.",
                    "message_zh": "这一行可能缺少分号。",
                })
    # ↓ 返回。
    return findings


# ------------------------------ 提示模板 ------------------------------

# ↓ 三级提示：第 1 级只提问，第 2 级给方向，第 3 级给检查清单；任何一级都不直接给答案。
HINT_TEMPLATES = {
    "syntax": [
        {
            "en": "The parser stopped before running anything. Look at the reported line and the line just above it. What punctuation does Python expect at the end of a block header?",
            "zh": "解析器在运行前就停止了。看看报错行和它的上一行：Python 在代码块头部末尾期望什么标点？"},
        {
            "en": "Check three things in order: a colon after if/for/def/class, matching brackets, and quotes that are opened and closed. Which one looks suspicious here?",
            "zh": "按顺序检查三处：if/for/def/class 后是否有冒号、括号是否成对、引号是否闭合。你觉得哪一处可疑？"},
        {
            "en": "Fix only the first syntax error, then run again. Later errors often disappear once the first one is fixed. What is the smallest change you can try?",
            "zh": "先只修第一个语法错误再运行；很多后续错误会随之消失。你能尝试的最小改动是什么？"},
    ],
    "indentation": [
        {
            "en": "Python uses indentation to decide which lines belong to the same block. Which lines do you intend to run together here?",
            "zh": "Python 用缩进来判断哪些行属于同一个代码块。你希望哪些行一起执行？"},
        {
            "en": "Compare the indentation of the reported line with the line above it. Should this statement be inside the block or after it?",
            "zh": "把报错行的缩进与上一行比较：这条语句应该位于代码块内部，还是代码块结束之后？"},
        {
            "en": "Use spaces consistently and align statements that belong to the same block. Change one line, re-run, and see whether the error moves.",
            "zh": "统一使用空格，并让同一代码块内的语句对齐。只改一行、重新运行，观察错误是否移动。"},
    ],
    "name": [
        {"en": "A name is being read before it is bound on this path. Which line were you expecting to assign it?",
         "zh": "在这个执行路径上，名字在被赋值前就被读取了。你原本期望哪一行给它赋值？"},
        {
            "en": "Check spelling and scope: is the variable local to a function, or assigned only inside an if branch that did not run?",
            "zh": "检查拼写与作用域：变量是函数局部的吗？是不是只在某个没有执行到的 if 分支里赋值？"},
        {
            "en": "Print the value right before the failing line, and make sure every path assigns it. What will you print to confirm your guess?",
            "zh": "在报错行之前打印这个值，并确保每条路径都会赋值。你准备打印什么来验证猜测？"},
    ],
    "type": [
        {
            "en": "The operation received an unexpected type. What do you think the type of each operand is at that moment?",
            "zh": "运算收到了意外类型。你认为报错那一刻每个操作数分别是什么类型？"},
        {
            "en": "Use type(x) or print(repr(x)) to confirm. If one value is text and the other is a number, which conversion do you need?",
            "zh": "用 type(x) 或 print(repr(x)) 确认。如果一个是文本、一个是数字，你需要哪种转换？"},
        {
            "en": "Convert explicitly with int(), float(), or str() at the boundary where the data enters. Where is that boundary in your code?",
            "zh": "在数据进入的边界处用 int()、float() 或 str() 显式转换。你的代码里这个边界在哪里？"},
    ],
    "index": [
        {
            "en": "An index is outside the valid range. What is the length of the sequence at that moment, and what is the largest valid index?",
            "zh": "下标超出了合法范围。那一刻序列的长度是多少？最大合法下标是多少？"},
        {
            "en": "Trace the loop boundary: does the last iteration still satisfy i < len(data)? Is the index computed with an offset?",
            "zh": "跟踪循环边界：最后一次迭代是否仍满足 i < len(data)？下标是否带有偏移量？"},
        {"en": "Print len(data) and the index just before access. If you need the next element, stop one step earlier.",
         "zh": "在访问前打印 len(data) 和下标。如果要访问下一个元素，就应提前一步停止。"},
    ],
    "key": [
        {"en": "The dictionary does not contain that key. Which keys do you believe exist at this point?",
         "zh": "字典中不存在这个键。你认为此刻字典里有哪些键？"},
        {
            "en": "Print list(data.keys()) and compare with the key you used. Was the key created only under some conditions?",
            "zh": "打印 list(data.keys()) 并与你使用的键比较。这个键是否只在某些条件下才被创建？"},
        {
            "en": "For optional keys, use data.get(key, default); for required keys, check membership first and fail with a clear message.",
            "zh": "可选键用 data.get(key, default)；必需键先检查成员关系，并给出清晰错误信息。"},
    ],
    "attribute": [
        {
            "en": "The object does not have the attribute you called. What type did you expect, and what type is it actually?",
            "zh": "对象没有你调用的属性。你期望它是什么类型？实际又是什么类型？"},
        {"en": "Print type(obj). If it is None, trace back: which function forgot to return a value?",
         "zh": "打印 type(obj)。如果它是 None，往上追：哪个函数忘记返回值了？"},
        {"en": "Fix the object or the attribute name, not the symptom. Which line should produce the correct object?",
         "zh": "要修的是对象或属性名，而不是表面症状。哪一行本应产生正确的对象？"},
    ],
    "value": [
        {"en": "The type is acceptable but the value is not. Which input produced this value?",
         "zh": "类型没问题，但取值不被接受。是哪个输入产生了这个值？"},
        {"en": "Validate before conversion: try int(text) inside try/except and decide what to do when it fails.",
         "zh": "转换前先校验：把 int(text) 放进 try/except，并想清楚失败时该怎么处理。"},
        {
            "en": "Handle the invalid case explicitly and tell the user what was expected. What message would help the next person?",
            "zh": "显式处理非法情况，并告诉用户期望的格式。什么样的提示能帮到下一个人？"},
    ],
    "import": [
        {
            "en": "Python cannot find that module. Is it a standard-library module, an installed package, or a file next to your script?",
            "zh": "Python 找不到这个模块。它是标准库、已安装的包，还是脚本旁边的文件？"},
        {
            "en": "Check the exact spelling and the environment: the interpreter that runs the code must be the one where the package is installed.",
            "zh": "检查拼写与环境：运行代码的解释器必须是安装了该包的那个解释器。"},
        {
            "en": "For local files, confirm the file name and working directory. For packages, install into the active environment and re-run.",
            "zh": "本地文件要确认文件名与工作目录；第三方包要装进当前环境后重新运行。"},
    ],
    "zero_division": [
        {"en": "The denominator is zero. Under what input does it become zero?",
         "zh": "分母为零。什么输入会让它变成零？"},
        {"en": "Guard the division: if the denominator is zero, what should the result be instead?",
         "zh": "给除法加保护：如果分母为零，结果应该是什么？"},
        {"en": "Handle the empty case before dividing, and decide whether to return 0, None, or raise a clear error.",
         "zh": "在除法前处理空情况，并决定返回 0、None，还是抛出清晰错误。"},
    ],
    "logic": [
        {"en": "The program runs but the result is wrong. What did you expect, and what did you actually get?",
         "zh": "程序能运行但结果不对。你期望什么？实际得到什么？"},
        {"en": "Pick the smallest input that shows the bug, then print the intermediate values step by step.",
         "zh": "选一个能复现问题的最小输入，然后逐步打印中间值。"},
        {
            "en": "Compare each intermediate value with your expectation and change only the first line that diverges. What is that line?",
            "zh": "把每个中间值与预期比较，只修改第一个出现偏差的行。那是哪一行？"},
    ],
}


def build_hints(category: str, line_no: int) -> list[dict]:
    """生成三级提示，并在第一级带上行号（如果有）。"""
    # ↓ 取模板。
    templates = HINT_TEMPLATES.get(category, HINT_TEMPLATES["logic"])
    # ↓ 结果。
    hints = []
    # ↓ 逐级。
    for index, item in enumerate(templates, 1):
        # ↓ 英文。
        en = item["en"]
        # ↓ 中文。
        zh = item["zh"]
        # ↓ 第一级补充行号。
        if index == 1 and line_no:
            # ↓ 追加。
            en = f"The traceback points to line {line_no}. " + en
            # ↓ 中文。
            zh = f"错误指向第 {line_no} 行。" + zh
        # ↓ 追加。
        hints.append({"level": index, "en": en, "zh": zh})
    # ↓ 返回。
    return hints


def load_knowledge() -> logic.KnowledgeGraph:
    """加载概念知识图谱。"""
    # ↓ 读取 JSON。
    data = _load_json(os.path.join(config.SEED_DIR, "concepts.json"), {"nodes": [], "edges": []})
    # ↓ 创建图。
    kg = logic.KnowledgeGraph()
    # ↓ 加节点。
    for node in data.get("nodes", []):
        # ↓ 以 id 为键，其余属性保存。
        attrs = {k: v for k, v in node.items() if k != "id"}
        # ↓ 添加。
        kg.add_node(node["id"], **attrs)
    # ↓ 加边。
    for edge in data.get("edges", []):
        # ↓ 添加。
        kg.add_edge(edge["source"], edge["target"], edge.get("relation", "related"), 1.0)
    # ↓ 返回。
    return kg


# ↓ 模块级知识图谱与离线模型。
KG = load_knowledge()
# ↓ 离线语言模型：加载语料。
BRAIN = llm.get_engine("code_tutor", ["corpus.json"])


def concept_subgraph(category: str) -> dict:
    """返回与错误类别相关的概念子图。"""
    # ↓ 相关概念。
    ids = CATEGORY_CONCEPTS.get(category, ["debugging"])
    # ↓ 合并每个概念的 1 跳邻居。
    nodes = {}
    # ↓ 边。
    edges = []
    # ↓ 遍历。
    for cid in ids:
        # ↓ 子图。
        sub = KG.subgraph(cid, depth=1)
        # ↓ 合并节点。
        for node in sub["nodes"]:
            nodes[node["id"]] = node
        # ↓ 合并边。
        for edge in sub["edges"]:
            if edge not in edges:
                edges.append(edge)
    # ↓ 返回。
    return {"nodes": list(nodes.values()), "edges": edges, "focus": ids}


def make_explanation(category: str, line_no: int, code_line: str) -> dict:
    """用检索 + 模板生成解释，并附上证据。"""
    # ↓ 查询词。
    query = CATEGORY_LABELS.get(category, {}).get("en", category) + " " + (code_line or "")
    # ↓ 检索回答。
    result = BRAIN.answer(query, style="teaching")
    # ↓ 补充一句针对类别的引导。
    hint = build_hints(category, line_no)[0]
    # ↓ 返回。
    return {
        "text_en": result["answer"],
        "text_zh": hint["zh"],
        "evidence": result["evidence"],
        "confidence": result["confidence"],
    }


# ------------------------------ 数据库 ------------------------------

SCHEMA = """
         -- ↓ 会话表：一次提交对应一条记录。
         CREATE TABLE IF NOT EXISTS tutor_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             language
             TEXT
             NOT
             NULL
             DEFAULT
             'python',      -- 语言
             code
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 学生代码
             error_log
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 错误日志
             category
             TEXT
             NOT
             NULL
             DEFAULT
             'logic',       -- 分类结果
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 置信度
             line_no
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 出错行
             resolved
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 是否已解决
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
-- ↓ 对话表。
         CREATE TABLE IF NOT EXISTS tutor_messages
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             session_id
             INTEGER
             NOT
             NULL,          -- 会话
             role
             TEXT
             NOT
             NULL,          -- user / tutor
             content
             TEXT
             NOT
             NULL,          -- 内容
             created_at
             TEXT
             NOT
             NULL,          -- 时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES tutor_sessions
         (
             id
         ) ON DELETE CASCADE
             );
-- ↓ 用户按时间查询。
         CREATE INDEX IF NOT EXISTS idx_tutor_sessions_user ON tutor_sessions(user_id, created_at DESC);
-- ↓ 会话消息按时间查询。
         CREATE INDEX IF NOT EXISTS idx_tutor_messages_session ON tutor_messages(session_id, id); \
         """


def _ensure_schema(conn) -> None:
    """在种子阶段创建表。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)


def seed(conn) -> None:
    """创建表并写入演示会话（仅当表为空）。"""
    # ↓ 建表。
    _ensure_schema(conn)
    # ↓ 检查是否已有数据。
    count = conn.execute("SELECT COUNT(*) FROM tutor_sessions").fetchone()[0]
    # ↓ 有数据则返回。
    if count:
        return
    # ↓ 给 demo 用户插入一条示例会话。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到则返回。
    if not demo:
        return
    # ↓ 示例代码。
    code = "def average(nums):\n    total = 0\n    for i in range(len(nums) + 1):\n        total += nums[i]\n    return total / len(nums)\n\nprint(average([90, 80, 70]))"
    # ↓ 示例错误。
    error = "Traceback (most recent call last):\n  File \"main.py\", line 4, in <module>\n    total += nums[i]\nIndexError: list index out of range"
    # ↓ 分析结果（与分析接口同构，示例直接构造）。
    analysis = {
        "category": "index",
        "category_label": CATEGORY_LABELS["index"],
        "confidence": 0.86,
        "line_no": 4,
        "findings": [{
            "severity": "medium", "line": 4, "column": 1, "rule": "off-by-one",
            "message_en": "You index with i inside range(len(nums) + 1). The last iteration goes out of range.",
            "message_zh": "在 range(len(nums) + 1) 中直接索引，最后一次会越界。",
        }],
        "hints": build_hints("index", 4),
        "tree_path": [],
        "concepts": concept_subgraph("index"),
        "explanation": {"text_en": "IndexError means the index is outside the valid range.",
                        "text_zh": "下标超出合法范围。", "evidence": [], "confidence": 0.8},
    }
    # ↓ 插入。
    cur = conn.execute(
        "INSERT INTO tutor_sessions(user_id, language, code, error_log, category, confidence, line_no, resolved, analysis_json, created_at) VALUES(?,?,?,?,?,?,?,0,?,?)",
        (demo[0], "python", code, error, "index", 0.86, 4, json.dumps(analysis, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 会话 ID。
    session_id = cur.lastrowid
    # ↓ 插入学生消息。
    conn.execute("INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
                 (session_id, "user", "My loop crashes with IndexError. Here is my code and traceback.", db.now_iso()))
    # ↓ 插入导师消息。
    conn.execute("INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
                 (session_id, "tutor",
                  "The traceback points to line 4. What is len(nums), and what is the largest valid index? Trace the last loop iteration with i = len(nums).",
                  db.now_iso()))


# ------------------------------ 辅助函数 ------------------------------

def _owned_session(session_id: int) -> dict | None:
    """读取会话并校验归属：普通用户只能访问自己的会话，管理员可以访问全部。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM tutor_sessions WHERE id = ?", (session_id,), one=True)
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


def _session_payload(row: dict) -> dict:
    """把数据库行转为前端需要的结构。"""
    # ↓ 解析分析 JSON。
    try:
        analysis = json.loads(row["analysis_json"] or "{}")
    except Exception:
        analysis = {}
    # ↓ 返回。
    return {
        "id": row["id"],
        "language": row["language"],
        "code": row["code"],
        "error_log": row["error_log"],
        "category": row["category"],
        "category_label": CATEGORY_LABELS.get(row["category"], {"en": row["category"], "zh": row["category"]}),
        "confidence": row["confidence"],
        "line_no": row["line_no"],
        "resolved": bool(row["resolved"]),
        "created_at": row["created_at"],
        "analysis": analysis,
    }


# ------------------------------ 路由 ------------------------------

@bp.post("/analyze")
@login_required
def analyze():
    """分析一次代码提交，创建会话并返回完整教学结果。"""
    # ↓ 解析请求。
    data = request.get_json(silent=True) or {}
    # ↓ 代码与错误日志。
    code = str(data.get("code", "")).strip()
    # ↓ 错误日志。
    error_log = str(data.get("error_log", "")).strip()
    # ↓ 语言。
    language = str(data.get("language", "python")).lower()[:20]
    # ↓ 界面语言：用于决定导师首条消息使用中文还是英文。
    locale = "zh" if data.get("locale") == "zh" else "en"
    # ↓ 至少需要一个输入。
    if not code and not error_log:
        return jsonify({"ok": False, "error": "empty", "message": "Please provide code or an error log."}), 400
    # ↓ 长度限制，防止超长文本拖慢分析。
    code = code[:20000]
    # ↓ 日志长度限制。
    error_log = error_log[:12000]
    # ↓ 解析 traceback。
    parsed = parse_traceback(error_log)
    # ↓ 如果日志里没有行号，用代码静态分析的第一个高优先级问题补上。
    findings = analyze_code(code, language)
    # ↓ 行号。
    line_no = parsed["line_no"]
    # ↓ 若没有行号，取第一个发现的行号。
    if not line_no and findings:
        line_no = int(findings[0].get("line") or 0)
    # ↓ 取出对应代码行。
    code_line = ""
    # ↓ 代码行存在。
    if line_no and code:
        lines = code.splitlines()
        # ↓ 边界保护。
        if 1 <= line_no <= len(lines):
            code_line = lines[line_no - 1].strip()
    # ↓ 构造模型输入文本：错误日志 + 相关代码行 + 静态发现。
    model_text = error_log + "\n" + code_line + "\n" + " ".join(str(f.get("rule", "")) for f in findings)
    # ↓ 特征。
    features = features_from_text(model_text)
    # ↓ 模型推理。
    if PREDICTOR:
        probs = PREDICTOR.predict_proba(features)
        category = max(probs, key=probs.get)
        confidence = probs[category]
        tree_path = PREDICTOR.path(features)
    else:
        # ↓ 降级。
        category = rule_category(model_text)
        probs = {category: 1.0}
        confidence = 0.6
        tree_path = []
    # ↓ 如果静态分析给出了明确的语法/名字/越界问题，允许覆盖模型结果（规则优先保证安全）。
    override = None
    # ↓ 语法。
    if any(f["rule"] == "syntax" for f in findings):
        override = "syntax"
    # ↓ 越界。
    elif any(f["rule"] == "off-by-one" for f in findings):
        override = "index"
    # ↓ 名字。
    elif any(f["rule"] == "undefined-name" for f in findings):
        override = "name"
    # ↓ 覆盖。
    if override and override != category:
        category = override
        confidence = max(confidence, 0.72)
    # ↓ 生成提示。
    hints = build_hints(category, line_no)
    # ↓ 知识子图。
    concepts = concept_subgraph(category)
    # ↓ 解释。
    explanation = make_explanation(category, line_no, code_line)
    # ↓ 组装分析结果。
    analysis = {
        "exception": parsed["exception"],
        "message": parsed["message"],
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, {"en": category, "zh": category}),
        "confidence": round(float(confidence), 3),
        "probabilities": probs,
        "line_no": line_no,
        "code_line": code_line,
        "findings": findings,
        "hints": hints,
        "tree_path": tree_path,
        "concepts": concepts,
        "explanation": explanation,
    }
    # ↓ 会话标题：优先异常摘要。
    title = (parsed["exception"] + ": " + parsed["message"]) if parsed["exception"] else (
            parsed["message"] or "Code review")
    # ↓ 截断标题。
    title = title[:120]
    # ↓ 写会话。
    session_id = db.execute(
        "INSERT INTO tutor_sessions(user_id, language, code, error_log, category, confidence, line_no, resolved, analysis_json, created_at) VALUES(?,?,?,?,?,?,?,0,?,?)",
        (g.user["id"], language, code, error_log, category, float(confidence), line_no,
         json.dumps(analysis, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 写学生消息。
    db.execute(
        "INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
        (session_id, "user", (error_log or "Here is my code, it does not work as expected.")[:2000], db.now_iso()),
    )
    # ↓ 写导师首条消息（第一级提示）。
    first_hint = hints[0]["zh"] if locale == "zh" else hints[0]["en"]
    # ↓ 插入。
    db.execute(
        "INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
        (session_id, "tutor", first_hint, db.now_iso()),
    )
    # ↓ 审计。
    db.write_audit("tutor.analyze", f"session={session_id} category={category}")
    # ↓ 返回。
    return jsonify(
        {"ok": True, "session_id": session_id, "title": title, "analysis": analysis, "created_at": db.now_iso()})


@bp.get("/sessions")
@login_required
def list_sessions():
    """列出当前用户的会话（管理员可加 all=1 查看全部）。"""
    # ↓ 管理员且请求 all。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询。
    if show_all:
        rows = db.query("SELECT * FROM tutor_sessions ORDER BY id DESC LIMIT 100")
    else:
        rows = db.query("SELECT * FROM tutor_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    # ↓ 组装轻量列表（不返回完整代码，减小响应）。
    items = [{
        "id": r["id"],
        "title": (CATEGORY_LABELS.get(r["category"], {}).get("en", r["category"]) + " · line " + str(r["line_no"])) if
        r["line_no"] else CATEGORY_LABELS.get(r["category"], {}).get("en", r["category"]),
        "category": r["category"],
        "confidence": r["confidence"],
        "resolved": bool(r["resolved"]),
        "created_at": r["created_at"],
        "language": r["language"],
    } for r in rows]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/sessions/<int:session_id>")
@login_required
def get_session(session_id: int):
    """返回单个会话的完整内容与消息。"""
    # ↓ 读取并校验。
    row = _owned_session(session_id)
    # ↓ 不存在或无权。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 消息。
    messages = db.query("SELECT id, role, content, created_at FROM tutor_messages WHERE session_id = ? ORDER BY id",
                        (session_id,))
    # ↓ 返回。
    return jsonify({"ok": True, "session": _session_payload(row), "messages": messages})


@bp.post("/sessions/<int:session_id>/messages")
@login_required
def post_message(session_id: int):
    """继续对话：根据提示级别逐步升级，不直接给答案。"""
    # ↓ 校验归属。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 内容。
    content = str((request.get_json(silent=True) or {}).get("content", "")).strip()[:2000]
    # ↓ 界面语言。
    body = request.get_json(silent=True) or {}
    # ↓ 读取。
    locale = "zh" if body.get("locale") == "zh" else "en"
    # ↓ 空内容。
    if not content:
        return jsonify({"ok": False, "error": "empty", "message": "Message is empty."}), 400
    # ↓ 保存用户消息。
    db.execute(
        "INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
        (session_id, "user", content, db.now_iso()),
    )
    # ↓ 解析分析结果。
    try:
        analysis = json.loads(row["analysis_json"] or "{}")
    except Exception:
        analysis = {}
    # ↓ 当前会话已有的导师消息数量，用来决定提示级别。
    tutor_count = \
        db.query("SELECT COUNT(*) AS c FROM tutor_messages WHERE session_id = ? AND role='tutor'", (session_id,),
                 one=True)[
            "c"]
    # ↓ 提示列表。
    hints = analysis.get("hints") or build_hints(row["category"], row["line_no"])
    # ↓ 级别索引（最多第三级）。
    level = min(len(hints) - 1, int(tutor_count))
    # ↓ 检测“直接要答案”的请求。
    asks_answer = bool(re.search(r"(答案|answer|直接给|just tell me|give me the code)", content, re.IGNORECASE))
    # ↓ 生成回复。
    if asks_answer:
        # ↓ 教学式拒绝（按界面语言）。
        if locale == "zh":
            # ↓ 中文。
            reply = "我不会直接给出完整代码，因为自己改出来才是真正学会。我们先走一步：\n\n" + hints[level]["zh"]
        else:
            # ↓ 英文。
            reply = ("I will not hand over the full solution, because you learn more by fixing it yourself. "
                     "Let us take one concrete step instead:\n\n" + hints[level]["en"])
    else:
        # ↓ 结合检索给出解释。
        result = BRAIN.answer(content + " " + row["category"], style="teaching")
        # ↓ 按语言组织回复。
        if locale == "zh":
            # ↓ 中文：以问题引导为主，避免整段英文。
            reply = "先抓住一个关键点：\n\n" + hints[level]["zh"]
        else:
            # ↓ 英文：检索解释 + 当前级别提示。
            reply = result["answer"] + "\n\n" + hints[level]["en"]
        # ↓ 第三级之后建议复盘。
        if level >= len(hints) - 1:
            reply += ("\n\n改好后，请用自己的话解释为什么这样改；能讲清楚才算真正掌握。"
                      if locale == "zh" else
                      "\n\nOnce it works, explain out loud why the fix works. If you can explain it, you own it.")
    # ↓ 保存导师回复。
    db.execute(
        "INSERT INTO tutor_messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
        (session_id, "tutor", reply, db.now_iso()),
    )
    # ↓ 返回。
    return jsonify({"ok": True, "reply": reply, "level": level + 1})


@bp.post("/sessions/<int:session_id>/resolve")
@login_required
def resolve_session(session_id: int):
    """标记会话已解决。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 更新。
    db.execute("UPDATE tutor_sessions SET resolved = 1 WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("tutor.resolve", f"session={session_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.delete("/sessions/<int:session_id>")
@login_required
def delete_session(session_id: int):
    """删除会话及其消息。"""
    # ↓ 校验。
    row = _owned_session(session_id)
    # ↓ 不存在。
    if not row:
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 删除消息。
    db.execute("DELETE FROM tutor_messages WHERE session_id = ?", (session_id,))
    # ↓ 删除会话。
    db.execute("DELETE FROM tutor_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("tutor.delete", f"session={session_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/knowledge")
@login_required
def knowledge():
    """返回概念知识图谱；可用 focus 参数指定中心概念。"""
    # ↓ 中心。
    focus = str(request.args.get("focus", "")).strip()
    # ↓ 有中心则取子图。
    if focus:
        # ↓ 子图。
        sub = KG.subgraph(focus, depth=1)
        # ↓ 返回。
        return jsonify({"ok": True, **sub})
    # ↓ 全图。
    return jsonify({
        "ok": True,
        "nodes": [{"id": n, **attrs} for n, attrs in KG.nodes.items()],
        "edges": [{"source": s, "target": t, "relation": r, "weight": w} for s, lst in KG.edges.items() for t, r, w in
                  lst],
    })


@bp.get("/insights")
@login_required
def insights():
    """返回当前用户的学习统计。"""
    # ↓ 分类统计。
    rows = db.query(
        "SELECT category, COUNT(*) AS c, SUM(resolved) AS solved FROM tutor_sessions WHERE user_id = ? GROUP BY category ORDER BY c DESC",
        (g.user["id"],),
    )
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM tutor_sessions WHERE user_id = ?", (g.user["id"],), one=True)["c"]
    # ↓ 已解决。
    solved = \
        db.query("SELECT COUNT(*) AS c FROM tutor_sessions WHERE user_id = ? AND resolved = 1", (g.user["id"],),
                 one=True)[
            "c"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "solved": solved,
        "by_category": [{"category": r["category"],
                         "label": CATEGORY_LABELS.get(r["category"], {"en": r["category"], "zh": r["category"]}),
                         "count": r["c"], "solved": r["solved"] or 0} for r in rows],
        "model": {"accuracy": MODEL_ACCURACY, "features": len(FEATURES), "labels": len(LABELS)},
    })


@bp.get("/model")
@login_required
def model_info():
    """返回模型信息与评估指标，便于报告与答辩展示。"""
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "name": "error-type decision tree",
        "accuracy": MODEL_ACCURACY,
        "samples": MODEL.get("samples", 0),
        "features": FEATURES,
        "labels": LABELS,
        "meta": MODEL_META,
    })


@bp.get("/samples")
@login_required
def samples():
    """返回内置示例，方便老师一键体验。"""
    # ↓ 示例列表。
    items = [
        {
            "key": "indent",
            "label": {"en": "Indentation", "zh": "缩进错误"},
            "code": "def greet(name):\nprint('Hello', name)\n\ngreet('Ada')",
            "error_log": "  File \"main.py\", line 2\n    print('Hello', name)\n    ^\nIndentationError: expected an indented block after function definition on line 1",
        },
        {
            "key": "name",
            "label": {"en": "Undefined name", "zh": "名字未定义"},
            "code": "def total_price(prices):\n    total = 0\n    for p in prices:\n        totl += p\n    return total\n\nprint(total_price([3, 5]))",
            "error_log": "Traceback (most recent call last):\n  File \"main.py\", line 4, in total_price\n    totl += p\nNameError: name 'totl' is not defined. Did you mean: 'total'?",
        },
        {
            "key": "index",
            "label": {"en": "Index out of range", "zh": "下标越界"},
            "code": "nums = [10, 20, 30]\nfor i in range(len(nums) + 1):\n    print(nums[i])",
            "error_log": "Traceback (most recent call last):\n  File \"main.py\", line 3, in <module>\n    print(nums[i])\nIndexError: list index out of range",
        },
        {
            "key": "type",
            "label": {"en": "Type mismatch", "zh": "类型不匹配"},
            "code": "age = input('Age: ')\nnext_year = age + 1\nprint(next_year)",
            "error_log": "Traceback (most recent call last):\n  File \"main.py\", line 2, in <module>\n    next_year = age + 1\nTypeError: unsupported operand type(s) for +: 'str' and 'int'",
        },
    ]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：所有用户的使用情况。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        return jsonify({"ok": False, "error": "forbidden"}), 403
    # ↓ 分类统计。
    rows = db.query("SELECT category, COUNT(*) AS c FROM tutor_sessions GROUP BY category ORDER BY c DESC")
    # ↓ 用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM tutor_sessions", one=True)["c"]
    # ↓ 总会话。
    total = db.query("SELECT COUNT(*) AS c FROM tutor_sessions", one=True)["c"]
    # ↓ 最近会话。
    recent = db.query(
        "SELECT s.id, s.category, s.confidence, s.resolved, s.created_at, u.username FROM tutor_sessions s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": total,
        "active_users": users,
        "by_category": [{"category": r["category"], "count": r["c"]} for r in rows],
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载。
    app.register_blueprint(bp)
