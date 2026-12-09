# -*- coding: utf-8 -*-
"""domain/engine.py —— “简历筛选与面试模拟官”的业务内核。

本项目的 AI 定位（《人工智能导论》期末实践 24）：
1. 信息抽取：从 JD 与简历中抽取技能、学历、工作年限、项目段落、联系方式（正则 + 技能词表）；
2. TF-IDF + 余弦相似度：把 JD 与每份简历表示成 TF-IDF 向量，用余弦相似度衡量“语义匹配度”；
3. 多维评分（评分量规 rubric）：技能覆盖、经验年限、学历、项目厚度、语义相似五个维度加权成 0~100 分；
4. 决策树：用合成样本训练一棵 ID3 决策树，把五维分数映射成“强烈推荐 / 推荐 / 待定 / 不推荐”，
   并把树导出成 IF-THEN 规则，让推荐结论可解释；
5. 模板化 NLG：根据能力缺口生成 8 道面试题（技术 + 行为），并对候选人的回答按量规打 1~5 分、给出追问；
6. 评分卡汇总：把逐题得分聚合成技术/行为两个维度的面试评分卡与最终结论。

设计原则：
- 全部离线：技能词表、决策树训练样本、题目模板都内置，不调用任何大模型；
- 每个分数都能解释：维度分、缺失技能、命中关键词、决策树规则都直接展示给用户；
- 面试评分是“量规打分”，不是感觉打分：覆盖率、篇幅、结构词、量化证据四项加权。
"""

# 标准库：数学运算（余弦、log、开方）
import math
# 标准库：正则（技能词匹配、年限、学历、联系方式）
import re
# 标准库：固定种子随机（生成决策树训练样本）
import random
# Flask：蓝图、请求、JSON 响应、当前应用
from flask import Blueprint, request, jsonify, current_app

# 公共算法库：TF-IDF 训练与向量化、余弦相似度、分词、关键词抽取
from core.ai_logic import tfidf_fit, tfidf_vector, cosine, tokenize, extract_keywords
# 公共算法库：ID3 决策树训练、预测与规则导出
from core.mini_ai import decision_tree_fit, decision_tree_predict, tree_to_rules

# 蓝图对象：挂载到 /api 前缀下
bp = Blueprint("resume_screener_engine", __name__)

# ---------------------------------------------------------------------------
# 一、技能词表（70 项，含中英别名）
# ---------------------------------------------------------------------------
# 结构：技能 id -> {"en": 展示名, "zh": 展示名, "aliases": 可匹配的写法列表}
# 别名同时覆盖缩写与中文说法，保证同一技能不会因为写法不同而漏检。

SKILLS = {
    "python": {"en": "Python", "zh": "Python", "aliases": ["python", "py3"]},
    "java": {"en": "Java", "zh": "Java", "aliases": ["java", "jdk"]},
    "javascript": {"en": "JavaScript", "zh": "JavaScript", "aliases": ["javascript", "js", "es6"]},
    "typescript": {"en": "TypeScript", "zh": "TypeScript", "aliases": ["typescript", "ts"]},
    "go": {"en": "Go", "zh": "Go", "aliases": ["golang", "go lang"]},
    "cpp": {"en": "C++", "zh": "C++", "aliases": ["c++", "cpp"]},
    "csharp": {"en": "C#", "zh": "C#", "aliases": ["c#", "csharp", ".net"]},
    "rust": {"en": "Rust", "zh": "Rust", "aliases": ["rust"]},
    "sql": {"en": "SQL", "zh": "SQL", "aliases": ["sql", "mysql", "postgres", "oracle"]},
    "nosql": {"en": "NoSQL", "zh": "NoSQL", "aliases": ["nosql", "mongodb", "redis", "hbase"]},
    "react": {"en": "React", "zh": "React", "aliases": ["react", "reactjs"]},
    "vue": {"en": "Vue", "zh": "Vue", "aliases": ["vue", "vue3", "vue.js"]},
    "angular": {"en": "Angular", "zh": "Angular", "aliases": ["angular"]},
    "node": {"en": "Node.js", "zh": "Node.js", "aliases": ["node", "nodejs", "node.js", "express"]},
    "spring": {"en": "Spring", "zh": "Spring", "aliases": ["spring", "springboot", "spring boot"]},
    "django": {"en": "Django", "zh": "Django", "aliases": ["django", "flask", "fastapi"]},
    "html": {"en": "HTML/CSS", "zh": "HTML/CSS", "aliases": ["html", "css", "flex", "sass"]},
    "flutter": {"en": "Flutter", "zh": "Flutter", "aliases": ["flutter", "dart"]},
    "android": {"en": "Android", "zh": "Android", "aliases": ["android", "kotlin"]},
    "ios": {"en": "iOS", "zh": "iOS", "aliases": ["ios", "swift", "objective-c"]},
    "machine_learning": {"en": "Machine learning", "zh": "机器学习",
                         "aliases": ["machine learning", "机器学习", "ml", "sklearn", "scikit-learn"]},
    "deep_learning": {"en": "Deep learning", "zh": "深度学习",
                      "aliases": ["deep learning", "深度学习", "cnn", "rnn", "transformer"]},
    "pytorch": {"en": "PyTorch", "zh": "PyTorch", "aliases": ["pytorch", "torch"]},
    "tensorflow": {"en": "TensorFlow", "zh": "TensorFlow", "aliases": ["tensorflow", "keras"]},
    "nlp": {"en": "NLP", "zh": "自然语言处理", "aliases": ["nlp", "自然语言处理", "llm", "大模型", "bert"]},
    "cv": {"en": "Computer vision", "zh": "计算机视觉",
           "aliases": ["computer vision", "计算机视觉", "opencv", "图像识别"]},
    "data_analysis": {"en": "Data analysis", "zh": "数据分析",
                      "aliases": ["data analysis", "数据分析", "pandas", "numpy"]},
    "data_engineering": {"en": "Data engineering", "zh": "数据工程",
                         "aliases": ["etl", "数据仓库", "data warehouse", "spark", "flink"]},
    "statistics": {"en": "Statistics", "zh": "统计与建模",
                   "aliases": ["statistics", "统计学", "a/b test", "ab test", "假设检验"]},
    "visualization": {"en": "Visualisation", "zh": "数据可视化",
                      "aliases": ["tableau", "power bi", "可视化", "echarts", "matplotlib"]},
    "docker": {"en": "Docker", "zh": "Docker", "aliases": ["docker", "容器"]},
    "kubernetes": {"en": "Kubernetes", "zh": "Kubernetes", "aliases": ["kubernetes", "k8s", "k8S"]},
    "cicd": {"en": "CI/CD", "zh": "CI/CD", "aliases": ["ci/cd", "jenkins", "gitlab ci", "github actions", "流水线"]},
    "linux": {"en": "Linux", "zh": "Linux", "aliases": ["linux", "unix", "shell", "bash"]},
    "aws": {"en": "AWS", "zh": "AWS 云", "aliases": ["aws", "ec2", "s3"]},
    "aliyun": {"en": "Aliyun", "zh": "阿里云", "aliases": ["aliyun", "阿里云", "腾讯云", "azure"]},
    "git": {"en": "Git", "zh": "Git", "aliases": ["git", "github", "gitlab"]},
    "testing": {"en": "Automated testing", "zh": "自动化测试",
                "aliases": ["unit test", "pytest", "jest", "testing", "test-driven", "自动化测试", "单元测试"]},
    "microservice": {"en": "Microservices", "zh": "微服务", "aliases": ["microservice", "微服务", "grpc", "rpc"]},
    "api_design": {"en": "API design", "zh": "接口设计",
                   "aliases": ["rest", "restful", "rest api", "api design", "接口设计"]},
    "product": {"en": "Product thinking", "zh": "产品思维", "aliases": ["产品设计", "需求分析", "product", "prd"]},
    "agile": {"en": "Agile / Scrum", "zh": "敏捷开发", "aliases": ["agile", "scrum", "敏捷", "迭代"]},
    "communication": {"en": "Communication", "zh": "沟通协作",
                      "aliases": ["沟通", "协作", "communication", "cross-team"]},
    "leadership": {"en": "Leadership", "zh": "团队管理", "aliases": ["lead", "管理团队", "team lead", "带团队"]},
    "security": {"en": "Security", "zh": "安全", "aliases": ["security", "安全", "加密", "oauth", "渗透"]},
    "performance": {"en": "Performance tuning", "zh": "性能优化",
                    "aliases": ["性能优化", "performance", "压测", "latency"]},
    "bigdata": {"en": "Big data", "zh": "大数据", "aliases": ["hadoop", "hive", "大数据", "kafka"]},
    "blockchain": {"en": "Blockchain", "zh": "区块链", "aliases": ["blockchain", "区块链", "solidity"]},
    "iot": {"en": "IoT", "zh": "物联网", "aliases": ["iot", "物联网", "嵌入式", "embedded"]},
    "figma": {"en": "Figma", "zh": "Figma", "aliases": ["figma", "sketch", "交互设计"]},
    "excel": {"en": "Excel", "zh": "Excel", "aliases": ["excel", "vlookup", "数据透视"]},
    "writing": {"en": "Technical writing", "zh": "技术写作", "aliases": ["技术文档", "documentation", "writing"]},
}

# 学历等级：等级越高代表学历越高；用于与 JD 要求比较
DEGREES = [
    {"id": "phd", "rank": 5, "en": "PhD", "zh": "博士", "aliases": ["博士", "phd", "doctorate", "doctor"]},
    {"id": "master", "rank": 4, "en": "Master", "zh": "硕士", "aliases": ["硕士", "研究生", "master", "msc", "m.s."]},
    {"id": "bachelor", "rank": 3, "en": "Bachelor", "zh": "本科",
     "aliases": ["本科", "学士", "bachelor", "b.sc", "b.s."]},
    {"id": "college", "rank": 2, "en": "College diploma", "zh": "大专",
     "aliases": ["大专", "专科", "college", "associate degree"]},
    {"id": "highschool", "rank": 1, "en": "High school", "zh": "高中/中专",
     "aliases": ["高中", "中专", "high school", "vocational"]},
]

# 学历 id -> 元信息，便于 O(1) 查询
DEGREE_BY_ID = {d["id"]: d for d in DEGREES}

# 推荐结论的四档标签（决策树的类别）
RECOMMENDATIONS = {
    "strong_yes": {"en": "Strong yes", "zh": "强烈推荐"},
    "yes": {"en": "Yes", "zh": "推荐"},
    "maybe": {"en": "Maybe", "zh": "待定"},
    "no": {"en": "No", "zh": "不推荐"},
}

# 五个评分维度的展示名（前端柱状图与详情页共用）
DIMENSIONS = [
    {"id": "skills", "en": "Skill match", "zh": "技能匹配"},
    {"id": "experience", "en": "Experience", "zh": "经验年限"},
    {"id": "education", "en": "Education", "zh": "学历"},
    {"id": "projects", "en": "Project depth", "zh": "项目厚度"},
    {"id": "semantic", "en": "Semantic fit", "zh": "语义相似"},
]

# 维度权重：技能最重要，语义相似作为整体兜底
WEIGHTS = {"skills": 0.35, "experience": 0.22, "education": 0.13, "projects": 0.15, "semantic": 0.15}


# ---------------------------------------------------------------------------
# 二、文本处理工具
# ---------------------------------------------------------------------------


def _alias_pattern(alias):
    """把别名编译成正则：英文加词边界，中文直接子串匹配。"""
    # 含中文的别名不需要词边界
    if re.search(r"[\u4e00-\u9fff]", alias):
        # 直接转义
        return re.compile(re.escape(alias.lower()))
    # 英文别名：前后不能紧跟字母/数字（避免 "go" 命中 "google"），但允许句号、逗号等标点
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(alias.lower()) + r"(?![a-z0-9+#])")


# 预编译所有技能别名的正则，避免每次分析都重新编译（模块加载时执行一次）
SKILL_PATTERNS = {sid: [_alias_pattern(a) for a in meta["aliases"]] for sid, meta in SKILLS.items()}

# 预编译学历别名的正则
DEGREE_PATTERNS = {d["id"]: [_alias_pattern(a) for a in d["aliases"]] for d in DEGREES}


def extract_skills(text):
    """抽取文本中出现的技能 id 列表（按词表顺序，保持稳定）。"""
    # 统一小写
    lowered = (text or "").lower()
    # 命中的技能
    found = []
    # 遍历技能表
    for sid, patterns in SKILL_PATTERNS.items():
        # 任一别名命中即视为具备该技能
        if any(p.search(lowered) for p in patterns):
            # 记录
            found.append(sid)
    # 返回
    return found


def extract_degree(text):
    """抽取最高学历，返回学历 id（找不到返回 None）。"""
    # 小写
    lowered = (text or "").lower()
    # 记录命中的最高等级
    best = None
    # 遍历学历表
    for degree in DEGREES:
        # 命中别名
        if any(p.search(lowered) for p in DEGREE_PATTERNS[degree["id"]]):
            # 取等级更高者
            if best is None or degree["rank"] > best["rank"]:
                # 记录
                best = degree
    # 返回 id
    return best["id"] if best else None


def extract_years(text):
    """抽取工作年限：取显式“N 年/ years”与日期区间估算的最大值。"""
    # 小写文本
    lowered = (text or "").lower()
    # 所有显式年限
    explicit = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:年|years?|yrs?)", lowered)]
    # 取最大值
    best = max(explicit) if explicit else 0.0
    # 日期区间：2020-2023 / 2019.07-2021.09
    for start, end in re.findall(r"(20\d{2})[./年-]?\d{0,2}\s*[-–~至]\s*(20\d{2})", lowered):
        # 年份差
        span = float(int(end) - int(start))
        # 合法区间才计入
        if 0 <= span <= 15:
            # 更新最大值
            best = max(best, span)
    # “应届 / fresh graduate”视为 0 年，不再额外处理
    return round(best, 1)


def extract_contact(text):
    """抽取邮箱与电话（用于列表展示，不参与评分）。"""
    # 邮箱正则
    email = re.search(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", (text or "").lower())
    # 手机号：11 位大陆号码
    phone = re.search(r"1[3-9]\d{9}", text or "")
    # 返回
    return (email.group(0) if email else ""), (phone.group(0) if phone else "")


def extract_projects(text):
    """抽取项目段落：包含“项目 / project / 系统 / platform”且有一定长度的行。"""
    # 结果
    projects = []
    # 逐行扫描
    for raw in (text or "").splitlines():
        # 去空白
        line = raw.strip(" \t-•·*#")
        # 去掉项目符号后太短的行不作为项目
        if len(line) < 8:
            # 跳过
            continue
        # 小写
        lower = line.lower()
        # 关键词判断
        if ("项目" in line or "project" in lower or "系统" in line or "platform" in lower):
            # 截断过长的一行
            projects.append(line[:180])
    # 去重保序
    seen = set()
    # 结果容器
    unique = []
    # 遍历
    for item in projects:
        # 已存在
        if item in seen:
            # 跳过
            continue
        # 记录
        seen.add(item)
        # 加入
        unique.append(item)
    # 最多返回 6 条
    return unique[:6]


def extract_name(text, fallback):
    """抽取姓名：优先“姓名：X”，否则取第一行较短的中文/英文名。"""
    # 显式字段：只取第一段非空白字符，避免把后面的“学历/工作年限”一起吞进来
    match = re.search(r"(?:姓名|name)\s*[:：]\s*([^\s，,。;；:：]{2,20})", text or "", re.I)
    # 命中直接返回
    if match:
        # 去空白
        return match.group(1).strip()
    # 首行
    first = ((text or "").strip().splitlines() or [""])[0].strip()
    # 首行是姓名样式（2~20 字，且不含 @ 与数字）
    if 2 <= len(first) <= 20 and "@" not in first and not re.search(r"\d{5,}", first):
        # 返回首行
        return first
    # 回退到调用方给的名字
    return fallback


def parse_job(jd):
    """解析 JD：必需技能、学历要求、年限要求、关键词与拆分后的词项。"""
    # JD 文本
    text = jd or ""
    # 小写
    lowered = text.lower()
    # JD 中出现的技能
    skills = extract_skills(text)
    # 技能权重：出现次数 + 1，出现越频繁越重要
    weights = {}
    # 遍历技能
    for sid in skills:
        # 统计别名出现次数
        count = sum(len(p.findall(lowered)) for p in SKILL_PATTERNS[sid])
        # 权重 = 次数 + 1（至少 1）
        weights[sid] = float(count) + 1.0
    # 学历要求：默认本科
    degree_req = "bachelor"
    # 依次尝试更高学历
    for did in ("phd", "master", "bachelor", "college"):
        # 命中即采用（从高到低，取最高要求）
        if any(p.search(lowered) for p in DEGREE_PATTERNS[did]):
            # 记录
            degree_req = did
            # 结束
            break
    # 年限要求：默认 2 年
    years_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:年|years?|yrs?)", lowered)
    # 解析年限
    years_req = float(years_match.group(1)) if years_match else 2.0
    # 年限上限保护
    years_req = max(0.5, min(15.0, years_req))
    # JD 关键词（用于界面展示与面试题上下文）
    keywords = [w for w, _ in extract_keywords(text, 10)]
    # 返回解析结果
    return {
        "skills": skills,
        "weights": weights,
        "degree_req": degree_req,
        "degree_req_en": DEGREE_BY_ID[degree_req]["en"],
        "degree_req_zh": DEGREE_BY_ID[degree_req]["zh"],
        "years_req": round(years_req, 1),
        "keywords": keywords,
        "tokens": tokenize(text),
    }


def parse_resume(text, fallback_name):
    """解析一份简历，返回结构化的候选人画像。"""
    # 文本容错
    text = text or ""
    # 技能
    skills = extract_skills(text)
    # 学历
    degree = extract_degree(text)
    # 年限
    years = extract_years(text)
    # 项目
    projects = extract_projects(text)
    # 联系方式
    email, phone = extract_contact(text)
    # 姓名
    name = extract_name(text, fallback_name)
    # 返回画像
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "skills": skills,
        "degree": degree,
        "degree_en": DEGREE_BY_ID[degree]["en"] if degree else "",
        "degree_zh": DEGREE_BY_ID[degree]["zh"] if degree else "",
        "degree_rank": DEGREE_BY_ID[degree]["rank"] if degree else 0,
        "years": years,
        "projects": projects,
        "project_count": len(projects),
        "text_length": len(text),
    }


# ---------------------------------------------------------------------------
# 三、决策树：把五维分数映射成推荐结论
# ---------------------------------------------------------------------------


def _label_rule(features):
    """合成训练标签的“真实规则”，用于生成训练样本（也是业务口径）。"""
    # 解包五维分数（0~1）
    skills, exp, edu, proj, semantic = features
    # 加权总分
    total = sum(features[i] * WEIGHTS[list(WEIGHTS.keys())[i]] for i in range(5))
    # 技能强且总分高
    if total >= 0.78 and skills >= 0.68:
        # 强烈推荐
        return "strong_yes"
    # 总分较高
    if total >= 0.64:
        # 推荐
        return "yes"
    # 总分中等
    if total >= 0.48:
        # 待定
        return "maybe"
    # 其余不推荐
    return "no"


def train_decision_tree():
    """用固定种子的合成样本训练决策树，返回 (树, 规则列表)。"""
    # 固定随机种子，保证每次启动得到同一棵树
    rnd = random.Random(20261208)
    # 样本特征
    rows = []
    # 样本标签
    labels = []
    # 生成 800 条样本，覆盖五维空间的各类组合
    for _ in range(800):
        # 五维随机分数：量化到 0.1 步长，使决策树阈值与业务口径对齐、结果可复现
        features = [round(rnd.random(), 1) for _ in range(5)]
        # 记录
        rows.append(features)
        # 记录标签
        labels.append(_label_rule(features))
    # 训练深度 6 的树：量化特征下能较准确还原业务口径
    tree = decision_tree_fit(rows, labels, feature_names=[d["id"] for d in DIMENSIONS], max_depth=6, min_samples=4)
    # 导出规则（最多 10 条，界面展示）
    rules = tree_to_rules(tree)[:10]
    # 返回
    return tree, rules


# 模块加载时训练一次（毫秒级），后续复用
TREE, TREE_RULES = train_decision_tree()


def _tree_path(tree, features, names):
    """沿决策树走到叶子，返回可读的判定路径（用于解释推荐结论）。

    names 传入维度 id 列表；返回 [{dim, op, value}] 这种结构化条件，
    让前端可以按当前语言渲染维度名称（双语界面需要）。
    """
    # 当前节点
    node = tree
    # 路径条件
    path = []
    # 最多下降 10 层，防止异常数据导致死循环
    for _ in range(10):
        # 叶子则结束
        if node.get("leaf"):
            # 跳出
            break
        # 特征下标
        idx = node["feature_index"]
        # 阈值
        threshold = node["threshold"]
        # 取值
        value = features[idx]
        # 条件成立走左分支
        if value <= threshold:
            # 记录条件（小于等于）
            path.append({"dim": names[idx], "op": "<=", "value": round(threshold, 2)})
            # 走左
            node = node["left"]
        else:
            # 记录条件（大于）
            path.append({"dim": names[idx], "op": ">", "value": round(threshold, 2)})
            # 走右
            node = node["right"]
    # 返回路径
    return path


# ---------------------------------------------------------------------------
# 四、筛选打分
# ---------------------------------------------------------------------------


def score_candidate(profile, job, resume_text, jd_vector, model):
    """计算单个候选人的五维得分、缺口与推荐结论。"""
    # —— 维度一：技能覆盖（按 JD 中的技能权重加权）——
    required = job["skills"]
    # 必需要权重
    weights = job["weights"]
    # 命中技能
    matched = [s for s in required if s in profile["skills"]]
    # 缺失技能
    missing = [s for s in required if s not in profile["skills"]]
    # 权重总和
    total_weight = sum(weights.get(s, 1.0) for s in required) or 1.0
    # 命中权重
    hit_weight = sum(weights.get(s, 1.0) for s in matched)
    # 覆盖率 0~1
    skills_score = hit_weight / total_weight if required else 0.45
    # 没有识别到必需技能时，用“简历技能数量”做一个温和的兜底
    if not required:
        # 技能越多越接近 1（6 个封顶）
        skills_score = min(1.0, len(profile["skills"]) / 6.0)

    # —— 维度二：经验年限 ——
    # 年限比值
    ratio = profile["years"] / job["years_req"] if job["years_req"] > 0 else 0.0
    # 年限分：达到要求即满分，项目数量补 20%
    experience_score = 0.8 * min(1.0, ratio) + 0.2 * min(1.0, profile["project_count"] / 3.0)

    # —— 维度三：学历 ——
    # 要求等级
    need_rank = DEGREE_BY_ID[job["degree_req"]]["rank"]
    # 候选人等级
    have_rank = profile["degree_rank"]
    # 无学历信息给 0.5（中性，不惩罚）
    if have_rank == 0:
        # 中性分
        education_score = 0.5
    else:
        # 达到要求
        if have_rank >= need_rank:
            # 满分
            education_score = 1.0
        else:
            # 每差一级扣 25%
            education_score = max(0.15, 1.0 - 0.25 * (need_rank - have_rank))

    # —— 维度四：项目厚度 ——
    # 项目段落合并成一段文本
    project_text = " ".join(profile["projects"]).lower()
    # 项目里体现出的必需技能
    project_skills = [s for s in required if s in extract_skills(project_text)]
    # 项目层面的技能覆盖
    project_coverage = (len(project_skills) / float(len(required))) if required else 0.0
    # 数量 + 覆盖各占一半
    projects_score = 0.55 * min(1.0, profile["project_count"] / 3.0) + 0.45 * project_coverage

    # —— 维度五：TF-IDF 余弦语义相似 ——
    # 简历向量
    resume_vector = tfidf_vector(model, resume_text)
    # 余弦相似度
    semantic = cosine(jd_vector, resume_vector)
    # 余弦值通常在 0~0.6，做一次线性拉伸便于阅读
    semantic_score = min(1.0, semantic / 0.55) if semantic > 0 else 0.0

    # 五维分数（0~1，保留三位小数）
    features = [round(skills_score, 3), round(experience_score, 3), round(education_score, 3),
                round(projects_score, 3), round(semantic_score, 3)]
    # 加权总分（0~100）
    total = sum(features[i] * WEIGHTS[d["id"]] for i, d in enumerate(DIMENSIONS)) * 100.0
    # 决策树输入：与训练时保持同样的 0.1 量化，保证阈值口径一致
    tree_features = [round(f, 1) for f in features]
    # 决策树预测（作为“第二意见”，并在详情里给出判定路径）
    tree_label = decision_tree_predict(TREE, tree_features)
    # 规则口径的推荐结论：与总分阈值一致，保证界面数字自洽
    band_label = _label_rule(features)
    # 可读判定路径（维度 id，前端按语言渲染名称）
    path = _tree_path(TREE, tree_features, [d["id"] for d in DIMENSIONS])
    # 缺口：缺失技能（按 JD 权重降序）
    missing_sorted = sorted(missing, key=lambda s: weights.get(s, 1.0), reverse=True)
    # 弱维度：低于 0.5 的维度
    weak_dims = [d for i, d in enumerate(DIMENSIONS) if features[i] < 0.5]
    # 返回
    return {
        "scores": {
            "skills": features[0],
            "experience": features[1],
            "education": features[2],
            "projects": features[3],
            "semantic": features[4],
            "total": round(total, 1),
        },
        "matched_skills": matched,
        "missing_skills": missing_sorted,
        "weak_dimensions": [w["id"] for w in weak_dims],
        "cosine": round(semantic, 4),
        "recommendation": band_label,
        "recommendation_en": RECOMMENDATIONS[band_label]["en"],
        "recommendation_zh": RECOMMENDATIONS[band_label]["zh"],
        "tree_recommendation": tree_label,
        "tree_recommendation_en": RECOMMENDATIONS[tree_label]["en"],
        "tree_recommendation_zh": RECOMMENDATIONS[tree_label]["zh"],
        "tree_agrees": tree_label == band_label,
        "tree_path": path,
    }


def build_highlights(profile, scored, job):
    """生成“亮点 + 短板”的中英短句，供列表与详情页展示。"""
    # 亮点列表
    highlights_en = []
    highlights_zh = []
    # 技能命中
    if scored["matched_skills"]:
        # 前三个技能
        names_en = [SKILLS[s]["en"] for s in scored["matched_skills"][:3]]
        names_zh = [SKILLS[s]["zh"] for s in scored["matched_skills"][:3]]
        # 英文句
        highlights_en.append("Covers %d of %d required skills (%s)." % (
            len(scored["matched_skills"]), len(job["skills"]), ", ".join(names_en)))
        # 中文句
        highlights_zh.append("命中 %d/%d 项必需技能（%s）。" % (
            len(scored["matched_skills"]), len(job["skills"]), "、".join(names_zh)))
    # 年限足够
    if profile["years"] >= job["years_req"]:
        # 英文
        highlights_en.append(
            "Experience %.1f years meets the %.1f-year requirement." % (profile["years"], job["years_req"]))
        # 中文
        highlights_zh.append("工作年限 %.1f 年，达到 JD 的 %.1f 年要求。" % (profile["years"], job["years_req"]))
    # 项目数量
    if profile["project_count"] >= 2:
        # 英文
        highlights_en.append("%d project descriptions found, enough to probe depth." % profile["project_count"])
        # 中文
        highlights_zh.append("简历中有 %d 段项目描述，可用于追问深度。" % profile["project_count"])
    # 没有亮点时给中性描述
    if not highlights_en:
        # 英文
        highlights_en.append("Profile is thin; rely on the interview to verify basics.")
        # 中文
        highlights_zh.append("画像信息偏少，需要靠面试确认基本功。")
    # 短板
    gaps_en = []
    gaps_zh = []
    # 缺失技能（前 4 个）
    if scored["missing_skills"]:
        # 英文技能名
        names_en = [SKILLS[s]["en"] for s in scored["missing_skills"][:4]]
        # 中文技能名
        names_zh = [SKILLS[s]["zh"] for s in scored["missing_skills"][:4]]
        # 英文
        gaps_en.append("Missing required skills: %s." % ", ".join(names_en))
        # 中文
        gaps_zh.append("缺少必需技能：%s。" % "、".join(names_zh))
    # 学历不足
    if profile["degree_rank"] and profile["degree_rank"] < DEGREE_BY_ID[job["degree_req"]]["rank"]:
        # 英文
        gaps_en.append("Education is below the %s requirement." % job["degree_req_en"])
        # 中文
        gaps_zh.append("学历低于 JD 的%s要求。" % job["degree_req_zh"])
    # 年限不足
    if profile["years"] < job["years_req"]:
        # 英文
        gaps_en.append("Experience %.1f years is below %.1f years." % (profile["years"], job["years_req"]))
        # 中文
        gaps_zh.append("工作年限 %.1f 年低于要求的 %.1f 年。" % (profile["years"], job["years_req"]))
    # 返回
    return highlights_en, highlights_zh, gaps_en, gaps_zh


def screen(jd, resumes):
    """筛选入口：解析 JD 与全部简历，返回排序结果与解释材料。"""
    # 解析 JD
    job = parse_job(jd)
    # 文档集合：JD 放第一位
    documents = [jd or ""] + [r.get("text") or "" for r in resumes]
    # 训练 TF-IDF（整个候选池共享同一词表与 IDF）
    model = tfidf_fit(documents)
    # JD 向量
    jd_vector = model["vectors"][0] if model["vectors"] else []
    # 候选人结果
    candidates = []
    # 遍历简历
    for idx, resume in enumerate(resumes):
        # 解析画像
        profile = parse_resume(resume.get("text") or "", resume.get("name") or ("Candidate %d" % (idx + 1)))
        # 打分
        scored = score_candidate(profile, job, resume.get("text") or "", jd_vector, model)
        # 亮点与短板
        hi_en, hi_zh, gap_en, gap_zh = build_highlights(profile, scored, job)
        # 技能展示名
        skill_names = [{"id": s, "en": SKILLS[s]["en"], "zh": SKILLS[s]["zh"]} for s in profile["skills"]]
        # 组装候选人
        candidates.append({
            "id": "c%d" % (idx + 1),
            "name": profile["name"],
            "email": profile["email"],
            "phone": profile["phone"],
            "years": profile["years"],
            "degree": profile["degree"],
            "degree_en": profile["degree_en"],
            "degree_zh": profile["degree_zh"],
            "skills": skill_names,
            "projects": profile["projects"],
            "project_count": profile["project_count"],
            "scores": scored["scores"],
            "matched_skills": [{"id": s, "en": SKILLS[s]["en"], "zh": SKILLS[s]["zh"]} for s in
                               scored["matched_skills"]],
            "missing_skills": [{"id": s, "en": SKILLS[s]["en"], "zh": SKILLS[s]["zh"]} for s in
                               scored["missing_skills"]],
            "weak_dimensions": scored["weak_dimensions"],
            "cosine": scored["cosine"],
            "recommendation": scored["recommendation"],
            "recommendation_en": scored["recommendation_en"],
            "recommendation_zh": scored["recommendation_zh"],
            "tree_recommendation": scored["tree_recommendation"],
            "tree_recommendation_en": scored["tree_recommendation_en"],
            "tree_recommendation_zh": scored["tree_recommendation_zh"],
            "tree_agrees": scored["tree_agrees"],
            "tree_path": scored["tree_path"],
            "highlights_en": hi_en,
            "highlights_zh": hi_zh,
            "gaps_en": gap_en,
            "gaps_zh": gap_zh,
        })
    # 按总分降序（同分按语义相似降序）
    candidates.sort(key=lambda c: (c["scores"]["total"], c["cosine"]), reverse=True)
    # 写入排名
    for rank, candidate in enumerate(candidates, start=1):
        # 排名从 1 开始
        candidate["rank"] = rank
    # 返回结果
    return {
        "jd": {
            "skills": [{"id": s, "en": SKILLS[s]["en"], "zh": SKILLS[s]["zh"], "weight": job["weights"].get(s, 1.0)} for
                       s in job["skills"]],
            "degree_req": job["degree_req"],
            "degree_req_en": job["degree_req_en"],
            "degree_req_zh": job["degree_req_zh"],
            "years_req": job["years_req"],
            "keywords": job["keywords"],
        },
        "candidates": candidates,
        "dimensions": DIMENSIONS,
        "weights": WEIGHTS,
        "tree_rules": TREE_RULES,
        "count": len(candidates),
        "summary_en": "%d resumes parsed, %d required skills detected in the JD. Ranking uses skill coverage, experience, education, project depth and TF-IDF cosine." % (
            len(candidates), len(job["skills"])),
        "summary_zh": "共解析 %d 份简历，从 JD 中识别出 %d 项必需技能。排序综合技能覆盖、经验年限、学历、项目厚度与 TF-IDF 余弦相似。" % (
            len(candidates), len(job["skills"])),
    }


# ---------------------------------------------------------------------------
# 五、面试题生成（按能力缺口）
# ---------------------------------------------------------------------------


def _skill_name(sid, lang):
    """技能双语名。"""
    # 未知技能直接返回 id
    return SKILLS.get(sid, {"en": sid, "zh": sid})[lang]


def generate_questions(jd, resume_text, candidate_name=""):
    """根据 JD 与简历的缺口生成 8 道面试题（5 技术 + 3 行为）。"""
    # 解析 JD
    job = parse_job(jd)
    # 解析简历
    profile = parse_resume(resume_text or "", candidate_name or "Candidate")
    # 命中技能
    matched = [s for s in job["skills"] if s in profile["skills"]]
    # 缺失技能（按权重降序）
    missing = sorted([s for s in job["skills"] if s not in profile["skills"]],
                     key=lambda s: job["weights"].get(s, 1.0), reverse=True)
    # 缺口列表：缺失技能 + 简历中已有但 JD 也要求的技能（深挖）
    gaps = missing[:4] + matched[:2]
    # 若缺口不足 4 个，用 JD 关键词或通用技能补足
    if len(gaps) < 4:
        # 补入 JD 技能或默认 python
        for sid in (job["skills"] + ["python", "communication", "testing"]):
            # 已存在则跳过
            if sid not in gaps:
                # 加入
                gaps.append(sid)
            # 够 4 个就停
            if len(gaps) >= 4:
                # 结束
                break
    # 题目容器
    questions = []
    # 领域描述（JD 关键词前三个）
    domain_en = ", ".join(job["keywords"][:3]) or "the product"
    # 中文领域描述
    domain_zh = "、".join(job["keywords"][:3]) or "该产品"
    # 第一题：深挖最强技能
    top = gaps[0]
    # 组装
    questions.append({
        "id": "q1",
        "type": "technical",
        "gap": _skill_name(top, "en"),
        "difficulty": "medium",
        "en": "Your resume mentions %s. Walk me through a concrete problem you solved with it: what was the constraint, what did you try, and how did you measure the result?" % _skill_name(
            top, "en"),
        "zh": "你的简历提到 %s。请讲一个用它解决的具体问题：当时的约束是什么、你尝试了哪些方案、最后如何衡量效果？" % _skill_name(
            top, "zh"),
        "expected": ["constraint", "trade-off", "measure", "result", "因为", "所以", "结果"],
        "followup_en": "You said %s - how would you explain that decision to a non-technical stakeholder?" % _skill_name(
            top, "en"),
        "followup_zh": "你提到 %s——如果向非技术同事解释这个决策，你会怎么说？" % _skill_name(top, "zh"),
        "why_en": "Verifies depth on the strongest claimed skill.",
        "why_zh": "验证简历里最强技能的真实深度。",
    })
    # 第二题：缺失技能的学习能力
    # 若没有缺失技能，用第二强技能替代
    learn = missing[0] if missing else gaps[1]
    # 组装
    questions.append({
        "id": "q2",
        "type": "technical",
        "gap": _skill_name(learn, "en"),
        "difficulty": "medium",
        "en": "The role requires %s and your resume does not show it. How would you become productive in it within two weeks, and what would you build to prove it?" % _skill_name(
            learn, "en"),
        "zh": "岗位要求 %s，但简历里没有体现。你打算如何在两周内上手？会做一个小项目来证明吗？" % _skill_name(learn, "zh"),
        "expected": ["plan", "practice", "project", "documentation", "计划", "练习", "文档"],
        "followup_en": "What is the first thing you would read or build, and why that first?",
        "followup_zh": "你会先读什么、先做什么，为什么是这个顺序？",
        "why_en": "Tests learning strategy rather than current knowledge.",
        "why_zh": "考察学习方法而不是现有知识。",
    })
    # 第三题：系统设计（结合 JD 领域）
    questions.append({
        "id": "q3",
        "type": "technical",
        "gap": "system design",
        "difficulty": "hard",
        "en": "Design a service for %s that handles 10x the current traffic. Cover the data model, the bottleneck you expect, and the failure mode you would monitor first." % domain_en,
        "zh": "为%s设计一个能承受当前 10 倍流量的服务：说明数据模型、你预期的瓶颈，以及最先监控的故障模式。" % domain_zh,
        "expected": ["data model", "bottleneck", "cache", "monitor", "数据模型", "瓶颈", "缓存", "监控"],
        "followup_en": "If the database becomes the bottleneck, what is your second step after adding an index?",
        "followup_zh": "如果数据库成为瓶颈，加索引之后的第二步是什么？",
        "why_en": "Checks whether the candidate can reason beyond their past project.",
        "why_zh": "考察候选人能否跳出既有项目做推理。",
    })
    # 第四题：调试与质量
    questions.append({
        "id": "q4",
        "type": "technical",
        "gap": "debugging",
        "difficulty": "medium",
        "en": "Tell me about the hardest bug you have fixed. How did you narrow the search space, and what test did you add so it cannot come back?",
        "zh": "讲一个你修过最难的 bug：你如何缩小排查范围？加了什么测试保证它不再复发？",
        "expected": ["root cause", "reproduce", "log", "test", "根因", "复现", "日志", "测试"],
        "followup_en": "What signal told you it was the root cause and not a symptom?",
        "followup_zh": "什么信号让你确认那是根因而不是表象？",
        "why_en": "Debugging discipline is the best predictor of engineering quality.",
        "why_zh": "调试纪律是工程质量最好的预测指标。",
    })
    # 第五题：JD 必备技能的证据
    # 取 JD 权重最高的技能
    key_skill = max(job["skills"], key=lambda s: job["weights"].get(s, 1.0)) if job["skills"] else gaps[0]
    # 组装
    questions.append({
        "id": "q5",
        "type": "technical",
        "gap": _skill_name(key_skill, "en"),
        "difficulty": "medium",
        "en": "The JD weights %s most heavily. Give me one number that proves your impact with it, and explain how that number was produced." % _skill_name(
            key_skill, "en"),
        "zh": "JD 中最看重 %s。请给我一个能证明你产出的数字，并说明这个数字是怎么统计出来的。" % _skill_name(key_skill,
                                                                                                          "zh"),
        "expected": ["metric", "impact", "ownership", "数字", "指标", "提升", "负责"],
        "followup_en": "What would have happened to that metric if you had done nothing?",
        "followup_zh": "如果你什么都不做，这个指标会怎样？",
        "why_en": "Separates real ownership from participation.",
        "why_zh": "区分“真正负责”和“只是参与”。",
    })
    # 第六题：跨团队冲突（行为）
    questions.append({
        "id": "q6",
        "type": "behavioral",
        "gap": "collaboration",
        "difficulty": "easy",
        "en": "Describe a disagreement with a teammate about a technical decision. What was your position, how did you resolve it, and what would you do differently?",
        "zh": "描述一次与同事在技术方案上的分歧：你的立场是什么、如何解决、现在会怎么做？",
        "expected": ["situation", "action", "result", "listen", "沟通", "结果", "倾听"],
        "followup_en": "What evidence changed your mind, or why did it not?",
        "followup_zh": "什么证据改变了你的看法？如果没有，为什么？",
        "why_en": "Collaboration is a stated requirement in most JDs.",
        "why_zh": "协作能力几乎是所有 JD 的隐含要求。",
    })
    # 第七题：失败复盘（行为）
    questions.append({
        "id": "q7",
        "type": "behavioral",
        "gap": "ownership",
        "difficulty": "easy",
        "en": "Tell me about a deadline you missed or a project that failed. What did you change in your process afterwards, and did it work?",
        "zh": "讲一次你错过的截止日期或失败的项目：之后你在流程上改了什么？有效吗？",
        "expected": ["ownership", "lesson", "process", "change", "复盘", "改进", "流程"],
        "followup_en": "How did you know the change worked?",
        "followup_zh": "你怎么知道那个改变奏效了？",
        "why_en": "Tests ownership and self-correction.",
        "why_zh": "考察责任心与自我修正能力。",
    })
    # 第八题：动机与入职计划（行为）
    questions.append({
        "id": "q8",
        "type": "behavioral",
        "gap": "motivation",
        "difficulty": "easy",
        "en": "Why this role, and what specifically do you want to have shipped in your first three months?",
        "zh": "为什么选择这个岗位？入职三个月内你希望交付什么具体成果？",
        "expected": ["motivation", "plan", "three months", "fit", "动机", "计划", "三个月"],
        "followup_en": "What would make you leave in the first year?",
        "followup_zh": "什么情况会让你在第一年就离开？",
        "why_en": "Early attrition is expensive; ask before offering.",
        "why_zh": "早期离职成本很高，发 offer 前先问清楚。",
    })
    # 返回题目与缺口摘要
    return {
        "questions": questions,
        "gap": {
            "missing": [{"id": s, "en": _skill_name(s, "en"), "zh": _skill_name(s, "zh")} for s in missing],
            "matched": [{"id": s, "en": _skill_name(s, "en"), "zh": _skill_name(s, "zh")} for s in matched],
            "years": profile["years"],
            "degree_en": profile["degree_en"],
            "degree_zh": profile["degree_zh"],
        },
        "summary_en": "%d questions generated: 5 technical probes on skills and system design, 3 behavioural questions on collaboration, ownership and motivation." % len(
            questions),
        "summary_zh": "已生成 %d 道题：5 道技术题覆盖技能与系统设计，3 道行为题覆盖协作、责任与动机。" % len(questions),
    }


# ---------------------------------------------------------------------------
# 六、面试回答评分（评分量规）与评分卡
# ---------------------------------------------------------------------------

# 结构词：回答里有这些词通常说明表达有条理
STRUCTURE_MARKERS = ["first", "then", "finally", "because", "therefore", "as a result", "however",
                     "首先", "其次", "然后", "最后", "因为", "所以", "但是", "因此", "结果"]


def score_answer(answer, expected, lang="en"):
    """按四项量规给回答打 1~5 分，并给出优点、改进与追问。"""
    # 回答文本
    text = (answer or "").strip()
    # 小写
    lowered = text.lower()
    # 命中关键词
    hits = [kw for kw in expected if kw.lower() in lowered]
    # 覆盖率
    coverage = len(hits) / float(len(expected)) if expected else 0.0
    # 篇幅分：180 字符以上视为充分
    length_score = min(1.0, len(text) / 180.0)
    # 结构分：出现 2 个以上结构词即满分
    struct_hits = [m for m in STRUCTURE_MARKERS if m in lowered]
    structure = min(1.0, len(struct_hits) / 2.0)
    # 具体性：出现数字、百分比或时间
    numbers = re.findall(r"\d+(?:\.\d+)?\s*(?:%|percent|ms|s|天|周|个月|人|万|k|m)?", lowered)
    specificity = min(1.0, len(numbers) / 3.0)
    # 加权原始分
    raw = 0.50 * coverage + 0.20 * length_score + 0.15 * structure + 0.15 * specificity
    # 太短的空回答直接判 1 分
    if len(text) < 12:
        # 原始分清零
        raw = 0.0
    # 映射到 1~5 分
    score = int(max(1, min(5, round(1 + raw * 4))))
    # 优点（命中关键词）
    strengths_en = []
    strengths_zh = []
    # 有命中
    if hits:
        # 英文
        strengths_en.append("Covered: %s." % ", ".join(hits[:5]))
        # 中文
        strengths_zh.append("覆盖了要点：%s。" % "、".join(hits[:5]))
    # 有结构
    if len(struct_hits) >= 2:
        # 英文
        strengths_en.append("Answer is structured (%s)." % ", ".join(struct_hits[:3]))
        # 中文
        strengths_zh.append("表达有条理（%s）。" % "、".join(struct_hits[:3]))
    # 有数字
    if numbers:
        # 英文
        strengths_en.append("Includes concrete figures.")
        # 中文
        strengths_zh.append("给出了具体数字。")
    # 没有优点时给中性提示
    if not strengths_en:
        # 英文
        strengths_en.append("Answer is on topic but generic.")
        # 中文
        strengths_zh.append("回答切题但比较空泛。")
    # 改进点
    improvements_en = []
    improvements_zh = []
    # 缺失关键词
    missing = [kw for kw in expected if kw not in hits]
    # 有缺失
    if missing:
        # 英文
        improvements_en.append("Add evidence about: %s." % ", ".join(missing[:4]))
        # 中文
        improvements_zh.append("补充这些方面：%s。" % "、".join(missing[:4]))
    # 篇幅不足
    if len(text) < 120:
        # 英文
        improvements_en.append("Use the STAR shape: situation, action, result - 3 to 5 sentences.")
        # 中文
        improvements_zh.append("用 STAR 结构：情境、行动、结果，3~5 句话。")
    # 没有数字
    if not numbers:
        # 英文
        improvements_en.append("Quantify the outcome: latency, conversion, hours saved, user count.")
        # 中文
        improvements_zh.append("量化结果：延迟、转化率、节省工时或用户数。")
    # 结论：高分继续深挖，低分回到基础
    if score >= 4:
        # 英文追问
        followup_en = "Good. Now go one level deeper: what would break first if the scale multiplied by 10, and how would you detect it?"
        # 中文追问
        followup_zh = "很好。再深一层：如果规模扩大 10 倍，最先出问题的是什么？你怎么发现？"
    elif score >= 3:
        # 英文追问
        followup_en = "Can you make that concrete: what exactly did you do, and what number changed?"
        # 中文追问
        followup_zh = "能说得更具体吗：你具体做了什么？哪个数字发生了变化？"
    else:
        # 英文追问
        followup_en = "Let's restart from the basics: what was the problem, and what was your first action?"
        # 中文追问
        followup_zh = "我们先回到基础：问题是什么？你的第一个动作是什么？"
    # 返回
    return {
        "score": score,
        "rubric": {
            "coverage": round(coverage, 3),
            "length": round(length_score, 3),
            "structure": round(structure, 3),
            "specificity": round(specificity, 3),
            "raw": round(raw, 3),
        },
        "hits": hits,
        "strengths_en": strengths_en,
        "strengths_zh": strengths_zh,
        "improvements_en": improvements_en,
        "improvements_zh": improvements_zh,
        "followup_en": followup_en,
        "followup_zh": followup_zh,
        "verdict_en": "Strong answer" if score >= 4 else ("Acceptable" if score == 3 else "Needs probing"),
        "verdict_zh": "回答扎实" if score >= 4 else ("基本合格" if score == 3 else "需要继续追问"),
    }


def build_scorecard(records):
    """把逐题得分汇总成评分卡（技术 / 行为两个维度 + 最终结论）。"""
    # 无记录
    if not records:
        # 返回空评分卡
        return {"average": 0.0, "count": 0, "technical": 0.0, "behavioral": 0.0,
                "verdict_en": "No answers yet", "verdict_zh": "还没有回答",
                "summary_en": "Answer at least one question to generate a scorecard.",
                "summary_zh": "至少回答一个问题才能生成评分卡。",
                "records": []}
    # 技术题分数
    technical = [float(r.get("score", 0)) for r in records if r.get("type") == "technical"]
    # 行为题分数
    behavioral = [float(r.get("score", 0)) for r in records if r.get("type") != "technical"]
    # 全部分数
    all_scores = [float(r.get("score", 0)) for r in records]
    # 平均值
    average = sum(all_scores) / len(all_scores)
    # 技术均分
    tech_avg = sum(technical) / len(technical) if technical else 0.0
    # 行为均分
    beh_avg = sum(behavioral) / len(behavioral) if behavioral else 0.0
    # 结论分档
    if average >= 4.2 and tech_avg >= 4.0:
        # 强烈通过
        verdict_en, verdict_zh = "Strong hire", "强烈建议录用"
    elif average >= 3.4:
        # 通过
        verdict_en, verdict_zh = "Hire", "建议录用"
    elif average >= 2.6:
        # 待定
        verdict_en, verdict_zh = "Hold - second interview", "待定——加面一轮"
    else:
        # 不通过
        verdict_en, verdict_zh = "No hire", "不建议录用"
    # 摘要
    summary_en = "%d answers, average %.2f / 5 (technical %.2f, behavioural %.2f)." % (
        len(records), average, tech_avg, beh_avg)
    # 中文摘要
    summary_zh = "共 %d 题，平均 %.2f / 5（技术 %.2f，行为 %.2f）。" % (
        len(records), average, tech_avg, beh_avg)
    # 返回
    return {
        "average": round(average, 2),
        "count": len(records),
        "technical": round(tech_avg, 2),
        "behavioral": round(beh_avg, 2),
        "verdict_en": verdict_en,
        "verdict_zh": verdict_zh,
        "summary_en": summary_en,
        "summary_zh": summary_zh,
        "records": records,
    }


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------


def _store():
    """取出共享数据仓库。"""
    # Flask 应用扩展中保存着 Store 实例
    return current_app.extensions["store"]


def _current_user():
    """解析当前登录用户（可能为空）。"""
    # Authorization 头
    header = request.headers.get("Authorization", "")
    # Bearer 或 Cookie
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")
    # 有令牌才查会话
    return _store().get_session_user(token) if token else None


@bp.post("/engine/screen")
def screen_view():
    """筛选简历：返回排序表、五维分数、缺口与推荐结论。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # JD 文本
    jd = data.get("jd") or ""
    # 简历列表
    resumes = data.get("resumes") or []
    # 校验：JD 不能为空
    if not jd.strip():
        # 400
        return jsonify({"ok": False, "error": "job description is required"}), 400
    # 校验：至少一份简历
    if not isinstance(resumes, list) or not resumes:
        # 400
        return jsonify({"ok": False, "error": "at least one resume is required"}), 400
    # 最多 6 份（需求规定）
    if len(resumes) > 6:
        # 413
        return jsonify({"ok": False, "error": "at most 6 resumes per screening"}), 413
    # 正文长度保护
    if len(jd) > 12000 or any(len((r or {}).get("text") or "") > 12000 for r in resumes):
        # 413
        return jsonify({"ok": False, "error": "input too large (max 12000 chars each)"}), 413
    # 执行筛选
    result = screen(jd, resumes)
    # 当前用户
    user = _current_user()
    # 登录用户保存历史
    if user:
        # 写入记录
        _store().add_record(user["id"], "screening", {
            "jd": jd[:1500],  # JD 摘要
            "count": result["count"],  # 简历数量
            "top": result["candidates"][0]["name"] if result["candidates"] else "",  # 排名第一
            "ranking": [{"name": c["name"], "total": c["scores"]["total"],
                         "recommendation": c["recommendation"]} for c in result["candidates"]],  # 排行摘要
            "summary_en": result["summary_en"],  # 英文摘要
            "summary_zh": result["summary_zh"],  # 中文摘要
        })
        # 审计
        _store().log(user["username"], "resume_screen", {"count": result["count"]})
    # 返回
    return jsonify({"ok": True, "data": result})


@bp.post("/engine/questions")
def questions_view():
    """按缺口生成 8 道面试题。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # JD
    jd = data.get("jd") or ""
    # 简历正文
    resume_text = data.get("resume_text") or ""
    # 候选人姓名
    name = data.get("name") or ""
    # JD 必填
    if not jd.strip():
        # 400
        return jsonify({"ok": False, "error": "job description is required"}), 400
    # 生题
    result = generate_questions(jd, resume_text, name)
    # 当前用户
    user = _current_user()
    # 登录用户写审计
    if user:
        # 审计日志
        _store().log(user["username"], "interview_questions", {"name": name, "count": len(result["questions"])})
    # 返回
    return jsonify({"ok": True, "data": result})


@bp.post("/engine/interview")
def interview_view():
    """模拟面试：start 出题、answer 打分、summary 生成评分卡。"""
    # 请求体
    data = request.get_json(silent=True) or {}
    # 动作
    action = (data.get("action") or "answer").lower()
    # 语言
    lang = data.get("lang") or "en"
    # 开始：返回开场白与第一题
    if action == "start":
        # 题目列表
        questions = data.get("questions") or []
        # 没有题目
        if not questions:
            # 400
            return jsonify({"ok": False, "error": "questions are required to start an interview"}), 400
        # 第一题
        first = questions[0]
        # 开场白
        greeting_en = "Hi %s, thanks for your time. We will go through %d questions; answer each in 3-5 sentences and I will score it against a rubric." % (
            data.get("name") or "there", len(questions))
        # 中文开场白
        greeting_zh = "你好 %s，感谢你的时间。我们会依次问 %d 个问题；每题用 3~5 句话回答，我会按量规打分。" % (
            data.get("name") or "同学", len(questions))
        # 返回
        return jsonify({"ok": True, "data": {
            "message_en": greeting_en, "message_zh": greeting_zh,
            "question": first, "index": 0, "total": len(questions),
        }})
    # 回答：按量规打分
    if action == "answer":
        # 回答文本
        answer = data.get("answer") or ""
        # 空回答
        if not answer.strip():
            # 400
            return jsonify({"ok": False, "error": "answer is required"}), 400
        # 题目对象
        question = data.get("question") or {}
        # 期望关键词
        expected = question.get("expected") or []
        # 打分
        result = score_answer(answer, expected, lang)
        # 当前用户
        user = _current_user()
        # 登录用户写记录（便于历史里看到面试痕迹）
        if user:
            # 审计
            _store().log(user["username"], "interview_answer", {"q": question.get("id"), "score": result["score"]})
        # 返回
        return jsonify({"ok": True, "data": result})
    # 汇总：评分卡
    if action == "summary":
        # 逐题记录
        records = data.get("records") or []
        # 生成评分卡
        card = build_scorecard(records)
        # 当前用户
        user = _current_user()
        # 登录用户保存一次完整面试记录
        if user and card["count"]:
            # 写入业务记录
            _store().add_record(user["id"], "interview", {
                "candidate": data.get("name") or "",  # 候选人
                "average": card["average"],  # 平均分
                "verdict_en": card["verdict_en"],  # 英文结论
                "verdict_zh": card["verdict_zh"],  # 中文结论
                "scores": [r.get("score") for r in records],  # 各题得分
            })
            # 审计
            _store().log(user["username"], "interview_summary", {"avg": card["average"]})
        # 返回
        return jsonify({"ok": True, "data": card})
    # 未知动作
    return jsonify({"ok": False, "error": "unknown action: %s" % action}), 400


@bp.get("/engine/history")
def history_view():
    """返回当前用户的筛选与面试历史。"""
    # 当前用户
    user = _current_user()
    # 游客
    if not user:
        # 空结果
        return jsonify({"ok": True, "data": {"screenings": [], "interviews": [], "guest": True}})
    # 筛选记录
    screenings = _store().list_records(user_id=user["id"], kind="screening", limit=20)
    # 面试记录
    interviews = _store().list_records(user_id=user["id"], kind="interview", limit=20)
    # 组装筛选
    screening_items = [{
        "id": r["id"], "at": r["created_at"], "count": r["payload"].get("count"),
        "top": r["payload"].get("top"), "ranking": r["payload"].get("ranking", []),
        "summary_en": r["payload"].get("summary_en"), "summary_zh": r["payload"].get("summary_zh"),
    } for r in screenings]
    # 组装面试
    interview_items = [{
        "id": r["id"], "at": r["created_at"], "candidate": r["payload"].get("candidate"),
        "average": r["payload"].get("average"), "verdict_en": r["payload"].get("verdict_en"),
        "verdict_zh": r["payload"].get("verdict_zh"), "scores": r["payload"].get("scores", []),
    } for r in interviews]
    # 返回
    return jsonify({"ok": True, "data": {
        "screenings": screening_items, "interviews": interview_items, "guest": False,
    }})
