# -*- coding: utf-8 -*-
"""domain/engine.py —— 项目 20《农村电商直播脚本生成器》的业务大脑。

项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 模板 NLG（自然语言生成）：把“产品 + 产地 + 卖点 + 价格 + 受众 + 风格”六要素
   填进六段直播话术骨架（开场钩子 / 痛点 / 卖点证明 / 限时优惠 / 答疑 / 催单 CTA），
   每段产出 3 条可直接念出口的句式，这是最经典的“基于模板的语言生成”方法；
2. 情感分析：对直播评论逐条打分（词典法 + 否定词 + 程度副词 + 电商领域词表扩展），
   输出情绪极性、命中词与置信度，前端用进度条和色块展示；
3. ε-贪婪多臂老虎机（ε-greedy bandit）：四种话术策略（情感共鸣 / 稀缺促销 / 权威背书 /
   互动提问）作为 4 条“手臂”，每采纳一次建议就获得一个 0~1 的收益（观众反馈模拟），
   算法在“探索”和“利用”之间权衡，逐步偏向当前表现最好的策略；
4. 关键词提取：从卖点与受众描述中抽取高频词，作为话术关键词提示主播临场发挥。

设计原则：
- 全部离线，不调用任何大模型 / 联网接口，所有语料与数据内置；
- 脚本生成是“确定性”的：同样的输入永远得到同样的输出，便于课堂复现；
- 直播模拟器用固定种子推进，评论流可复现，收益噪声也可复现（方便讲清 bandit 的收敛）；
- 所有结果同时返回 *_en 与 *_zh 字段，前端按当前语言切换。
"""

# 标准库：随机数用于“确定性”地模拟评论流与收益噪声（固定种子，不用全局随机）。
import random  # 固定种子的 Random 实例保证可复现
# 标准库：正则用于价格校验、问句识别等轻量文本判断。
import re  # 正则表达式
# 标准库：时间用于历史记录展示。
from datetime import datetime  # 生成可读时间字符串
# Flask：蓝图、请求对象、JSON 响应、当前应用（取共享 Store）。
from flask import Blueprint, request, jsonify, current_app  # 蓝图与请求上下文

# 复用公共算法库：情感分析（词典法）、分词、关键词提取。
from core.ai_logic import sentiment_analyze, tokenize, extract_keywords  # 三个 NLP 函数

# 蓝图对象：create_app 会把它挂到 /api 前缀下，因此实际路径是 /api/engine/...
bp = Blueprint("livestream_engine", __name__)  # 业务蓝图

# ---------------------------------------------------------------------------
# 一、内置农产品库（离线演示数据；12 条覆盖水果 / 主食 / 茶叶 / 滋补 / 调味）
# 每条都包含中英双语字段，前端选择后自动填充表单，避免用户手工敲一堆字段。
# ---------------------------------------------------------------------------

PRODUCTS = [  # 农产品预设列表
    {  # 1. 赣南脐橙
        "id": "orange",  # 唯一 id（同时作为批次号的一部分）
        "name_en": "Gannan Navel Orange", "name_zh": "赣南脐橙",  # 产品名
        "origin_en": "Ganzhou, Jiangxi", "origin_zh": "江西赣州",  # 产地
        "price": "39.9",  # 价格（字符串，便于展示“39.9 元/5斤”）
        "unit_en": "5 jin box", "unit_zh": "5 斤装",  # 规格
        "selling_points_en": ["picked the same morning", "sugar content above 13 Brix", "thin peel, easy to split"],
        # 英文卖点
        "selling_points_zh": ["果园当天现摘现发", "糖度 13 度以上", "皮薄好剥不脏手"],  # 中文卖点
        "audience_en": "families with kids", "audience_zh": "有孩子的家庭",  # 目标受众
        "style": "warm",  # 推荐直播风格
    },  # 结束
    {  # 2. 五常大米
        "id": "rice",  # id
        "name_en": "Wuchang Rice", "name_zh": "五常大米",  # 产品名
        "origin_en": "Wuchang, Heilongjiang", "origin_zh": "黑龙江五常",  # 产地
        "price": "69",  # 价格
        "unit_en": "5 kg bag", "unit_zh": "5 公斤装",  # 规格
        "selling_points_en": ["Daohuaxiang No.2 variety", "milled this season", "shipped from the cooperative"],  # 英文卖点
        "selling_points_zh": ["稻花香 2 号原种", "当季新米现磨", "合作社产地直发"],  # 中文卖点
        "audience_en": "home cooks", "audience_zh": "家庭主厨",  # 受众
        "style": "expert",  # 推荐风格
    },  # 结束
    {  # 3. 洛川苹果
        "id": "apple",  # id
        "name_en": "Luochuan Apple", "name_zh": "洛川苹果",  # 产品名
        "origin_en": "Luochuan, Shaanxi", "origin_zh": "陕西洛川",  # 产地
        "price": "45",  # 价格
        "unit_en": "10 jin box", "unit_zh": "10 斤装",  # 规格
        "selling_points_en": ["plateau day-night temperature gap", "crisp and juicy", "keeps well for weeks"],  # 英文卖点
        "selling_points_zh": ["高原昼夜温差大", "脆甜多汁不面", "耐放几周不软"],  # 中文卖点
        "audience_en": "students and office workers", "audience_zh": "学生与上班族",  # 受众
        "style": "playful",  # 推荐风格
    },  # 结束
    {  # 4. 云南小粒咖啡
        "id": "coffee",  # id
        "name_en": "Yunnan Arabica Coffee", "name_zh": "云南小粒咖啡",  # 产品名
        "origin_en": "Baoshan, Yunnan", "origin_zh": "云南保山",  # 产地
        "price": "58",  # 价格
        "unit_en": "250 g bag", "unit_zh": "250 克装",  # 规格
        "selling_points_en": ["grown at 1500 m", "natural sun-dried process", "roasted to order"],  # 英文卖点
        "selling_points_zh": ["海拔 1500 米产区", "日晒处理保留果酸", "下单后现烘发货"],  # 中文卖点
        "audience_en": "coffee lovers", "audience_zh": "咖啡爱好者",  # 受众
        "style": "expert",  # 推荐风格
    },  # 结束
    {  # 5. 秦岭土蜂蜜
        "id": "honey",  # id
        "name_en": "Qinling Wild Honey", "name_zh": "秦岭土蜂蜜",  # 产品名
        "origin_en": "Hanzhong, Shaanxi", "origin_zh": "陕西汉中",  # 产地
        "price": "88",  # 价格
        "unit_en": "500 g jar", "unit_zh": "500 克装",  # 规格
        "selling_points_en": ["multi-flower mountain honey", "naturally capped", "cold filtered only"],  # 英文卖点
        "selling_points_zh": ["深山百花蜜源", "自然成熟封盖", "仅低温过滤不加热"],  # 中文卖点
        "audience_en": "health-conscious families", "audience_zh": "养生家庭",  # 受众
        "style": "warm",  # 推荐风格
    },  # 结束
    {  # 6. 恩施玉露茶
        "id": "tea",  # id
        "name_en": "Enshi Yulu Green Tea", "name_zh": "恩施玉露茶",  # 产品名
        "origin_en": "Enshi, Hubei", "origin_zh": "湖北恩施",  # 产地
        "price": "128",  # 价格
        "unit_en": "100 g tin", "unit_zh": "100 克罐装",  # 规格
        "selling_points_en": ["picked before Qingming", "steam-fixed like Japanese sencha", "selenium-rich soil"],
        # 英文卖点
        "selling_points_zh": ["明前嫩芽采摘", "蒸汽杀青工艺", "富硒土壤产区"],  # 中文卖点
        "audience_en": "tea drinkers", "audience_zh": "茶友",  # 受众
        "style": "expert",  # 推荐风格
    },  # 结束
    {  # 7. 赣南蜜薯
        "id": "sweetpotato",  # id
        "name_en": "Gannan Sweet Potato", "name_zh": "赣南蜜薯",  # 产品名
        "origin_en": "Ganzhou, Jiangxi", "origin_zh": "江西赣州",  # 产地
        "price": "29.9",  # 价格
        "unit_en": "5 jin box", "unit_zh": "5 斤装",  # 规格
        "selling_points_en": ["sandy soil, low fiber", "syrup after roasting", "no pesticide residue in tests"],  # 英文卖点
        "selling_points_zh": ["沙地种植纤维少", "烤后流蜜不噎人", "农残检测合格"],  # 中文卖点
        "audience_en": "families and students", "audience_zh": "宝妈与学生",  # 受众
        "style": "warm",  # 推荐风格
    },  # 结束
    {  # 8. 会理石榴
        "id": "pomegranate",  # id
        "name_en": "Huili Pomegranate", "name_zh": "会理石榴",  # 产品名
        "origin_en": "Huili, Sichuan", "origin_zh": "四川会理",  # 产地
        "price": "49.9",  # 价格
        "unit_en": "8 jin box", "unit_zh": "8 斤装",  # 规格
        "selling_points_en": ["high plateau sunshine", "soft seeds you can chew", "picked and shipped the same day"],
        # 英文卖点
        "selling_points_zh": ["高原日照充足", "籽软可直接嚼", "当天采摘当天发"],  # 中文卖点
        "audience_en": "families and gift buyers", "audience_zh": "家庭与送礼人群",  # 受众
        "style": "playful",  # 推荐风格
    },  # 结束
    {  # 9. 东北黑木耳
        "id": "fungus",  # id
        "name_en": "Northeast Black Fungus", "name_zh": "东北黑木耳",  # 产品名
        "origin_en": "Yanbian, Jilin", "origin_zh": "吉林延边",  # 产地
        "price": "36",  # 价格
        "unit_en": "250 g bag", "unit_zh": "250 克装",  # 规格
        "selling_points_en": ["grown on hardwood logs", "high rehydration ratio", "never sulphur-fumigated"],  # 英文卖点
        "selling_points_zh": ["椴木栽培非袋料", "泡发率高肉厚", "绝不硫磺熏白"],  # 中文卖点
        "audience_en": "home cooks", "audience_zh": "家庭主厨",  # 受众
        "style": "expert",  # 推荐风格
    },  # 结束
    {  # 10. 海南金钻凤梨
        "id": "pineapple",  # id
        "name_en": "Hainan Golden Pineapple", "name_zh": "海南金钻凤梨",  # 产品名
        "origin_en": "Wanning, Hainan", "origin_zh": "海南万宁",  # 产地
        "price": "35.9",  # 价格
        "unit_en": "2 fruits", "unit_zh": "2 个装",  # 规格
        "selling_points_en": ["no peeling knife needed", "no salt water soak", "tree-ripened"],  # 英文卖点
        "selling_points_zh": ["手撕即食不用削", "免泡盐水不涩口", "树上自然成熟"],  # 中文卖点
        "audience_en": "young office workers", "audience_zh": "年轻白领",  # 受众
        "style": "playful",  # 推荐风格
    },  # 结束
    {  # 11. 宁夏枸杞
        "id": "goji",  # id
        "name_en": "Ningxia Goji Berries", "name_zh": "宁夏枸杞",  # 产品名
        "origin_en": "Zhongning, Ningxia", "origin_zh": "宁夏中宁",  # 产地
        "price": "42",  # 价格
        "unit_en": "500 g bag", "unit_zh": "500 克装",  # 规格
        "selling_points_en": ["first-flush picking", "sun-dried, not baked", "plump and low in grit"],  # 英文卖点
        "selling_points_zh": ["头茬采摘颗粒大", "自然晾晒非烘干", "干爽少沙不粘手"],  # 中文卖点
        "audience_en": "health-conscious families", "audience_zh": "养生人群",  # 受众
        "style": "expert",  # 推荐风格
    },  # 结束
    {  # 12. 云南紫皮大蒜
        "id": "garlic",  # id
        "name_en": "Yunnan Purple Garlic", "name_zh": "云南紫皮大蒜",  # 产品名
        "origin_en": "Dali, Yunnan", "origin_zh": "云南大理",  # 产地
        "price": "25.9",  # 价格
        "unit_en": "5 jin bag", "unit_zh": "5 斤装",  # 规格
        "selling_points_en": ["highland planting", "strong aroma", "stores for months"],  # 英文卖点
        "selling_points_zh": ["高原种植蒜味浓", "瓣大易剥不碎", "耐存放几个月"],  # 中文卖点
        "audience_en": "home cooks", "audience_zh": "家庭主厨",  # 受众
        "style": "warm",  # 推荐风格
    },  # 结束
]  # 预设列表结束

# 直播风格：影响“主推句式”的选择（0/1/2 对应三种句式下标）与每段的风格提示。
STYLES = [  # 风格列表
    {"id": "warm", "en": "Warm & homely", "zh": "亲切家常", "index": 0,  # 亲切型：像给家人推荐
     "note_en": "Speak slowly, use family examples, avoid jargon.",  # 英文要点
     "note_zh": "语速放慢，多用自家人做例子，少讲参数。"},  # 中文要点
    {"id": "expert", "en": "Expert & factual", "zh": "专业理性", "index": 1,  # 专业型：讲数据与工艺
     "note_en": "Lead with numbers, origin and process; keep claims checkable.",  # 英文要点
     "note_zh": "先说数据、产地与工艺，保证每句都能被验证。"},  # 中文要点
    {"id": "playful", "en": "Playful & lively", "zh": "活泼热闹", "index": 2,  # 活泼型：节奏快、互动多
     "note_en": "Fast rhythm, call out viewers, use short punchy sentences.",  # 英文要点
     "note_zh": "节奏加快，多点名互动，句子短促有冲击力。"},  # 中文要点
]  # 风格列表结束

# 风格 id -> 主推句式下标（缺失时回退 0，保证健壮）。
STYLE_INDEX = {s["id"]: s["index"] for s in STYLES}  # 构建映射

# ---------------------------------------------------------------------------
# 二、模板 NLG：六段话术骨架，每段 3 条句式（中英成对）
# 占位符说明：{product} 产品名、{origin} 产地、{price} 价格、{audience} 受众、
# {sp1}/{sp2} 第一/第二卖点、{unit} 规格、{batch} 批次号。
# 之所以把模板写死在代码里，是为了“零联网、零训练”也能稳定产出可用话术；
# 这正是模板 NLG 的典型形态：骨架固定，槽位随输入变化。
# ---------------------------------------------------------------------------

SEGMENT_ORDER = ["hook", "pain", "proof", "offer", "faq", "cta"]  # 六段固定顺序（对应直播节奏）

SEGMENTS = {  # 段落元信息：标题、目的、主持人提示
    "hook": {  # 开场钩子
        "title_en": "Opening hook", "title_zh": "开场钩子",  # 段落名
        "purpose_en": "Stop the scroll in the first 5 seconds.", "purpose_zh": "5 秒内让人停下手指。",  # 目的
        "tip_en": "Say the product and the origin in one breath.", "tip_zh": "一口气把产品和产地报清楚。",  # 提示
    },  # 结束
    "pain": {  # 痛点共鸣
        "title_en": "Pain point", "title_zh": "痛点共鸣",  # 段落名
        "purpose_en": "Name the bad experience the audience already had.", "purpose_zh": "说出观众已经踩过的坑。",  # 目的
        "tip_en": "Describe the problem, not the product.", "tip_zh": "这一段只讲问题，不讲产品。",  # 提示
    },  # 结束
    "proof": {  # 卖点证明
        "title_en": "Proof of quality", "title_zh": "卖点证明",  # 段落名
        "purpose_en": "Turn a claim into something verifiable.", "purpose_zh": "把“好”变成可以验证的证据。",  # 目的
        "tip_en": "Show it, do not describe it.", "tip_zh": "能展示就别形容。",  # 提示
    },  # 结束
    "offer": {  # 限时优惠
        "title_en": "Limited offer", "title_zh": "限时优惠",  # 段落名
        "purpose_en": "Give one concrete reason to act now.", "purpose_zh": "给出一个现在就下单的具体理由。",  # 目的
        "tip_en": "One price, one deadline, no second offer.", "tip_zh": "一个价、一个截止点，别叠太多优惠。",  # 提示
    },  # 结束
    "faq": {  # 答疑
        "title_en": "Answering questions", "title_zh": "答疑",  # 段落名
        "purpose_en": "Remove the last objection with logistics facts.",
        "purpose_zh": "用物流与售后事实拆掉最后的顾虑。",  # 目的
        "tip_en": "Read the real comment first, then answer.", "tip_zh": "先念出真实评论，再回答。",  # 提示
    },  # 结束
    "cta": {  # 催单 CTA
        "title_en": "Call to action", "title_zh": "催单 CTA",  # 段落名
        "purpose_en": "Tell them exactly which button to press.", "purpose_zh": "明确告诉观众点哪个按钮。",  # 目的
        "tip_en": "Repeat the action twice, then stop talking.", "tip_zh": "动作重复两遍，然后闭嘴。",  # 提示
    },  # 结束
}  # 段落元信息结束

PATTERNS = {  # 每段 3 条句式（中英成对）
    "hook": [  # 开场钩子的三种写法
        {"en": "Hi everyone, today's {product} from {origin} just arrived - I am holding the box in my hand right now.",
         # 亲切型
         "zh": "大家好，今天{origin}刚到的{product}就在我手里，箱子刚拆封。"},  # 中文
        {"en": "Before you scroll past: {product} from {origin}, {sp1}, and this batch was picked this morning.",  # 专业型
         "zh": "先别划走：{origin}的{product}，{sp1}，这批就是今早采的。"},  # 中文
        {
            "en": "Three seconds - guess what is in this box. {product} from {origin}, and it smells like it was just picked.",
            # 活泼型
            "zh": "给你三秒，猜箱子里是什么——{origin}的{product}，还带着刚采下来的味道。"},  # 中文
    ],  # 结束
    "pain": [  # 痛点段的三种写法
        {"en": "If you have ever bought {product} that looked perfect and tasted like nothing, you know this feeling.",
         # 亲和
         "zh": "如果你买过看着漂亮、吃着却没味道的{product}，你一定懂这种失落。"},  # 中文
        {"en": "{audience} keep telling me the same two problems: not fresh, or not worth the price.",  # 理性
         "zh": "{audience}最常跟我说的两个问题是：不够新鲜，或者不值这个价。"},  # 中文
        {"en": "The real cost of cheap {product} is buying twice and throwing half of it away.",  # 活泼
         "zh": "便宜的{product}真正的成本是——买两次，扔一半。"},  # 中文
    ],  # 结束
    "proof": [  # 卖点证明的三种写法
        {"en": "{sp1} is not a slogan - look at the skin, feel the weight, smell it.",  # 亲和
         "zh": "{sp1}不是口号——看表皮、掂重量、闻味道，镜头拉近给你看。"},  # 中文
        {"en": "Batch {batch}: {sp1}, {sp2}. You can check the batch number on the box when it arrives.",  # 理性
         "zh": "批次 {batch}：{sp1}，{sp2}。收到箱子后批号可以对得上。"},  # 中文
        {"en": "I will not ask you to believe me. {sp2} - open the box on camera when it arrives.",  # 活泼
         "zh": "我不要求你现在就信。{sp2}——收到货开箱拍给我看。"},  # 中文
    ],  # 结束
    "offer": [  # 限时优惠的三种写法
        {"en": "For the next ten minutes the {unit} is {price} yuan, and the second box takes another 20% off.",  # 亲和
         "zh": "接下来十分钟，{unit}{price}元，第二箱再打八折。"},  # 中文
        {"en": "The price stays at {price} yuan until the 50 coupons run out - that is the whole discount.",  # 理性
         "zh": "价格就定在{price}元，直到 50 张券发完，优惠只有这一档。"},  # 中文
        {"en": "Today only: {price} yuan for the {unit}, shipping included, and the counter is already running.",  # 活泼
         "zh": "只限今天：{unit}{price}元还包邮，倒计时已经开始了。"},  # 中文
    ],  # 结束
    "faq": [  # 答疑段的三种写法
        {"en": "Someone asked about delivery: we ship within 24 hours, cold chain where needed, 2-3 days door to door.",
         # 亲和
         "zh": "有人问发货：24 小时内发出，需要冷链的走冷链，2 到 3 天送到家。"},  # 中文
        {"en": "On quality: if anything arrives damaged, send one photo and we reship, no argument.",  # 理性
         "zh": "关于品质：到货有坏果，拍一张照片就补发，不跟你争。"},  # 中文
        {"en": "For {audience}, start with the trial box; if you like it, come back for the family pack.",  # 活泼
         "zh": "对{audience}，我建议先拿试吃装，喜欢再回来拿家庭装。"},  # 中文
    ],  # 结束
    "cta": [  # 催单的三种写法
        {"en": "Tap the yellow cart, choose the {unit}, and it leaves the warehouse tonight.",  # 亲和
         "zh": "点小黄车，选{unit}，今晚就出仓。"},  # 中文
        {"en": "If you are still hesitating, take the trial box - the risk stays on our side.",  # 理性
         "zh": "还在犹豫就先拿试吃装，风险留在我们这边。"},  # 中文
        {"en": "Last 10 boxes of batch {batch} - when the counter hits zero, this price is gone.",  # 活泼
         "zh": "批次 {batch} 只剩最后 10 箱，数字归零这个价就没了。"},  # 中文
    ],  # 结束
}  # 句式库结束

# 直播语速：中文约 4.2 字/秒，英文约 2.6 词/秒，用于估算每句话要念多久。
ZH_CHARS_PER_SEC = 4.2  # 中文语速常量
EN_WORDS_PER_SEC = 2.6  # 英文语速常量


def _batch_code(product_id, seed_text):  # 生成“批次号”（演示数据，可复现）
    """返回形如 ORANGE-0921-17 的批次号；由产品 id 与输入文本的哈希决定，不联网。"""
    digest = abs(hash(product_id + "|" + seed_text)) % 97 + 3  # 3~99 之间的确定性数字
    return "%s-0921-%02d" % (str(product_id).upper()[:8], digest)  # 拼成批次号


def _estimate_seconds(text_zh, text_en):  # 估算一句话的朗读时长
    """按中文 4.2 字/秒、英文 2.6 词/秒估算，取两者较大值并保留 1 位小数。"""
    zh_sec = len(text_zh or "") / ZH_CHARS_PER_SEC  # 中文时长
    en_sec = len((text_en or "").split()) / EN_WORDS_PER_SEC  # 英文时长（按空格数词）
    return round(max(zh_sec, en_sec), 1)  # 取较大值并四舍五入


def normalize_product(raw):  # 把前端表单整理成内部结构
    """校验并补齐产品字段；返回 (product, error_message)。"""
    raw = raw or {}  # 容错：允许空字典
    name_en = (raw.get("name_en") or "").strip()  # 英文产品名
    name_zh = (raw.get("name_zh") or "").strip()  # 中文产品名
    if not name_en and not name_zh:  # 至少要有一种语言的名字
        return None, "product name is required"  # 返回校验错误
    if len(name_en) > 80 or len(name_zh) > 80:  # 名称过长会撑爆界面
        return None, "product name is too long"  # 返回校验错误
    points_en = [str(p).strip() for p in (raw.get("selling_points_en") or []) if str(p).strip()]  # 过滤空卖点
    points_zh = [str(p).strip() for p in (raw.get("selling_points_zh") or []) if str(p).strip()]  # 过滤空卖点
    if not points_en and not points_zh:  # 没有卖点就无法写“证明”段
        return None, "at least one selling point is required"  # 返回校验错误
    price = str(raw.get("price") or "").strip()  # 价格原样取出
    if not re.match(r"^\d{1,6}(\.\d{1,2})?$", price or ""):  # 价格必须是 0~6 位整数（可带两位小数）
        return None, "price must be a number such as 39.9"  # 返回校验错误
    style = raw.get("style") or "warm"  # 风格默认“亲切家常”
    if style not in STYLE_INDEX:  # 非法风格回退默认
        style = "warm"  # 回退
    product = {  # 组装内部结构（两种语言各自独立，避免混排）
        "name_en": name_en or name_zh,  # 英文名缺失时用中文兜底
        "name_zh": name_zh or name_en,  # 中文名缺失时用英文兜底
        "origin_en": (raw.get("origin_en") or "China").strip()[:60],  # 产地（英文）
        "origin_zh": (raw.get("origin_zh") or "中国").strip()[:60],  # 产地（中文）
        "price": price,  # 价格
        "unit_en": (raw.get("unit_en") or "one box").strip()[:40],  # 规格（英文）
        "unit_zh": (raw.get("unit_zh") or "一箱").strip()[:40],  # 规格（中文）
        "selling_points_en": points_en[:5],  # 最多 5 条英文卖点
        "selling_points_zh": points_zh[:5],  # 最多 5 条中文卖点
        "audience_en": (raw.get("audience_en") or "first-time buyers").strip()[:60],  # 受众（英文）
        "audience_zh": (raw.get("audience_zh") or "第一次购买的人").strip()[:60],  # 受众（中文）
        "style": style,  # 风格
        "id": (raw.get("id") or name_en or name_zh).strip()[:24],  # 产品 id（用于批次号）
    }  # 组装结束
    # 双语卖点互相补齐：若用户只填了中文，英文卖点就用中文内容，保证模板不出现空槽位。
    while len(product["selling_points_en"]) < 2:  # 英文卖点不足两条
        product["selling_points_en"].append(
            product["selling_points_zh"][len(product["selling_points_en"])] if len(product["selling_points_zh"]) > len(
                product["selling_points_en"]) else "carefully selected")  # 用中文卖点或默认值补齐
    while len(product["selling_points_zh"]) < 2:  # 中文卖点不足两条
        product["selling_points_zh"].append(product["selling_points_en"][len(product["selling_points_zh"])])  # 用英文卖点补齐
    return product, None  # 校验通过


def build_script(product):  # 模板 NLG 主函数
    """根据产品信息生成六段脚本；返回 (script, None) 或 (None, 错误)。"""
    info = STYLES[[s["id"] for s in STYLES].index(product["style"])]  # 取出风格元信息
    main_index = STYLE_INDEX[product["style"]]  # 主推句式下标
    batch = _batch_code(product["id"], product["name_en"] + product["price"])  # 生成批次号（确定性）
    ctx_en = {  # 英文槽位表
        "product": product["name_en"], "origin": product["origin_en"],  # 产品与产地
        "price": product["price"], "audience": product["audience_en"],  # 价格与受众
        "sp1": product["selling_points_en"][0],  # 第一卖点
        "sp2": product["selling_points_en"][1],  # 第二卖点
        "unit": product["unit_en"], "batch": batch,  # 规格与批次
    }  # 结束
    ctx_zh = {  # 中文槽位表
        "product": product["name_zh"], "origin": product["origin_zh"],  # 产品与产地
        "price": product["price"], "audience": product["audience_zh"],  # 价格与受众
        "sp1": product["selling_points_zh"][0],  # 第一卖点
        "sp2": product["selling_points_zh"][1],  # 第二卖点
        "unit": product["unit_zh"], "batch": batch,  # 规格与批次
    }  # 结束
    segments = []  # 结果容器
    total = 0.0  # 总时长累加器
    for order, seg_id in enumerate(SEGMENT_ORDER):  # 按固定顺序遍历六段
        meta = SEGMENTS[seg_id]  # 段落元信息
        lines = []  # 当前段落的三句话
        for idx, pattern in enumerate(PATTERNS[seg_id]):  # 每条句式模板
            text_en = pattern["en"].format(**ctx_en)  # 英文槽位填充
            text_zh = pattern["zh"].format(**ctx_zh)  # 中文槽位填充
            seconds = _estimate_seconds(text_zh, text_en)  # 估算朗读秒数
            total += seconds  # 累加到总时长
            lines.append({  # 组装一句话
                "id": "%s-%d" % (seg_id, idx + 1),  # 唯一行 id，便于前端编辑
                "text_en": text_en,  # 英文话术
                "text_zh": text_zh,  # 中文话术
                "seconds": seconds,  # 预计朗读时长
                "tags": ["main"] if idx == main_index else [],  # 标记是否主推句式
            })  # 结束
        segments.append({  # 组装一段
            "order": order + 1,  # 段落序号
            "id": seg_id,  # 段落 id
            "title_en": meta["title_en"], "title_zh": meta["title_zh"],  # 段落标题
            "purpose_en": meta["purpose_en"], "purpose_zh": meta["purpose_zh"],  # 段落目的
            "tip_en": meta["tip_en"], "tip_zh": meta["tip_zh"],  # 主持提示
            "note_en": info["note_en"], "note_zh": info["note_zh"],  # 风格提示
            "main_index": main_index,  # 主推句式下标
            "lines": lines,  # 三句话
            "seconds": round(sum(line["seconds"] for line in lines), 1),  # 本段总时长
        })  # 结束
    # 关键词提取：把产品名、卖点、受众拼成一段文本，交给公共 NLP 库抽词。
    kw_en = extract_keywords(" ".join([product["name_en"]] + product["selling_points_en"] + [product["audience_en"]]),
                             top_n=8)  # 英文关键词
    kw_zh = extract_keywords(" ".join([product["name_zh"]] + product["selling_points_zh"] + [product["audience_zh"]]),
                             top_n=8)  # 中文关键词
    script = {  # 完整脚本
        "product": product,  # 回显产品
        "style": product["style"],  # 风格 id
        "style_en": info["en"], "style_zh": info["zh"],  # 风格名称
        "segments": segments,  # 六段内容
        "total_seconds": round(total, 1),  # 全篇预计时长
        "total_words": sum(len(l["text_en"].split()) for s in segments for l in s["lines"]),  # 英文总词数
        "keywords_en": [w for w, _ in kw_en],  # 英文关键词列表
        "keywords_zh": [w for w, _ in kw_zh],  # 中文关键词列表
        "batch": batch,  # 批次号
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
        "note_en": "Template NLG: fixed six-segment skeleton, slots filled from your product form. Batch numbers are demo data.",
        # 英文说明
        "note_zh": "模板 NLG：六段骨架固定，槽位由产品表单填充；批次号为演示数据。",  # 中文说明
    }  # 结束
    return script, None  # 返回脚本


# ---------------------------------------------------------------------------
# 三、情感分析（电商领域词表扩展 + 否定/程度处理）
# 公共库的词典偏通用（good/bad/开心/焦虑），直播评论里高频出现“贵/脆/回购/催熟”
# 这类领域词，因此在其基础上叠加一层电商词表，并做长度归一化，避免长句得分虚高。
# ---------------------------------------------------------------------------

ECOM_POSITIVE = [  # 电商正向词表（中文）
    "脆", "甜", "新鲜", "回购", "划算", "好吃", "喜欢", "靠谱", "实在", "下单",  # 常见好评词
    "拍下", "满意", "赞", "值", "香", "嫩", "多汁", "正宗", "放心", "推荐",  # 更多好评词
    "便宜", "不错", "给力", "好评", "秒", "抢到", "划算", "包邮", "好吃", "新鲜",  # 重复项在去重时会被合并
]  # 结束
ECOM_NEGATIVE = [  # 电商负向词表（中文）
    "贵", "太贵", "差", "坏", "烂", "慢", "假", "催熟", "刷单", "难吃", "失望",  # 常见差评词
    "退货", "坑", "不值", "担心", "酸", "涩", "缺斤", "烂果", "破", "没味", "发霉",  # 更多差评词
]  # 结束
ECOM_POSITIVE_EN = [  # 电商正向词表（英文）
    "fresh", "crisp", "sweet", "repurchase", "worth", "tasty", "reliable", "order",  # 常见好评词
    "love", "great", "perfect", "juicy", "genuine", "cheap", "good", "recommend",  # 更多好评词
]  # 结束
ECOM_NEGATIVE_EN = [  # 电商负向词表（英文）
    "expensive", "cheaper", "bad", "rotten", "slow", "fake", "doubt", "disappointed",  # 常见差评词
    "refund", "rip-off", "worried", "stale", "sour", "broken", "overpriced",  # 更多差评词
]  # 结束

# 情绪类别（比“正/负/中”更细，用于选择话术策略）：praise 好评、price 价格异议、
# question 咨询、doubt 质疑、neutral 围观。
EMOTIONS = {  # 情绪元信息
    "praise": {"en": "Praise", "zh": "好评"},  # 夸产品
    "price": {"en": "Price objection", "zh": "价格异议"},  # 嫌贵
    "question": {"en": "Question", "zh": "咨询提问"},  # 问物流/规格
    "doubt": {"en": "Doubt", "zh": "质疑"},  # 不信
    "neutral": {"en": "Browsing", "zh": "围观"},  # 只看不买
}  # 结束

PRICE_HINTS = ["贵", "便宜", "价格", "多少钱", "折扣", "优惠", "包邮", "几块", "块钱", "price", "expensive", "cheaper",
               "cost", "discount"]  # 价格相关词
DOUBT_HINTS = ["真的", "假的", "假的吧", "催熟", "刷", "不信", "骗", "评价", "上次", "烂", "fake", "really", "doubt",
               "scam", "last time"]  # 质疑相关词
QUESTION_HINTS = ["怎么", "多久", "能不能", "可以", "吗", "?", "？", "几天", "适合", "保质", "how", "when", "can",
                  "does", "ship"]  # 问句相关词


def analyze_comment(text_zh, text_en):  # 逐条评论情感分析
    """返回 {score,label,label_en,label_zh,hits,emotion,confidence}；双语文本同时参与打分。"""
    text_zh = text_zh or ""  # 容错
    text_en = text_en or ""  # 容错
    combined = text_zh + " " + text_en  # 合并文本（词典扫描用）
    base = sentiment_analyze(combined)  # 公共库：词典 + 否定 + 程度副词
    hits = []  # 命中词明细（前端展示证据）
    pos = 0  # 正向命中数
    neg = 0  # 负向命中数
    low = combined.lower()  # 小写文本，英文匹配不区分大小写
    for word in ECOM_POSITIVE:  # 扫描中文正向词
        if word and word in text_zh:  # 命中
            pos += 1  # 计数
            hits.append({"word": word, "polarity": 1, "source": "ecom_zh"})  # 记录来源
    for word in ECOM_NEGATIVE:  # 扫描中文负向词
        if word and word in text_zh:  # 命中
            neg += 1  # 计数
            hits.append({"word": word, "polarity": -1, "source": "ecom_zh"})  # 记录
    for word in ECOM_POSITIVE_EN:  # 扫描英文正向词
        if word in low:  # 命中
            pos += 1  # 计数
            hits.append({"word": word, "polarity": 1, "source": "ecom_en"})  # 记录
    for word in ECOM_NEGATIVE_EN:  # 扫描英文负向词
        if word in low:  # 命中
            neg += 1  # 计数
            hits.append({"word": word, "polarity": -1, "source": "ecom_en"})  # 记录
    # 领域词典得分：命中差 / 命中总数 → [-1,1]，用于和公共库得分加权融合。
    domain = (pos - neg) / float(max(1, pos + neg)) if (pos + neg) else 0.0  # 归一化领域得分
    score = 0.55 * float(base["score"]) + 0.45 * domain if (pos + neg) else float(base["score"])  # 融合得分
    score = max(-1.0, min(1.0, score))  # 截断到 [-1,1]
    label = "positive" if score > 0.12 else ("negative" if score < -0.12 else "neutral")  # 三分类阈值
    label_map = {"positive": ("Positive", "正面"), "negative": ("Negative", "负面"),
                 "neutral": ("Neutral", "中性")}  # 双语标签
    # 情绪细分类：先用规则识别价格/质疑/提问，再回落到情感极性，保证每句话都有类别。
    emotion = "neutral"  # 默认围观
    if any(w in combined for w in PRICE_HINTS):  # 提到价格
        emotion = "price"  # 价格异议
    elif any(w in combined for w in DOUBT_HINTS):  # 提到真假/上次体验
        emotion = "doubt"  # 质疑
    elif any(w in combined for w in QUESTION_HINTS):  # 疑问语气
        emotion = "question"  # 咨询
    elif label == "positive":  # 正向且无其它信号
        emotion = "praise"  # 好评
    elif label == "negative":  # 负向且无其它信号
        emotion = "doubt"  # 视为质疑
    confidence = round(min(1.0, 0.35 + 0.12 * (pos + neg) + abs(score)), 3)  # 置信度：命中越多越自信
    return {  # 返回分析结果
        "score": round(score, 4),  # 情感分
        "label": label,  # 英文极性
        "label_en": label_map[label][0], "label_zh": label_map[label][1],  # 双语极性
        "hits": hits[:10],  # 命中词（最多 10 条）
        "base_score": round(float(base["score"]), 4),  # 公共库原始分（便于对比）
        "emotion": emotion,  # 情绪类别
        "emotion_en": EMOTIONS[emotion]["en"], "emotion_zh": EMOTIONS[emotion]["zh"],  # 情绪双语名
        "confidence": confidence,  # 置信度
    }  # 结束


# ---------------------------------------------------------------------------
# 四、评论流模拟（“内置评论 + 按情绪生成”）
# 每种情绪准备 4 条中英成对的语料，按固定种子的顺序轮流抽出，保证可复现。
# ---------------------------------------------------------------------------

COMMENT_BANK = {  # 情绪 -> 评论语料
    "praise": [  # 好评
        {"zh": "看着就想买，{product}看起来真新鲜", "en": "Looks so fresh, I want to buy {product} right now"},  # 1
        {"zh": "已经回购第三次了，家里人都抢着吃", "en": "Third repurchase already, my family fights over it"},  # 2
        {"zh": "主播讲得实在，不像别人光吹", "en": "The host is honest, not just bragging like others"},  # 3
        {"zh": "上次买的很甜，这次再囤两箱", "en": "Last order was really sweet, stocking two more boxes"},  # 4
    ],  # 结束
    "price": [  # 价格异议
        {"zh": "有点贵啊，别家更便宜", "en": "A bit expensive, other shops are cheaper"},  # 1
        {"zh": "能再便宜点吗，买三箱有优惠吗", "en": "Any cheaper? Is there a discount for three boxes?"},  # 2
        {"zh": "这个价格不如超市打折的时候买", "en": "At this price I would rather wait for a supermarket sale"},  # 3
        {"zh": "{price} 元一箱太贵了吧", "en": "{price} yuan a box feels overpriced"},  # 4
    ],  # 结束
    "question": [  # 咨询
        {"zh": "怎么发货？几天能到", "en": "How do you ship, and how many days to arrive?"},  # 1
        {"zh": "保质期多久，放冰箱吗", "en": "How long does it keep, does it need a fridge?"},  # 2
        {"zh": "适合老人吃吗，会不会太甜", "en": "Is it suitable for elderly people, too sweet?"},  # 3
        {"zh": "一箱几个，坏果包赔吗", "en": "How many per box, and do you cover damaged fruit?"},  # 4
    ],  # 结束
    "doubt": [  # 质疑
        {"zh": "真的假的，会不会是催熟的", "en": "Is this real, or ripened with chemicals?"},  # 1
        {"zh": "上次买的没这么好吃，有点担心", "en": "Last time it was not this good, a bit worried"},  # 2
        {"zh": "评价是刷的吧，看着都一样", "en": "The reviews look fake, all identical"},  # 3
        {"zh": "这么便宜，是不是缺斤少两", "en": "So cheap, are the boxes short of weight?"},  # 4
    ],  # 结束
    "neutral": [  # 围观
        {"zh": "路过看看，先关注一下", "en": "Just passing by, following for now"},  # 1
        {"zh": "第一次进直播间，看看再说", "en": "First time in this room, just watching"},  # 2
        {"zh": "人气挺高的，先听一会儿", "en": "Pretty busy room, I will listen for a while"},  # 3
        {"zh": "刷到就进来了，先看看再说", "en": "Just scrolled in, looking around for now"},  # 4
    ],  # 结束
}  # 语料结束

# 情绪推进脚本：模拟一场直播里观众情绪的典型演化（价格异议与质疑占多数，符合真实直播间）。
EMOTION_SCRIPT = ["price", "question", "price", "doubt", "price", "neutral", "price", "doubt", "question", "price",
                  # 前 10 步
                  "praise", "price", "doubt", "question", "price", "neutral", "praise", "price", "doubt",
                  "praise"]  # 后 10 步（循环使用）


def generate_comment(product, step, seed_text, emotion=None):  # 生成第 step 条评论
    """返回评论字典（含情感分析）；emotion 为空时按内置情绪脚本推进。"""
    step = max(0, int(step))  # 步骤号不能为负
    rnd = random.Random("%s|%s|%d" % (seed_text, product["id"], step))  # 固定种子：同参数必得同一条评论
    emo = emotion if emotion in COMMENT_BANK else EMOTION_SCRIPT[step % len(EMOTION_SCRIPT)]  # 决定情绪
    bank = COMMENT_BANK[emo]  # 该情绪的语料
    item = bank[rnd.randrange(len(bank))]  # 固定种子挑一条
    text_zh = item["zh"].format(product=product["name_zh"], price=product["price"])  # 中文槽位填充
    text_en = item["en"].format(product=product["name_en"], price=product["price"])  # 英文槽位填充
    analysis = analyze_comment(text_zh, text_en)  # 逐条情感分析
    # 情绪以“语料设定”为准（模拟器的真值），同时保留分析器判断，便于对比算法准确率。
    return {  # 返回评论
        "id": "c-%d-%s" % (step, emo),  # 评论 id
        "step": step,  # 步骤号
        "text_en": text_en, "text_zh": text_zh,  # 评论正文
        "emotion": emo,  # 真值情绪（模拟器设定）
        "emotion_en": EMOTIONS[emo]["en"], "emotion_zh": EMOTIONS[emo]["zh"],  # 情绪双语名
        "sentiment": analysis,  # 情感分析结果
        "match": analysis["emotion"] == emo,  # 分析器是否判断正确
    }  # 结束


# ---------------------------------------------------------------------------
# 五、ε-贪婪多臂老虎机（4 条策略手臂）
# 每次“采纳建议”= 拉一次手臂，收益 reward ∈ [0,1] 由“策略 × 情绪”的适配矩阵
# 加上可复现噪声得到。算法按 ε 概率随机探索，否则选择当前平均收益最高的手臂。
# ---------------------------------------------------------------------------

ARMS = [  # 四臂定义
    {"id": "resonance", "en": "Emotional resonance", "zh": "情感共鸣",  # 先共情再讲产品
     "desc_en": "Acknowledge the viewer's feeling, then connect it to the product.",  # 英文说明
     "desc_zh": "先接住观众的情绪，再把话题引回产品。"},  # 中文说明
    {"id": "scarcity", "en": "Scarcity promotion", "zh": "稀缺促销",  # 用限时限量制造紧迫感
     "desc_en": "Deadline plus limited stock; best against price objections.",  # 英文说明
     "desc_zh": "用倒计时与限量制造紧迫感，对价格异议最有效。"},  # 中文说明
    {"id": "authority", "en": "Authority proof", "zh": "权威背书",  # 用批次、检测、产地背书
     "desc_en": "Batch numbers, test reports, origin facts; best against doubt.",  # 英文说明
     "desc_zh": "批号、检测报告、产地事实，专门对付质疑。"},  # 中文说明
    {"id": "question", "en": "Interactive question", "zh": "互动提问",  # 反问观众，提升参与
     "desc_en": "Ask the room a question so the audience answers in the comments.",  # 英文说明
     "desc_zh": "抛一个问题让观众在评论区回答，拉高互动。"},  # 中文说明
]  # 手臂结束

ARM_IDS = [a["id"] for a in ARMS]  # 手臂 id 列表
ARM_INFO = {a["id"]: a for a in ARMS}  # id -> 元信息

# 适配矩阵（算法环境真值）：行是策略，列是情绪，值是该组合的基础收益。
FIT = {  # 策略 × 情绪 -> 基础收益
    "resonance": {"praise": 0.88, "price": 0.55, "question": 0.52, "doubt": 0.60, "neutral": 0.72},  # 共情：好评最买账
    "scarcity": {"praise": 0.62, "price": 0.88, "question": 0.48, "doubt": 0.55, "neutral": 0.70},  # 稀缺：治价格异议
    "authority": {"praise": 0.60, "price": 0.50, "question": 0.76, "doubt": 0.90, "neutral": 0.58},  # 背书：治质疑
    "question": {"praise": 0.72, "price": 0.42, "question": 0.86, "doubt": 0.46, "neutral": 0.82},  # 提问：拉互动
}  # 矩阵结束

EPSILON = 0.2  # 探索率 ε（20% 随机，80% 利用）
MAX_TRACE = 80  # 学习曲线最多保留 80 个点


def empty_state():  # 新建一个空的 bandit 状态
    """返回初始状态：所有手臂拉取次数为 0。"""
    return {  # 状态结构
        "rounds": 0,  # 总拉取次数
        "arms": {aid: {"pulls": 0, "reward": 0.0, "last": 0.0} for aid in ARM_IDS},  # 每条手臂的统计
        "trace": [],  # 学习曲线（每次拉取的收益）
    }  # 结束


def arm_means(state):  # 计算每条手臂的平均收益
    """返回 {arm_id: mean}；未拉取过的手臂返回 0（乐观初始化之外的常规做法）。"""
    out = {}  # 结果
    for aid in ARM_IDS:  # 遍历手臂
        st = state["arms"][aid]  # 该手臂统计
        out[aid] = (st["reward"] / st["pulls"]) if st["pulls"] else 0.0  # 平均收益（防除零）
    return out  # 返回


def select_strategy(state, seed_text):  # ε-贪婪选择策略
    """返回 (arm_id, info)；info 说明本次是探索还是利用、期望收益是多少。"""
    means = arm_means(state)  # 当前平均收益
    rnd = random.Random("%s|select|%d" % (seed_text, state["rounds"]))  # 固定种子：同状态下选择可复现
    if rnd.random() < EPSILON:  # 以 ε 概率探索
        aid = ARM_IDS[rnd.randrange(len(ARM_IDS))]  # 随机挑一条手臂（历史上最差才有机会被翻牌）
        return aid, {"mode": "explore", "expected": round(means[aid], 3), "epsilon": EPSILON}  # 返回探索结果
    # 利用：取平均收益最高者；并列时优先拉取次数少的（鼓励把不确定的手臂先摸清）。
    best = max(ARM_IDS, key=lambda a: (means[a], -state["arms"][a]["pulls"]))  # 主键平均收益，次键拉取次数取负
    return best, {"mode": "exploit", "expected": round(means[best], 3), "epsilon": EPSILON}  # 返回利用结果


def reward_for(strategy, emotion, seed_text):  # 计算一次拉取的收益
    """基础收益（适配矩阵）+ 可复现噪声，裁剪到 [0,1]。"""
    base = FIT.get(strategy, {}).get(emotion, 0.5)  # 查适配矩阵
    rnd = random.Random("%s|reward|%s|%s" % (seed_text, strategy, emotion))  # 固定种子噪声
    noise = rnd.uniform(-0.07, 0.07)  # ±0.07 噪声，模拟真实直播的随机性
    return round(max(0.0, min(1.0, base + noise)), 4)  # 裁剪并保留 4 位


def apply_reward(state, strategy, reward):  # 更新一条手臂的统计
    """就地更新状态（pulls / reward / last / trace / rounds）。"""
    if strategy not in state["arms"]:  # 非法策略直接忽略
        strategy = ARM_IDS[0]  # 回退第一条
    st = state["arms"][strategy]  # 取手臂
    st["pulls"] += 1  # 拉取次数加一
    st["reward"] = round(st["reward"] + reward, 4)  # 累计收益
    st["last"] = reward  # 最近一次收益
    state["rounds"] += 1  # 总轮次加一
    state["trace"].append({"round": state["rounds"], "arm": strategy, "reward": reward})  # 写入学习曲线
    if len(state["trace"]) > MAX_TRACE:  # 曲线过长
        state["trace"] = state["trace"][-MAX_TRACE:]  # 只保留最近 80 个点
    return state  # 返回同一对象


def arms_payload(state):  # 把状态整理成前端用的手臂数组
    """返回 [{id,en,zh,desc_en,desc_zh,pulls,mean,total,last,fit}]，按平均收益降序。"""
    means = arm_means(state)  # 平均收益
    rows = []  # 结果
    for arm in ARMS:  # 遍历手臂
        st = state["arms"][arm["id"]]  # 统计
        rows.append({  # 组装一行
            "id": arm["id"], "en": arm["en"], "zh": arm["zh"],  # 基本信息
            "desc_en": arm["desc_en"], "desc_zh": arm["desc_zh"],  # 说明
            "pulls": st["pulls"], "mean": round(means[arm["id"]], 3),  # 次数与均值
            "total": round(st["reward"], 3), "last": st["last"],  # 累计与最近
            "fit": FIT[arm["id"]],  # 适配矩阵（解释用）
        })  # 结束
    rows.sort(key=lambda r: (-r["mean"], -r["pulls"]))  # 表现好的排前面
    return rows  # 返回


# ---------------------------------------------------------------------------
# 六、回复生成（策略 × 情绪 的核心句 + 该策略的开场句）
# 每条建议给出两个候选：主句（core）与“开场 + 核心”的变体，主播可现场挑一条。
# ---------------------------------------------------------------------------

OPENERS = {  # 每种策略的两句开场白
    "resonance": [  # 情感共鸣
        {"en": "I hear you, and honestly you are right to say it.", "zh": "你说的我听到了，而且你说得对。"},  # 1
        {"en": "Thank you for saying it out loud - a lot of people here feel the same.",
         "zh": "谢谢你直接说出来，直播间很多人都是这么想的。"},  # 2
    ],  # 结束
    "scarcity": [  # 稀缺促销
        {"en": "Then let me give you a reason to decide right now.", "zh": "那我给你一个现在就决定的理由。"},  # 1
        {"en": "Before I answer, look at the counter at the bottom.", "zh": "我回答之前，先看下方那个倒计时数字。"},  # 2
    ],  # 结束
    "authority": [  # 权威背书
        {"en": "Let the facts speak instead of me.", "zh": "这次不用我说，让事实说话。"},  # 1
        {"en": "Here is something you can verify yourself.", "zh": "我给你一个自己能核对的证据。"},  # 2
    ],  # 结束
    "question": [  # 互动提问
        {"en": "Quick question for the room.", "zh": "问直播间一个问题。"},  # 1
        {"en": "Let me answer, and then I have one question for you.", "zh": "我先回答，然后我也想问你一个。"},  # 2
    ],  # 结束
}  # 开场白结束

REPLY_CORE = {  # (策略, 情绪) -> 核心回复
    ("resonance", "praise"): {
        "en": "That is exactly why we pick this batch from {origin} - your feedback is the only review that counts.",
        # 好评·共情
        "zh": "这正是我们特意从{origin}挑这批的原因，你的反馈才是唯一算数的评价。"},  # 中文
    ("resonance", "price"): {"en": "Let me show what the money actually buys before you decide.",  # 价格·共情
                             "zh": "你先别急着决定，我算算这笔钱到底买到了什么。"},  # 中文
    ("resonance", "question"): {"en": "Good question, and I will answer it slowly so nobody misses it.",  # 咨询·共情
                                "zh": "问得好，我慢慢说，让大家都听得清。"},  # 中文
    ("resonance", "doubt"): {"en": "Being suspicious is fair. That is why I show the box instead of describing it.",
                             # 质疑·共情
                             "zh": "怀疑是应该的，所以我不描述，我直接把箱子打开给你看。"},  # 中文
    ("resonance", "neutral"): {"en": "You are welcome to just watch - no pressure, I will keep it short.",  # 围观·共情
                               "zh": "你就先看着也行，不着急，我说短一点。"},  # 中文
    ("scarcity", "praise"): {"en": "Since you already like it, take the second box at 20% off before the counter ends.",
                             # 好评·稀缺
                             "zh": "既然你已经喜欢，趁倒计时没结束，第二箱八折带走。"},  # 中文
    ("scarcity", "price"): {"en": "{price} yuan only while the 50 coupons last; after that it is list price.",  # 价格·稀缺
                            "zh": "{price}元只在 50 张券发完之前有效，之后恢复原价。"},  # 中文
    ("scarcity", "question"): {"en": "Order in the next ten minutes and it still ships tonight.",  # 咨询·稀缺
                               "zh": "十分钟内下单，今晚还能发出。"},  # 中文
    ("scarcity", "doubt"): {"en": "Take one trial box at the trial price - if it disappoints, the risk was ours.",
                            # 质疑·稀缺
                            "zh": "先用试吃价拿一箱，不满意算我们的。"},  # 中文
    ("scarcity", "neutral"): {"en": "Only ten boxes left in this batch; the next picking is next week.",  # 围观·稀缺
                              "zh": "这批只剩十箱，下一批得等下周再采。"},  # 中文
    ("authority", "praise"): {"en": "Glad it matched the standard we promised - the batch number proves it.",  # 好评·背书
                              "zh": "很高兴它达到了我们承诺的标准，批号可以对得上。"},  # 中文
    ("authority", "price"): {"en": "Cheaper boxes exist; ours costs more because we sort by size and grade.",  # 价格·背书
                             "zh": "便宜的有，我们贵是因为按大小和等级手工分选。"},  # 中文
    ("authority", "question"): {"en": "This year the measured {sp1} - that is why the taste is stable.",  # 咨询·背书
                                "zh": "今年实测的数据是{sp1}，所以口感才稳定。"},  # 中文
    ("authority", "doubt"): {"en": "Here is the picking record and the test report - check the batch number yourself.",
                             # 质疑·背书
                             "zh": "这是采摘记录和检测报告，批号你自己核。"},  # 中文
    ("authority", "neutral"): {"en": "We have shipped from this origin for eight years, same cooperative every year.",
                               # 围观·背书
                               "zh": "这个产地我们发了八年，合作社一直是同一家。"},  # 中文
    ("question", "praise"): {"en": "Since you have tried it, tell the others: what did it taste like?",  # 好评·提问
                             "zh": "你吃过了，替大家说一句：什么味道？"},  # 中文
    ("question", "price"): {"en": "Before price, tell me: is your priority taste or budget?",  # 价格·提问
                            "zh": "价格先放一放，你说：更看重口感还是预算？"},  # 中文
    ("question", "question"): {"en": "I will answer that, then ask you: how many people are you buying for?",  # 咨询·提问
                               "zh": "我先回答，再问你：你家里几口人吃？"},  # 中文
    ("question", "doubt"): {"en": "What would convince you - a photo of the box, or a smaller trial order?",  # 质疑·提问
                            "zh": "什么能让你放心？拍箱子给你看，还是先来个小份？"},  # 中文
    ("question", "neutral"): {"en": "Type 1 if you want the trial box, 2 for the family pack.",  # 围观·提问
                              "zh": "想要试吃装打 1，要家庭装打 2。"},  # 中文
}  # 核心回复结束


def build_reply(strategy, emotion, product, variant=0):  # 生成一条可用回复
    """返回 {"reply_en","reply_zh","opener_en","opener_zh","core_en","core_zh"}。"""
    ctx_en = {"product": product["name_en"], "origin": product["origin_en"], "price": product["price"],
              "sp1": product["selling_points_en"][0]}  # 英文槽位
    ctx_zh = {"product": product["name_zh"], "origin": product["origin_zh"], "price": product["price"],
              "sp1": product["selling_points_zh"][0]}  # 中文槽位
    core = REPLY_CORE.get((strategy, emotion)) or REPLY_CORE[("resonance", "neutral")]  # 缺组合时回退共情
    openers = OPENERS[strategy]  # 该策略的开场句
    opener = openers[variant % len(openers)]  # 按 variant 轮换开场
    core_en = core["en"].format(**ctx_en)  # 填充英文
    core_zh = core["zh"].format(**ctx_zh)  # 填充中文
    return {  # 返回
        "opener_en": opener["en"], "opener_zh": opener["zh"],  # 开场
        "core_en": core_en, "core_zh": core_zh,  # 核心句
        "reply_en": (opener["en"] + " " + core_en),  # 完整英文回复
        "reply_zh": (opener["zh"] + core_zh),  # 完整中文回复
    }  # 结束


def recommendation(product, comment, state, variant=0):  # 组装一条“建议回复”
    """返回 {strategy, mode, reason, reply, alternatives, expected_reward}。"""
    arm, info = select_strategy(state, product["id"] + comment["id"])  # ε-贪婪选一条策略
    reply = build_reply(arm, comment["emotion"], product, variant)  # 主推回复
    alts = []  # 备选回复
    for other in ARM_IDS:  # 遍历全部策略
        if other == arm:  # 跳过主推
            continue  # 继续
        alt = build_reply(other, comment["emotion"], product, variant)  # 生成备选
        alts.append({  # 组装
            "strategy": other,  # 策略 id
            "strategy_en": ARM_INFO[other]["en"], "strategy_zh": ARM_INFO[other]["zh"],  # 策略名
            "reply_en": alt["reply_en"], "reply_zh": alt["reply_zh"],  # 回复
            "expected": FIT[other][comment["emotion"]],  # 该组合的理论收益（解释用）
        })  # 结束
    alts.sort(key=lambda a: -a["expected"])  # 理论收益高的排前面
    mode_en = "Exploration: trying a different arm to gather information" if info[
                                                                                 "mode"] == "explore" else "Exploitation: using the arm with the best average reward so far"  # 模式英文
    mode_zh = "探索：随机换一条手臂，收集新信息" if info[
                                                      "mode"] == "explore" else "利用：使用目前平均收益最高的手臂"  # 模式中文
    reason_en = "%s. The viewer's comment was classified as '%s' (sentiment %.2f), so this strategy has an expected reward of %.2f." % (
        mode_en, comment["emotion_en"], comment["sentiment"]["score"], info["expected"])  # 推荐理由英文
    reason_zh = "%s。这条评论被判为「%s」（情感分 %.2f），该策略的期望收益约 %.2f。" % (
        mode_zh, comment["emotion_zh"], comment["sentiment"]["score"], info["expected"])  # 推荐理由中文
    return {  # 返回建议
        "strategy": arm,  # 策略 id
        "strategy_en": ARM_INFO[arm]["en"], "strategy_zh": ARM_INFO[arm]["zh"],  # 策略名
        "desc_en": ARM_INFO[arm]["desc_en"], "desc_zh": ARM_INFO[arm]["desc_zh"],  # 策略说明
        "mode": info["mode"], "mode_en": mode_en.split(":")[0], "mode_zh": mode_zh.split("：")[0],  # 探索/利用
        "reason_en": reason_en, "reason_zh": reason_zh,  # 推荐理由
        "reply_en": reply["reply_en"], "reply_zh": reply["reply_zh"],  # 完整回复
        "opener_en": reply["opener_en"], "opener_zh": reply["opener_zh"],  # 开场句（前端高亮）
        "core_en": reply["core_en"], "core_zh": reply["core_zh"],  # 核心句
        "expected_reward": info["expected"],  # 期望收益
        "alternatives": alts[:3],  # 最多 3 条备选
    }  # 结束


# ---------------------------------------------------------------------------
# 七、状态持久化（每个用户一份 bandit 状态，存 kv 表；游客用 guest 分区）
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    """共享 Store 实例由 create_app 注入到 app.extensions。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前登录用户（可为 None）
    """允许游客体验，但历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 读取鉴权头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


def _state_key(user):  # 状态存储键
    """每个用户独立的 bandit 状态。"""
    return "live_bandit:%s" % (user["id"] if user else "guest")  # 返回键名


def _load_state(user):  # 读取状态
    """从 kv 表读取；结构缺失时返回空状态。"""
    raw = _store().get_kv(_state_key(user), None)  # 读取
    state = empty_state()  # 先构造空状态
    if isinstance(raw, dict):  # 结构合法
        state["rounds"] = int(raw.get("rounds", 0))  # 恢复轮次
        state["trace"] = list(raw.get("trace", []))[-MAX_TRACE:]  # 恢复曲线
        arms = raw.get("arms") or {}  # 恢复手臂
        for aid in ARM_IDS:  # 逐条还原
            item = arms.get(aid) or {}  # 单臂数据
            state["arms"][aid] = {  # 三重兜底
                "pulls": int(item.get("pulls", 0)),  # 拉取次数
                "reward": float(item.get("reward", 0.0)),  # 累计收益
                "last": float(item.get("last", 0.0)),  # 最近收益
            }  # 结束
    return state  # 返回


def _save_state(user, state):  # 保存状态
    """写回 kv 表，返回同一状态对象。"""
    _store().set_kv(_state_key(user), state)  # upsert
    return state  # 返回


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------

@bp.get("/engine/products")  # 内置农产品与风格
def products():  # 视图
    """返回预设产品列表与直播风格，供前端一键填充表单。"""
    return jsonify({"ok": True, "data": {  # 统一响应结构
        "products": PRODUCTS,  # 12 条预设
        "styles": [{"id": s["id"], "en": s["en"], "zh": s["zh"],  # 风格 id 与名称
                    "note_en": s["note_en"], "note_zh": s["note_zh"]}  # 风格要点
                   for s in STYLES],  # 列表推导
    }})  # 结束


@bp.post("/engine/generate")  # 生成脚本
def generate():  # 视图
    """接收产品六要素，返回六段脚本；登录用户自动写入历史。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    product, error = normalize_product(data.get("product") or data)  # 校验产品
    if error:  # 校验失败
        return jsonify({"ok": False, "error": error}), 400  # 返回 400
    script, error = build_script(product)  # 生成脚本
    if error:  # 生成失败（理论上不会）
        return jsonify({"ok": False, "error": error}), 400  # 返回 400
    user = _current_user()  # 当前用户
    if user:  # 登录用户
        _store().add_record(user["id"], "livestream_script", {  # 写历史
            "product_en": script["product"]["name_en"],  # 产品英文名
            "product_zh": script["product"]["name_zh"],  # 产品中文名
            "style": script["style"],  # 风格
            "segments": len(script["segments"]),  # 段落数
            "seconds": script["total_seconds"],  # 总时长
            "keywords_en": script["keywords_en"][:6],  # 关键词（英文）
            "keywords_zh": script["keywords_zh"][:6],  # 关键词（中文）
            "summary_en": "6 segments, %d words, about %.0f seconds of speaking." % (
                script["total_words"], script["total_seconds"]),  # 英文摘要
            "summary_zh": "共 6 段、%d 个英文词，预计口播 %.0f 秒。" % (script["total_words"], script["total_seconds"]),
            # 中文摘要
        })  # 结束
        _store().log(user["username"], "livestream_generate",
                     {"product": script["product"]["name_en"], "style": script["style"]})  # 审计
    summary_en = "Generated a %d-segment script for %s (%s style), about %.0f seconds of speaking." % (
        len(script["segments"]), script["product"]["name_en"], script["style"], script["total_seconds"])  # 英文摘要
    summary_zh = "已为「%s」生成 6 段脚本（%s风格），预计口播 %.0f 秒。" % (
        script["product"]["name_zh"], script["style_zh"], script["total_seconds"])  # 中文摘要
    return jsonify({"ok": True, "data": {"script": script, "summary_en": summary_en, "summary_zh": summary_zh}})  # 返回


@bp.post("/engine/live/comment")  # 直播模拟：下一条评论
def live_comment():  # 视图
    """按步骤生成一条评论，并给出建议回复（含 ε-贪婪选择结果）。"""
    data = request.get_json(silent=True) or {}  # 解析
    product, error = normalize_product(data.get("product") or {})  # 校验产品（模拟器需要产品信息写话术）
    if error:  # 缺产品
        return jsonify({"ok": False, "error": error}), 400  # 返回 400
    step = int(data.get("step") or 0)  # 步骤号
    if step < 0 or step > 500:  # 越界保护
        return jsonify({"ok": False, "error": "step out of range"}), 400  # 返回 400
    session = str(data.get("session") or "demo")[:40]  # 会话标识（决定评论流的种子）
    emotion = data.get("emotion")  # 可指定情绪（前端“按情绪生成”按钮）
    comment = generate_comment(product, step, session, emotion)  # 生成评论 + 情感分析
    user = _current_user()  # 当前用户
    state = _load_state(user)  # bandit 状态
    rec = recommendation(product, comment, state, variant=step)  # 建议回复
    return jsonify({"ok": True, "data": {  # 返回
        "comment": comment,  # 评论
        "recommendation": rec,  # 建议
        "arms": arms_payload(state),  # 手臂快照（前端画柱状图）
        "trace": state["trace"][-30:],  # 最近曲线
        "epsilon": EPSILON, "rounds": state["rounds"],  # 超参与轮次
    }})  # 结束


@bp.post("/engine/live/reply")  # 直播模拟：采纳回复
def live_reply():  # 视图
    """把一次“采纳”当作 bandit 的一次拉取：计算收益并更新手臂。"""
    data = request.get_json(silent=True) or {}  # 解析
    strategy = data.get("strategy") or ""  # 策略 id
    emotion = data.get("emotion") or "neutral"  # 评论情绪
    if strategy not in ARM_IDS:  # 非法策略
        return jsonify({"ok": False, "error": "unknown strategy"}), 400  # 返回 400
    if emotion not in EMOTIONS:  # 非法情绪
        emotion = "neutral"  # 回退中性
    session = str(data.get("session") or "demo")[:40]  # 会话种子
    step = int(data.get("step") or 0)  # 步骤号
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 读取状态
    reward = reward_for(strategy, emotion, "%s|%d" % (session, step))  # 计算收益
    apply_reward(state, strategy, reward)  # 更新手臂
    _save_state(user, state)  # 持久化
    if user:  # 审计
        _store().log(user["username"], "livestream_reply",
                     {"strategy": strategy, "emotion": emotion, "reward": reward})  # 记录
    means = arm_means(state)  # 最新均值
    best = max(ARM_IDS, key=lambda a: means[a])  # 当前最优手臂
    message_en = "Reward %.2f for '%s' on a '%s' comment. Best arm so far: %s (mean %.2f)." % (
        reward, ARM_INFO[strategy]["en"], EMOTIONS[emotion]["en"], ARM_INFO[best]["en"], means[best])  # 英文提示
    message_zh = "策略「%s」在「%s」评论上获得收益 %.2f；目前最优手臂是「%s」（均值 %.2f）。" % (
        ARM_INFO[strategy]["zh"], EMOTIONS[emotion]["zh"], reward, ARM_INFO[best]["zh"], means[best])  # 中文提示
    return jsonify({"ok": True, "data": {  # 返回
        "reward": reward,  # 本次收益
        "strategy": strategy,  # 策略
        "arms": arms_payload(state),  # 手臂统计
        "trace": state["trace"][-30:],  # 曲线
        "rounds": state["rounds"],  # 轮次
        "best": best,  # 当前最优
        "message_en": message_en, "message_zh": message_zh,  # 双语提示
    }})  # 结束


@bp.post("/engine/live/auto")  # 自动演示 N 轮
def live_auto():  # 视图
    """连续跑 N 轮“评论 → ε-贪婪选策略 → 收益”，返回学习曲线（证明算法在学）。"""
    data = request.get_json(silent=True) or {}  # 解析
    rounds = int(data.get("rounds") or 20)  # 轮数
    rounds = max(1, min(rounds, 60))  # 限制 1~60，避免一次跑太久
    session = str(data.get("session") or "auto")[:40]  # 会话种子
    product, error = normalize_product(data.get("product") or {})  # 产品（只有缺省时才报错）
    if error:  # 失败
        return jsonify({"ok": False, "error": error}), 400  # 返回 400
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 读取状态
    steps = []  # 逐步记录
    for i in range(rounds):  # 循环
        step = state["rounds"] + i  # 步骤号（避免与已有曲线冲突）
        comment = generate_comment(product, step, session)  # 生成评论
        arm, info = select_strategy(state, "%s|%d" % (session, step))  # 选策略
        reward = reward_for(arm, comment["emotion"], "%s|auto|%d" % (session, step))  # 收益
        apply_reward(state, arm, reward)  # 更新
        steps.append({  # 记录一步
            "step": i + 1,  # 序号
            "comment_en": comment["text_en"], "comment_zh": comment["text_zh"],  # 评论
            "sentiment": comment["sentiment"]["score"],  # 情感分
            "emotion": comment["emotion"], "emotion_en": comment["emotion_en"], "emotion_zh": comment["emotion_zh"],
            # 情绪
            "strategy": arm, "strategy_en": ARM_INFO[arm]["en"], "strategy_zh": ARM_INFO[arm]["zh"],  # 策略
            "mode": info["mode"],  # 探索 / 利用
            "reward": reward,  # 收益
        })  # 结束
    _save_state(user, state)  # 持久化
    after = arm_means(state)  # 结束时的均值
    best = max(ARM_IDS, key=lambda a: after[a])  # 最优手臂
    baseline = sum(after.values()) / float(len(after))  # 四条手臂的平均水平（基线）
    gain = round(after[best] - baseline, 3)  # 领先幅度：最优比平均水平高多少
    if user:  # 审计
        _store().log(user["username"], "livestream_auto", {"rounds": rounds, "best": best})  # 记录
    return jsonify({"ok": True, "data": {  # 返回
        "steps": steps,  # 每步明细
        "arms": arms_payload(state),  # 手臂统计
        "trace": state["trace"][-MAX_TRACE:],  # 完整曲线
        "best": best,  # 最优手臂
        "best_en": ARM_INFO[best]["en"], "best_zh": ARM_INFO[best]["zh"],  # 最优手臂名称
        "gain": gain,  # 提升幅度
        "message_en": "Ran %d rounds. The bandit now prefers '%s' (mean %.2f)." % (
            rounds, ARM_INFO[best]["en"], after[best]),  # 英文提示
        "message_zh": "已跑 %d 轮。老虎机现在偏向「%s」，平均收益 %.2f。" % (rounds, ARM_INFO[best]["zh"], after[best]),
        # 中文提示
    }})  # 结束


@bp.get("/engine/strategies")  # 策略表现
def strategies():  # 视图
    """返回四条手臂的统计、学习曲线与解释文本。"""
    user = _current_user()  # 当前用户
    state = _load_state(user)  # 状态
    means = arm_means(state)  # 均值
    best = max(ARM_IDS, key=lambda a: means[a]) if state["rounds"] else ARM_IDS[0]  # 最优（未跑过则默认第一条）
    explain_en = ("Epsilon-greedy with epsilon=%.2f: %.0f%% of the time it explores a random strategy, "
                  "otherwise it exploits the strategy with the highest average reward. "
                  "Each adopted reply is one pull, and the reward is the simulated audience reaction for that strategy on that emotion.") % (
                     EPSILON, EPSILON * 100)  # 英文解释
    explain_zh = ("ε-贪婪（ε=%.2f）：%.0f%% 的概率随机探索一条策略，其余时间利用当前平均收益最高的策略。"
                  "每采纳一次建议等于拉一次手臂，收益来自该策略在该情绪下的模拟观众反应。") % (
                     EPSILON, EPSILON * 100)  # 中文解释
    return jsonify({"ok": True, "data": {  # 返回
        "arms": arms_payload(state),  # 手臂
        "epsilon": EPSILON,  # ε
        "rounds": state["rounds"],  # 总轮次
        "trace": state["trace"][-MAX_TRACE:],  # 曲线
        "best": best, "best_en": ARM_INFO[best]["en"], "best_zh": ARM_INFO[best]["zh"],  # 最优
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解释
        "emotions": [{"id": k, **v} for k, v in EMOTIONS.items()],  # 情绪列表（前端图例）
        "fit": FIT,  # 适配矩阵（前端热力图可用）
    }})  # 结束


@bp.post("/engine/strategies/reset")  # 重置 bandit
def reset_strategies():  # 视图
    """把当前用户的手臂统计清空，便于课堂重复演示。"""
    user = _current_user()  # 当前用户
    state = empty_state()  # 空状态
    _save_state(user, state)  # 保存
    if user:  # 审计
        _store().log(user["username"], "livestream_reset")  # 记录
    return jsonify({"ok": True, "data": {"arms": arms_payload(state), "rounds": 0, "trace": []}})  # 返回


@bp.get("/engine/history")  # 脚本历史
def history():  # 视图
    """返回当前用户最近生成的脚本记录。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 返回空列表
    rows = _store().list_records(user_id=user["id"], kind="livestream_script", limit=40)  # 查询
    items = []  # 结果
    for row in rows:  # 逐条
        payload = row.get("payload") or {}  # 业务数据
        items.append({  # 组装
            "id": row["id"],  # 记录 id
            "created_at": row["created_at"],  # 时间
            "product_en": payload.get("product_en"),  # 产品英文名
            "product_zh": payload.get("product_zh"),  # 产品中文名
            "style": payload.get("style"),  # 风格
            "segments": payload.get("segments"),  # 段落数
            "seconds": payload.get("seconds"),  # 时长
            "keywords_en": payload.get("keywords_en", []),  # 关键词英文
            "keywords_zh": payload.get("keywords_zh", []),  # 关键词中文
            "summary_en": payload.get("summary_en", ""),  # 摘要英文
            "summary_zh": payload.get("summary_zh", ""),  # 摘要中文
        })  # 结束
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
