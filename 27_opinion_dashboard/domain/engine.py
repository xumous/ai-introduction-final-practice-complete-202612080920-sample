# -*- coding: utf-8 -*-
"""domain/engine.py —— “网络舆情监测与分析仪表盘”（项目 27）的业务核心。

项目背景：学校要评估“AI 进入大学课堂”这件事在师生中的真实反应。
我们内置了 60 条中英双语帖子（作者、时间、点赞、转发、正文），并在其上跑一整套分析流水线：

1. 情感分析：词典法 + 否定词 + 程度副词 + 领域词表，输出 positive / neutral / negative 与 -1~1 的分数；
2. 情绪分类：朴素贝叶斯把帖子分到 支持 / 担忧 / 批评 / 期待 / 中立 五类；
3. 话题聚类：TF-IDF 向量化后用 K-Means 聚成 3~5 类，并给出每类的主题词；
4. 降维可视化：PCA 把高维 TF-IDF 向量投影到二维平面，画出散点；
5. 影响力分析：把“转发关系”建成有向图，用 PageRank 找出真正有影响力的账号；
6. 趋势分析：按小时聚合帖子量、负面量，画出折线；
7. 预警：负面比例超过阈值时给出告警；
8. 简报生成：把上面的结论组织成“态势 / 趋势 / 风险 / 建议”四段双语简报。

所有数据离线、确定性生成，运行期不联网；同一请求参数必然得到同一结果。
"""

# 标准库
import json  # 解析粘贴进来的 JSON
from datetime import datetime, timedelta  # 时间戳生成与分桶

# Flask
from flask import Blueprint, request, jsonify, current_app

# 公共算法：分词、TF-IDF、情感分析
from core.ai_logic import tokenize, tfidf_fit, sentiment_analyze
# 公共算法：K-Means、PCA、朴素贝叶斯
from core.mini_ai import kmeans_fit, pca_fit, naive_bayes_fit, naive_bayes_predict, normalize

# 蓝图：挂载到 /api 前缀
bp = Blueprint("opinion_engine", __name__)

# ---------------------------------------------------------------------------
# 一、账号目录（12 个校内账号，影响力分析就在这些节点上做 PageRank）
# ---------------------------------------------------------------------------

AUTHORS = [  # 账号列表：id / 名称 / 身份 / 粉丝数 / 认证
    {"id": "a0", "name": "Dean's Office", "role_en": "University administration", "role_zh": "教务处",
     "followers": 42000, "verified": True},
    {"id": "a1", "name": "Prof. Lin", "role_en": "Computer science professor", "role_zh": "计算机学院教授",
     "followers": 18600, "verified": True},
    {"id": "a2", "name": "Ms. Zhou", "role_en": "Educational technology teacher", "role_zh": "教育技术教师",
     "followers": 9400, "verified": False},
    {"id": "a3", "name": "Chen (sophomore)", "role_en": "Undergraduate student", "role_zh": "大二学生",
     "followers": 2100, "verified": False},
    {"id": "a4", "name": "Zhe (PhD)", "role_en": "Doctoral researcher", "role_zh": "博士研究生", "followers": 5300,
     "verified": False},
    {"id": "a5", "name": "Ms. Wang", "role_en": "Academic advisor", "role_zh": "辅导员", "followers": 7800,
     "verified": False},
    {"id": "a6", "name": "Xu Commentary", "role_en": "Education commentator", "role_zh": "教育评论员",
     "followers": 132000, "verified": True},
    {"id": "a7", "name": "Library Digital Team", "role_en": "Library services", "role_zh": "图书馆数字资源组",
     "followers": 11500, "verified": True},
    {"id": "a8", "name": "Lin (freshman)", "role_en": "First-year student", "role_zh": "大一新生", "followers": 640,
     "verified": False},
    {"id": "a9", "name": "Ms. Zhang (HR)", "role_en": "Corporate recruiter", "role_zh": "企业招聘经理",
     "followers": 27600, "verified": True},
    {"id": "a10", "name": "Dr. Wei", "role_en": "AI ethics researcher", "role_zh": "AI 伦理研究者", "followers": 32100,
     "verified": True},
    {"id": "a11", "name": "Campus Voice", "role_en": "Student media outlet", "role_zh": "校园媒体", "followers": 68000,
     "verified": True},
]  # 账号列表结束

AUTHOR_BY_ID = {a["id"]: a for a in AUTHORS}  # 便于按 id 查账号

# 帖子时间基线：固定到某天早上 6 点，保证演示数据永远落在同一天，便于复现图表。
BASE_TIME = datetime(2026, 12, 6, 6, 0)  # 固定起点

# ---------------------------------------------------------------------------
# 二、60 条内置帖子
# 每行含义：(作者下标, 相对基线的分钟数, 点赞, 转发, 英文正文, 中文正文, 转发自第几条)
# 转发自填 0 表示原创；填 1~60 表示该帖是对第 N 条的转发 / 评论。
# ---------------------------------------------------------------------------

_RAW_POSTS = [  # 原始数据表
    (0, 30, 1820, 240,
     "Pilot notice: from next term every first-year course will include a mandatory AI-literacy module. Details follow.",
     "试点通知：下学期起，所有大一课程都将加入必修的 AI 素养模块，细则另行发布。", 0),
    (1, 55, 960, 88,
     "I used an AI assistant to draft feedback for 120 lab reports. It saved me two evenings and students got answers faster.",
     "我用 AI 助手为 120 份实验报告起草评语，省下两个晚上，学生也更快拿到反馈。", 0),
    (2, 90, 1240, 156,
     "Personalised practice adapts to each student's mistakes. In our trial the weakest students improved the most.",
     "个性化练习会针对每个学生的错题调整，试点里进步最大的正是基础最弱的学生。", 0),
    (3, 140, 640, 51,
     "Honestly I paste the question into a chatbot, copy the answer, and feel like I learned nothing. That scares me.",
     "说实话，我把题目粘给 AI，复制答案，然后觉得自己什么都没学到。这让我害怕。", 0),
    (4, 180, 410, 33, "AI is great for mapping the literature, but every citation still has to be checked by hand.",
     "AI 很适合梳理文献脉络，但每一条引用仍然必须人工核对。", 0),
    (5, 210, 880, 120,
     "Found eleven essays this week that were clearly generated. Checking honesty is becoming a second job.",
     "这周发现十一篇明显是生成的作业。核查诚信快成了我的第二份工作。", 0),
    (6, 260, 2100, 410, "AI will not replace professors, but professors who refuse to use it will lose the room.",
     "AI 不会取代教授，但拒绝使用它的教授会失去课堂。", 0),
    (7, 300, 720, 64, "New workshop: using AI to search library databases without drowning in hallucinations.",
     "新工作坊：用 AI 检索图书馆数据库，同时避免被“幻觉”淹没。", 0),
    (8, 350, 180, 22,
     "Everyone else seems to already know these tools. I don't know where to start and nobody teaches us.",
     "好像所有人都已经会用这些工具了，我却不知道从哪开始，也没人教我们。", 0),
    (9, 390, 1520, 230, "Graduate hiring now assumes AI fluency; we screen for it in the first interview.",
     "校招已经默认候选人会用 AI，我们在第一轮面试就会考察。", 0),
    (10, 430, 1980, 350, "Before we upload student essays to a chatbot, who owns that data and how long is it kept?",
     "在把学生论文上传给聊天机器人之前，谁拥有这些数据？会保存多久？", 0),
    (11, 470, 860, 140, "Survey of 812 students: 63% use AI weekly, 41% say they have never been taught how.",
     "812 名学生调查：63% 每周使用 AI，41% 表示从未有人教过他们怎么用。", 0),
    (3, 520, 320, 18,
     "Our teacher now asks us to declare AI use in every assignment. It made me think about what I actually contribute.",
     "老师现在要求每次作业都声明 AI 使用情况，这反而让我思考自己到底贡献了什么。", 0),
    (1, 560, 1120, 170,
     "The point is not banning AI, it is redesigning assessment so the process, not just the product, is graded.",
     "关键不是禁用 AI，而是重新设计考核，让过程而不只是结果被评价。", 13),
    (6, 610, 1750, 390, "Every university is writing an AI policy. Most of them are unenforceable slogans.",
     "每所大学都在写 AI 政策，其中大多数是无法执行的口号。", 0),
    (2, 650, 980, 130, "I built an AI tutor for after-hours questions; midnight panic messages dropped by half.",
     "我做了个课后答疑的 AI 助教，半夜的恐慌消息少了一半。", 0),
    (9, 700, 1400, 260,
     "Please stop teaching students to prompt. Teach them to verify. We reject confident wrong answers.",
     "别只教学生写提示词，要教他们验证。自信的错误答案我们一律拒绝。", 0),
    (10, 740, 2240, 470,
     "An AI that grades essays can inherit the biases of its training data. We need audits, not press releases.",
     "给论文打分的 AI 会继承训练数据的偏见。我们需要审计，而不是新闻稿。", 0),
    (11, 780, 690, 95, "Campus forum thread on AI and exams has 1,400 replies in 48 hours.",
     "校园论坛关于 AI 与考试的帖子 48 小时内已有 1400 条回复。", 0),
    (8, 820, 240, 31, "AI explanations are faster than office hours, but I miss the feeling of being taught.",
     "AI 的讲解比答疑时间更快，但我怀念“被人教”的感觉。", 0),
    (4, 870, 450, 40,
     "Our lab now requires a reproducibility note: which model, which prompt, which version. Good practice.",
     "实验室现在要求写可复现说明：哪个模型、哪条提示、哪个版本。这是好习惯。", 0),
    (5, 910, 760, 210, "A student told me AI wrote the apology for using AI. I did not know whether to laugh or cry.",
     "有学生告诉我，那份“为使用 AI 道歉”的检讨也是 AI 写的。我不知道该笑还是该哭。", 0),
    (7, 960, 540, 48,
     "Database licences still forbid uploading licensed PDFs to public models. Read the contract before you paste.",
     "数据库授权仍然禁止把有版权的 PDF 上传到公共模型。粘贴之前先读合同。", 0),
    (0, 1000, 1620, 290, "Budget approved for campus GPU capacity: two teaching clusters shared across faculties.",
     "校园算力预算获批：两个教学集群，跨学院共享。", 0),
    (1, 1040, 890, 105,
     "Flipped classroom plus AI preparation: class time finally goes to discussion instead of transcription.",
     "翻转课堂加上 AI 预习，课堂时间终于用于讨论，而不是抄板书。", 0),
    (
        6, 1090, 1880, 520,
        "The real risk is not cheating, it is that students stop believing their own thinking matters.",
        "真正的风险不是作弊，而是学生不再相信自己的思考有价值。", 6),
    (2, 1130, 1030, 145,
     "Two sections compared: the AI-assisted group scored 6 points higher, but only when the teacher reviewed the prompts.",
     "两个班对照：使用 AI 的一组平均高 6 分，但前提是老师检查过他们的提示词。", 0),
    (3, 1180, 300, 26, "Our dorm shares one paid account. Five people, one login. Nobody talks about the cost.",
     "我们宿舍共用一个付费账号，五个人一个登录，没人谈成本。", 0),
    (9, 1220, 1180, 190, "Interview question of the month: show me a case where the model was wrong and you caught it.",
     "本月面试题：举一个模型出错、而你发现了的例子。", 0),
    (10, 1270, 1690, 310,
     "Consent forms for classroom recording and AI transcription should be the default, not an afterthought.",
     "课堂录音与 AI 转写的知情同意书应当是默认流程，而不是事后补丁。", 0),
    (11, 1310, 720, 88, "Profile: the professor who replaced half her slides with live AI failures.",
     "人物报道：那位把一半幻灯片换成“现场让 AI 翻车”的教授。", 0),
    (4, 1360, 390, 37, "I use AI to explain code I inherited. It is like having a patient senior who never sighs.",
     "我用 AI 解释接手的老代码，就像有一个永远不叹气的耐心师兄。", 0),
    (5, 1400, 910, 240,
     "Three students admitted they cannot read the AI output they submitted. That is the real emergency.",
     "三个学生承认，他们根本读不懂自己交上去的 AI 输出。这才是真正的紧急情况。", 22),
    (8, 1450, 210, 29, "Turns out the AI was confidently wrong about our lab safety rules. I almost trusted it.",
     "结果 AI 对我们的实验室安全规则自信地答错了，我差点就信了。", 0),
    (0, 1490, 1470, 205,
     "Draft policy: AI use is allowed unless a course says otherwise; exams may require an oral defence.",
     "政策草案：除课程另有规定，允许使用 AI；考试可要求口头答辩。", 0),
    (1, 1540, 1260, 198, "Oral defence of written work is the cheapest anti-cheating technology we have.",
     "对书面作业做口头答辩，是我们手上最便宜的防作弊技术。", 0),
    (2, 1580, 840, 96, "A quiet benefit: shy students ask the AI the questions they would never ask me.",
     "一个安静的好处：害羞的学生会去问 AI 那些他们永远不会问我的问题。", 0),
    (6, 1630, 1560, 340, "Universities are buying AI licences faster than they are training teachers to use them.",
     "大学买 AI 授权的速度，远快于培训老师怎么用。", 0),
    (7, 1670, 660, 72, "New guide: how to cite AI-assisted work in seven citation styles. Free, online, five minutes.",
     "新指南：七种引用格式下如何标注 AI 辅助工作。免费、在线、五分钟读完。", 0),
    (3, 1720, 430, 44,
     "I asked the AI to critique my essay and it found a real gap in my argument. That felt like cheating and learning at once.",
     "我让 AI 批评我的论文，它真找到了论证漏洞。那感觉既像作弊又像学习。", 35),
    (9, 1760, 1050, 165,
     "Soft skills are now the differentiator: judgement, communication, and the courage to say the model is wrong.",
     "现在拉开差距的是软技能：判断力、沟通力，以及敢说“模型错了”的勇气。", 0),
    (10, 1810, 1830, 395,
     "We cannot audit what we cannot see. Demand model documentation before signing campus contracts.",
     "看不见的东西无法审计。签校园合同之前，先要模型文档。", 0),
    (11, 1850, 980, 210, "Opinion split on campus: 48% welcome AI tutors, 39% worry about dependence.",
     "校园意见分裂：48% 欢迎 AI 助教，39% 担心产生依赖。", 0),
    (4, 1900, 360, 41,
     "Our supervisor banned AI in the thesis. Two weeks later he asked us to use it for the literature review.",
     "导师禁止在论文里用 AI，两周后他让我们用它做文献综述。", 0),
    (5, 1940, 700, 118, "I now grade the prompt log as part of the assignment. It is surprisingly honest.",
     "我现在把提示词记录也纳入评分，意外地诚实。", 38),
    (8, 1990, 190, 24, "Study group rule: no AI during the first twenty minutes. We argue first, then ask.",
     "学习小组规定：前二十分钟不许用 AI。先自己吵，再去问。", 0),
    (2, 2030, 760, 108,
     "AI translation made our exchange students' reading load manageable. That is inclusion, not just efficiency.",
     "AI 翻译让交换生的阅读量变得可控。这是包容，不只是效率。", 0),
    (1, 2070, 1340, 225, "The best prompt I have seen this term came from a student who had read the paper twice.",
     "这学期我见过最好的提示词，来自一个把论文读了两遍的学生。", 0),
    (6, 2120, 1420, 300, "If the exam can be answered by a model, the exam was measuring the wrong thing.",
     "如果一场考试能被模型答出来，那它测的就是错的东西。", 0),
    (0, 2160, 900, 130, "Reminder: AI-generated images in reports must be labelled; unlabelled use is misconduct.",
     "提醒：报告中的 AI 生成图像必须标注；未标注即属学术不端。", 30),
    (10, 2200, 1610, 280,
     "Students deserve to know when a grade was influenced by an automated system. Transparency is not optional.",
     "学生有权知道成绩是否受自动化系统影响。透明不是可选项。", 0),
    (3, 2240, 280, 20, "I pay for one AI subscription instead of three textbooks this term. Not sure that is progress.",
     "这学期我买了一个 AI 订阅，省下三本教材。不确定这算不算进步。", 0),
    (9, 2280, 970, 150,
     "We no longer ask for a cover letter. We ask for a ten-minute explanation of a decision the candidate made.",
     "我们不再要求求职信，而是让候选人用十分钟解释自己做过的某个决定。", 0),
    (7, 2320, 520, 60, "Reminder: AI summaries of paywalled papers are not citations. Link the source.",
     "提醒：对付费论文的 AI 摘要不能当引用，请链接原始来源。", 23),
    (4, 2360, 470, 58,
     "Ran the same research question through three models. Three different answers. Verification is the skill.",
     "同一个研究问题跑了三个模型，得到三个答案。验证才是核心能力。", 0),
    (8, 2400, 260, 34,
     "I finally used AI to debug my code instead of copying the fix. It walked me through the error. That worked.",
     "我终于用 AI 调试而不是直接抄答案，它带着我一步步看错误。这招有效。", 0),
    (5, 2440, 610, 74,
     "Parents ask me whether AI will get their child through university. I say it depends who is driving.",
     "家长问我 AI 能不能让孩子顺利毕业。我说要看是谁在开车。", 0),
    (2, 2480, 830, 122, "We published our prompt library for the whole faculty. Adoption doubled in a month.",
     "我们把提示词库向全体教师开放，一个月内使用率翻倍。", 47),
    (11, 2520, 740, 96, "Live blog: the AI-in-the-classroom town hall, 300 seats, standing room only.",
     "直播：AI 进课堂听证会，300 个座位，站无虚席。", 0),
    (6, 2560, 1970, 560,
     "My prediction: within three years AI literacy will be a graduation requirement, and nobody will call it AI anymore.",
     "我的预测：三年内 AI 素养会成为毕业要求，而没人再叫它 AI。", 43),
]  # 原始数据表结束


def _build_posts():  # 把原始表展开成完整帖子对象
    """返回帖子列表，每条包含 id、作者、时间、互动量与双语正文。"""
    posts = []  # 结果容器
    for index, row in enumerate(_RAW_POSTS):  # 遍历原始表
        author_idx, minutes, likes, reposts, en, zh, repost_of = row  # 解包一行
        posts.append({  # 组装一条帖子
            "id": index + 1,  # 1 开始的编号，便于前端展示与转发引用
            "author_id": AUTHORS[author_idx]["id"],  # 作者 id
            "created_at": (BASE_TIME + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M"),  # 固定时间戳
            "minutes": minutes,  # 相对分钟（排序用）
            "likes": likes,  # 点赞
            "reposts": reposts,  # 转发
            "content_en": en,  # 英文正文
            "content_zh": zh,  # 中文正文
            "repost_of": repost_of,  # 转发自第几条（0 = 原创）
            "imported": False,  # 是否用户导入
        })
    return posts  # 返回


POSTS = _build_posts()  # 内置帖子（模块级只构造一次）

# ---------------------------------------------------------------------------
# 三、情感与情绪
# ---------------------------------------------------------------------------

# 领域情感词表：通用词典对教育 / AI 话题覆盖不足，这里补充一批“校内语境”词。
DOMAIN_POSITIVE = {
    "improve", "improved", "benefit", "benefits", "helpful", "faster", "freedom",  # 英文正向
    "inclusion", "transparent", "verified", "adoption", "progress", "patient",  # 英文正向
    "提升", "提高", "减负", "效率", "个性化", "公平", "包容", "进步", "受益", "帮助",  # 中文正向
    "透明", "可信", "省时", "有效", "方便", "支持", "欢迎", "好用", "耐心", "值得",  # 中文正向
}  # 正向词表结束

DOMAIN_NEGATIVE = {
    "cheat", "cheating", "cheated", "dependence", "dependent", "bias", "biased",  # 英文负向
    "hallucination", "hallucinations", "misconduct", "surveillance", "unemploy",  # 英文负向
    "作弊", "抄袭", "依赖", "偏见", "歧视", "监控", "隐私", "失业", "取代", "风险",  # 中文负向
    "崩溃", "翻车", "幻觉", "不端", "担心", "焦虑", "害怕", "不满", "反对", "失去",  # 中文负向
    "成本", "门槛", "差距", "无法", "看不懂", "吐槽", "激烈", "分裂", "紧急",  # 中文负向
}  # 负向词表结束


def analyze_sentiment(text_en, text_zh):  # 领域情感分析
    """在公共词典法的基础上叠加领域词表，返回 {"score","label","hits"}。

    做法：
    1) 先用 core.ai_logic.sentiment_analyze 得到基础分（含否定与程度副词处理）；
    2) 再用本项目词表统计命中次数，得到领域分；
    3) 两者加权相加并截断到 [-1,1]，最后按阈值三分类。
    """
    base = sentiment_analyze((text_en or "") + " " + (text_zh or ""))  # 公共词典法
    tokens = set(tokenize((text_en or "") + " " + (text_zh or "")))  # 分词并去重
    pos_hits = sorted(tokens & DOMAIN_POSITIVE)  # 命中的正向词
    neg_hits = sorted(tokens & DOMAIN_NEGATIVE)  # 命中的负向词
    domain = 0.0  # 领域得分
    if pos_hits or neg_hits:  # 有命中才归一化
        domain = (len(pos_hits) - len(neg_hits)) / float(len(pos_hits) + len(neg_hits))  # 命中比例的差
    score = max(-1.0, min(1.0, base["score"] * 0.45 + domain * 0.75))  # 加权融合
    label = "positive" if score > 0.12 else ("negative" if score < -0.12 else "neutral")  # 三分类
    hits = [{"word": w, "polarity": 1} for w in pos_hits] + [{"word": w, "polarity": -1} for w in neg_hits]  # 命中明细
    return {"score": round(score, 4), "label": label, "hits": hits[:10]}  # 返回


# 情绪标签定义（比正/中/负更细，用于“情绪分布”卡片）
EMOTIONS = [
    {"key": "support", "en": "Support", "zh": "支持"},  # 支持
    {"key": "concern", "en": "Concern", "zh": "担忧"},  # 担忧
    {"key": "criticize", "en": "Criticism", "zh": "批评"},  # 批评
    {"key": "expect", "en": "Expectation", "zh": "期待"},  # 期待
    {"key": "neutral", "en": "Neutral", "zh": "中立"},  # 中立
]  # 标签结束

EMOTION_BY_KEY = {e["key"]: e for e in EMOTIONS}  # 便于查询

# 朴素贝叶斯的情绪训练语料：短句 + 标签，覆盖中英文关键词。
EMOTION_TRAINING = [
    ("we love it it is great and helpful", "support"),  # 英文支持
    ("excellent improvement students benefit a lot", "support"),  # 英文支持
    ("很好 支持 有效 提升 学生 受益", "support"),  # 中文支持
    ("我喜欢 这个 工具 很 好用", "support"),  # 中文支持
    ("i worry about dependence and privacy", "concern"),  # 英文担忧
    ("risk bias data surveillance concern", "concern"),  # 英文担忧
    ("担心 依赖 隐私 风险 焦虑", "concern"),  # 中文担忧
    ("害怕 学生 失去 思考", "concern"),  # 中文担忧
    ("this is wrong useless cheating unacceptable", "criticize"),  # 英文批评
    ("refuse protest misconduct unfair", "criticize"),  # 英文批评
    ("作弊 抄袭 反对 不满 错误", "criticize"),  # 中文批评
    ("无法 看不懂 翻车 吐槽", "criticize"),  # 中文批评
    ("i hope the future will be better look forward", "expect"),  # 英文期待
    ("hope soon future potential plan", "expect"),  # 英文期待
    ("希望 期待 未来 计划 潜力", "expect"),  # 中文期待
    ("期待 很快 落地 试点", "expect"),  # 中文期待
    ("survey report data policy announcement", "neutral"),  # 英文中立
    ("notice campus forum thread reminder", "neutral"),  # 英文中立
    ("调查 数据 通知 政策 提醒", "neutral"),  # 中文中立
    ("论坛 帖子 会议 直播", "neutral"),  # 中文中立
]  # 训练语料结束

EMOTION_MODEL = naive_bayes_fit([tokenize(t) for t, _ in EMOTION_TRAINING],  # 文档 = 分词结果
                                [lab for _, lab in EMOTION_TRAINING])  # 标签


def classify_emotion(text_en, text_zh, sentiment_label):  # 情绪分类
    """朴素贝叶斯给出“情绪色彩”，情感极性负责“正负”，两者组合成最终标签。

    这样做的原因：帖子往往又夸又骂（例如“AI 很好，但我担心依赖”），
    单靠一个分类器容易把整体极性判断错。极性用可解释的词典法，情绪用 NB 细化：
      - 负面 + NB 判为担忧 → 担忧；负面 + 其它 → 批评
      - 正面 + NB 判为期待 → 期待；正面 + 其它 → 支持
      - 中立 + NB 判为期待 → 期待；否则中立
    """
    label, scores = naive_bayes_predict(EMOTION_MODEL, tokenize((text_en or "") + " " + (text_zh or "")))  # NB 预测
    label = label or "neutral"  # 兜底
    if sentiment_label == "negative":  # 负面
        label = "concern" if label in ("concern", "support", "neutral") else "criticize"  # 担忧 / 批评
    elif sentiment_label == "positive":  # 正面
        label = "expect" if label == "expect" else "support"  # 期待 / 支持
    else:  # 中立
        label = "expect" if label == "expect" else "neutral"  # 期待 / 中立
    top = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:3]  # 概率最高的三类
    return {"label": label, "scores": [{"key": k, "score": round(v, 4)} for k, v in top]}  # 返回


# ---------------------------------------------------------------------------
# 四、PageRank 影响力分析
# ---------------------------------------------------------------------------

def pagerank(edges, nodes, damping=0.85, iterations=40):  # 带权 PageRank
    """edges 为 [(源, 目标, 权重)]；返回 {节点: 分数}，总和归一化为 1。"""
    n = len(nodes)  # 节点数
    if not nodes:  # 无节点
        return {}  # 空
    score = {node: 1.0 / n for node in nodes}  # 均匀初始化
    out_weight = {node: 0.0 for node in nodes}  # 每个节点的出边权重和
    for src, _dst, weight in edges:  # 遍历边
        out_weight[src] = out_weight.get(src, 0.0) + weight  # 累加
    for _ in range(iterations):  # 幂迭代
        new_score = {node: (1.0 - damping) / n for node in nodes}  # 随机跳转项
        for src, dst, weight in edges:  # 遍历边
            if out_weight.get(src, 0.0) <= 0:  # 出度为 0
                continue  # 跳过
            new_score[dst] = new_score.get(dst, 0.0) + damping * score[src] * weight / out_weight[src]  # 分配权重
        dangling = sum(score[node] for node in nodes if out_weight.get(node, 0.0) <= 0)  # 悬挂节点质量
        if dangling > 0:  # 有悬挂节点
            share = damping * dangling / n  # 平均分配
            for node in nodes:  # 遍历
                new_score[node] = new_score.get(node, 0.0) + share  # 加上
        total = sum(new_score.values()) or 1.0  # 归一化分母
        score = {node: val / total for node, val in new_score.items()}  # 归一化
    return score  # 返回


def build_edges(posts):  # 从转发关系构建影响力图
    """边 = 转发者 → 原作者，权重随互动量上升；原创帖也会给自己一条自环以示活跃。"""
    edges = []  # 边列表
    for post in posts:  # 遍历帖子
        src = post["author_id"]  # 转发者
        weight = 1.0 + post["likes"] / 300.0 + post["reposts"] / 120.0  # 互动量转权重
        target_id = post.get("repost_of")  # 转发自第几条
        if target_id:  # 是转发
            original = next((p for p in posts if p["id"] == target_id), None)  # 找原帖
            if original:  # 找到
                edges.append((src, original["author_id"], round(weight, 3)))  # 加边
                continue  # 处理下一条
        edges.append((src, src, round(weight * 0.35, 3)))  # 原创：自环，表示内容产出
    return edges  # 返回


# ---------------------------------------------------------------------------
# 五、话题聚类与降维
# ---------------------------------------------------------------------------

# 主题词 -> 双语标签的映射表：聚类是无监督的，但展示时需要人能看懂的名字。
TOPIC_HINTS = [
    ({"exam", "cheat", "cheating", "grading", "assessment", "integrity", "misconduct", "oral", "考试", "作弊", "评分",
      "答辩", "诚信", "作业"},
     "Assessment & academic integrity", "考核与学术诚信"),
    ({"privacy", "data", "consent", "audit", "bias", "ethic", "eth", "surveillance", "transparent", "隐私", "数据",
      "伦理", "偏见", "同意", "审计", "透明"},
     "Ethics, privacy & governance", "伦理、隐私与治理"),
    ({"teacher", "faculty", "classroom", "teaching", "flipped", "professor", "workshop", "training", "教师", "老师",
      "课堂", "教学", "培训", "工作坊", "教授"},
     "Teaching practice & faculty", "教学方式与教师发展"),
    (
        {"policy", "budget", "campus", "licence", "license", "university", "gpu", "pilot", "notice", "政策", "预算",
         "校园",
         "试点", "通知", "算力", "合同"},
        "Policy, budget & operations", "政策、预算与运营"),
    ({"library", "literature", "citation", "paper", "research", "database", "source", "cite", "文献", "引用", "论文",
      "图书馆", "数据库", "检索"},
     "Research & information literacy", "科研与信息素养"),
    ({"student", "freshman", "dependence", "learn", "skills", "study", "dorm", "shy", "学生", "新生", "依赖", "学习",
      "能力", "宿舍", "技能"},
     "Student experience & skills", "学生体验与能力"),
    ({"job", "hiring", "employ", "interview", "career", "graduate", "soft", "就业", "招聘", "面试", "求职", "毕业",
      "软技能"},
     "Employment & graduate skills", "就业与毕业生能力"),
]  # 映射表结束


def topic_label(terms):  # 根据主题词猜一个双语标题
    """terms 为该簇权重最高的若干词；取重合度最高的映射，全不命中则用通用名。"""
    vocab = set(terms)  # 转集合
    best, best_hits = None, 0  # 最优映射与命中数
    for keys, en, zh in TOPIC_HINTS:  # 遍历映射
        hits = len(vocab & keys)  # 交集大小
        if hits > best_hits:  # 更匹配
            best, best_hits = (en, zh), hits  # 更新
    if best:  # 有匹配
        return best[0], best[1]  # 返回
    return "Mixed discussion", "综合讨论"  # 兜底


def cluster_posts(posts, texts, k=4):  # TF-IDF + K-Means
    """返回聚类结果：每簇的规模、主题词、情感构成，以及 PCA 二维散点。

    重要工程细节：TF-IDF 词表通常有上千维，直接对上千维做 PCA（协方差矩阵 + Jacobi 特征分解）
    会非常慢。这里先按“全局权重”挑选前 140 个词做特征选择，再在 140 维上聚类与降维，
    既保留主要语义，又把计算量降到毫秒级——这是文本挖掘里非常常见的做法。
    """
    k = max(3, min(int(k), 5, max(1, len(posts))))  # k 限制在 3~5
    model = tfidf_fit(texts)  # 文档向量（已 L2 归一化）
    vectors = model["vectors"]  # 向量矩阵
    if len(vectors) < k:  # 样本不足
        return {"clusters": [], "scatter": [], "explained": [], "inertia": 0.0}  # 空结果
    vocab = model["vocab"]  # 完整词表
    dim = len(vocab)  # 维度
    weights = [sum(row[j] for row in vectors) for j in range(dim)]  # 每个词在所有文档中的总权重
    df = [sum(1 for row in vectors if row[j] > 0) for j in range(dim)]  # 每个词出现在多少篇文档里
    # 只保留“至少在 3 篇帖子里出现”的词：只出现一次的词会让该帖变成离群点，
    # 在 K-Means 里会独自占一个簇，导致聚类退化成“1 大 + 若干 1”。这是文本聚类的常见预处理。
    candidates = [j for j in range(dim) if df[j] >= 3 and weights[j] > 0]  # 候选词下标
    if len(candidates) < 20:  # 候选太少时放宽条件
        candidates = [j for j in range(dim) if df[j] >= 2 and weights[j] > 0] or list(range(dim))  # 放宽到 2 篇
    top_idx = sorted(candidates, key=lambda j: weights[j], reverse=True)[:140]  # 取权重最高的 140 个词
    reduced = [[row[j] for j in top_idx] for row in vectors]  # 降维后的特征矩阵
    reduced = [normalize(row) for row in reduced]  # 行归一化：让距离等价于余弦距离
    pca = pca_fit(reduced, n_components=min(5, len(top_idx)))  # LSA：投影到 5 维语义空间
    space = pca["projected"]  # 聚类就在语义空间里做，距离更平滑
    km = kmeans_fit(space, k=k, seed=27)  # K-Means（固定种子）
    clusters = []  # 聚类摘要
    for cid in range(k):  # 遍历每个簇
        members = [i for i, lab in enumerate(km["labels"]) if lab == cid]  # 成员下标
        if not members:  # 空簇
            clusters.append({"id": cid, "size": 0, "terms": [], "label_en": "Empty", "label_zh": "空簇",
                             "neg_ratio": 0.0, "mix": {}, "post_ids": []})  # 占位
            continue  # 继续
        # 主题词 = 该簇成员在 reduced 空间上的平均向量中权重最高的词（比质心更稳定）
        mean_vec = [sum(reduced[i][j] for i in members) / float(len(members)) for j in range(len(top_idx))]  # 平均向量
        ranked = sorted(range(len(mean_vec)), key=lambda j: mean_vec[j], reverse=True)[:10]  # 权重最高的位置
        terms = [vocab[top_idx[j]] for j in ranked if mean_vec[j] > 0]  # 映射回真实词
        label_en, label_zh = topic_label(terms)  # 双语标题
        neg = sum(1 for i in members if posts[i]["sentiment"]["label"] == "negative")  # 负面条数
        mix = {}  # 情感构成
        for i in members:  # 遍历成员
            lab = posts[i]["sentiment"]["label"]  # 情感标签
            mix[lab] = mix.get(lab, 0) + 1  # 计数
        clusters.append({  # 组装
            "id": cid, "size": len(members), "terms": terms,  # 规模与主题词
            "label_en": label_en, "label_zh": label_zh,  # 双语标题
            "neg_ratio": round(neg / float(len(members)), 3),  # 负面比例
            "mix": mix,  # 情感构成
            "post_ids": [posts[i]["id"] for i in members],  # 成员帖子
        })
    clusters.sort(key=lambda c: c["size"], reverse=True)  # 规模大的排前面
    scatter = []  # 散点
    for i, point in enumerate(pca["projected"]):  # 遍历投影点
        scatter.append({  # 组装
            "x": round(point[0], 4), "y": round(point[1], 4),  # 二维坐标
            "cluster": km["labels"][i],  # 所属簇
            "label": "#%d %s" % (posts[i]["id"], posts[i]["content_en"][:40]),  # tooltip
        })
    return {  # 返回
        "clusters": clusters,  # 聚类摘要
        "scatter": scatter,  # 散点
        "explained": [round(v, 4) for v in pca["explained_ratio"]],  # 解释方差比例
        "inertia": round(km["inertia"], 6),  # 簇内平方和
    }  # 结束


# ---------------------------------------------------------------------------
# 六、主分析流水线
# ---------------------------------------------------------------------------

def get_imported(user_id):  # 读取用户导入的帖子
    """导入内容存在 kv 表里，进程重启后仍然保留。"""
    if not user_id:  # 游客
        return []  # 不保存
    raw = _store().get_kv("opinion_imported:%s" % user_id, [])  # 从 kv 读取
    return raw if isinstance(raw, list) else []  # 容错


def save_imported(user_id, posts):  # 保存导入的帖子
    """最多保留 40 条，避免数据库无限膨胀。"""
    if not user_id:  # 游客不保存
        return  # 直接返回
    _store().set_kv("opinion_imported:%s" % user_id, posts[:40])  # 写 kv


def all_posts(user_id):  # 内置 + 导入
    """返回清洗后的帖子列表，每条都补齐 sentiment / emotion / author。"""
    imported = get_imported(user_id)  # 导入数据
    raw = POSTS + imported  # 合并
    enriched = []  # 结果
    for post in raw:  # 遍历
        author = AUTHOR_BY_ID.get(post.get("author_id"), AUTHORS[3])  # 作者兜底
        senti = analyze_sentiment(post.get("content_en", ""), post.get("content_zh", ""))  # 情感
        emo = classify_emotion(post.get("content_en", ""), post.get("content_zh", ""), senti["label"])  # 情绪
        enriched.append(dict(post, author=author, sentiment=senti, emotion=emo))  # 合并字段
    enriched.sort(key=lambda p: p.get("minutes", 0))  # 按时间排序
    return enriched  # 返回


def _normalize_filters(payload):  # 解析筛选条件
    """返回 (keyword, sentiment, emotion, author_id, cluster)。"""
    cluster = payload.get("cluster")  # 簇 id 可能是数字、字符串或空
    if cluster in ("", "all", None):  # 空值视为不筛选
        cluster = None  # 归一化
    elif str(cluster).isdigit():  # 数字字符串
        cluster = int(cluster)  # 转整数
    else:  # 非法值
        cluster = None  # 不筛选
    return (  # 元组
        str(payload.get("keyword") or "").strip().lower(),  # 关键词
        str(payload.get("sentiment") or "all"),  # 情感
        str(payload.get("emotion") or "all"),  # 情绪
        str(payload.get("author") or "all"),  # 作者
        cluster,  # 簇 id（可能为 None）
    )  # 结束


def _matches(post, keyword, sentiment, emotion, author_id, cluster, cluster_map):  # 单条是否通过筛选
    """所有条件为“与”关系；空条件视为不限制。"""
    if keyword:  # 关键词
        text = (post["content_en"] + " " + post["content_zh"]).lower()  # 中英正文
        if keyword not in text:  # 不含
            return False  # 淘汰
    if sentiment != "all" and post["sentiment"]["label"] != sentiment:  # 情感
        return False  # 淘汰
    if emotion != "all" and post["emotion"]["label"] != emotion:  # 情绪
        return False  # 淘汰
    if author_id != "all" and post["author_id"] != author_id:  # 作者
        return False  # 淘汰
    if cluster is not None and cluster_map.get(post["id"]) != int(cluster):  # 所属簇
        return False  # 淘汰
    return True  # 通过


def _trend(posts):  # 按小时聚合趋势
    """返回按时间升序的小时桶，每个桶含总量与三分类计数。"""
    buckets = {}  # 小时字符串 -> 计数
    for post in posts:  # 遍历
        hour = post["created_at"][:13] + ":00"  # 截到小时
        bucket = buckets.setdefault(hour, {"hour": hour, "count": 0, "positive": 0, "neutral": 0, "negative": 0})  # 初始化
        bucket["count"] += 1  # 总量
        bucket[post["sentiment"]["label"]] += 1  # 分类计数
    rows = [buckets[k] for k in sorted(buckets.keys())]  # 按时间排序
    for row in rows:  # 计算负面比例
        row["neg_ratio"] = round(row["negative"] / float(row["count"] or 1), 3)  # 比例
        row["label"] = row["hour"][5:]  # 横轴只显示 月-日 时
    return rows  # 返回


def analyze(payload, user):  # 主分析函数
    """完整流水线：情感 → 情绪 → 聚类 → PCA → PageRank → 趋势 → 预警。"""
    posts = all_posts(user["id"] if user else None)  # 全部帖子
    keyword, sentiment, emotion, author_id, cluster = _normalize_filters(payload)  # 筛选条件
    k = max(3, min(int(payload.get("k") or 4), 5))  # 聚类数
    threshold = max(0.05, min(float(payload.get("threshold") or 0.35), 0.9))  # 负面告警阈值
    lang = "zh" if str(payload.get("lang") or "en") == "zh" else "en"  # 聚类使用的语言
    texts = [(p["content_zh"] if lang == "zh" else p["content_en"]) for p in posts]  # 参与聚类的文本
    clustered = cluster_posts(posts, texts, k)  # 聚类
    cluster_map = {}  # 帖子 id -> 簇 id
    for cl in clustered["clusters"]:  # 遍历簇
        for pid in cl["post_ids"]:  # 遍历成员
            cluster_map[pid] = cl["id"]  # 记录映射
    filtered = [p for p in posts if _matches(p, keyword, sentiment, emotion, author_id, cluster, cluster_map)]  # 应用筛选
    total = len(filtered)  # 过滤后数量
    # 聚类是在全部帖子上做的，但界面上展示的规模必须与筛选结果一致，
    # 否则会出现“话题 25 条、总数 16 条”的矛盾，所以这里按筛选结果重算每个簇的规模与负面比例。
    filtered_ids = set(p["id"] for p in filtered)  # 过滤后的帖子 id
    display_clusters = []  # 展示用聚类摘要
    for cl in clustered["clusters"]:  # 遍历原聚类
        ids = [pid for pid in cl["post_ids"] if pid in filtered_ids]  # 交集
        if not ids:  # 该簇没有帖子通过筛选
            continue  # 跳过
        members = [p for p in filtered if p["id"] in set(ids)]  # 成员帖子
        neg = sum(1 for p in members if p["sentiment"]["label"] == "negative")  # 负面数
        mix = {}  # 情感构成
        for p in members:  # 遍历成员
            mix[p["sentiment"]["label"]] = mix.get(p["sentiment"]["label"], 0) + 1  # 计数
        display_clusters.append(dict(cl, post_ids=ids, size=len(ids),  # 覆盖规模
                                     neg_ratio=round(neg / float(len(ids)), 3), mix=mix))  # 覆盖负面比例
    counts = {"positive": 0, "neutral": 0, "negative": 0}  # 情感计数
    for post in filtered:  # 遍历
        counts[post["sentiment"]["label"]] += 1  # 累加
    emotion_counts = {e["key"]: 0 for e in EMOTIONS}  # 情绪计数初始化
    for post in filtered:  # 遍历
        emotion_counts[post["emotion"]["label"]] = emotion_counts.get(post["emotion"]["label"], 0) + 1  # 累加
    neg_ratio = round(counts["negative"] / float(total or 1), 4)  # 负面比例
    engagement = sum(p["likes"] + p["reposts"] * 2 for p in filtered)  # 互动量（转发权重更高）
    # PageRank 始终在全部帖子上计算，否则筛选会把影响力图切碎。
    edges = build_edges(posts)  # 转发图
    ranks = pagerank(edges, [a["id"] for a in AUTHORS])  # PageRank 分数
    influencers = []  # 影响力榜单
    for author in AUTHORS:  # 遍历账号
        posts_of_author = [p for p in posts if p["author_id"] == author["id"]]  # 该作者的帖子
        influencers.append({  # 组装
            "id": author["id"], "name": author["name"],  # 标识
            "role_en": author["role_en"], "role_zh": author["role_zh"],  # 身份
            "followers": author["followers"], "verified": author["verified"],  # 资料
            "score": round(ranks.get(author["id"], 0.0), 5),  # PageRank 分数
            "posts": len(posts_of_author),  # 帖子数
            "engagement": sum(p["likes"] + p["reposts"] for p in posts_of_author),  # 互动量
        })
    influencers.sort(key=lambda a: a["score"], reverse=True)  # 按影响力排序
    alerts = []  # 告警列表
    if neg_ratio >= threshold:  # 超过阈值
        alerts.append({  # 生成告警
            "level": "danger" if neg_ratio >= threshold * 1.5 else "warn",  # 级别
            "en": "Negative share %.1f%% exceeds the %.0f%% threshold — prepare a response brief." % (
                neg_ratio * 100, threshold * 100),  # 英文
            "zh": "负面占比 %.1f%%，已超过 %.0f%% 阈值，请准备回应简报。" % (neg_ratio * 100, threshold * 100),  # 中文
        })
    if counts["negative"] >= 5 and emotion_counts.get("concern", 0) >= 5:  # 担忧情绪集中
        alerts.append({
            "level": "warn",  # 级别
            "en": "Concern is the dominant emotion (%d posts) — address privacy and dependence explicitly." %
                  emotion_counts["concern"],  # 英文
            "zh": "担忧是主导情绪（%d 条），建议明确回应隐私与依赖问题。" % emotion_counts["concern"],  # 中文
        })
    if not alerts:  # 无风险
        alerts.append({
            "level": "ok",  # 正常
            "en": "No threshold breached. Keep monitoring the evening peak of activity.",  # 英文
            "zh": "未触发阈值，继续保持监测即可（注意晚间活跃高峰）。",  # 中文
        })
    trend = _trend(filtered)  # 趋势
    data = {  # 组装返回
        "posts": [_public_post(p) for p in filtered],  # 帖子流（精简字段）
        "kpi": {  # 顶部 KPI
            "total": total, "total_all": len(posts),  # 总数（过滤后 / 全部）
            "negative": counts["negative"], "neutral": counts["neutral"],  # 负 / 中
            "positive": counts["positive"], "neg_ratio": neg_ratio,  # 正 / 负面比例
            "engagement": engagement, "authors": len(set(p["author_id"] for p in filtered)),  # 互动与作者数
            "avg_score": round(sum(p["sentiment"]["score"] for p in filtered) / float(total or 1), 4),  # 平均情感分
        },
        "sentiment": {"counts": counts, "ratio": {  # 情感分布
            "positive": round(counts["positive"] / float(total or 1), 4),  # 正
            "neutral": round(counts["neutral"] / float(total or 1), 4),  # 中
            "negative": neg_ratio,  # 负
        }},
        "emotions": [dict(e, count=emotion_counts.get(e["key"], 0)) for e in EMOTIONS],  # 情绪分布
        "trend": trend,  # 趋势
        "clusters": display_clusters,  # 聚类（规模已按筛选结果重算）
        "scatter": clustered["scatter"],  # 散点
        "pca_explained": clustered["explained"],  # 解释方差
        "inertia": clustered["inertia"],  # 簇内平方和
        "influencers": influencers,  # 影响力榜
        "alerts": alerts,  # 告警
        "filters": {"keyword": keyword, "sentiment": sentiment, "emotion": emotion,  # 回显筛选
                    "author": author_id, "cluster": cluster, "k": k, "threshold": threshold, "lang": lang},  # 回显
        "summary_en": "Tracking %d posts from %d accounts: %.0f%% positive, %.0f%% negative. The loudest topic is “%s”." % (
            total, len(set(p["author_id"] for p in filtered)),
            100.0 * counts["positive"] / float(total or 1), 100.0 * neg_ratio,
            display_clusters[0]["label_en"] if display_clusters else "mixed discussion"),  # 英文摘要
        "summary_zh": "共监测 %d 条帖子、%d 个账号：正面 %.0f%%，负面 %.0f%%。声量最高的话题是“%s”。" % (
            total, len(set(p["author_id"] for p in filtered)),
            100.0 * counts["positive"] / float(total or 1), 100.0 * neg_ratio,
            display_clusters[0]["label_zh"] if display_clusters else "综合讨论"),  # 中文摘要
    }
    return data  # 返回


def _public_post(post):  # 裁剪帖子字段
    """只把前端需要的字段送出去，避免响应过大。"""
    return {  # 返回
        "id": post["id"], "created_at": post["created_at"],  # 标识与时间
        "author_id": post["author_id"], "author": post["author"],  # 作者
        "likes": post["likes"], "reposts": post["reposts"],  # 互动
        "content_en": post["content_en"], "content_zh": post["content_zh"],  # 正文
        "repost_of": post["repost_of"],  # 转发自
        "imported": post.get("imported", False),  # 是否导入
        "sentiment": post["sentiment"],  # 情感
        "emotion": post["emotion"],  # 情绪
    }  # 结束


# ---------------------------------------------------------------------------
# 七、舆情简报生成
# ---------------------------------------------------------------------------

def make_brief(data, threshold):  # 生成四段式简报
    """把分析结果翻译成一段可以直接念给院长听的文字（中英各一份）。"""
    kpi = data["kpi"]  # KPI
    clusters = data["clusters"]  # 聚类
    top_cluster = clusters[0] if clusters else {"label_en": "mixed", "label_zh": "综合", "size": 0, "terms": []}  # 最大话题
    neg_cluster = max(clusters, key=lambda c: c["neg_ratio"]) if clusters else top_cluster  # 负面最高的话题
    top_author = data["influencers"][0] if data["influencers"] else {"name": "-", "role_en": "", "role_zh": ""}  # 影响力第一
    trend = data["trend"]  # 趋势
    latest = trend[-1] if trend else {"count": 0, "negative": 0}  # 最近一小时
    peak = max(trend, key=lambda r: r["count"]) if trend else latest  # 峰值小时
    risk_level_en = "high" if kpi["neg_ratio"] >= threshold * 1.5 else (
        "medium" if kpi["neg_ratio"] >= threshold else "low")  # 风险等级
    risk_level_zh = "高" if kpi["neg_ratio"] >= threshold * 1.5 else (
        "中" if kpi["neg_ratio"] >= threshold else "低")  # 风险等级
    concern_count = next((e["count"] for e in data["emotions"] if e["key"] == "concern"), 0)  # 担忧情绪条数
    sections = [  # 四段
        {  # 1. 态势
            "key": "situation",  # 键
            "title_en": "Situation", "title_zh": "总体态势",  # 标题
            "body_en": ("%d posts from %d accounts in the monitoring window; %d positive, %d neutral, %d negative "
                        "(negative share %.1f%%). Total engagement %d. The largest topic cluster is “%s” with %d posts." % (
                            kpi["total"], kpi["authors"], kpi["positive"], kpi["neutral"], kpi["negative"],
                            kpi["neg_ratio"] * 100, kpi["engagement"], top_cluster["label_en"], top_cluster["size"])),
            # 英文
            "body_zh": ("监测窗口内共 %d 条帖子、%d 个账号：正面 %d 条、中立 %d 条、负面 %d 条（负面占比 %.1f%%），"
                        "总互动量 %d。声量最大的话题是“%s”，共 %d 条。" % (
                            kpi["total"], kpi["authors"], kpi["positive"], kpi["neutral"], kpi["negative"],
                            kpi["neg_ratio"] * 100, kpi["engagement"], top_cluster["label_zh"], top_cluster["size"])),
            # 中文
        },
        {
            "key": "trend",  # 键
            "title_en": "Trend", "title_zh": "传播趋势",  # 标题
            "body_en": ("Activity peaks at %s with %d posts; the latest hour has %d posts (%d negative). "
                        "Discussion is driven mostly by %s (%s)." % (
                            peak["label"], peak["count"], latest["count"], latest["negative"],
                            top_author["name"], top_author["role_en"])),  # 英文
            "body_zh": ("讨论在 %s 达到峰值，共 %d 条；最近一小时 %d 条（负面 %d 条）。"
                        "传播主要由 %s（%s）带动。" % (
                            peak["label"], peak["count"], latest["count"], latest["negative"],
                            top_author["name"], top_author["role_zh"])),  # 中文
        },
        {
            "key": "risk",  # 键
            "title_en": "Risk", "title_zh": "风险研判",  # 标题
            "body_en": (
                    "Overall risk level: %s. The most negative cluster is “%s” (negative share %.0f%%, keywords: %s). "
                    "%d posts express concern, which is the emotion to answer first." % (
                        risk_level_en, neg_cluster["label_en"], neg_cluster["neg_ratio"] * 100,
                        ", ".join(neg_cluster["terms"][:4]) or "-", concern_count)),  # 英文
            "body_zh": ("综合风险等级：%s。负面最集中的话题是“%s”（负面占比 %.0f%%，关键词：%s）。"
                        "有 %d 条帖子表达担忧，这是需要优先回应的情绪。" % (
                            risk_level_zh, neg_cluster["label_zh"], neg_cluster["neg_ratio"] * 100,
                            "、".join(neg_cluster["terms"][:4]) or "-", concern_count)),  # 中文
        },
        {
            "key": "advice",  # 键
            "title_en": "Recommended actions", "title_zh": "应对建议",  # 标题
            "body_en": ("1) Publish a one-page AI-use policy that names data retention and consent. "
                        "2) Run an open workshop for first-year students, who report the largest skills gap. "
                        "3) Move high-stakes assessment to process evidence (prompt logs, oral defence). "
                        "4) Reply publicly to “%s” within 24 hours to keep the narrative on facts." % neg_cluster[
                            "label_en"]),  # 英文
            "body_zh": ("1）发布一页纸的 AI 使用政策，明确数据留存与知情同意；"
                        "2）为大一新生开设公开工作坊，他们反馈的技能差距最大；"
                        "3）把高利害考核转向过程性证据（提示词记录、口头答辩）；"
                        "4）24 小时内就“%s”公开回应，把讨论拉回事实层面。" % neg_cluster["label_zh"]),  # 中文
        },
    ]  # 结束
    return {  # 返回
        "headline_en": "Opinion brief: AI in the university classroom (%s risk)" % risk_level_en,  # 英文标题
        "headline_zh": "舆情简报：AI 进入大学课堂（风险等级：%s）" % risk_level_zh,  # 中文标题
        "sections": sections,  # 四段正文
        "metrics": kpi,  # 关键指标
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),  # 生成时间
        "threshold": threshold,  # 阈值
    }  # 结束


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------

def _store():  # 取共享 Store
    """从 Flask 扩展中取出数据仓库。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """允许游客浏览分析结果，但导入与历史只对登录用户生效。"""
    header = request.headers.get("Authorization", "")  # 读取头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer / Cookie
    return _store().get_session_user(token) if token else None  # 换用户


@bp.get("/engine/dashboard")  # 仪表盘初始数据
def dashboard():  # 视图
    """用默认参数跑一次完整分析，前端首屏直接渲染。"""
    user = _current_user()  # 当前用户
    data = analyze({"k": 4, "threshold": 0.35, "lang": request.args.get("lang", "en")}, user)  # 默认分析
    return jsonify({"ok": True, "data": data})  # 返回


@bp.post("/engine/analyze")  # 按条件重新分析
def analyze_view():  # 视图
    """接收筛选条件与聚类参数，返回完整分析结果。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    user = _current_user()  # 当前用户
    data = analyze(payload, user)  # 分析
    if user:  # 登录用户写历史
        _store().add_record(user["id"], "opinion_analysis", {  # 记录
            "total": data["kpi"]["total"],  # 总数
            "neg_ratio": data["kpi"]["neg_ratio"],  # 负面比例
            "k": data["filters"]["k"],  # 聚类数
            "keyword": data["filters"]["keyword"],  # 关键词
            "sentiment": data["filters"]["sentiment"],  # 情感筛选
            "summary_en": data["summary_en"], "summary_zh": data["summary_zh"],  # 摘要
        })
        _store().log(user["username"], "opinion_analyze", {"neg_ratio": data["kpi"]["neg_ratio"]})  # 审计
    return jsonify({"ok": True, "data": data})  # 返回


@bp.post("/engine/import")  # 导入帖子
def import_posts():  # 视图
    """支持粘贴 JSON 数组；导入后立即返回一次完整分析。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    user = _current_user()  # 当前用户
    if not user:  # 必须登录才能保存
        return jsonify({"ok": False, "error": "sign in to import posts"}), 401  # 401
    raw = payload.get("posts")  # 可能是列表或字符串
    if isinstance(raw, str):  # 字符串
        try:
            raw = json.loads(raw)  # 解析 JSON
        except Exception:  # 解析失败
            return jsonify({"ok": False, "error": "invalid JSON"}), 400  # 400
    if not isinstance(raw, list) or not raw:  # 必须是非空列表
        return jsonify({"ok": False, "error": "posts must be a non-empty array"}), 400  # 400
    cleaned, errors = [], []  # 结果与错误
    existing = get_imported(user["id"])  # 已有导入（本次是追加）
    offset = len(existing)  # 新帖编号从已有数量往后排
    for index, item in enumerate(raw[:40]):  # 最多处理 40 条
        if not isinstance(item, dict):  # 必须是对象
            errors.append({"index": index, "error": "not an object"})  # 记录
            continue  # 跳过
        en = str(item.get("content_en") or item.get("content") or "").strip()  # 英文正文
        zh = str(item.get("content_zh") or item.get("content") or "").strip()  # 中文正文
        if not en and not zh:  # 正文为空
            errors.append({"index": index, "error": "content required"})  # 记录
            continue  # 跳过
        if len(en) > 400 or len(zh) > 400:  # 太长
            errors.append({"index": index, "error": "content too long"})  # 记录
            continue  # 跳过
        author_id = item.get("author_id") if item.get("author_id") in AUTHOR_BY_ID else "a3"  # 作者兜底
        created = str(
            item.get("created_at") or (BASE_TIME + timedelta(minutes=2600 + index)).strftime("%Y-%m-%d %H:%M"))  # 时间兜底
        cleaned.append({  # 组装
            "id": 1000 + offset + index,  # 用大编号避免与内置冲突
            "author_id": author_id,  # 作者
            "created_at": created[:16],  # 截到分钟
            "minutes": 2600 + offset + index,  # 排在最后
            "likes": max(0, min(int(item.get("likes") or 0), 100000)),  # 点赞
            "reposts": max(0, min(int(item.get("reposts") or 0), 100000)),  # 转发
            "content_en": en, "content_zh": zh,  # 正文
            "repost_of": 0,  # 导入帖不做转发图
            "source": str(item.get("author") or "")[:60],  # 原始作者名（展示用）
            "imported": True,  # 标记
        })
    if not cleaned:  # 一条都没成功
        return jsonify({"ok": False, "error": "no valid post", "data": {"errors": errors}}), 400  # 400
    save_imported(user["id"], existing + cleaned)  # 追加保存（最多 40 条）
    _store().log(user["username"], "opinion_import", {"count": len(cleaned)})  # 审计
    data = analyze(payload, user)  # 重新分析
    data["imported"] = {"accepted": len(cleaned), "errors": errors}  # 附带导入结果
    return jsonify({"ok": True, "data": data})  # 返回


@bp.post("/engine/import/clear")  # 清空导入
def clear_imported():  # 视图
    """删除当前用户导入的全部帖子。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "sign in required"}), 401  # 401
    save_imported(user["id"], [])  # 写空
    _store().log(user["username"], "opinion_import_clear")  # 审计
    return jsonify({"ok": True, "data": {"cleared": True}})  # 返回


@bp.post("/engine/brief")  # 生成简报
def brief():  # 视图
    """根据当前筛选条件生成四段式双语简报，并保存到历史。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    user = _current_user()  # 当前用户
    data = analyze(payload, user)  # 先分析
    threshold = data["filters"]["threshold"]  # 阈值
    result = make_brief(data, threshold)  # 生成简报
    if user:  # 登录用户
        _store().add_record(user["id"], "opinion_brief", {  # 保存
            "headline_en": result["headline_en"],  # 英文标题
            "headline_zh": result["headline_zh"],  # 中文标题
            "risk": result["metrics"]["neg_ratio"],  # 负面比例
            "sections": len(result["sections"]),  # 段数
            "summary_en": result["headline_en"],  # 摘要
            "summary_zh": result["headline_zh"],  # 摘要
        })
        _store().log(user["username"], "opinion_brief", {"neg_ratio": result["metrics"]["neg_ratio"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/history")  # 历史
def history():  # 视图
    """返回当前账号的分析与简报记录。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    kinds = ["opinion_analysis", "opinion_brief", "opinion_import"]  # 三类记录
    items = []  # 结果
    for kind in kinds:  # 遍历类型
        for rec in _store().list_records(user_id=user["id"], kind=kind, limit=15):  # 查询
            payload = rec.get("payload") or {}  # 内容
            items.append({  # 组装
                "id": rec["id"], "kind": kind.replace("opinion_", ""),  # 标识
                "at": rec["created_at"], "payload": payload,  # 时间与内容
                "summary_en": payload.get("summary_en") or payload.get("headline_en") or kind,  # 英文摘要
                "summary_zh": payload.get("summary_zh") or payload.get("headline_zh") or kind,  # 中文摘要
            })
    items.sort(key=lambda x: x["id"], reverse=True)  # 新的在前
    return jsonify({"ok": True, "data": {"items": items[:40], "count": len(items), "guest": False}})  # 返回


@bp.get("/engine/authors")  # 账号目录（前端筛选下拉）
def authors_view():  # 视图
    """返回全部账号及其实时 PageRank 影响力。"""
    user = _current_user()  # 当前用户
    posts = all_posts(user["id"] if user else None)  # 全部帖子
    ranks = pagerank(build_edges(posts), [a["id"] for a in AUTHORS])  # 影响力
    return jsonify({"ok": True, "data": {"authors": [  # 返回
        dict(a, score=round(ranks.get(a["id"], 0.0), 5)) for a in AUTHORS  # 附上分数
    ]}})  # 结束
