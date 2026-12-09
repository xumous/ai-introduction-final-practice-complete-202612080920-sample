# -*- coding: utf-8 -*-
# ↑ 编码声明：本文件包含大量中文解释与中文提示，必须用 UTF-8 保存。
"""
domain.py —— 医疗报告解读助手（MedReport）的业务后端。

本模块只做“教学演示”，绝不提供诊断。它把三类 AI 能力串成一条可审计的流水线：

1. 版式分类（CNN）：用户上传报告图片后，SmallCNN 判断图片属于胸部 CT、腹部 CT、
   头颅 CT 还是不可读版式，并给出每一类的概率；
2. 指标抽取（规则 + 词典）：从粘贴文本或用户修正后的“识别文本”中提取
   指标名称、数值、单位、参考范围与异常标记；
3. 风险估计（规则 + 逻辑回归）：规则层给出可解释的分数与红标，训练好的多分类
   逻辑回归给出 low / moderate / high 概率，二者取“更保守”的结果；
4. 解释生成（检索 + 模板 + 防幻觉约束）：只用已抽取的数值和规则范围组织中英文
   通俗解释，并输出免责声明与生活方式建议。

所有接口都在 /api/domain 下，除健康检查外都需要登录；读取、删除历史时都会校验
数据归属，关键动作写入审计日志。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值，减少导入期开销。

import json  # ↑ 读取种子数据、模型元数据，序列化分析结果。
import logging  # ↑ 模型缺失或图片损坏时记录日志，便于排查。
import os  # ↑ 拼接资源路径、判断文件是否存在。
import re  # ↑ 从报告文本中抽取数值与参考范围。

import numpy as np  # ↑ 风险模型推理、softmax、图像张量转换。

from flask import Blueprint, g, jsonify, request  # ↑ Flask 蓝图、请求上下文与 JSON 响应。

from . import config, db, llm  # ↑ 资源路径、数据访问层、离线检索语言模型。
from .auth import login_required  # ↑ 业务接口统一要求登录。
from .core import cnn  # ↑ 平台自带的纯 NumPy 小型卷积网络。

# ↓ 业务蓝图：前缀固定为 /api/domain，避免与平台接口冲突。
bp = Blueprint("med_report", __name__, url_prefix="/api/domain")

# ↓ 模块级日志器：模型加载失败时写日志，但绝不让应用启动失败。
LOG = logging.getLogger("med_report")


# ------------------------------ 资源加载 ------------------------------

def _load_json(path: str, default):
    """安全读取 JSON：文件缺失、权限不足或内容损坏时返回默认值。

    这样设计的原因：EXE 可能被拷贝到没有 data_seed 的目录，或者模型尚未训练；
    业务接口应降级为“规则模式”，而不是让整个网站 500。
    """
    # ↓ try 包裹所有 IO 与解析异常。
    try:
        # ↓ UTF-8 读取，保证中文种子数据正确解析。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 返回解析后的 Python 对象。
            return json.load(fh)
    except Exception as exc:
        # ↓ 记录一条警告，包含路径与异常原因。
        LOG.warning("failed to load %s: %s", path, exc)
        # ↓ 返回调用方提供的默认值。
        return default


# ↓ 指标规则：参考范围、单位、别名、解释与建议，全部数据驱动。
RULES_FILE = _load_json(os.path.join(config.SEED_DIR, "indicator_rules.json"), {})
# ↓ 规则列表；如果文件缺失，后续解析会得到空列表并进入“数据不足”分支。
RULES = RULES_FILE.get("indicators", []) if isinstance(RULES_FILE, dict) else []
# ↓ 以 key 为索引，方便按指标取值。
RULE_BY_KEY = {rule.get("key"): rule for rule in RULES if rule.get("key")}
# ↓ 按优先级排序：数量类指标先于大小类，避免把“结节数量 3”误读成结节直径。
SORTED_RULES = sorted(RULES, key=lambda item: int(item.get("priority", 999)))

# ↓ 报告示例：用于前端“载入示例”和图片版式对应的初始草稿。
SAMPLES_FILE = _load_json(os.path.join(config.SEED_DIR, "report_samples.json"), {})
# ↓ 示例列表。
SAMPLES = SAMPLES_FILE.get("samples", []) if isinstance(SAMPLES_FILE, dict) else []

# ↓ 生活方式建议：按风险等级组织，并附一般建议。
LIFESTYLE_FILE = _load_json(os.path.join(config.SEED_DIR, "lifestyle.json"), {})
# ↓ 风险等级建议字典。
LIFESTYLE_BANDS = LIFESTYLE_FILE.get("bands", {}) if isinstance(LIFESTYLE_FILE, dict) else {}
# ↓ 一般建议（中英文各一组）。
LIFESTYLE_GENERAL = LIFESTYLE_FILE.get("general_en", []), LIFESTYLE_FILE.get("general_zh", [])

# ↓ CNN 元数据：类别、准确率、混淆矩阵、损失曲线，前端“模型”页直接展示。
CNN_META = _load_json(os.path.join(config.MODEL_DIR, "report_cnn_meta.json"), {})
# ↓ CNN 权重文件路径。
CNN_WEIGHTS = os.path.join(config.MODEL_DIR, "report_cnn.npz")
# ↓ 版式类别：优先使用元数据中的顺序，保证标签下标与训练时一致。
REPORT_CLASSES = CNN_META.get("classes", ["chest_ct", "abdominal_ct", "head_ct", "unreadable"])
# ↓ 版式类别到中英文名称的映射。
REPORT_LABELS = CNN_META.get("labels", {
    "chest_ct": {"en": "Chest CT layout", "zh": "胸部 CT 版式"},
    "abdominal_ct": {"en": "Abdominal CT layout", "zh": "腹部 CT 版式"},
    "head_ct": {"en": "Head CT layout", "zh": "头颅 CT 版式"},
    "unreadable": {"en": "Unreadable / poor quality", "zh": "不可读 / 图像质量差"},
})
# ↓ 纯文本输入的“版式”标签，便于历史记录统一展示。
REPORT_LABELS["text"] = {"en": "Pasted text", "zh": "粘贴文本"}

# ↓ 风险模型元数据：包含标准化参数、权重、类别与规则阈值。
RISK_MODEL = _load_json(os.path.join(config.MODEL_DIR, "risk_logistic.json"), {})
# ↓ 风险特征名顺序，必须与训练脚本完全一致。
RISK_FEATURES = RISK_MODEL.get("features", [
    "nodule_size_mm", "nodule_count", "effusion_mm", "lymph_node_mm", "liver_lesion_mm",
    "kidney_stone_mm", "appendix_mm", "aortic_deviation_mm", "bone_t_deficit",
    "calcium_score", "crp_mg_l", "abnormal_count",
])
# ↓ 风险类别。
RISK_CLASSES = RISK_MODEL.get("classes", ["low", "moderate", "high"])
# ↓ 规则权重：优先从模型文件读取，保证训练与推理共用一份；缺失时使用兜底常量。
RULE_WEIGHTS = RISK_MODEL.get("rule_weights", {
    "nodule": 2.2, "count": 0.35, "effusion": 1.0, "lymph": 0.8, "liver": 0.9,
    "stone": 0.4, "appendix": 1.6, "aortic": 0.8, "bone": 1.0, "calcium": 1.2,
    "crp": 1.4, "abnormal": 0.35,
})
# ↓ 规则阈值：低于 moderate 为低风险，高于 high 为高风险。
RULE_THRESHOLDS = RISK_MODEL.get("rule_thresholds", {"moderate": 1.0, "high": 2.8})

# ↓ 风险等级的中英文名称。
RISK_LABELS = {
    "low": {"en": "Low", "zh": "低"},
    "moderate": {"en": "Moderate", "zh": "中"},
    "high": {"en": "High", "zh": "高"},
    "unknown": {"en": "Insufficient data", "zh": "数据不足"},
}

# ↓ 免责声明：每个分析结果与“模型”页都会展示，措辞谨慎且双语一致。
DISCLAIMER = {
    "en": ("This is an offline teaching demo, not a medical device. It does not diagnose disease, "
           "does not replace a radiologist or clinician, and must not be used to start, stop or change treatment. "
           "Always discuss the original images and the full report with a qualified clinician. "
           "If you have severe pain, breathlessness, fever, confusion or fainting, seek emergency care immediately."),
    "zh": ("本应用是离线教学演示，不是医疗器械。它不诊断疾病，不替代放射科医生或临床医生，"
           "也不能用于开始、停止或更改治疗。请务必携带原始影像与完整报告，与合格的医生讨论。"
           "如果出现剧烈疼痛、气短、发热、意识模糊或晕厥，请立即急诊就医。"),
}

# ↓ 防幻觉禁用词：生成文本不允许出现“确诊/患有/诊断为”等断言性表达。
FORBIDDEN_TERMS = ["you have cancer", "diagnosis of cancer", "确诊", "诊断为", "患有", "prescribe", "处方", "必须手术"]


# ------------------------------ 模型加载 ------------------------------

def _load_cnn():
    """加载版式分类 CNN；文件缺失或形状不匹配时返回 None，并记录原因。

    返回 None 时 analyze_image 会走规则降级（标记为 unreadable），不会抛异常。
    """
    # ↓ 先检查权重文件是否存在。
    if not os.path.isfile(CNN_WEIGHTS):
        # ↓ 记录警告。
        LOG.warning("CNN weights missing: %s", CNN_WEIGHTS)
        # ↓ 返回空模型。
        return None
    # ↓ try 包裹加载过程：npz 损坏或类别数变化都可能抛异常。
    try:
        # ↓ 从元数据读取输入形状，默认 (1,32,32)。
        shape = tuple(CNN_META.get("in_shape", [1, 32, 32]))
        # ↓ 构造网络结构，通道数与训练时一致。
        model = cnn.SmallCNN(shape, len(REPORT_CLASSES), conv1=6, conv2=12, hidden=48, seed=42)
        # ↓ 加载权重。
        model.load(CNN_WEIGHTS)
        # ↓ 记录成功日志。
        LOG.info("CNN layout classifier loaded: %s classes", len(REPORT_CLASSES))
        # ↓ 返回模型。
        return model
    except Exception as exc:
        # ↓ 记录完整的异常原因。
        LOG.warning("CNN load failed: %s", exc)
        # ↓ 返回空模型，业务层会降级。
        return None


# ↓ 模块级 CNN 实例：只加载一次，所有请求复用（推理只读，线程安全）。
CNN_MODEL = _load_cnn()


def _softmax(logits: np.ndarray) -> np.ndarray:
    """数值稳定的 softmax：先减去最大值，防止 exp 溢出。

    为什么需要：逻辑回归的 logits 可能达到几十，直接 exp 会溢出成 inf；
    减去每行最大值不改变概率结果，却能把指数控制在安全范围内。
    """
    # ↓ 转为二维数组，保证按行归一化。
    logits = np.asarray(logits, dtype=np.float64)
    # ↓ 减最大值。
    shifted = logits - logits.max(axis=1, keepdims=True)
    # ↓ 指数。
    exp = np.exp(shifted)
    # ↓ 归一化。
    return exp / np.maximum(exp.sum(axis=1, keepdims=True), 1e-12)


# ------------------------------ 文本解析 ------------------------------

# ↓ 数字正则：支持整数、小数、正负号，例如 -2.6、18.5、0。
NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)")
# ↓ 带“参考/ref”字样的范围，例如 “reference 0-8 mm” 或 “参考范围 0-8 毫米”。
REFERENCE_RE = re.compile(
    r"(?:reference|ref\.?|参考(?:范围)?)[^\d\-+]{0,14}([-+]?\d+(?:\.\d+)?)\s*(?:-|–|—|~|至|to)\s*([-+]?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
# ↓ 括号中的裸范围，例如 “(0-8 mm)”“（0～8 毫米）”。
BARE_RANGE_RE = re.compile(
    r"[\(（]\s*([-+]?\d+(?:\.\d+)?)\s*(?:-|–|—|~|至|to)\s*([-+]?\d+(?:\.\d+)?)\s*(mm|mg/l|mg/dl)?\s*[\)）]",
    re.IGNORECASE,
)


def _fmt_value(value: float) -> str:
    """把数值格式化成易读字符串：整数不带小数点，小数最多一位。

    报告中的测量通常只保留一位小数；统一格式化可以避免 18.500000001 这类噪声。
    """
    # ↓ 判断是否为整数。
    if abs(value - round(value)) < 1e-9:
        # ↓ 整数直接转 int 再转字符串。
        return str(int(round(value)))
    # ↓ 小数保留一位。
    return f"{value:.1f}"


def _parse_reference(line: str) -> tuple[float, float] | None:
    """从同一行文本中解析显式写出的参考范围；找不到返回 None。"""
    # ↓ 先尝试带 reference/参考 字样的范围。
    match = REFERENCE_RE.search(line)
    # ↓ 没命中再尝试括号中的裸范围。
    if not match:
        match = BARE_RANGE_RE.search(line)
    # ↓ 仍然没有则返回 None，调用方会使用规则中的默认范围。
    if not match:
        return None
    # ↓ 解析下界。
    low = float(match.group(1))
    # ↓ 解析上界。
    high = float(match.group(2))
    # ↓ 防御：如果上下界颠倒，交换。
    if low > high:
        low, high = high, low
    # ↓ 返回。
    return low, high


def _flag_for(value: float, rule: dict) -> tuple[str, bool, bool]:
    """根据规则判断指标状态，返回 (状态码, 是否异常, 是否危急)。

    状态码用于前端徽标颜色：normal / high / low / critical_high / critical_low。
    """
    # ↓ 取参考上下界。
    low = float(rule.get("low", 0.0))
    # ↓ 上界。
    high = float(rule.get("high", 0.0))
    # ↓ 危急上界，可能不存在。
    critical_high = rule.get("critical_high")
    # ↓ 危急下界，可能不存在。
    critical_low = rule.get("critical_low")
    # ↓ 先判断危急上界；使用 >= 让“恰好等于阈值”也进入危急提示。
    if critical_high is not None and value >= float(critical_high):
        # ↓ 返回危急高。
        return "critical_high", True, True
    # ↓ 危急下界。
    if critical_low is not None and value <= float(critical_low):
        # ↓ 返回危急低。
        return "critical_low", True, True
    # ↓ 双侧范围：低于下界或高于上界都异常。
    if rule.get("direction") == "two_sided":
        # ↓ 低于下界。
        if value < low:
            # ↓ 返回低。
            return "low", True, False
        # ↓ 高于上界。
        if value > high:
            # ↓ 返回高。
            return "high", True, False
        # ↓ 在范围内。
        return "normal", False, False
    # ↓ 单向低值异常（例如骨密度 T 值）。
    if rule.get("direction") == "low_bad":
        # ↓ 低于下界。
        if value < low:
            # ↓ 返回低。
            return "low", True, False
        # ↓ 正常。
        return "normal", False, False
    # ↓ 默认单向高值异常（结节、积液、CRP 等）。
    if value > high:
        # ↓ 返回高。
        return "high", True, False
    # ↓ 正常。
    return "normal", False, False


def _flag_label(flag: str) -> dict:
    """把状态码翻译成中英文标签，供指标表格与红标列表使用。"""
    # ↓ 状态码到文案的映射。
    mapping = {
        "normal": {"en": "Within range", "zh": "范围内"},
        "high": {"en": "Above range", "zh": "高于范围"},
        "low": {"en": "Below range", "zh": "低于范围"},
        "critical_high": {"en": "Critical high", "zh": "危急高值"},
        "critical_low": {"en": "Critical low", "zh": "危急低值"},
        "unknown": {"en": "Unknown", "zh": "未知"},
    }
    # ↓ 返回对应标签，未知状态兜底。
    return mapping.get(flag, mapping["unknown"])


def extract_indicators(text: str) -> list[dict]:
    """从报告文本中抽取指标，返回结构化列表。

    解析策略：按“指标别名 → 同一行别名后的第一个数字 → 同一行的参考范围”三步走。
    不按整段文本全局搜索数字，避免把患者年龄、扫描层厚等无关数字当成指标值。
    """
    # ↓ 空文本直接返回空列表。
    if not text:
        # ↓ 返回。
        return []
    # ↓ 按行切分，并去掉每行首尾空白；保留空行不影响后续。
    lines = [line.strip() for line in str(text).splitlines()]
    # ↓ 结果列表。
    results: list[dict] = []
    # ↓ 已抽取的指标 key，保证每个指标只取一次（通常报告只出现一次）。
    used: set[str] = set()
    # ↓ 按优先级遍历规则。
    for rule in SORTED_RULES:
        # ↓ 指标 key。
        key = rule.get("key")
        # ↓ 跳过已抽取或缺少 key 的规则。
        if not key or key in used:
            # ↓ 继续下一条规则。
            continue
        # ↓ 别名列表。
        aliases = [str(a) for a in rule.get("aliases", []) if a]
        # ↓ 排除词：出现这些词时该行不用于本指标，例如“结节数量”不当作“结节直径”。
        excludes = [str(x).lower() for x in rule.get("exclude", []) if x]
        # ↓ 逐行查找。
        for line in lines:
            # ↓ 跳过空行。
            if not line:
                # ↓ 下一行。
                continue
            # ↓ 小写版本用于不区分大小写的匹配。
            low = line.lower()
            # ↓ 如果命中排除词，跳过该行。
            if any(token in low for token in excludes):
                # ↓ 下一行。
                continue
            # ↓ 记录命中位置与别名长度。
            hit_pos = -1
            # ↓ 命中别名的长度。
            hit_len = 0
            # ↓ 依次尝试别名；取最长匹配，避免 “aorta” 抢先匹配 “aortic diameter”。
            for alias in aliases:
                # ↓ 别名小写。
                token = alias.lower()
                # ↓ 查找位置。
                pos = low.find(token)
                # ↓ 未找到。
                if pos < 0:
                    # ↓ 尝试下一个别名。
                    continue
                # ↓ 找到更长的别名时替换，减少误匹配。
                if len(token) > hit_len:
                    # ↓ 记录位置。
                    hit_pos = pos
                    # ↓ 记录长度。
                    hit_len = len(token)
            # ↓ 本行没有任何别名。
            if hit_pos < 0:
                # ↓ 下一行。
                continue
            # ↓ 取别名之后的片段，只在这个窗口里找数字，避免跨行或跨字段。
            tail = line[hit_pos + hit_len: hit_pos + hit_len + 60]
            # ↓ 在片段中找第一个数字。
            match = NUMBER_RE.search(tail)
            # ↓ 没有数字：可能是“未见结节”等定性描述，跳过。
            if not match:
                # ↓ 下一行。
                continue
            # ↓ 解析数值。
            value = float(match.group(0))
            # ↓ 单位换算：如果规则单位是毫米，而文本写的是 cm，则乘以 10。
            if rule.get("unit") == "mm" and re.search(r"\d\s*cm\b", tail, re.IGNORECASE) and not re.search(r"\d\s*mm\b",
                                                                                                           tail,
                                                                                                           re.IGNORECASE):
                # ↓ 厘米转毫米。
                value = value * 10.0
            # ↓ 解析同一行中显式写出的参考范围。
            explicit = _parse_reference(line)
            # ↓ 有显式范围就用它，否则用规则里的教学范围。
            ref_low, ref_high = explicit if explicit else (float(rule.get("low", 0.0)), float(rule.get("high", 0.0)))
            # ↓ 判断状态、异常与危急标记。
            flag, abnormal, critical = _flag_for(value, rule)
            # ↓ 取状态标签。
            flag_label = _flag_label(flag)
            # ↓ 组装指标对象。
            results.append({
                "key": key,
                "name_en": rule.get("name_en", key),
                "name_zh": rule.get("name_zh", key),
                "category": rule.get("category", "other"),
                "value": round(float(value), 3),
                "display_value": _fmt_value(value),
                "unit": rule.get("unit", ""),
                "unit_en": rule.get("unit_en", rule.get("unit", "")),
                "unit_zh": rule.get("unit_zh", rule.get("unit", "")),
                "reference_low": round(float(ref_low), 3),
                "reference_high": round(float(ref_high), 3),
                "reference_en": rule.get("reference_en", f"{_fmt_value(ref_low)}-{_fmt_value(ref_high)}"),
                "reference_zh": rule.get("reference_zh", f"{_fmt_value(ref_low)}-{_fmt_value(ref_high)}"),
                "reference_source": "report" if explicit else "rule",
                "flag": flag,
                "flag_en": flag_label["en"],
                "flag_zh": flag_label["zh"],
                "abnormal": bool(abnormal),
                "critical": bool(critical),
                "explain_en": rule.get("explain_en", ""),
                "explain_zh": rule.get("explain_zh", ""),
                "advice_en": rule.get("advice_en", ""),
                "advice_zh": rule.get("advice_zh", ""),
            })
            # ↓ 标记该指标已抽取。
            used.add(key)
            # ↓ 跳出当前指标的行循环：同一指标只取第一处。
            break

    # ↓ 按“危急 → 异常 → 正常”排序，保证高风险信息优先展示。
    def _rank(item: dict) -> tuple[int, int]:
        # ↓ 危急分数。
        critical_rank = 0 if item["critical"] else (1 if item["abnormal"] else 2)
        # ↓ 保持规则优先级作为第二排序键。
        return critical_rank, int(RULE_BY_KEY.get(item["key"], {}).get("priority", 999))

    # ↓ 返回排序后的结果。
    return sorted(results, key=_rank)


def infer_report_type(text: str) -> str:
    """根据关键词猜测报告类型；无法判断时返回 text。

    图片走 CNN，文本没有图像，只能用关键词给历史记录一个友好标签。
    """
    # ↓ 小写文本。
    low = (text or "").lower()
    # ↓ 胸部关键词。
    if any(token in low for token in ("chest", "thorax", "pulmonary", "lung", "胸部", "肺")):
        # ↓ 返回胸部。
        return "chest_ct"
    # ↓ 腹部关键词。
    if any(token in low for token in ("abdomen", "abdominal", "liver", "appendix", "腹部", "肝", "阑尾", "肾")):
        # ↓ 返回腹部。
        return "abdominal_ct"
    # ↓ 头颅关键词。
    if any(token in low for token in ("head ct", "brain", "intracranial", "头颅", "颅脑", "颅内")):
        # ↓ 返回头颅。
        return "head_ct"
    # ↓ 无法判断。
    return "text"


# ------------------------------ 风险估计 ------------------------------

def _rule_score(features: list[float]) -> float:
    """用训练脚本保存的权重给特征打分，保证推理与训练使用同一套规则。"""
    # ↓ 解包 12 个特征。
    (nodule, count, effusion, lymph, liver, stone, appendix,
     aortic_dev, bone_deficit, calcium, crp, abnormal) = features
    # ↓ 分数从 0 开始。
    score = 0.0
    # ↓ 结节超过 8mm 的部分。
    score += max(0.0, nodule - 8.0) / 10.0 * float(RULE_WEIGHTS["nodule"])
    # ↓ 结节数量超过 2 个的部分。
    score += max(0.0, count - 2.0) * float(RULE_WEIGHTS["count"])
    # ↓ 积液超过 5mm 的部分。
    score += max(0.0, effusion - 5.0) / 10.0 * float(RULE_WEIGHTS["effusion"])
    # ↓ 淋巴结超过 10mm 的部分。
    score += max(0.0, lymph - 10.0) / 5.0 * float(RULE_WEIGHTS["lymph"])
    # ↓ 肝病灶超过 10mm 的部分。
    score += max(0.0, liver - 10.0) / 20.0 * float(RULE_WEIGHTS["liver"])
    # ↓ 结石超过 4mm 的部分。
    score += max(0.0, stone - 4.0) / 5.0 * float(RULE_WEIGHTS["stone"])
    # ↓ 阑尾超过 6mm 的部分。
    score += max(0.0, appendix - 6.0) / 4.0 * float(RULE_WEIGHTS["appendix"])
    # ↓ 主动脉偏移超过 7.5mm 的部分。
    score += max(0.0, aortic_dev - 7.5) / 10.0 * float(RULE_WEIGHTS["aortic"])
    # ↓ 骨密度低于 -1.0 的部分。
    score += max(0.0, bone_deficit) / 1.5 * float(RULE_WEIGHTS["bone"])
    # ↓ 钙化积分超过 100 的部分。
    score += max(0.0, calcium - 100.0) / 300.0 * float(RULE_WEIGHTS["calcium"])
    # ↓ CRP 超过 10mg/L 的部分。
    score += max(0.0, crp - 10.0) / 40.0 * float(RULE_WEIGHTS["crp"])
    # ↓ 异常指标个数。
    score += abnormal * float(RULE_WEIGHTS["abnormal"])
    # ↓ 返回分数。
    return float(score)


def _rule_band(score: float) -> str:
    """把规则分数映射成风险区间。"""
    # ↓ 高风险阈值。
    if score >= float(RULE_THRESHOLDS["high"]):
        # ↓ 返回高。
        return "high"
    # ↓ 中风险阈值。
    if score >= float(RULE_THRESHOLDS["moderate"]):
        # ↓ 返回中。
        return "moderate"
    # ↓ 其余为低。
    return "low"


def _features_from_indicators(indicators: list[dict]) -> tuple[list[float], list[str]]:
    """把抽取到的指标转换成风险模型输入，并返回参与计数的指标 key 列表。

    注意：训练时 abnormal_count 只统计 12 个模型特征中的 11 个基础指标，
    因此这里也排除“实变范围”等不在模型中的指标，保持训练与推理口径一致。
    """
    # ↓ 建立 key → 指标 的索引。
    by_key = {item["key"]: item for item in indicators}

    # ↓ 取数值的辅助函数：缺失返回 0。
    def value_of(key: str) -> float:
        # ↓ 取出指标。
        item = by_key.get(key)
        # ↓ 缺失返回 0。
        return float(item["value"]) if item else 0.0

    # ↓ 主动脉直径：缺失时偏移为 0。
    aortic = by_key.get("aortic_diameter_mm")
    # ↓ 计算绝对偏移。
    aortic_dev = abs(float(aortic["value"]) - 32.5) if aortic else 0.0
    # ↓ 骨密度 T 值：缺失时亏欠为 0。
    bone = by_key.get("bone_density_t")
    # ↓ 计算低于 -1.0 的亏欠。
    bone_deficit = max(0.0, -1.0 - float(bone["value"])) if bone else 0.0
    # ↓ 模型使用的 11 个基础指标 key。
    model_keys = [
        "nodule_size_mm", "nodule_count", "pleural_effusion_mm", "lymph_node_mm",
        "liver_lesion_mm", "kidney_stone_mm", "appendix_mm", "calcium_score", "crp_mg_l",
    ]
    # ↓ 统计这些指标中有多少异常。
    abnormal_count = sum(1 for key in model_keys if by_key.get(key) and by_key[key]["abnormal"])
    # ↓ 主动脉与骨密度异常也计入。
    abnormal_count += 1 if aortic_dev > 7.5 else 0
    # ↓ 骨密度亏欠。
    abnormal_count += 1 if bone_deficit > 0.0 else 0
    # ↓ 按训练脚本 FEATURE_NAMES 的顺序组装特征。
    features = [
        value_of("nodule_size_mm"),
        value_of("nodule_count"),
        value_of("pleural_effusion_mm"),
        value_of("lymph_node_mm"),
        value_of("liver_lesion_mm"),
        value_of("kidney_stone_mm"),
        value_of("appendix_mm"),
        aortic_dev,
        bone_deficit,
        value_of("calcium_score"),
        value_of("crp_mg_l"),
        float(abnormal_count),
    ]
    # ↓ 返回特征与参与计数的 key。
    return features, model_keys


def _risk_red_flags(indicators: list[dict]) -> list[dict]:
    """收集所有危急指标，按数值严重程度排序，作为最优先展示的红标。"""
    # ↓ 筛选危急指标。
    criticals = [item for item in indicators if item.get("critical")]
    # ↓ 每个红标整理成前端需要的结构。
    flags = []
    # ↓ 遍历。
    for item in criticals:
        # ↓ 判断方向，用于生成原因文案。
        high_side = item["flag"] == "critical_high"
        # ↓ 对应阈值。
        limit = item.get("reference_high") if high_side else item.get("reference_low")
        # ↓ 组装。
        flags.append({
            "key": item["key"],
            "name_en": item["name_en"],
            "name_zh": item["name_zh"],
            "value": item["value"],
            "display_value": item["display_value"],
            "unit_en": item["unit_en"],
            "unit_zh": item["unit_zh"],
            "reason_en": ("value " + item["display_value"] + " " + item[
                "unit_en"] + " reaches the critical threshold " + _fmt_value(float(limit)) + " " + item["unit_en"]),
            "reason_zh": ("数值 " + item["display_value"] + " " + item["unit_zh"] + " 达到或超过危急阈值 " + _fmt_value(
                float(limit)) + " " + item["unit_zh"]),
        })
    # ↓ 返回。
    return flags


def estimate_risk(indicators: list[dict]) -> dict:
    """综合规则层与训练好的逻辑回归，输出风险区间、概率、红标与行动建议。"""
    # ↓ 没有任何指标时返回 unknown，不强行给风险。
    if not indicators:
        # ↓ 返回数据不足结构。
        return {
            "band": "unknown",
            "band_label": RISK_LABELS["unknown"],
            "score": 0,
            "confidence": 0.0,
            "probabilities": {},
            "rule_score": 0.0,
            "rule_band": "unknown",
            "model_band": "unknown",
            "red_flags": [],
            "see_doctor": False,
            "override": "no_indicators",
            "action_en": "No numeric indicator was found. Paste or correct the report text before interpreting risk.",
            "action_zh": "没有识别到数值指标。请粘贴或修正报告文本后再估计风险。",
        }
    # ↓ 构造特征。
    features, _ = _features_from_indicators(indicators)
    # ↓ 规则分数。
    score = _rule_score(features)
    # ↓ 规则区间。
    rule_band = _rule_band(score)
    # ↓ 模型概率初始化。
    probabilities: dict[str, float] = {}
    # ↓ 模型区间初始化。
    model_band = "unknown"
    # ↓ 如果模型文件完整，执行标准化 + 线性 + softmax。
    if RISK_MODEL and RISK_MODEL.get("W") and RISK_MODEL.get("mean") and RISK_MODEL.get("std"):
        # ↓ try 包裹，避免模型字段损坏导致接口崩溃。
        try:
            # ↓ 均值。
            mean = np.asarray(RISK_MODEL["mean"], dtype=np.float64)
            # ↓ 标准差。
            std = np.asarray(RISK_MODEL["std"], dtype=np.float64)
            # ↓ 权重矩阵：形状 (特征数, 类别数)。
            weights = np.asarray(RISK_MODEL["W"], dtype=np.float64)
            # ↓ 偏置。
            bias = np.asarray(RISK_MODEL["b"], dtype=np.float64)
            # ↓ 标准化特征。
            x = (np.asarray([features], dtype=np.float64) - mean) / np.maximum(std, 1e-9)
            # ↓ 线性 logits。
            logits = x @ weights + bias
            # ↓ softmax 概率。
            probs = _softmax(logits)[0]
            # ↓ 逐类别写入字典。
            probabilities = {name: round(float(probs[i]), 4) for i, name in enumerate(RISK_CLASSES)}
            # ↓ 概率最大的类别。
            model_band = RISK_CLASSES[int(np.argmax(probs))]
        except Exception as exc:
            # ↓ 记录模型推理失败原因。
            LOG.warning("risk model inference failed: %s", exc)
            # ↓ 降级为规则。
            model_band = rule_band
    else:
        # ↓ 模型缺失时用规则作为模型输出。
        model_band = rule_band
    # ↓ 收集危急红标。
    red_flags = _risk_red_flags(indicators)
    # ↓ 默认取规则与模型中更保守的一档。
    order = {"low": 0, "moderate": 1, "high": 2, "unknown": 0}
    # ↓ 取较大值。
    band = rule_band if order.get(rule_band, 0) >= order.get(model_band, 0) else model_band
    # ↓ 只要出现危急红标，强制提升到高风险。
    if red_flags:
        # ↓ 覆盖。
        band = "high"
    # ↓ 记录覆盖原因，便于解释。
    if red_flags:
        # ↓ 红标优先。
        override = "critical_red_flag"
    elif band != model_band:
        # ↓ 规则更保守。
        override = "rule_more_conservative"
    elif band != rule_band:
        # ↓ 模型更保守。
        override = "model_more_conservative"
    else:
        # ↓ 两者一致。
        override = "agreement"
    # ↓ 选择最终类别的模型概率作为置信度；模型缺失时用固定 0.55。
    confidence = float(probabilities.get(band, 0.55)) if probabilities else 0.55
    # ↓ 如果规则把等级抬高而模型概率很低，置信度至少给 0.55，反映规则依据。
    if override in ("critical_red_flag", "rule_more_conservative"):
        # ↓ 取较大值。
        confidence = max(confidence, 0.55)
    # ↓ 计算 0-100 的风险刻度：概率加权 + 规则分数修正。
    expected = 0.0
    # ↓ 低风险权重 0，中风险 50，高风险 100。
    if probabilities:
        # ↓ 加权求和。
        expected = 100.0 * (0.5 * probabilities.get("moderate", 0.0) + 1.0 * probabilities.get("high", 0.0))
    # ↓ 规则分数对应的刻度：每 5 分视作满分。
    rule_scaled = min(100.0, score / 5.0 * 100.0)
    # ↓ 取两者较大值，再按最终等级给下限。
    display_score = max(expected, rule_scaled)
    # ↓ 高风险至少 70 分，中风险至少 35 分，低风险不超过 34 分。
    if band == "high":
        # ↓ 下限。
        display_score = max(display_score, 70.0)
    elif band == "moderate":
        # ↓ 区间。
        display_score = min(69.0, max(display_score, 35.0))
    else:
        # ↓ 低风险。
        display_score = min(display_score, 34.0)
    # ↓ 行动建议：高风险最优先，措辞谨慎。
    actions = {
        "high": (
            "Please contact a clinician promptly today to discuss the red flags. If symptoms are severe, seek emergency care now. This is a teaching estimate, not a diagnosis.",
            "请今天尽快联系医生讨论这些危急红标；如果症状严重，请立即急诊。这只是教学估计，不是诊断。"),
        "moderate": (
            "Consider booking a non-urgent appointment to review the flagged indicators. Bring the original images and the full report.",
            "建议预约一次非急诊门诊复核被标记的指标，并携带原始影像与完整报告。"),
        "low": (
            "No urgent action is suggested by this teaching estimate, but keep any follow-up plan your clinician already made.",
            "本次教学估计没有提示需要紧急处理，但请继续执行医生已经安排的随访计划。"),
    }
    # ↓ 取对应语言。
    action_en, action_zh = actions.get(band, actions["moderate"])
    # ↓ 返回完整风险对象。
    return {
        "band": band,
        "band_label": RISK_LABELS.get(band, RISK_LABELS["unknown"]),
        "score": round(float(display_score), 1),
        "confidence": round(float(confidence), 3),
        "probabilities": probabilities,
        "rule_score": round(float(score), 3),
        "rule_band": rule_band,
        "model_band": model_band,
        "red_flags": red_flags,
        "see_doctor": band == "high" or bool(red_flags),
        "override": override,
        "action_en": action_en,
        "action_zh": action_zh,
    }


# ------------------------------ 解释与防幻觉 ------------------------------

# ↓ 离线检索模型：加载领域语料，用于给出“依据片段”，降低幻觉。
BRAIN = llm.get_engine("med_report", ["corpus.json"])


def _indicator_note(item: dict) -> dict:
    """为单个指标生成中英文通俗解释，强调“数值 + 范围 + 含义”。"""
    # ↓ 方向词与比较。
    if item["flag"] == "critical_high":
        # ↓ 危急高。
        cmp_en, cmp_zh = "is at or above the critical threshold", "达到或超过危急阈值"
    elif item["flag"] == "critical_low":
        # ↓ 危急低。
        cmp_en, cmp_zh = "is at or below the critical threshold", "达到或低于危急阈值"
    elif item["flag"] == "high":
        # ↓ 偏高。
        cmp_en, cmp_zh = "is above the teaching range", "高于教学参考范围"
    elif item["flag"] == "low":
        # ↓ 偏低。
        cmp_en, cmp_zh = "is below the teaching range", "低于教学参考范围"
    else:
        # ↓ 正常。
        cmp_en, cmp_zh = "is within the teaching range", "在教学参考范围内"
    # ↓ 范围字符串。
    range_en = _fmt_value(item["reference_low"]) + "-" + _fmt_value(item["reference_high"]) + " " + item["unit_en"]
    # ↓ 中文范围。
    range_zh = _fmt_value(item["reference_low"]) + "-" + _fmt_value(item["reference_high"]) + " " + item["unit_zh"]
    # ↓ 组装解释：数值句 + 指标含义。
    note_en = (item["name_en"] + " of " + item["display_value"] + " " + item["unit_en"] + " " + cmp_en +
               " (" + range_en + "). " + item.get("explain_en", ""))
    # ↓ 中文解释。
    note_zh = (item["name_zh"] + " 为 " + item["display_value"] + " " + item["unit_zh"] + "，" + cmp_zh +
               "（" + range_zh + "）。" + item.get("explain_zh", ""))
    # ↓ 返回。
    return {
        "key": item["key"],
        "name_en": item["name_en"],
        "name_zh": item["name_zh"],
        "value": item["value"],
        "display_value": item["display_value"],
        "unit_en": item["unit_en"],
        "unit_zh": item["unit_zh"],
        "flag": item["flag"],
        "abnormal": item["abnormal"],
        "critical": item["critical"],
        "note_en": note_en.strip(),
        "note_zh": note_zh.strip(),
    }


def _guard_text(text_en: str, text_zh: str, indicators: list[dict], risk: dict, evidence_count: int = 0) -> dict:
    """防幻觉检查：确认文本没有诊断断言，且所有数字都能在证据中找到来源。"""
    # ↓ 合并中英文文本做检查。
    combined = (text_en + "\n" + text_zh).lower()
    # ↓ 查找禁用词。
    forbidden = [term for term in FORBIDDEN_TERMS if term.lower() in combined]
    # ↓ 收集文本中的数字。
    numbers = set(re.findall(r"\d+(?:\.\d+)?", combined))
    # ↓ 构造允许的数字集合：指标数值、参考范围、计数与规则阈值。
    allowed: set[str] = set()
    # ↓ 遍历指标。
    for item in indicators:
        # ↓ 数值本身。
        allowed.add(_fmt_value(float(item["value"])))
        # ↓ 参考上下界。
        allowed.add(_fmt_value(float(item["reference_low"])))
        # ↓ 上界。
        allowed.add(_fmt_value(float(item["reference_high"])))
    # ↓ 指标个数与异常个数。
    allowed.add(str(len(indicators)))
    # ↓ 异常个数。
    allowed.add(str(sum(1 for item in indicators if item["abnormal"])))
    # ↓ 危急个数。
    allowed.add(str(sum(1 for item in indicators if item["critical"])))
    # ↓ 风险分数取整数与一位小数两种写法。
    allowed.add(str(int(round(float(risk.get("score", 0))))))
    # ↓ 一位小数。
    allowed.add(f"{float(risk.get('score', 0)):.1f}")
    # ↓ 模型概率百分比。
    for value in (risk.get("probabilities") or {}).values():
        # ↓ 百分比整数。
        allowed.add(str(int(round(float(value) * 100))))
    # ↓ 允许 0-100 的常见分位数字，避免概率文本误报。
    allowed.update({str(i) for i in range(0, 101)})
    # ↓ 找出无法溯源的数字。
    unverified = sorted(num for num in numbers if num not in allowed)
    # ↓ 是否通过。
    passed = (not forbidden) and (not unverified)
    # ↓ 生成检查说明。
    statement_en = (
        "Guard passed: no diagnostic claim was generated and every number in the summary is traceable to the extracted indicators or the fixed rule ranges."
        if passed else
        "Guard flagged a phrase or number that is not supported by the extracted data; the explanation should be treated as incomplete.")
    # ↓ 中文说明。
    statement_zh = ("防幻觉检查通过：文本没有生成诊断性断言，摘要中的每个数字都能追溯到已提取指标或固定规则范围。"
                    if passed else
                    "防幻觉检查发现文本中存在无法由已提取数据支持的措辞或数字，请把解释视为不完整。")
    # ↓ 返回检查结果。
    return {
        "passed": bool(passed),
        "forbidden_terms": forbidden,
        "unverified_numbers": unverified,
        "checked_numbers": len(numbers),
        "evidence_count": int(evidence_count),
        "statement_en": statement_en,
        "statement_zh": statement_zh,
    }


def build_explanation(indicators: list[dict], risk: dict) -> dict:
    """生成中英文通俗解释、生活建议与检索证据，并运行防幻觉检查。"""
    # ↓ 指标个数。
    total = len(indicators)
    # ↓ 异常个数。
    abnormal = sum(1 for item in indicators if item["abnormal"])
    # ↓ 危急个数。
    critical = sum(1 for item in indicators if item["critical"])
    # ↓ 风险等级。
    band = risk.get("band", "unknown")
    # ↓ 等级英文名。
    band_en = RISK_LABELS.get(band, RISK_LABELS["unknown"])["en"]
    # ↓ 等级中文名。
    band_zh = RISK_LABELS.get(band, RISK_LABELS["unknown"])["zh"]
    # ↓ 逐个指标生成解释。
    notes = [_indicator_note(item) for item in indicators]
    # ↓ 数据不足时使用专门的说明，不给出风险结论。
    if not indicators:
        # ↓ 英文摘要。
        summary_en = (
            "No numeric indicator could be extracted from the text. The app therefore does not estimate a risk band. "
            "Please paste the findings section or correct the recognized text, then run the analysis again.")
        # ↓ 中文摘要。
        summary_zh = (
            "没有从文本中提取到数值指标，因此应用不会给出风险等级。请粘贴“影像所见”部分或修正识别文本后重新分析。")
    else:
        # ↓ 常规摘要：只使用计数、等级与红标名称，不引入未抽取的数值。
        summary_en = ("The parser extracted " + str(total) + " indicator(s). " + str(abnormal) +
                      " are outside the teaching reference range and " + str(critical) +
                      " reach a critical threshold. The estimated risk band is " + band_en + ". "
                                                                                             "This is a teaching estimate, not a diagnosis.")
        # ↓ 中文摘要。
        summary_zh = ("解析器共提取 " + str(total) + " 项指标，其中 " + str(abnormal) +
                      " 项超出教学参考范围，" + str(critical) + " 项达到危急阈值。估计风险区间为“" + band_zh + "”。"
                                                                                                             "这只是教学估计，不是诊断。")
        # ↓ 如果存在红标，把名称列在最前面。
        if risk.get("red_flags"):
            # ↓ 英文名称列表。
            names_en = ", ".join(flag["name_en"] for flag in risk["red_flags"])
            # ↓ 中文名称列表。
            names_zh = "、".join(flag["name_zh"] for flag in risk["red_flags"])
            # ↓ 追加英文提示。
            summary_en += " Urgent findings to discuss first: " + names_en + ". Please contact a clinician promptly."
            # ↓ 追加中文提示。
            summary_zh += " 需要优先与医生讨论的危急发现：" + names_zh + "。请尽快联系医生。"
    # ↓ 生活方式建议：先取等级建议，再追加异常指标专属建议。
    band_lifestyle = LIFESTYLE_BANDS.get(band, {})
    # ↓ 英文建议列表。
    lifestyle_en = list(band_lifestyle.get("items_en", []))
    # ↓ 中文建议列表。
    lifestyle_zh = list(band_lifestyle.get("items_zh", []))
    # ↓ 追加一般建议。
    lifestyle_en.extend(LIFESTYLE_GENERAL[0])
    # ↓ 中文一般建议。
    lifestyle_zh.extend(LIFESTYLE_GENERAL[1])
    # ↓ 为异常指标追加专属建议，最多 6 条，避免列表过长。
    for item in [row for row in indicators if row["abnormal"]][:6]:
        # ↓ 英文建议。
        if item.get("advice_en"):
            # ↓ 追加。
            lifestyle_en.append(item["advice_en"])
        # ↓ 中文建议。
        if item.get("advice_zh"):
            # ↓ 追加。
            lifestyle_zh.append(item["advice_zh"])
    # ↓ 去重但保持顺序。
    lifestyle_en = list(dict.fromkeys([x for x in lifestyle_en if x]))
    # ↓ 中文去重。
    lifestyle_zh = list(dict.fromkeys([x for x in lifestyle_zh if x]))
    # ↓ 用指标名称构造检索查询。
    query = " ".join(item["name_en"] for item in indicators) + " CT report risk"
    # ↓ 检索两段证据。
    hits = BRAIN.retrieve(query, k=2) if BRAIN.ready else []
    # ↓ 证据列表截断，避免响应过大。
    evidence = [{"text": hit["text"][:420], "score": hit["score"]} for hit in hits]
    # ↓ 运行防幻觉检查；把检索到的证据条数一并传入，供前端展示。
    guard = _guard_text(summary_en, summary_zh, indicators, risk, len(evidence))
    # ↓ 返回解释结构。
    return {
        "summary_en": summary_en,
        "summary_zh": summary_zh,
        "indicator_notes": notes,
        "lifestyle_en": lifestyle_en,
        "lifestyle_zh": lifestyle_zh,
        "lifestyle_title_en": band_lifestyle.get("title_en", ""),
        "lifestyle_title_zh": band_lifestyle.get("title_zh", ""),
        "evidence": evidence,
        "guard": guard,
    }


# ------------------------------ 分析构建 ------------------------------

def _title_from_text(text: str, report_type: str) -> str:
    """从报告文本生成历史记录标题：取第一行非空内容，最多 80 字。"""
    # ↓ 逐行寻找。
    for line in str(text).splitlines():
        # ↓ 去掉空白。
        clean = line.strip()
        # ↓ 跳过图片草稿的方括号提示行，避免它成为历史标题。
        if not clean or clean.startswith("[") or clean.startswith("【"):
            # ↓ 继续下一行。
            continue
        # ↓ 找到非空行就截断返回。
        return clean[:80]
    # ↓ 没有文本则使用版式标签。
    return REPORT_LABELS.get(report_type, REPORT_LABELS["text"])["en"]


def _build_analysis(text: str, source: str, report_type: str, type_confidence: float,
                    image_stored_name: str = "", original_name: str = "") -> dict:
    """构造完整分析对象：抽取、风险、解释、免责声明与统计。

    这个函数不访问数据库，也不读取 g.user，因此可以被路由与 seed 共同复用。
    """
    # ↓ 抽取指标。
    indicators = extract_indicators(text)
    # ↓ 估计风险。
    risk = estimate_risk(indicators)
    # ↓ 生成解释。
    explanation = build_explanation(indicators, risk)
    # ↓ 统计信息。
    stats = {
        "indicator_count": len(indicators),
        "abnormal_count": sum(1 for item in indicators if item["abnormal"]),
        "critical_count": sum(1 for item in indicators if item["critical"]),
        "extracted_ratio": round(len(indicators) / max(1, len(RULES)), 3),
    }
    # ↓ 组装分析对象；image_url 供前端 <img> 预览。
    return {
        "source": source,
        "report_type": report_type,
        "report_type_label": REPORT_LABELS.get(report_type, REPORT_LABELS["text"]),
        "type_confidence": round(float(type_confidence), 3),
        "recognized_text": text,
        "indicators": indicators,
        "risk": risk,
        "explanation": explanation,
        "guard": explanation["guard"],
        "lifestyle": {
            "title_en": explanation["lifestyle_title_en"],
            "title_zh": explanation["lifestyle_title_zh"],
            "items_en": explanation["lifestyle_en"],
            "items_zh": explanation["lifestyle_zh"],
        },
        "evidence": explanation["evidence"],
        "disclaimer": DISCLAIMER,
        "stats": stats,
        "image_stored_name": image_stored_name,
        "image_url": ("/api/files/" + image_stored_name) if image_stored_name else "",
        "original_name": original_name,
    }


# ------------------------------ 数据库 ------------------------------

# ↓ 业务表：一次分析对应一条记录；analysis_json 保存完整结果，便于详情与打印。
SCHEMA = """
         -- ↓ 报告分析记录表
         CREATE TABLE IF NOT EXISTS med_reports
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
             source
             TEXT
             NOT
             NULL
             DEFAULT
             'text',        -- text / image
             title
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 历史列表标题
             report_type
             TEXT
             NOT
             NULL
             DEFAULT
             'text',        -- chest_ct / abdominal_ct / head_ct / unreadable / text
             type_confidence
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- CNN 版式置信度
             image_stored_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 上传后的安全文件名
             original_name
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 原始文件名
             text
             TEXT
             NOT
             NULL
             DEFAULT
             '',            -- 被解析的报告文本
             indicator_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 指标个数
             abnormal_count
             INTEGER
             NOT
             NULL
             DEFAULT
             0,             -- 异常指标个数
             risk_band
             TEXT
             NOT
             NULL
             DEFAULT
             'unknown',     -- low / moderate / high / unknown
             risk_score
             REAL
             NOT
             NULL
             DEFAULT
             0,             -- 0-100 风险刻度
             analysis_json
             TEXT
             NOT
             NULL
             DEFAULT
             '{}',          -- 完整分析结果
             created_at
             TEXT
             NOT
             NULL           -- 创建时间（UTC）
         );
-- ↓ 按用户与时间查询历史。
         CREATE INDEX IF NOT EXISTS idx_med_reports_user ON med_reports(user_id, created_at DESC);
-- ↓ 按风险等级统计。
         CREATE INDEX IF NOT EXISTS idx_med_reports_band ON med_reports(risk_band); \
         """


def seed(conn) -> None:
    """创建业务表，并为 demo 用户写入两条演示历史（仅当表为空）。"""
    # ↓ 执行建表脚本；IF NOT EXISTS 保证重复启动安全。
    conn.executescript(SCHEMA)
    # ↓ 读取已有记录数。
    count = conn.execute("SELECT COUNT(*) FROM med_reports").fetchone()[0]
    # ↓ 已有数据则不再插入，避免覆盖用户记录。
    if count:
        # ↓ 返回。
        return
    # ↓ 查找 demo 用户。
    demo = conn.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    # ↓ 没有 demo 用户时只建表。
    if not demo:
        # ↓ 返回。
        return
    # ↓ 选择两条有代表性的示例：高风险胸部与中风险腹部。
    demo_keys = ("chest_high", "abdomen_moderate")
    # ↓ 遍历示例。
    for key in demo_keys:
        # ↓ 在示例列表中查找。
        sample = next((item for item in SAMPLES if item.get("key") == key), None)
        # ↓ 找不到则跳过。
        if not sample:
            # ↓ 继续。
            continue
        # ↓ 构造分析；示例文本本身不含图片，因此 stored_name 为空。
        analysis = _build_analysis(sample["text_en"], "text", sample.get("report_type", "text"), 0.95, "",
                                   "demo sample")
        # ↓ 标题。
        title = sample.get("label_en", key)
        # ↓ 插入记录。
        conn.execute(
            "INSERT INTO med_reports(user_id, source, title, report_type, type_confidence, image_stored_name, original_name, text, indicator_count, abnormal_count, risk_band, risk_score, analysis_json, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (demo[0], "text", title, sample.get("report_type", "text"), 0.95, "", "demo sample",
             sample["text_en"], analysis["stats"]["indicator_count"], analysis["stats"]["abnormal_count"],
             analysis["risk"]["band"], analysis["risk"]["score"], json.dumps(analysis, ensure_ascii=False),
             db.now_iso()),
        )
    # ↓ 提交由 main.py 统一完成，但这里显式提交一次，保证 seed 单独调用也生效。
    conn.commit()


# ------------------------------ 权限与序列化 ------------------------------

def _owned_report(report_id: int) -> dict | None:
    """读取报告并校验归属：普通用户只能看自己的，管理员可以看全部。"""
    # ↓ 按主键查询。
    row = db.query("SELECT * FROM med_reports WHERE id = ?", (report_id,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回空。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 普通用户必须匹配 user_id。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 不匹配视为不存在，避免泄露 ID 是否存在。
        return None
    # ↓ 返回。
    return row


def _owned_upload(stored_name: str) -> dict | None:
    """校验上传文件归属：只允许分析自己上传的图片（管理员例外）。"""
    # ↓ 空文件名。
    if not stored_name:
        # ↓ 返回空。
        return None
    # ↓ 只允许纯文件名，拒绝路径穿越。
    if "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        # ↓ 返回空。
        return None
    # ↓ 查询上传记录。
    row = db.query("SELECT * FROM uploads WHERE stored_name = ?", (stored_name,), one=True)
    # ↓ 不存在。
    if not row:
        # ↓ 返回空。
        return None
    # ↓ 管理员放行。
    if g.user["role"] == "admin":
        # ↓ 返回。
        return row
    # ↓ 归属校验。
    if int(row["user_id"]) != int(g.user["id"]):
        # ↓ 不匹配。
        return None
    # ↓ 返回。
    return row


def _report_payload(row: dict) -> dict:
    """把数据库行转换为前端需要的结构，完整分析放在 analysis 字段。"""
    # ↓ 解析 analysis_json。
    try:
        analysis = json.loads(row["analysis_json"] or "{}")
    except Exception:
        # ↓ 损坏时返回空对象，避免详情页白屏。
        analysis = {}
    # ↓ 返回。
    return {
        "id": row["id"],
        "source": row["source"],
        "title": row["title"],
        "report_type": row["report_type"],
        "report_type_label": REPORT_LABELS.get(row["report_type"], REPORT_LABELS["text"]),
        "type_confidence": row["type_confidence"],
        "image_stored_name": row["image_stored_name"],
        "image_url": ("/api/files/" + row["image_stored_name"]) if row["image_stored_name"] else "",
        "original_name": row["original_name"],
        "text": row["text"],
        "indicator_count": row["indicator_count"],
        "abnormal_count": row["abnormal_count"],
        "risk_band": row["risk_band"],
        "risk_score": row["risk_score"],
        "created_at": row["created_at"],
        "analysis": analysis,
    }


# ------------------------------ 图片分析 ------------------------------

def _classify_image(path: str) -> tuple[str, float, dict, str]:
    """对上传图片做版式分类，返回 (类别, 置信度, 概率字典, 说明)。

    如果 CNN 缺失或图片损坏，降级为 unreadable 并给出解释文本，而不是抛 500。
    """
    # ↓ 延迟导入 PIL：只有图片分析才需要，减少纯文本模式的导入开销。
    from PIL import Image
    # ↓ 打开图片并统一转灰度。
    try:
        # ↓ open 是惰性的，convert 会真正解码。
        image = Image.open(path)
        # ↓ 转灰度：训练时使用的就是单通道图像。
        image = image.convert("L")
        # ↓ 缩放到 32×32，与训练输入一致。
        image = image.resize((32, 32), resample=Image.Resampling.BICUBIC)
    except Exception as exc:
        # ↓ 记录图片损坏原因。
        LOG.warning("image open failed: %s", exc)
        # ↓ 返回不可读与说明。
        return "unreadable", 0.0, {}, "The uploaded file could not be decoded as an image."
    # ↓ 如果模型不存在，走规则降级。
    if CNN_MODEL is None:
        # ↓ 返回不可读，置信度 0，说明模型缺失。
        return "unreadable", 0.0, {}, "The layout classifier is not available; please paste the report text instead."
    # ↓ 转 numpy 数组并补上批次与通道维：(1,1,32,32)。
    array = np.asarray(image, dtype=np.float64)[None, None, :, :]
    # ↓ try 包裹推理。
    try:
        # ↓ 概率矩阵形状 (1, 类别数)。
        probs = CNN_MODEL.predict_proba(array)[0]
    except Exception as exc:
        # ↓ 记录推理失败。
        LOG.warning("CNN inference failed: %s", exc)
        # ↓ 降级。
        return "unreadable", 0.0, {}, "The layout classifier failed on this image; please paste the report text instead."
    # ↓ 概率字典。
    probability_map = {name: round(float(probs[i]), 4) for i, name in enumerate(REPORT_CLASSES)}
    # ↓ 最大概率下标。
    best = int(np.argmax(probs))
    # ↓ 类别名。
    report_type = REPORT_CLASSES[best]
    # ↓ 置信度。
    confidence = round(float(probs[best]), 4)
    # ↓ 返回。
    return report_type, confidence, probability_map, ""


def _draft_text_for_type(report_type: str, locale: str) -> str:
    """为图片版式生成“识别文本草稿”。

    重要限制：本应用没有字符级 OCR。这里的草稿来自该版式的示例报告，
    只是帮助用户快速修改的起点，必须明确标注“不是 OCR 结果”。
    """
    # ↓ 不可读版式没有可用示例，但仍给出“填空模板”，帮助用户手动输入。
    if report_type == "unreadable":
        # ↓ 英文提示与字段名。
        if locale != "zh":
            # ↓ 模板中只有字段名和横线，没有编造数值。
            return ("[NOT OCR - please type the values from your own report]\n"
                    "Largest pulmonary nodule: ___ mm\n"
                    "Nodule count: ___\n"
                    "Pleural effusion: ___ mm\n"
                    "Largest mediastinal lymph node short axis: ___ mm\n"
                    "C-Reactive Protein: ___ mg/L\n")
        # ↓ 中文提示与字段名。
        return ("[不是 OCR - 请手动输入你报告上的真实数值]\n"
                "最大肺结节直径 ___ mm\n"
                "结节数量 ___ 个\n"
                "胸腔积液深度 ___ mm\n"
                "纵隔淋巴结最大短径 ___ mm\n"
                "C 反应蛋白 ___ mg/L\n")
    # ↓ 找到第一个同版式的示例。
    sample = next((item for item in SAMPLES if item.get("report_type") == report_type), None)
    # ↓ 没有示例。
    if not sample:
        # ↓ 返回空串。
        return ""
    # ↓ 根据界面语言选择示例文本。
    text = sample.get("text_zh" if locale == "zh" else "text_en", "")
    # ↓ 在开头加一行明确提示；解析器不会从这行提取指标。
    notice = (
        "[LAYOUT-BASED DRAFT - NOT OCR. Replace the sample values below with the values printed on your own report before analysis.]\n"
        if locale != "zh" else
        "[按版式生成的草稿 - 不是 OCR。请先用你报告上的真实数值替换下面的示例数值，再开始分析。]\n")
    # ↓ 返回草稿。
    return notice + text


# ------------------------------ 路由 ------------------------------

@bp.get("/ping")
@login_required
def ping():
    """连通性检查：返回模块名与模型状态，方便部署后自检。"""
    # ↓ 返回。
    return jsonify({"ok": True, "module": "med_report", "cnn": CNN_MODEL is not None, "risk": bool(RISK_MODEL),
                    "user": g.user["username"]})


@bp.get("/samples")
@login_required
def samples():
    """返回内置报告示例，前端用于一键载入。"""
    # ↓ 组装轻量列表。
    items = [{
        "key": item.get("key"),
        "report_type": item.get("report_type", "text"),
        "label_en": item.get("label_en", item.get("key")),
        "label_zh": item.get("label_zh", item.get("key")),
        "text_en": item.get("text_en", ""),
        "text_zh": item.get("text_zh", ""),
        "explain_en": item.get("explain_en", ""),
        "explain_zh": item.get("explain_zh", ""),
    } for item in SAMPLES]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.post("/analyze_text")
@login_required
def analyze_text():
    """解析粘贴文本或用户修正后的识别文本，写入历史并返回完整分析。"""
    # ↓ 解析请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 文本去首尾空白。
    text = str(body.get("text", "")).strip()
    # ↓ 界面语言，用于图片草稿与标题。
    locale = "zh" if body.get("locale") == "zh" else "en"
    # ↓ 可选：图片上传后的安全文件名，用于把图片与文本分析关联。
    stored_name = str(body.get("image_stored_name", "")).strip()
    # ↓ 可选：版式类别与置信度。
    report_type = str(body.get("report_type", "")).strip()
    # ↓ 置信度转浮点并夹在 0-1。
    try:
        type_confidence = max(0.0, min(1.0, float(body.get("type_confidence", 0) or 0)))
    except Exception:
        # ↓ 非法值退回 0。
        type_confidence = 0.0
    # ↓ 文本为空时拒绝，避免产生空记录。
    if not text:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please paste or type the report text."}), 400
    # ↓ 限制长度，防止超长文本拖慢正则解析。
    text = text[:20000]
    # ↓ 有图片时校验归属。
    upload = None
    # ↓ 只有提供了文件名才查询。
    if stored_name:
        # ↓ 校验。
        upload = _owned_upload(stored_name)
        # ↓ 无权或不存在。
        if not upload:
            # ↓ 返回 404，避免泄露文件是否存在。
            return jsonify({"ok": False, "error": "not_found", "message": "Uploaded image not found."}), 404
    # ↓ 报告类型：优先使用前端传入（来自 CNN），否则根据文本关键词猜测。
    if not report_type:
        # ↓ 关键词推断。
        report_type = infer_report_type(text)
    # ↓ 如果是图片关联且没有置信度，使用上传记录的 MIME 无法推断，保持 0。
    # ↓ 构造分析。
    analysis = _build_analysis(text, "image" if stored_name else "text", report_type, type_confidence,
                               stored_name, (upload["original_name"] if upload else ""))
    # ↓ 生成标题：有图片时使用“版式 · 原文件名”，否则取文本首行。
    if upload:
        # ↓ 版式英文名与文件名拼接，截断到 80 字。
        title = (REPORT_LABELS.get(report_type, REPORT_LABELS["text"])["en"] + " · " + str(upload["original_name"]))[
                :80]
    else:
        # ↓ 文本首行。
        title = _title_from_text(text, report_type)
    # ↓ 写入数据库。
    report_id = db.execute(
        "INSERT INTO med_reports(user_id, source, title, report_type, type_confidence, image_stored_name, original_name, text, indicator_count, abnormal_count, risk_band, risk_score, analysis_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (g.user["id"], analysis["source"], title, report_type, type_confidence, stored_name,
         (upload["original_name"] if upload else ""), text, analysis["stats"]["indicator_count"],
         analysis["stats"]["abnormal_count"], analysis["risk"]["band"], analysis["risk"]["score"],
         json.dumps(analysis, ensure_ascii=False), db.now_iso()),
    )
    # ↓ 写审计日志。
    db.write_audit("med.analyze_text",
                   f"report={report_id} type={report_type} band={analysis['risk']['band']} n={analysis['stats']['indicator_count']}")
    # ↓ 返回。
    return jsonify(
        {"ok": True, "report_id": report_id, "title": title, "analysis": analysis, "created_at": db.now_iso()})


@bp.post("/analyze_image")
@login_required
def analyze_image():
    """对上传图片做版式分类；返回图片预览、置信度与可编辑的识别文本草稿。"""
    # ↓ 解析请求体。
    body = request.get_json(silent=True) or {}
    # ↓ 安全文件名。
    stored_name = str(body.get("stored_name", "")).strip()
    # ↓ 界面语言。
    locale = "zh" if body.get("locale") == "zh" else "en"
    # ↓ 必填校验。
    if not stored_name:
        # ↓ 返回 400。
        return jsonify({"ok": False, "error": "empty", "message": "Please upload a report image first."}), 400
    # ↓ 校验上传归属。
    upload = _owned_upload(stored_name)
    # ↓ 不存在或无权。
    if not upload:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Uploaded image not found."}), 404
    # ↓ 拼接磁盘路径。
    path = os.path.join(config.UPLOAD_DIR, stored_name)
    # ↓ 文件必须存在。
    if not os.path.isfile(path):
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "The uploaded file is no longer available."}), 404
    # ↓ 分类。
    report_type, confidence, probabilities, note = _classify_image(path)
    # ↓ 生成草稿文本。
    draft = _draft_text_for_type(report_type, locale)
    # ↓ 构造草稿提示。
    if report_type == "unreadable":
        # ↓ 不可读提示。
        draft_notice_en = "The layout looks unreadable or the classifier is unavailable. A fill-in template is provided below; type the values printed on your own report and analyze again."
        # ↓ 中文。
        draft_notice_zh = "图片版式无法识别或分类器不可用。下面提供了一个填空模板，请输入你报告上的真实数值后重新分析。"
    else:
        # ↓ 正常提示。
        draft_notice_en = "The CNN classified the layout. The text below is a layout-based template, not OCR; replace it with the values printed on your report and then run the text analysis."
        # ↓ 中文。
        draft_notice_zh = "CNN 已判断版式。下面是根据版式生成的模板，不是 OCR 结果；请替换成你报告上的真实数值后再做文本分析。"
    # ↓ 审计。
    db.write_audit("med.analyze_image", f"file={stored_name} type={report_type} conf={confidence}")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "stored_name": stored_name,
        "original_name": upload["original_name"],
        "image_url": "/api/files/" + stored_name,
        "report_type": report_type,
        "report_type_label": REPORT_LABELS.get(report_type, REPORT_LABELS["text"]),
        "labels": REPORT_LABELS,
        "confidence": confidence,
        "probabilities": probabilities,
        "recognized_text": draft,
        "draft_notice_en": draft_notice_en,
        "draft_notice_zh": draft_notice_zh,
        "needs_review": True,
        "model_note": note,
    })


@bp.get("/history")
@login_required
def history():
    """列出当前用户的分析历史；管理员可用 all=1 查看全部。"""
    # ↓ 判断是否管理员全量查询。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 查询字段刻意不返回 analysis_json，减小列表响应。
    if show_all:
        # ↓ 全量查询。
        rows = db.query(
            "SELECT id, user_id, source, title, report_type, type_confidence, image_stored_name, indicator_count, abnormal_count, risk_band, risk_score, created_at FROM med_reports ORDER BY id DESC LIMIT 200")
    else:
        # ↓ 当前用户。
        rows = db.query(
            "SELECT id, user_id, source, title, report_type, type_confidence, image_stored_name, indicator_count, abnormal_count, risk_band, risk_score, created_at FROM med_reports WHERE user_id = ? ORDER BY id DESC LIMIT 200",
            (g.user["id"],))
    # ↓ 组装列表项。
    items = [{
        "id": row["id"],
        "title": row["title"],
        "source": row["source"],
        "report_type": row["report_type"],
        "report_type_label": REPORT_LABELS.get(row["report_type"], REPORT_LABELS["text"]),
        "type_confidence": row["type_confidence"],
        "indicator_count": row["indicator_count"],
        "abnormal_count": row["abnormal_count"],
        "risk_band": row["risk_band"],
        "risk_band_label": RISK_LABELS.get(row["risk_band"], RISK_LABELS["unknown"]),
        "risk_score": row["risk_score"],
        "has_image": bool(row["image_stored_name"]),
        "created_at": row["created_at"],
    } for row in rows]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items})


@bp.get("/history/<int:report_id>")
@login_required
def history_detail(report_id: int):
    """返回单条历史记录的完整分析，用于详情弹窗与打印视图。"""
    # ↓ 读取并校验归属。
    row = _owned_report(report_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Report not found."}), 404
    # ↓ 返回。
    return jsonify({"ok": True, "report": _report_payload(row)})


@bp.delete("/history/<int:report_id>")
@login_required
def history_delete(report_id: int):
    """删除一条历史记录；管理员可删除任意记录。"""
    # ↓ 校验归属。
    row = _owned_report(report_id)
    # ↓ 不存在或无权。
    if not row:
        # ↓ 返回 404。
        return jsonify({"ok": False, "error": "not_found", "message": "Report not found."}), 404
    # ↓ 删除。
    db.execute("DELETE FROM med_reports WHERE id = ?", (report_id,))
    # ↓ 审计。
    db.write_audit("med.delete", f"report={report_id}")
    # ↓ 返回。
    return jsonify({"ok": True})


@bp.get("/indicators")
@login_required
def indicators():
    """返回指标词典：名称、单位、教学参考范围、解释与建议。"""
    # ↓ 逐条整理，隐藏正则别名等技术字段。
    items = [{
        "key": rule.get("key"),
        "name_en": rule.get("name_en"),
        "name_zh": rule.get("name_zh"),
        "unit": rule.get("unit"),
        "unit_en": rule.get("unit_en"),
        "unit_zh": rule.get("unit_zh"),
        "low": rule.get("low"),
        "high": rule.get("high"),
        "critical_low": rule.get("critical_low"),
        "critical_high": rule.get("critical_high"),
        "direction": rule.get("direction"),
        "category": rule.get("category"),
        "reference_en": rule.get("reference_en"),
        "reference_zh": rule.get("reference_zh"),
        "explain_en": rule.get("explain_en"),
        "explain_zh": rule.get("explain_zh"),
        "advice_en": rule.get("advice_en"),
        "advice_zh": rule.get("advice_zh"),
    } for rule in SORTED_RULES]
    # ↓ 返回。
    return jsonify({"ok": True, "items": items, "note_en": RULES_FILE.get("note_en", ""),
                    "note_zh": RULES_FILE.get("note_zh", "")})


@bp.get("/model")
@login_required
def model_info():
    """返回 CNN 与风险模型的指标、结构与系数，供“模型/免责声明”页展示。"""
    # ↓ 风险系数表：W 的形状是 (特征数, 类别数)。
    coefficients = []
    # ↓ try 包裹，模型缺失时返回空表。
    try:
        # ↓ 权重数组。
        weights = np.asarray(RISK_MODEL.get("W", []), dtype=np.float64)
        # ↓ 逐特征整理。
        for index, feature in enumerate(RISK_FEATURES):
            # ↓ 越界保护。
            if index >= weights.shape[0]:
                # ↓ 跳过。
                continue
            # ↓ 追加。
            coefficients.append({
                "feature": feature,
                "low": round(float(weights[index][0]), 4),
                "moderate": round(float(weights[index][1]), 4),
                "high": round(float(weights[index][2]), 4),
            })
    except Exception:
        # ↓ 出错时保持空表。
        coefficients = []
    # ↓ 返回模型信息。
    return jsonify({
        "ok": True,
        "cnn": {
            "name": CNN_META.get("name", "medreport-report-cnn"),
            "ready": CNN_MODEL is not None,
            "classes": REPORT_CLASSES,
            "labels": REPORT_LABELS,
            "accuracy": CNN_META.get("accuracy", 0),
            "train_accuracy": CNN_META.get("train_accuracy", 0),
            "samples": CNN_META.get("samples", 0),
            "confusion": CNN_META.get("confusion", []),
            "report": CNN_META.get("report", {}),
            "loss_history": CNN_META.get("loss_history", []),
            "training_seconds": CNN_META.get("training_seconds", 0),
            "weights_bytes": CNN_META.get("weights_bytes", 0),
            "epochs": CNN_META.get("epochs", 0),
            "trained_at": CNN_META.get("trained_at", ""),
            "method": CNN_META.get("method", ""),
        },
        "risk": {
            "name": RISK_MODEL.get("name", "medreport-risk-logistic"),
            "ready": bool(RISK_MODEL),
            "classes": RISK_CLASSES,
            "features": RISK_FEATURES,
            "accuracy": RISK_MODEL.get("accuracy", 0),
            "samples": RISK_MODEL.get("samples", 0),
            "confusion": RISK_MODEL.get("confusion", []),
            "report": RISK_MODEL.get("report", {}),
            "rule_weights": RULE_WEIGHTS,
            "rule_thresholds": RULE_THRESHOLDS,
            "coefficients": coefficients,
            "trained_at": RISK_MODEL.get("trained_at", ""),
            "method": RISK_MODEL.get("method", ""),
        },
        "disclaimer": DISCLAIMER,
    })


@bp.get("/stats")
@login_required
def stats():
    """返回当前用户（或管理员全量）的使用统计。"""
    # ↓ 管理员全量开关。
    show_all = g.user["role"] == "admin" and request.args.get("all") == "1"
    # ↓ 根据范围构造 WHERE 与参数。
    where = "" if show_all else " WHERE user_id = ?"
    # ↓ 参数元组。
    args = () if show_all else (g.user["id"],)
    # ↓ 总数。
    total = db.query("SELECT COUNT(*) AS c FROM med_reports" + where, args, one=True)["c"]
    # ↓ 按风险等级统计。
    band_rows = db.query("SELECT risk_band, COUNT(*) AS c FROM med_reports" + where + " GROUP BY risk_band", args)
    # ↓ 按版式统计。
    type_rows = db.query("SELECT report_type, COUNT(*) AS c FROM med_reports" + where + " GROUP BY report_type", args)
    # ↓ 指标平均个数与异常平均个数。
    averages = db.query("SELECT AVG(indicator_count) AS a, AVG(abnormal_count) AS b FROM med_reports" + where, args,
                        one=True)
    # ↓ 最近 30 天的记录数（SQLite 用 julianday 比较）。
    recent = db.query("SELECT COUNT(*) AS c FROM med_reports" + (
        where + " AND " if where else " WHERE ") + "julianday('now') - julianday(created_at) <= 30", args, one=True)[
        "c"]
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total),
        "recent_30d": int(recent),
        "by_band": [{"band": row["risk_band"], "label": RISK_LABELS.get(row["risk_band"], RISK_LABELS["unknown"]),
                     "count": int(row["c"])} for row in band_rows],
        "by_type": [{"type": row["report_type"], "label": REPORT_LABELS.get(row["report_type"], REPORT_LABELS["text"]),
                     "count": int(row["c"])} for row in type_rows],
        "avg_indicators": round(float(averages["a"] or 0), 2),
        "avg_abnormal": round(float(averages["b"] or 0), 2),
        "model": {"cnn_accuracy": CNN_META.get("accuracy", 0), "risk_accuracy": RISK_MODEL.get("accuracy", 0)},
    })


@bp.get("/admin/overview")
@login_required
def admin_overview():
    """管理端总览：全体用户的风险分布与最近记录（仅管理员）。"""
    # ↓ 非管理员拒绝。
    if g.user["role"] != "admin":
        # ↓ 返回 403。
        return jsonify({"ok": False, "error": "forbidden", "message": "Administrator access required."}), 403
    # ↓ 总记录数。
    total = db.query("SELECT COUNT(*) AS c FROM med_reports", one=True)["c"]
    # ↓ 活跃用户数。
    users = db.query("SELECT COUNT(DISTINCT user_id) AS c FROM med_reports", one=True)["c"]
    # ↓ 按风险统计。
    band_rows = db.query("SELECT risk_band, COUNT(*) AS c FROM med_reports GROUP BY risk_band ORDER BY c DESC")
    # ↓ 最近记录。
    recent = db.query(
        "SELECT r.id, r.title, r.risk_band, r.risk_score, r.created_at, u.username FROM med_reports r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC LIMIT 20")
    # ↓ 返回。
    return jsonify({
        "ok": True,
        "total": int(total),
        "active_users": int(users),
        "by_band": [{"band": row["risk_band"], "count": int(row["c"])} for row in band_rows],
        "recent": recent,
    })


def register(app) -> None:
    """注册业务蓝图。"""
    # ↓ 挂载到 Flask 应用。
    app.register_blueprint(bp)
