# -*- coding: utf-8 -*-
"""domain/engine.py —— “法律援助与咨询助手”的业务内核。

本项目的 AI 定位（《人工智能导论》期末实践 23）：
1. 朴素贝叶斯分类：把用户口述的案情文本分到“劳动纠纷 / 租房合同 / 消费维权”三个案由之一，
   并给出各类后验概率，作为后续检索与推理的入口；
2. BM25 检索：在内置 28 条法条（劳动合同法、民法典合同编、消费者权益保护法）中召回与案情最相关的条文，
   每条都带法律名称 + 条文号 + 要点，避免“凭空引用”；
3. 规则推理（产生式系统）：用“事实 -> 法条 + 维权步骤 + 风险提示”的产生式规则，
   把自然语言里的关键事实（欠薪、未签合同、押金不退、假货……）翻译成可执行动作；
4. 模板化自然语言生成（NLG）：把案情要素填进《催告函》《投诉书》《仲裁/起诉申请书》三种模板，
   输出中英双语文本，用户可直接下载。

设计原则：
- 全程离线：法条、案例、模板都是内置数据，不调用任何外部法律数据库或大模型；
- 每个结论都能追溯：法条卡显示检索得分，步骤表显示法定时限，风险提示显示触发的事实；
- 明确免责：所有结果都会附带“不构成正式法律意见”的声明。
"""

# 标准库：数学运算（softmax、对数、四舍五入）
import math
# 标准库：正则，用于抽取金额、日期等结构化要素
import re
# Flask：蓝图、请求对象、JSON 响应、当前应用（取 Store）
from flask import Blueprint, request, jsonify, current_app

# 公共算法库：多项式朴素贝叶斯（训练 / 预测）与 softmax（把对数得分转成概率）
from core.mini_ai import naive_bayes_fit, naive_bayes_predict, softmax
# 公共算法库：分词（中英混合）、BM25 检索、关键词抽取
from core.ai_logic import tokenize, bm25_rank, extract_keywords

# 蓝图对象：会被 create_app 挂到 /api 前缀，因此真实路径是 /api/engine/...
bp = Blueprint("legal_aid_engine", __name__)

# ---------------------------------------------------------------------------
# 一、案由定义（三个受支持的法律领域）
# ---------------------------------------------------------------------------

# 案由字典：键是内部 id，值是双语名称与说明
CATEGORIES = {
    # 劳动纠纷：工资、合同、加班、社保、解除
    "labor": {
        "en": "Labour dispute",  # 英文名称
        "zh": "劳动纠纷",  # 中文名称
        "desc_en": "Wages, written contract, overtime pay, social insurance and dismissal.",  # 英文说明
        "desc_zh": "工资、书面合同、加班费、社保与解除劳动关系。",  # 中文说明
    },
    # 租房合同：押金、租金、维修、提前退租
    "rental": {
        "en": "Rental contract",  # 英文名称
        "zh": "房屋租赁合同",  # 中文名称
        "desc_en": "Deposit, rent increase, repairs, early termination and return of the flat.",  # 英文说明
        "desc_zh": "押金、涨租、维修义务、提前退租与交房。",  # 中文说明
    },
    # 消费维权：质量、退货、退款、欺诈
    "consumer": {
        "en": "Consumer rights",  # 英文名称
        "zh": "消费维权",  # 中文名称
        "desc_en": "Defective goods, refunds, seven-day return and triple damages for fraud.",  # 英文说明
        "desc_zh": "商品质量、退货退款、七日无理由退货与欺诈三倍赔偿。",  # 中文说明
    },
}

# 类别顺序固定，保证 softmax 结果与前端柱状图顺序稳定
LABELS = ["labor", "rental", "consumer"]

# ---------------------------------------------------------------------------
# 二、朴素贝叶斯的训练语料（双语关键词句）
# ---------------------------------------------------------------------------
# 说明：真正的案情描述会混杂中英文，因此每条训练样本同时包含中英文关键词，
# 分词函数会把中文切成“单字 + 双字”，所以两种语言都能命中特征。

NB_TRAINING = [
    # —— 劳动纠纷类 ——
    ("公司拖欠工资 未签劳动合同 加班没有加班费 被辞退 没交社保 拖欠薪水 老板不发工资", "labor"),
    ("employer unpaid wages salary not paid no written contract overtime dismissed social insurance", "labor"),
    ("试用期 转正 离职 经济补偿 赔偿金 劳动仲裁 工资条 考勤 打卡 辞退通知", "labor"),
    ("part time full time employment contract labour arbitration compensation dismissal notice payroll", "labor"),
    ("入职一个月没签合同 想离职 公司扣工资 罚款 不给开离职证明 工伤 加班费", "labor"),
    ("work injury medical leave termination without notice severance annual leave", "labor"),
    # —— 租房合同类 ——
    ("租房 押金不退 房东涨租 房租 中介 二房东 转租 退租 提前解约 房屋漏水 维修", "rental"),
    ("landlord deposit not returned rent increase lease apartment repair water leak", "rental"),
    ("租赁合同 一年起租 物业费 水电费 押一付三 房屋损坏 甲醛 交房 收房", "rental"),
    ("tenant landlord lease agreement monthly rent security deposit eviction notice", "rental"),
    ("合租 室友 违约金 合同到期 续租 房东卖房 搬家 门锁坏了", "rental"),
    ("sublet early termination flat inspection handover damages", "rental"),
    # —— 消费维权类 ——
    ("买到假货 商品质量有问题 想退货 商家不退款 网购 七天无理由 虚假宣传 三倍赔偿", "consumer"),
    ("fake product defective goods refund refused online shopping false advertising", "consumer"),
    ("充值卡 预付卡 理发店跑路 健身房 会员费 售后 保修 换货 维修 发票", "consumer"),
    ("consumer complaint compensation counterfeit quality warranty return purchase receipt", "consumer"),
    ("直播带货 主播 承诺 不发货 商品与描述不符 拆封 检测报告", "consumer"),
    ("ecommerce platform order delivery damaged item money back guarantee", "consumer"),
]

# 训练模型：模块加载时训练一次（毫秒级），后续每次分析直接复用
NB_MODEL = naive_bayes_fit(
    [tokenize(doc) for doc, _ in NB_TRAINING],  # 文本 -> 词列表
    [label for _, label in NB_TRAINING],  # 对应类别标签
)

# ---------------------------------------------------------------------------
# 三、内置法条库（≥20 条，覆盖三个案由）
# ---------------------------------------------------------------------------
# 字段说明：
#   id          内部唯一标识（前端用于引用与删除自定义法条）
#   law_en/zh   法律名称
#   article     条文号
#   title_*     条文要点标题（一句话）
#   summary_*   条文要点展开（用于阅读与 BM25 检索）
#   tags        所属案由，用于领域加权
#   keywords    人工补充的关键词，提升检索召回

STATUTES = [
    # ===== 劳动合同法 =====
    {
        "id": "lcl_10", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 10",
        "title_en": "A written contract is mandatory", "title_zh": "应当订立书面劳动合同",
        "summary_en": "A written labour contract must be concluded within one month from the date employment starts.",
        "summary_zh": "建立劳动关系，应当自用工之日起一个月内订立书面劳动合同。",
        "tags": ["labor"], "keywords": "written contract 书面合同 入职 签订 劳动合同 用工",
    },
    {
        "id": "lcl_82", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 82",
        "title_en": "Double wages without a written contract", "title_zh": "未签书面合同应付二倍工资",
        "summary_en": "If no written contract is signed for more than one month but less than a year, the employer pays double wages each month.",
        "summary_zh": "超过一个月不满一年未订立书面劳动合同的，应当向劳动者每月支付二倍的工资。",
        "tags": ["labor"], "keywords": "double wage 二倍工资 未签合同 赔偿 双倍",
    },
    {
        "id": "lcl_30", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 30",
        "title_en": "Wages must be paid in full and on time", "title_zh": "应及时足额支付劳动报酬",
        "summary_en": "The employer shall pay the agreed remuneration in full and on time; withholding or delaying wages is unlawful.",
        "summary_zh": "用人单位应当按照约定及时足额支付劳动报酬，不得克扣或者无故拖欠工资。",
        "tags": ["labor"], "keywords": "wage 工资 拖欠 克扣 足额 支付",
    },
    {
        "id": "lcl_85", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 85",
        "title_en": "Administrative order and extra compensation", "title_zh": "责令限期支付并加付赔偿金",
        "summary_en": "For delayed or withheld wages the labour authority orders payment within a time limit; overdue payment adds 50%-100% compensation.",
        "summary_zh": "拖欠工资的，由劳动行政部门责令限期支付；逾期不支付的，按应付金额 50% 以上 100% 以下加付赔偿金。",
        "tags": ["labor"], "keywords": "compensation 赔偿金 劳动监察 责令 逾期",
    },
    {
        "id": "lcl_38", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 38",
        "title_en": "Resignation for the employer's breach", "title_zh": "因用人单位过错被迫解除",
        "summary_en": "The worker may terminate immediately if the employer fails to pay wages in full, fails to pay social insurance, or breaches the contract.",
        "summary_zh": "用人单位未及时足额支付劳动报酬、未依法缴纳社会保险费的，劳动者可以解除劳动合同。",
        "tags": ["labor"], "keywords": "resign 被迫解除 社保 拖欠 离职",
    },
    {
        "id": "lcl_46", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 46",
        "title_en": "When severance pay is due", "title_zh": "应当支付经济补偿的情形",
        "summary_en": "Severance is due when the contract ends because of the employer's breach, mutual agreement proposed by the employer, or expiry in defined cases.",
        "summary_zh": "因用人单位过错解除、用人单位提出协商一致解除、合同期满终止等情形，应当支付经济补偿。",
        "tags": ["labor"], "keywords": "severance 经济补偿 解除 终止",
    },
    {
        "id": "lcl_47", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 47",
        "title_en": "How severance is calculated", "title_zh": "经济补偿的计算标准",
        "summary_en": "One month's wage per full year of service; six months or more counts as one year, less than six months counts as half a month.",
        "summary_zh": "每满一年支付一个月工资；六个月以上不满一年按一年计算，不满六个月支付半个月工资。",
        "tags": ["labor"], "keywords": "severance 经济补偿 N 月工资 计算",
    },
    {
        "id": "lcl_87", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 87",
        "title_en": "Double severance for unlawful dismissal", "title_zh": "违法解除应支付赔偿金",
        "summary_en": "If the employer terminates the contract unlawfully it pays compensation equal to twice the statutory severance.",
        "summary_zh": "用人单位违反本法规定解除或者终止劳动合同的，应当依照经济补偿标准的二倍支付赔偿金。",
        "tags": ["labor"], "keywords": "dismissal 违法解除 赔偿金 2N 辞退",
    },
    {
        "id": "lcl_50", "law_en": "Labor Contract Law", "law_zh": "劳动合同法", "article": "Art. 50",
        "title_en": "Release certificate and file transfer", "title_zh": "出具离职证明并转移档案",
        "summary_en": "On termination the employer issues a release certificate and completes file and social-insurance transfer within 15 days.",
        "summary_zh": "解除或终止劳动合同时，用人单位应当出具解除证明，并在十五日内办理档案和社会保险关系转移手续。",
        "tags": ["labor"], "keywords": "certificate 离职证明 档案 社保转移 十五日",
    },
    {
        "id": "labor_44", "law_en": "Labor Law", "law_zh": "劳动法", "article": "Art. 44",
        "title_en": "Overtime pay rates", "title_zh": "加班工资支付标准",
        "summary_en": "Overtime on workdays is paid at 150% of wage, rest days at 200%, statutory holidays at 300%.",
        "summary_zh": "工作日延长工时支付 150% 工资，休息日安排工作又不能补休支付 200%，法定休假日支付 300%。",
        "tags": ["labor"], "keywords": "overtime 加班费 150% 200% 300% 补休",
    },
    {
        "id": "arb_27", "law_en": "Labor Dispute Mediation and Arbitration Law", "law_zh": "劳动争议调解仲裁法",
        "article": "Art. 27",
        "title_en": "One-year limitation period", "title_zh": "仲裁申请时效为一年",
        "summary_en": "The limitation period for labour arbitration is one year from the date the party knew its rights were infringed; wage claims during employment are not limited by it.",
        "summary_zh": "劳动争议申请仲裁的时效期间为一年，自当事人知道权利被侵害之日起计算；劳动关系存续期间因拖欠劳动报酬发生争议的，不受一年限制。",
        "tags": ["labor"], "keywords": "limitation 时效 一年 仲裁 拖欠报酬",
    },
    {
        "id": "arb_43", "law_en": "Labor Dispute Mediation and Arbitration Law", "law_zh": "劳动争议调解仲裁法",
        "article": "Art. 43",
        "title_en": "Arbitration must finish in 45 days", "title_zh": "仲裁审理期限四十五日",
        "summary_en": "The arbitration tribunal renders an award within 45 days of accepting the case; extension of 15 days is possible.",
        "summary_zh": "仲裁庭裁决劳动争议案件，应当自受理仲裁申请之日起四十五日内结束；案情复杂可延长十五日。",
        "tags": ["labor"], "keywords": "arbitration 仲裁 四十五日 审限 延长",
    },
    # ===== 民法典合同编（租赁） =====
    {
        "id": "cc_703", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 703",
        "title_en": "Definition of a lease contract", "title_zh": "租赁合同的定义",
        "summary_en": "A lease contract is one by which the lessor delivers the leased property for the lessee's use and the lessee pays rent.",
        "summary_zh": "租赁合同是出租人将租赁物交付承租人使用、收益，承租人支付租金的合同。",
        "tags": ["rental"], "keywords": "lease 租赁合同 出租人 承租人 租金",
    },
    {
        "id": "cc_707", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 707",
        "title_en": "Leases over six months must be written", "title_zh": "六个月以上租赁应采书面形式",
        "summary_en": "A lease of six months or more must be in writing; if not, it is treated as an indefinite lease.",
        "summary_zh": "租赁期限六个月以上的，应当采用书面形式；未采用书面形式且无法确定租赁期限的，视为不定期租赁。",
        "tags": ["rental"], "keywords": "written lease 书面 六个月 不定期租赁",
    },
    {
        "id": "cc_708", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 708",
        "title_en": "Lessor's duty to deliver and maintain", "title_zh": "出租人的交付与维修义务",
        "summary_en": "The lessor delivers the property as agreed and keeps it fit for the agreed use; repairs caused by the property itself are the lessor's cost.",
        "summary_zh": "出租人应当按约定交付租赁物并在租赁期限内保持其符合约定用途；租赁物的维修义务原则上由出租人承担。",
        "tags": ["rental"], "keywords": "repair 维修 交付 漏水 损坏 义务",
    },
    {
        "id": "cc_721", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 721",
        "title_en": "Lessee may request repair", "title_zh": "承租人可要求维修",
        "summary_en": "If the leased property needs repair the lessee may ask the lessor to repair within a reasonable period; the lessee may repair and claim the cost if the lessor delays.",
        "summary_zh": "租赁物需要维修的，承租人可以请求出租人在合理期限内维修；出租人未维修的，承租人可自行维修并由出租人负担费用。",
        "tags": ["rental"], "keywords": "repair 维修 合理期限 费用 漏水",
    },
    {
        "id": "cc_722", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 722",
        "title_en": "Unpaid rent and termination", "title_zh": "承租人欠租的处理",
        "summary_en": "If the lessee fails to pay rent without justification the lessor may demand payment within a reasonable period and may terminate if still unpaid.",
        "summary_zh": "承租人无正当理由未支付租金的，出租人可以请求其在合理期限内支付；逾期不支付的，出租人可以解除合同。",
        "tags": ["rental"], "keywords": "rent 欠租 解除 合理期限",
    },
    {
        "id": "cc_724", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 724",
        "title_en": "Unsuitable premises may be terminated", "title_zh": "租赁物无法使用可解除",
        "summary_en": "Where the leased property is sealed, seized or otherwise unusable due to the lessor, the lessee may terminate the contract.",
        "summary_zh": "因出租人原因致使租赁物被查封、扣押或者无法使用，承租人可以解除合同。",
        "tags": ["rental"], "keywords": "terminate 解除 查封 无法使用 甲醛",
    },
    {
        "id": "cc_725", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 725",
        "title_en": "Sale does not break the lease", "title_zh": "买卖不破租赁",
        "summary_en": "A change of ownership of the leased property during the lease term does not affect the validity of the lease.",
        "summary_zh": "租赁物在租赁期间发生所有权变动的，不影响租赁合同的效力。",
        "tags": ["rental"], "keywords": "sale 房东卖房 买卖不破租赁 所有权",
    },
    {
        "id": "cc_577", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 577",
        "title_en": "Liability for breach", "title_zh": "违约责任",
        "summary_en": "A party that fails to perform or performs inconsistently with the agreement bears liability such as continued performance, repair or damages.",
        "summary_zh": "当事人一方不履行合同义务或者履行不符合约定的，应当承担继续履行、采取补救措施或者赔偿损失等违约责任。",
        "tags": ["rental", "consumer"], "keywords": "breach 违约 赔偿 继续履行 补救",
    },
    {
        "id": "cc_585", "law_en": "Civil Code (Contracts)", "law_zh": "民法典·合同编", "article": "Art. 585",
        "title_en": "Liquidated damages may be adjusted", "title_zh": "违约金可请求调整",
        "summary_en": "Liquidated damages may be increased or reduced by a court or tribunal when they are grossly lower or higher than the actual loss.",
        "summary_zh": "约定的违约金过分高于造成的损失的，当事人可以请求人民法院或者仲裁机构予以适当减少；低于损失的可以增加。",
        "tags": ["rental"], "keywords": "penalty 违约金 调整 过高 损失",
    },
    {
        "id": "cc_188", "law_en": "Civil Code (General)", "law_zh": "民法典·总则编", "article": "Art. 188",
        "title_en": "Three-year limitation period", "title_zh": "普通诉讼时效三年",
        "summary_en": "The limitation period for civil claims is three years from the date the right holder knew or should have known of the infringement.",
        "summary_zh": "向人民法院请求保护民事权利的诉讼时效期间为三年，自权利人知道或应当知道权利受损之日起计算。",
        "tags": ["rental", "consumer"], "keywords": "limitation 诉讼时效 三年 起诉",
    },
    # ===== 消费者权益保护法 =====
    {
        "id": "cpl_8", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 8",
        "title_en": "Right to know the truth", "title_zh": "消费者知情权",
        "summary_en": "Consumers have the right to know the true situation of the goods or services they purchase or use.",
        "summary_zh": "消费者享有知悉其购买、使用的商品或者接受的服务的真实情况的权利。",
        "tags": ["consumer"], "keywords": "information 知情权 真实情况 说明书 价格",
    },
    {
        "id": "cpl_20", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 20",
        "title_en": "No false or misleading advertising", "title_zh": "禁止虚假宣传",
        "summary_en": "Business operators must provide true and comprehensive information and may not conduct false or misleading publicity.",
        "summary_zh": "经营者向消费者提供有关商品或者服务的质量、性能、用途等信息应当真实、全面，不得作虚假或者引人误解的宣传。",
        "tags": ["consumer"], "keywords": "advertising 虚假宣传 误导 直播 承诺",
    },
    {
        "id": "cpl_23", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 23",
        "title_en": "Quality guarantee and burden of proof", "title_zh": "质量保证与举证责任",
        "summary_en": "For durable goods within six months of delivery, a defect is presumed to exist at delivery unless the operator proves otherwise.",
        "summary_zh": "经营者提供的耐用商品自交付之日起六个月内发现瑕疵并发生争议的，由经营者承担有关瑕疵的举证责任。",
        "tags": ["consumer"], "keywords": "quality 质量 瑕疵 举证 六个月",
    },
    {
        "id": "cpl_24", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 24",
        "title_en": "Return, replacement or repair", "title_zh": "退货、更换或修理",
        "summary_en": "If goods do not meet quality requirements the consumer may return, exchange or have them repaired; the operator bears the transport cost.",
        "summary_zh": "商品或者服务不符合质量要求的，消费者可以依照国家规定、当事人约定退货，或者要求经营者履行更换、修理等义务。",
        "tags": ["consumer"], "keywords": "return 退货 换货 修理 三包 运费",
    },
    {
        "id": "cpl_25", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 25",
        "title_en": "Seven-day no-reason return online", "title_zh": "网购七日无理由退货",
        "summary_en": "For goods bought online, by television or telephone the consumer may return within seven days without giving a reason, except for statutory exceptions.",
        "summary_zh": "经营者采用网络、电视、电话、邮购等方式销售商品，消费者有权自收到商品之日起七日内退货，且无需说明理由（法定除外商品除外）。",
        "tags": ["consumer"], "keywords": "seven days 七日 无理由 网购 退货",
    },
    {
        "id": "cpl_55", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 55",
        "title_en": "Triple damages for fraud", "title_zh": "欺诈三倍赔偿",
        "summary_en": "Where an operator commits fraud, the consumer may claim compensation of three times the price paid, with a minimum of 500 yuan.",
        "summary_zh": "经营者提供商品或者服务有欺诈行为的，应当按照消费者的要求增加赔偿其受到的损失，增加赔偿的金额为价款的三倍，不足五百元的为五百元。",
        "tags": ["consumer"], "keywords": "fraud 欺诈 三倍 赔偿 五百 假货",
    },
    {
        "id": "cpl_39", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 39",
        "title_en": "Five dispute resolution channels", "title_zh": "消费争议的五种解决途径",
        "summary_en": "Disputes may be resolved by negotiation, mediation, complaint to 12315, arbitration under an agreement, or litigation.",
        "summary_zh": "消费者和经营者发生消费者权益争议的，可以通过与经营者协商和解、请求消费者协会调解、向有关行政部门投诉、仲裁、诉讼等途径解决。",
        "tags": ["consumer"], "keywords": "complaint 12315 消协 投诉 仲裁 诉讼",
    },
    {
        "id": "cpl_56", "law_en": "Consumer Rights Protection Law", "law_zh": "消费者权益保护法", "article": "Art. 56",
        "title_en": "Administrative penalties for operators", "title_zh": "经营者违法经营的行政处罚",
        "summary_en": "Operators selling counterfeit or substandard goods may be fined, have illegal income confiscated or have their licence revoked.",
        "summary_zh": "经营者销售假冒伪劣商品、作虚假宣传的，由工商行政管理部门责令改正，没收违法所得，处以罚款，情节严重的责令停业整顿。",
        "tags": ["consumer"], "keywords": "penalty 行政处罚 假冒伪劣 举报 市场监管",
    },
]

# 内置法条总数（README 与界面都引用这个数字，保持单一来源）
BUILTIN_STATUTE_COUNT = len(STATUTES)

# ---------------------------------------------------------------------------
# 四、事实抽取规则（产生式系统的“条件部分”）
# ---------------------------------------------------------------------------
# 每条规则：id / 双语描述 / 触发关键词（中英） / 关联法条 / 所属案由 / 权重（影响风险等级与排序）

FACT_RULES = [
    {
        "id": "wage_arrears", "en": "Wages are unpaid or delayed", "zh": "存在工资被拖欠或克扣",
        "case": "labor", "weight": 3,  # 权重最高，直接决定“可索赔金额”
        "patterns": ["欠薪", "拖欠工资", "拖欠薪资", "没发工资", "不发工资", "工资没发", "工资不发",
                     "欠工资", "拖工资", "克扣工资", "扣工资",
                     "unpaid wage", "wage arrears", "salary not paid", "not paid", "withhold wage"],
        "statutes": ["lcl_30", "lcl_85", "lcl_38"],  # 关联法条
    },
    {
        "id": "no_written_contract", "en": "No written labour contract", "zh": "没有签订书面劳动合同",
        "case": "labor", "weight": 2,  # 可主张二倍工资
        "patterns": ["没签合同", "未签合同", "没有签合同", "没有合同", "未订立书面", "没签书面",
                     "未签书面", "没签劳动合同", "未签劳动合同", "没签", "未签",
                     "no contract", "without contract", "no written contract", "no written",
                     "without a written", "not signed", "never signed"],
        "statutes": ["lcl_10", "lcl_82"],
    },
    {
        "id": "overtime_unpaid", "en": "Overtime without extra pay", "zh": "加班但未支付加班费",
        "case": "labor", "weight": 2,  # 需考勤证据支撑
        "patterns": ["加班", "加班费", "996", "单休", "没补休", "overtime", "extra hours", "weekend work"],
        "statutes": ["labor_44", "lcl_30"],
    },
    {
        "id": "no_social_insurance", "en": "Social insurance not paid", "zh": "未依法缴纳社会保险",
        "case": "labor", "weight": 2,  # 可作为被迫解除理由
        "patterns": ["社保", "五险一金", "没交保险", "未缴社保", "social insurance", "insurance not paid"],
        "statutes": ["lcl_38", "lcl_46"],
    },
    {
        "id": "dismissed", "en": "Dismissed or forced to leave", "zh": "被辞退或被强迫离职",
        "case": "labor", "weight": 3,  # 涉及赔偿金 2N
        "patterns": ["辞退", "开除", "解雇", "被裁员", "让我走", "解除劳动合同", "dismissed", "fired",
                     "laid off", "terminated"],
        "statutes": ["lcl_87", "lcl_46", "lcl_47"],
    },
    {
        "id": "deposit_held", "en": "Deposit not returned", "zh": "押金被扣或不退还",
        "case": "rental", "weight": 3,  # 最常见租金争议
        "patterns": ["押金不退", "不退押金", "扣押金", "押金没退", "deposit not returned", "keep the deposit",
                     "deposit refused", "withhold deposit"],
        "statutes": ["cc_577", "cc_703", "cc_188"],
    },
    {
        "id": "rent_increase", "en": "Rent raised mid-term", "zh": "租期内被要求涨租",
        "case": "rental", "weight": 2,  # 违反约定即违约
        "patterns": ["涨租", "涨价", "加租", "提高租金", "rent increase", "raise the rent", "more rent"],
        "statutes": ["cc_703", "cc_577"],
    },
    {
        "id": "repair_issue", "en": "Repairs or habitability problem", "zh": "房屋需要维修或无法正常居住",
        "case": "rental", "weight": 2,  # 维修义务在出租人
        "patterns": ["漏水", "坏了", "维修", "甲醛", "没热水", "断电", "无法居住", "leak", "broken",
                     "repair", "mould", "no hot water", "uninhabitable"],
        "statutes": ["cc_708", "cc_721", "cc_724"],
    },
    {
        "id": "early_termination", "en": "Early termination or moving out", "zh": "提前退租或提前解约",
        "case": "rental", "weight": 2,  # 关注违约金是否过高
        "patterns": ["提前退租", "提前解约", "不想租了", "搬走", "退租", "early termination", "break the lease",
                     "move out", "end the lease"],
        "statutes": ["cc_585", "cc_577", "cc_707"],
    },
    {
        "id": "defective_goods", "en": "Defective or counterfeit goods", "zh": "商品有质量问题或是假货",
        "case": "consumer", "weight": 3,  # 可主张退货 + 三倍赔偿
        "patterns": ["假货", "假", "质量问题", "有瑕疵", "坏了", "次品", "与描述不符", "fake", "counterfeit",
                     "defective", "broken", "not as described", "poor quality"],
        "statutes": ["cpl_23", "cpl_24", "cpl_55"],
    },
    {
        "id": "refund_refused", "en": "Refund or return refused", "zh": "商家拒绝退款或退货",
        "case": "consumer", "weight": 2,  # 七日无理由退货
        "patterns": ["不退款", "不给退", "拒绝退货", "退款", "退货", "refund", "return refused", "no refund"],
        "statutes": ["cpl_24", "cpl_25", "cpl_39"],
    },
    {
        "id": "false_advertising", "en": "False or misleading advertising", "zh": "存在虚假宣传或误导",
        "case": "consumer", "weight": 2,  # 构成欺诈可三倍赔偿
        "patterns": ["虚假宣传", "夸大", "承诺", "与宣传不符", "直播", "广告", "false advertising",
                     "misleading", "promised", "livestream"],
        "statutes": ["cpl_20", "cpl_55", "cpl_8"],
    },
    {
        "id": "prepaid_escape", "en": "Prepaid card merchant disappeared", "zh": "预付卡商家停业或跑路",
        "case": "consumer", "weight": 3,  # 涉及群体性维权
        "patterns": ["预付卡", "充值卡", "跑路", "关门", "停业", "会员费", "prepaid", "membership",
                     "closed down", "went bankrupt"],
        "statutes": ["cpl_39", "cpl_56", "cpl_24"],
    },
]

# 关键词 -> 事实 id 的倒排索引，避免重复扫描（构建一次，多次使用）
FACT_LOOKUP = {rule["id"]: rule for rule in FACT_RULES}

# ---------------------------------------------------------------------------
# 五、维权步骤时间线（按案由给出法定/实务时限）
# ---------------------------------------------------------------------------

TIMELINES = {
    "labor": [
        {
            "stage": 1, "title_en": "Written demand to the employer", "title_zh": "向用人单位书面催告",
            "window_en": "Day 0-3", "window_zh": "第 0-3 天",
            "actions_en": ["Send the demand letter by EMS or corporate e-mail so you keep proof of delivery.",
                           "List each claim separately: wages, double wages, overtime, severance.",
                           "Ask for a written reply within 3 working days."],
            "actions_zh": ["用 EMS 或公司邮箱发送催告函，保留送达证据。",
                           "逐项列明诉求：工资、二倍工资、加班费、经济补偿。",
                           "要求对方在 3 个工作日内书面答复。"],
            "deadline_en": "No statutory limit, but do it before the arbitration clock runs.",
            "deadline_zh": "法律未强制，但应尽早，避免超过仲裁时效。",
        },
        {
            "stage": 2, "title_en": "Complaint to the labour inspection", "title_zh": "向劳动保障监察投诉",
            "window_en": "Day 3-10", "window_zh": "第 3-10 天",
            "actions_en": ["File at the district human-resources bureau (12333) with payslips and attendance records.",
                           "Ask for a written acceptance receipt; keeping it proves you acted in time.",
                           "Inspection can order payment and an extra 50%-100% compensation."],
            "actions_zh": ["到区人社局劳动保障监察（12333）投诉，提交工资条与考勤记录。",
                           "索取书面受理回执，证明你及时主张过权利。",
                           "监察部门可责令限期支付，逾期可加付 50%-100% 赔偿金。"],
            "deadline_en": "Inspection must decide within 5 working days whether to accept.",
            "deadline_zh": "监察部门应在 5 个工作日内决定是否受理。",
        },
        {
            "stage": 3, "title_en": "Labour arbitration", "title_zh": "申请劳动仲裁",
            "window_en": "Day 10-60", "window_zh": "第 10-60 天",
            "actions_en": ["Arbitration is mandatory before suing; file with the district arbitration committee.",
                           "Claim double wages for months without a written contract (max 11 months).",
                           "The tribunal must issue an award within 45 days (plus 15 days if complex)."],
            "actions_zh": ["劳动仲裁是起诉的前置程序，向区劳动人事争议仲裁委员会提交申请。",
                           "可主张未签书面合同期间的二倍工资差额（最多 11 个月）。",
                           "仲裁庭应自受理之日起 45 日内结案，复杂案件可延长 15 日。"],
            "deadline_en": "One year from the date you knew your rights were infringed (wage claims during employment are exempt).",
            "deadline_zh": "自知道权利被侵害之日起一年内申请；劳动关系存续期间的欠薪不受一年限制。",
        },
        {
            "stage": 4, "title_en": "Litigation in the people's court", "title_zh": "向人民法院起诉",
            "window_en": "After the award", "window_zh": "收到裁决后",
            "actions_en": ["Sue within 15 days of receiving a non-final award.",
                           "Ask for enforcement if the employer does not pay after the award becomes effective.",
                           "Keep the arbitration award: it is the key evidence in court."],
            "actions_zh": ["对非终局裁决不服的，应在收到裁决书之日起 15 日内起诉。",
                           "裁决生效后对方不履行的，可申请强制执行。",
                           "保留仲裁裁决书原件，这是诉讼阶段的核心证据。"],
            "deadline_en": "15 days from receipt of the award.",
            "deadline_zh": "收到裁决书之日起 15 日内。",
        },
    ],
    "rental": [
        {
            "stage": 1, "title_en": "Written notice to the landlord", "title_zh": "向房东发出书面通知",
            "window_en": "Day 0-3", "window_zh": "第 0-3 天",
            "actions_en": ["State the breach (deposit, repair, rent increase) and the remedy you want.",
                           "Send by WeChat with read receipt plus EMS; keep screenshots and the receipt.",
                           "Give a reasonable period, typically 3-7 days, to respond."],
            "actions_zh": ["写明违约事实（押金、维修、涨租）与你的具体要求。",
                           "通过微信（保留已读记录）加 EMS 双通道送达，保留截图与快递单。",
                           "给出 3-7 天的合理答复期。"],
            "deadline_en": "Contractual notice period; if silent, a reasonable period applies.",
            "deadline_zh": "按合同约定的通知期；未约定的，给合理期限。",
        },
        {
            "stage": 2, "title_en": "Mediation and platform complaint", "title_zh": "社区调解与平台投诉",
            "window_en": "Day 3-15", "window_zh": "第 3-15 天",
            "actions_en": ["Ask the neighbourhood committee or rental platform to mediate free of charge.",
                           "Call 12345 for housing-authority guidance; record the case number.",
                           "Keep the inspection report for mould, leakage or safety hazards."],
            "actions_zh": ["请居委会或租房平台免费调解。",
                           "拨打 12345 咨询住建部门，记录工单编号。",
                           "甲醛、漏水、安全隐患要保留检测报告或视频。"],
            "deadline_en": "Mediation is voluntary; no fixed statutory deadline.",
            "deadline_zh": "调解属自愿程序，无法定时限。",
        },
        {
            "stage": 3, "title_en": "Arbitration or court action", "title_zh": "仲裁或提起诉讼",
            "window_en": "Day 15-90", "window_zh": "第 15-90 天",
            "actions_en": ["If the contract has an arbitration clause, apply to that commission; otherwise sue.",
                           "Small claims (below the local threshold) use the fast small-claims procedure.",
                           "Claim the deposit, unused rent, repair costs and liquidated damages."],
            "actions_zh": ["合同有仲裁条款的向约定仲裁委申请，否则直接起诉。",
                           "标的额低于当地小额诉讼标准的，适用小额诉讼程序，一审终审。",
                           "可主张押金、剩余租金、维修费用与违约金。"],
            "deadline_en": "Civil limitation period is three years.",
            "deadline_zh": "民事诉讼时效为三年。",
        },
        {
            "stage": 4, "title_en": "Enforcement and handover", "title_zh": "执行与交房结算",
            "window_en": "After judgment", "window_zh": "判决生效后",
            "actions_en": ["Apply for enforcement within two years if the other side refuses to pay.",
                           "Do a joint handover with photos of meter readings and room condition.",
                           "Get a written settlement confirming no further claims."],
            "actions_zh": ["对方拒不履行的，在两年内申请强制执行。",
                           "交房时双方共同查验，拍摄水电表与房屋状况。",
                           "签署书面结清确认，避免后续反复争议。"],
            "deadline_en": "Two years to apply for enforcement.",
            "deadline_zh": "申请强制执行期间为两年。",
        },
    ],
    "consumer": [
        {
            "stage": 1, "title_en": "Negotiate with the merchant", "title_zh": "与商家协商",
            "window_en": "Day 0-3", "window_zh": "第 0-3 天",
            "actions_en": ["Send the order number, photos of the defect and your exact request in writing.",
                           "Quote the statutory basis (return, repair, triple damages).",
                           "Keep the chat record inside the platform so it stays verifiable."],
            "actions_zh": ["在聊天中写明订单号、瑕疵照片与明确诉求。",
                           "引用法律依据（退货、修理、三倍赔偿）。",
                           "尽量在平台内沟通，聊天记录可被平台调取。"],
            "deadline_en": "Seven-day no-reason return for online purchases.",
            "deadline_zh": "网购七日无理由退货应在收货后 7 日内提出。",
        },
        {
            "stage": 2, "title_en": "Platform and 12315 complaint", "title_zh": "平台投诉与 12315 举报",
            "window_en": "Day 3-10", "window_zh": "第 3-10 天",
            "actions_en": ["Open a platform dispute and attach evidence; platforms must respond within days.",
                           "File at 12315 (national complaint platform) or the local consumer association.",
                           "For counterfeit goods, also report to the market supervision bureau."],
            "actions_zh": ["在平台发起纠纷并上传证据，平台须在数日内响应。",
                           "通过 12315 平台或当地消协投诉。",
                           "涉嫌假冒伪劣的，同时向市场监管部门举报。"],
            "deadline_en": "12315 complaints are handled within 7 working days.",
            "deadline_zh": "12315 投诉一般在 7 个工作日内处理。",
        },
        {
            "stage": 3, "title_en": "Arbitration or litigation", "title_zh": "仲裁或诉讼",
            "window_en": "Day 10-60", "window_zh": "第 10-60 天",
            "actions_en": ["Use the arbitration agreement if one exists; otherwise sue in the defendant's court.",
                           "Claim price refund, triple damages (min. 500 yuan) and reasonable costs.",
                           "Online litigation is available in most provinces."],
            "actions_zh": ["有仲裁协议的申请仲裁，否则向被告所在地法院起诉。",
                           "可主张退款、三倍赔偿（不足 500 元按 500 元）及合理费用。",
                           "多数省份支持网上立案与在线庭审。"],
            "deadline_en": "Three-year civil limitation period.",
            "deadline_zh": "民事诉讼时效为三年。",
        },
        {
            "stage": 4, "title_en": "Enforcement", "title_zh": "申请强制执行",
            "window_en": "After judgment", "window_zh": "判决生效后",
            "actions_en": ["Apply to the court within two years of the judgment taking effect.",
                           "Provide the merchant's registered address and bank account if known.",
                           "Check the business registration to identify the correct legal entity."],
            "actions_zh": ["判决生效后两年内向法院申请强制执行。",
                           "尽量提供商家注册地址与银行账户。",
                           "通过企业信用信息公示系统确认被告主体。"],
            "deadline_en": "Two years.",
            "deadline_zh": "两年内。",
        },
    ],
}

# ---------------------------------------------------------------------------
# 六、证据清单（按案由，另加事实触发的补充项）
# ---------------------------------------------------------------------------

EVIDENCE = {
    "labor": [
        {"id": "lab_contract", "en": "Labour contract or offer letter", "zh": "劳动合同或录用通知"},
        {"id": "lab_payroll", "en": "Payslips and bank statements showing salary", "zh": "工资条与银行流水"},
        {"id": "lab_attendance", "en": "Attendance / clock-in records or work chat logs",
         "zh": "考勤打卡记录或工作群聊天记录"},
        {"id": "lab_id", "en": "Work badge, uniform, e-mail signature or business card",
         "zh": "工牌、工服、企业邮箱签名或名片"},
        {"id": "lab_social", "en": "Social insurance contribution record", "zh": "社保缴费记录"},
        {"id": "lab_notice", "en": "Dismissal notice or written communication", "zh": "辞退通知或书面沟通记录"},
        {"id": "lab_witness", "en": "Colleague witness statements", "zh": "同事证人证言"},
    ],
    "rental": [
        {"id": "ren_contract", "en": "Lease contract and any amendments", "zh": "租赁合同及补充协议"},
        {"id": "ren_deposit", "en": "Deposit receipt and payment records", "zh": "押金收据与转账记录"},
        {"id": "ren_rent", "en": "Rent payment history", "zh": "租金支付记录"},
        {"id": "ren_condition", "en": "Move-in photos and handover checklist", "zh": "入住照片与交房清单"},
        {"id": "ren_damage", "en": "Photos/videos of leakage, mould or damage", "zh": "漏水、发霉、损坏的照片或视频"},
        {"id": "ren_notice", "en": "Written notices and chat records with the landlord",
         "zh": "与房东的书面通知及聊天记录"},
        {"id": "ren_utility", "en": "Utility bills and meter readings", "zh": "水电燃气账单与表数照片"},
    ],
    "consumer": [
        {"id": "con_order", "en": "Order confirmation and payment record", "zh": "订单信息与支付记录"},
        {"id": "con_ad", "en": "Screenshots of the advertisement or product page", "zh": "广告或商品页面截图"},
        {"id": "con_defect", "en": "Photos, videos or an inspection report of the defect",
         "zh": "瑕疵照片、视频或检测报告"},
        {"id": "con_chat", "en": "Chat records with the merchant or platform", "zh": "与商家或平台的聊天记录"},
        {"id": "con_invoice", "en": "Invoice or receipt", "zh": "发票或收据"},
        {"id": "con_identity", "en": "Merchant business registration information", "zh": "商家营业执照信息"},
    ],
}

# 事实触发的额外取证提示（说明“为什么还需要这一项”）
EXTRA_EVIDENCE = {
    "wage_arrears": {"en": "Bank statement showing the months with missing salary", "zh": "能显示缺发月份的银行流水"},
    "no_written_contract": {"en": "Any proof of employment: chat, e-mail, attendance, uniform",
                            "zh": "任何能证明用工关系的材料：聊天、邮件、考勤、工服"},
    "overtime_unpaid": {"en": "Overtime approval messages and shift schedules", "zh": "加班审批消息与排班表"},
    "no_social_insurance": {"en": "Social insurance enquiry record showing the gap", "zh": "显示断缴的社保查询记录"},
    "dismissed": {"en": "Dismissal notice, or a recording of the verbal dismissal", "zh": "辞退通知，或口头辞退的录音"},
    "deposit_held": {"en": "Deposit clause in the contract and the receipt", "zh": "合同中的押金条款与收据"},
    "rent_increase": {"en": "Messages demanding a higher rent than the contract", "zh": "要求高于合同租金的聊天记录"},
    "repair_issue": {"en": "Dated photos and the repair request you sent", "zh": "带日期的照片与你发出的维修请求"},
    "early_termination": {"en": "Contract clause on liquidated damages and your notice",
                          "zh": "合同违约金条款与你的退租通知"},
    "defective_goods": {"en": "Unboxing video and the defect close-up", "zh": "开箱视频与瑕疵特写"},
    "refund_refused": {"en": "The merchant's written refusal", "zh": "商家明确拒绝的书面答复"},
    "false_advertising": {"en": "Original advertisement compared with the goods received",
                          "zh": "原始广告与实际收到商品的对比"},
    "prepaid_escape": {"en": "Prepaid card balance screenshot and the closure notice",
                       "zh": "预付卡余额截图与停业公告"},
}

# ---------------------------------------------------------------------------
# 七、风险提示库
# ---------------------------------------------------------------------------

BASE_RISKS = {
    "labor": [
        {"level": "high",
         "en": "Labour arbitration is a mandatory pre-condition for litigation; a direct lawsuit is rejected.",
         "zh": "劳动仲裁是起诉的前置程序，直接起诉会被裁定不予受理。"},
        {"level": "medium", "en": "Verbal agreements are hard to prove; rely on documents created during employment.",
         "zh": "口头约定举证困难，应依赖在职期间形成的书面与电子材料。"},
    ],
    "rental": [
        {"level": "medium",
         "en": "Do not stop paying rent unilaterally; it gives the landlord a counterclaim for breach.",
         "zh": "不要单方面停付租金，否则房东可反诉你违约。"},
        {"level": "medium",
         "en": "A deposit clause that says 'non-refundable in any case' may be an unfair standard term.",
         "zh": "“任何情况不退押金”的条款可能构成不公平的格式条款。"},
    ],
    "consumer": [
        {"level": "medium",
         "en": "Seven-day no-reason return does not apply to custom-made, fresh or digital goods already opened.",
         "zh": "七日无理由退货不适用于定制、生鲜或已拆封的数字商品。"},
        {"level": "high", "en": "Triple damages require proof of intentional fraud, not merely a quality defect.",
         "zh": "三倍赔偿需要证明经营者存在欺诈故意，仅有质量瑕疵不够。"},
    ],
}

# 事实触发的额外风险
FACT_RISKS = {
    "wage_arrears": {"level": "high",
                     "en": "Wage claims must be quantified: base salary x months + evidence of the arrears.",
                     "zh": "欠薪金额必须量化：月工资 × 月数，并附欠薪证据。"},
    "no_written_contract": {"level": "medium",
                            "en": "Double-wage claims are capped at 11 months and require proof of the start date.",
                            "zh": "二倍工资最多主张 11 个月，且需证明入职时间。"},
    "dismissed": {"level": "high",
                  "en": "Whether the dismissal was lawful decides between N and 2N; keep the dismissal reason in writing.",
                  "zh": "解除是否合法决定拿 N 还是 2N，务必保留书面解除理由。"},
    "deposit_held": {"level": "high",
                     "en": "Photograph the room at handover; otherwise the landlord may claim damages from the deposit.",
                     "zh": "交房时务必拍照留证，否则房东可能以损坏为由扣押金。"},
    "prepaid_escape": {"level": "high",
                       "en": "If the merchant has vanished, act fast: file a joint report so assets can be preserved.",
                       "zh": "商家失联时应尽快联合其他消费者报案或投诉，便于财产保全。"},
    "false_advertising": {"level": "medium",
                          "en": "Screenshots must show the date and the full page, not a cropped fragment.",
                          "zh": "广告截图需含日期与完整页面，不要只截局部。"},
}


# ---------------------------------------------------------------------------
# 八、工具函数
# ---------------------------------------------------------------------------

def _store():
    """取出共享的 SQLite 数据仓库实例。"""
    # Flask 的 current_app 代理当前请求上下文中的应用对象
    return current_app.extensions["store"]


def _current_user():
    """从 Authorization 头或 Cookie 中解析当前登录用户（可能为 None）。"""
    # 读取 Authorization 头，缺省为空字符串
    header = request.headers.get("Authorization", "")
    # 支持 "Bearer xxx" 形式；否则回落到 Cookie
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")
    # 有令牌才查会话，避免无谓的数据库访问
    return _store().get_session_user(token) if token else None


def _all_statutes():
    """内置法条 + 管理员新增的自定义法条（存于 KV 表）。"""
    # 先复制内置列表，避免后续修改污染模块级常量
    items = [dict(s) for s in STATUTES]
    # 读取管理员通过界面新增的法条
    custom = _store().get_kv("legal_custom_statutes", [])
    # 只有列表类型才合并，防止脏数据导致异常
    if isinstance(custom, list):
        # 逐个合并
        items.extend([dict(c) for c in custom if isinstance(c, dict) and c.get("id")])
    # 返回合并结果
    return items


def _statute_document(statute):
    """把一条法条拼成 BM25 检索用的“文档字符串”（中英混合，提高召回）。"""
    # 用空格连接所有可检索字段
    return " ".join([
        statute.get("law_en", ""), statute.get("law_zh", ""),  # 法律名称
        statute.get("article", ""),  # 条文号
        statute.get("title_en", ""), statute.get("title_zh", ""),  # 要点标题
        statute.get("summary_en", ""), statute.get("summary_zh", ""),  # 要点展开
        statute.get("keywords", ""),  # 人工关键词
        " ".join(statute.get("tags", [])),  # 案由标签
    ])


def classify_case(text):
    """用朴素贝叶斯判断案由，返回 (最可能类别, 概率字典, 关键词)。"""
    # 分词：中英文都能得到特征
    tokens = tokenize(text)
    # 预测：返回最佳类别与各类对数得分
    label, scores = naive_bayes_predict(NB_MODEL, tokens)
    # 把对数得分按固定类别顺序转成概率向量：
    # 先除以“词数 × 温度”，把累积对数似然变成平均每词似然，避免长文本 softmax 过度自信
    divisor = max(1.0, len(tokens) * 0.22)
    # softmax 归一化
    vector = softmax([scores.get(c, -1e9) / divisor for c in LABELS])
    # 组装 {类别: 概率}
    probs = {LABELS[i]: round(vector[i], 4) for i in range(len(LABELS))}
    # 如果文本为空，贝叶斯只能给出先验；此时用均分避免误导
    if not tokens:
        # 三类均分
        probs = {c: round(1.0 / len(LABELS), 4) for c in LABELS}
        # 默认案由取排序第一个
        label = LABELS[0]
    # 关键词用于界面解释“为什么判成这个案由”
    keywords = [w for w, _ in extract_keywords(text, 8)]
    # 返回三件套
    return label or LABELS[0], probs, keywords


def detect_facts(text):
    """在案情文本中匹配事实规则，返回命中的规则列表（保持定义顺序）。"""
    # 统一小写，英文关键词才能不区分大小写匹配
    lowered = (text or "").lower()
    # 命中结果
    hits = []
    # 逐条规则匹配
    for rule in FACT_RULES:
        # 记录命中的关键词，便于界面展示证据
        matched = [p for p in rule["patterns"] if p.lower() in lowered]
        # 至少命中一个关键词才算该事实成立
        if matched:
            # 组装事实对象（只保留前端需要的字段）
            hits.append({
                "id": rule["id"],  # 事实 id
                "en": rule["en"], "zh": rule["zh"],  # 双语描述
                "weight": rule["weight"],  # 权重
                "matched": matched[:4],  # 命中的关键词（最多 4 个）
                "statutes": rule["statutes"],  # 关联法条
                "case": rule["case"],  # 所属案由
            })
    # 返回命中列表
    return hits


def extract_amount(text):
    """从文本中抽取金额（元），返回 (金额, 原文片段)；找不到返回 (0, "")。"""
    # 匹配“12000 元 / 1.2万元 / 5000块”等形式
    match = re.search(r"(\d+(?:\.\d+)?)\s*(万)?\s*(元|块|rmb|cny)?", (text or "").lower())
    # 未匹配到数字
    if not match:
        # 返回零值
        return 0.0, ""
    # 取出数字
    value = float(match.group(1))
    # 带“万”字要乘 10000
    if match.group(2):
        # 放大一万倍
        value *= 10000.0
    # 金额过大视为误匹配（超过一千万），放弃
    if value > 1e7:
        # 返回零值
        return 0.0, ""
    # 返回金额与原始片段
    return round(value, 2), match.group(0).strip()


def retrieve_statutes(text, facts, case_type, top_k=6):
    """BM25 检索 + 规则加分，返回排好序的法条卡片列表。"""
    # 取出全部法条（含自定义）
    statutes = _all_statutes()
    # 空库保护
    if not statutes:
        # 返回空列表
        return []
    # 构造检索文档
    documents = [_statute_document(s) for s in statutes]
    # 把命中事实的法条 id 拼进查询词，提升相关条文召回
    query = (text or "") + " " + " ".join(
        [f["id"].replace("_", " ") for f in facts] + [f["en"] for f in facts]  # 英文事实名
    )
    # BM25 排序：返回 [(下标, 分数)]
    ranked = bm25_rank(query, documents)
    # 最高分用于归一化
    top_score = max([s for _, s in ranked] + [1e-9])
    # 规则命中的法条集合
    rule_ids = set()
    # 遍历命中事实
    for fact in facts:
        # 收集关联法条
        rule_ids.update(fact["statutes"])
    # 组装结果
    cards = []
    # 遍历检索结果
    for idx, score in ranked:
        # 取出法条
        statute = statutes[idx]
        # 归一化检索得分（0~1）
        base = score / top_score if top_score > 0 else 0.0
        # 规则加分：命中的法条直接拉高
        bonus = 0.45 if statute["id"] in rule_ids else 0.0
        # 领域加权：与案由一致的标签加权，跨领域稍作惩罚
        domain = 1.0 if case_type in statute.get("tags", []) else 0.62
        # 最终相关度（封顶 1.0，避免出现 145% 这类读数）
        relevance = round(min(1.0, (base + bonus) * domain), 4)
        # 完全无关且未被规则命中则跳过
        if relevance <= 0.01:
            # 继续下一条
            continue
        # 组装卡片
        cards.append({
            "id": statute["id"],  # 法条 id
            "law_en": statute["law_en"], "law_zh": statute["law_zh"],  # 法律名称
            "article": statute["article"],  # 条文号
            "title_en": statute["title_en"], "title_zh": statute["title_zh"],  # 要点标题
            "summary_en": statute["summary_en"], "summary_zh": statute["summary_zh"],  # 要点展开
            "tags": statute.get("tags", []),  # 案由标签
            "score": round(score, 4),  # 原始 BM25 分
            "relevance": relevance,  # 归一化相关度
            "from_rule": statute["id"] in rule_ids,  # 是否由事实规则命中
        })
    # 按相关度降序
    cards.sort(key=lambda c: c["relevance"], reverse=True)
    # 去重后截断（同一 id 只保留一次，自定义法条可能重复）
    seen = set()
    # 结果容器
    unique = []
    # 遍历排序结果
    for card in cards:
        # 已出现过
        if card["id"] in seen:
            # 跳过
            continue
        # 记录
        seen.add(card["id"])
        # 加入结果
        unique.append(card)
        # 达到数量上限
        if len(unique) >= top_k:
            # 结束
            break
    # 返回
    return unique


def build_timeline(case_type, facts):
    """按案由生成维权步骤时间线，并按事实补充注意点。"""
    # 深拷贝基础时间线，避免修改模块常量
    stages = []
    # 遍历模板
    for stage in TIMELINES.get(case_type, TIMELINES["labor"]):
        # 复制一份并转成普通列表
        item = {k: (list(v) if isinstance(v, list) else v) for k, v in stage.items()}
        # 记录到结果
        stages.append(item)
    # 事实驱动的补充动作
    extras = []
    # 遍历命中事实
    for fact in facts:
        # 欠薪：提醒量化金额
        if fact["id"] == "wage_arrears":
            # 追加双语动作
            extras.append({"en": "Quantify the arrears month by month before filing.",
                           "zh": "提交前按月列出欠薪明细。"})
        # 未签合同：提醒二倍工资
        if fact["id"] == "no_written_contract":
            # 追加双语动作
            extras.append({"en": "Claim the double-wage difference for months 2-12.",
                           "zh": "主张第 2 至第 12 个月的二倍工资差额。"})
        # 被辞退：提醒区分 N 与 2N
        if fact["id"] == "dismissed":
            # 追加双语动作
            extras.append({"en": "Check whether the dismissal reason is lawful (N vs 2N).",
                           "zh": "核实解除理由是否合法，决定主张 N 还是 2N。"})
        # 预付卡：提醒联合维权
        if fact["id"] == "prepaid_escape":
            # 追加双语动作
            extras.append({"en": "Collect other members' contacts and file a joint complaint.",
                           "zh": "联合其他会员一起投诉，提高立案概率。"})
    # 有补充动作则挂到第二步（投诉/协商阶段）
    if extras:
        # 追加到第二步的动作列表
        stages[1]["actions_en"] = stages[1]["actions_en"] + [e["en"] for e in extras]
        # 中文同样追加
        stages[1]["actions_zh"] = stages[1]["actions_zh"] + [e["zh"] for e in extras]
    # 返回时间线
    return stages


def build_evidence(case_type, facts):
    """生成证据清单，用命中事实插入额外取证项。"""
    # 基础清单（深拷贝）
    items = []
    # 遍历基础项
    for item in EVIDENCE.get(case_type, EVIDENCE["labor"]):
        # 复制并标记来源
        items.append({"id": item["id"], "en": item["en"], "zh": item["zh"],
                      "required": True, "reason_en": "", "reason_zh": ""})
    # 记录已出现的 id，避免重复
    seen = {i["id"] for i in items}
    # 遍历命中事实
    for fact in facts:
        # 该事实是否有额外取证提示
        extra = EXTRA_EVIDENCE.get(fact["id"])
        # 没有则跳过
        if not extra:
            # 下一个事实
            continue
        # 用事实 id 作为清单 id
        item_id = "extra_" + fact["id"]
        # 已存在则跳过
        if item_id in seen:
            # 下一个
            continue
        # 加入清单
        items.append({"id": item_id, "en": extra["en"], "zh": extra["zh"],
                      "required": False, "reason_en": fact["en"], "reason_zh": fact["zh"]})
        # 记录
        seen.add(item_id)
    # 返回清单
    return items


def build_risks(case_type, facts):
    """生成风险提示：基础风险 + 事实触发的专项风险。"""
    # 结果容器
    risks = []
    # 基础风险（深拷贝）
    for risk in BASE_RISKS.get(case_type, BASE_RISKS["labor"]):
        # 加入
        risks.append({"level": risk["level"], "en": risk["en"], "zh": risk["zh"], "trigger": ""})
    # 遍历命中事实
    for fact in facts:
        # 查询专项风险
        risk = FACT_RISKS.get(fact["id"])
        # 没有则跳过
        if not risk:
            # 下一个
            continue
        # 加入
        risks.append({"level": risk["level"], "en": risk["en"], "zh": risk["zh"],
                      "trigger": fact["zh"]})
    # 去重（相同中英文视为同一条）
    unique = []
    # 已出现集合
    seen = set()
    # 遍历
    for risk in risks:
        # 去重键
        key = risk["zh"]
        # 已存在跳过
        if key in seen:
            # 下一个
            continue
        # 记录
        seen.add(key)
        # 加入
        unique.append(risk)
    # 高危排前面
    unique.sort(key=lambda r: 0 if r["level"] == "high" else 1)
    # 返回
    return unique[:6]


def _party_name(form, key, lang):
    """读取当事人名称，缺省给出中英兼容的占位。"""
    # 取出表单值
    value = (form.get(key) or "").strip()
    # 有值直接用
    if value:
        # 返回用户输入
        return value
    # 英文占位
    if lang == "en":
        # 返回英文占位
        return "[your name]" if key == "claimant" else "[counterparty]"
    # 中文占位
    return "（申请人姓名）" if key == "claimant" else "（对方名称）"


def build_templates(case_type, form, statutes, facts, amount):
    """模板化 NLG：生成催告函、投诉书、仲裁/起诉申请书三类文书。"""
    # 当事人
    claimant_en = _party_name(form, "claimant", "en")  # 英文申请人
    claimant_zh = _party_name(form, "claimant", "zh")  # 中文申请人
    respondent_en = _party_name(form, "respondent", "en")  # 英文对方
    respondent_zh = _party_name(form, "respondent", "zh")  # 中文对方
    # 日期：缺省用“____年__月__日”，让用户自己填
    date_en = (form.get("date") or "[date]").strip()  # 英文日期
    date_zh = (form.get("date") or "____年__月__日").strip()  # 中文日期
    # 金额：没抽取到时用占位
    amount_text = ("%.2f" % amount) if amount > 0 else "____"  # 金额文本
    # 诉求清单（由命中事实推导）
    claims_zh = []  # 中文诉求
    claims_en = []  # 英文诉求
    # 遍历事实
    for fact in facts:
        # 映射到具体诉求
        mapping = {
            "wage_arrears": ("支付拖欠的工资 %s 元" % amount_text, "pay the outstanding wages of CNY %s" % amount_text),
            "no_written_contract": ("支付未签书面劳动合同期间的二倍工资差额",
                                    "pay the double-wage difference for the period without a written contract"),
            "overtime_unpaid": (
                "支付加班费（工作日 150%、休息日 200%、法定节假日 300%）",
                "pay overtime at 150% / 200% / 300% as applicable"),
            "no_social_insurance": ("补缴社会保险费", "make up the unpaid social insurance"),
            "dismissed": (
                "支付违法解除劳动合同的赔偿金（经济补偿标准的二倍）", "pay double severance for unlawful dismissal"),
            "deposit_held": ("退还租赁押金 %s 元" % amount_text, "return the deposit of CNY %s" % amount_text),
            "rent_increase": (
                "按原合同租金继续履行，并退还多收租金", "keep the contractual rent and refund the overcharge"),
            "repair_issue": ("履行维修义务或承担维修费用", "perform the repair obligation or bear the repair cost"),
            "early_termination": (
                "按实际损失合理结算违约金", "settle liquidated damages in proportion to the actual loss"),
            "defective_goods": (
                "退货退款并按三倍价款赔偿（不足 500 元按 500 元）", "refund and pay triple damages (minimum CNY 500)"),
            "refund_refused": (
                "按约定退货退款 %s 元" % amount_text, "accept the return and refund CNY %s" % amount_text),
            "false_advertising": (
                "按宣传承诺履行或赔偿相应损失", "honour the advertised promise or compensate the loss"),
            "prepaid_escape": (
                "退还预付卡余额 %s 元" % amount_text, "refund the prepaid balance of CNY %s" % amount_text),
        }
        # 该事实有映射
        if fact["id"] in mapping:
            # 中文诉求
            claims_zh.append(mapping[fact["id"]][0])
            # 英文诉求
            claims_en.append(mapping[fact["id"]][1])
    # 没有任何事实命中时给通用诉求
    if not claims_zh:
        # 中文通用诉求
        claims_zh.append("依法承担相应的违约责任并赔偿损失")
        # 英文通用诉求
        claims_en.append("bear the contractual liability and compensate the loss")
    # 引用条文（前三条，足够说明依据）
    cited_zh = "；".join(["《%s》%s" % (s["law_zh"], s["article"]) for s in statutes[:3]])
    # 英文引用
    cited_en = "; ".join(["%s %s" % (s["law_en"], s["article"]) for s in statutes[:3]])
    # 案情摘要（截断，避免文书过长）
    facts_zh = ((form.get("text") or "").strip()[:220] or "（案情摘要）")
    # 英文摘要
    facts_en = ((form.get("text") or "").strip()[:300] or "(case summary)")
    # —— 模板一：催告函 ——
    notice_zh = (
                    "催告函\n\n"
                    "致：%s\n"
                    "发件人：%s\n"
                    "日期：%s\n\n"
                    "一、事实\n%s\n\n"
                    "二、我方要求\n%s\n\n"
                    "三、法律依据\n%s\n\n"
                    "四、答复期限\n请于收到本函之日起 5 个工作日内书面答复并履行上述义务；逾期本人将向有关部门投诉、申请仲裁或提起诉讼，由此产生的费用由你方承担。\n\n"
                    "本函通过微信与 EMS 双通道送达，请查收。\n\n"
                    "发件人（签名）：%s\n"
                ) % (respondent_zh, claimant_zh, date_zh, facts_zh,
                     "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_zh)]),
                     cited_zh, claimant_zh)
    # 英文催告函
    notice_en = (
                    "DEMAND LETTER\n\n"
                    "To: %s\nFrom: %s\nDate: %s\n\n"
                    "1. Facts\n%s\n\n"
                    "2. Our demand\n%s\n\n"
                    "3. Legal basis\n%s\n\n"
                    "4. Response deadline\nPlease reply in writing and perform the above obligations within 5 working days of receipt. "
                    "Otherwise I will file a complaint, apply for arbitration or bring a lawsuit, and claim the resulting costs from you.\n\n"
                    "This letter is delivered by messenger and e-mail; please confirm receipt.\n\n"
                    "Signed: %s\n"
                ) % (respondent_en, claimant_en, date_en, facts_en,
                     "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_en)]),
                     cited_en, claimant_en)
    # —— 模板二：投诉书 ——
    complaint_zh = (
                       "投诉书\n\n"
                       "投诉人：%s\n"
                       "被投诉人：%s\n"
                       "投诉日期：%s\n"
                       "涉及金额：%s 元\n\n"
                       "投诉请求：\n%s\n\n"
                       "事实与理由：\n%s\n\n"
                       "法律依据：%s\n\n"
                       "随附证据：见《证据清单》（合同、转账记录、聊天记录、照片等）。\n"
                       "以上情况属实，请依法调查处理。\n\n"
                       "投诉人（签名）：%s\n"
                   ) % (claimant_zh, respondent_zh, date_zh, amount_text,
                        "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_zh)]),
                        facts_zh, cited_zh, claimant_zh)
    # 英文投诉书
    complaint_en = (
                       "COMPLAINT\n\n"
                       "Complainant: %s\nRespondent: %s\nDate: %s\nAmount involved: CNY %s\n\n"
                       "Requests:\n%s\n\nFacts and reasons:\n%s\n\nLegal basis: %s\n\n"
                       "Attachments: see the evidence checklist (contract, payment records, chat logs, photos).\n"
                       "The above is true and accurate; please investigate and handle it according to law.\n\n"
                       "Signed: %s\n"
                   ) % (claimant_en, respondent_en, date_en, amount_text,
                        "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_en)]),
                        facts_en, cited_en, claimant_en)
    # —— 模板三：仲裁 / 起诉申请书 ——
    if case_type == "labor":
        # 劳动仲裁申请书标题
        app_title_zh = "劳动仲裁申请书"
        # 英文标题
        app_title_en = "LABOUR ARBITRATION APPLICATION"
        # 受理机构
        authority_zh = "XX 区劳动人事争议仲裁委员会"
        # 英文机构
        authority_en = "District Labour Dispute Arbitration Commission"
    else:
        # 民事起诉状标题
        app_title_zh = "民事起诉状"
        # 英文标题
        app_title_en = "CIVIL COMPLAINT"
        # 受理法院
        authority_zh = "XX 人民法院"
        # 英文法院
        authority_en = "People's Court"
    # 中文申请书
    application_zh = (
                         "%s\n\n"
                         "申请人：%s\n"
                         "被申请人：%s\n"
                         "日期：%s\n\n"
                         "申请事项：\n%s\n\n"
                         "事实与理由：\n%s\n\n"
                         "法律依据：%s\n\n"
                         "证据目录：见《证据清单》。\n"
                         "此致\n%s\n\n"
                         "申请人（签名）：%s\n"
                     ) % (app_title_zh, claimant_zh, respondent_zh, date_zh,
                          "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_zh)]),
                          facts_zh, cited_zh, authority_zh, claimant_zh)
    # 英文申请书
    application_en = (
                         "%s\n\n"
                         "Applicant: %s\nRespondent: %s\nDate: %s\n\n"
                         "Claims:\n%s\n\nFacts and reasons:\n%s\n\nLegal basis: %s\n\n"
                         "Evidence index: see the evidence checklist.\n"
                         "Submitted to: %s\n\nSigned: %s\n"
                     ) % (app_title_en, claimant_en, respondent_en, date_en,
                          "\n".join(["%d. %s" % (i + 1, c) for i, c in enumerate(claims_en)]),
                          facts_en, cited_en, authority_en, claimant_en)
    # 返回三种模板
    return [
        {"id": "notice", "name_en": "Demand letter", "name_zh": "催告函",
         "body_en": notice_en, "body_zh": notice_zh},
        {"id": "complaint", "name_en": "Complaint to authority", "name_zh": "投诉书",
         "body_en": complaint_en, "body_zh": complaint_zh},
        {"id": "application", "name_en": "Arbitration / court application", "name_zh": "仲裁或起诉申请书",
         "body_en": application_en, "body_zh": application_zh},
    ]


def build_summary(case_type, facts, statutes, amount, category_zh, category_en):
    """用模板生成中英摘要（说清：案由、命中事实、可依据的条文、金额）。"""
    # 事实名列表（中文）
    fact_zh = "、".join([f["zh"] for f in facts[:4]]) or "未识别到具体违约事实"
    # 事实名列表（英文）
    fact_en = "; ".join([f["en"] for f in facts[:4]]) or "no specific breach detected"
    # 第一条法条
    first_zh = ("《%s》%s" % (statutes[0]["law_zh"], statutes[0]["article"])) if statutes else "（待补充条文）"
    # 英文第一条
    first_en = ("%s %s" % (statutes[0]["law_en"], statutes[0]["article"])) if statutes else "(no statute matched)"
    # 金额描述
    money_zh = ("争议金额约 %.2f 元。" % amount) if amount > 0 else ""
    # 英文金额
    money_en = (" The amount at stake is about CNY %.2f." % amount) if amount > 0 else ""
    # 中文摘要
    summary_zh = "本案属%s。识别到：%s。主要依据 %s。%s建议先书面催告，再按时间线投诉或仲裁。" % (
        category_zh, fact_zh, first_zh, money_zh)
    # 英文摘要
    summary_en = "This looks like a %s. Detected: %s. Main basis: %s.%s Start with a written demand, then follow the timeline for complaints or arbitration." % (
        category_en.lower(), fact_en, first_en, money_en)
    # 返回双语摘要
    return summary_en, summary_zh


# ---------------------------------------------------------------------------
# 九、主分析流程
# ---------------------------------------------------------------------------

def analyze_case(text, case_type, form):
    """分析一条案情，返回完整报告（所有可读字段都是双语成对）。"""
    # 文本容错
    text = (text or "").strip()
    # 贝叶斯分类
    predicted, probs, keywords = classify_case(text)
    # 用户指定案由优先；“auto”或非法值则采用贝叶斯结果
    resolved = case_type if case_type in CATEGORIES else predicted
    # 事实识别
    facts = detect_facts(text)
    # 识别到的金额
    amount, amount_raw = extract_amount(text)
    # 检索法条
    statutes = retrieve_statutes(text, facts, resolved)
    # 若无任何法条命中，退化到该案由的前三条
    if not statutes:
        # 遍历全部法条
        for statute in _all_statutes():
            # 只有该领域的才加入
            if resolved in statute.get("tags", []):
                # 组装卡片（相关度为 0.3，提示“领域默认”）
                statutes.append({
                    "id": statute["id"], "law_en": statute["law_en"], "law_zh": statute["law_zh"],
                    "article": statute["article"], "title_en": statute["title_en"],
                    "title_zh": statute["title_zh"], "summary_en": statute["summary_en"],
                    "summary_zh": statute["summary_zh"], "tags": statute.get("tags", []),
                    "score": 0.0, "relevance": 0.3, "from_rule": False,
                })
            # 取满三条即可
            if len(statutes) >= 3:
                # 结束循环
                break
    # 时间线
    timeline = build_timeline(resolved, facts)
    # 证据清单
    evidence = build_evidence(resolved, facts)
    # 风险提示
    risks = build_risks(resolved, facts)
    # 生成模板
    form = form or {}
    # 把正文放进表单，模板里会引用
    form_with_text = dict(form)
    # 写入案情正文
    form_with_text["text"] = text
    # 生成三种模板
    templates = build_templates(resolved, form_with_text, statutes, facts, amount)
    # 摘要
    summary_en, summary_zh = build_summary(
        resolved, facts, statutes, amount,
        CATEGORIES[resolved]["zh"], CATEGORIES[resolved]["en"])
    # 置信度：选定案由的后验概率
    confidence = probs.get(resolved, 0.34)
    # 若用户手动指定且与预测不同，置信度按预测值打折，提示“手动覆盖”
    manual_override = resolved != predicted
    # 概率分布（用于柱状图）
    distribution = [
        {"label_en": CATEGORIES[c]["en"], "label_zh": CATEGORIES[c]["zh"],
         "value": probs.get(c, 0.0)}
        for c in LABELS
    ]
    # 返回报告
    return {
        "category": resolved,  # 案由 id
        "category_en": CATEGORIES[resolved]["en"],  # 英文案由
        "category_zh": CATEGORIES[resolved]["zh"],  # 中文案由
        "predicted": predicted,  # 贝叶斯预测结果
        "manual_override": manual_override,  # 是否被手动覆盖
        "confidence": round(confidence, 4),  # 置信度
        "distribution": distribution,  # 三类概率
        "keywords": keywords,  # 案情关键词
        "facts": facts,  # 命中事实
        "statutes": statutes,  # 法条引用
        "timeline": timeline,  # 维权步骤
        "evidence": evidence,  # 证据清单
        "risks": risks,  # 风险提示
        "templates": templates,  # 文书模板
        "amount": amount,  # 争议金额
        "amount_raw": amount_raw,  # 金额原文
        "summary_en": summary_en,  # 英文摘要
        "summary_zh": summary_zh,  # 中文摘要
        "disclaimer_en": "This report is generated by fixed rules and statutes built into the app. It is not formal legal advice; consult a licensed lawyer before filing.",
        # 免责声明英文
        "disclaimer_zh": "本报告由内置规则与法条自动生成，不构成正式法律意见；正式立案前请咨询执业律师。",  # 免责声明中文
        "statute_total": len(_all_statutes()),  # 法条库规模
        "builtin_total": BUILTIN_STATUTE_COUNT,  # 内置法条数量
    }


# ---------------------------------------------------------------------------
# 十、HTTP 路由
# ---------------------------------------------------------------------------

@bp.post("/engine/analyze")
def analyze():
    """接收案情文本，返回案由、法条、时间线、证据、风险与文书模板。"""
    # 解析 JSON 请求体（静默失败返回空字典）
    data = request.get_json(silent=True) or {}
    # 案情正文
    text = data.get("text") or data.get("description") or ""
    # 长度上限：超过 2 万字符直接拒绝，避免构造超长查询拖慢 BM25
    if len(text) > 20000:
        # 返回 413
        return jsonify({"ok": False, "error": "case text too long (max 20000 chars)"}), 413
    # 文本为空时仍然给一份默认报告（前端空状态已有提示，这里做兜底）
    case_type = data.get("case_type") or "auto"
    # 表单中的当事人、日期等要素
    form = {
        "claimant": data.get("claimant") or "",  # 申请人
        "respondent": data.get("respondent") or "",  # 对方
        "date": data.get("date") or "",  # 日期
    }
    # 执行分析
    report = analyze_case(text, case_type, form)
    # 当前用户（游客也可分析，只是不落历史）
    user = _current_user()
    # 登录用户才保存记录
    if user:
        # 写入业务记录表
        _store().add_record(user["id"], "legal_case", {
            "text": text[:2000],  # 案情截断保存
            "category": report["category"],  # 案由
            "confidence": report["confidence"],  # 置信度
            "amount": report["amount"],  # 金额
            "summary_en": report["summary_en"],  # 英文摘要
            "summary_zh": report["summary_zh"],  # 中文摘要
            "statutes": [s["id"] for s in report["statutes"]],  # 引用法条 id
            "facts": [f["id"] for f in report["facts"]],  # 命中事实
        })
        # 写审计日志
        _store().log(user["username"], "legal_analyze",
                     {"category": report["category"], "facts": len(report["facts"])})
    # 返回统一结构
    return jsonify({"ok": True, "data": report})


@bp.get("/engine/statutes")
def statutes():
    """法条库：支持 ?q= 关键词检索与 ?case= 案由过滤；附带统计信息。"""
    # 取出查询词
    query = (request.args.get("q") or "").strip()
    # 取出案由过滤
    case_filter = (request.args.get("case") or "").strip()
    # 全部法条
    items = _all_statutes()
    # 检索命中（BM25）
    scores = {}
    # 有查询词才排序
    if query:
        # 对全部文档做检索
        ranked = bm25_rank(query, [_statute_document(s) for s in items])
        # 转成 {id: score}
        scores = {items[idx]["id"]: score for idx, score in ranked}
        # 过滤掉零分（不相关）
        items = [s for s in items if scores.get(s["id"], 0) > 0]
        # 按分数降序
        items.sort(key=lambda s: scores.get(s["id"], 0), reverse=True)
    # 案由过滤
    if case_filter in CATEGORIES:
        # 只保留该案由标签
        items = [s for s in items if case_filter in s.get("tags", [])]
    # 输出结构（补上检索分与自定义标记）
    custom_ids = {c.get("id") for c in (_store().get_kv("legal_custom_statutes", []) or [])
                  if isinstance(c, dict)}
    # 组装返回列表
    out = []
    # 遍历
    for s in items:
        # 复制需要的字段
        out.append({
            "id": s.get("id"), "law_en": s.get("law_en"), "law_zh": s.get("law_zh"),
            "article": s.get("article"), "title_en": s.get("title_en"), "title_zh": s.get("title_zh"),
            "summary_en": s.get("summary_en"), "summary_zh": s.get("summary_zh"),
            "tags": s.get("tags", []), "custom": s.get("id") in custom_ids,
            "score": round(scores.get(s.get("id"), 0.0), 4),
        })
    # 返回
    return jsonify({"ok": True, "data": {
        "statutes": out,  # 法条列表
        "total": len(_all_statutes()),  # 总数
        "builtin": BUILTIN_STATUTE_COUNT,  # 内置数量
        "categories": [{"id": k, "en": v["en"], "zh": v["zh"], "desc_en": v["desc_en"], "desc_zh": v["desc_zh"]} for
                       k, v in CATEGORIES.items()],  # 案由字典
    }})


@bp.get("/engine/templates")
def templates():
    """生成三类文书模板；可用 ?case_type=&text=&amount= 直接渲染。"""
    # 案由（默认劳动）
    case_type = request.args.get("case_type") or "labor"
    # 非法案由回落到劳动
    if case_type not in CATEGORIES:
        # 回落
        case_type = "labor"
    # 案情文本
    text = request.args.get("text") or ""
    # 当事人
    form = {
        "claimant": request.args.get("claimant") or "",  # 申请人
        "respondent": request.args.get("respondent") or "",  # 对方
        "date": request.args.get("date") or "",  # 日期
        "text": text,  # 案情
    }
    # 识别事实与法条，模板里的诉求与依据都来自它们
    facts = detect_facts(text)
    # 检索法条
    statutes = retrieve_statutes(text, facts, case_type)
    # 金额：优先用参数
    amount = 0.0
    # 尝试解析 amount 参数
    try:
        # 转成浮点
        amount = float(request.args.get("amount") or 0)
    except (TypeError, ValueError):
        # 解析失败则从文本抽取
        amount, _ = extract_amount(text)
    # 生成模板
    docs = build_templates(case_type, form, statutes, facts, amount)
    # 返回
    return jsonify({"ok": True, "data": {
        "templates": docs,  # 三种文书
        "case_type": case_type,  # 案由
        "amount": amount,  # 金额
        "disclaimer_en": "Templates are filled from your input; review every placeholder before sending.",  # 免责声明英文
        "disclaimer_zh": "模板由你的输入自动填充，发送前请逐项核对占位内容。",  # 免责声明中文
    }})


@bp.get("/engine/history")
def history():
    """返回当前用户的案情分析历史（最新在前）。"""
    # 当前用户
    user = _current_user()
    # 游客没有历史
    if not user:
        # 返回空列表
        return jsonify({"ok": True, "data": {"history": [], "guest": True}})
    # 查询记录
    records = _store().list_records(user_id=user["id"], kind="legal_case", limit=40)
    # 组装
    items = []
    # 遍历记录
    for record in records:
        # 取出负载
        payload = record.get("payload") or {}
        # 组装前端需要的字段
        items.append({
            "id": record["id"],  # 记录 id
            "at": record["created_at"],  # 创建时间
            "category": payload.get("category"),  # 案由
            "category_en": CATEGORIES.get(payload.get("category"), {}).get("en", ""),  # 英文案由
            "category_zh": CATEGORIES.get(payload.get("category"), {}).get("zh", ""),  # 中文案由
            "confidence": payload.get("confidence"),  # 置信度
            "amount": payload.get("amount"),  # 金额
            "summary_en": payload.get("summary_en"),  # 英文摘要
            "summary_zh": payload.get("summary_zh"),  # 中文摘要
            "text": payload.get("text"),  # 案情片段
            "statutes": payload.get("statutes", []),  # 引用法条
            "facts": payload.get("facts", []),  # 命中事实
        })
    # 返回
    return jsonify({"ok": True, "data": {"history": items, "guest": False}})


@bp.post("/engine/statutes")
def add_statute():
    """管理员新增自定义法条（用于演示“管理员法条库”）。"""
    # 当前用户
    user = _current_user()
    # 需要登录
    if not user:
        # 401
        return jsonify({"ok": False, "error": "login required"}), 401
    # 需要管理员
    if user.get("role") != "admin":
        # 403
        return jsonify({"ok": False, "error": "administrator only"}), 403
    # 请求体
    data = request.get_json(silent=True) or {}
    # 必填：法律名称（中英任一）与条文号
    law_zh = (data.get("law_zh") or "").strip()
    # 英文法律名
    law_en = (data.get("law_en") or "").strip()
    # 条文号
    article = (data.get("article") or "").strip()
    # 校验
    if not article or not (law_zh or law_en):
        # 400
        return jsonify({"ok": False, "error": "law name and article are required"}), 400
    # 案由标签
    tags = [t for t in (data.get("tags") or ["labor"]) if t in CATEGORIES] or ["labor"]
    # 生成稳定 id（时间戳 + 条文号，避免重复）
    import time
    # 新法条
    item = {
        "id": "custom_%d_%s" % (int(time.time() * 1000), re.sub(r"\W+", "", article)[:8]),
        "law_en": law_en or law_zh, "law_zh": law_zh or law_en,
        "article": article,
        "title_en": (data.get("title_en") or "Custom provision").strip(),
        "title_zh": (data.get("title_zh") or "自定义条文").strip(),
        "summary_en": (data.get("summary_en") or "").strip(),
        "summary_zh": (data.get("summary_zh") or "").strip(),
        "tags": tags,
        "keywords": (data.get("keywords") or "").strip(),
    }
    # 读取已有自定义法条
    custom = _store().get_kv("legal_custom_statutes", [])
    # 类型保护
    if not isinstance(custom, list):
        # 重置为空列表
        custom = []
    # 追加
    custom.append(item)
    # 写回
    _store().set_kv("legal_custom_statutes", custom)
    # 审计
    _store().log(user["username"], "legal_statute_add", {"id": item["id"], "article": article})
    # 返回新法条
    return jsonify({"ok": True, "data": {"statute": item, "total": len(_all_statutes())}})


@bp.delete("/engine/statutes/<statute_id>")
def delete_statute(statute_id):
    """管理员删除自定义法条（内置法条不可删除）。"""
    # 当前用户
    user = _current_user()
    # 登录校验
    if not user:
        # 401
        return jsonify({"ok": False, "error": "login required"}), 401
    # 权限校验
    if user.get("role") != "admin":
        # 403
        return jsonify({"ok": False, "error": "administrator only"}), 403
    # 内置法条保护
    if any(s["id"] == statute_id for s in STATUTES):
        # 400
        return jsonify({"ok": False, "error": "built-in statutes cannot be deleted"}), 400
    # 读取自定义法条
    custom = _store().get_kv("legal_custom_statutes", [])
    # 类型保护
    if not isinstance(custom, list):
        # 空列表
        custom = []
    # 过滤掉目标项
    remaining = [c for c in custom if isinstance(c, dict) and c.get("id") != statute_id]
    # 没找到
    if len(remaining) == len(custom):
        # 404
        return jsonify({"ok": False, "error": "statute not found"}), 404
    # 写回
    _store().set_kv("legal_custom_statutes", remaining)
    # 审计
    _store().log(user["username"], "legal_statute_delete", {"id": statute_id})
    # 返回
    return jsonify({"ok": True, "data": {"deleted": statute_id, "total": len(_all_statutes())}})
