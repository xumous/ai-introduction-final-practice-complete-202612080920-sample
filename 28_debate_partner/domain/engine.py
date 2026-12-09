# -*- coding: utf-8 -*-
"""domain/engine.py —— “AI 辩论队队友”（项目 28）的业务核心。

项目要解决的问题：帮你先立论，再让一个“对手”狠狠攻击你的论证，从而在真实辩论前发现漏洞。
对应《人工智能导论》课程中的“知识表示 + 搜索 + 博弈 + NLP”四个模块：

1. 论证图（知识表示）：把“主张—理由—证据—反驳预案”表示成有向图，节点带强度与来源；
2. 论证检索：内置 24 张论点 / 论据卡（科技、就业、伦理、教育、安全五大领域，正反两方），
   用 TF-IDF 余弦相似度计算“与辩题的相关度”，再与卡片强度加权排序；
3. 博弈搜索：把“对手攻击 / 我方防守”建成零和博弈树，用 minimax + Alpha-Beta 剪枝
   找出最能削弱我方的攻击路径（深度 4 层），并给出对应的防守建议；
4. NLP 相似度：用户输入的反驳与论点卡做余弦相似度，判断“是否打在点上”；
5. 规则谬误检测：用正则规则识别滑坡、人身攻击、以偏概全、诉诸权威、虚假两难等谬误；
6. 评分卡：逻辑、证据、覆盖、反驳、谬误五个维度，加权成 0~100 的总分。

全部离线运行：没有大模型 API、没有联网检索，论据全部内置，结果可复现。
"""

# 标准库
import math  # 数值计算（指数、开方）
import re  # 正则：谬误规则与句式检测

# Flask
from flask import Blueprint, request, jsonify, current_app

# 公共算法：分词、TF-IDF、余弦相似度
from core.ai_logic import tokenize, tfidf_fit, cosine

# 蓝图：挂到 /api 前缀
bp = Blueprint("debate_engine", __name__)

# ---------------------------------------------------------------------------
# 一、论点 / 论据库（24 张卡，覆盖五大领域与正反两方）
# 字段说明：
#   id          卡片唯一标识
#   domain      领域（technology / employment / ethics / education / safety）
#   stance      pro（利大于弊） / con（弊大于利）
#   claim_*     一句话论点
#   evidence_*  支撑该论点的证据 / 事实 / 推理
#   strength    先验强度 0~1（由课程资料与常识评估给出，可解释）
#   tags        关键词，用于相似度与覆盖度计算
#   vulnerability 被攻击的容易程度 0~1（越高越容易被驳倒）
#   attack_*    对手最常用的一击
#   defense_*   我方标准防守
# ---------------------------------------------------------------------------

DOMAINS = [
    {"key": "technology", "en": "Technology", "zh": "科技"},  # 科技
    {"key": "employment", "en": "Employment", "zh": "就业"},  # 就业
    {"key": "ethics", "en": "Ethics", "zh": "伦理"},  # 伦理
    {"key": "education", "en": "Education", "zh": "教育"},  # 教育
    {"key": "safety", "en": "Safety & governance", "zh": "安全与治理"},  # 安全
]  # 领域结束

DOMAIN_BY_KEY = {d["key"]: d for d in DOMAINS}  # 便于查询

ARGUMENTS = [  # 24 张论点卡
    # ---------------- 科技（4） ----------------
    {
        "id": "tech-pro-1", "domain": "technology", "stance": "pro",  # 标识
        "claim_en": "AI amplifies human capability instead of replacing it.",  # 论点
        "claim_zh": "AI 放大的是人的能力，而不是取代人。",  # 论点中文
        "evidence_en": "AlphaFold resolved protein structures that would have taken decades of manual work, and researchers now build on it rather than compete with it.",
        # 证据
        "evidence_zh": "AlphaFold 解出了原本需要数十年手工工作的蛋白质结构，研究者是在其之上继续工作，而不是与它竞争。",
        # 证据中文
        "strength": 0.86, "tags": ["technology", "research", "productivity", "科技", "科研", "效率"],  # 强度与标签
        "vulnerability": 0.35,  # 被攻击难度
        "attack_en": "Breakthroughs in narrow domains do not generalise to everyday work.",  # 对手一击
        "attack_zh": "窄领域的突破不能推广到日常工作。",  # 对手一击中文
        "defense_en": "The claim is about amplification, not general intelligence; even narrow gains compound across many domains.",
        # 防守
        "defense_zh": "我们的主张是“能力放大”而非“通用智能”；即便是窄领域收益，也会在多个领域累积。",  # 防守中文
    },
    {
        "id": "tech-pro-2", "domain": "technology", "stance": "pro",
        "claim_en": "AI compresses the cost of expertise, widening access.",
        "claim_zh": "AI 降低了专业知识的获取成本，扩大了可及性。",
        "evidence_en": "Translation, code explanation and drafting tools let small teams and students in under-resourced schools attempt work that previously required specialists.",
        "evidence_zh": "翻译、代码解释与写作工具，让资源不足的学校和小团队也能完成过去必须由专家完成的工作。",
        "strength": 0.78, "tags": ["access", "cost", "education", "可及性", "成本", "教育"],
        "vulnerability": 0.45,
        "attack_en": "Cheap output is not the same as expertise; access without judgement can mislead.",
        "attack_zh": "廉价的产出不等于专业能力；没有判断力的“可及”会误导人。",
        "defense_en": "Access is a precondition for learning judgement, not a substitute for it; the claim only asserts cost reduction.",
        "defense_zh": "可及性是学习判断力的前提，而不是替代品；我们的主张只强调成本下降。",
    },
    {
        "id": "tech-con-1", "domain": "technology", "stance": "con",
        "claim_en": "AI systems fail silently and at scale, which is worse than human error.",
        "claim_zh": "AI 会大规模地“安静地出错”，这比人类犯错更危险。",
        "evidence_en": "A single flawed model deployed to millions of users propagates the same mistake everywhere, while a human error usually stays local and is corrected socially.",
        "evidence_zh": "一个缺陷模型部署给数百万用户，会把同一个错误复制到所有地方；而人的错误通常局限于局部，并被社交纠错。",
        "strength": 0.8, "tags": ["risk", "reliability", "scale", "风险", "可靠性", "规模"],
        "vulnerability": 0.4,
        "attack_en": "Human systems also fail at scale: guidelines, textbooks and bureaucracies spread errors too.",
        "attack_zh": "人类系统同样会大规模出错：指南、教材和官僚体系也会传播错误。",
        "defense_en": "The difference is speed and opacity: model errors replicate in seconds and are hard to inspect, so the comparison strengthens our point.",
        "defense_zh": "区别在于速度与不透明：模型错误在几秒内复制且难以审查，这一比较反而强化了我方观点。",
    },
    {
        "id": "tech-con-2", "domain": "technology", "stance": "con",
        "claim_en": "Dependence on a few models concentrates power and fragility.",
        "claim_zh": "对少数模型的依赖集中了权力，也集中了脆弱性。",
        "evidence_en": "When most institutions use the same handful of providers, one outage, price change or policy shift affects everyone at once.",
        "evidence_zh": "当多数机构使用同几家供应商时，一次宕机、一次涨价或一次政策变化会同时影响所有人。",
        "strength": 0.75, "tags": ["monopoly", "infrastructure", "risk", "垄断", "基础设施", "风险"],
        "vulnerability": 0.45,
        "attack_en": "Regulation and open models can reduce concentration; this is a policy problem, not an inherent cost of AI.",
        "attack_zh": "监管与开源模型可以缓解集中；这是政策问题，不是 AI 的固有代价。",
        "defense_en": "The trend is measurable today and policy lags by years; a foreseeable risk still counts as a cost.",
        "defense_zh": "这一趋势当下就可测量，而政策往往滞后数年；可预见的风险仍然是代价。",
    },
    # ---------------- 就业（5） ----------------
    {
        "id": "emp-pro-1", "domain": "employment", "stance": "pro",
        "claim_en": "AI removes routine tasks and frees people for higher-value work.",
        "claim_zh": "AI 接手重复劳动，把人解放到更有价值的工作上。",
        "evidence_en": "Coding assistants handle boilerplate, analysts automate reporting, and nurses spend less time on documentation — the time saved goes to judgement and care.",
        "evidence_zh": "编程助手处理样板代码，分析师自动化报表，护士减少文书时间——省下的时间用于判断与照护。",
        "strength": 0.8, "tags": ["automation", "productivity", "jobs", "自动化", "生产率", "就业"],
        "vulnerability": 0.5,
        "attack_en": "The freed time often becomes more tasks, not better work; productivity gains may not reach workers.",
        "attack_zh": "省下的时间往往变成更多任务，而不是更好的工作；生产率收益未必落到劳动者身上。",
        "defense_en": "That is a distribution question answered by institutions; the technical capacity to free time is real and measurable.",
        "defense_zh": "这是由制度决定的分配问题；而“释放时间”的技术能力是真实且可测量的。",
    },
    {
        "id": "emp-pro-2", "domain": "employment", "stance": "pro",
        "claim_en": "AI creates new roles and lowers the barrier to entry.",
        "claim_zh": "AI 创造新岗位，并降低了入行门槛。",
        "evidence_en": "Prompt engineering, model evaluation, data curation and AI product operations were not job titles a decade ago; small teams can now ship products that needed large studios.",
        "evidence_zh": "提示工程、模型评测、数据治理、AI 产品运营十年前都不是岗位；小团队现在能做出过去需要大工作室才能做的产品。",
        "strength": 0.76, "tags": ["jobs", "skills", "startups", "岗位", "技能", "创业"],
        "vulnerability": 0.5,
        "attack_en": "New roles are fewer and more specialised than the jobs displaced.",
        "attack_zh": "新岗位的数量更少，且比被替代的岗位更专业化。",
        "defense_en": "The count is still growing and the barrier is lower than for the displaced specialised roles; the net effect is empirical, not settled.",
        "defense_zh": "新岗位仍在增长，且门槛低于被替代的专业岗位；净效应是经验问题，尚无定论。",
    },
    {
        "id": "emp-con-1", "domain": "employment", "stance": "con",
        "claim_en": "Entry-level jobs are disappearing, breaking the career ladder.",
        "claim_zh": "入门岗位正在消失，职业阶梯被打断。",
        "evidence_en": "Junior drafting, basic coding and first-draft writing are exactly the tasks models do best, so graduates lose the rung where they used to learn.",
        "evidence_zh": "初级制图、基础编码、初稿写作恰好是模型最擅长的任务，毕业生因此失去了过去用来学习的台阶。",
        "strength": 0.84, "tags": ["jobs", "graduates", "skills", "就业", "毕业生", "技能"],
        "vulnerability": 0.35,
        "attack_en": "Every technology shifted entry-level work; apprentices still learn by doing more advanced tasks.",
        "attack_zh": "每次技术变革都会改变入门工作；学徒仍然通过更高级的任务学习。",
        "defense_en": "The shift is faster than apprenticeship systems can adapt, and the missing rung is where judgement was formed.",
        "defense_zh": "这次变化快于学徒制的调整速度，而缺失的那一级台阶正是判断力形成的地方。",
    },
    {
        "id": "emp-con-2", "domain": "employment", "stance": "con",
        "claim_en": "AI widens wage inequality between those who can use it and those who cannot.",
        "claim_zh": "AI 拉大了“会用的人”和“不会用的人”之间的工资差距。",
        "evidence_en": "Productivity tools reward workers with complementary skills; without training budgets, the gap between AI-fluent and AI-excluded workers grows.",
        "evidence_zh": "生产力工具会奖励具备互补技能的劳动者；若没有培训预算，会用与不会用 AI 的劳动者差距会扩大。",
        "strength": 0.77, "tags": ["inequality", "wages", "training", "不平等", "工资", "培训"],
        "vulnerability": 0.4,
        "attack_en": "The same was said about computers and the internet, yet access eventually spread.",
        "attack_zh": "当年对电脑和互联网也这么说，但可及性最终普及了。",
        "defense_en": "“Eventually” can be a generation; the cost during the transition is real and falls on the least advantaged.",
        "defense_zh": "“最终”可能意味着一代人；转型期的代价是真实的，而且落在最弱势群体身上。",
    },
    {
        "id": "emp-con-3", "domain": "employment", "stance": "con",
        "claim_en": "Algorithmic management shifts risk onto workers.",
        "claim_zh": "算法化管理把风险转移给了劳动者。",
        "evidence_en": "Scheduling, scoring and productivity monitoring are often opaque, leaving workers unable to contest a decision that affects their income.",
        "evidence_zh": "排班、评分与绩效监控往往不透明，劳动者无法对影响收入的决定提出异议。",
        "strength": 0.79, "tags": ["management", "rights", "transparency", "管理", "权益", "透明"],
        "vulnerability": 0.35,
        "attack_en": "Human managers were also opaque and biased; algorithms can at least be audited.",
        "attack_zh": "人类管理者同样不透明且有偏见；算法至少可以被审计。",
        "defense_en": "Auditability is potential, not practice; without disclosure requirements, the power imbalance is worse.",
        "defense_zh": "可审计只是潜力而非现实；在没有披露要求时，权力失衡更严重。",
    },
    # ---------------- 伦理（5） ----------------
    {
        "id": "eth-pro-1", "domain": "ethics", "stance": "pro",
        "claim_en": "AI can make decisions more consistent and less arbitrary than humans.",
        "claim_zh": "相比人，AI 能让决策更一致、更少随意性。",
        "evidence_en": "A documented rule applied uniformly removes mood, fatigue and favouritism; in triage and grading trials, consistency improved even when accuracy was similar.",
        "evidence_zh": "统一执行的成文规则消除了情绪、疲劳与偏袒；在分诊与评分试验中，即使准确率相近，一致性也提高了。",
        "strength": 0.72, "tags": ["fairness", "consistency", "decisions", "公平", "一致性", "决策"],
        "vulnerability": 0.55,
        "attack_en": "Consistent bias is still bias, and uniformity can entrench an unjust rule.",
        "attack_zh": "一致的偏见仍然是偏见，统一执行会把不公正的规则固化。",
        "defense_en": "Consistency is a necessary condition for fairness, and explicit rules are easier to challenge than hidden human discretion.",
        "defense_zh": "一致性是公平的必要条件，而且明示规则比隐藏的人为裁量更容易被质疑。",
    },
    {
        "id": "eth-pro-2", "domain": "ethics", "stance": "pro",
        "claim_en": "AI makes expert knowledge auditable and shareable.",
        "claim_zh": "AI 让专业知识变得可审计、可共享。",
        "evidence_en": "Model documentation, logs and evaluation sets create a record that human experts rarely leave behind, enabling review after the fact.",
        "evidence_zh": "模型文档、日志与评测集留下了人类专家很少留下的记录，使事后复核成为可能。",
        "strength": 0.74, "tags": ["transparency", "audit", "knowledge", "透明", "审计", "知识"],
        "vulnerability": 0.4,
        "attack_en": "Most deployed systems are black boxes; documentation is aspirational.",
        "attack_zh": "多数已部署系统是黑箱，文档只是理想。",
        "defense_en": "The claim is a capability, and regulators can require the documentation that makes it real.",
        "defense_zh": "我们主张的是一种能力，监管可以强制要求文档，使其成为现实。",
    },
    {
        "id": "eth-con-1", "domain": "ethics", "stance": "con",
        "claim_en": "Training on human data reproduces and scales historical bias.",
        "claim_zh": "用人类数据训练，会复制并放大历史偏见。",
        "evidence_en": "If past hiring, lending or policing data encodes discrimination, a model learns it precisely and applies it at machine speed.",
        "evidence_zh": "如果过去的招聘、信贷或执法数据带有歧视，模型会精确学到它，并以机器速度应用。",
        "strength": 0.88, "tags": ["bias", "data", "discrimination", "偏见", "数据", "歧视"],
        "vulnerability": 0.3,
        "attack_en": "Bias can be measured and mitigated with balanced data and audits.",
        "attack_zh": "偏见可以被测量，并用平衡数据与审计来缓解。",
        "defense_en": "Mitigation is incomplete and contested; the burden of proof should sit with the deployer, not the affected person.",
        "defense_zh": "缓解手段并不完备且有争议；举证责任应在部署方，而不是受影响的人。",
    },
    {
        "id": "eth-con-2", "domain": "ethics", "stance": "con",
        "claim_en": "AI normalises surveillance and erodes consent.",
        "claim_zh": "AI 让监控常态化，并侵蚀知情同意。",
        "evidence_en": "Classroom attention detection, employee keystroke logging and public facial matching expand quietly because the data already exists.",
        "evidence_zh": "课堂注意力检测、员工键盘记录、公共人脸比对，因为数据已经存在，所以悄无声息地扩张。",
        "strength": 0.82, "tags": ["privacy", "surveillance", "consent", "隐私", "监控", "同意"],
        "vulnerability": 0.35,
        "attack_en": "Surveillance is a governance choice, not a property of the technology.",
        "attack_zh": "监控是治理选择，不是技术本身的属性。",
        "defense_en": "The economics of data collection push toward surveillance by default; opt-in consent is the exception, not the rule.",
        "defense_zh": "数据收集的经济激励默认推动监控；主动同意才是例外而非常态。",
    },
    {
        "id": "eth-con-3", "domain": "ethics", "stance": "con",
        "claim_en": "Accountability becomes impossible when responsibility is distributed.",
        "claim_zh": "当责任被分散时，问责变得不可能。",
        "evidence_en": "A harmful output may involve a data provider, a model vendor, a fine-tuning team and an operator — each can point to the next.",
        "evidence_zh": "一次有害输出可能涉及数据提供方、模型厂商、微调团队与使用者——每一方都能把责任推给下一方。",
        "strength": 0.81, "tags": ["accountability", "liability", "governance", "问责", "责任", "治理"],
        "vulnerability": 0.3,
        "attack_en": "Supply chains in medicine and aviation also distribute responsibility, yet liability rules work.",
        "attack_zh": "医疗与航空的供应链同样分散责任，但责任规则依然有效。",
        "defense_en": "Those industries took decades and disasters to build the rules; we are deploying first and regulating later.",
        "defense_zh": "这些行业花了数十年、经历多起事故才建立规则；而我们是先部署、后监管。",
    },
    # ---------------- 教育（5） ----------------
    {
        "id": "edu-pro-1", "domain": "education", "stance": "pro",
        "claim_en": "AI tutors give every student a patient, always-available explainer.",
        "claim_zh": "AI 助教给每个学生一个耐心、随时可用的讲解者。",
        "evidence_en": "Students who hesitate to ask in class can ask again and again at midnight; personalised hints meet them where they are.",
        "evidence_zh": "课堂上不敢提问的学生，可以在深夜反复追问；个性化提示能贴着他们的水平讲解。",
        "strength": 0.85, "tags": ["tutoring", "personalisation", "education", "辅导", "个性化", "教育"],
        "vulnerability": 0.4,
        "attack_en": "A patient explainer can also be confidently wrong, and students cannot tell the difference.",
        "attack_zh": "耐心的讲解者也可能自信地讲错，而学生分辨不出来。",
        "defense_en": "Pair the tutor with citation requirements and teacher review; the pedagogical value of unlimited practice remains.",
        "defense_zh": "为助教加上引用要求与教师复核即可；无限次练习的教学价值依然存在。",
    },
    {
        "id": "edu-pro-2", "domain": "education", "stance": "pro",
        "claim_en": "AI frees teachers from grading drudgery for real mentoring.",
        "claim_zh": "AI 把教师从批改琐事中解放出来，用于真正的指导。",
        "evidence_en": "Drafting feedback for 120 lab reports can take two evenings; an assistant produces a first draft that the teacher edits in one hour.",
        "evidence_zh": "为 120 份实验报告写评语可能要两个晚上；助手生成初稿后，教师一小时就能改完。",
        "strength": 0.83, "tags": ["teachers", "grading", "time", "教师", "批改", "时间"],
        "vulnerability": 0.4,
        "attack_en": "Saving time on feedback may reduce its quality and the teacher's understanding of the class.",
        "attack_zh": "节省反馈时间可能降低反馈质量，也削弱教师对班级的把握。",
        "defense_en": "The teacher still edits and signs off; the claim is about removing repetition, not removing judgement.",
        "defense_zh": "教师仍然要修改并署名；我们主张的是去掉重复劳动，而不是去掉判断。",
    },
    {
        "id": "edu-pro-3", "domain": "education", "stance": "pro",
        "claim_en": "Teaching with AI builds the literacy employers now demand.",
        "claim_zh": "在教学中使用 AI，正好培养雇主现在需要的能力。",
        "evidence_en": "Graduate hiring assumes candidates can use models and verify their output; practising under supervision is safer than learning alone after graduation.",
        "evidence_zh": "校招默认候选人会用模型并验证输出；在监督下练习，比毕业后独自摸索更安全。",
        "strength": 0.79, "tags": ["skills", "employability", "curriculum", "技能", "就业力", "课程"],
        "vulnerability": 0.45,
        "attack_en": "Employers want judgement, and school is where judgement is supposed to be built without shortcuts.",
        "attack_zh": "雇主想要的是判断力，而学校本应是在没有捷径的情况下培养判断力的地方。",
        "defense_en": "Judgement is built by comparing outputs and defending choices, which supervised AI use makes visible and teachable.",
        "defense_zh": "判断力来自比较输出与为选择辩护，而有监督的 AI 使用让这一过程可见、可教。",
    },
    {
        "id": "edu-con-1", "domain": "education", "stance": "con",
        "claim_en": "AI lets students skip the productive struggle that produces learning.",
        "claim_zh": "AI 让学生跳过“有益的挣扎”，而学习恰恰发生在挣扎里。",
        "evidence_en": "Fluency comes from retrieval, error and revision; copying a correct answer removes all three and leaves a feeling of understanding without the substance.",
        "evidence_zh": "熟练来自提取、犯错与修改；直接复制正确答案把这三者都去掉了，只留下“懂了”的错觉。",
        "strength": 0.86, "tags": ["learning", "dependence", "students", "学习", "依赖", "学生"],
        "vulnerability": 0.35,
        "attack_en": "Calculators also removed manual arithmetic, yet mathematical reasoning improved.",
        "attack_zh": "计算器也取代了手算，但数学推理能力反而提升了。",
        "defense_en": "Calculators automate one operation; models can produce the entire reasoning chain, leaving nothing to practise.",
        "defense_zh": "计算器只自动化一步运算；模型可以产出整条推理链，学生没有可练习的部分。",
    },
    {
        "id": "edu-con-2", "domain": "education", "stance": "con",
        "claim_en": "Assessment loses validity when authorship cannot be verified.",
        "claim_zh": "当作者身份无法核实时，考核就失去了效度。",
        "evidence_en": "If a submitted essay cannot be attributed to the student, the grade measures the tool rather than the learner, and credentials lose meaning.",
        "evidence_zh": "如果提交的论文无法归因于学生本人，成绩衡量的是工具而非学习者，学历的信誉也会受损。",
        "strength": 0.85, "tags": ["assessment", "integrity", "credentials", "考核", "诚信", "学历"],
        "vulnerability": 0.3,
        "attack_en": "Oral defence and process portfolios can verify authorship without banning tools.",
        "attack_zh": "口头答辩与过程档案可以在不禁用工具的前提下核实作者身份。",
        "defense_en": "Those methods work but cost time and scale poorly; until they are universal, the validity gap is real.",
        "defense_zh": "这些方法有效，但成本高、难以规模化；在普及之前，效度缺口是真实存在的。",
    },
    # ---------------- 安全与治理（5） ----------------
    {
        "id": "saf-pro-1", "domain": "safety", "stance": "pro",
        "claim_en": "AI detects patterns and anomalies faster than human review.",
        "claim_zh": "AI 比人工审查更快发现模式与异常。",
        "evidence_en": "Fraud detection, medical imaging and network intrusion monitoring all benefit from models that scan millions of events in seconds and flag the unusual.",
        "evidence_zh": "欺诈检测、医学影像与网络入侵监测，都受益于能在数秒内扫描百万事件并标出异常的模型。",
        "strength": 0.87, "tags": ["detection", "security", "healthcare", "检测", "安全", "医疗"],
        "vulnerability": 0.35,
        "attack_en": "Flags are not decisions; false positives create alert fatigue and real harm.",
        "attack_zh": "标记不等于决策；误报会造成告警疲劳与真实伤害。",
        "defense_en": "The claim is detection, with humans deciding; recall gains still save lives even with false positives.",
        "defense_zh": "我们主张的是检测，由人来做决定；即使存在误报，召回率的提升仍能挽救生命。",
    },
    {
        "id": "saf-pro-2", "domain": "safety", "stance": "pro",
        "claim_en": "AI can enforce safety rules without fatigue or favouritism.",
        "claim_zh": "AI 能在不疲劳、不偏袒的情况下执行安全规则。",
        "evidence_en": "Fatigue is a documented cause of workplace and driving accidents; a monitor that never looks away addresses a real human limit.",
        "evidence_zh": "疲劳是工地与驾驶事故的已知原因；一个永不移开视线的监控，正好补上人类的真实局限。",
        "strength": 0.75, "tags": ["safety", "monitoring", "reliability", "安全", "监控", "可靠性"],
        "vulnerability": 0.5,
        "attack_en": "Constant monitoring creates pressure and pushes risky behaviour out of sight.",
        "attack_zh": "持续监控会制造压力，并把危险行为赶到看不见的地方。",
        "defense_en": "Design matters: aggregate indicators and worker participation avoid the panopticon failure mode.",
        "defense_zh": "设计很关键：使用聚合指标并让劳动者参与，可以避免“全景监狱”式的失败。",
    },
    {
        "id": "saf-con-1", "domain": "safety", "stance": "con",
        "claim_en": "AI systems can be attacked and fooled in ways humans cannot.",
        "claim_zh": "AI 系统会以人类不会的方式被攻击与欺骗。",
        "evidence_en": "Small adversarial perturbations, prompt injection and data poisoning let an attacker steer a model while the interface looks normal.",
        "evidence_zh": "微小的对抗扰动、提示注入与数据投毒，能让攻击者在界面看似正常时操控模型。",
        "strength": 0.83, "tags": ["security", "adversarial", "risk", "安全", "对抗", "风险"],
        "vulnerability": 0.3,
        "attack_en": "Human perception is also fooled by optical illusions and social engineering.",
        "attack_zh": "人类感知也会被视错觉与社会工程欺骗。",
        "defense_en": "Model attacks can be automated and replicated at scale, whereas human deception requires per-target effort.",
        "defense_zh": "对模型的攻击可以自动化、规模化复制，而欺骗人类需要对每个目标单独投入。",
    },
    {
        "id": "saf-con-2", "domain": "safety", "stance": "con",
        "claim_en": "High-stakes decisions need contestability that models do not provide.",
        "claim_zh": "高风险决策需要可申辩性，而模型提供不了。",
        "evidence_en": "A person denied a loan, a job or a diagnosis needs a reason and a route to appeal; a probability score is not a reason.",
        "evidence_zh": "被拒贷、被拒聘或被误诊的人需要一个理由和申诉渠道；一个概率分数不是理由。",
        "strength": 0.84, "tags": ["rights", "appeal", "transparency", "权利", "申诉", "透明"],
        "vulnerability": 0.3,
        "attack_en": "Explainability research is advancing and regulators can mandate reasons.",
        "attack_zh": "可解释性研究在进步，监管也可以强制要求给出理由。",
        "defense_en": "Post-hoc explanations are approximations, not the actual cause; contestability requires the real decision path.",
        "defense_zh": "事后解释只是近似，而不是真实原因；可申辩性需要真实的决策路径。",
    },
    {
        "id": "saf-con-3", "domain": "safety", "stance": "con",
        "claim_en": "Autonomous systems create accountability gaps in accidents.",
        "claim_zh": "自主系统在事故中制造问责真空。",
        "evidence_en": "When a vehicle or medical device acts autonomously, courts struggle to assign fault among vendor, operator and user.",
        "evidence_zh": "当车辆或医疗设备自主行动时，法院很难在厂商、操作者与用户之间划分责任。",
        "strength": 0.8, "tags": ["liability", "autonomy", "law", "责任", "自主", "法律"],
        "vulnerability": 0.4,
        "attack_en": "Strict liability regimes can assign fault to the manufacturer regardless of autonomy.",
        "attack_zh": "严格责任制度可以把责任直接归于制造商，与自主性无关。",
        "defense_en": "Rules are still being written and lag deployment; uncertainty itself chills compensation.",
        "defense_zh": "规则仍在制定且落后于部署；这种不确定性本身就会阻碍赔偿。",
    },
]  # 论点卡结束

ARGUMENT_BY_ID = {a["id"]: a for a in ARGUMENTS}  # 便于查卡

# 默认辩题：与课程要求一致
DEFAULT_TOPIC_EN = "AI does more good than harm"  # 英文辩题
DEFAULT_TOPIC_ZH = "人工智能利大于弊还是弊大于利"  # 中文辩题


# ---------------------------------------------------------------------------
# 二、论证检索：相关度 + 强度 → 排序，并保证领域多样性
# ---------------------------------------------------------------------------

def _card_text(card, lang="en"):  # 取卡片用于相似度计算的文本
    """把论点、证据、标签拼成一段文本，便于 TF-IDF 处理。"""
    if lang == "zh":  # 中文
        return " ".join([card["claim_zh"], card["evidence_zh"]] + card["tags"])  # 拼接
    return " ".join([card["claim_en"], card["evidence_en"]] + card["tags"])  # 英文


def relevance(topic, text, lang="en"):  # 计算卡片与辩题的相关度
    """用两篇文档的 TF-IDF 余弦相似度；额外给一个 0.15 的基础分，避免完全不重合时全为 0。"""
    model = tfidf_fit([topic or "", text or ""])  # 两篇文档训练 TF-IDF
    sim = cosine(model["vectors"][0], model["vectors"][1])  # 余弦相似度
    return round(0.15 + 0.85 * max(0.0, sim), 4)  # 映射到 [0.15,1]


def rank_arguments(topic, stance, lang="en"):  # 排序候选论点
    """综合分 = 0.55 × 先验强度 + 0.45 × 与辩题相关度。

    相关度做了“组内归一化”：先算每条卡片与辩题的余弦相似度，再除以本组最大值，
    映射到 0.40~0.95。这样界面上显示的“切题度”才有可比性，而不是一堆接近 0 的绝对值。
    """
    pool = [a for a in ARGUMENTS if a["stance"] == stance]  # 只取同一立场
    raw = [(card, relevance(topic, _card_text(card, lang), lang)) for card in pool]  # 原始相似度
    sims = [item[1] for item in raw]  # 取出相似度列表
    top = max(sims) if sims else 0.0  # 组内最大值
    ranked = []  # 结果
    for card, sim in raw:  # 遍历
        rel = round(0.40 + 0.55 * (sim / top), 4) if top > 0 else 0.40  # 归一化到 [0.40,0.95]
        score = 0.55 * card["strength"] + 0.45 * rel  # 加权分
        ranked.append({"card": card, "relevance": rel, "score": round(score, 4)})  # 记录
    ranked.sort(key=lambda x: x["score"], reverse=True)  # 降序
    return ranked  # 返回


def select_reasons(topic, stance, lang="en", count=3):  # 选出立论的三条理由
    """贪心选择：每次取分最高、且尽量不与已选理由同领域的一张卡。"""
    ranked = rank_arguments(topic, stance, lang)  # 全部候选
    picked, used_domains = [], set()  # 已选与已用领域
    while len(picked) < count and ranked:  # 直到选够
        best_index, best_value = 0, -1.0  # 当前最优
        for i, item in enumerate(ranked):  # 遍历候选
            bonus = 0.12 if item["card"]["domain"] not in used_domains else 0.0  # 领域多样性奖励
            value = item["score"] + bonus  # 调整后的分
            if value > best_value:  # 更优
                best_index, best_value = i, value  # 记录
        chosen = ranked.pop(best_index)  # 取出该卡
        picked.append(chosen)  # 加入
        used_domains.add(chosen["card"]["domain"])  # 记录领域
    return picked  # 返回


def build_case(topic_en, topic_zh, stance, lang="en"):  # 构建立论
    """返回主张、三条理由（含证据与反驳预案）、论证图与评分。"""
    picked = select_reasons(topic_en or DEFAULT_TOPIC_EN, stance, lang, 3)  # 三条理由
    if not picked:  # 极端情况兜底
        picked = [{"card": ARGUMENTS[0], "relevance": 0.5, "score": 0.5}]  # 用第一张卡
    claim_en = ("AI does more good than harm, and the benefits outweigh the risks." if stance == "pro"
                else "AI does more harm than good, and the risks outweigh the benefits.")  # 英文主张
    claim_zh = ("人工智能利大于弊：收益大于风险。" if stance == "pro"
                else "人工智能弊大于利：风险大于收益。")  # 中文主张
    nodes = [{"id": "claim", "kind": "claim", "label_en": claim_en, "label_zh": claim_zh,
              "strength": 1.0, "level": 0, "domain": "core"}]  # 根节点
    edges = []  # 边
    reasons = []  # 理由列表
    for index, item in enumerate(picked):  # 逐条理由
        card = item["card"]  # 卡片
        rid = "reason%d" % (index + 1)  # 理由 id
        eid = "ev%d" % (index + 1)  # 证据 id
        bid = "rebut%d" % (index + 1)  # 反驳预案 id
        nodes.append({"id": rid, "kind": "reason", "label_en": card["claim_en"], "label_zh": card["claim_zh"],
                      "strength": card["strength"], "level": 1, "domain": card["domain"]})  # 理由节点
        nodes.append({"id": eid, "kind": "evidence", "label_en": card["evidence_en"], "label_zh": card["evidence_zh"],
                      "strength": round(card["strength"] * 0.95, 3), "level": 2, "domain": card["domain"]})  # 证据节点
        nodes.append({"id": bid, "kind": "rebuttal", "label_en": card["defense_en"], "label_zh": card["defense_zh"],
                      "strength": round(0.5 + card["strength"] * 0.4, 3), "level": 2, "domain": card["domain"]})  # 反驳预案
        edges.append({"source": rid, "target": "claim", "kind": "support", "weight": round(item["score"], 3)})  # 理由支撑主张
        edges.append({"source": eid, "target": rid, "kind": "evidence", "weight": round(card["strength"], 3)})  # 证据支撑理由
        edges.append({"source": bid, "target": rid, "kind": "defense", "weight": 0.6})  # 反驳预案保护理由
        reasons.append({  # 组装给前端的理由
            "id": rid, "domain": card["domain"],  # 标识与领域
            "domain_en": DOMAIN_BY_KEY[card["domain"]]["en"],  # 领域英文名
            "domain_zh": DOMAIN_BY_KEY[card["domain"]]["zh"],  # 领域中文名
            "claim_en": card["claim_en"], "claim_zh": card["claim_zh"],  # 论点
            "evidence_en": card["evidence_en"], "evidence_zh": card["evidence_zh"],  # 证据
            "rebuttal_en": card["defense_en"], "rebuttal_zh": card["defense_zh"],  # 反驳预案
            "strength": card["strength"], "relevance": item["relevance"],  # 强度与相关度
            "vulnerability": card["vulnerability"],  # 易受攻击程度
            "attack_en": card["attack_en"], "attack_zh": card["attack_zh"],  # 对手常用一击
        })
    score = score_case(reasons)  # 评分
    outline = build_outline(claim_en, claim_zh, reasons, stance)  # 四层提纲
    return {  # 返回
        "topic_en": topic_en or DEFAULT_TOPIC_EN,  # 辩题
        "topic_zh": topic_zh or DEFAULT_TOPIC_ZH,  # 辩题中文
        "stance": stance,  # 立场
        "claim_en": claim_en, "claim_zh": claim_zh,  # 主张
        "reasons": reasons,  # 理由
        "graph": {"nodes": nodes, "edges": edges},  # 论证图
        "score": score,  # 评分
        "outline": outline,  # 提纲
    }


def score_case(reasons):  # 论证强度评分
    """五个维度加权成 0~100，并给出可解释的说明。"""
    if not reasons:  # 无理由
        return {"overall": 0, "logic": 0, "evidence": 0, "coverage": 0, "rebuttal": 0,
                "fallacy_risk": 0, "explain_en": "No argument selected.", "explain_zh": "没有选中任何论点。"}
    evidence = sum(r["strength"] for r in reasons) / float(len(reasons))  # 证据强度均值
    relevance_mean = sum(r["relevance"] for r in reasons) / float(len(reasons))  # 相关度均值
    coverage = len(set(r["domain"] for r in reasons)) / float(len(DOMAINS))  # 领域覆盖
    rebuttal = 1.0 if all(r.get("rebuttal_en") for r in reasons) else 0.5  # 反驳预案完备度
    logic = min(1.0, 0.55 + 0.1 * len(reasons) + 0.25 * relevance_mean)  # 逻辑：理由数量 + 切题程度
    fallacy_risk = round(max(0.05, 0.4 - 0.2 * coverage), 3)  # 谬误风险：覆盖越高越低
    overall = 100.0 * (
            0.28 * logic + 0.3 * evidence + 0.2 * coverage + 0.17 * rebuttal + 0.05 * (1 - fallacy_risk))  # 加权
    explain_en = ("Logic %.0f/100 comes from %d reasons with %.0f%% topic relevance; evidence strength averages %.0f; "
                  "%.0f%% of the five domains are covered." % (logic * 100, len(reasons), relevance_mean * 100,
                                                               evidence * 100, coverage * 100))  # 英文说明
    explain_zh = ("逻辑分 %.0f 来自 %d 条理由、辩题相关度 %.0f%%；证据强度均值 %.0f；"
                  "覆盖了五大领域中的 %.0f%%。" % (logic * 100, len(reasons), relevance_mean * 100,
                                                  evidence * 100, coverage * 100))  # 中文说明
    return {  # 返回
        "overall": int(round(overall)),  # 总分
        "logic": int(round(logic * 100)),  # 逻辑
        "evidence": int(round(evidence * 100)),  # 证据
        "coverage": int(round(coverage * 100)),  # 覆盖
        "rebuttal": int(round(rebuttal * 100)),  # 反驳
        "fallacy_risk": int(round(fallacy_risk * 100)),  # 谬误风险
        "explain_en": explain_en, "explain_zh": explain_zh,  # 说明
    }


def build_outline(claim_en, claim_zh, reasons, stance):  # 生成四层立论提纲
    """主张 → 理由 → 证据 → 反驳预案，方便背稿。"""
    bullets_en, bullets_zh = [], []  # 两个语言的要点
    bullets_en.append("Claim: " + claim_en)  # 主张
    bullets_zh.append("主张：" + claim_zh)  # 主张中文
    for index, r in enumerate(reasons):  # 每条理由
        bullets_en.append("Reason %d: %s" % (index + 1, r["claim_en"]))  # 理由
        bullets_en.append("Evidence: " + r["evidence_en"][:180])  # 证据
        bullets_en.append("If attacked (%s): %s" % (r["domain_en"], r["rebuttal_en"][:140]))  # 反驳
        bullets_zh.append("理由 %d：%s" % (index + 1, r["claim_zh"]))  # 理由中文
        bullets_zh.append("证据：" + r["evidence_zh"][:120])  # 证据中文
        bullets_zh.append("若被攻击（%s）：%s" % (r["domain_zh"], r["rebuttal_zh"][:100]))  # 反驳中文
    bullets_en.append("Closing: restate the weighing standard — which side's risks are recoverable?")  # 结语
    bullets_zh.append("结语：重申比较标准——哪一方的风险是可逆的？")  # 结语中文
    return {"en": bullets_en, "zh": bullets_zh}  # 返回


# ---------------------------------------------------------------------------
# 三、对手攻击：在论证图上做 minimax + Alpha-Beta 剪枝
# ---------------------------------------------------------------------------

def attack_options(case):  # 枚举对手的攻击
    """每条理由都可以被“质疑证据 / 指出反例”式攻击；伤害由强度与脆弱度决定。"""
    options = []  # 结果
    for reason in case["reasons"]:  # 遍历理由
        severity = round(0.55 * (1.0 - reason["strength"]) + 0.55 * reason["vulnerability"] + 0.08, 3)  # 伤害
        options.append({  # 组装
            "target": reason["id"],  # 目标理由
            "kind": "attack",  # 类型
            "severity": min(0.9, severity),  # 上限 0.9
            "text_en": reason["attack_en"], "text_zh": reason["attack_zh"],  # 攻击话术
            "claim_en": reason["claim_en"], "claim_zh": reason["claim_zh"],  # 被打的理由
        })
    return options  # 返回


def defense_options(case, attacked):  # 枚举我方防守
    """每条被攻击的理由可以防守一次，恢复量由理由强度决定。"""
    options = []  # 结果
    for rid in attacked:  # 遍历被攻击的理由
        reason = next((r for r in case["reasons"] if r["id"] == rid), None)  # 找理由
        if not reason:  # 找不到
            continue  # 跳过
        options.append({  # 组装
            "target": rid, "kind": "defense",  # 目标与类型
            "restore": round(0.35 + 0.45 * reason["strength"], 3),  # 恢复量
            "text_en": reason["rebuttal_en"], "text_zh": reason["rebuttal_zh"],  # 防守话术
        })
    return options  # 返回


def _state_value(case, attacked, defended):  # 局面估值
    """基础分减去未被防守的攻击伤害，再加上防守带来的恢复。"""
    base = 100.0  # 满分起点
    damage = 0.0  # 累计伤害
    for option in attacked:  # 遍历攻击
        if option["target"] in defended:  # 已防守
            damage += option["severity"] * 35.0 * 0.45  # 只承受 45% 伤害
        else:  # 未防守
            damage += option["severity"] * 35.0  # 全额伤害
    return base - damage  # 返回局面分


def _copy_state(attacked, defended):  # 复制状态
    """列表深拷贝，避免搜索过程互相污染。"""
    return [dict(x) for x in attacked], set(defended)  # 返回新对象


def alpha_beta(case, attacked, defended, depth, alpha, beta, maximizing):  # Alpha-Beta 搜索
    """返回 (局面分, 路径)。minimizing 层是对手攻击，maximizing 层是我方防守。

    这与 core.ai_logic.minimax 的递归结构完全一致，区别只是额外记录了整条路径，
    这样前端才能展示“对手会怎么连招、我们怎么接”。
    """
    if depth <= 0:  # 到达叶子
        return _state_value(case, attacked, defended), []  # 返回静态估值
    if maximizing:  # 我方：选择让分数最高的防守
        options = [o for o in defense_options(case, [a["target"] for a in attacked]) if
                   o["target"] not in defended]  # 可防守项
        if not options:  # 无防守可做
            return _state_value(case, attacked, defended), []  # 直接估值
        best_value, best_path = -1e9, []  # 初始
        for option in options:  # 遍历
            new_attacked, new_defended = _copy_state(attacked, defended)  # 复制
            new_defended.add(option["target"])  # 标记已防守
            value, path = alpha_beta(case, new_attacked, new_defended, depth - 1, alpha, beta, False)  # 递归
            if value > best_value:  # 更优
                best_value, best_path = value, [option] + path  # 记录
            alpha = max(alpha, best_value)  # 更新 α
            if alpha >= beta:  # 剪枝
                break  # 结束
        return best_value, best_path  # 返回
    options = [o for o in attack_options(case) if o["target"] not in [a["target"] for a in attacked]]  # 可攻击项
    if not options:  # 无攻击可做
        return _state_value(case, attacked, defended), []  # 直接估值
    best_value, best_path = 1e9, []  # 初始
    for option in options:  # 遍历
        new_attacked, new_defended = _copy_state(attacked, defended)  # 复制
        new_attacked.append(option)  # 施加攻击
        value, path = alpha_beta(case, new_attacked, new_defended, depth - 1, alpha, beta, True)  # 递归
        if value < best_value:  # 更差（对对手更有利）
            best_value, best_path = value, [option] + path  # 记录
        beta = min(beta, best_value)  # 更新 β
        if alpha >= beta:  # 剪枝
            break  # 结束
    return best_value, best_path  # 返回


def simulate_attacks(case, lang="en"):  # 生成三条攻击 + 防守建议
    """在博弈树上走一遍主变例，取前三个攻击节点作为“对手三连击”。"""
    value, path = alpha_beta(case, [], set(), depth=6, alpha=-1e9, beta=1e9, maximizing=False)  # 从对手回合开始（3 次攻击 + 3 次防守）
    attacks, defenses = [], []  # 结果
    for step in path:  # 拆分路径
        if step["kind"] == "attack":  # 攻击
            attacks.append(step)  # 收集
        else:  # 防守
            defenses.append(step)  # 收集
    if not attacks:  # 搜索没给出攻击
        attacks = attack_options(case)[:3]  # 用启发式兜底
    rows = []  # 返回给前端的三条
    for i, attack in enumerate(attacks[:3]):  # 逐条
        defense = defenses[i] if i < len(defenses) else None  # 对应防守
        reason = next((r for r in case["reasons"] if r["id"] == attack["target"]), None)  # 目标理由
        rows.append({  # 组装
            "index": i + 1,  # 序号
            "target": attack["target"],  # 目标
            "target_claim_en": reason["claim_en"] if reason else "",  # 目标论点英文
            "target_claim_zh": reason["claim_zh"] if reason else "",  # 目标论点中文
            "attack_en": attack["text_en"], "attack_zh": attack["text_zh"],  # 攻击话术
            "severity": attack["severity"],  # 伤害
            "defense_en": defense["text_en"] if defense else (reason["rebuttal_en"] if reason else ""),  # 防守
            "defense_zh": defense["text_zh"] if defense else (reason["rebuttal_zh"] if reason else ""),  # 防守中文
            "restore": defense["restore"] if defense else 0.0,  # 恢复量
        })
    return {  # 返回
        "attacks": rows,  # 三条攻击
        "value_before": 100,  # 攻击前估值
        "value_after": int(round(value)),  # 博弈后的估值
        "depth": 4,  # 搜索深度
        "nodes_explored": count_nodes(case),  # 论证图节点数
        "engine_en": "minimax with alpha-beta pruning over the argument graph: the opponent minimises our case value, we maximise it with defences.",
        # 英文说明
        "engine_zh": "在论证图上做 minimax + Alpha-Beta 剪枝：对手最小化我方论证价值，我方用防守最大化。",  # 中文说明
        "summary_en": "Worst-case case value after three exchanges: %d/100." % int(round(value)),  # 英文摘要
        "summary_zh": "三个回合后最坏情况下的论证价值：%d/100。" % int(round(value)),  # 中文摘要
    }


def count_nodes(case):  # 统计论证图节点数
    return len(case["graph"]["nodes"])  # 节点列表长度


# ---------------------------------------------------------------------------
# 四、谬误检测（规则 + 正则）
# ---------------------------------------------------------------------------

FALLACY_RULES = [  # 谬误规则表
    {
        "key": "slippery_slope", "en": "Slippery slope", "zh": "滑坡谬误",  # 名称
        "pattern": r"(如果.{0,20}(就|将|会).{0,30}(最终|迟早|彻底|全完)|once .{0,20}(will|would) .{0,30}(eventually|sooner or later|collapse)|if we allow .{0,40}(then|it will eventually))",
        # 正则
        "explain_en": "The argument jumps from one step to an extreme outcome without showing the chain.",  # 解释
        "explain_zh": "从一步直接跳到极端后果，却没有证明中间的传导链条。",  # 解释中文
    },
    {
        "key": "ad_hominem", "en": "Ad hominem", "zh": "人身攻击",  # 名称
        "pattern": r"(你(根本)?(不懂|就是|这种人|太|脑子)|stupid|idiot|you (are|'re) (too|so|just) |shut up|傻|白痴|蠢)",
        # 正则
        "explain_en": "It attacks the person making the claim rather than the claim itself.",  # 解释
        "explain_zh": "攻击的是提出观点的人，而不是观点本身。",  # 解释中文
    },
    {
        "key": "hasty_generalization", "en": "Hasty generalisation", "zh": "以偏概全",  # 名称
        "pattern": r"(所有(人|学生|老师|学校)|每个人|无一例外|从来都|always|everyone|all (students|teachers|people)|never )",
        # 正则
        "explain_en": "A broad conclusion is drawn from too few cases; look for the sample size.",  # 解释
        "explain_zh": "用过少的案例得出普遍结论，需要追问样本量。",  # 解释中文
    },
    {
        "key": "appeal_to_authority", "en": "Appeal to authority", "zh": "诉诸权威",  # 名称
        "pattern": r"(专家(说|表示|认为)|权威(说|认为)|诺贝尔|大佬(说|认为)|experts? (say|agree)|authorities (say|agree)|nobel)",
        # 正则
        "explain_en": "Authority is evidence of attention, not of truth; ask what the evidence actually is.",  # 解释
        "explain_zh": "权威只能说明值得关注，不能证明为真；应追问证据本身。",  # 解释中文
    },
    {
        "key": "false_dilemma", "en": "False dilemma", "zh": "虚假两难",  # 名称
        "pattern": r"(不是.{0,15}就是|要么.{0,15}要么|二选一|either .{0,30} or .{0,30}|only two (choices|options)|no middle ground)",
        # 正则
        "explain_en": "Only two options are presented when more exist.",  # 解释
        "explain_zh": "只给出两个选项，而现实中存在更多可能。",  # 解释中文
    },
    {
        "key": "circular", "en": "Circular reasoning", "zh": "循环论证",  # 名称
        "pattern": r"(因为.{0,10}所以.{0,10}因为|it is true because it is true|obviously .{0,10}because .{0,10}obvious)",
        # 正则
        "explain_en": "The premise restates the conclusion instead of supporting it.",  # 解释
        "explain_zh": "前提只是重复结论，没有提供独立支撑。",  # 解释中文
    },
    {
        "key": "whataboutism", "en": "Whataboutism", "zh": "转移话题",  # 名称
        "pattern": r"(那.{0,10}呢|你怎么不说|why don't you talk about|what about .{0,30}\?)",  # 正则
        "explain_en": "It deflects to another issue instead of answering the objection.",  # 解释
        "explain_zh": "用另一个问题转移视线，而没有回应原本的质疑。",  # 解释中文
    },
    {
        "key": "straw_man", "en": "Straw man", "zh": "稻草人谬误",  # 名称
        "pattern": r"(你的意思(是|就是)|所以你认为.{0,20}(应该|必须)|so you (think|are saying) .{0,40}(should|must))",
        # 正则
        "explain_en": "It restates the opponent's position in a weaker form, then refutes that.",  # 解释
        "explain_zh": "把对方观点改写成更弱的版本再反驳。",  # 解释中文
    },
]  # 规则表结束


def detect_fallacies(text):  # 谬误检测
    """返回命中的谬误列表（含片段与双语解释）。"""
    text = text or ""  # 容错
    hits = []  # 结果
    for rule in FALLACY_RULES:  # 遍历规则
        match = re.search(rule["pattern"], text, re.I)  # 正则匹配
        if match:  # 命中
            hits.append({  # 记录
                "key": rule["key"],  # 标识
                "en": rule["en"], "zh": rule["zh"],  # 名称
                "snippet": text[max(0, match.start() - 10):match.end() + 10],  # 上下文片段
                "explain_en": rule["explain_en"], "explain_zh": rule["explain_zh"],  # 解释
            })
    return hits  # 返回


# ---------------------------------------------------------------------------
# 五、论证评分：把用户输入与论点卡做相似度比较
# ---------------------------------------------------------------------------

def evaluate_text(text, case, lang="en"):  # 评分函数
    """返回总分、各维度分、优点 / 改进建议与谬误命中。"""
    text = (text or "").strip()  # 去空白
    fallacies = detect_fallacies(text)  # 谬误
    if not text:  # 空输入
        return {"overall": 0, "logic": 0, "evidence": 0, "relevance": 0, "rebuttal": 0,
                "fallacies": [], "feedback_en": "Write something first — even one sentence.",
                "feedback_zh": "先写下你的观点，哪怕只有一句话。"}
    tokens = tokenize(text)  # 分词
    length_score = min(1.0, len(tokens) / 20.0)  # 长度分（20 个实词封顶）
    # 与三条理由的最大相关度：余弦相似度，加 0.30 的基线，避免短句因词表不重叠而全为 0。
    texts = [text] + [r["claim_en"] + " " + r["evidence_en"] for r in case["reasons"]]  # 文档集合
    model = tfidf_fit(texts)  # TF-IDF
    sims = [cosine(model["vectors"][0], model["vectors"][i + 1]) for i in range(len(case["reasons"]))]  # 相似度
    relevance_score = min(1.0, 0.30 + 0.9 * (max(sims) if sims else 0.0))  # 映射到 [0.3,1]
    evidence_words = re.findall(
        r"(研究|数据|调查|案例|报告|实验|统计|stud(y|ies)|data|survey|evidence|research|report|example|statistic|%)",
        text, re.I)  # 证据词
    evidence_score = min(1.0, len(evidence_words) / 2.0)  # 证据分（两个证据词封顶）
    structure_words = re.findall(r"(因为|所以|因此|首先|其次|然而|但是|because|therefore|first|second|however|but)",
                                 text, re.I)  # 结构词
    logic_score = min(1.0, 0.35 + 0.15 * len(structure_words) + 0.35 * length_score)  # 逻辑分
    rebuttal_score = min(1.0, 0.25 * len(re.findall(r"(对方|对手|反驳|回应|although|opponent|concede|counter)", text,
                                                    re.I)) + 0.35 * relevance_score)  # 反驳分
    penalty = 0.12 * len(fallacies)  # 谬误扣分
    overall = 100.0 * (0.3 * logic_score + 0.28 * evidence_score + 0.24 * relevance_score + 0.18 * rebuttal_score)  # 加权
    overall = max(0, min(100, overall * (1 - penalty)))  # 应用扣分并截断
    strengths_en, strengths_zh = [], []  # 优点
    if evidence_score > 0.4: strengths_en.append("You cite concrete evidence."); strengths_zh.append(
        "你引用了具体证据。")  # 证据
    if relevance_score > 0.25: strengths_en.append("Your point connects to the case we built."); strengths_zh.append(
        "你的观点与我方立论有连接。")  # 切题
    if rebuttal_score > 0.5: strengths_en.append("You engage with the opponent's objection."); strengths_zh.append(
        "你正面回应了对方质疑。")  # 反驳
    improve_en, improve_zh = [], []  # 改进建议
    if len(tokens) < 10: improve_en.append(
        "Expand to at least 2–3 sentences with a reason and a piece of evidence."); improve_zh.append(
        "扩展到 2–3 句，给出理由和一条证据。")  # 长度
    if evidence_score < 0.4: improve_en.append("Add a number, study or concrete case."); improve_zh.append(
        "补充一个数字、研究或具体案例。")  # 证据
    if relevance_score < 0.2: improve_en.append(
        "Answer the exact claim you are attacking, not a nearby one."); improve_zh.append(
        "正面回应被攻击的那个论点，而不是相近的另一个。")  # 切题
    if fallacies: improve_en.append("Remove the flagged fallacy: " + fallacies[0]["en"] + "."); improve_zh.append(
        "去掉被标记的谬误：" + fallacies[0]["zh"] + "。")  # 谬误
    if not improve_en: improve_en.append(
        "Solid. Now add a pre-emptive rebuttal to the strongest counter-case."); improve_zh.append(
        "已经不错，再补一条针对最强反方的预先反驳。")  # 鼓励
    return {  # 返回
        "overall": int(round(overall)),  # 总分
        "logic": int(round(logic_score * 100)),  # 逻辑
        "evidence": int(round(evidence_score * 100)),  # 证据
        "relevance": int(round(relevance_score * 100)),  # 切题
        "rebuttal": int(round(rebuttal_score * 100)),  # 反驳
        "fallacies": fallacies,  # 谬误
        "strengths_en": strengths_en, "strengths_zh": strengths_zh,  # 优点
        "improve_en": improve_en, "improve_zh": improve_zh,  # 建议
        "feedback_en": " ".join(strengths_en + improve_en),  # 英文总评
        "feedback_zh": " ".join(strengths_zh + improve_zh),  # 中文总评
        "word_count": len(tokens),  # 词数
    }


# ---------------------------------------------------------------------------
# 六、模拟辩论：多轮攻防脚本（攻击 / 防守都由博弈与论据库生成）
# ---------------------------------------------------------------------------

def simulate_debate(case, rounds=3, user_message="", lang="en"):  # 多轮辩论
    """返回逐轮对话；若提供用户输入，则先评估再让 AI 回应。"""
    rounds = max(1, min(int(rounds), 5))  # 轮数限制
    attacks = simulate_attacks(case)["attacks"]  # 复用攻击搜索
    turns = []  # 对话
    evaluation = None  # 用户评分
    if user_message.strip():  # 有用户输入
        evaluation = evaluate_text(user_message, case, lang)  # 评分
        turns.append({  # 记录用户发言
            "role": "user", "round": 0,  # 角色
            "text_en": user_message, "text_zh": user_message,  # 原文
            "label_en": "You", "label_zh": "你",  # 标签
            "score": evaluation["overall"],  # 分数
        })
        # AI 针对用户发言给出回应：先承认有效部分，再指出需要补强的点。
        reply_en = ("You scored %d/100. %s" % (evaluation["overall"], evaluation["feedback_en"]))  # 英文回应
        reply_zh = ("你的论证得分 %d/100。%s" % (evaluation["overall"], evaluation["feedback_zh"]))  # 中文回应
        turns.append({"role": "coach", "round": 0, "text_en": reply_en, "text_zh": reply_zh,
                      "label_en": "Coach", "label_zh": "教练", "score": None})  # 教练点评
    for i in range(rounds):  # 逐轮
        attack = attacks[i % len(attacks)] if attacks else None  # 取攻击（循环使用）
        if attack:  # 对手回合
            turns.append({  # 记录
                "role": "opponent", "round": i + 1,  # 角色与轮次
                "text_en": "Attack %d — “%s” is weak here: %s" % (
                    i + 1, attack["target_claim_en"], attack["attack_en"]),  # 英文
                "text_zh": "第 %d 击——“%s”在这里站不住：%s" % (i + 1, attack["target_claim_zh"], attack["attack_zh"]),
                # 中文
                "label_en": "Opponent", "label_zh": "对手",  # 标签
                "severity": attack["severity"],  # 伤害
            })
        if attack:  # 我方回合
            turns.append({  # 记录防守
                "role": "defense", "round": i + 1,  # 角色
                "text_en": "Defence: " + attack["defense_en"],  # 英文
                "text_zh": "防守：" + attack["defense_zh"],  # 中文
                "label_en": "Your team", "label_zh": "我方",  # 标签
                "score": None,  # 无分数
            })
    return {  # 返回
        "turns": turns,  # 对话
        "rounds": rounds,  # 轮数
        "evaluation": evaluation,  # 用户发言评分
        "closing_en": "Judge's question: whose risk is recoverable, and at what cost?",  # 英文结语
        "closing_zh": "评委最关心的问题：哪一方的风险是可逆的？代价多大？",  # 中文结语
    }  # 结束


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------

def _store():  # 取 Store
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户
    """游客也能试用立论与攻击，但历史只写给登录用户。"""
    header = request.headers.get("Authorization", "")  # 读头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # Bearer
    return _store().get_session_user(token) if token else None  # 返回用户


def _case_from(payload):  # 从请求构建立论
    """统一读取 topic / stance / lang，并做兜底。"""
    stance = "con" if str(payload.get("stance") or "pro").lower() in ("con", "against", "oppose") else "pro"  # 立场
    topic_en = str(payload.get("topic_en") or payload.get("topic") or DEFAULT_TOPIC_EN)[:160]  # 英文辩题
    topic_zh = str(payload.get("topic_zh") or payload.get("topic") or DEFAULT_TOPIC_ZH)[:160]  # 中文辩题
    lang = "zh" if str(payload.get("lang") or "en") == "zh" else "en"  # 语言
    return build_case(topic_en, topic_zh, stance, lang)  # 构建


@bp.get("/engine/library")  # 论点库（前端展示）
def library():  # 视图
    """返回 24 张论点卡与五大领域，支持按领域 / 立场过滤。"""
    domain = request.args.get("domain") or "all"  # 领域筛选
    stance = request.args.get("stance") or "all"  # 立场筛选
    items = [a for a in ARGUMENTS if
             (domain == "all" or a["domain"] == domain) and (stance == "all" or a["stance"] == stance)]  # 过滤
    return jsonify({"ok": True, "data": {"arguments": items, "domains": DOMAINS, "total": len(ARGUMENTS)}})  # 返回


@bp.post("/engine/case")  # 建立立论
def case_view():  # 视图
    """返回主张、理由、论证图、评分与提纲，并为登录用户保存。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    case = _case_from(payload)  # 构建立论
    user = _current_user()  # 当前用户
    if user:  # 保存历史
        _store().add_record(user["id"], "debate_case", {  # 记录
            "topic_en": case["topic_en"], "topic_zh": case["topic_zh"],  # 辩题
            "stance": case["stance"], "score": case["score"]["overall"],  # 立场与分数
            "summary_en": "Case score %d/100: %s" % (case["score"]["overall"], case["claim_en"]),  # 英文摘要
            "summary_zh": "立论得分 %d/100：%s" % (case["score"]["overall"], case["claim_zh"]),  # 中文摘要
        })
        _store().log(user["username"], "debate_case",
                     {"stance": case["stance"], "score": case["score"]["overall"]})  # 审计
    return jsonify({"ok": True, "data": case})  # 返回


@bp.post("/engine/attack")  # 对手攻击
def attack_view():  # 视图
    """对给定立论运行 Alpha-Beta 搜索，返回三条攻击与防守建议。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    case = _case_from(payload)  # 立论
    result = simulate_attacks(case)  # 搜索
    result["case"] = {"claim_en": case["claim_en"], "claim_zh": case["claim_zh"],  # 附带主张
                      "score": case["score"], "graph": case["graph"]}  # 附带评分与图
    user = _current_user()  # 用户
    if user:  # 历史
        _store().add_record(user["id"], "debate_attack", {  # 记录
            "stance": case["stance"], "value_after": result["value_after"],  # 立场与估值
            "summary_en": result["summary_en"], "summary_zh": result["summary_zh"],  # 摘要
        })
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/debate")  # 模拟辩论
def debate_view():  # 视图
    """多轮攻防；用户输入会被评分并返回谬误提示。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    case = _case_from(payload)  # 立论
    rounds = payload.get("rounds") or 3  # 轮数
    message = str(payload.get("message") or "")  # 用户发言
    lang = "zh" if str(payload.get("lang") or "en") == "zh" else "en"  # 语言
    result = simulate_debate(case, rounds, message, lang)  # 模拟
    result["case"] = {"claim_en": case["claim_en"], "claim_zh": case["claim_zh"], "score": case["score"]}  # 附带立论
    user = _current_user()  # 用户
    if user:  # 历史
        _store().add_record(user["id"], "debate_round", {  # 记录
            "rounds": result["rounds"], "user_score": (result["evaluation"] or {}).get("overall"),  # 轮数与得分
            "summary_en": "Debate simulation: %d rounds." % result["rounds"],  # 英文摘要
            "summary_zh": "模拟辩论：%d 轮。" % result["rounds"],  # 中文摘要
        })
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/score")  # 论证评分
def score_view():  # 视图
    """只对用户输入评分（分数、维度、谬误、建议）。"""
    payload = request.get_json(silent=True) or {}  # 请求体
    text = str(payload.get("text") or payload.get("message") or "")  # 文本
    if not text.strip():  # 空
        return jsonify({"ok": False, "error": "text required"}), 400  # 400
    case = _case_from(payload)  # 立论（用于相似度）
    result = evaluate_text(text, case)  # 评分
    result["fallacy_rules"] = [{"key": r["key"], "en": r["en"], "zh": r["zh"]} for r in FALLACY_RULES]  # 规则清单
    user = _current_user()  # 用户
    if user:  # 历史
        _store().add_record(user["id"], "debate_score", {  # 记录
            "score": result["overall"], "fallacies": [f["key"] for f in result["fallacies"]],  # 分数与谬误
            "summary_en": "Argument score %d/100." % result["overall"],  # 英文摘要
            "summary_zh": "论证评分 %d/100。" % result["overall"],  # 中文摘要
        })
        _store().log(user["username"], "debate_score", {"score": result["overall"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/history")  # 历史
def history():  # 视图
    """返回当前账号的立论、攻击、辩论与评分记录。"""
    user = _current_user()  # 用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    kinds = ["debate_case", "debate_attack", "debate_round", "debate_score"]  # 四类
    items = []  # 结果
    for kind in kinds:  # 遍历
        for rec in _store().list_records(user_id=user["id"], kind=kind, limit=15):  # 查询
            payload = rec.get("payload") or {}  # 内容
            items.append({  # 组装
                "id": rec["id"], "kind": kind.replace("debate_", ""),  # 标识
                "at": rec["created_at"], "payload": payload,  # 时间与内容
                "summary_en": payload.get("summary_en") or kind,  # 英文摘要
                "summary_zh": payload.get("summary_zh") or kind,  # 中文摘要
            })
    items.sort(key=lambda x: x["id"], reverse=True)  # 新的在前
    return jsonify({"ok": True, "data": {"items": items[:40], "count": len(items), "guest": False}})  # 返回
