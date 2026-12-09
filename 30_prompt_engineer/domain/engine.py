# -*- coding: utf-8 -*-
"""domain/engine.py —— 提示词工程优化师的业务核心。

本项目的 AI 定位：
1. 意图识别：用朴素贝叶斯 + 关键词加权，把模糊需求分到代码生成 / 写作 / 分析 / 摘要 /
   翻译 / 规划 / 其它 七类，决定模板与提问重点；
2. 槽位填充对话：把人写提示词时必须说清的信息拆成 7 个槽位
   （目标 / 背景 / 受众 / 输出格式 / 约束 / 示例 / 成功标准），缺失就逐个追问；
3. 模板合成：按“角色—任务—上下文—输入—输出格式—约束—示例—自检清单”生成结构化提示词；
4. 加权评分模型：清晰度、完整性、可执行性、约束、示例五个维度加权成 0~100 分，
   并给出可操作的改进建议；
5. 提示词库：生成结果保存到本地数据库，支持再次保存、复制与导出。

设计原则：
- 完全离线，不调用外部大模型；所有“智能”都由可解释的算法完成；
- 每个分数都能追溯到维度与公式，不只给一个数字；
- 双语：模板、问题、建议、提示词本身都同时给出英文与中文版本。
"""

# 标准库
import re  # 抽取槽位与清洗文本
import secrets  # 生成会话 id
import threading  # 保护内存中的会话表
from datetime import datetime  # 记录生成时间

# Flask
from flask import Blueprint, request, jsonify, current_app

# 公共算法：分词与朴素贝叶斯
from core.ai_logic import tokenize
from core.mini_ai import naive_bayes_fit, naive_bayes_predict

# 蓝图：挂载后路径为 /api/engine/...
bp = Blueprint("prompt_engineer_engine", __name__)

# 单个槽位值的最大长度：太长会撑爆提示词，也不利于模型聚焦
MAX_SLOT_CHARS = 800  # 槽位长度上限
MAX_NEED_CHARS = 500  # 初始需求长度上限
MAX_LIBRARY_TITLE = 80  # 提示词库标题上限

# ---------------------------------------------------------------------------
# 一、槽位定义：7 个必须说清的信息
# ---------------------------------------------------------------------------

SLOTS = [  # 槽位列表，顺序即追问顺序
    {
        "id": "goal",  # 槽位 id
        "en": "Goal",  # 英文名
        "zh": "目标",  # 中文名
        "question_en": "What exactly should the output be? Give me one sentence with a verb and an object.",  # 英文问题
        "question_zh": "你希望最终产出到底是什么？用一句话说清“动词 + 对象”。",  # 中文问题
        "hint_en": "Weak: 'write something'. Strong: 'write a 600-word product launch email that asks users to join the beta'.",
        # 提示
        "hint_zh": "弱：帮我写点什么。强：写一封 600 字的产品发布邮件，邀请用户加入内测。",  # 提示
        "placeholder_en": "e.g. Write a 600-word launch email for a beta program",  # 占位符
        "placeholder_zh": "例如：写一封 600 字的内测邀请邮件",  # 占位符
        "weight": 25,  # 完整性权重
    },
    {
        "id": "context",  # 背景
        "en": "Context",
        "zh": "背景",
        "question_en": "What background does the model need? Product, data, situation, previous attempts.",
        "question_zh": "模型需要知道哪些背景？产品、数据、处境、之前尝试过什么。",
        "hint_en": "Name the product, the audience segment and the constraint that makes this request unusual.",
        "hint_zh": "写清产品名、受众群体，以及这次需求特殊在哪里。",
        "placeholder_en": "e.g. B2B analytics tool, beta waitlist of 1,200 ops managers",
        "placeholder_zh": "例如：B2B 数据分析工具，已有 1200 位运营经理在等待名单",
        "weight": 15,  # 权重
    },
    {
        "id": "audience",  # 受众
        "en": "Audience",
        "zh": "受众",
        "question_en": "Who will read or use the output? What do they already know?",
        "question_zh": "谁会阅读或使用这个产出？他们已具备什么知识？",
        "hint_en": "Audience changes vocabulary, depth and tone: a CFO needs numbers, a new user needs steps.",
        "hint_zh": "受众决定用词、深度与语气：CFO 要看数字，新用户要看步骤。",
        "placeholder_en": "e.g. Non-technical operations managers",
        "placeholder_zh": "例如：不懂技术的运营经理",
        "weight": 10,  # 权重
    },
    {
        "id": "format",  # 输出格式
        "en": "Output format",
        "zh": "输出格式",
        "question_en": "What exact output format do you need? Length, structure, file type.",
        "question_zh": "你需要什么确切的输出格式？长度、结构、文件类型。",
        "hint_en": "Be concrete: 'a Markdown table with columns X, Y, Z' beats 'a nice summary'.",
        "hint_zh": "越具体越好：“一张含 X/Y/Z 三列的 Markdown 表格”胜过“好好总结一下”。",
        "placeholder_en": "e.g. Markdown table, 5 rows, columns: risk, impact, owner",
        "placeholder_zh": "例如：Markdown 表格，5 行，列为风险/影响/负责人",
        "weight": 15,  # 权重
    },
    {
        "id": "constraints",  # 约束
        "en": "Constraints",
        "zh": "约束",
        "question_en": "What must the model obey or avoid? Tone, length, banned claims, sources.",
        "question_zh": "必须遵守或避免什么？语气、长度、禁止的说法、引用要求。",
        "hint_en": "List rules one per line: 'no invented statistics', 'max 300 words', 'formal tone'.",
        "hint_zh": "一条一行列出规则：不得编造统计数字、最多 300 字、正式语气。",
        "placeholder_en": "e.g. No invented statistics; max 300 words; formal tone",
        "placeholder_zh": "例如：不得编造数据；最多 300 字；正式语气",
        "weight": 15,  # 权重
    },
    {
        "id": "examples",  # 示例
        "en": "Examples",
        "zh": "示例",
        "question_en": "Paste one good example, or describe the style you want the model to imitate.",
        "question_zh": "粘贴一个正面示例，或描述希望模型模仿的风格。",
        "hint_en": "One short example is worth ten adjectives; mark what makes it good.",
        "hint_zh": "一个短示例胜过十个形容词；可以标注它好在哪里。",
        "placeholder_en": "e.g. Our best email: 'Hi Sam, you asked for fewer dashboards…'",
        "placeholder_zh": "例如：我们最好的一封邮件开头是“Hi Sam，你说过仪表盘太多……”",
        "weight": 10,  # 权重
    },
    {
        "id": "success",  # 成功标准
        "en": "Success criteria",
        "zh": "成功标准",
        "question_en": "How will you judge the result? Give 2–3 acceptance criteria.",
        "question_zh": "你会怎样判断结果合格？给出 2~3 条验收标准。",
        "hint_en": "Make it checkable: 'every claim has a source', 'a reader can act without asking follow-up questions'.",
        "hint_zh": "标准要可检查：每条结论都有来源、读者不需要追问就能行动。",
        "placeholder_en": "e.g. Every claim cites a source; a new user can follow the steps unaided",
        "placeholder_zh": "例如：每条结论都有来源；新用户能独立按步骤操作",
        "weight": 10,  # 权重
    },
]  # 槽位结束

# 槽位 id -> 定义，便于 O(1) 查找
SLOT_MAP = {slot["id"]: slot for slot in SLOTS}  # 字典推导

# 意图标签（双语）
INTENT_LABELS = {  # 意图 -> 名称
    "code_generation": {"en": "Code generation", "zh": "代码生成"},  # 写代码
    "writing": {"en": "Writing & copywriting", "zh": "写作与文案"},  # 写作
    "analysis": {"en": "Analysis & evaluation", "zh": "分析与评估"},  # 分析
    "summarization": {"en": "Summarization", "zh": "摘要与总结"},  # 摘要
    "translation": {"en": "Translation", "zh": "翻译"},  # 翻译
    "planning": {"en": "Planning & scheduling", "zh": "规划与安排"},  # 规划
    "other": {"en": "General request", "zh": "通用需求"},  # 其它
}  # 结束

# ---------------------------------------------------------------------------
# 二、意图识别：朴素贝叶斯 + 关键词加权
# ---------------------------------------------------------------------------

INTENT_TRAINING = [  # 训练语料（中英混合）
    ("write a python function that parses csv and handles errors", "code_generation"),  # 代码
    ("帮我写一个 Python 脚本，读取 Excel 并生成图表", "code_generation"),  # 代码
    ("refactor this javascript component and add unit tests", "code_generation"),  # 代码
    ("写个正则表达式匹配手机号", "code_generation"),  # 代码
    ("implement a rest api endpoint with flask", "code_generation"),  # 代码
    ("help me write some code for a messy csv", "code_generation"),  # 代码（带 help 的常见说法）
    ("帮我写个代码处理这批数据", "code_generation"),  # 代码
    ("write a product launch email for our beta users", "writing"),  # 写作
    ("帮我写一篇小红书文案，介绍新款咖啡", "writing"),  # 写作
    ("draft a blog post about remote work", "writing"),  # 写作
    ("写一封给客户的道歉邮件", "writing"),  # 写作
    ("create a slogan for a running shoe brand", "writing"),  # 写作
    ("analyze this survey data and explain the main drivers", "analysis"),  # 分析
    ("分析这份销售报表，找出下降原因", "analysis"),  # 分析
    ("evaluate the risks of this vendor contract", "analysis"),  # 分析
    ("compare the two pricing strategies with numbers", "analysis"),  # 分析
    ("review this dashboard and point out misleading charts", "analysis"),  # 分析
    ("summarize this meeting transcript into action items", "summarization"),  # 摘要
    ("把这份长文档总结成五条要点", "summarization"),  # 摘要
    ("give me a tl dr of this article", "summarization"),  # 摘要
    ("提炼这份访谈记录的关键结论", "summarization"),  # 摘要
    ("condense these release notes into one paragraph", "summarization"),  # 摘要
    ("translate this paragraph into formal english", "translation"),  # 翻译
    ("把这段中文翻译成日语，保持礼貌语气", "translation"),  # 翻译
    ("localize this landing page for the german market", "translation"),  # 翻译
    ("translate the user manual and keep the terminology", "translation"),  # 翻译
    ("translate this email into chinese", "translation"),  # 翻译
    ("plan a three day itinerary for hangzhou", "planning"),  # 规划
    ("帮我安排一个四周的学习计划", "planning"),  # 规划
    ("create a project schedule with milestones", "planning"),  # 规划
    ("plan the launch timeline for next quarter", "planning"),  # 规划
    ("design a weekly workout routine", "planning"),  # 规划
    ("help me understand what to do next", "other"),  # 其它
    ("give me some ideas", "other"),  # 其它
    ("帮我看看这个需求", "other"),  # 其它
    ("what should i ask for", "other"),  # 其它
]  # 语料结束

# 训练一次，模块加载后复用
INTENT_MODEL = naive_bayes_fit([tokenize(text) for text, _ in INTENT_TRAINING],
                               [label for _, label in INTENT_TRAINING])  # 训练

# 关键词加权表：命中即给对应意图加 2 分（在贝叶斯对数分上叠加）
INTENT_KEYWORDS = {  # 意图 -> 关键词
    "code_generation": ["code", "python", "javascript", "function", "script", "api", "bug", "csv", "excel", "代码",
                        "脚本", "函数", "正则", "程序"],  # 代码词
    "writing": ["write", "email", "post", "blog", "copy", "slogan", "文案", "文章", "邮件", "写一篇", "小红书", "推文"],
    # 写作词
    "analysis": ["analyze", "analysis", "compare", "evaluate", "risk", "report", "分析", "评估", "对比", "报表",
                 "原因"],  # 分析词
    "summarization": ["summarize", "summary", "tldr", "key points", "总结", "摘要", "提炼", "要点", "概要"],  # 摘要词
    "translation": ["translate", "translation", "localize", "english", "chinese", "japanese", "翻译", "日语", "英文",
                    "本地化"],  # 翻译词
    "planning": ["plan", "schedule", "timeline", "itinerary", "roadmap", "计划", "安排", "行程", "排期", "规划"],  # 规划词
    "other": ["idea", "help", "next", "想法", "建议", "帮我看看"],  # 其它词
}  # 结束


def detect_intent(need):  # 识别需求意图
    """返回 {"intent", "label_en", "label_zh", "confidence", "scores"}。"""
    text = (need or "").strip()  # 清洗
    label, raw = naive_bayes_predict(INTENT_MODEL, tokenize(text))  # 贝叶斯预测
    scores = dict(raw) if raw else {}  # 复制分数
    lowered = text.lower()  # 小写便于匹配
    for intent, words in INTENT_KEYWORDS.items():  # 遍历关键词表
        hits = sum(1 for word in words if word in lowered)  # 命中个数
        if hits:  # 有命中
            scores[intent] = scores.get(intent, 0.0) + 2.0 * hits  # 加分（关键词比贝叶斯的单 token 更有指示性）
    label = max(scores, key=scores.get) if scores else "other"  # 重新取最高
    best = scores.get(label, 0.0)  # 最高分
    others = sorted(scores.values(), reverse=True)  # 降序
    second = others[1] if len(others) > 1 else best - 1.0  # 次高分
    margin = max(0.0, best - second)  # 分差
    confidence = round(1.0 - 1.0 / (1.0 + margin), 3)  # 用 logistic 形状压到 0~1
    if confidence < 0.35:  # 分差太小说明很模糊
        confidence = 0.35  # 给一个下限，避免显示 0%
    meta = INTENT_LABELS.get(label, INTENT_LABELS["other"])  # 名称
    return {  # 返回
        "intent": label,  # 类别
        "label_en": meta["en"],  # 英文名
        "label_zh": meta["zh"],  # 中文名
        "confidence": confidence,  # 置信度
        "scores": [{"intent": key, "score": round(value, 3)} for key, value in
                   sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:4]],  # 前四名
    }  # 结束


# ---------------------------------------------------------------------------
# 三、从初始需求里自动抽取可推断的槽位
# ---------------------------------------------------------------------------

AUTO_RULES = [  # (槽位, 正则, 说明)
    ("format", r"(json|markdown|表格|列表|mail|email|邮件|ppt|幻灯片|代码块|word|excel)", "输出格式"),  # 格式
    ("audience",
     r"(初学者|新手|学生|经理|高管|运营|工程师|孩子|家长|beginners?|managers?|executives?|engineers?|students?)",
     "受众"),  # 受众
    ("constraints", r"(不超过|最多|至少|不要|必须|禁止|字数|within \d+|max(imum)? \d+|no more than \d+|must not)",
     "约束"),  # 约束
    ("examples", r"(例如|比如|for example|e\.g\.|such as)", "示例"),  # 示例
    ("success", r"(成功标准|验收|标准是|so that|acceptance|success criteria)", "成功标准"),  # 成功标准
    ("context", r"(背景|基于|用于|场景|context|background|we are|our team|for my)", "背景"),  # 背景
]  # 规则结束


def auto_fill(need, intent):  # 自动填充可推断槽位
    """只填“需求里确实提到”的槽位；推断不出的保持缺失，交给对话追问。"""
    values = {"goal": need}  # 目标就是初始需求
    lowered = need.lower()  # 小写
    for slot_id, pattern, _label in AUTO_RULES:  # 遍历规则
        match = re.search(pattern, lowered)  # 是否命中
        if not match:  # 未命中
            continue  # 跳过
        if slot_id == "format":  # 格式：把提到的关键词写进槽位
            values[slot_id] = "Mentioned format: %s" % match.group(0) if not re.search(r"[\u4e00-\u9fff]", match.group(
                0)) else "提到的格式：%s" % match.group(0)  # 记录
        elif slot_id == "audience":  # 受众
            values[slot_id] = "Audience mentioned: %s" % match.group(0)  # 记录
        elif slot_id == "constraints":  # 约束
            values[slot_id] = "Constraint mentioned: %s" % match.group(0)  # 记录
        elif slot_id == "examples":  # 示例
            values[slot_id] = "An example was referenced: %s" % match.group(0)  # 记录
        elif slot_id == "success":  # 成功标准
            values[slot_id] = "Success was described: %s" % match.group(0)  # 记录
        elif slot_id == "context" and len(need) >= 60:  # 背景：需求足够长才认为有背景
            values[slot_id] = need  # 用整段需求当背景
    return values  # 返回自动值


# ---------------------------------------------------------------------------
# 四、会话状态：内存 + 线程锁
# ---------------------------------------------------------------------------

_SESSIONS = {}  # session_id -> 会话字典
_SESSIONS_LOCK = threading.RLock()  # 可重入锁


def _new_session_id():  # 生成会话 id
    """12 位十六进制，足够随机且便于日志阅读。"""
    return secrets.token_hex(6)  # 12 个字符


def _now():  # 统一时间文本
    """返回可读时间，写入会话与历史。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 格式化


def session_public(session):  # 转成前端可用的结构
    """补齐槽位状态、完成度、下一问题与对话记录。"""
    values = session["values"]  # 已填值
    skipped = session["skipped"]  # 跳过的槽位
    slots = []  # 槽位视图
    filled = 0  # 已填数量
    for slot in SLOTS:  # 遍历定义
        value = values.get(slot["id"], "")  # 当前值
        status = "filled" if value else ("skipped" if slot["id"] in skipped else "missing")  # 状态
        if value:  # 有值
            filled += 1  # 计数
        slots.append({  # 组装
            "id": slot["id"],  # id
            "en": slot["en"],  # 英文名
            "zh": slot["zh"],  # 中文名
            "value": value,  # 值
            "status": status,  # 状态
            "weight": slot["weight"],  # 权重
            "question_en": slot["question_en"],  # 问题
            "question_zh": slot["question_zh"],  # 问题中文
            "hint_en": slot["hint_en"],  # 提示
            "hint_zh": slot["hint_zh"],  # 提示中文
            "placeholder_en": slot["placeholder_en"],  # 占位
            "placeholder_zh": slot["placeholder_zh"],  # 占位中文
        })  # 结束
    total_weight = sum(slot["weight"] for slot in SLOTS)  # 权重总和
    filled_weight = sum(slot["weight"] for slot in SLOTS if values.get(slot["id"]))  # 已填权重
    next_slot = next((slot for slot in slots if slot["status"] == "missing"), None)  # 第一个缺失
    max_score = int(round(100.0 * filled_weight / total_weight)) if total_weight else 0  # 加权完成度
    return {  # 返回
        "id": session["id"],  # 会话 id
        "need": session["need"],  # 初始需求
        "intent": session["intent"],  # 意图识别结果
        "slots": slots,  # 槽位
        "filled": filled,  # 已填个数
        "total": len(SLOTS),  # 总个数
        "completion": max_score,  # 完成度（加权）
        "next_slot": next_slot,  # 下一问题
        "turns": session["turns"],  # 对话记录
        "created_at": session["created_at"],  # 创建时间
        "complete": next_slot is None,  # 是否全部问完
    }  # 结束


def ask_for_slot(slot, lang):  # 生成追问文案
    """返回当前语言的追问句，用于对话记录与 next_slot 展示。"""
    return slot["question_zh"] if lang == "zh" else slot["question_en"]  # 按语言


def create_session(need, lang="en"):  # 创建澄清会话
    """识别意图、自动填充可推断槽位、生成第一条追问。"""
    intent_info = detect_intent(need)  # 意图
    values = auto_fill(need, intent_info["intent"])  # 自动填充
    session = {  # 会话对象
        "id": _new_session_id(),  # id
        "need": need,  # 需求
        "intent": intent_info,  # 意图
        "values": values,  # 槽位值
        "skipped": set(),  # 跳过集合
        "turns": [],  # 对话记录
        "created_at": _now(),  # 时间
        "lang": lang,  # 创建语言
    }  # 结束
    public = session_public(session)  # 生成视图
    first = public["next_slot"]  # 第一个要问的槽位
    if first:  # 有缺失
        session["turns"].append({  # 助手消息
            "role": "assistant",  # 角色
            "slot": first["id"],  # 槽位
            "text_en": first["question_en"],  # 英文
            "text_zh": first["question_zh"],  # 中文
        })  # 结束
    with _SESSIONS_LOCK:  # 加锁写入
        _SESSIONS[session["id"]] = session  # 保存
    return session_public(session)  # 返回视图


def update_slot(session, slot_id, value, skip=False):  # 填充 / 跳过 / 编辑槽位
    """返回 (是否成功, 错误信息)；成功后追加对话并返回下一问题。"""
    if slot_id not in SLOT_MAP:  # 槽位不存在
        return False, "unknown slot"  # 失败
    value = (value or "").strip()  # 清洗
    if len(value) > MAX_SLOT_CHARS:  # 太长
        return False, "slot value is too long (max %d chars)" % MAX_SLOT_CHARS  # 失败
    if not value and not skip:  # 既没填也没跳过
        return False, "value is required unless you skip the slot"  # 失败
    if skip:  # 跳过
        session["skipped"].add(slot_id)  # 记录
        session["values"].pop(slot_id, None)  # 清空值
        text_en = "(skipped) %s — I will generate without it." % SLOT_MAP[slot_id]["en"]  # 英文确认
        text_zh = "（已跳过）%s —— 生成时会缺少这一项。" % SLOT_MAP[slot_id]["zh"]  # 中文确认
    else:  # 正常填写
        session["values"][slot_id] = value  # 保存
        session["skipped"].discard(slot_id)  # 取消跳过
        text_en = "Saved %s." % SLOT_MAP[slot_id]["en"]  # 英文确认
        text_zh = "已记录%s。" % SLOT_MAP[slot_id]["zh"]  # 中文确认
    session["turns"].append({"role": "assistant", "slot": slot_id, "text_en": text_en, "text_zh": text_zh})  # 助手确认
    public = session_public(session)  # 重新计算
    if public["next_slot"]:  # 还有缺失
        nxt = public["next_slot"]  # 下一槽位
        session["turns"].append({  # 追问
            "role": "assistant",
            "slot": nxt["id"],
            "text_en": nxt["question_en"],
            "text_zh": nxt["question_zh"],
        })
    else:  # 全部完成
        session["turns"].append({  # 完成提示
            "role": "assistant",
            "slot": "",
            "text_en": "All seven slots are covered. Generate the prompt whenever you are ready.",
            "text_zh": "七个槽位都已覆盖，随时可以生成提示词。",
        })
    return True, ""  # 成功


# ---------------------------------------------------------------------------
# 五、模板合成：把槽位变成结构化提示词
# ---------------------------------------------------------------------------

ROLE_TEXT = {  # 按意图给出角色设定
    "code_generation": {
        "en": "You are a senior software engineer who writes production-ready, well-tested code and explains trade-offs briefly.",
        "zh": "你是一位资深软件工程师，编写可上生产、带测试的代码，并简要说明权衡。",
    },
    "writing": {
        "en": "You are an experienced editor and copywriter who writes clear, specific prose for a defined audience.",
        "zh": "你是一位资深编辑与文案，擅长为明确的受众写出清晰、具体的文字。",
    },
    "analysis": {
        "en": "You are a careful analyst who separates facts from assumptions and quantifies uncertainty.",
        "zh": "你是一位严谨的分析师，能区分事实与假设，并量化不确定性。",
    },
    "summarization": {
        "en": "You are a precise summarizer who keeps the author's meaning and drops repetition.",
        "zh": "你是一位精确的摘要员，保留作者原意，去掉重复内容。",
    },
    "translation": {
        "en": "You are a professional translator who preserves meaning, tone and terminology.",
        "zh": "你是一位专业译者，准确传达含义、语气与术语。",
    },
    "planning": {
        "en": "You are an operations planner who turns goals into sequenced, resourced steps with risks.",
        "zh": "你是一位运营规划师，把目标拆成有顺序、有资源、有风险的步骤。",
    },
    "other": {
        "en": "You are a helpful expert who asks for missing information before inventing it.",
        "zh": "你是一位乐于助人的专家，在信息不足时会先询问而不是编造。",
    },
}  # 结束

CHECKLIST = {  # 自检清单（按意图）
    "code_generation": {
        "en": ["State assumptions about input and environment.", "Handle empty, invalid and boundary inputs.",
               "Include runnable code and at least three tests."],
        "zh": ["说明对输入与运行环境的假设。", "处理空值、非法值与边界输入。", "给出可运行代码与至少三个测试。"],
    },
    "writing": {
        "en": ["Open with the reader's problem, not with the product.", "Use concrete nouns and verbs; cut filler.",
               "Keep every claim supportable."],
        "zh": ["开头先讲读者的问题，而不是产品。", "多用具体名词与动词，删掉空话。", "每条说法都要站得住。"],
    },
    "analysis": {
        "en": ["Separate observed data from interpretation.", "Show the calculation behind every number.",
               "Name the biggest uncertainty."],
        "zh": ["把观测数据与解释分开。", "每个数字都展示计算过程。", "指出最大的不确定性。"],
    },
    "summarization": {
        "en": ["Keep only claims that change a decision.", "Preserve names, numbers and dates exactly.",
               "Do not add information absent from the source."],
        "zh": ["只保留会改变决策的信息。", "人名、数字、日期原样保留。", "不添加原文没有的信息。"],
    },
    "translation": {
        "en": ["Keep terminology consistent with the glossary.", "Preserve tone and level of formality.",
               "Flag untranslatable idioms instead of guessing."],
        "zh": ["术语与词表保持一致。", "保留语气与正式程度。", "无法翻译的习语要标注，而不是猜。"],
    },
    "planning": {
        "en": ["Every step has an owner and a deadline.", "Call out dependencies and the critical path.",
               "List the top three risks with mitigations."],
        "zh": ["每个步骤都有负责人与截止时间。", "标出依赖关系与关键路径。", "列出前三大风险及应对。"],
    },
    "other": {
        "en": ["Ask for missing facts before answering.", "State assumptions explicitly.",
               "Offer one recommendation, not a menu."],
        "zh": ["信息不足时先询问。", "显式说明假设。", "给出一个推荐方案，而不是一堆选项。"],
    },
}  # 结束


def _slot_value(session, slot_id):  # 取槽位值
    """统一取值入口，便于以后增加派生槽位。"""
    return session["values"].get(slot_id, "").strip()  # 返回去空白值


def build_blocks(session, lang):  # 组装结构化段落
    """返回 [(key, title, content)]，缺失槽位对应段落直接省略。"""
    intent = session["intent"]["intent"]  # 意图
    role = ROLE_TEXT.get(intent, ROLE_TEXT["other"])[lang]  # 角色
    goal = _slot_value(session, "goal") or session["need"]  # 目标
    context = _slot_value(session, "context")  # 背景
    audience = _slot_value(session, "audience")  # 受众
    fmt = _slot_value(session, "format")  # 格式
    constraints = _slot_value(session, "constraints")  # 约束
    examples = _slot_value(session, "examples")  # 示例
    success = _slot_value(session, "success")  # 成功标准
    if lang == "en":  # 英文模板
        blocks = [("role", "Role", role), ("task", "Task", goal)]  # 角色与任务
        if context:  # 有背景
            blocks.append(("context", "Context", context))  # 追加
        blocks.append(("input", "Input",
                       "I will provide the source material in the next message. Treat it as the only factual input."))  # 输入
        if fmt:  # 有格式
            blocks.append(("format", "Output format", fmt))  # 追加
        if constraints:  # 有约束
            blocks.append(("constraints", "Constraints", constraints))  # 追加
        if examples:  # 有示例
            blocks.append(("examples", "Examples", examples))  # 追加
        if success:  # 有成功标准
            blocks.append(("checklist", "Self-check before answering",
                           success + "\n- " + "\n- ".join(CHECKLIST[intent]["en"])))  # 合并自检
        else:  # 没有成功标准
            blocks.append(
                ("checklist", "Self-check before answering", "- " + "\n- ".join(CHECKLIST[intent]["en"])))  # 只用默认清单
        return blocks  # 返回
    blocks = [("role", "角色", role), ("task", "任务", goal)]  # 中文模板
    if context:  # 有背景
        blocks.append(("context", "上下文", context))  # 追加
    blocks.append(("input", "输入", "我会在下一条消息提供原始素材，请把它当作唯一的事实来源。"))  # 输入
    if fmt:  # 有格式
        blocks.append(("format", "输出格式", fmt))  # 追加
    if constraints:  # 有约束
        blocks.append(("constraints", "约束", constraints))  # 追加
    if examples:  # 有示例
        blocks.append(("examples", "示例", examples))  # 追加
    if success:  # 有成功标准
        blocks.append(("checklist", "回答前自检", success + "\n- " + "\n- ".join(CHECKLIST[intent]["zh"])))  # 合并自检
    else:  # 无成功标准
        blocks.append(("checklist", "回答前自检", "- " + "\n- ".join(CHECKLIST[intent]["zh"])))  # 默认清单
    return blocks  # 返回


def compose_prompt(blocks, lang):  # 把段落拼成完整提示词
    """使用 Markdown 二级标题，便于模型与人类阅读。"""
    lines = []  # 行缓冲
    for _key, title, content in blocks:  # 遍历段落
        lines.append("## " + title)  # 标题
        lines.append(content)  # 正文
        lines.append("")  # 空行
    return "\n".join(lines).strip() + "\n"  # 返回并保证结尾换行


# ---------------------------------------------------------------------------
# 六、质量评分模型：五个维度加权 0~100
# ---------------------------------------------------------------------------

VAGUE_WORDS = ["something", "stuff", "better", "nice", "good", "随便", "一些", "更好", "帮我写个", "看看",
               "搞一下"]  # 模糊词
ACTION_VERBS = ["write", "create", "generate", "analyze", "summarize", "translate", "plan", "design", "build",
                "implement", "写", "生成", "分析", "总结", "翻译", "规划", "设计", "实现"]  # 动作词


def score_prompt(session):  # 计算质量分
    """返回 {"total", "dimensions": [...], "suggestions": [...]}。"""
    values = session["values"]  # 槽位值
    goal = values.get("goal", "") or session["need"]  # 目标
    context = values.get("context", "")  # 背景
    audience = values.get("audience", "")  # 受众
    fmt = values.get("format", "")  # 格式
    constraints = values.get("constraints", "")  # 约束
    examples = values.get("examples", "")  # 示例
    success = values.get("success", "")  # 成功标准
    lowered = goal.lower()  # 小写目标
    # 1) 清晰度：动作词、长度、具体性、模糊词、意图置信度
    clarity = 20.0  # 基础分
    clarity += 22.0 if any(verb in lowered for verb in ACTION_VERBS) else 0.0  # 有明确动作
    clarity += 18.0 if 20 <= len(goal) <= 200 else (10.0 if len(goal) >= 10 else 0.0)  # 长度合理
    clarity += 15.0 if re.search(r"\d", goal) else 0.0  # 有数字（更具体）
    clarity += 15.0 * session["intent"]["confidence"]  # 意图置信度
    clarity -= 12.0 if any(word in lowered for word in VAGUE_WORDS) else 0.0  # 模糊词扣分
    clarity = max(0.0, min(100.0, clarity))  # 夹取
    # 2) 完整性：按槽位权重计算覆盖率
    total_weight = sum(slot["weight"] for slot in SLOTS)  # 权重总和
    filled_weight = sum(slot["weight"] for slot in SLOTS if values.get(slot["id"]))  # 已填权重
    completeness = 100.0 * filled_weight / total_weight if total_weight else 0.0  # 覆盖率
    # 3) 可执行性：格式、约束、成功标准是否明确
    executability = 10.0  # 基础
    executability += 35.0 if fmt else 0.0  # 格式
    executability += 30.0 if constraints else 0.0  # 约束
    executability += 25.0 if success else 0.0  # 成功标准
    executability = min(100.0, executability)  # 上限
    # 4) 约束质量：条目数量 + 明确禁止语
    clauses = [c for c in re.split(r"[\n;；]+", constraints or "") if c.strip()]  # 拆分条目
    constraint_score = min(100.0, 20.0 + 28.0 * len(clauses))  # 每条 28 分
    if re.search(r"(不要|禁止|不得|must not|do not|avoid|no )", (constraints or "").lower()):  # 有禁止语
        constraint_score = min(100.0, constraint_score + 12.0)  # 加分
    if not constraints:  # 没有约束
        constraint_score = 12.0  # 接近零分
    # 5) 示例质量：有没有、长度是否够
    if examples:  # 有示例
        example_score = 100.0 if len(examples) >= 20 else 60.0  # 长度决定质量
    else:  # 无示例
        example_score = 10.0  # 基础分
    dims = [  # 维度列表
        {"id": "clarity", "en": "Clarity", "zh": "清晰度", "score": round(clarity, 1), "weight": 0.25},  # 清晰度
        {"id": "completeness", "en": "Completeness", "zh": "完整性", "score": round(completeness, 1), "weight": 0.25},
        # 完整性
        {"id": "executability", "en": "Executability", "zh": "可执行性", "score": round(executability, 1),
         "weight": 0.20},  # 可执行性
        {"id": "constraints", "en": "Constraints", "zh": "约束", "score": round(constraint_score, 1), "weight": 0.15},
        # 约束
        {"id": "examples", "en": "Examples", "zh": "示例", "score": round(example_score, 1), "weight": 0.15},  # 示例
    ]  # 结束
    total = sum(d["score"] * d["weight"] for d in dims)  # 加权总分
    suggestions = build_suggestions(session, dims, context, audience, fmt, constraints, examples, success)  # 建议
    return {"total": int(round(total)), "dimensions": dims, "suggestions": suggestions}  # 返回


def build_suggestions(session, dims, context, audience, fmt, constraints, examples, success):  # 生成改进建议
    """规则驱动：针对最低维度与缺失槽位给出可执行建议，中英双语。"""
    out = []  # 结果
    dim_map = {d["id"]: d["score"] for d in dims}  # 维度分数字典
    if dim_map["clarity"] < 70:  # 清晰度不足
        out.append({  # 建议
            "dimension": "clarity",
            "en": "Rewrite the goal with one action verb, one object and one measurable detail (length, count or deadline).",
            "zh": "用“一个动作动词 + 一个对象 + 一个可量化细节（长度/数量/截止时间）”重写目标。",
        })
    if dim_map["completeness"] < 80:  # 完整性不足
        missing_ids = [slot["id"] for slot in SLOTS if not session["values"].get(slot["id"])]  # 缺失槽位 id
        if missing_ids:  # 有缺失
            out.append({  # 建议
                "dimension": "completeness",
                "en": "Fill these slots next: " + ", ".join(missing_ids) + ".",
                "zh": "接下来补齐这些槽位：" + "、".join([SLOT_MAP[m]["zh"] for m in missing_ids]) + "。",
            })
    if dim_map["executability"] < 70:  # 可执行性不足
        out.append({
            "dimension": "executability",
            "en": "Define the output shape (table/JSON/sections) and 2–3 acceptance criteria so the result is checkable.",
            "zh": "明确输出形态（表格/JSON/分节）与 2~3 条验收标准，让结果可以被检查。",
        })
    if dim_map["constraints"] < 60:  # 约束不足
        out.append({
            "dimension": "constraints",
            "en": "Add at least three rules, including one prohibition: length, tone, and what must not be invented.",
            "zh": "至少增加三条规则，其中一条是禁止项：长度、语气，以及不得编造什么。",
        })
    if dim_map["examples"] < 60:  # 示例不足
        out.append({
            "dimension": "examples",
            "en": "Paste one short positive example and say which trait should be copied (tone, structure, level of detail).",
            "zh": "粘贴一个简短的正例，并说明要模仿哪个特征（语气、结构、细节程度）。",
        })
    if not audience:  # 受众缺失
        out.append({"dimension": "audience", "en": "Name the audience; it changes vocabulary and depth.",
                    "zh": "写清受众，它会改变用词与深度。"})  # 建议
    if not success:  # 成功标准缺失
        out.append({"dimension": "success", "en": "Add acceptance criteria a reviewer could check without asking you.",
                    "zh": "增加评审者无需追问就能检查的验收标准。"})  # 建议
    if not out:  # 已经很完整
        out.append(
            {"dimension": "overall", "en": "Strong prompt. Keep the checklist and test it against one edge case.",
             "zh": "提示词已经比较完整，保留自检清单，并用一个边界案例测试它。"})  # 鼓励
    return out[:6]  # 最多六条


# ---------------------------------------------------------------------------
# 七、生成结果 + 提示词库
# ---------------------------------------------------------------------------

def generate_prompt(session, lang="en"):  # 生成最终提示词
    """返回完整结果：双语文档、质量分、建议、槽位与估算 token。"""
    blocks_en = build_blocks(session, "en")  # 英文段落
    blocks_zh = build_blocks(session, "zh")  # 中文段落
    prompt_en = compose_prompt(blocks_en, "en")  # 英文提示词
    prompt_zh = compose_prompt(blocks_zh, "zh")  # 中文提示词
    quality = score_prompt(session)  # 质量分
    goal = session["values"].get("goal", session["need"])  # 目标
    title = (goal[:60] + "…") if len(goal) > 60 else goal  # 标题
    return {  # 返回
        "session_id": session["id"],  # 会话
        "need": session["need"],  # 原始需求
        "intent": session["intent"],  # 意图
        "title": title,  # 标题
        "prompt_en": prompt_en,  # 英文提示词
        "prompt_zh": prompt_zh,  # 中文提示词
        "blocks_en": [{"key": key, "title": title_, "content": content} for key, title_, content in blocks_en],  # 英文结构
        "blocks_zh": [{"key": key, "title": title_, "content": content} for key, title_, content in blocks_zh],  # 中文结构
        "score": quality["total"],  # 总分
        "dimensions": quality["dimensions"],  # 维度
        "suggestions": quality["suggestions"],  # 建议
        "completion": session_public(session)["completion"],  # 完成度
        "tokens_est": int(len(prompt_en) / 3.6) + int(len(prompt_zh) / 1.8),  # 粗略 token 估算
        "slots": session_public(session)["slots"],  # 槽位快照
        "generated_at": _now(),  # 时间
    }  # 结束


def _store():  # 数据仓库
    """从 Flask 扩展取 Store。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户（允许游客）
    """Bearer 优先，其次 Cookie。"""
    header = request.headers.get("Authorization", "")  # 请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 两种来源
    return _store().get_session_user(token) if token else None  # 查询会话


def _library_item(record):  # 把记录转成库条目
    """安全取值，避免旧记录字段缺失导致前端报错。"""
    p = record["payload"]  # 载荷
    return {  # 返回
        "id": record["id"],  # 记录 id
        "title": p.get("title", ""),  # 标题
        "need": p.get("need", ""),  # 需求
        "intent": p.get("intent", "other"),  # 意图
        "score": p.get("score", 0),  # 分数
        "prompt_en": p.get("prompt_en", ""),  # 英文提示词
        "prompt_zh": p.get("prompt_zh", ""),  # 中文提示词
        "dimensions": p.get("dimensions", []),  # 维度
        "created_at": record["created_at"],  # 时间
    }  # 结束


DEFAULT_TEMPLATES = [  # 内置模板（管理员可增删）
    {
        "id": "tpl_code_review",  # id
        "name_en": "Code review with tests",  # 名称
        "name_zh": "带测试的代码评审",
        "intent": "code_generation",  # 意图
        "structure_en": "Role → Task → Constraints → Output format → Self-check",  # 结构
        "structure_zh": "角色 → 任务 → 约束 → 输出格式 → 自检",
    },
    {
        "id": "tpl_launch_email",  # id
        "name_en": "Product launch email",  # 名称
        "name_zh": "产品发布邮件",
        "intent": "writing",  # 意图
        "structure_en": "Role → Audience → Task → Tone constraints → Example → Success criteria",
        "structure_zh": "角色 → 受众 → 任务 → 语气约束 → 示例 → 成功标准",
    },
    {
        "id": "tpl_data_report",  # id
        "name_en": "Data analysis report",  # 名称
        "name_zh": "数据分析报告",
        "intent": "analysis",  # 意图
        "structure_en": "Role → Context → Task → Calculation rules → Table format → Uncertainty",
        "structure_zh": "角色 → 背景 → 任务 → 计算规则 → 表格格式 → 不确定性",
    },
    {
        "id": "tpl_meeting_summary",  # id
        "name_en": "Meeting summary with owners",  # 名称
        "name_zh": "带负责人的会议纪要",
        "intent": "summarization",  # 意图
        "structure_en": "Role → Source rule → Output schema (decision/owner/deadline) → No invention",
        "structure_zh": "角色 → 来源规则 → 输出结构（决策/负责人/截止）→ 禁止编造",
    },
]  # 结束


def load_templates():  # 读取模板
    """KV 中没有时写入默认模板，保证首次打开就有内容。"""
    stored = _store().get_kv("pe:templates", None)  # 读取
    if not isinstance(stored, list):  # 首次或损坏
        _store().set_kv("pe:templates", DEFAULT_TEMPLATES)  # 写入默认
        return list(DEFAULT_TEMPLATES)  # 返回副本
    return stored  # 返回


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------

@bp.get("/engine/slots")  # 槽位定义（前端展示与调试）
def slot_definitions():  # 视图
    """返回 7 个槽位的完整定义。"""
    return jsonify({"ok": True, "data": {"slots": SLOTS, "total": len(SLOTS)}})  # 返回


@bp.post("/engine/session")  # 创建澄清会话
def create():  # 视图
    """接收模糊需求，返回意图、槽位与第一条追问。"""
    data = request.get_json(silent=True) or {}  # 解析
    need = (data.get("need") or "").strip()  # 需求
    lang = "zh" if data.get("lang") == "zh" else "en"  # 语言
    if len(need) < 5:  # 太短
        return jsonify({"ok": False, "error": "please describe your request in at least 5 characters"}), 400  # 400
    if len(need) > MAX_NEED_CHARS:  # 太长
        return jsonify({"ok": False, "error": "request is too long (max %d chars)" % MAX_NEED_CHARS}), 413  # 413
    session = create_session(need, lang)  # 创建
    user = _current_user()  # 当前用户
    if user:  # 审计
        _store().log(user["username"], "prompt_session", {"intent": session["intent"]["intent"]})  # 记录
    return jsonify({"ok": True, "data": {"session": session}})  # 返回


@bp.post("/engine/answer")  # 回答 / 编辑槽位
def answer():  # 视图
    """把用户回答写入指定槽位，返回下一问题；也用于编辑已填槽位。"""
    data = request.get_json(silent=True) or {}  # 解析
    session_id = (data.get("session_id") or "").strip()  # 会话 id
    slot_id = (data.get("slot") or "").strip()  # 槽位
    value = data.get("value") or ""  # 值
    skip = bool(data.get("skip"))  # 是否跳过
    with _SESSIONS_LOCK:  # 加锁读取
        session = _SESSIONS.get(session_id)  # 查找
    if session is None:  # 不存在
        return jsonify({"ok": False, "error": "session not found or expired"}), 404  # 404
    ok, error = update_slot(session, slot_id, value, skip)  # 更新
    if not ok:  # 失败
        return jsonify({"ok": False, "error": error}), 400  # 400
    return jsonify({"ok": True, "data": {"session": session_public(session)}})  # 返回


@bp.post("/engine/generate")  # 生成提示词
def generate():  # 视图
    """合成结构化提示词、评分、建议，并保存到当前用户的库。"""
    data = request.get_json(silent=True) or {}  # 解析
    session_id = (data.get("session_id") or "").strip()  # 会话
    lang = "zh" if data.get("lang") == "zh" else "en"  # 语言
    with _SESSIONS_LOCK:  # 加锁
        session = _SESSIONS.get(session_id)  # 查找
    if session is None:  # 不存在
        return jsonify({"ok": False, "error": "session not found or expired"}), 404  # 404
    result = generate_prompt(session, lang)  # 生成
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存
        payload = {  # 库条目载荷
            "title": result["title"],  # 标题
            "need": result["need"],  # 需求
            "intent": result["intent"]["intent"],  # 意图
            "score": result["score"],  # 分数
            "prompt_en": result["prompt_en"],  # 英文提示词
            "prompt_zh": result["prompt_zh"],  # 中文提示词
            "dimensions": result["dimensions"],  # 维度
            "slots": [{"id": s["id"], "value": s["value"]} for s in result["slots"]],  # 槽位快照
        }  # 结束
        rid = _store().add_record(user["id"], "prompt_library", payload)  # 写入库
        result["library_id"] = rid  # 返回库 id
        _store().log(user["username"], "prompt_generate", {"intent": payload["intent"], "score": result["score"]})  # 审计
    else:  # 游客
        result["library_id"] = None  # 不保存
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/library")  # 手动保存到库
def save_library():  # 视图
    """保存前端编辑后的提示词（标题、双语正文、分数）。"""
    user = _current_user()  # 必须是登录用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    data = request.get_json(silent=True) or {}  # 解析
    title = (data.get("title") or "").strip()[:MAX_LIBRARY_TITLE]  # 标题
    prompt_en = (data.get("prompt_en") or "").strip()  # 英文
    prompt_zh = (data.get("prompt_zh") or "").strip()  # 中文
    if not title or (not prompt_en and not prompt_zh):  # 校验
        return jsonify({"ok": False, "error": "title and at least one prompt are required"}), 400  # 400
    payload = {  # 载荷
        "title": title,  # 标题
        "need": (data.get("need") or "")[:MAX_NEED_CHARS],  # 原始需求
        "intent": data.get("intent") or "other",  # 意图
        "score": int(data.get("score") or 0),  # 分数
        "prompt_en": prompt_en[:8000],  # 英文（截断）
        "prompt_zh": prompt_zh[:8000],  # 中文（截断）
        "dimensions": data.get("dimensions") or [],  # 维度
    }  # 结束
    rid = _store().add_record(user["id"], "prompt_library", payload)  # 保存
    _store().log(user["username"], "prompt_save", {"title": title[:40]})  # 审计
    return jsonify({"ok": True, "data": {"id": rid}})  # 返回


@bp.get("/engine/library")  # 提示词库
def library():  # 视图
    """返回当前用户的库条目与数量。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="prompt_library", limit=60)  # 读取
    items = [_library_item(r) for r in records]  # 转换
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回


@bp.delete("/engine/library/<int:rid>")  # 删除库条目
def delete_library(rid):  # 视图
    """只允许删除自己的条目。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    ok = _store().delete_record(rid, user_id=user["id"])  # 带归属删除
    if not ok:  # 没删到
        return jsonify({"ok": False, "error": "item not found"}), 404  # 404
    _store().log(user["username"], "prompt_delete", {"id": rid})  # 审计
    return jsonify({"ok": True, "data": {"deleted": True}})  # 返回


@bp.get("/engine/history")  # 生成历史
def history():  # 视图
    """返回最近的生成记录（库条目即历史来源）。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"history": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="prompt_library", limit=40)  # 读取
    items = []  # 结果
    for rec in records:  # 逐条
        p = rec["payload"]  # 载荷
        items.append({  # 单条
            "id": rec["id"],  # id
            "title": p.get("title", ""),  # 标题
            "need": p.get("need", ""),  # 需求
            "intent": p.get("intent", "other"),  # 意图
            "score": p.get("score", 0),  # 分数
            "prompt_en": p.get("prompt_en", ""),  # 英文
            "prompt_zh": p.get("prompt_zh", ""),  # 中文
            "created_at": rec["created_at"],  # 时间
        })  # 结束
    return jsonify({"ok": True, "data": {"history": items, "guest": False}})  # 返回


@bp.get("/engine/templates")  # 模板列表
def templates():  # 视图
    """所有登录用户可见；数据来自 KV。"""
    return jsonify({"ok": True, "data": {"templates": load_templates()}})  # 返回


@bp.post("/engine/templates")  # 新增模板（管理员）
def add_template():  # 视图
    """管理员维护模板，普通用户返回 403。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 解析
    name_en = (data.get("name_en") or "").strip()[:60]  # 英文名
    name_zh = (data.get("name_zh") or "").strip()[:60]  # 中文名
    if not name_en or not name_zh:  # 校验
        return jsonify({"ok": False, "error": "both names are required"}), 400  # 400
    items = load_templates()  # 读取
    item = {  # 新模板
        "id": "tpl_" + secrets.token_hex(4),  # id
        "name_en": name_en,  # 英文名
        "name_zh": name_zh,  # 中文名
        "intent": data.get("intent") or "other",  # 意图
        "structure_en": (data.get("structure_en") or "")[:300],  # 英文结构
        "structure_zh": (data.get("structure_zh") or "")[:300],  # 中文结构
    }  # 结束
    items.append(item)  # 追加
    _store().set_kv("pe:templates", items)  # 保存
    _store().log(user["username"], "prompt_template_add", {"id": item["id"]})  # 审计
    return jsonify({"ok": True, "data": {"template": item, "templates": items}})  # 返回


@bp.delete("/engine/templates/<tid>")  # 删除模板（管理员）
def delete_template(tid):  # 视图
    """禁止删除内置模板，避免管理员误操作后没有默认结构。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    items = load_templates()  # 读取
    kept = [item for item in items if item["id"] != tid]  # 过滤
    if len(kept) == len(items):  # 没找到
        return jsonify({"ok": False, "error": "template not found"}), 404  # 404
    _store().set_kv("pe:templates", kept)  # 保存
    _store().log(user["username"], "prompt_template_delete", {"id": tid})  # 审计
    return jsonify({"ok": True, "data": {"templates": kept}})  # 返回
