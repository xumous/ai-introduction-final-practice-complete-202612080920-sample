# -*- coding: utf-8 -*-
# ↑ 文件编码声明：脚本中包含大量中文注释与中文合成语料，必须用 UTF-8 保存。
"""
train_prompt.py —— 训练 PromptSmith 的提示词质量评估模型与字符级语言模型。

运行方式（在项目根目录执行）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_prompt.py

训练内容：
1. 提示词质量回归：用可解释的合成数据训练 5 个 Ridge 回归器，
   分别预测总分 overall 与四个子分 clarity / specificity / constraints / context；
2. 质量等级分类：用 CART 决策树把总分映射到 weak / fair / good / excellent 四档，
   并导出完整树结构，运行时可以展示判断路径；
3. 字符级 n-gram：在 data_seed/corpus.json 上训练 3-gram，
   计算留出困惑度并保存生成样例，供前端“离线执行预览”使用。

为什么在构建期训练：
- 课程要求运行时完全离线，不能在线调用云端模型；
- 训练脚本与固定随机种子保证结果可复现，老师可以重新运行得到同样的指标；
- 模型很小，EXE 启动时只做加载与矩阵乘法，响应时间在毫秒级。

合成数据的诚实说明：
- 训练标签不是人工标注的“黄金分数”，而是由一套公开的评分规则（rubric）计算得到；
- 规则把“是否写了角色、上下文、约束、格式、示例、验收”等信号线性组合，
  再叠加少量交互项与高斯噪声，模拟真实评审中的不一致；
- 因此回归模型学到的是“这套评分规则的快速近似”，不是人类偏好的绝对真值。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期求值开销。

import json  # ↑ 读写 JSON：模型权重、语料、示例检查。
import math  # ↑ 对数、平方根：特征归一化与困惑度。
import os  # ↑ 路径拼接：定位项目根、models、data_seed。
import random  # ↑ 合成数据采样：固定种子保证可复现。
import re  # ↑ 正则：抽取数字、引号、结构化线索。
import sys  # ↑ 修改 sys.path，保证能导入 app.core。
from datetime import datetime, timezone  # ↑ 记录训练时间，便于模型卡片展示。

# ↓ 项目根目录：本文件位于 <根>/ml/train_prompt.py，上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录插入模块搜索路径首位，这样 `import app.core` 一定能找到本项目代码。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算：标准化、矩阵乘法、误差统计。

from app.core.ml import DecisionTree, Ridge, accuracy, confusion_matrix, standardize  # noqa: E402  ↑ 复用平台已测试的算法实现。
from app.core.nlp import CharNGram  # noqa: E402  ↑ 字符级 n-gram 语言模型。

# ============================================================
# 一、特征定义：运行时 domain.py 必须使用完全相同的顺序与算法
# ============================================================

# ↓ 18 维特征名。顺序就是模型输入向量的顺序，任何改动都必须同步 domain.py 与前端说明。
FEATURE_NAMES = [
    "length",  # 文本长度（对数归一化）
    "words",  # 词/字数量（归一化）
    "sentences",  # 句子数量（归一化）
    "unique_ratio",  # 词汇丰富度：不同词数 / 总词数
    "numbers",  # 具体数字的数量（归一化）
    "quotes",  # 引号/反引号包裹的具体值数量
    "specific_terms",  # 具体技术/领域术语数量
    "constraints",  # 约束线索：必须、只能、不超过、do not…
    "format",  # 格式线索：Markdown、JSON、表格、代码块…
    "examples",  # 示例线索：for example、示例、输入输出…
    "role",  # 角色线索：you are、act as、你是一名…
    "audience",  # 受众线索：beginner、读者、面向…
    "context",  # 上下文线索：background、背景、已知…
    "success",  # 验收线索：test、acceptance、验收、通过…
    "structure",  # 结构化排版：标题、列表、编号
    "imperatives",  # 明确任务动词：write、summarize、写、生成…
    "ambiguity",  # 模糊词：something、一些、大概…（越高越差）
    "filler",  # 客套/填充词：please、帮我、谢谢…（越高越差）
]

# ↓ 回归目标：总分 + 四个可解释子分。前端雷达图直接使用这四个子分。
TARGETS = ["overall", "clarity", "specificity", "constraints", "context"]

# ↓ 质量等级标签：按总分区间划分，供决策树分类与界面展示。
BAND_LABELS = ["weak", "fair", "good", "excellent"]

# ↓ 具体术语表：命中即说明提示词提到了可检查的对象，而不是空泛形容词。
SPECIFIC_TERMS = [
    "python", "javascript", "typescript", "java", "c++", "sql", "json", "yaml", "csv", "xml",
    "html", "css", "react", "vue", "flask", "django", "fastapi", "numpy", "pandas", "pytorch",
    "tensorflow", "docker", "kubernetes", "aws", "git", "linux", "api", "http", "rest", "webhook",
    "markdown", "pytest", "unittest", "excel", "spreadsheet", "database", "redis", "postgres",
    "机器学习", "深度学习", "提示词", "正则化", "回归", "分类", "数据集", "准确率", "召回率",
    "接口", "数据库", "表格", "公式", "算法", "测试", "报告", "合同", "简历", "发票",
]

# ↓ 约束线索：出现这些词通常意味着作者写了硬性边界。
CONSTRAINT_CUES = [
    "must", "only", "at most", "at least", "no more", "no less", "do not", "don't", "without",
    "limit", "under", "within", "maximum", "minimum", "cannot", "avoid", "keep",
    "必须", "只能", "不要", "不得", "不超过", "至少", "禁止", "限制", "不能", "避免", "保留",
]

# ↓ 格式线索：出现这些词说明作者指定了输出形状。
FORMAT_CUES = [
    "markdown", "json", "yaml", "csv", "xml", "table", "bullet", "bullets", "list", "code block",
    "sections", "heading", "paragraph", "format", "schema", "columns",
    "输出格式", "表格", "列表", "分点", "代码块", "章节", "小标题", "格式", "字段", "列",
]

# ↓ 示例线索：出现这些词说明作者给了样例或类比。
EXAMPLE_CUES = [
    "for example", "e.g.", "example", "sample input", "sample output", "such as", "here is an example",
    "示例", "例如", "举个例子", "样例", "输入：", "输出：", "比如",
]

# ↓ 角色线索：出现这些词说明作者指定了模型身份或专业标准。
ROLE_CUES = [
    "you are", "you're a", "act as", "as a", "role", "pretend", "imagine you are",
    "你是一名", "你是一位", "你是一个", "扮演", "作为一位", "充当", "你的角色",
]

# ↓ 受众线索：出现这些词说明作者指定了读者。
AUDIENCE_CUES = [
    "beginner", "expert", "audience", "reader", "customer", "student", "manager", "executive",
    "non-technical", "for a", "for my",
    "面向", "读者", "初学者", "非技术", "受众", "给学生", "客户", "管理者", "小白", "外行",
]

# ↓ 上下文线索：出现这些词说明作者补了背景或数据。
CONTEXT_CUES = [
    "context", "background", "given", "here is", "below is", "we have", "currently", "our team",
    "the data", "the table", "the code", "scenario",
    "背景", "上下文", "已知", "目前", "如下", "我们", "团队", "数据是", "情况是", "场景",
]

# ↓ 验收线索：出现这些词说明作者写了判定标准。
SUCCESS_CUES = [
    "success", "acceptance", "should", "expect", "verify", "test", "tests", "criteria", "pass",
    "check", "assert", "runnable",
    "验收", "标准", "应该", "确保", "通过测试", "期望", "检查", "断言", "可运行", "合格",
]

# ↓ 任务动词：出现这些词说明作者用了明确动作，而不是只说“帮我看看”。
IMPERATIVE_CUES = [
    "write", "create", "generate", "explain", "summarize", "summarise", "translate", "analyze",
    "analyse", "extract", "classify", "compare", "list", "fix", "debug", "design", "review",
    "rewrite", "convert", "transform", "evaluate", "teach", "brainstorm",
    "写", "生成", "解释", "总结", "翻译", "分析", "提取", "分类", "比较", "列出", "修复",
    "调试", "设计", "评审", "改写", "转换", "评估", "讲解", "头脑风暴", "优化",
]

# ↓ 模糊词：这些词把具体需求变成“你自己猜”，是低质量提示词最强的信号。
AMBIGUITY_CUES = [
    "something", "stuff", "etc", "some", "a few", "maybe", "whatever", "nice", "good", "better",
    "anything", "properly", "appropriately", "reasonable",
    "随便", "一些", "之类", "大概", "帮我", "一下", "搞", "弄", "点", "某个", "合适的",
    "好一点", "差不多", "优化下", "看着办", "你懂的",
]

# ↓ 填充/客套词：它们不携带任务信息，数量多说明提示词更口语化、信息密度更低。
FILLER_CUES = [
    "please", "help me", "i want", "i need", "can you", "could you", "just", "kindly", "thanks",
    "thank you",
    "请", "帮忙", "我想要", "我需要", "能不能", "可以吗", "谢谢", "辛苦", "拜托",
]

# ↓ 中文检测：只要出现汉字，就认为文本包含中文，用于语言选择。
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _hit_count(low: str, cues: list[str]) -> int:
    """统计提示词命中多少个不同线索词。

    为什么用“不同线索数”而不是出现次数：
    重复写十遍“必须”并不比写一次更清晰；覆盖更多维度才代表更完整的规格。
    """
    # ↓ 逐个线索做子串匹配，命中即计数 1；Python 的 in 对中英文都适用。
    return sum(1 for cue in cues if cue in low)


def featurize(text: str) -> list[float]:
    """把一段提示词转换为 18 维数值特征。

    这个函数是训练与推理的“契约”：domain.py 中有一份逐行相同的实现，
    任何修改都必须两边同步，否则模型输入分布会漂移。
    """
    # ↓ 空值保护并去掉首尾空白，避免 None 进入正则导致异常。
    raw = (text or "").strip()
    # ↓ 小写副本用于英文线索匹配；中文不受影响。
    low = raw.lower()
    # ↓ 字符数：长度是最基础的信号，但直接用字符数会让长文本压过一切，所以后面取对数。
    chars = len(raw)
    # ↓ 英文单词与中文单字都算一个 token，兼顾中英文混合输入。
    tokens = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", raw)
    # ↓ token 总数，至少为 1，避免后面除零。
    n_tokens = max(1, len(tokens))
    # ↓ 句子切分：中英文句末标点与换行都视为边界。
    sentences = [s for s in re.split(r"[.!?。！？\n]+", raw) if s.strip()]
    # ↓ 句子数至少为 1：没有标点的长句仍然是一句，这本身会拉低清晰度。
    n_sentences = max(1, len(sentences))
    # ↓ 词汇丰富度：不同 token 数 / 总 token 数；重复堆砌会降低该值。
    unique_ratio = len({t.lower() for t in tokens}) / n_tokens
    # ↓ 具体数字：匹配整数或小数，例如 3、200、0.75。
    digits = len(re.findall(r"\b\d+(?:\.\d+)?\b", raw))
    # ↓ 引号包裹的具体值：反引号、英文双引号、中文双引号都算。
    quoted = len(re.findall(r"`[^`\n]{1,80}`|\"[^\"\n]{1,80}\"|“[^”\n]{1,80}”", raw))
    # ↓ 具体术语命中数：技术栈、数据结构、任务对象等。
    terms = sum(1 for word in SPECIFIC_TERMS if word in low)
    # ↓ 行内代码是“具体值”的强信号，单独统计并限制上限，避免一个长代码块刷分。
    inline_code = min(4, len(re.findall(r"`[^`\n]+`", raw)))
    # ↓ 约束、格式、示例、角色、受众、上下文、验收、任务动词、模糊词、填充词分别统计。
    constraints = _hit_count(low, CONSTRAINT_CUES)
    # ↓ 格式线索数量。
    formats = _hit_count(low, FORMAT_CUES)
    # ↓ 示例线索数量。
    examples = _hit_count(low, EXAMPLE_CUES)
    # ↓ 角色线索数量。
    role = _hit_count(low, ROLE_CUES)
    # ↓ 受众线索数量。
    audience = _hit_count(low, AUDIENCE_CUES)
    # ↓ 上下文线索数量。
    context = _hit_count(low, CONTEXT_CUES)
    # ↓ 验收线索数量。
    success = _hit_count(low, SUCCESS_CUES)
    # ↓ 任务动词数量。
    imperatives = _hit_count(low, IMPERATIVE_CUES)
    # ↓ 模糊词数量。
    ambiguity = _hit_count(low, AMBIGUITY_CUES)
    # ↓ 填充词数量。
    filler = _hit_count(low, FILLER_CUES)
    # ↓ 结构化排版：统计以 -、*、# 或 1. 开头的行，代表作者主动分了层次。
    structure = len(re.findall(r"(?m)^\s*(?:[-*#]|\d+[.)])\s+", raw))
    # ↓ 把上述计数压缩到 0-1 区间；饱和函数避免“越多越好”变成灌水竞赛。
    features = [
        min(1.0, math.log1p(chars) / 5.6),  # 长度：约 270 字符时接近 1
        min(1.0, n_tokens / 90.0),  # 词数：90 个 token 封顶
        min(1.0, n_sentences / 6.0),  # 句子数：6 句封顶
        min(1.0, unique_ratio),  # 丰富度本身就在 0-1
        min(1.0, digits / 4.0),  # 4 个具体数字封顶
        min(1.0, quoted / 3.0),  # 3 个引号具体值封顶
        min(1.0, (terms + inline_code) / 5.0),  # 5 个具体术语/代码片段封顶
        min(1.0, constraints / 4.0),  # 4 条约束封顶
        min(1.0, formats / 3.0),  # 3 条格式线索封顶
        min(1.0, examples / 3.0),  # 3 条示例线索封顶
        1.0 if role else 0.0,  # 角色：有/无
        1.0 if audience else 0.0,  # 受众：有/无
        1.0 if context else 0.0,  # 上下文：有/无
        1.0 if success else 0.0,  # 验收：有/无
        min(1.0, structure / 4.0),  # 4 行结构化排版封顶
        min(1.0, imperatives / 3.0),  # 3 个明确任务动词封顶
        min(1.0, ambiguity / 4.0),  # 模糊词：4 个封顶（负向特征）
        min(1.0, filler / 3.0),  # 填充词：3 个封顶（负向特征）
    ]
    # ↓ 返回与 FEATURE_NAMES 一一对应的向量。
    return features


# ============================================================
# 二、合成训练数据：模板片段 + 行业规则评分
# ============================================================

# ↓ 模糊开头（英文）：故意用口语化、缺少宾语的说法，模拟真实用户的“一句需求”。
OPENERS_EN = [
    "write me some code",
    "can you summarize this",
    "translate this for me",
    "analyze this data",
    "help me with my project",
    "give me some ideas",
    "explain this to me",
    "write something about our product",
    "fix this error",
    "review this document",
    "extract the info from these emails",
    "make this better",
]

# ↓ 模糊开头（中文）：与英文一一对应，保证中英文特征分布接近。
OPENERS_ZH = [
    "帮我写个代码",
    "总结一下这个文档",
    "把这段翻译一下",
    "分析一下这个数据",
    "帮我弄一下这个项目",
    "给我点想法",
    "讲讲这个概念",
    "写一个产品文案",
    "这个报错怎么修",
    "评审一下这个方案",
    "提取一下这些邮件里的信息",
    "帮我优化一下",
]

# ↓ 中等具体的开头：比模糊开头多了一个对象，但通常仍缺约束与格式。
DETAIL_OPENERS_EN = [
    "Write a Python function `parse_date(text)` that returns an ISO date or None.",
    "Summarize the customer interview notes into decisions and open questions.",
    "Translate the release note from English into Simplified Chinese.",
    "Compare monthly revenue for the last 12 months and recommend one action.",
    "Extract invoice fields from the email thread below.",
    "Explain ridge regression to a second-year student.",
    "Review this onboarding plan against our quality checklist.",
    "Convert the CSV export into a JSON array of order records.",
]

# ↓ 中等具体开头（中文）。
DETAIL_OPENERS_ZH = [
    "请写一个 Python 函数 `parse_date(text)`，返回 ISO 日期，解析失败返回 None。",
    "把客户访谈记录总结成决策与未决问题。",
    "把发布说明从英文翻译成简体中文。",
    "对比最近 12 个月的收入并给出一个行动建议。",
    "从下面的邮件中提取发票字段。",
    "向大二学生讲解岭回归。",
    "按质量清单评审这份新用户引导方案。",
    "把 CSV 导出转换成订单记录的 JSON 数组。",
]

# ↓ 角色片段：携带专业标准，而不是“你是一个有用的助手”。
ROLES_EN = [
    "You are a senior Python engineer who writes tested code.",
    "Act as a data analyst who states assumptions and confidence.",
    "You are an experienced editor who never invents facts.",
    "You are a professional translator and native speaker of the target language.",
    "Act as a strict reviewer with a named rubric.",
]

# ↓ 角色片段（中文）。
ROLES_ZH = [
    "你是一名写测试的资深 Python 工程师。",
    "你是一名会明确写出假设与置信度的数据分析师。",
    "你是一名绝不编造事实的资深编辑。",
    "你是一名目标语言为母语的专业译者。",
    "你是一名使用明确评分表的严格评审者。",
]

# ↓ 任务细节：包含具体输入、输出、边界条件，直接提升 specificity 特征。
TASKS_EN = [
    "Input: `[[1,3],[2,6],[8,10]]`; output: `[[1,6],[8,10]]`; handle empty input and reversed pairs.",
    "The table has columns month, revenue, units and returns for 12 months.",
    "Return the top 3 causes with one verification step for each.",
    "Use the exact product names `Ledger Pro` and `QuickPay`.",
    "Keep the original paragraph order and all numbers.",
    "Flag every row where `amount` is missing or negative.",
]

# ↓ 任务细节（中文）。
TASKS_ZH = [
    "输入：`[[1,3],[2,6],[8,10]]`；输出：`[[1,6],[8,10]]`；处理空输入与首尾颠倒的区间。",
    "表格包含 12 个月的列：月份、收入、销量、退货。",
    "给出最可能的 3 个原因，并为每个原因写一步验证方法。",
    "产品名必须使用 `Ledger Pro` 与 `QuickPay`。",
    "保持原有段落顺序与所有数字不变。",
    "标出所有 `amount` 缺失或为负数的行。",
]

# ↓ 上下文片段：补足模型无法推断的背景。
CONTEXTS_EN = [
    "Background: we are a 5-person startup selling a budgeting app to university students.",
    "Here is the data: (paste the CSV export).",
    "Context: this prompt will be used by a non-technical support team.",
    "The previous decision was to delay the launch until March.",
]

# ↓ 上下文片段（中文）。
CONTEXTS_ZH = [
    "背景：我们是一个 5 人团队，面向大学生销售记账应用。",
    "数据如下：（粘贴 CSV 导出）。",
    "上下文：这条提示词会交给非技术支持团队使用。",
    "上一次的决策是把发布时间推迟到三月。",
]

# ↓ 约束片段。
CONSTRAINTS_EN = [
    "Must use the Python standard library only; no third-party packages.",
    "Output must be under 200 words.",
    "Do not invent numbers or cite sources that do not exist.",
    "Keep API names in English and code identifiers unchanged.",
    "At most 5 bullet points; each bullet under 20 words.",
]

# ↓ 约束片段（中文）。
CONSTRAINTS_ZH = [
    "只能使用 Python 标准库，不得引入第三方包。",
    "输出不超过 200 字。",
    "不得编造数字，也不得引用不存在的来源。",
    "API 名称保留英文，代码标识符不得改动。",
    "最多 5 条要点，每条不超过 20 字。",
]

# ↓ 格式片段。
FORMATS_EN = [
    "Return Markdown with headings: Summary, Evidence, Next steps.",
    "Return valid JSON with keys `id`, `label`, `confidence`; no markdown fence.",
    "Output a table with columns: issue, severity, evidence, fix.",
    "Return one Python code block followed by three bullet points.",
    "Write exactly three paragraphs, no headings.",
]

# ↓ 格式片段（中文）。
FORMATS_ZH = [
    "输出 Markdown，包含小标题：摘要、证据、下一步。",
    "输出合法 JSON，键为 `id`、`label`、`confidence`，不要 Markdown 围栏。",
    "输出表格，列为：问题、严重度、证据、修改建议。",
    "先输出一个 Python 代码块，再跟三条要点。",
    "只写三段文字，不要小标题。",
]

# ↓ 示例片段。
EXAMPLES_EN = [
    "For example: input `2` returns `4`; input `0` returns `0`.",
    "Example output: `{\"label\": \"billing\", \"confidence\": 0.9}`.",
    "Such as: `2024-03-01` should become `2024-03-01T00:00:00Z`.",
]

# ↓ 示例片段（中文）。
EXAMPLES_ZH = [
    "例如：输入 `2` 返回 `4`；输入 `0` 返回 `0`。",
    "示例输出：`{\"label\": \"billing\", \"confidence\": 0.9}`。",
    "比如：`2024-03-01` 应转换为 `2024-03-01T00:00:00Z`。",
]

# ↓ 验收片段。
SUCCESS_EN = [
    "Acceptance: the code runs and all three tests pass.",
    "A human reviewer must approve it without edits.",
    "Every claim must cite a source in the provided text; otherwise write `not stated`.",
    "Success means the JSON parses and every required key is present.",
]

# ↓ 验收片段（中文）。
SUCCESS_ZH = [
    "验收：代码可运行，且三个测试全部通过。",
    "人工评审无需修改即可通过。",
    "每个结论都必须引用原文；否则写“原文未说明”。",
    "合格标准：JSON 可解析，且所有必填键都存在。",
]

# ↓ 低质量提示词常见的客套尾巴，用于增加 filler 特征的现实分布。
FILLERS_EN = ["Please make it good.", "Thanks a lot.", "Just do something reasonable."]
# ↓ 中文客套尾巴。
FILLERS_ZH = ["随便弄一下就行。", "大概差不多就好。", "谢谢，辛苦啦。"]


def synth_prompt(rng: random.Random, lang: str) -> str:
    """按“质量水平”随机拼接一段提示词。

    生成逻辑模拟真实用户：水平越高，越可能主动补充角色、上下文、约束、格式、
    示例与验收；水平越低，越可能只有一句模糊开头加客套话。
    """
    # ↓ 质量水平取 Beta 分布：多数样本落在 0.2-0.7，避免数据集只有极好或极差两端。
    level = rng.betavariate(1.4, 1.8)
    # ↓ 选择该语言的模糊开头池。
    vague = OPENERS_ZH if lang == "zh" else OPENERS_EN
    # ↓ 选择中等具体开头池。
    detailed = DETAIL_OPENERS_ZH if lang == "zh" else DETAIL_OPENERS_EN
    # ↓ 30% 的样本直接从中等具体开头起步，其余从模糊开头起步。
    parts = [rng.choice(detailed) if rng.random() < 0.35 else rng.choice(vague)]

    # ↓ 定义“按水平决定是否加入某段”的小函数，概率上限 0.95，避免必然出现。
    def include(base: float, gain: float) -> bool:
        # ↓ 基础概率 + 水平加成，再夹到 [0, 0.95]。
        return rng.random() < min(0.95, base + gain * level)

    # ↓ 角色：低水平用户很少写，高水平用户经常写。
    if include(0.06, 0.62):
        # ↓ 追加角色句。
        parts.append(rng.choice(ROLES_ZH if lang == "zh" else ROLES_EN))
    # ↓ 任务细节：决定“具体性”子分。
    if include(0.12, 0.66):
        # ↓ 追加任务细节。
        parts.append(rng.choice(TASKS_ZH if lang == "zh" else TASKS_EN))
    # ↓ 上下文：决定“上下文”子分。
    if include(0.05, 0.58):
        # ↓ 追加背景。
        parts.append(rng.choice(CONTEXTS_ZH if lang == "zh" else CONTEXTS_EN))
    # ↓ 约束：决定“约束”子分。
    if include(0.04, 0.64):
        # ↓ 追加约束。
        parts.append(rng.choice(CONSTRAINTS_ZH if lang == "zh" else CONSTRAINTS_EN))
    # ↓ 格式：同样影响“约束”子分。
    if include(0.05, 0.6):
        # ↓ 追加格式。
        parts.append(rng.choice(FORMATS_ZH if lang == "zh" else FORMATS_EN))
    # ↓ 示例：影响“具体性”与“上下文”。
    if include(0.03, 0.45):
        # ↓ 追加示例。
        parts.append(rng.choice(EXAMPLES_ZH if lang == "zh" else EXAMPLES_EN))
    # ↓ 验收：影响“约束”子分。
    if include(0.03, 0.4):
        # ↓ 追加验收。
        parts.append(rng.choice(SUCCESS_ZH if lang == "zh" else SUCCESS_EN))
    # ↓ 低水平样本额外加入客套尾巴，制造 filler 特征。
    if level < 0.45 and rng.random() < 0.5:
        # ↓ 追加填充句。
        parts.append(rng.choice(FILLERS_ZH if lang == "zh" else FILLERS_EN))
    # ↓ 用换行连接：结构化排版会让 structure 特征略高，但真实用户也常这样写。
    return "\n".join(parts)


def rubric_scores(f: list[float], rng: random.Random) -> dict:
    """根据特征计算“规则分数”，作为监督学习的标签。

    规则是透明的、可讨论的：它把每个维度的贡献写死，
    再加入少量交互项与噪声，避免标签成为特征的简单线性组合。
    """
    # ↓ 把特征向量映射为字典，便于按名字阅读公式。
    d = dict(zip(FEATURE_NAMES, f))
    # ↓ 清晰度：句子完整、用词丰富、排版清楚、没有模糊词与客套话。
    clarity = 100.0 * (
            0.20 * d["sentences"]
            + 0.18 * d["unique_ratio"]
            + 0.16 * d["structure"]
            + 0.18 * (1.0 - d["ambiguity"])
            + 0.12 * (1.0 - d["filler"])
            + 0.16 * d["length"]
    )
    # ↓ 具体性：数字、引号、术语、示例与明确动词。
    specificity = 100.0 * (
            0.30 * d["specific_terms"]
            + 0.22 * d["numbers"]
            + 0.16 * d["quotes"]
            + 0.16 * d["examples"]
            + 0.16 * d["imperatives"]
    )
    # ↓ 约束：硬性规则、输出格式与验收标准。
    constraints = 100.0 * (
            0.50 * d["constraints"]
            + 0.30 * d["format"]
            + 0.20 * d["success"]
    )
    # ↓ 上下文：背景、受众、角色与长度。
    context = 100.0 * (
            0.40 * d["context"]
            + 0.25 * d["audience"]
            + 0.20 * d["role"]
            + 0.15 * d["length"]
    )
    # ↓ 交互项 1：既有具体数字又有示例时，具体性额外提高（真实评审也偏爱这种组合）。
    specificity += 6.0 * d["numbers"] * d["examples"]
    # ↓ 交互项 2：有结构又有足够句子时，清晰度更好。
    clarity += 5.0 * d["structure"] * d["sentences"]
    # ↓ 交互项 3：角色与受众同时出现时，上下文更完整。
    context += 5.0 * d["role"] * d["audience"]
    # ↓ 总分：四个子分的加权和，权重体现课程强调的“具体性与约束优先”。
    overall = 0.24 * clarity + 0.30 * specificity + 0.25 * constraints + 0.21 * context
    # ↓ 总分再叠加一个非线性奖励：具体性和上下文同时高时，整体更好。
    overall += 8.0 * math.sqrt(max(0.0, specificity) * max(0.0, context)) / 100.0
    # ↓ 模糊词对总分直接扣分：这是“模糊请求”最强的负面信号。
    overall -= 10.0 * d["ambiguity"]
    # ↓ 为每个目标加入高斯噪声，模拟不同评审者之间的分歧；噪声标准差按目标单独设置。
    clarity += rng.gauss(0.0, 4.0)
    # ↓ 具体性噪声略大：不同人对“够不够具体”分歧更明显。
    specificity += rng.gauss(0.0, 5.0)
    # ↓ 约束噪声。
    constraints += rng.gauss(0.0, 4.0)
    # ↓ 上下文噪声。
    context += rng.gauss(0.0, 4.5)
    # ↓ 总分噪声。
    overall += rng.gauss(0.0, 5.0)

    # ↓ 所有分数夹到 2-98，避免极端值让回归器只拟合边界。
    def clip(value: float) -> float:
        # ↓ 两重夹取：先保证不低于 2，再保证不高于 98。
        return max(2.0, min(98.0, value))

    # ↓ 返回四个子分与总分。
    return {
        "overall": clip(overall),
        "clarity": clip(clarity),
        "specificity": clip(specificity),
        "constraints": clip(constraints),
        "context": clip(context),
    }


def build_dataset(samples: int = 2200, seed: int = 30):
    """生成合成数据集：提示词特征矩阵 + 5 个回归目标 + 4 档质量标签。"""
    # ↓ 提示词文本用固定种子生成。
    text_rng = random.Random(seed)
    # ↓ 标签噪声用另一个种子，避免“文本难度”和“评审噪声”耦合。
    label_rng = random.Random(seed + 1)
    # ↓ 特征列表。
    X = []
    # ↓ 每个目标的列。
    columns = {name: [] for name in TARGETS}
    # ↓ 质量等级列。
    bands = []
    # ↓ 逐样本生成。
    for index in range(samples):
        # ↓ 一半英文一半中文，保证中英文都能被评分。
        lang = "zh" if index % 2 == 0 else "en"
        # ↓ 生成提示词。
        text = synth_prompt(text_rng, lang)
        # ↓ 提取特征。
        features = featurize(text)
        # ↓ 追加特征。
        X.append(features)
        # ↓ 计算规则标签。
        scores = rubric_scores(features, label_rng)
        # ↓ 逐目标写入。
        for name in TARGETS:
            # ↓ 追加该目标的分数。
            columns[name].append(scores[name])
        # ↓ 总分映射到四档：<40 weak，40-59 fair，60-79 good，>=80 excellent。
        total = scores["overall"]
        # ↓ 分档逻辑。
        if total < 40.0:
            bands.append(0)
        elif total < 60.0:
            bands.append(1)
        elif total < 80.0:
            bands.append(2)
        else:
            bands.append(3)
    # ↓ 转成 numpy 数组返回。
    return (
        np.asarray(X, dtype=np.float64),
        {name: np.asarray(columns[name], dtype=np.float64) for name in TARGETS},
        np.asarray(bands, dtype=int),
    )


# ============================================================
# 三、训练与评估
# ============================================================

def smoothed_perplexity(lm: CharNGram, text: str, epsilon: float = 0.1) -> float:
    """计算带加性混合平滑的留出困惑度。

    为什么不用 CharNGram.perplexity 的原始值：
    平台自带的实现是教学版，遇到“上下文见过、但后续字符没见过”的情况概率会记为 0，
    再被 1e-8 平滑后困惑度会飙到几十万，既难读也不利于比较。
    这里把每个位置的概率与均匀分布做 0.9/0.1 混合（add-epsilon smoothing），
    公式为 p' = (1 - ε) * p + ε / V，既保留模型偏好，又避免零概率。
    """
    # ↓ 词表大小：全部语料中出现过的不同字符数。
    vocab = len(lm.charset)
    # ↓ 词表为空或文本太短时无法计算，返回无穷大。
    if vocab == 0 or len(text) < 2:
        # ↓ 明确返回无穷，调用方会转成 null。
        return float("inf")
    # ↓ 累计对数概率。
    total = 0.0
    # ↓ 统计位置数。
    count = 0
    # ↓ 逐字符计算条件概率。
    for i in range(1, len(text)):
        # ↓ 取当前上下文（最多 n-1 个字符）。
        context = text[max(0, i - lm.n + 1):i]
        # ↓ 查询模型分布，内部会自动回退到低阶。
        chars, probs = lm._distribution(context)
        # ↓ 默认概率为 0。
        p = 0.0
        # ↓ 有分布且当前字符在其中时取模型概率。
        if chars and text[i] in chars:
            # ↓ 找到下标后取对应概率。
            p = float(probs[chars.index(text[i])])
        # ↓ 与均匀分布混合，保证任何字符都有非零概率。
        p = (1.0 - epsilon) * p + epsilon / vocab
        # ↓ 累加对数概率。
        total += math.log(max(p, 1e-12))
        # ↓ 位置计数加一。
        count += 1
    # ↓ 困惑度 = exp(-平均对数概率)。
    return math.exp(-total / max(1, count))


def regression_metrics(y_true: np.ndarray, y_pred: np.ndarray, r2: float) -> dict:
    """计算回归评估指标：R²、MAE、RMSE。"""
    # ↓ 残差。
    residual = np.asarray(y_true, dtype=np.float64) - np.asarray(y_pred, dtype=np.float64)
    # ↓ 平均绝对误差：与目标同量纲，最直观。
    mae = float(np.mean(np.abs(residual)))
    # ↓ 均方根误差：对大误差更敏感。
    rmse = float(math.sqrt(np.mean(residual ** 2)))
    # ↓ 统一保留 4 位小数，便于写入 JSON 与展示。
    return {"r2": round(float(r2), 4), "mae": round(mae, 4), "rmse": round(rmse, 4)}


def train_regressions(X_train, y_train, X_test, y_test):
    """训练 5 个 Ridge 回归器并返回权重、标准化参数与指标。"""
    # ↓ 用训练集统计均值与标准差；测试集必须复用同一组参数，避免数据泄漏。
    Xs_train, mean, std = standardize(X_train)
    # ↓ 测试集使用训练集的均值与标准差做同样的变换。
    Xs_test = (X_test - mean) / std
    # ↓ 存放每个目标的模型。
    models = {}
    # ↓ 存放每个目标的指标。
    metrics = {}
    # ↓ 逐个目标训练。
    for name in TARGETS:
        # ↓ alpha 控制 L2 正则强度；1.2 在 18 维、2200 样本下比较稳定。
        model = Ridge(alpha=1.2, fit_intercept=True)
        # ↓ 拟合标准化后的特征。
        model.fit(Xs_train, y_train[name])
        # ↓ 在测试集上预测。
        pred = model.predict(Xs_test)
        # ↓ 计算 R²；Ridge.score 内部使用同一预测。
        r2 = model.score(Xs_test, y_test[name])
        # ↓ 保存系数与截距，运行时只需要数组乘法。
        models[name] = {
            "coef": [round(float(v), 6) for v in model.coef.tolist()],
            "intercept": round(float(model.intercept), 6),
        }
        # ↓ 保存指标。
        metrics[name] = regression_metrics(y_test[name], pred, r2)
    # ↓ 返回所有结果。
    return models, metrics, mean, std


def main() -> int:
    """训练全部模型并写入 models/ 目录。"""
    # ↓ 记录开始时间，最后输出耗时，便于确认训练在 2 分钟内完成。
    started = datetime.now(timezone.utc)
    # ↓ 生成数据集。
    X, y, bands = build_dataset(samples=2200, seed=30)
    # ↓ 直接对样本索引做一次随机排列：五个回归目标与质量等级必须共用同一批测试样本，
    #   否则每个目标的 R² 之间不可比，示例抽查也会失去意义。
    rng = np.random.default_rng(30)
    # ↓ 生成 0..n-1 的随机排列，固定种子保证每次运行结果一致。
    order = rng.permutation(len(X))
    # ↓ 测试集大小。
    n_test = max(1, int(round(len(X) * 0.2)))
    # ↓ 测试索引。
    test_idx = order[:n_test]
    # ↓ 训练索引。
    train_idx = order[n_test:]
    # ↓ 构造五个目标的训练/测试字典。
    y_train = {name: y[name][train_idx] for name in TARGETS}
    # ↓ 测试字典。
    y_test = {name: y[name][test_idx] for name in TARGETS}
    # ↓ 特征矩阵按索引切分。
    X_train = X[train_idx]
    # ↓ 测试特征。
    X_test = X[test_idx]
    # ↓ 质量等级也按同一索引切分。
    band_train = bands[train_idx]
    # ↓ 测试等级。
    band_test = bands[test_idx]
    # ↓ 训练回归器。
    models, metrics, mean, std = train_regressions(X_train, y_train, X_test, y_test)
    # ↓ 训练决策树：深度 7 能表达“先看约束、再看具体性”的组合规则，同时仍可完整导出与阅读。
    tree = DecisionTree(max_depth=7, min_samples=5)
    # ↓ 拟合。
    tree.fit(X_train, band_train)
    # ↓ 测试集预测。
    band_pred = tree.predict(X_test)
    # ↓ 测试集准确率。
    band_acc = accuracy(band_test, band_pred)
    # ↓ 混淆矩阵：行是真实类别，列是预测类别。
    band_cm = confusion_matrix(band_test, band_pred, labels=list(range(len(BAND_LABELS))))
    # ↓ 训练集准确率仅用于判断是否过拟合。
    band_train_acc = accuracy(band_train, tree.predict(X_train))
    # ↓ 输出目录。
    out_dir = os.path.join(ROOT, "models")
    # ↓ 确保目录存在。
    os.makedirs(out_dir, exist_ok=True)
    # ↓ 统一时间戳。
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ↓ 质量回归模型文件内容。
    quality_payload = {
        "kind": "ridge-regression",
        "generated_at": generated_at,
        "samples": int(len(X)),
        "train_samples": int(len(train_idx)),
        "test_samples": int(len(test_idx)),
        "features": FEATURE_NAMES,
        "targets": TARGETS,
        "standardization": {
            "mean": [round(float(v), 6) for v in mean.tolist()],
            "std": [round(float(v), 6) for v in std.tolist()],
        },
        "models": models,
        "alpha": 1.2,
        "metrics": metrics,
        "label_source": "Synthetic prompts labeled by a transparent rubric with noise; not human gold labels.",
        "rubric": {
            "clarity": "sentences, lexical variety, structure, low ambiguity, low filler, length",
            "specificity": "numbers, quoted values, named terms, examples, clear task verbs",
            "constraints": "hard limits, output format, acceptance criteria",
            "context": "background, audience, role, length",
            "overall": "weighted blend with one nonlinearity and an ambiguity penalty",
        },
    }
    # ↓ 写入质量模型。
    with open(os.path.join(out_dir, "prompt_quality.json"), "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文特征说明，indent=2 方便老师阅读。
        json.dump(quality_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 决策树模型文件内容。
    tree_payload = {
        "kind": "cart-classifier",
        "generated_at": generated_at,
        "features": FEATURE_NAMES,
        "labels": BAND_LABELS,
        "tree": tree.export(),
        "accuracy": round(float(band_acc), 4),
        "train_accuracy": round(float(band_train_acc), 4),
        "samples": int(len(X)),
        "train_samples": int(len(train_idx)),
        "test_samples": int(len(test_idx)),
        "confusion_matrix": band_cm.tolist(),
        "feature_importance": [round(float(v), 5) for v in
                               (tree.importance.tolist() if tree.importance is not None else [])],
    }
    # ↓ 写入决策树模型。
    with open(os.path.join(out_dir, "prompt_tree.json"), "w", encoding="utf-8") as fh:
        # ↓ 保留中文说明。
        json.dump(tree_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 读取语料。
    corpus_path = os.path.join(ROOT, "data_seed", "corpus.json")
    # ↓ 读取 JSON。
    with open(corpus_path, "r", encoding="utf-8") as fh:
        corpus_data = json.load(fh)
    # ↓ 取出文档列表。
    documents = [str(doc) for doc in corpus_data.get("documents", [])]
    # ↓ 80% 文档训练 n-gram，20% 文档计算留出困惑度。
    split_at = max(1, int(len(documents) * 0.8))
    # ↓ 训练集文本。
    train_text = "\n".join(documents[:split_at])
    # ↓ 测试集文本：截取前 4000 字符，避免困惑度计算过慢。
    test_text = "\n".join(documents[split_at:])[:4000]
    # ↓ 训练留出模型。
    heldout_lm = CharNGram(n=3)
    # ↓ 拟合训练文本。
    heldout_lm.train(train_text)
    # ↓ 计算原始留出困惑度：平台教学版的数值，仅作为对照保留。
    raw_perplexity = float(heldout_lm.perplexity(test_text)) if test_text else float("inf")
    # ↓ 计算带 0.1 混合平滑的留出困惑度：更适合展示与横向比较。
    perplexity = smoothed_perplexity(heldout_lm, test_text, epsilon=0.1)
    # ↓ 用全部语料再训练一个完整模型，用于统计词表并生成示例。
    full_lm = CharNGram(n=3)
    # ↓ 拟合全部语料。
    full_lm.train("\n".join(documents))
    # ↓ 生成一段示例，固定随机种子保证可复现。
    sample = full_lm.generate(seed="A good prompt", length=120, temperature=0.75, rng=np.random.default_rng(30))
    # ↓ n-gram 统计文件。
    ngram_payload = {
        "kind": "char-ngram",
        "generated_at": generated_at,
        "n": 3,
        "train_documents": int(split_at),
        "test_documents": int(len(documents) - split_at),
        "corpus_characters": int(sum(len(d) for d in documents)),
        "vocabulary": int(len(full_lm.charset)),
        "perplexity_heldout": round(perplexity, 2) if math.isfinite(perplexity) else None,
        "perplexity_raw": round(raw_perplexity, 2) if math.isfinite(raw_perplexity) else None,
        "smoothing_epsilon": 0.1,
        "sample": sample[:200],
        "note": "Runtime uses the same corpus to rebuild the retrieval index and character n-gram; this file records the measured held-out perplexity.",
    }
    # ↓ 写入 n-gram 统计。
    with open(os.path.join(out_dir, "ngram_stats.json"), "w", encoding="utf-8") as fh:
        # ↓ 保留中文说明。
        json.dump(ngram_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 用训练好的模型给 8 组示例打分，作为合理性抽查（不参与训练）。
    examples_path = os.path.join(ROOT, "data_seed", "examples.json")
    # ↓ 读取示例。
    with open(examples_path, "r", encoding="utf-8") as fh:
        examples = json.load(fh).get("items", [])

    # ↓ 定义单条预测函数，复用保存的标准化参数与系数。
    def predict_overall(text: str) -> float:
        # ↓ 提特征。
        vec = np.asarray([featurize(text)], dtype=np.float64)
        # ↓ 标准化。
        z = (vec - mean) / std
        # ↓ 取出 overall 权重。
        coef = np.asarray(models["overall"]["coef"], dtype=np.float64)
        # ↓ 线性组合：矩阵乘法返回长度为 1 的数组，取第 0 项再转成 Python 浮点数。
        value = float((z @ coef)[0] + models["overall"]["intercept"])
        # ↓ 夹到 0-100。
        return round(max(0.0, min(100.0, value)), 1)

    # ↓ 逐示例比较模糊版与改进版。
    example_rows = []
    # ↓ 遍历。
    for item in examples:
        # ↓ 根据示例语言选择字段。
        before_text = item.get("vague", {}).get("zh") or item.get("vague", {}).get("en") or ""
        # ↓ 改进版文本。
        after_text = item.get("improved", {}).get("zh") or item.get("improved", {}).get("en") or ""
        # ↓ 记录前后分数。
        example_rows.append({
            "id": item.get("id"),
            "before": predict_overall(before_text),
            "after": predict_overall(after_text),
        })
    # ↓ 平均分与平均提升。
    avg_before = round(sum(row["before"] for row in example_rows) / max(1, len(example_rows)), 1)
    # ↓ 平均改进后分数。
    avg_after = round(sum(row["after"] for row in example_rows) / max(1, len(example_rows)), 1)
    # ↓ 把抽查结果追加到质量模型文件（重写一次，保持单一数据源）。
    quality_payload["example_check"] = {
        "pairs": len(example_rows),
        "average_before": avg_before,
        "average_after": avg_after,
        "average_gain": round(avg_after - avg_before, 1),
        "rows": example_rows,
    }
    # ↓ 重新写入。
    with open(os.path.join(out_dir, "prompt_quality.json"), "w", encoding="utf-8") as fh:
        # ↓ 写入。
        json.dump(quality_payload, fh, ensure_ascii=False, indent=2)
    # ↓ 控制台报告：训练耗时。
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    # ↓ 打印数据集规模。
    print("dataset:", len(X), "samples,", len(train_idx), "train,", len(test_idx), "test")
    # ↓ 打印每个目标的指标。
    for name in TARGETS:
        # ↓ 一行一个目标，方便直接抄进报告。
        print("ridge", name, metrics[name])
    # ↓ 打印决策树指标。
    print("tree band accuracy:", round(float(band_acc), 4), "train:", round(float(band_train_acc), 4))
    # ↓ 打印混淆矩阵。
    print("confusion matrix:", band_cm.tolist())
    # ↓ 打印 n-gram 困惑度。
    print("ngram: n=3 vocab=", len(full_lm.charset), "held-out perplexity=",
          round(perplexity, 2) if math.isfinite(perplexity) else None)
    # ↓ 打印示例抽查结果。
    print("example check: before=", avg_before, "after=", avg_after, "gain=", round(avg_after - avg_before, 1))
    # ↓ 打印输出文件。
    print("saved:", os.path.join(out_dir, "prompt_quality.json"))
    # ↓ 打印输出文件。
    print("saved:", os.path.join(out_dir, "prompt_tree.json"))
    # ↓ 打印输出文件。
    print("saved:", os.path.join(out_dir, "ngram_stats.json"))
    # ↓ 打印耗时。
    print("elapsed:", round(elapsed, 2), "seconds")
    # ↓ 成功退出。
    return 0


if __name__ == "__main__":
    # ↓ 以 main 的返回值作为进程退出码，便于构建脚本判断成功与否。
    sys.exit(main())
