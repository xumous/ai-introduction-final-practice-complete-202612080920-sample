# -*- coding: utf-8 -*-
"""
train_code_tutor.py —— 训练“错误类型分类器”（决策树）并保存权重。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_code_tutor.py

为什么在构建期训练：
1. 课程要求模型事先训练好，运行时只做推理，启动更快；
2. 训练数据由错误模板合成，覆盖 11 类常见 Python 错误，可复现；
3. 决策树可以完整导出为 JSON，运行时与前端都能展示“判断路径”，满足可解释性。

生成的模型文件：
- models/error_tree.json   决策树结构、特征名、类别、准确率
- models/error_meta.json   训练配置与混淆矩阵
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 保存模型。
import os  # ↑ 路径。
import random  # ↑ 生成合成数据。
import sys  # ↑ 修改导入路径。

# ↓ 把项目根目录加入 sys.path，保证能导入 app.core。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算。

from app.core.ml import DecisionTree, accuracy, confusion_matrix  # noqa: E402  ↑ 训练与评估。

# ↓ 特征名：每个特征对应错误文本中的一个可解释信号。
FEATURES = [
    "syntax_keyword", "indent_keyword", "name_keyword", "type_keyword", "index_keyword",
    "key_keyword", "attribute_keyword", "value_keyword", "import_keyword", "zero_keyword",
    "colon_hint", "paren_hint", "quote_hint", "none_hint",
]

# ↓ 类别标签。
LABELS = [
    "syntax", "indentation", "name", "type", "index", "key", "attribute",
    "value", "import", "zero_division", "logic",
]

# ↓ 每类错误的模板：用于合成训练样本，文本中带有与特征一致的信号。
TEMPLATES = {
    "syntax": [
        "SyntaxError: invalid syntax on line {line}. expected ':' after if condition",
        "SyntaxError: unmatched '(' in function call at line {line}",
        "SyntaxError: unterminated string literal (detected at line {line}) missing quote",
        "SyntaxError: cannot assign to literal, check comparison operator",
    ],
    "indentation": [
        "IndentationError: expected an indented block after 'if' statement on line {line}",
        "IndentationError: unexpected indent at line {line}; block indentation is inconsistent",
        "TabError: inconsistent use of tabs and spaces in indentation near line {line}",
    ],
    "name": [
        "NameError: name 'total' is not defined. Did you mean: 'totals'?",
        "NameError: name 'result' is not defined at line {line}",
        "UnboundLocalError: cannot access local variable 'count' where it is not associated with a value",
    ],
    "type": [
        "TypeError: unsupported operand type(s) for +: 'int' and 'str' on line {line}",
        "TypeError: object of type 'NoneType' has no len()",
        "TypeError: can only concatenate str (not \"int\") to str",
    ],
    "index": [
        "IndexError: list index out of range at line {line}, list has length 5",
        "IndexError: string index out of range while iterating with index",
    ],
    "key": [
        "KeyError: 'score' missing key in dictionary at line {line}",
        "KeyError: 'name' when reading student record",
    ],
    "attribute": [
        "AttributeError: 'NoneType' object has no attribute 'append' at line {line}",
        "AttributeError: 'str' object has no attribute 'items'",
        "AttributeError: 'list' object has no attribute 'keys'",
    ],
    "value": [
        "ValueError: invalid literal for int() with base 10: 'abc' at line {line}",
        "ValueError: too many values to unpack (expected 2)",
        "ValueError: math domain error",
    ],
    "import": [
        "ModuleNotFoundError: No module named 'numpy' at line {line}",
        "ImportError: cannot import name 'sqrt' from 'math'",
        "ModuleNotFoundError: No module named 'pandas.core'",
    ],
    "zero_division": [
        "ZeroDivisionError: division by zero at line {line}",
        "ZeroDivisionError: float division by zero in average calculation",
        "ZeroDivisionError: integer modulo by zero",
    ],
    "logic": [
        "The program runs but prints the wrong total. No exception, expected 10 but got 9.",
        "The loop stops one item early; the output is missing the last element.",
        "No error message, but the average is incorrect because the count is wrong.",
    ],
}


def text_to_features(text: str) -> list[float]:
    """把错误文本转换为 14 维数值特征。

    为什么用关键词特征而不是直接用文本：
    1. 决策树只能处理数值，关键词计数是最直接的转换；
    2. 每个特征都能被解释，前端可以说明“为什么判为缩进错误”；
    3. 对未见过的错误文本也有鲁棒性（只要关键词出现）。
    """
    # ↓ 统一小写。
    low = (text or "").lower()
    # ↓ 逐个信号判断。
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


def build_dataset(samples_per_class: int = 60, seed: int = 7):
    """合成训练集。

    做法：对每个类别随机挑选模板并填入随机行号，再计算特征。
    这样既能覆盖关键词组合，又能避免模型死记某一条文本。
    """
    # ↓ 固定随机种子。
    rng = random.Random(seed)
    # ↓ 特征与标签。
    X, y = [], []
    # ↓ 逐类别。
    for label in LABELS:
        # ↓ 模板。
        templates = TEMPLATES[label]
        # ↓ 生成指定数量。
        for _ in range(samples_per_class):
            # ↓ 随机模板与行号。
            text = rng.choice(templates).format(line=rng.randint(1, 120))
            # ↓ 追加。
            X.append(text_to_features(text))
            # ↓ 标签。
            y.append(LABELS.index(label))
    # ↓ 转数组。
    return np.asarray(X, dtype=np.float64), np.asarray(y, dtype=int)


def main() -> int:
    """训练并保存模型。"""
    # ↓ 生成数据。
    X, y = build_dataset()
    # ↓ 训练决策树：深度 10 足以区分 11 类，同时保持可解释。
    tree = DecisionTree(max_depth=10, min_samples=1)
    # ↓ 拟合。
    tree.fit(X, y)
    # ↓ 训练集准确率（数据由规则生成，理应接近 1）。
    acc = accuracy(y, tree.predict(X))
    # ↓ 混淆矩阵。
    cm = confusion_matrix(y, tree.predict(X), labels=list(range(len(LABELS))))
    # ↓ 输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保存在。
    os.makedirs(out_dir, exist_ok=True)
    # ↓ 模型 JSON：包含特征、类别、树结构与评估。
    payload = {
        "features": FEATURES,
        "labels": LABELS,
        "tree": tree.export(),
        "accuracy": round(float(acc), 4),
        "samples": int(len(y)),
        "seed": 7,
        "note": "Synthetic training data generated from error templates; deterministic and reproducible.",
    }
    # ↓ 写文件。
    with open(os.path.join(out_dir, "error_tree.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 元数据。
    meta = {
        "accuracy": round(float(acc), 4),
        "confusion_matrix": cm.tolist(),
        "labels": LABELS,
        "feature_importance": [round(float(v), 4) for v in
                               (tree.importance.tolist() if tree.importance is not None else [])],
    }
    # ↓ 写入。
    with open(os.path.join(out_dir, "error_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    # ↓ 控制台输出。
    print("trained decision tree:", "accuracy=", round(float(acc), 4), "samples=", len(y))
    print("saved:", os.path.join(out_dir, "error_tree.json"))
    # ↓ 成功。
    return 0


if __name__ == "__main__":
    # ↓ 执行。
    sys.exit(main())
