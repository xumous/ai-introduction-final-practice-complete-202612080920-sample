# -*- coding: utf-8 -*-
"""domain/engine.py —— “中医药方推荐与禁忌核查”的业务核心。

项目定位（对应《人工智能导论》课程要求）：
1. 知识图谱：症状 → 方剂 → 药材 → 禁忌，四类节点与四种关系，前端用分层 SVG 画出来；
2. TF-IDF + 余弦相似度：把“症状选择 + 自由文本”与 18 首经典方剂的主治描述做语义匹配，
   给出 Top3 推荐及匹配理由；
3. 一阶逻辑 / Horn 子句反向链（core.ai_logic.backward_chain）：把“十八反 / 十九畏”
   编码成事实与规则，用 Prolog 式证明逐条核查配伍禁忌，并输出证明过程；
4. 产生式规则：剂量超限、妊娠慎用、含毒性药材、煎服注意等风险提示。

设计原则：
- 完全离线，不调用大模型；
- 推荐必须有理由（命中了哪些症状）；禁忌必须逐条给出命中/未命中，不黑箱；
- 所有文案成对给出 *_en / *_zh。
"""

# 标准库
import re  # 正则：解析自由文本、拆分症状
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 复用公共算法库
from core.ai_logic import (  # 文本匹配 + 逻辑推理 + 知识图谱
    tfidf_fit,  # TF-IDF 训练
    tfidf_vector,  # 新文本向量化
    cosine,  # 余弦相似度
    tokenize,  # 分词
    backward_chain,  # Horn 子句反向链
    KnowledgeGraph,  # 轻量知识图谱
)  # 导入结束

# 蓝图对象：挂载到 /api 前缀下
bp = Blueprint("tcm_prescription_engine", __name__)

# ---------------------------------------------------------------------------
# 一、症状词典（30 个常见中医问诊症状）
# ---------------------------------------------------------------------------
# 每个症状包含 id、中英文名、同义词（用于自由文本匹配）与所属系统。
SYMPTOMS = [  # 症状列表
    {"id": "fever", "zh": "发热", "en": "Fever", "aliases_en": ["fever", "high temperature", "hot"],
     "aliases_zh": ["发热", "发烧", "身热"], "system": "exterior"},  # 表证发热
    {"id": "chills", "zh": "恶寒", "en": "Aversion to cold",
     "aliases_en": ["chills", "aversion to cold", "cold intolerance"], "aliases_zh": ["恶寒", "怕冷", "畏寒"],
     "system": "exterior"},  # 表证恶寒
    {"id": "headache", "zh": "头痛", "en": "Headache", "aliases_en": ["headache", "head pain"],
     "aliases_zh": ["头痛", "头疼"], "system": "head"},  # 头痛
    {"id": "cough", "zh": "咳嗽", "en": "Cough", "aliases_en": ["cough", "coughing"], "aliases_zh": ["咳嗽", "咳"],
     "system": "lung"},  # 咳嗽
    {"id": "sore_throat", "zh": "咽痛", "en": "Sore throat", "aliases_en": ["sore throat", "throat pain"],
     "aliases_zh": ["咽痛", "喉咙痛", "咽喉肿痛"], "system": "lung"},  # 咽痛
    {"id": "nasal_congestion", "zh": "鼻塞", "en": "Nasal congestion",
     "aliases_en": ["nasal congestion", "stuffy nose", "runny nose"], "aliases_zh": ["鼻塞", "流涕", "鼻涕"],
     "system": "lung"},  # 鼻塞
    {"id": "fatigue", "zh": "乏力", "en": "Fatigue", "aliases_en": ["fatigue", "tiredness", "weakness"],
     "aliases_zh": ["乏力", "疲乏", "疲倦", "无力"], "system": "qi"},  # 气虚乏力
    {"id": "poor_appetite", "zh": "食欲不振", "en": "Poor appetite",
     "aliases_en": ["poor appetite", "no appetite", "loss of appetite"], "aliases_zh": ["食欲不振", "纳差", "不想吃饭"],
     "system": "spleen"},  # 脾虚纳差
    {"id": "diarrhea", "zh": "腹泻", "en": "Diarrhea", "aliases_en": ["diarrhea", "loose stools"],
     "aliases_zh": ["腹泻", "便溏", "拉肚子"], "system": "spleen"},  # 脾虚泄泻
    {"id": "constipation", "zh": "便秘", "en": "Constipation", "aliases_en": ["constipation", "no bowel movement"],
     "aliases_zh": ["便秘", "大便干"], "system": "intestine"},  # 便秘
    {"id": "abdominal_distension", "zh": "腹胀", "en": "Abdominal distension",
     "aliases_en": ["abdominal distension", "bloating"], "aliases_zh": ["腹胀", "脘腹胀满", "肚子胀"],
     "system": "spleen"},  # 腹胀
    {"id": "nausea", "zh": "恶心", "en": "Nausea", "aliases_en": ["nausea", "queasy"], "aliases_zh": ["恶心", "泛恶"],
     "system": "stomach"},  # 恶心
    {"id": "vomiting", "zh": "呕吐", "en": "Vomiting", "aliases_en": ["vomiting", "throwing up"],
     "aliases_zh": ["呕吐", "吐"], "system": "stomach"},  # 呕吐
    {"id": "insomnia", "zh": "失眠", "en": "Insomnia", "aliases_en": ["insomnia", "sleeplessness"],
     "aliases_zh": ["失眠", "睡不着", "多梦"], "system": "heart"},  # 失眠
    {"id": "palpitations", "zh": "心悸", "en": "Palpitations", "aliases_en": ["palpitations", "heart racing"],
     "aliases_zh": ["心悸", "心慌"], "system": "heart"},  # 心悸
    {"id": "dizziness", "zh": "头晕", "en": "Dizziness", "aliases_en": ["dizziness", "lightheaded", "vertigo"],
     "aliases_zh": ["头晕", "眩晕", "头昏"], "system": "head"},  # 头晕
    {"id": "dry_mouth", "zh": "口干", "en": "Dry mouth", "aliases_en": ["dry mouth", "thirsty"],
     "aliases_zh": ["口干", "口渴", "咽干"], "system": "fluid"},  # 口干
    {"id": "bitter_taste", "zh": "口苦", "en": "Bitter taste", "aliases_en": ["bitter taste", "bitter mouth"],
     "aliases_zh": ["口苦", "嘴里苦"], "system": "gallbladder"},  # 口苦
    {"id": "chest_oppression", "zh": "胸闷", "en": "Chest oppression",
     "aliases_en": ["chest oppression", "tight chest", "chest fullness"], "aliases_zh": ["胸闷", "胸中窒闷", "胸口闷"],
     "system": "chest"},  # 胸闷
    {"id": "low_mood", "zh": "情绪低落", "en": "Low mood", "aliases_en": ["low mood", "depression", "sadness"],
     "aliases_zh": ["情绪低落", "抑郁", "心情差"], "system": "liver"},  # 肝郁
    {"id": "irritability", "zh": "易怒", "en": "Irritability", "aliases_en": ["irritability", "short temper"],
     "aliases_zh": ["易怒", "烦躁", "急躁"], "system": "liver"},  # 肝火
    {"id": "edema", "zh": "水肿", "en": "Edema", "aliases_en": ["edema", "swelling"], "aliases_zh": ["水肿", "浮肿"],
     "system": "fluid"},  # 水肿
    {"id": "phlegm", "zh": "痰多", "en": "Excess phlegm", "aliases_en": ["phlegm", "sputum"],
     "aliases_zh": ["痰多", "咯痰", "有痰"], "system": "lung"},  # 痰湿
    {"id": "night_sweat", "zh": "盗汗", "en": "Night sweats", "aliases_en": ["night sweats", "night sweating"],
     "aliases_zh": ["盗汗", "夜间出汗"], "system": "yin"},  # 阴虚
    {"id": "lower_back_pain", "zh": "腰膝酸软", "en": "Sore lower back and knees",
     "aliases_en": ["lower back pain", "sore back", "weak knees"], "aliases_zh": ["腰膝酸软", "腰痛", "腰酸"],
     "system": "kidney"},  # 肾虚
    {"id": "irregular_menstruation", "zh": "月经不调", "en": "Irregular menstruation",
     "aliases_en": ["irregular menstruation", "irregular periods"], "aliases_zh": ["月经不调", "经期紊乱", "痛经"],
     "system": "blood"},  # 血分
    {"id": "cold_limbs", "zh": "四肢不温", "en": "Cold limbs", "aliases_en": ["cold limbs", "cold hands and feet"],
     "aliases_zh": ["四肢不温", "手脚冰凉", "畏寒肢冷"], "system": "yang"},  # 阳虚
    {"id": "thirst", "zh": "大渴", "en": "Strong thirst", "aliases_en": ["strong thirst", "very thirsty"],
     "aliases_zh": ["大渴", "烦渴", "特别渴"], "system": "fluid"},  # 热盛伤津
    {"id": "blurred_vision", "zh": "视物模糊", "en": "Blurred vision", "aliases_en": ["blurred vision", "poor vision"],
     "aliases_zh": ["视物模糊", "眼花", "目眩"], "system": "head"},  # 肝血不足
    {"id": "shortness_of_breath", "zh": "气短", "en": "Shortness of breath",
     "aliases_en": ["shortness of breath", "breathless"], "aliases_zh": ["气短", "少气", "喘"], "system": "qi"},  # 气虚
]  # 症状列表结束

# 症状 id -> 元信息
SYMPTOM_BY_ID = {item["id"]: item for item in SYMPTOMS}  # 索引

# ---------------------------------------------------------------------------
# 二、药材词典（含方剂用药材 + 仅用于禁忌核查的药材）
# ---------------------------------------------------------------------------
# 字段：key（英文/拼音）、zh/ en 名称、nature 四气、flavor 五味、meridian 归经、
#       dose 常用剂量范围、actions 功效、caution 注意事项。
HERBS = [  # 药材列表
    {"key": "mahuang", "zh": "麻黄", "en": "Ephedra", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、微苦", "meridian_en": "Lung, bladder", "meridian_zh": "肺、膀胱",
     "dose": [3, 10], "actions_en": "Releases the exterior, opens the lungs and calms wheezing.",
     "actions_zh": "发汗解表，宣肺平喘。",
     "caution_en": "Raise blood pressure and heart rate; avoid in hypertension and insomnia.",
     "caution_zh": "升高血压与心率，高血压、失眠者慎用。"},  # 麻黄
    {"key": "guizhi", "zh": "桂枝", "en": "Cassia twig", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent, sweet", "flavor_zh": "辛、甘", "meridian_en": "Heart, lung, bladder",
     "meridian_zh": "心、肺、膀胱", "dose": [3, 10],
     "actions_en": "Warms the channels, releases the exterior, promotes blood flow.",
     "actions_zh": "温通经脉，发汗解肌。", "caution_en": "Use with care in febrile disease with bleeding tendency.",
     "caution_zh": "温热病及有出血倾向者慎用。"},  # 桂枝
    {"key": "xingren", "zh": "杏仁", "en": "Apricot kernel", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Lung, large intestine", "meridian_zh": "肺、大肠",
     "dose": [5, 10], "actions_en": "Stops cough and calms wheezing, moistens the intestine.",
     "actions_zh": "止咳平喘，润肠通便。", "caution_en": "Contains amygdalin; do not exceed the standard dose.",
     "caution_zh": "含苦杏仁苷，不可超量。"},  # 杏仁
    {"key": "gancao", "zh": "甘草", "en": "Licorice root", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Heart, lung, spleen, stomach",
     "meridian_zh": "心、肺、脾、胃", "dose": [2, 10],
     "actions_en": "Harmonises the formula, tonifies qi, relieves urgency.",
     "actions_zh": "调和诸药，补脾益气，缓急止痛。",
     "caution_en": "Long use causes fluid retention; incompatible with Gansui, Daji, Haizao, Yuanhua.",
     "caution_zh": "久服易水肿；与甘遂、大戟、海藻、芫花相反。"},  # 甘草
    {"key": "baishao", "zh": "白芍", "en": "White peony root", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, sour", "flavor_zh": "苦、酸", "meridian_en": "Liver, spleen", "meridian_zh": "肝、脾",
     "dose": [6, 15], "actions_en": "Nourishes blood, softens the liver, relieves pain.",
     "actions_zh": "养血柔肝，缓急止痛。", "caution_en": "Incompatible with Lilu.", "caution_zh": "与藜芦相反。"},  # 白芍
    {"key": "shengjiang", "zh": "生姜", "en": "Fresh ginger", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Lung, spleen, stomach", "meridian_zh": "肺、脾、胃",
     "dose": [3, 10], "actions_en": "Releases the exterior, warms the middle, stops vomiting.",
     "actions_zh": "解表散寒，温中止呕。", "caution_en": "Use with care in heat syndromes.", "caution_zh": "热证慎用。"},
    # 生姜
    {"key": "dazao", "zh": "大枣", "en": "Jujube", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Sweet",
     "flavor_zh": "甘", "meridian_en": "Spleen, stomach", "meridian_zh": "脾、胃", "dose": [6, 15],
     "actions_en": "Tonifies the spleen, nourishes blood, harmonises the formula.", "actions_zh": "补中益气，养血安神。",
     "caution_en": "May cause bloating in damp-phlegm patterns.", "caution_zh": "湿痰内盛者易腹胀。"},  # 大枣
    {"key": "jinyinhua", "zh": "金银花", "en": "Honeysuckle flower", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Lung, heart, stomach", "meridian_zh": "肺、心、胃",
     "dose": [10, 15], "actions_en": "Clears heat and resolves toxicity.", "actions_zh": "清热解毒，疏散风热。",
     "caution_en": "Use with care in spleen deficiency with cold.", "caution_zh": "脾胃虚寒者慎用。"},  # 金银花
    {"key": "lianqiao", "zh": "连翘", "en": "Forsythia fruit", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Heart, lung, gallbladder", "meridian_zh": "心、肺、胆",
     "dose": [6, 15], "actions_en": "Clears heat, resolves toxicity, disperses clumps.",
     "actions_zh": "清热解毒，消肿散结。", "caution_en": "Avoid in cold-deficiency diarrhoea.",
     "caution_zh": "虚寒泄泻者忌用。"},  # 连翘
    {"key": "bohe", "zh": "薄荷", "en": "Peppermint", "nature_en": "Cool", "nature_zh": "凉", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Lung, liver", "meridian_zh": "肺、肝", "dose": [3, 6],
     "actions_en": "Disperses wind-heat, clears the head, soothes the throat.", "actions_zh": "疏散风热，清利头目，利咽。",
     "caution_en": "Add near the end of decoction; use with care when sweating easily.",
     "caution_zh": "后下；表虚多汗者慎用。"},  # 薄荷
    {"key": "jiegeng", "zh": "桔梗", "en": "Platycodon root", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Lung", "meridian_zh": "肺", "dose": [3, 10],
     "actions_en": "Opens the lungs, guides other herbs upward, benefits the throat.",
     "actions_zh": "宣肺利咽，载药上行。", "caution_en": "Use with care in blood-spitting or chronic cough.",
     "caution_zh": "咯血者慎用。"},  # 桔梗
    {"key": "niubangzi", "zh": "牛蒡子", "en": "Burdock seed", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Lung, stomach", "meridian_zh": "肺、胃",
     "dose": [6, 12], "actions_en": "Disperses wind-heat, benefits the throat, resolves toxicity.",
     "actions_zh": "疏散风热，利咽消肿。", "caution_en": "May loosen stools; avoid in diarrhoea.",
     "caution_zh": "性偏滑肠，腹泻者慎用。"},  # 牛蒡子
    {"key": "chaihu", "zh": "柴胡", "en": "Bupleurum root", "nature_en": "Cool", "nature_zh": "微寒",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Liver, gallbladder", "meridian_zh": "肝、胆",
     "dose": [3, 12], "actions_en": "Harmonises shaoyang, raises yang qi, soothes the liver.",
     "actions_zh": "和解少阳，升举阳气，疏肝解郁。",
     "caution_en": "High doses may irritate the stomach; use with care in yin deficiency.",
     "caution_zh": "大剂量易伤胃，阴虚者慎用。"},  # 柴胡
    {"key": "huangqin", "zh": "黄芩", "en": "Scutellaria root", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Lung, gallbladder, stomach", "meridian_zh": "肺、胆、胃",
     "dose": [3, 12], "actions_en": "Clears heat and dries dampness, calms the fetus.",
     "actions_zh": "清热燥湿，泻火解毒，安胎。", "caution_en": "Avoid in spleen-stomach cold deficiency.",
     "caution_zh": "脾胃虚寒者忌用。"},  # 黄芩
    {"key": "renshen", "zh": "人参", "en": "Ginseng", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Sweet, slightly bitter", "flavor_zh": "甘、微苦", "meridian_en": "Spleen, lung, heart",
     "meridian_zh": "脾、肺、心", "dose": [3, 9],
     "actions_en": "Strongly tonifies original qi, restores the pulse, calms the spirit.",
     "actions_zh": "大补元气，复脉固脱，安神。",
     "caution_en": "Incompatible with Lilu; incompatible with Wulingzhi (mutual restraint).",
     "caution_zh": "与藜芦相反；与五灵脂相畏。"},  # 人参
    {"key": "banxia", "zh": "半夏", "en": "Pinellia tuber", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Spleen, stomach, lung", "meridian_zh": "脾、胃、肺",
     "dose": [3, 9], "actions_en": "Dries dampness, transforms phlegm, stops vomiting.",
     "actions_zh": "燥湿化痰，降逆止呕。",
     "caution_en": "Raw tuber is toxic; use the prepared form; incompatible with Chuanwu.",
     "caution_zh": "生品有毒，须用制品；与川乌相反。"},  # 半夏
    {"key": "shigao", "zh": "石膏", "en": "Gypsum", "nature_en": "Very cold", "nature_zh": "大寒",
     "flavor_en": "Pungent, sweet", "flavor_zh": "辛、甘", "meridian_en": "Lung, stomach", "meridian_zh": "肺、胃",
     "dose": [15, 60], "actions_en": "Clears qi-level heat, drains fire, relieves thirst.",
     "actions_zh": "清热泻火，除烦止渴。", "caution_en": "Contraindicated in deficiency-cold without real heat.",
     "caution_zh": "无实热及虚寒证禁用。"},  # 石膏
    {"key": "zhimu", "zh": "知母", "en": "Anemarrhena rhizome", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter, sweet", "flavor_zh": "苦、甘", "meridian_en": "Lung, stomach, kidney",
     "meridian_zh": "肺、胃、肾", "dose": [6, 12], "actions_en": "Clears heat, nourishes yin, moistens dryness.",
     "actions_zh": "清热泻火，滋阴润燥。", "caution_en": "May cause loose stools; avoid in spleen deficiency.",
     "caution_zh": "易致便溏，脾虚者慎用。"},  # 知母
    {"key": "dahuang", "zh": "大黄", "en": "Rhubarb root", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Spleen, stomach, large intestine, liver",
     "meridian_zh": "脾、胃、大肠、肝", "dose": [3, 12], "actions_en": "Purges heat, moves stool, clears damp-heat.",
     "actions_zh": "泻热通便，清热燥湿。", "caution_en": "Contraindicated in pregnancy and during menstruation.",
     "caution_zh": "孕妇及月经期禁用。"},  # 大黄
    {"key": "mangxiao", "zh": "芒硝", "en": "Glauber's salt", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Salty, bitter", "flavor_zh": "咸、苦", "meridian_en": "Stomach, large intestine",
     "meridian_zh": "胃、大肠", "dose": [3, 10], "actions_en": "Softens hardness and purges stool.",
     "actions_zh": "软坚泻下，清热消肿。", "caution_en": "Contraindicated in pregnancy.", "caution_zh": "孕妇禁用。"},
    # 芒硝
    {"key": "zhishi", "zh": "枳实", "en": "Immature bitter orange", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Spleen, stomach", "meridian_zh": "脾、胃",
     "dose": [3, 10], "actions_en": "Breaks qi stagnation, removes fullness.", "actions_zh": "破气消积，化痰除痞。",
     "caution_en": "Contraindicated in pregnancy.", "caution_zh": "孕妇慎用。"},  # 枳实
    {"key": "houpo", "zh": "厚朴", "en": "Magnolia bark", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Spleen, stomach, lung",
     "meridian_zh": "脾、胃、肺", "dose": [3, 10], "actions_en": "Dries dampness, moves qi, relieves fullness.",
     "actions_zh": "燥湿消痰，下气除满。", "caution_en": "Contraindicated in pregnancy.", "caution_zh": "孕妇慎用。"},
    # 厚朴
    {"key": "baizhu", "zh": "白术", "en": "Atractylodes rhizome", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Bitter, sweet", "flavor_zh": "苦、甘", "meridian_en": "Spleen, stomach", "meridian_zh": "脾、胃",
     "dose": [6, 12], "actions_en": "Tonifies the spleen, dries dampness, calms the fetus.",
     "actions_zh": "健脾益气，燥湿利水，安胎。", "caution_en": "Use with care in yin deficiency with heat.",
     "caution_zh": "阴虚内热者慎用。"},  # 白术
    {"key": "fuling", "zh": "茯苓", "en": "Poria", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Sweet, bland", "flavor_zh": "甘、淡", "meridian_en": "Heart, spleen, kidney",
     "meridian_zh": "心、脾、肾", "dose": [9, 15],
     "actions_en": "Drains dampness, strengthens the spleen, calms the spirit.", "actions_zh": "利水渗湿，健脾宁心。",
     "caution_en": "Use with care in dry yin-deficiency patterns.", "caution_zh": "阴虚津少者慎用。"},  # 茯苓
    {"key": "huangqi", "zh": "黄芪", "en": "Astragalus root", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Spleen, lung", "meridian_zh": "脾、肺", "dose": [9, 30],
     "actions_en": "Tonifies qi, raises yang, stabilises the exterior, promotes healing.",
     "actions_zh": "补气升阳，固表止汗，托毒生肌。",
     "caution_en": "Use with care in yin deficiency with heat or unresolved exterior.",
     "caution_zh": "阴虚火旺、表实邪盛者慎用。"},  # 黄芪
    {"key": "danggui", "zh": "当归", "en": "Angelica sinensis", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Sweet, pungent", "flavor_zh": "甘、辛", "meridian_en": "Liver, heart, spleen",
     "meridian_zh": "肝、心、脾", "dose": [6, 12], "actions_en": "Tonifies and moves blood, regulates menstruation.",
     "actions_zh": "补血活血，调经止痛。",
     "caution_en": "Use with care in diarrhoea or profuse menstruation caused by heat.",
     "caution_zh": "湿盛、热盛出血者慎用。"},  # 当归
    {"key": "chenpi", "zh": "陈皮", "en": "Tangerine peel", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Spleen, stomach, lung",
     "meridian_zh": "脾、胃、肺", "dose": [3, 10], "actions_en": "Regulates qi, dries dampness, transforms phlegm.",
     "actions_zh": "理气健脾，燥湿化痰。", "caution_en": "Use with care in qi and yin deficiency.",
     "caution_zh": "气虚、阴虚者慎用。"},  # 陈皮
    {"key": "shudihuang", "zh": "熟地黄", "en": "Prepared rehmannia", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Liver, kidney", "meridian_zh": "肝、肾", "dose": [9, 30],
     "actions_en": "Nourishes blood, enriches yin and essence.", "actions_zh": "补血滋阴，填精益髓。",
     "caution_en": "Cloying; use with care when phlegm-damp or poor digestion is present.",
     "caution_zh": "滋腻碍胃，痰湿、消化不良者慎用。"},  # 熟地黄
    {"key": "chuanxiong", "zh": "川芎", "en": "Ligusticum", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Liver, gallbladder, pericardium",
     "meridian_zh": "肝、胆、心包", "dose": [3, 10], "actions_en": "Moves qi and blood, dispels wind, relieves pain.",
     "actions_zh": "活血行气，祛风止痛。", "caution_en": "Contraindicated in pregnancy and in excess bleeding.",
     "caution_zh": "孕妇及出血过多者禁用。"},  # 川芎
    {"key": "shanzhuyu", "zh": "山茱萸", "en": "Cornus fruit", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Sour, astringent", "flavor_zh": "酸、涩", "meridian_en": "Liver, kidney", "meridian_zh": "肝、肾",
     "dose": [6, 12], "actions_en": "Tonifies the liver and kidney, astringes essence.",
     "actions_zh": "补益肝肾，收敛固涩。", "caution_en": "Avoid in damp-heat or when urination is difficult.",
     "caution_zh": "湿热、小便不利者不宜。"},  # 山茱萸
    {"key": "shanyao", "zh": "山药", "en": "Chinese yam", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Spleen, lung, kidney", "meridian_zh": "脾、肺、肾",
     "dose": [9, 30], "actions_en": "Tonifies spleen, lung and kidney qi and yin.", "actions_zh": "健脾补肺，固肾益精。",
     "caution_en": "Use with care in damp-heat accumulation.", "caution_zh": "湿热壅盛者慎用。"},  # 山药
    {"key": "zexie", "zh": "泽泻", "en": "Alisma rhizome", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Sweet, bland", "flavor_zh": "甘、淡", "meridian_en": "Kidney, bladder", "meridian_zh": "肾、膀胱",
     "dose": [6, 12], "actions_en": "Promotes urination, drains damp-heat.", "actions_zh": "利水渗湿，泄热。",
     "caution_en": "Use with care in kidney deficiency without dampness.", "caution_zh": "肾虚精滑者慎用。"},  # 泽泻
    {"key": "mudanpi", "zh": "牡丹皮", "en": "Tree peony bark", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Heart, liver, kidney",
     "meridian_zh": "心、肝、肾", "dose": [6, 12], "actions_en": "Clears heat, cools blood, moves blood stasis.",
     "actions_zh": "清热凉血，活血化瘀。",
     "caution_en": "Contraindicated in pregnancy; use with care in excessive menstruation.",
     "caution_zh": "孕妇及月经过多者慎用。"},  # 牡丹皮
    {"key": "dangshen", "zh": "党参", "en": "Codonopsis", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Spleen, lung", "meridian_zh": "脾、肺", "dose": [9, 15],
     "actions_en": "Tonifies the middle qi, nourishes blood and body fluids.", "actions_zh": "补中益气，养血生津。",
     "caution_en": "Incompatible with Lilu.", "caution_zh": "与藜芦相反。"},  # 党参
    {"key": "suanzaoren", "zh": "酸枣仁", "en": "Sour jujube seed", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Sweet, sour", "flavor_zh": "甘、酸", "meridian_en": "Heart, liver, gallbladder",
     "meridian_zh": "心、肝、胆", "dose": [9, 15], "actions_en": "Nourishes the heart, calms the spirit, stops sweating.",
     "actions_zh": "养心补肝，宁心安神，敛汗。", "caution_en": "Use with care in excess-heat patterns.",
     "caution_zh": "实热者慎用。"},  # 酸枣仁
    {"key": "cangzhu", "zh": "苍术", "en": "Atractylodes lancea", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Spleen, stomach, liver",
     "meridian_zh": "脾、胃、肝", "dose": [3, 10],
     "actions_en": "Dries dampness, strengthens the spleen, dispels wind-damp.", "actions_zh": "燥湿健脾，祛风散寒。",
     "caution_en": "Use with care in yin deficiency with heat.", "caution_zh": "阴虚内热者慎用。"},  # 苍术
    {"key": "huoxiang", "zh": "藿香", "en": "Agastache", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Spleen, stomach, lung", "meridian_zh": "脾、胃、肺",
     "dose": [5, 10], "actions_en": "Transforms dampness, harmonises the middle, relieves summer-heat.",
     "actions_zh": "化湿和中，解暑发表。", "caution_en": "Use with care in yin deficiency with fire.",
     "caution_zh": "阴虚火旺者慎用。"},  # 藿香
    {"key": "zisu", "zh": "紫苏", "en": "Perilla leaf", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Lung, spleen", "meridian_zh": "肺、脾", "dose": [5, 10],
     "actions_en": "Releases the exterior, moves qi, harmonises the stomach.", "actions_zh": "解表散寒，行气和胃。",
     "caution_en": "Use with care in qi deficiency with excessive sweating.", "caution_zh": "气虚多汗者慎用。"},  # 紫苏
    {"key": "taoren", "zh": "桃仁", "en": "Peach kernel", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Bitter, sweet", "flavor_zh": "苦、甘", "meridian_en": "Heart, liver, large intestine",
     "meridian_zh": "心、肝、大肠", "dose": [5, 10], "actions_en": "Moves blood, breaks stasis, moistens the intestine.",
     "actions_zh": "活血祛瘀，润肠通便。", "caution_en": "Contraindicated in pregnancy.", "caution_zh": "孕妇禁用。"},
    # 桃仁
    {"key": "honghua", "zh": "红花", "en": "Safflower", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Heart, liver", "meridian_zh": "心、肝", "dose": [3, 10],
     "actions_en": "Invigorates blood, dispels stasis, opens the channels.", "actions_zh": "活血通经，散瘀止痛。",
     "caution_en": "Contraindicated in pregnancy and in excess bleeding.", "caution_zh": "孕妇及出血性疾病禁用。"},  # 红花
    {"key": "shengdihuang", "zh": "生地黄", "en": "Raw rehmannia", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Sweet, bitter", "flavor_zh": "甘、苦", "meridian_en": "Heart, liver, kidney",
     "meridian_zh": "心、肝、肾", "dose": [9, 15], "actions_en": "Clears heat, cools blood, nourishes yin and fluids.",
     "actions_zh": "清热凉血，养阴生津。", "caution_en": "May cause loose stools; use with care in spleen deficiency.",
     "caution_zh": "性寒滑肠，脾虚者慎用。"},  # 生地黄
    {"key": "chishao", "zh": "赤芍", "en": "Red peony root", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Liver", "meridian_zh": "肝", "dose": [6, 12],
     "actions_en": "Clears heat, cools blood, dispels stasis.", "actions_zh": "清热凉血，散瘀止痛。",
     "caution_en": "Incompatible with Lilu; contraindicated in pregnancy.", "caution_zh": "与藜芦相反；孕妇慎用。"},  # 赤芍
    {"key": "tianma", "zh": "天麻", "en": "Gastrodia", "nature_en": "Neutral", "nature_zh": "平", "flavor_en": "Sweet",
     "flavor_zh": "甘", "meridian_en": "Liver", "meridian_zh": "肝", "dose": [3, 10],
     "actions_en": "Calms the liver, extinguishes wind, relieves dizziness.", "actions_zh": "平抑肝阳，息风止痉。",
     "caution_en": "Use with care in fluid deficiency with dry blood.", "caution_zh": "津液衰少、血虚者慎用。"},  # 天麻
    {"key": "gouteng", "zh": "钩藤", "en": "Uncaria", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Sweet", "flavor_zh": "甘", "meridian_en": "Liver, pericardium", "meridian_zh": "肝、心包",
     "dose": [10, 15], "actions_en": "Calms the liver, extinguishes wind, clears heat.",
     "actions_zh": "清热平肝，息风定惊。", "caution_en": "Add near the end of decoction; avoid prolonged boiling.",
     "caution_zh": "后下，不宜久煎。"},  # 钩藤
    {"key": "fangfeng", "zh": "防风", "en": "Saposhnikovia", "nature_en": "Slightly warm", "nature_zh": "微温",
     "flavor_en": "Pungent, sweet", "flavor_zh": "辛、甘", "meridian_en": "Bladder, liver, spleen",
     "meridian_zh": "膀胱、肝、脾", "dose": [5, 10],
     "actions_en": "Releases the exterior, dispels wind-damp, relieves pain.", "actions_zh": "祛风解表，胜湿止痛。",
     "caution_en": "Use with care in yin deficiency with heat.", "caution_zh": "阴虚火旺者慎用。"},  # 防风
    {"key": "danshen", "zh": "丹参", "en": "Salvia", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Heart, liver", "meridian_zh": "心、肝", "dose": [9, 15],
     "actions_en": "Invigorates blood, dispels stasis, calms the spirit.", "actions_zh": "活血祛瘀，凉血消痈，安神。",
     "caution_en": "Incompatible with Lilu.", "caution_zh": "与藜芦相反。"},  # 丹参
    # ---------- 以下药材主要用于“十八反 / 十九畏”核查，不在内置方剂中 ----------
    {"key": "gansui", "zh": "甘遂", "en": "Kansui root", "nature_en": "Cold", "nature_zh": "寒", "flavor_en": "Bitter",
     "flavor_zh": "苦", "meridian_en": "Lung, kidney, large intestine", "meridian_zh": "肺、肾、大肠", "dose": [0.5, 1.5],
     "actions_en": "Drives out water and phlegm; toxic, used cautiously.", "actions_zh": "泻水逐饮，消肿散结；有毒，慎用。",
     "caution_en": "Toxic; contraindicated in pregnancy; incompatible with Licorice.",
     "caution_zh": "有毒，孕妇禁用；与甘草相反。"},  # 甘遂
    {"key": "daji", "zh": "大戟", "en": "Knoxia root", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Lung, spleen, kidney",
     "meridian_zh": "肺、脾、肾", "dose": [1, 3], "actions_en": "Drives out water, resolves swelling; toxic.",
     "actions_zh": "泻水逐饮，消肿散结；有毒。", "caution_en": "Incompatible with Licorice; contraindicated in pregnancy.",
     "caution_zh": "与甘草相反；孕妇禁用。"},  # 大戟
    {"key": "haizao", "zh": "海藻", "en": "Sargassum", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter, salty", "flavor_zh": "苦、咸", "meridian_en": "Liver, stomach, kidney",
     "meridian_zh": "肝、胃、肾", "dose": [6, 12], "actions_en": "Resolves phlegm, softens hardness, reduces swelling.",
     "actions_zh": "消痰软坚散结，利水消肿。", "caution_en": "Incompatible with Licorice.", "caution_zh": "与甘草相反。"},
    # 海藻
    {"key": "yuanhua", "zh": "芫花", "en": "Daphne flower", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Lung, spleen, kidney",
     "meridian_zh": "肺、脾、肾", "dose": [1, 3], "actions_en": "Drives out water; toxic.",
     "actions_zh": "泻水逐饮，杀虫疗疮；有毒。", "caution_en": "Incompatible with Licorice; contraindicated in pregnancy.",
     "caution_zh": "与甘草相反；孕妇禁用。"},  # 芫花
    {"key": "chuanwu", "zh": "川乌", "en": "Aconite root", "nature_en": "Hot", "nature_zh": "热",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Heart, liver, kidney, spleen",
     "meridian_zh": "心、肝、肾、脾", "dose": [1.5, 3],
     "actions_en": "Dispels wind-damp, warms the channels, relieves pain; toxic.",
     "actions_zh": "祛风除湿，温经止痛；有毒。",
     "caution_en": "Toxic; must be prepared and decocted first; incompatible with Pinellia, Trichosanthes and Fritillaria.",
     "caution_zh": "有毒，须炮制并先煎；与半夏、瓜蒌、贝母相反。"},  # 川乌
    {"key": "beimu", "zh": "贝母", "en": "Fritillaria", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, sweet", "flavor_zh": "苦、甘", "meridian_en": "Lung, heart", "meridian_zh": "肺、心",
     "dose": [3, 10], "actions_en": "Clears heat, transforms phlegm, resolves masses.",
     "actions_zh": "清热化痰，散结消痈。", "caution_en": "Incompatible with Aconite.", "caution_zh": "与乌头相反。"},  # 贝母
    {"key": "gualou", "zh": "瓜蒌", "en": "Trichosanthes fruit", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Sweet, bitter", "flavor_zh": "甘、苦", "meridian_en": "Lung, stomach, large intestine",
     "meridian_zh": "肺、胃、大肠", "dose": [9, 15], "actions_en": "Clears heat, transforms phlegm, widens the chest.",
     "actions_zh": "清热化痰，宽胸散结。", "caution_en": "Incompatible with Aconite; use with care in spleen deficiency.",
     "caution_zh": "与乌头相反；脾虚者慎用。"},  # 瓜蒌
    {"key": "bailian", "zh": "白蔹", "en": "Ampelopsis", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Heart, stomach", "meridian_zh": "心、胃",
     "dose": [5, 10], "actions_en": "Clears heat, resolves toxicity, reduces swelling.",
     "actions_zh": "清热解毒，消痈散结。", "caution_en": "Incompatible with Aconite.", "caution_zh": "与乌头相反。"},  # 白蔹
    {"key": "baiji", "zh": "白及", "en": "Bletilla", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Bitter, sweet, astringent", "flavor_zh": "苦、甘、涩", "meridian_en": "Lung, liver, stomach",
     "meridian_zh": "肺、肝、胃", "dose": [6, 15], "actions_en": "Stops bleeding, promotes tissue healing.",
     "actions_zh": "收敛止血，消肿生肌。", "caution_en": "Incompatible with Aconite.", "caution_zh": "与乌头相反。"},  # 白及
    {"key": "lilu", "zh": "藜芦", "en": "Veratrum", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Lung, liver, stomach",
     "meridian_zh": "肺、肝、胃", "dose": [0.3, 1], "actions_en": "Emetic and expectorant; toxic, rarely used.",
     "actions_zh": "涌吐风痰，杀虫；有毒，少用。",
     "caution_en": "Toxic; incompatible with Ginseng, Salvia, Scrophularia, Asarum and Peony.",
     "caution_zh": "有毒；与人参、丹参、玄参、细辛、芍药相反。"},  # 藜芦
    {"key": "xuanshen", "zh": "玄参", "en": "Scrophularia", "nature_en": "Slightly cold", "nature_zh": "微寒",
     "flavor_en": "Sweet, bitter, salty", "flavor_zh": "甘、苦、咸", "meridian_en": "Lung, stomach, kidney",
     "meridian_zh": "肺、胃、肾", "dose": [9, 15], "actions_en": "Clears heat, cools blood, nourishes yin.",
     "actions_zh": "清热凉血，滋阴解毒。", "caution_en": "Incompatible with Lilu; use with care in spleen deficiency.",
     "caution_zh": "与藜芦相反；脾虚者慎用。"},  # 玄参
    {"key": "xixin", "zh": "细辛", "en": "Asarum", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Heart, lung, kidney", "meridian_zh": "心、肺、肾", "dose": [1, 3],
     "actions_en": "Dispels wind-cold, relieves pain, opens the orifices.", "actions_zh": "祛风散寒，通窍止痛。",
     "caution_en": "Incompatible with Lilu; do not exceed 3 g per dose.", "caution_zh": "与藜芦相反；单次不超过 3 克。"},
    # 细辛
    {"key": "liuhuang", "zh": "硫黄", "en": "Sulfur", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Sour",
     "flavor_zh": "酸", "meridian_en": "Kidney, large intestine", "meridian_zh": "肾、大肠", "dose": [1, 3],
     "actions_en": "Warms yang, expels cold; external use for scabies.", "actions_zh": "补火助阳，外用杀虫。",
     "caution_en": "Mutually restrained by Mirabilite.", "caution_zh": "与朴硝相畏。"},  # 硫黄
    {"key": "puxiao", "zh": "朴硝", "en": "Mirabilite", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Salty, bitter", "flavor_zh": "咸、苦", "meridian_en": "Stomach, large intestine",
     "meridian_zh": "胃、大肠", "dose": [3, 10], "actions_en": "Purges stool, clears heat.",
     "actions_zh": "泻热通便，润燥软坚。", "caution_en": "Restrains Sulfur; contraindicated in pregnancy.",
     "caution_zh": "畏硫黄；孕妇禁用。"},  # 朴硝
    {"key": "dingxiang", "zh": "丁香", "en": "Clove", "nature_en": "Warm", "nature_zh": "温", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Spleen, stomach, lung, kidney", "meridian_zh": "脾、胃、肺、肾", "dose": [1, 3],
     "actions_en": "Warms the middle, descends rebellious qi, reinforces yang.", "actions_zh": "温中降逆，补肾助阳。",
     "caution_en": "Mutually restrained by Curcuma.", "caution_zh": "与郁金相畏。"},  # 丁香
    {"key": "yujin", "zh": "郁金", "en": "Curcuma", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Pungent, bitter", "flavor_zh": "辛、苦", "meridian_en": "Liver, heart, lung",
     "meridian_zh": "肝、心、肺", "dose": [3, 10], "actions_en": "Moves qi, dispels stasis, cools blood.",
     "actions_zh": "活血止痛，行气解郁，凉血。", "caution_en": "Restrains Clove; incompatible with Lilu.",
     "caution_zh": "畏丁香；与藜芦相反。"},  # 郁金
    {"key": "sanleng", "zh": "三棱", "en": "Sparganium", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Bitter, pungent", "flavor_zh": "苦、辛", "meridian_en": "Liver, spleen", "meridian_zh": "肝、脾",
     "dose": [3, 10], "actions_en": "Breaks blood stasis, moves qi, reduces accumulation.",
     "actions_zh": "破血行气，消积止痛。", "caution_en": "Mutually restrained by Nitrum; contraindicated in pregnancy.",
     "caution_zh": "与牙硝相畏；孕妇禁用。"},  # 三棱
    {"key": "yaxiao", "zh": "牙硝", "en": "Nitrum", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Salty, bitter", "flavor_zh": "咸、苦", "meridian_en": "Stomach, large intestine",
     "meridian_zh": "胃、大肠", "dose": [3, 10], "actions_en": "Purges heat and softens hardness (refined mirabilite).",
     "actions_zh": "泻热通便，软坚散结（精制芒硝类）。",
     "caution_en": "Restrains Sparganium; contraindicated in pregnancy.", "caution_zh": "畏三棱；孕妇禁用。"},  # 牙硝
    {"key": "wulingzhi", "zh": "五灵脂", "en": "Trogopterus dung", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Bitter, sweet", "flavor_zh": "苦、甘", "meridian_en": "Liver", "meridian_zh": "肝", "dose": [3, 10],
     "actions_en": "Moves blood, relieves pain, dispels stasis.", "actions_zh": "活血止痛，化瘀止血。",
     "caution_en": "Mutually restrained by Ginseng.", "caution_zh": "畏人参。"},  # 五灵脂
    {"key": "rougui", "zh": "肉桂", "en": "Cinnamon bark", "nature_en": "Hot", "nature_zh": "大热",
     "flavor_en": "Pungent, sweet", "flavor_zh": "辛、甘", "meridian_en": "Kidney, spleen, heart, liver",
     "meridian_zh": "肾、脾、心、肝", "dose": [1, 5], "actions_en": "Warms the kidney and spleen, reinforces yang.",
     "actions_zh": "补火助阳，散寒止痛。", "caution_en": "Mutually restrained by Halloysite; use with care in pregnancy.",
     "caution_zh": "畏赤石脂；孕妇慎用。"},  # 肉桂
    {"key": "chishizhi", "zh": "赤石脂", "en": "Halloysite", "nature_en": "Warm", "nature_zh": "温",
     "flavor_en": "Sweet, sour, astringent", "flavor_zh": "甘、酸、涩", "meridian_en": "Stomach, large intestine",
     "meridian_zh": "胃、大肠", "dose": [9, 15], "actions_en": "Stops bleeding, astringes the intestine.",
     "actions_zh": "涩肠止泻，收敛止血。", "caution_en": "Restrains Cinnamon bark.", "caution_zh": "畏肉桂。"},  # 赤石脂
    {"key": "xijiao", "zh": "犀角", "en": "Rhino horn", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter, salty", "flavor_zh": "苦、咸", "meridian_en": "Heart, liver, stomach",
     "meridian_zh": "心、肝、胃", "dose": [0, 0],
     "actions_en": "Historical ingredient; banned in modern practice, use water-buffalo horn instead.",
     "actions_zh": "历史用药，现代已禁用，以水牛角代用。",
     "caution_en": "Banned; listed only for classical compatibility checking.",
     "caution_zh": "已禁用，仅用于古典配伍核查。"},  # 犀角
    {"key": "qianniu", "zh": "牵牛", "en": "Morning glory seed", "nature_en": "Cold", "nature_zh": "寒",
     "flavor_en": "Bitter", "flavor_zh": "苦", "meridian_en": "Lung, kidney, large intestine",
     "meridian_zh": "肺、肾、大肠", "dose": [3, 6], "actions_en": "Drives out water, purges stool; toxic.",
     "actions_zh": "泻水通便，消痰涤饮；有毒。",
     "caution_en": "Mutually restrained by Croton; contraindicated in pregnancy.", "caution_zh": "畏巴豆；孕妇禁用。"},
    # 牵牛
    {"key": "badou", "zh": "巴豆", "en": "Croton seed", "nature_en": "Hot", "nature_zh": "热", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Stomach, large intestine", "meridian_zh": "胃、大肠", "dose": [0.1, 0.3],
     "actions_en": "Drives out cold accumulation; highly toxic.", "actions_zh": "峻下冷积，逐水退肿；有大毒。",
     "caution_en": "Highly toxic; restrains Morning glory seed; contraindicated in pregnancy.",
     "caution_zh": "有大毒；畏牵牛；孕妇禁用。"},  # 巴豆
    {"key": "mituoseng", "zh": "密陀僧", "en": "Litharge", "nature_en": "Cool", "nature_zh": "凉",
     "flavor_en": "Salty, pungent", "flavor_zh": "咸、辛", "meridian_en": "Liver, spleen", "meridian_zh": "肝、脾",
     "dose": [0.3, 1], "actions_en": "External astringent; toxic lead compound.", "actions_zh": "外用收敛；含铅，有毒。",
     "caution_en": "Mutually restrained by Euphorbia; not for internal use.", "caution_zh": "畏狼毒；不可内服。"},  # 密陀僧
    {"key": "langdu", "zh": "狼毒", "en": "Euphorbia", "nature_en": "Neutral", "nature_zh": "平",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Liver, spleen", "meridian_zh": "肝、脾",
     "dose": [0.3, 1], "actions_en": "Resolves swelling and masses; toxic.", "actions_zh": "散结杀虫；有毒。",
     "caution_en": "Restrains Litharge; contraindicated in pregnancy.", "caution_zh": "畏密陀僧；孕妇禁用。"},  # 狼毒
    {"key": "shuiyin", "zh": "水银", "en": "Mercury", "nature_en": "Cold", "nature_zh": "寒", "flavor_en": "Pungent",
     "flavor_zh": "辛", "meridian_en": "Heart, kidney", "meridian_zh": "心、肾", "dose": [0, 0],
     "actions_en": "Highly toxic mercury; external use only in history.", "actions_zh": "剧毒汞制剂，历史上仅外用。",
     "caution_en": "Prohibited; restrains Arsenic.", "caution_zh": "已禁用；畏砒霜。"},  # 水银
    {"key": "pishuang", "zh": "砒霜", "en": "Arsenic trioxide", "nature_en": "Hot", "nature_zh": "热",
     "flavor_en": "Pungent", "flavor_zh": "辛", "meridian_en": "Lung, liver", "meridian_zh": "肺、肝", "dose": [0, 0],
     "actions_en": "Highly toxic arsenic; restricted to specific modern indications.",
     "actions_zh": "剧毒砷制剂，现代仅限特定适应症。", "caution_en": "Prohibited for self-medication; restrains Mercury.",
     "caution_zh": "严禁自行服用；畏水银。"},  # 砒霜
]  # 药材列表结束

# 药材索引：key / 中文名 / 英文名 均可查
HERB_BY_KEY = {item["key"]: item for item in HERBS}  # key 索引


def _find_herb(name):  # 按名称解析药材
    """支持 key、中文名、英文名与别名，返回药材字典或 None。"""
    if not name:  # 空输入
        return None  # 无结果
    text = str(name).strip()  # 去空白
    if text in HERB_BY_KEY:  # 直接是 key
        return HERB_BY_KEY[text]  # 返回
    low = text.lower()  # 小写
    for herb in HERBS:  # 遍历药材
        if text == herb["zh"] or low == herb["en"].lower():  # 中文名或英文名完全匹配
            return herb  # 返回
    for herb in HERBS:  # 二次遍历做子串匹配
        if herb["zh"] in text or low in herb["en"].lower():  # 子串命中
            return herb  # 返回
    return None  # 未找到


# ---------------------------------------------------------------------------
# 三、经典方剂（18 首），含组成、功效、主治、出处与加减法
# ---------------------------------------------------------------------------

FORMULAS = [  # 方剂列表
    {
        "key": "mahuang_tang", "zh": "麻黄汤", "en": "Ephedra Decoction",  # 名称
        "source": "《伤寒论》", "source_en": "Treatise on Cold Damage",  # 出处
        "symptoms": ["fever", "chills", "headache", "cough"],  # 主治症状
        "composition": [("mahuang", 9), ("guizhi", 6), ("xingren", 9), ("gancao", 3)],  # 组成
        "effects_en": "Releases wind-cold from the exterior and opens the lungs.",  # 功效
        "effects_zh": "发汗解表，宣肺平喘。",
        "indications_en": "Wind-cold exterior excess: fever, severe chills, no sweating, headache, body ache, wheezing cough.",
        # 主治
        "indications_zh": "外感风寒表实证：恶寒发热、无汗而喘、头身疼痛。",
        "decoction_en": "Decoct Ephedra first, then add the other herbs; take warm and cover up for mild sweating.",
        # 煎服
        "decoction_zh": "先煎麻黄去上沫，再入余药；温服并盖被取微汗。",
        "modifications": [
            {"symptom": "cough", "add_en": "Add bitter apricot kernel for stronger cough relief.",
             "add_zh": "咳甚加苦杏仁增强止咳。"},
            {"symptom": "nasal_congestion", "add_en": "Add magnolia flower to open the nose.",
             "add_zh": "鼻塞加辛夷通窍。"},
        ],
        "cautions_en": "Do not use in wind-heat, spontaneous sweating or hypertension.",  # 禁忌
        "cautions_zh": "风热表证、表虚自汗及高血压者不宜。",
    },
    {
        "key": "guizhi_tang", "zh": "桂枝汤", "en": "Cassia Twig Decoction",  # 名称
        "source": "《伤寒论》", "source_en": "Treatise on Cold Damage",  # 出处
        "symptoms": ["fever", "chills", "headache", "nasal_congestion"],  # 主治
        "composition": [("guizhi", 9), ("baishao", 9), ("shengjiang", 9), ("dazao", 12), ("gancao", 6)],  # 组成
        "effects_en": "Releases the exterior, harmonises the ying and wei levels.",  # 功效
        "effects_zh": "解肌发表，调和营卫。",
        "indications_en": "Wind-cold exterior deficiency with sweating, aversion to wind and a floating moderate pulse.",
        # 主治
        "indications_zh": "外感风寒表虚证：汗出恶风、脉浮缓。",
        "decoction_en": "Decoct and take warm, then drink a bowl of warm rice porridge to support the sweating.",  # 煎服
        "decoction_zh": "水煎温服，服后啜热稀粥以助发汗。",
        "modifications": [
            {"symptom": "cough", "add_en": "Add apricot kernel and platycodon for cough.",
             "add_zh": "咳嗽加杏仁、桔梗。"},
        ],
        "cautions_en": "Not for wind-heat with high fever and thirst.",  # 禁忌
        "cautions_zh": "风热高热、口渴者不宜。",
    },
    {
        "key": "yinqiao_san", "zh": "银翘散", "en": "Honeysuckle and Forsythia Powder",  # 名称
        "source": "《温病条辨》", "source_en": "Systematic Differentiation of Warm Diseases",  # 出处
        "symptoms": ["fever", "sore_throat", "cough", "headache"],  # 主治
        "composition": [("jinyinhua", 12), ("lianqiao", 12), ("bohe", 6), ("jiegeng", 6), ("niubangzi", 9),
                        ("gancao", 5)],  # 组成
        "effects_en": "Disperses wind-heat and resolves toxicity.",  # 功效
        "effects_zh": "辛凉透表，清热解毒。",
        "indications_en": "Early wind-heat: fever, slight aversion to cold, sore throat, cough, red throat.",  # 主治
        "indications_zh": "温病初起：发热微恶风寒、咽痛咳嗽、咽红。",
        "decoction_en": "Decoct the herbs, add peppermint near the end; take three times a day.",  # 煎服
        "decoction_zh": "水煎服，薄荷后下；日三服。",
        "modifications": [
            {"symptom": "cough", "add_en": "Add apricot kernel and fritillaria for severe cough.",
             "add_zh": "咳甚加杏仁、贝母。"},
            {"symptom": "dry_mouth", "add_en": "Add scrophularia to protect fluids.", "add_zh": "口干加玄参生津。"},
        ],
        "cautions_en": "Use with care in spleen deficiency with loose stools.",  # 禁忌
        "cautions_zh": "脾胃虚寒便溏者慎用。",
    },
    {
        "key": "xiaochaihu_tang", "zh": "小柴胡汤", "en": "Minor Bupleurum Decoction",  # 名称
        "source": "《伤寒论》", "source_en": "Treatise on Cold Damage",  # 出处
        "symptoms": ["bitter_taste", "dry_mouth", "nausea", "fever"],  # 主治
        "composition": [("chaihu", 12), ("huangqin", 9), ("renshen", 6), ("banxia", 9), ("shengjiang", 9),
                        ("gancao", 6)],  # 组成
        "effects_en": "Harmonises shaoyang and releases the half-exterior, half-interior.",  # 功效
        "effects_zh": "和解少阳，扶正祛邪。",
        "indications_en": "Shaoyang pattern: alternating chills and fever, bitter taste, dry throat, nausea, chest fullness.",
        # 主治
        "indications_zh": "少阳证：寒热往来、口苦咽干、恶心、胸胁苦满。",
        "decoction_en": "Decoct and take warm, three times a day.",  # 煎服
        "decoction_zh": "水煎温服，日三服。",
        "modifications": [
            {"symptom": "thirst", "add_en": "Add trichosanthes root to clear heat and generate fluids.",
             "add_zh": "口渴加天花粉清热生津。"},
            {"symptom": "cough", "add_en": "Add platycodon and tangerine peel for cough.",
             "add_zh": "咳嗽加桔梗、陈皮。"},
        ],
        "cautions_en": "Not for yin deficiency with heat or pure excess heat without shaoyang signs.",  # 禁忌
        "cautions_zh": "阴虚火旺、实热无少阳证者不宜。",
    },
    {
        "key": "baihu_tang", "zh": "白虎汤", "en": "White Tiger Decoction",  # 名称
        "source": "《伤寒论》", "source_en": "Treatise on Cold Damage",  # 出处
        "symptoms": ["fever", "thirst", "dry_mouth", "irritability"],  # 主治
        "composition": [("shigao", 30), ("zhimu", 12), ("gancao", 6)],  # 组成
        "effects_en": "Clears qi-level heat and drains fire.",  # 功效
        "effects_zh": "清热生津，除烦止渴。",
        "indications_en": "Qi-level heat excess: high fever, strong thirst, profuse sweating, irritable and a surging pulse.",
        # 主治
        "indications_zh": "气分热盛：高热、大渴、大汗、烦躁、脉洪大。",
        "decoction_en": "Decoct gypsum first for 20 minutes, then add the rest.",  # 煎服
        "decoction_zh": "石膏先煎 20 分钟，再入余药。",
        "modifications": [
            {"symptom": "cough", "add_en": "Add apricot kernel and fritillaria to descend lung qi.",
             "add_zh": "咳加杏仁、贝母降肺气。"},
        ],
        "cautions_en": "Contraindicated in deficiency-cold, and in fever without real heat.",  # 禁忌
        "cautions_zh": "虚寒证及无实热者禁用。",
    },
    {
        "key": "dachengqi_tang", "zh": "大承气汤", "en": "Major Ordering the Qi Decoction",  # 名称
        "source": "《伤寒论》", "source_en": "Treatise on Cold Damage",  # 出处
        "symptoms": ["constipation", "abdominal_distension", "fever"],  # 主治
        "composition": [("dahuang", 12), ("mangxiao", 9), ("zhishi", 12), ("houpo", 15)],  # 组成
        "effects_en": "Purges heat and moves stool, softens hardness.",  # 功效
        "effects_zh": "峻下热结，荡涤肠胃。",
        "indications_en": "Yang-ming bowel excess: constipation, abdominal fullness and pain, fever, foul breath.",
        # 主治
        "indications_zh": "阳明腑实：大便秘结、腹满硬痛、潮热谵语。",
        "decoction_en": "Decoct rhubarb and Glauber's salt separately and add at the end; stop once stools pass.",  # 煎服
        "decoction_zh": "大黄后下、芒硝烊化；得下即止，不可久服。",
        "modifications": [],
        "cautions_en": "Contraindicated in pregnancy, lactation, weakness and unclear bowel obstruction.",  # 禁忌
        "cautions_zh": "孕妇、哺乳期、体虚及不明原因肠梗阻禁用。",
    },
    {
        "key": "sijunzi_tang", "zh": "四君子汤", "en": "Four Gentlemen Decoction",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["fatigue", "poor_appetite", "shortness_of_breath", "diarrhea"],  # 主治
        "composition": [("renshen", 9), ("baizhu", 9), ("fuling", 9), ("gancao", 6)],  # 组成
        "effects_en": "Tonifies qi and strengthens the spleen.",  # 功效
        "effects_zh": "益气健脾。",
        "indications_en": "Spleen qi deficiency: fatigue, poor appetite, loose stools, pale tongue.",  # 主治
        "indications_zh": "脾胃气虚：面色萎白、食少便溏、气短乏力。",
        "decoction_en": "Decoct and take warm before meals.",  # 煎服
        "decoction_zh": "水煎温服，饭前服用。",
        "modifications": [
            {"symptom": "abdominal_distension", "add_en": "Add tangerine peel and costus to move qi.",
             "add_zh": "腹胀加陈皮、木香理气。"},
        ],
        "cautions_en": "Not for excess heat or damp-heat patterns.",  # 禁忌
        "cautions_zh": "实热、湿热内盛者不宜。",
    },
    {
        "key": "buzhong_yiqi_tang", "zh": "补中益气汤", "en": "Tonify the Middle and Raise Qi Decoction",  # 名称
        "source": "《脾胃论》", "source_en": "Treatise on the Spleen and Stomach",  # 出处
        "symptoms": ["fatigue", "poor_appetite", "dizziness", "shortness_of_breath"],  # 主治
        "composition": [("huangqi", 18), ("renshen", 9), ("baizhu", 9), ("danggui", 9), ("chenpi", 6), ("chaihu", 6),
                        ("gancao", 6)],  # 组成
        "effects_en": "Tonifies the middle qi and raises the sinking yang.",  # 功效
        "effects_zh": "补中益气，升阳举陷。",
        "indications_en": "Spleen qi sinking: fatigue, poor appetite, chronic diarrhoea, prolapse, dizziness.",  # 主治
        "indications_zh": "中气下陷：体倦乏力、食少便溏、久泻脱肛、头晕。",
        "decoction_en": "Decoct and take warm, twice a day.",  # 煎服
        "decoction_zh": "水煎温服，日二次。",
        "modifications": [
            {"symptom": "insomnia", "add_en": "Add sour jujube seed to calm the spirit.",
             "add_zh": "失眠加酸枣仁安神。"},
        ],
        "cautions_en": "Not for yin deficiency with heat or hypertension with liver fire.",  # 禁忌
        "cautions_zh": "阴虚火旺、肝阳上亢者不宜。",
    },
    {
        "key": "siwu_tang", "zh": "四物汤", "en": "Four Substances Decoction",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["irregular_menstruation", "dizziness", "palpitations", "blurred_vision"],  # 主治
        "composition": [("shudihuang", 12), ("danggui", 9), ("baishao", 9), ("chuanxiong", 6)],  # 组成
        "effects_en": "Nourishes and regulates blood.",  # 功效
        "effects_zh": "补血调血。",
        "indications_en": "Blood deficiency with irregular menstruation, pale face, dizziness and palpitations.",  # 主治
        "indications_zh": "营血虚滞：月经不调、面色无华、头晕心悸。",
        "decoction_en": "Decoct and take warm; avoid raw and cold food.",  # 煎服
        "decoction_zh": "水煎温服；忌生冷。",
        "modifications": [
            {"symptom": "cold_limbs", "add_en": "Add cassia twig and evodia to warm the channels.",
             "add_zh": "四肢不温加桂枝、吴茱萸温经。"},
        ],
        "cautions_en": "Use with care in damp-heat or poor digestion; not for excess heat.",  # 禁忌
        "cautions_zh": "湿热内盛、消化不良者慎用；实热不宜。",
    },
    {
        "key": "liuwei_dihuang_wan", "zh": "六味地黄丸", "en": "Six-Ingredient Rehmannia Pill",  # 名称
        "source": "《小儿药证直诀》", "source_en": "Key to Therapeutics of Children's Diseases",  # 出处
        "symptoms": ["lower_back_pain", "dizziness", "night_sweat", "dry_mouth"],  # 主治
        "composition": [("shudihuang", 24), ("shanzhuyu", 12), ("shanyao", 12), ("zexie", 9), ("mudanpi", 9),
                        ("fuling", 9)],  # 组成
        "effects_en": "Enriches kidney yin and supplements essence.",  # 功效
        "effects_zh": "滋阴补肾。",
        "indications_en": "Kidney yin deficiency: sore lower back, dizziness, night sweats, tinnitus, dry mouth.",  # 主治
        "indications_zh": "肾阴虚：腰膝酸软、头晕耳鸣、盗汗、口干。",
        "decoction_en": "Decoct or take as pills; take with warm salt water for the kidney channel.",  # 煎服
        "decoction_zh": "水煎服或作丸剂，淡盐水送服引药入肾。",
        "modifications": [
            {"symptom": "blurred_vision", "add_en": "Add wolfberry and chrysanthemum to brighten the eyes.",
             "add_zh": "视物模糊加枸杞、菊花明目。"},
        ],
        "cautions_en": "Contraindicated in spleen deficiency with dampness or loose stools.",  # 禁忌
        "cautions_zh": "脾虚湿盛、便溏者不宜。",
    },
    {
        "key": "xiaoyao_san", "zh": "逍遥散", "en": "Free and Easy Powder",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["low_mood", "irritability", "poor_appetite", "irregular_menstruation"],  # 主治
        "composition": [("chaihu", 9), ("danggui", 9), ("baishao", 12), ("baizhu", 9), ("fuling", 9), ("bohe", 6),
                        ("gancao", 6)],  # 组成
        "effects_en": "Soothes the liver, relieves depression, strengthens the spleen.",  # 功效
        "effects_zh": "疏肝解郁，养血健脾。",
        "indications_en": "Liver qi stagnation with spleen deficiency: low mood, irritability, chest fullness, poor appetite.",
        # 主治
        "indications_zh": "肝郁血虚脾弱：情绪低落、烦躁、胸胁胀满、食欲不振。",
        "decoction_en": "Decoct and take warm; add peppermint near the end.",  # 煎服
        "decoction_zh": "水煎温服，薄荷后下。",
        "modifications": [
            {"symptom": "insomnia", "add_en": "Add sour jujube seed and polygala to calm the spirit.",
             "add_zh": "失眠加酸枣仁、远志安神。"},
        ],
        "cautions_en": "Use with care in yin deficiency with heat.",  # 禁忌
        "cautions_zh": "阴虚火旺者慎用。",
    },
    {
        "key": "guipi_tang", "zh": "归脾汤", "en": "Restore the Spleen Decoction",  # 名称
        "source": "《济生方》", "source_en": "Prescriptions for Saving Lives",  # 出处
        "symptoms": ["insomnia", "palpitations", "fatigue", "poor_appetite"],  # 主治
        "composition": [("huangqi", 15), ("dangshen", 12), ("baizhu", 9), ("danggui", 9), ("fuling", 9),
                        ("suanzaoren", 12), ("gancao", 6)],  # 组成
        "effects_en": "Tonifies qi and blood, strengthens the spleen and calms the heart.",  # 功效
        "effects_zh": "益气补血，健脾养心。",
        "indications_en": "Heart and spleen deficiency: palpitations, insomnia, forgetfulness, fatigue, poor appetite.",
        # 主治
        "indications_zh": "心脾气血两虚：心悸失眠、健忘、体倦食少。",
        "decoction_en": "Decoct and take warm, twice a day.",  # 煎服
        "decoction_zh": "水煎温服，日二次。",
        "modifications": [],
        "cautions_en": "Not for excess heat or phlegm-fire disturbing the heart.",  # 禁忌
        "cautions_zh": "实热、痰火扰心者不宜。",
    },
    {
        "key": "pingwei_san", "zh": "平胃散", "en": "Calm the Stomach Powder",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["poor_appetite", "abdominal_distension", "nausea", "diarrhea"],  # 主治
        "composition": [("cangzhu", 12), ("houpo", 9), ("chenpi", 6), ("gancao", 6)],  # 组成
        "effects_en": "Dries dampness, moves qi and harmonises the stomach.",  # 功效
        "effects_zh": "燥湿运脾，行气和胃。",
        "indications_en": "Dampness obstructing the spleen and stomach: fullness, poor appetite, nausea, loose stools.",
        # 主治
        "indications_zh": "湿滞脾胃：脘腹胀满、食少恶心、大便溏薄。",
        "decoction_en": "Decoct with ginger and jujube; take warm.",  # 煎服
        "decoction_zh": "加生姜、大枣同煎，温服。",
        "modifications": [
            {"symptom": "vomiting", "add_en": "Add pinellia and agastache to stop vomiting.",
             "add_zh": "呕吐加半夏、藿香止呕。"},
        ],
        "cautions_en": "Contraindicated in yin deficiency with dry mouth or pregnancy.",  # 禁忌
        "cautions_zh": "阴虚口干者及孕妇不宜。",
    },
    {
        "key": "erchen_tang", "zh": "二陈汤", "en": "Two-Cured Decoction",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["cough", "phlegm", "nausea", "dizziness"],  # 主治
        "composition": [("banxia", 9), ("chenpi", 9), ("fuling", 9), ("gancao", 6)],  # 组成
        "effects_en": "Dries dampness, transforms phlegm and regulates qi.",  # 功效
        "effects_zh": "燥湿化痰，理气和中。",
        "indications_en": "Damp-phlegm: cough with profuse white phlegm, chest fullness, nausea, heavy head.",  # 主治
        "indications_zh": "湿痰证：咳嗽痰多色白、胸膈痞闷、恶心头眩。",
        "decoction_en": "Decoct with ginger and jujube; take warm.",  # 煎服
        "decoction_zh": "加生姜、乌梅同煎，温服。",
        "modifications": [
            {"symptom": "chest_oppression", "add_en": "Add magnolia and immature bitter orange to widen the chest.",
             "add_zh": "胸闷加厚朴、枳实宽胸。"},
        ],
        "cautions_en": "Not for dry cough with scanty phlegm or blood-stained sputum.",  # 禁忌
        "cautions_zh": "燥痰少痰、痰中带血者不宜。",
    },
    {
        "key": "huoxiang_zhengqi_san", "zh": "藿香正气散", "en": "Agastache Powder to Rectify the Qi",  # 名称
        "source": "《太平惠民和剂局方》", "source_en": "Taiping Imperial Pharmacy Formulary",  # 出处
        "symptoms": ["nausea", "vomiting", "diarrhea", "abdominal_distension"],  # 主治
        "composition": [("huoxiang", 9), ("zisu", 9), ("baizhu", 9), ("chenpi", 6), ("houpo", 6), ("banxia", 9),
                        ("gancao", 3)],  # 组成
        "effects_en": "Transforms dampness, harmonises the middle and releases the exterior.",  # 功效
        "effects_zh": "解表化湿，理气和中。",
        "indications_en": "Exterior wind-cold with internal dampness: vomiting, diarrhoea, abdominal distension, heavy limbs.",
        # 主治
        "indications_zh": "外感风寒、内伤湿滞：呕吐泄泻、腹胀、肢体沉重。",
        "decoction_en": "Decoct and take warm; avoid greasy food.",  # 煎服
        "decoction_zh": "水煎温服；忌油腻。",
        "modifications": [],
        "cautions_en": "Use with care in heat patterns with dry mouth.",  # 禁忌
        "cautions_zh": "湿热内盛、口干者慎用。",
    },
    {
        "key": "xuefu_zhuyu_tang", "zh": "血府逐瘀汤", "en": "Decoction to Drive Out Stasis in the Blood Mansion",  # 名称
        "source": "《医林改错》", "source_en": "Corrections of Errors in Medical Classics",  # 出处
        "symptoms": ["chest_oppression", "palpitations", "headache", "insomnia"],  # 主治
        "composition": [("taoren", 12), ("honghua", 9), ("danggui", 9), ("shengdihuang", 9), ("chishao", 9),
                        ("chuanxiong", 6), ("chaihu", 6), ("gancao", 6)],  # 组成
        "effects_en": "Invigorates blood, dispels stasis and moves qi.",  # 功效
        "effects_zh": "活血化瘀，行气止痛。",
        "indications_en": "Blood stasis in the chest: fixed chest pain, palpitations, dark lips, insomnia.",  # 主治
        "indications_zh": "胸中血瘀：胸痛固定、心悸、唇暗、失眠。",
        "decoction_en": "Decoct and take warm; monitor for bleeding.",  # 煎服
        "decoction_zh": "水煎温服；注意出血倾向。",
        "modifications": [],
        "cautions_en": "Contraindicated in pregnancy and in bleeding disorders.",  # 禁忌
        "cautions_zh": "孕妇及出血性疾病禁用。",
    },
    {
        "key": "tianma_gouteng_yin", "zh": "天麻钩藤饮", "en": "Gastrodia and Uncaria Drink",  # 名称
        "source": "《中医内科杂病证治新义》", "source_en": "New Perspectives on Internal Medicine",  # 出处
        "symptoms": ["dizziness", "headache", "irritability", "insomnia"],  # 主治
        "composition": [("tianma", 9), ("gouteng", 12), ("huangqin", 9), ("danshen", 12), ("fuling", 9),
                        ("chuanxiong", 6)],  # 组成
        "effects_en": "Calms the liver, extinguishes wind and clears heat.",  # 功效
        "effects_zh": "平肝息风，清热活血，补益肝肾。",
        "indications_en": "Liver yang rising: dizziness, headache, irritability, insomnia, red face.",  # 主治
        "indications_zh": "肝阳上亢：头晕头痛、烦躁易怒、失眠、面红。",
        "decoction_en": "Decoct uncaria separately and add near the end.",  # 煎服
        "decoction_zh": "钩藤后下，不宜久煎。",
        "modifications": [],
        "cautions_en": "Use with care in qi and blood deficiency with dizziness.",  # 禁忌
        "cautions_zh": "气血亏虚之头晕慎用。",
    },
    {
        "key": "yupingfeng_san", "zh": "玉屏风散", "en": "Jade Windscreen Powder",  # 名称
        "source": "《医方类聚》", "source_en": "Classified Collection of Medical Formulas",  # 出处
        "symptoms": ["fatigue", "shortness_of_breath", "night_sweat", "nasal_congestion"],  # 主治
        "composition": [("huangqi", 18), ("baizhu", 12), ("fangfeng", 9)],  # 组成
        "effects_en": "Tonifies qi and stabilises the exterior to stop sweating.",  # 功效
        "effects_zh": "益气固表止汗。",
        "indications_en": "Qi deficiency with weak exterior: spontaneous sweating, frequent colds, fatigue, pale complexion.",
        # 主治
        "indications_zh": "表虚自汗：自汗恶风、易感风寒、体倦乏力。",
        "decoction_en": "Decoct and take warm, twice a day; can be used long term.",  # 煎服
        "decoction_zh": "水煎温服，日二次；可较长期服用。",
        "modifications": [],
        "cautions_en": "Not for exterior excess with high fever, or yin deficiency with night sweats and heat.",  # 禁忌
        "cautions_zh": "外感高热表实、阴虚火旺盗汗者不宜。",
    },
]  # 方剂列表结束

# 方剂 key -> 元信息
FORMULA_BY_KEY = {item["key"]: item for item in FORMULAS}  # 索引


# ---------------------------------------------------------------------------
# 四、TF-IDF 语料：把每首方剂的主治症状与功效拼成检索文档
# ---------------------------------------------------------------------------

def _formula_document(formula):  # 构造检索文档
    """中英文症状名 + 功效 + 主治，作为 TF-IDF 的一篇文档。"""
    parts = []  # 文本片段
    for sid in formula["symptoms"]:  # 遍历主治症状
        item = SYMPTOM_BY_ID.get(sid)  # 取症状
        if item:  # 存在
            parts.append(item["zh"])  # 中文名
            parts.append(item["en"])  # 英文名
    parts.append(formula["effects_zh"])  # 中文功效
    parts.append(formula["effects_en"])  # 英文功效
    parts.append(formula["indications_zh"])  # 中文主治
    parts.append(formula["indications_en"])  # 英文主治
    return " ".join(parts)  # 合并


FORMULA_CORPUS = [_formula_document(f) for f in FORMULAS]  # 语料
TFIDF = tfidf_fit(FORMULA_CORPUS)  # 训练 TF-IDF

# ---------------------------------------------------------------------------
# 五、十八反 / 十九畏：事实 + Horn 子句，用反向链证明配伍禁忌
# ---------------------------------------------------------------------------
# 每条禁忌记录：a/b 为中文药名（逻辑原子使用中文常量），type 为 shiba_fan / shijiu_wei。
CONFLICT_LIST = [  # 禁忌清单（古典原文）
    {"a": "甘草", "b": "甘遂", "type": "shiba_fan"},  # 甘草反甘遂
    {"a": "甘草", "b": "大戟", "type": "shiba_fan"},  # 甘草反大戟
    {"a": "甘草", "b": "海藻", "type": "shiba_fan"},  # 甘草反海藻
    {"a": "甘草", "b": "芫花", "type": "shiba_fan"},  # 甘草反芫花
    {"a": "川乌", "b": "贝母", "type": "shiba_fan"},  # 乌头反贝母
    {"a": "川乌", "b": "瓜蒌", "type": "shiba_fan"},  # 乌头反瓜蒌
    {"a": "川乌", "b": "半夏", "type": "shiba_fan"},  # 乌头反半夏
    {"a": "川乌", "b": "白蔹", "type": "shiba_fan"},  # 乌头反白蔹
    {"a": "川乌", "b": "白及", "type": "shiba_fan"},  # 乌头反白及
    {"a": "藜芦", "b": "人参", "type": "shiba_fan"},  # 藜芦反人参
    {"a": "藜芦", "b": "丹参", "type": "shiba_fan"},  # 藜芦反丹参
    {"a": "藜芦", "b": "玄参", "type": "shiba_fan"},  # 藜芦反玄参
    {"a": "藜芦", "b": "细辛", "type": "shiba_fan"},  # 藜芦反细辛
    {"a": "藜芦", "b": "白芍", "type": "shiba_fan"},  # 藜芦反芍药
    {"a": "硫黄", "b": "朴硝", "type": "shijiu_wei"},  # 硫黄畏朴硝
    {"a": "水银", "b": "砒霜", "type": "shijiu_wei"},  # 水银畏砒霜
    {"a": "狼毒", "b": "密陀僧", "type": "shijiu_wei"},  # 狼毒畏密陀僧
    {"a": "巴豆", "b": "牵牛", "type": "shijiu_wei"},  # 巴豆畏牵牛
    {"a": "丁香", "b": "郁金", "type": "shijiu_wei"},  # 丁香畏郁金
    {"a": "肉桂", "b": "赤石脂", "type": "shijiu_wei"},  # 官桂畏赤石脂
    {"a": "三棱", "b": "牙硝", "type": "shijiu_wei"},  # 牙硝畏三棱
    {"a": "人参", "b": "五灵脂", "type": "shijiu_wei"},  # 人参畏五灵脂
    {"a": "川乌", "b": "犀角", "type": "shijiu_wei"},  # 川乌草乌畏犀角
]  # 清单结束

# 逻辑事实：herb_pair(药A, 药B, 类型)，每个原子是一个元组（谓词 + 参数）。
PAIR_FACTS = [("herb_pair", item["a"], item["b"], item["type"]) for item in CONFLICT_LIST]  # 事实列表

# 逻辑规则：
# 1) conflict(?a,?b,?t) :- herb_pair(?a,?b,?t)      直接命中原典条目
# 2) conflict(?a,?b,?t) :- conflict(?b,?a,?t)      禁忌是对称关系（顺序无关）
LOGIC_RULES = [  # 规则列表（头, 体）
    (("conflict", "?a", "?b", "?t"), [("herb_pair", "?a", "?b", "?t")]),  # 直接规则
    (("conflict", "?a", "?b", "?t"), [("conflict", "?b", "?a", "?t")]),  # 对称规则
]  # 规则结束

# 类型 -> 双语标签
CONFLICT_TYPES = {  # 类型映射
    "shiba_fan": {"en": "Eighteen Incompatibilities", "zh": "十八反"},
    "shijiu_wei": {"en": "Nineteen Mutual Restraints", "zh": "十九畏"},
}  # 映射结束

# 中文名 -> 英文名（给禁忌表格补充英文）
ZH_TO_EN = {herb["zh"]: herb["en"] for herb in HERBS}  # 构建映射
ZH_TO_EN["牙硝"] = "Nitrum"  # 牙硝不在药材表中，单独补


def _prove_conflict(a_zh, b_zh):  # 用反向链证明冲突
    """返回 (是否命中, 证明绑定列表)；调用 core.ai_logic.backward_chain。"""
    goal = ("conflict", a_zh, b_zh, "?type")  # 目标：conflict(a,b,?type)
    solutions = backward_chain(goal, PAIR_FACTS, LOGIC_RULES, max_depth=4, max_solutions=4)  # 反向链求解
    cleaned = []  # 去掉重复
    for sol in solutions:  # 遍历解
        if sol.get("type") and sol["type"] not in cleaned:  # 只保留类型
            cleaned.append(sol["type"])  # 记录
    return bool(cleaned), cleaned  # 返回


def _conflict_table(herb_zh_list):  # 逐条核查禁忌
    """对给定药材集合，返回全部禁忌条目的命中/未命中，以及证明过程。"""
    present = set(herb_zh_list)  # 当前药材集合
    checks = []  # 逐条结果
    hits = []  # 命中条目
    for rule in CONFLICT_LIST:  # 遍历原典条目
        a, b, ctype = rule["a"], rule["b"], rule["type"]  # 解包
        involved = (a in present) and (b in present)  # 两味药是否都在本次药方中
        proven, types = _prove_conflict(a, b) if involved else (False, [])  # 命中时才做逻辑证明
        entry = {  # 结果条目
            "a": a, "b": b,  # 中文名
            "a_en": ZH_TO_EN.get(a, a), "b_en": ZH_TO_EN.get(b, b),  # 英文名
            "type": ctype,  # 类型
            "type_en": CONFLICT_TYPES[ctype]["en"],  # 类型英文
            "type_zh": CONFLICT_TYPES[ctype]["zh"],  # 类型中文
            "hit": bool(involved and proven),  # 是否命中
            "reason": ("both herbs are present and the Horn clause proof succeeded" if (involved and proven)
                       else (
                "both herbs are present but no rule matched" if involved else "one or both herbs are absent")),
            # 英文推理说明
            "reason_zh": ("两味药同时存在，且 Horn 子句证明成立" if (involved and proven)
                          else ("两味药同时存在，但未匹配到规则" if involved else "药方中缺少其中一味，不构成配伍")),
            # 中文推理说明
            "proof": [{"type": t} for t in types],  # 证明绑定
        }
        checks.append(entry)  # 加入
        if entry["hit"]:  # 命中
            hits.append(entry)  # 记录
    return checks, hits  # 返回


# ---------------------------------------------------------------------------
# 六、知识图谱（症状 → 方剂 → 药材 → 禁忌）
# ---------------------------------------------------------------------------

# 构建全局图谱：节点与三类关系
KG = KnowledgeGraph()  # 实例
for _symptom in SYMPTOMS:  # 症状节点
    KG.add_node("sym:" + _symptom["id"], label=_symptom["zh"], node_type="symptom",
                label_en=_symptom["en"], label_zh=_symptom["zh"])  # 添加
for _formula in FORMULAS:  # 方剂节点与关系
    KG.add_node("fml:" + _formula["key"], label=_formula["zh"], node_type="formula",
                label_en=_formula["en"], label_zh=_formula["zh"], source=_formula["source"])  # 添加
    for _sid in _formula["symptoms"]:  # 症状 → 方剂
        KG.add_edge("sym:" + _sid, "indicated_for", "fml:" + _formula["key"], 1.0)  # 边
    for _herb_key, _dose in _formula["composition"]:  # 方剂 → 药材
        _herb = HERB_BY_KEY.get(_herb_key)  # 取药材
        if not _herb:  # 缺失
            continue  # 跳过
        KG.add_node("hrb:" + _herb_key, label=_herb["zh"], node_type="herb",
                    label_en=_herb["en"], label_zh=_herb["zh"], dose="%s-%s g" % tuple(_herb["dose"]))  # 添加
        KG.add_edge("fml:" + _formula["key"], "composed_of", "hrb:" + _herb_key, _dose)  # 边（权重=剂量）
for _rule in CONFLICT_LIST:  # 药材 → 禁忌
    _a, _b = _find_herb(_rule["a"]), _find_herb(_rule["b"])  # 解析药材
    if _a and _b:  # 都存在
        KG.add_edge("hrb:" + _a["key"], "conflicts_with", "hrb:" + _b["key"], 1.0)  # 禁忌边
        KG.add_edge("hrb:" + _b["key"], "conflicts_with", "hrb:" + _a["key"], 1.0)  # 双向


def _kg_payload(formula_key=None, max_herbs=10):  # 生成可绘制的子图
    """返回分层布局的节点与边：症状（上）→ 方剂（中）→ 药材（下），禁忌用红色边。"""
    formula = FORMULA_BY_KEY.get(formula_key) or FORMULAS[0]  # 默认第一首方剂
    symptom_ids = formula["symptoms"][:max_herbs]  # 主治症状
    herb_keys = [key for key, _dose in formula["composition"]][:max_herbs]  # 组成药材
    width = max(760, 120 * max(len(symptom_ids), len(herb_keys)))  # 画布宽度
    nodes = []  # 节点
    edges = []  # 边
    for index, sid in enumerate(symptom_ids):  # 症状层
        item = SYMPTOM_BY_ID.get(sid)  # 取症状
        if not item:  # 缺失
            continue  # 跳过
        nodes.append({"id": "sym:" + sid, "type": "symptom",  # 节点
                      "label_en": item["en"], "label_zh": item["zh"],  # 标签
                      "x": round((index + 1) * width / (len(symptom_ids) + 1), 1),  # x 坐标
                      "y": 70})  # y 坐标
        edges.append({"s": "sym:" + sid, "o": "fml:" + formula["key"],  # 边
                      "p": "indicated_for", "kind": "normal"})  # 类型
    nodes.append({"id": "fml:" + formula["key"], "type": "formula",  # 方剂节点
                  "label_en": formula["en"], "label_zh": formula["zh"],  # 标签
                  "x": round(width / 2, 1), "y": 300})  # 居中
    for index, key in enumerate(herb_keys):  # 药材层
        herb = HERB_BY_KEY.get(key)  # 取药材
        if not herb:  # 缺失
            continue  # 跳过
        nodes.append({"id": "hrb:" + key, "type": "herb",  # 节点
                      "label_en": herb["en"], "label_zh": herb["zh"],  # 标签
                      "dose": dict(formula["composition"]).get(key, 0),  # 剂量
                      "x": round((index + 1) * width / (len(herb_keys) + 1), 1),  # x 坐标
                      "y": 520})  # y 坐标
        edges.append({"s": "fml:" + formula["key"], "o": "hrb:" + key,  # 方剂 → 药材
                      "p": "composed_of", "kind": "normal"})  # 类型
    for rule in CONFLICT_LIST:  # 禁忌边
        a, b = _find_herb(rule["a"]), _find_herb(rule["b"])  # 解析
        if not a or not b:  # 缺一
            continue  # 跳过
        a_id, b_id = "hrb:" + a["key"], "hrb:" + b["key"]  # 端点
        shown = {node["id"] for node in nodes}  # 已显示节点
        if a_id in shown and b_id in shown:  # 两端都在图中
            edges.append({"s": a_id, "o": b_id, "p": "conflicts_with",  # 禁忌边
                          "kind": "conflict", "type": rule["type"]})  # 标记
    conflicts = _conflict_table([HERB_BY_KEY[k]["zh"] for k in herb_keys if k in HERB_BY_KEY])[1]  # 本方的禁忌
    return {  # 返回
        "formula": {"key": formula["key"], "en": formula["en"], "zh": formula["zh"]},  # 当前方剂
        "nodes": nodes,  # 节点
        "edges": edges,  # 边
        "width": width, "height": 620,  # 画布尺寸
        "conflict_count": len(conflicts),  # 禁忌数量
    }  # 结束


# ---------------------------------------------------------------------------
# 七、推荐：TF-IDF 余弦匹配 + 规则理由
# ---------------------------------------------------------------------------

def _match_symptoms(symptom_ids, free_text):  # 归一化用户输入
    """把症状 id 列表与自由文本合并成标准症状集合。"""
    selected = []  # 选中的标准 id
    for sid in symptom_ids or []:  # 遍历入参
        if sid in SYMPTOM_BY_ID and sid not in selected:  # 合法且未重复
            selected.append(sid)  # 记录
    text = (free_text or "").strip()  # 自由文本
    low = text.lower()  # 小写
    for item in SYMPTOMS:  # 遍历症状词典
        if item["id"] in selected:  # 已选
            continue  # 跳过
        hit = any(word in low for word in item["aliases_en"]) or any(
            word in text for word in item["aliases_zh"])  # 文本命中
        if hit:  # 命中
            selected.append(item["id"])  # 加入
    return selected, text  # 返回


def _query_text(symptom_ids, free_text):  # 构造查询文本
    """症状中英文名 + 自由文本，交给 TF-IDF。"""
    parts = []  # 片段
    for sid in symptom_ids:  # 遍历症状
        item = SYMPTOM_BY_ID.get(sid)  # 取元信息
        if item:  # 存在
            parts.append(item["zh"])  # 中文
            parts.append(item["en"])  # 英文
    if free_text:  # 自由文本
        parts.append(free_text)  # 追加
    return " ".join(parts)  # 合并


def _recommend(symptom_ids, free_text):  # 生成推荐
    """返回 Top3 方剂、相似度、命中症状、剂量表与风险提示。"""
    query = _query_text(symptom_ids, free_text)  # 查询文本
    if not query.strip():  # 无输入
        return {"empty": True, "recommendations": [], "query": {"symptoms": []}}  # 空结果
    vector = tfidf_vector(TFIDF, query)  # 查询向量
    scored = []  # 候选
    for index, formula in enumerate(FORMULAS):  # 遍历方剂
        similarity = cosine(vector, TFIDF["vectors"][index])  # 余弦相似度
        matched = [sid for sid in formula["symptoms"] if sid in symptom_ids]  # 命中症状
        coverage = len(matched) / float(len(formula["symptoms"])) if formula["symptoms"] else 0.0  # 覆盖率
        score = round(similarity * 0.7 + coverage * 0.3, 4)  # 综合分
        scored.append((score, similarity, coverage, matched, formula))  # 记录
    scored.sort(key=lambda item: item[0], reverse=True)  # 降序
    recommendations = []  # 推荐结果
    for score, similarity, coverage, matched, formula in scored[:3]:  # 取前三
        if score <= 0:  # 无相关
            continue  # 跳过
        herb_zh = [HERB_BY_KEY[key]["zh"] for key, _d in formula["composition"] if key in HERB_BY_KEY]  # 药材中文名
        checks, hits = _conflict_table(herb_zh)  # 本方禁忌核查
        dose_rows = []  # 剂量表
        for key, dose in formula["composition"]:  # 遍历组成
            herb = HERB_BY_KEY.get(key)  # 取药材
            if not herb:  # 缺失
                continue  # 跳过
            over = dose > herb["dose"][1] * 1.5 if herb["dose"][1] else False  # 是否超量
            dose_rows.append({"key": key, "zh": herb["zh"], "en": herb["en"],  # 基本信息
                              "dose": dose, "min": herb["dose"][0], "max": herb["dose"][1],  # 剂量
                              "over": over})  # 是否超量
        recommendations.append({  # 推荐项
            "key": formula["key"], "en": formula["en"], "zh": formula["zh"],  # 名称
            "source": formula["source"], "source_en": formula["source_en"],  # 出处
            "score": score, "similarity": similarity, "coverage": round(coverage, 3),  # 分数
            "effects_en": formula["effects_en"], "effects_zh": formula["effects_zh"],  # 功效
            "indications_en": formula["indications_en"],  # 主治英文
            "indications_zh": formula["indications_zh"],  # 主治中文
            "matched_symptoms": [{"id": sid, "en": SYMPTOM_BY_ID[sid]["en"], "zh": SYMPTOM_BY_ID[sid]["zh"]} for sid in
                                 matched],  # 命中症状
            "reasons_en": _reasons(matched, formula, "en"),  # 英文理由
            "reasons_zh": _reasons(matched, formula, "zh"),  # 中文理由
            "composition": dose_rows,  # 剂量表
            "decoction_en": formula["decoction_en"], "decoction_zh": formula["decoction_zh"],  # 煎服
            "modifications": formula["modifications"],  # 加减法
            "cautions_en": formula["cautions_en"], "cautions_zh": formula["cautions_zh"],  # 禁忌
            "compatibility": {"hits": hits, "checked": len(checks), "safe": not hits},  # 配伍核查
            "dose_warnings": [row for row in dose_rows if row["over"]],  # 超量提示
        })
    return {"empty": False, "recommendations": recommendations,  # 返回
            "query": {
                "symptoms": [{"id": sid, "en": SYMPTOM_BY_ID[sid]["en"], "zh": SYMPTOM_BY_ID[sid]["zh"]} for sid in
                             symptom_ids],  # 查询症状
                "free_text": free_text},  # 自由文本
            "note_en": "Ranking = 0.7 × TF-IDF cosine + 0.3 × symptom coverage. Every formula is then checked against the eighteen incompatibilities and nineteen mutual restraints.",
            # 说明
            "note_zh": "排序分 = 0.7 × TF-IDF 余弦 + 0.3 × 症状覆盖率；每首方剂随后都会做十八反/十九畏核查。"}  # 说明


def _reasons(matched, formula, lang):  # 生成推荐理由
    """把命中症状与功效拼成人话，避免“只给分数不讲原因”。"""
    parts = []  # 理由列表
    if matched:  # 有命中症状
        names = "、".join(SYMPTOM_BY_ID[sid]["zh"] for sid in matched) if lang == "zh" else ", ".join(
            SYMPTOM_BY_ID[sid]["en"] for sid in matched)  # 名称串
        if lang == "zh":  # 中文
            parts.append("命中主治症状：%s。" % names)  # 理由
            parts.append("功效匹配：%s。" % formula["effects_zh"])  # 功效
        else:  # 英文
            parts.append("Matched indications: %s." % names)  # 理由
            parts.append("Effect match: %s" % formula["effects_en"])  # 功效
    else:  # 无命中症状（自由文本命中）
        if lang == "zh":  # 中文
            parts.append("自由文本与该方的主治描述语义相近。")  # 理由
        else:  # 英文
            parts.append("The free text is semantically close to this formula's indications.")  # 理由
    return parts  # 返回


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """Bearer 优先，其次 Cookie；游客返回 None。"""
    header = request.headers.get("Authorization", "")  # 读取头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 提取
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.post("/engine/recommend")  # 推荐接口
def recommend():  # 视图
    """接收症状 id 列表与自由文本，返回 Top3 方剂与配伍核查。"""
    data = request.get_json(silent=True) or {}  # 解析
    raw_symptoms = data.get("symptoms") or []  # 症状
    if not isinstance(raw_symptoms, list):  # 校验
        raw_symptoms = []  # 退化为空
    free_text = (data.get("text") or "")[:500]  # 自由文本
    symptom_ids, _text = _match_symptoms(raw_symptoms, free_text)  # 归一化
    if not symptom_ids and not free_text.strip():  # 都没有
        return jsonify({"ok": False, "error": "select at least one symptom or type text"}), 400  # 400
    result = _recommend(symptom_ids, free_text)  # 推荐
    result["symptoms"] = [{"id": s["id"], "en": s["en"], "zh": s["zh"]} for s in SYMPTOMS]  # 供前端展示词典
    user = _current_user()  # 当前用户
    if user:  # 保存记录
        _store().add_record(user["id"], "tcm_recommend", {  # 记录
            "symptoms": symptom_ids,  # 症状
            "text": free_text,  # 文本
            "top": [{"key": r["key"], "score": r["score"]} for r in result["recommendations"][:3]],  # 前三
            "at": _now(),  # 时间
        })
        _store().log(user["username"], "tcm_recommend", {"symptoms": len(symptom_ids)})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/compatibility")  # 配伍核查接口
def compatibility():  # 视图
    """接收药材（key / 中文名 / 英文名）与可选剂量，返回逐条禁忌与剂量提示。"""
    data = request.get_json(silent=True) or {}  # 解析
    raw = data.get("herbs") or []  # 药材列表
    if not isinstance(raw, list) or not raw:  # 校验
        return jsonify({"ok": False, "error": "herbs must be a non-empty array"}), 400  # 400
    resolved = []  # 解析后的药材
    unknown = []  # 未识别
    for entry in raw[:30]:  # 最多 30 味
        dose = None  # 剂量
        name = entry  # 名称
        if isinstance(entry, dict):  # 支持 {name, dose}
            name = entry.get("name") or entry.get("key") or ""  # 取名称
            try:  # 解析剂量
                dose = float(entry.get("dose")) if entry.get("dose") not in (None, "") else None  # 转数字
            except (TypeError, ValueError):  # 非法
                dose = None  # 忽略
        herb = _find_herb(name)  # 解析
        if not herb:  # 未识别
            unknown.append(str(name)[:40])  # 记录
            continue  # 跳过
        resolved.append({"herb": herb, "dose": dose})  # 记录
    herb_zh = [item["herb"]["zh"] for item in resolved]  # 中文名集合
    checks, hits = _conflict_table(herb_zh)  # 逐条核查
    dose_warnings = []  # 剂量提示
    pregnancy = []  # 妊娠相关
    for item in resolved:  # 遍历药材
        herb = item["herb"]  # 药材
        dose = item["dose"]  # 剂量
        if dose is not None and herb["dose"][1] and dose > herb["dose"][1] * 1.5:  # 超量
            dose_warnings.append({"key": herb["key"], "zh": herb["zh"], "en": herb["en"],  # 记录
                                  "dose": dose, "max": herb["dose"][1],  # 剂量
                                  "text_en": "Dose %.1f g is far above the usual maximum %.1f g." % (
                                      dose, herb["dose"][1]),  # 英文
                                  "text_zh": "剂量 %.1f g 明显超过常用上限 %.1f g。" % (dose, herb["dose"][1])})  # 中文
        caution = herb["caution_zh"]  # 注意事项
        if re.search(r"孕妇|妊娠", caution):  # 妊娠相关
            pregnancy.append({"key": herb["key"], "zh": herb["zh"], "en": herb["en"],  # 记录
                              "text_en": herb["caution_en"], "text_zh": caution})  # 说明
    risk_en = []  # 英文风险汇总
    risk_zh = []  # 中文风险汇总
    if hits:  # 有禁忌
        risk_en.append(
            "This combination contains a classical incompatibility; do not dispense it without a qualified TCM physician.")  # 英文
        risk_zh.append("该组合包含古典配伍禁忌，未经执业中医师复核不得调配。")  # 中文
    if dose_warnings:  # 超量
        risk_en.append("At least one dose exceeds the usual range; verify before decocting.")  # 英文
        risk_zh.append("至少一味药的剂量超过常用范围，煎煮前请核对。")  # 中文
    risk_en.append("Reference only: classical texts are not a prescription for an individual patient.")  # 通用
    risk_zh.append("仅供参考：古典条文不等于个体化处方。")  # 通用
    result = {  # 返回
        "herbs": [{"key": item["herb"]["key"], "zh": item["herb"]["zh"], "en": item["herb"]["en"],  # 药材
                   "dose": item["dose"], "range": item["herb"]["dose"],  # 剂量
                   "actions_en": item["herb"]["actions_en"], "actions_zh": item["herb"]["actions_zh"],  # 功效
                   "caution_en": item["herb"]["caution_en"], "caution_zh": item["herb"]["caution_zh"]}  # 注意
                  for item in resolved],  # 列表
        "unknown": unknown,  # 未识别
        "checks": checks,  # 逐条命中/未命中
        "conflicts": hits,  # 命中的禁忌
        "safe": not hits,  # 是否通过
        "dose_warnings": dose_warnings,  # 剂量提示
        "pregnancy_warnings": pregnancy,  # 妊娠提示
        "risk_en": risk_en, "risk_zh": risk_zh,  # 风险汇总
        "checked_rules": len(checks),  # 核查条目数
        "logic": {"facts": len(PAIR_FACTS), "rules": len(LOGIC_RULES),  # 逻辑引擎信息
                  "engine": "Horn-clause backward chaining"},  # 引擎名
    }
    user = _current_user()  # 当前用户
    if user:  # 审计
        _store().log(user["username"], "tcm_compatibility", {"herbs": len(resolved), "conflicts": len(hits)})  # 记录
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/formulas")  # 方剂列表
def formulas():  # 视图
    """返回全部方剂（含组成、剂量、功效、主治、煎服、加减法）。"""
    items = []  # 结果
    for formula in FORMULAS:  # 遍历
        items.append({  # 组装
            "key": formula["key"], "zh": formula["zh"], "en": formula["en"],  # 名称
            "source": formula["source"], "source_en": formula["source_en"],  # 出处
            "effects_en": formula["effects_en"], "effects_zh": formula["effects_zh"],  # 功效
            "indications_en": formula["indications_en"], "indications_zh": formula["indications_zh"],  # 主治
            "symptoms": [{"id": sid, "en": SYMPTOM_BY_ID[sid]["en"], "zh": SYMPTOM_BY_ID[sid]["zh"]}  # 症状
                         for sid in formula["symptoms"] if sid in SYMPTOM_BY_ID],  # 列表
            "composition": [{"key": key, "zh": HERB_BY_KEY[key]["zh"], "en": HERB_BY_KEY[key]["en"],  # 组成
                             "dose": dose, "min": HERB_BY_KEY[key]["dose"][0],  # 剂量
                             "max": HERB_BY_KEY[key]["dose"][1]}  # 上限
                            for key, dose in formula["composition"] if key in HERB_BY_KEY],  # 列表
            "decoction_en": formula["decoction_en"], "decoction_zh": formula["decoction_zh"],  # 煎服
            "modifications": formula["modifications"],  # 加减法
            "cautions_en": formula["cautions_en"], "cautions_zh": formula["cautions_zh"],  # 禁忌
        })
    return jsonify({"ok": True, "data": {"formulas": items, "count": len(items),  # 返回
                                         "symptoms": [{"id": s["id"], "en": s["en"], "zh": s["zh"],  # 症状词典
                                                       "system": s["system"]} for s in SYMPTOMS]}})


@bp.get("/engine/herbs")  # 药材列表
def herbs():  # 视图
    """返回全部药材（含性味归经、剂量、功效、注意事项）。"""
    items = []  # 结果
    for herb in HERBS:  # 遍历
        items.append({  # 组装
            "key": herb["key"], "zh": herb["zh"], "en": herb["en"],  # 名称
            "nature_en": herb["nature_en"], "nature_zh": herb["nature_zh"],  # 四气
            "flavor_en": herb["flavor_en"], "flavor_zh": herb["flavor_zh"],  # 五味
            "meridian_en": herb["meridian_en"], "meridian_zh": herb["meridian_zh"],  # 归经
            "dose": herb["dose"], "actions_en": herb["actions_en"],  # 剂量与功效
            "actions_zh": herb["actions_zh"], "caution_en": herb["caution_en"],  # 功效与注意
            "caution_zh": herb["caution_zh"],  # 注意中文
        })
    return jsonify({"ok": True, "data": {"herbs": items, "count": len(items)}})  # 返回


@bp.get("/engine/kg")  # 知识图谱
def kg():  # 视图
    """返回某一首方剂的三层子图（症状 / 方剂 / 药材）与禁忌边。"""
    key = request.args.get("formula") or ""  # 方剂 key
    payload = _kg_payload(key if key in FORMULA_BY_KEY else None)  # 生成子图
    payload["formulas"] = [{"key": f["key"], "zh": f["zh"], "en": f["en"]} for f in FORMULAS]  # 可选方剂
    payload["stats"] = {"nodes": len(payload["nodes"]), "edges": len(payload["edges"]),  # 统计
                        "symptoms": len(SYMPTOMS), "formulas": len(FORMULAS), "herbs": len(HERBS)}  # 规模
    return jsonify({"ok": True, "data": payload})  # 返回


def _now():  # 当前时间字符串
    """统一时间格式，前端直接显示。"""
    from datetime import datetime  # 延迟导入
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 格式化
