# -*- coding: utf-8 -*-
# ↑ 编码声明：训练脚本包含中文注释，必须使用 UTF-8。
"""
train_home.py —— 智能家居大脑的离线训练脚本。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_home.py

训练内容：
1. 意图分类器：从 intents.json 的模板合成中英文指令，提取中英混合词袋特征，
   训练 LogisticRegression 与 MLP，比较测试集准确率；运行时使用逻辑回归，
   因为它的权重可以直接导出为 JSON，推理只需一次矩阵乘法，启动快且可解释。
2. 槽位填充评估：用带房间/数值占位符的模板生成评测集，调用与运行时完全相同的
   homebrain.extract_slots，统计房间、设备、数值、单位的抽取准确率。
3. 节能策略：在 EnergyEnv（24 小时、3 个档位）上跑表格型 Q-Learning，
   用贪心策略模拟一天，记录电耗、电费、舒适度与相对基线的节能比例。

生成文件：
- models/intent_home.json   词表、逻辑回归权重、类别、准确率、槽位指标
- models/q_policy.json      Q 表、动作定义、每日策略、Q-Learning 指标
- models/home_meta.json     训练配置与汇总指标（便于报告引用）

为什么在构建期训练：
运行时只做推理，不依赖 scikit-learn/PyTorch；训练数据由模板合成、固定随机种子，
老师可以随时重跑并得到同一份模型。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import json  # ↑ 读写 JSON 数据与模型。
import os  # ↑ 路径拼接。
import random  # ↑ 合成数据时的随机模板/房间/数值。
import sys  # ↑ 修改导入路径。
import time  # ↑ 记录训练耗时。

# ↓ 项目根目录：本文件在 <root>/ml 下，向上一级即根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录加入模块搜索路径，保证可以导入 app.core。
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402  ↑ 数值计算与数组操作。

from app.core import homebrain  # noqa: E402  ↑ 与运行时共享的意图/槽位/能源算法。
from app.core.ml import LogisticRegression, MLP, accuracy, classification_report, confusion_matrix, \
    train_test_split  # noqa: E402  ↑ 平台内置算法。
from app.core.rl import QLearning  # noqa: E402  ↑ 表格型 Q-Learning。

# ↓ 数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")


def load_json(name: str) -> dict:
    """读取 data_seed 下的 JSON 文件。"""
    # ↓ 以 UTF-8 读取，保证中文模板不乱码。
    with open(os.path.join(SEED_DIR, name), "r", encoding="utf-8") as fh:
        # ↓ 返回解析结果。
        return json.load(fh)


def save_json(name: str, payload: dict) -> str:
    """把模型写入 models 目录，返回完整路径。"""
    # ↓ 确保目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 完整路径。
    path = os.path.join(MODEL_DIR, name)
    # ↓ 写入；indent=2 便于人工检查，ensure_ascii=False 保留中文。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ 序列化。
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    # ↓ 返回路径。
    return path


def has_cjk(text: str) -> bool:
    """判断文本是否包含中日韩字符（用于决定用中文还是英文房间名填充）。"""
    # ↓ 任意一个汉字即可。
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def fill_template(template: str, language: str, rooms: list[dict], rng: random.Random) -> tuple[str, dict]:
    """填充模板中的 {room} 与 {value} 占位符，并返回期望槽位。

    返回值：(填充后的文本, 期望槽位字典)。
    期望槽位只记录模板里真实出现的占位符，避免把“没提到的房间”算成错误。
    """
    # ↓ 复制文本。
    text = template
    # ↓ 期望槽位。
    expected: dict = {}
    # ↓ 房间占位符。
    if "{room}" in text:
        # ↓ 随机选一个房间。
        room = rng.choice(rooms)
        # ↓ 按语言取名称。
        name = room["name_zh"] if language == "zh" else room["name_en"].lower()
        # ↓ 替换（可能有多个 {room}）。
        text = text.replace("{room}", name)
        # ↓ 记录期望房间。
        expected["room"] = room["id"]
    # ↓ 数值占位符：按上下文判断温度还是百分比。
    if "{value}" in text:
        # ↓ 文本里出现“度/degree”则用温度，否则用百分比。
        if ("度" in text) or ("degree" in text.lower()):
            # ↓ 温度候选。
            value = rng.choice([22, 23, 24, 25, 26, 27])
            # ↓ 记录单位。
            expected["unit"] = "temperature"
        else:
            # ↓ 百分比候选。
            value = rng.choice([20, 30, 40, 50, 70, 90])
            # ↓ 记录单位。
            expected["unit"] = "percent"
        # ↓ 替换。
        text = text.replace("{value}", str(value))
        # ↓ 记录期望数值。
        expected["value"] = float(value)
    # ↓ 返回。
    return text, expected


def build_intent_dataset(intents_data: dict, devices_data: dict, rng: random.Random) -> tuple[
    list[str], list[str], list[dict]]:
    """从模板合成意图训练语料。

    每个模板生成三种变体（原句、加礼貌前缀、加时间后缀），
    再随机填充房间与数值，既覆盖不同措辞，又避免模型只记住固定句子。
    返回 (文本列表, 意图 id 列表, 每条文本的期望槽位列表)。
    """
    # ↓ 房间列表。
    rooms = devices_data.get("rooms", [])
    # ↓ 文本。
    texts: list[str] = []
    # ↓ 标签。
    labels: list[str] = []
    # ↓ 期望槽位。
    slots: list[dict] = []
    # ↓ 去重集合，避免同一句重复进入训练集。
    seen: set[str] = set()
    # ↓ 遍历意图。
    for intent in intents_data.get("intents", []):
        # ↓ 意图 id。
        intent_id = intent["id"]
        # ↓ 中英文模板合并处理。
        for language, key in (("en", "templates_en"), ("zh", "templates_zh")):
            # ↓ 模板列表。
            templates = intent.get(key, [])
            # ↓ 每个模板生成变体。
            for template in templates:
                # ↓ 三种变体。
                for variant in range(3):
                    # ↓ 填充。
                    filled, expected = fill_template(template, language, rooms, rng)
                    # ↓ 变体 1：原句。
                    if variant == 0:
                        # ↓ 保持。
                        text = filled
                    # ↓ 变体 2：礼貌前缀。
                    elif variant == 1:
                        # ↓ 中文用“请”，英文用“please”。
                        text = ("请" + filled) if language == "zh" else ("please " + filled)
                    # ↓ 变体 3：时间/语气后缀。
                    else:
                        # ↓ 中文加“吧”，英文加“ now”。
                        text = (filled + "吧") if language == "zh" else (filled + " now")
                    # ↓ 标准化后去重。
                    key_text = homebrain.normalize(text)
                    # ↓ 已存在则跳过。
                    if key_text in seen:
                        # ↓ 继续。
                        continue
                    # ↓ 记录。
                    seen.add(key_text)
                    # ↓ 文本。
                    texts.append(text)
                    # ↓ 标签。
                    labels.append(intent_id)
                    # ↓ 槽位（补充设备期望，如果模板提到设备词）。
                    expected = dict(expected)
                    # ↓ 设备类型：模板命中了该意图目标设备的同义词才记录。
                    target = intent.get("target_type")
                    # ↓ 有目标类型才检查。
                    if target:
                        # ↓ 同义词列表。
                        synonyms = intents_data.get("slots", {}).get("device_types", {}).get(target, [])
                        # ↓ 命中任意同义词。
                        if any(homebrain.contains_term(key_text, word) for word in synonyms):
                            # ↓ 记录期望设备。
                            expected["device_type"] = target
                    # ↓ 追加期望。
                    slots.append(expected)
    # ↓ 返回。
    return texts, labels, slots


def build_vocabulary(texts: list[str], max_size: int = 300) -> list[str]:
    """构建词表：按文档频率排序，取前 max_size 个中英文词/二元组。

    只保留出现至少 2 次的词，过滤偶然噪声；排序时先按频率降序、
    再按字典序升序，保证每次运行得到完全相同的词表。
    """
    # ↓ 文档频率字典。
    df: dict[str, int] = {}
    # ↓ 遍历文本。
    for text in texts:
        # ↓ 当前文本去重后的词集合。
        for token in set(homebrain.tokenize_mixed(text)):
            # ↓ 计数。
            df[token] = df.get(token, 0) + 1
    # ↓ 过滤低频并排序。
    items = [(token, count) for token, count in df.items() if count >= 2]
    # ↓ 排序。
    items.sort(key=lambda pair: (-pair[1], pair[0]))
    # ↓ 截断。
    return [token for token, _count in items[:max_size]]


def macro_f1(report: dict) -> float:
    """从分类报告里计算宏平均 F1（忽略 accuracy 字段）。"""
    # ↓ 收集每类 F1。
    scores = [item["f1"] for key, item in report.items() if key != "accuracy"]
    # ↓ 空列表返回 0。
    if not scores:
        # ↓ 无数据。
        return 0.0
    # ↓ 平均。
    return round(float(sum(scores) / len(scores)), 4)


def evaluate_slots(intents_data: dict, devices_data: dict, rng: random.Random) -> dict:
    """评估槽位填充：房间、设备、数值、单位四个维度。

    评测集单独生成，不复用训练文本，避免“训练集准确率”虚高。
    """
    # ↓ 房间。
    rooms = devices_data.get("rooms", [])
    # ↓ 词表。
    lexicon = intents_data.get("slots", {})
    # ↓ 统计。
    room_total = room_hit = device_total = device_hit = value_total = value_hit = unit_total = unit_hit = 0
    # ↓ 精确匹配统计。
    exact_total = exact_hit = 0
    # ↓ 评测样本数。
    samples = 0
    # ↓ 遍历意图模板。
    for intent in intents_data.get("intents", []):
        # ↓ 目标设备。
        target = intent.get("target_type")
        # ↓ 中英文模板。
        for language, key in (("en", "templates_en"), ("zh", "templates_zh")):
            # ↓ 模板。
            for template in intent.get(key, []):
                # ↓ 只评测带占位符或明确设备词的模板。
                filled, expected = fill_template(template, language, rooms, rng)
                # ↓ 标准化。
                low = homebrain.normalize(filled)
                # ↓ 设备期望：模板里出现目标设备同义词。
                if target:
                    # ↓ 同义词。
                    synonyms = lexicon.get("device_types", {}).get(target, [])
                    # ↓ 命中。
                    if any(homebrain.contains_term(low, word) for word in synonyms):
                        # ↓ 记录期望。
                        expected["device_type"] = target
                # ↓ 没有任何期望槽位则跳过（避免空样本稀释指标）。
                if not expected:
                    # ↓ 继续。
                    continue
                # ↓ 实际抽取。
                got = homebrain.extract_slots(filled, lexicon)
                # ↓ 样本数。
                samples += 1
                # ↓ 房间。
                if "room" in expected:
                    # ↓ 总数。
                    room_total += 1
                    # ↓ 命中。
                    if got.get("room") == expected["room"]:
                        # ↓ 计数。
                        room_hit += 1
                # ↓ 设备。
                if "device_type" in expected:
                    # ↓ 总数。
                    device_total += 1
                    # ↓ 命中。
                    if got.get("device_type") == expected["device_type"]:
                        # ↓ 计数。
                        device_hit += 1
                # ↓ 数值。
                if "value" in expected:
                    # ↓ 总数。
                    value_total += 1
                    # ↓ 允许浮点误差。
                    if got.get("value") is not None and abs(float(got["value"]) - float(expected["value"])) < 1e-6:
                        # ↓ 计数。
                        value_hit += 1
                # ↓ 单位。
                if "unit" in expected:
                    # ↓ 总数。
                    unit_total += 1
                    # ↓ 命中。
                    if got.get("unit") == expected["unit"]:
                        # ↓ 计数。
                        unit_hit += 1
                # ↓ 全部期望槽位都正确的样本数。
                exact_total += 1
                # ↓ 逐个比较。
                ok = True
                # ↓ 房间。
                if "room" in expected and got.get("room") != expected["room"]:
                    # ↓ 失败。
                    ok = False
                # ↓ 设备。
                if "device_type" in expected and got.get("device_type") != expected["device_type"]:
                    # ↓ 失败。
                    ok = False
                # ↓ 数值。
                if "value" in expected and (
                        got.get("value") is None or abs(float(got["value"]) - float(expected["value"])) >= 1e-6):
                    # ↓ 失败。
                    ok = False
                # ↓ 单位。
                if "unit" in expected and got.get("unit") != expected["unit"]:
                    # ↓ 失败。
                    ok = False
                # ↓ 命中计数。
                if ok:
                    # ↓ 精确匹配。
                    exact_hit += 1

    # ↓ 比例函数。
    def ratio(hit: int, total: int) -> float:
        # ↓ 防除零。
        return round(hit / total, 4) if total else 0.0

    # ↓ 返回指标。
    return {
        "samples": samples,
        "room_accuracy": ratio(room_hit, room_total),
        "device_accuracy": ratio(device_hit, device_total),
        "value_accuracy": ratio(value_hit, value_total),
        "unit_accuracy": ratio(unit_hit, unit_total),
        "overall": ratio(exact_hit, exact_total),
    }


def train_intents(intents_data: dict, devices_data: dict) -> dict:
    """训练并评估意图分类器，返回模型载荷与指标。"""
    # ↓ 固定随机种子，保证可复现。
    rng = random.Random(7)
    # ↓ 合成训练语料。
    texts, labels, _slots = build_intent_dataset(intents_data, devices_data, rng)
    # ↓ 词表。
    vocabulary = build_vocabulary(texts, max_size=800)
    # ↓ 特征矩阵。
    X = np.asarray([homebrain.featurize(text, vocabulary) for text in texts], dtype=np.float64)
    # ↓ 类别顺序：按 intents.json 中出现的顺序。
    classes = [intent["id"] for intent in intents_data.get("intents", [])]
    # ↓ 标签到下标。
    index = {label: i for i, label in enumerate(classes)}
    # ↓ 整数标签。
    y = np.asarray([index[label] for label in labels], dtype=int)
    # ↓ 划分训练/测试集。
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, seed=7)
    # ↓ 训练逻辑回归。
    logistic = LogisticRegression(lr=0.8, epochs=2200, l2=5e-5, seed=42)
    # ↓ 拟合。
    logistic.fit(X_train, y_train)
    # ↓ 测试集预测。
    pred = logistic.predict(X_test)
    # ↓ 准确率。
    acc = accuracy(y_test, pred)
    # ↓ 分类报告。
    report = classification_report(y_test, pred, labels=list(range(len(classes))))
    # ↓ 训练集准确率。
    train_acc = accuracy(y_train, logistic.predict(X_train))
    # ↓ 混淆矩阵。
    cm = confusion_matrix(y_test, pred, labels=list(range(len(classes))))
    # ↓ 训练 MLP（用于对比，不作为运行时模型）。
    mlp = MLP(hidden=(64, 32), epochs=220, lr=0.08, l2=1e-4, seed=42, batch_size=32)
    # ↓ 拟合。
    mlp.fit(X_train, y_train)
    # ↓ MLP 测试准确率。
    mlp_acc = accuracy(y_test, mlp.predict(X_test))
    # ↓ 槽位评估。
    slot_metrics = evaluate_slots(intents_data, devices_data, rng)
    # ↓ 每个意图的样本数。
    label_counts = {label: labels.count(label) for label in classes}
    # ↓ 运行时权重：形状 (n_features, n_classes)。
    weights = logistic.W.tolist() if logistic.W is not None else []
    # ↓ 偏置。
    bias = logistic.b.tolist() if logistic.b is not None else []
    # ↓ 意图标签文案。
    intent_labels = {
        intent["id"]: {"en": intent.get("label_en", intent["id"]), "zh": intent.get("label_zh", intent["id"])} for
        intent in intents_data.get("intents", [])}
    # ↓ 模型载荷。
    payload = {
        "algorithm": "LogisticRegression (NumPy, softmax)",
        "vocabulary": vocabulary,
        "classes": classes,
        "weights": weights,
        "bias": bias,
        "labels": intent_labels,
        "accuracy": round(float(acc), 4),
        "train_accuracy": round(float(train_acc), 4),
        "macro_f1": macro_f1(report),
        "mlp_accuracy": round(float(mlp_acc), 4),
        "mlp_hidden": [64, 32],
        "samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "features": int(len(vocabulary)),
        "classes_count": int(len(classes)),
        "label_counts": label_counts,
        "confusion": cm.tolist(),
        "report": report,
        "slots": slot_metrics,
        "seed": 7,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "Synthetic bilingual templates; deterministic split and seed.",
    }
    # ↓ 返回载荷与核心指标。
    return {"payload": payload, "texts": len(texts), "accuracy": float(acc), "mlp_accuracy": float(mlp_acc),
            "slot": slot_metrics}


def train_energy(profile: dict) -> dict:
    """在 24 小时能源环境上训练 Q-Learning，并评估贪心策略。"""
    # ↓ 创建环境。
    env = homebrain.EnergyEnv(profile)
    # ↓ Q-Learning：动作 3 个，学习率 0.18，折扣 0.95，探索率 0.25。
    learner = QLearning(n_actions=len(homebrain.ACTIONS), alpha=0.18, gamma=0.95, epsilon=0.25, epsilon_decay=0.995,
                        min_epsilon=0.02, seed=42)
    # ↓ 训练 600 个回合，每回合 24 小时。
    stats = learner.train(env, episodes=600, max_steps=24)
    # ↓ 用贪心策略生成一天的动作序列。
    schedule = homebrain.greedy_schedule(dict(learner.q), profile)
    # ↓ 模拟一天并汇总。
    day = homebrain.simulate_day(profile, schedule)
    # ↓ 峰时选择节能档的比例（衡量“峰时避峰”是否学到）。
    peak_hours = profile.get("tariff", {}).get("peak_hours", [])
    # ↓ 峰时节能次数。
    peak_eco = sum(1 for hour in peak_hours if schedule[hour] == 0)
    # ↓ 峰时占比。
    peak_eco_rate = round(peak_eco / max(1, len(peak_hours)), 3)
    # ↓ 只保留非零 Q 值，显著减小模型体积。
    q_table = {key: [round(float(v), 5) for v in values] for key, values in learner.q.items() if
               any(abs(float(v)) > 1e-9 for v in values)}
    # ↓ 逐小时策略明细。
    policy = []
    # ↓ 遍历模拟结果。
    for item in day["hours"]:
        # ↓ 动作定义。
        act = homebrain.ACTIONS[item["action"]]
        # ↓ 追加。
        policy.append({
            "hour": item["hour"],
            "action": act["id"],
            "label_en": act["label_en"],
            "label_zh": act["label_zh"],
            "target": act["target"],
            "light": act["light"],
            "energy": item["energy"],
            "cost": item["cost"],
            "comfort": item["comfort"],
            "price": item["price"],
            "occupied": item["occupied"],
            "indoor": item["indoor"],
        })
    # ↓ 模型载荷。
    payload = {
        "algorithm": "Tabular Q-Learning",
        "n_actions": len(homebrain.ACTIONS),
        "actions": homebrain.ACTIONS,
        "q": q_table,
        "policy": schedule,
        "episodes": 600,
        "alpha": 0.18,
        "gamma": 0.95,
        "epsilon_start": 0.25,
        "epsilon_final": round(float(learner.epsilon), 4),
        "seed": 42,
        "states_visited": int(len(q_table)),
        "metrics": {
            "avg_reward_last_50": stats["avg_reward_last_50"],
            "daily_energy_kwh": day["total_energy"],
            "baseline_energy_kwh": day["baseline_energy"],
            "daily_cost": day["total_cost"],
            "baseline_cost": day["baseline_cost"],
            "savings_pct": day["savings_pct"],
            "avg_comfort": day["avg_comfort"],
            "total_reward": day["total_reward"],
            "peak_eco_rate": peak_eco_rate,
        },
        "hourly_policy": policy,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "Simulated 24-hour day; reward = 1.9*comfort - 5.0*cost + 0.6*(baseline-energy).",
    }
    # ↓ 返回载荷与汇总。
    return {"payload": payload, "metrics": payload["metrics"], "reward_history": stats["rewards"], "policy": schedule}


def main() -> int:
    """执行完整训练流程并保存模型。"""
    # ↓ 开始计时。
    started = time.time()
    # ↓ 读取数据。
    devices_data = load_json("devices.json")
    # ↓ 意图。
    intents_data = load_json("intents.json")
    # ↓ 能源画像。
    profile = load_json("energy_profile.json")
    # ↓ 训练意图模型。
    intent = train_intents(intents_data, devices_data)
    # ↓ 训练节能策略。
    energy = train_energy(profile)
    # ↓ 保存意图模型。
    intent_path = save_json("intent_home.json", intent["payload"])
    # ↓ 保存 Q 策略。
    q_path = save_json("q_policy.json", energy["payload"])
    # ↓ 汇总元数据。
    meta = {
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_seconds": round(time.time() - started, 2),
        "samples": intent["texts"],
        "vocabulary": len(intent["payload"]["vocabulary"]),
        "intent_accuracy": intent["payload"]["accuracy"],
        "intent_mlp_accuracy": intent["payload"]["mlp_accuracy"],
        "intent_macro_f1": intent["payload"]["macro_f1"],
        "slot_metrics": intent["slot"],
        "q_metrics": energy["metrics"],
        "q_states": energy["payload"]["states_visited"],
        "q_policy": energy["policy"],
        "models": {"intent": os.path.basename(intent_path), "q_policy": os.path.basename(q_path)},
    }
    # ↓ 保存元数据。
    meta_path = save_json("home_meta.json", meta)
    # ↓ 控制台输出关键指标，便于记录到报告。
    print("intent samples:", intent["texts"], "| features:", len(intent["payload"]["vocabulary"]), "| classes:",
          intent["payload"]["classes_count"])
    print("intent accuracy: LR=", intent["payload"]["accuracy"], " MLP=", intent["payload"]["mlp_accuracy"],
          " macroF1=", intent["payload"]["macro_f1"])
    print("slot metrics:", intent["slot"])
    print("q-learning states:", energy["payload"]["states_visited"], "metrics:", energy["metrics"])
    print("saved:", intent_path)
    print("saved:", q_path)
    print("saved:", meta_path)
    print("duration:", meta["duration_seconds"], "s")
    # ↓ 成功返回 0。
    return 0


# ↓ 只有直接运行脚本时才训练。
if __name__ == "__main__":
    # ↓ 以返回码退出。
    sys.exit(main())
