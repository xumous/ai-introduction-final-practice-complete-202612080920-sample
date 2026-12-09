# 《人工智能导论》期末实践 —— 30 个完整应用

面向《人工智能导论》期末实践的 30 个**完全离线** AI 应用。每个项目都是完整的前后端产品：
Python/Flask 后端、Vue 3 前端、SQLite 持久化、管理员/学生双角色、中英双语界面（默认英文），
以及一个内嵌 Python、Flask、算法与界面的 **Windows 单文件 EXE**。

运行期不联网：所有数据内置或确定性生成，算法全部用纯 Python 实现在各项目的 `core/` 中。

## 1. 通用演示账号

| 角色  | 用户名       | 密码             |
|-----|-----------|----------------|
| 管理员 | `admin`   | `Admin@2026`   |
| 学生  | `student` | `Student@2026` |

每个应用都支持自助注册（角色为普通用户）。管理员可新建、停用、重置口令、删除账号，
系统保护“最后一个启用中的管理员”。

## 2. 运行方式

打包后的产物是一个文件，例如 `02_paper_reader/dist/PaperReader.exe`。

- 双击 EXE：打开无地址栏的桌面窗口（Edge/Chrome `--app` 模式），同时在 `0.0.0.0:<端口>`
  启动网页服务。
- **关闭窗口不会停止后端**（这是设计要求）。
- 局域网其它设备可访问 `http://<本机IP>:<端口>/`。
- 运行数据在 EXE 旁的 `data/`（`app.db`、`logs/`、`browser_profile/`）；目录只读时自动退回
  `%LOCALAPPDATA%\AI101FinalPractice\<app_id>\`。
- 重复双击同一个 EXE 会复用已运行实例（单实例保护），不会端口冲突或重复启动后端。

源码运行：

```powershell
cd 02_paper_reader
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只跑网页版
```

重新构建 EXE：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

## 3. 项目清单

| #  | 目录                      | 应用                   | 端口    | 核心 AI 方法                      |
|----|-------------------------|----------------------|-------|-------------------------------|
| 01 | `01_code_tutor`         | 代码导师：诊断报错、苏格拉底式教学    | 17831 | 谓词规则、AST、朴素贝叶斯、逻辑回归、知识追踪      |
| 02 | `02_paper_reader`       | 论文阅读助手：摘要、思维导图、带引用问答 | 17832 | TF-IDF、LSA、TextRank、BM25      |
| 03 | `03_exercise_generator` | 个性化习题生成：IRT 自适应练习    | 17833 | IRT、知识追踪、SM-2、模板生成            |
| 04 | `04_civic_miner`        | 课堂思政挖掘：实体、时间线、教学案例   | 17834 | 规则 NER、TF-IDF、KMeans、TextRank |
| 05 | `05_report_grader`      | 实验报告批改：量规 + 代码分析     | 17835 | AST、决策树、回归校准                  |
| 06 | `06_medical_report`     | 医疗报告解读：通俗解释与安全边界     | 17836 | 医学 NER、逻辑回归、决策树、守卫规则          |
| 07 | `07_tcm_prescription`   | 中医药方推荐与配伍禁忌核查        | 17837 | 知识图谱、Horn 子句、TF-IDF           |
| 08 | `08_mind_companion`     | 心理健康陪伴：共情对话与风险识别     | 17838 | 情感词典、朴素贝叶斯、对话状态机              |
| 09 | `09_triage`             | 智能分诊：科室路由与排队等待       | 17839 | 朴素贝叶斯、决策树、M/M/c 排队论           |
| 10 | `10_rare_disease`       | 罕见病辅助：贝叶斯鉴别诊断        | 17840 | 贝叶斯推理、知识图谱、余弦相似               |
| 11 | `11_hangzhou_planner`   | 杭州文旅规划：避高峰路线优化       | 17841 | A*、TSP 2-opt、回归               |
| 12 | `12_travel_translator`  | 多语言旅游翻译：中英日韩对话       | 17842 | 短语 MT、语言识别、注意力对齐              |
| 13 | `13_traffic_forecast`   | 交通拥堵预测与诱导            | 17843 | 自回归、Dijkstra、z-score          |
| 14 | `14_access_nav`         | 无障碍导航：无台阶路线与语音       | 17844 | 约束 A*、障碍规则                    |
| 15 | `15_ar_guide`           | 历史景点 AR 讲解           | 17845 | 颜色/边缘特征、卷积演示、KNN              |
| 16 | `16_fraud_detection`    | 金融欺诈检测与预警            | 17846 | 逻辑回归、z-score、规则、KMeans        |
| 17 | `17_robo_advisor`       | 智能投顾：风险画像与有效前沿       | 17847 | 均值-方差、PCA、情感分析                |
| 18 | `18_crop_doctor`        | 农业病虫害识别与防治           | 17848 | 图像特征、SVM 一对多、KNN、PCA          |
| 19 | `19_agri_price`         | 农产品价格预测              | 17849 | 回归、自回归、区间估计                   |
| 20 | `20_livestream_script`  | 农村电商直播脚本生成           | 17850 | 模板 NLG、情感、ε-贪婪 bandit         |
| 21 | `21_elder_care`         | 智慧社区养老陪伴             | 17851 | 方言映射、朴素贝叶斯、调度                 |
| 22 | `22_smart_home`         | 智能家居中央控制             | 17852 | 槽位填充、朴素贝叶斯、状态机、规则             |
| 23 | `23_legal_aid`          | 法律援助与咨询              | 17853 | 朴素贝叶斯、BM25、规则推理               |
| 24 | `24_resume_screener`    | 简历筛选与面试模拟            | 17854 | TF-IDF、余弦、量规评分、NLG            |
| 25 | `25_bargain_assistant`  | 二手交易砍价助手             | 17855 | 鲁宾斯坦议价、MCTS、效用模型              |
| 26 | `26_rl_scheduler`       | 强化学习资源调度             | 17856 | Q-Learning、ε-贪婪、Dijkstra      |
| 27 | `27_opinion_dashboard`  | 网络舆情监测仪表盘            | 17857 | 情感、KMeans、PCA、PageRank        |
| 28 | `28_debate_partner`     | AI 辩论队队友             | 17858 | 论证图、minimax、谬误规则              |
| 29 | `29_rag_qa`             | 文档 RAG 问答            | 17859 | 切块、BM25、LSA、抽取式问答             |
| 30 | `30_prompt_engineer`    | 提示词工程优化师             | 17860 | 槽位填充、加权评分、模板合成                |

## 4. 共用架构

```
<项目>/
  app.py                 元信息、演示账号、应用组装
  core/
    store.py             SQLite：用户、会话、审计、记录、键值配置
    server.py            Flask 工厂：鉴权、管理 API、静态托管、SPA 回退
    launcher.py          单实例、后台线程服务器、桌面窗口
    mini_ai.py           回归、树、NB、KNN、KMeans、PCA、LDA、AdaBoost、SVM、
                         GMM/EM、BP 神经网络、卷积/池化、残差、注意力
    ai_logic.py          TF-IDF/BM25/LSA/TextRank、情感、A*、Dijkstra、TSP、
                         minimax/Alpha-Beta、MCTS、纳什、鲁宾斯坦、合一/Horn 推理、
                         知识图谱、因果、AR 预测、Q-Learning
  domain/engine.py       项目专属算法与 REST 接口
  web/                   index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  dist/<Name>.exe        单文件交付物
  README.md / README.zh-CN.md
```

所有应用共用一套设计系统（`web/base.css`）与一个前端工具层（`web/ui.js`：API 客户端、toast、
弹窗、SVG 图表）；每个应用只写自己的页面、流程与主题色。

## 5. 安全与数据

- 口令：PBKDF2-HMAC-SHA256，12 万次迭代，每用户独立随机盐。
- 会话：密码学随机令牌，7 天过期；重置口令/停用账号后立即失效。
- 登录节流：单 IP 每分钟 8 次失败即限流。
- 审计：登录、分析、管理操作全部记录，可导出 CSV。
- SQLite 访问用可重入锁串行化，所有 SQL 参数化。
- 无遥测、无外部网络请求、无第三方统计。

## 6. 验证

每个项目都可以端到端验证：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File _shared\verify.ps1 `
  -Dir 02_paper_reader -ExeName PaperReader -Port 17832 -Project 02
```

脚本会检查 JS/Python 语法、启动源码服务器、运行 API 冒烟、用无头浏览器确认 Vue 已挂载、
运行打包后的 EXE、验证单实例行为并再次渲染。所有项目应以 `verification complete` 结束。

## 7. 学术说明

课程要求应用大纲中列出的 AI 方法。每个项目的 `README.md` 都有“How AI is applied”表格，
标明“方法 → 代码位置 → 输入输出”。所有数据集均为合成数据或为教学编写的公开常识式摘要；
医疗、法律、金融、心理类应用都显示明确的“不构成专业建议”免责声明。
