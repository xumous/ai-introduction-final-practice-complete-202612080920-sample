# -*- coding: utf-8 -*-
# ↑ 编码声明：脚本包含中文注释，必须使用 UTF-8，否则 Windows 控制台或编辑器会乱码。
"""
train_hire.py —— HireLoop 的离线训练脚本（只需运行一次，权重保存在 models/）。

本脚本训练三件事：
1. 简历 → 岗位匹配逻辑回归：
   从 data_seed/job_profiles.json 读取三个岗位与技能词表，按模板合成 900 份带标签的简历，
   计算 8 维特征（TF-IDF 余弦相似度 + 技能覆盖率 + 年限 + 学历 + 技能广度 + 职责关键词命中 + 项目数），
   用 app/core/ml.py 的多分类逻辑回归训练二分类“是否匹配”，保存权重、标准化参数、TF-IDF 词表与指标。
2. IRT 题目参数校准：
   以题库中的 (a, b) 为“真值”模拟考生作答（2PL：p = sigmoid(a*(theta-b))），
   再用一维逻辑回归的斜率与截距反推每道题的区分度 a 与难度 b，并报告恢复误差。
3. 能力估计器与难度路由决策树：
   在 [-3, 3] 的能力网格上用 EAP（后验期望）估计能力，并用模拟数据验证相关系数与 RMSE；
   再用决策树学习“能力 + 上一题得分 + 进度 + 技能缺口 → 难度档位”的路由规则。

运行方式（项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_hire.py
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入开销。

import json  # ↑ 读写题库、简历与模型 JSON。
import os  # ↑ 拼接路径、创建 models 目录。
import sys  # ↑ 修改 sys.path 以便导入 app 包。
import time  # ↑ 记录训练时间戳。

import numpy as np  # ↑ 数值计算：模拟、矩阵运算、S 型函数。

# ↓ 项目根目录：本文件位于 <root>/ml/train_hire.py，向上两级即项目根。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根加入模块搜索路径，这样无论从哪个目录运行都能 import app。
sys.path.insert(0, ROOT)

# ↓ 导入平台提供的机器学习与自然语言处理实现（全部是 NumPy 手写，无第三方 ML 依赖）。
from app.core import ml, nlp  # noqa: E402  ↑ E402：故意在 sys.path 调整后再导入。

# ------------------------------ 路径与常量 ------------------------------

# ↓ 种子数据目录。
SEED_DIR = os.path.join(ROOT, "data_seed")
# ↓ 模型输出目录。
MODEL_DIR = os.path.join(ROOT, "models")
# ↓ 固定随机种子：课程演示要求“可复现”，同一份代码必须得到同一份权重。
SEED = 42
# ↓ 合成简历数量：900 份在 2 核 CPU 上约 1 秒，足够让逻辑回归学到稳定边界。
N_SAMPLES = 900
# ↓ 每题模拟考生数量：500 人能让 2PL 参数估计的误差很小。
N_EXAMINEES = 500
# ↓ 能力网格：-3 到 3，步长 0.1，共 61 个点；EAP 在该网格上求后验期望。
ABILITY_GRID = np.round(np.linspace(-3.0, 3.0, 61), 2)
# ↓ 能力先验标准差：假设考生总体能力近似标准正态。
PRIOR_SD = 1.0
# ↓ 特征名：顺序必须与 app/domain.py 的 feature_vector() 完全一致。
FEATURE_NAMES = [
    "tfidf_similarity",  # TF-IDF 余弦相似度（简历文本 vs 岗位描述）
    "required_coverage",  # 必备技能覆盖率
    "preferred_coverage",  # 加分技能覆盖率
    "years_normalised",  # 工作年限（除以 5 后截断到 1）
    "education_score",  # 学历得分（高中 0.2 / 大专 0.5 / 本科 0.8 / 硕士 1.0）
    "skill_breadth",  # 技能广度（技能数 / 12，截断到 1）
    "keyword_hit_ratio",  # 岗位关键词在简历中的命中比例
    "project_norm",  # 项目数量（除以 3，截断到 1）
]


def load_json(name: str) -> dict:
    """从 data_seed 读取 JSON；文件缺失时直接报错，训练阶段不应静默降级。"""
    # ↓ 拼接完整路径。
    path = os.path.join(SEED_DIR, name)
    # ↓ 以 UTF-8 打开，保证中文岗位描述正确解析。
    with open(path, "r", encoding="utf-8") as fh:
        # ↓ 返回解析后的字典。
        return json.load(fh)


def sigmoid(z):
    """数值稳定的 Sigmoid：把任意实数压到 (0, 1)。"""
    # ↓ 转成浮点数组，兼容标量与数组输入。
    z = np.asarray(z, dtype=np.float64)
    # ↓ 分正负两支计算，避免 exp 溢出（正数用 1/(1+e^-z)，负数用 e^z/(1+e^z)）。
    out = np.where(z >= 0, 1.0 / (1.0 + np.exp(-np.abs(z))), np.exp(-np.abs(z)) / (1.0 + np.exp(-np.abs(z))))
    # ↓ 返回与输入同形状的概率。
    return out


def dump_json(path: str, payload: dict) -> None:
    """写出 JSON：保留中文、缩进 2 空格，并对 NumPy 类型做转换。"""

    # ↓ 递归转换函数：处理 ndarray、np 标量，避免 json 序列化失败。
    def _default(obj):
        # ↓ 数组转列表。
        if isinstance(obj, np.ndarray):
            # ↓ tolist 会递归转换内部标量。
            return obj.tolist()
        # ↓ NumPy 标量转 Python 标量。
        if isinstance(obj, (np.floating, np.integer)):
            # ↓ item() 取出原生值。
            return obj.item()
        # ↓ 其它类型交给默认编码器，通常会抛错以便发现问题。
        return str(obj)

    # ↓ 以 UTF-8 写入。
    with open(path, "w", encoding="utf-8") as fh:
        # ↓ ensure_ascii=False 保留中文，indent 让文件可读、可人工核对。
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=_default)
    # ↓ 打印文件大小，便于确认词表没有异常膨胀。
    print("saved", os.path.relpath(path, ROOT), round(os.path.getsize(path) / 1024, 1), "KB")


# ------------------------------ 第一部分：简历匹配模型 ------------------------------

def build_education_probs(q: float) -> list[float]:
    """按“潜在质量” q 生成学历分布：能力强的人更可能有更高学历。"""
    # ↓ 低质量与高质量的学历概率向量（高中、大专、本科、硕士）。
    low = np.array([0.16, 0.24, 0.48, 0.12])
    # ↓ 高质量向量。
    high = np.array([0.02, 0.08, 0.55, 0.35])
    # ↓ 线性插值：q=0 时用 low，q=1 时用 high。
    probs = (1 - q) * low + q * high
    # ↓ 归一化，消除浮点误差。
    return (probs / probs.sum()).tolist()


def synthesise_samples(roles: list[dict], catalog: dict[str, dict], rng) -> list[dict]:
    """合成带潜在质量 q 的简历记录（此时还没有文本特征）。"""
    # ↓ 结果列表。
    samples = []
    # ↓ 循环生成 N_SAMPLES 份。
    for index in range(N_SAMPLES):
        # ↓ 轮流使用三个岗位，保证每个岗位样本数接近均衡。
        role = roles[index % len(roles)]
        # ↓ 潜在质量：0 表示很弱，1 表示很强；均匀分布让标签大致均衡。
        q = float(rng.random())
        # ↓ 工作年限：质量高的人年限通常更长，同时保留随机波动。
        years = float(np.clip(q * 7.0 + rng.normal(0, 1.1), 0.0, 12.0))
        # ↓ 学历：按 q 调整概率后抽样。
        education = str(rng.choice(["high_school", "associate", "bachelor", "master"], p=build_education_probs(q)))
        # ↓ 技能集合：必备技能按 q 决定的概率出现。
        skills = set()
        # ↓ 逐个必备技能。
        for skill_id in role["required_skills"]:
            # ↓ 出现概率随质量提高，并加一点噪声模拟“会但不写进简历”。
            prob = float(np.clip(0.10 + 0.88 * q + rng.normal(0, 0.07), 0.02, 0.99))
            # ↓ 抽样决定是否具备。
            if rng.random() < prob:
                # ↓ 加入集合。
                skills.add(skill_id)
        # ↓ 加分技能的出现概率整体更低。
        for skill_id in role["preferred_skills"]:
            # ↓ 概率 = -0.05 + 0.82*q，弱候选人几乎不会写加分技能。
            prob = float(np.clip(-0.05 + 0.82 * q + rng.normal(0, 0.06), 0.01, 0.92))
            # ↓ 抽样。
            if rng.random() < prob:
                # ↓ 加入。
                skills.add(skill_id)
        # ↓ 额外噪声技能：任何人都会零散学过一些工具。
        extra = rng.integers(0, 4)
        # ↓ 从词表中随机抽 extra 个。
        for _ in range(int(extra)):
            # ↓ 随机技能 id。
            skills.add(str(rng.choice(list(catalog.keys()))))
        # ↓ 防御：至少有一个技能，否则文本为空。
        if not skills:
            # ↓ 强制加入第一个必备技能。
            skills.add(role["required_skills"][0])
        # ↓ 项目数量：0 到 4，随质量增加。
        projects = int(np.clip(round(q * 4 + rng.normal(0, 0.7)), 0, 5))
        # ↓ 岗位关键词命中数量：模拟候选人是否真的做过岗位描述里的事。
        keyword_hits = 0
        # ↓ 逐个英文关键词。
        for keyword in role["keywords_en"]:
            # ↓ 命中概率随质量提高。
            if rng.random() < float(np.clip(0.10 + 0.85 * q, 0.02, 0.98)):
                # ↓ 计入命中。
                keyword_hits += 1
        # ↓ 保存记录；text 稍后统一生成。
        samples.append({
            "role_id": role["id"],
            "q": q,
            "years": years,
            "education": education,
            "skills": sorted(skills),
            "projects": projects,
            "keyword_hits": keyword_hits,
        })
    # ↓ 返回。
    return samples


def make_resume_text(sample: dict, role: dict, catalog: dict[str, dict], rng) -> str:
    """把结构化记录拼成一段“像简历”的文本，供 TF-IDF 使用。"""
    # ↓ 技能英文名列表：让 TF-IDF 词表覆盖常见技术词。
    skill_names = [catalog.get(sid, {}).get("en", sid) for sid in sample["skills"]]
    # ↓ 是否包含项目段。
    has_projects = sample["projects"] > 0
    # ↓ 拼装基础文本。
    parts = [
        "Resume for " + role["title_en"] + " candidate.",
        "Summary: " + str(round(sample["years"], 1)) + " years of experience.",
        "Skills: " + ", ".join(skill_names) + ".",
        "Experience: worked on " + role["title_en"] + " tasks.",
        "Education: " + sample["education"] + ".",
    ]
    # ↓ 有项目时加一句项目描述。
    if has_projects:
        # ↓ 项目句。
        parts.append("Projects: delivered " + str(sample["projects"]) + " internal tools.")
    # ↓ 按质量重复岗位描述句：质量越高，与岗位文本的 TF-IDF 相似度越高。
    repeats = int(round(sample["q"] * 4))
    # ↓ 重复加入岗位描述。
    for _ in range(repeats):
        # ↓ 直接使用英文岗位描述，让词分布接近真实 JD。
        parts.append(role["description_en"])
    # ↓ 返回拼接文本。
    return " ".join(parts)


def tfidf_vector(tfidf: nlp.TFIDF, text: str) -> np.ndarray:
    """用训练好的词表与 IDF 计算一篇文本的 L2 归一化 TF-IDF 向量。"""
    # ↓ transform 内部会复用 vocab/idf，并做 L2 归一化。
    return tfidf.transform([text])[0]


def build_features(sample: dict, role: dict, tfidf: nlp.TFIDF, role_vectors: dict, edu_scores: dict, text: str) -> list[
    float]:
    """把一条样本转换为 8 维特征；顺序必须与 FEATURE_NAMES 一致。"""
    # ↓ 计算简历向量。
    vec = tfidf_vector(tfidf, text)
    # ↓ 与岗位向量的点积即余弦相似度（两边都已归一化）。
    sim = float(np.dot(vec, role_vectors[role["id"]]))
    # ↓ 必备技能覆盖率。
    req_cov = len(set(sample["skills"]) & set(role["required_skills"])) / max(1, len(role["required_skills"]))
    # ↓ 加分技能覆盖率。
    pref_cov = len(set(sample["skills"]) & set(role["preferred_skills"])) / max(1, len(role["preferred_skills"]))
    # ↓ 年限归一化。
    years_norm = min(1.0, sample["years"] / 5.0)
    # ↓ 学历得分。
    edu = float(edu_scores.get(sample["education"], 0.5))
    # ↓ 技能广度。
    breadth = min(1.0, len(sample["skills"]) / 12.0)
    # ↓ 关键词命中比例。
    kw_ratio = sample["keyword_hits"] / max(1, len(role["keywords_en"]))
    # ↓ 项目数量归一化。
    project_norm = min(1.0, sample["projects"] / 3.0)
    # ↓ 按固定顺序返回。
    return [sim, req_cov, pref_cov, years_norm, edu, breadth, kw_ratio, project_norm]


def train_fit_model(roles: list[dict], catalog: dict[str, dict], edu_levels: dict) -> dict:
    """训练“简历是否匹配岗位”的逻辑回归，并保存 TF-IDF 与角色向量。"""
    # ↓ 固定随机数生成器，保证每次合成数据完全一致。
    rng = np.random.default_rng(SEED)
    # ↓ 生成结构化样本。
    samples = synthesise_samples(roles, catalog, rng)
    # ↓ 角色字典。
    role_map = {role["id"]: role for role in roles}
    # ↓ 学历得分表。
    edu_scores = {key: float(val.get("score", 0.5)) for key, val in edu_levels.items()}
    # ↓ 先为每条样本生成文本（TF-IDF 需要先看全部文本）。
    for sample in samples:
        # ↓ 保存文本，后续重复使用。
        sample["text"] = make_resume_text(sample, role_map[sample["role_id"]], catalog, rng)
    # ↓ 语料 = 三份岗位描述 + 全部合成简历。
    corpus = [role["description_en"] for role in roles] + [s["text"] for s in samples]
    # ↓ 训练 TF-IDF：min_df=1 保留所有技术词，最多 1500 个特征控制体积。
    tfidf = nlp.TFIDF(min_df=1, max_features=1500).fit(corpus)
    # ↓ 计算每个岗位描述的单位向量，运行时用于点积。
    role_vectors = {role["id"]: tfidf.transform([role["description_en"]])[0] for role in roles}
    # ↓ 特征矩阵与标签。
    X = []
    y = []
    # ↓ 逐条样本。
    for sample in samples:
        # ↓ 取出岗位。
        role = role_map[sample["role_id"]]
        # ↓ 计算特征。
        X.append(build_features(sample, role, tfidf, role_vectors, edu_scores, sample["text"]))
        # ↓ 生成潜在分数：质量为主，技能覆盖与学历为辅。
        latent = 0.50 * sample["q"] + 0.22 * (len(set(sample["skills"]) & set(role["required_skills"])) / max(1, len(
            role["required_skills"]))) + 0.10 * edu_scores.get(sample["education"], 0.5) + rng.normal(0, 0.055)
        # ↓ 标签：潜在分数超过阈值即视为“匹配”（HR 会推进面试）。
        y.append(1 if latent > 0.52 else 0)
        # ↓ 标签噪声：模拟 HR 的个体差异与简历之外的印象。
        if rng.random() < 0.04:
            # ↓ 翻转标签。
            y[-1] = 1 - y[-1]
    # ↓ 转数组。
    X = np.asarray(X, dtype=np.float64)
    # ↓ 标签数组。
    y = np.asarray(y, dtype=int)
    # ↓ 打印类别分布，便于确认没有被合成数据弄成极端不平衡。
    print("fit dataset:", X.shape, "positive rate", round(float(y.mean()), 3))
    # ↓ 按 8:2 划分训练 / 测试集。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, y, test_size=0.2, seed=SEED)
    # ↓ 标准化：逻辑回归对尺度敏感，保存均值与标准差供运行时复用。
    X_train_s, mean, std = ml.standardize(X_train)
    # ↓ 测试集使用训练集的均值与标准差，避免信息泄漏。
    X_test_s = (X_test - mean) / std
    # ↓ 训练逻辑回归：学习率 0.6、900 轮、L2=1e-3，适合标准化后的 8 维特征。
    clf = ml.LogisticRegression(lr=0.6, epochs=900, l2=1e-3, seed=SEED).fit(X_train_s, y_train)
    # ↓ 训练集预测。
    pred_train = clf.predict(X_train_s)
    # ↓ 测试集预测。
    pred_test = clf.predict(X_test_s)
    # ↓ 测试集概率（取类别 1 的列）。
    proba_test = clf.predict_proba(X_test_s)[:, 1]
    # ↓ 分类报告：包含精确率、召回率与 F1。
    report = ml.classification_report(y_test, pred_test, labels=[0, 1])
    # ↓ 混淆矩阵转列表。
    cm = ml.confusion_matrix(y_test, pred_test, labels=[0, 1]).tolist()
    # ↓ 计算 ROC AUC（直接用秩公式，避免额外依赖）。
    order = np.argsort(proba_test)
    # ↓ 排名从 1 开始。
    ranks = np.empty(len(order), dtype=np.float64)
    # ↓ 按概率升序赋秩。
    ranks[order] = np.arange(1, len(order) + 1)
    # ↓ 正样本数量。
    n_pos = int(y_test.sum())
    # ↓ 负样本数量。
    n_neg = int(len(y_test) - n_pos)
    # ↓ AUC = (正样本秩和 - n_pos(n_pos+1)/2) / (n_pos*n_neg)。
    auc = float((ranks[y_test == 1].sum() - n_pos * (n_pos + 1) / 2) / max(1, n_pos * n_neg))
    # ↓ 训练准确率。
    train_acc = ml.accuracy(y_train, pred_train)
    # ↓ 测试准确率。
    test_acc = report["accuracy"]
    # ↓ 打印关键指标。
    print("fit metrics: train_acc", round(train_acc, 4), "test_acc", test_acc, "auc", round(auc, 4))
    # ↓ 返回模型载荷；W 的形状是 (8, 2)，b 是长度 2 的向量。
    return {
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "samples": int(len(X)),
        "features": FEATURE_NAMES,
        "classes": [0, 1],
        "standardize": {"mean": mean.tolist(), "std": std.tolist()},
        "coef": clf.W.tolist(),
        "intercept": clf.b.tolist(),
        "tfidf": {"vocab": tfidf.vocab, "idf": tfidf.idf.tolist()},
        "role_vectors": {rid: vec.tolist() for rid, vec in role_vectors.items()},
        "metrics": {
            "accuracy": round(float(test_acc), 4),
            "train_accuracy": round(float(train_acc), 4),
            "auc": round(auc, 4),
            "precision": round(float(report["1"]["precision"]), 4),
            "recall": round(float(report["1"]["recall"]), 4),
            "f1": round(float(report["1"]["f1"]), 4),
            "confusion_matrix": cm,
            "test_samples": int(len(y_test)),
            "train_samples": int(len(y_train)),
            "positive_rate": round(float(y.mean()), 4),
        },
        "note": "Binary logistic regression on 8 features; class 1 means 'advance to interview'.",
    }


# ------------------------------ 第二部分：IRT 题目校准 ------------------------------

def calibrate_irt(questions: list[dict], rng) -> dict:
    """用模拟作答校准每道题的区分度 a 与难度 b（2PL 模型）。"""
    # ↓ 校准后的题目参数。
    items = {}
    # ↓ 真实参数与估计参数，用于计算恢复误差。
    a_true, a_hat, b_true, b_hat = [], [], [], []
    # ↓ 模拟考生能力：标准正态，固定下来让不同题目共享同一批考生。
    theta = rng.normal(0, 1, size=N_EXAMINEES)
    # ↓ 逐题校准。
    for question in questions:
        # ↓ 真实区分度。
        true_a = float(question.get("a", 1.2))
        # ↓ 真实难度。
        true_b = float(question.get("b", (question.get("difficulty", 3) - 3) * 0.9))
        # ↓ 2PL 正确概率。
        prob = sigmoid(true_a * (theta - true_b))
        # ↓ 伯努利抽样得到 0/1 作答记录。
        responses = (rng.random(N_EXAMINEES) < prob).astype(np.float64)
        # ↓ 设计矩阵：[1, theta]，逻辑回归 logit(p) = b0 + b1*theta。
        design = np.column_stack([np.ones(N_EXAMINEES), theta])
        # ↓ 初始参数：截距 0、斜率 1。
        beta = np.array([0.0, 1.0], dtype=np.float64)
        # ↓ 牛顿-拉夫逊迭代：最多 60 次，通常 5 到 10 次就收敛。
        for _ in range(60):
            # ↓ 当前预测概率。
            p = sigmoid(design @ beta)
            # ↓ 权重 = p(1-p)，并裁剪防止除零。
            weights = np.clip(p * (1 - p), 1e-6, None)
            # ↓ 梯度 = X^T (y - p)。
            gradient = design.T @ (responses - p)
            # ↓ 黑塞矩阵 = X^T W X。
            hessian = design.T @ (weights[:, None] * design)
            # ↓ 加一点岭项，保证矩阵可逆。
            hessian = hessian + np.eye(2) * 1e-6
            # ↓ 参数更新量。
            step = np.linalg.solve(hessian, gradient)
            # ↓ 更新参数。
            beta = beta + step
            # ↓ 更新量足够小则提前停止。
            if float(np.max(np.abs(step))) < 1e-8:
                # ↓ 跳出循环。
                break
        # ↓ 斜率即区分度估计。
        est_a = float(beta[1])
        # ↓ 截距 = -a*b，因此 b = -截距 / 斜率。
        est_b = float(-beta[0] / est_a) if abs(est_a) > 1e-6 else true_b
        # ↓ 裁剪到合理范围，避免极端值让选题信息量失真。
        est_a = float(np.clip(est_a, 0.4, 3.0))
        # ↓ 难度裁剪到 [-3, 3]。
        est_b = float(np.clip(est_b, -3.0, 3.0))
        # ↓ 保存题目参数；difficulty 仍保留原始 1-5 便于前端展示。
        items[question["id"]] = {
            "a": round(est_a, 4),
            "b": round(est_b, 4),
            "difficulty": int(question.get("difficulty", 3)),
            "topic": question.get("topic", "cs"),
        }
        # ↓ 收集真实与估计值。
        a_true.append(true_a)
        # ↓ 区分度估计。
        a_hat.append(est_a)
        # ↓ 难度真值。
        b_true.append(true_b)
        # ↓ 难度估计。
        b_hat.append(est_b)
    # ↓ 转数组后计算误差。
    a_true, a_hat, b_true, b_hat = map(np.asarray, (a_true, a_hat, b_true, b_hat))
    # ↓ 区分度平均绝对误差。
    a_mae = float(np.mean(np.abs(a_true - a_hat)))
    # ↓ 区分度均方根误差。
    a_rmse = float(np.sqrt(np.mean((a_true - a_hat) ** 2)))
    # ↓ 难度平均绝对误差。
    b_mae = float(np.mean(np.abs(b_true - b_hat)))
    # ↓ 难度均方根误差。
    b_rmse = float(np.sqrt(np.mean((b_true - b_hat) ** 2)))
    # ↓ 打印校准结果。
    print("IRT recovery: a_rmse", round(a_rmse, 4), "b_rmse", round(b_rmse, 4))
    # ↓ 返回题目参数与指标。
    return {
        "items": items,
        "metrics": {
            "questions": len(items),
            "examinees_per_item": N_EXAMINEES,
            "a_mae": round(a_mae, 4),
            "a_rmse": round(a_rmse, 4),
            "b_mae": round(b_mae, 4),
            "b_rmse": round(b_rmse, 4),
        },
    }


def ability_posterior(theta_grid: np.ndarray, responses: list[tuple[float, float, int]], prior_sd: float) -> tuple[
    float, float, np.ndarray]:
    """EAP 能力估计：在网格上计算先验 × 似然，返回后验均值、标准差与后验分布。"""
    # ↓ 先验：标准正态密度（未归一化也可，后面会归一化）。
    prior = np.exp(-(theta_grid ** 2) / (2 * prior_sd ** 2))
    # ↓ 似然从 1 开始，逐题相乘。
    likelihood = np.ones_like(theta_grid, dtype=np.float64)
    # ↓ 逐条作答：(a, b, 是否正确)。
    for a, b, correct in responses:
        # ↓ 2PL 正确概率。
        p = sigmoid(a * (theta_grid - b))
        # ↓ 答对乘 p，答错乘 1-p。
        likelihood = likelihood * (p if correct else (1 - p))
    # ↓ 后验 = 先验 × 似然。
    posterior = prior * likelihood
    # ↓ 归一化常数。
    total = float(posterior.sum())
    # ↓ 极端情况退化为先验。
    if total < 1e-12:
        # ↓ 返回先验均值 0、标准差 prior_sd。
        return 0.0, float(prior_sd), prior / prior.sum()
    # ↓ 归一化。
    posterior = posterior / total
    # ↓ 后验均值。
    mean = float(np.sum(theta_grid * posterior))
    # ↓ 后验方差。
    var = float(np.sum(((theta_grid - mean) ** 2) * posterior))
    # ↓ 返回均值、标准差与归一化后验。
    return mean, float(np.sqrt(max(var, 0.0))), posterior


def validate_ability(questions: list[dict], items: dict, rng) -> dict:
    """用模拟考生验证 EAP 能力估计：相关系数与 RMSE。"""
    # ↓ 真实能力列表。
    truth = []
    # ↓ 估计能力列表。
    estimates = []
    # ↓ 300 名模拟考生。
    for _ in range(300):
        # ↓ 真实能力。
        theta_true = float(rng.normal(0, 1))
        # ↓ 随机抽 7 道题。
        picked = rng.choice(len(questions), size=7, replace=False)
        # ↓ 作答记录。
        responses = []
        # ↓ 逐题模拟。
        for idx in picked:
            # ↓ 题目。
            question = questions[int(idx)]
            # ↓ 使用真实参数生成作答。
            a = float(question.get("a", 1.2))
            # ↓ 难度真值。
            b = float(question.get("b", (question.get("difficulty", 3) - 3) * 0.9))
            # ↓ 正确概率。
            p = float(sigmoid(a * (theta_true - b)))
            # ↓ 是否答对。
            correct = int(rng.random() < p)
            # ↓ 记录使用校准后的参数（更接近运行时）。
            calibrated = items[question["id"]]
            # ↓ 追加。
            responses.append((float(calibrated["a"]), float(calibrated["b"]), correct))
        # ↓ EAP 估计。
        estimate, _sd, _post = ability_posterior(ABILITY_GRID, responses, PRIOR_SD)
        # ↓ 收集。
        truth.append(theta_true)
        # ↓ 估计。
        estimates.append(estimate)
    # ↓ 转数组。
    truth = np.asarray(truth)
    # ↓ 估计数组。
    estimates = np.asarray(estimates)
    # ↓ 皮尔逊相关系数。
    corr = float(np.corrcoef(truth, estimates)[0, 1])
    # ↓ 均方根误差。
    rmse = float(np.sqrt(np.mean((truth - estimates) ** 2)))
    # ↓ 平均绝对误差。
    mae = float(np.mean(np.abs(truth - estimates)))
    # ↓ 打印。
    print("ability estimator: corr", round(corr, 4), "rmse", round(rmse, 4))
    # ↓ 返回指标。
    return {
        "simulated_examinees": 300,
        "questions_per_examinee": 7,
        "correlation": round(corr, 4),
        "rmse": round(rmse, 4),
        "mae": round(mae, 4),
        "grid_points": int(len(ABILITY_GRID)),
        "prior_sd": PRIOR_SD,
    }


# ------------------------------ 第三部分：难度路由决策树 ------------------------------

def train_route_tree(rng) -> dict:
    """训练决策树：根据能力、上一题得分、进度与技能缺口选择难度档位。"""
    # ↓ 合成样本数量。
    n = 700
    # ↓ 特征矩阵。
    X = []
    # ↓ 标签：1=简单，2=中等，3=困难。
    y = []
    # ↓ 逐条生成。
    for _ in range(n):
        # ↓ 能力。
        theta = float(rng.normal(0, 1))
        # ↓ 上一题得分（首题用 0.5 占位）。
        prev_score = float(rng.random())
        # ↓ 面试进度比例。
        round_ratio = float(rng.uniform(0.1, 1.0))
        # ↓ 技能缺口比例（0=覆盖很好，1=缺口很大）。
        gap_ratio = float(rng.random())
        # ↓ 默认档位：中等。
        band = 2
        # ↓ 能力低：先问基础题稳定情绪并校准。
        if theta < -0.45:
            # ↓ 简单档。
            band = 1
        # ↓ 能力高：直接进入困难题以收集信息。
        elif theta > 0.65:
            # ↓ 困难档。
            band = 3
        # ↓ 首题（进度很小）统一用中等题做粗校准。
        if round_ratio <= 0.2:
            # ↓ 中等档。
            band = 2
        # ↓ 上一题答得很差：降低一档，确认基础是否扎实。
        if prev_score < 0.35:
            # ↓ 降档但不低于 1。
            band = max(1, band - 1)
        # ↓ 上一题答得很好且能力不低：提高一档。
        if prev_score > 0.75 and theta > 0.1:
            # ↓ 升档但不超过 3。
            band = min(3, band + 1)
        # ↓ 技能缺口大：适当降档，避免连续打击候选人。
        if gap_ratio > 0.75:
            # ↓ 降档。
            band = max(1, band - 1)
        # ↓ 8% 随机噪声：模拟真实面试中偶发的顺序变化，避免树学到死规则。
        if rng.random() < 0.08:
            # ↓ 随机换一个档位。
            band = int(rng.integers(1, 4))
        # ↓ 记录特征。
        X.append([theta, prev_score, round_ratio, gap_ratio])
        # ↓ 记录标签。
        y.append(band)
    # ↓ 转数组。
    X = np.asarray(X, dtype=np.float64)
    # ↓ 标签数组。
    y = np.asarray(y, dtype=int)
    # ↓ 划分训练 / 测试。
    X_train, X_test, y_train, y_test = ml.train_test_split(X, y, test_size=0.2, seed=SEED)
    # ↓ 训练决策树：深度 4 足以表达规则又不过拟合。
    tree = ml.DecisionTree(max_depth=4, min_samples=6).fit(X_train, y_train)
    # ↓ 测试集预测。
    pred = tree.predict(X_test)
    # ↓ 准确率。
    acc = ml.accuracy(y_test, pred)
    # ↓ 打印。
    print("route tree accuracy", round(float(acc), 4), "leaves depth<=4")
    # ↓ 返回可 JSON 化的树与元数据。
    return {
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "features": ["theta", "prev_score", "round_ratio", "gap_ratio"],
        "labels": [1, 2, 3],
        "accuracy": round(float(acc), 4),
        "samples": int(len(X)),
        "tree": tree.export(),
        "importance": tree.importance.tolist() if tree.importance is not None else [],
    }


# ------------------------------ 主流程 ------------------------------

def main() -> int:
    """执行全部训练并写出模型文件。"""
    # ↓ 记录开始时间。
    started = time.time()
    # ↓ 确保 models 目录存在。
    os.makedirs(MODEL_DIR, exist_ok=True)
    # ↓ 读取岗位与技能词表。
    profile = load_json("job_profiles.json")
    # ↓ 岗位列表。
    roles = profile["roles"]
    # ↓ 技能词表转为 id → 条目 的字典。
    catalog = {item["id"]: item for item in profile["skill_catalog"]}
    # ↓ 读取题库。
    question_bank = load_json("question_bank.json")["questions"]
    # ↓ 统计语料文档数（写入模型卡片）。
    corpus_docs = len(load_json("corpus.json").get("documents", []))
    # ↓ 第一段：训练匹配模型。
    fit_model = train_fit_model(roles, catalog, profile["education_levels"])
    # ↓ 保存匹配模型。
    dump_json(os.path.join(MODEL_DIR, "fit_model.json"), fit_model)
    # ↓ 第二段：校准 IRT；使用与匹配模型不同的随机流，避免样本完全相关。
    rng = np.random.default_rng(SEED + 1)
    # ↓ 校准题目参数。
    irt = calibrate_irt(question_bank, rng)
    # ↓ 验证能力估计器。
    ability_metrics = validate_ability(question_bank, irt["items"], rng)
    # ↓ 组装 IRT 模型文件。
    irt_payload = {
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": "2PL logistic IRT with EAP ability estimation",
        "items": irt["items"],
        "grid": ABILITY_GRID.tolist(),
        "prior_sd": PRIOR_SD,
        "metrics": dict(irt["metrics"], **ability_metrics),
        "corpus_documents": corpus_docs,
    }
    # ↓ 保存。
    dump_json(os.path.join(MODEL_DIR, "irt_model.json"), irt_payload)
    # ↓ 第三段：训练难度路由树。
    route = train_route_tree(np.random.default_rng(SEED + 2))
    # ↓ 保存。
    dump_json(os.path.join(MODEL_DIR, "route_tree.json"), route)
    # ↓ 打印总耗时。
    print("done in", round(time.time() - started, 2), "s")
    # ↓ 返回 0 表示成功。
    return 0


# ↓ 只有直接运行脚本时才执行训练。
if __name__ == "__main__":
    # ↓ 用 sys.exit 把返回值作为进程退出码，方便脚本化调用。
    sys.exit(main())
