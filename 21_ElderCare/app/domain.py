# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文注释与中英文回复模板，必须使用 UTF-8。
"""
domain.py —— 智慧社区养老陪伴机器人（ElderCare）的业务后端。

设计目标（对应项目需求）：
1. 适老化陪聊：意图分类 + 方言归一化 + 编辑距离模糊匹配，返回置信度、候选意图与回复；
2. 用药 / 预约提醒：提醒表 CRUD、今日列表、到期列表、确认服药；
3. 紧急求助：SOS 事件先落库再“模拟通知”家属与社区联系人，并写入审计日志；
4. 家属与安全：联系人、SOS 历史、安全设置（默认联系人、自动求助、共享位置、免打扰时段）；
5. Q-Learning 提醒策略：从模拟反馈中学习“何时、用哪种渠道提醒”更容易被老人确认；
6. 每日总结、个人统计、模型信息、管理员总览。

所有接口位于 /api/domain/ec 下，除健康检查外都需要登录；普通用户只能访问自己的数据，
管理员可以查看 SOS 列表与总览。所有写操作都会写审计日志，满足“可追溯”的课程要求。

技术说明：
- 意图分类器是 ml/train_eldercare.py 训练的多项式朴素贝叶斯，权重保存在 models/intent_nb.json；
- 方言归一化使用 data_seed/dialect_map.json，把“侬 / 喫药 / 啥辰光”等说法映射为规范词；
- 模糊匹配使用 app/core/nlp.levenshtein（编辑距离），返回最相似的方言说法；
- Q 表保存在 models/reminder_q.json，运行时的反馈更新写入数据库表 ec_policy_q，
  这样 EXE 所在资源目录只读也能持续学习。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读取种子数据、模型与消息元数据。
import math  # ↑ 自然对数与指数，用于朴素贝叶斯概率归一化。
import os  # ↑ 拼接文件路径。
import re  # ↑ 校验时间格式、清洗文本。

from datetime import datetime, timedelta  # ↑ 本地时间、今日日期与提醒窗口计算。
from flask import Blueprint, g, jsonify, request  # ↑ Flask 路由、当前用户与请求对象。

from . import config, db, llm  # ↑ 资源路径、数据库访问、离线检索模型。
from .auth import admin_required, login_required  # ↑ 登录与管理员权限装饰器。
from .core import nlp, rl  # ↑ 编辑距离、分词、Q-Learning 实现。

# ↓ 业务蓝图：统一前缀，避免与平台接口冲突。
bp = Blueprint("elder_care", __name__, url_prefix="/api/domain/ec")


# =============================================================================
# 一、模型与种子数据加载
# =============================================================================

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值，保证应用始终能启动。

    为什么需要：EXE 第一次运行时模型可能尚未打包、种子文件可能被杀毒软件误删；
    与其让整个应用崩溃，不如降级为规则版本，并在 /model 接口里诚实报告。
    """
    # ↓ 用 try 捕获文件不存在、权限、JSON 语法等所有异常。
    try:
        # ↓ UTF-8 读取，保证中文不乱码。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    except Exception:
        # ↓ 任何失败都返回调用方给的默认值。
        return default


def _load_seed(name: str, default):
    """读取 data_seed 下的种子 JSON。"""
    # ↓ 拼接种子目录。
    return _load_json(os.path.join(config.SEED_DIR, name), default)


# ↓ 意图库：包含普通话与方言式说法、关键词与中英文回复。
INTENT_DATA = _load_seed("intents.json", {"intents": []})
# ↓ 意图列表。
INTENTS = INTENT_DATA.get("intents", [])
# ↓ 方言映射。
DIALECT_DATA = _load_seed("dialect_map.json", {"lexicon": {}, "leading_fillers": [], "trailing_particles": []})
# ↓ 联系人（家属、社区、急救）。
CONTACT_DATA = _load_seed("contacts.json", {"contacts": []})
# ↓ 联系人列表，按优先级排序，保证 SOS 通知顺序稳定。
CONTACTS = sorted(CONTACT_DATA.get("contacts", []), key=lambda item: int(item.get("priority", 99)))
# ↓ 提醒模板，用于首次启动给演示账号生成提醒。
SCHEDULE_DATA = _load_seed("schedules.json", {"schedules": []})
# ↓ 离线知识片段，用于低置信度时的补充说明与每日小贴士。
CORPUS_DOCS = _load_seed("corpus.json", {"documents": []}).get("documents", [])

# ↓ 意图 id → 中英文标签与风险标记。
INTENT_LABELS = {
    intent.get("id"): {
        "en": intent.get("label_en", intent.get("id")),
        "zh": intent.get("label_zh", intent.get("id")),
        "risk": bool(intent.get("risk", False)),
    }
    for intent in INTENTS
}
# ↓ 高风险意图集合：用于安全面板高亮与自动求助规则。
RISK_INTENTS = {intent_id for intent_id, meta in INTENT_LABELS.items() if meta.get("risk")}
# ↓ 每个意图的原始说法，用于模糊匹配展示。
INTENT_VARIANTS = {
    intent.get("id"): list(intent.get("variants_mandarin", [])) + list(intent.get("variants_dialect", []))
    for intent in INTENTS
}
# ↓ 每个意图的中英文回复模板。
INTENT_RESPONSES = {
    intent.get("id"): {
        "en": list(intent.get("responses_en", [])),
        "zh": list(intent.get("responses_zh", [])),
    }
    for intent in INTENTS
}

# ↓ 训练好的朴素贝叶斯模型；缺失时为空字典。
NB_MODEL = _load_json(os.path.join(config.MODEL_DIR, "intent_nb.json"), {})
# ↓ 分类器评估元数据（准确率、混淆矩阵、每类指标）。
NB_META = _load_json(os.path.join(config.MODEL_DIR, "intent_meta.json"), {})
# ↓ 训练好的 Q 表；缺失时为空字典。
Q_MODEL = _load_json(os.path.join(config.MODEL_DIR, "reminder_q.json"), {})
# ↓ Q-Learning 评估摘要。
Q_META = _load_json(os.path.join(config.MODEL_DIR, "reminder_q_meta.json"), {})

# ↓ 兜底动作定义：即使模型文件丢失，前端也能看到完整的提醒策略选项。
FALLBACK_ACTIONS = [
    {"slot": "08:00", "channel": "voice", "label_en": "Morning voice reminder", "label_zh": "早晨语音提醒"},
    {"slot": "12:30", "channel": "voice", "label_en": "Noon voice reminder", "label_zh": "中午语音提醒"},
    {"slot": "19:30", "channel": "voice", "label_en": "Evening voice reminder", "label_zh": "傍晚语音提醒"},
    {"slot": "08:00", "channel": "call", "label_en": "Morning family call", "label_zh": "早晨家属电话"},
    {"slot": "12:30", "channel": "call", "label_en": "Noon family call", "label_zh": "中午家属电话"},
    {"slot": "19:30", "channel": "call", "label_en": "Evening family call", "label_zh": "傍晚家属电话"},
]
# ↓ 策略动作列表：优先使用训练产物中的定义，缺失时用兜底。
POLICY_ACTIONS = Q_MODEL.get("actions") or FALLBACK_ACTIONS
# ↓ 状态定义：0=依从性低，1=中，2=高。
POLICY_STATES = Q_MODEL.get("states") or [
    {"key": "0", "label_en": "Low adherence", "label_zh": "依从性低"},
    {"key": "1", "label_en": "Medium adherence", "label_zh": "依从性中"},
    {"key": "2", "label_en": "High adherence", "label_zh": "依从性高"},
]
# ↓ Q-Learning 实例：这里主要复用它的学习率与折扣因子等超参数。
POLICY = rl.QLearning(n_actions=len(POLICY_ACTIONS))
# ↓ 把训练好的 Q 表读入一个只读基线字典；运行时每个用户在此基线上叠加自己的反馈。
BASE_Q = {}
# ↓ 逐状态整理，保证每个状态都有固定长度的动作价值列表。
for _state in POLICY_STATES:
    # ↓ 模型中的原始值。
    _values = list(Q_MODEL.get("q", {}).get(str(_state["key"]), []))
    # ↓ 长度不足补零，长度超出截断，防止旧模型动作数变化导致索引错误。
    _values = (_values + [0.0] * len(POLICY_ACTIONS))[:len(POLICY_ACTIONS)]
    # ↓ 转浮点并写入基线。
    BASE_Q[str(_state["key"])] = [float(value) for value in _values]

# ↓ 紧急关键词（已含部分方言写法）；命中后强制升级为 SOS，不受分类置信度影响。
EMERGENCY_PATTERNS = [
    "救命", "救命啊", "摔", "跌倒", "跌了", "起不来", "站不起来", "爬不起来",
    "救护车", "急救", "胸口", "喘不上", "呼吸困难", "晕倒", "不省人事", "勿来塞",
    "help", "emergency", "ambulance", "fell", "fall down", "can't breathe", "cannot breathe",
    "chest pain", "unconscious", "call 120",
]

# ↓ 数据库表结构：所有表使用 IF NOT EXISTS，保证重复启动安全。
SCHEMA = """
         -- ↓ 提醒表：用药、复诊等一次性/重复提醒。
         CREATE TABLE IF NOT EXISTS ec_reminders
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title
             TEXT
             NOT
             NULL,          -- 提醒标题（用户输入，通常为药名）
             kind
             TEXT
             NOT
             NULL
             DEFAULT
             'medication',  -- medication / appointment
             time_hhmm
             TEXT
             NOT
             NULL
             DEFAULT
             '08:00',       -- 本地时间 HH:MM
             channel
             TEXT
             NOT
             NULL
             DEFAULT
             'voice',       -- voice / call / screen
             dosage
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 剂量或注意事项
             notes
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 备注
             repeat_days
             TEXT
             NOT
             NULL
             DEFAULT
             'daily',       -- daily / weekly
             active
             INTEGER
             NOT
             NULL
             DEFAULT
             1,             -- 是否启用
             last_ack_at
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最近确认时间（UTC）
             last_ack_date
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 最近确认日期（本地 YYYY-MM-DD）
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             updated_at
             TEXT
             NOT
             NULL           -- 更新时间
         );

-- ↓ 聊天会话表：一次陪聊对应一个会话。
         CREATE TABLE IF NOT EXISTS ec_chat_sessions
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 会话标题（取第一条消息）
             created_at
             TEXT
             NOT
             NULL           -- 创建时间
         );

-- ↓ 聊天消息表：保存用户与助手消息，附带意图、置信度与心情。
         CREATE TABLE IF NOT EXISTS ec_chat_messages
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             session_id
             INTEGER
             NOT
             NULL,          -- 所属会话
             user_id
             INTEGER
             NOT
             NULL,          -- 冗余用户 id，便于按用户统计
             role
             TEXT
             NOT
             NULL,          -- user / assistant
             content
             TEXT
             NOT
             NULL,          -- 消息正文
             intent
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 意图 id（助手消息为空）
             confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 置信度
             mood
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- good / bad / neutral
             meta_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 模糊匹配、来源等附加信息
             created_at
             TEXT
             NOT
             NULL,          -- 创建时间
             FOREIGN
             KEY
         (
             session_id
         ) REFERENCES ec_chat_sessions
         (
             id
         ) ON DELETE CASCADE
             );

-- ↓ SOS 事件表：每一次求助都保留完整记录。
         CREATE TABLE IF NOT EXISTS ec_sos_events
         (
             id
             INTEGER
             PRIMARY
             KEY
             AUTOINCREMENT, -- 主键
             user_id
             INTEGER
             NOT
             NULL,          -- 所属用户
             reason
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 求助原因
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'manual',      -- manual / chat / rule
             status
             TEXT
             NOT
             NULL
             DEFAULT
             'open',        -- open / resolved
             contact_key
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 首选的紧急联系人
             notified_json
             TEXT
             NOT
             NULL
             DEFAULT
             '[]',          -- 被通知的联系人快照
             created_at
             TEXT
             NOT
             NULL,          -- 触发时间
             resolved_at
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 解决时间
             resolution
             TEXT
             NOT
             NULL
             DEFAULT
             ''             -- 解决说明
         );

-- ↓ Q 表反馈覆盖：把运行时学习到的 Q 值按用户持久化，弥补 models 目录只读的限制。
         CREATE TABLE IF NOT EXISTS ec_policy_q
         (
             user_id
             INTEGER
             NOT
             NULL
             DEFAULT
             0,    -- 用户 id，保证不同老人各自学习
             state
             TEXT
             NOT
             NULL, -- 状态键（0/1/2）
             action
             INTEGER
             NOT
             NULL, -- 动作下标
             value
             REAL
             NOT
             NULL, -- 更新后的 Q 值
             updated_at
             TEXT
             NOT
             NULL, -- 更新时间
             PRIMARY
             KEY
         (
             user_id,
             state,
             action
         )
             );

-- ↓ 安全设置表：每个用户一行。
         CREATE TABLE IF NOT EXISTS ec_safety_settings
         (
             user_id
             INTEGER
             PRIMARY
             KEY,     -- 用户 id
             fallback_contact
             TEXT
             NOT
             NULL
             DEFAULT
             'son',   -- 默认联系人 key
             auto_sos
             INTEGER
             NOT
             NULL
             DEFAULT
             0,       -- 聊天中检测到紧急词是否自动发起 SOS
             share_location
             INTEGER
             NOT
             NULL
             DEFAULT
             1,       -- 是否允许共享位置（演示为标记）
             quiet_start
             TEXT
             NOT
             NULL
             DEFAULT
             '22:00', -- 免打扰开始
             quiet_end
             TEXT
             NOT
             NULL
             DEFAULT
             '07:00', -- 免打扰结束
             updated_at
             TEXT
             NOT
             NULL     -- 更新时间
         );

-- ↓ 提醒按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_ec_reminders_user ON ec_reminders(user_id, time_hhmm);
-- ↓ 消息按会话与时间查询。
         CREATE INDEX IF NOT EXISTS idx_ec_messages_session ON ec_chat_messages(session_id, id);
-- ↓ 消息按用户与时间统计。
         CREATE INDEX IF NOT EXISTS idx_ec_messages_user ON ec_chat_messages(user_id, created_at DESC);
-- ↓ SOS 按用户与时间查询。
         CREATE INDEX IF NOT EXISTS idx_ec_sos_user ON ec_sos_events(user_id, created_at DESC); \
         """

# ↓ 中文每日小贴士：corpus.json 是英文知识库，这里补一组中文短句，
#   保证切换中文时“每日总结”不会夹着英文，符合双语要求。
TIPS_ZH = [
    "起床后先坐一会儿再站起来，动作慢一点，头晕就会少很多。",
    "吃药最好固定时间。忘记一次不要加倍补吃，先问问家人或社区护士。",
    "饭后慢慢走十到二十分钟，选熟悉平坦的路，手机带在身边。",
    "心里闷的时候，给家人打个电话，或者开窗听一听外面的声音。",
    "药盒每月检查一次有效期，过期药送到社区医院回收。",
    "睡前把药和温水放在伸手够得到的地方，夜里就不用摸黑找。",
    "一个人在家时，出门前告诉邻居大概什么时候回来。",
    "胸口痛、喘不上气、摔倒起不来，请立刻按红色求助按钮或拨打 120。",
]

# ↓ 快捷指令：前端“陪聊”页的大按钮直接复用，保证中英文一致。
QUICK_COMMANDS = [
    {"key": "med", "text_en": "When should I take my medicine?", "text_zh": "我什么时候吃药？"},
    {"key": "mood_good", "text_en": "I feel happy today.", "text_zh": "我今天很开心。"},
    {"key": "mood_bad", "text_en": "I feel a little down today.", "text_zh": "我今天有点难过。"},
    {"key": "family", "text_en": "Please help me call my son.", "text_zh": "帮我给儿子打电话。"},
    {"key": "meal", "text_en": "I am hungry. What should I eat?", "text_zh": "我饿了，吃点什么好？"},
    {"key": "sleep", "text_en": "I want to sleep now.", "text_zh": "我想睡觉了。"},
]


# =============================================================================
# 二、文本归一化、意图分类与模糊匹配
# =============================================================================

def _build_normalizer(dialect: dict):
    """根据方言映射构造归一化函数（与训练脚本保持完全一致）。

    为什么要“完全一致”：训练时用的特征与推理时不一致是机器学习最常见的线上事故；
    这里把同一套替换规则、语气词清理逻辑复制到后端，注释中明确标注对应关系。
    """
    # ↓ 规范词 → 方言变体。
    lexicon = dialect.get("lexicon", {})
    # ↓ 变体 → 规范词。
    reverse = {}
    # ↓ 遍历词典。
    for canonical, variants in lexicon.items():
        # ↓ 逐个变体登记。
        for variant in variants or []:
            # ↓ 只接受非空字符串。
            if isinstance(variant, str) and variant:
                # ↓ 写入反向表。
                reverse[variant] = canonical
    # ↓ 长变体优先，避免“吃药”被“药”提前替换。
    ordered_variants = sorted(reverse.keys(), key=lambda item: (-len(item), item))
    # ↓ 句首称呼。
    fillers = list(dialect.get("leading_fillers", []))
    # ↓ 句末语气词。
    particles = list(dialect.get("trailing_particles", []))

    def normalize(text: str) -> str:
        """把方言式口语转为规范、干净的文本。"""
        # ↓ 空值防御。
        text = str(text or "")
        # ↓ 英文小写。
        text = text.lower()
        # ↓ 替换方言变体。
        for variant in ordered_variants:
            # ↓ 命中才替换。
            if variant in text:
                # ↓ 改成规范词。
                text = text.replace(variant, reverse[variant])
        # ↓ 只保留中文、英文、数字与下划线。
        text = re.sub(r"[^\u4e00-\u9fa5a-z0-9_]+", " ", text)
        # ↓ 合并空格。
        text = re.sub(r"\s+", " ", text).strip()
        # ↓ 反复删除句首称呼，最多 6 次。
        for _ in range(6):
            # ↓ 本轮是否删除。
            removed = False
            # ↓ 逐个称呼。
            for filler in fillers:
                # ↓ 位于开头才删除。
                if filler and text.startswith(filler):
                    # ↓ 截掉前缀。
                    text = text[len(filler):].strip()
                    # ↓ 标记。
                    removed = True
                    # ↓ 一次只删一个。
                    break
            # ↓ 没删则结束。
            if not removed:
                break
        # ↓ 删除句末语气词，最多 4 个。
        for _ in range(4):
            # ↓ 空串结束。
            if not text:
                break
            # ↓ 最后一个字符是语气词才删。
            if text[-1] in particles:
                # ↓ 截掉。
                text = text[:-1].strip()
            else:
                # ↓ 结束。
                break
        # ↓ 返回。
        return text

    # ↓ 返回归一化函数。
    return normalize


# ↓ 模块级归一化函数：所有分类、模糊匹配、关键词检测共用。
NORMALIZE = _build_normalizer(DIALECT_DATA)


def _tokens(text: str) -> list[str]:
    """分词函数：与训练脚本一致，保留停用词（否定词对意图区分很重要）。"""
    # ↓ 复用平台分词器，产出中文单字 + 二元组 + 英文单词。
    return [token for token in nlp.tokenize(text, remove_stopwords=False) if token]


class NaiveBayesPredictor:
    """运行时朴素贝叶斯推理器：直接读取训练脚本保存的 JSON 权重。

    为什么不在运行时重新训练：
    训练需要合成上千条语料，启动会变慢；把权重固化成 JSON 后，
    推理只需查表累加，毫秒级完成，且 EXE 体积更可控。
    """

    def __init__(self, payload: dict):
        # ↓ 类别顺序。
        self.classes = list(payload.get("classes", []))
        # ↓ 词表。
        self.vocab = list(payload.get("vocab", []))
        # ↓ token → 下标。
        self.vocab_index = {token: index for index, token in enumerate(self.vocab)}
        # ↓ 对数先验。
        self.log_prior = [float(value) for value in payload.get("log_prior", [])]
        # ↓ 对数似然矩阵。
        self.log_likelihood = payload.get("log_likelihood", [])
        # ↓ 是否可用：三类关键字段必须齐全。
        self.ready = bool(self.classes and self.vocab and self.log_prior and self.log_likelihood)

    def predict_proba(self, tokens: list[str]) -> dict:
        """返回每个类别的概率（log-sum-exp 归一化）。"""
        # ↓ 未就绪返回空字典。
        if not self.ready:
            return {}
        # ↓ 以对数先验初始化分数。
        scores = list(self.log_prior)
        # ↓ 统计 token 频次。
        counts = {}
        # ↓ 遍历 token。
        for token in tokens:
            # ↓ 计数。
            counts[token] = counts.get(token, 0) + 1
        # ↓ 逐个 token 累加。
        for token, count in counts.items():
            # ↓ 查词表。
            index = self.vocab_index.get(token)
            # ↓ 未登录词跳过。
            if index is None:
                continue
            # ↓ 逐类别累加 count × log P(t|c)。
            for class_index in range(len(self.classes)):
                # ↓ 防御：模型行长度与词表不一致时跳过。
                if class_index < len(self.log_likelihood) and index < len(self.log_likelihood[class_index]):
                    # ↓ 累加。
                    scores[class_index] += count * float(self.log_likelihood[class_index][index])
        # ↓ 最大值。
        max_score = max(scores)
        # ↓ 指数化。
        exps = [math.exp(score - max_score) for score in scores]
        # ↓ 归一化。
        total = sum(exps) or 1.0
        # ↓ 组装字典。
        return {self.classes[i]: exps[i] / total for i in range(len(self.classes))}


# ↓ 推理器实例。
NB = NaiveBayesPredictor(NB_MODEL)


def _fuzzy_matches(normalized: str, threshold: float = 0.45, top_k: int = 4) -> list[dict]:
    """在全部意图方言说法中做编辑距离模糊匹配。

    为什么要模糊匹配：
    朴素贝叶斯依赖训练中见过的 token；老人临场说法可能多一个字、少一个字，
    编辑距离能把“药喫过嘞”匹配到“药吃过了”，给分类器一个兜底证据。
    """
    # ↓ 结果列表。
    results = []
    # ↓ 空文本直接返回。
    if not normalized:
        return results
    # ↓ 遍历每个意图的每个说法。
    for intent_id, variants in INTENT_VARIANTS.items():
        # ↓ 遍历说法。
        for phrase in variants:
            # ↓ 同样归一化候选，保证比较的是同一空间。
            candidate = NORMALIZE(phrase)
            # ↓ 空候选跳过。
            if not candidate:
                continue
            # ↓ 完全相同直接记为 1.0。
            if candidate == normalized:
                similarity = 1.0
            else:
                # ↓ 最大长度，防止除零。
                length = max(len(normalized), len(candidate), 1)
                # ↓ 相似度 = 1 - 编辑距离 / 最大长度。
                similarity = 1.0 - nlp.levenshtein(normalized, candidate) / length
            # ↓ 低于阈值不保留。
            if similarity < threshold:
                continue
            # ↓ 追加结果。
            results.append({
                "intent": intent_id,
                "intent_label": INTENT_LABELS.get(intent_id, {"en": intent_id, "zh": intent_id}),
                "phrase": phrase,
                "similarity": round(float(similarity), 3),
            })
    # ↓ 按相似度降序。
    results.sort(key=lambda item: -item["similarity"])
    # ↓ 同义说法只保留最高分的前 top_k 个。
    return results[:top_k]


def _emergency_hit(text: str) -> bool:
    """规则引擎：检查是否命中紧急关键词。

    安全优先：规则在统计模型之前运行，可以覆盖任何低置信度分类结果；
    这是养老场景的硬约束，宁可误报也不能漏报。
    """
    # ↓ 归一化文本。
    normalized = NORMALIZE(text)
    # ↓ 原文小写，兼顾英文。
    lowered = str(text or "").lower()
    # ↓ 逐个关键词检查。
    for pattern in EMERGENCY_PATTERNS:
        # ↓ 归一化后命中，或原文小写命中。
        if pattern in normalized or pattern in lowered:
            return True
    # ↓ 未命中。
    return False


def classify_intent(text: str) -> dict:
    """完整意图识别流程：归一化 → 朴素贝叶斯 → 模糊匹配 → 紧急规则。

    返回值包含 intent、confidence、source、fuzzy、emergency，前端据此展示
    “模型判断 + 相似方言说法 + 置信度”，既准确又可解释。
    """
    # ↓ 归一化。
    normalized = NORMALIZE(text)
    # ↓ 分词。
    tokens = _tokens(normalized)
    # ↓ 概率表。
    probs = NB.predict_proba(tokens)
    # ↓ 默认结果。
    intent = "smalltalk"
    # ↓ 默认置信度。
    confidence = 0.0
    # ↓ 判断来源。
    source = "naive_bayes"
    # ↓ 模型可用则取最大概率类别。
    if probs:
        # ↓ 最大类别。
        intent = max(probs, key=probs.get)
        # ↓ 最大概率。
        confidence = float(probs[intent])
    else:
        # ↓ 模型缺失：按关键词计数降级分类。
        best_score = 0
        # ↓ 遍历意图。
        for item in INTENTS:
            # ↓ 命中关键词数量。
            score = sum(1 for keyword in item.get("keywords", []) if keyword and keyword.lower() in normalized)
            # ↓ 更高分则更新。
            if score > best_score:
                # ↓ 更新分数与意图。
                best_score = score
                intent = item.get("id", "smalltalk")
        # ↓ 有命中给 0.5，否则 0.2。
        confidence = 0.5 if best_score else 0.2
        # ↓ 标记来源。
        source = "keyword_fallback"
    # ↓ 模糊匹配。
    fuzzy = _fuzzy_matches(normalized)
    # ↓ 当贝叶斯把握不足且模糊匹配足够相似时，采用模糊结果。
    if confidence < 0.35 and fuzzy and fuzzy[0]["similarity"] >= 0.55:
        # ↓ 采用最相似说法的意图。
        intent = fuzzy[0]["intent"]
        # ↓ 置信度取两者较大值（模糊分数略打折，避免过度自信）。
        confidence = max(confidence, fuzzy[0]["similarity"] * 0.90)
        # ↓ 来源改为模糊匹配。
        source = "fuzzy_match"
    # ↓ 紧急规则优先级最高。
    emergency = _emergency_hit(text)
    # ↓ 命中则强制 SOS。
    if emergency:
        # ↓ 意图。
        intent = "sos"
        # ↓ 置信度至少 0.92。
        confidence = max(confidence, 0.92)
        # ↓ 来源。
        source = "emergency_rule"
    # ↓ 返回结构化结果。
    return {
        "intent": intent,
        "confidence": round(float(confidence), 3),
        "source": source,
        "fuzzy": fuzzy,
        "emergency": emergency,
        "normalized": normalized,
    }


# =============================================================================
# 三、通用数据库辅助函数
# =============================================================================

def _now_local() -> datetime:
    """返回服务器本地时间（提醒按本地时间调度，符合老人直觉）。"""
    # ↓ datetime.now() 不带时区，表示本机时间。
    return datetime.now()


def _now_iso() -> str:
    """返回 UTC ISO 时间，数据库统一使用 UTC，前端负责格式化。"""
    # ↓ 复用平台工具。
    return db.now_iso()


def _today_str() -> str:
    """返回本地日期字符串 YYYY-MM-DD。"""
    # ↓ 格式化。
    return _now_local().strftime("%Y-%m-%d")


def _today_utc_bounds() -> tuple[str, str]:
    """把“本地今天”转换成 UTC 的起止时间字符串。

    为什么需要：数据库统一保存 UTC，而老人关心的是本地日期；
    直接按 UTC 日期 LIKE 查询会在东八区漏掉 00:00-08:00 的消息。
    这里用本地零点的时间戳换算出 UTC 起点，查询更准确。
    """
    # ↓ 本地今天零点。
    start_local = _now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    # ↓ 本地明天零点。
    end_local = start_local + timedelta(days=1)
    # ↓ 转成 UTC ISO 字符串（与 db.now_iso 的格式一致，便于字符串比较）。
    start_iso = datetime.utcfromtimestamp(start_local.timestamp()).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ↓ 结束边界。
    end_iso = datetime.utcfromtimestamp(end_local.timestamp()).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ↓ 返回。
    return start_iso, end_iso


def _parse_hhmm(value: str) -> tuple[int, int] | None:
    """校验并解析 HH:MM；非法返回 None。"""
    # ↓ 正则限制 00:00-23:59。
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(value or "")):
        # ↓ 非法。
        return None
    # ↓ 拆分。
    hour, minute = str(value).split(":")
    # ↓ 返回整数。
    return int(hour), int(minute)


def _bad(message: str, code: int = 400):
    """统一的错误响应。"""
    # ↓ 返回 JSON 与状态码。
    return jsonify({"ok": False, "error": "bad_request", "message": message}), code


def _owned(table: str, row_id: int) -> dict | None:
    """按主键读取一行并校验归属：普通用户只能访问自己的数据，管理员可访问全部。"""
    # ↓ 只允许白名单表名，避免 SQL 注入。
    if table not in ("ec_reminders", "ec_chat_sessions", "ec_sos_events"):
        # ↓ 非法表名。
        return None
    # ↓ 查询。
    row = db.query(f"SELECT * FROM {table} WHERE id = ?", (row_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属不符。
    if int(row.get("user_id", 0)) != int(g.user["id"]):
        # ↓ 返回。
        return None
    # ↓ 返回。
    return row


def _settings_row(user_id: int) -> dict:
    """读取安全设置；不存在时创建默认行并返回。"""
    # ↓ 查询。
    row = db.query("SELECT * FROM ec_safety_settings WHERE user_id = ?", (user_id,), one=True)
    # ↓ 存在则直接返回。
    if row:
        # ↓ 转换为普通字典并补充布尔语义。
        row["auto_sos"] = bool(row.get("auto_sos"))
        # ↓ 共享位置标记。
        row["share_location"] = bool(row.get("share_location"))
        # ↓ 返回。
        return row
    # ↓ 默认值。
    defaults = {
        "user_id": user_id,
        "fallback_contact": "son",
        "auto_sos": 0,
        "share_location": 1,
        "quiet_start": "22:00",
        "quiet_end": "07:00",
        "updated_at": _now_iso(),
    }
    # ↓ 插入（OR IGNORE 防并发重复）。
    db.execute(
        "INSERT OR IGNORE INTO ec_safety_settings(user_id, fallback_contact, auto_sos, share_location, quiet_start, quiet_end, updated_at) VALUES(?,?,?,?,?,?,?)",
        (user_id, defaults["fallback_contact"], defaults["auto_sos"], defaults["share_location"],
         defaults["quiet_start"], defaults["quiet_end"], defaults["updated_at"]),
    )
    # ↓ 返回默认值。
    return {
        "user_id": user_id,
        "fallback_contact": defaults["fallback_contact"],
        "auto_sos": False,
        "share_location": True,
        "quiet_start": defaults["quiet_start"],
        "quiet_end": defaults["quiet_end"],
        "updated_at": defaults["updated_at"],
    }


def _contact_by_key(key: str) -> dict | None:
    """按 key 查找联系人。"""
    # ↓ 遍历。
    for contact in CONTACTS:
        # ↓ 命中。
        if contact.get("key") == key:
            # ↓ 返回。
            return contact
    # ↓ 未找到。
    return None


# =============================================================================
# 四、提醒调度
# =============================================================================

def _reminder_status(row: dict, now: datetime | None = None) -> dict:
    """计算一条提醒今天的状态。

    状态定义：
    - done：今天已确认；
    - missed：计划时间已过去 60 分钟以上；
    - due：距离计划时间 30 分钟以内（含已过 60 分钟以内）；
    - upcoming：还没到时间。
    """
    # ↓ 当前时间。
    now = now or _now_local()
    # ↓ 解析时间，非法时回退 08:00。
    parsed = _parse_hhmm(row.get("time_hhmm")) or (8, 0)
    # ↓ 今天的计划时间。
    scheduled = now.replace(hour=parsed[0], minute=parsed[1], second=0, microsecond=0)
    # ↓ 与计划时间的分钟差（负数表示已过）。
    delta_minutes = int((scheduled - now).total_seconds() // 60)
    # ↓ 今天是否已确认。
    done = str(row.get("last_ack_date", "")) == _today_str()
    # ↓ 初始状态。
    if done:
        # ↓ 已确认。
        status = "done"
    elif delta_minutes < -60:
        # ↓ 超过一小时未确认。
        status = "missed"
    elif delta_minutes <= 30:
        # ↓ 进入提醒窗口。
        status = "due"
    else:
        # ↓ 还没到。
        status = "upcoming"
    # ↓ 返回附加状态字段（不修改数据库行）。
    return {
        "status": status,
        "scheduled_time": scheduled.strftime("%H:%M"),
        "minutes_until": delta_minutes,
        "acknowledged_today": done,
    }


def _reminder_payload(row: dict, now: datetime | None = None) -> dict:
    """把提醒行转换为前端结构。"""
    # ↓ 计算状态。
    status = _reminder_status(row, now)
    # ↓ 合并输出。
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": row["kind"],
        "kind_label": {"medication": {"en": "Medicine", "zh": "用药"},
                       "appointment": {"en": "Appointment", "zh": "预约"}}.get(row["kind"],
                                                                               {"en": row["kind"], "zh": row["kind"]}),
        "time_hhmm": row["time_hhmm"],
        "channel": row["channel"],
        "channel_label": {"voice": {"en": "Voice", "zh": "语音"}, "call": {"en": "Family call", "zh": "家属电话"},
                          "screen": {"en": "Screen", "zh": "屏幕"}}.get(row["channel"],
                                                                        {"en": row["channel"], "zh": row["channel"]}),
        "dosage": row.get("dosage", ""),
        "notes": row.get("notes", ""),
        "repeat_days": row.get("repeat_days", "daily"),
        "active": bool(row.get("active", 1)),
        "last_ack_at": row.get("last_ack_at", ""),
        "last_ack_date": row.get("last_ack_date", ""),
        "status": status["status"],
        "scheduled_time": status["scheduled_time"],
        "minutes_until": status["minutes_until"],
        "acknowledged_today": status["acknowledged_today"],
        "created_at": row.get("created_at", ""),
        "updated_at": row.get("updated_at", ""),
    }


def _user_reminders(user_id: int) -> list[dict]:
    """读取用户全部启用的提醒，按时间排序并附加今日状态。"""
    # ↓ 查询启用提醒。
    rows = db.query(
        "SELECT * FROM ec_reminders WHERE user_id = ? AND active = 1 ORDER BY time_hhmm ASC, id ASC",
        (user_id,),
    )
    # ↓ 当前时间只取一次，保证同一响应内状态一致。
    now = _now_local()
    # ↓ 转换。
    return [_reminder_payload(row, now) for row in rows]


def _adherence(user_id: int) -> dict:
    """计算今天的提醒依从性：已确认条数 / 启用提醒总数。"""
    # ↓ 今日提醒。
    items = _user_reminders(user_id)
    # ↓ 总数。
    total = len(items)
    # ↓ 已确认数。
    done = len([item for item in items if item["status"] == "done"])
    # ↓ 比率；没有提醒时记为 1.0，避免除零。
    rate = done / total if total else 1.0
    # ↓ 状态桶：低于 0.5 为低，低于 0.9 为中，否则高。
    state = "0" if rate < 0.5 else ("1" if rate < 0.9 else "2")
    # ↓ 返回。
    return {"total": total, "done": done, "rate": round(rate, 3), "state": state}


# =============================================================================
# 五、Q-Learning 提醒策略
# =============================================================================

def _policy_values(user_id: int, state_key: str) -> list[float]:
    """读取某个用户在某状态下的动作价值：训练基线 + 用户反馈覆盖。

    为什么按用户隔离：
    每位老人的偏好可能不同，A 的反馈不应改变 B 的建议；因此基线来自模型，
    个人反馈只写入 ec_policy_q 中该用户自己的行。
    """
    # ↓ 从基线复制，避免修改模块级字典。
    values = list(BASE_Q.get(state_key, [0.0] * len(POLICY_ACTIONS)))
    # ↓ 查询该用户在该状态下的覆盖值。
    rows = db.query(
        "SELECT action, value FROM ec_policy_q WHERE user_id = ? AND state = ?",
        (int(user_id), str(state_key)),
    )
    # ↓ 逐行覆盖。
    for row in rows:
        # ↓ 动作下标。
        action = int(row.get("action", 0))
        # ↓ 合法性检查。
        if 0 <= action < len(values):
            # ↓ 覆盖为个人学习值。
            values[action] = float(row.get("value", 0.0))
    # ↓ 返回。
    return values


def _policy_suggestion(user_id: int, state_key: str | None = None) -> dict:
    """返回当前依从性状态下的最佳提醒时间与渠道。"""
    # ↓ 计算依从性。
    adherence = _adherence(user_id)
    # ↓ 允许调用方覆盖状态（用于“如果我更自律会怎样”的演示）。
    state = str(state_key) if state_key is not None else adherence["state"]
    # ↓ 只接受 0/1/2。
    if state not in ("0", "1", "2"):
        # ↓ 回退。
        state = adherence["state"]
    # ↓ 动作价值。
    values = _policy_values(user_id, state)
    # ↓ 最优下标。
    best = max(range(len(values)), key=lambda index: values[index])
    # ↓ 动作定义。
    action = POLICY_ACTIONS[best]
    # ↓ 状态定义。
    state_meta = next((item for item in POLICY_STATES if str(item["key"]) == state),
                      {"label_en": state, "label_zh": state})
    # ↓ 返回结构化建议。
    return {
        "state": state,
        "state_label": {"en": state_meta.get("label_en"), "zh": state_meta.get("label_zh")},
        "adherence": adherence,
        "best_action": best,
        "slot": action.get("slot"),
        "channel": action.get("channel"),
        "label": {"en": action.get("label_en"), "zh": action.get("label_zh")},
        "q_values": [round(float(value), 3) for value in values],
        "actions": POLICY_ACTIONS,
        "states": POLICY_STATES,
        "metrics": Q_META.get("metrics", {}),
        "rationale": {
            "en": "Based on reminders acknowledged so far, the Q-table suggests this time and channel. It updates when you confirm reminders or send feedback.",
            "zh": "根据目前确认提醒的情况，Q 表建议在这个时间、用这个渠道提醒。你每次确认提醒或提交反馈，它都会继续更新。",
        },
    }


def _action_index_for(time_hhmm: str, channel: str) -> int:
    """把“时间 + 渠道”映射为动作下标，用于确认提醒时回馈 Q-Learning。"""
    # ↓ 解析时间。
    parsed = _parse_hhmm(time_hhmm) or (8, 0)
    # ↓ 转成分钟。
    minutes = parsed[0] * 60 + parsed[1]
    # ↓ 三个候选时刻。
    candidates = [8 * 60, 12 * 60 + 30, 19 * 60 + 30]
    # ↓ 找最接近的时段下标。
    slot = min(range(3), key=lambda index: abs(candidates[index] - minutes))
    # ↓ 渠道：语音在前三个，电话在后三个。
    base = 0 if channel != "call" else 3
    # ↓ 返回动作下标。
    return base + slot


def _policy_update(user_id: int, state: str, action: int, reward: float, next_state: str, done: bool = False) -> dict:
    """对某个用户执行一次 Q 更新，并把结果持久化到数据库。"""
    # ↓ 当前状态的动作价值（基线 + 个人覆盖）。
    values = _policy_values(user_id, state)
    # ↓ 当前 Q 值。
    current = float(values[int(action)])
    # ↓ 下一个状态的动作价值。
    next_values = _policy_values(user_id, next_state)
    # ↓ 学习率：优先使用训练元数据中的值，缺失时回退到 QLearning 默认值。
    alpha = float(Q_META.get("metrics", {}).get("alpha", POLICY.alpha))
    # ↓ 折扣因子：同样优先使用训练元数据。
    gamma = float(Q_META.get("metrics", {}).get("gamma", POLICY.gamma))
    # ↓ 目标值：终止状态没有未来收益。
    target = float(reward) + (0.0 if done else gamma * max(next_values))
    # ↓ TD 误差。
    td_error = target - current
    # ↓ 新 Q 值。
    new_value = current + alpha * td_error
    # ↓ 写入该用户自己的覆盖行。
    db.execute(
        "INSERT OR REPLACE INTO ec_policy_q(user_id, state, action, value, updated_at) VALUES(?,?,?,?,?)",
        (int(user_id), str(state), int(action), new_value, _now_iso()),
    )
    # ↓ 返回更新详情。
    return {
        "state": str(state),
        "action": int(action),
        "reward": float(reward),
        "next_state": str(next_state),
        "q_value": round(new_value, 4),
        "td_error": round(float(td_error), 4),
        "epsilon": round(float(Q_META.get("metrics", {}).get("final_epsilon", 0.03)), 4),
    }


# =============================================================================
# 六、SOS 与通知
# =============================================================================

def _notified_contacts(primary_key: str = "") -> list[dict]:
    """构造 SOS 通知名单：首选联系人置顶，其余按优先级排列。"""
    # ↓ 复制联系人列表，避免修改模块级数据。
    ordered = list(CONTACTS)
    # ↓ 有首选联系人则提到最前面。
    if primary_key:
        # ↓ 找到对应联系人。
        primary = _contact_by_key(primary_key)
        # ↓ 存在则重排。
        if primary:
            # ↓ 从原位置移除。
            ordered = [item for item in ordered if item.get("key") != primary_key]
            # ↓ 插到最前。
            ordered.insert(0, primary)
    # ↓ 组装通知快照。
    result = []
    # ↓ 逐联系人。
    for contact in ordered:
        # ↓ 追加。
        result.append({
            "key": contact.get("key"),
            "name_en": contact.get("name_en"),
            "name_zh": contact.get("name_zh"),
            "relation_en": contact.get("relation_en"),
            "relation_zh": contact.get("relation_zh"),
            "phone": contact.get("phone"),
            "role": contact.get("role"),
            "priority": contact.get("priority"),
            "channel": "call" if contact.get("role") == "emergency" else "sms+call",
            "simulated": True,
        })
    # ↓ 返回。
    return result


def _create_sos(user_id: int, reason: str, source: str, primary_key: str = "") -> dict:
    """创建 SOS 事件并写入审计；返回完整事件结构。

    注意：这是一个离线教学原型，不会真的拨号；“通知”以数据库记录与界面提示呈现，
    同时在界面上明确提示“真实紧急情况请直接拨打 120”，避免造成安全误解。
    """
    # ↓ 通知名单。
    notified = _notified_contacts(primary_key)
    # ↓ 写入事件表。
    event_id = db.execute(
        "INSERT INTO ec_sos_events(user_id, reason, source, status, contact_key, notified_json, created_at) VALUES(?,?,?,?,?,?,?)",
        (user_id, (reason or "")[:300], source, "open", primary_key or "", json.dumps(notified, ensure_ascii=False),
         _now_iso()),
    )
    # ↓ 写审计日志。
    db.write_audit("ec.sos_trigger", f"event={event_id} source={source} contacts={len(notified)}")
    # ↓ 读取刚写入的行，保证返回与数据库一致。
    row = db.query("SELECT * FROM ec_sos_events WHERE id = ?", (event_id,), one=True) or {}
    # ↓ 返回事件结构。
    return _sos_payload(row)


def _sos_payload(row: dict) -> dict:
    """把 SOS 行转换为前端结构。"""
    # ↓ 解析通知快照。
    try:
        # ↓ 读取 JSON。
        notified = json.loads(row.get("notified_json") or "[]")
    except Exception:
        # ↓ 损坏时返回空列表。
        notified = []
    # ↓ 返回。
    return {
        "id": row.get("id"),
        "reason": row.get("reason", ""),
        "source": row.get("source", "manual"),
        "status": row.get("status", "open"),
        "contact_key": row.get("contact_key", ""),
        "notified": notified,
        "created_at": row.get("created_at", ""),
        "resolved_at": row.get("resolved_at", ""),
        "resolution": row.get("resolution", ""),
        "guidance": {
            "en": "This is a local prototype. It records and displays the alert; it does not place real phone calls. In a real emergency call 120 immediately.",
            "zh": "这是离线教学原型：它会记录并展示求助信息，但不会真的拨打电话。真实紧急情况请立即拨打 120。",
        },
    }


# =============================================================================
# 七、聊天辅助
# =============================================================================

def _pick_response(intent_id: str, locale: str, text: str) -> str:
    """从意图回复模板中确定性地挑一句，避免同一句话每次变化。"""
    # ↓ 取模板。
    templates = INTENT_RESPONSES.get(intent_id, {})
    # ↓ 按语言取列表。
    choices = templates.get("zh" if locale == "zh" else "en") or templates.get("en") or []
    # ↓ 没有模板则返回通用句。
    if not choices:
        # ↓ 中英文兜底。
        return "我在这儿陪着你。" if locale == "zh" else "I am here with you."
    # ↓ 用字符编码和做种子，保证同一句话得到同一回复，便于测试复现。
    seed = sum(ord(char) for char in str(text or "")) + len(str(text or ""))
    # ↓ 确定性选择。
    index = seed % len(choices)
    # ↓ 返回。
    return choices[index]


def _mood_from(text: str, explicit: str, intent_id: str) -> str:
    """确定心情标签：优先使用前端显式选择，其次情感词典，最后看意图。"""
    # ↓ 显式值合法则直接使用。
    if explicit in ("good", "bad", "neutral"):
        # ↓ 返回。
        return explicit
    # ↓ 意图直接表达心情时优先。
    if intent_id == "mood_good":
        # ↓ 好心情。
        return "good"
    # ↓ 低落。
    if intent_id == "mood_bad":
        # ↓ 坏心情。
        return "bad"
    # ↓ 情感词典分析。
    sentiment = nlp.sentiment_score(text)
    # ↓ 正面。
    if sentiment["label"] == "positive":
        # ↓ 返回。
        return "good"
    # ↓ 负面。
    if sentiment["label"] == "negative":
        # ↓ 返回。
        return "bad"
    # ↓ 中性。
    return "neutral"


def _ensure_session(user_id: int, session_id: int | None, first_text: str) -> dict:
    """获取或创建聊天会话。"""
    # ↓ 传入了会话 id 且归属正确则复用。
    if session_id:
        # ↓ 查询归属。
        row = _owned("ec_chat_sessions", int(session_id))
        # ↓ 找到则返回。
        if row:
            # ↓ 返回。
            return row
    # ↓ 创建新会话，标题取第一条消息前 40 个字符。
    title = (first_text or "Conversation")[:40]
    # ↓ 插入。
    new_id = db.execute(
        "INSERT INTO ec_chat_sessions(user_id, title, created_at) VALUES(?,?,?)",
        (user_id, title, _now_iso()),
    )
    # ↓ 读回。
    row = db.query("SELECT * FROM ec_chat_sessions WHERE id = ?", (new_id,), one=True) or {}
    # ↓ 返回。
    return row


def _safety_snapshot(user_id: int) -> dict:
    """构造陪聊页的安全面板数据：打开中的 SOS、联系人数量、依从性。"""
    # ↓ 打开中的 SOS 数量。
    open_count = db.query(
        "SELECT COUNT(*) AS c FROM ec_sos_events WHERE user_id = ? AND status = 'open'",
        (user_id,),
        one=True,
    )
    # ↓ 最近一次 SOS。
    last = db.query(
        "SELECT * FROM ec_sos_events WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (user_id,),
        one=True,
    )
    # ↓ 依从性。
    adherence = _adherence(user_id)
    # ↓ 设置。
    settings = _settings_row(user_id)
    # ↓ 返回。
    return {
        "open_sos": int(open_count["c"]) if open_count else 0,
        "last_sos": _sos_payload(last) if last else None,
        "contacts": len(CONTACTS),
        "adherence": adherence,
        "fallback_contact": settings.get("fallback_contact"),
        "auto_sos": settings.get("auto_sos"),
    }


# =============================================================================
# 八、种 子 数 据
# =============================================================================

def seed(conn) -> None:
    """创建业务表并写入演示数据（幂等：只在表为空时插入）。"""
    # ↓ 执行建表脚本。
    conn.executescript(SCHEMA)
    # ↓ 提交建表。
    conn.commit()
    # ↓ 找到 demo 用户 id。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 找不到就只建表，不写演示数据。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 演示用户 id。
    demo_id = int(demo[0])
    # ↓ 如果提醒表为空则导入模板。
    reminder_count = conn.execute("SELECT COUNT(*) FROM ec_reminders").fetchone()[0]
    # ↓ 空表才导入。
    if reminder_count == 0:
        # ↓ 遍历模板。
        for item in SCHEDULE_DATA.get("schedules", []):
            # ↓ 插入提醒。
            conn.execute(
                "INSERT INTO ec_reminders(user_id, title, kind, time_hhmm, channel, dosage, notes, repeat_days, active, last_ack_at, last_ack_date, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,1,'','',?,?)",
                (
                    demo_id,
                    item.get("title_en") or item.get("title_zh") or "Reminder",
                    item.get("kind", "medication"),
                    item.get("time_hhmm", "08:00"),
                    item.get("channel", "voice"),
                    item.get("dosage_en") or item.get("dosage_zh") or "",
                    item.get("notes_en") or item.get("notes_zh") or "",
                    item.get("repeat_days", "daily"),
                    db.now_iso(),
                    db.now_iso(),
                ),
            )
    # ↓ 如果会话表为空则创建一条演示对话。
    session_count = conn.execute("SELECT COUNT(*) FROM ec_chat_sessions").fetchone()[0]
    # ↓ 空表才创建。
    if session_count == 0:
        # ↓ 插入会话。
        cur = conn.execute(
            "INSERT INTO ec_chat_sessions(user_id, title, created_at) VALUES(?,?,?)",
            (demo_id, "Good morning check-in", db.now_iso()),
        )
        # ↓ 会话 id。
        session_id = cur.lastrowid
        # ↓ 插入用户消息（心情很好）。
        conn.execute(
            "INSERT INTO ec_chat_messages(session_id, user_id, role, content, intent, confidence, mood, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (session_id, demo_id, "user", "Good morning! I slept well and feel happy.", "mood_good", 0.93, "good", "{}",
             db.now_iso()),
        )
        # ↓ 插入助手回复。
        conn.execute(
            "INSERT INTO ec_chat_messages(session_id, user_id, role, content, intent, confidence, mood, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (session_id, demo_id, "assistant",
             "Good morning! I am glad you slept well. Would you like to check today's medicine?", "", 0, "", "{}",
             db.now_iso()),
        )
    # ↓ 如果 SOS 表为空则插入一条已解决的演示事件。
    sos_count = conn.execute("SELECT COUNT(*) FROM ec_sos_events").fetchone()[0]
    # ↓ 空表才插入。
    if sos_count == 0:
        # ↓ 通知快照。
        notified = _notified_contacts("son")
        # ↓ 插入事件。
        conn.execute(
            "INSERT INTO ec_sos_events(user_id, reason, source, status, contact_key, notified_json, created_at, resolved_at, resolution) VALUES(?,?,?,?,?,?,?,?,?)",
            (demo_id, "Demo: felt dizzy after standing up", "manual", "resolved", "son",
             json.dumps(notified, ensure_ascii=False), db.now_iso(), db.now_iso(),
             "Family called back; blood pressure was normal."),
        )
    # ↓ 确保演示用户有安全设置。
    conn.execute(
        "INSERT OR IGNORE INTO ec_safety_settings(user_id, fallback_contact, auto_sos, share_location, quiet_start, quiet_end, updated_at) VALUES(?,?,?,?,?,?,?)",
        (demo_id, "son", 0, 1, "22:00", "07:00", db.now_iso()),
    )
    # ↓ 提交所有演示数据。
    conn.commit()


# =============================================================================
# 九、接口：陪聊与意图
# =============================================================================

@bp.get("/chat/quick")
@login_required
def chat_quick():
    """返回快捷指令列表（陪聊页的大按钮）。"""
    # ↓ 直接返回静态列表。
    return jsonify({"ok": True, "items": QUICK_COMMANDS})


@bp.post("/chat")
@login_required
def chat():
    """陪聊核心接口：意图识别、模糊匹配、回复、心情、可选自动 SOS。"""
    # ↓ 解析请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 用户消息。
    message = str(data.get("message", "")).strip()
    # ↓ 消息不能为空。
    if not message:
        # ↓ 返回错误。
        return _bad("Please say something first. / 请先说一句话。")
    # ↓ 限制长度，避免超长文本拖慢编辑距离计算。
    message = message[:400]
    # ↓ 语言。
    locale = "zh" if str(data.get("locale", "en")).lower().startswith("zh") else "en"
    # ↓ 会话 id（可为空）。
    session_id = data.get("session_id") or None
    # ↓ 显式心情。
    explicit_mood = str(data.get("mood", "")).strip()
    # ↓ 意图识别。
    prediction = classify_intent(message)
    # ↓ 意图 id。
    intent = prediction["intent"]
    # ↓ 置信度。
    confidence = prediction["confidence"]
    # ↓ 心情。
    mood = _mood_from(message, explicit_mood, intent)
    # ↓ 确保会话存在。
    session = _ensure_session(int(g.user["id"]), session_id, message)
    # ↓ 会话 id。
    session_id = int(session.get("id", 0))
    # ↓ 写入用户消息。
    db.execute(
        "INSERT INTO ec_chat_messages(session_id, user_id, role, content, intent, confidence, mood, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (session_id, int(g.user["id"]), "user", message, intent, float(confidence), mood, json.dumps(
            {"source": prediction["source"], "fuzzy": prediction["fuzzy"], "emergency": prediction["emergency"]},
            ensure_ascii=False), _now_iso()),
    )
    # ↓ 是否需要创建 SOS：仅当命中紧急规则且用户开启自动求助。
    settings = _settings_row(int(g.user["id"]))
    # ↓ 自动求助标记。
    sos_event = None
    # ↓ 条件：紧急 + 开启自动求助。
    if prediction["emergency"] and settings.get("auto_sos"):
        # ↓ 创建 SOS 事件。
        sos_event = _create_sos(int(g.user["id"]), message, "chat", settings.get("fallback_contact", ""))
    # ↓ 选择回复。
    reply = _pick_response(intent, locale, message)
    # ↓ 低置信度且不是紧急情况时，补充澄清句与离线知识检索结果。
    if confidence < 0.30 and not prediction["emergency"]:
        # ↓ 澄清句。
        clarify = "我没太听清，可以再说一遍吗？你也可以点下面的大按钮。" if locale == "zh" else "I am not sure I understood. Could you say it again, or tap one of the big buttons below?"
        # ↓ 用离线检索找一条可能相关的知识。
        try:
            # ↓ 检索。
            hit = llm.get_engine("elder_care", ["corpus.json"]).retrieve(message, k=1)
        except Exception:
            # ↓ 失败不影响主流程。
            hit = []
        # ↓ 有结果则追加一句简短建议。
        if hit:
            # ↓ 追加。
            reply = clarify + " " + hit[0]["text"][:160]
        else:
            # ↓ 只用澄清句。
            reply = clarify
    # ↓ 紧急情况下强调安全动作。
    if prediction["emergency"]:
        # ↓ 有自动 SOS 则说明已通知。
        if sos_event:
            # ↓ 被通知者姓名。
            names = ", ".join(
                (item.get("name_zh") if locale == "zh" else item.get("name_en")) or item.get("name_en", "") for item in
                sos_event["notified"][:4])
            # ↓ 追加提示。
            reply += (" 我已把求助记录发给：" if locale == "zh" else " I sent the alert record to: ") + names + (
                "。" if locale == "zh" else ".")
        else:
            # ↓ 未开启自动求助：提示按红色按钮。
            reply += " 请马上按屏幕上的红色求助按钮，或直接拨打 120。" if locale == "zh" else " Please press the red emergency button now, or call 120 directly."
    # ↓ 写入助手回复。
    db.execute(
        "INSERT INTO ec_chat_messages(session_id, user_id, role, content, intent, confidence, mood, meta_json, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (session_id, int(g.user["id"]), "assistant", reply, "", 0, "",
         json.dumps({"reply_to": intent}, ensure_ascii=False), _now_iso()),
    )
    # ↓ 写审计：聊天频率很高，只记录意图与是否紧急，不记录完整原文，保护隐私。
    db.write_audit("ec.chat", f"intent={intent} confidence={confidence} emergency={int(prediction['emergency'])}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "session_id": session_id,
        "message": message,
        "reply": reply,
        "intent": intent,
        "intent_label": INTENT_LABELS.get(intent, {"en": intent, "zh": intent}),
        "confidence": confidence,
        "source": prediction["source"],
        "fuzzy": prediction["fuzzy"],
        "mood": mood,
        "emergency": bool(prediction["emergency"]),
        "sos": sos_event,
        "safety": _safety_snapshot(int(g.user["id"])),
        "quick": QUICK_COMMANDS,
    })


@bp.post("/classify")
@login_required
def classify_only():
    """仅做意图识别，不写聊天记录；供“方法与说明”页做在线小实验。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 文本。
    text = str(data.get("text", "")).strip()
    # ↓ 空文本。
    if not text:
        # ↓ 错误。
        return _bad("Please enter a sentence. / 请输入一句话。")
    # ↓ 语言。
    locale = "zh" if str(data.get("locale", "en")).lower().startswith("zh") else "en"
    # ↓ 识别。
    prediction = classify_intent(text[:400])
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "text": text[:400],
        "normalized": prediction["normalized"],
        "intent": prediction["intent"],
        "intent_label": INTENT_LABELS.get(prediction["intent"],
                                          {"en": prediction["intent"], "zh": prediction["intent"]}),
        "confidence": prediction["confidence"],
        "source": prediction["source"],
        "fuzzy": prediction["fuzzy"],
        "emergency": prediction["emergency"],
        "reply": _pick_response(prediction["intent"], locale, text),
    })


@bp.get("/chat/sessions")
@login_required
def chat_sessions():
    """返回当前用户的最近会话列表。"""
    # ↓ 管理员可看全部，普通用户只看自己。
    if g.user["role"] == "admin":
        # ↓ 查询全部。
        rows = db.query("SELECT * FROM ec_chat_sessions ORDER BY id DESC LIMIT 30")
    else:
        # ↓ 查询自己的。
        rows = db.query("SELECT * FROM ec_chat_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 30",
                        (int(g.user["id"]),))
    # ↓ 补充最后一条消息与消息数量。
    items = []
    # ↓ 遍历会话。
    for row in rows:
        # ↓ 最后一条消息。
        last = db.query(
            "SELECT content, role, created_at FROM ec_chat_messages WHERE session_id = ? ORDER BY id DESC LIMIT 1",
            (row["id"],), one=True)
        # ↓ 消息数量。
        count = db.query("SELECT COUNT(*) AS c FROM ec_chat_messages WHERE session_id = ?", (row["id"],), one=True)
        # ↓ 组装。
        items.append({
            "id": row["id"],
            "title": row["title"],
            "created_at": row["created_at"],
            "messages": int(count["c"]) if count else 0,
            "last_message": last or None,
        })
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/chat/sessions/<int:session_id>")
@login_required
def chat_session_detail(session_id: int):
    """返回一个会话的全部消息（含归属校验）。"""
    # ↓ 校验归属。
    row = _owned("ec_chat_sessions", session_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 查询消息。
    messages = db.query("SELECT * FROM ec_chat_messages WHERE session_id = ? ORDER BY id ASC", (session_id,))
    # ↓ 返回。
    return jsonify({"ok": True, "session": {"id": row["id"], "title": row["title"], "created_at": row["created_at"]},
                    "messages": messages})


@bp.post("/chat/sessions/<int:session_id>/delete")
@login_required
def chat_session_delete(session_id: int):
    """删除会话及其消息（前端使用 POST 以兼容简单请求封装）。"""
    # ↓ 校验归属。
    row = _owned("ec_chat_sessions", session_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Session not found."}), 404
    # ↓ 先删消息，再删会话，避免外键级联在某些 SQLite 配置下未启用。
    db.execute("DELETE FROM ec_chat_messages WHERE session_id = ?", (session_id,))
    # ↓ 删除会话。
    db.execute("DELETE FROM ec_chat_sessions WHERE id = ?", (session_id,))
    # ↓ 审计。
    db.write_audit("ec.chat_delete", f"session={session_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


# =============================================================================
# 十、接口：提醒
# =============================================================================

@bp.get("/reminders")
@login_required
def reminders_list():
    """今日提醒列表与摘要。"""
    # ↓ 读取提醒。
    items = _user_reminders(int(g.user["id"]))
    # ↓ 统计。
    summary = {
        "total": len(items),
        "done": len([item for item in items if item["status"] == "done"]),
        "due": len([item for item in items if item["status"] == "due"]),
        "missed": len([item for item in items if item["status"] == "missed"]),
        "upcoming": len([item for item in items if item["status"] == "upcoming"]),
    }
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "summary": summary, "today": _today_str()})


@bp.post("/reminders")
@login_required
def reminder_create():
    """创建提醒。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 标题。
    title = str(data.get("title", "")).strip()
    # ↓ 标题必填。
    if not title:
        # ↓ 错误。
        return _bad("A reminder title is required. / 请填写提醒标题。")
    # ↓ 时间校验。
    if not _parse_hhmm(data.get("time_hhmm", "")):
        # ↓ 错误。
        return _bad("Time must be HH:MM, for example 08:00. / 时间格式必须是 HH:MM。")
    # ↓ 类型白名单。
    kind = str(data.get("kind", "medication"))
    # ↓ 非法回退。
    if kind not in ("medication", "appointment"):
        # ↓ 回退。
        kind = "medication"
    # ↓ 渠道白名单。
    channel = str(data.get("channel", "voice"))
    # ↓ 非法回退。
    if channel not in ("voice", "call", "screen"):
        # ↓ 回退。
        channel = "voice"
    # ↓ 插入。
    reminder_id = db.execute(
        "INSERT INTO ec_reminders(user_id, title, kind, time_hhmm, channel, dosage, notes, repeat_days, active, last_ack_at, last_ack_date, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,1,'','',?,?)",
        (
            int(g.user["id"]),
            title[:120],
            kind,
            data.get("time_hhmm"),
            channel,
            str(data.get("dosage", ""))[:200],
            str(data.get("notes", ""))[:500],
            str(data.get("repeat_days", "daily"))[:20],
            _now_iso(),
            _now_iso(),
        ),
    )
    # ↓ 审计。
    db.write_audit("ec.reminder_create", f"id={reminder_id} title={title[:60]}")
    # ↓ 读回。
    row = db.query("SELECT * FROM ec_reminders WHERE id = ?", (reminder_id,), one=True) or {}
    # ↓ 返回。
    return jsonify({"ok": True, "item": _reminder_payload(row)})


@bp.patch("/reminders/<int:reminder_id>")
@login_required
def reminder_update(reminder_id: int):
    """更新提醒的任意字段（只更新请求中出现的字段）。"""
    # ↓ 校验归属。
    row = _owned("ec_reminders", reminder_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Reminder not found."}), 404
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 收集要更新的字段。
    fields = []
    # ↓ 参数。
    values = []
    # ↓ 标题。
    if "title" in data:
        # ↓ 去空格。
        title = str(data.get("title", "")).strip()
        # ↓ 必填。
        if not title:
            # ↓ 错误。
            return _bad("Title cannot be empty. / 标题不能为空。")
        # ↓ 追加。
        fields.append("title = ?")
        # ↓ 值。
        values.append(title[:120])
    # ↓ 时间。
    if "time_hhmm" in data:
        # ↓ 校验。
        if not _parse_hhmm(data.get("time_hhmm", "")):
            # ↓ 错误。
            return _bad("Time must be HH:MM. / 时间格式必须是 HH:MM。")
        # ↓ 追加。
        fields.append("time_hhmm = ?")
        # ↓ 值。
        values.append(data.get("time_hhmm"))
    # ↓ 类型。
    if "kind" in data and str(data.get("kind")) in ("medication", "appointment"):
        # ↓ 追加。
        fields.append("kind = ?")
        # ↓ 值。
        values.append(str(data.get("kind")))
    # ↓ 渠道。
    if "channel" in data and str(data.get("channel")) in ("voice", "call", "screen"):
        # ↓ 追加。
        fields.append("channel = ?")
        # ↓ 值。
        values.append(str(data.get("channel")))
    # ↓ 剂量。
    if "dosage" in data:
        # ↓ 追加。
        fields.append("dosage = ?")
        # ↓ 值。
        values.append(str(data.get("dosage", ""))[:200])
    # ↓ 备注。
    if "notes" in data:
        # ↓ 追加。
        fields.append("notes = ?")
        # ↓ 值。
        values.append(str(data.get("notes", ""))[:500])
    # ↓ 重复规则。
    if "repeat_days" in data:
        # ↓ 追加。
        fields.append("repeat_days = ?")
        # ↓ 值。
        values.append(str(data.get("repeat_days", "daily"))[:20])
    # ↓ 是否启用。
    if "active" in data:
        # ↓ 追加。
        fields.append("active = ?")
        # ↓ 值。
        values.append(1 if data.get("active") else 0)
    # ↓ 没有可更新字段。
    if not fields:
        # ↓ 返回当前值。
        return jsonify({"ok": True, "item": _reminder_payload(row)})
    # ↓ 更新时间。
    fields.append("updated_at = ?")
    # ↓ 值。
    values.append(_now_iso())
    # ↓ 参数末尾追加主键。
    values.append(reminder_id)
    # ↓ 执行更新。
    db.execute(f"UPDATE ec_reminders SET {', '.join(fields)} WHERE id = ?", tuple(values))
    # ↓ 审计。
    db.write_audit("ec.reminder_update", f"id={reminder_id} fields={len(fields) - 1}")
    # ↓ 读回。
    new_row = db.query("SELECT * FROM ec_reminders WHERE id = ?", (reminder_id,), one=True) or {}
    # ↓ 返回。
    return jsonify({"ok": True, "item": _reminder_payload(new_row)})


@bp.delete("/reminders/<int:reminder_id>")
@login_required
def reminder_delete(reminder_id: int):
    """删除提醒。"""
    # ↓ 校验归属。
    row = _owned("ec_reminders", reminder_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Reminder not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM ec_reminders WHERE id = ?", (reminder_id,))
    # ↓ 审计。
    db.write_audit("ec.reminder_delete", f"id={reminder_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/reminders/due")
@login_required
def reminders_due():
    """返回当前到期或已错过的提醒（用于陪聊页与提醒页顶部提示）。"""
    # ↓ 全部提醒。
    items = _user_reminders(int(g.user["id"]))
    # ↓ 过滤到期/错过。
    due = [item for item in items if item["status"] in ("due", "missed")]
    # ↓ 返回。
    return jsonify({"ok": True, "items": due, "count": len(due), "now": _now_local().strftime("%H:%M")})


@bp.post("/reminders/<int:reminder_id>/ack")
@login_required
def reminder_ack(reminder_id: int):
    """确认提醒：标记今天已完成，并把这次成功反馈给 Q-Learning。"""
    # ↓ 校验归属。
    row = _owned("ec_reminders", reminder_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Reminder not found."}), 404
    # ↓ 当前时间。
    now = _now_local()
    # ↓ 更新确认时间与日期。
    db.execute(
        "UPDATE ec_reminders SET last_ack_at = ?, last_ack_date = ?, updated_at = ? WHERE id = ?",
        (_now_iso(), now.strftime("%Y-%m-%d"), _now_iso(), reminder_id),
    )
    # ↓ 计算更新前的依从性状态。
    adherence = _adherence(int(g.user["id"]))
    # ↓ 把本次提醒映射成动作。
    action = _action_index_for(row.get("time_hhmm", "08:00"), row.get("channel", "voice"))
    # ↓ 成功确认给 +1 奖励，下一个状态提升一级（最高 2）。
    next_state = str(min(2, int(adherence["state"]) + 1))
    # ↓ 执行 Q 更新（按当前用户隔离）。
    update = _policy_update(int(g.user["id"]), adherence["state"], action, 1.0, next_state, False)
    # ↓ 审计。
    db.write_audit("ec.reminder_ack", f"id={reminder_id} action={action} state={adherence['state']}")
    # ↓ 读回。
    new_row = db.query("SELECT * FROM ec_reminders WHERE id = ?", (reminder_id,), one=True) or {}
    # ↓ 返回。
    return jsonify({"ok": True, "item": _reminder_payload(new_row), "policy_update": update,
                    "suggestion": _policy_suggestion(int(g.user["id"]))})


# =============================================================================
# 十一、接口：SOS
# =============================================================================

@bp.post("/sos")
@login_required
def sos_trigger():
    """触发 SOS：先落库、再构造通知名单、写审计。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 原因。
    reason = str(data.get("reason", "")).strip() or "Manual emergency call for help"
    # ↓ 来源。
    source = str(data.get("source", "manual"))
    # ↓ 来源白名单。
    if source not in ("manual", "chat", "rule"):
        # ↓ 回退。
        source = "manual"
    # ↓ 首选联系人：请求指定，否则用安全设置里的默认联系人。
    primary = str(data.get("contact_key", "")).strip()
    # ↓ 如果没有指定则读取设置。
    if not primary:
        # ↓ 设置。
        primary = str(_settings_row(int(g.user["id"])).get("fallback_contact", "son"))
    # ↓ 创建事件。
    event = _create_sos(int(g.user["id"]), reason, source, primary)
    # ↓ 返回事件与联系人。
    return jsonify({"ok": True, "event": event, "contacts": CONTACTS, "safety": _safety_snapshot(int(g.user["id"]))})


@bp.get("/sos")
@login_required
def sos_list():
    """SOS 历史列表。"""
    # ↓ 管理员可查看全部，普通用户只看自己的。
    if g.user["role"] == "admin":
        # ↓ 查询全部，并带用户名。
        rows = db.query(
            "SELECT s.*, u.username AS username FROM ec_sos_events s LEFT JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 100"
        )
    else:
        # ↓ 查询自己的。
        rows = db.query("SELECT * FROM ec_sos_events WHERE user_id = ? ORDER BY id DESC LIMIT 100",
                        (int(g.user["id"]),))
    # ↓ 转换。
    items = []
    # ↓ 遍历。
    for row in rows:
        # ↓ 转结构。
        payload = _sos_payload(row)
        # ↓ 管理员视角补充用户名。
        if row.get("username"):
            # ↓ 补充。
            payload["username"] = row.get("username")
        # ↓ 追加。
        items.append(payload)
    # ↓ 打开中的数量。
    open_count = len([item for item in items if item["status"] == "open"])
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "open_count": open_count})


@bp.post("/sos/<int:event_id>/resolve")
@login_required
def sos_resolve(event_id: int):
    """解决 SOS 事件：记录解决说明与时间。"""
    # ↓ 校验归属。
    row = _owned("ec_sos_events", event_id)
    # ↓ 不存在。
    if not row:
        # ↓ 404。
        return jsonify({"ok": False, "error": "not_found", "message": "SOS event not found."}), 404
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 解决说明。
    resolution = str(data.get("resolution", "")).strip()[:300] or "Marked safe by user"
    # ↓ 更新。
    db.execute(
        "UPDATE ec_sos_events SET status = 'resolved', resolved_at = ?, resolution = ? WHERE id = ?",
        (_now_iso(), resolution, event_id),
    )
    # ↓ 审计。
    db.write_audit("ec.sos_resolve", f"event={event_id}")
    # ↓ 读回。
    new_row = db.query("SELECT * FROM ec_sos_events WHERE id = ?", (event_id,), one=True) or {}
    # ↓ 返回。
    return jsonify({"ok": True, "event": _sos_payload(new_row), "safety": _safety_snapshot(int(g.user["id"]))})


# =============================================================================
# 十二、接口：联系人、设置、策略、日报、统计、模型、管理端
# =============================================================================

@bp.get("/contacts")
@login_required
def contacts_list():
    """联系人列表（含默认联系人标记）。"""
    # ↓ 读取设置。
    settings = _settings_row(int(g.user["id"]))
    # ↓ 复制联系人并标记默认。
    items = []
    # ↓ 遍历。
    for contact in CONTACTS:
        # ↓ 复制。
        item = dict(contact)
        # ↓ 是否为默认联系人。
        item["is_fallback"] = contact.get("key") == settings.get("fallback_contact")
        # ↓ 追加。
        items.append(item)
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/settings")
@login_required
def settings_get():
    """读取安全设置。"""
    # ↓ 读取并返回。
    return jsonify({"ok": True, "settings": _settings_row(int(g.user["id"]))})


@bp.patch("/settings")
@login_required
def settings_update():
    """更新安全设置。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 当前设置。
    current = _settings_row(int(g.user["id"]))
    # ↓ 默认联系人。
    fallback = str(data.get("fallback_contact", current.get("fallback_contact", "son")))
    # ↓ 必须存在于联系人表。
    if not _contact_by_key(fallback):
        # ↓ 错误。
        return _bad("Unknown contact. / 联系人不存在。")
    # ↓ 自动求助。
    auto_sos = 1 if data.get("auto_sos", current.get("auto_sos")) else 0
    # ↓ 共享位置。
    share_location = 1 if data.get("share_location", current.get("share_location")) else 0
    # ↓ 免打扰开始。
    quiet_start = str(data.get("quiet_start", current.get("quiet_start", "22:00")))
    # ↓ 免打扰结束。
    quiet_end = str(data.get("quiet_end", current.get("quiet_end", "07:00")))
    # ↓ 时间格式校验。
    if not _parse_hhmm(quiet_start) or not _parse_hhmm(quiet_end):
        # ↓ 错误。
        return _bad("Quiet hours must use HH:MM. / 免打扰时间格式必须是 HH:MM。")
    # ↓ 更新（UPSERT）。
    db.execute(
        "INSERT OR REPLACE INTO ec_safety_settings(user_id, fallback_contact, auto_sos, share_location, quiet_start, quiet_end, updated_at) VALUES(?,?,?,?,?,?,?)",
        (int(g.user["id"]), fallback, auto_sos, share_location, quiet_start, quiet_end, _now_iso()),
    )
    # ↓ 审计。
    db.write_audit("ec.settings_update", f"auto_sos={auto_sos} fallback={fallback}")
    # ↓ 返回最新设置。
    return jsonify({"ok": True, "settings": _settings_row(int(g.user["id"]))})


@bp.get("/policy/suggestion")
@login_required
def policy_suggestion():
    """返回 Q-Learning 的提醒策略建议。"""
    # ↓ 可选状态覆盖。
    state = request.args.get("state")
    # ↓ 返回。
    return jsonify({"ok": True, "suggestion": _policy_suggestion(int(g.user["id"]), state)})


@bp.post("/policy/update")
@login_required
def policy_update_api():
    """提交一次模拟反馈，更新 Q 表。"""
    # ↓ 请求体。
    data = request.get_json(silent=True) or {}
    # ↓ 状态。
    state = str(data.get("state", "1"))
    # ↓ 只接受 0/1/2。
    if state not in ("0", "1", "2"):
        # ↓ 错误。
        return _bad("State must be 0, 1 or 2. / 状态必须是 0、1 或 2。")
    # ↓ 动作。
    try:
        # ↓ 转整数。
        action = int(data.get("action", 0))
    except (TypeError, ValueError):
        # ↓ 错误。
        return _bad("Action must be an integer. / 动作必须是整数。")
    # ↓ 范围校验。
    if not 0 <= action < len(POLICY_ACTIONS):
        # ↓ 错误。
        return _bad("Action is out of range. / 动作超出范围。")
    # ↓ 奖励。
    try:
        # ↓ 转浮点。
        reward = float(data.get("reward", 0.0))
    except (TypeError, ValueError):
        # ↓ 错误。
        return _bad("Reward must be a number. / 奖励必须是数字。")
    # ↓ 下一个状态。
    next_state = str(data.get("next_state", state))
    # ↓ 合法化。
    if next_state not in ("0", "1", "2"):
        # ↓ 回退。
        next_state = state
    # ↓ 更新（按当前用户隔离）。
    result = _policy_update(int(g.user["id"]), state, action, reward, next_state, bool(data.get("done", False)))
    # ↓ 审计。
    db.write_audit("ec.policy_update", f"state={state} action={action} reward={reward}")
    # ↓ 返回。
    return jsonify({"ok": True, "update": result, "suggestion": _policy_suggestion(int(g.user["id"]), next_state)})


@bp.get("/summary/daily")
@login_required
def daily_summary():
    """每日总结：提醒、陪聊、心情、SOS 与策略建议。"""
    # ↓ 用户 id。
    user_id = int(g.user["id"])
    # ↓ 今日提醒。
    reminders = _user_reminders(user_id)
    # ↓ 依从性。
    adherence = _adherence(user_id)
    # ↓ 今日消息统计：把本地今天换算成 UTC 区间，避免东八区跨日漏算。
    today_prefix = _today_str()
    # ↓ 本地今天对应的 UTC 起止时间。
    day_start, day_end = _today_utc_bounds()
    # ↓ 用户消息。
    user_messages = db.query(
        "SELECT * FROM ec_chat_messages WHERE user_id = ? AND role = 'user' AND created_at >= ? AND created_at < ? ORDER BY id DESC",
        (user_id, day_start, day_end),
    )
    # ↓ 心情计数。
    moods = {"good": 0, "bad": 0, "neutral": 0}
    # ↓ 遍历消息。
    for message in user_messages:
        # ↓ 心情字段。
        mood = message.get("mood") or "neutral"
        # ↓ 计数。
        if mood in moods:
            # ↓ 累加。
            moods[mood] += 1
    # ↓ 最近一次心情。
    latest_mood = user_messages[0].get("mood") if user_messages else ""
    # ↓ 打开中的 SOS。
    open_sos = db.query(
        "SELECT COUNT(*) AS c FROM ec_sos_events WHERE user_id = ? AND status = 'open'",
        (user_id,),
        one=True,
    )
    # ↓ 最近 SOS。
    last_sos = db.query(
        "SELECT * FROM ec_sos_events WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (user_id,),
        one=True,
    )
    # ↓ 下一个提醒（状态为 due 或 upcoming，取分钟差最小）。
    candidates = [item for item in reminders if item["status"] in ("due", "upcoming")]
    # ↓ 排序。
    candidates.sort(key=lambda item: item["minutes_until"])
    # ↓ 下一个。
    next_reminder = candidates[0] if candidates else None
    # ↓ 安全状态。
    if open_sos and int(open_sos["c"]) > 0:
        # ↓ 有未处理求助。
        safety_status = "danger"
    elif any(item["status"] == "missed" for item in reminders):
        # ↓ 有漏服。
        safety_status = "warning"
    else:
        # ↓ 正常。
        safety_status = "ok"
    # ↓ 时段问候。
    hour = _now_local().hour
    # ↓ 问候 key。
    greeting = "morning" if hour < 11 else ("noon" if hour < 14 else ("afternoon" if hour < 18 else "evening"))
    # ↓ 今日小贴士索引。
    tip_index = int(_now_local().strftime("%j")) % max(1, len(CORPUS_DOCS) if CORPUS_DOCS else 1)
    # ↓ 英文贴士。
    tip_en = CORPUS_DOCS[tip_index] if CORPUS_DOCS else "Take your medicine on time and keep your phone nearby."
    # ↓ 中文贴士。
    tip_zh = TIPS_ZH[int(_now_local().strftime("%j")) % len(TIPS_ZH)]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "date": today_prefix,
        "greeting": greeting,
        "reminders": {
            "items": reminders,
            "total": len(reminders),
            "done": len([item for item in reminders if item["status"] == "done"]),
            "due": len([item for item in reminders if item["status"] == "due"]),
            "missed": len([item for item in reminders if item["status"] == "missed"]),
        },
        "adherence": adherence,
        "chats": {"messages_today": len(user_messages), "moods": moods, "latest_mood": latest_mood},
        "sos": {"open": int(open_sos["c"]) if open_sos else 0, "last": _sos_payload(last_sos) if last_sos else None},
        "safety_status": safety_status,
        "next_reminder": next_reminder,
        "policy": _policy_suggestion(user_id),
        "tip": {"en": tip_en, "zh": tip_zh},
    })


@bp.get("/stats")
@login_required
def stats():
    """陪聊页顶部与安全面板需要的轻量统计。"""
    # ↓ 用户 id。
    user_id = int(g.user["id"])
    # ↓ 提醒。
    reminders = _user_reminders(user_id)
    # ↓ 今日用户消息数：按本地日期换算出的 UTC 区间统计。
    day_start, day_end = _today_utc_bounds()
    # ↓ 查询数量。
    chat_count = db.query(
        "SELECT COUNT(*) AS c FROM ec_chat_messages WHERE user_id = ? AND role = 'user' AND created_at >= ? AND created_at < ?",
        (user_id, day_start, day_end),
        one=True,
    )
    # ↓ SOS 打开数量。
    sos_open = db.query(
        "SELECT COUNT(*) AS c FROM ec_sos_events WHERE user_id = ? AND status = 'open'",
        (user_id,),
        one=True,
    )
    # ↓ SOS 总数。
    sos_total = db.query("SELECT COUNT(*) AS c FROM ec_sos_events WHERE user_id = ?", (user_id,), one=True)
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "reminders_total": len(reminders),
        "reminders_done": len([item for item in reminders if item["status"] == "done"]),
        "reminders_due": len([item for item in reminders if item["status"] == "due"]),
        "reminders_missed": len([item for item in reminders if item["status"] == "missed"]),
        "chats_today": int(chat_count["c"]) if chat_count else 0,
        "sos_open": int(sos_open["c"]) if sos_open else 0,
        "sos_total": int(sos_total["c"]) if sos_total else 0,
        "contacts": len(CONTACTS),
        "adherence": _adherence(user_id),
        "settings": _settings_row(user_id),
        "model": {"classifier_ready": NB.ready,
                  "accuracy": NB_META.get("metrics", {}).get("accuracy", NB_MODEL.get("accuracy", 0)),
                  "policy_metrics": Q_META.get("metrics", {})},
    })


@bp.get("/model")
@login_required
def model_info():
    """模型信息：分类器指标、Q 表、方言规模与运行状态。"""
    # ↓ 分类指标。
    metrics = NB_META.get("metrics", {})
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "classifier": {
            "ready": NB.ready,
            "model": "Multinomial Naive Bayes",
            "classes": NB.classes,
            "labels": INTENT_LABELS,
            "accuracy": metrics.get("accuracy", NB_MODEL.get("accuracy", 0)),
            "macro_f1": metrics.get("macro_f1", NB_MODEL.get("macro_f1", 0)),
            "confusion": metrics.get("confusion", []),
            "per_class": metrics.get("per_class", {}),
            "top_tokens": NB_META.get("top_tokens", NB_MODEL.get("top_tokens", {})),
            "train_size": NB_META.get("train_size", NB_MODEL.get("train_size", 0)),
            "test_size": NB_META.get("test_size", NB_MODEL.get("test_size", 0)),
            "dataset_size": NB_META.get("dataset_size", NB_MODEL.get("dataset_size", 0)),
            "alpha": NB_MODEL.get("alpha", 0.35),
            "tokenizer": NB_MODEL.get("tokenizer", "dialect_normalize + nlp.tokenize"),
        },
        "policy": {
            "model": "Tabular Q-Learning",
            "states": POLICY_STATES,
            "actions": POLICY_ACTIONS,
            "q": {state["key"]: _policy_values(int(g.user["id"]), state["key"]) for state in POLICY_STATES},
            "metrics": Q_META.get("metrics", {}),
            "best_actions": Q_META.get("best_actions", {}),
            "alpha": Q_META.get("metrics", {}).get("alpha", 0.25),
            "gamma": Q_META.get("metrics", {}).get("gamma", 0.90),
        },
        "dialect": {
            "canonical_words": len(DIALECT_DATA.get("lexicon", {})),
            "variants": sum(len(values) for values in DIALECT_DATA.get("lexicon", {}).values()),
            "filler_words": len(DIALECT_DATA.get("leading_fillers", [])),
            "particles": len(DIALECT_DATA.get("trailing_particles", [])),
        },
        "intents": len(INTENTS),
        "corpus_documents": len(CORPUS_DOCS),
        "quick_commands": QUICK_COMMANDS,
    })


@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """管理员总览：全局计数、意图分布、未处理 SOS 与模型指标。"""
    # ↓ 用户数。
    users = db.query("SELECT COUNT(*) AS c FROM users", one=True)
    # ↓ 提醒总数。
    reminders = db.query("SELECT COUNT(*) AS c FROM ec_reminders", one=True)
    # ↓ 聊天消息总数。
    messages = db.query("SELECT COUNT(*) AS c FROM ec_chat_messages", one=True)
    # ↓ SOS 总数。
    sos_total = db.query("SELECT COUNT(*) AS c FROM ec_sos_events", one=True)
    # ↓ 未处理 SOS。
    sos_open = db.query("SELECT COUNT(*) AS c FROM ec_sos_events WHERE status='open'", one=True)
    # ↓ 意图分布。
    intent_rows = db.query(
        "SELECT intent, COUNT(*) AS c FROM ec_chat_messages WHERE role='user' AND intent <> '' GROUP BY intent ORDER BY c DESC LIMIT 12"
    )
    # ↓ 意图分布补充中英文标签。
    intents = [
        {"intent": row["intent"], "count": int(row["c"]),
         "label": INTENT_LABELS.get(row["intent"], {"en": row["intent"], "zh": row["intent"]})}
        for row in intent_rows
    ]
    # ↓ 最近未处理 SOS（跨用户）。
    open_events = db.query(
        "SELECT s.*, u.username AS username FROM ec_sos_events s LEFT JOIN users u ON u.id = s.user_id WHERE s.status='open' ORDER BY s.id DESC LIMIT 10"
    )
    # ↓ 转换。
    open_items = []
    # ↓ 遍历。
    for row in open_events:
        # ↓ 转结构。
        payload = _sos_payload(row)
        # ↓ 用户名。
        payload["username"] = row.get("username")
        # ↓ 追加。
        open_items.append(payload)
    # ↓ 今日确认总数（跨用户）。
    ack_today = db.query(
        "SELECT COUNT(*) AS c FROM ec_reminders WHERE last_ack_date = ? AND active = 1",
        (_today_str(),),
        one=True,
    )
    # ↓ 启用提醒总数。
    active_reminders = db.query("SELECT COUNT(*) AS c FROM ec_reminders WHERE active = 1", one=True)
    # ↓ 今日依从率。
    adherence_rate = (int(ack_today["c"]) / int(active_reminders["c"])) if active_reminders and int(
        active_reminders["c"]) else 0.0
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "users": int(users["c"]) if users else 0,
        "reminders": int(reminders["c"]) if reminders else 0,
        "active_reminders": int(active_reminders["c"]) if active_reminders else 0,
        "messages": int(messages["c"]) if messages else 0,
        "sos_total": int(sos_total["c"]) if sos_total else 0,
        "sos_open": int(sos_open["c"]) if sos_open else 0,
        "adherence_rate": round(adherence_rate, 3),
        "intents": intents,
        "open_sos": open_items,
        "classifier_accuracy": NB_META.get("metrics", {}).get("accuracy", NB_MODEL.get("accuracy", 0)),
        "policy_metrics": Q_META.get("metrics", {}),
    })


# =============================================================================
# 十、注册
# =============================================================================

def register(app) -> None:
    """把业务蓝图注册到 Flask 应用。"""
    # ↓ 注册。
    app.register_blueprint(bp)
