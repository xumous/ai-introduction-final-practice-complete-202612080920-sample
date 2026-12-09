# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本包含中文注释与中文疾病名，必须用 UTF-8 读写。
"""
train_raredx.py —— RareDx 的离线训练脚本。

训练内容（全部在本机完成，运行时不联网）：
1. 从 data_seed 读取症状本体、罕见病、规则、病例与语料；
2. 由“症状-疾病频率”构造朴素贝叶斯 CPT（条件概率表）与疾病先验；
3. 按 CPT 程序化生成合成病例队列，训练多项式逻辑回归排序器；
4. 用 EM/GMM 对疾病表型向量做软聚类，解释表型模式；
5. 用 TF-IDF + LSA（截断 SVD）为相似病例检索建立语义空间；
6. 用 PCA 生成表型地图的二维坐标；
7. 评估朴素贝叶斯、逻辑回归与融合排序的 Top-1 / Top-3 命中率；
8. 把所有参数写入 models/raredx_model.json，把指标写入 models/raredx_metrics.json。

运行方式（项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_raredx.py
"""
from __future__ import annotations  # ↑ 延迟类型注解，避免导入期求值。

import json  # ↑ 读写种子数据与模型 JSON。
import math  # ↑ 计算对数概率与熵。
import os  # ↑ 拼接路径、创建 models 目录。
import sys  # ↑ 修改模块搜索路径。
from datetime import datetime, timezone  # ↑ 记录训练时间。

import numpy as np  # ↑ 所有数值计算的基础库。

# ↓ 项目根目录：本文件位于 <root>/ml/train_raredx.py，因此上两级就是根目录。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把根目录加入 sys.path，保证可以 import app.core 下的平台算法。
sys.path.insert(0, ROOT)

# ↓ 复用平台已测试的机器学习与 NLP 实现，避免重复造轮子。
from app.core import ml, nlp  # noqa: E402  （路径设置后才能导入，故放在此处）

# ↓ 种子数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")

# ↓ 频率标签到条件概率的映射：教学用近似值，不是流行病学估计。
FREQ_P = {"very_common": 0.90, "common": 0.65, "occasional": 0.35, "rare": 0.12}
# ↓ 条件概率下限：避免出现 log(0)，同时保留“几乎不出现”的语义。
P_FLOOR = 0.01
# ↓ 背景症状概率下限：用于贝叶斯因子与解释“该症状在一般罕见病人群中也不少见”。
BG_FLOOR = 0.02


def load_json(name: str, default):
    """读取种子 JSON；文件缺失或损坏时返回默认值，保证训练脚本可诊断地失败。"""
    # ↓ 完整路径。
    path = os.path.join(SEED_DIR, name)
    # ↓ 文件必须存在。
    if not os.path.isfile(path):
        raise FileNotFoundError("Missing seed file: " + path)
    # ↓ UTF-8 读取。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 解析并返回。
        return json.load(fh)


def build_tables(symptoms: list[dict], diseases: list[dict]) -> dict:
    """构造症状索引、疾病先验、CPT 与背景概率。"""
    # ↓ 症状 id -> 下标：模型特征向量的顺序由 symptoms.json 的顺序决定。
    symptom_index = {s["id"]: i for i, s in enumerate(symptoms)}
    # ↓ 疾病 id -> 先验权重。
    weights = {d["id"]: float(d.get("prior_weight", 1.0)) for d in diseases}
    # ↓ 权重总和，用于归一化。
    total_weight = sum(weights.values()) or 1.0
    # ↓ 归一化先验。
    priors = {d["id"]: weights[d["id"]] / total_weight for d in diseases}
    # ↓ CPT：disease_id -> {symptom_id: P(symptom | disease)}。
    cpt = {}
    # ↓ 逐疾病。
    for disease in diseases:
        # ↓ 该疾病的症状概率表。
        row = {}
        # ↓ 逐症状条目。
        for entry in disease["symptoms"]:
            # ↓ 优先使用显式概率，否则按频率标签映射。
            p = float(entry.get("p", FREQ_P.get(entry.get("frequency", "occasional"), 0.35)))
            # ↓ 应用下限。
            row[entry["id"]] = max(P_FLOOR, min(0.99, p))
        # ↓ 保存。
        cpt[disease["id"]] = row
    # ↓ 背景概率：各疾病按先验加权后的平均发生率，代表“随机罕见病患者的症状基线”。
    background = {}
    # ↓ 逐症状。
    for symptom in symptoms:
        # ↓ 加权和。
        value = 0.0
        # ↓ 逐疾病累加。
        for disease in diseases:
            # ↓ 先验 × 条件概率。
            value += priors[disease["id"]] * cpt[disease["id"]].get(symptom["id"], P_FLOOR)
        # ↓ 应用下限。
        background[symptom["id"]] = max(BG_FLOOR, value)
    # ↓ 返回全部表。
    return {"symptom_index": symptom_index, "priors": priors, "cpt": cpt, "background": background}


def sample_cohort(symptoms: list[dict], diseases: list[dict], tables: dict, per_disease: int = 60, seed: int = 42) -> \
        tuple[np.ndarray, list[str]]:
    """按 CPT 程序化生成合成病例队列：每个疾病 per_disease 例，并加入 8% 记录缺失噪声。"""
    # ↓ 随机数生成器：固定种子保证可复现。
    rng = np.random.default_rng(seed)
    # ↓ 特征矩阵行列表。
    rows = []
    # ↓ 标签列表。
    labels = []
    # ↓ 症状 id 顺序。
    ids = [s["id"] for s in symptoms]
    # ↓ 逐疾病。
    for disease in diseases:
        # ↓ 该疾病的概率表。
        table = tables["cpt"][disease["id"]]
        # ↓ 生成指定数量。
        for _ in range(per_disease):
            # ↓ 先按伯努利采样得到二元表型。
            row = np.array([1.0 if rng.random() < table.get(sid, P_FLOOR) else 0.0 for sid in ids], dtype=np.float64)
            # ↓ 模拟“病历记录缺失”：每个阳性症状有 8% 概率被漏记。
            drop = rng.random(len(ids)) < 0.08
            # ↓ 只删除阳性项，不凭空增加症状。
            row[(row > 0) & drop] = 0.0
            # ↓ 至少要有 2 个症状，否则重采样一次（真实病例不会完全空白）。
            if row.sum() < 2:
                row = np.array([1.0 if rng.random() < table.get(sid, P_FLOOR) else 0.0 for sid in ids],
                               dtype=np.float64)
            # ↓ 记录。
            rows.append(row)
            labels.append(disease["id"])
    # ↓ 转矩阵返回。
    return np.vstack(rows), labels


def nb_posteriors(X: np.ndarray, symptoms: list[dict], diseases: list[dict], tables: dict) -> np.ndarray:
    """朴素贝叶斯后验：P(d | selected) ∝ P(d) × Π P(s | d)，在对数空间计算并归一化。"""
    # ↓ 症状 id 顺序。
    ids = [s["id"] for s in symptoms]
    # ↓ 疾病顺序。
    disease_ids = [d["id"] for d in diseases]
    # ↓ 结果矩阵。
    out = np.zeros((len(X), len(disease_ids)), dtype=np.float64)
    # ↓ 逐样本。
    for i in range(len(X)):
        # ↓ 选中的症状下标。
        present = np.where(X[i] > 0)[0]
        # ↓ 逐疾病算对数得分。
        scores = []
        # ↓ 遍历疾病。
        for did in disease_ids:
            # ↓ 先验对数。
            logp = math.log(max(tables["priors"][did], 1e-12))
            # ↓ 选中症状的对数似然累加。
            for j in present:
                # ↓ 查表并取对数。
                logp += math.log(max(tables["cpt"][did].get(ids[j], P_FLOOR), 1e-9))
            # ↓ 收集。
            scores.append(logp)
        # ↓ 转数组。
        scores = np.asarray(scores)
        # ↓ 减去最大值，数值稳定。
        scores = scores - scores.max()
        # ↓ 指数化。
        exp_scores = np.exp(scores)
        # ↓ 归一化。
        out[i] = exp_scores / exp_scores.sum()
    # ↓ 返回。
    return out


def top_k_accuracy(probabilities: np.ndarray, labels: list[str], disease_ids: list[str], k: int = 1) -> float:
    """计算 Top-k 命中率：真实疾病是否出现在概率最高的 k 个假设中。"""
    # ↓ 疾病 id 到列的映射。
    column = {did: i for i, did in enumerate(disease_ids)}
    # ↓ 命中计数。
    hits = 0
    # ↓ 逐样本。
    for i, truth in enumerate(labels):
        # ↓ 取概率最高的 k 列。
        top = np.argsort(probabilities[i])[::-1][:k]
        # ↓ 真实标签列。
        target = column[truth]
        # ↓ 命中。
        if target in top:
            hits += 1
    # ↓ 返回比例；样本为空时返回 0。
    return hits / max(1, len(labels))


def softmax_rows(logits: np.ndarray) -> np.ndarray:
    """按行做 softmax：把逻辑回归得分转换为概率。"""
    # ↓ 减去每行最大值，避免 exp 溢出。
    shifted = logits - logits.max(axis=1, keepdims=True)
    # ↓ 指数。
    exp_values = np.exp(shifted)
    # ↓ 归一化。
    return exp_values / exp_values.sum(axis=1, keepdims=True)


def cluster_profiles(gmm_model, pca_matrix: np.ndarray, disease_matrix: np.ndarray, diseases: list[dict],
                     symptoms: list[dict]) -> dict:
    """根据 GMM 参数生成聚类画像：权重、成员疾病、代表症状与二维中心。"""
    # ↓ 疾病顺序。
    disease_ids = [d["id"] for d in diseases]
    # ↓ 症状 id 顺序。
    symptom_ids = [s["id"] for s in symptoms]
    # ↓ 责任度矩阵：GMM 在 PCA 压缩空间上训练，避免 114 维高斯密度下溢。
    gamma = gmm_model.predict_proba(pca_matrix)
    # ↓ 硬分配。
    assignment = np.argmax(gamma, axis=1)
    # ↓ 聚类列表。
    profiles = []
    # ↓ 逐分量。
    for k in range(gmm_model.n_components):
        # ↓ 成员疾病：责任度最大且属于该分量。
        members = [disease_ids[i] for i in range(len(disease_ids)) if assignment[i] == k]
        # ↓ 该分量的责任度权重。
        responsibility = gamma[:, k]
        # ↓ 用责任度加权原始疾病向量，得到可解释的症状画像（回到 114 维症状空间）。
        mean = (responsibility[:, None] * disease_matrix).sum(axis=0) / max(float(responsibility.sum()), 1e-9)
        # ↓ 取均值最高的 4 个症状作为代表。
        top_idx = np.argsort(mean)[::-1][:4]
        # ↓ 代表症状详情。
        top_symptoms = []
        # ↓ 逐个。
        for idx in top_idx:
            # ↓ 找到症状对象。
            symptom = symptoms[int(idx)]
            # ↓ 追加。
            top_symptoms.append({"id": symptom_ids[int(idx)], "key": symptom["key"], "name_en": symptom["name_en"],
                                 "name_zh": symptom["name_zh"], "p": round(float(mean[int(idx)]), 3)})
        # ↓ 自动生成可读名称：用前两个代表症状。
        label_en = " / ".join(item["name_en"] for item in top_symptoms[:2])
        # ↓ 中文名称。
        label_zh = " / ".join(item["name_zh"] for item in top_symptoms[:2])
        # ↓ 追加画像。
        profiles.append({
            "id": "CL-" + str(k + 1),
            "weight": round(float(gmm_model.weights[k]), 4),
            "label_en": label_en,
            "label_zh": label_zh,
            "top_symptoms": top_symptoms,
            "diseases": members,
        })
    # ↓ 返回。
    return {"profiles": profiles, "assignment": {disease_ids[i]: int(assignment[i]) for i in range(len(disease_ids))},
            "gamma": gamma}


def main() -> None:
    """训练入口：读取数据、训练四个模型组件、评估并保存。"""
    # ↓ 创建模型目录。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 读取症状。
    symptom_doc = load_json("symptoms.json", {})
    # ↓ 读取疾病。
    disease_doc = load_json("rare_diseases.json", {})
    # ↓ 读取病例。
    case_doc = load_json("cases.json", {})
    # ↓ 读取规则（只用于统计知识库规模）。
    rule_doc = load_json("rules.json", {})
    # ↓ 读取语料（只用于统计知识库规模）。
    corpus_doc = load_json("corpus.json", {})
    # ↓ 症状列表。
    symptoms = symptom_doc["symptoms"]
    # ↓ 疾病列表。
    diseases = disease_doc["diseases"]
    # ↓ 病例列表。
    cases = case_doc["cases"]
    # ↓ 构造概率表。
    tables = build_tables(symptoms, diseases)
    # ↓ 疾病顺序。
    disease_ids = [d["id"] for d in diseases]
    # ↓ 症状 id 顺序。
    symptom_ids = [s["id"] for s in symptoms]
    # ↓ 打印基本规模，便于确认训练使用的是最新数据。
    print("Symptoms: %d | Diseases: %d | Cases: %d | Rules: %d" % (
        len(symptoms), len(diseases), len(cases), len(rule_doc.get("rules", []))))

    # ------------------------------ 1. 合成队列与排序模型 ------------------------------
    # ↓ 每个疾病生成 60 例。
    X, y = sample_cohort(symptoms, diseases, tables, per_disease=60, seed=42)
    # ↓ 划分训练/测试集（20% 测试）。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, np.asarray(y), test_size=0.2, seed=42)
    # ↓ 再从训练集切出 20% 作为验证集，用于选择贝叶斯与逻辑回归的融合权重。
    X_fit, X_val, y_fit, y_val = ml.train_test_split(X_train, y_train, test_size=0.2, seed=7)
    # ↓ 打印样本数。
    print("Cohort: fit=%d val=%d test=%d" % (len(X_fit), len(X_val), len(X_test)))
    # ↓ 验证阶段先训练一个临时排序器。
    val_ranker = ml.LogisticRegression(lr=0.12, epochs=280, l2=0.01, seed=42)
    # ↓ 拟合训练子集。
    val_ranker.fit(X_fit, list(y_fit))
    # ↓ 验证集逻辑回归概率。
    val_lr = val_ranker.predict_proba(X_val)
    # ↓ 验证集朴素贝叶斯概率。
    val_nb = nb_posteriors(X_val, symptoms, diseases, tables)
    # ↓ 候选融合权重：贝叶斯权重从 0.4 到 0.8。
    candidate_weights = [0.4, 0.5, 0.6, 0.7, 0.8]
    # ↓ 最优权重与分数。
    best_weight, best_score = 0.6, -1.0
    # ↓ 逐个尝试。
    for weight in candidate_weights:
        # ↓ 融合。
        val_blend = weight * val_nb + (1.0 - weight) * val_lr
        # ↓ 归一化。
        val_blend = val_blend / val_blend.sum(axis=1, keepdims=True)
        # ↓ 目标函数：Top-1 为主，Top-3 为辅。
        score = top_k_accuracy(val_blend, list(y_val), [str(c) for c in val_ranker.classes], 1) + 0.5 * top_k_accuracy(
            val_blend, list(y_val), [str(c) for c in val_ranker.classes], 3)
        # ↓ 更优则记录。
        if score > best_score:
            best_weight, best_score = weight, score
    # ↓ 在完整训练集上重新训练最终排序器，避免验证集信息浪费。
    ranker = ml.LogisticRegression(lr=0.12, epochs=320, l2=0.01, seed=42)
    # ↓ 拟合。
    ranker.fit(X_train, list(y_train))
    # ↓ 测试集逻辑回归概率。
    lr_proba = ranker.predict_proba(X_test)
    # ↓ 测试集朴素贝叶斯概率。
    nb_proba = nb_posteriors(X_test, symptoms, diseases, tables)
    # ↓ 融合概率：贝叶斯可解释，逻辑回归补偿症状相关性，权重由验证集选出。
    blend = best_weight * nb_proba + (1.0 - best_weight) * lr_proba
    # ↓ 融合后重新归一化，保证每行和为 1。
    blend = blend / blend.sum(axis=1, keepdims=True)
    # ↓ 逻辑回归类别顺序（应与 disease_ids 一致）。
    classes = [str(c) for c in ranker.classes]
    # ↓ 计算指标。
    metrics = {
        "cohort_total": int(len(X)),
        "train_size": int(len(X_train)),
        "val_size": int(len(X_val)),
        "test_size": int(len(X_test)),
        "nb_top1": round(top_k_accuracy(nb_proba, list(y_test), classes, 1), 4),
        "nb_top3": round(top_k_accuracy(nb_proba, list(y_test), classes, 3), 4),
        "lr_top1": round(top_k_accuracy(lr_proba, list(y_test), classes, 1), 4),
        "lr_top3": round(top_k_accuracy(lr_proba, list(y_test), classes, 3), 4),
        "blend_top1": round(top_k_accuracy(blend, list(y_test), classes, 1), 4),
        "blend_top3": round(top_k_accuracy(blend, list(y_test), classes, 3), 4),
        "blend_weight_bayes": best_weight,
        "blend_weight_ranker": round(1.0 - best_weight, 2),
        "logistic_epochs": ranker.epochs,
        "logistic_l2": ranker.l2,
        "cohort_noise": "8% independent missingness on positive symptoms",
    }
    # ↓ 打印指标。
    print("NB top1/top3: %.3f / %.3f" % (metrics["nb_top1"], metrics["nb_top3"]))
    # ↓ 打印逻辑回归指标。
    print("LR top1/top3: %.3f / %.3f" % (metrics["lr_top1"], metrics["lr_top3"]))
    # ↓ 打印融合指标。
    print("Blend top1/top3: %.3f / %.3f (bayes weight %.2f)" % (
        metrics["blend_top1"], metrics["blend_top3"], best_weight))

    # ------------------------------ 2. GMM 表型聚类 ------------------------------
    # ↓ 疾病表型矩阵：每行一个疾病，每列一个症状的条件概率。
    disease_matrix = np.array([[tables["cpt"][did].get(sid, P_FLOOR) for sid in symptom_ids] for did in disease_ids],
                              dtype=np.float64)
    # ↓ 先做 8 维 PCA：114 维高斯密度会下溢，低维投影既稳定又保留主要表型差异。
    pca8 = ml.PCA(n_components=8)
    # ↓ 训练并投影。
    disease_pca = pca8.fit_transform(disease_matrix)
    # ↓ 选择 5 个分量：30 个疾病、5 类表型模式，既不过度碎片化也不过度合并。
    gmm = ml.GMM(n_components=5, max_iter=90, seed=42)
    # ↓ EM 训练（在 PCA 空间）。
    gmm.fit(disease_pca)
    # ↓ 生成画像：责任度加权回原始症状空间，保证解释可读。
    clusters = cluster_profiles(gmm, disease_pca, disease_matrix, diseases, symptoms)
    # ↓ 记录收敛信息。
    metrics["gmm_components"] = gmm.n_components
    # ↓ 迭代次数。
    metrics["gmm_iterations"] = len(gmm.log_likelihood_history)
    # ↓ 最终对数似然。
    metrics["gmm_final_loglik"] = round(float(gmm.log_likelihood_history[-1]), 3) if gmm.log_likelihood_history else 0.0
    # ↓ 打印。
    print("GMM: k=%d iterations=%d loglik=%.2f" % (
        gmm.n_components, metrics["gmm_iterations"], metrics["gmm_final_loglik"]))

    # ------------------------------ 3. PCA 表型地图 ------------------------------
    # ↓ 取 PCA 前两维作为散点图坐标。
    coords = disease_pca[:, :2]
    # ↓ 解释方差比例（8 个主成分）。
    metrics["pca_explained"] = [round(float(v), 4) for v in pca8.explained_variance_ratio]
    # ↓ 逐疾病坐标。
    coord_map = {disease_ids[i]: [round(float(coords[i, 0]), 4), round(float(coords[i, 1]), 4)] for i in
                 range(len(disease_ids))}

    # ------------------------------ 4. LSA 相似病例 ------------------------------
    # ↓ 病例文本：把症状名拼成自然语言，模拟病历主诉。
    case_docs = []
    # ↓ 逐病例。
    for case in cases:
        # ↓ 症状英文名列表。
        names = [s["name_en"].lower() for s in symptoms if s["id"] in case["symptoms"]]
        # ↓ 拼接文本。
        case_docs.append(" ".join(names) + " " + case.get("summary_en", ""))
    # ↓ TF-IDF 向量化器。
    tfidf = nlp.TFIDF(min_df=1, max_features=4000)
    # ↓ 拟合病例文本。
    tfidf.fit(case_docs)
    # ↓ 病例 TF-IDF 矩阵。
    case_tfidf = tfidf.transform(case_docs)
    # ↓ LSA 主题数：取 6，能在 20 个病例上保留主要语义方向。
    lsa = ml.LSA(n_components=6)
    # ↓ 训练并投影。
    case_vectors = lsa.fit_transform(case_tfidf)
    # ↓ 对投影向量做 L2 归一化，使余弦相似度等于点积。
    norms = np.linalg.norm(case_vectors, axis=1, keepdims=True)
    # ↓ 防止除零。
    norms[norms < 1e-12] = 1.0
    # ↓ 归一化。
    case_vectors = case_vectors / norms
    # ↓ 记录主题数。
    metrics["lsa_components"] = lsa.n_components
    # ↓ 保存奇异值（ndarray 不能用 or 判断，需显式判空）。
    metrics["lsa_singular_values"] = [round(float(v), 4) for v in
                                      lsa.singular_values] if lsa.singular_values is not None else []
    # ↓ 打印。
    print("LSA: docs=%d components=%d" % (len(case_docs), lsa.n_components))

    # ------------------------------ 5. 组装并保存模型 ------------------------------
    # ↓ 疾病字典。
    disease_items = []
    # ↓ 逐疾病。
    for disease in diseases:
        # ↓ 基础字段。
        item = {
            "id": disease["id"],
            "key": disease["key"],
            "name_en": disease["name_en"],
            "name_zh": disease["name_zh"],
            "gene": disease["gene"],
            "inheritance": disease["inheritance"],
            "prevalence": disease["prevalence"],
            "onset": disease["onset"],
            "prior": round(float(tables["priors"][disease["id"]]), 6),
            "cpt": {sid: round(float(p), 6) for sid, p in tables["cpt"][disease["id"]].items()},
            "symptom_ids": [entry["id"] for entry in disease["symptoms"]],
        }
        # ↓ 追加。
        disease_items.append(item)
    # ↓ 模型总对象。
    model = {
        "version": 1,
        "app": "rare_dx",
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symptoms": [{"id": s["id"], "key": s["key"], "name_en": s["name_en"], "name_zh": s["name_zh"],
                      "category": s["category"]} for s in symptoms],
        "diseases": disease_items,
        "background": {sid: round(float(p), 6) for sid, p in tables["background"].items()},
        "clusters": {
            "n_components": gmm.n_components,
            "weights": [round(float(w), 6) for w in gmm.weights],
            "means": [[round(float(v), 6) for v in row] for row in gmm.means],
            "vars": [[round(float(v), 6) for v in row] for row in gmm.vars],
            "profiles": clusters["profiles"],
            "assignment": clusters["assignment"],
            "coords": coord_map,
            "pca_mean": [round(float(v), 6) for v in pca8.mean],
            "pca_components": [[round(float(v), 6) for v in row] for row in pca8.components],
            "log_likelihood": [round(float(v), 3) for v in gmm.log_likelihood_history],
        },
        "lsa": {
            "n_components": lsa.n_components,
            "vocab": tfidf.vocab,
            "idf": [round(float(v), 6) for v in tfidf.idf],
            "mean": [round(float(v), 6) for v in lsa.mean],
            "components": [[round(float(v), 6) for v in row] for row in lsa.components],
            "case_vectors": {cases[i]["id"]: [round(float(v), 6) for v in case_vectors[i]] for i in range(len(cases))},
        },
        "ranker": {
            "algorithm": "multinomial logistic regression (softmax) trained on synthetic cohort",
            "classes": classes,
            "W": [[round(float(v), 6) for v in row] for row in ranker.W],
            "b": [round(float(v), 6) for v in ranker.b],
            "blend_weight_bayes": best_weight,
            "blend_weight_ranker": round(1.0 - best_weight, 2),
        },
        "metrics": metrics,
        "knowledge_base": {
            "symptoms": len(symptoms),
            "diseases": len(diseases),
            "cases": len(cases),
            "rules": len(rule_doc.get("rules", [])),
            "corpus_documents": len(corpus_doc.get("documents", [])),
        },
    }
    # ↓ 模型路径。
    model_path = os.path.join(MODEL_DIR, "raredx_model.json")
    # ↓ 写入模型。
    with open(model_path, "w", encoding="utf-8") as fh:
        json.dump(model, fh, ensure_ascii=False, separators=(",", ":"))
    # ↓ 单独写指标，便于报告直接引用。
    metrics_path = os.path.join(MODEL_DIR, "raredx_metrics.json")
    # ↓ 写入指标。
    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump({"metrics": metrics, "knowledge_base": model["knowledge_base"], "trained_at": model["trained_at"]},
                  fh, ensure_ascii=False, indent=2)
    # ↓ 打印文件大小。
    print("Saved model: %s (%.1f KB)" % (model_path, os.path.getsize(model_path) / 1024.0))
    # ↓ 打印指标路径。
    print("Saved metrics: %s" % metrics_path)


# ↓ 直接运行脚本时执行 main。
if __name__ == "__main__":
    main()
