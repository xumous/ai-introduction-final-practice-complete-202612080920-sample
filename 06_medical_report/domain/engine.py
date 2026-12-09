# -*- coding: utf-8 -*-
"""domain/engine.py —— “医疗报告解读助手”的业务核心。

项目定位（对应《人工智能导论》课程要求）：
1. 医学命名实体识别（NER）：用“词典 + 正则”把检验报告里的指标名、数值、单位、
   参考范围抽出来，并把每个数值判定为偏高 / 正常 / 偏低；
2. 逻辑回归：用**合成数据**训练二分类模型，输出“代谢综合征风险概率”（0~1），
   并在界面显示模型系数与训练准确率，说明它不是拍脑袋；
3. 决策树：在“异常项数量 / 血糖 / 糖化血红蛋白 / 甘油三酯”上训练 ID3 树，
   输出低 / 中 / 高风险等级，并把树导出为可读规则；
4. 规则守卫（防幻觉）：只解释报告里真实出现的指标；遇到危险阈值或红旗症状，
   直接给出“立即就医”；任何情况下都附带免责声明，绝不编造未提供的指标。

设计原则：
- 完全离线，不调用大模型；
- 每条解释都能追溯到报告原文的一行（`source_line` 字段）；
- 所有文案成对给出 *_en / *_zh。
"""

# 标准库
import re  # 正则：识别指标名、数值、单位、参考范围
import random  # 固定种子的合成数据生成
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

# 复用公共算法库
from core.mini_ai import (  # 逻辑回归与决策树
    logistic_regression_fit,  # 训练逻辑回归
    logistic_predict_proba,  # 预测概率
    decision_tree_fit,  # 训练决策树
    decision_tree_predict,  # 决策树预测
    tree_to_rules,  # 导出可读规则
)  # 导入结束

# 蓝图对象：由 core/server.py 挂载到 /api 下
bp = Blueprint("medical_report_engine", __name__)

# ---------------------------------------------------------------------------
# 一、指标词典（20 项常见检验指标，含双语解释）
# ---------------------------------------------------------------------------
# 字段说明：
# - key：内部 id，前后端与趋势图都用它；
# - aliases_en / aliases_zh：识别用的别名（小写，中文直接匹配）；
# - unit：报告未写单位时使用的默认单位；
# - low / high：默认参考范围（报告里若写了参考范围则优先用报告的）；
# - panel：所属检查大类，用于汇总建议；
# - what/high/low/advice：双语解释，回答“是什么 / 偏高意味着什么 / 偏低意味着什么 / 生活建议”。
CATALOG = [  # 指标列表
    {
        "key": "wbc", "en": "White blood cell count", "zh": "白细胞计数",  # 名称
        "aliases_en": ["wbc", "white blood cell", "leukocyte count", "leucocyte"],  # 英文别名
        "aliases_zh": ["白细胞计数", "白细胞", "白血球"],  # 中文别名
        "unit": "10^9/L", "low": 3.5, "high": 9.5, "panel": "cbc",  # 单位与参考范围
        "what_en": "White blood cells are the immune cells that fight infection.",  # 是什么
        "what_zh": "白细胞是人体的免疫细胞，负责抵抗感染。",
        "high_en": "A high count often points to a bacterial infection, inflammation or stress; very high values need urgent review.",
        # 偏高含义
        "high_zh": "偏高常见于细菌感染、炎症或应激状态；显著升高需要尽快复查。",
        "low_en": "A low count can follow viral infections or certain drugs and weakens the defence against infection.",
        # 偏低含义
        "low_zh": "偏低常见于病毒感染后或某些药物影响，抵抗力会下降。",
        "advice_en": "Repeat the test when you are fever-free and avoid self-medicating with antibiotics.",  # 建议
        "advice_zh": "退烧后复查一次；不要自行服用抗生素。",
    },
    {
        "key": "rbc", "en": "Red blood cell count", "zh": "红细胞计数",  # 名称
        "aliases_en": ["rbc", "red blood cell", "erythrocyte"],  # 英文别名
        "aliases_zh": ["红细胞计数", "红细胞"],  # 中文别名
        "unit": "10^12/L", "low": 4.3, "high": 5.8, "panel": "cbc",  # 范围
        "what_en": "Red blood cells carry oxygen from the lungs to the tissues.",  # 是什么
        "what_zh": "红细胞负责把氧气从肺运到全身组织。",
        "high_en": "High values may reflect dehydration, smoking or chronic low oxygen.",  # 偏高
        "high_zh": "偏高可能与脱水、吸烟或慢性缺氧有关。",
        "low_en": "Low values suggest anaemia, which can cause fatigue and shortness of breath.",  # 偏低
        "low_zh": "偏低提示贫血，容易出现乏力、气短。",
        "advice_en": "Drink enough water and ask your doctor whether iron studies are needed.",  # 建议
        "advice_zh": "保证饮水；请医生判断是否需要查铁代谢。",
    },
    {
        "key": "hgb", "en": "Haemoglobin", "zh": "血红蛋白",  # 名称
        "aliases_en": ["hgb", "hb", "haemoglobin", "hemoglobin"],  # 英文别名
        "aliases_zh": ["血红蛋白", "血色素"],  # 中文别名
        "unit": "g/L", "low": 130, "high": 175, "panel": "cbc",  # 范围
        "what_en": "Haemoglobin is the protein inside red cells that actually binds oxygen.",  # 是什么
        "what_zh": "血红蛋白是红细胞内真正结合氧气的蛋白。",
        "high_en": "High haemoglobin is often caused by dehydration or chronic hypoxia.",  # 偏高
        "high_zh": "偏高常与脱水或慢性缺氧有关。",
        "low_en": "Low haemoglobin defines anaemia and deserves a cause-finding workup.",  # 偏低
        "low_zh": "偏低即贫血，需要进一步查找原因。",
        "advice_en": "Do not start iron supplements before the cause of anaemia is known.",  # 建议
        "advice_zh": "在明确贫血原因前，不要自行补铁。",
    },
    {
        "key": "plt", "en": "Platelet count", "zh": "血小板计数",  # 名称
        "aliases_en": ["plt", "platelet"],  # 英文别名
        "aliases_zh": ["血小板计数", "血小板"],  # 中文别名
        "unit": "10^9/L", "low": 125, "high": 350, "panel": "cbc",  # 范围
        "what_en": "Platelets are the cell fragments that stop bleeding by forming clots.",  # 是什么
        "what_zh": "血小板是负责止血、凝血的细胞碎片。",
        "high_en": "High platelets can accompany inflammation or iron deficiency and raise clotting risk.",  # 偏高
        "high_zh": "偏高可见于炎症或缺铁，血栓风险会上升。",
        "low_en": "Low platelets increase bleeding risk; values under 50 need prompt medical attention.",  # 偏低
        "low_zh": "偏低会增加出血风险；低于 50 需要尽快就医。",
        "advice_en": "Avoid aspirin or other anti-clotting drugs unless your doctor prescribes them.",  # 建议
        "advice_zh": "除非医生处方，否则避免自行服用阿司匹林等抗凝药。",
    },
    {
        "key": "neut", "en": "Neutrophil percentage", "zh": "中性粒细胞百分比",  # 名称
        "aliases_en": ["neut%", "neutrophil", "neut"],  # 英文别名
        "aliases_zh": ["中性粒细胞百分比", "中性粒细胞", "中性"],  # 中文别名
        "unit": "%", "low": 40, "high": 75, "panel": "cbc",  # 范围
        "what_en": "Neutrophils are the first responders against bacteria.",  # 是什么
        "what_zh": "中性粒细胞是抵抗细菌的第一梯队。",
        "high_en": "A high percentage fits bacterial infection or acute inflammation.",  # 偏高
        "high_zh": "比例偏高符合细菌感染或急性炎症。",
        "low_en": "A low percentage is common after viral infections.",  # 偏低
        "low_zh": "比例偏低常见于病毒感染之后。",
        "advice_en": "Interpret it together with the total white cell count and your symptoms.",  # 建议
        "advice_zh": "结合白细胞总数与自身症状一起判断。",
    },
    {
        "key": "lymph", "en": "Lymphocyte percentage", "zh": "淋巴细胞百分比",  # 名称
        "aliases_en": ["lymph%", "lymphocyte", "lymph"],  # 英文别名
        "aliases_zh": ["淋巴细胞百分比", "淋巴细胞", "淋巴"],  # 中文别名
        "unit": "%", "low": 20, "high": 50, "panel": "cbc",  # 范围
        "what_en": "Lymphocytes handle viral defence and immune memory.",  # 是什么
        "what_zh": "淋巴细胞负责抗病毒与免疫记忆。",
        "high_en": "High percentages are typical of viral infections.",  # 偏高
        "high_zh": "比例偏高多见于病毒感染。",
        "low_en": "Low percentages can appear with stress, steroids or immune disorders.",  # 偏低
        "low_zh": "比例偏低可见于应激、激素使用或免疫问题。",
        "advice_en": "A single value is not diagnostic; trend it with your symptoms.",  # 建议
        "advice_zh": "单次数值不能诊断，需结合症状与复查趋势。",
    },
    {
        "key": "alt", "en": "Alanine aminotransferase (ALT)", "zh": "丙氨酸氨基转移酶（ALT）",  # 名称
        "aliases_en": ["alt", "alanine aminotransferase", "gpt"],  # 英文别名
        "aliases_zh": ["丙氨酸氨基转移酶", "谷丙转氨酶", "alt"],  # 中文别名
        "unit": "U/L", "low": 7, "high": 40, "panel": "liver",  # 范围
        "what_en": "ALT is an enzyme concentrated in liver cells; leakage raises blood levels.",  # 是什么
        "what_zh": "ALT 是集中在肝细胞内的酶，肝细胞受损时会漏到血液里。",
        "high_en": "High ALT suggests liver cell injury from fatty liver, alcohol, drugs or viral hepatitis.",  # 偏高
        "high_zh": "偏高提示肝细胞损伤，常见于脂肪肝、饮酒、药物或病毒性肝炎。",
        "low_en": "Low ALT is usually not clinically important.",  # 偏低
        "low_zh": "ALT 偏低通常没有临床意义。",
        "advice_en": "Avoid alcohol and unnecessary drugs, and repeat the test in 2–4 weeks.",  # 建议
        "advice_zh": "避免饮酒与不必要的药物，2~4 周后复查。",
    },
    {
        "key": "ast", "en": "Aspartate aminotransferase (AST)", "zh": "天门冬氨酸氨基转移酶（AST）",  # 名称
        "aliases_en": ["ast", "aspartate aminotransferase", "got"],  # 英文别名
        "aliases_zh": ["天门冬氨酸氨基转移酶", "谷草转氨酶", "ast"],  # 中文别名
        "unit": "U/L", "low": 13, "high": 35, "panel": "liver",  # 范围
        "what_en": "AST is an enzyme found in liver, heart and muscle.",  # 是什么
        "what_zh": "AST 存在于肝脏、心肌与骨骼肌中。",
        "high_en": "High AST can come from liver injury but also from muscle strain or intense exercise.",  # 偏高
        "high_zh": "偏高可能来自肝损伤，也可能来自肌肉劳损或剧烈运动。",
        "low_en": "Low AST is rarely meaningful.",  # 偏低
        "low_zh": "AST 偏低通常无意义。",
        "advice_en": "Compare AST with ALT; an AST/ALT ratio above 1 deserves a doctor's review.",  # 建议
        "advice_zh": "与 ALT 一起看；AST/ALT 比值大于 1 时应请医生评估。",
    },
    {
        "key": "ggt", "en": "Gamma-glutamyl transferase (GGT)", "zh": "γ-谷氨酰转移酶（GGT）",  # 名称
        "aliases_en": ["ggt", "gamma-glutamyl"],  # 英文别名
        "aliases_zh": ["γ-谷氨酰转移酶", "谷氨酰转肽酶", "ggt"],  # 中文别名
        "unit": "U/L", "low": 7, "high": 45, "panel": "liver",  # 范围
        "what_en": "GGT is a liver and bile-duct enzyme sensitive to alcohol and bile flow.",  # 是什么
        "what_zh": "GGT 是肝胆系统酶，对酒精与胆汁排泄很敏感。",
        "high_en": "High GGT points to alcohol use, fatty liver or bile duct problems.",  # 偏高
        "high_zh": "偏高提示饮酒、脂肪肝或胆道问题。",
        "low_en": "Low GGT is not a concern.",  # 偏低
        "low_zh": "GGT 偏低无需担心。",
        "advice_en": "Stop alcohol for four weeks before repeating the liver panel.",  # 建议
        "advice_zh": "戒酒四周后复查肝功能。",
    },
    {
        "key": "tbil", "en": "Total bilirubin", "zh": "总胆红素",  # 名称
        "aliases_en": ["tbil", "total bilirubin", "bilirubin"],  # 英文别名
        "aliases_zh": ["总胆红素", "胆红素"],  # 中文别名
        "unit": "umol/L", "low": 3.4, "high": 20.5, "panel": "liver",  # 范围
        "what_en": "Bilirubin is the yellow breakdown product of old red blood cells.",  # 是什么
        "what_zh": "胆红素是衰老红细胞分解产生的黄色物质。",
        "high_en": "High bilirubin can mean liver processing problems or bile duct obstruction; jaundice may appear.",
        # 偏高
        "high_zh": "偏高可能提示肝脏处理能力下降或胆道梗阻，可能出现黄疸。",
        "low_en": "Low bilirubin is not clinically significant.",  # 偏低
        "low_zh": "胆红素偏低没有临床意义。",
        "advice_en": "Report yellow eyes or dark urine to a doctor promptly.",  # 建议
        "advice_zh": "若出现眼黄、尿色加深，请尽快就医。",
    },
    {
        "key": "alb", "en": "Albumin", "zh": "白蛋白",  # 名称
        "aliases_en": ["alb", "albumin"],  # 英文别名
        "aliases_zh": ["白蛋白", "清蛋白"],  # 中文别名
        "unit": "g/L", "low": 40, "high": 55, "panel": "liver",  # 范围
        "what_en": "Albumin is the main blood protein; it keeps fluid inside vessels and carries drugs.",  # 是什么
        "what_zh": "白蛋白是血浆主要蛋白，维持血管内胶体渗透压并运输药物。",
        "high_en": "High albumin usually reflects dehydration.",  # 偏高
        "high_zh": "偏高通常反映脱水。",
        "low_en": "Low albumin can reflect malnutrition, liver disease or protein loss through the kidney.",  # 偏低
        "low_zh": "偏低可见于营养不足、肝病或肾脏漏蛋白。",
        "advice_en": "Ensure adequate protein intake and ask about urine protein testing.",  # 建议
        "advice_zh": "保证蛋白质摄入；可询问是否需要查尿蛋白。",
    },
    {
        "key": "glu", "en": "Fasting glucose", "zh": "空腹血糖",  # 名称
        "aliases_en": ["glu", "glucose", "fbg", "fasting glucose", "fpg"],  # 英文别名
        "aliases_zh": ["空腹血糖", "血糖", "葡萄糖"],  # 中文别名
        "unit": "mmol/L", "low": 3.9, "high": 6.1, "panel": "glycemic",  # 范围
        "what_en": "Fasting glucose shows how well your body keeps blood sugar stable after an overnight fast.",  # 是什么
        "what_zh": "空腹血糖反映禁食一夜后身体维持血糖稳定的能力。",
        "high_en": "Repeated values of 7.0 mmol/L or more meet the diagnostic threshold for diabetes and need confirmation.",
        # 偏高
        "high_zh": "多次达到 7.0 mmol/L 及以上达到糖尿病诊断阈值，需要复核。",
        "low_en": "Values under 3.9 mmol/L are hypoglycaemia and can cause sweating, tremor or fainting.",  # 偏低
        "low_zh": "低于 3.9 mmol/L 属于低血糖，可出现出汗、手抖甚至晕厥。",
        "advice_en": "Keep the fasting condition strict and confirm with HbA1c; do not change medication on your own.",
        # 建议
        "advice_zh": "严格空腹复查并结合糖化血红蛋白；不要自行调整药物。",
    },
    {
        "key": "hba1c", "en": "HbA1c", "zh": "糖化血红蛋白",  # 名称
        "aliases_en": ["hba1c", "glycated haemoglobin", "glycated hemoglobin", "a1c"],  # 英文别名
        "aliases_zh": ["糖化血红蛋白", "糖化"],  # 中文别名
        "unit": "%", "low": 4.0, "high": 6.0, "panel": "glycemic",  # 范围
        "what_en": "HbA1c averages your blood glucose over the past two to three months.",  # 是什么
        "what_zh": "糖化血红蛋白反映过去 2~3 个月的平均血糖水平。",
        "high_en": "6.0–6.4% suggests prediabetes; 6.5% and above meets the diabetes threshold.",  # 偏高
        "high_zh": "6.0~6.4% 提示糖尿病前期；6.5% 及以上达到糖尿病阈值。",
        "low_en": "A low HbA1c can appear with anaemia or recent blood loss and may be falsely reassuring.",  # 偏低
        "low_zh": "偏低可见于贫血或近期失血，此时结果可能低估真实血糖。",
        "advice_en": "Use HbA1c together with fasting glucose; both are needed for a diagnosis.",  # 建议
        "advice_zh": "糖化血红蛋白要与空腹血糖一起看，二者结合才能判断。",
    },
    {
        "key": "tc", "en": "Total cholesterol", "zh": "总胆固醇",  # 名称
        "aliases_en": ["tc", "total cholesterol", "cholesterol"],  # 英文别名
        "aliases_zh": ["总胆固醇", "胆固醇"],  # 中文别名
        "unit": "mmol/L", "low": 2.8, "high": 5.2, "panel": "lipid",  # 范围
        "what_en": "Total cholesterol sums all cholesterol carried in your blood.",  # 是什么
        "what_zh": "总胆固醇是血液中各类胆固醇的总和。",
        "high_en": "High total cholesterol raises long-term cardiovascular risk, especially with low HDL.",  # 偏高
        "high_zh": "偏高会提高长期心血管风险，若同时 HDL 偏低风险更高。",
        "low_en": "Very low cholesterol is uncommon and usually not a concern by itself.",  # 偏低
        "low_zh": "偏低较少见，单独出现通常不必担心。",
        "advice_en": "Reduce saturated fat and recheck the full lipid panel in three months.",  # 建议
        "advice_zh": "减少饱和脂肪，三个月后复查完整血脂四项。",
    },
    {
        "key": "tg", "en": "Triglycerides", "zh": "甘油三酯",  # 名称
        "aliases_en": ["tg", "triglyceride", "triglycerides"],  # 英文别名
        "aliases_zh": ["甘油三酯", "三酰甘油"],  # 中文别名
        "unit": "mmol/L", "low": 0.45, "high": 1.70, "panel": "lipid",  # 范围
        "what_en": "Triglycerides store energy and rise strongly with sugar, alcohol and excess calories.",  # 是什么
        "what_zh": "甘油三酯是能量储存形式，受糖、酒精与热量摄入影响很大。",
        "high_en": "Levels above 1.7 mmol/L are common in insulin resistance; above 5.6 mmol/L raises pancreatitis risk.",
        # 偏高
        "high_zh": "高于 1.7 mmol/L 常见于胰岛素抵抗；高于 5.6 mmol/L 会增加胰腺炎风险。",
        "low_en": "Low triglycerides are generally harmless.",  # 偏低
        "low_zh": "偏低一般无害。",
        "advice_en": "Cut sugary drinks and alcohol, and repeat the test after a 10-hour fast.",  # 建议
        "advice_zh": "减少含糖饮料与酒精，空腹 10 小时后复查。",
    },
    {
        "key": "hdl", "en": "HDL cholesterol", "zh": "高密度脂蛋白胆固醇",  # 名称
        "aliases_en": ["hdl", "hdl-c", "high density lipoprotein"],  # 英文别名
        "aliases_zh": ["高密度脂蛋白", "高密度脂蛋白胆固醇", "hdl"],  # 中文别名
        "unit": "mmol/L", "low": 1.0, "high": 1.9, "panel": "lipid",  # 范围
        "what_en": "HDL is the 'good' cholesterol that carries excess cholesterol back to the liver.",  # 是什么
        "what_zh": "HDL 是“好胆固醇”，把多余胆固醇运回肝脏处理。",
        "high_en": "A high HDL is generally favourable.",  # 偏高
        "high_zh": "偏高通常是好事。",
        "low_en": "Low HDL is an independent cardiovascular risk factor, often with high triglycerides.",  # 偏低
        "low_zh": "偏低是独立的心血管风险因素，常与甘油三酯偏高并存。",
        "advice_en": "Aerobic exercise and smoking cessation raise HDL more reliably than any pill.",  # 建议
        "advice_zh": "有氧运动与戒烟比药物更能可靠地提高 HDL。",
    },
    {
        "key": "ldl", "en": "LDL cholesterol", "zh": "低密度脂蛋白胆固醇",  # 名称
        "aliases_en": ["ldl", "ldl-c", "low density lipoprotein"],  # 英文别名
        "aliases_zh": ["低密度脂蛋白", "低密度脂蛋白胆固醇", "ldl"],  # 中文别名
        "unit": "mmol/L", "low": 1.8, "high": 3.4, "panel": "lipid",  # 范围
        "what_en": "LDL delivers cholesterol to artery walls and is the main target of lipid therapy.",  # 是什么
        "what_zh": "LDL 把胆固醇送到血管壁，是降脂治疗的主要目标。",
        "high_en": "High LDL accelerates plaque formation; the target is lower for people with diabetes or heart disease.",
        # 偏高
        "high_zh": "偏高会加速动脉斑块形成；糖尿病或冠心病患者的目标值更低。",
        "low_en": "Low LDL is usually the result of treatment and is intended.",  # 偏低
        "low_zh": "偏低多为治疗结果，通常是期望的。",
        "advice_en": "Ask your doctor for a personal LDL target based on your overall risk.",  # 建议
        "advice_zh": "请医生根据整体风险给出个体化 LDL 目标值。",
    },
    {
        "key": "crea", "en": "Creatinine", "zh": "肌酐",  # 名称
        "aliases_en": ["crea", "creatinine", "scr"],  # 英文别名
        "aliases_zh": ["肌酐", "血肌酐"],  # 中文别名
        "unit": "umol/L", "low": 57, "high": 111, "panel": "kidney",  # 范围
        "what_en": "Creatinine is a muscle waste product cleared by the kidneys; it estimates kidney filtration.",
        # 是什么
        "what_zh": "肌酐是肌肉代谢废物，由肾脏排出，用来估计肾小球滤过功能。",
        "high_en": "High creatinine suggests reduced kidney filtration, dehydration or very high muscle mass.",  # 偏高
        "high_zh": "偏高提示肾脏滤过下降、脱水或肌肉量特别大。",
        "low_en": "Low creatinine is often seen with low muscle mass and is usually benign.",  # 偏低
        "low_zh": "偏低常见于肌肉量较少的人，通常无大碍。",
        "advice_en": "Keep hydrated and avoid NSAIDs before the repeat kidney panel.",  # 建议
        "advice_zh": "保持饮水；复查肾功能前避免非甾体抗炎药。",
    },
    {
        "key": "ua", "en": "Uric acid", "zh": "尿酸",  # 名称
        "aliases_en": ["ua", "uric acid"],  # 英文别名
        "aliases_zh": ["尿酸", "血尿酸"],  # 中文别名
        "unit": "umol/L", "low": 208, "high": 428, "panel": "kidney",  # 范围
        "what_en": "Uric acid is the end product of purine breakdown and can crystallise in joints.",  # 是什么
        "what_zh": "尿酸是嘌呤代谢终产物，过高会在关节析出结晶。",
        "high_en": "High uric acid raises gout risk and is linked with metabolic syndrome.",  # 偏高
        "high_zh": "偏高会增加痛风风险，并与代谢综合征相关。",
        "low_en": "Low uric acid is rarely significant.",  # 偏低
        "low_zh": "尿酸偏低通常无临床意义。",
        "advice_en": "Limit beer, seafood and fructose; drink enough water.",  # 建议
        "advice_zh": "少喝啤酒、少吃海鲜与高果糖食物，多喝水。",
    },
    {
        "key": "tsh", "en": "Thyroid-stimulating hormone (TSH)", "zh": "促甲状腺激素（TSH）",  # 名称
        "aliases_en": ["tsh", "thyroid stimulating hormone"],  # 英文别名
        "aliases_zh": ["促甲状腺激素", "tsh"],  # 中文别名
        "unit": "mIU/L", "low": 0.27, "high": 4.2, "panel": "thyroid",  # 范围
        "what_en": "TSH tells the thyroid how much hormone to produce.",  # 是什么
        "what_zh": "TSH 指挥甲状腺分泌多少激素。",
        "high_en": "High TSH usually means an underactive thyroid (hypothyroidism).",  # 偏高
        "high_zh": "偏高通常提示甲状腺功能减退。",
        "low_en": "Low TSH suggests an overactive thyroid or too much thyroid medication.",  # 偏低
        "low_zh": "偏低提示甲状腺功能亢进或甲状腺药物过量。",
        "advice_en": "Interpret TSH together with free T4 and your symptoms.",  # 建议
        "advice_zh": "TSH 要结合游离 T4 与症状一起判断。",
    },
]  # 指标列表结束

# 指标 key -> 元信息，便于 O(1) 查询。
CATALOG_BY_KEY = {item["key"]: item for item in CATALOG}  # 构建索引

# 危险阈值：超过即触发“立即就医”提示（保守设置，仅用于演示，不构成诊断）。
CRITICAL = {  # key -> (下限, 上限, 英文说明, 中文说明)
    "glu": (
        3.0, 13.9, "Glucose outside 3.0–13.9 mmol/L can be an emergency.",
        "血糖低于 3.0 或高于 13.9 mmol/L 可能属于急症。"),
    "wbc": (None, 30.0, "White cells above 30 ×10^9/L need same-day review.", "白细胞高于 30 ×10^9/L 需当日就诊。"),
    "plt": (30.0, None, "Platelets below 30 ×10^9/L carry a bleeding risk.", "血小板低于 30 ×10^9/L 有出血风险。"),
    "hgb": (60.0, None, "Haemoglobin below 60 g/L is severe anaemia.", "血红蛋白低于 60 g/L 属于重度贫血。"),
    "alt": (None, 300.0, "ALT above 300 U/L suggests acute liver injury.", "ALT 高于 300 U/L 提示急性肝损伤。"),
    "tbil": (None, 100.0, "Bilirubin above 100 umol/L needs urgent review.", "总胆红素高于 100 umol/L 需尽快就诊。"),
    "crea": (None, 500.0, "Creatinine above 500 umol/L suggests severe kidney impairment.",
             "肌酐高于 500 umol/L 提示严重肾功能受损。"),
}  # 阈值表结束

# 红旗症状关键词：报告文本里出现这些词，直接给出“立即就医”建议。
RED_FLAG_WORDS = [  # 中英文关键词
    "chest pain", "shortness of breath", "fainting", "unconscious", "severe abdominal pain",
    "vomiting blood", "blood in stool", "confusion", "seizure",
    "胸痛", "呼吸困难", "晕厥", "昏迷", "剧烈腹痛", "呕血", "便血", "意识模糊", "抽搐",
]  # 关键词结束

# 免责声明：任何结果都会带上，前端还有独立的确认弹窗。
DISCLAIMER_EN = ("This tool only reformats and explains values that appear in the text you pasted. "
                 "It is not a diagnosis, not medical advice, and it never invents values that were not provided. "
                 "Always confirm with a licensed clinician.")  # 英文免责
DISCLAIMER_ZH = ("本工具只对您粘贴文本中真实出现的数值做格式化与通俗解释，不构成诊断，也不构成医疗建议，"
                 "并且绝不会编造未提供的指标。请务必由执业医师确认。")  # 中文免责

# ---------------------------------------------------------------------------
# 二、内置示例报告（血常规 / 肝功能 / 代谢三项）
# ---------------------------------------------------------------------------

EXAMPLES = [  # 示例列表
    {
        "id": "cbc",
        "title_en": "Blood routine with infection pattern",  # 英文标题
        "title_zh": "血常规：感染表现",  # 中文标题
        "text": "Blood routine\nWBC 12.8 10^9/L  reference 3.5-9.5\nNEUT% 82.4 %  reference 40-75\nLYMPH% 12.1 %  reference 20-50\nRBC 4.62 10^12/L  reference 4.3-5.8\nHGB 138 g/L  reference 130-175\nPLT 236 10^9/L  reference 125-350",
        # 报告正文
    },
    {
        "id": "liver",
        "title_en": "Liver panel after fatty liver follow-up",  # 英文标题
        "title_zh": "肝功能：脂肪肝复查",  # 中文标题
        "text": "Liver function\nALT 86 U/L  reference 7-40\nAST 54 U/L  reference 13-35\nGGT 92 U/L  reference 7-45\nTBIL 15.8 umol/L  reference 3.4-20.5\nALB 45.2 g/L  reference 40-55",
        # 报告正文
    },
    {
        "id": "metabolic",
        "title_en": "Metabolic and lipid panel",  # 英文标题
        "title_zh": "代谢与血脂组合",  # 中文标题
        "text": "Metabolic panel\n空腹血糖 8.6 mmol/L  参考范围 3.9-6.1\n糖化血红蛋白 7.4 %  参考范围 4.0-6.0\n甘油三酯 2.85 mmol/L  参考范围 0.45-1.70\nHDL 0.86 mmol/L  参考范围 1.0-1.9\nLDL 3.62 mmol/L  参考范围 1.8-3.4\n尿酸 486 umol/L  参考范围 208-428",
        # 报告正文
    },
]  # 示例结束

# ---------------------------------------------------------------------------
# 三、报告解析：词典 + 正则的医学 NER
# ---------------------------------------------------------------------------

NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")  # 通用数值正则

RANGE_RE = re.compile(r"(?:reference|ref\.?|normal range|参考范围|参考值|正常范围)\s*[:：]?\s*"  # 参考范围前缀
                      r"(-?\d+(?:\.\d+)?)\s*(?:-|~|–|—|to)\s*(-?\d+(?:\.\d+)?)", re.I)  # 两个数值


def _line_value(line):  # 从一行中取第一个数值
    """返回 (数值, 原文匹配)；没有数字时返回 (None, None)。"""
    match = NUMBER_RE.search(line or "")  # 搜索数值
    if not match:  # 没有数字
        return None, None  # 返回空
    try:  # 解析浮点
        return float(match.group(0)), match.group(0)  # 返回数值与原文
    except ValueError:  # 极端情况
        return None, None  # 视为无值


def _match_indicator(line):  # 判断一行是否提到某个指标
    """返回 (指标元信息, 命中的别名)；未命中返回 (None, None)。"""
    low = (line or "").lower()  # 英文别名不区分大小写
    best = None  # 命中结果
    for item in CATALOG:  # 遍历词典
        for alias in item["aliases_en"]:  # 英文别名
            if alias in low:  # 子串命中
                if best is None or len(alias) > len(best[1]):  # 取更长的别名，减少误判
                    best = (item, alias)  # 记录
        for alias in item["aliases_zh"]:  # 中文别名
            if alias in (line or ""):  # 中文不分大小写
                if best is None or len(alias) > len(best[1]):  # 取更长别名
                    best = (item, alias)  # 记录
    return best if best else (None, None)  # 返回


def _detect_range(line, item):  # 解析参考范围
    """优先使用报告行里写的参考范围，否则退回词典默认值。"""
    match = RANGE_RE.search(line or "")  # 查找范围
    if match:  # 报告里有
        low, high = float(match.group(1)), float(match.group(2))  # 解析两数
        if low > high:  # 大小颠倒
            low, high = high, low  # 交换
        return low, high, True  # 返回（标记来自报告）
    return float(item["low"]), float(item["high"]), False  # 退回默认


def _status(value, low, high):  # 判定状态
    """返回 high / normal / low 三态。"""
    if value is None:  # 无值
        return "unknown"  # 未知
    if value > high:  # 超过上限
        return "high"  # 偏高
    if value < low:  # 低于下限
        return "low"  # 偏低
    return "normal"  # 正常


def parse_report(text):  # 解析整份报告
    """返回指标列表、未识别行与统计；同一指标出现多次时保留最后一次。"""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]  # 去空行
    items = {}  # key -> 结果（后出现的覆盖前者）
    unrecognized = []  # 含数字但没匹配到指标的行
    for index, line in enumerate(lines):  # 逐行扫描
        item, alias = _match_indicator(line)  # 识别指标
        if item is None:  # 未识别
            if NUMBER_RE.search(line):  # 但含数字
                unrecognized.append({"line": index + 1, "text": line[:160]})  # 记录为未识别
            continue  # 下一行
        value, raw = _line_value(line)  # 取数值
        if value is None:  # 没有数值
            unrecognized.append({"line": index + 1, "text": line[:160]})  # 记录
            continue  # 下一行
        low, high, from_report = _detect_range(line, item)  # 参考范围
        status = _status(value, low, high)  # 三态判定
        unit_match = re.search(re.escape(item["unit"]), line, re.I)  # 行内是否写了单位
        items[item["key"]] = {  # 保存结果
            "key": item["key"],  # id
            "name_en": item["en"],  # 英文名
            "name_zh": item["zh"],  # 中文名
            "panel": item["panel"],  # 大类
            "value": value,  # 数值
            "raw_value": raw,  # 原文数值（保留小数位）
            "unit": item["unit"] if not unit_match else unit_match.group(0),  # 单位
            "low": low, "high": high,  # 参考范围
            "range_from_report": from_report,  # 范围是否来自报告
            "status": status,  # high/normal/low
            "status_en": {"high": "Above range", "normal": "Within range", "low": "Below range"}.get(status, "Unknown"),
            # 英文状态
            "status_zh": {"high": "偏高", "normal": "正常", "low": "偏低"}.get(status, "未知"),  # 中文状态
            "source_line": index + 1,  # 来源行号（可追溯）
            "source_text": line[:200],  # 来源原文
            "matched_alias": alias,  # 命中的别名
        }  # 结束
    ordered = [items[item["key"]] for item in CATALOG if item["key"] in items]  # 按词典顺序输出
    abnormal = [it for it in ordered if it["status"] in ("high", "low")]  # 异常项
    return {  # 返回
        "items": ordered,  # 指标
        "abnormal": abnormal,  # 异常项
        "abnormal_count": len(abnormal),  # 异常数量
        "recognized": len(ordered),  # 识别数量
        "unrecognized": unrecognized[:20],  # 未识别行（最多 20 条）
        "line_count": len(lines),  # 总行数
    }  # 结束


# ---------------------------------------------------------------------------
# 四、合成数据训练：逻辑回归（代谢风险）+ 决策树（风险等级）
# ---------------------------------------------------------------------------

FEATURE_KEYS = ["glu", "hba1c", "tg", "hdl", "alt", "ua"]  # 模型使用的六个特征
FEATURE_NAMES = ["glucose", "hba1c", "triglycerides", "hdl", "alt", "uric_acid"]  # 英文特征名

# 特征缩放因子：把不同量纲压到同一数量级，否则梯度下降会被大数值特征主导。
FEATURE_SCALE = [10.0, 10.0, 3.0, 2.0, 100.0, 500.0]  # 每个特征的除数

# 特征缺失时的填充值（人群常见中位数），并在结果里标注“已填充”。
FEATURE_DEFAULT = {"glu": 5.2, "hba1c": 5.4, "tg": 1.2, "hdl": 1.3, "alt": 24.0, "ua": 330.0}  # 默认填充

# 训练标签阈值：潜在风险分数超过该值即视为阳性。
LABEL_THRESHOLD = 0.95  # 阈值


def _synthetic_dataset(size=420, seed=20260406):  # 生成合成训练数据
    """用固定种子生成“生理上合理”的样本，保证每次启动数据一致。"""
    rnd = random.Random(seed)  # 固定随机源
    rows, labels, levels = [], [], []  # 特征 / 二分类标签 / 三档等级
    for _ in range(size):  # 逐样本生成
        latent = rnd.random()  # 潜在风险 0~1
        glucose = round(4.0 + latent * 7.4 + rnd.gauss(0, 0.55), 1)  # 血糖 4.0~11.4
        hba1c = round(4.9 + latent * 4.0 + rnd.gauss(0, 0.28), 1)  # 糖化 4.9~8.9
        tg = round(0.6 + latent * 2.8 + rnd.gauss(0, 0.25), 2)  # 甘油三酯
        hdl = round(1.75 - latent * 0.75 + rnd.gauss(0, 0.11), 2)  # HDL 随风险下降
        alt = round(16 + latent * 60 + rnd.gauss(0, 7), 0)  # ALT
        ua = round(270 + latent * 220 + rnd.gauss(0, 30), 0)  # 尿酸
        score = (0.72 * ((glucose - 4.0) / 7.4) + 0.50 * ((hba1c - 4.9) / 4.0)  # 线性潜在分数
                 + 0.35 * ((tg - 0.6) / 2.8) - 0.30 * ((hdl - 1.0) / 0.75)  # 血脂项
                 + 0.25 * ((alt - 16) / 60) + 0.15 * ((ua - 270) / 220))  # 肝/尿酸项
        noisy = score + rnd.gauss(0, 0.18)  # 加入噪声，避免完全线性可分
        label = 1 if noisy > LABEL_THRESHOLD else 0  # 二分类标签
        level = "high" if noisy > LABEL_THRESHOLD + 0.30 else (  # 三档等级
            "medium" if noisy > LABEL_THRESHOLD - 0.20 else "low")  # 中 / 低
        rows.append([glucose, hba1c, tg, hdl, alt, ua])  # 原始特征
        labels.append(label)  # 标签
        levels.append(level)  # 等级
    return rows, labels, levels  # 返回


def _scale_row(raw_row):  # 特征缩放
    """返回缩放后的特征向量，供逻辑回归与决策树使用。"""
    return [raw_row[i] / FEATURE_SCALE[i] for i in range(len(raw_row))]  # 逐项相除


def _train_models():  # 训练两个模型
    """返回 (逻辑回归模型, 训练准确率, 决策树, 决策树特征名)。"""
    rows, labels, levels = _synthetic_dataset()  # 合成数据
    scaled = [_scale_row(row) for row in rows]  # 缩放
    model = logistic_regression_fit(scaled, labels, lr=0.6, epochs=900, l2=0.01)  # 训练逻辑回归
    correct = 0  # 训练集正确数
    for row, label in zip(scaled, labels):  # 遍历训练样本
        pred = 1 if logistic_predict_proba(model, row) >= 0.5 else 0  # 预测
        correct += 1 if pred == label else 0  # 累计
    accuracy = round(correct / float(len(labels)), 4)  # 训练准确率
    tree_rows = []  # 决策树特征
    for row, level in zip(rows, levels):  # 逐样本构造
        abnormal = 0  # 异常项计数
        if row[0] > 6.1:  # 血糖超上限
            abnormal += 1  # 计数
        if row[1] > 6.0:  # 糖化超上限
            abnormal += 1  # 计数
        if row[2] > 1.7:  # 甘油三酯超上限
            abnormal += 1  # 计数
        if row[3] < 1.0:  # HDL 偏低
            abnormal += 1  # 计数
        tree_rows.append([abnormal, row[0], row[1], row[2]])  # 四个可解释特征
    tree = decision_tree_fit(tree_rows, levels,  # 训练 ID3 决策树
                             feature_names=["abnormal_count", "glucose", "hba1c", "triglycerides"],  # 特征名
                             max_depth=4, min_samples=3)  # 控制深度
    return model, accuracy, tree, len(labels)  # 返回


RISK_MODEL, RISK_ACCURACY, RISK_TREE, RISK_SAMPLES = _train_models()  # 模块加载时训练一次

# ---------------------------------------------------------------------------
# 五、解释生成：逐指标卡片 + 总体建议
# ---------------------------------------------------------------------------

PANEL_NAMES = {  # 检查大类双语名
    "cbc": {"en": "Blood routine", "zh": "血常规"},  # 血常规
    "liver": {"en": "Liver function", "zh": "肝功能"},  # 肝功能
    "glycemic": {"en": "Glucose control", "zh": "血糖"},  # 血糖
    "lipid": {"en": "Blood lipids", "zh": "血脂"},  # 血脂
    "kidney": {"en": "Kidney & uric acid", "zh": "肾功能与尿酸"},  # 肾/尿酸
    "thyroid": {"en": "Thyroid", "zh": "甲状腺"},  # 甲状腺
}  # 映射结束


def _explain_item(item):  # 生成单个指标的解释卡片
    """把词典解释与本次状态拼成一张双语卡片，并附原文行号。"""
    meta = CATALOG_BY_KEY[item["key"]]  # 取词典元信息
    if item["status"] == "high":  # 偏高
        meaning_en, meaning_zh = meta["high_en"], meta["high_zh"]  # 偏高解释
        advice_en, advice_zh = meta["advice_en"], meta["advice_zh"]  # 建议
    elif item["status"] == "low":  # 偏低
        meaning_en, meaning_zh = meta["low_en"], meta["low_zh"]  # 偏低解释
        advice_en, advice_zh = meta["advice_en"], meta["advice_zh"]  # 建议
    else:  # 正常
        meaning_en = "This value is inside the reference range; no action is needed for this item alone."  # 英文
        meaning_zh = "该数值在参考范围内，单独这一项无需处理。"  # 中文
        advice_en = "Keep your current routine and recheck at your next scheduled visit."  # 建议
        advice_zh = "保持现有生活方式，按计划体检复查即可。"  # 建议
    return {  # 返回卡片
        "key": item["key"],  # id
        "name_en": item["name_en"], "name_zh": item["name_zh"],  # 名称
        "panel": item["panel"],  # 大类
        "panel_en": PANEL_NAMES.get(item["panel"], {}).get("en", item["panel"]),  # 大类英文
        "panel_zh": PANEL_NAMES.get(item["panel"], {}).get("zh", item["panel"]),  # 大类中文
        "value": item["value"], "unit": item["unit"],  # 数值与单位
        "low": item["low"], "high": item["high"],  # 参考范围
        "status": item["status"],  # 状态
        "status_en": item["status_en"], "status_zh": item["status_zh"],  # 状态文案
        "what_en": meta["what_en"], "what_zh": meta["what_zh"],  # 是什么
        "meaning_en": meaning_en, "meaning_zh": meaning_zh,  # 意味着什么
        "advice_en": advice_en, "advice_zh": advice_zh,  # 建议
        "source_line": item["source_line"],  # 来源行
        "source_text": item["source_text"],  # 来源原文
    }  # 结束


def _panel_summary(explained):  # 按大类汇总异常
    """返回 [{panel, abnormal, keys}]，按异常数量降序。"""
    buckets = {}  # 大类 -> 计数器
    for card in explained:  # 遍历卡片
        if card["status"] not in ("high", "low"):  # 只看异常
            continue  # 跳过正常项
        bucket = buckets.setdefault(card["panel"], {"panel": card["panel"],  # 取或建
                                                    "panel_en": card["panel_en"],  # 英文名
                                                    "panel_zh": card["panel_zh"],  # 中文名
                                                    "keys": []})  # 指标列表
        bucket["keys"].append(card["key"])  # 记录
    result = list(buckets.values())  # 转为列表
    for item in result:  # 补数量
        item["count"] = len(item["keys"])  # 数量
    result.sort(key=lambda x: x["count"], reverse=True)  # 异常多的排前面
    return result  # 返回


def _overall_advice(panels, risk_level):  # 总体生活建议
    """根据异常大类与风险等级给出 3~6 条双语建议。"""
    advice = []  # 建议容器
    keys = set()  # 大类集合
    for panel in panels:  # 遍历大类
        keys.add(panel["panel"])  # 记录
    if "glycemic" in keys:  # 血糖异常
        advice.append({
            "en": "Keep a strict fasting window before the next test, reduce sugary drinks, and walk 30 minutes a day.",
            "zh": "下次化验前严格空腹，减少含糖饮料，每天快走 30 分钟。",
        })
    if "lipid" in keys:  # 血脂异常
        advice.append({
            "en": "Swap saturated fat for olive oil and fish, and recheck the lipid panel after three months of diet change.",
            "zh": "用橄榄油与鱼类替代饱和脂肪，饮食调整三个月后复查血脂。",
        })
    if "liver" in keys:  # 肝功能异常
        advice.append({
            "en": "Avoid alcohol completely for four weeks and review every medicine and supplement you take with a doctor.",
            "zh": "四周内完全戒酒，并把正在服用的药物与保健品交给医生复核。",
        })
    if "cbc" in keys:  # 血常规异常
        advice.append({
            "en": "Repeat the blood count after your fever or infection resolves; a single abnormal count is not a diagnosis.",
            "zh": "退烧或感染痊愈后复查血常规；单次异常不能作为诊断依据。",
        })
    if "kidney" in keys:  # 肾/尿酸异常
        advice.append({
            "en": "Drink 1.5–2 litres of water a day, limit beer and seafood, and avoid painkillers such as ibuprofen.",
            "zh": "每天饮水 1.5~2 升，少喝啤酒、少吃海鲜，避免布洛芬等止痛药。",
        })
    if "thyroid" in keys:  # 甲状腺异常
        advice.append({
            "en": "Ask for free T4 with the next TSH test; thyroid results must be read as a pair.",
            "zh": "下次查 TSH 时一并查游离 T4；甲状腺指标必须成对解读。",
        })
    if risk_level == "high":  # 高风险
        advice.append({
            "en": "Book a face-to-face appointment within two weeks and bring this report and your medication list.",
            "zh": "两周内预约面诊，并带上这份报告与用药清单。",
        })
    elif risk_level == "medium":  # 中风险
        advice.append({
            "en": "Schedule a routine follow-up in one to three months and keep a simple food and exercise log.",
            "zh": "1~3 个月内安排一次常规复查，并记录简单的饮食与运动日志。",
        })
    else:  # 低风险
        advice.append({
            "en": "Keep your current habits and repeat the panel at your annual check-up.",
            "zh": "保持现有习惯，年度体检时复查即可。",
        })
    advice.append({  # 通用建议
        "en": "Discuss every abnormal value with a licensed clinician; this tool explains, it does not diagnose.",
        "zh": "请把每个异常值交给执业医师讨论；本工具只做解释，不做诊断。",
    })
    return advice[:6]  # 最多 6 条


def _risk_assessment(parsed):  # 代谢风险评估
    """用报告中的六个特征喂给逻辑回归与决策树，缺失值用中位数填充并标注。"""
    lookup = {item["key"]: item for item in parsed["items"]}  # key -> 指标
    raw = []  # 原始特征
    imputed = []  # 被填充的特征
    for key in FEATURE_KEYS:  # 遍历特征
        if key in lookup:  # 报告里有
            raw.append(float(lookup[key]["value"]))  # 用真实值
        else:  # 报告里没有
            raw.append(FEATURE_DEFAULT[key])  # 用默认值
            imputed.append(key)  # 记录
    scaled = _scale_row(raw)  # 缩放
    probability = round(logistic_predict_proba(RISK_MODEL, scaled), 4)  # 风险概率
    abnormal_count = 0  # 异常计数
    if raw[0] > 6.1: abnormal_count += 1  # 血糖
    if raw[1] > 6.0: abnormal_count += 1  # 糖化
    if raw[2] > 1.7: abnormal_count += 1  # 甘油三酯
    if raw[3] < 1.0: abnormal_count += 1  # HDL
    features = [abnormal_count, raw[0], raw[1], raw[2]]  # 决策树特征
    level = decision_tree_predict(RISK_TREE, features) or "low"  # 决策树等级
    level_en = {"low": "Low", "medium": "Moderate", "high": "High"}.get(level, level)  # 英文
    level_zh = {"low": "低", "medium": "中等", "high": "高"}.get(level, level)  # 中文
    contributions = []  # 特征贡献
    for index, key in enumerate(FEATURE_KEYS):  # 遍历特征
        weight = RISK_MODEL["w"][index] if index < len(RISK_MODEL["w"]) else 0.0  # 模型权重
        contributions.append({  # 记录
            "key": key,  # 特征 id
            "name_en": CATALOG_BY_KEY[key]["en"],  # 英文名
            "name_zh": CATALOG_BY_KEY[key]["zh"],  # 中文名
            "value": raw[index],  # 取值
            "weight": round(weight, 3),  # 标准化权重
            "contribution": round(weight * scaled[index], 3),  # 本次贡献
            "imputed": key in imputed,  # 是否填充
        })
    return {  # 返回
        "probability": probability,  # 0~1 概率
        "level": level, "level_en": level_en, "level_zh": level_zh,  # 等级
        "abnormal_count": abnormal_count,  # 异常项数
        "features": features,  # 决策树特征
        "contributions": contributions,  # 特征贡献
        "imputed": imputed,  # 被填充的特征
        "model": {"accuracy": RISK_ACCURACY, "samples": RISK_SAMPLES,  # 模型信息
                  "synthetic": True},  # 标注为合成数据
        "tree_rules": tree_to_rules(RISK_TREE)[:8],  # 可读规则
    }  # 结束


def _safety(parsed, text):  # 安全守卫
    """检查危险阈值与红旗症状，返回需要立即就医的条目。"""
    critical = []  # 危险项
    for item in parsed["items"]:  # 遍历指标
        bounds = CRITICAL.get(item["key"])  # 查阈值
        if not bounds:  # 无阈值
            continue  # 跳过
        low, high, text_en, text_zh = bounds  # 解包
        hit = (low is not None and item["value"] < low) or (high is not None and item["value"] > high)  # 越界判断
        if hit:  # 命中
            critical.append({  # 记录
                "key": item["key"],  # 指标
                "name_en": item["name_en"], "name_zh": item["name_zh"],  # 名称
                "value": item["value"], "unit": item["unit"],  # 数值
                "text_en": text_en, "text_zh": text_zh,  # 说明
                "source_line": item["source_line"],  # 来源
            })
    flags = []  # 红旗症状
    low_text = (text or "").lower()  # 统一小写
    for word in RED_FLAG_WORDS:  # 遍历关键词
        if word in low_text:  # 命中
            flags.append(word)  # 记录
    return {  # 返回
        "critical": critical,  # 危险指标
        "symptoms": flags,  # 红旗症状
        "urgent": bool(critical or flags),  # 是否需要立即就医
        "action_en": (
            "Seek emergency care now: call your local emergency number or go to the nearest emergency department. "
            "Take this report with you.") if (
                critical or flags) else "No emergency threshold was triggered by the text you pasted.",  # 英文行动
        "action_zh": ("请立即就医：拨打急救电话或前往最近的急诊，并带上这份报告。"
                      ) if (critical or flags) else "您粘贴的文本未触发紧急阈值。",  # 中文行动
    }  # 结束


def interpret(text):  # 解读入口
    """返回完整解读结果；完全无法识别时进入“拒答”分支，不编造任何指标。"""
    parsed = parse_report(text)  # 解析
    if not parsed["items"]:  # 一个指标都没识别到
        return {  # 拒答结果
            "refused": True,  # 标记拒答
            "reason": "no_recognized_indicator",  # 原因
            "message_en": ("I could not find any indicator I know in the text you pasted, so I will not guess. "
                           "Paste lines such as 'ALT 86 U/L reference 7-40', or pick one of the built-in examples."),
            # 英文
            "message_zh": ("您粘贴的文本里没有我认识的指标，我不会凭空猜测。请粘贴类似"
                           "'ALT 86 U/L 参考范围 7-40' 的行，或直接选择内置示例。"),  # 中文
            "disclaimer_en": DISCLAIMER_EN,  # 免责声明
            "disclaimer_zh": DISCLAIMER_ZH,  # 免责声明
            "items": [], "explanations": [], "unrecognized": parsed["unrecognized"],  # 空结果
            "recognized": 0,  # 识别数
        }  # 结束
    explained = [_explain_item(item) for item in parsed["items"]]  # 逐项解释
    risk = _risk_assessment(parsed)  # 风险模型
    safety = _safety(parsed, text)  # 安全守卫
    panels = _panel_summary(explained)  # 大类汇总
    advice = _overall_advice(panels, risk["level"])  # 总体建议
    return {  # 返回完整结果
        "refused": False,  # 未拒答
        "recognized": parsed["recognized"],  # 识别数
        "abnormal_count": parsed["abnormal_count"],  # 异常数
        "items": parsed["items"],  # 指标原表
        "explanations": explained,  # 解释卡片
        "unrecognized": parsed["unrecognized"],  # 未识别行
        "panels": panels,  # 大类汇总
        "risk": risk,  # 风险
        "safety": safety,  # 安全守卫
        "advice": advice,  # 总体建议
        "disclaimer_en": DISCLAIMER_EN,  # 免责声明
        "disclaimer_zh": DISCLAIMER_ZH,  # 免责声明
        "summary_en": _summary(parsed, risk, safety, lang="en"),  # 英文摘要
        "summary_zh": _summary(parsed, risk, safety, lang="zh"),  # 中文摘要
    }  # 结束


def _summary(parsed, risk, safety, lang):  # 生成摘要
    """摘要顺序：识别数量 → 异常数量 → 风险等级 → 是否需要立即就医。"""
    if lang == "zh":  # 中文
        base = "共识别 %d 项指标，其中 %d 项超出参考范围；代谢风险等级为%s（概率 %.1f%%）。" % (  # 模板
            parsed["recognized"], parsed["abnormal_count"], risk["level_zh"], risk["probability"] * 100)  # 参数
        return base + (
            "检测到需要立即就医的信号，请马上联系医生。" if safety["urgent"] else "未触发紧急阈值，仍需门诊复核。")  # 追加
    base = (
            "Recognised %d indicators, %d of them outside the reference range; metabolic risk level is %s (%.1f%%)."  # 模板
            % (parsed["recognized"], parsed["abnormal_count"], risk["level_en"], risk["probability"] * 100))  # 参数
    return base + (" An urgent-care signal was detected — contact a clinician immediately." if safety["urgent"]
                   else " No emergency threshold was triggered, but a routine review is still needed.")  # 追加


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------

def _store():  # 取数据仓库
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户
    """Bearer 优先，其次 Cookie；游客返回 None。"""
    header = request.headers.get("Authorization", "")  # 读取头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 提取
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.post("/engine/interpret")  # 解读接口
def interpret_view():  # 视图
    """接收报告文本，返回指标表、风险、解释、建议与免责声明。"""
    data = request.get_json(silent=True) or {}  # 解析
    text = data.get("text") or ""  # 文本
    if not text.strip():  # 空输入
        return jsonify({"ok": False, "error": "report text is required"}), 400  # 400
    if len(text) > 20000:  # 体积限制
        return jsonify({"ok": False, "error": "input too large"}), 413  # 413
    result = interpret(text)  # 解读
    user = _current_user()  # 当前用户
    if user:  # 记录审计
        _store().log(user["username"], "medical_interpret", {"recognized": result["recognized"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/catalog")  # 指标词典
def catalog():  # 视图
    """返回指标词典（含解释）、示例报告与模型信息。"""
    items = []  # 词典
    for item in CATALOG:  # 遍历
        items.append({  # 精简结构
            "key": item["key"], "en": item["en"], "zh": item["zh"],  # 名称
            "unit": item["unit"], "low": item["low"], "high": item["high"],  # 单位与范围
            "panel": item["panel"],  # 大类
            "what_en": item["what_en"], "what_zh": item["what_zh"],  # 是什么
        })
    return jsonify({"ok": True, "data": {  # 返回
        "catalog": items,  # 词典
        "examples": EXAMPLES,  # 示例
        "model": {"accuracy": RISK_ACCURACY, "samples": RISK_SAMPLES,  # 模型信息
                  "features": FEATURE_NAMES, "synthetic": True},  # 特征
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_zh": DISCLAIMER_ZH,  # 免责
    }})  # 结束


@bp.get("/engine/history")  # 历史与趋势
def history():  # 视图
    """返回当前用户的保存记录，并按指标聚合趋势序列。"""
    user = _current_user()  # 用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    records = _store().list_records(user_id=user["id"], kind="medical_report", limit=50)  # 读取
    entries = []  # 记录列表
    series = {}  # key -> 点列表
    for record in records:  # 遍历
        payload = record.get("payload") or {}  # 载荷
        entries.append({  # 摘要
            "id": record["id"],  # id
            "at": record.get("created_at"),  # 时间
            "recognized": payload.get("recognized", 0),  # 识别数
            "abnormal": payload.get("abnormal", 0),  # 异常数
            "risk": payload.get("risk"),  # 风险等级
            "probability": payload.get("probability", 0),  # 概率
            "summary_en": payload.get("summary_en", ""),  # 摘要
            "summary_zh": payload.get("summary_zh", ""),  # 摘要
        })
        for point in payload.get("values", []):  # 遍历保存的数值
            series.setdefault(point["key"], []).append({  # 追加点
                "at": record.get("created_at"),  # 时间
                "value": point["value"],  # 数值
            })
    trends = []  # 趋势列表
    for key, points in series.items():  # 遍历
        item = CATALOG_BY_KEY.get(key)  # 取元信息
        if not item:  # 未知键
            continue  # 跳过
        points.sort(key=lambda p: p["at"] or "")  # 按时间排序
        trends.append({  # 组装
            "key": key,  # id
            "name_en": item["en"], "name_zh": item["zh"],  # 名称
            "unit": item["unit"], "low": item["low"], "high": item["high"],  # 单位与范围
            "points": points[-12:],  # 最近 12 次
        })
    trends.sort(key=lambda t: len(t["points"]), reverse=True)  # 点多的在前
    return jsonify({"ok": True, "data": {"entries": entries, "trends": trends}})  # 返回


@bp.post("/engine/report")  # 保存报告
def save_report():  # 视图
    """重新解读并保存一份摘要（只保存识别到的真实数值，便于趋势图）。"""
    user = _current_user()  # 用户
    if not user:  # 未登录
        return jsonify({"ok": False, "error": "authentication required"}), 401  # 401
    data = request.get_json(silent=True) or {}  # 解析
    text = (data.get("text") or "")[:20000]  # 文本
    if not text.strip():  # 空
        return jsonify({"ok": False, "error": "report text is required"}), 400  # 400
    result = interpret(text)  # 重新解读
    if result["refused"]:  # 没有识别到指标
        return jsonify({"ok": False, "error": "no recognized indicator to save"}), 400  # 拒绝保存
    payload = {  # 保存载荷
        "recognized": result["recognized"],  # 识别数
        "abnormal": result["abnormal_count"],  # 异常数
        "risk": result["risk"]["level"],  # 风险等级
        "probability": result["risk"]["probability"],  # 概率
        "summary_en": result["summary_en"], "summary_zh": result["summary_zh"],  # 摘要
        "values": [{"key": it["key"], "value": it["value"], "unit": it["unit"]}  # 数值快照
                   for it in result["items"]],  # 列表
        "urgent": result["safety"]["urgent"],  # 是否紧急
    }
    rid = _store().add_record(user["id"], "medical_report", payload)  # 写入
    _store().log(user["username"], "medical_save", {"records": rid, "risk": payload["risk"]})  # 审计
    return jsonify({"ok": True, "data": {"id": rid}})  # 返回
