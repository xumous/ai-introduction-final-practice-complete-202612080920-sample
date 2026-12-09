# -*- coding: utf-8 -*-
"""domain/engine.py —— “智能分诊导诊系统”后端：症状分类 + 紧急度判定 + 排队时间估算。

项目定位（对齐课程“人工智能导论”要求）：
1. 朴素贝叶斯文本分类：用内置的“症状 → 科室”语料训练多项式 NB，输出 8 个科室的后验概率；
2. 决策树：用年龄、病程、严重度、红旗数量、发热、是否加重 6 个特征训练 ID3 树，给出紧急度分级，
   并导出“本次样本实际走过的判定路径”，让模型可解释；
3. 排队论 M/M/c：每个科室配置到达率 λ、单台服务率 μ、窗口数 c，用 Erlang-C 公式估算平均等待时间；
4. 规则引擎：红旗症状（胸痛、呼吸困难、意识障碍……）直接覆盖为急诊，保证安全优先。

设计原则：
- 离线：语料、科室参数、红旗词全部内置，运行期不联网；
- 可解释：每条结论都给出概率、规则或排队指标，而不是一个黑盒标签；
- 双语：所有展示文本同时提供 *_en / *_zh。
"""

# 标准库
import math  # 概率归一化与排队公式
import re  # 关键词匹配（红旗症状、发热、加重）
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 公共算法库
from core.ai_logic import tokenize, mmc_queue  # 分词 + M/M/c 排队模型
from core.mini_ai import (naive_bayes_fit, naive_bayes_predict,  # 朴素贝叶斯
                          decision_tree_fit, decision_tree_predict, tree_to_rules)  # 决策树

# 蓝图：create_app 会把它挂到 /api 下
bp = Blueprint("triage_engine", __name__)

DISCLAIMER_EN = ("This triage assistant only suggests a department and an approximate wait. "
                 "It is not a diagnosis. For red-flag symptoms go to the emergency department or call local emergency services.")
DISCLAIMER_ZH = ("本分诊助手只给出科室建议与大致等待时间，不构成诊断。出现红旗症状请立即前往急诊或拨打当地急救电话。")

# ---------------------------------------------------------------------------
# 一、科室知识库（含排队参数默认值）
# ---------------------------------------------------------------------------

# 8 个科室：id、名称、说明、排队参数（λ 到达率/小时、μ 单窗口服务率/小时、c 窗口数）。
DEFAULT_DEPARTMENTS = [  # 科室列表
    {"id": "internal", "en": "Internal Medicine", "zh": "内科",  # 内科
     "desc_en": "Fever, cough, stomach upset, chronic disease follow-up.",  # 英文说明
     "desc_zh": "发热、咳嗽、胃肠不适、慢性病随访。",  # 中文说明
     "arrival_rate": 18.0, "service_rate": 5.0, "servers": 4},  # 排队参数
    {"id": "surgery", "en": "General Surgery", "zh": "外科",  # 外科
     "desc_en": "Wounds, lumps, abdominal pain, sprains and injuries.",  # 说明
     "desc_zh": "外伤、包块、腹痛、扭伤与各类创伤。",  # 说明
     "arrival_rate": 7.0, "service_rate": 4.0, "servers": 2},
    {"id": "pediatrics", "en": "Pediatrics", "zh": "儿科",  # 儿科
     "desc_en": "Patients under 14: fever, rash, feeding problems, crying.",  # 说明
     "desc_zh": "14 岁以下：发热、皮疹、喂养困难、持续哭闹。",  # 说明
     "arrival_rate": 14.0, "service_rate": 5.0, "servers": 3},
    {"id": "gynecology", "en": "Gynecology", "zh": "妇科",  # 妇科
     "desc_en": "Menstrual problems, discharge, pregnancy checks.",  # 说明
     "desc_zh": "月经问题、分泌物异常、妊娠检查。",  # 说明
     "arrival_rate": 6.0, "service_rate": 4.0, "servers": 2},
    {"id": "dermatology", "en": "Dermatology", "zh": "皮肤科",  # 皮肤科
     "desc_en": "Rash, itching, acne, allergy and chronic skin disease.",  # 说明
     "desc_zh": "皮疹、瘙痒、痤疮、过敏与慢性皮肤病。",  # 说明
     "arrival_rate": 10.0, "service_rate": 6.0, "servers": 2},
    {"id": "ent", "en": "ENT (Ear, Nose, Throat)", "zh": "耳鼻喉科",  # 耳鼻喉
     "desc_en": "Ear pain, hearing loss, blocked nose, sore throat, nosebleed.",  # 说明
     "desc_zh": "耳痛、听力下降、鼻塞、咽痛、鼻出血。",  # 说明
     "arrival_rate": 9.0, "service_rate": 5.0, "servers": 2},
    {"id": "ophthalmology", "en": "Ophthalmology", "zh": "眼科",  # 眼科
     "desc_en": "Red eye, eye pain, discharge, blurred or lost vision.",  # 说明
     "desc_zh": "眼红、眼痛、分泌物、视力模糊或下降。",  # 说明
     "arrival_rate": 7.0, "service_rate": 5.0, "servers": 2},
    {"id": "emergency", "en": "Emergency Department", "zh": "急诊科",  # 急诊
     "desc_en": "Chest pain, breathlessness, unconsciousness, severe bleeding.",  # 说明
     "desc_zh": "胸痛、呼吸困难、意识障碍、大出血等危及生命的情况。",  # 说明
     "arrival_rate": 12.0, "service_rate": 6.0, "servers": 3},
]  # 科室列表结束

# 科室 id -> 元信息，便于快速查询。
DEPARTMENTS = {dept["id"]: dept for dept in DEFAULT_DEPARTMENTS}  # 字典索引

# ---------------------------------------------------------------------------
# 二、症状 → 科室训练语料（合成、双语，可直接离线使用）
# ---------------------------------------------------------------------------

# 每个科室 12 条合成主诉；数量对齐，避免先验概率把分类带偏。
DEPT_CORPUS = {  # 科室 -> 主诉列表
    "internal": [  # 内科
        "fever cough sore throat for a week", "stomach ache nausea and diarrhea",
        "fatigue dizziness and high blood pressure", "diabetes follow up blood sugar check",
        "chest tightness with palpitations", "long term headache and poor appetite",
        "发烧 咳嗽 嗓子疼 一周了", "胃痛 恶心 腹泻", "头晕 乏力 血压高", "糖尿病 复诊 查血糖",
        "心慌 胸闷 但能正常走路", "长期 头痛 食欲差",
    ],
    "surgery": [  # 外科
        "abdominal pain in the right lower quadrant", "lump in the breast getting bigger",
        "back pain after lifting a heavy box", "sprained ankle with swelling and bruising",
        "deep cut on the hand needs stitches", "hernia bulge when coughing",
        "右下腹 疼痛 按压更痛", "乳房 包块 变大", "搬重物 后 腰疼", "脚踝 扭伤 肿胀 淤青",
        "手上 伤口 很深 要缝针", "疝气 咳嗽 时 鼓起",
    ],
    "pediatrics": [  # 儿科
        "my child has fever and a rash all over", "baby crying and refusing milk",
        "toddler diarrhea and vomiting since yesterday", "child cough for three days with wheezing",
        "infant with high fever and poor feeding", "school child with hand foot mouth spots",
        "小孩 发烧 全身 出疹子", "宝宝 哭闹 不吃奶", "儿童 腹泻 呕吐 一天了",
        "孩子 咳嗽 三天 有喘息", "婴儿 高热 精神差 不愿吃", "幼儿园 小朋友 手足口 红点",
    ],
    "gynecology": [  # 妇科
        "menstrual pain and irregular period", "vaginal discharge with itching",
        "pregnancy check up and ultrasound", "missed period and positive test",
        "bleeding between periods", "breast tenderness before period",
        "月经 不调 痛经", "白带 异常 瘙痒", "怀孕 产检 做 B 超", "月经 推迟 验孕 阳性",
        "两次月经 之间 出血", "经前 乳房 胀痛",
    ],
    "dermatology": [  # 皮肤科
        "itchy rash on both arms", "acne on the face for months",
        "skin allergy hives after seafood", "eczema with dry flaking skin",
        "ringworm patch on the leg", "nail fungus turning yellow",
        "双臂 皮疹 很痒", "脸上 长痘 好几个月", "吃海鲜 后 皮肤 过敏 起包",
        "湿疹 皮肤 干燥 脱皮", "腿上 一圈 癣", "指甲 变黄 变厚",
    ],
    "ent": [  # 耳鼻喉
        "ear pain with hearing loss", "sore throat and blocked nose with yellow mucus",
        "nose bleeding from one side", "ringing in the ears at night",
        "tonsil pain when swallowing", "sinus pressure around the eyes",
        "耳朵 疼 听不太清", "咽痛 鼻塞 黄鼻涕", "一侧 鼻出血",
        "晚上 耳鸣 嗡嗡响", "吞咽 时 扁桃体 疼", "眼周 鼻窦 胀痛",
    ],
    "ophthalmology": [  # 眼科
        "red eye with blurred vision", "eye pain with sticky discharge",
        "sudden vision loss in one eye", "light hurts my eyes and they water",
        "foreign body in the eye after grinding metal", "double vision in the evening",
        "眼睛 红 视力模糊", "眼痛 有 分泌物", "一只眼 突然 看不清",
        "畏光 流泪", "打磨金属 后 眼睛 异物", "晚上 看东西 重影",
    ],
    "emergency": [  # 急诊
        "chest pain with shortness of breath and sweating", "cannot breathe and lips turning blue",
        "unconscious after falling down the stairs", "severe bleeding from the arm",
        "sudden weakness on one side and slurred speech", "seizure lasting five minutes",
        "胸痛 呼吸困难 出冷汗", "喘不上气 嘴唇 发紫", "摔倒 后 意识不清",
        "手臂 大出血 止不住", "半边身体 无力 说话 不清", "抽搐 五分钟 不停",
    ],
}  # 语料结束

# 展平成 (文本, 标签) 列表并训练多项式 NB。
_TRAIN_DOCS = []  # 文档词列表
_TRAIN_LABELS = []  # 对应标签
for _dept_id, _phrases in DEPT_CORPUS.items():  # 遍历科室
    for _phrase in _phrases:  # 遍历主诉
        _TRAIN_DOCS.append(tokenize(_phrase))  # 分词
        _TRAIN_LABELS.append(_dept_id)  # 标签
DEPT_MODEL = naive_bayes_fit(_TRAIN_DOCS, _TRAIN_LABELS)  # 训练一次（毫秒级）

# ---------------------------------------------------------------------------
# 三、红旗症状规则（安全第一：命中即急诊）
# ---------------------------------------------------------------------------

# 红旗症状：id + 双语名称 + 触发关键词（中英混合，全部小写比较）。
RED_FLAGS = [  # 列表
    {"id": "chest_pain", "en": "Chest pain or pressure", "zh": "胸痛 / 胸闷压榨感",
     "words": ["chest pain", "chest pressure", "crushing chest", "胸痛", "胸口压", "胸闷 剧烈"]},
    {"id": "breathless", "en": "Difficulty breathing", "zh": "呼吸困难",
     "words": ["cannot breathe", "can not breathe", "shortness of breath", "gasping", "呼吸困难", "喘不上气",
               "喘不过气"]},
    {"id": "consciousness", "en": "Unconscious or confused", "zh": "意识不清 / 昏迷",
     "words": ["unconscious", "not responding", "confused", "意识不清", "昏迷", "叫不醒", "神志不清"]},
    {"id": "stroke", "en": "Sudden weakness or slurred speech", "zh": "突发无力或言语不清",
     "words": ["slurred speech", "one side weak", "face drooping", "说话不清", "半边", "口角歪斜", "嘴歪"]},
    {"id": "bleeding", "en": "Severe or uncontrolled bleeding", "zh": "大出血 / 止不住血",
     "words": ["severe bleeding", "heavy bleeding", "blood wont stop", "大出血", "止不住血", "流血不止"]},
    {"id": "seizure", "en": "Seizure or convulsion", "zh": "抽搐 / 惊厥",
     "words": ["seizure", "convulsion", "fitting", "抽搐", "惊厥", "抽风"]},
    {"id": "poisoning", "en": "Poisoning or overdose", "zh": "中毒 / 过量服药",
     "words": ["poisoning", "overdose", "swallowed pills", "中毒", "过量服药", "喝了农药"]},
    {"id": "trauma", "en": "Major trauma or accident", "zh": "重大外伤 / 车祸",
     "words": ["car accident", "major trauma", "fell from height", "车祸", "高处坠落", "重大外伤"]},
    {"id": "stiff_neck", "en": "High fever with stiff neck", "zh": "高热伴颈部僵硬",
     "words": ["stiff neck", "neck rigidity", "颈部僵硬", "脖子硬"]},
]  # 结束

# 发热 / 加重：作为决策树特征，用简单规则抽取。
FEVER_WORDS = ["fever", "temperature", "发烧", "发热", "高烧", "低烧"]  # 发热关键词
WORSE_WORDS = ["worse", "getting worse", "worsening", "加重", "更严重", "越来越严重"]  # 加重关键词

# ---------------------------------------------------------------------------
# 四、紧急度决策树
# ---------------------------------------------------------------------------

# 决策树特征名（顺序与训练矩阵列一致）。
TREE_FEATURES = ["age", "duration_days", "severity", "red_flags", "fever", "worsening"]  # 特征

# 训练样本：[age, duration_days, severity, red_flags, fever, worsening] -> 0 普通 / 1 次急 / 2 急 / 3 危重。
TREE_ROWS = [  # 样本列表
    ([6, 2, 3, 0, 1, 0], 1), ([8, 1, 6, 0, 1, 1], 2), ([3, 3, 5, 0, 1, 0], 2),  # 儿童发热
    ([28, 5, 4, 0, 0, 1], 1), ([34, 10, 2, 0, 0, 0], 0), ([45, 20, 3, 0, 0, 0], 0),  # 成人慢病程
    ([52, 7, 5, 0, 0, 1], 1), ([61, 2, 7, 1, 0, 1], 3), ([70, 1, 8, 2, 0, 1], 3),  # 老年 + 红旗
    ([19, 1, 9, 1, 1, 1], 3), ([24, 1, 9, 2, 0, 1], 3), ([31, 2, 8, 0, 1, 1], 2),  # 年轻急症
    ([40, 3, 6, 0, 1, 1], 2), ([47, 14, 3, 0, 0, 0], 0), ([55, 30, 2, 0, 0, 0], 0),  # 普通门诊
    ([66, 5, 6, 0, 1, 1], 2), ([73, 10, 4, 0, 0, 1], 1), ([80, 2, 7, 1, 1, 1], 3),  # 高龄
    ([12, 2, 4, 0, 1, 0], 1), ([2, 1, 5, 0, 1, 1], 2), ([9, 4, 3, 0, 0, 0], 0),  # 儿童梯度
    ([15, 1, 3, 0, 0, 0], 0), ([22, 2, 2, 0, 0, 0], 0), ([26, 7, 6, 0, 0, 1], 2),  # 青少年/青年
    ([38, 1, 8, 1, 0, 0], 3), ([43, 2, 4, 0, 0, 1], 1), ([49, 3, 5, 0, 1, 0], 2),  # 中青年
    ([58, 4, 7, 0, 1, 1], 2), ([63, 21, 3, 0, 0, 0], 0), ([68, 6, 5, 0, 0, 1], 1),  # 中年后
    ([75, 1, 9, 2, 0, 1], 3), ([78, 12, 4, 0, 0, 0], 1), ([83, 3, 6, 1, 1, 1], 3),  # 老年
    ([5, 7, 4, 0, 0, 1], 1), ([11, 1, 7, 0, 1, 1], 2), ([16, 14, 3, 0, 0, 0], 0),  # 儿童/少年
    ([29, 1, 6, 0, 0, 1], 2), ([36, 2, 3, 0, 0, 0], 0), ([42, 5, 8, 1, 0, 1], 3),  # 成人
    ([50, 9, 4, 0, 1, 0], 1), ([57, 2, 9, 1, 1, 1], 3), ([64, 15, 3, 0, 0, 0], 0),  # 成人
    ([71, 4, 5, 0, 0, 1], 1), ([77, 1, 8, 1, 0, 1], 3), ([85, 8, 4, 0, 0, 0], 1),  # 高龄
    ([33, 3, 2, 0, 0, 0], 0), ([48, 6, 7, 0, 1, 1], 2), ([54, 11, 3, 0, 0, 0], 0),  # 混合
]  # 样本结束

# 训练决策树（离散化后按阈值切分；max_depth 控制可解释性）。
URGENCY_TREE = decision_tree_fit([row for row, _ in TREE_ROWS],  # 特征矩阵
                                 [label for _, label in TREE_ROWS],  # 标签
                                 feature_names=TREE_FEATURES, max_depth=5, min_samples=2)  # 参数

# 把树导出为人类可读规则（前端展示“模型学到了什么”）。
TREE_RULES = tree_to_rules(URGENCY_TREE)  # 规则字符串列表

# 紧急度等级元信息。
URGENCY_LEVELS = {  # 标签 -> 元信息
    0: {"id": "routine", "en": "Routine", "zh": "普通", "hours": 24,  # 普通门诊
        "advice_en": "Book a normal outpatient appointment; monitor for new symptoms.",
        "advice_zh": "预约普通门诊即可，同时留意是否出现新症状。"},
    1: {"id": "semi_urgent", "en": "Semi-urgent", "zh": "次急", "hours": 8,  # 次急
        "advice_en": "See a doctor today; avoid waiting several days.",
        "advice_zh": "今天内就诊，不要拖到几天后。"},
    2: {"id": "urgent", "en": "Urgent", "zh": "紧急", "hours": 2,  # 紧急
        "advice_en": "Go to the outpatient clinic or urgent care within about two hours.",
        "advice_zh": "约两小时内前往门诊或急诊就诊。"},
    3: {"id": "emergency", "en": "Emergency", "zh": "危重", "hours": 0,  # 危重
        "advice_en": "Go to the emergency department now, or call local emergency services.",
        "advice_zh": "立即前往急诊，或拨打当地急救电话。"},
}  # 结束


# ---------------------------------------------------------------------------
# 五、核心函数
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    """从 Flask app 扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """优先 Authorization: Bearer，其次 Cookie；未登录返回 None。"""
    header = request.headers.get("Authorization", "")  # 读请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 两种来源
    return _store().get_session_user(token) if token else None  # 查询会话


def department_config():  # 读取科室排队配置
    """kv 里存了管理员改过的参数则覆盖默认值，返回新的字典副本。"""
    saved = _store().get_kv("triage_departments", {})  # 读配置
    result = {}  # 结果
    for dept in DEFAULT_DEPARTMENTS:  # 遍历默认科室
        item = dict(dept)  # 复制一份
        override = saved.get(dept["id"]) if isinstance(saved, dict) else None  # 取覆盖值
        if isinstance(override, dict):  # 有覆盖
            for key in ("arrival_rate", "service_rate", "servers"):  # 只允许这三项
                if key in override:  # 存在
                    item[key] = override[key]  # 覆盖
        result[dept["id"]] = item  # 写入结果
    return result  # 返回


def _sanitize_queue(payload, base):  # 校验排队参数
    """把请求里的 λ/μ/c 转成合法数值；非法时沿用原值。"""
    try:  # λ
        arrival = float(payload.get("arrival_rate", base["arrival_rate"]))  # 转浮点
    except (TypeError, ValueError):  # 非法
        arrival = float(base["arrival_rate"])  # 用原值
    try:  # μ
        service = float(payload.get("service_rate", base["service_rate"]))  # 转浮点
    except (TypeError, ValueError):  # 非法
        service = float(base["service_rate"])  # 用原值
    try:  # c
        servers = int(payload.get("servers", base["servers"]))  # 转整数
    except (TypeError, ValueError):  # 非法
        servers = int(base["servers"])  # 用原值
    arrival = max(0.1, min(arrival, 200.0))  # λ 夹取 0.1~200 人/小时
    service = max(0.1, min(service, 60.0))  # μ 夹取，最多 60 人/小时/窗口
    servers = max(1, min(servers, 30))  # 窗口 1~30
    return {"arrival_rate": round(arrival, 2), "service_rate": round(service, 2), "servers": servers}  # 返回


def queue_stats(dept):  # 计算一个科室的排队指标
    """调用 M/M/c 模型，返回利用率、等待时间、队长与稳定标记。"""
    metrics = mmc_queue(dept["arrival_rate"], dept["service_rate"], dept["servers"])  # 排队论
    service_minutes = 60.0 / max(0.1, dept["service_rate"])  # 单次服务时长（分钟）
    stable = bool(metrics.get("stable"))  # 是否稳定
    wait = metrics.get("wait_minutes")  # 平均排队等待
    total = round((wait or 0) + service_minutes, 1) if stable else None  # 就诊总时长
    return {  # 返回
        "arrival_rate": dept["arrival_rate"],  # λ
        "service_rate": dept["service_rate"],  # μ
        "servers": dept["servers"],  # c
        "utilization": metrics.get("utilization"),  # 利用率 ρ
        "p_wait": metrics.get("p_wait"),  # 需要等待的概率
        "wait_minutes": wait,  # 平均排队分钟
        "queue_length": metrics.get("queue_length"),  # 平均队长
        "service_minutes": round(service_minutes, 1),  # 单次服务时长
        "total_minutes": total,  # 排队 + 服务
        "stable": stable,  # 稳定性
        "note_en": ("Load %.0f%% of capacity; expect about %s minutes of queueing." % (
            (metrics.get("utilization") or 0) * 100,
            wait)) if stable else "Demand exceeds capacity: the queue grows without bound, add staff or reroute patients.",
        "note_zh": ("容量利用率 %.0f%%，预计排队约 %s 分钟。" % ((metrics.get("utilization") or 0) * 100,
                                                               wait)) if stable else "需求超过服务能力，队伍会无限增长，需要加开窗口或分流患者。",
    }  # 结束


def department_list():  # 科室列表（含排队指标）
    """返回所有科室的展示数据，供科室卡片与等待对比图使用。"""
    config = department_config()  # 读取配置
    items = []  # 结果
    for dept in DEFAULT_DEPARTMENTS:  # 保持固定顺序
        item = config[dept["id"]]  # 取配置
        stats = queue_stats(item)  # 排队指标
        items.append({  # 组装
            "id": item["id"], "en": item["en"], "zh": item["zh"],  # 名称
            "desc_en": item["desc_en"], "desc_zh": item["desc_zh"],  # 说明
            "queue": stats,  # 排队
            "corpus_size": len(DEPT_CORPUS.get(item["id"], [])),  # 训练样本数
        })  # 结束
    return items  # 返回


def detect_red_flags(text):  # 红旗症状检测
    """返回命中的红旗列表与命中关键词。"""
    low = (text or "").lower()  # 统一小写
    hits = []  # 结果
    for flag in RED_FLAGS:  # 遍历红旗
        matched = [word for word in flag["words"] if word in low]  # 命中关键词
        if matched:  # 有命中
            hits.append({"id": flag["id"], "en": flag["en"], "zh": flag["zh"],  # 基本信息
                         "words": matched[:3]})  # 命中词
    return hits  # 返回


def classify_department(text, age, severity):  # 科室分类
    """朴素贝叶斯 + 年龄先验修正，返回概率字典与命中特征词。"""
    tokens = tokenize(text or "")  # 分词
    label, scores = naive_bayes_predict(DEPT_MODEL, tokens)  # 对数得分
    if not tokens:  # 空输入
        return {}, [], "internal"  # 默认内科
    best = max(scores.values()) if scores else 0.0  # 最高分
    exps = {key: math.exp(value - best) for key, value in scores.items()}  # 减最大值防溢出
    total = sum(exps.values()) or 1.0  # 归一化
    probs = {key: value / total for key, value in exps.items()}  # 概率
    # 年龄规则修正：儿科只在儿童里放大；妇科对非育龄人群降权。
    if age is not None:  # 有年龄
        if age < 14:  # 儿童
            probs["pediatrics"] = probs.get("pediatrics", 0.0) * 2.4  # 放大儿科
            probs["gynecology"] = probs.get("gynecology", 0.0) * 0.1  # 抑制妇科
        elif age >= 14:  # 成人
            probs["pediatrics"] = probs.get("pediatrics", 0.0) * 0.2  # 抑制儿科
        if age < 12 or age > 55:  # 非典型育龄
            probs["gynecology"] = probs.get("gynecology", 0.0) * 0.35  # 降权
    if severity is not None and severity >= 8:  # 自评很重
        probs["emergency"] = probs.get("emergency", 0.0) * 1.8  # 放大急诊
    norm = sum(probs.values()) or 1.0  # 重新归一化
    probs = {key: round(value / norm, 4) for key, value in probs.items()}  # 归一
    ordered = sorted(probs.items(), key=lambda kv: -kv[1])  # 排序
    matched = []  # 命中特征词
    vocab = set(DEPT_MODEL["vocab"])  # 词表
    for tok in tokens:  # 遍历分词
        if tok in vocab and tok not in matched:  # 词表内且未记录
            matched.append(tok)  # 记录
    return probs, matched[:14], (ordered[0][0] if ordered else label)  # 返回


def _tree_path(tree, features, depth=0):  # 记录决策树实际路径
    """沿样本走到叶子，返回 [(特征, 阈值, 方向)]，用于解释紧急度判定。"""
    node = tree  # 当前节点
    path = []  # 结果
    guard = 0  # 防死循环
    while not node.get("leaf") and guard < 12:  # 向下走
        guard += 1  # 计数
        name = node.get("feature")  # 特征名
        index = node.get("feature_index", 0)  # 特征下标
        threshold = node.get("threshold")  # 阈值
        value = features[index] if index < len(features) else 0  # 样本值
        direction = "left" if value <= threshold else "right"  # 方向
        path.append({"feature": name, "threshold": threshold, "value": value, "direction": direction})  # 记录
        node = node[direction]  # 继续
    return path, node.get("label")  # 返回路径与叶子标签


def assess_urgency(age, duration_days, severity, red_flags, fever, worsening):  # 紧急度评估
    """决策树给分级，红旗规则可覆盖为危重。"""
    features = [float(age or 30), float(duration_days or 1), float(severity or 5),  # 特征向量
                float(len(red_flags)), 1.0 if fever else 0.0, 1.0 if worsening else 0.0]
    path, predicted = _tree_path(URGENCY_TREE, features)  # 走树
    label = int(predicted if predicted is not None else 1)  # 叶子标签
    overridden = False  # 是否被规则覆盖
    if red_flags:  # 有红旗
        label = 3  # 直接危重
        overridden = True  # 标记
    elif severity is not None and severity >= 9 and label < 3:  # 自评 9~10
        label = max(label, 2)  # 至少紧急
        overridden = True  # 标记
    meta = URGENCY_LEVELS.get(label, URGENCY_LEVELS[0])  # 取元信息
    return {  # 返回
        "level": meta["id"], "en": meta["en"], "zh": meta["zh"],  # 等级
        "hours": meta["hours"],  # 建议时限（小时）
        "advice_en": meta["advice_en"], "advice_zh": meta["advice_zh"],  # 建议
        "predicted_id": URGENCY_LEVELS.get(int(predicted if predicted is not None else 1), URGENCY_LEVELS[0])["id"],
        # 树的原始输出
        "overridden": overridden,  # 是否被规则覆盖
        "path": path,  # 决策路径
        "features": {"age": age, "duration_days": duration_days, "severity": severity,  # 特征回显
                     "red_flags": len(red_flags), "fever": fever, "worsening": worsening},
    }  # 结束


def run_triage(payload):  # 主流程
    """输入症状描述与结构化字段，输出完整分诊建议。"""
    text = str(payload.get("symptoms") or "").strip()[:1200]  # 症状描述
    try:  # 年龄
        age = int(payload.get("age"))  # 转整数
    except (TypeError, ValueError):  # 非法
        age = None  # 未知
    age = None if age is None else max(0, min(age, 110))  # 夹取 0~110
    try:  # 病程
        duration = float(payload.get("duration_days", 1))  # 转浮点
    except (TypeError, ValueError):  # 非法
        duration = 1.0  # 默认 1 天
    duration = max(0.0, min(duration, 3650.0))  # 夹取到 10 年
    try:  # 严重度
        severity = int(payload.get("severity", 5))  # 转整数
    except (TypeError, ValueError):  # 非法
        severity = 5  # 默认 5
    severity = max(1, min(severity, 10))  # 夹取 1~10
    low = text.lower()  # 小写文本
    fever = any(word in low for word in FEVER_WORDS)  # 是否发热
    worsening = any(word in low for word in WORSE_WORDS)  # 是否加重
    red_flags = detect_red_flags(text)  # 红旗
    probs, matched, top_id = classify_department(text, age, severity)  # 科室概率
    urgency = assess_urgency(age, duration, severity, red_flags, fever, worsening)  # 紧急度
    config = department_config()  # 科室配置
    # 红旗 → 强制急诊优先；否则按概率排序。
    if red_flags:  # 有红旗
        probs["emergency"] = max(probs.get("emergency", 0.0), 0.92)  # 强制最高
        norm = sum(probs.values()) or 1.0  # 重新归一
        probs = {key: round(value / norm, 4) for key, value in probs.items()}  # 归一
    ordered = sorted(probs.items(), key=lambda kv: -kv[1])  # 排序
    if not ordered:  # 空输入兜底
        ordered = [("internal", 1.0)]  # 默认内科
    primary_id = ordered[0][0]  # 主科室
    alternatives = [  # 备选科室
        {"id": dept_id, "en": config[dept_id]["en"], "zh": config[dept_id]["zh"],  # 名称
         "confidence": round(prob, 4),  # 概率
         "wait_minutes": queue_stats(config[dept_id])["wait_minutes"]}  # 排队
        for dept_id, prob in ordered[1:3]  # 取第二三名
    ]
    primary_dept = config[primary_id]  # 主科室配置
    primary_queue = queue_stats(primary_dept)  # 排队指标
    primary = {"id": primary_id, "en": primary_dept["en"], "zh": primary_dept["zh"],  # 主科室
               "desc_en": primary_dept["desc_en"], "desc_zh": primary_dept["desc_zh"],  # 说明
               "confidence": round(ordered[0][1], 4),  # 置信度
               "queue": primary_queue}  # 排队
    probs_display = [{"id": dept_id, "en": config[dept_id]["en"], "zh": config[dept_id]["zh"],  # 概率分布
                      "prob": round(prob, 4)} for dept_id, prob in ordered]  # 全部科室
    return {  # 组装结果
        "input": {"symptoms": text, "age": age, "duration_days": duration,  # 输入回显
                  "severity": severity, "fever": fever, "worsening": worsening},  # 派生特征
        "primary": primary,  # 主科室
        "alternatives": alternatives,  # 备选
        "probabilities": probs_display,  # 概率分布
        "urgency": urgency,  # 紧急度
        "red_flags": red_flags,  # 红旗
        "evidence": matched,  # 命中的症状词
        "department_count": len(DEFAULT_DEPARTMENTS),  # 科室数量
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 免责声明
    }  # 结束


def _summary(result, lang):  # 生成一句话结论
    """按语言拼“科室 + 紧急度 + 等待”的摘要。"""
    primary = result["primary"]  # 主科室
    urgency = result["urgency"]  # 紧急度
    wait = primary["queue"]["wait_minutes"]  # 等待
    wait_text = ("约 %s 分钟" % wait) if wait is not None else "暂不稳定"  # 中文等待
    wait_en = ("about %s minutes" % wait) if wait is not None else "unstable"  # 英文等待
    if lang == "zh":  # 中文
        return "建议前往%s（置信度 %.0f%%），紧急度「%s」，预计排队 %s。" % (
            primary["zh"], primary["confidence"] * 100, urgency["zh"], wait_text)  # 拼中文
    return "Suggested %s (%.0f%% confidence), urgency '%s', estimated queue %s." % (
        primary["en"], primary["confidence"] * 100, urgency["en"], wait_en)  # 拼英文


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------

@bp.post("/engine/triage")  # 分诊主接口
def triage():  # 视图函数
    """接收症状与结构化字段，返回科室、紧急度、等待时间与解释。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    text = str(data.get("symptoms") or "").strip()  # 症状文本
    if not text:  # 必填校验
        return jsonify({"ok": False, "error": "symptoms description is required"}), 400  # 400
    if len(text) > 1200:  # 长度上限
        return jsonify({"ok": False, "error": "symptoms description is too long (max 1200 chars)"}), 413  # 413
    result = run_triage(data)  # 执行分诊
    result["summary_en"] = _summary(result, "en")  # 英文摘要
    result["summary_zh"] = _summary(result, "zh")  # 中文摘要
    result["tree_rules"] = TREE_RULES[:8]  # 决策树规则（可解释）
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "triage", {  # 记录
            "symptoms": result["input"]["symptoms"][:400],  # 症状
            "age": result["input"]["age"], "duration_days": result["input"]["duration_days"],  # 结构与病程
            "severity": result["input"]["severity"],  # 严重度
            "department": result["primary"]["id"],  # 主科室
            "confidence": result["primary"]["confidence"],  # 置信度
            "urgency": result["urgency"]["level"],  # 紧急度
            "wait_minutes": result["primary"]["queue"]["wait_minutes"],  # 等待
            "summary_en": result["summary_en"], "summary_zh": result["summary_zh"],  # 摘要
        })  # 结束
        _store().log(user["username"], "triage_submit", {"department": result["primary"]["id"],
                                                         "urgency": result["urgency"]["level"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/departments")  # 科室与排队指标
def departments():  # 视图函数
    """返回 8 个科室的说明、排队参数与当前估算等待。"""
    items = department_list()  # 计算
    waits = [item["queue"]["wait_minutes"] or 0 for item in items]  # 等待数组
    return jsonify({"ok": True, "data": {  # 返回
        "departments": items,  # 科室列表
        "avg_wait": round(sum(waits) / float(len(waits)), 1) if waits else 0,  # 平均等待
        "busiest": max(items, key=lambda it: (it["queue"]["utilization"] or 0))["id"] if items else None,  # 最忙科室
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 免责
    }})  # 结束


@bp.post("/engine/queue")  # 排队仿真 / 参数保存
def queue():  # 视图函数
    """计算给定 λ/μ/c 的 M/M/c 指标；管理员可 save=true 持久化到科室配置。"""
    data = request.get_json(silent=True) or {}  # 解析
    dept_id = str(data.get("department_id") or "internal")  # 科室
    config = department_config()  # 现有配置
    if dept_id not in config:  # 不存在
        return jsonify({"ok": False, "error": "unknown department"}), 400  # 400
    base = config[dept_id]  # 基准
    params = _sanitize_queue(data, base)  # 校验参数
    simulated = dict(base)  # 复制
    simulated.update(params)  # 应用参数
    stats = queue_stats(simulated)  # 计算指标
    stats["scenario"] = {"arrival_rate": params["arrival_rate"],  # 场景回显
                         "service_rate": params["service_rate"], "servers": params["servers"]}
    saved = False  # 是否已保存
    if data.get("save"):  # 请求保存
        user = _current_user()  # 当前用户
        if not user or user["role"] != "admin":  # 仅管理员
            return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
        store = _store()  # 仓库
        state = store.get_kv("triage_departments", {}) or {}  # 已有覆盖
        state[dept_id] = params  # 更新
        store.set_kv("triage_departments", state)  # 写回
        store.log(user["username"], "triage_queue_update", {"department": dept_id, "params": params})  # 审计
        saved = True  # 标记
    return jsonify({"ok": True, "data": {"department_id": dept_id, "queue": stats,  # 返回
                                         "saved": saved,  # 是否保存
                                         "departments": department_list()}})  # 顺便返回最新列表


@bp.get("/engine/history")  # 分诊历史
def history():  # 视图函数
    """返回当前用户最近的分诊记录，并给出科室分布统计。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    records = _store().list_records(user_id=user["id"], kind="triage", limit=60)  # 查询
    items = []  # 结果
    counts = {}  # 科室计数
    for rec in records:  # 遍历
        payload = rec.get("payload") or {}  # 数据
        items.append({"id": rec["id"], "at": rec.get("created_at"),  # 基础
                      "symptoms": payload.get("symptoms") or "",  # 症状
                      "department": payload.get("department"),  # 科室
                      "confidence": payload.get("confidence"),  # 置信度
                      "urgency": payload.get("urgency"),  # 紧急度
                      "wait_minutes": payload.get("wait_minutes"),  # 等待
                      "summary_en": payload.get("summary_en") or "",  # 英文摘要
                      "summary_zh": payload.get("summary_zh") or ""})  # 中文摘要
        key = payload.get("department") or "unknown"  # 计数键
        counts[key] = counts.get(key, 0) + 1  # 累加
    config = department_config()  # 科室名
    distribution = [{"id": key, "en": config.get(key, {}).get("en", key),  # 科室分布
                     "zh": config.get(key, {}).get("zh", key), "count": value}  # 计数
                    for key, value in sorted(counts.items(), key=lambda kv: -kv[1])]  # 降序
    return jsonify({"ok": True, "data": {"history": items, "distribution": distribution,  # 返回
                                         "total": len(items)}})  # 总数


@bp.get("/engine/redflags")  # 红旗症状清单
def redflags():  # 视图函数
    """返回红旗症状（前端用于展示“什么情况必须去急诊”）。"""
    items = [{"id": flag["id"], "en": flag["en"], "zh": flag["zh"], "examples": flag["words"][:4]}  # 每条
             for flag in RED_FLAGS]  # 遍历
    return jsonify({"ok": True, "data": {"red_flags": items}})  # 返回


@bp.get("/engine/model")  # 模型可解释信息
def model_info():  # 视图函数
    """返回决策树规则、特征名与 NB 词表规模，便于课程演示。"""
    return jsonify({"ok": True, "data": {  # 返回
        "tree_rules": TREE_RULES,  # 规则
        "features": TREE_FEATURES,  # 特征
        "vocab_size": len(DEPT_MODEL["vocab"]),  # NB 词表大小
        "classes": DEPT_MODEL["classes"],  # 类别
        "corpus_size": sum(len(v) for v in DEPT_CORPUS.values()),  # 语料条数
        "urgency_levels": [URGENCY_LEVELS[key] for key in sorted(URGENCY_LEVELS)],  # 等级
    }})  # 结束
