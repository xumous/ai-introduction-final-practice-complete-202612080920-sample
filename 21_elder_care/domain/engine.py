# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 21《智慧社区养老陪伴机器人》的业务大脑。

项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 方言关键词映射：把吴语 / 川渝 / 粤语的常用说法映射成普通话（侬好→你好、困觉→睡觉），
   解决“老人说方言、系统听不懂”的第一个障碍；
2. 朴素贝叶斯意图分类：把老人一句话分到 问候 / 用药 / 身体不适 / 求助 / 闲聊 / 紧急 六类，
   用词袋 + 拉普拉斯平滑训练，输出各类对数得分（softmax 后即为概率）；
3. 规则引擎：在分类器之上叠加安全规则（胸痛、摔倒、喘不上气 → 直接判紧急），
   这是“白盒规则兜底 + 黑盒模型”的典型组合，医疗/养老场景必须这么做；
4. 定时调度：根据用药时间与频次计算“下一次该吃药的时刻”，前端每 20 秒轮询触发弹窗与语音播报；
5. 情感分析：对老人说的话与健康打卡的心情做极性判断，回复时先安抚再给建议。

设计原则：
- 全部离线，不联网，不调用任何大模型；所有语料与健康参考值都内置；
- 回复必须温和、简短（老人听不清长句），并且中英双语；
- 涉及健康的一切判断都标注“仅供参考、请遵医嘱”，不做诊断。
"""

# 标准库：日期时间用于用药提醒的下一次触发时间计算。
from datetime import datetime  # 时间运算
# 标准库：正则用于时间格式校验与方言替换。
import re  # 正则
# 标准库：深拷贝用于把内置居民种子安全地写入 kv（避免模块级常量被就地修改）。
import copy  # 深拷贝
# Flask：蓝图、请求、响应、当前应用。
from flask import Blueprint, request, jsonify, current_app  # Flask 组件

# 公共算法库：朴素贝叶斯、分词、情感分析。
from core.mini_ai import naive_bayes_fit, naive_bayes_predict  # 分类器
from core.ai_logic import tokenize, sentiment_analyze  # NLP 工具

# 蓝图：挂载到 /api 下，实际路径 /api/engine/...
bp = Blueprint("elder_care_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、方言词典（吴语 / 川渝 / 粤语 / 北方口语）
# 结构：方言说法 -> (普通话说法, 方言标签)。替换时按“词长优先”扫描，避免短词抢先替换。
# ---------------------------------------------------------------------------

DIALECT_MAP = {  # 方言 -> 普通话
    "侬好": ("你好", "wu"),  # 吴语：你好
    "侬": ("你", "wu"),  # 吴语：你
    "阿拉": ("我", "wu"),  # 吴语：我
    "晓得": ("知道", "wu"),  # 吴语：知道
    "勿晓得": ("不知道", "wu"),  # 吴语：不知道
    "困觉": ("睡觉", "wu"),  # 吴语：睡觉
    "哪能": ("怎么", "wu"),  # 吴语：怎么
    "做啥": ("做什么", "wu"),  # 吴语：做什么
    "蛮好": ("很好", "wu"),  # 吴语：很好
    "谢谢侬": ("谢谢你", "wu"),  # 吴语：谢谢你
    "明朝": ("明天", "wu"),  # 吴语：明天
    "今朝": ("今天", "wu"),  # 吴语：今天
    "夜里": ("晚上", "wu"),  # 吴语：晚上
    "吃力": ("累", "wu"),  # 吴语：累
    "适意": ("舒服", "wu"),  # 吴语：舒服
    "啥子": ("什么", "chuan"),  # 川渝：什么
    "莫得": ("没有", "chuan"),  # 川渝：没有
    "要得": ("好的", "chuan"),  # 川渝：好的
    "巴适": ("舒服", "chuan"),  # 川渝：舒服
    "晓得咯": ("知道了", "chuan"),  # 川渝：知道了
    "老汉": ("父亲", "chuan"),  # 川渝：父亲
    "莫慌": ("别慌", "chuan"),  # 川渝：别慌
    "靓": ("漂亮", "yue"),  # 粤语：漂亮
    "唔该": ("谢谢", "yue"),  # 粤语：谢谢
    "冇": ("没有", "yue"),  # 粤语：没有
    "睇": ("看", "yue"),  # 粤语：看
    "食饭": ("吃饭", "yue"),  # 粤语：吃饭
    "唔舒服": ("不舒服", "yue"),  # 粤语：不舒服
    "点解": ("为什么", "yue"),  # 粤语：为什么
    "俺": ("我", "north"),  # 北方：我
    "咋": ("怎么", "north"),  # 北方：怎么
    "啥": ("什么", "north"),  # 北方：什么
    "唠嗑": ("聊天", "north"),  # 北方：聊天
    "整": ("弄", "north"),  # 北方：弄
}  # 方言词典结束

DIALECT_LABELS = {  # 方言标签的双语名
    "wu": ("Wu (Shanghai)", "吴语"),  # 吴语
    "chuan": ("Southwest Mandarin", "川渝话"),  # 川渝
    "yue": ("Cantonese", "粤语"),  # 粤语
    "north": ("Northern colloquial", "北方口语"),  # 北方
}  # 结束

# 按词长倒序的替换表：长词先替换，"勿晓得" 不会被 "晓得" 抢先命中。
DIALECT_KEYS = sorted(DIALECT_MAP.keys(), key=len, reverse=True)  # 长词优先


def normalize_dialect(text):  # 方言归一化
    """返回 (标准化文本, 命中的方言词列表)。"""
    raw = text or ""  # 容错
    hits = []  # 命中记录
    result = raw  # 结果文本
    for word in DIALECT_KEYS:  # 按词长倒序遍历
        if word in result:  # 命中方言词
            standard, tag = DIALECT_MAP[word]  # 取标准说法与标签
            result = result.replace(word, standard)  # 替换为普通话
            hits.append({"dialect": word, "standard": standard, "tag": tag,  # 记录详情
                         "tag_en": DIALECT_LABELS[tag][0], "tag_zh": DIALECT_LABELS[tag][1]})  # 标签双语
    return result, hits  # 返回


# ---------------------------------------------------------------------------
# 二、朴素贝叶斯意图分类（6 类）
# 训练集：每类 7~9 条短句，中英混合；分词用公共库 tokenize（中文单字 + 双字）。
# ---------------------------------------------------------------------------

INTENTS = {  # 意图元信息
    "greeting": {"en": "Greeting", "zh": "问候"},  # 打招呼
    "medication": {"en": "Medication", "zh": "用药"},  # 问吃药
    "discomfort": {"en": "Feeling unwell", "zh": "身体不适"},  # 不舒服
    "help": {"en": "Needs help", "zh": "求助"},  # 需要帮忙
    "chat": {"en": "Small talk", "zh": "闲聊"},  # 闲聊
    "emergency": {"en": "Emergency", "zh": "紧急"},  # 紧急呼救
}  # 结束

TRAINING = [  # (句子, 意图) 训练语料
    ("你好 早上好 我是小王", "greeting"),  # 问候
    ("阿姨 早上好 今天怎么样", "greeting"),  # 问候
    ("hello good morning", "greeting"),  # 问候（英文）
    ("奶奶 我来看你了", "greeting"),  # 问候
    ("hi there how are you today", "greeting"),  # 问候
    ("你好呀 今天天气不错", "greeting"),  # 问候
    ("我该吃药了吗 药吃了没有", "medication"),  # 用药
    ("降压药 早上吃几片 饭前还是饭后", "medication"),  # 用药
    ("提醒我吃药的 时间到了吗", "medication"),  # 用药
    ("did i take my medicine today", "medication"),  # 用药（英文）
    ("pill reminder time for my tablet", "medication"),  # 用药
    ("这个药一天吃几次 剂量多少", "medication"),  # 用药
    ("我头有点晕 心口闷 浑身没劲", "discomfort"),  # 不适
    ("我肚子疼 想吐 吃不下饭", "discomfort"),  # 不适
    ("腰疼 腿也疼 走不动", "discomfort"),  # 不适
    ("i feel dizzy and weak", "discomfort"),  # 不适（英文）
    ("我的血压高 有点喘不上气", "discomfort"),  # 不适
    ("晚上睡不着 一直咳嗽", "discomfort"),  # 不适
    ("帮我打电话给我儿子 我找不到东西", "help"),  # 求助
    ("能不能帮我开一下电视 我够不着", "help"),  # 求助
    ("我需要人陪我去医院 没人陪我", "help"),  # 求助
    ("please help me call my daughter", "help"),  # 求助（英文）
    ("遥控器掉地上了 捡不起来", "help"),  # 求助
    ("帮我看看这个字怎么读", "help"),  # 求助
    ("今天天气真好 我晒了被子", "chat"),  # 闲聊
    ("我孙子考上大学了 高兴", "chat"),  # 闲聊
    ("以前我在厂里上班 现在退休了", "chat"),  # 闲聊
    ("nice weather today i walked in the park", "chat"),  # 闲聊（英文）
    ("我想听听戏 有没有评弹", "chat"),  # 闲聊
    ("菜市场的菜涨价了 你晓得伐", "chat"),  # 闲聊
    ("快来人 我摔倒了 起不来", "emergency"),  # 紧急
    ("救命 胸口很痛 呼吸不过来", "emergency"),  # 紧急
    ("我不行了 快打电话叫救护车", "emergency"),  # 紧急
    ("help emergency i fell down cannot move", "emergency"),  # 紧急（英文）
    ("头晕得厉害 站不住了 快来人", "emergency"),  # 紧急
    ("煤气好像漏了 门打不开", "emergency"),  # 紧急
]  # 语料结束

NB_MODEL = naive_bayes_fit([tokenize(text) for text, _ in TRAINING],  # 训练：文档 = 分词结果
                           [label for _, label in TRAINING])  # 标签列

# 安全规则：这些词一旦出现，立即判为紧急，不依赖分类器（规则优先于模型）。
EMERGENCY_WORDS = ["摔倒", "跌倒", "救命", "救护车", "胸口痛", "胸痛", "呼吸困难", "喘不上气",  # 中文危险词
                   "晕倒", "起不来", "煤气", "流血", "抽搐", "不行了", "站不住", "扶我",  # 更多危险词
                   "fell", "emergency", "ambulance", "chest pain", "chest hurt", "chest hurts",  # 英文危险词
                   "cannot breathe", "can not breathe", "cant breathe", "help me now"]  # 英文危险词

MED_WORDS = ["吃药", "药", "剂量", "饭前", "饭后", "片", "降压药", "血糖", "medicine", "pill", "tablet",
             "dose"]  # 用药相关词


def intent_scores(tokens):  # 计算各意图的概率
    """返回 (最佳意图, {意图: 概率})；概率由对数得分做 softmax 得到。"""
    label, logs = naive_bayes_predict(NB_MODEL, tokens)  # 贝叶斯预测
    if not logs:  # 极端情况（空模型）
        return "chat", {}  # 回退闲聊
    biggest = max(logs.values())  # 取最大对数得分
    exps = {k: pow(2.718281828, v - biggest) for k, v in logs.items()}  # 减去最大值防溢出
    total = sum(exps.values()) or 1.0  # 归一化分母
    probs = {k: round(v / total, 4) for k, v in exps.items()}  # 概率
    return label, probs  # 返回


def classify_intent(text):  # 意图识别（规则 + 模型）
    """返回 {intent,intent_en,intent_zh,probs,matched_rules,emergency}。"""
    low = (text or "").lower()  # 小写便于英文匹配
    rules = []  # 命中的规则
    intent = None  # 规则给出的意图
    for word in EMERGENCY_WORDS:  # 紧急词优先
        if word.lower() in low:  # 命中
            rules.append({"id": "emergency_word", "word": word,  # 规则明细
                          "en": "Emergency keyword detected: safety rules override the classifier.",  # 英文说明
                          "zh": "命中紧急关键词：安全规则优先于分类器。"})  # 中文说明
            intent = "emergency"  # 直接判紧急
            break  # 一个就够
    tokens = tokenize(text)  # 分词
    label, probs = intent_scores(tokens)  # 模型预测
    if intent is None:  # 规则未命中
        intent = label  # 采用模型结果
    # 补充规则：出现“药”但模型判成闲聊时，纠正为用药（老年人常用短句，模型容易漏）。
    if intent in ("chat", "greeting") and any(w in (text or "") for w in MED_WORDS):  # 用药线索
        rules.append({"id": "med_keyword", "word": "药",  # 规则明细
                      "en": "Medication vocabulary found, intent corrected to 'medication'.",  # 英文
                      "zh": "检测到用药词汇，意图纠正为“用药”。"})  # 中文
        intent = "medication"  # 纠正
    return {  # 返回
        "intent": intent,  # 意图 id
        "intent_en": INTENTS[intent]["en"], "intent_zh": INTENTS[intent]["zh"],  # 双语意图
        "probs": probs,  # 各意图概率
        "model_intent": label,  # 模型原始结论（对比用）
        "rules": rules,  # 命中规则
        "emergency": intent == "emergency",  # 是否紧急
    }  # 结束


# ---------------------------------------------------------------------------
# 三、聊天回复（温和、简短、双语）
# 每个意图准备 2 条回复模板，按情感极性挑一条（负面情绪优先安抚）。
# ---------------------------------------------------------------------------

REPLIES = {  # 意图 -> 回复模板
    "greeting": [  # 问候
        {"en": "Hello, I am here with you. Did you sleep well last night?",  # 英文
         "zh": "你好呀，我在呢。昨晚睡得还好吗？"},  # 中文
        {"en": "Good to hear your voice. Shall we check today's medicine together?",  # 英文
         "zh": "听到你的声音真好。要不要一起看看今天的药？"},  # 中文
    ],  # 结束
    "medication": [  # 用药
        {"en": "Let me read your plan: {med}. Please take it with warm water.",  # 英文
         "zh": "我念一下你的用药计划：{med}。记得用温水送服。"},  # 中文
        {"en": "Your next reminder is at {next}. I will call you then.",  # 英文
         "zh": "下一次提醒是 {next}，到点我会叫你。"},  # 中文
    ],  # 结束
    "discomfort": [  # 身体不适
        {"en": "Sit down and rest first. I have told your family; if it gets worse, press SOS.",  # 英文
         "zh": "先坐下歇一会儿。我已经告诉你的家人了，如果更难受就按一键呼救。"},  # 中文
        {"en": "Drink some warm water and take your blood pressure. I will stay with you.",  # 英文
         "zh": "喝点温水，量一下血压。我陪着你，别着急。"},  # 中文
    ],  # 结束
    "help": [  # 求助
        {"en": "I can call {contact} for you. Say 'yes' and I will dial.",  # 英文
         "zh": "我可以帮你打给{contact}。你说“好”，我就拨号。"},  # 中文
        {"en": "Your community worker will come in about ten minutes. Please keep the door unlocked.",  # 英文
         "zh": "社区工作人员大约十分钟到，门别反锁。"},  # 中文
    ],  # 结束
    "chat": [  # 闲聊
        {"en": "That sounds lovely. Tell me a bit more?",  # 英文
         "zh": "听着真好，再多说一点？"},  # 中文
        {"en": "I enjoy listening to you. Would you like some music later?",  # 英文
         "zh": "我喜欢听你说话。等会儿要不要听段戏？"},  # 中文
    ],  # 结束
    "emergency": [  # 紧急
        {"en": "I am calling the emergency contact now. Stay where you are and do not stand up.",  # 英文
         "zh": "我现在就打紧急联系人。你别动，也别站起来。"},  # 中文
        {"en": "Help is on the way. Breathe slowly; I am staying on the line.",  # 英文
         "zh": "救援已经在路上了。慢慢呼吸，我一直陪着你。"},  # 中文
    ],  # 结束
}  # 回复模板结束

QUICK_QUESTIONS = [  # 快捷提问（前端按钮）
    {"en": "Have I taken my medicine?", "zh": "我吃药了吗？"},  # 用药
    {"en": "I feel a bit dizzy", "zh": "我有点头晕"},  # 不适
    {"en": "Please call my daughter", "zh": "帮我打给女儿"},  # 求助
    {"en": "I slept badly last night", "zh": "我昨晚没睡好"},  # 闲聊
    {"en": "侬好，今朝困觉好伐？", "zh": "侬好，今朝困觉好伐？"},  # 方言问候
]  # 结束


def build_chat_reply(text, meds, resident):  # 生成聊天回复
    """返回完整回复对象（含情感、意图、方言、建议用药）。"""
    normalized, dialect_hits = normalize_dialect(text)  # 方言归一化
    intent = classify_intent(normalized)  # 意图识别
    mood = sentiment_analyze(normalized)  # 情感分析（安抚依据）
    templates = REPLIES[intent["intent"]]  # 该意图的模板
    # 负面情绪时优先用第一条（安抚型），否则用第二条（行动型）。
    choice = templates[0] if mood["score"] < 0 else templates[-1]  # 选模板
    due_meds = due_medication_text(meds)  # 今天待吃的药
    next_time = next_reminder_time(meds)  # 下一次提醒时间
    contact = (resident.get("contacts") or [{}])[0].get("name_zh", "家人")  # 第一联系人
    ctx = {"med": due_meds or ("今天的药已经吃过了" if meds else "还没有设置用药提醒"),  # 用药槽位
           "next": next_time or "今天没有提醒",  # 提醒时间
           "contact": contact}  # 联系人
    reply_en = choice["en"].format(med="your medicine", next=next_time or "no reminder today", contact=contact)  # 英文填充
    reply_zh = choice["zh"].format(med=ctx["med"], next=ctx["next"], contact=contact)  # 中文填充
    # 紧急意图追加一条强制提示（安全第一，必须让老人看到该做什么）。
    if intent["intent"] == "emergency":  # 紧急
        reply_en += " Emergency contact: " + str((resident.get("contacts") or [{}])[0].get("phone", ""))  # 追加联系人
        reply_zh += "紧急联系人电话：" + str((resident.get("contacts") or [{}])[0].get("phone", ""))  # 追加联系人
    # 阴性情绪且非紧急时，先加一句安抚（情感分析结果驱动语气）。
    if mood["score"] < -0.15 and intent["intent"] != "emergency":  # 需要安抚
        reply_en = "I am sorry you feel that way. " + reply_en  # 英文安抚前缀
        reply_zh = "别着急，我在呢。" + reply_zh  # 中文安抚前缀
    return {  # 返回
        "reply_en": reply_en, "reply_zh": reply_zh,  # 回复
        "normalized": normalized,  # 归一化后的文本
        "dialect": dialect_hits,  # 方言命中
        "intent": intent,  # 意图
        "sentiment": {"score": mood["score"], "label": mood["label"],  # 情感
                      "hits": mood["hits"]},  # 命中词
        "suggest_meds": due_meds,  # 建议用药文本
        "speak": reply_zh,  # 交给语音播报的文本（中文）
        "tips_en": "This reply is generated from a rule + Naive Bayes pipeline and is not medical advice.",  # 免责
        "tips_zh": "本回复由规则 + 朴素贝叶斯流程生成，仅供参考，不构成医疗建议。",  # 免责
    }  # 结束


# ---------------------------------------------------------------------------
# 四、用药提醒：频次、下一次触发时间、今日待办
# ---------------------------------------------------------------------------

FREQUENCIES = [  # 支持的频次
    {"id": "daily", "en": "Once a day", "zh": "每天一次"},  # 每日一次
    {"id": "bid", "en": "Twice a day", "zh": "每天两次"},  # 每日两次
    {"id": "tid", "en": "Three times a day", "zh": "每天三次"},  # 每日三次
    {"id": "alternate", "en": "Every other day", "zh": "隔天一次"},  # 隔天一次
]  # 结束

TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")  # HH:MM 校验


def _state_key(user):  # 用药计划的存储键
    """每个账号独立的用药计划。"""
    return "elder_meds:%s" % (user["id"] if user else "guest")  # 返回键


def _load_meds(user):  # 读取用药计划
    """返回列表；结构损坏时返回空列表。"""
    raw = _store().get_kv(_state_key(user), [])  # 读取 kv
    return raw if isinstance(raw, list) else []  # 保证是列表


def _save_meds(user, meds):  # 保存用药计划
    """写回 kv 表。"""
    _store().set_kv(_state_key(user), meds)  # upsert
    return meds  # 返回


def _parse_times(value):  # 解析时间数组
    """接受 ["08:00","20:00"] 或 "08:00,20:00"，返回去重排序后的合法时间。"""
    if isinstance(value, str):  # 字符串输入
        value = [v for v in re.split(r"[,\s;]+", value) if v]  # 拆分
    items = []  # 结果
    for t in (value or []):  # 逐个校验
        t = str(t).strip()  # 去空白
        if TIME_PATTERN.match(t) and t not in items:  # 合法且不重复
            items.append(t)  # 加入
    return sorted(items)  # 排序返回


def _next_due(med, now=None):  # 计算下一次提醒时间
    """根据今天的剩余时间与频次，返回下一个 HH:MM（今天的）或次日最早时间。"""
    now = now or datetime.now()  # 当前时间
    times = med.get("times") or []  # 该药的提醒时刻
    if not times:  # 没有时刻
        return None  # 无提醒
    if med.get("frequency") == "alternate":  # 隔天一次
        created = med.get("created_at") or ""  # 创建日期
        try:  # 解析创建日期
            base = datetime.strptime(created[:10], "%Y-%m-%d")  # 只取日期
            if (now.date() - base.date()).days % 2 == 1:  # 今天是“隔天”的空档
                return times[0]  # 提示次日最早的时刻
        except Exception:  # 解析失败（手工数据）
            pass  # 忽略，按每天处理
    current = now.strftime("%H:%M")  # 当前时刻字符串
    for t in times:  # 找今天还没到的时刻
        if t > current:  # 字符串比较在 HH:MM 上等价于时间比较
            return t  # 返回
    return times[0]  # 今天都过了 → 次日最早


def next_reminder_time(meds):  # 全部药品里最近的一次提醒
    """返回 HH:MM 或 None。"""
    candidates = [_next_due(m) for m in meds]  # 逐药计算
    candidates = [c for c in candidates if c]  # 过滤空
    return min(candidates) if candidates else None  # 取最早


def due_medication_text(meds):  # 生成“待吃药”描述
    """把当前时段应吃的药拼成一句中文，供聊天回复使用。"""
    if not meds:  # 没有计划
        return ""  # 空
    current = datetime.now().strftime("%H:%M")  # 当前时刻
    today = [m for m in meds if m.get("times")]  # 有时间计划的药
    upcoming = []  # 待吃列表
    for m in today:  # 遍历
        for t in m["times"]:  # 每个时刻
            if t >= current:  # 还没到
                upcoming.append((t, m))  # 收集
    if not upcoming:  # 今天都过了
        return ""  # 空
    upcoming.sort(key=lambda x: x[0])  # 按时间排序
    t, med = upcoming[0]  # 最近的一条
    return "%s %s（%s）" % (t, med.get("name") or "", med.get("dose") or "")  # 拼成句子


def med_view(med):  # 用药条目 -> 前端结构
    """补充频次双语名与下一次提醒时间。"""
    freq = next((f for f in FREQUENCIES if f["id"] == med.get("frequency")), FREQUENCIES[0])  # 找频次
    return {  # 返回
        "id": med.get("id"),  # id
        "name": med.get("name"),  # 药名
        "dose": med.get("dose"),  # 剂量
        "times": med.get("times") or [],  # 时刻
        "frequency": freq["id"],  # 频次 id
        "frequency_en": freq["en"], "frequency_zh": freq["zh"],  # 频次双语
        "note": med.get("note") or "",  # 备注
        "created_at": med.get("created_at"),  # 创建时间
        "next_due": _next_due(med),  # 下一次提醒
    }  # 结束


# ---------------------------------------------------------------------------
# 五、居民档案（内置 6 位居民；登录账号按 id 稳定映射到其中一位）
# ---------------------------------------------------------------------------

RESIDENTS = [  # 内置居民
    {"id": 1, "name_zh": "张桂芳", "name_en": "Zhang Guifang", "age": 78, "gender_zh": "女", "gender_en": "Female",
     # 基本信息
     "room": "3 号楼 302", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["高血压", "2 型糖尿病"], "conditions_en": ["Hypertension", "Type 2 diabetes"],  # 慢病
     "allergies_zh": "青霉素过敏", "allergies_en": "Penicillin allergy",  # 过敏
     "contacts": [  # 紧急联系人
         {"name_zh": "张建国", "name_en": "Zhang Jianguo", "relation_zh": "儿子", "relation_en": "Son",
          "phone": "138-0000-1001"},  # 儿子
         {"name_zh": "李医生", "name_en": "Dr. Li", "relation_zh": "家庭医生", "relation_en": "Family doctor",
          "phone": "139-0000-2001"},  # 医生
     ],  # 结束
     "doctor_zh": "李医生（社区卫生服务中心）", "doctor_en": "Dr. Li (community health centre)"},  # 医生
    {"id": 2, "name_zh": "李长顺", "name_en": "Li Changshun", "age": 82, "gender_zh": "男", "gender_en": "Male",  # 居民 2
     "room": "5 号楼 105", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["冠心病"], "conditions_en": ["Coronary heart disease"],  # 慢病
     "allergies_zh": "无", "allergies_en": "None",  # 过敏
     "contacts": [  # 联系人
         {"name_zh": "李敏", "name_en": "Li Min", "relation_zh": "女儿", "relation_en": "Daughter",
          "phone": "138-0000-1002"},  # 女儿
         {"name_zh": "王护士", "name_en": "Nurse Wang", "relation_zh": "社区护士", "relation_en": "Community nurse",
          "phone": "139-0000-2002"},  # 护士
     ],  # 结束
     "doctor_zh": "王医生（社区卫生服务中心）", "doctor_en": "Dr. Wang (community health centre)"},  # 医生
    {"id": 3, "name_zh": "王秀兰", "name_en": "Wang Xiulan", "age": 75, "gender_zh": "女", "gender_en": "Female",
     # 居民 3
     "room": "2 号楼 201", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["膝关节骨性关节炎"], "conditions_en": ["Knee osteoarthritis"],  # 慢病
     "allergies_zh": "磺胺类过敏", "allergies_en": "Sulfonamide allergy",  # 过敏
     "contacts": [  # 联系人
         {"name_zh": "王强", "name_en": "Wang Qiang", "relation_zh": "儿子", "relation_en": "Son",
          "phone": "138-0000-1003"},  # 儿子
         {"name_zh": "社区网格员小陈", "name_en": "Chen (grid worker)", "relation_zh": "网格员",
          "relation_en": "Grid worker", "phone": "139-0000-2003"},  # 网格员
     ],  # 结束
     "doctor_zh": "赵医生（社区卫生服务中心）", "doctor_en": "Dr. Zhao (community health centre)"},  # 医生
    {"id": 4, "name_zh": "陈国强", "name_en": "Chen Guoqiang", "age": 80, "gender_zh": "男", "gender_en": "Male",
     # 居民 4
     "room": "1 号楼 508", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["高血压", "前列腺增生"], "conditions_en": ["Hypertension", "Benign prostatic hyperplasia"],  # 慢病
     "allergies_zh": "无", "allergies_en": "None",  # 过敏
     "contacts": [  # 联系人
         {"name_zh": "陈丽", "name_en": "Chen Li", "relation_zh": "女儿", "relation_en": "Daughter",
          "phone": "138-0000-1004"},  # 女儿
         {"name_zh": "李医生", "name_en": "Dr. Li", "relation_zh": "家庭医生", "relation_en": "Family doctor",
          "phone": "139-0000-2001"},  # 医生
     ],  # 结束
     "doctor_zh": "李医生（社区卫生服务中心）", "doctor_en": "Dr. Li (community health centre)"},  # 医生
    {"id": 5, "name_zh": "赵美玲", "name_en": "Zhao Meiling", "age": 71, "gender_zh": "女", "gender_en": "Female",
     # 居民 5
     "room": "4 号楼 303", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["2 型糖尿病"], "conditions_en": ["Type 2 diabetes"],  # 慢病
     "allergies_zh": "海鲜过敏", "allergies_en": "Seafood allergy",  # 过敏
     "contacts": [  # 联系人
         {"name_zh": "赵磊", "name_en": "Zhao Lei", "relation_zh": "儿子", "relation_en": "Son",
          "phone": "138-0000-1005"},  # 儿子
         {"name_zh": "社区护士站", "name_en": "Nurse station", "relation_zh": "护士站", "relation_en": "Nurse station",
          "phone": "139-0000-2002"},  # 护士站
     ],  # 结束
     "doctor_zh": "王医生（社区卫生服务中心）", "doctor_en": "Dr. Wang (community health centre)"},  # 医生
    {"id": 6, "name_zh": "周德海", "name_en": "Zhou Dehai", "age": 84, "gender_zh": "男", "gender_en": "Male",  # 居民 6
     "room": "6 号楼 402", "community_zh": "桂花社区", "community_en": "Guihua Community",  # 住址
     "conditions_zh": ["慢性阻塞性肺疾病"], "conditions_en": ["COPD"],  # 慢病
     "allergies_zh": "无", "allergies_en": "None",  # 过敏
     "contacts": [  # 联系人
         {"name_zh": "周晓", "name_en": "Zhou Xiao", "relation_zh": "孙女", "relation_en": "Granddaughter",
          "phone": "138-0000-1006"},  # 孙女
         {"name_zh": "急救中心", "name_en": "Emergency centre", "relation_zh": "急救", "relation_en": "Ambulance",
          "phone": "120"},  # 急救
     ],  # 结束
     "doctor_zh": "赵医生（社区卫生服务中心）", "doctor_en": "Dr. Zhao (community health centre)"},  # 医生
]  # 居民列表结束


def _residents():  # 读取居民库（可被管理员修改）
    """首次调用时把内置居民写入 kv，之后以 kv 为准。"""
    raw = _store().get_kv("elder_residents", None)  # 读取 kv
    if isinstance(raw, list) and raw:  # 已有数据
        return raw  # 直接返回
    seed = copy.deepcopy(RESIDENTS)  # 深拷贝内置列表，避免被就地修改
    _store().set_kv("elder_residents", seed)  # 写入 kv
    return seed  # 返回


def _save_residents(items):  # 保存居民库
    """写回 kv 表。"""
    _store().set_kv("elder_residents", items)  # upsert
    return items  # 返回


def resident_for(user):  # 账号 -> 居民
    """按用户 id 稳定映射，保证同一账号每次看到同一位居民。"""
    items = _residents()  # 当前居民库
    if not items:  # 居民库为空（被删光）
        return RESIDENTS[0]  # 回退内置第一条
    if not user:  # 游客
        return items[0]  # 默认第一位
    return items[(int(user["id"]) - 1) % len(items)]  # 取模映射


# ---------------------------------------------------------------------------
# 六、健康打卡与趋势分析
# ---------------------------------------------------------------------------

def bp_category(systolic, diastolic):  # 血压分级（简化参考）
    """按常见家用血压参考值分级（非诊断）。"""
    if systolic >= 180 or diastolic >= 110:  # 很高危
        return {"id": "very_high", "en": "Very high", "zh": "重度升高", "color": "danger"}  # 返回
    if systolic >= 140 or diastolic >= 90:  # 偏高
        return {"id": "high", "en": "High", "zh": "偏高", "color": "danger"}  # 返回
    if systolic < 90 or diastolic < 60:  # 偏低
        return {"id": "low", "en": "Low", "zh": "偏低", "color": "warn"}  # 返回
    if systolic >= 130 or diastolic >= 85:  # 正常偏高
        return {"id": "elevated", "en": "Elevated", "zh": "略高", "color": "warn"}  # 返回
    return {"id": "normal", "en": "Normal", "zh": "正常", "color": "ok"}  # 正常


def sleep_category(hours):  # 睡眠评估
    """成人建议 7~9 小时；老人 6~8 小时可接受。"""
    if hours < 5:  # 明显不足
        return {"id": "poor", "en": "Too short", "zh": "睡眠不足", "color": "danger"}  # 返回
    if hours < 6.5:  # 略短
        return {"id": "short", "en": "A bit short", "zh": "略短", "color": "warn"}  # 返回
    if hours > 10:  # 过长
        return {"id": "long", "en": "Unusually long", "zh": "偏长", "color": "warn"}  # 返回
    return {"id": "good", "en": "Good", "zh": "良好", "color": "ok"}  # 良好


def checkin_advice(systolic, diastolic, sleep_hours, mood_label):  # 生成健康建议
    """返回中英双语建议列表（3~4 条，来自规则引擎）。"""
    advice_en = []  # 英文建议
    advice_zh = []  # 中文建议
    bp = bp_category(systolic, diastolic)  # 血压分级
    if bp["id"] in ("high", "very_high"):  # 偏高
        advice_en.append(
            "Your blood pressure reading is above the reference range. Sit quietly for five minutes and measure again; if it stays high, contact your doctor.")  # 英文
        advice_zh.append("这次血压高于参考范围。先安静坐五分钟再量一次；如果仍然偏高，请联系家庭医生。")  # 中文
    elif bp["id"] == "low":  # 偏低
        advice_en.append("Your reading is on the low side. Drink some warm water and stand up slowly.")  # 英文
        advice_zh.append("血压偏低，喝点温水，起身时慢一点。")  # 中文
    elif bp["id"] == "normal":  # 正常
        advice_en.append("Your blood pressure is within the reference range today. Keep the same routine.")  # 英文
        advice_zh.append("今天的血压在参考范围内，保持现在的作息就好。")  # 中文
    else:  # 略高
        advice_en.append(
            "Your reading is slightly above the ideal range. Reduce salt today and take a short walk.")  # 英文
        advice_zh.append("血压略高于理想范围，今天少放点盐，饭后走一小段。")  # 中文
    slp = sleep_category(sleep_hours)  # 睡眠评估
    if slp["id"] in ("poor", "short"):  # 睡眠不足
        advice_en.append(
            "You slept less than 6.5 hours. Take a 20-minute nap before 3 pm and avoid tea after dinner.")  # 英文
        advice_zh.append("睡眠不到 6.5 小时。下午三点前可以补个 20 分钟的小觉，晚饭后别喝浓茶。")  # 中文
    else:  # 睡眠可以
        advice_en.append("Your sleep length looks fine. Keep the same bedtime tonight.")  # 英文
        advice_zh.append("睡眠时长不错，今晚保持同样的入睡时间。")  # 中文
    if mood_label == "negative":  # 心情低落
        advice_en.append("You seem a bit low today. A five-minute phone call with your family often helps.")  # 英文
        advice_zh.append("今天心情看起来有点低。给家人打个五分钟的电话，通常会好一些。")  # 中文
    else:  # 心情正常
        advice_en.append("Keep talking to me every day - it makes the trend more useful.")  # 英文
        advice_zh.append("每天都来跟我说说话，这样趋势才更有参考价值。")  # 中文
    return {"advice_en": advice_en, "advice_zh": advice_zh, "bp": bp, "sleep": slp}  # 返回


def _checkin_list(user, limit=40):  # 读取打卡记录
    """从 records 表读打卡，按时间倒序（旧 → 新用于画趋势）。"""
    if not user:  # 游客
        return []  # 空
    rows = _store().list_records(user_id=user["id"], kind="elder_checkin", limit=limit)  # 查询
    items = []  # 结果
    for row in rows:  # 逐条
        payload = row.get("payload") or {}  # 业务数据
        items.append({"id": row["id"], "created_at": row["created_at"], **payload})  # 合并
    items.reverse()  # 变成时间正序（画图用）
    return items  # 返回


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    """共享 Store 实例由 create_app 注入。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户（可为 None）
    """从 Bearer 或 Cookie 解析会话。"""
    header = request.headers.get("Authorization", "")  # 鉴权头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 取令牌
    return _store().get_session_user(token) if token else None  # 查询会话


def _resident_payload(resident):  # 居民 -> 前端结构
    """补齐首页需要的联系人、慢病等字段。"""
    return {  # 返回
        "id": resident["id"],  # id
        "name_en": resident["name_en"], "name_zh": resident["name_zh"],  # 姓名
        "age": resident["age"], "room": resident["room"],  # 年龄与房号
        "gender_en": resident["gender_en"], "gender_zh": resident["gender_zh"],  # 性别
        "community_en": resident["community_en"], "community_zh": resident["community_zh"],  # 社区
        "conditions_en": resident["conditions_en"], "conditions_zh": resident["conditions_zh"],  # 慢病
        "allergies_en": resident["allergies_en"], "allergies_zh": resident["allergies_zh"],  # 过敏
        "contacts": resident["contacts"],  # 联系人
        "doctor_en": resident["doctor_en"], "doctor_zh": resident["doctor_zh"],  # 家庭医生
    }  # 结束


@bp.get("/engine/profile")  # 居民档案 + 首页数据
def profile():  # 视图
    """返回当前居民档案、今日用药、最近打卡、SOS 历史与家属视图数据。"""
    user = _current_user()  # 当前用户
    resident = resident_for(user)  # 映射居民
    meds = [med_view(m) for m in _load_meds(user)]  # 用药计划
    checkins = _checkin_list(user, limit=14)  # 最近 14 次打卡
    sos_rows = _store().list_records(user_id=user["id"], kind="elder_sos", limit=5) if user else []  # SOS 记录
    sos = []  # 整理后
    for row in sos_rows:  # 逐条
        payload = row.get("payload") or {}  # 业务数据
        sos.append({"id": row["id"], "created_at": row["created_at"],  # 基础
                    "reason": payload.get("reason", ""),  # 原因
                    "status": payload.get("status", "logged")})  # 状态
    # 今日待办：把每个提醒时刻摊平成一个列表，便于首页按时间展示。
    today_schedule = []  # 结果
    for m in meds:  # 每种药
        for t in m["times"]:  # 每个时刻
            today_schedule.append({"time": t, "med_id": m["id"], "name": m["name"],  # 摊位
                                   "dose": m["dose"], "taken": False})  # 剂量与是否已吃
    today_schedule.sort(key=lambda x: x["time"])  # 按时间排序
    return jsonify({"ok": True, "data": {  # 返回
        "resident": _resident_payload(resident),  # 档案
        "meds": meds,  # 用药
        "today_schedule": today_schedule,  # 今日待办
        "next_reminder": next_reminder_time(meds),  # 下一次提醒时刻
        "checkins": checkins[-7:],  # 最近 7 次（图表用）
        "sos": sos,  # SOS 历史
        "family_en": "Family view: the last seven check-ins and any SOS events are visible to the contact person.",
        # 英文说明
        "family_zh": "家属视图：最近 7 次打卡与所有呼救记录都会同步给联系人。",  # 中文说明
        "quick_questions": QUICK_QUESTIONS,  # 快捷提问
        "frequencies": FREQUENCIES,  # 频次选项
        "intents": [{"id": k, **v} for k, v in INTENTS.items()],  # 意图列表
        "guest": user is None,  # 是否游客
    }})  # 结束


@bp.post("/engine/chat")  # 聊天
def chat():  # 视图
    """方言归一化 → 意图识别 → 生成温和回复，并写审计。"""
    data = request.get_json(silent=True) or {}  # 解析
    message = (data.get("message") or "").strip()  # 消息
    if not message:  # 空消息
        return jsonify({"ok": False, "error": "message required"}), 400  # 返回 400
    if len(message) > 400:  # 过长
        return jsonify({"ok": False, "error": "message too long"}), 413  # 返回 413
    user = _current_user()  # 当前用户
    resident = resident_for(user)  # 居民
    meds = _load_meds(user)  # 用药计划
    reply = build_chat_reply(message, meds, resident)  # 生成回复
    if user:  # 记录
        _store().add_record(user["id"], "elder_chat", {  # 聊天历史
            "message": message,  # 原话
            "normalized": reply["normalized"],  # 归一化
            "intent": reply["intent"]["intent"],  # 意图
            "sentiment": reply["sentiment"]["score"],  # 情感
        })  # 结束
        _store().log(user["username"], "elder_chat", {"intent": reply["intent"]["intent"]})  # 审计
    return jsonify({"ok": True, "data": reply})  # 返回


@bp.get("/engine/meds")  # 用药列表
def list_meds():  # 视图
    """返回用药计划与今日待办。"""
    user = _current_user()  # 当前用户
    meds = [med_view(m) for m in _load_meds(user)]  # 视图化
    schedule = []  # 今日待办
    for m in meds:  # 遍历
        for t in m["times"]:  # 每个时刻
            schedule.append({"time": t, "med_id": m["id"], "name": m["name"], "dose": m["dose"]})  # 摊位
    schedule.sort(key=lambda x: x["time"])  # 排序
    return jsonify({"ok": True, "data": {"meds": meds, "today_schedule": schedule,  # 返回
                                         "next_reminder": next_reminder_time(meds),  # 下一次
                                         "frequencies": FREQUENCIES}})  # 频次选项


@bp.post("/engine/meds")  # 新增用药
def add_med():  # 视图
    """校验名称/剂量/时间/频次后新增一条提醒。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客不允许保存
        return jsonify({"ok": False, "error": "please sign in to save reminders"}), 401  # 401
    data = request.get_json(silent=True) or {}  # 解析
    name = (data.get("name") or "").strip()  # 药名
    dose = (data.get("dose") or "").strip()  # 剂量
    if not name or len(name) > 40:  # 药名校验
        return jsonify({"ok": False, "error": "medicine name is required (max 40 chars)"}), 400  # 400
    if not dose or len(dose) > 30:  # 剂量校验
        return jsonify({"ok": False, "error": "dose is required (max 30 chars)"}), 400  # 400
    times = _parse_times(data.get("times"))  # 时间
    if not times:  # 至少一个
        return jsonify({"ok": False, "error": "at least one valid time HH:MM is required"}), 400  # 400
    if len(times) > 4:  # 最多 4 个
        return jsonify({"ok": False, "error": "at most four times per day"}), 400  # 400
    frequency = data.get("frequency") or "daily"  # 频次
    if frequency not in [f["id"] for f in FREQUENCIES]:  # 非法频次
        frequency = "daily"  # 回退
    meds = _load_meds(user)  # 现有计划
    med = {"id": int(datetime.now().timestamp() * 1000) % 1000000,  # 用毫秒时间戳生成 id
           "name": name, "dose": dose, "times": times, "frequency": frequency,  # 基本字段
           "note": (data.get("note") or "").strip()[:80],  # 备注
           "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}  # 创建时间
    meds.append(med)  # 追加
    _save_meds(user, meds)  # 保存
    _store().log(user["username"], "elder_med_add", {"name": name, "times": times})  # 审计
    return jsonify({"ok": True, "data": {"med": med_view(med), "meds": [med_view(m) for m in meds]}})  # 返回


@bp.patch("/engine/meds/<int:mid>")  # 修改用药
def update_med(mid):  # 视图
    """按 id 修改药名、剂量、时间或频次。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": False, "error": "please sign in"}), 401  # 401
    data = request.get_json(silent=True) or {}  # 解析
    meds = _load_meds(user)  # 现有
    target = next((m for m in meds if int(m.get("id", 0)) == mid), None)  # 查找
    if not target:  # 不存在
        return jsonify({"ok": False, "error": "reminder not found"}), 404  # 404
    if data.get("name") is not None:  # 改药名
        name = str(data["name"]).strip()  # 去空白
        if not name:  # 不能为空
            return jsonify({"ok": False, "error": "medicine name is required"}), 400  # 400
        target["name"] = name[:40]  # 写入
    if data.get("dose") is not None:  # 改剂量
        target["dose"] = str(data["dose"]).strip()[:30]  # 写入
    if data.get("times") is not None:  # 改时间
        times = _parse_times(data["times"])  # 解析
        if not times:  # 至少一个
            return jsonify({"ok": False, "error": "at least one valid time is required"}), 400  # 400
        target["times"] = times  # 写入
    if data.get("frequency") in [f["id"] for f in FREQUENCIES]:  # 改频次
        target["frequency"] = data["frequency"]  # 写入
    if data.get("note") is not None:  # 改备注
        target["note"] = str(data["note"]).strip()[:80]  # 写入
    _save_meds(user, meds)  # 保存
    _store().log(user["username"], "elder_med_update", {"id": mid})  # 审计
    return jsonify({"ok": True, "data": {"meds": [med_view(m) for m in meds]}})  # 返回


@bp.delete("/engine/meds/<int:mid>")  # 删除用药
def delete_med(mid):  # 视图
    """按 id 删除一条提醒。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": False, "error": "please sign in"}), 401  # 401
    meds = _load_meds(user)  # 现有
    kept = [m for m in meds if int(m.get("id", 0)) != mid]  # 过滤
    if len(kept) == len(meds):  # 没删到
        return jsonify({"ok": False, "error": "reminder not found"}), 404  # 404
    _save_meds(user, kept)  # 保存
    _store().log(user["username"], "elder_med_delete", {"id": mid})  # 审计
    return jsonify({"ok": True, "data": {"meds": [med_view(m) for m in kept]}})  # 返回


@bp.post("/engine/sos")  # 一键呼救
def sos():  # 视图
    """记录呼救事件，返回紧急联系人与定位说明（模拟）。"""
    user = _current_user()  # 当前用户
    resident = resident_for(user)  # 居民
    data = request.get_json(silent=True) or {}  # 解析
    reason = (data.get("reason") or "").strip()[:120]  # 呼救原因
    now = datetime.now()  # 当前时间
    location_zh = "%s %s（社区养老服务平台已登记地址）" % (resident["community_zh"], resident["room"])  # 中文定位
    location_en = "%s, %s (registered address on file)" % (resident["community_en"], resident["room"])  # 英文定位
    payload = {"reason": reason, "status": "logged", "at": now.strftime("%Y-%m-%d %H:%M:%S"),  # 记录内容
               "location_zh": location_zh, "location_en": location_en}  # 定位说明
    if user:  # 登录用户：落库
        _store().add_record(user["id"], "elder_sos", payload)  # 保存记录
        _store().log(user["username"], "elder_sos", {"reason": reason})  # 审计
    contacts = resident["contacts"]  # 联系人
    return jsonify({"ok": True, "data": {  # 返回
        "recorded": True,  # 是否记录
        "at": payload["at"],  # 时间
        "reason": reason,  # 原因
        "contacts": contacts,  # 联系人列表
        "primary_contact": contacts[0] if contacts else None,  # 第一联系人
        "location_zh": location_zh, "location_en": location_en,  # 定位说明
        "steps_en": ["Stay where you are, sit or lie down if possible.",  # 英文步骤
                     "The first contact has been notified by the platform (simulated).",  # 通知
                     "If nobody answers in 3 minutes, the platform escalates to 120."],  # 升级
        "steps_zh": ["别走动，能坐下或躺下就先稳住身体。",  # 中文步骤
                     "平台已经通知第一联系人（演示模拟）。",  # 通知
                     "三分钟内无人接听，平台会升级为 120 急救。"],  # 升级
        "hotline": "120",  # 急救电话
    }})  # 结束


@bp.post("/engine/checkin")  # 提交健康打卡
def checkin():  # 视图
    """校验血压/睡眠/心情，写入记录并返回分级与建议。"""
    user = _current_user()  # 当前用户
    data = request.get_json(silent=True) or {}  # 解析
    try:  # 转数字
        systolic = int(data.get("systolic"))  # 收缩压
        diastolic = int(data.get("diastolic"))  # 舒张压
        sleep_hours = float(data.get("sleep_hours"))  # 睡眠小时
    except (TypeError, ValueError):  # 类型错误
        return jsonify({"ok": False, "error": "systolic, diastolic and sleep_hours must be numbers"}), 400  # 400
    if not (60 <= systolic <= 250) or not (30 <= diastolic <= 160):  # 血压范围
        return jsonify({"ok": False, "error": "blood pressure out of plausible range"}), 400  # 400
    if systolic <= diastolic:  # 收缩压必须大于舒张压
        return jsonify({"ok": False, "error": "systolic must be greater than diastolic"}), 400  # 400
    if not (0 <= sleep_hours <= 24):  # 睡眠范围
        return jsonify({"ok": False, "error": "sleep_hours must be between 0 and 24"}), 400  # 400
    mood = (data.get("mood") or "ok").strip()  # 心情
    if mood not in ("good", "ok", "low"):  # 白名单
        mood = "ok"  # 回退
    note = (data.get("note") or "").strip()[:120]  # 备注
    mood_text = {"good": ("心情不错", "in a good mood"), "ok": ("心情一般", "okay"), "low": ("心情低落", "a bit low")}[
        mood]  # 心情文本
    mood_sentiment = sentiment_analyze(mood_text[0])  # 心情情感分
    advice = checkin_advice(systolic, diastolic, sleep_hours,  # 生成建议
                            "negative" if mood == "low" else "positive")  # 低落实为负面
    payload = {"systolic": systolic, "diastolic": diastolic,  # 血压
               "sleep_hours": sleep_hours, "mood": mood,  # 睡眠与心情
               "mood_zh": mood_text[0], "mood_en": mood_text[1],  # 心情双语
               "note": note,  # 备注
               "bp": advice["bp"]["id"], "sleep": advice["sleep"]["id"],  # 分级
               "mood_score": mood_sentiment["score"]}  # 心情情感分
    if user:  # 登录用户
        _store().add_record(user["id"], "elder_checkin", payload)  # 保存
        _store().log(user["username"], "elder_checkin", {"bp": advice["bp"]["id"]})  # 审计
    checkins = _checkin_list(user, limit=14)  # 最新序列
    return jsonify({"ok": True, "data": {  # 返回
        "saved": user is not None,  # 是否落库
        "entry": payload,  # 本次记录
        "bp": advice["bp"], "sleep": advice["sleep"],  # 分级
        "mood_sentiment": mood_sentiment,  # 心情情感
        "advice_en": advice["advice_en"], "advice_zh": advice["advice_zh"],  # 建议
        "trend": {"labels": [c["created_at"][5:16] for c in checkins],  # 趋势坐标
                  "systolic": [c["systolic"] for c in checkins],  # 收缩压序列
                  "diastolic": [c["diastolic"] for c in checkins],  # 舒张压序列
                  "sleep": [c["sleep_hours"] for c in checkins]},  # 睡眠序列
    }})  # 结束


@bp.get("/engine/checkin")  # 查询打卡
def list_checkin():  # 视图
    """返回最近打卡、趋势序列与平均值。"""
    user = _current_user()  # 当前用户
    checkins = _checkin_list(user, limit=30)  # 全部
    recent = checkins[-10:]  # 最近 10 次
    sys_avg = round(sum(c["systolic"] for c in recent) / len(recent), 1) if recent else 0  # 平均收缩压
    dia_avg = round(sum(c["diastolic"] for c in recent) / len(recent), 1) if recent else 0  # 平均舒张压
    sleep_avg = round(sum(c["sleep_hours"] for c in recent) / len(recent), 1) if recent else 0  # 平均睡眠
    return jsonify({"ok": True, "data": {  # 返回
        "items": list(reversed(checkins[-14:])),  # 最新在前（列表展示）
        "trend": {"labels": [c["created_at"][5:16] for c in checkins],  # 趋势标签
                  "systolic": [c["systolic"] for c in checkins],  # 收缩压
                  "diastolic": [c["diastolic"] for c in checkins],  # 舒张压
                  "sleep": [c["sleep_hours"] for c in checkins]},  # 睡眠
        "summary": {"sys_avg": sys_avg, "dia_avg": dia_avg, "sleep_avg": sleep_avg,  # 平均值
                    "count": len(checkins)},  # 次数
    }})  # 结束


@bp.get("/engine/residents")  # 管理员：居民列表
def residents():  # 视图
    """管理员查看全部居民档案。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    items = [_resident_payload(r) for r in _residents()]  # 组装
    return jsonify({"ok": True, "data": {"residents": items, "count": len(items)}})  # 返回


@bp.post("/engine/residents")  # 管理员：新增居民
def add_resident():  # 视图
    """新增一位社区居民档案（名称 / 年龄 / 房号 / 联系人电话必填）。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 解析
    name = (data.get("name_zh") or "").strip()  # 姓名
    room = (data.get("room") or "").strip()  # 房号
    phone = (data.get("phone") or "").strip()  # 联系人电话
    try:  # 年龄
        age = int(data.get("age"))
    except (TypeError, ValueError):  # 非法年龄
        return jsonify({"ok": False, "error": "age must be a number"}), 400  # 400
    if not name or len(name) > 20:  # 姓名校验
        return jsonify({"ok": False, "error": "resident name is required"}), 400  # 400
    if not room:  # 房号校验
        return jsonify({"ok": False, "error": "room is required"}), 400  # 400
    if not phone or len(phone) > 24:  # 电话校验
        return jsonify({"ok": False, "error": "contact phone is required"}), 400  # 400
    if not (50 <= age <= 120):  # 年龄范围
        return jsonify({"ok": False, "error": "age must be between 50 and 120"}), 400  # 400
    items = _residents()  # 现有居民
    new_id = max([int(r.get("id", 0)) for r in items] + [0]) + 1  # 新 id
    resident = {  # 新居民
        "id": new_id,  # id
        "name_zh": name, "name_en": name,  # 姓名（英文缺省同名）
        "age": age, "room": room,  # 年龄与房号
        "gender_zh": (data.get("gender_zh") or "女")[:4],  # 性别
        "gender_en": (data.get("gender_en") or "Female")[:12],  # 性别英文
        "community_zh": (data.get("community_zh") or "桂花社区")[:20],  # 社区
        "community_en": (data.get("community_en") or "Guihua Community")[:40],  # 社区英文
        "conditions_zh": [c.strip() for c in str(data.get("conditions_zh") or "").replace("，", ",").split(",") if
                          c.strip()],  # 慢病
        "conditions_en": [c.strip() for c in str(data.get("conditions_en") or "").replace(";", ",").split(",") if
                          c.strip()],  # 慢病英文
        "allergies_zh": (data.get("allergies_zh") or "无")[:30],  # 过敏
        "allergies_en": (data.get("allergies_en") or "None")[:40],  # 过敏英文
        "contacts": [{"name_zh": (data.get("contact_name") or "家属")[:20],
                      "name_en": (data.get("contact_name") or "Family")[:20],  # 联系人
                      "relation_zh": "家属", "relation_en": "Family", "phone": phone}],  # 关系与电话
        "doctor_zh": "李医生（社区卫生服务中心）", "doctor_en": "Dr. Li (community health centre)",  # 默认医生
    }  # 结束
    items.append(resident)  # 追加
    _save_residents(items)  # 保存
    _store().log(user["username"], "elder_resident_add", {"id": new_id, "name": name})  # 审计
    return jsonify({"ok": True, "data": {"resident": _resident_payload(resident),  # 返回
                                         "count": len(items)}})  # 总数


@bp.patch("/engine/residents/<int:rid>")  # 管理员：修改居民
def update_resident(rid):  # 视图
    """修改居民的姓名、房号或联系人电话。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    data = request.get_json(silent=True) or {}  # 解析
    items = _residents()  # 现有
    target = next((r for r in items if int(r.get("id", 0)) == rid), None)  # 查找
    if not target:  # 不存在
        return jsonify({"ok": False, "error": "resident not found"}), 404  # 404
    if data.get("name_zh"):  # 改姓名
        target["name_zh"] = str(data["name_zh"]).strip()[:20]  # 写入
    if data.get("room"):  # 改房号
        target["room"] = str(data["room"]).strip()[:30]  # 写入
    if data.get("phone"):  # 改联系人电话
        contacts = target.get("contacts") or []
        if contacts:  # 有联系人
            contacts[0]["phone"] = str(data["phone"]).strip()[:24]  # 更新第一联系人
        else:  # 没有联系人
            target["contacts"] = [{"name_zh": "家属", "name_en": "Family",  # 新建联系人
                                   "relation_zh": "家属", "relation_en": "Family",  # 关系
                                   "phone": str(data["phone"]).strip()[:24]}]  # 电话
    if data.get("age") is not None:  # 改年龄
        try:
            target["age"] = max(50, min(120, int(data["age"])))  # 限制范围
        except (TypeError, ValueError):  # 非法
            pass  # 忽略
    _save_residents(items)  # 保存
    _store().log(user["username"], "elder_resident_update", {"id": rid})  # 审计
    return jsonify({"ok": True, "data": {"resident": _resident_payload(target)}})  # 返回


@bp.delete("/engine/residents/<int:rid>")  # 管理员：删除居民
def delete_resident(rid):  # 视图
    """删除居民档案；至少保留一位。"""
    user = _current_user()  # 当前用户
    if not user or user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    items = _residents()  # 现有
    kept = [r for r in items if int(r.get("id", 0)) != rid]  # 过滤
    if len(kept) == len(items):  # 没删到
        return jsonify({"ok": False, "error": "resident not found"}), 404  # 404
    if not kept:  # 不允许删光
        return jsonify({"ok": False, "error": "at least one resident must remain"}), 400  # 400
    _save_residents(kept)  # 保存
    _store().log(user["username"], "elder_resident_delete", {"id": rid})  # 审计
    return jsonify({"ok": True, "data": {"count": len(kept)}})  # 返回


@bp.get("/engine/family")  # 家属视图
def family():  # 视图
    """返回最近打卡与呼救记录，供家属了解情况。"""
    user = _current_user()  # 当前用户
    resident = resident_for(user)  # 居民
    checkins = _checkin_list(user, limit=7) if user else []  # 最近打卡
    sos_rows = _store().list_records(user_id=user["id"], kind="elder_sos", limit=5) if user else []  # 呼救
    chats = _store().list_records(user_id=user["id"], kind="elder_chat", limit=6) if user else []  # 聊天
    return jsonify({"ok": True, "data": {  # 返回
        "resident": _resident_payload(resident),  # 居民
        "checkins": list(reversed(checkins)),  # 打卡（最新在前）
        "sos": [{"id": r["id"], "at": r["created_at"],  # 呼救
                 "reason": (r.get("payload") or {}).get("reason", "")} for r in sos_rows],  # 原因
        "chats": [{"at": r["created_at"],  # 聊天记录
                   "message": (r.get("payload") or {}).get("message", ""),  # 原话
                   "intent": (r.get("payload") or {}).get("intent", ""),
                   "sentiment": (r.get("payload") or {}).get("sentiment", 0)} for r in chats],  # 情感
        "contacts": resident["contacts"],  # 联系人
    }})  # 结束
