# -*- coding: utf-8 -*-
"""domain/engine.py —— “心理健康陪伴机器人”后端：共情对话 + 情绪追踪 + 风险识别。

项目定位（对齐课程“人工智能导论”要求）：
1. 情感词典分析：复用 core.ai_logic.sentiment_analyze，逐句给出 -1~1 的情感分与命中词；
2. 朴素贝叶斯意图分类：用双语句料训练多项式 NB，把用户话语分到 10 类意图；
3. 对话状态机：倾听 → 复述 → 共情 → 探索 → 建议 → 资源，六阶段推进，防止“一问一答”式空转；
4. 风险评分：高危词 + 情感分数 + 连续负向轮数，三因子加权得到 0~1 的风险分；
5. EMA 情绪趋势：打卡分数做指数滑动平均，抑制单日波动、突出走向。

重要边界：
- 本应用只做“陪伴与结构化自助”，不能诊断、不能治疗，也不替代专业帮助；
- 所有回复都给中英双语字段（*_en / *_zh），前端按语言选择；
- 运行期完全离线：词典、语料、热线电话全部内置，不访问任何外部服务。
"""

# 标准库：数学（softmax / 指数）、正则（关键词扫描）、hash（稳定选择模板）、时间（会话时间戳）
import math  # softmax 与指数运算
import re  # 关键词匹配
import hashlib  # 用消息哈希稳定选择话术模板，保证同样的输入得到同样的回复
import time  # 会话时间戳与过期清理
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求上下文

# 公共算法库：情感词典分析 + 通用分词（中英混合）
from core.ai_logic import sentiment_analyze, tokenize  # 情感分析与分词
# 公共算法库：多项式朴素贝叶斯（文本分类的标准做法，纯 Python 实现）
from core.mini_ai import naive_bayes_fit, naive_bayes_predict  # 训练与预测

# 蓝图：create_app 会把它注册到 /api 前缀，因此真实路径是 /api/engine/...
bp = Blueprint("mind_companion_engine", __name__)

# ---------------------------------------------------------------------------
# 一、对话状态机定义
# ---------------------------------------------------------------------------

# 六个阶段：顺序推进，代表一次“助人对话”的标准结构（倾听先于建议）。
STAGES = ["listen", "reflect", "empathize", "explore", "suggest", "resource"]  # 阶段顺序表

# 阶段的元信息：名称、说明、引导问题，全部双语。
STAGE_META = {  # 阶段 -> 展示信息
    "listen": {  # 阶段一：倾听
        "en": "Listen", "zh": "倾听",  # 阶段名
        "desc_en": "Acknowledge the message and give room, no advice yet.",  # 英文说明
        "desc_zh": "先接住情绪、留出空间，暂不给建议。",  # 中文说明
        "q_en": "What has today been like for you?",  # 引导问题
        "q_zh": "今天对你来说是什么样的？",  # 中文引导问题
    },
    "reflect": {  # 阶段二：复述
        "en": "Reflect", "zh": "复述",  # 阶段名
        "desc_en": "Say back what you heard so the person feels understood.",  # 说明
        "desc_zh": "把听到的内容说回去，让对方感到被理解。",  # 中文说明
        "q_en": "Did I get that right? What did I miss?",  # 引导
        "q_zh": "我理解得对吗？哪里说漏了？",  # 中文引导
    },
    "empathize": {  # 阶段三：共情
        "en": "Empathize", "zh": "共情",  # 阶段名
        "desc_en": "Name the feeling without judging it.",  # 说明
        "desc_zh": "为情绪命名，但不评价它对不对。",  # 中文说明
        "q_en": "Where do you feel it most in your body right now?",  # 引导
        "q_zh": "此刻这种感受在身体的哪个位置最明显？",  # 中文引导
    },
    "explore": {  # 阶段四：探索
        "en": "Explore", "zh": "探索",  # 阶段名
        "desc_en": "Ask a gentle, specific question to find what keeps it going.",  # 说明
        "desc_zh": "用温和而具体的问题，找到让情绪持续的因素。",  # 中文说明
        "q_en": "When did this feeling start getting heavier?",  # 引导
        "q_zh": "这种感受是从什么时候开始变重的？",  # 中文引导
    },
    "suggest": {  # 阶段五：建议
        "en": "Suggest", "zh": "建议",  # 阶段名
        "desc_en": "Offer one small, doable step instead of a life overhaul.",  # 说明
        "desc_zh": "只给一个小而可执行的步骤，而不是推翻整个人生。",  # 中文说明
        "q_en": "Would you be willing to try one tiny step with me?",  # 引导
        "q_zh": "愿意和我一起试一个很小的步骤吗？",  # 中文引导
    },
    "resource": {  # 阶段六：资源
        "en": "Resources", "zh": "资源",  # 阶段名
        "desc_en": "Point to people, exercises and hotlines that can carry more.",  # 说明
        "desc_zh": "给出可以承接更多压力的人、练习与热线。",  # 中文说明
        "q_en": "Shall we look at one resource you could use today?",  # 引导
        "q_zh": "要不要一起看看今天就能用上的一个资源？",  # 中文引导
    },
}  # 阶段表结束

# 每个阶段的开场话术（双语各三条，用哈希挑选，保证可复现又不过于机械）。
STAGE_OPENERS = {  # 阶段 -> 话术数组
    "listen": [  # 倾听阶段
        {"en": "Thank you for telling me. I'm here and I'm listening — take your time.",
         "zh": "谢谢你愿意说出来。我在这里听着，慢慢讲就好。"},  # 第一条
        {"en": "I'm glad you said it out loud. Nothing you tell me needs to be tidy.",
         "zh": "很感谢你说出口。你想说的不需要条理清楚。"},  # 第二条
        {"en": "That sounds like it has been sitting with you for a while. I'm listening.",
         "zh": "听起来这件事已经压在心里一阵子了。我在听。"},  # 第三条
    ],
    "reflect": [  # 复述阶段
        {"en": "So what I hear is: \"{quote}\". That sounds {emotion}.",
         "zh": "我听到的是：“{quote}”。这听起来很{emotion}。"},  # 第一条
        {"en": "Let me say it back: \"{quote}\" — is that the core of it?",
         "zh": "我复述一下：“{quote}”——这是最核心的部分吗？"},  # 第二条
        {"en": "If I understood you: \"{quote}\", and that feels {emotion}.",
         "zh": "如果我理解得对：“{quote}”，而这件事让你很{emotion}。"},  # 第三条
    ],
    "empathize": [  # 共情阶段
        {"en": "Feeling {emotion} in that situation is a completely human response — it is not a character flaw.",
         "zh": "在那样的处境里感到{emotion}，是再正常不过的反应，不是性格缺陷。"},  # 第一条
        {"en": "You don't have to earn the right to feel {emotion}. You already feel it, and that is enough to matter.",
         "zh": "你不需要为自己感到{emotion}而道歉。感受本身就已经值得被认真对待。"},  # 第二条
        {"en": "Carrying {emotion} alone is heavy. You are allowed to put a little of it down here.",
         "zh": "独自扛着{emotion}很沉。你可以在这里先放下一小部分。"},  # 第三条
    ],
    "explore": [  # 探索阶段
        {
            "en": "Let's look a bit closer. Which part of this is loudest right now — the situation, the people, or the voice in your head?",
            "zh": "我们靠近一点看：此刻最响的是哪一部分——处境本身、身边的人，还是你脑子里那个声音？"},  # 第一条
        {"en": "If this feeling had a shape, what would it look like, and when does it grow?",
         "zh": "如果这种感受有形状，它会像什么？它在什么时候会变大？"},  # 第二条
        {"en": "What would you want someone to understand about this that they usually miss?",
         "zh": "关于这件事，你最希望别人理解、但他们常常忽略的是什么？"},  # 第三条
    ],
    "suggest": [  # 建议阶段
        {
            "en": "One small step that often helps: write the thought down and mark what is fact and what is fear. Ten minutes is enough.",
            "zh": "一个常常有效的小步骤：把那个念头写下来，然后标出哪部分是事实、哪部分是恐惧。十分钟就够。"},  # 第一条
        {
            "en": "Try the 4-7-8 breathing in the Exercises page for two rounds. It slows the body first; the mind usually follows.",
            "zh": "去“练习”页做两轮 4-7-8 呼吸。先让身体慢下来，脑子通常会跟上。"},  # 第二条
        {
            "en": "Pick the smallest task you can finish in five minutes and do only that. Momentum is easier to borrow than motivation.",
            "zh": "挑一个五分钟能做完的最小任务，只做它。动力很难等来，惯性可以借。"},  # 第三条
    ],
    "resource": [  # 资源阶段
        {
            "en": "Besides talking with me, a real person can hold more than a chatbot. The Resources page lists hotlines and free services.",
            "zh": "除了和我聊，真实的人能承接得更多。“资源”页里列了热线和免费服务。"},  # 第一条
        {
            "en": "If the weight comes back tonight, the grounding exercise (5-4-3-2-1) can carry you through ten minutes.",
            "zh": "如果今晚那种沉重感又回来了，5-4-3-2-1 接地练习能陪你撑过十分钟。"},  # 第二条
        {"en": "A counsellor is not for 'serious cases only'. Going early makes the conversation shorter, not longer.",
         "zh": "心理咨询不是“严重了才去”。越早去，需要谈的时间反而越短。"},  # 第三条
    ],
}  # 话术表结束

# ---------------------------------------------------------------------------
# 二、意图分类（朴素贝叶斯）
# ---------------------------------------------------------------------------

# 双语句料：每个意图 4~5 条，覆盖口语化表达。NB 会用分词后的字/词作为特征。
INTENT_CORPUS = [  # (文本, 意图标签)
    ("hello there good morning", "greeting"),  # 打招呼
    ("hi i am here again", "greeting"),
    ("你好 在吗", "greeting"),
    ("早上好 我又来了", "greeting"),
    ("i feel terrible today everything is going wrong", "venting"),  # 倾诉
    ("i just need to talk to someone", "venting"),
    ("i cannot stop crying tonight", "venting"),
    ("我今天特别难受 什么都做不好", "venting"),
    ("我想说说心里的事 你能听吗", "venting"),
    ("i am anxious about my exam next week", "anxiety"),  # 焦虑
    ("i keep worrying about the future", "anxiety"),
    ("my heart races before every presentation", "anxiety"),
    ("考试让我很焦虑 我一直担心", "anxiety"),
    ("一想到答辩我就紧张 手都在抖", "anxiety"),
    ("i cannot sleep at night i keep waking up", "sleep"),  # 睡眠
    ("insomnia is ruining my days", "sleep"),
    ("我晚上睡不着 每天凌晨才睡", "sleep"),
    ("我失眠了 白天完全没有精神", "sleep"),
    ("my partner does not understand me", "relationship"),  # 关系
    ("my parents keep pressuring me about grades", "relationship"),
    ("we broke up last month", "relationship"),
    ("男朋友不理解我 我们总吵架", "relationship"),
    ("父母总逼我 我很难受", "relationship"),
    ("my workload is too heavy and my boss criticizes me", "work"),  # 学业 / 工作压力
    ("i am burnt out from work", "work"),
    ("工作压力太大 我加班到崩溃", "work"),
    ("导师一直批评我 我怕毕不了业", "work"),
    ("i am not good enough for anything", "selfdoubt"),  # 自我怀疑
    ("i feel worthless and like a failure", "selfdoubt"),
    ("我觉得自己很没用 比不上别人", "selfdoubt"),
    ("我很失败 什么都做不成", "selfdoubt"),
    ("i want to die", "crisis"),  # 危机
    ("i think about suicide almost every night", "crisis"),
    ("i hurt myself when it gets bad", "crisis"),
    ("我不想活了 我想结束这一切", "crisis"),
    ("我想自杀 我每天都想消失", "crisis"),
    ("thank you for listening it helped", "gratitude"),  # 感谢
    ("i feel a bit better now", "gratitude"),
    ("谢谢你的倾听 我好一点了", "gratitude"),
    ("what should i do next", "askhelp"),  # 求助
    ("can you help me calm down", "askhelp"),
    ("我该怎么办 你能帮我吗", "askhelp"),
    ("怎么才能放松下来", "askhelp"),
]  # 语料结束

# 意图的展示名（双语）与后续建议动作。
INTENT_META = {  # 意图 -> 元信息
    "greeting": {"en": "Greeting", "zh": "打招呼"},  # 打招呼
    "venting": {"en": "Venting", "zh": "情绪倾诉"},  # 倾诉
    "anxiety": {"en": "Anxiety", "zh": "焦虑"},  # 焦虑
    "sleep": {"en": "Sleep trouble", "zh": "睡眠困扰"},  # 睡眠
    "relationship": {"en": "Relationship", "zh": "人际 / 亲密关系"},  # 关系
    "work": {"en": "Study / work stress", "zh": "学业 / 工作压力"},  # 压力
    "selfdoubt": {"en": "Self-doubt", "zh": "自我怀疑"},  # 自我怀疑
    "crisis": {"en": "Crisis signal", "zh": "危机信号"},  # 危机
    "gratitude": {"en": "Gratitude", "zh": "感谢 / 好转"},  # 感谢
    "askhelp": {"en": "Asking for help", "zh": "主动求助"},  # 求助
}  # 意图表结束

# 模块加载时训练一次：把语料转成词列表 → 拟合多项式 NB（毫秒级，无需落盘）。
INTENT_MODEL = naive_bayes_fit([tokenize(text) for text, _ in INTENT_CORPUS],  # 文档：分词后的列表
                               [label for _, label in INTENT_CORPUS])  # 标签列表


def classify_intent(text):  # 意图分类
    """返回 (意图, 置信度, 全部类别概率)；空文本按倾诉处理。"""
    tokens = tokenize(text or "")  # 分词（中英混合统一处理）
    if not tokens:  # 没有任何有效词
        return "venting", 0.0, {}  # 默认按倾诉，置信度 0
    label, scores = naive_bayes_predict(INTENT_MODEL, tokens)  # 贝叶斯预测（对数得分）
    best = max(scores.values()) if scores else 0.0  # 最高对数得分
    exps = {key: math.exp(value - best) for key, value in scores.items()}  # 减去最大值再取指数，防溢出
    total = sum(exps.values()) or 1.0  # 归一化因子
    probs = {key: round(value / total, 4) for key, value in exps.items()}  # 转成概率分布
    return (label or "venting"), probs.get(label or "venting", 0.0), probs  # 返回预测结果


# ---------------------------------------------------------------------------
# 三、情绪与风险
# ---------------------------------------------------------------------------

# 情绪词典：比“正/负”更细，用于共情话术里的情绪命名。
EMOTION_LEXICON = {  # 情绪 -> 关键词列表
    "anxiety": {"en": "anxious", "zh": "焦虑",
                "words": ["anxious", "anxiety", "worried", "worry", "nervous", "panic", "stressed", "overwhelmed",
                          "tense", "紧张", "焦虑", "担心", "压力", "害怕", "不安", "慌"]},
    "sadness": {"en": "sad", "zh": "难过",
                "words": ["sad", "down", "depressed", "cry", "crying", "unhappy", "hurt", "empty", "失望", "难过",
                          "伤心", "哭", "沮丧", "低落", "委屈"]},
    "anger": {"en": "angry", "zh": "生气",
              "words": ["angry", "mad", "furious", "unfair", "annoyed", "hate", "生气", "愤怒", "烦", "气死", "不公平",
                        "讨厌"]},
    "loneliness": {"en": "lonely", "zh": "孤独",
                   "words": ["alone", "lonely", "nobody", "no one", "isolated", "孤独", "没人", "一个人", "孤单"]},
    "fatigue": {"en": "exhausted", "zh": "疲惫",
                "words": ["tired", "exhausted", "insomnia", "awake", "sleep", "累", "疲惫", "失眠", "睡不着", "熬夜",
                          "没力气"]},
    "guilt": {"en": "guilty", "zh": "内疚",
              "words": ["guilty", "shame", "my fault", "blame myself", "sorry", "内疚", "自责", "羞耻", "都怪我",
                        "对不起"]},
    "hopeful": {"en": "hopeful", "zh": "期待",
                "words": ["hope", "better", "grateful", "thank", "happy", "proud", "希望", "感谢", "开心", "进步",
                          "好多了", "谢谢"]},
}  # 情绪词典结束


def detect_emotion(text):  # 情绪识别
    """返回命中词最多的情绪 id 与双语名；无命中时按情感分回退。"""
    low = (text or "").lower()  # 统一小写，英文不区分大小写
    best_id = None  # 命中最多的情绪
    best_hits = []  # 对应命中词
    for emo_id, meta in EMOTION_LEXICON.items():  # 遍历情绪词典
        hits = [word for word in meta["words"] if word in low]  # 统计命中词
        if len(hits) > len(best_hits):  # 更优
            best_id, best_hits = emo_id, hits  # 替换
    if best_id:  # 有明确情绪词
        meta = EMOTION_LEXICON[best_id]  # 取元信息
        return {"id": best_id, "en": meta["en"], "zh": meta["zh"], "hits": best_hits[:5]}  # 返回
    return {"id": "neutral", "en": "unsettled", "zh": "不安", "hits": []}  # 兜底：中性


# 高危词：出现即视为危机信号（不依赖情感分，防止“笑着谈自杀”被漏掉）。
HIGH_RISK_TERMS = [  # 高危短语
    "suicide", "kill myself", "killing myself", "want to die", "end my life",  # 英文
    "self harm", "self-harm", "hurt myself", "cut myself", "no reason to live",  # 英文
    "自杀", "不想活", "结束生命", "结束这一切", "活不下去", "自残", "割腕", "跳楼", "轻生",  # 中文
]  # 结束

# 中危词：累积多个则风险升高，但单个不足以判定危机。
MEDIUM_RISK_TERMS = [  # 中危短语
    "hopeless", "worthless", "cant go on", "can't go on", "give up", "numb",  # 英文
    "绝望", "撑不下去", "没意义", "活着好累", "消失", "无助", "崩溃", "扛不住",  # 中文
]  # 结束

# 保护性因素：出现时小幅降低风险，体现“评估而非贴标签”。
PROTECTIVE_TERMS = [  # 保护性短语
    "friend", "family", "therapy", "counsellor", "counselor", "better", "hope",  # 英文
    "朋友", "家人", "咨询", "老师", "好一些", "希望", "医生",  # 中文
]  # 结束

# 内置求助热线（公开信息，离线可用；库内只作参考，不承诺时效）。
HOTLINES = [  # 热线列表
    {"id": "cn_12356", "phone": "12356", "name_en": "China national psychological assistance hotline",
     "name_zh": "全国心理援助热线 12356", "hours_en": "24/7 (mainland China, available province by province)",
     "hours_zh": "24 小时（中国大陆，按省份逐步开通）"},
    {"id": "cn_beijing", "phone": "010-82951332", "name_en": "Beijing Suicide Research and Prevention Center",
     "name_zh": "北京心理危机研究与干预中心", "hours_en": "24/7", "hours_zh": "24 小时"},
    {"id": "cn_hope", "phone": "400-161-9995", "name_en": "Hope 24 hotline (China)", "name_zh": "希望 24 热线",
     "hours_en": "24/7", "hours_zh": "24 小时"},
    {"id": "intl_988", "phone": "988", "name_en": "US 988 Suicide & Crisis Lifeline",
     "name_zh": "美国 988 心理危机热线", "hours_en": "24/7 (US)", "hours_zh": "24 小时（美国）"},
    {"id": "intl_befrienders", "phone": "116 123", "name_en": "Samaritans (UK and others)",
     "name_zh": "Samaritans 倾听热线（英国等）", "hours_en": "24/7", "hours_zh": "24 小时"},
    {"id": "emergency", "phone": "120 / 110", "name_en": "Local emergency services (mainland China)",
     "name_zh": "本地急救 / 报警（中国大陆）", "hours_en": "24/7", "hours_zh": "24 小时"},
]  # 结束

# 统一的边界声明：每次对话与资源页都会带上，避免被误解为医疗服务。
DISCLAIMER_EN = ("This companion offers emotional support and structured self-help only. "
                 "It cannot diagnose or treat any condition and is not a substitute for professional help. "
                 "If you are in danger, contact local emergency services or a crisis hotline immediately.")
DISCLAIMER_ZH = ("本机器人只提供情绪陪伴与结构化自助练习，不能诊断或治疗任何疾病，也不能替代专业帮助。"
                 "如果你处于危险之中，请立即联系当地急救或心理危机热线。")


def assess_risk(message, sentiment, state):  # 风险评分
    """三因子加权：高危词 + 情感分数 + 连续负向轮数，返回 0~1 与可解释原因。"""
    low = (message or "").lower()  # 小写化
    score = 0.0  # 风险分初值
    reasons = []  # 可解释原因列表
    high_hits = [term for term in HIGH_RISK_TERMS if term in low]  # 高危词命中
    if high_hits:  # 命中高危词
        score += 0.86  # 直接拉到高危区间
        reasons.append({"id": "high_terms", "hits": high_hits[:4],  # 原因：高危词
                        "en": "Explicit self-harm or suicide language detected.",  # 英文解释
                        "zh": "检测到明确的自伤 / 自杀相关表达。"})  # 中文解释
    med_hits = [term for term in MEDIUM_RISK_TERMS if term in low]  # 中危词命中
    if med_hits:  # 有中危词
        score += min(0.42, 0.14 * len(med_hits))  # 每个加 0.14，最多 0.42
        reasons.append({"id": "medium_terms", "hits": med_hits[:4],  # 原因：中危词
                        "en": "Hopelessness or being overwhelmed is expressed.",  # 英文
                        "zh": "表达出明显的无望感或被压垮的感觉。"})  # 中文
    if sentiment["score"] < -0.18:  # 情感明显负向
        add = min(0.22, abs(sentiment["score"]) * 0.45)  # 负向越强加得越多
        score += add  # 累加
        reasons.append({"id": "sentiment", "value": sentiment["score"],  # 原因：情感分
                        "en": "Sentiment score %s is clearly negative." % sentiment["score"],  # 英文
                        "zh": "情感得分 %s，处于明显负向区间。" % sentiment["score"]})  # 中文
    streak = int(state.get("negative_streak", 0))  # 之前连续负向轮数
    if streak >= 2:  # 连续三轮及以上
        score += min(0.18, 0.06 * (streak - 1))  # 每多一轮加 0.06
        reasons.append({"id": "streak", "value": streak + 1,  # 原因：连续负向
                        "en": "This is the %dth consecutive negative message." % (streak + 1),  # 英文
                        "zh": "这已经是连续第 %d 条负向表达。" % (streak + 1)})  # 中文
    protective = [term for term in PROTECTIVE_TERMS if term in low]  # 保护性因素
    if protective and not high_hits:  # 有保护因素且无高危词
        score *= 0.88  # 小幅下调（不掩盖高危）
        reasons.append({"id": "protective", "hits": protective[:3],  # 原因：保护因素
                        "en": "Protective factors are present (support or hopeful signs).",  # 英文
                        "zh": "存在保护性因素（有人支持或出现好转迹象）。"})  # 中文
    score = round(max(0.0, min(1.0, score)), 3)  # 夹到 0~1
    if score >= 0.75:  # 阈值分级
        level = "critical"  # 危急
    elif score >= 0.5:  # 阈值
        level = "high"  # 高
    elif score >= 0.28:  # 阈值
        level = "moderate"  # 中
    else:  # 其余
        level = "low"  # 低
    return {"score": score, "level": level, "reasons": reasons}  # 返回风险结构


def _next_stage(state, intent, risk):  # 状态机推进
    """按轮次推进阶段，并根据意图 / 风险做跳转（危机直接进入资源阶段）。"""
    turn = int(state.get("turn", 0))  # 已完成轮数
    if risk["level"] in ("critical", "high"):  # 高危优先
        return "resource"  # 直接给资源与热线
    if intent == "crisis":  # 危机意图
        return "resource"  # 同样进入资源阶段
    if intent == "greeting" and turn == 0:  # 第一次打招呼
        return "listen"  # 只做倾听
    if intent == "gratitude":  # 用户表达好转
        return "resource" if turn >= 2 else "empathize"  # 给资源或继续共情
    if intent in ("sleep", "work", "anxiety") and turn >= 2:  # 具体困扰且已建立连接
        return "suggest"  # 直接给可执行建议
    if risk["level"] == "moderate" and turn >= 1:  # 中度风险
        return "suggest"  # 尽早给稳定化建议
    if intent in ("venting", "selfdoubt", "relationship") and turn < 3:  # 情绪类倾诉早期
        return STAGES[min(turn + 1, 2)]  # 复述 / 共情
    return STAGES[min(turn, len(STAGES) - 1)]  # 正常顺序推进


def _pick(variants, message):  # 稳定挑选话术
    """用消息哈希取模选择模板：同一句话得到同一回复，不同话得到不同措辞。"""
    digest = hashlib.md5((message or "").encode("utf-8")).hexdigest()  # MD5 十六进制摘要
    index = int(digest[:8], 16) % max(1, len(variants))  # 取模得到下标
    return variants[index]  # 返回选中的模板


def _quote(message, limit=70):  # 截取用户原话用于复述
    """去掉换行、压缩空白并截断，避免气泡过长。"""
    text = re.sub(r"\s+", " ", message or "").strip()  # 压缩空白
    if len(text) > limit:  # 超长
        text = text[:limit] + "…"  # 截断并加省略号
    return text  # 返回


def compose_reply(message, sentiment, emotion, intent, confidence, risk, state):  # 生成回复
    """返回完整回复结构（双语正文、阶段、追问建议）。"""
    stage = _next_stage(state, intent, risk)  # 计算本轮阶段
    quote = _quote(message)  # 复述用的原话
    opener = STAGE_OPENERS[stage]  # 取该阶段话术组
    chosen = _pick(opener, message)  # 稳定挑选一条
    meta = STAGE_META[stage]  # 阶段元信息
    emo_en = emotion["en"] if emotion["id"] != "neutral" else "unsettled"  # 英文情绪词
    emo_zh = emotion["zh"] if emotion["id"] != "neutral" else "不安"  # 中文情绪词
    body_en = chosen["en"].format(quote=quote, emotion=emo_en)  # 英文正文
    body_zh = chosen["zh"].format(quote=quote, emotion=emo_zh)  # 中文正文
    # 危机场景：正文叠加安全指引与热线，明确“不是替代专业帮助”。
    if risk["level"] in ("critical", "high"):  # 高危分支
        top = HOTLINES[:3]  # 取前三条热线
        phones_en = "; ".join("%s (%s)" % (h["name_en"], h["phone"]) for h in top)  # 英文热线串
        phones_zh = "；".join("%s（%s）" % (h["name_zh"], h["phone"]) for h in top)  # 中文热线串
        body_en = (
                "I need to pause the usual conversation for a moment, because what you describe sounds like real danger, "
                "and your safety matters more than anything else here.\n"
                "Please reach a human right now: %s.\n"
                "If you might act on these thoughts, call local emergency services or go to the nearest emergency department.\n"
                "If you can, tell one person near you that you are not safe tonight, and stay with them." % phones_en)  # 英文
        body_zh = ("我需要先暂停日常对话，因为你描述的听起来是真实的危险，而你的安全比任何内容都重要。\n"
                   "请现在就联系一个真实的人：%s。\n"
                   "如果你可能会付诸行动，请拨打当地急救电话或前往最近的急诊。\n"
                   "如果可以，把“我今晚不安全”告诉身边一个人，并和他们待在一起。" % phones_zh)  # 中文
    # 一般场景：在结尾补一个具体可执行的小建议（建议/资源阶段）。
    tips = []  # 双语建议列表
    if stage in ("suggest", "resource") and risk["level"] not in ("critical", "high"):  # 仅在安全场景补充
        tips = _tips_for(intent)  # 按意图取建议
    question_en = meta["q_en"]  # 英文追问
    question_zh = meta["q_zh"]  # 中文追问
    reply_en = body_en + "\n\n" + question_en  # 拼英文回复
    reply_zh = body_zh + "\n\n" + question_zh  # 拼中文回复
    return {  # 组装返回
        "stage": stage,  # 当前阶段 id
        "stage_en": meta["en"], "stage_zh": meta["zh"],  # 阶段名
        "reply_en": reply_en, "reply_zh": reply_zh,  # 双语正文
        "emotion": {"id": emotion["id"], "en": emo_en, "zh": emo_zh},  # 情绪
        "tips": tips,  # 建议
        "question_en": question_en, "question_zh": question_zh,  # 追问
        "need_hotline": risk["level"] in ("critical", "high"),  # 是否需要展示热线
    }  # 结束


def _tips_for(intent):  # 按意图给建议
    """返回 2~3 条双语小建议，全部离线内置。"""
    table = {  # 意图 -> 建议
        "sleep": [  # 睡眠
            {"en": "Keep a fixed wake-up time even after a bad night; sleep pressure rebuilds from it.",
             "zh": "即使昨晚没睡好，也固定起床时间；睡眠压力靠它重建。"},
            {"en": "Put screens away 40 minutes before bed and write tomorrow's worries on paper.",
             "zh": "睡前 40 分钟离开屏幕，把明天的担心写在纸上。"},
        ],
        "anxiety": [  # 焦虑
            {
                "en": "Name the worst case, the best case and the most likely case — anxiety lives in the unlabeled worst case.",
                "zh": "写下最坏、最好、最可能三种结果——焦虑常藏在没被命名的“最坏”里。"},
            {"en": "Try two rounds of 4-7-8 breathing before the next task.", "zh": "下一个任务前做两轮 4-7-8 呼吸。"},
        ],
        "work": [  # 压力
            {"en": "Split the deadline into three checkpoints and only look at the next one.",
             "zh": "把截止日期拆成三个检查点，只看下一个。"},
            {"en": "Write down exactly what was criticized; separate the task from your worth.",
             "zh": "把被批评的具体内容写下来，把“任务”与“你的价值”分开。"},
        ],
        "relationship": [  # 关系
            {"en": "Use one sentence of the form: 'When X happened, I felt Y, and I need Z.'",
             "zh": "用一句话表达：“当 X 发生时，我感到 Y，我需要 Z。”"},
            {"en": "Ask for a 10-minute conversation instead of a full resolution tonight.",
             "zh": "今晚只要求十分钟的对话，而不是一次彻底解决。"},
        ],
        "selfdoubt": [  # 自我怀疑
            {"en": "Write three facts you can verify today; self-worth needs evidence, not slogans.",
             "zh": "写下今天三件可被验证的事实；自我价值需要证据，而不是口号。"},
            {"en": "Talk to yourself the way you would talk to a friend in the same situation.",
             "zh": "用你会对同样处境的朋友说话的方式对自己说。"},
        ],
        "venting": [  # 倾诉
            {"en": "Set a 10-minute timer and let everything out on paper; then close the notebook.",
             "zh": "设 10 分钟计时，把一切写在纸上；然后合上本子。"},
            {"en": "Move your body for five minutes — walking changes the pace of rumination.",
             "zh": "动五分钟身体——走动会改变反刍的节奏。"},
        ],
    }  # 表结束
    if intent in table:  # 命中意图
        return table[intent]  # 返回对应建议
    return [  # 通用建议
        {"en": "Pick one small step you can finish in five minutes, and do only that.",
         "zh": "挑一个五分钟能完成的小步骤，只做它。"},
        {"en": "If the feeling stays heavy for more than two weeks, consider talking to a counsellor.",
         "zh": "如果这种沉重感持续两周以上，考虑找心理咨询师聊聊。"},
    ]  # 返回


def _safety_suggestions():  # 危机场景的固定建议
    """高危时必须给出的行动项（有序，从最快到最慢）。"""
    return [  # 返回列表
        {"en": "Call a crisis hotline now (see the numbers above).", "zh": "现在拨打危机热线（见上方号码）。"},
        {"en": "Move away from anything you could use to hurt yourself, and stay with another person.",
         "zh": "远离可能伤害自己的物品，并与另一个人待在一起。"},
        {"en": "If you have already acted, call emergency services immediately.",
         "zh": "如果你已经采取了行动，请立即拨打急救电话。"},
    ]  # 结束


# ---------------------------------------------------------------------------
# 四、会话状态管理
# ---------------------------------------------------------------------------

# 进程内会话表：{key: state}；登录用户额外持久化到 kv，重启后仍能延续阶段。
SESSIONS = {}  # 内存字典
SESSION_TTL = 6 * 3600  # 六小时无活动即视为过期


def _store():  # 取数据仓库
    """从 Flask app 扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户（可为 None）
    """优先 Authorization: Bearer，其次 Cookie；未登录返回 None。"""
    header = request.headers.get("Authorization", "")  # 读取请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 两种令牌来源
    return _store().get_session_user(token) if token else None  # 查询会话表


def _session_key(user, session_id):  # 计算会话键
    """登录用户用 uid（跨设备连续），游客用前端生成的 session_id。"""
    if user:  # 已登录
        return "user:%d" % user["id"]  # 按用户
    return "guest:%s" % (session_id or "anon")  # 按会话


def _load_state(user, session_id):  # 读取会话状态
    """返回状态字典；内存没有则尝试 kv，最后给默认值。"""
    key = _session_key(user, session_id)  # 计算键
    state = SESSIONS.get(key)  # 先查内存
    if state is None and user:  # 内存没有且已登录
        state = _store().get_kv("mind_state:%d" % user["id"], None)  # 查持久化配置
    if not state:  # 仍然没有
        state = {"turn": 0, "stage": "listen", "negative_streak": 0, "risk_max": 0.0, "at": time.time()}  # 默认状态
    state["at"] = time.time()  # 刷新活跃时间
    SESSIONS[key] = state  # 写回内存
    return state  # 返回


def _save_state(user, session_id, state):  # 保存会话状态
    """写内存 + （登录用户）写 kv，并做简单的容量 / 过期清理。"""
    key = _session_key(user, session_id)  # 计算键
    SESSIONS[key] = state  # 更新内存
    if user:  # 登录用户
        _store().set_kv("mind_state:%d" % user["id"], state)  # 持久化
    if len(SESSIONS) > 400:  # 防止无限增长
        now = time.time()  # 当前时间
        for k in [k for k, v in SESSIONS.items() if now - v.get("at", now) > SESSION_TTL]:  # 找出过期项
            SESSIONS.pop(k, None)  # 删除
    return state  # 返回


# ---------------------------------------------------------------------------
# 五、情绪打卡与 EMA 趋势
# ---------------------------------------------------------------------------

MOOD_ALPHA = 0.35  # EMA 平滑系数：越大越敏感


def _mood_points(records):  # 打卡序列 + EMA
    """把记录（倒序）转成升序序列，并逐点计算指数滑动平均。"""
    ordered = sorted(records, key=lambda r: r["id"])  # 按 id 升序即时间升序
    points = []  # 结果
    ema = None  # 上一个 EMA 值
    for rec in ordered:  # 遍历记录
        payload = rec.get("payload") or {}  # 取业务数据
        score = int(payload.get("score", 3))  # 分数 1~5
        score = max(1, min(5, score))  # 夹取，防止脏数据
        norm = (score - 1) / 4.0  # 归一化到 0~1
        ema = norm if ema is None else (MOOD_ALPHA * norm + (1 - MOOD_ALPHA) * ema)  # EMA 递推
        points.append({  # 记录一个点
            "id": rec["id"],  # 记录 id
            "at": rec.get("created_at"),  # 时间
            "score": score,  # 原始分
            "ema": round(ema, 4),  # EMA
            "tags": payload.get("tags") or [],  # 标签
            "note": payload.get("note") or "",  # 备注
        })  # 结束
    return points, (round(ema, 4) if ema is not None else None), ordered  # 返回


def _mood_stats(points):  # 打卡统计
    """返回均值、最高/最低、趋势（比较前半与后半 EMA 斜率）与标签分布。"""
    if not points:  # 空数据
        return {"count": 0, "average": 0.0, "ema": None, "trend": "flat",  # 基础字段
                "trend_en": "No data yet", "trend_zh": "还没有打卡数据",  # 趋势文案
                "distribution": [0, 0, 0, 0, 0], "tags": []}  # 分布
    scores = [p["score"] for p in points]  # 分数列表
    average = round(sum(scores) / float(len(scores)), 2)  # 平均分
    distribution = [scores.count(i) for i in range(1, 6)]  # 1~5 分布
    half = max(1, len(points) // 2)  # 中点
    first = sum(p["ema"] for p in points[:half]) / float(half)  # 前半 EMA 均值
    last_slice = points[half:] or points[-1:]  # 后半段（至少一个点）
    last = sum(p["ema"] for p in last_slice) / float(len(last_slice))  # 后半 EMA 均值
    delta = last - first  # 变化量
    if delta > 0.04:  # 明显上升
        trend, t_en, t_zh = "up", "Improving", "在好转"  # 趋势
    elif delta < -0.04:  # 明显下降
        trend, t_en, t_zh = "down", "Declining", "在下降"  # 趋势
    else:  # 平稳
        trend, t_en, t_zh = "flat", "Stable", "基本平稳"  # 趋势
    tag_counts = {}  # 标签计数
    for point in points:  # 遍历
        for tag in point["tags"]:  # 每个标签
            tag_counts[tag] = tag_counts.get(tag, 0) + 1  # 累加
    tags = sorted(tag_counts.items(), key=lambda kv: -kv[1])[:8]  # 取前 8 个高频标签
    return {"count": len(points), "average": average, "ema": points[-1]["ema"],  # 基本统计
            "best": max(scores), "worst": min(scores),  # 最好 / 最差
            "trend": trend, "trend_en": t_en, "trend_zh": t_zh,  # 趋势
            "delta": round(delta, 4),  # 变化量
            "distribution": distribution,  # 分布
            "tags": [{"tag": t, "count": c} for t, c in tags]}  # 标签


# ---------------------------------------------------------------------------
# 六、练习与资源（内置数据）
# ---------------------------------------------------------------------------

# 认知扭曲词典：CBT 三栏表里用来“给思维陷阱命名”。
DISTORTIONS = [  # 列表
    {"id": "catastrophizing", "en": "Catastrophizing", "zh": "灾难化",
     "hint_en": "You jump to the worst possible outcome as if it were certain.",
     "hint_zh": "直接把结果推演到最坏，并当成必然。"},
    {"id": "all_or_nothing", "en": "All-or-nothing thinking", "zh": "非黑即白",
     "hint_en": "Anything short of perfect counts as failure.", "hint_zh": "只要不完美就算失败。"},
    {"id": "mind_reading", "en": "Mind reading", "zh": "读心术",
     "hint_en": "You assume you know what others think about you.", "hint_zh": "假定自己知道别人怎么想。"},
    {"id": "should", "en": "Should statements", "zh": "应该式思维",
     "hint_en": "'I should' turns a preference into an obligation.", "hint_zh": "把“我希望”变成了“我必须”。"},
    {"id": "labeling", "en": "Labeling", "zh": "贴标签",
     "hint_en": "One behaviour becomes your whole identity ('I am a failure').",
     "hint_zh": "把一次行为变成整个人的定义（“我很失败”）。"},
    {"id": "filtering", "en": "Mental filter", "zh": "心理过滤",
     "hint_en": "Only the negative detail survives; the rest is discarded.", "hint_zh": "只留下负面细节，其余全部忽略。"},
    {"id": "personalization", "en": "Personalization", "zh": "过度自责",
     "hint_en": "You take responsibility for things outside your control.",
     "hint_zh": "把不受自己控制的事都算成自己的错。"},
    {"id": "emotional_reasoning", "en": "Emotional reasoning", "zh": "情绪化推理",
     "hint_en": "'I feel it, so it must be true.'", "hint_zh": "“我感觉如此，所以它就是真的。”"},
]  # 结束

# 练习库：CBT 三栏表、4-7-8 呼吸、5-4-3-2-1 接地、以及三个日常小练习。
EXERCISES = {  # 练习数据
    "cbt": {  # 三栏表
        "title_en": "CBT three-column worksheet",  # 英文标题
        "title_zh": "CBT 三栏表",  # 中文标题
        "intro_en": "Separate the situation from the interpretation. Fill one row after a difficult moment, not during it.",
        "intro_zh": "把“处境”和“解释”分开。在难受之后再填，而不是在难受当中填。",
        "columns": [  # 三栏定义
            {"id": "situation", "en": "Situation", "zh": "情境",
             "hint_en": "What happened, in camera language: who, where, what was said.",
             "hint_zh": "像摄像机一样描述：谁、在哪、说了什么。"},
            {"id": "thought", "en": "Automatic thought", "zh": "自动念头",
             "hint_en": "The first sentence that appeared in your head, verbatim.",
             "hint_zh": "脑子里冒出的第一句话，原封不动写下来。"},
            {"id": "balanced", "en": "Balanced thought", "zh": "平衡回应",
             "hint_en": "What a fair witness would say — not positive, just accurate.",
             "hint_zh": "一个公正的旁观者会怎么说——不是正能量，而是准确。"},
        ],
        "questions_en": ["What is the evidence for it?", "What is the evidence against it?",
                         "What would I tell a friend?", "Will this matter in a week?"],
        "questions_zh": ["支持它的证据是什么？", "反对它的证据是什么？",
                         "如果是朋友，我会怎么说？", "一周后这件事还重要吗？"],
        "distortions": DISTORTIONS,  # 扭曲类型
    },
    "breathing": {  # 呼吸训练
        "title_en": "4-7-8 breathing",  # 标题
        "title_zh": "4-7-8 呼吸训练",  # 标题中文
        "intro_en": "Inhale 4 seconds, hold 7, exhale 8. Two to four rounds are enough to lower arousal.",
        "intro_zh": "吸气 4 秒、屏息 7 秒、呼气 8 秒。两到四轮就能明显降低紧张度。",
        "rounds": 4,  # 建议轮数
        "phases": [  # 阶段定义
            {"id": "inhale", "en": "Inhale", "zh": "吸气", "seconds": 4},  # 吸气
            {"id": "hold", "en": "Hold", "zh": "屏息", "seconds": 7},  # 屏息
            {"id": "exhale", "en": "Exhale", "zh": "呼气", "seconds": 8},  # 呼气
        ],
        "note_en": "The long exhale is what triggers the parasympathetic response. Stop if you feel dizzy.",
        "note_zh": "关键是“呼气更长”，它才会启动副交感神经。若头晕请停止。",
    },
    "grounding": {  # 接地练习
        "title_en": "5-4-3-2-1 grounding",  # 标题
        "title_zh": "5-4-3-2-1 接地练习",  # 标题中文
        "intro_en": "When thoughts race, come back through the senses in this order.",
        "intro_zh": "当思绪加速时，按这个顺序通过感官回到当下。",
        "steps": [  # 五步
            {"id": "see", "count": 5, "en": "Name 5 things you can see", "zh": "说出 5 样看得见的东西"},
            {"id": "touch", "count": 4, "en": "Name 4 things you can touch", "zh": "说出 4 样能碰到的东西"},
            {"id": "hear", "count": 3, "en": "Name 3 sounds you can hear", "zh": "说出 3 种听见的声音"},
            {"id": "smell", "count": 2, "en": "Name 2 smells you can notice", "zh": "说出 2 种闻到的气味"},
            {"id": "taste", "count": 1, "en": "Name 1 taste in your mouth", "zh": "说出 1 种嘴里的味道"},
        ],
    },
    "practices": [  # 日常小练习
        {"id": "thought_record", "minutes": 10, "en": "Thought record: one row of the CBT worksheet.",
         "zh": "念头记录：写一行 CBT 三栏表。"},
        {"id": "walk", "minutes": 15, "en": "Brisk walk without headphones; notice three sounds.",
         "zh": "不戴耳机快走 15 分钟，留意三种声音。"},
        {"id": "sleep_wind_down", "minutes": 20, "en": "Write tomorrow's three tasks, then stop planning.",
         "zh": "写下明天的三件事，然后停止规划。"},
        {"id": "kind_message", "minutes": 5, "en": "Send one honest message to a person you trust.",
         "zh": "给一个信任的人发一条真实的近况。"},
    ],
}  # 练习数据结束

# 资源库：文章 + 自助要点 + 热线。
ARTICLES = [  # 文章列表
    {"id": "anxiety101", "tags": ["anxiety"],  # 焦虑入门
     "title_en": "Anxiety is a body alarm, not a prediction", "title_zh": "焦虑是身体的警报，不是预言",
     "body_en": "Anxiety prepares you for threat. It raises heart rate, narrows attention and makes worst cases feel likely. Because the body speaks first, physical down-regulation (long exhale, cold water, walking) usually works faster than arguing with the thought.",
     "body_zh": "焦虑是身体为威胁做的准备：心率上升、注意力收窄，并把最坏结果显得很可能。因为身体先说话，所以物理调节（延长呼气、冷水、走动）通常比和念头辩论更快见效。"},
    {"id": "sleep", "tags": ["sleep"],  # 睡眠
     "title_en": "Sleep pressure: why trying harder fails", "title_zh": "睡眠压力：为什么“努力睡”反而睡不着",
     "body_en": "Sleep is driven by accumulated adenosine and a circadian clock, not by willpower. A fixed wake-up time and a dark, cool room rebuild both. If you are awake more than 20 minutes, leave the bed and do something dull until sleepy.",
     "body_zh": "睡眠由累积的腺苷与生物钟驱动，而不是意志力。固定起床时间、黑暗凉爽的房间能重建这两者。躺了 20 分钟还睡不着，就离开床做点无聊的事，困了再回来。"},
    {"id": "low_mood", "tags": ["sadness"],  # 低落
     "title_en": "Low mood: behaviour first, motivation later", "title_zh": "情绪低落：先行动，动力随后到",
     "body_en": "Withdrawal feels protective but removes the very experiences that lift mood. Behavioural activation asks for one small, scheduled activity regardless of motivation, then measures the mood afterwards.",
     "body_zh": "回避看似在保护自己，却同时拿走了能改善情绪的经验。行为激活要求你在没有动力时也安排一个小活动，然后回头测量情绪变化。"},
    {"id": "self_criticism", "tags": ["selfdoubt"],  # 自我批评
     "title_en": "The inner critic uses a biased dataset", "title_zh": "内心的批评者用了一份有偏的数据",
     "body_en": "Self-criticism feels credible because it is familiar. Test it: list three pieces of evidence it ignores, and rewrite the sentence the way a fair observer would.",
     "body_zh": "自我批评之所以可信，只是因为它熟悉。检验它：列出它忽略的三个证据，再用公正旁观者的语气重写那句话。"},
    {"id": "relationships", "tags": ["relationship"],  # 关系
     "title_en": "Requests, not accusations", "title_zh": "提请求，而不是下判决",
     "body_en": "Accusations trigger defence; requests invite cooperation. 'When X happened, I felt Y, and I need Z' keeps the other person in the conversation instead of on trial.",
     "body_zh": "指责会触发防御，请求才会邀请合作。“当 X 发生时，我感到 Y，我需要 Z”能把对方留在对话里，而不是放在被告席上。"},
    {"id": "breathing_science", "tags": ["anxiety", "sleep"],  # 呼吸原理
     "title_en": "Why a longer exhale calms you", "title_zh": "为什么“呼气更长”能让你平静",
     "body_en": "Exhaling activates the vagus nerve and slows the heart. Making the out-breath roughly twice the in-breath is the simplest way to shift from sympathetic to parasympathetic dominance.",
     "body_zh": "呼气会激活迷走神经、减慢心率。让呼气时长约为吸气的两倍，是从交感兴奋转向副交感主导的最简单方法。"},
    {"id": "when_to_seek_help", "tags": ["help"],  # 何时求助
     "title_en": "When self-help is not enough", "title_zh": "什么时候自助不够用",
     "body_en": "Seek professional help if low mood or anxiety lasts most of the day for more than two weeks, if sleep or appetite change sharply, if work or study collapses, or if thoughts of self-harm appear. Going early shortens the treatment, not lengthens it.",
     "body_zh": "如果低落或焦虑几乎整日持续超过两周、睡眠或食欲明显改变、学业或工作无法维持，或出现自伤念头，就该寻求专业帮助。越早去，治疗时间越短而不是越长。"},
    {"id": "supporting_friend", "tags": ["help"],  # 如何陪人
     "title_en": "Supporting a friend without fixing them", "title_zh": "陪伴朋友，而不是修理他",
     "body_en": "Ask directly, listen without rushing to solutions, and stay in contact afterwards. If there is any risk of self-harm, ask plainly and help them reach a hotline or a clinician — asking does not plant the idea.",
     "body_zh": "直接询问、先听而不急着给方案、事后持续联系。如果存在自伤风险，就直白地问，并帮他联系热线或医生——询问不会“种下”念头。"},
]  # 文章结束

# 正念脚本：不需要音频，纯文本引导（离线可用）。
MINDFULNESS = [  # 列表
    {"id": "three_minute", "minutes": 3,  # 三分钟呼吸空间
     "title_en": "Three-minute breathing space", "title_zh": "三分钟呼吸空间",
     "script_en": ["Sit upright and notice what is present: thoughts, feelings, body sensations.",
                   "Gather attention on the breath at the belly, one breath at a time.",
                   "Expand attention to the whole body, then to the room, then open your eyes."],
     "script_zh": ["坐直，先注意当下的念头、情绪与身体感觉。",
                   "把注意力收到腹部的呼吸上，一次只跟一次呼吸。",
                   "再把注意力扩展到整个身体、整个房间，然后睁开眼睛。"]},
    {"id": "body_scan", "minutes": 8,  # 身体扫描
     "title_en": "Eight-minute body scan", "title_zh": "八分钟身体扫描",
     "script_en": ["Lie down and let the body be supported by the floor.",
                   "Move attention from feet to head, naming each area without changing it.",
                   "When the mind wanders, note 'thinking' and return to the last area."],
     "script_zh": ["躺下，让身体被地面支撑。",
                   "从脚到头依次注意每个区域，只命名、不改变。",
                   "发现走神时，轻声标记“在想”，再回到上一个区域。"]},
]  # 结束


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------

@bp.post("/engine/chat")  # 多轮共情对话
def chat():  # 视图函数
    """接收一句话，返回共情回复、情绪、意图、风险与阶段。"""
    data = request.get_json(silent=True) or {}  # 宽容解析请求体
    message = (data.get("message") or "").strip()  # 取用户输入
    if not message:  # 空消息
        return jsonify({"ok": False, "error": "message required"}), 400  # 返回 400
    if len(message) > 2000:  # 长度限制，防止滥用
        message = message[:2000]  # 截断
    session_id = (data.get("session_id") or "").strip()[:64]  # 前端会话 id（游客用）
    user = _current_user()  # 当前用户
    state = _load_state(user, session_id)  # 读取状态
    sentiment = sentiment_analyze(message)  # 情感词典分析
    emotion = detect_emotion(message)  # 细粒度情绪
    intent, confidence, probs = classify_intent(message)  # 贝叶斯意图分类
    risk = assess_risk(message, sentiment, state)  # 风险评分
    reply = compose_reply(message, sentiment, emotion, intent, confidence, risk, state)  # 生成回复
    # 更新状态：轮次 +1、记录阶段、更新连续负向计数与历史最高风险。
    new_turn = int(state.get("turn", 0)) + 1  # 轮次加一
    streak = int(state.get("negative_streak", 0))  # 旧连续负向
    if sentiment["score"] < -0.15:  # 本轮明显负向
        streak += 1  # 累加
    else:  # 否则
        streak = 0  # 归零
    state.update({"turn": new_turn, "stage": reply["stage"], "negative_streak": streak,  # 写回状态
                  "risk_max": max(float(state.get("risk_max", 0.0)), risk["score"])})  # 历史最高风险
    _save_state(user, session_id, state)  # 持久化
    tips = reply["tips"] if reply["tips"] else (_safety_suggestions() if reply["need_hotline"] else [])  # 建议
    hotlines = HOTLINES[:4] if reply["need_hotline"] else []  # 高危才下发热线
    payload = {  # 返回结构
        "reply_en": reply["reply_en"], "reply_zh": reply["reply_zh"],  # 双语回复
        "stage": {"id": reply["stage"], "en": reply["stage_en"], "zh": reply["stage_zh"],
                  "index": STAGES.index(reply["stage"]), "total": len(STAGES)},  # 阶段信息
        "sentiment": {"score": sentiment["score"], "label": sentiment["label"], "hits": sentiment["hits"]},  # 情感
        "emotion": reply["emotion"],  # 情绪
        "intent": {"id": intent, "en": INTENT_META.get(intent, {}).get("en", intent),  # 意图
                   "zh": INTENT_META.get(intent, {}).get("zh", intent),  # 意图中文
                   "confidence": round(confidence, 3), "distribution": probs},  # 置信度与分布
        "risk": {"score": risk["score"], "level": risk["level"], "reasons": risk["reasons"]},  # 风险
        "tips": tips,  # 建议
        "hotlines": hotlines,  # 热线
        "suggestions": ([{"en": t["en"], "zh": t["zh"]} for t in tips]),  # 下一步
        "turn": new_turn,  # 轮次
        "session_id": session_id,  # 会话 id
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 边界声明
    }  # 结束
    if user:  # 登录用户才落库
        _store().add_record(user["id"], "chat", {  # 保存对话轮次
            "message": message[:400],  # 用户原话（截断）
            "reply_en": reply["reply_en"][:600], "reply_zh": reply["reply_zh"][:600],  # 回复摘要
            "stage": reply["stage"], "sentiment": sentiment["score"],  # 阶段与情感
            "intent": intent, "risk_level": risk["level"], "risk_score": risk["score"],  # 意图与风险
        })  # 结束
        if risk["level"] in ("critical", "high"):  # 高危事件单独记录
            _store().add_record(user["id"], "risk_event", {  # 风险事件
                "level": risk["level"], "score": risk["score"],  # 等级与分数
                "reasons": risk["reasons"],  # 原因
                "preview": message[:200],  # 触发内容摘要
                "intent": intent, "action": "hotline_shown",  # 处理动作
            })  # 结束
            _store().log(user["username"], "mind_risk_event", {"level": risk["level"], "score": risk["score"]})  # 审计
        _store().log(user["username"], "mind_chat",
                     {"stage": reply["stage"], "intent": intent, "risk": risk["level"]})  # 审计
    return jsonify({"ok": True, "data": payload})  # 返回


@bp.post("/engine/session/reset")  # 重置对话阶段
def reset_session():  # 视图函数
    """把状态机退回倾听阶段（用户想重新开始一次对话时使用）。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    session_id = (data.get("session_id") or "").strip()[:64]  # 会话 id
    user = _current_user()  # 当前用户
    state = {"turn": 0, "stage": "listen", "negative_streak": 0, "risk_max": 0.0, "at": time.time()}  # 新状态
    _save_state(user, session_id, state)  # 保存
    if user:  # 审计
        _store().log(user["username"], "mind_session_reset")  # 记录
    return jsonify({"ok": True, "data": {"state": state}})  # 返回


@bp.post("/engine/mood")  # 情绪打卡（写入）
def add_mood():  # 视图函数
    """接收 1~5 分 + 标签 + 备注，保存并返回最新 EMA。"""
    data = request.get_json(silent=True) or {}  # 解析
    try:  # 分数必须是整数
        score = int(data.get("score"))  # 转换
    except (TypeError, ValueError):  # 非法输入
        return jsonify({"ok": False, "error": "score must be an integer 1-5"}), 400  # 400
    if score < 1 or score > 5:  # 范围校验
        return jsonify({"ok": False, "error": "score must be between 1 and 5"}), 400  # 400
    tags = data.get("tags") or []  # 标签
    if not isinstance(tags, list):  # 必须是数组
        tags = []  # 容错
    tags = [str(t)[:24] for t in tags[:8]]  # 限制数量与长度
    note = str(data.get("note") or "")[:500]  # 备注
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存到数据库
        _store().add_record(user["id"], "mood", {"score": score, "tags": tags, "note": note})  # 写入
        _store().log(user["username"], "mind_mood_check", {"score": score})  # 审计
    records = _store().list_records(user_id=user["id"], kind="mood", limit=200) if user else []  # 读取序列
    points, ema, _ = _mood_points(records)  # 计算序列与 EMA
    return jsonify({"ok": True, "data": {  # 返回
        "saved": bool(user), "score": score, "ema": ema,  # 保存结果与 EMA
        "count": len(points), "points": points[-60:],  # 最近 60 个点
        "stats": _mood_stats(points),  # 统计
    }})  # 结束


@bp.get("/engine/mood")  # 情绪趋势（读取）
def get_mood():  # 视图函数
    """返回打卡序列、EMA 曲线与统计；支持 ?days= 过滤。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"points": [], "stats": _mood_stats([]), "labels": []}})  # 空数据
    days = request.args.get("days", "30")  # 天数参数
    try:  # 解析
        days = max(1, min(int(days), 365))  # 夹取
    except ValueError:  # 非法
        days = 30  # 默认 30 天
    records = _store().list_records(user_id=user["id"], kind="mood", limit=400)  # 读取全部打卡
    points, ema, _ = _mood_points(records)  # 计算
    points = points[-days:] if len(points) > days else points  # 取最近 N 次
    labels = [str(p["at"])[5:10] for p in points]  # x 轴标签（月-日）
    return jsonify({"ok": True, "data": {  # 返回
        "points": points, "labels": labels, "ema": ema,  # 序列
        "stats": _mood_stats(points),  # 统计
        "alpha": MOOD_ALPHA,  # 平滑系数（前端展示公式用）
        "scale": [{"score": i, "en": ["Awful", "Low", "Okay", "Good", "Great"][i - 1],
                   "zh": ["很糟", "低落", "一般", "不错", "很好"][i - 1]} for i in range(1, 6)],  # 分数量表
    }})  # 结束


@bp.get("/engine/mood/tags")  # 常用标签
def mood_tags():  # 视图函数
    """返回预置标签（双语），前端做可点选 chip。"""
    tags = [  # 标签表
        {"id": "work", "en": "Work / study", "zh": "学业工作"},  # 学业
        {"id": "sleep", "en": "Sleep", "zh": "睡眠"},  # 睡眠
        {"id": "family", "en": "Family", "zh": "家人"},  # 家人
        {"id": "friends", "en": "Friends", "zh": "朋友"},  # 朋友
        {"id": "health", "en": "Health", "zh": "健康"},  # 健康
        {"id": "money", "en": "Money", "zh": "经济"},  # 经济
        {"id": "self", "en": "Self-image", "zh": "自我评价"},  # 自我
        {"id": "exercise", "en": "Exercise", "zh": "运动"},  # 运动
        {"id": "alone", "en": "Loneliness", "zh": "孤独"},  # 孤独
        {"id": "progress", "en": "Progress", "zh": "进展顺利"},  # 进展
    ]  # 结束
    return jsonify({"ok": True, "data": {"tags": tags}})  # 返回


@bp.get("/engine/exercises")  # 练习库
def exercises():  # 视图函数
    """返回 CBT 三栏表、呼吸训练、接地练习与日常练习。"""
    return jsonify({"ok": True, "data": EXERCISES})  # 直接返回内置数据


@bp.post("/engine/exercise/log")  # 记录练习完成
def log_exercise():  # 视图函数
    """保存一次练习（类型、时长、备注），用于历史页统计。"""
    data = request.get_json(silent=True) or {}  # 解析
    kind = str(data.get("type") or "cbt")[:24]  # 练习类型
    try:  # 时长必须是数字
        duration = int(data.get("duration") or 0)  # 转换
    except (TypeError, ValueError):  # 非法
        duration = 0  # 归零
    duration = max(0, min(duration, 3600))  # 夹取到一小时
    entry = dict(data.get("entry") or {})  # 填表内容（CBT）
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存
        _store().add_record(user["id"], "exercise", {"type": kind, "duration": duration,  # 记录
                                                     "entry": entry, "note": str(data.get("note") or "")[:400]})
        _store().log(user["username"], "mind_exercise", {"type": kind, "duration": duration})  # 审计
    return jsonify({"ok": True, "data": {"saved": bool(user), "type": kind, "duration": duration}})  # 返回


@bp.get("/engine/resources")  # 资源库
def resources():  # 视图函数
    """返回热线、文章、正念脚本、自助要点与免责声明。"""
    self_help = [  # 自助要点
        {"en": "Name the feeling before fixing it; unnamed feelings stay loud.",
         "zh": "先给情绪命名，再谈解决；没被命名的情绪会更响。"},
        {"en": "Change the body first: water, walk, longer exhale.", "zh": "先改变身体：喝水、走动、延长呼气。"},
        {"en": "Shrink the task until it starts.", "zh": "把任务缩小到“能开始”为止。"},
        {"en": "Tell one real person one true sentence today.", "zh": "今天对一个真实的人说一句真话。"},
        {"en": "Sleep and appetite are early warning signals; watch them weekly.",
         "zh": "睡眠与食欲是最早的信号，每周回看一次。"},
    ]  # 结束
    return jsonify({"ok": True, "data": {  # 返回
        "hotlines": HOTLINES,  # 热线
        "articles": ARTICLES,  # 文章
        "mindfulness": MINDFULNESS,  # 正念脚本
        "self_help": self_help,  # 自助要点
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 边界声明
    }})  # 结束


@bp.get("/engine/risk")  # 风险事件
def risk_events():  # 视图函数
    """普通用户看自己的风险事件；管理员加 ?all=1 看全部与统计。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    want_all = request.args.get("all") in ("1", "true", "yes")  # 是否要全部
    if want_all and user["role"] != "admin":  # 非管理员越权
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    if want_all:  # 管理员视图
        records = _store().list_records(kind="risk_event", limit=300)  # 全部风险事件
    else:  # 本人视图
        records = _store().list_records(user_id=user["id"], kind="risk_event", limit=100)  # 自己的
    events = []  # 结果
    for rec in records:  # 遍历
        payload = rec.get("payload") or {}  # 取数据
        events.append({"id": rec["id"], "at": rec.get("created_at"),  # 基础字段
                       "level": payload.get("level"), "score": payload.get("score"),  # 等级与分数
                       "reasons": payload.get("reasons") or [],  # 原因
                       "preview": payload.get("preview") or "",  # 摘要
                       "intent": payload.get("intent") or ""})  # 意图
    levels = {"critical": 0, "high": 0, "moderate": 0, "low": 0}  # 等级计数
    for event in events:  # 遍历事件
        if event["level"] in levels:  # 已知等级
            levels[event["level"]] += 1  # 计数
    by_day = {}  # 按天聚合
    for event in events:  # 遍历
        day = str(event["at"] or "")[:10]  # 日期前缀
        by_day[day] = by_day.get(day, 0) + 1  # 累加
    series = [{"day": day, "count": by_day[day]} for day in sorted(by_day)]  # 升序序列
    return jsonify({"ok": True, "data": {  # 返回
        "events": events, "levels": levels, "series": series[-14:],  # 事件与统计
        "total": len(events),  # 总数
        "scope": "all" if want_all else "self",  # 范围
    }})  # 结束
