# -*- coding: utf-8 -*-
# ↑ UTF-8 编码：脚本里包含中文语料、中文注释与中文路径，必须固定编码。
"""
train_translator.py —— TravelLingo 的离线训练脚本（可重复运行）。

它一次性完成四件事：
1. 读取 data_seed 下的场景、短语与双语语料，构建短语表；
2. 训练英文词级三元模型与中文汉字级三元模型（绝对折扣 + 插值平滑），
   并在留出集上计算困惑度；
3. 训练“场景/意图”多项式朴素贝叶斯分类器，用 5 折交叉验证报告准确率；
4. 用内置的共振峰/正弦合成器生成“合成语音模板”（无需麦克风），
   计算 MFCC 特征并用 DTW 评测模板匹配的分离度，保存 npz 与示例 WAV。

产物（全部在 models/ 下）：
- translation_model.json  短语表 + 两个 N-gram 模型；
- intent_model.json       场景分类器与关键词；
- asr_templates.npz       预计算的 MFCC 模板（定长补零 + 长度）；
- asr_meta.json           ASR 参数与评测指标；
- translation_eval.json   用运行时代码回放的短语准确率（阶段 B 生成）；
- model_card.json         汇总指标，前端“方法/关于”页面直接展示；
- samples/*.wav           6 个可直接上传的示例音频。

运行方式：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_translator.py
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 读写 JSON 模型。
import math  # ↑ 三角函数、对数。
import os  # ↑ 路径拼接。
import random  # ↑ 交叉验证打乱顺序。
import re  # ↑ 正则：生成英文拼写错误变体时查找长单词。
import sys  # ↑ 修改模块搜索路径，让脚本能导入 app 包。
import time  # ↑ 记录训练耗时。
import zlib  # ↑ 稳定的哈希种子（Python 的 hash 每次进程随机，不能用于可复现实验）。

import numpy as np  # ↑ 合成语音、特征矩阵与评测。

# ↓ 项目根目录：本文件位于 <root>/ml/train_translator.py，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入模块搜索路径，保证脚本在任意工作目录下都能 import app.core.*。
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ↓ 导入自己实现的音频前端（WAV/MFCC/DTW/写 WAV）。
from app.core import audio  # noqa: E402  （延迟导入是刻意的，先保证 sys.path 正确）
# ↓ 导入平滑 N-gram 与朴素贝叶斯。
from app.core import textlm  # noqa: E402

# ↓ 数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 示例音频目录。
SAMPLE_DIR = os.path.join(MODEL_DIR, "samples")
# ↓ 固定随机种子，保证每次训练结果一致，方便老师复现。
RANDOM_SEED = 42
# ↓ 合成语音采样率与运行时一致。
SYNTH_SR = audio.TARGET_SR


def load_json(name: str):
    """从 data_seed 读取 JSON 文件。"""
    # ↓ 完整路径。
    path = os.path.join(SEED_DIR, name)
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 返回解析结果。
        return json.load(fh)


def save_json(path: str, payload: dict) -> None:
    """把字典写成 UTF-8 JSON（保留中文，缩进 1 便于人工检查）。"""
    # ↓ 确保父目录存在。
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # ↓ 写入。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(payload, fh, ensure_ascii=False, indent=1)


# ==========================================================================
# 一、文本模型：短语表 + 词级/字级 N-gram
# ==========================================================================

def build_translation_model(phrases: list[dict], scenarios: list[dict], corpus: dict) -> dict:
    """构建翻译模型文件所需的结构。

    说明：短语表是“检索式翻译”的主干；N-gram 负责给组合译文打流畅度分，
    并在短语表未命中时帮助排序候选。这样既保证常用句 100% 准确，
    又保留统计模型的可解释性与泛化味道。
    """
    # ↓ 英文训练句子：短语英文 + 语料英文（语料包含短语表之外的替代表达）。
    en_sentences = [p["en"] for p in phrases] + list(corpus.get("en", []))
    # ↓ 中文训练句子。
    zh_sentences = [p["zh"] for p in phrases] + list(corpus.get("zh", []))
    # ↓ 英文留出集：每隔 5 句取 1 句，模拟“没见过的表达”。
    en_test = en_sentences[::5]
    # ↓ 英文训练集：其余句子。
    en_train = [s for i, s in enumerate(en_sentences) if i % 5 != 0]
    # ↓ 中文留出集。
    zh_test = zh_sentences[::5]
    # ↓ 中文训练集。
    zh_train = [s for i, s in enumerate(zh_sentences) if i % 5 != 0]
    # ↓ 词级三元模型：discount=0.75，alpha=0.2 是小型语料上比较稳的默认值。
    en_lm_eval = textlm.NGramLM(order=3, tokenizer="word", discount=0.75, alpha=0.2).train(en_train)
    # ↓ 在留出集上计算困惑度。
    en_test_ppl = en_lm_eval.corpus_perplexity(en_test)
    # ↓ 字级三元模型。
    zh_lm_eval = textlm.NGramLM(order=3, tokenizer="char", discount=0.75, alpha=0.2).train(zh_train)
    # ↓ 中文留出集困惑度。
    zh_test_ppl = zh_lm_eval.corpus_perplexity(zh_test)
    # ↓ 最终模型用全部句子重新训练，保证上线时见过所有领域表达。
    en_lm = textlm.NGramLM(order=3, tokenizer="word", discount=0.75, alpha=0.2).train(en_sentences)
    # ↓ 中文最终模型。
    zh_lm = textlm.NGramLM(order=3, tokenizer="char", discount=0.75, alpha=0.2).train(zh_sentences)
    # ↓ 训练集困惑度（用于对比，说明留出集更严格）。
    en_train_ppl = en_lm.corpus_perplexity(en_sentences)
    # ↓ 中文训练集困惑度。
    zh_train_ppl = zh_lm.corpus_perplexity(zh_sentences)
    # ↓ 场景统计。
    scenario_counts = {}
    # ↓ 逐短语累计。
    for p in phrases:
        # ↓ 计数。
        scenario_counts[p["scenario"]] = scenario_counts.get(p["scenario"], 0) + 1
    # ↓ 返回完整模型字典。
    return {
        "version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "phrase_table": phrases,
        "scenario_counts": scenario_counts,
        "lm_en": en_lm.to_dict(),
        "lm_zh": zh_lm.to_dict(),
        "lm_metrics": {
            "en": {"order": 3, "tokenizer": "word", "smoothing": "absolute discounting + interpolation",
                   "discount": 0.75, "alpha": 0.2, "train_perplexity": en_train_ppl, "test_perplexity": en_test_ppl,
                   "train_sentences": len(en_sentences), "test_sentences": len(en_test)},
            "zh": {"order": 3, "tokenizer": "char", "smoothing": "absolute discounting + interpolation",
                   "discount": 0.75, "alpha": 0.2, "train_perplexity": zh_train_ppl, "test_perplexity": zh_test_ppl,
                   "train_sentences": len(zh_sentences), "test_sentences": len(zh_test)},
        },
        "scenarios": scenarios,
        "notes": "Phrase table handles curated travel sentences; n-gram models score fluency and rank composed candidates.",
    }


# ==========================================================================
# 二、场景/意图分类器
# ==========================================================================

def build_intent_model(phrases: list[dict], scenarios: list[dict]) -> dict:
    """训练场景分类器，并用“按短语分组”的 5 折交叉验证评估。

    关键细节：
    1. 同一短语的中文与英文必须分到同一折，否则同一句的两种语言分别出现在
       训练集与测试集，会让准确率虚高；这里以短语 id 为单位分折。
    2. 预测时采用“朴素贝叶斯对数似然 + 关键词命中数 × 权重”的混合打分。
       关键词来自 scenarios.json，属于人工设计的领域先验，不是从测试折里偷看答案；
       它能在小语料下稳定抓住“医院/地铁/菜单”等强信号，并在界面上可解释。
    """
    # ↓ 关键词权重：5.0 是在本数据集上兼顾准确率与稳定性的取值。
    keyword_weight = 5.0
    # ↓ 场景 id -> 关键词列表。
    keyword_sets = {s.get("id", ""): list(s.get("keywords", [])) for s in scenarios}
    # ↓ 构造样本：中文与英文都作为独立输入，但共享同一个短语 id。
    docs = []
    # ↓ 逐短语。
    for p in phrases:
        # ↓ 中文样本。
        docs.append({"id": p["id"], "text": p["zh"], "label": p["scenario"]})
        # ↓ 英文样本。
        docs.append({"id": p["id"], "text": p["en"], "label": p["scenario"]})
    # ↓ 按短语分组：id -> 该短语的文档列表。
    groups = {}
    # ↓ 遍历。
    for doc in docs:
        # ↓ 追加。
        groups.setdefault(doc["id"], []).append(doc)
    # ↓ 短语 id 列表并排序，保证可复现。
    group_ids = sorted(groups.keys())
    # ↓ 用固定种子打乱。
    random.Random(RANDOM_SEED).shuffle(group_ids)
    # ↓ 分折：id 轮流转到 5 个折。
    folds = [[] for _ in range(5)]
    # ↓ 逐个短语。
    for index, gid in enumerate(group_ids):
        # ↓ 把该短语的所有文档放进同一折。
        folds[index % 5].extend(groups[gid])

    def keyword_hits(text: str, scenario_id: str) -> int:
        """统计一个场景在文本中命中的关键词数量。"""
        # ↓ 小写文本用于英文关键词。
        low = (text or "").lower()
        # ↓ 计数。
        count = 0
        # ↓ 逐关键词。
        for keyword in keyword_sets.get(scenario_id, []):
            # ↓ 空值跳过。
            if not keyword:
                continue
            # ↓ 中文直接包含，英文忽略大小写。
            if keyword in text or keyword.lower() in low:
                # ↓ 累加。
                count += 1
        # ↓ 返回。
        return count

    # ↓ 交叉验证准确率列表（混合模型）。
    fold_accuracies = []
    # ↓ 纯朴素贝叶斯准确率列表（用于对比说明关键词层的作用）。
    nb_fold_accuracies = []
    # ↓ 汇总的混淆矩阵：真实 -> 预测 -> 次数。
    confusion = {s["id"]: {t["id"]: 0 for t in scenarios} for s in scenarios}
    # ↓ 每个类别的测试样本数与正确数。
    per_class_total = {}
    # ↓ 每个类别正确数。
    per_class_correct = {}
    # ↓ 逐折训练与测试。
    for fold in range(5):
        # ↓ 测试集。
        test_docs = folds[fold]
        # ↓ 训练集：其它折。
        train_docs = [d for i, f in enumerate(folds) if i != fold for d in f]
        # ↓ 创建并训练分类器。
        model = textlm.NaiveBayesText(alpha=1.0).train([d["text"] for d in train_docs],
                                                       [d["label"] for d in train_docs])
        # ↓ 本折正确数（混合）。
        correct = 0
        # ↓ 本折正确数（纯 NB）。
        nb_correct = 0
        # ↓ 逐测试样本。
        for doc in test_docs:
            # ↓ 纯 NB 概率。
            nb_probs = model.predict_proba(doc["text"])
            # ↓ 纯 NB 预测。
            nb_pred = max(nb_probs, key=nb_probs.get) if nb_probs else ""
            # ↓ 纯 NB 命中计数。
            if nb_pred == doc["label"]:
                nb_correct += 1
            # ↓ 混合分数：对数概率 + 关键词命中 × 权重。
            scores = {cid: math.log(max(prob, 1e-9)) + keyword_weight * keyword_hits(doc["text"], cid)
                      for cid, prob in nb_probs.items()}
            # ↓ 混合预测。
            predicted = max(scores, key=scores.get) if scores else ""
            # ↓ 统计混淆矩阵。
            confusion[doc["label"]][predicted] = confusion[doc["label"]].get(predicted, 0) + 1
            # ↓ 记录类别总数。
            per_class_total[doc["label"]] = per_class_total.get(doc["label"], 0) + 1
            # ↓ 命中。
            if predicted == doc["label"]:
                # ↓ 正确数。
                correct += 1
                # ↓ 类别正确数。
                per_class_correct[doc["label"]] = per_class_correct.get(doc["label"], 0) + 1
        # ↓ 本折准确率。
        fold_accuracies.append(correct / max(1, len(test_docs)))
        # ↓ 纯 NB 本折准确率。
        nb_fold_accuracies.append(nb_correct / max(1, len(test_docs)))
    # ↓ 用全部样本训练最终模型（只保存 NB 参数；关键词在推理时叠加）。
    final_model = textlm.NaiveBayesText(alpha=1.0).train([d["text"] for d in docs], [d["label"] for d in docs])
    # ↓ 每个类别召回率。
    per_class = {}
    # ↓ 逐场景。
    for s in scenarios:
        # ↓ 类别 id。
        cid = s["id"]
        # ↓ 总数。
        total = per_class_total.get(cid, 0)
        # ↓ 正确数。
        hit = per_class_correct.get(cid, 0)
        # ↓ 保存。
        per_class[cid] = {"total": total, "correct": hit, "recall": round(hit / total, 4) if total else 0.0}
    # ↓ 返回模型文件内容。
    return {
        "version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "algorithm": "multinomial naive Bayes + scenario keyword prior",
        "alpha": 1.0,
        "keyword_weight": keyword_weight,
        "classes": final_model.classes,
        "log_prior": final_model.log_prior,
        "token_counts": final_model.token_counts,
        "class_totals": final_model.class_totals,
        "vocab": sorted(final_model.vocab),
        "keywords": final_model.keywords,
        "metrics": {
            "cv_folds": 5,
            "cv_accuracy": round(sum(fold_accuracies) / len(fold_accuracies), 4),
            "nb_only_cv_accuracy": round(sum(nb_fold_accuracies) / len(nb_fold_accuracies), 4),
            "fold_accuracies": [round(v, 4) for v in fold_accuracies],
            "per_class": per_class,
            "confusion": confusion,
            "train_docs": len(docs),
            "evaluation": "5-fold cross validation grouped by phrase id; prediction = naive Bayes log-likelihood + 5.0 * scenario keyword hits",
        },
    }


# ==========================================================================
# 三、合成语音：共振峰/正弦源（无需麦克风）
# ==========================================================================

# ↓ 元音共振峰表（F1, F2, F3），单位 Hz；数值取自语音学教材中成年男声的近似中心值。
VOWEL_FORMANTS = {
    "a": (800.0, 1200.0, 2600.0),
    "e": (500.0, 1500.0, 2500.0),
    "i": (300.0, 2300.0, 3000.0),
    "o": (500.0, 850.0, 2500.0),
    "u": (320.0, 800.0, 2300.0),
    "v": (300.0, 1800.0, 2300.0),  # ü
    "n": (300.0, 1000.0, 2400.0),  # 鼻音尾
}
# ↓ 带声调符号的拼音字母 -> (基本字母, 声调)。
ACCENT_TONES = {
    "ā": ("a", 1), "á": ("a", 2), "ǎ": ("a", 3), "à": ("a", 4),
    "ē": ("e", 1), "é": ("e", 2), "ě": ("e", 3), "è": ("e", 4),
    "ī": ("i", 1), "í": ("i", 2), "ǐ": ("i", 3), "ì": ("i", 4),
    "ō": ("o", 1), "ó": ("o", 2), "ǒ": ("o", 3), "ò": ("o", 4),
    "ū": ("u", 1), "ú": ("u", 2), "ǔ": ("u", 3), "ù": ("u", 4),
    "ǖ": ("v", 1), "ǘ": ("v", 2), "ǚ": ("v", 3), "ǜ": ("v", 4),
    "ń": ("n", 2), "ň": ("n", 3), "ǹ": ("n", 4), "ḿ": ("m", 2),
}
# ↓ 声母表：按长度降序，保证 zh/ch/sh 先于 z/c/s 匹配。
INITIALS = ["zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l",
            "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w"]
# ↓ 擦音：产生持续噪声。
FRICATIVES = {"s", "sh", "x", "f", "h"}
# ↓ 塞擦音：短促爆破 + 摩擦。
AFFRICATES = {"z", "zh", "c", "ch", "j", "q"}
# ↓ 塞音：短静音 + 爆破。
PLOSIVES = {"b", "p", "d", "t", "g", "k"}
# ↓ 鼻音/边音：低幅有声起始。
SONORANTS = {"m", "n", "l", "r"}


def parse_pinyin(pinyin: str) -> list[tuple[str, int]]:
    """把带声调符号的拼音字符串解析为 [(无调音节, 声调)]。

    例：'Nǐ hǎo, qǐng' -> [('ni', 3), ('hao', 3), ('qing', 3)]
    """
    # ↓ 结果。
    syllables = []
    # ↓ 按空白切分。
    for raw in pinyin.replace(",", " ").replace(".", " ").replace("，", " ").replace("。", " ").split():
        # ↓ 基本字母。
        base = []
        # ↓ 声调；默认轻声 5。
        tone = 5
        # ↓ 逐字符转换。
        for ch in raw:
            # ↓ 小写化，保证大写首字母也能识别。
            low = ch.lower()
            # ↓ 命中带调字母。
            if low in ACCENT_TONES:
                # ↓ 基本字母与声调。
                letter, t = ACCENT_TONES[low]
                # ↓ 追加。
                base.append(letter)
                # ↓ 记录声调。
                tone = t
            # ↓ 普通字母。
            elif low.isalpha() and low.isascii():
                # ↓ 追加。
                base.append(low)
        # ↓ 得到无调音节。
        syllable = "".join(base)
        # ↓ 非空才加入。
        if syllable:
            syllables.append((syllable, tone))
    # ↓ 返回。
    return syllables


def split_initial_final(syllable: str) -> tuple[str, str]:
    """拆分声母与韵母，并处理 j/q/x/y + u 实际读 ü 的规则。"""
    # ↓ 默认声母为空（零声母）。
    initial = ""
    # ↓ 逐个候选声母。
    for cand in INITIALS:
        # ↓ 命中。
        if syllable.startswith(cand):
            # ↓ 保存。
            initial = cand
            # ↓ 结束。
            break
    # ↓ 韵母。
    final = syllable[len(initial):]
    # ↓ j/q/x/y 后的 u 实际是 ü，这里统一映射到 v 以便选择共振峰。
    if initial in ("j", "q", "x", "y") and final.startswith("u"):
        # ↓ u -> v。
        final = "v" + final[1:]
    # ↓ yue/yuan 等已由上面处理；y 后的 i 保持 i。
    # ↓ 返回。
    return initial, final


def vowel_sequence(final: str) -> list[str]:
    """从韵母中提取元音序列（用于共振峰插值）。

    例：'iao' -> ['i','a','u']；'ang' -> ['a','n']；'iu' -> ['i','u']。
    """
    # ↓ 提取元音字符；v 代表 ü。
    vowels = [ch for ch in final if ch in "aeiouv"]
    # ↓ 没有元音时用中央元音 e 兜底。
    if not vowels:
        vowels = ["e"]
    # ↓ 鼻音尾：韵母以 n/ng 结尾时补一个鼻音目标。
    if final.endswith("n"):
        vowels.append("n")
    # ↓ 返回。
    return vowels


def formant_trajectory(vowels: list[str], n: int) -> np.ndarray:
    """生成三条共振峰随时间的轨迹，形状 [n, 3]。"""
    # ↓ 单点时间轴。
    points = np.linspace(0.0, 1.0, num=max(1, len(vowels)))
    # ↓ 目标时间轴。
    t = np.linspace(0.0, 1.0, num=n)
    # ↓ 每个共振峰的轨迹。
    tracks = []
    # ↓ 三个共振峰。
    for index in range(3):
        # ↓ 各元音的目标频率。
        values = [VOWEL_FORMANTS.get(v, VOWEL_FORMANTS["e"])[index] for v in vowels]
        # ↓ 线性插值。
        tracks.append(np.interp(t, points, values))
    # ↓ 堆叠成 [n,3]。
    return np.stack(tracks, axis=1)


def tone_contour(tone: int, n: int) -> np.ndarray:
    """返回声调的相对基频曲线（乘到基础 F0 上）。

    普通话四声 + 轻声的简化走势：
    1 声高平、2 声中升、3 声降升、4 声高降、5 声轻短。
    """
    # ↓ 声调 -> 归一化转折点。
    shapes = {
        1: [1.0, 1.0],
        2: [0.82, 1.18],
        3: [0.92, 0.72, 1.02],
        4: [1.18, 0.78],
        5: [0.95, 0.9],
    }
    # ↓ 取曲线。
    shape = shapes.get(tone, shapes[5])
    # ↓ 插值到 n 点。
    return np.interp(np.linspace(0.0, 1.0, num=n), np.linspace(0.0, 1.0, num=len(shape)), shape)


def synth_voiced(f0_track: np.ndarray, formants: np.ndarray, sr: int, rng: np.random.Generator) -> np.ndarray:
    """用“谐波正弦源 + 共振峰包络”合成有声段。

    做法：每 5 ms 取一帧，按当前 F0 生成 1..K 次谐波，
    谐波幅度由 F1/F2/F3 的高斯包络决定，再加频谱倾斜；
    帧间用汉宁窗重叠相加，得到连续的类语音波形。
    """
    # ↓ 采样点数。
    n = len(f0_track)
    # ↓ 输出。
    out = np.zeros(n, dtype=np.float32)
    # ↓ 帧长 10 ms。
    frame_len = int(0.010 * sr)
    # ↓ 帧移 5 ms（50% 重叠）。
    hop = max(1, frame_len // 2)
    # ↓ 汉宁窗。
    window = np.hanning(frame_len).astype(np.float32)
    # ↓ 逐帧合成。
    for start in range(0, n, hop):
        # ↓ 本帧结束位置。
        end = min(n, start + frame_len)
        # ↓ 实际长度。
        length = end - start
        # ↓ 太短则跳过。
        if length < 8:
            continue
        # ↓ 帧中心对应的 F0。
        center = min(n - 1, start + length // 2)
        # ↓ 基频。
        f0 = float(f0_track[center])
        # ↓ 三个共振峰中心。
        f1, f2, f3 = formants[center]
        # ↓ 局部时间。
        t = np.arange(length, dtype=np.float32) / float(sr)
        # ↓ 本帧信号。
        signal = np.zeros(length, dtype=np.float32)
        # ↓ 最大谐波次数：不超过 4 kHz，也不超过 30 次（控制计算量）。
        max_k = int(min(30, max(1, 4000.0 / max(f0, 60.0))))
        # ↓ 逐个谐波。
        for k in range(1, max_k + 1):
            # ↓ 谐波频率。
            freq = k * f0
            # ↓ 共振峰包络：三个高斯峰。
            env = 0.035
            # ↓ F1。
            env += 1.0 * math.exp(-0.5 * ((freq - f1) / 90.0) ** 2)
            # ↓ F2。
            env += 0.75 * math.exp(-0.5 * ((freq - f2) / 110.0) ** 2)
            # ↓ F3。
            env += 0.45 * math.exp(-0.5 * ((freq - f3) / 150.0) ** 2)
            # ↓ 频谱倾斜：高频能量自然衰减。
            env *= 1.0 / (1.0 + (freq / 650.0) ** 1.1)
            # ↓ 谐波幅度。
            amp = env / (k ** 0.65)
            # ↓ 叠加正弦。
            signal += amp * np.sin(2.0 * math.pi * freq * t).astype(np.float32)
        # ↓ 加窗并重叠相加。
        out[start:end] += signal * window[:length]
    # ↓ 归一化到 0.85 峰值，避免削波。
    peak = float(np.max(np.abs(out))) if n else 0.0
    # ↓ 防御。
    if peak > 1e-9:
        # ↓ 归一化。
        out = out / peak * 0.85
    # ↓ 返回。
    return out


def synth_noise(duration: float, sr: int, rng: np.random.Generator, highpass: bool = True) -> np.ndarray:
    """生成一段带包络的噪声，用于擦音/爆破音。"""
    # ↓ 采样点数。
    n = max(1, int(duration * sr))
    # ↓ 白噪声。
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # ↓ 高通：一阶差分突出高频，模拟 /s/ /sh/ 的摩擦噪声。
    if highpass and n > 1:
        # ↓ 差分。
        noise[1:] = noise[1:] - 0.85 * noise[:-1]
    # ↓ 包络：汉宁窗，两端平滑。
    envelope = np.hanning(n).astype(np.float32)
    # ↓ 归一化峰值。
    peak = float(np.max(np.abs(noise))) if n else 0.0
    # ↓ 防御。
    if peak > 1e-9:
        # ↓ 归一化。
        noise = noise / peak
    # ↓ 返回带包络的噪声。
    return (noise * envelope * 0.55).astype(np.float32)


def synth_consonant(initial: str, sr: int, rng: np.random.Generator) -> np.ndarray:
    """按声母类别生成音节起始段（静音/噪声/低幅鼻音）。"""
    # ↓ 零声母：短促的气声起音。
    if not initial:
        # ↓ 8 ms 轻微噪声。
        return synth_noise(0.008, sr, rng) * 0.25
    # ↓ 塞音：静音 + 爆破。
    if initial in PLOSIVES:
        # ↓ 20 ms 静音。
        silence = np.zeros(int(0.020 * sr), dtype=np.float32)
        # ↓ 10 ms 爆破噪声。
        burst = synth_noise(0.010, sr, rng) * 0.8
        # ↓ 拼接。
        return np.concatenate([silence, burst])
    # ↓ 塞擦音：10 ms 静音 + 28 ms 摩擦。
    if initial in AFFRICATES:
        # ↓ 静音。
        silence = np.zeros(int(0.010 * sr), dtype=np.float32)
        # ↓ 摩擦。
        friction = synth_noise(0.028, sr, rng) * 0.7
        # ↓ 拼接。
        return np.concatenate([silence, friction])
    # ↓ 擦音：42 ms 摩擦。
    if initial in FRICATIVES:
        # ↓ 直接返回。
        return synth_noise(0.042, sr, rng) * 0.75
    # ↓ 鼻音/边音：低幅有声段（用固定的低 F0 与鼻音共振峰）。
    if initial in SONORANTS:
        # ↓ 30 ms。
        n = int(0.030 * sr)
        # ↓ 基频。
        f0 = np.full(n, 120.0, dtype=np.float32)
        # ↓ 共振峰。
        formants = np.tile(np.array([300.0, 1000.0, 2200.0], dtype=np.float32), (n, 1))
        # ↓ 合成并降幅。
        return synth_voiced(f0, formants, sr, rng) * 0.35
    # ↓ 其它声母（如 w/y 已当零声母处理）：返回短噪声。
    return synth_noise(0.012, sr, rng) * 0.2


def synth_syllable(syllable: str, tone: int, duration: float, sr: int, pitch: float,
                   rng: np.random.Generator) -> np.ndarray:
    """合成一个音节：起始段 + 有声段。"""
    # ↓ 拆分声母韵母。
    initial, final = split_initial_final(syllable)
    # ↓ 起始段。
    onset = synth_consonant(initial, sr, rng)
    # ↓ 剩余有声时长，至少 60 ms。
    voiced_duration = max(0.060, duration - len(onset) / float(sr))
    # ↓ 有声段采样点数。
    n = max(16, int(voiced_duration * sr))
    # ↓ 基频曲线：基础 185 Hz，乘声调与说话人音高。
    base_f0 = 185.0 * pitch
    # ↓ 声调曲线。
    contour = tone_contour(tone, n)
    # ↓ 基频轨迹。
    f0 = (base_f0 * contour).astype(np.float32)
    # ↓ 元音序列。
    vowels = vowel_sequence(final)
    # ↓ 共振峰轨迹。
    formants = formant_trajectory(vowels, n)
    # ↓ 合成有声段。
    voiced = synth_voiced(f0, formants, sr, rng)
    # ↓ 拼接。
    output = np.concatenate([onset, voiced]).astype(np.float32)
    # ↓ 5 ms 淡入淡出，消除爆音。
    fade = max(1, int(0.005 * sr))
    # ↓ 长度足够才处理。
    if len(output) > 2 * fade:
        # ↓ 淡入。
        output[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        # ↓ 淡出。
        output[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    # ↓ 返回。
    return output


def synthesize_phrase(pinyin: str, phrase_id: str, variant: int = 0, speed: float = 1.0,
                      pitch: float = 1.0, noise: float = 0.0) -> np.ndarray:
    """把整句拼音合成为 16 kHz 波形。

    speed < 1 表示放慢（每音节更长），pitch 改变基频，noise 加入高斯噪声底。
    随机种子由 phrase_id + variant 的 CRC32 决定，保证完全可复现。
    """
    # ↓ 稳定随机种子。
    seed = zlib.crc32((phrase_id + ":" + str(variant)).encode("utf-8"))
    # ↓ 随机数生成器。
    rng = np.random.default_rng(seed)
    # ↓ 解析音节。
    syllables = parse_pinyin(pinyin)
    # ↓ 空输入返回 0.5 秒静音，避免调用方拿到空数组。
    if not syllables:
        return np.zeros(int(0.5 * SYNTH_SR), dtype=np.float32)
    # ↓ 片段列表。
    pieces = []
    # ↓ 开头 60 ms 静音。
    pieces.append(np.zeros(int(0.060 * SYNTH_SR), dtype=np.float32))
    # ↓ 逐音节。
    for index, (syllable, tone) in enumerate(syllables):
        # ↓ 末音节适当拖长，符合自然语调。
        length_factor = 1.22 if index == len(syllables) - 1 else 1.0
        # ↓ 基础时长 0.19 秒，受语速影响，并加入 ±4% 的随机抖动。
        duration = (0.19 / max(0.3, speed)) * length_factor * float(rng.uniform(0.96, 1.04))
        # ↓ 合成。
        pieces.append(synth_syllable(syllable, tone, duration, SYNTH_SR, pitch, rng))
        # ↓ 音节间 35 ms 静音。
        pieces.append(np.zeros(int(0.035 * SYNTH_SR), dtype=np.float32))
    # ↓ 结尾 80 ms 静音。
    pieces.append(np.zeros(int(0.080 * SYNTH_SR), dtype=np.float32))
    # ↓ 拼接。
    signal = np.concatenate(pieces).astype(np.float32)
    # ↓ 加噪声底（模拟录音环境）。
    if noise > 0:
        # ↓ 高斯噪声。
        signal += rng.normal(0.0, noise, len(signal)).astype(np.float32)
    # ↓ 归一化峰值到 0.75，给 WAV 量化留余量。
    peak = float(np.max(np.abs(signal))) if len(signal) else 0.0
    # ↓ 防御。
    if peak > 1e-9:
        # ↓ 归一化。
        signal = signal / peak * 0.75
    # ↓ 返回。
    return signal


# ==========================================================================
# 四、ASR 模板与评测
# ==========================================================================

# ↓ 模板变体：正常语速 + 稍慢语速（不同音高），覆盖两类说话方式。
TEMPLATE_VARIANTS = [
    {"speed": 1.00, "pitch": 1.00, "noise": 0.0015},
    {"speed": 0.86, "pitch": 1.03, "noise": 0.0015},
]
# ↓ 测试变体：刻意使用模板中没出现过的语速与音高，检验 DTW 的鲁棒性。
TEST_VARIANTS = [
    {"speed": 0.78, "pitch": 0.94, "noise": 0.0035},
    {"speed": 1.18, "pitch": 1.07, "noise": 0.0035},
]


def build_asr_templates(phrases: list[dict]) -> tuple[dict, dict]:
    """生成模板特征、示例 WAV，并在合成测试集上评估 DTW 匹配。"""
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 示例目录。
    os.makedirs(SAMPLE_DIR, exist_ok=True)
    # ↓ 模板特征列表。
    template_features = []
    # ↓ 模板对应的短语 id。
    template_ids = []
    # ↓ 模板语速。
    template_speeds = []
    # ↓ 模板音高。
    template_pitches = []
    # ↓ 逐短语。
    for phrase in phrases:
        # ↓ 逐模板变体。
        for variant, spec in enumerate(TEMPLATE_VARIANTS):
            # ↓ 合成波形。
            wave_data = synthesize_phrase(phrase["pinyin"], phrase["id"], variant=variant,
                                          speed=spec["speed"], pitch=spec["pitch"], noise=spec["noise"])
            # ↓ 计算 MFCC（含 delta、CMVN）。
            features = audio.prepare_features(wave_data, SYNTH_SR)
            # ↓ 保存。
            template_features.append(features)
            template_ids.append(phrase["id"])
            template_speeds.append(spec["speed"])
            template_pitches.append(spec["pitch"])
    # ↓ 最长帧数。
    max_len = max(f.shape[0] for f in template_features)
    # ↓ 特征维度。
    dim = template_features[0].shape[1]
    # ↓ 定长补零矩阵，便于 npz 保存。
    padded = np.zeros((len(template_features), max_len, dim), dtype=np.float32)
    # ↓ 长度数组。
    lengths = np.zeros(len(template_features), dtype=np.int32)
    # ↓ 逐个填充。
    for i, features in enumerate(template_features):
        # ↓ 帧数。
        lengths[i] = features.shape[0]
        # ↓ 复制。
        padded[i, :features.shape[0], :] = features
    # ↓ 保存压缩 npz（只保存数组，不 pickle 对象）。
    np.savez_compressed(
        os.path.join(MODEL_DIR, "asr_templates.npz"),
        features=padded,
        lengths=lengths,
        phrase_ids=np.array(template_ids),
        speeds=np.array(template_speeds, dtype=np.float32),
        pitches=np.array(template_pitches, dtype=np.float32),
    )
    # ↓ 示例音频：每个场景挑一到两句，便于老师一键体验。
    sample_ids = ["ord_01", "ord_09", "dir_01", "dir_03", "shop_01", "emg_02"]
    # ↓ 短语字典。
    by_id = {p["id"]: p for p in phrases}
    # ↓ 保存的文件名列表。
    sample_files = []
    # ↓ 逐个生成。
    for sid in sample_ids:
        # ↓ 找不到则跳过。
        if sid not in by_id:
            continue
        # ↓ 合成。
        wave_data = synthesize_phrase(by_id[sid]["pinyin"], sid, variant=0, speed=1.0, pitch=1.0, noise=0.0015)
        # ↓ 文件名。
        filename = sid + ".wav"
        # ↓ 写入。
        audio.write_wav(os.path.join(SAMPLE_DIR, filename), wave_data, SYNTH_SR)
        # ↓ 记录。
        sample_files.append(filename)
    # ↓ 开始评测：逐测试变体合成，计算与所有模板的 DTW 距离。
    top1 = 0
    top3 = 0
    total = 0
    correct_distances = []
    wrong_distances = []
    per_phrase_hits = {}
    # ↓ 逐短语。
    for phrase in phrases:
        # ↓ 逐测试变体。
        for variant, spec in enumerate(TEST_VARIANTS):
            # ↓ 合成测试音频（variant 偏移，避免与模板同种子）。
            wave_data = synthesize_phrase(phrase["pinyin"], phrase["id"], variant=100 + variant,
                                          speed=spec["speed"], pitch=spec["pitch"], noise=spec["noise"])
            # ↓ 特征。
            query = audio.prepare_features(wave_data, SYNTH_SR)
            # ↓ 当前短语的最佳距离。
            best_for_phrase = {}
            # ↓ 与所有模板比较。
            for i in range(len(template_features)):
                # ↓ 取有效帧。
                ref = padded[i, :int(lengths[i]), :]
                # ↓ DTW 距离。
                distance = audio.dtw_distance(query, ref)
                # ↓ 取该短语的最小距离（多个模板变体）。
                pid = template_ids[i]
                if pid not in best_for_phrase or distance < best_for_phrase[pid]:
                    best_for_phrase[pid] = distance
            # ↓ 按距离排序。
            ranking = sorted(best_for_phrase.items(), key=lambda kv: kv[1])
            # ↓ 预测。
            predicted = ranking[0][0]
            # ↓ 前 3。
            top_ids = [pid for pid, _ in ranking[:3]]
            # ↓ 统计。
            total += 1
            # ↓ 最优距离。
            best_distance = ranking[0][1]
            # ↓ 最近竞争者（第二名）距离；用于衡量“正确模板与错误模板之间的间隔”。
            competitor_distance = ranking[1][1] if len(ranking) > 1 else best_distance
            # ↓ 命中。
            if predicted == phrase["id"]:
                top1 += 1
                correct_distances.append(best_distance)
                per_phrase_hits[phrase["id"]] = per_phrase_hits.get(phrase["id"], 0) + 1
            else:
                # ↓ 未命中：正确答案的距离。
                correct_distances.append(best_for_phrase[phrase["id"]])
                # ↓ 错误候选的距离。
                competitor_distance = best_distance
            # ↓ 记录最近竞争者距离（无论是否命中）。
            wrong_distances.append(competitor_distance)
            if phrase["id"] in top_ids:
                top3 += 1
    # ↓ 平均正确距离。
    mean_correct = float(np.mean(correct_distances)) if correct_distances else 0.0
    # ↓ 平均错误距离：只在 top1 错误时记录“错误候选”的距离。
    mean_wrong = float(np.mean(wrong_distances)) if wrong_distances else 0.0
    # ↓ 分离度：错误候选距离 / 正确候选距离，越大说明区分越明显。
    separation = (mean_wrong / mean_correct) if mean_correct > 0 and mean_wrong > 0 else 0.0
    # ↓ 元信息。
    meta = {
        "version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sample_rate": SYNTH_SR,
        "feature": {
            "n_mfcc": audio.N_MFCC,
            "n_mels": audio.N_MELS,
            "frame_seconds": audio.FRAME_SECONDS,
            "hop_seconds": audio.HOP_SECONDS,
            "include_delta": True,
            "dimensions": int(dim),
            "cmvn": True,
            "trim_silence": True,
        },
        "dtw": {"normalization": "accumulated cost / (frames_query + frames_template)",
                "metric": "euclidean on CMVN MFCC"},
        "templates": {
            "count": len(template_features),
            "phrase_count": len(phrases),
            "variants_per_phrase": len(TEMPLATE_VARIANTS),
            "variants": TEMPLATE_VARIANTS,
        },
        "evaluation": {
            "protocol": "closed-set synthetic benchmark: templates use two speeds, tests use two unseen speeds, unseen pitch and added noise; this is NOT real-microphone accuracy",
            "test_variants": TEST_VARIANTS,
            "total": total,
            "top1_accuracy": round(top1 / max(1, total), 4),
            "top3_accuracy": round(top3 / max(1, total), 4),
            "mean_distance_correct": round(mean_correct, 4),
            "mean_distance_wrong": round(mean_wrong, 4),
            "separation_ratio": round(separation, 4),
            "separation_definition": "mean distance of the nearest wrong phrase / mean distance of the correct phrase; > 1 means the correct template is closer on average",
            "phrases_with_both_tests_correct": sum(1 for v in per_phrase_hits.values() if v == len(TEST_VARIANTS)),
        },
        "samples": sample_files,
        "limitations": "Phrase-level template matching over a curated Chinese phrase set. It is not a general speech recognizer and does not handle free-form or out-of-vocabulary speech.",
    }
    # ↓ 返回元信息与模板统计（模板本身已保存到磁盘）。
    return meta, {"count": len(template_features), "max_len": max_len, "dim": int(dim)}


# ==========================================================================
# 五、主流程
# ==========================================================================

def main() -> int:
    """执行完整训练流程并打印指标。"""
    # ↓ 记录开始时间。
    started = time.time()
    # ↓ 读取数据。
    scenarios = load_json("scenarios.json")
    # ↓ 短语。
    phrases = load_json("phrases.json")
    # ↓ 语料。
    corpus = load_json("corpus.json")
    # ↓ 基本校验：至少 60 条短语（PROJECT_INFO 的要求）。
    if len(phrases) < 60:
        # ↓ 抛出明确错误。
        raise SystemExit("phrases.json must contain at least 60 phrases; found " + str(len(phrases)))
    # ↓ 场景 id 校验：短语只能属于已知场景。
    scenario_ids = {s["id"] for s in scenarios}
    # ↓ 未知场景。
    unknown = sorted({p["scenario"] for p in phrases if p["scenario"] not in scenario_ids})
    # ↓ 报错。
    if unknown:
        raise SystemExit("Unknown scenario ids: " + ", ".join(unknown))
    # ↓ 确保模型目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 打印进度。
    print("[1/4] Building phrase table and n-gram language models ...")
    # ↓ 构建翻译模型。
    translation_model = build_translation_model(phrases, scenarios, corpus)
    # ↓ 写入。
    save_json(os.path.join(MODEL_DIR, "translation_model.json"), translation_model)
    # ↓ 打印 LM 指标。
    print("      EN trigram  train PPL =", translation_model["lm_metrics"]["en"]["train_perplexity"],
          "test PPL =", translation_model["lm_metrics"]["en"]["test_perplexity"])
    # ↓ 打印中文指标。
    print("      ZH trigram  train PPL =", translation_model["lm_metrics"]["zh"]["train_perplexity"],
          "test PPL =", translation_model["lm_metrics"]["zh"]["test_perplexity"])
    # ↓ 训练场景分类器。
    print("[2/4] Training naive Bayes scenario classifier ...")
    # ↓ 构建。
    intent_model = build_intent_model(phrases, scenarios)
    # ↓ 写入。
    save_json(os.path.join(MODEL_DIR, "intent_model.json"), intent_model)
    # ↓ 打印交叉验证准确率。
    print("      intent 5-fold CV accuracy =", intent_model["metrics"]["cv_accuracy"],
          "folds =", intent_model["metrics"]["fold_accuracies"])
    # ↓ 生成合成语音模板并评测。
    print("[3/4] Synthesising speech templates, computing MFCC and evaluating DTW ...")
    # ↓ 执行。
    asr_meta, asr_stats = build_asr_templates(phrases)
    # ↓ 写入元信息。
    save_json(os.path.join(MODEL_DIR, "asr_meta.json"), asr_meta)
    # ↓ 打印指标。
    print("      templates =", asr_stats["count"], "frames_max =", asr_stats["max_len"], "dims =", asr_stats["dim"])
    print("      synthetic top1 =", asr_meta["evaluation"]["top1_accuracy"],
          "top3 =", asr_meta["evaluation"]["top3_accuracy"],
          "separation =", asr_meta["evaluation"]["separation_ratio"])
    # ↓ 阶段 B：用运行时翻译代码做短语变体评测，保证指标与线上一致。
    print("[4/4] Evaluating the runtime translator on surface variants ...")
    # ↓ 延迟导入：此时模型文件已经落盘，domain 会加载到最新版本。
    from app import domain  # noqa: E402
    # ↓ 构造变体测试集。
    variants = make_translation_variants(phrases)
    # ↓ 正确数。
    correct = 0
    # ↓ 失败示例。
    failures = []
    # ↓ 分方向统计。
    by_direction = {"zh-en": [0, 0], "en-zh": [0, 0]}
    # ↓ 计时。
    translate_started = time.perf_counter()
    # ↓ 逐变体。
    for source, expected, direction, kind in variants:
        # ↓ 调用运行时翻译（不写数据库）。
        result = domain.translate_text(source, direction)
        # ↓ 取译文。
        target = (result.get("target_text") or "").strip()
        # ↓ 命中。
        if target == expected.strip():
            # ↓ 计数。
            correct += 1
            # ↓ 方向统计。
            by_direction[direction][0] += 1
        else:
            # ↓ 记录失败（最多 8 条，避免模型文件膨胀）。
            if len(failures) < 8:
                failures.append(
                    {"source": source, "expected": expected, "got": target, "kind": kind, "direction": direction})
        # ↓ 方向总数。
        by_direction[direction][1] += 1
    # ↓ 平均耗时。
    elapsed_ms = (time.perf_counter() - translate_started) * 1000.0 / max(1, len(variants))
    # ↓ 基础短语查表准确率（用全部短语回放）。
    lookup_correct = 0
    # ↓ 逐短语。
    for p in phrases:
        # ↓ 中英各测一次。
        zh_result = domain.translate_text(p["zh"], "zh-en")
        en_result = domain.translate_text(p["en"], "en-zh")
        # ↓ 比较。
        if zh_result.get("target_text") == p["en"]:
            lookup_correct += 1
        if en_result.get("target_text") == p["zh"]:
            lookup_correct += 1
    # ↓ 总查表测试数。
    lookup_total = len(phrases) * 2
    # ↓ 评测结果。
    evaluation = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "lookup": {
            "correct": lookup_correct,
            "total": lookup_total,
            "accuracy": round(lookup_correct / max(1, lookup_total), 4),
            "note": "Every curated phrase is translated in both directions; this measures table coverage, not generalisation.",
        },
        "variants": {
            "correct": correct,
            "total": len(variants),
            "accuracy": round(correct / max(1, len(variants)), 4),
            "by_direction": {k: {"correct": v[0], "total": v[1], "accuracy": round(v[0] / max(1, v[1]), 4)} for k, v in
                             by_direction.items()},
            "avg_latency_ms": round(elapsed_ms, 2),
            "failures": failures,
            "note": "Surface variants add polite prefixes/suffixes, punctuation, spacing, contractions and common synonyms; expected output is the base phrase translation.",
        },
    }
    # ↓ 写入。
    save_json(os.path.join(MODEL_DIR, "translation_eval.json"), evaluation)
    # ↓ 打印。
    print("      lookup accuracy =", evaluation["lookup"]["accuracy"],
          "variant accuracy =", evaluation["variants"]["accuracy"],
          "latency =", evaluation["variants"]["avg_latency_ms"], "ms")
    # ↓ 汇总模型卡片。
    model_card = {
        "app": "TravelLingo",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "training_seconds": round(time.time() - started, 2),
        "phrases": len(phrases),
        "scenarios": [
            {"id": s["id"], "label": s["label"], "count": translation_model["scenario_counts"].get(s["id"], 0)} for s in
            scenarios],
        "translation": {
            "method": "phrase table + character/word n-gram fluency scoring + rule-based composition",
            "lookup_accuracy": evaluation["lookup"]["accuracy"],
            "lookup_correct": evaluation["lookup"]["correct"],
            "lookup_total": evaluation["lookup"]["total"],
            "variant_accuracy": evaluation["variants"]["accuracy"],
            "variant_correct": evaluation["variants"]["correct"],
            "variant_total": evaluation["variants"]["total"],
            "latency_ms": evaluation["variants"]["avg_latency_ms"],
        },
        "language_models": translation_model["lm_metrics"],
        "intent": intent_model["metrics"],
        "asr": asr_meta["evaluation"],
        "asr_templates": asr_stats,
        "limitations": [
            "ASR is closed-set phrase template matching over the curated Chinese phrases in this project; it is not a general speech recognizer.",
            "Only PCM WAV is decoded offline with Python's wave module; MP3/AAC are rejected with a clear message.",
            "Speech synthesis uses the browser SpeechSynthesis API; available voices depend on the operating system.",
            "Text translation is phrase-table driven; free-form sentences outside the curated table are reported as out of domain.",
        ],
    }
    # ↓ 写入。
    save_json(os.path.join(MODEL_DIR, "model_card.json"), model_card)
    # ↓ 完成提示。
    print("Done in", round(time.time() - started, 1), "s. Models written to", MODEL_DIR)
    # ↓ 返回成功。
    return 0


def make_translation_variants(phrases: list[dict]) -> list[tuple[str, str, str, str]]:
    """生成“表面变体”测试集：只改变标点/空格/礼貌词/缩写/同义词，语义不变。

    返回值：(输入, 期望译文, 方向, 变体类型)。
    期望译文固定为基础短语的译文，因为语义没有变化；
    这能检验归一化、礼貌前缀剥离、模糊匹配与同义词映射是否有效。
    """
    # ↓ 中文同义词替换表。
    zh_synonyms = [
        ("洗手间", "厕所"),
        ("洗手间", "卫生间"),
        ("出租车", "的士"),
        ("可以", "能"),
        ("多少钱", "什么价格"),
    ]
    # ↓ 英文同义词替换表。
    en_synonyms = [
        ("restroom", "toilet"),
        ("restroom", "bathroom"),
        ("subway", "metro"),
        ("bill", "check"),
        ("taxi", "cab"),
        ("receipt", "invoice"),
        ("larger", "bigger"),
        ("smaller", "tinier"),
        ("cheaper", "less expensive"),
    ]
    # ↓ 结果。
    variants = []
    # ↓ 逐短语。
    for p in phrases:
        # ↓ 中文原句。
        zh = p["zh"]
        # ↓ 英文原句。
        en = p["en"]
        # ↓ 中文变体 1：加礼貌前缀（本身不以请/你好开头时）。
        if not zh.startswith(("请", "你好", "您好")):
            variants.append(("请问" + zh, en, "zh-en", "polite-prefix"))
        else:
            variants.append(("麻烦你" + zh, en, "zh-en", "polite-prefix"))
        # ↓ 中文变体 2：句末加谢谢/标点变化。
        variants.append((zh.rstrip("。？！") + "，谢谢。", en, "zh-en", "polite-suffix"))
        # ↓ 中文变体 3：同义词替换（只替换第一处，保持句子自然）。
        for old, new in zh_synonyms:
            if old in zh:
                variants.append((zh.replace(old, new, 1), en, "zh-en", "synonym"))
                break
        # ↓ 英文变体 1：全大写 + 去掉问号（归一化应忽略大小写与标点）。
        variants.append((en.upper().rstrip("?"), zh, "en-zh", "case-punctuation"))
        # ↓ 英文变体 2：加礼貌前缀。
        if not en.lower().startswith(("excuse me", "hello", "please")):
            variants.append(("Excuse me, " + en, zh, "en-zh", "polite-prefix"))
        else:
            variants.append(("Please, " + en, zh, "en-zh", "polite-prefix"))
        # ↓ 英文变体 3：缩写扩展/收缩。
        contracted = en.replace("I am", "I'm").replace("I would", "I'd").replace("do not", "don't").replace("cannot",
                                                                                                            "can't")
        if contracted != en:
            variants.append((contracted, zh, "en-zh", "contraction"))
        # ↓ 英文变体 4：同义词替换。
        for old, new in en_synonyms:
            if old in en.lower():
                # ↓ 只替换第一个匹配（大小写不敏感）。
                index = en.lower().find(old)
                replaced = en[:index] + new + en[index + len(old):]
                variants.append((replaced, zh, "en-zh", "synonym"))
                break
        # ↓ 中文变体 4：删掉一个中间汉字，模拟输入/识别中的单字缺失。
        zh_chars = [i for i, ch in enumerate(zh) if "\u4e00" <= ch <= "\u9fff"]
        if len(zh_chars) >= 4:
            # ↓ 取中间位置。
            drop_index = zh_chars[len(zh_chars) // 2]
            # ↓ 删除该字。
            typo_zh = zh[:drop_index] + zh[drop_index + 1:]
            # ↓ 加入测试。
            variants.append((typo_zh, en, "zh-en", "typo-missing-char"))
        # ↓ 英文变体 5：交换一个长单词的相邻字母，模拟拼写错误。
        words = re.findall(r"[A-Za-z]{5,}", en)
        if words:
            # ↓ 选最长的单词。
            word = max(words, key=len)
            # ↓ 找到两个不同字母的位置。
            swap_at = 0
            for i in range(1, len(word) - 1):
                if word[i] != word[i + 1]:
                    swap_at = i
                    break
            # ↓ 交换。
            if swap_at:
                typo_word = word[:swap_at] + word[swap_at + 1] + word[swap_at] + word[swap_at + 2:]
                # ↓ 只替换第一次出现的该单词。
                typo_en = en.replace(word, typo_word, 1)
                # ↓ 加入测试。
                variants.append((typo_en, zh, "en-zh", "typo-transpose"))
    # ↓ 去重（同一条输入只保留一次）。
    seen = set()
    # ↓ 去重结果。
    unique = []
    # ↓ 遍历。
    for item in variants:
        # ↓ 键。
        key = (item[0], item[2])
        # ↓ 新条目。
        if key not in seen:
            seen.add(key)
            unique.append(item)
    # ↓ 返回。
    return unique


# ↓ 直接运行脚本时执行 main；被 import 时不执行。
if __name__ == "__main__":
    # ↓ 用 SystemExit 传递返回码。
    raise SystemExit(main())
