# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 18「农业病虫害识别与防治专家」的业务算法与 HTTP 路由。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 图像特征工程：前端用 canvas 读取叶片像素，提取 20 维颜色 + 纹理特征
   （RGB 均值 / 方差、HSV、颜色比例、超绿指数、边缘密度、拉普拉斯能量、熵、对比度、病斑比例）；
2. 线性 SVM（一对多）：对 5 类叶片各训练一个“该类 vs 其余”的线性 SVM，用决策函数做分类；
3. KNN：在标准化后的 20 维空间里找 7 个最近邻，用距离加权投票给出第二个分类意见；
4. 融合决策：SVM 概率 0.6 + KNN 投票 0.4，给出 Top-3 置信度，避免单模型过度自信；
5. PCA：把 200 个训练样本投影到二维平面，直观展示类别是否可分；
6. 专家知识库：每类病害都有“立即处理 / 7 天计划 / 预防”三段式防治方案，优先生物防治。

设计原则：
- 训练数据由固定随机种子围绕“类别原型”生成，离线、可复现；
- 所有置信度都能被界面画出来（置信条、PCA 散点、最近邻距离）；
- 防治建议区分轻重缓急，并明确“优先生物防治、化学农药仅作兜底”；
- 管理员可以修改知识库，修改结果写入 SQLite 的 kv 表并在重启后保留。
"""

# 标准库：math 用于指数 / 开方；random 用于固定种子的样本抖动。
import math  # 数学函数
import random  # 固定种子随机数
# Flask：蓝图与请求对象。
from flask import Blueprint, request, jsonify, current_app  # Flask 核心对象

# 复用公共算法库：SVM、KNN 需要的距离、PCA、softmax、均值与标准差。
from core.mini_ai import svm_fit, svm_predict, pca_fit, euclidean, softmax, mean, std, dot  # 机器学习算法
# 复用公共分词库：用于把知识库文本切成可检索的关键词（这里用于前端展示时的关键词提取）。
from core.ai_logic import extract_keywords  # 关键词提取

# 蓝图对象：注册到 /api 前缀下，真实路径为 /api/engine/...
bp = Blueprint("crop_doctor_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、20 维特征定义
# ---------------------------------------------------------------------------

# 特征顺序必须与前端 canvas 提取顺序完全一致，否则模型会“看错维度”。
FEATURE_NAMES = [  # 20 个特征的双语名
    {"key": "mean_r", "en": "Mean red", "zh": "红色均值"},  # 0
    {"key": "mean_g", "en": "Mean green", "zh": "绿色均值"},  # 1
    {"key": "mean_b", "en": "Mean blue", "zh": "蓝色均值"},  # 2
    {"key": "std_r", "en": "Red spread", "zh": "红色方差"},  # 3
    {"key": "std_g", "en": "Green spread", "zh": "绿色方差"},  # 4
    {"key": "std_b", "en": "Blue spread", "zh": "蓝色方差"},  # 5
    {"key": "hue", "en": "Mean hue", "zh": "色相均值"},  # 6
    {"key": "sat", "en": "Mean saturation", "zh": "饱和度均值"},  # 7
    {"key": "val", "en": "Mean brightness", "zh": "明度均值"},  # 8
    {"key": "green_ratio", "en": "Green pixel ratio", "zh": "绿色像素比例"},  # 9
    {"key": "yellow_ratio", "en": "Yellow pixel ratio", "zh": "黄色像素比例"},  # 10
    {"key": "brown_ratio", "en": "Brown pixel ratio", "zh": "褐色像素比例"},  # 11
    {"key": "excess_green", "en": "Excess green index", "zh": "超绿指数"},  # 12
    {"key": "edge_density", "en": "Edge density", "zh": "边缘密度"},  # 13
    {"key": "edge_strength", "en": "Edge strength", "zh": "边缘强度"},  # 14
    {"key": "laplacian", "en": "Laplacian energy", "zh": "拉普拉斯能量"},  # 15
    {"key": "entropy", "en": "Gray entropy", "zh": "灰度熵"},  # 16
    {"key": "contrast", "en": "Gray contrast", "zh": "灰度对比度"},  # 17
    {"key": "homogeneity", "en": "Homogeneity", "zh": "均匀度"},  # 18
    {"key": "lesion_ratio", "en": "Lesion ratio", "zh": "病斑比例"},  # 19
]  # 特征表结束

# ---------------------------------------------------------------------------
# 二、5 类叶片的样本原型（20 维）
# ---------------------------------------------------------------------------

# 每个原型都是“该类叶片在 20 维空间里的中心”，训练样本围绕它加小噪声生成。
CLASSES = [  # 类别列表
    {
        "id": "healthy",  # 类别 id
        "en": "Healthy leaf",  # 英文名
        "zh": "健康叶片",  # 中文名
        "color": "#16a34a",  # PCA 散点颜色
        "severity": "none",  # 严重程度
        "prototype": [0.24, 0.55, 0.20, 0.05, 0.07, 0.05, 0.28, 0.58, 0.56, 0.86, 0.03, 0.01, 0.31, 0.10, 0.08, 0.04,
                      0.52, 0.09, 0.90, 0.02],  # 20 维中心
    },
    {
        "id": "rice_blast",  # 稻瘟病
        "en": "Rice blast",  # 英文名
        "zh": "稻瘟病",  # 中文名
        "color": "#64748b",  # 灰绿
        "severity": "high",  # 严重
        "prototype": [0.45, 0.52, 0.36, 0.10, 0.09, 0.08, 0.22, 0.30, 0.54, 0.44, 0.10, 0.16, 0.12, 0.26, 0.15, 0.08,
                      0.70, 0.19, 0.71, 0.27],  # 灰白梭形病斑
    },
    {
        "id": "powdery_mildew",  # 白粉病
        "en": "Powdery mildew",  # 英文名
        "zh": "白粉病",  # 中文名
        "color": "#94a3b8",  # 灰白
        "severity": "moderate",  # 中等
        "prototype": [0.66, 0.68, 0.62, 0.07, 0.07, 0.06, 0.17, 0.10, 0.70, 0.22, 0.04, 0.02, 0.04, 0.18, 0.11, 0.05,
                      0.62, 0.13, 0.80, 0.16],  # 白色粉层
    },
    {
        "id": "leaf_spot",  # 叶斑病
        "en": "Leaf spot",  # 英文名
        "zh": "叶斑病",  # 中文名
        "color": "#a16207",  # 棕黄
        "severity": "high",  # 严重
        "prototype": [0.34, 0.35, 0.19, 0.13, 0.12, 0.09, 0.17, 0.44, 0.41, 0.38, 0.12, 0.44, 0.09, 0.30, 0.17, 0.10,
                      0.74, 0.24, 0.64, 0.38],  # 褐色圆斑
    },
    {
        "id": "rust",  # 锈病
        "en": "Rust",  # 英文名
        "zh": "锈病",  # 中文名
        "color": "#ea580c",  # 橙红
        "severity": "high",  # 严重
        "prototype": [0.56, 0.42, 0.15, 0.12, 0.10, 0.06, 0.11, 0.66, 0.54, 0.22, 0.54, 0.28, 0.02, 0.28, 0.16, 0.09,
                      0.72, 0.22, 0.66, 0.33],  # 橙黄夏孢子堆
    },
]  # 类别列表结束

# 类别 id -> 类别字典。
CLASS_MAP = {c["id"]: c for c in CLASSES}  # 建索引

# ---------------------------------------------------------------------------
# 三、防治知识库（双语，三段式，优先生物防治）
# ---------------------------------------------------------------------------

# 这些内容可以通过管理端修改，修改结果覆盖在 kv 表里。
KNOWLEDGE = {  # 知识库字典：id -> 内容
    "healthy": {  # 健康叶片
        "pathogen_en": "No pathogen detected",  # 病原
        "pathogen_zh": "未检测到病原",
        "symptoms_en": "Uniform green colour, low lesion ratio, high homogeneity.",  # 症状
        "symptoms_zh": "颜色均匀偏绿、病斑比例低、纹理均匀。",
        "cause_en": "Good light, balanced nutrition and timely ventilation.",  # 成因
        "cause_zh": "光照充足、营养均衡、通风及时。",
        "loss_en": "No expected yield loss.",  # 产量损失
        "loss_zh": "预计没有产量损失。",
        "immediate": [  # 立即处理
            {"en": "Keep the current irrigation and fertiliser schedule.", "zh": "保持当前的灌溉与施肥节奏。"},
            {"en": "Photograph the same plant weekly to build a baseline.", "zh": "每周给同一株拍一张照片，建立基线。"},
        ],
        "plan7": [  # 7 天计划
            {"en": "Inspect the underside of ten random leaves for early spots.",
             "zh": "随机检查 10 片叶子的背面，寻找早期病斑。"},
            {"en": "Remove weeds around the field to improve airflow.", "zh": "清理田边杂草，改善通风。"},
        ],
        "prevention": [  # 预防
            {"en": "Rotate crops and use disease-resistant varieties next season.", "zh": "下一季轮作并选用抗病品种。"},
            {"en": "Apply organic compost to keep the soil microbiome diverse.",
             "zh": "施用有机堆肥，维持土壤微生物多样性。"},
        ],
    },
    "rice_blast": {  # 稻瘟病
        "pathogen_en": "Magnaporthe oryzae (fungus)",  # 病原
        "pathogen_zh": "稻瘟病菌（真菌）",
        "symptoms_en": "Spindle-shaped grey-white lesions with brown margins; centres turn grey.",  # 症状
        "symptoms_zh": "梭形灰白病斑，边缘褐色，中央逐渐灰化，严重时连成片。",
        "cause_en": "High humidity, dense planting and excessive nitrogen.",  # 成因
        "cause_zh": "高湿、密植与氮肥过量。",
        "loss_en": "20–50% yield loss if untreated.",  # 损失
        "loss_zh": "不处理可能造成 20–50% 减产。",
        "immediate": [  # 立即处理
            {"en": "Remove and burn heavily infected leaves away from the field.",
             "zh": "摘除并集中销毁重度病叶，远离田块。"},
            {"en": "Stop nitrogen top-dressing for at least 10 days.", "zh": "至少 10 天停止追施氮肥。"},
            {"en": "Spray Bacillus subtilis (biological control) in the evening.",
             "zh": "傍晚喷施枯草芽孢杆菌（生物防治）。"},
        ],
        "plan7": [  # 7 天计划
            {"en": "Drain the field for two days to lower canopy humidity.", "zh": "晒田两天，降低冠层湿度。"},
            {"en": "Re-apply the biocontrol agent after rain, following the label.", "zh": "雨后按说明补施生物制剂。"},
            {"en": "If the lesion area still grows, use a registered fungicide as a last resort.",
             "zh": "若病斑仍在扩大，最后才考虑登记杀菌剂。"},
        ],
        "prevention": [  # 预防
            {"en": "Use blast-resistant varieties and treat seed before sowing.",
             "zh": "选用抗稻瘟品种，播前进行种子处理。"},
            {"en": "Apply balanced fertiliser with silicon to strengthen cell walls.",
             "zh": "平衡施肥并补充硅肥，增强细胞壁。"},
            {"en": "Avoid dense planting so leaves dry quickly after rain.", "zh": "避免密植，让叶片雨后快速干燥。"},
        ],
    },
    "powdery_mildew": {  # 白粉病
        "pathogen_en": "Erysiphe spp. (powdery mildew fungus)",  # 病原
        "pathogen_zh": "白粉菌（真菌）",
        "symptoms_en": "White powdery patches on the upper surface, leaves curl and yellow.",  # 症状
        "symptoms_zh": "叶面出现白色粉状霉层，叶片卷曲发黄。",
        "cause_en": "Warm days, cool nights and poor airflow.",  # 成因
        "cause_zh": "昼暖夜凉、通风不良。",
        "loss_en": "10–30% yield loss, lower fruit quality.",  # 损失
        "loss_zh": "减产 10–30%，果实品质下降。",
        "immediate": [  # 立即处理
            {"en": "Prune the most affected leaves into a sealed bag.", "zh": "剪掉发病最重的叶片并装袋密封。"},
            {"en": "Spray a 0.3% potassium bicarbonate solution (food-safe).",
             "zh": "喷施 0.3% 碳酸氢钾溶液（食品安全级）。"},
            {"en": "Introduce ladybirds or predatory mites where available.", "zh": "条件允许时释放瓢虫或捕食螨。"},
        ],
        "plan7": [  # 7 天计划
            {"en": "Increase spacing and remove side shoots to improve airflow.", "zh": "加大株距、摘除侧枝，改善通风。"},
            {"en": "Repeat the bicarbonate spray every 5 days until patches stop spreading.",
             "zh": "每 5 天补喷一次碳酸氢钾，直到粉斑不再扩展。"},
            {"en": "Use sulfur-based organic products only if the outbreak continues.",
             "zh": "若仍在扩散，才使用硫制剂等有机产品。"},
        ],
        "prevention": [  # 预防
            {"en": "Keep leaves dry by watering at the base in the morning.", "zh": "早晨根部浇水，保持叶面干燥。"},
            {"en": "Choose mildew-resistant varieties and avoid excess nitrogen.",
             "zh": "选用抗白粉品种，避免氮肥过量。"},
            {"en": "Plant aromatic companions to attract natural enemies.", "zh": "间作芳香植物，吸引天敌。"},
        ],
    },
    "leaf_spot": {  # 叶斑病
        "pathogen_en": "Cercospora / Alternaria spp. (fungi)",  # 病原
        "pathogen_zh": "尾孢菌 / 链格孢（真菌）",
        "symptoms_en": "Brown circular spots with yellow halos; centres may drop out.",  # 症状
        "symptoms_zh": "褐色圆形病斑带黄色晕圈，中央可能穿孔。",
        "cause_en": "Splash dispersal after rain, crop residue carrying spores.",  # 成因
        "cause_zh": "雨水飞溅传播，病残体带菌。",
        "loss_en": "15–35% yield loss in wet seasons.",  # 损失
        "loss_zh": "多雨季节减产 15–35%。",
        "immediate": [  # 立即处理
            {"en": "Remove fallen infected leaves and compost them away from the field.",
             "zh": "清除落地的病叶，远离田块堆沤。"},
            {"en": "Apply Trichoderma-based biocontrol to the soil surface.", "zh": "土表施用木霉菌生物制剂。"},
            {"en": "Avoid overhead irrigation for the next week.", "zh": "未来一周避免喷灌。"},
        ],
        "plan7": [  # 7 天计划
            {"en": "Mulch with straw to stop rain splashing spores onto leaves.", "zh": "铺秸秆覆盖，阻断雨水飞溅孢子。"},
            {"en": "Spray copper-based organic protectant on new leaves.", "zh": "在新叶上喷施铜制剂类有机保护剂。"},
            {"en": "Re-check lesion count after 7 days and record it.", "zh": "7 天后复查病斑数量并记录。"},
        ],
        "prevention": [  # 预防
            {"en": "Rotate with non-host crops for at least two seasons.", "zh": "与非寄主作物轮作至少两季。"},
            {"en": "Use certified clean seed and sterilise tools.", "zh": "使用认证种子，工具定期消毒。"},
            {"en": "Keep balanced potassium levels to improve resistance.", "zh": "保持钾肥平衡，提高抗病性。"},
        ],
    },
    "rust": {  # 锈病
        "pathogen_en": "Puccinia spp. (rust fungus)",  # 病原
        "pathogen_zh": "柄锈菌（真菌）",
        "symptoms_en": "Orange-brown pustules on the leaf surface that release powdery spores.",  # 症状
        "symptoms_zh": "叶面出现橙褐色孢子堆，破裂后散出粉末状孢子。",
        "cause_en": "Cool moist mornings followed by warm dry afternoons.",  # 成因
        "cause_zh": "清晨冷湿、午后温暖干燥。",
        "loss_en": "25–60% yield loss in susceptible varieties.",  # 损失
        "loss_zh": "感病品种可能减产 25–60%。",
        "immediate": [  # 立即处理
            {"en": "Remove and bury heavily rusted leaves; do not compost them.", "zh": "摘除并深埋重病叶，不要堆肥。"},
            {"en": "Spray neem oil or Bacillus-based biocontrol at dusk.", "zh": "傍晚喷施苦楝油或芽孢杆菌类生物制剂。"},
            {"en": "Separate the affected rows from healthy ones with a buffer strip.",
             "zh": "用缓冲带把发病行与健康行隔开。"},
        ],
        "plan7": [  # 7 天计划
            {"en": "Repeat the biocontrol spray every 7 days for three rounds.",
             "zh": "每 7 天喷一次生物制剂，连续三轮。"},
            {"en": "Reduce nitrogen and increase potassium to harden tissues.",
             "zh": "减少氮肥、增加钾肥，使组织更坚韧。"},
            {"en": "Record the pustule count to judge whether it is slowing down.",
             "zh": "记录孢子堆数量，判断是否放缓。"},
        ],
        "prevention": [  # 预防
            {"en": "Plant rust-resistant varieties and avoid late sowing.", "zh": "种植抗锈品种，避免过晚播种。"},
            {"en": "Remove volunteer host plants around the field.", "zh": "清除田边自生寄主植物。"},
            {"en": "Scout weekly from the first warm rain of the season.", "zh": "从当季第一场暖雨开始每周巡田。"},
        ],
    },
}  # 知识库结束

# 知识库可编辑字段（管理员只能改这三段，病原与症状保持专家原文）。
EDITABLE_STAGES = ["immediate", "plan7", "prevention"]  # 三段式名称

# ---------------------------------------------------------------------------
# 四、训练数据与模型（固定种子，模块加载时训练一次）
# ---------------------------------------------------------------------------

SAMPLES_PER_CLASS = 40  # 每类 40 个样本

TRAIN_X = []  # 训练特征
TRAIN_Y = []  # 训练标签
for _index, _cls in enumerate(CLASSES):  # 遍历 5 个类别
    _rnd = random.Random(1800 + _index)  # 每个类别固定种子
    for _n in range(SAMPLES_PER_CLASS):  # 生成 40 个样本
        _row = []  # 当前样本
        for _v in _cls["prototype"]:  # 遍历 20 维原型
            _row.append(max(0.0, min(1.0, _v + _rnd.gauss(0.0, 0.035))))  # 加高斯抖动并夹取到 0~1
        TRAIN_X.append(_row)  # 加入训练集
        TRAIN_Y.append(_cls["id"])  # 记录标签

# 每个特征的均值 / 标准差，用于 z-score 标准化（SVM 与 KNN 对尺度敏感）。
FEAT_MEAN = [mean([row[j] for row in TRAIN_X]) for j in range(len(FEATURE_NAMES))]  # 20 个均值
FEAT_STD = [std([row[j] for row in TRAIN_X]) or 1.0 for j in range(len(FEATURE_NAMES))]  # 20 个标准差（防除零）


def standardize(vector):  # z-score 标准化
    """把 20 维原始特征转换成零均值、单位方差的向量。"""
    return [(float(vector[j]) - FEAT_MEAN[j]) / FEAT_STD[j] for j in range(len(FEATURE_NAMES))]  # 逐维标准化


TRAIN_Z = [standardize(row) for row in TRAIN_X]  # 标准化后的训练集

# 一对多线性 SVM：每个类别训练一个二分类器（该类 = +1，其余 = -1）。
SVM_MODELS = {}  # id -> 模型
for _cls in CLASSES:  # 遍历类别
    _y = [1 if label == _cls["id"] else -1 for label in TRAIN_Y]  # 二值标签
    SVM_MODELS[_cls["id"]] = svm_fit(TRAIN_Z, _y, lr=0.05, epochs=90, l2=0.01)  # Pegasos 随机梯度训练

# PCA：把 200×20 的训练集投影到二维，用于前端散点图。
PCA_MODEL = pca_fit(TRAIN_Z, n_components=2)  # 主成分模型
PCA_POINTS = []  # 训练点投影
for _i, _row in enumerate(PCA_MODEL["projected"]):  # 遍历投影结果
    PCA_POINTS.append({  # 组装一个点
        "x": round(_row[0], 4),  # 第一主成分
        "y": round(_row[1], 4),  # 第二主成分
        "id": TRAIN_Y[_i],  # 类别 id
    })  # 结束


# ---------------------------------------------------------------------------
# 五、知识库读取与覆盖
# ---------------------------------------------------------------------------


def _store():  # 取共享数据仓库
    """从 Flask app 扩展中取出 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户（可为 None）
    """游客可以诊断，但历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读取 Authorization 头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _overrides():  # 读取管理员修改
    """返回 kv 表中保存的知识库覆盖内容（id -> {stage: {en:[], zh:[]}}）。"""
    data = _store().get_kv("crop_kb_overrides", {})  # 从 kv 表读取
    return data if isinstance(data, dict) else {}  # 容错为非字典


def knowledge_list(overrides=None):  # 生成合并后的知识库
    """把内置知识与管理员覆盖内容合并，返回 5 个类别的完整知识。"""
    overrides = overrides if isinstance(overrides, dict) else {}  # 允许调用方传入（无 Flask 上下文时也能用）
    items = []  # 结果
    for cls in CLASSES:  # 遍历类别
        base = KNOWLEDGE[cls["id"]]  # 内置知识
        override = overrides.get(cls["id"], {})  # 该类覆盖
        entry = {  # 组装
            "id": cls["id"],  # id
            "en": cls["en"],  # 英文名
            "zh": cls["zh"],  # 中文名
            "color": cls["color"],  # 颜色
            "severity": cls["severity"],  # 严重程度
            "pathogen_en": base["pathogen_en"],  # 病原英文
            "pathogen_zh": base["pathogen_zh"],  # 病原中文
            "symptoms_en": base["symptoms_en"],  # 症状英文
            "symptoms_zh": base["symptoms_zh"],  # 症状中文
            "cause_en": base["cause_en"],  # 成因英文
            "cause_zh": base["cause_zh"],  # 成因中文
            "loss_en": base["loss_en"],  # 损失英文
            "loss_zh": base["loss_zh"],  # 损失中文
            "edited": bool(override),  # 是否被管理员改过
        }  # 结束
        for stage in EDITABLE_STAGES:  # 遍历三段式
            stage_data = override.get(stage) if isinstance(override.get(stage), dict) else {}  # 覆盖内容
            items_en = stage_data.get("en") or [s["en"] for s in base[stage]]  # 英文步骤
            items_zh = stage_data.get("zh") or [s["zh"] for s in base[stage]]  # 中文步骤
            entry[stage] = [
                {"en": items_en[i] if i < len(items_en) else "", "zh": items_zh[i] if i < len(items_zh) else ""}
                for i in range(max(len(items_en), len(items_zh)))]  # 按较长的一侧对齐
        items.append(entry)  # 加入结果
    return items  # 返回


# ---------------------------------------------------------------------------
# 六、诊断核心
# ---------------------------------------------------------------------------


def _clamp_features(raw):  # 校验并夹取特征
    """把请求里的 20 个数字转成 0~1 的浮点数；非法值用 0.5 兜底。"""
    values = []  # 结果
    for i in range(len(FEATURE_NAMES)):  # 固定 20 维
        try:  # 容错转换
            v = float(raw[i]) if isinstance(raw, (list, tuple)) and i < len(raw) else 0.5  # 取值
        except (TypeError, ValueError):  # 非数字
            v = 0.5  # 兜底
        if not math.isfinite(v):  # NaN / inf
            v = 0.5  # 兜底
        values.append(max(0.0, min(1.0, v)))  # 夹取到 0~1
    return values  # 返回


def _knn_distribution(z, k=7):  # KNN 分类
    """返回 (类别概率字典, 邻居列表)。距离越近权重越大。"""
    dists = []  # (距离, 下标)
    for i, row in enumerate(TRAIN_Z):  # 遍历训练样本
        dists.append((euclidean(row, z), i))  # 计算欧氏距离
    dists.sort(key=lambda t: t[0])  # 升序
    neighbors = dists[:max(1, k)]  # 取前 k 个
    votes = {c["id"]: 0.0 for c in CLASSES}  # 初始票数
    for dist, idx in neighbors:  # 加权投票
        weight = 1.0 / (dist + 1e-6)  # 距离越近权重越大
        votes[TRAIN_Y[idx]] += weight  # 累加到对应类别
    total = sum(votes.values()) or 1.0  # 归一化因子
    probs = {key: value / total for key, value in votes.items()}  # 转成概率
    detail = [{"distance": round(d, 4), "id": TRAIN_Y[i]} for d, i in neighbors]  # 邻居明细
    return probs, detail  # 返回


def diagnose(raw_features, overrides=None):  # 诊断一个特征向量
    """返回 Top-3 置信度、SVM / KNN 细节、PCA 坐标、防治方案与解释信号。"""
    features = _clamp_features(raw_features)  # 校验特征
    z = standardize(features)  # 标准化
    svm_scores = {}  # 每个类别的决策函数值
    for cls in CLASSES:  # 遍历类别
        _label, score = svm_predict(SVM_MODELS[cls["id"]], z)  # 线性 SVM 决策函数
        svm_scores[cls["id"]] = float(score)  # 记录
    score_vec = [svm_scores[c["id"]] * 1.0 for c in CLASSES]  # 用原始间隔做 softmax（不再放大，避免置信度过于饱和）
    svm_probs = dict(zip([c["id"] for c in CLASSES], softmax(score_vec)))  # 转为概率
    knn_probs, neighbors = _knn_distribution(z)  # KNN 概率与邻居
    fused = {}  # 融合概率
    for cls in CLASSES:  # 遍历类别
        fused[cls["id"]] = 0.6 * svm_probs[cls["id"]] + 0.4 * knn_probs[cls["id"]]  # 0.6 SVM + 0.4 KNN
    total = sum(fused.values()) or 1.0  # 归一化
    fused = {key: value / total for key, value in fused.items()}  # 归一
    ranked = sorted(CLASSES, key=lambda c: fused[c["id"]], reverse=True)  # 按置信度排序
    top = ranked[0]  # 第一名
    top3 = [{"id": c["id"], "en": c["en"], "zh": c["zh"], "color": c["color"],
             "confidence": round(fused[c["id"]], 4)} for c in ranked[:3]]  # Top-3
    # PCA 投影：先中心化，再与主成分方向做点积。
    centered = [z[j] - PCA_MODEL["mean"][j] for j in range(len(z))]  # 中心化
    query_xy = [dot(centered, PCA_MODEL["components"][t]) for t in range(2)]  # 投影到二维
    knowledge = [item for item in knowledge_list(overrides) if item["id"] == top["id"]][0]  # 取第一名知识
    # 解释信号：标准化后绝对值最大的 5 个特征，说明“模型看到了什么”。
    order = sorted(range(len(z)), key=lambda j: abs(z[j]), reverse=True)[:5]  # 取前 5
    signals = [{"key": FEATURE_NAMES[j]["key"], "en": FEATURE_NAMES[j]["en"], "zh": FEATURE_NAMES[j]["zh"],
                "value": round(features[j], 3), "z": round(z[j], 2)} for j in order]  # 组装
    summary_en = ("Most likely %s with %.1f%% confidence (SVM %.1f%%, KNN %.1f%%). "
                  "Severity: %s." % (top["en"], fused[top["id"]] * 100, svm_probs[top["id"]] * 100,
                                     knn_probs[top["id"]] * 100, top["severity"]))  # 英文摘要
    summary_zh = ("最可能是%s，置信度 %.1f%%（SVM %.1f%%、KNN %.1f%%）。严重程度：%s。"
                  % (top["zh"], fused[top["id"]] * 100, svm_probs[top["id"]] * 100,
                     knn_probs[top["id"]] * 100,
                     {"none": "无", "moderate": "中等", "high": "高"}.get(top["severity"], top["severity"])))  # 中文摘要
    keywords = extract_keywords(knowledge["symptoms_en"] + " " + knowledge["symptoms_zh"], top_n=6)  # 症状关键词
    return {  # 返回完整结果
        "features": features,  # 原始特征
        "top": {"id": top["id"], "en": top["en"], "zh": top["zh"], "color": top["color"],
                "severity": top["severity"], "confidence": round(fused[top["id"]], 4)},  # 第一名
        "top3": top3,  # Top-3
        "svm": {"scores": {k: round(v, 3) for k, v in svm_scores.items()},
                "probs": {k: round(v, 4) for k, v in svm_probs.items()}},  # SVM 细节
        "knn": {"k": 7, "probs": {k: round(v, 4) for k, v in knn_probs.items()}, "neighbors": neighbors},  # KNN 细节
        "pca": {"explained_ratio": [round(r, 4) for r in PCA_MODEL["explained_ratio"]],
                "query": {"x": round(query_xy[0], 4), "y": round(query_xy[1], 4)}},  # PCA 查询点
        "knowledge": knowledge,  # 知识库
        "plan": {"immediate": knowledge["immediate"], "plan7": knowledge["plan7"],
                 "prevention": knowledge["prevention"]},  # 三段式方案
        "signals": signals,  # 解释信号
        "keywords": keywords,  # 症状关键词
        "summary_en": summary_en,  # 英文摘要
        "summary_zh": summary_zh,  # 中文摘要
        "organic_en": "Biological controls and cultural measures come first; chemical fungicides are a last resort and must follow the label.",
        # 英文绿色防治声明
        "organic_zh": "优先采用生物防治与农艺措施；化学杀菌剂仅作最后手段，并严格遵守标签用量。",  # 中文声明
    }


# ---------------------------------------------------------------------------
# 七、路由
# ---------------------------------------------------------------------------


@bp.get("/engine/features")  # 特征说明与类别原型
def features():  # 视图函数
    """返回 20 维特征定义、5 类原型与训练集规模，供前端示例与说明使用。"""
    prototypes = [{"id": c["id"], "en": c["en"], "zh": c["zh"], "color": c["color"],
                   "severity": c["severity"], "vector": c["prototype"]} for c in CLASSES]  # 原型列表
    stats = []  # 每类训练统计
    for cls in CLASSES:  # 遍历类别
        rows = [TRAIN_X[i] for i in range(len(TRAIN_X)) if TRAIN_Y[i] == cls["id"]]  # 该类样本
        stats.append({"id": cls["id"], "count": len(rows),
                      "mean_lesion": round(mean([r[19] for r in rows]), 3)})  # 病斑比例均值
    return jsonify({"ok": True, "data": {"features": FEATURE_NAMES, "prototypes": prototypes,
                                         "stats": stats, "samples_per_class": SAMPLES_PER_CLASS,
                                         "pca_points": PCA_POINTS,
                                         "explained_ratio": [round(r, 4) for r in PCA_MODEL["explained_ratio"]]}})  # 返回


@bp.get("/engine/diseases")  # 病害知识库
def diseases():  # 视图函数
    """返回 5 类病害的双语知识、防治方案与是否被管理员修改过。"""
    return jsonify({"ok": True, "data": {"items": knowledge_list(_overrides()), "classes": CLASSES}})  # 返回


@bp.patch("/engine/diseases/<disease_id>")  # 管理员修改知识库
def update_disease(disease_id):  # 视图函数
    """只允许管理员修改三段式防治方案；内容写入 kv 表并立即生效。"""
    user = _current_user()  # 当前用户
    if user is None:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    if user["role"] != "admin":  # 非管理员
        return jsonify({"ok": False, "error": "administrator privileges required"}), 403  # 403
    if disease_id not in KNOWLEDGE:  # 未知病害
        return jsonify({"ok": False, "error": "unknown disease"}), 404  # 404
    payload = request.get_json(silent=True) or {}  # 解析请求体
    overrides = _overrides()  # 现有覆盖
    entry = overrides.get(disease_id, {})  # 该类覆盖
    for stage in EDITABLE_STAGES:  # 遍历三段
        block = payload.get(stage)  # 请求里的内容
        if not isinstance(block, dict):  # 不是字典则跳过
            continue  # 继续
        cleaned = {}  # 清洗后的内容
        for lang_key in ("en", "zh"):  # 两种语言
            values = block.get(lang_key)  # 文本列表
            if isinstance(values, list):  # 必须是列表
                cleaned[lang_key] = [str(v).strip()[:220] for v in values if str(v).strip()][:8]  # 去空、限长、限条数
        if cleaned:  # 有有效内容
            entry[stage] = cleaned  # 覆盖该段
    if entry:  # 有任何修改
        overrides[disease_id] = entry  # 写回
        _store().set_kv("crop_kb_overrides", overrides)  # 持久化
    _store().log(user["username"], "crop_kb_update", {"disease": disease_id})  # 审计
    return jsonify({"ok": True, "data": {"items": knowledge_list(_overrides())}})  # 返回最新知识库


@bp.post("/engine/diagnose")  # 诊断
def diagnose_view():  # 视图函数
    """POST {features:[20 个 0~1 的数]} -> Top-3 置信度、PCA、防治方案。"""
    payload = request.get_json(silent=True) or {}  # 解析请求体
    raw = payload.get("features")  # 特征数组
    if not isinstance(raw, list) or len(raw) < 20:  # 必须 20 维
        return jsonify({"ok": False, "error": "features must contain 20 numbers"}), 400  # 400
    result = diagnose(raw, _overrides())  # 执行诊断
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "crop_diagnosis", {  # 写业务记录
            "top_id": result["top"]["id"],  # 诊断结论
            "top_en": result["top"]["en"],  # 英文名
            "top_zh": result["top"]["zh"],  # 中文名
            "confidence": result["top"]["confidence"],  # 置信度
            "top3": result["top3"],  # Top-3
            "summary_en": result["summary_en"],  # 摘要
            "summary_zh": result["summary_zh"],  # 中文摘要
            "features": [round(v, 3) for v in result["features"]],  # 特征快照
        })  # 记录结束
        _store().log(user["username"], "crop_diagnose",
                     {"top": result["top"]["id"], "conf": result["top"]["confidence"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/history")  # 诊断历史
def history():  # 视图函数
    """返回当前用户的诊断记录；游客返回空列表。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="crop_diagnosis", limit=30)  # 查询
    items = []  # 结果
    for r in records:  # 遍历
        payload = r.get("payload") or {}  # 业务数据
        items.append({  # 组装
            "id": r["id"],  # 记录 id
            "created_at": r["created_at"],  # 时间
            "top_id": payload.get("top_id"),  # 结论 id
            "top_en": payload.get("top_en", ""),  # 英文名
            "top_zh": payload.get("top_zh", ""),  # 中文名
            "confidence": payload.get("confidence"),  # 置信度
            "top3": payload.get("top3", []),  # Top-3
            "summary_en": payload.get("summary_en", ""),  # 英文摘要
            "summary_zh": payload.get("summary_zh", ""),  # 中文摘要
            "features": payload.get("features", []),  # 特征
        })  # 结束
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回


@bp.get("/engine/history/<int:record_id>")  # 单条历史详情
def history_detail(record_id):  # 视图函数
    """返回某条历史记录的特征并重新诊断，便于“回看当时的判断”。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    records = _store().list_records(user_id=user["id"], kind="crop_diagnosis", limit=200)  # 查询
    found = None  # 目标记录
    for r in records:  # 遍历
        if r["id"] == record_id:  # 命中
            found = r  # 保存
            break  # 结束
    if found is None:  # 不存在
        return jsonify({"ok": False, "error": "record not found"}), 404  # 404
    features = (found.get("payload") or {}).get("features") or []  # 特征
    if len(features) < 20:  # 数据不完整
        return jsonify({"ok": False, "error": "record has no features"}), 400  # 400
    result = diagnose(features, _overrides())  # 重新诊断
    result["record_id"] = record_id  # 附带记录 id
    result["created_at"] = found["created_at"]  # 附带原始时间
    return jsonify({"ok": True, "data": result})  # 返回
