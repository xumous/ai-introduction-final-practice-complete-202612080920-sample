# -*- coding: utf-8 -*-
"""domain/engine.py —— “罕见病辅助诊断记录分析”后端：贝叶斯鉴别诊断 + 知识图谱 + 规则推理。

项目定位（对齐课程“人工智能导论”要求）：
1. 贝叶斯推理：先验取疾病的患病率，似然取“表型在该病中的出现频率”，归一化后给出 Top5 后验概率；
2. 知识图谱：把“疾病—表型—检查—科室—基因”建成三元组图，支持邻居查询与关系路径；
3. 余弦相似：把“已选症状”与“疾病表型频率向量”做余弦相似，作为独立的证据强度指标；
4. 规则推理：红旗组合（如主动脉扩张、代谢性危象）触发补充检查与就诊方向建议。

重要边界：
- 本工具只做“鉴别诊断提示”，不构成诊断，最终必须由医生结合检查确诊；
- 18 种疾病的知识来自公开医学常识，患病率为量级估计，仅用于教学演示；
- 运行期完全离线，所有数据内置。
"""

# 标准库
import math  # 对数概率与指数归一化
import re  # 自由文本症状匹配
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图

# 公共算法库：余弦相似 + 知识图谱
from core.ai_logic import cosine, KnowledgeGraph  # 两个可复用算法

# 蓝图：create_app 会把它挂到 /api 下
bp = Blueprint("rare_disease_engine", __name__)

DISCLAIMER_EN = ("This assistant only ranks hypotheses from a small built-in knowledge base. "
                 "It is not a diagnosis: rare diseases require a clinician, targeted tests and often genetic confirmation. "
                 "Never start or stop treatment based on this output.")
DISCLAIMER_ZH = ("本助手只在内置的小型知识库内对假设排序，不构成诊断。罕见病需要医生、针对性检查，常常还需要基因确诊。"
                 "请勿依据本结果自行开始或停止任何治疗。")

# ---------------------------------------------------------------------------
# 一、症状词表（表型的“公共词汇表”，分类便于前端做标签选择器）
# ---------------------------------------------------------------------------

# 每个症状：id、英文名、中文名、类别、同义词（用于自由文本匹配）。
SYMPTOMS = [  # 症状列表
    # ---- 全身 ----
    {"id": "fever", "en": "Fever", "zh": "发热", "cat": "general", "syn": ["fever", "temperature", "发烧", "发热"]},
    {"id": "fatigue", "en": "Fatigue", "zh": "乏力", "cat": "general",
     "syn": ["fatigue", "tired", "weakness", "乏力", "疲惫", "没力气"]},
    {"id": "weight_loss", "en": "Weight loss", "zh": "体重下降", "cat": "general",
     "syn": ["weight loss", "losing weight", "体重下降", "消瘦"]},
    {"id": "family_history", "en": "Family history", "zh": "家族史", "cat": "general",
     "syn": ["family history", "runs in the family", "家族史", "家族中有"]},
    # ---- 皮肤 ----
    {"id": "rash", "en": "Rash", "zh": "皮疹", "cat": "skin", "syn": ["rash", "spots", "皮疹", "起疹"]},
    {"id": "easy_bruising", "en": "Easy bruising", "zh": "容易淤青", "cat": "skin",
     "syn": ["bruise", "bruising", "淤青", "淤血"]},
    {"id": "angiokeratoma", "en": "Angiokeratomas", "zh": "血管角化瘤", "cat": "skin",
     "syn": ["angiokeratoma", "red dots on skin", "血管角化瘤", "皮肤红点"]},
    {"id": "hypopigmentation", "en": "Pale patches", "zh": "色素减退斑", "cat": "skin",
     "syn": ["pale patch", "white spot", "hypopigmentation", "色素减退", "白斑"]},
    {"id": "cafe_au_lait", "en": "Cafe-au-lait spots", "zh": "牛奶咖啡斑", "cat": "skin",
     "syn": ["cafe au lait", "brown patch", "牛奶咖啡斑", "咖啡斑"]},
    {"id": "freckling", "en": "Freckling (armpit/groin)", "zh": "腋窝/腹股沟雀斑", "cat": "skin",
     "syn": ["freckling", "armpit freckles", "雀斑", "腋窝"]},
    {"id": "skin_nodules", "en": "Skin nodules", "zh": "皮肤结节", "cat": "skin",
     "syn": ["nodule", "lump on skin", "neurofibroma", "结节", "皮下包块"]},
    {"id": "facial_angiofibroma", "en": "Facial angiofibromas", "zh": "面部血管纤维瘤", "cat": "skin",
     "syn": ["angiofibroma", "facial papules", "面部血管纤维瘤", "面部小丘疹"]},
    {"id": "urticaria_pigmentosa", "en": "Brown urticarial lesions", "zh": "色素性荨麻疹", "cat": "skin",
     "syn": ["urticaria pigmentosa", "brown itchy spots", "色素性荨麻疹", "棕色皮疹"]},
    {"id": "flushing", "en": "Flushing", "zh": "阵发性潮红", "cat": "skin",
     "syn": ["flushing", "red face attacks", "潮红", "脸红"]},
    {"id": "stretchy_skin", "en": "Stretchy skin", "zh": "皮肤过度伸展", "cat": "skin",
     "syn": ["stretchy skin", "elastic skin", "皮肤过度伸展", "皮肤松"]},
    {"id": "poor_wound_healing", "en": "Poor wound healing", "zh": "伤口愈合差", "cat": "skin",
     "syn": ["poor healing", "thin scar", "伤口愈合差", "疤痕"]},
    {"id": "swelling_attacks", "en": "Recurrent swelling attacks", "zh": "反复肿胀发作", "cat": "skin",
     "syn": ["swelling attack", "angioedema", "肿胀发作", "水肿"]},
    # ---- 骨骼 ----
    {"id": "tall_stature", "en": "Tall stature", "zh": "身材高大", "cat": "skeletal",
     "syn": ["tall", "tall stature", "个子高", "身材高大"]},
    {"id": "long_fingers", "en": "Long fingers", "zh": "手指细长", "cat": "skeletal",
     "syn": ["long fingers", "arachnodactyly", "手指细长", "蜘蛛指"]},
    {"id": "joint_hypermobility", "en": "Joint hypermobility", "zh": "关节过度活动", "cat": "skeletal",
     "syn": ["hypermobile", "double jointed", "关节过度活动", "关节很软"]},
    {"id": "pectus_excavatum", "en": "Pectus excavatum", "zh": "漏斗胸", "cat": "skeletal",
     "syn": ["pectus", "sunken chest", "漏斗胸", "胸骨凹陷"]},
    {"id": "scoliosis", "en": "Scoliosis", "zh": "脊柱侧弯", "cat": "skeletal",
     "syn": ["scoliosis", "curved spine", "脊柱侧弯", "驼背"]},
    {"id": "bone_pain", "en": "Bone pain", "zh": "骨痛", "cat": "skeletal",
     "syn": ["bone pain", "bone ache", "骨痛", "骨头疼"]},
    {"id": "facial_bone_changes", "en": "Facial bone changes", "zh": "面部骨骼改变", "cat": "skeletal",
     "syn": ["frontal bossing", "facial bone", "面部骨骼", "额部突出"]},
    # ---- 神经 ----
    {"id": "seizures", "en": "Seizures", "zh": "癫痫发作", "cat": "neuro",
     "syn": ["seizure", "convulsion", "epilepsy", "抽搐", "癫痫"]},
    {"id": "developmental_delay", "en": "Developmental delay", "zh": "发育迟缓", "cat": "neuro",
     "syn": ["developmental delay", "milestones", "发育迟缓", "发育落后"]},
    {"id": "cognitive_decline", "en": "Cognitive decline", "zh": "认知下降", "cat": "neuro",
     "syn": ["memory loss", "cognitive decline", "认知下降", "记性差"]},
    {"id": "chorea", "en": "Chorea", "zh": "舞蹈样动作", "cat": "neuro",
     "syn": ["chorea", "jerky movements", "舞蹈", "不自主动作"]},
    {"id": "tremor", "en": "Tremor", "zh": "震颤", "cat": "neuro", "syn": ["tremor", "shaking hands", "震颤", "手抖"]},
    {"id": "dysarthria", "en": "Slurred speech", "zh": "构音障碍", "cat": "neuro",
     "syn": ["slurred speech", "dysarthria", "说话不清", "构音"]},
    {"id": "muscle_weakness", "en": "Muscle weakness", "zh": "肌无力", "cat": "neuro",
     "syn": ["muscle weakness", "cannot climb stairs", "肌无力", "腿没劲"]},
    {"id": "hypotonia", "en": "Hypotonia", "zh": "肌张力低", "cat": "neuro",
     "syn": ["hypotonia", "floppy baby", "肌张力低", "软宝宝"]},
    {"id": "peripheral_neuropathy", "en": "Burning hand/foot pain", "zh": "手足烧灼样疼痛", "cat": "neuro",
     "syn": ["burning pain", "numb hands", "neuropathy", "烧灼样", "手足麻木"]},
    {"id": "hearing_loss", "en": "Hearing loss", "zh": "听力下降", "cat": "neuro",
     "syn": ["hearing loss", "deaf", "听力下降", "耳聋"]},
    {"id": "psychiatric", "en": "Psychiatric symptoms", "zh": "精神症状", "cat": "neuro",
     "syn": ["psychiatric", "hallucination", "depression", "精神症状", "幻觉"]},
    {"id": "chronic_pain", "en": "Chronic pain", "zh": "慢性疼痛", "cat": "neuro",
     "syn": ["chronic pain", "daily pain", "慢性疼痛", "长期疼"]},
    # ---- 眼 ----
    {"id": "lens_dislocation", "en": "Lens dislocation", "zh": "晶状体脱位", "cat": "eye",
     "syn": ["lens dislocation", "ectopia lentis", "晶状体脱位"]},
    {"id": "nystagmus", "en": "Nystagmus", "zh": "眼球震颤", "cat": "eye",
     "syn": ["nystagmus", "eye wobble", "眼球震颤"]},
    {"id": "photophobia", "en": "Photophobia", "zh": "畏光", "cat": "eye",
     "syn": ["photophobia", "light hurts eyes", "畏光", "怕光"]},
    {"id": "reduced_vision", "en": "Reduced vision", "zh": "视力下降", "cat": "eye",
     "syn": ["poor vision", "reduced vision", "视力下降", "看不清"]},
    {"id": "corneal_opacity", "en": "Corneal opacity / rings", "zh": "角膜混浊/环", "cat": "eye",
     "syn": ["corneal ring", "kayser fleischer", "角膜环", "角膜混浊"]},
    # ---- 心肺 ----
    {"id": "aortic_dilation", "en": "Aortic dilation", "zh": "主动脉扩张", "cat": "cardio",
     "syn": ["aortic dilation", "aortic root", "主动脉扩张", "主动脉瘤"]},
    {"id": "heart_failure", "en": "Heart failure", "zh": "心力衰竭", "cat": "cardio",
     "syn": ["heart failure", "cardiac failure", "心衰", "心力衰竭"]},
    {"id": "chronic_cough", "en": "Chronic cough", "zh": "慢性咳嗽", "cat": "cardio",
     "syn": ["chronic cough", "cough for months", "慢性咳嗽", "长期咳嗽"]},
    {"id": "breathing_difficulty", "en": "Breathing difficulty", "zh": "呼吸困难", "cat": "cardio",
     "syn": ["breathing difficulty", "shortness of breath", "呼吸困难", "喘不上气"]},
    {"id": "clubbing", "en": "Clubbing", "zh": "杵状指", "cat": "cardio",
     "syn": ["clubbing", "clubbed fingers", "杵状指"]},
    # ---- 腹部 ----
    {"id": "hepatomegaly", "en": "Enlarged liver", "zh": "肝肿大", "cat": "abdomen",
     "syn": ["hepatomegaly", "large liver", "肝肿大", "肝大"]},
    {"id": "splenomegaly", "en": "Enlarged spleen", "zh": "脾肿大", "cat": "abdomen",
     "syn": ["splenomegaly", "large spleen", "脾肿大", "脾大"]},
    {"id": "abdominal_pain", "en": "Abdominal pain", "zh": "腹痛", "cat": "abdomen",
     "syn": ["abdominal pain", "stomach pain", "腹痛", "肚子疼"]},
    {"id": "diarrhea", "en": "Diarrhea", "zh": "腹泻", "cat": "abdomen",
     "syn": ["diarrhea", "loose stool", "腹泻", "拉肚子"]},
    {"id": "vomiting", "en": "Vomiting", "zh": "呕吐", "cat": "abdomen",
     "syn": ["vomiting", "throwing up", "呕吐", "吐"]},
    {"id": "jaundice", "en": "Jaundice", "zh": "黄疸", "cat": "abdomen",
     "syn": ["jaundice", "yellow eyes", "黄疸", "眼白发黄"]},
    # ---- 血液 ----
    {"id": "anemia", "en": "Anemia", "zh": "贫血", "cat": "blood",
     "syn": ["anemia", "low hemoglobin", "贫血", "血红蛋白低"]},
    {"id": "thrombocytopenia", "en": "Low platelets", "zh": "血小板减少", "cat": "blood",
     "syn": ["low platelets", "thrombocytopenia", "血小板减少"]},
    {"id": "painful_crises", "en": "Painful crises", "zh": "疼痛危象", "cat": "blood",
     "syn": ["pain crisis", "vaso-occlusive", "疼痛危象", "剧痛发作"]},
    {"id": "frequent_infections", "en": "Frequent infections", "zh": "反复感染", "cat": "blood",
     "syn": ["frequent infections", "recurrent infection", "反复感染", "常生病"]},
    # ---- 代谢/肾 ----
    {"id": "proteinuria", "en": "Protein in urine", "zh": "蛋白尿", "cat": "metabolic",
     "syn": ["proteinuria", "protein in urine", "蛋白尿"]},
    {"id": "kidney_problems", "en": "Kidney problems", "zh": "肾脏受累", "cat": "metabolic",
     "syn": ["kidney", "renal mass", "肾脏", "肾占位"]},
    {"id": "dark_urine", "en": "Dark urine", "zh": "尿色加深", "cat": "metabolic",
     "syn": ["dark urine", "red urine", "尿色加深", "酱油色尿"]},
    {"id": "hyperammonemia", "en": "High ammonia", "zh": "血氨升高", "cat": "metabolic",
     "syn": ["high ammonia", "hyperammonemia", "血氨", "血氨升高"]},
    {"id": "low_sodium", "en": "Low sodium", "zh": "低钠血症", "cat": "metabolic",
     "syn": ["low sodium", "hyponatremia", "低钠", "低钠血症"]},
    {"id": "anaphylaxis", "en": "Anaphylaxis", "zh": "过敏性休克", "cat": "metabolic",
     "syn": ["anaphylaxis", "severe allergy", "过敏性休克", "严重过敏"]},
    # ---- 其他 ----
    {"id": "male_infertility", "en": "Male infertility", "zh": "男性不育", "cat": "other",
     "syn": ["infertility", "cannot conceive", "不育", "不孕"]},
]  # 症状列表结束

# 症状 id -> 元信息，供频率映射与前端展示。
SYMPTOM_MAP = {item["id"]: item for item in SYMPTOMS}  # 字典索引

# 症状类别（前端分组展示）。
SYMPTOM_CATEGORIES = [  # 类别列表
    {"id": "general", "en": "General", "zh": "全身"},
    {"id": "skin", "en": "Skin", "zh": "皮肤"},
    {"id": "skeletal", "en": "Skeletal", "zh": "骨骼"},
    {"id": "neuro", "en": "Neurological", "zh": "神经"},
    {"id": "eye", "en": "Eyes", "zh": "眼"},
    {"id": "cardio", "en": "Heart & lungs", "zh": "心肺"},
    {"id": "abdomen", "en": "Abdomen", "zh": "腹部"},
    {"id": "blood", "en": "Blood", "zh": "血液"},
    {"id": "metabolic", "en": "Metabolic & kidney", "zh": "代谢与肾"},
    {"id": "other", "en": "Other", "zh": "其他"},
]  # 结束

# ---------------------------------------------------------------------------
# 二、18 种罕见病知识库
# ---------------------------------------------------------------------------

# 每条记录：id、双语名、患病率（每 10 万人）、患病率说明、起病年龄、遗传方式、基因、
# 表型（症状 id -> 频率）、建议检查（双语）、参考方向（科室/中心）、补充说明。
DISEASES = [  # 疾病列表
    {
        "id": "marfan", "en": "Marfan syndrome", "zh": "马凡综合征",  # 名称
        "prevalence": 20.0, "prev_en": "about 1 in 5,000 people", "prev_zh": "约 1/5000",  # 患病率
        "onset_en": "Childhood to adolescence", "onset_zh": "儿童至青春期",  # 起病
        "inheritance_en": "Autosomal dominant (FBN1)", "inheritance_zh": "常染色体显性（FBN1）",  # 遗传
        "gene": "FBN1",  # 基因
        "phenotypes": {"tall_stature": 0.90, "long_fingers": 0.90,  # 表型频率
                       "joint_hypermobility": 0.70, "lens_dislocation": 0.60,
                       "aortic_dilation": 0.80, "pectus_excavatum": 0.60,
                       "scoliosis": 0.50, "family_history": 0.70, "fatigue": 0.30},
        "tests": [{"en": "Echocardiography (aortic root diameter)", "zh": "心脏超声（测主动脉根部内径）"},
                  {"en": "Slit-lamp eye examination", "zh": "裂隙灯眼科检查"},
                  {"en": "FBN1 genetic testing", "zh": "FBN1 基因检测"},
                  {"en": "Skeletal survey / Ghent criteria assessment", "zh": "骨骼评估（Ghent 标准）"}],
        "specialty_en": "Medical genetics + cardiology", "specialty_zh": "遗传咨询门诊 + 心内科",
        "note_en": "Aortic dissection is the main life-threatening risk; beta-blockers and planned follow-up matter.",
        "note_zh": "主要致命风险是主动脉夹层；β 受体阻滞剂与规律随访很关键。",
    },
    {
        "id": "fabry", "en": "Fabry disease", "zh": "法布雷病",
        "prevalence": 2.5, "prev_en": "about 1 in 40,000", "prev_zh": "约 1/40000",
        "onset_en": "Childhood (pain), adulthood (organ damage)", "onset_zh": "儿童期疼痛，成年后器官损害",
        "inheritance_en": "X-linked (GLA)", "inheritance_zh": "X 连锁（GLA）",
        "gene": "GLA",
        "phenotypes": {"peripheral_neuropathy": 0.80, "angiokeratoma": 0.70,  # 表型
                       "proteinuria": 0.55, "heart_failure": 0.30,
                       "corneal_opacity": 0.50, "hearing_loss": 0.40,
                       "fatigue": 0.50, "abdominal_pain": 0.30, "family_history": 0.60},
        "tests": [{"en": "Alpha-galactosidase A enzyme activity", "zh": "α-半乳糖苷酶 A 活性"},
                  {"en": "Lyso-Gb3 biomarker", "zh": "Lyso-Gb3 生物标志物"},
                  {"en": "Urine protein and eGFR", "zh": "尿蛋白与肾小球滤过率"},
                  {"en": "GLA gene sequencing", "zh": "GLA 基因测序"}],
        "specialty_en": "Metabolic disease centre + nephrology", "specialty_zh": "代谢病中心 + 肾内科",
        "note_en": "Burning hand/foot pain plus kidney or heart involvement is the classic adult pattern.",
        "note_zh": "手足烧灼样疼痛合并肾或心脏受累，是成年患者最常见的组合。",
    },
    {
        "id": "gaucher", "en": "Gaucher disease", "zh": "戈谢病",
        "prevalence": 2.0, "prev_en": "about 1 in 50,000", "prev_zh": "约 1/50000",
        "onset_en": "Any age, often childhood", "onset_zh": "任何年龄，儿童多见",
        "inheritance_en": "Autosomal recessive (GBA1)", "inheritance_zh": "常染色体隐性（GBA1）",
        "gene": "GBA1",
        "phenotypes": {"splenomegaly": 0.90, "hepatomegaly": 0.80, "thrombocytopenia": 0.70,
                       "anemia": 0.70, "bone_pain": 0.60, "fatigue": 0.60, "easy_bruising": 0.50},
        "tests": [{"en": "Beta-glucocerebrosidase enzyme assay", "zh": "β-葡萄糖脑苷脂酶活性"},
                  {"en": "Complete blood count + spleen ultrasound", "zh": "血常规 + 脾脏超声"},
                  {"en": "Bone MRI for marrow infiltration", "zh": "骨髓 MRI"},
                  {"en": "GBA1 sequencing", "zh": "GBA1 基因测序"}],
        "specialty_en": "Hematology + metabolic genetics", "specialty_zh": "血液科 + 遗传代谢",
        "note_en": "Unexplained splenomegaly with low platelets in a young person should trigger enzyme testing.",
        "note_zh": "年轻人出现不明原因脾大伴血小板减少，应尽快查酶活性。",
    },
    {
        "id": "pompe", "en": "Pompe disease", "zh": "庞贝病",
        "prevalence": 2.0, "prev_en": "about 1 in 40,000", "prev_zh": "约 1/40000",
        "onset_en": "Infantile or late-onset adult form", "onset_zh": "婴儿型或成人晚发型",
        "inheritance_en": "Autosomal recessive (GAA)", "inheritance_zh": "常染色体隐性（GAA）",
        "gene": "GAA",
        "phenotypes": {"muscle_weakness": 0.90, "fatigue": 0.60, "breathing_difficulty": 0.60,
                       "hypotonia": 0.60, "hepatomegaly": 0.30, "developmental_delay": 0.35,
                       "family_history": 0.40},
        "tests": [{"en": "Acid alpha-glucosidase (GAA) enzyme activity", "zh": "酸性 α-葡糖苷酶活性"},
                  {"en": "CK level and EMG", "zh": "肌酸激酶与肌电图"},
                  {"en": "Respiratory function tests", "zh": "肺功能检查"},
                  {"en": "GAA gene sequencing", "zh": "GAA 基因测序"}],
        "specialty_en": "Neuromuscular clinic", "specialty_zh": "神经肌肉病门诊",
        "note_en": "Proximal weakness with breathing problems and elevated CK suggests a glycogen storage myopathy.",
        "note_zh": "近端肌无力伴呼吸问题与肌酸激酶升高，提示糖原贮积性肌病。",
    },
    {
        "id": "wilson", "en": "Wilson disease", "zh": "肝豆状核变性",
        "prevalence": 3.0, "prev_en": "about 1 in 30,000", "prev_zh": "约 1/30000",
        "onset_en": "Childhood to young adulthood", "onset_zh": "儿童至青年",
        "inheritance_en": "Autosomal recessive (ATP7B)", "inheritance_zh": "常染色体隐性（ATP7B）",
        "gene": "ATP7B",
        "phenotypes": {"tremor": 0.70, "dysarthria": 0.60, "corneal_opacity": 0.50,
                       "psychiatric": 0.50, "jaundice": 0.45, "hepatomegaly": 0.40,
                       "fatigue": 0.40, "cognitive_decline": 0.30, "family_history": 0.40},
        "tests": [{"en": "Serum ceruloplasmin and 24h urinary copper", "zh": "血清铜蓝蛋白与 24 小时尿铜"},
                  {"en": "Slit-lamp for Kayser-Fleischer rings", "zh": "裂隙灯查 KF 环"},
                  {"en": "Liver function and ultrasound", "zh": "肝功能与肝脏超声"},
                  {"en": "ATP7B sequencing", "zh": "ATP7B 基因测序"}],
        "specialty_en": "Hepatology + neurology", "specialty_zh": "肝病科 + 神经内科",
        "note_en": "Treatable if caught early: any young patient with movement disorder plus liver signs needs copper studies.",
        "note_zh": "早发现可治疗：年轻患者出现运动障碍合并肝脏异常，务必查铜代谢。",
    },
    {
        "id": "hae", "en": "Hereditary angioedema", "zh": "遗传性血管性水肿",
        "prevalence": 2.0, "prev_en": "about 1 in 50,000", "prev_zh": "约 1/50000",
        "onset_en": "Childhood to early adulthood", "onset_zh": "儿童至成年早期",
        "inheritance_en": "Autosomal dominant (SERPING1)", "inheritance_zh": "常染色体显性（SERPING1）",
        "gene": "SERPING1",
        "phenotypes": {"swelling_attacks": 0.90, "abdominal_pain": 0.70, "family_history": 0.70,
                       "breathing_difficulty": 0.30, "vomiting": 0.30, "rash": 0.05},
        "tests": [{"en": "C4, C1-inhibitor level and function", "zh": "C4、C1 抑制物浓度与功能"},
                  {"en": "Tryptase to exclude mast cell disease", "zh": "类胰蛋白酶（排除肥大细胞病）"},
                  {"en": "SERPING1 sequencing", "zh": "SERPING1 基因测序"}],
        "specialty_en": "Immunology / allergy centre", "specialty_zh": "免疫/变态反应中心",
        "note_en": "Attacks have no urticaria and do not respond to antihistamines; laryngeal swelling is an emergency.",
        "note_zh": "发作不伴荨麻疹、抗组胺药无效；出现喉头水肿属急症。",
    },
    {
        "id": "eds", "en": "Hypermobile Ehlers-Danlos syndrome", "zh": "关节过度活动型埃勒斯-当洛斯综合征",
        "prevalence": 20.0, "prev_en": "about 1 in 5,000", "prev_zh": "约 1/5000",
        "onset_en": "Childhood", "onset_zh": "儿童期",
        "inheritance_en": "Often autosomal dominant (diagnosis is clinical)",
        "inheritance_zh": "多为常染色体显性（以临床诊断为主）",
        "gene": "unknown / multiple",
        "phenotypes": {"joint_hypermobility": 0.95, "stretchy_skin": 0.80, "easy_bruising": 0.70,
                       "chronic_pain": 0.70, "fatigue": 0.50, "poor_wound_healing": 0.50,
                       "scoliosis": 0.30},
        "tests": [{"en": "Beighton score and clinical criteria", "zh": "Beighton 评分与临床标准"},
                  {"en": "Echocardiography if vascular features appear", "zh": "出现血管表现时做心脏超声"},
                  {"en": "Physiotherapy assessment", "zh": "康复科评估"}],
        "specialty_en": "Rheumatology + rehabilitation", "specialty_zh": "风湿免疫科 + 康复科",
        "note_en": "Management is mostly exercise and joint protection; the vascular subtype needs different care.",
        "note_zh": "治疗以运动训练与关节保护为主；血管型需完全不同的管理。",
    },
    {
        "id": "albinism", "en": "Oculocutaneous albinism", "zh": "眼皮肤白化病",
        "prevalence": 6.0, "prev_en": "about 1 in 17,000", "prev_zh": "约 1/17000",
        "onset_en": "Present at birth", "onset_zh": "出生时即表现",
        "inheritance_en": "Autosomal recessive (TYR etc.)", "inheritance_zh": "常染色体隐性（TYR 等）",
        "gene": "TYR / OCA2",
        "phenotypes": {"hypopigmentation": 0.95, "nystagmus": 0.80, "photophobia": 0.80,
                       "reduced_vision": 0.80, "family_history": 0.40},
        "tests": [{"en": "Ophthalmological assessment (visual acuity, fovea)", "zh": "眼科评估（视力、黄斑）"},
                  {"en": "TYR / OCA2 genetic testing", "zh": "TYR/OCA2 基因检测"},
                  {"en": "Skin surveillance for sun damage", "zh": "皮肤防晒与随访"}],
        "specialty_en": "Ophthalmology + dermatology", "specialty_zh": "眼科 + 皮肤科",
        "note_en": "Vision support and strict sun protection are the main interventions.",
        "note_zh": "主要干预是视力支持与严格防晒。",
    },
    {
        "id": "nf1", "en": "Neurofibromatosis type 1", "zh": "神经纤维瘤病 1 型",
        "prevalence": 33.0, "prev_en": "about 1 in 3,000", "prev_zh": "约 1/3000",
        "onset_en": "Childhood", "onset_zh": "儿童期",
        "inheritance_en": "Autosomal dominant (NF1)", "inheritance_zh": "常染色体显性（NF1）",
        "gene": "NF1",
        "phenotypes": {"cafe_au_lait": 0.95, "skin_nodules": 0.80, "freckling": 0.70,
                       "reduced_vision": 0.25, "scoliosis": 0.25, "family_history": 0.50,
                       "developmental_delay": 0.20},
        "tests": [{"en": "Clinical NIH criteria assessment", "zh": "NIH 临床标准评估"},
                  {"en": "MRI for optic pathway glioma if vision changes", "zh": "视力变化时做视路 MRI"},
                  {"en": "NF1 sequencing", "zh": "NF1 基因检测"}],
        "specialty_en": "Genetics + paediatric neurology", "specialty_zh": "遗传科 + 小儿神经",
        "note_en": "Six or more cafe-au-lait spots plus axillary freckling is the classic paediatric presentation.",
        "note_zh": "6 个以上牛奶咖啡斑加腋窝雀斑，是儿童期最典型的表现。",
    },
    {
        "id": "tsc", "en": "Tuberous sclerosis complex", "zh": "结节性硬化症",
        "prevalence": 17.0, "prev_en": "about 1 in 6,000", "prev_zh": "约 1/6000",
        "onset_en": "Infancy / childhood", "onset_zh": "婴儿期/儿童期",
        "inheritance_en": "Autosomal dominant (TSC1/TSC2)", "inheritance_zh": "常染色体显性（TSC1/TSC2）",
        "gene": "TSC1 / TSC2",
        "phenotypes": {"seizures": 0.85, "hypopigmentation": 0.80, "facial_angiofibroma": 0.75,
                       "developmental_delay": 0.60, "kidney_problems": 0.50, "psychiatric": 0.25},
        "tests": [{"en": "Brain MRI", "zh": "头颅 MRI"},
                  {"en": "Renal ultrasound / MRI", "zh": "肾脏超声/MRI"},
                  {"en": "EEG and developmental assessment", "zh": "脑电图与发育评估"},
                  {"en": "TSC1/TSC2 testing", "zh": "TSC1/TSC2 基因检测"}],
        "specialty_en": "Paediatric neurology + genetics", "specialty_zh": "小儿神经 + 遗传科",
        "note_en": "Infantile spasms with pale patches should prompt MRI and genetic testing.",
        "note_zh": "婴儿期痉挛发作合并色素减退斑，应尽快做头颅 MRI 与基因检测。",
    },
    {
        "id": "huntington", "en": "Huntington disease", "zh": "亨廷顿舞蹈病",
        "prevalence": 7.0, "prev_en": "about 1 in 15,000", "prev_zh": "约 1/15000",
        "onset_en": "Adulthood (30–50 years)", "onset_zh": "成年（30–50 岁）",
        "inheritance_en": "Autosomal dominant (HTT repeat)", "inheritance_zh": "常染色体显性（HTT 重复）",
        "gene": "HTT",
        "phenotypes": {"chorea": 0.90, "cognitive_decline": 0.80, "family_history": 0.90,
                       "psychiatric": 0.60, "dysarthria": 0.50, "weight_loss": 0.30},
        "tests": [{"en": "HTT CAG repeat testing with genetic counselling", "zh": "HTT CAG 重复检测（需遗传咨询）"},
                  {"en": "Brain MRI (caudate atrophy)", "zh": "头颅 MRI（尾状核萎缩）"},
                  {"en": "Neuropsychological assessment", "zh": "神经心理评估"}],
        "specialty_en": "Neurology + genetics counselling", "specialty_zh": "神经内科 + 遗传咨询",
        "note_en": "Predictive testing must follow counselling protocols because of the impact on family members.",
        "note_zh": "预测性检测必须遵循遗传咨询流程，因为它会影响到整个家庭。",
    },
    {
        "id": "mastocytosis", "en": "Systemic mastocytosis", "zh": "系统性肥大细胞增多症",
        "prevalence": 0.7, "prev_en": "about 1 in 150,000", "prev_zh": "约 1/150000",
        "onset_en": "Adulthood (children: cutaneous form)", "onset_zh": "成年（儿童多为皮肤型）",
        "inheritance_en": "Usually sporadic (KIT D816V)", "inheritance_zh": "多为散发（KIT D816V）",
        "gene": "KIT",
        "phenotypes": {"urticaria_pigmentosa": 0.80, "flushing": 0.70, "anaphylaxis": 0.40,
                       "diarrhea": 0.50, "abdominal_pain": 0.40, "bone_pain": 0.30,
                       "fatigue": 0.40},
        "tests": [{"en": "Serum tryptase", "zh": "血清类胰蛋白酶"},
                  {"en": "Bone marrow biopsy with KIT D816V", "zh": "骨髓活检 + KIT D816V"},
                  {"en": "Allergy workup to exclude other causes", "zh": "过敏原检查以排除其他原因"}],
        "specialty_en": "Hematology / allergy", "specialty_zh": "血液科/变态反应科",
        "note_en": "Flushing with anaphylaxis and a high baseline tryptase points to a mast cell disorder.",
        "note_zh": "潮红伴过敏性休克、基础类胰蛋白酶升高，提示肥大细胞疾病。",
    },
    {
        "id": "aip", "en": "Acute intermittent porphyria", "zh": "急性间歇性卟啉病",
        "prevalence": 2.0, "prev_en": "about 1 in 50,000", "prev_zh": "约 1/50000",
        "onset_en": "Young adulthood", "onset_zh": "青年期",
        "inheritance_en": "Autosomal dominant (HMBS)", "inheritance_zh": "常染色体显性（HMBS）",
        "gene": "HMBS",
        "phenotypes": {"abdominal_pain": 0.90, "vomiting": 0.60, "psychiatric": 0.50,
                       "peripheral_neuropathy": 0.50, "dark_urine": 0.50, "low_sodium": 0.40,
                       "fatigue": 0.40, "family_history": 0.40},
        "tests": [{"en": "Urine porphobilinogen and delta-ALA during an attack", "zh": "发作期尿 PBG 与 δ-ALA"},
                  {"en": "Serum sodium", "zh": "血钠"},
                  {"en": "HMBS sequencing after recovery", "zh": "缓解后 HMBS 基因检测"}],
        "specialty_en": "Metabolic / hematology", "specialty_zh": "代谢病/血液科",
        "note_en": "Severe abdominal pain without peritoneal signs plus dark urine is the classic attack.",
        "note_zh": "剧烈腹痛但腹部体征不明显，伴尿色加深，是典型发作。",
    },
    {
        "id": "cf", "en": "Cystic fibrosis", "zh": "囊性纤维化",
        "prevalence": 4.0, "prev_en": "about 1 in 3,000 (Caucasian populations)", "prev_zh": "约 1/3000（白种人群）",
        "onset_en": "Infancy / childhood", "onset_zh": "婴儿期/儿童期",
        "inheritance_en": "Autosomal recessive (CFTR)", "inheritance_zh": "常染色体隐性（CFTR）",
        "gene": "CFTR",
        "phenotypes": {"chronic_cough": 0.90, "breathing_difficulty": 0.70, "diarrhea": 0.60,
                       "weight_loss": 0.50, "clubbing": 0.50, "male_infertility": 0.40,
                       "family_history": 0.40},
        "tests": [{"en": "Sweat chloride test", "zh": "汗液氯离子检测"},
                  {"en": "Chest CT and sputum culture", "zh": "胸部 CT 与痰培养"},
                  {"en": "CFTR sequencing", "zh": "CFTR 基因检测"}],
        "specialty_en": "Respiratory medicine (CF centre)", "specialty_zh": "呼吸科（CF 中心）",
        "note_en": "Chronic productive cough with salty sweat and poor growth is the paediatric pattern.",
        "note_zh": "慢性咳痰、汗液偏咸、生长发育差，是儿童期的典型组合。",
    },
    {
        "id": "sickle", "en": "Sickle cell disease", "zh": "镰状细胞病",
        "prevalence": 20.0, "prev_en": "about 1 in 5,000 in endemic regions", "prev_zh": "疟疾流行区约 1/5000",
        "onset_en": "Infancy (after 6 months)", "onset_zh": "婴儿期（6 个月后）",
        "inheritance_en": "Autosomal recessive (HBB)", "inheritance_zh": "常染色体隐性（HBB）",
        "gene": "HBB",
        "phenotypes": {"painful_crises": 0.90, "anemia": 0.90, "jaundice": 0.60,
                       "bone_pain": 0.60, "frequent_infections": 0.50, "splenomegaly": 0.40,
                       "family_history": 0.50},
        "tests": [{"en": "Hemoglobin electrophoresis", "zh": "血红蛋白电泳"},
                  {"en": "Complete blood count + reticulocytes", "zh": "血常规 + 网织红细胞"},
                  {"en": "HBB genotyping", "zh": "HBB 基因分型"}],
        "specialty_en": "Hematology", "specialty_zh": "血液科",
        "note_en": "Pain crises with anemia and jaundice: always check hemoglobin electrophoresis early.",
        "note_zh": "疼痛危象伴贫血与黄疸：应尽早做血红蛋白电泳。",
    },
    {
        "id": "thalassemia", "en": "Beta-thalassemia major", "zh": "重型 β 地中海贫血",
        "prevalence": 10.0, "prev_en": "1 in 10,000 in Mediterranean/Asian regions",
        "prev_zh": "地中海/亚洲地区约 1/10000",
        "onset_en": "Infancy (6–24 months)", "onset_zh": "婴儿期（6–24 个月）",
        "inheritance_en": "Autosomal recessive (HBB)", "inheritance_zh": "常染色体隐性（HBB）",
        "gene": "HBB",
        "phenotypes": {"anemia": 0.95, "splenomegaly": 0.80, "jaundice": 0.70,
                       "hepatomegaly": 0.60, "facial_bone_changes": 0.50, "fatigue": 0.70,
                       "family_history": 0.50},
        "tests": [{"en": "Complete blood count with MCV/MCH", "zh": "血常规（MCV/MCH）"},
                  {"en": "Hemoglobin electrophoresis / HPLC", "zh": "血红蛋白电泳/HPLC"},
                  {"en": "Iron studies to exclude iron deficiency", "zh": "铁代谢（排除缺铁）"},
                  {"en": "HBB sequencing", "zh": "HBB 基因测序"}],
        "specialty_en": "Hematology (thalassemia centre)", "specialty_zh": "血液科（地贫中心）",
        "note_en": "Transfusion-dependent anaemia with splenomegaly and facial changes appears in the first two years.",
        "note_zh": "依赖输血的贫血、脾大与面部骨骼改变，多在出生后两年内出现。",
    },
    {
        "id": "mma", "en": "Methylmalonic acidemia", "zh": "甲基丙二酸血症",
        "prevalence": 2.0, "prev_en": "about 1 in 50,000", "prev_zh": "约 1/50000",
        "onset_en": "Neonatal period / infancy", "onset_zh": "新生儿期/婴儿期",
        "inheritance_en": "Autosomal recessive (MUT, MMAA, MMAB...)",
        "inheritance_zh": "常染色体隐性（MUT、MMAA、MMAB 等）",
        "gene": "MUT / MMAA / MMAB",
        "phenotypes": {"vomiting": 0.70, "developmental_delay": 0.70, "hypotonia": 0.60,
                       "hyperammonemia": 0.60, "seizures": 0.30, "fatigue": 0.40,
                       "family_history": 0.30},
        "tests": [{"en": "Plasma amino acids and acylcarnitine profile", "zh": "血氨基酸与酰基肉碱谱"},
                  {"en": "Blood gas, ammonia, lactate", "zh": "血气、血氨、乳酸"},
                  {"en": "Urine organic acids (methylmalonic acid)", "zh": "尿有机酸（甲基丙二酸）"},
                  {"en": "MUT gene sequencing", "zh": "MUT 基因测序"}],
        "specialty_en": "Metabolic disease centre (emergency)", "specialty_zh": "遗传代谢病中心（急诊）",
        "note_en": "Neonatal vomiting with lethargy and high ammonia is a metabolic emergency — treat immediately.",
        "note_zh": "新生儿呕吐、嗜睡伴血氨升高属代谢急症，需立即处理。",
    },
    {
        "id": "sma", "en": "Spinal muscular atrophy", "zh": "脊髓性肌萎缩症",
        "prevalence": 10.0, "prev_en": "about 1 in 10,000 live births", "prev_zh": "约 1/10000 活产儿",
        "onset_en": "Infancy to childhood (types I–III)", "onset_zh": "婴儿至儿童（I–III 型）",
        "inheritance_en": "Autosomal recessive (SMN1)", "inheritance_zh": "常染色体隐性（SMN1）",
        "gene": "SMN1",
        "phenotypes": {"muscle_weakness": 0.95, "hypotonia": 0.80, "breathing_difficulty": 0.40,
                       "developmental_delay": 0.30, "family_history": 0.40},
        "tests": [{"en": "SMN1 deletion testing (MLPA)", "zh": "SMN1 缺失检测（MLPA）"},
                  {"en": "CK level and nerve conduction", "zh": "肌酸激酶与神经传导"},
                  {"en": "Respiratory assessment", "zh": "呼吸功能评估"}],
        "specialty_en": "Paediatric neurology", "specialty_zh": "小儿神经内科",
        "note_en": "Symmetric proximal weakness with preserved cognition and no sensory loss fits SMA.",
        "note_zh": "对称性近端肌无力、认知正常、无感觉障碍，符合 SMA 的画像。",
    },
]  # 疾病列表结束

# 疾病 id -> 记录
DISEASE_MAP = {item["id"]: item for item in DISEASES}  # 字典索引

# 先验：患病率归一化（只在这 18 种疾病内部做鉴别，因此先验和必为 1）。
_PREV_TOTAL = sum(item["prevalence"] for item in DISEASES) or 1.0  # 总患病率
PRIORS = {item["id"]: item["prevalence"] / _PREV_TOTAL for item in DISEASES}  # 先验概率

# 全局表型背景率：某症状在 18 种疾病中出现的比例，用于平滑似然、避免“非此即彼”。
GLOBAL_RATE = {symptom["id"]: sum(1 for d in DISEASES if symptom["id"] in d["phenotypes"]) / float(len(DISEASES))
               for symptom in SYMPTOMS}  # 背景率字典
LIKELIHOOD_ALPHA = 0.30  # 平滑权重（0=纯频率，1=纯背景）
TEMPERATURE = 0.60  # 概率温度：<1 表示降低自信、保留不确定性

# ---------------------------------------------------------------------------
# 三、知识图谱
# ---------------------------------------------------------------------------

# 构建三元组图：疾病 -has_phenotype-> 症状；疾病 -suggested_test-> 检查；疾病 -referred_to-> 专科；疾病 -caused_by-> 基因。
GRAPH = KnowledgeGraph()  # 图实例


def _build_graph():  # 建图函数
    """把知识库写进图：节点带双语标签，边带权重（表型频率）。"""
    for disease in DISEASES:  # 遍历疾病
        disease_node = "disease:" + disease["id"]  # 疾病节点 id
        GRAPH.add_node(disease_node, label=disease["en"], node_type="disease",  # 添加节点
                       label_zh=disease["zh"], prevalence=disease["prevalence"])  # 附加属性
        GRAPH.add_node("gene:" + disease["gene"], label=disease["gene"], node_type="gene")  # 基因节点
        GRAPH.add_edge(disease_node, "caused_by", "gene:" + disease["gene"], 1.0)  # 疾病-基因
        GRAPH.add_node("specialty:" + disease["specialty_en"], label=disease["specialty_en"],
                       node_type="specialty", label_zh=disease["specialty_zh"])  # 专科节点
        GRAPH.add_edge(disease_node, "referred_to", "specialty:" + disease["specialty_en"], 1.0)  # 疾病-专科
        for symptom_id, freq in disease["phenotypes"].items():  # 遍历表型
            meta = SYMPTOM_MAP.get(symptom_id)  # 取症状元信息
            if not meta:  # 数据保护
                continue  # 跳过
            node_id = "symptom:" + symptom_id  # 症状节点 id
            GRAPH.add_node(node_id, label=meta["en"], node_type="symptom",  # 添加节点
                           label_zh=meta["zh"], category=meta["cat"])  # 附加属性
            GRAPH.add_edge(disease_node, "has_phenotype", node_id, freq)  # 疾病-表型（权重=频率）
        for index, test in enumerate(disease["tests"]):  # 遍历检查
            test_id = "test:%s:%d" % (disease["id"], index)  # 检查节点 id
            GRAPH.add_node(test_id, label=test["en"], node_type="test", label_zh=test["zh"])  # 节点
            GRAPH.add_edge(disease_node, "suggested_test", test_id, 1.0)  # 疾病-检查
    return GRAPH  # 返回


_build_graph()  # 模块加载时建图（毫秒级）

# ---------------------------------------------------------------------------
# 四、临床规则（红旗组合 → 检查与就诊方向）
# ---------------------------------------------------------------------------

RULES = [  # 规则列表
    {"id": "aorta", "level": "urgent", "need": {"aortic_dilation"},  # 主动脉风险
     "en": "Aortic dilation is reported: arrange echocardiography now and avoid strenuous lifting until reviewed.",
     "zh": "提到主动脉扩张：尽快做心脏超声，未评估前避免剧烈负重。"},
    {"id": "lens", "level": "urgent", "need": {"lens_dislocation"},  # 晶状体脱位
     "en": "Lens dislocation strongly suggests a connective-tissue disorder; urgent ophthalmology and genetics review.",
     "zh": "晶状体脱位高度提示结缔组织病：尽快眼科与遗传科评估。"},
    {"id": "metabolic_crisis", "level": "emergency", "need": {"hyperammonemia"},  # 代谢危象
     "en": "High ammonia is a metabolic emergency: check blood gas, glucose, ammonia and start metabolic pathway care.",
     "zh": "血氨升高属代谢急症：立即查血气、血糖、血氨并按代谢病流程处理。"},
    {"id": "airway", "level": "emergency", "need": {"swelling_attacks", "breathing_difficulty"},  # 气道风险
     "en": "Recurrent swelling with breathing difficulty can mean laryngeal oedema: go to emergency care immediately.",
     "zh": "反复肿胀合并呼吸困难可能为喉头水肿：立即急诊处理。"},
    {"id": "anaphylaxis", "level": "emergency", "need": {"anaphylaxis"},  # 过敏性休克
     "en": "Anaphylaxis needs acute treatment first; afterwards measure baseline tryptase and investigate mast cells.",
     "zh": "过敏性休克先按急症处理；稳定后测基础类胰蛋白酶并排查肥大细胞疾病。"},
    {"id": "porphyria", "level": "urgent", "need": {"dark_urine", "abdominal_pain"},  # 卟啉病
     "en": "Abdominal pain with dark urine: collect urine porphobilinogen during the attack and review the drug list.",
     "zh": "腹痛伴尿色加深：发作期查尿 PBG，并复核正在使用的药物。"},
    {"id": "copper", "level": "urgent", "need": {"tremor", "jaundice"},  # 铜代谢
     "en": "Movement disorder with liver signs: check ceruloplasmin, urinary copper and slit-lamp for KF rings.",
     "zh": "运动障碍合并肝脏表现：查铜蓝蛋白、尿铜与裂隙灯 KF 环。"},
    {"id": "cardiac_failure", "level": "urgent", "need": {"heart_failure"},  # 心衰
     "en": "Heart failure in a young patient should trigger a search for a metabolic or genetic cause.",
     "zh": "年轻患者出现心衰，应主动排查代谢性或遗传性病因。"},
    {"id": "infant_hypotonia", "level": "urgent", "need": {"hypotonia"},  # 婴儿肌张力低
     "en": "Hypotonia in an infant needs urgent neuromuscular and metabolic assessment.",
     "zh": "婴儿肌张力低需尽快做神经肌肉与代谢评估。"},
    {"id": "genetic_counsel", "level": "info", "need": {"family_history"},  # 遗传咨询
     "en": "Family history is present: genetic counselling should be offered before testing relatives.",
     "zh": "存在家族史：在为家属做检测前，应先提供遗传咨询。"},
]  # 结束


def _match_rules(observed, age):  # 规则匹配
    """返回命中的规则（含双语动作），并做年龄相关的补充说明。"""
    hits = []  # 结果
    for rule in RULES:  # 遍历规则
        if rule["need"].issubset(observed):  # 条件全部满足
            hits.append({"id": rule["id"], "level": rule["level"],  # 基本信息
                         "en": rule["en"], "zh": rule["zh"]})  # 动作
    if age is not None and age <= 1 and "hypotonia" in observed:  # 婴儿特殊提示
        hits.append({"id": "infant_priority", "level": "urgent",  # 追加规则
                     "en": "Under one year with hypotonia: early intervention and metabolic screening are time-critical.",
                     "zh": "一岁以内伴肌张力低：早期干预与代谢筛查具有时间窗。"})
    return hits  # 返回


# ---------------------------------------------------------------------------
# 五、核心算法
# ---------------------------------------------------------------------------

def match_free_text(text):  # 自由文本 → 症状
    """用同义词表把自然语言映射成症状 id 集合。"""
    low = (text or "").lower()  # 统一小写
    found = []  # 结果
    if not low.strip():  # 空文本
        return found  # 直接返回
    for symptom in SYMPTOMS:  # 遍历词表
        for word in symptom["syn"]:  # 遍历同义词
            if word.lower() in low:  # 命中
                found.append(symptom["id"])  # 记录
                break  # 一个症状只记一次
    return found  # 返回


def _cosine_similarity(observed):  # 余弦相似
    """把已选症状与疾病表型频率向量做余弦相似，返回 0~1 的字典。"""
    if not observed:  # 无输入
        return {disease["id"]: 0.0 for disease in DISEASES}  # 全零
    user_vec = [1.0 if symptom["id"] in observed else 0.0 for symptom in SYMPTOMS]  # 用户的 0/1 向量
    result = {}  # 结果
    for disease in DISEASES:  # 遍历疾病
        disease_vec = [float(disease["phenotypes"].get(symptom["id"], 0.0))  # 疾病频率向量
                       for symptom in SYMPTOMS]
        result[disease["id"]] = round(cosine(user_vec, disease_vec), 4)  # 余弦相似
    return result  # 返回


def bayesian_rank(observed):  # 贝叶斯排序
    """先验 × 表型似然，再按缺失关键表型打折，返回未归一化的分数与明细。"""
    details = []  # 明细
    for disease in DISEASES:  # 遍历疾病
        logp = math.log(max(1e-9, PRIORS[disease["id"]]))  # 先验对数
        matched = []  # 命中表型
        for symptom_id in observed:  # 遍历观测症状
            freq = disease["phenotypes"].get(symptom_id, 0.0)  # 该病中该表型的频率
            background = GLOBAL_RATE.get(symptom_id, 0.05)  # 该症状的全局背景率
            likelihood = (1.0 - LIKELIHOOD_ALPHA) * freq + LIKELIHOOD_ALPHA * background  # 平滑后的似然
            if symptom_id in disease["phenotypes"]:  # 是该病表型
                matched.append(symptom_id)  # 记录命中
            logp += TEMPERATURE * math.log(max(1e-6, likelihood))  # 温度缩放后累加
        key_phenotypes = [sid for sid, freq in disease["phenotypes"].items() if freq >= 0.55]  # 关键表型（高频）
        missing_key = [sid for sid in key_phenotypes if sid not in observed]  # 缺失的关键表型
        ratio = (len(missing_key) / float(len(key_phenotypes))) if key_phenotypes else 0.0  # 缺失比例
        penalty = max(0.15, 1.0 - 0.45 * ratio)  # 缺失惩罚（不低于 0.15）
        logp += TEMPERATURE * math.log(penalty)  # 惩罚项
        details.append({"id": disease["id"], "logp": logp, "matched": matched,  # 记录
                        "missing_key": missing_key, "coverage": round(len(matched) / float(max(1, len(observed))), 3)})
    best = max(item["logp"] for item in details) if details else 0.0  # 最大对数分
    total = sum(math.exp(item["logp"] - best) for item in details) or 1.0  # 归一化因子
    for item in details:  # 回填后验
        item["posterior"] = round(math.exp(item["logp"] - best) / total, 4)  # 概率
    details.sort(key=lambda it: -it["posterior"])  # 按后验降序
    return details  # 返回


def _symptom_payload(symptom_id):  # 症状展示结构
    """返回带双语的症状信息。"""
    meta = SYMPTOM_MAP.get(symptom_id, {"id": symptom_id, "en": symptom_id, "zh": symptom_id, "cat": "other"})  # 容错
    return {"id": meta["id"], "en": meta["en"], "zh": meta["zh"], "cat": meta.get("cat", "other")}  # 返回


def analyze(selected, free_text="", age=None, sex=None):  # 主分析流程
    """执行贝叶斯鉴别、余弦相似、知识图谱与规则推理，返回完整报告。"""
    observed = []  # 观测症状（保序去重）
    for symptom_id in list(selected) + match_free_text(free_text):  # 显式选择 + 文本匹配
        if symptom_id in SYMPTOM_MAP and symptom_id not in observed:  # 合法且未重复
            observed.append(symptom_id)  # 加入
    if not observed:  # 没有任何症状
        return None  # 交给路由报错
    ranked = bayesian_rank(observed)  # 贝叶斯排序
    similarities = _cosine_similarity(set(observed))  # 余弦相似
    top = []  # Top5 结果
    for item in ranked[:5]:  # 取前五
        disease = DISEASE_MAP[item["id"]]  # 疾病记录
        top.append({  # 组装
            "id": disease["id"], "en": disease["en"], "zh": disease["zh"],  # 名称
            "posterior": item["posterior"], "prior": round(PRIORS[disease["id"]], 5),  # 后验与先验
            "cosine": similarities.get(disease["id"], 0.0),  # 余弦相似
            "coverage": item["coverage"],  # 证据覆盖度
            "matched": [_symptom_payload(sid) for sid in item["matched"]],  # 命中的表型
            "missing_key": [dict(_symptom_payload(sid), freq=disease["phenotypes"][sid])
                            for sid in item["missing_key"]],  # 缺失的关键表型
            "tests": disease["tests"],  # 建议检查
            "specialty_en": disease["specialty_en"], "specialty_zh": disease["specialty_zh"],  # 就诊方向
            "gene": disease["gene"], "onset_en": disease["onset_en"], "onset_zh": disease["onset_zh"],  # 基因与起病
            "inheritance_en": disease["inheritance_en"], "inheritance_zh": disease["inheritance_zh"],  # 遗传方式
            "note_en": disease["note_en"], "note_zh": disease["note_zh"],  # 补充说明
            "prevalence": disease["prevalence"], "prev_en": disease["prev_en"], "prev_zh": disease["prev_zh"],  # 患病率
        })  # 结束
    rules = _match_rules(set(observed), age)  # 规则推理
    tests = []  # 汇总检查
    seen = set()  # 去重集合
    for item in top[:3]:  # 前三名疾病的检查
        for test in item["tests"]:  # 遍历
            if test["en"] not in seen:  # 未出现
                seen.add(test["en"])  # 记录
                tests.append(dict(test, from_en=item["en"], from_zh=item["zh"]))  # 附带来源疾病
    # 知识图谱：取第一名疾病的关系路径，以及“症状 → 疾病”的邻居数
    primary = "disease:" + top[0]["id"]  # 主假设节点
    graph = {"nodes": [], "edges": [], "paths": []}  # 子图结构
    neighbor_count = {}  # 与首位假设共享表型的疾病
    primary_phenotypes = set(DISEASE_MAP[top[0]["id"]]["phenotypes"])  # 首位疾病的表型集合
    for other in DISEASES:  # 遍历其他疾病
        if other["id"] == top[0]["id"]:  # 跳过自己
            continue  # 继续
        overlap = primary_phenotypes & set(other["phenotypes"])  # 表型交集
        if overlap:  # 有共享
            neighbor_count[other["id"]] = len(overlap)  # 记录交集大小
    for edge in GRAPH.neighbors(primary, "out"):  # 主假设的出边
        graph["edges"].append({"s": edge["s"], "p": edge["p"], "o": edge["o"], "w": edge["w"]})  # 边
        if edge["o"] not in [n["id"] for n in graph["nodes"]]:  # 节点未加入
            node = GRAPH.nodes.get(edge["o"], {})  # 取节点
            graph["nodes"].append({"id": node.get("id"), "label": node.get("label"),  # 双语标签
                                   "label_zh": node.get("props", {}).get("label_zh") or node.get("label"),
                                   "type": node.get("type")})  # 类型
    for symptom_id in observed[:3]:  # 从前三个症状出发找路径
        path = GRAPH.bfs_path("symptom:" + symptom_id, primary, max_depth=3)  # BFS
        graph["paths"].append({"from": symptom_id, "nodes": path.get("nodes", []),  # 记录路径
                               "edges": path.get("edges", [])})  # 边序列
    return {  # 返回报告
        "observed": [_symptom_payload(sid) for sid in observed],  # 观测症状
        "symptom_count": len(observed),  # 数量
        "top": top,  # Top5
        "rules": rules,  # 规则命中
        "tests": tests[:10],  # 检查建议
        "graph": graph,  # 知识图谱子图
        "related": [{"id": key, "en": DISEASE_MAP[key]["en"], "zh": DISEASE_MAP[key]["zh"],  # 共享表型的疾病
                     "shared": value} for key, value in sorted(neighbor_count.items(), key=lambda kv: -kv[1])[:5]],
        "uncertainty_en": _uncertainty(top, observed),  # 不确定性说明
        "uncertainty_zh": _uncertainty_zh(top, observed),  # 中文说明
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 免责声明
        "method": {"prior": "prevalence", "likelihood": "phenotype frequency",  # 方法说明
                   "posterior": "normalised Bayes", "penalty": "missing key phenotypes",
                   "cosine": "binary symptoms vs phenotype frequencies"},  # 结束
    }  # 结束


def _uncertainty(top, observed):  # 英文不确定性说明
    """根据最高后验与证据覆盖度生成一句诚实的不确定性说明。"""
    best = top[0]  # 第一名
    if best["posterior"] >= 0.6 and best["coverage"] >= 0.5:  # 证据较集中
        return "The leading hypothesis absorbs %.1f%% of the posterior mass, but %d missing key phenotype(s) still leave room for alternatives." % (
            best["posterior"] * 100, len(best["missing_key"]))
    if best["posterior"] >= 0.35:  # 中等
        return "No hypothesis dominates (top %.1f%%): the selected symptoms are compatible with several rare diseases and more findings are needed." % (
                best["posterior"] * 100)
    return "The posterior is spread across many diseases; %d symptom(s) is not enough for a meaningful ranking. Add examination, imaging or laboratory findings." % len(
        observed)


def _uncertainty_zh(top, observed):  # 中文不确定性说明
    """与英文一一对应。"""
    best = top[0]  # 第一名
    if best["posterior"] >= 0.6 and best["coverage"] >= 0.5:  # 证据集中
        return "首位假设占后验概率的 %.1f%%，但仍有 %d 个关键表型缺失，不能排除其他可能。" % (
            best["posterior"] * 100, len(best["missing_key"]))
    if best["posterior"] >= 0.35:  # 中等
        return "没有明显占优的假设（首位仅 %.1f%%）：所选症状与多种罕见病都相容，需要更多检查结果。" % (
                best["posterior"] * 100)
    return "后验概率分散在多种疾病上；仅 %d 个症状不足以形成有意义的排序，请补充查体、影像或实验室结果。" % len(observed)


def _store():  # 取数据仓库
    """从 Flask app 扩展中取出共享 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """优先 Authorization: Bearer，其次 Cookie；未登录返回 None。"""
    header = request.headers.get("Authorization", "")  # 读请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 两种来源
    return _store().get_session_user(token) if token else None  # 查询会话


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------

@bp.get("/engine/symptoms")  # 症状词表
def symptoms():  # 视图函数
    """返回按类别分组的症状标签，供前端选择器使用。"""
    groups = []  # 分组结果
    for category in SYMPTOM_CATEGORIES:  # 遍历类别
        items = [{"id": s["id"], "en": s["en"], "zh": s["zh"]} for s in SYMPTOMS if s["cat"] == category["id"]]  # 该类症状
        if items:  # 非空才加入
            groups.append({"id": category["id"], "en": category["en"], "zh": category["zh"], "items": items})  # 加入
    return jsonify({"ok": True, "data": {"groups": groups, "total": len(SYMPTOMS)}})  # 返回


@bp.get("/engine/diseases")  # 疾病列表
def diseases():  # 视图函数
    """返回 18 种罕见病的摘要（名称、患病率、表型数、专科）。"""
    items = []  # 结果
    for disease in DISEASES:  # 遍历
        items.append({"id": disease["id"], "en": disease["en"], "zh": disease["zh"],  # 名称
                      "prevalence": disease["prevalence"], "prev_en": disease["prev_en"],  # 患病率
                      "prev_zh": disease["prev_zh"], "gene": disease["gene"],  # 基因
                      "phenotype_count": len(disease["phenotypes"]),  # 表型数量
                      "specialty_en": disease["specialty_en"], "specialty_zh": disease["specialty_zh"],  # 专科
                      "onset_en": disease["onset_en"], "onset_zh": disease["onset_zh"]})  # 起病
    items.sort(key=lambda it: -it["prevalence"])  # 按患病率降序
    return jsonify({"ok": True, "data": {"diseases": items, "total": len(items),  # 返回
                                         "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH}})  # 免责


@bp.get("/engine/diseases/<disease_id>")  # 疾病详情
def disease_detail(disease_id):  # 视图函数
    """返回单个疾病的全部表型、检查、图谱邻居与共享表型的疾病。"""
    disease = DISEASE_MAP.get(disease_id)  # 查找
    if disease is None:  # 不存在
        return jsonify({"ok": False, "error": "disease not found"}), 404  # 404
    phenotypes = []  # 表型列表
    for symptom_id, freq in sorted(disease["phenotypes"].items(), key=lambda kv: -kv[1]):  # 按频率排序
        payload = _symptom_payload(symptom_id)  # 症状信息
        payload["freq"] = freq  # 附加频率
        phenotypes.append(payload)  # 加入
    node = "disease:" + disease_id  # 图节点
    edges = GRAPH.neighbors(node, "out")  # 出边
    neighbors = []  # 邻居
    for edge in edges:  # 遍历
        target = GRAPH.nodes.get(edge["o"], {})  # 目标节点
        neighbors.append({"id": target.get("id"), "label": target.get("label"),  # 标签
                          "label_zh": target.get("props", {}).get("label_zh") or target.get("label"),  # 中文
                          "type": target.get("type"), "relation": edge["p"], "weight": edge["w"]})  # 关系与权重
    shared = []  # 共享表型的疾病
    for other in DISEASES:  # 遍历其他疾病
        if other["id"] == disease_id:  # 跳过自己
            continue  # 继续
        overlap = set(disease["phenotypes"]) & set(other["phenotypes"])  # 交集
        if overlap:  # 有交集
            shared.append({"id": other["id"], "en": other["en"], "zh": other["zh"],  # 名称
                           "overlap": len(overlap)})  # 交集大小
    shared.sort(key=lambda it: -it["overlap"])  # 排序
    return jsonify({"ok": True, "data": {  # 返回
        "id": disease["id"], "en": disease["en"], "zh": disease["zh"],  # 名称
        "prevalence": disease["prevalence"], "prev_en": disease["prev_en"], "prev_zh": disease["prev_zh"],  # 患病率
        "onset_en": disease["onset_en"], "onset_zh": disease["onset_zh"],  # 起病
        "inheritance_en": disease["inheritance_en"], "inheritance_zh": disease["inheritance_zh"],  # 遗传
        "gene": disease["gene"], "specialty_en": disease["specialty_en"], "specialty_zh": disease["specialty_zh"],
        # 基因与专科
        "tests": disease["tests"], "phenotypes": phenotypes, "neighbors": neighbors,  # 检查与图谱
        "shared": shared[:6], "note_en": disease["note_en"], "note_zh": disease["note_zh"],  # 说明
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 免责
    }})  # 结束


@bp.post("/engine/analyze")  # 鉴别诊断分析
def analyze_route():  # 视图函数
    """接收症状标签与自由文本，返回 Top5 后验概率与解释。"""
    data = request.get_json(silent=True) or {}  # 解析
    selected = data.get("symptoms") or []  # 症状 id 列表
    if not isinstance(selected, list):  # 类型校验
        selected = []  # 容错
    selected = [str(s)[:40] for s in selected[:20]]  # 限制数量与长度
    free_text = str(data.get("free_text") or "")[:600]  # 自由文本
    try:  # 年龄
        age = int(data.get("age")) if data.get("age") not in (None, "") else None  # 转整数
    except (TypeError, ValueError):  # 非法
        age = None  # 未知
    age = None if age is None else max(0, min(age, 110))  # 夹取
    sex = str(data.get("sex") or "")[:12]  # 性别（仅记录）
    result = analyze(selected, free_text, age, sex)  # 执行分析
    if result is None:  # 没有有效症状
        return jsonify({"ok": False, "error": "select at least one symptom or describe one"}), 400  # 400
    user = _current_user()  # 当前用户
    if user:  # 登录用户落库
        top = result["top"][0] if result["top"] else {}  # 首位假设
        _store().add_record(user["id"], "rare_analysis", {  # 保存
            "symptoms": [item["id"] for item in result["observed"]],  # 只保存症状 id（便于后续重新映射）
            "free_text": free_text,  # 自由文本
            "age": age, "sex": sex,  # 人口学
            "top_id": top.get("id"), "top_en": top.get("en"), "top_zh": top.get("zh"),  # 首位
            "posterior": top.get("posterior"),  # 后验
            "rule_ids": [rule["id"] for rule in result["rules"]],  # 命中规则
        })  # 结束
        _store().log(user["username"], "rare_analyze", {"top": top.get("id"), "count": result["symptom_count"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/history")  # 分析历史
def history():  # 视图函数
    """返回当前用户最近的鉴别分析记录与首位疾病分布。"""
    user = _current_user()  # 当前用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    records = _store().list_records(user_id=user["id"], kind="rare_analysis", limit=60)  # 查询
    items = []  # 结果
    counts = {}  # 计数
    for rec in records:  # 遍历
        payload = rec.get("payload") or {}  # 数据
        items.append({"id": rec["id"], "at": rec.get("created_at"),  # 基础
                      "top_id": payload.get("top_id"), "top_en": payload.get("top_en"),  # 首位
                      "top_zh": payload.get("top_zh"), "posterior": payload.get("posterior"),  # 后验
                      "symptom_count": len(payload.get("symptoms") or []),  # 症状数
                      "symptoms": [_symptom_payload(s) for s in (payload.get("symptoms") or [])][:6],  # 症状
                      "rule_ids": payload.get("rule_ids") or []})  # 规则
        key = payload.get("top_id") or "unknown"  # 计数键
        counts[key] = counts.get(key, 0) + 1  # 累加
    distribution = [{"id": key, "en": DISEASE_MAP.get(key, {}).get("en", key),  # 分布
                     "zh": DISEASE_MAP.get(key, {}).get("zh", key), "count": value}  # 计数
                    for key, value in sorted(counts.items(), key=lambda kv: -kv[1])]  # 降序
    return jsonify({"ok": True, "data": {"history": items, "distribution": distribution,  # 返回
                                         "total": len(items)}})  # 总数


@bp.get("/engine/knowledge")  # 知识图谱概览
def knowledge():  # 视图函数
    """返回图谱规模与统计，证明知识图谱真实存在并可查询。"""
    types = {}  # 节点类型计数
    for node in GRAPH.nodes.values():  # 遍历节点
        types[node["type"]] = types.get(node["type"], 0) + 1  # 累加
    relations = {}  # 关系计数
    for edge in GRAPH.edges:  # 遍历边
        relations[edge["p"]] = relations.get(edge["p"], 0) + 1  # 累加
    return jsonify({"ok": True, "data": {"nodes": len(GRAPH.nodes), "edges": len(GRAPH.edges),  # 规模
                                         "node_types": types, "relations": relations,  # 分类
                                         "symptoms": len(SYMPTOMS), "diseases": len(DISEASES)}})  # 词表
