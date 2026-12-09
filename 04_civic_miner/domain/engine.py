# -*- coding: utf-8 -*-
"""domain/engine.py —— “课堂思政内容挖掘工具”的业务核心（算法 + 路由）。

项目的 AI 定位（对应《人工智能导论》课程要求）：
- 规则型命名实体识别（NER）：用“领域词典 + 正则”识别人物、机构、事件、年份、成果五类实体；
- 关系抽取：在句子内部共现 + 模板规则，抽出“人物-成果”“事件-年份”“机构-人物”三类三元组；
- TF-IDF：把每个句子当成一篇文档，得到术语权重；
- K-Means 聚类：在 TF-IDF 子空间上把句子聚成 4 个主题簇，并用 PCA 降维到二维画散点；
- TextRank：把句子当节点做 PageRank，挑出最适合放进教学案例的“关键句”；
- 时间线 / 知识图谱：把“年份 → 事件 → 人物/机构/成果”组织成可读的时间线与关系边；
- 模板化自然语言生成（NLG）：把上面的结构化结果拼成 45 分钟课程思政教学案例（双语）。

设计原则：
1. 全离线：不调用任何大模型 API，案例里的每个判断都能回溯到原文句子；
2. 可解释：实体表、关系表、时间线、聚类主题词、TextRank 分数都直接展示；
3. 中英双语：案例、目标、问题、作业、板书都成对给出 *_en / *_zh。

文件结构：
一、内置史料 → 二、词典与正则 → 三、实体识别 / 关系抽取 → 四、TF-IDF + KMeans + PCA
→ 五、TextRank 与时间线 → 六、价值映射与教学案例生成 → 七、路由。
"""

# ---------------------------------------------------------------------------
# 标准库与公共库导入
# ---------------------------------------------------------------------------
import hashlib  # 文本指纹，用于缓存分析结果
import math  # 距离与信息量计算
import re  # 正则：年份、机构后缀、实体统计
import threading  # 缓存加锁（Flask 多线程）
from datetime import date  # 案例生成日期
from flask import Blueprint, request, jsonify, current_app  # Flask

from core.ai_logic import tokenize, split_sentences, tfidf_fit  # 复用分词、切句与 TF-IDF
from core.mini_ai import kmeans_fit, pca_fit, normalize  # 聚类与降维

# 蓝图对象：挂在 /api 前缀下 → 真实路径 /api/engine/...
bp = Blueprint("civic_miner_engine", __name__)

# ---------------------------------------------------------------------------
# 一、内置史料：中国计算机发展史（约 1200 字，公开常识撰写，离线可用）
# ---------------------------------------------------------------------------
SAMPLE_TITLE = "中国计算机发展史（1956—2020）"  # 文档标题

SAMPLE_DOC = """中国计算机发展史

1956年，国家制定《十二年科学技术发展远景规划》，把计算技术列为重点发展学科。华罗庚受命组建中国科学院计算技术研究所，并主持制定了我国第一个计算机研制计划。当时国内既缺少资料，也缺少设备，一批二十多岁的青年科研人员边学边干，用算盘和计算尺核算数据。1957年，我国派出第一批计算机专业留学生赴苏联学习，回国后成为各条战线的骨干。

1958年，我国第一台通用数字电子计算机103机研制成功，结束了中国没有电子计算机的历史。1959年，104机投入使用，运算速度达到每秒一万次。1964年，119机研制成功，运算速度达到每秒五万次，我国自行设计的计算机开始走向成熟。这些机器全部依靠国内力量完成，元器件、软件与维护体系都要从零建立。

1978年，国防科技大学在慈云桂的主持下开始研制巨型计算机。1983年，银河-I亿次巨型计算机研制成功，使中国成为世界上少数几个能够独立研制巨型机的国家。慈云桂带领团队在没有图纸、没有现成器件的条件下反复试验，把“为国争光”写在实验室的墙上。1992年，银河-II十亿次巨型计算机投入使用，研制队伍在十年间完成了两次跨越。

1975年，王选开始主持汉字精密照排系统的研究。他跳过第二代、第三代照排技术，直接攻关第四代激光照排，用轮廓加参数的数学方法描述汉字字形。1987年，汉字激光照排系统通过鉴定并投入生产，中国印刷业从此“告别铅与火，迎来光与电”。王选后来把这项成果的产业化交给北京大学方正集团，让实验室技术真正走进出版行业。

1993年，曙光一号并行计算机研制成功，李国杰提出“顶天立地”的科研理念，要求成果既要在技术上领先，又要在产业中落地。1995年，曙光公司成立，科研成果开始走向市场。此后曙光系列服务器在气象、石油、生物信息等领域得到广泛应用。

2001年，中国科学院计算技术研究所启动龙芯处理器研制，胡伟武担任总设计师。2002年，龙芯1号研制成功，我国有了自主通用CPU的雏形。此后龙芯坚持自主指令集，逐步建立起从芯片到操作系统的国产化生态。2000年，麒麟操作系统开始研制，目标是形成自主可控的服务器操作系统。

2009年，天河一号超级计算机研制成功。2013年，天河二号登上世界超算榜首。2016年，神威·太湖之光超级计算机投入使用，全部采用国产众核处理器，连续多次位居世界第一。2020年前后，openEuler等国产操作系统社区快速成长，RISC-V开放指令集也为国产芯片提供了新的选择。

从103机到神威·太湖之光，中国计算机事业走过了从无到有、从跟跑到并跑的过程。一代代科研工作者把个人理想融入国家需求，用自主创新回答了“卡脖子”之问。今天，计算机专业的学生在实验室里写下的每一行代码，都是这段历史新的续写。"""  # 史料正文结束

# ---------------------------------------------------------------------------
# 二、词典与正则：规则型 NER 的知识源
# ---------------------------------------------------------------------------
PERSONS = {  # 人物 → 双语说明
    "华罗庚": ("Hua Luogeng", "数学家，主持组建中科院计算所，制定我国第一个计算机研制计划。",
               "Mathematician who founded the CAS Institute of Computing Technology."),  # 华罗庚
    "慈云桂": (
        "Ci Yungui", "国防科技大学教授，银河-I 巨型计算机总设计师。", "Chief designer of the Yinhe-I supercomputer."),
    # 慈云桂
    "王选": (
        "Wang Xuan", "汉字激光照排系统创始人，被誉为“当代毕昇”。",
        "Creator of the Chinese laser phototypesetting system."),
    # 王选
    "李国杰": ("Li Guojie", "曙光系列高性能计算机的主要推动者，提出“顶天立地”理念。",
               "Driving force behind the Sugon series of parallel computers."),  # 李国杰
    "胡伟武": ("Hu Weiwu", "龙芯处理器总设计师，坚持自主指令集路线。", "Chief designer of the Loongson processor."),
    # 胡伟武
    "金怡濂": ("Jin Yilian", "高性能计算机专家，参与并推动国产巨型机研制。", "High-performance computing expert."),  # 金怡濂
    "杨芙清": ("Yang Fuqing", "软件工程专家，推动我国软件产业与人才培养。", "Software engineering expert."),  # 杨芙清
    "倪光南": (
        "Ni Guangnan", "计算机专家，倡导自主可控的信息技术体系。", "Computer scientist advocating self-controlled IT."),
    # 倪光南
    "高文": ("Gao Wen", "计算机视觉与视频编码专家。", "Expert in computer vision and video coding."),  # 高文
}  # 人物词典结束

ORGS = {  # 机构 → 双语说明
    "中国科学院计算技术研究所": ("CAS Institute of Computing Technology", "我国计算机事业的摇篮之一。",
                                 "One of the birthplaces of China's computing."),  # 计算所
    "中国科学院": ("Chinese Academy of Sciences", "国家自然科学最高学术机构。", "China's top natural-science academy."),
    # 中科院
    "国防科技大学": (
        "National University of Defense Technology", "银河系列巨型机的研制单位。",
        "Developer of the Yinhe supercomputers."),
    # 国防科大
    "北京大学": (
        "Peking University", "汉字激光照排研究与产业化的策源地。", "Home of the laser phototypesetting research."),  # 北大
    "北京大学方正集团": ("Founder Group of Peking University", "汉字激光照排技术的产业化主体。",
                         "Commercial arm of the phototypesetting technology."),  # 方正
    "曙光公司": ("Sugon", "曙光系列服务器与高性能计算机的产业化主体。", "Company commercialising the Sugon servers."),
    # 曙光
    "华为": ("Huawei", "通信与计算设备企业。", "Telecom and computing equipment company."),  # 华为
    "江南计算技术研究所": ("Jiangnan Institute of Computing Technology", "神威系列超级计算机的研制单位。",
                           "Developer of the Sunway supercomputers."),  # 江南所
    "清华大学": ("Tsinghua University", "计算机与集成电路人才培养重镇。", "Major hub for computing education."),  # 清华
}  # 机构词典结束

EVENTS = {  # 事件 → 双语说明
    "十二年科学技术发展远景规划": ("1956 long-range science plan", "把计算技术列为重点学科的国家规划。",
                                   "National plan that made computing a priority."),  # 规划
    "103机研制成功": ("Completion of the 103 computer", "我国第一台通用数字电子计算机。",
                      "China's first general-purpose digital computer."),  # 103机
    "银河-I亿次巨型计算机研制成功": (
        "Completion of Yinhe-I", "我国第一台亿次巨型计算机。", "China's first 100-million-flops supercomputer."),  # 银河-I
    "汉字激光照排系统通过鉴定": (
        "Certification of laser phototypesetting", "汉字印刷技术的关键跨越。",
        "Key leap in Chinese printing technology."),
    # 照排
    "曙光一号并行计算机研制成功": (
        "Completion of Dawning-I", "国产并行计算机的重要里程碑。", "Milestone for domestic parallel computers."),  # 曙光一号
    "龙芯1号研制成功": (
        "Completion of Loongson-1", "我国首款自主通用 CPU。", "China's first self-designed general-purpose CPU."),
    # 龙芯1号
    "天河一号超级计算机研制成功": (
        "Completion of Tianhe-1", "我国首台千万亿次超级计算机。", "China's first petaflop supercomputer."),  # 天河一号
    "神威·太湖之光超级计算机投入使用": ("Deployment of Sunway TaihuLight", "全部采用国产众核处理器的超级计算机。",
                                        "Supercomputer built entirely on domestic many-core processors."),  # 神威
}  # 事件词典结束

ACHIEVEMENTS = {  # 成果 → 双语说明
    "103机": ("Type 103 computer", "第一台通用数字电子计算机。", "First general-purpose digital computer."),  # 103机
    "104机": ("Type 104 computer", "运算速度每秒一万次的电子计算机。", "Computer running 10k operations per second."),
    # 104机
    "119机": ("Type 119 computer", "我国自行设计的大型电子计算机。", "Large computer designed domestically."),  # 119机
    "银河-I": ("Yinhe-I", "亿次巨型计算机。", "100-million-flops supercomputer."),  # 银河-I
    "银河-II": ("Yinhe-II", "十亿次巨型计算机。", "Billion-flops supercomputer."),  # 银河-II
    "汉字激光照排系统": (
        "Chinese laser phototypesetting system", "让中国印刷业告别铅与火。", "Ended lead-based typesetting in China."),
    # 照排系统
    "曙光一号": ("Dawning-I", "国产并行计算机。", "Domestic parallel computer."),  # 曙光一号
    "龙芯1号": ("Loongson-1", "自主通用 CPU。", "Self-designed general-purpose CPU."),  # 龙芯1号
    "麒麟操作系统": ("Kylin operating system", "自主可控的服务器操作系统。", "Self-controlled server operating system."),
    # 麒麟
    "天河一号": ("Tianhe-1", "千万亿次超级计算机。", "Petaflop supercomputer."),  # 天河一号
    "天河二号": ("Tianhe-2", "曾位居世界超算榜首。", "Once ranked first on the TOP500."),  # 天河二号
    "神威·太湖之光": ("Sunway TaihuLight", "国产众核超级计算机。", "Domestic many-core supercomputer."),  # 神威
    "openEuler": ("openEuler", "国产操作系统社区。", "Domestic operating-system community."),  # openEuler
    "RISC-V": ("RISC-V", "开放指令集架构。", "Open instruction-set architecture."),  # RISC-V
}  # 成果词典结束

# 实体类型 → 双语显示名与配色（前端使用同一套键名）。
ENTITY_TYPES = {  # 字典：类型 → (英文名, 中文名, 颜色)
    "person": ("Person", "人物", "#e11d48"),  # 人物：主色
    "org": ("Institution", "机构", "#f59e0b"),  # 机构：辅色
    "event": ("Event", "事件", "#7c5cff"),  # 事件：紫色
    "year": ("Year", "年份", "#22d3a6"),  # 年份：青绿
    "achievement": ("Achievement", "成果", "#3b82f6"),  # 成果：蓝色
}  # 结束

# 机构识别正则：中文机构名常以这些后缀结尾，用于发现词典之外的机构。
ORG_SUFFIX_RE = re.compile(r"[\u4e00-\u9fffA-Za-z]{2,12}(?:研究所|研究院|大学|学院|公司|集团|实验室|计算中心)")  # 机构后缀
# 年份识别正则：19xx / 20xx，可带“年”。
YEAR_RE = re.compile(r"(1[89]\d{2}|20\d{2})\s*年?")  # 年份

# 领域词表：用于提升“计算机史”类文档的关键词与主题词质量。
# 说明：core.ai_logic 的分词对中文是 unigram + bigram，会产生“机研”“算机”这类碎片；
# 这里用一个人工词表把真正的领域概念提到前面，保证聚类主题词可读。
DOMAIN_TERMS = [  # 领域术语列表
    "巨型计算机", "超级计算机", "并行计算机", "激光照排", "自主创新", "自主可控",  # 技术与价值
    "指令集", "操作系统", "处理器", "国产化", "汉字", "元器件", "产业", "人才", "团队",  # 生态
    "研制成功", "通过鉴定", "投入生产", "世界第一", "卡脖子", "为国争光",  # 事件性短语
]  # 结束


def _domain_hits(sentences):  # 统计领域词出现次数
    """返回 {领域词: 次数}，只保留出现过的词。"""
    hits = {}  # 结果
    for term in DOMAIN_TERMS:  # 遍历词表
        count = sum(s.count(term) for s in sentences)  # 累计出现次数
        if count:  # 出现过
            hits[term] = count  # 记录
    return hits  # 返回


# 价值映射规则：关键词 → 思政价值点。命中越多，该价值点越应该出现在案例里。
VALUE_RULES = [  # 列表：(价值 id, 英文, 中文, 关键词, 英文阐释, 中文阐释)
    ("patriotism", "Serving the nation through science", "科技报国",
     ["国家", "国防", "为国争光", "急需", "使命", "民族"],
     "Research was organised around urgent national needs, not around personal fame.",
     "科研选题围绕国家急需展开，把个人前途与民族命运放在一起。"),
    ("innovation", "Independent innovation", "自主创新",
     ["自主", "国产", "自主可控", "自主指令集", "从零", "卡脖子", "国产化"],
     "Every generation had to build what could not be bought, from CPUs to operating systems.",
     "从芯片到操作系统，买不到的核心技术只能自己造。"),
    ("collaboration", "Collective tackling of key problems", "协同攻关",
     ["团队", "协作", "联合", "攻关", "骨干", "队伍", "建制"],
     "Large machines were delivered by large teams spanning institutes, universities and industry.",
     "巨型机与产业化的背后，是院所、高校、企业共同攻关的大团队。"),
    ("rigour", "Rigour and perseverance", "严谨求实",
     ["反复试验", "没有图纸", "从零建立", "边学边干", "核算", "通过鉴定"],
     "Progress came from repeated experiments and verifiable results, not from slogans.",
     "进步来自反复试验与可验证的成果，而不是口号。"),
    ("education", "Educating the next generation", "立德树人",
     ["青年", "留学生", "学生", "人才培养", "骨干", "续写"],
     "Each milestone also trained the people who carried the work forward.",
     "每一个里程碑同时培养出把事业继续下去的人。"),
]  # 规则结束


# ---------------------------------------------------------------------------
# 三、实体识别与关系抽取
# ---------------------------------------------------------------------------
def _find_all(text, needle):  # 找一个词的全部出现位置
    """返回 [(start, end)]；needle 为空时返回空列表。"""
    out = []  # 结果
    if not needle:  # 空词
        return out  # 返回
    start = text.find(needle)  # 第一次出现
    while start >= 0:  # 循环查找
        out.append((start, start + len(needle)))  # 记录区间
        start = text.find(needle, start + len(needle))  # 从下一个位置继续
    return out  # 返回


def detect_entities(text):  # 规则型 NER
    """返回 (实体列表, 高亮区间列表)。

    实体列表按“类型 + 名称”去重，记录出现次数与首次出现位置；
    高亮区间用于前端在原文上着色，两者都来自同一批匹配结果，保证一致。
    """
    entities = {}  # (type, name) → 记录
    highlights = []  # 高亮区间
    dictionaries = [  # 三类词典
        ("person", PERSONS),  # 人物
        ("org", ORGS),  # 机构
        ("event", EVENTS),  # 事件
        ("achievement", ACHIEVEMENTS),  # 成果
    ]  # 结束
    for etype, table in dictionaries:  # 遍历词典
        for name, meta in table.items():  # 遍历词条
            spans = _find_all(text, name)  # 所有出现位置
            if not spans:  # 没出现
                continue  # 跳过
            key = (etype, name)  # 去重键
            record = entities.setdefault(key, {  # 初始化记录
                "type": etype, "name": name, "name_en": meta[0],  # 类型与名称
                "desc_en": meta[2], "desc_zh": meta[1],  # 双语说明（词典第三列为英文）
                "count": 0, "first": spans[0][0], "sentences": [],  # 计数、首次位置、句子
            })  # 结束
            record["count"] += len(spans)  # 累加出现次数
            for start, end in spans:  # 遍历出现位置
                highlights.append({"start": start, "end": end, "type": etype, "name": name})  # 记录高亮
    # 年份：用正则，不依赖词典，覆盖文中所有年份。
    for m in YEAR_RE.finditer(text):  # 遍历匹配
        year = m.group(1) + "年"  # 规范写法
        key = ("year", year)  # 去重键
        record = entities.setdefault(key, {"type": "year", "name": year, "name_en": year,  # 初始化
                                           "desc_en": "A milestone year in the document.",  # 英文说明
                                           "desc_zh": "文档中的关键年份。", "count": 0,  # 中文说明
                                           "first": m.start(), "sentences": []})  # 位置
        record["count"] += 1  # 计数
        highlights.append({"start": m.start(), "end": m.end(), "type": "year", "name": year})  # 高亮
    # 机构：正则补充词典没收录的机构名（如“某大学某实验室”）。
    known_org_spans = [(h["start"], h["end"]) for h in highlights if h["type"] == "org"]  # 已被词典识别出的机构区间
    person_names = list(PERSONS.keys())  # 人物名（用于过滤误匹配）
    for m in ORG_SUFFIX_RE.finditer(text):  # 遍历匹配
        name = m.group(0)  # 机构名
        if name in ORGS:  # 已由词典收录
            continue  # 跳过
        if len(name) > 10:  # 过长说明把动词/人名吞了进来
            continue  # 跳过
        if len(name) < 4:  # 过短不可信
            continue  # 跳过
        if any(bad in name for bad in ["写在", "位于", "组建", "建立", "走进", "进入", "成立", "依托"]):  # 含动词/方位词
            continue  # 跳过
        if any(p in name for p in person_names):  # 含有人名，说明是“某某组建某所”
            continue  # 跳过
        if any(not (m.end() <= s or m.start() >= e) for s, e in known_org_spans):  # 与词典机构区间重叠
            continue  # 跳过，避免“计算技术研究所”重复
        key = ("org", name)  # 去重键
        record = entities.setdefault(key, {"type": "org", "name": name, "name_en": name,  # 初始化
                                           "desc_en": "Institution detected by suffix rules.",  # 英文说明
                                           "desc_zh": "由后缀规则识别出的机构。", "count": 0,  # 中文说明
                                           "first": m.start(), "sentences": []})  # 位置
        record["count"] += 1  # 计数
        highlights.append({"start": m.start(), "end": m.end(), "type": "org", "name": name})  # 高亮
    # 统计每个实体出现在哪些句子（句子编号从 1 开始）。
    sentences = split_sentences(text)  # 切句
    offset = 0  # 句子起点的字符偏移
    sentence_spans = []  # 句子区间
    for sent in sentences:  # 遍历句子
        idx = text.find(sent, offset)  # 在原文中定位
        if idx < 0:  # 找不到（理论上不会）
            idx = offset  # 退化处理
        sentence_spans.append((idx, idx + len(sent), sent))  # 记录
        offset = idx + len(sent)  # 更新偏移
    for record in entities.values():  # 遍历实体
        for i, (s, e, sent) in enumerate(sentence_spans, start=1):  # 遍历句子
            if record["name"] in sent:  # 该句包含实体
                record["sentences"].append(i)  # 记录句子编号
                if not record.get("evidence"):  # 第一条证据
                    record["evidence"] = sent  # 保存原句
    # 组装列表并按类型、出现次数排序。
    ordered = []  # 结果
    for record in entities.values():  # 遍历
        record["sentences"] = sorted(set(record["sentences"]))[:8]  # 去重并限制
        record.setdefault("evidence", "")  # 保证字段存在
        ordered.append(record)  # 收录
    order_key = {"person": 0, "achievement": 1, "event": 2, "org": 3, "year": 4}  # 类型顺序
    ordered.sort(key=lambda r: (order_key.get(r["type"], 9), -r["count"], r["first"]))  # 排序
    highlights.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))  # 按位置排序
    return ordered, highlights  # 返回


def extract_relations(text, entities, sentence_list):  # 关系抽取
    """在句子内部用“共现 + 类型组合”抽三元组，返回关系列表。

    三类关系：
    - person_achievement：同一句里出现人物与成果 → (人物, 提出/主持, 成果)；
    - event_year：同一句里出现事件与年份 → (事件, 发生于, 年份)；
    - org_person：同一句里出现机构与人物 → (机构, 隶属/合作, 人物)。
    """
    names_by_type = {}  # 类型 → 名称集合
    for e in entities:  # 遍历实体
        names_by_type.setdefault(e["type"], set()).add(e["name"])  # 分组
    relations = []  # 结果
    seen = set()  # 去重
    for idx, sent in enumerate(sentence_list, start=1):  # 遍历句子
        persons = [n for n in names_by_type.get("person", set()) if n in sent]  # 句内人物
        achievements = [n for n in names_by_type.get("achievement", set()) if n in sent]  # 句内成果
        events = [n for n in names_by_type.get("event", set()) if n in sent]  # 句内事件
        orgs = [n for n in names_by_type.get("org", set()) if n in sent]  # 句内机构
        years = [n for n in names_by_type.get("year", set()) if n in sent]  # 句内年份
        for p in persons:  # 人物-成果
            for a in achievements:
                key = ("person_achievement", p, a)
                if key in seen: continue
                seen.add(key)
                relations.append({"kind": "person_achievement", "source": p, "target": a,
                                  "label_en": "worked on", "label_zh": "主持/参与研制",
                                  "sentence": idx, "evidence": sent})
        for ev in events:  # 事件-年份
            for y in years:
                key = ("event_year", ev, y)
                if key in seen: continue
                seen.add(key)
                relations.append({"kind": "event_year", "source": ev, "target": y,
                                  "label_en": "happened in", "label_zh": "发生于",
                                  "sentence": idx, "evidence": sent})
        for o in orgs:  # 机构-人物
            for p in persons:
                key = ("org_person", o, p)
                if key in seen: continue
                seen.add(key)
                relations.append({"kind": "org_person", "source": o, "target": p,
                                  "label_en": "member of", "label_zh": "任职于",
                                  "sentence": idx, "evidence": sent})
    relations.sort(key=lambda r: r["sentence"])  # 按句子顺序
    return relations[:60]  # 最多 60 条


def build_timeline(entities, sentence_list):  # 时间线
    """按年份升序返回事件条目：年份、当年句子、涉及的人物/成果、事件名。"""
    timeline = []  # 结果
    years = sorted([e for e in entities if e["type"] == "year"], key=lambda e: e["name"])  # 年份实体
    for year in years:  # 遍历年份
        y = year["name"]  # 如“1983年”
        entries = []  # 该年的条目
        for idx, sent in enumerate(sentence_list, start=1):  # 遍历句子
            if y not in sent:  # 不含该年
                continue  # 跳过
            persons = [e["name"] for e in entities if e["type"] == "person" and e["name"] in sent]  # 人物
            achievements = [e["name"] for e in entities if e["type"] == "achievement" and e["name"] in sent]  # 成果
            events = [e["name"] for e in entities if e["type"] == "event" and e["name"] in sent]  # 事件
            entries.append({"sentence": idx, "text": sent, "persons": persons,  # 组装
                            "achievements": achievements, "events": events})  # 结束
        if entries:  # 有内容才收录
            timeline.append({"year": y, "value": int(y[:4]), "entries": entries})  # 收录
    timeline.sort(key=lambda t: t["value"])  # 升序
    return timeline  # 返回


# ---------------------------------------------------------------------------
# 四、TF-IDF + KMeans + PCA（主题聚类与散点）
# ---------------------------------------------------------------------------
def build_topics(sentence_list, k=4):  # 主题聚类
    """在 TF-IDF 子空间上做 K-Means，并用 PCA 投影到二维画散点。

    为什么要先降维再做 K-Means：
    1. 全词表维度可达数百维，K-Means 距离会被大量低频词干扰；
    2. 只取 TF-IDF 权重最高的 60 个词，既能保留主题信息，又让 PCA（协方差 60×60）在毫秒级完成。
    """
    if len(sentence_list) < 3:  # 句子太少
        return {"clusters": [], "points": [], "explained": [], "k": 0}  # 返回空
    model = tfidf_fit(sentence_list)  # 训练 TF-IDF
    vocab = model["vocab"]  # 词表
    weights = {}  # 词 → 累计权重
    for vec in model["vectors"]:  # 遍历句子向量
        for i, v in enumerate(vec):  # 遍历维度
            weights[vocab[i]] = weights.get(vocab[i], 0.0) + v  # 累加
    top_terms = [w for w, _v in sorted(weights.items(), key=lambda t: -t[1])[:60] if len(w) > 1]  # 取前 60 个词
    idf = model["idf"]  # IDF
    rows = []  # 特征矩阵
    for i, toks in enumerate(model["token_docs"]):  # 遍历句子分词
        tf = {}  # 词频
        for tok in toks:  # 统计
            tf[tok] = tf.get(tok, 0) + 1  # 累加
        rows.append(normalize([tf.get(w, 0) * idf.get(w, 1.0) for w in top_terms]))  # 组装并归一化
    kk = max(2, min(k, len(rows) - 1))  # 簇数不能超过样本数
    km = kmeans_fit(rows, k=kk, seed=7)  # K-Means（固定种子保证可复现）
    pca = pca_fit(rows, n_components=2)  # 二维投影
    points = []  # 散点
    for i, (lab, xy) in enumerate(zip(km["labels"], pca["projected"])):  # 遍历句子
        points.append({"i": i + 1, "x": round(xy[0], 4), "y": round(xy[1], 4), "cluster": lab,  # 坐标与簇
                       "text": sentence_list[i][:70]})  # 句子摘要
    clusters = []  # 簇说明
    domain = _domain_hits(sentence_list)  # 全局领域词
    # 第一遍：统计每个簇的领域词局部次数，并记录每个词出现在多少个簇里（用于去重“研制成功”这类泛词）。
    local_counts = []  # 每簇的 {term: count}
    presence = {}  # term → 出现簇数
    for c in range(kk):  # 遍历簇
        members = [i for i, lab in enumerate(km["labels"]) if lab == c]  # 成员
        counts_c = {}  # 本簇计数
        for term in domain:  # 遍历领域词
            n = sum(sentence_list[i].count(term) for i in members)  # 局部次数
            if n:  # 出现过
                counts_c[term] = n  # 记录
                presence[term] = presence.get(term, 0) + 1  # 簇数加一
        local_counts.append(counts_c)  # 保存
    # 第二遍：组装每个簇的主题词（局部高频 + 跨簇少见优先）。
    for c in range(kk):  # 遍历簇
        members = [i for i, lab in enumerate(km["labels"]) if lab == c]  # 成员下标
        if not members:  # 空簇
            continue  # 跳过
        term_score = {}  # 簇内 TF-IDF 词权重
        for i in members:  # 遍历成员
            for tok in model["token_docs"][i]:  # 遍历词
                if tok in top_terms:  # 只看入选特征
                    term_score[tok] = term_score.get(tok, 0.0) + 1  # 计数
        frag = [w for w, cnt in sorted(term_score.items(), key=lambda t: -t[1]) if
                not (len(w) == 2 and cnt < 2)]  # 过滤碎片
        ranked_domain = sorted(local_counts[c].items(), key=lambda t: (-t[1], presence.get(t[0], 9)))  # 局部多、跨簇少优先
        local_domain = [term for term, _n in ranked_domain if presence.get(term, 9) < kk][:2]  # 取有区分度的两个
        terms = (local_domain + [w for w in frag if w not in local_domain])[:6]  # 合并主题词
        clusters.append({"id": c, "size": len(members), "terms": terms,  # 组装
                         "sentences": [i + 1 for i in members][:10],  # 句子编号
                         "label_en": (terms[0] if terms else "Topic %d" % (c + 1)),  # 英文标签用主题词
                         "label_zh": (terms[0] if terms else "主题 %d" % (c + 1))})  # 中文标签
    return {  # 返回
        "clusters": clusters,  # 簇
        "points": points,  # 散点
        "explained": [round(r, 4) for r in pca["explained_ratio"]],  # 解释方差
        "k": kk,  # 簇数
        "top_terms": top_terms[:30],  # 特征词
        "centroids": [[round(v, 3) for v in c[:6]] for c in km["centroids"]],  # 簇中心（前几维）
        "inertia": round(km["inertia"], 4),  # 惯性
    }  # 结束


# ---------------------------------------------------------------------------
# 五、TextRank 与关键词
# ---------------------------------------------------------------------------
def rank_sentences(sentence_list, entities):  # 关键句排序
    """TextRank + 实体密度：返回每句的分数，用于案例叙事挑选。"""
    n = len(sentence_list)  # 句数
    if n == 0:  # 空
        return []  # 返回空
    token_sets = [set(tokenize(s)) for s in sentence_list]  # 每句词集合
    sim = [[0.0] * n for _ in range(n)]  # 相似度矩阵
    for i in range(n):  # 两两
        for j in range(i + 1, n):  # 上三角
            a, b = token_sets[i], token_sets[j]  # 两个集合
            s = len(a & b) / float(len(a | b) or 1)  # Jaccard
            sim[i][j] = sim[j][i] = s  # 对称写入
    weights = [sum(row) or 1e-9 for row in sim]  # 出边权重
    scores = [1.0] * n  # 初始分数
    for _ in range(30):  # 迭代
        new = []  # 新分数
        for i in range(n):  # 每个节点
            total = 0.0  # 累加
            for j in range(n):  # 其它节点
                if i == j or sim[j][i] == 0:  # 跳过
                    continue  # 继续
                total += sim[j][i] / weights[j] * scores[j]  # 传递
            new.append(0.15 + 0.85 * total)  # 阻尼
        scores = new  # 更新
    top = max(scores) or 1.0  # 归一化
    entity_density = []  # 实体密度
    for i, sent in enumerate(sentence_list):  # 遍历句子
        hits = sum(1 for e in entities if e["name"] in sent and e["type"] != "year")  # 非年份实体命中
        entity_density.append(hits)  # 记录
    combined = [round(0.75 * scores[i] / top + 0.25 * min(1.0, entity_density[i] / 3.0), 4) for i in range(n)]  # 融合
    return [{"index": i + 1, "score": combined[i], "textrank": round(scores[i] / top, 4),  # 组装
             "entities": entity_density[i], "text": sentence_list[i]} for i in range(n)]  # 句子


def keyword_table(sentence_list, top_n=18):  # 关键词表
    """TF-IDF 累计权重 + 领域词提升 → 关键词及其出现句数。

    顺序：先放命中的领域词（按出现次数），再放 TF-IDF 高分词；
    两字碎片（如“机研”）要求至少出现在 3 句里，避免界面被噪声词占满。
    """
    model = tfidf_fit(sentence_list)  # 训练
    vocab = model["vocab"]  # 词表
    weights = {}  # 累计
    counts = {}  # 出现句数
    for vec, toks in zip(model["vectors"], model["token_docs"]):  # 遍历句子
        for i, v in enumerate(vec):  # 遍历维度
            if v <= 0:  # 零权重
                continue  # 跳过
            w = vocab[i]  # 词
            weights[w] = weights.get(w, 0.0) + v  # 累加
            counts[w] = counts.get(w, 0) + 1  # 句子数
    max_w = max(weights.values()) if weights else 1.0  # 归一化
    items = []  # 结果
    for w, v in weights.items():  # 遍历
        if len(w) < 2:  # 单字词过滤
            continue  # 跳过
        if re.fullmatch(r"\d+", w):  # 纯数字过滤
            continue  # 跳过
        if len(w) == 2 and counts[w] < 3:  # 两字碎片要求出现 3 句以上
            continue  # 跳过
        items.append({"term": w, "weight": round(v / max_w, 4), "count": counts[w], "domain": False})  # 组装
    items.sort(key=lambda d: (-d["weight"], -d["count"]))  # 排序
    domain = _domain_hits(sentence_list)  # 领域词
    domain_items = []  # 领域词结果
    max_d = max(domain.values()) if domain else 1  # 归一化
    for term, c in sorted(domain.items(), key=lambda t: -t[1]):  # 遍历
        if any(term == it["term"] for it in items):  # 已在 TF-IDF 列表
            continue  # 跳过
        domain_items.append({"term": term, "weight": round(0.5 + 0.5 * c / max_d, 4), "count": c, "domain": True})  # 组装
    merged = domain_items + items  # 领域词优先
    return merged[:top_n]  # 取前 n


# ---------------------------------------------------------------------------
# 六、价值映射与教学案例生成
# ---------------------------------------------------------------------------
def value_mapping(sentence_list, ranked, entities):  # 价值映射
    """按 VALUE_RULES 统计命中句，产出“价值点 + 证据句 + 解释”。"""
    out = []  # 结果
    for vid, en, zh, keywords, why_en, why_zh in VALUE_RULES:  # 遍历规则
        hits = []  # 命中句
        for item in ranked:  # 遍历打分后的句子
            sent = item["text"]  # 句子
            if any(k in sent for k in keywords):  # 命中关键词
                hits.append(item)  # 收录
        if not hits:  # 没命中
            continue  # 跳过
        hits.sort(key=lambda d: -d["score"])  # 分数排序
        best = hits[:2]  # 取两条证据
        names = []  # 关联实体名
        for h in best:  # 遍历证据
            for e in entities:  # 遍历实体
                if e["type"] in ("person", "achievement", "org") and e["name"] in h["text"] and e["name"] not in names:
                    names.append(e["name"])  # 记录
        out.append({"id": vid, "en": en, "zh": zh, "score": len(hits),  # 组装
                    "why_en": why_en, "why_zh": why_zh,  # 解释
                    "keywords": [k for k in keywords if any(k in h["text"] for h in best)][:4],  # 命中关键词
                    "evidence": [{"sentence": h["index"], "text": h["text"]} for h in best],  # 证据句
                    "entities": names[:5]})  # 实体
    out.sort(key=lambda d: -d["score"])  # 命中多的优先
    return out  # 返回


def _top_persons(entities, limit=3):  # 主要人物
    """按出现次数取人物，用于人物故事段落。"""
    persons = [e for e in entities if e["type"] == "person"]  # 筛人物
    persons.sort(key=lambda e: -e["count"])  # 次数降序
    return persons[:limit]  # 取前几个


def _story_for_person(person, ranked, entities):  # 人物故事
    """把与该人物同句出现的事件/成果组织成一段故事（全部带句子编号）。"""
    events = [e["name"] for e in entities if
              e["type"] in ("event", "achievement") and e["name"] in person.get("evidence", "")]  # 同句成果
    score = 0.0  # 相关句子最高分
    for item in ranked:  # 遍历句子
        if person["name"] in item["text"]:  # 提到该人物
            score = max(score, item["score"])  # 记录最高分
            if not events:  # 还没找到成果
                events = [e["name"] for e in entities if
                          e["type"] in ("event", "achievement") and e["name"] in item["text"]]  # 补充
    return {"name": person["name"], "name_en": person["name_en"],  # 姓名
            "desc_en": person["desc_en"], "desc_zh": person["desc_zh"],  # 简介
            "score": round(score, 4),  # 相关度
            "quotes": [{"sentence": it["index"], "text": it["text"]} for it in ranked if person["name"] in it["text"]][
                      :2],  # 原文
            "works": events[:3]}  # 关联成果


def build_case(bundle, duration=45):  # 生成 45 分钟教学案例
    """返回结构化的课程思政案例（教学目标 / 导入 / 故事 / 知识点 / 价值 / 讨论 / 作业 / 板书）。"""
    ranked = bundle["ranked"]  # 句子打分
    entities = bundle["entities"]  # 实体
    timeline = bundle["timeline"]  # 时间线
    topics = bundle["topics"]  # 聚类
    values = bundle["values"]  # 价值映射
    persons = _top_persons(entities, 3)  # 主要人物
    stories = [_story_for_person(p, ranked, entities) for p in persons]  # 人物故事
    achievements = [e for e in entities if e["type"] == "achievement"]  # 成果
    achievements.sort(key=lambda e: -e["count"])  # 次数降序
    earliest = timeline[0] if timeline else None  # 最早年份
    latest = timeline[-1] if timeline else None  # 最晚年份
    # 教学基本信息与目标
    objectives = [  # 三条目标
        {
            "en": "Explain how China moved from the 103 computer to exascale-class machines, and name the key technical choices behind three milestones.",
            # 知识目标
            "zh": "能说清我国从 103 机到亿亿次机器的技术脉络，并指出三个里程碑背后的关键技术选择。",
            "kind_en": "Knowledge", "kind_zh": "知识"},
        {"en": "Trace how a national need became a research problem, and how a laboratory result became an industry.",
         # 能力目标
         "zh": "能梳理“国家需求 → 科研问题 → 实验室成果 → 产业落地”的完整链条。",
         "kind_en": "Skill", "kind_zh": "能力"},
        {
            "en": "Justify why independent innovation matters, using at least two concrete people and events from the document.",
            # 价值目标
            "zh": "能结合文中至少两个具体人物与事件，说明自主创新为什么重要。",
            "kind_en": "Value", "kind_zh": "价值"},
    ]  # 结束
    # 背景导入
    intro = {  # 导入段
        "en": ("Start from a question: in %s, China had no electronic computer at all; by %s it operated one of the "
               "fastest machines in the world. Ask students what had to be built in between." % (
                   earliest["year"] if earliest else "the 1950s", latest["year"] if latest else "2016")),  # 英文
        "zh": ("用一个问题开场：%s，中国还没有一台电子计算机；到 %s，中国已经拥有世界最快的机器之一。"
               "请学生思考：这中间到底要造出什么？" % (earliest["year"] if earliest else "20 世纪 50 年代",
                                                     latest["year"] if latest else "2016 年")),  # 中文
        "evidence": [{"sentence": ranked[0]["index"], "text": ranked[0]["text"]}] if ranked else [],  # 证据句
    }  # 结束
    # 技术知识点：来自聚类主题词
    knowledge = []  # 结果
    for cluster in topics.get("clusters", [])[:4]:  # 遍历主题簇
        terms = cluster["terms"][:4]  # 主题词
        knowledge.append({  # 组装
            "en": "Cluster %d (%d sentences): %s" % (cluster["id"] + 1, cluster["size"], ", ".join(terms)),  # 英文
            "zh": "主题 %d（%d 句）：%s" % (cluster["id"] + 1, cluster["size"], "、".join(terms)),  # 中文
            "terms": terms,  # 词
            "sentences": cluster["sentences"][:3],  # 例句
        })  # 结束
    # 价值映射：取命中最多的 3 条
    value_items = []  # 结果
    for v in values[:3]:  # 遍历
        value_items.append({"en": v["en"], "zh": v["zh"], "why_en": v["why_en"], "why_zh": v["why_zh"],  # 价值与解释
                            "evidence": v["evidence"], "entities": v["entities"]})  # 证据
    # 讨论题：按人物与价值生成
    discussion = []  # 结果
    if stories:  # 第 1 题
        s = stories[0]  # 第一位人物
        discussion.append({
            "en": "%s worked with no drawings and no off-the-shelf components. What would you do first if you were on that team today?" %
                  s["name_en"],
            "zh": "%s 当年在没有图纸、没有现成器件的条件下攻关。如果你在今天加入这样的团队，第一步会做什么？" %
                  s["name"]})
    if values:  # 第 2 题
        discussion.append({
            "en": "The document links “%s” with concrete decisions. Which decision would you have questioned at the time, and why?" %
                  values[0]["en"],
            "zh": "材料把“%s”与具体决策联系在一起。哪一个决策放在当时你会提出质疑？为什么？" % values[0][
                "zh"]})
    discussion.append({
        "en": "Open source communities such as openEuler and ISAs such as RISC-V change who can build a CPU. Does that weaken or strengthen the case for independent innovation?",
        "zh": "openEuler 这样的开源社区、RISC-V 这样的开放指令集，正在改变“谁能造 CPU”。这削弱还是强化了自主创新的必要性？"})
    discussion.append(
        {"en": "Pick one milestone from the timeline and argue whether it was technology-push or demand-pull.",
         "zh": "从时间线里挑一个里程碑，论证它更属于“技术推动”还是“需求牵引”。"})
    # 课后作业
    homework = [  # 三条作业
        {
            "en": "Write a 600-word timeline commentary covering three milestones, each with one technical and one social consequence.",
            "zh": "写一篇 600 字的时间线评述，覆盖三个里程碑，每个都要写出一个技术后果与一个社会后果。"},
        {
            "en": "Interview or research one local computing enterprise and map its products onto the “research → industry” chain in the document.",
            "zh": "调研一家本地计算相关企业，把它的产品对应到材料中的“科研 → 产业”链条上。"},
        {
            "en": "Implement a small program that stores the document's entities and relations as a graph, then answer two questions by traversal.",
            "zh": "写一个小程序，把材料中的实体与关系存成图，并用图遍历回答两个问题。"},
    ]  # 结束
    # 板书设计：用缩进树表达
    blackboard = {  # 板书
        "en": ["Timeline 1956 → today", "  1956 plan → 103 → 119", "  1975 phototypesetting → 1987 production",
               "  1978 Yinhe → 1992 Yinhe-II", "  2001 Loongson → domestic ecosystem",
               "  Supercomputers: Tianhe → TaihuLight",
               "Drivers: national need + independent innovation", "Evidence: people, machines, dates"],
        "zh": ["时间轴 1956 → 今天", "  1956 规划 → 103 机 → 119 机", "  1975 照排 → 1987 投产",
               "  1978 银河 → 1992 银河-II", "  2001 龙芯 → 国产化生态", "  超算：天河 → 太湖之光",
               "主线：国家需求 + 自主创新", "证据：人物、机器、年份"],
    }  # 结束
    # 45 分钟时间分配
    plan = [  # (分钟, 环节英, 中)
        (5, "Hook and timeline overview", "情境导入与时间轴总览"),
        (15, "People stories", "人物故事"),
        (12, "Technical knowledge points", "技术知识点"),
        (8, "Value mapping and discussion", "价值映射与讨论"),
        (5, "Summary and homework", "总结与作业布置"),
    ]  # 结束
    return {  # 返回案例
        "title_en": "Civic education case: China's computing journey",
        "title_zh": "课程思政案例：中国计算机事业的发展历程",
        "duration": duration,
        "generated_on": date.today().strftime("%Y-%m-%d"),
        "objectives": objectives,
        "intro": intro,
        "stories": stories,
        "knowledge": knowledge,
        "values": value_items,
        "discussion": discussion,
        "homework": homework,
        "blackboard": blackboard,
        "plan": [{"minutes": m, "en": en, "zh": zh} for m, en, zh in plan],
        "achievements": [{"name": a["name"], "name_en": a["name_en"], "count": a["count"],
                          "evidence": a.get("evidence", "")} for a in achievements[:5]],
        "sources": [{"sentence": r["index"], "score": r["score"], "text": r["text"]} for r in ranked[:6]],
    }  # 结束


def case_markdown(case, lang="en"):  # 案例导出 Markdown
    """把案例结构转成可下载的 Markdown 文本。"""
    zh = lang == "zh"  # 语言开关
    lines = []  # 缓冲
    lines.append("# " + (case["title_zh"] if zh else case["title_en"]))  # 标题
    lines.append("")  # 空行
    lines.append((("时长：" if zh else "Duration: ") + str(case["duration"]) + (" 分钟" if zh else " minutes")))  # 时长
    lines.append("")  # 空行
    lines.append("## " + ("教学目标" if zh else "Teaching objectives"))  # 目标
    for o in case["objectives"]:  # 遍历
        lines.append("- **" + (o["kind_zh"] if zh else o["kind_en"]) + "**: " + (o["zh"] if zh else o["en"]))  # 一条
    lines.append("")  # 空行
    lines.append("## " + ("背景导入" if zh else "Opening"))  # 导入
    lines.append(case["intro"]["zh"] if zh else case["intro"]["en"])  # 正文
    for ev in case["intro"]["evidence"]:  # 证据
        lines.append("> [" + str(ev["sentence"]) + "] " + ev["text"])  # 引用
    lines.append("")  # 空行
    lines.append("## " + ("人物故事" if zh else "People stories"))  # 故事
    for s in case["stories"]:  # 遍历
        lines.append("### " + (s["name"] if zh else s["name_en"]))  # 人名
        lines.append(s["desc_zh"] if zh else s["desc_en"])  # 简介
        for q in s["quotes"]:  # 引文
            lines.append("> [" + str(q["sentence"]) + "] " + q["text"])  # 引用
        if s["works"]:  # 关联成果
            joined = "、".join(s["works"]) if zh else ", ".join(s["works"])  # 连接符
            lines.append("- " + (("相关成果：" + joined) if zh else ("Related work: " + joined)))  # 一行
        lines.append("")  # 空行
    lines.append("## " + ("技术知识点" if zh else "Technical knowledge points"))  # 知识点
    for k in case["knowledge"]:  # 遍历
        lines.append("- " + (k["zh"] if zh else k["en"]))  # 一条
    lines.append("")  # 空行
    lines.append("## " + ("价值映射" if zh else "Value mapping"))  # 价值
    for v in case["values"]:  # 遍历
        lines.append("### " + (v["zh"] if zh else v["en"]))  # 小标题
        lines.append(v["why_zh"] if zh else v["why_en"])  # 解释
        for ev in v["evidence"]:  # 证据
            lines.append("> [" + str(ev["sentence"]) + "] " + ev["text"])  # 引用
        lines.append("")  # 空行
    lines.append("## " + ("课堂讨论题" if zh else "Discussion questions"))  # 讨论
    for i, q in enumerate(case["discussion"], start=1):  # 遍历
        lines.append(str(i) + ". " + (q["zh"] if zh else q["en"]))  # 一条
    lines.append("")  # 空行
    lines.append("## " + ("课后作业" if zh else "Homework"))  # 作业
    for i, h in enumerate(case["homework"], start=1):  # 遍历
        lines.append(str(i) + ". " + (h["zh"] if zh else h["en"]))  # 一条
    lines.append("")  # 空行
    lines.append("## " + ("板书设计" if zh else "Blackboard design"))  # 板书
    for row in (case["blackboard"]["zh"] if zh else case["blackboard"]["en"]):  # 遍历
        lines.append("- `" + row + "`")  # 等宽呈现
    lines.append("")  # 空行
    lines.append("## " + ("时间分配" if zh else "Time plan"))  # 时间
    for p in case["plan"]:  # 遍历
        lines.append("- " + str(p["minutes"]) + (" 分钟 · " if zh else " min · ") + (p["zh"] if zh else p["en"]))  # 一条
    lines.append("")  # 空行
    lines.append("---")  # 分隔
    lines.append((
        "> 所有结论对应的句子编号均来自原文，可逐条核对。" if zh else "> Every claim cites a sentence number from the source document."))  # 说明
    return "\n".join(lines)  # 返回


# ---------------------------------------------------------------------------
# 七、总分析函数与缓存
# ---------------------------------------------------------------------------
_CACHE = {}  # 文本指纹 → 分析结果
_CACHE_LOCK = threading.Lock()  # 缓存锁


def analyze_document(text, title=""):  # 主分析入口
    """返回完整挖掘报告：实体、关系、时间线、主题聚类、关键词、价值映射、统计。"""
    raw = (text or "").strip()  # 去空白
    lines = raw.split("\n")  # 按行拆分
    doc_title = title.strip() or _guess_title(raw)  # 标题：优先用调用方给的
    body = raw  # 正文（高亮偏移量以它为准）
    if len(lines) > 1 and lines[0].strip() == doc_title:  # 第一行就是标题
        body = "\n".join(lines[1:]).strip()  # 去掉标题行，避免它与首句粘在一起
    sentence_list = split_sentences(body)  # 切句（中英文都支持）
    entities, highlights = detect_entities(body)  # 实体与高亮
    relations = extract_relations(body, entities, sentence_list)  # 关系
    timeline = build_timeline(entities, sentence_list)  # 时间线
    topics = build_topics(sentence_list, k=4)  # 主题聚类
    ranked = rank_sentences(sentence_list, entities)  # 句子打分
    keywords = keyword_table(sentence_list)  # 关键词
    values = value_mapping(sentence_list, ranked, entities)  # 价值映射
    counts = {}  # 类型计数
    for e in entities:  # 遍历实体
        counts[e["type"]] = counts.get(e["type"], 0) + 1  # 累加（按不同实体计）
    type_summary = [{"id": t, "en": ENTITY_TYPES[t][0], "zh": ENTITY_TYPES[t][1],  # 类型汇总
                     "color": ENTITY_TYPES[t][2], "count": counts.get(t, 0)}  # 数量
                    for t in ENTITY_TYPES]  # 遍历
    bundle = {  # 组装
        "title": doc_title,  # 标题
        "text": body,  # 正文（前端用它做实体高亮）
        "chars": len(body),  # 字符数
        "sentence_count": len(sentence_list),  # 句数
        "entities": entities,  # 实体
        "highlights": highlights[:400],  # 高亮区间（限制数量）
        "relations": relations,  # 关系
        "timeline": timeline,  # 时间线
        "topics": topics,  # 聚类
        "keywords": keywords,  # 关键词
        "ranked": ranked,  # 句子打分
        "values": values,  # 价值映射
        "type_summary": type_summary,  # 类型统计
        "stats": {  # 统计
            "persons": counts.get("person", 0),  # 人物数
            "orgs": counts.get("org", 0),  # 机构数
            "events": counts.get("event", 0),  # 事件数
            "years": counts.get("year", 0),  # 年份数
            "achievements": counts.get("achievement", 0),  # 成果数
            "relations": len(relations),  # 关系数
            "clusters": topics.get("k", 0),  # 簇数
            "top_value_en": values[0]["en"] if values else "",  # 最突出价值
            "top_value_zh": values[0]["zh"] if values else "",  # 最突出价值（中）
        },  # 结束
        "sentences": sentence_list,  # 句子原文
    }  # 结束
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()  # 指纹
    bundle["digest"] = digest  # 写入
    return bundle  # 返回


def _guess_title(text):  # 猜标题
    """取第一行作为标题（若过长则截断），否则用默认标题。"""
    first = (text or "").strip().split("\n")[0].strip()  # 第一行
    if first and len(first) <= 40 and not first.endswith("。"):  # 像标题
        return first  # 返回
    return SAMPLE_TITLE  # 默认


def public_view(bundle):  # 生成可序列化视图
    """保留前端需要的字段；ranked 的 text 截断以减小体积。"""
    out = dict(bundle)  # 浅拷贝
    out["ranked"] = [{"index": r["index"], "score": r["score"], "textrank": r["textrank"],  # 只保留必要字段
                      "entities": r["entities"], "text": r["text"][:200]} for r in bundle["ranked"][:40]]  # 截断
    out["sentences"] = [s[:200] for s in bundle["sentences"][:80]]  # 截断
    return out  # 返回


def _store():  # 取数据仓库
    """从 Flask 应用扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 当前用户
    """游客可分析，历史与审计只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 令牌
    return _store().get_session_user(token) if token else None  # 查询


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------
@bp.get("/engine/document/sample")  # 内置史料
def document_sample():  # 视图
    """返回内置的中国计算机发展史文档与基本统计。"""
    sentences = split_sentences(SAMPLE_DOC)  # 句数
    return jsonify({"ok": True, "data": {  # 统一响应
        "title": SAMPLE_TITLE,  # 标题
        "text": SAMPLE_DOC,  # 正文
        "chars": len(SAMPLE_DOC),  # 字符数
        "sentences": len(sentences),  # 句数
    }})  # 结束


@bp.post("/engine/analyze")  # 文本挖掘
def analyze():  # 视图
    """接收 {text}，返回实体、关系、时间线、主题与价值映射；登录用户保存历史。"""
    data = request.get_json(silent=True) or {}  # 解析
    text = (data.get("text") or "").strip()  # 正文
    if len(text) < 100:  # 太短
        return jsonify({"ok": False, "error": "Please paste at least 100 characters of text."}), 400  # 400
    if len(text) > 60000:  # 太长
        return jsonify({"ok": False, "error": "Document is too long (limit 60000 characters)."}), 413  # 413
    bundle = analyze_document(text, (data.get("title") or "").strip())  # 分析
    with _CACHE_LOCK:  # 加锁写缓存
        if len(_CACHE) >= 6:  # 限制数量
            for key in list(_CACHE.keys())[:2]:  # 删除最早两个
                _CACHE.pop(key, None)  # 删除
        _CACHE[bundle["digest"]] = bundle  # 写入
    user = _current_user()  # 用户
    if user:  # 登录用户写记录
        _store().add_record(user["id"], "civic_analysis", {  # 业务记录
            "title": bundle["title"], "chars": bundle["chars"],  # 标题与字符数
            "persons": bundle["stats"]["persons"], "events": bundle["stats"]["events"],  # 统计
            "digest": bundle["digest"], "text": text[:20000],  # 指纹与正文
        })  # 结束
        _store().log(user["username"], "civic_analyze",
                     {"chars": bundle["chars"], "relations": len(bundle["relations"])})  # 审计
    return jsonify({"ok": True, "data": public_view(bundle)})  # 返回


@bp.post("/engine/case")  # 生成教学案例
def generate_case():  # 视图
    """接收 {text 或 digest, duration}，返回 45 分钟课程思政案例与 Markdown。"""
    data = request.get_json(silent=True) or {}  # 解析
    digest = (data.get("digest") or "").strip()  # 指纹
    bundle = None  # 缓存结果
    with _CACHE_LOCK:  # 加锁读
        bundle = _CACHE.get(digest) if digest else None  # 查找
    if bundle is None:  # 缓存未命中
        text = (data.get("text") or "").strip()  # 正文
        if len(text) < 100:  # 没有足够文本
            return jsonify({"ok": False, "error": "Analyze a document first, or send the text."}), 400  # 400
        bundle = analyze_document(text, (data.get("title") or "").strip())  # 现场分析
        with _CACHE_LOCK:  # 写缓存
            _CACHE[bundle["digest"]] = bundle  # 保存
    duration = int(data.get("duration", 45) or 45)  # 时长
    duration = max(20, min(90, duration))  # 限制 20~90 分钟
    case = build_case(bundle, duration)  # 生成案例
    case["md_en"] = case_markdown(case, "en")  # 英文 Markdown
    case["md_zh"] = case_markdown(case, "zh")  # 中文 Markdown
    case["digest"] = bundle["digest"]  # 指纹
    user = _current_user()  # 用户
    if user:  # 登录用户保存
        _store().add_record(user["id"], "civic_case", {  # 记录
            "title": case["title_zh"], "duration": duration,  # 基本信息
            "values": [v["zh"] for v in case["values"]],  # 价值点
            "digest": bundle["digest"], "md_zh": case["md_zh"][:20000],  # Markdown
        })  # 结束
        _store().log(user["username"], "civic_case", {"duration": duration, "values": len(case["values"])})  # 审计
    return jsonify({"ok": True, "data": case})  # 返回


@bp.get("/engine/cases")  # 我的案例历史
def list_cases():  # 视图
    """返回当前用户保存过的教学案例（新的在前）。"""
    user = _current_user()  # 用户
    if not user:  # 未登录
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="civic_case", limit=20)  # 查询
    items = []  # 结果
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 负载
        items.append({"id": r["id"], "created_at": r["created_at"],  # id 与时间
                      "title": payload.get("title", ""), "duration": payload.get("duration", 45),  # 标题与时长
                      "values": payload.get("values", []), "digest": payload.get("digest", ""),  # 价值点与指纹
                      "md_zh": payload.get("md_zh", "")})  # Markdown
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
